# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from editor.core.cliente_auth_supabase import (
    ErroAutenticacaoSupabase,
    eh_erro_rede_offline,
)
from editor.core.configuracao_canal import obter_configuracao_canal
from editor.core.registro_log import obter_logger
from editor.core.telemetria import registrar_falha_externa, reportar_erro

logger = obter_logger("views.portao_exclusao")


class ResultadoPortaoExclusao(Enum):
    """Resultado explícito escolhido pelo usuário no portão bloqueante de carência."""

    FECHOU = "fechou"
    CANCELOU_EXCLUSAO = "cancelou_exclusao"
    SAIU_DA_CONTA = "saiu_da_conta"


def formatar_data_exclusao_local(exclusao_agendada_em: str) -> str:
    """
    Faz parse *Fail-Fast* de um timestamp ISO-8601 com fuso horário (UTC/offset) e formata
    no fuso horário local do sistema operacional como `DD/MM/AAAA às HH:MM`.
    """
    texto = exclusao_agendada_em.strip()
    if not texto:
        raise ValueError("Timestamp exclusao_agendada_em não pode estar vazio.")
    normalizado = f"{texto[:-1]}+00:00" if texto.endswith(("Z", "z")) else texto
    dt = datetime.fromisoformat(normalizado)
    if dt.tzinfo is None:
        raise ValueError(f"Timestamp exclusao_agendada_em sem fuso horário explícito: {texto!r}")
    dt_local = dt.astimezone()
    return f"{dt_local:%d/%m/%Y} às {dt_local:%H:%M}"


