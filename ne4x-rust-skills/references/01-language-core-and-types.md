# Language Core, Ownership, and Type-Driven Design

Idiomatic ownership, lifetimes, trait dispatch, typestate modeling, and modern Rust Edition 2024 through Rust 1.100 language features.

## Table of Contents
1. [Ownership, Borrowing, and Interior Mutability](#1-ownership-borrowing-and-interior-mutability)
2. [Lifetimes and Edition 2024 Precise Capturing](#2-lifetimes-and-edition-2024-precise-capturing)
3. [Edition 2024 and Rust 1.85-1.100 Language Upgrades](#3-edition-2024-and-rust-185-1100-language-upgrades)
4. [Traits, Generics, GATs, and Dispatch Selection](#4-traits-generics-gats-and-dispatch-selection)
5. [Type-Driven Design, Typestate, and `PhantomData` Variance](#5-type-driven-design-typestate-and-phantomdata-variance)
6. [Zero-Copy Text, Collections, and Common Compiler Errors](#6-zero-copy-text-collections-and-common-compiler-errors)

---

## 1. Ownership, Borrowing, and Interior Mutability

Rust enforces **aliasing XOR mutability**: either any number of shared references (`&T`) or one exclusive mutable reference (`&mut T`). Never silence borrow-checker rejections with `.clone()` or `unsafe` before analyzing ownership boundaries.

| Need | Prefer | Avoid | Why |
| --- | --- | --- | --- |
| Read-only string or slice input | `&str`, `&[T]`, `impl AsRef<Path>` | `&String`, `&Vec<T>`, `String` | Accepts borrowed and owned callers without allocation |
| Conditional mutation / zero-copy | `Cow<'a, str>`, `Cow<'a, [T]>` | Unconditional `.to_owned()` | Defers heap allocation until mutation actually occurs |
| Heap ownership / recursive type / trait object | `Box<T>`, `Box<dyn Trait>` | Raw pointers or `Rc` when single-owner suffices | Zero reference-counting overhead |
| Single-thread shared ownership | `Rc<T>` (`Weak<T>` to break cycles) | `Arc<T>` in `!Send` single-thread graphs | Avoids atomic instructions |
| Cross-thread shared ownership | `Arc<T>` (`Weak<T>` for backlinks) | Global `static mut` | Thread-safe refcount without data races |
| Single-thread interior mutability (`Copy`) | `Cell<T>` | `RefCell<T>` | Zero runtime borrow flags |
| Single-thread interior mutability (non-`Copy`) | `RefCell<T>` | `Mutex<T>` on single thread | Cheaper runtime check; keep borrows short to avoid `BorrowMutError` panic |
| Multi-thread shared mutable state | `Atomic*`, `Mutex<T>`, `RwLock<T>` | `RefCell<T>` (won't compile) or `static mut` (UB) | Compiler-verified `Sync` synchronization |
| Custom arena / specialized heap allocation | `Vec<T, A>` / `Box<T, A>` (`Allocator` trait, 1.100+) | Transmuted raw buffers | Type-safe allocator parameterization |

### Smart Pointer Memory & Cost Summary

| Type | Heap Allocs | Overhead / Word Count | Thread-Safe | Borrow Check |
| --- | --- | --- | --- | --- |
| `Box<T>` | 1 (unless ZST) | 1 pointer (2 if `T: ?Sized`) | Yes if `T: Send/Sync` | Compile-time |
| `Rc<T>` | 1 (`T` + strong/weak counts) | 1 pointer + 2 `usize` | No (`!Send`, `!Sync`) | Compile-time (shared immutable) |
| `Arc<T>` | 1 (`T` + atomic counts) | 1 pointer + 2 `AtomicUsize` | Yes if `T: Send + Sync` | Compile-time (shared immutable) |
| `Cell<T>` | None | 0 bytes | `Send` if `T: Send`, `!Sync` | None (`get`/`set` moves/copies) |
| `RefCell<T>` | None | 1 `isize` borrow state | `Send` if `T: Send`, `!Sync` | Runtime panics on aliasing violation |
| `Mutex<T>` | OS-dependent (none on Linux futex) | Lock word + poison flag | `Sync` if `T: Send` | Runtime blocking |

### Split Borrows Instead of `RefCell`
When borrowing two disjoint fields of a struct simultaneously, pass `&mut self.field_a` and `&self.field_b` directly to free functions or helper methods instead of passing `&mut self`.

```rust
pub struct Config {
    pub enabled: bool,
}

pub struct Metrics {
    pub count: u64,
}

pub struct Engine {
    config: Config,
    metrics: Metrics,
}

impl Engine {
    pub fn process(&mut self, item: &str) {
        // Disjoint field borrow succeeds without RefCell or cloning Config.
        Self::record(&self.config, &mut self.metrics, item);
    }

    fn record(config: &Config, metrics: &mut Metrics, item: &str) {
        if config.enabled && !item.is_empty() {
            metrics.count += 1;
        }
    }
}
```

---

## 2. Lifetimes and Edition 2024 Precise Capturing

### Elision Rules
1. Each elided input reference parameter receives a distinct lifetime.
2. If there is exactly one input lifetime parameter, it is assigned to all elided output lifetimes.
3. If `&self` or `&mut self` is present, its lifetime is assigned to all elided output lifetimes.

### Edition 2024 RPIT Lifetime Capture (`use<..>`)
In Rust 2024, `-> impl Trait` (RPIT) captures **all** in-scope generic type and lifetime parameters by default. If a method takes `&self` only for configuration lookup while returning an iterator over `buffer: &'buf [T]`, add `+ use<'buf, T>` so callers can drop or mutate `self` while iterating.

```rust
pub struct Filter {
    min_len: usize,
}

impl Filter {
    /// Borrows `items` for `'buf`, NOT `&self`.
    pub fn matching<'buf, T: AsRef<str>>(
        &self,
        items: &'buf [T],
    ) -> impl Iterator<Item = &'buf T> + use<'buf, T> {
        let min_len = self.min_len;
        items.iter().filter(move |s| s.as_ref().len() >= min_len)
    }
}
```

### `if let` and Tail Expression Temporary Scopes (Edition 2024)
In Edition 2024, temporaries created inside `if let` scrutinees drop **before** entering the `else` branch, and block tail-expression temporaries drop earlier in a more consistent order. This eliminates subtle lock-deadlock bugs where a `MutexGuard` temporary in `if let Some(v) = map.lock().unwrap().get(&k)` stayed alive inside `else`.

---

## 3. Edition 2024 and Rust 1.85-1.100 Language Upgrades

| Release | Feature / Change | Practical Guidance |
| --- | --- | --- |
| **1.85 (Ed. 2024)** | `async \|\|` closures & `AsyncFn*` traits | Prefer `AsyncFn` / `AsyncFnMut` / `AsyncFnOnce` over `Fn(&T) -> Fut`; supports borrowing captured state across `.await` |
| **1.85 (Ed. 2024)** | `#[diagnostic::do_not_recommend]` | Hide noisy blanket impls from compiler error hints in libraries |
| **1.85 (Ed. 2024)** | `Future` and `IntoFuture` in prelude | No manual import needed in Edition 2024 crates |
| **1.85 (Ed. 2024)** | `IntoIterator` for `Box<[T]>` | Iterate owned boxed slices directly with `for x in boxed_slice` |
| **1.86** | Trait upcasting (`&dyn Sub` -> `&dyn Super`) | Coerce subtrait objects directly without `as_super()` boilerplate |
| **1.86** | `get_disjoint_mut` on slices and `HashMap` | Mutably borrow multiple distinct keys/indices simultaneously without `split_at_mut` |
| **1.88** | `let` chains in `if` and `while` | Flatten nested `if let` / `match` pyramids: `if let Some(a) = x && let Ok(b) = parse(a) && b > 0` |
| **1.89** | Inferred const generic args (`_`) | Write `matrix::<_, 4>()` instead of repeating inferable const parameters |
| **1.94** | `slice::array_windows::<N>()` | Fixed-size compile-time window slices (`[&T; N]` / `[T; N]`) with zero bounds checks inside loop |
| **1.95** | `core::cfg_select!` & `if let` match guards | Replace `cfg-if` crate with `cfg_select!`; write `Some(x) if let Ok(y) = f(x) => ...` |
| **1.96** | `core::range::{Range, RangeInclusive}` | `Copy`-able range structs (`IntoIterator` instead of `Iterator`); use `impl RangeBounds<T>` in public APIs |
| **1.99** | `Vec::into_parts` / `from_parts`, `String::from_utf8_lossy_owned` | Safe decomposition/reconstruction without manual `ManuallyDrop` pointer dances |
| **1.100** | Never type `!` stabilized everywhere | Write `Result<T, !>`, `Result<!, E>`; `Infallible` is now an alias for `!` |
| **1.100** | `core::mem::DropGuard` & `Allocator` | Scoped panic/early-return rollback without external `scopeguard` crate |

### Modern Idiom Examples (1.88 - 1.100)
```rust
use core::cfg_select;
use core::mem::DropGuard;

pub fn parse_batch(out: &mut Vec<u32>, raw: &[&str]) -> Result<(), core::num::ParseIntError> {
    let start_len = out.len();
    let mut guard = DropGuard::new(out, move |v| v.truncate(start_len));
    for s in raw {
        guard.push(s.parse()?);
    }
    DropGuard::dismiss(guard);
    Ok(())
}

pub fn accept_positive(opt: Option<&str>) -> Option<u32> {
    if let Some(s) = opt
        && let Ok(n) = s.trim().parse::<u32>()
        && n > 0
    {
        Some(n)
    } else {
        None
    }
}

cfg_select! {
    target_os = "linux" => { pub const PLATFORM_TAG: &str = "linux"; }
    windows => { pub const PLATFORM_TAG: &str = "windows"; }
    _ => { pub const PLATFORM_TAG: &str = "other"; }
}
```

---

## 4. Traits, Generics, GATs, and Dispatch Selection

| Mechanism | Cost | Binary Size | Use When |
| --- | --- | --- | --- |
| Generics `<T: Trait>` / `impl Trait` | Zero runtime indirection; inlined | Larger (monomorphized per `T`) | Hot paths, small finite callers, static known types |
| Closed `enum` dispatch | Direct branch / jump table | Minimal | Fixed domain variants (`Transport::Tcp \| Transport::Quic`); fastest & easiest to reason about |
| Trait objects `Box<dyn Trait>` / `&dyn Trait` | Vtable pointer + indirect call | Minimal codegen | Heterogeneous collections, plugin boundaries, reducing compile times across deep layers |

### Dyn Compatibility (Object Safety), RPITIT, and GATs vs `AsyncFn*`
- Native `async fn` in traits and RPITIT (`fn items(&self) -> impl Iterator<Item = &str>`) are stable without `#[async_trait]`.
- Because traits returning `impl Trait` or `async fn` are **not dyn-compatible** for `dyn Trait` erasure, use `trait-variant` / `#[async_trait]` or manual `Pin<Box<dyn Future<...> + Send>>` **only** when runtime `Box<dyn MyTrait>` polymorphism is genuinely required.
- Use **Generic Associated Types (GATs)** (`type Item<'a> where Self: 'a;`) for lending iterators or zero-copy streaming parsers that yield borrows tied to `&mut self`. For async callbacks that borrow captures across `.await`, prefer Rust 1.85+ `AsyncFn` / `AsyncFnMut` / `AsyncFnOnce` over manual GAT/HRTB future bounds.
- Respect the **orphan rule**: wrap foreign types in a local `struct Wrapper(ForeignType);` newtype when implementing foreign traits.

```rust
pub trait LendingParser {
    type Token<'a> where Self: 'a;
    fn next_token(&mut self) -> Option<Self::Token<'_>>;
}
```

---

## 5. Type-Driven Design, Typestate, and `PhantomData` Variance

1. **Parse, don't validate:** Convert raw strings/numbers at trust boundaries (`Email::try_from`, `NonZeroU64`, `Port`) so downstream code relies on verified types instead of defensive re-checks.
2. **Enums over boolean flags:** Replace `(is_connected: bool, is_retrying: bool, error: Option<String>)` with an algebraic `enum State { Disconnected, Connecting { attempt: u32 }, Connected { session: SessionId }, Failed { reason: String } }`.
3. **Typestate for compile-time protocol enforcement:** Parameterize structs with zero-sized marker types so invalid call sequences fail at compile time with zero runtime cost:

```rust
use core::marker::PhantomData;

pub struct Draft;
pub struct Signed;

pub struct Envelope<State> {
    payload: Vec<u8>,
    signature: Option<[u8; 32]>,
    _state: PhantomData<State>,
}

impl Envelope<Draft> {
    #[must_use]
    pub fn new(payload: Vec<u8>) -> Self {
        Self { payload, signature: None, _state: PhantomData }
    }

    #[must_use]
    pub fn sign(self, sig: [u8; 32]) -> Envelope<Signed> {
        Envelope { payload: self.payload, signature: Some(sig), _state: PhantomData }
    }
}

impl Envelope<Signed> {
    pub fn transmit(self) -> Vec<u8> {
        // Guaranteed signed at compile time; signature is always Some.
        self.payload
    }
}
```

### `PhantomData` Variance & Drop-Check Quick Reference

| Marker Type | Variance over `'a` / `T` | Ownership / Drop-Check | Typical Use |
| --- | --- | --- | --- |
| `PhantomData<T>` | Covariant | Acts as owning `T` (`#[may_dangle]` aware) | Smart pointers / raw owning handles (`Box`-like) |
| `PhantomData<&'a T>` | Covariant over `'a` and `T` | Shared borrow | Slices, iterators over raw pointers |
| `PhantomData<&'a mut T>` | Covariant over `'a`, **Invariant** over `T` | Mutable borrow | Mutable iterators / cursors |
| `PhantomData<fn(T)>` | **Contravariant** over `T` | No ownership | Consumers / callbacks / typestate markers without drop coupling |
| `PhantomData<fn() -> T>` | Covariant over `T` | No ownership (`Send`/`Sync` unaffected by `!Send` `T` if wrapped) | Typestate tags and unit markers |
| `PhantomData<*mut T>` | **Invariant** over `T` | No ownership; marks `!Send + !Sync` | Raw FFI handle preventing accidental cross-thread send |

---

## 6. Zero-Copy Text, Collections, and Common Compiler Errors

- **Zero-copy text normalization (`Cow<'a, str>`):** Borrow untouched input `&str` in the common path and allocate `String` only when escaping/rewriting is needed.
- **Collection choice:** Default to `Vec<T>`; use `VecDeque<T>` for FIFO queues; `HashMap<K, V>` for O(1) lookup (`FxHashMap`/`AHashMap` for trusted non-adversarial hot keys); `BTreeMap<K, V>` for sorted range scans.
- **Zero-cost iterators over manual indexing:** Iterator chains (`iter().filter().map().collect()`) elide bounds checks and auto-vectorize cleanly. Use `write!(&mut buf, ...)` into a pre-allocated `String` (`String::with_capacity`) instead of `format!()` inside loops.

| Error / Symptom | Root Cause | Idiomatic Fix |
| --- | --- | --- |
| `E0382`: borrow/use of moved value | Value moved into function, closure, or loop | Borrow `&T` / `&mut T`, pass slice, or compute key before move |
| `E0502` / `E0499`: conflicting mutable & immutable borrows | Holding borrow on whole `self` or collection while mutating | Split struct fields, use `get_disjoint_mut` (1.86+), or index/collect keys first |
| `E0597`: borrowed value does not live long enough | Returning reference to local variable or temporary | Return owned value (`String`/`Vec`), pass caller buffer, or extend input lifetime |
| `E0277`: trait bound not satisfied (`Send`, `Sync`, `Dyn`) | Non-`Send` type (`Rc`, `RefCell`, `MutexGuard`) crosses thread/`.await` | Replace `Rc` with `Arc`, drop `MutexGuard` before `.await`, or add `+ Send` bound |
| RPIT lifetime error after migrating to Edition 2024 | `-> impl Trait` now captures all generics by default | Add `+ use<'a, T>` to exclude unreferenced lifetimes/types |

### Zero-Copy `TryFrom` + `Cow<'a, str>` Pattern
```rust
use std::borrow::Cow;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct NormalizedSlug<'a>(Cow<'a, str>);

impl<'a> TryFrom<&'a str> for NormalizedSlug<'a> {
    type Error = &'static str;

    fn try_from(raw: &'a str) -> Result<Self, Self::Error> {
        if raw.is_empty() {
            return Err("slug cannot be empty");
        }
        if raw.bytes().all(|b| matches!(b, b'a'..=b'z' | b'0'..=b'9' | b'-')) {
            return Ok(Self(Cow::Borrowed(raw))); // Zero allocation on already-clean input
        }
        let lowered: String = raw
            .chars()
            .map(|c| if c.is_ascii_alphanumeric() { c.to_ascii_lowercase() } else { '-' })
            .collect();
        Ok(Self(Cow::Owned(lowered)))
    }
}
```
