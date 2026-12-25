# Design

## Context

Consulte `proposal.md` para a motivação completa (`#172` / Sentry `ARESTA-EDITOR-1P`).
Atualmente, três falhas arquiteturais e de empacotamento se combinam no fluxo de atualização do Editor Aresta no Windows:

1. **PyWinRT 3.2.1 e namespaces PEP 420 no PyInstaller:** cada pacote `winrt-Windows.*` declara apenas `winrt-runtime` como dependência transitiva; os módulos de retorno assíncrono (`winrt.windows.foundation` e `winrt.windows.foundation.collections`) são importados dinamicamente em C++ pelo `.pyd` de `winrt-Windows.Services.Store`. Além disso, `winrt/windows/` não possui `__init__.py` (namespace package PEP 420), fazendo com que `PyInstaller.utils.hooks.collect_all("winrt")` não desça nos subpacotes `winrt.windows.*`.
2. **Contrato real do WinRT em `ServicoLoja`:** os stubs reais (`_winrt_windows_services_store.pyi` e `_winrt_windows_applicationmodel.pyi`) confirmam que `StoreContext` expõe apenas métodos `*_async` retornando `IAsyncOperation` / `IAsyncOperationWithProgress`, que `StorePackageUpdate` expõe `.mandatory` (não `.is_mandatory`), que `Package.current.signature_kind` distingue pacotes da Store (`PackageSignatureKind.STORE`) de pacotes Beta sideloaded (`DEVELOPER`), e que `request_download_and_install_store_package_updates_async` exige `winrt.runtime.interop.initialize_with_window(contexto, hwnd)` na UI thread STA sem bloquear o event loop do Qt.
3. **Guarda síncrona no `PublishController` e testes acoplados a `MagicMock`:** `PublishController.iniciar_publicacao()` chama `verificar_atualizacoes_disponiveis()` na UI thread (violando o Princípio IX), `servico_loja_test.py` usa `MagicMock`/`patch` (violando os Princípios V e VII) mascarando o contrato real, e `_validar_dependencias_internas_smoke()` não checa os módulos WinRT.

## Goals / Non-Goals

**Goals:**
- Garantir que o pacote PyInstaller/MSIX no Windows contenha todos os módulos e binários PyWinRT exigidos e que o smoke test pós-build valide sua presença antes de empacotar MSIX.
- Corrigir 100% do contrato WinRT em `ServicoLoja` (detecção `PackageSignatureKind.STORE`, espera assíncrona com timeout, `mandatory`, `IInitializeWithWindow`, acompanhamento não-bloqueante de `IAsyncOperationWithProgress` com fallback + Sentry).
- Eliminar bloqueio da UI thread na guarda de publicação (`PublishController.iniciar_publicacao()`), mantendo o bloqueio lógico da publicação até a checagem concluir.
- Substituir `MagicMock`/`patch` em `servico_loja_test.py` por biblioteca `test-only` de Fakes determinísticos espelhada e testada (`servico_loja_fake.py` + `servico_loja_fake_test.py`) com 100% de cobertura.

**Non-Goals:**
- Alterar o comportamento do boot (`TarefaInicializacao`), que já executa `verificar_atualizacoes_disponiveis()` em `QThread` e impede o término do carregamento quando há atualização.
- Alterar o fluxo de atualização do canal Beta Windows (gerenciado pelo `.appinstaller`) ou das plataformas Linux/macOS (exceto adicionar a implementação no-op/verificação correspondente do método `validar_dependencias_nativas()` no contrato `AdaptadorPlataforma`).
- Modificar a infraestrutura do `aresta-alertas-worker` (tratada em mudança dedicada no repositório `aresta_backend`).

## Decisions

