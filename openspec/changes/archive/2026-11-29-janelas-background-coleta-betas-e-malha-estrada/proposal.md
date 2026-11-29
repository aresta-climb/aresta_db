# Proposal

## Why

Atualmente, tanto o Wizard de coleta de betas (`DialogoColetarBetas`) quanto o diálogo de geração de malha rodoviária (`DialogoProgressoMalhaEstrada`) são abertos de forma modal via `.exec()`, bloqueando integralmente a `JanelaPrincipal` do Editor durante operações longas de rede (dezenas de segundos a minutos) mesmo já executando em `QThread` em segundo plano. Transformá-los em janelas independentes não-modais vinculadas por sessão de croqui permite que o curador continue editando dados, mapas, imagens e navegação em paralelo com feedback contínuo de progresso na barra superior.

## What Changes

- **Janelas independentes top-level por sessão de croqui**: `DialogoColetarBetas` e `DialogoProgressoMalhaEstrada` passam a operar como janelas independentes não-modais (`Qt.WindowType.Window`, `parent=None` para não ficarem travadas sempre acima do editor no Windows), aplicando o ícone nativo do canal (`aplicar_icone_janela_nativa`), exibindo título dinâmico com o nome do croqui/pico e uma faixa superior de vínculo com botão `"Ir para o Editor ↗"` para focar a `JanelaPrincipal` dona.
- **Coordenador de janelas/tarefas em background por `JanelaPrincipal` e pílulas na `toolbar_superior`**: Cada `JanelaPrincipal` gerencia suas tarefas ativas (instância única por tarefa/pico dentro do croqui), exibindo no canto direito da `toolbar_superior` pílulas clicáveis com progresso em tempo real (`⏳`), estado de seleção, conclusão (`✅`) ou falha (`⚠️`) que trazem a janela secundária para frente ao clicar e só desaparecem quando o usuário fecha a janela secundária (`"Fechar"` ou `X`), além de adiar gravações caso `Ctrl+S` (`_salvando`) esteja em voo e encerrar janelas filhas ao fechar/trocar o croqui.
- **Coleta de Betas incremental em micro-lotes de 10 vias**: `WorkerColetaBetas` drena incrementalmente `RoteadorMidiasCroqui.drenar_novos_candidatos()` a cada 10 escaladas concluídas (e no encerramento/cancelamento), gravando cada micro-lote imediatamente no `CroquiController` (filtrando `escalada_uid` eventualmente excluídos durante a busca), disparando `NotificacaoToast` ao concluir ou falhar (`erro_fatal`), exibindo botão `"Fechar"` ao finalizar e sincronizando a lista de escaladas enquanto a janela estiver no estado inicial de seleção.
- **Geração de Mapa de Pontos Rodoviários desacoplada do formulário**: A execução de `WorkerGeracaoMalhaEstrada` e `DialogoProgressoMalhaEstrada` deixa de depender do ciclo de vida efêmero do `WidgetMensagemCoordenada` (permitindo navegar livremente na árvore de `Dados`), grava `pico.malha_estrada` automaticamente ao concluir com `NotificacaoToast` e botão `"Fechar"`, e aborta explicitamente com erro claro (sem gravar) caso o `Pico` tenha sido removido ou sua coordenada `(latitude, longitude)` tenha sido alterada durante a geração.

## Capabilities

### New Capabilities
<!-- Nenhuma nova capability isolada; os comportamentos estendem diretamente as capabilities existentes do Editor. -->

### Modified Capabilities
- `editor-area-principal`: Coordenação de janelas em segundo plano por `JanelaPrincipal`, pílulas clicáveis de progresso/aviso persistente ancoradas à direita na `toolbar_superior`, fila de commits durante `_salvando` e encerramento coordenado ao fechar/trocar croqui.
- `curation-panel`: Execução não-modal em janela independente de `DialogoColetarBetas` com vínculo ao croqui, instância única por janela, sincronização na fase de seleção, persistência incremental em micro-lotes de 10 vias (ignorando vias excluídas), `NotificacaoToast` e botão `"Fechar"`.
- `editor-campo-coordenada-e7`: Execução não-modal em janela independente de `DialogoProgressoMalhaEstrada` desacoplada do `WidgetMensagemCoordenada`, instância única por `Pico`, persistência automática imediata com `NotificacaoToast`, botão `"Fechar"` e aborto com aviso caso o `Pico` seja excluído ou mude de coordenada.

## Impact

- **Módulos afetados**:
  - Novo módulo desacoplado `editor/views/gerenciador_tarefas_background.py` (e `gerenciador_tarefas_background_test.py`) para coordenação por `JanelaPrincipal`, faixa de vínculo, pílulas na `toolbar_superior` e fila pós-salvamento.
  - `coleta_de_betas/curadoria/dialogo_coletar_betas.py`, `coleta_de_betas/curadoria/painel_curadoria.py` e respectivos `_test.py`.
  - `editor/views/widget_mensagem_coordenada.py` e `editor/views/widget_mensagem_coordenada_test.py`.
  - `editor/legacy_views/area_principal.py` e `editor/legacy_views/area_principal_test.py`.
- **Compatibilidade e dependências**: Sem novas dependências externas e sem mudanças em schemas Protobuf; preserva os métodos síncronos/auxiliares usados por testes unitários diretos e mantém 100% das mutações via `CroquiController` (`QUndoCommand`).
