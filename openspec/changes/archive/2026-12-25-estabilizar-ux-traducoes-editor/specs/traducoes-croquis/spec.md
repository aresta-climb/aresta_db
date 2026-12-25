# Delta Specification: `traducoes-croquis`

## MODIFIED Requirements

### Requirement: Buffer transacional, ComandoEditor e aba Traduções no Editor Desktop
O Editor Desktop SHALL manter traduções em buffer de memória no `CroquiModel` (carregado e persistido estritamente em background), executar toda edição via `ComandoEditor` serializável com mesclagem (`mergeWith`) na mesma sessão de foco, podar reversivelmente traduções órfãs ou conflitantes e oferecer a aba `page:traducoes` com edição direta sem botão de salvar, busca, atalho de próximo pendente, aprovação humana, progresso por idioma, RTL completo e atualização dentro do orçamento de UI.

#### Scenario: Edição, Undo/Redo, recuperação de diário e Descartar alterações
- **WHEN** o usuário digita na caixa de tradução da aba `page:traducoes`, navega para outro item/aba, aciona Desfazer/Refazer (`Ctrl+Z`/`Ctrl+Y`), salva (`Ctrl+S`) ou fecha descartando alterações (`Discard`)
- **THEN** digitações contínuas na mesma sessão de foco coalescem em um único `ComandoSalvarTraducao` (`origem: humano`) serializável no `GerenciadorDiario`, nenhuma tecla válida é perdida ao trocar de campo/aba ou fechar a janela, `i18n/<locale>.yaml` nunca é escrito na thread principal nem corrompe `Discard`, e a persistência ocorre em segundo plano no salvamento

#### Scenario: Remoção de entidade poda traduções órfãs com Undo/Redo e preserva traduções em migrações
- **WHEN** o usuário remove uma entidade traduzível (ou subárvore como setor, grupo, escalada, enfiada, POI, estacionamento, trecho, marco, patrocinador ou subpágina) via comando de histórico do Editor
- **THEN** o comando remove atomicamente as traduções pertencentes aos UIDs órfãos do buffer em memória em todos os idiomas no `redo()`, restaura todas elas no `undo()` e serializa/deserializa esse snapshot no `GerenciadorDiario`
- **AND** quando uma entidade é movida entre pais (`migrar_setor`, `migrar_escalada`, `migrar_pagina`) ou um campo textual tem seu texto limpo temporariamente, suas traduções em memória permanecem preservadas

#### Scenario: Aprovação de revisão humana, rascunho Markdown inválido, busca, próximo pendente e RTL completo
- **WHEN** o usuário filtra ou busca campos na aba `page:traducoes`, inspeciona um item `ia` ou `desatualizada`, aciona "Aprovar revisão humana", aciona "Próximo pendente", edita um campo Markdown quebrado ou abre um idioma RTL (`ar`)
- **THEN** o seletor de idioma exibe progresso por idioma (`atualizados/total`), itens desatualizados exibem `origem_anterior`, "Aprovar revisão humana" promove entradas válidas para `origem: humano` sem mesclar com digitações anteriores, rascunhos Markdown inválidos exibem erro inline sem gravar comando corrompido (pedindo confirmação antes de descartar ao trocar de item/idioma/filtro), "Próximo pendente" avança para o próximo campo `faltando` ou `desatualizada`, e `ar` aplica direção RTL tanto no editor quanto no preview Markdown com `baseUrl` local para imagens

## ADDED Requirements

### Requirement: Idioma original explícito em croquis novos e troca reversível sem conflito
A criação de novos croquis experimentais SHALL declarar `idioma_original: pt-BR` no `croqui.yaml`, o seletor de `Croqui.idioma_original` na aba Dados SHALL exibir estado não informado quando ausente no Protobuf, e a alteração de `idioma_original` para um idioma com sidecar existente SHALL exigir confirmação na GUI e podar reversivelmente o sidecar conflitante em memória via comando de histórico.

#### Scenario: Croqui criado do zero salva e compila traduções sem erro de idioma original ausente
- **WHEN** um novo croqui é criado pelo Editor, recebe um campo textual traduzível, tem uma tradução editada na aba `page:traducoes` e é salvo
- **THEN** o `croqui.yaml` inicial já contém `idioma_original: pt-BR`, o salvamento persiste `i18n/<locale>.yaml` em background sem erro e gera o pacote compilado em `compilado/traducoes/<locale>.binarypb`

#### Scenario: Campo idioma_original ausente no Protobuf exibe placeholder honesto na aba Dados
- **WHEN** a aba Dados abre um croqui em memória sem `idioma_original` definido no Protobuf
- **THEN** o seletor de `idioma_original` mantém índice `-1` exibindo placeholder `"Não informado"` em vez de simular visualmente `PT · Português`

#### Scenario: Alterar idioma_original com sidecar conflitante confirma na UI e permite Undo/Redo completo
- **WHEN** o croqui com `idioma_original: pt-BR` possui traduções em memória para `en` e o usuário altera `idioma_original` para `en`
- **THEN** na aba Dados é exibida confirmação modal antes da troca (restaurando `pt-BR` se cancelada) e, ao confirmar (ou via MCP), o `CmdAlterarCampo` remove reversivelmente o sidecar `en` da memória no `redo()`, restaura integralmente no `undo()` e serializa o snapshot no diário sem falhar a compilação subsequente

### Requirement: Ciclo de vida consistente de `compilado/traducoes/` em croquis experimentais
A recompilação de croquis experimentais SHALL preservar e atualizar `compilado/traducoes/*.binarypb` durante a descompactação e compactação de artefatos, removendo `compilado/traducoes/` quando o croqui não possuir mais pacotes de tradução compilados.

#### Scenario: Recompilações sucessivas atualizam e limpam `compilado/traducoes/` sem artefatos órfãos
- **WHEN** um croqui experimental é compilado com traduções em `en` e `ar`, depois tem `ar` removido e é recompilado, e em seguida tem `en` removido e é recompilado novamente
- **THEN** a primeira compilação expõe `compilado/traducoes/en.binarypb` e `ar.binarypb`, a segunda mantém apenas `en.binarypb` removendo `ar.binarypb`, e a terceira remove completamente o diretório `compilado/traducoes/`
