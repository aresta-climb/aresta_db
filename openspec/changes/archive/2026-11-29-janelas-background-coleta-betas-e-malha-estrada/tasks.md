# Tasks

## 1. Biblioteca de Coordenação de Tarefas e Janelas em Background

- [x] 1.1 Criar `editor/views/gerenciador_tarefas_background.py` e `editor/views/gerenciador_tarefas_background_test.py` (TDD Red-Green-Refactor, 100% de cobertura comportamental) com `FaixaVinculoCroqui` e `GerenciadorTarefasBackground` (registro singleton por chave na janela, foco `showNormal`/`raise_`/`activateWindow`, container de pílulas clicáveis nos estados `selecao`/`rodando`/`concluido`/`erro` persistentes até fechar a janela, fila de mutações durante `esta_salvando()` e encerramento cooperativo de janelas/threads).

## 2. Coleta de Betas em Janela Independente e Micro-Lotes de 10 Escaladas

- [x] 2.1 Atualizar `coleta_de_betas/curadoria/dialogo_coletar_betas.py` e `coleta_de_betas/curadoria/dialogo_coletar_betas_test.py` (TDD, 100% de cobertura) para janela top-level independente (`Qt.WindowType.Window`), `aplicar_icone_janela_nativa` em `showEvent`, título dinâmico com nome do croqui, `FaixaVinculoCroqui`, sincronização reativa de checkboxes no estado `"pronto"`, emissão incremental `lote_pronto` a cada 10 vias em `WorkerColetaBetas` ignorando UIDs excluídos, botão `"Fechar"`, confirmação em `closeEvent` durante execução e integração de status/toast.
- [x] 2.2 Atualizar `coleta_de_betas/curadoria/painel_curadoria.py` e `coleta_de_betas/curadoria/painel_curadoria_test.py` para abrir/focar `DialogoColetarBetas` de forma não-modal via coordenador da `JanelaPrincipal` (instância única por croqui) sem `.exec()` bloqueante e encerrar janelas filhas em `encerrar_recursos`.

## 3. Mapa de Pontos Rodoviários em Janela Independente Desacoplada

- [x] 3.1 Atualizar `editor/views/widget_mensagem_coordenada.py` e `editor/views/widget_mensagem_coordenada_test.py` (TDD, 100% de cobertura, removendo `monkeypatch` legado) para janela top-level não-modal `DialogoProgressoMalhaEstrada` com `aplicar_icone_janela_nativa`, `FaixaVinculoCroqui`, título dinâmico com croqui/pico, botão `"Fechar"`, execução desacoplada do ciclo de vida do widget do formulário, gravação imediata ao concluir com `NotificacaoToast` e aborto explícito com erro caso o `Pico` seja removido ou mude de coordenada durante a geração.

## 4. Integração na JanelaPrincipal, Barra Superior e Documentação

- [x] 4.1 Integrar `GerenciadorTarefasBackground` em `editor/legacy_views/area_principal.py` e `editor/legacy_views/area_principal_test.py` ancorando as pílulas à direita na `toolbar_superior` (preservando `_atualizar_acoes_contextuais` à esquerda do espaçador), conectando `salvamento_finalizado` para drenar mutações adiadas durante `_salvando` e encerrando janelas/threads em `carregar_croqui` e `_encerrar_recursos_janela`.
- [x] 4.2 Atualizar `editor/views/README.md` documentando `GerenciadorTarefasBackground` e o funcionamento não-modal das janelas de background, e validar suíte completa de testes, cobertura 100% nos módulos alterados, linter (`ruff`) e tipagem estática (`mypy`).
