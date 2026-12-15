# Error Handling, Resilience, and Rollback Patterns

Production error boundaries using `thiserror` v2, `anyhow`, `Result<T, !>`, `DropGuard` rollback, HTTP/gRPC/FFI mapping, and cancellation-aware retry loops.

## Table of Contents
1. [Decision Matrix: Choosing Error Types](#1-decision-matrix-choosing-error-types)
2. [Library Errors with `thiserror`, `core::error::Error`, and Thin Boxing](#2-library-errors-with-thiserror-coreerrorerror-and-thin-boxing)
3. [Application Errors with `anyhow` and Context Chains](#3-application-errors-with-anyhow-and-context-chains)
4. [Boundary Mapping (HTTP, gRPC Tonic, FFI)](#4-boundary-mapping-http-grpc-tonic-ffi)
5. [Infallible Operations (`!`) and `DropGuard` Rollback](#5-infallible-operations--and-dropguard-rollback)
6. [Panic Safety, Backpressure, and Jittered Retries](#6-panic-safety-backpressure-and-jittered-retries)

---

## 1. Decision Matrix: Choosing Error Types

| Crate / Layer | Choice | Rationale |
| --- | --- | --- |
| **Public library / shared workspace crate** | Typed enum/struct (`thiserror` v2 or manual `core::error::Error`) | Callers can match variants programmatically (`#[non_exhaustive]`); zero hidden allocations for simple enums |
| **Binary / CLI / top-level service startup** | `anyhow::Result<T>` (`eyre` if custom reports) | Fast `.context(...)` / `.with_context(...)` call-chain diagnostics for operators |
| **Infallible conversions / loops that only exit on error** | `Result<T, !>` or `Result<!, E>` (Rust 1.100+) | Zero-sized uninhabited branch; `Infallible` is an alias for `!` |
| **Public HTTP / gRPC boundary** | Explicit `ApiError` / `tonic::Status` mapper | Maps internal causes to safe client codes while logging full source chain server-side |
| **FFI (`extern "C"`) boundary** | Numeric error code (`c_int`) + thread-local or out-param message | Unwinding across `extern "C"` without `"C-unwind"` is UB; never panic across FFI |

**Hard Rule:** Never use `.unwrap()` or `.expect()` on untrusted input, network I/O, filesystem reads, mutex locks, or channel sends/receives in production code. Reserve `.expect("invariant: ...")` strictly for statically provable invariants (such as hardcoded valid regexes or `NonZeroU32::new(1).expect("1 != 0")`) and unit tests.

---

## 2. Library Errors with `thiserror`, `core::error::Error`, and Thin Boxing

Since Rust 1.81, `core::error::Error` is stable in `#![no_std]`. For libraries:
- Implement `Debug + Display + core::error::Error + Send + Sync + 'static`.
- Keep error messages **lowercase without trailing periods** (`"missing field: port"`), because callers wrap or chain them (`"loading config: missing field: port"`).
- Avoid putting raw `#[from] sqlx::Error` in a public library API if `sqlx` is an internal implementation detail; wrap or map at the repository boundary so upgrading database drivers does not break your SemVer public API.

```rust
use thiserror::Error;

#[derive(Debug, Error)]
#[non_exhaustive]
pub enum StorageError {
    #[error("record {id} not found")]
    NotFound { id: u64 },

    #[error("conflict updating {entity}")]
    Conflict { entity: &'static str },

    #[error("invalid input for {field}: {reason}")]
    Validation { field: &'static str, reason: String },

    #[error("storage backend unavailable")]
    Unavailable(#[source] Box<dyn core::error::Error + Send + Sync>),
}
```

### Controlling Stack Size of `Result<T, E>` (Thin Pointer Pattern)
A large `Error` enum bloats every `Result<T, E>` stack frame on the happy path (hurting memcpy/register return performance). When an error carries rich diagnostics (`Backtrace`, spans, context strings, source chain), box the inner struct so `size_of::<Error>() == size_of::<usize>()` (8 bytes on 64-bit):

```rust
use core::fmt;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
#[non_exhaustive]
pub enum ErrorKind {
    InvalidInput,
    NotFound,
    Backend,
}

#[derive(Debug)]
struct ErrorInner {
    kind: ErrorKind,
    message: String,
    source: Option<Box<dyn core::error::Error + Send + Sync + 'static>>,
}

#[derive(Debug)]
pub struct Error(Box<ErrorInner>);

impl Error {
    pub fn new(kind: ErrorKind, message: impl Into<String>) -> Self {
        Self(Box::new(ErrorInner { kind, message: message.into(), source: None }))
    }

    #[must_use]
    pub const fn kind(&self) -> ErrorKind {
        self.0.kind
    }
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.0.message)
    }
}

impl core::error::Error for Error {
    fn source(&self) -> Option<&(dyn core::error::Error + 'static)> {
        self.0.source.as_deref().map(|e| e as &(dyn core::error::Error + 'static))
    }
}

const _: () = assert!(core::mem::size_of::<Error>() == core::mem::size_of::<usize>());
```

---

## 3. Application Errors with `anyhow` and Context Chains

In binaries and CLIs, attach context lazily with `.with_context(|| ...)` to avoid allocating strings on the happy path:

```rust
use anyhow::{bail, Context, Result};
use std::path::Path;

pub fn load_config(path: &Path) -> Result<Config> {
    let raw = std::fs::read_to_string(path)
        .with_context(|| format!("reading config file '{}'", path.display()))?;
    let cfg: Config = toml::from_str(&raw)
        .with_context(|| format!("parsing TOML in '{}'", path.display()))?;
    if cfg.workers == 0 {
        bail!("worker count in '{}' must be >= 1", path.display());
    }
    Ok(cfg)
}
```

---

## 4. Boundary Mapping (HTTP, gRPC Tonic, FFI)

Never leak SQL statements, table/constraint names, file paths, or stack traces in external responses.

### HTTP (`axum::response::IntoResponse`)
```rust
use axum::{http::StatusCode, response::{IntoResponse, Response}, Json};
use serde::Serialize;
use tracing::{error, warn};

#[derive(Serialize)]
struct PublicError<'a> {
    code: &'a str,
    message: &'a str,
}

pub enum AppError {
    NotFound,
    Validation(String),
    Overloaded,
    Internal(anyhow::Error),
}

impl IntoResponse for AppError {
    fn into_response(self) -> Response {
        match self {
            Self::NotFound => (
                StatusCode::NOT_FOUND,
                Json(PublicError { code: "NOT_FOUND", message: "resource not found" }),
            ).into_response(),
            Self::Validation(msg) => {
                warn!(reason = %msg, "request validation failed");
                (
                    StatusCode::UNPROCESSABLE_ENTITY,
                    Json(PublicError { code: "INVALID_INPUT", message: &msg }),
                ).into_response()
            }
            Self::Overloaded => (
                StatusCode::SERVICE_UNAVAILABLE,
                [("retry-after", "2")],
                Json(PublicError { code: "OVERLOADED", message: "service busy; retry later" }),
            ).into_response(),
            Self::Internal(err) => {
                error!(error = ?err, "internal server error");
                (
                    StatusCode::INTERNAL_SERVER_ERROR,
                    Json(PublicError { code: "INTERNAL_ERROR", message: "unexpected internal failure" }),
                ).into_response()
            }
        }
    }
}
```

### gRPC (`tonic::Status`) & FFI (`catch_unwind` + `LAST_ERROR`)
```rust
// gRPC mapping: keep internal cause in tracing::error!, return safe Status code/message
impl From<AppError> for tonic::Status {
    fn from(err: AppError) -> Self {
        match err {
            AppError::NotFound => tonic::Status::not_found("resource not found"),
            AppError::Validation(msg) => tonic::Status::invalid_argument(msg),
            AppError::Overloaded => tonic::Status::unavailable("service overloaded; retry later"),
            AppError::Internal(inner) => {
                tracing::error!(error = ?inner, "internal grpc failure");
                tonic::Status::internal("unexpected internal failure")
            }
        }
    }
}
```
At C FFI boundaries, wrap fallible Rust execution in `std::panic::catch_unwind`, return a non-zero `c_int` status code, and optionally store the formatted message in a `thread_local! { static LAST_ERROR: RefCell<Option<CString>> = const { RefCell::new(None) }; }` accessible via a companion getter function.

---

## 5. Infallible Operations (`!`) and `DropGuard` Rollback

### Never Type `!` (Rust 1.100+)
- Use `Result<T, !>` for fallible trait implementations that cannot fail (`TryFrom`), and `Result<!, Error>` for background supervisor loops that only exit when a fatal error occurs:
  ```rust
  pub async fn supervisor_loop() -> Result<!, FatalError> {
      loop {
          step().await?;
      }
  }
  // Caller extracts Error without dead Ok arm:
  let Err(fatal) = supervisor_loop().await;
  ```

### Transactional Rollback with `core::mem::DropGuard` (Rust 1.100+)
When mutating state incrementally and an intermediate `?` or panic can abort midway, wrap the mutable resource in `DropGuard::new(resource, rollback_closure)` and call `DropGuard::dismiss(guard)` upon commit. (Note: `DropGuard::dismiss` is an associated function, not a method, to avoid `DerefMut` collisions.)

```rust
use core::mem::DropGuard;

pub fn append_all_or_rollback(dst: &mut Vec<u64>, items: &[&str]) -> Result<(), core::num::ParseIntError> {
    let checkpoint = dst.len();
    let mut guard = DropGuard::new(dst, move |v| v.truncate(checkpoint));
    for raw in items {
        guard.push(raw.parse()?);
    }
    DropGuard::dismiss(guard);
    Ok(())
}
```

---

## 6. Panic Safety, Backpressure, and Jittered Retries

- **Treat `panic!` as bug/corruption signal:** Never use `catch_unwind` for ordinary control flow; reserve it for FFI boundaries, plugin sandboxes, or worker-pool isolation (`JoinHandle` already captures panics as `JoinError`).
- **Retry only idempotent operations with bounded exponential backoff + full jitter:** Never retry non-idempotent mutations without an idempotency key, and never retry `4xx` client/validation errors or permanent auth failures.
- **Propagate cancellation immediately:** A cancelled request or shutdown token (`CancellationToken::is_cancelled()`) must short-circuit retries immediately rather than sleeping through backoff intervals.

```rust
use std::time::Duration;
use tokio_util::sync::CancellationToken;

pub async fn retry_with_cancel<T, E, F, Fut>(
    cancel: &CancellationToken,
    max_attempts: u32,
    base_delay: Duration,
    mut op: F,
) -> Result<T, E>
where
    F: FnMut() -> Fut,
    Fut: std::future::Future<Output = Result<T, E>>,
{
    let mut attempt = 0u32;
    loop {
        attempt += 1;
        match op().await {
            Ok(val) => return Ok(val),
            Err(err) if attempt >= max_attempts => return Err(err),
            Err(err) => {
                // Deterministic pseudo-jitter fallback; prefer rand::random_range in production
                let exp = base_delay.saturating_mul(1u32 << (attempt - 1).min(5));
                tokio::select! {
                    biased;
                    _ = cancel.cancelled() => return Err(err),
                    _ = tokio::time::sleep(exp) => {}
                }
            }
        }
    }
}
```
