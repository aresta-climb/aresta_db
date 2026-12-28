# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path

from PIL import Image
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from scripts.editar_imagens import MainWindow


def test_script_pode_ser_importado_e_instancia_janela(qtbot, tmp_path: Path) -> None:
    (tmp_path / "imagens").mkdir(parents=True, exist_ok=True)
    window = MainWindow(str(tmp_path))
    qtbot.addWidget(window)
    assert window.windowTitle().startswith("ARESTA Batch Image Editor")
    assert window.widget is not None

    # Sem alterações não salvas, close() aceita imediatamente sem diálogo modal
    window.show()
    window.close()
    assert window.isVisible() is False


def test_close_event_pergunta_com_alteracoes_nao_salvas_recusa_e_aceita(
    qtbot, tmp_path: Path
) -> None:
    pasta_imgs = tmp_path / "imagens"
    pasta_imgs.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), color="blue").save(pasta_imgs / "foto.webp", format="WEBP")

    window = MainWindow(str(tmp_path))
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)

    # Marca imagem como modificada pela interface pública do widget
    window.widget.mark_modified()
    assert any(s.is_modified for s in window.widget.states.values())

    def _clicar_botao(botao: QMessageBox.StandardButton) -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, QMessageBox):
            btn = modal.button(botao)
            if btn is not None:
                btn.click()

    # 1. Clicar em Não mantém a janela aberta (event.ignore())
    QTimer.singleShot(20, lambda: _clicar_botao(QMessageBox.StandardButton.No))
    window.close()
    assert window.isVisible() is True

    # 2. Clicar em Sim fecha a janela (event.accept())
    QTimer.singleShot(20, lambda: _clicar_botao(QMessageBox.StandardButton.Yes))
    window.close()
    assert window.isVisible() is False
