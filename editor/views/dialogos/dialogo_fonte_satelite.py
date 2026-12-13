# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Diálogo discreto para alternar entre Bing Aerial, Esri World Imagery ou URL HTTP/HTTPS."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from editor.core.provedor_tiles_satelite import (
    TEMPLATE_PADRAO_BING_AERIAL,
    TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY,
    validar_template_url_satelite,
)

OPCAO_PROVEDOR_BING = "bing"
OPCAO_PROVEDOR_ESRI = "esri"
OPCAO_PROVEDOR_CUSTOM = "custom"


class DialogoConfigurarFonteSatelite(QDialog):
    """
    Permite alternar entre `Bing Aerial` (padrão de fábrica), `Esri World Imagery` ou qualquer
    servidor `http://` / `https://` (`{q}`, `{z}/{x}/{y}` ou `{tms_y}`), mantendo a URL visível.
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
        self.setMinimumWidth(620)

        url_inicial = url_atual.strip() or TEMPLATE_PADRAO_BING_AERIAL
        self.url_informada: str = url_inicial
        self.restaurou_padrao_bing: bool = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        titulo = QLabel("<b>Fonte de Tiles do Satélite Online</b>")
        titulo.setStyleSheet("font-size: 13px; color: #0f172a;")
        layout.addWidget(titulo)

        self.rotulo_instrucoes = QLabel(
            "Escolha entre os provedores pré-integrados gratuitos (<b>Bing Aerial</b> como padrão "
            "e <b>Esri World Imagery</b> como alternativa para comparar coberturas e sombras em "
            "cada serra) ou informe uma <b>URL Customizada</b>.<br><br>"
            "Para ortomosaicos próprios (ex.: ortofoto local de drone via "
            "<code>python -m http.server 8000</code>), informe uma URL <code>http://</code> ou "
            "<code>https://</code> contendo <code>{q}</code> ou <code>{z}</code>, "
            "<code>{x}</code> e <code>{y}</code> (ou <code>{tms_y}</code>).<br><br>"
            "<span style='color:#475569;'>Os tiles são mantidos apenas em memória durante a sessão "
            "e nunca são gravados na pasta <code>database/</code> do croqui.</span>"
        )
        self.rotulo_instrucoes.setWordWrap(True)
        self.rotulo_instrucoes.setStyleSheet(
            "background-color: #f8fafc; border: 1px solid #cbd5e1; "
            "border-radius: 6px; padding: 10px; color: #1e293b;"
        )
        layout.addWidget(self.rotulo_instrucoes)

        layout.addWidget(QLabel("<b>Provedor:</b>"))
        self.combo_provedor = QComboBox()
        self.combo_provedor.addItem("Bing Aerial (Microsoft — Padrão)", OPCAO_PROVEDOR_BING)
        self.combo_provedor.addItem("Esri World Imagery (Maxar)", OPCAO_PROVEDOR_ESRI)
        self.combo_provedor.addItem("URL Customizada (HTTP/HTTPS)", OPCAO_PROVEDOR_CUSTOM)
        layout.addWidget(self.combo_provedor)

        layout.addWidget(QLabel("<b>URL de Tiles (HTTP/HTTPS):</b>"))
        self.campo_url = QLineEdit(url_inicial)
        layout.addWidget(self.campo_url)

        self.rotulo_erro_validacao = QLabel("")
        self.rotulo_erro_validacao.setWordWrap(True)
        self.rotulo_erro_validacao.setStyleSheet("color: #b91c1c; font-size: 11px;")
        self.rotulo_erro_validacao.setVisible(False)
        layout.addWidget(self.rotulo_erro_validacao)

        rodape = QHBoxLayout()
        self.btn_restaurar_padrao = QPushButton("Restaurar Padrão (Bing Aerial)")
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

        self.combo_provedor.currentIndexChanged.connect(self._ao_trocar_combo_provedor)
        self.campo_url.textChanged.connect(self._ao_alterar_url)
        self._ao_alterar_url(self.campo_url.text())

    def _ao_trocar_combo_provedor(self, _indice: int) -> None:
        opcao = str(self.combo_provedor.currentData() or "")
        if opcao == OPCAO_PROVEDOR_BING:
            self.campo_url.setText(TEMPLATE_PADRAO_BING_AERIAL)
        elif opcao == OPCAO_PROVEDOR_ESRI:
            self.campo_url.setText(TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY)
        else:
            self.campo_url.setFocus()
            self.campo_url.selectAll()

    def _ao_alterar_url(self, texto: str) -> None:
        limpo = texto.strip()
        if limpo == TEMPLATE_PADRAO_BING_AERIAL:
            alvo_combo = OPCAO_PROVEDOR_BING
        elif limpo == TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY:
            alvo_combo = OPCAO_PROVEDOR_ESRI
        else:
            alvo_combo = OPCAO_PROVEDOR_CUSTOM

        idx_alvo = self.combo_provedor.findData(alvo_combo)
        self.combo_provedor.blockSignals(True)
        self.combo_provedor.setCurrentIndex(idx_alvo)
        self.combo_provedor.blockSignals(False)

        self.btn_restaurar_padrao.setEnabled(limpo != TEMPLATE_PADRAO_BING_AERIAL)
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
        self.campo_url.setText(TEMPLATE_PADRAO_BING_AERIAL)

    def _ao_clicar_salvar(self) -> None:
        self.url_informada = validar_template_url_satelite(self.campo_url.text())
        self.restaurou_padrao_bing = self.url_informada == TEMPLATE_PADRAO_BING_AERIAL
        self.accept()
