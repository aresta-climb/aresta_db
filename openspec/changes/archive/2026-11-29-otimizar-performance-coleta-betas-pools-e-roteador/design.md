# Design

## Context

Veja `proposal.md` para a motivação e diagnóstico empírico. Em resumo, o profiling sobre a base real (`Gruta do Baú`, 338 vias válidas / 314 sem coleta) revelou dois gargalos independentes:
1. **CPU + GIL (`~2.776s` = `46,3 min` para 314 vias)**: `RoteadorMidiasCroqui` reavaliava sem cache vídeos repetidos contra todas as 338 vias executando `difflib.SequenceMatcher.ratio()` em todas as janelas deslizantes de tokens em Python puro (`110,5 ms` por item).
2. **Rede / Concorrência (`~10 min` + erros `h2`)**:
   - `MAX_REQUISICOES_POR_SESSAO_DDGS = 15` destruía sessões `primp.Client` saudáveis a cada 1,8 vias (causando handshakes TLS frios de `1,27s` vs `0,60s` em keep-alive e deixando dezenas de sockets HTTP/2 órfãos que geravam `peer closed connection without sending TLS close_notify` no `stderr` do Rust);
   - `ExtratorYouTube` e `ExtratorBlog._cliente_http` compartilhavam um único `primp.Client` entre threads concorrentes no mesmo socket HTTP/2 (favorecendo `ENHANCE_YOUR_CALM`);
   - `DDGS._search_sync` criava um `ThreadPoolExecutor` interno novo a cada chamada quando `DDGS.threads` não era restrito a `1`;
   - `_aguardar_pacing()` dormia *dentro* de `with self._lock:`, bloqueando todas as threads em fila indiana;
   - Cada worker executava as 10 queries da via (`2` YouTube + `8` `ddgs`) estritamente em série, deixando o YouTube ocioso durante 85% do tempo.

## Goals / Non-Goals

**Goals:**
- Reduzir o custo total de CPU de `RoteadorMidiasCroqui` na Gruta do Baú de `~2.776s` para `< 2s` com **100% de equivalência funcional** (zero perda de recall, mantendo colapso de espaços, typos `>= 0.86`, desambiguação de setores e *longest-match*).
- Separar a execução de rede em **pools dedicados por tipo de request** (`4` workers YouTube, `4` workers `ddgs`/Yahoo, `2` workers `GET` de embeds HTML de blogs aprovados), mantendo progresso exato por escalada, micro-lotes incrementais e cancelamento cooperativo imediato.
- Isolar `1` cliente HTTP `keep-alive` persistente por worker thread em todos os extratores sem descarte preventivo por contagem, com reconexão reativa transparente no mesmo backend antes de fallback/erro e pacing por *slot* fora do `Lock`.

**Non-Goals:**
- Reduzir ou agrupar com `OR` as 10 queries separadas por escalada (comprovado empiricamente que `(site:instagram.com OR site:tiktok.com OR site:facebook.com)` no Yahoo oculta vídeos reais do TikTok).
- Alterar schemas Protobuf (`aresta_api`) ou contratos de ferramentas MCP.

## Decisions

### 1. Otimização Exata em Três Estágios no `RoteadorMidiasCroqui` e `tokens_mencionam_via`
- **Estágio 1 — Cache de avaliação por sessão no `RoteadorMidiasCroqui`**:
  - Para itens com `metadados_intrinsecos=True` (ex.: YouTube `InnerTube`, onde `titulo` e `descricao` pertencem ao próprio vídeo), cachear `chaves_intrinsecas_avaliadas: set[str]`. Como a primeira aparição já cruza o vídeo contra **todas** as vias do croqui, reaparições nas buscas das demais 300 vias são descartadas em `O(1)` sem tocar em strings! *(Caso um item posterior traga descrição antes vazia, reavalia apenas se `(chave, texto_norm)` for inédito).*
  - Para itens de SERP (`metadados_intrinsecos=False`), cachear `textos_serp_avaliados: set[tuple[str, str]]` indexado por `(chave, texto_norm)`.
