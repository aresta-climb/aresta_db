# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

# Copyright (C) 2026 ARESTA
import unittest

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QUndoStack
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QGraphicsRectItem,
    QGraphicsSceneContextMenuEvent,
    QGraphicsSceneMouseEvent,
    QPushButton,
    QStyleOptionGraphicsItem,
)

from aresta_api.proto.generated import croqui_pb2
from editor.controllers.mapas_controller import MapasController
from editor.models.croqui_model import CroquiModel
from editor.views.dialogos_sistema_fake import usar_dialogos_sistema_fake
from editor.views.widget_editor_mapas import CenaDesenho, VisualizadorMapa, WidgetEditorMapas


def _criar_evento_mouse_cena(
    tipo: QEvent.Type,
    *,
    pos: QPointF | None = None,
    scene_pos: QPointF | None = None,
    button: Qt.MouseButton = Qt.MouseButton.LeftButton,
    modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier,
) -> QGraphicsSceneMouseEvent:
    ev = QGraphicsSceneMouseEvent(tipo)
    ev.setButton(button)
    ev.setButtons(button)
    ev.setModifiers(modifiers)
    if pos is not None:
        ev.setPos(pos)
    if scene_pos is not None:
        ev.setScenePos(scene_pos)
    elif pos is not None:
        ev.setScenePos(pos)
    return ev


def _criar_evento_contexto_cena(
    *,
    pos: QPointF | None = None,
    scene_pos: QPointF | None = None,
    screen_pos: QPoint | None = None,
) -> QGraphicsSceneContextMenuEvent:
    ev = QGraphicsSceneContextMenuEvent(QEvent.Type.GraphicsSceneContextMenu)
    if pos is not None:
        ev.setPos(pos)
    if scene_pos is not None:
        ev.setScenePos(scene_pos)
    elif pos is not None:
        ev.setScenePos(pos)
    if screen_pos is not None:
        ev.setScreenPos(screen_pos)
    return ev


def _pintar_item_em_imagem(item, tamanho: int = 80) -> QImage:
    img = QImage(tamanho, tamanho, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)
    painter.translate(tamanho / 2, tamanho / 2)
    item.paint(painter, QStyleOptionGraphicsItem(), None)
    painter.end()
    return img


def _contem_cor_aproximada(img: QImage, alvo: QColor, tol: int = 25) -> bool:
    for x in range(img.width()):
        for y in range(img.height()):
            c = img.pixelColor(x, y)
            if (
                c.alpha() > 200
                and abs(c.red() - alvo.red()) <= tol
                and abs(c.green() - alvo.green()) <= tol
                and abs(c.blue() - alvo.blue()) <= tol
            ):
                return True
    return False


def _criar_contexto_editor_real(
    qtbot=None,
    *,
    caminho_imagem: str = "imagens/mapa_teste.webp",
    executor_menu=None,
    executor_dialogo=None,
):
    croqui = croqui_pb2.Croqui(uid="crq_editor_real1", nome="Pico Real")
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "set_editor_real1"
    setor.nome = "Setor Real"
    mapa = setor.mapas.add(
        caminho_imagem_mapa=caminho_imagem,
        largura_mapa=1000,
        altura_mapa=1000,
    )
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = MapasController(model, undo_stack)
    widget = WidgetEditorMapas(
        mapas_controller=controller,
        croqui_model=model,
        executor_menu=executor_menu,
        executor_dialogo=executor_dialogo,
    )
    if qtbot is not None:
        qtbot.addWidget(widget)
    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    return widget, model, controller, undo_stack, croqui, setor, mapa, proxy_mapa


