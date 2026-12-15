# Arquitetura e Referência Técnica — `ne4x-rust-skills`

Documentação arquitetural detalhada, mapa dos 12 playbooks, metodologia TDD aplicada à criação de skills, resultados empíricos do benchmark A/B e diretrizes de manutenção.

---

## 1. Arquitetura em 3 Camadas (*Progressive Disclosure*)

Para maximizar precisão sem inflar o consumo de contexto dos agentes (veja [ADR-0001](../adr/ADR-0001-ne4x-rust-skills-architecture.md)), a skill opera em três níveis:

1. **Camada 1 — Metadados YAML (~100 palavras sempre em contexto):**
   `name: ne4x-rust-skills` e `description` otimizada para SDO (*Skill Discovery Optimization*) com sintomas e termos de busca em inglês e português, sem resumir o fluxo interno para evitar que o agente pule a leitura do corpo.
2. **Camada 2 — Roteador e Invariantes (`SKILL.md`, `11.801 bytes` / `122 linhas`):**
   Mantida abaixo do teto de `18.000 bytes` (limite de segurança frente ao corte de `20.000` caracteres em compactações). Contém regra de idioma, chamada obrigatória de triagem determinística, matrizes decisórias (ownership, Edition 2024/1.85–1.100, erros, execução/async, dispatch, soundness/REA), tabela de roteamento e tabela anti-racionalização.
3. **Camada 3 — Recursos Carregados Sob Demanda (`references/`, `scripts/`, `assets/`):**
   O agente carrega apenas os `1` ou `2` playbooks pertinentes à tarefa ativa e executa scripts Python stdlib sem carregar seu código-fonte no contexto.

---

## 2. Mapa Detalhado dos 12 Playbooks (`ne4x-rust-skills/references/`)

| # | Arquivo | Linhas | Cobertura Principal e Marcos Modernos |
| --- | --- | --- | --- |
| 01 | [01-language-core-and-types.md](../../ne4x-rust-skills/references/01-language-core-and-types.md) | 273 | Ownership, `Cell`/`RefCell`/`Mutex`/`Arc`, split borrows, `use<..>`, `async \|\|`/`AsyncFn*`, `let` chains, `cfg_select!`, `!`, `DropGuard`, `Allocator`, typestate, `PhantomData`, `Cow` |
| 02 | [02-api-design-and-cargo.md](../../ne4x-rust-skills/references/02-api-design-and-cargo.md) | 262 | Checklist oficial `C-*` (`api-guidelines`), sealed traits, `#[non_exhaustive]`, `impl RangeBounds`, `resolver = "3"`, `[workspace.lints]`, `[lints.cargo]` (`unused_dependencies`), `CARGO_BUILD_WARNINGS=deny`, `min-publish-age`, `build.rs` |
| 03 | [03-error-handling-and-resilience.md](../../ne4x-rust-skills/references/03-error-handling-and-resilience.md) | 276 | `thiserror` v2 (`core::error::Error`), `anyhow`, thin-pointer boxed `Error`, fronteiras `IntoResponse` / `tonic::Status` / FFI `catch_unwind`, `Result<T, !>`, `DropGuard`, retries com jitter e cancelamento |
| 04 | [04-concurrency-and-async-tokio.md](../../ne4x-rust-skills/references/04-concurrency-and-async-tokio.md) | 257 | `Send`/`Sync`, `Ordering` (`Relaxed`..`SeqCst`), `Atomic*::update`, Rayon, `Future`/`Pin`/`Waker::noop`, Actor (`mpsc`+`oneshot`), `JoinSet`, `TaskTracker`, `CancellationToken`, `watch`/`broadcast`, shutdown gracioso |
| 05 | [05-web-apis-data-and-observability.md](../../ne4x-rust-skills/references/05-web-apis-data-and-observability.md) | 254 | Axum `0.8` (`/{id}`) + Tower (`LoadShed`, `ConcurrencyLimit`, `Timeout`), `FromRequestParts`, Tonic gRPC, SQLx (`PgPool`, `SQLX_OFFLINE`) vs Diesel (`spawn_blocking`/`diesel-async`), `reqwest` singleton, `serde` zero-copy, `tracing` JSON + OpenTelemetry |
| 06 | [06-cli-tui-and-system-tools.md](../../ne4x-rust-skills/references/06-cli-tui-and-system-tools.md) | 259 | Separação `main.rs`+`lib.rs`, `clap` v4 derive, `Box<dyn BufRead>`, `read_until(b'\n')`, `BrokenPipe`, `ratatui` + `TestBackend`, `indicatif` em `stderr`, `assert_cmd` + `insta` |
| 07 | [07-unsafe-ffi-miri-and-os.md](../../ne4x-rust-skills/references/07-unsafe-ffi-miri-and-os.md) | 254 | `#![deny(unsafe_op_in_unsafe_fn)]`, `unsafe extern`, `#[unsafe(no_mangle)]`, `Box::into_non_null`/`from_non_null` (1.99+), `conjure_zst` (1.100+), `DropGuard`, `VaList` C-variadics (1.99+), `bindgen`/`cbindgen`, Miri (`-Zmiri-tree-borrows`, limites), `windows-rs`/`windows-sys` |
| 08 | [08-python-interop-pyo3.md](../../ne4x-rust-skills/references/08-python-interop-pyo3.md) | 254 | `Bound<'py, T>`, `#[pyclass(frozen)]`, exceções `create_exception!`, armadilha `extension-module` em `cargo test`, `py.detach`/`allow_threads` + Rayon, aliasing em `PyBuffer`/`rust-numpy`, `maturin` + ManyLinux Docker + `.pyi` stubs |
| 09 | [09-macros-and-metaprogramming.md](../../ne4x-rust-skills/references/09-macros-and-metaprogramming.md) | 263 | `macro_rules!` Edition 2024 (`expr`, fragment specifiers), `$crate::__private`, `@rule` helpers, proc-macros (`syn` v2, `quote_spanned`, `parse_nested_meta`, `#[proc_macro_attribute]`), `trybuild` UI fail tests |
| 10 | [10-testing-benchmarks-and-perf.md](../../ne4x-rust-skills/references/10-testing-benchmarks-and-perf.md) | 255 | `assert_matches!` (1.96+), `tokio::time::pause`, `rstest`, `proptest`, `mockall`, `wiremock`, `#[sqlx::test]`, `cargo-nextest`, `cargo-llvm-cov`, protocolo REA (oráculo antes de otimizar), `criterion`, `dhat-rs`, `#[target_feature]` (1.86+), `cargo-fuzz` |
| 11 | [11-wasm-and-no-std-embedded.md](../../ne4x-rust-skills/references/11-wasm-and-no-std-embedded.md) | 265 | Features aditivas (`std`/`alloc`/`heapless`/`libm`), `portable-atomic`, `embassy`, `defmt`, `wasm-bindgen`, WASI Preview 2 (`wit-bindgen`), linker estrito Rust 1.96+ (`wasm_import_module`), `[profile.release]` (`opt-level="z"`, `lto="fat"`, `panic="abort"`), `twiggy`/`wasm-opt` |
| 12 | [12-security-supply-chain-and-deploy.md](../../ne4x-rust-skills/references/12-security-supply-chain-and-deploy.md) | 250 | `Argon2id` em `spawn_blocking`, `pasetors` (`v4.local`) vs JWT pinado, `zeroize`, `subtle::ConstantTimeEq`, `cargo-audit`, `cargo-deny`, `min-publish-age`, containers `distroless` e static `musl` 1.2.5 (`scratch`), NGINX TLS |

