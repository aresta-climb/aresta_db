# governanca-testes-e-cobertura Specification

## Purpose

Garante por análise estática (AST) e medição de cobertura linha+branch que a suíte de testes do `aresta_db` cumpra rigorosamente os princípios do `AGENTS.md` (anti-mocking, anti-monkeypatch de atributos/módulos, isolamento de bibliotecas `*_fake.py`, espelhamento 1:1 e 100% de cobertura comportamental), utilizando mecanismo de *ratchet* auto-apertável sobre dívida legada até sua eliminação total.

## Requirements

### Requirement: Guardião AST de Proibições Absolutas da Suíte de Testes
O sistema SHALL validar estaticamente via AST, na execução padrão do Pytest, proibições imediatas sem exceção sobre toda a base Python (exceto o submódulo `aresta_api/`):
1. Nenhum módulo de produção pode importar módulos `*_fake.py` (permitido exclusivamente em `*_test.py`, `*_fake.py`, `tests/`, `conftest.py` e `editor/caos/`).
2. Todo arquivo `.py` de produção e toda biblioteca `*_fake.py` (excluindo `__init__.py`, `conftest.py` e arquivos gerados) MUST possuir um arquivo de teste espelhado `*_test.py` no mesmo diretório.
3. Nenhum arquivo de teste pode utilizar o prefixo legado `test_*.py`.
4. Nenhum módulo empacotado para distribuição do Editor (`editor/build.py` e manifesto Flatpak) pode incluir `editor/caos/` ou `*_fake.py`.

#### Scenario: Importação indevida de biblioteca fake em produção
- **WHEN** um arquivo de produção fora de `*_test.py`, `*_fake.py`, `tests/`, `conftest.py` e `editor/caos/` importar qualquer módulo `*_fake`
- **THEN** o guardião AST SHALL falhar reportando o arquivo, a linha e o módulo importado

#### Scenario: Novo arquivo de produção sem espelho 1:1
- **WHEN** um novo arquivo `.py` de produção ou `*_fake.py` for adicionado sem o correspondente `<nome>_test.py` no mesmo diretório
- **THEN** o guardião AST SHALL falhar indicando exatamente os arquivos descobertos

### Requirement: Ratchet Auto-Apertável para Mocks, Monkeypatch, Chamadas Privadas, Pragma e Except Silencioso
O sistema SHALL manter um arquivo de baseline versionado com as contagens legadas por arquivo para:
1. Ocorrências de `unittest.mock` (`MagicMock`, `Mock`, `AsyncMock`, `NonCallableMock`, `NonCallableMagicMock`, `PropertyMock`, `create_autospec`, `patch`, `patch.object`, `patch.dict`, `patch.multiple`) e `pytest-mock` (`mocker`);
2. Ocorrências de `monkeypatch.setattr`, `monkeypatch.delattr`, `monkeypatch.setitem` e `monkeypatch.delitem` (permanecendo permitidos apenas `monkeypatch.setenv`, `monkeypatch.delenv` e `monkeypatch.chdir` para isolamento de variáveis de ambiente e diretório de trabalho);
3. Chamadas diretas a métodos privados `._*()` em arquivos de teste (exceto `self._*`, `cls._*` e métodos mutadores `_set_*` / mutadores de modelo em `editor/models/*_test.py`);
4. Marcadores `# pragma: no cover` (excluindo blocos já cobertos por `exclude_lines` do `.coveragerc`);
5. Blocos `except` amplos silenciosos fora de `editor/` e `coleta_de_betas/curadoria/`.

#### Scenario: Novo arquivo viola política anti-mocking ou anti-monkeypatch
- **WHEN** qualquer arquivo não listado no baseline introduzir `unittest.mock`, `mocker` ou `monkeypatch.setattr`/`delattr`/`setitem`/`delitem`
- **THEN** o guardião AST SHALL falhar imediatamente exigindo o uso de implementações reais ou Fakes determinísticos (`*_fake.py`)

#### Scenario: Regressão em arquivo legado listado no baseline
- **WHEN** um arquivo legado listado no baseline aumentar sua contagem acima do teto registrado
- **THEN** o guardião AST SHALL falhar reportando o arquivo, a métrica, o teto congelado e o valor atual

#### Scenario: Auto-aperto obrigatório quando a dívida diminui
- **WHEN** uma alteração reduzir a contagem real de qualquer métrica abaixo do teto listado no baseline (ou remover um arquivo listado)
- **THEN** o guardião AST SHALL falhar solicitando a redução do teto (ou remoção da entrada) no baseline na mesma PR, garantindo que o teto nunca afrouxe

### Requirement: Validação de Cobertura Linha e Branch em Modo Ratchet Auto-Apertável
O sistema SHALL medir cobertura de linha e branch (`branch = True`) sobre todos os pacotes de produção e bibliotecas `*_fake.py` (`editor`, `scripts`, `serving`, `coleta_de_betas`, `geoespacial`, `migracoes` e `build.py`), exigindo:
1. **100% de cobertura de linha** para todo arquivo novo e para todos os arquivos não listados no baseline legado de cobertura;
2. Para arquivos listados no baseline legado de cobertura, teto congelado por arquivo de linhas descobertas (`missing_lines <= teto`) e branches descobertos (`missing_branches <= teto`);
3. **Auto-aperto obrigatório de linha**: qualquer melhoria em `missing_lines` (ou remoção do arquivo) MUST atualizar o baseline para baixo na mesma PR, enquanto `missing_branches` mantém teto superior bloqueante (com auto-aperto estrito opcional por flag para evitar falsos positivos por jitter de ±1 branch assíncrono em módulos Qt legados).

