# Spec Delta

## MODIFIED Requirements

### Requirement: Suporte a Cores em Pontos de Interesse e Traçados
O sistema SHALL suportar cor hexadecimal (`#RRGGBB`) no campo `cor` de cada `PontoDeInteresse` e no campo opcional `cor` de `NoTrajeto` / `MarcadorCompilado`. Para nós de linha, o sistema SHALL usar `no.cor` quando definida ou herdar `linha.cor` diretamente (sem fallback fixo `#FFD600`), preservando o padrão vermelho para `CRUX` e fundo `#1A1A1A` para círculos identificadores quando `no.cor` estiver ausente.

#### Scenario: Definição de Cor Hexadecimal em Linha de Trajeto
- **WHEN** um elemento de traçado é criado ou editado com o campo `cor: "#FFD600"`
- **THEN** o sistema SHALL armazenar a string hexadecimal no modelo e renderizar o traçado e seus marcadores sem cor própria na cena gráfica com a cor correspondente.

#### Scenario: Fallback para Cor Padrão
- **WHEN** um elemento de traçado de linha não possui o campo `cor` preenchido
- **THEN** o sistema SHALL utilizar o amarelo (`#FFD600`) como cor padrão de traçado de vias e boulders.

#### Scenario: Cor Individual em Nó de Trajeto com Herança da Linha
- **WHEN** um nó `NoTrajeto` define `cor: "#00E5FF"` sobre uma linha com `cor: "#FFD600"`
- **THEN** o sistema SHALL renderizar esse nó em `#00E5FF` e propagar `cor: "#00E5FF"` para o `MarcadorCompilado` correspondente na compilação, enquanto os demais nós sem `cor` definida herdam `#FFD600` da linha.

### Requirement: Modelo de Dados de Linha de Trajeto no Protobuf
O sistema SHALL suportar a representação estruturada de traçados de vias de escalada em mapas através da mensagem `LinhaTrajeto`, com suporte a estilos de traço (`TRACEJADO`, `SOLIDO`, `PONTILHADO`) e uma união (`oneof representacao`) entre o modo de edição semântica (`conteudo`) e o modo otimizado para renderização (`compilado`), com todos os identificadores em português brasileiro, incluindo suporte ao campo opcional `cor` em `NoTrajeto` e `MarcadorCompilado`.

#### Scenario: Definição de Linha de Trajeto em Modo Conteúdo (Edição)
- **WHEN** um mapa contém um elemento visual do tipo `linha` com dados de edição
- **THEN** o sistema SHALL armazenar uma lista ordenada de `NoTrajeto` em `conteudo.nos`, onde cada nó possui coordenadas inteiras $(x, y)$, um tipo semântico (`PASSAGEM`, `CIRCULO_IDENTIFICADOR`, `INICIO_AGACHADO`, `PROTECAO_FIXA`, `PARADA_INTERMEDIARIA`, `TOP_PARADA`, `CRUX`, `PROTECAO_MOVEL`, `PROTECAO_PITON`, `PROTECAO_FITA`, `BURACO_CLIFF`, `FIM_TOP`, `SETA_DIRECIONAL`), um rótulo textual opcional (`rotulo`), dimensões opcionais (`raio`, `tamanho_fonte`) e uma cor hexadecimal opcional (`cor`).

#### Scenario: Definição de Linha de Trajeto em Modo Compilado
- **WHEN** um mapa é processado pelo pipeline de compilação
- **THEN** o sistema SHALL preencher o campo `compilado` com o `caminho_svg` contendo a sequência de comandos Bézier (`M ... C ...`), a `caixa_delimitadora` e a lista de `marcadores` pré-posicionados com seus respectivos tipos, ângulos tangentes calculados, dimensões e campo opcional `cor` quando definido no nó de origem.
