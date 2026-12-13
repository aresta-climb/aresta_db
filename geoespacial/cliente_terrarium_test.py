# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para geoespacial/cliente_terrarium.py."""

from __future__ import annotations

import pytest

from aresta_api.proto.generated import croqui_pb2
from geoespacial.cliente_terrarium import (
    ClienteTerrarium,
    codificar_png_terrarium,
    coordenada_para_tile_xy,
    decodificar_png_terrarium,
)
from geoespacial.cliente_terrarium_fake import ClienteTerrariumFake
from geoespacial.transporte_http_streaming import ErroOperacaoGeoespacialCancelada
from geoespacial.transporte_http_streaming_fake import (
    RespostaStreamingSimulada,
    TransporteHttpStreamingFake,
)


def test_codificacao_decodificacao_png_terrarium_submetrico() -> None:
    """Valida a fórmula oficial Terrarium (R*256 + G + B/256) - 32768 até frações de metro."""
    matriz = [[1125.5 + (r * 0.25) + (c * 0.5) for c in range(8)] for r in range(8)]
    png_bytes = codificar_png_terrarium(matriz)
    decodificada = decodificar_png_terrarium(png_bytes)

    for r in range(8):
        for c in range(8):
            assert abs(decodificada[r][c] - matriz[r][c]) < 0.01


def test_cliente_terrarium_baixa_mosaico_z14_e_interpola_catmull_rom() -> None:
    """Valida download de tiles z=14 cobrindo o envelope e amostragem bicúbica suave."""
    fake = ClienteTerrariumFake(
        funcao_elevacao=lambda lat, lon: 1200.0 + (lat + 20.065) * 4000.0 - (lon + 44.315) * 2000.0
    )
    envelope = croqui_pb2.CaixaGeografica(
        min_latitude_e7=-200700000,
        min_longitude_e7=-443200000,
        max_latitude_e7=-200600000,
        max_longitude_e7=-443100000,
    )
    progresso: list[tuple[str, int]] = []
    grade = fake.baixar_grade_elevacao(
        envelope,
        ao_progresso=lambda msg, pct: progresso.append((msg, pct)),
    )

    cota_centro = grade.amostrar_cota_metros(-20.065, -44.315)
    assert abs(cota_centro - 1200.0) < 2.0

    # Cota mais ao norte (lat maior -> mais alta na rampa sintética)
    cota_norte = grade.amostrar_cota_metros(-20.061, -44.315)
    assert cota_norte > cota_centro + 10.0
    assert len(progresso) >= 1

    # Amostragem nos cantos/bordas faz clamp seguro sem IndexError
    _ = grade.amostrar_cota_metros(-21.0, -45.0)
    _ = grade.amostrar_cota_metros(-19.0, -43.0)

    tx, ty = coordenada_para_tile_xy(-20.065, -44.315, zoom=14)
    assert tx > 0 and ty > 0


def test_cliente_terrarium_cancelamento_e_transporte_padrao() -> None:
    """Garante cancelamento cooperativo tile a tile e instanciação padrão de ClienteTerrarium."""
    transporte = TransporteHttpStreamingFake(
        resposta_padrao=RespostaStreamingSimulada(
            corpo=codificar_png_terrarium([[1000.0] * 256 for _ in range(256)])
        )
    )
    cliente = ClienteTerrarium(transporte=transporte)
    envelope = croqui_pb2.CaixaGeografica(
        min_latitude_e7=-200700000,
        min_longitude_e7=-443200000,
        max_latitude_e7=-200600000,
        max_longitude_e7=-443100000,
    )
    with pytest.raises(ErroOperacaoGeoespacialCancelada):
        cliente.baixar_grade_elevacao(
            envelope,
            verificador_cancelamento=lambda: True,
        )

    padrao = ClienteTerrarium()
    assert padrao.zoom == 14
