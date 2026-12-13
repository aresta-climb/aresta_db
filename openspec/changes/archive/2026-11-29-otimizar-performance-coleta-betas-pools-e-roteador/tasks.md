# Tasks

## 1. Otimização de CPU do Roteador e Sessões HTTP Keep-Alive com Retry Reativo

- [x] 1.1 Otimizar `tokens_mencionam_via` e `RoteadorMidiasCroqui` (`coleta_de_betas/extratores/blog.py` e `coleta_de_betas/extratores/roteador_croqui.py`) com cache de avaliação por sessão, pré-indexação de tokens geográficos/vias no `__init__`, pré-cálculo de janelas por item, limitantes matemáticos exatos antes de `SequenceMatcher.ratio()` e fila desacoplada de blogs aprovados para embeds, verificando equivalência 100% e orçamento de CPU com `uv run pytest coleta_de_betas/extratores/roteador_croqui_test.py coleta_de_betas/extratores/blog_test.py`
- [x] 1.2 Atualizar `coleta_de_betas/extratores/youtube.py` e `coleta_de_betas/extratores/blog.py` removendo `MAX_REQUISICOES_POR_SESSAO_DDGS`, isolando `primp.Client` `keep-alive` por thread (`threading.local()`) em todos os clientes HTTP (com `DDGS.threads = 1`), implementando retry reativo transparente no mesmo backend para erros HTTP/2 (`ENHANCE_YOUR_CALM`, `unexpected-eof`), pacing fora de `Lock` e `executar_query_bruta`, verificando 100% de cobertura com `uv run pytest coleta_de_betas/extratores/youtube_test.py coleta_de_betas/extratores/blog_test.py`

## 2. Coordenador Multi-Pool por Provedor e Integração GUI / MCP

- [x] 2.1 Criar `coleta_de_betas/extratores/coordenador_coleta.py` e `coleta_de_betas/extratores/coordenador_coleta_test.py` implementando `CoordenadorColetaParalela` com pools independentes por tipo de request (`4` workers YouTube, `4` workers `ddgs`, `2` workers embeds HTML e pool auxiliar para extratores customizados), deduplicação de queries na sessão, progresso exato por escalada, *Fail-Fast* e cancelamento cooperativo imediato, verificando 100% de cobertura com `uv run pytest coleta_de_betas/extratores/coordenador_coleta_test.py`
- [x] 2.2 Integrar `CoordenadorColetaParalela` em `coleta_de_betas/curadoria/dialogo_coletar_betas.py`, `editor/mcp/ferramentas_betas.py` e `.agents/skills/coletar_betas_croqui/SKILL.md`, validando 100% de cobertura comportamental, `ruff` e `mypy --strict` com `uv run pytest coleta_de_betas editor/mcp/ferramentas_betas_test.py`, `uv run ruff check` e `uv run mypy coleta_de_betas editor/mcp/ferramentas_betas.py`

## Workflow follow-up

- Sincronizar as delta specs com `openspec/specs/` e arquivar a mudança com `openspec-archive-change`.
- Realizar commit assinado (DCO) exclusivamente dos arquivos da mudança e enviar push para o repositório remoto.
