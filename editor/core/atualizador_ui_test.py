# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget

from editor.core.atualizador_ui import AtualizadorUI


def test_salvar_e_restaurar_foco(qtbot):
    # qtbot é passado automaticamente pelo pytest-qt
    parent = QWidget()
    qtbot.addWidget(parent)

    layout = QVBoxLayout(parent)

    edit = QLineEdit(parent)
    edit.setText("Hello World")
    edit.setProperty("protobuf_field", "nome")
    edit.setProperty("protobuf_msg_id", 12345)
    layout.addWidget(edit)

    parent.show()
    edit.setFocus()
    edit.setCursorPosition(5)

    app = QApplication.instance()
    app.processEvents()

    atualizador = AtualizadorUI()
    atualizador.salvar_estado_foco(parent)

    assert atualizador.campo_focado == "nome"
    assert atualizador.msg_id_focada == 12345
    assert atualizador.posicao_cursor == 5

    # Remove do layout e define parent como None imediatamente
    layout.removeWidget(edit)
    edit.setParent(None)
    edit.deleteLater()
    app.processEvents()

    # Cria o novo widget na UI reconstruída
    edit_novo = QLineEdit(parent)
    edit_novo.setText("Hello Python")
    edit_novo.setProperty("protobuf_field", "nome")
    edit_novo.setProperty("protobuf_msg_id", 12345)
    layout.addWidget(edit_novo)

    # Garante que o novo widget está visível para poder receber foco
    edit_novo.show()
    edit_novo.clearFocus()
    app.processEvents()

    atualizador.restaurar_estado_foco(parent)
    app.processEvents()

    # Verifica que o edit_novo agora é o widget focado da janela
    assert parent.focusWidget() == edit_novo
    assert edit_novo.cursorPosition() == 5


def test_salvar_e_restaurar_foco_text_edit_outros_widgets_e_sem_correspondencia(qtbot) -> None:
    """Cobre QTextEdit, widget sem cursor (QPushButton), ausência de foco e alvo ausente."""
    from PySide6.QtWidgets import QPushButton, QTextEdit

    raiz = QWidget()
    qtbot.addWidget(raiz)
    layout_raiz = QVBoxLayout(raiz)

    parent = QWidget(raiz)
    layout = QVBoxLayout(parent)
    layout_raiz.addWidget(parent)

    text_edit = QTextEdit(parent)
    text_edit.setPlainText("Linha 1\nLinha 2")
    text_edit.setProperty("protobuf_field", "descricao")
    text_edit.setProperty("protobuf_msg_id", 777)
    layout.addWidget(text_edit)

    botao = QPushButton("Ação", parent)
    botao.setProperty("protobuf_field", "acao")
    botao.setProperty("protobuf_msg_id", 888)
    layout.addWidget(botao)

    fora = QLineEdit(raiz)
    layout_raiz.addWidget(fora)

    raiz.show()
    app = QApplication.instance()
    assert app is not None

    # 1. QTextEdit com cursor posicionado
    text_edit.setFocus()
    cursor = text_edit.textCursor()
    cursor.setPosition(6)
    text_edit.setTextCursor(cursor)
    app.processEvents()

    atualizador = AtualizadorUI()
    atualizador.salvar_estado_foco(parent)
    assert atualizador.campo_focado == "descricao"
    assert atualizador.msg_id_focada == 777
    assert atualizador.posicao_cursor == 6

    layout.removeWidget(text_edit)
    text_edit.setParent(None)
    text_edit.deleteLater()
    app.processEvents()

    # Recria QTextEdit com texto menor para validar clamp do cursor
    text_edit_novo = QTextEdit(parent)
    text_edit_novo.setPlainText("Curto")
    text_edit_novo.setProperty("protobuf_field", "descricao")
    text_edit_novo.setProperty("protobuf_msg_id", 777)
    layout.addWidget(text_edit_novo)
    text_edit_novo.show()
    text_edit_novo.clearFocus()
    app.processEvents()

    atualizador.restaurar_estado_foco(parent)
    app.processEvents()
    assert raiz.focusWidget() == text_edit_novo
    assert text_edit_novo.textCursor().position() == 5

    # 2. Widget genérico (QPushButton): salva foco sem posição de cursor e restaura sem mover cursor
    botao.setFocus()
    app.processEvents()
    atualizador.salvar_estado_foco(parent)
    assert atualizador.campo_focado == "acao"
    assert atualizador.posicao_cursor is None
    botao.clearFocus()
    atualizador.restaurar_estado_foco(parent)
    assert raiz.focusWidget() == botao

    # 3. Alvo salvo não existe no formulário -> percorre todos os filhos e encerra sem erro
    atualizador.campo_focado = "inexistente"
    atualizador.msg_id_focada = 99999
    atualizador.restaurar_estado_foco(parent)

    # 4. Widget focado fora do formulário (irmão em `raiz`) -> limpa estado salvo e restaurar retorna imediatamente
    fora.setFocus()
    app.processEvents()
    atualizador.salvar_estado_foco(parent)
    assert atualizador.campo_focado is None
    assert atualizador.msg_id_focada is None
    assert atualizador.posicao_cursor is None
    atualizador.restaurar_estado_foco(parent)

    # 5. Sem foco global (widget oculto sem foco global na aplicação) -> exercita fallback de foco da janela
    janela_oculta = QWidget()
    qtbot.addWidget(janela_oculta)
    campo_oculto = QLineEdit(janela_oculta)
    campo_oculto.setProperty("protobuf_field", "oculto")
    campo_oculto.setProperty("protobuf_msg_id", 321)
    campo_oculto.setFocus()
    raiz.hide()
    app.processEvents()
    atualizador.salvar_estado_foco(janela_oculta)
    assert atualizador.campo_focado == "oculto"
    assert atualizador.msg_id_focada == 321

    # 6. Posicao_cursor None mas widget encontrado é um QPushButton -> branch `elif isinstance(widget, QTextEdit)` falsa
    atualizador.campo_focado = "acao"
    atualizador.msg_id_focada = 888
    atualizador.posicao_cursor = 2
    atualizador.restaurar_estado_foco(parent)
