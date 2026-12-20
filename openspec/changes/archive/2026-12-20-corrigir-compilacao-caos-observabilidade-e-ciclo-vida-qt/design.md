# Design

## Context

Veja [proposal.md](proposal.md) para a motivação detalhada das issues `#134`, `#142` e `#144`.

Esta mudança ataca duas frentes técnicas ortogonais dentro do `aresta_db`:
1. **Compilação e Observabilidade**: substituir a heurística textual que silenciava todos os erros de compilação no Sentry por uma hierarquia de exceções tipadas, e corrigir as imagens sintéticas da fábrica do Robô Caótico de `.png` para `.webp`.
2. **Ciclo de Vida C++/Qt do Subsistema ACP, Tela de Abertura e Controlador**: eliminar emissões de sinais Qt vindas de `threading.Thread` (`QAdoptedThread`), eliminar ciclos de referência que retêm `QObject`s e eventos pendentes até o GC, garantir encerramento determinístico via `closeEvent()`/`encerrar()`, e impedir o acúmulo de dezenas de widgets *top-level* e `GerenciadorAgenteIa` em `QApplication`.

## Goals / Non-Goals

**Goals:**
- Garantir que **apenas** erros genuínos de validação de conteúdo/schema do croqui (`ErroValidacaoCroqui` / `ErroValidacaoCompilacao`) sejam tratados como `WARNING` local sem issue no Sentry.
- Garantir que **100%** dos erros internos do compilador (bugs Python, vazamento de *Shadow State*, ausência de recurso gerenciado) propaguem como falha interna e sejam enviados ao Sentry (`reportar_erro`) + `logger.error`.
- Tornar os datasets `normal` e `toxico` da fábrica do Robô Caótico 100% compiláveis com imagens `.webp` válidas.
- Eliminar `threading.Thread` emitindo sinais Qt em `editor/ia/cliente_acp.py`, `editor/ia/gerenciador_agente_ia.py` e `editor/views/painel_agente_ia.py`, substituindo por subclasses de `QThread` com `@Slot(...)` e `Qt.ConnectionType.QueuedConnection`.
- Garantir zero ciclos de referência após `encerrar()` em `ClienteAcp`, `GerenciadorAgenteIa`, `WidgetPainelAgenteIa` e `PainelAgenteIa`.
- Garantir teardown limpo de `TelaDeAbertura` e de `ControladorAplicativo` (incluindo `main_test.py` sem vazar janelas *top-level* nem instâncias de `GerenciadorAgenteIa`).
- Manter 100% de cobertura comportamental e conformidade estrita com `AGENTS.md` e MyPy.

**Non-Goals:**
- Reprojetar o protocolo ACP, alterar regras de negócio do compilador (como voltar a aceitar PNG) ou mudar o design visual dos painéis.
- Modificar `conftest.py` para mascarar segfaults (o objetivo é eliminar a causa-raiz C++/Qt).

## Decisions

### 1. Hierarquia Tipada de Exceções na Compilação (`ErroValidacaoCroqui` e `ErroValidacaoCompilacao`)
- **Decisão**:
  - Criar `class ErroValidacaoCroqui(ValueError)` em `scripts/preparar_submissao_lib.py` e levantá-la exclusivamente nas validações genuínas de conteúdo/schema do croqui:
    - Rejeição de imagem `.png` em `processar_caminho_imagem`
    - Falhas de auditoria de UIDs obrigatórios (`auditar_uids_obrigatorios`)
    - Falhas de validação geométrica/semântica de POIs (`validar_pontos_de_interesse_recursivo`)
    - Falhas de validação estrutural/Protobuf ao carregar YAML (`json_format.ParseDict` em `compilar_croqui`)
  - Criar `class ErroValidacaoCompilacao(RuntimeError)` em `scripts/deploy_generated.py`.
  - No agregador de `deploy()`, levantar `ErroValidacaoCompilacao(...) from excecoes[0]` **somente se** `excecoes` não for vazia e `all(isinstance(exc, ErroValidacaoCroqui) for exc in excecoes)`. Se houver **qualquer** outra exceção (`TypeError`, `KeyError`, `AttributeError`, `FileNotFoundError`, vazamento de extensão *Shadow State*, erro inesperado de thumbnail ou lista vazia com erro interno), levantar `RuntimeError(...) from excecoes[0]` (ou sem `from` se não houver causa).
  - Em `editor/core/croqui_experimental.py`, preservar o tipo `ErroValidacaoCompilacao` com `raise ErroValidacaoCompilacao(f"Erro durante a compilação do croqui: {e!s}") from e` e manter `raise RuntimeError(f"Erro durante a compilação do croqui: {e!s}") from e` para todas as demais exceções.
  - Em `editor/core/workspace.py`, substituir a busca de substrings em `eh_erro_validacao_compilacao_croqui(erro)` por uma verificação tipada que inspeciona `erro` e sua cadeia `__cause__` quanto a `(ErroValidacaoCroqui, ErroValidacaoCompilacao)`.
- **Alternativas consideradas**:
  - *Filtrar por listas de substrings de mensagens de erro*: rejeitado por ser frágil, sujeito a falsos positivos/negativos e contrário ao princípio Fail-Fast.
  - *Tratar `ValueError` genérico como validação*: rejeitado porque `ValueError` também ocorre em bugs internos de bibliotecas Python/Protobuf/Pillow; usar subclasse dedicada (`ErroValidacaoCroqui`) elimina ambiguidade mantendo 100% compatibilidade com `except ValueError` existente.

