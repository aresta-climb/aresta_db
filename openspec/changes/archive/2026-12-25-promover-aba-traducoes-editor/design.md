# Design

## Context

Veja `proposal.md` para motivação e escopo. Esta é a **PR 2 de 2** da frente de promoção da aba **Traduções** (`page:traducoes`, `PEA-0023`), construída sobre a PR 1 (`5e7a30b8`, `estabilizar-ux-traducoes-editor`).

## Goals / Non-Goals

**Goals:**
- Realizar corte limpo completo de `--habilitar-traducoes`, `FlagsExperimentais.traducoes` e `incluir_traducoes` sem deixar nenhum fallback ou parâmetro morto.
- Garantir cobertura contínua de Traduções no Robô Caótico (incluindo oráculo de hash de estado em memória para traduções, dataset normal/tóxico com sidecars `en`/`ar` e ação interativa dedicada na Fase B).
- Garantir verificação ponta a ponta de Traduções no Smoke Test pós-build offline (`smoke_test_pacote.py`) sem violar o isolamento de PySide6 no processo orquestrador.

**Non-Goals:**
- Promover `--habilitar-acp` ou `--habilitar-navegacao` (permanecem experimentais).
- Alterar contratos de `aresta_api` ou o comportamento interno já estabilizado de `WidgetEditorTraducoes`.

## Decisions

### 1. Corte limpo de `traducoes` nas flags experimentais e no avaliador de qualidade
- **Decisão**: Remover `FLAG_HABILITAR_TRADUCOES`, o atributo `FlagsExperimentais.traducoes`, `TAREFAS_TRADUCOES_QUALIDADE` e o parâmetro `incluir_traducoes` de `obter_resumo_escala_qualidade` e `avaliar_nota_qualidade_croqui`.
- **Por quê**: Segue estritamente o Princípio VIII (corte limpo, proibição de parâmetros legados opcionais) e simplifica toda a superfície de configuração (`FlagsExperimentais` passa a conter exatamente `acp: bool = False` e `navegacao: bool = False`).

### 2. Oráculo de hash de estado e fuzzing determinístico de Traduções no Robô Caótico
- **Decisão**:
  - Em `oraculos_caos.calcular_hash_estado_modelo(model)`, iterar sobre `sorted(model.obter_traducoes_em_memoria().items())` e hashear `b"trad:" + locale + uid + campo + texto + hash_origem + origem` em ordem determinística.
  - Em `fabrica_dataset_caos.py`, definir `croqui.idioma_original = "pt-BR"` e gravar `i18n/en.yaml` (com entrada `humano` atualizada e entrada `desatualizada` de `ia`) e `i18n/ar.yaml` (com entrada RTL `ia`) tanto no croqui normal quanto no tóxico.
  - Em `motor_robo_caotico.py`, incluir o índice `7` (`pagina_traducoes`) em `trocar_aba` e adicionar a ação `interagir_editor_traducoes` no `catalogo_acoes` da Fase B, exercitando determinística e reproduzivelmente: seleção de idioma (incluindo `ar` RTL), busca/filtro, edição direta com consolidação (`forcar_consolidacao_pendente`), aprovação humana (`btn_aprovar_revisao`), limpeza (`btn_limpar`) e `ir_para_proximo_pendente`.
- **Por quê**: Garante que qualquer regressão futura de simetria Undo/Redo, mutação direta fora de `QUndoStack` (Princípio VIII/X), corrupção de diário ou crash Qt na aba de Traduções seja detectada automaticamente pelas campanhas do Robô Caótico.
- **Atenção ao `QMessageBox` modal no Caos**: Quando `alterar_combo_box` alterar `idioma_original` para um idioma com sidecar existente (ex.: `en` ou `ar`), ou quando um rascunho Markdown inválido disparar confirmação, o vigia modal já existente em `motor_robo_caotico.py` fecha o `QMessageBox` sem bloquear o loop de eventos.

### 3. Validação pós-build offline de Traduções no `smoke_test_pacote.py`
- **Decisão**:
  - Em `preparar_ambiente_smoke_test`, incluir `idioma_original: pt-BR` e `resumo: Falésia clássica para validação do pacote.` no `croqui.yaml` do croqui oficial de smoke.
  - Em `executar_smoke_test_pacote`, entre `aresta_particionar_pdf_croqui` e `aresta_salvar`, executar chamadas MCP HTTP puras:
    1. `aresta_listar_traducoes_pendentes` (`{"idioma": "en"}`) para confirmar exposição padrão da ferramenta e capturar o `uid` do campo `resumo`;
    2. `aresta_salvar_traducoes_croqui` gravando traduções em `en` e `ar` (RTL);
    3. `aresta_focar_elemento({"alvo": "page:traducoes/ar"})` seguido de `aresta_capturar_canvas({"alvo": "traducoes"})` para exercitar a instanciação real de `WidgetEditorTraducoes` e renderização RTL no binário empacotado;
    4. Após `aresta_salvar`, inspecionar o diretório `croquis/*/compilado/traducoes/` confirmando a existência dos arquivos binários não vazios `en.binarypb` e `ar.binarypb`.
- **Por quê**: Exercita todo o pipeline real no pacote distribuído (PyInstaller/MSIX, macOS Intel/ARM64, Flatpak Linux) preservando 100% o isolamento sem PySide6 no processo orquestrador.

