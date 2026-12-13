# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para editor/core/topologia_2d.py."""

from __future__ import annotations

import pytest

from aresta_api.proto.generated import croqui_pb2
from editor.core.spline_catmull_rom import Ponto2D
from editor.core.topologia_2d import (
    AlvoSnap2D,
    TipoSnap2D,
    calcular_snap_2d,
    extrair_alvos_snap_mapa_pois,
    fatiar_polilinha_2d,
    juntar_polilinhas_adjacentes_2d,
    polilinha_intersecta_caixa_2d,
    ponto_em_caixa_2d,
    projetar_ponto_em_segmento_2d,
    simplificar_polilinha_rdp_2d,
)


def test_snap_2d_prioriza_vertices_depois_segmentos_e_respeita_suspensao_alt() -> None:
    """Valida prioridade Vértice > Segmento > Livre, filtro de IDs ignorados e flag snap_ativo."""
    alvos = [
        AlvoSnap2D(
            id_alvo="linha_1",
            pontos=(Ponto2D(10.0, 10.0), Ponto2D(110.0, 10.0)),
            eh_polilinha=True,
            rotulo="L1",
        ),
        AlvoSnap2D(
            id_alvo="poi_circ",
            pontos=(Ponto2D(60.0, 22.0),),
            eh_polilinha=False,
            rotulo="C1",
        ),
    ]

    # 1. Perto do centro de poi_circ e também do segmento de linha_1 -> prioriza NO (vértice/centro)
    snap_vert = calcular_snap_2d(Ponto2D(60.0, 16.0), alvos, raio_snap=15.0)
    assert snap_vert.tipo == TipoSnap2D.VERTICE
    assert snap_vert.id_alvo == "poi_circ"
    assert snap_vert.coordenada == Ponto2D(60.0, 22.0)

    # 2. Ignorando poi_circ -> faz snap na projeção sobre o segmento de linha_1
    snap_seg = calcular_snap_2d(
        Ponto2D(60.0, 16.0),
        alvos,
        raio_snap=15.0,
        ignorar_ids=frozenset({"poi_circ"}),
    )
    assert snap_seg.tipo == TipoSnap2D.SEGMENTO
    assert snap_seg.id_alvo == "linha_1"
    assert snap_seg.coordenada == Ponto2D(60.0, 10.0)

    # 3. Suspensão com Alt (snap_ativo=False) -> retorna LIVRE na posição exata
    snap_alt = calcular_snap_2d(Ponto2D(11.0, 11.0), alvos, raio_snap=15.0, snap_ativo=False)
    assert snap_alt.tipo == TipoSnap2D.LIVRE
    assert snap_alt.coordenada == Ponto2D(11.0, 11.0)

    # 4. Fora do raio -> LIVRE; segmento degenerado de comprimento zero projeta no extremo
    assert calcular_snap_2d(Ponto2D(500.0, 500.0), alvos, raio_snap=15.0).tipo == TipoSnap2D.LIVRE
    proj_deg, t_deg, d_deg = projetar_ponto_em_segmento_2d(
        Ponto2D(3.0, 4.0), Ponto2D(0.0, 0.0), Ponto2D(0.0, 0.0)
    )
    assert proj_deg == Ponto2D(0.0, 0.0)
    assert t_deg == 0.0
    assert abs(d_deg - 5.0) < 1e-6


