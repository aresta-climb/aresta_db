# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Extração local de contexto vetorial OpenStreetMap (hidrografia, rocha/mata e vias) em deltas E7."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

from aresta_api.proto.generated import croqui_pb2
from geoespacial.cliente_overpass import ClienteOverpass

_HIGHWAYS_PAVIMENTADAS = frozenset(
    {
        "motorway",
        "motorway_link",
        "trunk",
        "trunk_link",
        "primary",
        "primary_link",
        "secondary",
        "secondary_link",
        "tertiary",
        "tertiary_link",
        "residential",
        "living_street",
    }
)

_HIGHWAYS_TERRA = frozenset({"unclassified", "service", "track", "road"})
_HIGHWAYS_TRILHA = frozenset({"path", "footway", "steps", "bridleway", "cycleway"})
_SUPERFICIES_TERRA = frozenset(
    {"unpaved", "dirt", "earth", "ground", "gravel", "compacted", "sand", "mud"}
)


def codificar_deltas_e7(pontos_e7: Sequence[tuple[int, int]]) -> tuple[int, int, list[int]]:
    """Converte uma sequência `[(lat_e7, lon_e7), ...]` em `(lat0, lon0, [dlat1, dlon1, ...])`."""
    if not pontos_e7:
        raise ValueError("A sequência para codificação em deltas E7 deve ter ao menos 1 ponto.")
    lat_ant, lon_ant = pontos_e7[0]
    deltas: list[int] = []
    for lat, lon in pontos_e7[1:]:
        deltas.append(int(lat - lat_ant))
        deltas.append(int(lon - lon_ant))
        lat_ant, lon_ant = lat, lon
    return int(pontos_e7[0][0]), int(pontos_e7[0][1]), deltas


def decodificar_deltas_e7(
    lat_inicial_e7: int,
    lon_inicial_e7: int,
    deltas: Sequence[int],
) -> list[tuple[int, int]]:
    """Reconstrói a polilinha `[(lat_e7, lon_e7), ...]` a partir dos deltas intercalados."""
    pontos: list[tuple[int, int]] = [(int(lat_inicial_e7), int(lon_inicial_e7))]
    lat_atual = int(lat_inicial_e7)
    lon_atual = int(lon_inicial_e7)
    for i in range(0, len(deltas) - 1, 2):
        lat_atual += int(deltas[i])
        lon_atual += int(deltas[i + 1])
        pontos.append((lat_atual, lon_atual))
    return pontos


def calcular_envelope_pico_e7(
    pontos_e7: Sequence[tuple[int, int]],
    margem_metros: float = 1800.0,
) -> croqui_pb2.CaixaGeografica:
    """Calcula a caixa delimitadora geográfica dos pontos do pico expandida por `margem_metros`."""
    if not pontos_e7:
        raise ValueError("Pelo menos um ponto geográfico é necessário para calcular o envelope.")

    min_lat = min(p[0] for p in pontos_e7)
    max_lat = max(p[0] for p in pontos_e7)
    min_lon = min(p[1] for p in pontos_e7)
    max_lon = max(p[1] for p in pontos_e7)

    lat_media_graus = ((min_lat + max_lat) * 0.5) / 10_000_000.0
    delta_lat_e7 = round((margem_metros / 111320.0) * 10_000_000.0)
    fator_lon = max(0.05, math.cos(math.radians(lat_media_graus)))
    delta_lon_e7 = round((margem_metros / (111320.0 * fator_lon)) * 10_000_000.0)

    return croqui_pb2.CaixaGeografica(
        min_latitude_e7=min_lat - delta_lat_e7,
        min_longitude_e7=min_lon - delta_lon_e7,
        max_latitude_e7=max_lat + delta_lat_e7,
        max_longitude_e7=max_lon + delta_lon_e7,
    )


def construir_query_contexto_osm(envelope: croqui_pb2.CaixaGeografica) -> str:
    """Gera a query Overpass QL para feições vetoriais locais dentro do `envelope`."""
    sul = envelope.min_latitude_e7 / 10_000_000.0
    oeste = envelope.min_longitude_e7 / 10_000_000.0
    norte = envelope.max_latitude_e7 / 10_000_000.0
    leste = envelope.max_longitude_e7 / 10_000_000.0
    bbox = f"{sul:.5f},{oeste:.5f},{norte:.5f},{leste:.5f}"
    return (
        "[out:json][timeout:60];\n"
        "(\n"
        f'  way["waterway"]({bbox});\n'
        f'  way["natural"~"^(water|cliff|bare_rock|rock|scree|wood|scrub)$"]({bbox});\n'
        f'  way["landuse"~"^(forest|reservoir|basin)$"]({bbox});\n'
        f'  way["leisure"~"^(nature_reserve|park)$"]({bbox});\n'
        f'  way["boundary"~"^(protected_area|national_park)$"]({bbox});\n'
        f'  way["highway"]({bbox});\n'
        ");\n"
        "out geom qt;\n"
    )


