# Proposal

## Why

Agentes autônomos conectados ao Editor Aresta via MCP conseguem editar, validar e salvar croquis, mas hoje esbarram em três gargalos críticos ao tentar elevar a qualidade de um croqui (*hillclimb*) e submeter o resultado:
1. Não há ferramenta MCP para abrir/atualizar Pull Requests no `aresta_db` pelo fluxo autenticado da GUI do Editor Desktop.
2. `aresta_avaliar_qualidade` devolve apenas o placar macro e ações truncadas em 3 itens sem `UID` (pensadas para cliques humanos), sem regras/limiares, sem contadores de sub-critérios, sem mapeamento das ferramentas MCP aplicáveis e com bug de roteamento multi-janela (`requer_croqui=False`).
3. Em curadoria de betas, candidatos pontuados iam integralmente para `betas_nao_revisados` (exigindo triagem manual até de itens óbvios `>= 80` ou lixo `< 30`) e a tarefa `etapa2_videos_betas` zerava de `100` para `0` diante de qualquer candidato pendente na zona de dúvida.

*Governança PEA:* Dispensa técnica explícita confirmada pelo mantenedor (processo de PEAs ainda não ativado para este ciclo).

## What Changes

- **Criação/atualização de Pull Request via MCP acoplada à GUI (`aresta_criar_pull_request`)**:
  - Disponível no modo padrão desktop (`ExperimentalWorkspace`), executando com `executar_na_thread_qt=False` e acionando `PublishController` / `TarefaPublicacao` (`QThread`) para exibir o progresso ao vivo na janela e abrir `DialogoSucessoPR` de forma não-modal (`show()`) sem bloquear o retorno JSON do MCP.
  - Preserva o *escape gate* de envio com erros de compilação tanto na GUI quanto no MCP (`permitir_com_erros_compilacao: bool = False`, retornando os erros quando `False` e permitindo prosseguir quando confirmado com `True`).
  - Suporta `salvar_antes` (padrão `True`) e `dry_run` (padrão `False`), valida guarda de atualização da loja e conflitos remotos (`status: "conflito"`), e aumenta o timeout do proxy multi-janela no `ServidorMCP` para comportar operações de rede/git longas.
  - **BREAKING (higiene fail-fast)**: remove o fallback legado que criava sessão anônima `"anonimo@arestaclimb.com"` em `TarefaPublicacao`; sem sessão autenticada válida, a submissão falha explicitamente.
- **Triagem automática de betas nos limiares canônicos (`>= 80` / `30..79` / `< 30`)**:
  - Unifica os limiares de cor na UI (`painel_curadoria.py`: verde `>= 80`, amarelo `30..79`, vermelho `< 30`) com constantes canônicas únicas (`LIMIAR_APROVACAO_AUTO_BETA = 80`, `LIMIAR_REJEICAO_AUTO_BETA = 30`).
  - `CroquiController.pontuar_betas_em_lote` e `aresta_pontuar_betas` aplicam triagem automática em um único `CmdMacro`: `>= 80` aprova direto em `Escalada.betas` (deduplicado por URL normalizada), `30..79` segue para `betas_nao_revisados` (revisão humana), e `< 30` rejeita direto para `betas_rejeitados`.
  - Atualiza a descrição da tool `aresta_pontuar_betas` e a skill `avaliar_betas_croqui` para explicitar essa régua sem lacunas.
- **Pontuação em camadas para `etapa2_videos_betas`**:
  - Substitui a pontuação binária `0/100` por 3 camadas (condicionadas a existir mídia de beta aprovada): `+50` (possui mídia aprovada) + `+25` (`betas_nao_scorados == 0`) + `+25` (`betas_nao_revisados == 0` e sem legado) = `100` pts (`concluida = True`).
- **Diagnóstico rico para *hillclimb* + estratégia anti-drift em `aresta_avaliar_qualidade`**:
  - Muda `aresta_avaliar_qualidade` para `requer_croqui=True` (corrigindo o roteamento multi-janela no croqui em memória).
  - Introduz catálogo declarativo único (*Single Source of Truth*) em `editor/core/avaliador_nota_qualidade.py` com regras, metas, cálculo de `minimo_para_concluir`/`faltam_para_concluir`/`ganho_por_item_aprox`, `autonomia_ia` (`"autonoma"`, `"parcial"`, `"requer_humano"`), lista completa de `ferramentas_mcp`, `skills_recomendadas`, `orientacao_handoff_humano`, `detalhes` por sub-critério e lista completa de `pendencias` acionáveis por `UID` (sem truncamento em 3 no motor; truncamento visual fica apenas na View `WidgetPainelQualidade`, enquanto o MCP suporta `id_tarefa`, `offset_pendencias` e `limite_pendencias`).
  - Gera dinamicamente a descrição/escala da tool `aresta_avaliar_qualidade`, corrige a docstring desatualizada do motor e adiciona testes de invariante cruzada garantindo que toda tool MCP e skill referenciada existe no catálogo real.

## Capabilities

### New Capabilities

*(Nenhuma nova capacidade raiz — todas as alterações evoluem capacidades existentes do Editor Aresta.)*

### Modified Capabilities

- `editor-controle-mcp`: adiciona `aresta_criar_pull_request` (acoplada à GUI sem bloqueio, `executar_na_thread_qt=False`, proxy com timeout estendido), altera `aresta_avaliar_qualidade` para `requer_croqui=True` com diagnóstico rico para *hillclimb*/handoff e atualiza `aresta_pontuar_betas` com triagem automática em `>= 80` / `30..79` / `< 30`.
- `editor-submissao-sugestoes`: exige sessão autenticada válida (*fail-fast*, removendo fallback anônimo legado em `TarefaPublicacao`) e formaliza o fluxo programático acionado via MCP com `permitir_com_erros_compilacao`, `dry_run` e diálogo de sucesso não-modal na GUI.
- `painel-nota-qualidade-croqui`: atualiza `etapa2_videos_betas` para pontuação em camadas (`50 + 25 + 25`), centraliza metadados declarativos das tarefas com `pendencias` por `UID` (sem truncamento no motor) e gera resumo dinâmico anti-drift.
- `avaliador-betas-subagente`: atualiza a régua de calibração e o contrato de `aresta_pontuar_betas` para `< 30` (auto-rejeitado), `30..79` (revisão humana) e `>= 80` (auto-aprovado).
- `curation-panel`: alinha o badge visual de cor de score em `CardBetaCuradoria` aos limiares canônicos compartilhados (`>= 80` verde, `30..79` amarelo, `< 30` vermelho).

## Impact

- **Editor / Submissão e GUI**: `editor/controllers/publish_controller.py`, `editor/core/worker.py`, `editor/legacy_views/area_principal.py`.
- **Editor / MCP**: `editor/mcp/servidor.py`, `editor/mcp/registro_ferramentas.py`, `editor/mcp/ferramentas_ciclo_vida.py`, `editor/mcp/ferramentas_conhecimento.py`, `editor/mcp/ferramentas_betas.py`, `docs/mcp.md`.
- **Qualidade e Betas**: `editor/core/avaliador_nota_qualidade.py`, `editor/views/widget_painel_qualidade.py`, `editor/controllers/croqui_controller.py`, `coleta_de_betas/curadoria/painel_curadoria.py`, `.agents/skills/avaliar_betas_croqui/SKILL.md`.
- **Testes espelhados (100% cobertura)**: respectivos `*_test.py` e novos testes de invariante cruzada entre motor de qualidade, catálogo MCP e skills.
