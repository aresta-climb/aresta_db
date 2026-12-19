# Design

## Context

Veja `proposal.md` para a motivação completa. Em resumo, o Editor Desktop Aresta possui hoje dois débitos estruturais que se intersectaram no fluxo real de edição com MCP:
- A telemetria Sentry (`editor/core/telemetria.py`) só cobre exceções não tratadas (`sys.excepthook` / `threading.excepthook`), 4 fluxos explícitos e logs `ERROR` (que hoje quase não são usados e não anexam `diario_*.bin`), deixando 6 classes de pontos cegos sem rastreabilidade no terminal nem no Sentry.
- A substituição de imagens de mapas (especialmente trocando o caminho de arquivo via MCP) não aciona re-renderização automática no `WidgetEditorMapas` (porque `dado_alterado` reconstrói a lista com `blockSignals(True)` sem redesenhar a cena) e deixa `WidgetEditorImagens` com cache `self.states` e lista desatualizados, sem suporte a remoção reversível de imagens órfãs persistidas no disco.

Restrições técnicas obrigatórias (`AGENTS.md`):
- Tudo em PT-BR; arquitetura *Library-First*; TDD com espelhamento 1:1 e 100% de cobertura comportamental; proibição de mocks internos (usar Fakes determinísticos testados e `tmp_path` real); *Fail-Fast*; thread principal Qt abaixo de `~8 ms`; toda mutação de estado via `QUndoCommand`.

## Goals / Non-Goals

**Goals:**
- Garantir que qualquer estado anormal ou exceção interna do Editor chegue ao terminal, ao Robô Caótico e ao Sentry (exatamente 1 evento por ocorrência, com `diario_pendente.bin` e `diario_salvo.bin` anexados automaticamente e escopo isolado, sem bloquear a thread de UI).
- Separar falhas externas/ambientais (rede, timeout, HTTP transitório, arquivo externo inválido) para métricas de frequência (`sentry_sdk.metrics.count`) + breadcrumb `WARNING`, evitando poluição de issues no Sentry.
- Tornar impossível a reintrodução silenciosa de pontos cegos via 3 guardas AST em `editor/arquitetura_mvc_test.py` (`QMessageBox` confinado, `except` amplo com observabilidade obrigatória e proibição de `print(...)` fora de CLIs).
- Garantir sincronização reativa imediata de `WidgetEditorMapas` e `WidgetEditorImagens` para qualquer mutação via UI ou MCP (adição, alteração, substituição de nome de arquivo, remoção e `aresta_salvar`).
- Permitir remoção efetiva no disco de imagens substituídas/órfãs ao salvar, preservando integralmente os bytes originais em `CmdAlterarImagem` e no diário binário para restauração via `Undo` (inclusive após salvar e reabrir).

**Non-Goals:**
- Não introduzir novos backends externos de analytics (como Firebase ou PostHog) — reutilizamos integralmente `sentry-sdk 2.71.0` já instalado.
- Não alterar formatos de arquivos do `database/` nem contratos de `aresta_api`.
- Não alterar a UX visual dos fluxos normais além do refresh automático e da centralização interna dos diálogos modais.

## Decisions

### 1. Anexo Automático do Diário via Event Processor Global no Sentry (`telemetria.py`)
- **Decisão:** Registrar em `inicializar_telemetria` um `event_processor` no escopo global (`sentry_sdk.get_global_scope().add_event_processor(...)`) que, para qualquer evento com `level in ("error", "fatal")`, insere objetos `Attachment(path=..., filename=...)` em `hint.setdefault("attachments", [])` para `diario_pendente.bin` e `diario_salvo.bin` (quando existentes e > 0 bytes), deduplicando por `filename`.
- **Racional:** Verificamos diretamente em `sentry_sdk._Client.capture_event` (v2.71.0) que o SDK lê `hint.get("attachments")` após executar os event processors e os inclui no envelope final. Isso cobre automaticamente eventos vindos da `LoggingIntegration` (`logger.error`/`logger.critical`), `excepthook`, `qInstallMessageHandler` e `capturar_excecao` sem mutar anexos no escopo global.
- **Alternativa descartada:** Manter `_anexar_arquivos_diario_no_escopo()` manipulando `scope._attachments` em cada ponto de chamada — frágil, não cobre `LoggingIntegration` e causa vazamento entre eventos.

