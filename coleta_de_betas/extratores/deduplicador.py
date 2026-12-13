# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import re
from collections.abc import Iterable, Sequence
from urllib.parse import parse_qs, urlparse

from aresta_api.proto.generated import beta_pb2, croqui_pb2


def normalizar_url(url: str) -> str:
    """
    Normaliza URLs de redes sociais e blogs removendo parâmetros de query irrelevantes e prefixos www.
    """
    url_limpa = url.strip()
    if not url_limpa:
        return ""
    parsed = urlparse(url_limpa)
    netloc = parsed.netloc.lower()
    if not netloc:
        return ""
    path = parsed.path.rstrip("/")

    if "instagram.com" in netloc:
        match = re.search(r"/(p|reel|reels|tv)/([^/?#]+)", path)
        if match:
            tipo, post_id = match.groups()
            tipo_norm = "reel" if tipo == "reels" else tipo
            return f"https://instagram.com/{tipo_norm}/{post_id}"
        return f"https://instagram.com{path}"

    if "youtube.com" in netloc or "youtu.be" in netloc:
        if "youtu.be" in netloc:
            video_id = path.strip("/").split("/")[0]
            return f"https://youtube.com/watch?v={video_id}"
        qs = parse_qs(parsed.query)
        if qs.get("v"):
            video_id = qs["v"][0]
            return f"https://youtube.com/watch?v={video_id}"
        match_yt_path = re.match(r"^/(embed|v|shorts)/([^/?#]+)", path)
        if match_yt_path:
            tipo_yt, video_id = match_yt_path.groups()
            if tipo_yt == "shorts":
                return f"https://youtube.com/shorts/{video_id}"
            return f"https://youtube.com/watch?v={video_id}"

    return f"https://{netloc.replace('www.', '')}{path}"


def chave_identidade_midia(url: str) -> str:
    """
    Retorna a chave canônica de identidade de uma mídia, unificando vídeos (`watch?v=`,
    `youtu.be/`, `embed/`) e Shorts (`/shorts/`) do YouTube pelo seu `video_id` (`youtube:<id>`).
    """
    norm = normalizar_url(url)
    if not norm:
        return ""
    parsed = urlparse(norm)
    if parsed.netloc == "youtube.com":
        qs = parse_qs(parsed.query)
        if qs.get("v"):
            return f"youtube:{qs['v'][0]}"
        match_short = re.match(r"^/shorts/([^/?#]+)", parsed.path)
        if match_short:
            return f"youtube:{match_short.group(1)}"
    return norm


def obter_urls_conhecidas_escalada(
    escalada: croqui_pb2.Escalada | None = None,
    curadoria: beta_pb2.CuradoriaBetasEscalada | None = None,
) -> set[str]:
    """
    Coleta e normaliza todas as URLs já presentes nas 4 listas da escalada
    (betas aprovados, não scorados, não revisados e rejeitados).
    """
    urls_brutas: list[str] = []
    if escalada is not None:
        urls_brutas.extend(midia.url for midia in escalada.betas)
    if curadoria is not None:
        urls_brutas.extend(cand.midia.url for cand in curadoria.betas_nao_scorados)
        urls_brutas.extend(cand.midia.url for cand in curadoria.betas_nao_revisados)
        urls_brutas.extend(midia_rej.url for midia_rej in curadoria.betas_rejeitados)
    urls = {normalizar_url(u) for u in urls_brutas}
    urls.discard("")
    return urls


def deduplicar_midias(
    listas_de_midias: Iterable[Sequence[beta_pb2.CandidatoMidiaBeta]],
    urls_ja_conhecidas: Iterable[str] = (),
) -> list[beta_pb2.CandidatoMidiaBeta]:
    """
    Agrupa e deduplica candidatos a partir de suas chaves canônicas de identidade,
    descartando mídias já presentes nas listas conhecidas da escalada e
    mesclando títulos, snippets e a flag match_multiplas_fontes.
    """
    conhecidas_chaves = {chave_identidade_midia(u) for u in urls_ja_conhecidas}
    conhecidas_chaves.discard("")

    mapa_candidatos: dict[str, beta_pb2.CandidatoMidiaBeta] = {}
    contagem_fontes: dict[str, int] = {}

    for lista in listas_de_midias:
        for cand in lista:
            url_norm = normalizar_url(cand.midia.url)
            chave = chave_identidade_midia(url_norm)
            if not chave or chave in conhecidas_chaves:
                continue

            contagem_fontes[chave] = contagem_fontes.get(chave, 0) + 1

            if chave not in mapa_candidatos:
                novo_cand = beta_pb2.CandidatoMidiaBeta()
                novo_cand.CopyFrom(cand)
                novo_cand.midia.url = url_norm
                mapa_candidatos[chave] = novo_cand
            else:
                existente = mapa_candidatos[chave]
                if cand.match_nome_no_snippet:
                    existente.match_nome_no_snippet = True
                if not existente.midia.titulo and cand.midia.titulo:
                    existente.midia.titulo = cand.midia.titulo
                for s in cand.snippets:
                    if s and s not in existente.snippets:
                        existente.snippets.append(s)

    for chave, cand_final in mapa_candidatos.items():
        if contagem_fontes[chave] > 1:
            cand_final.match_multiplas_fontes = True

    return list(mapa_candidatos.values())