class TestCenaDesenho(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance()
        if not cls.app:
            cls.app = QApplication([])

    def test_fluxo_interacao_modo_conversao(self):
        """Simula o fluxo real de seleção por área no modo de conversão convertendo box em círculo."""
        widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = (
            _criar_contexto_editor_real()
        )
        poi = mapa.pontos_de_interesse.add(uid="poi_box_conv")
        poi.retangulo.x = 120
        poi.retangulo.y = 120
        poi.retangulo.comprimento = 40
        poi.retangulo.largura = 40

        widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")
        widget.iniciar_modo_conversao()
        cena = widget.dados_atuais["cena"]

        # 1. Mouse Press
        evento_press = _criar_evento_mouse_cena(
            QEvent.Type.GraphicsSceneMousePress, scene_pos=QPointF(100, 100)
        )
        cena.mousePressEvent(evento_press)

        self.assertIsNotNone(cena.item_selecao)
        self.assertEqual(widget.selection_origin, QPointF(100, 100))

        # 2. Mouse Move
        evento_move = _criar_evento_mouse_cena(
            QEvent.Type.GraphicsSceneMouseMove, scene_pos=QPointF(200, 250)
        )
        cena.mouseMoveEvent(evento_move)

        rect = cena.item_selecao.rect()
        self.assertEqual(rect.width(), 100)
        self.assertEqual(rect.height(), 150)

        # 3. Mouse Release -> converte retângulo dentro da área para círculo
        evento_release = _criar_evento_mouse_cena(
            QEvent.Type.GraphicsSceneMouseRelease, scene_pos=QPointF(200, 250)
        )
        cena.mouseReleaseEvent(evento_release)

        self.assertIsNone(cena.item_selecao)
        self.assertIsNone(widget.selection_origin)
        self.assertFalse(widget.modo_conversao)
        self.assertTrue(mapa.pontos_de_interesse[0].HasField("circulo"))

    def test_interacao_modo_desenho(self):
        """Garante que o modo de desenho de área livre adiciona e desfaz pontos via eventos Qt reais."""
        widget, _model, _ctrl, _stack, _croqui, _setor, _mapa, proxy_mapa = (
            _criar_contexto_editor_real()
        )
        widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")
        widget.iniciar_modo_desenho(widget.dados_atuais)
        cena = widget.dados_atuais["cena"]

        evento_esq = _criar_evento_mouse_cena(
            QEvent.Type.GraphicsSceneMousePress,
            scene_pos=QPointF(50, 50),
            button=Qt.MouseButton.LeftButton,
        )
        cena.mousePressEvent(evento_esq)
        self.assertEqual(widget.pontos_desenho, [QPointF(50, 50)])

        evento_dir = _criar_evento_mouse_cena(
            QEvent.Type.GraphicsSceneMousePress,
            scene_pos=QPointF(50, 50),
            button=Qt.MouseButton.RightButton,
        )
        cena.mousePressEvent(evento_dir)
        self.assertEqual(widget.pontos_desenho, [])
        self.assertFalse(widget.modo_desenho)


def test_slider_bulk_vazio_reseta_para_zero(qtbot):
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    # Testa para circular
    widget.slider_circ.setValue(50)
    widget.ao_pressionar_slider_bulk("circulo")
    widget.ao_soltar_slider_bulk("circulo")

    assert widget.slider_circ.value() == 0
    assert widget.label_circ.text() == "0%"

    # Testa para box/retângulo
    widget.slider_box.setValue(50)
    widget.ao_pressionar_slider_bulk("retangulo")
    widget.ao_soltar_slider_bulk("retangulo")

    assert widget.slider_box.value() == 0
    assert widget.label_box.text() == "0%"


def test_configurar_lista_mapas_todos_niveis(qtbot):
    croqui = croqui_pb2.Croqui()

    # Grupo com Mapa
    sg_grupo = croqui.setores_ou_grupos.add()
    sg_grupo.grupo.conteudo.nome = "Grupo Teste"
    mapa_grupo = sg_grupo.grupo.conteudo.mapas.add()
    mapa_grupo.caminho_imagem_mapa = "mapa_grupo.webp"

    # Setor dentro do Grupo com Mapa
    subsetor = sg_grupo.grupo.conteudo.setores.add()
    subsetor.conteudo.nome = "Sub-Setor Teste"
    mapa_subsetor = subsetor.conteudo.mapas.add()
    mapa_subsetor.caminho_imagem_mapa = "mapa_subsetor.webp"

    # Setor raiz com Mapa
    sg_setor = croqui.setores_ou_grupos.add()
    sg_setor.setor.conteudo.nome = "Setor Teste"
    mapa_setor = sg_setor.setor.conteudo.mapas.add()
    mapa_setor.caminho_imagem_mapa = "mapa_setor.webp"

    model = CroquiModel(croqui)
    controller = MapasController(model, QUndoStack())
    widget = WidgetEditorMapas(mapas_controller=controller, croqui_model=model)
    qtbot.addWidget(widget)

    widget.configurar_lista_mapas()

    assert widget.list_widget.count() == 3

    # Mapa do Grupo
    item_grupo = widget.list_widget.item(0)
    assert item_grupo.text() == "mapa_grupo.webp"
    assert item_grupo.data(Qt.ItemDataRole.UserRole) == ("grupo", 0, 0)

    # Mapa do Sub-Setor (dentro do Grupo)
    item_subsetor = widget.list_widget.item(1)
    assert item_subsetor.text() == "mapa_subsetor.webp"
    assert item_subsetor.data(Qt.ItemDataRole.UserRole) == ("subsetor", 0, 0, 0)

    # Mapa do Setor
    item_setor = widget.list_widget.item(2)
    assert item_setor.text() == "mapa_setor.webp"
    assert item_setor.data(Qt.ItemDataRole.UserRole) == ("setor", 1, 0)


def test_configurar_lista_mapas_inclui_escaladas_e_permite_selecao(qtbot):
    croqui = croqui_pb2.Croqui()

    # 1. Escalada dentro de Setor direto
    sg_setor = croqui.setores_ou_grupos.add()
    sg_setor.setor.conteudo.nome = "Bloco da Entrada"
    escalada_boulder = sg_setor.setor.conteudo.escaladas.add()
    escalada_boulder.boulder.nome = "Sit Start do Bloco"
    mapa_boulder = escalada_boulder.mapas.add()
    mapa_boulder.caminho_imagem_mapa = "imagens/boulder_sit_start_p0.webp"
    mapa_boulder.largura_mapa = 1000
    mapa_boulder.altura_mapa = 800

    # 2. Escalada dentro de Sub-setor de um Grupo
    sg_grupo = croqui.setores_ou_grupos.add()
    sg_grupo.grupo.conteudo.nome = "Grupo Alto"
    subsetor = sg_grupo.grupo.conteudo.setores.add()
    subsetor.conteudo.nome = "Parede Principal"
    escalada_via = subsetor.conteudo.escaladas.add()
    escalada_via.via_esportiva.nome = "Fissura do Meio"
    mapa_via = escalada_via.mapas.add()
    mapa_via.caminho_imagem_mapa = "imagens/via_fissura_p0.webp"
    mapa_via.largura_mapa = 1200
    mapa_via.altura_mapa = 900

    model = CroquiModel(croqui)
    controller = MapasController(model, QUndoStack())
    widget = WidgetEditorMapas(mapas_controller=controller, croqui_model=model)
    qtbot.addWidget(widget)

    widget.configurar_lista_mapas()

    assert widget.list_widget.count() == 2

    # Verifica item 0 (boulder no setor)
    item_boulder = widget.list_widget.item(0)
    assert item_boulder.text() == "boulder_sit_start_p0.webp"
    assert item_boulder.data(Qt.ItemDataRole.UserRole) == ("escalada_setor", 0, 0, 0)

    # Seleciona o boulder e verifica que carregou o mapa
    widget.list_widget.setCurrentItem(item_boulder)
    assert widget.msg_mapa_proxy.caminho_imagem_mapa == "imagens/boulder_sit_start_p0.webp"
    assert widget.dados_atuais["tipo"] == "escalada_setor"

    # Verifica item 1 (via no sub-setor do grupo)
    item_via = widget.list_widget.item(1)
    assert item_via.text() == "via_fissura_p0.webp"
    assert item_via.data(Qt.ItemDataRole.UserRole) == ("escalada_subsetor", 1, 0, 0, 0)

    # Seleciona a via e verifica que carregou o mapa
    widget.list_widget.setCurrentItem(item_via)
    assert widget.msg_mapa_proxy.caminho_imagem_mapa == "imagens/via_fissura_p0.webp"
    assert widget.dados_atuais["tipo"] == "escalada_subsetor"


def test_selecao_mantida_apos_atualizacao(qtbot):
    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    mapa = sg.setor.conteudo.mapas.add()
    mapa.caminho_imagem_mapa = "mapa.png"

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = MapasController(model, undo_stack)
    widget = WidgetEditorMapas(mapas_controller=controller, croqui_model=model)
    qtbot.addWidget(widget)

    widget.configurar_lista_mapas()
    widget.list_widget.setCurrentRow(0)

    # Dispara reconstrução da lista via notificação real de croqui salvo
    model.notificar_croqui_salvo()

    assert widget.list_widget.count() == 1
    current = widget.list_widget.currentItem()
    assert current is not None
    assert current.data(Qt.ItemDataRole.UserRole) == ("setor", 0, 0)


def test_zoom_nao_reseta_ao_alterar_pontos(qtbot):
    from PySide6.QtGui import QTransform

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    msg_mapa = croqui_pb2.Mapa()
    poi = msg_mapa.pontos_de_interesse.add()
    poi.uid = "p1"

    widget.carregar_mapa(msg_mapa, reset_zoom=True)

    # Configura zoom artificial
    transform = QTransform().scale(2.0, 2.0)
    widget.visualizador.setTransform(transform)

    # Recarrega preservando o zoom
    widget.carregar_mapa(msg_mapa, reset_zoom=False)

    assert widget.visualizador.transform().m11() == 2.0
    assert widget.visualizador.transform().m22() == 2.0


def test_deletar_poi_com_tecla_delete(qtbot):
    widget, _model, _ctrl, undo_stack, _croqui, _setor, mapa, proxy_mapa = (
        _criar_contexto_editor_real(qtbot)
    )
    poi = mapa.pontos_de_interesse.add()
    poi.uid = "poi_1"
    poi.rotulo = "POI 1"
    poi.retangulo.x = 10
    poi.retangulo.y = 10
    poi.retangulo.comprimento = 20
    poi.retangulo.largura = 20

    widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")
    assert len(widget.itens_poi) == 1
    item = list(widget.itens_poi.values())[0]

    # Selecionar o item na cena e pressionar Delete
    item.setSelected(True)
    qtbot.keyClick(widget.visualizador.viewport(), Qt.Key.Key_Delete)

    assert len(mapa.pontos_de_interesse) == 0
    assert len(widget.itens_poi) == 0

    undo_stack.undo()
    assert len(mapa.pontos_de_interesse) == 1
    assert mapa.pontos_de_interesse[0].uid == "poi_1"


def test_renomear_poi_no_mapa(qtbot):
    def _escolher_renomear(menu, _pos):
        return next((a for a in menu.actions() if a.text() == "Renomear Ponto de Interesse"), None)

    def _preencher_dialogo(dialogo: QDialog) -> int:
        dialogo.input_id.setText("poi_novo")
        dialogo.input_label.setText("Label Novo")
        return int(QDialog.DialogCode.Accepted)

    widget, _model, _ctrl, undo_stack, _croqui, _setor, mapa, proxy_mapa = (
        _criar_contexto_editor_real(
            qtbot,
            executor_menu=_escolher_renomear,
            executor_dialogo=_preencher_dialogo,
        )
    )
    poi = mapa.pontos_de_interesse.add()
    poi.uid = "poi_antigo"
    poi.rotulo = "Label Antigo"
    poi.circulo.x = 50
    poi.circulo.y = 50
    poi.circulo.raio = 15

    widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")
    item = widget.itens_poi[0]

    evento = _criar_evento_contexto_cena(pos=QPointF(50, 50), screen_pos=QPoint(100, 100))
    item.contextMenuEvent(evento)

    assert mapa.pontos_de_interesse[0].uid == "poi_novo"
    assert mapa.pontos_de_interesse[0].rotulo == "Label Novo"

    undo_stack.undo()
    assert mapa.pontos_de_interesse[0].uid == "poi_antigo"
    assert mapa.pontos_de_interesse[0].rotulo == "Label Antigo"


def test_poi_snapping_to_integers():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from PySide6.QtCore import QPointF
    from PySide6.QtWidgets import (
        QGraphicsEllipseItem,
        QGraphicsPolygonItem,
        QGraphicsRectItem,
        QGraphicsScene,
    )

    from editor.views.widget_editor_mapas import (
        ItemBoundingCirculo,
        ItemBoundingPoligono,
        ItemBoundingQuadrado,
        ItemBoundingRetangulo,
    )

    cena = QGraphicsScene()

    # Test ItemBoundingRetangulo
    box_dict = {"retangulo": {"x": 100, "y": 100, "comprimento": 50, "largura": 50}}
    box = ItemBoundingRetangulo(box_dict, lambda: None)
    cena.addItem(box)

    mudanca = QGraphicsRectItem.GraphicsItemChange.ItemPositionChange
    novo_valor = QPointF(10.4, 20.6)
    snapped_valor = box.itemChange(mudanca, novo_valor)

    assert snapped_valor.x() == 10.0
    assert snapped_valor.y() == 21.0

    # Test ItemBoundingCirculo
    circ_dict = {"circulo": {"x": 100, "y": 100, "raio": 25}}
    circ = ItemBoundingCirculo(circ_dict, lambda: None)
    cena.addItem(circ)

    mudanca_circ = QGraphicsEllipseItem.GraphicsItemChange.ItemPositionChange
    novo_valor_circ = QPointF(10.5, 20.4)
    snapped_valor_circ = circ.itemChange(mudanca_circ, novo_valor_circ)

    assert snapped_valor_circ.x() == 10.0
    assert snapped_valor_circ.y() == 20.0

    # Test ItemBoundingQuadrado
    quad_dict = {"quadrado": {"x": 100, "y": 100, "lado": 50}}
    quad = ItemBoundingQuadrado(quad_dict, lambda: None)
    cena.addItem(quad)

    mudanca_quad = QGraphicsRectItem.GraphicsItemChange.ItemPositionChange
    novo_valor_quad = QPointF(10.4, 20.6)
    snapped_valor_quad = quad.itemChange(mudanca_quad, novo_valor_quad)

    assert snapped_valor_quad.x() == 10.0
    assert snapped_valor_quad.y() == 21.0

    # Test Polygon (Area Livre)
    poly_dict = {"poligono": {"coordenadas": [0, 0, 10, 0, 10, 10]}}
    poly = ItemBoundingPoligono(poly_dict, lambda x: None, lambda y: None)
    cena.addItem(poly)

    mudanca_poly = QGraphicsPolygonItem.GraphicsItemChange.ItemPositionChange
    snapped_valor_poly = poly.itemChange(mudanca_poly, QPointF(5.9, 6.1))

    assert snapped_valor_poly.x() == 6.0
    assert snapped_valor_poly.y() == 6.0


class TestWidgetEditorMapasLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance()
        if not cls.app:
            cls.app = QApplication([])

    def test_lista_mapas_expansivel_na_sidebar(self):
        from PySide6.QtWidgets import QSizePolicy

        from editor.views.widget_editor_mapas import WidgetEditorMapas

        widget = WidgetEditorMapas()

        # O list_widget deve ter politica vertical Expanding para maximizar a área útil de seleção de mapas
        self.assertEqual(
            widget.list_widget.sizePolicy().verticalPolicy(), QSizePolicy.Policy.Expanding
        )


def test_mapas_gerais_sao_listados_e_carregados(qtbot):
    from aresta_api.proto.generated.croqui_pb2 import Croqui

    croqui = Croqui()
    mapa_geral = croqui.mapas_gerais.conteudo.mapas.add()
    mapa_geral.caminho_imagem_mapa = "mapa_geral_1.jpg"

    model = CroquiModel(croqui)
    controller = MapasController(model, QUndoStack())
    widget = WidgetEditorMapas(mapas_controller=controller, croqui_model=model)
    qtbot.addWidget(widget)
    widget.configurar_lista_mapas()

    items = [widget.list_widget.item(i).text() for i in range(widget.list_widget.count())]
    assert "mapa_geral_1.jpg" in items

    widget.selecionar_mapa_por_indices(-1, 0)
    assert widget.msg_mapa_proxy is not None
    assert widget.msg_mapa_proxy.caminho_imagem_mapa == "mapa_geral_1.jpg"


def test_hover_out_em_modo_linkagem_restaura_highlight(qtbot):
    """[TDD] Garante que ao sair do hover de um card durante modo linkagem, o destaque ciano retorne."""
    from PySide6.QtGui import QColor

    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    # Prepara mock de mapa com 1 POI
    mapa = croqui_pb2.Mapa()
    poi = mapa.pontos_de_interesse.add()
    poi.uid = "poi_1"
    poi.retangulo.x = 10
    poi.retangulo.y = 10
    poi.retangulo.comprimento = 20
    poi.retangulo.largura = 20

    # Cria a referência e adiciona o poi_1
    ref = mapa.referencias.add()
    ref.pontos_uids.append("poi_1")

    proxy_mapa = ReadOnlyProxy(mapa)
    widget.set_mapa_atual(proxy_mapa)

    # Inicia modo linkagem
    widget.iniciar_modo_linkagem(0, ref)

    item_visual = widget.itens_poi[0]

    # Verifica que ficou ciano (destacado)
    assert item_visual.brush.color() == QColor(0, 255, 255, 150)

    # Simula hover_in vindo do painel de referencias (fica ciano)
    widget.destacar_pois_temporariamente(["poi_1"])
    assert item_visual.brush.color() == QColor(0, 255, 255, 150)

    # Simula hover_out (deve voltar para ciano, não para o verde padrão)
    widget.remover_destaque_pois()
    assert item_visual.brush.color() == QColor(0, 255, 255, 150)


def test_clique_poi_atualiza_cor_imediato(qtbot):
    """[TDD] Verifica se clicar num POI no modo linkagem atualiza o highlight imediatamente."""
    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    poi = mapa.pontos_de_interesse.add()
    poi.uid = "poi_1"
    poi.retangulo.x = 10
    poi.retangulo.y = 10
    poi.retangulo.comprimento = 20
    poi.retangulo.largura = 20
    ref = mapa.referencias.add()

    widget.set_mapa_atual(proxy_mapa)

    # Inicia modo linkagem
    widget.iniciar_modo_linkagem(0, ref)
    item_visual = widget.itens_poi[0]

    # Inicialmente não está na ref, então a cor deve ser a padrão (não ciano)
    assert item_visual.brush.color() != QColor(0, 255, 255, 150)

    # Simula o clique no POI no modo linkagem
    widget.tratar_clique_poi_linkagem("poi_1")

    # Agora deve estar ciano e gravado no modelo
    assert item_visual.brush.color() == QColor(0, 255, 255, 150)
    assert list(mapa.referencias[0].pontos_uids) == ["poi_1"]


def test_clique_poi_chama_handler_com_id_correto(qtbot):
    """[TDD] Verifica se o clique no POI chama o _clique_handler com o ID extraido do pt_dict."""
    from editor.views.widget_editor_mapas import ItemBoundingRetangulo

    pt_dict = {"id": "poi_123", "retangulo": {"x": 10, "y": 10, "comprimento": 20, "largura": 20}}
    item = ItemBoundingRetangulo(pt_dict, lambda x: None)

    cliques: list[str] = []

    def handler(pid: str) -> bool:
        cliques.append(pid)
        return True

    item.set_clique_handler(handler)

    evento = _criar_evento_mouse_cena(
        QEvent.Type.GraphicsSceneMousePress,
        pos=QPointF(5, 5),
        modifiers=Qt.KeyboardModifier.NoModifier,
    )
    evento.ignore()

    item.mousePressEvent(evento)

    assert cliques == ["poi_123"]
    assert evento.isAccepted() is True


def test_iniciar_modo_camera_nao_crash_e_cria_overlay(qtbot):
    """[TDD] Verifica se iniciar_modo_camera inicializa ItemCameraOverlay sem erros."""
    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import ItemCameraOverlay, WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    ref = mapa.referencias.add()

    proxy_mapa = ReadOnlyProxy(mapa)
    widget.set_mapa_atual(proxy_mapa)

    # Isso falhava com NameError antes da correção
    widget.iniciar_modo_camera(0, ref)

    assert widget.modo_camera is True
    assert widget.camera_ref_idx == 0
    assert widget.referencia_camera_ativa == ref
    assert isinstance(widget.item_camera_overlay, ItemCameraOverlay)

    # Verifica se parando o modo a overlay é removida
    widget.parar_modo_camera()
    assert widget.modo_camera is False
    assert getattr(widget, "item_camera_overlay", None) is None


def test_iniciar_modo_camera_destaca_pois_ciano(qtbot):
    """[TDD] Verifica se ao iniciar o modo câmera os POIs da referência ficam destacados em ciano."""
    from PySide6.QtGui import QColor

    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    poi = mapa.pontos_de_interesse.add()
    poi.uid = "poi_cam"
    poi.retangulo.x = 10
    poi.retangulo.y = 10
    poi.retangulo.comprimento = 20
    poi.retangulo.largura = 20

    ref = mapa.referencias.add()
    ref.pontos_uids.append("poi_cam")

    proxy_mapa = ReadOnlyProxy(mapa)
    widget.set_mapa_atual(proxy_mapa)

    widget.iniciar_modo_camera(0, ref)

    item_visual = widget.itens_poi[0]
    assert item_visual.brush.color() == QColor(0, 255, 255, 150)


def test_salvar_ajuste_camera_converte_para_int(qtbot):
    """[TDD] Verifica se o salvamento do ajuste converte posicao_horizontal e vertical para inteiro."""
    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    mapa.referencias.add()

    widget.set_mapa_atual(proxy_mapa)

    widget.iniciar_modo_camera(0, proxy_mapa.referencias[0])
    widget.salvar_ajuste_camera()

    ref_salva = mapa.referencias[0]
    assert ref_salva.HasField("ajuste_de_camera")
    assert isinstance(ref_salva.ajuste_de_camera.posicao_horizontal, int)
    assert isinstance(ref_salva.ajuste_de_camera.posicao_vertical, int)

    # Verifica se o modo câmera foi finalizado e a overlay removida
    assert widget.modo_camera is False
    assert getattr(widget, "item_camera_overlay", None) is None


def test_remover_destaque_restaura_highlight_camera(qtbot):
    """[TDD] Garante que ao sair do hover no modo câmera, o destaque ciano retorne aos POIs."""
    from PySide6.QtGui import QColor

    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    poi = mapa.pontos_de_interesse.add()
    poi.uid = "poi_1"
    poi.retangulo.x = 10
    poi.retangulo.y = 10
    poi.retangulo.comprimento = 20
    poi.retangulo.largura = 20

    ref = mapa.referencias.add()
    ref.pontos_uids.append("poi_1")

    proxy_mapa = ReadOnlyProxy(mapa)
    widget.set_mapa_atual(proxy_mapa)

    widget.iniciar_modo_camera(0, ref)
    item_visual = widget.itens_poi[0]

    # Simula hover_in para outro elemento (destaca outro ou o mesmo em ciano do hover)
    widget.destacar_pois_temporariamente(["poi_1"])

    # Simula hover_out (tem que voltar ao estado Ciano da câmera, e não pro verde nativo)
    widget.remover_destaque_pois()

    assert item_visual.brush.color() == QColor(0, 255, 255, 150)


def test_hover_referencia_sem_camera_oculta_overlay_existente(qtbot):
    """[TDD] Verifica se o destaque da câmera (roxo/magenta) some quando passa o hover em uma ref sem câmera."""
    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()

    ref_com_cam = mapa.referencias.add()
    ref_com_cam.ajuste_de_camera.posicao_horizontal = 100
    ref_com_cam.ajuste_de_camera.posicao_vertical = 100
    ref_com_cam.ajuste_de_camera.zoom = 1.0

    ref_sem_cam = mapa.referencias.add()

    proxy_mapa = ReadOnlyProxy(mapa)
    widget.set_mapa_atual(proxy_mapa)

    # 1. Hover na referência com câmera -> Desenha overlay
    widget.destacar_pois_temporariamente(ref_com_cam)
    assert getattr(widget, "item_hover_camera_overlay", None) is not None
    assert widget.item_hover_camera_overlay.isVisible() is True

    # 2. Hover em uma referência sem câmera (ou a mesma referência após exclusão da câmera)
    widget.destacar_pois_temporariamente(ref_sem_cam)

    # O overlay precisa ficar invisível!
    assert widget.item_hover_camera_overlay.isVisible() is False


def test_set_mapa_atual_carrega_referencias(qtbot):
    """[TDD] Verifica se ao chamar set_mapa_atual as referências do mapa são carregadas no Painel de Referências."""
    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()

    # Adiciona 2 referências ao mapa
    mapa.referencias.add()
    mapa.referencias.add()

    proxy_mapa = ReadOnlyProxy(mapa)

    # Ao setar o mapa, o painel de referências DEVE exibir 2 cards (+ o botão adicionar/spacers)
    widget.set_mapa_atual(proxy_mapa)

    # Vamos contar quantos widgets CardReferencia existem no layout
    from editor.views.widget_painel_referencias import CardReferencia

    cards_count = 0
    layout = widget.painel_referencias.layout_cards
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item.widget() and isinstance(item.widget(), CardReferencia):
            cards_count += 1

    assert cards_count == 2, (
        "As referências não foram carregadas no Painel de Referências ao setar o mapa!"
    )


def test_item_camera_overlay_paint_nao_crasha(qtbot):
    """[TDD] Verifica se o paint do ItemCameraOverlay executa com sucesso sem quebrar por NameError (QPainter)."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter

    from editor.views.widget_editor_mapas import ItemCameraOverlay

    item = ItemCameraOverlay(QRectF(0, 0, 100, 100))
    image = QImage(200, 200, QImage.Format.Format_ARGB32)
    painter = QPainter(image)

    try:
        # Chama a função paint do item gráfico
        item.paint(painter, None, None)
    except NameError as e:
        import pytest

        pytest.fail(f"O método paint quebrou com NameError: {e}")
    finally:
        painter.end()


def test_camera_overlay_cor(qtbot):
    """[TDD] Verifica se a cor da linha da câmera é #6f42c1."""
    from PySide6.QtCore import QRectF

    from editor.views.widget_editor_mapas import ItemCameraOverlay

    item = ItemCameraOverlay(QRectF(0, 0, 100, 100))
    assert item.pen().color().name() == "#6f42c1", (
        "A cor do overlay não bate com a cor do botão (#6f42c1)"
    )


def test_salvar_ajuste_camera_parametros(qtbot):
    """[TDD] Verifica se o salvar ajuste de câmera persiste parâmetros corretos no controller real."""
    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    mapa.referencias.add()

    widget.set_mapa_atual(proxy_mapa)
    widget.dados_atuais["cena"].setSceneRect(0.0, 0.0, 1000.0, 1000.0)

    widget.iniciar_modo_camera(0, proxy_mapa.referencias[0])
    w_cam = 500.0
    h_cam = w_cam * (16.0 / 9.0)
    widget.item_camera_overlay.setRect(0.0, 0.0, w_cam, h_cam)
    widget.item_camera_overlay.setPos(500.0 - w_cam / 2.0, 500.0 - h_cam / 2.0)
    zoom_esperado = 1000.0 / widget.item_camera_overlay.sceneBoundingRect().width()

    widget.salvar_ajuste_camera()

    ref_salva = mapa.referencias[0]
    assert ref_salva.HasField("ajuste_de_camera")
    assert abs(ref_salva.ajuste_de_camera.zoom - zoom_esperado) < 0.01
    assert ref_salva.ajuste_de_camera.posicao_horizontal == 50
    assert ref_salva.ajuste_de_camera.posicao_vertical == 50


def test_label_modo_exibida(qtbot):
    """[TDD] Verifica se a label_modo existe e é exibida nos modos de câmera e linkagem."""
    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    assert hasattr(widget, "label_modo"), (
        "label_modo não existe, provavelmente ainda é label_desenho"
    )

    mapa = croqui_pb2.Mapa()
    ref = mapa.referencias.add()
    widget.carregar_mapa(mapa)
    widget.dados_atuais["cena"].setSceneRect(0.0, 0.0, 1000.0, 1000.0)

    # Teste Linkagem
    widget.iniciar_modo_linkagem(0, ref)
    assert widget.label_modo.isVisibleTo(widget)
    assert "MODO VINCULAÇÃO" in widget.label_modo.text()

    # Teste Camera
    widget.parar_modo_linkagem()
    widget.iniciar_modo_camera(0, ref)
    assert widget.label_modo.isVisibleTo(widget)
    assert "MODO CÂMERA" in widget.label_modo.text()


def test_linkar_pois_seleciona_pois(qtbot):
    """[TDD] Verifica se clicar em um POI no modo linkagem adiciona/remove ele da lista e persiste no controller."""
    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    ref = mapa.referencias.add()
    ref.pontos_uids.append("100")

    widget.set_mapa_atual(proxy_mapa)
    widget.iniciar_modo_linkagem(0, proxy_mapa.referencias[0])

    # 1. Clicar num POI que NÃO está na referência (ex: "200") -> DEVE ADICIONAR
    widget.tratar_clique_poi_linkagem("200")
    assert "200" in mapa.referencias[0].pontos_uids
    assert "100" in mapa.referencias[0].pontos_uids

    # 2. Clicar no POI que JÁ ESTÁ na referência (ex: "100") -> DEVE REMOVER
    widget.tratar_clique_poi_linkagem("100")
    assert "100" not in mapa.referencias[0].pontos_uids
    assert "200" in mapa.referencias[0].pontos_uids


def test_remover_ajuste_camera_limpa_field_e_salva(qtbot):
    """[TDD] Verifica se remover_ajuste_camera limpa a configuração de câmera e notifica o controller."""
    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    ref = mapa.referencias.add()
    ref.ajuste_de_camera.zoom = 2.0
    ref.ajuste_de_camera.posicao_horizontal = 50
    ref.ajuste_de_camera.posicao_vertical = 50

    widget.set_mapa_atual(proxy_mapa)
    widget.remover_ajuste_camera(0)

    assert not mapa.referencias[0].HasField("ajuste_de_camera")


def test_hover_referencia_desenha_camera_estatica(qtbot):
    """[TDD] Verifica se o hover desenha a caixa de câmera Magenta no mapa."""
    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    ref = mapa.referencias.add()
    ref.ajuste_de_camera.zoom = 1.0

    proxy_mapa = ReadOnlyProxy(mapa)
    widget.set_mapa_atual(proxy_mapa)

    assert getattr(widget, "item_hover_camera_overlay", None) is None

    widget.destacar_pois_temporariamente(ref)

    assert getattr(widget, "item_hover_camera_overlay", None) is not None
    assert widget.item_hover_camera_overlay.scene() == widget.dados_atuais["cena"]

    widget.remover_destaque_pois()
    assert getattr(widget, "item_hover_camera_overlay", None) is None


def test_linkagem_signal_conectado_no_editor_mapas(qtbot):
    """[TDD] Bug 1: Verifica se o sinal de iniciar/parar modo_linkagem do painel_referencias está conectado."""
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    widget.painel_referencias.iniciar_modo_linkagem.emit(0, "mock_ref")
    assert getattr(widget, "modo_linkagem", False)
    assert getattr(widget, "linkagem_ref", None) == "mock_ref"

    widget.painel_referencias.parar_modo_linkagem.emit()
    assert not getattr(widget, "modo_linkagem", True)


def test_salvar_ajuste_camera_compensa_posicao_cena(qtbot):
    """[TDD] Bug 2: Verifica se o centro da câmera salvo e carregado leva em conta scene_rect().x() e y()."""
    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    ref = mapa.referencias.add()
    ref.ajuste_de_camera.posicao_horizontal = 50
    ref.ajuste_de_camera.posicao_vertical = 50
    ref.ajuste_de_camera.zoom = 2.0

    widget.set_mapa_atual(proxy_mapa)
    widget.dados_atuais["cena"].setSceneRect(-50.0, -100.0, 1000.0, 1000.0)

    widget.iniciar_modo_camera(0, proxy_mapa.referencias[0])
    assert widget.item_camera_overlay.scenePos().x() == 200.0
    assert abs(widget.item_camera_overlay.scenePos().y() - (-44.44444444444446)) < 0.1

    widget.salvar_ajuste_camera()
    ref_nova = mapa.referencias[0]
    assert ref_nova.ajuste_de_camera.posicao_horizontal == 50
    assert ref_nova.ajuste_de_camera.posicao_vertical == 50


def test_item_camera_overlay_resize_pela_borda(qtbot):
    """[TDD] Verifica se arrastar o canto inferior direito redimensiona a câmera."""
    import math

    from PySide6.QtCore import QPointF, Qt

    from editor.views.widget_editor_mapas import ItemCameraOverlay

    item = ItemCameraOverlay(None)
    item.setRect(0, 0, 100, 100 * 16 / 9)

    class MockEvent:
        def __init__(self, pos, modifiers=Qt.KeyboardModifier.NoModifier):
            self._pos = pos
            self._modifiers = modifiers
            self.accepted = False

        def pos(self):
            return self._pos

        def scenePos(self):
            return self._pos

        def modifiers(self):
            return self._modifiers

        def accept(self):
            self.accepted = True

    press_event = MockEvent(QPointF(90, 100 * 16 / 9 - 10))
    item.mousePressEvent(press_event)
    assert item.resizing_corner

    move_event = MockEvent(QPointF(200, 200))
    item.mouseMoveEvent(move_event)
    assert item.rect().width() == 200
    assert math.isclose(item.rect().height(), 200 * 16 / 9)


def test_carregar_mapa_salva_card_camera_ativo(qtbot):
    """[TDD] Bug 4: Verifica se carregar_mapa salva card_camera_ativo."""
    from editor.views.widget_painel_referencias import PainelReferencias

    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    mapa = sg.setor.conteudo.mapas.add()
    mapa.referencias.add()
    model = CroquiModel(croqui)
    controller = MapasController(model, QUndoStack())

    painel = PainelReferencias(controller)
    qtbot.addWidget(painel)
    painel.msg_mapa_proxy = mapa
    painel.carregar_mapa(mapa)

    card = painel.layout_cards.itemAt(0).widget()
    card.btn_camera.setChecked(True)

    painel.carregar_mapa(mapa)

    assert painel.card_camera_ativo is not None
    assert not painel.card_camera_ativo.btn_salvar_camera.isHidden()

    painel.forcar_parada_camera()
    assert not painel.card_camera_ativo
    novo_card = painel.layout_cards.itemAt(0).widget()
    assert novo_card.btn_salvar_camera.isHidden()


def test_atualizar_lista_mapas_ignora_referencias(qtbot):
    """[TDD] Verifica se atualizações no campo 'referencias' não reconstroem a lista de mapas."""
    widget, model, _ctrl, _stack, croqui, _setor, mapa, _proxy = _criar_contexto_editor_real(qtbot)
    widget.configurar_lista_mapas()
    item_original = widget.list_widget.item(0)

    model.dado_alterado.emit(mapa, "referencias")
    assert widget.list_widget.item(0) is item_original

    model.dado_alterado.emit(mapa, "caminho_imagem_mapa")
    assert widget.list_widget.item(0) is not item_original


def test_atualizar_lista_mapas_ignora_campos_textuais_markdown(qtbot):
    """[TDD] Garante que alterações em campos textuais como 'conteudo', 'descricao' e 'notas' não reconstruam a lista de mapas."""
    widget, model, _ctrl, _stack, croqui, _setor, mapa, _proxy = _criar_contexto_editor_real(qtbot)
    widget.configurar_lista_mapas()
    item_original = widget.list_widget.item(0)

    campos_textuais = [
        "conteudo",
        "descricao",
        "notas",
        "observacao",
        "observacoes",
        "titulo",
        "nome",
    ]
    for campo in campos_textuais:
        model.dado_alterado.emit(croqui, campo)
        assert widget.list_widget.item(0) is item_original

    # Campos relevantes para a lista de mapas devem permitir atualização
    model.dado_alterado.emit(mapa, "caminho_imagem_mapa")
    assert widget.list_widget.item(0) is not item_original


def test_hover_camera_compensa_posicao_cena(qtbot):
    """[TDD] Verifica se o hover desenha a caixa de câmera levando em conta a posição da cena (x, y)."""
    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    ref = mapa.referencias.add()
    ref.ajuste_de_camera.zoom = 2.0
    ref.ajuste_de_camera.posicao_horizontal = 50
    ref.ajuste_de_camera.posicao_vertical = 50

    widget.set_mapa_atual(proxy_mapa)
    widget.dados_atuais["cena"].setSceneRect(-50.0, -100.0, 1000.0, 1000.0)

    widget.destacar_pois_temporariamente(proxy_mapa.referencias[0])

    assert widget.item_hover_camera_overlay.scenePos().x() == 200.0
    assert abs(widget.item_hover_camera_overlay.scenePos().y() - (-44.44444444444446)) < 0.1


def test_item_camera_overlay_resize_com_ctrl_from_center(qtbot):
    """[TDD] Verifica se o Ctrl+Drag no ItemCameraOverlay redimensiona a partir do centro sem pular."""
    import math

    from PySide6.QtCore import QPointF, Qt

    from editor.views.widget_editor_mapas import ItemCameraOverlay

    item = ItemCameraOverlay(None)
    item.setRect(0, 0, 100, 100 * 16 / 9)
    item.setPos(100, 100)  # center is at scene pos (150, 100 + 1600/18)

    class MockEvent:
        def __init__(self, pos, modifiers=Qt.KeyboardModifier.ControlModifier):
            self._pos = pos
            self._modifiers = modifiers
            self.accepted = False

        def pos(self):
            return self._pos

        def scenePos(self):
            return self._pos

        def modifiers(self):
            return self._modifiers

        def accept(self):
            self.accepted = True

    # Mouse press at scene center + 10, 10
    press_event = MockEvent(QPointF(160, 110))
    item.mousePressEvent(press_event)
    assert item.resizing_center

    # Mouse move to scene center + 50, 10
    move_event = MockEvent(QPointF(200, 110))
    item.mouseMoveEvent(move_event)

    # Diff X from center is 50. Initial diff was 10.
    # Total added width = 2 * (50 - 10) = 80.
    # New width = 100 + 80 = 180.
    assert item.rect().width() == 180.0
    assert math.isclose(item.rect().height(), 180 * 16 / 9)
    # The scene position must have adjusted so the center remains the same
    expected_center_x = 150
    actual_center_x = item.scenePos().x() + item.rect().width() / 2
    assert math.isclose(actual_center_x, expected_center_x)


class TestVisualizadorMapa(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance()
        if not cls.app:
            cls.app = QApplication([])

    def setUp(self):
        self.view = VisualizadorMapa()
        from PySide6.QtWidgets import QGraphicsRectItem, QGraphicsScene

        self.scene = QGraphicsScene(0, 0, 1000, 1000)
        self.view.setScene(self.scene)
        self.view.resize(400, 400)
        self.view.show()
        # Preencher barras de rolagem
        self.view.horizontalScrollBar().setRange(0, 600)
        self.view.verticalScrollBar().setRange(0, 600)
        self.view.horizontalScrollBar().setValue(300)
        self.view.verticalScrollBar().setValue(300)

        self.item = QGraphicsRectItem(100, 100, 50, 50)
        self.scene.addItem(self.item)

    def test_arrasto_fundo_mapa(self):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QMouseEvent

        # Clicar no fundo (50, 50)
        press_event = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress,
            QPointF(50.0, 50.0),
            QPointF(50.0, 50.0),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        self.view.mousePressEvent(press_event)

        self.assertTrue(self.view._arrastando_mapa)
        self.assertEqual(self.view.cursor().shape(), Qt.CursorShape.ClosedHandCursor)

        # Mover o mouse
        move_event = QMouseEvent(
            QMouseEvent.Type.MouseMove,
            QPointF(20.0, 30.0),  # delta de -30 e -20
            QPointF(20.0, 30.0),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        self.view.mouseMoveEvent(move_event)

        # O valor original era 300
        # novo valor = 300 - (-30) = 330
        self.assertEqual(self.view.horizontalScrollBar().value(), 330)
        self.assertEqual(self.view.verticalScrollBar().value(), 320)

        # Soltar mouse
        release_event = QMouseEvent(
            QMouseEvent.Type.MouseButtonRelease,
            QPointF(20.0, 30.0),
            QPointF(20.0, 30.0),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        self.view.mouseReleaseEvent(release_event)
        self.assertFalse(self.view._arrastando_mapa)
        self.assertEqual(self.view.cursor().shape(), Qt.CursorShape.OpenHandCursor)

    def test_arrasto_sobre_poi_nao_ativa_pan(self):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QMouseEvent

        # Clicar no item em coordenadas da view.
        # Item em 100, 100, mas a view está em scroll 300.
        # Precisamos de um ponto onde o itemAt retorne algo.
        # Para simplificar, movemos a cena inteira ou testamos diretamente o mock/spy
        # Vamos mapear a pos.
        pos_view = self.view.mapFromScene(125, 125)

        press_event = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress,
            QPointF(float(pos_view.x()), float(pos_view.y())),
            QPointF(float(pos_view.x()), float(pos_view.y())),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        self.view.mousePressEvent(press_event)

        self.assertFalse(self.view._arrastando_mapa)

    def test_arrasto_fundo_mapa_com_imagem(self):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor, QImage, QMouseEvent, QPixmap
        from PySide6.QtWidgets import QGraphicsPixmapItem

        # Adicionar imagem ao fundo
        img = QImage(200, 200, QImage.Format.Format_RGB32)
        img.fill(QColor("white"))
        pixmap = QPixmap.fromImage(img)
        item_img = QGraphicsPixmapItem(pixmap)
        item_img.setPos(0, 0)
        self.scene.addItem(item_img)

        # Clicar na imagem
        pos_view = self.view.mapFromScene(10, 10)
        press_event = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress,
            QPointF(float(pos_view.x()), float(pos_view.y())),
            QPointF(float(pos_view.x()), float(pos_view.y())),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        self.view.mousePressEvent(press_event)

        self.assertTrue(self.view._arrastando_mapa)
        self.assertEqual(self.view.cursor().shape(), Qt.CursorShape.ClosedHandCursor)

    def test_arrasto_fundo_mapa_pequeno(self):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor, QImage, QMouseEvent, QPixmap
        from PySide6.QtWidgets import QGraphicsPixmapItem

        # Simula o comportamento do _renderizar_mapa definindo um sceneRect enorme
        self.view.scene().clear()
        self.view.scene().setSceneRect(-50000, -50000, 100000, 100000)

        img = QImage(100, 100, QImage.Format.Format_RGB32)
        img.fill(QColor("blue"))
        pixmap = QPixmap.fromImage(img)
        item_img = QGraphicsPixmapItem(pixmap)
        item_img.setPos(0, 0)
        self.view.scene().addItem(item_img)

        # Como o sceneRect é enorme, os scrollbars devem ter range > 0,
        # permitindo o panning mesmo com uma imagem de 100x100.
        self.assertGreater(self.view.horizontalScrollBar().maximum(), 0)

        # Simulamos fitInView nos items
        self.view.fitInView(
            self.view.scene().itemsBoundingRect(), Qt.AspectRatioMode.KeepAspectRatio
        )

        # Mapeamos o clique no centro da imagem (50, 50 em coordenadas da cena)
        pos_view = self.view.mapFromScene(50, 50)
        press_event = QMouseEvent(
            QMouseEvent.Type.MouseButtonPress,
            QPointF(float(pos_view.x()), float(pos_view.y())),
            QPointF(float(pos_view.x()), float(pos_view.y())),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        self.view.mousePressEvent(press_event)
        self.assertTrue(self.view._arrastando_mapa)

        h_scroll_antes = self.view.horizontalScrollBar().value()

        # Mover
        move_event = QMouseEvent(
            QMouseEvent.Type.MouseMove,
            QPointF(float(pos_view.x() - 20), float(pos_view.y() - 20)),
            QPointF(float(pos_view.x() - 20), float(pos_view.y() - 20)),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        self.view.mouseMoveEvent(move_event)

        self.assertTrue(self.view._arrastando_mapa)

        h_scroll_depois = self.view.horizontalScrollBar().value()
        self.assertGreater(h_scroll_depois, h_scroll_antes)

    def test_resize_anchor(self):
        from PySide6.QtWidgets import QGraphicsView

        self.assertEqual(self.view.resizeAnchor(), QGraphicsView.ViewportAnchor.AnchorViewCenter)


def test_deletar_ou_adicionar_poi_nao_reseta_zoom(qtbot):
    """[TDD] Verifica se deletar ou adicionar um POI não reseta o zoom do mapa."""
    from PySide6.QtGui import QTransform

    widget, _model, controller, _stack, _croqui, _setor, mapa, proxy_mapa = (
        _criar_contexto_editor_real(qtbot)
    )
    p1 = mapa.pontos_de_interesse.add(uid="p1")
    p1.circulo.x = 50
    p1.circulo.y = 50
    p1.circulo.raio = 10
    p2 = mapa.pontos_de_interesse.add(uid="p2")
    p2.circulo.x = 120
    p2.circulo.y = 120
    p2.circulo.raio = 10

    widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")
    widget.visualizador.setTransform(QTransform().scale(2.5, 2.5))

    controller.deletar_poi(proxy_mapa, 0)
    assert len(widget.itens_poi) == 1
    assert widget.visualizador.transform().m11() == 2.5

    novo_poi = croqui_pb2.Mapa.PontoDeInteresse(uid="p3")
    novo_poi.circulo.x = 200
    novo_poi.circulo.y = 200
    novo_poi.circulo.raio = 15
    controller.adicionar_poi(proxy_mapa, novo_poi)
    assert len(widget.itens_poi) == 2
    assert widget.visualizador.transform().m11() == 2.5


def test_converter_item_para_circulo(qtbot):
    """[TDD] Verifica se o item pode ser convertido para circulo via metodo do widget."""
    from editor.views.widget_editor_mapas import ItemBoundingCirculo

    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    p = mapa.pontos_de_interesse.add(uid="poi_box")
    p.retangulo.x = 10
    p.retangulo.y = 20
    p.retangulo.comprimento = 40
    p.retangulo.largura = 30

    widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")
    item_ret = widget.itens_poi[0]

    widget.converter_item_para_circulo(item_ret)
    assert mapa.pontos_de_interesse[0].HasField("circulo")
    assert isinstance(widget.itens_poi[0], ItemBoundingCirculo)


def test_alterar_tipo_poi_nao_reseta_zoom(qtbot):
    """[TDD] Verifica se alterar o tipo de um POI (conversao) não reseta o zoom do mapa."""
    from PySide6.QtGui import QTransform

    from editor.views.widget_editor_mapas import ItemBoundingCirculo, ItemBoundingRetangulo

    widget, _model, controller, _stack, _croqui, _setor, mapa, proxy_mapa = (
        _criar_contexto_editor_real(qtbot)
    )
    p = mapa.pontos_de_interesse.add(uid="poi_conv_zoom")
    p.retangulo.x = 10
    p.retangulo.y = 20
    p.retangulo.comprimento = 40
    p.retangulo.largura = 40

    widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")
    item_existente = widget.itens_poi[0]
    assert isinstance(item_existente, ItemBoundingRetangulo)

    widget.visualizador.setTransform(QTransform().scale(3.0, 3.0))
    controller.converter_boxes_para_circulos(proxy_mapa, [0])

    assert widget.visualizador.transform().m11() == 3.0
    assert item_existente.scene() is None
    assert isinstance(widget.itens_poi[0], ItemBoundingCirculo)


def test_converter_item_para_retangulo(qtbot):
    """[TDD] Verifica se o item circular pode ser convertido para retangulo via metodo do widget."""
    from editor.views.widget_editor_mapas import ItemBoundingRetangulo

    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    p = mapa.pontos_de_interesse.add(uid="poi_circ")
    p.circulo.x = 50
    p.circulo.y = 60
    p.circulo.raio = 20

    widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")
    item_circ = widget.itens_poi[0]

    widget.converter_item_para_retangulo(item_circ)
    assert mapa.pontos_de_interesse[0].HasField("retangulo")
    assert isinstance(widget.itens_poi[0], ItemBoundingRetangulo)


def test_item_camera_overlay_is_visible_and_in_scene(qtbot):
    """[TDD] Verifica se o overlay da camera é instanciado corretamente, fica visível, é adicionado à cena e possui rect maior que zero."""
    from PySide6.QtWidgets import QGraphicsScene

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    # Cena real vazia e visualizador com viewport 0x0 para exercitar o fallback w_scene=800, h_scene=600
    cena = QGraphicsScene()
    widget.visualizador.setScene(cena)
    widget.visualizador.setFixedSize(0, 0)

    ref = croqui_pb2.Mapa.Referencia()
    widget.iniciar_modo_camera(0, ref)

    overlay = widget.item_camera_overlay

    # 1.2: A cena não pode ser nula e o overlay deve estar visível
    assert overlay is not None, "O overlay da câmera não foi criado."
    assert overlay.scene() is not None, "O overlay não foi adicionado à cena."
    assert overlay.isVisible(), "O overlay não está visível."

    # 1.3: A área do rect deve ser estritamente maior que zero
    rect = overlay.rect()
    area = rect.width() * rect.height()
    assert area > 0, (
        f"A área do overlay da câmera é zero ou menor (w={rect.width()}, h={rect.height()}). O componente não aparece na tela."
    )


def test_poi_bloqueado_no_modo_linkagem(qtbot):
    """[TDD] Verifica se a flag ItemIsMovable dos POIs é desativada durante a iniciação do modo de linkagem."""
    from PySide6.QtWidgets import QGraphicsItem, QGraphicsScene

    from editor.views.widget_editor_mapas import ItemBoundingRetangulo

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    box_dict = {"retangulo": {"x": 10, "y": 10, "comprimento": 50, "largura": 50}, "id": "teste"}
    item = ItemBoundingRetangulo(box_dict, lambda: None)
    item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)

    widget.itens_poi = {0: item}
    cena = QGraphicsScene()
    widget.visualizador.setScene(cena)
    widget.visualizador.scene().addItem(item)

    assert item.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsMovable, (
        "Condição inicial: POI deveria ser móvel."
    )

    ref = croqui_pb2.Mapa.Referencia()
    widget.iniciar_modo_linkagem(0, ref)

    assert not (item.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsMovable), (
        "O POI não teve seu movimento bloqueado durante a linkagem!"
    )

    widget.parar_modo_linkagem()

    assert item.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsMovable, (
        "O POI não teve seu movimento restaurado após a linkagem!"
    )


def test_dialogo_edicao_poi_com_cor(qtbot):
    """Testa se o diálogo de edição de POI permite selecionar e obter ID, Label e Cor."""
    from editor.views.widget_editor_mapas import DialogoEdicaoPOI

    dialogo = DialogoEdicaoPOI(id_atual="1", label_atual="Via Principal", cor_atual="#00E676")
    qtbot.addWidget(dialogo)

    id_val, label_val, cor_val, _ = dialogo.obter_valores()
    assert id_val == "1"
    assert label_val == "Via Principal"
    assert cor_val == "#00E676"

    # Altera valores via controles reais da UI (botão da paleta de cores)
    dialogo.input_id.setText("2")
    dialogo.input_label.setText("Variante")
    btn_vermelho = next(b for b in dialogo.findChildren(QPushButton) if "#FF1744" in b.toolTip())
    btn_vermelho.click()

    id_val, label_val, cor_val, _ = dialogo.obter_valores()
    assert id_val == "2"
    assert label_val == "Variante"
    assert cor_val == "#FF1744"

    # Testa seleção via botão "Outra..." usando diálogo de sistema fake
    btn_outra = next(b for b in dialogo.findChildren(QPushButton) if b.text() == "Outra...")
    with usar_dialogos_sistema_fake() as provedor:
        provedor.enfileirar_cor("#12AB34")
        btn_outra.click()
    assert dialogo.obter_valores()[2] == "#12AB34"


def test_item_trajeto_linha_criacao_e_spline(qtbot):
    """Testa a renderização do ItemTrajetoLinha e criação das alças de nó."""
    from PySide6.QtCore import QPointF
    from PySide6.QtWidgets import QGraphicsScene

    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    cena = QGraphicsScene()
    pt_dict = {
        "id": "via_1",
        "label": "Via Teste",
        "cor": "#FF6D00",
        "linha": {
            "estilo": "TRACEJADO",
            "espessura": 4,
            "conteudo": {
                "nos": [
                    {"x": 10, "y": 10, "tipo": 1, "rotulo": "1"},
                    {"x": 50, "y": 100, "tipo": 0, "rotulo": ""},
                    {"x": 80, "y": 200, "tipo": 5, "rotulo": ""},
                ]
            },
        },
    }

    item_linha = ItemTrajetoLinha(pt_dict, lambda item: None)
    cena.addItem(item_linha)

    assert len(item_linha.alcas) == 3
    assert not item_linha.path().isEmpty()
    assert item_linha.cor_hex == "#FF6D00"

    # Move uma alça e verifica se a spline é recalculada
    alca = item_linha.alcas[1]
    alca.setPos(QPointF(60, 120))
    assert pt_dict["linha"]["conteudo"]["nos"][1]["x"] == 60
    assert pt_dict["linha"]["conteudo"]["nos"][1]["y"] == 120


def _acionar_submenu_linha(item_linha, titulo_submenu: str, texto_acao: str) -> None:
    def _exec(menu, _pos):
        for acao in menu.actions():
            sub = acao.menu()
            if sub and titulo_submenu in acao.text():
                for sub_acao in sub.actions():
                    if texto_acao in sub_acao.text():
                        sub_acao.trigger()
                        return sub_acao
        return None

    item_linha.definir_executor_menu(_exec)
    item_linha.contextMenuEvent(
        _criar_evento_contexto_cena(pos=QPointF(50, 50), screen_pos=QPoint(100, 100))
    )


def test_item_trajeto_linha_alterar_tipo_no_e_estilo(qtbot):
    """Testa a alteração de tipo de nó e estilos visuais do trajeto pelo menu real."""
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "v1",
        "cor": "#FF1744",
        "linha": {
            "estilo": "SOLIDO",
            "conteudo": {
                "nos": [
                    {"x": 0, "y": 0, "tipo": 1},
                    {"x": 50, "y": 50, "tipo": 0},
                    {"x": 100, "y": 100, "tipo": 5},
                ]
            },
        },
    }
    item_linha = ItemTrajetoLinha(pt_dict, lambda item: None)

    # Altera tipo do nó do meio para Chapeleta (tipo 3)
    item_linha.alterar_tipo_no(1, 3)
    assert item_linha.pt_dict["linha"]["conteudo"]["nos"][1]["tipo"] == 3

    # Altera estilo do traço para PONTILHADO via menu de contexto
    _acionar_submenu_linha(item_linha, "Estilo do Traço", "Pontilhado")
    assert item_linha.pen().style() == Qt.PenStyle.DotLine

    # Altera cor para Ciano via menu de contexto
    _acionar_submenu_linha(item_linha, "Mudar Cor", "Ciano")
    assert item_linha.cor_hex == "#00E5FF"


def test_item_trajeto_linha_inserir_e_remover_no(qtbot):
    """Testa inserção e remoção de nós intermediários na linha."""
    from PySide6.QtCore import QPointF

    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "v1",
        "linha": {
            "conteudo": {"nos": [{"x": 0, "y": 0, "tipo": 1}, {"x": 100, "y": 100, "tipo": 5}]}
        },
    }
    item_linha = ItemTrajetoLinha(pt_dict, lambda item: None)
    assert len(item_linha.alcas) == 2

    # Insere nó em (50, 50)
    item_linha.inserir_no_em_posicao(QPointF(50, 50))
    assert len(item_linha.pt_dict["linha"]["conteudo"]["nos"]) == 3
    assert item_linha.pt_dict["linha"]["conteudo"]["nos"][1]["x"] == 50
    assert len(item_linha.alcas) == 3

    # Remove nó do meio
    item_linha.remover_no(1)
    assert len(item_linha.pt_dict["linha"]["conteudo"]["nos"]) == 2
    assert len(item_linha.alcas) == 2

    # Tentativa de remover abaixo de 2 nós não deve diminuir mais
    item_linha.remover_no(0)
    assert len(item_linha.pt_dict["linha"]["conteudo"]["nos"]) == 2


def test_modo_nova_rota_fluxo_completo(qtbot):
    """Testa o fluxo de criação de nova rota com início, nós intermediários, desfecho e persistência real."""
    widget, _model, _ctrl, _stack, _croqui, setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")

    dados_rota = {"nome": "Fenda do Baú", "tipo": "via_esportiva", "grau": "7a", "nova": True}
    widget.iniciar_modo_nova_rota(dados_rota, widget.dados_atuais)
    assert widget.modo_nova_rota is True
    assert not widget.label_modo.isHidden()

    # Adiciona pontos
    widget.adicionar_ponto_nova_rota(QPointF(10, 10))
    widget.adicionar_ponto_nova_rota(QPointF(30, 80))
    widget.adicionar_ponto_nova_rota(QPointF(50, 150))
    assert len(widget.pontos_nova_rota) == 3

    # Desfaz um ponto
    widget.desfazer_ponto_nova_rota()
    assert len(widget.pontos_nova_rota) == 2

    # Adiciona novamente
    widget.adicionar_ponto_nova_rota(QPointF(60, 200))
    assert len(widget.pontos_nova_rota) == 3

    # Finaliza modo
    widget.finalizar_modo_nova_rota()
    assert widget.modo_nova_rota is False
    assert widget.label_modo.isHidden()

    assert len(setor.escaladas) == 1
    assert setor.escaladas[0].via_esportiva.nome == "Fenda do Baú"
    assert len(mapa.pontos_de_interesse) == 1
    assert len(mapa.pontos_de_interesse[0].linha.conteudo.nos) == 3
    assert len(mapa.referencias) == 1


def test_modo_nova_rota_cancelamento_e_teclado(qtbot):
    """Testa cancelamento de nova rota e atalhos de teclado."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QKeyEvent

    from editor.views.widget_editor_mapas import CenaDesenho, WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    cena = CenaDesenho(widget)
    widget.visualizador.setScene(cena)
    dados = {"cena": cena, "itens_bb": []}
    widget.dados_atuais = dados

    dados_rota = {"nome": "Via Teste"}
    widget.iniciar_modo_nova_rota(dados_rota, dados)
    widget.adicionar_ponto_nova_rota(QPointF(20, 20))

    # Pressiona ESC no visualizador
    evento_esc = QKeyEvent(
        QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier
    )
    widget.visualizador.keyPressEvent(evento_esc)

    assert widget.modo_nova_rota is False
    assert len(widget.pontos_nova_rota) == 0


def test_item_trajeto_linha_mover_linha_completa_move_nos_e_alcas(qtbot):
    """TDD Item 1: Ao mover o traçado todo, os nós e alças devem mover junto e atualizar as coordenadas."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtWidgets import QGraphicsScene, QGraphicsSceneMouseEvent

    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "v1",
        "linha": {
            "conteudo": {
                "nos": [
                    {"x": 10, "y": 20, "tipo": 1},
                    {"x": 50, "y": 60, "tipo": 0},
                    {"x": 100, "y": 120, "tipo": 5},
                ]
            }
        },
    }
    item_linha = ItemTrajetoLinha(pt_dict, lambda item: None)
    cena = QGraphicsScene()
    cena.addItem(item_linha)

    # As alças devem ser itens filhos de item_linha
    for alca in item_linha.alcas:
        assert alca.parentItem() == item_linha

    # Simula clique e arrasto da linha completa em (dx=30, dy=40)
    evento_press = QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMousePress)
    evento_press.setScenePos(QPointF(50, 60))
    evento_press.setButton(Qt.MouseButton.LeftButton)
    item_linha.mousePressEvent(evento_press)

    item_linha.setPos(30, 40)

    evento_release = QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMouseRelease)
    evento_release.setScenePos(QPointF(80, 100))
    evento_release.setButton(Qt.MouseButton.LeftButton)
    item_linha.mouseReleaseEvent(evento_release)

    # Após soltar, as coordenadas dos nós devem ter sido deslocadas por (30, 40)
    nos = item_linha.pt_dict["linha"]["conteudo"]["nos"]
    assert nos[0]["x"] == 40 and nos[0]["y"] == 60
    assert nos[1]["x"] == 80 and nos[1]["y"] == 100
    assert nos[2]["x"] == 130 and nos[2]["y"] == 160

    # item_linha.pos() deve ser mantido normalizado em (0, 0)
    assert item_linha.pos().x() == 0 and item_linha.pos().y() == 0

    # E as alças na cena devem estar exatamente em (40, 60), (80, 100), (130, 160)
    assert item_linha.alcas[0].scenePos().x() == 40 and item_linha.alcas[0].scenePos().y() == 60
    assert item_linha.alcas[1].scenePos().x() == 80 and item_linha.alcas[1].scenePos().y() == 100
    assert item_linha.alcas[2].scenePos().x() == 130 and item_linha.alcas[2].scenePos().y() == 160


