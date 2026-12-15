# Security, Supply-Chain Hardening, and Production Deployment

Password hashing (`argon2`), stateless tokens (`pasetors`/strict JWT), secret zeroization (`zeroize`), `cargo-audit`, `cargo-deny`, Cargo `min-publish-age`, static `musl` 1.2.5 / `distroless` containers, and TLS reverse-proxy hardening.

## Table of Contents
1. [Authentication, Passwords, and Cryptographic Hygiene](#1-authentication-passwords-and-cryptographic-hygiene)
2. [Secret Handling and Constant-Time Comparisons](#2-secret-handling-and-constant-time-comparisons)
3. [Supply-Chain Security (`cargo-audit`, `cargo-deny`, `min-publish-age`)](#3-supply-chain-security-cargo-audit-cargo-deny-min-publish-age)
4. [Production Containers (`musl` / `scratch` and `distroless`)](#4-production-containers-musl--scratch-and-distroless)
5. [Reverse Proxy TLS, Runtime Hardening, and CI Gates](#5-reverse-proxy-tls-runtime-hardening-and-ci-gates)

---

## 1. Authentication, Passwords, and Cryptographic Hygiene

- **Password Hashing (`argon2`):** Always use **Argon2id** (`argon2` crate with OS CSPRNG salt via `OsRng`). Run password hashing/verification inside `tokio::task::spawn_blocking` (bounded by a `Semaphore`) so CPU/memory-hard hashing never stalls Tokio async workers!
- **Tokens (`PASETO` vs `JWT`):**
  - Prefer **`PASETO` (`v4.local` / `v4.public`)** (`pasetors`) for new services (authenticated encryption, zero `alg: none` downgrade footguns).
  - When `JWT` is required (`jsonwebtoken`), **explicitly pin a single allowed algorithm** in `Validation::new(Algorithm::EdDSA)` or `HS256`, enforce `exp`/`iss`/`aud`, and never accept attacker-controlled `alg` headers.
- **Authorization at Trust Boundaries:** Always verify resource ownership (`is_owner(auth_user.id, resource_id)`) in handlers/services — authentication (`401`) is never a substitute for authorization (`403`).
- **TLS:** Prefer pure-Rust **`rustls`** (with `ring` or `aws-lc-rs`) for `reqwest` and `sqlx` to avoid OpenSSL cross-compilation and C-memory CVE exposure in static `musl` builds.

### Runnable Argon2id (Non-Blocking) + Strict JWT Validation
```rust
use argon2::{
    password_hash::{PasswordHash, PasswordHasher, PasswordVerifier, SaltString, rand_core::OsRng},
    Argon2,
};
use jsonwebtoken::{Algorithm, DecodingKey, Validation, decode};
use serde::Deserialize;
use std::sync::Arc;
use tokio::sync::Semaphore;

pub async fn hash_password_bounded(
    permits: &Arc<Semaphore>,
    password: zeroize::Zeroizing<String>,
) -> anyhow::Result<String> {
    let _permit = permits.clone().acquire_owned().await?;
    tokio::task::spawn_blocking(move || {
        let salt = SaltString::generate(&mut OsRng);
        Argon2::default()
            .hash_password(password.as_bytes(), &salt)
            .map(|h| h.to_string())
            .map_err(|e| anyhow::anyhow!("argon2 hash failure: {e}"))
    })
    .await?
}

pub fn verify_password_sync(password: &[u8], stored_phc: &str) -> bool {
    let Ok(parsed) = PasswordHash::new(stored_phc) else {
        return false;
    };
    Argon2::default().verify_password(password, &parsed).is_ok()
}

#[derive(Debug, Deserialize)]
pub struct Claims {
    pub sub: String,
    pub exp: usize,
    pub iss: String,
}

pub fn validate_jwt_eddsa(token: &str, pub_key_pem: &[u8], expected_iss: &str) -> anyhow::Result<Claims> {
    let mut validation = Validation::new(Algorithm::EdDSA);
    validation.set_issuer(&[expected_iss]);
    validation.set_required_spec_claims(&["exp", "sub", "iss"]);
    let key = DecodingKey::from_ed_pem(pub_key_pem)?;
    Ok(decode::<Claims>(token, &key, &validation)?.claims)
}
```

---

## 2. Secret Handling and Constant-Time Comparisons

- **Zeroize sensitive buffers:** Wrap private keys, API tokens, and plaintext passwords in `zeroize::Zeroizing<String>` / `#[derive(Zeroize, ZeroizeOnDrop)]` so memory is wiped on drop.
- **Prevent secret leakage in logs/`Debug`:** Implement custom `fmt::Debug` (or use `secrecy::SecretString`) printing `"[REDACTED]"` so `#[derive(Debug)]` and `tracing` never emit credentials.
- **Constant-time verification:** Compare MACs, HMAC signatures, and API tokens using `subtle::ConstantTimeEq` rather than `==` to prevent timing side-channels.
- **Externalize secrets:** Load runtime secrets from environment variables / secret managers at startup; never bake keys into binaries or `build.rs` defaults, and never commit `.env` files.

```rust
use core::fmt;
use subtle::ConstantTimeEq;
use zeroize::{Zeroize, ZeroizeOnDrop};

#[derive(Zeroize, ZeroizeOnDrop)]
pub struct ApiSecret(Vec<u8>);

impl ApiSecret {
    pub fn new(bytes: Vec<u8>) -> Self {
        Self(bytes)
    }

    pub fn verify_token(&self, candidate: &[u8]) -> bool {
        self.0.len() == candidate.len() && bool::from(self.0.ct_eq(candidate))
    }
}

impl fmt::Debug for ApiSecret {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("ApiSecret([REDACTED])")
    }
}
```

---

## 3. Supply-Chain Security (`cargo-audit`, `cargo-deny`, `min-publish-age`)

Combine four automated controls (ready-to-use templates in [assets/deny.toml](../assets/deny.toml) and [assets/ci-github-actions.yml](../assets/ci-github-actions.yml)):
1. **`cargo-deny` (`cargo deny check --locked`):** Fails CI on RustSec advisories, yanked crates, disallowed licenses, wildcard `*` versions, and unapproved git/third-party registries.
2. **`cargo-audit` (`cargo audit`):** Continuous RustSec vulnerability scanning in CI and scheduled nightly checks.
3. **Cooldown Policy (`min-publish-age` in Cargo 1.100+ & Dependabot/Renovate):** Enforce a 7-14 day minimum publish age before adopting newly released crate versions to block maintainer-account hijack windows.
4. **Native `[lints.cargo]` (`unused_dependencies = "warn"` in Rust 1.100+):** Prune unused dependencies automatically to shrink attack surface and compile times.
5. **`cargo-vet`:** Require cryptographic/human delta audits (`supply-chain/audits.toml`) for `unsafe`, proc-macro, crypto, or `build.rs` dependencies in high-assurance services.

---

## 4. Production Containers (`musl` / `scratch` and `distroless`)

Never ship `rust:latest` (>1 GB with compiler and source) in production. Choose one of two minimal runtime images (blueprints in [assets/Dockerfile.distroless](../assets/Dockerfile.distroless) and [assets/Dockerfile.musl](../assets/Dockerfile.musl)):

| Base Strategy | Image Size | Best For | Key Trade-off |
| --- | --- | --- | --- |
| **Multi-stage `cargo-chef` -> `gcr.io/distroless/cc-debian12:nonroot`** | ~20-35 MB | General Linux services (`glibc` allocator performance, dynamic C libs if needed) | Fast multi-threaded allocator (`glibc`/jemalloc/mimalloc) and clean `cargo-chef` layer caching |
| **Static `musl` (`x86_64-unknown-linux-musl`, bundled musl 1.2.5 in Rust 1.93+) -> `FROM scratch`** | ~5-15 MB | Minimal attack surface, zero shell/OS packages, CLI/edge microservices | Default musl allocator is slower under heavy multi-threaded alloc churn (pair with `mimalloc`/`jemalloc` if allocation-heavy) |

**Container Must-Haves:**
- Always run `--locked` in Docker `cargo build --release --locked`.
- Run as an unprivileged non-root UID (`USER nonroot:nonroot` or `USER 65532:65532`).
- Include `/etc/ssl/certs/ca-certificates.crt` in `scratch` images when making outbound HTTPS calls via `rustls`/`webpki-roots`.

---

## 5. Reverse Proxy TLS, Runtime Hardening, and CI Gates

- **TLS Termination & Edge Limits:** Terminate TLS 1.2/1.3 (HTTP/2) at NGINX/Envoy/ALB in front of the Rust service:
  ```nginx
  server {
      listen 443 ssl http2;
      ssl_protocols TLSv1.2 TLSv1.3;
      client_max_body_size 1m;
      location / {
          proxy_pass http://127.0.0.1:8080;
          proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
          proxy_set_header X-Request-Id $request_id;
          proxy_read_timeout 15s;
      }
  }
  ```
- **Compiler & Linker Hardening:** Keep `overflow-checks = true` when integer wrap bugs carry security impact (or use explicit `checked_*`/`saturating_*` arithmetic in parsers/allocators). Rust 1.97+ defaults to `v0` symbol mangling and `CARGO_BUILD_WARNINGS=deny` preserves CI build cache while failing on warnings.
- **Pre-Release Security Gate Checklist:**
  - `cargo fmt --all --check`
  - `CARGO_BUILD_WARNINGS=deny cargo clippy --workspace --all-targets --all-features --locked`
  - `cargo deny check --locked` and `cargo audit`
  - `python scripts/rust_quality_gate.py <repo> --deny --audit` (before tagging any release)

### PASETO v4.local Authenticated Encryption (`pasetors`)
Prefer `PASETO` over `JWT` for internal/session tokens in greenfield Rust services so callers cannot pass `"alg": "none"` or confuse symmetric/asymmetric keys:

```rust
use pasetors::claims::{Claims, ClaimsValidationRules};
use pasetors::keys::{Generate, SymmetricKey};
use pasetors::token::UntrustedToken;
use pasetors::{local, version4::V4};

pub fn roundtrip_paseto_v4(user_id: &str) -> anyhow::Result<String> {
    let key = SymmetricKey::<V4>::generate()?;
    let mut claims = Claims::new()?;
    claims.subject(user_id)?;
    let token = local::encrypt(&key, &claims, None, None)?;

    let validation = ClaimsValidationRules::new();
    let untrusted = UntrustedToken::<pasetors::Local, V4>::try_from(token.as_str())?;
    let trusted = local::decrypt(&key, &untrusted, &validation, None, None)?;
    Ok(trusted.payload_claims().and_then(|c| c.get_claim("sub")).map(|v| v.to_string()).unwrap_or_default())
}
```

### Production Security & Supply-Chain Red Flags
| Anti-Pattern | Risk | Required Fix |
| --- | --- | --- |
| Running `Argon2` directly in `async fn` | CPU/RAM-hard hash blocks Tokio worker threads (DoS) | Run inside `Semaphore`-bounded `tokio::task::spawn_blocking` |
| `Validation::default()` or dynamic `alg` in JWT | Algorithm confusion / weak signature acceptance | Pin one `Algorithm` (`Algorithm::EdDSA`) and validate `exp`/`iss`/`aud` |
| Comparing HMAC/API keys with `==` | Timing side-channel leaks secret prefix bytes | Use `subtle::ConstantTimeEq` (`ct_eq`) |
| Shipping `rust:latest` image (>1 GB) | Huge CVE surface, compiler & source exposed in prod | Multi-stage `cargo-chef` -> `distroless:nonroot` or static `musl` -> `scratch` |
| Adopting newly published crates immediately | Exposed to maintainer account hijack window | Enforce `min-publish-age` (Rust 1.100+) + Dependabot `cooldown` + `cargo-deny` |

### Environment & Secret Boundary Hardening Pattern
Never mutate process environment variables (`std::env::set_var` is `unsafe fn` in Edition 2024) and never read `.env` files unconditionally in production containers (prefer orchestrator-injected environment variables or mounted secret files read once at startup):

```rust
use std::path::Path;
use zeroize::Zeroizing;

#[derive(Clone)]
pub struct RuntimeSecrets {
    pub db_url: Zeroizing<String>,
    pub paseto_key_bytes: Zeroizing<Vec<u8>>,
}

impl RuntimeSecrets {
    pub fn load_from_env_or_file(secret_file: Option<&Path>) -> anyhow::Result<Self> {
        let db_url = Zeroizing::new(
            std::env::var("DATABASE_URL")
                .map_err(|_| anyhow::anyhow!("missing DATABASE_URL"))?,
        );
        let key_bytes = match secret_file {
            Some(p) => Zeroizing::new(std::fs::read(p)?),
            None => Zeroizing::new(
                std::env::var("PASETO_KEY_HEX")
                    .map_err(|_| anyhow::anyhow!("missing PASETO_KEY_HEX"))?
                    .into_bytes(),
            ),
        };
        Ok(Self { db_url, paseto_key_bytes: key_bytes })
    }
}

impl core::fmt::Debug for RuntimeSecrets {
    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {
        f.debug_struct("RuntimeSecrets")
            .field("db_url", &"[REDACTED]")
            .field("paseto_key_bytes", &"[REDACTED]")
            .finish()
    }
}
```

### Supply-Chain & Release Gate Checklist
1. `cargo deny check --locked` (advisories, yanked, licenses, bans, unknown sources).
2. `cargo audit` (continuous RustSec CVE feed).
3. `min-publish-age` (Rust 1.100+) + Dependabot/Renovate 7–14 day cooldown configured on dependency PRs.
4. `CARGO_BUILD_WARNINGS=deny cargo clippy --workspace --all-targets --all-features --locked`.
5. Container runs as non-root (`USER nonroot:nonroot` or `65532:65532`) on `distroless` or `scratch` + static `musl` 1.2.5 (`--locked`), with TLS 1.2/1.3 terminated at NGINX/Envoy/ALB.

### Build-Time Secret Hygiene & TLS Verification Rules
- Never log `DATABASE_URL`, `JWT_SECRET`, `Authorization` headers, or user passwords in `tracing::info!` / `error!` spans or HTTP error payloads.
- Validate `cargo deny` licenses (`allow = ["MIT", "Apache-2.0", "BSD-3-Clause", ...]`) and source restrictions (`unknown-registry = "deny"`, `unknown-git = "deny"`) on every PR using [assets/deny.toml](../assets/deny.toml).
- Prefer `rustls` over native OpenSSL (`native-tls`) for static `musl` containers so outbound HTTPS and Postgres TLS have zero C `libssl` dynamic-linking or OpenSSL CVE surface inside `FROM scratch`.
- Verify container images with `docker inspect` / `id` to confirm non-root execution (`nonroot` or `65532:65532`) and test graceful `SIGTERM` handling (`STOPSIGNAL SIGTERM`) before deploying to Kubernetes/ECS.

### Cryptographic & Supply-Chain Crate Quick Reference
| Purpose | Recommended Crate | Key Setting / Rule |
| --- | --- | --- |
| Password hashing | `argon2` | Argon2id + `OsRng` salt + `spawn_blocking` bounded by `Semaphore` |
| Symmetric / Public tokens | `pasetors` (`v4.local` / `v4.public`) | Prefer over JWT; if using `jsonwebtoken`, pin exact `Algorithm` |
| Constant-time equality | `subtle` (`ConstantTimeEq`) | Mandatory for HMACs, webhook signatures, and API token checks |
| Secret memory wiping | `zeroize` / `secrecy` | Wipe on drop + redact `fmt::Debug` output |
| Supply-chain gates | `cargo-deny`, `cargo-audit`, `cargo-vet` | Enforce `--locked` + `min-publish-age` (Rust 1.100+) |
