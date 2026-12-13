# Design

## Context

Veja `proposal.md` para a motivação. Este design detalha como evoluir o servidor MCP do Editor Aresta, o fluxo de publicação de Pull Requests (`PublishController` + `TarefaPublicacao`), o motor de qualidade (`avaliador_nota_qualidade.py`) e a curadoria automática de betas (`CroquiController` + `PainelCuradoriaBetas`) preservando os 12 princípios de `AGENTS.md` (responsividade `< 8 ms` na UI thread, `QUndoCommand`, TDD 100% comportamental com espelhamento 1:1, *Fail-Fast* e observabilidade no Sentry).

## Goals / Non-Goals

**Goals:**
- Expor `aresta_criar_pull_request` no servidor MCP operando apenas em `ExperimentalWorkspace`, com progresso visível em tempo real na GUI (`QProgressDialog`) e diálogo de sucesso não-modal (`DialogoSucessoPR.show()`), sem congelar a UI nem travar o retorno JSON-RPC.
- Preservar o *escape gate* de envio com erros de compilação tanto na GUI quanto no MCP (`permitir_com_erros_compilacao: bool = False`), e eliminar o fallback anônimo legado em `TarefaPublicacao`.
- Unificar os limiares de confiança de betas em duas constantes canônicas (`LIMIAR_APROVACAO_AUTO_BETA = 80`, `LIMIAR_REJEICAO_AUTO_BETA = 30`) compartilhadas entre motor, MCP, UI e skill, aplicando triagem automática atômica em `aresta_pontuar_betas`.
- Evoluir `etapa2_videos_betas` para pontuação em 3 camadas (`50 + 25 + 25 = 100`).
- Tornar `aresta_avaliar_qualidade` (`requer_croqui=True`) uma fonte completa para agentes *hillclimb* + handoff humano, com catálogo declarativo único (*Single Source of Truth*) e testes de invariante cruzada contra o catálogo real de tools MCP e skills.

**Non-Goals:**
- Não habilitar criação de PR via MCP em `LocalRepoWorkspace` nem `HeadlessWorkspace`.
- Não alterar contratos Protobuf/OpenAPI em `aresta_api`.
- Não remover a curadoria manual 1 a 1 nem os botões de lote existentes na seção `2. Betas Não Revisados` da UI.

## Decisions

### 1. Publicação de PR via MCP acoplada à GUI sem bloqueio (`executar_na_thread_qt=False`)
- **Decisão**: registrar `aresta_criar_pull_request` em `editor/mcp/ferramentas_ciclo_vida.py` com `requer_croqui=True` e `executar_na_thread_qt=False`. A execução na thread do servidor HTTP despacha na thread Qt (`DespachanteQt`) um método programático do `PublishController` (ou `JanelaPrincipal`), que:
  1. Valida `workspace.can_publish_pr()`, guarda da Store (`servico_loja.verificar_atualizacoes_disponiveis()`), sessão autenticada (`auth.obter_sessao()` — *fail-fast* sem fallback anônimo), alterações não salvas (salva automaticamente quando `salvar_antes=True`, ou falha se `salvar_antes=False` e sujo) e compilação (`eh_linha_de_erro`, falhando com lista de erros quando `permitir_com_erros_compilacao=False`).
  2. Inspeciona `croqui_experimental.yaml` e status da PR existente (atualização vs nova PR) e calcula `arquivos_modificados`. Se `dry_run=True`, retorna imediatamente sem mutar Git nem abrir diálogos.
  3. Se PR aberta, executa `sincronizar_pr_remota` fora da thread Qt (retornando `status: "conflito"` + `arquivos_conflito` caso haja conflito, sem abrir diálogo modal).
  4. Inicia `TarefaPublicacao` (`QThread`) com `QProgressDialog` visível na janela, conectando os sinais `sucesso`/`aviso`/`erro` a um `concurrent.futures.Future` aguardado na thread do FastAPI. Ao concluir, atualiza `croqui_experimental.yaml`, atualiza o estado do botão Sincronizar, exibe `DialogoSucessoPR` com `.show()` (não-modal, mantido em `self._dialogo_sucesso_pr` para evitar GC) e resolve o `Future` imediatamente.
- **Alternativa descartada**: chamar `ServicoSubmissao` diretamente sem passar pela GUI. Descartada porque o usuário quer acompanhar visualmente a criação da PR e o modal final clicável enquanto o agente trabalha ao lado.
- **Proxy multi-janela**: parametrizar `timeout_proxy_s` em `DefinicaoFerramentaMcp` (padrão `30.0`, `150.0` para `aresta_criar_pull_request`) para evitar timeout prematuro quando a chamada na porta `27378` for encaminhada a uma janela secundária.

