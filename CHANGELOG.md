# Changelog

All notable changes to **`ne4x-rust-skills`** and this repository are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-12-14

### Added
- **Unified Super-Skill (`ne4x-rust-skills/SKILL.md`):** `11.801 bytes` core router and engineering invariants covering Rust Edition 2024 through Rust 1.100+, bilingual (`EN`/`PT-BR`) discovery triggers, and anti-rationalization discipline.
- **12 Task-Oriented Playbooks (`ne4x-rust-skills/references/01..12-*.md`):** Ownership & Type-Driven Design, API Guidelines (`C-*`) & Cargo (`resolver = "3"`, `[lints.cargo]`, `min-publish-age`, `CARGO_BUILD_WARNINGS=deny`), Error Handling (`thiserror` v2, `anyhow`, `!`, `DropGuard`), Concurrency & Tokio (`JoinSet`, `TaskTracker`, `CancellationToken`, Rayon), Web/Data/Observability (Axum `0.8`, Tonic, SQLx, Diesel, Serde, `tracing`), CLI/TUI (`clap`, `BufRead`, `ratatui`), Unsafe/FFI/Miri/`windows-rs` (`Box::into_non_null`, `conjure_zst`, Tree Borrows), Python/PyO3 (`Bound<'py, T>`, `py.detach`, `maturin`), Macros (`macro_rules!`, `syn` v2, `trybuild`), Testing/Perf/REA (`rstest`, `proptest`, `mockall`, `nextest`, `criterion`, `dhat-rs`), WASM/`#![no_std]` (Rust 1.96 strict linking, `heapless`, `embassy`), and Security/Deploy (`Argon2id`, `pasetors`, `cargo-deny`, `musl`/`distroless`).
- **3 Zero-Dependency Python 3 CLI Scripts (`ne4x-rust-skills/scripts/`):** `rust_triage.py`, `rust_quality_gate.py` (with honest `TOOLCHAIN_MISSING` exit code `2`), and `install_skill.py` (multi-runtime syncer with `--dry-run` and `--verify`).
- **7 Production Blueprints (`ne4x-rust-skills/assets/`):** `Cargo.workspace.toml`, `clippy.toml`, `rustfmt.toml`, `deny.toml`, `Dockerfile.distroless`, `Dockerfile.musl`, and `ci-github-actions.yml`.
- **Evaluation Suites (`ne4x-rust-skills/evals/`):** `evals.json` (4 benchmark tasks / 28 assertions, validated at `100.0%` vs `75.0%` baseline) and `trigger-evals.json` (20 bilingual trigger queries).
- **Documentation, Manual & Governance (`docs/`):** Complete Portuguese user manual and technical/CLI guides in `docs/manual/`, architectural decision records (`ADR-0001`, `ADR-0002`, `ADR-0003`), technical specification, and AIOX story `STORY-001`.
