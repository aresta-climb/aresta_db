# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes espelhados para geoespacial/cliente_terrarium_fake.py."""

from __future__ import annotations

import pytest

from aresta_api.proto.generated import croqui_pb2
from geoespacial.cliente_terrarium import coordenada_para_tile_xy
from geoespacial.cliente_terrarium_fake import ClienteTerrariumFake


def test_fake_terrarium_suporta_cota_constante_e_simulacao_de_falha_por_tile() -> None:
    """Valida geração determinística de tiles e falha simulada em tile específico."""
    fake = ClienteTerrariumFake(cota_constante=1340.0)
    envelope = croqui_pb2.CaixaGeografica(
        min_latitude_e7=-200660000,
        min_longitude_e7=-443160000,
        max_latitude_e7=-200640000,
        max_longitude_e7=-443140000,
    )
    grade = fake.baixar_grade_elevacao(envelope)
    assert abs(grade.amostrar_cota_metros(-20.065, -44.315) - 1340.0) < 0.1
    assert len(fake.tiles_requisitados) >= 1

    tx, ty = coordenada_para_tile_xy(-20.065, -44.315, zoom=14)
    fake_erro = ClienteTerrariumFake()
    fake_erro.enfileirar_erro_tile(14, tx, ty, 503)
    with pytest.raises(RuntimeError, match="HTTP 503"):
        fake_erro.baixar_grade_elevacao(envelope)