### 2. Constantes canônicas de limiar de betas (`80` / `30`) e triagem automática
- **Decisão**: definir `LIMIAR_APROVACAO_AUTO_BETA = 80` e `LIMIAR_REJEICAO_AUTO_BETA = 30` em `editor/controllers/croqui_controller.py` (reexportadas/importadas por `coleta_de_betas/curadoria/painel_curadoria.py` e `editor/mcp/ferramentas_betas.py`).
  - Em `CroquiController.pontuar_betas_em_lote`:
    - `score >= 80`: adiciona a `Escalada.betas` (se a URL normalizada ainda não estiver aprovada na escalada), sem passar por `betas_nao_revisados`.
    - `30 <= score < 80`: move para `betas_nao_revisados` ordenado decrescente por score.
    - `score < 30`: adiciona a `betas_rejeitados` (deduplicado por URL normalizada), sem passar por `betas_nao_revisados`.
    - Tudo em um único grupo `CmdMacro` (`Pontuar Betas (MCP)`) totalmente reversível com `Ctrl+Z`.
    - Retorna `{escaladas_atualizadas, candidatos_pontuados, aprovados_automaticamente, enviados_revisao_humana, rejeitados_automaticamente}`.
  - Em `CardBetaCuradoria` (`painel_curadoria.py`): usar `>= LIMIAR_APROVACAO_AUTO_BETA` (verde), `>= LIMIAR_REJEICAO_AUTO_BETA` (amarelo) e `< LIMIAR_REJEICAO_AUTO_BETA` (vermelho).
- **Alternativa descartada**: manter `< 50` vermelho na UI e `< 30` na skill. Descartada porque deixava a faixa `30..49` ambígua e divergia entre UI e agente.

### 3. Pontuação em camadas em `etapa2_videos_betas`
- **Decisão**: quando `tem_escaladas` e `tem_midia_beta`:
  - Base mídia aprovada: `+50` pts;
  - `total_nao_scorados == 0`: `+25` pts;
  - `total_nao_revisados == 0` e sem arquivo legado `betas_pendentes.binarypb`: `+25` pts.
  - `concluida = (pontos == 100)`.
  - Sem mídia aprovada: `0` pts (`concluida = False`).
- **Alternativa descartada**: manter binária `0/100`. Descartada porque derrubava a nota de `100` para `0` sempre que sobravam candidatos na faixa amarela `30..79`.

### 4. Catálogo declarativo único (*Single Source of Truth*) e diagnóstico rico em `aresta_avaliar_qualidade`
- **Decisão**:
  - Criar em `editor/core/avaliador_nota_qualidade.py` os dataclasses `PendenciaQualidade` (`uid`, `nome`, `tipo_entidade`, `setor_uid`, `setor_nome`, `alvo_mcp`, `campos_faltantes`, `motivo`) e `EspecificacaoTarefaQualidade` (`id_tarefa`, `etapa`, `pontos_maximos`, `tipo_pontuacao`, `meta_proporcao`, `autonomia_ia`, `ferramentas_mcp`, `skills_recomendadas`, `orientacao_handoff_humano`), reunidos em `CATALOGO_ESPECIFICACOES_TAREFAS` (tupla/dicionário ordenado canônico).
  - `TarefaQualidade` carrega `especificacao` / campos derivados (`tipo_pontuacao`, `meta_proporcao`, `minimo_para_concluir`, `faltam_para_concluir`, `ganho_por_item_aprox`, `regra_pontuacao`, `autonomia_ia`, `ferramentas_mcp`, `skills_recomendadas`, `orientacao_handoff_humano`, `detalhes`, `pendencias`).
  - `avaliar_nota_qualidade_croqui` deixa de truncar `acoes` em `[:3]` nas pendências estruturadas (retorna todas as `pendencias`; `WidgetPainelQualidade` continua exibindo no máximo 3–4 botões rápidos na UI).
  - Exportar `obter_resumo_escala_qualidade()` para gerar dinamicamente a descrição da tool `aresta_avaliar_qualidade` (eliminando `"8860"` e contagens estáticas duplicadas em docstrings e descrições).
  - `aresta_avaliar_qualidade` passa a `requer_croqui=True` (ativando proxy multi-janela e guarda de croqui aberto) e aceita filtros opcionais `id_tarefa`, `offset_pendencias` (padrão `0`) e `limite_pendencias` (padrão `50`, máximo `200`).
  - Adicionar teste de contrato em `editor/mcp/registro_ferramentas_test.py` validando que 100% das `ferramentas_mcp` em `CATALOGO_ESPECIFICACOES_TAREFAS` existem no catálogo registrado do `ServidorMCP` e 100% das `skills_recomendadas` existem em `.agents/skills/<nome>/SKILL.md`.

## Risks / Trade-offs

- **Modal `DialogoSucessoPR` não-modal coletado pelo garbage collector do Python** → Manter referência `self._dialogo_sucesso_ativo` em `PublishController` e limpar via `finished` signal.
- **Execução de `sincronizar_pr_remota` / GitHub API antes do `TarefaPublicacao` na thread Qt** → Rodar checagem de status da PR aberta no GitHub e `sincronizar_pr_remota` na thread worker (fora da UI thread), entrando na thread Qt apenas para validar/salvar modelo, ler metadados, exibir `QProgressDialog` e disparar `TarefaPublicacao`.
- **Payload muito grande em `aresta_avaliar_qualidade` para croquis com 1.000+ vias** → Paginar `pendencias` por tarefa (`limite_pendencias=50` por padrão) e expor `total_pendencias`, `tem_mais_pendencias` e filtro `id_tarefa` para o agente consultar lotes sob demanda.
- **Testes existentes que verificavam `etapa2_videos_betas == 0` com pendentes ou `aresta_avaliar_qualidade` em disco sem croqui aberto** → Atualizar explicitamente os testes correspondentes junto às specs para refletir a pontuação em camadas (`50/75/100`) e `requer_croqui=True`.
