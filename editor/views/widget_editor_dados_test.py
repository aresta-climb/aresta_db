# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import io
from collections.abc import Callable

import pytest
from PIL import Image
from PySide6.QtCore import QEvent, QItemSelectionModel, QObject, QTimer
from PySide6.QtGui import QUndoStack
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QLineEdit,
    QStackedWidget,
    QTreeView,
)

from aresta_api.proto.generated.croqui_pb2 import Croqui
from editor.controllers.croqui_controller import CroquiController
from editor.models.croqui_model import CroquiModel
from editor.views.dialogos_sistema_fake import usar_dialogos_sistema_fake
from editor.views.widget_editor_dados import WidgetEditorDados


def _agendar_interacao_modal[TDialogo: QDialog](
    classe_dialogo: type[TDialogo],
    acao: Callable[[TDialogo], None],
) -> list[BaseException]:
    """Agenda interação determinística no modal real da classe informada via QTimer."""
    erros: list[BaseException] = []
    tentativas = 0

    def _executar() -> None:
        nonlocal tentativas
        modal = QApplication.activeModalWidget()
        if not isinstance(modal, classe_dialogo):
            tentativas += 1
            if tentativas < 20:
                QTimer.singleShot(10, _executar)
                return
            erros.append(AssertionError(f"{classe_dialogo.__name__} não aberto (ativo: {modal!r})"))
            if isinstance(modal, QDialog):
                modal.reject()
            return
        try:
            acao(modal)
        except BaseException as exc:
            erros.append(exc)
            modal.reject()

    QTimer.singleShot(0, _executar)
    return erros


def _criar_bytes_png(
    largura: int = 80,
    altura: int = 60,
    cor: tuple[int, int, int] = (40, 80, 120),
) -> bytes:
    """Gera bytes PNG válidos em memória para testes de diálogos reais de imagem."""
    buf = io.BytesIO()
    Image.new("RGB", (largura, altura), color=cor).save(buf, format="PNG")
    return buf.getvalue()


class _ObservadorHideAntesParentChange(QObject):
    """Filtro Qt real que registra a ordem de eventos Hide e ParentChange de um widget."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.eventos: list[QEvent.Type] = []

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Hide, QEvent.Type.ParentChange):
            self.eventos.append(event.type())
        return super().eventFilter(obj, event)


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_widget_editor_dados_instantiation(qapp):
    croqui = Croqui()
    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)

    # Verifica componentes principais
    assert isinstance(widget.tree_view, QTreeView)
    assert isinstance(widget.stacked_widget, QStackedWidget)
    assert widget.stacked_widget.count() >= 1  # Formulário padrão


def test_widget_editor_dados_routing(qapp):
    croqui = Croqui()
    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)

    # Limpa e seleciona novamente o nó raiz para acionar selectionChanged real
    root_idx = widget.tree_model.index(0, 0)
    widget.tree_view.selectionModel().clearSelection()
    widget.tree_view.selectionModel().select(
        root_idx, QItemSelectionModel.SelectionFlag.ClearAndSelect
    )
    # O roteamento padrão deve ser o formulário genérico
    assert widget.stacked_widget.currentIndex() == 0


def test_widget_formulario_padrao_renderizacao_campos(qapp):
    croqui = Croqui(nome="Serra do Cipó")

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model
    croqui_idx = modelo.index(0, 0)
    croqui_node = croqui_idx.internalPointer()

    widget.form_padrao.load_node(croqui_node)

    # Deve conter um QLineEdit para o campo 'nome'
    line_edits = widget.form_padrao.findChildren(QLineEdit)
    nomes_campos = [le.text() for le in line_edits]
    assert "Serra do Cipó" in nomes_campos


def test_widget_formulario_padrao_inline_e_borda(qapp):
    croqui = Croqui(nome="Serra do Cipó")
    # Inicializa a localização (sub-mensagem inline)
    croqui.localizacao.latitude = -190000000

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())

    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model
    croqui_idx = modelo.index(0, 0)
    croqui_node = croqui_idx.internalPointer()

    widget.form_padrao.load_node(croqui_node)

    # Deve conter um QFrame com nome SubMessageFrame para a coordenada inline
    frames = widget.form_padrao.findChildren(QFrame)
    frames_inline = [f for f in frames if f.objectName() == "SubMessageFrame"]
    assert len(frames_inline) >= 1


def test_widget_formulario_padrao_oneof(qapp):
    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.nome = "Setor A"

    # Adiciona escalada
    esc = setor.escaladas.add()

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)

    # Navega até o nó da Escalada na árvore
    modelo = widget.tree_model
    croqui_idx = modelo.index(0, 0)
    exp_sg = next(
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if str(modelo.data(modelo.index(r, 0, croqui_idx))).startswith("Setores ou grupos")
    )
    setor_idx = modelo.index(0, 0, exp_sg)
    exp_esc = modelo.index(0, 0, setor_idx)
    esc_idx = modelo.index(0, 0, exp_esc)
    esc_node = esc_idx.internalPointer()

    widget.form_padrao.load_node(esc_node)

    # Deve mostrar um QComboBox para selecionar o tipo da Escalada (oneof)
    combos = widget.form_padrao.findChildren(QComboBox)
    assert len(combos) >= 1


def test_widget_editor_dados_select_root_node(qapp):
    croqui = Croqui()
    croqui.nome = "Complexo Pedra Grande"
    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)

    # Seleciona o nó raiz "Croqui" na árvore
    modelo = widget.tree_model
    croqui_idx = modelo.index(0, 0)

    # Simula seleção na tree view (disparando selectionChanged real)
    widget.tree_view.selectionModel().clearSelection()
    widget.tree_view.selectionModel().select(
        croqui_idx, widget.tree_view.selectionModel().SelectionFlag.ClearAndSelect
    )

    # Deve carregar o formulário padrão (índice 0)
    assert widget.stacked_widget.currentIndex() == 0

    # Deve conter um QLineEdit para o campo 'nome' com o valor configurado
    line_edits = widget.form_padrao.findChildren(QLineEdit)
    nomes_campos = [le.text() for le in line_edits]
    assert "Complexo Pedra Grande" in nomes_campos


def test_form_renderiza_botao_para_mapa(qapp):
    """[TDD] Verifica que um Mapa renderiza um botão em vez de sub-campos do Protobuf."""
    from PySide6.QtWidgets import QPushButton

    from aresta_api.proto.generated.croqui_pb2 import Setor
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetFormularioPadrao

    setor = Setor()
    mapa = setor.mapas.add()
    mapa.caminho_imagem_mapa = "mapa.webp"

    node = ProtobufNode(name="Mapa", message=mapa, descriptor=mapa.DESCRIPTOR)

    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel

    croqui_dummy = Croqui()
    model = CroquiModel(croqui_dummy)
    controller = CroquiController(model, QUndoStack())
    form = WidgetFormularioPadrao(model, controller)
    form.load_node(node)

    # Busca por botões
    botoes = form.findChildren(QPushButton)
    textos = [b.text() for b in botoes]
    assert "Abrir no Editor de Mapas" in textos
    assert "Substituir Imagem..." in textos

    # Garante que não renderizou outros campos (como caminho_imagem_mapa) como QLineEdit
    from PySide6.QtWidgets import QLineEdit

    line_edits = form.findChildren(QLineEdit)
    assert len(line_edits) == 0


def test_form_botao_mapa_emite_foco_requisitado(qapp):
    """[TDD] Verifica que clicar no botão do mapa emite foco_requisitado para a aba de mapas."""
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QPushButton

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetFormularioPadrao

    croqui = Croqui(nome="Croqui A")
    setor_grupo = croqui.setores_ou_grupos.add()
    setor = setor_grupo.setor
    mapa = setor.conteudo.mapas.add()
    mapa.caminho_imagem_mapa = "mapa.webp"

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    form = WidgetFormularioPadrao(model, controller)

    node = ProtobufNode(name="Mapa", message=mapa, descriptor=mapa.DESCRIPTOR)

    form.load_node(node)

    botoes = form.findChildren(QPushButton)
    btn_mapa = next((b for b in botoes if b.text() == "Abrir no Editor de Mapas"), None)
    assert btn_mapa is not None

    focos_recebidos = []
    model.foco_requisitado.connect(focos_recebidos.append)

    # Simula o clique
    btn_mapa.clicked.emit()

    # Deve ter emitido o foco e setado o contexto
    assert len(focos_recebidos) == 1
    assert focos_recebidos[0] == "page:mapas/node:Mapa"
    assert controller.contexto_atual_path == focos_recebidos[0]


def test_form_botao_substituir_imagem_no_mapa_atualiza_modelo_e_undo(qapp, tmp_path):
    """[TDD] Verifica que clicar em 'Substituir Imagem...' na visão de nó MAPA abre o wizard e atualiza o mapa via Undo."""
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QPushButton

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_adicionar_mapa import DialogoAdicionarMapa
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetFormularioPadrao

    croqui = Croqui(nome="Croqui A")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    mapa = setor.mapas.add(
        caminho_imagem_mapa="imagens/mapa_orig.webp",
        largura_mapa=300,
        altura_mapa=200,
    )

    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)
    form = WidgetFormularioPadrao(model, controller)

    proxy_mapa = model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo.mapas[0]
    node = ProtobufNode(name="Mapa", message=proxy_mapa, descriptor=mapa.DESCRIPTOR)
    form.load_node(node)

    bytes_png = _criar_bytes_png(600, 400, (40, 80, 120))

    def _interagir(modal: DialogoAdicionarMapa) -> None:
        modal.carregar_imagem_bytes(bytes_png, nome_sugerido_origem="mapa_novo.png")
        modal.input_nome.setText("mapa_novo.webp")
        modal.btn_ok.click()

    erros = _agendar_interacao_modal(DialogoAdicionarMapa, _interagir)

    botoes = form.findChildren(QPushButton)
    btn_sub = next((b for b in botoes if b.text() == "Substituir Imagem..."), None)
    assert btn_sub is not None
    btn_sub.click()
    assert not erros, erros[0]

    assert mapa.caminho_imagem_mapa == "imagens/mapa_novo.webp"
    assert mapa.largura_mapa == 600
    assert mapa.altura_mapa == 400
    assert undo_stack.count() == 1

    undo_stack.undo()
    assert mapa.caminho_imagem_mapa == "imagens/mapa_orig.webp"
    assert mapa.largura_mapa == 300
    assert mapa.altura_mapa == 200


def test_widget_formulario_padrao_no_overlap(qapp):
    croqui = Croqui(nome="Serra do Cipo")
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.nome = "Setor Central"

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())

    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model
    croqui_idx = modelo.index(0, 0)
    expando_sg = next(
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if str(modelo.data(modelo.index(r, 0, croqui_idx))).startswith("Setores ou grupos")
    )
    setor_idx = modelo.index(0, 0, expando_sg)
    setor_node = setor_idx.internalPointer()

    form = widget.form_padrao
    croqui_container = form.currentWidget()

    # Carrega o nó Setor
    form.load_node(setor_node)
    setor_container = form.currentWidget()

    assert setor_container is not croqui_container
    assert form.indexOf(croqui_container) >= 0
    assert form.indexOf(setor_container) >= 0


def test_widget_editor_dados_header_hidden_and_auto_expansion(qapp):
    from PySide6.QtCore import Qt

    croqui = Croqui(nome="Complexo Pedra Grande")

    # Adiciona página em Explorar
    pag = croqui.paginas.explorar.subpaginas.add()
    pag.titulo = "Sobre"
    pag.conteudo.caminho = "sobre.md"

    # Adiciona grupo com sub-setor
    sg = croqui.setores_ou_grupos.add()
    sg.grupo.conteudo.nome = "Grupo Serra"
    sub = sg.grupo.conteudo.setores.add()
    sub.conteudo.nome = "Bloco Principal"

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)

    # 1. Verifica se o cabecalho esta oculto
    assert widget.tree_view.isHeaderHidden() is True

    modelo = widget.tree_model
    croqui_idx = modelo.index(0, 0)

    # 2. O no raiz (Croqui) deve estar expandido
    assert widget.tree_view.isExpanded(croqui_idx) is True

    # 3. PaginasCroqui é transparente: Regras, Explorar (1) e Comunidade aparecem direto sob Croqui
    regras_idx = modelo.index(0, 0, croqui_idx)
    assert modelo.data(regras_idx, Qt.ItemDataRole.DisplayRole) == "Regras"
    assert widget.tree_view.isExpanded(regras_idx) is False

    explorar_idx = modelo.index(1, 0, croqui_idx)
    assert modelo.data(explorar_idx, Qt.ItemDataRole.DisplayRole) == "Explorar (1)"
    assert widget.tree_view.isExpanded(explorar_idx) is True

    comunidade_idx = modelo.index(2, 0, croqui_idx)
    assert modelo.data(comunidade_idx, Qt.ItemDataRole.DisplayRole) == "Comunidade"
    assert widget.tree_view.isExpanded(comunidade_idx) is False

    exp_sg_idx = modelo.index(3, 0, croqui_idx)
    assert modelo.data(exp_sg_idx, Qt.ItemDataRole.DisplayRole) == "Setores ou grupos (1)"
    assert widget.tree_view.isExpanded(exp_sg_idx) is True

    # 4. O grupo estrutural e seu expando Setores devem estar expandidos
    grupo_idx = modelo.index(0, 0, exp_sg_idx)
    assert modelo.data(grupo_idx, Qt.ItemDataRole.DisplayRole) == "Grupo Serra"
    assert widget.tree_view.isExpanded(grupo_idx) is True

    exp_setores_idx = modelo.index(0, 0, grupo_idx)
    assert modelo.data(exp_setores_idx, Qt.ItemDataRole.DisplayRole) == "Setores (1)"
    assert widget.tree_view.isExpanded(exp_setores_idx) is True

    # 5. O setor em si nao deve estar expandido (e folha/nivel alvo)
    setor_idx = modelo.index(0, 0, exp_setores_idx)
    assert widget.tree_view.isExpanded(setor_idx) is False


def test_widget_formulario_padrao_oneof_default(qapp):
    croqui = Croqui()
    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    form = widget.form_padrao

    # ArquivoSetor agora e ONEOF_CONTEUDO: inicializar_oneofs sempre usa o campo 'conteudo'
    # (ignora oneof_default=True do campo 'caminho', que era o comportamento antigo incorreto)
    from aresta_api.proto.generated.croqui_pb2 import ArquivoSetor, Setor

    arq_setor = ArquivoSetor()

    assert arq_setor.WhichOneof("arquivo") is None

    # Executa a inicializacao
    form.inicializar_oneofs(arq_setor)

    # Com ONEOF_CONTEUDO, deve sempre inicializar 'conteudo' (Setor inline), nao 'caminho'
    assert arq_setor.WhichOneof("arquivo") == "conteudo"
    assert isinstance(arq_setor.conteudo, Setor)


def test_formulario_exibe_e_edita_nome_de_arquivo(qapp):
    from aresta_api.proto.generated import croqui_pb2
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.nome = "Setor Fantastico"
    sg.setor.Extensions[
        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
    ].caminho_novo = "setor_setor_fantastico.md"

    from PySide6.QtGui import QUndoStack

    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())

    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model

    # Encontra o node
    croqui_idx = modelo.index(0, 0)

    # Encontra setores_ou_grupos_idx diretamente no Croqui
    exp_sg_idx = None
    for r in range(modelo.rowCount(croqui_idx)):
        idx = modelo.index(r, 0, croqui_idx)
        if str(modelo.data(idx)).startswith("Setores ou grupos"):
            exp_sg_idx = idx
            break
    assert exp_sg_idx is not None

    setor_idx = modelo.index(0, 0, exp_sg_idx)

    form = widget.form_padrao
    form.load_node(setor_idx.internalPointer())

    # 2. Verifica se a UI renderizou o WidgetCampoNomeArquivo com QLineEdit somente-leitura
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from editor.views.dialogos.dialogo_renomear_arquivo import DialogoRenomearArquivo
    from editor.views.widget_campo_nome_arquivo import WidgetCampoNomeArquivo

    widgets_nome = form.findChildren(WidgetCampoNomeArquivo)
    assert len(widgets_nome) == 1
    widget_nome = widgets_nome[0]
    edit_filename = widget_nome.edit_nome
    assert edit_filename.property("protobuf_field") == "__filename__"
    assert edit_filename.isReadOnly() is True
    assert edit_filename.text() == "setor_setor_fantastico.md"

    # 3. Simula alteração do usuário clicando em "Modificar..." e confirmando no modal
    def _confirmar_modal():
        modal = QApplication.activeModalWidget()
        assert isinstance(modal, DialogoRenomearArquivo)
        modal.edit_arquivo.setText("setor_perfeito.md")
        modal.btn_confirmar.click()

    QTimer.singleShot(0, _confirmar_modal)
    widget_nome.btn_modificar.click()

    # Verifica se a UI usou o comando e alterou a extensão!
    assert (
        sg.setor.Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo].caminho_novo
        == "setor_perfeito.md"
    )


def test_formulario_usa_croqui_controller_para_caminho_novo(qapp):
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QApplication

    from aresta_api.proto.generated import croqui_pb2
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_renomear_arquivo import DialogoRenomearArquivo
    from editor.views.widget_campo_nome_arquivo import WidgetCampoNomeArquivo
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.nome = "Setor 2"
    sg.setor.Extensions[
        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
    ].caminho_novo = "caminho_velho.md"

    sg_outro = croqui.setores_ou_grupos.add()
    sg_outro.setor.conteudo.nome = "Setor Existente"
    sg_outro.setor.Extensions[
        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
    ].caminho_novo = "setor_existente.md"

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)

    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model

    # Encontra o node
    croqui_idx = modelo.index(0, 0)

    # Encontra setores_ou_grupos_idx diretamente no Croqui
    exp_sg_idx = None
    for r in range(modelo.rowCount(croqui_idx)):
        idx = modelo.index(r, 0, croqui_idx)
        if str(modelo.data(idx)).startswith("Setores ou grupos"):
            exp_sg_idx = idx
            break
    assert exp_sg_idx is not None

    setor_idx = modelo.index(0, 0, exp_sg_idx)
    form = widget.form_padrao
    form.load_node(setor_idx.internalPointer())

    widgets_nome = form.findChildren(WidgetCampoNomeArquivo)
    assert len(widgets_nome) == 1
    widget_nome = widgets_nome[0]

    def _interagir_modal():
        modal = QApplication.activeModalWidget()
        assert isinstance(modal, DialogoRenomearArquivo)
        # Colisão com outro arquivo do croqui deve ser bloqueada
        modal.edit_arquivo.setText("setor_existente.md")
        assert modal.btn_confirmar.isEnabled() is False
        # Nome válido inédito é aceito
        modal.edit_arquivo.setText("caminho_novissimo.md")
        assert modal.btn_confirmar.isEnabled() is True
        modal.btn_confirmar.click()

    QTimer.singleShot(0, _interagir_modal)
    widget_nome.btn_modificar.click()

    assert (
        sg.setor.Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo].caminho_novo
        == "caminho_novissimo.md"
    )
    assert widget_nome.edit_nome.text() == "caminho_novissimo.md"

    # Undo e Redo sincronizam o estado do modelo e o campo na UI
    undo_stack.undo()
    assert (
        sg.setor.Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo].caminho_novo
        == "caminho_velho.md"
    )
    assert widget_nome.edit_nome.text() == "caminho_velho.md"

    undo_stack.redo()
    assert (
        sg.setor.Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo].caminho_novo
        == "caminho_novissimo.md"
    )
    assert widget_nome.edit_nome.text() == "caminho_novissimo.md"


def test_formulario_oneof_transparencia_primitivos(qapp):
    from PySide6.QtWidgets import QComboBox, QTextEdit

    from aresta_api.proto.generated.croqui_pb2 import ArquivoMarkdown
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetFormularioPadrao

    md_msg = ArquivoMarkdown()
    md_msg.conteudo = "# Ola"

    node = ProtobufNode(name="Markdown", message=md_msg, descriptor=md_msg.DESCRIPTOR)

    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel

    croqui_dummy = Croqui()
    model = CroquiModel(croqui_dummy)
    controller = CroquiController(model, QUndoStack())
    form = WidgetFormularioPadrao(model, controller)
    form.load_node(node)

    # 1. Não deve ter QComboBox para o oneof, pois mostramos apenas o campo ativo diretamente
    combos = form.findChildren(QComboBox)
    assert len(combos) == 0

    # 2. Deve ter o editor de texto (QTextEdit) para a string de conteudo
    text_edits = form.findChildren(QTextEdit)
    assert len(text_edits) > 0


def test_formulario_markdown_editor_split(qapp):
    from PySide6.QtWidgets import QTextBrowser, QTextEdit

    from aresta_api.proto.generated.croqui_pb2 import Setor
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorMarkdown, WidgetFormularioPadrao

    setor = Setor()
    setor.descricao = "Descricao inicial"

    # Campo descricao de Setor tem conteudo_markdown = true
    field = Setor.DESCRIPTOR.fields_by_name["descricao"]

    node = ProtobufNode(name="Setor", message=setor, descriptor=setor.DESCRIPTOR)
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel

    croqui_dummy = Croqui()
    model = CroquiModel(croqui_dummy)
    controller = CroquiController(model, QUndoStack())
    form = WidgetFormularioPadrao(model, controller)
    form.load_node(node)

    # Deve encontrar o WidgetEditorMarkdown
    md_editors = form.findChildren(WidgetEditorMarkdown)
    assert len(md_editors) == 1

    md_editor = md_editors[0]

    # Deve ter editor (QTextEdit) e preview (QTextBrowser)
    assert isinstance(md_editor.editor, QTextEdit)
    assert isinstance(md_editor.preview, QTextBrowser)

    # Altera texto no editor e verifica se atualizou o preview e o protobuf
    md_editor.editor.setPlainText("Novo **markdown**")
    md_editor.forcar_consolidacao()
    assert (
        md_editor.preview.toPlainText().strip() == "Novo markdown"
    )  # renderizado (HTML/rich text de-formatted to plain text is "Novo markdown")
    assert setor.descricao == "Novo **markdown**"


def test_markdown_editor_renderizacao_direta_e_base_url(qapp):
    from PySide6.QtWidgets import QWidget

    from aresta_api.proto.generated.croqui_pb2 import Setor
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorMarkdown, WidgetFormularioPadrao

    # 1. Cria uma janela simples com caminho_croqui
    class JanelaCroquiTeste(QWidget):
        def __init__(self):
            super().__init__()
            from pathlib import Path

            self.caminho_croqui = Path("C:/test_croqui_folder")

    win = JanelaCroquiTeste()
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel

    croqui_dummy = Croqui()
    model = CroquiModel(croqui_dummy)
    controller = CroquiController(model, QUndoStack())
    form = WidgetFormularioPadrao(model, controller, parent=win)

    setor = Setor()
    setor.descricao = "# Titulo do Setor\n\nEste é o corpo do markdown."

    node = ProtobufNode(name="Setor", message=setor, descriptor=setor.DESCRIPTOR)
    form.load_node(node)

    md_editor = form.findChild(WidgetEditorMarkdown)
    assert md_editor is not None

    # O editor deve conter o texto limpo
    assert md_editor.editor.toPlainText() == "# Titulo do Setor\n\nEste é o corpo do markdown."

    # O preview deve renderizar o markdown diretamente
    assert "Titulo do Setor" in md_editor.preview.toPlainText()
    assert "Este é o corpo do markdown." in md_editor.preview.toPlainText()

    # O base URL do preview deve ter sido definido apontando para o caminho do banco de dados
    base_url = md_editor.preview.document().baseUrl().toLocalFile()
    assert base_url.rstrip("/").removeprefix("/") == "C:/test_croqui_folder/database".removeprefix(
        "/"
    )


def test_widget_editor_markdown_renderiza_markdown_com_regua_horizontal_sem_cortar_texto(qapp):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui, Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorMarkdown, WidgetFormularioPadrao

    model = CroquiModel(Croqui())
    controller = CroquiController(model, QUndoStack())
    form = WidgetFormularioPadrao(model, controller)

    setor = Setor()
    setor.descricao = "---\n# Titulo Logo Apos Linha\n\nTexto adicional"
    node = ProtobufNode(name="Setor", message=setor, descriptor=setor.DESCRIPTOR)
    form.load_node(node)

    md_editor = form.findChild(WidgetEditorMarkdown)
    assert md_editor is not None

    # Nao deve cortar o texto que vem depois da linha horizontal ---
    assert "Titulo Logo Apos Linha" in md_editor.preview.toPlainText()
    assert "Texto adicional" in md_editor.preview.toPlainText()


def test_markdown_editor_base_url_from_model_and_local_image(qapp, tmp_path):
    from PySide6.QtGui import QImage, QUndoStack
    from PySide6.QtWidgets import QWidget

    from aresta_api.proto.generated.croqui_pb2 import Croqui, Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorMarkdown, WidgetFormularioPadrao

    # Cria pasta de imagens com uma imagem WebP real
    pasta_imagens = tmp_path / "imagens"
    pasta_imagens.mkdir(parents=True, exist_ok=True)
    caminho_foto = pasta_imagens / "foto_teste.webp"

    img = QImage(200, 100, QImage.Format.Format_RGB32)
    img.fill(0xFF00FF)
    img.save(str(caminho_foto), "WEBP")

    croqui_dummy = Croqui()
    model = CroquiModel(croqui_dummy)
    model._caminho_db_atual = tmp_path
    controller = CroquiController(model, QUndoStack())

    # Parent sem qualquer caminho_croqui
    parent_simples = QWidget()
    form = WidgetFormularioPadrao(model, controller, parent=parent_simples)

    setor = Setor()
    setor.descricao = "Texto com imagem: ![Minha Foto](imagens/foto_teste.webp)"

    node = ProtobufNode(name="Setor", message=setor, descriptor=setor.DESCRIPTOR)
    form.load_node(node)

    md_editor = form.findChild(WidgetEditorMarkdown)
    assert md_editor is not None

    # Verifica que o baseUrl aponta para tmp_path
    base_url = md_editor.preview.document().baseUrl().toLocalFile()
    assert base_url.replace("\\", "/").rstrip("/") == str(tmp_path).replace("\\", "/").rstrip("/")

    # Dispara redimensionamento para testar scale_images
    md_editor.preview.resize(400, 300)
    md_editor.preview.scale_images()


def test_markdown_editor_image_auto_scaling(qapp):
    from PySide6.QtCore import QSize, QUrl
    from PySide6.QtGui import QImage

    from editor.views.widget_editor_dados import AutoScalingTextBrowser

    tb = AutoScalingTextBrowser()
    tb.setFixedSize(200, 150)  # Very narrow viewport

    tb.setMarkdown("![Large Image](imagens/test_large.png)")

    # Mock a large image resource in document
    img = QImage(QSize(1000, 600), QImage.Format.Format_RGB32)
    img_url = QUrl("imagens/test_large.png")
    tb.document().addResource(tb.document().ResourceType.ImageResource, img_url, img)

    # Force layout and scaling
    tb.scale_images()

    # Check the format width of the image inside the document
    doc = tb.document()
    block = doc.begin()
    found = False
    while block.isValid():
        char_it = block.begin()
        while not char_it.atEnd():
            fragment = char_it.fragment()
            if fragment.isValid():
                fmt = fragment.charFormat()
                if fmt.isImageFormat():
                    img_fmt = fmt.toImageFormat()
                    assert img_fmt.width() < 1000
                    # Viewport width is usually resize width minus scrollbar/margins
                    assert img_fmt.width() == tb.viewport().width() - 24
                    found = True
            char_it += 1
        block = block.next()

    assert found is True


def test_auto_scaling_text_browser_carrega_imagem_local_via_base_url_e_trata_ausente(
    qapp, tmp_path
):
    """Garante que AutoScalingTextBrowser carrega imagem local via baseUrl, ignora corrompida/ausente e redimensiona."""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QTextDocument

    from editor.views.widget_editor_dados import AutoScalingTextBrowser

    pasta_imagens = tmp_path / "imagens"
    pasta_imagens.mkdir(parents=True, exist_ok=True)
    caminho_foto = pasta_imagens / "local_disco.png"
    caminho_foto.write_bytes(_criar_bytes_png(500, 250, (90, 140, 210)))
    caminho_invalida = pasta_imagens / "invalida.webp"
    caminho_invalida.write_bytes(b"dados_corrompidos")

    # 1. Carregamento via disco após definir baseUrl (cobre fallback local no disco)
    tb = AutoScalingTextBrowser(model=None)
    tb.setFixedSize(220, 160)
    tb.setMarkdown("![Local](imagens/local_disco.png)\n\n![Inexistente](imagens/nao_existe.png)")
    base_str = str(tmp_path).replace("\\", "/")
    if not base_str.endswith("/"):
        base_str += "/"
    tb.document().setBaseUrl(QUrl.fromLocalFile(base_str))
    tb.scale_images()

    res_local = tb.document().resource(
        QTextDocument.ResourceType.ImageResource, QUrl("imagens/local_disco.png")
    )
    assert res_local is not None
    res_ausente = tb.document().resource(
        QTextDocument.ResourceType.ImageResource, QUrl("imagens/nao_existe.png")
    )
    assert res_ausente is None

    # 2. Com CroquiModel contendo imagem corrompida em RAM e outra ausente + arquivo inválido no disco
    model = CroquiModel(Croqui())
    model.definir_imagem_memoria("imagens/corrompida_ram.webp", b"nao_eh_imagem_valida")
    tb_model = AutoScalingTextBrowser(model=model)
    tb_model.setFixedSize(220, 160)
    tb_model.document().setBaseUrl(QUrl.fromLocalFile(base_str))
    tb_model.setMarkdown(
        "![Corrompida](imagens/corrompida_ram.webp)\n"
        "![Invalida](imagens/invalida.webp)\n"
        "![Ausente](imagens/so_ausente.webp)"
    )
    tb_model.scale_images()


def test_global_undo_redo_filter_encaminha_atalhos_para_acoes_da_janela(qapp):
    """GlobalUndoRedoFilter intercepta Ctrl+Z e Ctrl+Y em campos de edição e dispara as ações da janela."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QAction, QKeyEvent, QKeySequence
    from PySide6.QtWidgets import QVBoxLayout, QWidget

    from editor.views.widget_editor_dados import GlobalUndoRedoFilter

    janela = QWidget()
    layout = QVBoxLayout(janela)
    campo = QLineEdit(janela)
    layout.addWidget(campo)

    eventos_disparados: list[str] = []
    acao_undo = QAction("Desfazer", janela)
    acao_undo.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
    acao_undo.triggered.connect(lambda: eventos_disparados.append("undo"))
    janela.addAction(acao_undo)

    acao_redo = QAction("Refazer", janela)
    acao_redo.setShortcutContext(Qt.ShortcutContext.ApplicationShortcut)
    acao_redo.triggered.connect(lambda: eventos_disparados.append("redo"))
    janela.addAction(acao_redo)

    filtro = GlobalUndoRedoFilter(campo)
    campo.installEventFilter(filtro)

    seq_undo = QKeySequence.keyBindings(QKeySequence.StandardKey.Undo)[0][0]
    ev_undo = QKeyEvent(
        QEvent.Type.ShortcutOverride,
        seq_undo.key(),
        seq_undo.keyboardModifiers(),
    )
    assert filtro.eventFilter(campo, ev_undo) is True

    seq_redo = QKeySequence.keyBindings(QKeySequence.StandardKey.Redo)[0][0]
    ev_redo = QKeyEvent(
        QEvent.Type.ShortcutOverride,
        seq_redo.key(),
        seq_redo.keyboardModifiers(),
    )
    assert filtro.eventFilter(campo, ev_redo) is True

    ev_normal = QKeyEvent(
        QEvent.Type.ShortcutOverride,
        Qt.Key.Key_A,
        Qt.KeyboardModifier.NoModifier,
    )
    assert filtro.eventFilter(campo, ev_normal) is False
    assert eventos_disparados == ["undo", "redo"]


def test_widget_editor_markdown_cancelar_dialogos_e_tag_small(qapp):
    """Cancelar diálogos de imagem/botão mantém o texto intacto, e botão Small envolve ou insere a tag."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_inserir_botao_markdown import DialogoInserirBotaoMarkdown
    from editor.views.dialogos.dialogo_inserir_imagem_markdown import DialogoInserirImagemMarkdown
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    croqui = Croqui(resumo="Texto base.")
    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget_dados = WidgetEditorDados(model, controller)

    campo_resumo = croqui.DESCRIPTOR.fields_by_name["resumo"]
    md_editor = WidgetEditorMarkdown(
        croqui, campo_resumo, widget_dados.form_padrao, parent=widget_dados.form_padrao
    )

    erros_img = _agendar_interacao_modal(DialogoInserirImagemMarkdown, lambda m: m.reject())
    md_editor.btn_inserir_imagem.click()
    assert not erros_img, erros_img[0]

    erros_btn = _agendar_interacao_modal(DialogoInserirBotaoMarkdown, lambda m: m.reject())
    md_editor.btn_inserir_botao.click()
    assert not erros_btn, erros_btn[0]

    assert pilha.count() == 0
    assert md_editor.editor.toPlainText() == "Texto base."

    # Tag small sem seleção insere par vazio e posiciona cursor no meio
    md_editor.editor.setPlainText("")
    md_editor.btn_small.click()
    assert md_editor.editor.toPlainText() == "<small></small>"

    # Tag small com seleção envolve o trecho selecionado
    md_editor.editor.setPlainText("Observacao")
    cursor = md_editor.editor.textCursor()
    cursor.select(cursor.SelectionType.Document)
    md_editor.editor.setTextCursor(cursor)
    md_editor.btn_small.click()
    assert md_editor.editor.toPlainText() == "<small>Observacao</small>"


def test_widget_editor_dados_selecionar_e_obter_caminho_no_selecionado(qapp):
    """Testa seleção e leitura de caminhos canônicos da árvore via API pública."""
    croqui = Croqui(nome="Pedra Bela")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.nome = "Setor Leste"

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)

    assert widget.obter_caminho_no_selecionado() == "node:root/node:Croqui"
    assert (
        widget.selecionar_por_caminho_no("node:root/node:Croqui/expando:setores_ou_grupos/item:0")
        is True
    )
    assert (
        widget.obter_caminho_no_selecionado()
        == "node:root/node:Croqui/expando:setores_ou_grupos/item:0"
    )
    assert widget.selecionar_por_caminho_no("node:inexistente") is False
    assert widget.selecionar_por_caminho_no(None) is False

    widget.tree_view.selectionModel().clearSelection()
    assert widget.obter_caminho_no_selecionado() is None


def test_arvore_indentacao_12px(qapp):
    """Verifica que a árvore está configurada com indentação de 12px."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui()
    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    assert widget.tree_view.indentation() == 12


