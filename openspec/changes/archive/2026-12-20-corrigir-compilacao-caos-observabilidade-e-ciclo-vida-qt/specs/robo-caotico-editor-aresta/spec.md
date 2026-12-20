## MODIFIED Requirements

### Requirement: Fábrica de Datasets Normal e Tóxico
O sistema SHALL prover uma fábrica determinística capaz de inicializar em diretório temporário tanto um dataset **Normal** (croqui realista completo) quanto um dataset **Tóxico** contendo casos extremos de estrutura Protobuf, Markdown, coordenadas e imagens, ambos utilizando imagens `.webp` válidas e compiláveis integralmente via compilador de croquis.

#### Scenario: Geração de dataset normal compilável em WebP
- **WHEN** a fábrica constrói um ambiente com o perfil `normal` e o croqui gerado é submetido à compilação
- **THEN** todas as imagens geradas e referenciadas SHALL estar no formato `.webp` válido e a compilação MUST concluir com sucesso produzindo o binário compilado.

#### Scenario: Geração de dataset tóxico de estresse
- **WHEN** a fábrica é solicitada a construir um ambiente com o perfil `toxico` e o croqui gerado é submetido à compilação
- **THEN** o ambiente gerado SHALL conter picos sem setores, grupos aninhados profundos, setores sem vias, textos longos com caracteres especiais e emojis, referências inválidas e imagens `.webp` com dimensões extremas (como 4x4 pixels), concluindo a compilação sem rejeição por formato PNG.
