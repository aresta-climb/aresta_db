# Proposal

## Why

O `pyproject.toml` mantém hoje uma bifurcação legada de `cryptography` (`<=48.0.1` para macOS Intel `x86_64` e `>=50.0.0` para as demais plataformas) porque a `pyca/cryptography` descontinuou wheels pré-compilados para macOS `x86_64` a partir da versão `49.0.0`. Essa entrada congelada em `48.0.1` no `uv.lock` mantém abertos três alertas de segurança do Dependabot (`CVE-2026-69247`, `CVE-2026-69248` e `CVE-2026-69249`) e induz PRs automáticas nocivas (como a `#194`, fechada) que rebaixam `cryptography` de `51.0.1` para `50.0.0` em Windows, Linux e macOS ARM64 e quebram o build Intel.

**Governança PEA (Dispensa Técnica):** esta mudança é uma manutenção técnica de dependências e pipeline de CI/empacotamento para eliminar alertas de vulnerabilidade e remover a bifurcação no `uv.lock`, sem alterar funcionalidades de produto, UX ou contratos canônicos em `aresta_api`.

## What Changes

- **Unificação de `cryptography` em `pyproject.toml` e `uv.lock`:**
  - Remoção do marcador condicional `"cryptography<=48.0.1; sys_platform == 'darwin' and platform_machine == 'x86_64'"` em `pyproject.toml`.
  - Declaração única `"cryptography>=50.0.0"` para todas as plataformas no grupo `editor` e regeneração de `uv.lock` com resolução única em `cryptography` `51.x` (sem entrada vulnerável `48.0.1`).
- **Compilação estática de `cryptography` no pipeline macOS Intel (`x86_64`):**
  - Em `.github/workflows/build_editor_macos.yml`, para `matrix.arch == 'x86_64'` no runner `macos-latest` (ARM64 + Rosetta 2):
    - Isolamento do cache do `uv` por arquitetura (`cache-suffix: ${{ matrix.arch }}`).
    - Cache e compilação cruzada estática de OpenSSL 3.5 LTS (`openssl-3.5.10`, com verificação SHA-256) para `darwin64-x86_64-cc` (`no-shared`, `-mmacosx-version-min=12.0 -march=core2`).
    - Habilitação do target Rust `x86_64-apple-darwin` via `rustup` e exportação das variáveis de compilação estática (`OPENSSL_DIR`, `OPENSSL_STATIC=1`, `OPENSSL_NO_VENDOR=1`, `CARGO_BUILD_TARGET=x86_64-apple-darwin`, `MACOSX_DEPLOYMENT_TARGET=12.0`, `ARCHFLAGS=-arch x86_64`) antes de `uv sync --frozen`.
    - Validação pós-instalação (fail-fast) confirmando que `_rust.abi3.so` do `cryptography` é estritamente `x86_64` (`lipo -archs`) e não possui dependência dinâmica externa de `libcrypto`/`libssl` (`otool -L`).
- **Testes automatizados de contrato do workflow e `pyproject.toml` / `uv.lock`:**
  - Cobertura em TDD validando o pipeline macOS Intel em `tests/workflow_release_editor_test.py` e a ausência da bifurcação legada `48.0.1`.

## Capabilities

### New Capabilities

- (nenhuma)

### Modified Capabilities

- `gerenciamento-dependencias-uv`: unificar a resolução multiplataforma de `cryptography` (`>=50.0.0`) sem bifurcação legada `<=48.0.1` no `pyproject.toml` e no `uv.lock`.
- `editor-distribuicao-macos`: garantir compilação estática de `cryptography` contra OpenSSL `x86_64` e verificação de arquitetura/vinculação estática no pipeline de distribuição macOS Intel (`x86_64`).

## Impact

- **Dependências e Lockfile:** `pyproject.toml`, `uv.lock`.
- **Pipeline de Release macOS:** `.github/workflows/build_editor_macos.yml`.
- **Suíte de Testes:** `tests/workflow_release_editor_test.py`.
- **Segurança:** encerramento automático dos alertas Dependabot `#1`, `#2` e `#3` referentes a `cryptography 48.0.1` assim que o novo `uv.lock` chegar na `main`.
