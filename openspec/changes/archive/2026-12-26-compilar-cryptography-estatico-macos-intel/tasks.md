# Tasks

## 1. Contratos TDD do Workflow macOS Intel e Lockfile Unificado

- [x] 1.1 Adicionar testes em `tests/workflow_release_editor_test.py` validando: (a) preparação de OpenSSL 3.5.10 estático `x86_64` com cache SHA-pinned e verificação SHA-256/`lipo`, target Rust `x86_64-apple-darwin` e exportação das variáveis `OPENSSL_DIR`, `OPENSSL_STATIC=1`, `OPENSSL_NO_VENDOR=1`, `CARGO_BUILD_TARGET=x86_64-apple-darwin`, `MACOSX_DEPLOYMENT_TARGET=12.0` e `ARCHFLAGS=-arch x86_64` antes de `uv sync --frozen` apenas para `matrix.arch == 'x86_64'`; (b) isolamento do cache `uv` via `cache-suffix: ${{ matrix.arch }}`; (c) verificação fail-fast pós-sync de `_rust.abi3.so` com `lipo -archs` e `otool -L`; (d) ausência da bifurcação `cryptography<=48.0.1` em `pyproject.toml` e presença de entrada única de `cryptography>=50.0.0` em `uv.lock`; verificar fase Red (`uv run pytest tests/workflow_release_editor_test.py`).

## 2. Unificação de `cryptography` e Pipeline de Compilação Estática macOS Intel

- [x] 2.1 Remover a bifurcação `cryptography<=48.0.1` de `pyproject.toml` mantendo `"cryptography>=50.0.0"` para todas as plataformas, regenerar `uv.lock` via `uv lock` e confirmar com `uv sync --frozen` e leitura do `uv.lock` que há uma única versão `cryptography` (`>=50.0.0`) sem entrada `48.0.1`.
- [x] 2.2 Atualizar `.github/workflows/build_editor_macos.yml` com `cache-suffix: ${{ matrix.arch }}` no `setup-uv`, cache e compilação estática de OpenSSL 3.5.10 (`darwin64-x86_64-cc`, SHA-256 verificado), `rustup target add x86_64-apple-darwin`, variáveis de ambiente de cross-compile e validação pós-sync de `_rust.abi3.so` (`lipo` + `otool`), confirmando fase Green com `uv run pytest tests/workflow_release_editor_test.py`.

## 3. Verificação Integral e Qualidade

- [x] 3.1 Executar validação completa: `openspec validate compilar-cryptography-estatico-macos-intel`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy --platform linux .` e `uv run pytest -n 0` (suíte completa, incluindo `editor/release_tools/smoke_test_pacote_test.py` e `editor/build_test.py`), garantindo 100% de aprovação sem regressões.

## Workflow follow-up

- Arquivar a mudança OpenSpec (`openspec-archive-change`) sincronizando os deltas para `openspec/specs/gerenciamento-dependencias-uv/spec.md` e `openspec/specs/editor-distribuicao-macos/spec.md`.
- Commitar com assinatura DCO (`git commit -s`), fazer push da branch, abrir PR com `## Governança PEA` (Dispensa PEA), aguardar CI verde e realizar merge na `main`.
