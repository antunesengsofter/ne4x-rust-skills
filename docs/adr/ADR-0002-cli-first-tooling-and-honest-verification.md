# ADR-0002: CLI-First Tooling in Python 3 Stdlib and Honest Toolchain Verification

- **Status:** Accepted
- **Date:** 2026-12-14
- **Owners:** Antunes, Orion (AIOX Master Orchestrator)
- **Related:** [ADR-0001](./ADR-0001-ne4x-rust-skills-architecture.md)

## Context

Agents working on Rust repositories frequently waste context reading dozens of `.rs` and `Cargo.toml` files manually, conflate `.unwrap()` inside `#[cfg(test)]` unit tests with production panic hazards, or claim that `cargo check`/`cargo test` passed in environments where no Rust toolchain is installed. We needed deterministic, cross-platform CLI tools bundled directly inside `ne4x-rust-skills/scripts/` following AIOX Constitution Article I (CLI First) and REA evidence discipline.

## Decision

1. Implement all bundled CLI tools (`rust_triage.py`, `rust_quality_gate.py`, `install_skill.py`) using **Python 3.11+ standard library only** (`tomllib`, `argparse`, `json`, `pathlib`, `re`, `shutil`, `subprocess`, `time`) with zero third-party `pip` dependencies.
2. Separate `#[cfg(test)]` scopes and `tests/`/`benches/`/`examples/` directories from production code in `rust_triage.py` via brace-depth tracking so test-only `.unwrap()` calls do not trigger false-positive production warnings.
3. Have `rust_quality_gate.py` probe `cargo` and `rustc` before executing lanes: if missing, emit structured `TOOLCHAIN_MISSING` status with exit code `2` (or `0` only with `--allow-missing-toolchain`) and an explicit notice forbidding agents from claiming build/test success.
4. Set `CARGO_BUILD_WARNINGS=deny` (Rust 1.97+) and `RUSTDOCFLAGS=-D warnings` inside `rust_quality_gate.py` so CI/gate checks catch warnings without mutating `RUSTFLAGS` and busting Cargo's build cache.

## Alternatives Considered

### Option A: Node.js / TypeScript CLI Scripts
- **Pros:** Node 26 is available on the host; strong TypeScript ecosystem.
- **Cons:** Requires either transpilation/build artifacts or third-party TOML parsers (`smol-toml`), adding install/build friction on fresh machines.
- **Rejected:** Python 3.11+ includes `tomllib` natively in the standard library and runs identically on Windows, macOS, and Linux with zero setup.

### Option B: Precompiled Rust Binary Tools
- **Pros:** Fast execution and native Cargo metadata parsing via `cargo_metadata`.
- **Cons:** Requires shipping platform-specific binaries or compiling with `cargo`—which fails completely on hosts lacking a Rust toolchain.
- **Rejected:** Breaks portability and prevents triage on toolchain-less hosts.

### Option C: Pure Prose Instructions Without Scripts
- **Pros:** Zero script maintenance.
- **Cons:** Reintroduces ad-hoc multi-file grep loops, inconsistent hazard detection, and hallucinated `cargo` verification claims.
- **Rejected:** Violates CLI-First and REA deterministic evidence principles.

## Consequences

- **Positive:**
  - Single-command workspace inspection and honest `TOOLCHAIN_MISSING` enforcement across Windows, macOS, and Linux with zero `pip install` steps.
  - Automated unit/integration coverage via `unittest` (`test_scripts.py`, 6/6 tests passing).
- **Negative / Trade-offs:**
  - Requires Python 3.11 or newer (`tomllib` dependency).
  - Static regex/brace scanning in `rust_triage.py` is fast and toolchain-independent, but complex macro-generated `async`/test blocks remain best verified by `rustc`/`clippy` when the toolchain is installed.
