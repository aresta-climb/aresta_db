# Design

## Context

Veja `proposal.md` (seção *Why*) para a motivação completa. Em resumo: a `pyca/cryptography` encerrou wheels pré-compilados para macOS `x86_64` a partir da versão `49.0.0`. O pipeline `build_editor_macos.yml` compila os dois sabores (`arm64` e `x86_64`) em `runs-on: macos-latest` (atualmente `macos-26-arm64`), utilizando Rosetta 2 para o Python `x86_64`. A imagem `macos-26-arm64` já inclui Apple Clang/Xcode 26.6, Perl 5.44, `rustup` 1.29 e `rustc`/`cargo` 1.100 (acima do MSRV `1.85.0` da `cryptography 51.0.1`), enquanto `maturin` e `cffi` seguem distribuindo wheels pré-compilados `macosx_*_x86_64` no PyPI. O `LSMinimumSystemVersion` do bundle em `editor/release_tools/empacotar_macos_dmg.py` é `12.0`.

## Goals / Non-Goals

**Goals:**
- Unificar `cryptography>=50.0.0` para todas as plataformas em `pyproject.toml` e `uv.lock`, removendo a entrada vulnerável `48.0.1`.
- Compilar `cryptography` a partir do sdist no job macOS Intel (`x86_64`) de `.github/workflows/build_editor_macos.yml` com OpenSSL 3.5 LTS estático (`x86_64`), espelhando as flags oficiais de `pyca/infra`.
- Validar em tempo de build (fail-fast) a arquitetura `x86_64` e ausência de dylibs externas `libcrypto`/`libssl` no módulo compilado `_rust.abi3.so`, garantindo portabilidade e compatibilidade com assinatura Developer ID / notarização Apple.
- Isolar o cache `uv` por arquitetura (`cache-suffix`) e cachear o artefato estático do OpenSSL 3.5.10 (`actions/cache` fixado por SHA).

**Non-Goals:**
- Alterar o uso de `AESGCM` em `editor/core/gerenciador_sessao.py` ou remover `cryptography` de `aresta_api`.
- Alterar os builds Windows, Linux Flatpak ou macOS ARM64 (que continuam usando wheels pré-compilados oficiais da `cryptography 51.x`).
- Compilar binário `universal2` único.

## Decisions

### 1. Compilação Cruzada Estática de OpenSSL 3.5.10 LTS em vez de Homebrew `/opt/homebrew`
- **Decisão:** Baixar o tarball oficial `openssl-3.5.10.tar.gz` (SHA-256 verificado) e compilar com `perl ./Configure darwin64-x86_64-cc no-zlib no-shared no-module no-comp no-apps no-docs no-sm2-precomp no-atexit enable-ec_nistp_64_gcc_128 -mmacosx-version-min=12.0 -march=core2`, com cache via `actions/cache@55cc8345863c7cc4c66a329aec7e433d2d1c52a9` (`v6.1.0`).
- **Rationale:** No runner `macos-latest` (ARM64), o Homebrew em `/opt/homebrew` fornece bibliotecas `arm64`, incompatíveis com `x86_64-apple-darwin`. Compilar o OpenSSL com Apple Clang em `darwin64-x86_64-cc` faz cross-compile nativo em ~30-45s na primeira execução (~1s com cache hit), produz `libcrypto.a` e `libssl.a` puros `x86_64` alinhados ao `LSMinimumSystemVersion` `12.0` do Editor e segue exatamente as flags de `pyca/infra/build-macos-openssl.yml`. OpenSSL 3.5 LTS é oficialmente suportado até 2030 e explicitamente testado pela `cryptography 51.0.1`.
- **Alternativa descartada:** Instalar um segundo Homebrew Intel em `/usr/local` sob Rosetta 2 (lento, sujeito a conflito de PATH e dylibs dinâmicas que complicam a notarização Apple) ou usar `openssl-src` vendored (`cryptography` não habilita a feature `vendored` em `openssl-sys`).

### 2. Variáveis de Compilação Cruzada Rust + `openssl-sys` + `cryptography-cffi`
- **Decisão:** Executar `rustup target add x86_64-apple-darwin` e exportar via `$GITHUB_ENV` (somente quando `matrix.arch == 'x86_64'`):
  - `OPENSSL_DIR=${RUNNER_TEMP}/openssl-macos-x86_64`
  - `OPENSSL_STATIC=1`
  - `OPENSSL_NO_VENDOR=1`
  - `CARGO_BUILD_TARGET=x86_64-apple-darwin`
  - `MACOSX_DEPLOYMENT_TARGET=12.0`
  - `ARCHFLAGS=-arch x86_64`
