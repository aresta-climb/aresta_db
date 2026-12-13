# Design

## Context

Veja [proposal.md](proposal.md) para a motivação completa e evidências empíricas levantadas na Gruta do Baú. Atualmente, `ExtratorYouTube` e `ExtratorBlog` operam em silos `1:1` por escalada, concatenam `Pico.cidade` junto com `Pico.nome` na mesma string de busca (`montar_base_query_geografica`), truncam o JSON do `InnerTube` em `max_resultados=10` e persistem milhares de itens `[Query: ... | Auto-filtrado: ...]` em `betas_rejeitados`. Todas as mutações de estado no Editor Aresta devem permanecer atômicas na `QUndoStack` (`CroquiController`), sem bloquear a thread principal do Qt (`< 8ms`) e sem alterar o submódulo `aresta_api` (`beta.proto`).

## Goals / Non-Goals

**Goals:**
- Desacoplar as buscas com `Pico.nome` e `Pico.cidade` em duas queries independentes tanto no YouTube (`InnerTube`) quanto no `ddgs` (`ExtratorBlog`), lendo até `50` resultados por resposta do `InnerTube`.
- Introduzir coleta a nível de URL com roteamento multi-via (`1 URL -> N escaladas do croqui`) via biblioteca dedicada `coleta_de_betas/extratores/roteador_croqui.py` (Princípio II — Library-First).
- Blindar `menciona_nome_via` contra substrings parciais no meio de palavras, homônimos de setores (`"Setor Onda de Calcário"`) e superstrings entre vias do mesmo croqui (`"Dose Dupla"` vs `"Dose"`), além de unificar `/shorts/<id>` e `/watch?v=<id>` na deduplicação.
- Realizar corte limpo (Princípio VIII) de toda a infraestrutura e dados residuais de `[Auto-filtrado: ...]`, restaurar Fail-Fast nos workers de coleta e permitir re-crawl automático de escaladas sem betas/candidatos quando `apenas_sem_coleta=True`.

**Non-Goals:**
- Alterar schemas `.proto` no submódulo `aresta_api`.
- Alterar a regra de curadoria e aprovação final por `(escalada_uid, url)` na aba **Betas** ou em `aresta_pontuar_betas`.

## Decisions

### 1. Geração de Pares de Queries Geográficas Desacopladas (`montar_bases_queries_geograficas`)
- **Decisão**: Substituir a concatenação única `<via> <pico> <cidade>` por `montar_bases_queries_geograficas(nome_escalada, nome_pico, cidade) -> list[str]`, que retorna:
  1. `<via_limpa> <pico_limpo>` (quando `pico_limpo` existir);
  2. `<via_limpa> <cidade_limpa>` (adicionada sempre que `cidade_limpa` existir e `_normalizar_texto(cidade_limpa)` não estiver contido em `_normalizar_texto(pico_limpo)` — ou como query única caso `pico_limpo` seja vazio);
  3. `<via_limpa>` apenas quando ambos `pico_limpo` e `cidade_limpa` forem vazios.
  No `ExtratorYouTube`, cada base dispara um `POST /youtubei/v1/search` lendo `max_resultados=50` itens do JSON já recebido. No `ExtratorBlog`, cada base gera as 4 queries (`instagram`, `tiktok`, `facebook`, `geral`) acrescidas de `"escalada"`.
- **Alternativa considerada**: Usar aspas exatas `'"<via>" "<pico>"'` no `InnerTube` — descartada porque testes empíricos mostraram que aspas suprimem prateleiras de Shorts no YouTube (`0` resultados para `Kero Mais` e `Achados e Perdidos`).

