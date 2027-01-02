# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Componente reutilizável de traduções inline para o Editor de Dados (`CardCampo`).

Combina:
- `BotaoTraducoesInline`: pílula compacta `🌐 atualizados/8` atualizada em O(8) sobre a RAM do
  `CroquiModel` (zero I/O de disco na thread Qt);
- `PopoverTraducoesInline`: popover clicável leve com os 8 idiomas-alvo, suporte RTL para árabe,
  salto direto para `page:traducoes/<idioma>/<uid>/<campo>`, despacho ACP e cópia de prompt MCP.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import shiboken6
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from editor.core.traducoes_croqui import (
    DiagnosticoCampoInline,
    ItemIdiomaCampoInline,
    diagnosticar_campo_todos_idiomas,
    gerar_prompt_mcp_traducao_campo,
    idioma_eh_rtl,
    rotulo_idioma,
)
from editor.models.croqui_model import CroquiModel

_ICONES_STATUS: dict[str, str] = {
    "faltando": "⭕",
    "desatualizada": "⚠️",
    "ia": "🤖",
    "humano": "✅",
}

_ROTULOS_STATUS: dict[str, str] = {
    "faltando": "Faltando",
    "desatualizada": "Desatualizada",
    "ia": "IA",
    "humano": "Humano",
}

_LIMITE_CARACTERES_PREVIA: int = 160


def _formatar_previa_item(item: ItemIdiomaCampoInline) -> str:
    if item.status == "faltando":
        return "Sem tradução"
    if item.status == "desatualizada":
        origem_ant = "humano" if item.origem_anterior == "humano" else "IA"
        bruto = f"Anterior ({origem_ant}): {item.traducao_anterior}"
    else:
        bruto = item.texto_traduzido
    normalizado = " ".join(bruto.split())
    if len(normalizado) > _LIMITE_CARACTERES_PREVIA:
        return normalizado[: _LIMITE_CARACTERES_PREVIA - 1] + "…"
    return normalizado


