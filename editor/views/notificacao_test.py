# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import pytest
from PySide6.QtCore import Qt

from editor.views.notificacao import NotificacaoToast


def test_notificacao_exibe_texto_corretamente(qtbot):
    mensagem = "Teste de Notificação"
    toast = NotificacaoToast(mensagem)
    qtbot.addWidget(toast)
    toast.show()

    assert toast.label_texto.text() == mensagem


def test_notificacao_possui_estilo_correto(qtbot):
    toast = NotificacaoToast("Sucesso")
    qtbot.addWidget(toast)

    # Verifica se tem transparência e sem bordas de janela
    assert toast.windowFlags() & Qt.WindowType.FramelessWindowHint
    assert toast.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)


def test_notificacao_auto_destruicao(qtbot):
    # Diminuímos o timeout para o teste ser mais rápido se possível,
    # ou apenas verificamos se o timer está rodando
    toast = NotificacaoToast("Auto-close", timeout_ms=100)
    qtbot.addWidget(toast)
    toast.show()

    # Aguarda o timeout (100ms) + animação (500ms) + margem
    qtbot.wait(1000)

    # Como WA_DeleteOnClose está ativo, o objeto C++ deve ter sido deletado.
    # Tentar acessar qualquer método dele deve gerar um RuntimeError.
    with pytest.raises(RuntimeError):
        toast.isVisible()


def test_notificacao_animacao_vinculada_ao_toast_e_interrompida_ao_fechar(qtbot):
    """
    Garante que QPropertyAnimation de fade-out possui parent=toast e que o fechamento
    antecipa a parada do timer/animação sem deixar objetos órfãos em C++.
    """
    import shiboken6
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication

    toast = NotificacaoToast("Fade Seguro", timeout_ms=5000)
    qtbot.addWidget(toast)
    toast.show()
    toast.fechar_com_animacao()

    assert toast.animacao is not None
    assert toast.animacao.parent() is toast
    anim = toast.animacao

    toast.close()
    QCoreApplication.sendPostedEvents(None, int(QEvent.Type.DeferredDelete))
    QApplication.processEvents()

    assert not shiboken6.isValid(toast)
    assert not shiboken6.isValid(anim)


def test_notificacao_posicionar_no_canto_com_e_sem_pai(qtbot):
    """Garante que posicionar_no_canto posiciona no canto inferior direito e ignora pai None."""
    from PySide6.QtCore import QPoint
    from PySide6.QtWidgets import QWidget

    toast = NotificacaoToast("Posição", timeout_ms=5000)
    qtbot.addWidget(toast)
    pos_inicial = toast.pos()
    toast.posicionar_no_canto(None)
    assert toast.pos() == pos_inicial

    pai = QWidget()
    pai.resize(400, 300)
    qtbot.addWidget(pai)
    toast.posicionar_no_canto(pai)
    ponto_base = pai.mapToGlobal(QPoint(pai.width(), pai.height()))
    esperado = QPoint(
        ponto_base.x() - toast.size().width() - 20,
        ponto_base.y() - toast.size().height() - 20,
    )
    assert toast.pos() == esperado
    toast.close()
