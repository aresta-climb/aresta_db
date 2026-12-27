# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais de ponta a ponta para WidgetEditorNavegacao (layout 2 colunas e sanfonas)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtGui import QUndoStack
from PySide6.QtWidgets import QDialog

from aresta_api.proto.generated import croqui_pb2
from editor.core.provedor_tiles_satelite_fake import ProvedorTilesSateliteFake
from editor.models.croqui_model import CroquiModel
from editor.views.widget_editor_navegacao import WidgetEditorNavegacao
from geoespacial.cliente_overpass_fake import ClienteOverpassFake
from geoespacial.cliente_terrarium_fake import ClienteTerrariumFake


def _aceitar_dialogo_progresso_quando_concluir(dlg: Any) -> bool:
    def _verificar() -> None:
        if dlg.btn_concluir.isEnabled():
            dlg.btn_concluir.click()
        elif dlg.erro_ocorrido:
            dlg.btn_cancelar.click()
        else:
            QTimer.singleShot(15, _verificar)

    QTimer.singleShot(15, _verificar)
    return bool(dlg.executar_em_background() == QDialog.DialogCode.Accepted)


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
    croqui = croqui_pb2.Croqui(id="br_mg_nav_ui", nome="Pedra Grande", uid="croquiNavUi0001")
    croqui.localizacao.latitude = -200800000
    croqui.localizacao.longitude = -443200000

    sg1 = croqui.setores_ou_grupos.add()
    sg1.setor.conteudo.uid = "setorConectado1"
    sg1.setor.conteudo.nome = "Setor Conectado"
    esc1 = sg1.setor.conteudo.escaladas.add(uid="escInterna00001")
    esc1.via_esportiva.nome = "Via Interna"

    sg2 = croqui.setores_ou_grupos.add()
    sg2.setor.conteudo.uid = "setorPendente02"
    sg2.setor.conteudo.nome = "Setor Pendente"

    mapa = croqui.mapa_navegacao.conteudo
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
        executor_dialogo_progresso=_aceitar_dialogo_progresso_quando_concluir,
        margem_metros_base=150.0,
    )
    widget.resize(1180, 720)
    qtbot.addWidget(widget)
    widget.show()
    return model, stack, widget, overpass_fake, terrarium_fake, sat_fake


