# Proposal

## Why

O editor de mapas apresenta quatro problemas críticos na edição de linhas de trajeto (`LinhaTrajeto`) que impedem a edição confiável de croquis de escalada:
1. Alterar um nó de `Círculo Identificador` para `Invisível (Curva)` mantém o `raio` antigo (ex.: `25px`) gravado pelo slider em lote ou redimensionamento manual, exibindo um grande círculo translúcido em vez de um ponto discreto de controle.
2. Clicar em `"Remover este Nó"` em uma linha com 2 nós falha silenciosamente (sem feedback nem opção de remoção) e a tecla `Delete`/`Backspace` ignora nós selecionados.
3. Símbolos de nós (como `TOP_PARADA [XX]` e `PARADA_INTERMEDIARIA [XX]`) possuem cores fixas (*hardcoded*) no renderizador do editor, ignorando a cor da linha, e não existe suporte a cor individual por nó (`NoTrajeto.cor` / `MarcadorCompilado.cor`).
4. Adicionar uma nova rota executa `desambiguar_topos()` sobre todas as rotas do mapa, sobrescrevendo e apagando silenciosamente os símbolos de fim (`TOP_PARADA [XX]`, etc.) de todas as demais linhas já desenhadas. Além disso, o fatiamento automático descarta `raio`, `tamanho_fonte` e `cor` ao copiar nós (`_adicionar_no_copia`).

> **Dispensa técnica de PEA:** Correção de bugs no editor de mapas e ajuste pontual no contrato de nó (`NoTrajeto.cor` / `MarcadorCompilado.cor`) expressamente autorizado pelo mantenedor enquanto o fluxo formal de PEAs ainda não entrou em vigor.

## What Changes

- **Contrato Protobuf (`aresta_api`)**:
  - Adicionar o campo opcional `string cor = 7` em `NoTrajeto` e `string cor = 8` em `MarcadorCompilado` em `aresta_api/proto/croqui.proto`, regerando os bindings Python, Dart e TypeScript com `build.py`.
- **Compilador de Croquis (`aresta_db/scripts/preparar_submissao_lib.py`)**:
  - Propagar `cor` de `NoTrajeto` para `MarcadorCompilado` durante `precompilar_linhas_mapas_recursivo`.
- **Editor de Mapas — Nós Invisíveis e Transição de Tipos (`editor/views/widget_editor_mapas.py`, `editor/core/topologia_trajeto.py`)**:
  - Garantir que nós `PASSAGEM (0)` sempre renderizem com raio discreto fixo (`4px`) no editor, limpando `raio`, `rotulo`, `tamanho_fonte` e `cor` ao converter um nó para `PASSAGEM`.
  - Resetar `raio` ao trocar entre famílias de marcadores com escalas incompatíveis (círculo identificador ↔ símbolos ↔ passagem) e eliminar o preenchimento automático do `rotulo` com o NanoID (`uid`) da linha.
  - Fazer o slider em lote `Nós de Linha` ignorar nós `PASSAGEM (0)` e fazer `calcular_proximo_numero_inicio_setor` ignorar rótulos em nós `PASSAGEM`.
- **Editor de Mapas — Remoção de Nó / Deleção da Linha (`editor/views/widget_editor_mapas.py`)**:
  - Exibir `"Deletar Linha Inteira"` no menu de contexto de `AlcaNoTrajeto` quando restarem `<= 2` nós (em vez de `"Remover este Nó"` silencioso), e suportar as teclas `Delete`/`Backspace` sobre um `AlcaNoTrajeto` selecionado (removendo o nó se `len(nos) > 2` ou deletando a linha inteira se `len(nos) <= 2`).
- **Editor de Mapas — Cor Individual por Nó e Herança da Linha (`editor/views/widget_editor_mapas.py`)**:
  - Adicionar submenu `"Mudar Cor"` no menu de contexto de `AlcaNoTrajeto` com opção `"Cor da Linha (Padrão)"`, paleta de alto contraste e cor personalizada (com Undo/Redo).
  - Aplicar resolução estrita sem fallback mágico de `#FFD600`: se o nó tiver `cor` definida, usar `no.cor`; caso contrário, usar a cor da linha (`linha.cor`), preservando os padrões específicos de `CRUX` (vermelho `#FF1744` quando sem `no.cor`) e `Círculo Identificador` (`#1A1A1A` quando sem `no.cor`).
- **Remoção da Desambiguação Automática Destrutiva de Topos (`editor/core/topologia_trajeto.py`, `editor/controllers/mapas_controller.py`)**:
  - **BREAKING (comportamento interno do editor):** Remover completamente `desambiguar_topos()` e `_aplicar_desambiguacao_topos()`, garantindo que adicionar ou confluir uma nova rota nunca modifique os nós finais de outras linhas do mapa.
  - Manter o fatiamento automático em bifurcações/travessias/confluências, corrigindo `_adicionar_no_copia` para preservar `raio`, `tamanho_fonte` e `cor` dos nós copiados.

## Capabilities

### New Capabilities

### Modified Capabilities
- `editor-mapas`: Atualiza os requisitos de manipulação de nós (invisível/reset de raio, deleção de nó e linha com 2 nós, slider em lote ignorando `PASSAGEM`), seletor de cores (cor individual por nó com herança da linha) e remove o requisito de desambiguação automática de topos (`Desambiguação Seletiva de Topos Sob Demanda Topológica`), preservando intactas todas as linhas não afetadas.
- `tracados-vetoriais-mapas`: Atualiza o modelo de dados (`NoTrajeto.cor` e `MarcadorCompilado.cor`), compilação e regras de resolução de cor dos símbolos nos nós.
- `confluencia-rotas-mapas`: Atualiza o requisito de fatiamento topológico para remover a obrigação de `desambiguar_topos` e assegurar preservação de `raio`, `tamanho_fonte` e `cor` nos nós fatiados.

## Impact

- **Submódulo `aresta_api`**: `proto/croqui.proto`, `proto/generated/*`, `src/proto_validacao_test.py`.
- **Editor e Topologia (`aresta_db`)**: `editor/views/widget_editor_mapas.py`, `editor/controllers/mapas_controller.py`, `editor/core/topologia_trajeto.py`, `scripts/preparar_submissao_lib.py` e respectivos arquivos `*_test.py`.
- **Especificações OpenSpec**: `openspec/specs/editor-mapas/spec.md`, `openspec/specs/tracados-vetoriais-mapas/spec.md`, `openspec/specs/confluencia-rotas-mapas/spec.md`.