def test_item_trajeto_linha_mover_no_individual_mantem_outros_nos_e_spline_consistente(qtbot):
    """TDD Item 2: Ao mover um nó individual, o traçado ajusta suavemente mantendo os outros nós travados."""
    from PySide6.QtCore import QPointF
    from PySide6.QtWidgets import QGraphicsScene

    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "v1",
        "linha": {
            "conteudo": {
                "nos": [
                    {"x": 10, "y": 20, "tipo": 1},
                    {"x": 50, "y": 60, "tipo": 0},
                    {"x": 100, "y": 120, "tipo": 5},
                ]
            }
        },
    }
    item_linha = ItemTrajetoLinha(pt_dict, lambda item: None)
    cena = QGraphicsScene()
    cena.addItem(item_linha)

    # Move apenas o nó do meio para (70, 80)
    alca_meio = item_linha.alcas[1]
    alca_meio.setPos(QPointF(70, 80))

    nos = item_linha.pt_dict["linha"]["conteudo"]["nos"]
    assert nos[0]["x"] == 10 and nos[0]["y"] == 20  # Inalterado
    assert nos[1]["x"] == 70 and nos[1]["y"] == 80  # Movido
    assert nos[2]["x"] == 100 and nos[2]["y"] == 120  # Inalterado

    # O início do path deve ser exatamente o nó 0 e o fim o nó 2
    path = item_linha.path()
    assert not path.isEmpty()
    ponto_inicial = path.pointAtPercent(0.0)
    ponto_final = path.pointAtPercent(1.0)
    assert round(ponto_inicial.x()) == 10 and round(ponto_inicial.y()) == 20
    assert round(ponto_final.x()) == 100 and round(ponto_final.y()) == 120


def test_alca_no_trajeto_formatos_semanticos_e_badge_inicio(qtbot):
    """TDD Item 3: Nós semânticos (Início/Base, Chapeleta, Top, Crux) têm formatos visuais e badge com número."""
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "5",
        "cor": "#FF6D00",
        "linha": {
            "conteudo": {
                "nos": [
                    {"x": 10, "y": 20, "tipo": 1, "rotulo": ""},
                    {"x": 50, "y": 60, "tipo": 3, "rotulo": ""},
                    {"x": 100, "y": 120, "tipo": 5, "rotulo": ""},
                ]
            }
        },
    }
    item_linha = ItemTrajetoLinha(pt_dict, lambda item: None)
    alca_inicio = item_linha.alcas[0]

    # Início da via deve exibir o número da via ("5") como padrão quando rótulo está vazio
    assert alca_inicio.obter_rotulo_exibicao() == "5"
    assert alca_inicio.rect().width() >= 20

    # Se definir um rótulo explícito, deve usá-lo
    item_linha.pt_dict["linha"]["conteudo"]["nos"][0]["rotulo"] = "5A"
    alca_inicio.atualizar_estilo()
    assert alca_inicio.obter_rotulo_exibicao() == "5A"

    # Testa outros tipos semânticos
    alca_chapeleta = item_linha.alcas[1]
    assert alca_chapeleta.no_dict["tipo"] == 3

    alca_top = item_linha.alcas[2]
    assert alca_top.no_dict["tipo"] == 5


def test_item_bounding_circulo_e_box_texto_centralizado_dentro(qtbot):
    """TDD Item 4: Círculos e retângulos exibem texto posicionado dentro da forma quando texto_visivel está presente."""
    from editor.views.widget_editor_mapas import ItemBoundingCirculo, ItemBoundingRetangulo

    # Círculo com texto_visivel "A"
    circ_dict = {
        "id": "A",
        "label": "Setor A",
        "texto_visivel": "A",
        "circulo": {"x": 100, "y": 100, "raio": 40},
    }
    item_circ = ItemBoundingCirculo(circ_dict, lambda item: None)
    assert item_circ.item_texto.isVisible() is True
    assert item_circ.item_texto.toPlainText() == "A"

    # O centro do círculo local é (0, 0). O texto deve estar centralizado ao redor de (0, 0)
    pos_texto = item_circ.item_texto.pos()
    rect_texto = item_circ.item_texto.boundingRect()
    centro_texto_x = pos_texto.x() + rect_texto.width() / 2
    centro_texto_y = pos_texto.y() + rect_texto.height() / 2
    assert abs(centro_texto_x) < 5
    assert abs(centro_texto_y) < 5

    # Retângulo com texto_visivel "B1"
    box_dict = {
        "id": "B1",
        "label": "Bloco 1",
        "texto_visivel": "B1",
        "retangulo": {"x": 200, "y": 200, "comprimento": 80, "largura": 50},
    }
    item_box = ItemBoundingRetangulo(box_dict, lambda item: None)
    assert item_box.item_texto.isVisible() is True
    assert item_box.item_texto.toPlainText() == "B1"

    # O centro do retângulo local é (40, 25)
    pos_box_t = item_box.item_texto.pos()
    rect_box_t = item_box.item_texto.boundingRect()
    centro_box_tx = pos_box_t.x() + rect_box_t.width() / 2
    centro_box_ty = pos_box_t.y() + rect_box_t.height() / 2
    assert abs(centro_box_tx - 40) < 5
    assert abs(centro_box_ty - 25) < 5


def test_poi_texto_visivel_apenas_quando_definido(qtbot):
    """Testa que o texto no mapa só é renderizado quando 'texto_visivel' for explicitamente definido."""
    from editor.views.widget_editor_mapas import ItemBoundingCirculo

    # 1. POI sem texto_visivel: não exibe texto no mapa
    circ_sem_texto = {"id": "1", "label": "Via da Fenda", "circulo": {"x": 50, "y": 50, "raio": 20}}
    item1 = ItemBoundingCirculo(circ_sem_texto, lambda item: None)
    assert item1.item_texto.toPlainText() == ""
    assert item1.item_texto.isVisible() is False
    # Tooltip mantém as informações para o autor
    assert "ID: 1" in item1.toolTip()
    assert "Label: Via da Fenda" in item1.toolTip()

    # 2. POI com texto_visivel: exibe o texto no mapa
    circ_com_texto = {
        "id": "1",
        "label": "Via da Fenda",
        "texto_visivel": "Fenda",
        "circulo": {"x": 50, "y": 50, "raio": 20},
    }
    item2 = ItemBoundingCirculo(circ_com_texto, lambda item: None)
    assert item2.item_texto.toPlainText() == "Fenda"
    assert item2.item_texto.isVisible() is True

    # 3. Atualização via carregar_de_dict
    item1.carregar_de_dict(
        {"id": "1", "texto_visivel": "Novo Texto", "circulo": {"x": 50, "y": 50, "raio": 20}}
    )
    assert item1.item_texto.toPlainText() == "Novo Texto"
    assert item1.item_texto.isVisible() is True


def test_alca_no_trajeto_menu_contexto_e_nomes_tipo(qtbot):
    """Testa nomes e descrições dos tipos de nós seguindo o padrão FEMEMG."""
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "1",
        "linha": {
            "conteudo": {
                "nos": [
                    {"x": 10, "y": 20, "tipo": 0},
                    {"x": 30, "y": 40, "tipo": 1},
                    {"x": 50, "y": 60, "tipo": 3},
                    {"x": 70, "y": 80, "tipo": 7},
                    {"x": 90, "y": 100, "tipo": 4},
                    {"x": 110, "y": 120, "tipo": 8},
                    {"x": 130, "y": 140, "tipo": 9},
                    {"x": 150, "y": 160, "tipo": 10},
                ]
            }
        },
    }
    item_linha = ItemTrajetoLinha(pt_dict, lambda item: None)
    alca = item_linha.alcas[0]

    assert alca.obter_nome_tipo(0) == "Invisível (Curva)"
    assert alca.obter_nome_tipo(1) == "Círculo Identificador"
    assert alca.obter_nome_tipo(2) == "Círculo Identificador (Sit Start)"
    assert alca.obter_nome_tipo(3) == "Proteção Fixa [X]"
    assert alca.obter_nome_tipo(4) == "Parada Intermediária [XX]"
    assert alca.obter_nome_tipo(5) == "Top / Parada Final [XX]"
    assert alca.obter_nome_tipo(6) == "Crux (Chave)"
    assert alca.obter_nome_tipo(7) == "Proteção Móvel [△]"
    assert alca.obter_nome_tipo(8) == "Píton"
    assert alca.obter_nome_tipo(9) == "Fita"
    assert alca.obter_nome_tipo(10) == "Buraco de Cliff"
    assert alca.normalizar_tipo_int("CIRCULO_IDENTIFICADOR") == 1
    assert alca.normalizar_tipo_int("INICIO_BASE") == 1


def test_alca_no_trajeto_simbolos_fememg_renderizacao(qtbot):
    """Testa renderização vetorial de todos os símbolos FEMEMG B3 sem exceções."""
    from PySide6.QtGui import QPainter, QPixmap

    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    tipos_fememg = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    nos = [
        {"x": i * 20, "y": i * 20, "tipo": t, "rotulo": str(i) if t in (1, 2) else ""}
        for i, t in enumerate(tipos_fememg)
    ]
    pt_dict = {"id": "7", "cor": "#FF6D00", "linha": {"conteudo": {"nos": nos}}}
    item_linha = ItemTrajetoLinha(pt_dict, lambda item: None)

    pixmap = QPixmap(200, 200)
    pixmap.fill()
    painter = QPainter(pixmap)
    try:
        for alca in item_linha.alcas:
            alca.paint(painter, None, None)
    finally:
        painter.end()


def test_item_trajeto_linha_estilos_fememg_incluindo_caminhada(qtbot):
    """Testa estilos de traço da norma FEMEMG B3: Tracejado, Pontilhado, Sólido e Caminhada."""
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "1",
        "linha": {
            "estilo": "TRACEJADO",
            "conteudo": {"nos": [{"x": 0, "y": 0, "tipo": 0}, {"x": 50, "y": 50, "tipo": 0}]},
        },
    }
    item_linha = ItemTrajetoLinha(pt_dict, lambda item: None)
    assert item_linha.pen().style() == Qt.PenStyle.CustomDashLine

    _acionar_submenu_linha(item_linha, "Estilo do Traço", "Pontilhado")
    assert item_linha.pen().style() == Qt.PenStyle.DotLine

    _acionar_submenu_linha(item_linha, "Estilo do Traço", "Sólido")
    assert item_linha.pen().style() == Qt.PenStyle.SolidLine

    _acionar_submenu_linha(item_linha, "Estilo do Traço", "Caminhada")
    assert item_linha.pt_dict["linha"]["estilo"] == "CAMINHADA"


def test_dialogo_edicao_poi_com_texto_visivel(qtbot):
    """Testa inicialização e captura de valores incluindo texto_visivel em DialogoEdicaoPOI."""
    from editor.views.widget_editor_mapas import DialogoEdicaoPOI

    dialogo = DialogoEdicaoPOI("V1", "Via 01", "#FF6D00", "Via da Fenda")
    assert dialogo.input_id.text() == "V1"
    assert dialogo.input_label.text() == "Via 01"
    assert dialogo.cor_selecionada == "#FF6D00"
    assert dialogo.input_texto_visivel.text() == "Via da Fenda"

    dialogo.input_texto_visivel.setText("Novo Texto Visível")
    valores = dialogo.obter_valores()
    assert valores == ("V1", "Via 01", "#FF6D00", "Novo Texto Visível")


def test_itens_bounding_box_retangulo_quadrado_sem_texto_visivel_fica_invisivel(qtbot):
    """Testa que retângulo e quadrado sem texto_visivel ficam com texto invisível, e com texto_visivel ficam visíveis."""
    from editor.views.widget_editor_mapas import ItemBoundingQuadrado, ItemBoundingRetangulo

    # Retângulo sem texto_visivel
    item_ret = ItemBoundingRetangulo(
        {
            "id": "R1",
            "label": "Bloco",
            "retangulo": {"x": 50, "y": 50, "comprimento": 30, "largura": 20},
        },
        lambda item: None,
    )
    assert item_ret.item_texto.isVisible() is False
    assert item_ret.item_texto.toPlainText() == ""

    # Retângulo com texto_visivel
    item_ret.carregar_de_dict(
        {
            "id": "R1",
            "label": "Bloco",
            "texto_visivel": "B1",
            "retangulo": {"x": 50, "y": 50, "comprimento": 30, "largura": 20},
        }
    )
    assert item_ret.item_texto.isVisible() is True
    assert item_ret.item_texto.toPlainText() == "B1"

    # Quadrado sem texto_visivel
    item_quad = ItemBoundingQuadrado(
        {"id": "Q1", "label": "Pedra", "quadrado": {"x": 80, "y": 80, "lado": 25}},
        lambda item: None,
    )
    assert item_quad.item_texto.isVisible() is False
    assert item_quad.item_texto.toPlainText() == ""

    # Quadrado com texto_visivel
    item_quad.carregar_de_dict(
        {
            "id": "Q1",
            "label": "Pedra",
            "texto_visivel": "Q1",
            "quadrado": {"x": 80, "y": 80, "lado": 25},
        }
    )
    assert item_quad.item_texto.isVisible() is True
    assert item_quad.item_texto.toPlainText() == "Q1"


def test_item_trajeto_linha_definir_espessura(qtbot):
    """Testa alteração dinâmica da espessura do traço no ItemTrajetoLinha via menu de contexto."""
    from PySide6.QtWidgets import QGraphicsScene

    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    cena = QGraphicsScene()
    pt_dict = {
        "id": "via_1",
        "cor": "#00E676",
        "linha": {
            "estilo": "TRACEJADO",
            "espessura": 3,
            "conteudo": {
                "nos": [
                    {"x": 10, "y": 20, "tipo": 1},
                    {"x": 50, "y": 80, "tipo": 0},
                ]
            },
        },
    }
    item = ItemTrajetoLinha(pt_dict, lambda i: None)
    cena.addItem(item)

    assert item.pen().width() == 3
    assert item.pt_dict["linha"]["espessura"] == 3

    _acionar_submenu_linha(item, "Espessura do Traço", "5 px")
    assert item.pt_dict["linha"]["espessura"] == 5
    assert item.pen().width() == 5


def test_dialogo_edicao_poi_com_espessura(qtbot):
    """Testa DialogoEdicaoPOI suportando espessura opcional para linhas."""
    from editor.views.widget_editor_mapas import DialogoEdicaoPOI

    # Diálogo com espessura
    dialogo_linha = DialogoEdicaoPOI("L1", "Linha 1", "#FF6D00", "Via 1", espessura_atual=4)
    assert dialogo_linha.obter_espessura() == 4
    dialogo_linha.input_espessura.setValue(7)
    assert dialogo_linha.obter_espessura() == 7

    # Diálogo sem espessura (POIs convencionais)
    dialogo_poi = DialogoEdicaoPOI("P1", "Ponto", "#00E676")
    assert dialogo_poi.obter_espessura() is None


def test_item_trajeto_linha_solicitar_espessura_personalizada(qtbot):
    """Testa diálogo de espessura personalizada com dialogos_sistema_fake via menu de contexto."""
    from PySide6.QtWidgets import QGraphicsScene

    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    cena = QGraphicsScene()
    pt_dict = {
        "id": "via_1",
        "linha": {
            "estilo": "TRACEJADO",
            "espessura": 3,
            "conteudo": {"nos": [{"x": 10, "y": 20}, {"x": 50, "y": 80}]},
        },
    }
    item = ItemTrajetoLinha(pt_dict, lambda i: None)
    cena.addItem(item)

    with usar_dialogos_sistema_fake() as provedor:
        provedor.enfileirar_inteiro(8, True)
        _acionar_submenu_linha(item, "Espessura do Traço", "Personalizada")
    assert item.pt_dict["linha"]["espessura"] == 8
    assert item.pen().width() == 8

    # Se cancelar, mantém
    with usar_dialogos_sistema_fake() as provedor:
        provedor.enfileirar_inteiro(12, False)
        _acionar_submenu_linha(item, "Espessura do Traço", "Personalizada")
    assert item.pt_dict["linha"]["espessura"] == 8


def test_dialogo_edicao_poi_permite_criar_sem_rotulo_nem_texto_e_gera_uid(qtbot):
    from PySide6.QtWidgets import QDialog, QDialogButtonBox

    from editor.views.widget_editor_mapas import DialogoEdicaoPOI
    from scripts.gerenciar_uids_lib import validar_uid

    dialogo = DialogoEdicaoPOI(
        id_atual="",
        label_atual="",
        texto_visivel_atual="",
        cor_atual="#000000",
        preenchido_atual=True,
    )
    qtbot.addWidget(dialogo)

    btn_ok = dialogo.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok)
    assert btn_ok.isEnabled() is True
    assert dialogo.chk_preenchido.isChecked() is True
    assert dialogo.obter_preenchido() is True

    # Verifica ícones informativos ⓘ e tooltips explicando a diferença entre rotulo e texto_visivel
    assert dialogo.info_id.text() == "ⓘ"
    assert (
        "uid" in dialogo.info_id.toolTip().lower()
        or "identificador" in dialogo.info_id.toolTip().lower()
    )
    assert dialogo.info_rotulo.text() == "ⓘ"
    assert (
        "lista" in dialogo.info_rotulo.toolTip().lower()
        or "codenome" in dialogo.info_rotulo.toolTip().lower()
    )
    assert "não é desenhado" in dialogo.info_rotulo.toolTip().lower()
    assert dialogo.info_texto_visivel.text() == "ⓘ"
    assert "desenhado" in dialogo.info_texto_visivel.toolTip().lower()

    # Mesmo limpando input_id, o botão OK permanece habilitado e accept() gera um UID válido
    dialogo.input_id.setText("")
    assert btn_ok.isEnabled() is True
    dialogo.accept()
    assert dialogo.result() == QDialog.DialogCode.Accepted
    novo_id, novo_label, nova_cor, novo_txt = dialogo.obter_valores()
    assert validar_uid(novo_id)
    assert novo_label == ""
    assert novo_txt == ""
    assert nova_cor == "#000000"


def test_item_trajeto_linha_bordas_arredondadas(qtbot):
    from PySide6.QtCore import Qt

    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    for estilo in ["TRACEJADO", "PONTILHADO", "SOLIDO", "CAMINHADA"]:
        pt_dict = {
            "id": "via_teste",
            "linha": {
                "estilo": estilo,
                "espessura": 4,
                "conteudo": {"nos": [{"x": 0, "y": 0}, {"x": 100, "y": 100}]},
            },
        }
        item = ItemTrajetoLinha(pt_dict, lambda i: None)
        pen = item.pen()
        assert pen.capStyle() == Qt.PenCapStyle.RoundCap, (
            f"Falha no estilo {estilo}: capStyle não é RoundCap"
        )
        assert pen.joinStyle() == Qt.PenJoinStyle.RoundJoin, (
            f"Falha no estilo {estilo}: joinStyle não é RoundJoin"
        )


def test_alca_no_trajeto_tipo_string_e_int(qtbot):
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "via_1",
        "linha": {
            "estilo": "TRACEJADO",
            "espessura": 3,
            "conteudo": {
                "nos": [
                    {"x": 10, "y": 20, "tipo": "PROTECAO_FIXA"},
                    {"x": 30, "y": 40, "tipo": 3},
                    {"x": 50, "y": 60, "tipo": "PROTECAO_MOVEL"},
                    {"x": 70, "y": 80, "tipo": 7},
                ]
            },
        },
    }
    item = ItemTrajetoLinha(pt_dict, lambda i: None)

    alca0 = item.alcas[0]
    alca1 = item.alcas[1]
    alca2 = item.alcas[2]
    alca3 = item.alcas[3]

    # Tanto string quanto int devem retornar o mesmo valor numérico
    assert alca0.obter_tipo_int() == 3
    assert alca1.obter_tipo_int() == 3
    assert alca2.obter_tipo_int() == 7
    assert alca3.obter_tipo_int() == 7

    # Nome do tipo amigável
    assert alca0.obter_nome_tipo(alca0.obter_tipo_int()) == "Proteção Fixa [X]"
    assert alca0.obter_nome_tipo("PROTECAO_FIXA") == "Proteção Fixa [X]"
    assert alca2.obter_nome_tipo(alca2.obter_tipo_int()) == "Proteção Móvel [△]"
    assert alca2.obter_nome_tipo("PROTECAO_MOVEL") == "Proteção Móvel [△]"

    # Dimensões geométricas correspondentes
    assert alca0.rect().width() == 16
    assert alca1.rect().width() == 16
    assert alca2.rect().width() == 18
    assert alca3.rect().width() == 18


def test_alca_no_trajeto_menu_contexto_marca_tipo_ativo_string_ou_int(qtbot):
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "via_1",
        "linha": {
            "estilo": "TRACEJADO",
            "conteudo": {"nos": [{"x": 10, "y": 20, "tipo": "PROTECAO_FIXA"}]},
        },
    }
    item = ItemTrajetoLinha(pt_dict, lambda i: None)
    alca = item.alcas[0]

    menu_exec_chamado = []
    acoes_criadas = []

    def capturar_menu(self_menu, _pos):
        menu_exec_chamado.append(self_menu)
        acoes_criadas.extend(self_menu.actions())
        return None

    alca.definir_executor_menu(capturar_menu)
    alca.contextMenuEvent(_criar_evento_contexto_cena(screen_pos=QPoint(100, 100)))

    assert len(menu_exec_chamado) == 1
    assert "Tipo Atual: Proteção Fixa [X]" in acoes_criadas[0].text()

    acoes_checadas = [a for a in acoes_criadas if a.isCheckable() and a.isChecked()]
    assert len(acoes_checadas) == 1
    assert "Proteção Fixa [X]" in acoes_checadas[0].text()
    assert "●" in acoes_checadas[0].text()


def test_alterar_tipo_no_atualiza_alca_e_simbolo(qtbot):
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "via_1",
        "linha": {
            "estilo": "TRACEJADO",
            "conteudo": {"nos": [{"x": 10, "y": 20, "tipo": 0}, {"x": 30, "y": 40, "tipo": 0}]},
        },
    }
    item = ItemTrajetoLinha(pt_dict, lambda i: None)
    alca = item.alcas[0]
    assert alca.obter_tipo_int() == 0
    assert alca.rect().width() == 8

    # Altera para PROTECAO_FIXA (3)
    item.alterar_tipo_no(0, 3)
    assert alca.obter_tipo_int() == 3
    assert alca.rect().width() == 16

    # Altera para PROTECAO_MOVEL (7)
    item.alterar_tipo_no(0, 7)
    assert alca.obter_tipo_int() == 7
    assert alca.rect().width() == 18


def test_botao_nova_rota(qtbot):
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)
    assert "Nova Rota" in widget.btn_nova_rota.text()
    assert not hasattr(widget, "btn_add_linha")
    assert widget.btn_nova_rota.shortcut().toString() == "R"


def test_alca_no_trajeto_raio_e_tamanho_fonte_customizados(qtbot):
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "via_1",
        "linha": {
            "estilo": "TRACEJADO",
            "conteudo": {
                "nos": [
                    {"x": 10, "y": 20, "tipo": 1, "rotulo": "1"},  # Padrão
                    {
                        "x": 50,
                        "y": 60,
                        "tipo": 1,
                        "rotulo": "2",
                        "raio": 25,
                        "tamanho_fonte": 14,
                    },  # Customizado
                ]
            },
        },
    }
    item = ItemTrajetoLinha(pt_dict, lambda i: None)
    alca_padrao = item.alcas[0]
    alca_custom = item.alcas[1]

    # Padrão: raio 19 (largura 38), fonte ampliada estilo Ouroboulder (>= 19)
    assert alca_padrao.obter_raio() == 19
    assert alca_padrao.obter_tamanho_fonte() >= 19
    assert alca_padrao.rect().width() == 38
    assert alca_padrao.rect().height() == 38

    # Customizado: raio 25 (largura 50), fonte 14
    assert alca_custom.obter_raio() == 25
    assert alca_custom.obter_tamanho_fonte() == 14
    assert alca_custom.rect().width() == 50
    assert alca_custom.rect().height() == 50


def test_definir_raio_no_atualiza_alca(qtbot):
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "via_1",
        "linha": {
            "estilo": "TRACEJADO",
            "conteudo": {
                "nos": [
                    {"x": 10, "y": 20, "tipo": 1, "rotulo": "1"},
                ]
            },
        },
    }
    item = ItemTrajetoLinha(pt_dict, lambda i: None)
    alca = item.alcas[0]
    assert alca.obter_raio() == 19

    item.definir_raio_no(0, 18)
    assert alca.obter_raio() == 18
    assert alca.rect().width() == 36
    assert alca.rect().height() == 36
    assert item.pt_dict["linha"]["conteudo"]["nos"][0]["raio"] == 18


def test_definir_tamanho_fonte_no_atualiza_alca(qtbot):
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "via_1",
        "linha": {
            "estilo": "TRACEJADO",
            "conteudo": {
                "nos": [
                    {"x": 10, "y": 20, "tipo": 1, "rotulo": "1"},
                ]
            },
        },
    }
    item = ItemTrajetoLinha(pt_dict, lambda i: None)
    alca = item.alcas[0]
    assert alca.obter_tamanho_fonte() >= 12

    item.definir_tamanho_fonte_no(0, 15)
    assert alca.obter_tamanho_fonte() == 15
    assert item.pt_dict["linha"]["conteudo"]["nos"][0]["tamanho_fonte"] == 15


def test_alca_no_trajeto_menu_contexto_opcoes_raio_e_fonte_para_circulo_identificador(qtbot):
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "via_1",
        "linha": {
            "estilo": "TRACEJADO",
            "conteudo": {
                "nos": [
                    {"x": 10, "y": 20, "tipo": 1, "rotulo": "1", "raio": 16, "tamanho_fonte": 10}
                ]
            },
        },
    }
    item = ItemTrajetoLinha(pt_dict, lambda i: None)
    alca = item.alcas[0]

    acoes_criadas: list[str] = []
    alca.definir_executor_menu(
        lambda m, _pos: acoes_criadas.extend([a.text() for a in m.actions()])
    )
    alca.contextMenuEvent(_criar_evento_contexto_cena(screen_pos=QPoint(100, 100)))

    assert any("Tamanho do Círculo" in t and "16" in t for t in acoes_criadas)
    assert any("Tamanho da Fonte" in t and "10" in t for t in acoes_criadas)


def test_alca_no_trajeto_fim_top_circulo_identificador(qtbot):
    from PySide6.QtGui import QPainter, QPixmap

    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "via_1",
        "linha": {
            "estilo": "TRACEJADO",
            "conteudo": {
                "nos": [
                    {
                        "x": 10,
                        "y": 20,
                        "tipo": 1,
                        "rotulo": "1",
                        "raio": 18,
                        "tamanho_fonte": 12,
                    },  # Começo
                    {"x": 30, "y": 40, "tipo": 1, "rotulo": "P1"},  # Meio (ex: Parada 1)
                    {"x": 50, "y": 60, "tipo": 1, "rotulo": "T"},  # Fim (ex: Top)
                ]
            },
        },
    }
    item = ItemTrajetoLinha(pt_dict, lambda i: None)
    alca_inicio = item.alcas[0]
    alca_meio = item.alcas[1]
    alca_fim = item.alcas[2]

    # Começo
    assert alca_inicio.obter_tipo_int() == 1
    assert alca_inicio.obter_nome_tipo(1) == "Círculo Identificador"
    assert alca_inicio.obter_rotulo_exibicao() == "1"
    assert alca_inicio.obter_raio() == 18
    assert alca_inicio.obter_tamanho_fonte() == 12
    assert alca_inicio.rect().width() == 36

    # Meio
    assert alca_meio.obter_tipo_int() == 1
    assert alca_meio.obter_rotulo_exibicao() == "P1"
    assert alca_meio.obter_raio() == 19
    assert alca_meio.obter_tamanho_fonte() >= 19

    # Fim
    assert alca_fim.obter_tipo_int() == 1
    assert alca_fim.obter_rotulo_exibicao() == "T"

    # Renderiza todos sem erro
    pixmap = QPixmap(100, 100)
    painter = QPainter(pixmap)
    alca_inicio.paint(painter, None)
    alca_meio.paint(painter, None)
    alca_fim.paint(painter, None)
    painter.end()


def test_alterar_tipo_para_circulo_identificador_em_qualquer_posicao(qtbot):
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "via_1",
        "linha": {
            "estilo": "TRACEJADO",
            "conteudo": {
                "nos": [
                    {"x": 10, "y": 20, "tipo": 0},
                    {"x": 30, "y": 40, "tipo": 0},
                    {"x": 50, "y": 60, "tipo": 0},
                ]
            },
        },
    }
    item = ItemTrajetoLinha(pt_dict, lambda i: None)
    alca_meio = item.alcas[1]
    alca_fim = item.alcas[2]

    # Altera nó do meio para Círculo Identificador
    item.alterar_tipo_no(1, 1)
    assert alca_meio.obter_tipo_int() == 1
    item.definir_rotulo_no(1, "Variante")
    assert alca_meio.obter_rotulo_exibicao() == "Variante"

    # Altera nó do fim para Círculo Identificador com rótulo "TOP"
    item.alterar_tipo_no(2, 1)
    assert alca_fim.obter_tipo_int() == 1
    item.definir_rotulo_no(2, "TOP")
    assert alca_fim.obter_rotulo_exibicao() == "TOP"


def test_menu_contexto_inclui_opcao_circulo_identificador_generico(qtbot):
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "via_1",
        "linha": {"estilo": "TRACEJADO", "conteudo": {"nos": [{"x": 10, "y": 20, "tipo": 1}]}},
    }
    item = ItemTrajetoLinha(pt_dict, lambda i: None)
    alca = item.alcas[0]

    acoes_criadas: list[str] = []
    # Herança via item_pai também cobre o ramo de resolução por item_pai
    item.definir_executor_menu(
        lambda m, _pos: acoes_criadas.extend([a.text() for a in m.actions()])
    )
    alca.contextMenuEvent(_criar_evento_contexto_cena(screen_pos=QPoint(100, 100)))

    assert any("● Círculo Identificador" in t for t in acoes_criadas)
    assert not any("Início/Base" in t for t in acoes_criadas)
    assert not any("Fim/Top" in t for t in acoes_criadas)
    assert any("Tamanho do Círculo" in t for t in acoes_criadas)
    assert any("Tamanho da Fonte" in t for t in acoes_criadas)
    assert any("Definir Rótulo / Número do Nó" in t for t in acoes_criadas)


def test_item_trajeto_linha_menu_contexto_opcao_cor_personalizada(qtbot):
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "v1",
        "cor": "#FF6D00",
        "linha": {
            "conteudo": {"nos": [{"x": 0, "y": 0, "tipo": 1}, {"x": 100, "y": 100, "tipo": 5}]}
        },
    }
    item_linha = ItemTrajetoLinha(pt_dict, lambda item: None)

    acoes_por_submenu = {}

    def capturar_menu(menu, _pos):
        for action in menu.actions():
            sub = action.menu()
            if sub:
                acoes_por_submenu[action.text()] = [a.text() for a in sub.actions()]
        return None

    item_linha.definir_executor_menu(capturar_menu)
    item_linha.contextMenuEvent(
        _criar_evento_contexto_cena(pos=QPointF(50, 50), screen_pos=QPoint(100, 100))
    )

    nome_menu_cores = next((k for k in acoes_por_submenu if "Mudar Cor" in k), None)
    assert nome_menu_cores is not None, "Submenu Mudar Cor não foi encontrado"
    textos_acoes = acoes_por_submenu[nome_menu_cores]

    assert any("Laranja" in t and "●" in t for t in textos_acoes)
    assert any("Personalizada" in t for t in textos_acoes)


def test_item_trajeto_linha_solicitar_cor_personalizada_aplica_cor(qtbot):
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "v1",
        "cor": "#FF6D00",
        "linha": {
            "conteudo": {"nos": [{"x": 0, "y": 0, "tipo": 1}, {"x": 100, "y": 100, "tipo": 5}]}
        },
    }
    item_linha = ItemTrajetoLinha(pt_dict, lambda item: None)
    assert item_linha.cor_hex == "#FF6D00"

    with usar_dialogos_sistema_fake() as provedor:
        provedor.enfileirar_cor("#00E5FF")
        _acionar_submenu_linha(item_linha, "Mudar Cor", "Personalizada")

    assert item_linha.cor_hex == "#00E5FF"
    assert item_linha.pt_dict["cor"] == "#00E5FF"


def test_item_trajeto_linha_solicitar_cor_personalizada_cancelado_mantem_cor(qtbot):
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "v1",
        "cor": "#FF6D00",
        "linha": {
            "conteudo": {"nos": [{"x": 0, "y": 0, "tipo": 1}, {"x": 100, "y": 100, "tipo": 5}]}
        },
    }
    item_linha = ItemTrajetoLinha(pt_dict, lambda item: None)

    with usar_dialogos_sistema_fake() as provedor:
        provedor.enfileirar_cor(QColor())
        _acionar_submenu_linha(item_linha, "Mudar Cor", "Personalizada")

    assert item_linha.cor_hex == "#FF6D00"
    assert item_linha.pt_dict["cor"] == "#FF6D00"