#### Scenario: Arquivo novo sem 100% de cobertura de linha
- **WHEN** um arquivo novo possuir uma ou mais linhas descobertas no relatório JSON de cobertura
- **THEN** o validador de cobertura SHALL falhar com código de saída `10` (recusa de validação) listando o arquivo e a quantidade de linhas descobertas

#### Scenario: Arquivo legado piora cobertura ou melhora sem apertar o baseline
- **WHEN** um arquivo legado tiver `missing_lines` ou `missing_branches` acima do teto, ou abaixo do teto sem atualização do baseline
- **THEN** o validador de cobertura SHALL falhar com código de saída `10` informando exatamente os ajustes esperados

### Requirement: Isolamento Determinístico de Estado Global Qt e Recursos SQLite na Suíte de Testes
O ambiente global de testes (`conftest.py`) e os Fakes em memória SHALL isolar estado global da `QApplication` (restaurando folha de estilo e paleta após cada teste) sem depender de `unittest.mock.MagicMock`, bem como garantir fechamento determinístico de todas as conexões `sqlite3.Connection` para execução paralela (`-n 4`) e sequencial (`-n 0`) livre de flakiness e `ResourceWarning`.

#### Scenario: Execução paralela e sequencial sem vazamento de estilo Qt ou conexões SQLite
- **WHEN** a suíte completa de testes for executada com `-n 4` ou `-n 0`
- **THEN** todos os testes SHALL passar de forma determinística sem vazamento de `styleSheet`/`palette` global da `QApplication` e sem `ResourceWarning: unclosed database`

### Requirement: Funil Centralizado e Guarda AST para Diálogos Modais do Sistema Qt
O sistema SHALL centralizar as chamadas de produção a `QFileDialog`, `QColorDialog`, `QInputDialog` e `QDesktopServices.openUrl` em `editor/views/dialogos_sistema.py` (integrado a `dialogos_mensagem.py`), com `ProvedorDialogosSistema` substituível e fake determinístico `editor/views/dialogos_sistema_fake.py`. A guarda AST em `editor/arquitetura_mvc_test.py` MUST bloquear referências diretas a esses diálogos em produção fora de `dialogos_sistema.py`.

#### Scenario: Chamada direta a QFileDialog em módulo de produção do Editor
- **WHEN** um módulo de produção em `editor/` fora de `dialogos_sistema.py` referenciar `QFileDialog`, `QColorDialog`, `QInputDialog` ou `QDesktopServices` diretamente
- **THEN** o teste de arquitetura AST em `editor/arquitetura_mvc_test.py` SHALL falhar indicando o arquivo, a linha e orientando o uso de `editor.views.dialogos_sistema`

#### Scenario: Testes de interface exercitam fluxos com diálogos modais sem patch nem monkeypatch
- **WHEN** um teste de interface instala `ProvedorDialogosSistemaFake` via gerenciador de contexto e enfileira seleções de arquivo, cor, entrada ou confirmações
- **THEN** a view ou controller real SHALL executar todo o fluxo sem abrir janelas nativas bloqueantes e registrar cada interação (avisos, erros, URLs abertas e diálogos acionados) de forma determinística

### Requirement: Proibição Absoluta de unittest.mock, pytest-mock e Monkeypatch de Mutação
O guardião AST em `tests/governanca_testes.py` SHALL proibir de forma absoluta (tolerância zero, sem exceções em arquivo de baseline) qualquer uso de `unittest.mock` (`Mock`, `MagicMock`, `AsyncMock`, `patch`, `create_autospec`, etc.), `pytest-mock` (`mocker`) e mutações via `monkeypatch.setattr`, `monkeypatch.delattr`, `monkeypatch.setitem` ou `monkeypatch.delitem` em toda a base Python (mantendo permitidos apenas `monkeypatch.setenv`, `monkeypatch.delenv` e `monkeypatch.chdir`).

#### Scenario: Introdução de unittest.mock ou mocker em qualquer teste
- **WHEN** qualquer arquivo Python do repositório importar `unittest.mock`, instanciar `Mock`/`MagicMock`/`patch` ou utilizar a fixture `mocker`
- **THEN** o guardião AST em `tests/governanca_testes_test.py` SHALL falhar imediatamente sem permitir cadastro em baseline

#### Scenario: Introdução de monkeypatch.setattr/delattr/setitem/delitem
- **WHEN** qualquer arquivo de teste invocar `monkeypatch.setattr`, `monkeypatch.delattr`, `monkeypatch.setitem` ou `monkeypatch.delitem`
- **THEN** o guardião AST em `tests/governanca_testes_test.py` SHALL falhar imediatamente orientando o uso de injeção de dependência explícita ou Fakes determinísticos (`*_fake.py`)
