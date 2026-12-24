# Proposta: Flags Experimentais de Release, Ícone de IA e Correção do Card de Betas

## Why

O Editor Aresta acumulou diversas melhorias importantes prontas para lançamento, mas três funcionalidades recentes ainda não atingiram maturidade suficiente para o release oficial: a integração embutida de agentes via ACP, a aba de Traduções e a aba de Navegação. Para liberar um release estável agora sem descartar esse código nem corromper dados já existentes, precisamos ocultar essas três frentes atrás de flags de linha de comando desativadas por padrão (tanto na interface gráfica quanto no servidor MCP), substituir o ícone de ciência (`fa5s.flask`) pelo ícone clássico de IA (`mdi6.creation`) e corrigir a regressão visual que corta e esconde a justificativa da LLM nos cards da seção **"2. Betas Não Revisados - Avaliados pelo LLM"**.

> **Dispensa técnica de PEA (Via Rápida — `AGENTS.md` Princípio XI):** Esta mudança não cria nova funcionalidade de produto nem altera contratos de `aresta_api`; trata exclusivamente de *feature flags* de estabilização para release, ajuste visual de ícone e correção de regressão de layout na curadoria de betas.

## What Changes

- Introduzir o módulo `editor/core/flags_experimentais.py` com a configuração imutável `FlagsExperimentais(acp=False, traducoes=False, navegacao=False)` e parser CLI em `editor/main.py` (GUI e `--headless`) suportando `--habilitar-acp`, `--habilitar-traducoes`, `--habilitar-navegacao` e o atalho `--habilitar-experimentais`.
- **ACP (`--habilitar-acp`, padrão `False`)**:
  - Não instanciar nem aquecer `GerenciadorAgenteIa` em `ControladorAplicativo` e `JanelaPrincipal`.
  - Ocultar o botão **"✨ Criar croqui com IA / a partir de PDF"** e o container de chat ACP na `TelaDeCarregamento` (mantendo **"Conectar Agente de IA (MCP)..."**).
  - Na `JanelaPrincipal`, não criar o dock `PainelAgenteIa`; o botão de IA na barra superior volta a ser uma ação simples (não alternável) que abre diretamente o `DialogoConexaoMcp`.
  - Ocultar o botão **"✨ Avaliar Betas com IA"** no banner da seção `1. Betas Não Scorados` da aba Betas.
  - Ocultar o botão **"✨ Gerar com IA"** no `PublishDialog` e não instanciar fábrica ACP em `PublishController`.
- **Traduções (`--habilitar-traducoes`, padrão `False`)**:
  - Ocultar a aba lateral **Traduções** (`acao_nav_traducoes`) e ignorar redirecionamento de foco `page:traducoes`.
  - Ocultar o campo **`idioma_original`** (*"Idioma Original"*) no formulário da aba Dados, preservando os valores e sidecars existentes ao carregar e salvar.
  - Omitir a tarefa `etapa2_traducoes_croqui` no Painel de Qualidade do Editor e em `aresta_avaliar_qualidade` no MCP.
  - Não registrar `ferramentas_traducao` no `ServidorMCP`, omitir `idioma_original` de `aresta_obter_arvore` e `aresta_obter_esquema_proto`, e retornar viewport indisponível para `alvo="traducoes"` em `aresta_capturar_canvas`.
- **Navegação (`--habilitar-navegacao`, padrão `False`)**:
  - Ocultar a aba lateral **Navegação** (`acao_nav_navegacao`) e ignorar redirecionamento de foco `page:navegacao`.
  - Ocultar o campo **`mapa_navegacao`** (*"Mapa de Navegação"*) no formulário da aba Dados, preservando `mapa_navegacao.yaml` e `base_navegacao.yaml` intactos ao carregar e salvar.
  - Omitir `etapa2_coordenadas_setores` e `etapa2_trilhas_aproximacao` no Painel de Qualidade do Editor e em `aresta_avaliar_qualidade`, ajustando o título da Etapa 2 para **"Etapa 2: Qualidade e Segurança"** quando `navegacao=False`.
  - Não registrar `ferramentas_navegacao` no `ServidorMCP`, omitir `mapa_navegacao` e mensagens de navegação em `aresta_obter_arvore` e `aresta_obter_esquema_proto`, e retornar viewport indisponível para `alvo="navegacao"` em `aresta_capturar_canvas`.
  - Manter **`malha_estrada`** (*"Gerar Mapa de Pontos"* na coordenada do croqui e tarefa `etapa1_malha_estrada_croqui`) e **`scripts/deploy_generated.py`** integralmente intocados.
