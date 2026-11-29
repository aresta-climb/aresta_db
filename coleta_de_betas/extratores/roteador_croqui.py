# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Roteador global multi-via (`1 URL -> N escaladas do croqui`) thread-safe para a coleta de betas.
Recebe itens brutos a nível de URL, deduplica por identidade canônica (incluindo unificação de
Shorts e vídeos do YouTube pelo `video_id`), valida contexto geográfico local, resolve colisões
de nomes de setores e superstrings entre vias do mesmo croqui, extrai embeds HTML de blogs
aprovados no máximo uma vez por URL e drena incrementalmente novos candidatos por escalada.
"""

import inspect
import threading
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from aresta_api.proto.generated import beta_pb2
from coleta_de_betas.extratores.blog import (
    ItemMidiaColetada,
    _contem_subsequencia_tokens,
    eh_nome_escalada_placeholder,
    eh_url_bloqueada,
    mascarar_sequencia_tokens,
    menciona_contexto_local,
    normalizar_tokens_texto,
    sanitizar_termo_busca,
    tokens_mencionam_via,
)
from coleta_de_betas.extratores.deduplicador import chave_identidade_midia, normalizar_url


@dataclass(frozen=True)
class AlvoEscaladaRoteador:
    """Metadados e conjunto de chaves já conhecidas de uma escalada do croqui para roteamento."""

    escalada_uid: str
    nome_escalada: str
    nome_setor: str = ""
    nome_pico: str = ""
    cidade: str = ""
    nome_croqui: str = ""
    chaves_conhecidas: frozenset[str] = frozenset()


@dataclass(frozen=True)
class _ViaIndexada:
    alvo: AlvoEscaladaRoteador
    tokens_via: tuple[str, ...]
    eh_homonimo_setor: bool
    superstrings_tokens: tuple[tuple[str, ...], ...]


def coletar_itens_de_extrator(extrator: Any, info: Any) -> list[ItemMidiaColetada]:
    """
    Obtém itens brutos a nível de URL a partir de um extrator nativo (`coletar_itens_brutos`)
    ou converte o retorno de implementações customizadas de `ExtratorBetaProtocolo` (`buscar`).
    """
    if hasattr(extrator, "coletar_itens_brutos"):
        return list(
            extrator.coletar_itens_brutos(
                nome_escalada=info.nome_escalada,
                nome_setor=info.nome_setor,
                nome_pico=info.nome_pico,
                cidade=info.cidade,
            )
        )

    fn_buscar = extrator.buscar
    params = inspect.signature(fn_buscar).parameters
    aceita_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    kwargs: dict[str, Any] = {
        "nome_escalada": info.nome_escalada,
        "nome_setor": info.nome_setor,
        "nome_pico": info.nome_pico,
    }
    if "cidade" in params or aceita_var_kw:
        kwargs["cidade"] = info.cidade
    if "nome_croqui" in params or aceita_var_kw:
        kwargs["nome_croqui"] = info.nome_croqui

    candidatos = fn_buscar(**kwargs)
    return [
        ItemMidiaColetada(
            url=cand.midia.url,
            titulo=cand.midia.titulo,
            descricao=" | ".join(s for s in cand.snippets if s),
            fonte=cand.midia.fonte,
            metadados_intrinsecos=True,
        )
        for cand in candidatos
    ]


class RoteadorMidiasCroqui:
    """
    Pool global thread-safe que cruza cada URL válida descoberta na sessão contra todas as
    escaladas não-placeholder do croqui, evitando perder vídeos de outras vias do mesmo croqui.
    """

    def __init__(
        self,
        escaladas_croqui: Sequence[AlvoEscaladaRoteador],
        extrator_embeds_blog: Callable[[str, str], Sequence[beta_pb2.CandidatoMidiaBeta]]
        | None = None,
    ) -> None:
        self._extrator_embeds_blog = extrator_embeds_blog
        self._lock = threading.Lock()

        tokens_setores = [
            tuple(normalizar_tokens_texto(sanitizar_termo_busca(a.nome_setor)))
            for a in escaladas_croqui
            if a.nome_setor
        ]

        pares_validos: list[tuple[AlvoEscaladaRoteador, tuple[str, ...]]] = []
        for alvo in escaladas_croqui:
            if eh_nome_escalada_placeholder(alvo.nome_escalada):
                continue
            toks = tuple(normalizar_tokens_texto(sanitizar_termo_busca(alvo.nome_escalada)))
            pares_validos.append((alvo, toks))

        todos_tokens_unicos = list(dict.fromkeys(toks for _, toks in pares_validos))

        vias_indexadas: list[_ViaIndexada] = []
        self._ordem_uids: list[str] = []
        self._emitidas_por_uid: dict[str, set[str]] = {}

        for alvo, toks in pares_validos:
            eh_setor = any(_contem_subsequencia_tokens(ts, toks) for ts in tokens_setores)
            superstrings = tuple(
                sorted(
                    (
                        outro
                        for outro in todos_tokens_unicos
                        if len(outro) > len(toks) and _contem_subsequencia_tokens(outro, toks)
                    ),
                    key=len,
                    reverse=True,
                )
            )
            vias_indexadas.append(
                _ViaIndexada(
                    alvo=alvo,
                    tokens_via=toks,
                    eh_homonimo_setor=eh_setor,
                    superstrings_tokens=superstrings,
                )
            )
            self._ordem_uids.append(alvo.escalada_uid)
            conhecidas_norm = {chave_identidade_midia(u) for u in alvo.chaves_conhecidas}
            conhecidas_norm.discard("")
            self._emitidas_por_uid[alvo.escalada_uid] = conhecidas_norm

        self._vias_indexadas = tuple(vias_indexadas)
        self._pendentes: dict[tuple[str, str], beta_pb2.CandidatoMidiaBeta] = {}
        self._contagem_fontes: dict[tuple[str, str], int] = {}
        self._blogs_inspecionados: set[str] = set()

    def _encontrar_vias_compativeis(self, texto: str) -> list[_ViaIndexada]:
        palavras_base: Sequence[str] = normalizar_tokens_texto(texto)
        cache_geo: dict[tuple[str, str, str], bool] = {}
        compativeis: list[_ViaIndexada] = []

        for via_idx in self._vias_indexadas:
            alvo = via_idx.alvo
            chave_geo = (alvo.nome_pico, alvo.cidade, alvo.nome_croqui)
            if chave_geo not in cache_geo:
                cache_geo[chave_geo] = menciona_contexto_local(
                    texto,
                    nome_pico=alvo.nome_pico,
                    cidade=alvo.cidade,
                    nome_croqui=alvo.nome_croqui,
                )
            if not cache_geo[chave_geo]:
                continue

            palavras: Sequence[str] = palavras_base
            if via_idx.eh_homonimo_setor:
                palavras = mascarar_sequencia_tokens(palavras, ("setor", *via_idx.tokens_via))
            for sup in via_idx.superstrings_tokens:
                palavras = mascarar_sequencia_tokens(palavras, sup)

            if tokens_mencionam_via(palavras, via_idx.tokens_via):
                compativeis.append(via_idx)

        return compativeis

    def _acumular_sob_lock(
        self,
        escalada_uid: str,
        chave: str,
        url_norm: str,
        titulo: str,
        fonte: beta_pb2.FonteMidia.Enum.ValueType,
        snippet: str,
    ) -> None:
        if chave in self._emitidas_por_uid[escalada_uid]:
            return
        par = (escalada_uid, chave)
        nova_contagem = self._contagem_fontes.get(par, 0) + 1
        self._contagem_fontes[par] = nova_contagem

        if par not in self._pendentes:
            cand = beta_pb2.CandidatoMidiaBeta()
            cand.midia.url = url_norm
            cand.midia.titulo = titulo
            cand.midia.fonte = fonte
            cand.match_nome_no_snippet = True
            if snippet:
                cand.snippets.append(snippet)
            self._pendentes[par] = cand
        else:
            existente = self._pendentes[par]
            if not existente.midia.titulo and titulo:
                existente.midia.titulo = titulo
            if snippet and snippet not in existente.snippets:
                existente.snippets.append(snippet)
            if nova_contagem > 1:
                existente.match_multiplas_fontes = True

    def registrar_itens(self, itens: Iterable[ItemMidiaColetada]) -> None:
        """
        Registra itens brutos descobertos nas buscas e roteia cada URL válida para todas as
        escaladas compatíveis do croqui, extraindo embeds HTML de blogs aprovados no máximo 1x.
        """
        for item in itens:
            url_norm = normalizar_url(item.url)
            chave = chave_identidade_midia(url_norm)
            if not chave or eh_url_bloqueada(url_norm):
                continue

            texto = (
                f"{item.titulo} {item.descricao}"
                if item.metadados_intrinsecos
                else f"{item.titulo} {item.descricao} {url_norm}"
            )
            vias_match = self._encontrar_vias_compativeis(texto)
            if not vias_match:
                continue

            buscar_embeds = False
            with self._lock:
                for via_idx in vias_match:
                    self._acumular_sob_lock(
                        escalada_uid=via_idx.alvo.escalada_uid,
                        chave=chave,
                        url_norm=url_norm,
                        titulo=item.titulo,
                        fonte=item.fonte,
                        snippet=item.descricao,
                    )
                if (
                    item.fonte == beta_pb2.FonteMidia.BLOG
                    and self._extrator_embeds_blog is not None
                    and chave not in self._blogs_inspecionados
                ):
                    self._blogs_inspecionados.add(chave)
                    buscar_embeds = True

            if buscar_embeds and self._extrator_embeds_blog is not None:
                embeds = self._extrator_embeds_blog(url_norm, item.titulo or url_norm)
                with self._lock:
                    for cand_emb in embeds:
                        url_emb = normalizar_url(cand_emb.midia.url)
                        chave_emb = chave_identidade_midia(url_emb)
                        snippet_emb = cand_emb.snippets[0] if cand_emb.snippets else ""
                        for via_idx in vias_match:
                            self._acumular_sob_lock(
                                escalada_uid=via_idx.alvo.escalada_uid,
                                chave=chave_emb,
                                url_norm=url_emb,
                                titulo=cand_emb.midia.titulo,
                                fonte=cand_emb.midia.fonte,
                                snippet=snippet_emb,
                            )

    def drenar_novos_candidatos(self) -> list[tuple[str, list[beta_pb2.CandidatoMidiaBeta]]]:
        """
        Drena atomicamente todos os novos candidatos pendentes agrupados por `escalada_uid`
        na ordem das vias do croqui, marcando suas chaves como já emitidas nesta sessão.
        """
        with self._lock:
            if not self._pendentes:
                return []

            por_uid: dict[str, list[beta_pb2.CandidatoMidiaBeta]] = {}
            for (uid, chave), cand in self._pendentes.items():
                self._emitidas_por_uid[uid].add(chave)
                por_uid.setdefault(uid, []).append(cand)

            self._pendentes.clear()
            self._contagem_fontes.clear()

            return [(uid, por_uid[uid]) for uid in self._ordem_uids if uid in por_uid]
