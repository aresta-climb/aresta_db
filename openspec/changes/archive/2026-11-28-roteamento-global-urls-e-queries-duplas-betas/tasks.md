# Tasks

## 1. Deduplicação Canônica, Queries Duplas e Roteador Multi-Via (`coleta_de_betas/extratores`)

- [x] 1.1 Implementar `chave_identidade_midia` em `coleta_de_betas/extratores/deduplicador.py` unificando `/shorts/<id>`, `/watch?v=<id>`, `/embed/<id>` e `youtu.be/<id>` pelo identificador do vídeo em `obter_urls_conhecidas_escalada` e `deduplicar_midias`, verificando com `uv run pytest coleta_de_betas/extratores/deduplicador_test.py`
- [x] 1.2 Atualizar `coleta_de_betas/extratores/blog.py` e `coleta_de_betas/extratores/youtube.py` com `montar_bases_queries_geograficas` (`<via> <pico>` e `<via> <cidade>`), leitura integral da página do `InnerTube` (`max_resultados=50`), fronteira estrita de tokens e desambiguação de `"setor <nome>"` em `menciona_nome_via`, extração bruta a nível de URL (`coletar_itens_brutos`) e remoção de `[Auto-filtrado: ...]`, verificando com `uv run pytest coleta_de_betas/extratores/blog_test.py coleta_de_betas/extratores/youtube_test.py`
- [x] 1.3 Criar `coleta_de_betas/extratores/roteador_croqui.py` e `coleta_de_betas/extratores/roteador_croqui_test.py` implementando `RoteadorMidiasCroqui` (pool global thread-safe, cruzamento contra todas as escaladas não-placeholder do croqui, *longest-match* entre superstrings de vias, isolamento de snippets por via e extração de embeds HTML 1x por URL de blog aprovado), verificando com `uv run pytest coleta_de_betas/extratores/roteador_croqui_test.py`

## 2. Integração no Controller, Diálogo GUI, Servidor MCP e Skills

- [x] 2.1 Remover `adicionar_betas_rejeitados_lote`, `reavaliar_betas_auto_filtrados` e limpeza de prefixo auto-filtrado em `editor/controllers/croqui_controller.py` e atualizar `editor/controllers/README.md`, verificando com `uv run pytest editor/controllers/croqui_controller_test.py coleta_de_betas/curadoria/painel_curadoria_test.py editor/views/widget_painel_qualidade_test.py`
- [x] 2.2 Integrar `RoteadorMidiasCroqui`, critério `ja_possui_coleta` (re-crawleando vias sem betas aprovados ou candidatos pendentes) e propagação Fail-Fast de erros em `coleta_de_betas/curadoria/dialogo_coletar_betas.py`, verificando com `uv run pytest coleta_de_betas/curadoria/dialogo_coletar_betas_test.py`
- [x] 2.3 Integrar `RoteadorMidiasCroqui`, novo critério de `apenas_sem_coleta` e remoção dos contadores de auto-filtrados em `editor/mcp/ferramentas_betas.py` e `.agents/skills/coletar_betas_croqui/SKILL.md`, verificando com `uv run pytest editor/mcp/ferramentas_betas_test.py`

## 3. Limpeza de Dados Legados e Verificação de Cobertura e Qualidade

- [x] 3.1 Remover todas as entradas `[Query: ... | Auto-filtrado: ...]` residuais dos 4 arquivos `database/*/curadoria_betas.yaml` e validar 100% de cobertura comportamental e linters em todos os módulos tocados com `uv run pytest` (`--cov`) e `uv run ruff check`

## Workflow follow-up

- Sincronizar as delta specs com `openspec/specs/` e arquivar a change com `openspec-archive-change`.
- Realizar commit assinado (DCO) apenas dos arquivos da change e enviar push para o repositório remoto.
