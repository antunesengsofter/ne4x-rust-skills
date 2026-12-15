# Manual do Usuário — `ne4x-rust-skills`

Guia prático para instalar, ativar, operar e depurar projetos Rust assistidos por IA usando a super-skill **`ne4x-rust-skills`** no **Antigravity**, **OpenAI Codex** e **Claude Code**.

---

## 1. Visão Geral e Escopo

`ne4x-rust-skills` é uma skill unificada de engenharia Rust que combina um roteador enxuto ([SKILL.md](../../ne4x-rust-skills/SKILL.md), `11.801 bytes`) com 12 playbooks temáticos sob demanda, 3 scripts CLI determinísticos em Python e 7 blueprints de configuração para produção.

**Domínios cobertos:**
- **Linguagem Core & Tipagem:** Rust Edition 2024 e recursos estabilizados até Rust 1.100 (`!`, `DropGuard`, `Allocator`, `cfg_select!`, `let` chains, `async ||` / `AsyncFn*`, `use<..>`, trait upcasting, `get_disjoint_mut`, typestate, `PhantomData`).
- **APIs & Cargo:** Rust API Guidelines oficiais (`C-*`), Cargo workspaces, `resolver = "3"`, `[workspace.lints]`, `[lints.cargo]` (`unused_dependencies`), MSRV, `min-publish-age` e `CARGO_BUILD_WARNINGS=deny`.
- **Erros & Resiliência:** `thiserror` v2, `anyhow`, `Result<T, !>`, mapeamento seguro de fronteiras HTTP/gRPC/FFI e rollback com `DropGuard`.
- **Concorrência & Async:** Threads, atomics, Rayon, `Future`/`Pin`/`Waker`, Tokio `JoinSet`, `TaskTracker`, `CancellationToken`, canais limitados (*bounded*) e shutdown gracioso (`SIGINT` + `SIGTERM`).
- **Web, Dados & Observabilidade:** Axum (`0.7`/`0.8`), Tower, Actix Web, Tonic gRPC, Reqwest, SQLx, Diesel, Serde zero-copy e `tracing` + OpenTelemetry.
- **CLIs & TUIs:** `clap` derive, streaming `BufRead`/`BrokenPipe`, `ratatui` com `TestBackend`, `assert_cmd` e `insta`.
- **Unsafe, FFI, Miri & OS:** Contratos `// SAFETY:`, `unsafe extern`, `#[unsafe(no_mangle)]`, `Box::into_non_null` (1.99+), `conjure_zst` (1.100+), Miri (`-Zmiri-tree-borrows`, `-Zmiri-strict-provenance`), `bindgen`/`cbindgen` e `windows-rs`.
- **Python + Rust (PyO3):** `Bound<'py, T>`, batching FFI, liberação do GIL (`py.detach`/`allow_threads`), Rayon, `rust-numpy` e empacotamento `maturin` ManyLinux.
- **Macros, Testes, Performance, WASM, `#![no_std]` & Segurança:** `macro_rules!`, proc-macros (`syn` v2, `trybuild`), `rstest`/`proptest`/`mockall`/`nextest`/`llvm-cov`/`criterion`, `wasm-bindgen`/WASI Preview 2 + regra de linker Rust 1.96+, `#![no_std]`/`heapless`/`embassy`, `argon2`, `pasetors`/JWT, `cargo-audit`/`cargo-deny` e Docker `musl`/`distroless`.

---

## 2. Pré-requisitos

| Componente | Requisito | Obrigatório? | Observação |
| --- | --- | --- | --- |
| **Python** | `3.11+` (`tomllib` nativo na stdlib) | Sim (para os scripts CLI) | Zero dependências `pip` externas exigidas pelos 3 scripts |
| **PyYAML** | Módulo `yaml` no Python | Apenas para `quick_validate.py` | Usado pelo validador do `skill-creator` |
| **Toolchain Rust** | `rustc`, `cargo`, `clippy`, `rustfmt` | Opcional | Se ausente no `PATH`, a skill e `rust_quality_gate.py` reportam `TOOLCHAIN_MISSING` sem fabricar resultados |
| **Ferramentas extras** | `miri`, `cargo-nextest`, `cargo-audit`, `cargo-deny`, `cargo-llvm-cov` | Opcional | Habilitam os lanes avançados do `rust_quality_gate.py` |

