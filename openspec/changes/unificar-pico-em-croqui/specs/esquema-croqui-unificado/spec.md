# Spec Delta

## Purpose

Define o esquema Protobuf unificado de `Croqui` e `ResumoCroqui`, a padronização das submensagens auxiliares sem o sufixo `Pico`, a ocultação de campos legados e a síntese *dual-write* retrocompatível `v4` na compilação com garantias de paridade 1:1 e auditoria estática.

## ADDED Requirements

### Requirement: Mensagem Raiz Croqui Unificada e Ordem Canônica de Campos
A mensagem `Croqui` (`croqui.proto`) SHALL concentrar diretamente todos os metadados editoriais, geográficos, comunitários, mapas, navegação e `setores_ou_grupos` de um único local de escalada, declarando no topo a sequência ergonômica `nome`, `cidade`, `estado` e `resumo` antes de `localizacao` e `url_google_maps`.

#### Scenario: Ordem de exibição dos campos principais na raiz do Croqui
- **WHEN** um cliente de formulário inspeciona os descritores visíveis e não-avançados da mensagem `Croqui`
- **THEN** os campos iniciais aparecem na ordem `nome`, `cidade`, `estado`, `resumo`, `localizacao`, `url_google_maps`, `caminho_thumbnail`, `creditos` e `publicar_croqui`, seguidos por `botoes`, `mapas_gerais`, `mapa_navegacao` e `setores_ou_grupos`

#### Scenario: Metadados comunitários e editoriais recolhidos como avançados na raiz
- **WHEN** os campos `id`, `nome_associacao`, `url_filiacao_associacao`, `chave_pix_manutencao`, `patrocinadores`, `revisado_manualmente`, `revisado_bounding_circle` e `status_desenho_extraivel` são inspecionados em `Croqui`
- **THEN** todos possuem a opção `(aresta.avancado) = true` diretamente na mensagem `Croqui`

### Requirement: Submensagens Auxiliares sem Sufixo Pico e ResumoCroqui Auto-Contido
O schema `croqui.proto` SHALL nomear as submensagens auxiliares como `PrecomputadosCroqui`, `MapaNavegacao`, `Estacionamento` e `MalhaEstrada` preservando os números de tags internos compatíveis no wire format binário, e `ResumoCroqui` (`indice.proto`) SHALL expor `resumo`, `cidade` e `estado`.

#### Scenario: Compatibilidade binária das tags internas nas submensagens renomeadas
- **WHEN** instâncias de `PrecomputadosCroqui`, `MapaNavegacao`, `Estacionamento` e `MalhaEstrada` são serializadas em formato binário Protobuf
- **THEN** os bytes gerados mantêm compatibilidade integral de wire format com leitores `v4` compilados contra as antigas definições

#### Scenario: Metadados de localidade e resumo disponíveis diretamente no índice compilado
- **WHEN** o índice `indice.binarypb` é gerado a partir de um croqui com `cidade`, `estado` e `resumo` preenchidos
- **THEN** o `ResumoCroqui` correspondente contém `resumo`, `cidade` e `estado` populados sem depender de consulta externa ao banco SQLite

### Requirement: Deprecação e Ocultação de Campos Legados na Interface
Durante o ciclo de convivência `v4`, `Croqui.descricao` (tag `3`), `Croqui.picos` (tag `6`), `message Pico` e `ResumoCroqui.descricao` (tag `3`) MUST permanecer marcados com `deprecated = true` e formato de interface `INVISIVEL`, ficando totalmente ocultos na árvore e nos formulários de edição.

#### Scenario: Ocultação integral de Pico e descricao no Editor de Dados
- **WHEN** um croqui é aberto na interface de edição de dados e árvore hierárquica
- **THEN** nenhum nó `Picos`, botão `+ Adicionar Pico` ou campo `descricao` da raiz é exibido ao usuário

### Requirement: Síntese Dual-Write v4 no Último Instante e Paridade YAML-Binário
Na compilação, toda expansão de arquivos externos, cálculo de dimensões, pré-computados e splines vetoriais SHALL ocorrer uma única vez na raiz de `Croqui`. Apenas no instante final, o compilador MUST espelhar os dados compilados em `Croqui.descricao`, `Croqui.picos[0]` e `ResumoCroqui.descricao`, gravando `compilado.binarypb` e `compilado.yaml` idênticos entre si.

#### Scenario: Cliente v4 legado consome compilado.binarypb gerado a partir de croqui unificado
- **WHEN** um `croqui.yaml` unificado (sem chave `picos` nem `descricao`) é compilado para `compilado.binarypb` e `indice.binarypb`
- **THEN** `compilado.binarypb` contém tanto os campos novos na raiz de `Croqui` quanto `picos[0]` e `descricao` integralmente populados com os mesmos dados compilados, e `indice.binarypb` contém `ResumoCroqui.descricao` idêntico a `ResumoCroqui.resumo`

#### Scenario: Paridade exata 1:1 entre compilado.yaml e compilado.binarypb
- **WHEN** a compilação de um croqui produz `compilado.binarypb` e `compilado.yaml`
- **THEN** a mensagem Protobuf reconstruída a partir de `compilado.yaml` é estruturalmente idêntica bit a bit em todos os campos (incluindo `picos[0]` e `descricao`) à mensagem desserializada de `compilado.binarypb`

### Requirement: Verificação por Introspecção de Descritor e Bloqueio Estático de Campos Deprecados
A suíte de testes MUST validar por introspecção dinâmica do descritor de `Pico` que todos os seus campos suportados (exceto `descricao`) igualam os respectivos campos da raiz de `Croqui` no binário compilado, e MUST rejeitar via análise estática qualquer acesso direto a `.picos` ou `.descricao` legados fora da rotina isolada de síntese `v4`.

#### Scenario: Falha imediata se um campo de Pico deixar de ser espelhado no dual-write
- **WHEN** a suíte de testes inspeciona todos os campos do descritor de `Pico` sobre um `compilado.binarypb` recém-gerado
- **THEN** cada campo escalar, submensagem e lista repetida de `picos[0]` (exceto `descricao`) coincide exatamente com o campo homônimo da raiz de `Croqui`

#### Scenario: Bloqueio estático contra reintrodução de acesso a picos no código-fonte
- **WHEN** qualquer módulo de produção fora da rotina isolada de síntese de retrocompatibilidade tenta acessar ou instanciar `Croqui.picos`, `Croqui.descricao` ou `ResumoCroqui.descricao`
- **THEN** o teste de contrato de campos deprecados falha apontando o arquivo e a linha da violação
