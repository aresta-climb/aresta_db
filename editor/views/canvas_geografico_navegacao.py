# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Canvas geográfico interativo (`QGraphicsView` + `QGraphicsScene`) da aba `Navegação`.

Responsável por:
- Projeção métrica Equiretangular Local centrada no Pico (`1 unidade de cena = 0.5 metro`),
  preservando proporções angulares reais de trilhas, curvas de nível e tiles de satélite.
- Renderização e desenho interativo em Splines Centripetal Catmull-Rom (`motor_spline_interativa`),
  ocultando alças de vértices intermediários quando o trecho não está selecionado e deformando
  curvas, bifurcações soldadas e pinos em tempo real (`60fps`) durante o arraste sem limpar a cena.
- Seleção direta de pinos e rótulos textuais (`Estacionamento`, `Destino`, `Marco`), menus de
  contexto ricos (`QMenu`) para trechos, nós e marcadores e supressão automática de colisão de
  rótulos (*decluttering*) conforme o zoom e o *hover*.
"""

from __future__ import annotations

import math
from collections import OrderedDict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QContextMenuEvent,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QGraphicsEllipseItem,
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsPixmapItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsSimpleTextItem,
    QGraphicsView,
    QLabel,
    QMenu,
    QWidget,
)

from aresta_api.proto.generated import croqui_pb2
from editor.controllers.navegacao_controller import NavegacaoController
from editor.core.provedor_tiles_satelite import (
    ZOOM_MINIMO_SATELITE,
    calcular_zoom_satelite_viewport,
    limites_graus_tile_xyz,
    listar_tiles_envelope,
)
from editor.core.spline_catmull_rom import Ponto2D, converter_pontos_para_bezier
from editor.core.topologia_2d import (
    AlvoSnap2D,
    TipoSnap2D,
    calcular_snap_2d,
    projetar_ponto_em_segmento_2d,
)
from editor.views.componentes.motor_spline_interativa import (
    CandidatoRotuloTela,
    RascunhoSplineAoVivo,
    construir_caminho_spline_catmull_rom,
    resolver_visibilidade_rotulos_sem_colisao,
    truncar_rotulo_mapa,
)
from geoespacial.extrator_contexto_osm import decodificar_deltas_e7

ESCALA_UNIDADES_POR_METRO = 2.0
RAIO_TERRA_M = 6_371_000.0
MAX_TILES_VIEWPORT_SATELITE = 256
CAPACIDADE_CACHE_PIXMAPS_SATELITE = 512


class ModoFerramentaNavegacao(Enum):
    """Modos de interação direta com o mouse sobre o canvas geográfico."""

    SELECIONAR_MOVER = "selecionar_mover"
    DESENHAR_TRILHA = "desenhar_trilha"
    DIVIDIR_TESOURA = "dividir_tesoura"
    ADICIONAR_ESTACIONAMENTO = "adicionar_estacionamento"
    ADICIONAR_DESTINO = "adicionar_destino"
    ADICIONAR_MARCO = "adicionar_marco"


@dataclass
class _RegistroMarcadorCena:
    """Mantém referências aos itens gráficos de um pino e sua pílula de rótulo na cena."""

    tipo: str
    indice: int
    prioridade_base: int
    ordem_estavel: int
    coord_e7: tuple[int, int]
    pos_cena: QPointF
    z_base: float
    texto_completo: str
    texto_truncado: str
    pino: QGraphicsItem
    pilula: QGraphicsRectItem
    texto: QGraphicsSimpleTextItem
    rotulo_visivel: bool = True


@dataclass
class _EstadoArrasteVertice:
    """Estado transitório do arraste em tempo real (60fps) de um nó ou bifurcação."""

    indice_trecho: int
    indice_vertice: int
    coord_inicial_e7: tuple[int, int]
    eh_extremidade: bool
    pos_press_vp: QPointF
    nova_coord_e7: tuple[int, int]
    moveu: bool = False


@dataclass
class _EstadoArrasteMarcador:
    """Estado transitório do arraste em tempo real (60fps) de um marcador ou rótulo."""

    tipo: str
    indice: int
    coord_inicial_e7: tuple[int, int]
    pos_press_vp: QPointF
    nova_coord_e7: tuple[int, int]
    moveu: bool = False


def _executar_menu_nativo_padrao(
    menu: QMenu,
    pos_global: QPoint,
) -> Any:  # pragma: no cover - loop modal nativo QMenu.exec
    return menu.exec(pos_global)


def _cor_modalidade_trecho(
    modalidade: int,
    sentido: int,
) -> tuple[QColor, Qt.PenStyle]:
    if (
        modalidade == croqui_pb2.ModalidadeTrecho.RAPEL
        or sentido == croqui_pb2.SentidoTrecho.APENAS_ORIGEM_DESTINO
    ):
        return QColor("#dc2626"), Qt.PenStyle.DashLine
    if modalidade == croqui_pb2.ModalidadeTrecho.TREPA_PEDRA_CABO:
        return QColor("#7c3aed"), Qt.PenStyle.SolidLine
    if modalidade == croqui_pb2.ModalidadeTrecho.TRILHA_INGREME:
        return QColor("#92400e"), Qt.PenStyle.SolidLine
    return QColor("#d97706"), Qt.PenStyle.SolidLine


def _avaliar_bezier(
    p0: Ponto2D,
    c1: Ponto2D,
    c2: Ponto2D,
    p3: Ponto2D,
    t: float,
) -> Ponto2D:
    u = 1.0 - t
    x = (
        (u * u * u) * p0.x
        + 3.0 * (u * u) * t * c1.x
        + 3.0 * u * (t * t) * c2.x
        + (t * t * t) * p3.x
    )
    y = (
        (u * u * u) * p0.y
        + 3.0 * (u * u) * t * c1.y
        + 3.0 * u * (t * t) * c2.y
        + (t * t * t) * p3.y
    )
    return Ponto2D(x, y)


class CanvasGeograficoNavegacao(QGraphicsView):
    """Canvas geográfico interativo para curadoria visual do grafo de navegação do Pico."""

    selecao_alterada = Signal()
    coordenada_cursor_alterada = Signal(int, int)

    def __init__(
        self,
        controller: NavegacaoController,
        indice_pico: int = 0,
        parent: QWidget | None = None,
        *,
        capacidade_cache_pixmaps: int = CAPACIDADE_CACHE_PIXMAPS_SATELITE,
    ) -> None:
        super().__init__(parent)
        self._controller = controller
        self._indice_pico = indice_pico
        self._capacidade_cache_pixmaps: int = max(1, capacidade_cache_pixmaps)
        self._cache_pixmaps_satelite: OrderedDict[tuple[str, int, int, int], QPixmap] = (
            OrderedDict()
        )
        self._cena = QGraphicsScene(self)
        self.setScene(self._cena)
        self.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setBackgroundBrush(QBrush(QColor("#f4f6f8")))
        self.setMouseTracking(True)

        self._ancora_lat_e7: int = -200800000
        self._ancora_lon_e7: int = -443200000
        self._atualizar_ancora_pico()

        self.exibir_camada_osm: bool = True
        self.exibir_camada_curvas: bool = True
        self.exibir_camada_satelite: bool = False
        self._provedor_satelite: Any | None = None
        self._itens_satelite: list[QGraphicsPixmapItem] = []
        self._atualizando_camada_satelite: bool = False
        self._atualizacao_satelite_pendente: bool = False
        self._retangulo_enquadramento_conteudo = QRectF()
        self._mapa_referencia_esmaecido: croqui_pb2.MapaNavegacaoPico | None = None
        self._executor_menu_contexto: Callable[[QMenu, QPoint], Any] | None = None

        self.rotulo_atribuicao_satelite = QLabel(self.viewport())
        self.rotulo_atribuicao_satelite.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
        )
        self.rotulo_atribuicao_satelite.setStyleSheet(
            "background-color: rgba(255, 255, 255, 215); color: #1e293b; "
            "border: 1px solid rgba(148, 163, 184, 140); border-radius: 3px; "
            "padding: 2px 6px; font-size: 10px;"
        )
        self.rotulo_atribuicao_satelite.setVisible(False)

        self._modo = ModoFerramentaNavegacao.SELECIONAR_MOVER
        self._alvo_uid_pendente_destino: str = ""
        self.trechos_selecionados: set[int] = set()
        self.vertices_selecionados: set[tuple[int, int]] = set()
        self.estacionamentos_selecionados: set[int] = set()
        self.destinos_selecionados: set[int] = set()
        self.marcos_selecionados: set[int] = set()
        self._marcador_hover: tuple[str, int] | None = None

        self._pontos_rascunho_e7: list[tuple[int, int]] = []
        self._rascunho_spline = RascunhoSplineAoVivo(self._cena, cor_traco=QColor("#0284c7"))
        self._indicador_snap: QGraphicsEllipseItem | None = None
        self._suprimir_contexto_pos_clique_direito: bool = False

        # Índices vivos na cena para deformação 60fps sem scene.clear()
        self._itens_trecho: dict[int, QGraphicsPathItem] = {}
        self._itens_halo_trecho: dict[int, QGraphicsPathItem] = {}
        self._pontos_trecho_cena: dict[int, list[QPointF]] = {}
        self._pontos_trecho_e7: dict[int, list[tuple[int, int]]] = {}
        self._alcas_vertice: dict[tuple[int, int], QGraphicsEllipseItem] = {}
        self._vertices_bifurcacao: set[tuple[int, int]] = set()
        self._itens_marcadores: dict[tuple[str, int], _RegistroMarcadorCena] = {}

        self._arraste_vertice: _EstadoArrasteVertice | None = None
        self._arraste_marcador: _EstadoArrasteMarcador | None = None
        self._panning_origem: QPointF | None = None
        self._panning_botao: Qt.MouseButton | None = None
        self._panning_moveu: bool = False
        self._inicio_caixa_rubber: QPointF | None = None
        self._retangulo_rubber: QGraphicsRectItem | None = None

        self._controller.model.dado_alterado.connect(self._ao_alterar_modelo)
        self._controller.model.oneof_alterado.connect(self._ao_alterar_modelo)
        self.reconstruir_cena()
        self._aplicar_cursor_padrao_modo()

    def _ao_alterar_modelo(self, *_args: object) -> None:
        self.reconstruir_cena()

    def _possui_pico_valido(self) -> bool:
        croqui = self._controller.model.obter_croqui_readonly()
        return 0 <= self._indice_pico < len(croqui.picos)

    def _obter_mapa_seguro(self) -> croqui_pb2.MapaNavegacaoPico:
        if not self._possui_pico_valido():
            return croqui_pb2.MapaNavegacaoPico()
        return self._controller.obter_mapa_navegacao(self._indice_pico)

    def _listar_catalogo_seguro(self) -> list[tuple[str, str, str]]:
        if not self._possui_pico_valido():
            return []
        return self._controller.listar_entidades_catalogo_pico(self._indice_pico)

    # --- Inspeção Pública e Seleção ---

    @property
    def marcador_selecionado(self) -> tuple[str, int] | None:
        """Retorna `(tipo, indice)` quando há exatamente um marcador selecionado."""
        if self.trechos_selecionados:
            return None
        if (
            len(self.destinos_selecionados) == 1
            and not self.estacionamentos_selecionados
            and not self.marcos_selecionados
        ):
            return ("destino", next(iter(self.destinos_selecionados)))
        if (
            len(self.estacionamentos_selecionados) == 1
            and not self.destinos_selecionados
            and not self.marcos_selecionados
        ):
            return ("estacionamento", next(iter(self.estacionamentos_selecionados)))
        if (
            len(self.marcos_selecionados) == 1
            and not self.estacionamentos_selecionados
            and not self.destinos_selecionados
        ):
            return ("marco", next(iter(self.marcos_selecionados)))
        return None

    def selecionar_marcador(self, tipo: str, indice: int) -> None:
        """Seleciona exclusivamente um marcador (`estacionamento`, `destino` ou `marco`)."""
        self.trechos_selecionados.clear()
        self.vertices_selecionados.clear()
        self.estacionamentos_selecionados.clear()
        self.destinos_selecionados.clear()
        self.marcos_selecionados.clear()
        if tipo == "estacionamento":
            self.estacionamentos_selecionados.add(indice)
        elif tipo == "destino":
            self.destinos_selecionados.add(indice)
        elif tipo == "marco":
            self.marcos_selecionados.add(indice)
        self.selecao_alterada.emit()
        self.reconstruir_cena()

    def alca_vertice_visivel(self, indice_trecho: int, indice_vertice: int) -> bool:
        """Informa se a alça arrastável do vértice está visível na cena atual."""
        alca = self._alcas_vertice.get((indice_trecho, indice_vertice))
        return bool(alca is not None and alca.isVisible())

    def obter_caminho_trecho_em_cena(self, indice_trecho: int) -> QPainterPath:
        """Retorna o `QPainterPath` atual do trecho renderizado na cena."""
        item = self._itens_trecho.get(indice_trecho)
        return item.path() if item is not None else QPainterPath()

    def rotulo_marcador_visivel(self, tipo: str, indice: int) -> bool:
        """Informa se o rótulo textual do marcador está visível após o decluttering."""
        reg = self._itens_marcadores.get((tipo, indice))
        return bool(reg is not None and reg.rotulo_visivel)

    def definir_executor_menu_contexto(
        self,
        executor: Callable[[QMenu, QPoint], Any] | None,
    ) -> None:
        """Injeta executor determinístico de `QMenu` para testes de widget sem bloqueio modal."""
        self._executor_menu_contexto = executor

    # --- Projeção Geográfica <-> Cena ---

    def _atualizar_ancora_pico(self) -> None:
        if not self._possui_pico_valido():
            return
        croqui = self._controller.model.obter_croqui_readonly()
        pico = croqui.picos[self._indice_pico]
        if pico.HasField("localizacao") and (
            pico.localizacao.latitude != 0 or pico.localizacao.longitude != 0
        ):
            self._ancora_lat_e7 = int(pico.localizacao.latitude)
            self._ancora_lon_e7 = int(pico.localizacao.longitude)
            return
        mapa = self._obter_mapa_seguro()
        for tr in mapa.trechos:
            if tr.pontos:
                self._ancora_lat_e7 = int(tr.pontos[0].latitude)
                self._ancora_lon_e7 = int(tr.pontos[0].longitude)
                return

    def graus_para_cena(self, lat_graus: float, lon_graus: float) -> QPointF:
        """Converte `(lat_graus, lon_graus)` contínuos (`float64`) para `(x, y)` na cena sem quantização `E7`."""
        anc_lat_g = self._ancora_lat_e7 / 10_000_000.0
        anc_lon_g = self._ancora_lon_e7 / 10_000_000.0
        lat0_rad = math.radians(anc_lat_g)
        dlat_rad = math.radians(lat_graus - anc_lat_g)
        dlon_rad = math.radians(lon_graus - anc_lon_g)
        x_m = dlon_rad * math.cos(lat0_rad) * RAIO_TERRA_M
        y_m = -dlat_rad * RAIO_TERRA_M
        return QPointF(x_m * ESCALA_UNIDADES_POR_METRO, y_m * ESCALA_UNIDADES_POR_METRO)

    def e7_para_cena(self, lat_e7: int, lon_e7: int) -> QPointF:
        """Converte `(lat_e7, lon_e7)` para coordenadas métricas locais `(x, y)` na cena."""
        return self.graus_para_cena(lat_e7 / 10_000_000.0, lon_e7 / 10_000_000.0)

    def cena_para_e7(self, ponto_cena: QPointF) -> tuple[int, int]:
        """Converte um `QPointF` da cena de volta para `(lat_e7, lon_e7)`."""
        lat0_rad = math.radians(self._ancora_lat_e7 / 10_000_000.0)
        cos_lat0 = max(1e-6, math.cos(lat0_rad))
        x_m = ponto_cena.x() / ESCALA_UNIDADES_POR_METRO
        y_m = ponto_cena.y() / ESCALA_UNIDADES_POR_METRO
        dlat_deg = math.degrees(-y_m / RAIO_TERRA_M)
        dlon_deg = math.degrees(x_m / (RAIO_TERRA_M * cos_lat0))
        lat_e7 = self._ancora_lat_e7 + round(dlat_deg * 10_000_000)
        lon_e7 = self._ancora_lon_e7 + round(dlon_deg * 10_000_000)
        return int(lat_e7), int(lon_e7)

    # --- Configuração de Pico, Camadas, Satélite e Modo ---

    def definir_indice_pico(self, indice_pico: int) -> None:
        self._indice_pico = indice_pico
        self._atualizar_ancora_pico()
        self.limpar_selecao()
        self.reconstruir_cena()
        self.enquadrar_tudo()

    def definir_provedor_satelite(self, provedor: Any | None) -> None:
        if self._provedor_satelite is not None:
            if hasattr(self._provedor_satelite, "tile_carregado"):
                self._provedor_satelite.tile_carregado.disconnect(self._ao_receber_tile_satelite)
            if hasattr(self._provedor_satelite, "tile_indisponivel"):
                self._provedor_satelite.tile_indisponivel.disconnect(
                    self._ao_tile_satelite_indisponivel
                )
        self._provedor_satelite = provedor
        if provedor is not None:
            if hasattr(provedor, "tile_carregado"):
                provedor.tile_carregado.connect(self._ao_receber_tile_satelite)
            if hasattr(provedor, "tile_indisponivel"):
                provedor.tile_indisponivel.connect(self._ao_tile_satelite_indisponivel)
        self.atualizar_camada_satelite_viewport()

    def definir_mapa_referencia_esmaecido(
        self,
        mapa_ref: croqui_pb2.MapaNavegacaoPico | None,
    ) -> None:
        """Define um grafo existente para ser desenhado ao fundo com baixa ênfase (usado no Wizard GPX)."""
        self._mapa_referencia_esmaecido = mapa_ref
        self.reconstruir_cena()

    def definir_visibilidade_camadas(
        self,
        *,
        osm: bool | None = None,
        curvas: bool | None = None,
        satelite: bool | None = None,
    ) -> None:
        if osm is not None:
            self.exibir_camada_osm = osm
        if curvas is not None:
            self.exibir_camada_curvas = curvas
        if satelite is not None:
            self.exibir_camada_satelite = satelite
        self.reconstruir_cena()

    def _aplicar_cursor_padrao_modo(self) -> None:
        if self._modo == ModoFerramentaNavegacao.SELECIONAR_MOVER:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.setCursor(Qt.CursorShape.CrossCursor)

    def definir_modo_ferramenta(self, modo: ModoFerramentaNavegacao) -> None:
        self._modo = modo
        if modo != ModoFerramentaNavegacao.DESENHAR_TRILHA:
            self._pontos_rascunho_e7.clear()
        self._aplicar_cursor_padrao_modo()
        self.reconstruir_cena()

    def preparar_adicao_destino(self, alvo_uid: str) -> None:
        """Ativa o modo `ADICIONAR_DESTINO` vinculado ao `alvo_uid` selecionado na lista lateral."""
        self._alvo_uid_pendente_destino = alvo_uid
        self.definir_modo_ferramenta(ModoFerramentaNavegacao.ADICIONAR_DESTINO)

    def limpar_selecao(self) -> None:
        self.trechos_selecionados.clear()
        self.vertices_selecionados.clear()
        self.estacionamentos_selecionados.clear()
        self.destinos_selecionados.clear()
        self.marcos_selecionados.clear()
        self.selecao_alterada.emit()
        self.reconstruir_cena()

    def selecionar_trechos(self, indices: Sequence[int]) -> None:
        self.vertices_selecionados.clear()
        self.estacionamentos_selecionados.clear()
        self.destinos_selecionados.clear()
        self.marcos_selecionados.clear()
        self.trechos_selecionados = set(indices)
        self.selecao_alterada.emit()
        self.reconstruir_cena()

    def possui_selecao(self) -> bool:
        return bool(
            self.trechos_selecionados
            or self.vertices_selecionados
            or self.estacionamentos_selecionados
            or self.destinos_selecionados
            or self.marcos_selecionados
        )

    def centralizar_em_e7(self, lat_e7: int, lon_e7: int) -> None:
        self.centerOn(self.e7_para_cena(lat_e7, lon_e7))
        self.atualizar_camada_satelite_viewport()
        self.atualizar_decluttering_rotulos()

    def enquadrar_tudo(self) -> None:
        ret = (
            self._retangulo_enquadramento_conteudo
            if not self._retangulo_enquadramento_conteudo.isNull()
            else self._cena.itemsBoundingRect()
        )
        if not ret.isNull() and ret.width() > 0 and ret.height() > 0:
            margem = max(40.0, 0.12 * max(ret.width(), ret.height()))
            self.fitInView(
                ret.adjusted(-margem, -margem, margem, margem),
                Qt.AspectRatioMode.KeepAspectRatio,
            )
            self.atualizar_camada_satelite_viewport()
            self.atualizar_decluttering_rotulos()

    # --- Renderização de Camadas na Cena ---

    def _ao_receber_tile_satelite(self, _z: int, _x: int, _y: int, _dados: bytes) -> None:
        if self.exibir_camada_satelite:
            self.atualizar_camada_satelite_viewport()

    def _ao_tile_satelite_indisponivel(self, _z: int, _x: int, _y: int) -> None:
        if self.exibir_camada_satelite:
            self.atualizar_camada_satelite_viewport()

    def _limpar_itens_satelite(self) -> None:
        for item in self._itens_satelite:
            if item.scene() is self._cena:
                self._cena.removeItem(item)
        self._itens_satelite.clear()

    def _atualizar_rotulo_atribuicao_satelite(self) -> None:
        if not self.exibir_camada_satelite or self._provedor_satelite is None:
            self.rotulo_atribuicao_satelite.setVisible(False)
            return
        self.rotulo_atribuicao_satelite.setText(
            str(self._provedor_satelite.obter_texto_atribuicao())
        )
        self.rotulo_atribuicao_satelite.adjustSize()
        vp = self.viewport().rect()
        pos_y = max(4, vp.height() - self.rotulo_atribuicao_satelite.height() - 6)
        self.rotulo_atribuicao_satelite.move(8, pos_y)
        self.rotulo_atribuicao_satelite.setVisible(True)
        self.rotulo_atribuicao_satelite.raise_()

    def _calcular_caixa_e_zoom_viewport_satelite(
        self,
    ) -> tuple[float, float, float, float, int]:
        vp = self.viewport().rect()
        larg_vp = max(64, vp.width())
        alt_vp = max(64, vp.height())
        norte_e7, oeste_e7 = self.cena_para_e7(self.mapToScene(0, 0))
        sul_e7, leste_e7 = self.cena_para_e7(self.mapToScene(larg_vp, alt_vp))

        min_lat_g = max(-85.05, min(sul_e7, norte_e7) / 10_000_000.0)
        max_lat_g = min(85.05, max(sul_e7, norte_e7) / 10_000_000.0)
        min_lon_g = max(-180.0, min(oeste_e7, leste_e7) / 10_000_000.0)
        max_lon_g = min(180.0, max(oeste_e7, leste_e7) / 10_000_000.0)

        escala_view = max(1e-4, math.hypot(self.transform().m11(), self.transform().m12()))
        dpr = max(1.0, float(self.devicePixelRatioF()))
        metros_por_px = 1.0 / (escala_view * dpr * ESCALA_UNIDADES_POR_METRO)
        lat_centro = 0.5 * (min_lat_g + max_lat_g)
        z_alvo = calcular_zoom_satelite_viewport(lat_centro, metros_por_px)
        return min_lat_g, min_lon_g, max_lat_g, max_lon_g, z_alvo

    def _obter_pixmap_tile_satelite(
        self,
        url_tpl: str,
        z: int,
        tx: int,
        ty: int,
        dados_img: bytes,
    ) -> QPixmap:
        chave = (url_tpl, z, tx, ty)
        pix_existente = self._cache_pixmaps_satelite.get(chave)
        if pix_existente is not None:
            self._cache_pixmaps_satelite.move_to_end(chave)
            return pix_existente

        pix = QPixmap()
        pix.loadFromData(dados_img)
        self._cache_pixmaps_satelite[chave] = pix
        while len(self._cache_pixmaps_satelite) > self._capacidade_cache_pixmaps:
            self._cache_pixmaps_satelite.popitem(last=False)
        return pix

    def _adicionar_item_tile_satelite(
        self,
        url_tpl: str,
        z: int,
        tx: int,
        ty: int,
        dados_img: bytes,
        folga_cena: float,
    ) -> None:
        pix = self._obter_pixmap_tile_satelite(url_tpl, z, tx, ty, dados_img)
        sul_g, oeste_g, norte_g, leste_g = limites_graus_tile_xyz(z, tx, ty)
        sup_esq = self.graus_para_cena(norte_g, oeste_g)
        inf_dir = self.graus_para_cena(sul_g, leste_g)
        larg = max(1e-3, (inf_dir.x() - sup_esq.x()) + folga_cena)
        alt = max(1e-3, (inf_dir.y() - sup_esq.y()) + folga_cena)
        item_pix = QGraphicsPixmapItem(pix)
        item_pix.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        item_pix.setOffset(0, 0)
        item_pix.setPos(sup_esq)
        escala_x = larg / max(1, pix.width())
        escala_y = alt / max(1, pix.height())
        item_pix.setTransform(item_pix.transform().fromScale(escala_x, escala_y))
        item_pix.setOpacity(1.0)
        item_pix.setZValue(-50.0 + (z - ZOOM_MINIMO_SATELITE) * 0.05)
        self._cena.addItem(item_pix)
        self._itens_satelite.append(item_pix)

    def atualizar_camada_satelite_viewport(self) -> None:
        """
        Atualiza incrementalmente apenas os tiles de satélite (`Z ≈ -50`) visíveis no viewport
        atual até `z = 23` sem reconstruir curvas de nível ou feições vetoriais (`60fps`).
        """
        if self._atualizando_camada_satelite:
            self._atualizacao_satelite_pendente = True
            return

        self._atualizando_camada_satelite = True
        try:
            while True:
                self._atualizacao_satelite_pendente = False
                self._limpar_itens_satelite()
                self._atualizar_rotulo_atribuicao_satelite()

                if not self.exibir_camada_satelite or self._provedor_satelite is None:
                    break

                escala_view = max(1e-4, math.hypot(self.transform().m11(), self.transform().m12()))
                folga_cena = 1.0 / escala_view
                url_tpl = str(self._provedor_satelite.obter_template_url())

                min_lat_g, min_lon_g, max_lat_g, max_lon_g, z_alvo = (
                    self._calcular_caixa_e_zoom_viewport_satelite()
                )
                tiles = listar_tiles_envelope(
                    min_lat_g, min_lon_g, max_lat_g, max_lon_g, zoom=z_alvo
                )
                while len(tiles) > MAX_TILES_VIEWPORT_SATELITE and z_alvo > ZOOM_MINIMO_SATELITE:
                    z_alvo -= 1
                    tiles = listar_tiles_envelope(
                        min_lat_g, min_lon_g, max_lat_g, max_lon_g, zoom=z_alvo
                    )

                desenhados: set[tuple[int, int, int]] = set()
                faltantes: list[tuple[int, int, int]] = []
                faltantes_vistos: set[tuple[int, int, int]] = set()

                for z, tx, ty in tiles:
                    dados_exato = self._provedor_satelite.obter_tile_em_cache(z, tx, ty)
                    if dados_exato is not None:
                        self._adicionar_item_tile_satelite(
                            url_tpl, z, tx, ty, dados_exato, folga_cena
                        )
                        continue

                    descendentes = self._provedor_satelite.obter_descendentes_completos_em_cache(
                        z, tx, ty
                    )
                    if descendentes is not None:
                        for z_d, x_d, y_d, dados_d in descendentes:
                            self._adicionar_item_tile_satelite(
                                url_tpl, z_d, x_d, y_d, dados_d, folga_cena
                            )
                        continue

                    melhor = self._provedor_satelite.obter_melhor_tile_ou_ancestral_em_cache(
                        z, tx, ty
                    )
                    if melhor is not None:
                        z_enc, x_enc, y_enc, dados_img = melhor
                        if (z_enc, x_enc, y_enc) not in desenhados:
                            desenhados.add((z_enc, x_enc, y_enc))
                            self._adicionar_item_tile_satelite(
                                url_tpl, z_enc, x_enc, y_enc, dados_img, folga_cena
                            )

                    if not self._provedor_satelite.possui_ancestral_sem_dados(z, tx, ty):
                        faltantes.append((z, tx, ty))
                    elif melhor is None:
                        # Cold-start já em nível profundo sem cobertura: busca ancestral válido mais próximo
                        for d_anc in range(1, max(0, z - ZOOM_MINIMO_SATELITE) + 1):
                            cand = (z - d_anc, tx >> d_anc, ty >> d_anc)
                            if not self._provedor_satelite.possui_ancestral_sem_dados(*cand):
                                if cand not in faltantes_vistos:
                                    faltantes_vistos.add(cand)
                                    faltantes.append(cand)
                                break

                for z_req, tx_req, ty_req in faltantes:
                    self._provedor_satelite.solicitar_tile_assincrono(z_req, tx_req, ty_req)

                if not self._atualizacao_satelite_pendente:
                    break
        finally:
            self._atualizando_camada_satelite = False

    def reconstruir_cena(self) -> None:
        """Reconstrói integralmente os itens gráficos a partir do `MapaNavegacaoPico` atual."""
        self._cena.clear()
        self._itens_satelite.clear()
        self._indicador_snap = None
        self._retangulo_rubber = None
        self._itens_trecho.clear()
        self._itens_halo_trecho.clear()
        self._pontos_trecho_cena.clear()
        self._pontos_trecho_e7.clear()
        self._alcas_vertice.clear()
        self._vertices_bifurcacao.clear()
        self._itens_marcadores.clear()

        mapa = self._obter_mapa_seguro()

        # 1. Camadas Vetoriais Offline: Curvas discretas ao fundo (Z = -32) e Estradas OSM acima (Z = -22)
        if (
            mapa.HasField("base_vetorial")
            and mapa.base_vetorial.WhichOneof("arquivo") == "conteudo"
        ):
            self._desenhar_base_vetorial(mapa.base_vetorial.conteudo)

        # 2. Mapa de referência esmaecido em Spline Catmull-Rom (Wizard GPX, Z = -10)
        if self._mapa_referencia_esmaecido is not None:
            pen_ref = QPen(QColor(100, 116, 139, 120), 2.2, Qt.PenStyle.SolidLine)
            pen_ref.setCosmetic(True)
            for tr_ref in self._mapa_referencia_esmaecido.trechos:
                pts_ref = [
                    self.e7_para_cena(int(p.latitude), int(p.longitude)) for p in tr_ref.pontos
                ]
                it_ref = self._cena.addPath(construir_caminho_spline_catmull_rom(pts_ref), pen_ref)
                it_ref.setZValue(-10.0)

        # 3. Grafo Ativo: Trechos em Spline, Bifurcações, Alças Sob Seleção e Marcadores
        self._desenhar_grafo_ativo(mapa)

        # 4. Rascunho elástico em Spline + indicador de snap magnético
        self._rascunho_spline = RascunhoSplineAoVivo(
            self._cena, cor_traco=QColor("#0284c7"), largura_traco=2.8, cosmetico=True
        )
        for la, lo in self._pontos_rascunho_e7:
            self._rascunho_spline.adicionar_ponto(self.e7_para_cena(la, lo))

        self._indicador_snap = QGraphicsEllipseItem(-7.0, -7.0, 14.0, 14.0)
        pen_snap = QPen(QColor("#0ea5e9"), 2.2)
        pen_snap.setCosmetic(True)
        self._indicador_snap.setPen(pen_snap)
        self._indicador_snap.setBrush(QBrush(QColor(14, 165, 233, 60)))
        self._indicador_snap.setFlag(
            QGraphicsEllipseItem.GraphicsItemFlag.ItemIgnoresTransformations, True
        )
        self._indicador_snap.setZValue(40.0)
        self._indicador_snap.setVisible(False)
        self._cena.addItem(self._indicador_snap)

        ret_itens = self._cena.itemsBoundingRect()
        self._retangulo_enquadramento_conteudo = QRectF(ret_itens)
        pad = max(4000.0, 1.5 * max(ret_itens.width(), ret_itens.height()))
        ret_base = ret_itens if not ret_itens.isNull() else QRectF(-400.0, -400.0, 800.0, 800.0)
        self._cena.setSceneRect(ret_base.adjusted(-pad, -pad, pad, pad))
        self.atualizar_camada_satelite_viewport()
        self.atualizar_decluttering_rotulos()

    def _desenhar_base_vetorial(self, base: croqui_pb2.BaseContextoVetorial) -> None:
        if self.exibir_camada_osm:
            for pol in base.poligonos:
                if (
                    pol.categoria == croqui_pb2.CategoriaFeicaoOsm.MATA_VEGETACAO
                    and self.exibir_camada_satelite
                ):
                    continue
                coords = decodificar_deltas_e7(
                    pol.lat_inicial_e7, pol.lon_inicial_e7, pol.deltas_lat_lon_e7
                )
                qpol = QPolygonF([self.e7_para_cena(la, lo) for la, lo in coords])
                if pol.categoria == croqui_pb2.CategoriaFeicaoOsm.AGUA:
                    cor_p = QColor(186, 230, 253, 125)
                    borda_p = QColor(125, 211, 252, 165)
                elif pol.categoria == croqui_pb2.CategoriaFeicaoOsm.MATA_VEGETACAO:
                    cor_p = QColor(187, 247, 208, 46)
                    borda_p = QColor(134, 239, 172, 75)
                else:
                    cor_p = QColor(214, 211, 209, 78)
                    borda_p = QColor(168, 162, 158, 110)
                pen_p = QPen(borda_p, 0.8)
                pen_p.setCosmetic(True)
                it_pol = QGraphicsPolygonItem(qpol)
                it_pol.setBrush(QBrush(cor_p))
                it_pol.setPen(pen_p)
                it_pol.setZValue(-35.0)
                it_pol.setData(0, "feicao_osm_poligono")
                self._cena.addItem(it_pol)

        if self.exibir_camada_curvas:
            for curva in base.curvas_nivel:
                coords = decodificar_deltas_e7(
                    curva.lat_inicial_e7, curva.lon_inicial_e7, curva.deltas_lat_lon_e7
                )
                caminho_c = self._caminho_coords_e7(coords)
                if curva.mestra:
                    pen_c = QPen(QColor(120, 113, 108, 76), 1.05)
                else:
                    pen_c = QPen(QColor(148, 163, 184, 36), 0.65)
                pen_c.setCosmetic(True)
                it_c = self._cena.addPath(caminho_c, pen_c)
                it_c.setZValue(-32.0)
                it_c.setData(0, "curva_nivel")

        if self.exibir_camada_osm:
            for lin in base.feicoes_lineares:
                coords = decodificar_deltas_e7(
                    lin.lat_inicial_e7, lin.lon_inicial_e7, lin.deltas_lat_lon_e7
                )
                caminho = self._caminho_coords_e7(coords)

                if lin.categoria == croqui_pb2.CategoriaFeicaoOsm.VIA_PAVIMENTADA:
                    pen_borda = QPen(
                        QColor(30, 41, 59, 235),
                        5.0,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin,
                    )
                    pen_borda.setCosmetic(True)
                    it_borda = self._cena.addPath(caminho, pen_borda)
                    it_borda.setZValue(-22.5)
                    it_borda.setData(0, "feicao_osm_linear")

                    pen_miolo = QPen(
                        QColor(255, 255, 255, 250),
                        2.8,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin,
                    )
                    pen_miolo.setCosmetic(True)
                    it_lin = self._cena.addPath(caminho, pen_miolo)
                    it_lin.setZValue(-21.5)
                elif lin.categoria == croqui_pb2.CategoriaFeicaoOsm.VIA_TERRA:
                    pen_borda = QPen(
                        QColor(51, 65, 85, 225),
                        4.2,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin,
                    )
                    pen_borda.setCosmetic(True)
                    it_borda = self._cena.addPath(caminho, pen_borda)
                    it_borda.setZValue(-22.5)
                    it_borda.setData(0, "feicao_osm_linear")

                    pen_miolo = QPen(
                        QColor(248, 250, 252, 245),
                        2.0,
                        Qt.PenStyle.DashLine,
                        Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin,
                    )
                    pen_miolo.setCosmetic(True)
                    it_lin = self._cena.addPath(caminho, pen_miolo)
                    it_lin.setZValue(-21.5)
                elif lin.categoria == croqui_pb2.CategoriaFeicaoOsm.HIDROGRAFIA:
                    pen_l = QPen(QColor(2, 132, 199, 215), 2.3, Qt.PenStyle.SolidLine)
                    pen_l.setCosmetic(True)
                    it_lin = self._cena.addPath(caminho, pen_l)
                    it_lin.setZValue(-21.2)
                elif lin.categoria == croqui_pb2.CategoriaFeicaoOsm.ROCHA_FALECIA:
                    pen_l = QPen(QColor(68, 64, 60, 200), 2.1, Qt.PenStyle.SolidLine)
                    pen_l.setCosmetic(True)
                    it_lin = self._cena.addPath(caminho, pen_l)
                    it_lin.setZValue(-21.2)
                else:
                    pen_l = QPen(QColor(71, 85, 105, 195), 1.8, Qt.PenStyle.DashLine)
                    pen_l.setCosmetic(True)
                    it_lin = self._cena.addPath(caminho, pen_l)
                    it_lin.setZValue(-21.0)

                it_lin.setData(0, "feicao_osm_linear")
                if lin.nome:
                    it_lin.setToolTip(lin.nome)

    def _desenhar_grafo_ativo(self, mapa: croqui_pb2.MapaNavegacaoPico) -> None:
        contagem_extremos: dict[tuple[int, int], int] = {}
        for tr in mapa.trechos:
            if len(tr.pontos) >= 2:
                ini = (int(tr.pontos[0].latitude), int(tr.pontos[0].longitude))
                fim = (int(tr.pontos[-1].latitude), int(tr.pontos[-1].longitude))
                contagem_extremos[ini] = contagem_extremos.get(ini, 0) + 1
                contagem_extremos[fim] = contagem_extremos.get(fim, 0) + 1

        mapa_nomes_uid = {uid: nome for uid, nome, _tipo in self._listar_catalogo_seguro()}

        for i_t, tr in enumerate(mapa.trechos):
            pts_e7 = [(int(p.latitude), int(p.longitude)) for p in tr.pontos]
            pts_cena = [self.e7_para_cena(la, lo) for la, lo in pts_e7]
            self._pontos_trecho_e7[i_t] = pts_e7
            self._pontos_trecho_cena[i_t] = pts_cena

            caminho = construir_caminho_spline_catmull_rom(pts_cena)
            selecionado = i_t in self.trechos_selecionados
            cor_base, estilo = _cor_modalidade_trecho(tr.modalidade, tr.sentido)
            cor = QColor("#2563eb") if selecionado else cor_base
            largura = 4.4 if selecionado else 3.2

            if selecionado:
                pen_halo = QPen(
                    QColor(37, 99, 235, 72),
                    9.5,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
                pen_halo.setCosmetic(True)
                it_halo = self._cena.addPath(caminho, pen_halo)
                it_halo.setZValue(4.2)
                self._itens_halo_trecho[i_t] = it_halo

            pen = QPen(cor, largura, estilo, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            pen.setCosmetic(True)
            it_tr = self._cena.addPath(caminho, pen)
            it_tr.setZValue(5.0 if selecionado else 0.0)
            self._itens_trecho[i_t] = it_tr

            if (
                tr.modalidade == croqui_pb2.ModalidadeTrecho.RAPEL
                or tr.sentido == croqui_pb2.SentidoTrecho.APENAS_ORIGEM_DESTINO
            ):
                meio = len(pts_cena) // 2
                self._desenhar_seta_direcional(pts_cena[meio - 1], pts_cena[meio], cor)

            for i_v, chave in enumerate(pts_e7):
                eh_extremo = i_v in (0, len(pts_e7) - 1)
                eh_bifurcacao = eh_extremo and contagem_extremos.get(chave, 0) >= 2
                if eh_bifurcacao:
                    self._vertices_bifurcacao.add((i_t, i_v))
                v_sel = (i_t, i_v) in self.vertices_selecionados or selecionado
                visivel = eh_bifurcacao or v_sel

                raio = 5.5 if eh_bifurcacao else 4.4
                elipse = QGraphicsEllipseItem(-raio, -raio, raio * 2, raio * 2)
                elipse.setPos(pts_cena[i_v])
                elipse.setFlag(
                    QGraphicsEllipseItem.GraphicsItemFlag.ItemIgnoresTransformations,
                    True,
                )
                if eh_bifurcacao and not v_sel:
                    elipse.setBrush(QBrush(QColor("#ffffff")))
                    pen_v = QPen(QColor("#0f172a"), 2.0)
                else:
                    elipse.setBrush(QBrush(QColor("#2563eb")))
                    pen_v = QPen(QColor("#ffffff"), 1.5)
                pen_v.setCosmetic(True)
                elipse.setPen(pen_v)
                elipse.setZValue(22.0 if v_sel else 12.0)
                elipse.setVisible(visivel)
                self._cena.addItem(elipse)
                self._alcas_vertice[(i_t, i_v)] = elipse

        ordem = 0
        for i_e, est in enumerate(mapa.estacionamentos):
            coord_e = (int(est.localizacao.latitude), int(est.localizacao.longitude))
            pos = self.e7_para_cena(*coord_e)
            sel = i_e in self.estacionamentos_selecionados
            cor_e = QColor("#f59e0b") if sel else QColor("#1d4ed8")
            self._registrar_marcador_rotulado(
                tipo="estacionamento",
                indice=i_e,
                prioridade_base=70,
                ordem_estavel=ordem,
                coord_e7=coord_e,
                pos=pos,
                rotulo_completo=f"P {est.nome}".strip(),
                cor=cor_e,
                z=20.0,
                quadrado=True,
            )
            ordem += 1

        for i_d, dest in enumerate(mapa.destinos):
            coord_d = (int(dest.localizacao.latitude), int(dest.localizacao.longitude))
            pos = self.e7_para_cena(*coord_d)
            sel = i_d in self.destinos_selecionados
            tem_conflito = len(dest.variantes_conflito) > 0
            cor_d = (
                QColor("#dc2626")
                if tem_conflito
                else (QColor("#f59e0b") if sel else QColor("#15803d"))
            )
            nome_legivel = mapa_nomes_uid.get(dest.alvo_uid, dest.alvo_uid[:8])
            self._registrar_marcador_rotulado(
                tipo="destino",
                indice=i_d,
                prioridade_base=90 if tem_conflito else 50,
                ordem_estavel=ordem,
                coord_e7=coord_d,
                pos=pos,
                rotulo_completo=f"🧗 {nome_legivel}",
                cor=cor_d,
                z=20.5,
                quadrado=False,
            )
            ordem += 1

        for i_m, marco in enumerate(mapa.marcos):
            coord_m = (
                int(marco.localizacao.latitude),
                int(marco.localizacao.longitude),
            )
            pos = self.e7_para_cena(*coord_m)
            sel = i_m in self.marcos_selecionados
            tem_conflito = len(marco.variantes_conflito) > 0
            cor_m = (
                QColor("#dc2626")
                if tem_conflito
                else (QColor("#f59e0b") if sel else QColor("#0f172a"))
            )
            simbolo = "⚠ " if tem_conflito else "◆ "
            self._registrar_marcador_rotulado(
                tipo="marco",
                indice=i_m,
                prioridade_base=90 if tem_conflito else 25,
                ordem_estavel=ordem,
                coord_e7=coord_m,
                pos=pos,
                rotulo_completo=f"{simbolo}{marco.titulo}",
                cor=cor_m,
                z=19.5,
                quadrado=False,
            )
            ordem += 1

    def _registrar_marcador_rotulado(
        self,
        *,
        tipo: str,
        indice: int,
        prioridade_base: int,
        ordem_estavel: int,
        coord_e7: tuple[int, int],
        pos: QPointF,
        rotulo_completo: str,
        cor: QColor,
        z: float,
        quadrado: bool,
    ) -> None:
        pino: QGraphicsItem
        if quadrado:
            pino_r = QGraphicsRectItem(-6.5, -6.5, 13.0, 13.0)
            pino_r.setBrush(QBrush(cor))
            pen_p = QPen(QColor("#ffffff"), 1.8)
            pen_p.setCosmetic(True)
            pino_r.setPen(pen_p)
            pino = pino_r
        else:
            pino_e = QGraphicsEllipseItem(-6.5, -6.5, 13.0, 13.0)
            pino_e.setBrush(QBrush(cor))
            pen_p = QPen(QColor("#ffffff"), 1.8)
            pen_p.setCosmetic(True)
            pino_e.setPen(pen_p)
            pino = pino_e

        pino.setPos(pos)
        pino.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        pino.setZValue(z)
        pino.setToolTip(rotulo_completo)
        self._cena.addItem(pino)

        pilula = QGraphicsRectItem()
        pilula.setPos(pos)
        pilula.setBrush(QBrush(QColor(255, 255, 255, 218)))
        pen_pil = QPen(QColor(148, 163, 184, 155), 1.0)
        pen_pil.setCosmetic(True)
        pilula.setPen(pen_pil)
        pilula.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        pilula.setZValue(z - 3.0)

        rotulo_curto = truncar_rotulo_mapa(rotulo_completo, limite_chars=26)
        txt = QGraphicsSimpleTextItem(rotulo_curto, pilula)
        fonte = QFont("Segoe UI", 8)
        fonte.setBold(True)
        txt.setFont(fonte)
        txt.setBrush(QBrush(QColor("#0f172a")))
        self._cena.addItem(pilula)

        reg = _RegistroMarcadorCena(
            tipo=tipo,
            indice=indice,
            prioridade_base=prioridade_base,
            ordem_estavel=ordem_estavel,
            coord_e7=coord_e7,
            pos_cena=QPointF(pos),
            z_base=z,
            texto_completo=rotulo_completo,
            texto_truncado=rotulo_curto,
            pino=pino,
            pilula=pilula,
            texto=txt,
        )
        self._ajustar_geometria_pilula(reg, destacado=False)
        self._itens_marcadores[(tipo, indice)] = reg

    def _ajustar_geometria_pilula(self, reg: _RegistroMarcadorCena, *, destacado: bool) -> None:
        reg.texto.setText(reg.texto_completo if destacado else reg.texto_truncado)
        b = reg.texto.boundingRect()
        reg.texto.setPos(10.0, -b.height() / 2.0)
        reg.pilula.setRect(QRectF(7.5, -b.height() / 2.0 - 2.0, b.width() + 6.0, b.height() + 4.0))
        reg.pilula.setZValue(32.0 if destacado else reg.z_base - 3.0)

    def atualizar_decluttering_rotulos(self) -> None:
        """
        Recalcula em coordenadas de tela quais rótulos de marcadores podem ser exibidos
        sem sobreposição, mantendo todos os pinos visíveis e priorizando seleção/hover.
        """
        if not self._itens_marcadores:
            return
        sel_atual = self.marcador_selecionado
        candidatos: list[CandidatoRotuloTela] = []

        for chave, reg in self._itens_marcadores.items():
            destacado = chave == sel_atual or chave == self._marcador_hover
            self._ajustar_geometria_pilula(reg, destacado=destacado)
            vp = QPointF(self.mapFromScene(reg.pos_cena))
            caixa_pino = QRectF(vp.x() - 6.5, vp.y() - 6.5, 13.0, 13.0)
            caixa_rot = reg.pilula.rect().translated(vp.x(), vp.y())
            id_str = f"{chave[0]}:{chave[1]}"
            candidatos.append(
                CandidatoRotuloTela(
                    id_item=id_str,
                    prioridade=1000 if destacado else reg.prioridade_base,
                    ordem_estavel=reg.ordem_estavel,
                    caixa_pino_px=caixa_pino,
                    caixa_rotulo_px=caixa_rot,
                    forcar_visivel=destacado,
                )
            )

        ids_visiveis = resolver_visibilidade_rotulos_sem_colisao(candidatos)
        for chave, reg in self._itens_marcadores.items():
            vis = f"{chave[0]}:{chave[1]}" in ids_visiveis
            reg.rotulo_visivel = vis
            reg.pilula.setVisible(vis)

    def _desenhar_seta_direcional(self, p1: QPointF, p2: QPointF, cor: QColor) -> None:
        dx = p2.x() - p1.x()
        dy = p2.y() - p1.y()
        ang = math.degrees(math.atan2(dy, dx))
        meio = QPointF((p1.x() + p2.x()) / 2.0, (p1.y() + p2.y()) / 2.0)
        tri = QPolygonF([QPointF(6.0, 0.0), QPointF(-5.0, -4.2), QPointF(-5.0, 4.2)])
        it_seta = QGraphicsPolygonItem(tri)
        it_seta.setPos(meio)
        it_seta.setRotation(ang)
        it_seta.setBrush(QBrush(cor))
        it_seta.setPen(Qt.PenStyle.NoPen)
        it_seta.setFlag(QGraphicsPolygonItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        it_seta.setZValue(14.0)
        self._cena.addItem(it_seta)

    def _caminho_coords_e7(self, coords: Sequence[tuple[int, int]]) -> QPainterPath:
        caminho = QPainterPath()
        for i, (la, lo) in enumerate(coords):
            pt = self.e7_para_cena(la, lo)
            if i == 0:
                caminho.moveTo(pt)
            else:
                caminho.lineTo(pt)
        return caminho

    # --- Hit-Test de Vértices, Splines, Pinos e Rótulos + Snap Magnético 2D ---

    def _raio_cena_tolerancia(self, pixels_tolerancia: float = 10.0) -> float:
        escala_view = max(0.05, abs(self.transform().m11()))
        return max(7.0, pixels_tolerancia / escala_view)

    def _localizar_pino_marcador_em_viewport(self, pos_vp: QPointF) -> tuple[str, int] | None:
        melhor: tuple[float, int, str, int] | None = None
        for (tipo, idx), reg in self._itens_marcadores.items():
            vp_pino = QPointF(self.mapFromScene(reg.pos_cena))
            dist = math.hypot(pos_vp.x() - vp_pino.x(), pos_vp.y() - vp_pino.y())
            if dist <= 8.5:
                cand = (dist, -reg.prioridade_base, tipo, idx)
                if melhor is None or cand < melhor:
                    melhor = cand
        return (melhor[2], melhor[3]) if melhor is not None else None

    def _localizar_rotulo_marcador_em_viewport(self, pos_vp: QPointF) -> tuple[str, int] | None:
        melhor: tuple[int, int, str, int] | None = None
        for (tipo, idx), reg in self._itens_marcadores.items():
            if not reg.rotulo_visivel:
                continue
            vp_pino = QPointF(self.mapFromScene(reg.pos_cena))
            caixa = reg.pilula.rect().translated(vp_pino.x(), vp_pino.y())
            if caixa.contains(pos_vp):
                cand = (-reg.prioridade_base, reg.ordem_estavel, tipo, idx)
                if melhor is None or cand < melhor:
                    melhor = cand
        return (melhor[2], melhor[3]) if melhor is not None else None

    def _localizar_vertice_sob_cursor(
        self,
        pt_cena: QPointF,
        *,
        apenas_trecho_selecionado: bool = False,
        apenas_bifurcacao: bool = False,
    ) -> tuple[int, int] | None:
        raio_c = self._raio_cena_tolerancia(10.0)
        p_cur = Ponto2D(pt_cena.x(), pt_cena.y())
        melhor: tuple[float, int, int] | None = None
        for i_t, pts_cena in self._pontos_trecho_cena.items():
            if apenas_trecho_selecionado and i_t not in self.trechos_selecionados:
                continue
            n_pts = len(pts_cena)
            for i_v, c in enumerate(pts_cena):
                eh_extremo = i_v in (0, n_pts - 1)
                if apenas_bifurcacao and (i_t, i_v) not in self._vertices_bifurcacao:
                    continue
                # Alças intermediárias ocultas não capturam clique até que o trecho seja selecionado!
                if (
                    not eh_extremo
                    and i_t not in self.trechos_selecionados
                    and (i_t, i_v) not in self.vertices_selecionados
                ):
                    continue
                d = p_cur.distancia_ate(Ponto2D(c.x(), c.y()))
                if d <= raio_c and (melhor is None or d < melhor[0]):
                    melhor = (d, i_t, i_v)
        return (melhor[1], melhor[2]) if melhor is not None else None

    def _localizar_segmento_sob_cursor(
        self,
        pt_cena: QPointF,
    ) -> tuple[int, int, int, int] | None:
        raio_c = self._raio_cena_tolerancia(10.0)
        p_cur = Ponto2D(pt_cena.x(), pt_cena.y())
        melhor: tuple[float, int, int, int, int] | None = None
        for i_t, pts_cena in self._pontos_trecho_cena.items():
            pts_2d = [Ponto2D(p.x(), p.y()) for p in pts_cena]
            segmentos_bezier = converter_pontos_para_bezier(pts_2d, alfa=0.5)
            for i_s, bez in enumerate(segmentos_bezier):
                pt_ant = bez.p0
                for passo in range(1, 9):
                    pt_atual = _avaliar_bezier(bez.p0, bez.c1, bez.c2, bez.p3, passo / 8.0)
                    proj, _, d = projetar_ponto_em_segmento_2d(p_cur, pt_ant, pt_atual)
                    if d <= raio_c and (melhor is None or d < melhor[0]):
                        p_lat, p_lon = self.cena_para_e7(QPointF(proj.x, proj.y))
                        melhor = (d, i_t, i_s, p_lat, p_lon)
                    pt_ant = pt_atual
        if melhor is None:
            return None
        return melhor[1], melhor[2], melhor[3], melhor[4]

    def _coletar_alvos_snap_cena(
        self,
        *,
        ignorar_trecho: int | None = None,
        ignorar_marcador: tuple[str, int] | None = None,
    ) -> list[AlvoSnap2D]:
        mapa = self._obter_mapa_seguro()
        alvos: list[AlvoSnap2D] = []

        for i_t, tr in enumerate(mapa.trechos):
            if ignorar_trecho == i_t or len(tr.pontos) < 2:
                continue
            pts_2d = tuple(
                Ponto2D(c.x(), c.y())
                for c in (self.e7_para_cena(p.latitude, p.longitude) for p in tr.pontos)
            )
            alvos.append(AlvoSnap2D(id_alvo=f"trecho:{i_t}", pontos=pts_2d, eh_polilinha=True))

        for i_e, est in enumerate(mapa.estacionamentos):
            if ignorar_marcador == ("estacionamento", i_e):
                continue
            c = self.e7_para_cena(est.localizacao.latitude, est.localizacao.longitude)
            alvos.append(
                AlvoSnap2D(
                    id_alvo=f"est:{i_e}",
                    pontos=(Ponto2D(c.x(), c.y()),),
                    eh_polilinha=False,
                )
            )
        for i_d, dest in enumerate(mapa.destinos):
            if ignorar_marcador == ("destino", i_d):
                continue
            c = self.e7_para_cena(dest.localizacao.latitude, dest.localizacao.longitude)
            alvos.append(
                AlvoSnap2D(
                    id_alvo=f"dest:{i_d}",
                    pontos=(Ponto2D(c.x(), c.y()),),
                    eh_polilinha=False,
                )
            )
        if (
            self.exibir_camada_osm
            and mapa.HasField("base_vetorial")
            and mapa.base_vetorial.WhichOneof("arquivo") == "conteudo"
        ):
            for i_o, lin in enumerate(mapa.base_vetorial.conteudo.feicoes_lineares):
                coords_osm = decodificar_deltas_e7(
                    lin.lat_inicial_e7, lin.lon_inicial_e7, lin.deltas_lat_lon_e7
                )
                pts_osm = tuple(
                    Ponto2D(c.x(), c.y())
                    for c in (self.e7_para_cena(la, lo) for la, lo in coords_osm)
                )
                alvos.append(AlvoSnap2D(id_alvo=f"osm:{i_o}", pontos=pts_osm, eh_polilinha=True))
        return alvos

    def _aplicar_snap_cursor(
        self,
        pt_cena: QPointF,
        *,
        ignorar_trecho: int | None = None,
        ignorar_marcador: tuple[str, int] | None = None,
        snap_ativo: bool = True,
    ) -> tuple[int, int, bool]:
        alvos = self._coletar_alvos_snap_cena(
            ignorar_trecho=ignorar_trecho,
            ignorar_marcador=ignorar_marcador,
        )
        raio_c = min(50.0, self._raio_cena_tolerancia(12.0))
        res = calcular_snap_2d(
            Ponto2D(pt_cena.x(), pt_cena.y()),
            alvos,
            raio_snap=raio_c,
            snap_ativo=snap_ativo,
        )
        aplicado = res.tipo != TipoSnap2D.LIVRE
        pt_final = QPointF(res.coordenada.x, res.coordenada.y)
        if self._indicador_snap is not None:
            self._indicador_snap.setVisible(aplicado)
            if aplicado:
                self._indicador_snap.setPos(pt_final)
        la, lo = self.cena_para_e7(pt_final)
        return la, lo, aplicado

    # --- Menus de Contexto (`QMenu`) ---

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        if (
            self._modo == ModoFerramentaNavegacao.DESENHAR_TRILHA
            or self._suprimir_contexto_pos_clique_direito
        ):
            self._suprimir_contexto_pos_clique_direito = False
            event.accept()
            return
        self.abrir_menu_contexto_em(event.pos())
        event.accept()

    def abrir_menu_contexto_em(self, pos_viewport: QPoint) -> bool:
        """
        Abre o menu contextual correspondente ao elemento sob `pos_viewport`
        (vértice selecionado, marcador/rótulo, extremidade ou segmento de trecho).
        """
        pos_vp_f = QPointF(pos_viewport)
        pt_cena = self.mapToScene(pos_viewport)
        menu = QMenu(self)

        # 1. Alça de vértice de um trecho explicitamente selecionado tem prioridade máxima
        vert_sel = self._localizar_vertice_sob_cursor(pt_cena, apenas_trecho_selecionado=True)
        if vert_sel is not None:
            self._popular_menu_vertice(menu, vert_sel[0], vert_sel[1])
        else:
            # 2. Pino ou pílula visível de marcador (Destino, Estacionamento, Marco)
            marc = self._localizar_pino_marcador_em_viewport(
                pos_vp_f
            ) or self._localizar_rotulo_marcador_em_viewport(pos_vp_f)
            if marc is not None:
                self._popular_menu_marcador(menu, marc[0], marc[1])
            else:
                # 3. Extremidade / bifurcação de trecho ou segmento de spline
                vert_ext = self._localizar_vertice_sob_cursor(pt_cena)
                if vert_ext is not None:
                    self._popular_menu_vertice(menu, vert_ext[0], vert_ext[1])
                else:
                    seg = self._localizar_segmento_sob_cursor(pt_cena)
                    if seg is None:
                        return False
                    self._popular_menu_segmento(menu, *seg)

        executor = self._executor_menu_contexto
        if executor is not None:
            executor(menu, pos_viewport)
        else:  # pragma: no cover - delegado ao executor nativo QMenu.exec
            _executar_menu_nativo_padrao(menu, self.viewport().mapToGlobal(pos_viewport))
        return True

    def _popular_menu_vertice(self, menu: QMenu, indice_trecho: int, indice_vertice: int) -> None:
        mapa = self._obter_mapa_seguro()
        tr = mapa.trechos[indice_trecho]
        pt = tr.pontos[indice_vertice]
        coord = (int(pt.latitude), int(pt.longitude))

        self.trechos_selecionados = {indice_trecho}
        self.vertices_selecionados = {(indice_trecho, indice_vertice)}
        self.estacionamentos_selecionados.clear()
        self.destinos_selecionados.clear()
        self.marcos_selecionados.clear()
        self.selecao_alterada.emit()
        self.reconstruir_cena()

        acao_cont = menu.addAction("Continuar Nova Trilha a partir deste Nó")
        acao_cont.triggered.connect(lambda: self._iniciar_trilha_de_no(coord))

        acao_marco = menu.addAction("Adicionar Marco neste Nó")
        acao_marco.triggered.connect(
            lambda: self._controller.adicionar_marco(self._indice_pico, coord, titulo="Referência")
        )

        if 0 < indice_vertice < len(tr.pontos) - 1:
            acao_sep = menu.addAction("Separar Trecho neste Nó")
            acao_sep.triggered.connect(
                lambda: self._controller.dividir_trecho(
                    self._indice_pico, indice_trecho, indice_vertice - 1, coord
                )
            )

        if len(tr.pontos) > 2:
            menu.addSeparator()
            acao_rem = menu.addAction("Remover este Nó")
            acao_rem.triggered.connect(
                lambda: self._controller.remover_vertice_trecho(
                    self._indice_pico, indice_trecho, indice_vertice
                )
            )

    def _iniciar_trilha_de_no(self, coord_e7: tuple[int, int]) -> None:
        self.definir_modo_ferramenta(ModoFerramentaNavegacao.DESENHAR_TRILHA)
        self._pontos_rascunho_e7.append(coord_e7)
        self._rascunho_spline.adicionar_ponto(self.e7_para_cena(*coord_e7))

    def _popular_menu_marcador(self, menu: QMenu, tipo: str, indice: int) -> None:
        self.selecionar_marcador(tipo, indice)
        entidades_setores = [
            (uid, nome)
            for uid, nome, cat in self._listar_catalogo_seguro()
            if cat in ("grupo", "setor")
        ]

        if tipo == "destino":
            sub_vinc = menu.addMenu("Vincular Setor / Grupo")
            for uid, nome in entidades_setores:
                ac = sub_vinc.addAction(nome)
                ac.triggered.connect(
                    lambda _chk=False, u=uid: self._controller.atualizar_destino(
                        self._indice_pico, indice, alvo_uid=u
                    )
                )
            menu.addSeparator()
            ac_del = menu.addAction("Excluir Destino")
            ac_del.triggered.connect(self.excluir_selecao_atual)
        elif tipo == "estacionamento":
            sub_acesso = menu.addMenu("Tipo de Acesso")
            for rotulo, enum_v in (
                ("Carro de Passeio", int(croqui_pb2.TipoAcessoVeiculo.PASSEIO)),
                ("Veículo Alto", int(croqui_pb2.TipoAcessoVeiculo.ALTO)),
                ("4x4 Obrigatório", int(croqui_pb2.TipoAcessoVeiculo.QUATRO_POR_QUATRO)),
            ):
                ac = sub_acesso.addAction(rotulo)
                ac.triggered.connect(
                    lambda _chk=False, v=enum_v: self._controller.atualizar_estacionamento(
                        self._indice_pico, indice, tipo_veiculo=v
                    )
                )
            menu.addSeparator()
            ac_del = menu.addAction("Excluir Estacionamento")
            ac_del.triggered.connect(self.excluir_selecao_atual)
        else:
            sub_tipo = menu.addMenu("Tipo de Marco")
            for rotulo, enum_m in (
                (
                    "Bifurcação / Orientação",
                    int(croqui_pb2.TipoMarco.ORIENTACAO_BIFURCACAO),
                ),
                ("Água / Nascente", int(croqui_pb2.TipoMarco.AGUA)),
                ("Perigo / Atenção", int(croqui_pb2.TipoMarco.PERIGO)),
                ("Porteira / Cancela", int(croqui_pb2.TipoMarco.PORTEIRA)),
                ("Ancoragem de Rapel", int(croqui_pb2.TipoMarco.ANCORAGEM_RAPEL)),
                ("Trecho Técnico", int(croqui_pb2.TipoMarco.TRECHO_TECNICO)),
                ("Sinal de Celular", int(croqui_pb2.TipoMarco.SINAL_CELULAR)),
            ):
                ac = sub_tipo.addAction(rotulo)
                ac.triggered.connect(
                    lambda _chk=False, v=enum_m: self._controller.atualizar_marco(
                        self._indice_pico, indice, tipo=v
                    )
                )
            if entidades_setores:
                sub_conv = menu.addMenu("Converter em Destino de Setor")
                for uid, nome in entidades_setores:
                    ac = sub_conv.addAction(nome)
                    ac.triggered.connect(
                        lambda _chk=False, u=uid: self._controller.resolver_conflito_waypoint(
                            self._indice_pico, "marco", indice, alvo_uid=u
                        )
                    )
            menu.addSeparator()
            ac_del = menu.addAction("Excluir Marco")
            ac_del.triggered.connect(self.excluir_selecao_atual)

    def _popular_menu_segmento(
        self,
        menu: QMenu,
        indice_trecho: int,
        indice_segmento: int,
        lat_e7: int,
        lon_e7: int,
    ) -> None:
        self.selecionar_trechos([indice_trecho])
        coord = (lat_e7, lon_e7)

        ac_ins = menu.addAction("Inserir Nó Aqui")
        ac_ins.triggered.connect(
            lambda: self._controller.inserir_vertice_trecho(
                self._indice_pico, indice_trecho, indice_segmento, coord
            )
        )

        ac_div = menu.addAction("Dividir Trecho Aqui (Tesoura)")
        ac_div.triggered.connect(
            lambda: self._controller.dividir_trecho(
                self._indice_pico, indice_trecho, indice_segmento, coord
            )
        )

        sub_mod = menu.addMenu("Modalidade")
        for rotulo, enum_mod in (
            ("Trilha Fácil", int(croqui_pb2.ModalidadeTrecho.TRILHA_FACIL)),
            ("Trilha Íngreme", int(croqui_pb2.ModalidadeTrecho.TRILHA_INGREME)),
            ("Trepa-Pedra / Cabo", int(croqui_pb2.ModalidadeTrecho.TREPA_PEDRA_CABO)),
            ("Rapel", int(croqui_pb2.ModalidadeTrecho.RAPEL)),
        ):
            ac = sub_mod.addAction(rotulo)
            ac.triggered.connect(
                lambda _chk=False, m=enum_mod: self._controller.alterar_propriedades_trecho(
                    self._indice_pico, indice_trecho, modalidade=m
                )
            )

        ac_inv = menu.addAction("Inverter Sentido (A↔B)")
        ac_inv.triggered.connect(
            lambda: self._controller.alterar_propriedades_trecho(
                self._indice_pico, indice_trecho, inverter_pontos=True
            )
        )

        menu.addSeparator()
        ac_del = menu.addAction("Excluir Trecho")
        ac_del.triggered.connect(self.excluir_selecao_atual)

    # --- Eventos de Roda, Redimensionamento, Mouse e Teclado ---

    def wheelEvent(self, event: QWheelEvent) -> None:
        fator = 1.18 if event.angleDelta().y() > 0 else 1.0 / 1.18
        self.scale(fator, fator)
        self.atualizar_camada_satelite_viewport()
        self.atualizar_decluttering_rotulos()
        event.accept()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.atualizar_camada_satelite_viewport()
        self.atualizar_decluttering_rotulos()

    def _iniciar_arraste_vertice(self, i_t: int, i_v: int, pos_press_vp: QPointF) -> None:
        pts_e7 = self._pontos_trecho_e7[i_t]
        coord_orig = pts_e7[i_v]
        eh_ext = i_v in (0, len(pts_e7) - 1)
        self.estacionamentos_selecionados.clear()
        self.destinos_selecionados.clear()
        self.marcos_selecionados.clear()
        if i_t not in self.trechos_selecionados:
            self.trechos_selecionados = {i_t}
            self.vertices_selecionados = {(i_t, i_v)}
            self.selecao_alterada.emit()
            self.reconstruir_cena()
        else:
            self.vertices_selecionados = {(i_t, i_v)}
            self.selecao_alterada.emit()
        self._arraste_vertice = _EstadoArrasteVertice(
            indice_trecho=i_t,
            indice_vertice=i_v,
            coord_inicial_e7=coord_orig,
            eh_extremidade=eh_ext,
            pos_press_vp=QPointF(pos_press_vp),
            nova_coord_e7=coord_orig,
        )

    def _iniciar_arraste_marcador(self, tipo: str, idx: int, pos_press_vp: QPointF) -> None:
        self.selecionar_marcador(tipo, idx)
        reg = self._itens_marcadores[(tipo, idx)]
        self._arraste_marcador = _EstadoArrasteMarcador(
            tipo=tipo,
            indice=idx,
            coord_inicial_e7=reg.coord_e7,
            pos_press_vp=QPointF(pos_press_vp),
            nova_coord_e7=reg.coord_e7,
        )

    def _deformar_cena_arraste_vertice_ao_vivo(
        self, est: _EstadoArrasteVertice, nova_lat: int, nova_lon: int
    ) -> None:
        est.nova_coord_e7 = (nova_lat, nova_lon)
        novo_pt = self.e7_para_cena(nova_lat, nova_lon)
        coord_orig = est.coord_inicial_e7

        if est.eh_extremidade:
            for t_idx, pts_orig_e7 in self._pontos_trecho_e7.items():
                alterou = False
                if pts_orig_e7[0] == coord_orig:
                    self._pontos_trecho_cena[t_idx][0] = novo_pt
                    self._alcas_vertice[(t_idx, 0)].setPos(novo_pt)
                    alterou = True
                if pts_orig_e7[-1] == coord_orig:
                    idx_f = len(pts_orig_e7) - 1
                    self._pontos_trecho_cena[t_idx][idx_f] = novo_pt
                    self._alcas_vertice[(t_idx, idx_f)].setPos(novo_pt)
                    alterou = True
                if alterou:
                    caminho = construir_caminho_spline_catmull_rom(self._pontos_trecho_cena[t_idx])
                    self._itens_trecho[t_idx].setPath(caminho)
                    if t_idx in self._itens_halo_trecho:
                        self._itens_halo_trecho[t_idx].setPath(caminho)
            for reg in self._itens_marcadores.values():
                if reg.coord_e7 == coord_orig:
                    reg.pos_cena = novo_pt
                    reg.pino.setPos(novo_pt)
                    reg.pilula.setPos(novo_pt)
        else:
            i_t = est.indice_trecho
            i_v = est.indice_vertice
            self._pontos_trecho_cena[i_t][i_v] = novo_pt
            self._alcas_vertice[(i_t, i_v)].setPos(novo_pt)
            caminho = construir_caminho_spline_catmull_rom(self._pontos_trecho_cena[i_t])
            self._itens_trecho[i_t].setPath(caminho)
            if i_t in self._itens_halo_trecho:
                self._itens_halo_trecho[i_t].setPath(caminho)

        self.atualizar_decluttering_rotulos()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self._panning_origem = event.position()
            self._panning_botao = Qt.MouseButton.MiddleButton
            self._panning_moveu = False
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        pos_vp = event.position()
        pt_cena = self.mapToScene(pos_vp.toPoint())
        snap_ativo = not bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)

        if event.button() == Qt.MouseButton.RightButton:
            if self._modo == ModoFerramentaNavegacao.DESENHAR_TRILHA:
                self._suprimir_contexto_pos_clique_direito = True
                if self._pontos_rascunho_e7:
                    self._pontos_rascunho_e7.pop()
                    self._rascunho_spline.desfazer_ultimo_ponto()
                else:
                    self.definir_modo_ferramenta(ModoFerramentaNavegacao.SELECIONAR_MOVER)
                event.accept()
                return
            event.accept()
            return

        if self._modo == ModoFerramentaNavegacao.DESENHAR_TRILHA:
            s_lat, s_lon, _ = self._aplicar_snap_cursor(pt_cena, snap_ativo=snap_ativo)
            if not self._pontos_rascunho_e7 or self._pontos_rascunho_e7[-1] != (s_lat, s_lon):
                self._pontos_rascunho_e7.append((s_lat, s_lon))
                self._rascunho_spline.adicionar_ponto(self.e7_para_cena(s_lat, s_lon))
            event.accept()
            return

        if self._modo == ModoFerramentaNavegacao.DIVIDIR_TESOURA:
            seg = self._localizar_segmento_sob_cursor(pt_cena)
            if seg is not None:
                i_t, i_s, p_lat, p_lon = seg
                self._controller.dividir_trecho(self._indice_pico, i_t, i_s, (p_lat, p_lon))
                self.definir_modo_ferramenta(ModoFerramentaNavegacao.SELECIONAR_MOVER)
            event.accept()
            return

        if self._modo == ModoFerramentaNavegacao.ADICIONAR_ESTACIONAMENTO:
            s_lat, s_lon, _ = self._aplicar_snap_cursor(pt_cena, snap_ativo=snap_ativo)
            idx_e = self._controller.adicionar_estacionamento(
                self._indice_pico, (s_lat, s_lon), nome="Estacionamento"
            )
            self.definir_modo_ferramenta(ModoFerramentaNavegacao.SELECIONAR_MOVER)
            self.selecionar_marcador("estacionamento", idx_e)
            event.accept()
            return

        if self._modo == ModoFerramentaNavegacao.ADICIONAR_DESTINO:
            s_lat, s_lon, _ = self._aplicar_snap_cursor(pt_cena, snap_ativo=snap_ativo)
            idx_sel_d: int | None = None
            if self._alvo_uid_pendente_destino:
                mapa_atual = self._obter_mapa_seguro()
                idx_existente = next(
                    (
                        idx_d
                        for idx_d, d in enumerate(mapa_atual.destinos)
                        if d.alvo_uid == self._alvo_uid_pendente_destino
                    ),
                    None,
                )
                if idx_existente is not None:
                    self._controller.atualizar_destino(
                        self._indice_pico,
                        idx_existente,
                        localizacao_e7=(s_lat, s_lon),
                    )
                    idx_sel_d = idx_existente
                else:
                    idx_sel_d = self._controller.adicionar_destino(
                        self._indice_pico,
                        self._alvo_uid_pendente_destino,
                        (s_lat, s_lon),
                    )
            self.definir_modo_ferramenta(ModoFerramentaNavegacao.SELECIONAR_MOVER)
            if idx_sel_d is not None:
                self.selecionar_marcador("destino", idx_sel_d)
            event.accept()
            return

        if self._modo == ModoFerramentaNavegacao.ADICIONAR_MARCO:
            s_lat, s_lon, _ = self._aplicar_snap_cursor(pt_cena, snap_ativo=snap_ativo)
            idx_m = self._controller.adicionar_marco(
                self._indice_pico, (s_lat, s_lon), titulo="Referência"
            )
            self.definir_modo_ferramenta(ModoFerramentaNavegacao.SELECIONAR_MOVER)
            self.selecionar_marcador("marco", idx_m)
            event.accept()
            return

        shift_ativo = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if not shift_ativo:
            # 1. Vértice de trecho selecionado ou anel de bifurcação
            vert_prio = self._localizar_vertice_sob_cursor(
                pt_cena, apenas_trecho_selecionado=True
            ) or self._localizar_vertice_sob_cursor(pt_cena, apenas_bifurcacao=True)
            if vert_prio is not None:
                self._iniciar_arraste_vertice(vert_prio[0], vert_prio[1], pos_vp)
                event.accept()
                return

            # 2. Pino ou rótulo visível de marcador (Destino, Estacionamento, Marco)
            marc = self._localizar_pino_marcador_em_viewport(
                pos_vp
            ) or self._localizar_rotulo_marcador_em_viewport(pos_vp)
            if marc is not None:
                self._iniciar_arraste_marcador(marc[0], marc[1], pos_vp)
                event.accept()
                return

            # 3. Extremidade livre de trecho
            vert_livre = self._localizar_vertice_sob_cursor(pt_cena)
            if vert_livre is not None:
                self._iniciar_arraste_vertice(vert_livre[0], vert_livre[1], pos_vp)
                event.accept()
                return

        seg = self._localizar_segmento_sob_cursor(pt_cena)
        if seg is not None:
            i_t = seg[0]
            self.estacionamentos_selecionados.clear()
            self.destinos_selecionados.clear()
            self.marcos_selecionados.clear()
            if shift_ativo:
                if i_t in self.trechos_selecionados:
                    self.trechos_selecionados.remove(i_t)
                else:
                    self.trechos_selecionados.add(i_t)
            else:
                self.trechos_selecionados = {i_t}
                self.vertices_selecionados.clear()
            self.selecao_alterada.emit()
            self.reconstruir_cena()
            event.accept()
            return

        if shift_ativo:
            self._inicio_caixa_rubber = pt_cena
            self._retangulo_rubber = QGraphicsRectItem(QRectF(pt_cena, pt_cena))
            pen_rb = QPen(QColor("#2563eb"), 1.2, Qt.PenStyle.DashLine)
            pen_rb.setCosmetic(True)
            self._retangulo_rubber.setPen(pen_rb)
            self._retangulo_rubber.setBrush(QBrush(QColor(37, 99, 235, 35)))
            self._retangulo_rubber.setZValue(35.0)
            self._cena.addItem(self._retangulo_rubber)
            event.accept()
            return

        self._panning_origem = pos_vp
        self._panning_botao = Qt.MouseButton.LeftButton
        self._panning_moveu = False
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._modo == ModoFerramentaNavegacao.DESENHAR_TRILHA
        ):
            self.finalizar_desenho_trilha()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._panning_origem is not None:
            delta = event.position() - self._panning_origem
            if abs(delta.x()) + abs(delta.y()) >= 3.0:
                self._panning_moveu = True
            self._panning_origem = event.position()
            self.horizontalScrollBar().setValue(
                self.horizontalScrollBar().value() - round(delta.x())
            )
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - round(delta.y()))
            self.atualizar_camada_satelite_viewport()
            self.atualizar_decluttering_rotulos()
            event.accept()
            return

        pos_vp = event.position()
        pt_cena = self.mapToScene(pos_vp.toPoint())
        lat_e7, lon_e7 = self.cena_para_e7(pt_cena)
        self.coordenada_cursor_alterada.emit(lat_e7, lon_e7)
        snap_ativo = not bool(event.modifiers() & Qt.KeyboardModifier.AltModifier)

        if self._arraste_vertice is not None:
            est_v = self._arraste_vertice
            if (pos_vp - est_v.pos_press_vp).manhattanLength() >= 2.0:
                est_v.moveu = True
            s_lat, s_lon, _ = self._aplicar_snap_cursor(
                pt_cena, ignorar_trecho=est_v.indice_trecho, snap_ativo=snap_ativo
            )
            self._deformar_cena_arraste_vertice_ao_vivo(est_v, s_lat, s_lon)
            event.accept()
            return

        if self._arraste_marcador is not None:
            est_m = self._arraste_marcador
            if (pos_vp - est_m.pos_press_vp).manhattanLength() >= 3.0:
                est_m.moveu = True
            if est_m.moveu:
                s_lat, s_lon, _ = self._aplicar_snap_cursor(
                    pt_cena,
                    ignorar_marcador=(est_m.tipo, est_m.indice),
                    snap_ativo=snap_ativo,
                )
                est_m.nova_coord_e7 = (s_lat, s_lon)
                reg = self._itens_marcadores.get((est_m.tipo, est_m.indice))
                if reg is not None:
                    novo_pt = self.e7_para_cena(s_lat, s_lon)
                    reg.pos_cena = novo_pt
                    reg.pino.setPos(novo_pt)
                    reg.pilula.setPos(novo_pt)
                    self.atualizar_decluttering_rotulos()
            event.accept()
            return

        if self._inicio_caixa_rubber is not None and self._retangulo_rubber is not None:
            ret = QRectF(self._inicio_caixa_rubber, pt_cena).normalized()
            self._retangulo_rubber.setRect(ret)
            event.accept()
            return

        if self._modo == ModoFerramentaNavegacao.DESENHAR_TRILHA:
            s_lat, s_lon, _ = self._aplicar_snap_cursor(pt_cena, snap_ativo=snap_ativo)
            self._rascunho_spline.atualizar_cursor_elastico(self.e7_para_cena(s_lat, s_lon))
        elif self._modo in (
            ModoFerramentaNavegacao.ADICIONAR_ESTACIONAMENTO,
            ModoFerramentaNavegacao.ADICIONAR_DESTINO,
            ModoFerramentaNavegacao.ADICIONAR_MARCO,
        ):
            self._aplicar_snap_cursor(pt_cena, snap_ativo=snap_ativo)
        elif self._modo == ModoFerramentaNavegacao.SELECIONAR_MOVER:
            novo_hover = self._localizar_pino_marcador_em_viewport(
                pos_vp
            ) or self._localizar_rotulo_marcador_em_viewport(pos_vp)
            if novo_hover != self._marcador_hover:
                self._marcador_hover = novo_hover
                self.atualizar_decluttering_rotulos()
            sobre_elemento = (
                novo_hover is not None
                or self._localizar_vertice_sob_cursor(pt_cena) is not None
                or self._localizar_segmento_sob_cursor(pt_cena) is not None
            )
            self.setCursor(
                Qt.CursorShape.PointingHandCursor
                if sobre_elemento
                else Qt.CursorShape.OpenHandCursor
            )
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            event.accept()
            return

        if self._panning_origem is not None and event.button() == self._panning_botao:
            foi_clique_simples_esquerdo = (
                self._panning_botao == Qt.MouseButton.LeftButton and not self._panning_moveu
            )
            self._panning_origem = None
            self._panning_botao = None
            self._panning_moveu = False
            self._aplicar_cursor_padrao_modo()
            if foi_clique_simples_esquerdo and self.possui_selecao():
                self.limpar_selecao()
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton and self._arraste_vertice is not None:
            est_v = self._arraste_vertice
            self._arraste_vertice = None
            if self._indicador_snap is not None:
                self._indicador_snap.setVisible(False)
            if est_v.moveu and est_v.nova_coord_e7 != est_v.coord_inicial_e7:
                self._controller.mover_vertice_trecho(
                    self._indice_pico,
                    est_v.indice_trecho,
                    est_v.indice_vertice,
                    est_v.nova_coord_e7,
                    mover_conectados=True,
                )
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton and self._arraste_marcador is not None:
            est_m = self._arraste_marcador
            self._arraste_marcador = None
            if self._indicador_snap is not None:
                self._indicador_snap.setVisible(False)
            if est_m.moveu and est_m.nova_coord_e7 != est_m.coord_inicial_e7:
                if est_m.tipo == "estacionamento":
                    self._controller.atualizar_estacionamento(
                        self._indice_pico,
                        est_m.indice,
                        localizacao_e7=est_m.nova_coord_e7,
                    )
                elif est_m.tipo == "destino":
                    self._controller.atualizar_destino(
                        self._indice_pico,
                        est_m.indice,
                        localizacao_e7=est_m.nova_coord_e7,
                    )
                else:
                    self._controller.atualizar_marco(
                        self._indice_pico,
                        est_m.indice,
                        localizacao_e7=est_m.nova_coord_e7,
                    )
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton and self._inicio_caixa_rubber is not None:
            pt_fim = self.mapToScene(event.position().toPoint())
            ret = QRectF(self._inicio_caixa_rubber, pt_fim).normalized()
            self._inicio_caixa_rubber = None
            self._aplicar_selecao_retangular(ret)
            self.reconstruir_cena()
            event.accept()
            return

        super().mouseReleaseEvent(event)

    def _aplicar_selecao_retangular(self, ret_cena: QRectF) -> None:
        self.trechos_selecionados.clear()
        self.vertices_selecionados.clear()
        self.estacionamentos_selecionados.clear()
        self.destinos_selecionados.clear()
        self.marcos_selecionados.clear()

        if ret_cena.width() < 3.0 and ret_cena.height() < 3.0:
            self.selecao_alterada.emit()
            return

        mapa = self._obter_mapa_seguro()
        for i_t, tr in enumerate(mapa.trechos):
            pts_dentro = 0
            for i_v, pt in enumerate(tr.pontos):
                if ret_cena.contains(self.e7_para_cena(pt.latitude, pt.longitude)):
                    self.vertices_selecionados.add((i_t, i_v))
                    pts_dentro += 1
            if pts_dentro > 0 and pts_dentro == len(tr.pontos):
                self.trechos_selecionados.add(i_t)
        for i_e, est in enumerate(mapa.estacionamentos):
            if ret_cena.contains(
                self.e7_para_cena(est.localizacao.latitude, est.localizacao.longitude)
            ):
                self.estacionamentos_selecionados.add(i_e)
        for i_d, dest in enumerate(mapa.destinos):
            if ret_cena.contains(
                self.e7_para_cena(dest.localizacao.latitude, dest.localizacao.longitude)
            ):
                self.destinos_selecionados.add(i_d)
        for i_m, marco in enumerate(mapa.marcos):
            if ret_cena.contains(
                self.e7_para_cena(marco.localizacao.latitude, marco.localizacao.longitude)
            ):
                self.marcos_selecionados.add(i_m)
        self.selecao_alterada.emit()

    def finalizar_desenho_trilha(
        self,
        *,
        modalidade: int = croqui_pb2.ModalidadeTrecho.TRILHA_FACIL,
    ) -> bool:
        """Conclui o rascunho em andamento como um novo `TrechoNavegacao` se houver `>= 2` pontos."""
        pts = list(self._pontos_rascunho_e7)
        self._pontos_rascunho_e7.clear()
        self._rascunho_spline.limpar()
        if len(pts) >= 2:
            idx_novo = self._controller.adicionar_trecho(
                self._indice_pico,
                pts,
                nome="Nova Trilha",
                modalidade=modalidade,
            )
            self.definir_modo_ferramenta(ModoFerramentaNavegacao.SELECIONAR_MOVER)
            self.selecionar_trechos([idx_novo])
            return True
        self.reconstruir_cena()
        return False

    def excluir_selecao_atual(self) -> None:
        """Remove em lote todos os trechos, vértices parciais e pontos selecionados."""
        if not self.possui_selecao():
            return
        verts_parciais = [
            (i_t, i_v)
            for (i_t, i_v) in self.vertices_selecionados
            if i_t not in self.trechos_selecionados
        ]
        self._controller.excluir_selecao_em_lote(
            self._indice_pico,
            indices_trechos=sorted(self.trechos_selecionados),
            vertices_trechos=verts_parciais,
            indices_estacionamentos=sorted(self.estacionamentos_selecionados),
            indices_destinos=sorted(self.destinos_selecionados),
            indices_marcos=sorted(self.marcos_selecionados),
        )
        self.limpar_selecao()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._modo == ModoFerramentaNavegacao.DESENHAR_TRILHA:
                self.finalizar_desenho_trilha()
                event.accept()
                return
        if event.key() == Qt.Key.Key_Escape:
            self._pontos_rascunho_e7.clear()
            self._rascunho_spline.limpar()
            self.limpar_selecao()
            self.definir_modo_ferramenta(ModoFerramentaNavegacao.SELECIONAR_MOVER)
            event.accept()
            return
        if event.key() == Qt.Key.Key_Backspace:
            if self._modo == ModoFerramentaNavegacao.DESENHAR_TRILHA and self._pontos_rascunho_e7:
                self._pontos_rascunho_e7.pop()
                self._rascunho_spline.desfazer_ultimo_ponto()
                event.accept()
                return
            self.excluir_selecao_atual()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Delete:
            self.excluir_selecao_atual()
            event.accept()
            return
        super().keyPressEvent(event)
