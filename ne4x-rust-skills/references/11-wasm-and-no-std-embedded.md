# WebAssembly (`wasm32`/WASI) and `#![no_std]` Embedded Systems

Dual-target `#![no_std]` crates (`alloc`, `heapless`, `libm`, `embassy`/RTIC), WebAssembly (`wasm-bindgen`, WASI Preview 2), Rust 1.89 C-ABI & Rust 1.96 strict linking rules, and binary-size tuning.

## Table of Contents
1. [Additive Feature Design for `std` / `alloc` / `no_std`](#1-additive-feature-design-for-std--alloc--no_std)
2. [`#![no_std]` Embedded Patterns (`heapless`, `embassy`, `defmt`, Atomics)](#2-no_std-embedded-patterns-heapless-embassy-defmt-atomics)
3. [WebAssembly (`wasm32-unknown-unknown` with `wasm-bindgen` & WASI Preview 2)](#3-webassembly-wasm32-unknown-unknown-with-wasm-bindgen--wasi-preview-2)
4. [Rust 1.89 C-ABI & Rust 1.96 Strict Linker Rules](#4-rust-189-c-abi--rust-196-strict-linker-rules)
5. [Binary-Size Release Profile and Bloat Inspection](#5-binary-size-release-profile-and-bloat-inspection)

---

## 1. Additive Feature Design for `std` / `alloc` / `no_std`

Cargo unifies features across all workspace consumers, so features MUST be strictly additive (never create a `no-std` feature that conflicts with `std`).

```toml
# Cargo.toml
[package]
name = "portable_core"
edition = "2024"

[features]
default = ["std"]
std = ["alloc", "portable-atomic/std"]
alloc = []
heapless = ["dep:heapless"]
libm = ["dep:libm"]
wasm = ["alloc", "dep:wasm-bindgen"]

[dependencies]
heapless = { version = "0.8", optional = true }
libm = { version = "0.2", optional = true }
portable-atomic = { version = "1", default-features = false }

[target.'cfg(target_arch = "wasm32")'.dependencies]
wasm-bindgen = { version = "0.2", optional = true }
```

```rust
// src/lib.rs
#![cfg_attr(not(feature = "std"), no_std)]

#[cfg(feature = "alloc")]
extern crate alloc;

// Always import from `core::` (and `alloc::`) instead of `std::` in shared modules.
use core::fmt;

#[cfg(all(test, feature = "std"))]
mod tests {
    // Gate std-dependent tests so `cargo check --tests --no-default-features` compiles cleanly.
}
```
- **Target matrix check:** Verify host tests (`cargo test`), pure bare-metal (`cargo check --no-default-features --features heapless,libm --target thumbv7em-none-eabihf`), `no_std` + `alloc` (`--no-default-features --features alloc,libm`), and `wasm32` (`--target wasm32-unknown-unknown`) separately.

---

## 2. `#![no_std]` Embedded Patterns (`heapless`, `embassy`, `defmt`, Atomics)

- **Zero-heap fixed collections & ISR ring buffers:** Use `heapless::Vec<T, N>`, `heapless::String<N>`, and `heapless::spsc::Queue<T, N>` (single-producer single-consumer lock-free ring buffer ideal for interrupt handler -> async task communication).
- **32-bit target atomics (e.g., `thumbv6m-none-eabi` Cortex-M0):** Many small MCUs lack hardware CAS (`AtomicU64` or even `AtomicU32` compare-exchange). Use `portable-atomic` (`default-features = false`) instead of assuming `core::sync::atomic::AtomicU64` exists on all targets.
- **Async Embedded (`embassy`) vs Interrupt-Driven (`RTIC`):**
  - `embassy`: Cooperative `async`/`await` tasks over hardware timers/DMA with zero heap (`#[embassy_executor::task]`), static task pools, and `defmt` binary logging (removes `core::fmt` string bloat from flash).
  - `RTIC`: Hardware-prioritized interrupt tasks with compile-time deadlock-free resource locking (Stack Resource Policy).
- **Floating point without `std`:** `f64::sqrt` is in `std` only; use `libm::sqrt` when `not(feature = "std")` or fixed-point integers when hardware lacks an FPU.

```rust
// Embedded zero-alloc ISR -> Embassy task pattern
use heapless::spsc::Queue;

pub struct TelemetryRing {
    queue: Queue<u16, 64>,
}

impl TelemetryRing {
    pub const fn new() -> Self {
        Self { queue: Queue::new() }
    }
}

pub fn format_fixed_id(id: u32) -> Result<heapless::String<24>, core::fmt::Error> {
    use core::fmt::Write;
    let mut out = heapless::String::<24>::new();
    write!(out, "node-{id}")?;
    Ok(out)
}
```

---

## 3. WebAssembly (`wasm32-unknown-unknown` with `wasm-bindgen` & WASI Preview 2)

| Target | Runtime / Use Case | Primary Tooling |
| --- | --- | --- |
| `wasm32-unknown-unknown` | Browser JS interop, sandboxed browser compute | `wasm-bindgen`, `wasm-pack` / `trunk`, `js-sys`, `web-sys` |
| `wasm32-wasip2` (WASI 0.2) | Server/edge sandboxed plugins, Component Model, portable CLI/HTTP workers | `wit-bindgen`, `wasmtime`, `cargo-component` |

### `wasm-bindgen` Ergonomic Boundary
```rust
#[cfg(feature = "wasm")]
use wasm_bindgen::prelude::*;

#[cfg(feature = "wasm")]
#[wasm_bindgen]
pub fn process_bytes(input: &[u8]) -> Result<Vec<u8>, JsError> {
    if input.is_empty() {
        return Err(JsError::new("input slice must not be empty"));
    }
    Ok(input.iter().map(|b| b.wrapping_add(1)).collect())
}
```
- On `wasm32-unknown-unknown`, `std::thread::sleep`, `std::fs`, `std::env::set_var`, and `std::time::Instant::now` compile under `std` **but panic at runtime or no-op**! Compile core crates with `--no-default-features --features alloc,libm,wasm` so accidental OS calls fail at compile time, and bridge clocks/RNG explicitly via `wasm-bindgen` or `getrandom` (`wasm_js` backend).
- For WASI Preview 2 (`wasm32-wasip2`), define typed `.wit` interfaces (`world plugin { export run: func(input: list<u8>) -> result<list<u8>, string>; }`) and implement the generated `Guest` trait via `wit-bindgen::generate!`.

---

## 4. Rust 1.89 C-ABI & Rust 1.96 Strict Linker Rules

1. **Standards-Compliant C ABI (Rust 1.89+):** `wasm32-unknown-unknown` matches the standard WebAssembly C ABI (`extern "C"`), fixing struct-passing mismatches with `cc`-compiled C object files linked into Wasm.
2. **Rust 1.96+ Strict Undefined-Symbol Linking (CRITICAL):**
   - Prior to Rust 1.96, `wasm32-unknown-unknown` passed `--allow-undefined` to `wasm-ld`, silently turning any unresolved `extern "C"` symbol into an import from `"env"` (hiding missing C/libc symbols until runtime instantiation failure).
   - **In Rust 1.96+, undefined symbols are a hard link-time error** (`error: undefined symbol: ...`).
   - **Required Fix:** Annotate intentional host-provided imports explicitly with `#[link(wasm_import_module = "...")]` inside an `unsafe extern "C"` block:
     ```rust
     #[cfg(target_arch = "wasm32")]
     #[link(wasm_import_module = "host")]
     unsafe extern "C" {
         fn host_log(ptr: *const u8, len: usize);
     }
     ```
   - Exported raw Wasm functions (`cdylib`) MUST use `#[unsafe(no_mangle)] pub extern "C" fn ...` (or `#[wasm_bindgen]`) so `wasm-ld --gc-sections` does not strip them as dead code.

---

## 5. Binary-Size Release Profile and Bloat Inspection

```toml
[profile.release]
opt-level = "z"    # Optimize for size (benchmark "s" vs "z" on target)
lto = "fat"        # Cross-crate dead-code elimination
codegen-units = 1  # Maximum interprocedural optimization
panic = "abort"    # Remove unwinding tables (.eh_frame)
strip = "symbols"  # Strip symbol tables
```
- **Eliminate `core::fmt` panic bloat:** Every `.unwrap()`, `.expect()`, or `panic!("{x}")` pulls in `core::fmt` formatting machinery. Propagate `Result`/`Option` and use `defmt` (embedded) or minimal error codes.
- **Inspect binary bloat:**
  - Native: `cargo bloat --release --crates`
  - Embedded ELF: `cargo size --release -- -A` (`cargo-binutils`) to inspect `.text`, `.rodata`, `.data`, and `.bss` flash/RAM usage
  - WebAssembly: `twiggy top target/wasm32-unknown-unknown/release/app.wasm` followed by `wasm-opt -Oz -o app.opt.wasm app.wasm` (`binaryen`)

### Embassy Async Embedded Task & WASI Preview 2 (`wit-bindgen`) Patterns

#### Embassy Cooperative Embedded Task (`#![no_std]`)
```rust
// Inside an embedded firmware crate using `embassy-executor` + `embassy-time` + `defmt`:
// #[embassy_executor::task]
// async fn blink_task(mut led: Output<'static>) {
//     loop {
//         led.toggle();
//         defmt::info!("heartbeat tick");
//         embassy_time::Timer::after_millis(500).await;
//     }
// }
```
Keep ISR handlers short: push raw sensor samples into a lock-free `heapless::spsc::Queue` or signal an `embassy_sync::signal::Signal`, and perform protocol framing or state updates inside the async Embassy task.

#### WASI Preview 2 (`wasm32-wasip2`) Component Export
```rust
// wit/plugin.wit:
// package ne4x:plugin@0.1.0;
// world transform {
//     export apply: func(input: list<u8>) -> result<list<u8>, string>;
// }
//
// In src/lib.rs:
// wit_bindgen::generate!({ world: "transform" });
// struct Component;
// impl Guest for Component {
//     fn apply(input: Vec<u8>) -> Result<Vec<u8>, String> {
//         if input.is_empty() { return Err("empty input".into()); }
//         Ok(input)
//     }
// }
// export!(Component);
```

### Target Verification & Size Diagnostics Checklist
| Target | Verification Command | Key Pitfall Guarded |
| --- | --- | --- |
| Host (`std`) | `cargo test --all-features` | Core logic, property tests, `#[cfg(all(test, feature = "std"))]` |
| Bare-metal (`no_std` + `heapless`) | `cargo check --no-default-features --features heapless,libm --target thumbv7em-none-eabihf` | Catches accidental `std`/`alloc` imports and missing `portable-atomic` |
| `no_std` + `alloc` | `cargo check --no-default-features --features alloc,libm` | Verifies `extern crate alloc;` imports across modules |
| WebAssembly (`wasm32`) | `cargo build --release --no-default-features --features alloc,libm,wasm --target wasm32-unknown-unknown` | Catches `std::thread::sleep`/`fs` traps & Rust 1.96+ undefined-symbol link errors |
| Binary size audit | `twiggy top app.wasm` / `wasm-opt -Oz` / `cargo bloat --release` | Identifies `core::fmt` panic strings or heavy monomorphized generics |

### Custom Allocator &Panic-Handler Hygiene (`#![no_std]`)
- **Custom global allocator (`#![no_std]` + `alloc`):** When an embedded firmware crate needs dynamic allocation, register `#[global_allocator] static HEAP: embedded_alloc::LlffHeap = ...` at the binary crate root (never inside a reusable library crate!), and initialize its memory region once before first use.
- **Rust 1.100 `core::alloc::Allocator`:** Prefer parameterizing specialized arena/pool containers via `Vec<T, A>` / `Box<T, A>` (`Allocator` trait) where fixed-region arenas prevent heap fragmentation without mutating global allocator state.
- **Panic handler ownership:** Libraries marked `#![no_std]` MUST NOT define `#[panic_handler]` (that belongs exclusively to the final firmware binary crate, e.g., `panic-halt`, `panic-probe` for `defmt`, or `panic-reset`). Defining a panic handler inside a library crate breaks linking whenever any downstream binary crate depends on it.

### WebAssembly Memory & Host Interop Guardrails
1. **Minimize JS <-> Wasm boundary crossings:** Batch byte slices (`&[u8]` / `Uint8Array`) or flat typed buffers (`Float64Array`) across `wasm-bindgen` instead of calling per-element JS getters or JSON-serializing large payloads on every tick.
2. **Avoid `std::sync::Mutex` contention on single-threaded Wasm:** On single-threaded `wasm32-unknown-unknown`, blocking locks cannot be woken by another thread and will deadlock immediately if re-entered; use `RefCell` / `Cell` or message queues, and only use `atomics` builds when explicitly compiling with `+atomics` + `SharedArrayBuffer` workers.
3. **Strip panic strings in release `.wasm`:** Install `console_error_panic_hook` only under `#[cfg(debug_assertions)]` or an opt-in `dev` feature so production `.wasm` binaries stay minimal under `opt-level = "z"` + `panic = "abort"`.

### `Cargo.toml` Cross-Target `.cargo/config.toml` & Linker Tips
Keep target-specific runner and linker settings isolated in `.cargo/config.toml` so host `cargo test` builds stay unaffected:

```toml
# .cargo/config.toml
[target.thumbv7em-none-eabihf]
runner = "probe-rs run --chip STM32F407VGTx"
rustflags = ["-C", "link-arg=-Tlink.x"]

[target.wasm32-unknown-unknown]
# Prefer explicit #[link(wasm_import_module = "...")] over --allow-undefined on Rust 1.96+!
rustflags = []
```

### Dual-Target Design Summary
- Keep `src/` pure `core` + optional `alloc` (`extern crate alloc;`), avoiding `std::` imports except behind `#[cfg(feature = "std")]`.
- Replace `static mut` peripheral/ISR flags with `portable_atomic::Atomic*` or `embassy_sync` / `critical_section::Mutex<RefCell<...>>`.
- Validate `std`, `alloc`, `heapless`, and `wasm32` feature combinations separately in CI (`cargo hack check --feature-powerset` or explicit per-target matrix), because Cargo feature unification in local workspace checks masks missing `#[cfg(feature = ...)]` gates.

### Stack Usage, DMA Alignment, and Interrupt Safety (`#![no_std]`)
Embedded MCUs often run with 2 KB–16 KB task stacks and strict DMA buffer alignment:
1. **Keep stack frames small:** Avoid allocating large `[u8; 4096]` scratch buffers on the stack inside `async fn` Embassy tasks (every local buffer across `.await` inflates the static `Future` state machine size!). Store large DMA/ring buffers in `static` `StaticCell` or fixed `heapless` pools.
2. **DMA / Peripheral alignment:** Annotate DMA transfer buffers with `#[repr(align(4))]` or `#[repr(align(32))]` (for cache-line alignment on Cortex-M7) and insert compiler/hardware fences (`core::sync::atomic::compiler_fence`) per HAL DMA contract.
3. **Never block inside interrupts (ISRs):** Interrupt handlers must execute in microseconds, avoid busy-wait loops, and communicate via lock-free `heapless::spsc::Queue` or `Atomic*` flags.
4. **Prevent priority inversion:** When sharing peripherals across interrupt priorities in RTIC, rely on Stack Resource Policy ceiling priorities instead of spinning locks.

### `wasm-bindgen` Type Mapping & Error Ergonomics
| Rust Type (`#[wasm_bindgen]`) | JavaScript / TypeScript Side | Notes |
| --- | --- | --- |
| `&[u8]` / `Vec<u8>` | `Uint8Array` | Fast bulk byte copy across linear memory |
| `String` / `&str` | `string` (UTF-16 <-> UTF-8) | Avoid per-character/per-row JS calls in hot loops |
| `Result<T, JsError>` | Returns `T` or throws JS `Error` | Always prefer `Result<..., JsError>` over `unwrap()` (prevents Wasm trap abort) |
| `#[wasm_bindgen(getter_with_clone)]` | Struct property getter | Required for `String`/`Vec` fields exposed on exported structs |
| `js_sys::Uint8Array::view(&slice)` | Zero-copy read view | Unsafe lifetime contract: JS must not retain the view if Wasm linear memory grows (`Vec::push`)! |

### Static Task Pools & `core::error::Error` in `#![no_std]`
```rust
// Zero-alloc static error enum implementing core::error::Error (stable since Rust 1.81)
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[non_exhaustive]
pub enum DriverError {
    BusBusy,
    Timeout,
    ChecksumMismatch,
}

impl core::fmt::Display for DriverError {
    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {
        match self {
            Self::BusBusy => f.write_str("bus busy"),
            Self::Timeout => f.write_str("operation timed out"),
            Self::ChecksumMismatch => f.write_str("checksum mismatch"),
        }
    }
}

impl core::error::Error for DriverError {}
```
