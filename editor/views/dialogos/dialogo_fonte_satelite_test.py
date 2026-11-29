# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para DialogoConfigurarFonteSatelite (Bing, Esri e URL Customizada)."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QDialog

from editor.core.provedor_tiles_satelite import (
    TEMPLATE_PADRAO_BING_AERIAL,
    TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY,
)
from editor.views.dialogos.dialogo_fonte_satelite import (
    OPCAO_PROVEDOR_BING,
    OPCAO_PROVEDOR_CUSTOM,
    OPCAO_PROVEDOR_ESRI,
    DialogoConfigurarFonteSatelite,
)


def test_dialogo_inicia_com_bing_permite_trocar_para_esri_ou_url_customizada(
    qtbot: Any,
) -> None:
    dlg = DialogoConfigurarFonteSatelite(url_atual="")
    qtbot.addWidget(dlg)
    dlg.show()

    # 1. Inicia com Bing Aerial selecionado como padrão de fábrica
    assert dlg.combo_provedor.currentData() == OPCAO_PROVEDOR_BING
    assert dlg.campo_url.text() == TEMPLATE_PADRAO_BING_AERIAL
    assert dlg.btn_salvar.isEnabled() is True
    assert dlg.btn_restaurar_padrao.isEnabled() is False
    assert dlg.rotulo_erro_validacao.isHidden() is True

    # 2. Trocar no combo para Esri World Imagery atualiza imediatamente a URL exibida
    idx_esri = dlg.combo_provedor.findData(OPCAO_PROVEDOR_ESRI)
    dlg.combo_provedor.setCurrentIndex(idx_esri)
    assert dlg.campo_url.text() == TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY
    assert dlg.btn_restaurar_padrao.isEnabled() is True

    # 3. Selecionar Custom ou digitar URL própria sincroniza combo_provedor e valida HTTP/HTTPS
    idx_custom = dlg.combo_provedor.findData(OPCAO_PROVEDOR_CUSTOM)
    dlg.combo_provedor.setCurrentIndex(idx_custom)

    dlg.campo_url.setText("file:///home/user/drone/{z}/{x}/{y}.png")
    assert dlg.combo_provedor.currentData() == OPCAO_PROVEDOR_CUSTOM
    assert dlg.btn_salvar.isEnabled() is False
    assert dlg.rotulo_erro_validacao.isHidden() is False

    url_drone = "http://127.0.0.1:8000/ortofoto/{z}/{x}/{y}.png"
    dlg.campo_url.setText(f"  {url_drone}  ")
    assert dlg.combo_provedor.currentData() == OPCAO_PROVEDOR_CUSTOM
    assert dlg.btn_salvar.isEnabled() is True
    assert dlg.rotulo_erro_validacao.isHidden() is True

    dlg.btn_salvar.click()
    assert dlg.result() == QDialog.DialogCode.Accepted
    assert dlg.url_informada == url_drone
    assert dlg.restaurou_padrao_bing is False


def test_dialogo_abre_com_esri_ou_custom_e_restaura_padrao_bing(qtbot: Any) -> None:
    dlg_esri = DialogoConfigurarFonteSatelite(url_atual=TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY)
    qtbot.addWidget(dlg_esri)
    dlg_esri.show()
    assert dlg_esri.combo_provedor.currentData() == OPCAO_PROVEDOR_ESRI
    assert dlg_esri.btn_restaurar_padrao.isEnabled() is True

    # Trocar no combo de volta para Bing ou clicar em Restaurar Padrão volta ao Bing Aerial
    idx_bing = dlg_esri.combo_provedor.findData(OPCAO_PROVEDOR_BING)
    dlg_esri.combo_provedor.setCurrentIndex(idx_bing)
    assert dlg_esri.campo_url.text() == TEMPLATE_PADRAO_BING_AERIAL
    assert dlg_esri.btn_restaurar_padrao.isEnabled() is False

    dlg_custom = DialogoConfigurarFonteSatelite(
        url_atual="https://tiles.exemplo.org/{z}/{x}/{tms_y}.png"
    )
    qtbot.addWidget(dlg_custom)
    assert dlg_custom.combo_provedor.currentData() == OPCAO_PROVEDOR_CUSTOM
    dlg_custom.campo_url.setText(TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY)
    assert dlg_custom.combo_provedor.currentData() == OPCAO_PROVEDOR_ESRI
    dlg_custom.campo_url.setText(TEMPLATE_PADRAO_BING_AERIAL)
    assert dlg_custom.combo_provedor.currentData() == OPCAO_PROVEDOR_BING

    dlg_custom.campo_url.setText("https://tiles.exemplo.org/{z}/{x}/{y}.png")
    dlg_custom.btn_restaurar_padrao.click()
    assert dlg_custom.campo_url.text() == TEMPLATE_PADRAO_BING_AERIAL
    dlg_custom.btn_salvar.click()
    assert dlg_custom.result() == QDialog.DialogCode.Accepted
    assert dlg_custom.restaurou_padrao_bing is True

    dlg_cancel = DialogoConfigurarFonteSatelite(url_atual=TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY)
    qtbot.addWidget(dlg_cancel)
    dlg_cancel.btn_cancelar.click()
    assert dlg_cancel.result() == QDialog.DialogCode.Rejected
