# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import sys
import threading
import time
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import (
    QRegularExpression,
    QSize,
    Qt,
    QThread,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QIcon,
    QPixmap,
    QRegularExpressionValidator,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from editor.core.cliente_auth_supabase import (
    IDIOMA_PREFERIDO_EDITOR,
    ClienteAuthSupabase,
    ErroAutenticacaoSupabase,
    ErroContaBloqueadaEditor,
)
from editor.core.gerenciador_sessao import SessaoUsuario, normalizar_exclusao_agendada_em
from editor.core.registro_log import obter_logger
from editor.core.servidor_oauth_callback import ServidorCallbackOAuth
from editor.plataforma import (
    aplicar_icone_janela_nativa,
    configurar_presenca_barra_de_tarefas,
)
from editor.views.dialogos.dialogo_perfil_autor import DialogoPerfilAutor
from editor.views.dialogos_mensagem import exibir_aviso, exibir_erro
from editor.views.estilo import Icones

logger = obter_logger("views.tela_de_abertura")


class TarefaAssincrona(QThread):
    """Thread auxiliar para executar chamadas de rede sem travar a interface gráfica."""

    sucesso = Signal(object)
    erro = Signal(Exception)

    def __init__(self, funcao: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        super().__init__()
        self.funcao: Callable[..., Any] = funcao
        self.args = args
        self.kwargs = kwargs

    def run(self) -> None:
        sys.settrace(sys.gettrace() or threading.gettrace())
        self._executar_tarefa()

    def _executar_tarefa(self) -> None:
        try:
            resultado = self.funcao(*self.args, **self.kwargs)
            self.sucesso.emit(resultado)
        except Exception as e:
            logger.warning("Exceção em TarefaAssincrona encaminhada para UI: %s", e)
            self.erro.emit(e)


class TelaDeAbertura(QWidget):
    """
    Janela de abertura com barra de progresso, status e autenticação unificada.
    """

    login_concluido = Signal(object)
    login_cancelado = Signal()

    LIMITE_ENVIOS_JANELA_OTP: int = 6
    DURACAO_JANELA_OTP_SEGUNDOS: float = 60.0
    COOLDOWN_MINIMO_OTP_SEGUNDOS: int = 3

    def __init__(
        self,
        cliente_auth: ClienteAuthSupabase | None = None,
        gerenciador_sessao: Any | None = None,
        *,
        relogio: Callable[[], float] = time.time,
        ao_fechar_aplicacao: Callable[[], None] = QApplication.quit,
        configurador_barra_tarefas: Callable[[int], Any] = configurar_presenca_barra_de_tarefas,
        fabrica_gerenciador_sessao: Callable[[], Any] | None = None,
    ) -> None:
        super().__init__()
        self._relogio = relogio
        self._ao_fechar_aplicacao = ao_fechar_aplicacao
        self.cliente_auth: ClienteAuthSupabase = cliente_auth or ClienteAuthSupabase()
        if gerenciador_sessao is not None:
            self.gerenciador_sessao: Any | None = gerenciador_sessao
        else:
            try:
                if fabrica_gerenciador_sessao is not None:
                    self.gerenciador_sessao = fabrica_gerenciador_sessao()
                else:
                    from editor.core.gerenciador_sessao import GerenciadorSessao

                    self.gerenciador_sessao = GerenciadorSessao()
            except Exception as exc:
                logger.warning("Falha ao instanciar GerenciadorSessao na abertura: %s", exc)
                self.gerenciador_sessao = None
        self.servidor_oauth: ServidorCallbackOAuth | None = None
        self._email_atual: str = ""
        self._historico_envios_otp: list[float] = []
        self._segundos_reenvio: int = 0
        self._timer_reenvio = QTimer(self)
        self._timer_reenvio.timeout.connect(self._atualizar_contador_reenvio)
        self._drag_pos: Any | None = None
        self._callback_atualizar: Callable[[], None] | None = None
        self._tarefas_ativas: list[
            tuple[TarefaAssincrona, Callable[[Any], None], Callable[[Exception], None]]
        ] = []

        from editor.core.configuracao_canal import obter_configuracao_canal

        self.config_canal = obter_configuracao_canal()
        self.setWindowTitle(self.config_canal.nome_aplicativo)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(450, 650)

        caminho_logo_janela = self.config_canal.obter_caminho_icone_aplicacao()
        self._caminho_icone_janela = caminho_logo_janela
        configurador_barra_tarefas(int(self.winId()))
        self.setWindowIcon(QIcon(str(caminho_logo_janela)))
        self.init_ui()

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        aplicar_icone_janela_nativa(int(self.winId()), self._caminho_icone_janela)

    def init_ui(self) -> None:
        layout = QVBoxLayout()
        layout.setContentsMargins(20, 20, 20, 20)
        self.setLayout(layout)

        # Container principal com bordas arredondadas e fundo branco
        self.container = QWidget()
        self.container.setObjectName("container")
        self.container.setStyleSheet("""
            #container {
                background-color: #ffffff;
                border-radius: 15px;
                border: 1px solid #dee2e6;
            }
        """)
        container_layout = QVBoxLayout(self.container)
        container_layout.setContentsMargins(30, 25, 30, 25)
        layout.addWidget(self.container)

        # Botão de fechar no canto superior direito
        self.btn_close = QPushButton("×")
        self.btn_close.setFixedSize(30, 30)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setStyleSheet("""
            QPushButton {
                background: transparent;
                color: #adb5bd;
                font-size: 24px;
                border: none;
                margin-top: -10px;
                margin-right: -10px;
            }
            QPushButton:hover { color: #dc3545; }
        """)
        self.btn_close.clicked.connect(self._ao_clicar_fechar)
        container_layout.addWidget(self.btn_close, alignment=Qt.AlignmentFlag.AlignRight)

        # Header com Logo Oficial Aresta
        header_layout = QVBoxLayout()
        header_layout.setSpacing(10)

        self.label_logo = QLabel()
        self.label_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        caminho_logo = self.config_canal.obter_caminho_recurso("logo_splash.png")
        pixmap = QPixmap(str(caminho_logo))
        if not pixmap.isNull():
            pixmap = pixmap.scaled(
                240,
                160,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        self.label_logo.setPixmap(pixmap)
        header_layout.addWidget(self.label_logo)

        container_layout.addLayout(header_layout)
        container_layout.addSpacing(5)

        # Status
        self.label_status = QLabel("Iniciando...")
        self.label_status.setStyleSheet("color: #495057; font-size: 14px; margin-bottom: 10px;")
        self.label_status.setWordWrap(True)
        self.label_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        container_layout.addWidget(self.label_status)

        # Barra de progresso (Oculta por padrão)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                border: 1px solid #ced4da;
                border-radius: 5px;
                text-align: center;
                background-color: #f8f9fa;
                height: 15px;
                font-size: 11px;
            }
            QProgressBar::chunk {
                background-color: #007bff;
                border-radius: 4px;
            }
        """)
        self.progress_bar.hide()
        container_layout.addWidget(self.progress_bar)

        # ==========================================
        # Container de Autenticação Unificada (Embebido)
        # ==========================================
        self.auth_container = QWidget()
        self.auth_layout = QVBoxLayout(self.auth_container)
        self.auth_layout.setContentsMargins(0, 0, 0, 0)
        self.auth_layout.setSpacing(12)

        self.label_aviso_cofre = QLabel(
            "O cofre de senhas não foi desbloqueado. Você pode fazer login normalmente, mas sua sessão só será lembrada durante esta execução do app."
        )
        self.label_aviso_cofre.setObjectName("label_aviso_cofre")
        self.label_aviso_cofre.setWordWrap(True)
        self.label_aviso_cofre.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label_aviso_cofre.setStyleSheet("""
            QLabel {
                background-color: #fff3cd;
                color: #856404;
                border: 1px solid #ffeeba;
                border-radius: 6px;
                padding: 8px 12px;
                font-size: 12px;
            }
        """)
        self.label_aviso_cofre.setVisible(False)
        self.auth_layout.addWidget(self.label_aviso_cofre)

        # 1. Estado Seleção de Método
        self.container_auth_selecao = QWidget()
        layout_selecao = QVBoxLayout(self.container_auth_selecao)
        layout_selecao.setContentsMargins(0, 0, 0, 0)
        layout_selecao.setSpacing(12)

        lbl_desc_selecao = QLabel(
            "Conecte sua conta para catalogar, editar e colaborar com croquis da comunidade:"
        )
        lbl_desc_selecao.setWordWrap(True)
        lbl_desc_selecao.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_desc_selecao.setStyleSheet("color: #6c757d; font-size: 13px; margin-bottom: 5px;")
        layout_selecao.addWidget(lbl_desc_selecao)

        self.btn_escolher_email = QPushButton("  Entrar com E-mail")
        self.btn_escolher_email.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_escolher_email.setStyleSheet("""
            QPushButton {
                background: #28a745;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 12px;
                font-weight: bold;
                font-size: 14px;
            }
            QPushButton:hover { background: #218838; }
        """)
        self.btn_escolher_email.clicked.connect(self.mostrar_formulario_email)
        layout_selecao.addWidget(self.btn_escolher_email)

        # Divisor "ou"
        divisor_layout = QHBoxLayout()
        divisor_layout.setContentsMargins(0, 0, 0, 0)
        divisor_layout.setSpacing(10)
        linha1 = QFrame()
        linha1.setFrameShape(QFrame.Shape.HLine)
        linha1.setStyleSheet("color: #dee2e6;")
        linha2 = QFrame()
        linha2.setFrameShape(QFrame.Shape.HLine)
        linha2.setStyleSheet("color: #dee2e6;")
        lbl_ou = QLabel("ou")
        lbl_ou.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_ou.setStyleSheet("color: #adb5bd; font-size: 12px; font-weight: bold;")
        divisor_layout.addWidget(linha1, 1)
        divisor_layout.addWidget(lbl_ou, 0, Qt.AlignmentFlag.AlignCenter)
        divisor_layout.addWidget(linha2, 1)
        layout_selecao.addLayout(divisor_layout)

        self.btn_escolher_github = QPushButton("  Entrar com GitHub")
        self.btn_escolher_github.setIcon(Icones.obter("github", cor="#ffffff", cor_ativa="#ffffff"))
        self.btn_escolher_github.setIconSize(QSize(18, 18))
        self.btn_escolher_github.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_escolher_github.setStyleSheet("""
            QPushButton {
                background: #24292e;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 12px;
                font-weight: bold;
                font-size: 14px;
            }
            QPushButton:hover { background: #1b1f23; }
        """)
        self.btn_escolher_github.clicked.connect(self.iniciar_login_github)
        layout_selecao.addWidget(self.btn_escolher_github)

        self.auth_layout.addWidget(self.container_auth_selecao)

        # 2. Estado Formulário de E-mail
        self.container_auth_email = QWidget()
        layout_email = QVBoxLayout(self.container_auth_email)
        layout_email.setContentsMargins(0, 0, 0, 0)
        layout_email.setSpacing(10)

        lbl_instrucao_email = QLabel("Digite seu e-mail para receber um código de acesso:")
        lbl_instrucao_email.setStyleSheet("font-weight: bold; color: #495057; font-size: 13px;")
        layout_email.addWidget(lbl_instrucao_email)

        self.edit_email = QLineEdit()
        self.edit_email.setPlaceholderText("seu-email@exemplo.com")
        self.edit_email.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                color: #212529;
                padding: 10px;
                border: 1px solid #ced4da;
                border-radius: 6px;
                font-size: 14px;
            }
            QLineEdit:focus {
                border-color: #80bdff;
                background-color: #ffffff;
            }
        """)
        self.edit_email.returnPressed.connect(self.solicitar_otp)
        layout_email.addWidget(self.edit_email)

        self.btn_enviar_otp = QPushButton("Enviar Código de Acesso")
        self.btn_enviar_otp.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_enviar_otp.setStyleSheet("""
            QPushButton {
                background: #28a745;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 10px;
                font-weight: bold;
                font-size: 14px;
            }
            QPushButton:hover { background: #218838; }
        """)
        self.btn_enviar_otp.clicked.connect(self.solicitar_otp)
        layout_email.addWidget(self.btn_enviar_otp)

        self.btn_voltar_email = QPushButton("← Voltar")
        self.btn_voltar_email.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_voltar_email.setStyleSheet("""
            QPushButton {
                background: transparent;
                color: #007bff;
                border: none;
                font-size: 13px;
            }
            QPushButton:hover { color: #0056b3; }
        """)
        self.btn_voltar_email.clicked.connect(self.voltar_para_selecao)
        layout_email.addWidget(self.btn_voltar_email)

        self.container_auth_email.hide()
        self.auth_layout.addWidget(self.container_auth_email)

        # 3. Estado Código OTP
        self.container_auth_codigo = QWidget()
        layout_codigo = QVBoxLayout(self.container_auth_codigo)
        layout_codigo.setContentsMargins(0, 0, 0, 0)
        layout_codigo.setSpacing(10)

        self.label_info_codigo = QLabel()
        self.label_info_codigo.setTextFormat(Qt.TextFormat.RichText)
        self.label_info_codigo.setWordWrap(True)
        self.label_info_codigo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label_info_codigo.setStyleSheet("color: #495057; font-size: 13px;")
        layout_codigo.addWidget(self.label_info_codigo)

        self.edit_codigo = QLineEdit()
        self.edit_codigo.setMaxLength(8)
        self.edit_codigo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.edit_codigo.setValidator(
            QRegularExpressionValidator(QRegularExpression(r"^\d{0,8}$"), self.edit_codigo)
        )
        self.edit_codigo.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                color: #212529;
                padding: 8px;
                border: 1px solid #ced4da;
                border-radius: 6px;
                font-size: 22px;
                font-family: 'Consolas', monospace;
                letter-spacing: 4px;
                font-weight: bold;
            }
            QLineEdit:focus {
                border-color: #80bdff;
                background-color: #ffffff;
            }
        """)
        self.edit_codigo.returnPressed.connect(self.validar_otp)
        layout_codigo.addWidget(self.edit_codigo)

        self.btn_validar_codigo = QPushButton("Validar e Entrar")
        self.btn_validar_codigo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_validar_codigo.setStyleSheet("""
            QPushButton {
                background: #28a745;
                color: white;
                border: none;
                border-radius: 6px;
                padding: 10px;
                font-weight: bold;
                font-size: 14px;
            }
            QPushButton:hover { background: #218838; }
        """)
        self.btn_validar_codigo.clicked.connect(self.validar_otp)
        layout_codigo.addWidget(self.btn_validar_codigo)

        opcoes_codigo_layout = QHBoxLayout()
        self.btn_trocar_email = QPushButton("← Trocar e-mail")
        self.btn_trocar_email.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_trocar_email.setStyleSheet("""
            QPushButton {
                background: transparent;
                color: #007bff;
                border: none;
                font-size: 12px;
            }
            QPushButton:hover { color: #0056b3; }
        """)
        self.btn_trocar_email.clicked.connect(self.mostrar_formulario_email)

        self.btn_reenviar_codigo = QPushButton("Reenviar código")
        self.btn_reenviar_codigo.setEnabled(False)
        self.btn_reenviar_codigo.setStyleSheet("""
            QPushButton {
                background: transparent;
                color: #007bff;
                border: none;
                font-size: 12px;
                font-weight: 500;
            }
            QPushButton:hover {
                color: #0056b3;
                text-decoration: underline;
            }
            QPushButton:disabled {
                color: #6c757d;
                text-decoration: none;
            }
        """)
        self.btn_reenviar_codigo.clicked.connect(self.solicitar_otp)

        opcoes_codigo_layout.addWidget(self.btn_trocar_email)
        opcoes_codigo_layout.addStretch()
        opcoes_codigo_layout.addWidget(self.btn_reenviar_codigo)
        layout_codigo.addLayout(opcoes_codigo_layout)

        self.container_auth_codigo.hide()
        self.auth_layout.addWidget(self.container_auth_codigo)

        # 4. Estado GitHub Aguardando
        self.container_auth_github = QWidget()
        layout_github = QVBoxLayout(self.container_auth_github)
        layout_github.setContentsMargins(0, 0, 0, 0)
        layout_github.setSpacing(12)

        self.label_info_github = QLabel(
            "Abrimos o navegador para você autorizar o Aresta no GitHub.\n\nAguardando conclusão da autorização..."
        )
        self.label_info_github.setWordWrap(True)
        self.label_info_github.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label_info_github.setStyleSheet("color: #495057; font-size: 13px;")
        layout_github.addWidget(self.label_info_github)

        self.btn_cancelar_github = QPushButton("← Cancelar / Voltar")
        self.btn_cancelar_github.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancelar_github.setStyleSheet("""
            QPushButton {
                background: transparent;
                color: #dc3545;
                border: none;
                font-size: 13px;
            }
            QPushButton:hover { text-decoration: underline; }
        """)
        self.btn_cancelar_github.clicked.connect(self.cancelar_login_github)
        layout_github.addWidget(self.btn_cancelar_github)

        self.container_auth_github.hide()
        self.auth_layout.addWidget(self.container_auth_github)

        self.auth_container.hide()
        container_layout.addWidget(self.auth_container)

        # Container de Atualização da Store
        self.update_container = QWidget()
        self.update_layout = QVBoxLayout(self.update_container)
        self.update_layout.setContentsMargins(0, 0, 0, 0)

        self.label_update_info = QLabel()
        self.label_update_info.setWordWrap(True)
        self.label_update_info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label_update_info.setStyleSheet(
            "color: #495057; font-size: 13px; margin-bottom: 10px;"
        )
        self.update_layout.addWidget(self.label_update_info)

        self.btn_atualizar_store = QPushButton("Atualizar Agora")
        self.btn_atualizar_store.setStyleSheet("""
            QPushButton {
                background: #0078d4;
                color: white;
                border: none;
                border-radius: 4px;
                padding: 8px 16px;
                font-weight: bold;
            }
            QPushButton:hover { background: #106ebe; }
        """)
        self.update_layout.addWidget(
            self.btn_atualizar_store, alignment=Qt.AlignmentFlag.AlignCenter
        )

        self.update_container.hide()
        container_layout.addWidget(self.update_container)
        self.btn_atualizar_store.clicked.connect(self._ao_clicar_atualizar)

    def _ao_clicar_fechar(self) -> None:
        self.login_cancelado.emit()
        self._ao_fechar_aplicacao()

    def _ao_clicar_atualizar(self) -> None:
        if callable(self._callback_atualizar):
            self._callback_atualizar()

    def exibir_aviso_atualizacao(self, resultado: Any, callback_atualizar: Any = None) -> None:
        self._callback_atualizar = callback_atualizar
        versao = resultado.versao_disponivel if resultado and resultado.versao_disponivel else ""
        texto_versao = f" (versão {versao})" if versao else ""
        self.label_update_info.setText(
            f"Uma nova versão do Editor Aresta{texto_versao} está disponível.\n\n"
            "Por favor, atualize o aplicativo para garantir a integridade dos dados."
        )

        self.label_status.hide()
        self.progress_bar.hide()
        self.auth_container.hide()
        self.update_container.show()

    def esconder_aviso_atualizacao(self) -> None:
        self.update_container.hide()
        self.label_status.show()

    def atualizar_status(self, texto: str) -> None:
        self.label_status.setText(texto)

    def atualizar_progresso(self, valor: int) -> None:
        self.progress_bar.setValue(valor)

    def exibir_barra_progresso(self, visivel: bool) -> None:
        self.progress_bar.setVisible(visivel)

    def iniciar_fluxo_login(self, cofre_disponivel: bool | None = None) -> None:
        """Inicia o fluxo exibindo a seleção de métodos dentro do card."""
        self.label_status.hide()
        self.progress_bar.hide()
        self.update_container.hide()
        self.voltar_para_selecao()

        if cofre_disponivel is None:
            if self.gerenciador_sessao is not None and hasattr(
                self.gerenciador_sessao, "cofre_disponivel"
            ):
                try:
                    cofre_disponivel = bool(self.gerenciador_sessao.cofre_disponivel())
                except Exception as exc:
                    logger.warning("Falha ao consultar disponibilidade do cofre: %s", exc)
                    cofre_disponivel = False
            else:
                cofre_disponivel = True

        self.label_aviso_cofre.setVisible(not cofre_disponivel)
        self.auth_container.show()

    def voltar_para_selecao(self) -> None:
        self._timer_reenvio.stop()
        if self.servidor_oauth:
            self.servidor_oauth.encerrar()
            self.servidor_oauth = None

        self.container_auth_email.hide()
        self.container_auth_codigo.hide()
        self.container_auth_github.hide()
        self.container_auth_selecao.show()

    def mostrar_formulario_email(self) -> None:
        self._timer_reenvio.stop()
        self.container_auth_selecao.hide()
        self.container_auth_codigo.hide()
        self.container_auth_github.hide()
        self.container_auth_email.show()
        self.edit_email.setFocus()

    def _iniciar_tarefa_assincrona(
        self,
        funcao: Callable[..., Any],
        *args: Any,
        ao_sucesso: Callable[[Any], None],
        ao_erro: Callable[[Exception], None],
    ) -> TarefaAssincrona:
        restantes: list[
            tuple[TarefaAssincrona, Callable[[Any], None], Callable[[Exception], None]]
        ] = []
        for t, cb_ok, cb_err in self._tarefas_ativas:
            if t.isRunning():
                restantes.append((t, cb_ok, cb_err))
            else:
                t.sucesso.disconnect(cb_ok)
                t.erro.disconnect(cb_err)
        self._tarefas_ativas = restantes
        tarefa = TarefaAssincrona(funcao, *args)
        tarefa.sucesso.connect(ao_sucesso, Qt.ConnectionType.QueuedConnection)
        tarefa.erro.connect(ao_erro, Qt.ConnectionType.QueuedConnection)
        self._tarefas_ativas.append((tarefa, ao_sucesso, ao_erro))
        tarefa.start()
        return tarefa

    def solicitar_otp(self) -> None:
        email = self.edit_email.text().strip()
        if not email or "@" not in email:
            exibir_aviso(
                self,
                "E-mail Inválido",
                "Por favor, digite um e-mail válido.",
                etapa="editor.abertura.solicitar_otp",
            )
            return

        self._email_atual = email
        self.btn_enviar_otp.setEnabled(False)
        self.btn_enviar_otp.setText("Enviando código...")
        self.btn_reenviar_codigo.setEnabled(False)
        self.btn_reenviar_codigo.setText("Reenviando...")

        self._tarefa_otp = self._iniciar_tarefa_assincrona(
            self.cliente_auth.solicitar_codigo_otp,
            email,
            ao_sucesso=self._ao_sucesso_solicitar_otp,
            ao_erro=self._ao_erro_solicitar_otp,
        )

    @Slot(object)
    def _ao_sucesso_solicitar_otp(self, _resultado: Any) -> None:
        self.btn_enviar_otp.setEnabled(True)
        self.btn_enviar_otp.setText("Enviar Código de Acesso")
        self.label_info_codigo.setText(
            f"Enviamos um código de acesso para:<br><b>{self._email_atual}</b>"
        )
        self.container_auth_email.hide()
        self.container_auth_codigo.show()
        self.edit_codigo.clear()
        self.edit_codigo.setFocus()
        self._iniciar_temporizador_reenvio()

    @Slot(Exception)
    def _ao_erro_solicitar_otp(self, excecao: Exception) -> None:
        self.btn_enviar_otp.setEnabled(True)
        self.btn_enviar_otp.setText("Enviar Código de Acesso")
        self.btn_reenviar_codigo.setEnabled(True)
        self.btn_reenviar_codigo.setText("Reenviar código")
        exibir_erro(
            self,
            "Falha no Envio",
            f"Não foi possível enviar o código:\n{excecao!s}",
            etapa="editor.abertura.solicitar_otp",
            erro=excecao,
        )

    def _iniciar_temporizador_reenvio(self) -> None:
        agora = self._relogio()
        self._historico_envios_otp = [
            t for t in self._historico_envios_otp if agora - t < self.DURACAO_JANELA_OTP_SEGUNDOS
        ]
        self._historico_envios_otp.append(agora)

        if len(self._historico_envios_otp) >= self.LIMITE_ENVIOS_JANELA_OTP:
            tempo_janela = int(
                self.DURACAO_JANELA_OTP_SEGUNDOS - (agora - self._historico_envios_otp[0])
            )
            self._segundos_reenvio = max(1, tempo_janela)
        else:
            self._segundos_reenvio = self.COOLDOWN_MINIMO_OTP_SEGUNDOS

        self.btn_reenviar_codigo.setEnabled(False)
        self.btn_reenviar_codigo.setText(f"Reenviar em ({self._segundos_reenvio}s)")
        self._timer_reenvio.start(1000)

    @Slot()
    def _atualizar_contador_reenvio(self) -> None:
        self._segundos_reenvio -= 1
        if self._segundos_reenvio <= 0:
            self._timer_reenvio.stop()
            self.btn_reenviar_codigo.setEnabled(True)
            self.btn_reenviar_codigo.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_reenviar_codigo.setText("Reenviar código")
        else:
            self.btn_reenviar_codigo.setText(f"Reenviar em ({self._segundos_reenvio}s)")

    def validar_otp(self) -> None:
        codigo = self.edit_codigo.text().strip()
        if len(codigo) < 6 or len(codigo) > 8:
            exibir_aviso(
                self,
                "Código Inválido",
                "O código deve conter entre 6 e 8 dígitos.",
                etapa="editor.abertura.validar_otp",
            )
            return

        self.btn_validar_codigo.setEnabled(False)
        self.btn_validar_codigo.setText("Validando código...")

        self._tarefa_validar = self._iniciar_tarefa_assincrona(
            self.cliente_auth.verificar_codigo_otp,
            self._email_atual,
            codigo,
            ao_sucesso=self._ao_sucesso_validar_otp,
            ao_erro=self._ao_erro_validar_otp,
        )

    def _iniciar_consulta_perfil_login(
        self,
        *,
        jwt: str,
        refresh_token: str,
        usuario: dict[str, Any],
        email_padrao: str,
    ) -> None:
        """
        Consulta `public.perfis` fora da thread de UI (`TarefaAssincrona`).
        Em caso de falha HTTP/rede ou payload sem credenciais, reporta ao Sentry e mantém o usuário na tela de login.
        """
        user_id = str(usuario.get("id") or "").strip()
        if not jwt or not user_id:
            self._restaurar_botao_validar_otp()
            exibir_erro(
                self,
                "Falha na Validação",
                "O servidor não retornou uma sessão válida. Tente entrar novamente.",
                etapa="editor.abertura.consultar_perfil",
                origem="interna_editor",
            )
            return

        self.btn_validar_codigo.setEnabled(False)
        self.btn_validar_codigo.setText("Carregando perfil...")

        def _ao_ok(perfil_existente: Any) -> None:
            self._restaurar_botao_validar_otp()
            self._continuar_apos_consulta_perfil(
                jwt=jwt,
                refresh_token=refresh_token,
                usuario=usuario,
                email_padrao=email_padrao,
                token_github=None,
                sugerir_de_oauth=False,
                perfil_existente=perfil_existente if isinstance(perfil_existente, dict) else None,
            )

        def _ao_err(excecao: Exception) -> None:
            self._restaurar_botao_validar_otp()
            exibir_erro(
                self,
                "Falha ao Carregar Perfil",
                f"Não foi possível consultar seu perfil no servidor:\n{excecao!s}",
                etapa="editor.abertura.consultar_perfil",
                erro=excecao,
                origem="interna_editor",
            )

        self._iniciar_tarefa_assincrona(
            self.cliente_auth.consultar_perfil_publico,
            jwt,
            user_id,
            ao_sucesso=_ao_ok,
            ao_erro=_ao_err,
        )

    def _restaurar_botao_validar_otp(self) -> None:
        self.btn_validar_codigo.setEnabled(True)
        self.btn_validar_codigo.setText("Validar e Entrar")

    def _continuar_apos_consulta_perfil(
        self,
        *,
        jwt: str,
        refresh_token: str,
        usuario: dict[str, Any],
        email_padrao: str,
        token_github: str | None,
        sugerir_de_oauth: bool,
        perfil_existente: dict[str, Any] | None,
    ) -> None:
        """
        Conclui imediatamente o login quando `public.perfis` já existe (incluindo contas em
        carência de exclusão, que seguem direto ao portão bloqueante) ou abre `DialogoPerfilAutor`
        no 1º login e persiste em `QThread` com `idioma_preferido='pt'`.
        """
        user_id = str(usuario.get("id") or "").strip() if isinstance(usuario, dict) else ""
        email_final = (
            str(usuario.get("email") or email_padrao) if isinstance(usuario, dict) else email_padrao
        )

        if (
            isinstance(perfil_existente, dict)
            and str(perfil_existente.get("autor_nome_publico") or "").strip()
        ):
            exclusao_limpa = normalizar_exclusao_agendada_em(
                perfil_existente.get("exclusao_agendada_em")
            )
            sessao = SessaoUsuario(
                email=email_final,
                nome_completo=str(perfil_existente["autor_nome_publico"]).strip(),
                jwt_supabase=jwt,
                token_atualizacao=refresh_token,
                token_github=token_github,
                user_id=user_id,
                autor_id_publico=str(perfil_existente.get("autor_id_publico") or ""),
                avatar_url=perfil_existente.get("avatar_url"),
                clube_associacao=perfil_existente.get("clube_associacao"),
                exclusao_agendada_em=exclusao_limpa,
            )
            self._finalizar_login(sessao)
            return

        metadados_raw = usuario.get("user_metadata")
        metadados = metadados_raw if isinstance(metadados_raw, dict) else {}

        nome_sugerido = ""
        avatar_sugerido: str | None = None
        if sugerir_de_oauth:
            nome_sugerido = str(
                metadados.get("autor_nome_publico")
                or metadados.get("full_name")
                or metadados.get("name")
                or ""
            ).strip()
            avatar_bruto = str(
                metadados.get("avatar_url") or metadados.get("picture") or ""
            ).strip()
            avatar_sugerido = avatar_bruto or None

        clube_sugerido_bruto = str(metadados.get("clube_associacao") or "").strip()
        clube_sugerido = clube_sugerido_bruto or None

        dialogo_perfil = DialogoPerfilAutor(
            nome_sugerido=nome_sugerido,
            clube_atual=clube_sugerido,
            avatar_url_atual=avatar_sugerido,
            modo_edicao=False,
            parent=self,
        )
        if dialogo_perfil.exec() != QDialog.DialogCode.Accepted:
            if sugerir_de_oauth:
                self.voltar_para_selecao()
            return

        nome_escolhido = dialogo_perfil.obter_nome_publico()
        clube_escolhido = dialogo_perfil.obter_clube_associacao()
        bytes_avatar = dialogo_perfil.obter_bytes_avatar_webp()
        remover_avatar = dialogo_perfil.deseja_remover_avatar()

        self.btn_validar_codigo.setEnabled(False)
        self.btn_validar_codigo.setText("Salvando perfil...")

        def _salvar_em_background() -> Any:
            return self.cliente_auth.salvar_perfil_publico(
                jwt=jwt,
                user_id=user_id,
                autor_nome_publico=nome_escolhido,
                clube_associacao=clube_escolhido,
                bytes_avatar_webp=bytes_avatar,
                avatar_url_atual=avatar_sugerido,
                remover_avatar=remover_avatar,
                idioma_preferido=IDIOMA_PREFERIDO_EDITOR,
            )

        def _ao_salvo(salvo: Any) -> None:
            self._restaurar_botao_validar_otp()
            dados_salvos = salvo if isinstance(salvo, dict) else {}
            sessao = SessaoUsuario(
                email=email_final,
                nome_completo=str(dados_salvos.get("autor_nome_publico") or nome_escolhido),
                jwt_supabase=jwt,
                token_atualizacao=refresh_token,
                token_github=token_github,
                user_id=user_id,
                autor_id_publico=str(dados_salvos.get("autor_id_publico") or ""),
                avatar_url=dados_salvos.get("avatar_url"),
                clube_associacao=dados_salvos.get("clube_associacao"),
                exclusao_agendada_em=None,
            )
            self._finalizar_login(sessao)

        def _ao_erro_salvar(excecao: Exception) -> None:
            self._restaurar_botao_validar_otp()
            exibir_erro(
                self,
                "Falha ao Salvar Perfil",
                f"Não foi possível salvar seu perfil público:\n{excecao!s}",
                etapa="editor.abertura.salvar_perfil",
                erro=excecao,
                origem="interna_editor",
            )
            if sugerir_de_oauth:
                self.voltar_para_selecao()

        self._iniciar_tarefa_assincrona(
            _salvar_em_background,
            ao_sucesso=_ao_salvo,
            ao_erro=_ao_erro_salvar,
        )

    @Slot(object)
    def _ao_sucesso_validar_otp(self, dados: Any) -> None:
        jwt = dados.get("access_token", "") if isinstance(dados, dict) else ""
        refresh_token = dados.get("refresh_token", "") if isinstance(dados, dict) else ""
        usuario_raw = dados.get("user") if isinstance(dados, dict) else None
        usuario: dict[str, Any] = usuario_raw if isinstance(usuario_raw, dict) else {}

        self._iniciar_consulta_perfil_login(
            jwt=str(jwt),
            refresh_token=str(refresh_token),
            usuario=usuario,
            email_padrao=self._email_atual,
        )

    @Slot(Exception)
    def _ao_erro_validar_otp(self, excecao: Exception) -> None:
        self._restaurar_botao_validar_otp()
        if isinstance(excecao, ErroContaBloqueadaEditor):
            exibir_aviso(
                self,
                "Acesso Restrito ao Editor",
                str(excecao),
                etapa="editor.abertura.validar_otp",
                categoria_externa="conta_bloqueada_editor",
                erro=excecao,
            )
            return
        exibir_erro(
            self,
            "Falha na Validação",
            f"Código incorreto ou expirado:\n{excecao!s}",
            etapa="editor.abertura.validar_otp",
            erro=excecao,
        )

    def iniciar_login_github(self) -> None:
        self.servidor_oauth = ServidorCallbackOAuth(parent=self)
        self.servidor_oauth.tokens_recebidos.connect(self._ao_receber_tokens_github)
        self.servidor_oauth.iniciar_escuta()
        url_callback = self.servidor_oauth.obter_url_redirecionamento()

        self.container_auth_selecao.hide()
        self.container_auth_github.show()

        url_auth = self.cliente_auth.obter_url_autorizacao_github(url_callback)
        logger.info("Servidor de callback OAuth GitHub escutando em: %s", url_callback)
        logger.info("Abrindo navegador para OAuth GitHub")
        from editor.views.dialogos_sistema import abrir_url

        abrir_url(QUrl(url_auth))

    @Slot(dict)
    def _ao_receber_tokens_github(self, tokens: dict[str, Any]) -> None:
        if not tokens:
            return

        if self.servidor_oauth:
            self.servidor_oauth.encerrar()
            self.servidor_oauth = None

        if "erro" in tokens:
            exibir_aviso(
                self,
                "Falha no Login com GitHub",
                f"Não foi possível autenticar com o GitHub:\n{tokens['erro']}",
                etapa="editor.abertura.oauth_github",
                categoria_externa="oauth_github",
                erro=str(tokens["erro"]),
            )
            self.voltar_para_selecao()
            return

        jwt = str(tokens.get("access_token", ""))
        refresh_token = str(tokens.get("refresh_token", ""))
        token_github = tokens.get("provider_token")

        def _buscar_usuario_e_perfil_oauth() -> tuple[dict[str, Any], Any]:
            if not jwt.strip():
                raise ErroAutenticacaoSupabase(
                    "Servidor não retornou token JWT válido no login GitHub."
                )
            try:
                obtido = self.cliente_auth.obter_usuario_atual(jwt)
            except ErroContaBloqueadaEditor:
                try:
                    self.cliente_auth.encerrar_sessao(jwt, escopo="local")
                except Exception as exc_rev:
                    logger.warning(
                        "Falha ao revogar token OAuth de conta bloqueada no Editor: %s",
                        exc_rev,
                    )
                raise
            if not isinstance(obtido, dict):
                raise ErroAutenticacaoSupabase(
                    "Resposta inválida ao obter usuário autenticado no GitHub."
                )
            uid = str(obtido.get("id") or "").strip()
            if not uid:
                raise ErroAutenticacaoSupabase(
                    "Servidor não retornou identificador de usuário válido no login GitHub."
                )
            perfil = self.cliente_auth.consultar_perfil_publico(jwt, uid)
            return obtido, (perfil if isinstance(perfil, dict) else None)

        def _ao_sucesso_oauth(resultado: Any) -> None:
            usuario_obtido, perfil_obtido = resultado
            self._continuar_apos_consulta_perfil(
                jwt=jwt,
                refresh_token=refresh_token,
                usuario=usuario_obtido,
                email_padrao=str(usuario_obtido.get("email") or ""),
                token_github=token_github,
                sugerir_de_oauth=True,
                perfil_existente=perfil_obtido,
            )

        def _ao_erro_oauth(excecao: Exception) -> None:
            if isinstance(excecao, ErroContaBloqueadaEditor):
                exibir_aviso(
                    self,
                    "Acesso Restrito ao Editor",
                    str(excecao),
                    etapa="editor.abertura.oauth_github_usuario",
                    categoria_externa="conta_bloqueada_editor",
                    erro=excecao,
                )
                self.voltar_para_selecao()
                return
            exibir_erro(
                self,
                "Falha no Login com GitHub",
                f"Não foi possível obter os dados da sua conta no servidor:\n{excecao!s}",
                etapa="editor.abertura.oauth_github_usuario",
                erro=excecao,
                origem="interna_editor",
            )
            self.voltar_para_selecao()

        self._iniciar_tarefa_assincrona(
            _buscar_usuario_e_perfil_oauth,
            ao_sucesso=_ao_sucesso_oauth,
            ao_erro=_ao_erro_oauth,
        )

    def cancelar_login_github(self) -> None:
        if self.servidor_oauth:
            self.servidor_oauth.encerrar()
            self.servidor_oauth = None
        self.voltar_para_selecao()

    def _finalizar_login(self, sessao: SessaoUsuario) -> None:
        self._timer_reenvio.stop()
        self.auth_container.hide()
        self.label_status.show()
        self.label_status.setText(f"Logado como: {sessao.nome_completo}")
        self.login_concluido.emit(sessao)

    def mousePressEvent(self, event: Any) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: Any) -> None:
        if event.buttons() & Qt.MouseButton.LeftButton and self._drag_pos is not None:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def encerrar(self) -> None:
        """Para timers, desconecta e aguarda tarefas assíncronas e encerra o OAuth local."""
        self._timer_reenvio.stop()
        for tarefa, ao_sucesso, ao_erro in self._tarefas_ativas:
            tarefa.blockSignals(True)
            tarefa.wait(2000)
            tarefa.sucesso.disconnect(ao_sucesso)
            tarefa.erro.disconnect(ao_erro)
        self._tarefas_ativas.clear()
        if self.servidor_oauth:
            self.servidor_oauth.encerrar()
            self.servidor_oauth = None

    def closeEvent(self, event: Any) -> None:
        self.encerrar()
        super().closeEvent(event)
