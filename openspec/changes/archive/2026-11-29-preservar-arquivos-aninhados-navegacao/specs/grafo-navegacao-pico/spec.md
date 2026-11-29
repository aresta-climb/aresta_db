# Spec Delta

## ADDED Requirements

### Requirement: Preservação Recursiva de Arquivos Aninhados e Fail-Fast na Compilação de Navegação
O pipeline de higienização, salvamento e compilação do banco de dados MUST rastrear recursivamente todos os arquivos `.yaml` e mídias (`caminho_foto`) referenciados dentro de `mapa_navegacao*.yaml` (em memória e em disco) para nunca removê-los como órfãos em salvamentos subsequentes, e MUST falhar explicitamente caso qualquer referência `caminho` de navegação aponte para um arquivo inexistente na compilação.

#### Scenario: Múltiplos salvamentos consecutivos preservam base_navegacao.yaml e fotos de marcos
- **WHEN** um croqui possui `mapa_navegacao.yaml` apontando para `base_vetorial: { caminho: base_navegacao.yaml }` e um `MarcoNavegacao` apontando para `caminho_foto: imagens/marco.webp`, e passa por dois ou mais ciclos consecutivos de salvamento ou limpeza de órfãos
- **THEN** tanto `base_navegacao.yaml` quanto `imagens/marco.webp` permanecem intactos no diretório do croqui e expandidos no artefato compilado

#### Scenario: Falha imediata ao compilar referência YAML de navegação ausente
- **WHEN** `mapa_navegacao` ou `base_vetorial` declara um `caminho` `.yaml` cujo arquivo não existe nem no contexto em memória nem no disco durante a compilação
- **THEN** a compilação interrompe imediatamente lançando erro explícito de arquivo não encontrado em vez de gravar o `caminho` não resolvido dentro do binário compilado
