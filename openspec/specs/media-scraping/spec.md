# media-scraping Specification

## Purpose
Define a arquitetura dual de extração de mídias de beta (`ExtratorYouTube` via InnerTube JSON + `ExtratorBlog` via `ddgs`), filtragem geográfica ampliada, deduplicação contra as 4 listas da escalada e resolução de thumbnails estilo preview do WhatsApp com cache offline.

## Requirements

### Requirement: APIs de Busca Oficiais e Scrapers
O sistema SHALL extrair e rotear candidatos de beta a nível de URL sem chaves pagas usando queries desacopladas (`<via> <pico>` e `<via> <cidade>`) em pools dedicados por provedor (YouTube `InnerTube` até 50 itens/página, `ddgs` nas 4 frentes sem YouTube e embeds HTML 1x por blog aprovado), sessões `keep-alive` persistentes por thread com reconexão reativa, deduplicação de queries/itens repetidos na sessão e cruzamento contra todas as vias não-placeholder do croqui sem poluir `betas_rejeitados`.

#### Scenario: Busca bem sucedida por vídeos
- **WHEN** a coleta é acionada para uma escalada não-placeholder com metadados geográficos (Nome da Via, Setor, Pico, Cidade e Nome do Croqui)
- **THEN** o sistema sanitiza os nomes da via, do pico (removendo prefixo administrativo `"Complexo"` e sufixos técnicos como `- Mapa X`) e da cidade, omitindo o nome do setor das queries textuais e deduplicando na sessão queries idênticas já enfileiradas para o mesmo provedor.
- **THEN** o coletor do YouTube consulta o endpoint `InnerTube` JSON (`POST /youtubei/v1/search`) lendo a página inteira (até 50 itens) em duas queries desacopladas (`<via> <pico>` e `<via> <cidade>`, quando `cidade` for distinta de `pico`), e o coletor de redes/blogs consulta as 4 frentes (`instagram`, `tiktok`, `facebook` e `geral`) com o mesmo par desacoplado de queries geográficas, ignorando URLs do domínio YouTube e páginas genéricas de perfil/canal sem post específico.
- **THEN** o roteador unifica mídias equivalentes (incluindo `/shorts/<id>`, `/embed/<id>`, `youtu.be/<id>` e `/watch?v=<id>` de um mesmo vídeo do YouTube, além de `/reels/` do Instagram) e descarta para cada escalada destinatária qualquer mídia já presente em `escalada.betas`, `betas_nao_scorados`, `betas_nao_revisados` ou `betas_rejeitados` (rejeições humanas).

#### Scenario: Pulo imediato sem requisições HTTP para nomes placeholder de escalada
- **WHEN** um extrator recebe uma escalada com nome vazio ou placeholder genérico (`"Sem nome 8"`, `"Projeto 1"`, `"Via inacabada 2"`)
- **THEN** ele retorna vazio imediatamente sem disparar nenhuma chamada ao buscador web ou endpoint do YouTube.

#### Scenario: Scraping de páginas de blog com recorte de janela de contexto
- **WHEN** a busca retorna uma URL classificada como `FonteMidia.BLOG`, `FonteMidia.REDDIT` ou qualquer outra categoria de `FonteMidia.Enum`
- **THEN** o coletor avalia inicialmente `title` e `body` sem baixar HTML; exclusivamente após uma URL `FonteMidia.BLOG` passar pela blocklist, pelo contexto geográfico local e corresponder a pelo menos uma via do croqui, o sistema agenda em pool dedicado no máximo uma requisição GET leve por URL única (com sessão HTTP isolada por thread) para extrair vídeos embutidos de YouTube (`watch?v=`, `embed/`, `youtu.be/`, `shorts/`) e Instagram (`p/`, `reel/`), preservando o candidato `BLOG` caso o download HTML falhe ou não contenha embeds.

#### Scenario: Busca web via pacote `ddgs` sem RuntimeWarning
- **WHEN** os coletores de rede executam buscas sucessivas ou concorrentes em múltiplas threads para dezenas ou centenas de escaladas
- **THEN** cada cliente HTTP (YouTube `InnerTube`, busca web `ddgs` com `threads=1` e `XPath` `algo-sr | relsrch`, e extração de embeds HTML) MUST manter uma sessão `keep-alive` persistente isolada por worker thread (`threading.local()`) sem descarte preventivo periódico por contagem de requisições, reservando o espaçamento temporal (*pacing*) fora do lock para não bloquear outras threads.
- **THEN** caso uma requisição receba falha transitória de transporte HTTP/2 (como `ENHANCE_YOUR_CALM`, `unexpected-eof` ou conexão encerrada), o cliente MUST descartar apenas a sessão daquela thread, aguardar um breve *backoff* e realizar uma nova tentativa transparente no mesmo provedor antes de recorrer a eventual backend secundário ou propagar erro; quando o buscador responder sem resultados (`No results found`), MUST retornar `[]` imediatamente sem repetir em outros backends.

