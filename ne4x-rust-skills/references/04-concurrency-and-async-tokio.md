# Concurrency, Atomics, Rayon, and Async Tokio Patterns

Thread safety (`Send`/`Sync`), lock-free atomics, data parallelism with Rayon, `Future`/`Pin`/`Waker` mechanics, Actors, `JoinSet`, and structured Tokio concurrency with graceful shutdown.

## Table of Contents
1. [Execution Model Selection Matrix](#1-execution-model-selection-matrix)
2. [Threads, Channels, Atomics, and Memory Ordering](#2-threads-channels-atomics-and-memory-ordering)
3. [Data Parallelism with Rayon](#3-data-parallelism-with-rayon)
4. [Async Foundations (`Future`, `Pin`, `Waker`)](#4-async-foundations-future-pin-waker)
5. [Tokio Structured Concurrency (`JoinSet`, Actors, `watch`/`broadcast`, Zero-Blocking)](#5-tokio-structured-concurrency-joinset-actors-watchbroadcast-zero-blocking)
6. [Graceful Shutdown and Backpressure Blueprint](#6-graceful-shutdown-and-backpressure-blueprint)

---

## 1. Execution Model Selection Matrix

| Workload Profile | Choice | Why |
| --- | --- | --- |
| Fast in-memory transform (< 10 us) | Sequential iterator | Thread/task scheduling overhead exceeds work |
| CPU-bound slice / batch transform | `rayon::par_iter()` / `par_chunks_mut()` | Work-stealing thread pool; zero async poll overhead |
| Pipeline between coarse OS workers | `std::thread` + bounded `mpsc::sync_channel` | Simple, predictable backpressure |
| High-concurrency I/O (HTTP, DB, TCP, gRPC) | `tokio` async tasks (`JoinSet` / `TaskTracker`) | Multiplexes 10k+ sockets on `num_cpus` worker threads |
| CPU-heavy / sync I/O inside Tokio handler | `tokio::task::spawn_blocking` (+ `Semaphore`) | Isolates blocking from async worker threads |

---

## 2. Threads, Channels, Atomics, and Memory Ordering

### `Send` and `Sync`
- `T: Send`: safe to transfer ownership across threads (`Rc<T>`, raw pointers, `MutexGuard` are `!Send`).
- `T: Sync`: safe to share `&T` across threads (`&T: Send`; `Cell`, `RefCell`, `UnsafeCell` are `!Sync`).

### Atomic Memory Ordering Table
| Ordering | Guarantee | Typical Use |
| --- | --- | --- |
| `Relaxed` | Atomicity only; no cross-variable reordering fence | Monotonic telemetry counters (`reqs_total.fetch_add(1, Relaxed)`) |
| `Release` / `Acquire` | Pairs store (`Release`) with load (`Acquire`) so prior writes become visible | Publishing initialized flags, lock acquisition/release, ring-buffer indices |
| `AcqRel` | Combined `Acquire` + `Release` on read-modify-write ops | Reference counting (`Arc` decrement), state CAS transitions |
| `SeqCst` | Single total modification order across all threads | Dekker-style multi-variable protocols when `Acquire`/`Release` is insufficient |

- In Rust 1.95+, prefer `Atomic*::update` / `try_update` over hand-written `compare_exchange` loops.
- **Lock Ordering & Critical Sections:** Always acquire multiple locks in one canonical global order across tasks to prevent deadlocks, and drop locks as early as possible.

---

## 3. Data Parallelism with Rayon

- Enable Rayon only when element count * per-element work exceeds scheduling overhead (benchmark threshold; typically >= 4,000-16,000 items for lightweight arithmetic, lower for heavy hashing/parsing).
- Avoid calling `rayon::par_iter()` unboundedly inside a Tokio async worker thread for multi-millisecond jobs: wrap coarse Rayon work in `tokio::task::spawn_blocking` bounded by a `Semaphore` (or dispatch onto a dedicated Rayon `ThreadPool` and await a `tokio::sync::oneshot::Receiver`).

```rust
pub async fn parallel_hash_async(
    pool: &rayon::ThreadPool,
    items: Vec<Vec<u8>>,
) -> Result<Vec<u64>, tokio::sync::oneshot::error::RecvError> {
    use rayon::prelude::*;
    let (tx, rx) = tokio::sync::oneshot::channel();
    pool.spawn(move || {
        let out: Vec<u64> = items.par_iter().map(|b| fnv1a(b)).collect();
        let _ = tx.send(out);
    });
    rx.await
}

fn fnv1a(bytes: &[u8]) -> u64 {
    bytes.iter().fold(0xcbf2_9ce4_8422_2325_u64, |h, &b| (h ^ u64::from(b)).wrapping_mul(0x0100_0000_01b3))
}
```

---

## 4. Async Foundations (`Future`, `Pin`, `Waker`)

- Rust `Future`s are **lazy state machines**: calling an `async fn` does zero work until `.await` or an executor polls it.
- Self-referential async state machines (holding a local reference across an `.await` point) must not move in memory once polled, which `Pin<&mut F>` enforces. Use `std::pin::pin!(fut)` (stack pinning) or `Box::pin(fut)` (heap pinning) when calling `Future::poll` or reusing futures across `select!` iterations.
- For unit-testing custom `Future` state machines without a full runtime, Rust 1.85+ stabilizes `core::task::Waker::noop()`.
- When writing custom `Future` wrappers over generic inner futures without `unsafe` pinning projections, use `pin-project-lite` (zero proc-macro compile overhead) rather than hand-rolling `Pin::new_unchecked`.

---

## 5. Tokio Structured Concurrency (`JoinSet`, Actors, `watch`/`broadcast`, Zero-Blocking)

### Fatal Async Bugs (Never Ship These)
1. **Holding `std::sync::MutexGuard` across `.await`:** Freezes the OS worker thread and causes deadlocks/non-`Send` errors. Fix: drop the guard in a `{ ... }` block before `.await`, or switch to `tokio::sync::Mutex` / an actor task.
2. **Blocking calls inside `async fn`:** Never call `std::thread::sleep`, `std::fs::*`, `reqwest::blocking`, `diesel` sync queries, or heavy hashing (`argon2`) directly on async runtime threads. Move them to `tokio::task::spawn_blocking` bounded by a `tokio::sync::Semaphore` (Tokio's blocking pool defaults to 512 threads; unbounded `spawn_blocking` still exhausts memory/CPU).
3. **`tokio::sync::mpsc::unbounded_channel()`:** Removes backpressure. Always use `mpsc::channel(CAP)` and handle `TrySendError::Full` (`503 Service Unavailable`) or `send_timeout`.
4. **Fire-and-forget `tokio::spawn`:** Untracked background tasks silently drop mid-flight during process exit and leak errors. Use `tokio::task::JoinSet` (bounded fan-out/fan-in) or `tokio_util::task::TaskTracker` (dynamic server workers).
5. **Non-cancellation-safe `tokio::select!` branches:** Inside a loop, dropping a future mid-operation (`read_line`, partially consumed channel batches) can lose data if the future isn't cancellation-safe. Either use cancellation-safe primitives (`rx.recv()`, `CancellationToken::cancelled()`, pinned futures kept outside the loop) or move the operation out of `select!`.

### Bounded Fan-Out / Fan-In with `JoinSet`
```rust
use tokio::task::JoinSet;

pub async fn fetch_bounded<T, F, Fut>(
    inputs: Vec<T>,
    max_concurrent: usize,
    mut work: F,
) -> Vec<Result<String, tokio::task::JoinError>>
where
    T: Send + 'static,
    F: FnMut(T) -> Fut,
    Fut: std::future::Future<Output = String> + Send + 'static,
{
    let mut set = JoinSet::new();
    let mut iter = inputs.into_iter();
    let mut results = Vec::new();

    for item in iter.by_ref().take(max_concurrent) {
        set.spawn(work(item));
    }
    while let Some(res) = set.join_next().await {
        results.push(res);
        if let Some(next_item) = iter.next() {
            set.spawn(work(next_item));
        }
    }
    results
}
```

### Actor Pattern & Channel Variants
- **`mpsc` + `oneshot` (Actor):** Isolates mutable state inside a single dedicated task (`while let Some(cmd) = rx.recv().await`), eliminating shared locks completely while answering callers via `oneshot::Sender`.
- **`watch`:** Single-value latest-state snapshot (live config reload, health flags); receivers never lag, always see the newest value.
- **`broadcast`:** Multi-consumer event bus; always handle `RecvError::Lagged(skipped)` explicitly instead of panicking or silently ignoring missed events.

---

## 6. Graceful Shutdown and Backpressure Blueprint

```rust
use std::time::Duration;
use tokio::sync::{mpsc, Semaphore};
use tokio_util::sync::CancellationToken;
use tokio_util::task::TaskTracker;

#[derive(Clone)]
pub struct AppRuntime {
    pub cancel: CancellationToken,
    pub tracker: TaskTracker,
    pub cpu_permits: std::sync::Arc<Semaphore>,
    pub jobs_tx: mpsc::Sender<Job>,
}

pub struct Job {
    pub id: u64,
}

pub async fn shutdown_signal() {
    let ctrl_c = async {
        let _ = tokio::signal::ctrl_c().await;
    };
    #[cfg(unix)]
    let terminate = async {
        if let Ok(mut sig) = tokio::signal::unix::signal(
            tokio::signal::unix::SignalKind::terminate(),
        ) {
            sig.recv().await;
        }
    };
    #[cfg(not(unix))]
    let terminate = std::future::pending::<()>();

    tokio::select! {
        _ = ctrl_c => {},
        _ = terminate => {},
    }
}

pub async fn run_worker(mut rx: mpsc::Receiver<Job>, cancel: CancellationToken) {
    loop {
        tokio::select! {
            biased;
            _ = cancel.cancelled() => {
                while let Ok(job) = rx.try_recv() {
                    let _ = job.id;
                }
                break;
            }
            maybe_job = rx.recv() => {
                let Some(job) = maybe_job else { break; };
                let _ = job.id;
            }
        }
    }
}

pub async fn orchestrate_shutdown(
    cancel: CancellationToken,
    tracker: TaskTracker,
    jobs_tx: mpsc::Sender<Job>,
) {
    // 1. Stop accepting new HTTP requests (axum::serve(...).with_graceful_shutdown).
    // 2. Drop primary job sender so workers see EOF after draining bounded queue.
    drop(jobs_tx);
    // 3. Notify workers to enter shutdown drain mode.
    cancel.cancel();
    // 4. Close tracker and await in-flight tasks up to orchestrator grace period.
    tracker.close();
    let _ = tokio::time::timeout(Duration::from_secs(20), tracker.wait()).await;
}
```

### Actor Pattern (`mpsc` Command Channel + `oneshot` Reply)
When shared mutable state needs async operations (timeouts, I/O, rate-limiting) without holding a `MutexGuard` across `.await`, encapsulate the state inside a single owner task driven by bounded `mpsc` commands:

```rust
use std::collections::HashMap;
use tokio::sync::{mpsc, oneshot};

pub enum CacheCmd {
    Get { key: String, reply: oneshot::Sender<Option<String>> },
    Put { key: String, val: String },
}

#[derive(Clone)]
pub struct CacheHandle {
    tx: mpsc::Sender<CacheCmd>,
}

impl CacheHandle {
    pub fn spawn(capacity: usize) -> (Self, tokio::task::JoinHandle<()>) {
        let (tx, mut rx) = mpsc::channel(capacity);
        let handle = tokio::spawn(async move {
            let mut store: HashMap<String, String> = HashMap::new();
            while let Some(cmd) = rx.recv().await {
                match cmd {
                    CacheCmd::Get { key, reply } => {
                        let _ = reply.send(store.get(&key).cloned());
                    }
                    CacheCmd::Put { key, val } => {
                        store.insert(key, val);
                    }
                }
            }
        });
        (Self { tx }, handle)
    }

    pub async fn get(&self, key: String) -> Option<String> {
        let (reply_tx, reply_rx) = oneshot::channel();
        self.tx.send(CacheCmd::Get { key, reply: reply_tx }).await.ok()?;
        reply_rx.await.ok().flatten()
    }
}
```

### `broadcast` Lag Recovery & `watch` Config Reload
- **`tokio::sync::watch`:** Call `rx.changed().await` inside `tokio::select!` and read `rx.borrow_and_update().clone()` so handlers always pick up the newest config without queue buildup.
- **`tokio::sync::broadcast`:** Always match `Err(broadcast::error::RecvError::Lagged(skipped))` explicitly (log a counter/warning and resync from snapshot) and `Err(RecvError::Closed)` (break cleanly).

### Quick Concurrency Anti-Pattern Diagnostics
| Anti-Pattern | Failure Mode | Fix |
| --- | --- | --- |
| `std::sync::MutexGuard` held across `.await` | Deadlock / worker starvation / `!Send` future error | Drop guard inside `{ ... }` before `.await`, or switch to Actor / `tokio::sync::Mutex` |
| `std::thread::sleep` / `std::fs` in `async fn` | Executor poll latency spikes (`mean_poll_duration` > 10ms) | Use `tokio::time::sleep` / `tokio::fs` or `Semaphore`-bounded `spawn_blocking` |
| `mpsc::unbounded_channel()` | Unbounded RAM growth / OOM under traffic burst | Use bounded `mpsc::channel(CAP)` + `try_send` returning `503` |
| Fire-and-forget `tokio::spawn` | Lost background writes and aborted sockets on deploy | Track tasks in `TaskTracker` / `JoinSet` + drain before `db.close()` |
