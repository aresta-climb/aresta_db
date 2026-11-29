# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Motor gráfico compartilhado para edição interativa de Splines Centripetal Catmull-Rom,
hit-testing estrito, halos de seleção, rascunhos elásticos e supressão de colisão de rótulos.

Reutilizado tanto pelo Editor de Mapas (`WidgetEditorMapas`) quanto pelo Editor Geográfico
de Navegação (`CanvasGeograficoNavegacao`).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
)
from PySide6.QtWidgets import QGraphicsEllipseItem, QGraphicsPathItem, QGraphicsScene

from editor.core.spline_catmull_rom import (
    Ponto2D,
    converter_pontos_para_bezier,
    sanitizar_pontos,
)


def _normalizar_para_pontos_2d(
    pontos: Sequence[Ponto2D | QPointF | tuple[float, float] | dict[str, Any]],
) -> list[Ponto2D]:
    brutos: list[Ponto2D | tuple[float, float] | dict[str, Any]] = []
    for item in pontos:
        if isinstance(item, QPointF):
            brutos.append(Ponto2D(float(item.x()), float(item.y())))
        else:
            brutos.append(item)
    return sanitizar_pontos(brutos)


def construir_caminho_spline_catmull_rom(
    pontos: Sequence[Ponto2D | QPointF | tuple[float, float] | dict[str, Any]],
    *,
    alfa: float = 0.5,
) -> QPainterPath:
    """
    Constrói um `QPainterPath` cúbico contínuo (Centripetal Catmull-Rom) que passa
    rigorosamente por todos os nós fornecidos.
    """
    pts = _normalizar_para_pontos_2d(pontos)
    caminho = QPainterPath()
    if not pts:
        return caminho
    if len(pts) == 1:
        caminho.moveTo(pts[0].x, pts[0].y)
        return caminho

    segmentos = converter_pontos_para_bezier(pts, alfa=alfa)
    caminho.moveTo(segmentos[0].p0.x, segmentos[0].p0.y)
    for seg in segmentos:
        caminho.cubicTo(seg.c1.x, seg.c1.y, seg.c2.x, seg.c2.y, seg.p3.x, seg.p3.y)
    return caminho


def construir_shape_hit_test_curva(
    caminho: QPainterPath,
    espessura_traco: float,
    *,
    largura_minima: float = 14.0,
    folga_px: float = 8.0,
) -> QPainterPath:
    """
    Gera um envelope clicável restrito à vizinhança imediata do traço da curva,
    impedindo que o vão côncavo interno de curvas abertas capture cliques indevidos.
    """
    if caminho.isEmpty():
        return caminho
    stroker = QPainterPathStroker()
    stroker.setWidth(max(largura_minima, float(espessura_traco) + folga_px))
    stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
    stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return stroker.createStroke(caminho)


def pintar_halo_selecao_curva(
    painter: QPainter,
    caminho: QPainterPath,
    espessura_traco: float,
    *,
    cor_halo: QColor | None = None,
    incremento_largura: float = 6.0,
    cosmetico: bool = False,
) -> None:
    """Desenha um contorno/halo luminoso suave acompanhando a curva selecionada."""
    if caminho.isEmpty():
        return
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    cor = cor_halo if cor_halo is not None else QColor(255, 255, 255, 180)
    pen_halo = QPen(
        cor,
        float(espessura_traco) + incremento_largura,
        Qt.PenStyle.SolidLine,
        Qt.PenCapStyle.RoundCap,
        Qt.PenJoinStyle.RoundJoin,
    )
    pen_halo.setCosmetic(cosmetico)
    painter.setPen(pen_halo)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(caminho)
    painter.restore()


