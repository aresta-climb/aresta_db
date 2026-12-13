# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para geoespacial/extrator_curvas_nivel.py."""

from __future__ import annotations

import math

from aresta_api.proto.generated import croqui_pb2
from geoespacial.cliente_terrarium_fake import ClienteTerrariumFake
from geoespacial.extrator_contexto_osm import decodificar_deltas_e7
from geoespacial.extrator_curvas_nivel import (
    calcular_precomputados_trecho_tobler,
    extrair_curvas_nivel,
)


def test_extracao_isolinhas_10m_e_50m_suavizadas_em_montanha_sintetica() -> None:
    """
    Dado um relevo em domo (980m na base até ~1140m no topo),
    quando extrair_curvas_nivel é executado,
    então gera isolinhas múltiplas de 10m classificando múltiplos de 50m como mestras.
    """

    def domo(lat: float, lon: float) -> float:
        dlat = (lat + 20.065) * 111320.0
        dlon = (lon + 44.315) * 104000.0
        r2 = dlat * dlat + dlon * dlon
        return 980.0 + 160.0 * math.exp(-r2 / (350.0 * 350.0))

    fake = ClienteTerrariumFake(funcao_elevacao=domo)
    envelope = croqui_pb2.CaixaGeografica(
        min_latitude_e7=-200710000,
        min_longitude_e7=-443210000,
        max_latitude_e7=-200590000,
        max_longitude_e7=-443090000,
    )
    grade = fake.baixar_grade_elevacao(envelope)
    curvas = extrair_curvas_nivel(grade, envelope, passo_metros=10, intervalo_mestra_metros=50)

    assert len(curvas) >= 10
    cotas = {c.cota_metros for c in curvas}
    assert 1000 in cotas
    assert 1050 in cotas
    assert 1100 in cotas
    assert all(c.cota_metros % 10 == 0 for c in curvas)
    for c in curvas:
        assert c.mestra is (c.cota_metros % 50 == 0)
        pts = decodificar_deltas_e7(c.lat_inicial_e7, c.lon_inicial_e7, c.deltas_lat_lon_e7)
        assert len(pts) >= 3

    # Terreno perfeitamente plano sem cruzamento de cota retorna lista vazia
    fake_plano = ClienteTerrariumFake(cota_constante=1003.0)
    grade_plana = fake_plano.baixar_grade_elevacao(envelope)
    assert extrair_curvas_nivel(grade_plana, envelope) == []

    # Tabuleiro senoidal exercita ambos os casos de sela (5 e 10) com centro >= nivel e < nivel
    for vies in (-3.0, 3.0):
        fake_sela = ClienteTerrariumFake(
            funcao_elevacao=lambda lat, lon, _v=vies: (
                1000.0
                + _v
                + 35.0 * math.sin((lat + 20.065) * 1400.0) * math.sin((lon + 44.315) * 1400.0)
            )
        )
        grade_sela = fake_sela.baixar_grade_elevacao(envelope)
        curvas_sela = extrair_curvas_nivel(
            grade_sela,
            envelope,
            passo_metros=10,
            espacamento_grade_metros=140.0,
        )
        assert len(curvas_sela) >= 2


def test_tobler_bidirecional_assimetria_subida_descida_e_rapel_unidirecional() -> None:
    """
    Valida que subir de 1100m para 1280m em ~600m leva muito mais tempo que descer,
    que TREPA_PEDRA_CABO reduz a velocidade e que RAPEL zera duracao_volta_segundos.
    """
    # ~600m ao norte (delta_lat ~ 0.0054 graus)
    pontos = [
        (-200680000, -443150000),
        (-200662000, -443150000),
        (-200644000, -443150000),
        (-200626000, -443150000),
    ]

    def rampa(lat: float, _lon: float) -> float:
        frac = (lat - (-20.068)) / ((-20.0626) - (-20.068))
        return 1100.0 + 180.0 * max(0.0, min(1.0, frac))

    pre_trilha = calcular_precomputados_trecho_tobler(
        pontos,
        modalidade=croqui_pb2.ModalidadeTrecho.TRILHA_INGREME,
        sentido=croqui_pb2.SentidoTrecho.BIDIRECIONAL,
        amostrador_cota=rampa,
    )
    assert 580 <= pre_trilha.extensao_metros <= 620
    assert pre_trilha.subida_ida_metros == 180
    assert pre_trilha.descida_ida_metros == 0
    assert pre_trilha.duracao_ida_segundos > int(pre_trilha.duracao_volta_segundos * 1.4)
    assert len(pre_trilha.cotas_metros) == 4

    pre_cabo = calcular_precomputados_trecho_tobler(
        pontos,
        modalidade=croqui_pb2.ModalidadeTrecho.TREPA_PEDRA_CABO,
        sentido=croqui_pb2.SentidoTrecho.BIDIRECIONAL,
        amostrador_cota=rampa,
    )
    assert pre_cabo.duracao_ida_segundos > pre_trilha.duracao_ida_segundos

    pre_rapel = calcular_precomputados_trecho_tobler(
        list(reversed(pontos)),
        modalidade=croqui_pb2.ModalidadeTrecho.RAPEL,
        sentido=croqui_pb2.SentidoTrecho.APENAS_ORIGEM_DESTINO,
        amostrador_cota=rampa,
    )
    assert pre_rapel.descida_ida_metros == 180
    assert pre_rapel.duracao_ida_segundos > 0
    assert pre_rapel.duracao_volta_segundos == 0

    # Sem amostrador de cota (plano / offline puro) e polilinha curta (< 2 pontos)
    pre_plano = calcular_precomputados_trecho_tobler(
        pontos[:2],
        modalidade=croqui_pb2.ModalidadeTrecho.ESTRADA_TERRA,
        sentido=croqui_pb2.SentidoTrecho.BIDIRECIONAL,
        amostrador_cota=None,
    )
    assert pre_plano.extensao_metros > 0
    assert pre_plano.duracao_ida_segundos > 0

    pre_facil = calcular_precomputados_trecho_tobler(
        pontos[:2],
        modalidade=croqui_pb2.ModalidadeTrecho.TRILHA_FACIL,
        sentido=croqui_pb2.SentidoTrecho.BIDIRECIONAL,
    )
    assert pre_facil.extensao_metros > 0

    pre_vazio = calcular_precomputados_trecho_tobler(
        [pontos[0]],
        modalidade=croqui_pb2.ModalidadeTrecho.TRILHA_FACIL,
        sentido=croqui_pb2.SentidoTrecho.BIDIRECIONAL,
    )
    assert pre_vazio.extensao_metros == 0
