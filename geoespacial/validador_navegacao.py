# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Validador topológico e direcional de conectividade para MapaNavegacaoPico."""

from __future__ import annotations

import math
from collections import defaultdict, deque
from collections.abc import Sequence
from dataclasses import dataclass

from aresta_api.proto.generated import croqui_pb2
from editor.core.spline_catmull_rom import Ponto2D
from editor.core.topologia_2d import projetar_ponto_em_segmento_2d

TOLERANCIA_ANCORAGEM_METROS = 15.0
LIMIAR_PONTAS_QUASE_CONECTADAS_METROS = 8.0


@dataclass(frozen=True)
class RelatorioValidacaoNavegacao:
    """Diagnóstico completo de saúde topológica do grafo de navegação de um Pico."""

    estacionamentos_total: int
    destinos_conectados_uids: tuple[str, ...]
    destinos_ilhados_uids: tuple[str, ...]
    entidades_sem_destino_uids: tuple[str, ...]
    total_conflitos_abertos: int
    pontas_quase_conectadas: tuple[tuple[tuple[int, int], tuple[int, int], float], ...]
    saudavel: bool


def _para_xy_local(lat_e7: int, lon_e7: int, lat_ref_e7: int, lon_ref_e7: int) -> Ponto2D:
    escala_y = (math.pi / 180.0) * 6371000.0 / 10_000_000.0
    escala_x = escala_y * max(0.05, math.cos(math.radians(lat_ref_e7 / 10_000_000.0)))
    return Ponto2D((lon_e7 - lon_ref_e7) * escala_x, (lat_e7 - lat_ref_e7) * escala_y)


def _distancia_ponto_trecho_metros(
    pt_xy: Ponto2D,
    trecho_xy: Sequence[Ponto2D],
) -> float:
    melhor = float("inf")
    for i in range(len(trecho_xy) - 1):
        _, _, d = projetar_ponto_em_segmento_2d(pt_xy, trecho_xy[i], trecho_xy[i + 1])
        if d < melhor:
            melhor = d
    return melhor


