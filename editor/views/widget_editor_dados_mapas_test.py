# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from PySide6.QtCore import QEvent
from PySide6.QtGui import QFocusEvent, QUndoStack
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton

from aresta_api.proto.generated import croqui_pb2
from aresta_api.proto.generated.croqui_pb2 import Croqui
from editor.controllers.croqui_controller import CroquiController
from editor.models.croqui_model import CroquiModel
from editor.models.referencias_util import resolver_caminho_referencia
from editor.views.tree_view_adapter import ProtobufNode
from editor.views.widget_editor_dados import WidgetColapsavel, WidgetFormularioPadrao


def test_croqui_renders_mapas_gerais_inline(qtbot):
    croqui = Croqui()
    croqui.nome = "Gruta da Lapinha"
    croqui.mapas_gerais.conteudo.mapas.add().caminho_imagem_mapa = "mapa1.webp"

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetFormularioPadrao(model=model, controller=controller)
    qtbot.addWidget(widget)

    croqui_ro = model.obter_croqui_readonly()
    no_croqui = ProtobufNode(name="Croqui", message=croqui_ro, descriptor=Croqui.DESCRIPTOR)
    widget.load_node(no_croqui)

    found_mapas_gerais = any(
        "Mapas gerais" in label.text() or "Mapas Gerais" in label.text()
        for label in widget.findChildren(QLabel)
    )

    assert found_mapas_gerais, (
        "Label 'Mapas gerais' not found inside Croqui, so the field is being skipped"
    )


def test_verify_mapas_gerais_path(qtbot):
    croqui = Croqui()
    croqui.nome = "Gruta da Lapinha"
    croqui.mapas_gerais.conteudo.mapas.add().caminho_imagem_mapa = "mapa1.webp"

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetFormularioPadrao(model=model, controller=controller)
    qtbot.addWidget(widget)

    focos_recebidos: list[str] = []
    model.foco_requisitado.connect(focos_recebidos.append)

    croqui_ro = model.obter_croqui_readonly()
    no_croqui = ProtobufNode(name="Croqui", message=croqui_ro, descriptor=Croqui.DESCRIPTOR)
    widget.load_node(no_croqui)

    for colapsavel in widget.findChildren(WidgetColapsavel):
        colapsavel.toggle_button.setChecked(True)  # força lazy loading se recolhido

    clicou = False
    for btn in widget.findChildren(QPushButton):
        if btn.text() == "Abrir no Editor de Mapas":
            btn.click()
            clicou = True
            break

    assert clicou, "Botão 'Abrir no Editor de Mapas' não encontrado"
    assert controller.contexto_atual_path is not None, "Button was not clicked or path not emitted"
    assert controller.contexto_atual_path.startswith("page:mapas/node:Croqui")
    assert focos_recebidos == [controller.contexto_atual_path]