```mermaid
flowchart TD
    A["CLI Editor sem flags experimentais"] --> B["JanelaPrincipal: aba Traduções visível por padrão"]
    A --> C["Dados + MCP: idioma_original e ferramentas de tradução ativos"]
    A --> D["Painel de Qualidade: etapa2_traducoes_croqui sempre avaliada"]
    B --> E["Robô Caótico: oráculo hash + dataset i18n + interagir_editor_traducoes"]
    C --> F["Smoke Test Pós-Build: MCP listar/salvar en+ar -> focar/capturar -> binarypb"]
```

## Matriz de Integração Transversal

| Ponto de Integração | Como esta mudança se integra | Verificação planejada |
|---|---|---|
| **Criação do zero** (`criar_novo_croqui`) | Já grava `idioma_original: pt-BR` (PR 1); agora o campo e a aba ficam imediatamente visíveis sem flags. | Validado em `area_principal_test.py`. |
| **Carregamento** (`carregador_croqui.py`) | Carrega `i18n/*.yaml` e sempre inclui `etapa2_traducoes_croqui` na avaliação inicial de qualidade. | `carregador_croqui_test.py`. |
| **Edição** (`WidgetEditorDados`, `WidgetEditorTraducoes`, MCP) | `Croqui.idioma_original`, `page:traducoes` e ferramentas MCP de tradução ativos por padrão; apenas `mapa_navegacao` continua oculto quando `navegacao=False`. | `widget_editor_dados_test.py`, `registro_ferramentas_test.py`, `ferramentas_conhecimento_test.py`, `ferramentas_traducao_test.py`. |
| **Exclusão / Renomeação** (`CmdRemoverRepeated`, `CmdAlterarCampo`) | Inalterado (já validado e coberto pelo oráculo de hash do Robô Caótico). | `oraculos_caos_test.py` e `motor_robo_caotico_test.py`. |
| **Persistência em background** (`TarefaSalvamento`, `aresta_salvar`) | Exercitada no binário real pelo Smoke Test pós-build (verificando `traducoes/{en,ar}.binarypb`) e pela ação `salvar_croqui` do Robô Caótico. | `smoke_test_pacote_test.py` e `motor_robo_caotico_test.py`. |
| **Recompilação experimental** (`GerenciadorCroquiExperimental.compilar_croqui`) | Exercitada diretamente no Smoke Test pós-build ao importar o croqui oficial, traduzir e chamar `aresta_salvar`. | `smoke_test_pacote_test.py`. |
| **Descarte (`Discard`)** | Preservado intacto; nenhuma alteração no ciclo de descarte. | Coberto por `area_principal_test.py` e `comandos_traducao_test.py`. |
| **Recuperação de diário** (`GerenciadorDiario`) | Auditada em todos os passos do Robô Caótico via `verificar_integridade_diario`, incluindo `ComandoSalvarTraducao`. | `motor_robo_caotico_test.py`. |
| **Teardown / Encerramento** | Exercitado ao fim do Smoke Test (código 0) e do Robô Caótico (`encerrar_recursos`). | `smoke_test_pacote_test.py` e `motor_robo_caotico_test.py`. |
| **UX / Atalhos globais** | Exercitados via `interagir_editor_traducoes` + `desfazer_ou_refazer` no Robô Caótico e foco `page:traducoes/ar` no Smoke Test. | `motor_robo_caotico_test.py`, `smoke_test_pacote_test.py`. |
| **Robô Caótico** (`editor/caos/`) | **Integrado nesta PR**: `oraculos_caos.py`, `fabrica_dataset_caos.py` e `motor_robo_caotico.py` com testes espelhados 1:1. | `oraculos_caos_test.py`, `fabrica_dataset_caos_test.py`, `motor_robo_caotico_test.py`. |
| **Smoke Test pós-build** (`smoke_test_pacote.py`) | **Integrado nesta PR**: valida listagem, gravação `en`/`ar`, foco/captura RTL e compilação de `traducoes/*.binarypb` em subprocesso real. | `smoke_test_pacote_test.py`. |

## Risks / Trade-offs

- **Risco: Testes existentes esperando `nota_maxima` sem traduções ou `acao_nav_traducoes.isVisible() is False`** → Mitigação: atualizar todos os testes mapeados na auditoria global (`flags_experimentais_test.py`, `avaliador_nota_qualidade_test.py`, `carregador_croqui_test.py`, `area_principal_test.py`, `widget_editor_dados_test.py`, `widget_painel_qualidade_test.py`, `main_test.py`, `ferramentas_conhecimento_test.py`, `ferramentas_traducao_test.py`, `registro_ferramentas_test.py`, `sessao_headless_test.py`) e rodar a suíte completa antes do PR.
- **Risco: Robô Caótico acionar edição na aba Traduções sem consolidar o debounce de 250ms antes de auditar o oráculo** → Mitigação: a ação `interagir_editor_traducoes` chama `editor_trad.forcar_consolidacao_pendente()` explicitamente após digitar (espelhando o comportamento real de `FocusOut`/`Ctrl+S`/`Ctrl+Z`), garantindo determinismo e zero flakiness temporal no oráculo de simetria.
- **Risco: `smoke_test_pacote.py` importar PySide6 indiretamente** → Mitigação: manter 100% das novas verificações em HTTP/JSON + `Path.glob` puros e validar pelo teste já existente `test_smoke_test_pacote_isola_pyside6_no_host_e_reconfigura_utf8_cli`.
