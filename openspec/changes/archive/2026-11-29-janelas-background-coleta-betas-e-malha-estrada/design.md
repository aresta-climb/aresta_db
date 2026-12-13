# Design

## Context

Conforme detalhado em `proposal.md`, `DialogoColetarBetas` e `DialogoProgressoMalhaEstrada` já utilizam `QThread` (`WorkerColetaBetas` com `CoordenadorColetaParalela`/`RoteadorMidiasCroqui` e `WorkerGeracaoMalhaEstrada`), mas são invocados via `.exec()` modal e acoplados localmente aos widgets que os abriram (`PainelCuradoria` e `WidgetMensagemCoordenada`). Além disso, o Editor suporta múltiplas instâncias simultâneas de `JanelaPrincipal` (uma por croqui aberto) e salvamento assíncrono em background (`TarefaSalvamento` sob `self._salvando`), que ao finalizar com `database_modificado=True` recarrega arquivos externos do disco em `self.croqui_model`.

## Goals / Non-Goals

**Goals:**
- Desbloquear integralmente a `JanelaPrincipal` durante coleta de betas e geração de malha rodoviária usando janelas top-level reais que possam ir para trás do editor e minimizar independentemente no Windows/Linux/macOS.
- Tornar inequívoco a qual croqui/pico cada janela pertence e permitir trazê-la de volta ao foco por pílulas vivas e persistentes na `toolbar_superior`.
- Garantir integridade transacional no `CroquiModel` e `QUndoStack` sem uso de `Mutex` sobre o modelo, confinada 100% ao Event Loop principal do Qt, incluindo proteção contra edições concorrentes e salvamentos em voo.

**Non-Goals:**
- Continuar tarefas em background após o fechamento da `JanelaPrincipal` dona daquele croqui.
- Alterar o protocolo ou comportamento das ferramentas MCP (`aresta_coletar_betas` e `aresta_gerar_malha_estrada`).
- Persistir estado de progresso de downloads inacabados em disco entre reinicializações do aplicativo.

## Decisions

### 1. Janelas Independentes Top-Level (`parent=None`, `Qt.WindowType.Window`) com Faixa de Vínculo e Ícone Nativo
- **Decisão**: Em modo não-modal, as janelas são configuradas com `parent=None` e `Qt.WindowType.Window`, aplicando `QIcon` e `aplicar_icone_janela_nativa(int(self.winId()), caminho_icone)` em `showEvent`. No topo do layout, exibem o componente reutilizável `FaixaVinculoCroqui` contendo o nome do croqui (e do `Pico`, quando aplicável) e um botão `"Ir para o Editor ↗"` que aciona `ativar_janela_existente(janela_principal)`. O título da janela no SO atualiza dinamicamente com `[<Nome do Croqui>] ...`.
- **Alternativa descartada**: `QDialog(parent=janela_principal)` com `setModal(False)`. No Win32, janelas com *owner* (`GWLP_HWNDPARENT`) permanecem sempre acima da `JanelaPrincipal` no Z-order, cobrindo a área de edição mesmo quando o usuário clica no editor.

### 2. Módulo Dedicado `GerenciadorTarefasBackground` por `JanelaPrincipal` (Library-First)
- **Decisão**: Criar `editor/views/gerenciador_tarefas_background.py` contendo:
  - `FaixaVinculoCroqui(QWidget)`: cabeçalho reutilizável de contexto e foco na janela dona.
  - `GerenciadorTarefasBackground(QObject)`: instanciado 1:1 por `JanelaPrincipal`, mantendo o registro de tarefas por `chave_tarefa` (ex.: `"coleta_betas"` e `"malha_estrada:<chave_pico>"`), o container de pílulas clicáveis (`QPushButton`) ancorado à direita na `toolbar_superior` e a fila de callbacks de mutação retidos enquanto `esta_salvando()` for `True`.
- **Ciclo de estados da pílula**:
  - `selecao`: neutra (ex.: `🗂️ Coletar Betas (seleção)`).
  - `rodando`: progresso ao vivo (ex.: `⏳ Betas (30/85)` ou `⏳ Estrada: Pedreira (64%)`).
  - `concluido`: destaque verde fixo (ex.: `✅ Betas (+18)` ou `✅ Estrada: Pedreira (412 nós)`).
  - `erro`: destaque âmbar/vermelho fixo (ex.: `⚠️ Estrada: Pedreira (erro)` ou `⚠️ Betas (erro)`).
  A pílula só é removida quando a janela secundária correspondente é efetivamente fechada (`closeEvent` aceito após `"Fechar"` / `"Cancelar"`).

