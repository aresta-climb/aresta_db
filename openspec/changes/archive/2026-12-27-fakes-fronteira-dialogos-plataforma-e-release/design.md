# Design — Onda 2: Fakes de Fronteira para Diálogos Qt, Plataforma, Release e HTTP

## Arquitetura das Fronteiras

### 1. `editor/views/dialogos_sistema.py` + `editor/views/dialogos_sistema_fake.py`
- Protocolo `ProvedorDialogosSistema` (em `dialogos_sistema.py`, produção) com métodos:
  - `selecionar_arquivo_abrir(pai, titulo, diretorio="", filtro="") -> tuple[str, str]`
  - `selecionar_arquivos_abrir(pai, titulo, diretorio="", filtro="") -> tuple[list[str], str]`
  - `selecionar_cor(cor_inicial, pai=None, titulo="") -> QColor`
  - `solicitar_inteiro(pai, titulo, rotulo, valor=0, minimo=-2147483647, maximo=2147483647, passo=1) -> tuple[int, bool]`
  - `solicitar_texto(pai, titulo, rotulo, texto="") -> tuple[str, bool]`
  - `solicitar_item(pai, titulo, rotulo, itens, atual=0, editavel=True) -> tuple[str, bool]`
  - `abrir_url(url: QUrl | str) -> bool`
  - `exibir_erro(pai, titulo, mensagem) -> Any`
  - `exibir_aviso(pai, titulo, mensagem, botoes=None, botao_padrao=None) -> Any`
  - `exibir_informacao(pai, titulo, mensagem) -> Any`
  - `confirmar_acao(pai, titulo, mensagem, botoes, botao_padrao) -> Any`
- Implementação real padrão `ProvedorDialogosSistemaQt` delega 1:1 para `QFileDialog`, `QColorDialog`, `QInputDialog`, `QDesktopServices.openUrl` e `QMessageBox`.
- Funções de módulo em `dialogos_sistema.py` leem o provedor ativo (`obter_provedor_dialogos_sistema()`), e `editor/views/dialogos_mensagem.py` delega para o provedor ativo quando `executor is None` (mantendo total compatibilidade com callers que passam `executor=...`).
- `ProvedorDialogosSistemaFake` (`dialogos_sistema_fake.py`) oferece filas FIFO determinísticas (`enfileirar_arquivo_abrir`, `enfileirar_arquivos_abrir`, `enfileirar_cor`, `enfileirar_inteiro`, `enfileirar_texto`, `enfileirar_item`, `enfileirar_confirmacao`, `enfileirar_aviso`, `enfileirar_erro`) + histórico observável (`erros`, `avisos`, `informacoes`, `confirmacoes`, `urls_abertas`, `arquivos_solicitados`) + context manager `usar_dialogos_sistema_fake()` que sempre restaura o provedor anterior no `finally`.

### 2. Fronteiras em `editor/release_tools/`
- Injeção opcional de `executor` (compatível com `ExecutorBuildFake`), `cliente_r2` (`ClienteR2Fake`), `url_base` / HTTP loopback real (`ThreadingHTTPServer`), `argv` e `stream` nos CLIs e publicadores de release.
- Preserva 100% da assinatura CLI/produção atual (parâmetros novos são opcionais keyword-only com defaults reais).

### 3. Fronteiras em `editor/plataforma/{linux,macos}/`
- Seguir o padrão já consolidado em `editor/plataforma/windows/api_win32_fake.py` e `servico_loja_fake.py`:
  - Protocolos/adaptadores opcionais nos módulos de produção para subprocessos (`gio`/`xdg-open`/`flatpak-spawn`/`security`), D-Bus/SecretService/Keyring, PyObjC (`NSWorkspace`/`NSBundle`/`NSApp`) e Sparkle (`SPUStandardUpdaterController`).
  - Bibliotecas `*_fake.py` com seus espelhos `*_fake_test.py` com 100% de cobertura.

### 4. Fronteira HTTP/Git/Auth/WebSocket em `editor/core/` e Remoção de `responses`
- Utilizar servidor HTTP loopback real (`http.server.ThreadingHTTPServer` em `127.0.0.1:0`) em vez de `responses` ou `patch("requests.*")`, garantindo exercício real da pilha `requests`/`urllib3` (headers, timeouts, JSON, códigos HTTP reais incluindo 401/403 `bad_jwt`, 429, 5xx).
- Utilizar repositórios Git bare reais em `tmp_path` (`git init --bare`) ou `ExecutorBuildFake` para operações Git de `ServicoSubmissao`.
- Remover `"responses"` de `pyproject.toml` e atualizar `uv.lock`.

## Smoke Test e Robô Caótico
- **Robô Caótico / Smoke Test (`smoke_test_pacote.py`):** `N/A` para novos caminhos de produto — `ProvedorDialogosSistemaQt` delega identicamente aos diálogos Qt existentes, sem alterar artefatos compilados nem dependências empacotadas. Os testes existentes de caos e `smoke_test_pacote_test.py` continuam validando o pacote real.