---

## 3. Metodologia TDD e Resultados Empíricos do Benchmark A/B

A construção seguiu o ciclo **RED → GREEN → REFACTOR** da skill `writing-skills` combinado ao harness de `skill-creator`:

1. **Fase RED (`without_skill`):** Antes da escrita de `SKILL.md`, 4 subagentes independentes executaram as 4 tarefas de [evals.json](../../ne4x-rust-skills/evals/evals.json) (`eval-1-tokio-axum-cancel`, `eval-2-unsafe-ffi-pyo3-miri`, `eval-3-edition2024-api-cargo`, `eval-4-nostd-wasm-triage`).
   - **Lacunas reais observadas no baseline:** hesitação sobre a estabilização de `!` no Rust 1.100, uso do lint antigo `unused_crate_dependencies` em vez de `[workspace.lints.cargo] unused_dependencies`, omissão de `CARGO_BUILD_WARNINGS=deny` (1.97+) e `min-publish-age` (1.100+), ausência de `Box::into_non_null` (1.99+) e `conjure_zst::<Python<'_>>()` (1.100+), ativação incondicional de `pyo3/extension-module` (que quebra `cargo test`) e falta de triagem automatizada.
2. **Fase GREEN (`with_skill`):** Após publicar `SKILL.md`, os 12 playbooks e os scripts CLI, 4 novos subagentes executaram exatamente os mesmos 4 prompts usando `ne4x-rust-skills`.

| Métrica (`iteration-1`) | `with_skill` (`ne4x-rust-skills`) | `without_skill` (Baseline) | Delta |
| --- | --- | --- | --- |
| **Pass Rate Médio** | **100,0%** (`28/28`, `stddev: 0.0`) | `75,0%` (`21/28`, `stddev: 0.244`) | **`+0.25` (+25,0 pp)** |
| **Eval 1 (`tokio-axum-cancel`)** | `7/7` (`100%`) | `7/7` (`100%`) | `0` (com Axum `0.8` + `TOOLCHAIN_MISSING`) |
| **Eval 2 (`unsafe-ffi-pyo3-miri`)** | `7/7` (`100%`) | `6/7` (`85,7%`) | `+14,3 pp` |
| **Eval 3 (`edition2024-api-cargo`)** | `7/7` (`100%`) | `3/7` (`42,9%`) | **`+57,1 pp`** |
| **Eval 4 (`nostd-wasm-triage`)** | `7/7` (`100%`) | `5/7` (`71,4%`) | **`+28,6 pp`** |
| **Duração Média** | `288,5 s` | `397,75 s` | **`-109,2 s`** |
| **Tokens Estimados (saída)** | `5.806,5` | `6.606,0` | **`-800`** |

*(Nota sobre medição de tokens: os tokens de saída foram estimados por `chars / 4` porque o runtime local não expôs contagem nativa do tokenizer por subagente; durações medidas via timestamps do log de execução.)*

---

## 4. Manutenção e Contribuição

Ao atualizar ou expandir `ne4x-rust-skills`:
1. **Orçamento e Schema:** Mantenha `ne4x-rust-skills/SKILL.md` abaixo de `18.000 bytes`, sem `<` ou `>` no campo YAML `description:`, e rode `python .agents/skills/skill-creator/scripts/quick_validate.py ne4x-rust-skills`.
2. **Playbooks:** Mantenha cada arquivo em `references/01..12-*.md` entre `250` e `430` linhas com `## Table of Contents`, em inglês técnico denso e sem frases genéricas.
3. **Encoding:** Preserve UTF-8 sem BOM e fim de linha LF (`\n`), conforme `.editorconfig`.
4. **Testes dos Scripts:** Sempre execute a suíte `unittest` dos scripts CLI após qualquer alteração em `scripts/`.
5. **Decisões Arquiteturais:** Registre mudanças estruturais como novo ADR sequencial em `docs/adr/` (`ADR-0004-...`) sem apagar ADRs anteriores.
