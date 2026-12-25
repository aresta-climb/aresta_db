# publish-version-guard Specification

## Purpose
Garante que o Aresta Editor seja executado em versões sincronizadas com a Microsoft Store, prevenindo inconsistências de dados no banco de dados comunitário através de verificação no boot e guarda na publicação.

## Requirements
### Requirement: Verificação de Atualização na Microsoft Store no Boot
O sistema DEVE (SHALL) verificar atualizações na Microsoft Store durante a inicialização (`TelaDeAbertura`) fora da UI thread, restringindo a consulta a pacotes MSIX assinados pela Store (`PackageSignatureKind.STORE`), aguardando a `IAsyncOperation` com timeout e classificando updates via `mandatory`.

#### Scenario: Atualização disponível na Loja na inicialização
- **WHEN** o aplicativo é iniciado em pacote MSIX assinado pela Microsoft Store e existe uma versão mais recente na Microsoft Store
- **THEN** o sistema aguarda a conclusão da `IAsyncOperation` de `GetAppAndOptionalStorePackageUpdatesAsync`
- **AND** classifica a atualização como obrigatória quando qualquer pacote retornado tiver `mandatory == True`, ou como disponível caso contrário
- **AND** exibe aviso na tela de abertura informando sobre a atualização e oferece opção para disparar a atualização na Microsoft Store antes de abrir o editor.

#### Scenario: Execução em ambiente de desenvolvimento local
- **WHEN** o aplicativo é executado diretamente via Python (sem identidade de pacote MSIX)
- **THEN** o sistema ignora a checagem da Microsoft Store graciosamente retornando `NAO_APLICAVEL` e prossegue com a inicialização normal.

#### Scenario: Execução em pacote MSIX do canal Beta (AppInstaller)
- **WHEN** o aplicativo é executado em pacote MSIX sideloaded assinado como `DEVELOPER` (canal Beta gerenciado pelo Windows App Installer)
- **THEN** o sistema identifica que `Package.current.signature_kind` não corresponde à Microsoft Store (`PackageSignatureKind.STORE`)
- **AND** retorna `NAO_APLICAVEL` sem consultar `StoreContext` e sem reportar erro ao Sentry.

### Requirement: Bloqueio de Publicação por Versão Desatualizada
O sistema DEVE (SHALL) validar a versão do editor junto ao canal da plataforma antes de permitir a publicação de alterações no banco de dados, executando a consulta em thread de background (`QThread`) para preservar a responsividade da interface gráfica enquanto segura o prosseguimento da publicação até receber a resposta.

#### Scenario: Usuário tenta publicar com versão defasada
- **WHEN** o usuário clica em "Publicar" e a verificação em background detecta que uma versão mais recente está disponível na loja da plataforma
- **THEN** o sistema cancela a publicação sem congelar a janela principal durante a consulta
- **AND** exibe diálogo explicativo direcionando o usuário para atualizar o aplicativo.

#### Scenario: Usuário publica sem atualização pendente ou em erro de rede transitório
- **WHEN** o usuário clica em "Publicar" e a verificação em background retorna `SEM_ATUALIZACAO`, `NAO_APLICAVEL` ou `ERRO_CHECAGEM`
- **THEN** o sistema libera automaticamente o prosseguimento normal da validação de salvamento, compilação e envio da Pull Request.

### Requirement: Acionamento da Interface de Atualização da Loja (Estratégia Híbrida)
O sistema DEVE (SHALL) permitir ao usuário acionar a atualização oficial da Microsoft Store na thread de interface, priorizando a interface in-app WinRT vinculada ao `HWND` da janela ativa via `IInitializeWithWindow` com acompanhamento assíncrono não-bloqueante da `IAsyncOperationWithProgress`, e recorrendo ao deep link como fallback com observabilidade obrigatória no Sentry em caso de falha operacional.

#### Scenario: Atualização in-app bem-sucedida
- **WHEN** o usuário clica em "Atualizar" com uma janela ativa possuindo `HWND` válido e a API WinRT está acessível
- **THEN** o sistema inicializa o `StoreContext` com `initialize_with_window(contexto, hwnd)`
- **AND** aciona `request_download_and_install_store_package_updates_async(pacotes)` sem bloquear o event loop Qt, retendo referência forte à operação até sua conclusão
- **AND** exibe a interface modal nativa do Windows com progresso do download sobreposta ao app.

#### Scenario: Usuário cancela o diálogo in-app da Microsoft Store
- **WHEN** o usuário cancela voluntariamente a instalação no diálogo modal nativo da Microsoft Store (`StorePackageUpdateState.CANCELED` ou `AsyncStatus.CANCELED`)
- **THEN** o sistema libera a referência da operação ativa e mantém o aplicativo aberto sem acionar fallback nem reportar erro fatal ao Sentry.

#### Scenario: Fallback para deep link da Loja
- **WHEN** a chamada in-app da API WinRT falha (exceção síncrona, erro assíncrono no término da operação ou ausência de `HWND` válido)
- **THEN** o sistema reporta a falha operacional ao Sentry
- **AND** abre a página do aplicativo na Microsoft Store via `ms-windows-store://pdp/?ProductId=...` e encerra a aplicação de forma limpa para permitir que a Loja conclua a instalação sem lock de arquivo.

### Requirement: Identificador Canônico de Produto da Microsoft Store
O serviço de integração com a loja (`ServicoLoja`) DEVE (SHALL) utilizar o identificador oficial do produto `9N6CQNH78WN8` como valor canônico padrão para consultas de atualização e geração de URIs de redirecionamento.

#### Scenario: Redirecionamento por deep link sem identificador customizado
- **WHEN** o método de abertura de página na loja (`abrir_pagina_na_loja`) for acionado sem argumento explícito de produto
- **THEN** o sistema constrói a URI utilizando o protocolo `ms-windows-store://pdp/?ProductId=9N6CQNH78WN8`
- **AND** comanda a abertura da página do Editor Aresta na Microsoft Store
