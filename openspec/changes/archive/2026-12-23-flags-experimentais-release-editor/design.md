# Design Técnico: Flags Experimentais de Release, Ícone de IA e Correção do Card de Betas

## Context

Veja `proposal.md` para a motivação de produto e escopo. O Editor Aresta atualmente inicializa e expõe incondicionalmente o subsistema ACP (`GerenciadorAgenteIa`, `PainelAgenteIa`, botões em `TelaDeCarregamento`, `PainelCuradoria` e `PublishDialog`), as abas **Navegação** e **Traduções**, seus respectivos campos na aba **Dados** (`mapa_navegacao`, `idioma_original`), suas tarefas no motor de qualidade (`avaliador_nota_qualidade.py`) e suas ferramentas/campos no servidor MCP. Adicionalmente, uma otimização anterior em `CardBetaCuradoria` fixou `setFixedHeight(112)` e removeu `setWordWrap(True)`, comprimindo e cortando `llm_reasoning` nos cards da seção **"2. Betas Não Revisados - Avaliados pelo LLM"**.

## Goals / Non-Goals

**Goals:**
- Centralizar as flags experimentais em uma biblioteca pura, imutável e testada (`editor/core/flags_experimentais.py`), com todas desligadas por padrão (`False`).
- Propagar `FlagsExperimentais` de forma explícita via injeção de construtor/parâmetro (sem estado global mutável) para `ControladorAplicativo`, `TelaDeCarregamento`, `JanelaPrincipal`, `WidgetPainelQualidade`, `WidgetEditorDados`, `PainelCuradoria`, `PublishController`/`PublishDialog`, `avaliador_nota_qualidade`, `carregador_croqui` e camada MCP (`registro_ferramentas`, `ferramentas_conhecimento`, `ferramentas_visao`, `sessao_headless`).
- Garantir corte limpo do ícone `"ciencia"` → `"ia"` (`mdi6.creation`) em `editor/views/estilo.py`.
- Restaurar legibilidade completa e destaque visual de `justificativa_llm` em `CardBetaCuradoria` mantendo orçamento `< 8 ms` na UI thread.

**Non-Goals:**
- Não alterar schemas `.proto` em `aresta_api/` nem formato de serialização YAML/Markdown em disco.
- Não alterar `scripts/deploy_generated.py` nem `scripts/medir_saude_croquis.py` (que continuam usando avaliação completa de qualidade para o índice de deploy).
- Não remover o código de ACP, Traduções ou Navegação (ele permanece compilável, testado e ativável via CLI).
- Não ocultar `malha_estrada` (*"Gerar Mapa de Pontos"* e tarefa `etapa1_malha_estrada_croqui`).

## Decisions

### 1. Biblioteca `editor/core/flags_experimentais.py` e CLI
- Criar `FlagsExperimentais(acp: bool = False, traducoes: bool = False, navegacao: bool = False)` (`@dataclass(frozen=True)`) e a função pura `interpretar_flags_experimentais_cli(args: Sequence[str]) -> tuple[FlagsExperimentais, list[str]]`.
- Flags suportadas: `--habilitar-acp`, `--habilitar-traducoes`, `--habilitar-navegacao` e `--habilitar-experimentais` (ativa as 3).
- A função remove apenas as flags experimentais conhecidas e devolve os argumentos restantes intactos para o fluxo existente de `editor/main.py` (tanto GUI quanto `--headless`), evitando acoplar-se ou quebrar caminhos posicionais de croqui ou `--smoke-test`.
- *Alternativa considerada:* variáveis de ambiente ou arquivo de preferências persistido. Rejeitada para manter ativação explícita e previsível por linha de comando sem risco de vazar estado experimental em máquinas de usuários finais.

