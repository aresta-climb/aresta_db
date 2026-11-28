# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais de ponta a ponta para WidgetEditorNavegacao."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtGui import QUndoStack

from aresta_api.proto.generated import croqui_pb2
from editor.core.provedor_tiles_satelite_fake import ProvedorTilesSateliteFake
from editor.models.croqui_model import CroquiModel
from editor.views.widget_editor_navegacao import WidgetEditorNavegacao
from geoespacial.cliente_overpass_fake import ClienteOverpassFake
from geoespacial.cliente_terrarium_fake import ClienteTerrariumFake


def _criar_widget_navegacao(
    qtbot: Any,
) -> tuple[
    CroquiModel,
    QUndoStack,
    WidgetEditorNavegacao,
    ClienteOverpassFake,
    ClienteTerrariumFake,
    ProvedorTilesSateliteFake,
]:
    croqui = croqui_pb2.Croqui(id="br_mg_nav_ui", nome="Nav UI", uid="croquiNavUi0001")
    pico = croqui.picos.add(nome="Pedra Grande")
    pico.localizacao.latitude = -200800000
    pico.localizacao.longitude = -443200000

    sg1 = pico.setores_ou_grupos.add()
    sg1.setor.conteudo.uid = "setorConectado1"
    sg1.setor.conteudo.nome = "Setor Conectado"
    esc1 = sg1.setor.conteudo.escaladas.add(uid="escInterna00001")
    esc1.via_esportiva.nome = "Via Interna"

    sg2 = pico.setores_ou_grupos.add()
    sg2.setor.conteudo.uid = "setorPendente02"
    sg2.setor.conteudo.nome = "Setor Pendente"

    mapa = pico.mapa_navegacao.conteudo
    est = mapa.estacionamentos.add(nome="Estacionamento")
    est.localizacao.latitude = -200800000
    est.localizacao.longitude = -443200000
    tr = mapa.trechos.add(
        nome="Trilha Tronco",
        modalidade=croqui_pb2.ModalidadeTrecho.TRILHA_FACIL,
    )
    tr.pontos.add(latitude=-200800000, longitude=-443200000)
    tr.pontos.add(latitude=-200810000, longitude=-443210000)

    dest = mapa.destinos.add(alvo_uid="setorConectado1")
    dest.localizacao.latitude = -200810000
    dest.localizacao.longitude = -443210000

    marco = mapa.marcos.add(titulo="Bifurcação A", descricao="Texto 1")
    marco.localizacao.latitude = -200805000
    marco.localizacao.longitude = -443205000
    marco.variantes_conflito.add(arquivo_origem="1.gpx", titulo="Bif A", descricao="Esq")
    marco.variantes_conflito.add(arquivo_origem="2.gpx", titulo="Bif B", descricao="Dir")

    model = CroquiModel(croqui)
    stack = QUndoStack()
    overpass_fake = ClienteOverpassFake(
        elementos_padrao=[
            {
                "type": "way",
                "tags": {"waterway": "stream", "name": "Córrego"},
                "geometry": [
                    {"lat": -20.0800, "lon": -44.3200},
                    {"lat": -20.0815, "lon": -44.3215},
                ],
            }
        ]
    )
    terrarium_fake = ClienteTerrariumFake(
        funcao_elevacao=lambda lat, _lon: 1100.0 + (-20.0800 - lat) * 8000.0
    )
    sat_fake = ProvedorTilesSateliteFake()

    widget = WidgetEditorNavegacao(
        model=model,
        undo_stack=stack,
        cliente_overpass=overpass_fake,
        cliente_terrarium=terrarium_fake,
        provedor_satelite=sat_fake,
        solicitador_chave_satelite=lambda: "CHAVE_USUARIO_BYOK",
        margem_metros_base=150.0,
    )
    qtbot.addWidget(widget)
    widget.show()
    return model, stack, widget, overpass_fake, terrarium_fake, sat_fake


