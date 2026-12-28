# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from aresta_api.proto.generated import croqui_pb2
from editor.views.widget_painel_referencias import PainelReferencias


def test_painel_referencias_sem_controller(qapp):
    """[TDD] Verifica se o PainelReferencias não falha ao ser utilizado sem um MapasController (modo standalone)."""
    painel = PainelReferencias(None)

    mapa = croqui_pb2.Mapa()
    ref = mapa.referencias.add()
    ref.alvo_uid = "Grupo Teste"

    painel.carregar_mapa(mapa)

    # Simula clicar em adicionar via botão real (não deve falhar, simplesmente ignora)
    painel.btn_add.click()

    # Simula clicar em remover via botão real (não deve falhar, simplesmente ignora)
    card = painel.layout_cards.itemAt(0).widget()
    card.btn_remover.click()

    assert painel.layout_cards.count() == 1


def test_emit_iniciar_modo_linkagem_com_readonly_proxy(qapp):
    """[TDD] Verifica se o PyQt não dá TypeError ao emitir a referência empacotada no ReadOnlyProxy."""
    painel = PainelReferencias(None)

    from editor.models.readonly_proxy import ReadOnlyProxy

    mapa = croqui_pb2.Mapa()
    ref = mapa.referencias.add()
    ref.alvo_uid = "Grupo Teste"

    proxy_mapa = ReadOnlyProxy(mapa)
    painel.carregar_mapa(proxy_mapa)

    sinais = []
    painel.iniciar_modo_linkagem.connect(lambda idx, r: sinais.append((idx, r)))

    card = painel.layout_cards.itemAt(0).widget()
    card.btn_linkar.setChecked(True)

    assert len(sinais) == 1
    assert sinais[0][0] == 0
    assert sinais[0][1].alvo_uid == "Grupo Teste"


def test_card_texto_dinamico_e_botao_remover(qapp):
    """[TDD] Verifica se botões de câmera mudam de estado se existe ajuste de câmera."""
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_painel_referencias import PainelReferencias

    painel = PainelReferencias(None)

    mapa = croqui_pb2.Mapa()
    ref1 = mapa.referencias.add()  # Sem câmera
    ref2 = mapa.referencias.add()  # Com câmera
    ref2.ajuste_de_camera.zoom = 2.0

    painel.carregar_mapa(ReadOnlyProxy(mapa))

    card1 = painel.layout_cards.itemAt(0).widget()
    card2 = painel.layout_cards.itemAt(1).widget()

    # Card 1: Sem câmera
    assert "Adicionar" in card1.btn_camera.text()
    assert getattr(card1, "btn_remover_camera", None) is None or card1.btn_remover_camera.isHidden()

    # Card 2: Com câmera
    assert "Modificar" in card2.btn_camera.text()
    assert getattr(card2, "btn_remover_camera", None) is not None
    assert not card2.btn_remover_camera.isHidden()


def test_hover_in_envia_referencia(qapp):
    """[TDD] Verifica se hover_in emite a referência inteira, não só os IDs."""
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_painel_referencias import PainelReferencias

    painel = PainelReferencias(None)
    mapa = croqui_pb2.Mapa()
    ref = mapa.referencias.add()
    ref.alvo_uid = "Hover Test"

    painel.carregar_mapa(ReadOnlyProxy(mapa))
    card = painel.layout_cards.itemAt(0).widget()

    sinais = []
    painel.destacar_pois.connect(lambda r: sinais.append(r))

    card.enterEvent(None)

    assert len(sinais) == 1
    # O sinal recebido deve ser o proxy da referência, que tem .alvo_uid
    assert sinais[0].alvo_uid == "Hover Test"


def test_botoes_layout(qapp):
    """[TDD] Verifica se o botão de remover referência tem o texto correto."""
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_painel_referencias import PainelReferencias

    painel = PainelReferencias(None)
    mapa = croqui_pb2.Mapa()
    mapa.referencias.add()

    painel.carregar_mapa(ReadOnlyProxy(mapa))
    card = painel.layout_cards.itemAt(0).widget()

    assert card.btn_remover.toolTip().strip() == "Excluir Referência"
    assert card.btn_remover.text().strip() == ""


def test_btn_remover_click(qapp):
    """[TDD] Verifica se o clique na lixeira remove a referência via MapasController real."""
    from PySide6.QtGui import QUndoStack

    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel

    croqui = croqui_pb2.Croqui()
    mapa = croqui.mapas_gerais.conteudo.mapas.add()
    mapa.referencias.add(alvo_uid="uid_alvo_1")

    model = CroquiModel(croqui)
    controller = MapasController(model, QUndoStack())
    painel = PainelReferencias(controller)
    painel.carregar_mapa(model.obter_croqui_readonly().mapas_gerais.conteudo.mapas[0])

    card = painel.layout_cards.itemAt(0).widget()
    card.btn_remover.click()
    assert len(mapa.referencias) == 0