class TarefaCancelarExclusao(QThread):
    """Invoca `cancelar_exclusao_minha_conta` em segundo plano sem bloquear a UI."""

    concluido = Signal()
    erro = Signal(Exception)

    def __init__(
        self,
        cliente_auth: Any,
        jwt_supabase: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._cliente_auth = cliente_auth
        self._jwt_supabase = jwt_supabase

    def run(self) -> None:
        try:
            self._cliente_auth.cancelar_exclusao_minha_conta(self._jwt_supabase)
            self.concluido.emit()
        except Exception as exc:
            logger.warning("Falha ao cancelar exclusão agendada em background: %s", exc)
            self.erro.emit(exc)


class DialogoContaExclusaoAgendada(QDialog):
    """
    Portão bloqueante exibido no Aresta Editor sempre que a conta autenticada estiver em
    período de carência de exclusão (7 dias). Permite reativar a conta cancelando a exclusão
    ou sair da conta preservando todos os croquis modificados locais neste computador.
    """

    def __init__(
        self,
        exclusao_agendada_em: str,
        jwt_supabase: str,
        cliente_auth: Any,
        email_usuario: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._data_formatada = formatar_data_exclusao_local(exclusao_agendada_em)
        self._jwt_supabase = jwt_supabase
        self._cliente_auth = cliente_auth
        self._email_usuario = email_usuario.strip()
        self._tarefa_cancelar: TarefaCancelarExclusao | None = None
        self.resultado: ResultadoPortaoExclusao = ResultadoPortaoExclusao.FECHOU

        config_canal = obter_configuracao_canal()
        self.setWindowIcon(QIcon(str(config_canal.obter_caminho_icone_aplicacao())))
        self.setWindowTitle("Conta agendada para exclusão")
        self.setModal(True)
        self.setMinimumWidth(460)
        self._init_ui(config_canal)

    def _init_ui(self, config_canal: Any) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(26, 24, 26, 24)

        caminho_logo = config_canal.obter_caminho_recurso("logo_splash.png")
        pixmap = QPixmap(str(caminho_logo))
        if not pixmap.isNull():
            pixmap = pixmap.scaled(
                150,
                54,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            label_logo = QLabel()
            label_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label_logo.setPixmap(pixmap)
            layout.addWidget(label_logo)

        titulo = QLabel("Sua conta está agendada para exclusão")
        titulo.setWordWrap(True)
        titulo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        titulo.setStyleSheet("font-size: 16px; font-weight: bold; color: #b02a37;")
        layout.addWidget(titulo)

        self.label_email = QLabel(self._email_usuario)
        self.label_email.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label_email.setStyleSheet("font-size: 12.5px; color: #6c757d;")
        self.label_email.setVisible(bool(self._email_usuario))
        layout.addWidget(self.label_email)

        self.label_data_prevista = QLabel(
            f"Exclusão definitiva prevista para: <b>{self._data_formatada}</b>"
        )
        self.label_data_prevista.setTextFormat(Qt.TextFormat.RichText)
        self.label_data_prevista.setWordWrap(True)
        self.label_data_prevista.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label_data_prevista.setStyleSheet(
            "background-color: #fff3cd; color: #664d03; border: 1px solid #ffecb5; "
            "border-radius: 6px; padding: 10px 12px; font-size: 13px;"
        )
        layout.addWidget(self.label_data_prevista)

        self.label_explicacao = QLabel(
            "Enquanto a exclusão estiver agendada, suas contribuições ficam ocultas e o acesso "
            "ao Aresta Editor permanece bloqueado. Se você mudou de ideia, cancele o agendamento "
            "para reativar sua conta e restaurar suas contribuições.\n\n"
            "Sair da conta desconecta apenas suas credenciais e preserva todos os croquis "
            "modificados salvos localmente neste computador."
        )
        self.label_explicacao.setWordWrap(True)
        self.label_explicacao.setStyleSheet("color: #495057; font-size: 12.5px;")
        layout.addWidget(self.label_explicacao)

        self.label_feedback = QLabel("")
        self.label_feedback.setWordWrap(True)
        self.label_feedback.setStyleSheet(
            "background-color: #f8d7da; color: #842029; border: 1px solid #f5c2c7; "
            "border-radius: 6px; padding: 8px 12px; font-size: 12.5px;"
        )
        self.label_feedback.hide()
        layout.addWidget(self.label_feedback)

        self.btn_cancelar_exclusao = QPushButton("Cancelar exclusão e voltar ao Editor")
        self.btn_cancelar_exclusao.setDefault(True)
        self.btn_cancelar_exclusao.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancelar_exclusao.setStyleSheet(
            "QPushButton { background: #198754; color: white; font-weight: bold; "
            "padding: 11px 16px; border: none; border-radius: 6px; font-size: 13.5px; }"
            "QPushButton:hover { background: #157347; }"
            "QPushButton:disabled { background: #adb5bd; color: #f8f9fa; }"
        )
        self.btn_cancelar_exclusao.clicked.connect(self.solicitar_cancelamento_exclusao)
        layout.addWidget(self.btn_cancelar_exclusao)

        self.btn_sair_conta = QPushButton("Sair da conta")
        self.btn_sair_conta.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sair_conta.setStyleSheet(
            "QPushButton { background: #f8f9fa; color: #212529; border: 1px solid #ced4da; "
            "padding: 10px 16px; border-radius: 6px; font-size: 13px; font-weight: bold; }"
            "QPushButton:hover { background: #e9ecef; }"
        )
        self.btn_sair_conta.clicked.connect(self.solicitar_saida_conta)
        layout.addWidget(self.btn_sair_conta)

    def solicitar_cancelamento_exclusao(self) -> None:
        """Dispara o cancelamento assíncrono do agendamento de exclusão em `QThread`."""
        self.label_feedback.hide()
        self.label_feedback.setText("")
        self.btn_cancelar_exclusao.setEnabled(False)
        self.btn_cancelar_exclusao.setText("Cancelando exclusão...")

        tarefa = TarefaCancelarExclusao(self._cliente_auth, self._jwt_supabase, parent=self)
        tarefa.concluido.connect(self._ao_sucesso_cancelar, Qt.ConnectionType.QueuedConnection)
        tarefa.erro.connect(self._ao_erro_cancelar, Qt.ConnectionType.QueuedConnection)
        self._tarefa_cancelar = tarefa
        tarefa.start()

    def _ao_sucesso_cancelar(self) -> None:
        self.resultado = ResultadoPortaoExclusao.CANCELOU_EXCLUSAO
        self.accept()

    def _exibir_feedback(self, mensagem: str) -> None:
        self.label_feedback.setText(mensagem)
        self.label_feedback.show()

    def _ao_erro_cancelar(self, exc: Exception) -> None:
        if (
            isinstance(exc, ErroAutenticacaoSupabase)
            and exc.codigo_status == 404
            and exc.codigo_erro == "PT404"
        ):
            self.btn_cancelar_exclusao.setEnabled(False)
            self.btn_cancelar_exclusao.setText("Conta já excluída")
            self._exibir_feedback(
                "Esta conta já foi excluída definitivamente e não pode mais ser recuperada. "
                "Clique em 'Sair da conta' para retornar à tela de login."
            )
            return

        self.btn_cancelar_exclusao.setEnabled(True)
        self.btn_cancelar_exclusao.setText("Cancelar exclusão e voltar ao Editor")

        if isinstance(exc, ErroAutenticacaoSupabase) and exc.codigo_status == 401:
            self._exibir_feedback(
                "Sua sessão expirou. Clique em 'Sair da conta' e faça login novamente para "
                "cancelar a exclusão."
            )
            return

        if eh_erro_rede_offline(exc):
            registrar_falha_externa(
                etapa="editor.portao_exclusao.cancelar",
                categoria="offline_rede",
                erro=exc,
                mensagem="Sem conexão ao tentar cancelar exclusão agendada da conta.",
            )
            self._exibir_feedback(
                "Sem conexão com a internet. Conecte-se para cancelar a exclusão da conta "
                "ou clique em 'Sair da conta'."
            )
            return

        reportar_erro(
            exc,
            etapa="editor.portao_exclusao.cancelar",
            mensagem="Falha técnica ao cancelar exclusão agendada da conta.",
            origem="interna_editor",
        )
        self._exibir_feedback(
            "Não foi possível cancelar a exclusão devido a um erro técnico no servidor. "
            "Tente novamente em instantes."
        )

    def solicitar_saida_conta(self) -> None:
        """Sinaliza saída imediata da conta para que o `ControladorAplicativo` limpe a sessão."""
        self.resultado = ResultadoPortaoExclusao.SAIU_DA_CONTA
        self.accept()

    def _desanexar_tarefa_ativa(self) -> None:
        tarefa = self._tarefa_cancelar
        if tarefa is None:
            return
        self._tarefa_cancelar = None
        tarefa.blockSignals(True)
        if tarefa.isRunning():
            tarefa.setParent(QApplication.instance())
            tarefa.finished.connect(tarefa.deleteLater)

    def done(self, result: int) -> None:
        """Desanexa a thread ativa antes de concluir o diálogo (`accept`, `reject`, Esc ou `X`)."""
        self._desanexar_tarefa_ativa()
        super().done(result)

    def closeEvent(self, event: Any) -> None:
        self._desanexar_tarefa_ativa()
        super().closeEvent(event)
