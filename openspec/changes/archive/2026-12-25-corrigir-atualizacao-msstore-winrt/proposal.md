# Proposal

## Why

Em produção no Windows (pacote MSIX da Microsoft Store, release `aresta-editor@0.7.1`, issue `#172` / Sentry `ARESTA-EDITOR-1P`), a verificação de atualizações do Editor Aresta falha imediatamente com `ModuleNotFoundError: No module named 'winrt.windows.foundation'`. O defeito existia silenciosamente desde a criação de `ServicoLoja` e só ficou visível após a universalização da observabilidade no Sentry (`c2d5fe6d`); além da ausência das dependências e da coleta PyInstaller para subpacotes PEP 420 do PyWinRT, a inspeção dos stubs reais do PyWinRT 3.2.1 revelou que a consulta assíncrona (`IAsyncOperation`), a leitura de obrigatoriedade (`mandatory`), a associação de janela (`IInitializeWithWindow`) na instalação in-app, o isolamento do canal Beta (AppInstaller) e a guarda síncrona na UI thread do `PublishController` também estavam quebrados ou desconformes aos Princípios de Engenharia Aresta.

**Governança PEA (Dispensa Técnica):** Esta mudança é dispensada de `PEA-NNNN` conforme o Princípio XI do `AGENTS.md`, pois trata-se exclusivamente de correção de bug de produção (`#172` / `ARESTA-EDITOR-1P`) e conformidade técnica de empacotamento, testes e responsividade sem alterar o escopo de produto aprovado na especificação `publish-version-guard`.

## What Changes

- **Dependências e Empacotamento Windows (PyWinRT + PyInstaller + Smoke Test):**
  - Adicionar `winrt-Windows.Foundation` e `winrt-Windows.Foundation.Collections` (`sys_platform == 'win32'`) ao grupo `editor` em `pyproject.toml` e atualizar `uv.lock`.
  - Coletar explicitamente no bloco Windows de `editor/EditorAresta.spec` o namespace `winrt` e os pacotes folha PEP 420 (`winrt.windows.applicationmodel`, `winrt.windows.services.store`, `winrt.windows.foundation`, `winrt.windows.foundation.collections`) além de `winrt.runtime.interop`.
  - Expor validação de dependências nativas via fachada `editor.plataforma` (`validar_dependencias_nativas()`) e executá-la em `_validar_dependencias_internas_smoke()` no smoke test pós-build para detectar ausências de bindings WinRT no CI antes de empacotar MSIX.
- **Correção do Contrato Real WinRT e Estratégia Híbrida In-App em `ServicoLoja`:**
  - Restringir a consulta à Microsoft Store apenas a pacotes MSIX assinados pela Store (`PackageSignatureKind.STORE`), retornando `NAO_APLICAVEL` fora da Store (incluindo desenvolvimento local e canal Beta sideloaded via `.appinstaller`).
  - Remover chamadas fictícias síncronas inexistentes no PyWinRT e aguardar corretamente a `IAsyncOperation` de `get_app_and_optional_store_package_updates_async()` com timeout explícito.
  - Corrigir a leitura de obrigatoriedade da atualização de `is_mandatory` para `mandatory` (propriedade real de `StorePackageUpdate`).
  - Corrigir a instalação in-app (`solicitar_instalacao_atualizacao`): resolver o `HWND` da janela Qt ativa (ou `parent_hwnd` informado), associar o `StoreContext` via `winrt.runtime.interop.initialize_with_window(contexto, hwnd)` na UI thread, disparar `request_download_and_install_store_package_updates_async(pacotes)` de forma não-bloqueante retendo referência forte à `IAsyncOperationWithProgress` e reagir ao término no callback `.completed` na thread Qt; em falha ou ausência de `HWND`, reportar explicitamente ao Sentry e executar o fallback `abrir_pagina_na_loja()`, preservando o aplicativo aberto caso o usuário cancele (`CANCELED`).
  - Refatorar `ServicoLoja` com injeção de fronteira tipada (`ProvedorWinrtLoja`) e reescrever `editor/plataforma/windows/servico_loja_test.py` com biblioteca de Fakes determinísticos testada (`*_fake.py` + `*_fake_test.py`), eliminando 100% de `MagicMock`/`patch` (Princípios III, IV, V e VII).
- **Responsividade na Guarda de Publicação (`PublishController`):**
  - Mover a consulta de `servico_loja.verificar_atualizacoes_disponiveis()` em `PublishController.iniciar_publicacao()` para um `QThread` dedicado (`TarefaVerificacaoAtualizacao`), preservando o bloqueio de publicação caso haja atualização sem travar a UI thread Qt (Princípio IX). A verificação no boot (`TarefaInicializacao`) permanece em `QThread` bloqueando a abertura do editor até concluir.

## Capabilities

### New Capabilities

*(Nenhuma nova capacidade de produto; apenas correção e endurecimento de capacidades existentes.)*

### Modified Capabilities

- `publish-version-guard`: Refinar os requisitos de detecção de pacote da Microsoft Store (`PackageSignatureKind.STORE` excluindo canal Beta AppInstaller), consumo assíncrono real via WinRT (`IAsyncOperation` e `StorePackageUpdate.mandatory`), instalação in-app não-bloqueante com `IInitializeWithWindow`, observabilidade obrigatória no Sentry em acionamento de fallback e execução não-bloqueante da guarda de publicação fora da UI thread Qt.
- `otimizacao-build-editor`: Exigir o empacotamento completo dos subpacotes PEP 420 do PyWinRT no Windows (`winrt-Windows.Foundation`, `winrt-Windows.Foundation.Collections`, `winrt-Windows.ApplicationModel`, `winrt-Windows.Services.Store` e `winrt.runtime.interop`) e sua verificação automatizada no build test e no smoke test pós-build.

## Impact

- **Dependências:** `pyproject.toml`, `uv.lock`.
- **Build e CI:** `editor/EditorAresta.spec`, `editor/build_test.py`, `editor/main.py` (`_validar_dependencias_internas_smoke`), `editor/main_test.py`.
- **Plataforma e Loja Windows:** `editor/plataforma/contrato.py`, `editor/plataforma/__init__.py`, `editor/plataforma/adaptador_plataforma_fake.py`, `editor/plataforma/linux/integracao.py`, `editor/plataforma/macos/integracao.py`, `editor/plataforma/windows/integracao.py`, `editor/plataforma/windows/servico_loja.py`, `editor/plataforma/windows/servico_loja_fake.py` (novo + `_test.py`) e respectivos `*_test.py`.
- **Controlador de Publicação:** `editor/controllers/publish_controller.py`, `editor/controllers/publish_controller_test.py`.
