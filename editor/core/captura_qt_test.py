# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import logging

from PySide6.QtCore import QtMsgType

from editor.core.captura_qt import (
    instalar_captura_mensagens_qt,
    processar_mensagem_qt,
    restaurar_captura_mensagens_qt,
)
from editor.core.registro_log import obter_logger


class _CapturadorLogQt(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.registros: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.registros.append(record)


def test_processar_mensagem_qt_roteia_niveis_corretamente() -> None:
    capturador = _CapturadorLogQt()
    logger_raiz = obter_logger()
    logger_raiz.addHandler(capturador)
    try:
        processar_mensagem_qt(QtMsgType.QtDebugMsg, None, "debug qt")
        processar_mensagem_qt(QtMsgType.QtInfoMsg, None, "info qt")
        processar_mensagem_qt(QtMsgType.QtWarningMsg, None, "QPainter warning")
        processar_mensagem_qt(QtMsgType.QtCriticalMsg, None, "QObject thread affinity error")
        processar_mensagem_qt(QtMsgType.QtFatalMsg, None, "Qt fatal crash")
    finally:
        logger_raiz.removeHandler(capturador)

    niveis = [(r.levelno, r.getMessage()) for r in capturador.registros]
    assert (logging.WARNING, "[Qt Warning] QPainter warning") in niveis
    assert (logging.ERROR, "[Qt Critical] QObject thread affinity error") in niveis
    assert (logging.CRITICAL, "[Qt Fatal] Qt fatal crash") in niveis
    # Debug/Info do Qt não poluem o logger INFO
    assert all("debug qt" not in msg and "info qt" not in msg for _, msg in niveis)


def test_processar_mensagem_qt_protege_contra_reentrancia() -> None:
    chamadas: list[str] = []

    class _HandlerReentrante(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            chamadas.append(record.getMessage())
            # Dispara recursivamente uma segunda mensagem Qt dentro do emit
            processar_mensagem_qt(QtMsgType.QtCriticalMsg, None, "mensagem recursiva")

    handler = _HandlerReentrante()
    logger_raiz = obter_logger()
    logger_raiz.addHandler(handler)
    try:
        processar_mensagem_qt(QtMsgType.QtCriticalMsg, None, "mensagem raiz")
    finally:
        logger_raiz.removeHandler(handler)

    assert chamadas == ["[Qt Critical] mensagem raiz"]


def test_instalar_e_restaurar_captura_mensagens_qt() -> None:
    try:
        assert instalar_captura_mensagens_qt() is True
        # Chamada idempotente não empilha handlers duplicados
        assert instalar_captura_mensagens_qt() is True
    finally:
        restaurar_captura_mensagens_qt()
        # Restaurar novamente quando inativo é seguro (no-op)
        restaurar_captura_mensagens_qt()
