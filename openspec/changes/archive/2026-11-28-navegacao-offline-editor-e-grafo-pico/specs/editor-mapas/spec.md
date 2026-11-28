# Spec Delta

## ADDED Requirements

### Requirement: Snap Magnético em Pontos de Interesse Discretos
O Editor de Mapas SHALL reutilizar o motor geométrico puro compartilhado para aplicar *snap* magnético opcional (com indicador visual e suspensão temporária segurando `Alt`) ao criar ou arrastar Pontos de Interesse discretos (`circulo`, `quadrado`, `retangulo` e vértices de `poligono`) próximos a centros de outros POIs ou a nós/segmentos de `LinhaTrajeto` dentro do raio ergonômico em tela, preservando intactos todos os fluxos existentes de edição e `QUndoStack`.

#### Scenario: Arraste de círculo fazendo snap em nó de linha ou outro POI existente
- **WHEN** o usuário arrasta um POI do tipo `circulo` para dentro do raio de *snap* de um nó de `LinhaTrajeto` ou do centro de outro POI sem pressionar `Alt`
- **THEN** o editor exibe o indicador magnético, alinha as coordenadas `(x, y)` exatamente ao ponto alvo e registra a movimentação reversível no histórico ao soltar o mouse

#### Scenario: Suspensão temporária do snap magnético segurando Alt
- **WHEN** o usuário arrasta um POI mantendo a tecla `Alt` pressionada dentro do raio de outro ponto
- **THEN** o editor posiciona o POI exatamente nas coordenadas livres do cursor sem aplicar atração magnética
