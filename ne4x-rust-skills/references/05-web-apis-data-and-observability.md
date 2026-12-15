# Web APIs, Persistence, Serde, and Observability

Modern Rust HTTP/gRPC service architecture (`axum`, `actix-web`, `tonic`, `tower`), async & sync database pools (`sqlx`, `diesel`), zero-copy `serde`, and structured `tracing` + OpenTelemetry.

## Table of Contents
1. [Web Framework Selection Matrix](#1-web-framework-selection-matrix)
2. [Axum + Tower Service Architecture and Extractors](#2-axum--tower-service-architecture-and-extractors)
3. [gRPC Services with Tonic](#3-grpc-services-with-tonic)
4. [Persistence: SQLx vs Diesel](#4-persistence-sqlx-vs-diesel)
5. [Outbound HTTP (`reqwest`) and Zero-Copy `serde`](#5-outbound-http-reqwest-and-zero-copy-serde)
6. [Structured Observability (`tracing` and OpenTelemetry)](#6-structured-observability-tracing-and-opentelemetry)

---

## 1. Web Framework Selection Matrix

| Stack | Best Fit | Key Primitives | Watch Out For |
| --- | --- | --- | --- |
| **Axum + Tower** (Default choice) | Modern Tokio HTTP/WebSocket APIs, shared `tower` middleware ecosystem | `Router`, `State`, `FromRequestParts`, `IntoResponse`, `axum::serve` | Axum `0.8` uses `/{id}` path params (Axum `0.7` used `/:id`); `with_state(s)` must match router state type |
| **Actix Web** | Maximum raw HTTP throughput, mature actor/worker-per-core model | `HttpServer`, `App::app_data`, `FromRequest`, `actix_web::test` | Mixing blocking `diesel` calls directly in async handlers without `web::block` |
| **Tonic** | Typed gRPC/HTTP2 microservices and streaming contracts | `tonic::build`, `Status`, `MetadataMap`, Tower interceptors | Large protobuf `Box` message sizes on stack; set keepalive & max decode message limits |
| **Warp / Rocket** | Legacy services or explicit `Filter` / declarative `FromRequest` guard styles | Warp `Filter`/`Rejection`; Rocket `State<T>`/`Fairing` | Smaller middleware ecosystem than Tower/Axum for new greenfield services |

---

## 2. Axum + Tower Service Architecture and Extractors

- **Share state via `#[derive(Clone)] struct AppState` wrapping cheap `Arc`/pool handles** (e.g., `PgPool` is already internally `Arc`-backed). Never put `Mutex<Connection>` inside `AppState`.
- **Enforce Tower protection layers at the router edge:**
  - `LoadShedLayer` + `ConcurrencyLimitLayer` (shed excess load with `503` instead of queuing unboundedly).
  - `TimeoutLayer` (bound handler wall-clock latency; wrap fallible middleware errors with `HandleErrorLayer`).
  - `RequestBodyLimitLayer` (default 2 MB in Axum; tighten per endpoint to prevent memory DoS).
  - `TraceLayer::new_for_http()` paired with `SetRequestIdLayer` / `PropagateRequestIdLayer`.
- **Auth & Ownership Checks via Extractors:** Implement `FromRequestParts<S>` for `AuthUser` so handlers cannot forget authentication parsing, and verify resource ownership (`auth.user_id == record.owner_id`) before mutating state.

```rust
use axum::{
    extract::{FromRequestParts, Path, State},
    http::{StatusCode, request::Parts},
    routing::get,
    Json, Router,
};
use std::time::Duration;
use tower::ServiceBuilder;
use tower_http::{
    limit::RequestBodyLimitLayer,
    request_id::{MakeRequestUuid, PropagateRequestIdLayer, SetRequestIdLayer},
    timeout::TimeoutLayer,
    trace::TraceLayer,
};

#[derive(Clone)]
pub struct AppState {
    pub db: sqlx::PgPool,
    pub jwt_secret: std::sync::Arc<[u8]>,
}

pub struct AuthUser {
    pub user_id: u64,
}

impl<S: Send + Sync> FromRequestParts<S> for AuthUser {
    type Rejection = (StatusCode, &'static str);

    async fn from_request_parts(parts: &mut Parts, _state: &S) -> Result<Self, Self::Rejection> {
        let header = parts
            .headers
            .get(axum::http::header::AUTHORIZATION)
            .and_then(|v| v.to_str().ok())
            .and_then(|v| v.strip_prefix("Bearer "))
            .ok_or((StatusCode::UNAUTHORIZED, "missing bearer token"))?;
        // Verify PASETO/JWT token signature before trusting claims.
        let user_id = verify_token_subject(header)
            .map_err(|_| (StatusCode::UNAUTHORIZED, "invalid token"))?;
        Ok(Self { user_id })
    }
}

fn verify_token_subject(_token: &str) -> Result<u64, ()> {
    Ok(1)
}

pub fn build_router(state: AppState) -> Router {
    Router::new()
        .route("/health", get(|| async { "ok" }))
        .route("/items/{id}", get(get_item)) // Axum 0.8 syntax (`/:id` in 0.7)
        .layer(
            ServiceBuilder::new()
                .layer(SetRequestIdLayer::x_request_id(MakeRequestUuid))
                .layer(TraceLayer::new_for_http())
                .layer(TimeoutLayer::new(Duration::from_secs(10)))
                .layer(RequestBodyLimitLayer::new(64 * 1024))
                .layer(PropagateRequestIdLayer::x_request_id()),
        )
        .with_state(state)
}

async fn get_item(
    auth: AuthUser,
    State(_state): State<AppState>,
    Path(id): Path<u64>,
) -> Json<serde_json::Value> {
    Json(serde_json::json!({ "id": id, "viewer": auth.user_id }))
}
```

---

## 3. gRPC Services with Tonic

When building typed RPC services with `tonic`:
- Generate Rust stubs in `build.rs` using `tonic_build::configure()` (emitting `cargo:rerun-if-changed=proto/`).
- Set explicit server limits: `.timeout(Duration::from_secs(15))`, `.concurrency_limit_per_connection(64)`, `.http2_keepalive_interval(Some(Duration::from_secs(30)))`, and `.max_decoding_message_size(4 * 1024 * 1024)` on generated service wrappers.
- Map internal domain errors to `tonic::Status` (`InvalidArgument`, `NotFound`, `PermissionDenied`, `Unavailable`, `Internal` without leaking SQL/internal error strings).
- Use `tonic::transport::Server::builder().serve_with_shutdown(addr, shutdown_signal())` so HTTP/2 streams receive `GOAWAY` frames cleanly on `SIGTERM`.

---

## 4. Persistence: SQLx vs Diesel

| Aspect | `sqlx` (Async-Native) | `diesel` (Sync / `diesel-async`) |
| --- | --- | --- |
| **Query Style** | Compile-time checked raw SQL (`query!`, `query_as!`) | Strongly typed Rust query DSL + `Queryable` / `Insertable` |
| **Migrations** | `sqlx::migrate!()` embedded at compile time | `diesel_migrations::embed_migrations!()` |
| **Async Safety** | Native async driver; never blocks Tokio worker | Sync `r2d2` pool MUST run inside `spawn_blocking` / `web::block` unless using `diesel-async` |

### Pool Bounds, Transactions, and Offline CI (`SQLX_OFFLINE`)
1. **Explicit Pool Bounds:** Always configure `max_connections`, `acquire_timeout` (3-5s), `idle_timeout`, and `max_lifetime` on `PgPoolOptions` / `r2d2::Pool`.
2. **Never hold a transaction across network I/O:** Keep `BEGIN ... COMMIT` strictly around database reads/writes. Never call an external HTTP API or sleep while holding an open DB transaction/connection.
3. **Offline CI Compilation for `sqlx::query!`:** Run `cargo sqlx prepare --workspace` and commit `.sqlx/` query metadata so CI builds pass with `SQLX_OFFLINE=true` even without a live Postgres instance during `cargo clippy` / `cargo check`.
4. **Close pools last during shutdown:** Drain HTTP handlers and background workers before calling `pool.close().await`.

```rust
use sqlx::{postgres::PgPoolOptions, PgPool};
use std::time::Duration;

pub async fn init_pool(url: &str) -> Result<PgPool, sqlx::Error> {
    PgPoolOptions::new()
        .max_connections(20)
        .min_connections(2)
        .acquire_timeout(Duration::from_secs(3))
        .idle_timeout(Duration::from_secs(300))
        .max_lifetime(Duration::from_secs(1800))
        .connect(url)
        .await
}

pub async fn create_order(pool: &PgPool, id: uuid::Uuid, cents: i64) -> Result<(), sqlx::Error> {
    let mut tx = pool.begin().await?;
    sqlx::query("INSERT INTO orders (id, cents) VALUES ($1, $2)")
        .bind(id)
        .bind(cents)
        .execute(&mut *tx)
        .await?;
    tx.commit().await?;
    Ok(())
}
```

---

## 5. Outbound HTTP (`reqwest`) and Zero-Copy `serde`

### Singleton `reqwest::Client`
Never construct `reqwest::Client::new()` inside handlers (throws away TCP/TLS connection pools). Build once at startup:
```rust
use std::time::Duration;

pub fn build_http_client() -> Result<reqwest::Client, reqwest::Error> {
    reqwest::Client::builder()
        .connect_timeout(Duration::from_secs(2))
        .timeout(Duration::from_secs(10))
        .pool_idle_timeout(Duration::from_secs(60))
        .use_rustls_tls()
        .build()
}
```
Always check `.error_for_status()` before `.json::<T>()`, and cap response body bytes (`content_length` / streaming byte counter) when calling untrusted URLs.

### Zero-Copy `serde` Borrowing & Boundary Validation
When parsing large payloads from a retained buffer (`&'a str` or `&'a [u8]`), use `#[serde(borrow)]` on `Cow<'a, str>` fields to avoid per-field `String` heap allocations, and convert raw DTOs into validated domain types via `TryFrom<RawDto>`:
```rust
use serde::{Deserialize, Serialize};
use std::borrow::Cow;

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct EventPayload<'a> {
    #[serde(borrow)]
    pub event_type: Cow<'a, str>,
    pub sequence: u64,
}

#[derive(Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct ApiRecord {
    pub id: u64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub note: Option<String>,
}
```

---

## 6. Structured Observability (`tracing` and OpenTelemetry)

- Use `tracing::info!`, `warn!`, `error!` with **structured key-value fields** (`user_id = %id, latency_ms = elapsed`), never `println!` or string-interpolated secrets/tokens.
- Annotate async handlers with `#[tracing::instrument(skip(state, secret), fields(item_id = %id))]` — **always `skip(...)` pools, large payloads, passwords, and bearer tokens**.
- Initialize JSON structured logs in production (`tracing_subscriber::fmt().json().with_env_filter(...)`) and bridge spans to OpenTelemetry (`tracing-opentelemetry` + `opentelemetry-otlp`) when distributed trace context (`traceparent`) is required across microservices.

```rust
use tracing_subscriber::{EnvFilter, fmt, layer::SubscriberExt, util::SubscriberInitExt};

pub fn init_telemetry() {
    let filter = EnvFilter::try_from_default_env().unwrap_or_else(|_| EnvFilter::new("info"));
    tracing_subscriber::registry()
        .with(filter)
        .with(fmt::layer().json().with_current_span(true))
        .init();
}
```

### Diesel Sync `r2d2` Isolation vs `diesel-async`
If a service uses synchronous `diesel::r2d2::Pool`, NEVER execute queries directly inside an Axum `async fn` handler — wrap every repository call in `tokio::task::spawn_blocking` bounded by a `Semaphore` matching the DB pool's `max_size`, or adopt `diesel-async` (`AsyncPgConnection` + `deadpool` / `bb8`) so DB I/O stays non-blocking on Tokio worker threads.

### End-to-End Service Failure Mode Checklist
| Failure Mode | Root Cause | Mitigation |
| --- | --- | --- |
| `sqlx::Error::PoolTimedOut` under load | Long transaction held during HTTP call or unbounded `tokio::spawn` fan-out | Keep DB transactions strictly around SQL; bound edge concurrency with Tower `ConcurrencyLimitLayer` + `LoadShedLayer` |
| Ephemeral port exhaustion on outbound calls | Calling `reqwest::Client::new()` per request | Share a single `reqwest::Client` in `AppState` with explicit `connect_timeout` + `timeout` |
| Sensitive credential leaked in logs | `#[derive(Debug)]` on structs holding tokens/DB URLs + `#[instrument]` | Add `#[instrument(skip(...))]` and custom `Debug` redaction (`"[REDACTED]"`) |
| `cargo clippy` fails in CI without Postgres | `sqlx::query!` needs live DB schema by default | Commit `.sqlx/` via `cargo sqlx prepare --workspace` and set `SQLX_OFFLINE=true` in CI |
| Shutdown drops active HTTP or DB queries | Closing `PgPool` before `axum::serve` and background workers finish | Run `with_graceful_shutdown`, drop `AppState`, drain `TaskTracker`, then `pool.close().await` |

### Axum Graceful Shutdown & SQLx Streaming Pattern
When returning large query result sets over HTTP, stream rows with `sqlx::query_as(...).fetch(&pool)` (`futures::StreamExt`) wrapped in `axum::body::Body::from_stream(...)` instead of `.fetch_all(&pool)` into a giant `Vec`, keeping per-request memory O(1).

```rust
use axum::{body::Body, extract::State, response::Response};
use futures_util::StreamExt;

pub async fn stream_ids(State(state): State<AppState>) -> Response {
    let stream = sqlx::query_scalar::<_, i64>("SELECT id FROM items ORDER BY id")
        .fetch(&state.db)
        .map(|row| match row {
            Ok(id) => Ok::<_, std::convert::Infallible>(format!("{id}\n")),
            Err(err) => {
                tracing::error!(error = ?err, "stream query failed mid-response");
                Ok(String::new())
            }
        });
    Response::new(Body::from_stream(stream))
}
```