def test_excluir_referencia_limpa_modos_ativos(qapp):
    """[TDD] Verifica se ao excluir uma referência, os modos câmera e linkagem são cancelados."""
    from PySide6.QtGui import QUndoStack

    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel

    croqui = croqui_pb2.Croqui()
    mapa = croqui.mapas_gerais.conteudo.mapas.add()
    mapa.referencias.add(alvo_uid="uid_alvo_1")

    model = CroquiModel(croqui)
    controller = MapasController(model, QUndoStack())
    painel = PainelReferencias(controller)
    painel.carregar_mapa(model.obter_croqui_readonly().mapas_gerais.conteudo.mapas[0])

    card = painel.layout_cards.itemAt(0).widget()
    card.btn_vincular.setChecked(True)
    assert painel.btn_ativo_link is not None

    card.btn_remover.click()
    assert painel.btn_ativo_link is None
    assert painel.btn_ativo_camera is None


def test_card_referencia_nao_tem_texto_referencia_x_e_tem_botao_lapis(qapp):
    """[TDD] Verifica se o card não exibe Referência X e se tem o botão de lápis para editar o alvo."""
    from aresta_api.proto.generated import croqui_pb2
    from editor.views.widget_painel_referencias import CardReferencia

    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    sg.grupo.conteudo.nome = "meu_mapa"
    sg.grupo.conteudo.uid = "uid_meu_mapa"
    ref = croqui_pb2.Mapa.Referencia(alvo_uid="uid_meu_mapa")
    card = CardReferencia(ref, 0, root_croqui=croqui)

    # Não deve ter 'Referência' no label, só o nome do alvo
    # A UI vai ter apenas <b>meu_mapa</b> e o botão.
    assert "Referência" not in card.label_titulo.text()
    assert getattr(card, "btn_editar_alvo", None) is not None
    assert card.btn_editar_alvo.toolTip() == "Editar Referência"


def test_adicionar_referencia_recusa_duplicada(qapp):
    """[TDD] Verifica se adicionar referência recusa caso o alvo já exista."""
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QApplication

    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_busca_referencia import DialogoBuscaReferencia
    from editor.views.dialogos_sistema_fake import usar_dialogos_sistema_fake

    croqui = croqui_pb2.Croqui()
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.nome = "Setor Alvo"
    setor.uid = "uid_meu_alvo"
    mapa = setor.mapas.add()
    mapa.referencias.add(alvo_uid="uid_meu_alvo")

    model = CroquiModel(croqui)
    controller = MapasController(model, QUndoStack())
    painel = PainelReferencias(controller)
    painel.carregar_mapa(model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0])

    def _selecionar_e_aceitar() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, DialogoBuscaReferencia):
            modal.lista_resultados.setCurrentRow(0)
            modal.accept()

    with usar_dialogos_sistema_fake() as dialogos:
        QTimer.singleShot(15, _selecionar_e_aceitar)
        painel.btn_add.click()
        assert len(dialogos.avisos) == 1
        assert "já existe" in dialogos.avisos[0].mensagem
    assert len(mapa.referencias) == 1


def test_editar_referencia_altera_alvo_e_recusa_duplicada(qapp):
    """[TDD] Verifica se editar a referência atualiza o alvo e recusa se houver duplicata."""
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QApplication

    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_busca_referencia import DialogoBuscaReferencia
    from editor.views.dialogos_sistema_fake import usar_dialogos_sistema_fake

    croqui = croqui_pb2.Croqui()
    s1 = croqui.setores_ou_grupos.add().setor.conteudo
    s1.nome = "Setor 1"
    s1.uid = "uid_alvo1"
    s2 = croqui.setores_ou_grupos.add().setor.conteudo
    s2.nome = "Setor 2"
    s2.uid = "uid_alvo2"
    s3 = croqui.setores_ou_grupos.add().setor.conteudo
    s3.nome = "Setor 3"
    s3.uid = "uid_alvo3"
    mapa = s1.mapas.add()
    mapa.referencias.add(alvo_uid="uid_alvo1")
    mapa.referencias.add(alvo_uid="uid_alvo2")

    model = CroquiModel(croqui)
    controller = MapasController(model, QUndoStack())
    painel = PainelReferencias(controller)
    proxy = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    painel.carregar_mapa(proxy)

    def _escolher_texto(termo: str) -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, DialogoBuscaReferencia):
            for i in range(modal.lista_resultados.count()):
                if termo in modal.lista_resultados.item(i).text():
                    modal.lista_resultados.setCurrentRow(i)
                    break
            modal.accept()

    card0 = painel.layout_cards.itemAt(0).widget()

    # 1. Tentar editar alvo1 para alvo2 (duplicada)
    with usar_dialogos_sistema_fake() as dialogos:
        QTimer.singleShot(15, lambda: _escolher_texto("Setor 2"))
        card0.btn_editar_alvo.click()
        assert len(dialogos.avisos) == 1
        assert mapa.referencias[0].alvo_uid == "uid_alvo1"

    # 2. Tentar editar alvo1 para alvo3 (sucesso)
    with usar_dialogos_sistema_fake() as dialogos:
        QTimer.singleShot(15, lambda: _escolher_texto("Setor 3"))
        card0.btn_editar_alvo.click()
        assert dialogos.avisos == []
        assert mapa.referencias[0].alvo_uid == "uid_alvo3"


