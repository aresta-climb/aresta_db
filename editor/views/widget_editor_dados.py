from collections.abc import Callable

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors
from pathlib import Path
from typing import Any, cast

import shiboken6
from google.protobuf.descriptor import FieldDescriptor
from google.protobuf.message_factory import GetMessageClass
from PySide6.QtCore import (
    QByteArray,
    QEvent,
    QItemSelectionModel,
    QMimeData,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QPoint,
    Qt,
    QTimer,
    QUrl,
)
from PySide6.QtGui import (
    QDrag,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QImage,
    QKeySequence,
    QPainter,
    QPixmap,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTextBrowser,
    QTextEdit,
    QToolButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from aresta_api.proto.generated import croqui_pb2
from editor.core.flags_experimentais import FlagsExperimentais
from editor.core.traducoes_croqui import ChaveCampoTraduzivel, resolver_chave_traducao_campo
from editor.views.componentes.alca_arraste_item import AlcaArrasteItem
from editor.views.componentes.botao_traducoes_inline import BotaoTraducoesInline
from editor.views.componentes.widget_card_mapa import WidgetCardMapa
from editor.views.dialogos.dialogo_inserir_botao_markdown import DialogoInserirBotaoMarkdown
from editor.views.dialogos.dialogo_inserir_imagem_markdown import DialogoInserirImagemMarkdown
from editor.views.estilo import Icones
from editor.views.protobuf_widget_factory import ComboBoxSemScroll, ProtobufWidgetFactory
from editor.views.tree_view_adapter import ProtobufTreeViewAdapter
from editor.views.widget_campo_coordenada_e7 import WidgetCampoCoordenadaE7
from editor.views.widget_campo_imagem import WidgetCampoImagem
from editor.views.widget_campo_nome_arquivo import WidgetCampoNomeArquivo
from editor.views.widget_mensagem_coordenada import WidgetMensagemCoordenada
from scripts.gerenciar_uids_lib import gerar_uid

from ..core.atualizador_ui import AtualizadorUI


def _obter_rotulo_singular(rotulo: str) -> str:
    """Extrai o singular em português para títulos plurais em botões de ação."""
    if rotulo.endswith("ões"):
        return rotulo[:-3] + "ão"
    if rotulo.endswith("res") or rotulo.endswith("ses") or rotulo.endswith("zes"):
        return rotulo[:-2]
    if rotulo.endswith("s") and len(rotulo) > 2:
        return rotulo[:-1]
    return rotulo


class GlobalUndoRedoFilter(QObject):
    def eventFilter(self, obj: Any, event: Any) -> bool:
        if event.type() == QEvent.Type.ShortcutOverride:
            # Check for Undo
            if event.matches(QKeySequence.StandardKey.Undo):
                if True:
                    # Triggers the main window undo action
                    win = obj.window()
                    for act in win.actions():
                        if act.shortcutContext() == Qt.ShortcutContext.ApplicationShortcut and (
                            act.text() == "Desfazer" or act.text() == "Undo"
                        ):
                            act.trigger()
                            return True
            # Check for Redo
            elif event.matches(QKeySequence.StandardKey.Redo):
                if True:
                    # Triggers the main window redo action
                    win = obj.window()
                    for act in win.actions():
                        if act.shortcutContext() == Qt.ShortcutContext.ApplicationShortcut and (
                            act.text() == "Refazer" or act.text() == "Redo"
                        ):
                            act.trigger()
                            return True
        return super().eventFilter(obj, event)


def _garantir_filtro_undo_redo(widget: QWidget) -> None:
    """Instala o GlobalUndoRedoFilter no widget de forma idempotente (no máximo uma vez)."""
    if not widget.property("_undo_filter_instalado"):
        widget.installEventFilter(GlobalUndoRedoFilter(widget))
        widget.setProperty("_undo_filter_instalado", True)


class FiltroSessaoFoco(QObject):
    """
    Filtro de eventos que incrementa o session_id do widget a cada FocusIn,
    delimitando mesclagens contínuas de digitação (mergeWith) estritamente
    à sessão de foco ininterrupto.
    """

    _contador_global: int = 1

    def eventFilter(self, obj: Any, event: Any) -> bool:
        if event.type() == QEvent.Type.FocusIn:
            FiltroSessaoFoco._contador_global += 1
            obj.setProperty("_session_id", FiltroSessaoFoco._contador_global)
        return super().eventFilter(obj, event)


def _garantir_filtro_sessao_foco(widget: QWidget) -> None:
    """Instala o FiltroSessaoFoco no widget e inicializa o _session_id se necessário."""
    if not widget.property("_sessao_foco_instalada"):
        widget.installEventFilter(FiltroSessaoFoco(widget))
        widget.setProperty("_sessao_foco_instalada", True)
        if widget.property("_session_id") is None:
            FiltroSessaoFoco._contador_global += 1
            widget.setProperty("_session_id", FiltroSessaoFoco._contador_global)


def get_node_path(node: Any) -> str:
    path = []
    curr = node
    while curr:
        if curr.eh_no_adicao:
            path.append("+adicao")
        elif curr.is_expando:
            nome_campo = curr.descriptor.name if curr.descriptor else curr.name
            path.append(f"expando:{nome_campo}")
        elif curr.index_in_repeated is not None:
            path.append(f"item:{curr.index_in_repeated}")
        else:
            path.append(f"node:{curr.name}")
        curr = curr.parent_node
    return "/".join(reversed(path))


def _get_id(obj: Any) -> Any:
    return obj.obter_id_nativo() if hasattr(obj, "obter_id_nativo") else id(obj)


def _resolver_caminho_no_modelo(model: Any, msg: Any) -> str:
    """Resolve o caminho canônico (ancorado por UID quando disponível) de `msg` na árvore do modelo."""
    if model is None or msg is None or not hasattr(model, "obter_croqui_readonly"):
        return ""
    from editor.commands.comandos_protobuf import resolver_alvo_mensagem

    root = model.obter_croqui_readonly()
    if root is None:
        return ""
    indice_uids = getattr(model, "indice_uids", None)
    return resolver_alvo_mensagem(root, msg, indice_uids)


def _navegar_alvo_no_modelo(model: Any, caminho: str) -> Any:
    """Resolve a instância viva de mensagem na árvore do modelo a partir do caminho canônico."""
    if not caminho or model is None or not hasattr(model, "obter_croqui_readonly"):
        return None
    from editor.commands.comandos_protobuf import navegar_para_alvo

    root = model.obter_croqui_readonly()
    if root is None:
        return None
    indice_uids = getattr(model, "indice_uids", None)
    return navegar_para_alvo(root, caminho, indice_uids)


class AutoScalingTextBrowser(QTextBrowser):
    def __init__(self, parent: QWidget | None = None, model: Any | None = None) -> None:
        super().__init__(parent)
        self.model = model

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        self.scale_images()

    def setMarkdown(self, markdown: str) -> None:
        super().setMarkdown(markdown)
        self.scale_images()

    def scale_images(self) -> None:
        doc = self.document()
        v_w = self.viewport().width()
        viewport_width = (v_w - 24) if v_w > 24 else 800

        block = doc.begin()
        while block.isValid():
            char_it = block.begin()
            while not char_it.atEnd():
                fragment = char_it.fragment()
                if fragment.isValid():
                    fmt = fragment.charFormat()
                    if fmt.isImageFormat():
                        img_fmt = fmt.toImageFormat()
                        name = img_fmt.name()

                        res = doc.resource(QTextDocument.ResourceType.ImageResource, QUrl(name))
                        if res is None and doc.baseUrl().isValid():
                            res = doc.resource(
                                QTextDocument.ResourceType.ImageResource,
                                doc.baseUrl().resolved(QUrl(name)),
                            )

                        original_size = None
                        if isinstance(res, (QImage, QPixmap)):
                            original_size = res.size()
                        elif hasattr(res, "size") and callable(res.size):
                            sz = res.size()
                            if (
                                hasattr(sz, "width")
                                and hasattr(sz, "height")
                                and callable(sz.width)
                            ):
                                original_size = sz

                        if original_size is None:
                            # 1. Tenta obter do buffer de memória RAM do model
                            if self.model and hasattr(self.model, "obter_bytes_imagem"):
                                bytes_img = self.model.obter_bytes_imagem(name)
                                if bytes_img:
                                    img = QImage()
                                    if img.loadFromData(bytes_img) and not img.isNull():
                                        original_size = img.size()
                                        doc.addResource(
                                            QTextDocument.ResourceType.ImageResource,
                                            QUrl(name),
                                            img,
                                        )
                                        if doc.baseUrl().isValid():
                                            doc.addResource(
                                                QTextDocument.ResourceType.ImageResource,
                                                doc.baseUrl().resolved(QUrl(name)),
                                                img,
                                            )

                            # 2. Tenta obter do arquivo local no disco
                            if original_size is None:
                                url = doc.baseUrl().resolved(QUrl(name))
                                caminho_local = url.toLocalFile()
                                if caminho_local:
                                    img = QImage(caminho_local)
                                    if not img.isNull():
                                        original_size = img.size()
                                        doc.addResource(
                                            QTextDocument.ResourceType.ImageResource,
                                            QUrl(name),
                                            img,
                                        )
                                        if doc.baseUrl().isValid():
                                            doc.addResource(
                                                QTextDocument.ResourceType.ImageResource, url, img
                                            )

                        if (
                            original_size is not None
                            and hasattr(original_size, "width")
                            and hasattr(original_size, "height")
                            and callable(original_size.width)
                        ):
                            orig_w = original_size.width()
                            orig_h = original_size.height()

                            if orig_w > 0 and orig_h > 0:
                                if orig_w > viewport_width:
                                    new_w = viewport_width
                                    new_h = int(orig_h * (viewport_width / orig_w))
                                else:
                                    new_w = orig_w
                                    new_h = orig_h

                                if img_fmt.width() != new_w or img_fmt.height() != new_h:
                                    img_fmt.setWidth(new_w)
                                    img_fmt.setHeight(new_h)

                                    cursor = QTextCursor(doc)
                                    cursor.setPosition(fragment.position())
                                    cursor.movePosition(
                                        QTextCursor.MoveOperation.Right,
                                        QTextCursor.MoveMode.KeepAnchor,
                                        fragment.length(),
                                    )
                                    cursor.setCharFormat(img_fmt)

                char_it += 1
            block = block.next()


class EditorTextoMarkdown(QTextEdit):
    def __init__(self, widget_markdown: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.widget_markdown = widget_markdown
        self._completer = None

    def set_completer(self, completer: Any) -> None:
        if self._completer:
            try:
                self._completer.activated.disconnect(self._insert_completion)
            except Exception as exc:
                from editor.core.registro_log import obter_logger

                obter_logger("views.editor_dados").warning(
                    "Falha ao desconectar completer Markdown: %s",
                    exc,
                )
        self._completer = completer
        if self._completer:
            self._completer.setWidget(self)
            self._completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
            self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            self._completer.activated.connect(self._insert_completion)

    def completer(self) -> Any:
        return self._completer

    def _esta_dentro_de_imagem_markdown(self) -> bool:
        """
        Verifica se o cursor está posicionado dentro dos parênteses de uma tag de imagem Markdown ![]().
        """
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock, QTextCursor.MoveMode.KeepAnchor)
        bloco = cursor.selectedText()
        import re

        return bool(re.search(r"(?<!\\)!\[[^\]]*\]\([^)]*$", bloco))

    def _obter_token_sob_cursor(self) -> tuple[str, str]:
        """
        Retorna (token_completo, prefixo_busca) apenas se o cursor estiver dentro
        dos parênteses de uma tag de imagem Markdown ![](). Caso contrário, retorna ("", "").
        Ex: '![alt](imagens/set' -> ('imagens/set', 'set')
            '![alt](set' -> ('set', 'set')
            'Texto normal set' -> ('', '')
        """
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock, QTextCursor.MoveMode.KeepAnchor)
        bloco = cursor.selectedText()

        import re

        match_imagem = re.search(r"(?<!\\)!\[[^\]]*\]\(([^)]*)$", bloco)
        if not match_imagem:
            return "", ""

        conteudo_parenteses = match_imagem.group(1)
        match_token = re.search(r"([a-zA-Z0-9_\-\./]+)$", conteudo_parenteses)
        if not match_token:
            return "", ""

        token = match_token.group(1)
        if token.startswith("imagens/"):
            busca = token[len("imagens/") :]
        else:
            busca = token
        return token, busca

    def _insert_completion(self, completion: str) -> None:
        if not self._completer:
            return
        cursor = self.textCursor()
        token, _ = self._obter_token_sob_cursor()

        if token.startswith("imagens/") and not completion.startswith("imagens/"):
            texto_a_inserir = f"imagens/{completion}"
        else:
            texto_a_inserir = completion

        if len(token) > 0:
            cursor.movePosition(
                QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor, len(token)
            )
        cursor.insertText(texto_a_inserir)
        self.setTextCursor(cursor)

    def insertFromMimeData(self, source: QMimeData) -> None:
        if source.hasImage():
            img_data = source.imageData()
            if isinstance(img_data, QImage) and not img_data.isNull():
                self.widget_markdown.abrir_dialogo_inserir_imagem(imagem_inicial=img_data)
                return
        if source.hasUrls():
            urls = source.urls()
            if urls and urls[0].isLocalFile():
                caminho = Path(urls[0].toLocalFile())
                ext = caminho.suffix.lower()
                if ext in [".png", ".jpg", ".jpeg", ".webp", ".bmp"]:
                    self.widget_markdown._processar_drop_ou_paste_arquivo(caminho)
                    return
        super().insertFromMimeData(source)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if urls and urls[0].isLocalFile():
                ext = Path(urls[0].toLocalFile()).suffix.lower()
                if ext in [".png", ".jpg", ".jpeg", ".webp", ".bmp"]:
                    event.acceptProposedAction()
                    return
        elif event.mimeData().hasImage():
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event: QDropEvent) -> None:
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if urls and urls[0].isLocalFile():
                caminho = Path(urls[0].toLocalFile())
                ext = caminho.suffix.lower()
                if ext in [".png", ".jpg", ".jpeg", ".webp", ".bmp"]:
                    self.widget_markdown._processar_drop_ou_paste_arquivo(caminho)
                    event.acceptProposedAction()
                    return
        elif event.mimeData().hasImage():
            img_data = event.mimeData().imageData()
            if isinstance(img_data, QImage) and not img_data.isNull():
                self.widget_markdown.abrir_dialogo_inserir_imagem(imagem_inicial=img_data)
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    def focusOutEvent(self, event: Any) -> None:
        if hasattr(self, "widget_markdown") and self.widget_markdown:
            self.widget_markdown.forcar_consolidacao()
        super().focusOutEvent(event)

    def keyPressEvent(self, event: Any) -> None:
        if self._completer and self._completer.popup().isVisible():
            if event.key() in (
                Qt.Key.Key_Enter,
                Qt.Key.Key_Return,
                Qt.Key.Key_Escape,
                Qt.Key.Key_Tab,
                Qt.Key.Key_Backtab,
            ):
                event.ignore()
                return

        # Atalho de teclado explícito para autocompletar: Ctrl+Space ou Ctrl+E
        is_shortcut = (event.modifiers() & Qt.KeyboardModifier.ControlModifier) and (
            event.key() in (Qt.Key.Key_Space, Qt.Key.Key_E)
        )

        if not is_shortcut:
            super().keyPressEvent(event)

        if not self._completer:
            return

        if is_shortcut:
            if not self._esta_dentro_de_imagem_markdown():
                return
            token, busca = self._obter_token_sob_cursor()
            self._completer.setCompletionPrefix(busca)
            popup = self._completer.popup()
            cr = self.cursorRect()
            cr.setWidth(
                max(
                    220,
                    popup.sizeHintForColumn(0) + popup.verticalScrollBar().sizeHint().width() + 30,
                )
            )
            self._completer.complete(cr)
            return

        if event.key() in (Qt.Key.Key_Shift, Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Meta):
            return

        token, busca = self._obter_token_sob_cursor()
        if len(busca) >= 1 or token.endswith("/"):
            self._completer.setCompletionPrefix(busca)
            popup = self._completer.popup()
            if popup.model().rowCount() > 0:
                cr = self.cursorRect()
                cr.setWidth(
                    max(
                        220,
                        popup.sizeHintForColumn(0)
                        + popup.verticalScrollBar().sizeHint().width()
                        + 30,
                    )
                )
                self._completer.complete(cr)
            else:
                self._completer.popup().hide()
        else:
            self._completer.popup().hide()


