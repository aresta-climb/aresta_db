# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para geoespacial/extrator_contexto_osm.py."""

from __future__ import annotations

import pytest

from aresta_api.proto.generated import croqui_pb2
from geoespacial.cliente_overpass_fake import ClienteOverpassFake
from geoespacial.extrator_contexto_osm import (
    calcular_envelope_pico_e7,
    codificar_deltas_e7,
    construir_query_contexto_osm,
    decodificar_deltas_e7,
    extrair_contexto_osm_para_base,
    sincronizar_contexto_osm_pico,
)


def test_codificacao_e_decodificacao_simetrica_deltas_e7() -> None:
    """Garante round-trip exato sem perda em deltas sint32 E7 e validação de entrada vazia."""
    pontos = [(-200680000, -443160000), (-200679500, -443158800), (-200650000, -443150000)]
    lat0, lon0, deltas = codificar_deltas_e7(pontos)
    assert (lat0, lon0) == (-200680000, -443160000)
    assert deltas == [500, 1200, 29500, 8800]
    assert decodificar_deltas_e7(lat0, lon0, deltas) == pontos

    with pytest.raises(ValueError, match="ponto"):
        codificar_deltas_e7([])


def test_envelope_expandido_1800m_e_extracao_categorias_osm() -> None:
    """
    Valida cálculo do envelope (+1,8 km), construção da query Overpass e classificação
    de hidrografia, massas d'água, rocha/mata, limites de parque e vias/trilhas locais.
    """
    envelope = calcular_envelope_pico_e7(
        [(-200680000, -443160000), (-200600000, -443100000)],
        margem_metros=1800.0,
    )
    assert envelope.min_latitude_e7 < -200800000
    assert envelope.max_latitude_e7 > -200450000
    assert envelope.min_longitude_e7 < -443300000
    assert envelope.max_longitude_e7 > -442950000

    query = construir_query_contexto_osm(envelope)
    assert "waterway" in query
    assert "natural" in query
    assert "highway" in query
    assert "out geom qt;" in query

    elementos = [
        {
            "type": "way",
            "id": 1,
            "tags": {"waterway": "stream", "name": "Córrego Azul"},
            "geometry": [
                {"lat": -20.068, "lon": -44.316},
                {"lat": -20.066, "lon": -44.314},
            ],
        },
        {
            "type": "way",
            "id": 2,
            "tags": {"natural": "cliff", "name": "Falésia Sul"},
            "geometry": [
                {"lat": -20.065, "lon": -44.315},
                {"lat": -20.064, "lon": -44.313},
            ],
        },
        {
            "type": "way",
            "id": 3,
            "tags": {"highway": "primary", "name": "MG-040"},
            "geometry": [
                {"lat": -20.070, "lon": -44.320},
                {"lat": -20.069, "lon": -44.318},
            ],
        },
        {
            "type": "way",
            "id": 4,
            "tags": {"highway": "track", "surface": "dirt"},
            "geometry": [
                {"lat": -20.069, "lon": -44.318},
                {"lat": -20.068, "lon": -44.316},
            ],
        },
        {
            "type": "way",
            "id": 5,
            "tags": {"highway": "path"},
            "geometry": [
                {"lat": -20.068, "lon": -44.316},
                {"lat": -20.065, "lon": -44.315},
            ],
        },
        {
            "type": "way",
            "id": 6,
            "tags": {"natural": "water", "name": "Represa"},
            "geometry": [
                {"lat": -20.062, "lon": -44.312},
                {"lat": -20.062, "lon": -44.310},
                {"lat": -20.060, "lon": -44.310},
                {"lat": -20.062, "lon": -44.312},
            ],
        },
        {
            "type": "way",
            "id": 7,
            "tags": {"natural": "wood"},
            "geometry": [
                {"lat": -20.064, "lon": -44.316},
                {"lat": -20.064, "lon": -44.314},
                {"lat": -20.063, "lon": -44.315},
                {"lat": -20.064, "lon": -44.316},
            ],
        },
        {
            "type": "way",
            "id": 8,
            "tags": {"leisure": "nature_reserve", "name": "APE Serra"},
            "geometry": [
                {"lat": -20.070, "lon": -44.320},
                {"lat": -20.070, "lon": -44.310},
                {"lat": -20.060, "lon": -44.310},
                {"lat": -20.070, "lon": -44.320},
            ],
        },
        {
            "type": "way",
            "id": 9,
            "tags": {"natural": "bare_rock"},
            "geometry": [
                {"lat": -20.065, "lon": -44.315},
                {"lat": -20.065, "lon": -44.314},
                {"lat": -20.064, "lon": -44.314},
                {"lat": -20.065, "lon": -44.315},
            ],
        },
        # Elementos ignorados: sem tags relevantes ou menos de 2 pontos
        {"type": "node", "id": 99, "lat": -20.0, "lon": -44.0},
        {"type": "way", "id": 100, "tags": {"building": "yes"}, "geometry": []},
        {
            "type": "way",
            "id": 101,
            "tags": {"highway": "path"},
            "geometry": [{"lat": -20.065, "lon": -44.315}],
        },
        # Caso tertiary não pavimentada, rotatória fechada linear, pontos duplicados e way irrelevante
        {
            "type": "way",
            "id": 102,
            "tags": {"highway": "tertiary", "surface": "unpaved"},
            "geometry": [
                {"lat": -20.068, "lon": -44.316},
                {"lat": -20.067, "lon": -44.315},
            ],
        },
        {
            "type": "way",
            "id": 103,
            "tags": {"highway": "residential"},
            "geometry": [
                {"lat": -20.066, "lon": -44.316},
                {"lat": -20.066, "lon": -44.315},
                {"lat": -20.065, "lon": -44.315},
                {"lat": -20.066, "lon": -44.316},
            ],
        },
        {
            "type": "way",
            "id": 104,
            "tags": {"building": "yes"},
            "geometry": [
                {"lat": -20.066, "lon": -44.316},
                {"lat": -20.065, "lon": -44.315},
            ],
        },
        {
            "type": "way",
            "id": 105,
            "tags": {"highway": "path"},
            "geometry": [
                {"lat": -20.065, "lon": -44.315},
                {"lat": -20.065, "lon": -44.315},
            ],
        },
    ]

    lineares, poligonos = extrair_contexto_osm_para_base(elementos)
    cats_lin = {f.categoria for f in lineares}
    assert cats_lin == {
        croqui_pb2.CategoriaFeicaoOsm.HIDROGRAFIA,
        croqui_pb2.CategoriaFeicaoOsm.ROCHA_FALECIA,
        croqui_pb2.CategoriaFeicaoOsm.VIA_PAVIMENTADA,
        croqui_pb2.CategoriaFeicaoOsm.VIA_TERRA,
        croqui_pb2.CategoriaFeicaoOsm.CAMINHO_TRILHA,
    }
    cats_pol = {p.categoria for p in poligonos}
    assert cats_pol == {
        croqui_pb2.CategoriaFeicaoOsm.AGUA,
        croqui_pb2.CategoriaFeicaoOsm.MATA_VEGETACAO,
        croqui_pb2.CategoriaFeicaoOsm.LIMITE_PARQUE,
        croqui_pb2.CategoriaFeicaoOsm.ROCHA_FALECIA,
    }

    fake = ClienteOverpassFake(elementos_padrao=elementos)
    progresso_sync: list[tuple[str, int]] = []
    lin_sync, pol_sync = sincronizar_contexto_osm_pico(
        envelope,
        fake,
        ao_progresso=lambda m, p: progresso_sync.append((m, p)),
    )
    assert len(lin_sync) == len(lineares)
    assert len(pol_sync) == len(poligonos)
    assert len(progresso_sync) == 1

    with pytest.raises(ValueError, match="ponto"):
        calcular_envelope_pico_e7([])
