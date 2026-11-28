# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Canvas geográfico interativo compartilhado entre a Aba Navegação e o Wizard GPX."""

from __future__ import annotations

import math
import uuid
from collections import Counter
from collections.abc import Sequence
from enum import Enum
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsPathItem,
    QGraphicsPixmapItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QWidget,
)

from aresta_api.proto.generated import croqui_pb2
from editor.controllers.navegacao_controller import NavegacaoController
from editor.core.provedor_tiles_satelite import limites_graus_tile_xyz, listar_tiles_envelope
from editor.core.spline_catmull_rom import Ponto2D
from editor.core.topologia_2d import (
    AlvoSnap2D,
    calcular_snap_2d,
    polilinha_intersecta_caixa_2d,
    ponto_em_caixa_2d,
    projetar_ponto_em_segmento_2d,
)
from geoespacial.extrator_contexto_osm import decodificar_deltas_e7


class ModoFerramentaNavegacao(Enum):
    """Modos interativos do `CanvasGeograficoNavegacao`."""

    SELECIONAR_MOVER = "selecionar_mover"
    DESENHAR_TRILHA = "desenhar_trilha"
    DIVIDIR_TESOURA = "dividir_tesoura"
    ADICIONAR_ESTACIONAMENTO = "adicionar_estacionamento"
    ADICIONAR_DESTINO = "adicionar_destino"
    ADICIONAR_MARCO = "adicionar_marco"


_CORES_MODALIDADE: dict[int, tuple[str, Qt.PenStyle, float]] = {
    croqui_pb2.ModalidadeTrecho.ESTRADA_PAVIMENTADA: ("#495057", Qt.PenStyle.SolidLine, 3.6),
    croqui_pb2.ModalidadeTrecho.ESTRADA_TERRA: ("#8d6e63", Qt.PenStyle.SolidLine, 3.2),
    croqui_pb2.ModalidadeTrecho.ESTRADA_4X4: ("#a1887f", Qt.PenStyle.DashLine, 3.0),
    croqui_pb2.ModalidadeTrecho.TRILHA_FACIL: ("#d97706", Qt.PenStyle.SolidLine, 2.8),
    croqui_pb2.ModalidadeTrecho.TRILHA_INGREME: ("#dc2626", Qt.PenStyle.DashLine, 2.8),
    croqui_pb2.ModalidadeTrecho.TREPA_PEDRA_CABO: ("#9333ea", Qt.PenStyle.DotLine, 3.0),
    croqui_pb2.ModalidadeTrecho.RAPEL: ("#0284c7", Qt.PenStyle.DashDotLine, 3.0),
}


