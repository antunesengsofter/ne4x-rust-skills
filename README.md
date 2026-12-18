# rust-skills

Estrutura base configurada para desenvolvimento assistido por **Antigravity** e **OpenAI Codex**, seguindo boas práticas de *Context Engineering* e o padrão aberto de **Agent Skills**.

## Estrutura do Repositório

```text
.
├── AGENTS.md                 # Fonte única de diretrizes compartilhadas (Codex + Antigravity)
├── GEMINI.md                 # Suplemento específico do Antigravity (sem duplicar AGENTS.md)
├── README.md                 # Documentação do projeto para humanos
├── .gitignore                # Regras de exclusão (inclui pastas ignoradas e overrides locais)
├── .editorconfig             # Padrões de encoding, fim de linha e indentação
├── .codex/
│   └── config.toml           # Configuração de projeto para OpenAI Codex
├── .agents/
│   ├── rules/                # Regras modulares (*.md) para o Antigravity
│   └── skills/               # Agent Skills compartilhadas (<nome>/SKILL.md)
├── docs/
│   ├── adr/                  # Architecture Decision Records (ADRs)
│   ├── manual/               # Manual do Usuário, Arquitetura e Guia CLI/Blueprints
│   ├── specs/                # Especificações técnicas e requisitos
│   ├── stories/              # Stories AIOX rastreáveis
│   └── templates/
│       └── SKILL.md          # Template para criação de novas skills
├── ne4x-rust-skills/         # Super-skill Rust canônica (SKILL.md, 12 playbooks, 3 CLIs, 7 assets, evals)
└── CHANGELOG.md              # Histórico de versões (Keep a Changelog / SemVer)
```

## Super-Skill `ne4x-rust-skills` (`v1.0.0`)

A skill principal do repositório fica em [`ne4x-rust-skills/`](./ne4x-rust-skills/SKILL.md), cobrindo **Rust Edition 2024 até Rust 1.100+**, Web/Async, CLI/TUI, Unsafe/FFI/Miri/`windows-rs`, Python/PyO3, Macros, Testes/Performance/REA, WebAssembly/`#![no_std]` e Segurança/Deploy.

- **Manual do Usuário:** [`docs/manual/MANUAL-DO-USUARIO.md`](./docs/manual/MANUAL-DO-USUARIO.md)
- **Central de Documentação:** [`docs/manual/README.md`](./docs/manual/README.md)
- **Arquitetura & Benchmark TDD (`100,0%` vs `75,0%`):** [`docs/manual/ARQUITETURA-E-REFERENCIA.md`](./docs/manual/ARQUITETURA-E-REFERENCIA.md)
- **Guia dos Scripts CLI & Blueprints:** [`docs/manual/GUIA-CLI-E-BLUEPRINTS.md`](./docs/manual/GUIA-CLI-E-BLUEPRINTS.md)
- **ADRs, Spec & Story:** [`ADR-0001`](./docs/adr/ADR-0001-ne4x-rust-skills-architecture.md), [`ADR-0002`](./docs/adr/ADR-0002-cli-first-tooling-and-honest-verification.md), [`ADR-0003`](./docs/adr/ADR-0003-bilingual-sdo-and-rust-1-100-baseline.md), [`Spec`](./docs/specs/2026-12-14-ne4x-rust-skills-spec.md), [`STORY-001`](./docs/stories/STORY-001-ne4x-rust-skills.md)
- **Histórico de Versões:** [`CHANGELOG.md`](./CHANGELOG.md)

### Ativação Rápida Local
```powershell
python ne4x-rust-skills/scripts/install_skill.py --target agents-local --verify
```

## Papel de Cada Camada

- **`AGENTS.md`**: Instruções duráveis e enxutas (< 100 linhas) lidas por Codex e Antigravity (stack, comandos, fronteiras e verificação).
- **`GEMINI.md`**: Aponta extensões exclusivas do Antigravity (`.agents/rules/`, hooks e *progressive disclosure*).
- **`.codex/config.toml`**: Define política de aprovação (`on-request`), sandbox (`workspace-write`) e fallback para `GEMINI.md` no Codex.
  > **Importante:** O OpenAI Codex só carrega `.codex/config.toml` depois que este repositório for marcado como confiável (**trusted**) no Codex.
- **`.agents/skills/`**: Diretório compartilhado de habilidades descoberto automaticamente por ambos os agentes.
- **`docs/`**: Armazena especificações (`specs/`), decisões arquiteturais (`adr/`) e modelos (`templates/`).

## Como Criar uma Nova Skill

1. Copie [`docs/templates/SKILL.md`](./docs/templates/SKILL.md) para `.agents/skills/<nome-da-skill>/SKILL.md`.
2. Defina `name` (minúsculas com hífens) e `description` clara no frontmatter YAML.
3. Mantenha o `SKILL.md` conciso; coloque referências longas em `references/` e automações em `scripts/` dentro da pasta da própria skill.

## Plugins e Integrações Recomendadas

As integrações abaixo são instaladas globalmente pelos próprios instaladores oficiais para uso tanto no **Antigravity** quanto no **OpenAI Codex** (evitando duplicação em `.agents/skills/`):

- **Superpowers** (`https://github.com/obra/superpowers`):
  - **Antigravity:** `agy plugin install https://github.com/obra/superpowers`
  - **OpenAI Codex CLI:** `codex plugin add superpowers@openai-curated-remote` (ou via `/plugins` no Codex CLI / aba **Plugins** no Codex App)
- **REA — Reverse Engineer Anything** (`https://rea.tools/` | `https://github.com/morluto/rea`):
  - **Antigravity + Codex:** `npx rea-agents@latest setup --client antigravity --client codex` (configura o servidor MCP e sincroniza a skill `reverse-engineer-anything` para ambos os agentes)
- **AIOX-Core** (`https://github.com/SynkraAI/aiox-core`, instalado neste projeto em `.aiox-core/`):
  - **Codex + Antigravity:** `npx aiox-core install --merge --ide codex` e `npx aiox-core install --merge --ide antigravity` (gera skills em `.codex/skills/`, workflows em `.agent/workflows/`, regras em `.antigravity/` e mescla seções gerenciadas em `AGENTS.md`)

> Após instalar ou atualizar um plugin ou integração MCP, inicie uma nova sessão no Antigravity ou no Codex para garantir que a versão mais recente seja carregada.

## Pastas Ignoradas

As pastas `exemplos-codigos/` e `exemplos-skills/` estão listadas no `.gitignore` e são ignoradas intencionalmente pelos agentes e pelo controle de versão.

## O que é versionado

O repositório publica apenas o produto e sua documentação: `ne4x-rust-skills/`, `docs/`, `.agents/`, `.codex/config.toml`, `AGENTS.md`, `GEMINI.md`, `CHANGELOG.md`, `skills-lock.json`, `.editorconfig`, `.env.example` e `.gitignore`.

O scaffolding AIOX (`.aiox-core/`) e os diretórios de sincronização por IDE (`.claude/`, `.cursor/`, `.gemini/`, `.kimi/`, `.antigravity/`, `.agent/`, `.github/agents/`, `.codex/skills/`, `.codex/agents/`) são gerados localmente (`npm run sync:ide`) e ficam fora do Git. O `.env` real nunca é versionado.