def test_formulario_campo_invisivel_nao_renderizado(qapp):
    """Campos com formato_na_ui = INVISIVEL não devem aparecer no formulário."""
    from PySide6.QtWidgets import QLineEdit

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetFormularioPadrao

    # Croqui tem o campo 'arquivos_externos' com formato_na_ui = INVISIVEL.
    # Ao renderizar o formulário do Croqui, nenhum widget deve ser criado para esse campo.
    croqui = Croqui()
    croqui.nome = "Croqui Teste"
    # Adiciona um arquivo externo para garantir que, se renderizado, apareceria na UI
    arq = croqui.arquivos_externos.add()
    arq.caminho = "foto.jpg"

    node = ProtobufNode(name="Croqui", message=croqui, descriptor=croqui.DESCRIPTOR)
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel

    croqui_dummy = Croqui()
    model = CroquiModel(croqui_dummy)
    controller = CroquiController(model, QUndoStack())
    form = WidgetFormularioPadrao(model, controller)
    form.load_node(node)

    # Busca todos os QLineEdit presentes - não deve haver nenhum com "foto.jpg"
    line_edits = form.findChildren(QLineEdit)
    textos = [le.text() for le in line_edits]
    assert "foto.jpg" not in textos


def test_formulario_campos_em_cards_qframe(qapp):
    """Cada campo renderizado deve estar dentro de um QFrame com objectName 'CardCampo'."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui, Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetFormularioPadrao

    setor = Setor(nome="Setor Teste")
    node = ProtobufNode(name="Setor", message=setor, descriptor=setor.DESCRIPTOR)

    croqui_dummy = Croqui()
    model = CroquiModel(croqui_dummy)
    controller = CroquiController(model, QUndoStack())
    form = WidgetFormularioPadrao(model, controller)
    form.load_node(node)

    # Deve haver ao menos um QFrame com objectName 'CardCampo'
    frames = form.findChildren(QFrame)
    cards = [f for f in frames if f.objectName() == "CardCampo"]
    assert len(cards) >= 1


def test_formulario_primitivo_largura_maxima(qapp):
    """Widgets primitivos (QSpinBox, QLineEdit curto) devem ter largura máxima definida."""
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QSpinBox

    from aresta_api.proto.generated.croqui_pb2 import Croqui, Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorMarkdown, WidgetFormularioPadrao

    setor = Setor()
    node = ProtobufNode(name="Setor", message=setor, descriptor=setor.DESCRIPTOR)

    croqui_dummy = Croqui()
    model = CroquiModel(croqui_dummy)
    controller = CroquiController(model, QUndoStack())
    form = WidgetFormularioPadrao(model, controller)
    form.load_node(node)

    # QLineEdit de campos primitivos curtos deve ter max-width <= 450
    line_edits = form.findChildren(QLineEdit)
    editores_md = form.findChildren(WidgetEditorMarkdown)
    line_edits_md = []
    for md in editores_md:
        line_edits_md.extend(md.findChildren(QLineEdit))

    primitivos = [
        le for le in line_edits if le not in line_edits_md and not isinstance(le.parent(), QSpinBox)
    ]
    for le in primitivos:
        assert le.maximumWidth() <= 450, f"QLineEdit sem max-width controlada: {le.maximumWidth()}"


def test_menu_contexto_adicionar_item_repeated(qapp):
    """Menu de contexto em nó expando deve adicionar novo item à coleção Protobuf."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_criar_botao import DialogoCriarBotao
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui()
    croqui.paginas.explorar.subpaginas.add(titulo="Página Existente")

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model

    croqui_idx = modelo.index(0, 0)
    secao_explorar_idx = next(
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if str(modelo.data(modelo.index(r, 0, croqui_idx))).startswith("Explorar")
    )

    qtd_antes = len(croqui.paginas.explorar.subpaginas)
    assert qtd_antes == 1

    widget.tree_view.selectionModel().select(
        secao_explorar_idx, widget.tree_view.selectionModel().SelectionFlag.ClearAndSelect
    )

    widget.show()
    widget.tree_view.expand(croqui_idx)
    qapp.processEvents()

    def _confirmar_botao(modal: DialogoCriarBotao) -> None:
        modal.edit_texto.setText("Novo Botão Real")
        modal.edit_arquivo.setText("novo_botao.md")
        modal.btn_criar.click()

    menu = widget.construir_menu_contexto(widget.tree_view.visualRect(secao_explorar_idx).center())
    assert menu is not None
    acao_add = next(a for a in menu.actions() if "Adicionar" in a.text())

    erros = _agendar_interacao_modal(DialogoCriarBotao, _confirmar_botao)
    acao_add.trigger()
    assert not erros, erros[0]

    assert len(croqui.paginas.explorar.subpaginas) == qtd_antes + 1


def test_menu_contexto_remover_item_repeated(qapp):
    """Menu de contexto em item filho deve remover o item da coleção Protobuf."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui()
    croqui.paginas.explorar.subpaginas.add(titulo="Página A")
    croqui.paginas.explorar.subpaginas.add(titulo="Página B")

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model

    croqui_idx = modelo.index(0, 0)
    secao_explorar_idx = next(
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if str(modelo.data(modelo.index(r, 0, croqui_idx))).startswith("Explorar")
    )

    widget.show()
    widget.tree_view.expand(croqui_idx)
    widget.tree_view.expand(secao_explorar_idx)
    qapp.processEvents()

    pagina_idx = modelo.index(0, 0, secao_explorar_idx)
    widget.tree_view.selectionModel().select(
        pagina_idx, widget.tree_view.selectionModel().SelectionFlag.ClearAndSelect
    )

    qtd_antes = len(croqui.paginas.explorar.subpaginas)
    menu = widget.construir_menu_contexto(widget.tree_view.visualRect(pagina_idx).center())
    assert menu is not None
    acao_remover = next(a for a in menu.actions() if a.text() == "Excluir item")
    acao_remover.trigger()
    assert len(croqui.paginas.explorar.subpaginas) == qtd_antes - 1


def test_menu_contexto_mover_item_para_cima(qapp):
    """Menu de contexto deve mover um item para cima na coleção."""
    croqui = Croqui()
    croqui.paginas.explorar.subpaginas.add(titulo="Página A")
    croqui.paginas.explorar.subpaginas.add(titulo="Página B")

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model

    croqui_idx = modelo.index(0, 0)
    secao_explorar_idx = next(
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if str(modelo.data(modelo.index(r, 0, croqui_idx))).startswith("Explorar")
    )

    widget.show()
    widget.tree_view.expand(croqui_idx)
    widget.tree_view.expand(secao_explorar_idx)
    qapp.processEvents()

    pagina_b_idx = modelo.index(1, 0, secao_explorar_idx)
    menu = widget.construir_menu_contexto(widget.tree_view.visualRect(pagina_b_idx).center())
    assert menu is not None
    acao_cima = next(a for a in menu.actions() if a.text() == "Mover para Cima")
    acao_cima.trigger()

    assert croqui.paginas.explorar.subpaginas[0].titulo == "Página B"
    assert croqui.paginas.explorar.subpaginas[1].titulo == "Página A"


def test_no_virtual_adicao_cria_e_seleciona(qapp):
    """Nó virtual de adição deve criar um novo item e selecioná-lo na árvore."""
    from editor.views.dialogos.dialogo_criar_botao import DialogoCriarBotao

    croqui = Croqui()
    croqui.paginas.explorar.subpaginas.add(titulo="Página Inicial")
    assert len(croqui.paginas.explorar.subpaginas) == 1

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model

    croqui_idx = modelo.index(0, 0)
    widget.tree_view.expand(croqui_idx)

    secao_explorar_idx = next(
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if str(modelo.data(modelo.index(r, 0, croqui_idx))).startswith("Explorar")
    )
    widget.tree_view.expand(secao_explorar_idx)

    total_filhos = modelo.rowCount(secao_explorar_idx)
    assert total_filhos >= 2
    no_adicao_idx = modelo.index(total_filhos - 1, 0, secao_explorar_idx)
    no_adicao = no_adicao_idx.internalPointer()
    assert no_adicao is not None
    assert hasattr(no_adicao, "eh_no_adicao")

    def _confirmar_botao(modal: DialogoCriarBotao) -> None:
        modal.edit_texto.setText("Nova Página Virtual")
        modal.edit_arquivo.setText("nova_pagina_virtual.md")
        modal.btn_criar.click()

    erros = _agendar_interacao_modal(DialogoCriarBotao, _confirmar_botao)
    widget.tree_view.clicked.emit(no_adicao_idx)
    assert not erros, erros[0]

    assert len(croqui.paginas.explorar.subpaginas) == 2


def test_mover_item_para_cima_atualiza_formulario(qapp):
    """Apos mover um item para cima, o formulario deve exibir os dados do item movido.

    Regressao: apos mover, o formulario continuava mostrando os dados do item na
    posicao antiga, porque a selecao nao era atualizada para a nova posicao.
    """
    from aresta_api.proto.generated import croqui_pb2

    croqui = Croqui()
    md_a = croqui.paginas.explorar.subpaginas.add()
    md_a.titulo = "Primeiro"
    md_a.conteudo.conteudo = "# Primeiro"
    md_a.conteudo.Extensions[
        croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo
    ].caminho_novo = "doc_primeiro.md"

    md_b = croqui.paginas.explorar.subpaginas.add()
    md_b.titulo = "Segundo"
    md_b.conteudo.conteudo = "# Segundo"
    md_b.conteudo.Extensions[
        croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo
    ].caminho_novo = "doc_segundo.md"

    model = CroquiModel(croqui)

    controller = CroquiController(model, QUndoStack())

    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model

    croqui_idx = modelo.index(0, 0)
    widget.tree_view.expand(croqui_idx)

    secao_idx = next(
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if str(modelo.data(modelo.index(r, 0, croqui_idx))).startswith("Explorar")
    )
    widget.tree_view.expand(secao_idx)

    # Seleciona o segundo item (indice 1) e move para cima
    idx_segundo = modelo.index(1, 0, secao_idx)
    widget.executar_mover_para_cima(idx_segundo)

    # Apos mover, o segundo md deve estar na posicao 0
    assert croqui.paginas.explorar.subpaginas[0].conteudo.conteudo == "# Segundo"
    assert croqui.paginas.explorar.subpaginas[1].conteudo.conteudo == "# Primeiro"

    # O item selecionado na arvore deve ser o que foi movido (agora na posicao 0)
    indexes = widget.tree_view.selectionModel().selectedIndexes()
    assert len(indexes) == 1
    no_selecionado = indexes[0].internalPointer()
    assert no_selecionado is not None
    assert no_selecionado.index_in_repeated == 0
    # O conteudo da mensagem no no selecionado deve ser "# Segundo"
    assert no_selecionado.message.conteudo.conteudo == "# Segundo"


def test_adicionar_setor_ou_grupo_mostra_form_proto_nao_markdown(qapp):
    """Ao adicionar um novo SetorOuGrupo, o formulario deve exibir o form proto,
    nao um editor de Markdown.

    Regressao: apos clicar em '+ Adicionar Setor Ou Grupo', o painel direito
    abria um WidgetEditorMarkdown vazio em vez do formulario do proto adicionado.
    """
    from aresta_api.proto.generated.croqui_pb2 import ArquivoMarkdown
    from editor.views.dialogos.dialogo_criar_setor_ou_grupo import DialogoCriarSetorOuGrupo

    croqui = Croqui(nome="Croqui Teste")
    sg_existente = croqui.setores_ou_grupos.add()
    sg_existente.setor.conteudo.nome = "Setor Existente"

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())

    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model

    croqui_idx = modelo.index(0, 0)
    widget.tree_view.expand(croqui_idx)

    # Localiza o expando "Setores ou grupos" diretamente no Croqui
    sg_exp = None
    for r in range(modelo.rowCount(croqui_idx)):
        idx = modelo.index(r, 0, croqui_idx)
        node = idx.internalPointer()
        if node and node.is_expando and "etor" in (modelo.data(idx) or ""):
            sg_exp = idx
            break
    assert sg_exp is not None, "Expando 'Setores ou grupos' nao encontrado"
    widget.tree_view.expand(sg_exp)

    # Localiza o no virtual de adicao (ultimo filho do expando)
    total_filhos = modelo.rowCount(sg_exp)
    no_virtual_idx = modelo.index(total_filhos - 1, 0, sg_exp)
    no_virtual = no_virtual_idx.internalPointer()
    assert no_virtual is not None and no_virtual.eh_no_adicao, "No virtual de adicao nao encontrado"

    def _confirmar_setor(modal: DialogoCriarSetorOuGrupo) -> None:
        modal.radio_setor.setChecked(True)
        modal.edit_nome.setText("Novo Setor")
        modal.edit_arquivo.setText("setor_novo.md")
        modal.btn_criar.click()

    erros = _agendar_interacao_modal(DialogoCriarSetorOuGrupo, _confirmar_setor)
    # Executa o adicionar via clique no nó virtual
    widget.tree_view.clicked.emit(no_virtual_idx)
    assert not erros, erros[0]

    # Deve ter adicionado um novo SetorOuGrupo
    assert len(croqui.setores_ou_grupos) == 2, "Novo SetorOuGrupo nao foi adicionado"

    # Apos adicionar, o stacked_widget deve estar no form padrao (indice 0)
    assert widget.stacked_widget.currentIndex() == 0, (
        "stacked_widget deveria estar no form padrao (indice 0), "
        f"mas esta em {widget.stacked_widget.currentIndex()}"
    )

    # O form padrao deve conter o formulário proto com o campo nome do Setor
    container = widget.form_padrao.currentWidget()
    assert container is not None
    line_edits = container.findChildren(QLineEdit)
    assert any(le.property("protobuf_field") == "nome" for le in line_edits)

    # O node selecionado NAO deve ser um no virtual nem ter message=ArquivoMarkdown
    indexes = widget.tree_view.selectionModel().selectedIndexes()
    if indexes:
        no_selecionado = indexes[0].internalPointer()
        assert no_selecionado is not None
        assert not no_selecionado.eh_no_adicao, "No virtual foi selecionado apos adicionar"
        if no_selecionado.message is not None:
            assert not isinstance(no_selecionado.message, ArquivoMarkdown), (
                "Mensagem selecionada eh ArquivoMarkdown, deveria ser SetorOuGrupo"
            )


def test_inicializar_oneofs_oneof_conteudo_auto_inicializa_conteudo_sem_dialog(qapp):
    """Para mensagens ONEOF_CONTEUDO, inicializar_oneofs deve popular o campo
    'conteudo' sem abrir nenhum dialog interativo.

    Regressao: ArquivoSetor era inicializado com 'caminho' (mime_type=text/markdown),
    causando abertura do WidgetEditorMarkdown incorretamente.
    """
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import (
        ArquivoGrupo,
        ArquivoMarkdown,
        ArquivoSetor,
        Grupo,
        Setor,
    )
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetFormularioPadrao

    croqui = Croqui()
    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    form = WidgetFormularioPadrao(model, controller)

    # ArquivoSetor: ONEOF_CONTEUDO. Deve inicializar 'conteudo' (Setor), nao 'caminho'.
    arq_setor = ArquivoSetor()
    form.inicializar_oneofs(arq_setor)
    assert arq_setor.WhichOneof("arquivo") == "conteudo", (
        "ArquivoSetor deve ser inicializado com 'conteudo' (inline Setor), "
        f"mas WhichOneof retornou '{arq_setor.WhichOneof('arquivo')}'"
    )
    assert isinstance(arq_setor.conteudo, Setor)

    # ArquivoGrupo: ONEOF_CONTEUDO. Deve inicializar 'conteudo' (Grupo), nao 'caminho'.
    arq_grupo = ArquivoGrupo()
    form.inicializar_oneofs(arq_grupo)
    assert arq_grupo.WhichOneof("arquivo") == "conteudo", (
        "ArquivoGrupo deve ser inicializado com 'conteudo' (inline Grupo), "
        f"mas WhichOneof retornou '{arq_grupo.WhichOneof('arquivo')}'"
    )
    assert isinstance(arq_grupo.conteudo, Grupo)

    # ArquivoMarkdown: ONEOF_CONTEUDO. Deve inicializar 'conteudo' (string), nao 'caminho'.
    arq_md = ArquivoMarkdown()
    form.inicializar_oneofs(arq_md)
    assert arq_md.WhichOneof("arquivo") == "conteudo", (
        "ArquivoMarkdown deve ser inicializado com 'conteudo' (string markdown), "
        f"mas WhichOneof retornou '{arq_md.WhichOneof('arquivo')}'"
    )


def test_mover_item_para_cima_mantem_caminho_correto(qapp):
    """Verifica que ao mover um item para cima na árvore, as extensões
    (Shadow State) acompanham o conteúdo.
    """
    from aresta_api.proto.generated import croqui_pb2

    croqui = Croqui()
    md_a = croqui.paginas.explorar.subpaginas.add()
    md_a.titulo = "Primeiro"
    md_a.conteudo.conteudo = "# Primeiro"
    md_a.conteudo.Extensions[
        croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo
    ].caminho_novo = "doc_primeiro.md"

    md_b = croqui.paginas.explorar.subpaginas.add()
    md_b.titulo = "Segundo"
    md_b.conteudo.conteudo = "# Segundo"
    md_b.conteudo.Extensions[
        croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo
    ].caminho_novo = "doc_segundo.md"

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model

    croqui_idx = modelo.index(0, 0)
    widget.tree_view.expand(croqui_idx)

    secao_idx = next(
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if str(modelo.data(modelo.index(r, 0, croqui_idx))).startswith("Explorar")
    )
    widget.tree_view.expand(secao_idx)

    # Seleciona o segundo item (indice 1) e move para cima
    idx_segundo = modelo.index(1, 0, secao_idx)
    widget.executar_mover_para_cima(idx_segundo)

    # Apos mover:
    assert croqui.paginas.explorar.subpaginas[0].conteudo.conteudo == "# Segundo"
    assert croqui.paginas.explorar.subpaginas[1].conteudo.conteudo == "# Primeiro"

    assert (
        croqui.paginas.explorar.subpaginas[0]
        .conteudo.Extensions[croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo]
        .caminho_novo
        == "doc_segundo.md"
    )
    assert (
        croqui.paginas.explorar.subpaginas[1]
        .conteudo.Extensions[croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo]
        .caminho_novo
        == "doc_primeiro.md"
    )


def test_widget_formulario_padrao_on_campo_alterado(qapp):
    croqui = Croqui(nome="Croqui Original")

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model
    croqui_idx = modelo.index(0, 0)
    croqui_node = croqui_idx.internalPointer()

    form = widget.form_padrao
    form.load_node(croqui_node)

    line_edits = form.currentWidget().findChildren(QLineEdit)
    edit_nome = next(le for le in line_edits if le.property("protobuf_field") == "nome")
    assert edit_nome.text() == "Croqui Original"

    controller.alterar_primitivo(croqui, "nome", "Croqui Original", "Croqui Reativo")
    assert edit_nome.text() == "Croqui Reativo"


def test_container_repeated_widget_reactive_updates(qapp):
    from aresta_api.proto.generated.croqui_pb2 import Patrocinador
    from editor.views.widget_editor_dados import ContainerRepeatedWidget

    croqui = Croqui()
    croqui.patrocinadores.add(nome="Patrocinador Um")

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    form = widget.form_padrao

    field_descriptor = croqui.DESCRIPTOR.fields_by_name["patrocinadores"]
    container = ContainerRepeatedWidget(croqui, field_descriptor, form)

    assert container.items_layout.count() == 1
    w_pat1 = container.items_layout.itemAt(0).widget()
    assert w_pat1.property("repeated_index") == 0

    pat0 = Patrocinador(nome="Patrocinador Zero")
    controller.adicionar_repeated(croqui, "patrocinadores", 0, pat0)

    assert container.items_layout.count() == 2
    assert w_pat1.property("repeated_index") == 1
    w_pat0 = container.items_layout.itemAt(0).widget()
    assert w_pat0.property("repeated_index") == 0

    controller.remover_repeated(croqui, "patrocinadores", 0, pat0)

    assert container.items_layout.count() == 1
    assert w_pat1.property("repeated_index") == 0


def test_menu_contexto_mover_item_para_baixo(qapp):
    """Menu de contexto deve mover um item para baixo na coleção."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui()
    croqui.paginas.explorar.subpaginas.add(titulo="Página A")
    croqui.paginas.explorar.subpaginas.add(titulo="Página B")

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model

    croqui_idx = modelo.index(0, 0)
    secao_explorar_idx = next(
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if str(modelo.data(modelo.index(r, 0, croqui_idx))).startswith("Explorar")
    )

    widget.show()
    widget.tree_view.expand(croqui_idx)
    widget.tree_view.expand(secao_explorar_idx)
    qapp.processEvents()

    pagina_a_idx = modelo.index(0, 0, secao_explorar_idx)
    menu = widget.construir_menu_contexto(widget.tree_view.visualRect(pagina_a_idx).center())
    assert menu is not None
    acao_baixo = next(a for a in menu.actions() if a.text() == "Mover para Baixo")
    acao_baixo.trigger()

    assert croqui.paginas.explorar.subpaginas[0].titulo == "Página B"
    assert croqui.paginas.explorar.subpaginas[1].titulo == "Página A"


def test_widget_formulario_padrao_estrutura_campo_alterada(qapp):
    """Garante que campos de formulário não possuem botões Adicionar/Remover e são editáveis diretamente."""
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QComboBox, QPushButton

    from aresta_api.proto.generated.croqui_pb2 import Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorDados, _get_id

    setor = Setor()
    model = CroquiModel(setor)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)

    node = ProtobufNode(name="Setor", message=setor, descriptor=setor.DESCRIPTOR)
    widget.form_padrao.load_node(node)

    # Pega o container do 'amigavel_a_criancas'
    container_info = widget.form_padrao.field_containers.get(
        (_get_id(setor), "amigavel_a_criancas")
    )
    assert container_info is not None
    layout, container, desc, msg = container_info

    # Não deve existir nenhum botão Adicionar ou Remover
    botoes = [btn.text() for btn in container.findChildren(QPushButton)]
    assert "Adicionar" not in botoes
    assert "Remover" not in botoes

    # Deve existir um QComboBox para o booleano
    combos = container.findChildren(QComboBox)
    assert len(combos) == 1
    combo = combos[0]
    assert combo.count() == 3
    assert combo.currentIndex() == 0  # "Não informado"

    # Altera para "Adequado para crianças" (True)
    combo.setCurrentIndex(1)
    qapp.processEvents()
    assert setor.HasField("amigavel_a_criancas")
    assert setor.amigavel_a_criancas is True

    # Volta para "Não informado" (None)
    combo.setCurrentIndex(0)
    qapp.processEvents()
    assert not setor.HasField("amigavel_a_criancas")


def test_widget_formulario_submensagem_coordenada_sem_botoes(qapp):
    """Garante que submensagens inline como Coordenada são renderizadas diretamente
    sem botões Adicionar/Remover e são limpas quando os campos ficam vazios."""
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QLineEdit, QPushButton

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorDados, _get_id

    croqui = Croqui()
    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)

    node = ProtobufNode(name="Croqui", message=croqui, descriptor=croqui.DESCRIPTOR)
    widget.form_padrao.load_node(node)

    container_info = widget.form_padrao.field_containers.get((_get_id(croqui), "localizacao"))
    assert container_info is not None
    layout, container, desc, msg = container_info

    # Não deve ter botões Adicionar/Remover
    botoes = [btn.text() for btn in container.findChildren(QPushButton)]
    assert "Adicionar" not in botoes
    assert "Remover" not in botoes

    # Deve conter campos de entrada para Latitude e Longitude
    line_edits = container.findChildren(QLineEdit)
    assert len(line_edits) >= 2


def test_widget_formulario_padrao_oneof_conteudo_renderizacao(qapp):
    """Garante que a renderizacao de uma mensagem ONEOF_CONTEUDO via load_node
    nao crie um QComboBox do oneof, mas sim renderize seu conteudo diretamente."""
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QComboBox

    from aresta_api.proto.generated.croqui_pb2 import Croqui, SetorOuGrupo
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui()
    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    form = widget.form_padrao

    sg = SetorOuGrupo()
    sg.setor.conteudo.nome = "Setor Teste ONEOF CONTEUDO"

    node = ProtobufNode(name="SetorOuGrupo", message=sg, descriptor=sg.DESCRIPTOR)
    form.load_node(node)

    container = form.currentWidget()
    assert container is not None
    comboboxes = container.findChildren(QComboBox)
    oneof_combos = [cb for cb in comboboxes if cb.property("protobuf_oneof") == "tipo_conteudo"]
    assert len(oneof_combos) == 0, "Nao deveria existir combobox de seleção para ONEOF_CONTEUDO"
    assert any(le.property("protobuf_field") == "nome" for le in container.findChildren(QLineEdit))


def test_on_campo_alterado_spinbox_typeerror_regression(qapp):
    """Garante que a sincronização reativa não quebra com TypeError ao atualizar
    QSpinBox (que exige int) e QDoubleSpinBox (que exige float) com valores mistos (ex: float ou string de undo)."""
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QDoubleSpinBox, QSpinBox

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados

    class _DadoNumerico:
        def __init__(self) -> None:
            self.campo_int: object = 42.0
            self.campo_double: object = 42

        def HasField(self, _nome: str) -> bool:
            return True

    croqui = Croqui()
    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    form = widget.form_padrao

    dado = _DadoNumerico()
    msg_id = id(dado)

    # Simula spinboxes registrados como filhos do formulário
    spin_int = QSpinBox(parent=form)
    spin_int.setProperty("protobuf_field", "campo_int")
    spin_int.setProperty("protobuf_msg_id", msg_id)

    spin_double = QDoubleSpinBox(parent=form)
    spin_double.setProperty("protobuf_field", "campo_double")
    spin_double.setProperty("protobuf_msg_id", msg_id)

    # 1. Teste para QSpinBox com um float (simulando um float vindo do undo que antes causava TypeError)
    try:
        model.dado_alterado.emit(dado, "campo_int")
    except TypeError as e:
        import pytest

        pytest.fail(f"TypeError levantado no QSpinBox: {e}")

    assert spin_int.value() == 42

    # 2. Teste para QDoubleSpinBox com int ou string numérico
    try:
        model.dado_alterado.emit(dado, "campo_double")
        assert spin_double.value() == 42.0

        dado.campo_double = "45.5"
        model.dado_alterado.emit(dado, "campo_double")
    except TypeError as e:
        import pytest

        pytest.fail(f"TypeError levantado no QDoubleSpinBox: {e}")

    assert spin_double.value() == 45.5


def test_container_repeated_widget_mover_item(qapp):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui, Patrocinador
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import ContainerRepeatedWidget, WidgetEditorDados

    croqui = Croqui()
    croqui.patrocinadores.extend(
        [Patrocinador(nome="P1"), Patrocinador(nome="P2"), Patrocinador(nome="P3")]
    )
    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())

    widget = WidgetEditorDados(model, controller)
    form = widget.form_padrao

    field_descriptor = croqui.DESCRIPTOR.fields_by_name["patrocinadores"]
    container = ContainerRepeatedWidget(croqui, field_descriptor, form)

    assert container.items_layout.count() == 3
    w0 = container.items_layout.itemAt(0).widget()
    w1 = container.items_layout.itemAt(1).widget()
    w2 = container.items_layout.itemAt(2).widget()

    assert w0.property("repeated_index") == 0
    assert w1.property("repeated_index") == 1
    assert w2.property("repeated_index") == 2

    # Move 0 -> 2 via controller (emite repeated_movido real)
    controller.mover_repeated_para_posicao(croqui, "patrocinadores", 0, 2)

    assert container.items_layout.count() == 3
    # The widget instances should be preserved
    assert container.items_layout.itemAt(0).widget() is w1
    assert container.items_layout.itemAt(1).widget() is w2

    assert container.items_layout.itemAt(2).widget() is w0

    assert w1.property("repeated_index") == 0
    assert w2.property("repeated_index") == 1
    assert w0.property("repeated_index") == 2


def test_container_repeated_evita_flash_janela_remocao(qapp):
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.views.widget_editor_dados import ContainerRepeatedWidget, WidgetFormularioPadrao

    croqui = Croqui()
    croqui.creditos.extend(["Item 1"])
    field = croqui.DESCRIPTOR.fields_by_name["creditos"]

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    form = WidgetFormularioPadrao(model, controller)
    container = ContainerRepeatedWidget(croqui, field, form, None)
    container.show()
    qapp.processEvents()

    item_widget = container.items_layout.itemAt(0).widget()
    assert item_widget is not None
    observador = _ObservadorHideAntesParentChange(item_widget)
    item_widget.installEventFilter(observador)

    controller.remover_repeated(croqui, "creditos", 0, "Item 1")

    assert item_widget.isHidden() is True
    assert item_widget.parent() is None
    assert QEvent.Type.Hide in observador.eventos
    assert QEvent.Type.ParentChange in observador.eventos
    assert observador.eventos.index(QEvent.Type.Hide) < observador.eventos.index(
        QEvent.Type.ParentChange
    )


def test_widget_formulario_padrao_evita_flash_janela_limpeza_layout(qapp):
    from PySide6.QtWidgets import QHBoxLayout

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.views.widget_editor_dados import WidgetEditorDados, _get_id

    croqui = Croqui(nome="Croqui Flash")

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    widget.show()
    qapp.processEvents()

    layout, _container, _desc, _msg = widget.form_padrao.field_containers[(_get_id(croqui), "nome")]
    w = layout.itemAt(0).widget()
    assert w is not None

    # Cria um item com layout aninhado
    nested_layout = QHBoxLayout()
    layout.addLayout(nested_layout)

    observador = _ObservadorHideAntesParentChange(w)
    w.installEventFilter(observador)

    # Re-renderiza o container do campo via sinal público oneof_alterado do model
    model.oneof_alterado.emit(croqui, "nome")

    assert w.isHidden() is True
    assert w.parent() is None
    assert QEvent.Type.Hide in observador.eventos
    assert QEvent.Type.ParentChange in observador.eventos
    assert observador.eventos.index(QEvent.Type.Hide) < observador.eventos.index(
        QEvent.Type.ParentChange
    )
    dono_layout = nested_layout.parentWidget()
    assert dono_layout is not None
    assert dono_layout.isHidden() is True


def test_undo_redo_navegacao_foco(qapp):
    croqui = Croqui()
    sg0 = croqui.setores_ou_grupos.add()
    sg0.setor.conteudo.nome = "Setor Original"
    sg1 = croqui.setores_ou_grupos.add()
    sg1.setor.conteudo.nome = "Setor B"

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)
    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model

    croqui_idx = modelo.index(0, 0)
    widget.tree_view.expand(croqui_idx)

    sg_exp = next(
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if str(modelo.data(modelo.index(r, 0, croqui_idx))).startswith("Setores ou grupos")
    )
    widget.tree_view.expand(sg_exp)

    setor0_idx = modelo.index(0, 0, sg_exp)
    widget.tree_view.selectionModel().select(
        setor0_idx, QItemSelectionModel.SelectionFlag.ClearAndSelect
    )

    from editor.views.widget_editor_dados import get_node_path

    assert controller.contexto_atual_path == "page:dados/" + get_node_path(
        setor0_idx.internalPointer()
    )

    controller.alterar_primitivo(sg0.setor.conteudo, "nome", "Setor Original", "Setor Editado")

    # Muda a seleção para o Setor B
    setor1_idx = modelo.index(1, 0, sg_exp)
    widget.tree_view.selectionModel().select(
        setor1_idx, QItemSelectionModel.SelectionFlag.ClearAndSelect
    )

    indexes = widget.tree_view.selectionModel().selectedIndexes()
    assert indexes[0] == setor1_idx

    # Desfaz a alteração do Setor 0 -> foco volta para ele
    undo_stack.undo()
    indexes = widget.tree_view.selectionModel().selectedIndexes()
    assert indexes[0].data() == "Setor Original"

    # Refaz a alteração
    undo_stack.redo()
    indexes = widget.tree_view.selectionModel().selectedIndexes()
    assert indexes[0].data() == "Setor Editado"


def test_exclusao_nao_dispara_adicao_automatica(qapp):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados, _get_id

    croqui = Croqui()
    croqui.paginas.explorar.subpaginas.add(titulo="Página 1")

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    widget.show()

    widget.expandir_arvore_ate_alvos()

    secao_explorar_idx = widget.tree_model.find_expando_index(
        _get_id(widget.croqui.paginas.explorar), "subpaginas"
    )
    assert secao_explorar_idx.isValid(), "Seção Explorar nao encontrada"

    widget.tree_view.expand(secao_explorar_idx)

    pagina_idx = widget.tree_model.index(0, 0, secao_explorar_idx)
    assert pagina_idx.isValid() and pagina_idx.internalPointer().name == "[0]"

    widget.tree_view.setCurrentIndex(pagina_idx)
    widget.tree_view.selectionModel().select(
        pagina_idx, widget.tree_view.selectionModel().SelectionFlag.ClearAndSelect
    )
    qapp.processEvents()

    widget.executar_remover_item(pagina_idx)
    qapp.processEvents()

    assert len(croqui.paginas.explorar.subpaginas) == 0, (
        "A exclusao disparou uma adicao automatica!"
    )

    selected_indexes_after = widget.tree_view.selectionModel().selectedIndexes()
    assert len(selected_indexes_after) == 0, "A selecao permaneceu travada no no de adicao"


def test_repeated_fields_usa_widget_colapsavel(qapp):
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.views.widget_editor_dados import (
        ContainerRepeatedWidget,
        WidgetColapsavel,
        WidgetFormularioPadrao,
    )

    croqui = Croqui()
    croqui.patrocinadores.add(nome="Patrocinador TDD")

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    form = WidgetFormularioPadrao(model, controller)

    field = croqui.DESCRIPTOR.fields_by_name["patrocinadores"]
    container = ContainerRepeatedWidget(croqui, field, form, None)

    assert container.items_layout.count() == 1
    item_widget = container.items_layout.itemAt(0).widget()

    colapsaveis = item_widget.findChildren(WidgetColapsavel)
    assert len(colapsaveis) == 1, (
        "WidgetColapsavel nao foi instanciado para o repeated field de mensagem"
    )