### 2. Imagens `.webp` Sintéticas na Fábrica do Robô Caótico
- **Decisão**: Substituir `_salvar_png_sintetico` em `editor/caos/fabrica_dataset_caos.py` por `_salvar_webp_sintetico` usando `PIL.Image` (já dependência direta `pillow` no projeto) gerando arquivos `.webp` válidos para `normal` (`mapa_setor.webp`, `thumbnail.webp`) e `toxico` (`parede_toxica.webp`, `micro_4x4.webp`). Atualizar o teste `fabrica_dataset_caos_test.py` para executar `GerenciadorCroquiExperimental.compilar_croqui()` de fato nos dois datasets.
- **Alternativa considerada**: Usar `QImage.save(..., "WEBP")`, descartada em favor de Pillow para manter a fábrica independente de plugin de formato Qt no ambiente headless/offscreen e consistente com o restante do compilador.

### 3. `QThread` Dedicadas + `@Slot` + `QueuedConnection` no Subsistema ACP
- **Decisão**:
  - `editor/ia/cliente_acp.py`: substituir `threading.Thread` por `_ThreadEventLoopAcp(QThread)` que executa o loop `asyncio` em `run()` e encerra via `wait(3000)` em `encerrar()`. Quebrar o ciclo de referência `ClienteAcp <-> _AdaptadorClienteSdk` (limpando `_adaptador` em `encerrar()` e usando referência fraca ou limpeza explícita).
  - `editor/ia/gerenciador_agente_ia.py`: substituir as duas `threading.Thread` (`WorkerGeracaoResumoPr` e `aquecer_se_configurado`) por subclasses dedicadas de `QThread` (`_ThreadDiffPr` e `_ThreadAquecimentoIa`), eliminando `_EmissorAquecimentoIa`. Decorar todos os slots conectados a `ClienteAcp` e às `QThread`s com `@Slot(...)`, conectar explicitamente com `Qt.ConnectionType.QueuedConnection` (inclusive substituindo `connect(self.autenticacao_concluida.emit)` por slot nomeado `_ao_autenticacao_concluida` para desconexão determinística), e desconectar explicitamente todos os sinais em `_limpar_recursos()` / `encerrar()`.
  - `editor/views/painel_agente_ia.py`: substituir as duas `threading.Thread` (`carregar_catalogo_async` e `_instalar_agente_async`) por subclasses de `QThread` (`_ThreadCarregarCatalogoAcp` e `_ThreadInstalarAgenteAcp`), eliminando `_EmissorBackgroundPainel`. Decorar slots com `@Slot(...)` e usar `Qt.ConnectionType.QueuedConnection`. Implementar `closeEvent()` em `WidgetPainelAgenteIa` e `PainelAgenteIa` invocando `self.encerrar()`, que desconecta sinais e aguarda `wait(2000)` das threads ativas.
- **Alternativa considerada**: Manter `threading.Thread` e apenas drenar `processEvents()` nos testes — rejeitada porque `QAdoptedThread` + TLS destructor fora do GIL no Linux continua sendo uma condição de corrida C++ real inclusive em produção.

### 4. Encerramento Determinístico em `TelaDeAbertura` e `ControladorAplicativo`
- **Decisão**:
  - `editor/views/tela_de_abertura.py`: decorar os callbacks das `TarefaAssincrona` com `@Slot(...)` e conectar com `Qt.ConnectionType.QueuedConnection`; extrair método público `encerrar()` invocado por `closeEvent()` que para `_timer_reenvio`, encerra `servidor_oauth`, desconecta e aguarda `wait(2000)` em todas as `_tarefas_ativas`. Em `editor/views/tela_de_abertura_test.py`, garantir fechamento explícito das instâncias criadas antes da coleta pelo Python para que `closeEvent()`/`encerrar()` execute antes do destrutor C++.
  - `editor/main.py`: quando `ControladorAplicativo` cria o `GerenciadorAgenteIa` próprio com `parent=self.app`, rastreá-lo e encerrá-lo/desvinculá-lo (`encerrar()`, `setParent(None)`, `deleteLater()`) em `encerrar_servidores_locais()`.
  - `editor/main_test.py`: garantir que cada teste encerre seus controladores e janelas *top-level* criados, eliminando o acúmulo de ~80 widgets zumbis e ~27 `GerenciadorAgenteIa` em `QApplication`.

## Risks / Trade-offs

- **[Risco] Desconexão de sinais já desconectados lança `RuntimeError` em PySide6** → **Mitigação**: encapsular cada `disconnect` em helper interno dedicado que trata somente o estado já desconectado de forma determinística e mantém 100% de cobertura (ou rastreia explicitamente se a conexão está ativa).
- **[Risco] Quebra de testes existentes que verificam a mensagem `"Erro durante a compilação"`** → **Mitigação**: preservar exatamente o prefixo `"Erro durante a compilação do croqui: ..."` tanto em `ErroValidacaoCompilacao` quanto em `RuntimeError`.
- **[Risco] `SIGSEGV` só se manifestava em Linux (`ubuntu-latest`) e não localmente no Windows** → **Mitigação**: validar localmente ausência de ciclos de referência, zero widgets/gerenciadores vazados e redução drástica no tempo de `estilo_test.py`, e validar em Linux no CI do PR (inclusive re-executando o workflow de testes para confirmar estabilidade).