- **Estágio 2 — Pré-indexação 1x no `__init__` do `RoteadorMidiasCroqui`**:
  - Pré-computar por grupo geográfico `(nome_pico, cidade, nome_croqui)` a tupla de tokens significativos de `menciona_contexto_local` uma única vez no `__init__` (eliminando `unicodedata.normalize` + regex repetidos por item).
  - Pré-computar em `_ViaIndexada`: `via_compacta`, `len_compacta`, `n_tokens`, `chars_unicos: frozenset[str]` e `precisa_mascara: bool` (`eh_homonimo_setor or bool(superstrings_tokens)`).
- **Estágio 3 — Pré-cálculo de janelas por item + Limitantes Superiores Exatos antes de `SequenceMatcher.ratio()`**:
  - Para um texto normalizado `palavras_base`, pré-calcular **uma única vez por item** (quando não há máscara específica da via):
    - `conjunto_tokens = frozenset(palavras_base)`;
    - `janelas_compactas_unicas: frozenset[str]` para janelas de `1..max_tam_colapso` tokens → transforma o teste de colapso de espaços (`"".join(fatia) == via_compacta`) de `O(N_vias × N_palavras)` em lookup **`O(1)`**!
    - `janelas_typo_por_tam: dict[int, tuple[tuple[str, int, frozenset[str]], ...]]` contendo `(janela_compacta, len(janela_compacta), frozenset(janela_compacta))` uma única vez por item!
  - Antes de chamar `SequenceMatcher.ratio()` (`>= 0.86`) entre `via_compacta` (comprimento $L_v \ge 5$) e `janela_compacta` ($L_j$):
    1. Checar $|L_j - L_v| \le 2$;
    2. **Cota matemática exata de caracteres distintos**: se o número de caracteres em comum na interseção `len(chars_via & chars_janela)` for menor que `len(chars_via) - floor((1 - 0.86) * (L_v + L_j) / 2)` (na prática, para $L \le 28$, $\text{ratio} \ge 0.86 \implies 2M/(L_v+L_j) \ge 0.86 \implies$ no máximo $\lfloor 0.07(L_v+L_j) \rfloor$ caracteres de `via_compacta` podem estar totalmente ausentes de `janela_compacta`!), descartar sem nem instanciar `SequenceMatcher`!
    3. Instanciar `sm = SequenceMatcher(None, via_compacta, janela_compacta)` e exigir `sm.real_quick_ratio() >= 0.86 and sm.quick_ratio() >= 0.86 and sm.ratio() >= 0.86` (como `ratio() <= quick_ratio() <= real_quick_ratio()` é invariante matemático da stdlib, o resultado é **100% bit-a-bit idêntico** ao algoritmo anterior!).

### 2. Sessões HTTP `keep-alive` por Thread + Reconexão Reativa + Pacing Fora do Lock
- **`ExtratorYouTube`**:
  - Substituir o `primp.Client` único compartilhado por `threading.local()` (quando `cliente_http` customizado não for injetado nos testes).
  - Em caso de falha transitória de transporte HTTP/2 (`ENHANCE_YOUR_CALM`, `unexpected-eof`, `connection`, `reset`, `broken pipe`, HTTP `429`/`503`), descartar o `primp.Client` daquela thread, aguardar *backoff* curto (`0,4s`) e repetir **1 vez** em conexão limpa antes de lançar `RuntimeError`.
  - Reduzir `intervalo_minimo_s` padrão de `0,40s` para `0,15s` e calcular o tempo de espera sob `self._lock` chamando `self._dormir(espera)` **fora** do `with self._lock:`.
- **`_BuscadorDuckDuckGoPadrao` e `ExtratorBlog`**:
  - Remover `MAX_REQUISICOES_POR_SESSAO_DDGS = 15`: cada thread mantém sua sessão `DDGS` + `primp.Client` viva por toda a coleta, configurando `DDGS.threads = 1` para eliminar a criação de sub-`ThreadPoolExecutor`s internos a cada query.
  - Também isolar `primp.Client` via `threading.local()` em `ExtratorBlog.extrair_embeds_de_blog` (quando `cliente_http` não for injetado).
  - **Retry reativo no mesmo backend**: em `buscar_texto`, para cada `backend_atual` (`yahoo`, depois `brave`), tentar até `2` vezes no mesmo backend quando ocorrer erro de transporte HTTP/2 (descartando a sessão da thread e aguardando breve *backoff* antes da 2ª tentativa), mantendo retorno imediato `[]` para `"no results found"`.
  - Pacing por reserva de *slot* fora do `with self._lock:`.