---

## 3. Instalação e Ativação nos Agentes

A pasta canônica (*Source of Truth*) fica em `ne4x-rust-skills/` na raiz deste repositório. Para ativá-la em um agente, use o instalador [install_skill.py](../../ne4x-rust-skills/scripts/install_skill.py).

### Simular antes de copiar (`--dry-run --verify`)
```powershell
python ne4x-rust-skills/scripts/install_skill.py --target agents-local --verify --dry-run
```

### Ativar por runtime alvo
```powershell
# 1. Antigravity + OpenAI Codex no repositório atual (.agents/skills/ne4x-rust-skills)
python ne4x-rust-skills/scripts/install_skill.py --target agents-local --verify

# 2. Escopo global compartilhado (~/.agents/skills/ne4x-rust-skills)
python ne4x-rust-skills/scripts/install_skill.py --target agents-global --verify

# 3. Antigravity global (~/.gemini/antigravity/skills/ne4x-rust-skills)
python ne4x-rust-skills/scripts/install_skill.py --target antigravity --verify

# 4. Codex específico do projeto (.codex/skills/ne4x-rust-skills)
python ne4x-rust-skills/scripts/install_skill.py --target codex --verify

# 5. Claude Code específico do projeto (.claude/skills/ne4x-rust-skills)
python ne4x-rust-skills/scripts/install_skill.py --target claude --verify

# 6. Diretório customizado
python ne4x-rust-skills/scripts/install_skill.py --target custom --dest "C:\caminho\skills\ne4x-rust-skills" --verify
```

> **Dica:** Após instalar ou atualizar a skill em uma pasta de runtime, abra uma **nova sessão** no Antigravity, Codex ou Claude Code para recarregar os metadados do frontmatter.

---

## 4. Como Usar no Dia a Dia (Prompts Práticos)

A `description` da skill possui gatilhos bilíngues (`EN` e `PT-BR`). Basta descrever o problema naturalmente no idioma de sua preferência — o agente responde no seu idioma mantendo identificadores Rust, códigos do compilador (`E0382`, `E0502`, `E0277`) e chaves `Cargo.toml` no formato canônico.

| Cenário | Exemplo de Prompt | Playbooks Acionados Automaticamente |
| --- | --- | --- |
| **Async / Axum / SQLx** | *"Nosso serviço Axum + Tokio trava sob carga e derruba conexões no SIGTERM. Refatore com backpressure e erros limpos."* | `04-concurrency-and-async-tokio.md`, `05-web-apis-data-and-observability.md`, `03-error-handling-and-resilience.md` |
| **Migração Edition 2024 / Cargo** | *"Migre este workspace para Rust Edition 2024 / 1.100 com resolver v3, `[lints.cargo]` e warnings no CI sem quebrar cache."* | `01-language-core-and-types.md`, `02-api-design-and-cargo.md` |
| **Unsafe / FFI / Miri** | *"Endureça este módulo FFI tirando `Box::leak` + `Box::from_raw`, adicionando contratos `// SAFETY:` e testes no Miri (Tree Borrows)."* | `07-unsafe-ffi-miri-and-os.md` |
| **Aceleração Python (PyO3)** | *"Este loop em Python está lento; crie um batching PyO3 com `Bound`, libere o GIL e distribua com `maturin`."* | `08-python-interop-pyo3.md` |
| **WASM & `#![no_std]`** | *"Configure um crate dual-target `#![no_std]` (`heapless`/`alloc`) + `wasm32` respeitando o linker estrito do Rust 1.96+."* | `11-wasm-and-no-std-embedded.md` |
| **Segurança & Container** | *"Configure Argon2id sem bloquear o Tokio, PASETO v4, `cargo-deny` e Dockerfile `distroless`/`musl`."* | `12-security-supply-chain-and-deploy.md` |

