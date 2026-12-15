# API Design Guidelines and Cargo Workspace Engineering

Official Rust API Guidelines (`C-*`), Cargo workspaces, resolver v3, MSRV enforcement, native `[lints.cargo]`, supply-chain cooldowns, and cache-preserving CI warnings.

## Table of Contents
1. [Official Rust API Guidelines Checklist](#1-official-rust-api-guidelines-checklist)
2. [Sealed Traits, Builders, and `RangeBounds` Patterns](#2-sealed-traits-builders-and-rangebounds-patterns)
3. [Cargo Workspaces and Resolver v3](#3-cargo-workspaces-and-resolver-v3)
4. [Workspace Lints, Rust 1.97 Warnings, and Rust 1.100 Cargo Lints](#4-workspace-lints-rust-197-warnings-and-rust-1100-cargo-lints)
5. [Feature Flag Hygiene, MSRV, and Supply-Chain Cooldowns](#5-feature-flag-hygiene-msrv-and-supply-chain-cooldowns)
6. [Build Scripts (`build.rs`), Profiles, and Faster Compiles](#6-build-scripts-buildrs-profiles-and-faster-compiles)

---

## 1. Official Rust API Guidelines Checklist

Every public library crate should satisfy the canonical API Guidelines (`exemplos-codigos/api-guidelines-master`):

| Category | Rule ID | Concrete Requirement |
| --- | --- | --- |
| **Naming** | `C-CASE`, `C-CONV`, `C-GETTER` | `UpperCamelCase` types/traits, `snake_case` fns/modules, `SCREAMING_SNAKE_CASE` consts; `as_` (cheap borrow), `to_` (expensive/owned), `into_` (consuming move); getters omit `get_` prefix (`fn name(&self) -> &str`) |
| **Iterators** | `C-ITER`, `C-ITER-TY` | Provide `iter`, `iter_mut`, `into_iter` returning named types `Iter`, `IterMut`, `IntoIter` |
| **Interoperability** | `C-COMMON-TRAITS`, `C-CONV-TRAITS`, `C-SEND-SYNC` | Eagerly derive/impl `Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Hash, Default, Copy` where valid; impl `From`/`TryFrom` (never `Into` directly), `AsRef`/`AsMut`; preserve `Send + Sync` |
| **Serde** | `C-SERDE` | Gate `Serialize`/`Deserialize` behind an optional `serde` feature (`dep:serde`) |
| **Errors** | `C-GOOD-ERR` | Concrete `Error` implementing `core::error::Error + Send + Sync + 'static`; lowercase `Display` without trailing period |
| **Predictability** | `C-DEREF`, `C-CTOR`, `C-NO-OUT` | Implement `Deref` ONLY for smart pointers (never to emulate inheritance on structs/newtypes); return values directly instead of out-parameters; static constructors (`new`, `with_*`) |
| **Type Safety** | `C-NEWTYPE`, `C-CUSTOM-TYPE`, `C-BUILDER`, `C-BITFLAG` | Wrap domain primitives in newtypes; replace `bool` mode args with explicit 2-variant enums; use `bitflags` for flag sets; use builders for complex configs |
| **Dependability** | `C-DTOR-FAIL`, `C-DTOR-BLOCK` | Destructors (`Drop`) must NEVER panic or block indefinitely; offer explicit fallible `close()` / async `shutdown()` alongside best-effort `Drop` |
| **Future Proofing** | `C-SEALED`, `C-STRUCT-PRIVATE`, `#[non_exhaustive]` | Keep fields private; seal internal extension traits (`mod sealed { pub trait Sealed {} }`); mark public enums and option structs `#[non_exhaustive]` |
| **Documentation** | `C-CRATE-DOC`, `C-EXAMPLE`, `C-FAILURE` | Crate-level docs + examples using `?` (never `unwrap()`); document `# Errors`, `# Panics`, and `# Safety` |

---

## 2. Sealed Traits, Builders, and `RangeBounds` Patterns

### Sealed Trait + `#[non_exhaustive]` Options Builder
Sealing a trait prevents downstream crates from implementing it, letting library maintainers add required methods in minor versions without SemVer breakage. Keeping struct fields private and marking config structs `#[non_exhaustive]` preserves the same SemVer freedom.

```rust
mod sealed {
    pub trait Sealed {}
}

#[diagnostic::on_unimplemented(
    message = "`{Self}` is not a built-in transport codec",
    label = "use one of the codecs exported by `my_crate::codec`"
)]
pub trait Codec: sealed::Sealed + Send + Sync {
    fn id(&self) -> &'static str;
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
#[non_exhaustive]
pub enum FlushMode {
    #[default]
    Batched,
    Immediate,
}

#[derive(Debug, Clone, PartialEq, Eq)]
#[non_exhaustive]
pub struct ClientOptions {
    max_in_flight: usize,
    flush_mode: FlushMode,
}

impl Default for ClientOptions {
    fn default() -> Self {
        Self { max_in_flight: 128, flush_mode: FlushMode::Batched }
    }
}

impl ClientOptions {
    #[must_use]
    pub fn builder() -> ClientOptionsBuilder {
        ClientOptionsBuilder { inner: Self::default() }
    }

    #[must_use]
    pub const fn max_in_flight(&self) -> usize {
        self.max_in_flight
    }
}

#[derive(Debug)]
#[must_use = "builders do nothing until `.build()` is called"]
pub struct ClientOptionsBuilder {
    inner: ClientOptions,
}

impl ClientOptionsBuilder {
    pub const fn max_in_flight(mut self, n: usize) -> Self {
        self.inner.max_in_flight = n;
        self
    }

    pub const fn flush_mode(mut self, mode: FlushMode) -> Self {
        self.inner.flush_mode = mode;
        self
    }

    pub fn build(self) -> Result<ClientOptions, &'static str> {
        if self.inner.max_in_flight == 0 {
            return Err("max_in_flight must be >= 1");
        }
        Ok(self.inner)
    }
}
```

### `impl RangeBounds<T>` for Public Range APIs
Because Rust 1.96 introduced `Copy` range types (`core::range::Range`, `RangeInclusive`) alongside legacy `core::ops::Range*`, public APIs accepting slices/spans should accept `impl core::ops::RangeBounds<T>` so callers can pass any syntax (`a..b`, `a..=b`, `..b`, `..`) or either range family seamlessly.

```rust
use core::ops::{Bound, RangeBounds};

pub fn slice_window<R: RangeBounds<usize>>(data: &[u8], range: R) -> Option<&[u8]> {
    let start = match range.start_bound() {
        Bound::Included(&s) => s,
        Bound::Excluded(&s) => s.checked_add(1)?,
        Bound::Unbounded => 0,
    };
    let end = match range.end_bound() {
        Bound::Included(&e) => e.checked_add(1)?,
        Bound::Excluded(&e) => e,
        Bound::Unbounded => data.len(),
    };
    data.get(start..end)
}
```

---

## 3. Cargo Workspaces and Resolver v3

For multi-crate projects, use a virtual root `Cargo.toml` (template: [assets/Cargo.workspace.toml](../assets/Cargo.workspace.toml)):
- Set `resolver = "3"` (default when `edition = "2024"`). Resolver v3 inherits v2's target/dev/build feature unification separation **and** makes dependency resolution `rust-version` (MSRV)-aware, preventing Cargo from picking a dependency release that silently bumps MSRV above `[workspace.package].rust-version`.
- Centralize metadata and versions in `[workspace.package]` and `[workspace.dependencies]`, inheriting with `.workspace = true` in member crates.
- Keep `Cargo.lock` committed for **applications, services, CLIs, and multi-crate workspaces** so CI and security audits test deterministic dependency trees (`--locked`). Libraries may run an additional unlocked/minimal-versions CI matrix alongside `--locked` reproducibility.

```toml
# Member Cargo.toml example
[package]
name = "my-core"
version = "0.1.0"
edition.workspace = true
rust-version.workspace = true
license.workspace = true

[lints]
workspace = true
```

---

## 4. Workspace Lints, Rust 1.97 Warnings, and Rust 1.100 Cargo Lints

### Inherited `[workspace.lints]`
Every member crate MUST include `[lints] workspace = true`. Without that stanza in each member `Cargo.toml`, Cargo silently ignores `[workspace.lints]`!

### Cache-Preserving Warning Enforcement (`CARGO_BUILD_WARNINGS=deny`)
- **Anti-pattern:** `RUSTFLAGS="-D warnings"` in CI invalidates Cargo's artifact fingerprint hash for **every crate**, forcing cache misses between local dev and CI `sccache`/`rust-cache`.
- **Modern Fix (Rust 1.97+):** Set `CARGO_BUILD_WARNINGS=deny` in CI (or `[build] warnings = "deny"` only in CI `.cargo/config.toml`). Cargo enforces warning denial without altering compiler codegen fingerprints, preserving build cache hits across `check`, `test`, and `clippy`.
- Note on `linker_messages` (1.97+): Linker stderr is surfaced as a warn-by-default lint (`linker_messages`) separate from the `warnings` group.
- Note on `RUSTDOCFLAGS="-D warnings"`: Safe to set in the doc job because `rustdoc` maintains an independent cache.

### Native `[lints.cargo]` (Rust 1.100+)
Cargo 1.100 stabilized `[lints.cargo]`, including `unused_dependencies = "warn"` (replaces false-positive-prone `rustc` `unused_crate_dependencies` across multi-target packages; note that Cargo checks unused `[dependencies]` only when building all targets in the package, e.g., `--all-targets`).

---

## 5. Feature Flag Hygiene, MSRV, and Supply-Chain Cooldowns

1. **Strictly Additive Features:** Cargo unifies features across the entire build graph. Never define mutually exclusive features like `std` vs `no-std` or `use-foo` vs `use-bar`. Always make features opt-in (`alloc = []`, `std = ["alloc"]`).
2. **Use `dep:` Syntax:** Avoid implicit features from optional dependencies by writing `tokio = { version = "1", optional = true }` paired with `async = ["dep:tokio"]` so users cannot accidentally activate `--features tokio`.
3. **Avoid Unconditional `default-features = true` in Workspaces:** Set `default-features = false` in `[workspace.dependencies]` and enable only required features per crate.
4. **MSRV Enforcement:** Pin `rust-version = "1.XX"` in `[workspace.package]` AND mirror `msrv = "1.XX"` in `clippy.toml` (template: [assets/clippy.toml](../assets/clippy.toml)) so `clippy::incompatible_msrv` catches APIs newer than your declared MSRV. Always run an explicit CI job using that exact MSRV toolchain.
5. **SemVer Checks:** Run `cargo semver-checks` in library CI before publishing minor/patch releases to catch accidental breaking API changes (`pub` field leaks, missing `#[non_exhaustive]`, tightened trait bounds).
6. **Supply-Chain Cooldowns & Publishing:**
   - Use **Cargo `min-publish-age`** (Rust 1.100+) alongside Dependabot/Renovate `cooldown` (`7-14` days) and `cargo-deny` (`deny.toml`, see [12-security-supply-chain-and-deploy.md](./12-security-supply-chain-and-deploy.md)) to mitigate compromised maintainer hijacks.
   - Use **native topological workspace publishing (Rust 1.90+):** `cargo publish --workspace --dry-run` before tagging, and authenticate CI releases via crates.io **OIDC Trusted Publishing**.

---

## 6. Build Scripts (`build.rs`), Profiles, and Faster Compiles

### Deterministic `build.rs` Contract
- **Always emit precise rerun directives:** Every `build.rs` MUST print `println!("cargo:rerun-if-changed=...")` and `println!("cargo:rerun-if-env-changed=...")` so Cargo does not re-run `build.rs` on every source edit.
- **Never mutate source tree:** Write generated files ONLY into `std::env::var("OUT_DIR")` (except committed codegen explicitly verified by CI via `--check` diff gates).

```rust
// build.rs
use std::{env, fs, path::PathBuf};

fn main() {
    println!("cargo:rerun-if-changed=schemas/protocol.json");
    let out_dir = PathBuf::from(env::var_os("OUT_DIR").expect("OUT_DIR set by Cargo"));
    fs::write(out_dir.join("generated_constants.rs"), "pub const PROTO_VER: u32 = 2;\n")
        .expect("write generated code to OUT_DIR");
}
```

### Compile-Time & Profile Tuning
```toml
# Speed up test dependencies (serde, regex, sqlx, crypto) while keeping workspace code fast to compile
[profile.dev.package."*"]
opt-level = 2

[profile.release]
lto = "thin"
codegen-units = 1
strip = "debuginfo"
```
- Rust 1.90+ uses `lld` by default on `x86_64-unknown-linux-gnu`; configure `rustfmt.toml` (`style_edition = "2024"`, see [assets/rustfmt.toml](../assets/rustfmt.toml)) consistently across editors and CI (`cargo fmt --all --check`).
- Run `cargo build --timings` to isolate slow proc-macro or monomorphization crates before tuning profiles.

### Workspace Dependency Inheritance & Minimal Feature Activation Example
```toml
# Workspace root Cargo.toml
[workspace.dependencies]
serde = { version = "1.0", default-features = false, features = ["derive"] }
thiserror = { version = "2.0", default-features = false }
tokio = { version = "1.44", default-features = false }

# Member crate Cargo.toml (activates only what this crate needs)
[features]
default = ["std"]
alloc = []
std = ["alloc", "thiserror/std"]
serde = ["dep:serde", "serde/alloc"]

[dependencies]
thiserror.workspace = true
serde = { workspace = true, optional = true }
```

### Cargo Release & Pre-Publish Checklist
| Check | Command | Purpose |
| --- | --- | --- |
| Format consistency | `cargo fmt --all --check` | Enforces `rustfmt.toml` (`style_edition = "2024"`) |
| Workspace lints + MSRV | `CARGO_BUILD_WARNINGS=deny cargo clippy --workspace --all-targets --all-features --locked` | Catches `incompatible_msrv`, `unused_dependencies`, `undocumented_unsafe_blocks` without cache misses |
| SemVer compatibility | `cargo semver-checks` | Prevents accidental breaking public API changes in minor/patch releases |
| Docs & intra-doc links | `RUSTDOCFLAGS="-D warnings" cargo doc --workspace --no-deps --all-features --locked` | Ensures `# Errors`, `# Panics`, `# Safety`, and links build cleanly |
| Dry-run topological publish | `cargo publish --workspace --dry-run` | Verifies packaging order and manifests across all workspace crates (Rust 1.90+) |

### Public Crate Documentation (`lib.rs`) Standard (`C-CRATE-DOC`, `C-EXAMPLE`, `C-FAILURE`)
```rust
//! Reliable bounded frame encoder for streaming protocols.
//!
//! # Examples
//!
//! ```
//! # fn main() -> Result<(), Box<dyn core::error::Error>> {
//! let opts = my_crate::ClientOptions::builder().max_in_flight(64).build()?;
//! assert_eq!(opts.max_in_flight(), 64);
//! # Ok(())
//! # }
//! ```
#![warn(missing_docs, missing_debug_implementations)]
#![deny(rustdoc::broken_intra_doc_links)]
```
Always use `?` inside doc examples instead of `.unwrap()`, and document `# Errors`, `# Panics`, and `# Safety` sections explicitly on every public fallible, panicking, or `unsafe` function.
