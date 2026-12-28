import copy

# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors
# Copyright (C) 2026 ARESTA
#
# Este arquivo faz parte do Editor Aresta.
# Componentes visuais para edição de mapas.
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from google.protobuf.json_format import ParseDict
from google.protobuf.message import Message
from PySide6.QtCore import QObject, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QTransform,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGraphicsEllipseItem,
    QGraphicsPathItem,
    QGraphicsPixmapItem,
    QGraphicsPolygonItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsTextItem,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSlider,
    QSpinBox,
    QSplitter,
    QStyle,
    QStyleOptionGraphicsItem,
    QVBoxLayout,
    QWidget,
)

from aresta_api.proto.generated import croqui_pb2
from editor.commands.comandos_protobuf import resolver_caminho_mensagem
from editor.core.geometrias_poi import (
    calcular_cor_texto_contraste,
    calcular_tamanho_fonte_poi,
)
from editor.core.registro_log import obter_logger
from editor.core.telemetria import reportar_erro

logger = obter_logger("views.editor_mapas")

shiboken6: Any
try:
    import shiboken6
except ImportError:
    shiboken6 = None


def _resolver_executor_ui(origem: Any, atributo: str) -> Any | None:
    executor = getattr(origem, atributo, None)
    if executor is not None:
        return executor
    widget_editor = getattr(origem, "widget_editor", None)
    if widget_editor is None and hasattr(origem, "scene") and callable(origem.scene):
        cena = origem.scene()
        widget_editor = getattr(cena, "widget_editor", None) if cena is not None else None
    if widget_editor is None:
        item_pai = getattr(origem, "item_pai", None)
        if item_pai is not None:
            return _resolver_executor_ui(item_pai, atributo)
    return getattr(widget_editor, atributo, None) if widget_editor is not None else None


def _invocar_menu(origem: Any, menu: QMenu, pos: Any) -> Any:
    executor = _resolver_executor_ui(origem, "_executor_menu")
    if executor is not None:
        return executor(menu, pos)
    return menu.exec(pos) if pos is not None else menu.exec()


def _invocar_dialogo(origem: Any, dialogo: QDialog) -> int:
    executor = _resolver_executor_ui(origem, "_executor_dialogo")
    if executor is not None:
        return int(executor(dialogo))
    return int(dialogo.exec())


def registrar_movimento_final(item: Any, estado_inicial: dict[str, Any] | None) -> None:
    estado_final = copy.deepcopy(item.obter_dict_atualizado())
    if estado_inicial and estado_inicial != estado_final:
        scene = item.scene()
        if scene and hasattr(scene, "widget_editor"):
            widget_editor = scene.widget_editor
            if hasattr(widget_editor, "mapas_controller") and widget_editor.mapas_controller:
                idx_poi = -1
                for idx, gui_item in getattr(widget_editor, "itens_poi", {}).items():
                    if gui_item == item:
                        idx_poi = idx
                        break

                if (
                    idx_poi != -1
                    and getattr(widget_editor, "msg_mapa_proxy", None)
                    and (
                        not hasattr(widget_editor, "_mapa_ativo_valido")
                        or widget_editor._mapa_ativo_valido()
                    )
                ):
                    try:
                        poi_antigo = croqui_pb2.Mapa.PontoDeInteresse()
                        ParseDict(estado_inicial, poi_antigo)
                        poi_novo = croqui_pb2.Mapa.PontoDeInteresse()
                        ParseDict(estado_final, poi_novo)

                        widget_editor.mapas_controller.mover_poi(
                            widget_editor.msg_mapa_proxy, idx_poi, poi_antigo, poi_novo
                        )
                        return
                    except Exception as e:
                        reportar_erro(e, etapa="editor.mapas.mover_poi")
    item.marcar_alterado()


PALETA_CORES_ROCHA: list[tuple[str, str]] = [
    ("Vermelho", "#FF1744"),
    ("Laranja", "#FF6D00"),
    ("Amarelo", "#FFD600"),
    ("Verde Lima", "#00E676"),
    ("Ciano", "#00E5FF"),
    ("Roxo", "#D500F9"),
    ("Branco", "#FFFFFF"),
    ("Cinza", "#757575"),
]


def montar_submenu_cores(
    menu: QMenu,
    cor_atual: str | None,
    callback_definir: Callable[[str], None],
    callback_personalizada: Callable[[], None],
    callback_padrao: Callable[[], None] | None = None,
    titulo_menu: str = "Mudar Cor",
    rotulo_padrao: str = "Padrão do Sistema",
) -> QMenu:
    """Monta um submenu de seleção de cores padronizado para elementos do mapa."""
    menu_cores = menu.addMenu(titulo_menu)
    cor_norm = cor_atual.strip().upper() if cor_atual and cor_atual.strip() else ""

    if callback_padrao is not None:
        is_padrao = not cor_norm
        prefixo_padrao = "● " if is_padrao else "   "
        acao_padrao = menu_cores.addAction(f"{prefixo_padrao}{rotulo_padrao}")
        acao_padrao.setCheckable(True)
        if is_padrao:
            acao_padrao.setChecked(True)
        acao_padrao.triggered.connect(lambda checked=False: callback_padrao())
        menu_cores.addSeparator()

    for nome_cor, hex_cor in PALETA_CORES_ROCHA:
        is_ativa = bool(cor_norm and cor_norm == hex_cor.upper())
        prefixo = "● " if is_ativa else "   "
        acao_cor = menu_cores.addAction(f"{prefixo}{nome_cor}")
        acao_cor.setCheckable(True)
        if is_ativa:
            acao_cor.setChecked(True)
        acao_cor.triggered.connect(lambda checked=False, c=hex_cor: callback_definir(c))

    menu_cores.addSeparator()
    eh_custom = bool(cor_norm and not any(cor_norm == h.upper() for _, h in PALETA_CORES_ROCHA))
    prefixo_custom = "● " if eh_custom else "   "
    texto_custom = (
        f"{prefixo_custom}Personalizada ({cor_norm})..." if eh_custom else "   Personalizada..."
    )
    acao_custom_cor = menu_cores.addAction(texto_custom)
    acao_custom_cor.setCheckable(True)
    if eh_custom:
        acao_custom_cor.setChecked(True)
    acao_custom_cor.triggered.connect(lambda checked=False: callback_personalizada())

    return menu_cores


class DialogoEdicaoPOI(QDialog):
    def __init__(
        self,
        id_atual: str = "",
        label_atual: str = "",
        cor_atual: str = "",
        texto_visivel_atual: str = "",
        parent: QWidget | None = None,
        espessura_atual: int | None = None,
        tamanho_fonte_atual: int = 0,
        preenchido_atual: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Editar Ponto de Interesse")
        layout = QFormLayout(self)

        from scripts.gerenciar_uids_lib import gerar_uid

        id_inicial = str(id_atual).strip() or gerar_uid()
        self.input_id = QLineEdit(self)
        self.input_id.setText(id_inicial)
        self.input_id.setPlaceholderText("Gerado automaticamente se deixado em branco")
        self.info_id = self._criar_icone_info(
            "Identificador único interno (UID) usado para vincular este elemento às referências. "
            "Se deixado em branco, um novo UID é gerado automaticamente."
        )
        layout.addRow(self._montar_rotulo_campo("ID (UID):", self.info_id), self.input_id)

        self.input_label = QLineEdit(self)
        self.input_label.setText(str(label_atual))
        self.input_label.setPlaceholderText(
            "Opcional: codenome na lista do app (ex: 132). Deixe vazio para marcadores mudos."
        )
        self.info_rotulo = self._criar_icone_info(
            "Rótulo / Codenome lógico da referência exibido na lista de escaladas/setores do app (ex: [ 132 ]). "
            "NÃO é desenhado sobre a imagem do mapa (use quando o número já existe na arte do mapa, "
            "ou deixe vazio se for apenas uma bolinha/marcador auxiliar)."
        )
        layout.addRow(
            self._montar_rotulo_campo("Rótulo (Codenome):", self.info_rotulo), self.input_label
        )

        self.input_texto_visivel = QLineEdit(self)
        self.input_texto_visivel.setText(str(texto_visivel_atual))
        self.input_texto_visivel.setPlaceholderText(
            "Opcional: texto desenhado dentro da forma sobre a imagem do mapa"
        )
        self.info_texto_visivel = self._criar_icone_info(
            "Texto desenhado visualmente dentro da forma por cima da imagem do mapa "
            "(use quando a imagem original do mapa não tem o número/texto impresso)."
        )
        layout.addRow(
            self._montar_rotulo_campo("Texto Visível no Mapa:", self.info_texto_visivel),
            self.input_texto_visivel,
        )

        self.input_tamanho_fonte = QSpinBox(self)
        self.input_tamanho_fonte.setRange(0, 100)
        self.input_tamanho_fonte.setSpecialValueText("Automático (Pela Caixa)")
        self.input_tamanho_fonte.setSuffix(" pt")
        self.input_tamanho_fonte.setValue(max(0, int(tamanho_fonte_atual or 0)))
        layout.addRow("Tamanho da Fonte:", self.input_tamanho_fonte)

        self.chk_preenchido = QCheckBox("Preenchimento Sólido (Opaco)", self)
        self.chk_preenchido.setChecked(bool(preenchido_atual))
        self.chk_preenchido.setToolTip(
            "Quando marcado, pinta o interior da forma com 100% de opacidade na cor escolhida "
            "(ideal para bolinhas/marcadores sólidos ou caixas fechadas com texto contrastante)."
        )
        layout.addRow("Estilo de Fundo:", self.chk_preenchido)

        self.input_espessura: QSpinBox | None = None
        if espessura_atual is not None:
            self.input_espessura = QSpinBox(self)
            self.input_espessura.setRange(1, 20)
            self.input_espessura.setValue(int(espessura_atual))
            layout.addRow("Espessura do Traço (px):", self.input_espessura)

        # Seletor de cor
        self.cor_selecionada: str = str(cor_atual)
        layout_cores = QHBoxLayout()
        self.label_preview_cor = QLabel(self)
        self.label_preview_cor.setFixedSize(20, 20)
        self._atualizar_preview_cor()
        layout_cores.addWidget(self.label_preview_cor)

        for nome, hex_cor in PALETA_CORES_ROCHA:
            btn_cor = QPushButton()
            btn_cor.setFixedSize(20, 20)
            btn_cor.setStyleSheet(
                f"background-color: {hex_cor}; border-radius: 10px; border: 1px solid #666;"
            )
            btn_cor.setToolTip(f"{nome} ({hex_cor})")
            btn_cor.clicked.connect(lambda checked=False, c=hex_cor: self._definir_cor(c))
            layout_cores.addWidget(btn_cor)

        btn_outra = QPushButton("Outra...")
        btn_outra.clicked.connect(self._abrir_dialogo_cor)
        layout_cores.addWidget(btn_outra)
        layout.addRow("Cor do Elemento:", layout_cores)

        self.caixa_botoes = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self.caixa_botoes.accepted.connect(self.accept)
        self.caixa_botoes.rejected.connect(self.reject)
        layout.addWidget(self.caixa_botoes)

        self.btn_ok = self.caixa_botoes.button(QDialogButtonBox.StandardButton.Ok)
        self.input_id.textChanged.connect(self._validar_campos)
        self._validar_campos()

    def _criar_icone_info(self, tooltip: str) -> QLabel:
        lbl = QLabel("ⓘ", self)
        lbl.setToolTip(tooltip)
        lbl.setCursor(Qt.CursorShape.WhatsThisCursor)
        lbl.setStyleSheet("color: #0d6efd; font-weight: bold; font-size: 13px; padding: 0px 2px;")
        return lbl

    def _montar_rotulo_campo(self, texto: str, icone_info: QLabel) -> QWidget:
        container = QWidget(self)
        h_layout = QHBoxLayout(container)
        h_layout.setContentsMargins(0, 0, 0, 0)
        h_layout.setSpacing(4)
        lbl_texto = QLabel(texto, container)
        lbl_texto.setToolTip(icone_info.toolTip())
        h_layout.addWidget(lbl_texto)
        h_layout.addWidget(icone_info)
        h_layout.addStretch()
        return container

    def _validar_campos(self) -> None:
        if self.btn_ok:
            self.btn_ok.setEnabled(True)

    def accept(self) -> None:
        if not self.input_id.text().strip():
            from scripts.gerenciar_uids_lib import gerar_uid

            self.input_id.setText(gerar_uid())
        super().accept()

    def _definir_cor(self, hex_cor: str) -> None:
        self.cor_selecionada = hex_cor
        self._atualizar_preview_cor()

    def _abrir_dialogo_cor(self) -> None:
        from editor.views.dialogos_sistema import selecionar_cor

        cor_inicial = QColor(self.cor_selecionada) if self.cor_selecionada else QColor("#FFD600")
        cor = selecionar_cor(cor_inicial, self, "Selecionar Cor do Ponto de Interesse")
        if cor.isValid():
            self._definir_cor(cor.name().upper())

    def _atualizar_preview_cor(self) -> None:
        cor_hex = self.cor_selecionada if self.cor_selecionada else "#64FF64"
        self.label_preview_cor.setStyleSheet(
            f"background-color: {cor_hex}; border-radius: 10px; border: 1px solid #333;"
        )

    def obter_valores(self) -> tuple[str, str, str, str]:
        from scripts.gerenciar_uids_lib import gerar_uid

        uid_val = self.input_id.text().strip() or gerar_uid()
        txt = (
            self.input_texto_visivel.text().strip() if hasattr(self, "input_texto_visivel") else ""
        )
        return (
            uid_val,
            self.input_label.text().strip(),
            self.cor_selecionada,
            txt,
        )

    def obter_espessura(self) -> int | None:
        if self.input_espessura is not None:
            return int(self.input_espessura.value())
        return None

    def obter_tamanho_fonte(self) -> int:
        if hasattr(self, "input_tamanho_fonte") and self.input_tamanho_fonte is not None:
            return int(self.input_tamanho_fonte.value())
        return 0

    def obter_preenchido(self) -> bool:
        if hasattr(self, "chk_preenchido") and self.chk_preenchido is not None:
            return bool(self.chk_preenchido.isChecked())
        return False


class BaseItemPOI:
    """Mixin base para itens de POI para compartilhar lógica comum."""

    inicializando: bool
    pt_dict: dict[str, Any]
    callback_mudanca: Any
    item_texto: QGraphicsTextItem
    pen_poi: QPen
    brush_poi: QBrush
    clique_handler: Callable[[str], bool] | None

    def obter_dict_atualizado(self) -> dict[str, Any]:
        raise NotImplementedError

    def carregar_de_dict(self, pt_dict: dict[str, Any]) -> None:
        raise NotImplementedError

    def setToolTip(self, text: str) -> None:
        pass

    def obter_cor_padrao(self) -> QColor:
        if self.__class__.__name__ == "ItemBoundingPoligono":
            return QColor(100, 100, 255)
        return QColor(100, 255, 100)

    def obter_cor_ativa(self) -> QColor:
        cor_str = str(getattr(self, "pt_dict", {}).get("cor", "") or "").strip()
        if cor_str:
            cor_obj = QColor(cor_str)
            if cor_obj.isValid():
                return cor_obj
        return self.obter_cor_padrao()

    def atualizar_estilo_visual(self) -> None:
        cor = self.obter_cor_ativa()
        preenchido = bool(getattr(self, "pt_dict", {}).get("preenchido", False))
        self.pen_poi = QPen(cor)
        self.pen_poi.setWidth(2)
        alfa = 255 if preenchido else 60
        self.brush_poi = QBrush(QColor(cor.red(), cor.green(), cor.blue(), alfa))
        if "brush" in self.__dict__:
            self.__dict__["brush"] = self.brush_poi

        cast_self = cast(Any, self)
        if hasattr(cast_self, "setPen"):
            cast_self.setPen(self.pen_poi)
        if hasattr(cast_self, "setBrush"):
            cast_self.setBrush(self.brush_poi)

        if hasattr(self, "item_texto") and self.item_texto is not None:
            cor_txt = calcular_cor_texto_contraste(cor.name().upper(), preenchido)
            self.item_texto.setDefaultTextColor(QColor(cor_txt))

        if hasattr(self, "alcas") and self.alcas:
            for alca in self.alcas:
                if hasattr(alca, "setBrush"):
                    alca.setBrush(QBrush(cor))

    def obter_uid(self) -> str:
        d = getattr(self, "pt_dict", {})
        return str(d.get("uid") or d.get("id") or "")

    def configurar_comum(self, pt_dict: dict[str, Any], callback_mudanca: Any) -> None:
        self.inicializando = True
        self.pt_dict = pt_dict
        self.callback_mudanca = callback_mudanca

        cast_self = cast(Any, self)
        cast_self.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemIsMovable, True)
        cast_self.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemIsSelectable, True)
        cast_self.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)

        id_atual = pt_dict.get("uid", pt_dict.get("id", ""))
        label_atual = pt_dict.get("rotulo", pt_dict.get("label", ""))
        texto_visivel = str(pt_dict.get("texto_visivel", "") or "")
        cast(Any, self).setToolTip(f"ID: {id_atual} | Label: {label_atual}")

        # Texto: exibido apenas se texto_visivel estiver preenchido
        self.item_texto = QGraphicsTextItem(texto_visivel, cast(Any, self))
        self.item_texto.setDefaultTextColor(QColor(0, 0, 0))
        self.atualizar_fonte_texto()
        self.item_texto.setZValue(100)
        self.item_texto.setVisible(bool(texto_visivel))

        # Estilo visual dinâmico (define pen, brush e contraste de texto)
        self.atualizar_estilo_visual()

    def obter_tamanho_fonte(self) -> int:
        return calcular_tamanho_fonte_poi(getattr(self, "pt_dict", {}))

    def atualizar_fonte_texto(self) -> None:
        if hasattr(self, "item_texto") and self.item_texto is not None:
            tam = self.obter_tamanho_fonte()
            fonte = QFont("Arial", tam, QFont.Weight.Bold)
            self.item_texto.setFont(fonte)

    def atualizar_pos_texto(self, x: float, y: float) -> None:
        self.item_texto.setPos(x, y - 25)

    def atualizar_texto_exibicao(self) -> None:
        texto_visivel = str(self.pt_dict.get("texto_visivel", "") or "")
        self.item_texto.setPlainText(texto_visivel)
        self.atualizar_fonte_texto()
        self.item_texto.setVisible(bool(texto_visivel))
        id_atual = self.pt_dict.get("uid", self.pt_dict.get("id", ""))
        label_atual = self.pt_dict.get("rotulo", self.pt_dict.get("label", ""))
        cast(Any, self).setToolTip(f"ID: {id_atual} | Label: {label_atual}")

    def marcar_alterado(self) -> None:
        if getattr(self, "inicializando", False):
            return
        if self.callback_mudanca:
            self.callback_mudanca()

    def set_clique_handler(self, handler: Any) -> None:
        self.clique_handler = handler

    def _definir_cor(self, nova_cor: str) -> None:
        estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
        self.pt_dict["cor"] = nova_cor
        cena = cast(Any, self).scene() if hasattr(self, "scene") else None
        widget_editor = getattr(cena, "widget_editor", None) if cena else None
        if widget_editor and hasattr(widget_editor, "_ultimo_estilo_poi"):
            widget_editor._ultimo_estilo_poi["cor"] = nova_cor
        self.carregar_de_dict(self.pt_dict)
        registrar_movimento_final(self, estado_inicial)

    def _definir_cor_padrao(self) -> None:
        estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
        self.pt_dict.pop("cor", None)
        self.carregar_de_dict(self.pt_dict)
        registrar_movimento_final(self, estado_inicial)

    def _solicitar_cor_personalizada(self) -> None:
        cor_inicial = self.obter_cor_ativa()
        nova_cor = self._obter_cor_dialogo(cor_inicial)
        if nova_cor.isValid():
            self._definir_cor(nova_cor.name().upper())

    def _obter_cor_dialogo(self, cor_inicial: QColor) -> QColor:
        from editor.views.dialogos_sistema import selecionar_cor

        return selecionar_cor(cor_inicial, None, "Escolher Cor Customizada")

    def definir_executor_menu(self, executor: Callable[[QMenu, Any], Any] | None) -> None:
        self._executor_menu = executor

    def definir_executor_dialogo(self, executor: Callable[[QDialog], int] | None) -> None:
        self._executor_dialogo = executor

    def _executar_menu(self, menu: QMenu, pos: Any) -> Any:
        return _invocar_menu(self, menu, pos)

    def definir_tamanho_fonte(self, novo_tam: int) -> None:
        estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
        if int(novo_tam) > 0:
            self.pt_dict["tamanho_fonte"] = int(novo_tam)
        else:
            self.pt_dict.pop("tamanho_fonte", None)
        self.atualizar_texto_exibicao()
        if hasattr(self, "atualizar_posicao_texto"):
            self.atualizar_posicao_texto()
        registrar_movimento_final(self, estado_inicial)

    def _editar_tamanho_fonte(self) -> None:
        from editor.views.dialogos_sistema import solicitar_inteiro

        tam_manual = int(self.pt_dict.get("tamanho_fonte", 0) or 0)
        novo_tam, ok = solicitar_inteiro(
            None,
            "Tamanho da Fonte",
            "Tamanho da fonte em pontos (0 = Automático pela caixa):",
            valor=tam_manual if tam_manual > 0 else self.obter_tamanho_fonte(),
            minimo=0,
            maximo=100,
        )
        if ok:
            self.definir_tamanho_fonte(novo_tam)

    def alternar_preenchido(self) -> None:
        estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
        novo_preenchido = not bool(self.pt_dict.get("preenchido", False))
        if novo_preenchido:
            self.pt_dict["preenchido"] = True
        else:
            self.pt_dict.pop("preenchido", None)
        cena = cast(Any, self).scene() if hasattr(self, "scene") else None
        widget_editor = getattr(cena, "widget_editor", None) if cena else None
        if widget_editor and hasattr(widget_editor, "_ultimo_estilo_poi"):
            widget_editor._ultimo_estilo_poi["preenchido"] = novo_preenchido
        self.carregar_de_dict(dict(self.pt_dict))
        registrar_movimento_final(self, estado_inicial)

    def duplicar_elemento(self) -> None:
        cena = cast(Any, self).scene() if hasattr(self, "scene") else None
        widget_editor = getattr(cena, "widget_editor", None) if cena else None
        if widget_editor and hasattr(widget_editor, "duplicar_item_poi"):
            widget_editor.duplicar_item_poi(self)

    def tratar_menu_contexto(
        self,
        evento: Any,
        callback_deletar: Any,
        acoes_extras: list[tuple[str, Callable[[], None]]] | None = None,
    ) -> None:
        menu = QMenu()

        montar_submenu_cores(
            menu=menu,
            cor_atual=self.pt_dict.get("cor"),
            callback_definir=self._definir_cor,
            callback_personalizada=self._solicitar_cor_personalizada,
            callback_padrao=self._definir_cor_padrao,
        )

        esta_preenchido = bool(self.pt_dict.get("preenchido", False))
        acao_preenchido = menu.addAction("Alternar Preenchimento (Opaco / Translúcido)")
        acao_preenchido.setCheckable(True)
        acao_preenchido.setChecked(esta_preenchido)

        tam_manual = int(self.pt_dict.get("tamanho_fonte", 0) or 0)
        tam_efetivo = self.obter_tamanho_fonte()
        rotulo_acao_fonte = (
            f"Tamanho da Fonte ({tam_manual}pt)..."
            if tam_manual > 0
            else f"Tamanho da Fonte (Auto: {tam_efetivo}pt)..."
        )
        acao_tamanho_fonte = menu.addAction(rotulo_acao_fonte)

        if acoes_extras:
            menu.addSeparator()
            for texto, cb in acoes_extras:
                acao = menu.addAction(texto)
                acao.triggered.connect(cb)

        menu.addSeparator()
        acao_duplicar = menu.addAction("Duplicar Elemento")
        acao_renomear = menu.addAction("Renomear Ponto de Interesse")
        acao_deletar = menu.addAction("Deletar Ponto de Interesse")

        pos = None
        if hasattr(evento, "screenPos"):
            sp = evento.screenPos()
            pos = sp.toPoint() if hasattr(sp, "toPoint") else sp

        acao = self._executar_menu(menu, pos)

        if acao == acao_preenchido:
            self.alternar_preenchido()

        elif acao == acao_tamanho_fonte:
            self._editar_tamanho_fonte()

        elif acao == acao_duplicar:
            self.duplicar_elemento()

        elif acao == acao_renomear:
            id_atual = str(self.pt_dict.get("uid", self.pt_dict.get("id", "")))
            label_atual = str(self.pt_dict.get("rotulo", self.pt_dict.get("label", "")))
            cor_atual = str(self.pt_dict.get("cor", ""))
            texto_visivel_atual = str(self.pt_dict.get("texto_visivel", ""))
            tam_fonte_atual = int(self.pt_dict.get("tamanho_fonte", 0) or 0)
            preenchido_atual = bool(self.pt_dict.get("preenchido", False))
            dialogo = DialogoEdicaoPOI(
                id_atual,
                label_atual,
                cor_atual,
                texto_visivel_atual,
                tamanho_fonte_atual=tam_fonte_atual,
                preenchido_atual=preenchido_atual,
            )
            if _invocar_dialogo(self, dialogo) == QDialog.DialogCode.Accepted:
                vals = dialogo.obter_valores()
                novo_id = vals[0]
                novo_label = vals[1]
                nova_cor = vals[2] if len(vals) > 2 else ""
                novo_texto_visivel = vals[3] if len(vals) > 3 else ""
                novo_tam_fonte = dialogo.obter_tamanho_fonte()
                novo_preenchido = dialogo.obter_preenchido()

                estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
                self.pt_dict["uid"] = novo_id
                self.pt_dict["rotulo"] = novo_label
                self.pt_dict.pop("id", None)
                self.pt_dict.pop("label", None)
                if nova_cor:
                    self.pt_dict["cor"] = nova_cor
                elif "cor" in self.pt_dict:
                    del self.pt_dict["cor"]
                if novo_texto_visivel:
                    self.pt_dict["texto_visivel"] = novo_texto_visivel
                elif "texto_visivel" in self.pt_dict:
                    del self.pt_dict["texto_visivel"]
                if novo_tam_fonte > 0:
                    self.pt_dict["tamanho_fonte"] = novo_tam_fonte
                else:
                    self.pt_dict.pop("tamanho_fonte", None)
                if novo_preenchido:
                    self.pt_dict["preenchido"] = True
                else:
                    self.pt_dict.pop("preenchido", None)

                self.atualizar_estilo_visual()
                self.atualizar_texto_exibicao()
                if hasattr(self, "atualizar_posicao_texto"):
                    self.atualizar_posicao_texto()
                registrar_movimento_final(self, estado_inicial)

        elif acao == acao_deletar:
            if callback_deletar:
                callback_deletar(self)


class ItemBoundingRetangulo(QGraphicsRectItem, BaseItemPOI):
    """Representa visualmente uma área de interesse retangular no editor de mapas. Permite redimensionamento pelos cantos e rotação."""

    def __init__(
        self,
        pt_dict: dict[str, Any],
        callback_deletar: Any,
        callback_mudanca: Any | None = None,
        callback_converter: Any | None = None,
    ) -> None:
        super().__init__()
        self.callback_deletar = callback_deletar
        self.callback_converter = callback_converter
        self.configurar_comum(pt_dict, callback_mudanca)

        box = pt_dict.get("retangulo", pt_dict.get("retangulo", {}))
        w, h = box["comprimento"], box["largura"]
        self.setRect(0, 0, w, h)
        self.setPos(box["x"] - w / 2, box["y"] - h / 2)
        self.setRotation(box.get("angulo_graus_x100", 0) / 100.0)

        self.setPen(self.pen_poi)
        self.setBrush(self.brush_poi)
        self.setTransformOriginPoint(self.rect().center())
        self.atualizar_posicao_texto()
        self.inicializando = False

    def atualizar_posicao_texto(self) -> None:
        rect = self.rect()
        if "retangulo" in self.pt_dict and rect.width() > 0 and rect.height() > 0:
            self.pt_dict["retangulo"]["comprimento"] = int(round(rect.width()))
            self.pt_dict["retangulo"]["largura"] = int(round(rect.height()))
        self.atualizar_fonte_texto()
        rect_t = self.item_texto.boundingRect()
        self.item_texto.setPos(
            rect.center().x() - rect_t.width() / 2, rect.center().y() - rect_t.height() / 2
        )

    def carregar_de_dict(self, pt_dict: dict[str, Any]) -> None:
        self.inicializando = True
        if "cor" not in pt_dict:
            self.pt_dict.pop("cor", None)
        if "tamanho_fonte" not in pt_dict:
            self.pt_dict.pop("tamanho_fonte", None)
        if "texto_visivel" not in pt_dict:
            self.pt_dict.pop("texto_visivel", None)
        if "preenchido" not in pt_dict:
            self.pt_dict.pop("preenchido", None)
        self.pt_dict.update(pt_dict)
        box = self.pt_dict["retangulo"]
        w, h = box["comprimento"], box["largura"]
        self.setRect(0, 0, w, h)
        self.setPos(box["x"] - w / 2, box["y"] - h / 2)
        self.setRotation(box.get("angulo_graus_x100", 0) / 100.0)
        self.setTransformOriginPoint(self.rect().center())
        self.atualizar_estilo_visual()
        self.atualizar_texto_exibicao()
        self.atualizar_posicao_texto()
        self.inicializando = False

    def contextMenuEvent(self, evento: Any) -> None:
        acoes_extras = []
        if getattr(self, "callback_converter", None):
            acoes_extras.append(
                (
                    "Converter para Círculo",
                    lambda: self.callback_converter(self) if self.callback_converter else None,
                )
            )
        self.tratar_menu_contexto(evento, self.callback_deletar, acoes_extras)

    def mousePressEvent(self, evento: Any) -> None:
        if hasattr(self, "clique_handler") and self.clique_handler and hasattr(self, "pt_dict"):
            if self.clique_handler(self.obter_uid()):
                evento.accept()
                return
        self._estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
        if evento.modifiers() == Qt.KeyboardModifier.ControlModifier:
            self.redimensionando = True
            self.rect_inicio_redim = self.rect()
            self.setTransformOriginPoint(self.rect_inicio_redim.center())
            self.centro_cena_inicio_redim = self.mapToScene(self.rect_inicio_redim.center())
            self.rotacao_inicio_redim = self.rotation()

            delta_inicio_cena = evento.scenePos() - self.centro_cena_inicio_redim
            transf_inv = QTransform().rotate(-self.rotacao_inicio_redim)
            delta_inicio_local = transf_inv.map(delta_inicio_cena)
            self.dist_inicio_redim_abs = QPointF(
                abs(delta_inicio_local.x()), abs(delta_inicio_local.y())
            )

            evento.accept()
        elif evento.modifiers() == Qt.KeyboardModifier.ShiftModifier:
            self.rotacionando = True
            centro = self.mapToScene(self.rect().center())
            diff = evento.scenePos() - centro
            self.offset_angulo_inicio_rot = (
                math.degrees(math.atan2(diff.y(), diff.x())) - self.rotation()
            )
            evento.accept()
        else:
            self._arrastando_mouse = True
            self._alt_suspenso = bool(evento.modifiers() & Qt.KeyboardModifier.AltModifier)
            super().mousePressEvent(evento)

    def mouseMoveEvent(self, evento: Any) -> None:
        self._alt_suspenso = (
            bool(evento.modifiers() & Qt.KeyboardModifier.AltModifier)
            if hasattr(evento, "modifiers")
            else False
        )
        if hasattr(self, "redimensionando") and self.redimensionando:
            mouse_cena = evento.scenePos()
            delta_cena = mouse_cena - self.centro_cena_inicio_redim
            transf_inv = QTransform().rotate(-self.rotacao_inicio_redim)
            delta_local = transf_inv.map(delta_cena)

            diff_x = abs(delta_local.x()) - self.dist_inicio_redim_abs.x()
            diff_y = abs(delta_local.y()) - self.dist_inicio_redim_abs.y()

            novo_w = max(5, round(self.rect_inicio_redim.width() + 2 * diff_x))
            novo_h = max(5, round(self.rect_inicio_redim.height() + 2 * diff_y))

            self.setRect(0, 0, novo_w, novo_h)
            novo_centro = self.rect().center()
            self.setTransformOriginPoint(novo_centro)
            self.setPos(self.centro_cena_inicio_redim - novo_centro)
            self.atualizar_posicao_texto()
            evento.accept()
        elif hasattr(self, "rotacionando") and self.rotacionando:
            centro = self.mapToScene(self.rect().center())
            diff = evento.scenePos() - centro
            angulo_atual = math.degrees(math.atan2(diff.y(), diff.x()))
            self.setRotation(angulo_atual - self.offset_angulo_inicio_rot)
            evento.accept()
        else:
            super().mouseMoveEvent(evento)

    def mouseReleaseEvent(self, evento: Any) -> None:
        self.redimensionando = False
        self.rotacionando = False
        self._arrastando_mouse = False
        cena_atual = self.scene()
        if cena_atual is not None and hasattr(cena_atual, "widget_editor"):
            cena_atual.widget_editor.ocultar_mira_snap()
        super().mouseReleaseEvent(evento)
        registrar_movimento_final(self, getattr(self, "_estado_inicial", None))

    def itemChange(self, mudanca: Any, valor: Any) -> Any:
        if mudanca == QGraphicsRectItem.GraphicsItemChange.ItemPositionChange:
            cena_atual = self.scene()
            if cena_atual:
                if getattr(self, "_arrastando_mouse", False) and hasattr(
                    cena_atual, "widget_editor"
                ):
                    centro_prop = valor + self.rect().center()
                    centro_snap = cena_atual.widget_editor.aplicar_snap_poi_discreto(
                        centro_prop,
                        uid_ignorar=self.obter_uid(),
                        alt_pressionado=getattr(self, "_alt_suspenso", False),
                    )
                    pos_ajustada = centro_snap - self.rect().center()
                    return QPointF(round(pos_ajustada.x()), round(pos_ajustada.y()))
                return QPointF(round(valor.x()), round(valor.y()))
        elif mudanca == QGraphicsRectItem.GraphicsItemChange.ItemPositionHasChanged:
            self.marcar_alterado()
        return super().itemChange(mudanca, valor)

    def obter_dict_atualizado(self) -> dict[str, Any]:
        rect = self.rect()
        dados_box = {
            "x": int(round(self.x() + rect.width() / 2)),
            "y": int(round(self.y() + rect.height() / 2)),
            "comprimento": int(round(rect.width())),
            "largura": int(round(rect.height())),
        }
        angulo = self.rotation()
        while angulo > 360:
            angulo -= 360
        while angulo < -360:
            angulo += 360

        angulo_escalonado = int(round(angulo * 100))
        if angulo_escalonado != 0:
            dados_box["angulo_graus_x100"] = angulo_escalonado

        self.pt_dict["retangulo"] = dados_box
        return self.pt_dict


