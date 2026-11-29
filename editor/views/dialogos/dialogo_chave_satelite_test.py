# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para DialogoConfigurarSateliteAzure."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QLineEdit

from editor.views.dialogos.dialogo_chave_satelite import (
    URL_PORTAL_AZURE_MAPS,
    DialogoConfigurarSateliteAzure,
)


def test_instrucoes_passo_a_passo_portal_mostrar_chave_e_salvar(qtbot: Any) -> None:
    urls_abertas: list[str] = []
    dlg = DialogoConfigurarSateliteAzure(
        chave_atual="",
        abridor_url=lambda url: urls_abertas.append(url),
    )
    qtbot.addWidget(dlg)
    dlg.show()

    # 1. Exibe instruções completas de como criar/conectar conta Azure Maps e obter Primary Key
    texto_instrucoes = dlg.rotulo_instrucoes.text()
    assert "Azure Maps" in texto_instrucoes
    assert "Autenticação" in texto_instrucoes
    assert "Primary Key" in texto_instrucoes
    assert "localmente" in texto_instrucoes.lower()
    assert dlg.btn_limpar.isHidden() is True

    # 2. Botão para abrir o portal do Azure aciona a URL oficial de criação do recurso
    dlg.btn_abrir_portal.click()
    assert urls_abertas == [URL_PORTAL_AZURE_MAPS]

    # 3. Campo inicia oculto (Password), botão Salvar inicia desabilitado para vazio/espaços
    assert dlg.campo_chave.echoMode() == QLineEdit.EchoMode.Password
    assert dlg.btn_salvar.isEnabled() is False
    dlg.campo_chave.setText("   ")
    assert dlg.btn_salvar.isEnabled() is False

    # 4. Alternar "Mostrar chave" revela e oculta os caracteres
    dlg.chk_mostrar_chave.setChecked(True)
    assert dlg.campo_chave.echoMode() == QLineEdit.EchoMode.Normal
    dlg.chk_mostrar_chave.setChecked(False)
    assert dlg.campo_chave.echoMode() == QLineEdit.EchoMode.Password

    # 5. Informar chave válida habilita Salvar, faz strip() e aceita o diálogo
    dlg.campo_chave.setText("  CHAVE_PRIMARIA_AZURE_123  ")
    assert dlg.btn_salvar.isEnabled() is True
    dlg.btn_salvar.click()
    assert dlg.result() == QDialog.DialogCode.Accepted
    assert dlg.chave_informada == "CHAVE_PRIMARIA_AZURE_123"
    assert dlg.chave_limpa is False


def test_reabrir_com_chave_existente_permite_limpar_ou_cancelar(
    qtbot: Any,
    monkeypatch: Any,
) -> None:
    # Cobre também o abridor padrão QDesktopServices.openUrl sem abrir navegador do sistema
    urls_qt: list[str] = []
    from PySide6.QtGui import QDesktopServices

    def _registrar_url_qt(qurl: Any) -> bool:
        urls_qt.append(qurl.toString())
        return True

    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(_registrar_url_qt))

    dlg_cancel = DialogoConfigurarSateliteAzure(chave_atual="CHAVE_ATUAL_XYZ")
    qtbot.addWidget(dlg_cancel)
    dlg_cancel.show()
    assert dlg_cancel.campo_chave.text() == "CHAVE_ATUAL_XYZ"
    assert dlg_cancel.btn_limpar.isHidden() is False
    dlg_cancel.btn_abrir_portal.click()
    assert urls_qt == [URL_PORTAL_AZURE_MAPS]

    dlg_cancel.btn_cancelar.click()
    assert dlg_cancel.result() == QDialog.DialogCode.Rejected
    assert dlg_cancel.chave_limpa is False

    # Limpar chave existente marca chave_limpa=True, zera chave_informada e aceita via exec()
    dlg_limpar = DialogoConfigurarSateliteAzure(chave_atual="CHAVE_ATUAL_XYZ")
    qtbot.addWidget(dlg_limpar)
    QTimer.singleShot(10, dlg_limpar.btn_limpar.click)
    codigo = dlg_limpar.exec()
    assert codigo == QDialog.DialogCode.Accepted
    assert dlg_limpar.chave_informada == ""
    assert dlg_limpar.chave_limpa is True