class CanvasGeograficoNavegacao(QGraphicsView):
    """
    Motor visual e topológico em projeção plana métrica centrada no Pico (`1 unidade = 1 metro`),
    compartilhado entre a `PaginaNavegacao` e o `DialogoWizardIntegracaoGpx`.
    """

    selecao_alterada = Signal()

    def __init__(
        self,
        controller: NavegacaoController,
        *,
        indice_pico: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._cena = QGraphicsScene(self)
        self.setScene(self._cena)
        self.controller: NavegacaoController = controller
        self.indice_pico: int = indice_pico

        self.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.setBackgroundBrush(QBrush(QColor("#f4f6f8")))
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)

        self._lat_ref_e7, self._lon_ref_e7 = self._determinar_referencia_e7()
        self._escala_y = (math.pi / 180.0) * 6371000.0 / 10_000_000.0
        fator_lon = max(0.05, math.cos(math.radians(self._lat_ref_e7 / 10_000_000.0)))
        self._escala_x = self._escala_y * fator_lon

        self.exibir_osm: bool = True
        self.exibir_curvas: bool = True
        self.exibir_satelite: bool = False
        self._mapa_referencia: croqui_pb2.MapaNavegacaoPico | None = None
        self._provedor_satelite: Any = None
        self._modo: ModoFerramentaNavegacao = ModoFerramentaNavegacao.SELECIONAR_MOVER
        self._alvo_uid_pendente_destino: str = ""

        # Estado de seleção múltipla
        self.trechos_selecionados: set[int] = set()
        self.vertices_selecionados: set[tuple[int, int]] = set()
        self.estacionamentos_selecionados: set[int] = set()
        self.destinos_selecionados: set[int] = set()
        self.marcos_selecionados: set[int] = set()

        # Estado efêmero de interação
        self._rascunho_trilha: list[tuple[int, int]] = []
        self._arrastando_vertice: tuple[int, int, str] | None = None
        self._inicio_caixa_rubber: QPointF | None = None
        self._item_caixa_rubber: QGraphicsRectItem | None = None
        self._item_mira_snap: QGraphicsEllipseItem | None = None
        self._panning_origem: QPointF | None = None

        self.controller.model.dado_alterado.connect(self._ao_modelo_alterado)
        self.controller.model.oneof_alterado.connect(self._ao_modelo_alterado)
        self.controller.model.repeated_adicionado.connect(self._ao_modelo_alterado)
        self.controller.model.repeated_removido.connect(self._ao_modelo_alterado)
        self.reconstruir_cena()

    def _determinar_referencia_e7(self) -> tuple[int, int]:
        croqui = self.controller.model.obter_croqui_readonly()
        if 0 <= self.indice_pico < len(croqui.picos):
            pico = croqui.picos[self.indice_pico]
            if pico.HasField("localizacao") and (
                pico.localizacao.latitude != 0 or pico.localizacao.longitude != 0
            ):
                return int(pico.localizacao.latitude), int(pico.localizacao.longitude)
            mapa = self.controller.obter_mapa_navegacao(self.indice_pico)
            if mapa.trechos and mapa.trechos[0].pontos:
                p0 = mapa.trechos[0].pontos[0]
                return int(p0.latitude), int(p0.longitude)
        return -200800000, -443200000

    def definir_indice_pico(self, indice_pico: int) -> None:
        """Alterna o pico ativo renderizado pelo canvas."""
        self.indice_pico = indice_pico
        self._lat_ref_e7, self._lon_ref_e7 = self._determinar_referencia_e7()
        fator_lon = max(0.05, math.cos(math.radians(self._lat_ref_e7 / 10_000_000.0)))
        self._escala_x = self._escala_y * fator_lon
        self.limpar_selecao()
        self.reconstruir_cena()
        self.enquadrar_tudo()

    def e7_para_cena(self, lat_e7: int, lon_e7: int) -> QPointF:
        """Converte coordenadas inteiras `E7` para metros planares na cena (`Y` norte para cima)."""
        x = (lat_lon_x := (lon_e7 - self._lon_ref_e7) * self._escala_x)
        _ = lat_lon_x
        y = -((lat_e7 - self._lat_ref_e7) * self._escala_y)
        return QPointF(x, y)

    def cena_para_e7(self, pt: QPointF) -> tuple[int, int]:
        """Converte ponto da cena em metros de volta para par inteiro `(latitude_e7, longitude_e7)`."""
        lat_e7 = self._lat_ref_e7 + round((-pt.y()) / self._escala_y)
        lon_e7 = self._lon_ref_e7 + round(pt.x() / self._escala_x)
        return lat_e7, lon_e7

    def definir_mapa_referencia_esmaecido(
        self,
        mapa_referencia: croqui_pb2.MapaNavegacaoPico | None,
    ) -> None:
        """Define um grafo pré-existente renderizado a `40%` de opacidade sob a cena (*staging*)."""
        self._mapa_referencia = mapa_referencia
        self.reconstruir_cena()

    def definir_provedor_satelite(self, provedor: Any) -> None:
        """Conecta provedor de tiles de satélite BYOK."""
        if self._provedor_satelite is not None:
            self._provedor_satelite.tile_carregado.disconnect(self._ao_tile_satelite_recebido)
        self._provedor_satelite = provedor
        if provedor is not None:
            provedor.tile_carregado.connect(self._ao_tile_satelite_recebido)

    def _ao_tile_satelite_recebido(
        self,
        _z: int,
        _x: int,
        _y: int,
        _dados: bytes,
    ) -> None:
        if self.exibir_satelite:
            self.reconstruir_cena()

    def definir_visibilidade_camadas(
        self,
        *,
        osm: bool | None = None,
        curvas: bool | None = None,
        satelite: bool | None = None,
    ) -> None:
        """Atualiza os toggles das camadas cartográficas de fundo."""
        if osm is not None:
            self.exibir_osm = osm
        if curvas is not None:
            self.exibir_curvas = curvas
        if satelite is not None:
            self.exibir_satelite = satelite
        self.reconstruir_cena()

    def definir_modo_ferramenta(self, modo: ModoFerramentaNavegacao) -> None:
        """Altera a ferramenta ativa limpando rascunho em andamento."""
        self._modo = modo
        self._rascunho_trilha.clear()
        self.reconstruir_cena()

    def preparar_adicao_destino(self, alvo_uid: str) -> None:
        """Ativa o modo `ADICIONAR_DESTINO` pré-vinculado ao `alvo_uid` informado."""
        self._alvo_uid_pendente_destino = alvo_uid
        self.definir_modo_ferramenta(ModoFerramentaNavegacao.ADICIONAR_DESTINO)

    def possui_selecao(self) -> bool:
        return bool(
            self.trechos_selecionados
            or self.vertices_selecionados
            or self.estacionamentos_selecionados
            or self.destinos_selecionados
            or self.marcos_selecionados
        )

    def limpar_selecao(self) -> None:
        self.trechos_selecionados.clear()
        self.vertices_selecionados.clear()
        self.estacionamentos_selecionados.clear()
        self.destinos_selecionados.clear()
        self.marcos_selecionados.clear()
        self.selecao_alterada.emit()

    def selecionar_trechos(self, indices: Sequence[int]) -> None:
        """Seleciona programaticamente os trechos informados."""
        self.limpar_selecao()
        self.trechos_selecionados.update(indices)
        self.reconstruir_cena()
        self.selecao_alterada.emit()

    def centralizar_em_e7(self, lat_e7: int, lon_e7: int) -> None:
        self.centerOn(self.e7_para_cena(lat_e7, lon_e7))

    def enquadrar_tudo(self) -> None:
        ret = self.scene().itemsBoundingRect()
        if not ret.isEmpty() and ret.width() > 1.0 and ret.height() > 1.0:
            margem = max(25.0, 0.12 * max(ret.width(), ret.height()))
            self.fitInView(
                ret.adjusted(-margem, -margem, margem, margem),
                Qt.AspectRatioMode.KeepAspectRatio,
            )

    def _ao_modelo_alterado(self, *_args: Any) -> None:
        self.reconstruir_cena()

    def _caminho_qpath(self, coords_e7: Sequence[tuple[int, int]]) -> QPainterPath:
        caminho = QPainterPath()
        p0 = self.e7_para_cena(coords_e7[0][0], coords_e7[0][1])
        caminho.moveTo(p0)
        for la, lo in coords_e7[1:]:
            caminho.lineTo(self.e7_para_cena(la, lo))
        return caminho

    def _envelope_cena_graus(
        self,
        mapa: croqui_pb2.MapaNavegacaoPico,
    ) -> tuple[float, float, float, float]:
        lats: list[int] = [self._lat_ref_e7]
        lons: list[int] = [self._lon_ref_e7]
        for tr in mapa.trechos:
            for p in tr.pontos:
                lats.append(p.latitude)
                lons.append(p.longitude)
        if mapa.HasField("base_vetorial") and mapa.base_vetorial.WhichOneof("arquivo") == "conteudo":
            env = mapa.base_vetorial.conteudo.envelope
            if env.min_latitude_e7 != 0 or env.max_latitude_e7 != 0:
                lats.extend([env.min_latitude_e7, env.max_latitude_e7])
                lons.extend([env.min_longitude_e7, env.max_longitude_e7])
        min_lat = (min(lats) - 30000) / 10_000_000.0
        max_lat = (max(lats) + 30000) / 10_000_000.0
        min_lon = (min(lons) - 30000) / 10_000_000.0
        max_lon = (max(lons) + 30000) / 10_000_000.0
        return min_lat, min_lon, max_lat, max_lon

    def _desenhar_camada_satelite(
        self,
        cena: QGraphicsScene,
        mapa: croqui_pb2.MapaNavegacaoPico,
    ) -> None:
        if (
            not self.exibir_satelite
            or self._provedor_satelite is None
            or not self._provedor_satelite.possui_chave_configurada()
        ):
            return
        min_lat, min_lon, max_lat, max_lon = self._envelope_cena_graus(mapa)
        tiles = listar_tiles_envelope(min_lat, min_lon, max_lat, max_lon, zoom=15)[:36]
        for z, tx, ty in tiles:
            dados = self._provedor_satelite.obter_tile_em_cache(z, tx, ty)
            if dados is None:
                self._provedor_satelite.solicitar_tile_assincrono(z, tx, ty)
                continue
            pix = QPixmap()
            if pix.loadFromData(dados):
                sul, oeste, norte, leste = limites_graus_tile_xyz(z, tx, ty)
                sup_esq = self.e7_para_cena(round(norte * 10_000_000.0), round(oeste * 10_000_000.0))
                inf_dir = self.e7_para_cena(round(sul * 10_000_000.0), round(leste * 10_000_000.0))
                larg_m = max(1.0, inf_dir.x() - sup_esq.x())
                alt_m = max(1.0, inf_dir.y() - sup_esq.y())
                item_pix = QGraphicsPixmapItem(pix)
                item_pix.setPos(sup_esq)
                item_pix.setTransform(
                    item_pix.transform().scale(larg_m / pix.width(), alt_m / pix.height())
                )
                item_pix.setZValue(-50.0)
                cena.addItem(item_pix)

    def _desenhar_base_vetorial(
        self,
        cena: QGraphicsScene,
        base: croqui_pb2.BaseContextoVetorial,
    ) -> None:
        if self.exibir_osm:
            cores_pol: dict[int, QColor] = {
                int(croqui_pb2.CategoriaFeicaoOsm.AGUA): QColor(147, 197, 253, 110),
                int(croqui_pb2.CategoriaFeicaoOsm.MATA_VEGETACAO): QColor(187, 247, 208, 85),
                int(croqui_pb2.CategoriaFeicaoOsm.ROCHA_FALECIA): QColor(214, 211, 209, 120),
                int(croqui_pb2.CategoriaFeicaoOsm.LIMITE_PARQUE): QColor(167, 243, 208, 45),
            }
            for pol in base.poligonos:
                pts = decodificar_deltas_e7(
                    pol.lat_inicial_e7, pol.lon_inicial_e7, pol.deltas_lat_lon_e7
                )
                qpol = QPolygonF([self.e7_para_cena(la, lo) for la, lo in pts])
                item_p = QGraphicsPolygonItem(qpol)
                cor_f = cores_pol.get(int(pol.categoria), QColor(226, 232, 240, 80))
                item_p.setBrush(QBrush(cor_f))
                item_p.setPen(QPen(cor_f.darker(125), 0.8))
                item_p.setZValue(-35.0)
                cena.addItem(item_p)

            for lin in base.feicoes_lineares:
                pts = decodificar_deltas_e7(
                    lin.lat_inicial_e7, lin.lon_inicial_e7, lin.deltas_lat_lon_e7
                )
                item_l = QGraphicsPathItem(self._caminho_qpath(pts))
                if lin.categoria == croqui_pb2.CategoriaFeicaoOsm.HIDROGRAFIA:
                    caneta = QPen(QColor("#38bdf8"), 1.8)
                elif lin.categoria == croqui_pb2.CategoriaFeicaoOsm.VIA_PAVIMENTADA:
                    caneta = QPen(QColor("#94a3b8"), 2.4)
                else:
                    caneta = QPen(QColor("#cbd5e1"), 1.4, Qt.PenStyle.DashLine)
                caneta.setCosmetic(True)
                item_l.setPen(caneta)
                item_l.setZValue(-30.0)
                cena.addItem(item_l)

        if self.exibir_curvas:
            for curva in base.curvas_nivel:
                pts = decodificar_deltas_e7(
                    curva.lat_inicial_e7, curva.lon_inicial_e7, curva.deltas_lat_lon_e7
                )
                item_c = QGraphicsPathItem(self._caminho_qpath(pts))
                cor_c = QColor("#b45309") if curva.mestra else QColor("#d97706")
                cor_c.setAlpha(155 if curva.mestra else 80)
                caneta_c = QPen(cor_c, 1.5 if curva.mestra else 0.8)
                caneta_c.setCosmetic(True)
                item_c.setPen(caneta_c)
                item_c.setZValue(-20.0)
                cena.addItem(item_c)

    def reconstruir_cena(self) -> None:
        """Renderiza todas as camadas ativas e elementos do grafo na `QGraphicsScene`."""
        cena = self.scene()
        cena.clear()
        self._item_caixa_rubber = None
        self._item_mira_snap = None

        croqui = self.controller.model.obter_croqui_readonly()
        if not (0 <= self.indice_pico < len(croqui.picos)):
            return
        mapa = self.controller.obter_mapa_navegacao(self.indice_pico)
        self._desenhar_camada_satelite(cena, mapa)

        if mapa.HasField("base_vetorial") and mapa.base_vetorial.WhichOneof("arquivo") == "conteudo":
            self._desenhar_base_vetorial(cena, mapa.base_vetorial.conteudo)

        # Grafo pré-existente esmaecido (40% opaco no Wizard de Staging)
        if self._mapa_referencia is not None:
            for tr_ref in self._mapa_referencia.trechos:
                pts_r = [(p.latitude, p.longitude) for p in tr_ref.pontos]
                if len(pts_r) >= 2:
                    item_r = QGraphicsPathItem(self._caminho_qpath(pts_r))
                    cor_r = QColor("#64748b")
                    cor_r.setAlpha(102)
                    pen_r = QPen(cor_r, 2.2)
                    pen_r.setCosmetic(True)
                    item_r.setPen(pen_r)
                    item_r.setZValue(-10.0)
                    cena.addItem(item_r)

        # Contagem de grau das extremidades para destacar bifurcações conectadas
        grau_nos: Counter[tuple[int, int]] = Counter()
        for tr in mapa.trechos:
            if len(tr.pontos) >= 2:
                grau_nos[(tr.pontos[0].latitude, tr.pontos[0].longitude)] += 1
                grau_nos[(tr.pontos[-1].latitude, tr.pontos[-1].longitude)] += 1

        for idx_t, tr in enumerate(mapa.trechos):
            pts = [(p.latitude, p.longitude) for p in tr.pontos]
            cor_hex, estilo, larg = _CORES_MODALIDADE.get(
                int(tr.modalidade),
                ("#d97706", Qt.PenStyle.SolidLine, 2.8),
            )
            selecionado = idx_t in self.trechos_selecionados
            caneta = QPen(
                QColor("#2563eb") if selecionado else QColor(cor_hex),
                larg + (1.6 if selecionado else 0.0),
                estilo,
            )
            caneta.setCosmetic(True)
            item_tr = QGraphicsPathItem(self._caminho_qpath(pts))
            item_tr.setPen(caneta)
            item_tr.setZValue(10.0)
            cena.addItem(item_tr)

            # Seta direcional em trechos unidirecionais / rapel
            if (
                tr.modalidade == croqui_pb2.ModalidadeTrecho.RAPEL
                or tr.sentido == croqui_pb2.SentidoTrecho.APENAS_ORIGEM_DESTINO
            ):
                meio_idx = len(pts) // 2
                pa = self.e7_para_cena(*pts[meio_idx - 1])
                pb = self.e7_para_cena(*pts[meio_idx])
                seta = QGraphicsSimpleTextItem("▶")
                seta.setBrush(QBrush(QColor(cor_hex)))
                seta.setPos(0.5 * (pa.x() + pb.x()), 0.5 * (pa.y() + pb.y()))
                seta.setFlag(QGraphicsSimpleTextItem.GraphicsItemFlag.ItemIgnoresTransformations)
                seta.setZValue(12.0)
                cena.addItem(seta)

            for idx_v, (la, lo) in enumerate(pts):
                pt_c = self.e7_para_cena(la, lo)
                eh_bif = idx_v in (0, len(pts) - 1) and grau_nos[(la, lo)] >= 2
                raio = 5.0 if eh_bif else 3.2
                v_sel = (idx_t, idx_v) in self.vertices_selecionados
                el = QGraphicsEllipseItem(-raio, -raio, raio * 2.0, raio * 2.0)
                el.setPos(pt_c)
                el.setBrush(
                    QBrush(
                        QColor("#2563eb")
                        if v_sel
                        else (QColor("#ffffff") if eh_bif else QColor(cor_hex))
                    )
                )
                pen_v = QPen(QColor("#0f172a"), 1.5 if eh_bif else 1.0)
                pen_v.setCosmetic(True)
                el.setPen(pen_v)
                el.setFlag(QGraphicsEllipseItem.GraphicsItemFlag.ItemIgnoresTransformations)
                el.setZValue(15.0)
                cena.addItem(el)

        # Estacionamentos, Destinos e Marcos
        for idx_e, est in enumerate(mapa.estacionamentos):
            self._adicionar_marcador(
                cena,
                est.localizacao.latitude,
                est.localizacao.longitude,
                f"P {est.nome}",
                "#1d4ed8",
                idx_e in self.estacionamentos_selecionados,
                20.0,
            )
        for idx_d, dest in enumerate(mapa.destinos):
            conflito_d = len(dest.variantes_conflito) > 0
            self._adicionar_marcador(
                cena,
                dest.localizacao.latitude,
                dest.localizacao.longitude,
                f"{'⚠ ' if conflito_d else ''}🧗 {dest.alvo_uid[:6]}",
                "#dc2626" if conflito_d else "#15803d",
                idx_d in self.destinos_selecionados,
                22.0,
            )
        for idx_m, marco in enumerate(mapa.marcos):
            conflito_m = len(marco.variantes_conflito) > 0
            self._adicionar_marcador(
                cena,
                marco.localizacao.latitude,
                marco.localizacao.longitude,
                f"{'⚠ ' if conflito_m else '◆ '}{marco.titulo}",
                "#dc2626" if conflito_m else "#b45309",
                idx_m in self.marcos_selecionados,
                24.0,
            )

        # Rascunho ativo de desenho de trilha
        if len(self._rascunho_trilha) >= 1:
            if len(self._rascunho_trilha) >= 2:
                item_rasc = QGraphicsPathItem(self._caminho_qpath(self._rascunho_trilha))
                pen_d = QPen(QColor("#0284c7"), 2.5, Qt.PenStyle.DashLine)
                pen_d.setCosmetic(True)
                item_rasc.setPen(pen_d)
                item_rasc.setZValue(30.0)
                cena.addItem(item_rasc)

    def _adicionar_marcador(
        self,
        cena: QGraphicsScene,
        lat_e7: int,
        lon_e7: int,
        rotulo: str,
        cor_hex: str,
        selecionado: bool,
        z_val: float,
    ) -> None:
        pos = self.e7_para_cena(lat_e7, lon_e7)
        pino = QGraphicsEllipseItem(-6.0, -6.0, 12.0, 12.0)
        pino.setPos(pos)
        pino.setBrush(QBrush(QColor("#2563eb") if selecionado else QColor(cor_hex)))
        pino.setPen(QPen(QColor("#ffffff"), 1.8))
        pino.setFlag(QGraphicsEllipseItem.GraphicsItemFlag.ItemIgnoresTransformations)
        pino.setZValue(z_val)
        cena.addItem(pino)

        txt = QGraphicsSimpleTextItem(rotulo)
        txt.setPos(pos + QPointF(8.0, -8.0))
        txt.setBrush(QBrush(QColor("#0f172a")))
        txt.setFlag(QGraphicsSimpleTextItem.GraphicsItemFlag.ItemIgnoresTransformations)
        txt.setZValue(z_val + 0.5)
        cena.addItem(txt)

    def _coletar_alvos_snap(self, ignorar_trecho: int = -1) -> list[AlvoSnap2D]:
        mapa = self.controller.obter_mapa_navegacao(self.indice_pico)
        alvos: list[AlvoSnap2D] = []
        for idx_t, tr in enumerate(mapa.trechos):
            if idx_t == ignorar_trecho:
                continue
            pts_2d = tuple(
                Ponto2D(
                    self.e7_para_cena(p.latitude, p.longitude).x(),
                    self.e7_para_cena(p.latitude, p.longitude).y(),
                )
                for p in tr.pontos
            )
            if pts_2d:
                alvos.append(AlvoSnap2D(id_alvo=f"trecho:{idx_t}", pontos=pts_2d, eh_polilinha=True))
        for idx_e, est in enumerate(mapa.estacionamentos):
            pc = self.e7_para_cena(est.localizacao.latitude, est.localizacao.longitude)
            alvos.append(
                AlvoSnap2D(id_alvo=f"est:{idx_e}", pontos=(Ponto2D(pc.x(), pc.y()),), eh_polilinha=False)
            )
        return alvos

    def _calcular_snap_cena(
        self,
        pt_cena: QPointF,
        *,
        alt_pressionado: bool = False,
        ignorar_trecho: int = -1,
    ) -> tuple[int, int]:
        escala_px = max(0.05, abs(self.transform().m11()))
        raio_metros = 14.0 / escala_px
        res = calcular_snap_2d(
            Ponto2D(pt_cena.x(), pt_cena.y()),
            self._coletar_alvos_snap(ignorar_trecho=ignorar_trecho),
            raio_snap=raio_metros,
            snap_ativo=not alt_pressionado,
        )
        return self.cena_para_e7(QPointF(res.coordenada.x, res.coordenada.y))

    def _localizar_vertice_proximo(self, pos_view: QPointF) -> tuple[int, int] | None:
        mapa = self.controller.obter_mapa_navegacao(self.indice_pico)
        melhor_d = 14.0
        achado: tuple[int, int] | None = None
        for idx_t, tr in enumerate(mapa.trechos):
            for idx_v, p in enumerate(tr.pontos):
                pv = QPointF(self.mapFromScene(self.e7_para_cena(p.latitude, p.longitude)))
                d = math.hypot(pv.x() - pos_view.x(), pv.y() - pos_view.y())
                if d <= melhor_d:
                    melhor_d = d
                    achado = (idx_t, idx_v)
        return achado

    def _localizar_segmento_proximo(
        self,
        pt_cena: QPointF,
    ) -> tuple[int, int, tuple[int, int]] | None:
        mapa = self.controller.obter_mapa_navegacao(self.indice_pico)
        escala_px = max(0.05, abs(self.transform().m11()))
        limiar_m = 16.0 / escala_px
        p2d = Ponto2D(pt_cena.x(), pt_cena.y())
        melhor_d = limiar_m
        melhor: tuple[int, int, tuple[int, int]] | None = None
        for idx_t, tr in enumerate(mapa.trechos):
            pts_c = [self.e7_para_cena(p.latitude, p.longitude) for p in tr.pontos]
            for idx_s in range(len(pts_c) - 1):
                proj, _, d = projetar_ponto_em_segmento_2d(
                    p2d,
                    Ponto2D(pts_c[idx_s].x(), pts_c[idx_s].y()),
                    Ponto2D(pts_c[idx_s + 1].x(), pts_c[idx_s + 1].y()),
                )
                if d <= melhor_d:
                    melhor_d = d
                    melhor = (idx_t, idx_s, self.cena_para_e7(QPointF(proj.x, proj.y)))
        return melhor

    def finalizar_desenho_trilha(self) -> None:
        """Comita o rascunho de trilha atual via `NavegacaoController` se possuir >= 2 pontos."""
        if len(self._rascunho_trilha) >= 2:
            pts = list(self._rascunho_trilha)
            self._rascunho_trilha.clear()
            self.controller.adicionar_trecho(self.indice_pico, pts, nome="Nova Trilha")
        else:
            self._rascunho_trilha.clear()
            self.reconstruir_cena()

    def excluir_selecao_atual(self) -> None:
        """Deleta atomicamente todos os elementos atualmente selecionados."""
        if not self.possui_selecao():
            return
        self.controller.excluir_selecao_em_lote(
            self.indice_pico,
            indices_trechos=sorted(self.trechos_selecionados),
            vertices_trechos=sorted(self.vertices_selecionados),
            indices_estacionamentos=sorted(self.estacionamentos_selecionados),
            indices_destinos=sorted(self.destinos_selecionados),
            indices_marcos=sorted(self.marcos_selecionados),
        )
        self.limpar_selecao()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning_origem = event.position()
            return

        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return

        pos_view = event.position()
        pt_cena = self.mapToScene(pos_view.toPoint())
        alt_ativo = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)
        shift_ativo = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)

        if self._modo == ModoFerramentaNavegacao.DESENHAR_TRILHA:
            coord_snap = self._calcular_snap_cena(pt_cena, alt_pressionado=alt_ativo)
            self._rascunho_trilha.append(coord_snap)
            self.reconstruir_cena()
            return

        if self._modo == ModoFerramentaNavegacao.DIVIDIR_TESOURA:
            achado_seg = self._localizar_segmento_proximo(pt_cena)
            if achado_seg is not None:
                idx_t, idx_s, corte_e7 = achado_seg
                self.controller.dividir_trecho(self.indice_pico, idx_t, idx_s, corte_e7)
            return

        if self._modo == ModoFerramentaNavegacao.ADICIONAR_ESTACIONAMENTO:
            coord_e = self._calcular_snap_cena(pt_cena, alt_pressionado=alt_ativo)
            self.controller.adicionar_estacionamento(self.indice_pico, coord_e)
            self.definir_modo_ferramenta(ModoFerramentaNavegacao.SELECIONAR_MOVER)
            return

        if self._modo == ModoFerramentaNavegacao.ADICIONAR_DESTINO:
            coord_d = self._calcular_snap_cena(pt_cena, alt_pressionado=alt_ativo)
            if self._alvo_uid_pendente_destino:
                self.controller.adicionar_destino(
                    self.indice_pico, self._alvo_uid_pendente_destino, coord_d
                )
            self.definir_modo_ferramenta(ModoFerramentaNavegacao.SELECIONAR_MOVER)
            return

        if self._modo == ModoFerramentaNavegacao.ADICIONAR_MARCO:
            coord_m = self._calcular_snap_cena(pt_cena, alt_pressionado=alt_ativo)
            self.controller.adicionar_marco(self.indice_pico, coord_m)
            self.definir_modo_ferramenta(ModoFerramentaNavegacao.SELECIONAR_MOVER)
            return

        # Modo SELECIONAR_MOVER
        vert = self._localizar_vertice_proximo(pos_view)
        if vert is not None:
            if not shift_ativo:
                self.limpar_selecao()
            self.vertices_selecionados.add(vert)
            self.trechos_selecionados.add(vert[0])
            self._arrastando_vertice = (vert[0], vert[1], f"drag_{uuid.uuid4().hex}")
            self.reconstruir_cena()
            self.selecao_alterada.emit()
            return

        seg = self._localizar_segmento_proximo(pt_cena)
        if seg is not None:
            if not shift_ativo:
                self.limpar_selecao()
            if seg[0] in self.trechos_selecionados and shift_ativo:
                self.trechos_selecionados.remove(seg[0])
            else:
                self.trechos_selecionados.add(seg[0])
            self.reconstruir_cena()
            self.selecao_alterada.emit()
            return

        if not shift_ativo:
            self.limpar_selecao()
        self._inicio_caixa_rubber = pt_cena
        self._item_caixa_rubber = QGraphicsRectItem(QRectF(pt_cena, pt_cena))
        self._item_caixa_rubber.setBrush(QBrush(QColor(37, 99, 235, 35)))
        pen_rb = QPen(QColor("#2563eb"), 1.2, Qt.PenStyle.DashLine)
        pen_rb.setCosmetic(True)
        self._item_caixa_rubber.setPen(pen_rb)
        self._item_caixa_rubber.setZValue(60.0)
        self.scene().addItem(self._item_caixa_rubber)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._panning_origem is not None:
            delta = event.position() - self._panning_origem
            self._panning_origem = event.position()
            self.horizontalScrollBar().setValue(
                self.horizontalScrollBar().value() - round(delta.x())
            )
            self.verticalScrollBar().setValue(
                self.verticalScrollBar().value() - round(delta.y())
            )
            return

        pt_cena = self.mapToScene(event.position().toPoint())
        alt_ativo = bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)

        if self._arrastando_vertice is not None:
            idx_t, idx_v, sessao = self._arrastando_vertice
            nova_e7 = self._calcular_snap_cena(
                pt_cena,
                alt_pressionado=alt_ativo,
                ignorar_trecho=idx_t,
            )
            self.controller.mover_vertice_trecho(
                self.indice_pico,
                idx_t,
                idx_v,
                nova_e7,
                mover_conectados=not alt_ativo,
                pode_mesclar=True,
                session_id=sessao,
            )
            return

        if self._inicio_caixa_rubber is not None and self._item_caixa_rubber is not None:
            ret = QRectF(self._inicio_caixa_rubber, pt_cena).normalized()
            self._item_caixa_rubber.setRect(ret)
            return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning_origem = None
            return

        if self._arrastando_vertice is not None:
            self._arrastando_vertice = None
            return

        if self._inicio_caixa_rubber is not None:
            pt_fim = self.mapToScene(event.position().toPoint())
            ret = QRectF(self._inicio_caixa_rubber, pt_fim).normalized()
            self._inicio_caixa_rubber = None
            if ret.width() > 1.0 or ret.height() > 1.0:
                self._selecionar_elementos_na_caixa(
                    (ret.left(), ret.top(), ret.right(), ret.bottom())
                )
            self.reconstruir_cena()
            self.selecao_alterada.emit()
            return

        super().mouseReleaseEvent(event)

    def _selecionar_elementos_na_caixa(
        self,
        caixa: tuple[float, float, float, float],
    ) -> None:
        mapa = self.controller.obter_mapa_navegacao(self.indice_pico)
        for idx_t, tr in enumerate(mapa.trechos):
            pts_2d = [
                Ponto2D(
                    self.e7_para_cena(p.latitude, p.longitude).x(),
                    self.e7_para_cena(p.latitude, p.longitude).y(),
                )
                for p in tr.pontos
            ]
            if polilinha_intersecta_caixa_2d(pts_2d, caixa):
                self.trechos_selecionados.add(idx_t)
            for idx_v, p2 in enumerate(pts_2d):
                if ponto_em_caixa_2d(p2, caixa):
                    self.vertices_selecionados.add((idx_t, idx_v))

        for idx_e, est in enumerate(mapa.estacionamentos):
            pc = self.e7_para_cena(est.localizacao.latitude, est.localizacao.longitude)
            if ponto_em_caixa_2d(Ponto2D(pc.x(), pc.y()), caixa):
                self.estacionamentos_selecionados.add(idx_e)
        for idx_d, dest in enumerate(mapa.destinos):
            pc = self.e7_para_cena(dest.localizacao.latitude, dest.localizacao.longitude)
            if ponto_em_caixa_2d(Ponto2D(pc.x(), pc.y()), caixa):
                self.destinos_selecionados.add(idx_d)
        for idx_m, marco in enumerate(mapa.marcos):
            pc = self.e7_para_cena(marco.localizacao.latitude, marco.localizacao.longitude)
            if ponto_em_caixa_2d(Ponto2D(pc.x(), pc.y()), caixa):
                self.marcos_selecionados.add(idx_m)

    def wheelEvent(self, event: QWheelEvent) -> None:
        fator = 1.18 if event.angleDelta().y() > 0 else (1.0 / 1.18)
        self.scale(fator, fator)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.excluir_selecao_atual()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.finalizar_desenho_trilha()
            return
        if event.key() == Qt.Key.Key_Escape:
            self._rascunho_trilha.clear()
            self.definir_modo_ferramenta(ModoFerramentaNavegacao.SELECIONAR_MOVER)
            return
        super().keyPressEvent(event)
