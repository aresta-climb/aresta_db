# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca para extração do grafo rodoviário do OpenStreetMap (Overpass API),
cálculo de caminhos mínimos por Dijkstra invertido e amostragem determinística
em 3 anéis concêntricos para o catálogo offline de distâncias rodoviárias.
"""

from __future__ import annotations

import heapq
import math
import re
import zlib
from collections.abc import Callable
from typing import Any

from aresta_api.proto.generated import croqui_pb2
from aresta_api.sql.generated.python.catalogo_sql import (
    LinhaCatalogoDistanciasEstrada,
    LinhaCatalogoNosEstrada,
)
from geoespacial.cliente_overpass import (
    ESPELHOS_OVERPASS_PADRAO as ESPELHOS_OVERPASS_PADRAO,
)
from geoespacial.cliente_overpass import (
    RAIO_ANEL_3_KM_PADRAO,
    RAIO_ANEL_4_KM_PADRAO,
    calcular_bbox_graus_por_raio,
    construir_query_overpass_malha_viaria,
)
from geoespacial.cliente_overpass import (
    ClienteOverpass as _ClienteOverpassBase,
)
from geoespacial.transporte_http_streaming import (
    ACCEPT_ENCODING_PADRAO,
    USER_AGENT_GEOESPACIAL,
    ErroOperacaoGeoespacialCancelada,
)

RAIO_TERRA_METROS = 6371000.0
RAIO_ANEL_3_KM = RAIO_ANEL_3_KM_PADRAO
RAIO_ANEL_4_KM = RAIO_ANEL_4_KM_PADRAO
DISTANCIA_MAXIMA_ESTRADA_METROS = 300_000.0
VERSAO_ATUAL_MALHA_ESTRADA = 5
ACELERACAO_LATERAL_CURVA_MS2 = 0.60
MEIA_JANELA_CURVATURA_METROS = 120.0

USER_AGENT_OVERPASS = USER_AGENT_GEOESPACIAL
ACCEPT_ENCODING_OVERPASS = ACCEPT_ENCODING_PADRAO

RANK_POR_HIGHWAY: dict[str, int] = {
    "motorway": 1,
    "motorway_link": 1,
    "trunk": 1,
    "trunk_link": 1,
    "primary": 2,
    "primary_link": 2,
    "secondary": 3,
    "secondary_link": 3,
    "tertiary": 4,
    "tertiary_link": 4,
    "unclassified": 5,
    "residential": 5,
    "living_street": 5,
    "road": 5,
    "track": 6,
    "service": 6,
}

VELOCIDADE_PAVIMENTADA_POR_HIGHWAY: dict[str, float] = {
    "motorway": 90.0,
    "motorway_link": 50.0,
    "trunk": 78.0,
    "trunk_link": 45.0,
    "primary": 68.0,
    "primary_link": 42.0,
    "secondary": 55.0,
    "secondary_link": 38.0,
    "tertiary": 42.0,
    "tertiary_link": 32.0,
    "unclassified": 35.0,
    "residential": 22.0,
    "living_street": 16.0,
    "road": 22.0,
    "service": 18.0,
    "track": 15.0,
}

LIMITE_PLACA_URBANA_POR_HIGHWAY: dict[str, float] = {
    "trunk": 60.0,
    "trunk_link": 40.0,
    "primary": 55.0,
    "primary_link": 40.0,
    "secondary": 48.0,
    "secondary_link": 35.0,
    "tertiary": 40.0,
    "tertiary_link": 32.0,
    "unclassified": 35.0,
    "residential": 32.0,
    "living_street": 24.0,
    "road": 32.0,
    "service": 28.0,
}

SUPERFICIES_PAVIMENTADAS: frozenset[str] = frozenset(
    {
        "asphalt",
        "paved",
        "concrete",
        "concrete:plates",
        "concrete:lanes",
        "paving_stones",
        "sett",
        "cobblestone",
    }
)

SUPERFICIES_NAO_PAVIMENTADAS: frozenset[str] = frozenset(
    {
        "unpaved",
        "compacted",
        "gravel",
        "fine_gravel",
        "pebblestone",
        "dirt",
        "earth",
        "ground",
        "mud",
        "sand",
        "grass",
        "woodchips",
    }
)

TRACKTYPES_NAO_PAVIMENTADOS: frozenset[str] = frozenset({"grade2", "grade3", "grade4", "grade5"})

VALORES_LIT_URBANO: frozenset[str] = frozenset({"yes", "true", "24/7", "automatic"})
HIGHWAYS_SEMPRE_URBANAS: frozenset[str] = frozenset(
    {"residential", "living_street", "service", "road"}
)
HIGHWAYS_EXPRESSAS_NAO_URBANAS: frozenset[str] = frozenset({"motorway", "motorway_link"})
PREFIXOS_VIA_URBANA: tuple[str, ...] = (
    "avenida ",
    "av. ",
    "av ",
    "rua ",
    "r. ",
    "alameda ",
    "praça ",
    "praca ",
    "travessa ",
)
JUNCOES_ROTATORIA: frozenset[str] = frozenset({"roundabout", "circular"})

VIAS_PRINCIPAIS_NAO_PAVIMENTADAS: frozenset[str] = frozenset(
    {
        "primary",
        "primary_link",
        "secondary",
        "secondary_link",
        "tertiary",
        "tertiary_link",
    }
)


def _extrair_maxspeed_kmh(tags: dict[str, Any]) -> float | None:
    """Extrai o valor numérico inicial de `maxspeed` (em km/h) quando presente nas tags OSM."""
    maxspeed_bruto = str(tags.get("maxspeed", "")).strip()
    correspondencia = re.match(r"^(\d+(?:\.\d+)?)", maxspeed_bruto)
    return float(correspondencia.group(1)) if correspondencia else None


def eh_via_urbana(tags: dict[str, Any]) -> bool:
    """
    Identifica se um segmento OSM (`way`) se comporta como via urbana semaforizada/de bairro,
    preservando autoestradas (`motorway`/`motorway_link`) e rodovias rurais com `maxspeed <= 60`
    sem iluminação urbana nem nomenclatura de logradouro sem `ref`.
    """
    highway = str(tags.get("highway", "")).strip()
    if highway in HIGHWAYS_EXPRESSAS_NAO_URBANAS:
        return False
    if highway in HIGHWAYS_SEMPRE_URBANAS:
        return True
    maxspeed_num = _extrair_maxspeed_kmh(tags)
    if maxspeed_num is not None and maxspeed_num > 70.0:
        return False
    if str(tags.get("lit", "")).strip().lower() in VALORES_LIT_URBANO:
        return True
    ref_via = str(tags.get("ref", "")).strip()
    nome_via = str(tags.get("name", "")).strip().lower()
    return not ref_via and nome_via.startswith(PREFIXOS_VIA_URBANA)


def calcular_velocidade_sem_transito_kmh(tags: dict[str, Any]) -> float:
    """
    Estima a velocidade média efetiva em fluxo normal (em km/h) de um segmento OSM (`way`)
    combinando `highway`, `surface`, `tracktype`, `lit`, `ref`, `name`, `junction` e `maxspeed`
    para distinguir autoestradas, rodovias intermunicipais, vias urbanas semaforizadas,
    rotatórias e estradas rurais ou de terra.
    """
    highway = str(tags.get("highway", "")).strip()
    if highway == "track":
        return 15.0

    surface = str(tags.get("surface", "")).strip().lower()
    tracktype = str(tags.get("tracktype", "")).strip().lower()
    if surface in SUPERFICIES_NAO_PAVIMENTADAS or tracktype in TRACKTYPES_NAO_PAVIMENTADOS:
        return 24.0 if highway in VIAS_PRINCIPAIS_NAO_PAVIMENTADAS else 18.0

    eh_iluminada = str(tags.get("lit", "")).strip().lower() in VALORES_LIT_URBANO
    eh_rotatoria = str(tags.get("junction", "")).strip().lower() in JUNCOES_ROTATORIA

    if highway == "unclassified" and surface not in SUPERFICIES_PAVIMENTADAS and not eh_iluminada:
        return 22.0

    maxspeed_num = _extrair_maxspeed_kmh(tags)
    teto_classe = VELOCIDADE_PAVIMENTADA_POR_HIGHWAY.get(highway, 35.0)

    if eh_via_urbana(tags):
        limite_placa = (
            min(60.0, maxspeed_num)
            if maxspeed_num is not None
            else LIMITE_PLACA_URBANA_POR_HIGHWAY.get(highway, 40.0)
        )
        vel = max(15.0, min(teto_classe, round(limite_placa * 0.58, 1)))
    elif maxspeed_num is not None:
        vel = max(15.0, min(98.0, round(maxspeed_num, 1)))
    else:
        vel = teto_classe

    if eh_rotatoria:
        vel = min(vel, 25.0)
    return vel


def _calcular_angulo_deflexao_rad(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
) -> float:
    """Calcula o ângulo de deflexão (em radianos, 0 a pi) no vértice interno `p1`."""
    cos_lat = math.cos(math.radians(p1[0]))
    ax = (p1[1] - p0[1]) * cos_lat
    ay = p1[0] - p0[0]
    bx = (p2[1] - p1[1]) * cos_lat
    by = p2[0] - p1[0]
    denom = math.hypot(ax, ay) * math.hypot(bx, by)
    if denom == 0.0:
        return 0.0
    cos_angulo = max(-1.0, min(1.0, (ax * bx + ay * by) / denom))
    return math.acos(cos_angulo)


def _calcular_raios_curvatura_segmentos(
    coords_way: list[tuple[float, float]],
    dists_segmentos: list[float],
) -> list[float]:
    """
    Estima o raio de curvatura local (em metros) de cada segmento de um `way` usando
    uma janela deslizante de `±MEIA_JANELA_CURVATURA_METROS` sobre as somas prefixadas
    de distância e ângulo de deflexão (`R = delta_s / delta_theta`).
    """
    n_segs = len(dists_segmentos)
    if n_segs < 2:
        return [math.inf] * n_segs

    n_nos = len(coords_way)
    pos_vertice = [0.0] * n_nos
    for i, dist in enumerate(dists_segmentos):
        pos_vertice[i + 1] = pos_vertice[i] + dist

    pref_ang = [0.0] * (n_nos + 1)
    for k in range(1, n_nos - 1):
        deflexao = _calcular_angulo_deflexao_rad(
            coords_way[k - 1], coords_way[k], coords_way[k + 1]
        )
        pref_ang[k + 1] = pref_ang[k] + deflexao
    pref_ang[n_nos] = pref_ang[n_nos - 1]

    comprimento_total = pos_vertice[-1]
    raios: list[float] = []
    esq = 0
    dir_idx = 0

    for i in range(n_segs):
        centro = 0.5 * (pos_vertice[i] + pos_vertice[i + 1])
        inicio_m = centro - MEIA_JANELA_CURVATURA_METROS
        fim_m = centro + MEIA_JANELA_CURVATURA_METROS
        while esq < n_nos and pos_vertice[esq] < inicio_m:
            esq += 1
        while dir_idx < n_nos and pos_vertice[dir_idx] < fim_m:
            dir_idx += 1
        angulo_total = pref_ang[dir_idx] - pref_ang[esq] if dir_idx > esq else 0.0
        if angulo_total <= 1e-4:
            raios.append(math.inf)
        else:
            arco_m = min(comprimento_total, fim_m) - max(0.0, inicio_m)
            raios.append(arco_m / angulo_total)
    return raios


def calcular_distancia_haversine_metros(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    """Calcula a distância geodésica em metros entre dois pares (lat, lon) em graus."""
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    rad_lat1 = math.radians(lat1)
    rad_lat2 = math.radians(lat2)

    seno_lat = math.sin(d_lat / 2.0)
    seno_lon = math.sin(d_lon / 2.0)
    a = seno_lat * seno_lat + math.cos(rad_lat1) * math.cos(rad_lat2) * seno_lon * seno_lon
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return RAIO_TERRA_METROS * c


def _calcular_bbox_graus(latitude: float, longitude: float, raio_km: float) -> str:
    """Converte um raio em quilômetros para uma Bounding Box Overpass `sul,oeste,norte,leste`."""
    return calcular_bbox_graus_por_raio(latitude, longitude, raio_km)


def construir_query_overpass(latitude: float, longitude: float) -> str:
    """Delega para o construtor compartilhado de query Overpass QL em 3 anéis."""
    return construir_query_overpass_malha_viaria(latitude, longitude)


class ErroMalhaEstradaCancelada(ErroOperacaoGeoespacialCancelada):
    """Exceção levantada quando a geração da malha rodoviária é cancelada pelo usuário."""


def _notificar_progresso(
    ao_progresso: Callable[[str, int], None] | None,
    verificador_cancelamento: Callable[[], bool] | None,
    mensagem: str,
    percentual: int,
) -> None:
    """Verifica cancelamento cooperativo e emite notificação de progresso caso configurada."""
    if verificador_cancelamento is not None and verificador_cancelamento():
        raise ErroMalhaEstradaCancelada("Geração da malha rodoviária cancelada pelo usuário.")
    if ao_progresso is not None:
        ao_progresso(mensagem, percentual)


class ClienteOverpass(_ClienteOverpassBase):
    """Cliente Overpass regional delegando transporte em streaming ao módulo compartilhado."""

    def consultar_malha(
        self,
        latitude: float,
        longitude: float,
        *,
        ao_progresso: Callable[[str, int], None] | None = None,
        verificador_cancelamento: Callable[[], bool] | None = None,
    ) -> list[dict[str, Any]]:
        """Executa a query Overpass para (latitude, longitude) convertendo cancelamento."""
        try:
            return super().consultar_malha(
                latitude,
                longitude,
                ao_progresso=ao_progresso,
                verificador_cancelamento=verificador_cancelamento,
            )
        except ErroOperacaoGeoespacialCancelada as erro:
            raise ErroMalhaEstradaCancelada(str(erro)) from erro


def prioridade_intrinseca_no(
    no_osm_id: int,
    rank_rodovia: int,
    grau_cruzamento: int,
) -> tuple[int, int, int]:
    """
    Calcula a tupla de prioridade intrínseca determinística de um nó rodoviário:
    (rank_rodovia, -grau_cruzamento, crc32(no_osm_id)).
    """
    hash_id = zlib.crc32(str(no_osm_id).encode("utf-8"))
    return (rank_rodovia, -grau_cruzamento, hash_id)


def _extrair_grafo_maior_componente(
    elementos: list[dict[str, Any]],
) -> tuple[
    dict[int, tuple[float, float]],
    dict[int, dict[int, tuple[float, float]]],
    dict[int, int],
]:
    """
    Constrói o grafo não-direcionado a partir dos elementos JSON da Overpass API
    e filtra apenas os nós pertencentes ao maior componente conexo.
    Cada aresta armazena `(tempo_segundos, distancia_metros)`.
    """
    coordenadas: dict[int, tuple[float, float]] = {}
    for elem in elementos:
        if elem.get("type") == "node" and "lat" in elem and "lon" in elem:
            coordenadas[int(elem["id"])] = (float(elem["lat"]), float(elem["lon"]))
        elif elem.get("type") == "way" and "geometry" in elem:
            for nid_raw, pt in zip(elem.get("nodes", []), elem["geometry"]):
                coordenadas[int(nid_raw)] = (float(pt["lat"]), float(pt["lon"]))

    adjacencia: dict[int, dict[int, tuple[float, float]]] = {}
    melhor_rank: dict[int, int] = {}
    nos_urbanos: set[int] = set()

    for elem in elementos:
        if elem.get("type") != "way":
            continue
        tags = elem.get("tags") or {}
        highway = str(tags.get("highway", ""))
        rank = RANK_POR_HIGHWAY.get(highway)
        if rank is None:
            continue

        nos_way = [int(nid) for nid in elem.get("nodes", []) if int(nid) in coordenadas]
        if len(nos_way) < 2:
            continue

        vel_kmh = calcular_velocidade_sem_transito_kmh(tags)
        if eh_via_urbana(tags):
            nos_urbanos.update(nos_way)

        for nid in nos_way:
            rank_ant = melhor_rank.get(nid)
            if rank_ant is None or rank < rank_ant:
                melhor_rank[nid] = rank

        coords_way = [coordenadas[nid] for nid in nos_way]
        dists_way = [
            calcular_distancia_haversine_metros(
                coords_way[i][0],
                coords_way[i][1],
                coords_way[i + 1][0],
                coords_way[i + 1][1],
            )
            for i in range(len(nos_way) - 1)
        ]
        raios_way = _calcular_raios_curvatura_segmentos(coords_way, dists_way)

        for i in range(len(nos_way) - 1):
            u = nos_way[i]
            v = nos_way[i + 1]
            dist = dists_way[i]
            raio_curva = raios_way[i]
            vel_seg_kmh = vel_kmh
            if math.isfinite(raio_curva):
                vel_curva_kmh = math.sqrt(ACELERACAO_LATERAL_CURVA_MS2 * raio_curva) * 3.6
                vel_seg_kmh = max(15.0, min(vel_kmh, vel_curva_kmh))
            tempo_seg = dist / (vel_seg_kmh / 3.6)
            for orig, dest in ((u, v), (v, u)):
                anterior = adjacencia.setdefault(orig, {}).get(dest)
                if anterior is None or tempo_seg < anterior[0]:
                    adjacencia[orig][dest] = (tempo_seg, dist)

    # Penalidade simétrica de cruzamento apenas em nós urbanos com 3+ conexões (semáforos/esquinas)
    atraso_meia_intersecao: dict[int, float] = {
        nid: 2.0
        for nid, vizinhos in adjacencia.items()
        if nid in nos_urbanos and len(vizinhos) >= 3
    }
    if atraso_meia_intersecao:
        for u, vizinhos_u in adjacencia.items():
            atraso_u = atraso_meia_intersecao.get(u, 0.0)
            for v, (tempo_base, dist_uv) in list(vizinhos_u.items()):
                acrescimo = atraso_u + atraso_meia_intersecao.get(v, 0.0)
                if acrescimo > 0.0:
                    vizinhos_u[v] = (tempo_base + acrescimo, dist_uv)

    visitados: set[int] = set()
    maior_componente: set[int] = set()

    for no_inicial in sorted(adjacencia):
        if no_inicial in visitados:
            continue
        pilha = [no_inicial]
        componente_atual: set[int] = set()
        while pilha:
            atual = pilha.pop()
            if atual in componente_atual:
                continue
            componente_atual.add(atual)
            visitados.add(atual)
            for vizinho in adjacencia[atual]:
                if vizinho not in componente_atual:
                    pilha.append(vizinho)

        if len(componente_atual) > len(maior_componente):
            maior_componente = componente_atual

    coords_filtradas = {nid: coordenadas[nid] for nid in maior_componente}
    adj_filtrada = {nid: adjacencia[nid] for nid in maior_componente}
    rank_filtrado = {nid: melhor_rank[nid] for nid in maior_componente}
    return coords_filtradas, adj_filtrada, rank_filtrado


def gerar_malha_estrada_croqui(
    croqui_uid: str,
    latitude_e7: int,
    longitude_e7: int,
    cliente: ClienteOverpass,
    *,
    ao_progresso: Callable[[str, int], None] | None = None,
    verificador_cancelamento: Callable[[], bool] | None = None,
) -> tuple[list[LinhaCatalogoNosEstrada], list[LinhaCatalogoDistanciasEstrada]]:
    """
    Calcula os nós rodoviários amostrados nos 3 anéis concêntricos e suas distâncias
    por estrada até o estacionamento do pico (`croqui_uid`), marcando os portais de borda.
    """
    if latitude_e7 == 0 and longitude_e7 == 0:
        return [], []

    lat_pico = latitude_e7 / 1e7
    lon_pico = longitude_e7 / 1e7

    _notificar_progresso(
        ao_progresso,
        verificador_cancelamento,
        "Consultando malha viária no OpenStreetMap (Overpass API)...",
        15,
    )
    elementos = cliente.consultar_malha(
        lat_pico,
        lon_pico,
        ao_progresso=ao_progresso,
        verificador_cancelamento=verificador_cancelamento,
    )

    _notificar_progresso(
        ao_progresso,
        verificador_cancelamento,
        f"Construindo grafo viário e filtrando componente principal ({len(elementos)} elementos)...",
        45,
    )
    coordenadas, adjacencia, rank_rodovia = _extrair_grafo_maior_componente(elementos)
    if not coordenadas:
        return [], []

    # 1. Encontra o nó do maior componente conexo mais próximo ao estacionamento (no_pico)
    no_pico = min(
        coordenadas,
        key=lambda nid: (
            calcular_distancia_haversine_metros(
                lat_pico, lon_pico, coordenadas[nid][0], coordenadas[nid][1]
            ),
            nid,
        ),
    )

    _notificar_progresso(
        ao_progresso,
        verificador_cancelamento,
        f"Calculando caminhos mínimos por estrada (Dijkstra em {len(coordenadas)} nós)...",
        65,
    )

    # 2. Executa Dijkstra invertido a partir de no_pico otimizando pelo menor tempo de viagem
    tempos_estrada: dict[int, float] = {no_pico: 0.0}
    distancias_estrada: dict[int, float] = {no_pico: 0.0}
    fila: list[tuple[float, float, int]] = [(0.0, 0.0, no_pico)]

    while fila:
        tempo_atual, dist_atual, u = heapq.heappop(fila)
        if tempo_atual > tempos_estrada[u]:
            continue
        for v, (tempo_aresta, dist_aresta) in adjacencia[u].items():
            novo_tempo = tempo_atual + tempo_aresta
            nova_dist = dist_atual + dist_aresta
            tempo_ant = tempos_estrada.get(v)
            if tempo_ant is None or novo_tempo < tempo_ant:
                tempos_estrada[v] = novo_tempo
                distancias_estrada[v] = nova_dist
                heapq.heappush(fila, (novo_tempo, nova_dist, v))

    _notificar_progresso(
        ao_progresso,
        verificador_cancelamento,
        "Amostrando células nos 4 anéis e identificando portais de borda...",
        85,
    )

    # 3. Amostragem determinística por quadrante inteiro nos 4 anéis concêntricos ancorados em (0°, 0°)
    # Chave da célula: (anel, ix, iy) -> (prioridade_tupla, no_osm_id, anel, dist_reta_km)
    vencedores_intrinsecos_celula: dict[
        tuple[int, int, int], tuple[tuple[int, int, int], int, int, float]
    ] = {}
    celulas_ativadas: set[tuple[int, int, int]] = set()
    configuracoes_aneis: tuple[tuple[int, float, int], ...] = (
        (1, 0.02, 6),
        (2, 0.06, 4),
        (3, 0.18, 3),
        (4, 0.36, 2),
    )

    for nid in distancias_estrada:
        lat_no, lon_no = coordenadas[nid]
        dist_reta_km = (
            calcular_distancia_haversine_metros(lat_pico, lon_pico, lat_no, lon_no) / 1000.0
        )
        rank = rank_rodovia[nid]
        limite_rank_grau = 2 if rank <= 2 else (3 if rank == 3 else (4 if rank == 4 else 6))
        grau_estavel = sum(1 for viz in adjacencia[nid] if rank_rodovia[viz] <= limite_rank_grau)
        prio = prioridade_intrinseca_no(nid, rank, grau_estavel)

        for anel_cfg, passo_cfg, rank_max_cfg in configuracoes_aneis:
            if rank > rank_max_cfg:
                continue
            chave_cfg = (
                anel_cfg,
                math.floor(lat_no / passo_cfg),
                math.floor(lon_no / passo_cfg),
            )
            atual_celula = vencedores_intrinsecos_celula.get(chave_cfg)
            if atual_celula is None or prio < atual_celula[0]:
                vencedores_intrinsecos_celula[chave_cfg] = (
                    prio,
                    nid,
                    anel_cfg,
                    dist_reta_km,
                )

        if nid != no_pico and distancias_estrada[nid] > DISTANCIA_MAXIMA_ESTRADA_METROS:
            continue

        if dist_reta_km <= 15.0:
            anel = 1
            passo = 0.02
            rank_max = 6
        elif dist_reta_km <= 60.0:
            anel = 2
            passo = 0.06
            rank_max = 4
        elif dist_reta_km <= RAIO_ANEL_3_KM:
            anel = 3
            passo = 0.18
            rank_max = 3
        elif dist_reta_km <= RAIO_ANEL_4_KM:
            anel = 4
            passo = 0.36
            rank_max = 2
        else:
            continue

        if rank <= rank_max:
            celulas_ativadas.add((anel, math.floor(lat_no / passo), math.floor(lon_no / passo)))

    ids_selecionados: set[int] = {no_pico}
    metadados_selecionados: dict[int, tuple[int, float]] = {}
    for chave_celula in sorted(celulas_ativadas):
        _, nid, anel, dist_reta_km = vencedores_intrinsecos_celula[chave_celula]
        ids_selecionados.add(nid)
        metadados_selecionados[nid] = (anel, dist_reta_km)

    # 4. Identifica até 8 portais de borda nos octantes direcionais do anel mais externo
    candidatos_borda = [nid for nid in ids_selecionados if nid != no_pico]
    portais_borda: set[int] = set()
    if candidatos_borda:
        anel_maximo = max(metadados_selecionados[nid][0] for nid in candidatos_borda)
        melhor_por_octante: dict[int, tuple[tuple[int, float, int], int]] = {}
        for nid in candidatos_borda:
            anel, dist_reta_km = metadados_selecionados[nid]
            if anel != anel_maximo:
                continue
            lat_no, lon_no = coordenadas[nid]
            angulo = (
                math.degrees(math.atan2(lon_no - lon_pico, lat_no - lat_pico)) + 360.0 + 22.5
            ) % 360.0
            octante = int(angulo // 45.0)
            rank = rank_rodovia[nid]
            hash_id = zlib.crc32(str(nid).encode("utf-8"))
            # Prefere melhor rank rodoviário (menor rank), depois maior distância radial na borda
            chave_portal = (-rank, round(dist_reta_km, 3), -hash_id)
            atual_octante = melhor_por_octante.get(octante)
            if atual_octante is None or chave_portal > atual_octante[0]:
                melhor_por_octante[octante] = (chave_portal, nid)

        portais_borda = {nid for _, nid in melhor_por_octante.values()}

    # 5. Formata as linhas ordenadas por no_osm_id
    nos_saida: list[LinhaCatalogoNosEstrada] = []
    distancias_saida: list[LinhaCatalogoDistanciasEstrada] = []

    for nid in sorted(ids_selecionados):
        lat_no, lon_no = coordenadas[nid]
        nos_saida.append(
            {
                "no_osm_id": nid,
                "latitude_e7": int(round(lat_no * 1e7)),
                "longitude_e7": int(round(lon_no * 1e7)),
            }
        )
        dist_m = 0 if nid == no_pico else int(round(distancias_estrada[nid]))
        duracao_min = (
            0 if nid == no_pico or dist_m == 0 else max(1, int(round(tempos_estrada[nid] / 60.0)))
        )
        distancias_saida.append(
            {
                "croqui_uid": croqui_uid,
                "no_osm_id": nid,
                "distancia_metros": dist_m,
                "na_borda": 1 if nid in portais_borda else 0,
                "duracao_minutos": duracao_min,
            }
        )

    _notificar_progresso(
        ao_progresso,
        verificador_cancelamento,
        f"Concluído! {len(nos_saida)} pontos rodoviários gerados.",
        100,
    )
    return nos_saida, distancias_saida


def obter_versao_malha_estrada_croqui(croqui: Any) -> int:
    """Retorna a versão do algoritmo gravada em `croqui.malha_estrada.conteudo` (0 quando ausente)."""
    if isinstance(croqui, dict):
        malha_raw = croqui.get("malha_estrada")
        if not isinstance(malha_raw, dict):
            return 0
        conteudo_dict = malha_raw.get("conteudo")
        malha_dict = conteudo_dict if isinstance(conteudo_dict, dict) else malha_raw
        return int(malha_dict.get("versao", 0) or 0)
    return int(croqui.malha_estrada.conteudo.versao or 0)


def malha_estrada_croqui_sincronizada(croqui: Any) -> bool:
    """
    Verifica se a mensagem Croqui (ou dict compilado equivalente) possui `localizacao` válida
    e `malha_estrada.conteudo` não-vazia sincronizada com a coordenada atual do croqui
    e com `duracao_minutos > 0` em todos os nós com `distancia_metros > 0` (independentemente da versão).
    """
    if isinstance(croqui, dict):
        loc_dict = croqui.get("localizacao")
        malha_raw = croqui.get("malha_estrada")
        if not isinstance(loc_dict, dict) or not isinstance(malha_raw, dict):
            return False
        conteudo_dict = malha_raw.get("conteudo")
        malha_dict = conteudo_dict if isinstance(conteudo_dict, dict) else malha_raw
        lat_loc = int(loc_dict.get("latitude", 0) or 0)
        lon_loc = int(loc_dict.get("longitude", 0) or 0)
        if lat_loc == 0 and lon_loc == 0:
            return False
        nos_dict = malha_dict.get("nos")
        if not isinstance(nos_dict, list) or len(nos_dict) == 0:
            return False
        lat_ref = int(malha_dict.get("latitude_referencia_e7", 0) or 0)
        lon_ref = int(malha_dict.get("longitude_referencia_e7", 0) or 0)
        if lat_ref != lat_loc or lon_ref != lon_loc:
            return False
        return all(
            isinstance(n, dict)
            and (
                int(n.get("distancia_metros", 0) or 0) <= 0
                or int(n.get("duracao_minutos", 0) or 0) > 0
            )
            for n in nos_dict
        )

    loc = croqui.localizacao
    malha = croqui.malha_estrada.conteudo
    lat_loc = int(loc.latitude or 0)
    lon_loc = int(loc.longitude or 0)
    if lat_loc == 0 and lon_loc == 0:
        return False
    if not malha.nos:
        return False
    if (
        int(malha.latitude_referencia_e7 or 0) != lat_loc
        or int(malha.longitude_referencia_e7 or 0) != lon_loc
    ):
        return False
    return all(
        int(n.distancia_metros or 0) <= 0 or int(n.duracao_minutos or 0) > 0 for n in malha.nos
    )


def malha_estrada_croqui_atualizada(croqui: Any) -> bool:
    """
    Verifica se `croqui` possui malha rodoviária sincronizada com a localização atual
    e gerada na versão mais recente (`versao >= VERSAO_ATUAL_MALHA_ESTRADA`).
    """
    return (
        malha_estrada_croqui_sincronizada(croqui)
        and obter_versao_malha_estrada_croqui(croqui) >= VERSAO_ATUAL_MALHA_ESTRADA
    )


def construir_malha_estrada_proto(
    latitude_e7: int,
    longitude_e7: int,
    cliente: ClienteOverpass,
    *,
    ao_progresso: Callable[[str, int], None] | None = None,
    verificador_cancelamento: Callable[[], bool] | None = None,
) -> croqui_pb2.MalhaEstrada:
    """
    Consulta a malha rodoviária para `(latitude_e7, longitude_e7)` e retorna a mensagem
    `MalhaEstrada` populada com a coordenada de referência, versão atual e nós ordenados.
    """
    malha_msg = croqui_pb2.MalhaEstrada(
        latitude_referencia_e7=latitude_e7,
        longitude_referencia_e7=longitude_e7,
        versao=VERSAO_ATUAL_MALHA_ESTRADA,
    )
    nos_osm, dists_osm = gerar_malha_estrada_croqui(
        "croqui",
        latitude_e7,
        longitude_e7,
        cliente,
        ao_progresso=ao_progresso,
        verificador_cancelamento=verificador_cancelamento,
    )
    mapa_dist = {d["no_osm_id"]: d for d in dists_osm}
    for no_osm in nos_osm:
        nid = no_osm["no_osm_id"]
        dist_info = mapa_dist[nid]
        item = malha_msg.nos.add()
        item.no_osm_id = nid
        item.latitude_e7 = no_osm["latitude_e7"]
        item.longitude_e7 = no_osm["longitude_e7"]
        item.distancia_metros = dist_info["distancia_metros"]
        item.na_borda = bool(dist_info.get("na_borda", 0))
        item.duracao_minutos = int(dist_info.get("duracao_minutos", 0))
    return malha_msg


def extrair_linhas_malha_de_croqui_proto(
    croqui_uid: str,
    croqui: Any,
) -> tuple[list[LinhaCatalogoNosEstrada], list[LinhaCatalogoDistanciasEstrada]]:
    """
    Extrai de forma 100% offline as linhas de `catalogo_nos_estrada` e
    `catalogo_distancias_estrada` a partir de `croqui.malha_estrada.conteudo`, desde que
    a malha esteja sincronizada com a localização atual do croqui.
    """
    if not malha_estrada_croqui_sincronizada(croqui):
        return [], []

    nos_saida: list[LinhaCatalogoNosEstrada] = []
    distancias_saida: list[LinhaCatalogoDistanciasEstrada] = []
    nos_ordenados = sorted(croqui.malha_estrada.conteudo.nos, key=lambda n: int(n.no_osm_id))
    for no in nos_ordenados:
        nid = int(no.no_osm_id)
        nos_saida.append(
            {
                "no_osm_id": nid,
                "latitude_e7": int(no.latitude_e7),
                "longitude_e7": int(no.longitude_e7),
            }
        )
        distancias_saida.append(
            {
                "croqui_uid": croqui_uid,
                "no_osm_id": nid,
                "distancia_metros": int(no.distancia_metros),
                "na_borda": 1 if no.na_borda else 0,
                "duracao_minutos": int(no.duracao_minutos),
            }
        )
    return nos_saida, distancias_saida
