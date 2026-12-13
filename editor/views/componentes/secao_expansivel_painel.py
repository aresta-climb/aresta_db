# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Componente reutilizável de seção lateral colapsável em sanfona (`▶` / `▼`) com resumo
numérico e abertura/recolhimento reativo conforme pendências ou seleção ativa.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class SecaoExpansivelPainel(QFrame):
    """
    Seção em sanfona que permanece fechada quando vazia/concluída e abre automaticamente
    ao surgir uma pendência ou seleção contextual, permitindo alternância manual a qualquer momento.
    """

    expansao_alterada = Signal(bool)

    def __init__(
        self,
        titulo: str,
        *,
        iniciar_expandida: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("SecaoExpansivelPainel")
        self._titulo = titulo
        self._expandida = iniciar_expandida
        self._aberta_manualmente_sem_pendencia = False
        self._tinha_pendencia_anterior = False

        self.setStyleSheet(
            "QFrame#SecaoExpansivelPainel { background-color: #f8fafc; "
            "border: 1px solid #cbd5e1; border-radius: 6px; }"
        )

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(8, 6, 8, 6)
        raiz.setSpacing(6)

        cabecalho = QHBoxLayout()
        cabecalho.setContentsMargins(0, 0, 0, 0)
        cabecalho.setSpacing(6)

        self.botao_cabecalho = QPushButton(self)
        self.botao_cabecalho.setCursor(Qt.CursorShape.PointingHandCursor)
        self.botao_cabecalho.setStyleSheet(
            "QPushButton { border: none; background: transparent; text-align: left; "
            "font-size: 9.5pt; font-weight: bold; color: #0f172a; padding: 2px; }"
        )
        self.botao_cabecalho.clicked.connect(self._ao_clicar_cabecalho_manual)
        cabecalho.addWidget(self.botao_cabecalho, stretch=1)

        self.rotulo_resumo = QLabel("0", self)
        self._aplicar_estilo_badge("#475569")
        cabecalho.addWidget(self.rotulo_resumo)
        raiz.addLayout(cabecalho)

        self.container_conteudo = QWidget(self)
        self.layout_conteudo = QVBoxLayout(self.container_conteudo)
        self.layout_conteudo.setContentsMargins(0, 2, 0, 2)
        self.layout_conteudo.setSpacing(6)
        raiz.addWidget(self.container_conteudo)

        self._sincronizar_visibilidade()

    @property
    def esta_expandida(self) -> bool:
        return self._expandida

    def definir_widget_conteudo(self, widget: QWidget) -> None:
        """Adiciona `widget` como corpo interno colapsável da seção."""
        self.layout_conteudo.addWidget(widget)

    def definir_expandida(self, expandida: bool) -> None:
        """Altera programaticamente o estado de expansão da seção."""
        self._expandida = bool(expandida)
        self._sincronizar_visibilidade()
        self.expansao_alterada.emit(self._expandida)

    def _ao_clicar_cabecalho_manual(self) -> None:
        novo_estado = not self._expandida
        if not self._tinha_pendencia_anterior:
            self._aberta_manualmente_sem_pendencia = novo_estado
        self.definir_expandida(novo_estado)

    def atualizar_estado_reativo(
        self,
        *,
        possui_foco_ou_pendencia: bool,
        texto_resumo: str,
        cor_badge: str = "#475569",
    ) -> None:
        """
        Atualiza o badge de resumo e abre automaticamente quando há pendência/seleção,
        fechando quando zerada (salvo se o usuário abriu manualmente a seção vazia).
        """
        self.rotulo_resumo.setText(texto_resumo)
        self._aplicar_estilo_badge(cor_badge)

        if possui_foco_ou_pendencia:
            self._aberta_manualmente_sem_pendencia = False
            if not self._expandida:
                self.definir_expandida(True)
        else:
            if not self._aberta_manualmente_sem_pendencia and self._expandida:
                self.definir_expandida(False)

        self._tinha_pendencia_anterior = possui_foco_ou_pendencia

    def _aplicar_estilo_badge(self, cor_hex: str) -> None:
        self.rotulo_resumo.setStyleSheet(
            f"background-color: #e2e8f0; color: {cor_hex}; border-radius: 8px; "
            "padding: 1px 7px; font-size: 8.5pt; font-weight: bold;"
        )

    def _sincronizar_visibilidade(self) -> None:
        seta = "▼" if self._expandida else "▶"
        self.botao_cabecalho.setText(f"{seta}  {self._titulo}")
        self.container_conteudo.setVisible(self._expandida)
