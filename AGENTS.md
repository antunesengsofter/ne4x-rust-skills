# AGENTS.md

Diretrizes compartilhadas para agentes de código (**OpenAI Codex** e **Antigravity**) neste repositório.

## Escopo e Fronteiras

- **Ignorar pastas externas:** Nunca ler, listar, alterar ou referenciar `exemplos-codigos/` e `exemplos-skills/`, salvo solicitação explícita do usuário.
- **Segurança:** Nunca commitar `.env`, credenciais, tokens ou segredos.
- **Alterações controladas:** Preferir mudanças mínimas e focadas; pedir confirmação antes de ações destrutivas ou decisões arquiteturais fora da spec.
- **Versionamento:** Não executar `git commit` ou `git push` sem autorização explícita.

## Estrutura do Projeto

- `AGENTS.md`: Regras compartilhadas do projeto (este arquivo).
- `GEMINI.md`: Suplemento específico do Antigravity (sem duplicar regras).
- `.codex/config.toml`: Configuração de projeto do Codex (ativa quando confiável).
- `.agents/skills/`: Agent Skills compartilhadas (`<nome>/SKILL.md`).
- `.agents/rules/`: Regras modulares do Antigravity (`*.md`).
- `docs/specs/`: Especificações técnicas e requisitos.
- `docs/adr/`: Registros de decisões arquiteturais (ADRs).
- `docs/templates/`: Modelos reutilizáveis (ex.: `SKILL.md`).

## Stack e Comandos

> Preencher quando o código principal for inicializado.

- **Setup:** `(a definir)`
- **Build:** `(a definir)`
- **Test:** `(a definir)`
- **Lint / Format:** `(a definir)`

## Convenções

- Manter `AGENTS.md` enxuto (abaixo de 100 linhas). Mover procedimentos recorrentes para `.agents/skills/<nome>/SKILL.md` (*progressive disclosure*).
- Documentar especificações em `docs/specs/` e decisões técnicas em `docs/adr/`.
- Respeitar a formatação definida em `.editorconfig` (UTF-8, LF, indentação por tipo de arquivo).

## Verificação

- Executar os comandos de build, lint e testes aplicáveis após alterações de código.
- Conferir `git status` antes de concluir qualquer tarefa e relatar apenas verificações realmente executadas.

---

<!-- AIOX-MANAGED SECTIONS -->
<!-- These sections are managed by AIOX. Edit content between markers carefully. -->
<!-- Your custom content above will be preserved during updates. -->

<!-- AIOX-MANAGED-START: core -->
## Core Rules

1. Siga a Constitution em `.aiox-core/constitution.md`
2. Priorize `CLI First -> Observability Second -> UI Third`
3. Trabalhe por stories em `docs/stories/`
4. Nao invente requisitos fora dos artefatos existentes
<!-- AIOX-MANAGED-END: core -->

<!-- AIOX-MANAGED-START: quality -->
## Quality Gates

- Rode `npm run lint`
- Rode `npm run typecheck`
- Rode `npm test`
- Atualize checklist e file list da story antes de concluir
<!-- AIOX-MANAGED-END: quality -->

<!-- AIOX-MANAGED-START: codebase -->
## Project Map

- Core framework: `.aiox-core/`
- CLI entrypoints: `bin/`
- Shared packages: `packages/`
- Tests: `tests/`
- Docs: `docs/`
<!-- AIOX-MANAGED-END: codebase -->

<!-- AIOX-MANAGED-START: commands -->
## Common Commands

- `npm run sync:ide`
- `npm run sync:ide:check`
- `npm run sync:skills:codex`
- `npm run sync:skills:codex:global` (opcional; neste repo o padrao e local-first)
- `npm run validate:structure`
- `npm run validate:agents`
<!-- AIOX-MANAGED-END: commands -->

<!-- AIOX-MANAGED-START: shortcuts -->
## Agent Shortcuts

Preferencia de ativacao no Codex CLI:
1. Use `/skills` e selecione `aiox-<agent-id>` vindo de `.codex/skills` (ex.: `aiox-architect`)
2. Se preferir, use os atalhos abaixo (`@architect`, `/architect`, etc.)

Interprete os atalhos abaixo carregando o arquivo correspondente em `.aiox-core/development/agents/` (fallback: `.codex/agents/`), renderize o greeting via `generate-greeting.js` e assuma a persona ate `*exit`:

- `@architect`, `/architect`, `/architect.md` -> `.aiox-core/development/agents/architect.md`
- `@dev`, `/dev`, `/dev.md` -> `.aiox-core/development/agents/dev.md`
- `@qa`, `/qa`, `/qa.md` -> `.aiox-core/development/agents/qa.md`
- `@pm`, `/pm`, `/pm.md` -> `.aiox-core/development/agents/pm.md`
- `@po`, `/po`, `/po.md` -> `.aiox-core/development/agents/po.md`
- `@sm`, `/sm`, `/sm.md` -> `.aiox-core/development/agents/sm.md`
- `@analyst`, `/analyst`, `/analyst.md` -> `.aiox-core/development/agents/analyst.md`
- `@devops`, `/devops`, `/devops.md` -> `.aiox-core/development/agents/devops.md`
- `@data-engineer`, `/data-engineer`, `/data-engineer.md` -> `.aiox-core/development/agents/data-engineer.md`
- `@ux-design-expert`, `/ux-design-expert`, `/ux-design-expert.md` -> `.aiox-core/development/agents/ux-design-expert.md`
- `@squad-creator`, `/squad-creator`, `/squad-creator.md` -> `.aiox-core/development/agents/squad-creator.md`
- `@aiox-master`, `/aiox-master`, `/aiox-master.md` -> `.aiox-core/development/agents/aiox-master.md`
<!-- AIOX-MANAGED-END: shortcuts -->
