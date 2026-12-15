---
name: ne4x-rust-skills
description: >-
  Use when writing, reviewing, refactoring, debugging, benchmarking, auditing, or packaging Rust
  code, Cargo workspaces, or Rust-backed extensions. Triggers on Cargo.toml, .rs files, borrow
  checker or lifetime errors (E0382, E0502, E0597, E0277, Send/Sync), Rust Edition 2024 / 1.85-1.100
  migrations, Tokio/Axum/Actix/Tonic/SQLx/Diesel services, CLI/TUI tools (clap, ratatui), unsafe/FFI,
  Miri, bindgen, windows-rs, PyO3/maturin Python acceleration, macro_rules!/proc-macros, WebAssembly
  (wasm32, WASI, wasm-bindgen), no_std embedded, security/supply-chain hardening, and PT-BR requests
  ("criar/otimizar/depurar codigo Rust", "corrigir erro de ownership/async/lifetime", "acelerar
  Python com Rust", "arquitetar API/CLI/WASM/no_std em Rust").
compatibility: Optional Python 3.11+ for bundled CLI triage/quality-gate scripts; Rust cargo/rustc for compilation and tests.
---

# `ne4x-rust-skills` — Production Rust Engineering System

Model invariants in the type system, isolate `unsafe` behind explicit safety contracts, inspect workspaces deterministically before editing, and verify with real toolchain evidence.

**Language Rule:** Always reply in the user's language (Portuguese for PT-BR prompts, English for EN prompts) while keeping Rust identifiers, compiler codes, Cargo keys, and crate names canonical.

---

## Step 1 — Deterministic Triage First (Existing Projects)

When inspecting an existing crate or workspace, run the bundled triage tool BEFORE running multi-file grep/read loops:

```sh
python "<skill_dir>/scripts/rust_triage.py" <target_path> --format markdown
```

This single call maps Cargo workspace topology, `edition`, MSRV, `[workspace.lints]` / `[lints.cargo]`, dependency stacks, production-scoped hazards (excluding `#[cfg(test)]`), installed toolchain versions (`rustc`, `cargo`, `clippy`, `miri`, `nextest`, `audit`, `deny`), and the exact playbooks to load.

---

## Core Engineering Invariants & Decision Matrices

### 1. Ownership & Data Flow
- **Accept `&str`, `&[T]`, `impl AsRef<Path>`** in read-only APIs (never `&String` or `&Vec<T>`).
- **Return `Cow<'a, str>` / `Cow<'a, [T]>`** when borrowing is common and allocation is conditional.
- **Avoid `.clone()` to silence the borrow checker:** Split struct fields, shorten borrow scopes, or use `slice::get_disjoint_mut` / `HashMap::get_disjoint_mut` (1.86+).
- **Make invalid states unrepresentable:** Parse into validated newtypes (`NonZeroU64`, `Email`) at boundaries; replace boolean flag combinations with algebraic `enum`s or typestate markers (`Request<Draft>` -> `Request<Signed>`).
- **Interior mutability ladder:** Prefer ownership/borrowing first -> `Cell<T>` (`Copy`, 1 thread) -> `RefCell<T>` (1 thread) -> `Atomic*` (`update`/`try_update`, 1.95+) -> `Mutex`/`RwLock` (multi-thread). Never use `static mut`.

### 2. Modern Rust Baseline (Edition 2024 & Rust 1.85–1.100)

| Version | High-Impact Feature / Rule | Concrete Practice |
| --- | --- | --- |
| **1.85 (Ed. 2024)** | `unsafe extern`, `#[unsafe(no_mangle)]`, `unsafe_op_in_unsafe_fn` | Wrap extern blocks in `unsafe extern "C"`; put explicit `unsafe {}` + `// SAFETY:` inside `unsafe fn`; replace `static mut` (deny-by-default) |
| **1.85 (Ed. 2024)** | `std::env::set_var` / `remove_var` are `unsafe fn` | Never mutate process env in multi-threaded code; inject config structs or use `Command::env` |
| **1.85 (Ed. 2024)** | RPIT captures all generics; `async \|\|` & `AsyncFn*` | Add `+ use<'buf, T>` on `-> impl Trait` to avoid over-capturing `&self`; use `AsyncFn*` instead of `Fn -> Fut` |
| **1.85 (Ed. 2024)** | `if let` temporary drop scope narrowed; `#[diagnostic::do_not_recommend]` | Temporaries drop before `else`; hide noisy blanket impls from user errors |
| **1.86–1.89** | Trait upcasting; `let` chains; `#[unsafe(naked)]`; inferred const `_` | Coerce `&dyn Sub` -> `&dyn Super`; flatten nested `if let`/`match` with `if let Some(a) = x && let Ok(b) = f(a)` |
| **1.90–1.95** | LLD default on Linux x64; `cargo publish --workspace`; `core::cfg_select!`; `if let` match guards | Drop external `cfg-if` in favor of `cfg_select!`; use `Some(x) if let Ok(y) = g(x) => ...` |
| **1.96** | `core::range::{Range, RangeInclusive}` (`Copy`); `assert_matches!`; **WASM strict linking** | Accept `impl RangeBounds<T>` in public APIs; `wasm32-unknown-unknown` rejects undefined symbols unless annotated `#[link(wasm_import_module = "...")]` |
| **1.97** | **`CARGO_BUILD_WARNINGS=deny`**; `v0` symbol mangling; `linker_messages` lint | Enforce CI warnings via `CARGO_BUILD_WARNINGS=deny` (preserves Cargo build cache, unlike `RUSTFLAGS="-Dwarnings"`) |
| **1.99** | **`Box::into_non_null` / `from_non_null`**; C variadics (`VaList`); `Layout::for_value_raw`; `Vec::into_parts` | Never `Box::leak` and later un-leak via `Box::from_raw`; transfer FFI ownership with `Box::into_non_null` or `Box::into_raw` |
| **1.100** | **Never type `!` stable everywhere**; **`core::mem::DropGuard`**; **`Allocator`**; **`conjure_zst`**; **`[lints.cargo]`**; **`min-publish-age`** | Use `Result<T, !>` / `Result<!, E>` (`Infallible = !`); use `DropGuard::new` + `DropGuard::dismiss` for rollback; use `[workspace.lints.cargo] unused_dependencies = "warn"` and `min-publish-age` cooldowns |

### 3. Error Strategy Matrix
- **Library crates:** Typed `thiserror` v2 enums implementing `core::error::Error + Send + Sync + 'static` (`#[non_exhaustive]`, lowercase `Display` without trailing period). Box heavy payloads to keep `Result` small.
- **Applications / CLIs:** `anyhow::Result<T>` with lazy `.with_context(|| ...)` at every I/O or boundary crossing.
- **Infallible paths:** `Result<T, !>` or `Result<!, Error>` (Rust 1.100+).
- **External boundaries (HTTP/gRPC/FFI):** Map `DomainError` / `AppError` to explicit safe DTOs or C `c_int` codes; keep SQL/internal error chains strictly in server-side `tracing` logs.
- **Zero `.unwrap()` in production:** Reserve `.unwrap()` / `.expect("invariant")` for unit tests and statically proven invariants.

### 4. Execution & Concurrency Matrix
- **Sequential iterators** (<10 us) -> **`rayon::par_iter()`** (CPU-bound slices >= ~4k-16k items) -> **`std::thread` + bounded `sync_channel`** (coarse OS pipelines) -> **Tokio `async`/`await`** (high-concurrency I/O).
- **Zero-blocking async rules:**
  1. Never hold `std::sync::MutexGuard` across `.await` (drop in `{ ... }` or use `tokio::sync::Mutex` / actor task).
  2. Move `std::thread::sleep`, `std::fs`, `diesel` sync, `argon2`, or heavy CPU work into `tokio::task::spawn_blocking` bounded by a `Semaphore`.
  3. Always use bounded channels (`mpsc::channel(cap)`) and shed excess edge load with `503` + `Retry-After`.
  4. Replace fire-and-forget `tokio::spawn` with `JoinSet` or `TaskTracker` + `CancellationToken`, handling both `SIGINT` and `SIGTERM` during shutdown before closing DB pools.

### 5. Dispatch Matrix
- **Generics (`<T: Trait>` / `impl Trait`):** Default for hot paths (monomorphized, zero vtable cost).
- **Closed `enum`:** Fastest and smallest for fixed domain variants.
- **`Box<dyn Trait>` / `&dyn Trait`:** Heterogeneous collections, plugin boundaries, or breaking compile-time bloat; note that native `async fn` in traits and RPITIT are not dyn-compatible.

### 6. Soundness & Optimization Gate
- **Every `unsafe` block MUST carry a `// SAFETY:` comment** stating the checked invariants, and every `pub unsafe fn` MUST document `# Safety` preconditions.
- **Miri discipline:** Verify pure-Rust unsafe/pointer kernels with `MIRIFLAGS="-Zmiri-tree-borrows -Zmiri-strict-provenance" cargo +nightly miri test`. Explicitly state Miri's boundaries: it checks only dynamically executed paths, cannot execute foreign C/PyO3 calls, and is not a substitute for `loom` on weak-memory atomics.
- **REA Performance Rule:** Before optimizing, pin the workload, establish an independent correctness oracle (reference fixture/property test), profile (`flamegraph`, `dhat`, `criterion::black_box`), and fix the earliest redundant work.

---

## Playbook Routing (Load Only 1–2 Relevant Files)

| Task / Symptom | Load Playbook / Asset |
| --- | --- |
| Ownership, lifetimes, `use<..>`, Edition 2024 / 1.85-1.100 features, typestate | [references/01-language-core-and-types.md](references/01-language-core-and-types.md) |
| Public library API (`C-*` guidelines), Cargo workspaces, `resolver = "3"`, MSRV, `[lints.cargo]` | [references/02-api-design-and-cargo.md](references/02-api-design-and-cargo.md) & [assets/Cargo.workspace.toml](assets/Cargo.workspace.toml) |
| `thiserror` vs `anyhow`, `Result<T, !>`, `DropGuard` rollback, HTTP/FFI error boundaries | [references/03-error-handling-and-resilience.md](references/03-error-handling-and-resilience.md) |
| Threads, Atomics, Rayon, `Pin`/`Waker`, Tokio `JoinSet`/`CancellationToken`, shutdown | [references/04-concurrency-and-async-tokio.md](references/04-concurrency-and-async-tokio.md) |
| Axum, Actix Web, Tonic gRPC, Tower, Reqwest, SQLx, Diesel, Serde, `tracing` | [references/05-web-apis-data-and-observability.md](references/05-web-apis-data-and-observability.md) |
| CLIs (`clap`), `BufRead` streams, `ratatui` TUIs, `assert_cmd`/`insta` | [references/06-cli-tui-and-system-tools.md](references/06-cli-tui-and-system-tools.md) |
| `unsafe`, C FFI, `Box::into_non_null`, `conjure_zst`, Miri, `bindgen`, `windows-rs` | [references/07-unsafe-ffi-miri-and-os.md](references/07-unsafe-ffi-miri-and-os.md) |
| Python acceleration via PyO3 (`Bound<'py, T>`), GIL release, Rayon batching, `maturin` | [references/08-python-interop-pyo3.md](references/08-python-interop-pyo3.md) |
| `macro_rules!`, `$crate` hygiene, proc-macros (`syn` v2, `quote`), `trybuild` | [references/09-macros-and-metaprogramming.md](references/09-macros-and-metaprogramming.md) |
| TDD, `assert_matches!`, `rstest`, `proptest`, `mockall`, `nextest`, `llvm-cov`, `criterion`, SIMD | [references/10-testing-benchmarks-and-perf.md](references/10-testing-benchmarks-and-perf.md) |
| `#![no_std]`, `alloc`, `heapless`, `embassy`, `wasm32`/WASI, Rust 1.96 WASM linking, binary size | [references/11-wasm-and-no-std-embedded.md](references/11-wasm-and-no-std-embedded.md) |
| `argon2`, `pasetors`/JWT, `zeroize`, `cargo-audit`, `cargo-deny`, `min-publish-age`, Docker `musl`/`distroless` | [references/12-security-supply-chain-and-deploy.md](references/12-security-supply-chain-and-deploy.md) & [assets/deny.toml](assets/deny.toml) |

---

## Verification Gate & Honesty Discipline

Run the bundled quality gate after modifying any Rust crate:

```sh
python "<skill_dir>/scripts/rust_quality_gate.py" <target_path> --format markdown
```

### Red Flags & Rationalizations (STOP and Fix)

| Rationalization / Shortcut | Reality |
| --- | --- |
| "I'll `.clone()` here or use `unsafe` to get past the borrow checker" | Design bug. Split borrows, return owned values, or use `Cow`/`get_disjoint_mut` |
| "I'll use `Box::leak` and reclaim it with `Box::from_raw` in FFI" | Rust 1.99 warns against un-leaking `Box::leak`; use `Box::into_non_null` / `Box::into_raw` |
| "I'll set `RUSTFLAGS=-Dwarnings` in CI" | Busts Cargo's build cache! Use `CARGO_BUILD_WARNINGS=deny` (1.97+) and `RUSTDOCFLAGS=-Dwarnings` |
| "I'll keep `std::sync::Mutex` in async and just be careful" | Blocks executor threads and causes deadlocks; drop before `.await` or use `tokio::sync::Mutex` |
| "Miri passed my unit tests, so the FFI/PyO3 crate is proven sound" | Miri ignores unexecuted paths and cannot run C FFI or `libpython`; state exact boundaries |
| "The code looks clean, so `cargo check` and tests pass" | **Never claim checks passed without running them.** If `rust_quality_gate.py` returns `TOOLCHAIN_MISSING`, report `TOOLCHAIN_MISSING` and list the exact unexecuted commands |
