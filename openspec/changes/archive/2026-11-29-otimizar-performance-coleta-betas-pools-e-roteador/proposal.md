# Proposal

## Why

A coleta multi-fonte de betas em croquis médios e grandes (ex.: Gruta do Baú com 338 vias) está levando cerca de 50 a 55 minutos e gerando rajadas de erros `h2 connection driver error` (`ENHANCE_YOUR_CALM` e `unexpected-eof`), causadas por um custo quadrático de CPU em Python puro no `RoteadorMidiasCroqui` (~46 minutos de `SequenceMatcher` segurando o GIL sem cache de itens repetidos), pela recriação preventiva desnecessária de sessões HTTP/2 a cada 15 buscas (deixando sockets TLS ociosos órfãos), pelo compartilhamento de um único `primp.Client` entre threads no YouTube/HTML e pela execução estritamente em série das 10 queries de cada via em um único pool acoplado. Otimizar o roteador em CPU e separar a coleta em pools independentes por provedor com sessões `keep-alive` persistentes por thread derruba o tempo total em mais de 10x sem abrir mão de nenhuma das 10 queries separadas por escalada.

## What Changes

- **Otimização algorítmica e cache de sessão no `RoteadorMidiasCroqui` e `tokens_mencionam_via`**: pré-computar no `__init__` os tokens geográficos e metadados das vias (incluindo comprimentos e conjuntos de caracteres/subsequências), pré-calcular as janelas compactas uma única vez por item, aplicar limitantes matemáticos exatos (`real_quick_ratio()`, `quick_ratio()` e interseção mínima de caracteres) antes de `SequenceMatcher.ratio()`, e cachear na sessão itens já avaliados por chave intrínseca (`youtube:<id>`) ou `(chave, texto)`.
- **Sessões HTTP/TLS `keep-alive` persistentes por thread sem renovação preventiva**: isolar `1` instância `primp.Client` por worker thread (`threading.local()`) também no `ExtratorYouTube` e no download de embeds HTML do `ExtratorBlog`, remover o descarte preventivo `MAX_REQUISICOES_POR_SESSAO_DDGS = 15` no `_BuscadorDuckDuckGoPadrao`, desativar sub-pools internos redundantes (`DDGS.threads = 1`) e implementar **reconexão reativa com 1 retry transparente no mesmo backend** (com pequeno *backoff*) em falhas transitórias de transporte HTTP/2 (`ENHANCE_YOUR_CALM`, `unexpected-eof`, conexão encerrada) antes de acionar fallback ou falhar.
- **Pacing thread-safe sem dormir dentro do `Lock`**: reservar o próximo *slot* temporal sob `threading.Lock` e executar `sleep()` **fora** do lock tanto no YouTube quanto no `ddgs`, evitando enfileiramento artificial das worker threads.
- **Execução concorrente separada por tipo de provedor + deduplicação de queries na sessão**: introduzir um coordenador reutilizável (`CoordenadorColetaParalela` em `coleta_de_betas`) com pools independentes por tipo de request (`4` workers dedicados para YouTube `InnerTube`, `4` workers dedicados para buscas `ddgs`/Yahoo e `2` workers dedicados para extração `GET` de embeds HTML em blogs aprovados), deduplicando queries textuais idênticas na mesma sessão e contabilizando a conclusão de cada escalada à medida que suas queries terminam para alimentar a barra de progresso do `DialogoColetarBetas` e os micro-lotes de `aresta_coletar_betas`.

## Capabilities

### New Capabilities

### Modified Capabilities
- `media-scraping`: Substitui a renovação preventiva periódica de sessão `ddgs` por sessões `keep-alive` persistentes isoladas por thread em todos os clientes HTTP (`YouTube`, `ddgs` com `threads=1` e `Blog HTML`) com reconexão reativa no mesmo backend, pacing fora do lock, deduplicação de queries na sessão e indexação/cache de avaliação em `RoteadorMidiasCroqui`.
- `curation-panel`: Atualiza a execução em background do Wizard `DialogoColetarBetas` (`WorkerColetaBetas`) para despachar buscas em pools independentes por provedor (`4` workers YouTube, `4` workers `ddgs` e `2` workers HTML embeds) mantendo progresso por escalada e cancelamento cooperativo imediato.
- `editor-controle-mcp`: Atualiza `aresta_coletar_betas` (`GerenciadorColetaBetasMcp`) para utilizar os pools paralelos separados por provedor com drenagem incremental de micro-lotes à medida que as escaladas concluem suas queries.

## Impact

- **`coleta_de_betas/extratores/`**: `blog.py`, `youtube.py`, `roteador_croqui.py` e novo módulo coeso de coordenação concorrente por provedor (com espelhamento 1:1 `*_test.py` e 100% de cobertura).
- **`coleta_de_betas/curadoria/dialogo_coletar_betas.py`** e **`editor/mcp/ferramentas_betas.py`**: simplificados para delegar o despacho paralelo multi-pool ao coordenador compartilhado preservando todos os contratos públicos de sinais Qt, Undo/Redo e JSON-RPC MCP.
- **Nenhuma alteração de schema Protobuf (`aresta_api`) nem perda de recall** (todas as 10 queries desacopladas por escalada são mantidas).