### 1. Coleta explícita dos subpacotes folha PEP 420 no `EditorAresta.spec`
- **Decisão:** Em `editor/EditorAresta.spec`, no bloco `elif sys.platform.startswith("win"):`, adicionar a `pacotes_para_coletar` o pacote base `"winrt"` (traz `msvcp140.dll`, `winrt.runtime`, `winrt.system`) **e** os quatro pacotes folha `"winrt.windows.applicationmodel"`, `"winrt.windows.services.store"`, `"winrt.windows.foundation"` e `"winrt.windows.foundation.collections"`, além de `"winrt.runtime.interop"` em `hiddenimports`.
- **Racional:** Empiricamente validado com o PyInstaller do `.venv`: `collect_all("winrt")` sozinho para em `winrt/windows/` (PEP 420) e não adiciona os submódulos folha a `hiddenimports`. Coletar os pacotes folha via `+=` em bloco condicional preserva `editor/build_test.py` no Linux/macOS (que inspeciona `ast.Assign` incondicional) e permite adicionar validação dedicada para `sys.platform == "win32"`.
- **Alternativas consideradas:** Usar apenas `collect_all("winrt")` (insuficiente por PEP 420) ou hook externo em pasta dedicada (complexidade desnecessária).

### 2. Validação de dependências nativas via fachada `editor.plataforma` no Smoke Test
- **Decisão:** Adicionar `validar_dependencias_nativas() -> list[str]` ao protocolo `AdaptadorPlataforma` (e à fachada `editor.plataforma`), implementado no `AdaptadorWindows` importando os 5 módulos PyWinRT (`winrt.windows.applicationmodel`, `winrt.windows.services.store`, `winrt.windows.foundation`, `winrt.windows.foundation.collections`, `winrt.runtime.interop`) e retornando seus nomes; no Linux/macOS/fallback retorna `[]`. `_validar_dependencias_internas_smoke()` em `editor/main.py` invoca `validar_dependencias_nativas()` sem importar `winrt` nem consultar `sys.platform`.
- **Racional:** Mantém 100% de aderência ao teste de fronteiras AST (`tests/fronteiras_plataforma_test.py`) e assegura que o smoke test Windows falhe imediatamente no CI se qualquer binding WinRT ficar de fora do bundle.

### 3. Espera determinística de `IAsyncOperation` com callback `.completed` + `threading.Event`
- **Decisão:** Em `ServicoLoja.verificar_atualizacoes_disponiveis()`, aguardar a `IAsyncOperation` retornada por `get_app_and_optional_store_package_updates_async()` registrando um callback em `operacao.completed` que sinaliza um `threading.Event` com `timeout` configurável (padrão `10.0s`), verificando `status` e lendo `operacao.get_results()`.
- **Racional:** Diferente de `asyncio.run()`, a espera via `.completed` + `threading.Event` funciona mesmo se a thread chamadora já possuir um loop `asyncio` ativo, evita criar e destruir um event loop a cada chamada e respeita nativamente o callback de threadpool MTA do WinRT.
- **Alternativas consideradas:** `asyncio.run(asyncio.wait_for(...))` (quebra com `RuntimeError` se chamado sob um loop ativo e acrescenta sobrecarga desnecessária de criação de loop).

### 4. Instalação in-app não-bloqueante com `IInitializeWithWindow` e callback despachado à thread Qt
- **Decisão:** Em `ServicoLoja.solicitar_instalacao_atualizacao(resultado, parent_hwnd)`:
  1. Se `pacotes` não foram fornecidos em `resultado`, consultar `verificar_atualizacoes_disponiveis()` antes.
  2. Resolver `hwnd`: usar `parent_hwnd` se inteiro positivo; caso contrário consultar a janela Qt ativa (`QApplication.activeWindow().winId()` ou primeira `topLevelWidgets()` visível) via fronteira injetável (`provedor_ui`).
  3. Se não houver `hwnd` válido ou não houver `pacotes`, reportar ao Sentry (quando houver `pacotes` mas sem `hwnd`) e acionar fallback `abrir_pagina_na_loja()`.
  4. Associar `contexto` ao `hwnd` com `provedor_winrt.inicializar_com_janela(contexto, hwnd)` (`winrt.runtime.interop.initialize_with_window`), disparar `operacao = contexto.request_download_and_install_store_package_updates_async(pacotes)` na UI thread e guardar referência forte em `self._operacao_instalacao_ativa = operacao`.
  5. Registrar `operacao.completed` para despachar o tratamento de conclusão para a thread principal Qt (`despachar_ui`, usando `QTimer.singleShot(0, ...)` em produção ou despacho síncrono determinístico em testes):
     - Libera `self._operacao_instalacao_ativa`.
     - Se `status == CANCELED` ou `overall_state == CANCELED`: não faz fallback nem encerra o app.
     - Se `status == COMPLETED` e `overall_state == COMPLETED`: conclui normalmente.
     - Em qualquer outro estado de erro (`ERROR`, `OTHER_ERROR`, `ERROR_LOW_BATTERY`, `ERROR_WI_FI_RECOMMENDED`, `ERROR_WI_FI_REQUIRED` ou exceção ao chamar `get_results()`): reporta ao Sentry com `reportar_erro(...)` e executa fallback `abrir_pagina_na_loja()`.
