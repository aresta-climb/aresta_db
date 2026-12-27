# Tasks

## 1. Espiões Triviais e Módulos Leves do Editor

- [x] 1.1 Eliminar `MagicMock` em `editor/core/temporizador_coalescencia_test.py`, `editor/models/croqui_model_test.py` e `editor/controllers/compilacao_controller_test.py` (usando `CompilacaoLog` real + view registradora via interface pública) e validar com `uv run pytest`.
- [x] 1.2 Injetar resolução opcional de ícone/plataforma em `editor/core/configuracao_canal.py` e eliminar todos os `patch` / `patch.dict` em `editor/core/configuracao_canal_test.py`, validando com `uv run pytest`.

## 2. Scripts e `build.py` sem `unittest.mock` nem `monkeypatch.setattr`

- [x] 2.1 Substituir os 15 `Mock()` em `scripts/visualizar_uso_protobuf_lib_test.py` por descriptors e mensagens Protobuf reais de `croqui_pb2`, e eliminar `monkeypatch.setattr` em `scripts/visualizar_uso_protobuf.py` + `scripts/visualizar_uso_protobuf_test.py`.
- [x] 2.2 Adicionar `argv` / parâmetros explícitos em `scripts/migrar_banco.py`, `scripts/extrair_capas_markdown.py`, `scripts/gerar_deltas_catalogo.py` e `scripts/gerar_placas_qrcodes.py`, eliminando `patch`, `MagicMock` e `monkeypatch.setattr` em seus respectivos `*_test.py`.
- [x] 2.3 Refatorar `scripts/repartir_pdf.py` (aceitando `argv` em `main` e removendo `except Exception: pass` silenciosos) e reescrever `scripts/repartir_pdf_test.py` com PDFs reais (`pymupdf`) e imagens reais (`PIL.Image`) em `tmp_path` sem nenhum `MagicMock` ou `patch`.
- [x] 2.4 Refatorar `build.py` (aceitando `argv`, `executor` e `raiz_dir` opcionais) e reescrever `build_test.py` usando `ExecutorBuildFake` e `tmp_path` sem nenhum `patch` nem `unittest.TestCase`.

## 3. `serving/update_serving.py`, `ClienteR2Fake` e Remoção de `moto`

- [x] 3.1 Estender `serving/cliente_r2_fake.py` com `upload_file` e suporte a `ClientError` (`NoSuchKey` / falhas configuráveis), cobrindo 100% em `serving/cliente_r2_fake_test.py`.
- [x] 3.2 Injetar dependências opcionais em `serving/update_serving.py` (`diretorio_migracoes`, `cliente_s3`, `db_version`, `purger`, `executor_git`, `sincronizador_d1`, `executor_http`), eliminar 100% de `patch`, `MagicMock`, `monkeypatch.setitem` e `moto` em `serving/update_serving_test.py`, e remover `"moto[s3]"` de `pyproject.toml` + `uv.lock`.

## 4. Limpeza de `# pragma: no cover`, Aperto dos Baselines e Validação Integrada

- [x] 4.1 Remover marcadores `# pragma: no cover` desnecessários de `migracoes/0002_centralizar_map_references.py`, apertar `tests/baseline_governanca_testes.json` e `tests/baseline_cobertura.json`, e validar `ruff check .`, `ruff format --check .`, `tests/tipagem_estatica_test.py`, `tests/governanca_testes_test.py` e suíte completa com `--cov --cov-branch` + `tests/validador_cobertura.py`.

## Workflow follow-up

- Arquivar `eliminar-mocks-scripts-serving-e-triviais`, commitar com DCO (`git commit -s`), enviar branch `refactor/onda-1-eliminar-mocks-scripts-serving` e abrir PR 2 empilhada sobre a Onda 0.
