# Views

As Views aqui contidas devem ser "Burras".
Isso significa que elas NÃO contêm lógica de negócio e NÃO manipulam os dados diretamente.

**Regras:**
1. **Puxar (Pull):** A View lê do Model (`get_nome()`) para renderizar seu estado inicial.
2. **Ouvir (Push):** A View assina os Sinais emitidos pelo Model para se atualizar automaticamente quando os dados mudam em background (Undo/Redo).
3. **Sem Mutação:** Views NUNCA chamam os métodos `_set_*` ou `definir_imagem_memoria` do Model diretamente.
4. **Despachar Ações:** Quando o usuário clica ou digita algo, a View apenas despacha a sua intenção ao Controller (`controller.alterar_campo_imagem(...)`, `controller.substituir_imagem_mapa(...)`), sem saber ou se importar de como os dados serão armazenados.

## Fluxo Unificado de Entrada e Substituição de Imagens

Todos os pontos de entrada e substituição de imagens do editor utilizam os diálogos com a experiência unificada de duas abas (`"Importar Nova Imagem"` com Drag & Drop, pré-visualização, recorte interativo *rubber-band* e metadados de resolução/tamanho WebP; e `"Imagens do Croqui"` com galeria pesquisável em disco e RAM):

- **`dialogos/dialogo_adicionar_mapa.py` (`DialogoAdicionarMapa`)**: Wizard unificado utilizado para:
  - Adicionar novos mapas ou substituir a imagem de um mapa existente (`modo_substituicao_mapa=True`) no `WidgetEditorDados` (`WidgetCardMapa` e visão de nó `MAPA`) e no `WidgetEditorMapas`, oferecendo a opção de reajustar proporcionalmente as coordenadas dos POIs quando a resolução muda.
  - Selecionar ou trocar imagens de campos Protobuf no `WidgetCampoImagem` (com suporte a destino fixo como `thumbnail.webp` e orçamento de área customizado).
  - Substituir imagens selecionadas no `WidgetEditorImagens` em modo de destino fixo.
- **`dialogos/dialogo_inserir_imagem_markdown.py` (`DialogoInserirImagemMarkdown`)**: Diálogo de inserção de imagens em campos Markdown (`![alt](imagens/...)`), compartilhando os mesmos recursos de Drag & Drop, recorte interativo e seleção da galeria `"Imagens do Croqui"`.

## Painel de Qualidade e Prontidão do Croqui (`widget_painel_qualidade.py`)

- **`WidgetPainelQualidade` (`PaginaPainel`)**: Primeira aba (`page:painel`, índice `0`) exibida ao abrir um croqui no editor. Consome `avaliar_nota_qualidade_croqui` (`editor/core/avaliador_nota_qualidade.py`) de forma reativa aos sinais do `CroquiModel` para exibir a `nota_qualidade` total em escala aberta aditiva, o status de publicação (`Rascunho` / `Publicado`), as 3 etapas colapsáveis em cascata automática (`1000` / `100` / `10` pontos por tarefa) com botões de ação rápida (`ContextoUIPath`) e o controle de `publicar_croqui` via histórico de Undo/Redo no `CroquiController`.

## Coordenadas Geográficas, Malha Rodoviária e Tarefas em Background (`widget_mensagem_coordenada.py` e `gerenciador_tarefas_background.py`)

- **`GerenciadorTarefasBackground` e `FaixaVinculoCroqui` (`gerenciador_tarefas_background.py`)**: Coordenam janelas top-level independentes não-modais (`Qt.WindowType.Window`, `parent=None`) escopadas 1:1 por `JanelaPrincipal`, exibindo no canto direito da `toolbar_superior` pílulas clicáveis em tempo real (`selecao` / `rodando` / `concluido` / `erro`) que permanecem visíveis até o fechamento da janela secundária, aplicando o ícone nativo da plataforma (`aplicar_icone_janela_nativa`), retendo mutações com segurança caso `Ctrl+S` (`_salvando`) esteja em andamento e encerrando cooperativamente todas as janelas/threads ao recarregar ou fechar o croqui.
- **`WidgetMensagemCoordenada`**: Renderiza campos `Coordenada` em E7 com conversão bidirecional para graus decimais, abertura externa no Google Maps e, exclusivamente para `pico.localizacao`, o botão `"Gerar Mapa de Pontos"` com resumo de nós e validação de versão (`VERSAO_ATUAL_MALHA_ESTRADA`) da malha rodoviária OSM (`pico.malha_estrada.conteudo`).
- **`DialogoProgressoMalhaEstrada` e `WorkerGeracaoMalhaEstrada`**: Executam a consulta Overpass API e simplificação do grafo rodoviário em uma janela independente não-modal desacoplada do ciclo de vida do formulário (permitindo navegar livremente na árvore), gravando imediatamente `pico.malha_estrada` com `NotificacaoToast` e botão `"Fechar"`, ou abortando com aviso explícito caso o `Pico` seja removido ou tenha sua coordenada alterada durante o processamento.

## Editor Geográfico de Navegação do Pico (`widget_editor_navegacao.py`)

