# Design

## Context

Conforme descrito em `proposal.md`, o Editor Aresta possuía duas implementações separadas de edição vetorial em `QGraphicsView`: `WidgetEditorMapas` (`editor/views/widget_editor_mapas.py`, com splines Catmull-Rom vivas, alças móveis e menus de contexto acoplados ao modelo de parede) e `CanvasGeograficoNavegacao` (`editor/views/canvas_geografico_navegacao.py`, que reconstruía toda a cena a cada clique/soltura, desenhava polilinhas retas, deixava pinos/rótulos sem interação e dividia a tela em três colunas fixas).

## Goals / Non-Goals

**Goals:**
- Extrair um motor visual desacoplado de splines e componentes de UI (`editor/views/componentes/motor_spline_interativa.py` e `secao_expansivel_painel.py`) compartilhado entre `WidgetEditorMapas` e `CanvasGeograficoNavegacao`.
- Garantir arraste interativo em tempo real (`< 1ms` por frame, sem `scene.clear()` durante o movimento) para vértices, bifurcações soldadas, estacionamentos, destinos e marcos na Navegação, emitindo exatamente 1 `QUndoCommand` ao soltar o mouse.
- Eliminar poluição de tela com layout de 2 colunas (Canvas amplo + Painel Direito único em sanfonas fechadas quando vazias/concluídas) e *decluttering* determinístico de rótulos em espaço de tela.
- Oferecer menus de contexto (`QMenu`) e inspeção contextual para todos os elementos do grafo.

**Non-Goals:**
- Alterar o schema Protobuf (`aresta_api`): `TrechoNavegacao.pontos` permanece armazenando os nós de controle `(latitude, longitude)` em `E7`, a partir dos quais a Spline Centripetal Catmull-Rom ($\alpha = 0.5$) é derivada de forma determinística.
- Reescrever os diálogos específicos de simbologia FEMEMG de parede em `WidgetEditorMapas` além da delegação limpa ao motor compartilhado de splines.

## Decisions

### 1. Arquitetura do Motor Compartilhado (`motor_spline_interativa.py`)
- **Decisão**: Criar `editor/views/componentes/motor_spline_interativa.py` concentrando:
  1. `construir_caminho_spline_catmull_rom(pontos_xy, alfa=0.5) -> QPainterPath`: converte qualquer sequência de `Ponto2D` / `(x, y)` em curvas cúbicas de Bézier passando exatamente pelos nós via `spline_catmull_rom.converter_pontos_para_bezier`.
  2. `construir_shape_hit_test_curva(caminho, espessura_traco, largura_minima=14.0) -> QPainterPath`: gera o envelope estrito de clique com `QPainterPathStroker` (evitando captura indevida da concavidade interna).
  3. `pintar_halo_selecao_curva(painter, caminho, espessura_traco, cor_halo)`: renderiza o halo suave ao longo da spline sem a caixa tracejada padrão do Qt.
  4. `resolver_visibilidade_rotulos_sem_colisao(candidatos) -> set[str]`: algoritmo guloso determinístico $O(N \log N)$ em coordenadas de viewport que ordena `CandidatoRotuloTela(id_item, prioridade, caixa_pino_px, caixa_rotulo_px, truncavel)` por prioridade decrescente e rejeita rótulos cuja caixa intercepte pinos ou rótulos já aceitos.
  5. `RascunhoSplineAoVivo`: gerencia os nós clicados + ponto elástico do cursor no `QGraphicsPathItem` temporário, permitindo desfazer o último ponto com botão direito/`Backspace` e concluir com `Enter`/duplo-clique.
- **Alternativa descartada**: Fazer `ItemTrechoNavegacao` herdar diretamente de `ItemTrajetoLinha` de `widget_editor_mapas.py`. Descartada porque `ItemTrajetoLinha` assume dicionários JSON de `Mapa.PontoDeInteresse`, truncamento inteiro `int(round(x))` e tipos de proteção FEMEMG (`Grampo`, `Píton`). Extrair funções e componentes visuais puros permite que ambos os editores compartilhem o mesmo motor geométrico/visual respeitando o Princípio II (*Modularidade*) e o Princípio VI (*Simplicidade e Anti-Abstração*).

### 2. Grafo de Cena Persistente durante Arraste Ao Vivo no `CanvasGeograficoNavegacao`
- **Decisão**: Substituir os itens mudos por subclasses leves e interativas (`ItemTrechoSplineNavegacao`, `ItemAlcaVerticeNavegacao`, `ItemMarcadorNavegacao` para estacionamento/destino/marco com pílula de texto clicável integrada ao `boundingRect`/`shape`).
  - Em repouso, `ItemAlcaVerticeNavegacao` de vértices intermediários permanece oculto; selecionar o `ItemTrechoSplineNavegacao` exibe imediatamente suas alças.
  - Durante o arraste (`mouseMoveEvent`), a cena atualiza apenas as posições em memória dos itens afetados (incluindo pontas soldadas de trechos/pinos vizinhos na mesma bifurcação) e invoca `atualizar_caminho_spline()`, sem tocar em tiles de satélite, polígonos OSM ou curvas de nível.
  - No `mouseReleaseEvent`, se houve deslocamento efetivo, despacha uma única chamada ao `NavegacaoController` (`mover_vertice_trecho`, `atualizar_estacionamento`, `atualizar_destino` ou `atualizar_marco`).

```mermaid
flowchart TD
    P["mousePressEvent em Vértice / Pino"] --> M["mouseMoveEvent (60fps)"]
    M --> S["Snap Magnético 2D (Alt suspende)"]
    S --> U["Atualiza QPointF em memória das alças/pinos soldados\n+ recalcula apenas QPainterPath das splines conectadas"]
    U --> R["mouseReleaseEvent"]
    R --> C["1 único QUndoCommand no NavegacaoController"]
```

### 3. Painel Lateral Direito Único com `SecaoExpansivelPainel`
- **Decisão**: Construir `SecaoExpansivelPainel` (`editor/views/componentes/secao_expansivel_painel.py`) com cabeçalho clicável (`▶`/`▼` + título + badge de contagem) e controle `definir_expandida_automatica(deve_abrir)` que:
  - Fecha automaticamente quando a condição cessa (`0` conflitos, `0` itens selecionados ou `0` setores pendentes) caso não tenha sido forçada manualmente naquele estado, e abre imediatamente sempre que uma nova pendência ou seleção surgir.
  - No `Inspetor da Seleção`, usa um `QStackedWidget` interno alternando entre páginas enxutas para `Nenhum`, `Trecho` (1 ou 2 trechos para juntar), `Destino` (combo de `alvo_uid` do catálogo + foco), `Estacionamento` (nome, `TipoAcessoVeiculo`, URL Google Maps, descrição) e `Marco` (título, `TipoMarco`, descrição).

## Risks / Trade-offs

- **[Risco] Recálculo de *decluttering* a cada `wheelEvent` em picos grandes** → **Mitigação**: Um pico típico possui `< 100` pinos somando destinos, marcos e estacionamentos; testar interseção de `100` `QRectF`s em Python leva `< 0.2ms` (muito abaixo do orçamento de meio frame de `8ms` do Princípio IX) e não reconstrói nenhum `QGraphicsPathItem`.
- **[Risco] Regressão em `WidgetEditorMapas` ao compartilhar o motor de splines** → **Mitigação**: Manter a API pública de `ItemTrajetoLinha` inalterada, delegando internamente `recalcular_spline`, `shape` e o halo de `paint` para `motor_spline_interativa.py` e validando toda a suíte `widget_editor_mapas_test.py`.