def validar_mapa_navegacao_pico(
    mapa: croqui_pb2.MapaNavegacaoPico,
    *,
    uids_entidades_esperadas: Sequence[str] = (),
) -> RelatorioValidacaoNavegacao:
    """
    Executa busca dirigida a partir dos `EstacionamentoPico` até cada `PontoDestinoEscalada`
    respeitando arestas unidirecionais (`RAPEL` / `APENAS_ORIGEM_DESTINO`), contabilizando
    conflitos de waypoints abertos e detectando extremidades quase conectadas (`<= 8m`).
    """
    todos_pts: list[tuple[int, int]] = []
    for t in mapa.trechos:
        for p in t.pontos:
            todos_pts.append((p.latitude, p.longitude))
    for e in mapa.estacionamentos:
        todos_pts.append((e.localizacao.latitude, e.localizacao.longitude))
    for d in mapa.destinos:
        todos_pts.append((d.localizacao.latitude, d.localizacao.longitude))

    lat_ref = todos_pts[0][0] if todos_pts else -200000000
    lon_ref = todos_pts[0][1] if todos_pts else -440000000

    adj: dict[tuple[int, int], set[tuple[int, int]]] = defaultdict(set)
    trechos_info: list[
        tuple[tuple[int, int], tuple[int, int], bool, list[Ponto2D]]
    ] = []
    extremidades_unicas: dict[tuple[int, int], Ponto2D] = {}

    for t in mapa.trechos:
        if len(t.pontos) < 2:
            continue
        u = (t.pontos[0].latitude, t.pontos[0].longitude)
        v = (t.pontos[-1].latitude, t.pontos[-1].longitude)
        pts_xy = [
            _para_xy_local(p.latitude, p.longitude, lat_ref, lon_ref) for p in t.pontos
        ]
        eh_bidir = (
            t.modalidade != croqui_pb2.ModalidadeTrecho.RAPEL
            and t.sentido != croqui_pb2.SentidoTrecho.APENAS_ORIGEM_DESTINO
        )
        adj[u].add(v)
        if eh_bidir:
            adj[v].add(u)
        trechos_info.append((u, v, eh_bidir, pts_xy))
        extremidades_unicas[u] = pts_xy[0]
        extremidades_unicas[v] = pts_xy[-1]

    # Sementes da BFS a partir dos EstacionamentoPico
    visitados: set[tuple[int, int]] = set()
    fila: deque[tuple[int, int]] = deque()
    est_xys: list[Ponto2D] = []

    for est in mapa.estacionamentos:
        c_est = (est.localizacao.latitude, est.localizacao.longitude)
        xy_est = _para_xy_local(c_est[0], c_est[1], lat_ref, lon_ref)
        est_xys.append(xy_est)
        if c_est in extremidades_unicas:
            visitados.add(c_est)
            fila.append(c_est)
        for u, v, eh_bidir, pts_xy in trechos_info:
            if _distancia_ponto_trecho_metros(xy_est, pts_xy) <= TOLERANCIA_ANCORAGEM_METROS:
                if v not in visitados:
                    visitados.add(v)
                    fila.append(v)
                if eh_bidir and u not in visitados:
                    visitados.add(u)
                    fila.append(u)

    while fila:
        atual = fila.popleft()
        for viz in adj.get(atual, ()):
            if viz not in visitados:
                visitados.add(viz)
                fila.append(viz)

    conectados: list[str] = []
    ilhados: list[str] = []
    alvos_presentes: set[str] = set()

    for dest in mapa.destinos:
        uid = dest.alvo_uid
        if uid:
            alvos_presentes.add(uid)
        c_dest = (dest.localizacao.latitude, dest.localizacao.longitude)
        xy_dest = _para_xy_local(c_dest[0], c_dest[1], lat_ref, lon_ref)

        alcancado = c_dest in visitados or any(
            xy_dest.distancia_ate(xy_e) <= TOLERANCIA_ANCORAGEM_METROS for xy_e in est_xys
        )
        if not alcancado:
            for u, v, eh_bidir, pts_xy in trechos_info:
                if (
                    _distancia_ponto_trecho_metros(xy_dest, pts_xy)
                    <= TOLERANCIA_ANCORAGEM_METROS
                ):
                    # Se destino cai no meio de u->v: é alcançável se u foi visitado (ou v se bidirecional)
                    if u in visitados or (eh_bidir and v in visitados):
                        alcancado = True
                        break

        if uid:
            if alcancado:
                if uid not in conectados:
                    conectados.append(uid)
            else:
                if uid not in ilhados:
                    ilhados.append(uid)

    sem_destino = [u for u in uids_entidades_esperadas if u and u not in alvos_presentes]

    conflitos = sum(1 for m in mapa.marcos if len(m.variantes_conflito) > 0) + sum(
        1 for d in mapa.destinos if len(d.variantes_conflito) > 0
    )

    # Detecção de pontas distintas quase conectadas (0 < d <= 8m)
    lista_ext = list(extremidades_unicas.items())
    quase_conectadas: list[tuple[tuple[int, int], tuple[int, int], float]] = []
    for i in range(len(lista_ext)):
        k1, xy1 = lista_ext[i]
        for j in range(i + 1, len(lista_ext)):
            k2, xy2 = lista_ext[j]
            dist_ext = xy1.distancia_ate(xy2)
            if 0.0 < dist_ext <= LIMIAR_PONTAS_QUASE_CONECTADAS_METROS:
                quase_conectadas.append((k1, k2, round(dist_ext, 2)))

    saudavel = (
        len(mapa.estacionamentos) >= 1
        and len(ilhados) == 0
        and len(sem_destino) == 0
        and conflitos == 0
    )

    return RelatorioValidacaoNavegacao(
        estacionamentos_total=len(mapa.estacionamentos),
        destinos_conectados_uids=tuple(conectados),
        destinos_ilhados_uids=tuple(ilhados),
        entidades_sem_destino_uids=tuple(sem_destino),
        total_conflitos_abertos=conflitos,
        pontas_quase_conectadas=tuple(quase_conectadas),
        saudavel=saudavel,
    )
