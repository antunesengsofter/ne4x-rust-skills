# Guia dos Scripts CLI e Blueprints — `ne4x-rust-skills`

Referência operacional completa das 3 ferramentas Python 3 stdlib em `ne4x-rust-skills/scripts/` e dos 7 templates de produção em `ne4x-rust-skills/assets/`.

---

## 1. `rust_triage.py` — Triagem Estática e Sonda de Toolchain

Inspeciona um projeto ou workspace Cargo em uma única chamada determinística antes de editar arquivos.

### Uso
```powershell
python ne4x-rust-skills/scripts/rust_triage.py <caminho_crate_ou_Cargo.toml> [--format markdown|json] [--max-findings 50]
```

### O que o script inspeciona
1. **Topologia Cargo (`tomllib`):** `workspace`, `workspace-with-root-package`, `single-crate` ou `no-cargo-manifest`; extrai `resolver`, `edition`, `rust-version` (MSRV), presença de `[workspace.lints]` e `[lints.cargo]`.
2. **Stack de Dependências (`detected_stack`):** agrupa automaticamente crates em `async_runtime`, `web_rpc`, `data`, `cli_tui`, `interop`, `testing`, `observability` e `security`.
3. **Scanner de Riscos em Produção (`hazards`):** percorre todos os `.rs` (ignorando `target/`, `.git/`, `node_modules/`) e rastreia profundidade de chaves para **excluir código dentro de `#[cfg(test)]`**, além de diretórios `tests/`, `benches/` e `examples/`:
   - `unsafe_without_safety_comment` (`high`): `unsafe` sem `// SAFETY:` ou `/// # Safety` nas 5 linhas anteriores.
   - `unwrap_expect_in_prod` (`medium`): `.unwrap()` / `.expect(` em código de produção.
   - `async_blocking_hazards` (`critical`): `std::thread::sleep`, `std::sync::Mutex`, `std::fs::` ou `.lock()` sem `tokio::sync` dentro de `async fn`.
   - `edition_2024_static_mut` (`critical`): declarações `static mut`.
   - `edition_2024_bare_extern` (`high`): blocos `extern "C" {` sem `unsafe`.
   - `edition_2024_unsafe_attr` (`high`): `#[no_mangle]`, `#[export_name = ...]` ou `#[link_section = ...]` sem `#[unsafe(...)]`.
   - `edition_2024_env_mutation` (`critical`): `std::env::set_var` / `remove_var`.
   - `box_leak_roundtrip` (`high`): uso de `Box::leak` (alerta contra padrão de un-leak antes do Rust 1.99+).
4. **Sonda de Toolchain (`toolchain`):** verifica `rustc`, `cargo`, `rustfmt`, `cargo-nextest`, `cargo-audit`, `cargo-deny`, `cargo-llvm-cov`, `cargo-clippy` e `cargo-miri` (reporta versão exata ou `"TOOLCHAIN_MISSING"`).
5. **Playbooks Recomendados (`recommended_playbooks`):** sugere automaticamente os arquivos de `references/01..12-*.md` alinhados aos pacotes e riscos detectados.

### Códigos de Saída
- `0`: Triagem concluída com sucesso.
- `1`: Caminho alvo inexistente.

---

## 2. `rust_quality_gate.py` — Orquestrador de Verificação Honesta

Executa os gates de qualidade Cargo registrando comando, status, código de saída, duração em `ms` e cauda de `stdout`/`stderr`, **impedindo falsos positivos quando não há compilador Rust na máquina**.

### Uso
```powershell
python ne4x-rust-skills/scripts/rust_quality_gate.py <caminho> [--format markdown|json] [--lanes fmt,clippy,test,doc] [--miri] [--audit] [--deny] [--coverage] [--allow-missing-toolchain]
```

### Lanes Suportadas
| Lane | Comando Executado |
| --- | --- |
| `fmt` | `cargo fmt --all --check` |
| `clippy` | `cargo clippy --workspace --all-targets --all-features` |
| `test` | `cargo test --workspace --all-features` |
| `nextest` | `cargo nextest run --workspace --all-features` |
| `doc` | `cargo doc --workspace --no-deps --all-features` |
| `miri` (`--miri`) | `cargo +nightly miri test` |
| `audit` (`--audit`) | `cargo audit` |
| `deny` (`--deny`) | `cargo deny check` |
| `coverage` (`--coverage`) | `cargo llvm-cov --workspace --all-features --summary-only` |