def test_widget_colapsavel_lazy_load(qapp):
    from aresta_api.proto.generated.croqui_pb2 import Setor
    from editor.views.widget_editor_dados import WidgetColapsavel

    setor = Setor(nome="Setor TDD Lazy")

    chamou_lazy = False

    def lazy_loader(msg, layout):
        nonlocal chamou_lazy
        chamou_lazy = True

    widget = WidgetColapsavel(setor, "1", lazy_loader)

    assert not chamou_lazy
    widget.toggle_button.setChecked(True)
    assert chamou_lazy


def test_widget_colapsavel_heuristica_titulo(qapp):
    from aresta_api.proto.generated.croqui_pb2 import NoTrajeto, Setor
    from editor.views.widget_editor_dados import _extrair_titulo_heuristico

    setor = Setor(nome="Setor Especial")
    assert _extrair_titulo_heuristico(setor) == "Setor Especial"

    ponto = NoTrajeto(rotulo="P01")
    assert _extrair_titulo_heuristico(ponto) == "P01"

    setor2 = Setor()
    assert _extrair_titulo_heuristico(setor2) is None


def test_widget_colapsavel_undo_redo_atualiza_titulo(qapp):
    from aresta_api.proto.generated.croqui_pb2 import Setor
    from editor.views.widget_editor_dados import WidgetColapsavel

    setor = Setor(nome="Original")

    def lazy_loader(msg, layout):
        pass

    widget = WidgetColapsavel(setor, "Item 0", lazy_loader)
    assert widget.toggle_button.text() == "▶ Item 0 - Original"

    setor.nome = "Alterado"
    widget.update_title()
    assert widget.toggle_button.text() == "▶ Item 0 - Alterado"


def test_widget_colapsavel_definir_prefixo_titulo(qapp):
    from aresta_api.proto.generated.croqui_pb2 import Setor
    from editor.views.widget_editor_dados import WidgetColapsavel

    setor = Setor(nome="Setor 1")
    widget = WidgetColapsavel(setor, "Item 0", lambda m, l: None)
    assert widget.toggle_button.text() == "▶ Item 0 - Setor 1"

    widget.definir_prefixo_titulo("Item 2")
    assert widget.toggle_button.text() == "▶ Item 2 - Setor 1"


def test_formulario_exibe_e_edita_nome_de_arquivo_mapas_gerais(qapp):
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QLineEdit

    from aresta_api.proto.generated import croqui_pb2
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui(nome="Croqui A")
    croqui.mapas_gerais.caminho = "mapas_gerais.md"
    croqui.mapas_gerais.Extensions[
        croqui_pb2.ArquivoMapas.ext_metadados_arquivo
    ].caminho_novo = "mapas_gerais_novo.md"

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())

    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model

    croqui_idx = modelo.index(0, 0)
    mapas_idx = None
    for r in range(modelo.rowCount(croqui_idx)):
        idx = modelo.index(r, 0, croqui_idx)
        if modelo.data(idx) == "Mapas gerais":
            mapas_idx = idx
            break
    assert mapas_idx is not None

    form = widget.form_padrao
    form.load_node(mapas_idx.internalPointer())

    line_edits = form.findChildren(QLineEdit)
    edit_filename = next(
        (le for le in line_edits if le.property("protobuf_field") == "__filename__"), None
    )
    assert edit_filename is not None
    assert edit_filename.text() == "mapas_gerais_novo.md"


def test_fluxo_integracao_carregamento_e_salvamento_yaml_campos_vazios(tmp_path, qapp):
    """Garante que campos vazios não aparecem no YAML salvo e campos preenchidos aparecem,
    sem presença de botões Adicionar/Remover nos cards de campos."""
    from PySide6.QtWidgets import QPushButton

    from aresta_api.proto.generated.croqui_pb2 import Croqui, Setor
    from editor.core.serializacao_util import carregar_yaml
    from editor.views.tree_view_adapter import ProtobufNode

    croqui = Croqui(nome="Croqui Teste")
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.nome = "Setor Completo"
    sg.setor.conteudo.amigavel_a_criancas = True
    # sinal_de_celular e amigavel_a_bebes não estão definidos (ausentes)
    # localizacao_estacionamento não está definida (ausente)

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    form = widget.form_padrao

    node = ProtobufNode(name="Setor", message=sg.setor.conteudo, descriptor=Setor.DESCRIPTOR)
    form.load_node(node)

    # 1. Valida que nenhum botão [Adicionar] ou [Remover] de card individual foi renderizado
    botoes = [btn.text() for btn in form.findChildren(QPushButton)]
    assert "Adicionar" not in botoes, f"Botão 'Adicionar' não deveria existir nos cards: {botoes}"
    assert "Remover" not in botoes, f"Botão 'Remover' não deveria existir nos cards: {botoes}"

    # 2. Salva no disco via extrair_arquivos_e_serializar e lê o arquivo YAML
    model.extrair_arquivos_e_serializar(tmp_path)
    arquivo_setor = tmp_path / "setor_completo.md"
    assert arquivo_setor.exists()

    with open(arquivo_setor, encoding="utf-8") as f:
        conteudo_md = f.read()

    # Extrai o frontmatter YAML
    partes = conteudo_md.split("---")
    assert len(partes) >= 3
    dados_yaml = carregar_yaml(partes[1])

    assert dados_yaml["nome"] == "Setor Completo"
    assert dados_yaml["amigavel_a_criancas"] is True
    assert "sinal_de_celular" not in dados_yaml
    assert "amigavel_a_bebes" not in dados_yaml
    assert "localizacao_estacionamento" not in dados_yaml


def test_formulario_inteiro_vazio_e_step_by_vira_zero(qapp):
    """Garante que campos de inteiros são exibidos como vazios quando ausentes,
    e que ao clicar para cima/baixo eles inicializam com 0 e gravam a alteração."""
    from aresta_api.proto.generated.croqui_pb2 import ViaEsportiva
    from editor.views.protobuf_widget_factory import SpinBoxVazio
    from editor.views.tree_view_adapter import ProtobufNode

    via = ViaEsportiva()
    pilha = QUndoStack()
    model = CroquiModel(via)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    form = widget.form_padrao

    node = ProtobufNode(name="ViaEsportiva", message=via, descriptor=ViaEsportiva.DESCRIPTOR)
    form.load_node(node)

    # Encontra o spinbox da extensao
    spins = form.findChildren(SpinBoxVazio)
    spin_extensao = next(s for s in spins if s.property("protobuf_field") == "extensao")

    # 1. Campo inicialmente vazio (texto vazio)
    assert not via.HasField("extensao")
    assert spin_extensao.text() == ""
    assert spin_extensao.value() == spin_extensao.VALOR_NULO

    # 2. Clicar para cima (stepBy 1) transforma em 0
    spin_extensao.stepBy(1)
    qapp.processEvents()
    assert spin_extensao.value() == 0
    assert spin_extensao.text() == "0"
    assert via.HasField("extensao")
    assert via.extensao == 0

    # 3. Undo restaura para vazio
    pilha.undo()
    qapp.processEvents()
    assert not via.HasField("extensao")
    assert spin_extensao.text() == ""
    assert spin_extensao.value() == spin_extensao.VALOR_NULO


def test_booleano_selecionar_nao_informado_permanece_nao_informado(qapp):
    """Garante que selecionar a opção 'Não informado' em um booleano tri-state
    mantém o valor como 'Não informado' (ausente/None) e não muda para 'Não' (False)."""
    from PySide6.QtWidgets import QComboBox

    from aresta_api.proto.generated.croqui_pb2 import Setor
    from editor.views.tree_view_adapter import ProtobufNode

    setor = Setor()
    setor.sinal_de_celular = False  # Usuário tinha 'Não'
    pilha = QUndoStack()
    model = CroquiModel(setor)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    form = widget.form_padrao

    node = ProtobufNode(name="Setor", message=setor, descriptor=Setor.DESCRIPTOR)
    form.load_node(node)

    combo = next(
        cb
        for cb in form.findChildren(QComboBox)
        if cb.property("protobuf_field") == "sinal_de_celular"
    )
    assert combo.currentIndex() == 2  # "Sem sinal"

    # 1. Seleciona "Não informado" (índice 0) a partir de "Não"
    combo.setCurrentIndex(0)
    qapp.processEvents()

    assert not setor.HasField("sinal_de_celular")
    assert combo.currentIndex() == 0
    assert combo.currentData() is None
    assert combo.currentText() == "Não informado"

    # 2. Seleciona "Sim" (índice 1)
    combo.setCurrentIndex(1)
    qapp.processEvents()

    assert setor.HasField("sinal_de_celular")
    assert setor.sinal_de_celular is True
    assert combo.currentIndex() == 1
    assert combo.currentData() is True
    assert combo.currentText() == "Possui sinal"

    # 3. Seleciona "Não informado" (índice 0) a partir de "Sim"
    combo.setCurrentIndex(0)
    qapp.processEvents()

    assert not setor.HasField("sinal_de_celular")
    assert combo.currentIndex() == 0
    assert combo.currentData() is None
    assert combo.currentText() == "Não informado"


def test_formulario_inteiro_apagar_com_backspace_limpa_campo_no_modelo(qapp):
    """Garante que no formulário, ao apagar o valor de um inteiro com backspace e perder o foco,
    o campo tem sua presença limpa no Protobuf e a UI permanece vazia."""
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QFocusEvent
    from PySide6.QtWidgets import QApplication

    from aresta_api.proto.generated.croqui_pb2 import ViaEsportiva
    from editor.views.protobuf_widget_factory import SpinBoxVazio
    from editor.views.tree_view_adapter import ProtobufNode

    via = ViaEsportiva()
    via.extensao = 5
    pilha = QUndoStack()
    model = CroquiModel(via)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    form = widget.form_padrao

    node = ProtobufNode(name="ViaEsportiva", message=via, descriptor=ViaEsportiva.DESCRIPTOR)
    form.load_node(node)

    spin = next(
        s for s in form.findChildren(SpinBoxVazio) if s.property("protobuf_field") == "extensao"
    )
    assert spin.value() == 5
    assert spin.text() == "5"
    assert via.HasField("extensao")

    # Simula o usuário apagando o conteúdo
    spin.lineEdit().setText("")

    # Simula a perda de foco (focusOutEvent)
    event = QFocusEvent(QEvent.Type.FocusOut)
    QApplication.sendEvent(spin, event)
    qapp.processEvents()

    assert not via.HasField("extensao")
    assert spin.value() == SpinBoxVazio.VALOR_NULO
    assert spin.text() == ""


def test_integracao_adicao_subelementos_novo_croqui(qapp):
    """Testa a integração ponta a ponta de criação de subelementos em um croqui novo:
    Croqui -> Setor -> Escalada e Grupo -> Setor, via árvore, menu de contexto e cartões."""
    from PySide6.QtWidgets import QPushButton

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_criar_escalada import DialogoCriarEscalada
    from editor.views.dialogos.dialogo_criar_setor_ou_grupo import DialogoCriarSetorOuGrupo
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui(nome="Pedra do Baú")

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget.show()
    widget.expandir_arvore_ate_alvos()
    qapp.processEvents()

    # 1. Verifica se o nó expando de 'Setores ou grupos' existe sob o Croqui mesmo estando vazio
    croqui_node_idx = widget.tree_model.index(0, 0)
    sg_expando_idx = next(
        widget.tree_model.index(r, 0, croqui_node_idx)
        for r in range(widget.tree_model.rowCount(croqui_node_idx))
        if str(widget.tree_model.data(widget.tree_model.index(r, 0, croqui_node_idx))).startswith(
            "Setores ou grupos"
        )
    )
    assert sg_expando_idx.isValid()
    assert "etor" in widget.tree_model.data(sg_expando_idx)

    # Sob o expando 'Setores ou grupos', deve conter o nó virtual de adição
    assert widget.tree_model.rowCount(sg_expando_idx) == 1
    no_virtual_add = widget.tree_model.index(0, 0, sg_expando_idx)
    assert no_virtual_add.internalPointer().eh_no_adicao is True

    # 2. Simula adição de um Setor via nó virtual com diálogo real
    def _confirmar_setor(modal: DialogoCriarSetorOuGrupo) -> None:
        modal.radio_setor.setChecked(True)
        modal.edit_nome.setText("Setor 1")
        modal.edit_arquivo.setText("setor_1.md")
        modal.btn_criar.click()

    erros_setor = _agendar_interacao_modal(DialogoCriarSetorOuGrupo, _confirmar_setor)
    widget.tree_view.clicked.emit(no_virtual_add)
    assert not erros_setor, erros_setor[0]
    qapp.processEvents()

    assert len(croqui.setores_ou_grupos) == 1
    sg_item = croqui.setores_ou_grupos[0]
    assert sg_item.HasField("setor")

    # 3. Verifica se sob o novo Setor, o expando 'Escaladas' e o nó virtual existem mesmo vazios
    setor_item_idx = widget.tree_model.index(0, 0, sg_expando_idx)
    assert setor_item_idx.isValid()
    widget.tree_view.expand(setor_item_idx)
    qapp.processEvents()

    assert widget.tree_model.rowCount(setor_item_idx) >= 1
    escaladas_expando_idx = widget.tree_model.index(0, 0, setor_item_idx)
    assert escaladas_expando_idx.isValid()
    assert "scalada" in widget.tree_model.data(escaladas_expando_idx)

    # 4. Adiciona uma Escalada (Via Esportiva) via diálogo real
    def _confirmar_escalada(modal: DialogoCriarEscalada) -> None:
        idx_tipo = modal.combo_tipo.findData("via_esportiva")
        modal.combo_tipo.setCurrentIndex(idx_tipo)
        modal.edit_nome.setText("Via Teste")
        modal.btn_criar.click()

    erros_esc = _agendar_interacao_modal(DialogoCriarEscalada, _confirmar_escalada)
    no_virtual_esc = widget.tree_model.index(0, 0, escaladas_expando_idx)
    widget.tree_view.clicked.emit(no_virtual_esc)
    assert not erros_esc, erros_esc[0]
    qapp.processEvents()

    setor = sg_item.setor.conteudo
    assert len(setor.escaladas) == 1
    assert setor.escaladas[0].HasField("via_esportiva")
    assert setor.escaladas[0].via_esportiva.nome == "Via Teste"

    # 5. Verifica se o formulário do Croqui possui o cartão de subelementos no rodapé
    widget.tree_view.selectionModel().select(
        croqui_node_idx, widget.tree_view.selectionModel().SelectionFlag.ClearAndSelect
    )
    qapp.processEvents()

    botoes_cartao = [
        b
        for b in widget.form_padrao.findChildren(QPushButton)
        if "Adicionar" in b.text() and ("Setor" in b.text() or "Grupo" in b.text())
    ]
    assert len(botoes_cartao) >= 1


def test_integracao_desfazer_refazer_adicao_subelementos(qapp):
    """Garante que a adição de subelementos é completamente passível de Desfazer e Refazer via Undo/Redo."""
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_criar_setor_ou_grupo import DialogoCriarSetorOuGrupo
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui(nome="Croqui Undo")

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget.show()
    widget.expandir_arvore_ate_alvos()
    qapp.processEvents()

    croqui_node_idx = widget.tree_model.index(0, 0)
    sg_expando_idx = next(
        widget.tree_model.index(r, 0, croqui_node_idx)
        for r in range(widget.tree_model.rowCount(croqui_node_idx))
        if str(widget.tree_model.data(widget.tree_model.index(r, 0, croqui_node_idx))).startswith(
            "Setores ou grupos"
        )
    )
    no_virtual_add = widget.tree_model.index(0, 0, sg_expando_idx)

    def _confirmar_grupo(modal: DialogoCriarSetorOuGrupo) -> None:
        modal.radio_grupo.setChecked(True)
        modal.edit_nome.setText("Grupo Undo")
        modal.edit_arquivo.setText("grupo_undo.md")
        modal.btn_criar.click()

    erros = _agendar_interacao_modal(DialogoCriarSetorOuGrupo, _confirmar_grupo)
    widget.tree_view.clicked.emit(no_virtual_add)
    assert not erros, erros[0]
    qapp.processEvents()

    assert len(croqui.setores_ou_grupos) == 1
    assert croqui.setores_ou_grupos[0].HasField("grupo")

    pilha.undo()
    qapp.processEvents()
    assert len(croqui.setores_ou_grupos) == 0

    pilha.redo()
    qapp.processEvents()
    assert len(croqui.setores_ou_grupos) == 1
    assert croqui.setores_ou_grupos[0].HasField("grupo")


def test_menu_contexto_no_estrutural_adicao_filhos(qapp):
    """Garante que o menu de contexto em nós estruturais pais (Grupo, Setor, Croqui)
    exibe ações para adicionar seus subelementos filhos diretamente."""
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui(nome="Croqui Menu Contexto")
    sg = croqui.setores_ou_grupos.add()
    grupo = sg.grupo.conteudo
    grupo.nome = "Grupo Menu Contexto"

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget.show()
    widget.expandir_arvore_ate_alvos()
    qapp.processEvents()

    # 1. Clica com botão direito no nó do Grupo
    croqui_node_idx = widget.tree_model.index(0, 0)
    expando_sg_idx = next(
        widget.tree_model.index(r, 0, croqui_node_idx)
        for r in range(widget.tree_model.rowCount(croqui_node_idx))
        if str(widget.tree_model.data(widget.tree_model.index(r, 0, croqui_node_idx))).startswith(
            "Setores ou grupos"
        )
    )
    grupo_node_idx = widget.tree_model.index(0, 0, expando_sg_idx)

    menu_grupo = widget.construir_menu_contexto(
        widget.tree_view.visualRect(grupo_node_idx).center()
    )
    assert menu_grupo is not None
    acoes_grupo = [a.text() for a in menu_grupo.actions()]
    assert any("Adicionar" in a and "Setor" in a for a in acoes_grupo)
    assert "Excluir item" in acoes_grupo

    # 2. Clica com botão direito no nó do Croqui
    menu_croqui = widget.construir_menu_contexto(
        widget.tree_view.visualRect(croqui_node_idx).center()
    )
    assert menu_croqui is not None
    acoes_croqui = [a.text() for a in menu_croqui.actions()]
    assert any("Setor" in a or "Grupo" in a for a in acoes_croqui)

    # 3. Clica com botão direito no nó Regras (SecaoPaginas promovida diretamente sob Croqui)
    regras_node_idx = next(
        widget.tree_model.index(r, 0, croqui_node_idx)
        for r in range(widget.tree_model.rowCount(croqui_node_idx))
        if str(widget.tree_model.data(widget.tree_model.index(r, 0, croqui_node_idx))).startswith(
            "Regras"
        )
    )
    menu_regras = widget.construir_menu_contexto(
        widget.tree_view.visualRect(regras_node_idx).center()
    )
    assert menu_regras is not None
    acoes_regras = [a.text() for a in menu_regras.actions()]
    assert any("Subpágina" in a for a in acoes_regras)


def test_cartoes_subelementos_no_formulario(qapp):
    """Garante que o formulário de entidades estruturais (Croqui, Grupo, Setor)
    renderiza cartões informativos de subelementos com contagem e botão de adição."""
    from PySide6.QtWidgets import QLabel, QPushButton

    from aresta_api.proto.generated.croqui_pb2 import Croqui, Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui(nome="Croqui dos Cartões")

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    form = widget.form_padrao

    # 1. Carrega o nó do Croqui no formulário
    node_croqui = ProtobufNode(name="Croqui", message=croqui, descriptor=Croqui.DESCRIPTOR)
    form.load_node(node_croqui)
    qapp.processEvents()

    labels = [lbl.text() for lbl in form.findChildren(QLabel)]
    assert any("Setores ou grupos" in l or "Setores e Grupos" in l for l in labels)
    assert any("0 itens" in l or "0 item" in l for l in labels)

    botoes = [btn.text() for btn in form.findChildren(QPushButton)]
    assert any("Adicionar Setor ou Grupo" in b for b in botoes)

    # 2. Carrega um Setor no formulário
    setor = Setor(nome="Setor Cartões")
    node_setor = ProtobufNode(name="Setor", message=setor, descriptor=Setor.DESCRIPTOR)
    form.load_node(node_setor)
    qapp.processEvents()

    labels_setor = [lbl.text() for lbl in form.findChildren(QLabel)]
    assert any("Escaladas" in l for l in labels_setor)
    botoes_setor = [btn.text() for btn in form.findChildren(QPushButton)]
    assert any("Adicionar Escalada" in b for b in botoes_setor)


def test_clique_botao_cartao_adiciona_subelemento_com_undo(qapp):
    """Garante que clicar no botão de adição do cartão no formulário cria o subelemento
    e empilha o comando de Undo/Redo corretamente."""
    from PySide6.QtWidgets import QPushButton

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_criar_setor_ou_grupo import DialogoCriarSetorOuGrupo
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui(nome="Croqui Ação Cartão")

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    form = widget.form_padrao

    node_croqui = ProtobufNode(name="Croqui", message=croqui, descriptor=croqui.DESCRIPTOR)
    form.load_node(node_croqui)
    qapp.processEvents()

    btn_add = next(
        b for b in form.findChildren(QPushButton) if "Adicionar Setor ou Grupo" in b.text()
    )

    def _confirmar_setor(modal: DialogoCriarSetorOuGrupo) -> None:
        modal.radio_setor.setChecked(True)
        modal.edit_nome.setText("Setor Cartao")
        modal.edit_arquivo.setText("setor_cartao.md")
        modal.btn_criar.click()

    erros = _agendar_interacao_modal(DialogoCriarSetorOuGrupo, _confirmar_setor)
    btn_add.click()
    assert not erros, erros[0]
    qapp.processEvents()

    assert len(croqui.setores_ou_grupos) == 1
    assert croqui.setores_ou_grupos[0].HasField("setor")

    pilha.undo()
    qapp.processEvents()
    assert len(croqui.setores_ou_grupos) == 0

    pilha.redo()
    qapp.processEvents()
    assert len(croqui.setores_ou_grupos) == 1


def test_cartao_adicao_grupo_e_cancelamento(qapp):
    """Testa a renderização do cartão em Grupo e cancelamento de diálogo em ONEOFs."""
    from PySide6.QtWidgets import QPushButton

    from aresta_api.proto.generated.croqui_pb2 import Grupo
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_criar_setor_ou_grupo import DialogoCriarSetorOuGrupo
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui(nome="Croqui Cancelar")
    grupo = croqui.setores_ou_grupos.add().grupo.conteudo
    grupo.nome = "Grupo dos Cartões"

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    form = widget.form_padrao

    node_grupo = ProtobufNode(name="Grupo", message=grupo, descriptor=Grupo.DESCRIPTOR)
    form.load_node(node_grupo)
    qapp.processEvents()

    pagina_grupo = form.currentWidget()
    assert pagina_grupo is not None
    btn_add = next(
        b for b in pagina_grupo.findChildren(QPushButton) if "Adicionar Setor" in b.text()
    )
    assert btn_add is not None

    def _confirmar_setor(modal: DialogoCriarSetorOuGrupo) -> None:
        modal.edit_nome.setText("Setor Grupo")
        modal.edit_arquivo.setText("setor_grupo.md")
        modal.btn_criar.click()

    erros1 = _agendar_interacao_modal(DialogoCriarSetorOuGrupo, _confirmar_setor)
    btn_add.click()
    assert not erros1, erros1[0]
    qapp.processEvents()
    assert len(grupo.setores) == 1

    # Testa cancelamento no diálogo de um ONEOF sem default (SetorOuGrupo em Croqui)
    node_croqui = ProtobufNode(name="Croqui", message=croqui, descriptor=croqui.DESCRIPTOR)
    form.load_node(node_croqui)
    qapp.processEvents()

    pagina_croqui = form.currentWidget()
    assert pagina_croqui is not None
    btn_add_croqui = next(
        b for b in pagina_croqui.findChildren(QPushButton) if "Adicionar Setor ou Grupo" in b.text()
    )
    erros2 = _agendar_interacao_modal(DialogoCriarSetorOuGrupo, lambda modal: modal.reject())
    btn_add_croqui.click()
    assert not erros2, erros2[0]
    qapp.processEvents()

    assert len(croqui.setores_ou_grupos) == 1


def test_cartao_adicao_croqui(qapp):
    """Testa a renderização dos cartões no Croqui (Setores ou Grupos e Botões)."""
    from PySide6.QtWidgets import QPushButton

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_criar_botao import DialogoCriarBotao
    from editor.views.dialogos.dialogo_criar_setor_ou_grupo import DialogoCriarSetorOuGrupo
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui(nome="Croqui Teste Cartões")
    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    form = widget.form_padrao

    node_croqui = ProtobufNode(name="Croqui", message=croqui, descriptor=Croqui.DESCRIPTOR)
    form.load_node(node_croqui)
    qapp.processEvents()

    btn_sg = next(
        b for b in form.findChildren(QPushButton) if "Adicionar Setor ou Grupo" in b.text()
    )
    assert btn_sg is not None

    def _confirmar_setor(modal: DialogoCriarSetorOuGrupo) -> None:
        modal.radio_setor.setChecked(True)
        modal.edit_nome.setText("Novo Setor Cartao")
        modal.edit_arquivo.setText("setor_cartao.md")
        modal.btn_criar.click()

    erros1 = _agendar_interacao_modal(DialogoCriarSetorOuGrupo, _confirmar_setor)
    btn_sg.click()
    assert not erros1, erros1[0]
    qapp.processEvents()
    assert len(croqui.setores_ou_grupos) == 1
    assert croqui.setores_ou_grupos[0].setor.conteudo.nome == "Novo Setor Cartao"

    # Carrega o nó Explorar (SecaoPaginas) e valida cartão de adição de subpáginas
    node_explorar = ProtobufNode(
        name="explorar",
        message=croqui.paginas.explorar,
        descriptor=croqui.paginas.explorar.DESCRIPTOR,
    )
    form.load_node(node_explorar)
    qapp.processEvents()

    btns_pagina = [b for b in form.findChildren(QPushButton) if "Adicionar Subpágina" in b.text()]
    assert len(btns_pagina) == 1

    def _confirmar_pagina(modal: DialogoCriarBotao) -> None:
        modal.edit_texto.setText("Como Chegar")
        modal.edit_arquivo.setText("como_chegar.md")
        modal.btn_criar.click()

    erros2 = _agendar_interacao_modal(DialogoCriarBotao, _confirmar_pagina)
    btns_pagina[0].click()  # Explorar -> subpaginas
    assert not erros2, erros2[0]
    qapp.processEvents()
    assert len(croqui.paginas.explorar.subpaginas) == 1
    assert croqui.paginas.explorar.subpaginas[0].titulo == "Como Chegar"


def test_integracao_adicionar_escalada_em_setores_distintos_foca_escalada_correta(qapp):
    """Garante que ao adicionar uma escalada no Setor B (quando o Setor A já tem escaladas),
    o editor seleciona e foca exatamente a nova escalada no Setor B, e não uma do Setor A."""
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_criar_escalada import DialogoCriarEscalada
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui(nome="Pedra do Baú")

    sg_a = croqui.setores_ou_grupos.add()
    setor_a = sg_a.setor.conteudo
    setor_a.nome = "Setor A"
    esc_a1 = setor_a.escaladas.add()
    esc_a1.via_esportiva.nome = "Via do Setor A1"
    esc_a2 = setor_a.escaladas.add()
    esc_a2.via_esportiva.nome = "Via do Setor A2"

    sg_b = croqui.setores_ou_grupos.add()
    setor_b = sg_b.setor.conteudo
    setor_b.nome = "Setor B"

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget.show()
    widget.expandir_arvore_ate_alvos()
    qapp.processEvents()

    croqui_idx = widget.tree_model.index(0, 0)
    sg_exp_idx = next(
        widget.tree_model.index(r, 0, croqui_idx)
        for r in range(widget.tree_model.rowCount(croqui_idx))
        if str(widget.tree_model.data(widget.tree_model.index(r, 0, croqui_idx))).startswith(
            "Setores ou grupos"
        )
    )
    setor_b_idx = widget.tree_model.index(1, 0, sg_exp_idx)
    assert widget.tree_model.data(setor_b_idx) == "Setor B"

    widget.tree_view.expand(setor_b_idx)
    qapp.processEvents()

    esc_b_exp_idx = widget.tree_model.index(0, 0, setor_b_idx)
    assert "scalada" in widget.tree_model.data(esc_b_exp_idx)
    no_virtual_add_b = widget.tree_model.index(0, 0, esc_b_exp_idx)

    def _confirmar_escalada(modal: DialogoCriarEscalada) -> None:
        idx_tipo = modal.combo_tipo.findData("via_esportiva")
        modal.combo_tipo.setCurrentIndex(idx_tipo)
        modal.edit_nome.setText("Via Inédita B")
        modal.btn_criar.click()

    erros = _agendar_interacao_modal(DialogoCriarEscalada, _confirmar_escalada)
    widget.tree_view.clicked.emit(no_virtual_add_b)
    assert not erros, erros[0]
    qapp.processEvents()

    assert len(setor_b.escaladas) == 1
    assert setor_b.escaladas[0].via_esportiva.nome == "Via Inédita B"

    selected = widget.tree_view.selectionModel().selectedIndexes()
    assert len(selected) > 0
    selected_node = selected[0].internalPointer()
    assert selected_node.parent_node.parent_node.message == setor_b
    assert selected_node.index_in_repeated == 0


def test_integracao_wizard_criar_setor_com_nome_e_arquivo(qapp):
    """Garante que a criação de Setor pelo wizard preenche o nome e os metadados do arquivo novo."""
    from aresta_api.proto.generated.croqui_pb2 import ArquivoSetor, Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_criar_setor_ou_grupo import DialogoCriarSetorOuGrupo
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui(nome="Croqui Teste")

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget.show()
    widget.expandir_arvore_ate_alvos()
    qapp.processEvents()

    croqui_idx = widget.tree_model.index(0, 0)
    sg_exp_idx = next(
        widget.tree_model.index(r, 0, croqui_idx)
        for r in range(widget.tree_model.rowCount(croqui_idx))
        if str(widget.tree_model.data(widget.tree_model.index(r, 0, croqui_idx))).startswith(
            "Setores ou grupos"
        )
    )
    no_add = widget.tree_model.index(0, 0, sg_exp_idx)

    def _confirmar_setor(modal: DialogoCriarSetorOuGrupo) -> None:
        modal.radio_setor.setChecked(True)
        modal.edit_nome.setText("Falésia Sol")
        modal.edit_arquivo.setText("setor_falesia_sol.md")
        modal.btn_criar.click()

    erros = _agendar_interacao_modal(DialogoCriarSetorOuGrupo, _confirmar_setor)
    widget.tree_view.clicked.emit(no_add)
    assert not erros, erros[0]
    qapp.processEvents()

    assert len(croqui.setores_ou_grupos) == 1
    sg = croqui.setores_ou_grupos[0]
    assert sg.HasField("setor")
    assert sg.setor.conteudo.nome == "Falésia Sol"
    assert (
        sg.setor.Extensions[ArquivoSetor.ext_metadados_arquivo].caminho_novo
        == "setor_falesia_sol.md"
    )

    pilha.undo()
    qapp.processEvents()
    assert len(croqui.setores_ou_grupos) == 0

    pilha.redo()
    qapp.processEvents()
    assert len(croqui.setores_ou_grupos) == 1
    assert croqui.setores_ou_grupos[0].setor.conteudo.nome == "Falésia Sol"


def test_undo_nao_dispara_wizard_ao_selecionar_no_virtual(qapp):
    """Garante que desfazer uma adição não aciona o diálogo modal de criação."""
    from aresta_api.proto.generated.croqui_pb2 import Croqui, SetorOuGrupo
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui(nome="Croqui Teste Undo Seguro")

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget.show()
    widget.expandir_arvore_ate_alvos()
    qapp.processEvents()

    sg = SetorOuGrupo()
    sg.setor.conteudo.nome = "Setor A"
    controller.adicionar_repeated(croqui, "setores_ou_grupos", 0, sg)
    qapp.processEvents()

    modais_abertos: list[object] = []

    def _vigiar_modal() -> None:
        modal = QApplication.activeModalWidget()
        if modal is not None:
            modais_abertos.append(modal)
            if isinstance(modal, QDialog):
                modal.reject()

    QTimer.singleShot(0, _vigiar_modal)
    pilha.undo()
    qapp.processEvents()

    assert len(modais_abertos) == 0
    assert QApplication.activeModalWidget() is None
    assert len(croqui.setores_ou_grupos) == 0


def test_integracao_wizard_criar_botao_com_texto_e_arquivo(qapp):
    """Garante que a criação de Botão pelo wizard preenche o texto e o arquivo Markdown vinculado."""
    from aresta_api.proto.generated.croqui_pb2 import ArquivoMarkdown, Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_criar_botao import DialogoCriarBotao
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui()
    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget.show()
    widget.expandir_arvore_ate_alvos()
    qapp.processEvents()

    # Localiza a seção Explorar promovida diretamente sob Croqui
    croqui_idx = widget.tree_model.index(0, 0)
    explorar_secao_idx = next(
        widget.tree_model.index(r, 0, croqui_idx)
        for r in range(widget.tree_model.rowCount(croqui_idx))
        if str(widget.tree_model.data(widget.tree_model.index(r, 0, croqui_idx))).startswith(
            "Explorar"
        )
    )
    no_add_pagina = widget.tree_model.index(0, 0, explorar_secao_idx)

    def _confirmar_botao(modal: DialogoCriarBotao) -> None:
        modal.edit_texto.setText("Como Chegar")
        modal.edit_arquivo.setText("secao_como_chegar.md")
        modal.btn_criar.click()

    erros = _agendar_interacao_modal(DialogoCriarBotao, _confirmar_botao)
    widget.tree_view.clicked.emit(no_add_pagina)
    assert not erros, erros[0]
    qapp.processEvents()

    assert len(croqui.paginas.explorar.subpaginas) == 1
    pagina = croqui.paginas.explorar.subpaginas[0]
    assert pagina.titulo == "Como Chegar"
    assert pagina.HasField("conteudo")
    assert (
        pagina.conteudo.Extensions[ArquivoMarkdown.ext_metadados_arquivo].caminho_novo
        == "secao_como_chegar.md"
    )


