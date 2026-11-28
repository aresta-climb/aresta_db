# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Extração de isolinhas topográficas (Marching Squares + Chaikin) e função de Tobler."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Callable, Sequence

from aresta_api.proto.generated import croqui_pb2
from geoespacial.cliente_terrarium import GradeElevacaoTerrarium
from geoespacial.extrator_contexto_osm import codificar_deltas_e7

RAIO_TERRA_M = 6371000.0


def distancia_haversine_metros(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calcula a distância geodésica em metros entre dois pontos `(lat, lon)` em graus."""
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    r1 = math.radians(lat1)
    r2 = math.radians(lat2)
    s_lat = math.sin(d_lat * 0.5)
    s_lon = math.sin(d_lon * 0.5)
    a = s_lat * s_lat + math.cos(r1) * math.cos(r2) * s_lon * s_lon
    return RAIO_TERRA_M * 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def _interpolar_aresta(
    v1: float,
    v2: float,
    nivel: float,
    p1: tuple[float, float],
    p2: tuple[float, float],
) -> tuple[float, float]:
    denom = v2 - v1
    t = 0.5 if abs(denom) < 1e-9 else max(0.0, min(1.0, (nivel - v1) / denom))
    return (p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1]))


def _chave_vertice(pt: tuple[float, float]) -> tuple[int, int]:
    return (round(pt[0] * 10_000_000.0), round(pt[1] * 10_000_000.0))


def _costurar_segmentos(
    segmentos: Sequence[tuple[tuple[float, float], tuple[float, float]]],
) -> list[list[tuple[float, float]]]:
    """Une segmentos de Marching Squares compartilhando vértices nas mesmas coordenadas E7."""
    adj: dict[tuple[int, int], list[int]] = defaultdict(list)
    pts_chave: dict[tuple[int, int], tuple[float, float]] = {}
    arestas: list[tuple[tuple[int, int], tuple[int, int]]] = [
        (ka, kb)
        for p_a, p_b in segmentos
        if (ka := _chave_vertice(p_a)) != (kb := _chave_vertice(p_b))
        and not pts_chave.update({ka: p_a, kb: p_b})
    ]
    for idx, (ka, kb) in enumerate(arestas):
        adj[ka].append(idx)
        adj[kb].append(idx)

    usadas = [False] * len(arestas)
    polilinhas: list[list[tuple[float, float]]] = []

    ordem_inicio = sorted(
        range(len(arestas)),
        key=lambda idx_e: min(len(adj[arestas[idx_e][0]]), len(adj[arestas[idx_e][1]])),
    )

    for idx_ini in ordem_inicio:
        if usadas[idx_ini]:
            continue
        usadas[idx_ini] = True
        ka, kb = arestas[idx_ini]
        if len(adj[kb]) == 1 and len(adj[ka]) > 1:
            ka, kb = kb, ka
        cadeia: list[tuple[int, int]] = [ka, kb]

        atual = kb
        while True:
            prox_idx = next((ei for ei in adj[atual] if not usadas[ei]), None)
            if prox_idx is None:
                break
            usadas[prox_idx] = True
            u, v = arestas[prox_idx]
            atual = v if u == atual else u
            cadeia.append(atual)
            if atual == cadeia[0]:
                break

        polilinhas.append([pts_chave[k] for k in cadeia])

    return polilinhas


def _suavizar_chaikin(pontos: Sequence[tuple[float, float]]) -> list[tuple[float, float]]:
    """Aplica 1 passada de suavização de cantos de Chaikin preservando pontas/anéis."""
    fechado = len(pontos) >= 4 and _chave_vertice(pontos[0]) == _chave_vertice(pontos[-1])
    if fechado:
        anel = list(pontos[:-1])
        n = len(anel)
        suave: list[tuple[float, float]] = []
        for i in range(n):
            p0 = anel[i]
            p1 = anel[(i + 1) % n]
            suave.append((0.75 * p0[0] + 0.25 * p1[0], 0.75 * p0[1] + 0.25 * p1[1]))
            suave.append((0.25 * p0[0] + 0.75 * p1[0], 0.25 * p0[1] + 0.75 * p1[1]))
        suave.append(suave[0])
        return suave

    suave_aberta: list[tuple[float, float]] = [pontos[0]]
    for i in range(len(pontos) - 1):
        p0 = pontos[i]
        p1 = pontos[i + 1]
        suave_aberta.append((0.75 * p0[0] + 0.25 * p1[0], 0.75 * p0[1] + 0.25 * p1[1]))
        suave_aberta.append((0.25 * p0[0] + 0.75 * p1[0], 0.25 * p0[1] + 0.75 * p1[1]))
    suave_aberta.append(pontos[-1])
    return suave_aberta


def extrair_curvas_nivel(
    grade: GradeElevacaoTerrarium,
    envelope: croqui_pb2.CaixaGeografica,
    *,
    passo_metros: int = 10,
    intervalo_mestra_metros: int = 50,
    espacamento_grade_metros: float = 28.0,
) -> list[croqui_pb2.CurvaNivelCompacta]:
    """
    Extrai isolinhas topográficas suaves (`10m` secundárias e `50m` mestras) via
    *Marching Squares* sobre a malha interpolada *Catmull-Rom* seguida de *Chaikin*.
    """
    sul = envelope.min_latitude_e7 / 10_000_000.0
    norte = envelope.max_latitude_e7 / 10_000_000.0
    oeste = envelope.min_longitude_e7 / 10_000_000.0
    leste = envelope.max_longitude_e7 / 10_000_000.0

    lat_media = 0.5 * (sul + norte)
    dlat = espacamento_grade_metros / 111320.0
    dlon = espacamento_grade_metros / (111320.0 * max(0.05, math.cos(math.radians(lat_media))))

    n_linhas = max(2, int(math.ceil((norte - sul) / dlat)) + 1)
    n_colunas = max(2, int(math.ceil((leste - oeste) / dlon)) + 1)

    lats = [sul + i * ((norte - sul) / (n_linhas - 1)) for i in range(n_linhas)]
    lons = [oeste + j * ((leste - oeste) / (n_colunas - 1)) for j in range(n_colunas)]

    amostras: list[list[float]] = []
    z_min = float("inf")
    z_max = float("-inf")
    for lat in lats:
        linha_z: list[float] = []
        for lon in lons:
            z = grade.amostrar_cota_metros(lat, lon)
            linha_z.append(z)
            if z < z_min:
                z_min = z
            if z > z_max:
                z_max = z
        amostras.append(linha_z)

    primeiro_nivel = int(math.ceil(z_min / passo_metros)) * passo_metros
    ultimo_nivel = int(math.floor(z_max / passo_metros)) * passo_metros
    if primeiro_nivel > ultimo_nivel:
        return []

    curvas: list[croqui_pb2.CurvaNivelCompacta] = []
    for cota in range(primeiro_nivel, ultimo_nivel + 1, passo_metros):
        nivel = float(cota)
        segmentos: list[tuple[tuple[float, float], tuple[float, float]]] = []

        for r in range(n_linhas - 1):
            lat0 = lats[r]
            lat1 = lats[r + 1]
            zr0 = amostras[r]
            zr1 = amostras[r + 1]
            for c in range(n_colunas - 1):
                v_bl = zr0[c]
                v_br = zr0[c + 1]
                v_tr = zr1[c + 1]
                v_tl = zr1[c]

                # Descarte rápido quando toda a célula está estritamente de um lado do nível
                if (v_bl < nivel and v_br < nivel and v_tr < nivel and v_tl < nivel) or (
                    v_bl >= nivel and v_br >= nivel and v_tr >= nivel and v_tl >= nivel
                ):
                    continue

                lon0 = lons[c]
                lon1 = lons[c + 1]
                idx_caso = (
                    (1 if v_bl >= nivel else 0)
                    | (2 if v_br >= nivel else 0)
                    | (4 if v_tr >= nivel else 0)
                    | (8 if v_tl >= nivel else 0)
                )

                p_bl = (lat0, lon0)
                p_br = (lat0, lon1)
                p_tr = (lat1, lon1)
                p_tl = (lat1, lon0)

                b_pt = _interpolar_aresta(v_bl, v_br, nivel, p_bl, p_br)
                r_pt = _interpolar_aresta(v_br, v_tr, nivel, p_br, p_tr)
                t_pt = _interpolar_aresta(v_tl, v_tr, nivel, p_tl, p_tr)
                l_pt = _interpolar_aresta(v_bl, v_tl, nivel, p_bl, p_tl)

                if idx_caso in (1, 14):
                    segmentos.append((l_pt, b_pt))
                elif idx_caso in (2, 13):
                    segmentos.append((b_pt, r_pt))
                elif idx_caso in (3, 12):
                    segmentos.append((l_pt, r_pt))
                elif idx_caso in (4, 11):
                    segmentos.append((t_pt, r_pt))
                elif idx_caso == 5:
                    centro = 0.25 * (v_bl + v_br + v_tr + v_tl)
                    if centro >= nivel:
                        segmentos.append((l_pt, t_pt))
                        segmentos.append((b_pt, r_pt))
                    else:
                        segmentos.append((l_pt, b_pt))
                        segmentos.append((t_pt, r_pt))
                elif idx_caso in (6, 9):
                    segmentos.append((b_pt, t_pt))
                elif idx_caso in (7, 8):
                    segmentos.append((l_pt, t_pt))
                elif idx_caso == 10:
                    centro = 0.25 * (v_bl + v_br + v_tr + v_tl)
                    if centro >= nivel:
                        segmentos.append((l_pt, b_pt))
                        segmentos.append((t_pt, r_pt))
                    else:
                        segmentos.append((l_pt, t_pt))
                        segmentos.append((b_pt, r_pt))

        for polilinha in _costurar_segmentos(segmentos):
            suavizada = _suavizar_chaikin(polilinha)
            pontos_e7: list[tuple[int, int]] = []
            for lat_p, lon_p in suavizada:
                par = (round(lat_p * 10_000_000.0), round(lon_p * 10_000_000.0))
                if not pontos_e7 or pontos_e7[-1] != par:
                    pontos_e7.append(par)
            if len(pontos_e7) >= 2:
                lat0_e7, lon0_e7, deltas = codificar_deltas_e7(pontos_e7)
                curvas.append(
                    croqui_pb2.CurvaNivelCompacta(
                        cota_metros=cota,
                        mestra=(cota % intervalo_mestra_metros == 0),
                        lat_inicial_e7=lat0_e7,
                        lon_inicial_e7=lon0_e7,
                        deltas_lat_lon_e7=deltas,
                    )
                )

    return curvas


def _velocidade_tobler_ms(inclinacao: float, modalidade: int) -> float:
    """Velocidade de caminhada em m/s pela função exponencial de Tobler ajustada à modalidade."""
    if modalidade == croqui_pb2.ModalidadeTrecho.RAPEL:
        return 0.25
    vel_kmh = 6.0 * math.exp(-3.5 * abs(inclinacao + 0.05))
    if modalidade == croqui_pb2.ModalidadeTrecho.TREPA_PEDRA_CABO:
        fator = 0.45
    elif modalidade == croqui_pb2.ModalidadeTrecho.TRILHA_INGREME:
        fator = 0.85
    elif modalidade in (
        croqui_pb2.ModalidadeTrecho.ESTRADA_PAVIMENTADA,
        croqui_pb2.ModalidadeTrecho.ESTRADA_TERRA,
    ):
        fator = 1.05
    else:
        fator = 1.0
    return max(0.15, (vel_kmh * fator) / 3.6)


def calcular_precomputados_trecho_tobler(
    pontos_e7: Sequence[tuple[int, int]],
    *,
    modalidade: int,
    sentido: int,
    amostrador_cota: Callable[[float, float], float] | None = None,
) -> croqui_pb2.PrecomputadosTrecho:
    """Calcula extensão, subida/descida e durações bidirecionais (Tobler) sobre SRTM z=14."""
    if len(pontos_e7) < 2:
        return croqui_pb2.PrecomputadosTrecho()

    cotas_float: list[float] = []
    if amostrador_cota is not None:
        brutas = [
            float(amostrador_cota(lat / 10_000_000.0, lon / 10_000_000.0))
            for lat, lon in pontos_e7
        ]
        # Filtro suave nos vértices internos mantendo cotas exatas nas extremidades
        cotas_float.append(brutas[0])
        for i in range(1, len(brutas) - 1):
            cotas_float.append(0.25 * brutas[i - 1] + 0.5 * brutas[i] + 0.25 * brutas[i + 1])
        cotas_float.append(brutas[-1])
    else:
        cotas_float = [0.0] * len(pontos_e7)

    dist_total = 0.0
    subida_ida = 0.0
    descida_ida = 0.0
    tempo_ida = 0.0
    tempo_volta = 0.0

    for i in range(len(pontos_e7) - 1):
        lat1, lon1 = pontos_e7[i]
        lat2, lon2 = pontos_e7[i + 1]
        d = distancia_haversine_metros(
            lat1 / 10_000_000.0,
            lon1 / 10_000_000.0,
            lat2 / 10_000_000.0,
            lon2 / 10_000_000.0,
        )
        dist_total += d
        dh = cotas_float[i + 1] - cotas_float[i]
        if dh > 0.0:
            subida_ida += dh
        else:
            descida_ida += -dh

        dist_efetiva = max(1.0, d)
        inclinacao_ida = max(-1.5, min(1.5, dh / dist_efetiva))
        tempo_ida += d / _velocidade_tobler_ms(inclinacao_ida, modalidade)
        tempo_volta += d / _velocidade_tobler_ms(-inclinacao_ida, modalidade)

    eh_unidirecional = (
        modalidade == croqui_pb2.ModalidadeTrecho.RAPEL
        or sentido == croqui_pb2.SentidoTrecho.APENAS_ORIGEM_DESTINO
    )

    return croqui_pb2.PrecomputadosTrecho(
        extensao_metros=max(1, round(dist_total)),
        subida_ida_metros=round(subida_ida),
        descida_ida_metros=round(descida_ida),
        duracao_ida_segundos=max(1, round(tempo_ida)),
        duracao_volta_segundos=0 if eh_unidirecional else max(1, round(tempo_volta)),
        cotas_metros=[round(z) for z in cotas_float] if amostrador_cota is not None else [],
    )
