# Macros and Metaprogramming

Declarative macros (`macro_rules!`) with Edition 2024 fragment rules, hygiene (`$crate`), procedural macros (`syn` v2, `quote`, `proc-macro2`), diagnostic attributes, and `trybuild` verification.

## Table of Contents
1. [Decision Matrix: Generics vs `macro_rules!` vs Proc-Macros](#1-decision-matrix-generics-vs-macro_rules-vs-proc-macros)
2. [Declarative Macros (`macro_rules!`) and Edition 2024 Rules](#2-declarative-macros-macro_rules-and-edition-2024-rules)
3. [Macro Hygiene, `$crate::__private`, and Internal `@rule` Dispatch](#3-macro-hygiene-crate__private-and-internal-rule-dispatch)
4. [Procedural Macros (`syn` v2, `quote`, Helper Attributes, `#[proc_macro_attribute]`)](#4-procedural-macros-syn-v2-quote-helper-attributes-proc_macro_attribute)
5. [Diagnostics, Official Macro API Guidelines, and `trybuild` UI Tests](#5-diagnostics-official-macro-api-guidelines-and-trybuild-ui-tests)

---

## 1. Decision Matrix: Generics vs `macro_rules!` vs Proc-Macros

| Need | Choose | Why |
| --- | --- | --- |
| Polymorphic behavior over types | Generics / Traits / `const` fns | Better IDE/rust-analyzer support, type checking, and error messages |
| Repetitive trait impls over primitive tuples/numerics, DSL constructors | `macro_rules!` | Fast compile times, zero extra workspace crate, zero proc-macro dependencies |
| Custom `#[derive(...)]` or attribute parsing over AST structs/enums | Procedural macro crate (`proc-macro = true`) | Full Rust syntax inspection via `syn` v2 |

**Rule:** Exhaust generics, traits, and `macro_rules!` before introducing a procedural macro crate. Every proc-macro crate slows down clean builds (`syn`/`quote`) and complicates IDE expansion.

---

## 2. Declarative Macros (`macro_rules!`) and Edition 2024 Rules

### Edition 2024 Breaking Changes & Strict Checks
1. **Missing fragment specifier is a hard error:** Every metavariable (`$x:expr`, `$t:ty`) MUST declare a fragment specifier; bare `$x` in matchers is rejected.
2. **`expr` matches `const { ... }` and `_`:** In Edition 2024, `$e:expr` includes `const` blocks and `_` expressions (the legacy pre-2024 behavior is `$e:expr_2021`).
3. **Validated `#[macro_export]` (Rust 1.92+):** Invalid arguments to `#[macro_export]` (other than `local_inner_macros`) are rejected.

### Supporting Attributes, Visibility, and Trailing Commas (`C-MACRO-ATTR`, `C-MACRO-VIS`)
```rust
#[macro_export]
macro_rules! define_id {
    ($(#[$meta:meta])* $vis:vis $name:ident) => {
        $(#[$meta])*
        #[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
        #[repr(transparent)]
        $vis struct $name(pub u64);

        impl $crate::IdMarker for $name {}
    };
    ($($(#[$meta:meta])* $vis:vis $name:ident),+ $(,)?) => {
        $(
            $crate::define_id!($(#[$meta])* $vis $name);
        )+
    };
}
```

---

## 3. Macro Hygiene, `$crate::__private`, and Internal `@rule` Dispatch

- **Always prefix internal crate paths with `$crate::`:** Exported macros run in downstream crates that may not import your crate under its original name or import `std`/`core` items. Use `::core::option::Option::Some` / `::core::result::Result` inside expansions so `#![no_std]` callers compile cleanly.
- **Re-export internal runtime dependencies via `$crate::__private`:** If an exported macro expands to code calling `serde` or `tracing`, re-export them from `#[doc(hidden)] pub mod __private { pub use ::serde; }` so callers do not need those crates in their own `Cargo.toml`.
- **Internal `@rule` Helpers (avoid exposing helper macros publicly):** Put private sub-arms inside the same exported `macro_rules!` tagged with `@` (which cannot conflict with Rust identifiers) instead of polluting the crate root with helper macros.

```rust
#[doc(hidden)]
pub mod __private {
    pub use ::core::fmt;
}

#[macro_export]
macro_rules! kv_log {
    (@fmt $dst:expr, $k:ident = $v:expr) => {{
        let _ = $crate::__private::fmt::Write::write_fmt(
            $dst,
            ::core::format_args!("{}={:?};", ::core::stringify!($k), $v),
        );
    }};
    ($($k:ident = $v:expr),+ $(,)?) => {{
        let mut out = ::std::string::String::new();
        $(
            $crate::kv_log!(@fmt &mut out, $k = $v);
        )+
        out
    }};
}
```
- **Avoid deep recursive TT munchers without recursion bounds:** Deep TT-munching hits `recursion_limit` (default 128) and creates quadratic compile times. Prefer flat `$( ... ),*` repetition or procedural macros for complex ASTs.
- **Inspect expansions:** Debug tricky macro output via `cargo expand` or rust-analyzer's "Expand macro recursively" command.

---

## 4. Procedural Macros (`syn` v2, `quote`, Helper Attributes, `#[proc_macro_attribute]`)

A proc-macro MUST live in its own crate with `[lib] proc-macro = true`. Keep all heavy runtime logic in a sibling normal library crate (`my_crate_core`), leaving the proc-macro crate as a thin compile-time code generator.

### Custom Derive with `syn` v2 Helper Attributes (`#[describe(rename = "...")]`)
```rust
// my_macros/src/lib.rs
use proc_macro::TokenStream;
use quote::{quote, quote_spanned};
use syn::{parse_macro_input, spanned::Spanned, Data, DeriveInput, LitStr};

#[proc_macro_derive(DescribeFields, attributes(describe))]
pub fn derive_describe(input: TokenStream) -> TokenStream {
    let input = parse_macro_input!(input as DeriveInput);
    match expand_describe(&input) {
        Ok(ts) => ts.into(),
        Err(err) => err.to_compile_error().into(),
    }
}

fn expand_describe(input: &DeriveInput) -> syn::Result<proc_macro2::TokenStream> {
    let name = &input.ident;
    let (impl_generics, ty_generics, where_clause) = input.generics.split_for_impl();

    let Data::Struct(data) = &input.data else {
        return Err(syn::Error::new_spanned(&input.ident, "DescribeFields only supports structs"));
    };

    let mut labels = Vec::new();
    for (idx, field) in data.fields.iter().enumerate() {
        let mut rename: Option<String> = None;
        for attr in &field.attrs {
            if attr.path().is_ident("describe") {
                attr.parse_nested_meta(|meta| {
                    if meta.path.is_ident("rename") {
                        let val: LitStr = meta.value()?.parse()?;
                        rename = Some(val.value());
                        return Ok(());
                    }
                    Err(meta.error("unsupported #[describe(...)] key; expected `rename`"))
                })?;
            }
        }
        let label = rename.unwrap_or_else(|| {
            field.ident.as_ref().map_or_else(|| idx.to_string(), ToString::to_string)
        });
        let span = field.span();
        labels.push(quote_spanned!(span=> #label));
    }

    Ok(quote! {
        impl #impl_generics ::my_crate_core::Describe for #name #ty_generics #where_clause {
            fn field_names() -> &'static [&'static str] {
                &[#(#labels),*]
            }
        }
    })
}
```

### Attribute Macro Pattern (`#[proc_macro_attribute]`)
```rust
#[proc_macro_attribute]
pub fn timed(_attr: TokenStream, item: TokenStream) -> TokenStream {
    let mut func = parse_macro_input!(item as syn::ItemFn);
    let block = &func.block;
    let name = func.sig.ident.to_string();
    func.block = syn::parse_quote!({
        let __start = ::std::time::Instant::now();
        let __res = (|| #block)();
        let _ = (#name, __start.elapsed());
        __res
    });
    quote!(#func).into()
}
```

**Key Proc-Macro Rules:**
1. **Return `syn::Error::new_spanned(...).to_compile_error()`, NEVER `panic!`:** Panicking hides span pointers and produces ugly compiler crash traces.
2. **Preserve generics & spans:** Always use `input.generics.split_for_impl()` and `quote_spanned!(span=> ...)` so compiler errors point at the offending user field, not the derive attribute.
3. **Never touch network/randomness/wall-clock in proc-macros:** Builds must stay deterministic and reproducible across incremental compiles and sandboxed CI.

---

## 5. Diagnostics, Official Macro API Guidelines, and `trybuild` UI Tests

- **`C-EVOCATIVE` & `C-MACRO-ATTR`:** Macro input syntax should resemble Rust items/expressions and forward doc comments/attributes (`$(#[$meta:meta])*`) onto generated items.
- **`#[diagnostic::on_unimplemented(...)]` (1.78+) & `#[diagnostic::do_not_recommend]` (1.85+):** Guide users directly in compiler diagnostics instead of forcing complex macro error hacks.
- **Test compile failures with `trybuild`:** Verify that invalid macro inputs (enums passed to struct-only derive, unknown helper attribute keys) emit clear, span-accurate diagnostic messages:

```rust
// tests/ui.rs
#[test]
fn macro_compile_fail_diagnostics() {
    let t = trybuild::TestCases::new();
    t.pass("tests/ui/pass/*.rs");
    t.compile_fail("tests/ui/fail/*.rs");
}
```

### Proc-Macro Workspace & Dependency Isolation Pattern
Never pull `syn` and `quote` into runtime targets:

```toml
# Workspace structure:
# crates/my_crate_core/   -> normal lib crate (traits, runtime helpers, zero syn/quote)
# crates/my_crate_macros/ -> [lib] proc-macro = true (syn = "2", quote = "1", proc-macro2 = "1")
# crates/my_crate/        -> public facade re-exporting core + optional `macros` feature
```

```toml
# crates/my_crate_macros/Cargo.toml
[package]
name = "my_crate_macros"
version = "0.1.0"
edition = "2024"

[lib]
proc-macro = true

[dependencies]
proc-macro2 = "1"
quote = "1"
syn = { version = "2", features = ["full"] }
```

### Macro Hygiene & Compile-Time Checklist
| Rule | Why | Verification |
| --- | --- | --- |
| Use `$crate::` and `::core::...` in `macro_rules!` | Works inside downstream crates and `#![no_std]` callers | `trybuild` pass tests in separate integration crate |
| Every metavariable has a fragment specifier (`$x:expr`) | Bare metavariables are a hard error in Edition 2024 | `cargo check --edition 2024` / `rust_2024_compatibility` |
| Never `panic!` in proc-macro code | Returns actionable span-pointed `syn::Error::to_compile_error()` | `trybuild` `compile_fail` tests in `tests/ui/fail/` |
| Forward attributes `$(#[$meta:meta])*` & visibility `$vis:vis` | Satisfies `C-MACRO-ATTR` and `C-MACRO-VIS` | Doc-tests and `cargo expand` inspection |
| Exhaust generics / `macro_rules!` before adding proc-macros | Keeps clean compile times fast and IDE support crisp | `cargo build --timings` |

### `trybuild` Fail Fixture Example (`tests/ui/fail/enum_unsupported.rs` + `.stderr`)
When testing macro diagnostics, pair a minimal failing fixture with its pinned compiler error output (`TRYBUILD=overwrite cargo test` generates the baseline `.stderr`, then inspect and commit it):

```rust
// tests/ui/fail/enum_unsupported.rs
use my_crate_macros::DescribeFields;

#[derive(DescribeFields)]
enum Unsupported {
    VariantA,
}

fn main() {}
```
This guarantees future `syn` or `quote` refactors never silently regress span precision or replace clear user errors with opaque macro panics.

### Declarative `macro_rules!` vs `proc_macro` Token Cost & Compile-Time Guidance
- **Avoid `syn` `"full"` feature unless parsing arbitrary function bodies/expressions:** For `#[derive(...)]` macros inspecting struct/enum headers only, depend on `syn = "2"` (default features `"derive"`, `"parsing"`, `"printing"`, `"clone-impls"`, `"proc-macro"`) instead of `"full"`, cutting clean proc-macro compile times substantially.
- **Keep generated code minimal:** Emit calls to shared non-generic helper functions in `my_crate_core` rather than duplicating large inline code blocks per field or variant across every derived type.
- **Inspect slow expansions:** Run `cargo build --timings` and `cargo rustc -- -Z macro-backtrace` (nightly) when diagnosing deeply nested macro compile bottlenecks.

### Function-Like Proc-Macros (`#[proc_macro]`) & Input Validation
When building DSLs via `#[proc_macro] pub fn sql_ident(input: TokenStream) -> TokenStream`:
- Parse typed AST syntax via `syn::parse::Parse` rather than iterating raw `TokenTree` strings, so syntax errors underline the exact offending token span.
- Keep compile-time work strictly deterministic (`syn`/`quote` AST transforms only): never read environment secrets, make network requests, or depend on non-`OUT_DIR` filesystem state outside `include_str!` / `include_bytes!`.
- Document the macro's exact input grammar and expanded trait/type bounds in `/// # Examples` doc-tests.

```rust
struct KeyValInput {
    key: syn::Ident,
    _eq: syn::Token![=],
    val: syn::LitStr,
}

impl syn::parse::Parse for KeyValInput {
    fn parse(input: syn::parse::ParseStream<'_>) -> syn::Result<Self> {
        Ok(Self { key: input.parse()?, _eq: input.parse()?, val: input.parse()? })
    }
}
```
