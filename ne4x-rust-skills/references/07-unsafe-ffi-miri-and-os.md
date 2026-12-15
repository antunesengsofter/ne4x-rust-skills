# Unsafe Rust, FFI, Miri, Bindgen, and Windows Interop

Soundness invariants, Edition 2024 `unsafe` syntax, Rust 1.99-1.100 pointer/ZST/C-variadic APIs, Miri (Stacked & Tree Borrows), `bindgen`/`cbindgen`, and `windows-rs` architecture.

## Table of Contents
1. [Unsafe Discipline and Edition 2024 Rules](#1-unsafe-discipline-and-edition-2024-rules)
2. [Sound Pointer Provenance, Rollback, ZSTs, and Rust 1.99-1.100 APIs](#2-sound-pointer-provenance-rollback-zsts-and-rust-199-1100-apis)
3. [C FFI, Variadics, and `bindgen` / `cbindgen`](#3-c-ffi-variadics-and-bindgen--cbindgen)
4. [Miri Verification Workflow, Aliasing Diagnosis, and Limits](#4-miri-verification-workflow-aliasing-diagnosis-and-limits)
5. [Windows Interop (`windows-rs`, `windows-sys`, `windows-bindgen`)](#5-windows-interop-windows-rs-windows-sys-windows-bindgen)

---

## 1. Unsafe Discipline and Edition 2024 Rules

Use `unsafe` ONLY for FFI boundaries, unavoidable low-level memory/SIMD primitives, or profiled hot spots where safe code has proven overhead. Never use `unsafe` to bypass lifetimes or borrow checks.

### Mandatory Edition 2024 Changes
- **Enable `#![deny(unsafe_op_in_unsafe_fn)]`** (warn-by-default in Edition 2024): declaring `unsafe fn` documents the **caller's preconditions**, while every unsafe operation inside the body MUST be wrapped in an explicit `unsafe { ... }` block with a `// SAFETY:` comment explaining why the preconditions hold.
- **`unsafe extern` blocks:** Write `unsafe extern "C" { ... }`. Mark items `safe fn` ONLY if genuinely sound for all bit-patterns/inputs.
- **Unsafe attributes:** Write `#[unsafe(no_mangle)]`, `#[unsafe(export_name = "...")]`, `#[unsafe(link_section = "...")]`, and `#[unsafe(naked)]`.
- **`static mut` references denied:** Replace `static mut` with `Atomic*`, `Mutex`, `RwLock`, `OnceLock`/`LazyLock`, or `SyncUnsafeCell` (with explicit synchronization proof).
- **`std::env::set_var` / `remove_var` are `unsafe fn`:** Multi-threaded `getenv` races cause UB; configure child processes via `Command::env` instead.

```rust
#![deny(unsafe_op_in_unsafe_fn)]

unsafe extern "C" {
    fn c_hash(ptr: *const u8, len: usize) -> u64;
}

/// # Safety
/// - `ptr` must be non-null and valid for reads of `len` initialized bytes.
/// - `len` must not exceed `isize::MAX`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn rust_hash_wrapper(ptr: *const u8, len: usize) -> u64 {
    if ptr.is_null() || len > isize::MAX as usize {
        return 0;
    }
    // SAFETY: Caller guarantees `[ptr, ptr + len)` is initialized and immutable for this call.
    unsafe { c_hash(ptr, len) }
}
```

---

## 2. Sound Pointer Provenance, Rollback, ZSTs, and Rust 1.99-1.100 APIs

| Legacy / Fragile Pattern | Modern Sound Replacement | Why |
| --- | --- | --- |
| `Box::leak` followed later by `Box::from_raw` | `Box::into_non_null` / `Box::from_non_null` (1.99+) or `Box::into_raw` / `Box::from_raw` | Rust 1.99 explicitly warns against round-trip un-leaking after `Box::leak` because `&'static mut` semantics break future compiler optimizations and custom allocators |
| `mem::transmute::<(), Zst>(())` or `MaybeUninit::<Zst>::uninit().assume_init()` | `core::mem::conjure_zst::<Zst>()` (1.100+, `unsafe`) | Dedicated API for zero-sized types; **never** conjure capability/lifetime tokens like PyO3's `Python<'py>` |
| `Vec::set_len` before element init | `Box::new_uninit_slice` + `MaybeUninit::write` + `DropGuard` (1.100+) | Panics or `?` mid-init otherwise drop uninitialized memory (instant UB) |
| `mem::size_of_val(&*raw_ptr)` | `Layout::for_value_raw` / `mem::size_of_val_raw` / `align_of_val_raw` (1.99+) | Computes size/alignment from raw pointer without creating an invalid reference |
| Casting `ptr as usize` -> `addr as *const T` | Strict Provenance (`ptr.with_addr(...)`, `NonNull`) | Preserves allocation provenance under `-Zmiri-strict-provenance` and CHERI |

### Runnable FFI Handle Transfer + `DropGuard` Partial-Init Rollback
```rust
use core::mem::{DropGuard, MaybeUninit};
use core::ptr::NonNull;

pub fn into_ffi_handle<T>(val: T) -> NonNull<T> {
    Box::into_non_null(Box::new(val))
}

/// # Safety
/// `handle` must come from `into_ffi_handle`, never be aliased, and be freed once.
pub unsafe fn free_ffi_handle<T>(handle: NonNull<T>) {
    // SAFETY: Caller guarantees unique ownership and matching global allocator.
    unsafe { drop(Box::from_non_null(handle)) };
}

pub fn init_slice_rollback<T, E>(
    len: usize,
    mut init_elem: impl FnMut(usize) -> Result<T, E>,
) -> Result<Box<[T]>, E> {
    struct State<T> {
        storage: Box<[MaybeUninit<T>]>,
        init: usize,
    }
    let state = State { storage: Box::new_uninit_slice(len), init: 0 };
    let mut guard = DropGuard::new(state, |mut s| {
        for slot in &mut s.storage[..s.init] {
            // SAFETY: Only `0..s.init` slots were written via `MaybeUninit::write`.
            unsafe { slot.assume_init_drop() };
        }
    });
    for i in 0..len {
        let val = init_elem(i)?;
        guard.storage[i].write(val);
        guard.init += 1;
    }
    let done = DropGuard::dismiss(guard);
    // SAFETY: All `0..len` slots initialized sequentially with no early exit.
    Ok(unsafe { done.storage.assume_init() })
}
```

---

## 3. C FFI, Variadics, and `bindgen` / `cbindgen`

- **Data Layout & Null-Termination:** Use `#[repr(C)]` for FFI structs (`#[repr(transparent)]` for single-field wrappers). Pass strings via `CStr`/`CString` (fail cleanly on interior NULs) or `(ptr, len)` slices.
- **Unwinding:** Never let a Rust panic unwind across `extern "C"` (instant UB); catch panics with `std::panic::catch_unwind` or return error codes. Use `extern "C-unwind"` only when intentional cross-language unwinding is specified.
- **Rust-Defined C Variadics (1.99+):** Define C variadic functions directly with `unsafe extern "C" fn f(mut args: ...)`, reading arguments via `args.next_arg::<T>()` constrained by `core::ffi::VaArgSafe`.
  ```rust
  /// # Safety
  /// Caller must pass at least two `i32` arguments matching C varargs ABI.
  #[unsafe(no_mangle)]
  pub unsafe extern "C" fn sum_two_varargs(mut args: ...) -> i32 {
      // SAFETY: Caller guarantees two `i32` arguments are present in `VaList`.
      let a = unsafe { args.next_arg::<i32>() };
      // SAFETY: Same precondition for second argument.
      let b = unsafe { args.next_arg::<i32>() };
      a.wrapping_add(b)
  }
  ```
- **`bindgen` / `cbindgen`:** Generate Rust bindings from `.h` headers with `bindgen` inside `build.rs` (writing to `OUT_DIR` with `bindgen::CargoCallbacks`), and verify C headers emitted by `cbindgen` in CI (`cbindgen --verify` or `git diff --exit-code`) so ABI drift never ships silently.

---

## 4. Miri Verification Workflow, Aliasing Diagnosis, and Limits

Miri (`exemplos-codigos/miri-master`) interprets MIR to detect out-of-bounds reads, use-after-free, uninitialized memory, alignment/discriminant/type-invariant violations, data races, memory leaks, and aliasing UB.

### Commands
```sh
rustup +nightly component add miri
# Default Stacked Borrows + Strict Provenance
MIRIFLAGS="-Zmiri-strict-provenance" cargo +nightly miri test
# Modern Tree Borrows aliasing model (fewer false positives on raw pointer casts)
MIRIFLAGS="-Zmiri-tree-borrows -Zmiri-strict-provenance" cargo +nightly miri test
# Vary scheduler interleavings for concurrent code
MIRIFLAGS="-Zmiri-tree-borrows -Zmiri-preemption-rate=0.5 -Zmiri-seed=42" cargo +nightly miri test
```

### Aliasing Failure Diagnosis Table

| Miri Diagnostic | Root Cause | Fix |
| --- | --- | --- |
| `no item granting write/read access (Stacked Borrows)` | Creating `&mut T` or `&T` invalidated a previously derived raw pointer (`&mut` retag popped it) | Keep raw pointers raw (`&raw mut x` / `&raw const x` / `NonNull`) throughout mutations; never round-trip through `&mut` |
| `pointer was exposed / int-to-ptr cast` | Casting `*const T as usize` and back lost provenance | Use Strict Provenance APIs (`ptr.with_addr(...)`, `NonNull`, `Box::into_non_null`) |
| `memory leaked` | Forgotten `Box`/`Arc` cycle or un-freed FFI handle in test | Free every handle in test teardown (`free_ffi_handle`) |
| `unsupported operation: foreign function` | Miri cannot run C FFI / `libpython` / OS sockets | Isolate pure-Rust core kernels in a testable crate; gate foreign tests with `#[cfg_attr(miri, ignore)]` |

### Explicit Miri Boundaries (Never Claim Full Soundness from Miri Alone)
1. **No arbitrary C FFI / `libpython` / OS sockets:** Verify C/Python boundaries with ASan/UBSan/TSan and integration tests.
2. **Dynamic paths only:** Unexercised branches (`len == 0`, misaligned input, panic unwind) remain unverified unless covered by tests.
3. **Deterministic isolation:** By default Miri stubs RNG/env/clocks (`-Zmiri-disable-isolation` opts out); never use Miri output for real crypto keys.
4. **Weak-memory atomics:** Verify complex lock-free atomic algorithms exhaustively with `loom`.

---

## 5. Windows Interop (`windows-rs`, `windows-sys`, `windows-bindgen`)

- **`windows-sys`:** Zero-overhead raw `extern "system"` Win32 bindings without COM wrappers; fastest compile times for thin wrappers. Wrap raw `HANDLE`s in a `Drop` RAII struct that ignores `INVALID_HANDLE_VALUE` / null before calling `CloseHandle`.
- **`windows` / `windows-core`:** Idiomatic RAII COM/WinRT projections (`Result<T>` from `HRESULT`, automatic `AddRef`/`Release`, zero-cost `Deref` to default COM interface; cast only to non-default parent interfaces).
- **Minimal Bindings (`windows-bindgen`):** Generate focused `bindings.rs` with `--flat` rather than compiling huge feature trees of `windows`.
- **ABI Discipline:** Preserve field packing/alignment; never form aligned Rust references to unaligned/packed struct fields (`&raw const` / `read_unaligned`); use `Interface::assume_vtable` for COM vtable loads.

### Safe `CStr` / `CString` & `bindgen` / `cbindgen` Integration

```rust
use core::ffi::c_char;
use std::ffi::{CStr, CString};

unsafe extern "C" {
    fn c_log_message(msg: *const c_char) -> i32;
}

pub fn log_to_c(msg: &str) -> Result<i32, std::ffi::NulError> {
    let c_str = CString::new(msg)?;
    // SAFETY: `c_str` is valid, null-terminated, and outlives the synchronous call.
    Ok(unsafe { c_log_message(c_str.as_ptr()) })
}

/// # Safety
/// `ptr` must be null or point to a valid, nul-terminated C string immutable for `'a`.
pub unsafe fn borrow_c_str<'a>(ptr: *const c_char) -> Option<&'a str> {
    if ptr.is_null() {
        return None;
    }
    // SAFETY: Caller guarantees valid nul-terminated string for lifetime `'a`.
    unsafe { CStr::from_ptr(ptr) }.to_str().ok()
}
```

#### Automated `bindgen` (`build.rs`) + `cbindgen` CI Check
```rust
// build.rs (generating Rust FFI bindings into OUT_DIR)
use std::{env, path::PathBuf};

fn main() {
    println!("cargo:rerun-if-changed=include/native.h");
    let out = PathBuf::from(env::var_os("OUT_DIR").expect("OUT_DIR set"));
    let bindings = bindgen::Builder::default()
        .header("include/native.h")
        .parse_callbacks(Box::new(bindgen::CargoCallbacks::new()))
        .generate()
        .expect("generate bindgen bindings");
    bindings.write_to_file(out.join("bindings.rs")).expect("write bindings.rs");
}
```
- When exporting C headers from Rust (`cbindgen`), commit `include/my_crate.h` and verify in CI: `cbindgen --config cbindgen.toml --crate my_crate --output /tmp/gen.h && diff -u include/my_crate.h /tmp/gen.h`.

### Windows RAII `HANDLE` Wrapper (`windows-sys`)
```rust
#[cfg(windows)]
pub mod win_handle {
    use windows_sys::Win32::Foundation::{CloseHandle, HANDLE, INVALID_HANDLE_VALUE};

    pub struct OwnedHandle(HANDLE);

    impl OwnedHandle {
        /// # Safety
        /// `raw` must be an owned Win32 kernel handle (or invalid/null, returning `None`).
        pub unsafe fn from_raw(raw: HANDLE) -> Option<Self> {
            if raw.is_null() || raw == INVALID_HANDLE_VALUE {
                None
            } else {
                Some(Self(raw))
            }
        }
    }

    impl Drop for OwnedHandle {
        fn drop(&mut self) {
            // SAFETY: `self.0` is non-null, not INVALID_HANDLE_VALUE, and uniquely owned.
            unsafe { CloseHandle(self.0) };
        }
    }
}
```

### Unsafe & FFI Pre-Merge Audit Checklist
| Check | Target |
| --- | --- |
| `#![deny(unsafe_op_in_unsafe_fn)]` active at crate root | Every `unsafe fn` separates caller preconditions from inner `unsafe {}` blocks |
| `// SAFETY:` on every `unsafe {}` block; `/// # Safety` on every `pub unsafe fn` | Audits tie each `unsafe` step to checked invariants or caller guarantees |
| Zero `Box::leak` un-leaking, zero `static mut`, zero `std::env::set_var` | Compliant with Edition 2024 and Rust 1.99–1.100 soundness rules |
| `cargo +nightly miri test` with `-Zmiri-tree-borrows -Zmiri-strict-provenance` | Pure-Rust pointer/buffer logic passes under both Stacked and Tree Borrows |
| `catch_unwind` at every `extern "C"` entrypoint | Prevents Rust panics from unwinding across non-Rust C ABI frames |

### `windows-rs` COM Interface Projection & Zero-Cost `Deref`
When calling WinRT/COM APIs via the `windows` crate:
- Classes implement `Deref` to their default COM interface with zero runtime cost; only call `.cast::<IMyNonDefaultInterface>()?` when targeting a non-default or parent interface.
- Keep COM `HRESULT` failures typed as `windows_core::Result<T>` at the boundary and avoid holding `RefCell`/render locks across COM callbacks or `SwapChain::present`.
- On packed Win32 C structs (`#[repr(C, packed)]`), never take `&packed.field` (creates an unaligned reference -> instant UB); read via `std::ptr::addr_of!(packed.field).read_unaligned()` or `&raw const packed.field`.

### `MaybeUninit` + `from_raw_parts` Alignment & Length Invariants
Before constructing `&[T]` or `&mut [T]` from raw FFI pointers (`std::slice::from_raw_parts`):
1. `ptr` MUST be non-null and aligned to `align_of::<T>()` even when `len == 0` (use `NonNull::<T>::dangling().as_ptr()` for empty slices, never `0 as *const T`).
2. `len * size_of::<T>()` MUST be `<= isize::MAX` and lie within a single contiguous allocated object.
3. All `len` elements MUST be initialized and satisfy `T`'s validity invariants (no uninitialized bytes, no invalid `bool`/`enum` discriminants).
