# Design

## Context

Veja `proposal.md` para motivação e escopo. Todos os módulos desta onda possuem fronteiras pequenas e bem definidas (S3/R2, HTTP de purga Cloudflare, `subprocess.run`, `sys.argv`, PDF/imagens em disco e sinais Qt em memória) que permitem remoção integral de `unittest.mock`, `moto` e `monkeypatch.setattr`/`setitem` mantendo assinaturas retrocompatíveis com os chamadores em produção.

## Goals / Non-Goals

**Goals:**
- Zerar `unittest_mock` e `monkeypatch_mutacao` em 12+ arquivos de teste (incluindo o último consumidor de `moto` no repositório).
- Elevar cobertura real e remover `# pragma: no cover` desnecessários de `scripts/repartir_pdf.py` e `migracoes/0002_centralizar_map_references.py`.
- Apertar permanentemente `tests/baseline_governanca_testes.json` e `tests/baseline_cobertura.json`.

**Non-Goals:**
- Remover `moto` do `pyproject.toml` ainda nesta onda se algum arquivo ainda depender transitivamente dele? Como já declaramos `responses` explicitamente na Onda 0, já podemos **remover `moto[s3]` do `pyproject.toml` e `uv.lock` nesta própria Onda 1** assim que `serving/update_serving_test.py` parar de usá-lo!
- Refatorar `editor/release_tools/`, `editor/plataforma/linux|macos` ou os monólitos de UI (Ondas 2 e 3).

## Decisions

1. **Fidelidade de `ClienteR2Fake` ao contrato `boto3` (`upload_file` + `ClientError`):**
   - `serving/update_serving.py` chama `self.s3.upload_file(Filename, Bucket, Key, ExtraArgs=...)` e captura `botocore.exceptions.ClientError` com `Error.Code == "NoSuchKey"`.
   - Em `ClienteR2Fake`, implementar `upload_file` lendo os bytes reais do arquivo em disco para o bucket em memória e fazer `get_object` lançar `ClientError({"Error": {"Code": "NoSuchKey", "Message": "..."}}, "GetObject")` quando a chave não existir (mantendo `configurar_falha` para falhas customizadas e `ClientError("AccessDenied")`), preservando 100% de compatibilidade com os testes existentes de `cliente_r2_fake_test.py`!
2. **Injeção opcional com defaults de produção (sem quebrar CLIs existentes):**
   - Funções CLI (`main(argv: Sequence[str] | None = None)` em `build.py`, `scripts/migrar_banco.py`, `scripts/extrair_capas_markdown.py`, `scripts/repartir_pdf.py`, `scripts/gerar_deltas_catalogo.py`, `scripts/gerar_placas_qrcodes.py`) mantêm o comportamento idêntico quando chamadas sem argumentos.
   - `CloudflarePurger` aceita `executor_http` opcional (default `urllib.request.urlopen`) e `Deployer` aceita `cliente_s3`, `db_version`, `purger`, `executor_git` e `sincronizador_d1` opcionais.
3. **PDFs e imagens reais em `scripts/repartir_pdf_test.py`:**
   - Criar helper local determinístico usando `pymupdf.open()` (`new_page`, `insert_text`, `insert_image`) e `PIL.Image.new(...)` em `tmp_path` — executa em milissegundos e testa o comportamento real do PyMuPDF em vez de mocks frágeis.

## Matriz de Integração Transversal

| Dimensão transversal | Impacto nesta mudança (Onda 1) | Validação prevista |
| --- | --- | --- |
| **Criação do zero / Carregamento / Edição / Exclusão / Renomeação** | Sem alteração em fluxos de domínio; `croqui_model_test.py` e `compilacao_controller_test.py` exercitam os componentes reais. | `croqui_model_test.py`, `compilacao_controller_test.py`, `temporizador_coalescencia_test.py`. |
| **Persistência em background / Recompilação / Diário / Teardown Qt** | `configuracao_canal.py` ganha parâmetro opcional sem alterar uso em runtime. | `configuracao_canal_test.py`, `tests/tipagem_estatica_test.py`. |
| **Compilador / Deploy / Serving / Migrações** | `serving/update_serving.py` recebe parâmetros opcionais de DI mantendo 100% compatibilidade com `.github/workflows/deploy.yml`; `scripts/` ganham `argv` opcional. | `serving/update_serving_test.py`, `serving/cliente_r2_fake_test.py`, `scripts/*_test.py`, `migracoes/0002_centralizar_map_references_test.py`. |
| **Robô Caótico (`editor/caos/`)** | Sem impacto direto. | Suíte completa + `tests/governanca_testes_test.py`. |
| **Smoke Test pós-build (`smoke_test_pacote.py`)** | `N/A` — refatoração de testes e injeção opcional em scripts/serving sem novos artefatos empacotados ou mudanças no fluxo do executável. | `editor/release_tools/smoke_test_pacote_test.py` verde. |

## Risks / Trade-offs

- **[Mudar exceção de `ClienteR2Fake.get_object` para `ClientError`] →** Verificar imediatamente `serving/cliente_r2_fake_test.py` e todos os consumidores de `ClienteR2Fake` para garantir que nenhum teste espere `ErroOperacaoR2Fake` para chave ausente (ou fazer `ErroOperacaoR2Fake` ou erro específico coerente; checar no código antes de alterar!).
- **[Importação sem `google.protobuf` em `update_serving_test.py`] →** Substituir `monkeypatch.setitem(sys.modules, ...)` por um subprocesso Python limpo com hook `sys.meta_path` bloqueando `google`/`croqui_pb2`/`gerar_malha_estrada_lib` — ainda mais fiel à produção!
