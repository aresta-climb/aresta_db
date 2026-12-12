# Spec Delta

## ADDED Requirements

### Requirement: Migração de Unificação de Pico na Raiz do Croqui
O sistema SHALL disponibilizar a migração sequencial `0007_unificar_pico_em_croqui.py` (com `AFETA_VERSAO_SERVING = False`) para promover os campos de `picos[0]` à raiz de `croqui.yaml`, converter `Croqui.descricao` em `resumo`, extrair `picos[0].descricao` relevante para um botão Markdown `"Sobre o Local"` com `uid` válido, remover a chave `picos` e atualizar `ultima_migracao` para `7`.

#### Scenario: Achatamento completo de picos[0] e conversão de descricao para resumo
- **WHEN** a migração `0007` processa um `croqui.yaml` com `ultima_migracao < 7` contendo `nome`, `descricao` e um item em `picos` com `cidade`, `estado`, `localizacao`, `mapas_gerais`, `mapa_navegacao`, `malha_estrada` e `setores_ou_grupos`
- **THEN** todos os metadados e referências de `picos[0]` (exceto `Pico.nome`, prevalecendo `Croqui.nome`) são movidos para a raiz de `croqui.yaml`, `Croqui.descricao` torna-se `resumo`, a chave `picos` é removida e `ultima_migracao` é atualizada para `7`

#### Scenario: Extração de Pico.descricao relevante para botão Markdown dedicado
- **WHEN** a migração `0007` processa um croqui cujo `picos[0].descricao` contém texto Markdown relevante distinto do resumo e não meramente redundante com `cidade`/`estado`
- **THEN** o script grava o conteúdo em arquivo Markdown externo (`sobre_o_local.md`, ou sufixo numérico se já existir arquivo homônimo) com cabeçalho SPDX `ODbL-1.0` e anexa um `Botao` com `uid` NanoID de 14 caracteres e `texto: "Sobre o Local"` em `Croqui.botoes`

#### Scenario: Idempotência em croqui já unificado sem chave picos
- **WHEN** a migração `0007` é executada sobre um `croqui.yaml` que já não possui a chave `picos`
- **THEN** os campos existentes da raiz e os arquivos Markdown permanecem íntegros sem perda de dados nem criação de botões duplicados