class RascunhoSplineAoVivo:
    """
    Gerencia o desenho interativo de uma nova linha em spline sobre uma `QGraphicsScene`,
    incluindo projeção elástica até o cursor, remoção do último nó e sanitização de duplo-clique.
    """

    def __init__(
        self,
        cena: QGraphicsScene,
        *,
        cor_traco: QColor,
        largura_traco: float = 2.8,
        cosmetico: bool = True,
        z_value: float = 28.0,
        distancia_minima_no: float = 1.0,
    ) -> None:
        self._cena = cena
        self._cor_traco = cor_traco
        self._largura_traco = largura_traco
        self._cosmetico = cosmetico
        self._z_value = z_value
        self._distancia_minima_no = distancia_minima_no

        self.pontos_confirmados: list[QPointF] = []
        self._cursor_elastico: QPointF | None = None
        self._item_caminho: QGraphicsPathItem | None = None
        self._alcas: list[QGraphicsEllipseItem] = []

    @property
    def ativo(self) -> bool:
        return len(self.pontos_confirmados) > 0

    def obter_caminho_atual(self) -> QPainterPath:
        if self._item_caminho is None:
            return QPainterPath()
        return self._item_caminho.path()

    def _garantir_item_caminho(self) -> QGraphicsPathItem:
        if self._item_caminho is None or self._item_caminho.scene() is not self._cena:
            self._item_caminho = QGraphicsPathItem()
            pen = QPen(self._cor_traco, self._largura_traco, Qt.PenStyle.DashLine)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            pen.setCosmetic(self._cosmetico)
            self._item_caminho.setPen(pen)
            self._item_caminho.setBrush(QBrush(Qt.GlobalColor.transparent))
            self._item_caminho.setZValue(self._z_value)
            self._cena.addItem(self._item_caminho)
        return self._item_caminho

    def _atualizar_geometria(self) -> None:
        if not self.pontos_confirmados:
            self.limpar()
            return
        item = self._garantir_item_caminho()
        sequencia = list(self.pontos_confirmados)
        if self._cursor_elastico is not None:
            sequencia.append(self._cursor_elastico)
        item.setPath(construir_caminho_spline_catmull_rom(sequencia))

    def adicionar_ponto(self, ponto_cena: QPointF) -> None:
        """Confirma um novo nó no rascunho ignorando duplicatas consecutivas de duplo-clique."""
        if (
            self.pontos_confirmados
            and math.hypot(
                ponto_cena.x() - self.pontos_confirmados[-1].x(),
                ponto_cena.y() - self.pontos_confirmados[-1].y(),
            )
            < self._distancia_minima_no
        ):
            return
        self.pontos_confirmados.append(QPointF(ponto_cena))
        alca = QGraphicsEllipseItem(-4.5, -4.5, 9.0, 9.0)
        alca.setPos(ponto_cena)
        pen_a = QPen(QColor("#ffffff"), 1.6)
        pen_a.setCosmetic(True)
        alca.setPen(pen_a)
        alca.setBrush(QBrush(self._cor_traco))
        if self._cosmetico:
            alca.setFlag(
                QGraphicsEllipseItem.GraphicsItemFlag.ItemIgnoresTransformations, True
            )
        alca.setZValue(self._z_value + 2.0)
        self._cena.addItem(alca)
        self._alcas.append(alca)
        self._atualizar_geometria()

    def atualizar_cursor_elastico(self, ponto_cursor: QPointF | None) -> None:
        """Projeta em tempo real o próximo segmento da spline até o cursor atual."""
        self._cursor_elastico = QPointF(ponto_cursor) if ponto_cursor is not None else None
        if self.pontos_confirmados:
            self._atualizar_geometria()

    def desfazer_ultimo_ponto(self) -> bool:
        """Remove o último ponto confirmado; retorna `True` se algum ponto foi desfeito."""
        if not self.pontos_confirmados:
            return False
        self.pontos_confirmados.pop()
        alca = self._alcas.pop()
        if alca.scene() is self._cena:
            self._cena.removeItem(alca)
        self._atualizar_geometria()
        return True

    def extrair_pontos_finais(self) -> list[QPointF]:
        """Retorna cópia dos pontos confirmados sanitizados do rascunho."""
        return [QPointF(p) for p in self.pontos_confirmados]

    def limpar(self) -> None:
        """Remove todos os itens temporários do rascunho da cena."""
        self.pontos_confirmados.clear()
        self._cursor_elastico = None
        if self._item_caminho is not None:
            if self._item_caminho.scene() is self._cena:
                self._cena.removeItem(self._item_caminho)
            self._item_caminho = None
        for alca in self._alcas:
            if alca.scene() is self._cena:
                self._cena.removeItem(alca)
        self._alcas.clear()


@dataclass(frozen=True)
class CandidatoRotuloTela:
    """Candidato avaliado pelo resolvedor de colisões de rótulos em coordenadas de tela."""

    id_item: str
    prioridade: int
    ordem_estavel: int
    caixa_pino_px: QRectF
    caixa_rotulo_px: QRectF
    forcar_visivel: bool = False


def truncar_rotulo_mapa(texto: str, limite_chars: int = 26) -> str:
    """Aplica truncamento limpo com reticências para rótulos extensos em repouso no mapa."""
    limpo = texto.strip()
    if len(limpo) <= limite_chars:
        return limpo
    return limpo[: max(1, limite_chars - 1)].rstrip() + "…"


def resolver_visibilidade_rotulos_sem_colisao(
    candidatos: Sequence[CandidatoRotuloTela],
    *,
    margem_colisao_px: float = 3.0,
) -> set[str]:
    """
    Seleciona deterministicamente o subconjunto de rótulos sem sobreposição em espaço de tela,
    garantindo que marcadores prioritários nunca sejam suprimidos por pinos de menor prioridade.
    """
    ordenados = sorted(candidatos, key=lambda c: (-c.prioridade, c.ordem_estavel))
    visiveis: set[str] = set()
    ocupados_aceitos: list[QRectF] = []

    for cand in ordenados:
        caixa_expandida = cand.caixa_rotulo_px.adjusted(
            -margem_colisao_px,
            -margem_colisao_px,
            margem_colisao_px,
            margem_colisao_px,
        )
        if cand.forcar_visivel:
            visiveis.add(cand.id_item)
            ocupados_aceitos.append(caixa_expandida)
            ocupados_aceitos.append(cand.caixa_pino_px)
            continue

        if any(caixa_expandida.intersects(r) for r in ocupados_aceitos):
            ocupados_aceitos.append(cand.caixa_pino_px)
            continue

        visiveis.add(cand.id_item)
        ocupados_aceitos.append(caixa_expandida)
        ocupados_aceitos.append(cand.caixa_pino_px)

    return visiveis