#### Scenario: Sanitização da query, matching bidirecional de espaços/typos e blocklist de agregadores
- **WHEN** o roteador avalia as URLs brutas coletadas contra todas as escaladas não-placeholder do croqui
- **THEN** ele MUST descartar em memória domínios agregadores de croquis, documentos PDF, trilhas e música (`scribd.com`, `ptdocz.com`, `doceru.com`, `thecrag.com`, `escaladas.com.br`, `wikiloc.com`, `mountainproject.com`, `8a.nu`, `27crags.com`, `thetopo.com`, `tripadvisor`, `wikipedia.org`, `linktr.ee`, `music.youtube.com` e `/reels/audio/`), evitando reavaliar em CPU itens repetidos com a mesma chave e texto já processados na sessão.
- **THEN** para rotear uma URL para `betas_nao_scorados` de qualquer escalada do croqui (mesmo que a URL tenha sido descoberta na busca de outra via ou setor), o texto da mídia MUST corresponder em `menciona_contexto_local` a pelo menos um token significativo pré-indexado de `nome_pico`, `cidade` ou `nome_croqui` **E** mencionar o nome da via respeitando fronteira de tokens inteiros (incluindo espaços colapsados bidirecionais e tolerância a pequenos typos filtrada previamente por limitantes rápidos equivalentes), ignorando ocorrências precedidas exclusivamente de `"setor "` quando a via tiver nome homônimo a um setor do croqui, priorizando a via mais específica (*longest-match*) quando uma via for superstring de outra no mesmo trecho textual, e anexando ao candidato apenas os snippets pertinentes àquela escalada.

#### Scenario: Registro de candidatos auto-filtrados em betas_rejeitados para auditoria
- **WHEN** uma URL retornada pelas buscas é descartada automaticamente por pertencer à blocklist de agregadores, não mencionar o contexto geográfico local ou não mencionar vias do croqui
- **THEN** o coletor MUST descartar a URL apenas em memória durante a sessão de coleta sem gravar entradas automáticas nem prefixos `[Auto-filtrado: ...]` em `betas_rejeitados`, reservando `betas_rejeitados` exclusivamente para rejeições humanas e remoções explícitas.

### Requirement: Resolução de Preview Estilo WhatsApp e Cache Offline de Imagens
O sistema SHALL resolver dinamicamente a imagem de pré-visualização (thumbnail) a partir da URL da mídia (`MidiaBeta.url`) sem armazenar `thumbnail_url` no Protobuf, mantendo cache em memória RAM (`QPixmap`), cache negativo de URLs sem preview e cache persistente em disco no provedor de imagens (`ProvedorImagemAresta`) indexado pela URL canônica da mídia.

#### Scenario: Resolução determinística para vídeos do YouTube
- **WHEN** a interface solicita a pré-visualização de uma mídia com `FonteMidia.YOUTUBE`
- **THEN** o provedor MUST extrair o identificador do vídeo a partir da URL (`watch?v=`, `youtu.be/` ou `shorts/`) e recuperar a imagem de `https://i.ytimg.com/vi/<id>/hqdefault.jpg` através do cache em RAM ou do cache persistente offline em disco.

#### Scenario: Resolução via OpenGraph para Blogs e Instagram com fallback visual
- **WHEN** a interface solicita a pré-visualização de uma mídia de `INSTAGRAM`, `BLOG`, `TIKTOK`, `FACEBOOK`, `TWITTER`, `REDDIT` ou `OUTRO_UGC`
- **THEN** o provedor MUST consultar primeiro o cache em memória RAM e o cache local em disco indexados pela URL da mídia; caso ausente e a URL ainda não conste no cache negativo da sessão, MUST requisitar os metadados OpenGraph (`og:image` / `twitter:image`) da página, armazenar os bytes da imagem no cache offline e retornar o `QPixmap`.
- **THEN** caso a página não exponha imagem OpenGraph ou bloqueie a requisição, o provedor MUST registrar a URL no cache negativo em memória para não repetir requisições HTTP nas próximas atualizações visuais e retornar o card visual de fallback estilizado (`obter_pixmap_fallback`).
