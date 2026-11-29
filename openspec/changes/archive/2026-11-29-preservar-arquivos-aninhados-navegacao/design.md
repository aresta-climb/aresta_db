# Design

## Context

Veja `proposal.md` para a motivação completa. Durante `TarefaSalvamento` e `deploy_generated.py`, `corrigir_database` invoca `limpar_arquivos_nao_utilizados` (`scripts/preparar_submissao_lib.py`). Hoje, `coletar_referencias_arquivos` expande recursivamente apenas arquivos `.md` (`processar_md`), tratando `.yaml` como folhas opacas. Como `Pico.mapa_navegacao` (`mapa_navegacao.yaml`) aninha `MapaNavegacaoPico.base_vetorial` (`base_navegacao.yaml`) e `MarcoNavegacao.caminho_foto` (`imagens/*.webp`), o segundo salvamento remove `base_navegacao.yaml` do disco e do `cache_md`.

## Goals / Non-Goals

**Goals:**
- Garantir que referências aninhadas em qualquer profundidade dentro de arquivos `.yaml` (`cache_md` em RAM ou disco) e `caminho_foto` sejam reconhecidas por `coletar_referencias_arquivos`.
- Evitar que `sanear_uids_database` (`scripts/gerenciar_uids_lib.py`) trate arquivos `.yaml` puros como seções Markdown com frontmatter.
- Garantir *Fail-Fast* (`FileNotFoundError`) em `compilar_croqui` para qualquer bloco `.yaml` externo (`malha_estrada`, `mapa_navegacao`, `base_vetorial`) cujo arquivo referenciado esteja ausente, e limpar campos `ONEOF_CONTEUDO` órfãos no `carregador_croqui.py` ao abrir rascunhos incompletos no Editor.

**Non-Goals:**
- Re-coletar automaticamente dados da Overpass/Terrarium para `br_mg_igarape_pedra_grande` (o usuário fará essa coleta manualmente pelo Editor após o push).

## Decisions

1. **Travessia recursiva unificada `processar_yaml` em `coletar_referencias_arquivos`:**
   - Adicionar conjunto `yaml_visitados: set[str]` análogo a `md_visitados`. Ao encontrar `{"caminho": "...yaml"}`, registrar a referência e carregar o dicionário correspondente priorizando `cache_md` (modo `usar_contexto_memoria_deploy` do Editor) e caindo para leitura de `pico_path / caminho_norm` quando presente no disco, invocando `varrer_objeto(dados_yaml)`.
   - Adicionar `"caminho_foto"` à tupla de chaves de imagem em `varrer_objeto`.
   - *Alternativa descartada:* Hardcodar apenas `"base_navegacao.yaml"` na lista de exceções — quebraria em múltiplos picos (`base_navegacao_2.yaml`) e não protegeria `caminho_foto` dentro de `mapa_navegacao.yaml`.

2. **Fail-Fast em `compilar_croqui` + saneamento de ponteiro ausente no `carregador_croqui`:**
   - Em `compilar_croqui` (`scripts/preparar_submissao_lib.py`), ao expandir `malha_estrada.caminho`, `mapa_navegacao.caminho` e `base_vetorial.caminho`, se o caminho não estiver em `cache_md_memoria` nem existir em `pico_path`, lançar `FileNotFoundError` explícito (respeitando o Princípio VIII do `AGENTS.md`).
   - Em `_hidratar_bloco` (`editor/core/carregador_croqui.py`), quando o arquivo referenciado por `bloco.caminho` não existir no disco durante a abertura tolerante do Editor, executar `bloco.ClearField("caminho")` além de limpar a extensão, evitando que um rascunho aberto preserve um `caminho` fantasma que voltaria a ser salvo em `mapa_navegacao.yaml`.

## Risks / Trade-offs

- **[Risco] Croquis existentes com ponteiro órfão quebrarem o deploy com Fail-Fast** → Auditamos `database/**/mapa_navegacao*.yaml`; apenas `database/br_mg_igarape_pedra_grande/mapa_navegacao.yaml` possuía o ponteiro residual `base_vetorial: {caminho: base_navegacao.yaml}`, que será removido antes de recompilar `generated/`.
