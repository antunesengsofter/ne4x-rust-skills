# GEMINI.md

Suplemento de configuração específico para o **Antigravity**. As diretrizes gerais e compartilhadas do repositório estão em [AGENTS.md](./AGENTS.md) — não duplique regras aqui.

## Customizações do Antigravity

- **Regras modulares:** Adicione arquivos em `.agents/rules/*.md` para restrições por domínio ou escopo. Mantenha cada arquivo dentro do limite de `24 KB` e dentro do orçamento agregado de regras.
- **Skills compartilhadas:** Crie habilidades em `.agents/skills/<nome>/SKILL.md` usando *progressive disclosure*: mantenha o `SKILL.md` conciso, mova documentação extensa para `references/` e automações para `scripts/`.
- **Hooks de ciclo de vida:** Quando necessário, configure `.agents/hooks.json` para validações automáticas (`PreToolUse`, `PostToolUse`, `SessionStart`, etc.).

## Boas Práticas de Contexto

- Carregue apenas os arquivos e seções de `docs/specs/` relevantes para a tarefa atual.
- Mantenha arquivos de overrides locais fora do Git usando `.agents/local/` ou `GEMINI.local.md`.