def test_layout_duas_colunas_sanfonas_reativas_e_inspetor_multitipo(
    qtbot: Any,
    tmp_path: Path,
) -> None:
    model, stack, widget, _, _, sat_fake = _criar_widget_navegacao(qtbot)

    # 0. Layout enxuto de 2 colunas (Canvas à esquerda + Painel único em sanfonas à direita)
    assert not hasattr(widget, "barra_progresso")
    assert not hasattr(widget, "btn_cancelar_sync")
    assert widget.divisor_principal.count() == 2

    # Estado inicial das 3 sanfonas:
    # - Conflitos aberta (1 conflito)
    # - Inspetor fechada (nenhuma seleção)
    # - Setores aberta (1 de 2 pendente)
    assert widget.secao_conflitos.esta_expandida is True
    assert widget.secao_inspetor.esta_expandida is False
    assert widget.secao_setores.esta_expandida is True

    textos_setores = [
        widget.lista_setores.item(i).text() for i in range(widget.lista_setores.count())
    ]
    assert any("Setor Conectado" in t and "Conectado" in t for t in textos_setores)
    assert any("Setor Pendente" in t and "Sem Destino" in t for t in textos_setores)

    # 1. Resolver o único conflito fecha automaticamente a sanfona de conflitos!
    assert widget.lista_conflitos.count() == 1
    widget.lista_conflitos.setCurrentRow(-1)
    widget.lista_conflitos.setCurrentRow(0)
    widget.combo_variantes_conflito.setCurrentIndex(1)
    widget.campo_conflito_titulo.setText("Bifurcação Principal")
    widget.campo_conflito_descricao.setPlainText("Siga à direita após o córrego")
    widget.btn_consolidar_conflito.click()
    assert widget.lista_conflitos.count() == 0
    assert widget.secao_conflitos.esta_expandida is False

    # 2. Importar GPX conectando o último setor pendente fecha automaticamente Setores!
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
    # Com 0 conflitos, 0 seleção e 2/2 setores conectados, TODAS as 3 sanfonas ficam fechadas (▶)!
    assert widget.secao_conflitos.esta_expandida is False
    assert widget.secao_inspetor.esta_expandida is False
    assert widget.secao_setores.esta_expandida is False

    # 3. Inspetor da Seleção abre automaticamente para 2 trechos, 1 Trecho, Destino, Estacionamento e Marco!
    assert not hasattr(widget, "combo_pico")
    widget.canvas.selecionar_trechos([0, 1])
    assert widget.secao_inspetor.esta_expandida is True
    widget.btn_juntar_trechos.click()
    assert len(model.obter_croqui_readonly().mapa_navegacao.conteudo.trechos) == 1
    assert widget.secao_inspetor.esta_expandida is False

    # Trecho único
    widget.canvas.selecionar_trechos([0])
    assert widget.secao_inspetor.esta_expandida is True
    widget.campo_inspetor_nome.setText("Trilha Unificada")
    widget.btn_aplicar_inspetor.click()
    widget.btn_inverter_trecho.click()
    assert (
        model.obter_croqui_readonly().mapa_navegacao.conteudo.trechos[0].nome == "Trilha Unificada"
    )

    # Destino selecionado
    widget.canvas.selecionar_marcador("destino", 0)
    assert widget.secao_inspetor.esta_expandida is True
    idx_combo_pend = widget.combo_inspetor_destino_alvo.findData("setorPendente02")
    widget.combo_inspetor_destino_alvo.setCurrentIndex(idx_combo_pend)
    widget.btn_aplicar_inspetor_destino.click()
    assert (
        model.obter_croqui_readonly().mapa_navegacao.conteudo.destinos[0].alvo_uid
        == "setorPendente02"
    )
    # Restaura o vínculo original para manter ambos os setores conectados
    idx_combo_con = widget.combo_inspetor_destino_alvo.findData("setorConectado1")
    widget.combo_inspetor_destino_alvo.setCurrentIndex(idx_combo_con)
    widget.btn_aplicar_inspetor_destino.click()

    # Estacionamento selecionado
    widget.canvas.selecionar_marcador("estacionamento", 0)
    assert widget.secao_inspetor.esta_expandida is True
    widget.campo_inspetor_est_nome.setText("Estacionamento Sul")
    idx_4x4 = widget.combo_inspetor_est_veiculo.findData(
        int(croqui_pb2.TipoAcessoVeiculo.QUATRO_POR_QUATRO)
    )
    widget.combo_inspetor_est_veiculo.setCurrentIndex(idx_4x4)
    widget.campo_inspetor_est_url.setText("https://maps.google.com/?q=-20.08,-44.32")
    widget.campo_inspetor_est_descricao.setPlainText("Vagas sob as árvores")
    widget.btn_aplicar_inspetor_est.click()
    est_atual = model.obter_croqui_readonly().mapa_navegacao.conteudo.estacionamentos[0]
    assert est_atual.nome == "Estacionamento Sul"
    assert est_atual.tipo_veiculo == croqui_pb2.TipoAcessoVeiculo.QUATRO_POR_QUATRO

    # Marco selecionado
    widget.canvas.selecionar_marcador("marco", 0)
    assert widget.secao_inspetor.esta_expandida is True
    widget.campo_inspetor_marco_titulo.setText("Nascente Fria")
    idx_agua = widget.combo_inspetor_marco_tipo.findData(int(croqui_pb2.TipoMarco.AGUA))
    widget.combo_inspetor_marco_tipo.setCurrentIndex(idx_agua)
    widget.campo_inspetor_marco_descricao.setPlainText("Água potável na sombra")
    widget.btn_aplicar_inspetor_marco.click()
    marco_atual = model.obter_croqui_readonly().mapa_navegacao.conteudo.marcos[0]
    assert marco_atual.titulo == "Nascente Fria"
    assert marco_atual.tipo == croqui_pb2.TipoMarco.AGUA

    # Limpar seleção recolhe novamente o Inspetor da Seleção
    widget.canvas.limpar_selecao()
    assert widget.secao_inspetor.esta_expandida is False

    # 4. Satélite Online 1-clique pré-integrado (Bing padrão) + Alternância Esri/Drone + Sync OSM/Terrarium
    assert sat_fake.usa_fonte_padrao_bing() is True
    widget.chk_camada_satelite.setChecked(True)
    assert widget.chk_camada_satelite.isChecked() is True
    assert widget.canvas.rotulo_atribuicao_satelite.isHidden() is False
    assert "Bing" in widget.canvas.rotulo_atribuicao_satelite.text()

    def _selecionar_esri(dlg: Any) -> bool:
        dlg.combo_provedor.setCurrentIndex(dlg.combo_provedor.findData("esri"))
        dlg.btn_salvar.click()
        return True

    def _definir_drone(dlg: Any) -> bool:
        dlg.campo_url.setText("http://127.0.0.1:8000/drone/{z}/{x}/{y}.png")
        dlg.btn_salvar.click()
        return True

    def _restaurar_bing(dlg: Any) -> bool:
        dlg.btn_restaurar_padrao.click()
        dlg.btn_salvar.click()
        return True

    assert widget.configurar_fonte_satelite(executor_dialogo=_selecionar_esri) is True
    assert sat_fake.usa_fonte_padrao_esri() is True
    assert "Esri" in widget.canvas.rotulo_atribuicao_satelite.text()

    assert widget.configurar_fonte_satelite(executor_dialogo=_definir_drone) is True
    assert sat_fake.usa_fonte_padrao_bing() is False
    assert "127.0.0.1:8000" in widget.canvas.rotulo_atribuicao_satelite.text()

    assert widget.configurar_fonte_satelite(executor_dialogo=_restaurar_bing) is True
    assert sat_fake.usa_fonte_padrao_bing() is True
    assert "Bing" in widget.canvas.rotulo_atribuicao_satelite.text()
    widget.chk_camada_satelite.setChecked(False)
    assert widget.canvas.rotulo_atribuicao_satelite.isHidden() is True

    contagem_antes_sync = stack.count()
    sinais_ok: list[bool] = []
    widget.sincronizacao_concluida.connect(lambda: sinais_ok.append(True))
    widget.btn_sincronizar_base.click()
    assert sinais_ok == [True]
    assert widget.ultimo_dialogo_progresso is not None
    assert stack.count() == contagem_antes_sync + 1

    # 5. Clique em setor existente (centraliza) e botões da barra de ferramentas
    widget.secao_setores.definir_expandida(True)
    widget.lista_setores.itemClicked.emit(widget.lista_setores.item(0))
    widget.btn_ferramenta_selecionar.click()
    widget.btn_ferramenta_desenhar.click()
    widget.btn_finalizar_desenho.click()
    widget.btn_ferramenta_tesoura.click()
    widget.btn_add_estacionamento.click()
    widget.btn_add_marco.click()
    widget.btn_enquadrar.click()
    widget.chk_camada_osm.setChecked(False)
    widget.chk_camada_curvas.setChecked(False)

    widget.aplicar_contexto("page:navegacao")
    widget.encerrar_recursos()


