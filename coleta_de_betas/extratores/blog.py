# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Extrator web de redes sociais e blogs via `ddgs` (Instagram, TikTok, Facebook e Web/Blogs),
com queries duplas desacopladas (`<via> <pico>` e `<via> <cidade>`), exclusão de resultados
do YouTube (tratados em extrator dedicado), filtragem de vias placeholder, contexto geográfico
ampliado (Pico + Cidade + Croqui), fronteira estrita de tokens, desambiguação de setores,
blocklist de agregadores e extração leve de vídeos embutidos em páginas BLOG aprovadas.
"""

import logging
import re
import threading
import time
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any, cast
from urllib.parse import parse_qs, urlparse

logger = logging.getLogger(__name__)

import primp
from ddgs import DDGS
from ddgs.engines.yahoo import Yahoo

from aresta_api.proto.generated import beta_pb2
from coleta_de_betas.extratores.contrato_http import (
    BuscadorWebProtocolo,
    ClienteHttpProtocolo,
)
from coleta_de_betas.extratores.deduplicador import chave_identidade_midia, normalizar_url

BACKENDS_WEB_PADRAO: tuple[str, ...] = (
    "yahoo",
    "brave",
)

DOMINIOS_OUTRO_UGC: tuple[str, ...] = (
    "thecrag.com",
    "mountainproject.com",
    "8a.nu",
    "wikiloc.com",
    "escaladas.com.br",
    "summitpost.org",
    "ukclimbing.com",
    "27crags.com",
    "vertical-life.info",
    "vimeo.com",
    "dailymotion.com",
)

DOMINIOS_BLOQUEADOS: tuple[str, ...] = (
    "scribd.com",
    "ptdocz.com",
    "doceru.com",
    "slideshare.net",
    "issuu.com",
    "academia.edu",
    "researchgate.net",
    "thecrag.com",
    "escaladas.com.br",
    "wikiloc.com",
    "mountainproject.com",
    "8a.nu",
    "27crags.com",
    "thetopo.com",
    "vertical-life.info",
    "summitpost.org",
    "ukclimbing.com",
    "tripadvisor.com",
    "tripadvisor.com.br",
    "wikipedia.org",
    "linktr.ee",
    "pinterest.com",
    "music.youtube.com",
)

STOPWORDS_PICO: frozenset[str] = frozenset(
    {
        "gruta",
        "pedra",
        "morro",
        "serra",
        "pico",
        "monte",
        "parque",
        "vale",
        "canyon",
        "canion",
        "cachoeira",
        "setor",
        "parede",
        "falesia",
        "complexo",
        "area",
        "regiao",
        "nucleo",
        "estadual",
        "nacional",
        "municipal",
        "natural",
        "monumento",
        "das",
        "dos",
        "para",
        "com",
        "por",
        "uma",
        "uns",
    }
)

LIMIAR_SIMILARIDADE_TYPO = 0.86

_PADRAO_PLACEHOLDER = re.compile(
    r"^(?:sem nome|projeto|via inacabada|via sem nome|boulder sem nome|a definir|desconhecid[ao])(?:\s+\d+)?$"
)
_PADRAO_PREFIXO_COMPLEXO = re.compile(
    r"^(?:complexo(?:\s+d[aeo]s?)?\s+)+",
    flags=re.IGNORECASE,
)
_PADRAO_EMBED_YOUTUBE = re.compile(
    r"(?:https?:)?//(?:www\.|m\.)?(?:youtube\.com/(?:embed/|watch\?v=|shorts/)|youtu\.be/)[A-Za-z0-9_-]{6,}",
    flags=re.IGNORECASE,
)
_PADRAO_EMBED_INSTAGRAM = re.compile(
    r"https?://(?:www\.)?instagram\.com/(?:p|reel|reels)/[A-Za-z0-9_-]+/?",
    flags=re.IGNORECASE,
)

# Garante que o motor Yahoo do ddgs suporte tanto classes 'algo-sr' quanto 'relsrch' em desktop
Yahoo.items_xpath = "//div[contains(@class, 'algo-sr') or contains(@class, 'relsrch')]"


@dataclass(frozen=True)
class ItemMidiaColetada:
    """
    Representa um item bruto de mídia descoberto a nível de URL antes do roteamento multi-via.
    Quando `metadados_intrinsecos=True` (ex.: YouTube InnerTube), `titulo` e `descricao`
    pertencem à própria mídia; quando `False` (ex.: SERP `ddgs`), pertencem ao card de busca.
    """

    url: str
    titulo: str
    descricao: str
    fonte: beta_pb2.FonteMidia.Enum.ValueType
    metadados_intrinsecos: bool = False


def sanitizar_termo_busca(texto: str) -> str:
    """
    Remove anotações técnicas entre parênteses/colchetes, sufixos de numeração de mapa/setor
    (ex.: '- Mapa 3'), aspas e caracteres especiais ruidosos.
    """
    limpo = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", texto)
    limpo = re.sub(
        r"\s*[-–—]\s*(?:mapa|setor|parte)\s*\d+.*$",
        " ",
        limpo,
        flags=re.IGNORECASE,
    )
    limpo = re.sub(r"[\"'“”‘’«»!?,.;:/\\|+-]+", " ", limpo)
    return re.sub(r"\s+", " ", limpo).strip()


_PADRAO_MARCAS_COMBINANTES = re.compile(r"[\u0300-\u036f]+")
_PADRAO_NAO_ALFANUM = re.compile(r"[^a-z0-9]+")


def _normalizar_texto(texto: str) -> str:
    """Remove acentos, converte para minúsculas e mantém apenas caracteres alfanuméricos."""
    if not texto.isascii():
        texto = _PADRAO_MARCAS_COMBINANTES.sub("", unicodedata.normalize("NFKD", texto))
    return _PADRAO_NAO_ALFANUM.sub(" ", texto.lower()).strip()


def normalizar_tokens_texto(texto: str) -> list[str]:
    """Retorna a sequência de tokens alfanuméricos normalizados (sem acentos e em minúsculas)."""
    norm = _normalizar_texto(texto)
    return norm.split() if norm else []


def eh_nome_escalada_placeholder(nome_escalada: str) -> bool:
    """Retorna True se o nome da escalada for vazio ou um marcador genérico sem nome próprio."""
    norm = _normalizar_texto(sanitizar_termo_busca(nome_escalada))
    if not norm:
        return True
    return bool(_PADRAO_PLACEHOLDER.match(norm))


def limpar_nome_pico_para_query(nome_pico: str) -> str:
    """Sanitiza o nome do pico removendo prefixos administrativos como 'Complexo' para busca."""
    sanitizado = sanitizar_termo_busca(nome_pico)
    sem_complexo = _PADRAO_PREFIXO_COMPLEXO.sub("", sanitizado).strip()
    return sem_complexo or sanitizado


def _contem_subsequencia_tokens(lista_maior: Sequence[str], sub: Sequence[str]) -> bool:
    n_sub = len(sub)
    tupla_maior = tuple(lista_maior)
    tupla_sub = tuple(sub)
    return bool(n_sub) and any(
        tupla_maior[i : i + n_sub] == tupla_sub for i in range(len(tupla_maior) - n_sub + 1)
    )


def mascarar_sequencia_tokens(palavras_texto: Sequence[str], sequencia: Sequence[str]) -> list[str]:
    """
    Substitui ocorrências contíguas de `sequencia` em `palavras_texto` pelo marcador `'_'`,
    preservando fronteira entre palavras vizinhas sem colapsá-las acidentalmente.
    """
    n_seq = len(sequencia)
    resultado: list[str] = []
    idx = 0
    seq_lista = list(sequencia)
    while idx < len(palavras_texto):
        if list(palavras_texto[idx : idx + n_seq]) == seq_lista:
            resultado.append("_")
            idx += n_seq
        else:
            resultado.append(palavras_texto[idx])
            idx += 1
    return resultado


def _mascarar_setores_homonimos(
    palavras_texto: list[str],
    tokens_via: list[str],
    nomes_setores: Iterable[str],
) -> list[str]:
    eh_homonimo_setor = False
    for setor in nomes_setores:
        tokens_setor = normalizar_tokens_texto(sanitizar_termo_busca(setor))
        if _contem_subsequencia_tokens(tokens_setor, tokens_via):
            eh_homonimo_setor = True
            break
    if not eh_homonimo_setor:
        return palavras_texto
    return mascarar_sequencia_tokens(palavras_texto, ["setor", *tokens_via])


def similaridade_atinge_limiar_typo(
    via_compacta: str,
    chars_via: frozenset[str],
    janela_compacta: str,
    chars_janela: frozenset[str],
) -> bool:
    """
    Avalia se `SequenceMatcher(None, via_compacta, janela_compacta).ratio() >= LIMIAR_SIMILARIDADE_TYPO`
    aplicando previamente limitantes matemáticos superiores exatos em C (diferença de tamanho,
    interseção de caracteres distintos, `real_quick_ratio` e `quick_ratio`), preservando 100%
    do resultado exato de `ratio()` sem custo quadrático desnecessário.
    """
    len_v = len(via_compacta)
    len_j = len(janela_compacta)
    if abs(len_j - len_v) > 2:
        return False
    comuns = len(chars_via & chars_janela)
    max_matches = min(
        len_v - (len(chars_via) - comuns),
        len_j - (len(chars_janela) - comuns),
    )
    if (2.0 * max_matches) < LIMIAR_SIMILARIDADE_TYPO * (len_v + len_j):
        return False
    sm = SequenceMatcher(None, via_compacta, janela_compacta)
    return (
        sm.real_quick_ratio() >= LIMIAR_SIMILARIDADE_TYPO
        and sm.quick_ratio() >= LIMIAR_SIMILARIDADE_TYPO
        and sm.ratio() >= LIMIAR_SIMILARIDADE_TYPO
    )


def tokens_mencionam_via(palavras_texto: Sequence[str], tokens_via: Sequence[str]) -> bool:
    """
    Avalia se `palavras_texto` menciona `tokens_via` respeitando estritamente fronteiras de
    tokens inteiros (subsequência exata, colapso bidirecional de espaços ou janela de typo).
    Marcadores `'_'` atuam como barreiras intransponíveis entre janelas.
    """
    if not palavras_texto or not tokens_via:
        return False

    if _contem_subsequencia_tokens(palavras_texto, tokens_via):
        return True

    via_compacta = "".join(tokens_via)
    n_via = len(tokens_via)

    if len(via_compacta) >= 4:
        tam_max_colapso = min(len(palavras_texto), n_via + 2)
        for tam in range(1, tam_max_colapso + 1):
            for idx in range(len(palavras_texto) - tam + 1):
                fatia = palavras_texto[idx : idx + tam]
                if "_" in fatia:
                    continue
                if "".join(fatia) == via_compacta:
                    return True

    if len(via_compacta) >= 5:
        chars_via = frozenset(via_compacta)
        tam_min = max(1, n_via - 1)
        tam_max = min(len(palavras_texto), n_via + 1)
        for tam in range(tam_min, tam_max + 1):
            for idx in range(len(palavras_texto) - tam + 1):
                fatia = palavras_texto[idx : idx + tam]
                if "_" in fatia:
                    continue
                janela_compacta = "".join(fatia)
                if similaridade_atinge_limiar_typo(
                    via_compacta,
                    chars_via,
                    janela_compacta,
                    frozenset(janela_compacta),
                ):
                    return True

    return False


def menciona_nome_via(
    texto: str,
    nome_via: str,
    nomes_setores: Iterable[str] = (),
) -> bool:
    """
    Verifica se o texto menciona o nome da via respeitando fronteira estrita de tokens,
    colapso bidirecional de espaços ('Karren Glass' <-> 'Karrenglass'), tolerância a typos
    e desambiguação contra `'setor <nome>'` quando a via tiver nome homônimo a um setor.
    """
    tokens_via = normalizar_tokens_texto(sanitizar_termo_busca(nome_via))
    palavras_texto = normalizar_tokens_texto(texto)
    palavras_filtradas = _mascarar_setores_homonimos(palavras_texto, tokens_via, nomes_setores)
    return tokens_mencionam_via(palavras_filtradas, tokens_via)


def _extrair_tokens_contexto(valor: str) -> tuple[list[str], list[str]]:
    norm = _normalizar_texto(sanitizar_termo_busca(valor))
    todos = [t for t in norm.split() if len(t) >= 3]
    significativos = [t for t in todos if t not in STOPWORDS_PICO]
    return significativos, todos


def compilar_alvos_contexto_local(
    nome_pico: str,
    cidade: str = "",
    nome_croqui: str = "",
) -> tuple[str, ...]:
    """Pré-compila a tupla deduplicada de tokens geográficos significativos do contexto local."""
    alvos_sig: list[str] = []
    alvos_todos: list[str] = []
    for fonte_ctx in (nome_pico, cidade):
        sig, todos = _extrair_tokens_contexto(fonte_ctx)
        alvos_sig.extend(sig)
        alvos_todos.extend(todos)

    if nome_croqui:
        croqui_norm = _normalizar_texto(re.sub(r"[\"'“”‘’«»!?,.;:/\\|()+-]+", " ", nome_croqui))
        todos_c = [t for t in croqui_norm.split() if len(t) >= 3]
        sig_c = [t for t in todos_c if t not in STOPWORDS_PICO]
        alvos_sig.extend(sig_c)
        alvos_todos.extend(todos_c)

    alvos = list(dict.fromkeys(alvos_sig)) or list(dict.fromkeys(alvos_todos))
    return tuple(alvos)


def menciona_contexto_local(
    texto: str,
    nome_pico: str,
    cidade: str = "",
    nome_croqui: str = "",
) -> bool:
    """
    Verifica se o texto contém pelo menos um token geográfico significativo do local,
    da cidade (`Croqui.cidade`) ou do nome do croqui (`Croqui.nome`), incluindo parênteses.
    """
    alvos = compilar_alvos_contexto_local(nome_pico, cidade=cidade, nome_croqui=nome_croqui)
    if not alvos:
        return True

    texto_norm = _normalizar_texto(texto)
    if not texto_norm:
        return False

    texto_compacto = texto_norm.replace(" ", "")
    return any(tok in texto_norm or tok in texto_compacto for tok in alvos)


def menciona_contexto_pico(texto: str, nome_pico: str) -> bool:
    """Atalho compatível que verifica contexto geográfico exclusivamente por `nome_pico`."""
    return menciona_contexto_local(texto, nome_pico=nome_pico)


def eh_url_bloqueada(url: str) -> bool:
    """
    Retorna True se a URL pertencer à blocklist de agregadores de croquis,
    repositórios de PDFs, portais de trilhas genéricas ou páginas de áudio.
    """
    url_limpa = url.strip().lower()
    if not url_limpa:
        return False
    parsed = urlparse(url_limpa)
    netloc = parsed.netloc.lower()
    if any(netloc == dom or netloc.endswith(f".{dom}") for dom in DOMINIOS_BLOQUEADOS):
        return True
    if "/reels/audio/" in parsed.path.lower():
        return True
    return False


def classificar_fonte_url(url: str) -> beta_pb2.FonteMidia.Enum.ValueType | None:
    """
    Classifica uma URL pública em uma das 8 categorias de FonteMidia.Enum.
    Retorna None caso a URL seja inválida ou aponte para uma página genérica
    de perfil/canal sem post ou vídeo específico.
    """
    url_limpa = url.strip()
    if not url_limpa:
        return None
    parsed = urlparse(url_limpa)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return None

    netloc = parsed.netloc.lower()
    path = parsed.path.strip("/")
    qs = parse_qs(parsed.query)

    # 1. YouTube
    if "youtu.be" in netloc:
        return beta_pb2.FonteMidia.YOUTUBE if path else None
    if "youtube.com" in netloc:
        if qs.get("v") or path.startswith(("shorts/", "embed/", "live/", "v/")):
            return beta_pb2.FonteMidia.YOUTUBE
        return None

    # 2. Instagram
    if "instagram.com" in netloc:
        if re.match(r"^(?:[^/]+/)?(?:p|reel|reels|tv)/[^/?#]+", path):
            return beta_pb2.FonteMidia.INSTAGRAM
        return None

    # 3. TikTok
    if "tiktok.com" in netloc:
        if ("vm.tiktok.com" in netloc or "vt.tiktok.com" in netloc) and path:
            return beta_pb2.FonteMidia.TIKTOK
        if "/video/" in f"/{path}/":
            return beta_pb2.FonteMidia.TIKTOK
        return None

    # 4. Facebook
    if "fb.watch" in netloc:
        return beta_pb2.FonteMidia.FACEBOOK if path else None
    if "facebook.com" in netloc or "fb.com" in netloc:
        segmentos_fb = ("/posts/", "/videos/", "/reel/", "/permalink/", "/photos/")
        if any(seg in f"/{path}/" for seg in segmentos_fb):
            return beta_pb2.FonteMidia.FACEBOOK
        if path in ("watch", "story.php", "permalink.php") and (
            qs.get("v") or qs.get("story_fbid") or qs.get("id")
        ):
            return beta_pb2.FonteMidia.FACEBOOK
        return None

    # 5. Twitter / X
    if netloc in ("twitter.com", "www.twitter.com", "x.com", "www.x.com", "mobile.twitter.com"):
        if "/status/" in f"/{path}/":
            return beta_pb2.FonteMidia.TWITTER
        return None

    # 6. Reddit
    if "redd.it" in netloc:
        return beta_pb2.FonteMidia.REDDIT if path else None
    if "reddit.com" in netloc:
        if "/comments/" in f"/{path}/":
            return beta_pb2.FonteMidia.REDDIT
        return None

    # 7. Portais e plataformas UGC de escalada/montanhismo/vídeo
    if any(dom in netloc for dom in DOMINIOS_OUTRO_UGC):
        return beta_pb2.FonteMidia.OUTRO_UGC

    # 8. Demais sites e portais web -> Blog
    return beta_pb2.FonteMidia.BLOG


def extrair_midias_embutidas_html(
    html: str,
    titulo_pagina: str,
    url_pagina: str,
) -> list[beta_pb2.CandidatoMidiaBeta]:
    """
    Extrai links de vídeos do YouTube e posts/reels do Instagram embutidos no HTML de
    uma página de Blog já aprovada nos filtros de relevância, deduplicando por identidade canônica.
    """
    urls_brutas = [
        *(
            (f"https:{m.group(0)}" if m.group(0).startswith("//") else m.group(0))
            for m in _PADRAO_EMBED_YOUTUBE.finditer(html)
        ),
        *(m.group(0) for m in _PADRAO_EMBED_INSTAGRAM.finditer(html)),
    ]

    candidatos: list[beta_pb2.CandidatoMidiaBeta] = []
    chaves_vistas: set[str] = set()
    titulo_limpo = titulo_pagina.strip() or url_pagina

    for url_bruta in urls_brutas:
        url_norm = normalizar_url(url_bruta)
        chave = chave_identidade_midia(url_norm)
        if not chave or chave in chaves_vistas:
            continue
        fonte = classificar_fonte_url(url_norm)
        assert fonte is not None
        chaves_vistas.add(chave)

        cand = beta_pb2.CandidatoMidiaBeta()
        cand.midia.url = url_norm
        cand.midia.titulo = f"Vídeo embutido em: {titulo_limpo}"
        cand.midia.fonte = fonte
        cand.match_nome_no_snippet = True
        cand.snippets.append(f"Extraído da página aprovada: {url_pagina}")
        candidatos.append(cand)

    return candidatos


class _BuscadorDuckDuckGoPadrao:
    """
    Adaptador padrão para busca textual via pacote `ddgs` com sessão HTTP/TLS `keep-alive`
    persistente isolada por thread (`threading.local()`), sem descarte preventivo por contagem,
    `DDGS.threads = 1`, retry reativo no mesmo backend em falhas transitórias HTTP/2 e pacing
    por reserva de slot fora do `Lock`.
    """

    def __init__(
        self,
        fabrica_ddgs: Any = DDGS,
        backends: Sequence[str] = BACKENDS_WEB_PADRAO,
        regiao: str = "br-pt",
        intervalo_minimo_s: float = 0.15,
        backoff_retry_s: float = 0.4,
        relogio: Callable[[], float] = time.monotonic,
        dormir: Callable[[float], None] = time.sleep,
    ) -> None:
        self._fabrica_ddgs = fabrica_ddgs
        self._backends = tuple(backends) if backends else BACKENDS_WEB_PADRAO
        self._regiao = regiao
        self._intervalo_minimo_s = float(intervalo_minimo_s)
        self._backoff_retry_s = float(backoff_retry_s)
        self._relogio = relogio
        self._dormir = dormir
        self._proxima_liberacao_s: float | None = None
        self._lock = threading.Lock()
        self._local = threading.local()

    def _obter_sessao_ddgs(self) -> Any:
        sessao = getattr(self._local, "sessao_ddgs", None)
        if sessao is None:
            if hasattr(self._fabrica_ddgs, "threads"):
                self._fabrica_ddgs.threads = 1
            instancia = self._fabrica_ddgs()
            if hasattr(instancia, "_get_engines"):
                for nome_backend in self._backends:
                    for eng in instancia._get_engines("text", nome_backend):
                        eng.http_client.client = primp.Client(
                            impersonate="chrome",
                            impersonate_os="windows",
                            timeout=10,
                            verify=True,
                        )
            self._local.sessao_ddgs = instancia
            return instancia
        return sessao

    def _descartar_sessao_thread(self) -> None:
        self._local.sessao_ddgs = None

    def _aguardar_pacing(self) -> None:
        if self._intervalo_minimo_s <= 0:
            return
        espera = 0.0
        with self._lock:
            agora = self._relogio()
            if self._proxima_liberacao_s is None or agora >= self._proxima_liberacao_s:
                self._proxima_liberacao_s = agora + self._intervalo_minimo_s
            else:
                espera = self._proxima_liberacao_s - agora
                self._proxima_liberacao_s += self._intervalo_minimo_s
        if espera > 0:
            self._dormir(espera)

    def buscar_texto(self, query: str, max_resultados: int = 10) -> list[dict[str, str]]:
        ultimo_erro: Exception | None = None

        for backend_atual in self._backends:
            for tentativa in range(2):
                sessao = self._obter_sessao_ddgs()
                self._aguardar_pacing()
                try:
                    itens = sessao.text(
                        query,
                        region=self._regiao,
                        backend=backend_atual,
                        max_results=max_resultados,
                    )
                    return [dict(item) for item in itens]
                except Exception as e:
                    if "no results found" in str(e).lower():
                        return []
                    logger.warning(
                        "Falha transitória na busca web (backend=%s, tentativa=%d): %s",
                        backend_atual,
                        tentativa + 1,
                        e,
                    )
                    self._descartar_sessao_thread()
                    ultimo_erro = e
                    if tentativa == 0 and self._backoff_retry_s > 0:
                        self._dormir(self._backoff_retry_s)

        assert ultimo_erro is not None
        raise ultimo_erro


def montar_bases_queries_geograficas(
    nome_escalada: str,
    nome_pico: str = "",
    cidade: str = "",
) -> list[str]:
    """
    Constrói a lista de bases geográficas desacopladas para busca:
    1. `<via_limpa> <pico_limpo>` (quando houver nome de pico);
    2. `<via_limpa> <cidade_limpa>` (adicionada sempre que `cidade` existir e não estiver
       contida no nome do pico, evitando diluir o ranking ao concatenar pico + cidade juntos);
    3. `[<via_limpa>]` quando nem pico nem cidade forem informados.
    """
    via_limpa = sanitizar_termo_busca(nome_escalada)
    pico_limpo = limpar_nome_pico_para_query(nome_pico)
    cidade_limpa = sanitizar_termo_busca(cidade)

    bases: list[str] = []
    if pico_limpo:
        bases.append(f"{via_limpa} {pico_limpo}".strip())
    if cidade_limpa and (
        not pico_limpo or _normalizar_texto(cidade_limpa) not in _normalizar_texto(pico_limpo)
    ):
        bases.append(f"{via_limpa} {cidade_limpa}".strip())
    if not bases:
        bases.append(via_limpa)
    return bases


def criar_cliente_http_blog_padrao() -> ClienteHttpProtocolo:
    """Cria o cliente HTTP padrão (`primp`) utilizado na extração de embeds de blogs."""
    return cast(
        ClienteHttpProtocolo,
        primp.Client(
            impersonate="chrome",
            impersonate_os="windows",
            timeout=6,
            verify=True,
        ),
    )


class ExtratorBlog:
    """
    Extrator web de redes sociais e blogs via `ddgs` que executa as 4 frentes
    (Instagram, TikTok, Facebook e Geral) para cada base geográfica desacoplada
    (`<via> <pico>` e `<via> <cidade>`), ignora URLs do YouTube na SERP, expõe coleta
    bruta por query/escalada e extrai embeds de blogs aprovados com sessão isolada por thread.
    """

    def __init__(
        self,
        buscador: BuscadorWebProtocolo | None = None,
        cliente_http: ClienteHttpProtocolo | None = None,
        fabrica_cliente_http: Callable[[], ClienteHttpProtocolo] | None = None,
    ) -> None:
        self._buscador: BuscadorWebProtocolo = buscador or _BuscadorDuckDuckGoPadrao()
        self._cliente_http_fixo = cliente_http
        self._fabrica_cliente_http = fabrica_cliente_http or criar_cliente_http_blog_padrao
        self._local = threading.local()

    def _obter_cliente_http(self) -> ClienteHttpProtocolo:
        if self._cliente_http_fixo is not None:
            return self._cliente_http_fixo
        cli = getattr(self._local, "cliente_http", None)
        if cli is None:
            cli = self._fabrica_cliente_http()
            self._local.cliente_http = cli
        return cast(ClienteHttpProtocolo, cli)

    def _descartar_cliente_http_thread(self) -> None:
        self._local.cliente_http = None

    def montar_queries_identificadas(
        self,
        nome_escalada: str,
        nome_pico: str = "",
        cidade: str = "",
    ) -> list[tuple[str, str]]:
        """
        Retorna as queries identificadas `(origem, query)` para cada base geográfica
        desacoplada (`<via> <pico>` e `<via> <cidade>`), omitindo YouTube e nome do setor.
        """
        queries: list[tuple[str, str]] = []
        for base_geo in montar_bases_queries_geograficas(nome_escalada, nome_pico, cidade):
            base = f"{base_geo} escalada".strip()
            queries.extend(
                [
                    ("instagram", f"{base} site:instagram.com"),
                    ("tiktok", f"{base} site:tiktok.com"),
                    ("facebook", f"{base} site:facebook.com"),
                    ("geral", base),
                ]
            )
        return queries

    def montar_query(
        self,
        nome_escalada: str,
        nome_setor: str = "",
        nome_pico: str = "",
        cidade: str = "",
    ) -> str:
        """Retorna a primeira query geral sanitizada (`<via> <pico> escalada`)."""
        _ = nome_setor
        base_primaria = montar_bases_queries_geograficas(nome_escalada, nome_pico, cidade)[0]
        return f"{base_primaria} escalada".strip()

    def extrair_embeds_de_blog(
        self,
        url_blog: str,
        titulo_base: str,
    ) -> list[beta_pb2.CandidatoMidiaBeta]:
        """
        Busca o HTML de uma página `FonteMidia.BLOG` já aprovada nos filtros para recuperar
        vídeos embutidos de YouTube/Instagram. Em caso de falha transitória de socket, reconecta
        uma vez na thread; falhas persistentes de sites externos preservam o blog original.
        """
        resposta = None
        for tentativa in range(2):
            try:
                resposta = self._obter_cliente_http().get(url_blog, timeout=6)
                break
            except Exception as exc:
                logger.warning(
                    "Falha ao obter HTML de %s para extração de embeds (tentativa %d): %s",
                    url_blog,
                    tentativa + 1,
                    exc,
                )
                self._descartar_cliente_http_thread()
                if tentativa == 1:
                    return []
        assert resposta is not None
        if resposta.status_code != 200 or not resposta.text:
            return []
        return extrair_midias_embutidas_html(
            resposta.text,
            titulo_pagina=titulo_base,
            url_pagina=url_blog,
        )

    def executar_query_bruta(
        self,
        query: str,
        max_resultados: int = 8,
    ) -> list[ItemMidiaColetada]:
        """
        Executa uma única query no buscador web e retorna seus itens brutos filtrados
        (excluindo YouTube, perfis sem post específico e domínios da blocklist).
        """
        try:
            resultados_busca = self._buscador.buscar_texto(
                query,
                max_resultados=max_resultados,
            )
        except Exception as e:
            raise RuntimeError(f"Erro na busca de blogs: {e}") from e

        itens_query: list[ItemMidiaColetada] = []
        vistos: set[tuple[str, str, str]] = set()
        for item in resultados_busca:
            link = item.get("href", "").strip()
            if not link:
                continue
            fonte = classificar_fonte_url(link)
            if fonte is None or fonte == beta_pb2.FonteMidia.YOUTUBE:
                continue
            if eh_url_bloqueada(link):
                continue

            url_norm = normalizar_url(link)
            titulo_busca = item.get("title", "").strip()
            body_busca = item.get("body", "").strip()
            assinatura = (url_norm, titulo_busca, body_busca)
            if assinatura in vistos:
                continue
            vistos.add(assinatura)

            itens_query.append(
                ItemMidiaColetada(
                    url=url_norm,
                    titulo=titulo_busca,
                    descricao=body_busca,
                    fonte=fonte,
                    metadados_intrinsecos=False,
                )
            )
        return itens_query

    def coletar_itens_brutos(
        self,
        nome_escalada: str,
        nome_setor: str = "",
        nome_pico: str = "",
        max_resultados: int = 8,
        cidade: str = "",
    ) -> list[ItemMidiaColetada]:
        """
        Executa as queries de busca para a escalada e retorna todos os itens brutos de mídia
        a nível de URL (já descartando links vazios, YouTube, perfis sem post e blocklist),
        permitindo roteamento global contra todas as vias do croqui.
        """
        _ = nome_setor
        if eh_nome_escalada_placeholder(nome_escalada):
            return []

        itens_coletados: list[ItemMidiaColetada] = []
        vistos: set[tuple[str, str, str]] = set()

        for _origem, query in self.montar_queries_identificadas(nome_escalada, nome_pico, cidade):
            for item in self.executar_query_bruta(query, max_resultados=max_resultados):
                assinatura = (item.url, item.titulo, item.descricao)
                if assinatura in vistos:
                    continue
                vistos.add(assinatura)
                itens_coletados.append(item)

        return itens_coletados

    def buscar(
        self,
        nome_escalada: str,
        nome_setor: str = "",
        nome_pico: str = "",
        max_resultados: int = 8,
        cidade: str = "",
        nome_croqui: str = "",
        nomes_setores: Iterable[str] = (),
    ) -> list[beta_pb2.CandidatoMidiaBeta]:
        """Executa a busca para a escalada e retorna a lista deduplicada de candidatos aprovados."""
        itens_brutos = self.coletar_itens_brutos(
            nome_escalada=nome_escalada,
            nome_setor=nome_setor,
            nome_pico=nome_pico,
            max_resultados=max_resultados,
            cidade=cidade,
        )

        candidatos_por_chave: dict[str, beta_pb2.CandidatoMidiaBeta] = {}
        blogs_inspecionados: set[str] = set()

        for item in itens_brutos:
            texto_completo = f"{item.titulo} {item.descricao} {item.url}"
            if not menciona_nome_via(
                texto_completo,
                nome_escalada,
                nomes_setores=nomes_setores,
            ):
                continue
            if not menciona_contexto_local(
                texto_completo,
                nome_pico=nome_pico,
                cidade=cidade,
                nome_croqui=nome_croqui,
            ):
                continue

            chave = chave_identidade_midia(item.url)
            if chave not in candidatos_por_chave:
                cand = beta_pb2.CandidatoMidiaBeta()
                cand.midia.url = item.url
                cand.midia.titulo = item.titulo
                cand.midia.fonte = item.fonte
                cand.match_nome_no_snippet = True
                if item.descricao:
                    cand.snippets.append(item.descricao)
                candidatos_por_chave[chave] = cand
            else:
                existente = candidatos_por_chave[chave]
                if not existente.midia.titulo and item.titulo:
                    existente.midia.titulo = item.titulo
                if item.descricao and item.descricao not in existente.snippets:
                    existente.snippets.append(item.descricao)

            if item.fonte == beta_pb2.FonteMidia.BLOG and chave not in blogs_inspecionados:
                blogs_inspecionados.add(chave)
                titulo_base = item.titulo or item.url
                for cand_embed in self.extrair_embeds_de_blog(item.url, titulo_base):
                    chave_emb = chave_identidade_midia(cand_embed.midia.url)
                    if chave_emb not in candidatos_por_chave:
                        candidatos_por_chave[chave_emb] = cand_embed

        return list(candidatos_por_chave.values())
