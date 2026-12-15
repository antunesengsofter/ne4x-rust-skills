# Testing, Benchmarking, and Performance Engineering

TDD in Rust, `assert_matches!`, `rstest`, `proptest`, `mockall`, `wiremock`, `#[sqlx::test]`, `cargo-nextest`, `cargo-llvm-cov`, Criterion, `dhat-rs`, SIMD, and REA correctness-oracle optimization discipline.

## Table of Contents
1. [Testing Pyramid and Tooling Matrix](#1-testing-pyramid-and-tooling-matrix)
2. [Unit, Integration, Async (`tokio::time::pause`), and Pattern Assertions](#2-unit-integration-async-tokiotimepause-and-pattern-assertions)
3. [Parameterized (`rstest`), Property (`proptest`), Mocking (`mockall`), and HTTP/DB Fakes](#3-parameterized-rstest-property-proptest-mocking-mockall-and-httpdb-fakes)
4. [Fast Runners (`cargo-nextest`) and Coverage (`cargo-llvm-cov`)](#4-fast-runners-cargo-nextest-and-coverage-cargo-llvm-cov)
5. [REA Performance Optimization Protocol](#5-rea-performance-optimization-protocol)
6. [Allocation Discipline, Criterion, `dhat-rs`, and SIMD](#6-allocation-discipline-criterion-dhat-rs-and-simd)

---

## 1. Testing Pyramid and Tooling Matrix

| Layer | Tool | Target |
| --- | --- | --- |
| **Unit & Doc-tests** | `#[cfg(test)]`, `/// # Examples`, `assert_matches!` (1.96+) | Pure domain invariants, parsers, state transitions, public doc examples |
| **Parameterized cases** | `rstest` (`#[rstest]`, `#[case]`, `#[fixture]`) | Matrix inputs without copy-pasted test functions |
| **Invariants & Fuzz-like inputs** | `proptest` / `cargo-fuzz` | Round-trip codecs, parsers, arithmetic, state-machine invariants |
| **Integration & HTTP/DB/CLI boundaries** | `tests/*.rs`, `wiremock`, `#[sqlx::test]`, `assert_cmd`, `insta` | Public crate APIs, HTTP handlers, SQL queries, CLI exit codes |
| **Fast parallel runner & coverage** | `cargo-nextest`, `cargo-llvm-cov` | Process-per-test isolation in CI and branch/line coverage thresholds |
| **Microbenchmarks & heap profiling** | `criterion` (`black_box`), `dhat-rs`, `flamegraph`/`samply` | Statistically guarded hot-path measurements & zero-alloc assertions |

---

## 2. Unit, Integration, Async (`tokio::time::pause`), and Pattern Assertions

- **Rust 1.96+ `core::assert_matches!` / `debug_assert_matches!`:** Prefer `assert_matches!(res, Err(Error::NotFound { .. }))` over `assert!(matches!(...))`, because `assert_matches!` prints the actual `Debug` value on failure.
- **Edition 2024 Combined Doctests (1.85+):** Edition 2024 merges doctests into a single test binary automatically, slashing `cargo test --doc` compile time.
- **Deterministic Async Tests:** Never use `tokio::time::sleep` to wait for background tasks in tests. Use `tokio::time::pause()` + `tokio::time::advance(...)`, `oneshot` completion signals, or `tokio::sync::Notify`:

```rust
#[tokio::test(start_paused = true)]
async fn timeout_fires_deterministically_without_wall_sleep() {
    let fut = tokio::time::timeout(
        std::time::Duration::from_secs(30),
        std::future::pending::<()>(),
    );
    tokio::pin!(fut);
    assert!(tokio::time::timeout(std::time::Duration::from_secs(1), &mut fut).await.is_err());
    tokio::time::advance(std::time::Duration::from_secs(30)).await;
    assert!(fut.await.is_err());
}
```
- **Error-returning tests:** Write `#[test] fn parses() -> Result<(), Box<dyn std::error::Error>>` with `?` instead of `.unwrap()` chains when testing happy paths.

---

## 3. Parameterized (`rstest`), Property (`proptest`), Mocking (`mockall`), and HTTP/DB Fakes

```rust
use mockall::{automock, predicate::eq};
use proptest::prelude::*;
use rstest::rstest;

#[rstest]
#[case("127.0.0.1:8080", true)]
#[case("invalid", false)]
fn validates_socket_addr(#[case] raw: &str, #[case] expected_ok: bool) {
    assert_eq!(raw.parse::<std::net::SocketAddr>().is_ok(), expected_ok);
}

proptest! {
    #[test]
    fn roundtrip_codec(payload in prop::collection::vec(any::<u8>(), 0..512)) {
        let encoded = encode_frame(&payload);
        let decoded = decode_frame(&encoded).expect("valid encoded frame");
        prop_assert_eq!(decoded, payload);
    }
}

#[automock]
pub trait Clock {
    fn unix_secs(&self) -> u64;
}

#[test]
fn token_ttl_uses_injected_clock() {
    let mut clock = MockClock::new();
    clock.expect_unix_secs().times(1).return_const(1_700_000_000_u64);
    assert_eq!(clock.unix_secs(), 1_700_000_000);
}
```
- **HTTP & Database Boundary Integration:** Mock outbound HTTP cleanly with `wiremock::MockServer` (`Mock::given(method("GET"))...`) and run real Postgres migrations/queries against ephemeral isolated schemas with `#[sqlx::test]` instead of mocking SQL internals.

---

## 4. Fast Runners (`cargo-nextest`) and Coverage (`cargo-llvm-cov`)

```sh
cargo nextest run --workspace --all-features --locked
cargo llvm-cov nextest --workspace --all-features --fail-under-lines 80
```
- `cargo-nextest` runs every test in its own OS process in parallel, catching accidental global-state leakage and speeding up suites dramatically. (Note: `nextest` does not run doctests; keep `cargo test --doc` as a separate CI step.)

---

## 5. REA Performance Optimization Protocol

Before optimizing any Rust hot path (from `rea-analysis-optimization` discipline):
1. **Pin the workload & correctness oracle:** Establish an independent oracle (golden fixture bytes, property-based equivalence test against a simple reference implementation) BEFORE changing data structures. Comparing two wrappers around the same buggy decoder proves nothing.
2. **Measure before mutating:** Profile CPU (`cargo flamegraph`, `perf stat`, `samply`) and heap allocations (`dhat-rs`, `heaptrack`) on a representative input AND a tiny/empty input (to expose setup regressions).
3. **Locate the earliest unnecessary work:** Fix algorithmic complexity, duplicate parsing, or excessive allocations at the owning producer rather than adding ad-hoc caches downstream:

| Observed Cost | Candidate Correction | Condition to Establish |
| --- | --- | --- |
| Repeated scans of validated facts | Reuse existing order or index (`HashMap` / sorted slice) | Owner guarantees ordering/uniqueness |
| Redundant clone/format in hot path | Borrow (`&str`, `Cow`), reuse buffer, `write!` | Zero observable behavior change against oracle |
| Excessive small allocations | Arena / preallocated `Vec::with_capacity` / `smallvec` | Proven by `dhat-rs` alloc count reduction |
| Synchronous bottleneck in parallelizable batch | `rayon::par_iter()` above threshold | Speedup exceeds scheduling overhead on representative size |

4. **Report before/after with variance:** Use `criterion` (`criterion::black_box` to stop dead-code elimination) and compare completed end-to-end tasks, never cherry-picked micro-numbers.

---

## 6. Allocation Discipline, Criterion, `dhat-rs`, and SIMD

- **Preallocate & reuse buffers:** `Vec::with_capacity`, `String::with_capacity`, `clear()` + reuse inside loops instead of allocating per iteration.
- **Avoid `format!` in hot paths:** Use `write!(&mut buf, ...)` (`std::fmt::Write`) or `itoa`/`ryu` (or Rust 1.98+ buffered integer formatting).
- **Compact data layout:** Order struct fields from largest alignment to smallest to eliminate padding waste; keep hot-loop data contiguous (`Vec<T>`) rather than pointer-chasing `Vec<Box<dyn T>>` or `LinkedList`.
- **SIMD & Target Features:** LLVM auto-vectorizes clean slice iterator chains (`chunks_exact`, `array_windows`). For explicit ISA intrinsics, Rust 1.86+ allows safe `#[target_feature(enable = "avx2")]` functions, and Rust 1.95 stabilizes `core::hint::cold_path()` to guide branch prediction on rare error paths.

### Criterion Benchmark & `dhat-rs` Allocation Assertion
```rust
// benches/codec_bench.rs (Cargo.toml: [[bench]] name = "codec_bench" harness = false)
use criterion::{black_box, criterion_group, criterion_main, Criterion, Throughput};

fn bench_encode(c: &mut Criterion) {
    let payload = vec![0xAB_u8; 64 * 1024];
    let mut group = c.benchmark_group("encode");
    group.throughput(Throughput::Bytes(payload.len() as u64));
    group.bench_function("64KiB", |b| {
        let mut out = Vec::with_capacity(payload.len() + 64);
        b.iter(|| {
            out.clear();
            encode_into(black_box(&payload), &mut out);
            black_box(out.len());
        });
    });
    group.finish();
}

fn encode_into(src: &[u8], dst: &mut Vec<u8>) {
    dst.extend_from_slice(src);
}

criterion_group!(benches, bench_encode);
criterion_main!(benches);
```
- Pair hot-path benchmarks with `dhat` (`dhat::Profiler::new_heap()` + `dhat::assert_eq!(stats.total_blocks, 0)` after buffer warmup) in dedicated allocation-regression tests so hidden `format!()`/`to_string()` regressions fail CI immediately.

### Boundary Integration Fakes: `wiremock` & `#[sqlx::test]`
```rust
// Integration test using wiremock (mock external HTTP boundary, never internal code)
#[tokio::test]
async fn client_retries_on_503_and_succeeds() {
    use wiremock::{Mock, MockServer, ResponseTemplate, matchers::method};

    let server = MockServer::start().await;
    Mock::given(method("GET"))
        .respond_with(ResponseTemplate::new(503))
        .up_to_n_times(1)
        .mount(&server)
        .await;
    Mock::given(method("GET"))
        .respond_with(ResponseTemplate::new(200).set_body_string("ok"))
        .mount(&server)
        .await;

    let client = reqwest::Client::new();
    let first = client.get(server.uri()).send().await.unwrap();
    assert_eq!(first.status(), 503);
    let second = client.get(server.uri()).send().await.unwrap();
    assert_eq!(second.status(), 200);
}
```
For PostgreSQL persistence tests, annotate tests with `#[sqlx::test(migrations = "./migrations")] async fn creates_order(pool: sqlx::PgPool)` so SQLx provisions an isolated, auto-migrated ephemeral database per test without shared mutable DB state.

### Safe `#[target_feature]` Runtime Dispatch (Rust 1.86+)
Since Rust 1.86, functions annotated with `#[target_feature(enable = "avx2")]` can be **safe `fn`** (though calling them from outside another matching `#[target_feature]` context still requires checking `is_x86_feature_detected!` inside an `unsafe` call):

```rust
#[cfg(any(target_arch = "x86", target_arch = "x86_64"))]
#[target_feature(enable = "avx2")]
fn sum_bytes_avx2(data: &[u8]) -> u64 {
    data.iter().map(|&b| u64::from(b)).sum()
}

pub fn sum_bytes_fast(data: &[u8]) -> u64 {
    #[cfg(any(target_arch = "x86", target_arch = "x86_64"))]
    if std::arch::is_x86_feature_detected!("avx2") {
        // SAFETY: `is_x86_feature_detected!("avx2")` verified CPU support at runtime.
        return unsafe { sum_bytes_avx2(data) };
    }
    data.iter().map(|&b| u64::from(b)).sum()
}
```

### Zero-Allocation Hot-Path Test (`dhat-rs`)
Run dedicated allocation-budget integration tests (`--features dhat-heap`) that warm up reusable buffers, reset `dhat::Profiler`, execute 1,000 hot iterations, and assert `stats.total_blocks == 0` so accidental `format!()` or `.clone()` regressions fail CI deterministically.

### Production Testing & Benchmarking Checklist
| Gate | Command | Target / Threshold |
| --- | --- | --- |
| Fast unit + integration suite | `cargo nextest run --workspace --all-features --locked` | Process-isolated parallel pass; zero `sleep()` synchronization |
| Doc-tests (combined in Ed. 2024) | `cargo test --doc --workspace --all-features --locked` | All public `# Examples` compile and pass using `?` |
| Line coverage gate | `cargo llvm-cov nextest --workspace --all-features --fail-under-lines 80` | 80%+ general, 90%+ public API, 100% critical invariants |
| Allocation regression check | `cargo test --test alloc_budget --features dhat-heap` | Zero unexpected heap allocations on warmed hot paths |
| Benchmark regression check | `cargo bench --bench codec_bench` | Paired with independent correctness oracle (`proptest` / golden bytes) |
| CPU / heap profiling | `cargo flamegraph --bin app` / `samply record` / `heaptrack` | Measure representative + tiny inputs before optimizing |

Always run `cargo test` without `--nocapture` in CI so output stays readable, and avoid `#[should_panic]` when a typed `Result::is_err()` or `assert_matches!(res, Err(...))` check expresses the contract directly.

### Flamegraph, `samply`, and `cargo-fuzz` Continuous Verification
- **CPU Hotspot Profiling:**
  ```sh
  cargo flamegraph --bin my_service -- --bench-input sample.bin
  # Or cross-platform interactive Firefox Profiler trace:
  samply record ./target/release/my_service --bench-input sample.bin
  ```
- **Fuzzing Untrusted Parsers (`cargo-fuzz`):** Any binary protocol parser, compression codec, or `unsafe` slice decoder accepting untrusted network bytes should have a `fuzz/fuzz_targets/*.rs` target:
  ```rust
  #![no_main]
  use libfuzzer_sys::fuzz_target;

  fuzz_target!(|data: &[u8]| {
      // Must never panic, hang, or trigger sanitizers (ASan/UBSan) on arbitrary bytes.
      let _ = my_crate::decode_frame(data);
  });
  ```
- **Compile-time vs Runtime Test Hygiene:** Keep slow fuzz corpora and multi-second stress tests marked `#[ignore]` so default `cargo nextest run` finishes in seconds during developer inner loops, and run ignored/stress lanes nightly in CI.

### Struct Field Layout & Cache Locality Example
Keep hot-loop structures compact and contiguous (`Vec<Particle>` rather than `Vec<Box<Particle>>`):

```rust
// Bad: 24 bytes (padding between bool and u64)
pub struct UnpackedEvent {
    pub active: bool,   // 1 byte + 7 padding
    pub timestamp: u64, // 8 bytes
    pub kind: u8,       // 1 byte + 7 padding
}

// Good: 16 bytes (Rust reorders automatically without #[repr(C)],
// and explicit ordering is required when #[repr(C)] is used!)
#[repr(C)]
pub struct PackedEvent {
    pub timestamp: u64, // 8 bytes
    pub active: bool,   // 1 byte
    pub kind: u8,       // 1 byte (+ 6 tail padding -> 16 bytes total)
}
```
Verify critical hot-path sizes with compile-time assertions (`const _: () = assert!(size_of::<PackedEvent>() <= 16);`).