def test_fluxos_borda_fonte_satelite_croqui_sem_coordenadas_e_falha_no_dialogo_sync(
    qtbot: Any,
) -> None:
    croqui = croqui_pb2.Croqui(id="br_mg_borda", nome="Borda", uid="croquiBorda0001")
    croqui.localizacao.latitude = -200800000
    croqui.localizacao.longitude = -443200000
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.uid = "setorIlhado0001"
    sg.setor.conteudo.nome = "Setor Ilhado"
    d_ilh = croqui.mapa_navegacao.conteudo.destinos.add(alvo_uid="setorIlhado0001")
    d_ilh.localizacao.latitude = -200900000
    d_ilh.localizacao.longitude = -443300000
    d_ilh.variantes_conflito.add(arquivo_origem="x.gpx", titulo="Ilhado", descricao="Desc Ilh")

    sg_vazio = croqui.setores_ou_grupos.add()
    sg_vazio.setor.conteudo.uid = "setorSemDest001"
    sg_vazio.setor.conteudo.nome = "Setor Sem Destino"

    model = CroquiModel(croqui)
    stack = QUndoStack()
    overpass_erro = ClienteOverpassFake(simular_erro=RuntimeError("Overpass indisponível"))
    sat_fake = ProvedorTilesSateliteFake()
    avisos_exibidos: list[str] = []

    def _rejeitar_dlg(dlg: Any) -> bool:
        dlg.reject()
        return False

    def _salvar_url(valor: str) -> Any:
        def _exec(dlg: Any) -> bool:
            dlg.campo_url.setText(valor)
            dlg.btn_salvar.click()
            return True

        return _exec

    widget = WidgetEditorNavegacao(
        model=model,
        undo_stack=stack,
        cliente_overpass=overpass_erro,
        cliente_terrarium=ClienteTerrariumFake(),
        provedor_satelite=sat_fake,
        executor_dialogo_satelite=_rejeitar_dlg,
        executor_dialogo_progresso=_aceitar_dialogo_progresso_quando_concluir,
        notificador_aviso=avisos_exibidos.append,
        margem_metros_base=100.0,
    )
    qtbot.addWidget(widget)

    # 1. Cancelar diálogo de fonte personalizada preserva Bing; salvar fonte com satélite desligado ativa a camada
    widget.btn_configurar_satelite.click()
    assert sat_fake.usa_fonte_padrao_bing() is True
    assert widget.chk_camada_satelite.isChecked() is False

    widget.configurar_fonte_satelite(
        executor_dialogo=_salvar_url("http://127.0.0.1:9000/tiles/{z}/{x}/{y}.png")
    )
    assert sat_fake.usa_fonte_padrao_bing() is False
    assert widget.chk_camada_satelite.isChecked() is True

    # 2. Abre Conflitos e Setores automaticamente quando há pendências
    widget.aplicar_contexto("page:navegacao")
    assert widget.secao_conflitos.esta_expandida is True
    assert widget.secao_setores.esta_expandida is True
    assert any(
        "Ilhado" in widget.lista_setores.item(i).text() for i in range(widget.lista_setores.count())
    )
    widget.lista_setores.itemClicked.emit(widget.lista_setores.item(1))  # Sem Destino
    assert widget.lista_conflitos.count() == 1
    widget.lista_conflitos.setCurrentRow(0)
    assert widget.campo_conflito_titulo.text() == "Ilhado"
    widget.btn_consolidar_conflito.click()
    assert widget.lista_conflitos.count() == 0
    assert widget.secao_conflitos.esta_expandida is False

    # 3. Sincronização com erro do Overpass no diálogo modal sinaliza falha sem empilhar Undo
    falhas: list[str] = []
    widget.sincronizacao_falhou.connect(falhas.append)
    contagem_undo_antes = stack.count()
    widget.btn_sincronizar_base.click()
    assert len(falhas) == 1
    assert stack.count() == contagem_undo_antes

    # 4. Cobertura de croqui sem coordenadas/trilhas + executores modais padrão (sem monkeypatch)
    from PySide6.QtWidgets import QApplication
    from PySide6.QtWidgets import QDialog as _QDialog

    avisos_vazio: list[str] = []
    falhas_vazio: list[str] = []
    w_vazio = WidgetEditorNavegacao(
        model=CroquiModel(croqui_pb2.Croqui()),
        undo_stack=QUndoStack(),
        provedor_satelite=ProvedorTilesSateliteFake(),
        notificador_aviso=avisos_vazio.append,
    )
    qtbot.addWidget(w_vazio)
    w_vazio.sincronizacao_falhou.connect(falhas_vazio.append)
    w_vazio.btn_consolidar_conflito.click()
    w_vazio.btn_sincronizar_base.click()
    assert len(avisos_vazio) == 1
    assert len(falhas_vazio) == 1

    croqui_padrao = croqui_pb2.Croqui(id="padrao", nome="Padrao", uid="croquiPadrao001")
    croqui_padrao.localizacao.latitude = -200800000
    croqui_padrao.localizacao.longitude = -443200000
    w_padrao = WidgetEditorNavegacao(
        model=CroquiModel(croqui_padrao),
        undo_stack=QUndoStack(),
        cliente_overpass=ClienteOverpassFake(),
        cliente_terrarium=ClienteTerrariumFake(),
        provedor_satelite=ProvedorTilesSateliteFake(),
        margem_metros_base=80.0,
    )
    qtbot.addWidget(w_padrao)

    def _rejeitar_modal_ativo() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, _QDialog):
            modal.reject()

    QTimer.singleShot(15, _rejeitar_modal_ativo)
    w_padrao.btn_configurar_satelite.click()

    def _concluir_modal_ativo() -> None:
        modal: Any = QApplication.activeModalWidget()
        if modal is not None and hasattr(modal, "btn_concluir") and modal.btn_concluir.isEnabled():
            modal.btn_concluir.click()
        else:
            QTimer.singleShot(15, _concluir_modal_ativo)

    QTimer.singleShot(15, _concluir_modal_ativo)
    w_padrao.btn_sincronizar_base.click()

    from editor.commands.comandos_protobuf import CmdAdicionarRepeated

    novo_sg = croqui_pb2.SetorOuGrupo()
    novo_sg.setor.conteudo.nome = "Setor Novo Dinâmico"
    stack.push(
        CmdAdicionarRepeated(
            model=model,
            alvo="",
            campo_nome="setores_ou_grupos",
            index=2,
            valor=novo_sg,
        )
    )
    assert widget.lista_setores.count() == 3

    w_padrao.encerrar_recursos()
    w_vazio.encerrar_recursos()
    widget.encerrar_recursos()