### 2. Pool Global de URLs e `RoteadorMidiasCroqui` (`coleta_de_betas/extratores/roteador_croqui.py`)
```mermaid
flowchart TD
    Q["Queries por Escalada Selecionada\n(YouTube: via+pico, via+cidade | max=50)\n(ddgs: 4 fontes x [via+pico, via+cidade])"] --> Bruto["Itens Brutos (ItemMidiaColetada)\n(url, titulo, texto_intrinseco, snippet_serp, fonte)"]
    Bruto --> Pool["RoteadorMidiasCroqui (Thread-Safe)\nAgrupa por chave_identidade_midia(url)\n(YouTube unificado por video_id)"]
    Pool --> Bloq{"Domínio permitido?\nContexto local válido?"}
    Bloq -- Não --> Descarte["Descartado em RAM\n(zero gravação em betas_rejeitados)"]
    Bloq -- Sim --> MatchVias["Cruza contra TODAS as vias não-placeholder do croqui\n1. Fronteira de tokens + colapso + typo\n2. Ignora 'setor <nome>' se via == nome de setor\n3. Longest-match entre superstrings de vias"]
    MatchVias --> BlogEmbed{"Fonte == BLOG e\ndeu match em >= 1 via?"}
    BlogEmbed -- Sim --> Fetch1x["GET HTML leve (1x por URL no croqui)\nExtrai embeds YT/IG e roteia para vias"]
    BlogEmbed -- Não --> Saida["Drena candidatos novos por escalada_uid\n(filtrando snippets relevantes à via e\nrespeitando betas + pendentes + rejeitados humanos)"]
    Fetch1x --> Saida
```

- **Decisão**: Criar `RoteadorMidiasCroqui` recebendo o catálogo completo de vias do croqui (`AlvoRoteamentoEscalada`: `escalada_uid`, `nome_escalada`, `nome_setor`, `nome_pico`, `cidade`, `nome_croqui`) e o conjunto de nomes de setores do croqui:
  - Extratores expõem `coletar_itens_brutos(...) -> list[ItemMidiaColetada]` (além de manter `buscar(...) -> list[CandidatoMidiaBeta]` para uso isolado em biblioteca delegando internamente ao mesmo filtro).
  - **Unificação de identidade (`chave_identidade_midia`)**: em `deduplicador.py`, qualquer URL de YouTube (`watch?v=ID`, `shorts/ID`, `embed/ID`, `youtu.be/ID`) produz a chave `youtube:<ID>`, impedindo duplicatas entre `/shorts/<id>` e `/watch?v=<id>` tanto no pool quanto em `obter_urls_conhecidas_escalada` e `deduplicar_midias`.
  - **Isolamento de snippets de SERP vs. texto intrínseco**: no YouTube (`InnerTube`), título e descrição são intrínsecos ao vídeo e valem para qualquer via do croqui. No `ddgs`, cada resultado carrega seu `(titulo_serp, body_serp)`; ao montar `CandidatoMidiaBeta` para a via `V`, entram em `snippets` apenas os trechos daquela URL nos quais `V` (ou embed de blog aprovado) foi identificado, evitando contaminar o candidato com snippets concatenados de outras queries.
  - **Extração de embeds HTML 1x por URL**: o `RoteadorMidiasCroqui` mantém um conjunto de URLs de blogs cujo HTML já foi inspecionado na sessão, evitando múltiplos `GET`s caso o mesmo artigo apareça em várias buscas. Os embeds extraídos herdam o contexto aprovado do blog quando mencionam vias específicas ou são associados às vias que aprovaram o artigo original.
  - **Drenagem incremental (`drenar_novos_candidatos`)**: à medida que cada escalada termina no `ThreadPoolExecutor`, o worker alimenta o `RoteadorMidiasCroqui` e drena os novos `(escalada_uid, list[CandidatoMidiaBeta])` descobertos para *qualquer* escalada do croqui, gravando-os nos micro-lotes normais do `CroquiController`.

### 3. Fronteira de Tokens, Desambiguação de Setor e Superstrings em `menciona_nome_via`
- **Decisão**:
  1. **Fronteira estrita de tokens**: em `menciona_nome_via`, substituir `via_norm in texto_norm` e `via_compacta in texto_compacto` por verificação sobre a lista de tokens normalizados `palavras_texto = texto_norm.split()` (subsequência exata de tokens ou concatenação exata de tokens contíguos `"".join(palavras_texto[i:j]) == via_compacta`, seguida da janela de `SequenceMatcher >= 0.86` para vias com `len(via_compacta) >= 5`). Assim `"Karren Glass"` <-> `"Karrenglass"` continua funcionando, mas `"Drama"` jamais casa dentro de `"PineDrama"`.
  2. **Homônimos de Setor**: quando o nome normalizado da via pertencer ao conjunto de nomes de setores do pico/croqui (ex.: `"Onda de Calcário"`, `"Sentinela"`), remover/mascarar do texto ocorrências precedidas imediatamente pelo token `"setor"` (ex.: `"setor onda de calcario"`) antes de testar a via, exigindo uma menção independente da via fora da indicação do setor.
  3. **Superstrings entre vias do mesmo croqui**: quando uma URL casar simultaneamente com uma via `A` e uma via `B` onde os tokens normalizados de `A` são subsequência própria contígua dos tokens de `B` (ex.: `"Dose"` contida em `"Dose Dupla"`), mascarar no texto as ocorrências de `B` e manter `A` somente se `A` ainda aparecer de forma independente fora de `B`.
