# Proposal

## Why

Após travar a entrada de novas violações na Onda 0 (`#212`), o maior ganho imediato de eliminação de dívida está nos arquivos com espiões triviais (`MagicMock` usado apenas como contador de sinal/callback), em `scripts/`, em `build.py`/`build_test.py` e em `serving/update_serving_test.py` (o único consumidor restante da biblioteca `moto` no repositório). Eliminar esses 11+ arquivos reduz drasticamente o baseline de governança, remove o acoplamento a `moto` e elimina marcadores `# pragma: no cover` artificiais em `migracoes/0002_centralizar_map_references.py`.

> **Governança PEA:** **Dispensa explícita de PEA** conforme Princípio XI do `AGENTS.md` — refatoração técnica interna de testes e injeção de dependências de fronteira sem alteração de produto nem de contratos `aresta_api`.

## What Changes

- **Espiões triviais e módulos leves do Editor (4 arquivos zerados):**
  - `editor/core/temporizador_coalescencia_test.py`: substitui `MagicMock` por callbacks registradores puros.
  - `editor/models/croqui_model_test.py`: substitui os 9 `MagicMock` de sinais Qt por coletores de eventos em lista.
  - `editor/controllers/compilacao_controller_test.py`: substitui `MagicMock` por `CompilacaoLog` real + view registradora tipada, testando exclusivamente pela interface pública `processar_resultado`.
  - `editor/core/configuracao_canal.py` + `editor/core/configuracao_canal_test.py`: injeta `resolvedor_icone` / `plataforma` opcional e usa `monkeypatch.setenv`/`delenv`, eliminando todos os `patch` e `patch.dict`.
- **`scripts/` e `build.py` sem `unittest.mock` nem `monkeypatch.setattr` (7+ arquivos zerados):**
  - `scripts/visualizar_uso_protobuf_lib_test.py`: substitui os 15 `Mock()` por descriptors e mensagens Protobuf reais de `aresta_api.proto.generated.croqui_pb2`.
  - `scripts/migrar_banco.py` + `scripts/migrar_banco_test.py`: aceita `argv` explícito em `main(argv=...)`, eliminando todos os `patch("sys.argv")`.
  - `scripts/extrair_capas_markdown.py` + `scripts/extrair_capas_markdown_test.py`: aceita `argv` e `diretorio_padrao` opcionais em `main(...)`, eliminando `MagicMock` e os 4 `monkeypatch.setattr`.
  - `scripts/repartir_pdf.py` + `scripts/repartir_pdf_test.py`: aceita `argv` em `main(argv=...)`, remove `except Exception: pass` silenciosos e substitui os 34 `MagicMock` + 21 `patch` por PDFs reais (`pymupdf`) e imagens reais (`PIL.Image`) em `tmp_path`.
  - `build.py` + `build_test.py`: aceita `argv`, `executor` (reutilizando `ExecutorBuildFake`) e `raiz_dir` opcionais, eliminando todos os 30 `patch` e `unittest.TestCase`.
  - `scripts/gerar_deltas_catalogo.py` + `scripts/gerar_deltas_catalogo_test.py`, `scripts/gerar_placas_qrcodes.py` + `scripts/gerar_placas_qrcodes_test.py`, `scripts/visualizar_uso_protobuf.py` + `scripts/visualizar_uso_protobuf_test.py`: elimina `monkeypatch.setattr` de `sys.argv`, constantes de módulo e `graphviz`.
- **`serving/update_serving.py` + `serving/update_serving_test.py` + `serving/cliente_r2_fake.py` (fim do uso de `moto`):**
  - Estende `ClienteR2Fake` com `upload_file(...)` e erros compatíveis com `botocore.exceptions.ClientError` (`NoSuchKey` / `AccessDenied`), cobertos em `serving/cliente_r2_fake_test.py`.
  - Injeta `diretorio_migracoes`, `cliente_s3`, `db_version`, `purger`, `executor_git`, `sincronizador_d1` e `executor_http` opcionais em `update_serving.py`.
  - Elimina 100% dos 24 `patch`, 4 `MagicMock`, 4 `monkeypatch.setitem(sys.modules, ...)` e o último uso de `moto` no repositório (testando isolamento de importação sem `google.protobuf` via subprocesso Python limpo).
- **Redução de `# pragma: no cover` e aperto automático dos baselines:**
  - Remove os `# pragma: no cover` desnecessários de `migracoes/0002_centralizar_map_references.py` e atualiza `tests/baseline_governanca_testes.json` e `tests/baseline_cobertura.json` para baixo.

## Capabilities

### New Capabilities
*(Nenhuma — `skip_specs: true` em `.openspec.yaml`, pois não há mudança de comportamento externo nem novos requisitos de produto.)*

### Modified Capabilities
*(Nenhuma)*

## Impact

- `editor/core/temporizador_coalescencia_test.py`, `editor/models/croqui_model_test.py`, `editor/controllers/compilacao_controller_test.py`, `editor/core/configuracao_canal.py`, `editor/core/configuracao_canal_test.py`.
- `build.py`, `build_test.py`, `scripts/visualizar_uso_protobuf_lib_test.py`, `scripts/visualizar_uso_protobuf.py`, `scripts/visualizar_uso_protobuf_test.py`, `scripts/migrar_banco.py`, `scripts/migrar_banco_test.py`, `scripts/extrair_capas_markdown.py`, `scripts/extrair_capas_markdown_test.py`, `scripts/repartir_pdf.py`, `scripts/repartir_pdf_test.py`, `scripts/gerar_deltas_catalogo.py`, `scripts/gerar_deltas_catalogo_test.py`, `scripts/gerar_placas_qrcodes.py`, `scripts/gerar_placas_qrcodes_test.py`.
- `serving/cliente_r2_fake.py`, `serving/cliente_r2_fake_test.py`, `serving/update_serving.py`, `serving/update_serving_test.py`.
- `migracoes/0002_centralizar_map_references.py`, `tests/baseline_governanca_testes.json`, `tests/baseline_cobertura.json`.
