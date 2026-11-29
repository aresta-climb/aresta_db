# Spec Delta

## MODIFIED Requirements

### Requirement: APIs de Busca Oficiais e Scrapers
O sistema SHALL extrair e rotear candidatos de beta a nível de URL sem chaves pagas usando queries desacopladas (`<via> <pico>` e `<via> <cidade>`) no YouTube `InnerTube` (até 50 itens/página) e no `ddgs` (4 frentes sem YouTube, com embeds HTML 1x por blog aprovado), unificando vídeos/Shorts por `video_id`, cruzando URLs válidas contra todas as vias não-placeholder do croqui e descartando auto-filtrados apenas em memória sem gravá-los em `betas_rejeitados`.

#### Scenario: Busca bem sucedida por vídeos
- **WHEN** a coleta é acionada para uma escalada não-placeholder com metadados geográficos (Nome da Via, Setor, Pico, Cidade e Nome do Croqui)
- **THEN** o sistema sanitiza os nomes da via, do pico (removendo prefixo administrativo `"Complexo"` e sufixos técnicos como `- Mapa X`) e da cidade, omitindo o nome do setor das queries textuais.
- **THEN** o `ExtratorYouTube` consulta o endpoint `InnerTube` JSON (`POST /youtubei/v1/search`) lendo a página inteira (até 50 itens) em duas queries desacopladas (`<via> <pico>` e `<via> <cidade>`, quando `cidade` for distinta de `pico`), e o `ExtratorBlog` consulta as 4 frentes (`instagram`, `tiktok`, `facebook` e `geral`) com o mesmo par desacoplado de queries geográficas, ignorando URLs do domínio YouTube e páginas genéricas de perfil/canal sem post específico.
- **THEN** o roteador unifica mídias equivalentes (incluindo `/shorts/<id>`, `/embed/<id>`, `youtu.be/<id>` e `/watch?v=<id>` de um mesmo vídeo do YouTube, além de `/reels/` do Instagram) e descarta para cada escalada destinatária qualquer mídia já presente em `escalada.betas`, `betas_nao_scorados`, `betas_nao_revisados` ou `betas_rejeitados` (rejeições humanas).

#### Scenario: Pulo imediato sem requisições HTTP para nomes placeholder de escalada
- **WHEN** um extrator recebe uma escalada com nome vazio ou placeholder genérico (`"Sem nome 8"`, `"Projeto 1"`, `"Via inacabada 2"`)
- **THEN** ele retorna vazio imediatamente sem disparar nenhuma chamada ao buscador web ou endpoint do YouTube.

#### Scenario: Scraping de páginas de blog com recorte de janela de contexto
- **WHEN** a busca retorna uma URL classificada como `FonteMidia.BLOG`, `FonteMidia.REDDIT` ou qualquer outra categoria de `FonteMidia.Enum`
- **THEN** o coletor avalia inicialmente `title` e `body` sem baixar HTML; exclusivamente após uma URL `FonteMidia.BLOG` passar pela blocklist, pelo contexto geográfico local e corresponder a pelo menos uma via do croqui, o sistema realiza no máximo uma requisição GET leve por URL única para extrair vídeos embutidos de YouTube (`watch?v=`, `embed/`, `youtu.be/`, `shorts/`) e Instagram (`p/`, `reel/`), preservando o candidato `BLOG` caso o download HTML falhe ou não contenha embeds.

#### Scenario: Busca web via pacote `ddgs` sem RuntimeWarning
- **WHEN** o adaptador de busca web executa buscas sucessivas ou concorrentes em múltiplas threads para dezenas ou centenas de escaladas
- **THEN** o sistema MUST isolar uma instância de `DDGS` por thread (`threading.local()`) com User-Agent desktop (`impersonate_os="windows"`) e XPath compatível (`algo-sr | relsrch`), renovando periodicamente a sessão após um número máximo de requisições ou em caso de falha de transporte HTTP/2 para evitar o erro `ENHANCE_YOUR_CALM`.
- **THEN** quando o buscador responder sem erro de rede mas sem resultados (`No results found`), o adaptador MUST retornar `[]` imediatamente sem repetir a busca em outros backends em cascata.

#### Scenario: Sanitização da query, matching bidirecional de espaços/typos e blocklist de agregadores
- **WHEN** o roteador avalia as URLs brutas coletadas contra todas as escaladas não-placeholder do croqui
- **THEN** ele MUST descartar em memória domínios agregadores de croquis, documentos PDF, trilhas e música (`scribd.com`, `ptdocz.com`, `doceru.com`, `thecrag.com`, `escaladas.com.br`, `wikiloc.com`, `mountainproject.com`, `8a.nu`, `27crags.com`, `thetopo.com`, `tripadvisor`, `wikipedia.org`, `linktr.ee`, `music.youtube.com` e `/reels/audio/`).
- **THEN** para rotear uma URL para `betas_nao_scorados` de qualquer escalada do croqui (mesmo que a URL tenha sido descoberta na busca de outra via ou setor), o texto da mídia MUST corresponder em `menciona_contexto_local` a pelo menos um token significativo de `nome_pico`, `cidade` ou `nome_croqui` **E** mencionar o nome da via respeitando fronteira de tokens inteiros (incluindo espaços colapsados bidirecionais e tolerância a pequenos typos), ignorando ocorrências precedidas exclusivamente de `"setor "` quando a via tiver nome homônimo a um setor do croqui, priorizando a via mais específica (*longest-match*) quando uma via for superstring de outra no mesmo trecho textual, e anexando ao candidato apenas os snippets pertinentes àquela escalada.

#### Scenario: Registro de candidatos auto-filtrados em betas_rejeitados para auditoria
- **WHEN** uma URL retornada pelas buscas é descartada automaticamente por pertencer à blocklist de agregadores, não mencionar o contexto geográfico local ou não mencionar vias do croqui
- **THEN** o coletor MUST descartar a URL apenas em memória durante a sessão de coleta sem gravar entradas automáticas nem prefixos `[Auto-filtrado: ...]` em `betas_rejeitados`, reservando `betas_rejeitados` exclusivamente para rejeições humanas e remoções explícitas.