def _classificar_poligono(tags: dict[str, Any]) -> int | None:
    natural = str(tags.get("natural", "")).strip().lower()
    landuse = str(tags.get("landuse", "")).strip().lower()
    leisure = str(tags.get("leisure", "")).strip().lower()
    boundary = str(tags.get("boundary", "")).strip().lower()

    if natural == "water" or landuse in ("reservoir", "basin"):
        return int(croqui_pb2.CategoriaFeicaoOsm.AGUA)
    if natural in ("bare_rock", "rock", "scree"):
        return int(croqui_pb2.CategoriaFeicaoOsm.ROCHA_FALECIA)
    if natural in ("wood", "scrub") or landuse == "forest":
        return int(croqui_pb2.CategoriaFeicaoOsm.MATA_VEGETACAO)
    if leisure in ("nature_reserve", "park") or boundary in ("protected_area", "national_park"):
        return int(croqui_pb2.CategoriaFeicaoOsm.LIMITE_PARQUE)
    return None


def _classificar_linear(tags: dict[str, Any]) -> int | None:
    if tags.get("waterway"):
        return int(croqui_pb2.CategoriaFeicaoOsm.HIDROGRAFIA)
    natural = str(tags.get("natural", "")).strip().lower()
    if natural in ("cliff", "bare_rock", "rock"):
        return int(croqui_pb2.CategoriaFeicaoOsm.ROCHA_FALECIA)
    highway = str(tags.get("highway", "")).strip().lower()
    surface = str(tags.get("surface", "")).strip().lower()
    if highway in _HIGHWAYS_TRILHA:
        return int(croqui_pb2.CategoriaFeicaoOsm.CAMINHO_TRILHA)
    if highway in _HIGHWAYS_PAVIMENTADAS:
        if surface in _SUPERFICIES_TERRA:
            return int(croqui_pb2.CategoriaFeicaoOsm.VIA_TERRA)
        return int(croqui_pb2.CategoriaFeicaoOsm.VIA_PAVIMENTADA)
    if highway in _HIGHWAYS_TERRA:
        return int(croqui_pb2.CategoriaFeicaoOsm.VIA_TERRA)
    return None


def extrair_contexto_osm_para_base(
    elementos: Sequence[dict[str, Any]],
) -> tuple[list[croqui_pb2.FeicaoLinearCompacta], list[croqui_pb2.PoligonoCompacto]]:
    """Converte elementos `way` do Overpass em listas compactadas por deltas `E7`."""
    lineares: list[croqui_pb2.FeicaoLinearCompacta] = []
    poligonos: list[croqui_pb2.PoligonoCompacto] = []

    for elem in elementos:
        if elem.get("type") != "way":
            continue
        geom = elem.get("geometry")
        if not isinstance(geom, list) or len(geom) < 2:
            continue

        pontos: list[tuple[int, int]] = []
        for pt in geom:
            lat_e7 = round(float(pt["lat"]) * 10_000_000.0)
            lon_e7 = round(float(pt["lon"]) * 10_000_000.0)
            if not pontos or pontos[-1] != (lat_e7, lon_e7):
                pontos.append((lat_e7, lon_e7))
        if len(pontos) < 2:
            continue

        tags = elem.get("tags") or {}
        nome = str(tags.get("name") or "").strip()
        eh_anel_fechado = len(pontos) >= 4 and pontos[0] == pontos[-1]

        if eh_anel_fechado:
            cat_pol = _classificar_poligono(tags)
            if cat_pol is not None:
                lat0, lon0, deltas = codificar_deltas_e7(pontos)
                poligonos.append(
                    croqui_pb2.PoligonoCompacto(
                        categoria=cat_pol,  # type: ignore[arg-type]
                        nome=nome,
                        lat_inicial_e7=lat0,
                        lon_inicial_e7=lon0,
                        deltas_lat_lon_e7=deltas,
                    )
                )
                continue

        cat_lin = _classificar_linear(tags)
        if cat_lin is not None:
            lat0, lon0, deltas = codificar_deltas_e7(pontos)
            lineares.append(
                croqui_pb2.FeicaoLinearCompacta(
                    categoria=cat_lin,  # type: ignore[arg-type]
                    nome=nome,
                    lat_inicial_e7=lat0,
                    lon_inicial_e7=lon0,
                    deltas_lat_lon_e7=deltas,
                )
            )

    return lineares, poligonos


def sincronizar_contexto_osm_pico(
    envelope: croqui_pb2.CaixaGeografica,
    cliente: ClienteOverpass,
    *,
    ao_progresso: Callable[[str, int], None] | None = None,
    verificador_cancelamento: Callable[[], bool] | None = None,
) -> tuple[list[croqui_pb2.FeicaoLinearCompacta], list[croqui_pb2.PoligonoCompacto]]:
    """Consulta a Overpass API no `envelope` e retorna feições lineares e polígonos compactados."""
    query = construir_query_contexto_osm(envelope)
    elementos = cliente.executar_query_ql(
        query,
        ao_progresso=ao_progresso,
        verificador_cancelamento=verificador_cancelamento,
        rotulo_operacao="feições locais OSM",
        pct_inicio=5,
        pct_fim=45,
    )
    return extrair_contexto_osm_para_base(elementos)