### 2. Propagação Explícita (Sem Estado Global Mutável)
- Cada componente recebe `flags_experimentais: FlagsExperimentais | None = None` (padrão `FlagsExperimentais()`, tudo `False`).
- Isso garante isolamento total entre testes unitários/de integração (testes de ACP/Traduções/Navegação passam `FlagsExperimentais(acp=True)` etc. sem contaminar testes vizinhos) e elimina necessidade de `monkeypatch`.

### 3. Gating do ACP
- `ControladorAplicativo`: só instancia e aquece `GerenciadorAgenteIa` quando `flags.acp` for `True` (ou quando `gerenciador_agente_ia` for explicitamente injetado em testes).
- `TelaDeCarregamento`: recebe `habilitar_acp: bool = False` (ou `flags_experimentais`); quando `False`, oculta `btn_criar_com_ia` e não expande `container_agente_ia`.
- `JanelaPrincipal`: recebe `flags_experimentais`; quando `flags.acp` é `False`, não instancia `GerenciadorAgenteIa` nem `PainelAgenteIa`, e configura `self.acao_agente_ia` com ícone `Icones.obter("ia")`, `setCheckable(False)`, texto `"Conectar Agente de IA (MCP)..."` e sinal `triggered.connect(self._exibir_conexao_mcp)`. Quando `flags.acp` é `True`, mantém o comportamento alternável abrindo o dock `PainelAgenteIa`, também com `Icones.obter("ia")`.
- `PaginaBetas` / `PainelCuradoria`: recebe `habilitar_acp: bool` (ou infere via `exibir_avaliacao_ia=flags.acp`); quando `False`, `btn_avaliar_betas_ia.setVisible(False)`.
- `PublishController` / `PublishDialog`: recebe `habilitar_acp: bool` (derivado da janela pai / flags); quando `False`, `PublishController.criar_fabrica_gerador_ia_pr` retorna `None` e `PublishDialog(..., exibir_gerar_ia=False)` oculta `btn_gerar_ia` e `label_status_ia`.

### 4. Gating de Traduções e Navegação na UI, Qualidade e MCP
- **Abas laterais (`JanelaPrincipal`)**: `acao_nav_navegacao.setVisible(flags.navegacao)` e `acao_nav_traducoes.setVisible(flags.traducoes)`. `_on_foco_requisitado` e `_obter_widget_alvo_mcp` ignoram/retornam `None` para páginas desabilitadas.
- **Formulário da aba Dados (`WidgetEditorDados` / `WidgetFormularioProtobuf`)**: recebe `flags_experimentais`; em `_render_message_fields`, quando `msg.DESCRIPTOR.name == "Croqui"`, ignora `field.name == "idioma_original"` se `not flags.traducoes` e `field.name == "mapa_navegacao"` se `not flags.navegacao`. Os dados no `CroquiModel` continuam sendo carregados e serializados normalmente.
- **Avaliador de Qualidade (`avaliador_nota_qualidade.py`)**:
  - `avaliar_nota_qualidade_croqui(..., incluir_navegacao: bool = True, incluir_traducoes: bool = True)` e `obter_resumo_escala_qualidade(incluir_navegacao: bool = True, incluir_traducoes: bool = True)`.
  - O padrão `True` preserva `scripts/deploy_generated.py` e `scripts/medir_saude_croquis.py` 100% intocados.
  - `carregador_croqui.py`, `WidgetPainelQualidade` e `ferramentas_conhecimento.py` (`aresta_avaliar_qualidade`) passam explicitamente `incluir_navegacao=flags.navegacao, incluir_traducoes=flags.traducoes`.
  - Quando `incluir_navegacao=False`, omite `etapa2_coordenadas_setores` e `etapa2_trilhas_aproximacao` e usa título `"Etapa 2: Qualidade e Segurança"`. Quando `incluir_traducoes=False`, omite `etapa2_traducoes_croqui`.
  - O recálculo de `pontos_obtidos`, `pontos_maximos`, `tarefas_concluidas`, `total_tarefas`, `concluida` da Etapa 2 e `nota_qualidade` / `nota_maxima` acontece automaticamente sobre as tarefas incluídas.
