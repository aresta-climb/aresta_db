# Tasks

## 1. Publicação de Pull Request via MCP Acoplada à GUI e Higiene Fail-Fast

- [x] 1.1 Remover o fallback legado de sessão anônima em `TarefaPublicacao` (`editor/core/worker.py`), exigindo `SessaoUsuario` autenticada válida com JWT (*fail-fast*) e verificando com testes comportamentais em `editor/core/worker_test.py` (100% cobertura nas linhas tocadas).
- [x] 1.2 Adicionar entrada programática não-bloqueante em `PublishController` (`editor/controllers/publish_controller.py`) que valida `ExperimentalWorkspace`, atualização da loja, sessão autenticada, compilação (com escape gate `permitir_com_erros_compilacao`), `dry_run`, sincronização remota de PR aberta (retornando conflito estruturado sem diálogo modal) e inicia `TarefaPublicacao` com `QProgressDialog` visível e `DialogoSucessoPR` não-modal (`show()`), verificando em `editor/controllers/publish_controller_test.py` com Fakes determinísticos.
- [x] 1.3 Parametrizar `timeout_proxy_s` em `ServidorMCP` (`editor/mcp/servidor.py`) e registrar `aresta_criar_pull_request` (`requer_croqui=True`, `executar_na_thread_qt=False`, `timeout_proxy_s=150.0`) em `editor/mcp/ferramentas_ciclo_vida.py`, `editor/mcp/registro_ferramentas.py` e `editor/legacy_views/area_principal.py`, atualizando `docs/mcp.md` e verificando via `editor/mcp/servidor_test.py`, `editor/mcp/ferramentas_ciclo_vida_test.py` e `editor/mcp/registro_ferramentas_test.py`.

## 2. Limiares Canônicos de Betas (`80` / `30`) e Pontuação em Camadas

- [x] 2.1 Definir `LIMIAR_APROVACAO_AUTO_BETA = 80` e `LIMIAR_REJEICAO_AUTO_BETA = 30` em `editor/controllers/croqui_controller.py` e implementar triagem automática atômica em `pontuar_betas_em_lote` (`>= 80` aprova em `Escalada.betas` com deduplicação por URL, `30..79` vai para `betas_nao_revisados`, `< 30` vai para `betas_rejeitados` em um único `CmdMacro` reversível por Undo/Redo), verificando em `editor/controllers/croqui_controller_test.py`.
- [x] 2.2 Atualizar `aresta_pontuar_betas` (`editor/mcp/ferramentas_betas.py`), a skill `.agents/skills/avaliar_betas_croqui/SKILL.md` e `CardBetaCuradoria` (`coleta_de_betas/curadoria/painel_curadoria.py`) para usar as constantes canônicas (`80` / `30`) na descrição MCP, nas instruções de avaliação e nas cores verde/amarelo/vermelho, verificando em `editor/mcp/ferramentas_betas_test.py` e `coleta_de_betas/curadoria/painel_curadoria_test.py`.

## 3. Diagnóstico Rico para Hillclimb, Catálogo Anti-Drift e Roteamento Multi-Janela

- [x] 3.1 Introduzir catálogo declarativo único (`CATALOGO_ESPECIFICACOES_TAREFAS`), `PendenciaQualidade`, `obter_resumo_escala_qualidade()`, pontuação em camadas (`50 + 25 + 25`) em `etapa2_videos_betas`, cálculo de `minimo_para_concluir`/`faltam_para_concluir`/`ganho_por_item_aprox`, `detalhes` por sub-critério e lista integral de `pendencias` por `UID` sem truncamento no motor em `editor/core/avaliador_nota_qualidade.py` (corrigindo a docstring e mantendo o limite visual na View `editor/views/widget_painel_qualidade.py`), verificando em `editor/core/avaliador_nota_qualidade_test.py` e `editor/views/widget_painel_qualidade_test.py`.
- [x] 3.2 Atualizar `aresta_avaliar_qualidade` (`editor/mcp/ferramentas_conhecimento.py`) para `requer_croqui=True`, descrição dinâmica via `obter_resumo_escala_qualidade()`, filtros opcionais (`id_tarefa`, `offset_pendencias`, `limite_pendencias`) e retorno completo para *hillclimb* + handoff humano, atualizando `docs/mcp.md` e verificando em `editor/mcp/ferramentas_conhecimento_test.py` e com testes de invariante cruzada (ferramentas MCP e skills) em `editor/mcp/registro_ferramentas_test.py`.

## 4. Verificação Integrada de Qualidade e Conformidade

- [x] 4.1 Executar `uv run ruff check .`, `uv run ruff format --check .`, cobertura 100% comportamental nos arquivos alterados (`uv run pytest --cov=...`) e suíte completa de testes (`uv run pytest -n 0`), confirmando zero falhas e zero regressões.

## Workflow follow-up

- Sincronizar delta specs e arquivar a mudança OpenSpec (`openspec-archive-change`).
- Realizar commit assinado com DCO (`git commit -s`), push da branch de feature, abertura e merge da Pull Request após validação do CI.
