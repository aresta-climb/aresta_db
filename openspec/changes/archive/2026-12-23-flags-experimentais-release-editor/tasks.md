# Tarefas: Flags Experimentais de Release, Ícone de IA e Correção do Card de Betas

## 1. Biblioteca de Flags Experimentais e CLI

- [x] 1.1 Criar `editor/core/flags_experimentais.py` e `editor/core/flags_experimentais_test.py` (TDD Red-Green-Refactor, 100% de cobertura comportamental) com `FlagsExperimentais(acp=False, traducoes=False, navegacao=False)` e `interpretar_flags_experimentais_cli` suportando `--habilitar-acp`, `--habilitar-traducoes`, `--habilitar-navegacao` e `--habilitar-experimentais`; verificar com `uv run pytest editor/core/flags_experimentais_test.py --cov=editor.core.flags_experimentais --cov-report=term-missing`.
- [x] 1.2 Integrar `interpretar_flags_experimentais_cli` em `editor/main.py` (modos GUI, local e `--headless`), evitando instanciar/aquecer `GerenciadorAgenteIa` quando `acp=False` e propagando `flags_experimentais` para `ControladorAplicativo`, `TarefaInicializacao`, `TelaDeCarregamento`, `JanelaPrincipal` e `abrir_editor_headless`; verificar com `uv run pytest editor/main_test.py`.

## 2. Motor de Qualidade, Carregamento e Camada MCP com Flags

- [x] 2.1 Atualizar `editor/core/avaliador_nota_qualidade.py` (`avaliar_nota_qualidade_croqui` e `obter_resumo_escala_qualidade`) com `incluir_navegacao: bool = True` e `incluir_traducoes: bool = True` (mantendo `scripts/deploy_generated.py` intocado) e propagar `flags_experimentais` em `editor/core/carregador_croqui.py` e `editor/core/worker.py`; verificar com `uv run pytest editor/core/avaliador_nota_qualidade_test.py editor/core/carregador_croqui_test.py editor/core/worker_test.py`.
- [x] 2.2 Atualizar `editor/mcp/registro_ferramentas.py`, `editor/mcp/ferramentas_conhecimento.py`, `editor/mcp/ferramentas_visao.py` e `editor/mcp/sessao_headless.py` para respeitar `FlagsExperimentais` (omitir ferramentas e campos `mapa_navegacao`/`idioma_original` de árvore/esquema e alinhar `aresta_avaliar_qualidade` quando desabilitados); verificar com `uv run pytest editor/mcp/`.

## 3. Ocultação Condicional na Interface Gráfica e Ícone de IA

- [x] 3.1 Substituir `"ciencia": "fa5s.flask"` por `"ia": "mdi6.creation"` em `editor/views/estilo.py` e atualizar `editor/views/estilo_test.py`; verificar com `uv run pytest editor/views/estilo_test.py`.
- [x] 3.2 Propagar `flags_experimentais` para `TelaDeCarregamento`, `JanelaPrincipal`, `WidgetPainelQualidade`, `WidgetEditorDados`, `PublishController`/`PublishDialog` e `PaginaBetas`: com flags `False`, ocultar botões/telas ACP (botão IA da toolbar abre `DialogoConexaoMcp` com ícone `"ia"`), ocultar abas `Navegação` e `Traduções`, ocultar campos `mapa_navegacao` e `idioma_original` na aba Dados preservando dados em disco/RAM e manter `malha_estrada` ativa; verificar com `uv run pytest editor/legacy_views/ editor/views/widget_painel_qualidade_test.py editor/views/widget_editor_dados_test.py editor/views/publish_dialog_test.py editor/controllers/publish_controller_test.py`.

## 4. Correção Visual da Justificativa da LLM no Card de Betas

- [x] 4.1 Corrigir `CardBetaCuradoria` e o gating do botão `✨ Avaliar Betas com IA` em `coleta_de_betas/curadoria/painel_curadoria.py` (substituir `setFixedHeight(112)` por altura dinâmica `setMinimumHeight(112)`, reativar `setWordWrap(True)` e destacar visualmente `justificativa_llm` com rótulo claro preservando paginação de 50 cards e `< 8 ms`) e atualizar `coleta_de_betas/curadoria/painel_curadoria_test.py`; verificar com `uv run pytest coleta_de_betas/curadoria/painel_curadoria_test.py`.

## 5. Validação Integrada, Documentação e Qualidade

- [x] 5.1 Atualizar `editor/README.md` e `editor/views/README.md` documentando as flags experimentais de CLI e o novo ícone `"ia"`, e executar a suíte de testes completa impactada, cobertura, `ruff` e `mypy`; verificar com `uv run pytest`, `uv run ruff check` e `uv run mypy`.

## Workflow follow-up

- Sincronizar delta specs para `openspec/specs/` e arquivar a mudança `flags-experimentais-release-editor` via `/openspec-archive-change`.
- Comitar com DCO (`git commit -s`), fazer push da branch, abrir PR e concluir o merge na `main` após checks.
