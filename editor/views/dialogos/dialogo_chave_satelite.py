# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Diálogo guiado para configurar a chave individual Azure Maps (Bing Aerial) do Satélite Online."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

URL_PORTAL_AZURE_MAPS = "https://portal.azure.com/#create/Microsoft.Maps"


def _abrir_url_padrao(url: str) -> None:
    QDesktopServices.openUrl(QUrl(url))


class DialogoConfigurarSateliteAzure(QDialog):
    """
    Apresenta o passo a passo de criação/conexão de uma conta individual Azure Maps (Gen2)
    e captura a `Primary Key` para armazenamento exclusivo nas preferências locais do editor.
    """

    def __init__(
        self,
        *,
        chave_atual: str = "",
        abridor_url: Callable[[str], object] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Conectar Satélite Online — Azure Maps (Bing Aerial)")
        self.setModal(True)
        self.setMinimumWidth(560)

        self._abridor_url: Callable[[str], object] = abridor_url or _abrir_url_padrao
        self.chave_informada: str = chave_atual.strip()
        self.chave_limpa: bool = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        titulo = QLabel("<b>Como conectar sua conta gratuita do Azure Maps</b>")
        titulo.setStyleSheet("font-size: 13px; color: #0f172a;")
        layout.addWidget(titulo)

        self.rotulo_instrucoes = QLabel(
            "Para exibir fotos aéreas de alta resolução (Bing Aerial) sem compartilhar uma cota "
            "única entre todos os colaboradores, cada pessoa usa sua própria chave gratuita:<br><br>"
            "1. Clique em <b>Abrir Portal do Azure</b> abaixo e entre com sua conta Microsoft "
            "(ou crie uma conta gratuita — a camada <b>Gen2</b> inclui milhares de tiles mensais gratuitos).<br>"
            "2. Crie um recurso <b>Azure Maps</b> (<i>Mapas do Azure</i>) na sua assinatura.<br>"
            "3. Abra o recurso criado e, no menu lateral esquerdo, acesse "
            "<b>Configurações → Autenticação</b> (<i>Settings → Authentication</i>).<br>"
            "4. Copie a <b>Chave Primária (<code>Primary Key</code>)</b> e cole no campo abaixo.<br><br>"
            "<span style='color:#475569;'>🔒 <b>Privacidade:</b> sua chave é salva <b>apenas localmente</b> "
            "nas preferências deste computador e nunca é gravada na pasta <code>database/</code> nem enviada ao Git.</span>"
        )
        self.rotulo_instrucoes.setWordWrap(True)
        self.rotulo_instrucoes.setStyleSheet(
            "background-color: #f8fafc; border: 1px solid #cbd5e1; "
            "border-radius: 6px; padding: 10px; color: #1e293b;"
        )
        layout.addWidget(self.rotulo_instrucoes)

        linha_portal = QHBoxLayout()
        self.btn_abrir_portal = QPushButton("Abrir Portal do Azure (Criar Azure Maps) ↗")
        self.btn_abrir_portal.setStyleSheet("font-weight: bold; padding: 6px 12px;")
        self.btn_abrir_portal.clicked.connect(self._ao_clicar_abrir_portal)
        linha_portal.addWidget(self.btn_abrir_portal)
        linha_portal.addStretch()
        layout.addLayout(linha_portal)

        layout.addWidget(QLabel("<b>Chave Primária (Subscription Key / Primary Key):</b>"))
        self.campo_chave = QLineEdit(chave_atual)
        self.campo_chave.setEchoMode(QLineEdit.EchoMode.Password)
        self.campo_chave.setPlaceholderText("Cole aqui sua Primary Key do Azure Maps...")
        self.campo_chave.textChanged.connect(self._atualizar_estado_salvar)
        layout.addWidget(self.campo_chave)

        self.chk_mostrar_chave = QCheckBox("Mostrar chave")
        self.chk_mostrar_chave.toggled.connect(self._ao_alternar_visibilidade_chave)
        layout.addWidget(self.chk_mostrar_chave)

        rodape = QHBoxLayout()
        self.btn_limpar = QPushButton("Desconectar / Limpar Chave")
        self.btn_limpar.setStyleSheet("color: #b91c1c;")
        self.btn_limpar.setVisible(bool(chave_atual.strip()))
        self.btn_limpar.clicked.connect(self._ao_clicar_limpar)
        rodape.addWidget(self.btn_limpar)

        rodape.addStretch()

        self.btn_cancelar = QPushButton("Cancelar")
        self.btn_cancelar.clicked.connect(self.reject)
        rodape.addWidget(self.btn_cancelar)

        self.btn_salvar = QPushButton("Salvar e Ativar Satélite")
        self.btn_salvar.setDefault(True)
        self.btn_salvar.setStyleSheet("font-weight: bold; padding: 6px 14px;")
        self.btn_salvar.clicked.connect(self._ao_clicar_salvar)
        rodape.addWidget(self.btn_salvar)
        layout.addLayout(rodape)

        self._atualizar_estado_salvar()

    def _ao_clicar_abrir_portal(self) -> None:
        self._abridor_url(URL_PORTAL_AZURE_MAPS)

    def _ao_alternar_visibilidade_chave(self, mostrar: bool) -> None:
        self.campo_chave.setEchoMode(
            QLineEdit.EchoMode.Normal if mostrar else QLineEdit.EchoMode.Password
        )

    def _atualizar_estado_salvar(self) -> None:
        self.btn_salvar.setEnabled(bool(self.campo_chave.text().strip()))

    def _ao_clicar_salvar(self) -> None:
        self.chave_informada = self.campo_chave.text().strip()
        self.chave_limpa = False
        self.accept()

    def _ao_clicar_limpar(self) -> None:
        self.chave_informada = ""
        self.chave_limpa = True
        self.accept()