- **MCP (`registro_ferramentas.py`, `ferramentas_conhecimento.py`, `ferramentas_visao.py`, `sessao_headless.py`)**:
  - `registrar_catalogo_ferramentas_croqui(..., flags_experimentais: FlagsExperimentais | None = None)` só chama `registrar_ferramentas_navegacao` se `flags.navegacao` e `registrar_ferramentas_traducao` se `flags.traducoes`.
  - `obter_campos_ocultos_mcp(msg_desc, *, incluir_navegacao=True, incluir_traducoes=True)` e `filtrar_dict_mcp(...)` passam a ocultar `mapa_navegacao` (e tipos exclusivos de navegação em `mensagens_disponiveis` / `enums_disponiveis` e lookup em `aresta_obter_esquema_proto`) quando `incluir_navegacao=False`, e `idioma_original` quando `incluir_traducoes=False`.
  - Em `aresta_obter_esquema_proto` sem filtro (`tipo_mensagem=""`), o `conteudo_proto` continua lendo `croqui.proto` ou lista apenas as mensagens disponíveis; vamos filtrar `mensagens_disponiveis` e `enums_disponiveis` e rejeitar consultas diretas por mensagens de navegação quando `incluir_navegacao=False`.

### 5. Ícone de IA (`mdi6.creation`)
- Em `editor/views/estilo.py`, trocar `"ciencia": "fa5s.flask"` por `"ia": "mdi6.creation"`. Verificado que `EditorAresta.spec` empacota todas as famílias QtAwesome (`materialdesignicons6-webfont.ttf` incluída via `collect_all('qtawesome')`).

### 6. Correção do `CardBetaCuradoria` (Justificativa da LLM)
- Trocar `self.setFixedHeight(112)` por `self.setMinimumHeight(112)` e configurar `QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)`.
- Habilitar `setWordWrap(True)` em `label_via_setor`, `label_titulo`, `label_reasoning` e `label_snippets`.
- Dar destaque claro para `label_reasoning` com prefixo `"💡 Justificativa LLM: "` e caixa visual leve em QSS (`#f8fafc` + borda esquerda azul `#2b579a`, fonte legível `#1e293b`, `padding: 4px 8px`), garantindo contraste claro em relação aos `Trechos:` abaixo.
- Como cada seção já é paginada em no máximo 50 cards e hidratada em fatias de 5 cards por tick, o custo por atualização permanece `< 8 ms` na thread principal.

## Risks / Trade-offs

- **[Testes existentes de ACP, Navegação e Traduções]** → Testes de UI/MCP que exercitam essas funcionalidades (como `area_principal_test.py`, `tela_de_carregamento_test.py`, `painel_curadoria_test.py`, `publish_dialog_test.py`, `ferramentas_navegacao_test.py`, `ferramentas_traducao_test.py`, `widget_editor_dados_test.py`, `widget_painel_qualidade_test.py`) precisam passar explicitamente a respectiva `FlagsExperimentais(...)` quando o objetivo do teste for validar a feature habilitada, além de novos testes validando o comportamento padrão (`False`).
- **[Ordem de inicialização do `carregador_croqui`]** → `TarefaInicializacao` e `TelaDeCarregamento` pré-calculam `resultado_qualidade_inicial` em background; precisamos passar `flags_experimentais` para `carregar_pacote_croqui` / `TarefaInicializacao` / `TarefaCarregamentoCroqui` para que a abertura inicial da aba Painel não exiba brevemente a nota com tarefas ocultas!
- **[`aresta_avaliar_qualidade` e teste de integridade do catálogo]** → O teste de integridade que verifica se todas as ferramentas MCP referenciadas em `CATALOGO_ESPECIFICACOES_TAREFAS` existem no `ServidorMCP` continuará coerente porque o catálogo ativo filtrado e as ferramentas registradas usam exatamente as mesmas `FlagsExperimentais`.
