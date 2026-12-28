# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais de widget para CanvasGeograficoNavegacao (splines ao vivo, decluttering e menus)."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QContextMenuEvent, QKeyEvent, QUndoStack, QWheelEvent
from PySide6.QtWidgets import QGraphicsPathItem, QMenu

from aresta_api.proto.generated import croqui_pb2
from editor.controllers.navegacao_controller import NavegacaoController
from editor.core.provedor_tiles_satelite_fake import ProvedorTilesSateliteFake
from editor.models.croqui_model import CroquiModel
from editor.views.canvas_geografico_navegacao import (
    CanvasGeograficoNavegacao,
    ModoFerramentaNavegacao,
)


def _criar_ambiente_canvas(
    qtbot: Any,
) -> tuple[CroquiModel, QUndoStack, NavegacaoController, CanvasGeograficoNavegacao]:
    croqui = croqui_pb2.Croqui(id="br_mg_canvas", nome="Croqui Canvas", uid="croquiCanvas001")
    croqui.localizacao.latitude = -200800000
    croqui.localizacao.longitude = -443200000
    sg1 = croqui.setores_ou_grupos.add()
    sg1.setor.conteudo.uid = "setorCanvas0001"
    sg1.setor.conteudo.nome = "Setor Central"
    sg2 = croqui.setores_ou_grupos.add()
    sg2.setor.conteudo.uid = "setorMicos00002"
    sg2.setor.conteudo.nome = "Setor Micos"

    model = CroquiModel(croqui)
    stack = QUndoStack()
    ctrl = NavegacaoController(model, stack)
    canvas = CanvasGeograficoNavegacao(ctrl)
    canvas.resize(700, 520)
    qtbot.addWidget(canvas)
    canvas.show()
    return model, stack, ctrl, canvas


