# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para DialogoConfigurarFonteSatelite (zero mocks/monkeypatch)."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QDialog

from editor.core.provedor_tiles_satelite import TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY
from editor.views.dialogos.dialogo_fonte_satelite import DialogoConfigurarFonteSatelite


def test_dialogo_inicia_pre_preenchido_com_esri_valida_http_e_salva_drone(
    qtbot: Any,
) -> None:
    dlg = DialogoConfigurarFonteSatelite(url_atual="")
    qtbot.addWidget(dlg)
    dlg.show()

    # 1. Inicia pré-preenchido com a URL padrão do Esri World Imagery para transparência total
    assert dlg.campo_url.text() == TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY
    assert "Esri World Imagery" in dlg.rotulo_instrucoes.text()
    assert dlg.btn_salvar.isEnabled() is True
    assert dlg.btn_restaurar_padrao.isEnabled() is False
    assert dlg.rotulo_erro_validacao.isHidden() is True

    # 2. Rejeita esquemas fora de http/https (ex.: file://) ou sem placeholders obrigatórios
    dlg.campo_url.setText("file:///home/user/drone/{z}/{x}/{y}.png")
    assert dlg.btn_salvar.isEnabled() is False
    assert dlg.rotulo_erro_validacao.isHidden() is False
    assert "http://" in dlg.rotulo_erro_validacao.text()

    dlg.campo_url.setText("http://127.0.0.1:8000/sem_placeholders.png")
    assert dlg.btn_salvar.isEnabled() is False
    assert dlg.rotulo_erro_validacao.isHidden() is False

    # 3. Aceita servidor HTTP local de drone com {z}/{x}/{y} ou {tms_y}
    url_drone = "http://127.0.0.1:8000/ortofoto/{z}/{x}/{y}.png"
    dlg.campo_url.setText(f"  {url_drone}  ")
    assert dlg.btn_salvar.isEnabled() is True
    assert dlg.btn_restaurar_padrao.isEnabled() is True
    assert dlg.rotulo_erro_validacao.isHidden() is True

    dlg.btn_salvar.click()
    assert dlg.result() == QDialog.DialogCode.Accepted
    assert dlg.url_informada == url_drone
    assert dlg.restaurou_padrao_esri is False


def test_dialogo_permite_restaurar_padrao_esri_ou_cancelar(qtbot: Any) -> None:
    url_custom = "https://tiles.exemplo.org/{z}/{x}/{tms_y}.png"
    dlg = DialogoConfigurarFonteSatelite(url_atual=url_custom)
    qtbot.addWidget(dlg)
    dlg.show()

    assert dlg.campo_url.text() == url_custom
    assert dlg.btn_restaurar_padrao.isEnabled() is True

    # Clicar em Restaurar Padrão preenche a URL oficial da Esri e desabilita o próprio botão
    dlg.btn_restaurar_padrao.click()
    assert dlg.campo_url.text() == TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY
    assert dlg.btn_restaurar_padrao.isEnabled() is False
    dlg.btn_salvar.click()
    assert dlg.result() == QDialog.DialogCode.Accepted
    assert dlg.url_informada == TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY
    assert dlg.restaurou_padrao_esri is True

    # Cancelar não confirma alteração
    dlg_cancel = DialogoConfigurarFonteSatelite(url_atual=url_custom)
    qtbot.addWidget(dlg_cancel)
    dlg_cancel.btn_cancelar.click()
    assert dlg_cancel.result() == QDialog.DialogCode.Rejected