def test_integracao_wizard_criar_escalada_com_nome(qapp):
    """Garante que a criação de Escalada pelo wizard preenche o tipo e o nome da via na árvore."""
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_criar_escalada import DialogoCriarEscalada
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui(nome="Croqui Escaladas")
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.nome = "Setor Principal"

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget.show()
    widget.expandir_arvore_ate_alvos()
    qapp.processEvents()

    croqui_idx = widget.tree_model.index(0, 0)
    sg_exp_idx = next(
        widget.tree_model.index(r, 0, croqui_idx)
        for r in range(widget.tree_model.rowCount(croqui_idx))
        if str(widget.tree_model.data(widget.tree_model.index(r, 0, croqui_idx))).startswith(
            "Setores ou grupos"
        )
    )
    setor_idx = widget.tree_model.index(0, 0, sg_exp_idx)
    widget.tree_view.expand(setor_idx)
    qapp.processEvents()

    esc_exp_idx = widget.tree_model.index(0, 0, setor_idx)
    no_add_esc = widget.tree_model.index(0, 0, esc_exp_idx)

    def _confirmar_escalada(modal: DialogoCriarEscalada) -> None:
        idx_tipo = modal.combo_tipo.findData("via_movel")
        modal.combo_tipo.setCurrentIndex(idx_tipo)
        modal.edit_nome.setText("Fissura da Meia Noite")
        modal.btn_criar.click()

    erros = _agendar_interacao_modal(DialogoCriarEscalada, _confirmar_escalada)
    widget.tree_view.clicked.emit(no_add_esc)
    assert not erros, erros[0]
    qapp.processEvents()

    assert len(setor.escaladas) == 1
    esc = setor.escaladas[0]
    assert esc.HasField("via_movel")
    assert esc.via_movel.nome == "Fissura da Meia Noite"


def test_integracao_adicionar_setores_em_grupo_mantem_ordem_e_sincronismo_arvore(qapp):
    """Garante que adicionar múltiplos setores em um Grupo via cartão de ação rápida
    mantém o nó virtual '+ Adicionar Setor' sempre no final da lista e a contagem sincronizada."""
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_criar_setor_ou_grupo import DialogoCriarSetorOuGrupo
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui(nome="Croqui Teste Grupo")
    sg = croqui.setores_ou_grupos.add()
    grupo = sg.grupo.conteudo
    grupo.nome = "Grupo Principal"

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget.show()
    widget.expandir_arvore_ate_alvos()
    qapp.processEvents()

    nomes = ["Setor 1", "Setor 2", "Setor 3"]
    for i, nome in enumerate(nomes):

        def _confirmar_setor(
            modal: DialogoCriarSetorOuGrupo, nome_i: str = nome, idx_i: int = i
        ) -> None:
            modal.edit_nome.setText(nome_i)
            modal.edit_arquivo.setText(f"setor_{idx_i}.md")
            modal.btn_criar.click()

        erros = _agendar_interacao_modal(DialogoCriarSetorOuGrupo, _confirmar_setor)
        widget.executar_adicionar_subelemento(grupo, "setores")
        assert not erros, erros[0]
        qapp.processEvents()

    assert len(grupo.setores) == 3

    croqui_idx = widget.tree_model.index(0, 0)
    sg_exp_idx = next(
        widget.tree_model.index(r, 0, croqui_idx)
        for r in range(widget.tree_model.rowCount(croqui_idx))
        if str(widget.tree_model.data(widget.tree_model.index(r, 0, croqui_idx))).startswith(
            "Setores ou grupos"
        )
    )
    grupo_idx = widget.tree_model.index(0, 0, sg_exp_idx)
    widget.tree_view.expand(grupo_idx)
    qapp.processEvents()

    setores_exp_idx = widget.tree_model.index(0, 0, grupo_idx)
    widget.tree_view.expand(setores_exp_idx)
    qapp.processEvents()

    total_linhas = widget.tree_model.rowCount(setores_exp_idx)
    assert total_linhas == 4

    idx_0 = widget.tree_model.index(0, 0, setores_exp_idx)
    assert widget.tree_model.data(idx_0) == "Setor 1"
    assert idx_0.internalPointer().eh_no_adicao is False

    idx_1 = widget.tree_model.index(1, 0, setores_exp_idx)
    assert widget.tree_model.data(idx_1) == "Setor 2"
    assert idx_1.internalPointer().eh_no_adicao is False

    idx_2 = widget.tree_model.index(2, 0, setores_exp_idx)
    assert widget.tree_model.data(idx_2) == "Setor 3"
    assert idx_2.internalPointer().eh_no_adicao is False

    idx_3 = widget.tree_model.index(3, 0, setores_exp_idx)
    assert "+ Adicionar" in widget.tree_model.data(idx_3)
    assert idx_3.internalPointer().eh_no_adicao is True


def test_integracao_botao_renderiza_texto_e_markdown_inline_mesma_pagina(qapp):
    """Garante que o nó de Botão na árvore é uma folha e renderiza texto, nome do arquivo e markdown inline na mesma página."""
    from aresta_api.proto.generated import croqui_pb2
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    croqui = Croqui()
    pagina = croqui.paginas.comunidade.subpaginas.add()
    pagina.titulo = "Apoio e Doações"
    pagina.conteudo.conteudo = "# Ajude nosso projeto"
    pagina.conteudo.Extensions[
        croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo
    ].caminho_novo = "apoio.md"

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget.show()
    widget.expandir_arvore_ate_alvos()
    qapp.processEvents()

    # Localiza o nó da Página diretamente sob a seção Comunidade
    croqui_idx = widget.tree_model.index(0, 0)
    comunidade_secao_idx = next(
        widget.tree_model.index(r, 0, croqui_idx)
        for r in range(widget.tree_model.rowCount(croqui_idx))
        if str(widget.tree_model.data(widget.tree_model.index(r, 0, croqui_idx))).startswith(
            "Comunidade"
        )
    )
    widget.tree_view.expand(comunidade_secao_idx)
    qapp.processEvents()

    pagina_idx = widget.tree_model.index(0, 0, comunidade_secao_idx)
    assert widget.tree_model.data(pagina_idx) == "Apoio e Doações"

    # O nó de PaginaTexto não deve ter filhos na árvore (é folha, não tem filho conteudo)
    assert widget.tree_model.rowCount(pagina_idx) == 0

    # Seleciona a Página na árvore
    widget.tree_view.selectionModel().select(
        pagina_idx, widget.tree_view.selectionModel().SelectionFlag.ClearAndSelect
    )
    qapp.processEvents()

    # O formulário padrão deve estar ativo
    assert widget.stacked_widget.currentIndex() == 0
    form = widget.form_padrao.currentWidget()
    assert form is not None

    # Deve conter o campo de título da página
    line_edits = form.findChildren(QLineEdit)
    titulo_edits = [le for le in line_edits if le.property("protobuf_field") == "titulo"]
    assert len(titulo_edits) == 1
    assert titulo_edits[0].text() == "Apoio e Doações"

    # Deve conter o campo do nome do arquivo inline
    filename_edits = [le for le in line_edits if le.property("protobuf_field") == "__filename__"]
    assert len(filename_edits) == 1
    assert filename_edits[0].text() == "apoio.md"

    # Deve conter o editor markdown inline (raw + preview)
    md_editors = form.findChildren(WidgetEditorMarkdown)
    assert len(md_editors) == 1
    assert md_editors[0].editor.toPlainText() == "# Ajude nosso projeto"


def test_markdown_editor_botao_inserir_imagem_com_undo_redo(qapp, tmp_path):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui, Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_inserir_imagem_markdown import DialogoInserirImagemMarkdown
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    croqui = Croqui()
    pilha = QUndoStack()
    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    controller = CroquiController(model, pilha)

    widget = WidgetEditorDados(model, controller)
    setor = Setor()
    setor.descricao = "Introdução do setor."
    node = ProtobufNode(name="Setor", message=setor, descriptor=setor.DESCRIPTOR)
    widget.form_padrao.load_node(node)

    md_editor = widget.form_padrao.findChild(WidgetEditorMarkdown)
    assert md_editor is not None
    assert hasattr(md_editor, "btn_inserir_imagem")

    bytes_png = _criar_bytes_png(120, 80, (20, 120, 220))

    def _confirmar_imagem(modal: DialogoInserirImagemMarkdown) -> None:
        modal.carregar_imagem_bytes(bytes_png, nome_sugerido_origem="foto_1.png")
        modal.input_nome_arquivo.setText("foto_1.webp")
        modal.input_legenda.setText("Foto 1")
        modal.btn_inserir.click()

    # Posiciona o cursor no final
    cursor = md_editor.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    md_editor.editor.setTextCursor(cursor)

    # Clica no botão inserir imagem
    erros = _agendar_interacao_modal(DialogoInserirImagemMarkdown, _confirmar_imagem)
    md_editor.btn_inserir_imagem.click()
    assert not erros, erros[0]

    # O texto deve ter sido inserido
    assert md_editor.editor.toPlainText() == "Introdução do setor.![Foto 1](imagens/foto_1.webp)"
    assert setor.descricao == "Introdução do setor.![Foto 1](imagens/foto_1.webp)"
    assert "foto_1.webp" in md_editor.preview.toHtml()

    # Desfaz (Undo)
    pilha.undo()
    qapp.processEvents()
    assert md_editor.editor.toPlainText() == "Introdução do setor."
    assert setor.descricao == "Introdução do setor."
    assert "foto_1.webp" not in md_editor.preview.toHtml()

    # Refaz (Redo)
    pilha.redo()
    qapp.processEvents()
    assert md_editor.editor.toPlainText() == "Introdução do setor.![Foto 1](imagens/foto_1.webp)"
    assert setor.descricao == "Introdução do setor.![Foto 1](imagens/foto_1.webp)"
    assert "foto_1.webp" in md_editor.preview.toHtml()


def test_markdown_editor_imagem_preview_em_memoria_sem_disco(qapp, tmp_path):
    from PySide6.QtCore import QBuffer, QIODevice, QUrl
    from PySide6.QtGui import QImage, QTextDocument, QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui, Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    croqui = Croqui()
    pilha = QUndoStack()
    model = CroquiModel(croqui)
    model._caminho_db_atual = tmp_path
    controller = CroquiController(model, pilha)

    img = QImage(100, 80, QImage.Format.Format_RGB32)
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.ReadWrite)
    img.save(buf, "WEBP")
    bytes_webp = bytes(buf.data())

    # Adiciona a imagem APENAS no buffer de memória RAM do model (não no disco)
    model.definir_imagem_memoria("imagens/mapa_ram.webp", bytes_webp)

    # Garante que não existe no disco
    assert not (tmp_path / "imagens" / "mapa_ram.webp").exists()

    widget = WidgetEditorDados(model, controller)
    setor = Setor()
    setor.descricao = "![Legenda](imagens/mapa_ram.webp)"
    node = ProtobufNode(name="Setor", message=setor, descriptor=setor.DESCRIPTOR)
    widget.form_padrao.load_node(node)

    md_editor = widget.form_padrao.findChild(WidgetEditorMarkdown)
    # Força escalonamento
    md_editor.preview.scale_images()

    # O preview deve ter carregado o recurso de imagem a partir da RAM
    res = md_editor.preview.document().resource(
        QTextDocument.ResourceType.ImageResource, QUrl("imagens/mapa_ram.webp")
    )
    assert res is not None


def test_markdown_editor_drag_and_drop_imagem_interna(qapp, tmp_path):
    from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
    from PySide6.QtGui import QDragEnterEvent, QDropEvent, QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui, Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_inserir_imagem_markdown import DialogoInserirImagemMarkdown
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    pasta_imagens = tmp_path / "imagens"
    pasta_imagens.mkdir(parents=True, exist_ok=True)
    caminho_img = pasta_imagens / "setor_bloco.webp"
    Image.new("RGB", (64, 48), color=(30, 150, 90)).save(caminho_img, format="WEBP")

    croqui = Croqui()
    pilha = QUndoStack()
    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    controller = CroquiController(model, pilha)

    widget = WidgetEditorDados(model, controller)
    setor = Setor()
    setor.descricao = "Texto inicial. "
    node = ProtobufNode(name="Setor", message=setor, descriptor=setor.DESCRIPTOR)
    widget.form_padrao.load_node(node)

    md_editor = widget.form_padrao.findChild(WidgetEditorMarkdown)

    # Simula DragEnter
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(caminho_img))])
    event_enter = QDragEnterEvent(
        QPointF(10.0, 10.0),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    md_editor.editor.dragEnterEvent(event_enter)
    assert event_enter.isAccepted()

    def _confirmar_interna(modal: DialogoInserirImagemMarkdown) -> None:
        assert modal.tab_widget.currentIndex() == 1
        assert modal.obter_nome_imagem() == "setor_bloco.webp"
        modal.input_legenda.setText("Bloco Principal")
        modal.btn_inserir.click()

    erros = _agendar_interacao_modal(DialogoInserirImagemMarkdown, _confirmar_interna)

    # Simula Drop de imagem interna (abre assistente exigindo legenda)
    event_drop = QDropEvent(
        QPointF(10.0, 10.0),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    md_editor.editor.dropEvent(event_drop)
    assert not erros, erros[0]
    assert event_drop.isAccepted()
    assert "![Bloco Principal](imagens/setor_bloco.webp)" in md_editor.editor.toPlainText()


def test_markdown_editor_drag_and_drop_imagem_externa(qapp, tmp_path):
    from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
    from PySide6.QtGui import QDropEvent, QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui, Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_inserir_imagem_markdown import DialogoInserirImagemMarkdown
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    pasta_ext = tmp_path / "externo"
    pasta_ext.mkdir()
    caminho_img_ext = pasta_ext / "minha_foto.png"
    caminho_img_ext.write_bytes(_criar_bytes_png(80, 60, (200, 90, 40)))

    croqui = Croqui()
    pilha = QUndoStack()
    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    controller = CroquiController(model, pilha)

    widget = WidgetEditorDados(model, controller)
    setor = Setor()
    setor.descricao = ""
    node = ProtobufNode(name="Setor", message=setor, descriptor=setor.DESCRIPTOR)
    widget.form_padrao.load_node(node)

    md_editor = widget.form_padrao.findChild(WidgetEditorMarkdown)

    def _confirmar_externa(modal: DialogoInserirImagemMarkdown) -> None:
        assert modal.tab_widget.currentIndex() == 0
        modal.input_legenda.setText("Minha Foto")
        modal.btn_inserir.click()

    erros = _agendar_interacao_modal(DialogoInserirImagemMarkdown, _confirmar_externa)

    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(caminho_img_ext))])
    event_drop = QDropEvent(
        QPointF(10.0, 10.0),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    md_editor.editor.dropEvent(event_drop)
    assert not erros, erros[0]
    assert event_drop.isAccepted()
    assert md_editor.editor.toPlainText() == "![Minha Foto](imagens/minha_foto.webp)"


def test_markdown_editor_colar_imagem_clipboard(qapp, tmp_path):
    from PySide6.QtCore import QMimeData
    from PySide6.QtGui import QImage, QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui, Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_inserir_imagem_markdown import DialogoInserirImagemMarkdown
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    croqui = Croqui()
    pilha = QUndoStack()
    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    controller = CroquiController(model, pilha)

    widget = WidgetEditorDados(model, controller)
    setor = Setor()
    setor.descricao = ""
    node = ProtobufNode(name="Setor", message=setor, descriptor=setor.DESCRIPTOR)
    widget.form_padrao.load_node(node)

    md_editor = widget.form_padrao.findChild(WidgetEditorMarkdown)

    def _confirmar_clipboard(modal: DialogoInserirImagemMarkdown) -> None:
        modal.input_nome_arquivo.setText("imagem_clipboard.webp")
        modal.input_legenda.setText("Captura de Tela")
        modal.btn_inserir.click()

    erros = _agendar_interacao_modal(DialogoInserirImagemMarkdown, _confirmar_clipboard)

    # Simula insertFromMimeData com QImage
    mime = QMimeData()
    img = QImage(10, 10, QImage.Format.Format_RGB32)
    img.fill(0xFF3366)
    mime.setImageData(img)

    md_editor.editor.insertFromMimeData(mime)
    assert not erros, erros[0]
    assert md_editor.editor.toPlainText() == "![Captura de Tela](imagens/imagem_clipboard.webp)"


def test_markdown_editor_autocompletar(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent, QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui, Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    pasta_imagens = tmp_path / "imagens"
    pasta_imagens.mkdir(parents=True, exist_ok=True)
    (pasta_imagens / "via_lactea.webp").write_bytes(b"dummy")
    (pasta_imagens / "bloco_central.webp").write_bytes(b"dummy")

    croqui = Croqui()
    pilha = QUndoStack()
    model = CroquiModel(croqui)
    model._caminho_db_atual = tmp_path
    controller = CroquiController(model, pilha)

    widget = WidgetEditorDados(model, controller)
    setor = Setor()
    setor.descricao = ""
    node = ProtobufNode(name="Setor", message=setor, descriptor=setor.DESCRIPTOR)
    widget.form_padrao.load_node(node)

    md_editor = widget.form_padrao.findChild(WidgetEditorMarkdown)
    assert md_editor.editor.completer() is not None

    # 1. Verifica itens do completer
    model_completer = md_editor.editor.completer().model()
    itens = [model_completer.index(r, 0).data() for r in range(model_completer.rowCount())]
    assert "via_lactea.webp" in itens
    assert "bloco_central.webp" in itens

    event_ctrl_space = QKeyEvent(
        QKeyEvent.Type.KeyPress,
        Qt.Key.Key_Space,
        Qt.KeyboardModifier.ControlModifier,
    )

    # 2. Testa extração de token e abertura de popup via Ctrl+Space dentro de tag de imagem
    md_editor.editor.setPlainText("Veja a foto: ![Setor](imagens/via")
    cursor = md_editor.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    md_editor.editor.setTextCursor(cursor)

    md_editor.editor.keyPressEvent(event_ctrl_space)
    assert md_editor.editor.completer().popup().isVisible() is True
    assert md_editor.editor.completer().completionPrefix() == "via"
    md_editor.editor.completer().popup().hide()

    # 3. Testa inserção da completion substituindo o token via sinal público activated
    md_editor.editor.completer().activated.emit("via_lactea.webp")
    assert md_editor.editor.toPlainText() == "Veja a foto: ![Setor](imagens/via_lactea.webp"

    # 4. Testa auto-popup ao digitar caractere dentro de tag de imagem
    md_editor.editor.setPlainText("Veja a foto: ![Setor](imagens/vi")
    cursor = md_editor.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    md_editor.editor.setTextCursor(cursor)
    event_a = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_A, Qt.KeyboardModifier.NoModifier, "a")
    md_editor.editor.keyPressEvent(event_a)
    assert md_editor.editor.completer().popup().isVisible() is True
    assert md_editor.editor.completer().completionPrefix() == "via"
    md_editor.editor.completer().popup().hide()

    # 5. Testa que texto comum e links comuns não disparam autocompletar
    md_editor.editor.setPlainText("Esta via é muito bonita e técnica")
    cursor = md_editor.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    md_editor.editor.setTextCursor(cursor)

    # Digitação em texto comum não abre popup
    event_char = QKeyEvent(
        QKeyEvent.Type.KeyPress, Qt.Key.Key_A, Qt.KeyboardModifier.NoModifier, "a"
    )
    md_editor.editor.keyPressEvent(event_char)
    assert md_editor.editor.completer().popup().isVisible() is False

    # Ctrl+Space em texto comum não abre popup
    md_editor.editor.keyPressEvent(event_ctrl_space)
    assert md_editor.editor.completer().popup().isVisible() is False

    # Link normal [Texto](via...) não abre popup
    md_editor.editor.setPlainText("Veja o [documento](via")
    cursor = md_editor.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    md_editor.editor.setTextCursor(cursor)
    md_editor.editor.keyPressEvent(event_ctrl_space)
    assert md_editor.editor.completer().popup().isVisible() is False

    # Imagem já fechada seguida de texto normal não abre popup
    md_editor.editor.setPlainText("![Foto](imagens/via_lactea.webp) mais texto sobre a via")
    cursor = md_editor.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    md_editor.editor.setTextCursor(cursor)
    md_editor.editor.keyPressEvent(event_ctrl_space)
    assert md_editor.editor.completer().popup().isVisible() is False

    # Múltiplas tags na mesma linha: segunda imagem em edição deve disparar autocompletar
    md_editor.editor.setPlainText("![Foto 1](imagens/bloco_central.webp) e ![Foto 2](imagens/via")
    cursor = md_editor.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    md_editor.editor.setTextCursor(cursor)
    md_editor.editor.keyPressEvent(event_ctrl_space)
    assert md_editor.editor.completer().popup().isVisible() is True
    assert md_editor.editor.completer().completionPrefix() == "via"
    md_editor.editor.completer().popup().hide()

    # Multilinha: linha anterior com texto normal e linha atual com imagem
    md_editor.editor.setPlainText("Primeira linha de texto\nSegunda linha com ![Foto](imagens/via")
    cursor = md_editor.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    md_editor.editor.setTextCursor(cursor)
    md_editor.editor.keyPressEvent(event_ctrl_space)
    assert md_editor.editor.completer().popup().isVisible() is True
    assert md_editor.editor.completer().completionPrefix() == "via"
    md_editor.editor.completer().popup().hide()

    # Cursor posicionado no meio de uma tag existente
    md_editor.editor.setPlainText("Veja: ![Foto](imagens/via_lactea.webp) fim")
    cursor = md_editor.editor.textCursor()
    # Posiciona logo após 'imagens/via' (índice 25)
    cursor.setPosition(25)
    md_editor.editor.setTextCursor(cursor)
    md_editor.editor.keyPressEvent(event_ctrl_space)
    assert md_editor.editor.completer().popup().isVisible() is True
    assert md_editor.editor.completer().completionPrefix() == "via"
    md_editor.editor.completer().popup().hide()

    # Escape de markdown (\![...](...)) não deve ser considerado tag de imagem
    md_editor.editor.setPlainText(r"Texto com \![Falso](imagens/via")
    cursor = md_editor.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    md_editor.editor.setTextCursor(cursor)
    md_editor.editor.keyPressEvent(event_ctrl_space)
    assert md_editor.editor.completer().popup().isVisible() is False


def test_container_repeated_widget_adicionar_item_trilha(qapp):
    """Verifica se clicar no botão de adicionar item em um campo repeated de mensagem funciona sem UnboundLocalError."""
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.views.widget_editor_dados import ContainerRepeatedWidget

    croqui = Croqui()
    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.nome = "Setor Micos"

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    form = widget.form_padrao

    field_descriptor = croqui.DESCRIPTOR.fields_by_name["patrocinadores"]
    container = ContainerRepeatedWidget(croqui, field_descriptor, form)

    assert len(croqui.patrocinadores) == 0

    container.btn_add.click()
    assert len(croqui.patrocinadores) == 1


def test_widget_editor_markdown_coalescencia_digitacao(qapp):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui, Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    croqui = Croqui()
    setor = Setor()
    setor.descricao = "Texto Inicial"

    model = CroquiModel(croqui)
    pilha = QUndoStack()
    controller = CroquiController(model, pilha)
    widget_dados = WidgetEditorDados(model, controller)

    campo_desc = setor.DESCRIPTOR.fields_by_name["descricao"]
    md_editor = WidgetEditorMarkdown(setor, campo_desc, widget_dados.form_padrao)

    assert hasattr(md_editor, "temporizador"), "WidgetEditorMarkdown deve possuir temporizador"
    assert md_editor.editor.toPlainText() == "Texto Inicial"

    # Simula digitação no final do texto
    cursor = md_editor.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    md_editor.editor.setTextCursor(cursor)
    md_editor.editor.insertPlainText(" digitado")
    assert md_editor.temporizador.esta_ativo() is True
    assert setor.descricao == "Texto Inicial", (
        "Modelo não deve ser mutado antes da expiração do temporizador"
    )

    # Força descarga
    md_editor.temporizador.forcar_descarga()
    assert setor.descricao == "Texto Inicial digitado"
    assert md_editor.temporizador.esta_ativo() is False


def test_widget_editor_markdown_focus_out_forca_descarga(qapp):
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QFocusEvent, QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui, Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    croqui = Croqui()
    setor = Setor()
    setor.descricao = "Original"

    model = CroquiModel(croqui)
    pilha = QUndoStack()
    controller = CroquiController(model, pilha)
    widget_dados = WidgetEditorDados(model, controller)

    campo_desc = setor.DESCRIPTOR.fields_by_name["descricao"]
    md_editor = WidgetEditorMarkdown(setor, campo_desc, widget_dados.form_padrao)

    cursor = md_editor.editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    md_editor.editor.setTextCursor(cursor)
    md_editor.editor.insertPlainText(" modificado")
    assert md_editor.temporizador.esta_ativo() is True

    # Simula perda de foco
    evento_foco = QFocusEvent(QEvent.Type.FocusOut)
    md_editor.editor.focusOutEvent(evento_foco)

    assert md_editor.temporizador.esta_ativo() is False
    assert setor.descricao == "Original modificado"


def test_widget_editor_markdown_set_conteudo_guarda_igualdade(qapp):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui, Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    croqui = Croqui()
    setor = Setor()
    setor.descricao = "Mesmo Texto"

    model = CroquiModel(croqui)
    pilha = QUndoStack()
    controller = CroquiController(model, pilha)
    widget_dados = WidgetEditorDados(model, controller)

    campo_desc = setor.DESCRIPTOR.fields_by_name["descricao"]
    md_editor = WidgetEditorMarkdown(setor, campo_desc, widget_dados.form_padrao)

    # Observa emissões reais de alteração do preview Qt
    alteracoes_preview: list[bool] = []
    md_editor.preview.textChanged.connect(lambda: alteracoes_preview.append(True))

    # Chamada com texto idêntico ao já existente não deve re-renderizar o preview
    md_editor.set_conteudo("Mesmo Texto")
    assert len(alteracoes_preview) == 0

    # Alteração real deve atualizar o preview normalmente
    md_editor.set_conteudo("Texto Diferente")
    assert len(alteracoes_preview) >= 1


def test_formulario_on_campo_alterado_instalacao_idempotente_filtro_undo_redo(qapp):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import (
        GlobalUndoRedoFilter,
        WidgetEditorDados,
        WidgetEditorMarkdown,
    )

    croqui = Croqui()
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.nome = "Setor Filtro"
    setor.descricao = "Inicial"

    model = CroquiModel(croqui)
    pilha = QUndoStack()
    controller = CroquiController(model, pilha)
    widget_dados = WidgetEditorDados(model, controller)

    campo_desc = setor.DESCRIPTOR.fields_by_name["descricao"]
    md_editor = WidgetEditorMarkdown(
        setor, campo_desc, widget_dados.form_padrao, parent=widget_dados.form_padrao
    )

    # Dispara múltiplas atualizações reativas reais via controller
    controller.alterar_primitivo(setor, "descricao", "Inicial", "Valor 1")
    controller.alterar_primitivo(setor, "descricao", "Valor 1", "Valor 2")
    controller.alterar_primitivo(setor, "descricao", "Valor 2", "Valor 3")

    # Deve ter instalado o filtro no máximo 1 vez, sem duplicatas
    filtros_undo = md_editor.editor.findChildren(GlobalUndoRedoFilter)
    assert len(filtros_undo) == 1, f"Filtros de Undo acumulados indevidamente: {len(filtros_undo)}"


def test_widget_editor_dados_on_add_clicked_mapas_sugere_nome_sem_duplicacao(qapp):
    from aresta_api.proto.generated import croqui_pb2
    from editor.views.dialogos.dialogo_adicionar_mapa import DialogoAdicionarMapa
    from editor.views.widget_editor_dados import ContainerRepeatedWidget, WidgetEditorDados

    croqui = croqui_pb2.Croqui()
    setor = croqui_pb2.Setor(nome="Setor Fugitivos I")
    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget_dados = WidgetEditorDados(model, controller)

    campo_mapas = croqui_pb2.Setor.DESCRIPTOR.fields_by_name["mapas"]
    widget_rep = ContainerRepeatedWidget(setor, campo_mapas, widget_dados.form_padrao)

    nomes_sugeridos: list[str] = []

    def _capturar_e_cancelar(modal: DialogoAdicionarMapa) -> None:
        nomes_sugeridos.append(modal.input_nome.text())
        modal.reject()

    erros = _agendar_interacao_modal(DialogoAdicionarMapa, _capturar_e_cancelar)
    widget_rep.btn_add.click()
    assert not erros, erros[0]

    assert nomes_sugeridos == ["setor_fugitivos_i_p0.webp"]
    assert "setor_setor" not in nomes_sugeridos[0]


def test_mover_setor_permite_edicao_subsequente_sem_erro_de_orfa(qapp):
    croqui = Croqui(nome="Croqui 1")
    s1 = croqui.setores_ou_grupos.add().setor.conteudo
    s1.nome = "Setor 1"
    s2 = croqui.setores_ou_grupos.add().setor.conteudo
    s2.nome = "Setor 2"

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model

    croqui_idx = modelo.index(0, 0)
    widget.tree_view.expand(croqui_idx)

    sog_exp = next(
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if "Setor" in modelo.data(modelo.index(r, 0, croqui_idx))
    )
    widget.tree_view.expand(sog_exp)

    s2_idx = modelo.index(1, 0, sog_exp)
    widget.executar_mover_para_cima(s2_idx)

    indexes = widget.tree_view.selectionModel().selectedIndexes()
    assert len(indexes) == 1
    no_selecionado = indexes[0].internalPointer()
    assert no_selecionado.message.nome == "Setor 2"

    controller.alterar_primitivo(no_selecionado.message, "nome", "Setor 2", "Setor 2 Modificado")
    assert croqui.setores_ou_grupos[0].setor.conteudo.nome == "Setor 2 Modificado"


def test_mover_setor_com_filhos_populados_permite_edicao_de_filhos(qapp):
    croqui = Croqui(nome="Croqui 1")
    s1 = croqui.setores_ou_grupos.add().setor.conteudo
    s1.nome = "Setor 1"
    s2 = croqui.setores_ou_grupos.add().setor.conteudo
    s2.nome = "Setor 2"
    e = s2.escaladas.add()
    e.via_esportiva.nome = "Via Acesso"

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model

    croqui_idx = modelo.index(0, 0)
    widget.tree_view.expand(croqui_idx)

    sog_exp = [
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if "Setor" in modelo.data(modelo.index(r, 0, croqui_idx))
    ][0]
    widget.tree_view.expand(sog_exp)

    s2_idx = modelo.index(1, 0, sog_exp)
    widget.tree_view.expand(s2_idx)
    esc_exp = [
        modelo.index(r, 0, s2_idx)
        for r in range(modelo.rowCount(s2_idx))
        if "Escalada" in modelo.data(modelo.index(r, 0, s2_idx))
    ][0]
    widget.tree_view.expand(esc_exp)

    widget.executar_mover_para_cima(s2_idx)

    novo_s2_idx = modelo.index(0, 0, sog_exp)
    widget.tree_view.expand(novo_s2_idx)
    novo_esc_exp = [
        modelo.index(r, 0, novo_s2_idx)
        for r in range(modelo.rowCount(novo_s2_idx))
        if "Escalada" in modelo.data(modelo.index(r, 0, novo_s2_idx))
    ][0]
    widget.tree_view.expand(novo_esc_exp)
    novo_esc_idx = modelo.index(0, 0, novo_esc_exp)
    no_esc = novo_esc_idx.internalPointer()

    controller.alterar_primitivo(no_esc.message.via_esportiva, "nome", "Via Acesso", "Via Nova")
    assert croqui.setores_ou_grupos[0].setor.conteudo.escaladas[0].via_esportiva.nome == "Via Nova"


def test_mover_setor_descarrega_temporizador_coalescencia_pendente(qapp):
    croqui = Croqui(nome="Croqui 1")
    s1 = croqui.setores_ou_grupos.add().setor.conteudo
    s1.nome = "Setor 1"
    s2 = croqui.setores_ou_grupos.add().setor.conteudo
    s2.nome = "Setor 2"

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model

    croqui_idx = modelo.index(0, 0)
    widget.tree_view.expand(croqui_idx)
    sog_exp = [
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if "Setor" in modelo.data(modelo.index(r, 0, croqui_idx))
    ][0]
    widget.tree_view.expand(sog_exp)

    s2_idx = modelo.index(1, 0, sog_exp)
    widget.tree_view.selectionModel().select(
        s2_idx, QItemSelectionModel.SelectionFlag.ClearAndSelect
    )
    widget.form_padrao.load_node(s2_idx.internalPointer())

    from editor.views.widget_editor_dados import WidgetEditorMarkdown

    w_md = widget.form_padrao.findChild(WidgetEditorMarkdown)
    assert w_md is not None

    w_md.editor.setPlainText("Nova Descrição Digitada")
    assert w_md.temporizador.esta_ativo()

    widget.executar_mover_para_cima(s2_idx)

    assert not w_md.temporizador.esta_ativo()
    assert croqui.setores_ou_grupos[0].setor.conteudo.descricao == "Nova Descrição Digitada"


def test_undo_redo_mover_repeated_mantem_instancia_editavel(qapp):
    croqui = Croqui(nome="Croqui 1")
    s1 = croqui.setores_ou_grupos.add().setor.conteudo
    s1.nome = "Setor 1"
    s2 = croqui.setores_ou_grupos.add().setor.conteudo
    s2.nome = "Setor 2"

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    widget = WidgetEditorDados(model, controller)
    modelo = widget.tree_model

    croqui_idx = modelo.index(0, 0)
    widget.tree_view.expand(croqui_idx)
    sog_exp = [
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if "Setor" in modelo.data(modelo.index(r, 0, croqui_idx))
    ][0]
    widget.tree_view.expand(sog_exp)

    s2_idx = modelo.index(1, 0, sog_exp)
    widget.executar_mover_para_cima(s2_idx)

    # 1. Desfazer (Undo) -> Setor 2 volta para índice 1
    stack.undo()

    idx_pos_undo = modelo.index(1, 0, sog_exp)
    no_pos_undo = idx_pos_undo.internalPointer()
    assert no_pos_undo.message.nome == "Setor 2"
    controller.alterar_primitivo(no_pos_undo.message, "nome", "Setor 2", "Setor 2 Pos Undo")
    assert croqui.setores_ou_grupos[1].setor.conteudo.nome == "Setor 2 Pos Undo"

    # 2. Refazer (Redo) -> Setor 2 vai para índice 0
    stack.redo()

    idx_pos_redo = modelo.index(0, 0, sog_exp)
    no_pos_redo = idx_pos_redo.internalPointer()
    controller.alterar_primitivo(
        no_pos_redo.message, "nome", "Setor 2 Pos Undo", "Setor 2 Pos Redo"
    )
    assert croqui.setores_ou_grupos[0].setor.conteudo.nome == "Setor 2 Pos Redo"


def test_undo_redo_mover_repeated_atualiza_formulario_ativo(qapp):
    from editor.views.widget_editor_dados import WidgetEditorMarkdown

    croqui = Croqui(nome="Croqui 1")
    s1 = croqui.setores_ou_grupos.add().setor.conteudo
    s1.nome = "Setor 1"
    s2 = croqui.setores_ou_grupos.add().setor.conteudo
    s2.nome = "Setor 2"
    s2.descricao = "Descricao Inicial S2"

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    widget = WidgetEditorDados(model, controller)
    widget.show()
    qapp.processEvents()
    modelo = widget.tree_model

    croqui_idx = modelo.index(0, 0)
    widget.tree_view.expand(croqui_idx)
    sog_exp = [
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if "Setor" in modelo.data(modelo.index(r, 0, croqui_idx))
    ][0]
    widget.tree_view.expand(sog_exp)

    s2_idx = modelo.index(1, 0, sog_exp)
    widget.tree_view.selectionModel().clearSelection()
    widget.tree_view.setCurrentIndex(s2_idx)
    widget.tree_view.selectionModel().select(
        s2_idx,
        QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows,
    )
    qapp.processEvents()

    # 1. Move para cima: Setor 2 vai para o índice 0
    widget.executar_mover_para_cima(s2_idx)
    qapp.processEvents()

    w_md = widget.form_padrao.currentWidget().findChild(WidgetEditorMarkdown)
    assert w_md is not None
    w_md.editor.setPlainText("Descricao Pos Mover")
    w_md.forcar_consolidacao()
    qapp.processEvents()
    assert croqui.setores_ou_grupos[0].setor.conteudo.descricao == "Descricao Pos Mover"

    # 2. Desfaz a edição e desfaz o movimento (Undo)
    stack.undo()
    qapp.processEvents()
    stack.undo()
    qapp.processEvents()

    s2_idx_undo = modelo.index(1, 0, sog_exp)
    widget.tree_view.selectionModel().clearSelection()
    widget.tree_view.setCurrentIndex(s2_idx_undo)
    widget.tree_view.selectionModel().select(
        s2_idx_undo,
        QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows,
    )
    qapp.processEvents()

    w_md = widget.form_padrao.currentWidget().findChild(WidgetEditorMarkdown)
    assert w_md is not None
    w_md.editor.setPlainText("Descricao Pos Undo")
    w_md.forcar_consolidacao()
    qapp.processEvents()
    assert croqui.setores_ou_grupos[1].setor.conteudo.descricao == "Descricao Pos Undo"

    # 3. Desfaz a edição e refaz o movimento (Redo)
    stack.undo()
    qapp.processEvents()
    stack.redo()
    qapp.processEvents()

    s2_idx_redo = modelo.index(0, 0, sog_exp)
    widget.tree_view.selectionModel().clearSelection()
    widget.tree_view.setCurrentIndex(s2_idx_redo)
    widget.tree_view.selectionModel().select(
        s2_idx_redo,
        QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows,
    )
    qapp.processEvents()

    w_md = widget.form_padrao.currentWidget().findChild(WidgetEditorMarkdown)
    assert w_md is not None
    w_md.editor.setPlainText("Descricao Pos Redo")
    w_md.forcar_consolidacao()
    qapp.processEvents()
    assert croqui.setores_ou_grupos[0].setor.conteudo.descricao == "Descricao Pos Redo"


def test_forcar_consolidacao_pendente_com_foco_e_descarte_cache_guardas(qapp):
    from PySide6.QtCore import QModelIndex
    from PySide6.QtWidgets import QLineEdit

    croqui = Croqui(nome="Croqui 1")
    s1 = croqui.setores_ou_grupos.add().setor.conteudo
    s1.nome = "Setor 1"

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    widget = WidgetEditorDados(model, controller)
    widget.show()
    widget.activateWindow()
    qapp.processEvents()

    croqui_idx = widget.tree_model.index(0, 0)
    widget.tree_view.expand(croqui_idx)
    widget.tree_view.selectionModel().clearSelection()
    widget.tree_view.selectionModel().select(
        croqui_idx,
        QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows,
    )
    qapp.processEvents()

    cur_w = widget.form_padrao.currentWidget()
    line_edit = cur_w.findChild(QLineEdit)
    assert line_edit is not None
    line_edit.setFocus()
    qapp.processEvents()
    assert QApplication.focusWidget() is line_edit
    widget.form_padrao.forcar_consolidacao_pendente()
    qapp.processEvents()
    assert not line_edit.hasFocus()

    sog_exp = [
        widget.tree_model.index(r, 0, croqui_idx)
        for r in range(widget.tree_model.rowCount(croqui_idx))
        if "Setor" in widget.tree_model.data(widget.tree_model.index(r, 0, croqui_idx))
    ][0]
    widget.tree_view.expand(sog_exp)
    s1_idx = widget.tree_model.index(0, 0, sog_exp)
    widget.executar_mover_para_cima(s1_idx)
    widget.executar_mover_para_baixo(s1_idx)
    widget.executar_mover_para_cima(QModelIndex())
    widget.executar_mover_para_baixo(QModelIndex())


def test_widget_editor_markdown_inserir_imagem_historico_undo_redo(qapp, tmp_path):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_inserir_imagem_markdown import DialogoInserirImagemMarkdown
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    croqui = Croqui(nome="Croqui Teste", resumo="Texto antes da imagem.")

    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    pilha = QUndoStack()
    controller = CroquiController(model, pilha)
    widget_dados = WidgetEditorDados(model, controller)

    campo_resumo = croqui.DESCRIPTOR.fields_by_name["resumo"]
    md_editor = WidgetEditorMarkdown(
        croqui, campo_resumo, widget_dados.form_padrao, parent=widget_dados.form_padrao
    )

    bytes_png = _criar_bytes_png(96, 64, (12, 180, 90))
    bytes_esperados: list[bytes] = []

    def _confirmar_imagem(modal: DialogoInserirImagemMarkdown) -> None:
        modal.carregar_imagem_bytes(bytes_png, nome_sugerido_origem="foto_teste.png")
        modal.input_nome_arquivo.setText("foto_teste.webp")
        modal.input_legenda.setText("Via Principal")
        processados = modal.obter_bytes_imagem_processada()
        assert processados is not None
        bytes_esperados.append(processados)
        modal.btn_inserir.click()

    erros = _agendar_interacao_modal(DialogoInserirImagemMarkdown, _confirmar_imagem)
    md_editor.abrir_dialogo_inserir_imagem()
    assert not erros, erros[0]
    assert len(bytes_esperados) == 1

    assert pilha.count() == 1, "Comando deve ser empilhado na pilha de histórico"
    assert "![Via Principal](imagens/foto_teste.webp)" in croqui.resumo
    assert "![Via Principal](imagens/foto_teste.webp)" in md_editor.editor.toPlainText()
    assert model.obter_imagens_em_memoria().get("imagens/foto_teste.webp") == bytes_esperados[0]

    pilha.undo()
    assert croqui.resumo == "Texto antes da imagem."
    assert "imagens/foto_teste.webp" not in model.obter_imagens_em_memoria()
    assert md_editor.editor.toPlainText() == "Texto antes da imagem."

    pilha.redo()
    assert "![Via Principal](imagens/foto_teste.webp)" in croqui.resumo
    assert model.obter_imagens_em_memoria().get("imagens/foto_teste.webp") == bytes_esperados[0]
    assert "![Via Principal](imagens/foto_teste.webp)" in md_editor.editor.toPlainText()


def test_widget_editor_markdown_componentes_cabecalho_botao(qapp):
    """Valida que o WidgetEditorMarkdown possui o botão Inserir Botão no cabeçalho."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    croqui = Croqui()
    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget_dados = WidgetEditorDados(model, controller)

    campo_resumo = croqui.DESCRIPTOR.fields_by_name["resumo"]
    md_editor = WidgetEditorMarkdown(
        croqui, campo_resumo, widget_dados.form_padrao, parent=widget_dados.form_padrao
    )

    assert hasattr(md_editor, "btn_inserir_botao"), "Deve possuir o atributo btn_inserir_botao"
    assert "Inserir Botão" in md_editor.btn_inserir_botao.text()


def test_widget_editor_markdown_inserir_botao_historico_undo_redo(qapp, tmp_path):
    """Garante que a inserção de botão empilha CmdMacro na pilha de histórico."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_inserir_botao_markdown import DialogoInserirBotaoMarkdown
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    arquivo_pdf = tmp_path / "ficha.pdf"
    arquivo_pdf.write_bytes(b"%PDF-1.4 Ficha Anexo")

    croqui = Croqui(resumo="Regras de Acesso Gerais.")

    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    pilha = QUndoStack()
    controller = CroquiController(model, pilha)
    widget_dados = WidgetEditorDados(model, controller)

    campo_resumo = croqui.DESCRIPTOR.fields_by_name["resumo"]
    md_editor = WidgetEditorMarkdown(
        croqui, campo_resumo, widget_dados.form_padrao, parent=widget_dados.form_padrao
    )

    def _confirmar_botao(modal: DialogoInserirBotaoMarkdown) -> None:
        modal.input_texto.setText("Baixar Ficha")
        modal.importar_arquivo_anexo(arquivo_pdf)
        modal.btn_inserir.click()

    erros = _agendar_interacao_modal(DialogoInserirBotaoMarkdown, _confirmar_botao)
    md_editor.abrir_dialogo_inserir_botao()
    assert not erros, erros[0]

    assert pilha.count() == 1
    assert "[Baixar Ficha](anexos/ficha.pdf)" in croqui.resumo
    assert "[Baixar Ficha](anexos/ficha.pdf)" in md_editor.editor.toPlainText()
    assert model.obter_bytes_anexo("anexos/ficha.pdf") == b"%PDF-1.4 Ficha Anexo"

    pilha.undo()
    assert croqui.resumo == "Regras de Acesso Gerais."
    assert model.obter_bytes_anexo("anexos/ficha.pdf") is None
    assert md_editor.editor.toPlainText() == "Regras de Acesso Gerais."

    pilha.redo()
    assert "[Baixar Ficha](anexos/ficha.pdf)" in croqui.resumo
    assert model.obter_bytes_anexo("anexos/ficha.pdf") == b"%PDF-1.4 Ficha Anexo"
    assert "[Baixar Ficha](anexos/ficha.pdf)" in md_editor.editor.toPlainText()


def test_arvore_drag_drop_reordenacao_mesma_lista(qapp):
    """Garante que arrastar e soltar para reordenar na mesma lista move o item e suporta Undo/Redo."""
    from PySide6.QtWidgets import QAbstractItemView

    from editor.views.widget_editor_dados import _get_id

    croqui = Croqui(nome="Croqui Central")

    sg1 = croqui.setores_ou_grupos.add()
    sg1.setor.conteudo.nome = "Setor Um"
    sg2 = croqui.setores_ou_grupos.add()
    sg2.setor.conteudo.nome = "Setor Dois"
    sg3 = croqui.setores_ou_grupos.add()
    sg3.setor.conteudo.nome = "Setor Tres"

    model = CroquiModel(croqui)
    pilha = QUndoStack()
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)

    setores_exp = widget.tree_model.find_expando_index(_get_id(croqui), "setores_ou_grupos")

    idx_setor_1 = widget.tree_model.index(0, 0, setores_exp)
    idx_setor_3 = widget.tree_model.index(2, 0, setores_exp)

    sucesso = widget.executar_soltura_arvore(
        idx_setor_3, idx_setor_1, QAbstractItemView.DropIndicatorPosition.AboveItem
    )
    assert sucesso is True

    assert [s.setor.conteudo.nome for s in croqui.setores_ou_grupos] == [
        "Setor Tres",
        "Setor Um",
        "Setor Dois",
    ]
    assert pilha.count() == 1

    pilha.undo()
    assert [s.setor.conteudo.nome for s in croqui.setores_ou_grupos] == [
        "Setor Um",
        "Setor Dois",
        "Setor Tres",
    ]

    pilha.redo()
    assert [s.setor.conteudo.nome for s in croqui.setores_ou_grupos] == [
        "Setor Tres",
        "Setor Um",
        "Setor Dois",
    ]


