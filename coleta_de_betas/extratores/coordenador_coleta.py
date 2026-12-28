# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Coordenador concorrente de coleta de betas com pools de threads independentes por provedor
(YouTube `InnerTube`, busca web `ddgs`, extração de embeds HTML em blogs aprovados e extratores
customizados), alimentação por janela deslizante limitada, deduplicação de queries na sessão,
progresso exato por escalada, propagação Fail-Fast e cancelamento cooperativo imediato.
"""

import logging
import queue
import threading
from collections.abc import Callable, Sequence
from functools import partial
from typing import Any, cast

logger = logging.getLogger(__name__)

from aresta_api.proto.generated import beta_pb2
from coleta_de_betas.extratores.blog import ItemMidiaColetada, eh_nome_escalada_placeholder
from coleta_de_betas.extratores.roteador_croqui import (
    AlvoEscaladaRoteador,
    RoteadorMidiasCroqui,
    coletar_itens_de_extrator,
)

WORKERS_YOUTUBE_PADRAO = 4
WORKERS_WEB_PADRAO = 4
WORKERS_EMBEDS_PADRAO = 2
WORKERS_CUSTOMIZADOS_PADRAO = 4
_INTERVALO_SONDAGEM_CANCELAMENTO_S = 0.04


class _PoolWorkersDaemon:
    """Pool leve de threads daemon cooperativas que descarta itens pendentes ao cancelar."""

    def __init__(self, max_workers: int, prefixo_nome: str) -> None:
        self._fila: queue.SimpleQueue[Callable[[], None] | None] = queue.SimpleQueue()
        self._descartar_pendentes = False
        self._threads = [
            threading.Thread(
                target=self._loop_worker,
                name=f"{prefixo_nome}-{idx}",
                daemon=True,
            )
            for idx in range(max_workers)
        ]
        for th in self._threads:
            th.start()

    def _loop_worker(self) -> None:
        while True:
            tarefa = self._fila.get()
            if tarefa is None:
                return
            if not self._descartar_pendentes:
                tarefa()

    def submeter(self, acao: Callable[[], None]) -> None:
        self._fila.put(acao)

    def encerrar(self, aguardar: bool) -> None:
        if not aguardar:
            self._descartar_pendentes = True
        for _ in self._threads:
            self._fila.put(None)
        if aguardar:
            for th in self._threads:
                th.join()


def obter_callback_embeds_blog(
    extratores: Sequence[Any],
) -> Callable[[str, str], Sequence[beta_pb2.CandidatoMidiaBeta]] | None:
    """Retorna o método `extrair_embeds_de_blog` do primeiro extrator compatível, se houver."""
    for extrator in extratores:
        metodo = getattr(extrator, "extrair_embeds_de_blog", None)
        if callable(metodo):
            return cast(Callable[[str, str], Sequence[beta_pb2.CandidatoMidiaBeta]], metodo)
    return None


class CoordenadorColetaParalela:
    """
    Orquestra a busca multi-fonte em pools separados por tipo de request alimentando um
    `RoteadorMidiasCroqui` compartilhado, evitando que a latência do `ddgs` bloqueie o YouTube
    (ou que downloads HTML de blogs bloqueiem buscas de SERP).
    """

    def __init__(
        self,
        escaladas: Sequence[Any],
        extratores: Sequence[Any],
        alvos_roteador: Sequence[AlvoEscaladaRoteador],
        *,
        workers_youtube: int = WORKERS_YOUTUBE_PADRAO,
        workers_web: int = WORKERS_WEB_PADRAO,
        workers_embeds: int = WORKERS_EMBEDS_PADRAO,
        workers_customizados: int = WORKERS_CUSTOMIZADOS_PADRAO,
        deve_cancelar: Callable[[], bool] | None = None,
    ) -> None:
        self.escaladas = list(escaladas)
        self.extratores = list(extratores)
        self._fn_embeds = obter_callback_embeds_blog(self.extratores)
        self.roteador = RoteadorMidiasCroqui(
            alvos_roteador,
            agendar_embeds_assincrono=self._fn_embeds is not None,
        )
        self.workers_youtube = max(1, int(workers_youtube))
        self.workers_web = max(1, int(workers_web))
        self.workers_embeds = max(1, int(workers_embeds))
        self.workers_customizados = max(1, int(workers_customizados))
        self._deve_cancelar = deve_cancelar

    def _cancelamento_solicitado(self) -> bool:
        return bool(self._deve_cancelar is not None and self._deve_cancelar())

    def _construir_plano_tarefas(
        self,
    ) -> tuple[
        list[tuple[Any, str, list[int]]],
        list[tuple[Any, str, list[int]]],
        list[tuple[Any, Any, list[int]]],
        list[int],
    ]:
        pendencias = [0] * len(self.escaladas)
        tarefas_yt: list[tuple[Any, str, list[int]]] = []
        tarefas_web: list[tuple[Any, str, list[int]]] = []
        tarefas_custom: list[tuple[Any, Any, list[int]]] = []

        dedup_yt: dict[tuple[int, str], list[int]] = {}
        dedup_web: dict[tuple[int, str], list[int]] = {}

        for extrator in self.extratores:
            chave_ext = id(extrator)
            eh_yt_granular = hasattr(extrator, "executar_query_bruta") and hasattr(
                extrator, "montar_queries"
            )
            eh_web_granular = hasattr(extrator, "executar_query_bruta") and hasattr(
                extrator, "montar_queries_identificadas"
            )

            for idx_via, info in enumerate(self.escaladas):
                if eh_nome_escalada_placeholder(info.nome_escalada):
                    continue

                if eh_yt_granular:
                    queries_yt = extrator.montar_queries(
                        info.nome_escalada,
                        info.nome_setor,
                        info.nome_pico,
                        cidade=info.cidade,
                    )
                    for q in queries_yt:
                        interessadas = dedup_yt.get((chave_ext, q))
                        if interessadas is None:
                            interessadas = [idx_via]
                            dedup_yt[(chave_ext, q)] = interessadas
                            tarefas_yt.append((extrator, q, interessadas))
                            pendencias[idx_via] += 1
                        elif idx_via not in interessadas:
                            interessadas.append(idx_via)
                            pendencias[idx_via] += 1

                elif eh_web_granular:
                    queries_web = extrator.montar_queries_identificadas(
                        info.nome_escalada,
                        info.nome_pico,
                        cidade=info.cidade,
                    )
                    for _origem, q in queries_web:
                        interessadas = dedup_web.get((chave_ext, q))
                        if interessadas is None:
                            interessadas = [idx_via]
                            dedup_web[(chave_ext, q)] = interessadas
                            tarefas_web.append((extrator, q, interessadas))
                            pendencias[idx_via] += 1
                        elif idx_via not in interessadas:
                            interessadas.append(idx_via)
                            pendencias[idx_via] += 1

                else:
                    tarefas_custom.append((extrator, info, [idx_via]))
                    pendencias[idx_via] += 1

        return tarefas_yt, tarefas_web, tarefas_custom, pendencias

    def executar(
        self,
        ao_concluir_escalada: Callable[[int, int, Any], None] | None = None,
    ) -> None:
        """
        Despacha as tarefas nos pools separados por provedor com janela deslizante limitada
        e bloqueia apenas a thread coordenadora atual até conclusão, cancelamento ou falha.
        """
        total = len(self.escaladas)
        if total == 0 or self._cancelamento_solicitado():
            return

        tarefas_yt, tarefas_web, tarefas_custom, pendencias = self._construir_plano_tarefas()
        concluidas = 0

        for idx_via, rest in enumerate(pendencias):
            if rest == 0:
                concluidas += 1
                if ao_concluir_escalada is not None:
                    ao_concluir_escalada(concluidas, total, self.escaladas[idx_via])
                if self._cancelamento_solicitado():
                    return

        total_iniciais = len(tarefas_yt) + len(tarefas_web) + len(tarefas_custom)
        if total_iniciais == 0:
            return

        lock_estado = threading.Lock()
        abortado = False
        cancelado_cooperativamente = False
        tarefas_em_voo = 0
        fila_eventos: queue.SimpleQueue[tuple[str, str, Any]] = queue.SimpleQueue()

        executores: list[_PoolWorkersDaemon] = []
        pool_yt: _PoolWorkersDaemon | None = None
        pool_web: _PoolWorkersDaemon | None = None
        pool_embeds: _PoolWorkersDaemon | None = None
        pool_custom: _PoolWorkersDaemon | None = None

        if tarefas_yt:
            pool_yt = _PoolWorkersDaemon(
                max_workers=min(self.workers_youtube, len(tarefas_yt)),
                prefixo_nome="ColetaYT",
            )
            executores.append(pool_yt)
        if tarefas_web:
            pool_web = _PoolWorkersDaemon(
                max_workers=min(self.workers_web, len(tarefas_web)),
                prefixo_nome="ColetaWeb",
            )
            executores.append(pool_web)
        if self._fn_embeds is not None and (tarefas_web or tarefas_custom):
            pool_embeds = _PoolWorkersDaemon(
                max_workers=self.workers_embeds,
                prefixo_nome="ColetaEmbeds",
            )
            executores.append(pool_embeds)
        if tarefas_custom:
            pool_custom = _PoolWorkersDaemon(
                max_workers=min(self.workers_customizados, len(tarefas_custom)),
                prefixo_nome="ColetaCustom",
            )
            executores.append(pool_custom)

        def _rodar_embed(
            fn_emb: Callable[[str, str], Sequence[beta_pb2.CandidatoMidiaBeta]],
            url_blog: str,
            titulo_blog: str,
            uids_vias: tuple[str, ...],
        ) -> None:
            embeds = fn_emb(url_blog, titulo_blog)
            with lock_estado:
                interromper = abortado or self._cancelamento_solicitado()
            if not interromper and embeds:
                self.roteador.registrar_embeds_extraidos(uids_vias, embeds)

        def _rodar_query(extrator: Any, query: str) -> None:
            itens: list[ItemMidiaColetada] = extrator.executar_query_bruta(query)
            with lock_estado:
                interromper = abortado or self._cancelamento_solicitado()
            if not interromper and itens:
                self.roteador.registrar_itens(itens)

        def _rodar_custom(extrator: Any, info: Any) -> None:
            itens = coletar_itens_de_extrator(extrator, info)
            with lock_estado:
                interromper = abortado or self._cancelamento_solicitado()
            if not interromper and itens:
                self.roteador.registrar_itens(itens)

        def _executar_passo(
            nome_pool: str,
            acao: Callable[[], None],
            interessadas: list[int],
            verificar_embeds: bool,
        ) -> None:
            nonlocal tarefas_em_voo
            recem_concluidas: list[int] = []
            erro: BaseException | None = None
            try:
                with lock_estado:
                    interromper = abortado or self._cancelamento_solicitado()
                if not interromper:
                    acao()
                    if verificar_embeds and pool_embeds is not None and self._fn_embeds is not None:
                        pendentes_emb = self.roteador.drenar_tarefas_embeds_pendentes()
                        if pendentes_emb:
                            with lock_estado:
                                if not abortado and not self._cancelamento_solicitado():
                                    n_emb = len(pendentes_emb)
                                    tarefas_em_voo += n_emb
                                    for idx_v in interessadas:
                                        pendencias[idx_v] += n_emb
                                    for url_b, tit_b, uids_b in pendentes_emb:
                                        pool_embeds.submeter(
                                            partial(
                                                _executar_passo,
                                                "embeds",
                                                partial(
                                                    _rodar_embed,
                                                    self._fn_embeds,
                                                    url_b,
                                                    tit_b,
                                                    uids_b,
                                                ),
                                                interessadas,
                                                False,
                                            )
                                        )
            except BaseException as exc:
                logger.warning("Falha no pool '%s' durante coleta paralela: %s", nome_pool, exc)
                erro = exc
            finally:
                with lock_estado:
                    for idx_v in interessadas:
                        pendencias[idx_v] -= 1
                        if pendencias[idx_v] == 0:
                            recem_concluidas.append(idx_v)
                    tarefas_em_voo -= 1
                if erro is not None:
                    fila_eventos.put(("erro", nome_pool, erro))
                else:
                    fila_eventos.put(("ok", nome_pool, recem_concluidas))

        cursores = {"yt": 0, "web": 0, "custom": 0}
        em_voo_pool = {"yt": 0, "web": 0, "custom": 0, "embeds": 0}
        limites_janela = {
            "yt": 1 if self.workers_youtube == 1 else self.workers_youtube * 2,
            "web": 1 if self.workers_web == 1 else self.workers_web * 2,
            "custom": 1 if self.workers_customizados == 1 else self.workers_customizados * 2,
        }

        def _abastecer_pool(nome_pool: str) -> None:
            nonlocal tarefas_em_voo
            if nome_pool == "yt" and pool_yt is not None:
                while em_voo_pool["yt"] < limites_janela["yt"] and cursores["yt"] < len(tarefas_yt):
                    ext, q, inter = tarefas_yt[cursores["yt"]]
                    cursores["yt"] += 1
                    em_voo_pool["yt"] += 1
                    with lock_estado:
                        tarefas_em_voo += 1
                    pool_yt.submeter(
                        partial(_executar_passo, "yt", partial(_rodar_query, ext, q), inter, False)
                    )
            elif nome_pool == "web" and pool_web is not None:
                while em_voo_pool["web"] < limites_janela["web"] and cursores["web"] < len(
                    tarefas_web
                ):
                    ext, q, inter = tarefas_web[cursores["web"]]
                    cursores["web"] += 1
                    em_voo_pool["web"] += 1
                    with lock_estado:
                        tarefas_em_voo += 1
                    pool_web.submeter(
                        partial(_executar_passo, "web", partial(_rodar_query, ext, q), inter, True)
                    )
            elif nome_pool == "custom" and pool_custom is not None:
                while em_voo_pool["custom"] < limites_janela["custom"] and cursores["custom"] < len(
                    tarefas_custom
                ):
                    ext, inf, inter = tarefas_custom[cursores["custom"]]
                    cursores["custom"] += 1
                    em_voo_pool["custom"] += 1
                    with lock_estado:
                        tarefas_em_voo += 1
                    pool_custom.submeter(
                        partial(
                            _executar_passo, "custom", partial(_rodar_custom, ext, inf), inter, True
                        )
                    )

        erro_fatal: BaseException | None = None
        try:
            _abastecer_pool("yt")
            _abastecer_pool("web")
            _abastecer_pool("custom")

            while True:
                restam_nao_submetidas = (
                    cursores["yt"] < len(tarefas_yt)
                    or cursores["web"] < len(tarefas_web)
                    or cursores["custom"] < len(tarefas_custom)
                )
                with lock_estado:
                    sem_voo = tarefas_em_voo == 0
                if not restam_nao_submetidas and sem_voo and fila_eventos.empty():
                    break

                try:
                    tipo_ev, nome_pool_ev, carga = fila_eventos.get(
                        timeout=_INTERVALO_SONDAGEM_CANCELAMENTO_S
                    )
                except queue.Empty:
                    if self._cancelamento_solicitado():
                        with lock_estado:
                            abortado = True
                        cancelado_cooperativamente = True
                        break
                    continue

                if em_voo_pool[nome_pool_ev] > 0:
                    em_voo_pool[nome_pool_ev] -= 1

                if tipo_ev == "erro":
                    with lock_estado:
                        abortado = True
                    erro_fatal = carga
                    break

                for idx_concluida in carga:
                    concluidas += 1
                    if ao_concluir_escalada is not None:
                        ao_concluir_escalada(concluidas, total, self.escaladas[idx_concluida])
                    if self._cancelamento_solicitado():
                        with lock_estado:
                            abortado = True
                        cancelado_cooperativamente = True
                        break
                if abortado:
                    break

                _abastecer_pool(nome_pool_ev)
        finally:
            with lock_estado:
                abortado = True
            for executor in executores:
                executor.encerrar(aguardar=not cancelado_cooperativamente)

        if erro_fatal is not None:
            raise erro_fatal
