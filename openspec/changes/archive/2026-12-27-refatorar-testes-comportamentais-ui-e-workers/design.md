# Design: Refatorar Testes Comportamentais de UI, Workers e Utilitários (Onda 3)

## Contexto

Com o funil `editor/views/dialogos_sistema.py` (`ProvedorDialogosSistemaFake`), os Fakes de plataforma/HTTP/R2/sessão/submissão e os helpers de `QApplication`/`tmp_path` já maduros nas Ondas 0–2, restam exatamente 24 arquivos de teste contendo `unittest.mock` (699 ocorrências) ou `monkeypatch` de mutação (113 ocorrências).

## Decisões Arquiteturais

1. **Injeção opcional keyword-only em fronteiras externas (sem poluir API pública):**
   - Sempre que um teste usava `patch` ou `monkeypatch.setattr` para injetar uma falha de I/O, função de sistema operacional, fábrica de worker/diálogo ou relógio/provedor, a função ou construtor de produção recebe um parâmetro opcional keyword-only com o valor real como default (100% retrocompatível com produção e demais testes).
   - É estritamente proibido importar módulos `*_fake.py` em código de produção; protocolos mínimos vivem no módulo de produção (com docstrings + `...` em linha própria para 100% de cobertura branch).

2. **Testes comportamentais com widgets e modelos reais:**
   - Em `widget_editor_dados_test.py`, `widget_editor_mapas_test.py`, `area_principal_test.py` e `publish_controller_test.py`, substituir `MagicMock` de `CroquiModel`, `QUndoStack`, `ExperimentalWorkspace`, `LocalRepoWorkspace`, `QMessageBox` e `QFileDialog` pelas instâncias reais (`CroquiModel(croqui_pb2.Croqui(...))`, `QUndoStack()`, `tmp_path`, `usar_dialogos_sistema_fake()`, `AdaptadorPlataformaFake`, `GerenciadorSessaoFake`, `ServicoSubmissaoFake`).
   - Para `tests/conftest_teardown_test.py`, exercitar o teardown real do `conftest.py` usando objetos reais de `QWidget`, `QThread`, `QTimer` e subclasse leve local de teste em vez de `MagicMock`.

3. **Elevação de proibição de mocks e monkeypatch para tolerância zero:**
   - Após zerar os 24 arquivos, `tests/governanca_testes.py` passa a tratar `unittest_mock` e `monkeypatch_mutacao` como violações absolutas bloqueantes (sem consultar o baseline), deixando em `tests/baseline_governanca_testes.json` apenas as dívidas restantes de `chamadas_privadas`, `pragma_no_cover` e `except_silencioso_fora_editor` (alvo da Onda 4).
   - `"pytest-mock"` é removido de `pyproject.toml` e `uv.lock`.

4. **Jornada E2E, Robô Caótico e Smoke Test (Princípio V):**
   - Refatoração interna de suíte de testes e injeções opcionais sem mudança de fluxos de produto ou novos artefatos compilados; portanto alterações adicionais no Robô Caótico e em `smoke_test_pacote.py` são `N/A` nesta Onda (ambos preservados e revalidados intactos).

## Riscos e Mitigações

- **Regressão de cobertura em monolitos Qt grandes (`area_principal.py`, `widget_editor_dados.py`, `widget_editor_mapas.py`, `publish_controller.py`, `worker.py`):** cada frente mede cobertura linha+branch antes e depois nos módulos que toca, garantindo `missing_lines <= baseline` e `missing_branches <= baseline` em 100% dos arquivos.
- **Vazamento de `QThread` ou modais Qt sob `-n auto`:** todo diálogo modal real aberto em teste é fechado deterministamente (via `usar_dialogos_sistema_fake()` ou `QTimer` controlado + `finally: encerrar()`/`wait()`).
