## MODIFIED Requirements

### Requirement: Sidecars YAML por idioma, validação Fail-Fast e compilação
O sistema SHALL armazenar traduções em `database/<croqui_id>/i18n/<locale>.yaml` (SPDX ODbL-1.0) usando tags BCP 47 canônicas (`pt-BR`, `en`, `es`, `fr`, `de`, `it`, `nl`, `ja`, `ar`), validando fail-fast `idioma_original`, negociação hierárquica BCP 47, `origem` em `ia`/`humano` e integridade de links/imagens Markdown. Durante saneamento e compilação, entradas órfãs cujo `(uid, campo)` não exista mais no croqui SHALL ser podadas automaticamente sem falhar o build.

#### Scenario: Validador bloqueia alteração acidental de imagem ou URL pela IA
- **WHEN** uma tradução Markdown altera ou omite um caminho `imagens/mapa.webp` ou uma URL `https://...` presente no texto original
- **THEN** o validador de integridade Markdown levanta `ErroValidacaoTraducao` explicitamente, reporta ao Sentry no build e impede a persistência ou compilação

#### Scenario: Compilação gera pacote binário leve com legendas preservadas e diff de PR limpo
- **WHEN** um sidecar `i18n/ja.yaml` possui uma entrada em dia (`origem: humano`) com imagem Markdown e outra desatualizada (`origem: ia`)
- **THEN** a compilação gera `traducoes/ja.binarypb` com `desatualizada=False` (`OrigemTraducao.HUMANO`) e legenda convertida por `aplicar_tabela_nas_imagens`, `desatualizada=True` (`OrigemTraducao.IA`), registra o arquivo em `Croqui.arquivos_externos` e `arquivos_serving.yaml`, e o diff/resumo de PR exibe traduções em seção própria sem tratá-las como `DiffImagem`

#### Scenario: Chaves órfãs em sidecars são podadas automaticamente no saneamento e na compilação
- **WHEN** um sidecar `i18n/en.yaml` referencia um `(uid, campo)` inexistente no croqui durante `corrigir_database` ou compilação de pacotes de tradução
- **THEN** `corrigir_database` remove as entradas órfãs dos arquivos `i18n/*.yaml` (removendo o arquivo e o diretório `i18n/` caso fiquem vazios) de forma idempotente e sem falhar o build
- **AND** a compilação ignora eventuais chaves órfãs remanescentes ao montar `PacoteTraducaoCroqui` (omitindo e removendo `.binarypb` para idiomas que fiquem vazios), enquanto `diagnosticar_traducoes_croqui` continua ignorando órfãos no denominador e reportando-os separadamente

### Requirement: Buffer transacional, ComandoEditor e aba Traduções no Editor Desktop
O Editor Desktop SHALL manter traduções em buffer de memória no `CroquiModel` (carregado em background em `carregador_croqui.py` e persistido somente no salvamento explícito), executar toda edição via subclasses de `ComandoEditor` serializáveis no `GerenciadorDiario`, podar reversivelmente traduções órfãs nos comandos de remoção de entidades e oferecer a aba lazy-loaded `page:traducoes` com revisão lado a lado e preview Markdown único.

#### Scenario: Edição, Undo/Redo, recuperação de diário e Descartar alterações
- **WHEN** o usuário edita uma tradução na aba `page:traducoes`, aciona Desfazer/Refazer ou fecha descartando alterações (`Discard`)
- **THEN** o comando grava no `GerenciadorDiario` sem erro e é restaurável por `deserializar_comando`, o arquivo `i18n/<locale>.yaml` só é escrito em disco ao salvar o croqui (nunca corrompendo `Discard`), e o `Croqui.idioma_original` na aba Dados usa seletor fechado com os 9 idiomas suportados

#### Scenario: Remoção de entidade poda traduções órfãs com Undo/Redo e preserva traduções em migrações
- **WHEN** o usuário remove uma entidade traduzível (ou subárvore como setor, grupo, escalada, enfiada, POI, estacionamento, trecho, marco, patrocinador ou subpágina) via comando de histórico do Editor
- **THEN** o comando remove atomicamente as traduções pertencentes aos UIDs órfãos do buffer em memória em todos os idiomas no `redo()`, restaura todas elas no `undo()` e serializa/deserializa esse snapshot no `GerenciadorDiario`
- **AND** quando uma entidade é movida entre pais (`migrar_setor`, `migrar_escalada`, `migrar_pagina`) ou um campo textual tem seu texto limpo temporariamente, suas traduções em memória permanecem preservadas