def test_projecao_hierarquia_camadas_e_alcas_intermediarias_ocultas_em_repouso(
    qtbot: Any,
) -> None:
    _, _, ctrl, canvas = _criar_ambiente_canvas(qtbot)
    pt_cena = canvas.e7_para_cena(-200805000, -443205000)
    lat_volta, lon_volta = canvas.cena_para_e7(pt_cena)
    assert abs(lat_volta - (-200805000)) <= 2
    assert abs(lon_volta - (-443205000)) <= 2
    assert canvas.obter_caminho_trecho_em_cena(99).isEmpty()

    base = croqui_pb2.BaseContextoVetorial(versao=1)
    base.envelope.min_latitude_e7 = -200820000
    base.envelope.min_longitude_e7 = -443220000
    base.envelope.max_latitude_e7 = -200780000
    base.envelope.max_longitude_e7 = -443180000
    for cat_pol in (
        croqui_pb2.CategoriaFeicaoOsm.MATA_VEGETACAO,
        croqui_pb2.CategoriaFeicaoOsm.AGUA,
        croqui_pb2.CategoriaFeicaoOsm.ROCHA_FALECIA,
    ):
        base.poligonos.add(
            categoria=cat_pol,
            lat_inicial_e7=-200800000,
            lon_inicial_e7=-443200000,
            deltas_lat_lon_e7=[1000, 0, 0, 1000, -1000, 0, 0, -1000],
        )
    for idx_lin, cat_lin in enumerate(
        (
            croqui_pb2.CategoriaFeicaoOsm.HIDROGRAFIA,
            croqui_pb2.CategoriaFeicaoOsm.VIA_PAVIMENTADA,
            croqui_pb2.CategoriaFeicaoOsm.VIA_TERRA,
            croqui_pb2.CategoriaFeicaoOsm.CAMINHO_TRILHA,
            croqui_pb2.CategoriaFeicaoOsm.ROCHA_FALECIA,
        )
    ):
        base.feicoes_lineares.add(
            categoria=cat_lin,
            nome=f"Via {idx_lin}" if idx_lin < 2 else "",
            lat_inicial_e7=-200800000 - idx_lin * 150,
            lon_inicial_e7=-443200000 - idx_lin * 150,
            deltas_lat_lon_e7=[1200, 1200],
        )
    base.curvas_nivel.add(
        cota_metros=1200,
        mestra=True,
        lat_inicial_e7=-200801000,
        lon_inicial_e7=-443201000,
        deltas_lat_lon_e7=[800, 800],
    )
    base.curvas_nivel.add(
        cota_metros=1210,
        mestra=False,
        lat_inicial_e7=-200802000,
        lon_inicial_e7=-443202000,
        deltas_lat_lon_e7=[800, 800],
    )

    # Trecho com 3 pontos renderizado como Spline Catmull-Rom: nó intermediário oculto em repouso!
    ctrl.adicionar_trecho(
        [(-200800000, -443200000), (-200802000, -443201000), (-200804000, -443204000)],
        modalidade=croqui_pb2.ModalidadeTrecho.RAPEL,
    )
    ctrl.adicionar_trecho(
        [(-200804000, -443204000), (-200805000, -443205000)],
        modalidade=croqui_pb2.ModalidadeTrecho.TREPA_PEDRA_CABO,
    )
    ctrl.adicionar_trecho(
        [(-200805000, -443205000), (-200806000, -443206000)],
        modalidade=croqui_pb2.ModalidadeTrecho.TRILHA_INGREME,
    )
    ctrl.aplicar_base_vetorial_sincronizada(base)

    # Em repouso, alça intermediária (0, 1) está invisível; ao selecionar trecho 0, fica visível!
    assert canvas.alca_vertice_visivel(0, 1) is False
    canvas.selecionar_trechos([0])
    assert canvas.alca_vertice_visivel(0, 1) is True
    canvas.limpar_selecao()
    assert canvas.alca_vertice_visivel(0, 1) is False

    # Hierarquia OSM acima das curvas de nível
    caminhos_base = [
        it
        for it in canvas.scene().items()
        if isinstance(it, QGraphicsPathItem) and -34.0 <= it.zValue() <= -18.0
    ]
    itens_curva = [it for it in caminhos_base if it.data(0) == "curva_nivel"]
    itens_osm_lin = [it for it in caminhos_base if it.data(0) == "feicao_osm_linear"]
    assert max(it.zValue() for it in itens_curva) < min(it.zValue() for it in itens_osm_lin)

    ref = croqui_pb2.MapaNavegacao()
    tr_ref = ref.trechos.add(nome="Existente")
    tr_ref.pontos.add(latitude=-200800000, longitude=-443200000)
    tr_ref.pontos.add(latitude=-200798000, longitude=-443198000)
    canvas.definir_mapa_referencia_esmaecido(ref)

    sat_fake = ProvedorTilesSateliteFake()
    canvas.definir_provedor_satelite(sat_fake)
    canvas.definir_provedor_satelite(sat_fake)
    canvas.definir_visibilidade_camadas(osm=True, curvas=True, satelite=True)
    canvas.reconstruir_cena()
    canvas.enquadrar_tudo()

    # Snap sobre feição linear OSM durante modo de desenho + reconstruir_cena com rascunho ativo
    canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.DESENHAR_TRILHA)
    pos_ancora_v = canvas.mapFromScene(canvas.e7_para_cena(-200800000, -443200000))
    qtbot.mouseMove(canvas.viewport(), pos=pos_ancora_v)
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=pos_ancora_v)
    canvas.reconstruir_cena()
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.RightButton, pos=pos_ancora_v)
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.RightButton, pos=QPoint(20, 20))
    assert canvas.finalizar_desenho_trilha() is False
    canvas.definir_visibilidade_camadas(osm=False, curvas=False, satelite=False)

    # Croqui sem localização mas com trilha (com satélite ativo sem base_vetorial), croqui vazio e roda/pan
    croqui_sem_loc = croqui_pb2.Croqui(id="sem_loc", nome="Sem Loc", uid="croquiSemLoc001")
    tr_p = croqui_sem_loc.mapa_navegacao.conteudo.trechos.add(nome="T")
    tr_p.pontos.add(latitude=-200900000, longitude=-443300000)
    tr_p.pontos.add(latitude=-200901000, longitude=-443301000)
    croqui_sem_loc.mapa_navegacao.conteudo.estacionamentos.add(
        nome="E",
        localizacao=croqui_pb2.Coordenada(latitude=-200900000, longitude=-443300000),
    )
    croqui_sem_loc.mapa_navegacao.conteudo.destinos.add(
        alvo_uid="u",
        localizacao=croqui_pb2.Coordenada(latitude=-200900500, longitude=-443300500),
    )
    croqui_sem_loc.mapa_navegacao.conteudo.marcos.add(
        titulo="M",
        localizacao=croqui_pb2.Coordenada(latitude=-200900800, longitude=-443300800),
    )
    c2 = CanvasGeograficoNavegacao(NavegacaoController(CroquiModel(croqui_sem_loc), QUndoStack()))
    qtbot.addWidget(c2)
    c2.definir_provedor_satelite(sat_fake)
    c2.definir_visibilidade_camadas(satelite=True)
    c2.enquadrar_tudo()
    ctrl3 = NavegacaoController(CroquiModel(croqui_pb2.Croqui(id="vazio")), QUndoStack())
    c3 = CanvasGeograficoNavegacao(ctrl3)
    qtbot.addWidget(c3)
    assert ctrl3.listar_entidades_catalogo() == []

    ev_roda = QWheelEvent(
        QPointF(100.0, 100.0),
        QPointF(100.0, 100.0),
        QPoint(0, 0),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    canvas.wheelEvent(ev_roda)
    qtbot.mousePress(canvas.viewport(), Qt.MouseButton.MiddleButton, pos=QPoint(100, 100))
    qtbot.mouseMove(canvas.viewport(), pos=QPoint(120, 110))
    qtbot.mouseRelease(canvas.viewport(), Qt.MouseButton.MiddleButton, pos=QPoint(120, 110))


def test_spline_elastica_arraste_ao_vivo_60fps_e_pan_fundo(qtbot: Any) -> None:
    _, stack, ctrl, canvas = _criar_ambiente_canvas(qtbot)
    canvas.centralizar_em_e7(-200800000, -443200000)

    # 1. Desenha trilha em spline elástica: botão direito desfaz último ponto, duplo-clique conclui!
    canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.DESENHAR_TRILHA)
    p1_v = canvas.mapFromScene(canvas.e7_para_cena(-200800000, -443200000))
    p2_v = canvas.mapFromScene(canvas.e7_para_cena(-200801000, -443201000))
    p3_extra = canvas.mapFromScene(canvas.e7_para_cena(-200802000, -443200500))
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=p1_v)
    qtbot.mouseMove(canvas.viewport(), pos=p2_v)
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=p2_v)
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=p3_extra)
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.RightButton, pos=p3_extra)
    canvas.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, p3_extra, p3_extra))
    qtbot.mouseDClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=p2_v)
    assert len(ctrl.obter_mapa_navegacao().trechos) == 1
    assert len(ctrl.obter_mapa_navegacao().trechos[0].pontos) == 2

    # Divide na tesoura gerando bifurcação e adiciona nó intermediário no trecho 0
    canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.DIVIDIR_TESOURA)
    meio_c = canvas.e7_para_cena(-200800500, -443200500)
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=canvas.mapFromScene(meio_c))
    assert len(ctrl.obter_mapa_navegacao().trechos) == 2
    ctrl.inserir_vertice_trecho(0, 0, (-200800250, -443200250))

    canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.ADICIONAR_ESTACIONAMENTO)
    qtbot.mouseMove(canvas.viewport(), pos=p1_v)
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=p1_v)
    assert canvas.marcador_selecionado == ("estacionamento", 0)

    canvas.preparar_adicao_destino("setorCanvas0001")
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=p1_v)
    canvas.preparar_adicao_destino("setorCanvas0001")
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=p2_v)
    assert canvas.marcador_selecionado == ("destino", 0)

    canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.ADICIONAR_MARCO)
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=canvas.mapFromScene(meio_c))
    assert canvas.marcador_selecionado == ("marco", 0)

    # 2. ARRASTE AO VIVO (60fps) de bifurcação e de nó intermediário:
    # durante mouseMove (ANTES do mouseRelease!), a spline JÁ deforma na cena sem disparar Undo!
    canvas.limpar_selecao()
    mapa_antes = ctrl.obter_mapa_navegacao()
    pos_bif_v = canvas.mapFromScene(
        canvas.e7_para_cena(
            mapa_antes.trechos[0].pontos[-1].latitude,
            mapa_antes.trechos[0].pontos[-1].longitude,
        )
    )
    caminho_antes_drag = canvas.obter_caminho_trecho_em_cena(0)
    undo_antes_drag = stack.count()

    pos_meio_drag = pos_bif_v + QPoint(35, -25)
    qtbot.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=pos_bif_v)
    qtbot.mouseMove(canvas.viewport(), pos=pos_meio_drag)
    assert canvas.obter_caminho_trecho_em_cena(0) != caminho_antes_drag
    assert stack.count() == undo_antes_drag
    qtbot.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, pos=pos_meio_drag)
    assert stack.count() == undo_antes_drag + 1

    # Seleciona trecho 0 clicando na spline, alterna com Shift e arrasta nó intermediário e ponta livre!
    pos_interm_v = canvas.mapFromScene(
        canvas.e7_para_cena(
            ctrl.obter_mapa_navegacao().trechos[0].pontos[1].latitude,
            ctrl.obter_mapa_navegacao().trechos[0].pontos[1].longitude,
        )
    )
    canvas.selecionar_trechos([0])
    qtbot.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=pos_interm_v)
    qtbot.mouseMove(canvas.viewport(), pos=pos_interm_v + QPoint(18, -14))
    qtbot.mouseRelease(
        canvas.viewport(), Qt.MouseButton.LeftButton, pos=pos_interm_v + QPoint(18, -14)
    )
    assert stack.count() == undo_antes_drag + 2

    # Clique na spline sem Shift e com Shift + arraste de extremidade livre
    pos_seg_t1 = canvas.mapFromScene(
        canvas.e7_para_cena(
            (
                ctrl.obter_mapa_navegacao().trechos[1].pontos[0].latitude
                + ctrl.obter_mapa_navegacao().trechos[1].pontos[-1].latitude
            )
            // 2,
            (
                ctrl.obter_mapa_navegacao().trechos[1].pontos[0].longitude
                + ctrl.obter_mapa_navegacao().trechos[1].pontos[-1].longitude
            )
            // 2,
        )
    )
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=pos_seg_t1)
    qtbot.mouseClick(
        canvas.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.ShiftModifier,
        pos=pos_seg_t1,
    )
    qtbot.mouseClick(
        canvas.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.ShiftModifier,
        pos=pos_seg_t1,
    )

    # 3. Arraste ao vivo dos 3 tipos de marcadores (pelo RÓTULO de Destino e pelos pinos de Est/Marco)
    # Aplica leve zoom para garantir que o rótulo do Destino nunca colida por variação de métricas de fonte offscreen
    canvas.scale(1.5, 1.5)
    canvas.atualizar_decluttering_rotulos()
    pos_rotulo_destino = canvas.mapFromScene(
        canvas.e7_para_cena(
            ctrl.obter_mapa_navegacao().destinos[0].localizacao.latitude,
            ctrl.obter_mapa_navegacao().destinos[0].localizacao.longitude,
        )
    ) + QPoint(24, 0)
    qtbot.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=pos_rotulo_destino)
    assert canvas.marcador_selecionado == ("destino", 0)
    qtbot.mouseMove(canvas.viewport(), pos=pos_rotulo_destino + QPoint(35, 25))
    qtbot.mouseRelease(
        canvas.viewport(), Qt.MouseButton.LeftButton, pos=pos_rotulo_destino + QPoint(35, 25)
    )

    pos_est_atual = canvas.mapFromScene(
        canvas.e7_para_cena(
            ctrl.obter_mapa_navegacao().estacionamentos[0].localizacao.latitude,
            ctrl.obter_mapa_navegacao().estacionamentos[0].localizacao.longitude,
        )
    )
    qtbot.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=pos_est_atual)
    assert canvas.marcador_selecionado == ("estacionamento", 0)
    qtbot.mouseMove(canvas.viewport(), pos=pos_est_atual + QPoint(-30, -25))
    qtbot.mouseRelease(
        canvas.viewport(), Qt.MouseButton.LeftButton, pos=pos_est_atual + QPoint(-30, -25)
    )

    # Move marco para fora da bifurcação via controller e arrasta seu pino ao vivo + ponta livre
    ctrl.atualizar_marco(0, localizacao_e7=(-200799800, -443199800))
    pos_marco_livre = canvas.mapFromScene(canvas.e7_para_cena(-200799800, -443199800))
    qtbot.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=pos_marco_livre)
    assert canvas.marcador_selecionado == ("marco", 0)
    qtbot.mouseMove(canvas.viewport(), pos=pos_marco_livre + QPoint(20, -15))
    qtbot.mouseRelease(
        canvas.viewport(), Qt.MouseButton.LeftButton, pos=pos_marco_livre + QPoint(20, -15)
    )

    canvas.limpar_selecao()
    ponta_livre_t0 = canvas.mapFromScene(
        canvas.e7_para_cena(
            ctrl.obter_mapa_navegacao().trechos[0].pontos[0].latitude,
            ctrl.obter_mapa_navegacao().trechos[0].pontos[0].longitude,
        )
    )
    qtbot.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=ponta_livre_t0)
    qtbot.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, pos=ponta_livre_t0)

    # 4. Pan com clique-esquerdo no fundo vazio + limpeza de seleção no clique simples
    h_antes = canvas.horizontalScrollBar().value()
    qtbot.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(15, 15))
    assert canvas.cursor().shape() == Qt.CursorShape.ClosedHandCursor
    qtbot.mouseMove(canvas.viewport(), pos=QPoint(95, 75))
    qtbot.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(95, 75))
    assert canvas.horizontalScrollBar().value() != h_antes
    canvas.selecionar_marcador("marco", 0)
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(15, 15))
    assert canvas.possui_selecao() is False

    # 5. Shift + arraste abre seleção retangular rubber-band + Delete remove em lote
    canvas.centralizar_em_e7(-200800500, -443200500)
    qtbot.mousePress(
        canvas.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.ShiftModifier,
        pos=QPoint(5, 5),
    )
    qtbot.mouseRelease(
        canvas.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.ShiftModifier,
        pos=QPoint(5, 5),
    )
    canto_inf = QPoint(canvas.viewport().width() - 5, canvas.viewport().height() - 5)
    qtbot.mousePress(
        canvas.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.ShiftModifier,
        pos=QPoint(5, 5),
    )
    qtbot.mouseMove(canvas.viewport(), pos=canto_inf)
    qtbot.mouseRelease(
        canvas.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.ShiftModifier,
        pos=canto_inf,
    )
    assert canvas.possui_selecao() is True
    canvas.keyPressEvent(
        QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Delete, Qt.KeyboardModifier.NoModifier)
    )
    assert len(ctrl.obter_mapa_navegacao().trechos) == 0
    canvas.excluir_selecao_atual()  # no-op seguro sem seleção
    stack.undo()
    assert len(ctrl.obter_mapa_navegacao().trechos) == 2