def test_card_referencia_exibe_preview_codenome_valido(qapp):
    """[TDD] Verifica se o CardReferencia exibe badge com o codenome (ex: 5-C) quando há nós identificadores."""
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_painel_referencias import PainelReferencias

    mapa = croqui_pb2.Mapa()
    p1 = mapa.pontos_de_interesse.add()
    p1.uid = "linha_1"
    m1 = p1.linha.compilado.marcadores.add()
    m1.tipo = croqui_pb2.NoTrajeto.TipoNo.CIRCULO_IDENTIFICADOR
    m1.rotulo = "5"

    p2 = mapa.pontos_de_interesse.add()
    p2.uid = "linha_2"
    m2 = p2.linha.compilado.marcadores.add()
    m2.tipo = croqui_pb2.NoTrajeto.TipoNo.FIM_TOP
    m2.rotulo = "C"

    ref = mapa.referencias.add()
    ref.alvo_uid = "Via Teste"
    ref.pontos_uids.extend(["linha_1", "linha_2"])

    painel = PainelReferencias(None)
    painel.carregar_mapa(ReadOnlyProxy(mapa))

    card = painel.layout_cards.itemAt(0).widget()
    assert hasattr(card, "lbl_preview")
    assert "5-C" in card.lbl_preview.text()


def test_card_referencia_exibe_aviso_sem_rotulo(qapp):
    """[TDD] Verifica se o CardReferencia exibe indicativo de aviso quando a referência não possui identificador."""
    from editor.models.readonly_proxy import ReadOnlyProxy
    from editor.views.widget_painel_referencias import PainelReferencias

    mapa = croqui_pb2.Mapa()
    p = mapa.pontos_de_interesse.add()
    p.uid = "linha_sem_no"
    n = p.linha.conteudo.nos.add()
    n.tipo = croqui_pb2.NoTrajeto.TipoNo.PASSAGEM

    ref = mapa.referencias.add()
    ref.alvo_uid = "Via Sem Rotulo"
    ref.pontos_uids.append("linha_sem_no")

    painel = PainelReferencias(None)
    painel.carregar_mapa(ReadOnlyProxy(mapa))

    card = painel.layout_cards.itemAt(0).widget()
    assert hasattr(card, "lbl_preview")
    assert "Sem rótulo" in card.lbl_preview.text()


def test_card_referencia_botao_inverter_chama_alterar_referencia(qapp):
    """[TDD] Verifica se o clique em Inverter Ordem inverte os IDs via MapasController real."""
    from PySide6.QtGui import QUndoStack

    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel

    croqui = croqui_pb2.Croqui()
    mapa = croqui.mapas_gerais.conteudo.mapas.add()
    ref = mapa.referencias.add()
    ref.alvo_uid = "Via Teste"
    ref.pontos_uids.extend(["linha_21", "linha_18", "linha_9", "linha_16", "linha_12"])

    model = CroquiModel(croqui)
    controller = MapasController(model, QUndoStack())
    painel = PainelReferencias(controller)
    proxy = model.obter_croqui_readonly().mapas_gerais.conteudo.mapas[0]
    painel.carregar_mapa(proxy)

    card = painel.layout_cards.itemAt(0).widget()
    assert hasattr(card, "btn_inverter")

    card.btn_inverter.click()
    assert list(mapa.referencias[0].pontos_uids) == [
        "linha_12",
        "linha_16",
        "linha_9",
        "linha_18",
        "linha_21",
    ]


def test_inversao_ids_reversibilidade_undo_redo(qapp):
    """[TDD] Verifica a reversibilidade total (Undo/Redo) da inversão de IDs com MapasController real."""
    from PySide6.QtGui import QUndoStack

    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_painel_referencias import PainelReferencias

    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    mapa = sg.setor.conteudo.mapas.add()

    p1 = mapa.pontos_de_interesse.add()
    p1.uid = "seg_a"
    m1 = p1.linha.compilado.marcadores.add()
    m1.tipo = croqui_pb2.NoTrajeto.TipoNo.CIRCULO_IDENTIFICADOR
    m1.rotulo = "1"

    p2 = mapa.pontos_de_interesse.add()
    p2.uid = "seg_b"
    m2 = p2.linha.compilado.marcadores.add()
    m2.tipo = croqui_pb2.NoTrajeto.TipoNo.FIM_TOP
    m2.rotulo = "TOP"

    ref = mapa.referencias.add()
    ref.alvo_uid = "Via Reversivel"
    ref.pontos_uids.extend(["seg_a", "seg_b"])

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = MapasController(model, undo_stack)
    painel = PainelReferencias(controller)

    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    painel.carregar_mapa(proxy_mapa)

    card = painel.layout_cards.itemAt(0).widget()
    assert "1-TOP" in card.lbl_preview.text()

    # 1. Clicar em inverter
    card.btn_inverter.click()

    # Atualiza painel com o proxy modificado
    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    painel.carregar_mapa(proxy_mapa)
    card = painel.layout_cards.itemAt(0).widget()
    assert list(proxy_mapa.referencias[0].pontos_uids) == ["seg_b", "seg_a"]
    assert "TOP-1" in card.lbl_preview.text()

    # 2. Desfazer (Undo)
    undo_stack.undo()
    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    painel.carregar_mapa(proxy_mapa)
    card = painel.layout_cards.itemAt(0).widget()
    assert list(proxy_mapa.referencias[0].pontos_uids) == ["seg_a", "seg_b"]
    assert "1-TOP" in card.lbl_preview.text()

    # 3. Refazer (Redo)
    undo_stack.redo()
    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    painel.carregar_mapa(proxy_mapa)
    card = painel.layout_cards.itemAt(0).widget()
    assert list(proxy_mapa.referencias[0].pontos_uids) == ["seg_b", "seg_a"]
    assert "TOP-1" in card.lbl_preview.text()


