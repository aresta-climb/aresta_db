# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Diálogo discreto para inspecionar ou customizar a URL HTTP/HTTPS de tiles do Satélite Online."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from editor.core.provedor_tiles_satelite import (
    TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY,
    validar_template_url_satelite,
)


class DialogoConfigurarFonteSatelite(QDialog):
    """
    Exibe a URL padrão pré-integrada (`Esri World Imagery`) e permite informar opcionalmente
    qualquer servidor `http://` ou `https://` de tiles (`{z}`, `{x}`, `{y}` ou `{tms_y}`) — como
    ortofotos locais de drone via `python -m http.server` — ou restaurar o padrão da Esri.
    """

    def __init__(
        self,
        *,
        url_atual: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Fonte do Satélite Online (HTTP/HTTPS)")
        self.setModal(True)
        self.setMinimumWidth(600)

        url_inicial = url_atual.strip() or TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY
        self.url_informada: str = url_inicial
        self.restaurou_padrao_esri: bool = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        titulo = QLabel("<b>Fonte de Tiles do Satélite Online</b>")
        titulo.setStyleSheet("font-size: 13px; color: #0f172a;")
        layout.addWidget(titulo)

        self.rotulo_instrucoes = QLabel(
            "Por padrão, o Editor utiliza <b>Esri World Imagery (Maxar)</b> pré-integrado e sem "
            "necessidade de chave de API.<br><br>"
            "Caso deseje testar um ortomosaico próprio (ex.: ortofoto local de drone servida via "
            "<code>python -m http.server 8000</code>), informe uma URL <code>http://</code> ou "
            "<code>https://</code> contendo <code>{z}</code>, <code>{x}</code> e "
            "<code>{y}</code> (ou <code>{tms_y}</code>).<br><br>"
            "<span style='color:#475569;'>Os tiles são exibidos apenas em memória durante a sessão "
            "e nunca são gravados na pasta <code>database/</code> do croqui.</span>"
        )
        self.rotulo_instrucoes.setWordWrap(True)
        self.rotulo_instrucoes.setStyleSheet(
            "background-color: #f8fafc; border: 1px solid #cbd5e1; "
            "border-radius: 6px; padding: 10px; color: #1e293b;"
        )
        layout.addWidget(self.rotulo_instrucoes)

        layout.addWidget(QLabel("<b>URL de Tiles (HTTP/HTTPS):</b>"))
        self.campo_url = QLineEdit(url_inicial)
        self.campo_url.textChanged.connect(self._ao_alterar_url)
        layout.addWidget(self.campo_url)

        self.rotulo_erro_validacao = QLabel("")
        self.rotulo_erro_validacao.setWordWrap(True)
        self.rotulo_erro_validacao.setStyleSheet("color: #b91c1c; font-size: 11px;")
        self.rotulo_erro_validacao.setVisible(False)
        layout.addWidget(self.rotulo_erro_validacao)

        rodape = QHBoxLayout()
        self.btn_restaurar_padrao = QPushButton("Restaurar Padrão (Esri World Imagery)")
        self.btn_restaurar_padrao.clicked.connect(self._ao_clicar_restaurar_padrao)
        rodape.addWidget(self.btn_restaurar_padrao)

        rodape.addStretch()

        self.btn_cancelar = QPushButton("Cancelar")
        self.btn_cancelar.clicked.connect(self.reject)
        rodape.addWidget(self.btn_cancelar)

        self.btn_salvar = QPushButton("Salvar Fonte")
        self.btn_salvar.setDefault(True)
        self.btn_salvar.setStyleSheet("font-weight: bold; padding: 6px 14px;")
        self.btn_salvar.clicked.connect(self._ao_clicar_salvar)
        rodape.addWidget(self.btn_salvar)
        layout.addLayout(rodape)

        self._ao_alterar_url(self.campo_url.text())

    def _ao_alterar_url(self, texto: str) -> None:
        limpo = texto.strip()
        self.btn_restaurar_padrao.setEnabled(limpo != TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY)
        try:
            validar_template_url_satelite(limpo)
            self.rotulo_erro_validacao.setText("")
            self.rotulo_erro_validacao.setVisible(False)
            self.btn_salvar.setEnabled(True)
        except ValueError as erro:
            self.rotulo_erro_validacao.setText(str(erro))
            self.rotulo_erro_validacao.setVisible(True)
            self.btn_salvar.setEnabled(False)

    def _ao_clicar_restaurar_padrao(self) -> None:
        self.campo_url.setText(TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY)

    def _ao_clicar_salvar(self) -> None:
        self.url_informada = validar_template_url_satelite(self.campo_url.text())
        self.restaurou_padrao_esri = self.url_informada == TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY
        self.accept()
