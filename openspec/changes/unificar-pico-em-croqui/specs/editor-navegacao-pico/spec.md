# Spec Delta

## MODIFIED Requirements

### Requirement: Seleção em Lote e Classificação Semântica de Pontos
O canvas MUST suportar seleção múltipla (`Shift+Clique` e retângulo *rubber-band*) com exclusão atômica (`Delete`) e classificação semântica de pontos entre `Estacionamento`, `PontoDestinoEscalada` (vinculado por `alvo_uid`) e `MarcoNavegacao` (com descrição e foto WebP) diretamente sobre `Croqui.mapa_navegacao` via `QUndoCommand`.

#### Scenario: Exclusão em lote por seleção retangular
- **WHEN** o usuário arrasta um retângulo de seleção abrangendo múltiplos vértices ou trechos e pressiona `Delete`
- **THEN** os elementos selecionados são removidos atomicamente em um único `QUndoCommand` reversível

### Requirement: Seleção Direta, Menus de Contexto e Controle de Sobreposição de Rótulos no Canvas
Todos os elementos semânticos do grafo (`TrechoNavegacao`, vértices selecionados, `Estacionamento`, `PontoDestinoEscalada` e `MarcoNavegacao`, incluindo seus rótulos visíveis) MUST responder a clique esquerdo (abrindo e populando a sanfona `Inspetor da Seleção` à direita), arraste interativo com *snap* magnético, menu de contexto por clique direito (`QMenu`) para edição/exclusão rápida e supressão automática de sobreposição de rótulos conforme o nível de zoom.

#### Scenario: Clique direto sobre o rótulo ou pino de um Destino de setor
- **WHEN** o usuário clica com o botão esquerdo sobre o pino ou o texto de um destino (ex.: `"Setor Micos"`)
- **THEN** o destino fica selecionado em destaque no canvas e a seção `Inspetor da Seleção` abre automaticamente no painel direito exibindo o vínculo do setor e suas ações de edição

#### Scenario: Edição e ações topológicas via Menu de Contexto com botão direito
- **WHEN** o usuário clica com o botão direito sobre um trecho, vértice, estacionamento, destino ou marco no canvas de navegação
- **THEN** um menu contextual exibe as ações cabíveis àquele elemento (como alterar modalidade/vínculo, inserir ou remover nó, dividir trecho, continuar nova trilha ou excluir) despachando a mutação escolhida via `QUndoCommand`

#### Scenario: Supressão de sobreposição de rótulos ao afastar o zoom
- **WHEN** o usuário afasta o zoom em uma região densa contendo dezenas de destinos e marcos próximos
- **THEN** o canvas oculta automaticamente os rótulos textuais colidentes de menor prioridade mantendo os pinos visíveis, e revela o texto completo de qualquer pino ao passar o cursor ou selecioná-lo