def test_ao_clicar_inverter_ids_sem_controller(qapp):
    """Verifica que clicar em Inverter Ordem sem controller não lança exceção nem altera a lista."""
    from editor.views.widget_painel_referencias import PainelReferencias

    painel = PainelReferencias(None)
    mapa = croqui_pb2.Mapa()
    ref = mapa.referencias.add()
    ref.pontos_uids.extend(["seg_1", "seg_2"])
    painel.carregar_mapa(mapa)

    card = painel.layout_cards.itemAt(0).widget()
    card.btn_inverter.click()
    assert list(mapa.referencias[0].pontos_uids) == ["seg_1", "seg_2"]


def test_card_referencia_possui_estilo_qtooltip(qapp):
    """[TDD] Garante que CardReferencia possui regra de estilo para QToolTip com fundo claro e texto escuro."""
    from editor.views.widget_painel_referencias import CardReferencia

    ref = croqui_pb2.Mapa.Referencia()
    card = CardReferencia(ref, 0)
    estilo = card.styleSheet()
    assert "QToolTip" in estilo
    assert "background-color" in estilo
    assert "color" in estilo


def test_atualizar_previews_atualiza_cards(qapp):
    """[TDD] Garante que atualizar_previews atualiza o texto do badge sem recriar os widgets."""
    from editor.views.widget_painel_referencias import PainelReferencias

    mapa = croqui_pb2.Mapa()
    p1 = mapa.pontos_de_interesse.add()
    p1.uid = "p1"
    p1.rotulo = "1"
    p1.circulo.x = 100
    p1.circulo.y = 100
    p1.circulo.raio = 10

    ref = mapa.referencias.add()
    ref.alvo_uid = "Via Teste"
    ref.pontos_uids.append("p1")

    painel = PainelReferencias(None)
    painel.carregar_mapa(mapa)

    card = painel.layout_cards.itemAt(0).widget()
    assert "Codenome: <b>[ 1 ]</b>" in card.lbl_preview.text()

    # Altera label do POI
    p1.rotulo = "2"
    painel.atualizar_previews()
    assert "Codenome: <b>[ 2 ]</b>" in card.lbl_preview.text()

    # Remove rótulo
    p1.ClearField("rotulo")
    painel.atualizar_previews()
    assert "⚠️ Sem rótulo" in card.lbl_preview.text()