- **Ícone de IA**:
  - **BREAKING (chave interna de ícone)**: substituir `"ciencia": "fa5s.flask"` por `"ia": "mdi6.creation"` em `editor/views/estilo.py` (corte limpo, sem fallback legado) e usar `Icones.obter("ia")` na `JanelaPrincipal`.
- **Justificativa da LLM no card de Betas**:
  - Corrigir `CardBetaCuradoria` em `coleta_de_betas/curadoria/painel_curadoria.py` removendo o travamento vertical `setFixedHeight(112)` em favor de altura mínima (`setMinimumHeight(112)`), reativando `setWordWrap(True)` nos rótulos de texto e destacando claramente a justificativa da LLM (`💡 Justificativa LLM: ...`) nos cards da seção **"2. Betas Não Revisados - Avaliados pelo LLM"**, preservando a paginação de 50 itens e a hidratação em fatias abaixo de `8 ms`.

## Capabilities

### New Capabilities
- `editor-flags-experimentais`: Definição centralizada, parsing via CLI (`--habilitar-acp`, `--habilitar-traducoes`, `--habilitar-navegacao`, `--habilitar-experimentais`) e propagação das flags experimentais (padrão `False`) para interface gráfica, Painel de Qualidade e servidor MCP do Editor Aresta.

### Modified Capabilities
- `editor-area-principal`: Gating de ACP (botão IA abrindo `DialogoConexaoMcp` quando `acp=False` ou dock `PainelAgenteIa` quando `acp=True`), ocultação condicional das abas Navegação e Traduções e adoção do ícone `"ia"` (`mdi6.creation`).
- `editor-controle-mcp`: Registro condicional das ferramentas de navegação e tradução, omissão dos campos `mapa_navegacao` e `idioma_original` em árvore/esquema MCP e alinhamento de `aresta_avaliar_qualidade` e `--headless` às flags experimentais.
- `painel-nota-qualidade-croqui`: Filtragem condicional de tarefas de navegação e traduções na avaliação exibida no Painel do Editor e no MCP (mantendo `scripts/deploy_generated.py` intocado).
- `curation-panel`: Altura dinâmica com quebra de linha e destaque visual para `justificativa_llm` nos cards da seção `2. Betas Não Revisados - Avaliados pelo LLM`, além de ocultação do botão `✨ Avaliar Betas com IA` quando `acp=False`.
- `editor-submissao-sugestoes`: Ocultação do botão `✨ Gerar com IA` no `PublishDialog` quando `acp=False`.

## Impact

- **Módulos novos**: `editor/core/flags_experimentais.py` (+ `editor/core/flags_experimentais_test.py`).
- **Editor UI**: `editor/main.py`, `editor/legacy_views/tela_de_carregamento.py`, `editor/legacy_views/area_principal.py`, `editor/views/estilo.py`, `editor/views/widget_editor_dados.py`, `editor/views/widget_painel_qualidade.py`, `editor/views/publish_dialog.py`, `editor/controllers/publish_controller.py`.
- **Qualidade e Carregamento**: `editor/core/avaliador_nota_qualidade.py`, `editor/core/carregador_croqui.py`.
- **MCP e Headless**: `editor/mcp/registro_ferramentas.py`, `editor/mcp/ferramentas_conhecimento.py`, `editor/mcp/ferramentas_visao.py`, `editor/mcp/sessao_headless.py`.
- **Curadoria de Betas**: `coleta_de_betas/curadoria/painel_curadoria.py`.
- **Sem impacto**: `scripts/deploy_generated.py`, `scripts/medir_saude_croquis.py`, `aresta_api/`, `database/` e formato de serialização em disco.
