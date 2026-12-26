# Spec Delta

## ADDED Requirements

### Requirement: Compilação Estática de cryptography no Pipeline macOS Intel (x86_64)
O pipeline de empacotamento macOS para arquitetura Intel (`x86_64`) em runner `macos-latest` (ARM64 + Rosetta 2) MUST preparar uma compilação estática de OpenSSL `x86_64` (verificada por SHA-256 e com cache) e o target Rust `x86_64-apple-darwin` antes da sincronização de dependências `uv`, garantindo a compilação do sdist de `cryptography>=50.0.0` sem dependência dinâmica externa de bibliotecas OpenSSL.

#### Scenario: Preparação do ambiente de compilação estática para macOS Intel
- **WHEN** o job `compilar_macos` executa para `matrix.arch == 'x86_64'`
- **THEN** o pipeline restaura ou compila estaticamente o OpenSSL 3.5 LTS (`darwin64-x86_64-cc`, `no-shared`, alvo mínimo macOS `12.0`) com verificação de hash SHA-256 e arquitetura `x86_64`
- **AND** habilita o target Rust `x86_64-apple-darwin` via `rustup`
- **AND** exporta `OPENSSL_DIR`, `OPENSSL_STATIC=1`, `OPENSSL_NO_VENDOR=1`, `CARGO_BUILD_TARGET=x86_64-apple-darwin`, `MACOSX_DEPLOYMENT_TARGET=12.0` e `ARCHFLAGS=-arch x86_64` antes de `uv sync --frozen`
- **AND** isola o cache do `uv` por arquitetura (`cache-suffix: ${{ matrix.arch }}`) para evitar conflito entre os builds ARM64 e Intel.

#### Scenario: Validação fail-fast de arquitetura e vinculação estática antes do PyInstaller
- **WHEN** as dependências do grupo `editor_deploy` são sincronizadas no job macOS Intel (`x86_64`)
- **THEN** o pipeline inspeciona o binário compilado `_rust.abi3.so` do pacote `cryptography` antes do empacotamento PyInstaller
- **AND** valida que `lipo -archs` reporta exclusivamente `x86_64`
- **AND** valida que `otool -L` não referencia bibliotecas dinâmicas externas `libcrypto` ou `libssl`, falhando imediatamente o build caso haja regressão para vinculação dinâmica ou arquitetura incorreta.
