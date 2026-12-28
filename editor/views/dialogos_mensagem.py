# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Funil centralizado e obrigatório de diálogos modais (`QMessageBox`) do Editor Aresta.
Garante que todo erro exibido ao usuário seja classificado, registrado em log e reportado
ao Sentry (como Issue com diário se interno, ou métrica + breadcrumb se externo/ambiental),
enquanto avisos e informações alimentam apenas breadcrumbs sem gerar ruído de issues.
"""

from collections.abc import Callable
from typing import Any, Literal

from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from editor.core.registro_log import obter_logger
from editor.core.telemetria import (
    registrar_falha_externa,
    reportar_erro,
    sanitizar_texto_caminhos,
)
from editor.views.dialogos_sistema import obter_provedor_dialogos_sistema_customizado

BotaoPadrao = QMessageBox.StandardButton


def copiar_texto_area_transferencia(texto: str) -> None:
    """Copia `texto` para a área de transferência do sistema operacional quando há QApplication."""
    app = QApplication.instance()
    if app:
        QApplication.clipboard().setText(texto)


def criar_caixa_mensagem_detalhada(
    pai: QWidget | None,
    *,
    titulo: str,
    texto: str,
    texto_informativo: str = "",
    detalhes_tecnicos: str = "",
) -> QMessageBox:
    """
    Constrói uma caixa modal `QMessageBox` crítica com seção expansível sanitizada
    e botão dedicado para copiar detalhes técnicos.
    """
    dialogo = QMessageBox(pai)
    dialogo.setIcon(QMessageBox.Icon.Critical)
    dialogo.setWindowTitle(titulo)
    dialogo.setText(texto)
    if texto_informativo:
        dialogo.setInformativeText(texto_informativo)

    detalhes_sanitizados = sanitizar_texto_caminhos(detalhes_tecnicos)
    if detalhes_sanitizados:
        dialogo.setDetailedText(detalhes_sanitizados)

    botao_fechar = dialogo.addButton("Fechar", QMessageBox.ButtonRole.RejectRole)
    if detalhes_sanitizados:
        botao_copiar = dialogo.addButton("Copiar Detalhes", QMessageBox.ButtonRole.ActionRole)
        botao_copiar.clicked.connect(lambda: copiar_texto_area_transferencia(detalhes_sanitizados))
    dialogo.setDefaultButton(botao_fechar)
    return dialogo


def exibir_erro(
    pai: QWidget | None,
    titulo: str,
    mensagem: str,
    *,
    etapa: str,
    erro: BaseException | str | None = None,
    origem: Literal["auto", "interna_editor", "externa_ambiental"] = "auto",
    arquivo_externo: bool = False,
    id_croqui: str = "",
    contexto_extra: dict[str, Any] | None = None,
    fatal: bool = False,
    aguardar_envio: bool = False,
    ja_reportado: bool = False,
    executor: Callable[[QWidget | None, str, str], Any] | None = None,
) -> Any:
    """
    Reporta o erro pelo funil unificado de observabilidade e exibe o diálogo modal crítico.
    Quando `ja_reportado=True`, apenas exibe o diálogo pois a exceção original com stacktrace
    já foi reportada anteriormente (ex.: em um worker de background).
    """
    if not ja_reportado:
        reportar_erro(
            erro if erro is not None else mensagem,
            etapa=etapa,
            mensagem=mensagem,
            id_croqui=id_croqui,
            contexto_extra=contexto_extra,
            origem=origem,
            arquivo_externo=arquivo_externo,
            fatal=fatal,
            aguardar_envio=aguardar_envio,
        )
    if executor is not None:
        return executor(pai, titulo, mensagem)
    provedor = obter_provedor_dialogos_sistema_customizado()
    if provedor is not None:
        return provedor.exibir_erro(pai, titulo, mensagem)
    return QMessageBox.critical(pai, titulo, mensagem)


def exibir_aviso(
    pai: QWidget | None,
    titulo: str,
    mensagem: str,
    *,
    etapa: str = "",
    categoria_externa: str | None = None,
    erro: BaseException | str | None = None,
    contexto_extra: dict[str, Any] | None = None,
    botoes: QMessageBox.StandardButton | None = None,
    botao_padrao: QMessageBox.StandardButton | None = None,
    executor: Callable[..., Any] | None = None,
) -> Any:
    """
    Registra aviso operacional como breadcrumb WARNING (e métrica de contagem se `categoria_externa`
    for informada) e exibe o diálogo modal de aviso sem abrir Issue no Sentry.
    """
    if categoria_externa is not None:
        registrar_falha_externa(
            etapa=etapa or "aviso_ui",
            categoria=categoria_externa,
            erro=erro,
            contexto=contexto_extra,
            mensagem=f"[{titulo}] {mensagem}",
        )
    else:
        obter_logger(etapa or "ui").warning("[%s] %s", titulo, mensagem)

    if executor is not None:
        return executor(pai, titulo, mensagem)
    provedor = obter_provedor_dialogos_sistema_customizado()
    if provedor is not None:
        return provedor.exibir_aviso(
            pai, titulo, mensagem, botoes=botoes, botao_padrao=botao_padrao
        )
    if botoes is not None and botao_padrao is not None:
        return QMessageBox.warning(pai, titulo, mensagem, botoes, botao_padrao)
    if botoes is not None:
        return QMessageBox.warning(pai, titulo, mensagem, botoes)
    return QMessageBox.warning(pai, titulo, mensagem)


def exibir_informacao(
    pai: QWidget | None,
    titulo: str,
    mensagem: str,
    *,
    etapa: str = "",
    executor: Callable[[QWidget | None, str, str], Any] | None = None,
) -> Any:
    """Registra breadcrumb INFO e exibe diálogo informativo."""
    obter_logger(etapa or "ui").info("[%s] %s", titulo, mensagem)
    if executor is not None:
        return executor(pai, titulo, mensagem)
    provedor = obter_provedor_dialogos_sistema_customizado()
    if provedor is not None:
        return provedor.exibir_informacao(pai, titulo, mensagem)
    return QMessageBox.information(pai, titulo, mensagem)


def confirmar_acao(
    pai: QWidget | None,
    titulo: str,
    mensagem: str,
    *,
    botoes: QMessageBox.StandardButton = (
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
    ),
    botao_padrao: QMessageBox.StandardButton = QMessageBox.StandardButton.NoButton,
    executor: Callable[..., Any] | None = None,
) -> Any:
    """Exibe diálogo de confirmação interativa (`QMessageBox.question`)."""
    if executor is not None:
        return executor(pai, titulo, mensagem, botoes, botao_padrao)
    provedor = obter_provedor_dialogos_sistema_customizado()
    if provedor is not None:
        return provedor.confirmar_acao(
            pai, titulo, mensagem, botoes=botoes, botao_padrao=botao_padrao
        )
    return QMessageBox.question(pai, titulo, mensagem, botoes, botao_padrao)
