# `ne4x-rust-skills`

Unified, high-density Rust engineering skill for **Antigravity**, **OpenAI Codex**, and **Claude Code** using progressive disclosure (`SKILL.md` router + 12 task-oriented playbooks), zero-dependency Python 3 CLI tools, production blueprints, and TDD evaluation suites.

> **Documentação Completa & Manual do Usuário (PT-BR):** Acesse [docs/manual/README.md](../docs/manual/README.md) ou vá direto ao [Manual do Usuário](../docs/manual/MANUAL-DO-USUARIO.md).

## Quick Start

```sh
# 1. Preview installation into .agents/skills/ne4x-rust-skills
python ne4x-rust-skills/scripts/install_skill.py --target agents-local --verify --dry-run

# 2. Install & verify locally (Antigravity + OpenAI Codex)
python ne4x-rust-skills/scripts/install_skill.py --target agents-local --verify

# 3. Triage any Rust workspace or crate
python ne4x-rust-skills/scripts/rust_triage.py <path-to-crate-or-workspace> --format markdown
```

## Structure

```text
ne4x-rust-skills/
├── SKILL.md           # <18 KB core invariants & router (passes quick_validate.py)
├── README.md          # Package overview (this file)
├── references/        # 12 task-oriented Rust playbooks (Edition 2024 through Rust 1.100+)
├── scripts/           # Pure Python 3.11+ stdlib CLI tools
├── assets/            # Production Cargo, Clippy, Rustfmt, Deny, Docker & GitHub Actions templates
└── evals/             # Functional evals (evals.json) + bilingual trigger evals (trigger-evals.json)
```

## CLI Tools Summary

| Script | Purpose | Key Flags |
| --- | --- | --- |
| [rust_triage.py](./scripts/rust_triage.py) | Inspect Cargo workspace, edition/MSRV, stack, production-only hazards (`#[cfg(test)]` excluded), and installed toolchain | `--format markdown\|json`, `--max-findings N` |
| [rust_quality_gate.py](./scripts/rust_quality_gate.py) | Run `fmt`, `clippy`, `test`, `nextest`, `doc`, `miri`, `audit`, `deny`, `coverage` with `CARGO_BUILD_WARNINGS=deny`; exits `2` (`TOOLCHAIN_MISSING`) if `cargo` is absent | `--lanes ...`, `--miri`, `--audit`, `--deny`, `--coverage`, `--allow-missing-toolchain` |
| [install_skill.py](./scripts/install_skill.py) | Sync skill package with LF normalization across runtimes | `--target agents-local\|agents-global\|antigravity\|codex\|claude\|custom`, `--dest`, `--dry-run`, `--verify` |

## 12 Reference Playbooks

1. [01-language-core-and-types.md](./references/01-language-core-and-types.md) — Ownership, borrowing, `use<..>`, Edition 2024 / 1.85–1.100 (`!`, `DropGuard`, `Allocator`, `let` chains, `AsyncFn*`), typestate, `PhantomData`
2. [02-api-design-and-cargo.md](./references/02-api-design-and-cargo.md) — Official API Guidelines (`C-*`), `resolver = "3"`, `[workspace.lints]`, `[lints.cargo]`, `CARGO_BUILD_WARNINGS=deny`, `min-publish-age`, `build.rs`
3. [03-error-handling-and-resilience.md](./references/03-error-handling-and-resilience.md) — `thiserror` v2, `anyhow`, thin-pointer errors, HTTP/gRPC/FFI boundaries, `Result<T, !>`, `DropGuard`, jittered retries
4. [04-concurrency-and-async-tokio.md](./references/04-concurrency-and-async-tokio.md) — Atomics (`Ordering`), Rayon, `Pin`/`Waker`, Actors, `JoinSet`, `TaskTracker`, `CancellationToken`, graceful shutdown
5. [05-web-apis-data-and-observability.md](./references/05-web-apis-data-and-observability.md) — Axum `0.8`, Tower, Tonic gRPC, SQLx, Diesel, `reqwest`, zero-copy `serde`, `tracing` + OpenTelemetry
6. [06-cli-tui-and-system-tools.md](./references/06-cli-tui-and-system-tools.md) — `clap` derive, streaming `BufRead`, `BrokenPipe`, `ratatui` + `TestBackend`, `assert_cmd`, `insta`
7. [07-unsafe-ffi-miri-and-os.md](./references/07-unsafe-ffi-miri-and-os.md) — `unsafe extern`, `#[unsafe(no_mangle)]`, `Box::into_non_null`, `conjure_zst`, Miri (`-Zmiri-tree-borrows`), `bindgen`/`cbindgen`, `windows-rs`
8. [08-python-interop-pyo3.md](./references/08-python-interop-pyo3.md) — PyO3 `Bound<'py, T>`, `py.detach`/`allow_threads`, Rayon batching, `PyBuffer`/`rust-numpy` aliasing, `maturin` ManyLinux wheels
9. [09-macros-and-metaprogramming.md](./references/09-macros-and-metaprogramming.md) — `macro_rules!`, `$crate::__private`, proc-macros (`syn` v2, `quote`, `trybuild`)
10. [10-testing-benchmarks-and-perf.md](./references/10-testing-benchmarks-and-perf.md) — `assert_matches!`, `rstest`, `proptest`, `mockall`, `wiremock`, `#[sqlx::test]`, `nextest`, `llvm-cov`, REA oracle, `criterion`, `dhat-rs`
11. [11-wasm-and-no-std-embedded.md](./references/11-wasm-and-no-std-embedded.md) — `#![no_std]`, `alloc`, `heapless`, `embassy`, `wasm-bindgen`, WASI Preview 2, Rust 1.96 strict linking, binary-size tuning
12. [12-security-supply-chain-and-deploy.md](./references/12-security-supply-chain-and-deploy.md) — `argon2`, `pasetors`/JWT, `zeroize`, `cargo-audit`, `cargo-deny`, `min-publish-age`, Docker `musl`/`distroless`

## 7 Production Assets

- [Cargo.workspace.toml](./assets/Cargo.workspace.toml) | [clippy.toml](./assets/clippy.toml) | [rustfmt.toml](./assets/rustfmt.toml) | [deny.toml](./assets/deny.toml) | [Dockerfile.distroless](./assets/Dockerfile.distroless) | [Dockerfile.musl](./assets/Dockerfile.musl) | [ci-github-actions.yml](./assets/ci-github-actions.yml)

## Governance & Further Documentation

- [Manual do Usuário](../docs/manual/MANUAL-DO-USUARIO.md)
- [Arquitetura e Referência](../docs/manual/ARQUITETURA-E-REFERENCIA.md)
- [Guia CLI e Blueprints](../docs/manual/GUIA-CLI-E-BLUEPRINTS.md)
- [ADRs](../docs/adr/ADR-0001-ne4x-rust-skills-architecture.md) | [Spec](../docs/specs/2026-12-14-ne4x-rust-skills-spec.md) | [Story](../docs/stories/STORY-001-ne4x-rust-skills.md) | [Changelog](../CHANGELOG.md)
