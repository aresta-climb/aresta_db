# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Extrator dedicado para YouTube utilizando o endpoint JSON InnerTube (`/youtubei/v1/search`),
sem necessidade de chave da Data API v3, com queries duplas desacopladas (`<via> <pico>` e
`<via> <cidade>`), leitura integral da página retornada (`max_resultados=50`), unificação de
vídeos e Shorts pelo `video_id` e coleta bruta a nível de URL para roteamento multi-via.
"""

import threading
import time
from collections.abc import Callable, Iterable
from typing import Any, cast

import primp

from aresta_api.proto.generated import beta_pb2
from coleta_de_betas.extratores.blog import (
    ItemMidiaColetada,
    eh_nome_escalada_placeholder,
    menciona_contexto_local,
    menciona_nome_via,
    montar_bases_queries_geograficas,
)
from coleta_de_betas.extratores.cliente_http_fake import ClienteHttpProtocolo
from coleta_de_betas.extratores.deduplicador import chave_identidade_midia, normalizar_url

URL_INNERTUBE_SEARCH = "https://www.youtube.com/youtubei/v1/search?prettyPrint=false"
MAX_RESULTADOS_PAGINA_INNERTUBE = 50


def _texto_runs(no: Any) -> str:
    if "simpleText" in no:
        return str(no["simpleText"] or "").strip()
    if "content" in no:
        return str(no["content"] or "").strip()
    return "".join(
        str(r.get("text") or "") for r in no.get("runs", []) if isinstance(r, dict)
    ).strip()


def _extrair_itens_innertube(dados: Any, max_resultados: int) -> list[tuple[str, str, str]]:
    """
    Percorre recursivamente o JSON retornado pelo YouTube InnerTube extraindo
    tuplas `(url, titulo, descricao)` de `videoRenderer`, `reelItemRenderer` e `shortsLockupViewModel`.
    """
    itens: list[tuple[str, str, str]] = []
    chaves_vistas: set[str] = set()

    def _adicionar(url: str, titulo: str, descricao: str) -> None:
        url_norm = normalizar_url(url)
        chave = chave_identidade_midia(url_norm)
        if chave in chaves_vistas:
            for idx_ex, (u_ex, t_ex, d_ex) in enumerate(itens):
                if chave_identidade_midia(u_ex) == chave:
                    novo_tit = t_ex or titulo
                    novo_desc = d_ex or descricao
                    itens[idx_ex] = (u_ex, novo_tit, novo_desc)
                    break
            return
        chaves_vistas.add(chave)
        itens.append((url_norm, titulo, descricao))

    def _visitar(no: Any) -> None:
        if len(itens) >= max_resultados:
            return
        if isinstance(no, list):
            for elem in no:
                _visitar(elem)
            return
        if not isinstance(no, dict):
            return

        if "videoRenderer" in no and isinstance(no["videoRenderer"], dict):
            vr = no["videoRenderer"]
            vid = str(vr.get("videoId") or "").strip()
            if vid:
                titulo = _texto_runs(vr.get("title") or {})
                canal = _texto_runs(vr.get("ownerText") or {}) or _texto_runs(
                    vr.get("longBylineText") or {}
                )
                partes_desc: list[str] = []
                if canal:
                    partes_desc.append(f"Canal: {canal}")
                desc_sim = _texto_runs(vr.get("descriptionSnippet") or {})
                if desc_sim:
                    partes_desc.append(desc_sim)
                for snp in vr.get("detailedMetadataSnippets", []):
                    if isinstance(snp, dict):
                        txt = _texto_runs(snp.get("snippetText") or {})
                        if txt and txt not in partes_desc:
                            partes_desc.append(txt)
                _adicionar(
                    f"https://www.youtube.com/watch?v={vid}",
                    titulo,
                    " | ".join(partes_desc),
                )

        elif "reelItemRenderer" in no and isinstance(no["reelItemRenderer"], dict):
            rr = no["reelItemRenderer"]
            vid = str(rr.get("videoId") or "").strip()
            if vid:
                titulo = _texto_runs(rr.get("headline") or {})
                _adicionar(f"https://www.youtube.com/shorts/{vid}", titulo, "")

        elif "shortsLockupViewModel" in no and isinstance(no["shortsLockupViewModel"], dict):
            sl = no["shortsLockupViewModel"]
            vid = str(
                sl.get("onTap", {})
                .get("innertubeCommand", {})
                .get("reelWatchEndpoint", {})
                .get("videoId")
                or ""
            ).strip()
            if vid:
                titulo = (
                    _texto_runs(sl.get("overlayMetadata", {}).get("primaryText") or {})
                    or str(sl.get("accessibilityText") or "").strip()
                )
                _adicionar(f"https://www.youtube.com/shorts/{vid}", titulo, "")

        for valor in no.values():
            _visitar(valor)

    _visitar(dados)
    return itens


class ExtratorYouTube:
    """
    Extrator dedicado de vídeos e Shorts do YouTube via endpoint JSON InnerTube WEB.
    """

    def __init__(
        self,
        cliente_http: ClienteHttpProtocolo | None = None,
        intervalo_minimo_s: float = 0.4,
        relogio: Callable[[], float] = time.monotonic,
        dormir: Callable[[float], None] = time.sleep,
    ) -> None:
        self._cliente_http: ClienteHttpProtocolo = cliente_http or cast(
            ClienteHttpProtocolo,
            primp.Client(
                impersonate="chrome",
                impersonate_os="windows",
                timeout=10,
                verify=True,
            ),
        )
        self._intervalo_minimo_s = float(intervalo_minimo_s)
        self._relogio = relogio
        self._dormir = dormir
        self._ultima_requisicao_s: float | None = None
        self._lock = threading.Lock()

    def _aguardar_pacing(self) -> None:
        with self._lock:
            if self._intervalo_minimo_s > 0 and self._ultima_requisicao_s is not None:
                decorrido = self._relogio() - self._ultima_requisicao_s
                if decorrido < self._intervalo_minimo_s:
                    self._dormir(self._intervalo_minimo_s - decorrido)
            self._ultima_requisicao_s = self._relogio()

    def montar_queries(
        self,
        nome_escalada: str,
        nome_setor: str = "",
        nome_pico: str = "",
        cidade: str = "",
    ) -> list[str]:
        """
        Monta as queries desacopladas do YouTube (`<via> <pico>` e `<via> <cidade>`),
        sem incluir nome do setor e sem forçar a palavra `'escalada'`.
        """
        _ = nome_setor
        return montar_bases_queries_geograficas(nome_escalada, nome_pico, cidade)

    def montar_query(
        self,
        nome_escalada: str,
        nome_setor: str = "",
        nome_pico: str = "",
        cidade: str = "",
    ) -> str:
        """Retorna a query primária do YouTube (`<via> <pico>`)."""
        return self.montar_queries(nome_escalada, nome_setor, nome_pico, cidade=cidade)[0]

    def _consultar_innertube(self, query: str, max_resultados: int) -> list[tuple[str, str, str]]:
        payload = {
            "context": {
                "client": {
                    "clientName": "WEB",
                    "clientVersion": "2.20250301.01.00",
                    "hl": "pt",
                    "gl": "BR",
                }
            },
            "query": query,
        }
        self._aguardar_pacing()
        try:
            resposta = self._cliente_http.post(
                URL_INNERTUBE_SEARCH,
                json=payload,
                headers={"Content-Type": "application/json"},
                timeout=10,
            )
        except Exception as e:
            raise RuntimeError(f"Erro na conexão com o YouTube InnerTube: {e}") from e

        if resposta.status_code != 200:
            raise RuntimeError(
                f"Erro no YouTube InnerTube ({resposta.status_code}): {resposta.text}"
            )
        return _extrair_itens_innertube(resposta.json(), max_resultados=max_resultados)

    def coletar_itens_brutos(
        self,
        nome_escalada: str,
        nome_setor: str = "",
        nome_pico: str = "",
        max_resultados: int = MAX_RESULTADOS_PAGINA_INNERTUBE,
        cidade: str = "",
    ) -> list[ItemMidiaColetada]:
        """
        Executa as queries desacopladas no YouTube InnerTube e retorna todos os vídeos/Shorts
        brutos unificados por `video_id` (`metadados_intrinsecos=True`), permitindo roteamento
        contra todas as escaladas do croqui sem perder mídias descobertas em outras vias.
        """
        if eh_nome_escalada_placeholder(nome_escalada):
            return []

        por_chave: dict[str, ItemMidiaColetada] = {}
        for query in self.montar_queries(nome_escalada, nome_setor, nome_pico, cidade=cidade):
            for url_norm, titulo, descricao in self._consultar_innertube(query, max_resultados):
                chave = chave_identidade_midia(url_norm)
                if chave not in por_chave:
                    por_chave[chave] = ItemMidiaColetada(
                        url=url_norm,
                        titulo=titulo,
                        descricao=descricao,
                        fonte=beta_pb2.FonteMidia.YOUTUBE,
                        metadados_intrinsecos=True,
                    )
                else:
                    existente = por_chave[chave]
                    por_chave[chave] = ItemMidiaColetada(
                        url=existente.url,
                        titulo=existente.titulo or titulo,
                        descricao=existente.descricao or descricao,
                        fonte=beta_pb2.FonteMidia.YOUTUBE,
                        metadados_intrinsecos=True,
                    )

        return list(por_chave.values())

    def buscar(
        self,
        nome_escalada: str,
        nome_setor: str = "",
        nome_pico: str = "",
        max_resultados: int = MAX_RESULTADOS_PAGINA_INNERTUBE,
        cidade: str = "",
        nome_croqui: str = "",
        nomes_setores: Iterable[str] = (),
    ) -> list[beta_pb2.CandidatoMidiaBeta]:
        """Executa a pesquisa no YouTube e retorna os candidatos aprovados para a escalada."""
        itens_brutos = self.coletar_itens_brutos(
            nome_escalada=nome_escalada,
            nome_setor=nome_setor,
            nome_pico=nome_pico,
            max_resultados=max_resultados,
            cidade=cidade,
        )
        candidatos: list[beta_pb2.CandidatoMidiaBeta] = []
        for item in itens_brutos:
            texto_completo = f"{item.titulo} {item.descricao}"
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

            candidato = beta_pb2.CandidatoMidiaBeta()
            candidato.midia.url = item.url
            candidato.midia.titulo = item.titulo
            candidato.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
            candidato.match_nome_no_snippet = True
            if item.descricao:
                candidato.snippets.append(item.descricao)
            candidatos.append(candidato)

        return candidatos