### 2. Escopo Isolado, Envio Não-Bloqueante e Funil Único sem Duplicação
- **Decisão:**
  - `capturar_excecao` e `capturar_falha_submissao` passam a usar `with sentry_sdk.new_scope() as escopo:`, aceitando `aguardar_envio: bool = False` (padrão assíncrono via thread de transporte do SDK; `True` apenas em `excepthook`, falhas fatais de boot, Robô Caótico e encerramento).
  - Criar `reportar_erro(erro, *, etapa, mensagem="", id_croqui="", contexto_extra=None, origem="auto", fatal=False, aguardar_envio=False)` que:
    1. Classifica via `editor/core/classificador_erros.py` quando `origem="auto"`; se externa/ambiental, delega para `registrar_falha_externa(...)`.
    2. Se interna: emite `logger.error`/`logger.critical` com `extra={"_sentry_ja_capturado": True}` (garantindo saída no terminal e detecção imediata no `_HandlerLogErroCaos` do Robô Caótico) e despacha o evento rico via `capturar_excecao` em escopo isolado. O `event_processor` descarta o evento duplicado da `LoggingIntegration` quando `hint.get("log_record")` possuir `_sentry_ja_capturado == True`.
- **Racional:** Garante 1 único evento rico no Sentry por falha, terminal limpo, 100% de paridade com o Robô Caótico e zero bloqueio da UI thread (`< 8 ms`).

### 3. Classificador de Falhas Externas + Sentry Metrics (`classificador_erros.py`)
- **Decisão:** Criar `editor/core/classificador_erros.py` espelhando `AppLogger.isFalhaConexaoOuTimeout` do `../aresta_app`, detectando falhas de transporte (`httpx`, `urllib`, `socket`, `ConnectionError`, `TimeoutError`, `pygit2` rede, HTTP `408/429/502/503/504`) e erros de arquivo externo inválido. Falhas externas disparam `registrar_falha_externa(...)`: `logger.warning(...)` (breadcrumb) + `sentry_sdk.metrics.count("editor.falha_externa", 1, attributes=...)` com `before_send_metric` sanitizando caminhos e tokens.
- **Racional:** Reaproveita o suporte nativo a `trace_metric` do `sentry-sdk 2.71.0` sem infraestrutura adicional nem poluição de issues no Sentry.

### 4. Hook C++ do Qt (`captura_qt.py`) + Funil de Diálogos (`dialogos_mensagem.py`) + Guardas AST
- **Decisão:**
  - `editor/core/captura_qt.py` instala `qInstallMessageHandler` em `editor/main.py` com guarda thread-local anti-reentrância (`QtCriticalMsg`/`QtFatalMsg` → `logger.error`, `QtWarningMsg` → `logger.warning`).
  - `editor/views/dialogos_mensagem.py` centraliza `exibir_erro`, `exibir_aviso`, `exibir_informacao` e `confirmar_acao`, suportando injeção de executor em testes (zero bloqueio modal no pytest) e absorvendo a exibição de `dialogo_erro_salvamento.py`.
  - `editor/arquitetura_mvc_test.py` aplica as 3 guardas AST: (1) `QMessageBox` restrito a `dialogos_mensagem.py` (permitindo `isinstance`), (2) `except:` / `except Exception` / `except BaseException` obrigando `raise` ou observabilidade (exceto `telemetria.py` e `registro_log.py`), e (3) proibição de `print(...)` fora de CLIs (`build.py`, `main.py`, `executar_campanha_cli.py`, `smoke_test_pacote.py`, `release_tools/`).
- **Alternativa descartada:** Permitir `QMessageBox.warning` livremente — como observado em `dialogo_adicionar_mapa.py` e `tela_de_abertura.py`, erros reais acabam vazando por `QMessageBox.warning("Erro", ...)`.

### 5. Tombstones Reversíveis de Imagens no `CroquiModel` + Extração Completa de Referências
- **Decisão:**
  - Adicionar `self._imagens_removidas: set[str]` e o sinal `croqui_salvo = Signal()` ao `CroquiModel`:
    - `remover_imagem_memoria(caminho)` remove de `_imagens_em_memoria`, registra o caminho normalizado em `_imagens_removidas` (sempre que existia em RAM ou no disco em `_caminho_db_atual`) e emite `imagem_alterada`.
    - `definir_imagem_memoria(caminho, bytes)` descarta o caminho de `_imagens_removidas`, grava em `_imagens_em_memoria` e emite `imagem_alterada`.
    - `obter_bytes_imagem(caminho)` retorna `None` imediatamente se o caminho estiver em `_imagens_removidas`.
    - No salvamento (`extrair_arquivos_e_serializar` / `TarefaSalvamento` / `aresta_salvar`): grava `_imagens_em_memoria` no disco, executa `unlink(missing_ok=True)` apenas para caminhos em `_imagens_removidas` validados dentro de `caminho_db / "imagens"` (proteção contra path traversal), limpa do buffer apenas as chaves que foram persistidas sem alteração concorrente e emite `croqui_salvo`.
  - Em `editor/core/imagens_croqui.py`: estender `extrair_caminhos_imagens` para extrair também imagens de campos Markdown (`![...](imagens/...)`) via regex, e criar `imagem_esta_referenciada_no_croqui` / atualizar `obter_imagens_orfas_ao_remover` para suportar tanto imagens em RAM quanto arquivos existentes no disco.
  - Em `CroquiController.alterar_campo_imagem` e `substituir_imagem_mapa`: quando `caminho_antigo` mudar para `caminho_novo` e `caminho_antigo` ficar sem nenhuma outra referência ativa no croqui, capturar `bytes_antigos = model.obter_bytes_imagem(caminho_antigo)` e incluir `CmdAlterarImagem(model, caminho_antigo, bytes_novos=None, bytes_antigos=bytes_antigos)` no `CmdMacro`.
  - Em `GerenciadorDiario._anonimizar_comando`: incluir `"bytes_antigos"` e `"bytes_novos"` na lista de chaves anonimizadas.
  - Em `OraculosCaos.calcular_hash_estado_modelo`: incluir `sorted(model.obter_imagens_removidas())` no digest SHA-256.
