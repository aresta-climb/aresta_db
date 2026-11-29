# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Renderizador cartográfico PNG Base64 (Pillow) para inspeção multimodal MCP do grafo do Pico."""

from __future__ import annotations

import base64
import io
import json
from collections.abc import Sequence
from typing import Any

from PIL import Image, ImageDraw

from aresta_api.proto.generated import croqui_pb2
from geoespacial.extrator_contexto_osm import decodificar_deltas_e7

MARGEM_REGUA_GEO_PX = 38


def _determinar_limites_e7(
    mapa: croqui_pb2.MapaNavegacaoPico,
) -> tuple[int, int, int, int]:
    lats: list[int] = []
    lons: list[int] = []
    for tr in mapa.trechos:
        for p in tr.pontos:
            lats.append(int(p.latitude))
            lons.append(int(p.longitude))
    for est in mapa.estacionamentos:
        lats.append(int(est.localizacao.latitude))
        lons.append(int(est.localizacao.longitude))
    for dest in mapa.destinos:
        lats.append(int(dest.localizacao.latitude))
        lons.append(int(dest.localizacao.longitude))
    for marco in mapa.marcos:
        lats.append(int(marco.localizacao.latitude))
        lons.append(int(marco.localizacao.longitude))

    if not lats:
        return -200850000, -443250000, -200750000, -443150000

    min_lat, max_lat = min(lats), max(lats)
    min_lon, max_lon = min(lons), max(lons)
    margem_lat = max(1500, round(0.12 * max(1, max_lat - min_lat)))
    margem_lon = max(1500, round(0.12 * max(1, max_lon - min_lon)))
    return (
        min_lat - margem_lat,
        min_lon - margem_lon,
        max_lat + margem_lat,
        max_lon + margem_lon,
    )