class PopoverTraducoesInline(QFrame):
    """Popover flutuante com status e prévia das traduções de um único campo nos 8 idiomas-alvo."""

    QSS_POPOVER: str = """
        QFrame#PopoverTraducoesInline {
            background-color: #ffffff;
            border: 1px solid #cbd5e1;
            border-radius: 8px;
        }
        QFrame#LinhaIdiomaPopover {
            background-color: #f8fafc;
            border: 1px solid #e2e8f0;
            border-radius: 6px;
        }
        QPushButton#BtnIdiomaPopover {
            text-align: left;
            font-weight: 600;
            color: #1e293b;
            background-color: transparent;
            border: none;
            padding: 2px 4px;
        }
        QPushButton#BtnIdiomaPopover:hover {
            color: #0969da;
            text-decoration: underline;
        }
    """

    def __init__(
        self,
        diagnostico: DiagnosticoCampoInline,
        contexto_legivel: str,
        ao_abrir_idioma: Callable[[str], None],
        *,
        habilitar_acp: bool = False,
        ao_traduzir_ia: Callable[[], None] | None = None,
        ao_copiar_prompt_mcp: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            parent,
            Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint,
        )
        self.setObjectName("PopoverTraducoesInline")
        self.setStyleSheet(self.QSS_POPOVER)
        self.setMinimumWidth(440)
        self.setMaximumWidth(560)

        self._diagnostico = diagnostico
        self._ao_abrir_idioma = ao_abrir_idioma
        self._ao_traduzir_ia = ao_traduzir_ia
        self._ao_copiar_prompt_mcp = ao_copiar_prompt_mcp
        self.botoes_idiomas: dict[str, QPushButton] = {}
        self.labels_preview: dict[str, QLabel] = {}

        layout_raiz = QVBoxLayout(self)
        layout_raiz.setContentsMargins(10, 10, 10, 10)
        layout_raiz.setSpacing(8)

        cabecalho = QHBoxLayout()
        lbl_titulo = QLabel(f"Traduções — {contexto_legivel}", self)
        lbl_titulo.setStyleSheet("font-weight: 700; color: #0f172a; font-size: 9.5pt;")
        lbl_titulo.setWordWrap(True)
        cabecalho.addWidget(lbl_titulo, stretch=1)

        lbl_contagem = QLabel(
            f"{diagnostico.atualizados}/{diagnostico.total_idiomas} atualizados", self
        )
        lbl_contagem.setStyleSheet("color: #475569; font-weight: 600; font-size: 8.5pt;")
        cabecalho.addWidget(lbl_contagem)
        layout_raiz.addLayout(cabecalho)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setMaximumHeight(320)

        container = QWidget(scroll)
        layout_lista = QVBoxLayout(container)
        layout_lista.setContentsMargins(0, 0, 4, 0)
        layout_lista.setSpacing(6)

        for item in diagnostico.itens:
            linha = QFrame(container)
            linha.setObjectName("LinhaIdiomaPopover")
            layout_linha = QVBoxLayout(linha)
            layout_linha.setContentsMargins(8, 6, 8, 6)
            layout_linha.setSpacing(3)

            icone = _ICONES_STATUS[item.status]
            status_txt = _ROTULOS_STATUS[item.status]
            btn_idioma = QPushButton(f"{icone} {rotulo_idioma(item.idioma)} — {status_txt}", linha)
            btn_idioma.setObjectName("BtnIdiomaPopover")
            btn_idioma.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_idioma.setToolTip(f"Abrir {rotulo_idioma(item.idioma)} na aba Traduções")
            btn_idioma.clicked.connect(
                lambda _checked=False, loc=item.idioma: self._confirmar_idioma(loc)
            )
            layout_linha.addWidget(btn_idioma)
            self.botoes_idiomas[item.idioma] = btn_idioma

            lbl_previa = QLabel(_formatar_previa_item(item), linha)
            lbl_previa.setWordWrap(True)
            eh_rtl = idioma_eh_rtl(item.idioma)
            if eh_rtl:
                lbl_previa.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
                lbl_previa.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            cor_previa = "#64748b; font-style: italic;" if item.status == "faltando" else "#334155;"
            lbl_previa.setStyleSheet(f"color: {cor_previa} font-size: 8.5pt; padding-left: 4px;")
            layout_linha.addWidget(lbl_previa)
            self.labels_preview[item.idioma] = lbl_previa

            layout_lista.addWidget(linha)

        scroll.setWidget(container)
        layout_raiz.addWidget(scroll)

        rodape = QHBoxLayout()
        rodape.setSpacing(6)

        idioma_padrao = next(
            (it.idioma for it in diagnostico.itens if it.status in ("faltando", "desatualizada")),
            diagnostico.itens[0].idioma,
        )
        self.btn_abrir_aba = QPushButton("Abrir na aba Traduções", self)
        self.btn_abrir_aba.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_abrir_aba.clicked.connect(
            lambda _checked=False, loc=idioma_padrao: self._confirmar_idioma(loc)
        )
        rodape.addWidget(self.btn_abrir_aba)

        rodape.addStretch(1)

        self.btn_copiar_prompt_mcp = QPushButton("📋 Copiar Prompt MCP", self)
        self.btn_copiar_prompt_mcp.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copiar_prompt_mcp.clicked.connect(self._executar_copia_mcp)
        self.btn_copiar_prompt_mcp.setVisible(ao_copiar_prompt_mcp is not None)
        rodape.addWidget(self.btn_copiar_prompt_mcp)

        self.btn_traduzir_ia = QPushButton("✨ Traduzir este campo com IA", self)
        self.btn_traduzir_ia.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_traduzir_ia.setStyleSheet(
            "QPushButton { background-color: #2b579a; color: #ffffff; font-weight: 600; "
            "border-radius: 4px; padding: 4px 10px; } "
            "QPushButton:hover { background-color: #1e4079; }"
        )
        self.btn_traduzir_ia.clicked.connect(self._executar_traducao_ia)
        self.btn_traduzir_ia.setVisible(habilitar_acp and ao_traduzir_ia is not None)
        rodape.addWidget(self.btn_traduzir_ia)

        layout_raiz.addLayout(rodape)

    def exibir_abaixo(self, widget_ancora: QWidget) -> None:
        """Posiciona o popover abaixo do botão-âncora e o exibe imediatamente."""
        self.adjustSize()
        pos = widget_ancora.mapToGlobal(QPoint(0, widget_ancora.height() + 4))
        self.move(pos)
        self.show()
        self.raise_()

    def _confirmar_idioma(self, idioma: str) -> None:
        self.close()
        self._ao_abrir_idioma(idioma)

    def _executar_traducao_ia(self) -> None:
        self.close()
        if self._ao_traduzir_ia is not None:
            self._ao_traduzir_ia()

    def _executar_copia_mcp(self) -> None:
        if self._ao_copiar_prompt_mcp is not None:
            self._ao_copiar_prompt_mcp()
            self.btn_copiar_prompt_mcp.setText("✅ Copiado!")

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)