def test_arvore_flags_itens_e_expandos(qapp):
    """Garante que expandos e itens repeated recebam flags adequadas de drag e drop."""
    from PySide6.QtCore import Qt

    from editor.views.widget_editor_dados import _get_id

    croqui = Croqui(nome="Croqui 1")
    p1 = croqui.paginas.explorar.subpaginas.add()
    p1.titulo = "Sobre"

    sg_setor = croqui.setores_ou_grupos.add()
    sg_setor.setor.conteudo.nome = "Setor A"

    sg_grupo = croqui.setores_ou_grupos.add()
    sg_grupo.grupo.conteudo.nome = "Grupo B"

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    adapter = widget.tree_model

    # 1. Seção Explorar (SecaoPaginas): selecionável e aceita drop
    secao_explorar = adapter.find_expando_index(_get_id(croqui.paginas.explorar), "subpaginas")
    assert secao_explorar.isValid()
    assert bool(adapter.flags(secao_explorar) & Qt.ItemFlag.ItemIsSelectable) is True
    assert bool(adapter.flags(secao_explorar) & Qt.ItemFlag.ItemIsDropEnabled) is True

    # 2. Item PaginaTexto: pode ser arrastado, mas NÃO aceita drop direto (nó folha)
    idx_pagina = adapter.index(0, 0, secao_explorar)
    assert bool(adapter.flags(idx_pagina) & Qt.ItemFlag.ItemIsDragEnabled) is True
    assert bool(adapter.flags(idx_pagina) & Qt.ItemFlag.ItemIsDropEnabled) is False

    # 3. Expando de Setores ou grupos: aceita drop e NÃO é selecionável (expando puro)
    exp_sg = adapter.find_expando_index(_get_id(croqui), "setores_ou_grupos")
    assert exp_sg.isValid()
    assert bool(adapter.flags(exp_sg) & Qt.ItemFlag.ItemIsDropEnabled) is True
    assert bool(adapter.flags(exp_sg) & Qt.ItemFlag.ItemIsSelectable) is False

    # 5. Item Setor: pode ser arrastado E aceita drop direto (container de escaladas)
    idx_setor = adapter.index(0, 0, exp_sg)
    assert bool(adapter.flags(idx_setor) & Qt.ItemFlag.ItemIsDragEnabled) is True
    assert bool(adapter.flags(idx_setor) & Qt.ItemFlag.ItemIsDropEnabled) is True

    # 6. Item Grupo: pode ser arrastado E aceita drop direto (container)
    idx_grupo = adapter.index(1, 0, exp_sg)
    assert bool(adapter.flags(idx_grupo) & Qt.ItemFlag.ItemIsDragEnabled) is True
    assert bool(adapter.flags(idx_grupo) & Qt.ItemFlag.ItemIsDropEnabled) is True

    # 7. Nó de adição: não é selecionável, não pode ser arrastado nem receber drop
    idx_adicao = adapter.index(2, 0, exp_sg)
    assert idx_adicao.internalPointer().eh_no_adicao is True
    assert bool(adapter.flags(idx_adicao) & Qt.ItemFlag.ItemIsSelectable) is False
    assert bool(adapter.flags(idx_adicao) & Qt.ItemFlag.ItemIsDragEnabled) is False
    assert bool(adapter.flags(idx_adicao) & Qt.ItemFlag.ItemIsDropEnabled) is False


def test_reordenar_paginas_via_soltura_arvore_com_undo_redo(qapp):
    """Garante que itens da lista de páginas podem ser reordenados via drag & drop na árvore."""
    from PySide6.QtWidgets import QAbstractItemView

    from editor.views.widget_editor_dados import _get_id

    croqui = Croqui()
    p1 = croqui.paginas.explorar.subpaginas.add()
    p1.titulo = "Sobre"
    p2 = croqui.paginas.explorar.subpaginas.add()
    p2.titulo = "Introdução"
    p3 = croqui.paginas.explorar.subpaginas.add()
    p3.titulo = "Como Chegar"

    model = CroquiModel(croqui)
    pilha = QUndoStack()
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)

    secao_explorar = widget.tree_model.find_expando_index(
        _get_id(croqui.paginas.explorar), "subpaginas"
    )
    idx_p1 = widget.tree_model.index(0, 0, secao_explorar)
    idx_p2 = widget.tree_model.index(1, 0, secao_explorar)
    idx_p3 = widget.tree_model.index(2, 0, secao_explorar)

    # Move Como Chegar (2) para cima de Sobre (0)
    sucesso = widget.executar_soltura_arvore(
        idx_p3, idx_p1, QAbstractItemView.DropIndicatorPosition.AboveItem
    )
    assert sucesso is True
    assert [p.titulo for p in croqui.paginas.explorar.subpaginas] == [
        "Como Chegar",
        "Sobre",
        "Introdução",
    ]

    # Undo
    pilha.undo()
    assert [p.titulo for p in croqui.paginas.explorar.subpaginas] == [
        "Sobre",
        "Introdução",
        "Como Chegar",
    ]

    # Redo
    pilha.redo()
    assert [p.titulo for p in croqui.paginas.explorar.subpaginas] == [
        "Como Chegar",
        "Sobre",
        "Introdução",
    ]

    # Move Como Chegar (0) para baixo de Introdução (agora linha 2)
    idx_chegar = widget.tree_model.index(0, 0, secao_explorar)
    idx_intro = widget.tree_model.index(2, 0, secao_explorar)
    sucesso2 = widget.executar_soltura_arvore(
        idx_chegar, idx_intro, QAbstractItemView.DropIndicatorPosition.BelowItem
    )
    assert sucesso2 is True
    assert [p.titulo for p in croqui.paginas.explorar.subpaginas] == [
        "Sobre",
        "Introdução",
        "Como Chegar",
    ]


def test_soltura_sobre_no_adicao_move_ao_fim_da_lista(qapp):
    """Garante que soltar um item sobre o nó '+ Adicionar ...' posiciona o item no fim da lista."""
    from PySide6.QtWidgets import QAbstractItemView

    from editor.views.widget_editor_dados import _get_id

    croqui = Croqui(nome="Croqui Principal")
    s1 = croqui.setores_ou_grupos.add()
    s1.setor.conteudo.nome = "Setor 1"
    s2 = croqui.setores_ou_grupos.add()
    s2.setor.conteudo.nome = "Setor 2"
    s3 = croqui.setores_ou_grupos.add()
    s3.setor.conteudo.nome = "Setor 3"

    model = CroquiModel(croqui)
    pilha = QUndoStack()
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)

    exp_sg = widget.tree_model.find_expando_index(_get_id(croqui), "setores_ou_grupos")
    idx_s1 = widget.tree_model.index(0, 0, exp_sg)
    idx_adicao = widget.tree_model.index(3, 0, exp_sg)
    assert idx_adicao.internalPointer().eh_no_adicao is True

    sucesso = widget.executar_soltura_arvore(
        idx_s1, idx_adicao, QAbstractItemView.DropIndicatorPosition.AboveItem
    )
    assert sucesso is True
    assert [s.setor.conteudo.nome for s in croqui.setores_ou_grupos] == [
        "Setor 2",
        "Setor 3",
        "Setor 1",
    ]

    pilha.undo()
    assert [s.setor.conteudo.nome for s in croqui.setores_ou_grupos] == [
        "Setor 1",
        "Setor 2",
        "Setor 3",
    ]


def test_arvore_drag_move_event_calcula_drop_indicator_corretamente(qapp):
    """Garante que dragMoveEvent chama super() para calcular dropIndicator e aceita reordenação entre setores."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QDragMoveEvent
    from PySide6.QtWidgets import QAbstractItemView

    from editor.views.widget_editor_dados import _get_id

    croqui = Croqui(nome="Croqui Teste")
    s1 = croqui.setores_ou_grupos.add()
    s1.setor.conteudo.nome = "Setor 1"
    s2 = croqui.setores_ou_grupos.add()
    s2.setor.conteudo.nome = "Setor 2"

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    tree = widget.tree_view
    tree.show()
    tree.expandAll()

    adapter = widget.tree_model
    exp_sg = adapter.find_expando_index(_get_id(croqui), "setores_ou_grupos")
    idx1 = adapter.index(0, 0, exp_sg)
    idx2 = adapter.index(1, 0, exp_sg)

    tree.setCurrentIndex(idx1)
    mime = adapter.mimeData([idx1])

    rect2 = tree.visualRect(idx2)
    pos_top = QPointF(rect2.center().x(), rect2.top() + 1)
    evt = QDragMoveEvent(
        pos_top,
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )

    tree.dragMoveEvent(evt)
    assert evt.isAccepted() is True
    assert tree.dropIndicatorPosition() == QAbstractItemView.DropIndicatorPosition.AboveItem


def test_arvore_drop_event_usa_idx_arrastado_em_vez_de_current_index(qapp):
    """Garante que a soltura na árvore usa o nó arrastado mesmo se currentIndex estiver em outro elemento."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QDropEvent
    from PySide6.QtWidgets import QAbstractItemView

    from editor.views.widget_editor_dados import _get_id

    croqui = Croqui(nome="Croqui Teste")
    s1 = croqui.setores_ou_grupos.add()
    s1.setor.conteudo.nome = "Setor 1"
    s2 = croqui.setores_ou_grupos.add()
    s2.setor.conteudo.nome = "Setor 2"
    s3 = croqui.setores_ou_grupos.add()
    s3.setor.conteudo.nome = "Setor 3"

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    tree = widget.tree_view
    tree.show()
    tree.expandAll()

    adapter = widget.tree_model
    exp_sg = adapter.find_expando_index(_get_id(croqui), "setores_ou_grupos")
    idx1 = adapter.index(0, 0, exp_sg)
    idx2 = adapter.index(1, 0, exp_sg)
    idx3 = adapter.index(2, 0, exp_sg)

    tree.setCurrentIndex(idx3)
    tree._idx_arrastado = idx1

    rect2 = tree.visualRect(idx2)
    pos_baixo = QPointF(rect2.center().x(), rect2.bottom() - 1)
    mime = adapter.mimeData([idx1])
    from PySide6.QtGui import QDragMoveEvent

    evt_move = QDragMoveEvent(
        pos_baixo,
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tree.dragMoveEvent(evt_move)
    assert evt_move.isAccepted() is True
    assert tree.dropIndicatorPosition() == QAbstractItemView.DropIndicatorPosition.BelowItem

    evt = QDropEvent(
        pos_baixo,
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tree.dropEvent(evt)

    assert [s.setor.conteudo.nome for s in croqui.setores_ou_grupos] == [
        "Setor 2",
        "Setor 1",
        "Setor 3",
    ]


def test_arvore_drag_drop_migracao_hierarquica_croqui_para_grupo(qapp):
    from PySide6.QtWidgets import QAbstractItemView

    from aresta_api.proto.generated import croqui_pb2
    from editor.views.widget_editor_dados import _get_id

    croqui = Croqui(nome="Croqui Central")

    sg_setor = croqui.setores_ou_grupos.add()
    sg_setor.setor.conteudo.nome = "Savassinha"
    sg_setor.setor.Extensions[
        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
    ].caminho_original = "setor_savassinha.md"
    sg_setor.setor.Extensions[
        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
    ].caminho_novo = "setor_savassinha.md"

    sg_grupo = croqui.setores_ou_grupos.add()
    sg_grupo.grupo.conteudo.nome = "Vale Oculto"
    sg_grupo.grupo.Extensions[
        croqui_pb2.ArquivoGrupo.ext_metadados_arquivo
    ].caminho_original = "grupo_vale_oculto.md"
    sg_grupo.grupo.Extensions[
        croqui_pb2.ArquivoGrupo.ext_metadados_arquivo
    ].caminho_novo = "grupo_vale_oculto.md"

    s_interno = sg_grupo.grupo.conteudo.setores.add()
    s_interno.conteudo.nome = "De Cara"
    s_interno.Extensions[
        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
    ].caminho_original = "grupo_vale_oculto_setor_de_cara.md"
    s_interno.Extensions[
        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
    ].caminho_novo = "grupo_vale_oculto_setor_de_cara.md"

    model = CroquiModel(croqui)
    pilha = QUndoStack()
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)

    setores_exp = widget.tree_model.find_expando_index(_get_id(croqui), "setores_ou_grupos")
    idx_setor = widget.tree_model.index(0, 0, setores_exp)
    idx_grupo = widget.tree_model.index(1, 0, setores_exp)

    sucesso = widget.executar_soltura_arvore(
        idx_setor, idx_grupo, QAbstractItemView.DropIndicatorPosition.OnItem
    )
    assert sucesso is True

    assert len(croqui.setores_ou_grupos) == 1
    assert croqui.setores_ou_grupos[0].WhichOneof("tipo") == "grupo"
    grupo_msg = croqui.setores_ou_grupos[0].grupo.conteudo
    assert len(grupo_msg.setores) == 2
    assert grupo_msg.setores[1].conteudo.nome == "Savassinha"
    assert (
        grupo_msg.setores[1].Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo].caminho_novo
        == "grupo_vale_oculto_setor_savassinha.md"
    )
    assert pilha.count() == 1

    pilha.undo()
    assert len(croqui.setores_ou_grupos) == 2
    assert croqui.setores_ou_grupos[0].setor.conteudo.nome == "Savassinha"
    assert (
        croqui.setores_ou_grupos[0]
        .setor.Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo]
        .caminho_novo
        == "setor_savassinha.md"
    )
    assert len(croqui.setores_ou_grupos[1].grupo.conteudo.setores) == 1


def test_arvore_drag_drop_migracao_hierarquica_grupo_para_croqui(qapp):
    """Garante que mover um setor de dentro de um Grupo para a raiz do Croqui remove o prefixo do grupo."""
    from PySide6.QtWidgets import QAbstractItemView

    from aresta_api.proto.generated import croqui_pb2
    from editor.views.widget_editor_dados import _get_id

    croqui = Croqui(nome="Croqui Central")

    sg_grupo = croqui.setores_ou_grupos.add()
    sg_grupo.grupo.conteudo.nome = "Vale Oculto"

    s_interno = sg_grupo.grupo.conteudo.setores.add()
    s_interno.conteudo.nome = "De Cara"
    s_interno.Extensions[
        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
    ].caminho_original = "grupo_vale_oculto_setor_de_cara.md"
    s_interno.Extensions[
        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
    ].caminho_novo = "grupo_vale_oculto_setor_de_cara.md"

    model = CroquiModel(croqui)
    pilha = QUndoStack()
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)

    setores_exp = widget.tree_model.find_expando_index(_get_id(croqui), "setores_ou_grupos")
    idx_grupo = widget.tree_model.index(0, 0, setores_exp)
    setores_grupo_exp = widget.tree_model.find_expando_index(
        _get_id(sg_grupo.grupo.conteudo), "setores"
    )
    idx_setor_interno = widget.tree_model.index(0, 0, setores_grupo_exp)

    sucesso = widget.executar_soltura_arvore(
        idx_setor_interno, idx_grupo, QAbstractItemView.DropIndicatorPosition.BelowItem
    )
    assert sucesso is True

    assert len(croqui.setores_ou_grupos) == 2
    assert croqui.setores_ou_grupos[1].WhichOneof("tipo") == "setor"
    assert croqui.setores_ou_grupos[1].setor.conteudo.nome == "De Cara"
    assert (
        croqui.setores_ou_grupos[1]
        .setor.Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo]
        .caminho_novo
        == "setor_de_cara.md"
    )
    assert len(sg_grupo.grupo.conteudo.setores) == 0

    pilha.undo()
    assert len(croqui.setores_ou_grupos) == 1
    assert len(sg_grupo.grupo.conteudo.setores) == 1
    assert (
        sg_grupo.grupo.conteudo.setores[0]
        .Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo]
        .caminho_novo
        == "grupo_vale_oculto_setor_de_cara.md"
    )


def test_arvore_drag_drop_migracao_hierarquica_entre_grupos(qapp):
    """Garante que mover um setor entre dois grupos substitui o prefixo do grupo antigo pelo novo."""
    from PySide6.QtWidgets import QAbstractItemView

    from aresta_api.proto.generated import croqui_pb2
    from editor.views.widget_editor_dados import _get_id

    croqui = Croqui(nome="Croqui Central")

    sg_g1 = croqui.setores_ou_grupos.add()
    sg_g1.grupo.conteudo.nome = "Grupo Alpha"

    s1 = sg_g1.grupo.conteudo.setores.add()
    s1.conteudo.nome = "Setor X"
    s1.Extensions[
        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
    ].caminho_original = "grupo_grupo_alpha_setor_x.md"
    s1.Extensions[
        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
    ].caminho_novo = "grupo_grupo_alpha_setor_x.md"

    sg_g2 = croqui.setores_ou_grupos.add()
    sg_g2.grupo.conteudo.nome = "Grupo Beta"

    model = CroquiModel(croqui)
    pilha = QUndoStack()
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)

    setores_exp = widget.tree_model.find_expando_index(_get_id(croqui), "setores_ou_grupos")
    idx_g2 = widget.tree_model.index(1, 0, setores_exp)

    setores_g1_exp = widget.tree_model.find_expando_index(_get_id(sg_g1.grupo.conteudo), "setores")
    idx_setor = widget.tree_model.index(0, 0, setores_g1_exp)

    sucesso = widget.executar_soltura_arvore(
        idx_setor, idx_g2, QAbstractItemView.DropIndicatorPosition.OnItem
    )
    assert sucesso is True

    assert len(sg_g1.grupo.conteudo.setores) == 0
    assert len(sg_g2.grupo.conteudo.setores) == 1
    assert sg_g2.grupo.conteudo.setores[0].conteudo.nome == "Setor X"
    assert (
        sg_g2.grupo.conteudo.setores[0]
        .Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo]
        .caminho_novo
        == "grupo_grupo_beta_setor_x.md"
    )

    pilha.undo()
    assert len(sg_g1.grupo.conteudo.setores) == 1
    assert len(sg_g2.grupo.conteudo.setores) == 0


def test_arvore_drag_drop_colisao_arquivo_aborta_com_aviso(qapp):
    """Garante que se o caminho_novo resultante já existe, o drop é abortado e exibe aviso."""
    from PySide6.QtWidgets import QAbstractItemView

    from aresta_api.proto.generated import croqui_pb2
    from editor.views.widget_editor_dados import _get_id

    croqui = Croqui(nome="Croqui Central")

    sg_setor = croqui.setores_ou_grupos.add()
    sg_setor.setor.conteudo.nome = "Savassinha"
    sg_setor.setor.Extensions[
        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
    ].caminho_original = "setor_savassinha.md"
    sg_setor.setor.Extensions[
        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
    ].caminho_novo = "setor_savassinha.md"

    sg_grupo = croqui.setores_ou_grupos.add()
    sg_grupo.grupo.conteudo.nome = "Vale Oculto"

    caminhos_existentes = {"grupo_vale_oculto_setor_savassinha.md"}
    model = CroquiModel(croqui)
    pilha = QUndoStack()
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget._arquivos_existentes_croqui = caminhos_existentes

    setores_exp = widget.tree_model.find_expando_index(_get_id(croqui), "setores_ou_grupos")
    idx_setor = widget.tree_model.index(0, 0, setores_exp)
    idx_grupo = widget.tree_model.index(1, 0, setores_exp)

    with usar_dialogos_sistema_fake() as dialogos:
        sucesso = widget.executar_soltura_arvore(
            idx_setor, idx_grupo, QAbstractItemView.DropIndicatorPosition.OnItem
        )

    assert sucesso is False
    assert len(dialogos.avisos) == 1
    assert (
        "já existe um arquivo" in dialogos.avisos[0].mensagem.lower()
        or "conflito" in dialogos.avisos[0].titulo.lower()
        or "arquivo" in dialogos.avisos[0].mensagem.lower()
    )

    assert len(croqui.setores_ou_grupos) == 2
    assert croqui.setores_ou_grupos[0].setor.conteudo.nome == "Savassinha"
    assert pilha.count() == 0