def test_item_trajeto_linha_shape_estrito_sem_interior_fantasma(qtbot):
    from PySide6.QtCore import QPointF

    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "via_travessia",
        "cor": "#FF6D00",
        "linha": {
            "espessura": 3,
            "conteudo": {
                "nos": [
                    {"x": 0, "y": 0, "tipo": 1},
                    {"x": 0, "y": 100, "tipo": 0},
                    {"x": 100, "y": 100, "tipo": 5},
                ]
            },
        },
    }
    item_linha = ItemTrajetoLinha(pt_dict, lambda item: None)
    formato = item_linha.shape()

    # 1. Ponto no vao interno concavo entre (0,0) e (100,100) NAO deve colidir
    ponto_vao_interno = QPointF(50, 50)
    assert not formato.contains(ponto_vao_interno), (
        "O vao interno da curva concava nao deve ser considerado dentro do shape"
    )

    # 2. Ponto exatamente sobre o nó inicial (0, 0) e sobre o traço (0, 50)
    assert formato.contains(QPointF(0, 0)), "Nó inicial deve ser detectado pelo shape"
    assert formato.contains(QPointF(0, 50)), "Ponto na curva deve ser detectado pelo shape"

    # 3. Ponto próximo ao traço dentro da tolerância de clique (ex: 3px do centro da curva em x=-5)
    ponto_tolerancia_proxima = QPointF(-8, 50)
    assert formato.contains(ponto_tolerancia_proxima), (
        "Ponto na vizinhanca imediata (tolerancia ergonomica) deve ser detectado"
    )

    # 4. Ponto distante da linha (ex: 30px afastado)
    ponto_afastado = QPointF(30, 50)
    assert not formato.contains(ponto_afastado), (
        "Ponto afastado alem da tolerancia nao deve ser detectado pelo shape"
    )


def test_item_trajeto_linha_paint_selecionado_halo_e_suprime_retangulo_qt(qtbot):
    from PySide6.QtWidgets import QStyle

    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "via_selecionada",
        "cor": "#FF6D00",
        "linha": {
            "espessura": 3,
            "conteudo": {
                "nos": [
                    {"x": 10, "y": 10, "tipo": 1},
                    {"x": 90, "y": 90, "tipo": 5},
                ]
            },
        },
    }
    item_linha = ItemTrajetoLinha(pt_dict, lambda item: None)

    # 1. Renderizacao em estado NAO SELECIONADO
    img_desmarcado = QImage(100, 100, QImage.Format.Format_ARGB32)
    img_desmarcado.fill(Qt.GlobalColor.transparent)
    p_desmarcado = QPainter(img_desmarcado)
    opt_desmarcado = QStyleOptionGraphicsItem()
    opt_desmarcado.state &= ~QStyle.StateFlag.State_Selected
    item_linha.setSelected(False)
    item_linha.paint(p_desmarcado, opt_desmarcado, None)
    p_desmarcado.end()

    # 2. Renderizacao em estado SELECIONADO (Halo deve clarear/ocupar area ao redor do traco)
    img_selecionado = QImage(100, 100, QImage.Format.Format_ARGB32)
    img_selecionado.fill(Qt.GlobalColor.transparent)
    p_selecionado = QPainter(img_selecionado)
    opt_selecionado = QStyleOptionGraphicsItem()
    opt_selecionado.state |= QStyle.StateFlag.State_Selected
    item_linha.setSelected(True)
    item_linha.paint(p_selecionado, opt_selecionado, None)
    p_selecionado.end()

    # Comparacao de pixels na margem do halo (a 4px da diagonal, onde o traco de 3px nao alcanca)
    cor_desmarcado = img_desmarcado.pixelColor(50, 54)
    cor_selecionado = img_selecionado.pixelColor(50, 54)
    assert cor_desmarcado.alpha() == 0, (
        "No estado nao selecionado, a margem externa deve estar vazia"
    )
    assert cor_selecionado.alpha() > 0, (
        "No estado selecionado, o halo deve cobrir a margem externa com alfa > 0"
    )


def test_item_trajeto_linha_shape_path_vazio(qapp):

    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {"id": "via_vazia", "linha": {"conteudo": {"nos": []}}}
    item = ItemTrajetoLinha(pt_dict, lambda i: None)
    assert item.shape().isEmpty()


def test_alca_no_trajeto_vizinho_no_vao_de_curva_recebe_clique(qtbot):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QTransform
    from PySide6.QtWidgets import QGraphicsScene

    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    cena = QGraphicsScene()

    # Via 1: travessia côncava que envolve o ponto (50, 50)
    pt_via1 = {
        "id": "via_travessia",
        "cor": "#FF6D00",
        "linha": {
            "espessura": 3,
            "conteudo": {
                "nos": [
                    {"x": 0, "y": 0, "tipo": 1},
                    {"x": 0, "y": 100, "tipo": 0},
                    {"x": 100, "y": 100, "tipo": 5},
                ]
            },
        },
    }
    item_via1 = ItemTrajetoLinha(pt_via1, lambda i: None)
    cena.addItem(item_via1)

    # Via 2: via vizinha com nó em (50, 50)
    pt_via2 = {
        "id": "via_vizinha",
        "cor": "#00E5FF",
        "linha": {
            "espessura": 3,
            "conteudo": {
                "nos": [
                    {"x": 50, "y": 50, "tipo": 1},
                    {"x": 80, "y": 20, "tipo": 5},
                ]
            },
        },
    }
    item_via2 = ItemTrajetoLinha(pt_via2, lambda i: None)
    cena.addItem(item_via2)

    # O item no ponto (50, 50) deve ser a alça da via vizinha, e NÃO a via 1
    item_no_ponto = cena.itemAt(QPointF(50, 50), QTransform())
    assert item_no_ponto is not None
    # Deve ser a alça do nó 0 da via 2
    assert item_no_ponto == item_via2.alcas[0]


def test_remocao_reativa_de_mapa_ativo_descarrega_cena_e_limpa_selecao(qtbot, tmp_path):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    croqui = croqui_pb2.Croqui()
    croqui.nome = "Pico Teste"
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.nome = "Setor A"

    mapa = setor.mapas.add()
    mapa.caminho_imagem_mapa = "imagens/mapa_a.webp"
    mapa.pontos_de_interesse.add(uid="poi_1")

    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    undo_stack = QUndoStack()
    mapas_ctrl = MapasController(model, undo_stack)

    widget = WidgetEditorMapas(croqui_model=model, mapas_controller=mapas_ctrl)
    qtbot.addWidget(widget)
    widget.configurar_lista_mapas()

    # Seleciona o mapa ativo
    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")
    assert widget.msg_mapa_proxy is not None
    assert widget.list_widget.count() == 1

    # Remove o mapa via controller (dispara repeated_removido com campo_nome='mapas')
    from editor.controllers.croqui_controller import CroquiController

    croqui_ctrl = CroquiController(model, undo_stack)
    croqui_ctrl.remover_repeated(setor, "mapas", 0, mapa)

    # O widget DEVE reagir atualizando a lista para 0 e descarregando o mapa excluído
    assert widget.list_widget.count() == 0
    assert widget.msg_mapa_proxy is None
    assert len(widget.itens_poi) == 0


def test_adicao_reativa_de_mapa_atualiza_lista(qtbot, tmp_path):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.croqui_controller import CroquiController
    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    croqui = croqui_pb2.Croqui()
    croqui.nome = "Pico Teste"
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.nome = "Setor A"

    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    undo_stack = QUndoStack()
    mapas_ctrl = MapasController(model, undo_stack)

    widget = WidgetEditorMapas(croqui_model=model, mapas_controller=mapas_ctrl)
    qtbot.addWidget(widget)
    widget.configurar_lista_mapas()
    assert widget.list_widget.count() == 0

    # Adiciona mapa reativamente via controller
    novo_mapa = croqui_pb2.Mapa(caminho_imagem_mapa="imagens/novo_mapa.webp")
    croqui_ctrl = CroquiController(model, undo_stack)
    croqui_ctrl.adicionar_repeated(setor, "mapas", 0, novo_mapa)

    assert widget.list_widget.count() == 1


def test_mapa_ativo_valido_com_mapa_conectado_e_desconectado(qtbot, tmp_path):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    croqui = croqui_pb2.Croqui()
    croqui.nome = "Pico Teste"
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.nome = "Setor A"
    mapa = setor.mapas.add(caminho_imagem_mapa="imagens/mapa.webp")

    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    undo_stack = QUndoStack()
    mapas_ctrl = MapasController(model, undo_stack)

    widget = WidgetEditorMapas(croqui_model=model, mapas_controller=mapas_ctrl)
    qtbot.addWidget(widget)

    # 1. Sem mapa carregado (None) -> False
    assert widget.msg_mapa_proxy is None
    assert widget._mapa_ativo_valido() is False

    # 2. Com mapa pertencente à árvore -> True
    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    widget.msg_mapa_proxy = proxy_mapa
    assert widget._mapa_ativo_valido() is True

    # 3. Com mapa órfão/desconectado -> False
    mapa_orfa = croqui_pb2.Mapa(caminho_imagem_mapa="imagens/orfa.webp")
    widget.msg_mapa_proxy = mapa_orfa
    assert widget._mapa_ativo_valido() is False


def test_operacoes_de_mutacao_abortam_quando_mapa_invalido(qtbot, tmp_path):
    import pytest

    from editor.views.widget_editor_mapas import ItemBoundingCirculo

    croqui = croqui_pb2.Croqui()
    croqui.nome = "Pico Teste"
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.mapas.add(caminho_imagem_mapa="imagens/mapa.webp")

    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    undo_stack = QUndoStack()
    mapas_ctrl = MapasController(model, undo_stack)

    def _falhar_se_abrir_dialogo(_dlg: QDialog) -> int:
        pytest.fail("Nenhum diálogo deveria ser aberto quando o mapa ativo é inválido")

    widget = WidgetEditorMapas(
        croqui_model=model,
        mapas_controller=mapas_ctrl,
        executor_dialogo=_falhar_se_abrir_dialogo,
    )
    qtbot.addWidget(widget)

    # Configura mapa órfão (não pertence à árvore do croqui)
    mapa_orfa = croqui_pb2.Mapa(caminho_imagem_mapa="imagens/orfa.webp")
    widget.msg_mapa_proxy = mapa_orfa
    cena = CenaDesenho(widget, parent=widget)
    widget.visualizador.setScene(cena)
    widget.dados_atuais = {"cena": cena, "itens_bb": []}

    # Tentativa de adicionar POI
    widget.adicionar_poi("circulo")
    assert undo_stack.count() == 0

    # Tentativa de desenhar rota
    widget.pontos_nova_rota = [QPointF(10, 10), QPointF(50, 50)]
    widget.finalizar_modo_nova_rota()
    assert undo_stack.count() == 0

    # Tentativa de desenhar polígono
    widget.pontos_desenho = [QPointF(0, 0), QPointF(20, 0), QPointF(20, 20)]
    widget.finalizar_modo_desenho()
    assert undo_stack.count() == 0

    # Tentativa de deletar / converter itens
    item_circ = ItemBoundingCirculo({"circulo": {"x": 10, "y": 10, "raio": 10}}, lambda _i: None)
    widget.itens_poi = {0: item_circ}
    widget.deletar_item_poi(item_circ)
    assert undo_stack.count() == 0

    widget.converter_item_para_circulo(item_circ)
    assert undo_stack.count() == 0

    widget.converter_item_para_retangulo(item_circ)
    assert undo_stack.count() == 0

    # Tentativa de linkagem e câmera
    ref = croqui_pb2.Mapa.Referencia()
    widget.iniciar_modo_linkagem(0, ref)
    assert getattr(widget, "modo_linkagem", False) is False

    resultado_link = widget.tratar_clique_poi_linkagem("poi_1")
    assert resultado_link is False
    assert undo_stack.count() == 0

    widget.iniciar_modo_camera(0, ref)
    assert getattr(widget, "modo_camera", False) is False

    widget.salvar_ajuste_camera()
    assert undo_stack.count() == 0

    widget.remover_ajuste_camera(0)
    assert undo_stack.count() == 0


def test_conectar_model_repeated_troca_de_modelo(qtbot):
    croqui_1 = croqui_pb2.Croqui(nome="Croqui 1")
    s1 = croqui_1.setores_ou_grupos.add().setor.conteudo
    s1.mapas.add(caminho_imagem_mapa="m1.webp")
    model_1 = CroquiModel(croqui_1)

    croqui_2 = croqui_pb2.Croqui(nome="Croqui 2")
    s2 = croqui_2.setores_ou_grupos.add().setor.conteudo
    s2.mapas.add(caminho_imagem_mapa="m2.webp")
    model_2 = CroquiModel(croqui_2)

    widget = WidgetEditorMapas(croqui_model=model_1)
    qtbot.addWidget(widget)
    widget.configurar_lista_mapas()
    assert widget._model_repeated_conectado is model_1
    assert widget.list_widget.item(0).text() == "m1.webp"

    # Reconfigurar com o mesmo modelo mantém conexão estável
    widget.configurar_lista_mapas()
    assert widget._model_repeated_conectado is model_1

    # Trocar para model_2 desconecta model_1 e conecta model_2
    widget.croqui_model = model_2
    widget.configurar_lista_mapas()
    assert widget._model_repeated_conectado is model_2
    assert widget.list_widget.item(0).text() == "m2.webp"

    # Alterações no model_1 antigo não devem mais recriar a lista de model_2
    item_m2 = widget.list_widget.item(0)
    model_1.dado_alterado.emit(s1.mapas[0], "caminho_imagem_mapa")
    assert widget.list_widget.item(0) is item_m2


def test_mapa_ativo_valido_casos_excepcionais(qtbot):
    from editor.views.widget_editor_mapas import ItemBoundingCirculo

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    # 1. Model sem obter_croqui_readonly -> aceita operação (não bloqueia por falso negativo)
    widget.croqui_model = object()
    assert widget._mapa_ativo_valido() is True

    # 2. Model cujo obter_croqui_readonly levanta exceção
    class ModelQuebrado:
        def obter_croqui_readonly(self):
            raise RuntimeError("Falha de I/O")

    widget.croqui_model = ModelQuebrado()
    assert widget._mapa_ativo_valido() is True

    # 3. Model cujo obter_croqui_readonly retorna objeto não-Message
    class ModelNaoMessage:
        def obter_croqui_readonly(self):
            return object()

    widget.croqui_model = ModelNaoMessage()
    assert widget._mapa_ativo_valido() is True

    # 4. Descarregar mapa limpa cena real, itens_poi e painel
    cena_real = CenaDesenho(widget, parent=widget)
    item_real = ItemBoundingCirculo({"circulo": {"x": 10, "y": 10, "raio": 5}}, lambda _i: None)
    cena_real.addItem(item_real)
    widget.dados_atuais = {"cena": cena_real, "itens_bb": [item_real]}
    widget.itens_poi = {0: item_real}
    widget.msg_mapa_proxy = croqui_pb2.Mapa()

    widget.descarregar_mapa()
    assert widget.msg_mapa_proxy is None
    assert len(widget.itens_poi) == 0
    assert len(cena_real.items()) == 0


def test_visual_ouroboulder_cor_padrao_e_badges(qtbot):
    """Testa a nova estética Ouroboulder: amarelo padrão, ausência de borda branca e highlight sob seleção."""
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    # 1. Cor padrão de linha sem 'cor' informada deve ser amarelo (#FFD600)
    pt_sem_cor = {
        "id": "v_amarela",
        "linha": {
            "conteudo": {
                "nos": [
                    {"x": 10, "y": 10, "tipo": 1, "rotulo": "1"},
                    {"x": 50, "y": 50, "tipo": 0},
                    {"x": 100, "y": 100, "tipo": 11, "rotulo": "T"},
                ]
            }
        },
    }
    item = ItemTrajetoLinha(pt_sem_cor, lambda _: None)
    assert item.cor_hex.upper() == "#FFD600"
    assert item.pen().color().name().upper() == "#FFD600"

    # 2. Alça de nó em estado de repouso (não selecionada)
    alca_inicio = item.alcas[0]
    assert alca_inicio.obter_tipo_int() == 1
    assert alca_inicio.obter_tamanho_fonte() >= 12

    img_repouso = _pintar_item_em_imagem(alca_inicio, tamanho=80)
    # Fundo escuro neutro (#1A1A1A) presente
    assert _contem_cor_aproximada(img_repouso, QColor("#1A1A1A"))
    # Borda externa do círculo (raio=19, centro=40) não tem stroke branco espesso nem amarelo
    assert img_repouso.pixelColor(40, 21) != QColor("#FFFFFF")
    assert not _contem_cor_aproximada(img_repouso, QColor("#FFD600"))

    # 3. Alça sob seleção: fundo escuro preservado + borda amarela (#FFD600) da cor da via
    item.setSelected(True)
    img_selecionada = _pintar_item_em_imagem(alca_inicio, tamanho=80)
    assert _contem_cor_aproximada(img_selecionada, QColor("#1A1A1A"))
    assert _contem_cor_aproximada(img_selecionada, QColor("#FFD600"))


def test_alca_no_seta_direcional(qtbot):
    """Testa a criação, renderização e orientação real de nó do tipo SETA_DIRECIONAL."""
    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    pt_dict = {
        "id": "v_seta",
        "cor": "#FFD600",
        "linha": {
            "conteudo": {
                "nos": [
                    {"x": 0, "y": 0, "tipo": 1, "rotulo": "1"},
                    {"x": 50, "y": 50, "tipo": 12},  # Seta direcional no meio
                    {"x": 100, "y": 100, "tipo": 5},
                ]
            }
        },
    }
    item = ItemTrajetoLinha(pt_dict, lambda _: None)
    alca_seta = item.alcas[1]
    assert alca_seta.obter_tipo_int() == 12
    assert "Seta Direcional" in alca_seta.obter_nome_tipo(12)

    # Renderização real da seta direcional orientada a 45 graus em QImage
    img_seta = _pintar_item_em_imagem(alca_seta, tamanho=60)
    assert _contem_cor_aproximada(img_seta, QColor("#FFD600"))
    # Como o vetor é (0,0) -> (100,100), a ponta da seta estende-se no quadrante (+x, +y) (x>30, y>30)
    assert img_seta.pixelColor(35, 35).alpha() > 200

    # Alterar outro nó para SETA_DIRECIONAL
    item.alterar_tipo_no(0, 12)
    assert item.alcas[0].obter_tipo_int() == 12


def test_ao_clicar_nova_rota_fluxos(qtbot):
    """Testa abertura do diálogo real de nova rota e início do modo de desenho."""
    from editor.views.dialogos.dialogo_nova_rota_mapa import DialogoNovaRotaMapa

    widget, _model, _ctrl, _stack, _croqui, _setor, _mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )

    dialogos_abertos: list[QDialog] = []

    def _cancelar_dialogo(dlg: QDialog) -> int:
        dialogos_abertos.append(dlg)
        return int(QDialog.DialogCode.Rejected)

    widget.definir_executor_dialogo(_cancelar_dialogo)

    # 1. Mapa inválido (None) -> aborta sem abrir diálogo
    widget.msg_mapa_proxy = None
    widget.ao_clicar_nova_rota()
    assert len(dialogos_abertos) == 0
    assert widget.modo_nova_rota is False

    # 2. Mapa válido, diálogo cancelado
    widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")
    widget.ao_clicar_nova_rota()
    assert len(dialogos_abertos) == 1
    assert isinstance(dialogos_abertos[0], DialogoNovaRotaMapa)
    assert widget.modo_nova_rota is False

    # 3. Diálogo aceito com criação inline de nova rota
    def _aceitar_super_rota(dlg: QDialog) -> int:
        assert isinstance(dlg, DialogoNovaRotaMapa)
        dlg.input_busca.setText("Super Rota")
        dlg.lista_resultados.setCurrentRow(0)
        return int(QDialog.DialogCode.Accepted)

    widget.definir_executor_dialogo(_aceitar_super_rota)
    widget.ao_clicar_nova_rota()
    assert widget.modo_nova_rota is True
    assert widget.dados_nova_rota_atual is not None
    assert widget.dados_nova_rota_atual["nome"] == "Super Rota"


def test_obter_setor_atual_fluxos(qtbot):
    """Testa recuperação do setor ativo por índices e por busca fallback."""
    from aresta_api.proto.generated import croqui_pb2
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    # 1. Sem model nem controller
    widget = WidgetEditorMapas()
    assert widget._obter_setor_atual() is None

    # 2. Com croqui vazio
    croqui = croqui_pb2.Croqui()
    model = CroquiModel(croqui)
    widget.croqui_model = model
    assert widget._obter_setor_atual() is None

    # 3. Com subsetor dentro de grupo
    croqui.nome = "Pico 1"
    sg = croqui.setores_ou_grupos.add()
    grupo = sg.grupo.conteudo
    subsetor = grupo.setores.add()
    subsetor.conteudo.nome = "Subsetor A"
    mapa_sub = subsetor.conteudo.mapas.add(caminho_imagem_mapa="sub.webp")

    widget.msg_mapa_proxy = mapa_sub
    widget.dados_atuais = {"sg_idx": 0, "s_idx": 0, "tipo": "subsetor"}
    setor_obtido = widget._obter_setor_atual()
    assert setor_obtido is not None
    assert setor_obtido.nome == "Subsetor A"

    # 4. Fallback: índices não batem, mas mapa existe em grupo
    widget.dados_atuais = {"sg_idx": 99, "s_idx": 99, "tipo": "subsetor"}
    setor_fb = widget._obter_setor_atual()
    assert setor_fb is not None
    assert setor_fb.nome == "Subsetor A"


def test_mira_snap_e_edicao_pontos(qtbot):
    """Testa mira magnética de snap, adição e remoção de pontos no modo nova rota."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor

    from aresta_api.proto.generated import croqui_pb2
    from editor.views.widget_editor_mapas import CenaDesenho, WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    # Fora do modo_nova_rota, mira_snap retorna coordenada intacta
    pt = QPointF(50, 50)
    assert widget.atualizar_mira_snap(pt) == pt

    cena = CenaDesenho(widget)
    widget.visualizador.setScene(cena)
    dados = {"cena": cena, "itens_bb": []}
    widget.dados_atuais = dados

    # Cria mapa com uma linha para testar snap
    mapa = croqui_pb2.Mapa()
    poi = mapa.pontos_de_interesse.add(uid="linha_existente")
    no1 = poi.linha.conteudo.nos.add(x=100, y=100)
    no2 = poi.linha.conteudo.nos.add(x=200, y=200)
    widget.msg_mapa_proxy = mapa

    widget.iniciar_modo_nova_rota({"nome": "Rota Teste"}, dados)

    # 1. Snap a vértice (nó) -> mira laranja
    pt_perto_no = QPointF(102, 101)
    snapped_no = widget.atualizar_mira_snap(pt_perto_no)
    assert snapped_no == QPointF(100, 100)
    assert widget.item_mira_snap is not None
    assert widget.item_mira_snap.isVisible() is True
    assert widget.item_mira_snap.pen().color() == QColor(255, 109, 0)

    # 2. Snap a curva -> mira ciano
    pt_perto_curva = QPointF(150, 153)
    snapped_curva = widget.atualizar_mira_snap(pt_perto_curva)
    assert snapped_curva != pt_perto_curva
    assert widget.item_mira_snap.pen().color() == QColor(0, 229, 255)

    # 3. Ponto livre -> esconde a mira
    pt_livre = QPointF(800, 800)
    snapped_livre = widget.atualizar_mira_snap(pt_livre)
    assert snapped_livre == pt_livre
    assert widget.item_mira_snap.isVisible() is False

    # 4. Adiciona primeiro ponto (ramo de 1 ponto)
    widget.adicionar_ponto_nova_rota(QPointF(10, 10))
    assert len(widget.pontos_nova_rota) == 1

    # 5. Adiciona segundo ponto (ramo de curva)
    widget.adicionar_ponto_nova_rota(QPointF(20, 20))
    assert len(widget.pontos_nova_rota) == 2

    # 6. Desfaz ponto -> volta para 1 ponto
    widget.desfazer_ponto_nova_rota()
    assert len(widget.pontos_nova_rota) == 1

    # 7. Desfaz último ponto -> cancela modo automaticamente
    widget.desfazer_ponto_nova_rota()
    assert widget.modo_nova_rota is False


def test_finalizar_modo_nova_rota_poucos_pontos(qtbot):
    """Testa cancelamento automático ao finalizar com menos de 2 pontos."""
    from PySide6.QtCore import QPointF

    from editor.views.widget_editor_mapas import CenaDesenho, WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)
    cena = CenaDesenho(widget)
    widget.visualizador.setScene(cena)
    dados = {"cena": cena, "itens_bb": []}
    widget.iniciar_modo_nova_rota({"nome": "Curta"}, dados)
    widget.adicionar_ponto_nova_rota(QPointF(10, 10))

    widget.finalizar_modo_nova_rota()
    assert widget.modo_nova_rota is False


def test_finalizar_modo_nova_rota_deduplica_pontos_consecutivos(qtbot):
    """Testa remoção de pontos consecutivos idênticos ou jitter (<1px) ao finalizar."""
    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")
    widget.iniciar_modo_nova_rota(
        {"nome": "Via Jitter", "tipo": "boulder", "nova": True}, widget.dados_atuais
    )

    # 4 pontos onde os últimos são coincidentes/muito próximos (duplo clique)
    widget.pontos_nova_rota = [
        QPointF(10.0, 10.0),
        QPointF(50.0, 50.0),
        QPointF(50.0, 50.0),
        QPointF(50.2, 50.1),
    ]

    widget.finalizar_modo_nova_rota()
    assert widget.modo_nova_rota is False
    assert len(mapa.pontos_de_interesse) == 1
    nos = mapa.pontos_de_interesse[0].linha.conteudo.nos
    assert len(nos) == 2
    assert (nos[0].x, nos[0].y) == (10, 10)
    assert (nos[1].x, nos[1].y) == (50, 50)


def test_finalizar_modo_nova_rota_sem_ligacao_deduplica_pontos(qtbot):
    """Testa finalização de linha avulsa (sem_ligacao=True) com deduplicação de pontos."""
    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")
    widget.iniciar_modo_nova_rota({"sem_ligacao": True}, widget.dados_atuais)

    widget.pontos_nova_rota = [
        QPointF(10.0, 10.0),
        QPointF(50.0, 50.0),
        QPointF(50.0, 50.0),
    ]

    widget.finalizar_modo_nova_rota()
    assert widget.modo_nova_rota is False
    assert len(mapa.pontos_de_interesse) == 1
    assert len(mapa.pontos_de_interesse[0].linha.conteudo.nos) == 2
    assert len(mapa.referencias) == 0


def test_mover_no_soldado_casos_borda(qtbot):
    """Testa casos de borda do método mover_no_soldado."""
    widget_sem_ctrl = WidgetEditorMapas()
    qtbot.addWidget(widget_sem_ctrl)
    # Sem controller ou proxy -> não quebra
    widget_sem_ctrl.mover_no_soldado(QPointF(10, 10), QPointF(20, 20))

    widget, _model, _ctrl, undo_stack, _croqui, _setor, _mapa, proxy_mapa = (
        _criar_contexto_editor_real(qtbot)
    )
    widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")

    # Posição inicial igual à final -> retorna cedo
    widget.mover_no_soldado(QPointF(10, 10), QPointF(10, 10))
    assert undo_stack.count() == 0

    # Com proxy sem linhas coincidentes -> retorna cedo
    widget.mover_no_soldado(QPointF(10, 10), QPointF(20, 20))
    assert undo_stack.count() == 0


def test_cobertura_restante_novos_metodos(qtbot):
    """Testa os branches finais dos métodos garantindo cobertura sem mocks."""
    from types import SimpleNamespace

    widget, model, _ctrl, undo_stack, croqui, _setor, mapa, _proxy = _criar_contexto_editor_real(
        qtbot
    )

    # 1. iniciar_modo_nova_rota com mapa órfão/inválido
    widget.msg_mapa_proxy = croqui_pb2.Mapa(caminho_imagem_mapa="invalido.webp")
    widget.iniciar_modo_nova_rota({"nome": "Via Inv"})
    assert widget.modo_nova_rota is False

    # 2. _obter_setor_atual com fallback em setor padrão e quando mapa não existe em nenhum setor
    widget.msg_mapa_proxy = mapa
    widget.dados_atuais = {"sg_idx": 99}
    setor_fb = widget._obter_setor_atual()
    assert setor_fb is not None
    assert setor_fb.nome == "Setor Real"

    mapa_fantasma = croqui_pb2.Mapa(caminho_imagem_mapa="fantasma.webp")
    widget.msg_mapa_proxy = mapa_fantasma
    assert widget._obter_setor_atual() is None

    # 3. mover_no_soldado onde nó já possui coordenada final (x_fim, y_fim) no proxy
    poi = mapa.pontos_de_interesse.add(uid="linha_1")
    poi.linha.conteudo.nos.add(x=200, y=200)
    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")
    widget.mover_no_soldado(QPointF(100, 100), QPointF(200, 200))
    assert undo_stack.count() == 1

    # 4. _obter_setor_atual com setor plano sem atributo conteudo
    croqui_plano = SimpleNamespace(setores_ou_grupos=[SimpleNamespace(setor="SetorDireto")])

    class _ModelPlano:
        def obter_croqui_readonly(self):
            return croqui_plano

    widget.croqui_model = _ModelPlano()
    widget.dados_atuais = {"sg_idx": 0, "tipo": "setor"}
    assert widget._obter_setor_atual() == "SetorDireto"


def test_destaque_poi_linha_mantem_brush_transparente_e_altera_pen(qtbot):
    """[TDD] Verifica que destacar uma linha aplica pen destacada sem preencher a curva aberta com polígono."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor

    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import ItemTrajetoLinha, WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    poi = mapa.pontos_de_interesse.add(uid="linha_teste", cor="#FFD600")
    poi.linha.estilo = croqui_pb2.LinhaTrajeto.EstiloTraco.TRACEJADO
    poi.linha.espessura = 3
    n1 = poi.linha.conteudo.nos.add(x=10, y=10, tipo=1)
    n2 = poi.linha.conteudo.nos.add(x=50, y=100, tipo=0)
    n3 = poi.linha.conteudo.nos.add(x=100, y=20, tipo=11)

    ref = mapa.referencias.add(alvo_uid="Via Teste")
    ref.pontos_uids.append("linha_teste")

    proxy_mapa = ReadOnlyProxy(mapa)
    widget.set_mapa_atual(proxy_mapa)

    item_linha = widget.itens_poi.get(0)
    assert isinstance(item_linha, ItemTrajetoLinha)

    # 1. Destaque temporário (linha selecionada em ciano)
    widget.destacar_pois_temporariamente(ref)

    # O brush da linha NUNCA pode ser verde ou ciano (deve permanecer transparente sem polígono)
    brush = item_linha.brush if not callable(item_linha.brush) else item_linha.brush()
    pen = item_linha.pen if not callable(item_linha.pen) else item_linha.pen()
    assert brush.color().alpha() == 0 or brush.style() == Qt.BrushStyle.NoBrush
    # A pen deve estar destacada em ciano
    assert pen.color() == QColor(0, 255, 255)

    # 2. Remoção de destaque (fora do modo linkagem)
    widget.remover_destaque_pois(force=True)
    brush_pos = item_linha.brush if not callable(item_linha.brush) else item_linha.brush()
    pen_pos = item_linha.pen if not callable(item_linha.pen) else item_linha.pen()
    # Brush permanece transparente
    assert brush_pos.color().alpha() == 0 or brush_pos.style() == Qt.BrushStyle.NoBrush
    # Pen volta para a cor original da linha
    assert pen_pos.color() == QColor("#FFD600")

    # 3. Hover na linha durante remover_destaque_pois
    item_linha.is_hovered = True
    widget.remover_destaque_pois(force=True)
    pen_hover = item_linha.pen if not callable(item_linha.pen) else item_linha.pen()
    assert pen_hover.color() == QColor(255, 140, 0)
    item_linha.is_hovered = False

    # 4. Estilos de traço no criar_pen_padrao
    for estilo_nome, pen_style in [
        ("SOLIDO", Qt.PenStyle.SolidLine),
        ("PONTILHADO", Qt.PenStyle.DotLine),
        ("CAMINHADA", Qt.PenStyle.DashLine),
    ]:
        item_linha.pt_dict["linha"]["estilo"] = estilo_nome
        pen_estilo = item_linha.criar_pen_padrao()
        assert pen_estilo.style() == pen_style