def test_decluttering_zoom_hover_e_menus_de_contexto_completos(qtbot: Any) -> None:
    _, _, ctrl, canvas = _criar_ambiente_canvas(qtbot)
    canvas.centralizar_em_e7(-200800000, -443200000)

    ctrl.adicionar_trecho(
        [(-200800000, -443200000), (-200805000, -443200000), (-200810000, -443200000)],
        nome="Trilha Principal",
    )
    ctrl.adicionar_estacionamento((-200800000, -443200000), nome="Estacionamento Base")
    ctrl.adicionar_destino("setorCanvas0001", (-200801200, -443200000))
    ctrl.adicionar_marco(
        (-200801200, -443199300),
        titulo="Bifurcação muito longa com descrição detalhada do caminho leste",
    )

    # 1. Decluttering: marco posicionado sobre a faixa horizontal do rótulo do Destino
    # tem seu próprio rótulo suprimido em repouso, mas o revela completo no hover!
    canvas.atualizar_decluttering_rotulos()
    assert canvas.rotulo_marcador_visivel("destino", 0) is True
    assert canvas.rotulo_marcador_visivel("marco", 0) is False
    pos_marco_v = canvas.mapFromScene(canvas.e7_para_cena(-200801200, -443199300))
    qtbot.mouseMove(canvas.viewport(), pos=pos_marco_v)
    assert canvas.rotulo_marcador_visivel("marco", 0) is True
    qtbot.mouseMove(canvas.viewport(), pos=QPoint(5, 5))
    assert canvas.abrir_menu_contexto_em(QPoint(5, 5)) is False

    # 2. Menus de contexto via executor injetável e QContextMenuEvent
    def _escolher_acao_contendo(texto_alvo: str) -> Any:
        def _exec(menu: QMenu, _pos: QPoint) -> Any:
            for acao in menu.actions():
                sub = acao.menu()
                if isinstance(sub, QMenu):
                    for sub_acao in sub.actions():
                        if texto_alvo in sub_acao.text():
                            sub_acao.trigger()
                            return sub_acao
                if texto_alvo in acao.text():
                    acao.trigger()
                    return acao
            raise AssertionError(f"Ação '{texto_alvo}' não encontrada no menu de contexto.")

        return _exec

    # Menu de contexto em Destino -> troca vínculo para "Setor Micos"
    canvas.definir_executor_menu_contexto(_escolher_acao_contendo("Setor Micos"))
    pos_dest_v = canvas.mapFromScene(canvas.e7_para_cena(-200801200, -443200000))
    canvas.contextMenuEvent(
        QContextMenuEvent(QContextMenuEvent.Reason.Mouse, pos_dest_v, pos_dest_v)
    )
    assert ctrl.obter_mapa_navegacao().destinos[0].alvo_uid == "setorMicos00002"

    # Menu de contexto via executor nativo padrão (QMenu.exec fechado via QTimer sem travar)
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    menu_nativo_visto = {"ok": False}
    timer_menu = QTimer()
    timer_menu.setInterval(10)

    def _fechar_menu_popup() -> None:
        popup = QApplication.activePopupWidget()
        if isinstance(popup, QMenu):
            timer_menu.stop()
            menu_nativo_visto["ok"] = True
            popup.close()

    canvas.definir_executor_menu_contexto(None)
    timer_menu.timeout.connect(_fechar_menu_popup)
    timer_menu.start()
    try:
        assert canvas.abrir_menu_contexto_em(pos_dest_v) is True
    finally:
        timer_menu.stop()
    assert menu_nativo_visto["ok"] is True

    # Menu de contexto em Estacionamento -> muda tipo de acesso para 4x4
    canvas.definir_executor_menu_contexto(_escolher_acao_contendo("4x4"))
    pos_est_v = canvas.mapFromScene(canvas.e7_para_cena(-200800000, -443200000))
    canvas.abrir_menu_contexto_em(pos_est_v)
    assert (
        ctrl.obter_mapa_navegacao().estacionamentos[0].tipo_veiculo
        == croqui_pb2.TipoAcessoVeiculo.QUATRO_POR_QUATRO
    )

    # Menu de contexto em Marco -> muda tipo para Água / Nascente e depois converte em Destino
    canvas.definir_executor_menu_contexto(_escolher_acao_contendo("Água"))
    canvas.abrir_menu_contexto_em(pos_marco_v)
    assert ctrl.obter_mapa_navegacao().marcos[0].tipo == croqui_pb2.TipoMarco.AGUA
    canvas.definir_executor_menu_contexto(_escolher_acao_contendo("Setor Central"))
    canvas.abrir_menu_contexto_em(pos_marco_v)
    assert len(ctrl.obter_mapa_navegacao().destinos) == 2

    # Menu de contexto no meio do segmento do Trecho -> Inserir Nó Aqui, Modalidade e Inverter
    meio_seg_v = canvas.mapFromScene(canvas.e7_para_cena(-200803000, -443200000))
    canvas.definir_executor_menu_contexto(_escolher_acao_contendo("Inserir Nó Aqui"))
    canvas.abrir_menu_contexto_em(meio_seg_v)
    assert len(ctrl.obter_mapa_navegacao().trechos[0].pontos) == 4

    meio_seg2_v = canvas.mapFromScene(canvas.e7_para_cena(-200807500, -443200000))
    canvas.definir_executor_menu_contexto(_escolher_acao_contendo("Trilha Íngreme"))
    canvas.abrir_menu_contexto_em(meio_seg2_v)
    assert (
        ctrl.obter_mapa_navegacao().trechos[0].modalidade
        == croqui_pb2.ModalidadeTrecho.TRILHA_INGREME
    )

    canvas.definir_executor_menu_contexto(_escolher_acao_contendo("Inverter Sentido"))
    canvas.abrir_menu_contexto_em(meio_seg2_v)

    # Seleciona o trecho para expor as alças intermediárias e usa menu do Vértice:
    # adicionar marco no nó, remover nó, separar trecho e continuar nova trilha da ponta!
    canvas.selecionar_trechos([0])
    pos_no_interm = canvas.mapFromScene(canvas.e7_para_cena(-200805000, -443200000))
    canvas.definir_executor_menu_contexto(_escolher_acao_contendo("Adicionar Marco neste Nó"))
    canvas.abrir_menu_contexto_em(pos_no_interm)
    assert len(ctrl.obter_mapa_navegacao().marcos) == 1

    canvas.selecionar_trechos([0])
    canvas.definir_executor_menu_contexto(_escolher_acao_contendo("Remover este Nó"))
    canvas.abrir_menu_contexto_em(pos_no_interm)
    assert len(ctrl.obter_mapa_navegacao().trechos[0].pontos) == 3

    pt_meio_atual = ctrl.obter_mapa_navegacao().trechos[0].pontos[1]
    canvas.selecionar_trechos([0])
    canvas.definir_executor_menu_contexto(_escolher_acao_contendo("Separar Trecho neste Nó"))
    canvas.abrir_menu_contexto_em(
        canvas.mapFromScene(canvas.e7_para_cena(pt_meio_atual.latitude, pt_meio_atual.longitude))
    )
    assert len(ctrl.obter_mapa_navegacao().trechos) == 2

    # Clique esquerdo e direito no segmento/fundo em modo SELECIONAR_MOVER + divisão via menu
    seg_t0_v = canvas.mapFromScene(canvas.e7_para_cena(-200806500, -443200000))
    canvas.limpar_selecao()
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=seg_t0_v)
    assert canvas.trechos_selecionados == {0}
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.RightButton, pos=QPoint(10, 10))
    canvas.definir_executor_menu_contexto(_escolher_acao_contendo("Dividir Trecho Aqui"))
    canvas.abrir_menu_contexto_em(seg_t0_v)
    assert len(ctrl.obter_mapa_navegacao().trechos) == 3

    # Continuar nova trilha a partir da ponta inicial + Backspace (com e sem rascunho) + Enter + Escape
    pos_ponta_ini = canvas.mapFromScene(canvas.e7_para_cena(-200810000, -443200000))
    canvas.limpar_selecao()
    canvas.definir_executor_menu_contexto(_escolher_acao_contendo("Continuar Nova Trilha"))
    canvas.abrir_menu_contexto_em(pos_ponta_ini)
    qtbot.mouseClick(
        canvas.viewport(),
        Qt.MouseButton.LeftButton,
        pos=canvas.mapFromScene(canvas.e7_para_cena(-200811000, -443201000)),
    )
    canvas.keyPressEvent(
        QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
    )
    assert len(ctrl.obter_mapa_navegacao().trechos) == 4

    canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.DESENHAR_TRILHA)
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=pos_ponta_ini)
    canvas.keyPressEvent(
        QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Backspace, Qt.KeyboardModifier.NoModifier)
    )
    canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.SELECIONAR_MOVER)
    canvas.selecionar_marcador("marco", 0)
    canvas.keyPressEvent(
        QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Backspace, Qt.KeyboardModifier.NoModifier)
    )
    canvas.keyPressEvent(
        QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    )
    canvas.keyPressEvent(
        QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_A, Qt.KeyboardModifier.NoModifier)
    )
    qtbot.mouseDClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(10, 10))