- **Racional:** O disco nunca é mutado antes do usuário salvar, mas a UI reflete a remoção na hora. Após salvar, o arquivo antigo some do disco, e como `CmdAlterarImagem` retém `bytes_antigos` na `QUndoStack` e no `diario_salvo.bin`, `Ctrl+Z` restaura 100% da imagem original mesmo após salvar ou reiniciar o editor.

### 6. Reatividade Automática em `WidgetEditorMapas` e `WidgetEditorImagens`
- **Decisão:**
  - `WidgetEditorMapas` registra `_caminho_imagem_renderizado` e `_dimensoes_renderizadas` ao renderizar; em `_atualizar_lista_mapas`, após restaurar a seleção com `blockSignals(True)`, se o mapa ativo continuar válido e seu `caminho_imagem_mapa` ou dimensões divergirem do estado renderizado, invoca `self.carregar_mapa(self.msg_mapa_proxy, reset_zoom=...)`. Também escuta `croqui_salvo` para ressincronizar se necessário.
  - `WidgetEditorImagens` passa a usar `_coletar_caminhos_imagens_disponiveis()` = `(arquivos no disco em imagens_path - model.obter_imagens_removidas()) | model.obter_imagens_em_memoria().keys()`. Em `_on_imagem_alterada`, invalida qualquer chave correspondente em `self.states`, compara o conjunto exibido com o conjunto disponível para reconstruir a lista tanto em adições quanto em remoções, e limpa a cena (`_limpar_visualizador()`) sem erro se `current_file` deixou de existir. Também conecta `dado_alterado`/`repeated_*` (para `_atualizar_estado_botao_mapa`), `croqui_salvo`, e executa sincronização leve ao entrar na aba Imagens em `JanelaPrincipal._trocar_pagina(2)`.

## Risks / Trade-offs

- **[Risco] Limpeza de `_imagens_em_memoria` após salvamento concorrente com edição do usuário** → *Mitigação:* No salvamento assíncrono (`TarefaSalvamento`), comparar snapshot de bytes gravados com o conteúdo atual no `CroquiModel` antes de limpar a chave da RAM (ou limpar apenas chaves cujo valor em memória não mudou desde o início do save).
- **[Risco] Falsos positivos na guarda AST de `except Exception` sobre código legado** → *Mitigação:* Auditar e refatorar todos os ~25 `except Exception: pass` legítimos (`disconnect()`, `unlink()`, parsers) para exceções específicas (`RuntimeError`, `TypeError`, `FileNotFoundError`, `ValueError`), permitindo que a guarda fique 100% estrita sem listas de exceção artificiais (mantendo isenção apenas para `telemetria.py` e `registro_log.py`).
- **[Risco] Ruído de warnings Qt específicos de plataforma/SO no `qInstallMessageHandler`** → *Mitigação:* Mapear `QtWarningMsg` estritamente para `logger.warning` (apenas breadcrumb, nunca abre Issue no Sentry) e reservar `logger.error` apenas para `QtCriticalMsg`/`QtFatalMsg`.
- **[Risco] Falsos negativos na detecção de referências de imagem ao remover arquivo órfão do disco** → *Mitigação:* Cobrir todos os campos Protobuf de imagem (`caminho_imagem_mapa`, `caminho_thumbnail`, `caminho_imagem_capa`) + todas as strings Markdown do croqui (tanto inline quanto arquivos `.md` referenciados), e restringir `unlink()` estritamente a arquivos dentro de `caminho_db / "imagens"`.