- **Rationale:** Verificado diretamente no código-fonte de `openssl-sys 0.9.116` (`env_inner` faz fallback para `OPENSSL_DIR`/`OPENSSL_STATIC`/`OPENSSL_NO_VENDOR` quando a variável com prefixo de target não está definida) e `cryptography-cffi/build.rs` (lê `OPENSSL_STATIC=1` para vincular `clang_rt.osx` no macOS). `CARGO_BUILD_TARGET=x86_64-apple-darwin` garante que o `cargo` nativo (`aarch64`) do runner compile para `x86_64` mesmo quando invocado pelo `maturin` dentro do Python `x86_64` sob Rosetta 2.

### 3. Verificação Fail-Fast do Módulo Compilado (`lipo` + `otool`) e Isolamento de Cache `uv`
- **Decisão:** Adicionar `cache-suffix: ${{ matrix.arch }}` em `astral-sh/setup-uv` e um passo pós-sync no job `x86_64` que localiza `cryptography.hazmat.bindings._rust.__file__` e valida `lipo -archs` (`x86_64`) e `otool -L` (sem `libcrypto`/`libssl`).
- **Rationale:** Evita corrida de cache entre os jobs paralelos `arm64` e `x86_64` no `setup-uv` e detecta imediatamente qualquer regressão de vinculação dinâmica ou mismatch de arquitetura antes de gastar tempo com PyInstaller e notarização Apple.

## Risks / Trade-offs

- **[Tempo extra em cache miss do OpenSSL/cryptography]** → Mitigado por dois níveis de cache: `actions/cache` no artefato OpenSSL 3.5.10 (`~1s` em hit) e `setup-uv` com `cache-suffix: ${{ matrix.arch }}` que preserva o wheel `cryptography` compilado enquanto `uv.lock` não mudar.
- **[Desenvolvedores locais em Mac Intel rodando `uv sync`]** → Documentado em comentário conciso no `pyproject.toml`: exige Rust (`>=1.85`) e OpenSSL (`OPENSSL_DIR`/`OPENSSL_STATIC=1`) caso sincronizem localmente em hardware Mac Intel, trade-off explícito da eliminação da versão `48.0.1` vulnerável.
- **[Novas versões futuras de `cryptography` exigindo OpenSSL ou Rust mais novos]** → O runner `macos-latest` atualiza Rust continuamente (hoje `1.100.1`), e a versão/SHA-256 do OpenSSL está centralizada em constantes explícitas no passo de compilação, fácil de atualizar quando necessário.

## Matriz de Integração Transversal

| Eixo de Integração | Impacto / Estratégia |
| :--- | :--- |
| Criação do zero, carregamento, edição, exclusão/renomeação | **N/A** — não altera fluxos de edição de croquis nem modelos Protobuf. |
| Persistência em background, recompilação experimental, descarte, recuperação de diário | **N/A** — sem impacto nos workers de salvamento, compilador ou diário. |
| Teardown/encerramento, UX/atalhos globais | **N/A** — sem impacto em janelas Qt, sinais ou atalhos. |
| Autenticação / Envelope Encryption (`GerenciadorSessao`) | Mantido intacto: usa `AESGCM` de `cryptography` `51.x` em todas as plataformas (agora incluindo macOS Intel com OpenSSL estático). |
| Robô Caótico (`editor/caos/`) | **N/A** — não introduz novos estados, buffers ou ações interativas no Editor. |
| Smoke Test pós-build (`editor/release_tools/smoke_test_pacote.py`) | **Integrado (já existente e preservado)**: o job `compilar_macos` executa `smoke_test_pacote.py --arquitetura-esperada "${{ matrix.arch }}"` em ambas as arquiteturas (`arm64` e `x86_64` via Rosetta 2), exercitando o carregamento real de `cryptography` (`AESGCM`) dentro do bundle `EditorAresta.app` antes da assinatura e notarização. Adicionalmente, o novo passo pós-sync valida `lipo -archs` e `otool -L` diretamente no `_rust.abi3.so`. |
