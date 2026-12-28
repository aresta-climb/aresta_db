## ADDED Requirements

### Requirement: Proibição Absoluta de unittest.mock, pytest-mock e Monkeypatch de Mutação
O guardião AST em `tests/governanca_testes.py` SHALL proibir de forma absoluta (tolerância zero, sem exceções em arquivo de baseline) qualquer uso de `unittest.mock` (`Mock`, `MagicMock`, `AsyncMock`, `patch`, `create_autospec`, etc.), `pytest-mock` (`mocker`) e mutações via `monkeypatch.setattr`, `monkeypatch.delattr`, `monkeypatch.setitem` ou `monkeypatch.delitem` em toda a base Python (mantendo permitidos apenas `monkeypatch.setenv`, `monkeypatch.delenv` e `monkeypatch.chdir`).

#### Scenario: Introdução de unittest.mock ou mocker em qualquer teste
- **WHEN** qualquer arquivo Python do repositório importar `unittest.mock`, instanciar `Mock`/`MagicMock`/`patch` ou utilizar a fixture `mocker`
- **THEN** o guardião AST em `tests/governanca_testes_test.py` SHALL falhar imediatamente sem permitir cadastro em baseline

#### Scenario: Introdução de monkeypatch.setattr/delattr/setitem/delitem
- **WHEN** qualquer arquivo de teste invocar `monkeypatch.setattr`, `monkeypatch.delattr`, `monkeypatch.setitem` ou `monkeypatch.delitem`
- **THEN** o guardião AST em `tests/governanca_testes_test.py` SHALL falhar imediatamente orientando o uso de injeção de dependência explícita ou Fakes determinísticos (`*_fake.py`)