def test_fatiamento_fusao_rdp_e_intersecao_caixa_rubber_band() -> None:
    """Valida split, merge nas 4 orientações, simplificação RDP e seleção retangular."""
    pts = [Ponto2D(0.0, 0.0), Ponto2D(50.0, 1.0), Ponto2D(100.0, 0.0)]
    simp = simplificar_polilinha_rdp_2d(pts, tolerancia=2.0)
    assert simp == [Ponto2D(0.0, 0.0), Ponto2D(100.0, 0.0)]

    pts_curva = [Ponto2D(0.0, 0.0), Ponto2D(50.0, 25.0), Ponto2D(100.0, 0.0)]
    assert len(simplificar_polilinha_rdp_2d(pts_curva, tolerancia=2.0)) == 3
    assert simplificar_polilinha_rdp_2d([Ponto2D(1.0, 1.0)], tolerancia=2.0) == [Ponto2D(1.0, 1.0)]

    p1, p2 = fatiar_polilinha_2d(pts_curva, 0, Ponto2D(25.0, 12.5))
    assert p1 == [Ponto2D(0.0, 0.0), Ponto2D(25.0, 12.5)]
    assert p2 == [Ponto2D(25.0, 12.5), Ponto2D(50.0, 25.0), Ponto2D(100.0, 0.0)]

    # Fatiamento exatamente sobre vértice intermediário existente não duplica ponto
    v1, v2 = fatiar_polilinha_2d(pts_curva, 0, Ponto2D(50.0, 25.0))
    assert v1 == [Ponto2D(0.0, 0.0), Ponto2D(50.0, 25.0)]
    assert v2 == [Ponto2D(50.0, 25.0), Ponto2D(100.0, 0.0)]

    with pytest.raises(ValueError, match="segmento"):
        fatiar_polilinha_2d(pts_curva, 5, Ponto2D(0.0, 0.0))

    # Fusão nas 4 orientações de extremidades compartilhadas + caso disjunto
    a = [Ponto2D(0.0, 0.0), Ponto2D(10.0, 0.0)]
    b = [Ponto2D(10.0, 0.0), Ponto2D(20.0, 0.0)]
    assert juntar_polilinhas_adjacentes_2d(a, b) == [
        Ponto2D(0.0, 0.0),
        Ponto2D(10.0, 0.0),
        Ponto2D(20.0, 0.0),
    ]
    assert juntar_polilinhas_adjacentes_2d(a, list(reversed(b))) == [
        Ponto2D(0.0, 0.0),
        Ponto2D(10.0, 0.0),
        Ponto2D(20.0, 0.0),
    ]
    assert juntar_polilinhas_adjacentes_2d(list(reversed(a)), b) == [
        Ponto2D(0.0, 0.0),
        Ponto2D(10.0, 0.0),
        Ponto2D(20.0, 0.0),
    ]
    assert juntar_polilinhas_adjacentes_2d(list(reversed(a)), list(reversed(b))) == [
        Ponto2D(20.0, 0.0),
        Ponto2D(10.0, 0.0),
        Ponto2D(0.0, 0.0),
    ]
    assert juntar_polilinhas_adjacentes_2d(a, [Ponto2D(99.0, 99.0), Ponto2D(100.0, 99.0)]) is None

    # Seleção por caixa (rubber-band): ponto dentro, segmento cruzando caixa mesmo com extremos fora
    caixa = (40.0, -10.0, 60.0, 10.0)
    assert ponto_em_caixa_2d(Ponto2D(50.0, 0.0), caixa) is True
    assert ponto_em_caixa_2d(Ponto2D(0.0, 0.0), caixa) is False
    assert polilinha_intersecta_caixa_2d([Ponto2D(0.0, 0.0), Ponto2D(100.0, 0.0)], caixa) is True
    assert polilinha_intersecta_caixa_2d([Ponto2D(0.0, 50.0), Ponto2D(100.0, 50.0)], caixa) is False
    assert polilinha_intersecta_caixa_2d([Ponto2D(0.0, 20.0), Ponto2D(20.0, 0.0)], caixa) is False
    assert polilinha_intersecta_caixa_2d([Ponto2D(70.0, 20.0), Ponto2D(90.0, 0.0)], caixa) is False
    assert polilinha_intersecta_caixa_2d([Ponto2D(35.0, -5.0), Ponto2D(55.0, 5.0)], caixa) is True


def test_extrair_alvos_snap_mapa_pois_todos_os_formatos() -> None:
    """Garante extração de centros/vértices de circulo, quadrado, retangulo, poligono e linha."""
    p_circ = croqui_pb2.Mapa.PontoDeInteresse(uid="u_c", rotulo="1")
    p_circ.circulo.x, p_circ.circulo.y, p_circ.circulo.raio = 10, 20, 5

    p_quad = croqui_pb2.Mapa.PontoDeInteresse(uid="u_q")
    p_quad.quadrado.x, p_quad.quadrado.y, p_quad.quadrado.lado = 30, 40, 10

    p_ret = croqui_pb2.Mapa.PontoDeInteresse(uid="u_r")
    p_ret.retangulo.x, p_ret.retangulo.y = 50, 60
    p_ret.retangulo.comprimento, p_ret.retangulo.largura = 20, 10

    p_pol = croqui_pb2.Mapa.PontoDeInteresse(uid="u_p")
    p_pol.poligono.coordenadas.extend([70, 80, 90, 80, 80, 100])

    p_lin = croqui_pb2.Mapa.PontoDeInteresse(uid="u_l")
    p_lin.linha.conteudo.nos.add(x=0, y=0)
    p_lin.linha.conteudo.nos.add(x=100, y=100)

    p_vazio = croqui_pb2.Mapa.PontoDeInteresse(uid="u_vazio")

    alvos = extrair_alvos_snap_mapa_pois(
        [p_circ, p_quad, p_ret, p_pol, p_lin, p_vazio], ignorar_uid="u_q"
    )
    ids = {a.id_alvo for a in alvos}
    assert ids == {"u_c", "u_r", "u_p", "u_l"}
    assert len(extrair_alvos_snap_mapa_pois([p_quad])) == 1