def test_card_referencia_clique_define_selecionado_e_emite_sinais(qapp):
    """[TDD] Garante que clicar no CardReferencia seleciona o card, emite referencia_selecionada e toggle emite referencia_desmarcada."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    from editor.views.widget_painel_referencias import PainelReferencias

    painel = PainelReferencias(None)
    mapa = croqui_pb2.Mapa()
    ref1 = mapa.referencias.add()
    ref1.alvo_uid = "Grupo 1"
    ref2 = mapa.referencias.add()
    ref2.alvo_uid = "Grupo 2"

    painel.carregar_mapa(mapa)

    sinais_selecao = []
    sinais_desmarcacao = []
    painel.referencia_selecionada.connect(lambda idx, r: sinais_selecao.append((idx, r)))
    painel.referencia_desmarcada.connect(lambda: sinais_desmarcacao.append(True))

    card1 = painel.layout_cards.itemAt(0).widget()
    card2 = painel.layout_cards.itemAt(1).widget()

    assert not card1.selecionado
    assert not card2.selecionado

    # 1. Clique com botão esquerdo no Card 1
    ev_press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(10, 10),
        QPointF(10, 10),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    card1.mousePressEvent(ev_press)

    assert card1.selecionado
    assert not card2.selecionado
    assert len(sinais_selecao) == 1
    assert sinais_selecao[0][0] == 0
    assert sinais_selecao[0][1].alvo_uid == "Grupo 1"
    assert len(sinais_desmarcacao) == 0

    # 2. Clique no Card 2 desmarca Card 1 e seleciona Card 2
    ev_press2 = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(10, 10),
        QPointF(10, 10),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    card2.mousePressEvent(ev_press2)

    assert not card1.selecionado
    assert card2.selecionado
    assert len(sinais_selecao) == 2
    assert sinais_selecao[1][0] == 1
    assert sinais_selecao[1][1].alvo_uid == "Grupo 2"

    # 3. Toggle: Clicar novamente no Card 2 selecionado desmarca
    card2.mousePressEvent(ev_press2)

    assert not card2.selecionado
    assert len(sinais_desmarcacao) == 1


def test_card_referencia_definir_selecionado_estilo(qapp):
    """[TDD] Verifica se o método definir_selecionado aplica cursor apontador e estilo visual de destaque."""
    from PySide6.QtCore import Qt

    from editor.views.widget_painel_referencias import CardReferencia

    ref = croqui_pb2.Mapa.Referencia()
    card = CardReferencia(ref, 0)

    assert not getattr(card, "selecionado", False)
    assert card.cursor().shape() == Qt.CursorShape.PointingHandCursor

    card.definir_selecionado(True)
    assert card.selecionado is True
    assert "#007bff" in card.styleSheet()

    card.definir_selecionado(False)
    assert card.selecionado is False
    assert "#007bff" not in card.styleSheet()


def test_selecionar_referencia_com_rolagem_e_preservacao_ao_atualizar(qapp):
    """[TDD] Verifica se selecionar_referencia seleciona o card e atualizar_cards preserva a seleção."""
    painel = PainelReferencias(None)
    mapa = croqui_pb2.Mapa()
    ref1 = mapa.referencias.add()
    ref1.alvo_uid = "Grupo 1"
    ref2 = mapa.referencias.add()
    ref2.alvo_uid = "Grupo 2"

    painel.carregar_mapa(mapa)

    sinais_emitidos = []
    painel.referencia_selecionada.connect(lambda idx, ref: sinais_emitidos.append((idx, ref)))

    # 1. Seleciona a referência 1 programaticamente
    painel.selecionar_referencia(1)

    assert painel.idx_card_selecionado == 1
    card1 = painel.layout_cards.itemAt(1).widget()
    assert card1.selecionado is True
    assert len(sinais_emitidos) == 1
    assert sinais_emitidos[0][0] == 1

    # 2. Chama atualizar_cards (reconstrução dos cards) e verifica se preserva a seleção
    painel.atualizar_cards()

    assert painel.idx_card_selecionado == 1
    novo_card1 = painel.layout_cards.itemAt(1).widget()
    assert novo_card1.selecionado is True

    # 3. Se o mapa agora tiver apenas 1 referência, o índice selecionado anterior (1) fica fora e deve ser resetado
    del mapa.referencias[1]
    painel.atualizar_cards()
    assert painel.idx_card_selecionado is None


def test_mouse_press_botao_direito_nao_seleciona(qapp):
    """[TDD] Garante que clicar com botão direito no CardReferencia não emite o sinal de clique de seleção."""
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    from editor.views.widget_painel_referencias import PainelReferencias

    painel = PainelReferencias(None)
    mapa = croqui_pb2.Mapa()
    ref = mapa.referencias.add()
    ref.alvo_uid = "Grupo Teste"
    painel.carregar_mapa(mapa)

    card = painel.layout_cards.itemAt(0).widget()
    sinais_clique = []
    card.clicado.connect(lambda idx: sinais_clique.append(idx))

    ev_direito = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(10, 10),
        QPointF(10, 10),
        Qt.MouseButton.RightButton,
        Qt.MouseButton.RightButton,
        Qt.KeyboardModifier.NoModifier,
    )
    card.mousePressEvent(ev_direito)

    assert len(sinais_clique) == 0


def test_confirmar_remover_ajusta_indice_selecionado(qapp):
    """[TDD] Verifica se ao remover um card, o índice selecionado é ajustado corretamente."""
    from editor.views.widget_painel_referencias import PainelReferencias

    painel = PainelReferencias(None)
    mapa = croqui_pb2.Mapa()
    for i in range(3):
        r = mapa.referencias.add()
        r.alvo_uid = f"Grupo {i}"
    painel.carregar_mapa(mapa)

    # Seleciona o card 2
    painel.selecionar_referencia(2)
    assert painel.idx_card_selecionado == 2

    # Remove o card 0 (anterior ao selecionado) via clique no botão da lixeira
    painel.layout_cards.itemAt(0).widget().btn_remover.click()
    assert painel.idx_card_selecionado == 1

    # Remove o próprio card selecionado (agora no índice 1) via clique no botão da lixeira
    painel.layout_cards.itemAt(1).widget().btn_remover.click()
    assert painel.idx_card_selecionado is None


def test_card_referencia_renomeacao_vincular_elementos_texto_e_tooltip(qapp):
    """[TDD 1.1] Verifica se o botão de vinculação possui o texto e tooltip em português brasileiro."""
    from editor.views.widget_painel_referencias import CardReferencia

    ref = croqui_pb2.Mapa.Referencia()
    card = CardReferencia(ref, 0)

    # Verifica tanto btn_vincular quanto btn_linkar (compatibilidade)
    assert hasattr(card, "btn_vincular")
    assert card.btn_vincular is card.btn_linkar
    assert "Vincular Elementos" in card.btn_vincular.text()
    assert (
        "Vincular ou desvincular elementos (pontos e trajetos) do mapa a esta referência"
        in card.btn_vincular.toolTip()
    )


def test_card_referencia_botao_vincular_toggle_texto_e_selecao_automatica(qapp):
    """[TDD 1.1] Verifica se ativar Vincular Elementos muda o texto para 'Vinculando...' e seleciona o card no painel."""
    painel = PainelReferencias(None)
    mapa = croqui_pb2.Mapa()
    ref = mapa.referencias.add()
    ref.alvo_uid = "Grupo Teste"
    painel.carregar_mapa(mapa)

    card = painel.layout_cards.itemAt(0).widget()
    assert "Vincular Elementos" in card.btn_vincular.text()
    assert painel.idx_card_selecionado is None

    # Ativa vinculação
    card.btn_vincular.setChecked(True)
    assert "Vinculando..." in card.btn_vincular.text()
    assert painel.idx_card_selecionado == 0
    assert card.selecionado is True

    # Desativa vinculação
    card.btn_vincular.setChecked(False)
    assert "Vincular Elementos" in card.btn_vincular.text()


def test_alternar_vinculacao_entre_cards_sincroniza_selecao_e_desativa_anterior(qapp):
    """[TDD 1.1] Verifica que ativar vinculação no card B seleciona B e desativa o modo no card A."""
    painel = PainelReferencias(None)
    mapa = croqui_pb2.Mapa()
    ref0 = mapa.referencias.add()
    ref0.alvo_uid = "Grupo 0"
    ref1 = mapa.referencias.add()
    ref1.alvo_uid = "Grupo 1"
    painel.carregar_mapa(mapa)

    card0 = painel.layout_cards.itemAt(0).widget()
    card1 = painel.layout_cards.itemAt(1).widget()

    card0.btn_vincular.setChecked(True)
    assert painel.idx_card_selecionado == 0
    assert card0.btn_vincular.isChecked() is True
    assert card1.btn_vincular.isChecked() is False

    # Agora ativa no card 1
    card1.btn_vincular.setChecked(True)
    assert painel.idx_card_selecionado == 1
    assert card1.btn_vincular.isChecked() is True
    assert card0.btn_vincular.isChecked() is False


def test_selecionar_referencia_desativa_vinculacao_de_card_anterior(qapp):
    """Verifica que chamar selecionar_referencia para outro card desativa a vinculação ativa do card anterior."""
    painel = PainelReferencias(None)
    mapa = croqui_pb2.Mapa()
    ref0 = mapa.referencias.add()
    ref0.alvo_uid = "Grupo 0"
    ref1 = mapa.referencias.add()
    ref1.alvo_uid = "Grupo 1"
    painel.carregar_mapa(mapa)

    card0 = painel.layout_cards.itemAt(0).widget()
    card1 = painel.layout_cards.itemAt(1).widget()

    card0.btn_vincular.setChecked(True)
    assert card0.btn_vincular.isChecked() is True

    # Seleciona o card 1 diretamente
    painel.selecionar_referencia(1)
    assert card0.btn_vincular.isChecked() is False
    assert painel.idx_card_selecionado == 1


def test_atualizar_cards_preserva_modo_vinculacao_ativo(qapp):
    """Verifica que atualizar_cards restaura o estado do botão de vinculação ativo."""
    painel = PainelReferencias(None)
    mapa = croqui_pb2.Mapa()
    ref0 = mapa.referencias.add()
    ref0.alvo_uid = "Grupo 0"
    painel.carregar_mapa(mapa)

    card0 = painel.layout_cards.itemAt(0).widget()
    card0.btn_vincular.setChecked(True)
    assert "Vinculando..." in card0.btn_vincular.text()

    # Atualiza cards e verifica se o estado é mantido
    painel.atualizar_cards()
    novo_card0 = painel.layout_cards.itemAt(0).widget()
    assert novo_card0.btn_vincular.isChecked() is True
    assert "Vinculando..." in novo_card0.btn_vincular.text()


def test_painel_referencias_reatividade_controller_e_model(qapp):
    """Verifica se definir mapas_controller ou croqui_model atualiza os nomes nos cards."""
    from PySide6.QtGui import QUndoStack

    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel

    croqui = croqui_pb2.Croqui(nome="Pico dos Sonhos")
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.nome = "Setor Sul"
    setor.uid = "uid_setor_sul"
    esc = setor.escaladas.add()
    esc.uid = "uid_esc1"
    esc.via_esportiva.nome = "Fenda Infinita"

    mapa = croqui_pb2.Mapa()
    ref = mapa.referencias.add()
    ref.alvo_uid = "uid_esc1"

    painel = PainelReferencias(None)
    painel.carregar_mapa(mapa)

    card = painel.layout_cards.itemAt(0).widget()
    assert "Referência Inválida" in card.label_titulo.text()

    # Agora define o croqui_model
    model = CroquiModel(croqui)
    painel.croqui_model = model

    card_atualizado = painel.layout_cards.itemAt(0).widget()
    assert "Fenda Infinita" in card_atualizado.label_titulo.text()
    assert "Setor Sul > Fenda Infinita" in card_atualizado.label_titulo.text()

    # Testa também via mapas_controller real
    painel_com_ctrl = PainelReferencias(None)
    painel_com_ctrl.carregar_mapa(mapa)
    controller_real = MapasController(model, QUndoStack())
    painel_com_ctrl.mapas_controller = controller_real
    card_ctrl = painel_com_ctrl.layout_cards.itemAt(0).widget()
    assert "Setor Sul > Fenda Infinita" in card_ctrl.label_titulo.text()


def test_widget_editor_mapas_propaga_controller_ao_painel(qapp):
    """Verifica que definir mapas_controller ou croqui_model no WidgetEditorMapas propaga para painel_referencias."""
    from PySide6.QtGui import QUndoStack

    from editor.controllers.croqui_controller import CroquiController
    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_mapas import WidgetEditorMapas

    croqui = croqui_pb2.Croqui()
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    widget = WidgetEditorMapas(standalone=True)

    mapas_ctrl = MapasController(model, undo_stack)
    croqui_ctrl = CroquiController(model, undo_stack)
    widget.mapas_controller = mapas_ctrl

    assert widget.painel_referencias.mapas_controller is mapas_ctrl
    assert widget.painel_referencias.croqui_model is model

    widget.croqui_model = model
    assert widget.painel_referencias.croqui_model is model

    widget.croqui_controller = croqui_ctrl
    assert widget.croqui_controller is croqui_ctrl


def test_referenciar_escalada_setor_e_grupo_recem_adicionados_sem_salvar(qapp):
    """
    Valida que entidades (Grupo, Setor e Escalada) recém-adicionadas via comandos
    do editor sem salvar no disco recebem UID imediatamente e podem ser selecionadas
    no DialogoBuscaReferencia e exibidas no PainelReferencias sem 'Referência Inválida'.
    """
    from PySide6.QtGui import QUndoStack

    from editor.controllers.croqui_controller import CroquiController
    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_busca_referencia import DialogoBuscaReferencia
    from scripts.gerenciar_uids_lib import validar_uid

    croqui = croqui_pb2.Croqui(uid="crq_sem_salvar", nome="Croqui Em Memória")
    mapa = croqui.mapas_gerais.conteudo.mapas.add(caminho_imagem_mapa="imagens/geral.webp")

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    croqui_ctrl = CroquiController(model, undo_stack)
    mapas_ctrl = MapasController(model, undo_stack)

    # 1. Adiciona Grupo sem UID prévio (como faz WidgetEditorDados)
    sg_grupo = croqui_pb2.SetorOuGrupo()
    sg_grupo.grupo.conteudo.nome = "Vale Oculto"
    assert sg_grupo.grupo.conteudo.uid == ""
    croqui_ctrl.adicionar_repeated(croqui, "setores_ou_grupos", 0, sg_grupo)
    grupo_adicionado = croqui.setores_ou_grupos[0].grupo.conteudo
    assert validar_uid(grupo_adicionado.uid)

    # 2. Adiciona Setor dentro do Grupo sem UID prévio
    arq_setor = croqui_pb2.ArquivoSetor()
    arq_setor.conteudo.nome = "Parede Sul"
    assert arq_setor.conteudo.uid == ""
    croqui_ctrl.adicionar_repeated(grupo_adicionado, "setores", 0, arq_setor)
    setor_adicionado = grupo_adicionado.setores[0].conteudo
    assert validar_uid(setor_adicionado.uid)

    # 3. Adiciona Escalada dentro do Setor sem UID prévio
    nova_via = croqui_pb2.Escalada()
    nova_via.via_esportiva.nome = "Fenda Nova"
    assert nova_via.uid == ""
    croqui_ctrl.adicionar_repeated(setor_adicionado, "escaladas", 0, nova_via)
    via_adicionada = setor_adicionado.escaladas[0]
    assert validar_uid(via_adicionada.uid)

    # 4. Seleciona cada entidade recém-adicionada no DialogoBuscaReferencia (sem salvar no disco)
    painel = PainelReferencias(mapas_ctrl)
    painel.carregar_mapa(model.obter_croqui_readonly().mapas_gerais.conteudo.mapas[0])

    for row_idx, uid_esperado in [
        (2, via_adicionada.uid),
        (1, setor_adicionado.uid),
        (0, grupo_adicionado.uid),
    ]:
        dlg = DialogoBuscaReferencia(model)
        assert dlg.lista_resultados.count() == 3
        dlg.lista_resultados.setCurrentRow(row_idx)
        dlg.accept()
        ref = dlg.obter_referencia()
        assert ref is not None
        assert ref.alvo_uid == uid_esperado
        mapas_ctrl.adicionar_referencia(mapa, ref)

    painel.atualizar_cards()
    assert painel.layout_cards.count() == 3

    textos_cards = [
        painel.layout_cards.itemAt(i).widget().label_titulo.text()
        for i in range(painel.layout_cards.count())
    ]
    for texto in textos_cards:
        assert "Referência Inválida" not in texto

    assert "Vale Oculto > Parede Sul > Fenda Nova" in textos_cards[0]
    assert "Vale Oculto > Parede Sul" in textos_cards[1]
    assert "Vale Oculto" in textos_cards[2]


def test_painel_referencias_hover_out_camera_adicionar_sucesso_e_resolucao_hierarquia(qapp):
    """Exercita leaveEvent, adição bem-sucedida, modo câmera/forcar_parada_camera e resolução de croqui pai."""
    from PySide6.QtCore import QEvent, QTimer
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QApplication, QWidget

    from editor.controllers.mapas_controller import MapasController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_busca_referencia import DialogoBuscaReferencia

    croqui = croqui_pb2.Croqui(nome="Croqui Completo")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.nome = "Setor Norte"
    setor.uid = "uid_norte"
    mapa = setor.mapas.add()
    ref0 = mapa.referencias.add(alvo_uid="uid_norte")

    model = CroquiModel(croqui)
    controller = MapasController(model, QUndoStack())

    # 1. Hover out emite remover_destaque_pois e editar alvo sem controller é no-op seguro
    painel_sem_ctrl = PainelReferencias(None)
    painel_sem_ctrl.carregar_mapa(mapa)
    saidas_hover: list[bool] = []
    painel_sem_ctrl.remover_destaque_pois.connect(lambda: saidas_hover.append(True))
    card_sem_ctrl = painel_sem_ctrl.layout_cards.itemAt(0).widget()
    card_sem_ctrl.leaveEvent(QEvent(QEvent.Type.Leave))
    assert saidas_hover == [True]
    card_sem_ctrl.btn_editar_alvo.click()  # no-op sem controller

    # 2. Modo câmera: alternar liga/desliga, preservar em atualizar_cards, forcar_parada_camera e trocar para vincular
    sinais_cam: list[str] = []
    painel_sem_ctrl.iniciar_modo_camera.connect(lambda idx, _r: sinais_cam.append(f"iniciar:{idx}"))
    painel_sem_ctrl.parar_modo_camera.connect(lambda: sinais_cam.append("parar"))
    card_sem_ctrl.btn_camera.setChecked(True)
    assert painel_sem_ctrl.btn_ativo_camera is card_sem_ctrl.btn_camera
    assert not card_sem_ctrl.btn_salvar_camera.isHidden()

    painel_sem_ctrl.atualizar_cards()
    card_rec = painel_sem_ctrl.layout_cards.itemAt(0).widget()
    assert card_rec.btn_camera.isChecked() is True
    assert not card_rec.btn_salvar_camera.isHidden()

    # Desmarcar câmera diretamente emite parar_modo_camera
    card_rec.btn_camera.setChecked(False)
    assert "parar" in sinais_cam

    # Reativar câmera e então ativar vincular desativa câmera ativa via _limpar_modos_ativos
    card_rec.btn_camera.setChecked(True)
    card_rec.btn_vincular.setChecked(True)
    assert card_rec.btn_camera.isChecked() is False

    # Reativa câmera e força parada programática
    card_rec.btn_camera.setChecked(True)
    painel_sem_ctrl.forcar_parada_camera()
    assert card_rec.btn_camera.isChecked() is False
    assert card_rec.btn_salvar_camera.isHidden()
    assert painel_sem_ctrl.btn_ativo_camera is None

    # 3. Adicionar nova referência via botão + DialogoBuscaReferencia (incluindo referência existente sem alvo_uid)
    setor2 = croqui.setores_ou_grupos.add().setor.conteudo
    setor2.nome = "Setor Leste"
    setor2.uid = "uid_leste"
    mapa.referencias.add(alvo_uid="")
    painel = PainelReferencias(controller)
    painel.carregar_mapa(model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0])

    def _aceitar_setor_leste() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, DialogoBuscaReferencia):
            for i in range(modal.lista_resultados.count()):
                if "Setor Leste" in modal.lista_resultados.item(i).text():
                    modal.lista_resultados.setCurrentRow(i)
                    break
            modal.accept()

    QTimer.singleShot(15, _aceitar_setor_leste)
    painel.btn_add.click()
    assert len(mapa.referencias) == 3
    assert mapa.referencias[2].alvo_uid == "uid_leste"

    # Reatribuir mapas_controller para None e limpar croqui_model mantendo controller
    painel.croqui_model = None
    painel.atualizar_previews()
    painel.mapas_controller = None
    assert painel.layout_cards.count() == 3

    # 4. Resolução do croqui via widget pai (croqui_model, mapas_controller) e modelo simples sem indice_uids
    pai_com_model = QWidget()
    pai_com_model.croqui_model = model  # type: ignore[attr-defined]
    painel_filho_m = PainelReferencias(None, parent=pai_com_model)
    painel_filho_m.carregar_mapa(mapa)
    assert "Setor Norte" in painel_filho_m.layout_cards.itemAt(0).widget().label_titulo.text()

    pai_com_ctrl = QWidget()
    pai_com_ctrl.mapas_controller = controller  # type: ignore[attr-defined]
    painel_filho_c = PainelReferencias(None, parent=pai_com_ctrl)
    painel_filho_c.carregar_mapa(mapa)
    assert "Setor Norte" in painel_filho_c.layout_cards.itemAt(0).widget().label_titulo.text()

    class _ModeloReadOnlySimples:
        def obter_croqui_readonly(self):
            return croqui

    painel_ro = PainelReferencias(None)
    painel_ro.croqui_model = _ModeloReadOnlySimples()
    painel_ro.carregar_mapa(mapa)
    assert "Setor Norte" in painel_ro.layout_cards.itemAt(0).widget().label_titulo.text()

    class _ModeloAtributoCroqui:
        def __init__(self, c):
            self.croqui = c

    painel_attr = PainelReferencias(None)
    painel_attr.croqui_model = _ModeloAtributoCroqui(croqui)
    painel_attr.carregar_mapa(mapa)
    assert "Setor Norte" in painel_attr.layout_cards.itemAt(0).widget().label_titulo.text()

    # Modelo com indice_uids defeituoso registra warning sem falhar
    class _SinalQuebrado:
        def connect(self, _slot):
            raise RuntimeError("sinal indisponivel")

    class _IndiceQuebrado:
        indice_alterado = _SinalQuebrado()

    class _ModeloIndiceQuebrado:
        indice_uids = _IndiceQuebrado()

    painel_quebrado = PainelReferencias(None)
    painel_quebrado.croqui_model = _ModeloIndiceQuebrado()
    assert ref0.alvo_uid == "uid_norte"