def test_painel_setores_conectados_resolucao_conflito_satelite_byok_e_sincronizacao_assincrona(
    qtbot: Any,
    tmp_path: Path,
) -> None:
    model, stack, widget, _, _, sat_fake = _criar_widget_navegacao(qtbot)

    # 1. Lista lateral distingue setor Conectado de setor Sem Destino
    textos_setores = [
        widget.lista_setores.item(i).text() for i in range(widget.lista_setores.count())
    ]
    assert any("Setor Conectado" in t and "Conectado" in t for t in textos_setores)
    assert any("Setor Pendente" in t and "Sem Destino" in t for t in textos_setores)

    # 2. Fila de conflitos exibe o marco conflitante e consolida em 1 único ponto limpo
    assert widget.lista_conflitos.count() == 1
    widget.lista_conflitos.setCurrentRow(-1)
    widget.lista_conflitos.setCurrentRow(0)
    widget.combo_variantes_conflito.setCurrentIndex(1)
    widget.campo_conflito_titulo.setText("Bifurcação Principal")
    widget.campo_conflito_descricao.setPlainText("Siga à direita após o córrego")
    widget.btn_consolidar_conflito.click()
    assert widget.lista_conflitos.count() == 0
    assert (
        model.obter_croqui_readonly().picos[0].mapa_navegacao.conteudo.marcos[0].titulo
        == "Bifurcação Principal"
    )

    # 3. Ativar Satélite Online solicita chave BYOK ao colaborador sem gravar em database/
    assert sat_fake.possui_chave_configurada() is False
    widget.chk_camada_satelite.setChecked(True)
    assert sat_fake.obter_chave_configurada() == "CHAVE_USUARIO_BYOK"

    # 4. Sincronização assíncrona OSM + Terrarium em QThread empilha 1 único comando Undo
    contagem_antes_sync = stack.count()
    with qtbot.waitSignal(widget.sincronizacao_concluida, timeout=8000):
        widget.btn_sincronizar_base.click()

    assert stack.count() == contagem_antes_sync + 1
    mapa_sinc = model.obter_croqui_readonly().picos[0].mapa_navegacao.conteudo
    assert len(mapa_sinc.base_vetorial.conteudo.feicoes_lineares) == 1
    assert len(mapa_sinc.base_vetorial.conteudo.curvas_nivel) >= 1
    assert mapa_sinc.trechos[0].precomputados.extensao_metros > 0

    # 5. Importação de GPX via método público com auto-aceitação em teste empilha 1 comando
    arq_gpx = tmp_path / "ramal_novo.gpx"
    arq_gpx.write_bytes(
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<gpx version="1.1"><trk><name>Ramal Pendente</name><trkseg>'
        b'<trkpt lat="-20.0810" lon="-44.3210"/>'
        b'<trkpt lat="-20.0825" lon="-44.3225"/>'
        b"</trkseg></trk>"
        b'<wpt lat="-20.0825" lon="-44.3225"><name>Setor Pendente</name></wpt>'
        b"</gpx>"
    )
    def _rejeitar_wiz(wiz: Any) -> bool:
        wiz.reject()
        return False

    def _confirmar_wiz(wiz: Any) -> bool:
        wiz.btn_integrar.click()
        return True

    assert widget.importar_arquivos_gpx([arq_gpx], executor_dialogo=_rejeitar_wiz) is False
    assert widget.importar_arquivos_gpx([arq_gpx], executor_dialogo=_confirmar_wiz) is True
    textos_apos_gpx = [
        widget.lista_setores.item(i).text() for i in range(widget.lista_setores.count())
    ]
    assert all("Conectado" in t for t in textos_apos_gpx)

    # 6. Inspetor de trecho selecionado permite alterar modalidade e juntar trechos adjacentes
    widget.canvas.selecionar_trechos([0, 1])
    widget.btn_juntar_trechos.click()
    assert len(model.obter_croqui_readonly().picos[0].mapa_navegacao.conteudo.trechos) == 1

    widget.canvas.selecionar_trechos([0])
    widget.campo_inspetor_nome.setText("Trilha Unificada")
    widget.btn_aplicar_inspetor.click()
    widget.btn_inverter_trecho.click()
    assert (
        model.obter_croqui_readonly().picos[0].mapa_navegacao.conteudo.trechos[0].nome
        == "Trilha Unificada"
    )

    # 7. Clique nos setores da lista lateral (foca existente ou prepara adição) e botões de modo
    widget.lista_setores.itemClicked.emit(widget.lista_setores.item(0))
    widget.btn_ferramenta_selecionar.click()
    widget.btn_ferramenta_desenhar.click()
    widget.btn_ferramenta_tesoura.click()
    widget.btn_add_estacionamento.click()
    widget.btn_add_marco.click()
    widget.chk_camada_osm.setChecked(False)
    widget.chk_camada_curvas.setChecked(False)

    widget.aplicar_contexto("page:navegacao/pico:0")
    widget.encerrar_recursos()