---

## 5. Fluxo Recomendado de Trabalho em Projetos Existentes

1. **Triagem determinística antes de editar:**
   ```powershell
   python ne4x-rust-skills/scripts/rust_triage.py <caminho-do-projeto> --format markdown
   ```
   O comando identifica topologia Cargo, edições, MSRV, stacks, riscos apenas em código de produção (ignorando `#[cfg(test)]`), binários instalados e quais playbooks abrir.
2. **Leitura sob demanda:** O agente carrega apenas os `1` ou `2` playbooks indicados para a tarefa, economizando janela de contexto.
3. **Implementação + Gate de Verificação:**
   ```powershell
   python ne4x-rust-skills/scripts/rust_quality_gate.py <caminho-do-projeto> --lanes fmt,clippy,test,doc
   ```
   Consulte todos os parâmetros em [GUIA-CLI-E-BLUEPRINTS.md](./GUIA-CLI-E-BLUEPRINTS.md).

---

## 6. Executando Validação e Evals

- **Validar estrutura e frontmatter da skill:**
  ```powershell
  python .agents/skills/skill-creator/scripts/quick_validate.py ne4x-rust-skills
  ```
- **Suíte de avaliação funcional:** [ne4x-rust-skills/evals/evals.json](../../ne4x-rust-skills/evals/evals.json) (4 cenários complexos com 28 asserções verificáveis).
- **Suíte de disparo (*trigger*):** [ne4x-rust-skills/evals/trigger-evals.json](../../ne4x-rust-skills/evals/trigger-evals.json) (20 queries bilíngues — 10 positivas e 10 *near-misses* negativos).

---

## 7. Solução de Problemas (FAQ)

| Sintoma / Erro | Causa Provável | Solução |
| --- | --- | --- |
| `rust_quality_gate.py` sai com código **`2`** e `TOOLCHAIN_MISSING` | `rustc` ou `cargo` não estão instalados no `PATH` da máquina atual | Comportamento esperado de honestidade: instale o toolchain via `rustup` no ambiente alvo ou passe `--allow-missing-toolchain` quando quiser apenas o relatório JSON sem falhar o script |
| `cargo test` falha ao linkar crate com `pyo3` (`undefined reference to Py...`) | Feature `extension-module` do `pyo3` ativada incondicionalmente em `[dependencies]` | Mova para feature opcional (`extension-module = ["pyo3/extension-module"]`) ativada apenas pelo `maturin` em `pyproject.toml` |
| `RUSTFLAGS="-Dwarnings"` invalida todo o cache no CI | `RUSTFLAGS` altera o hash de fingerprint de todas as crates compiladas | Remova `-Dwarnings` de `RUSTFLAGS` e use `CARGO_BUILD_WARNINGS=deny` (Rust 1.97+) + `RUSTDOCFLAGS="-D warnings"` no job de docs |
| `wasm-ld: error: undefined symbol` após atualizar para Rust 1.96+ | Targets WebAssembly no Rust 1.96+ removeram `--allow-undefined` implícito | Declare imports de host explicitamente com `#[link(wasm_import_module = "...")]` dentro de `unsafe extern "C"` |
| Erro de `CRLF` ao editar arquivos no Windows | Ferramenta gravou `\r\n` em vez de `\n` (violando `.editorconfig`) | Execute `install_skill.py` (normaliza LF automaticamente na cópia) ou salve em UTF-8 sem BOM com LF (`\n`) |
| `quick_validate.py` rejeita `SKILL.md` por *angle brackets* | Presença de `<` ou `>` dentro do campo `description:` do frontmatter YAML | Nunca use `<T>` ou `->` com `<`/`>` na `description` do YAML; escreva nomes sem colchetes angulares |