def test_widget_editor_navegacao_libera_sem_ciclos_com_notificador_padrao_e_undo_stack(
    qapp: Any,
) -> None:
    """
    Garante que WidgetEditorNavegacao com notificador padrão e comandos empilhados na
    QUndoStack não retém ciclos de referência nem corrompe o heap durante GC após
    encerrar_recursos() e deleteLater().
    """
    import gc
    import weakref

    from PySide6.QtCore import QCoreApplication, QEvent

    def _criar_e_descartar() -> tuple[weakref.ref[Any], weakref.ref[Any]]:
        croqui = croqui_pb2.Croqui(id="ciclo", nome="Ciclo", uid="croquiCiclo0001")
        croqui.localizacao.latitude = -200800000
        croqui.localizacao.longitude = -443200000
        model = CroquiModel(croqui)
        stack = QUndoStack()
        w = WidgetEditorNavegacao(
            model=model,
            undo_stack=stack,
            provedor_satelite=ProvedorTilesSateliteFake(),
        )
        w.controller.aplicar_base_vetorial_sincronizada(croqui_pb2.BaseContextoVetorial(versao=1))
        assert stack.count() == 1
        ref_w: weakref.ref[Any] = weakref.ref(w)
        ref_s: weakref.ref[Any] = weakref.ref(stack)
        w.encerrar_recursos()
        w.close()
        w.deleteLater()
        QCoreApplication.sendPostedEvents(None, int(QEvent.Type.DeferredDelete))
        qapp.processEvents()
        return ref_w, ref_s

    ref_widget, ref_stack = _criar_e_descartar()
    assert ref_widget() is None
    assert ref_stack() is None
    gc.collect()