### 3. Coordenador Multi-Pool Separado por Tipo de Provedor (`coordenador_coleta.py`)

```mermaid
flowchart TD
    E["Escaladas Alvo (em ordem)"] --> C["CoordenadorColetaParalela"]
    C -->|"2 queries/via (deduplicadas na sessão)"| PYT["ThreadPoolExecutor YouTube (4 workers)"]
    C -->|"8 queries/via (deduplicadas na sessão)"| PDD["ThreadPoolExecutor DDGS/Yahoo (4 workers)"]
    C -->|"Extrator customizado (protocolo legado buscar)"| PCU["ThreadPoolExecutor Auxiliar"]
    PYT -->|"consultar_query(q)"| R["RoteadorMidiasCroqui (sem embed síncrono)"]
    PDD -->|"consultar_query_blog(q)"| R
    R -->|"URLs BLOG aprovadas inéditas"| PEM["ThreadPoolExecutor Embeds HTML (2 workers)"]
    PEM -->|"extrair_embeds_de_blog(url)"| R
    PYT & PDD & PCU & PEM --> K["Rastreador de Pendências por Escalada"]
    K -->|"Pendências da via == 0"| CB["Callback ao_concluir_escalada(idx, total, info)"]
```

- Criar biblioteca independente `coleta_de_betas/extratores/coordenador_coleta.py` (Princípio II Library-First + espelhamento 1:1 `coordenador_coleta_test.py`):
  - `ExtratorYouTube` expõe `executar_query_bruta(query: str) -> list[ItemMidiaColetada]` além de `montar_queries(...)` e `coletar_itens_brutos(...)`.
  - `ExtratorBlog` expõe `executar_query_bruta(query: str) -> list[ItemMidiaColetada]` além de `montar_queries_identificadas(...)` e `coletar_itens_brutos(...)`.
  - `CoordenadorColetaParalela` instancia pools separados por tipo de request:
    - Pool YouTube (`workers_youtube = 4`);
    - Pool `ddgs` / Web (`workers_web = 4`);
    - Pool de Embeds HTML de Blogs aprovados (`workers_embeds = 2`), desacoplando o `GET` HTML de páginas de blog aprovadas para que nunca segure um worker do Yahoo nem do YouTube!
    - *(Fallback limpo para extratores customizados de teste que implementem apenas `coletar_itens_brutos` ou `buscar` sem queries granulares).*
  - **Deduplicação de queries na sessão**: mantém um registro `(id_extrator, query) -> lista de escaladas interessadas`. Se a Via #12 gerar uma query idêntica à da Via #3, a requisição HTTP NÃO é reenviada: a Via #12 aguarda apenas a conclusão daquela query única (ou conclui imediatamente se já terminou).
  - **Contabilização exata por escalada e cancelamento rápido**: cada escalada possui um contador atômico de tarefas pendentes (suas queries + eventuais downloads de embeds HTML disparados a partir delas). Quando chega a `0`, invoca `ao_concluir_escalada(concluidas, total, info)` em ordem determinística de conclusão, alimentando tanto `WorkerColetaBetas.progresso_alterado` (GUI) quanto a contagem de `tamanho_lote_flush` em `GerenciadorColetaBetasMcp` (MCP). Em cancelamento ou erro fatal (*Fail-Fast*), sinaliza evento cooperativo e encerra os executores com `cancel_futures=True`.

## Risks / Trade-offs

- **[Risco] Rate-limit HTTP/2 (`ENHANCE_YOUR_CALM`) sob 4 workers dedicados no Yahoo em croquis de 300+ vias** → **Mitigação**: Reserva de slots espaçados (`0,15s`) fora do lock + `1` socket HTTP/2 dedicado por worker + retry reativo com reconexão e *backoff* curto no próprio Yahoo antes de acionar `brave`.
- **[Risco] Embed HTML de blog terminar ligeiramente após as queries principais** → **Mitigação**: Vincular tarefas de embed HTML ao contador da requisição/escalada que as descobriu e aguardar o esvaziamento do pool de embeds antes da drenagem final de `roteador.drenar_novos_candidatos()`.
