# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para o motor compartilhado de splines, rascunho e decluttering."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QGraphicsScene

from editor.core.spline_catmull_rom import Ponto2D
from editor.views.componentes.motor_spline_interativa import (
    CandidatoRotuloTela,
    RascunhoSplineAoVivo,
    construir_caminho_spline_catmull_rom,
    construir_shape_hit_test_curva,
    pintar_halo_selecao_curva,
    resolver_visibilidade_rotulos_sem_colisao,
    truncar_rotulo_mapa,
)


def test_construir_spline_hit_stroke_concavo_e_halo_selecao(qtbot: Any) -> None:
    _ = qtbot
    assert construir_caminho_spline_catmull_rom([]).isEmpty()
    assert construir_shape_hit_test_curva(construir_caminho_spline_catmull_rom([]), 3.0).isEmpty()

    # 1 ponto posiciona sem segmentos cúbicos
    um_pt = construir_caminho_spline_catmull_rom([QPointF(10.0, 20.0)])
    assert um_pt.elementCount() == 1

    # Curva côncava em U: hit-stroke aceita ponto sobre o traço e rejeita o vão interno vazio!
    pontos_u = [
        Ponto2D(20.0, 10.0),
        Ponto2D(20.0, 95.0),
        Ponto2D(100.0, 95.0),
        Ponto2D(100.0, 10.0),
    ]
    caminho = construir_caminho_spline_catmull_rom(pontos_u)
    assert caminho.elementCount() > 4

    envelope_hit = construir_shape_hit_test_curva(caminho, espessura_traco=3.0)
    assert envelope_hit.contains(QPointF(20.0, 10.0))
    assert not envelope_hit.contains(QPointF(60.0, 45.0))

    # Pintura do halo altera pixels ao longo da curva tanto em modo normal quanto cosmético
    img = QImage(120, 120, QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0, 0))
    painter = QPainter(img)
    pintar_halo_selecao_curva(painter, construir_caminho_spline_catmull_rom([]), 3.0)
    pintar_halo_selecao_curva(
        painter,
        caminho,
        3.0,
        cor_halo=QColor(37, 99, 235, 200),
        cosmetico=True,
    )
    painter.end()
    assert img.pixelColor(20, 10).alpha() > 0


def test_rascunho_spline_ao_vivo_elastico_desfazer_e_sanitizacao_duplo_clique(
    qtbot: Any,
) -> None:
    _ = qtbot
    cena = QGraphicsScene()
    rascunho = RascunhoSplineAoVivo(cena, cor_traco=QColor("#0284c7"), cosmetico=True)

    assert rascunho.ativo is False
    assert rascunho.obter_caminho_atual().isEmpty()
    assert rascunho.desfazer_ultimo_ponto() is False

    rascunho.adicionar_ponto(QPointF(10.0, 10.0))
    assert rascunho.ativo is True
    # Mover o cursor projeta a curva elástica até o mouse antes do segundo clique!
    rascunho.atualizar_cursor_elastico(QPointF(80.0, 40.0))
    assert not rascunho.obter_caminho_atual().isEmpty()

    rascunho.adicionar_ponto(QPointF(80.0, 40.0))
    # Simula ponto duplicado de duplo clique (< 1px) + terceiro ponto real
    rascunho.adicionar_ponto(QPointF(80.2, 40.1))
    rascunho.adicionar_ponto(QPointF(140.0, 90.0))
    rascunho.atualizar_cursor_elastico(None)

    # Desfazer remove o último nó mantendo os anteriores
    assert rascunho.desfazer_ultimo_ponto() is True
    pts_finais = rascunho.extrair_pontos_finais()
    assert len(pts_finais) == 2
    assert pts_finais[0] == QPointF(10.0, 10.0)
    assert pts_finais[1] == QPointF(80.0, 40.0)

    # Limpar explícito com itens ativos na cena remove caminho e alças restantes
    rascunho_limpeza = RascunhoSplineAoVivo(cena, cor_traco=QColor("#16a34a"), cosmetico=False)
    rascunho_limpeza.adicionar_ponto(QPointF(5.0, 5.0))
    rascunho_limpeza.limpar()
    assert rascunho_limpeza.ativo is False

    # Desfazer todos encerra o rascunho e limpa a cena
    assert rascunho.desfazer_ultimo_ponto() is True
    assert rascunho.desfazer_ultimo_ponto() is True
    assert rascunho.desfazer_ultimo_ponto() is False
    assert rascunho.ativo is False


def test_decluttering_rotulos_por_prioridade_forcar_visivel_e_truncamento() -> None:
    assert truncar_rotulo_mapa("Setor Micos", limite_chars=24) == "Setor Micos"
    rotulo_curto = truncar_rotulo_mapa(
        "Bifurcação: Setores Família (direita) e Trilha Leste / Micos", limite_chars=24
    )
    assert rotulo_curto.endswith("…")
    assert len(rotulo_curto) <= 24

    # Destino (prioridade 30) e Marco (prioridade 10) sobrepostos no zoom out:
    # apenas o Destino exibe texto; porém quando o Marco entra em hover (forcar_visivel=True), aparece!
    c_destino = CandidatoRotuloTela(
        id_item="dest:0",
        prioridade=30,
        ordem_estavel=0,
        caixa_pino_px=QRectF(100, 100, 12, 12),
        caixa_rotulo_px=QRectF(114, 94, 90, 18),
    )
    c_marco_colidente = CandidatoRotuloTela(
        id_item="marco:0",
        prioridade=10,
        ordem_estavel=1,
        caixa_pino_px=QRectF(105, 104, 12, 12),
        caixa_rotulo_px=QRectF(119, 98, 110, 18),
    )
    c_afastado = CandidatoRotuloTela(
        id_item="dest:1",
        prioridade=30,
        ordem_estavel=2,
        caixa_pino_px=QRectF(300, 300, 12, 12),
        caixa_rotulo_px=QRectF(314, 294, 80, 18),
    )

    visiveis = resolver_visibilidade_rotulos_sem_colisao(
        [c_marco_colidente, c_destino, c_afastado]
    )
    assert visiveis == {"dest:0", "dest:1"}

    c_marco_hover = CandidatoRotuloTela(
        id_item="marco:0",
        prioridade=100,
        ordem_estavel=1,
        caixa_pino_px=QRectF(105, 104, 12, 12),
        caixa_rotulo_px=QRectF(119, 98, 110, 18),
        forcar_visivel=True,
    )
    visiveis_hover = resolver_visibilidade_rotulos_sem_colisao(
        [c_marco_hover, c_destino, c_afastado]
    )
    assert "marco:0" in visiveis_hover
