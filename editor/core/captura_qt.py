# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Interceptador nativo de mensagens da camada C++ do Qt (`qInstallMessageHandler`).
Encaminha `QtCriticalMsg` e `QtFatalMsg` para `logger.error`/`logger.critical` (disparando
eventos no Sentry com diário anexado e detecção no Robô Caótico) e `QtWarningMsg` para
`logger.warning` (apenas breadcrumb, sem abrir issue de erro).
"""

import threading
from typing import Any

from PySide6.QtCore import QtMsgType, qInstallMessageHandler

from editor.core.registro_log import obter_logger

_estado_thread = threading.local()
_handler_anterior: Any = None
_instalado: bool = False


def processar_mensagem_qt(tipo: QtMsgType, contexto: Any, mensagem: str) -> None:
    """Processa uma mensagem emitida pelo runtime C++ do Qt com guarda anti-reentrância."""
    _ = contexto
    if getattr(_estado_thread, "em_processamento", False):
        return
    _estado_thread.em_processamento = True
    try:
        logger_qt = obter_logger("qt")
        texto = str(mensagem).strip()
        if tipo == QtMsgType.QtFatalMsg:
            logger_qt.critical("[Qt Fatal] %s", texto)
        elif tipo == QtMsgType.QtCriticalMsg:
            logger_qt.error("[Qt Critical] %s", texto)
        elif tipo == QtMsgType.QtWarningMsg:
            logger_qt.warning("[Qt Warning] %s", texto)
    finally:
        _estado_thread.em_processamento = False


def instalar_captura_mensagens_qt() -> bool:
    """Instala de forma idempotente o manipulador global de mensagens Qt."""
    global _handler_anterior, _instalado
    if _instalado:
        return True
    _handler_anterior = qInstallMessageHandler(processar_mensagem_qt)
    _instalado = True
    return True


def restaurar_captura_mensagens_qt() -> None:
    """Restaura o manipulador de mensagens Qt anterior, caso tenha sido instalado."""
    global _handler_anterior, _instalado
    if not _instalado:
        return
    qInstallMessageHandler(_handler_anterior)
    _handler_anterior = None
    _instalado = False