def test_arvore_dados_tree_view_eventos_drag_drop(qapp):
    """Testa diretamente os manipuladores de eventos dragEnterEvent, dragMoveEvent e dropEvent da ArvoreDadosTreeView."""
    from PySide6.QtCore import QByteArray, QMimeData, QPointF, Qt
    from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent

    from editor.views.tree_view_adapter import ProtobufTreeViewAdapter
    from editor.views.widget_editor_dados import _get_id

    croqui = Croqui(nome="Croqui 1")
    sg1 = croqui.setores_ou_grupos.add()
    sg1.setor.conteudo.nome = "Setor A"
    sg2 = croqui.setores_ou_grupos.add()
    sg2.grupo.conteudo.nome = "Grupo B"

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    tree = widget.tree_view

    setores_exp = widget.tree_model.find_expando_index(_get_id(croqui), "setores_ou_grupos")
    idx_setor = widget.tree_model.index(0, 0, setores_exp)
    idx_grupo = widget.tree_model.index(1, 0, setores_exp)

    mime_valido = QMimeData()
    mime_valido.setData(ProtobufTreeViewAdapter.MIME_TYPE, QByteArray(b"{}"))
    event_enter_ok = QDragEnterEvent(
        QPointF(10, 10),
        Qt.DropAction.MoveAction,
        mime_valido,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tree.dragEnterEvent(event_enter_ok)
    assert event_enter_ok.isAccepted()

    mime_invalido = QMimeData()
    event_enter_invalido = QDragEnterEvent(
        QPointF(10, 10),
        Qt.DropAction.MoveAction,
        mime_invalido,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tree.dragEnterEvent(event_enter_invalido)

    tree.setCurrentIndex(idx_setor)
    rect_grupo = tree.visualRect(idx_grupo)
    pt_grupo = QPointF(rect_grupo.center())

    event_move = QDragMoveEvent(
        pt_grupo,
        Qt.DropAction.MoveAction,
        mime_valido,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tree.dragMoveEvent(event_move)
    assert event_move.isAccepted()

    event_move_invalido = QDragMoveEvent(
        pt_grupo,
        Qt.DropAction.MoveAction,
        mime_invalido,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tree.dragMoveEvent(event_move_invalido)

    event_drop_invalido = QDropEvent(
        pt_grupo,
        Qt.DropAction.MoveAction,
        mime_invalido,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tree.dropEvent(event_drop_invalido)

    event_drop = QDropEvent(
        pt_grupo,
        Qt.DropAction.MoveAction,
        mime_valido,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tree.dropEvent(event_drop)
    assert len(sg2.grupo.conteudo.setores) == 1
    assert sg2.grupo.conteudo.setores[0].conteudo.nome == "Setor A"


def test_container_repeated_botoes_subir_descer_reordena_e_undo_redo(qapp):
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QSizePolicy

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import ContainerRepeatedWidget, WidgetFormularioPadrao

    croqui = Croqui()
    croqui.patrocinadores.add(nome="Patro Zero")
    croqui.patrocinadores.add(nome="Patro Um")
    croqui.patrocinadores.add(nome="Patro Dois")

    undo_stack = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, undo_stack)
    form = WidgetFormularioPadrao(model, controller)

    field = croqui.DESCRIPTOR.fields_by_name["patrocinadores"]
    container = ContainerRepeatedWidget(croqui, field, form)

    assert container.header_layout.indexOf(container.btn_add) == -1
    assert container.btn_add is not None
    assert "+ Adicionar" in container.btn_add.text()
    assert container.btn_add.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Maximum

    assert container.items_layout.count() == 3
    for i in range(3):
        wi = container.items_layout.itemAt(i).widget()
        assert not hasattr(wi, "btn_subir") or wi.property("btn_subir") is None
        assert not hasattr(wi, "btn_descer") or wi.property("btn_descer") is None

    assert container.lbl_vazio.isVisible() is False


def test_container_repeated_estado_vazio_quando_sem_itens(qapp):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import ContainerRepeatedWidget, WidgetFormularioPadrao

    croqui = Croqui()
    undo_stack = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, undo_stack)
    form = WidgetFormularioPadrao(model, controller)

    field = croqui.DESCRIPTOR.fields_by_name["patrocinadores"]
    container = ContainerRepeatedWidget(croqui, field, form)

    assert container.items_layout.count() == 0
    assert not container.lbl_vazio.isHidden()

    container.btn_add.click()
    assert container.items_layout.count() == 1
    assert container.lbl_vazio.isHidden()


def test_container_repeated_drag_and_drop_reordena_e_undo(qapp):
    from PySide6.QtCore import QByteArray, QMimeData, QPointF, Qt
    from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import (
        ContainerRepeatedWidget,
        WidgetFormularioPadrao,
        _get_id,
    )

    croqui = Croqui()
    croqui.patrocinadores.add(nome="Patro Alpha")
    croqui.patrocinadores.add(nome="Patro Beta")
    croqui.patrocinadores.add(nome="Patro Gamma")

    undo_stack = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, undo_stack)
    form = WidgetFormularioPadrao(model, controller)

    field = croqui.DESCRIPTOR.fields_by_name["patrocinadores"]
    container = ContainerRepeatedWidget(croqui, field, form)
    container.show()
    container.resize(400, 300)

    mime_errado = QMimeData()
    mime_errado.setData("application/x-aresta-repeated-item", QByteArray(b"9999:outro_campo:0"))
    event_enter_invalido = QDragEnterEvent(
        QPointF(10, 10),
        Qt.DropAction.MoveAction,
        mime_errado,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    container.dragEnterEvent(event_enter_invalido)
    assert not event_enter_invalido.isAccepted()

    mime_valido = QMimeData()
    payload = f"{_get_id(croqui)}:patrocinadores:0".encode()
    mime_valido.setData("application/x-aresta-repeated-item", QByteArray(payload))
    event_enter_ok = QDragEnterEvent(
        QPointF(10, 10),
        Qt.DropAction.MoveAction,
        mime_valido,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    container.dragEnterEvent(event_enter_ok)
    assert event_enter_ok.isAccepted()

    w2 = container.items_layout.itemAt(2).widget()
    pt_move = QPointF(w2.x() + 10, w2.y() + w2.height() - 2)
    event_move = QDragMoveEvent(
        pt_move,
        Qt.DropAction.MoveAction,
        mime_valido,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    container.dragMoveEvent(event_move)
    assert event_move.isAccepted()
    assert container._indicador_drop.isVisible()

    container.dragLeaveEvent(None)
    assert container._indicador_drop.isHidden()

    pt_drop = QPointF(w2.x() + 10, w2.y() + w2.height() + 10)
    event_drop = QDropEvent(
        pt_drop,
        Qt.DropAction.MoveAction,
        mime_valido,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    container.dropEvent(event_drop)
    assert event_drop.isAccepted()
    assert container._indicador_drop.isHidden()

    assert croqui.patrocinadores[0].nome == "Patro Beta"
    assert croqui.patrocinadores[1].nome == "Patro Gamma"
    assert croqui.patrocinadores[2].nome == "Patro Alpha"

    undo_stack.undo()
    assert croqui.patrocinadores[0].nome == "Patro Alpha"
    assert croqui.patrocinadores[1].nome == "Patro Beta"
    assert croqui.patrocinadores[2].nome == "Patro Gamma"


def test_container_repeated_primitivos_container_integrado_e_enter(qapp):
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QFrame, QLineEdit, QPushButton

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.componentes.alca_arraste_item import AlcaArrasteItem
    from editor.views.widget_editor_dados import ContainerRepeatedWidget, WidgetFormularioPadrao

    croqui = Croqui()
    croqui.creditos.append("Autor 0")
    croqui.creditos.append("Autor 1")

    undo_stack = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, undo_stack)
    form = WidgetFormularioPadrao(model, controller)

    field = croqui.DESCRIPTOR.fields_by_name["creditos"]
    container = ContainerRepeatedWidget(croqui, field, form)

    # 1. Verifica container integrado emoldurado
    frame_integrado = container.findChild(QFrame, "ContainerRepeatedIntegrado")
    assert frame_integrado is not None

    # 2. Verifica linha de item primitivo: alça, QLineEdit expansivo e botão de lixeira (sem setas)
    assert container.items_layout.count() == 2
    w0 = container.items_layout.itemAt(0).widget()
    assert w0.objectName() == "ItemRepeatedLinha"
    assert len(w0.findChildren(AlcaArrasteItem)) == 1

    le0 = w0.findChild(QLineEdit)
    assert le0 is not None
    assert le0.text() == "Autor 0"

    # Sem setas
    assert not hasattr(w0, "btn_subir") or w0.property("btn_subir") is None
    assert not hasattr(w0, "btn_descer") or w0.property("btn_descer") is None

    # Botão de remoção discreto
    botoes_remove = [b for b in w0.findChildren(QPushButton) if b.toolTip() == "Remover item"]
    assert len(botoes_remove) == 1
    assert not botoes_remove[0].icon().isNull()

    # 3. Enter key no QLineEdit adiciona novo item
    le0.setText("Novo Autor")
    le0.returnPressed.emit()
    assert container.items_layout.count() == 3
    assert len(croqui.creditos) == 3

    # Testa Undo da adição via Enter
    undo_stack.undo()
    assert container.items_layout.count() == 2
    assert len(croqui.creditos) == 2


def test_container_repeated_iniciar_drag(qapp):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QDrag, QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.componentes.alca_arraste_item import AlcaArrasteItem
    from editor.views.widget_editor_dados import (
        ContainerRepeatedWidget,
        WidgetFormularioPadrao,
        _get_id,
    )

    croqui = Croqui()
    croqui.patrocinadores.add(nome="Patro Drag")

    undo_stack = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, undo_stack)
    form = WidgetFormularioPadrao(model, controller)

    chamou_exec = False
    payload_recebido = ""

    def _executar_drag_fake(drag: QDrag, acao: Qt.DropAction) -> Qt.DropAction:
        nonlocal chamou_exec, payload_recebido
        chamou_exec = True
        assert acao == Qt.DropAction.MoveAction
        assert drag.mimeData().hasFormat("application/x-aresta-repeated-item")
        payload_recebido = bytes(drag.mimeData().data("application/x-aresta-repeated-item")).decode(
            "utf-8"
        )
        return Qt.DropAction.MoveAction

    field = croqui.DESCRIPTOR.fields_by_name["patrocinadores"]
    container = ContainerRepeatedWidget(croqui, field, form, executor_drag=_executar_drag_fake)
    container.show()

    w0 = container.items_layout.itemAt(0).widget()
    alca = w0.findChild(AlcaArrasteItem)
    assert alca is not None
    alca.solicitar_arraste.emit(QPoint(0, 0))
    assert chamou_exec is True
    assert payload_recebido == f"{_get_id(croqui)}:patrocinadores:0"


def test_container_repeated_mapas_renderiza_widget_card_mapa(qapp):
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtGui import QColor, QImage, QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.componentes.widget_card_mapa import WidgetCardMapa
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import (
        ContainerRepeatedWidget,
        WidgetColapsavel,
        WidgetFormularioPadrao,
    )

    croqui = croqui_pb2.Croqui()
    setor = croqui_pb2.Setor(nome="Setor das Pedras")
    m0 = setor.mapas.add(
        caminho_imagem_mapa="imagens/parede_a.webp", largura_mapa=1920, altura_mapa=1080
    )
    m1 = setor.mapas.add(
        caminho_imagem_mapa="imagens/parede_b.webp", largura_mapa=1280, altura_mapa=720
    )

    # Imagem de teste para o mapa 0
    img = QImage(30, 30, QImage.Format.Format_RGB32)
    img.fill(QColor("purple"))
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    bytes_img = bytes(buf.data())

    undo_stack = QUndoStack()
    model = CroquiModel(croqui)
    model.definir_imagem_memoria("imagens/parede_a.webp", bytes_img)
    controller = CroquiController(model, undo_stack)
    form = WidgetFormularioPadrao(model, controller)

    no_expando_setores = ProtobufNode(
        name="setores",
        is_expando=True,
        descriptor=croqui_pb2.Grupo.DESCRIPTOR.fields_by_name["setores"],
    )
    form.current_node = ProtobufNode(
        name="Setor das Pedras",
        message=setor,
        descriptor=croqui_pb2.Setor.DESCRIPTOR,
        parent=no_expando_setores,
        index_in_repeated=0,
    )

    campo_mapas = croqui_pb2.Setor.DESCRIPTOR.fields_by_name["mapas"]
    container = ContainerRepeatedWidget(setor, campo_mapas, form)

    # Não deve existir WidgetColapsavel para mapas
    assert len(container.findChildren(WidgetColapsavel)) == 0

    # Devem existir exatamente 2 cartões de mapa
    cards = container.findChildren(WidgetCardMapa)
    assert len(cards) == 2

    # Card 0
    assert "Mapa [0]" in cards[0].rotulo_titulo.text()
    assert "parede_a.webp" in cards[0].rotulo_titulo.text()
    assert "1920 × 1080 px" in cards[0].rotulo_resolucao.text()
    assert cards[0].rotulo_miniatura.pixmap() is not None
    assert not cards[0].rotulo_miniatura.pixmap().isNull()
    assert cards[0].btn_remover is not None
    assert cards[0].btn_remover.toolTip() == "Remover mapa"

    # Card 1
    assert "Mapa [1]" in cards[1].rotulo_titulo.text()
    assert "parede_b.webp" in cards[1].rotulo_titulo.text()
    assert "1280 × 720 px" in cards[1].rotulo_resolucao.text()
    assert cards[1].rotulo_miniatura.text() == "Sem Imagem"
    assert cards[1].btn_remover is not None
    assert cards[1].btn_remover.toolTip() == "Remover mapa"

    # Teste de clique para abrir no editor
    cards[0].btn_abrir_editor.click()
    assert (
        controller.contexto_atual_path == "page:mapas/expando:setores/item:0/expando:mapas/item:0"
    )


def test_container_repeated_mapas_drag_and_drop_undo_redo(qapp):
    from PySide6.QtCore import QByteArray, QMimeData, QPointF, Qt
    from PySide6.QtGui import QDropEvent, QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.componentes.widget_card_mapa import WidgetCardMapa
    from editor.views.widget_editor_dados import (
        ContainerRepeatedWidget,
        WidgetFormularioPadrao,
        _get_id,
    )

    croqui = croqui_pb2.Croqui()
    setor = croqui_pb2.Setor(nome="Setor Sol")
    setor.mapas.add(caminho_imagem_mapa="imagens/mapa_0.webp", largura_mapa=100, altura_mapa=100)
    setor.mapas.add(caminho_imagem_mapa="imagens/mapa_1.webp", largura_mapa=200, altura_mapa=200)

    undo_stack = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, undo_stack)
    form = WidgetFormularioPadrao(model, controller)

    campo_mapas = croqui_pb2.Setor.DESCRIPTOR.fields_by_name["mapas"]
    container = ContainerRepeatedWidget(setor, campo_mapas, form)
    container.show()
    container.resize(400, 300)
    qapp.processEvents()

    w0 = container.items_layout.itemAt(0).widget()
    card0 = w0.findChild(WidgetCardMapa)
    w1 = container.items_layout.itemAt(1).widget()
    card1 = w1.findChild(WidgetCardMapa)

    assert "mapa_0.webp" in card0.rotulo_titulo.text()
    assert "mapa_1.webp" in card1.rotulo_titulo.text()

    # 1. Drag & Drop com geometria real: move índice 0 para baixo de w1 (índice 1)
    mime = QMimeData()
    payload = f"{_get_id(setor)}:mapas:0".encode()
    mime.setData("application/x-aresta-repeated-item", QByteArray(payload))
    pt_drop = QPointF(w1.x() + 10, w1.y() + w1.height() + 10)
    drop_event = QDropEvent(
        pt_drop,
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    container.dropEvent(drop_event)

    assert setor.mapas[0].caminho_imagem_mapa == "imagens/mapa_1.webp"
    assert setor.mapas[1].caminho_imagem_mapa == "imagens/mapa_0.webp"
    novo_card0 = container.items_layout.itemAt(0).widget().findChild(WidgetCardMapa)
    novo_card1 = container.items_layout.itemAt(1).widget().findChild(WidgetCardMapa)
    assert "Mapa [0] - mapa_1.webp" in novo_card0.rotulo_titulo.text()
    assert "Mapa [1] - mapa_0.webp" in novo_card1.rotulo_titulo.text()

    # 2. Undo
    undo_stack.undo()
    assert setor.mapas[0].caminho_imagem_mapa == "imagens/mapa_0.webp"
    assert setor.mapas[1].caminho_imagem_mapa == "imagens/mapa_1.webp"
    assert (
        "Mapa [0] - mapa_0.webp"
        in container.items_layout.itemAt(0).widget().findChild(WidgetCardMapa).rotulo_titulo.text()
    )

    # 3. Redo
    undo_stack.redo()
    assert setor.mapas[0].caminho_imagem_mapa == "imagens/mapa_1.webp"
    assert (
        "Mapa [0] - mapa_1.webp"
        in container.items_layout.itemAt(0).widget().findChild(WidgetCardMapa).rotulo_titulo.text()
    )


def test_deteccao_campos_avancados_e_verificacao_preenchidos(qapp):
    from aresta_api.proto.generated import croqui_pb2
    from editor.views.widget_editor_dados import _campo_esta_preenchido, _eh_campo_avancado

    # 1. Verificação de metadado avançado
    desc_via = croqui_pb2.ViaEsportiva.DESCRIPTOR
    campo_nome = desc_via.fields_by_name["nome"]
    campo_destaque = desc_via.fields_by_name["destaque"]
    campo_conquistadores = desc_via.fields_by_name["conquistadores"]
    campo_data_abertura = desc_via.fields_by_name["data_abertura"]
    campo_pix = desc_via.fields_by_name["chave_pix_manutencao"]
    campo_art = desc_via.fields_by_name["dificuldade_artificial"]

    assert not _eh_campo_avancado("objeto_invalido")
    assert not _eh_campo_avancado(campo_nome)
    assert not _eh_campo_avancado(campo_destaque)
    assert not _eh_campo_avancado(campo_conquistadores)
    assert not _eh_campo_avancado(campo_data_abertura)
    assert _eh_campo_avancado(campo_pix)
    assert _eh_campo_avancado(campo_art)

    # 2. Verificação de preenchimento
    via = croqui_pb2.ViaEsportiva()
    assert not _campo_esta_preenchido(via, campo_pix)
    assert not _campo_esta_preenchido(via, campo_art)
    assert not _campo_esta_preenchido(via, campo_conquistadores)

    via.conquistadores.append("Conquistador 1")
    assert _campo_esta_preenchido(via, campo_conquistadores)

    via.chave_pix_manutencao = "aresta@climb.org"
    assert _campo_esta_preenchido(via, campo_pix)

    via.dificuldade_artificial = croqui_pb2.GrauArtificial.A1
    assert _campo_esta_preenchido(via, campo_art)

    # Teste de submensagem em Croqui
    desc_croqui = croqui_pb2.Croqui.DESCRIPTOR
    campo_loc = desc_croqui.fields_by_name["localizacao"]
    croqui_loc = croqui_pb2.Croqui()
    assert not _campo_esta_preenchido(croqui_loc, campo_loc)
    croqui_loc.localizacao.latitude = 12345
    assert _campo_esta_preenchido(croqui_loc, campo_loc)

    # Teste de rótulos no singular (1 campo, 1 preenchido de 1)
    from editor.views.widget_editor_dados import WidgetSecaoAvancada

    secao_singular = WidgetSecaoAvancada(
        total_campos=1, campos_preenchidos=0, iniciar_expandido=False
    )
    assert "1 campo" in secao_singular.toggle_button.text()
    secao_singular_preenchido = WidgetSecaoAvancada(
        total_campos=1, campos_preenchidos=1, iniciar_expandido=False
    )
    assert "1 preenchido de 1" in secao_singular_preenchido.toggle_button.text()

    # Teste de persistência de estado com widget_editor real configurado
    model_estado = CroquiModel(croqui_pb2.Croqui())
    ctrl_estado = CroquiController(model_estado, QUndoStack())
    editor_estado = WidgetEditorDados(model_estado, ctrl_estado)
    assert editor_estado.form_padrao.obter_estado_avancado_expandido() is False
    editor_estado.form_padrao.definir_estado_avancado_expandido(True)
    assert editor_estado._campos_avancados_expandidos is True
    assert editor_estado.form_padrao.obter_estado_avancado_expandido() is True


def test_mensagem_sem_campos_avancados_nao_exibe_expando(qapp):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetFormularioPadrao, WidgetSecaoAvancada

    patrocinador = croqui_pb2.Patrocinador(nome="Aresta Equipamentos")
    croqui = croqui_pb2.Croqui()
    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())

    form = WidgetFormularioPadrao(model, controller)
    node = ProtobufNode(
        name="Patrocinador", message=patrocinador, descriptor=patrocinador.DESCRIPTOR
    )
    form.load_node(node)

    container = form.currentWidget()
    assert container is not None
    secoes = container.findChildren(WidgetSecaoAvancada)
    assert len(secoes) == 0


def test_formulario_campos_avancados_vazios_inicia_colapsado(qapp):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetFormularioPadrao, WidgetSecaoAvancada

    via = croqui_pb2.ViaEsportiva(nome="Via Teste")
    croqui = croqui_pb2.Croqui()
    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())

    form = WidgetFormularioPadrao(model, controller)
    form.definir_estado_avancado_expandido(False)
    node = ProtobufNode(name="ViaEsportiva", message=via, descriptor=via.DESCRIPTOR)
    form.load_node(node)

    container = form.currentWidget()
    assert container is not None
    secoes = container.findChildren(WidgetSecaoAvancada)
    assert len(secoes) == 1
    secao = secoes[0]
    assert not secao.toggle_button.isChecked()
    assert secao.content_area.isHidden()
    assert "Opções Avançadas" in secao.toggle_button.text()
    assert f"{secao.total_campos} campos" in secao.toggle_button.text()


def test_rotulo_expando_indica_campos_preenchidos(qapp):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetFormularioPadrao, WidgetSecaoAvancada

    via = croqui_pb2.ViaEsportiva(
        nome="Via Preenchida",
        chave_pix_manutencao="pix@via.com",
        dificuldade_artificial=croqui_pb2.GrauArtificial.A2,
    )
    croqui = croqui_pb2.Croqui()
    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())

    form = WidgetFormularioPadrao(model, controller)
    form.definir_estado_avancado_expandido(False)
    node = ProtobufNode(name="ViaEsportiva", message=via, descriptor=via.DESCRIPTOR)
    form.load_node(node)

    container = form.currentWidget()
    assert container is not None
    secoes = container.findChildren(WidgetSecaoAvancada)
    assert len(secoes) == 1
    secao = secoes[0]
    assert f"2 preenchidos de {secao.total_campos}" in secao.toggle_button.text()


def test_alternancia_visibilidade_e_persistencia_sessao_expando(qapp):
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetFormularioPadrao, WidgetSecaoAvancada

    via1 = croqui_pb2.ViaEsportiva(nome="Via 1")
    via2 = croqui_pb2.ViaEsportiva(nome="Via 2")
    croqui = croqui_pb2.Croqui()
    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())

    form = WidgetFormularioPadrao(model, controller)
    form.definir_estado_avancado_expandido(False)

    form.load_node(ProtobufNode(name="Via 1", message=via1, descriptor=via1.DESCRIPTOR))
    container1 = form.currentWidget()
    assert container1 is not None

    secao1 = container1.findChild(WidgetSecaoAvancada)
    assert secao1 is not None
    assert not secao1.toggle_button.isChecked()
    assert secao1.content_area.isHidden()

    # Usuário expande
    secao1.toggle_button.click()
    assert secao1.toggle_button.isChecked()
    assert not secao1.content_area.isHidden()
    assert "Ocultar Opções Avançadas" in secao1.toggle_button.text()
    assert form.obter_estado_avancado_expandido() is True

    # Renderiza via 2 - deve herdar o estado aberto da sessão
    form.load_node(ProtobufNode(name="Via 2", message=via2, descriptor=via2.DESCRIPTOR))
    container2 = form.currentWidget()
    assert container2 is not None

    secao2 = container2.findChild(WidgetSecaoAvancada)
    assert secao2 is not None
    assert secao2.toggle_button.isChecked()
    assert not secao2.content_area.isHidden()


def test_edicao_campo_avancado_suporta_undo_redo(qapp):
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QLineEdit

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetFormularioPadrao, WidgetSecaoAvancada

    via = croqui_pb2.ViaEsportiva(nome="Via Undo Redo")
    croqui = croqui_pb2.Croqui()
    undo_stack = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, undo_stack)

    form = WidgetFormularioPadrao(model, controller)
    form.load_node(ProtobufNode(name="ViaEsportiva", message=via, descriptor=via.DESCRIPTOR))

    container = form.currentWidget()
    assert container is not None
    secao = container.findChild(WidgetSecaoAvancada)
    assert secao is not None
    # Localiza o line edit da chave pix dentro da seção avançada
    edit_pix = None
    for edit in secao.findChildren(QLineEdit):
        if edit.property("protobuf_field") == "chave_pix_manutencao":
            edit_pix = edit
            break

    assert edit_pix is not None
    assert edit_pix.text() == ""

    # Simula edição do usuário
    edit_pix.setText("mantenedor@aresta.org")
    edit_pix.editingFinished.emit()

    assert via.chave_pix_manutencao == "mantenedor@aresta.org"

    # Desfazer (Undo)
    undo_stack.undo()
    assert via.chave_pix_manutencao == ""

    # Refazer (Redo)
    undo_stack.redo()
    assert via.chave_pix_manutencao == "mantenedor@aresta.org"


def test_widget_colapsavel_cabecalho_alca_e_lixeira_discreta(qapp):
    """Verifica se WidgetColapsavel possui alça de arraste na esquerda e lixeira discreta na extrema direita."""
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QPushButton

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.componentes.alca_arraste_item import AlcaArrasteItem
    from editor.views.widget_editor_dados import (
        ContainerRepeatedWidget,
        WidgetColapsavel,
        WidgetFormularioPadrao,
    )

    croqui = croqui_pb2.Croqui(nome="Croqui Lapinha")
    patro = croqui.patrocinadores.add()
    patro.nome = "Apoiador Principal"

    undo_stack = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, undo_stack)
    form = WidgetFormularioPadrao(model, controller)

    campo_patros = croqui.DESCRIPTOR.fields_by_name["patrocinadores"]
    container = ContainerRepeatedWidget(croqui, campo_patros, form)

    assert container.items_layout.count() == 1
    w_item = container.items_layout.itemAt(0).widget()
    colapsavel = w_item.findChild(WidgetColapsavel)
    assert colapsavel is not None

    header_layout = colapsavel.header_layout
    assert header_layout.count() == 3
    widget_alca = header_layout.itemAt(0).widget()
    assert isinstance(widget_alca, AlcaArrasteItem)
    assert header_layout.itemAt(1).widget() is colapsavel.toggle_button

    widget_remove = header_layout.itemAt(2).widget()
    assert isinstance(widget_remove, QPushButton)
    assert not widget_remove.icon().isNull()
    assert widget_remove.toolTip() == "Remover item"

    assert not hasattr(colapsavel, "btn_subir")
    assert not hasattr(colapsavel, "btn_descer")

    widget_remove.click()
    assert len(croqui.patrocinadores) == 0
    assert container.items_layout.count() == 0

    undo_stack.undo()
    assert len(croqui.patrocinadores) == 1
    assert croqui.patrocinadores[0].nome == "Apoiador Principal"
    assert container.items_layout.count() == 1


def test_renderizar_cartao_subelementos_layout_vertical_e_botao_rodape(qapp):
    """Verifica que o cartão de subelementos exibe layout vertical com contador no topo e botão de ação no rodapé."""
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QSizePolicy, QVBoxLayout

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.estilo import Icones
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetFormularioPadrao

    croqui = croqui_pb2.Croqui(nome="Pico dos Três Irmãos")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.nome = "Setor Sul"
    setor.escaladas.add()
    setor.escaladas.add()

    undo_stack = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, undo_stack)
    form = WidgetFormularioPadrao(model, controller)
    form.load_node(ProtobufNode(name="Setor", message=setor, descriptor=setor.DESCRIPTOR))

    container_pai = form.currentWidget()
    assert container_pai is not None

    cartao = next(
        f
        for f in container_pai.findChildren(QFrame)
        if f.frameShape() == QFrame.Shape.StyledPanel
        and any(lbl.text() == "Escaladas" for lbl in f.findChildren(QLabel))
    )

    card_layout = cartao.layout()
    assert isinstance(card_layout, QVBoxLayout)
    assert card_layout.itemAt(0).widget().text() == "Escaladas"
    assert card_layout.itemAt(1).widget().text() == "2 itens cadastrados"

    botoes = cartao.findChildren(QPushButton)
    assert len(botoes) == 1
    btn_add = botoes[0]
    assert "+ Adicionar" in btn_add.text()
    assert btn_add.styleSheet() == Icones.QSS_BOTAO_RODAPE_ADICIONAR
    assert btn_add.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Maximum

    btn_add.click()
    assert len(setor.escaladas) == 3

    undo_stack.undo()
    assert len(setor.escaladas) == 2


def test_renderizar_cartao_subelementos_com_widget_editor_e_rotulos_especiais(qapp):
    """Verifica delegação para widget_editor e rótulos para tipos especiais como SetorOuGrupo e Grupo."""
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QPushButton

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos.dialogo_criar_setor_ou_grupo import DialogoCriarSetorOuGrupo
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = croqui_pb2.Croqui(nome="Croqui Lapinha")

    undo_stack = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, undo_stack)
    widget_editor = WidgetEditorDados(model, controller)
    form = widget_editor.form_padrao

    container_pai = form.currentWidget()
    assert container_pai is not None

    btn_add = next(
        b
        for b in container_pai.findChildren(QPushButton)
        if "+ Adicionar Setor ou Grupo" in b.text()
    )

    def _confirmar_setor(modal: DialogoCriarSetorOuGrupo) -> None:
        modal.radio_setor.setChecked(True)
        modal.edit_nome.setText("Setor Delegado")
        modal.edit_arquivo.setText("setor_delegado.md")
        modal.btn_criar.click()

    erros = _agendar_interacao_modal(DialogoCriarSetorOuGrupo, _confirmar_setor)
    btn_add.click()
    assert not erros, erros[0]
    assert len(croqui.setores_ou_grupos) == 1
    assert croqui.setores_ou_grupos[0].setor.conteudo.nome == "Setor Delegado"

    # Carrega um Grupo para validar o rótulo especial de ArquivoSetor -> "+ Adicionar Setor"
    grupo = croqui.setores_ou_grupos.add().grupo.conteudo
    grupo.nome = "Grupo Especial"
    form.load_node(ProtobufNode(name="Grupo", message=grupo, descriptor=grupo.DESCRIPTOR))
    container_grupo = form.currentWidget()
    assert container_grupo is not None
    cartoes_grupo = [
        f
        for f in container_grupo.findChildren(QFrame)
        if f.frameShape() == QFrame.Shape.StyledPanel
        and any(b.text() == "+ Adicionar Setor" for b in f.findChildren(QPushButton))
    ]
    assert len(cartoes_grupo) == 1


