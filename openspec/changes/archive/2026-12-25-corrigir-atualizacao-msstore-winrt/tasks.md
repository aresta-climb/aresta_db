# Tasks

## 1. Dependências PyWinRT, Empacotamento PyInstaller e Smoke Test

- [x] 1.1 Adicionar `winrt-Windows.Foundation` e `winrt-Windows.Foundation.Collections` (`sys_platform == 'win32'`) ao grupo `editor` em `pyproject.toml`, executar `uv lock` e `uv sync --frozen`, verificando importação real dos módulos no `.venv` Windows
- [x] 1.2 Atualizar `editor/EditorAresta.spec` no bloco condicional `elif sys.platform.startswith("win"):` para coletar explicitamente `winrt`, `winrt.windows.applicationmodel`, `winrt.windows.services.store`, `winrt.windows.foundation`, `winrt.windows.foundation.collections` e incluir `winrt.runtime.interop` em `hiddenimports`, adicionando validação condicional para Windows em `editor/build_test.py` e verificando `uv run pytest editor/build_test.py` com 100% de cobertura
- [x] 1.3 Adicionar `validar_dependencias_nativas() -> list[str]` ao contrato `AdaptadorPlataforma` (`editor/plataforma/contrato.py`), fachada `editor/plataforma/__init__.py`, `AdaptadorPlataformaFake`, adaptadores Windows/Linux/macOS (e respectivos `*_test.py` com 100% de cobertura) e integrar em `_validar_dependencias_internas_smoke()` em `editor/main.py` verificando `uv run pytest editor/plataforma/ editor/main_test.py tests/fronteiras_plataforma_test.py`

## 2. Contrato WinRT Real em `ServicoLoja` e Fakes Determinísticos (TDD)

- [x] 2.1 Criar a biblioteca `test-only` de Fakes determinísticos `editor/plataforma/windows/servico_loja_fake.py` e seu teste espelhado `editor/plataforma/windows/servico_loja_fake_test.py` simulando `Package`, `PackageSignatureKind`, `StoreContext`, `IAsyncOperation`, `IAsyncOperationWithProgress`, `StorePackageUpdate.mandatory`, `initialize_with_window` e `ProvedorUiLoja`, verificando 100% de cobertura em `uv run pytest editor/plataforma/windows/servico_loja_fake_test.py`
- [x] 2.2 Reescrever `editor/plataforma/windows/servico_loja_test.py` (TDD Red sem `MagicMock`/`patch`) cobrindo detecção `PackageSignatureKind.STORE` (excluindo dev e Beta `DEVELOPER`), espera assíncrona com timeout de `IAsyncOperation`, leitura de `mandatory`, instalação in-app com `initialize_with_window` + retenção de referência + callback `.completed` na UI thread (`COMPLETED`, `CANCELED`, erros assíncronos e ausência de `HWND`), fallback para `ms-windows-store://` com reporte ao Sentry e `AdaptadorWindows`
- [x] 2.3 Refatorar `editor/plataforma/windows/servico_loja.py` (TDD Green) injetando `ProvedorWinrtLoja` e `ProvedorUiLoja` e implementando o contrato real WinRT + observabilidade Sentry até atingir 100% de cobertura em `uv run pytest editor/plataforma/windows/`

## 3. Guarda Assíncrona de Publicação (`PublishController`)

- [x] 3.1 Atualizar os testes de guarda de atualização em `editor/controllers/publish_controller_test.py` (TDD Red) para validar a execução em `QThread` fora da UI thread (bloqueio quando há atualização, cancelamento pelo usuário, prosseguimento sem atualização ou em erro de rede e proteção contra reentrância)
- [x] 3.2 Implementar `TarefaVerificacaoAtualizacao(QThread)` em `editor/controllers/publish_controller.py` (TDD Green) integrada ao ciclo de vida `_tem_worker_ativo()` / `_desanexar_worker()` / `_conectar_limpeza_worker()` e validar `uv run pytest editor/controllers/publish_controller_test.py` com 100% de cobertura nos trechos alterados

## 4. Validação Integrada do Repositório `aresta_db`

- [x] 4.1 Executar `uv run ruff check`, `uv run ruff format --check`, `uv run mypy editor/plataforma editor/controllers/publish_controller.py editor/main.py editor/build.py` e a suíte de testes relevante (incluindo `tests/fronteiras_plataforma_test.py`, `editor/build_test.py`, `editor/plataforma/`, `editor/controllers/publish_controller_test.py`, `editor/core/worker_test.py` e `editor/main_test.py`), garantindo zero falhas e 100% de cobertura nos módulos alterados

## Workflow follow-up

- Sincronizar os delta specs e arquivar a mudança `corrigir-atualizacao-msstore-winrt` com `openspec-archive-change`.
- Commitar, fazer push da branch `fix/atualizacao-msstore-winrt`, abrir PR referenciando `#172`, aguardar CI verde e realizar merge.