def renderizar_pacote_visual_mapa_navegacao(
    mapa: croqui_pb2.MapaNavegacaoPico,
    *,
    largura_px: int = 800,
    altura_px: int = 640,
    incluir_grade: bool = True,
) -> list[dict[str, Any]]:
    """
    Renderiza o `MapaNavegacaoPico` (camada OSM, curvas `10m`/`50m`, trilhas, rapéis,
    estacionamentos, destinos e marcos) com grade geográfica graduada retornando `[Texto, Imagem]`.
    """
    larg = max(160, int(largura_px))
    alt = max(160, int(altura_px))
    min_lat, min_lon, max_lat, max_lon = _determinar_limites_e7(mapa)
    span_lat = max(1, max_lat - min_lat)
    span_lon = max(1, max_lon - min_lon)

    def _para_px(lat_e7: int, lon_e7: int) -> tuple[float, float]:
        x = ((lon_e7 - min_lon) / span_lon) * (larg - 1)
        y = ((max_lat - lat_e7) / span_lat) * (alt - 1)
        return x, y

    def _seq_px(coords_e7: Sequence[tuple[int, int]]) -> list[tuple[float, float]]:
        return [_para_px(la, lo) for la, lo in coords_e7]

    tela = Image.new("RGBA", (larg, alt), (244, 246, 248, 255))
    draw = ImageDraw.Draw(tela, "RGBA")

    if mapa.HasField("base_vetorial") and mapa.base_vetorial.WhichOneof("arquivo") == "conteudo":
        base = mapa.base_vetorial.conteudo
        for pol in base.poligonos:
            pts_pol = _seq_px(
                decodificar_deltas_e7(
                    pol.lat_inicial_e7, pol.lon_inicial_e7, pol.deltas_lat_lon_e7
                )
            )
            draw.polygon(pts_pol, fill=(187, 247, 208, 55), outline=(134, 239, 172, 95))

        # Curvas de nível discretas ao fundo, desenhadas ANTES das estradas OSM
        for curva in base.curvas_nivel:
            pts_curva = _seq_px(
                decodificar_deltas_e7(
                    curva.lat_inicial_e7, curva.lon_inicial_e7, curva.deltas_lat_lon_e7
                )
            )
            cor_c = (120, 113, 108, 80) if curva.mestra else (148, 163, 184, 42)
            draw.line(pts_curva, fill=cor_c, width=1)

        # Estradas, rios e feições lineares OSM bem visíveis ACIMA das curvas
        for lin in base.feicoes_lineares:
            pts_lin = _seq_px(
                decodificar_deltas_e7(
                    lin.lat_inicial_e7, lin.lon_inicial_e7, lin.deltas_lat_lon_e7
                )
            )
            if lin.categoria == croqui_pb2.CategoriaFeicaoOsm.VIA_PAVIMENTADA:
                draw.line(pts_lin, fill=(30, 41, 59, 240), width=5)
                draw.line(pts_lin, fill=(255, 255, 255, 255), width=3)
            elif lin.categoria == croqui_pb2.CategoriaFeicaoOsm.VIA_TERRA:
                draw.line(pts_lin, fill=(51, 65, 85, 230), width=4)
                draw.line(pts_lin, fill=(241, 245, 249, 245), width=2)
            elif lin.categoria == croqui_pb2.CategoriaFeicaoOsm.HIDROGRAFIA:
                draw.line(pts_lin, fill=(2, 132, 199, 220), width=2)
            elif lin.categoria == croqui_pb2.CategoriaFeicaoOsm.ROCHA_FALECIA:
                draw.line(pts_lin, fill=(68, 64, 60, 205), width=2)
            else:
                draw.line(pts_lin, fill=(71, 85, 105, 200), width=2)

    for tr in mapa.trechos:
        pts_tr = _seq_px([(p.latitude, p.longitude) for p in tr.pontos])
        eh_rapel = (
            tr.modalidade == croqui_pb2.ModalidadeTrecho.RAPEL
            or tr.sentido == croqui_pb2.SentidoTrecho.APENAS_ORIGEM_DESTINO
        )
        cor_tr = (2, 132, 199, 255) if eh_rapel else (217, 119, 6, 255)
        draw.line(pts_tr, fill=cor_tr, width=3)
        if eh_rapel:
            mx, my = pts_tr[len(pts_tr) // 2]
            draw.ellipse((mx - 4, my - 4, mx + 4, my + 4), fill=(2, 132, 199, 255))

    for est in mapa.estacionamentos:
        ex, ey = _para_px(est.localizacao.latitude, est.localizacao.longitude)
        draw.rectangle((ex - 6, ey - 6, ex + 6, ey + 6), fill=(29, 78, 216, 255))
        draw.text((ex + 8, ey - 6), f"P:{est.nome}", fill=(15, 23, 42, 255))

    for dest in mapa.destinos:
        dx, dy = _para_px(dest.localizacao.latitude, dest.localizacao.longitude)
        draw.ellipse((dx - 6, dy - 6, dx + 6, dy + 6), fill=(21, 128, 61, 255))
        draw.text((dx + 8, dy - 6), f"D:{dest.alvo_uid[:6]}", fill=(15, 23, 42, 255))

    for marco in mapa.marcos:
        kx, ky = _para_px(marco.localizacao.latitude, marco.localizacao.longitude)
        cor_m = (220, 38, 38, 255) if len(marco.variantes_conflito) > 0 else (180, 83, 9, 255)
        draw.ellipse((kx - 5, ky - 5, kx + 5, ky + 5), fill=cor_m)
        draw.text((kx + 7, ky - 6), marco.titulo, fill=(15, 23, 42, 255))

    img_final = tela
    if incluir_grade:
        m = MARGEM_REGUA_GEO_PX
        grade_ov = Image.new("RGBA", (larg, alt), (0, 0, 0, 0))
        dg = ImageDraw.Draw(grade_ov)
        for passo_x in range(0, larg, 100):
            dg.line([(passo_x, 0), (passo_x, alt)], fill=(0, 140, 200, 65), width=1)
        for passo_y in range(0, alt, 100):
            dg.line([(0, passo_y), (larg, passo_y)], fill=(0, 140, 200, 65), width=1)
        composta = Image.alpha_composite(tela, grade_ov)

        img_final = Image.new("RGBA", (larg + m, alt + m), (24, 28, 34, 255))
        img_final.paste(composta, (m, m))
        dr = ImageDraw.Draw(img_final)
        for passo_x in range(0, larg, 160):
            lon_g = (min_lon + (passo_x / max(1, larg - 1)) * span_lon) / 10_000_000.0
            dr.text((m + passo_x + 2, 10), f"{lon_g:.4f}", fill=(230, 240, 250, 255))
        for passo_y in range(0, alt, 120):
            lat_g = (max_lat - (passo_y / max(1, alt - 1)) * span_lat) / 10_000_000.0
            dr.text((2, m + passo_y + 2), f"{lat_g:.4f}", fill=(230, 240, 250, 255))

    buf = io.BytesIO()
    img_final.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    metadados = {
        "envelope_e7": {
            "min_latitude_e7": min_lat,
            "min_longitude_e7": min_lon,
            "max_latitude_e7": max_lat,
            "max_longitude_e7": max_lon,
        },
        "trechos_total": len(mapa.trechos),
        "estacionamentos_total": len(mapa.estacionamentos),
        "destinos_total": len(mapa.destinos),
        "marcos_total": len(mapa.marcos),
        "largura_px": img_final.width,
        "altura_px": img_final.height,
    }
    return [
        {"type": "text", "text": json.dumps(metadados, ensure_ascii=False)},
        {"type": "image", "data": b64, "mimeType": "image/png"},
    ]