def test_modo_linkagem_clique_alca_no_trajeto_alterna_linkagem_e_bloqueia_movimento(qtbot):
    """[TDD] Verifica que clicar no círculo/nó de uma linha alterna a linkagem e bloqueia arraste durante o modo."""
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QGraphicsItem

    from editor.views.widget_editor_mapas import AlcaNoTrajeto, ItemTrajetoLinha

    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    poi = mapa.pontos_de_interesse.add(uid="linha_alca", rotulo="1", cor="#FFD600")
    poi.linha.conteudo.nos.add(x=10, y=10, tipo=1)
    poi.linha.conteudo.nos.add(x=80, y=80, tipo=11)
    ref = mapa.referencias.add(alvo_uid="Via Alca", pontos_uids=["linha_alca"])

    widget.set_mapa_atual(proxy_mapa)

    item_linha = widget.itens_poi.get(0)
    assert isinstance(item_linha, ItemTrajetoLinha)
    assert len(item_linha.alcas) == 2
    alca_inicio = item_linha.alcas[0]

    widget.iniciar_modo_linkagem(0, proxy_mapa.referencias[0])

    # Verifica que as alças não podem ser arrastadas durante o modo linkagem
    assert not bool(alca_inicio.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsMovable)

    # Clica diretamente na alça de início da linha (alterna removendo a linha da referência)
    evento_clique = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPointF(0, 0),
        QPointF(0, 0),
        QPointF(0, 0),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    alca_inicio.mousePressEvent(evento_clique)

    assert "linha_alca" not in mapa.referencias[0].pontos_uids

    # Ao parar o modo linkagem, restaura a capacidade de movimentação das alças
    widget.parar_modo_linkagem()
    assert bool(alca_inicio.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsMovable)

    # Alça criada durante modo linkagem herda flags não-móveis
    widget.iniciar_modo_linkagem(0, ref)
    nova_alca = AlcaNoTrajeto(0, {"x": 0, "y": 0}, item_linha)
    assert not bool(nova_alca.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsMovable)
    widget.parar_modo_linkagem()


def test_context_menu_alca_no_intermediario_oferece_separar_traco(qtbot):
    """[TDD] Verifica que o nó intermediário oferece a ação de separar traço e divide a linha no controller real."""
    from PySide6.QtGui import QContextMenuEvent

    from editor.views.widget_editor_mapas import ItemTrajetoLinha

    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    poi = mapa.pontos_de_interesse.add(uid="linha_sep", cor="#FFD600")
    poi.linha.conteudo.nos.add(x=10, y=10)
    poi.linha.conteudo.nos.add(x=50, y=50)
    poi.linha.conteudo.nos.add(x=100, y=100)

    widget.set_mapa_atual(proxy_mapa)

    item_linha = widget.itens_poi.get(0)
    assert isinstance(item_linha, ItemTrajetoLinha)
    alca_meio = item_linha.alcas[1]
    assert alca_meio.indice == 1

    textos_acoes: list[str] = []

    def capturar_e_separar(menu, _pos):
        textos_acoes.extend(a.text() for a in menu.actions())
        acao_sep = next((a for a in menu.actions() if "Separar Traços neste Nó" in a.text()), None)
        if acao_sep is not None:
            acao_sep.trigger()
        return acao_sep

    alca_meio.definir_executor_menu(capturar_e_separar)
    evento = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(50, 50), QPoint(50, 50))
    alca_meio.contextMenuEvent(evento)

    assert any("Separar Traços neste Nó" in t for t in textos_acoes)
    assert len(mapa.pontos_de_interesse) == 2


def test_context_menu_alca_no_extremo_oferece_adicionar_linha_a_partir_do_ponto(qtbot):
    """[TDD] Verifica que nó de extremo oferece adicionar nova linha a partir deste ponto."""
    from PySide6.QtGui import QContextMenuEvent

    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    poi = mapa.pontos_de_interesse.add(uid="linha_ext", cor="#FFD600")
    poi.linha.conteudo.nos.add(x=10, y=10)
    poi.linha.conteudo.nos.add(x=50, y=50)

    widget.set_mapa_atual(proxy_mapa)

    item_linha = widget.itens_poi.get(0)
    alca_fim = item_linha.alcas[1]

    textos_acoes: list[str] = []

    def capturar_e_continuar(menu, _pos):
        textos_acoes.extend(a.text() for a in menu.actions())
        acao = next(
            (a for a in menu.actions() if "Adicionar Nova Linha a partir deste Ponto" in a.text()),
            None,
        )
        if acao is not None:
            acao.trigger()
        return acao

    alca_fim.definir_executor_menu(capturar_e_continuar)
    evento = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, QPoint(50, 50), QPoint(50, 50))
    alca_fim.contextMenuEvent(evento)

    assert any("Adicionar Nova Linha a partir deste Ponto" in t for t in textos_acoes)
    assert widget.modo_nova_rota is True
    assert widget.dados_nova_rota_atual.get("sem_ligacao") is True
    assert len(widget.pontos_nova_rota) == 1
    assert widget.pontos_nova_rota[0] == QPointF(50, 50)


def test_modo_nova_linha_avulsa_sem_ligacao_adiciona_linha_sem_referencia(qtbot):
    """[TDD] Verifica que concluir o desenho de uma linha avulsa sem ligação persiste via adicionar_linha."""
    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    widget.set_mapa_atual(proxy_mapa)

    widget.iniciar_modo_nova_rota(dados_rota={"sem_ligacao": True}, ponto_inicial=QPointF(10, 10))
    widget.adicionar_ponto_nova_rota(QPointF(40, 40))
    widget.finalizar_modo_nova_rota()

    assert len(mapa.pontos_de_interesse) == 1
    assert mapa.pontos_de_interesse[0].HasField("linha")
    assert len(mapa.referencias) == 0


def test_botao_linha_avulsa_inicia_modo_desenho(qtbot):
    """[TDD] Verifica que o botão btn_nova_linha_avulsa aciona o modo de nova linha sem ligação."""
    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    proxy_mapa = ReadOnlyProxy(mapa)
    widget.set_mapa_atual(proxy_mapa)

    assert hasattr(widget, "btn_nova_linha_avulsa")
    widget.btn_nova_linha_avulsa.click()

    assert widget.modo_nova_rota is True
    assert widget.dados_nova_rota_atual.get("sem_ligacao") is True