def test_widget_editor_navegacao_notificador_padrao_e_seletor_gpx_via_provedor_dialogos(
    qtbot: Any,
    tmp_path: Path,
) -> None:
    """Exercita o aviso padrão de base sem pontos e o seletor GPX via provedor de diálogos fake."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from editor.views.dialogos.dialogo_wizard_integracao_gpx import DialogoWizardIntegracaoGpx
    from editor.views.dialogos_sistema_fake import usar_dialogos_sistema_fake

    croqui = croqui_pb2.Croqui(id="sem_pontos", nome="Sem Pontos", uid="croquiSemPts01")
    model = CroquiModel(croqui)
    stack = QUndoStack()
    widget = WidgetEditorNavegacao(
        model=model,
        undo_stack=stack,
        provedor_satelite=ProvedorTilesSateliteFake(),
    )
    qtbot.addWidget(widget)

    falhas: list[str] = []
    widget.sincronizacao_falhou.connect(falhas.append)

    with usar_dialogos_sistema_fake() as provedor:
        widget.iniciar_sincronizacao_base()
        assert len(provedor.avisos) == 1
        assert "Cadastre a localização" in provedor.avisos[0].mensagem
        assert len(falhas) == 1

    # Cancelamento no seletor GPX (lista vazia) não abre o wizard
    with usar_dialogos_sistema_fake() as provedor:
        provedor.enfileirar_arquivos_abrir([])
        widget.btn_importar_gpx.click()

    # Seleção de um arquivo GPX real abre o DialogoWizardIntegracaoGpx
    gpx = tmp_path / "trilha.gpx"
    gpx.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<gpx version="1.1"><trk><name>Acesso</name><trkseg>'
        '<trkpt lat="-20.0800" lon="-44.3200"></trkpt>'
        '<trkpt lat="-20.0810" lon="-44.3210"></trkpt>'
        "</trkseg></trk></gpx>",
        encoding="utf-8",
    )
    wizard_aberto = {"visto": False}
    timer = QTimer()
    timer.setInterval(15)

    def _fechar_wizard() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, DialogoWizardIntegracaoGpx):
            timer.stop()
            wizard_aberto["visto"] = True
            modal.reject()

    timer.timeout.connect(_fechar_wizard)
    timer.start()
    try:
        with usar_dialogos_sistema_fake() as provedor:
            provedor.enfileirar_arquivos_abrir([str(gpx)])
            widget.btn_importar_gpx.click()
            qtbot.waitUntil(lambda: wizard_aberto["visto"], timeout=3000)
    finally:
        timer.stop()
        widget.encerrar_recursos()
        widget.encerrar_recursos()
