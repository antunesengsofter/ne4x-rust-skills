# ADR-0003: Bilingual SDO Discovery, Technical English Body, and Rust 1.85–1.100 Baseline

- **Status:** Accepted
- **Date:** 2026-12-14
- **Owners:** Antunes, Orion (AIOX Master Orchestrator)
- **Related:** [ADR-0001](./ADR-0001-ne4x-rust-skills-architecture.md)

## Context

Many existing Rust agent skills and books target Rust 2018/2021 crates (2021–2023), omitting Edition 2024 breaking changes and Rust 1.85–1.100 standard library and Cargo stabilizations. Additionally, while the repository user works primarily in Portuguese (`PT-BR`), skill markdown loaded into agent context competes directly with conversation history and codebase files.

## Decision

1. **Body Language:** Author `ne4x-rust-skills/SKILL.md`, `references/01..12-*.md`, `scripts/`, and `assets/` in concise **International Technical English** (~25% lower token overhead, reusable globally) while instructing the agent in `SKILL.md` to **always respond in the user's prompt language** and keep Rust identifiers/errors canonical.
2. **Bilingual SDO Frontmatter:** Author `SKILL.md`'s YAML `description` starting with `"Use when..."`, free of `<` / `>` angle brackets (`quick_validate.py` constraint) and free of workflow summaries, packed with concrete English and Portuguese triggers/symptoms.
3. **Human Documentation Language:** Author the project's human manual in `docs/manual/` in clear **Portuguese (PT-BR)** matching `AGENTS.md` and `README.md`.
4. **Modern Rust Baseline (Edition 2024 through Rust 1.100):** Anchor all playbooks on verified primary-source milestones up to Rust 1.100 (`!`, `DropGuard`, `Allocator`, `conjure_zst`, `[lints.cargo]`, `min-publish-age`, `Box::into_non_null`, `CARGO_BUILD_WARNINGS=deny`, WASM 1.96 strict linking, `cfg_select!`, `let` chains, `AsyncFn*`, RPIT `use<..>`, `unsafe extern`, `#[unsafe(no_mangle)]`), validated empirically with TDD RED/GREEN subagent benchmarks.

## Alternatives Considered

### Option A: PT-BR-Only Skill Body and References
- **Pros:** Matches `AGENTS.md` language directly.
- **Cons:** ~25% higher token consumption inside agent context windows and limits open-source/cross-team distribution.
- **Rejected:** Token efficiency in `SKILL.md` and `references/` favors technical English while keeping `docs/manual/` in PT-BR for human onboarding.

### Option B: Conservative Rust 2021 Baseline
- **Pros:** Compatible with older compilers without mentioning newer APIs.
- **Cons:** Baseline (`without_skill`) subagent testing proved models hedge or give outdated workarounds for Rust 1.96–1.100 features (scoring only `42.9%` on `eval-3-edition2024-api-cargo`).
- **Rejected:** Directly defeated by RED/GREEN benchmark evidence (`42.9%` -> `100.0%` on Eval 3).

## Consequences

- **Positive:**
  - `ne4x-rust-skills` triggers reliably on both PT-BR and EN prompts while keeping `SKILL.md` at `11.801 bytes`.
  - Measurable `+25.0 pp` (`100.0%` vs `75.0%`) pass-rate gain and `-800` avg output tokens in A/B benchmark evaluation.
- **Negative / Trade-offs:**
  - Maintainers must update `references/` and `SKILL.md` whenever major Rust stable releases stabilize breaking Cargo/linker/language rules.