def test_integracao_renomear_escalada_com_sincronizacao_mapas_e_sessao_foco(qtbot):
    """
    Teste de integração ponta-a-ponta (Princípios II, V e VII):
    1. Usuário digita no QLineEdit de nome da escalada no formulário de dados.
    2. Sincronização automática com referências em mapas em tempo real.
    3. Digitação contínua mescla no mesmo passo de histórico (count == 1).
    4. Um único Undo desfaz toda a digitação e retorna tanto a escalada quanto referências ao original.
    5. Um Redo reaplica a edição.
    6. Ao perder e retomar foco, inicia nova sessão (novo session_id).
    7. Referência adicionada entre sessões é encontrada na nova busca limpa e sincronizada.
    8. Undos em cascata respeitam o isolamento de sessões.
    """
    # 1. Configuração do modelo e dados
    croqui = croqui_pb2.Croqui(nome="Pedra do Baú")
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.nome = "Bauzinho"
    setor.uid = "setor_bauzinho_uid"

    via = setor.escaladas.add()
    via.uid = "via_normal_uid"
    via.via_esportiva.nome = "Via Normal"

    mapa_setor = setor.mapas.add()
    mapa_setor.referencias.add(alvo_uid="via_normal_uid", pontos_uids=["linha_1"])

    mapa_geral = croqui.mapas_gerais.conteudo.mapas.add()
    mapa_geral.referencias.add(alvo_uid="via_normal_uid", pontos_uids=["poi_geral"])

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    # 2. Carrega a escalada no formulário de dados
    form = WidgetFormularioPadrao(model=model, controller=controller)
    qtbot.addWidget(form)
    proxy_via = (
        model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.escaladas[0].via_esportiva
    )
    proxy_ref_setor = (
        model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0].referencias[0]
    )
    proxy_ref_geral = model.obter_croqui_readonly().mapas_gerais.conteudo.mapas[0].referencias[0]

    no_via = ProtobufNode(
        name="Via Normal",
        message=proxy_via,
        descriptor=croqui_pb2.ViaEsportiva.DESCRIPTOR,
    )
    form.load_node(no_via)

    # Localiza o QLineEdit do campo "nome"
    campo_nome = None
    for le in form.findChildren(QLineEdit):
        if le.property("protobuf_field") == "nome":
            campo_nome = le
            break

    assert campo_nome is not None, "QLineEdit para campo nome não encontrado"
    assert campo_nome.text() == "Via Normal"

    # 3. Simula digitação contínua dentro da mesma sessão de foco
    campo_nome.setText("Via Normal ")
    campo_nome.setText("Via Normal D")
    campo_nome.setText("Via Normal Direta")

    # Verifica mesclagem em 1 único comando no histórico
    assert undo_stack.count() == 1
    assert proxy_via.nome == "Via Normal Direta"
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref_setor)
        == "Bauzinho > Via Normal Direta"
    )
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref_geral)
        == "Bauzinho > Via Normal Direta"
    )

    # 4. Undo único reverte tudo ao estado original
    undo_stack.undo()
    assert undo_stack.index() == 0
    assert proxy_via.nome == "Via Normal"
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref_setor)
        == "Bauzinho > Via Normal"
    )
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref_geral)
        == "Bauzinho > Via Normal"
    )

    # 5. Redo reaplica a edição consolidada
    undo_stack.redo()
    assert undo_stack.index() == 1
    assert proxy_via.nome == "Via Normal Direta"
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref_setor)
        == "Bauzinho > Via Normal Direta"
    )
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref_geral)
        == "Bauzinho > Via Normal Direta"
    )

    # 6. Simula perda e retomada de foco (início de nova sessão de foco)
    evento_focus_out = QFocusEvent(QEvent.Type.FocusOut)
    QApplication.sendEvent(campo_nome, evento_focus_out)

    evento_focus_in = QFocusEvent(QEvent.Type.FocusIn)
    QApplication.sendEvent(campo_nome, evento_focus_in)

    # 7. Usuário cria uma nova referência em outro mapa apontando para "Via Normal Direta"
    mapa_novo = setor.mapas.add()
    mapa_novo.referencias.add(alvo_uid="via_normal_uid", pontos_uids=["linha_nova"])
    proxy_ref_nova = (
        model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[1].referencias[0]
    )

    # 8. Digita nova alteração no campo com nova sessão de foco
    campo_nome.setText("Via Normal Direta Variante")

    # Deve ter criado um NOVO comando na pilha (count == 2) sem mesclar com a sessão anterior
    assert undo_stack.count() == 2
    assert undo_stack.index() == 2
    assert proxy_via.nome == "Via Normal Direta Variante"
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref_setor)
        == "Bauzinho > Via Normal Direta Variante"
    )
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref_geral)
        == "Bauzinho > Via Normal Direta Variante"
    )
    # A nova referência descoberta na nova busca também foi atualizada!
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref_nova)
        == "Bauzinho > Via Normal Direta Variante"
    )

    # 9. Primeiro Undo desfaz a segunda sessão (volta para "Via Normal Direta")
    undo_stack.undo()
    assert undo_stack.index() == 1
    assert proxy_via.nome == "Via Normal Direta"
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref_setor)
        == "Bauzinho > Via Normal Direta"
    )
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref_geral)
        == "Bauzinho > Via Normal Direta"
    )
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref_nova)
        == "Bauzinho > Via Normal Direta"
    )

    # 10. Segundo Undo desfaz a primeira sessão (volta para "Via Normal")
    undo_stack.undo()
    assert undo_stack.index() == 0
    assert proxy_via.nome == "Via Normal"
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref_setor)
        == "Bauzinho > Via Normal"
    )
    assert (
        resolver_caminho_referencia(model.obter_croqui_readonly(), proxy_ref_geral)
        == "Bauzinho > Via Normal"
    )
