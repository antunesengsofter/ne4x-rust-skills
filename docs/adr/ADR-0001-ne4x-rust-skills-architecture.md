# ADR-0001: Unified Router + Progressive Disclosure Architecture for `ne4x-rust-skills`

- **Status:** Accepted
- **Date:** 2026-12-14
- **Owners:** Antunes, Orion (AIOX Master Orchestrator)

## Context

We are building `ne4x-rust-skills` at `ne4x-rust-skills/` to serve as a comprehensive, modern Rust engineering skill (covering Rust Edition 2024 and Rust 1.85 through 1.100, systems/async/web/CLI/FFI/PyO3/macros/WASM/`no_std`/security/deploy) compatible with Antigravity, OpenAI Codex, and Claude Code.

Two competing structural topologies were evaluated:
1. **35+ Chapter/Guide Split or Micro-Files:** Preserving 16 book chapters plus 17 crate guides or 40+ micro-files increases navigation overhead and causes agents to read multiple overlapping files per task.
2. **Multi-Skill Pack:** Splitting into ~8 separate `SKILL.md` skills risks trigger collisions, duplicated core invariants (ownership, error boundaries, `unsafe`/Miri, honest verification), and higher baseline session context cost.
3. **Unified Super-Skill with Router + Progressive Disclosure (Selected):** A single canonical `SKILL.md` (<18,000 bytes) acting as an engineering invariant core and deterministic router, backed by 12 task-oriented playbooks in `references/`, 3 zero-dependency Python 3 stdlib CLI tools in `scripts/`, 7 production blueprints in `assets/`, and bilingual evaluation suites in `evals/`.

## Decision

1. Adopt the **Unified Router + Progressive Disclosure** topology in `ne4x-rust-skills/`.
2. Write the skill body, references, scripts, and assets in **high-density International Technical English** (~25% lower context token overhead, zero filler), while providing **bilingual EN + PT-BR trigger terms** in `SKILL.md` frontmatter `description` and instructing the agent to reply in the user's language.
3. Bundle deterministic Python 3 stdlib CLI scripts (`rust_triage.py`, `rust_quality_gate.py`, `install_skill.py`) so agents inspect Cargo workspaces and verify toolchains in one call rather than running noisy ad-hoc grep/check loops or fabricating compiler results when `cargo` is absent.
4. Keep `ne4x-rust-skills/` as the canonical Source of Truth and sync on-demand to runtime folders (`.agents/skills/`, `~/.agents/skills/`, `.claude/skills/`, `.codex/skills/`) via `install_skill.py`.

## Consequences

- **Positive:**
  - Single activation point eliminates cross-skill routing ambiguity and keeps `SKILL.md` strictly under the 20,000-byte compaction/budget threshold.
  - Agents load at most 1-2 reference playbooks per task (`references/01..12-*.md`).
  - `rust_triage.py` and `rust_quality_gate.py` enforce CLI-first observability and honest `TOOLCHAIN_MISSING` reporting.
- **Negative / Trade-offs:**
  - Updating a cross-cutting rule requires checking `SKILL.md` plus the owning playbook in `references/` so they stay synchronized.
  - Scripts depend on Python 3.11+ (`tomllib` in stdlib); older Python 3.8-3.10 runtimes are out of scope unless a TOML fallback is added later.
