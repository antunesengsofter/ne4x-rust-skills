# Documentação e Manual de `ne4x-rust-skills`

Central de documentação técnica e operacional da super-skill **`ne4x-rust-skills`** (Rust Edition 2024 até Rust 1.100+, Web/Async, CLI/TUI, Unsafe/FFI/Miri, PyO3, Macros, Testes/Performance, WASM/`#![no_std]` e Segurança/Deploy).

## Navegação Rápida por Perfil

| Perfil | Comece Aqui | Objetivo |
| --- | --- | --- |
| **Usuário Final** | [MANUAL-DO-USUARIO.md](./MANUAL-DO-USUARIO.md) | Instalar, ativar nos agentes, enviar prompts eficazes e resolver problemas comuns |
| **Engenheiro / Operador CLI** | [GUIA-CLI-E-BLUEPRINTS.md](./GUIA-CLI-E-BLUEPRINTS.md) | Usar `rust_triage.py`, `rust_quality_gate.py`, `install_skill.py` e os 7 templates em `assets/` |
| **Mantenedor / Contribuidor** | [ARQUITETURA-E-REFERENCIA.md](./ARQUITETURA-E-REFERENCIA.md) | Entender a arquitetura em 3 camadas, os 12 playbooks, benchmark TDD e regras de manutenção |
| **Agente de IA** | [ne4x-rust-skills/SKILL.md](../../ne4x-rust-skills/SKILL.md) | Ponto de entrada canônico carregado sob demanda com matrizes e roteamento |

## Índice Completo de Documentos

- **Manual e Guias (`docs/manual/`):**
  - [MANUAL-DO-USUARIO.md](./MANUAL-DO-USUARIO.md) — Instalação, ativação, fluxo diário, prompts práticos, evals e FAQ
  - [ARQUITETURA-E-REFERENCIA.md](./ARQUITETURA-E-REFERENCIA.md) — Progressive disclosure, mapa dos 12 playbooks, resultados do benchmark A/B (`100,0%` vs `75,0%`) e contribuição
  - [GUIA-CLI-E-BLUEPRINTS.md](./GUIA-CLI-E-BLUEPRINTS.md) — Referência das 3 ferramentas Python CLI e dos 7 blueprints de produção
- **Decisões Arquiteturais (`docs/adr/`):**
  - [ADR-0001](../adr/ADR-0001-ne4x-rust-skills-architecture.md) — Arquitetura Unificada (Router + 12 Playbooks + Progressive Disclosure)
  - [ADR-0002](../adr/ADR-0002-cli-first-tooling-and-honest-verification.md) — Tooling CLI-First em Python 3 stdlib e verificação honesta (`TOOLCHAIN_MISSING`)
  - [ADR-0003](../adr/ADR-0003-bilingual-sdo-and-rust-1-100-baseline.md) — Estratégia SDO bilíngue (EN/PT-BR), economia de tokens e baseline Rust 1.85–1.100
- **Especificação, Story e Histórico:**
  - [Especificação Técnica](../specs/2026-12-14-ne4x-rust-skills-spec.md)
  - [Story STORY-001](../stories/STORY-001-ne4x-rust-skills.md)
  - [CHANGELOG.md](../../CHANGELOG.md)
