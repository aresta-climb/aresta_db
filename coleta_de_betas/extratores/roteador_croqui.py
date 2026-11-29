# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Roteador global multi-via (`1 URL -> N escaladas do croqui`) thread-safe para a coleta de betas.
Pré-indexa tokens geográficos e metadados das vias no `__init__`, aplica cache por sessão para
evitar reavaliar itens repetidos, pré-calcula janelas de texto por item com limitantes exatos
antes de `SequenceMatcher`, suporta agendamento desacoplado de embeds HTML de blogs aprovados
e drena incrementalmente novos candidatos por escalada.
"""

import inspect
import threading
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from aresta_api.proto.generated import beta_pb2
from coleta_de_betas.extratores.blog import (
    LIMIAR_SIMILARIDADE_TYPO,
    ItemMidiaColetada,
    _contem_subsequencia_tokens,
    _normalizar_texto,
    compilar_alvos_contexto_local,
    eh_nome_escalada_placeholder,
    eh_url_bloqueada,
    mascarar_sequencia_tokens,
    normalizar_tokens_texto,
    sanitizar_termo_busca,
    similaridade_atinge_limiar_typo,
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
    conjunto_tokens_via: frozenset[str]
    n_tokens: int
    via_compacta: str
    len_compacta: int
    chars_via: frozenset[str]
    n_chars_via: int
    chave_geo: tuple[str, str, str]
    eh_homonimo_setor: bool
    superstrings_tokens: tuple[tuple[str, ...], ...]
    precisa_mascara: bool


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
    escaladas não-placeholder do croqui com complexidade amortizada linear por item inédito.
    """

    def __init__(
        self,
        escaladas_croqui: Sequence[AlvoEscaladaRoteador],
        extrator_embeds_blog: Callable[[str, str], Sequence[beta_pb2.CandidatoMidiaBeta]]
        | None = None,
        *,
        agendar_embeds_assincrono: bool = False,
    ) -> None:
        self._extrator_embeds_blog = extrator_embeds_blog
        self._agendar_embeds_assincrono = agendar_embeds_assincrono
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
        self._alvos_geo_por_chave: dict[tuple[str, str, str], tuple[str, ...]] = {}

        for alvo, toks in pares_validos:
            chave_geo = (alvo.nome_pico, alvo.cidade, alvo.nome_croqui)
            if chave_geo not in self._alvos_geo_por_chave:
                self._alvos_geo_por_chave[chave_geo] = compilar_alvos_contexto_local(
                    alvo.nome_pico,
                    cidade=alvo.cidade,
                    nome_croqui=alvo.nome_croqui,
                )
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
            via_comp = "".join(toks)
            chars_v = frozenset(via_comp)
            vias_indexadas.append(
                _ViaIndexada(
                    alvo=alvo,
                    tokens_via=toks,
                    conjunto_tokens_via=frozenset(toks),
                    n_tokens=len(toks),
                    via_compacta=via_comp,
                    len_compacta=len(via_comp),
                    chars_via=chars_v,
                    n_chars_via=len(chars_v),
                    chave_geo=chave_geo,
                    eh_homonimo_setor=eh_setor,
                    superstrings_tokens=superstrings,
                    precisa_mascara=bool(eh_setor or superstrings),
                )
            )
            self._ordem_uids.append(alvo.escalada_uid)
            conhecidas_norm = {chave_identidade_midia(u) for u in alvo.chaves_conhecidas}
            conhecidas_norm.discard("")
            self._emitidas_por_uid[alvo.escalada_uid] = conhecidas_norm

        self._vias_indexadas = tuple(vias_indexadas)
        vias_por_geo: dict[tuple[str, str, str], list[_ViaIndexada]] = {}
        for via_idx in self._vias_indexadas:
            vias_por_geo.setdefault(via_idx.chave_geo, []).append(via_idx)
        self._vias_por_geo = {k: tuple(v) for k, v in vias_por_geo.items()}
        self._max_tokens_via = max((v.n_tokens for v in self._vias_indexadas), default=1)
        self._pendentes: dict[tuple[str, str], beta_pb2.CandidatoMidiaBeta] = {}
        self._contagem_fontes: dict[tuple[str, str], int] = {}
        self._blogs_inspecionados: set[str] = set()
        self._tarefas_embeds_pendentes: list[tuple[str, str, tuple[str, ...]]] = []
        self._cache_roteamento: dict[tuple[str, str], tuple[_ViaIndexada, ...]] = {}
        self._itens_sem_match_vistos: set[tuple[str, str, str, bool]] = set()

    @staticmethod
    def _via_casa_precalculado(
        via_idx: _ViaIndexada,
        palavras_base: tuple[str, ...],
        n_pal: int,
        conjunto_tokens: frozenset[str],
        janelas_colapso: set[str],
        janelas_typo: dict[tuple[int, int], list[tuple[str, frozenset[str], int]]],
    ) -> bool:
        if via_idx.conjunto_tokens_via <= conjunto_tokens and _contem_subsequencia_tokens(
            palavras_base, via_idx.tokens_via
        ):
            return True

        len_v = via_idx.len_compacta
        if len_v >= 4 and via_idx.via_compacta in janelas_colapso:
            return True

        if len_v >= 5:
            tam_min = max(1, via_idx.n_tokens - 1)
            tam_max = min(n_pal, via_idx.n_tokens + 1)
            chars_v = via_idx.chars_via
            n_chars_v = via_idx.n_chars_via
            for tam in range(tam_min, tam_max + 1):
                for len_j in range(max(1, len_v - 2), len_v + 3):
                    limiar_min = LIMIAR_SIMILARIDADE_TYPO * (len_v + len_j)
                    for jc, chars_jc, n_chars_j in janelas_typo.get((tam, len_j), ()):
                        comuns = len(chars_v & chars_jc)
                        max_m = min(len_v - (n_chars_v - comuns), len_j - (n_chars_j - comuns))
                        if (2.0 * max_m) >= limiar_min and similaridade_atinge_limiar_typo(
                            via_idx.via_compacta,
                            chars_v,
                            jc,
                            chars_jc,
                        ):
                            return True
        return False

    def _encontrar_vias_compativeis(self, texto_norm: str) -> tuple[_ViaIndexada, ...]:
        texto_compacto = texto_norm.replace(" ", "")
        grupos_ativos: list[tuple[_ViaIndexada, ...]] = [
            grupo
            for chave_geo, grupo in self._vias_por_geo.items()
            if not self._alvos_geo_por_chave[chave_geo]
            or any(
                tok in texto_norm or tok in texto_compacto
                for tok in self._alvos_geo_por_chave[chave_geo]
            )
        ]
        if not grupos_ativos:
            return ()

        palavras_base = tuple(texto_norm.split())
        n_pal = len(palavras_base)
        conjunto_tokens = frozenset(palavras_base)

        tam_max_colapso = min(n_pal, self._max_tokens_via + 2)
        janelas_colapso: set[str] = set()
        janelas_typo: dict[tuple[int, int], list[tuple[str, frozenset[str], int]]] = {}
        for tam in range(1, tam_max_colapso + 1):
            for idx in range(n_pal - tam + 1):
                jc = "".join(palavras_base[idx : idx + tam])
                janelas_colapso.add(jc)
                if tam <= self._max_tokens_via + 1:
                    cj = frozenset(jc)
                    janelas_typo.setdefault((tam, len(jc)), []).append((jc, cj, len(cj)))

        compativeis: list[_ViaIndexada] = []
        for grupo in grupos_ativos:
            for via_idx in grupo:
                if not self._via_casa_precalculado(
                    via_idx,
                    palavras_base,
                    n_pal,
                    conjunto_tokens,
                    janelas_colapso,
                    janelas_typo,
                ):
                    continue

                if via_idx.precisa_mascara:
                    palavras: Sequence[str] = palavras_base
                    if via_idx.eh_homonimo_setor:
                        palavras = mascarar_sequencia_tokens(
                            palavras, ("setor", *via_idx.tokens_via)
                        )
                    for sup in via_idx.superstrings_tokens:
                        palavras = mascarar_sequencia_tokens(palavras, sup)
                    if not tokens_mencionam_via(palavras, via_idx.tokens_via):
                        continue

                compativeis.append(via_idx)

        return tuple(compativeis)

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

    def registrar_embeds_extraidos(
        self,
        uids_vias: Sequence[str],
        embeds: Sequence[beta_pb2.CandidatoMidiaBeta],
    ) -> None:
        """Registra atomicamente vídeos/posts embutidos extraídos do HTML de um blog aprovado."""
        with self._lock:
            for cand_emb in embeds:
                url_emb = normalizar_url(cand_emb.midia.url)
                chave_emb = chave_identidade_midia(url_emb)
                snippet_emb = cand_emb.snippets[0] if cand_emb.snippets else ""
                for uid in uids_vias:
                    self._acumular_sob_lock(
                        escalada_uid=uid,
                        chave=chave_emb,
                        url_norm=url_emb,
                        titulo=cand_emb.midia.titulo,
                        fonte=cand_emb.midia.fonte,
                        snippet=snippet_emb,
                    )

    def drenar_tarefas_embeds_pendentes(self) -> list[tuple[str, str, tuple[str, ...]]]:
        """Drena `(url_blog, titulo_blog, uids_vias)` agendados quando `agendar_embeds_assincrono=True`."""
        with self._lock:
            if not self._tarefas_embeds_pendentes:
                return []
            tarefas = list(self._tarefas_embeds_pendentes)
            self._tarefas_embeds_pendentes.clear()
            return tarefas

    def registrar_itens(self, itens: Iterable[ItemMidiaColetada]) -> None:
        """
        Registra itens brutos descobertos nas buscas e roteia cada URL válida para todas as
        escaladas compatíveis do croqui, reaproveitando cache de avaliação na sessão.
        """
        for item in itens:
            assinatura_bruta = (item.url, item.titulo, item.descricao, item.metadados_intrinsecos)
            if assinatura_bruta in self._itens_sem_match_vistos:
                continue

            url_norm = normalizar_url(item.url)
            chave = chave_identidade_midia(url_norm)
            if not chave or eh_url_bloqueada(url_norm):
                self._itens_sem_match_vistos.add(assinatura_bruta)
                continue

            texto_bruto = (
                f"{item.titulo} {item.descricao}"
                if item.metadados_intrinsecos
                else f"{item.titulo} {item.descricao} {url_norm}"
            )
            texto_norm = _normalizar_texto(texto_bruto)
            chave_cache = (chave, texto_norm)

            vias_match = self._cache_roteamento.get(chave_cache)
            if vias_match is None:
                vias_match = self._encontrar_vias_compativeis(texto_norm)
                self._cache_roteamento[chave_cache] = vias_match
            if not vias_match:
                self._itens_sem_match_vistos.add(assinatura_bruta)
                continue

            uids_match = tuple(v.alvo.escalada_uid for v in vias_match)
            titulo_blog = item.titulo or url_norm
            buscar_embeds_sincrono = False

            with self._lock:
                for uid in uids_match:
                    self._acumular_sob_lock(
                        escalada_uid=uid,
                        chave=chave,
                        url_norm=url_norm,
                        titulo=item.titulo,
                        fonte=item.fonte,
                        snippet=item.descricao,
                    )
                if (
                    item.fonte == beta_pb2.FonteMidia.BLOG
                    and chave not in self._blogs_inspecionados
                    and (self._agendar_embeds_assincrono or self._extrator_embeds_blog is not None)
                ):
                    self._blogs_inspecionados.add(chave)
                    if self._agendar_embeds_assincrono:
                        self._tarefas_embeds_pendentes.append((url_norm, titulo_blog, uids_match))
                    else:
                        buscar_embeds_sincrono = True

            if buscar_embeds_sincrono and self._extrator_embeds_blog is not None:
                embeds = self._extrator_embeds_blog(url_norm, titulo_blog)
                self.registrar_embeds_extraidos(uids_match, embeds)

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
