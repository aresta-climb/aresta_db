# Proposal

## Why

A auditoria real da coleta de betas na Gruta do Baú (`339` vias) revelou quatro limitações estruturais que reduzem drasticamente a revocação (*recall*) de vídeos reais e inflam desnecessariamente os arquivos de curadoria:

1. **Diluição de ranking ao concatenar `Pico.cidade` junto com `Pico.nome` na mesma query**: enviar `"Um Lugar para ser Feliz Gruta do Baú Pedro Leopoldo"` ao YouTube `InnerTube` (e ao `ddgs`) faz os 4 tokens geográficos (`Gruta + Baú + Pedro + Leopoldo`) dominarem o ranking BM25/neural, enterrando vídeos legítimos que citam apenas o pico (`"Um Lugar Para Ser Feliz 6sup - Gruta do Baú"`, `GJvrBatjVso`, ou `"Via Kero Mais - Gruta do Baú"`, `kJbSMqgBoak`) em favor de vídeos genéricos de turismo e day-use.
2. **Truncamento prematuro em `max_resultados=10` no `InnerTube`**: uma única resposta JSON já traz em memória `~30+` itens (vídeos tradicionais e prateleiras de Shorts), mas o corte nos 10 primeiros descarta gratuitamente vídeos reais posicionados logo após um carrossel turístico de Shorts.
3. **Silo `1:1` por escalada desperdiçando vídeos de outras vias do mesmo croqui**: quando a busca da via `Onda de Calcário` retorna o vídeo da `Rayovac` (`QojDoe_80oE`), da `Titanic` (`Q13gcICgw74`) ou da `1ª Dose` (`jIOFoflR3DE`), o extrator descarta esses itens por não baterem com a via que originou a query — perdendo-os caso não reapareçam na busca individual da outra via. Além disso, `normalizar_url` trata `/shorts/<id>` e `/watch?v=<id>` como URLs distintas para o mesmo vídeo do YouTube.
4. **Poluição massiva por itens `[Auto-filtrado: ...]` e falhas engolidas**: gravar descartes automáticos em `betas_rejeitados` gerou `3,8 MB` de ruído repetido nos `curadoria_betas.yaml` do repositório (`9.087` entradas para apenas `417` URLs únicas na Gruta do Baú) e impedia re-crawlear vias sem betas quando `apenas_sem_coleta=True` (agravado por um `except Exception: continue` silencioso em `WorkerColetaBetas`).

## What Changes

- **Queries Duplas Desacopladas (`<via> <pico>` e `<via> <cidade>`) e Leitura Integral da Página**:
  - `ExtratorYouTube` passa a disparar sempre duas queries separadas (`<via> <pico>` e, quando `cidade` existir e não estiver contida em `pico`, `<via> <cidade>`) lendo até `max_resultados=50` itens por página JSON do `InnerTube`.
  - `ExtratorBlog` (`ddgs`) passa a executar as 4 frentes (`instagram`, `tiktok`, `facebook`, `geral`) tanto para `<via> <pico> escalada` quanto (quando aplicável) para `<via> <cidade> escalada`.
- **Coleta a Nível de URL e Roteador Global Multi-Via (`RoteadorMidiasCroqui`)**:
  - Novo módulo independente `coleta_de_betas/extratores/roteador_croqui.py` (com espelhamento `roteador_croqui_test.py`) que recebe mídias brutas deduplicadas por identidade canônica (incluindo unificação por `video_id` no YouTube entre `/shorts/<id>` e `/watch?v=<id>`) e cruza cada URL válida (`not eh_url_bloqueada` + `menciona_contexto_local`) contra **todas as vias não-placeholder do croqui inteiro** (`1 URL -> N vias`), inclusive durante coletas parciais por setor ou seleção de vias, anexando a cada via apenas os snippets pertinentes a ela e buscando embeds HTML em blogs aprovados no máximo 1 vez por URL.
  - Refinamento de `menciona_nome_via`: exigência estrita de fronteira de tokens inteiros (evitando falsos positivos no meio de palavras como `"PineDrama"`), supressão de ocorrências precedidas de `"setor "` quando o nome da via coincidir com um setor do croqui, e priorização de *longest-match* quando uma via for superstring de outra no mesmo croqui.