- **Alternativa considerada**: Deixar todos os falsos positivos de setor/substring irem para o sub-agente `AvaliadorBetas` — rejeitada porque em um roteador global `URL x todas as vias`, todo vídeo do `Setor Onda de Calcário` poluiria a via `Onda de Calcário` gratuitamente.

### 4. Corte Limpo dos Auto-Filtrados, Fail-Fast e Re-crawl de Vias Vazias
- **Decisão**:
  - Remover completamente `extrair_titulo_original_auto_filtrado`, `_PADRAO_PREFIXO_AUTO_FILTRADO`, `buscar_com_rejeitados` (unificando na interface limpa sem lista de auto-rejeitados), `CroquiController.adicionar_betas_rejeitados_lote`, `CroquiController.reavaliar_betas_auto_filtrados` e as chaves `novos_rejeitados_adicionados` / `auto_filtrados_promovidos` no retorno de `aresta_coletar_betas`.
  - Definir `ja_possui_coleta = bool(esc.betas) or (esc.uid in uids_com_candidatos_pendentes)` onde `uids_com_candidatos_pendentes` verifica apenas `betas_nao_scorados` e `betas_nao_revisados`. Assim, vias com 0 betas e 0 pendentes são sempre re-crawleadas com `apenas_sem_coleta=True`, enquanto `betas_rejeitados` continua bloqueando URLs já rejeitadas manualmente.
  - Em `WorkerColetaBetas` e `GerenciadorColetaBetasMcp`, remover o `except Exception: continue` silencioso: se um extrator falhar de forma não recuperável, propagar o erro explicitamente (no MCP registrando `status: "erro"` e `erro: str(exc)` / lançando exceção conforme aplicável; no `DialogoColetarBetas` exibindo o erro no rótulo e restaurando o estado dos botões sem corromper nem silenciar a falha, preservando eventuais lotes já concluídos antes da falha).
  - Limpar de imediato todas as entradas cujo título comece com `[Query:` / contenha `Auto-filtrado:` nos 4 arquivos `database/*/curadoria_betas.yaml` do repositório (removendo entradas `escaladas` que ficarem vazias ou o próprio `curadoria_betas.yaml` caso esvazie por completo).

## Risks / Trade-offs

- **Aumento de requisições por via com queries duplas (`pico` + `cidade`)** → Mitigação: como `apenas_sem_coleta=True` pula vias que já possuem betas aprovados ou candidatos pendentes, e o `RoteadorMidiasCroqui` aproveita resultados cruzados para todas as vias do croqui (além de buscar HTML de blogs no máximo 1x por URL), o tempo total permanece de poucos minutos em background (`QThread` / thread MCP) sem tocar na UI thread.
- **Mudança de retorno de `aresta_coletar_betas` (remoção de `novos_rejeitados_adicionados` e `auto_filtrados_promovidos`)** → Mitigação: atualizar simultaneamente `ferramentas_betas.py`, `ferramentas_betas_test.py` e `.agents/skills/coletar_betas_croqui/SKILL.md` (corte limpo conforme Princípio VIII).

## Migration Plan

1. Implementar e testar `deduplicador.py`, `blog.py`, `youtube.py` e `roteador_croqui.py` via TDD.
2. Atualizar `croqui_controller.py`, `dialogo_coletar_betas.py`, `ferramentas_betas.py`, `README.md` e `coletar_betas_croqui/SKILL.md` removendo todo código legado de auto-filtrados.
3. Executar limpeza determinística dos 4 arquivos `database/*/curadoria_betas.yaml` existentes no repositório, mantendo intactos todos os `betas_nao_scorados`, `betas_nao_revisados` e `betas_rejeitados` humanos.