class WidgetEditorMarkdown(QWidget):
    def __init__(
        self,
        msg: Any,
        field: Any,
        formulario: Any,
        parent: QWidget | None = None,
        msg_pai: Any | None = None,
        campo_pai: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.msg = msg
        self.msg_pai = msg_pai
        self.campo_pai = campo_pai
        self.field = field
        self.model = formulario.model
        self.controller = formulario.controller
        self.formulario = formulario

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self.editor = EditorTextoMarkdown(self)
        self.editor.setUndoRedoEnabled(False)
        self.editor.setPlaceholderText("Escreva seu Markdown aqui...")
        self.editor.setStyleSheet("""
            QTextEdit {
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 10pt;
                border: 1px solid #ccc;
                border-radius: 4px;
                background-color: #fafafa;
                color: #333;
                padding: 8px;
            }
            QTextEdit:focus {
                border: 1px solid #2b579a;
            }
        """)

        self.preview = AutoScalingTextBrowser(model=self.model)
        self.preview.setPlaceholderText("A pré-visualização aparecerá aqui...")
        self.preview.setStyleSheet("""
            QTextBrowser {
                font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
                font-size: 10.5pt;
                border: 1px solid #ccc;
                border-radius: 4px;
                background-color: #ffffff;
                color: #222;
                padding: 12px;
            }
        """)

        left_layout = QVBoxLayout()
        left_layout.setContentsMargins(0, 0, 0, 0)

        header_layout = QHBoxLayout()
        left_label = QLabel("Edição (Markdown Raw)")
        left_label.setStyleSheet("color: #666; font-size: 8.5pt; font-weight: bold;")

        self.btn_inserir_botao = QPushButton("🔘 Inserir Botão")
        self.btn_inserir_botao.setStyleSheet("""
            QPushButton {
                font-size: 8.5pt;
                padding: 3px 8px;
                border: 1px solid #ccc;
                border-radius: 3px;
                background-color: #f5f5f5;
                color: #333;
            }
            QPushButton:hover {
                background-color: #e5e5e5;
                border-color: #999;
            }
        """)
        self.btn_inserir_botao.clicked.connect(lambda: self.abrir_dialogo_inserir_botao())

        self.btn_inserir_imagem = QPushButton("🖼️ Inserir Imagem")
        self.btn_inserir_imagem.setStyleSheet("""
            QPushButton {
                font-size: 8.5pt;
                padding: 3px 8px;
                border: 1px solid #ccc;
                border-radius: 3px;
                background-color: #f5f5f5;
                color: #333;
            }
            QPushButton:hover {
                background-color: #e5e5e5;
                border-color: #999;
            }
        """)
        self.btn_inserir_imagem.clicked.connect(lambda: self.abrir_dialogo_inserir_imagem())
        self.btn_small = QPushButton("🔤 Small")
        self.btn_small.setToolTip(
            "Envolver seleção em <small>...</small> ou inserir tag de texto reduzido"
        )
        self.btn_small.setStyleSheet("""
            QPushButton {
                font-size: 8.5pt;
                padding: 3px 8px;
                border: 1px solid #ccc;
                border-radius: 3px;
                background-color: #f5f5f5;
                color: #333;
            }
            QPushButton:hover {
                background-color: #e5e5e5;
                border-color: #999;
            }
        """)
        self.btn_small.clicked.connect(lambda: self.aplicar_tag_small())

        header_layout.addWidget(left_label)
        header_layout.addStretch()
        header_layout.addWidget(self.btn_small)
        header_layout.addWidget(self.btn_inserir_botao)
        header_layout.addWidget(self.btn_inserir_imagem)

        left_layout.addLayout(header_layout)
        left_layout.addWidget(self.editor)

        right_layout = QVBoxLayout()
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_label = QLabel("Pré-visualização (Renderizado)")
        right_label.setStyleSheet("color: #666; font-size: 8.5pt; font-weight: bold;")
        right_layout.addWidget(right_label)
        right_layout.addWidget(self.preview)

        layout.addLayout(left_layout, 1)
        layout.addLayout(right_layout, 1)

        self.setMinimumHeight(400)

        # Resolve caminho do banco de dados a partir do model ou da hierarquia de pais
        caminho_db = None
        if hasattr(self.model, "_caminho_db_atual") and self.model._caminho_db_atual:
            caminho_db = self.model._caminho_db_atual
        elif hasattr(self.model, "obter_caminho_db") and callable(self.model.obter_caminho_db):
            caminho_db = self.model.obter_caminho_db()
        else:
            curr: QObject | None = parent
            while curr:
                if hasattr(curr, "caminho_croqui") and curr.caminho_croqui:
                    caminho_db = curr.caminho_croqui / "database"
                    break
                curr = curr.parent() if hasattr(curr, "parent") and callable(curr.parent) else None

        self.caminho_db = caminho_db
        if caminho_db:
            caminho_str = str(caminho_db).replace("\\", "/")
            if not caminho_str.endswith("/"):
                caminho_str += "/"
            base_url = QUrl.fromLocalFile(caminho_str)
            self.preview.document().setBaseUrl(base_url)
            self._configurar_autocompletar()

        # Set initial content
        initial_val = getattr(self.msg, self.field.name)
        self.editor.setPlainText(initial_val)

        # Renderiza o conteúdo inicial na pré-visualização
        self.preview.setMarkdown(initial_val or "")

        # Temporizador de coalescência para digitação fluida e desacoplada
        from editor.core.temporizador_coalescencia import TemporizadorCoalescencia

        self.temporizador: TemporizadorCoalescencia = TemporizadorCoalescencia(
            atraso_padrao_ms=250, parent=self
        )

        # Connect change signals
        from editor.views.widget_editor_dados import _get_id

        self._caminho_alvo: str = _resolver_caminho_no_modelo(self.model, self.msg)
        self.editor.setProperty("protobuf_field", self.field.name)
        self.editor.setProperty("protobuf_msg_id", _get_id(self.msg))
        self.editor.textChanged.connect(self._on_text_changed)
        if self.model and hasattr(self.model, "dado_alterado"):
            self.model.dado_alterado.connect(self._ao_dado_alterado_model)

    def _resolver_msg_atual(self) -> Any:
        """
        Revincula a submensagem viva na árvore ativa do modelo caso ela ou algum ancestral
        tenha sido podado via ClearField no Undo. Retorna None se o alvo foi removido do croqui.
        """
        from editor.views.widget_editor_dados import _get_id

        if self._caminho_alvo:
            nova_msg = _navegar_alvo_no_modelo(self.model, self._caminho_alvo)
            if nova_msg is None:
                return None
            if _get_id(nova_msg) != _get_id(self.msg):
                self.msg = nova_msg
                self.editor.setProperty("protobuf_msg_id", _get_id(self.msg))
            return self.msg
        if self.msg_pai is not None and self.campo_pai:
            nova_msg = getattr(self.msg_pai, self.campo_pai)
            if _get_id(nova_msg) != _get_id(self.msg):
                self.msg = nova_msg
                self.editor.setProperty("protobuf_msg_id", _get_id(self.msg))
        return self.msg

    def _ao_dado_alterado_model(self, msg: Any, campo_nome: str, *args: Any) -> None:
        from editor.views.widget_editor_dados import _get_id

        eh_poda_ancestral = (
            bool(self._caminho_alvo)
            and campo_nome in ("paginas", "regras", "explorar", "comunidade", self.campo_pai)
        ) or (
            self.msg_pai is not None
            and _get_id(msg) == _get_id(self.msg_pai)
            and campo_nome == self.campo_pai
        )
        msg_atual = self._resolver_msg_atual()
        if msg_atual is None:
            return
        if eh_poda_ancestral:
            try:
                has_field = msg_atual.HasField(self.field.name)
            except ValueError:
                has_field = bool(getattr(msg_atual, self.field.name, None))
            novo_valor = getattr(msg_atual, self.field.name) if has_field else ""
            self.set_conteudo(novo_valor)
            return

        if _get_id(msg) == _get_id(msg_atual) and campo_nome == self.field.name:
            has_field = False
            try:
                has_field = msg.HasField(campo_nome)
            except ValueError:
                has_field = bool(getattr(msg, campo_nome, None))
            novo_valor = getattr(msg, campo_nome) if has_field else ""
            self.set_conteudo(novo_valor)

    def _configurar_autocompletar(self) -> None:
        extensoes = {".webp", ".png", ".jpg", ".jpeg", ".bmp"}
        arquivos = set()
        if self.caminho_db:
            pasta_imagens = Path(self.caminho_db) / "imagens"
            if pasta_imagens.exists():
                for f in pasta_imagens.iterdir():
                    if f.is_file() and f.suffix.lower() in extensoes:
                        arquivos.add(f.name)
        if self.model and hasattr(self.model, "obter_imagens_em_memoria"):
            for caminho_rel in self.model.obter_imagens_em_memoria().keys():
                if caminho_rel.startswith("imagens/"):
                    nome = caminho_rel.split("/", 1)[1]
                    if any(nome.lower().endswith(ext) for ext in extensoes):
                        arquivos.add(nome)
        if arquivos:
            completer = QCompleter(sorted(arquivos), self)
            completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
            completer.setFilterMode(Qt.MatchFlag.MatchContains)
            completer.setWrapAround(False)
            self.editor.set_completer(completer)

    def _processar_drop_ou_paste_arquivo(self, caminho_arquivo: Path) -> None:
        self.abrir_dialogo_inserir_imagem(imagem_inicial=str(caminho_arquivo))

    def abrir_dialogo_inserir_imagem(self, imagem_inicial: str | None = None) -> None:
        caminho = self.caminho_db or Path()
        imagens_ram_antes: set[str] = (
            set(self.model.obter_imagens_em_memoria().keys())
            if self.model and hasattr(self.model, "obter_imagens_em_memoria")
            else set()
        )
        dialogo = DialogoInserirImagemMarkdown(
            caminho_db=caminho, model=self.model, imagem_inicial=imagem_inicial, parent=self
        )
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            tag = dialogo.obter_tag_markdown()
            if tag:
                texto_antigo = self.editor.toPlainText()
                cursor = self.editor.textCursor()
                cursor.insertText(tag)
                self.editor.setTextCursor(cursor)
                texto_novo = self.editor.toPlainText()

                nome_imagem = (
                    dialogo.obter_nome_imagem() if hasattr(dialogo, "obter_nome_imagem") else None
                )
                bytes_imagem = (
                    dialogo.obter_bytes_imagem_processada()
                    if hasattr(dialogo, "obter_bytes_imagem_processada")
                    else None
                )
                caminho_relativo = f"imagens/{nome_imagem}" if nome_imagem else None

                if hasattr(self, "temporizador"):
                    self.temporizador.descartar()

                if self.controller and hasattr(self.controller, "inserir_imagem_markdown"):
                    msg_atual = self._resolver_msg_atual()
                    if msg_atual is None:
                        return
                    if (
                        caminho_relativo
                        and bytes_imagem
                        and caminho_relativo not in imagens_ram_antes
                        and self.model
                        and hasattr(self.model, "remover_imagem_memoria")
                    ):
                        self.model.remover_imagem_memoria(caminho_relativo)
                    self.controller.inserir_imagem_markdown(
                        msg_atual,
                        self.field.name,
                        texto_antigo,
                        texto_novo,
                        caminho_imagem=caminho_relativo if bytes_imagem else None,
                        bytes_imagem=bytes_imagem,
                    )
                    if hasattr(self, "formulario") and self.formulario:
                        self.formulario._mark_dirty()
                        self.formulario._notify_tree_changed()
                else:
                    self.forcar_consolidacao()

                self._configurar_autocompletar()
                self._atualizar_preview(texto_novo)

    def abrir_dialogo_inserir_botao(self) -> None:
        caminho = self.caminho_db or Path()
        dialogo = DialogoInserirBotaoMarkdown(caminho_db=caminho, model=self.model, parent=self)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            tag = dialogo.obter_tag_markdown()
            if tag:
                texto_antigo = self.editor.toPlainText()
                cursor = self.editor.textCursor()
                cursor.insertText(tag)
                self.editor.setTextCursor(cursor)
                texto_novo = self.editor.toPlainText()

                caminho_anexo = dialogo.obter_caminho_anexo()
                bytes_anexo = dialogo.obter_bytes_anexo()

                if hasattr(self, "temporizador"):
                    self.temporizador.descartar()

                if self.controller and hasattr(self.controller, "inserir_botao_markdown"):
                    msg_atual = self._resolver_msg_atual()
                    if msg_atual is None:
                        return
                    self.controller.inserir_botao_markdown(
                        msg_atual,
                        self.field.name,
                        texto_antigo,
                        texto_novo,
                        caminho_anexo=caminho_anexo,
                        bytes_anexo=bytes_anexo,
                    )
                    if hasattr(self, "formulario") and self.formulario:
                        self.formulario._mark_dirty()
                        self.formulario._notify_tree_changed()
                else:
                    self.forcar_consolidacao()

                self._atualizar_preview(texto_novo)

    def aplicar_tag_small(self) -> None:
        cursor = self.editor.textCursor()
        texto_selecionado = cursor.selectedText()
        if texto_selecionado:
            cursor.insertText(f"<small>{texto_selecionado}</small>")
        else:
            cursor.insertText("<small></small>")
            cursor.movePosition(cursor.MoveOperation.Left, cursor.MoveMode.MoveAnchor, 8)
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()

    def _atualizar_preview(self, text: str) -> None:
        self.preview.setMarkdown(text or "")

    def set_conteudo(self, novo_conteudo: str) -> None:
        if hasattr(self, "temporizador"):
            self.temporizador.descartar()
        text = "" if novo_conteudo is None else str(novo_conteudo)
        if self.editor.toPlainText() == text:
            return

        old_text = self.editor.toPlainText()
        old_cursor = self.editor.textCursor().position()

        diff_idx = 0
        min_len = min(len(old_text), len(text))
        while diff_idx < min_len and old_text[diff_idx] == text[diff_idx]:
            diff_idx += 1

        if old_cursor < diff_idx:
            new_cursor_pos = old_cursor
        else:
            new_cursor_pos = max(0, min(old_cursor + len(text) - len(old_text), len(text)))

        self.editor.blockSignals(True)
        self.editor.setPlainText(text)
        cursor = self.editor.textCursor()
        cursor.setPosition(new_cursor_pos)
        self.editor.setTextCursor(cursor)
        self.editor.blockSignals(False)

        self._atualizar_preview(text)

    def _on_text_changed(self) -> None:
        self.temporizador.agendar(self._consolidar_edicao)

    def forcar_consolidacao(self) -> None:
        """Força a consolidação imediata de qualquer edição pendente agendada no temporizador."""
        if hasattr(self, "temporizador"):
            self.temporizador.forcar_descarga()

    def _consolidar_edicao(self) -> None:
        text = self.editor.toPlainText()

        self._atualizar_preview(text)

        msg_atual = self._resolver_msg_atual()
        if msg_atual is None:
            return
        try:
            has_field = msg_atual.HasField(self.field.name)
        except ValueError:
            has_field = bool(getattr(msg_atual, self.field.name, None))
        val_antigo = getattr(msg_atual, self.field.name) if has_field else None
        valor_novo = text if text != "" else None
        if val_antigo != valor_novo:
            self.controller.alterar_primitivo(
                msg_atual, self.field.name, val_antigo, valor_novo, pode_mesclar=True
            )
            self.formulario._mark_dirty()
            self.formulario._notify_tree_changed()


def _extrair_titulo_heuristico(msg: Any) -> str | None:
    for field_name in ["nome", "titulo", "rotulo", "uid", "id"]:
        try:
            if msg.HasField(field_name):
                return str(getattr(msg, field_name))
        except ValueError:
            pass
    return None


class WidgetColapsavel(QWidget):
    def __init__(
        self, msg: Any, title_prefix: str, lazy_loader_cb: Any, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.msg = msg
        self.title_prefix = title_prefix
        self.lazy_loader_cb = lazy_loader_cb
        self._was_loaded = False

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(0)

        self.header_widget = QWidget(self)
        self.header_layout = QHBoxLayout(self.header_widget)
        self.header_layout.setContentsMargins(0, 0, 0, 0)
        self.header_layout.setSpacing(6)

        self.toggle_button = QToolButton(self)
        self.toggle_button.setStyleSheet(
            "QToolButton { border: none; font-weight: bold; text-align: left; background-color: #e6e6e6; padding: 6px; }"
        )
        self.toggle_button.setCheckable(True)
        self.toggle_button.setChecked(False)
        self.update_title()
        self.toggle_button.setSizePolicy(
            self.toggle_button.sizePolicy().Policy.Expanding,
            self.toggle_button.sizePolicy().Policy.Fixed,
        )

        self.header_layout.addWidget(self.toggle_button)

        self.content_area = QFrame(self)
        self.content_area.setObjectName("SubMessageFrame")
        self.content_area.setStyleSheet("""
            QFrame#SubMessageFrame {
                border: 1.5px solid #2b579a;
                border-top: none;
                border-bottom-left-radius: 6px;
                border-bottom-right-radius: 6px;
                background-color: #fdfdfd;
            }
        """)
        self.content_layout = QVBoxLayout(self.content_area)
        self.content_layout.setContentsMargins(10, 10, 10, 10)
        self.content_layout.setSpacing(6)

        self.content_area.setVisible(False)

        self._layout.addWidget(self.header_widget)
        self._layout.addWidget(self.content_area)

        self.toggle_button.toggled.connect(self._on_toggled)

    def add_header_widget(self, widget: QWidget) -> None:
        self.header_layout.addWidget(widget)

    def inserir_header_widget(self, index: int, widget: QWidget) -> None:
        self.header_layout.insertWidget(index, widget)

    def definir_prefixo_titulo(self, novo_prefixo: str) -> None:
        self.title_prefix = novo_prefixo
        self.update_title()

    def update_title(self) -> None:
        heuristico = _extrair_titulo_heuristico(self.msg)
        texto = f"▶ {self.title_prefix}"
        if heuristico:
            texto += f" - {heuristico}"
        if self.toggle_button.isChecked():
            texto = texto.replace("▶", "▼")
        self.toggle_button.setText(texto)

    def _on_toggled(self, checked: bool) -> None:
        if checked:
            if not self._was_loaded:
                self.lazy_loader_cb(self.msg, self.content_layout)
                self._was_loaded = True
            self.content_area.setVisible(True)
        else:
            self.content_area.setVisible(False)
        self.update_title()


def _eh_campo_avancado(field: Any) -> bool:
    """Verifica se um campo do Protobuf está anotado com (aresta.avancado) = true."""
    if not hasattr(field, "GetOptions"):
        return False
    opts = field.GetOptions()
    if opts.HasExtension(croqui_pb2.avancado):
        return bool(opts.Extensions[croqui_pb2.avancado])
    return False


def _campo_esta_preenchido(msg: Any, field: Any) -> bool:
    """Verifica se um campo do Protobuf na mensagem fornecida possui valor preenchido/não-nulo."""
    if field.is_repeated:
        return len(getattr(msg, field.name, [])) > 0
    if field.type == FieldDescriptor.TYPE_MESSAGE:
        try:
            return bool(msg.HasField(field.name))
        except (ValueError, AttributeError):
            val = getattr(msg, field.name, None)
            return val is not None
    # Primitivos
    try:
        if msg.HasField(field.name):
            return True
    except (ValueError, AttributeError):
        pass
    val = getattr(msg, field.name, None)
    if val is None or val == "" or val == 0 or val == ProtobufWidgetFactory.VALOR_INTEIRO_NULO:
        return False
    return True


class WidgetSecaoAvancada(QWidget):
    """
    Contêiner colapsável para campos avançados no formulário de dados.
    """

    def __init__(
        self,
        total_campos: int,
        campos_preenchidos: int,
        iniciar_expandido: bool = False,
        ao_alternar_expansao: Callable[[bool], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.total_campos = total_campos
        self.campos_preenchidos = campos_preenchidos
        self.ao_alternar_expansao = ao_alternar_expansao

        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 4, 0, 4)
        self._layout.setSpacing(6)

        self.toggle_button = QPushButton(self)
        self.toggle_button.setStyleSheet("""
            QPushButton {
                border: 1px solid #d0d7de;
                border-radius: 6px;
                font-weight: bold;
                text-align: left;
                background-color: #f6f8fa;
                padding: 8px 12px;
                color: #24292f;
            }
            QPushButton:hover {
                background-color: #eaeef2;
                border-color: #afb8c1;
            }
        """)
        self.toggle_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggle_button.setCheckable(True)
        self.toggle_button.setChecked(iniciar_expandido)
        self.toggle_button.setSizePolicy(
            self.toggle_button.sizePolicy().Policy.Expanding,
            self.toggle_button.sizePolicy().Policy.Fixed,
        )
        self._layout.addWidget(self.toggle_button)

        self.content_area = QFrame(self)
        self.content_area.setObjectName("SecaoAvancadaFrame")
        self.content_area.setStyleSheet("""
            QFrame#SecaoAvancadaFrame {
                border: 1px solid #d0d7de;
                border-radius: 6px;
                background-color: #fafbfc;
            }
        """)
        self.content_layout = QVBoxLayout(self.content_area)
        self.content_layout.setContentsMargins(10, 10, 10, 10)
        self.content_layout.setSpacing(10)
        self._layout.addWidget(self.content_area)

        self.content_area.setVisible(iniciar_expandido)
        self._atualizar_rotulo(iniciar_expandido)

        self.toggle_button.toggled.connect(self._on_toggled)

    def _atualizar_rotulo(self, expandido: bool) -> None:
        if expandido:
            self.toggle_button.setText("▼ Ocultar Opções Avançadas")
        else:
            if self.campos_preenchidos > 0:
                texto_preenchidos = (
                    f"{self.campos_preenchidos} preenchido de {self.total_campos}"
                    if self.campos_preenchidos == 1
                    else f"{self.campos_preenchidos} preenchidos de {self.total_campos}"
                )
                self.toggle_button.setText(f"▶ Opções Avançadas ({texto_preenchidos})")
            else:
                texto_total = (
                    f"{self.total_campos} campo"
                    if self.total_campos == 1
                    else f"{self.total_campos} campos"
                )
                self.toggle_button.setText(f"▶ Opções Avançadas ({texto_total})")

    def _on_toggled(self, checked: bool) -> None:
        self.content_area.setVisible(checked)
        self._atualizar_rotulo(checked)
        if self.ao_alternar_expansao:
            self.ao_alternar_expansao(checked)


class ContainerRepeatedWidget(QWidget):
    def __init__(
        self,
        msg: Any,
        field: Any,
        formulario: Any,
        parent: QWidget | None = None,
        extra_path: str | None = None,
        *,
        executor_drag: Callable[..., Any] = QDrag.exec,
    ) -> None:
        self.model = formulario.model
        self.controller = formulario.controller
        self.formulario = formulario
        super().__init__(parent)
        self._executor_drag: Callable[..., Any] = executor_drag
        self.msg = msg
        self.field = field
        self.extra_path = extra_path
        self.formulario = formulario
        self.repeated_container = getattr(msg, field.name)
        self.is_scalar = field.type != FieldDescriptor.TYPE_MESSAGE

        self.layout_principal = QVBoxLayout(self)
        self.layout_principal.setContentsMargins(0, 0, 0, 0)
        self.layout_principal.setSpacing(6)

        # Cabeçalho (apenas título e descrição, sem botão de adicionar na direita)
        self.header_layout = QHBoxLayout()
        label_text = ProtobufWidgetFactory.get_label(field)
        self.label_widget = QLabel(label_text)
        self.label_widget.setStyleSheet("font-weight: bold; color: #2b579a; font-size: 10pt;")
        self.header_layout.addWidget(self.label_widget)

        tooltip = ProtobufWidgetFactory.get_tooltip(field)
        self.desc_label: QLabel | None = None
        if tooltip:
            self.desc_label = QLabel(tooltip)
            self.desc_label.setStyleSheet("color: #666666; font-size: 8pt; font-style: italic;")
            self.desc_label.setWordWrap(True)

        self.header_layout.addStretch()

        self.layout_principal.addLayout(self.header_layout)
        if self.desc_label:
            self.layout_principal.addWidget(self.desc_label)

        # Botão de adicionar no rodapé
        rotulo_singular = _obter_rotulo_singular(label_text)
        self.btn_add = QPushButton(f"+ Adicionar {rotulo_singular}")
        self.btn_add.setStyleSheet(Icones.QSS_BOTAO_RODAPE_ADICIONAR)
        self.btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.btn_add.clicked.connect(self._on_add_clicked)

        self.lbl_vazio = QLabel("Nenhum item cadastrado.")
        self.lbl_vazio.setStyleSheet(
            "color: #888888; font-style: italic; font-size: 9pt; padding: 4px;"
        )

        if self.is_scalar:
            self.frame_conteudo = QFrame(self)
            self.frame_conteudo.setObjectName("ContainerRepeatedIntegrado")
            self.frame_conteudo.setStyleSheet(Icones.QSS_CONTAINER_REPEATED_INTEGRADO)
            self.frame_layout = QVBoxLayout(self.frame_conteudo)
            self.frame_layout.setContentsMargins(10, 8, 10, 8)
            self.frame_layout.setSpacing(6)

            self.items_layout = QVBoxLayout()
            self.items_layout.setContentsMargins(0, 0, 0, 0)
            self.items_layout.setSpacing(4)
            self.frame_layout.addLayout(self.items_layout)
            self.frame_layout.addWidget(self.lbl_vazio)
            self.frame_layout.addWidget(self.btn_add, 0, Qt.AlignmentFlag.AlignLeft)
            self.layout_principal.addWidget(self.frame_conteudo)
        else:
            self.items_layout = QVBoxLayout()
            self.items_layout.setContentsMargins(0, 0, 0, 0)
            self.items_layout.setSpacing(10)
            self.layout_principal.addLayout(self.items_layout)
            self.layout_principal.addWidget(self.lbl_vazio)
            self.layout_principal.addWidget(self.btn_add, 0, Qt.AlignmentFlag.AlignLeft)

        self.setAcceptDrops(True)
        self._indicador_drop = QFrame(self)
        self._indicador_drop.setFixedHeight(3)
        self._indicador_drop.setStyleSheet("background-color: #2b579a; border-radius: 1px;")
        self._indicador_drop.hide()

        # Renderiza os itens iniciais
        for i in range(len(self.repeated_container)):
            self._renderizar_item_no_indice(i)
        self._atualizar_indices_e_botoes()

        # Conecta aos sinais estruturais do historico
        if self.model:
            self.model.repeated_adicionado.connect(self._on_item_adicionado)
            self.model.repeated_removido.connect(self._on_item_removido)
            self.model.repeated_movido.connect(self._on_item_movido)

    def _focar_ultimo_item(self) -> None:
        total = self.items_layout.count()
        if total > 0:
            ultimo_item = self.items_layout.itemAt(total - 1)
            w = ultimo_item.widget() if ultimo_item else None
            if w:
                line_edit = w.findChild(QLineEdit)
                if line_edit:
                    line_edit.setFocus()

    def _on_add_clicked(self) -> None:
        f = self.field
        idx = len(self.repeated_container)

        # Interceptação de "Mapas"
        if f.name == "mapas":
            from editor.core.storage import GerenciadorCaminhos

            db_dir = getattr(self.formulario.model, "_caminho_db_atual", None)
            if not db_dir:
                db_dir = GerenciadorCaminhos().obter_caminho_base_repo()

            from editor.core.nomes_arquivos import gerar_nome_mapa_sugerido

            nome_sugerido = gerar_nome_mapa_sugerido(self.msg, idx)

            from editor.views.dialogos.dialogo_adicionar_mapa import DialogoAdicionarMapa

            eh_escalada = isinstance(self.msg, croqui_pb2.Escalada)
            dialog = DialogoAdicionarMapa(
                nome_sugerido, db_dir, model=self.model, parent=self, eh_escalada=eh_escalada
            )
            if dialog.exec() == DialogoAdicionarMapa.DialogCode.Accepted:
                img_bytes = dialog.obter_bytes_imagem_processada()
                dimensoes = dialog.obter_dimensoes_imagem() or (0, 0)
                final_w, final_h = dimensoes

                novo_mapa: Any = GetMessageClass(f.message_type)()
                novo_mapa.caminho_imagem_mapa = dialog.obter_caminho_final_relativo()
                novo_mapa.largura_mapa = final_w
                novo_mapa.altura_mapa = final_h

                self.controller.adicionar_mapa_com_arquivo(
                    msg=self.msg,
                    campo_nome=f.name,
                    index=idx,
                    valor=novo_mapa,
                    caminho_absoluto=dialog.obter_caminho_final_absoluto(),
                    img_bytes=img_bytes,
                )
                self.formulario._mark_dirty()
                self.formulario._notify_tree_changed()
            return

        val: Any = None
        if f.type == FieldDescriptor.TYPE_MESSAGE:
            msg_class = GetMessageClass(f.message_type)
            val = msg_class()
            self.formulario.inicializar_oneofs(val)
        else:
            if f.type == FieldDescriptor.TYPE_BOOL:
                val = False
            elif f.type in (
                FieldDescriptor.TYPE_INT32,
                FieldDescriptor.TYPE_INT64,
                FieldDescriptor.TYPE_UINT32,
                FieldDescriptor.TYPE_UINT64,
                FieldDescriptor.TYPE_SINT32,
                FieldDescriptor.TYPE_SINT64,
            ):
                val = 0
            elif f.type in (FieldDescriptor.TYPE_FLOAT, FieldDescriptor.TYPE_DOUBLE):
                val = 0.0
            else:
                val = ""

        self.controller.adicionar_repeated(self.msg, f.name, idx, val)
        self.formulario._mark_dirty()
        self.formulario._notify_tree_changed()

    def _renderizar_item_no_indice(self, idx: int) -> None:
        item_widget = QWidget()
        item_widget.setProperty("repeated_index", idx)
        item_layout = QHBoxLayout(item_widget)
        item_layout.setContentsMargins(0, 0, 0, 0)
        item_layout.setSpacing(6)

        # Alça de arraste (drag handle)
        alca = AlcaArrasteItem(item_widget)
        alca.solicitar_arraste.connect(lambda pt, w=item_widget: self._iniciar_drag(w))

        # Botão remover discreto
        btn_remove = QPushButton()
        btn_remove.setIcon(Icones.obter_lixeira())
        btn_remove.setToolTip("Remover item")
        btn_remove.setStyleSheet(Icones.QSS_BOTAO_REMOVER_DISCRETO)
        btn_remove.setCursor(Qt.CursorShape.PointingHandCursor)

        def on_remove_item() -> None:
            current_idx = item_widget.property("repeated_index")
            if current_idx is not None:
                if hasattr(self.formulario, "forcar_consolidacao_pendente"):
                    self.formulario.forcar_consolidacao_pendente()
                self.controller.remover_repeated(
                    self.msg,
                    self.field.name,
                    current_idx,
                    getattr(self.msg, self.field.name)[current_idx],
                )
                self.formulario._mark_dirty()
                self.formulario._notify_tree_changed()

        btn_remove.clicked.connect(on_remove_item)

        if self.field.type == FieldDescriptor.TYPE_MESSAGE:
            item_msg = self.repeated_container[idx]

            is_mapa = False
            if hasattr(item_msg, "DESCRIPTOR"):
                opts = item_msg.DESCRIPTOR.GetOptions()
                if opts.HasExtension(croqui_pb2.mensagem_formato_na_ui):
                    is_mapa = (
                        opts.Extensions[croqui_pb2.mensagem_formato_na_ui]
                        == croqui_pb2.MensagemFormatoUi.MAPA
                    )
                elif item_msg.DESCRIPTOR.name == "Mapa":
                    is_mapa = True
            elif self.field.name == "mapas":
                is_mapa = True

            if is_mapa:
                new_path = f"expando:{self.field.name}/item:{idx}"
                if self.extra_path:
                    new_path = f"{self.extra_path}/{new_path}"
                card_mapa = WidgetCardMapa(
                    msg_mapa=item_msg,
                    indice=idx,
                    model=self.model,
                    controller=self.controller,
                    formulario=self.formulario,
                    extra_path=new_path,
                    parent=item_widget,
                )
                card_mapa.alca.solicitar_arraste.connect(
                    lambda pt, w=item_widget: self._iniciar_drag(w)
                )
                card_mapa.btn_remover.clicked.connect(on_remove_item)
                item_layout.addWidget(card_mapa)
            else:

                def lazy_loader(msg: Any, layout: Any) -> None:
                    new_path = f"expando:{self.field.name}/item:{idx}"
                    if self.extra_path:
                        new_path = f"{self.extra_path}/{new_path}"
                    self.formulario._render_message_fields(msg, layout, extra_path=new_path)

                prefix = f"Item {idx}"
                if hasattr(self.field, "name"):
                    prefix = f"{self.field.name.replace('_', ' ').capitalize()} [{idx}]"

                colapsavel = WidgetColapsavel(item_msg, prefix, lazy_loader, parent=self)
                colapsavel.inserir_header_widget(0, alca)
                colapsavel.add_header_widget(btn_remove)

                if not hasattr(self, "_widgets_colapsaveis"):
                    self._widgets_colapsaveis = []
                self._widgets_colapsaveis.append((item_msg, colapsavel))

                item_layout.addWidget(colapsavel)
        else:
            item_widget.setObjectName("ItemRepeatedLinha")
            widget = ProtobufWidgetFactory.create_widget(self.field)
            widget.setProperty("protobuf_field", f"{self.field.name}[{idx}]")
            widget.setProperty("protobuf_msg_id", _get_id(self.msg))
            val = self.repeated_container[idx]

            if isinstance(widget, QLineEdit):
                _garantir_filtro_undo_redo(widget)
                widget.setText(val)
                widget.setMaximumWidth(16777215)
                widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

                def make_on_item_changed(w: Any = widget) -> Callable[..., None]:
                    def on_item_changed() -> None:
                        current_idx = item_widget.property("repeated_index")
                        if current_idx is not None:
                            val_antigo = self.repeated_container[current_idx]
                            val_novo = w.text()
                            if val_antigo != val_novo:
                                self.controller.alterar_repeated_item(
                                    self.msg,
                                    self.field.name,
                                    current_idx,
                                    val_antigo,
                                    val_novo,
                                    pode_mesclar=True,
                                )
                                self.formulario._mark_dirty()
                                self.formulario._notify_tree_changed()

                    return on_item_changed

                widget.textChanged.connect(make_on_item_changed())

                def on_enter_pressed(w_self: Any = widget) -> None:
                    if w_self.text().strip():
                        self._on_add_clicked()
                        QTimer.singleShot(50, self._focar_ultimo_item)

                widget.returnPressed.connect(on_enter_pressed)

            elif isinstance(widget, QSpinBox):
                widget.setValue(val)

                def make_on_item_changed(w: Any = widget) -> Callable[..., None]:
                    def on_item_changed(new_val: Any = None) -> None:
                        current_idx = item_widget.property("repeated_index")
                        if current_idx is not None:
                            val_antigo = self.repeated_container[current_idx]
                            if val_antigo != new_val:
                                self.controller.alterar_repeated_item(
                                    self.msg,
                                    self.field.name,
                                    current_idx,
                                    val_antigo,
                                    new_val,
                                    pode_mesclar=True,
                                )
                                self.formulario._mark_dirty()
                                self.formulario._notify_tree_changed()

                    return on_item_changed

                widget.valueChanged.connect(make_on_item_changed())

            elif isinstance(widget, QDoubleSpinBox):
                widget.setValue(val)

                def make_on_item_changed(w: Any = widget) -> Callable[..., None]:
                    def on_item_changed(new_val: Any = None) -> None:
                        current_idx = item_widget.property("repeated_index")
                        if current_idx is not None:
                            val_antigo = self.repeated_container[current_idx]
                            if val_antigo != new_val:
                                self.controller.alterar_repeated_item(
                                    self.msg,
                                    self.field.name,
                                    current_idx,
                                    val_antigo,
                                    new_val,
                                    pode_mesclar=True,
                                )
                                self.formulario._mark_dirty()
                                self.formulario._notify_tree_changed()

                    return on_item_changed

                widget.valueChanged.connect(make_on_item_changed())

            elif isinstance(widget, QCheckBox):
                widget.setChecked(val)

                def make_on_item_changed(w: Any = widget) -> Callable[..., None]:
                    def on_item_changed(checked: bool) -> None:
                        current_idx = item_widget.property("repeated_index")
                        if current_idx is not None:
                            val_antigo = self.repeated_container[current_idx]
                            if val_antigo != checked:
                                self.controller.alterar_repeated_item(
                                    self.msg, self.field.name, current_idx, val_antigo, checked
                                )
                                self.formulario._mark_dirty()
                                self.formulario._notify_tree_changed()

                    return on_item_changed

                widget.toggled.connect(make_on_item_changed())

            elif isinstance(widget, QComboBox):
                target_idx = -1
                for i in range(widget.count()):
                    item_data = widget.itemData(i)
                    if type(item_data) == type(val) and item_data == val:
                        target_idx = i
                        break
                if target_idx >= 0:
                    widget.setCurrentIndex(target_idx)
                else:
                    idx_val = widget.findData(val)
                    if idx_val >= 0:
                        widget.setCurrentIndex(idx_val)

                def make_on_item_changed(w: Any = widget) -> Callable[..., None]:
                    def on_item_changed() -> None:
                        new_val = w.currentData()
                        if new_val is not None:
                            current_idx = item_widget.property("repeated_index")
                            if current_idx is not None:
                                val_antigo = self.repeated_container[current_idx]
                                if val_antigo != new_val:
                                    self.controller.alterar_repeated_item(
                                        self.msg, self.field.name, current_idx, val_antigo, new_val
                                    )
                                    self.formulario._mark_dirty()
                                    self.formulario._notify_tree_changed()

                    return on_item_changed

                widget.currentIndexChanged.connect(make_on_item_changed())

            item_layout.addWidget(alca)
            item_layout.addWidget(widget, 1)
            item_layout.addWidget(btn_remove, 0, Qt.AlignmentFlag.AlignRight)

        self.items_layout.insertWidget(idx, item_widget)
        self._atualizar_indices_e_botoes()

    def _atualizar_indices_e_botoes(self) -> None:
        total = len(self.repeated_container)
        self.lbl_vazio.setVisible(total == 0)
        for i in range(self.items_layout.count()):
            item_layout = self.items_layout.itemAt(i)
            w = item_layout.widget() if item_layout else None
            if not w:
                continue
            w.setProperty("repeated_index", i)
            for child in w.findChildren(QWidget):
                p_field = child.property("protobuf_field")
                if p_field and p_field.startswith(f"{self.field.name}["):
                    child.setProperty("protobuf_field", f"{self.field.name}[{i}]")

            colapsavel = w.findChild(WidgetColapsavel)
            if colapsavel:
                prefixo = f"{self.field.name.replace('_', ' ').capitalize()} [{i}]"
                colapsavel.definir_prefixo_titulo(prefixo)

            card_mapa = w.findChild(WidgetCardMapa)
            if card_mapa:
                card_mapa.definir_indice(i)

    def _on_item_adicionado(self, msg: Any, campo: Any, idx: int) -> None:
        if _get_id(msg) == _get_id(self.msg) and campo == self.field.name:
            self._renderizar_item_no_indice(idx)
            self._atualizar_indices_e_botoes()

    def _on_item_removido(self, msg: Any, campo: Any, idx: int) -> None:
        if _get_id(msg) == _get_id(self.msg) and campo == self.field.name:
            widget_alvo = None
            for i in range(self.items_layout.count()):
                item_layout = self.items_layout.itemAt(i)
                w = item_layout.widget() if item_layout else None
                if w and w.property("repeated_index") == idx:
                    widget_alvo = w
                    break

            if widget_alvo:
                self.items_layout.removeWidget(widget_alvo)
                widget_alvo.hide()
                widget_alvo.setParent(None)
                widget_alvo.deleteLater()

            self._atualizar_indices_e_botoes()

    def _on_item_movido(self, msg: Any, campo: Any, index_from: int, index_to: int) -> None:
        if _get_id(msg) == _get_id(self.msg) and campo == self.field.name:
            widget_alvo = None
            for i in range(self.items_layout.count()):
                item_layout = self.items_layout.itemAt(i)
                w = item_layout.widget() if item_layout else None
                if w and w.property("repeated_index") == index_from:
                    widget_alvo = w
                    break

            if widget_alvo:
                self.items_layout.removeWidget(widget_alvo)
                self.items_layout.insertWidget(index_to, widget_alvo)

            self._atualizar_indices_e_botoes()

    def _iniciar_drag(self, item_widget: QWidget) -> None:
        idx = item_widget.property("repeated_index")
        if idx is None:
            return

        mime_data = QMimeData()
        payload = f"{_get_id(self.msg)}:{self.field.name}:{idx}".encode()
        mime_data.setData("application/x-aresta-repeated-item", QByteArray(payload))

        drag = QDrag(self)
        drag.setMimeData(mime_data)

        colapsavel = item_widget.findChild(WidgetColapsavel)
        card_mapa = item_widget.findChild(WidgetCardMapa)
        if colapsavel:
            widget_alvo = colapsavel.header_widget
        elif card_mapa:
            widget_alvo = card_mapa
        else:
            widget_alvo = item_widget
        pixmap = widget_alvo.grab()

        if not pixmap.isNull():
            transparent_pixmap = QPixmap(pixmap.size())
            transparent_pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(transparent_pixmap)
            painter.setOpacity(0.7)
            painter.drawPixmap(0, 0, pixmap)
            painter.end()
            drag.setPixmap(transparent_pixmap)
            drag.setHotSpot(QPoint(15, 15))

        self._executor_drag(drag, Qt.DropAction.MoveAction)
        self._indicador_drop.hide()

    def _extrair_dados_drag(self, mime_data: QMimeData) -> tuple[str, str, int] | None:
        if not mime_data.hasFormat("application/x-aresta-repeated-item"):
            return None
        try:
            dados = bytes(mime_data.data("application/x-aresta-repeated-item").data()).decode(
                "utf-8"
            )
            partes = dados.split(":", 2)
            if len(partes) == 3:
                msg_id_str, campo_nome, idx_str = partes
                return msg_id_str, campo_nome, int(idx_str)
        except Exception as exc:
            from editor.core.registro_log import obter_logger

            obter_logger("views.editor_dados").warning(
                "Falha ao interpretar MIME de drag-and-drop repeated: %s",
                exc,
            )
            return None
        return None

    def _calcular_posicao_drop_e_indicador(self, pos_y: float, origem_idx: int) -> tuple[int, int]:
        total_widgets = self.items_layout.count()
        if total_widgets == 0:
            return 0, 0

        geometrias: list[tuple[int, int, int, float]] = []
        for i in range(total_widgets):
            item_layout = self.items_layout.itemAt(i)
            w = item_layout.widget() if item_layout else None
            if w:
                top = w.mapTo(self, QPoint(0, 0)).y()
                bot = top + w.height()
                geometrias.append((i, top, bot, (top + bot) / 2.0))

        if not geometrias:
            return 0, 0

        # Antes do primeiro item
        _, prim_top, _, prim_meio = geometrias[0]
        if pos_y <= prim_meio:
            return 0, prim_top

        # Depois do último item
        _, _, ult_bot, ult_meio = geometrias[-1]
        if pos_y >= ult_meio:
            return len(geometrias) - 1, ult_bot

        # Entre os itens
        for idx in range(len(geometrias)):
            cur_i, cur_top, cur_bot, cur_meio = geometrias[idx]
            if cur_top <= pos_y <= cur_meio:
                destino_idx = cur_i - 1 if origem_idx < cur_i else cur_i
                return max(0, min(destino_idx, len(geometrias) - 1)), cur_top
            elif cur_meio < pos_y <= cur_bot:
                destino_idx = cur_i if origem_idx < cur_i else cur_i + 1
                return max(0, min(destino_idx, len(geometrias) - 1)), cur_bot
            elif idx + 1 < len(geometrias):
                _, prox_top, _, _ = geometrias[idx + 1]
                if cur_bot < pos_y < prox_top:
                    destino_idx = cur_i if origem_idx <= cur_i else cur_i + 1
                    y_ind = int((cur_bot + prox_top) / 2)
                    return max(0, min(destino_idx, len(geometrias) - 1)), y_ind

        return 0, 0

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        dados = self._extrair_dados_drag(event.mimeData())
        if dados is not None:
            msg_id_str, campo_nome, _ = dados
            if msg_id_str == str(_get_id(self.msg)) and campo_nome == self.field.name:
                event.acceptProposedAction()
                return
        event.ignore()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        dados = self._extrair_dados_drag(event.mimeData())
        if dados is not None:
            msg_id_str, campo_nome, origem_idx = dados
            if msg_id_str == str(_get_id(self.msg)) and campo_nome == self.field.name:
                pos_y = event.position().y()
                _, y_indicador = self._calcular_posicao_drop_e_indicador(pos_y, origem_idx)
                largura = max(50, self.width() - 10)
                self._indicador_drop.setGeometry(5, int(y_indicador) - 1, largura, 3)
                self._indicador_drop.show()
                self._indicador_drop.raise_()
                event.acceptProposedAction()
                return
        self._indicador_drop.hide()
        event.ignore()

    def dragLeaveEvent(self, event: Any) -> None:
        self._indicador_drop.hide()
        if event is not None:
            event.accept()

    def dropEvent(self, event: QDropEvent) -> None:
        self._indicador_drop.hide()
        dados = self._extrair_dados_drag(event.mimeData())
        if dados is not None:
            msg_id_str, campo_nome, origem_idx = dados
            if msg_id_str == str(_get_id(self.msg)) and campo_nome == self.field.name:
                pos_y = event.position().y()
                destino_idx, _ = self._calcular_posicao_drop_e_indicador(pos_y, origem_idx)
                if destino_idx != origem_idx and 0 <= destino_idx < len(self.repeated_container):
                    if hasattr(self.formulario, "forcar_consolidacao_pendente"):
                        self.formulario.forcar_consolidacao_pendente()
                    self.formulario._mark_dirty()
                    self.controller.mover_repeated_para_posicao(
                        self.msg, self.field.name, origem_idx, destino_idx
                    )
                    self.formulario._notify_tree_changed()
                event.acceptProposedAction()
                return
        event.ignore()


class WidgetFormularioPadrao(QStackedWidget):
    def _on_campo_alterado(self, msg_id: Any, campo: str, novo_valor: Any) -> None:
        if campo in ["nome", "titulo", "id"]:
            for colapsavel in self.findChildren(WidgetColapsavel):
                if id(colapsavel.msg) == msg_id:
                    colapsavel.update_title()

        for widget in self.findChildren(QWidget):
            w_field = widget.property("protobuf_field")
            w_msg_id = widget.property("protobuf_msg_id")

            if w_field == campo and w_msg_id == msg_id:
                widget.blockSignals(True)
                try:
                    if isinstance(widget, QLineEdit):
                        _garantir_filtro_undo_redo(widget)
                        new_text = "" if novo_valor is None else str(novo_valor)
                        if widget.text() != new_text:
                            old_text = widget.text()
                            old_cursor = widget.cursorPosition()

                            diff_idx = 0
                            min_len = min(len(old_text), len(new_text))
                            while diff_idx < min_len and old_text[diff_idx] == new_text[diff_idx]:
                                diff_idx += 1

                            if old_cursor < diff_idx:
                                new_cursor = old_cursor
                            else:
                                new_cursor = old_cursor + (len(new_text) - len(old_text))

                            widget.setText(new_text)
                            widget.setCursorPosition(max(0, min(new_cursor, len(new_text))))
                    elif isinstance(widget, EditorTextoMarkdown):
                        _garantir_filtro_undo_redo(widget)
                        widget.widget_markdown.set_conteudo(novo_valor)
                    elif isinstance(widget, QTextEdit):
                        _garantir_filtro_undo_redo(widget)
                        new_text = "" if novo_valor is None else str(novo_valor)
                        if widget.toPlainText() != new_text:
                            old_text = widget.toPlainText()
                            old_cursor = widget.textCursor().position()

                            diff_idx = 0
                            min_len = min(len(old_text), len(new_text))
                            while diff_idx < min_len and old_text[diff_idx] == new_text[diff_idx]:
                                diff_idx += 1

                            if old_cursor < diff_idx:
                                new_cursor_pos = old_cursor
                            else:
                                new_cursor_pos = max(
                                    0,
                                    min(old_cursor + len(new_text) - len(old_text), len(new_text)),
                                )

                            widget.setPlainText(new_text)
                            cursor = widget.textCursor()
                            cursor.setPosition(new_cursor_pos)
                            widget.setTextCursor(cursor)
                    elif isinstance(widget, QSpinBox):
                        val = (
                            ProtobufWidgetFactory.VALOR_INTEIRO_NULO
                            if (novo_valor is None or novo_valor == "")
                            else int(novo_valor)
                        )
                        if widget.value() != val:
                            widget.setValue(val)
                    elif isinstance(widget, QDoubleSpinBox):
                        if novo_valor is not None and widget.value() != float(novo_valor):
                            widget.setValue(float(novo_valor))
                    elif isinstance(widget, QCheckBox):
                        if novo_valor is not None and widget.isChecked() != bool(novo_valor):
                            widget.setChecked(bool(novo_valor))
                    elif isinstance(widget, QComboBox):
                        if novo_valor is None or (novo_valor == "" and widget.placeholderText()):
                            indice_nulo = -1 if widget.placeholderText() else 0
                            if widget.currentIndex() != indice_nulo:
                                widget.setCurrentIndex(indice_nulo)
                        else:
                            target_idx = -1
                            for i in range(widget.count()):
                                item_data = widget.itemData(i)
                                if type(item_data) == type(novo_valor) and item_data == novo_valor:
                                    target_idx = i
                                    break
                            if target_idx >= 0:
                                if widget.currentIndex() != target_idx:
                                    widget.setCurrentIndex(target_idx)
                            else:
                                idx = widget.findData(novo_valor)
                                if idx >= 0 and widget.currentIndex() != idx:
                                    widget.setCurrentIndex(idx)
                    elif isinstance(widget, WidgetEditorMarkdown):
                        widget.set_conteudo(novo_valor)
                    elif isinstance(widget, WidgetCampoCoordenadaE7):
                        val_e7 = (
                            int(novo_valor)
                            if (novo_valor is not None and novo_valor != "")
                            else None
                        )
                        if widget.obter_valor_e7() != val_e7:
                            widget.definir_valor_e7(val_e7)
                    elif isinstance(widget, WidgetCampoImagem):
                        val_caminho = str(novo_valor) if novo_valor is not None else ""
                        if widget.obter_caminho_atual() != val_caminho:
                            widget.definir_caminho_atual(val_caminho)
                    elif isinstance(widget, WidgetCampoNomeArquivo):
                        val_nome = str(novo_valor) if novo_valor is not None else ""
                        if widget.obter_nome_arquivo() != val_nome:
                            widget.definir_nome_arquivo(val_nome)
                finally:
                    widget.blockSignals(False)
                break

    def revincular_campos_nome_arquivo(self) -> None:
        """Atualiza protobuf_msg_id de widgets de nome de arquivo após poda/recriação de ancestrais."""
        for widget_nome in self.findChildren(WidgetCampoNomeArquivo):
            caminho_alvo = widget_nome.property("protobuf_caminho_alvo")
            alvo_vivo = (
                _navegar_alvo_no_modelo(self.model, str(caminho_alvo)) if caminho_alvo else None
            )
            if alvo_vivo is not None:
                novo_id = _get_id(alvo_vivo)
                if widget_nome.property("protobuf_msg_id") != novo_id:
                    widget_nome.setProperty("protobuf_msg_id", novo_id)
                    widget_nome.edit_nome.setProperty("protobuf_msg_id", novo_id)

    def _on_repeated_item_alterado(
        self, msg_id: Any, campo_nome: str, index: int, novo_valor: Any
    ) -> None:
        target_field = f"{campo_nome}[{index}]"
        for widget in self.findChildren(QWidget):
            w_field = widget.property("protobuf_field")
            w_msg_id = widget.property("protobuf_msg_id")

            if (w_field == target_field or w_field == campo_nome) and w_msg_id == msg_id:
                widget.blockSignals(True)
                try:
                    if isinstance(widget, QLineEdit):
                        _garantir_filtro_undo_redo(widget)
                        new_text = "" if novo_valor is None else str(novo_valor)
                        if widget.text() != new_text:
                            old_text = widget.text()
                            old_cursor = widget.cursorPosition()

                            diff_idx = 0
                            min_len = min(len(old_text), len(new_text))
                            while diff_idx < min_len and old_text[diff_idx] == new_text[diff_idx]:
                                diff_idx += 1

                            if old_cursor < diff_idx:
                                new_cursor = old_cursor
                            else:
                                new_cursor = old_cursor + (len(new_text) - len(old_text))

                            widget.setText(new_text)
                            widget.setCursorPosition(max(0, min(new_cursor, len(new_text))))
                    elif isinstance(widget, QSpinBox):
                        val = (
                            ProtobufWidgetFactory.VALOR_INTEIRO_NULO
                            if (novo_valor is None or novo_valor == "")
                            else int(novo_valor)
                        )
                        if widget.value() != val:
                            widget.setValue(val)
                    elif isinstance(widget, QDoubleSpinBox):
                        if novo_valor is not None and widget.value() != float(novo_valor):
                            widget.setValue(float(novo_valor))
                    elif isinstance(widget, QCheckBox):
                        if novo_valor is not None and widget.isChecked() != bool(novo_valor):
                            widget.setChecked(bool(novo_valor))
                    elif isinstance(widget, QComboBox):
                        if novo_valor is None or (novo_valor == "" and widget.placeholderText()):
                            indice_nulo = -1 if widget.placeholderText() else 0
                            if widget.currentIndex() != indice_nulo:
                                widget.setCurrentIndex(indice_nulo)
                        else:
                            target_idx = -1
                            for i in range(widget.count()):
                                item_data = widget.itemData(i)
                                if type(item_data) == type(novo_valor) and item_data == novo_valor:
                                    target_idx = i
                                    break
                            if target_idx >= 0:
                                if widget.currentIndex() != target_idx:
                                    widget.setCurrentIndex(target_idx)
                            else:
                                idx = widget.findData(novo_valor)
                                if idx >= 0 and widget.currentIndex() != idx:
                                    widget.setCurrentIndex(idx)
                finally:
                    widget.blockSignals(False)
                break

    def _on_estrutura_campo_alterada(self, msg_id: Any, campo_nome: str) -> None:
        key = (msg_id, campo_nome)
        if key in self.field_containers:
            layout, container, desc, msg = self.field_containers[key]
            if hasattr(desc, "fields"):  # OneofDescriptor
                self._render_oneof_inner(msg, desc, layout, container)
            else:
                self._render_field_inner(msg, desc, layout, container)

    def _on_repeated_adicionado(self, msg: Any, campo_nome: str, index: int) -> None:
        key = (_get_id(msg), campo_nome)
        if key in self.card_containers:
            lbl_contador, m, f = self.card_containers[key]
            total = len(getattr(m, f.name, []))
            texto = f"{total} item cadastrado" if total == 1 else f"{total} itens cadastrados"
            lbl_contador.setText(texto)

    def _on_repeated_removido(self, msg: Any, campo_nome: str, index: int) -> None:
        key = (_get_id(msg), campo_nome)
        if key in self.card_containers:
            lbl_contador, m, f = self.card_containers[key]
            total = len(getattr(m, f.name, []))
            texto = f"{total} item cadastrado" if total == 1 else f"{total} itens cadastrados"
            lbl_contador.setText(texto)

    def __init__(
        self,
        model: Any,
        controller: Any,
        parent: QWidget | None = None,
        flags_experimentais: FlagsExperimentais | None = None,
        ao_solicitar_traducao_ia: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.model = model
        self.controller = controller
        self._flags_experimentais: FlagsExperimentais = (
            flags_experimentais if flags_experimentais is not None else FlagsExperimentais()
        )
        self._ao_solicitar_traducao_ia: Callable[[str], None] | None = ao_solicitar_traducao_ia
        self.widget_editor: Any | None = None
        self.cached_forms: dict[Any, Any] = {}
        self.current_node = None
        self.form_layout: QVBoxLayout | None = None
        self.atualizador_ui = AtualizadorUI()
        self.field_containers: dict[Any, Any] = {}
        self.card_containers: dict[Any, Any] = {}
        self._foco_campo_pendente: tuple[QScrollArea, QWidget, QWidget] | None = None
        self._executor_confirmacao_idioma: Callable[..., Any] | None = None

        self.empty_widget = QWidget()
        empty_layout = QVBoxLayout(self.empty_widget)
        empty_layout.addWidget(QLabel("Selecione um item na árvore para editá-lo."))
        empty_layout.addStretch()
        self.addWidget(self.empty_widget)
        self.setCurrentWidget(self.empty_widget)

    _estado_avancado_expandido_padrao: bool = False

    def definir_estado_avancado_expandido(self, expandido: bool) -> None:
        if self.widget_editor and hasattr(self.widget_editor, "_campos_avancados_expandidos"):
            self.widget_editor._campos_avancados_expandidos = expandido
        else:
            WidgetFormularioPadrao._estado_avancado_expandido_padrao = expandido

    def obter_estado_avancado_expandido(self) -> bool:
        if self.widget_editor and hasattr(self.widget_editor, "_campos_avancados_expandidos"):
            return getattr(self.widget_editor, "_campos_avancados_expandidos", False)
        return WidgetFormularioPadrao._estado_avancado_expandido_padrao

    def forcar_consolidacao_pendente(self) -> None:
        """Força a consolidação imediata de qualquer edição pendente nos widgets do formulário."""
        cur_w = self.currentWidget()
        if cur_w and cur_w != self.empty_widget:
            for w_md in cur_w.findChildren(WidgetEditorMarkdown):
                w_md.forcar_consolidacao()
            foco = QApplication.focusWidget()
            if foco and cur_w.isAncestorOf(foco):
                foco.clearFocus()

    def descartar_cache_formulario(self, msg_id: Any) -> None:
        """Descarta formulário em cache associado a um msg_id para liberar memória e evitar referências órfãs."""
        if msg_id in self.cached_forms:
            w = self.cached_forms.pop(msg_id)
            era_atual = self.currentWidget() is w
            if self._foco_campo_pendente is not None and self._foco_campo_pendente[0] is w:
                self._foco_campo_pendente = None
            for w_md in w.findChildren(WidgetEditorMarkdown):
                w_md.temporizador.descartar()
            for btn_trad in w.findChildren(BotaoTraducoesInline):
                btn_trad.encerrar_recursos()
            self.removeWidget(w)
            w.setParent(None)
            w.deleteLater()
            if era_atual:
                self.current_node = None
                self.widget_editor = None
                self.setCurrentWidget(self.empty_widget)

    def encerrar_recursos(self) -> None:
        """Desconecta sinais das pílulas inline e fecha eventuais popovers ativos no formulário."""
        for btn_trad in self.findChildren(BotaoTraducoesInline):
            btn_trad.encerrar_recursos()
        for w_md in self.findChildren(WidgetEditorMarkdown):
            w_md.temporizador.descartar()

    def _obter_texto_original_chave(self, chave: ChaveCampoTraduzivel) -> str:
        if self.model is None or not shiboken6.isValid(self.model):
            return ""
        croqui_ro = self.model.obter_croqui_readonly()
        if chave.campo.startswith("paginas."):
            partes = chave.campo.split(".")
            if (
                len(partes) >= 2
                and croqui_ro.HasField("paginas")
                and croqui_ro.paginas.HasField(partes[1])
            ):
                return str(getattr(croqui_ro.paginas, partes[1]).conteudo.conteudo or "")
            return ""
        alvo = (
            croqui_ro
            if str(getattr(croqui_ro, "uid", "") or "") == chave.uid
            else self.model.obter_objeto_por_uid(chave.uid)
        )
        if alvo is None:
            return ""
        if alvo.DESCRIPTOR.name == "Escalada":
            tipo_ativo = alvo.WhichOneof("tipo")
            return (
                str(getattr(getattr(alvo, tipo_ativo), chave.campo, "") or "") if tipo_ativo else ""
            )
        if alvo.DESCRIPTOR.name == "PaginaTexto" and chave.campo == "conteudo":
            return str(alvo.conteudo.conteudo or "")
        return str(getattr(alvo, chave.campo, "") or "")

    def inicializar_oneofs(self, msg: Any) -> None:
        if not msg:
            return

        # Para mensagens ONEOF_CONTEUDO: sempre inicializa 'conteudo' em memoria, sem dialog.
        msg_options = msg.DESCRIPTOR.GetOptions()
        if msg_options.HasExtension(croqui_pb2.mensagem_formato_na_ui):
            formato_msg = msg_options.Extensions[croqui_pb2.mensagem_formato_na_ui]
            if formato_msg == croqui_pb2.MensagemFormatoUi.ONEOF_CONTEUDO:
                conteudo_field = msg.DESCRIPTOR.fields_by_name.get("conteudo")
                if conteudo_field:
                    if conteudo_field.type == FieldDescriptor.TYPE_MESSAGE:
                        # CopyFrom(instancia vazia) ativa o campo no oneof sem alterar dados
                        conteudo_sub = msg.conteudo
                        conteudo_sub.CopyFrom(type(conteudo_sub)())
                        self.inicializar_oneofs(conteudo_sub)
                    else:
                        # campo string (ex: ArquivoMarkdown.conteudo)
                        msg.conteudo = ""
                return  # ONEOF_CONTEUDO tratado; nao usa dialog

        for oneof in msg.DESCRIPTOR.oneofs:
            active_field = msg.WhichOneof(oneof.name)
            if active_field:
                val = getattr(msg, active_field)
                if val is not None and hasattr(val, "DESCRIPTOR"):
                    self.inicializar_oneofs(val)
                continue

            # Procura por campo default
            default_field = None
            for f in oneof.fields:
                options = f.GetOptions()
                if (
                    options.HasExtension(croqui_pb2.oneof_default)
                    and options.Extensions[croqui_pb2.oneof_default]
                ):
                    default_field = f
                    break

            if default_field:
                if default_field.type == FieldDescriptor.TYPE_MESSAGE:
                    sub = getattr(msg, default_field.name)
                    if hasattr(sub, "SetInParent"):
                        sub.SetInParent()
                    self.inicializar_oneofs(sub)
                else:
                    setattr(msg, default_field.name, default_field.default_value)
            else:
                # Sem padrão, mostra diálogo para escolher
                opcoes = []
                mapa_opcoes = {}
                for f in oneof.fields:
                    label = ProtobufWidgetFactory.get_label(f)
                    opcoes.append(label)
                    mapa_opcoes[label] = f

                if opcoes:
                    from editor.views.dialogos_sistema import solicitar_item

                    item_escolhido, ok = solicitar_item(
                        self,
                        "Escolher Opção",
                        f"Escolha o tipo para {oneof.name.replace('_', ' ').capitalize()}:",
                        opcoes,
                        0,
                        False,
                    )
                    if ok and item_escolhido:
                        f = mapa_opcoes[item_escolhido]
                        if f.type == FieldDescriptor.TYPE_MESSAGE:
                            sub = getattr(msg, f.name)
                            if hasattr(sub, "SetInParent"):
                                sub.SetInParent()
                            self.inicializar_oneofs(sub)
                        else:
                            setattr(msg, f.name, f.default_value)

    def load_node(self, node: Any) -> None:
        self._foco_campo_pendente = None
        cur_w = self.currentWidget()
        if cur_w and cur_w != self.empty_widget:
            self.forcar_consolidacao_pendente()
            self.atualizador_ui.salvar_estado_foco(cur_w)

        self.current_node = node

        if not node or not node.message:
            self.setCurrentWidget(self.empty_widget)
            return

        msg_id = _get_id(node.message)
        if msg_id in self.cached_forms:
            self.setCurrentWidget(self.cached_forms[msg_id])
            cur_w_cached = self.currentWidget()
            if cur_w_cached:
                self.atualizador_ui.restaurar_estado_foco(cur_w_cached)
            return

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        container = QWidget()
        self.form_layout = QVBoxLayout(container)

        # Renderiza e exibe o campo do nome do arquivo (caminho_novo) da extensão do Shadow State
        msg_name = node.message.DESCRIPTOR.name
        if msg_name in ("Setor", "Grupo", "ArquivoMarkdown", "ArquivoMapas"):
            self._render_filename_field(node.message, msg_name, node)

        # Renderiza recursivamente os campos da mensagem ou o campo ativo de um oneof wrapper de forma direta
        options = node.message.DESCRIPTOR.GetOptions()
        is_oneof = False
        is_oneof_conteudo = False
        if options.HasExtension(croqui_pb2.mensagem_formato_na_ui):
            formato_msg = options.Extensions[croqui_pb2.mensagem_formato_na_ui]
            is_oneof = formato_msg == croqui_pb2.MensagemFormatoUi.ONEOF
            is_oneof_conteudo = formato_msg == croqui_pb2.MensagemFormatoUi.ONEOF_CONTEUDO

        if is_oneof:
            active_field = None
            for oneof in node.message.DESCRIPTOR.oneofs:
                active_field_name = node.message.WhichOneof(oneof.name)
                if active_field_name:
                    active_field = node.message.DESCRIPTOR.fields_by_name[active_field_name]
                    break

            if active_field:
                if active_field.type == FieldDescriptor.TYPE_MESSAGE:
                    sub_msg = getattr(node.message, active_field.name)
                    self._render_message_fields(sub_msg, self.form_layout)
                else:
                    opts = active_field.GetOptions()
                    is_markdown = (
                        opts.HasExtension(croqui_pb2.formato_na_ui)
                        and opts.Extensions[croqui_pb2.formato_na_ui]
                        == croqui_pb2.CampoFormatoUi.MARKDOWN
                    )
                    if is_markdown:
                        w_md = WidgetEditorMarkdown(node.message, active_field, self, parent=self)
                        self.form_layout.addWidget(w_md)
                    else:
                        w_prim = ProtobufWidgetFactory.create_widget(active_field)
                        self._setup_primitive_widget(w_prim, node.message, active_field)
                        self.form_layout.addWidget(w_prim)
            else:
                self.form_layout.addWidget(QLabel("Nenhum campo selecionado no oneof."))
        elif is_oneof_conteudo:
            # ONEOF_CONTEUDO: renderiza sempre o campo 'conteudo' diretamente (sem combo de selecao)
            conteudo_field = node.message.DESCRIPTOR.fields_by_name.get("conteudo")
            if conteudo_field:
                if conteudo_field.type == FieldDescriptor.TYPE_STRING:
                    opts = conteudo_field.GetOptions()
                    is_markdown = (
                        opts.HasExtension(croqui_pb2.formato_na_ui)
                        and opts.Extensions[croqui_pb2.formato_na_ui]
                        == croqui_pb2.CampoFormatoUi.MARKDOWN
                    )
                    if is_markdown:
                        w_cnt_md = WidgetEditorMarkdown(
                            node.message, conteudo_field, self, parent=self
                        )
                        self.form_layout.addWidget(w_cnt_md)
                    else:
                        w_cnt_prim = ProtobufWidgetFactory.create_widget(conteudo_field)
                        self._setup_primitive_widget(w_cnt_prim, node.message, conteudo_field)
                        self.form_layout.addWidget(w_cnt_prim)
                elif conteudo_field.type == FieldDescriptor.TYPE_MESSAGE:
                    conteudo_msg = node.message.conteudo
                    self._render_message_fields(conteudo_msg, self.form_layout)
            else:
                self._render_message_fields(node.message, self.form_layout)
        else:
            self._render_message_fields(node.message, self.form_layout)
        if self.form_layout:
            self.form_layout.addStretch()
        scroll_area.setWidget(container)
        self.addWidget(scroll_area)
        self.cached_forms[msg_id] = scroll_area
        self.setCurrentWidget(scroll_area)
        self.atualizador_ui.restaurar_estado_foco(self)

    def _render_filename_field(
        self,
        msg: Any,
        msg_name: str,
        node: Any | None = None,
        parent_layout: Any | None = None,
        msg_pai: Any | None = None,
        campo_pai: str | None = None,
    ) -> None:
        from aresta_api.proto.generated import croqui_pb2

        target_layout = parent_layout if parent_layout is not None else self.form_layout

        # Encontra o wrapper (ArquivoSetor, ArquivoGrupo, ArquivoMarkdown) que contém a extensão
        wrapper_msg = msg
        ext_desc: Any | None = None

        if msg_name == "Setor" or msg_name == "Grupo":
            if node and node.parent_node and node.parent_node.parent_node:
                ancestor_node = node.parent_node.parent_node
                ancestor_msg = ancestor_node.message
                if ancestor_msg is not None:
                    resolved_ancestor = ancestor_node._resolve_transparency(ancestor_msg)
                    if (
                        hasattr(resolved_ancestor, "setores_ou_grupos")
                        and node.index_in_repeated is not None
                    ):
                        if 0 <= node.index_in_repeated < len(resolved_ancestor.setores_ou_grupos):
                            sg = resolved_ancestor.setores_ou_grupos[node.index_in_repeated]
                            if (
                                msg_name == "Setor"
                                and hasattr(sg, "HasField")
                                and sg.HasField("setor")
                            ):
                                wrapper_msg = sg.setor
                                ext_desc = croqui_pb2.ArquivoSetor.ext_metadados_arquivo
                            elif (
                                msg_name == "Grupo"
                                and hasattr(sg, "HasField")
                                and sg.HasField("grupo")
                            ):
                                wrapper_msg = sg.grupo
                                ext_desc = croqui_pb2.ArquivoGrupo.ext_metadados_arquivo
                    elif (
                        hasattr(resolved_ancestor, "setores") and node.index_in_repeated is not None
                    ):
                        if 0 <= node.index_in_repeated < len(resolved_ancestor.setores):
                            s = resolved_ancestor.setores[node.index_in_repeated]
                            if msg_name == "Setor":
                                wrapper_msg = s
                                ext_desc = croqui_pb2.ArquivoSetor.ext_metadados_arquivo
        elif msg_name == "ArquivoMarkdown":
            ext_desc = croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo
        elif msg_name == "ArquivoMapas":
            ext_desc = croqui_pb2.ArquivoMapas.ext_metadados_arquivo

        if not ext_desc or (wrapper_msg == msg and msg_name in ("Setor", "Grupo")):
            # Se não achou a extensão ou o wrapper apropriado, não renderiza o campo (acontece em testes isolados)
            return

        campo_desc = croqui_pb2.MetadadosArquivoNoEditor.DESCRIPTOR.fields_by_name["caminho_novo"]
        rotulo_texto = ProtobufWidgetFactory.get_label(campo_desc) + ":"
        row_layout = QHBoxLayout()
        label = QLabel(rotulo_texto)
        label.setStyleSheet("font-weight: bold; color: #555;")

        current_filename = (
            wrapper_msg.Extensions[ext_desc].caminho_novo
            if wrapper_msg.HasExtension(ext_desc)
            else ""
        )

        widget_nome = ProtobufWidgetFactory.create_widget(campo_desc)
        assert isinstance(widget_nome, WidgetCampoNomeArquivo)
        widget_nome.definir_nome_arquivo(current_filename)
        self._aplicar_largura_maxima(widget_nome)
        if not current_filename:
            widget_nome.edit_nome.setPlaceholderText("(nome será gerado automaticamente ao salvar)")

        msg_id = _get_id(wrapper_msg)
        widget_nome.setProperty("protobuf_field", "__filename__")
        widget_nome.setProperty("protobuf_msg_id", msg_id)
        widget_nome.edit_nome.setProperty("protobuf_field", "__filename__")
        widget_nome.edit_nome.setProperty("protobuf_msg_id", msg_id)
        _garantir_filtro_undo_redo(widget_nome.edit_nome)

        if self.widget_editor is not None and hasattr(
            self.widget_editor, "_coletar_todos_arquivos_croqui"
        ):
            widget_nome.definir_provedor_arquivos_existentes(
                self.widget_editor._coletar_todos_arquivos_croqui
            )

        caminho_alvo_wrapper = (
            _resolver_caminho_no_modelo(self.model, wrapper_msg)
            if msg_name == "ArquivoMarkdown"
            else ""
        )
        if caminho_alvo_wrapper:
            widget_nome.setProperty("protobuf_caminho_alvo", caminho_alvo_wrapper)

        def ao_alterar_nome_arquivo(novo_nome: str) -> None:
            if caminho_alvo_wrapper:
                alvo_wrapper = _navegar_alvo_no_modelo(self.model, caminho_alvo_wrapper)
                if alvo_wrapper is None:
                    return
            elif msg_pai is not None and campo_pai and msg_name == "ArquivoMarkdown":
                alvo_wrapper = getattr(msg_pai, campo_pai)
            else:
                alvo_wrapper = wrapper_msg
            old_val = (
                alvo_wrapper.Extensions[ext_desc].caminho_novo
                if alvo_wrapper.HasExtension(ext_desc)
                else ""
            )
            if novo_nome != old_val:
                self.controller.alterar_metadados_caminho_novo(
                    alvo_wrapper, ext_desc, old_val, novo_nome
                )

        widget_nome.nome_alterado.connect(ao_alterar_nome_arquivo)

        row_layout.addWidget(label)
        row_layout.addWidget(widget_nome, 1)

        if target_layout:
            target_layout.addLayout(row_layout)
            line = QFrame()
            line.setFrameShape(QFrame.Shape.HLine)
            line.setFrameShadow(QFrame.Shadow.Sunken)
            target_layout.addWidget(line)
            target_layout.addSpacing(10)

    def _render_message_fields(
        self,
        msg: Any,
        parent_layout: Any,
        extra_path: str | None = None,
        msg_pai: Any | None = None,
        campo_pai: str | None = None,
    ) -> None:
        if not msg:
            return

        options = msg.DESCRIPTOR.GetOptions()
        if options.HasExtension(croqui_pb2.mensagem_formato_na_ui):
            formato_msg = options.Extensions[croqui_pb2.mensagem_formato_na_ui]
            if formato_msg == croqui_pb2.MensagemFormatoUi.ONEOF_CONTEUDO:
                if msg.DESCRIPTOR.name == "ArquivoMarkdown":
                    self._render_filename_field(
                        msg,
                        "ArquivoMarkdown",
                        parent_layout=parent_layout,
                        msg_pai=msg_pai,
                        campo_pai=campo_pai,
                    )
                conteudo_field = msg.DESCRIPTOR.fields_by_name.get("conteudo")
                if conteudo_field:
                    if conteudo_field.type == FieldDescriptor.TYPE_MESSAGE:
                        conteudo_msg = msg.conteudo
                        self._render_message_fields(
                            conteudo_msg,
                            parent_layout,
                            extra_path,
                            msg_pai=msg,
                            campo_pai="conteudo",
                        )
                    else:
                        self._render_field_container(
                            msg,
                            conteudo_field,
                            parent_layout,
                            msg_pai=msg_pai,
                            campo_pai=campo_pai,
                        )
                else:
                    parent_layout.addWidget(
                        QLabel("ERRO: Campo 'conteudo' não encontrado na mensagem ONEOF_CONTEUDO.")
                    )
                return
            elif formato_msg == croqui_pb2.MensagemFormatoUi.MAPA:
                if msg.DESCRIPTOR.name == "MapaNavegacao":
                    btn_nav = QPushButton("Abrir na Aba Navegação")
                    btn_nav.setStyleSheet(
                        "padding: 8px; font-weight: bold; background-color: #2b579a; color: white;"
                    )

                    def ir_para_navegacao() -> None:
                        if self.controller:
                            uri_nav = "page:navegacao"
                            self.controller.set_contexto(uri_nav)
                            if hasattr(self, "model"):
                                self.model.notificar_foco_requisitado(uri_nav)

                    btn_nav.clicked.connect(ir_para_navegacao)
                    parent_layout.addWidget(btn_nav)
                    return

                btn_mapa = QPushButton("Abrir no Editor de Mapas")
                btn_mapa.setStyleSheet(
                    "padding: 8px; font-weight: bold; background-color: #4CAF50; color: white;"
                )

                def go_to_map() -> None:
                    if self.current_node and self.controller:
                        path = "page:mapas/" + get_node_path(self.current_node)
                        if extra_path:
                            path += "/" + extra_path
                        self.controller.set_contexto(path)
                        if hasattr(self, "model"):
                            self.model.notificar_foco_requisitado(path)

                btn_mapa.clicked.connect(go_to_map)
                parent_layout.addWidget(btn_mapa)

                btn_substituir_mapa = QPushButton("Substituir Imagem...")
                btn_substituir_mapa.setStyleSheet(
                    "padding: 8px; font-weight: bold; background-color: #0969da; color: white;"
                )

                def substituir_no_mapa() -> None:
                    if not self.controller:
                        return
                    from editor.core.storage import GerenciadorCaminhos
                    from editor.views.dialogos.dialogo_adicionar_mapa import DialogoAdicionarMapa

                    db_dir = getattr(self.model, "_caminho_db_atual", None) if self.model else None
                    if not db_dir:
                        db_dir = GerenciadorCaminhos().obter_caminho_base_repo()

                    caminho_atual = str(getattr(msg, "caminho_imagem_mapa", "") or "")
                    nome_sugerido = Path(caminho_atual).name if caminho_atual else "novo_mapa.webp"
                    largura_antiga = int(getattr(msg, "largura_mapa", 0) or 0)
                    altura_antiga = int(getattr(msg, "altura_mapa", 0) or 0)
                    qtd_pois = len(getattr(msg, "pontos_de_interesse", []))

                    dialog = DialogoAdicionarMapa(
                        nome_sugerido=nome_sugerido,
                        db_dir=db_dir,
                        model=self.model,
                        parent=self,
                        modo_substituicao_mapa=True,
                        largura_mapa_antiga=largura_antiga,
                        altura_mapa_antiga=altura_antiga,
                        qtd_pois_mapa=qtd_pois,
                    )
                    if dialog.exec() == DialogoAdicionarMapa.DialogCode.Accepted:
                        w_novo, h_novo = dialog.obter_dimensoes_imagem() or (0, 0)
                        self.controller.substituir_imagem_mapa(
                            msg_mapa=msg,
                            caminho_relativo_novo=dialog.obter_caminho_final_relativo(),
                            bytes_novo=dialog.obter_bytes_imagem_processada(),
                            largura_nova=w_novo,
                            altura_nova=h_novo,
                            reescalar_pois=dialog.deve_reescalar_pois(),
                            largura_referencia_pois=largura_antiga,
                            altura_referencia_pois=altura_antiga,
                        )
                        self._mark_dirty()
                        self._notify_tree_changed()

                btn_substituir_mapa.clicked.connect(substituir_no_mapa)
                parent_layout.addWidget(btn_substituir_mapa)
                return
            elif formato_msg == croqui_pb2.MensagemFormatoUi.COORDENADA:
                widget_coord = WidgetMensagemCoordenada(
                    msg,
                    controller=self.controller,
                    model=self.model,
                    parent=self,
                    msg_pai=msg_pai,
                    campo_pai=campo_pai,
                )
                parent_layout.addWidget(widget_coord)
                return

        # Nota explicativa contextual para seções simétricas de páginas (Regras, Explorar, Comunidade)
        if msg.DESCRIPTOR.name == "SecaoPaginas":
            nome_secao_atual = (
                getattr(self.current_node, "name", "") if self.current_node is not None else ""
            )
            notas_secao = {
                "regras": (
                    "Regras — Exibida primeiro no hub do croqui. Se houver apenas o conteúdo base "
                    "(ou apenas 1 subpágina), o app abre o texto diretamente; com mais itens, exibe "
                    "o conteúdo base no topo seguido dos cartões das subpáginas."
                ),
                "explorar": (
                    "Explorar — O conteúdo base aparece no topo da aba Explorar, seguido pelo botão "
                    "do Google Maps e pelos cartões das subpáginas na ordem listada na árvore."
                ),
                "comunidade": (
                    "Comunidade — Se houver apenas o conteúdo base (ou apenas 1 subpágina, sem "
                    "associação local), o app abre o texto diretamente; caso contrário, exibe o "
                    "conteúdo base no topo seguido das subpáginas e da associação local."
                ),
            }
            texto_nota = notas_secao.get(nome_secao_atual)
            if texto_nota:
                frame_nota = QFrame()
                frame_nota.setObjectName("NotaContextualSecaoPaginas")
                frame_nota.setStyleSheet(
                    "QFrame#NotaContextualSecaoPaginas {"
                    " background-color: #eef3f9;"
                    " border: 1px solid #c5d6ec;"
                    " border-radius: 6px;"
                    " padding: 8px 10px;"
                    "}"
                )
                layout_nota = QVBoxLayout(frame_nota)
                layout_nota.setContentsMargins(8, 6, 8, 6)
                lbl_nota = QLabel(texto_nota)
                lbl_nota.setWordWrap(True)
                lbl_nota.setStyleSheet(
                    "color: #1f3b64; font-size: 9pt; border: none; background: transparent;"
                )
                layout_nota.addWidget(lbl_nota)
                parent_layout.addWidget(frame_nota)
                parent_layout.addSpacing(8)

        # Mapeia campos contidos em oneofs para não renderizá-los duplicados
        oneofs = msg.DESCRIPTOR.oneofs
        oneof_fields = set()
        for oneof in oneofs:
            for f in oneof.fields:
                oneof_fields.add(f.name)

        # Coleta campos repetidos de subelementos para renderizar como cartões no rodapé
        campos_cartoes = []
        for field in msg.DESCRIPTOR.fields:
            if field.is_repeated and field.type == FieldDescriptor.TYPE_MESSAGE:
                opts = field.message_type.GetOptions()
                if opts.HasExtension(croqui_pb2.mensagem_formato_na_ui):
                    fmt = opts.Extensions[croqui_pb2.mensagem_formato_na_ui]
                    if fmt in (
                        croqui_pb2.MensagemFormatoUi.SEPARADO,
                        croqui_pb2.MensagemFormatoUi.ONEOF,
                        croqui_pb2.MensagemFormatoUi.ONEOF_CONTEUDO,
                    ):
                        campos_cartoes.append(field)

        # 1. Renderiza os oneofs primeiro
        for oneof in msg.DESCRIPTOR.oneofs:
            self._render_oneof_container(msg, oneof, parent_layout, extra_path)
            parent_layout.addSpacing(10)

        # 2. Segrega os demais campos individuais em principais e avançados
        campos_ocultos_flag = (
            self._flags_experimentais.campos_ocultos_croqui()
            if msg.DESCRIPTOR.name == "Croqui"
            else frozenset()
        )
        campos_principais = []
        campos_avancados = []
        for field in msg.DESCRIPTOR.fields:
            if field.name in oneof_fields or field.name in campos_ocultos_flag:
                continue

            # Filtra campos marcados com formato_na_ui = INVISIVEL
            campo_opts = field.GetOptions()
            if campo_opts.HasExtension(croqui_pb2.formato_na_ui):
                formato_campo = campo_opts.Extensions[croqui_pb2.formato_na_ui]
                if formato_campo == croqui_pb2.CampoFormatoUi.INVISIVEL:
                    continue

            # Ignora sub-mensagens exibidas separadamente ou promovidas de forma transparente na árvore
            if field.type == FieldDescriptor.TYPE_MESSAGE:
                options = field.message_type.GetOptions()
                if options.HasExtension(croqui_pb2.mensagem_formato_na_ui):
                    formato = options.Extensions[croqui_pb2.mensagem_formato_na_ui]
                    if formato in (
                        croqui_pb2.MensagemFormatoUi.SEPARADO,
                        croqui_pb2.MensagemFormatoUi.ONEOF,
                        croqui_pb2.MensagemFormatoUi.TRANSPARENTE,
                    ):
                        continue

            if field.containing_oneof:
                continue

            if _eh_campo_avancado(field):
                campos_avancados.append(field)
            else:
                campos_principais.append(field)

        # Garante que o campo de foto de capa fique no topo absoluto dos campos principais
        campos_principais.sort(key=lambda f: 0 if f.name == "caminho_imagem_capa" else 1)

        # 3. Renderiza os campos principais
        for field in campos_principais:
            if field.is_repeated:
                self._render_repeated_field(msg, field, parent_layout, extra_path)
            else:
                self._render_field_container(
                    msg, field, parent_layout, extra_path, msg_pai_traducao=msg_pai
                )
            parent_layout.addSpacing(10)

        # 4. Renderiza seção de campos avançados (se houver)
        if campos_avancados:
            total_avancados = len(campos_avancados)
            preenchidos_avancados = sum(
                1 for f in campos_avancados if _campo_esta_preenchido(msg, f)
            )
            secao_avancada = WidgetSecaoAvancada(
                total_campos=total_avancados,
                campos_preenchidos=preenchidos_avancados,
                iniciar_expandido=self.obter_estado_avancado_expandido(),
                ao_alternar_expansao=self.definir_estado_avancado_expandido,
                parent=self,
            )
            parent_layout.addWidget(secao_avancada)
            for field in campos_avancados:
                if field.is_repeated:
                    self._render_repeated_field(
                        msg, field, secao_avancada.content_layout, extra_path
                    )
                else:
                    self._render_field_container(
                        msg,
                        field,
                        secao_avancada.content_layout,
                        extra_path,
                        msg_pai_traducao=msg_pai,
                    )
                secao_avancada.content_layout.addSpacing(10)
            parent_layout.addSpacing(10)

        # 5. Renderiza cartões no rodapé para coleções repetidas de sub-elementos da árvore
        if campos_cartoes:
            parent_layout.addSpacing(10)
            for field in campos_cartoes:
                self._renderizar_cartao_subelementos(msg, field, parent_layout)
                parent_layout.addSpacing(8)

        # 6. Se for uma Escalada, renderiza a seção integrada de Betas Aprovados e Revisão
        if msg.DESCRIPTOR.name == "Escalada":
            parent_layout.addSpacing(10)
            self._renderizar_secao_betas_escalada(msg, parent_layout)

    def _renderizar_secao_betas_escalada(self, msg: Any, parent_layout: Any) -> None:
        """Renderiza a seção de betas aprovados (com suporte a adição/edição manual) e atalho para Revisão de Betas."""
        from aresta_api.proto.generated import beta_pb2

        card = QFrame()
        card.setObjectName("SecaoBetasEscalada")
        card.setFrameShape(QFrame.Shape.StyledPanel)
        card.setStyleSheet("""
            QFrame#SecaoBetasEscalada {
                background-color: #f8f9fa;
                border: 1px solid #dcdcdc;
                border-radius: 6px;
                padding: 8px;
            }
        """)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(6)
        parent_layout.addWidget(card)

        def recarregar_secao() -> None:
            while card_layout.count():
                item = card_layout.takeAt(0)
                if item is None:
                    continue
                w = item.widget()
                if w:
                    w.hide()
                    w.setParent(None)
                    w.deleteLater()
                else:
                    sub_layout = item.layout()
                    if sub_layout is not None:
                        limpador = QWidget()
                        limpador.hide()
                        limpador.setLayout(sub_layout)
                        limpador.deleteLater()

            lbl_titulo = QLabel("🎬 Betas e Relatos da Escalada")
            lbl_titulo.setStyleSheet(
                "font-weight: bold; font-size: 10pt; color: #2b579a; border: none; background: transparent;"
            )
            card_layout.addWidget(lbl_titulo)

            esc_uid = str(getattr(msg, "uid", "") or "")
            qtd_aprovados = len(getattr(msg, "betas", []))
            qtd_nao_revisados = 0
            qtd_nao_scorados = 0
            qtd_rejeitados = 0
            if self.model and esc_uid:
                raiz = self.model.obter_croqui_readonly()
                for cur_esc in raiz.curadoria_betas.conteudo.escaladas:
                    if cur_esc.escalada_uid == esc_uid:
                        qtd_nao_revisados = len(cur_esc.betas_nao_revisados)
                        qtd_nao_scorados = len(cur_esc.betas_nao_scorados)
                        qtd_rejeitados = len(cur_esc.betas_rejeitados)
                        break

            lbl_resumo = QLabel(
                f"{qtd_aprovados} aprovado(s) • {qtd_nao_revisados} aguardando revisão • "
                f"{qtd_nao_scorados} não scorado(s) • {qtd_rejeitados} rejeitado(s)"
            )
            lbl_resumo.setObjectName("LabelResumoBetasEscalada")
            lbl_resumo.setStyleSheet(
                "color: #555; font-size: 9pt; border: none; background: transparent;"
            )
            card_layout.addWidget(lbl_resumo)

            for idx, beta_item in enumerate(getattr(msg, "betas", [])):
                linha = QHBoxLayout()
                combo_fonte = ComboBoxSemScroll()
                combo_fonte.setObjectName(f"ComboFonteBeta_{idx}")
                for rotulo_fonte, enum_fonte in (
                    ("YouTube", int(beta_pb2.FonteMidia.YOUTUBE)),
                    ("Instagram", int(beta_pb2.FonteMidia.INSTAGRAM)),
                    ("Blog", int(beta_pb2.FonteMidia.BLOG)),
                    ("TikTok", int(beta_pb2.FonteMidia.TIKTOK)),
                    ("Facebook", int(beta_pb2.FonteMidia.FACEBOOK)),
                    ("Twitter", int(beta_pb2.FonteMidia.TWITTER)),
                    ("Reddit", int(beta_pb2.FonteMidia.REDDIT)),
                    ("Outro UGC", int(beta_pb2.FonteMidia.OUTRO_UGC)),
                ):
                    combo_fonte.addItem(rotulo_fonte, enum_fonte)
                idx_combo = combo_fonte.findData(int(beta_item.fonte))
                if idx_combo >= 0:
                    combo_fonte.setCurrentIndex(idx_combo)

                edit_titulo = QLineEdit(str(beta_item.titulo or ""))
                edit_titulo.setObjectName(f"EditTituloBeta_{idx}")
                edit_titulo.setPlaceholderText("Título do beta/vídeo/post")

                edit_url = QLineEdit(str(beta_item.url or ""))
                edit_url.setObjectName(f"EditUrlBeta_{idx}")
                edit_url.setPlaceholderText("https://...")

                btn_rem = QPushButton("✕")
                btn_rem.setObjectName(f"BtnRemoverBeta_{idx}")
                btn_rem.setFixedWidth(28)

                def _make_alterar_fonte(i: int = idx, cb: Any = combo_fonte) -> Callable[[], None]:
                    def _on_fonte() -> None:
                        if not self.controller:
                            return
                        b_alvo = getattr(msg, "betas")[i]
                        nova_fonte = int(cb.currentData())
                        if int(b_alvo.fonte) != nova_fonte:
                            self.controller.alterar_campo(b_alvo, "fonte", nova_fonte)

                    return _on_fonte

                def _make_alterar_titulo(
                    i: int = idx, ed: QLineEdit = edit_titulo
                ) -> Callable[[], None]:
                    def _on_titulo() -> None:
                        if not self.controller:
                            return
                        b_alvo = getattr(msg, "betas")[i]
                        novo_txt = ed.text().strip()
                        if str(b_alvo.titulo) != novo_txt:
                            self.controller.alterar_campo(b_alvo, "titulo", novo_txt)

                    return _on_titulo

                def _make_alterar_url(i: int = idx, ed: QLineEdit = edit_url) -> Callable[[], None]:
                    def _on_url() -> None:
                        if not self.controller:
                            return
                        b_alvo = getattr(msg, "betas")[i]
                        nova_u = ed.text().strip()
                        if str(b_alvo.url) != nova_u:
                            self.controller.alterar_campo(b_alvo, "url", nova_u)

                    return _on_url

                def _make_remover(i: int = idx) -> Callable[[], None]:
                    def _on_rem() -> None:
                        if not self.controller:
                            return
                        b_alvo = getattr(msg, "betas")[i]
                        self.controller.remover_repeated(msg, "betas", i, b_alvo)
                        recarregar_secao()

                    return _on_rem

                combo_fonte.currentIndexChanged.connect(_make_alterar_fonte())
                edit_titulo.editingFinished.connect(_make_alterar_titulo())
                edit_url.editingFinished.connect(_make_alterar_url())
                btn_rem.clicked.connect(_make_remover())

                linha.addWidget(combo_fonte)
                linha.addWidget(edit_titulo, 1)
                linha.addWidget(edit_url, 2)
                linha.addWidget(btn_rem)
                card_layout.addLayout(linha)

            botoes_layout = QHBoxLayout()
            btn_add_manual = QPushButton("+ Adicionar Beta Manual")
            btn_add_manual.setObjectName("BtnAdicionarBetaManual")
            btn_add_manual.setStyleSheet(Icones.QSS_BOTAO_RODAPE_ADICIONAR)
            btn_add_manual.setCursor(Qt.CursorShape.PointingHandCursor)

            def on_add_manual() -> None:
                if not self.controller:
                    return
                novo_beta = beta_pb2.MidiaBeta(fonte=beta_pb2.FonteMidia.YOUTUBE)
                self.controller.adicionar_repeated(
                    msg, "betas", len(getattr(msg, "betas")), novo_beta
                )
                recarregar_secao()

            btn_add_manual.clicked.connect(on_add_manual)

            btn_abrir_revisao = QPushButton("🔍 Abrir na Revisão de Betas")
            btn_abrir_revisao.setObjectName("BtnAbrirRevisaoBetas")
            btn_abrir_revisao.setStyleSheet(
                "padding: 6px 12px; font-weight: bold; background-color: #0969da; color: white; border-radius: 4px;"
            )
            btn_abrir_revisao.setCursor(Qt.CursorShape.PointingHandCursor)

            def on_abrir_revisao() -> None:
                uid_esc = str(getattr(msg, "uid", "") or "")
                destino = f"page:betas/{uid_esc}" if uid_esc else "page:betas"
                if self.controller:
                    self.controller.set_contexto(destino)
                if self.model:
                    self.model.notificar_foco_requisitado(destino)

            btn_abrir_revisao.clicked.connect(on_abrir_revisao)

            botoes_layout.addWidget(btn_add_manual)
            botoes_layout.addWidget(btn_abrir_revisao)
            botoes_layout.addStretch()
            card_layout.addLayout(botoes_layout)

        recarregar_secao()

    def _renderizar_cartao_subelementos(self, msg: Any, field: Any, parent_layout: Any) -> None:
        """Renderiza um cartão contextual e de ação rápida no rodapé para coleções de subelementos."""
        import re

        from editor.views.protobuf_widget_factory import ProtobufWidgetFactory

        card = QFrame()
        card.setFrameShape(QFrame.Shape.StyledPanel)
        card.setStyleSheet("""
            QFrame {
                background-color: #f8f9fa;
                border: 1px solid #dcdcdc;
                border-radius: 6px;
                padding: 8px;
            }
        """)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 10, 12, 10)
        card_layout.setSpacing(2)

        titulo_colecao = ProtobufWidgetFactory.get_label(field)
        container = getattr(msg, field.name, [])
        total_itens = len(container)

        lbl_titulo = QLabel(titulo_colecao)
        lbl_titulo.setStyleSheet(
            "font-weight: bold; font-size: 10pt; color: #2b579a; border: none; background: transparent;"
        )

        texto_contador = (
            f"{total_itens} item cadastrado"
            if total_itens == 1
            else f"{total_itens} itens cadastrados"
        )
        lbl_contador = QLabel(texto_contador)
        lbl_contador.setStyleSheet(
            "color: #666; font-size: 9pt; border: none; background: transparent;"
        )

        card_layout.addWidget(lbl_titulo)
        card_layout.addWidget(lbl_contador)
        card_layout.addSpacing(6)

        self.card_containers[(_get_id(msg), field.name)] = (lbl_contador, msg, field)

        # Determina o rótulo amigável do botão de adição
        if field.name == "subpaginas" and msg.DESCRIPTOR.name == "SecaoPaginas":
            label_tipo = "Subpágina"
        elif hasattr(field, "message_type") and field.message_type:
            nome_tipo = field.message_type.name
            if nome_tipo.startswith("Arquivo") and len(nome_tipo) > 7:
                nome_tipo = nome_tipo[7:]
            opts_msg = field.message_type.GetOptions()
            if opts_msg.HasExtension(croqui_pb2.mensagem_texto_na_ui):
                label_tipo = opts_msg.Extensions[croqui_pb2.mensagem_texto_na_ui]
            elif nome_tipo == "SetorOuGrupo":
                label_tipo = "Setor ou Grupo"
            else:
                label_tipo = re.sub(
                    r"(?<=[a-z\u00e0-\u00fa])(?=[A-Z\u00c0-\u00da])", " ", nome_tipo
                )
        else:
            label_tipo = titulo_colecao

        btn_adicionar = QPushButton(f"+ Adicionar {label_tipo}")
        btn_adicionar.setStyleSheet(Icones.QSS_BOTAO_RODAPE_ADICIONAR)
        btn_adicionar.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        btn_adicionar.setCursor(Qt.CursorShape.PointingHandCursor)

        caminho_alvo_dono = _resolver_caminho_no_modelo(self.model, msg)

        def on_adicionar_clicado() -> None:
            dono_atual = (
                _navegar_alvo_no_modelo(self.model, caminho_alvo_dono) if caminho_alvo_dono else msg
            )
            if dono_atual is None:
                return
            if self.widget_editor:
                self.widget_editor.executar_adicionar_subelemento(dono_atual, field.name)
            elif self.controller:
                idx = len(getattr(dono_atual, field.name))
                msg_class = GetMessageClass(field.message_type)
                self.controller.adicionar_repeated(dono_atual, field.name, idx, msg_class())

        btn_adicionar.clicked.connect(on_adicionar_clicado)
        card_layout.addWidget(btn_adicionar, 0, Qt.AlignmentFlag.AlignLeft)

        parent_layout.addWidget(card)

    def _render_oneof_container(
        self, msg: Any, oneof: Any, parent_layout: Any, extra_path: str | None = None
    ) -> None:
        container = QWidget()
        container_layout = QVBoxLayout(container)
        container_layout.setContentsMargins(0, 0, 0, 0)
        parent_layout.addWidget(container)
        self.field_containers[(_get_id(msg), oneof.name)] = (
            container_layout,
            container,
            oneof,
            msg,
        )
        self._render_oneof_inner(msg, oneof, container_layout, container, extra_path)

    def _render_oneof_inner(
        self, msg: Any, oneof: Any, layout: Any, container: Any, extra_path: str | None = None
    ) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget:
                for w_md in widget.findChildren(WidgetEditorMarkdown):
                    w_md.temporizador.descartar()
                for btn_trad in widget.findChildren(BotaoTraducoesInline):
                    btn_trad.encerrar_recursos()
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
            elif item.layout():
                layout_cleaner = QWidget()
                layout_cleaner.hide()
                layout_cleaner.setLayout(item.layout())
                layout_cleaner.deleteLater()

        header_layout = QHBoxLayout()

        # Rótulo amigável para o oneof
        oneof_label = QLabel(oneof.name.replace("_", " ").capitalize())
        oneof_label.setStyleSheet("font-weight: bold; font-size: 10pt; color: #2b579a;")
        header_layout.addWidget(oneof_label)

        combo = ComboBoxSemScroll()
        combo.addItem("Não selecionado", None)
        for f in oneof.fields:
            label = ProtobufWidgetFactory.get_label(f)
            combo.addItem(label, f.name)

        # Define seleção atual
        active_field_name = msg.WhichOneof(oneof.name)
        if active_field_name:
            idx = combo.findData(active_field_name)
            if idx >= 0:
                combo.setCurrentIndex(idx)
        else:
            combo.setCurrentIndex(0)

        header_layout.addWidget(combo)
        layout.addLayout(header_layout)

        # Conecta sinal de mudança do combobox do oneof
        def make_on_oneof_changed(
            o: Any = oneof, c: Any = combo, m: Any = msg
        ) -> Callable[[], None]:
            def on_oneof_changed() -> None:
                selected_field_name = c.currentData()
                current_active = m.WhichOneof(o.name)
                if selected_field_name == current_active:
                    return

                self.forcar_consolidacao_pendente()

                nome_antigo = current_active
                valor_antigo = None
                if nome_antigo:
                    m.DESCRIPTOR.fields_by_name[nome_antigo]
                    valor_antigo = getattr(m, nome_antigo)

                nome_novo = selected_field_name
                valor_novo = None
                if nome_novo:
                    f_novo = m.DESCRIPTOR.fields_by_name[nome_novo]
                    if f_novo.type == FieldDescriptor.TYPE_MESSAGE:
                        msg_class = GetMessageClass(f_novo.message_type)
                        valor_novo = msg_class()
                        self.inicializar_oneofs(valor_novo)
                    else:
                        valor_novo = f_novo.default_value

                self.controller.alterar_oneof(
                    m, o.name, nome_antigo, valor_antigo, nome_novo, valor_novo
                )

                self._mark_dirty()
                self._notify_tree_changed()
                self._render_oneof_inner(m, o, layout, container, extra_path)

            return on_oneof_changed

        combo.currentIndexChanged.connect(make_on_oneof_changed())

        # Renderiza inline o campo ativo do oneof
        if active_field_name:
            f = msg.DESCRIPTOR.fields_by_name[active_field_name]
            if f.type == FieldDescriptor.TYPE_MESSAGE:
                sub_msg = getattr(msg, active_field_name)

                # Borda externa delimitando a sub-mensagem inline
                frame = QFrame()
                frame.setObjectName("SubMessageFrame")
                frame.setStyleSheet("""
                    QFrame#SubMessageFrame {
                        border: 1.5px solid #2b579a;
                        border-radius: 6px;
                        background-color: #fdfdfd;
                    }
                """)
                frame_layout = QVBoxLayout(frame)
                frame_layout.setContentsMargins(10, 10, 10, 10)
                frame_layout.setSpacing(6)

                self._render_message_fields(
                    sub_msg,
                    frame_layout,
                    extra_path,
                    msg_pai=msg,
                    campo_pai=active_field_name,
                )
                layout.addWidget(frame)
            else:
                opts = f.GetOptions()
                is_markdown = False
                if opts.HasExtension(croqui_pb2.mime_type):
                    is_markdown = opts.Extensions[croqui_pb2.mime_type] == "text/markdown"
                if (
                    opts.HasExtension(croqui_pb2.conteudo_markdown)
                    and opts.Extensions[croqui_pb2.conteudo_markdown]
                ):
                    is_markdown = True

                if is_markdown:
                    widget = WidgetEditorMarkdown(msg, f, self, parent=self)
                    layout.addWidget(widget)
                else:
                    widget = ProtobufWidgetFactory.create_widget(f)
                    self._setup_primitive_widget(widget, msg, f)
                    layout.addWidget(widget)

    def _render_field_container(
        self,
        msg: Any,
        field: Any,
        parent_layout: Any,
        extra_path: str | None = None,
        msg_pai: Any | None = None,
        campo_pai: str | None = None,
        msg_pai_traducao: Any | None = None,
    ) -> None:
        container = QWidget()
        container_layout = QVBoxLayout(container)
        container_layout.setContentsMargins(0, 0, 0, 0)
        parent_layout.addWidget(container)
        self.field_containers[(_get_id(msg), field.name)] = (
            container_layout,
            container,
            field,
            msg,
        )
        self._render_field_inner(
            msg,
            field,
            container_layout,
            container,
            extra_path,
            msg_pai=msg_pai,
            campo_pai=campo_pai,
            msg_pai_traducao=msg_pai_traducao,
        )

    def _render_field_inner(
        self,
        msg: Any,
        field: Any,
        layout: Any,
        container: Any,
        extra_path: str | None = None,
        msg_pai: Any | None = None,
        campo_pai: str | None = None,
        msg_pai_traducao: Any | None = None,
    ) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget:
                for btn_trad in widget.findChildren(BotaoTraducoesInline):
                    btn_trad.encerrar_recursos()
                widget.hide()  # Impede que o widget pisque como uma janela top-level no Windows ao perder o pai
                widget.setParent(None)
                widget.deleteLater()
            elif item.layout():
                layout_cleaner = QWidget()
                layout_cleaner.hide()
                layout_cleaner.setLayout(item.layout())
                layout_cleaner.deleteLater()

        # Filtra campos marcados como INVISIVEL
        campo_opts = field.GetOptions()
        if campo_opts.HasExtension(croqui_pb2.formato_na_ui):
            if (
                campo_opts.Extensions[croqui_pb2.formato_na_ui]
                == croqui_pb2.CampoFormatoUi.INVISIVEL
            ):
                return

        # Cria o card (QFrame) que envolve o campo
        card = QFrame()
        card.setObjectName("CardCampo")
        card.setStyleSheet("""
            QFrame#CardCampo {
                border: 1px solid #e0e0e0;
                border-radius: 4px;
                background-color: #ffffff;
                padding: 4px;
            }
        """)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(8, 6, 8, 6)
        card_layout.setSpacing(4)

        header_layout = QHBoxLayout()

        label_text = ProtobufWidgetFactory.get_label(field)
        label_widget = QLabel(label_text)
        label_widget.setStyleSheet("font-weight: bold; color: #333333;")
        header_layout.addWidget(label_widget)

        tooltip = ProtobufWidgetFactory.get_tooltip(field)
        if tooltip:
            desc_label = QLabel(tooltip)
            desc_label.setStyleSheet("color: #666666; font-size: 8pt; font-style: italic;")
            desc_label.setWordWrap(True)
        else:
            desc_label = None

        header_layout.addStretch()
        if field.type != FieldDescriptor.TYPE_MESSAGE and self.model is not None:
            pai_trad = msg_pai if msg_pai is not None else msg_pai_traducao
            caminho_trad = extra_path or (
                getattr(self.current_node, "name", "") if self.current_node is not None else ""
            )
            chave_trad = resolver_chave_traducao_campo(
                self.model.obter_croqui_readonly(),
                msg,
                field.name,
                msg_pai=pai_trad,
                caminho_extra=caminho_trad,
            )
            if chave_trad is not None:

                def _obter_texto_traducao(c: ChaveCampoTraduzivel = chave_trad) -> str:
                    return self._obter_texto_original_chave(c)

                botao_trad = BotaoTraducoesInline(
                    model=self.model,
                    uid=chave_trad.uid,
                    campo=chave_trad.campo,
                    obter_texto_original=_obter_texto_traducao,
                    contexto_legivel=chave_trad.contexto_legivel,
                    habilitar_acp=self._flags_experimentais.acp,
                    ao_solicitar_traducao_ia=self._ao_solicitar_traducao_ia,
                    parent=card,
                )
                header_layout.addWidget(botao_trad)
        card_layout.addLayout(header_layout)
        if desc_label:
            card_layout.addWidget(desc_label)

        if field.type == FieldDescriptor.TYPE_MESSAGE:
            sub_msg = getattr(msg, field.name)

            new_path = f"{extra_path}/{field.name}" if extra_path else field.name

            # Resolução de transparência inline para campos ONEOF_CONTEUDO e INLINE
            options = field.message_type.GetOptions()
            if options.HasExtension(croqui_pb2.mensagem_formato_na_ui):
                formato = options.Extensions[croqui_pb2.mensagem_formato_na_ui]
                if formato == croqui_pb2.MensagemFormatoUi.ONEOF_CONTEUDO:
                    conteudo_desc = sub_msg.DESCRIPTOR.fields_by_name.get("conteudo")
                    if (
                        conteudo_desc is not None
                        and conteudo_desc.type == FieldDescriptor.TYPE_MESSAGE
                        and sub_msg.HasField("conteudo")
                    ):
                        sub_msg = sub_msg.conteudo
                        new_path += "/conteudo"
                elif formato == croqui_pb2.MensagemFormatoUi.INLINE:
                    # Renderiza os campos da mensagem inline diretamente no layout sem moldura redundante
                    self._render_message_fields(
                        sub_msg,
                        layout,
                        new_path,
                        msg_pai=msg,
                        campo_pai=field.name,
                    )
                    return

            frame = QFrame()
            frame.setObjectName("SubMessageFrame")
            frame.setStyleSheet("""
                QFrame#SubMessageFrame {
                    border: 1.5px solid #2b579a;
                    border-radius: 6px;
                    background-color: #fdfdfd;
                }
            """)
            frame_layout = QVBoxLayout(frame)
            frame_layout.setContentsMargins(10, 10, 10, 10)
            frame_layout.setSpacing(6)

            self._render_message_fields(
                sub_msg,
                frame_layout,
                new_path,
                msg_pai=msg,
                campo_pai=field.name,
            )
            card_layout.addWidget(frame)
        else:
            opts = field.GetOptions()
            is_markdown = False
            if opts.HasExtension(croqui_pb2.mime_type):
                is_markdown = opts.Extensions[croqui_pb2.mime_type] == "text/markdown"
            if (
                opts.HasExtension(croqui_pb2.conteudo_markdown)
                and opts.Extensions[croqui_pb2.conteudo_markdown]
            ):
                is_markdown = True

            if is_markdown:
                widget = WidgetEditorMarkdown(
                    msg, field, self, parent=self, msg_pai=msg_pai, campo_pai=campo_pai
                )
                card_layout.addWidget(widget)
            else:
                widget = ProtobufWidgetFactory.create_widget(field)
                self._aplicar_largura_maxima(widget)
                self._setup_primitive_widget(widget, msg, field)
                card_layout.addWidget(widget)

        layout.addWidget(card)

    def _aplicar_largura_maxima(self, widget: QWidget) -> None:
        """Aplica largura máxima a widgets primitivos para não ocupar a tela inteira."""
        if isinstance(widget, (QSpinBox, QDoubleSpinBox)):
            widget.setMaximumWidth(150)
        elif isinstance(widget, QComboBox):
            widget.setMaximumWidth(200)
        elif isinstance(widget, QCheckBox):
            widget.setMaximumWidth(200)
        elif isinstance(widget, QLineEdit):
            _garantir_filtro_undo_redo(widget)
            widget.setMaximumWidth(450)

    def _render_repeated_field(
        self, msg: Any, field: Any, parent_layout: Any, extra_path: str | None = None
    ) -> None:
        new_path = f"{extra_path}/{field.name}" if extra_path else field.name
        container_widget = ContainerRepeatedWidget(msg, field, self, extra_path=new_path)
        parent_layout.addWidget(container_widget)

    def _obter_has_field(self, msg: Any, field_name: str) -> bool:
        try:
            return bool(msg.HasField(field_name))
        except (ValueError, AttributeError):
            return bool(getattr(msg, field_name, None))

    def _setup_primitive_widget(self, widget: Any, msg: Any, field: Any) -> None:
        widget.setProperty("protobuf_field", field.name)
        widget.setProperty("protobuf_msg_id", _get_id(msg))
        self._aplicar_largura_maxima(widget)

        has_val = self._obter_has_field(msg, field.name)

        widget.blockSignals(True)
        try:
            if isinstance(widget, QLineEdit):
                _garantir_filtro_undo_redo(widget)
                _garantir_filtro_sessao_foco(widget)
                if has_val:
                    val = getattr(msg, field.name)
                    widget.setText(str(val) if val is not None else "")
                else:
                    widget.setText("")
            elif isinstance(widget, QSpinBox):
                if has_val:
                    widget.setValue(getattr(msg, field.name))
                else:
                    widget.setValue(ProtobufWidgetFactory.VALOR_INTEIRO_NULO)
            elif isinstance(widget, QDoubleSpinBox):
                if has_val:
                    widget.setValue(getattr(msg, field.name))
            elif isinstance(widget, QCheckBox):
                if has_val:
                    widget.setChecked(getattr(msg, field.name))
            elif isinstance(widget, QComboBox):
                indice_nulo = -1 if widget.placeholderText() else 0
                if has_val:
                    val = getattr(msg, field.name)
                    target_idx = -1
                    for i in range(widget.count()):
                        item_data = widget.itemData(i)
                        if type(item_data) == type(val) and item_data == val:
                            target_idx = i
                            break
                    if target_idx >= 0:
                        widget.setCurrentIndex(target_idx)
                    else:
                        idx = widget.findData(val)
                        widget.setCurrentIndex(idx if idx >= 0 else indice_nulo)
                else:
                    widget.setCurrentIndex(indice_nulo)
            elif isinstance(widget, WidgetCampoCoordenadaE7):
                if has_val:
                    widget.definir_valor_e7(getattr(msg, field.name))
                else:
                    widget.definir_valor_e7(None)
                if hasattr(msg, "latitude") and hasattr(msg, "longitude"):
                    if field.name == "latitude" and self._obter_has_field(msg, "longitude"):
                        widget.definir_longitude_contexto(msg.longitude)
                    elif field.name == "longitude" and self._obter_has_field(msg, "latitude"):
                        widget.definir_latitude_contexto(msg.latitude)
            elif isinstance(widget, WidgetCampoImagem):
                widget.model = self.model
                if has_val:
                    widget.definir_caminho_atual(getattr(msg, field.name))
                else:
                    widget.definir_caminho_atual("")
        finally:
            widget.blockSignals(False)

        if isinstance(widget, QLineEdit):

            def make_on_changed(
                w: Any = widget, m: Any = msg, f: Any = field
            ) -> Callable[..., None]:
                def on_changed() -> None:
                    val_antigo = getattr(m, f.name) if self._obter_has_field(m, f.name) else None
                    text = w.text()
                    if f.type in (FieldDescriptor.TYPE_FLOAT, FieldDescriptor.TYPE_DOUBLE):
                        if text.strip() == "":
                            val_novo = None
                        else:
                            try:
                                val_novo = float(text.strip())
                            except ValueError:
                                return
                    else:
                        val_novo = text if text != "" else None

                    if val_antigo != val_novo:
                        session_id = w.property("_session_id")
                        self.controller.alterar_primitivo(
                            m,
                            f.name,
                            val_antigo,
                            val_novo,
                            pode_mesclar=True,
                            session_id=session_id,
                        )
                        self._mark_dirty()
                        self._notify_tree_changed()

                return on_changed

            widget.textChanged.connect(make_on_changed())

        elif isinstance(widget, QSpinBox):

            def make_on_changed(
                w: Any = widget, m: Any = msg, f: Any = field
            ) -> Callable[..., None]:
                def on_changed(new_val: Any = None) -> None:
                    val_antigo = getattr(m, f.name) if self._obter_has_field(m, f.name) else None
                    val_novo = (
                        None if new_val == ProtobufWidgetFactory.VALOR_INTEIRO_NULO else new_val
                    )
                    if val_antigo != val_novo:
                        self.controller.alterar_primitivo(
                            m, f.name, val_antigo, val_novo, pode_mesclar=True
                        )
                        self._mark_dirty()
                        self._notify_tree_changed()

                return on_changed

            widget.valueChanged.connect(make_on_changed())

        elif isinstance(widget, QDoubleSpinBox):

            def make_on_changed(
                w: Any = widget, m: Any = msg, f: Any = field
            ) -> Callable[..., None]:
                def on_changed(new_val: Any = None) -> None:
                    val_antigo = getattr(m, f.name) if self._obter_has_field(m, f.name) else None
                    if val_antigo != new_val:
                        self.controller.alterar_primitivo(
                            m, f.name, val_antigo, new_val, pode_mesclar=True
                        )
                        self._mark_dirty()
                        self._notify_tree_changed()

                return on_changed

            widget.valueChanged.connect(make_on_changed())

        elif isinstance(widget, QCheckBox):

            def make_on_changed(
                w: Any = widget, m: Any = msg, f: Any = field
            ) -> Callable[..., None]:
                def on_changed(checked: bool) -> None:
                    val_antigo = getattr(m, f.name) if self._obter_has_field(m, f.name) else None
                    if val_antigo != checked:
                        self.controller.alterar_primitivo(m, f.name, val_antigo, checked)
                        self._mark_dirty()
                        self._notify_tree_changed()

                return on_changed

            widget.toggled.connect(make_on_changed())

        elif isinstance(widget, QComboBox):

            def make_on_changed(
                w: Any = widget, m: Any = msg, f: Any = field
            ) -> Callable[..., None]:
                def on_changed() -> None:
                    new_val = w.currentData()
                    val_antigo = getattr(m, f.name) if self._obter_has_field(m, f.name) else None
                    if val_antigo != new_val:
                        if (
                            f.name == "idioma_original"
                            and getattr(f.containing_type, "name", "") == "Croqui"
                            and isinstance(new_val, str)
                            and new_val.strip()
                            and hasattr(self.model, "obter_traducoes_em_memoria")
                        ):
                            from editor.core.traducoes_croqui import (
                                obter_traducoes_conflitantes_idioma_original,
                                rotulo_idioma,
                            )
                            from editor.views.dialogos_mensagem import BotaoPadrao, confirmar_acao

                            conflitantes = obter_traducoes_conflitantes_idioma_original(
                                new_val, self.model.obter_traducoes_em_memoria()
                            )
                            if conflitantes:
                                qtd_entradas = sum(
                                    len(campos)
                                    for entidades in conflitantes.values()
                                    for campos in entidades.values()
                                )
                                rotulo = rotulo_idioma(new_val)
                                resposta = confirmar_acao(
                                    self,
                                    "Alterar idioma original",
                                    f"O croqui já possui {qtd_entradas} tradução(ões) em {rotulo}.\n\n"
                                    f"Ao definir {rotulo} como idioma original, essas traduções serão "
                                    "removidas da memória (você poderá reverter com Ctrl+Z).\n\n"
                                    "Deseja continuar?",
                                    botoes=BotaoPadrao.Yes | BotaoPadrao.No,
                                    botao_padrao=BotaoPadrao.No,
                                    executor=self._executor_confirmacao_idioma,
                                )
                                if resposta != BotaoPadrao.Yes:
                                    w.blockSignals(True)
                                    try:
                                        idx_ant = w.findData(val_antigo) if val_antigo else -1
                                        w.setCurrentIndex(
                                            idx_ant
                                            if idx_ant >= 0
                                            else (-1 if w.placeholderText() else 0)
                                        )
                                    finally:
                                        w.blockSignals(False)
                                    return
                        self.controller.alterar_primitivo(m, f.name, val_antigo, new_val)
                        self._mark_dirty()
                        self._notify_tree_changed()

                return on_changed

            widget.currentIndexChanged.connect(make_on_changed())

        elif isinstance(widget, WidgetCampoCoordenadaE7):

            def make_on_changed(
                w: Any = widget, m: Any = msg, f: Any = field
            ) -> Callable[..., None]:
                def on_changed(new_val_e7: int | None) -> None:
                    val_antigo = getattr(m, f.name) if self._obter_has_field(m, f.name) else None
                    if val_antigo != new_val_e7:
                        self.controller.alterar_primitivo(
                            m, f.name, val_antigo, new_val_e7, pode_mesclar=True
                        )
                        self._mark_dirty()
                        self._notify_tree_changed()

                return on_changed

            widget.valor_alterado_e7.connect(make_on_changed())

            def make_on_par_coords(
                w: Any = widget, m: Any = msg, f: Any = field
            ) -> Callable[[int, int], None]:
                def on_par(lat_e7: int, lon_e7: int) -> None:
                    if hasattr(m, "latitude") and hasattr(m, "longitude"):
                        lat_antiga = m.latitude if self._obter_has_field(m, "latitude") else None
                        lon_antiga = m.longitude if self._obter_has_field(m, "longitude") else None
                        if lat_antiga != lat_e7:
                            self.controller.alterar_primitivo(
                                m, "latitude", lat_antiga, lat_e7, pode_mesclar=True
                            )
                        if lon_antiga != lon_e7:
                            self.controller.alterar_primitivo(
                                m, "longitude", lon_antiga, lon_e7, pode_mesclar=True
                            )
                        self._mark_dirty()
                        self._notify_tree_changed()

                return on_par

            widget.ao_receber_par_coordenadas = make_on_par_coords()

        elif isinstance(widget, WidgetCampoImagem):

            def make_on_imagem_alterada(
                w: Any = widget, m: Any = msg, f: Any = field
            ) -> Callable[[str, bytes], None]:
                def on_alterada(caminho_novo: str, bytes_novos: bytes) -> None:
                    caminho_antigo = (
                        getattr(m, f.name) if self._obter_has_field(m, f.name) else None
                    )
                    bytes_antigo = (
                        self.model.obter_bytes_imagem(caminho_antigo)
                        if (self.model and caminho_antigo)
                        else None
                    )
                    self.controller.alterar_campo_imagem(
                        m, f.name, caminho_antigo, bytes_antigo, caminho_novo, bytes_novos
                    )
                    self._mark_dirty()
                    self._notify_tree_changed()

                return on_alterada

            widget.imagem_alterada.connect(make_on_imagem_alterada())

            def make_on_imagem_removida(
                w: Any = widget, m: Any = msg, f: Any = field
            ) -> Callable[[], None]:
                def on_removida() -> None:
                    caminho_antigo = (
                        getattr(m, f.name) if self._obter_has_field(m, f.name) else None
                    )
                    bytes_antigo = (
                        self.model.obter_bytes_imagem(caminho_antigo)
                        if (self.model and caminho_antigo)
                        else None
                    )
                    self.controller.alterar_campo_imagem(
                        m, f.name, caminho_antigo, bytes_antigo, "", None
                    )
                    self._mark_dirty()
                    self._notify_tree_changed()

                return on_removida

            widget.imagem_removida.connect(make_on_imagem_removida())

            def make_on_abrir_editor(w: Any = widget) -> Callable[[str], None]:
                def on_abrir(caminho_rel: str) -> None:
                    if hasattr(self, "model") and self.model:
                        path = f"page:imagens/{caminho_rel}"
                        self.model.notificar_foco_requisitado(path)

                return on_abrir

            widget.abrir_no_editor.connect(make_on_abrir_editor())

    def _mark_dirty(self) -> None:
        self.window()

    def _notify_tree_changed(self) -> None:
        pass

    def focar_campo(self, nome_campo: str) -> bool:
        """
        Rola a QScrollArea ativa até o campo `nome_campo`, expandindo automaticamente
        a seção 'Opções Avançadas' se o campo estiver oculto nela, e aplica foco ao
        controle principal de edição ou adição do campo.
        """
        scroll_area = self.currentWidget()
        if not isinstance(scroll_area, QScrollArea):
            return False

        widget_alvo: QWidget | None = None

        # 1. Procura na seção especial de Betas da Escalada quando o alvo é 'betas'
        if nome_campo == "betas":
            widget_alvo = scroll_area.findChild(QFrame, "SecaoBetasEscalada")

        # 2. Procura em field_containers (campos escalares, Coordenada, imagem, oneof)
        campo_busca = "localizacao" if nome_campo == "malha_estrada" else nome_campo
        if widget_alvo is None:
            for (_msg_id, fname), (
                _layout,
                container,
                _field,
                _msg,
            ) in self.field_containers.items():
                if fname == campo_busca and scroll_area.isAncestorOf(container):
                    widget_alvo = container
                    break

        # 3. Procura em ContainerRepeatedWidget (coleções repetidas: creditos, mapas, trilhas, etc.)
        if widget_alvo is None:
            for cw in scroll_area.findChildren(ContainerRepeatedWidget):
                if cw.field.name == nome_campo:
                    widget_alvo = cw
                    break

        # 4. Procura em card_containers (cartões de subelementos: picos, setores_ou_grupos, escaladas)
        if widget_alvo is None:
            for (_msg_id, fname), (lbl_contador, _msg, _field) in self.card_containers.items():
                card_parent = lbl_contador.parentWidget()
                if (
                    fname == nome_campo
                    and card_parent is not None
                    and scroll_area.isAncestorOf(card_parent)
                ):
                    widget_alvo = card_parent
                    break

        if widget_alvo is None:
            return False

        # Expande automaticamente 'Opções Avançadas' caso o campo pertença a ela e esteja recolhida
        ancestral: QWidget | None = widget_alvo.parentWidget()
        while ancestral is not None and ancestral is not scroll_area:
            if isinstance(ancestral, WidgetSecaoAvancada):
                if not ancestral.toggle_button.isChecked():
                    ancestral.toggle_button.setChecked(True)
                content_layout = ancestral.content_area.layout()
                if content_layout is not None:
                    content_layout.activate()
                anc_layout = ancestral.layout()
                if anc_layout is not None:
                    anc_layout.activate()
                break
            ancestral = ancestral.parentWidget()

        conteudo_scroll = scroll_area.widget()
        if conteudo_scroll is not None:
            scroll_layout = conteudo_scroll.layout()
            if scroll_layout is not None:
                scroll_layout.activate()

        # Determina o controle de entrada/ação prioritário dentro do container do campo
        controle_foco: QWidget = widget_alvo
        botoes_malha = (
            [
                wc.btn_gerar_malha
                for wc in widget_alvo.findChildren(WidgetMensagemCoordenada)
                if wc.btn_gerar_malha is not None and wc.btn_gerar_malha.isEnabled()
            ]
            if nome_campo == "malha_estrada"
            else []
        )
        if botoes_malha:
            controle_foco = botoes_malha[0]
        else:
            editores_md = widget_alvo.findChildren(WidgetEditorMarkdown)
            if editores_md:
                controle_foco = editores_md[0].editor
            else:
                controles_edicao = [
                    w
                    for w in widget_alvo.findChildren(QWidget)
                    if isinstance(w, (QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QCheckBox))
                    and not isinstance(w.parentWidget(), (QSpinBox, QDoubleSpinBox, QComboBox))
                    and w.isEnabled()
                ]
                if controles_edicao:
                    controle_foco = controles_edicao[0]
                else:
                    botoes = [b for b in widget_alvo.findChildren(QPushButton) if b.isEnabled()]
                    if botoes:
                        controle_foco = botoes[0]

        self._posicionar_scroll_no_campo(scroll_area, widget_alvo, controle_foco)
        self._foco_campo_pendente = (scroll_area, widget_alvo, controle_foco)
        QTimer.singleShot(0, self._confirmar_foco_campo_pendente)
        return True

    def _posicionar_scroll_no_campo(
        self, scroll_area: QScrollArea, widget_alvo: QWidget, controle_foco: QWidget
    ) -> None:
        """Ativa e ajusta o layout do formulário e garante que o campo e o controle fiquem visíveis."""
        conteudo_scroll = scroll_area.widget()
        if conteudo_scroll is not None:
            scroll_layout = conteudo_scroll.layout()
            if scroll_layout is not None:
                scroll_layout.activate()
            conteudo_scroll.adjustSize()

        scroll_area.ensureWidgetVisible(widget_alvo, 0, 32)
        scroll_area.ensureWidgetVisible(controle_foco, 0, 32)
        controle_foco.setFocus()

    def _confirmar_foco_campo_pendente(self) -> None:
        """Reaplica scroll e foco após o event loop concluir ShowToParent e LayoutRequest pendentes."""
        pendente = self._foco_campo_pendente
        self._foco_campo_pendente = None
        if pendente is None:
            return
        scroll_area, widget_alvo, controle_foco = pendente
        if not (
            shiboken6.isValid(self)
            and shiboken6.isValid(scroll_area)
            and shiboken6.isValid(widget_alvo)
            and shiboken6.isValid(controle_foco)
        ):
            return
        if self.currentWidget() is not scroll_area:
            return
        self._posicionar_scroll_no_campo(scroll_area, widget_alvo, controle_foco)


class ArvoreDadosTreeView(QTreeView):
    """QTreeView customizada com interceptação de drag-and-drop para reordenação e migração."""

    def __init__(self, widget_editor: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.widget_editor = widget_editor
        self._idx_arrastado: QModelIndex | None = None
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)

    def selectionCommand(
        self, index: QModelIndex | QPersistentModelIndex, event: Any = None
    ) -> QItemSelectionModel.SelectionFlag:
        """Impede que expandos puros e nós virtuais '+ Adicionar' alterem ou limpem a seleção ativa."""
        if index.isValid():
            node = index.internalPointer()
            if node is not None and (node.is_expando or node.eh_no_adicao):
                return QItemSelectionModel.SelectionFlag.NoUpdate
        return super().selectionCommand(index, event)

    def mousePressEvent(self, event: Any) -> None:
        """Intercepta cliques em expandos puros e '+ Adicionar' para nunca limpar o formulário ativo."""
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        index = self.indexAt(pos)
        if index.isValid():
            node = index.internalPointer()
            if node is not None and (node.is_expando or node.eh_no_adicao):
                if event.button() == Qt.MouseButton.LeftButton:
                    if node.is_expando:
                        self.setExpanded(index, not self.isExpanded(index))
                    else:
                        self.widget_editor._executar_adicionar_item(index)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: Any) -> None:
        """Mantém seleção e formulário intactos ao dar duplo clique em expandos puros ou '+ Adicionar'."""
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        index = self.indexAt(pos)
        if index.isValid():
            node = index.internalPointer()
            if node is not None and (node.is_expando or node.eh_no_adicao):
                if event.button() == Qt.MouseButton.LeftButton and node.is_expando:
                    self.setExpanded(index, not self.isExpanded(index))
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def startDrag(self, supportedActions: Qt.DropAction) -> None:
        indexes = self.selectedIndexes()
        self._idx_arrastado = indexes[0] if indexes else self.currentIndex()
        super().startDrag(supportedActions)

    def _obter_idx_origem(self, event: Any) -> QModelIndex:
        if (
            hasattr(self, "_idx_arrastado")
            and self._idx_arrastado
            and self._idx_arrastado.isValid()
        ):
            return self._idx_arrastado
        mime = event.mimeData()
        if mime and mime.hasFormat(ProtobufTreeViewAdapter.MIME_TYPE):
            import json

            try:
                dados = json.loads(
                    bytes(mime.data(ProtobufTreeViewAdapter.MIME_TYPE)).decode("utf-8")
                )
                caminho = dados.get("caminho")
                tree_model = self.model()
                if caminho and hasattr(tree_model, "find_index_for_path"):
                    idx = cast(QModelIndex, tree_model.find_index_for_path(caminho))
                    if isinstance(idx, QModelIndex) and idx.isValid():
                        return idx
                id_nativo = dados.get("id_nativo")
                if id_nativo and hasattr(tree_model, "find_index_for_message_id"):
                    idx = cast(QModelIndex, tree_model.find_index_for_message_id(id_nativo))
                    if isinstance(idx, QModelIndex) and idx.isValid():
                        return idx
            except Exception as exc:
                from editor.core.registro_log import obter_logger

                obter_logger("views.editor_dados").warning(
                    "Falha ao restaurar índice de seleção da árvore: %s",
                    exc,
                )
        return self.currentIndex()

    def dragEnterEvent(self, event: Any) -> None:
        if event.mimeData().hasFormat(ProtobufTreeViewAdapter.MIME_TYPE):
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event: Any) -> None:
        if not event.mimeData().hasFormat(ProtobufTreeViewAdapter.MIME_TYPE):
            super().dragMoveEvent(event)
            return

        super().dragMoveEvent(event)

        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        idx_destino = self.indexAt(pos)
        posicao_drop = self.dropIndicatorPosition()

        idx_origem = self._obter_idx_origem(event)
        if not idx_origem.isValid() or not idx_destino.isValid():
            event.ignore()
            return

        node_origem = idx_origem.internalPointer()
        node_destino = idx_destino.internalPointer()

        if not node_origem or not node_destino:
            event.ignore()
            return

        from editor.core.migracao_setor import validar_movimento_permitido

        eh_sobre = posicao_drop == QAbstractItemView.DropIndicatorPosition.OnItem
        msg_origem = node_origem._resolve_transparency(node_origem.message)
        tipo_origem = (
            msg_origem.DESCRIPTOR.name.lower()
            if msg_origem and hasattr(msg_origem, "DESCRIPTOR")
            else "expando"
        )
        if getattr(node_destino, "is_expando", False):
            tipo_destino = "expando"
        elif getattr(node_destino, "eh_no_adicao", False):
            tipo_destino = "no_adicao"
        elif node_destino.message is not None:
            msg_dest = node_destino._resolve_transparency(node_destino.message)
            tipo_destino = (
                msg_dest.DESCRIPTOR.name.lower()
                if msg_dest and hasattr(msg_dest, "DESCRIPTOR")
                else "expando"
            )
        else:
            tipo_destino = "expando"

        campo_dest = ""
        if getattr(node_destino, "is_expando", False) and getattr(node_destino, "descriptor", None):
            campo_dest = node_destino.descriptor.name
        elif getattr(node_destino, "campo_repeated_direto", None) is not None:
            campo_dest = node_destino.campo_repeated_direto.name
        elif getattr(node_destino, "parent_node", None):
            if getattr(node_destino.parent_node, "is_expando", False) and getattr(
                node_destino.parent_node, "descriptor", None
            ):
                campo_dest = node_destino.parent_node.descriptor.name
            elif getattr(node_destino.parent_node, "campo_repeated_direto", None) is not None:
                campo_dest = node_destino.parent_node.campo_repeated_direto.name

        if validar_movimento_permitido(
            tipo_origem, tipo_destino, eh_sobre, campo_destino=campo_dest
        ):
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.ignore()

    def dropEvent(self, event: Any) -> None:
        if not event.mimeData().hasFormat(ProtobufTreeViewAdapter.MIME_TYPE):
            super().dropEvent(event)
            return

        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        idx_destino = self.indexAt(pos)
        posicao_drop = self.dropIndicatorPosition()
        idx_origem = self._obter_idx_origem(event)

        if self.widget_editor._executar_soltura_arvore(idx_origem, idx_destino, posicao_drop):
            event.acceptProposedAction()
        else:
            event.ignore()
        self._idx_arrastado = None


class WidgetEditorDados(QWidget):
    def __init__(
        self,
        model: Any,
        controller: Any,
        caminhos_originais: Any | None = None,
        referencias_mensagens: Any | None = None,
        parent: QWidget | None = None,
        flags_experimentais: FlagsExperimentais | None = None,
        ao_solicitar_traducao_ia: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.model = model
        self.controller = controller
        self._flags_experimentais: FlagsExperimentais = (
            flags_experimentais if flags_experimentais is not None else FlagsExperimentais()
        )
        self._ao_solicitar_traducao_ia: Callable[[str], None] | None = ao_solicitar_traducao_ia
        self.croqui = model.obter_croqui_readonly()
        self.caminhos_originais = caminhos_originais if caminhos_originais is not None else {}
        self.referencias_mensagens = (
            referencias_mensagens if referencias_mensagens is not None else {}
        )
        self._arquivos_existentes_croqui: set[str] | None = None
        self._campos_avancados_expandidos: bool = False
        self.main_layout = QHBoxLayout(self)

        self.tree_view = ArvoreDadosTreeView(self)
        self.tree_view.setHeaderHidden(True)
        self.tree_view.setIndentation(12)
        self.tree_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_view.customContextMenuRequested.connect(self._exibir_menu_contexto)
        self.tree_model = ProtobufTreeViewAdapter(self.croqui)
        self.tree_view.setModel(self.tree_model)

        self.stacked_widget = QStackedWidget()

        self.form_padrao = WidgetFormularioPadrao(
            self.model,
            self.controller,
            flags_experimentais=self._flags_experimentais,
            ao_solicitar_traducao_ia=self._ao_solicitar_traducao_ia,
        )
        self.form_padrao.widget_editor = self

        self.stacked_widget.addWidget(self.form_padrao)

        self.main_layout.addWidget(self.tree_view, 1)
        self.main_layout.addWidget(self.stacked_widget, 2)

        self.tree_view.selectionModel().selectionChanged.connect(self._on_tree_selection_changed)
        self.tree_view.clicked.connect(self._on_tree_clicked)

        self.expandir_arvore_ate_alvos()

        self._bloquear_reconstrucao = False
        self._conectar_sinais_model()

        # Seleciona o nó raiz (Croqui) por padrão
        root_idx = self.tree_model.index(0, 0, QModelIndex())
        if root_idx.isValid():
            self.tree_view.selectionModel().select(
                root_idx, self.tree_view.selectionModel().SelectionFlag.ClearAndSelect
            )
            self._on_tree_selection_changed(None, None)

    def encerrar_recursos(self) -> None:
        """Encerra recursos e desconecta pílulas de tradução inline do formulário."""
        if hasattr(self, "form_padrao") and self.form_padrao is not None:
            self.form_padrao.encerrar_recursos()

    def _on_tree_clicked(self, index: QModelIndex) -> None:
        """Trata o clique explícito do usuário em nós da árvore."""
        if not index.isValid():
            return
        node = index.internalPointer()
        if not node:
            return
        if node.eh_no_adicao:
            self._executar_adicionar_item(index)
        elif node.is_expando:
            # Expando puro não é selecionável: clique simples apenas expande/recolhe
            self.tree_view.setExpanded(index, not self.tree_view.isExpanded(index))

    def _on_tree_selection_changed(self, selected: Any, deselected: Any) -> None:
        indexes = self.tree_view.selectionModel().selectedIndexes()
        if not indexes:
            self.stacked_widget.setCurrentIndex(0)
            self.form_padrao.current_node = None
            self.form_padrao.widget_editor = None
            self.form_padrao.setCurrentWidget(self.form_padrao.empty_widget)
            return

        index = indexes[0]
        node = index.internalPointer()

        # Seleção do nó virtual de adição não carrega formulário nem abre diálogo modal
        if node and node.eh_no_adicao:
            self.stacked_widget.setCurrentIndex(0)
            self.form_padrao.current_node = None
            self.form_padrao.widget_editor = None
            self.form_padrao.setCurrentWidget(self.form_padrao.empty_widget)
            return

        if not node or not node.descriptor:
            self.stacked_widget.setCurrentIndex(0)
            self.form_padrao.current_node = None
            self.form_padrao.widget_editor = None
            self.form_padrao.setCurrentWidget(self.form_padrao.empty_widget)
            return

        self.stacked_widget.setCurrentIndex(0)
        self.form_padrao.widget_editor = self
        self.form_padrao.load_node(node)

        if hasattr(self.controller, "set_contexto"):
            self.controller.set_contexto("page:dados/" + get_node_path(node))

    def _on_foco_requisitado(self, path: str) -> None:
        from editor.core.contexto import ContextoUIPath

        ctx = ContextoUIPath(path)
        if ctx.pagina is not None and ctx.pagina != "dados":
            return

        path_local = ctx.caminho_local_arvore
        if not path_local:
            return

        # Verifica se já estamos no nó para evitar loop/flicker
        indexes = self.tree_view.selectionModel().selectedIndexes()
        if indexes:
            current_node = indexes[0].internalPointer()
            curr_path = get_node_path(current_node) if current_node else None
            if curr_path == path_local:
                if ctx.campo_alvo:
                    self.form_padrao.focar_campo(ctx.campo_alvo)
                return

        idx = self.tree_model.find_index_for_path(path_local)
        if idx and idx.isValid():
            ancestral = idx.parent()
            while ancestral.isValid():
                self.tree_view.expand(ancestral)
                ancestral = ancestral.parent()
            alvo_node = idx.internalPointer()
            if alvo_node and getattr(alvo_node, "is_expando", False):
                self.tree_view.expand(idx)
                self.tree_view.scrollTo(idx)
                return
            self.tree_view.selectionModel().setCurrentIndex(
                idx, QItemSelectionModel.SelectionFlag.ClearAndSelect
            )
            self.tree_view.scrollTo(idx)
            self._on_tree_selection_changed(None, None)
            if ctx.campo_alvo:
                self.form_padrao.focar_campo(ctx.campo_alvo)

    def obter_caminho_no_selecionado(self) -> str | None:
        """Retorna o caminho canônico do nó atualmente selecionado na árvore, ou None."""
        if not hasattr(self, "tree_view") or not self.tree_view.selectionModel():
            return None
        indexes = self.tree_view.selectionModel().selectedIndexes()
        if not indexes:
            return None
        node = indexes[0].internalPointer()
        return get_node_path(node) if node else None

    def selecionar_por_caminho_no(self, caminho: str | None) -> bool:
        """Restaura a seleção do nó na árvore a partir de seu caminho canônico."""
        if not caminho or not hasattr(self, "tree_model") or not hasattr(self, "tree_view"):
            return False
        idx = self.tree_model.find_index_for_path(caminho)
        if idx and idx.isValid():
            self.tree_view.selectionModel().setCurrentIndex(
                idx, QItemSelectionModel.SelectionFlag.ClearAndSelect
            )
            self.tree_view.scrollTo(idx)
            self._on_tree_selection_changed(None, None)
            return True
        return False

    def _salvar_estado_expansao(self) -> dict[int, bool]:
        """Salva o estado de expansão de todos os nós da árvore."""
        estado = {}

        def _percorrer(parent_index: QModelIndex) -> None:
            total = self.tree_model.rowCount(parent_index)
            for r in range(total):
                idx = self.tree_model.index(r, 0, parent_index)
                node = idx.internalPointer()
                if node:
                    estado[id(node)] = self.tree_view.isExpanded(idx)
                _percorrer(idx)

        _percorrer(QModelIndex())
        return estado

    def _restaurar_estado_expansao(self, estado: dict[int, bool]) -> None:
        """Restaura o estado de expansão após reconstruir a árvore."""

        def _percorrer(parent_index: QModelIndex) -> None:
            total = self.tree_model.rowCount(parent_index)
            for r in range(total):
                idx = self.tree_model.index(r, 0, parent_index)
                node = idx.internalPointer()
                if node and id(node) in estado and estado[id(node)]:
                    self.tree_view.setExpanded(idx, True)
                _percorrer(idx)

        _percorrer(QModelIndex())

    def _reconstruir_arvore_e_expandir(
        self, selecionar_index_fn: Callable[[], QModelIndex | None] | None = None
    ) -> None:
        """Reconstrói a árvore e opcionalmente seleciona um índice."""
        self.tree_model.rebuild_tree()
        self.expandir_arvore_ate_alvos()
        if selecionar_index_fn:
            novo_idx = selecionar_index_fn()
            if novo_idx and novo_idx.isValid():
                self.tree_view.selectionModel().select(
                    novo_idx, self.tree_view.selectionModel().SelectionFlag.ClearAndSelect
                )
                self.tree_view.scrollTo(novo_idx)
                self._on_tree_selection_changed(None, None)

    @staticmethod
    def _obter_msg_pai_de_container(container_node: Any) -> Any | None:
        """Retorna a mensagem dona da coleção repeated para um nó expando ou SecaoPaginas."""
        if container_node is None:
            return None
        if getattr(container_node, "campo_repeated_direto", None) is not None:
            return container_node.message
        if container_node.parent_node is not None:
            return container_node.parent_node.message
        return None

    def _encontrar_parent_expando_e_campo(
        self, index: QModelIndex
    ) -> tuple[Any | None, Any | None, Any | None, int | None]:
        """Retorna (parent_container_node, campo_field, repeated_container, indice_no_pai) para um índice."""
        node = index.internalPointer()
        if node is None:
            return None, None, None, None

        parent_node = node.parent_node
        if parent_node is None:
            return None, None, None, None

        if getattr(parent_node, "campo_repeated_direto", None) is not None:
            campo = parent_node.campo_repeated_direto
            msg_dona = parent_node.message
        elif parent_node.is_expando:
            campo = parent_node.descriptor
            msg_dona = parent_node.parent_node.message if parent_node.parent_node else None
        else:
            return None, None, None, None

        if campo is None or msg_dona is None:
            return None, None, None, None

        repeated_container = getattr(msg_dona, campo.name, None)
        if repeated_container is None:
            return None, None, None, None

        idx_no_pai = node.index_in_repeated
        return parent_node, campo, repeated_container, idx_no_pai

    def _coletar_todos_arquivos_croqui(self) -> list[str]:
        """Coleta todos os nomes de arquivos (.md) já referenciados no Croqui."""
        arquivos = set()
        if not self.croqui:
            return []

        def _registrar_md(md: Any) -> None:
            if md.caminho:
                arquivos.add(md.caminho.lower())
            if md.HasExtension(croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo):
                novo = md.Extensions[croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo].caminho_novo
                if novo:
                    arquivos.add(novo.lower())

        if self.croqui.HasField("paginas"):
            for secao_nome in ("regras", "explorar", "comunidade"):
                secao_msg = getattr(self.croqui.paginas, secao_nome)
                if secao_msg.HasField("conteudo"):
                    _registrar_md(secao_msg.conteudo)
                for pag in secao_msg.subpaginas:
                    if pag.HasField("conteudo"):
                        _registrar_md(pag.conteudo)

        if self.croqui.HasField("mapas_gerais"):
            if self.croqui.mapas_gerais.caminho:
                arquivos.add(self.croqui.mapas_gerais.caminho.lower())
            if self.croqui.mapas_gerais.HasExtension(croqui_pb2.ArquivoMapas.ext_metadados_arquivo):
                novo = self.croqui.mapas_gerais.Extensions[
                    croqui_pb2.ArquivoMapas.ext_metadados_arquivo
                ].caminho_novo
                if novo:
                    arquivos.add(novo.lower())

        for sg in self.croqui.setores_ou_grupos:
            if sg.HasField("setor"):
                if sg.setor.caminho:
                    arquivos.add(sg.setor.caminho.lower())
                if sg.setor.HasExtension(croqui_pb2.ArquivoSetor.ext_metadados_arquivo):
                    novo = sg.setor.Extensions[
                        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
                    ].caminho_novo
                    if novo:
                        arquivos.add(novo.lower())
            elif sg.HasField("grupo"):
                if sg.grupo.caminho:
                    arquivos.add(sg.grupo.caminho.lower())
                if sg.grupo.HasExtension(croqui_pb2.ArquivoGrupo.ext_metadados_arquivo):
                    novo = sg.grupo.Extensions[
                        croqui_pb2.ArquivoGrupo.ext_metadados_arquivo
                    ].caminho_novo
                    if novo:
                        arquivos.add(novo.lower())
                for s in sg.grupo.conteudo.setores:
                    if s.caminho:
                        arquivos.add(s.caminho.lower())
                    if s.HasExtension(croqui_pb2.ArquivoSetor.ext_metadados_arquivo):
                        novo = s.Extensions[
                            croqui_pb2.ArquivoSetor.ext_metadados_arquivo
                        ].caminho_novo
                        if novo:
                            arquivos.add(novo.lower())

        return list(arquivos)

    def executar_adicionar_subelemento(self, msg_pai: Any, campo_nome: str) -> None:
        """Método unificado e centralizado para criação e inserção de subelementos."""
        if msg_pai is None:
            return

        campo = msg_pai.DESCRIPTOR.fields_by_name.get(campo_nome)
        if campo is None:
            return

        repeated_container = getattr(msg_pai, campo_nome, None)
        if repeated_container is None:
            return

        from editor.views.dialogos.dialogo_criar_botao import DialogoCriarBotao
        from editor.views.dialogos.dialogo_criar_escalada import DialogoCriarEscalada
        from editor.views.dialogos.dialogo_criar_setor_ou_grupo import DialogoCriarSetorOuGrupo

        arquivos_existentes = self._coletar_todos_arquivos_croqui()

        val: Any = None
        if campo_nome == "subpaginas" and msg_pai.DESCRIPTOR.name == "SecaoPaginas":
            textos_existentes = [p.titulo for p in msg_pai.subpaginas if p.titulo]
            texto, arquivo, ok = DialogoCriarBotao.obter_dados(
                parent=self,
                textos_existentes=textos_existentes,
                arquivos_existentes=arquivos_existentes,
            )
            if not ok or not texto:
                return
            val = croqui_pb2.PaginaTexto()
            val.uid = gerar_uid()
            val.titulo = texto
            val.conteudo.conteudo = ""
            if arquivo:
                val.conteudo.Extensions[
                    croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo
                ].caminho_novo = arquivo

        elif campo_nome == "setores_ou_grupos":
            nomes_existentes = []
            for item in msg_pai.setores_ou_grupos:
                if item.HasField("setor") and item.setor.HasField("conteudo"):
                    nomes_existentes.append(item.setor.conteudo.nome)
                elif item.HasField("grupo") and item.grupo.HasField("conteudo"):
                    nomes_existentes.append(item.grupo.conteudo.nome)

            tipo, nome, arquivo, ok = DialogoCriarSetorOuGrupo.obter_dados(
                parent=self,
                modo="ambos",
                nomes_existentes=nomes_existentes,
                arquivos_existentes=arquivos_existentes,
            )
            if not ok or not nome:
                return
            val = croqui_pb2.SetorOuGrupo()
            if tipo == "setor":
                val.setor.conteudo.nome = nome
                if arquivo:
                    val.setor.Extensions[
                        croqui_pb2.ArquivoSetor.ext_metadados_arquivo
                    ].caminho_novo = arquivo
            else:
                val.grupo.conteudo.nome = nome
                if arquivo:
                    val.grupo.Extensions[
                        croqui_pb2.ArquivoGrupo.ext_metadados_arquivo
                    ].caminho_novo = arquivo

        elif (
            campo_nome == "setores"
            and hasattr(msg_pai, "DESCRIPTOR")
            and msg_pai.DESCRIPTOR.name == "Grupo"
        ):
            nomes_existentes = [
                s.conteudo.nome
                for s in msg_pai.setores
                if s.HasField("conteudo") and s.conteudo.nome
            ]
            tipo, nome, arquivo, ok = DialogoCriarSetorOuGrupo.obter_dados(
                parent=self,
                modo="setor",
                nomes_existentes=nomes_existentes,
                arquivos_existentes=arquivos_existentes,
            )
            if not ok or not nome:
                return
            val = croqui_pb2.ArquivoSetor()
            val.conteudo.nome = nome
            if arquivo:
                val.Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo].caminho_novo = arquivo

        elif campo_nome == "escaladas":
            nomes_existentes = []
            for esc in msg_pai.escaladas:
                ativo = esc.WhichOneof("tipo")
                if ativo:
                    sub = getattr(esc, ativo)
                    if hasattr(sub, "nome") and sub.nome:
                        nomes_existentes.append(sub.nome)

            tipo_chave, nome, ok = DialogoCriarEscalada.obter_dados(
                parent=self, nomes_existentes=nomes_existentes
            )
            if not ok or not nome:
                return
            val = croqui_pb2.Escalada()
            sub_esc = getattr(val, tipo_chave)
            sub_esc.nome = nome
            if hasattr(sub_esc, "SetInParent"):
                sub_esc.SetInParent()

        elif campo.type == FieldDescriptor.TYPE_MESSAGE:
            msg_class = GetMessageClass(campo.message_type)
            val = msg_class()
            self.form_padrao.inicializar_oneofs(val)
            if val.DESCRIPTOR.oneofs:
                if not any(val.WhichOneof(o.name) for o in val.DESCRIPTOR.oneofs):
                    return
        else:
            if campo.type == FieldDescriptor.TYPE_BOOL:
                val = False
            elif campo.type in (
                FieldDescriptor.TYPE_INT32,
                FieldDescriptor.TYPE_INT64,
                FieldDescriptor.TYPE_UINT32,
                FieldDescriptor.TYPE_UINT64,
                FieldDescriptor.TYPE_SINT32,
                FieldDescriptor.TYPE_SINT64,
            ):
                val = 0
            elif campo.type in (FieldDescriptor.TYPE_FLOAT, FieldDescriptor.TYPE_DOUBLE):
                val = 0.0
            else:
                val = ""

        idx = len(repeated_container)
        self.controller.adicionar_repeated(msg_pai, campo_nome, idx, val)

        # Foca e seleciona diretamente o novo item no expando pai específico
        exp_idx = self.tree_model.find_expando_index(_get_id(msg_pai), campo_nome)
        if exp_idx and exp_idx.isValid():
            self.tree_view.expand(exp_idx)
            novo_model_idx = self.tree_model.index(idx, 0, exp_idx)
            if novo_model_idx and novo_model_idx.isValid():
                self.tree_view.selectionModel().select(
                    novo_model_idx, self.tree_view.selectionModel().SelectionFlag.ClearAndSelect
                )
                self.tree_view.scrollTo(novo_model_idx)
                novo_node = novo_model_idx.internalPointer()
                if novo_node:
                    self.stacked_widget.setCurrentIndex(0)
                    self.form_padrao.load_node(novo_node)

    def _executar_adicionar_item(self, index: QModelIndex) -> None:
        """Adiciona novo item na coleção referenciada pelo nó expando, SecaoPaginas ou nó virtual."""
        node = index.internalPointer()
        if node is None:
            return

        if node.eh_no_adicao:
            container_node = node.parent_node
        elif node.is_expando or getattr(node, "campo_repeated_direto", None) is not None:
            container_node = node
        else:
            return

        if container_node is None:
            return

        if getattr(container_node, "campo_repeated_direto", None) is not None:
            campo = container_node.campo_repeated_direto
            msg_pai = container_node.message
        else:
            campo = container_node.descriptor
            avo_node = container_node.parent_node
            msg_pai = avo_node.message if avo_node is not None else None

        if campo is None or msg_pai is None:
            return

        self.executar_adicionar_subelemento(msg_pai, campo.name)

    def _executar_remover_item(self, index: QModelIndex) -> None:
        """Remove o item referenciado pelo índice da coleção Protobuf."""
        expando_node, campo, repeated_container, idx_no_pai = (
            self._encontrar_parent_expando_e_campo(index)
        )
        msg_pai = self._obter_msg_pai_de_container(expando_node)
        if (
            expando_node is None
            or msg_pai is None
            or campo is None
            or repeated_container is None
            or idx_no_pai is None
        ):
            return

        # Limpa a selecao e foco antes de remover para que o QTreeView nao
        # tente mover o foco automaticamente para o proximo no (que seria '+ Adicionar')
        self.tree_view.selectionModel().clearSelection()
        from PySide6.QtCore import QModelIndex

        self.tree_view.setCurrentIndex(QModelIndex())

        self._removendo_item = True
        try:
            self.controller.remover_repeated(
                msg_pai, campo.name, idx_no_pai, getattr(msg_pai, campo.name)[idx_no_pai]
            )
        finally:
            self._removendo_item = False

        self.window()

        self.stacked_widget.setCurrentIndex(0)
        self.form_padrao.load_node(None)

    def _executar_mover_para_cima(self, index: QModelIndex) -> None:
        """Move o item selecionado uma posição para cima na coleção."""
        if hasattr(self, "form_padrao") and self.form_padrao:
            self.form_padrao.forcar_consolidacao_pendente()

        expando_node, campo, repeated_container, idx_no_pai = (
            self._encontrar_parent_expando_e_campo(index)
        )
        msg_pai = self._obter_msg_pai_de_container(expando_node)
        if (
            expando_node is None
            or msg_pai is None
            or campo is None
            or repeated_container is None
            or idx_no_pai is None
            or idx_no_pai == 0
        ):
            return

        # Salva o QModelIndex do pai antes da mutação, pois o 'index' atual será invalidado (removido)
        parent_idx = index.parent()

        # Descarta do cache o ID antigo do nó antes de mover
        no_antigo = index.internalPointer()
        if no_antigo and no_antigo.message and hasattr(self, "form_padrao") and self.form_padrao:
            self.form_padrao.descartar_cache_formulario(_get_id(no_antigo.message))

        # O controller vai despachar uma Macro de remover e adicionar, e a UI responderá via eventos do model.
        self.controller.mover_repeated_para_cima(msg_pai, campo.name, idx_no_pai)

        # Re-seleciona o item na nova posição (idx_no_pai - 1) no mesmo expando node
        novo_idx = self.tree_model.index(idx_no_pai - 1, 0, parent_idx)
        if novo_idx and novo_idx.isValid():
            self.tree_view.setCurrentIndex(novo_idx)
            self.tree_view.selectionModel().select(
                novo_idx, self.tree_view.selectionModel().SelectionFlag.ClearAndSelect
            )
            self.tree_view.scrollTo(novo_idx)
            novo_node = novo_idx.internalPointer()
            if novo_node:
                self.stacked_widget.setCurrentIndex(0)
                self.form_padrao.load_node(novo_node)

    def _executar_mover_para_baixo(self, index: QModelIndex) -> None:
        """Move o item selecionado uma posição para baixo na coleção."""
        if hasattr(self, "form_padrao") and self.form_padrao:
            self.form_padrao.forcar_consolidacao_pendente()

        expando_node, campo, repeated_container, idx_no_pai = (
            self._encontrar_parent_expando_e_campo(index)
        )
        msg_pai = self._obter_msg_pai_de_container(expando_node)
        if (
            expando_node is None
            or msg_pai is None
            or campo is None
            or repeated_container is None
            or idx_no_pai is None
        ):
            return
        if idx_no_pai >= len(repeated_container) - 1:
            return

        # Salva o QModelIndex do pai antes da mutação, pois o 'index' atual será invalidado (removido)
        parent_idx = index.parent()

        # Descarta do cache o ID antigo do nó antes de mover
        no_antigo = index.internalPointer()
        if no_antigo and no_antigo.message and hasattr(self, "form_padrao") and self.form_padrao:
            self.form_padrao.descartar_cache_formulario(_get_id(no_antigo.message))

        # O controller vai despachar uma Macro de remover e adicionar, e a UI responderá via eventos do model.
        self.controller.mover_repeated_para_baixo(msg_pai, campo.name, idx_no_pai)

        # Re-seleciona o item na nova posição (idx_no_pai + 1) no mesmo expando node
        novo_idx = self.tree_model.index(idx_no_pai + 1, 0, parent_idx)
        if novo_idx and novo_idx.isValid():
            self.tree_view.setCurrentIndex(novo_idx)
            self.tree_view.selectionModel().select(
                novo_idx, self.tree_view.selectionModel().SelectionFlag.ClearAndSelect
            )
            self.tree_view.scrollTo(novo_idx)
            novo_node = novo_idx.internalPointer()
            if novo_node:
                self.stacked_widget.setCurrentIndex(0)
                self.form_padrao.load_node(novo_node)

    def _construir_menu_contexto(self, posicao: Any) -> QMenu | None:
        """Constrói e retorna a instância de QMenu para a posição da árvore especificada."""
        index = self.tree_view.indexAt(posicao)
        if not index.isValid():
            return None

        node = index.internalPointer()
        if node is None:
            return None

        menu = QMenu(self)

        # 1. Se for um nó de mensagem estrutural pai (Croqui, Grupo, Setor, SecaoPaginas), adiciona ações para criar filhos
        if node.message is not None and not node.eh_no_adicao:
            node._populate_children()
            if getattr(node, "campo_repeated_direto", None) is not None:
                label_adicao = "Subpágina"
                for sub in node.children:
                    if sub.eh_no_adicao:
                        label_adicao = sub.name.lstrip("+ ").removeprefix("Adicionar ").strip()
                        break
                acao_add_dir = menu.addAction(f"Adicionar {label_adicao}...")
                acao_add_dir.triggered.connect(
                    lambda checked=False, idx=index: self._executar_adicionar_item(idx)
                )
            for r in range(len(node.children)):
                child = node.children[r]
                if child.is_expando:
                    child_idx = self.tree_model.index(r, 0, index)
                    label_adicao = child.name
                    child._populate_children()
                    for sub in child.children:
                        if sub.eh_no_adicao:
                            label_adicao = sub.name.lstrip("+ ").strip()
                            break
                    acao_add_filho = menu.addAction(f"Adicionar {label_adicao}...")
                    acao_add_filho.triggered.connect(
                        lambda checked=False, c_idx=child_idx: self._executar_adicionar_item(c_idx)
                    )

        # 2. Se for um nó expando direto: ação de adicionar
        if node.is_expando:
            label_adicao = node.name
            node._populate_children()
            for sub in node.children:
                if sub.eh_no_adicao:
                    label_adicao = sub.name.lstrip("+ ").strip()
                    break
            acao_add = menu.addAction(f"Adicionar {label_adicao}...")
            acao_add.triggered.connect(
                lambda checked=False, idx=index: self._executar_adicionar_item(idx)
            )

        # 3. Se for um nó filho pertencente a um expando ou SecaoPaginas: ações de excluir e mover
        elif (
            not node.eh_no_adicao
            and node.parent_node
            and (
                node.parent_node.is_expando
                or getattr(node.parent_node, "campo_repeated_direto", None) is not None
            )
        ):
            _, campo, repeated_container, idx_no_pai = self._encontrar_parent_expando_e_campo(index)
            if repeated_container is not None:
                acao_remover = menu.addAction("Excluir item")
                acao_remover.triggered.connect(
                    lambda checked=False, idx=index: self._executar_remover_item(idx)
                )

                if idx_no_pai is not None and idx_no_pai > 0:
                    acao_cima = menu.addAction("Mover para Cima")
                    acao_cima.triggered.connect(
                        lambda checked=False, idx=index: self._executar_mover_para_cima(idx)
                    )

                if idx_no_pai is not None and idx_no_pai < len(repeated_container) - 1:
                    acao_baixo = menu.addAction("Mover para Baixo")
                    acao_baixo.triggered.connect(
                        lambda checked=False, idx=index: self._executar_mover_para_baixo(idx)
                    )

        return menu

    def _exibir_menu_contexto(self, posicao: Any) -> None:
        """Exibe o menu de contexto ao clicar com botão direito na árvore."""
        menu = self._construir_menu_contexto(posicao)
        if menu and not menu.isEmpty():
            menu.exec(self.tree_view.viewport().mapToGlobal(posicao))

    def expandir_arvore_ate_alvos(self) -> None:
        def _recursivo(parent_index: QModelIndex) -> None:
            total_linhas = self.tree_model.rowCount(parent_index)
            for r in range(total_linhas):
                idx = self.tree_model.index(r, 0, parent_index)
                node = idx.internalPointer()
                if not node:
                    continue

                deve_expandir = False

                # Nós de mensagem estruturais
                if node.message is not None:
                    nome_msg = node.message.DESCRIPTOR.name
                    if nome_msg in ("Croqui", "Grupo"):
                        deve_expandir = True
                    elif nome_msg == "SecaoPaginas" and len(node.message.subpaginas) > 0:
                        deve_expandir = True

                # Nós expandores (coleções repetidas)
                elif node.is_expando:
                    if node.name in (
                        "Setores ou grupos",
                        "Setores",
                    ):
                        deve_expandir = True

                if deve_expandir:
                    self.tree_view.expand(idx)
                    _recursivo(idx)

        _recursivo(QModelIndex())

    def _conectar_sinais_model(self) -> None:
        if self.model:
            self.model.dado_alterado.connect(self._on_dado_alterado)
            self.model.repeated_adicionado.connect(self._on_repeated_adicionado)
            self.model.repeated_removido.connect(self._on_repeated_removido)
            self.model.repeated_movido.connect(self._on_repeated_movido)
            self.model.oneof_alterado.connect(self._on_oneof_alterado)
            self.model.repeated_item_alterado.connect(self._on_repeated_item_alterado)
        self.model.foco_requisitado.connect(self._on_foco_requisitado)

    def _on_repeated_item_alterado(self, msg: Any, campo_nome: str, index: int) -> None:
        container = getattr(msg, campo_nome, [])
        novo_valor = container[index] if 0 <= index < len(container) else None
        self.form_padrao._on_repeated_item_alterado(_get_id(msg), campo_nome, index, novo_valor)
        self.tree_model._on_repeated_item_alterado(_get_id(msg), campo_nome, index, novo_valor)

    def _on_dado_alterado(self, msg: Any, campo_nome: str, *args: Any) -> None:
        if campo_nome in ("paginas", "regras", "explorar", "comunidade"):
            for id_antigo, id_novo, nova_secao in self.tree_model.revincular_secoes_paginas():
                if id_antigo in self.form_padrao.cached_forms:
                    self.form_padrao.cached_forms[id_novo] = self.form_padrao.cached_forms.pop(
                        id_antigo
                    )
                chave_antiga = (id_antigo, "subpaginas")
                if chave_antiga in self.form_padrao.card_containers:
                    lbl_cont, _m_antiga, f_sub = self.form_padrao.card_containers.pop(chave_antiga)
                    self.form_padrao.card_containers[(id_novo, "subpaginas")] = (
                        lbl_cont,
                        nova_secao,
                        f_sub,
                    )

        if campo_nome == "ext_metadados_arquivo" and hasattr(type(msg), "ext_metadados_arquivo"):
            self.form_padrao.revincular_campos_nome_arquivo()
            ext_desc = getattr(type(msg), "ext_metadados_arquivo")
            novo_caminho = (
                msg.Extensions[ext_desc].caminho_novo if msg.HasExtension(ext_desc) else ""
            )
            self.form_padrao._on_campo_alterado(_get_id(msg), "__filename__", novo_caminho)
            self.tree_model._on_campo_alterado(_get_id(msg), campo_nome, novo_caminho)
            return

        has_field = False
        try:
            has_field = msg.HasField(campo_nome)
        except ValueError:
            has_field = bool(getattr(msg, campo_nome, None))

        novo_valor = getattr(msg, campo_nome) if has_field else None
        self.form_padrao._on_campo_alterado(_get_id(msg), campo_nome, novo_valor)
        self.tree_model._on_campo_alterado(_get_id(msg), campo_nome, novo_valor)

    def _on_oneof_alterado(self, msg: Any, campo_afetado: str) -> None:
        if hasattr(msg, campo_afetado):
            novo_valor = getattr(msg, campo_afetado)
            self.tree_model._on_campo_alterado(_get_id(msg), campo_afetado, novo_valor)
        self.form_padrao._on_estrutura_campo_alterada(_get_id(msg), campo_afetado)

    def _on_repeated_adicionado(self, msg: Any, campo_nome: str, index: int) -> None:
        if campo_nome in ("betas_nao_scorados", "betas_nao_revisados", "betas_rejeitados"):
            return
        self.tree_model._on_item_adicionado(_get_id(msg), campo_nome, index)
        self.form_padrao._on_repeated_adicionado(msg, campo_nome, index)

    def _on_repeated_removido(self, msg: Any, campo_nome: str, index: int) -> None:
        if campo_nome in ("betas_nao_scorados", "betas_nao_revisados", "betas_rejeitados"):
            return
        exp_idx = self.tree_model.find_expando_index(
            _get_id(msg), campo_nome, apenas_populados=True
        )
        if exp_idx.isValid():
            exp_node = exp_idx.internalPointer()
            if exp_node and 0 <= index < len(exp_node.children):
                no_removido = exp_node.children[index]
                if not getattr(no_removido, "eh_no_adicao", False):
                    self._descartar_cache_recursivo(no_removido)
        self.tree_model._on_item_removido(_get_id(msg), campo_nome, index)
        self.form_padrao._on_repeated_removido(msg, campo_nome, index)

    def _descartar_cache_recursivo(self, node: Any) -> None:
        """Descarta recursivamente o cache de formulários para um nó e seus descendentes."""
        if not node or not hasattr(self, "form_padrao") or not self.form_padrao:
            return
        if getattr(node, "message", None) and not getattr(node, "is_expando", False):
            self.form_padrao.descartar_cache_formulario(_get_id(node.message))
        for child in getattr(node, "children", []):
            if not getattr(child, "eh_no_adicao", False):
                self._descartar_cache_recursivo(child)

    def _on_repeated_movido(
        self, msg: Any, campo_nome: str, index_from: int, index_to: int
    ) -> None:
        if hasattr(self, "form_padrao") and self.form_padrao:
            exp_idx = self.tree_model.find_expando_index(
                _get_id(msg), campo_nome, apenas_populados=True
            )
            if exp_idx.isValid():
                exp_node = exp_idx.internalPointer()
                if exp_node:
                    min_idx = min(index_from, index_to)
                    max_idx = max(index_from, index_to)
                    for i in range(min_idx, min(max_idx + 1, len(exp_node.children))):
                        c = exp_node.children[i]
                        self._descartar_cache_recursivo(c)

        self.tree_model._on_item_movido(_get_id(msg), campo_nome, index_from, index_to)

        if hasattr(self, "form_padrao") and self.form_padrao and self.form_padrao.current_node:
            cur_node = self.form_padrao.current_node
            cur_idx = self.tree_view.currentIndex()
            cur_selected = cur_idx.internalPointer() if cur_idx and cur_idx.isValid() else None
            if cur_selected == cur_node or (
                cur_node.message and _get_id(cur_node.message) not in self.form_padrao.cached_forms
            ):
                self.form_padrao.load_node(cur_node)

    def find_node_index(
        self, target_node: Any, parent_idx: QModelIndex = QModelIndex()
    ) -> QModelIndex:
        if not target_node:
            return QModelIndex()

        if target_node == self.tree_model.croqui_node:
            return self.tree_model.index(0, 0)

        model = self.tree_model
        rows = model.rowCount(parent_idx)
        for r in range(rows):
            idx = model.index(r, 0, parent_idx)
            node = idx.internalPointer()
            if node:
                match = False
                if target_node.eh_no_adicao and node.eh_no_adicao:
                    match = target_node.descriptor == node.descriptor
                elif target_node.is_expando and node.is_expando:
                    match = target_node.descriptor == node.descriptor
                elif target_node.message is not None and node.message is not None:
                    match = id(target_node.message) == _get_id(node.message)
                elif (
                    target_node.index_in_repeated is not None and node.index_in_repeated is not None
                ):
                    match = (
                        target_node.descriptor == node.descriptor
                        and target_node.index_in_repeated == node.index_in_repeated
                    )

                if match:
                    return idx

                child_match = self.find_node_index(target_node, idx)
                if child_match.isValid():
                    return child_match

        return QModelIndex()

    def _obter_caminhos_arquivos_existentes(self) -> set[str]:
        """Retorna o conjunto de nomes de arquivos existentes no croqui ou no disco."""
        arquivos_croqui = getattr(self, "_arquivos_existentes_croqui", None)
        if arquivos_croqui is not None:
            return set(arquivos_croqui)
        caminhos: set[str] = set()
        root = (
            self.model.obter_croqui_readonly()
            if hasattr(self.model, "obter_croqui_readonly")
            else getattr(self.model, "croqui", None)
        )
        if root is not None:
            for sg in getattr(root, "setores_ou_grupos", []):
                item_tipo = sg.WhichOneof("tipo")
                if item_tipo == "setor":
                    if sg.setor.HasExtension(croqui_pb2.ArquivoSetor.ext_metadados_arquivo):
                        ext = sg.setor.Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo]
                        c = ext.caminho_novo or ext.caminho_original
                        if c:
                            caminhos.add(c)
                elif item_tipo == "grupo":
                    if sg.grupo.HasExtension(croqui_pb2.ArquivoGrupo.ext_metadados_arquivo):
                        ext = sg.grupo.Extensions[croqui_pb2.ArquivoGrupo.ext_metadados_arquivo]
                        c = ext.caminho_novo or ext.caminho_original
                        if c:
                            caminhos.add(c)
                    for s in getattr(sg.grupo.conteudo, "setores", []):
                        if s.HasExtension(croqui_pb2.ArquivoSetor.ext_metadados_arquivo):
                            ext = s.Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo]
                            c = ext.caminho_novo or ext.caminho_original
                            if c:
                                caminhos.add(c)
        caminho_db = getattr(self.model, "_caminho_db_atual", None)
        if caminho_db and hasattr(caminho_db, "glob"):
            try:
                for f in caminho_db.glob("*.md"):
                    caminhos.add(f.name)
            except Exception as exc:
                from editor.core.registro_log import obter_logger

                obter_logger("views.editor_dados").warning(
                    "Falha ao listar arquivos .md no diretório do croqui: %s",
                    exc,
                )
        return caminhos

    def _executar_soltura_arvore(
        self,
        idx_origem: QModelIndex,
        idx_destino: QModelIndex,
        posicao_drop: QAbstractItemView.DropIndicatorPosition,
    ) -> bool:
        """
        Orquestra a soltura de um item da árvore após validação e verificação de colisões.
        Retorna True se a operação foi executada com sucesso, False se abortada.
        """
        if hasattr(self, "form_padrao") and self.form_padrao:
            self.form_padrao.forcar_consolidacao_pendente()

        if not idx_origem.isValid() or not idx_destino.isValid():
            return False

        node_origem = idx_origem.internalPointer()
        node_destino = idx_destino.internalPointer()

        if not node_origem or not node_destino:
            return False

        if getattr(node_origem, "eh_no_adicao", False) or getattr(node_origem, "is_expando", False):
            return False

        msg_origem_res = node_origem._resolve_transparency(node_origem.message)
        if not msg_origem_res or not hasattr(msg_origem_res, "DESCRIPTOR"):
            return False
        origem_tipo = msg_origem_res.DESCRIPTOR.name.lower()

        eh_sobre_item = posicao_drop == QAbstractItemView.DropIndicatorPosition.OnItem
        if getattr(node_destino, "is_expando", False):
            destino_tipo = "expando"
        elif getattr(node_destino, "eh_no_adicao", False):
            destino_tipo = "no_adicao"
        elif node_destino.message is not None:
            msg_destino_res = node_destino._resolve_transparency(node_destino.message)
            destino_tipo = (
                msg_destino_res.DESCRIPTOR.name.lower()
                if msg_destino_res and hasattr(msg_destino_res, "DESCRIPTOR")
                else ""
            )
        else:
            destino_tipo = "expando"

        from editor.core.migracao_setor import (
            calcular_novo_caminho_setor,
            validar_movimento_permitido,
            verificar_colisao_nome_arquivo,
        )

        campo_dest_val = ""
        if getattr(node_destino, "is_expando", False) and getattr(node_destino, "descriptor", None):
            campo_dest_val = node_destino.descriptor.name
        elif getattr(node_destino, "campo_repeated_direto", None) is not None:
            campo_dest_val = node_destino.campo_repeated_direto.name
        elif getattr(node_destino, "parent_node", None):
            if getattr(node_destino.parent_node, "is_expando", False) and getattr(
                node_destino.parent_node, "descriptor", None
            ):
                campo_dest_val = node_destino.parent_node.descriptor.name
            elif getattr(node_destino.parent_node, "campo_repeated_direto", None) is not None:
                campo_dest_val = node_destino.parent_node.campo_repeated_direto.name

        if not validar_movimento_permitido(
            origem_tipo, destino_tipo, eh_sobre_item, campo_destino=campo_dest_val
        ):
            return False

        # Extrai pai e coleção de origem (expando ou SecaoPaginas com campo_repeated_direto)
        exp_origem = node_origem.parent_node
        if exp_origem is None:
            return False
        if getattr(exp_origem, "campo_repeated_direto", None) is not None:
            campo_origem = exp_origem.campo_repeated_direto.name
            if exp_origem.message is None:
                return False
            pai_origem = exp_origem._resolve_transparency(exp_origem.message)
        else:
            if not exp_origem.descriptor:
                return False
            campo_origem = exp_origem.descriptor.name
            ancestor_origem = exp_origem.parent_node
            if not ancestor_origem or ancestor_origem.message is None:
                return False
            pai_origem = ancestor_origem._resolve_transparency(ancestor_origem.message)
        indice_origem = node_origem.row()

        # Extrai pai e coleção de destino
        if getattr(node_destino, "is_expando", False):
            exp_destino = node_destino
            if not exp_destino or not exp_destino.descriptor:
                return False
            campo_destino = exp_destino.descriptor.name
            ancestor_destino = exp_destino.parent_node
            if not ancestor_destino or ancestor_destino.message is None:
                return False
            pai_destino = ancestor_destino._resolve_transparency(ancestor_destino.message)
            target_row = len(getattr(pai_destino, campo_destino))
            if _get_id(pai_origem) == _get_id(pai_destino) and campo_origem == campo_destino:
                indice_destino = target_row - 1 if indice_origem < target_row else target_row
            else:
                indice_destino = target_row
        elif eh_sobre_item:
            # Soltura diretamente sobre grupo (setor), sobre setor (escalada) ou sobre SecaoPaginas (paginatexto)
            pai_destino = node_destino._resolve_transparency(node_destino.message)
            if origem_tipo == "paginatexto":
                campo_destino = "subpaginas"
            elif origem_tipo == "escalada":
                campo_destino = "escaladas"
            else:
                campo_destino = "setores"
            target_row = len(getattr(pai_destino, campo_destino))
            if _get_id(pai_origem) == _get_id(pai_destino) and campo_origem == campo_destino:
                indice_destino = target_row - 1 if indice_origem < target_row else target_row
            else:
                indice_destino = target_row
        elif getattr(node_destino, "eh_no_adicao", False):
            exp_destino = node_destino.parent_node
            if exp_destino is None:
                return False
            if getattr(exp_destino, "campo_repeated_direto", None) is not None:
                campo_destino = exp_destino.campo_repeated_direto.name
                if exp_destino.message is None:
                    return False
                pai_destino = exp_destino._resolve_transparency(exp_destino.message)
            else:
                if not exp_destino.descriptor:
                    return False
                campo_destino = exp_destino.descriptor.name
                ancestor_destino = exp_destino.parent_node
                if not ancestor_destino or ancestor_destino.message is None:
                    return False
                pai_destino = ancestor_destino._resolve_transparency(ancestor_destino.message)
            target_row = len(getattr(pai_destino, campo_destino))
            if _get_id(pai_origem) == _get_id(pai_destino) and campo_origem == campo_destino:
                indice_destino = target_row - 1 if indice_origem < target_row else target_row
            else:
                indice_destino = target_row
        else:
            exp_destino = node_destino.parent_node
            if exp_destino is None:
                return False
            if getattr(exp_destino, "campo_repeated_direto", None) is not None:
                campo_destino = exp_destino.campo_repeated_direto.name
                if exp_destino.message is None:
                    return False
                pai_destino = exp_destino._resolve_transparency(exp_destino.message)
            else:
                if not exp_destino.descriptor:
                    return False
                campo_destino = exp_destino.descriptor.name
                ancestor_destino = exp_destino.parent_node
                if not ancestor_destino or ancestor_destino.message is None:
                    return False
                pai_destino = ancestor_destino._resolve_transparency(ancestor_destino.message)
            target_row = node_destino.row()

            if _get_id(pai_origem) == _get_id(pai_destino) and campo_origem == campo_destino:
                # Reordenação na mesma lista
                if posicao_drop == QAbstractItemView.DropIndicatorPosition.AboveItem:
                    indice_destino = target_row - 1 if indice_origem < target_row else target_row
                else:
                    indice_destino = target_row if indice_origem < target_row else target_row + 1
            else:
                # Migração para outra lista
                if posicao_drop == QAbstractItemView.DropIndicatorPosition.AboveItem:
                    indice_destino = target_row
                else:
                    indice_destino = target_row + 1

        # Caso 1: Reordenação na mesma lista
        if _get_id(pai_origem) == _get_id(pai_destino) and campo_origem == campo_destino:
            if indice_origem == indice_destino:
                return True
            self._descartar_cache_recursivo(node_origem)
            self.controller.mover_repeated_para_posicao(
                msg=pai_origem,
                campo_nome=campo_origem,
                index_from=indice_origem,
                index_to=indice_destino,
            )
            idx_novo = self.tree_model.find_index_for_message_id(_get_id(node_origem.message))
            if idx_novo.isValid():
                self.tree_view.setCurrentIndex(idx_novo)
            return True

        # Caso 2: Migração de página entre seções (Regras <-> Explorar <-> Comunidade)
        if origem_tipo == "paginatexto":
            if campo_destino != "subpaginas":
                return False
            self._descartar_cache_recursivo(node_origem)
            idx_final = self.controller.migrar_pagina(
                secao_origem=pai_origem,
                indice_origem=indice_origem,
                secao_destino=pai_destino,
                indice_destino=indice_destino,
            )
            idx_secao_destino = self.tree_model.find_index_for_message_id(_get_id(pai_destino))
            if idx_secao_destino.isValid():
                self.tree_model.rowCount(idx_secao_destino)
                self.tree_view.expand(idx_secao_destino)
                idx_pag_nova = self.tree_model.index(idx_final, 0, idx_secao_destino)
                if idx_pag_nova.isValid():
                    self.tree_view.setCurrentIndex(idx_pag_nova)
                    self.tree_view.selectionModel().select(
                        idx_pag_nova,
                        self.tree_view.selectionModel().SelectionFlag.ClearAndSelect,
                    )
                    self.tree_view.scrollTo(idx_pag_nova)
            return True

        # Caso 2: Migração de escalada entre setores
        if origem_tipo == "escalada":
            if campo_destino != "escaladas":
                return False
            self._descartar_cache_recursivo(node_origem)
            idx_final = self.controller.migrar_escalada(
                setor_origem=pai_origem,
                indice_origem=indice_origem,
                setor_destino=pai_destino,
                indice_destino=indice_destino,
            )
            idx_setor_destino = self.tree_model.find_index_for_message_id(_get_id(pai_destino))
            if idx_setor_destino.isValid():
                self.tree_model.rowCount(idx_setor_destino)
                self.tree_view.expand(idx_setor_destino)
            idx_exp_esc = self.tree_model.find_expando_index(_get_id(pai_destino), "escaladas")
            if idx_exp_esc.isValid():
                self.tree_model.rowCount(idx_exp_esc)
                self.tree_view.expand(idx_exp_esc)
                idx_esc_nova = self.tree_model.index(idx_final, 0, idx_exp_esc)
                if idx_esc_nova.isValid():
                    self.tree_view.setCurrentIndex(idx_esc_nova)
            return True

        # Caso 3: Migração hierárquica de setores
        if origem_tipo != "setor":
            return False

        container_origem = getattr(pai_origem, campo_origem)
        item_origem = container_origem[indice_origem]
        if campo_origem == "setores_ou_grupos":
            arq_setor = item_origem.setor
        else:
            arq_setor = item_origem

        nome_setor = arq_setor.conteudo.nome

        caminho_atual = ""
        if arq_setor.HasExtension(croqui_pb2.ArquivoSetor.ext_metadados_arquivo):
            ext = arq_setor.Extensions[croqui_pb2.ArquivoSetor.ext_metadados_arquivo]
            caminho_atual = ext.caminho_novo or ext.caminho_original or ""
        if not caminho_atual:
            from editor.core.formatacao import para_snake_case

            caminho_atual = f"setor_{para_snake_case(nome_setor)}.md"

        caminho_antigo = caminho_atual

        nome_grupo_destino = pai_destino.nome if campo_destino == "setores" else None
        novo_caminho = calcular_novo_caminho_setor(caminho_atual, nome_setor, nome_grupo_destino)

        # Verificação de colisão
        caminhos_existentes = self._obter_caminhos_arquivos_existentes()
        if verificar_colisao_nome_arquivo(novo_caminho, caminhos_existentes, caminho_antigo):
            from editor.views.dialogos_mensagem import exibir_aviso

            exibir_aviso(
                self,
                "Conflito de Nome de Arquivo",
                f"Não é possível mover o setor: já existe um arquivo com o nome '{novo_caminho}'.",
                etapa="editor.dados.migrar_setor",
            )
            return False

        # Descartar cache de formulário antes da migração
        self._descartar_cache_recursivo(node_origem)

        # Despachar comando no controller
        self.controller.migrar_setor(
            pai_origem=pai_origem,
            campo_origem=campo_origem,
            indice_origem=indice_origem,
            pai_destino=pai_destino,
            campo_destino=campo_destino,
            indice_destino=indice_destino,
            caminho_novo=novo_caminho,
            caminho_antigo=caminho_antigo,
        )

        # Se o destino for um grupo, auto-expande o grupo
        if campo_destino == "setores":
            idx_grupo_destino = self.tree_model.find_index_for_message_id(_get_id(pai_destino))
            if idx_grupo_destino.isValid():
                self.tree_view.expand(idx_grupo_destino)

        idx_setor_novo = self.tree_model.find_index_for_message_id(_get_id(arq_setor.conteudo))
        if idx_setor_novo.isValid():
            self.tree_view.setCurrentIndex(idx_setor_novo)

        return True