- **Racional:** Cumpre a exigência COM/Win32 STA da Microsoft Store (diálogo modal ancorado ao `HWND` sem congelar a bomba de mensagens do Qt), evita destruição prematura pelo GC do Python e assegura observabilidade completa no Sentry (Princípio VIII).

### 5. Fronteira `ProvedorWinrtLoja` + `ProvedorUiLoja` e Fakes determinísticos sem mock
- **Decisão:** Desacoplar `ServicoLoja` de `winrt.*` e `QDesktopServices`/`QApplication` por meio de dois protocolos simples (`ProvedorWinrtLoja` e `ProvedorUiLoja`) com implementações padrão de produção e Fakes em `editor/plataforma/windows/servico_loja_fake.py` (com seu teste `servico_loja_fake_test.py`).
- **Racional:** Espelha o padrão já estabelecido em `editor/plataforma/windows/integracao.py` (`ProvedorApiWin32` / `ApiWin32Fake`), elimina 100% de `MagicMock` e `@patch` de `servico_loja_test.py` e garante 100% de cobertura comportamental.

### 6. Guarda assíncrona no `PublishController` via `TarefaVerificacaoAtualizacao(QThread)`
- **Decisão:** Em `PublishController.iniciar_publicacao()`, disparar `TarefaVerificacaoAtualizacao(QThread)` usando o mesmo ciclo de vida já existente (`_worker_verificacao_atualizacao` incluído em `_tem_worker_ativo()`, `_desanexar_worker()`, `_conectar_limpeza_worker()`, `QProgressDialog` "Verificando atualizações..."). Ao receber o sinal `concluido(ResultadoAtualizacao)` na UI thread, aplicar exatamente a lógica existente: exibir aviso e chamar `solicitar_instalacao_atualizacao(resultado)` se `tem_atualizacao`, ou prosseguir com validação de histórico/salvamento/compilação caso contrário.
- **Racional:** Mantém o bloqueio estrito contra publicação desatualizada e preserva o orçamento de ~8ms na UI thread em Windows, Linux e macOS (Princípio IX). Para `preparar_publicacao_programatica()` (invocado pelo servidor MCP), a chamada já é orquestrada fora de interação direta do usuário e permanece compatível com o contrato programático síncrono do MCP.

## Risks / Trade-offs

- **[Sem ambiente Store real no CI para testar o modal WinRT ponta a ponta]** → Mitigação: o smoke test pós-build garante a presença dos 5 módulos `winrt` no executável empacotado, os Fakes determinísticos cobrem 100% dos estados reais de `IAsyncOperation` / `StorePackageUpdateState` / `IInitializeWithWindow`, e qualquer erro inesperado no diálogo modal em produção aciona automaticamente o fallback para `ms-windows-store://` + reporte ao Sentry.
- **[Testes existentes em `publish_controller_test.py` chamavam `iniciar_publicacao()` assumindo término síncrono]** → Mitigação: atualizar os testes de `publish_controller_test.py` afetados para aguardar o processamento dos sinais/worker Qt (via `qtbot` / `QCoreApplication.processEvents` em testes) e validar o comportamento assíncrono real sem congelamento.
- **[Dependência de `uv lock` alterando hashes apenas para `win32`]** → Mitigação: executar `uv lock` localmente no Windows preservando marcadores `sys_platform == 'win32'` e validar com `uv export --frozen --only-group editor` e `pytest editor/build_test.py`.