class BotaoTraducoesInline(QToolButton):
    """Pílula inline `🌐 X/8` reativa acoplada ao cabeçalho de cada campo traduzível."""

    def __init__(
        self,
        model: CroquiModel,
        uid: str,
        campo: str,
        obter_texto_original: Callable[[], str],
        contexto_legivel: str,
        *,
        habilitar_acp: bool = False,
        ao_solicitar_traducao_ia: Callable[[str], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("BotaoTraducoesInline")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoRaise(True)

        self._model: CroquiModel | None = model
        self.uid: str = uid
        self.campo: str = campo
        self._obter_texto_original = obter_texto_original
        self._contexto_legivel = contexto_legivel
        self._habilitar_acp = bool(habilitar_acp)
        self._ao_solicitar_traducao_ia = ao_solicitar_traducao_ia
        self._popover_ativo: PopoverTraducoesInline | None = None
        self._ultimo_diagnostico: DiagnosticoCampoInline | None = None

        self.clicked.connect(self.abrir_popover)
        model.traducoes_alteradas.connect(self._ao_alterar_traducoes)
        model.dado_alterado.connect(self._ao_alterar_dado)

        self.atualizar_estado()

    def _campo_relevante(self, campo_nome: str) -> bool:
        if campo_nome in (self.campo, "conteudo", "idioma_original"):
            return True
        return self.campo.startswith("paginas.") and campo_nome in (
            "paginas",
            "regras",
            "explorar",
            "comunidade",
        )

    def _ao_alterar_traducoes(self, _idioma: str = "") -> None:
        self.atualizar_estado()

    def _ao_alterar_dado(self, _msg: Any, campo_nome: str, *_args: Any) -> None:
        if self._campo_relevante(campo_nome):
            self.atualizar_estado()

    def atualizar_estado(self) -> DiagnosticoCampoInline | None:
        """Recalcula a pílula em O(8) sobre a RAM do `CroquiModel` sem tocar no disco."""
        if self._model is None or not shiboken6.isValid(self._model):
            return None
        texto_orig = self._obter_texto_original()
        if not texto_orig.strip():
            self._ultimo_diagnostico = None
            self.setVisible(False)
            self.fechar_popover()
            return None

        croqui_ro = self._model.obter_croqui_readonly()
        idioma_orig = str(getattr(croqui_ro, "idioma_original", "") or "")
        diag = diagnosticar_campo_todos_idiomas(
            idioma_orig,
            self.uid,
            self.campo,
            texto_orig,
            self._model.obter_traducoes_em_memoria(),
        )
        self._ultimo_diagnostico = diag

        if diag.desatualizados > 0:
            rotulo = f"🌐 {diag.atualizados}/{diag.total_idiomas} · {diag.desatualizados} desat."
            fundo, cor, borda = "#fff3cd", "#997404", "#f5c26b"
        elif diag.atualizados == diag.total_idiomas:
            rotulo = f"🌐 {diag.atualizados}/{diag.total_idiomas}"
            fundo, cor, borda = "#d1e7dd", "#0f5132", "#86efac"
        else:
            rotulo = f"🌐 {diag.atualizados}/{diag.total_idiomas}"
            fundo, cor, borda = "#f1f5f9", "#334155", "#cbd5e1"

        self.setText(rotulo)
        self.setStyleSheet(
            f"QToolButton#BotaoTraducoesInline {{ background-color: {fundo}; color: {cor}; "
            f"border: 1px solid {borda}; border-radius: 10px; padding: 1px 8px; "
            f"font-size: 8pt; font-weight: 600; }}"
        )
        self.setToolTip(
            f"Traduções ({self._contexto_legivel}): "
            f"{diag.atualizados}/{diag.total_idiomas} atualizados, "
            f"{diag.desatualizados} desatualizada(s), {diag.faltando} faltando. "
            "Clique para conferir."
        )
        self.setVisible(True)
        return diag

    def abrir_popover(self) -> PopoverTraducoesInline | None:
        """Constrói sob demanda e exibe o `PopoverTraducoesInline` abaixo da pílula."""
        diag = self.atualizar_estado()
        if diag is None:
            return None
        self.fechar_popover()
        popover = PopoverTraducoesInline(
            diagnostico=diag,
            contexto_legivel=self._contexto_legivel,
            ao_abrir_idioma=self._navegar_para_idioma,
            habilitar_acp=self._habilitar_acp,
            ao_traduzir_ia=(
                self._despachar_traducao_ia if self._ao_solicitar_traducao_ia is not None else None
            ),
            ao_copiar_prompt_mcp=self._copiar_prompt_mcp,
            parent=self,
        )
        popover.exibir_abaixo(self)
        self._popover_ativo = popover
        return popover

    def fechar_popover(self) -> None:
        """Fecha e agenda destruição segura de eventual popover aberto."""
        if self._popover_ativo is not None:
            pop = self._popover_ativo
            self._popover_ativo = None
            if shiboken6.isValid(pop):
                pop.close()
                pop.deleteLater()

    def _navegar_para_idioma(self, idioma: str) -> None:
        assert self._model is not None
        self._model.notificar_foco_requisitado(f"page:traducoes/{idioma}/{self.uid}/{self.campo}")

    def _gerar_prompt_campo(self) -> str:
        assert self._model is not None
        croqui_ro = self._model.obter_croqui_readonly()
        return gerar_prompt_mcp_traducao_campo(
            self.uid,
            self.campo,
            contexto_legivel=self._contexto_legivel,
            id_croqui=str(getattr(croqui_ro, "id", "") or ""),
            nome_croqui=str(getattr(croqui_ro, "nome", "") or ""),
        )

    def _despachar_traducao_ia(self) -> None:
        assert self._ao_solicitar_traducao_ia is not None
        self._ao_solicitar_traducao_ia(self._gerar_prompt_campo())

    def _copiar_prompt_mcp(self) -> None:
        QApplication.clipboard().setText(self._gerar_prompt_campo())

    def encerrar_recursos(self) -> None:
        """Fecha popups ativos e desconecta sinais do `CroquiModel` de forma ordenada."""
        self.fechar_popover()
        if self._model is not None and shiboken6.isValid(self._model):
            self._model.traducoes_alteradas.disconnect(self._ao_alterar_traducoes)
            self._model.dado_alterado.disconnect(self._ao_alterar_dado)
        self._model = None