```mermaid
flowchart TD
    B["Botão de Origem (Betas ou Pico)"] --> G["GerenciadorTarefasBackground (1 por JanelaPrincipal)"]
    G -->|"Já existe chave"| F["showNormal + raise_ + activateWindow"]
    G -->|"Nova janela"| J["Janela Top-Level (parent=None + FaixaVinculoCroqui)"]
    J -->|"Progresso / Estado"| P["Pílula à direita na toolbar_superior"]
    J -->|"Lote 10 vias ou Malha pronta"| S{"_salvando ativo?"}
    S -->|"Sim"| Q["Retém na fila até salvamento_finalizado"]
    S -->|"Não"| C["Valida UIDs / Coordenada e grava no CroquiController"]
    C --> T["NotificacaoToast + Pílula fixa até clicar Fechar"]
```

### 3. Coleta de Betas em Micro-Lotes de 10 Escaladas + Sincronia na Seleção
- **Decisão**: Estender `WorkerColetaBetas` com o sinal `lote_pronto = Signal(object)` emitido a cada `tamanho_lote_flush = 10` escaladas concluídas dentro do callback `ao_concluir_escalada` de `CoordenadorColetaParalela.executar()`, chamando `coordenador.roteador.drenar_novos_candidatos()` (mesma primitiva atômica já validada em `GerenciadorColetaBetasMcp`), além de drenar o saldo residual ao concluir ou cancelar.
- Na UI thread, cada lote filtra apenas `escalada_uid` onde `model.obter_objeto_por_uid(uid) is not None` antes de chamar `controller.adicionar_candidatos_nao_scorados`, evitando `ValueError` caso o usuário exclua uma escalada durante a busca.
- Enquanto `DialogoColetarBetas` estiver no estado `"pronto"` (antes de iniciar a coleta), escuta `model.dado_alterado` / `model.estrutura_alterada` (coalescido) para reconciliar os checkboxes preservando marcações manuais por UID. Ao finalizar (sucesso ou `erro_fatal`), exibe o botão `"Fechar"`.

### 4. Desacoplamento da Geração de Malha Rodoviária do `WidgetMensagemCoordenada`
- **Decisão**: Quando acionado dentro de uma `JanelaPrincipal` com `GerenciadorTarefasBackground`, `WidgetMensagemCoordenada.gerar_malha_pontos_estrada()` delega a execução ao coordenador passando o objeto real `Pico` (`msg_pai` desencapsulado), `(lat_e7, lon_e7)` de partida e o `cliente_overpass`. Assim, destruir `WidgetMensagemCoordenada` ao trocar de item na árvore de `Dados` não afeta a `QThread` nem a janela de progresso.
- Ao concluir `WorkerGeracaoMalhaEstrada`, o coordenador verifica:
  1. O `Pico` ainda pertence ao `CroquiModel` atual;
  2. `pico.localizacao.latitude == lat_inicial_e7` e `pico.localizacao.longitude == lon_inicial_e7`.
  Se qualquer condição falhar, aborta sem gravar, registra erro explícito no log/rótulo da janela (`"A localização do pico foi alterada durante a geração..."`), muda a pílula para `erro` e emite `NotificacaoToast`. Caso contrário, grava `malha_estrada` imediatamente via `CroquiController.alterar_campo`, habilita `"Fechar"`, muda a pílula para `concluido` e emite `NotificacaoToast`.
- Corte limpo (sem `.exec()` modal residual): tanto quando orquestrado pelo `GerenciadorTarefasBackground` da `JanelaPrincipal` quanto quando instanciado diretamente em um `WidgetMensagemCoordenada` isolado, `DialogoProgressoMalhaEstrada` opera de forma não-modal via `.show()` e sinais da `QThread` (removendo o método bloqueante `executar_em_background`).

## Risks / Trade-offs

- **[Janela top-level órfã impedir encerramento do processo (`quitOnLastWindowClosed`)]** → Mitigação: `JanelaPrincipal._encerrar_recursos_janela()` e `carregar_croqui()` invocam obrigatoriamente `gerenciador_tarefas_bg.encerrar_tudo()`, que solicita cancelamento cooperativo aos workers, aguarda término limitado e fecha/destrói todas as janelas top-level vinculadas.
- **[Mutação em segundo plano colidir com reload pós-salvamento (`database_modificado=True`)]** → Mitigação: `GerenciadorTarefasBackground.executar_ou_agendar_mutacao(fn)` consulta `janela._salvando` na thread principal e enfileira a função para execução imediata no sinal `janela.salvamento_finalizado`.
- **[Fechamento acidental pelo `X` da janela durante execução]** → Mitigação: `closeEvent` das janelas secundárias intercepta o fechamento quando o worker está rodando, pedindo confirmação de cancelamento cooperativo antes de aceitar o evento, enquanto minimizar (`_`) ou clicar no editor mantém a execução normalmente.
