# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais de widget para CanvasGeograficoNavegacao."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QUndoStack, QWheelEvent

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
    croqui = croqui_pb2.Croqui(id="br_mg_canvas", nome="Canvas", uid="croquiCanvas001")
    pico = croqui.picos.add(nome="Pico Canvas")
    pico.localizacao.latitude = -200800000
    pico.localizacao.longitude = -443200000
    sg = pico.setores_ou_grupos.add()
    sg.setor.conteudo.uid = "setorCanvas0001"
    sg.setor.conteudo.nome = "Setor Central"

    model = CroquiModel(croqui)
    stack = QUndoStack()
    ctrl = NavegacaoController(model, stack)
    canvas = CanvasGeograficoNavegacao(ctrl, indice_pico=0)
    canvas.resize(640, 480)
    qtbot.addWidget(canvas)
    canvas.show()
    return model, stack, ctrl, canvas


def test_projecao_bijetiva_camadas_satelite_osm_curvas_e_referencia_esmaecida(
    qtbot: Any,
) -> None:
    _, _, ctrl, canvas = _criar_ambiente_canvas(qtbot)
    pt_cena = canvas.e7_para_cena(-200805000, -443205000)
    lat_volta, lon_volta = canvas.cena_para_e7(pt_cena)
    assert abs(lat_volta - (-200805000)) <= 2
    assert abs(lon_volta - (-443205000)) <= 2

    # Popula base vetorial OSM + curvas + referência esmaecida + satélite fake
    base = croqui_pb2.BaseContextoVetorial(versao=1)
    base.envelope.min_latitude_e7 = -200820000
    base.envelope.min_longitude_e7 = -443220000
    base.envelope.max_latitude_e7 = -200780000
    base.envelope.max_longitude_e7 = -443180000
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
        deltas_lat_lon_e7=[1500, 1500],
    )
    base.feicoes_lineares.add(
        categoria=croqui_pb2.CategoriaFeicaoOsm.VIA_PAVIMENTADA,
        lat_inicial_e7=-200800200,
        lon_inicial_e7=-443200200,
        deltas_lat_lon_e7=[1200, 1200],
    )
    base.feicoes_lineares.add(
        categoria=croqui_pb2.CategoriaFeicaoOsm.CAMINHO_TRILHA,
        lat_inicial_e7=-200800400,
        lon_inicial_e7=-443200400,
        deltas_lat_lon_e7=[1000, 1000],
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
    ctrl.adicionar_trecho(
        0,
        [(-200800000, -443200000), (-200804000, -443204000)],
        modalidade=croqui_pb2.ModalidadeTrecho.RAPEL,
    )
    ctrl.aplicar_base_vetorial_sincronizada(0, base)

    ref = croqui_pb2.MapaNavegacaoPico()
    tr_ref = ref.trechos.add(nome="Existente")
    tr_ref.pontos.add(latitude=-200800000, longitude=-443200000)
    tr_ref.pontos.add(latitude=-200798000, longitude=-443198000)
    canvas.definir_mapa_referencia_esmaecido(ref)

    sat_fake = ProvedorTilesSateliteFake(chave_inicial="CHAVE_FAKE")
    canvas.definir_provedor_satelite(sat_fake)
    canvas.definir_provedor_satelite(sat_fake)  # reconexão limpa do provedor anterior
    canvas.definir_visibilidade_camadas(osm=True, curvas=True, satelite=True)
    # Segunda reconstrução consome os tiles já cacheados na primeira passagem
    canvas.reconstruir_cena()
    canvas.enquadrar_tudo()

    assert len(canvas.scene().items()) >= 8
    canvas.definir_visibilidade_camadas(osm=False, curvas=False, satelite=False)
    assert len(canvas.scene().items()) >= 2

    # Alternância de pico sem localização usa trilha/fallback e roda zoom/pan/atalhos
    croqui_sem_loc = croqui_pb2.Croqui(id="sem_loc", nome="Sem Loc", uid="croquiSemLoc001")
    croqui_sem_loc.picos.add(nome="Pico Vazio")
    p_com_trilha = croqui_sem_loc.picos.add(nome="Pico Trilha")
    tr_p = p_com_trilha.mapa_navegacao.conteudo.trechos.add(nome="T")
    tr_p.pontos.add(latitude=-200900000, longitude=-443300000)
    tr_p.pontos.add(latitude=-200901000, longitude=-443301000)
    ctrl_2 = NavegacaoController(CroquiModel(croqui_sem_loc), QUndoStack())
    c2 = CanvasGeograficoNavegacao(ctrl_2, indice_pico=0)
    qtbot.addWidget(c2)
    c2.definir_indice_pico(1)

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
    qtbot.mousePress(canvas.viewport(), Qt.MouseButton.RightButton, pos=QPoint(50, 50))
    qtbot.mouseRelease(canvas.viewport(), Qt.MouseButton.RightButton, pos=QPoint(50, 50))


def test_desenho_trilha_tesoura_adicao_pontos_arraste_bifurcacao_e_delete_caixa(
    qtbot: Any,
) -> None:
    _, stack, ctrl, canvas = _criar_ambiente_canvas(qtbot)
    canvas.centralizar_em_e7(-200800000, -443200000)

    # 1. Desenha trilha clicando em dois pontos no canvas e finalizando
    canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.DESENHAR_TRILHA)
    p1_view = canvas.mapFromScene(canvas.e7_para_cena(-200800000, -443200000))
    p2_view = canvas.mapFromScene(canvas.e7_para_cena(-200801000, -443201000))
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=p1_view)
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=p2_view)
    canvas.finalizar_desenho_trilha()
    assert len(ctrl.obter_mapa_navegacao(0).trechos) == 1

    # 2. Usa a Tesoura no meio do trecho recém-criado -> divide em 2 trechos conectados!
    canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.DIVIDIR_TESOURA)
    meio_cena = canvas.e7_para_cena(-200800500, -443200500)
    qtbot.mouseClick(
        canvas.viewport(),
        Qt.MouseButton.LeftButton,
        pos=canvas.mapFromScene(meio_cena),
    )
    assert len(ctrl.obter_mapa_navegacao(0).trechos) == 2

    # 3. Adiciona Estacionamento, Destino e Marco por clique no canvas
    canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.ADICIONAR_ESTACIONAMENTO)
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=p1_view)
    canvas.preparar_adicao_destino("setorCanvas0001")
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=p2_view)
    canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.ADICIONAR_MARCO)
    qtbot.mouseClick(
        canvas.viewport(),
        Qt.MouseButton.LeftButton,
        pos=canvas.mapFromScene(meio_cena),
    )
    mapa = ctrl.obter_mapa_navegacao(0)
    assert len(mapa.estacionamentos) == 1
    assert len(mapa.destinos) == 1
    assert len(mapa.marcos) == 1

    # 4. Arrasta o nó da bifurcação no modo SELECIONAR_MOVER -> move ambos os trechos juntos!
    canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.SELECIONAR_MOVER)
    pos_bif_view = canvas.mapFromScene(
        canvas.e7_para_cena(
            mapa.trechos[0].pontos[-1].latitude,
            mapa.trechos[0].pontos[-1].longitude,
        )
    )
    pos_destino_arraste = pos_bif_view + QPoint(25, -15)
    qtbot.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=pos_bif_view)
    qtbot.mouseMove(canvas.viewport(), pos=pos_destino_arraste)
    qtbot.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, pos=pos_destino_arraste)

    mapa_mov = ctrl.obter_mapa_navegacao(0)
    ponta_0 = (mapa_mov.trechos[0].pontos[-1].latitude, mapa_mov.trechos[0].pontos[-1].longitude)
    ponta_1 = (mapa_mov.trechos[1].pontos[0].latitude, mapa_mov.trechos[1].pontos[0].longitude)
    assert ponta_0 == ponta_1

    # 5. Seleção retangular rubber-band cobrindo toda a cena + tecla Delete remove em lote!
    canto_sup = QPoint(5, 5)
    canto_inf = QPoint(canvas.viewport().width() - 5, canvas.viewport().height() - 5)
    qtbot.mousePress(canvas.viewport(), Qt.MouseButton.LeftButton, pos=canto_sup)
    qtbot.mouseMove(canvas.viewport(), pos=canto_inf)
    qtbot.mouseRelease(canvas.viewport(), Qt.MouseButton.LeftButton, pos=canto_inf)
    assert canvas.possui_selecao() is True

    evento_del = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_Delete,
        Qt.KeyboardModifier.NoModifier,
    )
    canvas.keyPressEvent(evento_del)
    assert len(ctrl.obter_mapa_navegacao(0).trechos) == 0

    stack.undo()
    assert len(ctrl.obter_mapa_navegacao(0).trechos) == 2

    # 6. Seleção de segmento (longe das extremidades: 222m = 111px) com clique e Shift+clique + teclas
    ctrl.adicionar_trecho(0, [(-200790000, -443200000), (-200810000, -443200000)], nome="Longo")
    qtbot.mouseMove(canvas.viewport(), pos=QPoint(12, 12))
    meio_seg_longo = canvas.mapFromScene(canvas.e7_para_cena(-200800000, -443200000))
    # Limpa trecho curto próximo antes de clicar no meio do segmento longo
    ctrl.excluir_selecao_em_lote(0, indices_trechos=[0, 1])
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=meio_seg_longo)
    assert 0 in canvas.trechos_selecionados
    qtbot.mouseClick(
        canvas.viewport(),
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.ShiftModifier,
        meio_seg_longo,
    )
    assert 0 not in canvas.trechos_selecionados
    canvas.excluir_selecao_atual()  # sem seleção -> no-op seguro

    # Rascunho com 1 ponto -> Enter cancela sem criar trecho!
    canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.DESENHAR_TRILHA)
    qtbot.mouseClick(canvas.viewport(), Qt.MouseButton.LeftButton, pos=p1_view)
    canvas.keyPressEvent(
        QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
    )
    assert len(ctrl.obter_mapa_navegacao(0).trechos) == 1
    canvas.keyPressEvent(
        QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    )
    canvas.keyPressEvent(
        QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_A, Qt.KeyboardModifier.NoModifier)
    )