class ItemBoundingQuadrado(QGraphicsRectItem, BaseItemPOI):
    """Representa visualmente uma área de interesse quadrada no editor de mapas. Mantém proporção 1:1 e permite redimensionamento preservando os eixos centrais."""

    def __init__(
        self,
        pt_dict: dict[str, Any],
        callback_deletar: Any,
        callback_mudanca: Any | None = None,
        callback_converter: Any | None = None,
    ) -> None:
        super().__init__()
        self.callback_deletar = callback_deletar
        self.callback_converter = callback_converter
        self.configurar_comum(pt_dict, callback_mudanca)

        box = pt_dict.get("quadrado", {})
        lado = box["lado"]
        self.setRect(0, 0, lado, lado)
        self.setPos(box["x"] - lado / 2, box["y"] - lado / 2)

        self.setPen(self.pen_poi)
        self.setBrush(self.brush_poi)
        self.setTransformOriginPoint(self.rect().center())
        self.atualizar_posicao_texto()
        self.inicializando = False

    def atualizar_posicao_texto(self) -> None:
        rect = self.rect()
        if "quadrado" in self.pt_dict and rect.width() > 0:
            self.pt_dict["quadrado"]["lado"] = int(round(rect.width()))
        self.atualizar_fonte_texto()
        rect_t = self.item_texto.boundingRect()
        self.item_texto.setPos(
            rect.center().x() - rect_t.width() / 2, rect.center().y() - rect_t.height() / 2
        )

    def carregar_de_dict(self, pt_dict: dict[str, Any]) -> None:
        self.inicializando = True
        if "cor" not in pt_dict:
            self.pt_dict.pop("cor", None)
        if "tamanho_fonte" not in pt_dict:
            self.pt_dict.pop("tamanho_fonte", None)
        if "texto_visivel" not in pt_dict:
            self.pt_dict.pop("texto_visivel", None)
        if "preenchido" not in pt_dict:
            self.pt_dict.pop("preenchido", None)
        self.pt_dict.update(pt_dict)
        box = self.pt_dict["quadrado"]
        lado = box["lado"]
        self.setRect(0, 0, lado, lado)
        self.setPos(box["x"] - lado / 2, box["y"] - lado / 2)
        self.setTransformOriginPoint(self.rect().center())
        self.atualizar_estilo_visual()
        self.atualizar_texto_exibicao()
        self.atualizar_posicao_texto()
        self.inicializando = False

    def contextMenuEvent(self, evento: Any) -> None:
        acoes_extras = []
        if getattr(self, "callback_converter", None):
            acoes_extras.append(
                (
                    "Converter para Círculo",
                    lambda: self.callback_converter(self) if self.callback_converter else None,
                )
            )
        self.tratar_menu_contexto(evento, self.callback_deletar, acoes_extras)

    def mousePressEvent(self, evento: Any) -> None:
        if hasattr(self, "clique_handler") and self.clique_handler and hasattr(self, "pt_dict"):
            if self.clique_handler(self.obter_uid()):
                evento.accept()
                return
        self._estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
        if evento.modifiers() == Qt.KeyboardModifier.ControlModifier:
            self.redimensionando = True
            self.rect_inicio_redim = self.rect()
            self.setTransformOriginPoint(self.rect_inicio_redim.center())
            self.centro_cena_inicio_redim = self.mapToScene(self.rect_inicio_redim.center())

            delta_inicio_cena = evento.scenePos() - self.centro_cena_inicio_redim
            self.dist_inicio_redim_abs = QPointF(
                abs(delta_inicio_cena.x()), abs(delta_inicio_cena.y())
            )

            evento.accept()
        else:
            self._arrastando_mouse = True
            self._alt_suspenso = bool(evento.modifiers() & Qt.KeyboardModifier.AltModifier)
            super().mousePressEvent(evento)

    def mouseMoveEvent(self, evento: Any) -> None:
        self._alt_suspenso = (
            bool(evento.modifiers() & Qt.KeyboardModifier.AltModifier)
            if hasattr(evento, "modifiers")
            else False
        )
        if hasattr(self, "redimensionando") and self.redimensionando:
            mouse_cena = evento.scenePos()
            delta_cena = mouse_cena - self.centro_cena_inicio_redim

            diff_x = abs(delta_cena.x()) - self.dist_inicio_redim_abs.x()
            diff_y = abs(delta_cena.y()) - self.dist_inicio_redim_abs.y()

            diff = max(diff_x, diff_y)
            novo_lado = max(5, round(self.rect_inicio_redim.width() + 2 * diff))

            self.setRect(0, 0, novo_lado, novo_lado)
            novo_centro = self.rect().center()
            self.setTransformOriginPoint(novo_centro)
            self.setPos(self.centro_cena_inicio_redim - novo_centro)
            self.atualizar_posicao_texto()
            evento.accept()
        else:
            super().mouseMoveEvent(evento)

    def mouseReleaseEvent(self, evento: Any) -> None:
        self.redimensionando = False
        self._arrastando_mouse = False
        cena_atual = self.scene()
        if cena_atual is not None and hasattr(cena_atual, "widget_editor"):
            cena_atual.widget_editor.ocultar_mira_snap()
        super().mouseReleaseEvent(evento)
        registrar_movimento_final(self, getattr(self, "_estado_inicial", None))

    def itemChange(self, mudanca: Any, valor: Any) -> Any:
        if mudanca == QGraphicsRectItem.GraphicsItemChange.ItemPositionChange:
            cena_atual = self.scene()
            if cena_atual:
                if getattr(self, "_arrastando_mouse", False) and hasattr(
                    cena_atual, "widget_editor"
                ):
                    centro_prop = valor + self.rect().center()
                    centro_snap = cena_atual.widget_editor.aplicar_snap_poi_discreto(
                        centro_prop,
                        uid_ignorar=self.obter_uid(),
                        alt_pressionado=getattr(self, "_alt_suspenso", False),
                    )
                    pos_ajustada = centro_snap - self.rect().center()
                    return QPointF(round(pos_ajustada.x()), round(pos_ajustada.y()))
                return QPointF(round(valor.x()), round(valor.y()))
        elif mudanca == QGraphicsRectItem.GraphicsItemChange.ItemPositionHasChanged:
            self.marcar_alterado()
        return super().itemChange(mudanca, valor)

    def obter_dict_atualizado(self) -> dict[str, Any]:
        rect = self.rect()
        dados_box = {
            "x": int(round(self.x() + rect.width() / 2)),
            "y": int(round(self.y() + rect.height() / 2)),
            "lado": int(round(rect.width())),
        }
        self.pt_dict["quadrado"] = dados_box
        return self.pt_dict


class ItemBoundingCirculo(QGraphicsEllipseItem, BaseItemPOI):
    """Representa visualmente uma área de interesse circular no editor de mapas. Trata redimensionamento radial a partir do centro."""

    def __init__(
        self,
        pt_dict: dict[str, Any],
        callback_deletar: Any,
        callback_mudanca: Any | None = None,
        callback_converter: Any | None = None,
    ) -> None:
        super().__init__()
        self.callback_deletar = callback_deletar
        self.callback_converter = callback_converter
        self.configurar_comum(pt_dict, callback_mudanca)

        circ = pt_dict.get("circulo", pt_dict.get("circulo", {}))
        r = circ["raio"]
        self.setRect(-r, -r, 2 * r, 2 * r)
        self.setPos(circ["x"], circ["y"])

        self.setPen(self.pen_poi)
        self.setBrush(self.brush_poi)
        self.atualizar_posicao_texto()
        self.inicializando = False

    def atualizar_posicao_texto(self) -> None:
        rect = self.rect()
        if "circulo" in self.pt_dict and rect.width() > 0:
            self.pt_dict["circulo"]["raio"] = int(round(rect.width() / 2))
        self.atualizar_fonte_texto()
        rect_t = self.item_texto.boundingRect()
        self.item_texto.setPos(-rect_t.width() / 2, -rect_t.height() / 2)

    def carregar_de_dict(self, pt_dict: dict[str, Any]) -> None:
        self.inicializando = True
        if "cor" not in pt_dict:
            self.pt_dict.pop("cor", None)
        if "tamanho_fonte" not in pt_dict:
            self.pt_dict.pop("tamanho_fonte", None)
        if "texto_visivel" not in pt_dict:
            self.pt_dict.pop("texto_visivel", None)
        if "preenchido" not in pt_dict:
            self.pt_dict.pop("preenchido", None)
        self.pt_dict.update(pt_dict)
        circ = self.pt_dict["circulo"]
        r = circ["raio"]
        self.setRect(-r, -r, 2 * r, 2 * r)
        self.setPos(circ["x"], circ["y"])
        self.atualizar_estilo_visual()
        self.atualizar_texto_exibicao()
        self.atualizar_posicao_texto()
        self.inicializando = False

    def contextMenuEvent(self, evento: Any) -> None:
        acoes_extras = []
        if getattr(self, "callback_converter", None):
            acoes_extras.append(
                (
                    "Converter para Retângulo",
                    lambda: self.callback_converter(self) if self.callback_converter else None,
                )
            )
        self.tratar_menu_contexto(evento, self.callback_deletar, acoes_extras)

    def mousePressEvent(self, evento: Any) -> None:
        if hasattr(self, "clique_handler") and self.clique_handler and hasattr(self, "pt_dict"):
            if self.clique_handler(self.obter_uid()):
                evento.accept()
                return
        self._estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
        if evento.modifiers() == Qt.KeyboardModifier.ControlModifier:
            self.redimensionando = True
            self.pos_inicio_redim = evento.pos()
            self.rect_inicio_redim = self.rect()
            evento.accept()
        else:
            self._arrastando_mouse = True
            self._alt_suspenso = bool(evento.modifiers() & Qt.KeyboardModifier.AltModifier)
            super().mousePressEvent(evento)

    def mouseMoveEvent(self, evento: Any) -> None:
        self._alt_suspenso = (
            bool(evento.modifiers() & Qt.KeyboardModifier.AltModifier)
            if hasattr(evento, "modifiers")
            else False
        )
        if hasattr(self, "redimensionando") and self.redimensionando:
            delta = evento.pos() - self.pos_inicio_redim
            r = max(5, round(self.rect_inicio_redim.width() / 2 + delta.x()))
            self.setRect(-r, -r, 2 * r, 2 * r)
            self.atualizar_posicao_texto()
            evento.accept()
        else:
            super().mouseMoveEvent(evento)

    def mouseReleaseEvent(self, evento: Any) -> None:
        self.redimensionando = False
        self._arrastando_mouse = False
        cena_atual = self.scene()
        if cena_atual is not None and hasattr(cena_atual, "widget_editor"):
            cena_atual.widget_editor.ocultar_mira_snap()
        super().mouseReleaseEvent(evento)
        registrar_movimento_final(self, getattr(self, "_estado_inicial", None))

    def itemChange(self, mudanca: Any, valor: Any) -> Any:
        if mudanca == QGraphicsEllipseItem.GraphicsItemChange.ItemPositionChange:
            cena_atual = self.scene()
            if cena_atual:
                if getattr(self, "_arrastando_mouse", False) and hasattr(
                    cena_atual, "widget_editor"
                ):
                    centro_snap = cena_atual.widget_editor.aplicar_snap_poi_discreto(
                        valor,
                        uid_ignorar=self.obter_uid(),
                        alt_pressionado=getattr(self, "_alt_suspenso", False),
                    )
                    return QPointF(round(centro_snap.x()), round(centro_snap.y()))
                return QPointF(round(valor.x()), round(valor.y()))
        elif mudanca == QGraphicsEllipseItem.GraphicsItemChange.ItemPositionHasChanged:
            self.marcar_alterado()
        return super().itemChange(mudanca, valor)

    def obter_dict_atualizado(self) -> dict[str, Any]:
        r = int(round(self.rect().width() / 2))
        self.pt_dict["circulo"] = {"x": int(round(self.x())), "y": int(round(self.y())), "raio": r}
        return self.pt_dict


