## ADDED Requirements

### Requirement: Empacotamento e verificação de bindings PyWinRT no Windows
O pipeline de build e o smoke test pós-build no Windows DEVEM (SHALL) empacotar e validar integralmente os bindings PyWinRT exigidos pela Microsoft Store (incluindo os pacotes folha PEP 420 sob `winrt.windows` e `winrt.runtime.interop`) antes da geração do pacote MSIX.

#### Scenario: Coleta explícita de subpacotes PEP 420 do PyWinRT no Windows
- **WHEN** o empacotamento PyInstaller (`editor/EditorAresta.spec`) for executado no Windows
- **THEN** o spec coleta o namespace base `winrt` e explicitamente os pacotes folha `winrt.windows.applicationmodel`, `winrt.windows.services.store`, `winrt.windows.foundation` e `winrt.windows.foundation.collections`, além de `winrt.runtime.interop`
- **AND** os testes de build em `editor/build_test.py` validam no Windows que todos os módulos `winrt` declarados no spec estão instalados e importáveis sem quebrar a execução dos testes no Linux e macOS.

#### Scenario: Smoke test pós-build valida bindings WinRT no executável Windows
- **WHEN** o smoke test pós-build (`--smoke-test`) validar as dependências internas do executável empacotado no Windows
- **THEN** a validação delega à fachada `editor.plataforma` (preservando o isolamento de fronteiras AST) a importação de `winrt.windows.applicationmodel`, `winrt.windows.services.store`, `winrt.windows.foundation`, `winrt.windows.foundation.collections` e `winrt.runtime.interop`
- **AND** falha imediatamente o pipeline de release caso qualquer um desses módulos esteja ausente do pacote gerado.
