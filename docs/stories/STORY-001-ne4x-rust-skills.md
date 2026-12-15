# Story STORY-001: Build and Benchmark `ne4x-rust-skills`

- **Status:** Done
- **Spec:** [2026-12-14-ne4x-rust-skills-spec.md](../specs/2026-12-14-ne4x-rust-skills-spec.md)
- **ADR:** [ADR-0001-ne4x-rust-skills-architecture.md](../adr/ADR-0001-ne4x-rust-skills-architecture.md)

## Story

As a Rust developer using AI coding agents (Antigravity, Codex, Claude Code), I want a unified, modern, token-efficient, and empirically benchmarked super-skill at `ne4x-rust-skills/` so that agents produce sound Edition 2024 / Rust 1.85-1.100 code, follow official API and Miri safety standards, run deterministic workspace triage, and report toolchain verification honestly.

## Acceptance Criteria

- [x] Canonical structure created in `ne4x-rust-skills/` (`SKILL.md`, `README.md`, 12 playbooks in `references/`, 3 stdlib Python scripts in `scripts/`, 7 blueprints in `assets/`, 2 eval suites in `evals/`).
- [x] `SKILL.md` stays under `18,000` bytes and passes `quick_validate.py`.
- [x] RED baseline (`without_skill`) executed before skill authoring; baseline failures documented.
- [x] Python CLI scripts tested via TDD (`test_scripts.py`) and verified against `exemplos-codigos/vt100-rust` (read-only).
- [x] GREEN (`with_skill`) and REFACTOR passes achieve `>= 95%` assertion pass rate and generate static HTML review viewers in the session artifact directory.
- [x] All files in `ne4x-rust-skills/` and `docs/` pass UTF-8 (no BOM), LF line-ending, and relative-link integrity audits; `git status` shows no unintended artifacts.

## Tasks

- [x] Task 1: Governance artifacts (`ADR-0001`, Spec, Story, `task.md`)
- [x] Task 2: RED baseline fixture + 4 parallel `without_skill` runs
- [x] Task 3: TDD for `rust_triage.py`, `rust_quality_gate.py`, `install_skill.py` + 7 `assets/` blueprints
- [x] Task 4: Author 12 reference playbooks (`references/01..12-*.md`)
- [x] Task 5: Author `SKILL.md`, `README.md`, `evals/evals.json`, `evals/trigger-evals.json`
- [x] Task 6: GREEN/REFACTOR benchmark runs + grading + aggregation + static HTML viewers
- [x] Task 7: Final audit, story closure, and completion report

## File List

- `docs/adr/ADR-0001-ne4x-rust-skills-architecture.md`
- `docs/specs/2026-12-14-ne4x-rust-skills-spec.md`
- `docs/stories/STORY-001-ne4x-rust-skills.md`
- `ne4x-rust-skills/SKILL.md`
- `ne4x-rust-skills/README.md`
- `ne4x-rust-skills/scripts/rust_triage.py`
- `ne4x-rust-skills/scripts/rust_quality_gate.py`
- `ne4x-rust-skills/scripts/install_skill.py`
- `ne4x-rust-skills/references/01-language-core-and-types.md`
- `ne4x-rust-skills/references/02-api-design-and-cargo.md`
- `ne4x-rust-skills/references/03-error-handling-and-resilience.md`
- `ne4x-rust-skills/references/04-concurrency-and-async-tokio.md`
- `ne4x-rust-skills/references/05-web-apis-data-and-observability.md`
- `ne4x-rust-skills/references/06-cli-tui-and-system-tools.md`
- `ne4x-rust-skills/references/07-unsafe-ffi-miri-and-os.md`
- `ne4x-rust-skills/references/08-python-interop-pyo3.md`
- `ne4x-rust-skills/references/09-macros-and-metaprogramming.md`
- `ne4x-rust-skills/references/10-testing-benchmarks-and-perf.md`
- `ne4x-rust-skills/references/11-wasm-and-no-std-embedded.md`
- `ne4x-rust-skills/references/12-security-supply-chain-and-deploy.md`
- `ne4x-rust-skills/assets/Cargo.workspace.toml`
- `ne4x-rust-skills/assets/clippy.toml`
- `ne4x-rust-skills/assets/rustfmt.toml`
- `ne4x-rust-skills/assets/deny.toml`
- `ne4x-rust-skills/assets/Dockerfile.distroless`
- `ne4x-rust-skills/assets/Dockerfile.musl`
- `ne4x-rust-skills/assets/ci-github-actions.yml`
- `ne4x-rust-skills/evals/evals.json`
- `ne4x-rust-skills/evals/trigger-evals.json`