def test_satelite_slippy_map_zoom_dinamico_ate_23_overzoom_contraste_e_atribuicao(
    qtbot: Any,
) -> None:
    from PySide6.QtWidgets import QGraphicsPixmapItem, QGraphicsPolygonItem

    from editor.core.provedor_tiles_satelite import TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY

    _, _, ctrl, _ = _criar_ambiente_canvas(qtbot)
    canvas = CanvasGeograficoNavegacao(ctrl, capacidade_cache_pixmaps=4)
    canvas.resize(700, 520)
    qtbot.addWidget(canvas)
    canvas.show()

    base = croqui_pb2.BaseContextoVetorial(versao=1)
    for cat_pol in (
        croqui_pb2.CategoriaFeicaoOsm.MATA_VEGETACAO,
        croqui_pb2.CategoriaFeicaoOsm.AGUA,
    ):
        base.poligonos.add(
            categoria=cat_pol,
            lat_inicial_e7=-200800000,
            lon_inicial_e7=-443200000,
            deltas_lat_lon_e7=[800, 0, 0, 800, -800, 0, 0, -800],
        )
    base.curvas_nivel.add(
        cota_metros=1150,
        mestra=True,
        lat_inicial_e7=-200800500,
        lon_inicial_e7=-443200500,
        deltas_lat_lon_e7=[1000, 1000],
    )
    ctrl.adicionar_trecho([(-200800000, -443200000), (-200801500, -443201500)])
    ctrl.aplicar_base_vetorial_sincronizada(base)

    sat_fake = ProvedorTilesSateliteFake(zoom_maximo_nativo=19)
    canvas.definir_provedor_satelite(sat_fake)

    # 1. Com satélite desligado: atribuição oculta e polígono MATA_VEGETACAO presente (2 polígonos)
    assert canvas.rotulo_atribuicao_satelite.isHidden() is True
    pols_sem_sat = [it for it in canvas.scene().items() if isinstance(it, QGraphicsPolygonItem)]
    assert len(pols_sem_sat) == 2

    # 2. Ligar satélite: atribuição Bing padrão visível, MATA_VEGETACAO suprimido, SmoothTransformation
    canvas.enquadrar_tudo()
    canvas.definir_visibilidade_camadas(satelite=True)
    assert canvas.rotulo_atribuicao_satelite.isHidden() is False
    assert "Bing" in canvas.rotulo_atribuicao_satelite.text()

    pols_com_sat = [it for it in canvas.scene().items() if isinstance(it, QGraphicsPolygonItem)]
    assert len(pols_com_sat) == 1

    pix_iniciais = [it for it in canvas.scene().items() if isinstance(it, QGraphicsPixmapItem)]
    assert len(pix_iniciais) >= 1
    for item_pix in pix_iniciais:
        assert item_pix.transformationMode() == Qt.TransformationMode.SmoothTransformation
        assert item_pix.opacity() == 1.0

    # 3. Pan/Wheel/Resize atualizam camada Z=-50 incrementalmente sem reconstruir curvas de nível!
    curva_ref = next(
        it
        for it in canvas.scene().items()
        if isinstance(it, QGraphicsPathItem) and it.data(0) == "curva_nivel"
    )
    id_curva_antes = id(curva_ref)

    for _ in range(8):
        ev_zoom_in = QWheelEvent(
            QPointF(350.0, 260.0),
            QPointF(350.0, 260.0),
            QPoint(0, 0),
            QPoint(0, 120),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        canvas.wheelEvent(ev_zoom_in)
    canvas.centralizar_em_e7(-200800500, -443200500)
    canvas.resize(760, 560)

    curva_depois = next(
        it
        for it in canvas.scene().items()
        if isinstance(it, QGraphicsPathItem) and it.data(0) == "curva_nivel"
    )
    assert id(curva_depois) == id_curva_antes

    # 4. Super-zoom acima de zoom_maximo_nativo=19 (inclusive cold-start em coordenada distante): poda e mantém ancestral em overzoom!
    canvas.scale(25.0, 25.0)
    canvas.atualizar_camada_satelite_viewport()
    assert len([it for it in canvas.scene().items() if isinstance(it, QGraphicsPixmapItem)]) >= 1
    reqs_apos_teto = len(sat_fake.historico_solicitacoes)
    canvas.scale(1.5, 1.5)
    canvas.atualizar_camada_satelite_viewport()
    assert len(sat_fake.historico_solicitacoes) == reqs_apos_teto

    canvas.centralizar_em_e7(-201500000, -444000000)
    assert len([it for it in canvas.scene().items() if isinstance(it, QGraphicsPixmapItem)]) >= 1

    # 5. Unzoom curto (reutiliza filhos z+1 já cacheados na área central sem ir na rede!) + rezoom via cache QPixmap
    sat_unzoom = ProvedorTilesSateliteFake(zoom_maximo_nativo=21)
    canvas.definir_provedor_satelite(sat_unzoom)
    canvas.resetTransform()
    canvas.resize(900, 900)
    canvas.scale(2.0, 2.0)
    canvas.centerOn(canvas.graus_para_cena(-20.0800, -44.3200))
    canvas.atualizar_camada_satelite_viewport()

    sat_unzoom.historico_solicitacoes.clear()
    canvas.resize(220, 220)
    canvas.centerOn(canvas.graus_para_cena(-20.0800, -44.3200))
    canvas.scale(0.5, 0.5)
    canvas.atualizar_camada_satelite_viewport()
    assert sat_unzoom.historico_solicitacoes == []  # 0 rede no unzoom: reutilizou filhos z+1!

    # Rezoom de volta usa os mesmos tiles/pixmaps em cache sem ir na rede
    canvas.scale(2.0, 2.0)
    canvas.atualizar_camada_satelite_viewport()
    assert sat_unzoom.historico_solicitacoes == []

    # 6. Monitor ultra-amplo (> 256 células potenciais) limita automaticamente a grade <= 256 tiles
    canvas.resetTransform()
    canvas.resize(5200, 3800)
    assert len([it for it in canvas.scene().items() if isinstance(it, QGraphicsPixmapItem)]) <= 256

    # 7. Trocar para Esri ou fonte customizada HTTP atualiza o rodapé de atribuição
    sat_unzoom.definir_template_url_customizado(TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY)
    canvas.atualizar_camada_satelite_viewport()
    assert "Esri" in canvas.rotulo_atribuicao_satelite.text()

    sat_unzoom.definir_template_url_customizado("http://127.0.0.1:8000/drone/{z}/{x}/{y}.png")
    canvas.atualizar_camada_satelite_viewport()
    assert "127.0.0.1:8000" in canvas.rotulo_atribuicao_satelite.text()