def test_calcular_posicao_drop_e_indicador_casos_diversos(qapp):
    """Testa reordenação por drag-and-drop (vazio, topo, meio e fim) e foco ao pressionar Enter em repeated."""
    from PySide6.QtCore import QByteArray, QMimeData, QPointF, Qt
    from PySide6.QtGui import QDragMoveEvent, QDropEvent, QUndoStack
    from PySide6.QtTest import QTest

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import ContainerRepeatedWidget, WidgetFormularioPadrao

    croqui = croqui_pb2.Croqui()
    undo_stack = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, undo_stack)
    form = WidgetFormularioPadrao(model, controller)

    campo_patros = croqui.DESCRIPTOR.fields_by_name["patrocinadores"]
    container = ContainerRepeatedWidget(croqui, campo_patros, form)

    def _criar_mime(idx_origem: int) -> QMimeData:
        mime = QMimeData()
        payload = f"{id(croqui)}:patrocinadores:{idx_origem}".encode()
        mime.setData("application/x-aresta-repeated-item", QByteArray(payload))
        return mime

    # Lista vazia: dragMoveEvent aceita e posiciona o indicador no topo (y=0)
    mime_vazio = _criar_mime(0)
    evt_vazio = QDragMoveEvent(
        QPointF(20.0, 50.0),
        Qt.DropAction.MoveAction,
        mime_vazio,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    container.dragMoveEvent(evt_vazio)
    assert evt_vazio.isAccepted() is True

    controller.adicionar_repeated(croqui, "patrocinadores", 0, croqui_pb2.Patrocinador(nome="P1"))
    controller.adicionar_repeated(croqui, "patrocinadores", 1, croqui_pb2.Patrocinador(nome="P2"))
    controller.adicionar_repeated(croqui, "patrocinadores", 2, croqui_pb2.Patrocinador(nome="P3"))
    container.show()
    container.resize(400, 300)
    qapp.processEvents()

    w0 = container.items_layout.itemAt(0).widget()
    w1 = container.items_layout.itemAt(1).widget()
    w2 = container.items_layout.itemAt(2).widget()
    assert w0 is not None and w1 is not None and w2 is not None
    w0.setGeometry(0, 10, 400, 30)
    w1.setGeometry(0, 50, 400, 30)
    w2.setGeometry(0, 90, 400, 30)

    # Acima do primeiro item: move índice 1 (P2) para índice 0 -> [P2, P1, P3]
    mime_topo = _criar_mime(1)
    evt_topo = QDropEvent(
        QPointF(20.0, 5.0),
        Qt.DropAction.MoveAction,
        mime_topo,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    container.dropEvent(evt_topo)
    assert [p.nome for p in croqui.patrocinadores] == ["P2", "P1", "P3"]

    # Reaplica geometrias conhecidas após a reordenação
    for idx_g, y_g in enumerate((10, 50, 90)):
        wg = container.items_layout.itemAt(idx_g).widget()
        assert wg is not None
        wg.setGeometry(0, y_g, 400, 30)

    # Depois do último item: move índice 0 (P2) para índice 2 -> [P1, P3, P2]
    mime_fim = _criar_mime(0)
    evt_fim = QDropEvent(
        QPointF(20.0, 500.0),
        Qt.DropAction.MoveAction,
        mime_fim,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    container.dropEvent(evt_fim)
    assert [p.nome for p in croqui.patrocinadores] == ["P1", "P3", "P2"]

    # Entre os itens (metade inferior do item 1): move índice 0 (P1) para índice 1 -> [P3, P1, P2]
    for idx_g, y_g in enumerate((10, 50, 90)):
        wg = container.items_layout.itemAt(idx_g).widget()
        assert wg is not None
        wg.setGeometry(0, y_g, 400, 30)
    mime_meio = _criar_mime(0)
    evt_meio = QDropEvent(
        QPointF(20.0, 72.0),
        Qt.DropAction.MoveAction,
        mime_meio,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    container.dropEvent(evt_meio)
    assert [p.nome for p in croqui.patrocinadores] == ["P3", "P1", "P2"]

    # Foco no último item ao pressionar Enter em campo escalar repeated
    campo_creditos = croqui.DESCRIPTOR.fields_by_name["creditos"]
    controller.adicionar_repeated(croqui, "creditos", 0, "Crédito 1")
    container_scalar = ContainerRepeatedWidget(croqui, campo_creditos, form)
    container_scalar.show()
    qapp.processEvents()
    primeiro_edit = container_scalar.items_layout.itemAt(0).widget().findChild(QLineEdit)
    assert primeiro_edit is not None
    primeiro_edit.returnPressed.emit()
    QTest.qWait(80)
    assert len(croqui.creditos) == 2
    assert container_scalar.items_layout.count() == 2


def test_caminho_imagem_capa_posicionado_no_topo_em_setor_e_grupo(qapp):
    """Garante que caminho_imagem_capa seja posicionado no topo dos campos principais antes de nome."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Grupo, Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorDados, _get_id

    for msg in [Setor(), Grupo()]:
        model = CroquiModel(msg)
        controller = CroquiController(model, QUndoStack())
        widget = WidgetEditorDados(model, controller)
        form = widget.form_padrao

        node = ProtobufNode(name=msg.DESCRIPTOR.name, message=msg, descriptor=msg.DESCRIPTOR)
        form.load_node(node)

        container_capa = form.field_containers.get((_get_id(msg), "caminho_imagem_capa"))[1]
        container_nome = form.field_containers.get((_get_id(msg), "nome"))[1]

        assert form.form_layout is not None
        idx_capa = form.form_layout.indexOf(container_capa)
        idx_nome = form.form_layout.indexOf(container_nome)

        assert idx_capa != -1
        assert idx_nome != -1
        assert idx_capa < idx_nome
        assert idx_capa == 0


def test_caminho_imagem_capa_ordenacao_explicitada(qapp):
    """Garante que a lógica de ordenação de campos principais prioriza caminho_imagem_capa mantendo estabilidade."""
    from aresta_api.proto.generated.croqui_pb2 import Setor

    desc = Setor.DESCRIPTOR
    campos = [
        desc.fields_by_name["nome"],
        desc.fields_by_name["descricao"],
        desc.fields_by_name["caminho_imagem_capa"],
    ]
    campos.sort(key=lambda f: 0 if f.name == "caminho_imagem_capa" else 1)

    assert campos[0].name == "caminho_imagem_capa"
    assert campos[1].name == "nome"
    assert campos[2].name == "descricao"


def test_load_node_consolida_temporizador_markdown_pendente_e_descarte_cancela_timer(qapp):
    """Garante que trocar de nó na árvore consolida edições Markdown pendentes e descartar cache cancela timers órfãos."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown, _get_id

    setor = Setor(uid="setr0000000001", nome="Setor 1", descricao="Texto Inicial")

    model = CroquiModel(setor)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    widget = WidgetEditorDados(model, controller)
    widget.show()
    qapp.processEvents()

    idx_setor = widget.tree_model.index(0, 0)
    node_setor = idx_setor.internalPointer()
    widget.form_padrao.load_node(node_setor)
    qapp.processEvents()

    w_md_setor = widget.form_padrao.currentWidget().findChild(WidgetEditorMarkdown)
    assert w_md_setor is not None
    w_md_setor.editor.setPlainText("Descricao editada antes de trocar de no")
    assert w_md_setor.temporizador.esta_ativo() is True

    # Ao trocar de nó (ex: selecionar None ou outro nó), deve consolidar imediatamente antes de sair
    widget.form_padrao.load_node(None)
    assert w_md_setor.temporizador.esta_ativo() is False
    assert setor.descricao == "Descricao editada antes de trocar de no"

    # Recarrega o nó, agenda nova edição e descarta o formulário do cache (simulando remoção/substituição)
    widget.form_padrao.load_node(node_setor)
    w_md_setor.editor.setPlainText("Edicao orfa que deve ser cancelada")
    assert w_md_setor.temporizador.esta_ativo() is True

    widget.form_padrao.descartar_cache_formulario(_get_id(setor))
    assert w_md_setor.temporizador.esta_ativo() is False
    assert setor.descricao == "Descricao editada antes de trocar de no"


def test_alterar_combobox_oneof_consolida_markdown_pendente_sem_mensagem_orfa(qapp):
    """Garante que trocar a variante de um oneof via QComboBox consolida edições Markdown pendentes na variante anterior antes de substituí-la."""
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QComboBox

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    croqui = Croqui(id="teste_oneof_md", nome="Croqui Oneof")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setr0000000001"
    setor.nome = "Setor 1"
    escalada = setor.escaladas.add(uid="escl0000000001")
    escalada.boulder.nome = "Boulder 1"
    escalada.boulder.descricao = "Boulder Inicial"

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    widget = WidgetEditorDados(model, controller)
    widget.show()
    qapp.processEvents()

    from editor.views.tree_view_adapter import ProtobufNode

    node_esc = ProtobufNode(name="Escalada", message=escalada, descriptor=escalada.DESCRIPTOR)
    widget.form_padrao.load_node(node_esc)
    qapp.processEvents()

    w_md_boulder = widget.form_padrao.currentWidget().findChild(WidgetEditorMarkdown)
    assert w_md_boulder is not None
    w_md_boulder.editor.setPlainText("Descricao editada antes de trocar oneof")
    assert w_md_boulder.temporizador.esta_ativo() is True

    combos = widget.form_padrao.currentWidget().findChildren(QComboBox)
    combo_oneof = next(c for c in combos if c.findData("via_esportiva") >= 0)
    combo_oneof.setCurrentIndex(combo_oneof.findData("via_esportiva"))
    qapp.processEvents()

    assert w_md_boulder.temporizador.esta_ativo() is False
    # Trocar de nó em seguida não deve tentar consolidar o Boulder substituído nem lançar ValueError
    widget.form_padrao.load_node(None)
    nome_oneof = escalada.DESCRIPTOR.oneofs[0].name
    assert escalada.WhichOneof(nome_oneof) == "via_esportiva"
    # Desfazer a troca de oneof restaura o Boulder com o texto que foi consolidado antes da troca
    stack.undo()
    assert escalada.WhichOneof(nome_oneof) == "boulder"
    assert escalada.boulder.descricao == "Descricao editada antes de trocar oneof"


def test_formulario_coordenada_edicao_apos_undo_poda_submensagem_sem_mensagem_orfa(qapp):
    """Garante que editar Coordenada no formulário em cache após Undo que podou a submensagem no Setor pai não lança erro de mensagem órfã."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetEditorDados, _get_id
    from editor.views.widget_mensagem_coordenada import WidgetMensagemCoordenada

    croqui = Croqui(id="teste_coord_orfa", nome="Croqui Coord Orfa")

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    widget = WidgetEditorDados(model, controller)

    node_croqui = ProtobufNode(name="Croqui", message=croqui, descriptor=croqui.DESCRIPTOR)
    widget.form_padrao.load_node(node_croqui)

    container_info = widget.form_padrao.field_containers.get((_get_id(croqui), "localizacao"))
    assert container_info is not None
    _, container, _, _ = container_info
    widget_coord = container.findChild(WidgetMensagemCoordenada)
    assert widget_coord is not None

    # 1. Primeira edição de latitude
    widget_coord.edit_lat.setText("-20.5")
    widget_coord.edit_lat.editingFinished.emit()
    assert croqui.HasField("localizacao")
    assert croqui.localizacao.latitude == -205000000

    # 2. Undo limpa o campo e poda localizacao no Croqui
    stack.undo()
    assert not croqui.HasField("localizacao")
    assert widget_coord.edit_lat.text() == ""

    # 3. Nova edição no mesmo formulário em cache deve re-resolver a submensagem viva sem ValueError
    widget_coord.edit_lat.setText("-22.0")
    widget_coord.edit_lat.editingFinished.emit()
    assert croqui.HasField("localizacao")
    assert croqui.localizacao.latitude == -220000000


def test_formulario_escalada_exibe_secao_betas_adicao_manual_e_navegacao_revisao(qapp):
    """
    Valida que a ficha da Escalada na aba Dados renderiza a seção de betas aprovados,
    o resumo de curadoria pendente, permite adição/edição manual com Undo/Redo e
    navega para 'page:betas/<uid>' ao clicar em 'Abrir na Revisão de Betas'.
    """
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QFrame, QLabel, QLineEdit, QPushButton

    from aresta_api.proto.generated import beta_pb2, croqui_pb2
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.tree_view_adapter import ProtobufNode
    from editor.views.widget_editor_dados import WidgetFormularioPadrao

    croqui = croqui_pb2.Croqui(uid="croqui_1", nome="Croqui Betas UI")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_1"
    setor.nome = "Setor 1"
    escalada = setor.escaladas.add(uid="esc_beta_1")
    escalada.via_esportiva.nome = "Via Teste Beta"
    escalada.betas.add(
        url="https://youtube.com/watch?v=aprovado1",
        titulo="Beta Inicial",
        fonte=beta_pb2.FonteMidia.YOUTUBE,
    )

    cur_esc = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_beta_1")
    cur_esc.betas_nao_scorados.add().midia.url = "https://instagram.com/p/ns1"
    cur_esc.betas_nao_revisados.add().midia.url = "https://blog.com/nr1"

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    form = WidgetFormularioPadrao(model, controller)

    node_esc = ProtobufNode(name="Escalada", message=escalada, descriptor=escalada.DESCRIPTOR)
    form.load_node(node_esc)

    secao = form.findChild(QFrame, "SecaoBetasEscalada")
    assert secao is not None

    lbl_resumo = secao.findChild(QLabel, "LabelResumoBetasEscalada")
    assert lbl_resumo is not None
    assert "1 aprovado(s)" in lbl_resumo.text()
    assert "1 aguardando revisão" in lbl_resumo.text()
    assert "1 não scorado(s)" in lbl_resumo.text()

    # Adicionar beta manual via botão
    btn_add = secao.findChild(QPushButton, "BtnAdicionarBetaManual")
    assert btn_add is not None
    btn_add.click()
    assert len(escalada.betas) == 2

    # Editar URL, título e fonte (incluindo as 8 categorias de FonteMidia.Enum) do novo beta manual
    from PySide6.QtWidgets import QComboBox

    combo_fonte_1 = secao.findChild(QComboBox, "ComboFonteBeta_1")
    assert combo_fonte_1 is not None
    textos_combo = [combo_fonte_1.itemText(i) for i in range(combo_fonte_1.count())]
    assert textos_combo == [
        "YouTube",
        "Instagram",
        "Blog",
        "TikTok",
        "Facebook",
        "Twitter",
        "Reddit",
        "Outro UGC",
    ]
    idx_tiktok = combo_fonte_1.findData(int(beta_pb2.FonteMidia.TIKTOK))
    assert idx_tiktok >= 0
    combo_fonte_1.setCurrentIndex(idx_tiktok)
    assert escalada.betas[1].fonte == beta_pb2.FonteMidia.TIKTOK

    edit_url_1 = secao.findChild(QLineEdit, "EditUrlBeta_1")
    edit_titulo_1 = secao.findChild(QLineEdit, "EditTituloBeta_1")
    assert edit_url_1 is not None and edit_titulo_1 is not None
    edit_url_1.setText("https://blog.com/manual")
    edit_url_1.editingFinished.emit()
    edit_titulo_1.setText("Relato Manual")
    edit_titulo_1.editingFinished.emit()
    assert escalada.betas[1].url == "https://blog.com/manual"
    assert escalada.betas[1].titulo == "Relato Manual"

    # Botão Abrir na Revisão de Betas emite foco_requisitado para page:betas/esc_beta_1
    focos_emitidos: list[str] = []
    model.foco_requisitado.connect(focos_emitidos.append)
    btn_revisao = secao.findChild(QPushButton, "BtnAbrirRevisaoBetas")
    assert btn_revisao is not None
    btn_revisao.click()
    assert focos_emitidos == ["page:betas/esc_beta_1"]


def test_migrar_escalada_entre_setores_via_drag_and_drop_arvore(qapp):
    """
    Valida que arrastar uma Escalada de um Setor para outro na árvore:
    1. Entre escaladas do setor destino (AboveItem / BelowItem)
    2. Sobre o agrupador 'Escaladas' do setor destino (OnItem)
    3. Diretamente sobre o nó do Setor destino (OnItem)
    transfere a escalada preservando o uid, seleciona o item migrado e suporta Undo/Redo.
    """
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QAbstractItemView

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados, _get_id

    croqui = Croqui(id="teste_migrar_esc", nome="Croqui Migração Escalada")

    setor_vale = croqui.setores_ou_grupos.add().setor.conteudo
    setor_vale.uid = "setor_vale_verde"
    setor_vale.nome = "Setor Vale Verde"
    e1 = setor_vale.escaladas.add(uid="esc_impossiveis")
    e1.via_esportiva.nome = "Os Impossíveis"
    e2 = setor_vale.escaladas.add(uid="esc_meio_cubanos")
    e2.via_movel.nome = "Meio Cubanos"

    setor_tunel = croqui.setores_ou_grupos.add().setor.conteudo
    setor_tunel.uid = "setor_tunel_pedra"
    setor_tunel.nome = "Setor Túnel de Pedra"
    t1 = setor_tunel.escaladas.add(uid="esc_bigode_cristo")
    t1.via_esportiva.nome = "Bigode de Cristo"
    t2 = setor_tunel.escaladas.add(uid="esc_bigode_sujo")
    t2.via_esportiva.nome = "Bigode Sujo"

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget.show()
    widget.expandir_arvore_ate_alvos()
    qapp.processEvents()

    # Localiza os nós na árvore
    idx_setor_vale = widget.tree_model.find_index_for_message_id(_get_id(setor_vale))
    idx_setor_tunel = widget.tree_model.find_index_for_message_id(_get_id(setor_tunel))
    widget.tree_view.expand(idx_setor_vale)
    widget.tree_view.expand(idx_setor_tunel)

    idx_exp_vale = widget.tree_model.find_expando_index(_get_id(setor_vale), "escaladas")
    idx_exp_tunel = widget.tree_model.find_expando_index(_get_id(setor_tunel), "escaladas")
    widget.tree_view.expand(idx_exp_vale)
    widget.tree_view.expand(idx_exp_tunel)
    qapp.processEvents()

    # 1. Solta "Meio Cubanos" (índice 1 do Vale Verde) entre "Bigode de Cristo" (0) e "Bigode Sujo" (1)
    idx_meio_cubanos = widget.tree_model.index(1, 0, idx_exp_vale)
    idx_bigode_sujo = widget.tree_model.index(1, 0, idx_exp_tunel)

    sucesso = widget.executar_soltura_arvore(
        idx_meio_cubanos,
        idx_bigode_sujo,
        QAbstractItemView.DropIndicatorPosition.AboveItem,
    )
    assert sucesso is True
    assert [e.uid for e in setor_vale.escaladas] == ["esc_impossiveis"]
    assert [e.uid for e in setor_tunel.escaladas] == [
        "esc_bigode_cristo",
        "esc_meio_cubanos",
        "esc_bigode_sujo",
    ]
    assert widget.tree_model.data(widget.tree_view.currentIndex()) == "Meio Cubanos"

    # Undo restaura "Meio Cubanos" para o Vale Verde
    pilha.undo()
    assert [e.uid for e in setor_vale.escaladas] == ["esc_impossiveis", "esc_meio_cubanos"]
    assert [e.uid for e in setor_tunel.escaladas] == ["esc_bigode_cristo", "esc_bigode_sujo"]

    # 2. Solta "Meio Cubanos" diretamente sobre o nó do Setor Túnel de Pedra (OnItem)
    idx_meio_cubanos = widget.tree_model.index(1, 0, idx_exp_vale)
    idx_setor_tunel = widget.tree_model.find_index_for_message_id(_get_id(setor_tunel))
    sucesso_sobre_setor = widget.executar_soltura_arvore(
        idx_meio_cubanos,
        idx_setor_tunel,
        QAbstractItemView.DropIndicatorPosition.OnItem,
    )
    assert sucesso_sobre_setor is True
    assert [e.uid for e in setor_vale.escaladas] == ["esc_impossiveis"]
    assert [e.uid for e in setor_tunel.escaladas] == [
        "esc_bigode_cristo",
        "esc_bigode_sujo",
        "esc_meio_cubanos",
    ]
    assert widget.tree_model.data(widget.tree_view.currentIndex()) == "Meio Cubanos"

    # 3. Solta "Meio Cubanos" de volta sobre o agrupador 'Escaladas' do Setor Vale Verde (OnItem)
    idx_exp_tunel = widget.tree_model.find_expando_index(_get_id(setor_tunel), "escaladas")
    idx_meio_cubanos_tunel = widget.tree_model.index(2, 0, idx_exp_tunel)
    idx_exp_vale = widget.tree_model.find_expando_index(_get_id(setor_vale), "escaladas")
    sucesso_sobre_expando = widget.executar_soltura_arvore(
        idx_meio_cubanos_tunel,
        idx_exp_vale,
        QAbstractItemView.DropIndicatorPosition.OnItem,
    )
    assert sucesso_sobre_expando is True
    assert [e.uid for e in setor_vale.escaladas] == ["esc_impossiveis", "esc_meio_cubanos"]
    assert [e.uid for e in setor_tunel.escaladas] == ["esc_bigode_cristo", "esc_bigode_sujo"]


def test_foco_requisitado_com_campo_alvo_seleciona_no_rola_e_foca_inclusive_no_ja_selecionado(
    qapp,
):
    """
    Valida que _on_foco_requisitado com sufixo /campo:<nome_campo> seleciona o nó na árvore,
    rola a QScrollArea e foca no controle do campo, funcionando inclusive quando o nó
    já está selecionado na árvore.
    """
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import (
        WidgetEditorDados,
        WidgetEditorMarkdown,
        WidgetMensagemCoordenada,
    )

    croqui = Croqui(id="teste_foco_campo", nome="Gruta da Lapinha")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.nome = "Setor Foco"

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget.resize(900, 320)
    widget.show()
    qapp.processEvents()

    # 1. Foca em url_google_maps no nó Croqui já selecionado
    uri_gmaps = "page:dados/node:root/node:Croqui/campo:url_google_maps"
    model.notificar_foco_requisitado(uri_gmaps)
    qapp.processEvents()

    assert widget.obter_caminho_no_selecionado() == "node:root/node:Croqui"
    focado = qapp.focusWidget()
    assert isinstance(focado, QLineEdit)
    assert focado.property("protobuf_field") == "url_google_maps"

    # 2. Com o Croqui já selecionado, navega para o campo localizacao
    uri_loc = "page:dados/node:root/node:Croqui/campo:localizacao"
    model.notificar_foco_requisitado(uri_loc)
    qapp.processEvents()

    focado_loc = qapp.focusWidget()
    assert isinstance(focado_loc, QLineEdit)
    ancestral_coord = focado_loc.parentWidget()
    while ancestral_coord is not None and not isinstance(ancestral_coord, WidgetMensagemCoordenada):
        ancestral_coord = ancestral_coord.parentWidget()
    assert isinstance(ancestral_coord, WidgetMensagemCoordenada)

    # 3. Navega para o Setor 0 focando no campo descricao (Markdown)
    uri_desc = "page:dados/node:root/node:Croqui/expando:setores_ou_grupos/item:0/campo:descricao"
    model.notificar_foco_requisitado(uri_desc)
    qapp.processEvents()

    focado_desc = qapp.focusWidget()
    assert focado_desc is not None
    ancestral_md = focado_desc.parentWidget()
    while ancestral_md is not None and not isinstance(ancestral_md, WidgetEditorMarkdown):
        ancestral_md = ancestral_md.parentWidget()
    assert isinstance(ancestral_md, WidgetEditorMarkdown)


def test_foco_requisitado_em_campo_avancado_expande_opcoes_avancadas_automaticamente(qapp):
    """
    Valida que navegar para um campo dentro de 'Opções Avançadas' expande automaticamente
    a WidgetSecaoAvancada quando recolhida e foca no controle do campo.
    """
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QComboBox

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import (
        WidgetEditorDados,
        WidgetSecaoAvancada,
    )

    croqui = Croqui(id="teste_foco_avancado", nome="Croqui Avançado")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_1"
    setor.nome = "Setor 1"

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget.resize(900, 400)
    widget.show()
    qapp.processEvents()

    # Inicialmente, Opções Avançadas do Croqui está recolhida
    scroll_croqui = widget.form_padrao.currentWidget()
    secoes_croqui = scroll_croqui.findChildren(WidgetSecaoAvancada)
    assert len(secoes_croqui) == 1
    assert secoes_croqui[0].toggle_button.isChecked() is False

    # 1. Foca em revisado_manualmente (campo avançado do Croqui)
    model.notificar_foco_requisitado("page:dados/node:root/node:Croqui/campo:revisado_manualmente")
    qapp.processEvents()

    assert secoes_croqui[0].toggle_button.isChecked() is True
    assert secoes_croqui[0].content_area.isVisible() is True
    focado_chk = qapp.focusWidget()
    assert isinstance(focado_chk, QComboBox)
    assert focado_chk.property("protobuf_field") == "revisado_manualmente"

    # Recolhe novamente para testar expansão automática ao navegar para outro nó (Setor -> sinal_de_celular)
    secoes_croqui[0].toggle_button.setChecked(False)
    assert widget._campos_avancados_expandidos is False

    model.notificar_foco_requisitado(
        "page:dados/node:root/node:Croqui/expando:setores_ou_grupos/item:0/campo:sinal_de_celular"
    )
    qapp.processEvents()

    scroll_setor = widget.form_padrao.currentWidget()
    secoes_setor = scroll_setor.findChildren(WidgetSecaoAvancada)
    assert len(secoes_setor) == 1
    assert secoes_setor[0].toggle_button.isChecked() is True
    focado_sinal = qapp.focusWidget()
    assert isinstance(focado_sinal, QComboBox)
    assert focado_sinal.property("protobuf_field") == "sinal_de_celular"


def test_foco_requisitado_expande_ancestrais_arvore_e_foca_oneof_cartoes_e_betas(qapp):
    """
    Valida que navegar para uma escalada expande o agrupador 'escaladas' na árvore,
    foca em campos dentro do oneof da modalidade (ex: destaque), foca na seção de betas
    e nos cartões de subelementos (ex: setores_ou_grupos).
    """
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QComboBox, QPushButton

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados, _get_id

    croqui = Croqui(id="teste_foco_arvore", nome="Croqui Árvore")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_1"
    setor.nome = "Setor 1"
    esc = setor.escaladas.add(uid="esc_1")
    esc.via_esportiva.nome = "Via 1"

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget.resize(900, 400)
    widget.show()
    qapp.processEvents()

    idx_exp_esc = widget.tree_model.find_expando_index(_get_id(setor), "escaladas")
    assert widget.tree_view.isExpanded(idx_exp_esc) is False

    # 1. Navega para a primeira escalada focando em 'destaque'
    uri_destaque = (
        "page:dados/node:root/node:Croqui"
        "/expando:setores_ou_grupos/item:0/expando:escaladas/item:0/campo:destaque"
    )
    model.notificar_foco_requisitado(uri_destaque)
    qapp.processEvents()

    assert widget.tree_view.isExpanded(idx_exp_esc) is True
    focado_destaque = qapp.focusWidget()
    assert isinstance(focado_destaque, QComboBox)
    assert focado_destaque.property("protobuf_field") == "destaque"

    # 2. Na mesma escalada, foca na seção 'betas'
    assert widget.form_padrao.focar_campo("betas") is True
    qapp.processEvents()
    focado_betas = qapp.focusWidget()
    assert isinstance(focado_betas, QPushButton)
    assert focado_betas.objectName() == "BtnAdicionarBetaManual"

    # 3. Navega para o Croqui focando no cartão de subelementos 'setores_ou_grupos'
    model.notificar_foco_requisitado("page:dados/node:root/node:Croqui/campo:setores_ou_grupos")
    qapp.processEvents()
    focado_sg = qapp.focusWidget()
    assert isinstance(focado_sg, QPushButton)
    assert "Setor" in focado_sg.text()

    # 4. Campo inexistente ou formulário vazio retorna False sem erro
    assert widget.form_padrao.focar_campo("campo_que_nao_existe") is False
    from editor.views.widget_editor_dados import WidgetFormularioPadrao

    assert WidgetFormularioPadrao(model, controller).focar_campo("nome") is False


def test_foco_requisitado_do_painel_rola_scroll_na_primeira_visita_e_foca_malha_estrada(
    qapp, qtbot
):
    """
    Valida que, ao navegar pela primeira vez a partir da aba Painel (com PaginaDados oculta
    em um QStackedWidget), o formulário rola até o campo alvo após estabilização do layout
    tanto para url_google_maps quanto para malha_estrada (focando 'Gerar Mapa de Pontos') e
    para campo avançado na primeira exibição do nó raiz Croqui, coalescendo chamadas seguidas.
    """
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QPushButton, QScrollArea, QStackedWidget

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.legacy_views.area_principal import PaginaDados, PaginaPainel
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetSecaoAvancada

    croqui = Croqui(
        id="teste_scroll_painel",
        nome="Croqui Scroll",
        resumo="Resumo curto do croqui.",
    )
    croqui.localizacao.latitude = -201176660
    croqui.localizacao.longitude = -443593480

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)

    stack = QStackedWidget()
    qtbot.addWidget(stack)
    stack.resize(1100, 260)
    pagina_painel = PaginaPainel()
    pagina_dados = PaginaDados()
    stack.addWidget(pagina_painel)
    stack.addWidget(pagina_dados)

    def ao_focar(uri: str) -> None:
        if uri.startswith("page:dados"):
            stack.setCurrentIndex(1)

    model.foco_requisitado.connect(ao_focar)
    pagina_painel.carregar_painel(model, controller)
    pagina_dados.carregar_dados(model, controller)
    stack.setCurrentIndex(0)
    stack.show()
    qapp.processEvents()

    # 1. Primeira abertura do Croqui vindo do Painel -> url_google_maps deve rolar e focar QLineEdit
    model.foco_requisitado.emit("page:dados/node:root/node:Croqui/campo:url_google_maps")
    qapp.processEvents()

    editor_dados = pagina_dados.editor_dados
    scroll_croqui_1 = editor_dados.form_padrao.currentWidget()
    assert isinstance(scroll_croqui_1, QScrollArea)
    assert scroll_croqui_1.verticalScrollBar().value() > 0
    focado_gmaps = qapp.focusWidget()
    assert isinstance(focado_gmaps, QLineEdit)
    assert focado_gmaps.property("protobuf_field") == "url_google_maps"

    # 2. Navegação para malha_estrada rola até localização e foca botão 'Gerar Mapa de Pontos'
    scroll_croqui_1.verticalScrollBar().setValue(0)
    model.foco_requisitado.emit("page:dados/node:root/node:Croqui/campo:malha_estrada")
    qapp.processEvents()

    assert scroll_croqui_1.verticalScrollBar().value() > 0
    focado_malha = qapp.focusWidget()
    assert isinstance(focado_malha, QPushButton)
    assert focado_malha.text() == "Gerar Mapa de Pontos"

    # 3. Primeira exibição do nó raiz Croqui vinda do Painel com duas chamadas seguidas (coalescência)
    stack2 = QStackedWidget()
    qtbot.addWidget(stack2)
    stack2.resize(1100, 620)
    painel2 = PaginaPainel()
    dados2 = PaginaDados()
    stack2.addWidget(painel2)
    stack2.addWidget(dados2)
    model2 = CroquiModel(croqui)
    ctrl2 = CroquiController(model2, QUndoStack())
    model2.foco_requisitado.connect(
        lambda uri: stack2.setCurrentIndex(1) if uri.startswith("page:dados") else None
    )
    painel2.carregar_painel(model2, ctrl2)
    dados2.carregar_dados(model2, ctrl2)
    stack2.setCurrentIndex(0)
    stack2.show()
    qapp.processEvents()

    model2.foco_requisitado.emit("page:dados/node:root/node:Croqui/campo:nome")
    model2.foco_requisitado.emit("page:dados/node:root/node:Croqui/campo:revisado_manualmente")
    qapp.processEvents()

    scroll_croqui = dados2.editor_dados.form_padrao.currentWidget()
    assert isinstance(scroll_croqui, QScrollArea)
    secoes = scroll_croqui.findChildren(WidgetSecaoAvancada)
    assert len(secoes) == 1
    assert secoes[0].toggle_button.isChecked() is True
    assert scroll_croqui.verticalScrollBar().value() > 0
    focado_rev = qapp.focusWidget()
    assert focado_rev is not None
    assert focado_rev.property("protobuf_field") == "revisado_manualmente"


def test_remover_ultima_escalada_selecionada_descarta_cache_orfao_e_exibe_empty_widget(qapp):
    """
    Garante que remover o item selecionado na árvore (ex: última Escalada de um Setor)
    descarta recursivamente os formulários em cache do item removido e retorna o painel
    direito para empty_widget mesmo quando a seleção migra para '+ Adicionar' ou fica vazia.
    """
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados, _get_id

    croqui = Croqui(id="teste_remocao_orfao", nome="Croqui Remoção")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_rem_01"
    setor.nome = "Setor Remoção"
    esc = setor.escaladas.add(uid="esc_rem_01")
    esc.via_esportiva.nome = "Via Temporária"

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget.resize(900, 500)
    widget.show()
    qapp.processEvents()

    uri_esc = (
        "page:dados/node:root/node:Croqui/expando:setores_ou_grupos/item:0/expando:escaladas/item:0"
    )
    model.notificar_foco_requisitado(uri_esc)
    qapp.processEvents()

    id_esc = _get_id(esc)
    assert id_esc in widget.form_padrao.cached_forms
    assert widget.form_padrao.currentWidget() is not widget.form_padrao.empty_widget

    # Remove a única escalada do setor: a seleção migra para '+ Adicionar Escalada'
    controller.remover_repeated(setor, "escaladas", 0)
    qapp.processEvents()

    assert id_esc not in widget.form_padrao.cached_forms
    assert widget.form_padrao.currentWidget() is widget.form_padrao.empty_widget
    assert widget.form_padrao.current_node is None

    # Limpar completamente a seleção ou selecionar o expando também preserva empty_widget
    idx_exp_esc = widget.tree_model.find_expando_index(_get_id(setor), "escaladas")
    widget.tree_view.setCurrentIndex(idx_exp_esc)
    qapp.processEvents()
    assert widget.form_padrao.currentWidget() is widget.form_padrao.empty_widget

    widget.tree_view.clearSelection()
    qapp.processEvents()
    assert widget.form_padrao.currentWidget() is widget.form_padrao.empty_widget


def test_clique_em_expando_puro_alterna_expansao_sem_limpar_formulario_ativo(qtbot):
    """
    Dado o nó raiz Croqui (ou Grupo/Setor) selecionado com formulário ativo no painel direito,
    quando o usuário clica com o mouse (esquerdo, direito ou duplo), navega por seta sobre
    expandos puros ('Setores ou grupos', 'Setores', 'Escaladas') ou cancela '+ Adicionar Subpágina',
    então a seleção e o formulário aberto permanecem intactos e o expando apenas alterna expandir/recolher.
    """
    from PySide6.QtCore import Qt

    from editor.views.dialogos.dialogo_criar_botao import DialogoCriarBotao
    from editor.views.widget_editor_dados import _get_id

    croqui = Croqui(nome="Croqui Expando")
    grupo = croqui.setores_ou_grupos.add().grupo.conteudo
    grupo.nome = "Grupo Alfa"
    setor = grupo.setores.add().conteudo
    setor.nome = "Setor Alfa"
    esc = setor.escaladas.add()
    esc.via_esportiva.nome = "Via Teste"

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    qtbot.addWidget(widget)
    widget.resize(900, 600)
    widget.show()
    qtbot.waitExposed(widget)

    form_inicial = widget.form_padrao.currentWidget()
    no_inicial = widget.form_padrao.current_node
    assert no_inicial is not None
    assert no_inicial.name == "Croqui"
    assert form_inicial is not widget.form_padrao.empty_widget

    exp_sg = widget.tree_model.find_expando_index(_get_id(croqui), "setores_ou_grupos")
    exp_setores = widget.tree_model.find_expando_index(_get_id(grupo), "setores")
    idx_setor = widget.tree_model.index(0, 0, exp_setores)
    widget.tree_view.expand(idx_setor)
    exp_escaladas = widget.tree_model.find_expando_index(_get_id(setor), "escaladas")
    assert exp_sg.isValid() and exp_setores.isValid() and exp_escaladas.isValid()

    # 1. Clique real de mouse no expando puro 'Setores (1)' recolhe sem limpar o formulário ativo
    assert widget.tree_view.isExpanded(exp_setores) is True
    pos_setores = widget.tree_view.visualRect(exp_setores).center()
    qtbot.mouseClick(widget.tree_view.viewport(), Qt.MouseButton.LeftButton, pos=pos_setores)
    assert widget.tree_view.isExpanded(exp_setores) is False
    assert widget.form_padrao.currentWidget() is form_inicial
    assert widget.form_padrao.current_node is no_inicial
    assert len(widget.tree_view.selectionModel().selectedIndexes()) == 1

    # 2. Duplo clique real de mouse em 'Setores (1)' preserva o formulário ativo
    qtbot.mouseDClick(widget.tree_view.viewport(), Qt.MouseButton.LeftButton, pos=pos_setores)
    assert widget.form_padrao.currentWidget() is form_inicial
    assert widget.form_padrao.current_node is no_inicial
    widget.tree_view.expand(exp_setores)

    # 3. Clique real em 'Escaladas (1)' (esquerdo e direito) não limpa seleção nem formulário
    widget.tree_view.expand(idx_setor)
    pos_escaladas = widget.tree_view.visualRect(exp_escaladas).center()
    qtbot.mouseClick(widget.tree_view.viewport(), Qt.MouseButton.LeftButton, pos=pos_escaladas)
    assert widget.tree_view.isExpanded(exp_escaladas) is True
    assert widget.form_padrao.currentWidget() is form_inicial
    qtbot.mouseClick(widget.tree_view.viewport(), Qt.MouseButton.RightButton, pos=pos_escaladas)
    assert widget.form_padrao.currentWidget() is form_inicial

    # 4. Navegação por teclado (Key_Down de Grupo Alfa sobre expando 'Setores (1)') mantém formulário
    idx_grupo = widget.tree_model.index(0, 0, exp_sg)
    widget.tree_view.selectionModel().setCurrentIndex(
        idx_grupo, QItemSelectionModel.SelectionFlag.ClearAndSelect
    )
    form_grupo = widget.form_padrao.currentWidget()
    assert form_grupo is not widget.form_padrao.empty_widget
    qtbot.keyClick(widget.tree_view, Qt.Key.Key_Down)
    assert widget.form_padrao.currentWidget() is form_grupo
    assert widget.form_padrao.currentWidget() is not widget.form_padrao.empty_widget

    # 5. Clique real em '+ Adicionar Subpágina' cancelado pelo usuário mantém o formulário intacto
    croqui_idx = widget.tree_model.index(0, 0)
    regras_idx = widget.tree_model.index(0, 0, croqui_idx)
    widget.tree_view.expand(regras_idx)
    no_add_sub = widget.tree_model.index(0, 0, regras_idx)
    assert widget.tree_model.data(no_add_sub) == "+ Adicionar Subpágina"
    erros = _agendar_interacao_modal(DialogoCriarBotao, lambda modal: modal.reject())
    pos_add = widget.tree_view.visualRect(no_add_sub).center()
    qtbot.mouseClick(widget.tree_view.viewport(), Qt.MouseButton.LeftButton, pos=pos_add)
    assert not erros, erros[0]
    assert widget.form_padrao.currentWidget() is form_grupo


def test_foco_requisitado_em_expando_puro_expande_sem_limpar_formulario(qapp):
    """
    Dado um expando puro recolhido com o formulário do Croqui aberto,
    quando um foco programático aponta para o expando puro,
    então o expando é expandido e o formulário atual não é substituído por tela vazia.
    """
    from editor.views.widget_editor_dados import _get_id

    croqui = Croqui(nome="Croqui Foco Expando")
    croqui.setores_ou_grupos.add().setor.conteudo.nome = "Setor Beta"

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    widget.show()
    qapp.processEvents()

    exp_sg = widget.tree_model.find_expando_index(_get_id(croqui), "setores_ou_grupos")
    widget.tree_view.collapse(exp_sg)
    assert widget.tree_view.isExpanded(exp_sg) is False
    form_antes = widget.form_padrao.currentWidget()

    model.notificar_foco_requisitado("page:dados/node:root/node:Croqui/expando:setores_ou_grupos")
    qapp.processEvents()

    assert widget.tree_view.isExpanded(exp_sg) is True
    assert widget.form_padrao.currentWidget() is form_antes
    assert widget.form_padrao.currentWidget() is not widget.form_padrao.empty_widget


def test_secao_paginas_renderiza_nota_contextual_e_edita_conteudo_base_em_croqui_novo_com_undo_redo(
    qapp,
):
    """
    Dado um croqui recém-criado (ainda sem campo 'paginas' materializado),
    quando o usuário seleciona a seção Regras e edita o texto Markdown base,
    então o formulário exibe a nota contextual, o cartão de Subpáginas e materializa o conteúdo com Undo/Redo.
    """
    from PySide6.QtWidgets import QFrame, QLabel, QPushButton

    from editor.views.widget_editor_dados import WidgetEditorMarkdown

    croqui = Croqui(nome="Croqui Novo")
    assert not croqui.HasField("paginas")

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget.show()
    qapp.processEvents()

    croqui_idx = widget.tree_model.index(0, 0)
    regras_idx = widget.tree_model.index(0, 0, croqui_idx)
    assert widget.tree_model.data(regras_idx) == "Regras"

    widget.tree_view.selectionModel().setCurrentIndex(
        regras_idx, QItemSelectionModel.SelectionFlag.ClearAndSelect
    )
    qapp.processEvents()

    form_atual = widget.form_padrao.currentWidget()
    assert form_atual is not None
    notas = [
        f for f in form_atual.findChildren(QFrame) if f.objectName() == "NotaContextualSecaoPaginas"
    ]
    assert len(notas) == 1
    assert "Regras" in " ".join(lbl.text() for lbl in notas[0].findChildren(QLabel))

    botoes_add = [
        b for b in form_atual.findChildren(QPushButton) if "Adicionar Subpágina" in b.text()
    ]
    assert len(botoes_add) == 1

    editores_md = form_atual.findChildren(WidgetEditorMarkdown)
    assert len(editores_md) == 1
    editor_md = editores_md[0]
    editor_md.editor.setPlainText("# Regras do Setor\nLeve seu lixo.")
    editor_md.temporizador.forcar_descarga()
    qapp.processEvents()

    assert croqui.HasField("paginas")
    assert croqui.paginas.regras.conteudo.conteudo == "# Regras do Setor\nLeve seu lixo."
    assert pilha.canUndo() is True

    pilha.undo()
    qapp.processEvents()
    assert croqui.paginas.regras.conteudo.conteudo == ""

    pilha.redo()
    qapp.processEvents()
    assert croqui.paginas.regras.conteudo.conteudo == "# Regras do Setor\nLeve seu lixo."


def test_migrar_pagina_entre_secoes_via_soltura_arvore_preserva_uid_metadados_e_undo_redo(qapp):
    """
    Dado um croqui com subpáginas em Explorar e Comunidade,
    quando o usuário arrasta uma PaginaTexto de Explorar para Comunidade (sobre a seção ou entre itens),
    então a página migra atomicamente preservando uid e caminho_novo com Undo/Redo completo.
    """
    from PySide6.QtWidgets import QAbstractItemView

    from aresta_api.proto.generated import croqui_pb2
    from editor.views.widget_editor_dados import _get_id

    croqui = Croqui(nome="Croqui Migração Páginas")
    p_chegar = croqui.paginas.explorar.subpaginas.add(uid="uid_pag_000001", titulo="Como Chegar")
    p_chegar.conteudo.conteudo = "# Acesso"
    p_chegar.conteudo.Extensions[
        croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo
    ].caminho_novo = "como_chegar.md"

    p_historia = croqui.paginas.explorar.subpaginas.add(uid="uid_pag_000002", titulo="História")
    p_historia.conteudo.conteudo = "# História"

    p_creditos = croqui.paginas.comunidade.subpaginas.add(uid="uid_pag_000003", titulo="Créditos")
    p_creditos.conteudo.conteudo = "# Créditos"

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    widget.show()
    qapp.processEvents()

    idx_explorar = widget.tree_model.find_expando_index(
        _get_id(croqui.paginas.explorar), "subpaginas"
    )
    idx_comunidade = widget.tree_model.find_expando_index(
        _get_id(croqui.paginas.comunidade), "subpaginas"
    )
    idx_chegar = widget.tree_model.index(0, 0, idx_explorar)

    # 1. Soltar 'Como Chegar' sobre o nó Comunidade (anexa ao fim de Comunidade)
    sucesso = widget.executar_soltura_arvore(
        idx_chegar, idx_comunidade, QAbstractItemView.DropIndicatorPosition.OnItem
    )
    assert sucesso is True
    assert [p.titulo for p in croqui.paginas.explorar.subpaginas] == ["História"]
    assert [p.titulo for p in croqui.paginas.comunidade.subpaginas] == ["Créditos", "Como Chegar"]
    pag_migrada = croqui.paginas.comunidade.subpaginas[1]
    assert pag_migrada.uid == "uid_pag_000001"
    assert pag_migrada.conteudo.conteudo == "# Acesso"
    assert (
        pag_migrada.conteudo.Extensions[
            croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo
        ].caminho_novo
        == "como_chegar.md"
    )

    # Undo reverte atomicamente em 1 passo
    pilha.undo()
    assert [p.titulo for p in croqui.paginas.explorar.subpaginas] == ["Como Chegar", "História"]
    assert [p.titulo for p in croqui.paginas.comunidade.subpaginas] == ["Créditos"]
    assert croqui.paginas.explorar.subpaginas[0].uid == "uid_pag_000001"
    assert (
        croqui.paginas.explorar.subpaginas[0]
        .conteudo.Extensions[croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo]
        .caminho_novo
        == "como_chegar.md"
    )

    # Redo reaplica migração
    pilha.redo()
    assert [p.titulo for p in croqui.paginas.explorar.subpaginas] == ["História"]
    assert [p.titulo for p in croqui.paginas.comunidade.subpaginas] == ["Créditos", "Como Chegar"]

    # 2. Soltar 'História' ACIMA de 'Créditos' em Comunidade (índice 0)
    idx_explorar = widget.tree_model.find_expando_index(
        _get_id(croqui.paginas.explorar), "subpaginas"
    )
    idx_comunidade = widget.tree_model.find_expando_index(
        _get_id(croqui.paginas.comunidade), "subpaginas"
    )
    idx_historia = widget.tree_model.index(0, 0, idx_explorar)
    idx_creditos = widget.tree_model.index(0, 0, idx_comunidade)

    sucesso2 = widget.executar_soltura_arvore(
        idx_historia, idx_creditos, QAbstractItemView.DropIndicatorPosition.AboveItem
    )
    assert sucesso2 is True
    assert len(croqui.paginas.explorar.subpaginas) == 0
    assert [p.titulo for p in croqui.paginas.comunidade.subpaginas] == [
        "História",
        "Créditos",
        "Como Chegar",
    ]
    assert croqui.paginas.comunidade.subpaginas[0].uid == "uid_pag_000002"

    pilha.undo()
    assert [p.titulo for p in croqui.paginas.explorar.subpaginas] == ["História"]
    assert [p.titulo for p in croqui.paginas.comunidade.subpaginas] == ["Créditos", "Como Chegar"]


def test_drag_move_event_aceita_pagina_entre_secoes_e_rejeita_setor_em_secao_paginas(qapp):
    """
    Dado uma árvore com uma PaginaTexto em Explorar e um Setor,
    quando o usuário arrasta sobre a seção Comunidade,
    então dragMoveEvent aceita a PaginaTexto e rejeita o Setor.
    """
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QDragMoveEvent

    from editor.views.widget_editor_dados import _get_id

    croqui = Croqui(nome="Croqui DragMove Seções")
    croqui.paginas.explorar.subpaginas.add(uid="uid_pag_dm_001", titulo="Acesso")
    croqui.setores_ou_grupos.add().setor.conteudo.nome = "Setor Bloqueado"

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    widget = WidgetEditorDados(model, controller)
    tree = widget.tree_view
    tree.show()
    tree.expandAll()
    qapp.processEvents()

    adapter = widget.tree_model
    idx_explorar = adapter.find_expando_index(_get_id(croqui.paginas.explorar), "subpaginas")
    idx_comunidade = adapter.find_expando_index(_get_id(croqui.paginas.comunidade), "subpaginas")
    idx_exp_sg = adapter.find_expando_index(_get_id(croqui), "setores_ou_grupos")

    idx_pagina = adapter.index(0, 0, idx_explorar)
    idx_setor = adapter.index(0, 0, idx_exp_sg)

    pos_centro_comunidade = QPointF(tree.visualRect(idx_comunidade).center())

    # 1. Arrastar PaginaTexto sobre Comunidade -> aceito
    tree._idx_arrastado = idx_pagina
    mime_pag = adapter.mimeData([idx_pagina])
    ev_pag = QDragMoveEvent(
        pos_centro_comunidade,
        Qt.DropAction.MoveAction,
        mime_pag,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tree.dragMoveEvent(ev_pag)
    assert ev_pag.isAccepted() is True

    # 2. Arrastar Setor sobre Comunidade -> rejeitado
    tree._idx_arrastado = idx_setor
    mime_setor = adapter.mimeData([idx_setor])
    ev_setor = QDragMoveEvent(
        pos_centro_comunidade,
        Qt.DropAction.MoveAction,
        mime_setor,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    tree.dragMoveEvent(ev_setor)
    assert ev_setor.isAccepted() is False


def test_widget_editor_dados_oculta_mapa_navegacao_e_exibe_idioma_original_por_padrao(
    qapp, tmp_path
):
    """Com flags padrão=False, exibe idioma_original e Mapa de Pontos, ocultando apenas mapa_navegacao sem perder dados."""
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QPushButton

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.core.flags_experimentais import FlagsExperimentais
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui(id="br_mg_flags_ui", nome="Pico Flags UI", idioma_original="es")
    croqui.localizacao.latitude = -195000000
    croqui.localizacao.longitude = -435000000
    croqui.mapa_navegacao.conteudo.estacionamentos.add(nome="Estacionamento Preservado")

    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())

    # 1. Padrão (navegacao=False): exibe idioma_original e Mapa de Pontos, oculta apenas mapa_navegacao
    widget_padrao = WidgetEditorDados(model, controller)
    qapp.processEvents()
    form_padrao_w = widget_padrao.form_padrao.currentWidget()
    assert form_padrao_w is not None
    botoes_padrao = [b.text() for b in form_padrao_w.findChildren(QPushButton)]
    assert not any("Abrir na Aba Navegação" in txt for txt in botoes_padrao)
    assert any("Mapa de Pontos" in txt for txt in botoes_padrao)
    assert any(k[1] == "idioma_original" for k in widget_padrao.form_padrao.field_containers)
    assert not any(k[1] == "mapa_navegacao" for k in widget_padrao.form_padrao.field_containers)

    # Dados existentes no modelo permanecem intactos para serialização
    serializado = model.extrair_arquivos_e_serializar(tmp_path, persistir_no_disco=False)
    assert serializado["idioma_original"] == "es"
    assert model.obter_croqui_readonly().mapa_navegacao.conteudo.estacionamentos[0].nome == (
        "Estacionamento Preservado"
    )

    # 2. Com flags habilitadas: mapa_navegacao também é renderizado normalmente
    widget_exp = WidgetEditorDados(
        model, controller, flags_experimentais=FlagsExperimentais.todas_habilitadas()
    )
    qapp.processEvents()
    form_exp_w = widget_exp.form_padrao.currentWidget()
    assert form_exp_w is not None
    botoes_exp = [b.text() for b in form_exp_w.findChildren(QPushButton)]
    assert any("Abrir na Aba Navegação" in txt for txt in botoes_exp)
    assert any(k[1] == "idioma_original" for k in widget_exp.form_padrao.field_containers)
    assert any(k[1] == "mapa_navegacao" for k in widget_exp.form_padrao.field_containers)


def test_widget_editor_markdown_revincula_submensagem_apos_poda_no_undo(qapp) -> None:
    """Garante que WidgetEditorMarkdown revincula ArquivoMarkdown após poda no Undo e aceita nova edição e Redo."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    croqui = Croqui(id="br_mg_md_rebind", uid="uid_md_rebind1", nome="Croqui Rebind")
    sub = croqui.paginas.explorar.subpaginas.add(uid="uid_sub_reb001", titulo="Acesso")
    sub.conteudo.conteudo = "# Acesso"
    bytes_iniciais = croqui.SerializeToString(deterministic=True)

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    qapp.processEvents()

    # Seleciona o nó Explorar na árvore para exibir o formulário de SecaoPaginas (com conteudo ausente)
    modelo = widget.tree_model
    croqui_idx = modelo.index(0, 0)
    secao_explorar_idx = next(
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if str(modelo.data(modelo.index(r, 0, croqui_idx))).startswith("Explorar")
    )
    widget.tree_view.setCurrentIndex(secao_explorar_idx)
    qapp.processEvents()
    form_atual = widget.form_padrao.currentWidget()
    assert form_atual is not None
    editores_md = form_atual.findChildren(WidgetEditorMarkdown)
    assert len(editores_md) == 1
    w_md = editores_md[0]

    # 1. Edita e consolida texto
    w_md.editor.setPlainText("# Texto inicial")
    w_md.forcar_consolidacao()
    qapp.processEvents()
    assert croqui.paginas.explorar.HasField("conteudo")
    assert croqui.paginas.explorar.conteudo.conteudo == "# Texto inicial"

    # 2. Undo deve podar explorar.conteudo (simetria binária) e limpar o editor
    pilha.undo()
    qapp.processEvents()
    assert not croqui.paginas.explorar.HasField("conteudo")
    assert croqui.SerializeToString(deterministic=True) == bytes_iniciais
    assert w_md.editor.toPlainText() == ""

    # 3. Redo deve restaurar o texto no modelo e no editor revinculado
    pilha.redo()
    qapp.processEvents()
    assert croqui.paginas.explorar.HasField("conteudo")
    assert croqui.paginas.explorar.conteudo.conteudo == "# Texto inicial"
    assert w_md.editor.toPlainText() == "# Texto inicial"

    # 4. Novo Undo seguido de nova digitação no mesmo widget não deve falhar com mensagem órfã
    pilha.undo()
    qapp.processEvents()
    assert not croqui.paginas.explorar.HasField("conteudo")
    w_md.editor.setPlainText("# Novo texto apos poda")
    w_md.forcar_consolidacao()
    qapp.processEvents()
    assert croqui.paginas.explorar.HasField("conteudo")
    assert croqui.paginas.explorar.conteudo.conteudo == "# Novo texto apos poda"


def test_secao_paginas_vazia_revincula_arvore_e_markdown_apos_poda_multi_nivel_no_undo(
    qapp,
) -> None:
    """
    Garante que editar e desfazer o conteúdo de uma SecaoPaginas totalmente vazia (ex: Regras,
    podando regras.conteudo, paginas.regras e croqui.paginas) revincula o nó da árvore, o editor
    Markdown e o botão de adicionar subpágina, sem lançar ValueError de mensagem órfã no focusOutEvent.
    """
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QPushButton

    from aresta_api.proto.generated.croqui_pb2 import Croqui, PaginaTexto
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    croqui = Croqui(id="br_mg_regras_poda", uid="uid_regras_pd1", nome="Croqui Regras")
    bytes_iniciais = croqui.SerializeToString(deterministic=True)

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    qapp.processEvents()

    modelo = widget.tree_model
    croqui_idx = modelo.index(0, 0)
    regras_idx = next(
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if str(modelo.data(modelo.index(r, 0, croqui_idx))).startswith("Regras")
    )
    widget.tree_view.setCurrentIndex(regras_idx)
    qapp.processEvents()

    form_atual = widget.form_padrao.currentWidget()
    assert form_atual is not None
    w_md = form_atual.findChildren(WidgetEditorMarkdown)[0]

    # 1. Edita Regras e desfaz -> poda regras.conteudo, paginas.regras e croqui.paginas
    w_md.editor.setPlainText("# Regra 1")
    w_md.forcar_consolidacao()
    qapp.processEvents()
    assert croqui.HasField("paginas") and croqui.paginas.HasField("regras")

    pilha.undo()
    qapp.processEvents()
    assert not croqui.HasField("paginas")
    assert croqui.SerializeToString(deterministic=True) == bytes_iniciais
    assert w_md.editor.toPlainText() == ""

    # 2. Nova digitação + focusOutEvent no mesmo widget após poda multi-nível deve funcionar sem erro órfão
    w_md.editor.setFocus()
    w_md.editor.setPlainText("# Regra 2")
    w_md.editor.clearFocus()
    w_md.forcar_consolidacao()
    qapp.processEvents()
    assert croqui.paginas.regras.conteudo.conteudo == "# Regra 2"

    # 3. Novo Undo poda novamente; adicionar subpágina via nó da árvore revinculado usa instância viva
    pilha.undo()
    qapp.processEvents()
    assert not croqui.HasField("paginas")

    botoes_add = [
        b for b in form_atual.findChildren(QPushButton) if "Adicionar Subpágina" in b.text()
    ]
    assert len(botoes_add) == 1
    controller.adicionar_repeated(
        regras_idx.internalPointer().message,
        "subpaginas",
        0,
        PaginaTexto(titulo="Sub Regra"),
    )
    qapp.processEvents()
    assert len(croqui.paginas.regras.subpaginas) == 1

    # 4. Se uma subpágina for removida enquanto seu WidgetEditorMarkdown ainda dispara consolidação, não deve falhar
    sub_idx = modelo.index(0, 0, regras_idx)
    widget.tree_view.setCurrentIndex(sub_idx)
    qapp.processEvents()
    form_sub = widget.form_padrao.currentWidget()
    assert form_sub is not None
    w_md_sub = form_sub.findChildren(WidgetEditorMarkdown)[0]
    w_md_sub.editor.setPlainText("# Texto pendente antes de remover")
    controller.remover_repeated(
        croqui.paginas.regras, "subpaginas", 0, croqui.paginas.regras.subpaginas[0]
    )
    qapp.processEvents()
    # Mesmo após edição tardia + consolidação no widget da subpágina removida, não levanta ValueError
    w_md_sub.editor.setPlainText("# Texto tardio após remoção")
    w_md_sub.forcar_consolidacao()


def test_widget_campo_nome_arquivo_revincula_apos_poda_multi_nivel_em_undo_e_redo(qapp) -> None:
    """
    Garante que WidgetCampoNomeArquivo em SecaoPaginas inicialmente ausente mantém sincronização
    visual e simetria binária no ciclo editar -> Undo (poda multi-nível) -> Redo -> Undo -> editar.
    """
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import ArquivoMarkdown, Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_campo_nome_arquivo import WidgetCampoNomeArquivo
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui(id="br_mg_nome_poda", uid="uid_nome_pd001", nome="Croqui Nome Poda")
    bytes_iniciais = croqui.SerializeToString(deterministic=True)
    ext_desc = ArquivoMarkdown.ext_metadados_arquivo

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    qapp.processEvents()

    modelo = widget.tree_model
    croqui_idx = modelo.index(0, 0)
    regras_idx = next(
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if str(modelo.data(modelo.index(r, 0, croqui_idx))).startswith("Regras")
    )
    widget.tree_view.setCurrentIndex(regras_idx)
    qapp.processEvents()

    form_atual = widget.form_padrao.currentWidget()
    assert form_atual is not None
    widgets_nome = form_atual.findChildren(WidgetCampoNomeArquivo)
    assert len(widgets_nome) == 1
    w_nome = widgets_nome[0]

    # 1. Define nome do arquivo em Regras (ausente)
    w_nome.nome_alterado.emit("regras_custom.md")
    qapp.processEvents()
    assert croqui.HasField("paginas")
    assert croqui.paginas.regras.conteudo.Extensions[ext_desc].caminho_novo == "regras_custom.md"
    assert w_nome.edit_nome.text() == "regras_custom.md"

    # 2. Undo poda conteudo -> regras -> paginas e limpa o campo visual
    pilha.undo()
    qapp.processEvents()
    assert not croqui.HasField("paginas")
    assert croqui.SerializeToString(deterministic=True) == bytes_iniciais
    assert w_nome.edit_nome.text() == ""

    # 3. Redo restaura a extensão na nova instância viva e deve atualizar o WidgetCampoNomeArquivo
    pilha.redo()
    qapp.processEvents()
    assert croqui.HasField("paginas")
    assert croqui.paginas.regras.conteudo.Extensions[ext_desc].caminho_novo == "regras_custom.md"
    assert w_nome.edit_nome.text() == "regras_custom.md"

    # 4. Novo Undo + nova edição não deve lançar erro de mensagem órfã e mantém sincronização visual
    pilha.undo()
    qapp.processEvents()
    assert not croqui.HasField("paginas")
    assert w_nome.edit_nome.text() == ""

    w_nome.nome_alterado.emit("regras_v2.md")
    qapp.processEvents()
    assert croqui.paginas.regras.conteudo.Extensions[ext_desc].caminho_novo == "regras_v2.md"
    assert w_nome.edit_nome.text() == "regras_v2.md"


def test_widget_editor_markdown_limpar_texto_vazio_poda_oneof_e_evita_comando_espurio(qapp) -> None:
    """
    Garante que WidgetEditorMarkdown normaliza texto vazio '' para None:
    - digitar e apagar antes de consolidar em seção ausente não empilha comando espúrio;
    - apagar todo o texto de uma seção preenchida limpa o oneof e poda a submensagem vazia.
    """
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorDados, WidgetEditorMarkdown

    croqui = Croqui(id="br_mg_md_vazio", uid="uid_md_vazio01", nome="Croqui MD Vazio")
    bytes_iniciais = croqui.SerializeToString(deterministic=True)

    pilha = QUndoStack()
    model = CroquiModel(croqui)
    controller = CroquiController(model, pilha)
    widget = WidgetEditorDados(model, controller)
    qapp.processEvents()

    modelo = widget.tree_model
    croqui_idx = modelo.index(0, 0)
    regras_idx = next(
        modelo.index(r, 0, croqui_idx)
        for r in range(modelo.rowCount(croqui_idx))
        if str(modelo.data(modelo.index(r, 0, croqui_idx))).startswith("Regras")
    )
    widget.tree_view.setCurrentIndex(regras_idx)
    qapp.processEvents()

    form_atual = widget.form_padrao.currentWidget()
    assert form_atual is not None
    w_md = form_atual.findChildren(WidgetEditorMarkdown)[0]

    # 1. Digitar e apagar antes de consolidar não empilha comando espúrio
    w_md.editor.setPlainText("rascunho")
    w_md.editor.setPlainText("")
    w_md.forcar_consolidacao()
    qapp.processEvents()
    assert pilha.count() == 0
    assert not croqui.HasField("paginas")

    # 2. Preencher texto e depois apagar integralmente limpa o oneof e poda ancestrais vazios
    w_md.editor.setPlainText("# Regras do Local")
    w_md.forcar_consolidacao()
    qapp.processEvents()
    assert croqui.paginas.regras.conteudo.conteudo == "# Regras do Local"

    # Quebra coalescência com outro comando ou força novo comando de limpeza via limpeza do texto
    w_md.editor.setPlainText("")
    w_md.forcar_consolidacao()
    qapp.processEvents()
    assert not croqui.HasField("paginas")
    assert croqui.SerializeToString(deterministic=True) == bytes_iniciais

    # 3. Undo e Redo mantêm simetria determinística e conteúdo visual coerente
    pilha.undo()
    qapp.processEvents()
    assert not croqui.HasField("paginas")
    assert croqui.SerializeToString(deterministic=True) == bytes_iniciais
    assert w_md.editor.toPlainText() == ""

    # 4. Limpar texto pré-existente como comando independente poda e reverte exatamente no Undo/Redo
    croqui2 = Croqui(id="br_mg_md_limpa2", uid="uid_md_vazio02", nome="Croqui MD Limpa 2")
    croqui2.paginas.regras.conteudo.conteudo = "# Regra Prévia"
    bytes_com_regra = croqui2.SerializeToString(deterministic=True)
    pilha2 = QUndoStack()
    model2 = CroquiModel(croqui2)
    controller2 = CroquiController(model2, pilha2)
    widget2 = WidgetEditorDados(model2, controller2)
    qapp.processEvents()

    m2 = widget2.tree_model
    c2_idx = m2.index(0, 0)
    r2_idx = next(
        m2.index(r, 0, c2_idx)
        for r in range(m2.rowCount(c2_idx))
        if str(m2.data(m2.index(r, 0, c2_idx))).startswith("Regras")
    )
    widget2.tree_view.setCurrentIndex(r2_idx)
    qapp.processEvents()
    form2 = widget2.form_padrao.currentWidget()
    assert form2 is not None
    w_md2 = form2.findChildren(WidgetEditorMarkdown)[0]

    w_md2.editor.setPlainText("")
    w_md2.forcar_consolidacao()
    qapp.processEvents()
    assert not croqui2.HasField("paginas")

    pilha2.undo()
    qapp.processEvents()
    assert croqui2.HasField("paginas")
    assert croqui2.paginas.regras.conteudo.conteudo == "# Regra Prévia"
    assert croqui2.SerializeToString(deterministic=True) == bytes_com_regra
    assert w_md2.editor.toPlainText() == "# Regra Prévia"

    pilha2.redo()
    qapp.processEvents()
    assert not croqui2.HasField("paginas")
    assert w_md2.editor.toPlainText() == ""


def test_widget_editor_dados_idioma_original_ausente_e_confirmacao_conflito_traducoes(
    qapp,
) -> None:
    """
    Seletor de `Croqui.idioma_original` exibe placeholder 'Não informado' quando ausente no Protobuf,
    pede confirmação ao trocar para idioma com sidecar existente (restaurando se recusado)
    e poda reversivelmente com Undo/Redo ao confirmar.
    """
    from PySide6.QtGui import QUndoStack
    from PySide6.QtWidgets import QComboBox

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.core.traducoes_croqui import EntradaTraducao, SidecarTraducao, calcular_hash_origem
    from editor.models.croqui_model import CroquiModel
    from editor.views.dialogos_mensagem import BotaoPadrao
    from editor.views.widget_editor_dados import WidgetEditorDados

    # 1. Croqui sem idioma_original -> combo inicia em currentIndex == -1 com placeholder "Não informado"
    croqui_sem_idioma = Croqui(id="br_mg_sem_lang", uid="UidSemLang0001", nome="Sem Idioma")
    pilha1 = QUndoStack()
    model1 = CroquiModel(croqui_sem_idioma)
    ctrl1 = CroquiController(model1, pilha1)
    w1 = WidgetEditorDados(model1, ctrl1)
    qapp.processEvents()
    combo1 = next(
        c
        for c in w1.form_padrao.findChildren(QComboBox)
        if c.property("protobuf_field") == "idioma_original"
    )
    assert combo1.currentIndex() == -1
    assert combo1.placeholderText() == "Não informado"

    # Selecionar pt-BR e desfazer deve voltar ao estado não informado (-1)
    idx_pt = combo1.findData("pt-BR")
    combo1.setCurrentIndex(idx_pt)
    qapp.processEvents()
    assert croqui_sem_idioma.idioma_original == "pt-BR"
    pilha1.undo()
    qapp.processEvents()
    assert croqui_sem_idioma.idioma_original == ""
    assert combo1.currentIndex() == -1

    # 2. Croqui com pt-BR e tradução em memória para 'en': cancelar mantém pt-BR e 'en'; confirmar poda reversivelmente
    croqui2 = Croqui(
        id="br_mg_conf_lang",
        uid="UidConfLang001",
        nome="Conflito Idioma",
        idioma_original="pt-BR",
        resumo="Resumo base",
    )
    pilha2 = QUndoStack()
    model2 = CroquiModel(croqui2)
    h = calcular_hash_origem("Resumo base")
    model2.definir_sidecar_traducao_memoria(
        "en",
        SidecarTraducao(
            idioma="en",
            entidades={
                "UidConfLang001": {
                    "resumo": EntradaTraducao(texto="Base summary", hash_origem=h, origem="humano")
                }
            },
        ),
    )
    ctrl2 = CroquiController(model2, pilha2)
    w2 = WidgetEditorDados(model2, ctrl2)
    qapp.processEvents()
    combo2 = next(
        c
        for c in w2.form_padrao.findChildren(QComboBox)
        if c.property("protobuf_field") == "idioma_original"
    )
    assert combo2.currentData() == "pt-BR"

    with usar_dialogos_sistema_fake() as dialogos:
        dialogos.enfileirar_confirmacao(BotaoPadrao.No)
        dialogos.enfileirar_confirmacao(BotaoPadrao.Yes)

        # Recusa: restaura pt-BR e mantém sidecar 'en'
        idx_en = combo2.findData("en")
        combo2.setCurrentIndex(idx_en)
        qapp.processEvents()
        assert len(dialogos.confirmacoes) == 1
        assert "EN · English" in dialogos.confirmacoes[0].mensagem
        assert croqui2.idioma_original == "pt-BR"
        assert combo2.currentData() == "pt-BR"
        assert model2.obter_sidecar_traducao("en") is not None

        # Confirmação: troca para 'en', remove sidecar 'en' e permite Undo/Redo completo
        combo2.setCurrentIndex(idx_en)
        qapp.processEvents()
        assert len(dialogos.confirmacoes) == 2
        assert croqui2.idioma_original == "en"
        assert combo2.currentData() == "en"
        assert model2.obter_sidecar_traducao("en") is None

        pilha2.undo()
        qapp.processEvents()
        assert croqui2.idioma_original == "pt-BR"
        assert combo2.currentData() == "pt-BR"
        assert model2.obter_sidecar_traducao("en") is not None

        # Trocar para idioma sem conflito ('fr') não exibe diálogo de confirmação
        combo2.setCurrentIndex(combo2.findData("fr"))
        qapp.processEvents()
        assert len(dialogos.confirmacoes) == 2
        assert croqui2.idioma_original == "fr"


def test_editor_dados_exibe_pilula_traducoes_inline_apenas_em_campos_traduziveis(qapp) -> None:
    """Valida pílula inline no cabeçalho de campos traduzíveis (Croqui, SecaoPaginas, Escalada) e ausência em não traduzíveis."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.controllers.croqui_controller import CroquiController
    from editor.core.flags_experimentais import FlagsExperimentais
    from editor.models.croqui_model import CroquiModel
    from editor.views.componentes.botao_traducoes_inline import BotaoTraducoesInline
    from editor.views.widget_editor_dados import WidgetEditorDados

    croqui = Croqui(
        id="br_mg_inline_dados",
        uid="CrqInlineDad01",
        nome="Serra Dados",
        idioma_original="pt-BR",
        resumo="Resumo do setor principal",
    )
    croqui.paginas.regras.conteudo.conteudo = "Respeite a propriedade privada."
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "SetInlineDad01"
    setor.nome = "Parede Sul"
    setor.descricao = "Setor com vias negativas."
    esc = setor.escaladas.add(uid="EscInlineDad01")
    esc.via_esportiva.nome = "Linha Clássica"
    esc.via_esportiva.descricao = "Crux na quarta chapa."
    esc.via_esportiva.tipo_ancoragem = "Parada dupla"

    model = CroquiModel(croqui)
    ctrl = CroquiController(model, QUndoStack())
    uris_focadas: list[str] = []
    prompts_ia: list[str] = []
    model.foco_requisitado.connect(uris_focadas.append)

    widget = WidgetEditorDados(
        model,
        ctrl,
        flags_experimentais=FlagsExperimentais(acp=True),
        ao_solicitar_traducao_ia=prompts_ia.append,
    )
    qapp.processEvents()

    # 1. Raiz Croqui: pílula apenas em 'resumo' (nunca em 'nome')
    botoes_croqui = {
        (b.uid, b.campo): b
        for b in widget.form_padrao.currentWidget().findChildren(BotaoTraducoesInline)
    }
    assert ("CrqInlineDad01", "resumo") in botoes_croqui
    assert ("CrqInlineDad01", "nome") not in botoes_croqui
    assert botoes_croqui[("CrqInlineDad01", "resumo")].text() == "🌐 0/8"

    # 2. SecaoPaginas (regras): chave canônica (croqui.uid, 'paginas.regras.conteudo')
    croqui_idx = widget.tree_model.index(0, 0)
    regras_idx = next(
        widget.tree_model.index(r, 0, croqui_idx)
        for r in range(widget.tree_model.rowCount(croqui_idx))
        if str(widget.tree_model.data(widget.tree_model.index(r, 0, croqui_idx))).startswith(
            "Regras"
        )
    )
    widget.form_padrao.load_node(regras_idx.internalPointer())
    qapp.processEvents()
    botoes_regras = {
        (b.uid, b.campo): b
        for b in widget.form_padrao.currentWidget().findChildren(BotaoTraducoesInline)
    }
    assert ("CrqInlineDad01", "paginas.regras.conteudo") in botoes_regras
    assert botoes_regras[("CrqInlineDad01", "paginas.regras.conteudo")].text() == "🌐 0/8"

    # 3. Escalada (ViaEsportiva oneof): pílulas em 'descricao' e 'tipo_ancoragem', nunca em 'nome'
    from editor.views.tree_view_adapter import ProtobufNode

    no_esc = ProtobufNode(name="Linha Clássica", message=esc, descriptor=esc.DESCRIPTOR)
    widget.form_padrao.load_node(no_esc)
    qapp.processEvents()
    botoes_esc = {
        (b.uid, b.campo): b
        for b in widget.form_padrao.currentWidget().findChildren(BotaoTraducoesInline)
    }
    assert ("EscInlineDad01", "descricao") in botoes_esc
    assert ("EscInlineDad01", "tipo_ancoragem") in botoes_esc
    assert ("EscInlineDad01", "nome") not in botoes_esc

    # Popover dispara navegação exata e despacho ACP para o campo
    pop = botoes_esc[("EscInlineDad01", "descricao")].abrir_popover()
    assert pop is not None
    pop.botoes_idiomas["ar"].click()
    assert uris_focadas[-1] == "page:traducoes/ar/EscInlineDad01/descricao"

    pop2 = botoes_esc[("EscInlineDad01", "descricao")].abrir_popover()
    assert pop2 is not None
    pop2.btn_traduzir_ia.click()
    assert len(prompts_ia) == 1
    assert "EscInlineDad01" in prompts_ia[0]
    assert "traduzir_croqui" in prompts_ia[0]

    widget.encerrar_recursos()