**Variáveis padrão injetadas:** `CARGO_BUILD_WARNINGS=deny` (preserva o cache Cargo no Rust 1.97+) e `RUSTDOCFLAGS=-D warnings`.

### Códigos de Saída
- `0`: Todas as lanes executadas passaram (`status: "PASS"`), ou `--allow-missing-toolchain` ativo com toolchain ausente.
- `1`: Caminho inválido ou pelo menos uma lane falhou (`status: "FAIL"`).
- `2`: `cargo` ou `rustc` ausentes no `PATH` (`status: "TOOLCHAIN_MISSING"`). Inclui `honesty_notice` explícito proibindo o agente de declarar compilação ou testes aprovados.

---

## 3. `install_skill.py` — Instalador / Sincronizador Multi-Agente

Mantém `ne4x-rust-skills/` como fonte canônica e copia os artefatos normalizando fins de linha para LF (`\n`).

### Uso
```powershell
python ne4x-rust-skills/scripts/install_skill.py --target <alvo> [--dest <caminho>] [--repo-root <raiz>] [--dry-run] [--verify]
```

| `--target` | Destino Resolvido |
| --- | --- |
| `agents-local` *(padrão)* | `<repo-root>/.agents/skills/ne4x-rust-skills` |
| `agents-global` | `~/.agents/skills/ne4x-rust-skills` |
| `antigravity` | `~/.gemini/antigravity/skills/ne4x-rust-skills` |
| `codex` | `<repo-root>/.codex/skills/ne4x-rust-skills` |
| `claude` | `<repo-root>/.claude/skills/ne4x-rust-skills` |
| `custom` | Caminho obrigatório via `--dest <caminho>` |

Com `--verify`, valida presença de `SKILL.md`, teto `< 20.000 bytes`, integridade de todos os links relativos para `references/`, `scripts/`, `assets/` e `evals/`, tanto na origem quanto no destino após a cópia.

---

## 4. Catálogo dos 7 Blueprints (`ne4x-rust-skills/assets/`)

| Arquivo | Uso Recomendado | Como Adaptar ao Projeto |
| --- | --- | --- |
| [Cargo.workspace.toml](../../ne4x-rust-skills/assets/Cargo.workspace.toml) | Raiz de workspace Edition 2024 (`resolver = "3"`, `[workspace.lints]`, `[workspace.lints.cargo]`, perfis `release` e `size`) | Ajustar `members`, `rust-version`, `repository` e adicionar `[lints] workspace = true` em cada membro |
| [clippy.toml](../../ne4x-rust-skills/assets/clippy.toml) | Alinhamento de MSRV (`incompatible_msrv`) e bloqueio de `env::set_var`, `env::remove_var` e `Box::leak` | Ajustar `msrv` para o `rust-version` do workspace |
| [rustfmt.toml](../../ne4x-rust-skills/assets/rustfmt.toml) | Formatação padronizada (`style_edition = "2024"`, `max_width = 100`, `Unix`) | Copiar diretamente para a raiz do projeto |
| [deny.toml](../../ne4x-rust-skills/assets/deny.toml) | Política `cargo-deny` v2 (advisories, `yanked = "deny"`, licenças, bans e bloqueio de registries/git desconhecidos) | Revisar lista `allow` de licenças conforme compliance do projeto |
| [Dockerfile.distroless](../../ne4x-rust-skills/assets/Dockerfile.distroless) | Build multi-stage com `cargo-chef` para `gcr.io/distroless/cc-debian12:nonroot` (~20–35 MB) | Trocar `--bin app` e `/usr/local/bin/app` pelo nome real do binário |
| [Dockerfile.musl](../../ne4x-rust-skills/assets/Dockerfile.musl) | Build estático Alpine `musl` para `FROM scratch` não-root (`65532:65532`) | Trocar `--bin app` e confirmar `rustls` (sem OpenSSL dinâmico) |
| [ci-github-actions.yml](../../ne4x-rust-skills/assets/ci-github-actions.yml) | Workflow GitHub Actions com `CARGO_BUILD_WARNINGS=deny`, `nextest`, `rustdoc`, `cargo-deny` e Miri (`-Zmiri-tree-borrows`) | Salvar em `.github/workflows/rust-ci.yml` e ajustar `toolchain` para a MSRV/versão alvo |