class AlcaVertice(QGraphicsEllipseItem):
    def __init__(self, indice: int, pai: Any) -> None:
        super().__init__(-7, -7, 14, 14, pai)
        self.indice = indice
        self.item_pai = pai
        if hasattr(pai, "obter_cor_ativa"):
            cor = pai.obter_cor_ativa()
        else:
            cor = (
                QColor(100, 100, 255)
                if isinstance(pai, ItemBoundingPoligono)
                else QColor(100, 255, 100)
            )
        self.setBrush(QBrush(cor))
        self.setPen(QPen(QColor(0, 0, 0), 1))
        self.setFlag(QGraphicsEllipseItem.GraphicsItemFlag.ItemIsMovable)
        self.setFlag(QGraphicsEllipseItem.GraphicsItemFlag.ItemIsSelectable)
        self.setFlag(QGraphicsEllipseItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def itemChange(self, mudanca: Any, valor: Any) -> Any:
        if mudanca == QGraphicsEllipseItem.GraphicsItemChange.ItemPositionChange:
            cena_atual = self.scene()
            if cena_atual:
                alvo_pos = valor
                if getattr(self, "_arrastando_mouse", False) and hasattr(
                    cena_atual, "widget_editor"
                ):
                    uid_pai = (
                        self.item_pai.obter_uid() if hasattr(self.item_pai, "obter_uid") else ""
                    )
                    pos_cena = self.item_pai.pos() + valor
                    snap_cena = cena_atual.widget_editor.aplicar_snap_poi_discreto(
                        pos_cena,
                        uid_ignorar=uid_pai,
                        alt_pressionado=getattr(self, "_alt_suspenso", False),
                    )
                    alvo_pos = snap_cena - self.item_pai.pos()
                novo_valor = QPointF(round(alvo_pos.x()), round(alvo_pos.y()))
                self.item_pai.atualizar_ponto(self.indice, novo_valor)
                return novo_valor
            else:
                self.item_pai.atualizar_ponto(self.indice, valor)
        return super().itemChange(mudanca, valor)

    def mousePressEvent(self, evento: Any) -> None:
        if hasattr(self, "clique_handler") and self.clique_handler and hasattr(self, "pt_dict"):
            uid = (
                getattr(self.item_pai, "obter_uid", lambda: "")()
                if hasattr(self, "item_pai")
                else ""
            )
            if self.clique_handler(uid):
                evento.accept()
                return
        self._arrastando_mouse = True
        self._alt_suspenso = bool(evento.modifiers() & Qt.KeyboardModifier.AltModifier)
        self.item_pai._estado_inicial = copy.deepcopy(self.item_pai.obter_dict_atualizado())
        super().mousePressEvent(evento)

    def mouseMoveEvent(self, evento: Any) -> None:
        self._alt_suspenso = (
            bool(evento.modifiers() & Qt.KeyboardModifier.AltModifier)
            if hasattr(evento, "modifiers")
            else False
        )
        super().mouseMoveEvent(evento)

    def mouseReleaseEvent(self, evento: Any) -> None:
        self._arrastando_mouse = False
        cena_atual = self.scene()
        if cena_atual is not None and hasattr(cena_atual, "widget_editor"):
            cena_atual.widget_editor.ocultar_mira_snap()
        super().mouseReleaseEvent(evento)
        registrar_movimento_final(self.item_pai, getattr(self.item_pai, "_estado_inicial", None))


class ItemBoundingPoligono(QGraphicsPolygonItem, BaseItemPOI):
    """Representa visualmente uma área de interesse de polígono livre no editor de mapas. Permite adicionar e mover vértices (alças) individualmente."""

    def __init__(
        self, pt_dict: dict[str, Any], callback_deletar: Any, callback_mudanca: Any | None = None
    ) -> None:
        super().__init__()
        self.callback_deletar = callback_deletar
        self.configurar_comum(pt_dict, callback_mudanca)

        coords = pt_dict.get("poligono", pt_dict.get("poligono", {}))["coordenadas"]
        self.pontos = [QPointF(coords[i], coords[i + 1]) for i in range(0, len(coords), 2)]

        self.setPolygon(QPolygonF(self.pontos))

        self.redimensionando = False
        self.rotacionando = False

        self.alcas = []
        for i, p in enumerate(self.pontos):
            alca = AlcaVertice(i, self)
            alca.setPos(p)
            self.alcas.append(alca)

        self.atualizar_estilo_visual()
        self.atualizar_posicao_texto()
        self.inicializando = False

    def carregar_de_dict(self, pt_dict: dict[str, Any]) -> None:
        self.inicializando = True
        if "cor" not in pt_dict:
            self.pt_dict.pop("cor", None)
        self.pt_dict.update(pt_dict)
        coords = self.pt_dict["poligono"]["coordenadas"]
        self.pontos = [QPointF(coords[i], coords[i + 1]) for i in range(0, len(coords), 2)]
        self.setPos(0, 0)
        self.setPolygon(QPolygonF(self.pontos))

        # Reconstrói as alças
        if self.scene():
            for alca in self.alcas:
                self.scene().removeItem(alca)
        self.alcas.clear()
        for i, p in enumerate(self.pontos):
            alca = AlcaVertice(i, self)
            alca.setPos(p)
            self.alcas.append(alca)
        self.atualizar_estilo_visual()
        self.atualizar_posicao_texto()
        id_atual = self.pt_dict.get("uid", self.pt_dict.get("id", ""))
        label_atual = self.pt_dict.get("rotulo", self.pt_dict.get("label", ""))
        self.item_texto.setPlainText(str(id_atual if id_atual else label_atual))
        cast(Any, self).setToolTip(f"ID: {id_atual} | Label: {label_atual}")
        self.inicializando = False

    def atualizar_ponto(self, indice: int, pos: QPointF) -> None:
        self.pontos[indice] = pos
        self.setPolygon(QPolygonF(self.pontos))
        self.atualizar_posicao_texto()
        self.marcar_alterado()

    def mousePressEvent(self, evento: Any) -> None:
        if hasattr(self, "clique_handler") and self.clique_handler and hasattr(self, "pt_dict"):
            if self.clique_handler(self.obter_uid()):
                evento.accept()
                return
        self._estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
        super().mousePressEvent(evento)

    def mouseReleaseEvent(self, evento: Any) -> None:
        super().mouseReleaseEvent(evento)
        registrar_movimento_final(self, getattr(self, "_estado_inicial", None))

    def atualizar_posicao_texto(self) -> None:
        if not self.pontos:
            return
        min_x = min(p.x() for p in self.pontos)
        min_y = min(p.y() for p in self.pontos)
        self.atualizar_pos_texto(min_x, min_y)

    def itemChange(self, mudanca: Any, valor: Any) -> Any:
        if mudanca == QGraphicsPolygonItem.GraphicsItemChange.ItemPositionChange:
            if self.scene():
                return QPointF(round(valor.x()), round(valor.y()))
        elif mudanca == QGraphicsPolygonItem.GraphicsItemChange.ItemPositionHasChanged:
            self.marcar_alterado()
        return super().itemChange(mudanca, valor)

    def contextMenuEvent(self, evento: Any) -> None:
        def callback_add_ponto() -> None:
            p = self.mapFromScene(evento.pos())
            self.pontos.append(p)
            self.setPolygon(QPolygonF(self.pontos))
            alca = AlcaVertice(len(self.pontos) - 1, self)
            alca.setPos(p)
            self.alcas.append(alca)
            self.atualizar_posicao_texto()
            self.marcar_alterado()

        acoes_extras = [("Adicionar Ponto", callback_add_ponto)]
        self.tratar_menu_contexto(evento, self.callback_deletar, acoes_extras)

    def obter_dict_atualizado(self) -> dict[str, Any]:
        pos = self.pos()
        coords = []
        for p in self.pontos:
            coords.append(int(round(p.x() + pos.x())))
            coords.append(int(round(p.y() + pos.y())))
        self.pt_dict["poligono"] = {"coordenadas": coords}
        return self.pt_dict


class AlcaNoTrajeto(QGraphicsEllipseItem):
    """Representa a alça interativa de um nó em uma linha de traçado seguindo o padrão FEMEMG."""

    MAPA_STR_PARA_INT: dict[str, int] = {
        "PASSAGEM": 0,
        "CIRCULO_IDENTIFICADOR": 1,
        "INICIO_BASE": 1,
        "INICIO_AGACHADO": 2,
        "PROTECAO_FIXA": 3,
        "PARADA_INTERMEDIARIA": 4,
        "TOP_PARADA": 5,
        "CRUX": 6,
        "PROTECAO_MOVEL": 7,
        "PROTECAO_PITON": 8,
        "PROTECAO_FITA": 9,
        "BURACO_CLIFF": 10,
        "FIM_TOP": 11,
        "TOP_CIRCULO": 11,
        "FIM_CIRCULO": 11,
        "SETA_DIRECIONAL": 12,
        "SETA": 12,
        "DINAMICO": 12,
        "MOVIMENTO": 12,
    }

    MAPA_NOMES_TIPOS: dict[int, str] = {
        0: "Invisível (Curva)",
        1: "Círculo Identificador",
        2: "Círculo Identificador (Sit Start)",
        3: "Proteção Fixa [X]",
        4: "Parada Intermediária [XX]",
        5: "Top / Parada Final [XX]",
        6: "Crux (Chave)",
        7: "Proteção Móvel [△]",
        8: "Píton",
        9: "Fita",
        10: "Buraco de Cliff",
        11: "Círculo Identificador",
        12: "Seta Direcional (Dinâmico / Bote)",
    }

    @classmethod
    def normalizar_tipo_int(cls, tipo_val: Any) -> int:
        if isinstance(tipo_val, int):
            return tipo_val
        if isinstance(tipo_val, str):
            val_upper = tipo_val.strip().upper()
            if val_upper in cls.MAPA_STR_PARA_INT:
                return cls.MAPA_STR_PARA_INT[val_upper]
            try:
                return int(val_upper)
            except ValueError:
                return 0
        return 0

    def obter_tipo_int(self) -> int:
        return self.normalizar_tipo_int(self.no_dict.get("tipo", 0))

    @classmethod
    def obter_nome_tipo(cls, tipo: Any) -> str:
        t_int = cls.normalizar_tipo_int(tipo)
        return cls.MAPA_NOMES_TIPOS.get(t_int, f"Tipo {tipo}")

    def __init__(self, indice: int, no_dict: dict[str, Any], item_pai: "ItemTrajetoLinha") -> None:
        super().__init__(-11, -11, 22, 22, item_pai)
        self.indice = indice
        self.no_dict = no_dict
        self.item_pai = item_pai
        self.redimensionando_no = False
        self.pos_inicio_redim = QPointF()
        self.raio_inicio_redim = 19
        movel = True
        cena = item_pai.scene() if hasattr(item_pai, "scene") else None
        widget = getattr(cena, "widget_editor", None) if cena else None
        if widget and getattr(widget, "modo_linkagem", False):
            movel = False
        self.setFlag(QGraphicsEllipseItem.GraphicsItemFlag.ItemIsMovable, movel)
        self.setFlag(QGraphicsEllipseItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)
        self.setFlag(QGraphicsEllipseItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setZValue(120)
        self.atualizar_estilo()

    @classmethod
    def obter_familia_tipo(cls, tipo: int) -> str:
        """Agrupa tipos de nós por família de escala visual para resetar raios incompatíveis."""
        if tipo == 0:
            return "passagem"
        if tipo in (1, 2, 11):
            return "circulo"
        return "simbolo"

    @classmethod
    def obter_raio_padrao_tipo(cls, tipo: int) -> int:
        if tipo in (1, 2, 11):
            return 19
        if tipo in (3, 4, 5, 12):
            return 8
        if tipo in (7, 8, 9):
            return 9
        if tipo == 10:
            return 5
        if tipo == 6:
            return 10
        return 4

    def obter_raio(self) -> int:
        tipo = self.obter_tipo_int()
        if tipo == 0:
            return 4
        r = int(self.no_dict.get("raio", 0) or 0)
        if r > 0:
            return r
        return self.obter_raio_padrao_tipo(tipo)

    def obter_cor_no(self) -> str:
        """Retorna a cor individual do nó em formato hexadecimal, ou string vazia se herdar da linha."""
        return str(self.no_dict.get("cor", "") or "").strip()

    def obter_cor_efetiva(self) -> QColor:
        """Resolve a cor do símbolo estritamente como no.cor se definida, senão linha.cor (sem fallback fixo)."""
        cor_no = self.obter_cor_no()
        if cor_no:
            return QColor(cor_no)
        return QColor(self.item_pai.cor_hex)

    def obter_tamanho_fonte(self) -> int:
        tf = int(self.no_dict.get("tamanho_fonte", 0) or 0)
        if tf > 0:
            return tf
        r = self.obter_raio()
        rotulo = self.obter_rotulo_exibicao()
        if len(rotulo) <= 1:
            return max(10, int(round(r * 1.50)))
        elif len(rotulo) == 2:
            return max(9, int(round(r * 1.30)))
        else:
            return max(8, int(round(r * 1.15)))

    def _obter_angulo_tangente(self) -> float:
        """Calcula o ângulo em graus da tangente no nó para orientar marcadores como a Seta Direcional."""
        nos = self.item_pai.pt_dict.get("linha", {}).get("conteudo", {}).get("nos", [])
        if len(nos) >= 2 and 0 <= self.indice < len(nos):
            if self.indice == 0:
                dx = nos[1].get("x", 0) - nos[0].get("x", 0)
                dy = nos[1].get("y", 0) - nos[0].get("y", 0)
            elif self.indice == len(nos) - 1:
                dx = nos[-1].get("x", 0) - nos[-2].get("x", 0)
                dy = nos[-1].get("y", 0) - nos[-2].get("y", 0)
            else:
                dx = nos[self.indice + 1].get("x", 0) - nos[self.indice - 1].get("x", 0)
                dy = nos[self.indice + 1].get("y", 0) - nos[self.indice - 1].get("y", 0)
            return math.degrees(math.atan2(dy, dx))
        return 0.0

    def obter_rotulo_exibicao(self) -> str:
        rotulo = str(self.no_dict.get("rotulo", "") or "")
        if rotulo:
            return rotulo
        tipo = self.obter_tipo_int()
        if tipo in (1, 2, 11):  # Círculo Identificador (começo, meio, fim)
            id_via = str(self.item_pai.pt_dict.get("id", "") or "")
            if id_via and self.indice == 0:
                return id_via
            elif id_via:
                return id_via
            return str(self.indice + 1)
        if tipo == 6:  # CRUX
            return "X"
        return ""

    def atualizar_estilo(self) -> None:
        tipo = self.obter_tipo_int()
        nome_tipo = self.obter_nome_tipo(tipo)
        rotulo = self.obter_rotulo_exibicao()
        r = self.obter_raio()

        if tipo in (1, 2, 11):  # Círculos Identificadores (começo, meio, fim livre)
            self.setRect(-r, -r, 2 * r, 2 * r)
            desc = "Círculo Identificador (Sit Start)" if tipo == 2 else "Círculo Identificador"
            self.setToolTip(f"{desc} - {rotulo}" if rotulo else desc)
        elif tipo == 3:  # Proteção Fixa (X) - FEMEMG B3-g
            self.setRect(-r, -r, 2 * r, 2 * r)
            self.setToolTip("Proteção Fixa [X] (Grampo/Chapeleta)")
        elif tipo in (4, 5):  # Parada Intermediária / Top (XX)
            fator = r / 8.0
            rx = max(6, int(round(12 * fator)))
            ry = max(4, int(round(7 * fator)))
            self.setRect(-rx, -ry, 2 * rx, 2 * ry)
            self.setToolTip(f"{nome_tipo}")
        elif tipo == 7:  # Proteção Móvel (△) - FEMEMG B3-h
            self.setRect(-r, -r, 2 * r, 2 * r)
            self.setToolTip("Proteção Móvel [△] (Friends/Camalots/Nuts)")
        elif tipo == 8:  # Píton - FEMEMG B3-i
            self.setRect(-r, -r, 2 * r, 2 * r)
            self.setToolTip("Proteção Tipo Píton")
        elif tipo == 9:  # Fita - FEMEMG B3-j
            self.setRect(-r, -r, 2 * r, 2 * r)
            self.setToolTip("Proteção em Fita (Bico/Bloco/Árvore)")
        elif tipo == 10:  # Buraco de Cliff - FEMEMG B3-f
            self.setRect(-r, -r, 2 * r, 2 * r)
            self.setToolTip("Buraco de Cliff")
        elif tipo == 6:  # Crux
            self.setRect(-r, -r, 2 * r, 2 * r)
            self.setToolTip("Crux (Lance Chave)")
        elif tipo == 12:  # Seta Direcional (Dinâmico / Bote)
            self.setRect(-r, -r, 2 * r, 2 * r)
            self.setToolTip("Seta Direcional (Dinâmico / Bote)")
        else:  # Passagem / Invisível (0)
            self.setRect(-r, -r, 2 * r, 2 * r)
            self.setToolTip("Invisível (Ponto de Curva)")
        self.update()

    def paint(self, painter: QPainter, option: Any, widget: QWidget | None = None) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tipo = self.obter_tipo_int()
        cor_no = self.obter_cor_no()
        cor_linha = QColor(self.item_pai.cor_hex)
        cor_base = self.obter_cor_efetiva()
        rect = self.rect()
        r = self.obter_raio()

        if tipo in (1, 2, 11):
            # Círculo Identificador no padrão Ouroboulder:
            # - Sem cor própria: fundo preto neutro (#1A1A1A) e texto branco
            # - Com cor individual definida: fundo na cor do nó e texto com contraste automático
            esta_selecionado = self.isSelected()
            if hasattr(self, "item_pai") and self.item_pai and self.item_pai.isSelected():
                esta_selecionado = True

            if cor_no:
                cor_fundo = QColor(cor_no)
                cor_texto = QColor(calcular_cor_texto_contraste(cor_fundo.name().upper(), True))
            else:
                cor_fundo = QColor(26, 26, 26)
                cor_texto = QColor(255, 255, 255)

            estilo_borda = Qt.PenStyle.DashLine if tipo == 2 else Qt.PenStyle.SolidLine
            if esta_selecionado:
                painter.setPen(
                    QPen(QColor(cor_base.red(), cor_base.green(), cor_base.blue(), 100), 3)
                )
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(rect.adjusted(1, 1, -1, -1))
                painter.setPen(QPen(cor_base, 2.5, estilo_borda))
            else:
                painter.setPen(QPen(QColor(0, 0, 0, 220), 1.2, estilo_borda))

            painter.setBrush(QBrush(cor_fundo))
            painter.drawEllipse(rect.adjusted(1, 1, -1, -1))

            rotulo = self.obter_rotulo_exibicao()
            if rotulo:
                painter.setPen(QPen(cor_texto))
                tam_fonte = self.obter_tamanho_fonte()
                fonte = QFont("Arial")
                fonte.setPixelSize(tam_fonte)
                fonte.setBold(True)
                painter.setFont(fonte)
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, rotulo)

        elif tipo == 3:
            # Proteção Fixa (X) - FEMEMG B3-g: "X" em alta visibilidade
            fator = r / 8.0
            d = max(2, int(round(5 * fator)))
            # Sombra preta externa
            painter.setPen(
                QPen(
                    QColor(0, 0, 0, 200),
                    max(2.0, 4.0 * fator),
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )
            painter.drawLine(-d, -d, d, d)
            painter.drawLine(-d, d, d, -d)
            # Traço colorido com branco
            painter.setPen(
                QPen(
                    QColor(255, 255, 255),
                    max(1.5, 2.5 * fator),
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )
            painter.drawLine(-d, -d, d, d)
            painter.drawLine(-d, d, d, -d)
            painter.setPen(
                QPen(
                    cor_base, max(1.0, 1.2 * fator), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap
                )
            )
            painter.drawLine(-d, -d, d, d)
            painter.drawLine(-d, d, d, -d)

        elif tipo in (4, 5):
            # Parada Intermediária / Top (XX): Dois "X"s lado a lado na cor efetiva do nó/linha
            fator = r / 8.0
            x1 = max(3, int(round(9 * fator)))
            x2 = max(1, int(round(2 * fator)))
            y1 = max(2, int(round(4 * fator)))
            # Sombra
            painter.setPen(
                QPen(
                    QColor(0, 0, 0, 200),
                    max(2.0, 4.0 * fator),
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )
            painter.drawLine(-x1, -y1, -x2, y1)
            painter.drawLine(-x1, y1, -x2, -y1)
            painter.drawLine(x2, -y1, x1, y1)
            painter.drawLine(x2, y1, x1, -y1)
            # Traço principal
            painter.setPen(
                QPen(
                    cor_base,
                    max(1.2, 2.2 * fator),
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )
            painter.drawLine(-x1, -y1, -x2, y1)
            painter.drawLine(-x1, y1, -x2, -y1)
            painter.drawLine(x2, -y1, x1, y1)
            painter.drawLine(x2, y1, x1, -y1)

        elif tipo == 7:
            # Proteção Móvel (△) - FEMEMG B3-h: Triângulo equilátero
            fator = r / 9.0
            d7 = 7.0 * fator
            d6 = 6.0 * fator
            triangulo = QPolygonF([QPointF(0, -d7), QPointF(-d7, d6), QPointF(d7, d6)])
            painter.setPen(QPen(QColor(0, 0, 0, 200), max(1.5, 3.0 * fator)))
            painter.setBrush(QBrush(QColor(255, 255, 255)))
            painter.drawPolygon(triangulo)
            painter.setPen(QPen(cor_base, max(1.0, 2.0 * fator)))
            painter.setBrush(QBrush(QColor(cor_base.red(), cor_base.green(), cor_base.blue(), 100)))
            painter.drawPolygon(triangulo)

        elif tipo == 8:
            # Píton - FEMEMG B3-i: Lâmina com olhal/anel
            fator = r / 9.0
            p1 = max(2, int(round(5 * fator)))
            p2 = max(1, int(round(2 * fator)))
            painter.setPen(
                QPen(
                    QColor(0, 0, 0, 200),
                    max(2.0, 4.0 * fator),
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )
            painter.drawLine(-p1, p1, p2, -p2)
            painter.setPen(
                QPen(
                    QColor(255, 255, 255),
                    max(1.5, 2.5 * fator),
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )
            painter.drawLine(-p1, p1, p2, -p2)
            painter.setPen(
                QPen(
                    cor_base, max(1.0, 1.5 * fator), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap
                )
            )
            painter.drawLine(-p1, p1, p2, -p2)
            # Olhal
            painter.setPen(QPen(QColor(0, 0, 0, 200), max(1.0, 2.0 * fator)))
            painter.setBrush(QBrush(cor_base))
            painter.drawEllipse(p2, -p1, p1, p1)

        elif tipo == 9:
            # Proteção em Fita - FEMEMG B3-j: Laço / fita cruzada
            fator = r / 9.0
            ex = max(2, int(round(4 * fator)))
            ey = max(3, int(round(6 * fator)))
            ew = max(4, int(round(8 * fator)))
            eh = max(3, int(round(7 * fator)))
            lx1 = max(1, int(round(3 * fator)))
            lx2 = max(2, int(round(5 * fator)))
            painter.setPen(QPen(QColor(0, 0, 0, 200), max(1.5, 3.0 * fator)))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(-ex, -ey, ew, eh)
            painter.drawLine(-lx1, 0, -lx2, ey)
            painter.drawLine(lx1, 0, lx2, ey)

            painter.setPen(QPen(cor_base, max(1.0, 2.0 * fator)))
            painter.drawEllipse(-ex, -ey, ew, eh)
            painter.drawLine(-lx1, 0, -lx2, ey)
            painter.drawLine(lx1, 0, lx2, ey)

        elif tipo == 10:
            # Buraco de Cliff - FEMEMG B3-f: Ponto sólido na cor efetiva com contorno contrastante
            fator = r / 5.0
            rc = max(2, int(round(3 * fator)))
            cor_contorno_cliff = QColor(calcular_cor_texto_contraste(cor_base.name().upper(), True))
            painter.setPen(QPen(cor_contorno_cliff, max(1.0, 1.0 * fator)))
            painter.setBrush(QBrush(cor_base))
            painter.drawEllipse(-rc, -rc, 2 * rc, 2 * rc)

        elif tipo == 6:
            # Crux: vermelho padrão (#FF1744) quando sem cor própria, ou cor customizada do nó
            fator = r / 10.0
            if cor_no:
                cor_crux = QColor(cor_no)
                cor_txt_crux = QColor(calcular_cor_texto_contraste(cor_crux.name().upper(), True))
            else:
                cor_crux = QColor(255, 23, 68)
                cor_txt_crux = QColor(255, 255, 255)
            painter.setPen(QPen(QColor(0, 0, 0, 200), max(1.0, 2.0 * fator)))
            painter.setBrush(QBrush(cor_crux))
            painter.drawEllipse(rect.adjusted(1, 1, -1, -1))

            painter.setPen(QPen(cor_txt_crux, max(1.0, 2.0 * fator)))
            tam_f = int(self.no_dict.get("tamanho_fonte", 0) or 0)
            if tam_f <= 0:
                tam_f = max(6, int(round(8 * fator)))
            fonte = QFont("Arial", tam_f, QFont.Weight.Bold)
            painter.setFont(fonte)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "X")

        elif tipo == 12:
            # Seta Direcional (Dinâmico / Movimento): ponta de seta orientada pela tangente
            fator = r / 8.0
            ang_deg = self._obter_angulo_tangente()
            painter.save()
            painter.rotate(ang_deg)
            seta = QPolygonF(
                [
                    QPointF(8.0 * fator, 0),
                    QPointF(-6.0 * fator, -6.0 * fator),
                    QPointF(-3.0 * fator, 0),
                    QPointF(-6.0 * fator, 6.0 * fator),
                ]
            )
            painter.setPen(
                QPen(
                    QColor(0, 0, 0, 220),
                    max(1.0, 2.0 * fator),
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                    Qt.PenJoinStyle.RoundJoin,
                )
            )
            painter.setBrush(QBrush(cor_base))
            painter.drawPolygon(seta)
            painter.restore()

        else:
            # Invisível (0) - Ponto discreto fixo apenas no editor
            painter.setPen(QPen(QColor(255, 255, 255), 1.2))
            painter.setBrush(
                QBrush(QColor(cor_linha.red(), cor_linha.green(), cor_linha.blue(), 120))
            )
            painter.drawEllipse(rect.adjusted(1, 1, -1, -1))

    def contextMenuEvent(self, evento: Any) -> None:
        menu = QMenu()
        tipo_atual = self.obter_tipo_int()
        nome_tipo_atual = self.obter_nome_tipo(tipo_atual)

        acao_titulo = menu.addAction(f"Tipo Atual: {nome_tipo_atual}")
        acao_titulo.setEnabled(False)
        fonte_titulo = acao_titulo.font()
        fonte_titulo.setBold(True)
        acao_titulo.setFont(fonte_titulo)
        menu.addSeparator()

        tipos = [
            ("Invisível (Curva)", 0),
            ("Círculo Identificador", 1),
            ("Círculo Identificador (Sit Start)", 2),
            ("Proteção Fixa [X]", 3),
            ("Proteção Móvel [△]", 7),
            ("Píton", 8),
            ("Fita", 9),
            ("Parada Intermediária [XX]", 4),
            ("Top / Parada Final [XX]", 5),
            ("Buraco de Cliff", 10),
            ("Crux (Chave)", 6),
            ("Seta Direcional (Dinâmico)", 12),
        ]

        for nome, valor in tipos:
            prefixo = "● " if tipo_atual == valor else "   "
            acao = menu.addAction(f"{prefixo}{nome}")
            acao.setCheckable(True)
            if tipo_atual == valor:
                acao.setChecked(True)
            acao.triggered.connect(lambda checked=False, v=valor: self._definir_tipo(v))

        if tipo_atual != 0:
            menu.addSeparator()
            montar_submenu_cores(
                menu=menu,
                cor_atual=self.obter_cor_no(),
                callback_definir=self._definir_cor,
                callback_personalizada=self._solicitar_cor_personalizada,
                callback_padrao=self._definir_cor_padrao,
                rotulo_padrao="Cor da Linha (Padrão)",
            )

        menu.addSeparator()
        acao_rotulo = menu.addAction("Definir Rótulo / Número do Nó...")
        acao_rotulo.triggered.connect(self._editar_rotulo)

        if tipo_atual in (1, 2, 11):
            menu.addSeparator()
            acao_raio = menu.addAction(f"Tamanho do Círculo (Raio: {self.obter_raio()}px)...")
            acao_raio.triggered.connect(self._editar_raio)

            acao_fonte = menu.addAction(f"Tamanho da Fonte ({self.obter_tamanho_fonte()}pt)...")
            acao_fonte.triggered.connect(self._editar_tamanho_fonte)
        elif tipo_atual != 0:
            menu.addSeparator()
            acao_raio = menu.addAction(f"Tamanho do Marcador (Raio: {self.obter_raio()}px)...")
            acao_raio.triggered.connect(self._editar_raio)
            if tipo_atual == 6 or self.no_dict.get("rotulo"):
                acao_fonte = menu.addAction(f"Tamanho da Fonte ({self.obter_tamanho_fonte()}pt)...")
                acao_fonte.triggered.connect(self._editar_tamanho_fonte)

        menu.addSeparator()
        total_alcas = (
            len(self.item_pai.alcas)
            if hasattr(self, "item_pai") and self.item_pai and hasattr(self.item_pai, "alcas")
            else 0
        )
        if total_alcas > 2:
            acao_remover = menu.addAction("Remover este Nó")
            acao_remover.triggered.connect(self._remover_no)
        else:
            acao_deletar_linha = menu.addAction("Deletar Linha Inteira")
            acao_deletar_linha.triggered.connect(self._deletar_linha)

        if hasattr(self, "item_pai") and self.item_pai and hasattr(self.item_pai, "alcas"):
            if 0 < self.indice < total_alcas - 1:
                menu.addSeparator()
                acao_separar = menu.addAction("Separar Traços neste Nó")
                acao_separar.triggered.connect(self._separar_traco)
            elif self.indice == 0 or self.indice == total_alcas - 1:
                menu.addSeparator()
                acao_continuar = menu.addAction("Adicionar Nova Linha a partir deste Ponto")
                acao_continuar.triggered.connect(self._continuar_nova_linha)

        pos = None
        if hasattr(evento, "screenPos"):
            sp = evento.screenPos()
            pos = sp.toPoint() if hasattr(sp, "toPoint") else sp
        elif hasattr(evento, "globalPos"):
            gp = evento.globalPos()
            pos = gp.toPoint() if hasattr(gp, "toPoint") else gp
        self._executar_menu(menu, pos)

    def definir_executor_menu(self, executor: Callable[[QMenu, Any], Any] | None) -> None:
        self._executor_menu = executor

    def _executar_menu(self, menu: QMenu, pos: Any) -> Any:
        return _invocar_menu(self, menu, pos)

    def _separar_traco(self) -> None:
        cena = self.scene()
        widget_editor = getattr(cena, "widget_editor", None) if cena else None
        if widget_editor and hasattr(self, "item_pai") and self.item_pai:
            id_linha = (
                self.item_pai.obter_uid()
                if hasattr(self.item_pai, "obter_uid")
                else str(
                    self.item_pai.pt_dict.get("uid", "")
                    or self.item_pai.pt_dict.get("id", "")
                    or ""
                )
            )
            if id_linha:
                widget_editor.separar_traco_no(id_linha, self.indice)

    def _continuar_nova_linha(self) -> None:
        cena = self.scene()
        widget_editor = getattr(cena, "widget_editor", None) if cena else None
        if widget_editor:
            pt = QPointF(float(self.no_dict.get("x", 0)), float(self.no_dict.get("y", 0)))
            widget_editor.iniciar_modo_nova_rota(dados_rota={"sem_ligacao": True}, ponto_inicial=pt)

    def _definir_tipo(self, novo_tipo: int) -> None:
        self.item_pai.alterar_tipo_no(self.indice, novo_tipo)

    def _editar_rotulo(self) -> None:
        from editor.views.dialogos_sistema import solicitar_texto

        rotulo_atual = str(self.no_dict.get("rotulo", "") or "")
        novo_rotulo, ok = solicitar_texto(
            None,
            "Rótulo do Nó",
            "Número ou identificador do nó (ex: 1, 2, 3A, P1):",
            texto=rotulo_atual,
        )
        if ok:
            self.item_pai.definir_rotulo_no(self.indice, novo_rotulo.strip())

    def _editar_raio(self) -> None:
        from editor.views.dialogos_sistema import solicitar_inteiro

        raio_atual = self.obter_raio()
        novo_raio, ok = solicitar_inteiro(
            None,
            "Tamanho do Círculo Identificador",
            "Raio do círculo em pixels (3 a 100):",
            valor=raio_atual,
            minimo=3,
            maximo=100,
        )
        if ok:
            self.item_pai.definir_raio_no(self.indice, novo_raio)

    def _editar_tamanho_fonte(self) -> None:
        from editor.views.dialogos_sistema import solicitar_inteiro

        fonte_atual = self.obter_tamanho_fonte()
        nova_fonte, ok = solicitar_inteiro(
            None,
            "Tamanho da Fonte do Rótulo",
            "Tamanho da fonte em pontos (4 a 50):",
            valor=fonte_atual,
            minimo=4,
            maximo=50,
        )
        if ok:
            self.item_pai.definir_tamanho_fonte_no(self.indice, nova_fonte)

    def _remover_no(self) -> None:
        self.item_pai.remover_no(self.indice)

    def _deletar_linha(self) -> None:
        if hasattr(self, "item_pai") and self.item_pai and self.item_pai.callback_deletar:
            self.item_pai.callback_deletar(self.item_pai)

    def _definir_cor(self, nova_cor: str) -> None:
        self.item_pai.definir_cor_no(self.indice, nova_cor)

    def _definir_cor_padrao(self) -> None:
        self.item_pai.definir_cor_no(self.indice, "")

    def _solicitar_cor_personalizada(self) -> None:
        cor_inicial = self.obter_cor_efetiva()
        nova_cor = self._obter_cor_dialogo(cor_inicial)
        if nova_cor.isValid():
            self._definir_cor(nova_cor.name().upper())

    def _obter_cor_dialogo(self, cor_inicial: QColor) -> QColor:
        from editor.views.dialogos_sistema import selecionar_cor

        return selecionar_cor(cor_inicial, None, "Escolher Cor do Nó")

    def itemChange(self, mudanca: Any, valor: Any) -> Any:
        if mudanca == QGraphicsEllipseItem.GraphicsItemChange.ItemPositionChange:
            novo_valor = QPointF(round(valor.x()), round(valor.y()))
            pos_antiga_x = self.no_dict.get("x", 0)
            pos_antiga_y = self.no_dict.get("y", 0)
            self.no_dict["x"] = int(round(novo_valor.x()))
            self.no_dict["y"] = int(round(novo_valor.y()))
            if hasattr(self, "item_pai") and self.item_pai:
                self.item_pai.recalcular_spline()

            cena = self.scene()
            if cena and not getattr(cena, "_sincronizando_alcas", False):
                setattr(cena, "_sincronizando_alcas", True)
                try:
                    for item in cena.items():
                        if isinstance(item, AlcaNoTrajeto) and item != self:
                            if (
                                item.no_dict.get("x") == pos_antiga_x
                                and item.no_dict.get("y") == pos_antiga_y
                            ):
                                item.setPos(novo_valor)
                                item.no_dict["x"] = int(round(novo_valor.x()))
                                item.no_dict["y"] = int(round(novo_valor.y()))
                                if hasattr(item, "item_pai") and item.item_pai:
                                    item.item_pai.recalcular_spline()
                finally:
                    setattr(cena, "_sincronizando_alcas", False)

            return novo_valor
        return super().itemChange(mudanca, valor)

    def mousePressEvent(self, evento: Any) -> None:
        if (
            hasattr(self, "item_pai")
            and self.item_pai
            and hasattr(self.item_pai, "clique_handler")
            and self.item_pai.clique_handler
        ):
            poi_id = (
                getattr(self.item_pai, "obter_uid", lambda: "")()
                if hasattr(self.item_pai, "obter_uid")
                else str(
                    self.item_pai.pt_dict.get("uid") or self.item_pai.pt_dict.get("id", "") or ""
                )
            )
            if poi_id:
                if self.item_pai.clique_handler(poi_id):
                    evento.accept()
                    return
        self._pos_inicial_clique = QPointF(
            float(self.no_dict.get("x", 0)), float(self.no_dict.get("y", 0))
        )
        self._estado_inicial = copy.deepcopy(self.item_pai.obter_dict_atualizado())
        if (
            evento.button() == Qt.MouseButton.LeftButton
            and bool(evento.modifiers() & Qt.KeyboardModifier.ControlModifier)
            and self.obter_tipo_int() != 0
        ):
            self.redimensionando_no = True
            self.pos_inicio_redim = evento.scenePos()
            self.raio_inicio_redim = self.obter_raio()
            evento.accept()
            return
        super().mousePressEvent(evento)

    def mouseMoveEvent(self, evento: Any) -> None:
        if getattr(self, "redimensionando_no", False):
            delta = evento.scenePos() - self.pos_inicio_redim
            novo_r = max(3, int(round(self.raio_inicio_redim + delta.x())))
            self.no_dict["raio"] = novo_r
            self.atualizar_estilo()
            if hasattr(self, "item_pai") and self.item_pai:
                self.item_pai.marcar_alterado()
            evento.accept()
            return
        super().mouseMoveEvent(evento)

    def mouseReleaseEvent(self, evento: Any) -> None:
        if getattr(self, "redimensionando_no", False):
            self.redimensionando_no = False
            registrar_movimento_final(self.item_pai, getattr(self, "_estado_inicial", None))
            evento.accept()
            return
        super().mouseReleaseEvent(evento)
        pos_final = QPointF(float(self.no_dict.get("x", 0)), float(self.no_dict.get("y", 0)))
        pos_inicial = getattr(self, "_pos_inicial_clique", pos_final)

        cena = self.scene()
        widget_editor = getattr(cena, "widget_editor", None)
        if (
            widget_editor
            and hasattr(widget_editor, "mover_no_soldado")
            and pos_inicial != pos_final
        ):
            widget_editor.mover_no_soldado(pos_inicial, pos_final)
        else:
            registrar_movimento_final(self.item_pai, getattr(self, "_estado_inicial", None))


class ItemTrajetoLinha(QGraphicsPathItem, BaseItemPOI):
    """Representa visualmente uma linha vetorial de traçado (via ou boulder) no editor de mapas."""

    def __init__(
        self, pt_dict: dict[str, Any], callback_deletar: Any, callback_mudanca: Any | None = None
    ) -> None:
        super().__init__()
        self.callback_deletar = callback_deletar
        self.configurar_comum(pt_dict, callback_mudanca)

        self.cor_hex = pt_dict.get("cor", "#FFD600") or "#FFD600"
        self.alcas: list[AlcaNoTrajeto] = []

        self.carregar_de_dict(pt_dict)
        self.inicializando = False

    def criar_pen_padrao(
        self, cor_override: QColor | None = None, extra_espessura: int = 0
    ) -> QPen:
        cor = cor_override if cor_override is not None else QColor(self.cor_hex or "#FFD600")
        espessura = int(self.pt_dict.get("linha", {}).get("espessura", 3)) + extra_espessura
        pen = QPen(cor, espessura)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        estilo_str = str(self.pt_dict.get("linha", {}).get("estilo", "TRACEJADO"))
        if "SOLIDO" in estilo_str or estilo_str == "1":
            pen.setStyle(Qt.PenStyle.SolidLine)
        elif "PONTILHADO" in estilo_str or estilo_str == "2":
            pen.setStyle(Qt.PenStyle.DotLine)
        elif "CAMINHADA" in estilo_str or estilo_str == "3":
            pen.setStyle(Qt.PenStyle.DashLine)
        else:
            pen.setStyle(Qt.PenStyle.CustomDashLine)
            pen.setDashPattern([6, 3])
        return pen

    def carregar_de_dict(self, pt_dict: dict[str, Any]) -> None:
        self.inicializando = True
        copia_dict = dict(pt_dict)
        self.pt_dict.clear()
        self.pt_dict.update(copia_dict)
        self.cor_hex = self.pt_dict.get("cor", "#FFD600") or "#FFD600"
        self.setPos(0, 0)

        self.setPen(self.criar_pen_padrao())
        self.setBrush(QBrush(Qt.GlobalColor.transparent))

        # Limpa alças anteriores
        for alca in self.alcas:
            cast(Any, alca).setParentItem(None)
            if alca.scene():
                alca.scene().removeItem(alca)
        self.alcas.clear()

        conteudo = self.pt_dict.get("linha", {}).get("conteudo", {})
        nos = conteudo.get("nos", [])

        for i, n in enumerate(nos):
            alca = AlcaNoTrajeto(i, n, self)
            alca.setPos(n.get("x", 0), n.get("y", 0))
            self.alcas.append(alca)

        self.recalcular_spline()

        texto_visivel = str(self.pt_dict.get("texto_visivel", "") or "")
        self.item_texto.setPlainText(texto_visivel)
        self.item_texto.setVisible(bool(texto_visivel))
        id_atual = self.pt_dict.get("uid", self.pt_dict.get("id", ""))
        label_atual = self.pt_dict.get("rotulo", self.pt_dict.get("label", ""))
        self.setToolTip(f"ID: {id_atual} | Label: {label_atual} | Cor: {self.cor_hex}")
        self.inicializando = False

    def recalcular_spline(self) -> None:
        nos = self.pt_dict.get("linha", {}).get("conteudo", {}).get("nos", [])
        if not nos:
            self.setPath(QPainterPath())
            return

        from editor.views.componentes.motor_spline_interativa import (
            construir_caminho_spline_catmull_rom,
        )

        self.setPath(construir_caminho_spline_catmull_rom(nos))
        if nos:
            self.atualizar_pos_texto(nos[0].get("x", 0), nos[0].get("y", 0))
        self.marcar_alterado()

    def shape(self) -> QPainterPath:
        from editor.views.componentes.motor_spline_interativa import (
            construir_shape_hit_test_curva,
        )

        return construir_shape_hit_test_curva(self.path(), float(self.pen().widthF()))

    def paint(self, painter: QPainter, option: Any, widget: QWidget | None = None) -> None:
        esta_selecionado = False
        if option is not None and hasattr(option, "state"):
            esta_selecionado = bool(option.state & QStyle.StateFlag.State_Selected)
        esta_selecionado = esta_selecionado or self.isSelected()

        if esta_selecionado and not self.path().isEmpty():
            from editor.views.componentes.motor_spline_interativa import (
                pintar_halo_selecao_curva,
            )

            espessura = int(self.pt_dict.get("linha", {}).get("espessura", 3))
            pintar_halo_selecao_curva(painter, self.path(), float(espessura))

        opt = QStyleOptionGraphicsItem(option) if option is not None else QStyleOptionGraphicsItem()
        opt.state &= ~QStyle.StateFlag.State_Selected
        self.setBrush(QBrush(Qt.GlobalColor.transparent))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        super().paint(painter, opt, widget)
        estilo_str = str(self.pt_dict.get("linha", {}).get("estilo", "TRACEJADO"))
        if ("CAMINHADA" in estilo_str or estilo_str == "3") and not self.path().isEmpty():
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            cor_linha = QColor(self.cor_hex or "#FFD600")
            painter.setPen(QPen(QColor(0, 0, 0, 180), 2))
            painter.setBrush(QBrush(cor_linha))
            path = self.path()
            for t in [0.25, 0.50, 0.75]:
                pt = path.pointAtPercent(t)
                ang = path.angleAtPercent(t)
                painter.save()
                painter.translate(pt)
                painter.rotate(-ang)
                seta = QPolygonF([QPointF(6, 0), QPointF(-4, -4), QPointF(-2, 0), QPointF(-4, 4)])
                painter.drawPolygon(seta)
                painter.restore()
            painter.restore()

    def mousePressEvent(self, evento: Any) -> None:
        if hasattr(self, "clique_handler") and self.clique_handler and hasattr(self, "pt_dict"):
            if self.clique_handler(self.obter_uid()):
                evento.accept()
                return
        self._estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
        super().mousePressEvent(evento)

    def mouseReleaseEvent(self, evento: Any) -> None:
        super().mouseReleaseEvent(evento)
        delta = self.pos()
        if round(delta.x()) != 0 or round(delta.y()) != 0:
            dx = int(round(delta.x()))
            dy = int(round(delta.y()))
            nos = self.pt_dict.get("linha", {}).get("conteudo", {}).get("nos", [])
            for n in nos:
                n["x"] += dx
                n["y"] += dy
            self.setPos(0, 0)
            for i, alca in enumerate(self.alcas):
                alca.setPos(nos[i]["x"], nos[i]["y"])
            self.recalcular_spline()
        registrar_movimento_final(self, getattr(self, "_estado_inicial", None))

    def alterar_tipo_no(self, indice: int, novo_tipo: int) -> None:
        nos = self.pt_dict.get("linha", {}).get("conteudo", {}).get("nos", [])
        if 0 <= indice < len(nos):
            estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
            tipo_antigo = AlcaNoTrajeto.normalizar_tipo_int(nos[indice].get("tipo", 0))
            familia_antiga = AlcaNoTrajeto.obter_familia_tipo(tipo_antigo)
            familia_nova = AlcaNoTrajeto.obter_familia_tipo(novo_tipo)

            nos[indice]["tipo"] = novo_tipo
            self.alcas[indice].no_dict["tipo"] = novo_tipo

            if novo_tipo == 0:
                for campo in ("raio", "rotulo", "tamanho_fonte", "cor"):
                    nos[indice].pop(campo, None)
                    self.alcas[indice].no_dict.pop(campo, None)
            elif familia_antiga != familia_nova:
                nos[indice].pop("raio", None)
                self.alcas[indice].no_dict.pop("raio", None)
                if familia_nova != "circulo" and novo_tipo != 6:
                    nos[indice].pop("tamanho_fonte", None)
                    self.alcas[indice].no_dict.pop("tamanho_fonte", None)

            self.alcas[indice].atualizar_estilo()
            self.alcas[indice].update()
            registrar_movimento_final(self, estado_inicial)

    def definir_cor_no(self, indice: int, nova_cor: str) -> None:
        nos = self.pt_dict.get("linha", {}).get("conteudo", {}).get("nos", [])
        if 0 <= indice < len(nos):
            estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
            cor_limpa = str(nova_cor or "").strip()
            if cor_limpa:
                nos[indice]["cor"] = cor_limpa
                self.alcas[indice].no_dict["cor"] = cor_limpa
            else:
                nos[indice].pop("cor", None)
                self.alcas[indice].no_dict.pop("cor", None)
            self.alcas[indice].atualizar_estilo()
            self.alcas[indice].update()
            registrar_movimento_final(self, estado_inicial)

    def definir_rotulo_no(self, indice: int, novo_rotulo: str) -> None:
        nos = self.pt_dict.get("linha", {}).get("conteudo", {}).get("nos", [])
        if 0 <= indice < len(nos):
            estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
            nos[indice]["rotulo"] = novo_rotulo
            self.alcas[indice].no_dict["rotulo"] = novo_rotulo
            self.alcas[indice].atualizar_estilo()
            self.alcas[indice].update()
            registrar_movimento_final(self, estado_inicial)

    def definir_raio_no(self, indice: int, novo_raio: int) -> None:
        nos = self.pt_dict.get("linha", {}).get("conteudo", {}).get("nos", [])
        if 0 <= indice < len(nos):
            estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
            nos[indice]["raio"] = int(novo_raio)
            self.alcas[indice].no_dict["raio"] = int(novo_raio)
            self.alcas[indice].atualizar_estilo()
            self.alcas[indice].update()
            registrar_movimento_final(self, estado_inicial)

    def definir_tamanho_fonte_no(self, indice: int, novo_tamanho: int) -> None:
        nos = self.pt_dict.get("linha", {}).get("conteudo", {}).get("nos", [])
        if 0 <= indice < len(nos):
            estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
            nos[indice]["tamanho_fonte"] = int(novo_tamanho)
            self.alcas[indice].no_dict["tamanho_fonte"] = int(novo_tamanho)
            self.alcas[indice].atualizar_estilo()
            self.alcas[indice].update()
            registrar_movimento_final(self, estado_inicial)

    def remover_no(self, indice: int) -> None:
        nos = self.pt_dict.get("linha", {}).get("conteudo", {}).get("nos", [])
        if len(nos) <= 2:
            return
        estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
        del nos[indice]
        self.carregar_de_dict(self.pt_dict)
        registrar_movimento_final(self, estado_inicial)

    def inserir_no_em_posicao(self, pos: QPointF) -> None:
        nos = self.pt_dict.get("linha", {}).get("conteudo", {}).get("nos", [])
        estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
        menor_dist = float("inf")
        melhor_idx = len(nos)
        for i in range(len(nos) - 1):
            p1 = QPointF(nos[i]["x"], nos[i]["y"])
            p2 = QPointF(nos[i + 1]["x"], nos[i + 1]["y"])
            dist = self._distancia_ponto_segmento(pos, p1, p2)
            if dist < menor_dist:
                menor_dist = dist
                melhor_idx = i + 1

        novo_no = {"x": int(round(pos.x())), "y": int(round(pos.y())), "tipo": 0}
        nos.insert(melhor_idx, novo_no)
        self.carregar_de_dict(self.pt_dict)
        registrar_movimento_final(self, estado_inicial)

    def _distancia_ponto_segmento(self, p: QPointF, a: QPointF, b: QPointF) -> float:
        l2 = (b.x() - a.x()) ** 2 + (b.y() - a.y()) ** 2
        if l2 == 0:
            return math.hypot(p.x() - a.x(), p.y() - a.y())
        t = max(
            0.0,
            min(1.0, ((p.x() - a.x()) * (b.x() - a.x()) + (p.y() - a.y()) * (b.y() - a.y())) / l2),
        )
        proj = QPointF(a.x() + t * (b.x() - a.x()), a.y() + t * (b.y() - a.y()))
        return math.hypot(p.x() - proj.x(), p.y() - proj.y())

    def contextMenuEvent(self, evento: Any) -> None:
        menu = QMenu()
        pos_cena = evento.pos()
        acao_inserir_no = menu.addAction("Inserir Nó Aqui")
        acao_inserir_no.triggered.connect(lambda: self.inserir_no_em_posicao(pos_cena))

        menu.addSeparator()
        montar_submenu_cores(
            menu=menu,
            cor_atual=self.cor_hex or "#FFD600",
            callback_definir=self._definir_cor,
            callback_personalizada=self._solicitar_cor_personalizada,
        )

        menu_estilo = menu.addMenu("Estilo do Traço (FEMEMG)")
        estilo_atual = str(self.pt_dict.get("linha", {}).get("estilo", "TRACEJADO"))
        estilos = [
            ("Tracejado (Rota Livre - B3-a)", "TRACEJADO"),
            ("Pontilhado (Artificial - B3-b)", "PONTILHADO"),
            ("Sólido (Corda Fixa / Cabo - B3-d)", "SOLIDO"),
            ("Caminhada com Setas (Trilha - B3-c)", "CAMINHADA"),
        ]
        for nome_est, val_est in estilos:
            prefixo = "● " if estilo_atual == val_est else "   "
            acao_est = menu_estilo.addAction(f"{prefixo}{nome_est}")
            acao_est.setCheckable(True)
            if estilo_atual == val_est:
                acao_est.setChecked(True)
            acao_est.triggered.connect(lambda checked=False, e=val_est: self._definir_estilo(e))

        menu_espessura = menu.addMenu("Espessura do Traço")
        espessura_atual = int(self.pt_dict.get("linha", {}).get("espessura", 3))
        opcoes_espessura = [
            ("1 px (Muito Fino)", 1),
            ("2 px (Fino)", 2),
            ("3 px (Padrão)", 3),
            ("4 px (Médio)", 4),
            ("5 px (Espesso)", 5),
            ("6 px (Muito Espesso)", 6),
            ("8 px (Extra Espesso)", 8),
        ]
        for rotulo_esp, val_esp in opcoes_espessura:
            prefixo = "● " if espessura_atual == val_esp else "   "
            acao_esp = menu_espessura.addAction(f"{prefixo}{rotulo_esp}")
            acao_esp.setCheckable(True)
            if espessura_atual == val_esp:
                acao_esp.setChecked(True)
            acao_esp.triggered.connect(
                lambda checked=False, val=val_esp: self._definir_espessura(val)
            )

        menu_espessura.addSeparator()
        acao_custom = menu_espessura.addAction("Personalizada...")
        acao_custom.triggered.connect(self._solicitar_espessura_personalizada)

        menu.addSeparator()
        acao_renomear = menu.addAction("Renomear / Editar")
        acao_deletar = menu.addAction("Deletar Linha")

        pos = (
            evento.screenPos().toPoint()
            if hasattr(evento.screenPos(), "toPoint")
            else evento.screenPos()
        )
        acao = self._executar_menu(menu, pos)
        if acao == acao_renomear:
            id_atual = str(self.pt_dict.get("uid", self.pt_dict.get("id", "")))
            label_atual = str(self.pt_dict.get("rotulo", self.pt_dict.get("label", "")))
            cor_atual = str(self.pt_dict.get("cor", self.cor_hex))
            texto_visivel_atual = str(self.pt_dict.get("texto_visivel", ""))
            espessura_atual = int(self.pt_dict.get("linha", {}).get("espessura", 3))
            dialogo = DialogoEdicaoPOI(
                id_atual,
                label_atual,
                cor_atual,
                texto_visivel_atual,
                espessura_atual=espessura_atual,
            )
            if _invocar_dialogo(self, dialogo) == QDialog.DialogCode.Accepted:
                vals = dialogo.obter_valores()
                novo_id = vals[0]
                novo_label = vals[1]
                nova_cor = vals[2] if len(vals) > 2 else ""
                novo_texto_visivel = vals[3] if len(vals) > 3 else ""
                nova_espessura = dialogo.obter_espessura()

                estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
                self.pt_dict["uid"] = novo_id
                self.pt_dict["rotulo"] = novo_label
                self.pt_dict.pop("id", None)
                self.pt_dict.pop("label", None)
                if nova_cor:
                    self.pt_dict["cor"] = nova_cor
                if novo_texto_visivel:
                    self.pt_dict["texto_visivel"] = novo_texto_visivel
                elif "texto_visivel" in self.pt_dict:
                    del self.pt_dict["texto_visivel"]
                if nova_espessura is not None:
                    if "linha" not in self.pt_dict:
                        self.pt_dict["linha"] = {}
                    self.pt_dict["linha"]["espessura"] = nova_espessura
                self.carregar_de_dict(self.pt_dict)
                registrar_movimento_final(self, estado_inicial)
        elif acao == acao_deletar:
            self.callback_deletar(self)

    def _definir_cor(self, nova_cor: str) -> None:
        estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
        self.pt_dict["cor"] = nova_cor
        cena = cast(Any, self).scene() if hasattr(self, "scene") else None
        widget_editor = getattr(cena, "widget_editor", None) if cena else None
        if widget_editor and hasattr(widget_editor, "_ultimo_estilo_poi"):
            widget_editor._ultimo_estilo_poi["cor"] = nova_cor
        self.carregar_de_dict(self.pt_dict)
        registrar_movimento_final(self, estado_inicial)

    def _definir_estilo(self, novo_estilo: str) -> None:
        estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
        if "linha" not in self.pt_dict:
            self.pt_dict["linha"] = {}
        self.pt_dict["linha"]["estilo"] = novo_estilo
        self.carregar_de_dict(self.pt_dict)
        registrar_movimento_final(self, estado_inicial)

    def _definir_espessura(self, nova_espessura: int) -> None:
        estado_inicial = copy.deepcopy(self.obter_dict_atualizado())
        if "linha" not in self.pt_dict:
            self.pt_dict["linha"] = {}
        self.pt_dict["linha"]["espessura"] = int(nova_espessura)
        self.carregar_de_dict(self.pt_dict)
        registrar_movimento_final(self, estado_inicial)

    def _solicitar_espessura_personalizada(self) -> None:
        from editor.views.dialogos_sistema import solicitar_inteiro

        espessura_atual = int(self.pt_dict.get("linha", {}).get("espessura", 3))
        val, ok = solicitar_inteiro(
            None,
            "Espessura do Traço",
            "Informe a espessura em pixels (1 a 20):",
            espessura_atual,
            1,
            20,
        )
        if ok:
            self._definir_espessura(val)

    def _solicitar_cor_personalizada(self) -> None:
        cor_inicial = QColor(self.cor_hex if self.cor_hex else "#FFD600")
        nova_cor = self._obter_cor_dialogo(cor_inicial)
        if nova_cor.isValid():
            self._definir_cor(nova_cor.name().upper())

    def _obter_cor_dialogo(self, cor_inicial: QColor) -> QColor:
        from editor.views.dialogos_sistema import selecionar_cor

        return selecionar_cor(cor_inicial, None, "Escolher Cor Customizada")

    def obter_dict_atualizado(self) -> dict[str, Any]:
        copia = copy.deepcopy(self.pt_dict)
        dx = int(round(self.x()))
        dy = int(round(self.y()))
        if dx != 0 or dy != 0:
            for n in copia.get("linha", {}).get("conteudo", {}).get("nos", []):
                n["x"] += dx
                n["y"] += dy
        return copia


class VisualizadorMapa(QGraphicsView):
    def __init__(self) -> None:
        super().__init__()
        # Desabilita o drag nativo para implementarmos o customizado que não conflita com os POIs
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)

        self._arrastando_mapa: bool = False
        self._botao_arrasto: Qt.MouseButton | None = None
        self._modo_espaco_pan: bool = False
        self._posicao_inicial_mouse: Any | None = None
        self._posicao_inicial_scroll: Any | None = None

        # Ativa o tracking de mouse para o cursor de mão aberta (hover)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)

    def _restaurar_cursor_modo(self) -> None:
        """Restaura o formato apropriado do cursor de acordo com os modos ativos."""
        if getattr(self, "_modo_espaco_pan", False):
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            return
        cena = self.scene()
        widget = getattr(cena, "widget_editor", None)
        if widget and (
            getattr(widget, "modo_nova_rota", False)
            or getattr(widget, "drawing_mode", False)
            or getattr(widget, "modo_linkagem", False)
        ):
            self.setCursor(Qt.CursorShape.CrossCursor)
        else:
            self.setCursor(Qt.CursorShape.OpenHandCursor)

    def wheelEvent(self, evento: Any) -> None:
        if evento.angleDelta().y() > 0:
            self.scale(1.15, 1.15)
        else:
            self.scale(1 / 1.15, 1 / 1.15)
        cena = self.scene()
        if cena and hasattr(cena, "widget_editor"):
            widget = cena.widget_editor
            if getattr(widget, "modo_nova_rota", False):
                pos = evento.position().toPoint() if hasattr(evento, "position") else evento.pos()
                widget.atualizar_mira_snap(self.mapToScene(pos))

    def keyPressEvent(self, evento: Any) -> None:
        if evento.key() == Qt.Key.Key_Space and not evento.isAutoRepeat():
            self._modo_espaco_pan = True
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            evento.accept()
            return
        if evento.key() == Qt.Key.Key_Escape:
            cena = self.scene()
            if cena and hasattr(cena, "widget_editor"):
                if getattr(cena.widget_editor, "modo_nova_rota", False):
                    cena.widget_editor.cancelar_modo_nova_rota()
                    evento.accept()
                    return
                elif getattr(cena.widget_editor, "modo_desenho", False):
                    cena.widget_editor.cancelar_modo_desenho()
                    evento.accept()
                    return
        elif evento.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            cena = self.scene()
            if cena and hasattr(cena, "widget_editor"):
                if getattr(cena.widget_editor, "modo_nova_rota", False):
                    cena.widget_editor.finalizar_modo_nova_rota()
                    evento.accept()
                    return
        if evento.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            cena = self.scene()
            if cena:
                deletado = False
                itens_deletados: set[int] = set()
                for item in list(cena.selectedItems()):
                    if isinstance(item, AlcaNoTrajeto) and item.item_pai is not None:
                        pai = item.item_pai
                        if id(pai) in itens_deletados or item not in pai.alcas:
                            continue
                        if len(pai.alcas) > 2:
                            item._remover_no()
                            deletado = True
                        elif pai.callback_deletar:
                            itens_deletados.add(id(pai))
                            item._deletar_linha()
                            deletado = True
                    elif (
                        isinstance(item, BaseItemPOI)
                        and hasattr(item, "callback_deletar")
                        and item.callback_deletar
                    ):
                        if id(item) in itens_deletados:
                            continue
                        itens_deletados.add(id(item))
                        item.callback_deletar(item)
                        deletado = True
                if deletado:
                    evento.accept()
                    return
        super().keyPressEvent(evento)

    def keyReleaseEvent(self, evento: Any) -> None:
        if evento.key() == Qt.Key.Key_Space and not evento.isAutoRepeat():
            self._modo_espaco_pan = False
            if not self._arrastando_mapa:
                self._restaurar_cursor_modo()
            evento.accept()
            return
        super().keyReleaseEvent(evento)

    def mousePressEvent(self, evento: Any) -> None:
        cursor_atual = self.cursor().shape()
        item = self.itemAt(evento.pos())

        iniciar_arrasto = False
        botao = evento.button()

        if botao == Qt.MouseButton.MiddleButton:
            iniciar_arrasto = True
        elif botao == Qt.MouseButton.LeftButton:
            if getattr(self, "_modo_espaco_pan", False):
                iniciar_arrasto = True
            elif (
                not item or isinstance(item, QGraphicsPixmapItem)
            ) and cursor_atual != Qt.CursorShape.CrossCursor:
                iniciar_arrasto = True
                cena = self.scene()
                if cena and hasattr(cena, "widget_editor"):
                    widget = cena.widget_editor
                    if (
                        widget
                        and not getattr(widget, "modo_linkagem", False)
                        and not getattr(widget, "modo_camera", False)
                    ):
                        if hasattr(widget, "painel_referencias") and widget.painel_referencias:
                            widget.painel_referencias.desmarcar_selecao()

        if iniciar_arrasto:
            self._arrastando_mapa = True
            self._botao_arrasto = botao
            from PySide6.QtCore import QPoint

            self._posicao_inicial_mouse = evento.pos()
            self._posicao_inicial_scroll = QPoint(
                self.horizontalScrollBar().value(), self.verticalScrollBar().value()
            )
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            evento.accept()
            return

        super().mousePressEvent(evento)

    def mouseMoveEvent(self, evento: Any) -> None:
        if self._arrastando_mapa:
            if self._posicao_inicial_mouse is not None and self._posicao_inicial_scroll is not None:
                delta = evento.pos() - self._posicao_inicial_mouse
                self.horizontalScrollBar().setValue(self._posicao_inicial_scroll.x() - delta.x())
                self.verticalScrollBar().setValue(self._posicao_inicial_scroll.y() - delta.y())
            evento.accept()
            return

        super().mouseMoveEvent(evento)

        cena = self.scene()
        widget = getattr(cena, "widget_editor", None)
        modo_ativo = widget and (
            getattr(widget, "modo_nova_rota", False)
            or getattr(widget, "drawing_mode", False)
            or getattr(widget, "modo_linkagem", False)
        )
        if not modo_ativo and not getattr(self, "_modo_espaco_pan", False):
            item = self.itemAt(evento.pos())
            if not item or isinstance(item, QGraphicsPixmapItem):
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.unsetCursor()

    def mouseReleaseEvent(self, evento: Any) -> None:
        if self._arrastando_mapa and evento.button() == getattr(
            self, "_botao_arrasto", Qt.MouseButton.LeftButton
        ):
            self._arrastando_mapa = False
            self._botao_arrasto = None
            self._restaurar_cursor_modo()
            cena = self.scene()
            if cena and hasattr(cena, "widget_editor"):
                widget = cena.widget_editor
                if getattr(widget, "modo_nova_rota", False):
                    widget.atualizar_mira_snap(self.mapToScene(evento.pos()))
            evento.accept()
            return

        super().mouseReleaseEvent(evento)

    def leaveEvent(self, evento: Any) -> None:
        cursor_atual = self.cursor().shape()
        if cursor_atual != Qt.CursorShape.CrossCursor:
            self.unsetCursor()
        super().leaveEvent(evento)


def criar_item_visual_poi(
    poi: Any,
    cb_deletar: Any = None,
    cb_converter: Any = None,
    cb_converter_retangulo: Any = None,
) -> Any | None:
    """Instancia o QGraphicsItem canônico do Editor de Mapas para um PontoDeInteresse Protobuf."""
    from google.protobuf.json_format import MessageToDict

    poi_obj = getattr(poi, "_obj", poi)
    pt_dict = MessageToDict(poi_obj, preserving_proto_field_name=True)

    if poi_obj.HasField("retangulo"):
        return ItemBoundingRetangulo(pt_dict, cb_deletar, callback_converter=cb_converter)
    if poi_obj.HasField("quadrado"):
        return ItemBoundingQuadrado(pt_dict, cb_deletar, callback_converter=cb_converter)
    if poi_obj.HasField("circulo"):
        return ItemBoundingCirculo(pt_dict, cb_deletar, callback_converter=cb_converter_retangulo)
    if poi_obj.HasField("poligono"):
        return ItemBoundingPoligono(pt_dict, cb_deletar)
    if poi_obj.HasField("linha"):
        return ItemTrajetoLinha(pt_dict, cb_deletar)
    return None


class CenaDesenho(QGraphicsScene):
    def __init__(self, widget_editor: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.widget_editor = widget_editor
        self.item_selecao: QGraphicsRectItem | None = None
        # Alias para compatibilidade com testes antigos
        self.selection_item: QGraphicsRectItem | None = None

    def mousePressEvent(self, evento: Any) -> None:
        visualizador = getattr(self.widget_editor, "visualizador", None)
        if visualizador and (
            getattr(visualizador, "_modo_espaco_pan", False)
            or getattr(visualizador, "_arrastando_mapa", False)
        ):
            evento.accept()
            return
        if hasattr(self, "clique_handler") and self.clique_handler and hasattr(self, "pt_dict"):
            if self.clique_handler(
                getattr(self, "pt_dict", {}).get("uid") or getattr(self, "pt_dict", {}).get("id")
            ):
                evento.accept()
                return
        if getattr(self.widget_editor, "modo_nova_rota", False):
            pos = evento.scenePos()
            if evento.button() == Qt.MouseButton.LeftButton:
                self.widget_editor.adicionar_ponto_nova_rota(pos)
            elif evento.button() == Qt.MouseButton.RightButton:
                self.widget_editor.desfazer_ponto_nova_rota()
            evento.accept()
            return
        elif self.widget_editor.drawing_mode:
            pos = evento.scenePos()
            if evento.button() == Qt.MouseButton.LeftButton:
                self.widget_editor.add_drawing_point(pos)
            elif evento.button() == Qt.MouseButton.RightButton:
                self.widget_editor.desfazer_ponto_desenho()
            evento.accept()
        elif self.widget_editor.convert_mode:
            if evento.button() == Qt.MouseButton.LeftButton:
                self.widget_editor.selection_origin = evento.scenePos()
                item_sel = QGraphicsRectItem()
                self.item_selecao = item_sel
                self.selection_item = item_sel  # Alias
                item_sel.setPen(QPen(QColor(255, 165, 0), 2, Qt.PenStyle.DashLine))
                item_sel.setBrush(QBrush(QColor(255, 165, 0, 40)))
                self.addItem(item_sel)
                evento.accept()
        else:
            super().mousePressEvent(evento)

    def mouseDoubleClickEvent(self, evento: Any) -> None:
        if getattr(self.widget_editor, "modo_nova_rota", False):
            self.widget_editor.finalizar_modo_nova_rota()
            evento.accept()
            return
        super().mouseDoubleClickEvent(evento)

    def mouseMoveEvent(self, evento: Any) -> None:
        if getattr(self.widget_editor, "modo_nova_rota", False):
            self.widget_editor.atualizar_mira_snap(evento.scenePos())
        if self.widget_editor.convert_mode and self.item_selecao:
            rect = QRectF(self.widget_editor.selection_origin, evento.scenePos()).normalized()
            self.item_selecao.setRect(rect)
            evento.accept()
        else:
            super().mouseMoveEvent(evento)

    def mouseReleaseEvent(self, evento: Any) -> None:
        if self.widget_editor.convert_mode and self.item_selecao:
            rect = self.item_selecao.rect()
            self.removeItem(self.item_selecao)
            self.item_selecao = None
            self.selection_item = None  # Alias
            self.widget_editor.selection_origin = None
            self.widget_editor.finish_conversion_area(rect)
            evento.accept()
        else:
            super().mouseReleaseEvent(evento)

    def definir_executor_menu(self, executor: Callable[[QMenu, Any], Any] | None) -> None:
        self._executor_menu = executor

    def _executar_menu(self, menu: QMenu, pos: Any) -> Any:
        return _invocar_menu(self, menu, pos)

    def contextMenuEvent(self, evento: Any) -> None:
        if self.widget_editor and (
            getattr(self.widget_editor, "modo_nova_rota", False)
            or getattr(self.widget_editor, "drawing_mode", False)
            or getattr(self.widget_editor, "convert_mode", False)
        ):
            evento.accept()
            return

        pos_cena = evento.scenePos()
        item = self.itemAt(pos_cena, QTransform())
        if item is not None and not isinstance(item, QGraphicsPixmapItem):
            super().contextMenuEvent(evento)
            return

        if not self.widget_editor or not self.widget_editor._mapa_ativo_valido():
            return

        menu = QMenu()
        acao_circ = menu.addAction("Adicionar Círculo Aqui...")
        acao_opaco = menu.addAction("Adicionar Ponto Opaco Aqui")
        acao_ret = menu.addAction("Adicionar Retângulo Aqui...")
        menu.addSeparator()
        acao_rota = menu.addAction("Iniciar Nova Rota Aqui...")

        pos = None
        if hasattr(evento, "screenPos"):
            sp = evento.screenPos()
            pos = sp.toPoint() if hasattr(sp, "toPoint") else sp

        acao = self._executar_menu(menu, pos)
        if acao == acao_circ:
            self.widget_editor.adicionar_poi("circulo", pos_cena=pos_cena)
        elif acao == acao_opaco:
            self.widget_editor.adicionar_ponto_opaco_em(pos_cena)
        elif acao == acao_ret:
            self.widget_editor.adicionar_poi("retangulo", pos_cena=pos_cena)
        elif acao == acao_rota:
            self.widget_editor.ao_clicar_nova_rota(ponto_inicial=pos_cena)
        evento.accept()


class WidgetEditorMapas(QWidget):
    alterado = Signal(bool)

    def __init__(
        self,
        mapas_controller: Any | None = None,
        parent: QWidget | None = None,
        standalone: bool = False,
        croqui_model: Any | None = None,
        croqui_controller: Any | None = None,
        *,
        executor_menu: Callable[[QMenu, Any], Any] | None = None,
        executor_dialogo: Callable[[QDialog], int] | None = None,
    ) -> None:
        super().__init__(parent)
        self.standalone = standalone
        self._executor_menu: Callable[[QMenu, Any], Any] | None = executor_menu
        self._executor_dialogo: Callable[[QDialog], int] | None = executor_dialogo
        self._mapas_controller: Any | None = mapas_controller
        self._croqui_model: Any | None = croqui_model or (getattr(mapas_controller, "model", None))
        self._croqui_controller: Any | None = croqui_controller or (
            getattr(mapas_controller, "croqui_controller", None)
        )
        self.msg_mapa_proxy: Any | None = None
        self.itens_poi: dict[Any, Any] = {}
        self.dados_arquivos: dict[Any, Any] = {}
        self.esta_modificado: bool = False
        self.bulk_base_dims: dict[Any, Any] = {}
        self.bulk_tipo_ativo: str | None = None
        self.modo_desenho: bool = False
        self.pontos_desenho: list[QPointF] = []
        self.item_desenho_temp: Any | None = None
        self.alcas_desenho_temp: list[Any] = []
        self.path_desenho_temp: QGraphicsPathItem | None = None
        self.modo_nova_rota: bool = False
        self.dados_nova_rota_atual: dict[str, Any] | None = None
        self.pontos_nova_rota: list[QPointF] = []
        self.item_desenho_nova_rota_temp: QGraphicsPathItem | None = None
        self.alcas_desenho_nova_rota_temp: list[Any] = []
        self.item_mira_snap: QGraphicsEllipseItem | None = None
        self.item_ghost_preview_temp: QGraphicsPathItem | None = None
        self.popover_confluencia_ativo: Any | None = None
        self._ponto_confluencia_pendente: QPointF | None = None
        self.ultimo_resultado_snap: Any | None = None
        self.modo_conversao: bool = False
        self.origem_selecao: QPointF | None = None
        self.item_selecao_conversao: QGraphicsRectItem | None = None
        self.dados_atuais: dict[str, Any] | None = None
        self.sg_idx: int | None = -1
        self.mapa_idx: int | None = -1
        self.s_idx: int | None = -1
        self.e_idx: int | None = -1
        self.tipo: str | None = None
        self.item_hover_camera_overlay: Any | None = None
        self.item_camera_overlay: Any | None = None
        self.referencia_linkagem_ativa: Any | None = None
        self.idx_referencia_linkagem: int = -1
        self.referencia_selecionada: Any | None = None
        self.idx_referencia_selecionada: int = -1
        self._ultimo_estilo_poi: dict[str, Any] = {
            "cor": "",
            "preenchido": False,
            "raio": 40,
            "raio_ponto_opaco": 8,
            "comprimento": 80,
            "largura": 80,
            "tamanho_fonte": 0,
        }

        self._setup_ui()

        if self.croqui_model and hasattr(self.croqui_model, "imagem_alterada"):
            self.croqui_model.imagem_alterada.connect(self._on_imagem_alterada)
            self._model_imagem_conectado = self.croqui_model
        else:
            self._model_imagem_conectado = None
        self._model_repeated_conectado = None
        self._model_lista_conectado: Any | None = None
        self._caminho_imagem_renderizado: str = ""
        self._dimensoes_imagem_renderizadas: tuple[int, int] = (0, 0)

        if self.croqui_model:
            self._conectar_model_repeated(self.croqui_model)
        elif self.mapas_controller and getattr(self.mapas_controller, "model", None):
            self._conectar_model_repeated(self.mapas_controller.model)

    def definir_executor_menu(self, executor: Callable[[QMenu, Any], Any] | None) -> None:
        self._executor_menu = executor

    def definir_executor_dialogo(self, executor: Callable[[QDialog], int] | None) -> None:
        self._executor_dialogo = executor

    @property
    def mapas_controller(self) -> Any | None:
        return self._mapas_controller

    @mapas_controller.setter
    def mapas_controller(self, valor: Any | None) -> None:
        self._mapas_controller = valor
        if valor and getattr(valor, "model", None) and not self._croqui_model:
            self._croqui_model = valor.model
        if hasattr(self, "painel_referencias") and self.painel_referencias is not None:
            self.painel_referencias.mapas_controller = valor

    @property
    def croqui_model(self) -> Any | None:
        return self._croqui_model

    @croqui_model.setter
    def croqui_model(self, valor: Any | None) -> None:
        self._croqui_model = valor
        if hasattr(self, "painel_referencias") and self.painel_referencias is not None:
            self.painel_referencias.croqui_model = valor

    @property
    def croqui_controller(self) -> Any | None:
        return self._croqui_controller

    @croqui_controller.setter
    def croqui_controller(self, valor: Any | None) -> None:
        self._croqui_controller = valor

        # Estilo geral para combinar com o editor
        self.setStyleSheet("""
            QWidget { font-family: 'Segoe UI', sans-serif; }
            QPushButton { 
                padding: 8px; 
                border-radius: 4px; 
                background-color: #f0f0f0;
                border: 1px solid #ccc;
            }
            QPushButton:hover { background-color: #e0e0e0; }
            QPushButton#btn_salvar { 
                background-color: #2b579a; 
                color: white; 
                font-weight: bold; 
                border: none;
                font-size: 13px;
            }
            QPushButton#btn_salvar:hover { background-color: #244b85; }
            QListWidget { 
                border: 1px solid #dee2e6; 
                background-color: white;
                border-radius: 4px;
            }
        """)

        # Removido o carregamento automatico de pasta legada

    @property
    def convert_mode(self) -> bool:
        return self.modo_conversao

    @convert_mode.setter
    def convert_mode(self, v: bool) -> None:
        self.modo_conversao = v

    @property
    def drawing_mode(self) -> bool:
        return self.modo_desenho

    @drawing_mode.setter
    def drawing_mode(self, v: bool) -> None:
        self.modo_desenho = v

    @property
    def selection_origin(self) -> QPointF | None:
        return self.origem_selecao

    @selection_origin.setter
    def selection_origin(self, v: QPointF | None) -> None:
        self.origem_selecao = v

    # Aliases de compatibilidade para suporte a scripts/editar_mapas_test.py
    def add_drawing_point(self, pos: QPointF) -> None:
        return self.adicionar_ponto_desenho(pos)

    def finish_conversion_area(self, rect: QRectF) -> None:
        return self.finalizar_area_conversao(rect)

    def _setup_ui(self) -> None:
        layout_principal = QHBoxLayout(self)
        layout_principal.setContentsMargins(0, 0, 0, 0)
        layout_principal.setSpacing(0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setStyleSheet("""
            QSplitter::handle {
                background: transparent;
            }
        """)

        # Painel Esquerdo (Sidebar de Mapas)
        self.widget_esquerdo = QWidget()
        self.widget_esquerdo.setMinimumWidth(260)
        self.widget_esquerdo.setStyleSheet(
            "background-color: #f8f9fa; border-right: 1px solid #dee2e6;"
        )
        layout_esquerdo = QVBoxLayout(self.widget_esquerdo)
        layout_esquerdo.setContentsMargins(8, 8, 8, 8)
        layout_esquerdo.setSpacing(4)

        self.label_titulo_arquivos = QLabel("Arquivos de Mapa")
        self.label_titulo_arquivos.setStyleSheet("font-weight: bold; color: #444; font-size: 13px;")
        layout_esquerdo.addWidget(self.label_titulo_arquivos)

        self.list_widget = QListWidget()
        from PySide6.QtWidgets import QSizePolicy

        self.list_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout_esquerdo.addWidget(self.list_widget, stretch=1)

        from editor.views.estilo import Icones

        # Linha de criação rápida: Círculo e Retângulo lado a lado (cabem confortavelmente em 2 colunas)
        layout_pois_dupla = QHBoxLayout()
        layout_pois_dupla.setSpacing(4)

        self.btn_add_circ = QPushButton(" Círculo")
        self.btn_add_circ.setIcon(Icones.obter("dados"))
        self.btn_add_circ.clicked.connect(lambda: self.adicionar_poi("circulo"))
        layout_pois_dupla.addWidget(self.btn_add_circ)

        self.btn_add_box = QPushButton(" Retângulo")
        self.btn_add_box.setIcon(Icones.obter("imagens"))
        self.btn_add_box.clicked.connect(lambda: self.adicionar_poi("retangulo"))
        layout_pois_dupla.addWidget(self.btn_add_box)
        layout_esquerdo.addLayout(layout_pois_dupla)

        # Polígono em largura total
        self.btn_add_poligono = QPushButton(" Novo Polígono")
        self.btn_add_poligono.setIcon(Icones.obter("mapas"))
        self.btn_add_poligono.clicked.connect(lambda: self.adicionar_poi("poligono"))
        layout_esquerdo.addWidget(self.btn_add_poligono)

        # Nova Rota no Mapa
        self.btn_nova_rota = QPushButton("➕ Nova Rota (R)")
        self.btn_nova_rota.setShortcut(Qt.Key.Key_R)
        self.btn_nova_rota.setIcon(Icones.obter("mapas"))
        self.btn_nova_rota.clicked.connect(self.ao_clicar_nova_rota)
        layout_esquerdo.addWidget(self.btn_nova_rota)

        # Nova Linha Avulsa (sem ligação)
        self.btn_nova_linha_avulsa = QPushButton("➕ Linha Avulsa (L)")
        self.btn_nova_linha_avulsa.setShortcut(Qt.Key.Key_L)
        self.btn_nova_linha_avulsa.setIcon(Icones.obter("mapas"))
        self.btn_nova_linha_avulsa.setToolTip(
            "Adiciona uma nova linha livre no mapa sem vínculo obrigatório com uma escalada."
        )
        self.btn_nova_linha_avulsa.clicked.connect(
            lambda: self.iniciar_modo_nova_rota(dados_rota={"sem_ligacao": True})
        )
        layout_esquerdo.addWidget(self.btn_nova_linha_avulsa)

        self.btn_converter = QPushButton(" Retângulo -> Círculo")
        self.btn_converter.setToolTip(
            "Converte Retângulos em Círculos. Se já estiver no modo, clique novamente para converter TODOS os retângulos."
        )
        self.btn_converter.clicked.connect(self.alternar_modo_conversao)
        layout_esquerdo.addWidget(self.btn_converter)

        self.btn_substituir_imagem = QPushButton(" Substituir Imagem...")
        self.btn_substituir_imagem.setIcon(Icones.obter("imagens"))
        self.btn_substituir_imagem.clicked.connect(self.substituir_imagem_mapa)
        layout_esquerdo.addWidget(self.btn_substituir_imagem)

        self.btn_abrir_editor_imagens = QPushButton(" Abrir no Editor de Imagens")
        self.btn_abrir_editor_imagens.setIcon(Icones.obter("imagens"))
        self.btn_abrir_editor_imagens.clicked.connect(self.abrir_no_editor_imagens)
        layout_esquerdo.addWidget(self.btn_abrir_editor_imagens)

        layout_bulk = QVBoxLayout()
        layout_bulk.setSpacing(3)
        label_bulk = QLabel("Redimensionamento:")
        label_bulk.setStyleSheet("font-weight: bold; color: #555; font-size: 11px;")
        layout_bulk.addWidget(label_bulk)

        # Sliders de redimensionamento em massa em linhas horizontais compactas
        linha_circ = QHBoxLayout()
        lbl_circ = QLabel("Círculos:")
        lbl_circ.setFixedWidth(65)
        self.slider_circ = QSlider(Qt.Orientation.Horizontal)
        self.slider_circ.setRange(-50, 50)
        self.slider_circ.setValue(0)
        self.slider_circ.sliderPressed.connect(lambda: self.ao_pressionar_slider_bulk("circulo"))
        self.slider_circ.valueChanged.connect(lambda v: self.ao_mover_slider_bulk(v, "circulo"))
        self.slider_circ.sliderReleased.connect(lambda: self.ao_soltar_slider_bulk("circulo"))
        self.label_circ = QLabel("0%")
        self.label_circ.setFixedWidth(32)
        self.label_circ.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        linha_circ.addWidget(lbl_circ)
        linha_circ.addWidget(self.slider_circ)
        linha_circ.addWidget(self.label_circ)
        layout_bulk.addLayout(linha_circ)

        linha_box = QHBoxLayout()
        lbl_box = QLabel("Retângulos:")
        lbl_box.setFixedWidth(65)
        self.slider_box = QSlider(Qt.Orientation.Horizontal)
        self.slider_box.setRange(-50, 50)
        self.slider_box.setValue(0)
        self.slider_box.sliderPressed.connect(lambda: self.ao_pressionar_slider_bulk("retangulo"))
        self.slider_box.valueChanged.connect(lambda v: self.ao_mover_slider_bulk(v, "retangulo"))
        self.slider_box.sliderReleased.connect(lambda: self.ao_soltar_slider_bulk("retangulo"))
        self.label_box = QLabel("0%")
        self.label_box.setFixedWidth(32)
        self.label_box.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        linha_box.addWidget(lbl_box)
        linha_box.addWidget(self.slider_box)
        linha_box.addWidget(self.label_box)
        layout_bulk.addLayout(linha_box)

        linha_quad = QHBoxLayout()
        lbl_quad = QLabel("Quadrados:")
        lbl_quad.setFixedWidth(65)
        self.slider_quad = QSlider(Qt.Orientation.Horizontal)
        self.slider_quad.setRange(-50, 50)
        self.slider_quad.setValue(0)
        self.slider_quad.sliderPressed.connect(lambda: self.ao_pressionar_slider_bulk("quadrado"))
        self.slider_quad.valueChanged.connect(lambda v: self.ao_mover_slider_bulk(v, "quadrado"))
        self.slider_quad.sliderReleased.connect(lambda: self.ao_soltar_slider_bulk("quadrado"))
        self.label_quad = QLabel("0%")
        self.label_quad.setFixedWidth(32)
        self.label_quad.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        linha_quad.addWidget(lbl_quad)
        linha_quad.addWidget(self.slider_quad)
        linha_quad.addWidget(self.label_quad)
        layout_bulk.addLayout(linha_quad)

        linha_nos_linha = QHBoxLayout()
        lbl_nos_linha = QLabel("Nós de Linha:")
        lbl_nos_linha.setFixedWidth(65)
        self.slider_nos_linha = QSlider(Qt.Orientation.Horizontal)
        self.slider_nos_linha.setRange(-50, 50)
        self.slider_nos_linha.setValue(0)
        self.slider_nos_linha.sliderPressed.connect(
            lambda: self.ao_pressionar_slider_bulk("nos_linha")
        )
        self.slider_nos_linha.valueChanged.connect(
            lambda v: self.ao_mover_slider_bulk(v, "nos_linha")
        )
        self.slider_nos_linha.sliderReleased.connect(
            lambda: self.ao_soltar_slider_bulk("nos_linha")
        )
        self.label_nos_linha = QLabel("0%")
        self.label_nos_linha.setFixedWidth(32)
        self.label_nos_linha.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        linha_nos_linha.addWidget(lbl_nos_linha)
        linha_nos_linha.addWidget(self.slider_nos_linha)
        linha_nos_linha.addWidget(self.label_nos_linha)
        layout_bulk.addLayout(linha_nos_linha)

        linha_espessura = QHBoxLayout()
        lbl_espessura = QLabel("Espessura Linhas:")
        lbl_espessura.setFixedWidth(65)
        self.slider_espessura_linha = QSlider(Qt.Orientation.Horizontal)
        self.slider_espessura_linha.setRange(-50, 50)
        self.slider_espessura_linha.setValue(0)
        self.slider_espessura_linha.sliderPressed.connect(
            lambda: self.ao_pressionar_slider_bulk("espessura_linha")
        )
        self.slider_espessura_linha.valueChanged.connect(
            lambda v: self.ao_mover_slider_bulk(v, "espessura_linha")
        )
        self.slider_espessura_linha.sliderReleased.connect(
            lambda: self.ao_soltar_slider_bulk("espessura_linha")
        )
        self.label_espessura_linha = QLabel("0%")
        self.label_espessura_linha.setFixedWidth(32)
        self.label_espessura_linha.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        linha_espessura.addWidget(lbl_espessura)
        linha_espessura.addWidget(self.slider_espessura_linha)
        linha_espessura.addWidget(self.label_espessura_linha)
        layout_bulk.addLayout(linha_espessura)

        layout_esquerdo.addLayout(layout_bulk)

        # Painel Direito (Visualizador)
        widget_direito = QWidget()
        layout_direito = QVBoxLayout(widget_direito)
        layout_direito.setContentsMargins(5, 5, 5, 5)

        self.visualizador = VisualizadorMapa()
        self.visualizador.setStyleSheet(
            "background-color: #e9ecef; border: 1px solid #dee2e6; border-radius: 4px;"
        )

        self.label_modo = QLabel(
            "MODO DESENHO - Clique para pontos, feche no primeiro. Espaço+Arrastar ou Botão Meio: Mover mapa. Dir: Desfazer."
        )
        self.label_modo.setStyleSheet(
            "color: white; background-color: #dc3545; font-weight: bold; padding: 8px; border-radius: 4px;"
        )
        self.label_modo.setVisible(False)
        self.label_modo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout_direito.addWidget(self.label_modo)

        self.label_conversao = QLabel(
            "MODO CONVERSÃO - Selecione uma área no mapa ou CLIQUE NO BOTÃO NOVAMENTE para converter TODAS as boxes."
        )
        self.label_conversao.setStyleSheet(
            "color: white; background-color: #fd7e14; font-weight: bold; padding: 8px; border-radius: 4px;"
        )
        self.label_conversao.setVisible(False)
        self.label_conversao.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout_direito.addWidget(self.label_conversao)

        self.label_info = QLabel(
            "Dicas: Espaço+Arrastar / Botão Meio (Mover Mapa) | Ctrl+Arrastar (Redimensionar) | Shift+Arrastar (Girar Retângulo)"
        )
        self.label_info.setStyleSheet("color: #6c757d; font-style: italic; font-size: 11px;")
        self.label_info.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout_direito.addWidget(self.label_info)

        self.label_placeholder = QLabel(
            "Selecione um mapa na árvore de Dados para começar a editar."
            if not self.standalone
            else "Selecione um arquivo de mapa na lista à esquerda para começar a editar."
        )
        self.label_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label_placeholder.setStyleSheet("color: #999; font-size: 16px; font-style: italic;")
        layout_direito.addWidget(self.label_placeholder)

        layout_direito.addWidget(self.visualizador)

        # Conecta o clique no item
        self.list_widget.itemSelectionChanged.connect(self._on_mapa_selecionado)

        self.splitter.addWidget(self.widget_esquerdo)
        self.splitter.addWidget(widget_direito)

        layout_principal.addWidget(self.splitter)
        from editor.views.widget_painel_referencias import PainelReferencias

        self.painel_referencias = PainelReferencias(self._mapas_controller, parent=self)
        self.splitter.addWidget(self.painel_referencias)
        self.splitter.setSizes([260, 680, 260])
        self.painel_referencias.destacar_pois.connect(self.destacar_pois_temporariamente)
        self.painel_referencias.remover_destaque_pois.connect(self.remover_destaque_pois)
        self.painel_referencias.referencia_selecionada.connect(self._on_referencia_selecionada)
        self.painel_referencias.referencia_desmarcada.connect(self._on_referencia_desmarcada)
        self.painel_referencias.iniciar_modo_linkagem.connect(self.iniciar_modo_linkagem)
        self.painel_referencias.parar_modo_linkagem.connect(self.parar_modo_linkagem)
        self.painel_referencias.iniciar_modo_camera.connect(self.iniciar_modo_camera)
        self.painel_referencias.parar_modo_camera.connect(self.parar_modo_camera)
        self.painel_referencias.salvar_modo_camera.connect(self.salvar_ajuste_camera)
        self.painel_referencias.remover_ajuste_camera.connect(self.remover_ajuste_camera)

    def _on_referencia_selecionada(self, index: int, referencia: Any) -> None:
        self.referencia_selecionada = referencia
        self.idx_referencia_selecionada = index
        if not getattr(self, "modo_linkagem", False):
            self.referencia_linkagem_ativa = None
        self.destacar_pois_temporariamente(referencia)

    def _on_referencia_desmarcada(self) -> None:
        self.referencia_selecionada = None
        self.idx_referencia_selecionada = -1
        self.remover_destaque_pois()

    def _conectar_model_repeated(self, model: Any) -> None:
        """Conecta com segurança os sinais de repeated do CroquiModel."""
        if not model or getattr(self, "_model_repeated_conectado", None) is model:
            return
        if getattr(self, "_model_repeated_conectado", None) is not None:
            try:
                cast(Any, self._model_repeated_conectado).repeated_item_alterado.disconnect(
                    self._on_repeated_item_alterado
                )
                cast(Any, self._model_repeated_conectado).repeated_adicionado.disconnect(
                    self._on_repeated_adicionado
                )
                cast(Any, self._model_repeated_conectado).repeated_removido.disconnect(
                    self._on_repeated_removido
                )
            except Exception as exc:
                logger.warning("Falha ao desconectar sinais repeated do CroquiModel: %s", exc)
        if hasattr(model, "repeated_item_alterado"):
            cast(Any, model).repeated_item_alterado.connect(self._on_repeated_item_alterado)
        if hasattr(model, "repeated_adicionado"):
            cast(Any, model).repeated_adicionado.connect(self._on_repeated_adicionado)
        if hasattr(model, "repeated_removido"):
            cast(Any, model).repeated_removido.connect(self._on_repeated_removido)
        self._model_repeated_conectado = model

    def _mapa_ativo_valido(self) -> bool:
        """Verifica se o mapa atual selecionado existe e pertence à árvore ativa do CroquiModel."""
        model = self.croqui_model or (
            getattr(self.mapas_controller, "model", None) if self.mapas_controller else None
        )
        if not model:
            return True
        if not hasattr(model, "obter_croqui_readonly"):
            return True
        try:
            croqui_root = model.obter_croqui_readonly()
        except Exception as exc:
            logger.warning("Falha ao consultar croqui readonly em _mapa_ativo_valido: %s", exc)
            return True
        from editor.models.readonly_proxy import ReadOnlyProxy

        croqui_real = croqui_root
        if isinstance(croqui_real, ReadOnlyProxy):
            croqui_real = object.__getattribute__(croqui_real, "_obj")

        if not isinstance(croqui_real, Message):
            return True
        if (
            getattr(croqui_real, "_mock_name", None) is not None
            or getattr(croqui_real, "_mock_methods", None) is not None
        ):
            return True

        if self.msg_mapa_proxy is None:
            return False

        caminho = resolver_caminho_mensagem(croqui_real, self.msg_mapa_proxy)
        return bool(caminho)

    def _item_grafico_valido(self, item: Any, cena_esperada: Any | None = None) -> bool:
        """Verifica se um QGraphicsItem possui ponteiro C++ válido e pertence à cena esperada."""
        if item is None:
            return False
        try:
            if shiboken6 is not None and hasattr(shiboken6, "isValid"):
                if not shiboken6.isValid(item):
                    return False
            if cena_esperada is not None and hasattr(item, "scene"):
                cena_item = item.scene()
                if cena_item is not None and cena_item != cena_esperada:
                    return False
            return True
        except Exception as exc:
            logger.warning("Falha ao validar item gráfico na cena do mapa: %s", exc)
            return False

    def _remover_item_seguro(self, item: Any, cena: Any | None = None) -> None:
        """Remove um QGraphicsItem da cena com segurança, garantindo que seu objeto C++ subjacente não foi deletado."""
        if item is None:
            return
        try:
            if shiboken6 is not None and hasattr(shiboken6, "isValid"):
                if not shiboken6.isValid(item):
                    return
            target_cena = cena
            if target_cena is None and self.dados_atuais:
                target_cena = self.dados_atuais.get("cena")
            if target_cena is None and hasattr(item, "scene"):
                target_cena = item.scene()
            if target_cena is not None:
                if hasattr(item, "scene") and item.scene() == target_cena:
                    target_cena.removeItem(item)
        except Exception as exc:
            logger.warning("Falha ao remover item gráfico da cena do mapa: %s", exc)

    def cancelar_modos_interativos(self) -> None:
        """Encerra com segurança quaisquer modos temporários ou interativos ativos."""
        if getattr(self, "modo_desenho", False):
            self.cancelar_modo_desenho()
        if getattr(self, "modo_nova_rota", False):
            self.cancelar_modo_nova_rota()
        if getattr(self, "modo_conversao", False):
            self.parar_modo_conversao()
        if getattr(self, "modo_camera", False):
            self.parar_modo_camera()
        if getattr(self, "modo_linkagem", False):
            self.parar_modo_linkagem()
        if hasattr(self, "item_hover_camera_overlay") and self.item_hover_camera_overlay:
            self._remover_item_seguro(self.item_hover_camera_overlay)
            self.item_hover_camera_overlay = None
        if hasattr(self, "item_camera_overlay") and self.item_camera_overlay:
            self._remover_item_seguro(self.item_camera_overlay)
            self.item_camera_overlay = None

    def descarregar_mapa(self) -> None:
        """Descarrega o mapa atual, limpando a cena, itens e referências."""
        self.cancelar_modos_interativos()
        self.item_hover_camera_overlay = None
        self.item_camera_overlay = None
        self.msg_mapa_proxy = None
        self._caminho_imagem_renderizado = ""
        self._dimensoes_imagem_renderizadas = (0, 0)
        self.sg_idx = -1
        self.mapa_idx = -1
        self.s_idx = -1
        self.e_idx = -1
        self.tipo = None
        self.itens_poi.clear()
        if self.dados_atuais:
            cena = self.dados_atuais.get("cena")
            if cena:
                cena.clear()
            self.dados_atuais["itens_bb"] = []
        self.visualizador.setScene(None)
        self.label_placeholder.show()
        if hasattr(self, "painel_referencias") and self.painel_referencias:
            self.painel_referencias.carregar_mapa(None)
        self.list_widget.blockSignals(True)
        self.list_widget.clearSelection()
        self.list_widget.setCurrentRow(-1)
        self.list_widget.blockSignals(False)

    def configurar_lista_mapas(self) -> None:
        """Conecta o modelo reativo e preenche a lista."""
        model = self.croqui_model or (
            getattr(self.mapas_controller, "model", None) if self.mapas_controller else None
        )
        if not model:
            return

        self._conectar_model_repeated(model)
        if self._model_imagem_conectado is not model:
            if self._model_imagem_conectado is not None and hasattr(
                self._model_imagem_conectado, "imagem_alterada"
            ):
                try:
                    self._model_imagem_conectado.imagem_alterada.disconnect(
                        self._on_imagem_alterada
                    )
                except Exception as exc:
                    logger.warning(
                        "Falha ao desconectar imagem_alterada no WidgetEditorMapas: %s", exc
                    )
            if hasattr(model, "imagem_alterada"):
                model.imagem_alterada.connect(self._on_imagem_alterada)
                self._model_imagem_conectado = model

        if self._model_lista_conectado is not model:
            antigo = self._model_lista_conectado
            if antigo is not None:
                for nome_sinal, slot in (
                    ("dado_alterado", self._atualizar_lista_mapas),
                    ("repeated_adicionado", self._atualizar_lista_mapas),
                    ("repeated_removido", self._atualizar_lista_mapas),
                    ("croqui_salvo", self._on_croqui_salvo),
                ):
                    if hasattr(antigo, nome_sinal):
                        try:
                            getattr(antigo, nome_sinal).disconnect(slot)
                        except Exception as exc:
                            logger.warning(
                                "Falha ao desconectar %s no WidgetEditorMapas: %s",
                                nome_sinal,
                                exc,
                            )
            for nome_sinal, slot in (
                ("dado_alterado", self._atualizar_lista_mapas),
                ("repeated_adicionado", self._atualizar_lista_mapas),
                ("repeated_removido", self._atualizar_lista_mapas),
                ("croqui_salvo", self._on_croqui_salvo),
            ):
                if hasattr(model, nome_sinal):
                    try:
                        getattr(model, nome_sinal).connect(slot)
                    except Exception as exc:
                        logger.warning(
                            "Falha ao conectar %s no WidgetEditorMapas: %s",
                            nome_sinal,
                            exc,
                        )
            self._model_lista_conectado = model

        self._atualizar_lista_mapas()

    def _ressincronizar_mapa_ativo_se_alterado(self) -> None:
        """Re-renderiza automaticamente o mapa ativo caso caminho ou dimensões tenham mudado."""
        if self.msg_mapa_proxy is None or not self._mapa_ativo_valido():
            return
        caminho_atual = str(getattr(self.msg_mapa_proxy, "caminho_imagem_mapa", "") or "").replace(
            "\\", "/"
        )
        dims_atuais = (
            int(getattr(self.msg_mapa_proxy, "largura_mapa", 0) or 0),
            int(getattr(self.msg_mapa_proxy, "altura_mapa", 0) or 0),
        )
        mudou_caminho = caminho_atual != self._caminho_imagem_renderizado
        mudou_dims = dims_atuais != (0, 0) and dims_atuais != self._dimensoes_imagem_renderizadas
        if mudou_caminho or mudou_dims:
            self.carregar_mapa(self.msg_mapa_proxy, reset_zoom=mudou_caminho or mudou_dims)

    def _on_croqui_salvo(self) -> None:
        """Ressincroniza lista e cena do mapa ativo após salvamento (UI ou MCP)."""
        self._atualizar_lista_mapas()
        if self.msg_mapa_proxy is not None and self._mapa_ativo_valido():
            self.carregar_mapa(self.msg_mapa_proxy, reset_zoom=False)

    def _atualizar_lista_mapas(self, *args: Any) -> None:
        """Reconstrói a lista lendo do CroquiModel."""
        if len(args) >= 2 and args[1] in ("largura_mapa", "altura_mapa"):
            self._ressincronizar_mapa_ativo_se_alterado()
            return
        campos_em_escopo = (
            "caminho_imagem_mapa",
            "mapas",
            "setores_ou_grupos",
            "setores",
            "mapas_gerais",
        )
        if len(args) >= 2 and args[1] not in campos_em_escopo:
            return

        from pathlib import Path

        from PySide6.QtCore import Qt

        # Salva seleção atual
        current_item = self.list_widget.currentItem()
        selected_data = current_item.data(Qt.ItemDataRole.UserRole) if current_item else None

        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        self.list_widget.blockSignals(False)
        model = self.croqui_model or (
            getattr(self.mapas_controller, "model", None) if self.mapas_controller else None
        )
        if not model:
            return

        croqui_msg = model.obter_croqui_readonly()

        # Mapas Gerais do Croqui
        if croqui_msg.HasField("mapas_gerais"):
            for m_idx, mapa in enumerate(croqui_msg.mapas_gerais.conteudo.mapas):
                if not mapa.caminho_imagem_mapa:
                    continue
                nome = Path(mapa.caminho_imagem_mapa).name
                item = QListWidgetItem(nome)
                item.setData(Qt.ItemDataRole.UserRole, ("mapa_geral", -1, m_idx))
                self.list_widget.addItem(item)

        for sg_idx, sg in enumerate(croqui_msg.setores_ou_grupos):
            # Mapas do Setor
            if getattr(sg, "setor", None):
                for m_idx, mapa in enumerate(sg.setor.conteudo.mapas):
                    if not mapa.caminho_imagem_mapa:
                        continue
                    nome = Path(mapa.caminho_imagem_mapa).name
                    item = QListWidgetItem(nome)
                    item.setData(Qt.ItemDataRole.UserRole, ("setor", sg_idx, m_idx))
                    self.list_widget.addItem(item)

                # Mapas de Escaladas do Setor
                for e_idx, escalada in enumerate(sg.setor.conteudo.escaladas):
                    for m_idx, mapa in enumerate(escalada.mapas):
                        if not mapa.caminho_imagem_mapa:
                            continue
                        nome = Path(mapa.caminho_imagem_mapa).name
                        item = QListWidgetItem(nome)
                        item.setData(
                            Qt.ItemDataRole.UserRole,
                            ("escalada_setor", sg_idx, e_idx, m_idx),
                        )
                        self.list_widget.addItem(item)

            # Mapas do Grupo e seus Sub-setores
            if getattr(sg, "grupo", None):
                for m_idx, mapa in enumerate(sg.grupo.conteudo.mapas):
                    if not mapa.caminho_imagem_mapa:
                        continue
                    nome = Path(mapa.caminho_imagem_mapa).name
                    item = QListWidgetItem(nome)
                    item.setData(Qt.ItemDataRole.UserRole, ("grupo", sg_idx, m_idx))
                    self.list_widget.addItem(item)

                for s_idx, subsetor in enumerate(sg.grupo.conteudo.setores):
                    for m_idx, mapa in enumerate(subsetor.conteudo.mapas):
                        if not mapa.caminho_imagem_mapa:
                            continue
                        nome = Path(mapa.caminho_imagem_mapa).name
                        item = QListWidgetItem(nome)
                        item.setData(Qt.ItemDataRole.UserRole, ("subsetor", sg_idx, s_idx, m_idx))
                        self.list_widget.addItem(item)

                    # Mapas de Escaladas do Sub-setor
                    for e_idx, escalada in enumerate(subsetor.conteudo.escaladas):
                        for m_idx, mapa in enumerate(escalada.mapas):
                            if not mapa.caminho_imagem_mapa:
                                continue
                            nome = Path(mapa.caminho_imagem_mapa).name
                            item = QListWidgetItem(nome)
                            item.setData(
                                Qt.ItemDataRole.UserRole,
                                ("escalada_subsetor", sg_idx, s_idx, e_idx, m_idx),
                            )
                            self.list_widget.addItem(item)

        # Restaura a seleção da lista
        if selected_data:
            for i in range(self.list_widget.count()):
                item = self.list_widget.item(i)
                if item.data(Qt.ItemDataRole.UserRole) == selected_data:
                    self.list_widget.blockSignals(True)
                    self.list_widget.setCurrentItem(item)
                    self.list_widget.scrollToItem(item)
                    self.list_widget.blockSignals(False)
                    break
        elif self.mapa_idx is not None and self.mapa_idx >= 0:
            self.list_widget.blockSignals(True)
            s_idx = getattr(self, "s_idx", -1)
            e_idx = getattr(self, "e_idx", -1)
            tipo = getattr(self, "tipo", None)
            self.selecionar_mapa_por_indices(
                self.sg_idx,
                self.mapa_idx,
                s_idx=s_idx if s_idx is not None else -1,
                e_idx=e_idx if e_idx is not None else -1,
                tipo=tipo,
            )
            self.list_widget.blockSignals(False)

        # Se havia mapa ativo mas ele não é mais válido na árvore ativa, descarrega;
        # caso contrário, re-renderiza automaticamente se imagem ou dimensões mudaram.
        if self.msg_mapa_proxy is not None:
            if not self._mapa_ativo_valido():
                self.descarregar_mapa()
            else:
                self._ressincronizar_mapa_ativo_se_alterado()

    def _on_mapa_selecionado(self) -> None:
        item = self.list_widget.currentItem()
        if not item:
            return

        indices = item.data(Qt.ItemDataRole.UserRole)
        if not indices:
            return

        e_idx = -1
        if len(indices) == 4:
            if indices[0] == "escalada_setor":
                tipo, sg_idx, e_idx, m_idx = indices
                s_idx = -1
            else:
                tipo, sg_idx, s_idx, m_idx = indices
        elif len(indices) == 5:
            tipo, sg_idx, s_idx, e_idx, m_idx = indices
        else:
            tipo, sg_idx, m_idx = indices
            s_idx = -1

        if not self.mapas_controller or not self.mapas_controller.model:
            return

        croqui_msg = self.mapas_controller.model.obter_croqui_readonly()
        try:
            if tipo == "mapa_geral":
                mapa = croqui_msg.mapas_gerais.conteudo.mapas[m_idx]
            elif tipo == "grupo":
                mapa = croqui_msg.setores_ou_grupos[sg_idx].grupo.conteudo.mapas[m_idx]
            elif tipo == "subsetor":
                mapa = (
                    croqui_msg.setores_ou_grupos[sg_idx]
                    .grupo.conteudo.setores[s_idx]
                    .conteudo.mapas[m_idx]
                )
            elif tipo == "escalada_setor":
                mapa = (
                    croqui_msg.setores_ou_grupos[sg_idx]
                    .setor.conteudo.escaladas[e_idx]
                    .mapas[m_idx]
                )
            elif tipo == "escalada_subsetor":
                mapa = (
                    croqui_msg.setores_ou_grupos[sg_idx]
                    .grupo.conteudo.setores[s_idx]
                    .conteudo.escaladas[e_idx]
                    .mapas[m_idx]
                )
            else:  # setor
                mapa = croqui_msg.setores_ou_grupos[sg_idx].setor.conteudo.mapas[m_idx]

            self.set_mapa_atual(mapa, sg_idx, m_idx, s_idx=s_idx, e_idx=e_idx, tipo=tipo)
        except IndexError:
            pass  # Prevenção de falhas de sincronia na deleção

    def selecionar_mapa_por_indices(
        self,
        grupo_idx: int | None = None,
        mapa_idx: int | None = None,
        s_idx: int | None = -1,
        e_idx: int | None = -1,
        tipo: str | None = None,
    ) -> bool:
        """Seleciona visualmente o mapa na lista dado os seus índices, disparando a atualização da tela."""
        for i in range(self.list_widget.count()):
            item = self.list_widget.item(i)
            indices = item.data(Qt.ItemDataRole.UserRole)
            if not indices:
                continue

            match = False
            if tipo is not None:
                if tipo == "mapa_geral":
                    match = (
                        len(indices) == 3 and indices[0] == "mapa_geral" and indices[2] == mapa_idx
                    )
                elif tipo == "setor":
                    match = (
                        len(indices) == 3
                        and indices[0] == "setor"
                        and indices[1] == grupo_idx
                        and indices[2] == mapa_idx
                    )
                elif tipo == "grupo":
                    match = (
                        len(indices) == 3
                        and indices[0] == "grupo"
                        and indices[1] == grupo_idx
                        and indices[2] == mapa_idx
                    )
                elif tipo == "subsetor":
                    match = (
                        len(indices) == 4
                        and indices[0] == "subsetor"
                        and indices[1] == grupo_idx
                        and indices[2] == s_idx
                        and indices[3] == mapa_idx
                    )
                elif tipo == "escalada_setor":
                    match = (
                        len(indices) == 4
                        and indices[0] == "escalada_setor"
                        and indices[1] == grupo_idx
                        and indices[2] == e_idx
                        and indices[3] == mapa_idx
                    )
                elif tipo == "escalada_subsetor":
                    match = (
                        len(indices) == 5
                        and indices[0] == "escalada_subsetor"
                        and indices[1] == grupo_idx
                        and indices[2] == s_idx
                        and indices[3] == e_idx
                        and indices[4] == mapa_idx
                    )
            else:
                if e_idx is not None and e_idx >= 0:
                    if s_idx is not None and s_idx >= 0:
                        match = (
                            len(indices) == 5
                            and indices[0] == "escalada_subsetor"
                            and indices[1] == grupo_idx
                            and indices[2] == s_idx
                            and indices[3] == e_idx
                            and indices[4] == mapa_idx
                        )
                    else:
                        match = (
                            len(indices) == 4
                            and indices[0] == "escalada_setor"
                            and indices[1] == grupo_idx
                            and indices[2] == e_idx
                            and indices[3] == mapa_idx
                        )
                elif s_idx is not None and s_idx >= 0:
                    match = (
                        len(indices) == 4
                        and indices[0] == "subsetor"
                        and indices[1] == grupo_idx
                        and indices[2] == s_idx
                        and indices[3] == mapa_idx
                    )
                elif grupo_idx == -1:
                    match = (
                        len(indices) == 3 and indices[0] == "mapa_geral" and indices[2] == mapa_idx
                    )
                else:
                    match = (
                        len(indices) == 3
                        and indices[0] in ("setor", "grupo")
                        and indices[1] == grupo_idx
                        and indices[2] == mapa_idx
                    )

            if match:
                self.list_widget.setCurrentItem(item)
                self.list_widget.scrollToItem(item)
                return True
        return False

    def set_mapa_atual(
        self,
        msg_mapa_proxy: Any,
        grupo_idx: int | None = -1,
        mapa_idx: int | None = -1,
        s_idx: int | None = -1,
        e_idx: int | None = -1,
        tipo: str = "setor",
    ) -> None:
        """Define o mapa atual para exibição na view, limpando a cena."""
        self.cancelar_modos_interativos()
        self.item_hover_camera_overlay = None
        self.item_camera_overlay = None
        self.msg_mapa_proxy = msg_mapa_proxy
        self.sg_idx = grupo_idx
        self.mapa_idx = mapa_idx
        self.s_idx = s_idx
        self.e_idx = e_idx
        self.tipo = tipo
        self.referencia_selecionada = None
        cena_anterior = self.dados_atuais.get("cena") if self.dados_atuais else None
        if cena_anterior is not None:
            self.visualizador.setScene(None)
            cena_anterior.clear()
            cena_anterior.deleteLater()
        self.dados_atuais = {
            "cena": CenaDesenho(self, parent=self),
            "itens_bb": [],
            "mapa_msg": msg_mapa_proxy,
            "sg_idx": grupo_idx,
            "mapa_idx": mapa_idx,
            "s_idx": s_idx,
            "e_idx": e_idx,
            "tipo": tipo,
        }
        self.itens_poi.clear()

        # Conectar sinais do Model caso haja um MapasController com o Model (necessário para reatividade)
        if self.mapas_controller and self.mapas_controller.model:
            if (
                hasattr(self.mapas_controller, "set_contexto")
                and mapa_idx is not None
                and mapa_idx >= 0
            ):
                if tipo == "mapa_geral":
                    path = (
                        f"page:mapas/node:Croqui/expando:mapas_gerais/expando:mapas/item:{mapa_idx}"
                    )
                elif tipo == "grupo":
                    path = f"page:mapas/node:Croqui/expando:setores_ou_grupos/item:{grupo_idx}/expando:grupo/expando:mapas/item:{mapa_idx}"
                elif tipo == "subsetor":
                    path = f"page:mapas/node:Croqui/expando:setores_ou_grupos/item:{grupo_idx}/expando:grupo/expando:setores/item:{s_idx}/expando:setor/expando:mapas/item:{mapa_idx}"
                elif tipo == "escalada_setor":
                    path = f"page:mapas/node:Croqui/expando:setores_ou_grupos/item:{grupo_idx}/expando:setor/expando:escaladas/item:{e_idx}/expando:mapas/item:{mapa_idx}"
                elif tipo == "escalada_subsetor":
                    path = f"page:mapas/node:Croqui/expando:setores_ou_grupos/item:{grupo_idx}/expando:grupo/expando:setores/item:{s_idx}/expando:setor/expando:escaladas/item:{e_idx}/expando:mapas/item:{mapa_idx}"
                else:
                    path = f"page:mapas/node:Croqui/expando:setores_ou_grupos/item:{grupo_idx}/expando:setor/expando:mapas/item:{mapa_idx}"
                self.mapas_controller.set_contexto(path)

            model = self.croqui_model or (
                getattr(self.mapas_controller, "model", None) if self.mapas_controller else None
            )
            if model:
                self._conectar_model_repeated(model)

        self.painel_referencias.carregar_mapa(msg_mapa_proxy)
        self._renderizar_mapa(reset_zoom=True)

    def carregar_mapa(self, msg_mapa_proxy: Any, reset_zoom: bool = True) -> None:
        """Carrega e renderiza o mapa a partir do objeto ou proxy de mapa."""
        if msg_mapa_proxy is None:
            self.descarregar_mapa()
            return
        self.msg_mapa_proxy = msg_mapa_proxy
        if not self.dados_atuais:
            self.dados_atuais = {"cena": CenaDesenho(self, parent=self), "itens_bb": []}
        self.painel_referencias.carregar_mapa(msg_mapa_proxy)
        self._renderizar_mapa(reset_zoom=reset_zoom)

    def _renderizar_mapa(self, reset_zoom: bool = True) -> None:
        """Lê a mensagem Protobuf e renderiza a cena inteira."""
        if not self.msg_mapa_proxy:
            self.visualizador.setScene(None)
            self.label_placeholder.show()
            return

        old_transform = self.visualizador.transform()
        old_h_scroll = self.visualizador.horizontalScrollBar().value()
        old_v_scroll = self.visualizador.verticalScrollBar().value()

        self.label_placeholder.hide()
        if not self.dados_atuais:
            return
        self.cancelar_modos_interativos()
        dados = self.dados_atuais
        cena = dados["cena"]
        cena.clear()
        self.itens_poi.clear()
        dados["itens_bb"] = []

        if hasattr(self, "modo_linkagem") and self.modo_linkagem:
            self._aplicar_highlight_linkagem()
        if hasattr(self, "modo_camera") and self.modo_camera:
            self.destacar_pois_temporariamente(self.referencia_camera_ativa)

        img_bytes = None
        caminho_rel = getattr(self.msg_mapa_proxy, "caminho_imagem_mapa", None)
        self._caminho_imagem_renderizado = str(caminho_rel or "").replace("\\", "/")
        self._dimensoes_imagem_renderizadas = (
            int(getattr(self.msg_mapa_proxy, "largura_mapa", 0) or 0),
            int(getattr(self.msg_mapa_proxy, "altura_mapa", 0) or 0),
        )
        if self.croqui_model and caminho_rel:
            img_bytes = self.croqui_model.obter_bytes_imagem(caminho_rel)

        if img_bytes and isinstance(img_bytes, (bytes, bytearray, memoryview)):
            pixmap = QPixmap()
            if pixmap.loadFromData(img_bytes):
                item_img = cena.addPixmap(pixmap)
                item_img.setZValue(-100)
            else:
                logger.error(
                    "Falha ao decodificar bytes em memória da imagem do mapa '%s'",
                    caminho_rel,
                )
        else:
            img_path = None
            if self.mapas_controller:
                img_path = self.mapas_controller.obter_caminho_imagem_mapa(self.msg_mapa_proxy)
            elif (
                self.croqui_model
                and hasattr(self.croqui_model, "_caminho_db_atual")
                and self.croqui_model._caminho_db_atual
                and caminho_rel
            ):
                img_path = self.croqui_model._caminho_db_atual / caminho_rel

            if img_path and Path(img_path).exists():
                pixmap = QPixmap(str(img_path))
                if not pixmap.isNull():
                    item_img = cena.addPixmap(pixmap)
                    item_img.setZValue(-100)
                else:
                    logger.error(
                        "Falha ao decodificar arquivo de imagem do mapa '%s'",
                        caminho_rel or img_path,
                    )
            elif caminho_rel:
                logger.warning(
                    "Imagem do mapa '%s' não encontrada em memória nem em disco",
                    caminho_rel,
                )

        for i, poi in enumerate(self.msg_mapa_proxy.pontos_de_interesse):
            self._adicionar_item_cena(poi, i, cena)

        # Define um sceneRect enorme para permitir navegação livre (panning) mesmo
        # se o mapa/cena for menor que o viewport. O QtGraphicsView só habilita
        # scrollbars se o sceneRect exceder o viewport.
        cena.setSceneRect(-50000, -50000, 100000, 100000)
        self.visualizador.setScene(cena)

        if reset_zoom:
            # Em vez de cena.sceneRect() (que agora é enorme), ajustamos
            # o zoom baseado na área ocupada pelos itens (a imagem do mapa e POIs).
            rect_itens = cena.itemsBoundingRect()
            if rect_itens.isNull():
                rect_itens = QRectF(0, 0, 800, 600)
            self.visualizador.fitInView(rect_itens, Qt.AspectRatioMode.KeepAspectRatio)
        else:
            self.visualizador.setTransform(old_transform)
            self.visualizador.horizontalScrollBar().setValue(old_h_scroll)
            self.visualizador.verticalScrollBar().setValue(old_v_scroll)

        # Sincroniza a seleção na lista se os índices foram passados
        if getattr(self, "mapa_idx", -1) is not None and getattr(self, "mapa_idx", -1) >= 0:
            s_idx = getattr(self, "s_idx", -1)
            e_idx = getattr(self, "e_idx", -1)
            tipo = getattr(self, "tipo", None)

            cur_item = self.list_widget.currentItem()
            ja_selecionado = False
            if cur_item:
                c_data = cur_item.data(Qt.ItemDataRole.UserRole)
                if c_data:
                    if (
                        tipo == "mapa_geral"
                        and len(c_data) == 3
                        and c_data[0] == "mapa_geral"
                        and c_data[2] == self.mapa_idx
                    ):
                        ja_selecionado = True
                    elif (
                        tipo == "setor"
                        and len(c_data) == 3
                        and c_data[0] == "setor"
                        and c_data[1] == self.sg_idx
                        and c_data[2] == self.mapa_idx
                    ):
                        ja_selecionado = True
                    elif (
                        tipo == "grupo"
                        and len(c_data) == 3
                        and c_data[0] == "grupo"
                        and c_data[1] == self.sg_idx
                        and c_data[2] == self.mapa_idx
                    ):
                        ja_selecionado = True
                    elif (
                        tipo == "subsetor"
                        and len(c_data) == 4
                        and c_data[0] == "subsetor"
                        and c_data[1] == self.sg_idx
                        and c_data[2] == s_idx
                        and c_data[3] == self.mapa_idx
                    ):
                        ja_selecionado = True
                    elif (
                        tipo == "escalada_setor"
                        and len(c_data) == 4
                        and c_data[0] == "escalada_setor"
                        and c_data[1] == self.sg_idx
                        and c_data[2] == e_idx
                        and c_data[3] == self.mapa_idx
                    ):
                        ja_selecionado = True
                    elif (
                        tipo == "escalada_subsetor"
                        and len(c_data) == 5
                        and c_data[0] == "escalada_subsetor"
                        and c_data[1] == self.sg_idx
                        and c_data[2] == s_idx
                        and c_data[3] == e_idx
                        and c_data[4] == self.mapa_idx
                    ):
                        ja_selecionado = True

            if ja_selecionado and cur_item:
                self.list_widget.scrollToItem(cur_item)
            else:
                self.list_widget.blockSignals(True)
                self.selecionar_mapa_por_indices(
                    self.sg_idx,
                    self.mapa_idx,
                    s_idx=s_idx if s_idx is not None else -1,
                    e_idx=e_idx if e_idx is not None else -1,
                    tipo=tipo,
                )
                self.list_widget.blockSignals(False)

    def _adicionar_item_cena(self, poi: Any, index: int, cena: Any) -> None:
        def cb_deletar(item: Any) -> None:
            self.deletar_item_poi(item)

        def cb_converter(item: Any) -> None:
            self.converter_item_para_circulo(item)

        def cb_converter_retangulo(item: Any) -> None:
            self.converter_item_para_retangulo(item)

        item_visual = criar_item_visual_poi(
            poi,
            cb_deletar=cb_deletar,
            cb_converter=cb_converter,
            cb_converter_retangulo=cb_converter_retangulo,
        )

        if item_visual:
            item_visual.set_clique_handler(self.tratar_clique_poi)
            cena.addItem(item_visual)
            self.itens_poi[index] = item_visual
            if self.dados_atuais:
                self.dados_atuais["itens_bb"].append(item_visual)

    def substituir_imagem_mapa(self) -> None:
        """Abre o wizard unificado para substituir a imagem de fundo do mapa atual com pré-processamento WebP."""
        if not self._mapa_ativo_valido():
            return
        caminho_rel = getattr(self.msg_mapa_proxy, "caminho_imagem_mapa", "")
        if not caminho_rel:
            return

        from pathlib import Path

        from editor.views.dialogos.dialogo_adicionar_mapa import DialogoAdicionarMapa

        nome_mapa = Path(caminho_rel).name
        largura_antiga = int(getattr(self.msg_mapa_proxy, "largura_mapa", 0) or 0)
        altura_antiga = int(getattr(self.msg_mapa_proxy, "altura_mapa", 0) or 0)
        qtd_pois = len(getattr(self.msg_mapa_proxy, "pontos_de_interesse", []))
        db_dir = (
            getattr(self.croqui_model, "_caminho_db_atual", None) if self.croqui_model else None
        ) or (getattr(self.mapas_controller, "caminho_db", None) if self.mapas_controller else None)

        dialog = DialogoAdicionarMapa(
            nome_sugerido=nome_mapa,
            db_dir=db_dir,
            model=self.croqui_model,
            parent=self,
            modo_substituicao_mapa=True,
            largura_mapa_antiga=largura_antiga,
            altura_mapa_antiga=altura_antiga,
            qtd_pois_mapa=qtd_pois,
        )
        if _invocar_dialogo(self, dialog) != DialogoAdicionarMapa.DialogCode.Accepted:
            return

        caminho_novo = dialog.obter_caminho_final_relativo()
        bytes_webp = dialog.obter_bytes_imagem_processada()
        w_novo, h_novo = dialog.obter_dimensoes_imagem() or (largura_antiga, altura_antiga)
        reescalar = dialog.deve_reescalar_pois()

        contexto_mapa = f"page:mapas/file:{Path(caminho_novo).name}"
        if self.croqui_controller:
            self.croqui_controller.set_contexto(contexto_mapa)
            self.croqui_controller.substituir_imagem_mapa(
                msg_mapa=self.msg_mapa_proxy,
                caminho_relativo_novo=caminho_novo,
                bytes_novo=bytes_webp,
                largura_nova=w_novo,
                altura_nova=h_novo,
                reescalar_pois=reescalar,
                largura_referencia_pois=largura_antiga,
                altura_referencia_pois=altura_antiga,
                context_path=contexto_mapa,
            )
        elif self.mapas_controller:
            self.mapas_controller.set_contexto(contexto_mapa)
            self.mapas_controller.substituir_imagem_mapa(
                msg_mapa_proxy=self.msg_mapa_proxy,
                caminho_relativo_novo=caminho_novo,
                bytes_novo=bytes_webp,
                largura_nova=w_novo,
                altura_nova=h_novo,
                reescalar_pois=reescalar,
                largura_referencia_pois=largura_antiga,
                altura_referencia_pois=altura_antiga,
                context_path=contexto_mapa,
            )

        self.carregar_mapa(self.msg_mapa_proxy, reset_zoom=False)

    def abrir_no_editor_imagens(self) -> None:
        """Abre e foca a imagem do mapa atual no Editor de Imagens."""
        if not self.msg_mapa_proxy:
            return
        caminho_rel = getattr(self.msg_mapa_proxy, "caminho_imagem_mapa", "")
        if not caminho_rel:
            return

        from pathlib import Path

        nome_arquivo = Path(caminho_rel).name
        contexto_uri = f"page:imagens/file:{nome_arquivo}"

        if self.croqui_controller:
            self.croqui_controller.set_contexto(contexto_uri)
        if self.croqui_model and hasattr(self.croqui_model, "notificar_foco_requisitado"):
            self.croqui_model.notificar_foco_requisitado(contexto_uri)
        elif self.croqui_model and hasattr(self.croqui_model, "foco_requisitado"):
            self.croqui_model.foco_requisitado.emit(contexto_uri)

    def _on_imagem_alterada(self, caminho_relativo: str) -> None:
        """Recarrega a cena do mapa quando a imagem correspondente for alterada em outra área."""
        if self.msg_mapa_proxy and hasattr(self.msg_mapa_proxy, "caminho_imagem_mapa"):
            from pathlib import Path

            caminho_atual = str(self.msg_mapa_proxy.caminho_imagem_mapa).replace("\\", "/")
            caminho_alt = str(caminho_relativo).replace("\\", "/")
            if caminho_atual == caminho_alt or Path(caminho_atual).name == Path(caminho_alt).name:
                self.carregar_mapa(self.msg_mapa_proxy, reset_zoom=False)

    def _vincular_poi_a_referencia_ativa_se_houver(self, uid_poi: str) -> None:
        if not uid_poi or not self.mapas_controller or not self.msg_mapa_proxy:
            return
        from editor.models.readonly_proxy import _copia_segura

        if (
            getattr(self, "modo_linkagem", False)
            and getattr(self, "linkagem_ref", None) is not None
            and getattr(self, "linkagem_ref_idx", -1) >= 0
        ):
            idx_ref = self.linkagem_ref_idx
            if 0 <= idx_ref < len(self.msg_mapa_proxy.referencias):
                ref_atual = self.msg_mapa_proxy.referencias[idx_ref]
                if uid_poi not in ref_atual.pontos_uids:
                    ref_antiga = copy.deepcopy(_copia_segura(ref_atual))
                    ref_nova = copy.deepcopy(_copia_segura(ref_atual))
                    ref_nova.pontos_uids.append(uid_poi)
                    self.mapas_controller.alterar_referencia(
                        self.msg_mapa_proxy, idx_ref, ref_antiga, ref_nova
                    )
                    self.linkagem_ref = ref_nova
                    self.referencia_linkagem_ativa = ref_nova
                    self._aplicar_highlight_linkagem()
            return

        if getattr(self, "referencia_selecionada", None) is not None:
            idx_ref = getattr(self, "idx_referencia_selecionada", -1)
            if not (0 <= idx_ref < len(self.msg_mapa_proxy.referencias)):
                alvo = getattr(self.referencia_selecionada, "alvo_uid", "")
                for i, r in enumerate(self.msg_mapa_proxy.referencias):
                    if r == self.referencia_selecionada or (
                        alvo and getattr(r, "alvo_uid", "") == alvo
                    ):
                        idx_ref = i
                        break
            if 0 <= idx_ref < len(self.msg_mapa_proxy.referencias):
                ref_atual = self.msg_mapa_proxy.referencias[idx_ref]
                if uid_poi not in ref_atual.pontos_uids:
                    ref_antiga = copy.deepcopy(_copia_segura(ref_atual))
                    ref_nova = copy.deepcopy(_copia_segura(ref_atual))
                    ref_nova.pontos_uids.append(uid_poi)
                    self.mapas_controller.alterar_referencia(
                        self.msg_mapa_proxy, idx_ref, ref_antiga, ref_nova
                    )
                    self.referencia_selecionada = self.msg_mapa_proxy.referencias[idx_ref]
                    self.destacar_pois_temporariamente(self.referencia_selecionada)

    def adicionar_poi(self, tipo: str, pos_cena: QPointF | None = None) -> None:
        if not self.dados_atuais or not self.mapas_controller or not self._mapa_ativo_valido():
            return

        if tipo == "poligono":
            self.iniciar_modo_desenho(self.dados_atuais)
            return
        elif tipo == "linha":
            self.ao_clicar_nova_rota(ponto_inicial=pos_cena)
            return

        cor_mem = str(self._ultimo_estilo_poi.get("cor", "") or "")
        tam_fonte_mem = int(self._ultimo_estilo_poi.get("tamanho_fonte", 0) or 0)
        preenchido_mem = bool(self._ultimo_estilo_poi.get("preenchido", False))
        dialogo = DialogoEdicaoPOI(
            "",
            "",
            cor_atual=cor_mem,
            tamanho_fonte_atual=tam_fonte_mem,
            preenchido_atual=preenchido_mem,
        )
        if _invocar_dialogo(self, dialogo) == QDialog.DialogCode.Accepted:
            vals = dialogo.obter_valores()
            novo_id = vals[0]
            novo_label = vals[1]
            nova_cor = vals[2] if len(vals) > 2 else ""
            novo_texto_visivel = vals[3] if len(vals) > 3 else ""

            if pos_cena is not None:
                cx, cy = pos_cena.x(), pos_cena.y()
            else:
                rect_visao = self.visualizador.mapToScene(
                    self.visualizador.viewport().rect()
                ).boundingRect()
                cx, cy = rect_visao.center().x(), rect_visao.center().y()

            from aresta_api.proto.generated import croqui_pb2
            from scripts.gerenciar_uids_lib import gerar_uid, validar_uid

            eh_uid_valido = bool(novo_id and validar_uid(novo_id))
            uid_poi = novo_id if eh_uid_valido else gerar_uid()
            rotulo_poi = novo_label if novo_label else ("" if eh_uid_valido else novo_id)
            novo_poi = croqui_pb2.Mapa.PontoDeInteresse(
                uid=uid_poi, rotulo=rotulo_poi, cor=nova_cor
            )
            if novo_texto_visivel:
                novo_poi.texto_visivel = novo_texto_visivel
            novo_tam_fonte = dialogo.obter_tamanho_fonte()
            if novo_tam_fonte > 0:
                novo_poi.tamanho_fonte = novo_tam_fonte
            novo_preenchido = dialogo.obter_preenchido()
            if novo_preenchido:
                novo_poi.preenchido = True

            self._ultimo_estilo_poi["cor"] = nova_cor
            self._ultimo_estilo_poi["tamanho_fonte"] = novo_tam_fonte
            self._ultimo_estilo_poi["preenchido"] = novo_preenchido

            if tipo == "circulo":
                raio_padrao = int(self._ultimo_estilo_poi.get("raio", 40) or 40)
                novo_poi.circulo.x = int(round(cx))
                novo_poi.circulo.y = int(round(cy))
                novo_poi.circulo.raio = raio_padrao
            elif tipo == "retangulo":
                comp_padrao = int(self._ultimo_estilo_poi.get("comprimento", 80) or 80)
                larg_padrao = int(self._ultimo_estilo_poi.get("largura", 80) or 80)
                novo_poi.retangulo.x = int(round(cx - comp_padrao / 2))
                novo_poi.retangulo.y = int(round(cy - larg_padrao / 2))
                novo_poi.retangulo.comprimento = comp_padrao
                novo_poi.retangulo.largura = larg_padrao

            self.mapas_controller.iniciar_grupo_undo("Adicionar Ponto de Interesse")
            try:
                self.mapas_controller.adicionar_poi(self.msg_mapa_proxy, novo_poi)
                self._vincular_poi_a_referencia_ativa_se_houver(uid_poi)
            finally:
                self.mapas_controller.finalizar_grupo_undo()

    def adicionar_ponto_opaco_em(self, pos_cena: QPointF) -> None:
        if not self.dados_atuais or not self.mapas_controller or not self._mapa_ativo_valido():
            return
        from aresta_api.proto.generated import croqui_pb2
        from scripts.gerenciar_uids_lib import gerar_uid

        uid_poi = gerar_uid()
        cor_opaco = str(self._ultimo_estilo_poi.get("cor", "") or "#000000")
        raio_opaco = int(self._ultimo_estilo_poi.get("raio_ponto_opaco", 8) or 8)
        novo_poi = croqui_pb2.Mapa.PontoDeInteresse(
            uid=uid_poi,
            cor=cor_opaco,
            preenchido=True,
        )
        novo_poi.circulo.x = int(round(pos_cena.x()))
        novo_poi.circulo.y = int(round(pos_cena.y()))
        novo_poi.circulo.raio = raio_opaco

        self.mapas_controller.iniciar_grupo_undo("Adicionar Ponto Opaco")
        try:
            self.mapas_controller.adicionar_poi(self.msg_mapa_proxy, novo_poi)
            self._vincular_poi_a_referencia_ativa_se_houver(uid_poi)
        finally:
            self.mapas_controller.finalizar_grupo_undo()

    def duplicar_item_poi(self, item: Any) -> None:
        if not self.mapas_controller or not self._mapa_ativo_valido():
            return
        from google.protobuf.json_format import ParseDict

        from aresta_api.proto.generated import croqui_pb2
        from scripts.gerenciar_uids_lib import gerar_uid

        d = copy.deepcopy(item.obter_dict_atualizado())
        novo_uid = gerar_uid()
        d["uid"] = novo_uid
        d.pop("id", None)

        offset = 15
        if "circulo" in d and isinstance(d["circulo"], dict):
            d["circulo"]["x"] = int(d["circulo"].get("x", 0)) + offset
            d["circulo"]["y"] = int(d["circulo"].get("y", 0)) + offset
        elif "retangulo" in d and isinstance(d["retangulo"], dict):
            d["retangulo"]["x"] = int(d["retangulo"].get("x", 0)) + offset
            d["retangulo"]["y"] = int(d["retangulo"].get("y", 0)) + offset
        elif "quadrado" in d and isinstance(d["quadrado"], dict):
            d["quadrado"]["x"] = int(d["quadrado"].get("x", 0)) + offset
            d["quadrado"]["y"] = int(d["quadrado"].get("y", 0)) + offset
        elif "poligono" in d and isinstance(d["poligono"], dict):
            coords = d["poligono"].get("coordenadas", [])
            d["poligono"]["coordenadas"] = [int(c) + offset for c in coords]
        elif "linha" in d and isinstance(d["linha"], dict):
            nos = d["linha"].get("conteudo", {}).get("nos", [])
            for n in nos:
                n["x"] = int(n.get("x", 0)) + offset
                n["y"] = int(n.get("y", 0)) + offset

        novo_poi = croqui_pb2.Mapa.PontoDeInteresse()
        ParseDict(d, novo_poi)

        self.mapas_controller.iniciar_grupo_undo("Duplicar Ponto de Interesse")
        try:
            self.mapas_controller.adicionar_poi(self.msg_mapa_proxy, novo_poi)
            self._vincular_poi_a_referencia_ativa_se_houver(novo_uid)
        finally:
            self.mapas_controller.finalizar_grupo_undo()

    def deletar_item_poi(self, item: Any) -> None:
        if not self.mapas_controller or not self._mapa_ativo_valido():
            return

        idx_poi = -1
        for idx, gui_item in self.itens_poi.items():
            if gui_item == item:
                idx_poi = idx
                break

        if idx_poi != -1:
            self.mapas_controller.deletar_poi(self.msg_mapa_proxy, idx_poi)

    def converter_item_para_circulo(self, item: Any) -> None:
        if not self.mapas_controller or not self._mapa_ativo_valido():
            return
        idx_poi = -1
        for idx, gui_item in self.itens_poi.items():
            if gui_item == item:
                idx_poi = idx
                break
        if idx_poi != -1:
            self.mapas_controller.converter_boxes_para_circulos(self.msg_mapa_proxy, [idx_poi])

    def converter_item_para_retangulo(self, item: Any) -> None:
        if not self.mapas_controller or not self._mapa_ativo_valido():
            return
        idx_poi = -1
        for idx, gui_item in self.itens_poi.items():
            if gui_item == item:
                idx_poi = idx
                break
        if idx_poi != -1:
            self.mapas_controller.converter_circulos_para_boxes(self.msg_mapa_proxy, [idx_poi])

    def marcar_modificado(self) -> None:
        if not self.esta_modificado:
            self.esta_modificado = True
            self.alterado.emit(True)

    def iniciar_modo_desenho(self, dados: Any) -> None:
        if not self._mapa_ativo_valido():
            return
        self.cancelar_modos_interativos()
        self.modo_desenho = True
        self.pontos_desenho = []
        self.dados_atuais = dados
        self.label_modo.setText(
            "MODO DESENHO - Clique para pontos, feche no primeiro. Dir: desfazer."
        )
        self.label_modo.setStyleSheet(
            "color: white; background-color: #dc3545; font-weight: bold; padding: 8px; border-radius: 4px;"
        )
        self.label_modo.setVisible(True)
        # self.visualizador.setDragMode(QGraphicsView.DragMode.NoDrag) # Substituído por controle customizado
        self.visualizador.setCursor(Qt.CursorShape.CrossCursor)
        self.item_desenho_temp = QGraphicsPathItem()
        self.item_desenho_temp.setPen(QPen(QColor(255, 100, 100), 2))
        self.item_desenho_temp.setBrush(QBrush(QColor(255, 100, 100, 50)))
        dados["cena"].addItem(self.item_desenho_temp)
        self.alcas_desenho_temp = []

    def adicionar_ponto_desenho(self, pos: QPointF) -> None:
        if not self.modo_desenho:
            return
        cena_atual = self.dados_atuais.get("cena") if self.dados_atuais else None
        if not cena_atual:
            self.cancelar_modo_desenho()
            return

        # Verifica integridade do item temporário em C++
        valido = self.item_desenho_temp is not None
        if (
            valido
            and self.item_desenho_temp is not None
            and shiboken6 is not None
            and hasattr(shiboken6, "isValid")
        ):
            valido = bool(shiboken6.isValid(self.item_desenho_temp))
        if (
            valido
            and self.item_desenho_temp is not None
            and hasattr(self.item_desenho_temp, "scene")
        ):
            valido = self.item_desenho_temp.scene() == cena_atual

        if not valido:
            self.item_desenho_temp = QGraphicsPathItem()
            self.item_desenho_temp.setPen(QPen(QColor(255, 100, 100), 2))
            self.item_desenho_temp.setBrush(QBrush(QColor(255, 100, 100, 50)))
            cena_atual.addItem(self.item_desenho_temp)

        if self.pontos_desenho:
            p_inicio = self.pontos_desenho[0]
            dist = math.sqrt((pos.x() - p_inicio.x()) ** 2 + (pos.y() - p_inicio.y()) ** 2)
            if dist < 15 and len(self.pontos_desenho) >= 3:
                self.finalizar_modo_desenho()
                return

        self.pontos_desenho.append(pos)
        path = QPainterPath()
        path.moveTo(self.pontos_desenho[0])
        for p in self.pontos_desenho[1:]:
            path.lineTo(p)
        if self.item_desenho_temp is not None:
            self.item_desenho_temp.setPath(path)

        alca = QGraphicsEllipseItem(-4, -4, 8, 8)
        alca.setPos(pos)
        alca.setPen(QPen(QColor(255, 100, 100)))
        alca.setBrush(QBrush(QColor(255, 255, 255)))
        alca.setZValue(1000)
        cena_atual.addItem(alca)
        self.alcas_desenho_temp.append(alca)

    def desfazer_ponto_desenho(self) -> None:
        if self.pontos_desenho:
            self.pontos_desenho.pop()
            if self.alcas_desenho_temp:
                alca = self.alcas_desenho_temp.pop()
                self._remover_item_seguro(alca)
            if not self.pontos_desenho:
                self.cancelar_modo_desenho()
            else:
                path = QPainterPath()
                path.moveTo(self.pontos_desenho[0])
                for p in self.pontos_desenho[1:]:
                    path.lineTo(p)
                if self.item_desenho_temp is not None:
                    valido = True
                    if shiboken6 is not None and hasattr(shiboken6, "isValid"):
                        valido = shiboken6.isValid(self.item_desenho_temp)
                    if valido:
                        self.item_desenho_temp.setPath(path)

    def finalizar_modo_desenho(self) -> None:
        if not self._mapa_ativo_valido():
            self.cancelar_modo_desenho()
            return
        if len(self.pontos_desenho) < 3:
            self.cancelar_modo_desenho()
            return

        cor_mem = str(self._ultimo_estilo_poi.get("cor", "") or "")
        tam_fonte_mem = int(self._ultimo_estilo_poi.get("tamanho_fonte", 0) or 0)
        preenchido_mem = bool(self._ultimo_estilo_poi.get("preenchido", False))
        dialogo = DialogoEdicaoPOI(
            "",
            "",
            cor_atual=cor_mem,
            tamanho_fonte_atual=tam_fonte_mem,
            preenchido_atual=preenchido_mem,
        )
        if _invocar_dialogo(self, dialogo) == QDialog.DialogCode.Accepted:
            vals = dialogo.obter_valores()
            novo_id = vals[0]
            novo_label = vals[1]
            nova_cor = vals[2] if len(vals) > 2 else ""
            novo_texto_visivel = vals[3] if len(vals) > 3 else ""
            from aresta_api.proto.generated import croqui_pb2
            from scripts.gerenciar_uids_lib import gerar_uid, validar_uid

            eh_uid_valido = bool(novo_id and validar_uid(novo_id))
            uid_poi = novo_id if eh_uid_valido else gerar_uid()
            rotulo_poi = novo_label if novo_label else ("" if eh_uid_valido else novo_id)
            novo_poi = croqui_pb2.Mapa.PontoDeInteresse(uid=uid_poi, rotulo=rotulo_poi)
            if nova_cor:
                novo_poi.cor = nova_cor
            if novo_texto_visivel:
                novo_poi.texto_visivel = novo_texto_visivel
            novo_tam_fonte = dialogo.obter_tamanho_fonte()
            if novo_tam_fonte > 0:
                novo_poi.tamanho_fonte = novo_tam_fonte
            novo_preenchido = dialogo.obter_preenchido()
            if novo_preenchido:
                novo_poi.preenchido = True

            self._ultimo_estilo_poi["cor"] = nova_cor
            self._ultimo_estilo_poi["tamanho_fonte"] = novo_tam_fonte
            self._ultimo_estilo_poi["preenchido"] = novo_preenchido

            for p in self.pontos_desenho:
                novo_poi.poligono.coordenadas.append(int(p.x()))
                novo_poi.poligono.coordenadas.append(int(p.y()))

            if self.mapas_controller:
                self.mapas_controller.iniciar_grupo_undo("Adicionar Polígono")
                try:
                    self.mapas_controller.adicionar_poi(self.msg_mapa_proxy, novo_poi)
                    self._vincular_poi_a_referencia_ativa_se_houver(uid_poi)
                finally:
                    self.mapas_controller.finalizar_grupo_undo()

        self.cancelar_modo_desenho()

    def cancelar_modo_desenho(self) -> None:
        self.modo_desenho = False
        self.label_modo.setVisible(False)
        # self.visualizador.setDragMode(QGraphicsView.DragMode.ScrollHandDrag) # Substituído por controle customizado
        self.visualizador.unsetCursor()
        if self.item_desenho_temp:
            self._remover_item_seguro(self.item_desenho_temp)
            self.item_desenho_temp = None
        for alca in self.alcas_desenho_temp:
            self._remover_item_seguro(alca)
        self.alcas_desenho_temp = []
        self.pontos_desenho = []

    def ao_clicar_nova_rota(
        self, checked: bool = False, ponto_inicial: QPointF | None = None
    ) -> None:
        """Abre o diálogo de busca/criação de rota e inicia o traçado interativo no mapa."""
        if not self._mapa_ativo_valido():
            return
        setor = self._obter_setor_atual()
        model = self.croqui_model or (
            getattr(self.mapas_controller, "model", None) if self.mapas_controller else None
        )
        from editor.views.dialogos.dialogo_nova_rota_mapa import DialogoNovaRotaMapa

        dialogo = DialogoNovaRotaMapa(
            setor=setor, mapa=self.msg_mapa_proxy, model=model, parent=self
        )
        if _invocar_dialogo(self, dialogo) == QDialog.DialogCode.Accepted:
            dados = dialogo.obter_dados_rota()
            if dados and dados.get("nome"):
                if ponto_inicial is not None:
                    self.iniciar_modo_nova_rota(dados, ponto_inicial=ponto_inicial)
                else:
                    self.iniciar_modo_nova_rota(dados)

    def _obter_setor_atual(self) -> Any | None:
        """Retorna o setor pai (conteúdo com escaladas e mapas) do mapa atualmente selecionado."""
        model = self.croqui_model or (
            getattr(self.mapas_controller, "model", None) if self.mapas_controller else None
        )
        if not model or not hasattr(model, "obter_croqui_readonly"):
            return None
        croqui_msg = model.obter_croqui_readonly()
        if (
            not croqui_msg
            or not hasattr(croqui_msg, "setores_ou_grupos")
            or not croqui_msg.setores_ou_grupos
        ):
            return None

        def extrair_conteudo_setor(obj_setor: Any) -> Any:
            if hasattr(obj_setor, "conteudo"):
                return obj_setor.conteudo
            return obj_setor

        sg_idx = self.sg_idx if (self.sg_idx is not None and self.sg_idx >= 0) else 0
        s_idx = self.s_idx if (self.s_idx is not None and self.s_idx >= 0) else -1
        tipo = "setor"
        if self.dados_atuais:
            sg_cand = self.dados_atuais.get("sg_idx")
            if sg_cand is not None and sg_cand >= 0:
                sg_idx = sg_cand
            s_cand = self.dados_atuais.get("s_idx")
            if s_cand is not None and s_cand >= 0:
                s_idx = s_cand
            tipo = self.dados_atuais.get("tipo", tipo)

        try:
            sg = croqui_msg.setores_ou_grupos[sg_idx]
            if tipo == "subsetor" and s_idx >= 0:
                return extrair_conteudo_setor(sg.grupo.conteudo.setores[s_idx])
            if hasattr(sg, "setor") and (sg.HasField("setor") if hasattr(sg, "HasField") else True):
                return extrair_conteudo_setor(sg.setor)
        except (IndexError, AttributeError):
            pass

        # Fallback de busca caso o índice não coincida
        if self.msg_mapa_proxy:
            caminho_alvo = getattr(self.msg_mapa_proxy, "caminho_imagem_mapa", None)
            for sg in croqui_msg.setores_ou_grupos:
                if hasattr(sg, "setor") and (
                    sg.HasField("setor") if hasattr(sg, "HasField") else True
                ):
                    conteudo = extrair_conteudo_setor(sg.setor)
                    for m in getattr(conteudo, "mapas", []):
                        if m == self.msg_mapa_proxy or (
                            caminho_alvo and getattr(m, "caminho_imagem_mapa", None) == caminho_alvo
                        ):
                            return conteudo
                elif hasattr(sg, "grupo") and (
                    sg.HasField("grupo") if hasattr(sg, "HasField") else True
                ):
                    grupo_cont = getattr(sg.grupo, "conteudo", sg.grupo)
                    for s in getattr(grupo_cont, "setores", []):
                        conteudo = extrair_conteudo_setor(s)
                        for m in getattr(conteudo, "mapas", []):
                            if m == self.msg_mapa_proxy or (
                                caminho_alvo
                                and getattr(m, "caminho_imagem_mapa", None) == caminho_alvo
                            ):
                                return conteudo
                    for m in getattr(grupo_cont, "mapas", []):
                        if m == self.msg_mapa_proxy or (
                            caminho_alvo and getattr(m, "caminho_imagem_mapa", None) == caminho_alvo
                        ):
                            setores_grupo = getattr(grupo_cont, "setores", [])
                            if setores_grupo:
                                return extrair_conteudo_setor(setores_grupo[0])
        return None

    def iniciar_modo_nova_rota(
        self,
        dados_rota: dict[str, Any] | None = None,
        dados_mapa: Any | None = None,
        ponto_inicial: QPointF | None = None,
    ) -> None:
        """Inicia o modo interativo de desenho do traçado para a rota informada ou linha avulsa."""
        if not self._mapa_ativo_valido():
            return
        self.cancelar_modos_interativos()
        if dados_mapa is not None:
            self.dados_atuais = dados_mapa
        self.modo_nova_rota = True
        self.dados_nova_rota_atual = dados_rota or {"sem_ligacao": True}
        self.pontos_nova_rota = []

        if self.dados_nova_rota_atual.get("sem_ligacao", False):
            self.label_modo.setText(
                "NOVA LINHA AVULSA: Clique para nós. Espaço+Arrastar ou Botão Meio: Mover mapa. Duplo-clique/Enter: Concluir. Esc/Dir: Desfazer."
            )
        else:
            nome_rota = self.dados_nova_rota_atual.get("nome", "Nova Rota")
            self.label_modo.setText(
                f"NOVA ROTA: {nome_rota} - Clique para nós. Espaço+Arrastar ou Botão Meio: Mover mapa. Duplo-clique/Enter: Concluir. Esc/Dir: Desfazer."
            )

        self.label_modo.setStyleSheet(
            "color: white; background-color: #2e7d32; font-weight: bold; padding: 8px; border-radius: 4px;"
        )
        self.label_modo.setVisible(True)
        self.visualizador.setCursor(Qt.CursorShape.CrossCursor)

        self.item_desenho_nova_rota_temp = QGraphicsPathItem()
        pen = QPen(QColor(46, 125, 50), 3, Qt.PenStyle.CustomDashLine)
        pen.setDashPattern([6, 3])
        self.item_desenho_nova_rota_temp.setPen(pen)
        self.item_desenho_nova_rota_temp.setBrush(QBrush(Qt.GlobalColor.transparent))
        if self.dados_atuais and "cena" in self.dados_atuais:
            self.dados_atuais["cena"].addItem(self.item_desenho_nova_rota_temp)
        self.alcas_desenho_nova_rota_temp = []

        if ponto_inicial is not None:
            self.adicionar_ponto_nova_rota(ponto_inicial)

    def atualizar_mira_snap(self, pos: QPointF) -> QPointF:
        """Atualiza o indicador visual da mira magnética de snap e retorna a coordenada ajustada."""
        if not self.modo_nova_rota or not self.dados_atuais or "cena" not in self.dados_atuais:
            return pos

        cena = self.dados_atuais["cena"]
        if self.item_mira_snap is not None:
            valido = True
            if shiboken6 is not None and hasattr(shiboken6, "isValid"):
                valido = shiboken6.isValid(self.item_mira_snap)
            if valido and hasattr(self.item_mira_snap, "scene"):
                valido = self.item_mira_snap.scene() == cena
            if not valido:
                self.item_mira_snap = None

        from editor.core.topologia_trajeto import Ponto2D, TipoSnap, calcular_snap

        linhas_existentes = []
        if self.msg_mapa_proxy and hasattr(self.msg_mapa_proxy, "pontos_de_interesse"):
            linhas_existentes = [
                p for p in self.msg_mapa_proxy.pontos_de_interesse if p.HasField("linha")
            ]

        res_snap = calcular_snap(Ponto2D(pos.x(), pos.y()), linhas_existentes, raio_snap=15.0)
        self.ultimo_resultado_snap = res_snap

        if res_snap.tipo != TipoSnap.LIVRE:
            coord = QPointF(res_snap.coordenada.x, res_snap.coordenada.y)
            cor_mira = QColor(255, 109, 0) if res_snap.tipo == TipoSnap.NO else QColor(0, 229, 255)
            if self.item_mira_snap is None:
                self.item_mira_snap = QGraphicsEllipseItem(-8, -8, 16, 16)
                self.item_mira_snap.setPen(QPen(cor_mira, 2, Qt.PenStyle.DashLine))
                self.item_mira_snap.setBrush(
                    QBrush(QColor(cor_mira.red(), cor_mira.green(), cor_mira.blue(), 60))
                )
                self.item_mira_snap.setZValue(2000)
                cena.addItem(self.item_mira_snap)
            else:
                self.item_mira_snap.setPen(QPen(cor_mira, 2, Qt.PenStyle.DashLine))
                self.item_mira_snap.setBrush(
                    QBrush(QColor(cor_mira.red(), cor_mira.green(), cor_mira.blue(), 60))
                )
            self.item_mira_snap.setPos(coord)
            self.item_mira_snap.setVisible(True)
            return coord
        else:
            if self.item_mira_snap is not None:
                self.item_mira_snap.setVisible(False)
            return pos

    def ocultar_mira_snap(self) -> None:
        """Oculta o anel visual do indicador magnético de snap caso esteja visível."""
        if self.item_mira_snap is not None:
            valido = True
            if shiboken6 is not None and hasattr(shiboken6, "isValid"):
                valido = shiboken6.isValid(self.item_mira_snap)
            if valido:
                self.item_mira_snap.setVisible(False)
            else:
                self.item_mira_snap = None

    def aplicar_snap_poi_discreto(
        self,
        pos_cena: QPointF,
        *,
        uid_ignorar: str = "",
        alt_pressionado: bool = False,
        raio_snap: float = 15.0,
    ) -> QPointF:
        """
        Aplica snap magnético (usando `topologia_2d`) ao arrastar POIs discretos
        (`circulo`, `quadrado`, `retangulo`, vértices de `poligono`) contra outros POIs
        e nós/segmentos de `LinhaTrajeto`, suspendendo a atração quando `Alt` está ativo.
        """
        if not self.dados_atuais or "cena" not in self.dados_atuais:
            return pos_cena
        from PySide6.QtGui import QGuiApplication

        modificadores_globais = QGuiApplication.keyboardModifiers()
        suspender = alt_pressionado or bool(modificadores_globais & Qt.KeyboardModifier.AltModifier)
        if suspender:
            self.ocultar_mira_snap()
            return pos_cena

        from editor.core.spline_catmull_rom import Ponto2D
        from editor.core.topologia_2d import (
            TipoSnap2D,
            calcular_snap_2d,
            extrair_alvos_snap_mapa_pois,
        )

        pois_mapa = (
            list(self.msg_mapa_proxy.pontos_de_interesse)
            if self.msg_mapa_proxy and hasattr(self.msg_mapa_proxy, "pontos_de_interesse")
            else []
        )
        alvos = extrair_alvos_snap_mapa_pois(pois_mapa, ignorar_uid=uid_ignorar)
        res = calcular_snap_2d(
            Ponto2D(pos_cena.x(), pos_cena.y()),
            alvos,
            raio_snap=raio_snap,
            snap_ativo=True,
        )
        cena = self.dados_atuais["cena"]
        if res.tipo != TipoSnap2D.LIVRE:
            coord = QPointF(res.coordenada.x, res.coordenada.y)
            cor_mira = (
                QColor(255, 109, 0) if res.tipo == TipoSnap2D.VERTICE else QColor(0, 229, 255)
            )
            if self.item_mira_snap is None or (
                shiboken6 is not None
                and hasattr(shiboken6, "isValid")
                and not shiboken6.isValid(self.item_mira_snap)
            ):
                self.item_mira_snap = QGraphicsEllipseItem(-8, -8, 16, 16)
                self.item_mira_snap.setZValue(2000)
                cena.addItem(self.item_mira_snap)
            elif self.item_mira_snap.scene() != cena:
                cena.addItem(self.item_mira_snap)
            self.item_mira_snap.setPen(QPen(cor_mira, 2, Qt.PenStyle.DashLine))
            self.item_mira_snap.setBrush(
                QBrush(QColor(cor_mira.red(), cor_mira.green(), cor_mira.blue(), 60))
            )
            self.item_mira_snap.setPos(coord)
            self.item_mira_snap.setVisible(True)
            return coord

        self.ocultar_mira_snap()
        return pos_cena

    def atualizar_ghost_preview_confluencia(self, opcao: Any | None) -> None:
        """Renderiza ou atualiza a spline translúcida do Ghost Preview para a opção de confluência em foco."""
        if (
            opcao is None
            or not getattr(opcao, "coordenadas_remanescentes", None)
            or not self.dados_atuais
            or "cena" not in self.dados_atuais
        ):
            self.limpar_ghost_preview_confluencia()
            return

        cena = self.dados_atuais["cena"]
        if not self._item_grafico_valido(self.item_ghost_preview_temp, cena_esperada=cena):
            self.item_ghost_preview_temp = QGraphicsPathItem()
            pen_ghost = QPen(
                QColor(0, 230, 118, 190),
                7,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
            self.item_ghost_preview_temp.setPen(pen_ghost)
            self.item_ghost_preview_temp.setBrush(QBrush(Qt.GlobalColor.transparent))
            self.item_ghost_preview_temp.setZValue(1950)
            cena.addItem(self.item_ghost_preview_temp)

        pts_dicts = [{"x": p.x, "y": p.y} for p in opcao.coordenadas_remanescentes]
        from editor.core.spline_catmull_rom import converter_pontos_para_bezier

        segmentos = converter_pontos_para_bezier(pts_dicts)
        path = QPainterPath()
        if segmentos:
            path.moveTo(segmentos[0].p0.x, segmentos[0].p0.y)
            for seg in segmentos:
                path.cubicTo(seg.c1.x, seg.c1.y, seg.c2.x, seg.c2.y, seg.p3.x, seg.p3.y)

        if self.item_ghost_preview_temp is not None:
            self.item_ghost_preview_temp.setPath(path)
            self.item_ghost_preview_temp.setVisible(True)

    def limpar_ghost_preview_confluencia(self) -> None:
        """Remove com segurança o item temporário de Ghost Preview da cena."""
        if self.item_ghost_preview_temp is not None:
            self._remover_item_seguro(self.item_ghost_preview_temp)
            self.item_ghost_preview_temp = None

    def _fechar_popover_confluencia(self) -> None:
        self._ponto_confluencia_pendente = None
        if self.popover_confluencia_ativo is not None:
            popover = self.popover_confluencia_ativo
            self.popover_confluencia_ativo = None
            popover._acao_disparada = True
            popover.close()
        self.limpar_ghost_preview_confluencia()

    def _ao_cancelar_popover_confluencia(self) -> None:
        self._ponto_confluencia_pendente = None
        self.popover_confluencia_ativo = None
        self.limpar_ghost_preview_confluencia()

    def _confirmar_apenas_adicionar_ponto_confluencia(self, pos_ajustada: QPointF) -> None:
        self._ponto_confluencia_pendente = None
        self.popover_confluencia_ativo = None
        self.limpar_ghost_preview_confluencia()
        self._adicionar_ponto_nova_rota_direto(pos_ajustada)

    def _confirmar_confluencia_nova_rota(self, snap: Any, opcao: Any | None) -> None:
        self._fechar_popover_confluencia()
        if self.mapas_controller and self.dados_nova_rota_atual:
            pts = [(float(p.x()), float(p.y())) for p in self.pontos_nova_rota]
            setor = self._obter_setor_atual()
            self.mapas_controller.confluir_rota_em_tracado(
                msg_mapa_proxy=self.msg_mapa_proxy,
                msg_setor_proxy=setor,
                dados_rota=self.dados_nova_rota_atual,
                pontos_trajeto=pts,
                snap=snap,
                opcao=opcao,
            )
        self.cancelar_modo_nova_rota()

    def _abrir_popover_confluencia(
        self, pos_ajustada: QPointF, snap: Any, opcoes: tuple[Any, ...]
    ) -> None:
        from editor.views.componentes.popover_confluencia_rota import PopoverConfluenciaRota

        self._fechar_popover_confluencia()
        self._ponto_confluencia_pendente = pos_ajustada
        popover = PopoverConfluenciaRota(opcoes, parent=self)
        self.popover_confluencia_ativo = popover
        popover.opcao_focada.connect(self.atualizar_ghost_preview_confluencia)
        popover.opcao_confirmada.connect(
            lambda op, s=snap: self._confirmar_confluencia_nova_rota(s, op)
        )
        popover.apenas_adicionar_ponto.connect(
            lambda pt=pos_ajustada: self._confirmar_apenas_adicionar_ponto_confluencia(pt)
        )
        popover.cancelado.connect(self._ao_cancelar_popover_confluencia)

        pos_view = self.visualizador.mapFromScene(pos_ajustada)
        pos_global = self.visualizador.viewport().mapToGlobal(pos_view)
        popover.exibir_em(pos_global)

    def adicionar_ponto_nova_rota(self, pos: QPointF) -> None:
        """Adiciona um ponto ao traçado da nova rota com suporte a snap magnético e confluência."""
        if not self.modo_nova_rota:
            return
        cena_atual = self.dados_atuais.get("cena") if self.dados_atuais else None
        if not cena_atual:
            self.cancelar_modo_nova_rota()
            return

        if (
            self.popover_confluencia_ativo is not None
            and self._ponto_confluencia_pendente is not None
        ):
            pt_pendente = self._ponto_confluencia_pendente
            self._fechar_popover_confluencia()
            self._adicionar_ponto_nova_rota_direto(pt_pendente)

        pos_ajustada = self.atualizar_mira_snap(pos)
        res_snap = self.ultimo_resultado_snap
        eh_rota_vinculada = not (
            self.dados_nova_rota_atual and self.dados_nova_rota_atual.get("sem_ligacao", False)
        )

        from editor.core.topologia_trajeto import (
            Ponto2D,
            TipoSnap,
            calcular_snap,
            descobrir_caminhos_confluencia,
        )

        if (
            len(self.pontos_nova_rota) >= 1
            and eh_rota_vinculada
            and res_snap is not None
            and res_snap.tipo != TipoSnap.LIVRE
            and self.msg_mapa_proxy is not None
        ):
            linhas_existentes = [
                p for p in self.msg_mapa_proxy.pontos_de_interesse if p.HasField("linha")
            ]
            linha_alvo = next(
                (l for l in linhas_existentes if str(getattr(l, "uid", "")) == res_snap.id_linha),
                None,
            )
            ultimo_pt = self.pontos_nova_rota[-1]
            ja_estava_na_linha_alvo = (
                linha_alvo is not None
                and calcular_snap(
                    Ponto2D(ultimo_pt.x(), ultimo_pt.y()), [linha_alvo], raio_snap=5.0
                ).tipo
                != TipoSnap.LIVRE
            )

            if not ja_estava_na_linha_alvo:
                setor = self._obter_setor_atual()
                nomes_por_uid: dict[str, str] = {}
                if setor is not None and hasattr(setor, "escaladas"):
                    for esc in setor.escaladas:
                        t = esc.WhichOneof("tipo")
                        if t:
                            nomes_por_uid[str(getattr(esc, "uid", ""))] = str(
                                getattr(getattr(esc, t), "nome", "")
                            )
                analise = descobrir_caminhos_confluencia(
                    snap=res_snap,
                    linhas=linhas_existentes,
                    referencias=list(self.msg_mapa_proxy.referencias),
                    nomes_por_uid=nomes_por_uid,
                )
                if analise.eh_topo_final:
                    self._confirmar_confluencia_nova_rota(res_snap, opcao=None)
                    return
                if analise.opcoes:
                    self._abrir_popover_confluencia(pos_ajustada, res_snap, analise.opcoes)
                    return

        self._adicionar_ponto_nova_rota_direto(pos_ajustada)

    def _adicionar_ponto_nova_rota_direto(self, pos_ajustada: QPointF) -> None:
        """Anexa diretamente o ponto ajustado ao traçado temporário da nova rota."""
        cena_atual = self.dados_atuais.get("cena") if self.dados_atuais else None
        if not cena_atual:
            return

        valido = self.item_desenho_nova_rota_temp is not None
        if (
            valido
            and self.item_desenho_nova_rota_temp is not None
            and shiboken6 is not None
            and hasattr(shiboken6, "isValid")
        ):
            valido = bool(shiboken6.isValid(self.item_desenho_nova_rota_temp))
        if (
            valido
            and self.item_desenho_nova_rota_temp is not None
            and hasattr(self.item_desenho_nova_rota_temp, "scene")
        ):
            valido = self.item_desenho_nova_rota_temp.scene() == cena_atual

        if not valido:
            self.item_desenho_nova_rota_temp = QGraphicsPathItem()
            pen = QPen(QColor(46, 125, 50), 3, Qt.PenStyle.CustomDashLine)
            pen.setDashPattern([6, 3])
            self.item_desenho_nova_rota_temp.setPen(pen)
            self.item_desenho_nova_rota_temp.setBrush(QBrush(Qt.GlobalColor.transparent))
            cena_atual.addItem(self.item_desenho_nova_rota_temp)

        self.pontos_nova_rota.append(pos_ajustada)

        from editor.views.componentes.motor_spline_interativa import (
            construir_caminho_spline_catmull_rom,
        )

        path = construir_caminho_spline_catmull_rom(self.pontos_nova_rota)
        if self.item_desenho_nova_rota_temp is not None:
            self.item_desenho_nova_rota_temp.setPath(path)

        alca_temp = QGraphicsEllipseItem(-5, -5, 10, 10)
        alca_temp.setPos(pos_ajustada)
        alca_temp.setPen(QPen(QColor(255, 255, 255), 2))
        alca_temp.setBrush(QBrush(QColor(46, 125, 50)))
        alca_temp.setZValue(1000)
        cena_atual.addItem(alca_temp)
        self.alcas_desenho_nova_rota_temp.append(alca_temp)

    def desfazer_ponto_nova_rota(self) -> None:
        """Remove o último nó adicionado no traçado atual."""
        if self.pontos_nova_rota:
            self.pontos_nova_rota.pop()
            if self.alcas_desenho_nova_rota_temp:
                alca_temp = self.alcas_desenho_nova_rota_temp.pop()
                self._remover_item_seguro(alca_temp)
            if not self.pontos_nova_rota:
                self.cancelar_modo_nova_rota()
            else:
                from editor.views.componentes.motor_spline_interativa import (
                    construir_caminho_spline_catmull_rom,
                )

                path = construir_caminho_spline_catmull_rom(self.pontos_nova_rota)
                if self.item_desenho_nova_rota_temp is not None:
                    valido = True
                    if shiboken6 is not None and hasattr(shiboken6, "isValid"):
                        valido = shiboken6.isValid(self.item_desenho_nova_rota_temp)
                    if valido:
                        self.item_desenho_nova_rota_temp.setPath(path)

    def finalizar_modo_nova_rota(self) -> None:
        """Conclui o traçado da nova rota ou linha avulsa e aciona o controller."""
        if not self._mapa_ativo_valido() or len(self.pontos_nova_rota) < 2:
            self.cancelar_modo_nova_rota()
            return

        # Sanitiza pontos consecutivos duplicados ou com distância menor que 1.0px (ex: gerados por duplo clique)
        pts_limpos: list[Any] = []
        for p in self.pontos_nova_rota:
            if not pts_limpos:
                pts_limpos.append(p)
            else:
                try:
                    dx = float(p.x()) - float(pts_limpos[-1].x())
                    dy = float(p.y()) - float(pts_limpos[-1].y())
                    if (dx * dx + dy * dy) >= 1.0:
                        pts_limpos.append(p)
                except (TypeError, ValueError, AttributeError):
                    pts_limpos.append(p)

        if len(pts_limpos) < 2:
            self.cancelar_modo_nova_rota()
            return

        if self.mapas_controller and self.dados_nova_rota_atual:
            pts = [(float(p.x()), float(p.y())) for p in pts_limpos]
            setor = self._obter_setor_atual()
            if not self.dados_nova_rota_atual.get("sem_ligacao", False):
                self.mapas_controller.adicionar_rota_com_tracado(
                    msg_mapa_proxy=self.msg_mapa_proxy,
                    msg_setor_proxy=setor,
                    dados_rota=self.dados_nova_rota_atual,
                    pontos_trajeto=pts,
                )
            else:
                from editor.core.topologia_trajeto import gerar_id_poi_disjunto_setor

                id_nova = (
                    gerar_id_poi_disjunto_setor(setor, "linha", mapa_ativo=self.msg_mapa_proxy)
                    if (setor or self.msg_mapa_proxy)
                    else "linha_1"
                )
                nos_dicts = [{"x": p[0], "y": p[1]} for p in pts]
                self.mapas_controller.adicionar_linha(
                    msg_mapa_proxy=self.msg_mapa_proxy, id_linha=id_nova, nos=nos_dicts
                )

        self.cancelar_modo_nova_rota()

    def separar_traco_no(self, id_linha: str, indice_no: int) -> None:
        """Divide uma linha existente em duas sublinhas no nó indicado."""
        if not self._mapa_ativo_valido() or not self.mapas_controller:
            return
        setor = self._obter_setor_atual()
        self.mapas_controller.separar_linha_em_no(
            msg_mapa_proxy=self.msg_mapa_proxy,
            msg_setor_proxy=setor,
            id_linha=id_linha,
            indice_no=indice_no,
        )

    def cancelar_modo_nova_rota(self) -> None:
        """Cancela o modo de desenho da nova rota e remove itens temporários."""
        self.modo_nova_rota = False
        self.dados_nova_rota_atual = None
        self.ultimo_resultado_snap = None
        self._fechar_popover_confluencia()
        self.label_modo.setVisible(False)
        self.visualizador.unsetCursor()
        if self.item_desenho_nova_rota_temp:
            self._remover_item_seguro(self.item_desenho_nova_rota_temp)
            self.item_desenho_nova_rota_temp = None
        if self.item_mira_snap:
            self._remover_item_seguro(self.item_mira_snap)
            self.item_mira_snap = None
        for alca in self.alcas_desenho_nova_rota_temp:
            self._remover_item_seguro(alca)
        self.alcas_desenho_nova_rota_temp = []
        self.pontos_nova_rota = []

    def mover_no_soldado(self, pos_inicial: QPointF, pos_final: QPointF) -> None:
        """Sincroniza a movimentação de nós coincidentes (soldados) entre múltiplos traçados em um macro atômico."""
        if not self.mapas_controller or not self.msg_mapa_proxy:
            return

        x_ini = int(round(pos_inicial.x()))
        y_ini = int(round(pos_inicial.y()))
        x_fim = int(round(pos_final.x()))
        y_fim = int(round(pos_final.y()))

        if x_ini == x_fim and y_ini == y_fim:
            return

        from aresta_api.proto.generated import croqui_pb2
        from editor.models.readonly_proxy import _copia_segura

        mutacoes = []
        for idx_poi, poi in enumerate(self.msg_mapa_proxy.pontos_de_interesse):
            if poi.HasField("linha"):
                tem_no = False
                for no in poi.linha.conteudo.nos:
                    if (int(round(no.x)) == x_ini and int(round(no.y)) == y_ini) or (
                        int(round(no.x)) == x_fim and int(round(no.y)) == y_fim
                    ):
                        tem_no = True
                        break
                if tem_no:
                    poi_real = _copia_segura(poi)
                    poi_antigo = croqui_pb2.Mapa.PontoDeInteresse()
                    poi_antigo.CopyFrom(poi_real)
                    for no in poi_antigo.linha.conteudo.nos:
                        if int(round(no.x)) == x_fim and int(round(no.y)) == y_fim:
                            no.x = x_ini
                            no.y = y_ini

                    poi_novo = croqui_pb2.Mapa.PontoDeInteresse()
                    poi_novo.CopyFrom(poi_real)
                    for no in poi_novo.linha.conteudo.nos:
                        if int(round(no.x)) == x_ini and int(round(no.y)) == y_ini:
                            no.x = x_fim
                            no.y = y_fim

                    mutacoes.append((idx_poi, poi_antigo, poi_novo))

        if not mutacoes:
            return

        self.mapas_controller.iniciar_grupo_undo("Mover Nós Coincidentes")
        try:
            for idx_poi, poi_antigo, poi_novo in mutacoes:
                self.mapas_controller.mover_poi(self.msg_mapa_proxy, idx_poi, poi_antigo, poi_novo)
        finally:
            self.mapas_controller.finalizar_grupo_undo()

    def alternar_modo_conversao(self) -> None:
        if not self._mapa_ativo_valido():
            return
        if self.modo_desenho:
            return
        if self.modo_conversao:
            if self.dados_atuais and self.mapas_controller:
                indices = []
                for idx_poi, gui_item in list(self.itens_poi.items()):
                    if isinstance(gui_item, ItemBoundingRetangulo):
                        indices.append(idx_poi)
                if indices:
                    self.mapas_controller.converter_boxes_para_circulos(
                        self.msg_mapa_proxy, indices
                    )
            self.parar_modo_conversao()
        else:
            self.iniciar_modo_conversao()

    def iniciar_modo_conversao(self) -> None:
        if not self._mapa_ativo_valido():
            return
        self.cancelar_modos_interativos()
        self.modo_conversao = True
        self.label_conversao.setVisible(True)
        self.btn_converter.setStyleSheet("background-color: orange; font-weight: bold;")
        # self.visualizador.setDragMode(QGraphicsView.DragMode.NoDrag) # Substituído por controle customizado
        self.visualizador.setCursor(Qt.CursorShape.CrossCursor)

    def parar_modo_conversao(self) -> None:
        self.modo_conversao = False
        self.label_conversao.setVisible(False)
        self.btn_converter.setStyleSheet("")
        # self.visualizador.setDragMode(QGraphicsView.DragMode.ScrollHandDrag) # Substituído por controle customizado
        self.visualizador.unsetCursor()
        self.origem_selecao = None
        if hasattr(self, "item_selecao_conversao") and self.item_selecao_conversao:
            self._remover_item_seguro(self.item_selecao_conversao)
            self.item_selecao_conversao = None
        if self.dados_atuais and "cena" in self.dados_atuais:
            cena = self.dados_atuais["cena"]
            if hasattr(cena, "item_selecao") and cena.item_selecao:
                self._remover_item_seguro(cena.item_selecao, cena)
                cena.item_selecao = None
                cena.selection_item = None

    def finalizar_area_conversao(self, rect: QRectF) -> None:
        if not self.dados_atuais or not self.mapas_controller or not self._mapa_ativo_valido():
            return
        a_converter = []
        for idx_poi, gui_item in list(self.itens_poi.items()):
            if isinstance(gui_item, ItemBoundingRetangulo):
                if rect.contains(gui_item.mapToScene(gui_item.rect().center())):
                    a_converter.append(idx_poi)
        if a_converter:
            self.mapas_controller.converter_boxes_para_circulos(self.msg_mapa_proxy, a_converter)
        self.parar_modo_conversao()

    # Bulk Sliders logic
    def ao_pressionar_slider_bulk(self, tipo: str) -> None:
        if not self.dados_atuais or not self._mapa_ativo_valido():
            return
        self.bulk_base_dims = {}
        from copy import deepcopy

        for idx, gui_item in self.itens_poi.items():
            if tipo == "circulo" and isinstance(gui_item, ItemBoundingCirculo):
                self.bulk_base_dims[id(gui_item)] = {
                    "r": gui_item.rect().width() / 2,
                    "estado_inicial": deepcopy(gui_item.obter_dict_atualizado()),
                    "idx": idx,
                }
            elif tipo == "quadrado" and isinstance(gui_item, ItemBoundingQuadrado):
                self.bulk_base_dims[id(gui_item)] = {
                    "lado": gui_item.rect().width(),
                    "estado_inicial": deepcopy(gui_item.obter_dict_atualizado()),
                    "idx": idx,
                }
            elif tipo == "retangulo" and isinstance(gui_item, ItemBoundingRetangulo):
                self.bulk_base_dims[id(gui_item)] = {
                    "w": gui_item.rect().width(),
                    "h": gui_item.rect().height(),
                    "estado_inicial": deepcopy(gui_item.obter_dict_atualizado()),
                    "idx": idx,
                }
            elif tipo == "nos_linha" and isinstance(gui_item, ItemTrajetoLinha):
                self.bulk_base_dims[id(gui_item)] = {
                    "raios": [alca.obter_raio() for alca in gui_item.alcas],
                    "fontes": [
                        int(alca.no_dict.get("tamanho_fonte", 0) or 0) for alca in gui_item.alcas
                    ],
                    "estado_inicial": deepcopy(gui_item.obter_dict_atualizado()),
                    "idx": idx,
                }
            elif tipo == "espessura_linha" and isinstance(gui_item, ItemTrajetoLinha):
                self.bulk_base_dims[id(gui_item)] = {
                    "espessura": int(gui_item.pt_dict.get("linha", {}).get("espessura", 3) or 3),
                    "estado_inicial": deepcopy(gui_item.obter_dict_atualizado()),
                    "idx": idx,
                }

    def ao_mover_slider_bulk(self, valor: int, tipo: str) -> None:
        if not self.bulk_base_dims:
            return
        fator = 1.0 + valor / 100.0
        if tipo == "circulo":
            self.label_circ.setText(f"{valor:+}%")
            for gui_item in self.itens_poi.values():
                if (
                    isinstance(gui_item, ItemBoundingCirculo)
                    and id(gui_item) in self.bulk_base_dims
                ):
                    base_r = self.bulk_base_dims[id(gui_item)]["r"]
                    novo_r = max(2, base_r * fator)
                    gui_item.setRect(-novo_r, -novo_r, 2 * novo_r, 2 * novo_r)
                    gui_item.atualizar_pos_texto(-novo_r, -novo_r)
        elif tipo == "quadrado":
            self.label_quad.setText(f"{valor:+}%")
            for gui_item in self.itens_poi.values():
                if (
                    isinstance(gui_item, ItemBoundingQuadrado)
                    and id(gui_item) in self.bulk_base_dims
                ):
                    base_lado = self.bulk_base_dims[id(gui_item)]["lado"]
                    novo_lado = max(4, base_lado * fator)
                    centro_cena_antigo = gui_item.mapToScene(gui_item.rect().center())
                    gui_item.setRect(0, 0, novo_lado, novo_lado)
                    gui_item.setTransformOriginPoint(gui_item.rect().center())
                    gui_item.setPos(centro_cena_antigo - gui_item.rect().center())
                    gui_item.atualizar_posicao_texto()
        elif tipo == "retangulo":
            self.label_box.setText(f"{valor:+}%")
            for gui_item in self.itens_poi.values():
                if (
                    isinstance(gui_item, ItemBoundingRetangulo)
                    and id(gui_item) in self.bulk_base_dims
                ):
                    base_w = self.bulk_base_dims[id(gui_item)]["w"]
                    base_h = self.bulk_base_dims[id(gui_item)]["h"]
                    novo_w = max(4, base_w * fator)
                    novo_h = max(4, base_h * fator)
                    centro_cena_antigo = gui_item.mapToScene(gui_item.rect().center())
                    gui_item.setRect(0, 0, novo_w, novo_h)
                    gui_item.setTransformOriginPoint(gui_item.rect().center())
                    gui_item.setPos(centro_cena_antigo - gui_item.rect().center())
                    gui_item.atualizar_posicao_texto()
        elif tipo == "nos_linha":
            self.label_nos_linha.setText(f"{valor:+}%")
            for gui_item in self.itens_poi.values():
                if isinstance(gui_item, ItemTrajetoLinha) and id(gui_item) in self.bulk_base_dims:
                    raios_base = self.bulk_base_dims[id(gui_item)]["raios"]
                    fontes_base = self.bulk_base_dims[id(gui_item)]["fontes"]
                    nos = gui_item.pt_dict.get("linha", {}).get("conteudo", {}).get("nos", [])
                    for i, alca in enumerate(gui_item.alcas):
                        if alca.obter_tipo_int() == 0:
                            continue
                        if i < len(raios_base):
                            novo_r = max(3, int(round(raios_base[i] * fator)))
                            alca.no_dict["raio"] = novo_r
                            if i < len(nos):
                                nos[i]["raio"] = novo_r
                            if i < len(fontes_base) and fontes_base[i] > 0:
                                nova_f = max(4, int(round(fontes_base[i] * fator)))
                                alca.no_dict["tamanho_fonte"] = nova_f
                                if i < len(nos):
                                    nos[i]["tamanho_fonte"] = nova_f
                            alca.atualizar_estilo()
        elif tipo == "espessura_linha":
            self.label_espessura_linha.setText(f"{valor:+}%")
            for gui_item in self.itens_poi.values():
                if isinstance(gui_item, ItemTrajetoLinha) and id(gui_item) in self.bulk_base_dims:
                    esp_base = self.bulk_base_dims[id(gui_item)]["espessura"]
                    nova_esp = max(1, int(round(esp_base * fator)))
                    gui_item.pt_dict.setdefault("linha", {})["espessura"] = nova_esp
                    gui_item.setPen(gui_item.criar_pen_padrao())
                    gui_item.update()

    def ao_soltar_slider_bulk(self, tipo: str) -> None:
        if not self._mapa_ativo_valido():
            self.bulk_base_dims = {}
            return
        if self.bulk_base_dims and self.mapas_controller:
            # Dispatch changes to controller
            from google.protobuf.json_format import ParseDict

            from aresta_api.proto.generated import croqui_pb2

            nomes_acao = {
                "circulo": "Redimensionar Círculos",
                "quadrado": "Redimensionar Quadrados",
                "retangulo": "Redimensionar Retângulos",
                "nos_linha": "Redimensionar Nós de Linha",
                "espessura_linha": "Redimensionar Espessura de Linhas",
            }
            nome_acao = nomes_acao.get(tipo, "Redimensionar Elementos")
            self.mapas_controller.iniciar_grupo_undo(nome_acao)

            # Simples iterar e aplicar modificações
            for state in self.bulk_base_dims.values():
                idx = state["idx"]
                gui_item = self.itens_poi.get(idx)
                if gui_item:
                    estado_inicial = state["estado_inicial"]
                    estado_final = gui_item.obter_dict_atualizado()

                    if estado_inicial != estado_final:
                        poi_antigo = croqui_pb2.Mapa.PontoDeInteresse()
                        ParseDict(estado_inicial, poi_antigo)
                        poi_novo = croqui_pb2.Mapa.PontoDeInteresse()
                        ParseDict(estado_final, poi_novo)
                        self.mapas_controller.mover_poi(
                            self.msg_mapa_proxy, idx, poi_antigo, poi_novo
                        )

            self.mapas_controller.finalizar_grupo_undo()

        self.bulk_base_dims = {}
        if tipo == "circulo":
            self.slider_circ.blockSignals(True)
            self.slider_circ.setValue(0)
            self.slider_circ.blockSignals(False)
            self.label_circ.setText("0%")
        elif tipo == "retangulo":
            self.slider_box.blockSignals(True)
            self.slider_box.setValue(0)
            self.slider_box.blockSignals(False)
            self.label_box.setText("0%")
        elif tipo == "quadrado":
            self.slider_quad.blockSignals(True)
            self.slider_quad.setValue(0)
            self.slider_quad.blockSignals(False)
            self.label_quad.setText("0%")
        elif tipo == "nos_linha":
            self.slider_nos_linha.blockSignals(True)
            self.slider_nos_linha.setValue(0)
            self.slider_nos_linha.blockSignals(False)
            self.label_nos_linha.setText("0%")
        elif tipo == "espessura_linha":
            self.slider_espessura_linha.blockSignals(True)
            self.slider_espessura_linha.setValue(0)
            self.slider_espessura_linha.blockSignals(False)
            self.label_espessura_linha.setText("0%")

    def _on_repeated_item_alterado(self, msg: Any, campo_nome: str, index: int) -> None:
        if self.msg_mapa_proxy == msg and campo_nome == "referencias":
            self.painel_referencias.carregar_mapa(msg)
        if self.msg_mapa_proxy == msg and campo_nome == "pontos_de_interesse":
            poi = msg.pontos_de_interesse[index]
            item_existente = self.itens_poi.get(index)
            if item_existente:
                from google.protobuf.json_format import MessageToDict

                pt_dict = MessageToDict(poi, preserving_proto_field_name=True)
                # Verifica se o tipo da Box foi convertido (ex: box -> circular)
                mesmo_tipo = False
                if poi.HasField("retangulo") and isinstance(item_existente, ItemBoundingRetangulo):
                    mesmo_tipo = True
                elif poi.HasField("quadrado") and isinstance(item_existente, ItemBoundingQuadrado):
                    mesmo_tipo = True
                elif poi.HasField("circulo") and isinstance(item_existente, ItemBoundingCirculo):
                    mesmo_tipo = True
                elif poi.HasField("poligono") and isinstance(item_existente, ItemBoundingPoligono):
                    mesmo_tipo = True
                elif poi.HasField("linha") and isinstance(item_existente, ItemTrajetoLinha):
                    mesmo_tipo = True

                if mesmo_tipo:
                    item_existente.carregar_de_dict(pt_dict)
                else:
                    cena = self.visualizador.scene()
                    if cena:
                        cena.removeItem(item_existente)
                        if self.dados_atuais and "itens_bb" in self.dados_atuais:
                            if item_existente in self.dados_atuais["itens_bb"]:
                                self.dados_atuais["itens_bb"].remove(item_existente)
                        self._adicionar_item_cena(poi, index, cena)
            if hasattr(self, "painel_referencias") and self.painel_referencias:
                self.painel_referencias.atualizar_previews()

    def _on_repeated_adicionado(self, msg: Any, campo_nome: str, index: int) -> None:
        if campo_nome == "mapas":
            self._atualizar_lista_mapas()
            return
        if self.msg_mapa_proxy == msg and campo_nome == "referencias":
            self.painel_referencias.carregar_mapa(msg)
        if self.msg_mapa_proxy == msg and campo_nome == "pontos_de_interesse":
            poi = msg.pontos_de_interesse[index]
            cena = self.visualizador.scene()
            if cena:
                nova_dict = {}
                for k, v in self.itens_poi.items():
                    if k >= index:
                        nova_dict[k + 1] = v
                    else:
                        nova_dict[k] = v
                self.itens_poi = nova_dict

                self._adicionar_item_cena(poi, index, cena)
            if hasattr(self, "painel_referencias") and self.painel_referencias:
                self.painel_referencias.atualizar_previews()

    def _on_repeated_removido(self, msg: Any, campo_nome: str, index: int) -> None:
        if campo_nome == "mapas":
            self._atualizar_lista_mapas()
            if not self._mapa_ativo_valido():
                self.descarregar_mapa()
            return
        if self.msg_mapa_proxy == msg and campo_nome == "referencias":
            self.painel_referencias.carregar_mapa(msg)
        if self.msg_mapa_proxy == msg and campo_nome == "pontos_de_interesse":
            item = self.itens_poi.get(index)
            if item:
                cena = self.visualizador.scene()
                if cena:
                    cena.removeItem(item)
                if self.dados_atuais and "itens_bb" in self.dados_atuais:
                    if item in self.dados_atuais["itens_bb"]:
                        self.dados_atuais["itens_bb"].remove(item)
                del self.itens_poi[index]

            nova_dict = {}
            for k, v in self.itens_poi.items():
                if k > index:
                    nova_dict[k - 1] = v
                else:
                    nova_dict[k] = v
            self.itens_poi = nova_dict
            if hasattr(self, "painel_referencias") and self.painel_referencias:
                self.painel_referencias.atualizar_previews()

    def destacar_pois_temporariamente(self, referencia: Any) -> None:
        ids_list = list(referencia.pontos_uids) if hasattr(referencia, "pontos_uids") else []
        is_camera = getattr(self, "modo_camera", False)

        for gui_item in self.itens_poi.values():
            poi_dict = gui_item.pt_dict
            if poi_dict.get("uid") in ids_list or poi_dict.get("id") in ids_list:
                from PySide6.QtCore import Qt
                from PySide6.QtGui import QBrush, QColor, QPen

                if isinstance(gui_item, ItemTrajetoLinha):
                    gui_item.setBrush(QBrush(Qt.GlobalColor.transparent))
                    gui_item.setPen(
                        gui_item.criar_pen_padrao(
                            cor_override=QColor(0, 255, 255), extra_espessura=2
                        )
                    )
                else:
                    preenchido = bool(poi_dict.get("preenchido", False))
                    alfa_destaque = 220 if preenchido else 150
                    espessura_destaque = 3 if preenchido else 2
                    gui_item.setBrush(QBrush(QColor(0, 255, 255, alfa_destaque)))
                    gui_item.brush = QBrush(QColor(0, 255, 255, alfa_destaque))
                    gui_item.setPen(QPen(QColor(0, 255, 255), espessura_destaque))

        # Draw static camera if exists
        cena_atual = self.visualizador.scene()
        if (
            not is_camera
            and hasattr(referencia, "ajuste_de_camera")
            and referencia.HasField("ajuste_de_camera")
            and referencia.ajuste_de_camera.zoom > 0
        ):
            if not self._item_grafico_valido(
                getattr(self, "item_hover_camera_overlay", None), cena_atual
            ):
                self.item_hover_camera_overlay = ItemCameraOverlay()
                if cena_atual:
                    cena_atual.addItem(self.item_hover_camera_overlay)
            if self.item_hover_camera_overlay:
                self.item_hover_camera_overlay.setVisible(True)
                from PySide6.QtCore import Qt
                from PySide6.QtGui import QColor, QPen

                self.item_hover_camera_overlay.setPen(
                    QPen(QColor("#6f42c1"), 3, Qt.PenStyle.DashLine)
                )

                scene_rect = self.visualizador.sceneRect()
                if scene_rect.isEmpty():
                    scene_rect = self.visualizador.mapToScene(
                        self.visualizador.viewport().rect()
                    ).boundingRect()

                w_scene = scene_rect.width()
                h_scene = scene_rect.height()

                zoom = referencia.ajuste_de_camera.zoom
                pos_h = referencia.ajuste_de_camera.posicao_horizontal / 100.0
                pos_v = referencia.ajuste_de_camera.posicao_vertical / 100.0

                w = w_scene / zoom
                h = w * (16.0 / 9.0)

                center_x = pos_h * w_scene
                center_y = pos_v * h_scene

                x = scene_rect.x() + center_x - w / 2
                y = scene_rect.y() + center_y - h / 2

                self.item_hover_camera_overlay.setRect(0, 0, w, h)
                self.item_hover_camera_overlay.setPos(x, y)
        else:
            if hasattr(self, "item_hover_camera_overlay") and self.item_hover_camera_overlay:
                if self._item_grafico_valido(self.item_hover_camera_overlay):
                    self.item_hover_camera_overlay.setVisible(False)
                else:
                    self.item_hover_camera_overlay = None

    def remover_destaque_pois(self, force: bool = False) -> None:
        for gui_item in self.itens_poi.values():
            from PySide6.QtCore import Qt
            from PySide6.QtGui import QBrush, QColor, QPen

            if isinstance(gui_item, ItemTrajetoLinha):
                gui_item.setBrush(QBrush(Qt.GlobalColor.transparent))
                if getattr(gui_item, "is_hovered", False):
                    gui_item.setPen(
                        gui_item.criar_pen_padrao(
                            cor_override=QColor(255, 140, 0), extra_espessura=2
                        )
                    )
                else:
                    gui_item.setPen(gui_item.criar_pen_padrao())
            else:
                if getattr(gui_item, "is_hovered", False):
                    gui_item.brush = QBrush(QColor(255, 165, 0, 100))  # Laranja hover
                    gui_item.setBrush(gui_item.brush)
                    gui_item.setPen(QPen(QColor(255, 140, 0), 2))
                elif hasattr(gui_item, "atualizar_estilo_visual"):
                    gui_item.atualizar_estilo_visual()
                    gui_item.brush = gui_item.brush_poi
                else:
                    gui_item.brush = QBrush(QColor(0, 255, 0, 50))
                    gui_item.setBrush(gui_item.brush)
                    gui_item.setPen(QPen(QColor(0, 255, 0), 2))

        if hasattr(self, "item_hover_camera_overlay") and self.item_hover_camera_overlay:
            self._remover_item_seguro(self.item_hover_camera_overlay)
            self.item_hover_camera_overlay = None

        if not force:
            if getattr(self, "referencia_camera_ativa", None):
                self.destacar_pois_temporariamente(self.referencia_camera_ativa)
            elif getattr(self, "modo_linkagem", False) and getattr(
                self, "referencia_linkagem_ativa", None
            ):
                self.destacar_pois_temporariamente(self.referencia_linkagem_ativa)
            elif getattr(self, "referencia_selecionada", None):
                self.destacar_pois_temporariamente(self.referencia_selecionada)

    def _aplicar_highlight_linkagem(self) -> None:
        self.remover_destaque_pois(force=True)
        self.destacar_pois_temporariamente(self.referencia_linkagem_ativa)

    def iniciar_modo_camera(self, index: int, referencia: Any) -> None:
        if not self._mapa_ativo_valido():
            return
        self.referencia_camera_ativa = referencia
        self.camera_ref_idx = index
        self.modo_camera = True

        self.label_modo.setText(
            "MODO CÂMERA - Posicione e redimensione a janela 9:16. Ao final, clique em Salvar Ajuste no painel lateral."
        )
        self.label_modo.setStyleSheet(
            "color: white; background-color: #6f42c1; font-weight: bold; padding: 8px; border-radius: 4px;"
        )
        self.label_modo.setVisible(True)

        cena_atual = self.visualizador.scene()
        if not self._item_grafico_valido(getattr(self, "item_camera_overlay", None), cena_atual):
            self.item_camera_overlay = ItemCameraOverlay()
            if cena_atual:
                cena_atual.addItem(self.item_camera_overlay)
        elif self.item_camera_overlay:
            self.item_camera_overlay.setVisible(True)

        self.destacar_pois_temporariamente(referencia)

        scene_rect = self.visualizador.sceneRect()
        if scene_rect.isEmpty():
            scene_rect = self.visualizador.mapToScene(
                self.visualizador.viewport().rect()
            ).boundingRect()

        w_scene = scene_rect.width()
        h_scene = scene_rect.height()

        # Fallback de segurança caso cena seja nula
        if w_scene <= 0 or h_scene <= 0:
            w_scene = 800
            h_scene = 600

        if referencia.HasField("ajuste_de_camera") and referencia.ajuste_de_camera.zoom > 0:
            zoom = referencia.ajuste_de_camera.zoom
            pos_h = referencia.ajuste_de_camera.posicao_horizontal / 100.0
            pos_v = referencia.ajuste_de_camera.posicao_vertical / 100.0

            w = w_scene / zoom
            h = w * (16.0 / 9.0)

            center_x = pos_h * w_scene
            center_y = pos_v * h_scene

            x = scene_rect.x() + center_x - w / 2
            y = scene_rect.y() + center_y - h / 2
        else:
            w = min(w_scene * 0.8, h_scene * 0.8 * (9.0 / 16.0))
            h = w * (16.0 / 9.0)
            x = scene_rect.x() + (w_scene - w) / 2
            y = scene_rect.y() + (h_scene - h) / 2

        if self.item_camera_overlay:
            self.item_camera_overlay.setRect(0, 0, w, h)
            self.item_camera_overlay.setPos(x, y)

    def parar_modo_camera(self) -> None:
        self.referencia_camera_ativa = None
        self.modo_camera = False
        if hasattr(self, "item_camera_overlay") and self.item_camera_overlay:
            self._remover_item_seguro(self.item_camera_overlay)
            self.item_camera_overlay = None
        self.remover_destaque_pois()
        self.label_modo.setVisible(False)

    def salvar_ajuste_camera(self) -> None:
        if not self._mapa_ativo_valido():
            return
        if not hasattr(self, "referencia_camera_ativa") or not self.referencia_camera_ativa:
            return

        ref = self.referencia_camera_ativa
        idx = -1
        for i, r in enumerate(cast(Any, self.msg_mapa_proxy).referencias):
            if r == ref:
                idx = i
                break

        if idx == -1:
            return

        if (
            not self._item_grafico_valido(getattr(self, "item_camera_overlay", None))
            or not self.item_camera_overlay
        ):
            return

        scene_rect = self.visualizador.sceneRect()
        if scene_rect.isEmpty():
            scene_rect = self.visualizador.mapToScene(
                self.visualizador.viewport().rect()
            ).boundingRect()

        w_scene = scene_rect.width()
        h_scene = scene_rect.height()

        r = self.item_camera_overlay.sceneBoundingRect()

        zoom = w_scene / r.width()
        center_x = r.center().x() - scene_rect.x()
        center_y = r.center().y() - scene_rect.y()

        pos_h = (center_x / w_scene) * 100.0
        pos_v = (center_y / h_scene) * 100.0

        import copy

        ref_antiga = copy.deepcopy(self.referencia_camera_ativa)
        ref_nova = copy.deepcopy(self.referencia_camera_ativa)
        ref_nova.ajuste_de_camera.posicao_horizontal = int(pos_h)
        ref_nova.ajuste_de_camera.posicao_vertical = int(pos_v)
        ref_nova.ajuste_de_camera.zoom = zoom

        if self.mapas_controller and self.msg_mapa_proxy:
            self.mapas_controller.alterar_referencia(
                self.msg_mapa_proxy, self.camera_ref_idx, ref_antiga, ref_nova
            )
        if hasattr(self, "painel_referencias"):
            self.painel_referencias.forcar_parada_camera()
        self.parar_modo_camera()

    def remover_ajuste_camera(self, idx: int) -> None:
        if not self._mapa_ativo_valido():
            return
        if idx < 0 or idx >= len(cast(Any, self.msg_mapa_proxy).referencias):
            return

        ref = cast(Any, self.msg_mapa_proxy).referencias[idx]
        import copy

        ref_antiga = copy.deepcopy(ref)
        ref_nova = copy.deepcopy(ref)
        ref_nova.ClearField("ajuste_de_camera")

        if self.mapas_controller and self.msg_mapa_proxy:
            self.mapas_controller.alterar_referencia(self.msg_mapa_proxy, idx, ref_antiga, ref_nova)
        self.parar_modo_camera()

    def iniciar_modo_linkagem(self, idx_ref: int, ref: Any) -> None:
        if not self._mapa_ativo_valido():
            return
        from PySide6.QtCore import Qt

        self.modo_linkagem = True
        self.linkagem_ref_idx = idx_ref
        self.linkagem_ref = ref
        self.referencia_linkagem_ativa = ref
        self.visualizador.setCursor(Qt.CursorShape.CrossCursor)
        self.label_modo.setText(
            "MODO VINCULAÇÃO - Clique nos elementos do mapa para vinculá-los ou desvinculá-los desta referência. Elementos vinculados ficam em Ciano."
        )
        self.label_modo.setStyleSheet(
            "color: white; background-color: #007bff; font-weight: bold; padding: 8px; border-radius: 4px;"
        )
        self.label_modo.setVisible(True)
        self._aplicar_highlight_linkagem()

        # TDD: Impedir POIs e alças de nós de se moverem durante a linkagem
        from PySide6.QtWidgets import QGraphicsItem

        for poi in self.itens_poi.values():
            poi.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)
            if isinstance(poi, ItemTrajetoLinha):
                for alca in poi.alcas:
                    alca.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)

    def parar_modo_linkagem(self) -> None:
        from PySide6.QtCore import Qt

        self.modo_linkagem = False
        self.linkagem_ref_idx = -1
        self.linkagem_ref = None
        self.referencia_linkagem_ativa = None
        self.visualizador.setCursor(Qt.CursorShape.ArrowCursor)
        self.remover_destaque_pois()
        self.label_modo.setVisible(False)

        # TDD: Restaurar movimento dos POIs e alças de nós
        from PySide6.QtWidgets import QGraphicsItem

        for poi in self.itens_poi.values():
            poi.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
            if isinstance(poi, ItemTrajetoLinha):
                for alca in poi.alcas:
                    alca.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)

    def tratar_clique_poi_linkagem(self, poi_id: str) -> bool:
        if not self._mapa_ativo_valido():
            return False
        if not hasattr(self, "modo_linkagem") or not self.modo_linkagem:
            return False

        import copy

        ref_antiga = copy.deepcopy(self.linkagem_ref)
        ref_nova = copy.deepcopy(self.linkagem_ref)

        if poi_id in ref_nova.pontos_uids:
            ref_nova.pontos_uids.remove(poi_id)
        else:
            ref_nova.pontos_uids.append(poi_id)

        if self.mapas_controller and self.msg_mapa_proxy:
            self.mapas_controller.alterar_referencia(
                self.msg_mapa_proxy, self.linkagem_ref_idx, ref_antiga, ref_nova
            )
        self.linkagem_ref = ref_nova
        self.referencia_linkagem_ativa = ref_nova
        self._aplicar_highlight_linkagem()
        return True

    def tratar_clique_poi(self, poi_id: str) -> bool:
        """Trata o clique sobre um POI no mapa, gerenciando modo de linkagem ou acionando a seleção bidirecional."""
        if not self._mapa_ativo_valido():
            return False
        if getattr(self, "modo_linkagem", False):
            return self.tratar_clique_poi_linkagem(poi_id)
        if getattr(self, "modo_camera", False) or getattr(self, "modo_nova_rota", False):
            return False
        if self.msg_mapa_proxy:
            for idx, ref in enumerate(self.msg_mapa_proxy.referencias):
                if poi_id in ref.pontos_uids:
                    if hasattr(self, "painel_referencias") and self.painel_referencias:
                        self.painel_referencias.selecionar_referencia(idx)
                    break
        return False


class ItemCameraOverlay(QGraphicsRectItem):
    def __init__(self, rect: QRectF | None = None) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QBrush, QColor, QPen

        super().__init__(rect)
        self.setPen(QPen(QColor(111, 66, 193), 4, Qt.PenStyle.DashLine))
        self.setBrush(QBrush(Qt.GlobalColor.transparent))

        # Permitir arrastar
        cast_self = cast(Any, self)
        cast_self.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemIsMovable, True)
        cast_self.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemIsSelectable, True)
        cast_self.setFlag(QGraphicsRectItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)

        self.setAcceptHoverEvents(True)
        self.setZValue(100)

    def hoverMoveEvent(self, event: Any) -> None:
        from PySide6.QtCore import Qt

        rect = self.rect()
        if (event.pos() - rect.bottomRight()).manhattanLength() < 40:
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        super().hoverMoveEvent(event)

    def mousePressEvent(self, event: Any) -> None:
        from PySide6.QtCore import Qt

        rect = self.rect()
        dist = (event.pos() - rect.bottomRight()).manhattanLength()
        if dist < 40:
            self.resizing_corner = True
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
            event.accept()
        elif event.modifiers() == Qt.KeyboardModifier.ControlModifier:
            self.resizing_center = True
            self.rect_inicio = self.rect()
            self.centro_cena = self.mapToScene(self.rect_inicio.center())
            delta_inicio = event.scenePos() - self.centro_cena
            self.dist_inicio_abs = max(1.0, abs(delta_inicio.x()))
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
            event.accept()
        else:
            self.resizing_corner = False
            self.resizing_center = False
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: Any) -> None:
        if getattr(self, "resizing_center", False):
            delta = event.scenePos() - self.centro_cena
            diff_x = abs(delta.x()) - self.dist_inicio_abs

            novo_w = max(50.0, self.rect_inicio.width() + 2 * diff_x)
            novo_h = novo_w * (16.0 / 9.0)

            self.setRect(0, 0, novo_w, novo_h)
            novo_centro = self.rect().center()
            self.setTransformOriginPoint(novo_centro)
            self.setPos(self.centro_cena - novo_centro)
            event.accept()
        elif getattr(self, "resizing_corner", False):
            new_width = max(50.0, event.pos().x() - self.rect().x())
            new_height = new_width * (16.0 / 9.0)
            self.setRect(self.rect().x(), self.rect().y(), new_width, new_height)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: Any) -> None:
        from PySide6.QtCore import Qt

        if getattr(self, "resizing_corner", False) or getattr(self, "resizing_center", False):
            self.resizing_corner = False
            self.resizing_center = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def paint(self, painter: Any, option: Any, widget: QWidget | None = None) -> None:
        from PySide6.QtCore import QRectF, Qt
        from PySide6.QtGui import QBrush, QColor, QPainter

        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect()
        safe_margin = rect.height() * 0.2

        top_rect = QRectF(rect.x(), rect.y(), rect.width(), safe_margin)
        bottom_rect = QRectF(
            rect.x(), rect.y() + rect.height() - safe_margin, rect.width(), safe_margin
        )

        painter.setBrush(QBrush(QColor(111, 66, 193, 50)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(top_rect)
        painter.drawRect(bottom_rect)

        pen = self.pen()
        pen.setCosmetic(True)  # keeps 4px width even when zooming
        painter.setPen(pen)
        painter.setBrush(self.brush())
        painter.drawRect(rect)
