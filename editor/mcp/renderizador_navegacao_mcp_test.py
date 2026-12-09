# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para renderizador_navegacao_mcp."""

from __future__ import annotations

import base64
import io
import json

from PIL import Image

from aresta_api.proto.generated import croqui_pb2
from editor.mcp.renderizador_navegacao_mcp import renderizar_pacote_visual_mapa_navegacao


def test_renderizar_pacote_visual_mapa_navegacao_com_e_sem_dados() -> None:
    # 1. Mapa vazio retorna JSON + PNG válido sem erro
    pacote_vazio = renderizar_pacote_visual_mapa_navegacao(
        croqui_pb2.MapaNavegacaoPico(),
        largura_px=400,
        altura_px=300,
        incluir_grade=False,
    )
    assert len(pacote_vazio) == 2
    assert pacote_vazio[0]["type"] == "text"
    assert pacote_vazio[1]["type"] == "image"
    img_vazia = Image.open(io.BytesIO(base64.b64decode(pacote_vazio[1]["data"])))
    assert img_vazia.size == (400, 300)

    # 2. Mapa completo com base OSM, curvas 10m/50m, rapel, estacionamento, destino, marco e grade
    mapa = croqui_pb2.MapaNavegacaoPico()
    est = mapa.estacionamentos.add(nome="Estacionamento")
    est.localizacao.latitude, est.localizacao.longitude = -200800000, -443200000

    dest = mapa.destinos.add(alvo_uid="setorUid000001")
    dest.localizacao.latitude, dest.localizacao.longitude = -200810000, -443210000

    marco = mapa.marcos.add(titulo="Bifurcação")
    marco.localizacao.latitude, marco.localizacao.longitude = -200805000, -443205000
    marco.variantes_conflito.add(arquivo_origem="1.gpx", titulo="Bif")

    tr1 = mapa.trechos.add(
        nome="Trilha",
        modalidade=croqui_pb2.ModalidadeTrecho.TRILHA_FACIL,
    )
    tr1.pontos.add(latitude=-200800000, longitude=-443200000)
    tr1.pontos.add(latitude=-200805000, longitude=-443205000)

    tr2 = mapa.trechos.add(
        nome="Rapel",
        modalidade=croqui_pb2.ModalidadeTrecho.RAPEL,
        sentido=croqui_pb2.SentidoTrecho.APENAS_ORIGEM_DESTINO,
    )
    tr2.pontos.add(latitude=-200805000, longitude=-443205000)
    tr2.pontos.add(latitude=-200810000, longitude=-443210000)

    base = mapa.base_vetorial.conteudo
    base.poligonos.add(
        categoria=croqui_pb2.CategoriaFeicaoOsm.MATA_VEGETACAO,
        lat_inicial_e7=-200800000,
        lon_inicial_e7=-443200000,
        deltas_lat_lon_e7=[1000, 0, 0, 1000, -1000, 0, 0, -1000],
    )
    base.feicoes_lineares.add(
        categoria=croqui_pb2.CategoriaFeicaoOsm.HIDROGRAFIA,
        lat_inicial_e7=-200800000,
        lon_inicial_e7=-443200000,
        deltas_lat_lon_e7=[-5000, -5000],
    )
    base.feicoes_lineares.add(
        categoria=croqui_pb2.CategoriaFeicaoOsm.VIA_PAVIMENTADA,
        lat_inicial_e7=-200802000,
        lon_inicial_e7=-443208000,
        deltas_lat_lon_e7=[-3000, 0],
    )
    base.feicoes_lineares.add(
        categoria=croqui_pb2.CategoriaFeicaoOsm.VIA_TERRA,
        lat_inicial_e7=-200801000,
        lon_inicial_e7=-443201000,
        deltas_lat_lon_e7=[-2000, -2000],
    )
    base.feicoes_lineares.add(
        categoria=croqui_pb2.CategoriaFeicaoOsm.CAMINHO_TRILHA,
        lat_inicial_e7=-200801500,
        lon_inicial_e7=-443201500,
        deltas_lat_lon_e7=[-2000, -2000],
    )
    base.feicoes_lineares.add(
        categoria=croqui_pb2.CategoriaFeicaoOsm.ROCHA_FALECIA,
        lat_inicial_e7=-200802500,
        lon_inicial_e7=-443202500,
        deltas_lat_lon_e7=[-1500, -1500],
    )
    base.curvas_nivel.add(
        cota_metros=1200,
        mestra=True,
        lat_inicial_e7=-200802000,
        lon_inicial_e7=-443208000,
        deltas_lat_lon_e7=[-3000, 0],
    )
    base.curvas_nivel.add(
        cota_metros=1210,
        mestra=False,
        lat_inicial_e7=-200803000,
        lon_inicial_e7=-443203000,
        deltas_lat_lon_e7=[-2000, -2000],
    )

    pacote_sem_grade = renderizar_pacote_visual_mapa_navegacao(
        mapa, largura_px=400, altura_px=300, incluir_grade=False
    )
    env_sg = json.loads(pacote_sem_grade[0]["text"])["envelope_e7"]
    img_sg = Image.open(io.BytesIO(base64.b64decode(pacote_sem_grade[1]["data"]))).convert("RGB")
    # O ponto (-200803500, -443208000) é cruzado tanto pela curva mestra quanto por VIA_PAVIMENTADA
    # (longe da trilha diagonal): como estradas OSM ficam ACIMA das curvas, o pixel é branco da via!
    x_px = round(
        (
            (-443208000 - env_sg["min_longitude_e7"])
            / (env_sg["max_longitude_e7"] - env_sg["min_longitude_e7"])
        )
        * 399
    )
    y_px = round(
        (
            (env_sg["max_latitude_e7"] - (-200803500))
            / (env_sg["max_latitude_e7"] - env_sg["min_latitude_e7"])
        )
        * 299
    )
    px_meio = img_sg.getpixel((x_px, y_px))
    assert px_meio == (255, 255, 255), f"Estrada pavimentada OSM deveria ficar no topo: {px_meio}"

    pacote = renderizar_pacote_visual_mapa_navegacao(mapa, largura_px=640, altura_px=480)
    meta = json.loads(pacote[0]["text"])
    assert meta["trechos_total"] == 2
    assert meta["estacionamentos_total"] == 1
    assert meta["destinos_total"] == 1
    assert meta["marcos_total"] == 1
    img = Image.open(io.BytesIO(base64.b64decode(pacote[1]["data"])))
    assert img.width > 640 and img.height > 480
