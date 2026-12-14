# Spec Delta

## MODIFIED Requirements

### Requirement: Fatiamento Topológico e Recomposição de Referências
O sistema SHALL fatiar o traçado interceptado quando necessário e atualizar as referências relacionais (`pontos_uids` e `alvo_uid`) no modelo Protobuf de forma atômica, preservando integralmente os atributos visuais (`raio`, `tamanho_fonte` e `cor`) dos nós copiados nas sublinhas e mantendo inalterados os nós finais das demais rotas do mapa.

#### Scenario: Fatiamento automático em nó intermediário e atualização de referências
- **WHEN** o usuário confirma a confluência em um nó estritamente intermediário (`0 < indice_no < total_nos - 1`) de uma linha existente
- **THEN** o sistema SHALL dividir a linha existente no nó em duas sublinhas contíguas com novos UIDs NanoID disjuntos preservando `raio`, `tamanho_fonte` e `cor` dos nós originais, atualizar os `pontos_uids` de todas as referências que continham a linha original para a sequência das duas sublinhas, e criar a referência da nova rota contendo o UID do seu trecho exclusivo seguido pelo UID da segunda sublinha e eventuais sublinhas subsequentes até o topo escolhido.

#### Scenario: Fatiamento automático em curva com inserção de nó
- **WHEN** o usuário confirma a confluência em um ponto de curva
- **THEN** o sistema SHALL inserir um novo nó de tipo `PASSAGEM` no ponto de projeção, dividir a linha em duas sublinhas a partir desse novo nó preservando `raio`, `tamanho_fonte` e `cor` dos nós existentes e atualizar os `pontos_uids` das referências correspondentes.

#### Scenario: Reconexão em junção existente entre sublinhas sem re-fatiamento
- **WHEN** o usuário confirma a confluência exatamente sobre o primeiro nó (`indice_no == 0`) de uma sublinha ou sobre o último nó (`indice_no == total_nos - 1`) de uma sublinha que possui sublinhas subsequentes na referência
- **THEN** o sistema SHALL conectar o trecho exclusivo da nova rota diretamente às coordenadas desse nó e herdar os `pontos_uids` subsequentes da referência sem fatiar novamente as linhas já divididas.

#### Scenario: Desambiguação de topos e reversibilidade atômica via Undo
- **WHEN** a confluência é concluída entre duas ou mais vias
- **THEN** o sistema SHALL preservar intactos o tipo, rótulo, raio e cor dos nós finais das rotas existentes (sem reescrever topos automaticamente) e agrupar todas as operações de mutação em um único macro na pilha `QUndoStack`, permitindo reversão integral com um único comando Desfazer (`Ctrl+Z`).