- **`motor_spline_interativa.py` e `secao_expansivel_painel.py` (`componentes/`)**: Componentes gráficos reutilizáveis compartilhados entre `WidgetEditorMapas` e `CanvasGeograficoNavegacao`: renderização e hit-testing estrito de Splines Centripetal Catmull-Rom ($\alpha = 0.5$), halo de seleção, rascunho elástico ao vivo (`RascunhoSplineAoVivo`), supressão determinística de sobreposição de rótulos em espaço de tela (`resolver_visibilidade_rotulos_sem_colisao`) e seções laterais colapsáveis em sanfona (`SecaoExpansivelPainel`).
- **`CanvasGeograficoNavegacao` (`canvas_geografico_navegacao.py`)**: Motor gráfico unificado (`QGraphicsView` em projeção métrica centrada no Pico) reutilizado tanto na aba `Navegação` quanto no Wizard de pré-integração de `.gpx`. Renderiza camada `Satélite Online` multi-provedor (`Bing Aerial` padrão e `Esri World Imagery`) com orçamento de até `256` tiles no *viewport* em *supersampling*, projeção contínua `float64` com sobreposição sub-pixel sem costuras brancas, cache LRU de `QPixmap` decodificado, reúso de filhos em *unzoom* curto, poda e *overzoom* suave em *Quadtree* até `z = 23` (`60fps`, sem reconstruir curvas/vetores) e rodapé de atribuição, além de trilhas em Spline Catmull-Rom ocultando alças intermediárias em repouso, deformação ao vivo durante o arraste, menus de contexto ricos (`QMenu`) e supressão automática de colisão de rótulos.
- **`DialogoConfigurarFonteSatelite` (`dialogos/dialogo_fonte_satelite.py`)**: Diálogo discreto (`⚙`) com seletor explícito de provedor (`Bing Aerial (Padrão)`, `Esri World Imagery` e `URL Customizada (HTTP/HTTPS)` com `{q}`, `{z}/{x}/{y}` ou `{tms_y}`), persistindo a escolha nas preferências locais (`QSettings`) ou restaurando o padrão `Bing Aerial` em 1 clique.
- **`DialogoProgressoBaseNavegacao` (`dialogos/dialogo_progresso_base_navegacao.py`)**: Diálogo modal de progresso detalhado (seguindo o padrão de `DialogoProgressoMalhaEstrada`) para download assíncrono das feições OpenStreetMap e elevação `AWS Terrarium z=14` com log cronometrado em tempo real e cancelamento cooperativo.
- **`DialogoWizardIntegracaoGpx` (`dialogos/dialogo_wizard_integracao_gpx.py`)**: Ambiente isolado (*staging*) para inspecionar e limpar lotes de arquivos `.gpx` deduplicados sobre o grafo existente antes de integrar em um único comando reversível na `QUndoStack`.
- **`WidgetEditorNavegacao` (`PaginaNavegacao`)**: Aba principal (`page:navegacao`) em layout de duas colunas (mapa amplo à esquerda e painel lateral direito único em 3 sanfonas `SecaoExpansivelPainel`: `Conflitos de Waypoint`, `Inspetor da Seleção` multi-tipo e `Setores e Grupos do Pico` que ficam fechadas quando zeradas/concluídas e abrem automaticamente sob pendência ou seleção).

## Editor de Traduções Offline-First (`widget_editor_traducoes.py` e `componentes/botao_traducoes_inline.py`)

- **`WidgetEditorTraducoes` (`PaginaTraducoes`)**: Aba dedicada (`page:traducoes`, índice `7` com instanciação *lazy*, habilitada por padrão) para revisar e traduzir os campos da matriz canônica (10 entidades) nos 8 idiomas-alvo do croqui. Opera exclusivamente sobre o buffer transacional em memória do `CroquiModel` (zero I/O de disco na UI thread) com avaliação incremental por idioma, seletor `SIGLA · Autônimo` com progresso em tempo real sem bandeiras, busca textual em tempo real, atalho `"Próximo pendente"` (`Alt+Down`/`F3`), filtros (`Todos`, `Faltando`, `Desatualizada`, `Traduzido por IA`, `Revisado por humano`), editor lado a lado com direção RTL automática em `ar` (incluindo preview HTML `dir="rtl"`), consolidação automática com debounce de 250ms integrada ao `GerenciadorHistorico` (`ComandoSalvarTraducao`, Undo/Redo e `Ctrl+S`), botão `"Aprovar revisão humana"` para promover traduções de IA, validação fail-fast de links/imagens Markdown (com confirmação explícita ao abandonar rascunho inválido), histórico de tradução anterior (`origem` e texto) em campos desatualizados, suporte a foco exato de 4 segmentos (`page:traducoes/<idioma>/<uid>/<campo>`) e banner contextual assistido por IA (`✨ Traduzir pendentes com IA` cobrindo todos os idiomas pendentes com `--habilitar-acp`, `🔌 Conectar Agente (MCP)...` no modo padrão e `📋 Copiar Prompt MCP` sempre disponível, vinculado à skill empacotada `traduzir_croqui`).
- **`BotaoTraducoesInline` e `PopoverTraducoesInline` (`componentes/botao_traducoes_inline.py`)**: Pílula compacta (`🌐 X/8`) acoplada ao cabeçalho dos `CardCampo` traduzíveis no `WidgetEditorDados`, recalculada em `O(8)` sobre a RAM do `CroquiModel` (oculta quando vazia). Ao clicar, exibe um popover clicável com os 8 idiomas-alvo (incluindo direção RTL para `ar`), salto direto para `page:traducoes/<idioma>/<uid>/<campo>`, despacho ACP por campo (`uid`/`campo`) e cópia de prompt MCP.
- **`ProtobufWidgetFactory` (`protobuf_widget_factory.py`)**: Renderiza `Croqui.idioma_original` como `ComboBoxSemScroll` com os 9 idiomas canônicos (`SIGLA · Autônimo`) e placeholder `"Não informado"` quando ausente no Protobuf, exibido por padrão com confirmação reversível ao alterar para idioma com sidecar existente.

## Catálogo de Ícones (`estilo.py`)

- **`Icones.MAPA` (`editor/views/estilo.py`)**: Centraliza os ícones QtAwesome (`FontAwesome 5` e `Material Design Icons mdi6`), incluindo a entrada `"ia": "mdi6.creation"` (estrelinhas de IA) utilizada no botão de IA da barra superior.