def test_fluxos_borda_satelite_sem_chave_pico_vazio_e_cancelamento_sync(
    qtbot: Any,
) -> None:
    croqui = croqui_pb2.Croqui(id="br_mg_borda", nome="Borda", uid="croquiBorda0001")
    croqui.picos.add(nome="Pico Sem Coordenadas")
    p2 = croqui.picos.add(nome="Pico 2")
    p2.localizacao.latitude = -200800000
    p2.localizacao.longitude = -443200000
    sg = p2.setores_ou_grupos.add()
    sg.setor.conteudo.uid = "setorIlhado0001"
    sg.setor.conteudo.nome = "Setor Ilhado"
    d_ilh = p2.mapa_navegacao.conteudo.destinos.add(alvo_uid="setorIlhado0001")
    d_ilh.localizacao.latitude = -200900000
    d_ilh.localizacao.longitude = -443300000
    d_ilh.variantes_conflito.add(arquivo_origem="x.gpx", titulo="Ilhado")

    sg_vazio = p2.setores_ou_grupos.add()
    sg_vazio.setor.conteudo.uid = "setorSemDest001"
    sg_vazio.setor.conteudo.nome = "Setor Sem Destino"

    model = CroquiModel(croqui)
    stack = QUndoStack()
    overpass_erro = ClienteOverpassFake(simular_erro=RuntimeError("Overpass indisponível"))
    sat_fake = ProvedorTilesSateliteFake()
    widget = WidgetEditorNavegacao(
        model=model,
        undo_stack=stack,
        cliente_overpass=overpass_erro,
        cliente_terrarium=ClienteTerrariumFake(),
        provedor_satelite=sat_fake,
        solicitador_chave_satelite=lambda: "",
        margem_metros_base=100.0,
    )
    qtbot.addWidget(widget)

    # Sem chave informada, toggle de satélite desmarca automaticamente
    widget.chk_camada_satelite.setChecked(True)
    assert widget.chk_camada_satelite.isChecked() is False

    # Pico 0 sem coordenadas nem trilhas emite falha imediata ao tentar sincronizar base
    falhas: list[str] = []
    widget.sincronizacao_falhou.connect(falhas.append)
    widget.btn_sincronizar_base.click()
    assert len(falhas) == 1

    # Alterna para Pico 1 via aplicar_contexto -> exibe Setor Ilhado + Destino em conflito
    widget.aplicar_contexto("page:navegacao/pico:1")
    assert any("Ilhado" in widget.lista_setores.item(i).text() for i in range(widget.lista_setores.count()))
    widget.lista_setores.itemClicked.emit(widget.lista_setores.item(1))  # Sem Destino -> prepara adição
    widget.btn_consolidar_conflito.click()

    # Sincronização com erro do Overpass sinaliza falha limpa na UI
    with qtbot.waitSignal(widget.sincronizacao_falhou, timeout=5000):
        widget.btn_sincronizar_base.click()

    # Cobertura de croqui sem picos, consolidação vazia e cancelamento cooperativo em voo
    widget.lista_conflitos.setCurrentRow(-1)
    w_vazio = WidgetEditorNavegacao(model=CroquiModel(croqui_pb2.Croqui()), undo_stack=QUndoStack())
    qtbot.addWidget(w_vazio)
    w_vazio.btn_consolidar_conflito.click()
    w_vazio.encerrar_recursos()

    evento_bloqueio = __import__("threading").Event()

    class _OverpassBloqueavel(ClienteOverpassFake):
        def executar_query_ql(self, query_ql: str, **kwargs: Any) -> list[dict[str, Any]]:
            verif = kwargs.get("verificador_cancelamento")
            evento_bloqueio.set()
            while verif is not None and not verif():
                __import__("time").sleep(0.01)
            return super().executar_query_ql(query_ql, **kwargs)

    croqui_canc = croqui_pb2.Croqui(id="canc", nome="Canc", uid="croquiCanc00001")
    p_canc = croqui_canc.picos.add(nome="Pico Canc")
    p_canc.localizacao.latitude = -200800000
    p_canc.localizacao.longitude = -443200000
    w_canc = WidgetEditorNavegacao(
        model=CroquiModel(croqui_canc),
        undo_stack=QUndoStack(),
        cliente_overpass=_OverpassBloqueavel(),
        cliente_terrarium=ClienteTerrariumFake(),
        provedor_satelite=ProvedorTilesSateliteFake(),
        margem_metros_base=80.0,
    )
    qtbot.addWidget(w_canc)
    w_canc.btn_cancelar_sync.click()
    w_canc.iniciar_sincronizacao_base()
    assert evento_bloqueio.wait(timeout=2.0)
    w_canc.iniciar_sincronizacao_base()  # chamada concorrente ignorada enquanto worker ativo
    with qtbot.waitSignal(w_canc.sincronizacao_falhou, timeout=3000):
        w_canc.encerrar_recursos()
    widget.encerrar_recursos()
