# Technical Specification: `ne4x-rust-skills`

- **Version:** 1.0.0
- **Date:** 2026-12-14
- **Architecture Reference:** [ADR-0001](../adr/ADR-0001-ne4x-rust-skills-architecture.md)

## 1. Purpose & Scope

Build a canonical, production-grade Rust engineering skill at `ne4x-rust-skills/` synthesizing idiomatic systems knowledge, Rust Edition 2024 and Rust 1.85-1.100 language/Cargo features, official Rust API Guidelines (`C-*`), Miri/FFI/Windows-rs soundness discipline, WebAssembly (`wasm32`/WASI), `#![no_std]` embedded development, Python acceleration via PyO3, and deterministic CLI-first workspace tooling.

## 2. Functional Requirements

- **FR-01 (Skill Entrypoint & Routing):** `ne4x-rust-skills/SKILL.md` provides YAML frontmatter (`name: ne4x-rust-skills`, `description` starting with `Use when...` with EN/PT-BR triggers and zero angle brackets), core engineering invariants, modern Rust 1.85-1.100 delta table, and a trigger-to-playbook routing table pointing to `references/01..12-*.md` and `assets/*`.
- **FR-02 (12 Task-Oriented Playbooks):** Consolidate without duplication into:
  1. `01-language-core-and-types.md`
  2. `02-api-design-and-cargo.md`
  3. `03-error-handling-and-resilience.md`
  4. `04-concurrency-and-async-tokio.md`
  5. `05-web-apis-data-and-observability.md`
  6. `06-cli-tui-and-system-tools.md`
  7. `07-unsafe-ffi-miri-and-os.md`
  8. `08-python-interop-pyo3.md`
  9. `09-macros-and-metaprogramming.md`
  10. `10-testing-benchmarks-and-perf.md`
  11. `11-wasm-and-no-std-embedded.md`
  12. `12-security-supply-chain-and-deploy.md`
- **FR-03 (Deterministic Triage CLI):** `scripts/rust_triage.py <path> [--format json|markdown] [--max-findings N]` inspects Cargo workspace/crate topology, editions, MSRV, `[workspace.lints]`/`[lints.cargo]`, dependency stacks, production vs `#[cfg(test)]` hazards (`unsafe` without `// SAFETY:`, `.unwrap()`/`.expect(` in prod, blocking calls in `async`, Edition 2024 / Rust 1.99-1.100 hazards like `static mut`, bare `extern "C"`, `#[no_mangle]`, `env::set_var`, `Box::leak`), toolchain probes, and recommended playbooks.
- **FR-04 (Honest Quality Gate CLI):** `scripts/rust_quality_gate.py <path> [--format json|markdown] [--lanes fmt,clippy,test,doc] [--miri] [--audit] [--deny] [--coverage]` probes `cargo`/`rustc` first, reports `TOOLCHAIN_MISSING` with exit code `2` (or `0` with `--allow-missing-toolchain`) when absent, and executes requested lanes with `CARGO_BUILD_WARNINGS=deny` (plus clippy `-D warnings` fallback) and phase timings when present.
- **FR-05 (Multi-Agent Installer CLI):** `scripts/install_skill.py` installs/syncs `ne4x-rust-skills/` cleanly to `antigravity`, `codex`, `claude`, `agents-local`, `agents-global`, or `custom` destinations with `--dry-run` and `--verify`.
- **FR-06 (Production Assets):** `assets/` includes `Cargo.workspace.toml`, `clippy.toml`, `rustfmt.toml`, `deny.toml`, `Dockerfile.distroless`, `Dockerfile.musl`, and `ci-github-actions.yml`.
- **FR-07 (Evaluation Suites):** `evals/evals.json` (4 realistic multi-domain tasks with objective expectations) and `evals/trigger-evals.json` (20 bilingual EN/PT-BR should/should-not-trigger queries).
- **FR-08 (TDD Benchmark Evidence):** Execute RED (`without_skill`), GREEN (`with_skill`), and REFACTOR cycles in the session artifact directory and generate static HTML review reports via `skill-creator` tooling.

## 3. Non-Functional Requirements

- **NFR-01 (Encoding & Line Endings):** Every file under `ne4x-rust-skills/` and `docs/` uses UTF-8 without BOM and LF (`\n`) line endings.
- **NFR-02 (Context Budget):** `ne4x-rust-skills/SKILL.md` stays strictly under `18,000` bytes (`< 400` lines).
- **NFR-03 (Zero External Python Dependencies):** All scripts in `ne4x-rust-skills/scripts/` use Python 3.11+ standard library only (`tomllib`, `argparse`, `json`, `pathlib`, `re`, `shutil`, `subprocess`, `time`).
- **NFR-04 (Schema & Validator Compliance):** `quick_validate.py ne4x-rust-skills` passes with exit code `0`.
- **NFR-05 (Honest Verification):** Agents and scripts never fabricate passing `cargo` / `rustc` / `miri` execution when toolchains are unavailable (`TOOLCHAIN_MISSING`).
- **NFR-06 (Repository Boundaries):** `exemplos-skills/` and `exemplos-codigos/` remain untouched; no `git commit` or `git push` is executed.

## 4. Acceptance Criteria

1. `quick_validate.py ne4x-rust-skills` outputs `Skill is valid!`.
2. `test_scripts.py` passes 100% of automated unit and integration checks for all 3 scripts.
3. All 12 playbooks (250-430 lines each, with TOC when >300 lines), 7 assets, `README.md`, and 2 eval files exist, resolve all relative links, and pass UTF-8/LF audit.
4. `with_skill` achieves `>= 95%` pass rate on the 4 evaluation tasks and outperforms `without_skill` baseline in `benchmark.json`.
5. Static HTML viewers (`ne4x-rust-skills-benchmark-review.html` and `ne4x-rust-skills-trigger-review.html`) are generated cleanly.