- **Remoção Integral dos Betas Auto-Filtrados (Corte Limpo — Princípio VIII) e Fail-Fast**:
  - `betas_rejeitados` volta a armazenar exclusivamente rejeições humanas e remoções explícitas (`aresta_remover_betas`).
  - **BREAKING (interno)**: remoção da geração de `[Query: ... | Auto-filtrado: ...]`, de `extrair_titulo_original_auto_filtrado`, de `CroquiController.reavaliar_betas_auto_filtrados`, de `CroquiController.adicionar_betas_rejeitados_lote` e dos contadores `novos_rejeitados_adicionados` / `auto_filtrados_promovidos` em `aresta_coletar_betas`.
  - Remoção do `except Exception: continue` silencioso em `WorkerColetaBetas._coletar_escalada` (respeitando Fail-Fast).
  - Limpeza imediata das entradas `[Query: ... | Auto-filtrado: ...]` residuais nos 4 arquivos `database/*/curadoria_betas.yaml` existentes no repositório.
- **Re-crawl Automático de Vias Sem Betas (`apenas_sem_coleta`)**:
  - `ja_possui_coleta` passa a ser `True` apenas quando a escalada já possuir ao menos 1 item em `Escalada.betas`, `betas_nao_scorados` ou `betas_nao_revisados`. Vias com 0 resultados anteriores (ou que possuam apenas rejeições humanas em `betas_rejeitados`, que continuam bloqueadas contra re-importação) voltam a ser buscadas automaticamente quando novas coletas forem disparadas.

## Capabilities

### New Capabilities
<!-- Nenhuma nova capability raiz; as mudanças evoluem as capabilities existentes. -->

### Modified Capabilities
- `media-scraping`: queries duplas desacopladas (`<via> <pico>` e `<via> <cidade>`), leitura integral da página do `InnerTube` (`max_resultados=50`), deduplicação unificada de vídeos/Shorts do YouTube por `video_id`, roteamento multi-via a nível de URL (`RoteadorMidiasCroqui`) com fronteira de tokens/desambiguação de setor/superstring, e remoção dos registros auto-filtrados em `betas_rejeitados`.
- `curation-panel`: integração do `WorkerColetaBetas` e `DialogoColetarBetas` com o roteador multi-via do croqui, execução Fail-Fast sem engolir exceções, remoção do fluxo de auto-filtrados e critério de `ja_possui_coleta` re-crawleando vias sem betas aprovados ou pendentes.
- `editor-controle-mcp`: atualização de `aresta_coletar_betas` (e `aresta_adicionar_betas_revisao`) para roteamento multi-via no croqui, novo critério de `apenas_sem_coleta` e remoção dos contadores/lógica legada de auto-filtrados.

## Impact

- **Código de Produção**: `coleta_de_betas/extratores/{roteador_croqui,youtube,blog,deduplicador,__init__}.py`, `coleta_de_betas/curadoria/dialogo_coletar_betas.py`, `editor/controllers/croqui_controller.py`, `editor/mcp/ferramentas_betas.py`.
- **Testes Espelhados 1:1**: `coleta_de_betas/extratores/{roteador_croqui_test,youtube_test,blog_test,deduplicador_test}.py`, `coleta_de_betas/curadoria/{dialogo_coletar_betas_test,painel_curadoria_test}.py`, `editor/controllers/croqui_controller_test.py`, `editor/mcp/ferramentas_betas_test.py`.
- **Dados e Skills**: limpeza dos itens `[Auto-filtrado: ...]` em `database/{br_mg_igarape_pedra_grande,br_mg_lagoa_santa_gruta_da_lapinha,br_mg_pedro_leopoldo_gruta_do_bau,br_mg_sete_lagoas_sinuosa}/curadoria_betas.yaml` e atualização de `.agents/skills/coletar_betas_croqui/SKILL.md`.
- **Schema Protobuf (`aresta_api`)**: nenhuma alteração em `beta.proto` ou `croqui.proto`.