def test_visualizador_pan_com_botao_do_meio_no_modo_nova_rota(qtbot):
    """[TDD] Verifica que o botão do meio arrasta a visualização sem inserir nós durante modo_nova_rota."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    proxy_mapa = ReadOnlyProxy(mapa)
    widget.set_mapa_atual(proxy_mapa)

    widget.iniciar_modo_nova_rota(ponto_inicial=QPointF(20, 20))
    assert len(widget.pontos_nova_rota) == 1
    vis = widget.visualizador
    assert vis.cursor().shape() == Qt.CursorShape.CrossCursor

    # 1. Pressiona botão do meio
    ev_press = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPointF(50, 50),
        QPointF(50, 50),
        Qt.MouseButton.MiddleButton,
        Qt.MouseButton.MiddleButton,
        Qt.KeyboardModifier.NoModifier,
    )
    vis.mousePressEvent(ev_press)
    assert vis._arrastando_mapa is True
    assert vis.cursor().shape() == Qt.CursorShape.ClosedHandCursor

    # 2. Move o mouse
    ev_move = QMouseEvent(
        QMouseEvent.Type.MouseMove,
        QPointF(30, 20),
        QPointF(30, 20),
        Qt.MouseButton.MiddleButton,
        Qt.MouseButton.MiddleButton,
        Qt.KeyboardModifier.NoModifier,
    )
    vis.mouseMoveEvent(ev_move)

    # 3. Solta o botão do meio
    ev_release = QMouseEvent(
        QMouseEvent.Type.MouseButtonRelease,
        QPointF(30, 20),
        QPointF(30, 20),
        Qt.MouseButton.MiddleButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    vis.mouseReleaseEvent(ev_release)
    assert vis._arrastando_mapa is False
    assert vis.cursor().shape() == Qt.CursorShape.CrossCursor
    assert len(widget.pontos_nova_rota) == 1, "Não deve ter adicionado pontos"


def test_visualizador_pan_com_barra_de_espaco_no_modo_nova_rota(qtbot):
    """[TDD] Verifica que segurar Barra de Espaço permite pan com botão esquerdo sem inserir nós."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QKeyEvent, QMouseEvent

    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    proxy_mapa = ReadOnlyProxy(mapa)
    widget.set_mapa_atual(proxy_mapa)

    widget.iniciar_modo_nova_rota(ponto_inicial=QPointF(20, 20))
    vis = widget.visualizador
    assert vis.cursor().shape() == Qt.CursorShape.CrossCursor

    # 1. Pressiona Espaço
    ev_space_down = QKeyEvent(
        QKeyEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier
    )
    vis.keyPressEvent(ev_space_down)
    assert getattr(vis, "_modo_espaco_pan", False) is True
    assert vis.cursor().shape() == Qt.CursorShape.OpenHandCursor

    # 2. Pressiona botão esquerdo durante espaço
    ev_press = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPointF(60, 60),
        QPointF(60, 60),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    vis.mousePressEvent(ev_press)
    assert vis._arrastando_mapa is True
    assert vis.cursor().shape() == Qt.CursorShape.ClosedHandCursor

    # 3. Move o mouse
    ev_move = QMouseEvent(
        QMouseEvent.Type.MouseMove,
        QPointF(40, 40),
        QPointF(40, 40),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    vis.mouseMoveEvent(ev_move)

    # 4. Solta botão esquerdo
    ev_release = QMouseEvent(
        QMouseEvent.Type.MouseButtonRelease,
        QPointF(40, 40),
        QPointF(40, 40),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    vis.mouseReleaseEvent(ev_release)
    assert vis._arrastando_mapa is False
    assert vis.cursor().shape() == Qt.CursorShape.OpenHandCursor

    # 5. Solta Espaço
    ev_space_up = QKeyEvent(
        QKeyEvent.Type.KeyRelease, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier
    )
    vis.keyReleaseEvent(ev_space_up)
    assert getattr(vis, "_modo_espaco_pan", False) is False
    assert vis.cursor().shape() == Qt.CursorShape.CrossCursor
    assert len(widget.pontos_nova_rota) == 1, "Não deve ter adicionado pontos"


def test_visualizador_pan_com_espaco_solto_durante_arrasto(qtbot):
    """[TDD] Verifica o caso em que a tecla Espaço é solta antes do botão do mouse ser solto."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QKeyEvent, QMouseEvent

    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    proxy_mapa = ReadOnlyProxy(mapa)
    widget.set_mapa_atual(proxy_mapa)

    widget.iniciar_modo_nova_rota(ponto_inicial=QPointF(20, 20))
    vis = widget.visualizador

    # 1. Pressiona Espaço
    vis.keyPressEvent(
        QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier)
    )
    # 2. Pressiona Botão Esquerdo
    vis.mousePressEvent(
        QMouseEvent(
            QMouseEvent.Type.MouseButtonPress,
            QPointF(50, 50),
            QPointF(50, 50),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )
    assert vis._arrastando_mapa is True

    # 3. Solta Espaço ENQUANTO ainda está arrastando
    vis.keyReleaseEvent(
        QKeyEvent(QKeyEvent.Type.KeyRelease, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier)
    )
    assert getattr(vis, "_modo_espaco_pan", False) is False
    # Continua arrastando
    assert vis._arrastando_mapa is True

    # 4. Solta Botão Esquerdo
    vis.mouseReleaseEvent(
        QMouseEvent(
            QMouseEvent.Type.MouseButtonRelease,
            QPointF(30, 30),
            QPointF(30, 30),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )
    assert vis._arrastando_mapa is False
    # Agora deve restaurar o cursor do modo (CrossCursor)
    assert vis.cursor().shape() == Qt.CursorShape.CrossCursor


def test_visualizador_zoom_wheel_atualiza_snap(qtbot):
    """[TDD] Verifica que o zoom de scroll aplica zoom in e atualiza a mira magnética no modo nova rota."""
    from PySide6.QtGui import QWheelEvent

    from editor.models.readonly_proxy import ReadOnlyProxy

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    poi = mapa.pontos_de_interesse.add(uid="linha_zoom")
    poi.linha.conteudo.nos.add(x=100, y=100)
    poi.linha.conteudo.nos.add(x=200, y=200)
    widget.set_mapa_atual(ReadOnlyProxy(mapa))

    widget.iniciar_modo_nova_rota(ponto_inicial=QPointF(20, 20))
    escala_antes = widget.visualizador.transform().m11()

    pos = widget.visualizador.mapFromScene(100, 100)
    ev_wheel = QWheelEvent(
        QPointF(pos),
        QPointF(pos),
        QPoint(0, 0),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    widget.visualizador.wheelEvent(ev_wheel)
    assert widget.visualizador.transform().m11() > escala_antes
    assert widget.item_mira_snap is not None


def test_visualizador_pan_com_botao_do_meio_em_modo_normal(qtbot):
    """[TDD] Verifica que o botão do meio também funciona fora do modo de desenho."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    proxy_mapa = ReadOnlyProxy(mapa)
    widget.set_mapa_atual(proxy_mapa)

    vis = widget.visualizador

    ev_press = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPointF(50, 50),
        QPointF(50, 50),
        Qt.MouseButton.MiddleButton,
        Qt.MouseButton.MiddleButton,
        Qt.KeyboardModifier.NoModifier,
    )
    vis.mousePressEvent(ev_press)
    assert vis._arrastando_mapa is True
    assert vis.cursor().shape() == Qt.CursorShape.ClosedHandCursor

    ev_release = QMouseEvent(
        QMouseEvent.Type.MouseButtonRelease,
        QPointF(30, 20),
        QPointF(30, 20),
        Qt.MouseButton.MiddleButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    vis.mouseReleaseEvent(ev_release)
    assert vis._arrastando_mapa is False


def test_visualizador_zoom_wheel_zoom_out(qtbot):
    """Verifica que o zoom out (roda para baixo) reduz a escala e atualiza o snap."""
    from PySide6.QtGui import QWheelEvent

    from editor.models.readonly_proxy import ReadOnlyProxy

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    poi = mapa.pontos_de_interesse.add(uid="linha_zoom_out")
    poi.linha.conteudo.nos.add(x=100, y=100)
    poi.linha.conteudo.nos.add(x=200, y=200)
    widget.set_mapa_atual(ReadOnlyProxy(mapa))

    widget.iniciar_modo_nova_rota(ponto_inicial=QPointF(20, 20))
    escala_antes = widget.visualizador.transform().m11()

    pos = widget.visualizador.mapFromScene(100, 100)
    ev_wheel = QWheelEvent(
        QPointF(pos),
        QPointF(pos),
        QPoint(0, 0),
        QPoint(0, -120),  # Zoom out
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    widget.visualizador.wheelEvent(ev_wheel)
    assert widget.visualizador.transform().m11() < escala_antes
    assert widget.item_mira_snap is not None


def test_visualizador_key_release_outras_teclas(qtbot):
    """Verifica que soltar qualquer tecla além de Espaço é repassado ao super()."""
    from PySide6.QtGui import QKeyEvent

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    ev_key = QKeyEvent(QKeyEvent.Type.KeyRelease, Qt.Key.Key_A, Qt.KeyboardModifier.NoModifier)
    widget.visualizador.keyReleaseEvent(ev_key)


def test_cena_desenho_mouse_press_ignora_quando_arrastando_ou_espaco(qtbot):
    """Verifica que a CenaDesenho ignora o clique se o visualizador estiver arrastando ou em modo espaço."""
    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)
    cena = CenaDesenho(widget, parent=widget)

    widget.modo_nova_rota = True
    widget.pontos_nova_rota = []

    # 1. Com _modo_espaco_pan
    widget.visualizador._modo_espaco_pan = True
    ev1 = _criar_evento_mouse_cena(QEvent.Type.GraphicsSceneMousePress, scene_pos=QPointF(10, 10))
    cena.mousePressEvent(ev1)
    assert len(widget.pontos_nova_rota) == 0

    # 2. Com _arrastando_mapa
    widget.visualizador._modo_espaco_pan = False
    widget.visualizador._arrastando_mapa = True
    ev2 = _criar_evento_mouse_cena(QEvent.Type.GraphicsSceneMousePress, scene_pos=QPointF(10, 10))
    cena.mousePressEvent(ev2)
    assert len(widget.pontos_nova_rota) == 0


def test_aviso_espaco_arrastar_em_label_modo_e_label_info(qtbot):
    """Verifica que as mensagens de modo e dicas informam sobre navegação com Espaço+Arrastar."""
    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    # 1. Verifica label_info
    assert "Espaço+Arrastar" in widget.label_info.text()
    assert "Botão Meio" in widget.label_info.text()

    mapa = croqui_pb2.Mapa()
    widget.set_mapa_atual(ReadOnlyProxy(mapa))

    # 2. Modo nova rota
    widget.iniciar_modo_nova_rota({"nome": "Via Teste"})
    assert "Espaço+Arrastar" in widget.label_modo.text()
    assert "Botão Meio" in widget.label_modo.text()

    # 3. Modo linha avulsa
    widget.iniciar_modo_nova_rota({"sem_ligacao": True})
    assert "Espaço+Arrastar" in widget.label_modo.text()
    assert "Botão Meio" in widget.label_modo.text()


def test_alteracao_rotulo_no_atualiza_painel_referencias_em_tempo_real(qtbot):
    """[TDD] Verifica se renomear o rótulo de um nó de círculo identificador atualiza o painel de referências em tempo real."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    mapa = sg.setor.conteudo.mapas.add()
    mapa.caminho_imagem_mapa = "mapa.png"

    poi = mapa.pontos_de_interesse.add()
    poi.uid = "linha_1"
    poi.linha.conteudo.nos.add(
        x=10, y=10, tipo=croqui_pb2.NoTrajeto.TipoNo.CIRCULO_IDENTIFICADOR, rotulo="1"
    )
    poi.linha.conteudo.nos.add(x=50, y=50, tipo=croqui_pb2.NoTrajeto.TipoNo.PASSAGEM)

    ref = mapa.referencias.add()
    ref.alvo_uid = "Via das Andorinhas"
    ref.pontos_uids.append("linha_1")

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = MapasController(model, stack)

    widget = WidgetEditorMapas(mapas_controller=controller)
    qtbot.addWidget(widget)

    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    widget.set_mapa_atual(proxy_mapa)

    card = widget.painel_referencias.layout_cards.itemAt(0).widget()
    assert "Codenome: <b>[ 1 ]</b>" in card.lbl_preview.text()

    item_linha = widget.itens_poi.get(0)
    assert item_linha is not None

    # Renomeia o rótulo do nó 0 de "1" para "2"
    item_linha.definir_rotulo_no(0, "2")

    # Verifica se o card no painel de referências foi atualizado instantaneamente sem trocar de aba
    assert "Codenome: <b>[ 2 ]</b>" in card.lbl_preview.text()


def test_renomear_poi_no_mapa_atualiza_referencias_em_tempo_real(qtbot):
    """[TDD] Verifica se renomear o ID e label de um POI pelo menu de contexto do mapa atualiza as referências e o painel em tempo real."""
    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    mapa = sg.setor.conteudo.mapas.add()
    mapa.caminho_imagem_mapa = "mapa.png"

    poi = mapa.pontos_de_interesse.add()
    poi.uid = "poi_setor_1"
    poi.rotulo = "Setor Bloco"
    poi.circulo.x = 20
    poi.circulo.y = 20
    poi.circulo.raio = 15

    ref = mapa.referencias.add()
    ref.alvo_uid = "Bloco Principal"
    ref.pontos_uids.append("poi_setor_1")

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = MapasController(model, stack)

    def _escolher_renomear(menu, _pos):
        return next((a for a in menu.actions() if a.text() == "Renomear Ponto de Interesse"), None)

    def _preencher_dialogo(dialogo: QDialog) -> int:
        dialogo.input_id.setText("poi_setor_renomeado")
        dialogo.input_label.setText("Setor Novo Bloco")
        btn_vermelho = next(
            b for b in dialogo.findChildren(QPushButton) if "#FF1744" in b.toolTip()
        )
        btn_vermelho.click()
        dialogo.input_texto_visivel.setText("")
        return int(QDialog.DialogCode.Accepted)

    widget = WidgetEditorMapas(
        mapas_controller=controller,
        croqui_model=model,
        executor_menu=_escolher_renomear,
        executor_dialogo=_preencher_dialogo,
    )
    qtbot.addWidget(widget)

    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    widget.set_mapa_atual(proxy_mapa)

    card = widget.painel_referencias.layout_cards.itemAt(0).widget()
    assert "Codenome: <b>[ Setor Bloco ]</b>" in card.lbl_preview.text()

    item_poi = widget.itens_poi.get(0)
    assert item_poi is not None

    item_poi.contextMenuEvent(_criar_evento_contexto_cena(pos=QPointF(20, 20)))

    # Verifica se o ID no mapa foi alterado
    croqui_atual = model.obter_croqui_readonly()
    mapa_atual = croqui_atual.setores_ou_grupos[0].setor.conteudo.mapas[0]
    assert mapa_atual.pontos_de_interesse[0].uid == "poi_setor_renomeado"
    assert mapa_atual.pontos_de_interesse[0].rotulo == "Setor Novo Bloco"
    assert list(mapa_atual.referencias[0].pontos_uids) == ["poi_setor_renomeado"]

    # Verifica se o card no painel de referências foi atualizado com o novo codenome
    card_atualizado = widget.painel_referencias.layout_cards.itemAt(0).widget()
    assert "Codenome: <b>[ Setor Novo Bloco ]</b>" in card_atualizado.lbl_preview.text()

    # Testa Undo
    stack.undo()
    mapa_undo = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    assert mapa_undo.pontos_de_interesse[0].uid == "poi_setor_1"
    assert list(mapa_undo.referencias[0].pontos_uids) == ["poi_setor_1"]
    card_undo = widget.painel_referencias.layout_cards.itemAt(0).widget()
    assert "Codenome: <b>[ Setor Bloco ]</b>" in card_undo.lbl_preview.text()


def test_montar_submenu_cores_com_padrao_ativo(qtbot):
    from PySide6.QtWidgets import QMenu

    from editor.views.widget_editor_mapas import montar_submenu_cores

    menu_principal = QMenu()
    chamadas_definir = []
    chamadas_custom = []
    chamadas_padrao = []

    sub = montar_submenu_cores(
        menu=menu_principal,
        cor_atual=None,
        callback_definir=lambda c: chamadas_definir.append(c),
        callback_personalizada=lambda: chamadas_custom.append(True),
        callback_padrao=lambda: chamadas_padrao.append(True),
    )

    acoes = sub.actions()
    # A primeira ação deve ser Padrão do Sistema com ●
    acao_padrao = acoes[0]
    assert "Padrão do Sistema" in acao_padrao.text()
    assert "●" in acao_padrao.text()
    assert acao_padrao.isChecked()

    # Dispara a ação de padrão
    acao_padrao.trigger()
    assert len(chamadas_padrao) == 1

    # Verifica que as cores da paleta estão presentes e desmarcadas
    acoes_texto = [a.text() for a in acoes]
    assert any("Vermelho" in t and "●" not in t for t in acoes_texto)

    # Dispara uma cor da paleta
    acao_vermelho = next(a for a in acoes if "Vermelho" in a.text())
    acao_vermelho.trigger()
    assert chamadas_definir == ["#FF1744"]

    # Verifica ação personalizada
    acao_custom = next(a for a in acoes if "Personalizada" in a.text())
    assert "●" not in acao_custom.text()
    acao_custom.trigger()
    assert len(chamadas_custom) == 1


def test_montar_submenu_cores_com_paleta_ativa(qtbot):
    from PySide6.QtWidgets import QMenu

    from editor.views.widget_editor_mapas import montar_submenu_cores

    menu_principal = QMenu()
    sub = montar_submenu_cores(
        menu=menu_principal,
        cor_atual="#FF6D00",
        callback_definir=lambda c: None,
        callback_personalizada=lambda: None,
        callback_padrao=lambda: None,
    )

    acoes = sub.actions()
    acao_padrao = acoes[0]
    assert "Padrão do Sistema" in acao_padrao.text()
    assert "●" not in acao_padrao.text()
    assert not acao_padrao.isChecked()

    acao_laranja = next(a for a in acoes if "Laranja" in a.text())
    assert "●" in acao_laranja.text()
    assert acao_laranja.isChecked()


def test_montar_submenu_cores_com_cor_personalizada_e_sem_padrao(qtbot):
    from PySide6.QtWidgets import QMenu

    from editor.views.widget_editor_mapas import montar_submenu_cores

    menu_principal = QMenu()
    sub = montar_submenu_cores(
        menu=menu_principal,
        cor_atual="#998877",
        callback_definir=lambda c: None,
        callback_personalizada=lambda: None,
        callback_padrao=None,
    )

    acoes = sub.actions()
    # Sem callback_padrao, Padrão do Sistema não deve existir
    assert not any("Padrão do Sistema" in a.text() for a in acoes)

    acao_custom = next(a for a in acoes if "Personalizada" in a.text())
    assert "●" in acao_custom.text()
    assert "#998877" in acao_custom.text()
    assert acao_custom.isChecked()


def test_estilo_visual_circulo_retangulo_quadrado_padrao_e_customizado(qtbot):
    from PySide6.QtGui import QColor

    from editor.views.widget_editor_mapas import (
        ItemBoundingCirculo,
        ItemBoundingQuadrado,
        ItemBoundingRetangulo,
    )

    # Círculo
    circ = ItemBoundingCirculo({"circulo": {"x": 10, "y": 10, "raio": 5}}, lambda item: None)
    assert circ.pen().color() == QColor(100, 255, 100)
    assert circ.brush().color().alpha() == 60

    # Atualiza com cor customizada
    circ.carregar_de_dict({"circulo": {"x": 10, "y": 10, "raio": 5}, "cor": "#FF1744"})
    assert circ.pen().color().name().upper() == "#FF1744"
    assert circ.brush().color().alpha() == 60
    assert circ.brush().color().red() == 255

    # Reset para padrão (removendo cor)
    circ.carregar_de_dict({"circulo": {"x": 10, "y": 10, "raio": 5}, "cor": ""})
    assert circ.pen().color() == QColor(100, 255, 100)
    assert circ.brush().color().alpha() == 60

    # Retângulo
    ret = ItemBoundingRetangulo(
        {"retangulo": {"x": 10, "y": 10, "comprimento": 20, "largura": 15}, "cor": "#FFD600"},
        lambda item: None,
    )
    assert ret.pen().color().name().upper() == "#FFD600"
    assert ret.brush().color().alpha() == 60

    ret.carregar_de_dict(
        {"retangulo": {"x": 10, "y": 10, "comprimento": 20, "largura": 15}, "cor": ""}
    )
    assert ret.pen().color() == QColor(100, 255, 100)

    # Quadrado
    quad = ItemBoundingQuadrado({"quadrado": {"x": 10, "y": 10, "lado": 20}}, lambda item: None)
    assert quad.pen().color() == QColor(100, 255, 100)

    quad.carregar_de_dict({"quadrado": {"x": 10, "y": 10, "lado": 20}, "cor": "#00E5FF"})
    assert quad.pen().color().name().upper() == "#00E5FF"
    assert quad.brush().color().alpha() == 60


def test_estilo_visual_poligono_e_alcas_padrao_e_customizado(qtbot):
    from PySide6.QtGui import QColor

    from editor.views.widget_editor_mapas import ItemBoundingPoligono

    poly = ItemBoundingPoligono(
        {"poligono": {"coordenadas": [0, 0, 10, 0, 10, 10]}}, lambda item: None
    )
    assert poly.pen().color() == QColor(100, 100, 255)
    assert poly.brush().color().alpha() == 60
    assert len(poly.alcas) == 3
    for alca in poly.alcas:
        assert alca.brush().color() == QColor(100, 100, 255)

    # Aplica cor customizada
    poly.carregar_de_dict({"poligono": {"coordenadas": [0, 0, 10, 0, 10, 10]}, "cor": "#D500F9"})
    assert poly.pen().color().name().upper() == "#D500F9"
    assert poly.brush().color().alpha() == 60
    for alca in poly.alcas:
        assert alca.brush().color().name().upper() == "#D500F9"

    # Reset para padrão
    poly.carregar_de_dict({"poligono": {"coordenadas": [0, 0, 10, 0, 10, 10]}, "cor": ""})
    assert poly.pen().color() == QColor(100, 100, 255)
    for alca in poly.alcas:
        assert alca.brush().color() == QColor(100, 100, 255)


def test_menu_contexto_formas_mudar_cor_paleta(qtbot):
    from editor.views.widget_editor_mapas import ItemBoundingCirculo

    circ_dict = {"id": "c1", "circulo": {"x": 50, "y": 50, "raio": 20}}
    circ = ItemBoundingCirculo(circ_dict, lambda item: None)

    acoes_por_submenu = {}
    menus_mantidos = []

    def capturar_menu(menu, _pos):
        menus_mantidos.append(menu)
        for action in menu.actions():
            sub = action.menu()
            if sub:
                acoes_por_submenu[action.text()] = {a.text(): a for a in sub.actions()}
        return None

    circ.definir_executor_menu(capturar_menu)
    circ.contextMenuEvent(
        _criar_evento_contexto_cena(pos=QPointF(50, 50), screen_pos=QPoint(100, 100))
    )

    nome_menu_cores = next((k for k in acoes_por_submenu if "Mudar Cor" in k), None)
    assert nome_menu_cores is not None, "Submenu Mudar Cor não foi encontrado"
    mapa_acoes = acoes_por_submenu[nome_menu_cores]

    acao_padrao = next(a for t, a in mapa_acoes.items() if "Padrão do Sistema" in t)
    assert "●" in acao_padrao.text()

    acao_laranja = next(a for t, a in mapa_acoes.items() if "Laranja" in t)
    acao_laranja.trigger()

    assert circ.pt_dict.get("cor") == "#FF6D00"
    assert circ.pen().color().name().upper() == "#FF6D00"
    assert circ.brush().color().alpha() == 60


def test_menu_contexto_formas_restaurar_padrao(qtbot):
    from editor.views.widget_editor_mapas import ItemBoundingRetangulo

    ret_dict = {
        "id": "r1",
        "retangulo": {"x": 50, "y": 50, "comprimento": 30, "largura": 20},
        "cor": "#FF1744",
    }
    ret = ItemBoundingRetangulo(ret_dict, lambda item: None)
    assert ret.pen().color().name().upper() == "#FF1744"

    acoes_por_submenu = {}
    menus_mantidos = []

    def capturar_menu(menu, _pos):
        menus_mantidos.append(menu)
        for action in menu.actions():
            sub = action.menu()
            if sub:
                acoes_por_submenu[action.text()] = {a.text(): a for a in sub.actions()}
        return None

    ret.definir_executor_menu(capturar_menu)
    ret.contextMenuEvent(
        _criar_evento_contexto_cena(pos=QPointF(50, 50), screen_pos=QPoint(100, 100))
    )

    mapa_acoes = acoes_por_submenu["Mudar Cor"]
    acao_padrao = next(a for t, a in mapa_acoes.items() if "Padrão do Sistema" in t)
    assert "●" not in acao_padrao.text()

    acao_vermelho = next(a for t, a in mapa_acoes.items() if "Vermelho" in t)
    assert "●" in acao_vermelho.text()

    acao_padrao.trigger()
    assert "cor" not in ret.pt_dict
    assert ret.pen().color() == QColor(100, 255, 100)


def test_menu_contexto_poligono_mudar_cor_e_adicionar_ponto(qtbot):
    from editor.views.widget_editor_mapas import ItemBoundingPoligono

    poly_dict = {"id": "p1", "poligono": {"coordenadas": [0, 0, 20, 0, 20, 20]}}
    poly = ItemBoundingPoligono(poly_dict, lambda item: None)

    acoes_menu_principal = {}
    acoes_por_submenu = {}
    menus_mantidos = []

    def capturar_menu(menu, _pos):
        menus_mantidos.append(menu)
        for action in menu.actions():
            acoes_menu_principal[action.text()] = action
            sub = action.menu()
            if sub:
                acoes_por_submenu[action.text()] = {a.text(): a for a in sub.actions()}
        return None

    poly.definir_executor_menu(capturar_menu)
    poly.contextMenuEvent(
        _criar_evento_contexto_cena(pos=QPointF(10, 30), screen_pos=QPoint(100, 100))
    )

    assert "Mudar Cor" in acoes_por_submenu
    assert "Adicionar Ponto" in acoes_menu_principal

    acoes_menu_principal["Adicionar Ponto"].trigger()
    assert len(poly.pontos) == 4
    assert len(poly.alcas) == 4

    mapa_cores = acoes_por_submenu["Mudar Cor"]
    acao_roxo = next(a for t, a in mapa_cores.items() if "Roxo" in t)
    acao_roxo.trigger()

    assert poly.pt_dict.get("cor") == "#D500F9"
    assert poly.pen().color().name().upper() == "#D500F9"
    for alca in poly.alcas:
        assert alca.brush().color().name().upper() == "#D500F9"


def test_menu_contexto_formas_cor_personalizada(qtbot):
    from editor.views.widget_editor_mapas import ItemBoundingQuadrado

    quad_dict = {"id": "q1", "quadrado": {"x": 50, "y": 50, "lado": 20}}
    quad = ItemBoundingQuadrado(quad_dict, lambda item: None)

    acoes_por_submenu = {}
    menus_mantidos = []

    def capturar_menu(menu, _pos):
        menus_mantidos.append(menu)
        for action in menu.actions():
            sub = action.menu()
            if sub:
                acoes_por_submenu[action.text()] = {a.text(): a for a in sub.actions()}
        return None

    quad.definir_executor_menu(capturar_menu)
    quad.contextMenuEvent(
        _criar_evento_contexto_cena(pos=QPointF(50, 50), screen_pos=QPoint(100, 100))
    )

    mapa_cores = acoes_por_submenu["Mudar Cor"]
    acao_custom = next(a for t, a in mapa_cores.items() if "Personalizada" in t)
    with usar_dialogos_sistema_fake() as provedor:
        provedor.enfileirar_cor(QColor("#123456"))
        acao_custom.trigger()

    assert quad.pt_dict.get("cor") == "#123456"
    assert quad.pen().color().name().upper() == "#123456"


def test_dialogo_edicao_poi_atualiza_estilo_visual_forma(qtbot):
    from editor.views.widget_editor_mapas import ItemBoundingCirculo

    circ_dict = {"id": "c1", "label": "Circulo Original", "circulo": {"x": 50, "y": 50, "raio": 20}}
    circ = ItemBoundingCirculo(circ_dict, lambda item: None)

    def escolher_renomear(menu, _pos):
        return next((a for a in menu.actions() if a.text() == "Renomear Ponto de Interesse"), None)

    def preencher_dialogo(dialogo: QDialog) -> int:
        dialogo.input_id.setText("c1")
        dialogo.input_label.setText("Circulo Renomeado")
        btn_ciano = next(b for b in dialogo.findChildren(QPushButton) if "#00E5FF" in b.toolTip())
        btn_ciano.click()
        dialogo.input_texto_visivel.setText("")
        return int(QDialog.DialogCode.Accepted)

    circ.definir_executor_menu(escolher_renomear)
    circ.definir_executor_dialogo(preencher_dialogo)
    circ.contextMenuEvent(_criar_evento_contexto_cena(pos=QPointF(50, 50)))

    assert circ.pt_dict.get("cor") == "#00E5FF"
    assert circ.pen().color().name().upper() == "#00E5FF"


def test_menu_contexto_mudar_cor_forma_undo_redo_integracao(qtbot):
    from croqui_pb2 import Croqui

    croqui = Croqui()
    croqui.nome = "Pico Teste"
    sg = croqui.setores_ou_grupos.add()
    mapa = sg.setor.conteudo.mapas.add()
    mapa.caminho_imagem_mapa = "mapa.png"

    poi = mapa.pontos_de_interesse.add()
    poi.uid = "poi_circulo_1"
    poi.rotulo = "Circulo Teste"
    poi.circulo.x = 30
    poi.circulo.y = 30
    poi.circulo.raio = 15

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = MapasController(model, stack)

    acoes_por_submenu = {}
    menus_mantidos = []

    def capturar_menu(menu, _pos):
        menus_mantidos.append(menu)
        for action in menu.actions():
            sub = action.menu()
            if sub:
                acoes_por_submenu[action.text()] = {a.text(): a for a in sub.actions()}
        return None

    widget = WidgetEditorMapas(
        mapas_controller=controller,
        croqui_model=model,
        executor_menu=capturar_menu,
    )
    qtbot.addWidget(widget)

    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    widget.set_mapa_atual(proxy_mapa)

    item_poi = widget.itens_poi.get(0)
    assert item_poi is not None
    assert item_poi.pen().color() == QColor(100, 255, 100)

    item_poi.contextMenuEvent(
        _criar_evento_contexto_cena(pos=QPointF(30, 30), screen_pos=QPoint(100, 100))
    )

    mapa_acoes = acoes_por_submenu["Mudar Cor"]
    acao_amarelo = next(a for t, a in mapa_acoes.items() if "Amarelo" in t)
    acao_amarelo.trigger()

    assert item_poi.pt_dict.get("cor") == "#FFD600"
    assert item_poi.pen().color().name().upper() == "#FFD600"
    croqui_atual = model.obter_croqui_readonly()
    mapa_atual = croqui_atual.setores_ou_grupos[0].setor.conteudo.mapas[0]
    assert mapa_atual.pontos_de_interesse[0].cor == "#FFD600"

    stack.undo()
    assert item_poi.pen().color() == QColor(100, 255, 100)
    croqui_undo = model.obter_croqui_readonly()
    mapa_undo = croqui_undo.setores_ou_grupos[0].setor.conteudo.mapas[0]
    assert mapa_undo.pontos_de_interesse[0].cor == ""

    stack.redo()
    assert item_poi.pen().color().name().upper() == "#FFD600"
    croqui_redo = model.obter_croqui_readonly()
    mapa_redo = croqui_redo.setores_ou_grupos[0].setor.conteudo.mapas[0]
    assert mapa_redo.pontos_de_interesse[0].cor == "#FFD600"


def test_obter_cor_dialogo_chama_qcolordialog(qtbot):
    from editor.views.widget_editor_mapas import ItemBoundingCirculo

    circ = ItemBoundingCirculo({"circulo": {"x": 0, "y": 0, "raio": 10}}, lambda item: None)

    def acionar_personalizada(menu, _pos):
        for acao in menu.actions():
            sub = acao.menu()
            if sub and "Mudar Cor" in acao.text():
                for sub_acao in sub.actions():
                    if "Personalizada" in sub_acao.text():
                        sub_acao.trigger()
                        return sub_acao
        return None

    circ.definir_executor_menu(acionar_personalizada)
    with usar_dialogos_sistema_fake() as provedor:
        provedor.enfileirar_cor(QColor("#112233"))
        circ.contextMenuEvent(_criar_evento_contexto_cena(pos=QPointF(0, 0)))

    assert circ.pt_dict.get("cor") == "#112233"


def test_menu_contexto_deletar_poi_chama_callback(qtbot):
    from editor.views.widget_editor_mapas import ItemBoundingCirculo

    deletado = []
    circ = ItemBoundingCirculo(
        {"circulo": {"x": 0, "y": 0, "raio": 10}}, lambda item: deletado.append(item)
    )

    def escolher_deletar(menu, _pos):
        return next((a for a in menu.actions() if a.text() == "Deletar Ponto de Interesse"), None)

    circ.definir_executor_menu(escolher_deletar)
    circ.contextMenuEvent(_criar_evento_contexto_cena(pos=QPointF(0, 0)))

    assert deletado == [circ]


def test_dialogo_edicao_poi_remove_cor_e_texto_quando_vazios(qtbot):
    from editor.views.widget_editor_mapas import ItemBoundingCirculo

    circ_dict = {
        "id": "c1",
        "label": "Circulo",
        "cor": "#FF0000",
        "texto_visivel": "Texto",
        "circulo": {"x": 0, "y": 0, "raio": 10},
    }
    circ = ItemBoundingCirculo(circ_dict, lambda item: None)

    def escolher_renomear(menu, _pos):
        return next((a for a in menu.actions() if a.text() == "Renomear Ponto de Interesse"), None)

    def limpar_cor_e_texto(dialogo: QDialog) -> int:
        dialogo.input_id.setText("c1")
        dialogo.input_label.setText("Circulo")
        dialogo.cor_selecionada = ""
        dialogo.input_texto_visivel.setText("")
        return int(QDialog.DialogCode.Accepted)

    circ.definir_executor_menu(escolher_renomear)
    circ.definir_executor_dialogo(limpar_cor_e_texto)
    circ.contextMenuEvent(_criar_evento_contexto_cena(pos=QPointF(0, 0)))

    assert "cor" not in circ.pt_dict
    assert "texto_visivel" not in circ.pt_dict


def test_atualizar_lista_mapas_allowlist(qtbot):
    """Garante que apenas campos em escopo disparam a reconstrução da lista de mapas."""
    croqui = croqui_pb2.Croqui()
    mapa = croqui.mapas_gerais.conteudo.mapas.add()
    mapa.caminho_imagem_mapa = "mapa_teste.png"

    model = CroquiModel(croqui)
    widget = WidgetEditorMapas(croqui_model=model)
    qtbot.addWidget(widget)

    widget.configurar_lista_mapas()
    assert widget.list_widget.count() == 1
    item_inicial = widget.list_widget.item(0)

    # Campos fora da allowlist (ex: 'escalada', 'nome') devem ser ignorados
    model.dado_alterado.emit(croqui, "escalada")
    assert widget.list_widget.item(0) is item_inicial

    model.dado_alterado.emit(croqui, "nome")
    assert widget.list_widget.item(0) is item_inicial

    # Campo em escopo (ex: 'caminho_imagem_mapa') deve reconstruir
    model.dado_alterado.emit(mapa, "caminho_imagem_mapa")
    item_pos_caminho = widget.list_widget.item(0)
    assert item_pos_caminho is not item_inicial

    # Campo em escopo (ex: 'mapas') deve reconstruir
    model.dado_alterado.emit(croqui.mapas_gerais.conteudo, "mapas")
    item_pos_mapas = widget.list_widget.item(0)
    assert item_pos_mapas is not item_pos_caminho

    # Reinvocação pública direta deve reconstruir
    widget.configurar_lista_mapas()
    assert widget.list_widget.item(0) is not item_pos_mapas


def test_adicionar_rotas_sequenciais_selecao_independente_e_undo_limpo(qtbot):
    """[TDD] Verifica que rotas sequenciais possuem destaque visual independente e Undo limpo na cena."""
    from PySide6.QtGui import QColor, QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    croqui = croqui_pb2.Croqui()
    croqui.nome = "Pico Teste"
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.nome = "Setor Teste"
    mapa = setor.mapas.add(largura_mapa=1000, altura_mapa=1000)

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = MapasController(model, undo_stack)
    widget = WidgetEditorMapas(mapas_controller=controller, croqui_model=model)
    qtbot.addWidget(widget)

    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    proxy_setor = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
    widget.set_mapa_atual(proxy_mapa)

    # Adiciona rota 1
    controller.adicionar_rota_com_tracado(
        proxy_mapa,
        proxy_setor,
        {"nome": "Rota 1", "tipo": "boulder", "nova": True},
        [(10.0, 50.0), (10.0, 10.0)],
    )
    # Adiciona rota 2
    controller.adicionar_rota_com_tracado(
        proxy_mapa,
        proxy_setor,
        {"nome": "Rota 2", "tipo": "boulder", "nova": True},
        [(50.0, 50.0), (50.0, 10.0)],
    )

    assert len(widget.itens_poi) == 2
    item1 = widget.itens_poi[0]
    item2 = widget.itens_poi[1]

    ref1 = proxy_mapa.referencias[0]
    ref2 = proxy_mapa.referencias[1]

    # Destacar ref1 não deve destacar item2
    widget.destacar_pois_temporariamente(ref1)
    assert item1.pen().color() == QColor(0, 255, 255)
    assert item2.pen().color() != QColor(0, 255, 255)

    # Undo deve remover item2 da cena e de itens_poi
    controller.undo_stack.undo()
    assert len(widget.itens_poi) == 1
    assert 1 not in widget.itens_poi


def test_finalizar_modo_nova_rota_usa_setor_do_mapa_ativo(qtbot):
    """[TDD] Garante que finalizar_modo_nova_rota associe a nova escalada ao setor do mapa ativo."""
    croqui = croqui_pb2.Croqui()
    croqui.nome = "Pico Teste"
    sg1 = croqui.setores_ou_grupos.add()
    setor_ativo = sg1.setor.conteudo
    setor_ativo.nome = "Setor Ativo"
    setor_ativo.mapas.add(largura_mapa=1000, altura_mapa=1000)

    sg2 = croqui.setores_ou_grupos.add()
    setor_estrangeiro = sg2.setor.conteudo
    setor_estrangeiro.nome = "Setor Estrangeiro"

    model = CroquiModel(croqui)
    controller = MapasController(model, QUndoStack())
    widget = WidgetEditorMapas(mapas_controller=controller, croqui_model=model)
    qtbot.addWidget(widget)

    proxy_setor_ativo = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
    proxy_mapa_ativo = proxy_setor_ativo.mapas[0]
    widget.set_mapa_atual(proxy_mapa_ativo, grupo_idx=0, mapa_idx=0, tipo="setor")

    # Inicia modo nova rota com dados contendo setor_obj estrangeiro
    widget.modo_nova_rota = True
    widget.dados_nova_rota_atual = {
        "nome": "Via Estrangeira",
        "tipo": "boulder",
        "nova": True,
        "setor_obj": setor_estrangeiro,
    }
    widget.pontos_nova_rota = [QPointF(10.0, 50.0), QPointF(10.0, 10.0)]

    widget.finalizar_modo_nova_rota()

    assert len(setor_ativo.escaladas) == 1
    assert setor_ativo.escaladas[0].boulder.nome == "Via Estrangeira"
    assert len(setor_estrangeiro.escaladas) == 0


def test_selecao_mapa_escalada_em_setor_com_mapas_proprios_mantem_item_destacado(qtbot):
    """[TDD] Verifica que selecionar o mapa de uma escalada em um setor com mapa próprio
    mantém o destaque no mapa da escalada e não retrocede para o mapa do setor."""
    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.nome = "Setor com Mapa Próprio"

    mapa_setor = sg.setor.conteudo.mapas.add()
    mapa_setor.caminho_imagem_mapa = "imagens/mapa_setor.webp"

    escalada = sg.setor.conteudo.escaladas.add()
    escalada.boulder.nome = "Boulder no Setor"
    mapa_esc = escalada.mapas.add()
    mapa_esc.caminho_imagem_mapa = "imagens/mapa_boulder.webp"

    model = CroquiModel(croqui)
    controller = MapasController(model, QUndoStack())
    widget = WidgetEditorMapas(mapas_controller=controller, croqui_model=model)
    qtbot.addWidget(widget)
    widget.configurar_lista_mapas()

    assert widget.list_widget.count() == 2
    item_escalada = widget.list_widget.item(1)

    widget.list_widget.setCurrentItem(item_escalada)

    assert widget.msg_mapa_proxy.caminho_imagem_mapa == "imagens/mapa_boulder.webp"
    assert widget.list_widget.currentItem() == item_escalada


def test_navegacao_teclado_passa_por_mapas_de_escalada_sem_ciclo(qtbot):
    """[TDD] Simula navegação por teclado (Key_Down) passando do mapa do setor para o mapa
    da escalada e depois para o próximo setor, sem ficar em loop no setor."""
    croqui = croqui_pb2.Croqui()

    sg1 = croqui.setores_ou_grupos.add()
    sg1.setor.conteudo.nome = "Setor 1"
    mapa1 = sg1.setor.conteudo.mapas.add()
    mapa1.caminho_imagem_mapa = "imagens/s1_mapa.webp"
    esc1 = sg1.setor.conteudo.escaladas.add()
    esc1.boulder.nome = "Via S1"
    mapa_esc1 = esc1.mapas.add()
    mapa_esc1.caminho_imagem_mapa = "imagens/s1_via_mapa.webp"

    sg2 = croqui.setores_ou_grupos.add()
    sg2.setor.conteudo.nome = "Setor 2"
    mapa2 = sg2.setor.conteudo.mapas.add()
    mapa2.caminho_imagem_mapa = "imagens/s2_mapa.webp"

    model = CroquiModel(croqui)
    controller = MapasController(model, QUndoStack())
    widget = WidgetEditorMapas(mapas_controller=controller, croqui_model=model)
    qtbot.addWidget(widget)
    widget.configurar_lista_mapas()

    assert widget.list_widget.count() == 3

    widget.list_widget.setCurrentRow(0)
    assert widget.list_widget.currentRow() == 0

    qtbot.keyClick(widget.list_widget, Qt.Key.Key_Down)
    assert widget.list_widget.currentRow() == 1
    assert widget.msg_mapa_proxy.caminho_imagem_mapa == "imagens/s1_via_mapa.webp"

    qtbot.keyClick(widget.list_widget, Qt.Key.Key_Down)
    assert widget.list_widget.currentRow() == 2
    assert widget.msg_mapa_proxy.caminho_imagem_mapa == "imagens/s2_mapa.webp"


def test_selecionar_mapa_invoca_scroll_to_item(qtbot):
    """[TDD] Verifica que selecionar mapa fora da área visível rola a lista até o item selecionado."""
    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    for i in range(30):
        m = sg.setor.conteudo.mapas.add()
        m.caminho_imagem_mapa = f"imagens/mapa_scroll_{i:02d}.webp"

    model = CroquiModel(croqui)
    controller = MapasController(model, QUndoStack())
    widget = WidgetEditorMapas(mapas_controller=controller, croqui_model=model)
    qtbot.addWidget(widget)
    widget.list_widget.setFixedHeight(80)
    widget.show()
    widget.configurar_lista_mapas()

    widget.list_widget.verticalScrollBar().setValue(0)
    sucesso = widget.selecionar_mapa_por_indices(0, 29, tipo="setor")
    assert sucesso is True
    assert widget.list_widget.currentRow() == 29
    assert widget.list_widget.verticalScrollBar().value() > 0


def test_selecionar_mapa_por_indices_todos_tipos_e_fallbacks(qtbot):
    """[TDD] Cobre todas as ramificações e tipos de casamento em selecionar_mapa_por_indices."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QListWidgetItem

    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    itens_dados = [
        ("Item sem dados", None),
        ("Mapa Geral", ("mapa_geral", -1, 0)),
        ("Setor", ("setor", 1, 0)),
        ("Grupo", ("grupo", 2, 0)),
        ("Subsetor", ("subsetor", 2, 0, 0)),
        ("Escalada Setor", ("escalada_setor", 1, 0, 0)),
        ("Escalada Subsetor", ("escalada_subsetor", 2, 0, 0, 0)),
    ]
    for texto, dados in itens_dados:
        item = QListWidgetItem(texto)
        if dados is not None:
            item.setData(Qt.ItemDataRole.UserRole, dados)
        widget.list_widget.addItem(item)

    # 1. Casamento com tipo explícito
    assert widget.selecionar_mapa_por_indices(-1, 0, tipo="mapa_geral") is True
    assert widget.selecionar_mapa_por_indices(1, 0, tipo="setor") is True
    assert widget.selecionar_mapa_por_indices(2, 0, tipo="grupo") is True
    assert widget.selecionar_mapa_por_indices(2, 0, s_idx=0, tipo="subsetor") is True
    assert widget.selecionar_mapa_por_indices(1, 0, e_idx=0, tipo="escalada_setor") is True
    assert (
        widget.selecionar_mapa_por_indices(2, 0, s_idx=0, e_idx=0, tipo="escalada_subsetor") is True
    )

    # 2. Casamento com inferência (tipo is None)
    assert widget.selecionar_mapa_por_indices(2, 0, s_idx=0, e_idx=0) is True
    assert widget.selecionar_mapa_por_indices(1, 0, e_idx=0) is True
    assert widget.selecionar_mapa_por_indices(2, 0, s_idx=0) is True
    assert widget.selecionar_mapa_por_indices(-1, 0) is True
    assert widget.selecionar_mapa_por_indices(1, 0) is True
    assert widget.selecionar_mapa_por_indices(2, 0) is True

    # 3. Item inexistente retorna False
    assert widget.selecionar_mapa_por_indices(99, 99) is False


def test_remover_destaque_pois_restaura_referencia_selecionada(qtbot):
    """[TDD 2.1 e 2.3] Garante que remover_destaque_pois restaura o destaque da referencia_selecionada."""

    from aresta_api.proto.generated import croqui_pb2
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    p1 = mapa.pontos_de_interesse.add()
    p1.uid = "poi_1"
    p1.circulo.x = 50
    p1.circulo.y = 50
    p1.circulo.raio = 10

    p2 = mapa.pontos_de_interesse.add()
    p2.uid = "poi_2"
    p2.circulo.x = 100
    p2.circulo.y = 100
    p2.circulo.raio = 10

    ref1 = mapa.referencias.add()
    ref1.alvo_uid = "Ref 1"
    ref1.pontos_uids.append("poi_1")

    ref2 = mapa.referencias.add()
    ref2.alvo_uid = "Ref 2"
    ref2.pontos_uids.append("poi_2")

    widget.carregar_mapa(mapa)

    item_poi1 = widget.itens_poi[0]
    item_poi2 = widget.itens_poi[1]

    # Simula seleção ativa da Ref 1
    widget.referencia_selecionada = ref1
    widget.destacar_pois_temporariamente(ref1)

    # POI 1 deve estar destacado em ciano (0, 255, 255)
    assert item_poi1.pen().color().name().upper() == "#00FFFF"
    assert item_poi2.pen().color().name().upper() != "#00FFFF"

    # Hover em Ref 2
    widget.destacar_pois_temporariamente(ref2)
    assert item_poi2.pen().color().name().upper() == "#00FFFF"

    # Hover out: deve restaurar o destaque da Ref 1 selecionada
    widget.remover_destaque_pois()
    assert item_poi1.pen().color().name().upper() == "#00FFFF"
    assert item_poi2.pen().color().name().upper() != "#00FFFF"


def test_clique_fundo_mapa_desmarca_referencia_ativa(qtbot):
    """[TDD 2.4] Verifica que clicar em área vazia do visualizador desmarca a referência ativa."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    from aresta_api.proto.generated import croqui_pb2
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    p1 = mapa.pontos_de_interesse.add()
    p1.uid = "poi_1"
    p1.circulo.x = 50
    p1.circulo.y = 50
    p1.circulo.raio = 10

    ref = mapa.referencias.add()
    ref.alvo_uid = "Ref 1"
    ref.pontos_uids.append("poi_1")

    widget.carregar_mapa(mapa)

    # Seleciona a referência no painel
    widget.painel_referencias.selecionar_referencia(0)
    assert widget.painel_referencias.idx_card_selecionado == 0
    assert widget.referencia_selecionada is not None

    # Dispara clique em área vazia do visualizador
    ev = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(20, 20),
        QPointF(20, 20),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    widget.visualizador.mousePressEvent(ev)

    # Referência deve ter sido desmarcada
    assert widget.painel_referencias.idx_card_selecionado is None
    assert widget.referencia_selecionada is None


def test_clique_poi_seleciona_referencia_no_painel_bidirecional(qtbot):
    """[TDD 3.1] Verifica que clicar em um POI no mapa em modo normal seleciona a referência proprietária."""
    from PySide6.QtCore import QEvent, QPointF, Qt

    from aresta_api.proto.generated import croqui_pb2
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    p1 = mapa.pontos_de_interesse.add()
    p1.uid = "poi_1"
    p1.circulo.x = 50
    p1.circulo.y = 50
    p1.circulo.raio = 10

    p2 = mapa.pontos_de_interesse.add()
    p2.uid = "poi_2"
    p2.circulo.x = 100
    p2.circulo.y = 100
    p2.circulo.raio = 10

    ref1 = mapa.referencias.add()
    ref1.alvo_uid = "Ref 1"
    ref1.pontos_uids.append("poi_1")

    ref2 = mapa.referencias.add()
    ref2.alvo_uid = "Ref 2"
    ref2.pontos_uids.append("poi_2")

    widget.carregar_mapa(mapa)

    item_poi2 = widget.itens_poi[1]

    from PySide6.QtWidgets import QGraphicsSceneMouseEvent

    # Simula clique do mouse sobre o POI 2
    ev = QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMousePress)
    ev.setButton(Qt.MouseButton.LeftButton)
    ev.setPos(QPointF(5, 5))
    ev.setScenePos(item_poi2.mapToScene(QPointF(5, 5)))
    item_poi2.mousePressEvent(ev)

    # Deve ter selecionado a referência 1 (índice da ref2) no painel e mantido o destaque
    assert widget.painel_referencias.idx_card_selecionado == 1
    assert widget.referencia_selecionada == ref2
    assert item_poi2.pen().color().name().upper() == "#00FFFF"


def test_tratar_clique_poi_ramificacoes_modos(qtbot):
    """[TDD] Testa as ramificações de modo_linkagem, modo_camera, modo_nova_rota e POI sem referência em tratar_clique_poi."""
    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    ref = mapa.referencias.add()
    ref.pontos_uids.append("outro_poi")

    # 1. Sem mapa válido (msg_mapa_proxy=None em CroquiModel real)
    widget.msg_mapa_proxy = None
    assert widget.tratar_clique_poi("qualquer") is False

    # Carrega o mapa válido real
    widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")

    # 2. Modo linkagem delega para tratar_clique_poi_linkagem e vincula no modelo real
    widget.iniciar_modo_linkagem(0, proxy_mapa.referencias[0])
    assert widget.tratar_clique_poi("poi_1") is True
    assert "poi_1" in mapa.referencias[0].pontos_uids
    widget.parar_modo_linkagem()

    # 3. Modo câmera ativo
    widget.modo_camera = True
    assert widget.tratar_clique_poi("poi_1") is False
    widget.modo_camera = False

    # 4. Modo nova rota ativo
    widget.modo_nova_rota = True
    assert widget.tratar_clique_poi("poi_1") is False
    widget.modo_nova_rota = False

    # 5. POI sem referência correspondente
    widget.painel_referencias.desmarcar_selecao()
    assert widget.tratar_clique_poi("poi_sem_ref") is False
    assert widget.painel_referencias.idx_card_selecionado is None


def test_troca_de_mapa_durante_modo_desenho_cancela_e_nao_lanca_shiboken(qtbot):
    """Verifica se a troca de mapa durante modo_desenho cancela o modo com segurança sem gerar erro Shiboken."""
    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)
    widget._mapa_ativo_valido = lambda: True

    mapa1 = croqui_pb2.Mapa()
    mapa2 = croqui_pb2.Mapa()

    widget.set_mapa_atual(mapa1)
    widget.iniciar_modo_desenho(widget.dados_atuais)
    assert widget.modo_desenho is True
    assert widget.item_desenho_temp is not None

    # Troca de mapa
    widget.set_mapa_atual(mapa2)
    assert widget.modo_desenho is False
    assert widget.item_desenho_temp is None

    # Próximo clique não deve lançar exceção do Shiboken
    widget.adicionar_ponto_desenho(QPointF(10, 10))


def test_recarregamento_cena_durante_modo_nova_rota_e_modo_conversao(qtbot):
    """Verifica se recarregar ou descarregar cena durante nova rota e conversão limpa os modos com segurança."""
    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)
    widget._mapa_ativo_valido = lambda: True

    mapa1 = croqui_pb2.Mapa()
    widget.set_mapa_atual(mapa1)

    # 1. Modo nova rota
    widget.iniciar_modo_nova_rota({"sem_ligacao": True})
    assert widget.modo_nova_rota is True
    assert widget.item_desenho_nova_rota_temp is not None

    # Recarregar mapa cancela modo_nova_rota
    widget.carregar_mapa(mapa1)
    assert widget.modo_nova_rota is False
    assert widget.item_desenho_nova_rota_temp is None
    # Adicionar ponto após recarga não quebra
    widget.adicionar_ponto_nova_rota(QPointF(20, 20))

    # 2. Modo conversão
    widget.modo_conversao = True
    item_sel = QGraphicsRectItem()
    widget.dados_atuais["cena"].addItem(item_sel)
    widget.item_selecao_conversao = item_sel
    cena_anterior = widget.dados_atuais["cena"]
    cena_anterior.item_selecao = item_sel

    widget.descarregar_mapa()
    assert widget.modo_conversao is False


def test_cancelar_modos_seguro_apos_cena_clear(qtbot):
    """Verifica se cancelar_modo_desenho e cancelar_modo_nova_rota não falham mesmo após cena.clear()."""
    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)
    widget._mapa_ativo_valido = lambda: True

    mapa1 = croqui_pb2.Mapa()
    widget.set_mapa_atual(mapa1)

    # Inicia modo desenho e limpa a cena via clear() antes de cancelar
    widget.iniciar_modo_desenho(widget.dados_atuais)
    cena = widget.dados_atuais["cena"]
    cena.clear()

    # O cancelamento não deve lançar RuntimeError: libshiboken: Internal C++ object already deleted
    widget.cancelar_modo_desenho()
    assert widget.modo_desenho is False
    assert widget.item_desenho_temp is None

    # Inicia nova rota e limpa a cena
    widget.iniciar_modo_nova_rota({"sem_ligacao": True})
    cena.clear()

    widget.cancelar_modo_nova_rota()
    assert widget.modo_nova_rota is False
    assert widget.item_desenho_nova_rota_temp is None


def test_cancelar_modos_interativos_camera_linkagem_e_cobertura_defensiva(qtbot):
    """Garante 100% de cobertura nos ramos defensivos de _remover_item_seguro e cancelar_modos_interativos."""

    class _ItemComFalhaNaCena:
        def scene(self):
            raise RuntimeError("Erro simulado")

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    # 1. _remover_item_seguro com None
    widget._remover_item_seguro(None)

    # 2. _remover_item_seguro com exceção
    widget._remover_item_seguro(_ItemComFalhaNaCena())

    # 3. cancelar_modos_interativos com camera e linkagem
    widget.modo_camera = True
    widget.modo_linkagem = True
    widget.cancelar_modos_interativos()
    assert widget.modo_camera is False
    assert widget.modo_linkagem is False

    # 4. adicionar_ponto_desenho e adicionar_ponto_nova_rota desativados
    widget.modo_desenho = False
    widget.adicionar_ponto_desenho(QPointF(0, 0))

    widget.modo_nova_rota = False
    widget.adicionar_ponto_nova_rota(QPointF(0, 0))

    # 5. adicionar_ponto com dados_atuais vazio
    widget.modo_desenho = True
    widget.dados_atuais = None
    widget.adicionar_ponto_desenho(QPointF(0, 0))
    assert widget.modo_desenho is False

    widget.modo_nova_rota = True
    widget.dados_atuais = None
    widget.adicionar_ponto_nova_rota(QPointF(0, 0))
    assert widget.modo_nova_rota is False


def test_iniciar_modo_vinculacao_texto_barra_superior_portugues(qtbot):
    """[TDD 2.1] Verifica se o texto da barra superior está em português brasileiro seguindo o Princípio I."""
    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    ref = mapa.referencias.add()
    ref.alvo_uid = "Grupo Teste"
    widget.set_mapa_atual(ReadOnlyProxy(mapa))

    widget.iniciar_modo_linkagem(0, ref)

    texto_barra = widget.label_modo.text()
    assert "MODO VINCULAÇÃO" in texto_barra
    assert (
        "Clique nos elementos do mapa para vinculá-los ou desvinculá-los desta referência"
        in texto_barra
    )
    assert "Elementos vinculados ficam em Ciano" in texto_barra


def test_toggle_clique_poi_adiciona_e_remove_com_ciano_imediato(qtbot):
    """[TDD 2.1] Verifica que clicar num POI adiciona e clicar novamente remove, alternando o ciano instantaneamente."""
    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    poi = mapa.pontos_de_interesse.add()
    poi.uid = "poi_teste"
    poi.circulo.x = 50
    poi.circulo.y = 50
    poi.circulo.raio = 15
    mapa.referencias.add()

    widget.set_mapa_atual(proxy_mapa)

    widget.iniciar_modo_linkagem(0, proxy_mapa.referencias[0])
    item_visual = widget.itens_poi[0]

    assert item_visual.brush.color() != QColor(0, 255, 255, 150)

    retorno = widget.tratar_clique_poi_linkagem("poi_teste")
    assert retorno is True
    assert item_visual.brush.color() == QColor(0, 255, 255, 150)
    assert "poi_teste" in widget.referencia_linkagem_ativa.pontos_uids
    assert "poi_teste" in mapa.referencias[0].pontos_uids

    retorno_desvincular = widget.tratar_clique_poi_linkagem("poi_teste")
    assert retorno_desvincular is True
    assert item_visual.brush.color() != QColor(0, 255, 255, 150)
    assert "poi_teste" not in widget.referencia_linkagem_ativa.pontos_uids
    assert "poi_teste" not in mapa.referencias[0].pontos_uids


def test_alternar_referencias_limpa_estado_anterior_sem_residuo_no_hover_out(qtbot):
    """[TDD 2.1] Verifica se desativar a vinculação e selecionar nova referência não restaura a anterior no hover out."""
    from PySide6.QtGui import QColor

    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    poi0 = mapa.pontos_de_interesse.add()
    poi0.uid = "p0"
    poi0.circulo.x = 10
    poi0.circulo.y = 10
    poi0.circulo.raio = 10

    poi1 = mapa.pontos_de_interesse.add()
    poi1.uid = "p1"
    poi1.circulo.x = 100
    poi1.circulo.y = 100
    poi1.circulo.raio = 10

    ref0 = mapa.referencias.add()
    ref0.alvo_uid = "Grupo 0"
    ref0.pontos_uids.append("p0")

    ref1 = mapa.referencias.add()
    ref1.alvo_uid = "Grupo 1"
    ref1.pontos_uids.append("p1")

    widget.set_mapa_atual(ReadOnlyProxy(mapa))

    item0 = widget.itens_poi[0]
    item1 = widget.itens_poi[1]

    # Inicia vinculação na ref 0
    widget.iniciar_modo_linkagem(0, ref0)
    assert item0.brush.color() == QColor(0, 255, 255, 150)
    assert item1.brush.color() != QColor(0, 255, 255, 150)

    # Para modo de vinculação
    widget.parar_modo_linkagem()
    assert widget.referencia_linkagem_ativa is None
    assert item0.brush.color() != QColor(0, 255, 255, 150)

    # Agora o usuário seleciona a ref 1
    widget._on_referencia_selecionada(1, ref1)
    assert item1.brush.color() == QColor(0, 255, 255, 150)
    assert item0.brush.color() != QColor(0, 255, 255, 150)

    # Simula hover out (que chamava remover_destaque_pois)
    widget.remover_destaque_pois()

    # O item1 DEVE permanecer destacado em ciano, e o item0 NÃO deve voltar a ser destacado!
    assert item1.brush.color() == QColor(0, 255, 255, 150)
    assert item0.brush.color() != QColor(0, 255, 255, 150)


def test_remover_destaque_pois_com_item_hovered(qtbot):
    """Verifica que remover_destaque_pois aplica a cor de hover quando o item possui is_hovered=True."""
    from PySide6.QtGui import QColor

    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    poi = mapa.pontos_de_interesse.add()
    poi.uid = "p_hover"
    poi.circulo.x = 20
    poi.circulo.y = 20
    poi.circulo.raio = 10

    widget.set_mapa_atual(ReadOnlyProxy(mapa))
    item = widget.itens_poi[0]
    item.is_hovered = True

    widget.remover_destaque_pois()
    assert item.brush.color() == QColor(255, 165, 0, 100)


def test_tratar_clique_poi_linkagem_fora_do_modo_linkagem(qtbot):
    """Verifica que tratar_clique_poi_linkagem retorna False quando modo_linkagem não está ativo."""
    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    mapa = croqui_pb2.Mapa()
    poi = mapa.pontos_de_interesse.add()
    poi.uid = "p0"
    widget.set_mapa_atual(ReadOnlyProxy(mapa))

    widget.modo_linkagem = False
    assert widget.tratar_clique_poi_linkagem("p0") is False


def test_destacar_pois_temporariamente_apos_limpeza_de_cena_com_camera(qtbot):
    """[TDD 1.1] Verifica que destacar POIs com câmera após cena.clear() recria o overlay sem erro Shiboken."""
    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)
    widget._mapa_ativo_valido = lambda: True

    mapa = croqui_pb2.Mapa()
    ref = mapa.referencias.add()
    ref.ajuste_de_camera.zoom = 1.5
    ref.ajuste_de_camera.posicao_horizontal = 50
    ref.ajuste_de_camera.posicao_vertical = 50

    widget.carregar_mapa(mapa)
    widget.destacar_pois_temporariamente(ReadOnlyProxy(ref))

    item_antigo = widget.item_hover_camera_overlay
    assert item_antigo is not None

    # Simula recarga ou limpeza da cena gráfica
    widget.dados_atuais["cena"].clear()

    # O novo destaque não deve lançar RuntimeError do Shiboken
    widget.destacar_pois_temporariamente(ReadOnlyProxy(ref))
    assert widget.item_hover_camera_overlay is not None
    assert widget.item_hover_camera_overlay != item_antigo
    assert widget.item_hover_camera_overlay.scene() == widget.dados_atuais["cena"]


def test_destacar_pois_temporariamente_apos_limpeza_de_cena_sem_camera(qtbot):
    """[TDD 1.1] Verifica que destacar POI sem câmera após cena.clear() esconde/anula overlay sem erro Shiboken."""
    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)
    widget._mapa_ativo_valido = lambda: True

    mapa = croqui_pb2.Mapa()
    ref1 = mapa.referencias.add()
    ref1.ajuste_de_camera.zoom = 1.5
    ref2 = mapa.referencias.add()  # sem câmera

    widget.carregar_mapa(mapa)
    widget.destacar_pois_temporariamente(ReadOnlyProxy(ref1))
    assert widget.item_hover_camera_overlay is not None

    widget.dados_atuais["cena"].clear()

    # Destacar ref2 não deve tentar chamar setVisible(False) no item C++ deletado
    widget.destacar_pois_temporariamente(ReadOnlyProxy(ref2))
    assert (
        widget.item_hover_camera_overlay is None or not widget.item_hover_camera_overlay.isVisible()
    )


def test_iniciar_modo_camera_apos_limpeza_de_cena(qtbot):
    """[TDD 1.2] Verifica que iniciar_modo_camera após cena.clear() recria item_camera_overlay com segurança."""
    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)
    widget._mapa_ativo_valido = lambda: True

    mapa = croqui_pb2.Mapa()
    ref = mapa.referencias.add()
    ref.ajuste_de_camera.zoom = 1.2

    widget.carregar_mapa(mapa)
    widget.iniciar_modo_camera(0, ReadOnlyProxy(ref))
    item_camera_antigo = widget.item_camera_overlay
    assert item_camera_antigo is not None

    widget.dados_atuais["cena"].clear()

    # Iniciar novamente o modo câmera não deve lançar RuntimeError ao chamar setVisible(True)
    widget.iniciar_modo_camera(0, ReadOnlyProxy(ref))
    assert widget.item_camera_overlay is not None
    assert widget.item_camera_overlay != item_camera_antigo
    assert widget.item_camera_overlay.scene() == widget.dados_atuais["cena"]


def test_transicoes_de_cena_limpam_overlays_de_camera(qtbot):
    """[TDD 1.2] Verifica que transições de cena cancelam e anulam overlays de câmera."""
    from aresta_api.proto.generated import croqui_pb2
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)
    widget._mapa_ativo_valido = lambda: True

    mapa1 = croqui_pb2.Mapa()
    ref = mapa1.referencias.add()
    ref.ajuste_de_camera.zoom = 1.5

    widget.carregar_mapa(mapa1)
    widget.destacar_pois_temporariamente(ReadOnlyProxy(ref))
    assert widget.item_hover_camera_overlay is not None

    # 1. cancelar_modos_interativos anula item_hover_camera_overlay e item_camera_overlay
    widget.cancelar_modos_interativos()
    assert widget.item_hover_camera_overlay is None

    # 2. descarregar_mapa anula overlays
    widget.destacar_pois_temporariamente(ReadOnlyProxy(ref))
    widget.descarregar_mapa()
    assert widget.item_hover_camera_overlay is None
    assert widget.item_camera_overlay is None

    # 3. set_mapa_atual limpa overlays da cena anterior
    widget.carregar_mapa(mapa1)
    widget.destacar_pois_temporariamente(ReadOnlyProxy(ref))
    mapa2 = croqui_pb2.Mapa()
    widget.set_mapa_atual(ReadOnlyProxy(mapa2))
    assert widget.item_hover_camera_overlay is None
    assert widget.item_camera_overlay is None


def test_item_grafico_valido_cobertura_defensiva(qtbot):
    """Garante 100% de cobertura nos ramos defensivos de _item_grafico_valido e salvar_ajuste_camera."""
    from PySide6.QtWidgets import QGraphicsScene

    class _ItemComFalhaNaCena:
        def scene(self):
            raise RuntimeError("Erro de ponteiro")

    widget = WidgetEditorMapas()
    qtbot.addWidget(widget)

    # 1. Item None
    assert widget._item_grafico_valido(None) is False

    # 2. Item com cena divergente da esperada
    cena1 = QGraphicsScene()
    cena2 = QGraphicsScene()
    item = QGraphicsRectItem()
    cena1.addItem(item)
    assert widget._item_grafico_valido(item, cena_esperada=cena2) is False
    assert widget._item_grafico_valido(item, cena_esperada=cena1) is True

    # 3. Exceção simulada ao acessar atributos do item
    assert widget._item_grafico_valido(_ItemComFalhaNaCena(), cena_esperada=cena1) is False

    # 4. salvar_ajuste_camera com overlay inválido ou inexistente
    mapa = croqui_pb2.Mapa()
    ref = mapa.referencias.add()
    widget.msg_mapa_proxy = mapa
    widget.referencia_camera_ativa = ref
    widget.camera_ref_idx = 0
    widget.item_camera_overlay = None
    assert widget.salvar_ajuste_camera() is None


def _criar_widget_com_rota_base_para_confluencia(qtbot):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "setor_1"
    setor.nome = "Setor Teste"
    mapa = setor.mapas.add()

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = MapasController(model, undo_stack)

    widget = WidgetEditorMapas(mapas_controller=controller, croqui_model=model)
    qtbot.addWidget(widget)

    proxy_setor = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo
    proxy_mapa = proxy_setor.mapas[0]

    controller.adicionar_rota_com_tracado(
        proxy_mapa,
        proxy_setor,
        {"nome": "Via Base", "tipo": "boulder", "grau": "V2", "nova": True},
        [(100.0, 500.0), (100.0, 300.0), (100.0, 100.0)],
    )

    widget.sg_idx = 0
    widget.mapa_idx = 0
    widget.set_mapa_atual(proxy_mapa)
    return widget, croqui, mapa, undo_stack


def test_confluencia_guarda_primeiro_clique_adiciona_ponto_sem_popover(qtbot):
    """[TDD] Clicar em nó existente como 1º ponto da rota apenas adiciona o ponto inicial sem abrir popover."""
    from PySide6.QtCore import QPointF

    widget, _croqui, _mapa, _undo = _criar_widget_com_rota_base_para_confluencia(qtbot)
    widget.iniciar_modo_nova_rota({"nome": "Rota 2", "tipo": "boulder", "nova": True})

    # 1º clique em cima do nó inicial (100, 500) ou intermediário (100, 300)
    widget.adicionar_ponto_nova_rota(QPointF(100.0, 300.0))

    assert widget.popover_confluencia_ativo is None
    assert len(widget.pontos_nova_rota) == 1
    assert widget.modo_nova_rota is True


def test_confluencia_clique_intermediario_abre_popover_e_exibe_ghost_preview(qtbot):
    """[TDD] A partir do 2º ponto, clique com snap intermediário abre popover com Ghost Preview e confirma confluência."""
    from PySide6.QtCore import QPointF, Qt

    widget, _croqui, mapa, _undo = _criar_widget_com_rota_base_para_confluencia(qtbot)
    widget.iniciar_modo_nova_rota({"nome": "Rota 2", "tipo": "boulder", "nova": True})

    # 1º ponto livre
    widget.adicionar_ponto_nova_rota(QPointF(20.0, 500.0))
    assert len(widget.pontos_nova_rota) == 1

    # 2º ponto em snap no nó intermediário (100, 300) da Via Base
    widget.adicionar_ponto_nova_rota(QPointF(100.0, 300.0))

    popover = widget.popover_confluencia_ativo
    assert popover is not None
    assert popover.isVisible()
    # Ghost preview aceso imediatamente pela pré-seleção da 1ª opção
    assert widget.item_ghost_preview_temp is not None
    assert widget.item_ghost_preview_temp.isVisible()

    # Seta para baixo foca "Apenas adicionar ponto..." e remove o Ghost Preview
    qtbot.keyClick(popover, Qt.Key.Key_Down)
    assert widget.item_ghost_preview_temp is None

    # Seta para cima volta para a 1ª opção e recria o Ghost Preview
    qtbot.keyClick(popover, Qt.Key.Key_Up)
    assert widget.item_ghost_preview_temp is not None

    # Pressionar Enter confirma a confluência, fecha o popover e encerra modo_nova_rota
    qtbot.keyClick(popover, Qt.Key.Key_Return)
    assert widget.popover_confluencia_ativo is None
    assert widget.item_ghost_preview_temp is None
    assert widget.modo_nova_rota is False
    assert len(mapa.pontos_de_interesse) == 3
    assert len(mapa.referencias) == 2


def test_confluencia_opcoes_apenas_adicionar_ponto_e_cancelamento_esc(qtbot):
    """[TDD] Esc no popover cancela o último clique sem adicionar ponto; opção 2 adiciona ponto e segue desenhando."""
    from PySide6.QtCore import QPointF, Qt

    widget, _croqui, _mapa, _undo = _criar_widget_com_rota_base_para_confluencia(qtbot)
    widget.iniciar_modo_nova_rota({"nome": "Rota 2", "tipo": "boulder", "nova": True})
    widget.adicionar_ponto_nova_rota(QPointF(20.0, 500.0))

    # Clica no nó intermediário -> abre popover -> pressiona Esc
    widget.adicionar_ponto_nova_rota(QPointF(100.0, 300.0))
    assert widget.popover_confluencia_ativo is not None
    qtbot.keyClick(widget.popover_confluencia_ativo, Qt.Key.Key_Escape)

    assert widget.popover_confluencia_ativo is None
    assert widget.item_ghost_preview_temp is None
    assert len(widget.pontos_nova_rota) == 1
    assert widget.modo_nova_rota is True

    # Clica novamente no nó intermediário -> escolhe [2] Apenas adicionar ponto e continuar desenhando
    widget.adicionar_ponto_nova_rota(QPointF(100.0, 300.0))
    assert widget.popover_confluencia_ativo is not None
    qtbot.keyClick(widget.popover_confluencia_ativo, Qt.Key.Key_2)

    assert widget.popover_confluencia_ativo is None
    assert widget.item_ghost_preview_temp is None
    assert len(widget.pontos_nova_rota) == 2
    assert widget.modo_nova_rota is True


def test_confluencia_direta_no_topo_final_sem_popover(qtbot):
    """[TDD] Clicar diretamente no nó de topo final real encerra a rota no mesmo topo sem abrir popover."""
    from PySide6.QtCore import QPointF

    from aresta_api.proto.generated import croqui_pb2

    widget, _croqui, mapa, _undo = _criar_widget_com_rota_base_para_confluencia(qtbot)
    widget.iniciar_modo_nova_rota({"nome": "Rota 2", "tipo": "boulder", "nova": True})
    widget.adicionar_ponto_nova_rota(QPointF(20.0, 500.0))

    # Clica diretamente no topo final (100, 100) da Via Base
    widget.adicionar_ponto_nova_rota(QPointF(100.0, 100.0))

    assert widget.popover_confluencia_ativo is None
    assert widget.modo_nova_rota is False
    assert len(mapa.pontos_de_interesse) == 2
    # Sem desambiguação automática: nós finais preservam tipo original sem receber FIM_TOP 'A'
    for poi in mapa.pontos_de_interesse:
        no_fim = poi.linha.conteudo.nos[-1]
        assert no_fim.tipo == croqui_pb2.NoTrajeto.TipoNo.PASSAGEM
        assert no_fim.rotulo == ""


def test_poi_escala_fonte_automaticamente_ao_criar_e_redimensionar(qtbot):
    """[TDD] Retângulo, círculo e quadrado escalam e centralizam texto_visivel automaticamente ao redimensionar."""
    from types import SimpleNamespace

    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtWidgets import QGraphicsScene

    from editor.core.geometrias_poi import calcular_tamanho_fonte_poi
    from editor.views.widget_editor_mapas import (
        ItemBoundingCirculo,
        ItemBoundingQuadrado,
        ItemBoundingRetangulo,
    )

    cena = QGraphicsScene()

    # 1. Retângulo
    ret_dict = {
        "uid": "r1",
        "texto_visivel": "132",
        "retangulo": {"x": 100, "y": 100, "comprimento": 20, "largura": 14},
    }
    item_ret = ItemBoundingRetangulo(ret_dict, lambda _x: None)
    cena.addItem(item_ret)
    tam_inicial_ret = item_ret.item_texto.font().pointSize()
    assert tam_inicial_ret == calcular_tamanho_fonte_poi(ret_dict)

    ev_press = SimpleNamespace(
        modifiers=lambda: Qt.KeyboardModifier.ControlModifier,
        scenePos=lambda: QPointF(110.0, 107.0),
        accept=lambda: None,
    )
    item_ret.mousePressEvent(ev_press)
    ev_move = SimpleNamespace(
        scenePos=lambda: QPointF(130.0, 125.0),
        accept=lambda: None,
    )
    item_ret.mouseMoveEvent(ev_move)
    assert item_ret.item_texto.font().pointSize() > tam_inicial_ret

    # 2. Quadrado
    quad_dict = {
        "uid": "q1",
        "texto_visivel": "88",
        "quadrado": {"x": 200, "y": 200, "lado": 16},
    }
    item_quad = ItemBoundingQuadrado(quad_dict, lambda _x: None)
    cena.addItem(item_quad)
    tam_inicial_quad = item_quad.item_texto.font().pointSize()
    assert tam_inicial_quad == calcular_tamanho_fonte_poi(quad_dict)

    ev_press_q = SimpleNamespace(
        modifiers=lambda: Qt.KeyboardModifier.ControlModifier,
        scenePos=lambda: QPointF(208.0, 208.0),
        accept=lambda: None,
    )
    item_quad.mousePressEvent(ev_press_q)
    ev_move_q = SimpleNamespace(
        scenePos=lambda: QPointF(225.0, 225.0),
        accept=lambda: None,
    )
    item_quad.mouseMoveEvent(ev_move_q)
    assert item_quad.item_texto.font().pointSize() > tam_inicial_quad
    centro_quad = item_quad.rect().center()
    rect_txt_q = item_quad.item_texto.boundingRect()
    assert abs(item_quad.item_texto.pos().x() - (centro_quad.x() - rect_txt_q.width() / 2)) < 1.0

    # 3. Círculo
    circ_dict = {
        "uid": "c1",
        "texto_visivel": "99",
        "circulo": {"x": 300, "y": 300, "raio": 8},
    }
    item_circ = ItemBoundingCirculo(circ_dict, lambda _x: None)
    cena.addItem(item_circ)
    tam_inicial_circ = item_circ.item_texto.font().pointSize()
    assert tam_inicial_circ == calcular_tamanho_fonte_poi(circ_dict)

    ev_press_c = SimpleNamespace(
        modifiers=lambda: Qt.KeyboardModifier.ControlModifier,
        pos=lambda: QPointF(8.0, 0.0),
        accept=lambda: None,
    )
    item_circ.mousePressEvent(ev_press_c)
    ev_move_c = SimpleNamespace(
        pos=lambda: QPointF(24.0, 0.0),
        accept=lambda: None,
    )
    item_circ.mouseMoveEvent(ev_move_c)
    assert item_circ.item_texto.font().pointSize() > tam_inicial_circ


def test_poi_definir_e_restaurar_tamanho_fonte_manual_com_undo_redo(qtbot):
    """[TDD] Definir tamanho_fonte manual em POI aplica valor fixo, persiste no Protobuf e suporta Undo/Redo."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_mapas import DialogoEdicaoPOI, WidgetEditorMapas

    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "setor_1"
    mapa = setor.mapas.add()
    poi = mapa.pontos_de_interesse.add()
    poi.uid = "poi_132"
    poi.rotulo = "132"
    poi.texto_visivel = "132"
    poi.retangulo.x = 100
    poi.retangulo.y = 100
    poi.retangulo.comprimento = 40
    poi.retangulo.largura = 30

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = MapasController(model, undo_stack)

    widget = WidgetEditorMapas(mapas_controller=controller, croqui_model=model)
    qtbot.addWidget(widget)
    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    widget.set_mapa_atual(proxy_mapa)

    item = widget.itens_poi[0]
    tam_auto = item.item_texto.font().pointSize()
    assert tam_auto == 20
    assert mapa.pontos_de_interesse[0].tamanho_fonte == 0

    # Define tamanho manual 28pt
    item.definir_tamanho_fonte(28)
    assert mapa.pontos_de_interesse[0].tamanho_fonte == 28
    item = widget.itens_poi[0]
    assert item.item_texto.font().pointSize() == 28

    # Restaura para automático (0)
    item.definir_tamanho_fonte(0)
    assert mapa.pontos_de_interesse[0].tamanho_fonte == 0
    item = widget.itens_poi[0]
    assert item.item_texto.font().pointSize() == tam_auto

    # Undo volta para 28pt
    undo_stack.undo()
    assert mapa.pontos_de_interesse[0].tamanho_fonte == 28
    assert widget.itens_poi[0].item_texto.font().pointSize() == 28

    # Redo volta para automático (0)
    undo_stack.redo()
    assert mapa.pontos_de_interesse[0].tamanho_fonte == 0
    assert widget.itens_poi[0].item_texto.font().pointSize() == tam_auto

    # Verifica também DialogoEdicaoPOI
    dlg = DialogoEdicaoPOI("poi_132", "132", "", "132", tamanho_fonte_atual=18)
    qtbot.addWidget(dlg)
    assert dlg.obter_tamanho_fonte() == 18
    dlg.input_tamanho_fonte.setValue(0)
    assert dlg.obter_tamanho_fonte() == 0


def test_poi_preenchido_contraste_texto_highlight_e_preservacao_cor(qtbot):
    """[TDD] POI preenchido renderiza alpha=255, ajusta contraste do texto, destaca em Ciano na referência e preserva cor após remover_destaque_pois."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "setor_1"
    esc = setor.escaladas.add()
    esc.uid = "esc_132"
    esc.via_esportiva.nome = "Via 132"
    mapa = setor.mapas.add()

    # Caixa 132 + bolinha preta opaca sem texto vinculadas à mesma referência
    poi_box = mapa.pontos_de_interesse.add()
    poi_box.uid = "poi_box_132"
    poi_box.rotulo = "132"
    poi_box.texto_visivel = "132"
    poi_box.cor = "#808080"
    poi_box.retangulo.x = 100
    poi_box.retangulo.y = 100
    poi_box.retangulo.comprimento = 30
    poi_box.retangulo.largura = 20

    poi_dot = mapa.pontos_de_interesse.add()
    poi_dot.uid = "poi_dot_132"
    poi_dot.cor = "#000000"
    poi_dot.preenchido = True
    poi_dot.circulo.x = 125
    poi_dot.circulo.y = 85
    poi_dot.circulo.raio = 8

    ref = mapa.referencias.add()
    ref.alvo_uid = "esc_132"
    ref.pontos_uids.extend(["poi_box_132", "poi_dot_132"])

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = MapasController(model, undo_stack)

    widget = WidgetEditorMapas(mapas_controller=controller, croqui_model=model)
    qtbot.addWidget(widget)
    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    widget.set_mapa_atual(proxy_mapa)

    item_box = widget.itens_poi[0]
    item_dot = widget.itens_poi[1]

    # 1. Bolinha opaca tem alpha=255 e cor #000000; caixa translúcida tem alpha=60 e cor #808080
    assert item_dot.brush().color().alpha() == 255
    assert item_dot.brush().color().name().upper() == "#000000"
    assert item_box.brush().color().alpha() == 60
    assert item_box.brush().color().name().upper() == "#808080"

    # 2. Se adicionar texto na bolinha opaca preta, o texto fica branco (#FFFFFF) por contraste
    item_dot.pt_dict["texto_visivel"] = "132"
    item_dot.carregar_de_dict(item_dot.pt_dict)
    assert item_dot.item_texto.defaultTextColor().name().upper() == "#FFFFFF"

    # 3. Highlight da referência destaca tanto a caixa quanto a bolinha opaca em Ciano
    widget.destacar_pois_temporariamente(proxy_mapa.referencias[0])
    brush_dot_destaque = item_dot.brush() if callable(item_dot.brush) else item_dot.brush
    assert brush_dot_destaque.color().red() == 0
    assert brush_dot_destaque.color().green() == 255
    assert brush_dot_destaque.color().blue() == 255
    assert brush_dot_destaque.color().alpha() >= 200

    # 4. Remover destaque restaura a cor e opacidade reais (#000000 alpha=255 e #808080 alpha=60), não verde!
    widget.remover_destaque_pois(force=True)
    brush_dot_restaurado = item_dot.brush() if callable(item_dot.brush) else item_dot.brush
    brush_box_restaurado = item_box.brush() if callable(item_box.brush) else item_box.brush
    assert brush_dot_restaurado.color().name().upper() == "#000000"
    assert brush_dot_restaurado.color().alpha() == 255
    assert brush_box_restaurado.color().name().upper() == "#808080"
    assert brush_box_restaurado.color().alpha() == 60
    assert item_box.pen().color().name().upper() == "#808080"

    # 5. Alternar preenchido na caixa via método (com Undo/Redo)
    item_box.alternar_preenchido()
    assert mapa.pontos_de_interesse[0].preenchido is True
    b_box_apos = (
        widget.itens_poi[0].brush()
        if callable(widget.itens_poi[0].brush)
        else widget.itens_poi[0].brush
    )
    assert b_box_apos.color().alpha() == 255
    undo_stack.undo()
    assert mapa.pontos_de_interesse[0].preenchido is False
    b_box_undo = (
        widget.itens_poi[0].brush()
        if callable(widget.itens_poi[0].brush)
        else widget.itens_poi[0].brush
    )
    assert b_box_undo.color().alpha() == 60


def test_alca_no_trajeto_redimensionar_ctrl_drag_e_escala_todos_os_marcadores(qtbot):
    """[TDD] AlcaNoTrajeto suporta Ctrl+arraste com Undo/Redo e escala todos os tipos de marcadores proporcionalmente ao no.raio."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QImage, QPainter, QUndoStack
    from PySide6.QtWidgets import QStyleOptionGraphicsItem

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_mapas import ItemTrajetoLinha, WidgetEditorMapas

    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "setor_1"
    mapa = setor.mapas.add()

    poi_linha = mapa.pontos_de_interesse.add()
    poi_linha.uid = "via_1"
    poi_linha.cor = "#FFD600"
    poi_linha.linha.espessura = 3
    no0 = poi_linha.linha.conteudo.nos.add()
    no0.x = 100
    no0.y = 200
    no0.tipo = 1
    no0.rotulo = "1"
    no1 = poi_linha.linha.conteudo.nos.add()
    no1.x = 100
    no1.y = 150
    no1.tipo = 3
    no2 = poi_linha.linha.conteudo.nos.add()
    no2.x = 100
    no2.y = 100
    no2.tipo = 4

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = MapasController(model, undo_stack)

    widget = WidgetEditorMapas(mapas_controller=controller, croqui_model=model)
    qtbot.addWidget(widget)
    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    widget.set_mapa_atual(proxy_mapa)

    item_linha = widget.itens_poi[0]
    assert isinstance(item_linha, ItemTrajetoLinha)
    alca_circulo = item_linha.alcas[0]
    alca_grampo = item_linha.alcas[1]
    alca_parada = item_linha.alcas[2]

    # Tamanhos padrão sem raio customizado
    assert alca_circulo.obter_raio() == 19
    assert alca_grampo.obter_raio() == 8
    assert alca_grampo.rect().width() == 16
    assert alca_parada.rect().width() == 24

    # Simula Ctrl + arraste na alça do grampo (tipo 3) para dobrar o raio (8 -> 16)
    class EventoMouseFalso:
        def __init__(self, scene_pos: QPointF, modifiers=Qt.KeyboardModifier.ControlModifier):
            self._scene_pos = scene_pos
            self._modifiers = modifiers
            self.aceito = False

        def button(self):
            return Qt.MouseButton.LeftButton

        def modifiers(self):
            return self._modifiers

        def scenePos(self):
            return self._scene_pos

        def pos(self):
            return QPointF(0, 0)

        def accept(self):
            self.aceito = True

    ev_press = EventoMouseFalso(QPointF(100, 150))
    alca_grampo.mousePressEvent(ev_press)
    assert getattr(alca_grampo, "redimensionando_no", False) is True

    ev_move = EventoMouseFalso(QPointF(108, 150))
    alca_grampo.mouseMoveEvent(ev_move)
    assert alca_grampo.obter_raio() == 16
    assert alca_grampo.rect().width() == 32
    assert alca_grampo.pos() == QPointF(100, 150)  # Não moveu a posição do nó!

    ev_release = EventoMouseFalso(QPointF(108, 150))
    alca_grampo.mouseReleaseEvent(ev_release)
    assert getattr(alca_grampo, "redimensionando_no", False) is False
    assert mapa.pontos_de_interesse[0].linha.conteudo.nos[1].raio == 16

    # Undo reverte para raio 0 (padrão 8px)
    undo_stack.undo()
    assert mapa.pontos_de_interesse[0].linha.conteudo.nos[1].raio == 0
    assert widget.itens_poi[0].alcas[1].rect().width() == 16

    # Redo reaplica raio 16 (largura 32px)
    undo_stack.redo()
    assert mapa.pontos_de_interesse[0].linha.conteudo.nos[1].raio == 16
    assert widget.itens_poi[0].alcas[1].rect().width() == 32

    # Verifica que outros tipos de marcadores escalam e renderizam sem erros quando no.raio é definido
    for tipo_teste in (3, 4, 5, 6, 7, 8, 9, 10, 12):
        alca_teste = widget.itens_poi[0].alcas[2]
        alca_teste.no_dict["tipo"] = tipo_teste
        alca_teste.no_dict["raio"] = 20
        alca_teste.atualizar_estilo()
        assert alca_teste.rect().width() >= 40
        img = QImage(80, 80, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        painter = QPainter(img)
        painter.translate(40, 40)
        alca_teste.paint(painter, QStyleOptionGraphicsItem(), None)
        painter.end()


def test_sliders_bulk_nos_linha_espessura_linha_e_quadrado_undo_redo(qtbot):
    """[TDD] Sliders bulk de Nós de Linha, Espessura Linhas e Quadrados redimensionam em tempo real, resetam ao soltar e gravam CmdMacro atômico."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "setor_1"
    mapa = setor.mapas.add()

    poi_linha = mapa.pontos_de_interesse.add()
    poi_linha.uid = "via_1"
    poi_linha.cor = "#FFD600"
    poi_linha.linha.espessura = 4
    no0 = poi_linha.linha.conteudo.nos.add()
    no0.x = 50
    no0.y = 100
    no0.tipo = 1
    no0.raio = 20
    no1 = poi_linha.linha.conteudo.nos.add()
    no1.x = 50
    no1.y = 50
    no1.tipo = 3
    no1.raio = 8

    poi_quad = mapa.pontos_de_interesse.add()
    poi_quad.uid = "quad_1"
    poi_quad.texto_visivel = "Q1"
    poi_quad.quadrado.x = 120
    poi_quad.quadrado.y = 120
    poi_quad.quadrado.lado = 20

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = MapasController(model, undo_stack)

    widget = WidgetEditorMapas(mapas_controller=controller, croqui_model=model)
    qtbot.addWidget(widget)
    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    widget.set_mapa_atual(proxy_mapa)

    # 1. Slider de Nós de Linha (+50%)
    widget.ao_pressionar_slider_bulk("nos_linha")
    widget.slider_nos_linha.setValue(50)
    assert widget.label_nos_linha.text() == "+50%"
    assert widget.itens_poi[0].alcas[0].obter_raio() == 30
    assert widget.itens_poi[0].alcas[1].obter_raio() == 12
    widget.ao_soltar_slider_bulk("nos_linha")
    assert widget.slider_nos_linha.value() == 0
    assert widget.label_nos_linha.text() == "0%"
    assert mapa.pontos_de_interesse[0].linha.conteudo.nos[0].raio == 30
    assert mapa.pontos_de_interesse[0].linha.conteudo.nos[1].raio == 12

    undo_stack.undo()
    assert mapa.pontos_de_interesse[0].linha.conteudo.nos[0].raio == 20
    assert mapa.pontos_de_interesse[0].linha.conteudo.nos[1].raio == 8

    # 2. Slider de Espessura de Linhas (+50% sobre 4 -> 6)
    widget.ao_pressionar_slider_bulk("espessura_linha")
    widget.slider_espessura_linha.setValue(50)
    assert widget.label_espessura_linha.text() == "+50%"
    assert widget.itens_poi[0].pen().width() == 6
    widget.ao_soltar_slider_bulk("espessura_linha")
    assert widget.slider_espessura_linha.value() == 0
    assert widget.label_espessura_linha.text() == "0%"
    assert mapa.pontos_de_interesse[0].linha.espessura == 6

    undo_stack.undo()
    assert mapa.pontos_de_interesse[0].linha.espessura == 4

    # 3. Slider de Quadrados (+50% sobre 20 -> 30) preserva a mesma instância ItemBoundingQuadrado
    instancia_quad_antes = widget.itens_poi[1]
    widget.ao_pressionar_slider_bulk("quadrado")
    widget.slider_quad.setValue(50)
    assert widget.label_quad.text() == "+50%"
    widget.ao_soltar_slider_bulk("quadrado")
    assert widget.slider_quad.value() == 0
    assert widget.label_quad.text() == "0%"
    assert mapa.pontos_de_interesse[1].quadrado.lado == 30
    assert widget.itens_poi[1] is instancia_quad_antes


def test_criacao_rapida_ponto_opaco_autovinculacao_duplicar_e_memoria_estilo(qtbot):
    """[TDD] Criar Ponto Opaco na posição clicada, auto-vincular à Referencia selecionada, duplicar elemento com offset (+15,+15) e lembrar estilo na sessão."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "setor_1"
    esc = setor.escaladas.add()
    esc.uid = "esc_132"
    esc.via_esportiva.nome = "Via 132"
    mapa = setor.mapas.add()

    ref = mapa.referencias.add()
    ref.alvo_uid = "esc_132"

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = MapasController(model, undo_stack)

    widget = WidgetEditorMapas(mapas_controller=controller, croqui_model=model)
    qtbot.addWidget(widget)
    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    widget.set_mapa_atual(proxy_mapa)

    # 1. Seleciona a referência no painel (ou via callback de seleção)
    widget._on_referencia_selecionada(0, proxy_mapa.referencias[0])

    # 2. Define memória de estilo customizada e adiciona Ponto Opaco em (250, 300)
    widget._ultimo_estilo_poi["cor"] = "#FF1744"
    widget.adicionar_ponto_opaco_em(QPointF(250, 300))

    assert len(mapa.pontos_de_interesse) == 1
    poi_criado = mapa.pontos_de_interesse[0]
    assert poi_criado.preenchido is True
    assert poi_criado.cor == "#FF1744"
    assert poi_criado.circulo.x == 250
    assert poi_criado.circulo.y == 300
    assert poi_criado.rotulo == ""
    assert poi_criado.texto_visivel == ""
    # Foi auto-vinculado à referência selecionada!
    assert poi_criado.uid in mapa.referencias[0].pontos_uids

    # 3. Duplicar o elemento cria novo POI deslocado em (+15, +15) e também vinculado à referência ativa
    item_original = widget.itens_poi[0]
    item_original.duplicar_elemento()
    assert len(mapa.pontos_de_interesse) == 2
    poi_dup = mapa.pontos_de_interesse[1]
    assert poi_dup.uid != poi_criado.uid
    assert poi_dup.preenchido is True
    assert poi_dup.cor == "#FF1744"
    assert poi_dup.circulo.x == 265
    assert poi_dup.circulo.y == 315
    assert poi_dup.uid in mapa.referencias[0].pontos_uids

    # 4. Undo desfaz a duplicação e o vínculo atomicamente
    undo_stack.undo()
    assert len(mapa.pontos_de_interesse) == 1
    assert len(mapa.referencias[0].pontos_uids) == 1

    # 5. Undo desfaz a criação do ponto opaco e o vínculo atomicamente
    undo_stack.undo()
    assert len(mapa.pontos_de_interesse) == 0
    assert len(mapa.referencias[0].pontos_uids) == 0

    # 6. Menu de contexto no fundo vazio da cena dispara criação na coordenada clicada
    cena = widget.visualizador.scene()

    def escolher_ponto_opaco(menu, _pos=None):
        return next((a for a in menu.actions() if "Adicionar Ponto Opaco Aqui" in a.text()), None)

    cena.definir_executor_menu(escolher_ponto_opaco)
    cena.contextMenuEvent(
        _criar_evento_contexto_cena(scene_pos=QPointF(180, 220), screen_pos=QPoint(180, 220))
    )
    assert len(mapa.pontos_de_interesse) == 1
    assert mapa.pontos_de_interesse[0].circulo.x == 180
    assert mapa.pontos_de_interesse[0].circulo.y == 220
    assert mapa.pontos_de_interesse[0].preenchido is True


def test_snap_magnetico_em_pois_discretos_e_suspensao_com_alt(qapp, tmp_path):
    """
    Valida que arrastar um POI discreto (circulo) para perto de outro POI ou nó de linha
    atrai magneticamente as coordenadas (x, y) registrando no histórico, e que segurar Alt
    suspende temporariamente o snap magnético.
    """
    from PIL import Image
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_mapas import (
        ItemBoundingCirculo,
        WidgetEditorMapas,
        registrar_movimento_final,
    )

    pasta_img = tmp_path / "imagens"
    pasta_img.mkdir()
    Image.new("RGB", (400, 300), (80, 80, 80)).save(pasta_img / "parede.webp", "WEBP")

    croqui = Croqui(uid="crq_snap_poi01", nome="Croqui Snap POI")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "set_snap_poi01"
    setor.nome = "Setor Snap"
    mapa = setor.mapas.add(
        caminho_imagem_mapa="imagens/parede.webp", largura_mapa=400, altura_mapa=300
    )

    poi_alvo = mapa.pontos_de_interesse.add(uid="poi_alvo_00001", rotulo="1")
    poi_alvo.linha.conteudo.nos.add(x=150, y=150)
    poi_alvo.linha.conteudo.nos.add(x=250, y=150)

    poi_movel = mapa.pontos_de_interesse.add(uid="poi_movel_0002", rotulo="2")
    poi_movel.circulo.x = 50
    poi_movel.circulo.y = 50
    poi_movel.circulo.raio = 12

    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)
    mapas_controller = MapasController(model, undo_stack)

    widget = WidgetEditorMapas(
        mapas_controller,
        croqui_model=model,
        croqui_controller=controller,
    )
    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    widget.set_mapa_atual(proxy_mapa)

    cena = widget.visualizador.scene()
    item_circ = next(
        it
        for it in cena.items()
        if isinstance(it, ItemBoundingCirculo) and it.obter_uid() == "poi_movel_0002"
    )

    # 1. Simula arraste sem Alt até (156, 145) -> dentro do raio de 15px do nó (150, 150)
    item_circ._estado_inicial = dict(item_circ.obter_dict_atualizado())
    item_circ._arrastando_mouse = True
    item_circ._alt_suspenso = False
    item_circ.setPos(156, 145)
    assert (item_circ.x(), item_circ.y()) == (150.0, 150.0)
    assert widget.item_mira_snap is not None and widget.item_mira_snap.isVisible()

    item_circ._arrastando_mouse = False
    widget.ocultar_mira_snap()
    registrar_movimento_final(item_circ, item_circ._estado_inicial)
    assert (mapa.pontos_de_interesse[1].circulo.x, mapa.pontos_de_interesse[1].circulo.y) == (
        150,
        150,
    )

    # Undo reverte o movimento
    undo_stack.undo()
    assert (mapa.pontos_de_interesse[1].circulo.x, mapa.pontos_de_interesse[1].circulo.y) == (
        50,
        50,
    )

    # 2. Simula arraste segurando Alt -> posiciona livremente em (156, 145) sem snap
    item_circ = next(
        it
        for it in cena.items()
        if isinstance(it, ItemBoundingCirculo) and it.obter_uid() == "poi_movel_0002"
    )
    item_circ._arrastando_mouse = True
    item_circ._alt_suspenso = True
    item_circ.setPos(156, 145)
    assert (item_circ.x(), item_circ.y()) == (156.0, 145.0)
    item_circ._arrastando_mouse = False


def _criar_widget_editor_com_linha_real(qtbot, nos_config: list[dict], cor_linha: str = "#FFD600"):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    croqui = croqui_pb2.Croqui(uid="crq_nos_teste1")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "set_nos_teste1"
    mapa = setor.mapas.add(largura_mapa=500, altura_mapa=500)

    poi = mapa.pontos_de_interesse.add(uid="lin_nos_teste1", cor=cor_linha)
    poi.linha.espessura = 3
    for cfg in nos_config:
        n = poi.linha.conteudo.nos.add(x=cfg["x"], y=cfg["y"], tipo=cfg.get("tipo", 0))
        if cfg.get("rotulo"):
            n.rotulo = cfg["rotulo"]
        if cfg.get("raio"):
            n.raio = cfg["raio"]
        if cfg.get("tamanho_fonte"):
            n.tamanho_fonte = cfg["tamanho_fonte"]
        if cfg.get("cor"):
            n.cor = cfg["cor"]

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    ctrl = MapasController(model, undo_stack)
    widget = WidgetEditorMapas(mapas_controller=ctrl, croqui_model=model)
    qtbot.addWidget(widget)
    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    widget.set_mapa_atual(proxy_mapa)
    return widget, mapa, undo_stack


def test_alterar_circulo_identificador_para_invisivel_limpa_metadados_e_usa_raio_4px(qtbot):
    """Mudar de Círculo Identificador para Invisível (PASSAGEM) limpa raio/rotulo/fonte/cor e encolhe para 4px."""
    from aresta_api.proto.generated import croqui_pb2

    widget, mapa, undo_stack = _criar_widget_editor_com_linha_real(
        qtbot,
        [
            {
                "x": 100,
                "y": 300,
                "tipo": croqui_pb2.NoTrajeto.TipoNo.CIRCULO_IDENTIFICADOR,
                "rotulo": "9",
                "raio": 28,
                "tamanho_fonte": 22,
                "cor": "#00E5FF",
            },
            {"x": 100, "y": 100, "tipo": croqui_pb2.NoTrajeto.TipoNo.TOP_PARADA},
        ],
    )

    item = widget.itens_poi[0]
    assert item.alcas[0].obter_raio() == 28
    assert item.alcas[0].rect().width() == 56

    item.alterar_tipo_no(0, croqui_pb2.NoTrajeto.TipoNo.PASSAGEM)

    no_pb = mapa.pontos_de_interesse[0].linha.conteudo.nos[0]
    assert no_pb.tipo == croqui_pb2.NoTrajeto.TipoNo.PASSAGEM
    assert no_pb.raio == 0
    assert no_pb.rotulo == ""
    assert no_pb.tamanho_fonte == 0
    assert not no_pb.HasField("cor")

    alca_atual = widget.itens_poi[0].alcas[0]
    assert alca_atual.obter_raio() == 4
    assert alca_atual.rect().width() == 8

    # Mesmo se existir raio residual no dicionário, PASSAGEM sempre usa raio fixo 4px
    alca_atual.no_dict["raio"] = 30
    assert alca_atual.obter_raio() == 4

    # Undo restaura o círculo original completo
    undo_stack.undo()
    no_restaurado = mapa.pontos_de_interesse[0].linha.conteudo.nos[0]
    assert no_restaurado.tipo == croqui_pb2.NoTrajeto.TipoNo.CIRCULO_IDENTIFICADOR
    assert no_restaurado.raio == 28
    assert no_restaurado.rotulo == "9"
    assert no_restaurado.cor == "#00E5FF"


def test_alterar_tipo_entre_familias_reseta_raio_e_nao_preenche_rotulo_com_uid(qtbot):
    """Trocar entre famílias de marcadores reseta raio incompatível e não grava UID técnico como rótulo."""
    from aresta_api.proto.generated import croqui_pb2

    widget, mapa, _undo = _criar_widget_editor_com_linha_real(
        qtbot,
        [
            {
                "x": 100,
                "y": 300,
                "tipo": croqui_pb2.NoTrajeto.TipoNo.CIRCULO_IDENTIFICADOR,
                "rotulo": "4",
                "raio": 26,
            },
            {"x": 100, "y": 100, "tipo": croqui_pb2.NoTrajeto.TipoNo.PASSAGEM},
        ],
    )

    # Círculo (raio 26) -> TOP_PARADA (família símbolo): deve resetar raio para padrão do símbolo (8px)
    widget.itens_poi[0].alterar_tipo_no(0, croqui_pb2.NoTrajeto.TipoNo.TOP_PARADA)
    assert mapa.pontos_de_interesse[0].linha.conteudo.nos[0].raio == 0
    assert widget.itens_poi[0].alcas[0].obter_raio() == 8

    # PASSAGEM -> CIRCULO_IDENTIFICADOR: não deve colocar o UID técnico no rótulo
    widget.itens_poi[0].alterar_tipo_no(1, croqui_pb2.NoTrajeto.TipoNo.CIRCULO_IDENTIFICADOR)
    assert mapa.pontos_de_interesse[0].linha.conteudo.nos[1].rotulo == ""


def test_slider_bulk_nos_linha_e_ctrl_drag_ignoram_nos_passagem(qtbot):
    """Slider em lote Nós de Linha e Ctrl+arrastar não modificam nem gravam raio em nós PASSAGEM."""
    from PySide6.QtCore import QPointF, Qt

    from aresta_api.proto.generated import croqui_pb2

    widget, mapa, _undo = _criar_widget_editor_com_linha_real(
        qtbot,
        [
            {
                "x": 100,
                "y": 300,
                "tipo": croqui_pb2.NoTrajeto.TipoNo.CIRCULO_IDENTIFICADOR,
                "raio": 20,
            },
            {"x": 100, "y": 200, "tipo": croqui_pb2.NoTrajeto.TipoNo.PASSAGEM},
            {"x": 100, "y": 100, "tipo": croqui_pb2.NoTrajeto.TipoNo.TOP_PARADA, "raio": 8},
        ],
    )

    widget.ao_pressionar_slider_bulk("nos_linha")
    widget.slider_nos_linha.setValue(50)
    widget.ao_soltar_slider_bulk("nos_linha")

    nos = mapa.pontos_de_interesse[0].linha.conteudo.nos
    assert nos[0].raio == 30
    assert nos[1].raio == 0  # PASSAGEM permanece intacto
    assert nos[2].raio == 12

    # Ctrl + arrastar sobre nó PASSAGEM não inicia redimensionamento (usa evento Qt real)
    from PySide6.QtWidgets import QGraphicsSceneMouseEvent

    ev_ctrl = QGraphicsSceneMouseEvent(QGraphicsSceneMouseEvent.Type.GraphicsSceneMousePress)
    ev_ctrl.setButton(Qt.MouseButton.LeftButton)
    ev_ctrl.setModifiers(Qt.KeyboardModifier.ControlModifier)
    ev_ctrl.setScenePos(QPointF(100, 200))

    alca_passagem = widget.itens_poi[0].alcas[1]
    alca_passagem.mousePressEvent(ev_ctrl)
    assert alca_passagem.redimensionando_no is False


def test_menu_contexto_e_tecla_delete_no_remove_no_ou_deleta_linha_inteira(qtbot):
    """Com >2 nós remove o nó; com <=2 nós oferece e executa Deletar Linha Inteira com Undo/Redo."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QKeyEvent

    from aresta_api.proto.generated import croqui_pb2

    widget, mapa, undo_stack = _criar_widget_editor_com_linha_real(
        qtbot,
        [
            {"x": 100, "y": 300, "tipo": croqui_pb2.NoTrajeto.TipoNo.CIRCULO_IDENTIFICADOR},
            {"x": 100, "y": 200, "tipo": croqui_pb2.NoTrajeto.TipoNo.PASSAGEM},
            {"x": 100, "y": 100, "tipo": croqui_pb2.NoTrajeto.TipoNo.TOP_PARADA},
        ],
    )

    def _capturar_acoes_menu(alca):
        textos: list[str] = []

        def _exec_captura(menu, _pos):
            textos.extend([a.text() for a in menu.actions() if a.text()])
            return None

        alca.definir_executor_menu(_exec_captura)
        try:
            alca.contextMenuEvent(_criar_evento_contexto_cena(screen_pos=QPoint(50, 50)))
        finally:
            alca.definir_executor_menu(None)
        return textos

    # 3 nós: menu oferece "Remover este Nó" (e não "Deletar Linha Inteira")
    acoes_3 = _capturar_acoes_menu(widget.itens_poi[0].alcas[1])
    assert "Remover este Nó" in acoes_3
    assert "Deletar Linha Inteira" not in acoes_3

    # Seleciona nó intermediário e pressiona Delete -> remove o nó (fica com 2 nós)
    widget.itens_poi[0].alcas[1].setSelected(True)
    ev_del = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Delete, Qt.KeyboardModifier.NoModifier)
    widget.visualizador.keyPressEvent(ev_del)
    assert len(mapa.pontos_de_interesse) == 1
    assert len(mapa.pontos_de_interesse[0].linha.conteudo.nos) == 2

    # 2 nós: menu oferece "Deletar Linha Inteira" (e não "Remover este Nó")
    acoes_2 = _capturar_acoes_menu(widget.itens_poi[0].alcas[0])
    assert "Deletar Linha Inteira" in acoes_2
    assert "Remover este Nó" not in acoes_2

    # Aciona Deleção via tecla Delete com nó selecionado -> deleta a linha inteira
    widget.itens_poi[0].alcas[0].setSelected(True)
    widget.visualizador.keyPressEvent(ev_del)
    assert len(mapa.pontos_de_interesse) == 0

    # Undo restaura a linha inteira com 2 nós
    undo_stack.undo()
    assert len(mapa.pontos_de_interesse) == 1
    assert len(mapa.pontos_de_interesse[0].linha.conteudo.nos) == 2

    # Aciona diretamente a ação "Deletar Linha Inteira" do menu de contexto
    alca_menu = widget.itens_poi[0].alcas[0]

    def _disparar_deletar_linha(menu, _pos):
        for acao in menu.actions():
            if acao.text() == "Deletar Linha Inteira":
                acao.trigger()
                return acao
        return None

    alca_menu.definir_executor_menu(_disparar_deletar_linha)
    try:
        alca_menu.contextMenuEvent(_criar_evento_contexto_cena(screen_pos=QPoint(50, 50)))
    finally:
        alca_menu.definir_executor_menu(None)
    assert len(mapa.pontos_de_interesse) == 0
    undo_stack.undo()
    assert len(mapa.pontos_de_interesse) == 1


def test_cor_individual_no_heranca_linha_sem_fallback_e_padroes_crux_circulo(qtbot):
    """Valida resolução estrita no.cor -> linha.cor, renderização de TOP_PARADA/CRUX/Círculo e menu Mudar Cor com Undo/Redo."""
    widget, mapa, undo_stack = _criar_widget_editor_com_linha_real(
        qtbot,
        [
            {
                "x": 100,
                "y": 300,
                "tipo": croqui_pb2.NoTrajeto.TipoNo.CIRCULO_IDENTIFICADOR,
                "rotulo": "7",
            },
            {"x": 100, "y": 200, "tipo": croqui_pb2.NoTrajeto.TipoNo.CRUX},
            {"x": 100, "y": 100, "tipo": croqui_pb2.NoTrajeto.TipoNo.TOP_PARADA},
        ],
        cor_linha="#00E5FF",
    )

    alca_circ = widget.itens_poi[0].alcas[0]
    alca_crux = widget.itens_poi[0].alcas[1]
    alca_top = widget.itens_poi[0].alcas[2]

    # Sem cor individual: herda estritamente linha.cor (#00E5FF) sem cair para #FFD600
    assert alca_top.obter_cor_no() == ""
    assert alca_top.obter_cor_efetiva() == QColor("#00E5FF")

    def _pintar_alca(alca) -> QImage:
        return _pintar_item_em_imagem(alca, tamanho=60)

    # TOP_PARADA [XX] herda a cor ciano da linha (#00E5FF) em vez do dourado fixo (#FFD700)
    img_top_herdado = _pintar_alca(alca_top)
    assert _contem_cor_aproximada(img_top_herdado, QColor("#00E5FF"))
    assert not _contem_cor_aproximada(img_top_herdado, QColor(255, 215, 0))

    # CRUX sem cor própria mantém vermelho padrão (#FF1744)
    assert _contem_cor_aproximada(_pintar_alca(alca_crux), QColor("#FF1744"))

    # Círculo identificador sem cor própria mantém fundo preto (#1A1A1A)
    assert _contem_cor_aproximada(_pintar_alca(alca_circ), QColor("#1A1A1A"))

    # Menu de contexto do nó visível possui submenu "Mudar Cor" com "Cor da Linha (Padrão)"
    submenus_titulos: list[str] = []
    acoes_cor: list[str] = []

    def _capturar_submenu_cor(menu, _pos):
        for acao in menu.actions():
            sub = acao.menu()
            if sub is not None:
                submenus_titulos.append(acao.text())
                acoes_cor.extend([a.text() for a in sub.actions() if a.text()])
        return None

    alca_top.definir_executor_menu(_capturar_submenu_cor)
    try:
        alca_top.contextMenuEvent(_criar_evento_contexto_cena(screen_pos=QPoint(50, 50)))
    finally:
        alca_top.definir_executor_menu(None)

    assert "Mudar Cor" in submenus_titulos
    assert any("Cor da Linha (Padrão)" in t for t in acoes_cor)

    # Define cor individual no TOP_PARADA via item_pai.definir_cor_no -> persiste no proto sem mudar linha.cor
    widget.itens_poi[0].definir_cor_no(2, "#D500F9")
    assert mapa.pontos_de_interesse[0].cor == "#00E5FF"
    assert mapa.pontos_de_interesse[0].linha.conteudo.nos[2].cor == "#D500F9"
    assert _contem_cor_aproximada(_pintar_alca(widget.itens_poi[0].alcas[2]), QColor("#D500F9"))

    # Define cor customizada no CRUX e no Círculo Identificador -> sobrescreve padrão
    widget.itens_poi[0].definir_cor_no(1, "#00E676")
    assert _contem_cor_aproximada(_pintar_alca(widget.itens_poi[0].alcas[1]), QColor("#00E676"))
    widget.itens_poi[0].definir_cor_no(0, "#FF6D00")
    assert _contem_cor_aproximada(_pintar_alca(widget.itens_poi[0].alcas[0]), QColor("#FF6D00"))

    def _disparar_cor_menu_alca(alca, texto_alvo: str) -> None:
        def _exec(menu, _pos):
            for acao in menu.actions():
                sub = acao.menu()
                if sub is not None and "Mudar Cor" in acao.text():
                    for a in sub.actions():
                        if texto_alvo in a.text():
                            a.trigger()
                            return a
            return None

        alca.definir_executor_menu(_exec)
        try:
            alca.contextMenuEvent(_criar_evento_contexto_cena(screen_pos=QPoint(50, 50)))
        finally:
            alca.definir_executor_menu(None)

    # Define verde e depois restaura TOP_PARADA para "Cor da Linha (Padrão)" via menu real
    _disparar_cor_menu_alca(widget.itens_poi[0].alcas[2], "Verde")
    assert mapa.pontos_de_interesse[0].linha.conteudo.nos[2].cor == "#00E676"
    _disparar_cor_menu_alca(widget.itens_poi[0].alcas[2], "Cor da Linha (Padrão)")
    assert not mapa.pontos_de_interesse[0].linha.conteudo.nos[2].HasField("cor")
    assert widget.itens_poi[0].alcas[2].obter_cor_efetiva() == QColor("#00E5FF")

    # Cor personalizada via diálogo de sistema fake acionada pelo menu real
    with usar_dialogos_sistema_fake() as provedor:
        provedor.enfileirar_cor(QColor("#FF1744"))
        _disparar_cor_menu_alca(widget.itens_poi[0].alcas[2], "Personalizada")
    assert mapa.pontos_de_interesse[0].linha.conteudo.nos[2].cor == "#FF1744"

    # Undo restaura sem cor (e segundo undo restaura "#00E676")
    undo_stack.undo()
    assert not mapa.pontos_de_interesse[0].linha.conteudo.nos[2].HasField("cor")
    undo_stack.undo()
    assert mapa.pontos_de_interesse[0].linha.conteudo.nos[2].cor == "#00E676"
    assert widget.itens_poi[0].alcas[2].obter_cor_efetiva() == QColor("#00E676")


def test_cena_desenho_vincula_parent_ao_widget_editor_e_descarta_cena_anterior(
    qtbot, tmp_path
) -> None:
    """
    Garante que CenaDesenho recebe WidgetEditorMapas como parent QObject (evitando
    cenas órfãs em ciclo de GC) e que trocar de mapa descarta a cena anterior.
    """
    import shiboken6
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtGui import QUndoStack

    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel

    croqui = croqui_pb2.Croqui(nome="Teste Cena")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.nome = "Setor 1"
    m1 = setor.mapas.add(caminho_imagem_mapa="m1.webp", largura_mapa=400)
    m2 = setor.mapas.add(caminho_imagem_mapa="m2.webp", largura_mapa=400)
    (tmp_path / "m1.webp").write_bytes(b"\x00")
    (tmp_path / "m2.webp").write_bytes(b"\x00")

    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    stack = QUndoStack()
    ctrl = MapasController(model, stack)
    ctrl.set_caminho_db(tmp_path)

    widget = WidgetEditorMapas(croqui_model=model, mapas_controller=ctrl)
    qtbot.addWidget(widget)

    widget.set_mapa_atual(m1, grupo_idx=0, mapa_idx=0, tipo="setor")
    cena1 = widget.dados_atuais["cena"]
    assert cena1.parent() is widget

    widget.set_mapa_atual(m2, grupo_idx=0, mapa_idx=1, tipo="setor")
    cena2 = widget.dados_atuais["cena"]
    assert cena2 is not cena1
    assert cena2.parent() is widget

    QCoreApplication.sendPostedEvents(None, int(QEvent.Type.DeferredDelete))
    QApplication.processEvents()
    assert not shiboken6.isValid(cena1)

    widget_direto = WidgetEditorMapas(croqui_model=model, mapas_controller=ctrl)
    qtbot.addWidget(widget_direto)
    widget_direto.carregar_mapa(m1)
    assert widget_direto.dados_atuais["cena"].parent() is widget_direto


def test_adicionar_poi_circulo_retangulo_poligono_e_alternar_conversao_fluxo_real(qtbot):
    """Exercita criação real de círculo, retângulo e polígono via diálogo, desfazer parcial e conversão em massa."""

    def _preencher_dialogo_poi(dialogo: QDialog) -> int:
        dialogo.input_label.setText("Setor Sul")
        dialogo.input_texto_visivel.setText("S1")
        dialogo.input_tamanho_fonte.setValue(14)
        dialogo.chk_preenchido.setChecked(True)
        btn_azul = next(b for b in dialogo.findChildren(QPushButton) if "#00E5FF" in b.toolTip())
        btn_azul.click()
        return int(QDialog.DialogCode.Accepted)

    widget, _model, _ctrl, undo_stack, _croqui, _setor, mapa, proxy_mapa = (
        _criar_contexto_editor_real(qtbot, executor_dialogo=_preencher_dialogo_poi)
    )
    widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")

    # 1. Adiciona círculo em posição específica
    widget.adicionar_poi("circulo", pos_cena=QPointF(120, 140))
    assert len(mapa.pontos_de_interesse) == 1
    assert mapa.pontos_de_interesse[0].HasField("circulo")
    assert mapa.pontos_de_interesse[0].circulo.x == 120
    assert mapa.pontos_de_interesse[0].preenchido is True
    assert mapa.pontos_de_interesse[0].tamanho_fonte == 14

    # 2. Adiciona retângulo no centro da visão atual
    widget.adicionar_poi("retangulo")
    assert len(mapa.pontos_de_interesse) == 2
    assert mapa.pontos_de_interesse[1].HasField("retangulo")

    # 3. Inicia desenho de polígono, adiciona 4 pontos, desfaz 1 e fecha no primeiro ponto
    widget.adicionar_poi("poligono")
    assert widget.modo_desenho is True
    widget.adicionar_ponto_desenho(QPointF(10, 10))
    widget.adicionar_ponto_desenho(QPointF(80, 10))
    widget.adicionar_ponto_desenho(QPointF(80, 80))
    widget.adicionar_ponto_desenho(QPointF(40, 90))
    widget.desfazer_ponto_desenho()
    assert len(widget.pontos_desenho) == 3
    # Clique próximo ao ponto inicial (10, 10) fecha e persiste o polígono
    widget.adicionar_ponto_desenho(QPointF(12, 12))
    assert widget.modo_desenho is False
    assert len(mapa.pontos_de_interesse) == 3
    assert mapa.pontos_de_interesse[2].HasField("poligono")
    assert len(mapa.pontos_de_interesse[2].poligono.coordenadas) == 6

    # 4. Alternar modo conversão duas vezes converte todos os retângulos em círculos
    widget.alternar_modo_conversao()
    assert widget.modo_conversao is True
    widget.alternar_modo_conversao()
    assert widget.modo_conversao is False
    assert mapa.pontos_de_interesse[1].HasField("circulo")
    assert undo_stack.count() >= 4


def test_menu_contexto_poi_e_linha_preenchimento_fonte_duplicar_editar_e_deletar(qtbot):
    """Exercita ações reais do menu de contexto de POI (preenchido, fonte, duplicar) e de Linha (editar, deletar)."""
    widget, _model, _ctrl, _stack, _croqui, _setor, mapa, proxy_mapa = _criar_contexto_editor_real(
        qtbot
    )
    poi_ret = mapa.pontos_de_interesse.add(uid="ret_ctx", rotulo="R1", texto_visivel="R1")
    poi_ret.retangulo.x = 50
    poi_ret.retangulo.y = 50
    poi_ret.retangulo.comprimento = 40
    poi_ret.retangulo.largura = 30

    poi_lin = mapa.pontos_de_interesse.add(uid="lin_ctx", rotulo="L1", cor="#FF6D00")
    poi_lin.linha.espessura = 3
    poi_lin.linha.conteudo.nos.add(x=10, y=10, tipo=1)
    poi_lin.linha.conteudo.nos.add(x=90, y=90, tipo=5)

    widget.set_mapa_atual(proxy_mapa, grupo_idx=0, mapa_idx=0, tipo="setor")
    item_ret = widget.itens_poi[0]
    item_lin = widget.itens_poi[1]

    # 1. Alternar preenchimento pelo menu de contexto do retângulo
    widget.definir_executor_menu(
        lambda menu, _pos: next((a for a in menu.actions() if "Preenchimento" in a.text()), None)
    )
    item_ret.contextMenuEvent(_criar_evento_contexto_cena(pos=QPointF(60, 60)))
    assert mapa.pontos_de_interesse[0].preenchido is True

    # 2. Alterar tamanho da fonte pelo menu de contexto usando dialogos_sistema_fake
    widget.definir_executor_menu(
        lambda menu, _pos: next((a for a in menu.actions() if "Tamanho da Fonte" in a.text()), None)
    )
    with usar_dialogos_sistema_fake() as provedor:
        provedor.enfileirar_inteiro(22, True)
        widget.itens_poi[0].contextMenuEvent(_criar_evento_contexto_cena(pos=QPointF(60, 60)))
    assert mapa.pontos_de_interesse[0].tamanho_fonte == 22

    # 3. Duplicar elemento pelo menu de contexto
    widget.definir_executor_menu(
        lambda menu, _pos: next(
            (a for a in menu.actions() if "Duplicar Elemento" in a.text()), None
        )
    )
    widget.itens_poi[0].contextMenuEvent(_criar_evento_contexto_cena(pos=QPointF(60, 60)))
    assert len(mapa.pontos_de_interesse) == 3

    # 4. Renomear / Editar linha pelo menu de contexto (com espessura e texto visível)
    def _editar_linha(dialogo: QDialog) -> int:
        dialogo.input_id.setText("lin_ctx_editada")
        dialogo.input_label.setText("Linha Editada")
        dialogo.input_texto_visivel.setText("V1")
        if dialogo.input_espessura is not None:
            dialogo.input_espessura.setValue(6)
        return int(QDialog.DialogCode.Accepted)

    widget.definir_executor_menu(
        lambda menu, _pos: next(
            (a for a in menu.actions() if "Renomear / Editar" in a.text()), None
        )
    )
    widget.definir_executor_dialogo(_editar_linha)
    item_lin.contextMenuEvent(
        _criar_evento_contexto_cena(pos=QPointF(50, 50), screen_pos=QPoint(100, 100))
    )
    assert mapa.pontos_de_interesse[1].uid == "lin_ctx_editada"
    assert mapa.pontos_de_interesse[1].linha.espessura == 6
    assert mapa.pontos_de_interesse[1].texto_visivel == "V1"

    # 5. Deletar linha pelo menu de contexto
    widget.definir_executor_menu(
        lambda menu, _pos: next((a for a in menu.actions() if "Deletar Linha" in a.text()), None)
    )
    widget.itens_poi[1].contextMenuEvent(
        _criar_evento_contexto_cena(pos=QPointF(50, 50), screen_pos=QPoint(100, 100))
    )
    assert len(mapa.pontos_de_interesse) == 2
