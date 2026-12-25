# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import io
import sys
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from editor.core.croqui_experimental import GerenciadorCroquiExperimental
from editor.core.flags_experimentais import FlagsExperimentais
from editor.core.formatacao import para_snake_case
from editor.core.instancia_unica import extrair_id_croqui_de_pasta, verificar_croqui_ja_aberto
from editor.core.registro_log import obter_logger
from editor.core.serializacao_util import carregar_yaml
from editor.legacy_views.dialogo_busca_croqui import DialogoBuscaCroqui
from editor.views.dialogos_mensagem import (
    BotaoPadrao,
    confirmar_acao,
    exibir_aviso,
    exibir_erro,
    exibir_informacao,
)

logger = obter_logger("views.tela_de_carregamento")


class StreamToCallback(io.TextIOBase):
    """Encaminha stdout para um callback em tempo real."""

    def __init__(self, callback: Callable[[str], None]) -> None:
        self.callback: Callable[[str], None] = callback

    def write(self, s: str) -> int:
        if s.strip():
            self.callback(s.strip())
        return len(s)


class DialogoProgressoLog(QDialog):
    """Exibe o log de operações longas em tempo real."""

    def __init__(self, titulo: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(titulo)
        self.resize(800, 600)

        layout = QVBoxLayout(self)
        self.log_view: QPlainTextEdit = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setStyleSheet("""
            background-color: #1e1e1e; 
            color: #d4d4d4; 
            font-family: 'Consolas', 'Monaco', 'Courier New', monospace;
            font-size: 11px;
            padding: 5px;
        """)
        layout.addWidget(self.log_view)

        self.btn_fechar: QPushButton = QPushButton("Fechar")
        self.btn_fechar.setEnabled(False)
        self.btn_fechar.clicked.connect(self.accept)
        layout.addWidget(self.btn_fechar)

    def adicionar_log(self, texto: str) -> None:
        self.log_view.appendPlainText(texto)
        self.log_view.verticalScrollBar().setValue(self.log_view.verticalScrollBar().maximum())
        QApplication.processEvents()


class DialogoNovoCroqui(QDialog):
    """
    Diálogo para coletar metadados e gerar o ID do novo croqui com validação visual.
    """

    def __init__(self, storage: Any | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.storage: Any | None = storage
        self.setWindowTitle("Criar Novo Croqui")
        self.setMinimumWidth(500)

        layout = QVBoxLayout(self)
        layout.setSpacing(15)

        info_label = QLabel(
            "Preencha as informações básicas para inicializar o ambiente do croqui."
        )
        info_label.setStyleSheet("color: #666; margin-bottom: 10px;")
        layout.addWidget(info_label)

        form_container = QGroupBox("Metadados do Pico")
        self.form_layout: QFormLayout = QFormLayout(form_container)
        self.form_layout.setSpacing(10)

        self.edit_pico: QLineEdit = QLineEdit()
        self.edit_pico.setPlaceholderText("Ex: Pedra do Baú")
        self.edit_pico.setMaxLength(60)
        self.edit_cidade: QLineEdit = QLineEdit()
        self.edit_cidade.setPlaceholderText("Ex: São Bento do Sapucaí")
        self.edit_cidade.setMaxLength(60)
        self.edit_estado: QLineEdit = QLineEdit()
        self.edit_estado.setPlaceholderText("Ex: SP")
        self.edit_estado.setMaxLength(2)
        self.edit_pais: QLineEdit = QLineEdit()
        self.edit_pais.setPlaceholderText("Ex: BR")
        self.edit_pais.setText("BR")
        self.edit_pais.setMaxLength(2)

        self.form_layout.addRow("Nome do Pico:", self.edit_pico)
        self.form_layout.addRow("Cidade:", self.edit_cidade)
        self.form_layout.addRow("Estado (UF):", self.edit_estado)
        self.form_layout.addRow("País:", self.edit_pais)

        layout.addWidget(form_container)

        # Área do ID
        id_group = QGroupBox("Identificador Gerado")
        id_layout = QVBoxLayout(id_group)

        row_id = QHBoxLayout()
        self.edit_id: QLineEdit = QLineEdit()
        self.edit_id.setReadOnly(True)
        self.edit_id.setStyleSheet(
            "background-color: #f1f3f5; color: #495057; font-family: monospace; font-weight: bold;"
        )

        self.icon_validacao: QLabel = QLabel()
        self.lbl_validacao: QLabel = QLabel("Aguardando dados...")
        self.lbl_validacao.setStyleSheet("font-size: 11px;")

        row_id.addWidget(self.edit_id)
        row_id.addWidget(self.icon_validacao)
        id_layout.addLayout(row_id)
        id_layout.addWidget(self.lbl_validacao)

        layout.addWidget(id_group)

        # Botões
        btn_layout = QHBoxLayout()
        self.btn_cancelar: QPushButton = QPushButton("Cancelar")
        self.btn_cancelar.clicked.connect(self.reject)
        self.btn_criar: QPushButton = QPushButton("Criar Croqui")
        self.btn_criar.setDefault(True)
        self.btn_criar.setEnabled(False)
        self.btn_criar.setStyleSheet("""
            QPushButton:enabled { background-color: #2da44e; color: white; border: none; font-weight: bold; }
            QPushButton:enabled:hover { background-color: #2c974b; }
            QPushButton:disabled { background-color: #ebf0f4; color: #8c959f; }
        """)
        self.btn_criar.clicked.connect(self.accept)

        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_cancelar)
        btn_layout.addWidget(self.btn_criar)
        layout.addLayout(btn_layout)

        # Conexões
        self.edit_pico.textChanged.connect(self.atualizar_id)
        self.edit_cidade.textChanged.connect(self.atualizar_id)
        self.edit_estado.textChanged.connect(self.atualizar_id)
        self.edit_pais.textChanged.connect(self.atualizar_id)

    def atualizar_id(self) -> None:
        pico = self.edit_pico.text().strip()
        cidade = self.edit_cidade.text().strip()
        estado = self.edit_estado.text().strip()
        pais = self.edit_pais.text().strip()

        if not all([pico, cidade, estado, pais]):
            self.edit_id.setText("")
            self.lbl_validacao.setText("Preencha todos os campos para gerar o ID.")
            self.lbl_validacao.setStyleSheet("color: #666;")
            self.icon_validacao.clear()
            self.btn_criar.setEnabled(False)
            return

        # Geração do ID: <pais>_<estado>_<cidade>_<nome_pico_snake_case>
        id_gerado = f"{para_snake_case(pais)}_{para_snake_case(estado)}_{para_snake_case(cidade)}_{para_snake_case(pico)}"

        # Limita o ID gerado para evitar estourar limites do sistema de arquivos (WinError 123)
        if len(id_gerado) > 100:
            id_gerado = id_gerado[:100].rstrip("_")

        self.edit_id.setText(id_gerado)

        # Validação de existência
        disponivel = True
        if self.storage:
            caminho_exp = self.storage.obter_caminho_croquis_experimentais()
            if caminho_exp and caminho_exp.exists():
                for pasta in caminho_exp.iterdir():
                    if pasta.is_dir() and (
                        pasta.name.endswith(f"_{id_gerado}") or pasta.name == id_gerado
                    ):
                        disponivel = False
                        break

        if disponivel:
            self.lbl_validacao.setText("ID disponível!")
            self.lbl_validacao.setStyleSheet("color: #2da44e;")
            self.icon_validacao.setPixmap(
                QApplication.style()
                .standardIcon(QStyle.StandardPixmap.SP_DialogApplyButton)
                .pixmap(16, 16)
            )
            self.btn_criar.setEnabled(True)
        else:
            self.lbl_validacao.setText("Este ID já existe no seu histórico.")
            self.lbl_validacao.setStyleSheet("color: #cf222e;")
            self.icon_validacao.setPixmap(
                QApplication.style()
                .standardIcon(QStyle.StandardPixmap.SP_DialogCancelButton)
                .pixmap(16, 16)
            )
            self.btn_criar.setEnabled(False)

    def obter_dados(self) -> dict[str, str]:
        return {
            "pico": self.edit_pico.text().strip(),
            "cidade": self.edit_cidade.text().strip(),
            "estado": self.edit_estado.text().strip().upper(),
            "pais": self.edit_pais.text().strip().upper(),
            "id": self.edit_id.text(),
        }


class WidgetItemHistorico(QWidget):
    """
    Widget customizado para os itens da lista de histórico, exibindo metadados em múltiplas linhas.
    """

    excluir_clicado = Signal(str)

    def __init__(
        self, dados: dict[str, Any], caminho_pasta: str, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.caminho_pasta: str = caminho_pasta

        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(15, 4, 15, 4)

        text_layout = QVBoxLayout()
        text_layout.setSpacing(2)

        # Título: Nome do Croqui
        self.label_nome = QLabel(dados.get("nome", "Sem Nome"))
        self.label_nome.setStyleSheet("font-weight: bold; font-size: 13px; color: #2c3e50;")
        text_layout.addWidget(self.label_nome)

        # Rodapé: ID e Datas
        footer_layout = QHBoxLayout()
        footer_layout.setSpacing(12)

        id_pasta = dados.get("id", "N/A")
        texto_id = f"ID: {id_pasta}"

        self.lbl_id = QLabel(texto_id)
        self.lbl_id.setStyleSheet("color: #7f8c8d; font-size: 10px;")

        self.lbl_edicao = QLabel(f"Última Edição: {dados.get('edicao', 'N/A')}")
        self.lbl_edicao.setStyleSheet("color: #7f8c8d; font-size: 10px;")

        footer_layout.addWidget(self.lbl_id)
        footer_layout.addWidget(self.lbl_edicao)
        footer_layout.addStretch()

        text_layout.addLayout(footer_layout)
        main_layout.addLayout(text_layout)

        # Botão Excluir (Estilo GitHub Danger: Texto Vermelho, Borda Sutil)
        self.btn_excluir = QPushButton("Apagar")
        self.btn_excluir.setToolTip("Excluir croqui permanentemente")
        self.btn_excluir.setFixedHeight(32)
        self.btn_excluir.setStyleSheet("""
            QPushButton {
                color: #cf222e;
                background-color: #f6f8fa;
                border: 1px solid #d0d7de;
                border-radius: 6px;
                padding: 0px 8px;
                font-weight: 500;
                font-size: 13px;
                min-width: 60px;
            }
            QPushButton:hover {
                color: #ffffff;
                background-color: #cf222e;
                border-color: #cf222e;
            }
        """)
        self.btn_excluir.clicked.connect(lambda: self.excluir_clicado.emit(self.caminho_pasta))
        main_layout.addWidget(
            self.btn_excluir, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )


class TelaDeCarregamento(QDialog):
    """
    Tela de Carregamento (Dialog) do Editor Aresta.
    Exibe ações principais e lista de croquis experimentais.
    """

    solicitar_logout = Signal()

    def __init__(
        self,
        storage: Any | None = None,
        usuario: str = "Autor Desconhecido",
        parent: QWidget | None = None,
        servidor_mcp: Any | None = None,
        diretorio_sessao_mcp: Path | None = None,
        gerenciador_sessao: Any | None = None,
        cliente_auth: Any | None = None,
        verificar_trava_croqui: bool = False,
        gerenciador_agente_ia: Any | None = None,
        carregar_catalogo_ia_automatico: bool = False,
        flags_experimentais: FlagsExperimentais | None = None,
        base_incompativel: bool = False,
    ) -> None:
        super().__init__(parent)
        self.storage: Any | None = storage
        self.usuario: str = usuario
        self.base_incompativel: bool = bool(base_incompativel)
        self.servidor_mcp: Any | None = servidor_mcp
        self._diretorio_sessao_mcp: Path | None = diretorio_sessao_mcp
        self.gerenciador_sessao: Any | None = gerenciador_sessao
        self.cliente_auth: Any | None = cliente_auth
        self._verificar_trava_croqui: bool = bool(verificar_trava_croqui)
        self.flags_experimentais: FlagsExperimentais = (
            flags_experimentais if flags_experimentais is not None else FlagsExperimentais()
        )
        self._gerenciador_agente_ia: Any | None = (
            gerenciador_agente_ia if self.flags_experimentais.acp else None
        )
        self._gerenciador_agente_ia_proprio: bool = False
        self._carregar_catalogo_ia_automatico: bool = bool(carregar_catalogo_ia_automatico)
        self._chave_sessao_ia: str = f"tela-carregamento-{uuid.uuid4().hex[:8]}"
        self._handoff_preparado: bool = False
        self._largura_antes_painel_ia: int | None = None
        self._iniciar_rede_mcp_painel_ia: bool = True
        self.painel_agente_ia: Any | None = None
        self.gerenciador: GerenciadorCroquiExperimental | None = (
            GerenciadorCroquiExperimental(storage) if storage else None
        )
        self.caminho_croqui_selecionado: Path | None = None
        self.pacote_croqui_selecionado: Any | None = None
        self._em_execucao_modal: bool = False
        self._worker_abertura: Any | None = None
        from editor.core.configuracao_canal import obter_configuracao_canal

        config_canal = obter_configuracao_canal()
        self.setWindowTitle(f"Iniciar {config_canal.nome_aplicativo}")
        self.setMinimumSize(650, 600)
        self.resize(750, 700)
        # Habilitar botões de minimizar/maximizar em QDialog antes de aplicar o ícone
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowMinMaxButtonsHint)

        from PySide6.QtGui import QIcon

        caminho_logo_app = config_canal.obter_caminho_icone_aplicacao()
        self._caminho_icone_janela = caminho_logo_app
        self.setWindowIcon(QIcon(str(caminho_logo_app)))

        # Estilização
        self.setStyleSheet("""
            QDialog {
                background-color: #f8f9fa;
                color: #212529;
            }
            QGroupBox {
                font-weight: bold;
                border: 1px solid #dee2e6;
                border-radius: 6px;
                margin-top: 1.5ex;
                padding: 10px;
                color: #212529;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 3px 0 3px;
                color: #212529;
            }
            #grupo_acoes QPushButton {
                padding: 8px 14px;
                color: #212529;
                background-color: #ffffff;
                border: 1px solid #ced4da;
                border-radius: 4px;
            }
            #grupo_acoes QPushButton:hover {
                background-color: #e9ecef;
                border-color: #adb5bd;
            }
            #grupo_acoes QPushButton:checked {
                background-color: #e7f1ff;
                border-color: #0d6efd;
                color: #0a58ca;
                font-weight: bold;
            }
            QListWidget {
                border: 1px solid #dee2e6;
                border-radius: 4px;
                background-color: #ffffff;
                color: #212529;
            }
        """)

        self._layout_externo: QHBoxLayout = QHBoxLayout(self)
        self._layout_externo.setContentsMargins(20, 20, 20, 20)
        self._layout_externo.setSpacing(15)

        self._container_esquerda: QWidget = QWidget(self)
        self.layout_principal: QVBoxLayout = QVBoxLayout(self._container_esquerda)
        self.layout_principal.setContentsMargins(0, 0, 0, 0)
        self.layout_principal.setSpacing(15)
        self._layout_externo.addWidget(self._container_esquerda, stretch=1)

        self.container_agente_ia: QWidget = QWidget(self)
        self.container_agente_ia.setMinimumWidth(360)
        self._layout_agente_ia: QVBoxLayout = QVBoxLayout(self.container_agente_ia)
        self._layout_agente_ia.setContentsMargins(8, 0, 0, 0)
        self.container_agente_ia.hide()
        self._layout_externo.addWidget(self.container_agente_ia)

        # 1. Topo: Grupo de Ações Principais
        self.grupo_acoes: QGroupBox = QGroupBox("Começar Novo Trabalho")
        self.grupo_acoes.setObjectName("grupo_acoes")
        self.layout_acoes: QHBoxLayout = QHBoxLayout(self.grupo_acoes)
        self.layout_acoes.setSpacing(10)

        from editor.views.estilo import Icones

        self.btn_novo: QPushButton = QPushButton("Novo croqui")
        self.btn_oficial: QPushButton = QPushButton("Editar croqui oficial")
        self.btn_criar_com_ia: QPushButton = QPushButton("Assistente de IA")
        self.btn_criar_com_ia.setIcon(Icones.obter("ia"))
        self.btn_criar_com_ia.setCheckable(True)
        self.btn_criar_com_ia.setToolTip(
            "Abrir ou ocultar o painel do Assistente de IA (Chat ACP ou Agente Externo MCP)"
        )
        self.btn_criar_com_ia.setVisible(self.flags_experimentais.acp)
        self.btn_mcp: QPushButton = QPushButton("Conectar Agente de IA (MCP)...")
        self.btn_mcp.setVisible(not self.flags_experimentais.acp)

        self.layout_acoes.addWidget(self.btn_novo)
        self.layout_acoes.addWidget(self.btn_oficial)
        self.layout_acoes.addWidget(self.btn_criar_com_ia)
        self.layout_acoes.addWidget(self.btn_mcp)

        self.layout_principal.addWidget(self.grupo_acoes)

        # 2. Base: Histórico de Croquis Experimentais
        self.grupo_historico: QGroupBox = QGroupBox("Continuar Trabalho em Andamento")
        self.grupo_historico.setObjectName("grupo_historico")
        self.layout_historico: QVBoxLayout = QVBoxLayout(self.grupo_historico)

        self.layout_historico.setContentsMargins(5, 20, 5, 5)

        self.lista_croquis: QListWidget = QListWidget()
        self.lista_croquis.setSpacing(4)
        self.lista_croquis.setStyleSheet("""
            QListWidget {
                background-color: transparent;
                border: none;
                outline: none;
            }
            QListWidget::item {
                background-color: #ffffff;
                border: 1px solid #dee2e6;
                border-radius: 8px;
                margin-bottom: 4px;
                padding: 4px;
            }
            QListWidget::item:hover {
                background-color: #f8f9fa;
                border-color: #adb5bd;
            }
            QListWidget::item:selected {
                background-color: #f1f3f5;
                border-color: #ced4da;
                color: black;
            }
        """)
        self.layout_historico.addWidget(self.lista_croquis)

        self.label_historico_vazio: QLabel = QLabel("Nenhum croqui no histórico")
        self.label_historico_vazio.setObjectName("label_historico_vazio")
        self.label_historico_vazio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label_historico_vazio.setStyleSheet(
            "color: #6c757d; font-style: italic; padding: 15px;"
        )
        self.label_historico_vazio.hide()
        self.layout_historico.addWidget(self.label_historico_vazio)

        self.layout_principal.addWidget(self.grupo_historico)
        self.layout_principal.setStretch(1, 1)  # Faz o histórico expandir

        # 3. Rodapé com Informações do Usuário e Botão Desconectar/Sair
        self.layout_rodape: QHBoxLayout = QHBoxLayout()
        self.layout_rodape.setContentsMargins(5, 5, 5, 0)

        self.label_usuario_logado: QLabel = QLabel(f"👤 Conectado como: <b>{self.usuario}</b>")
        self.label_usuario_logado.setTextFormat(Qt.TextFormat.RichText)
        self.label_usuario_logado.setStyleSheet("color: #495057; font-size: 12px;")

        self.btn_alterar_nome: QPushButton = QPushButton("Alterar Nome")
        self.btn_alterar_nome.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_alterar_nome.setFixedHeight(28)
        self.btn_alterar_nome.setStyleSheet("""
            QPushButton {
                background: transparent;
                color: #007bff;
                border: 1px solid #007bff;
                border-radius: 4px;
                padding: 2px 10px;
                font-size: 12px;
                font-weight: 500;
                min-width: 80px;
            }
            QPushButton:hover {
                background: #007bff;
                color: white;
            }
        """)
        self.btn_alterar_nome.clicked.connect(self.ao_clicar_alterar_nome)

        self.btn_desconectar: QPushButton = QPushButton("Desconectar / Sair")
        self.btn_desconectar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_desconectar.setFixedHeight(28)
        self.btn_desconectar.setStyleSheet("""
            QPushButton {
                background: transparent;
                color: #dc3545;
                border: 1px solid #dc3545;
                border-radius: 4px;
                padding: 2px 10px;
                font-size: 12px;
                font-weight: 500;
                min-width: 80px;
            }
            QPushButton:hover {
                background: #dc3545;
                color: white;
            }
        """)
        self.btn_desconectar.clicked.connect(self.ao_clicar_desconectar)

        self.layout_rodape.addWidget(self.label_usuario_logado)
        self.layout_rodape.addWidget(self.btn_alterar_nome)
        self.layout_rodape.addStretch()
        self.layout_rodape.addWidget(self.btn_desconectar)

        self.layout_principal.addLayout(self.layout_rodape)

        # Conecta sinais
        self.btn_novo.clicked.connect(self.ao_clicar_novo)
        self.btn_oficial.clicked.connect(self.ao_clicar_oficial)
        self.btn_criar_com_ia.clicked.connect(self._ao_clicar_btn_assistente_ia)
        self.btn_mcp.clicked.connect(self.ao_clicar_conectar_mcp)
        self.lista_croquis.itemDoubleClicked.connect(self.ao_clicar_item)

        # Carregamento inicial
        if self.storage:
            self.carregar_croquis()
        else:
            self.atualizar_estado_vazio()

        if self.servidor_mcp is not None:
            self.garantir_servidor_mcp(iniciar_rede=False)

    def ao_clicar_alterar_nome(self) -> None:
        """Abre o diálogo unificado de edição de perfil público e sincroniza com public.perfis / R2."""
        from editor.core.cliente_auth_supabase import ClienteAuthSupabase
        from editor.core.gerenciador_sessao import GerenciadorSessao
        from editor.core.registro_log import obter_logger
        from editor.views.dialogos.dialogo_perfil_autor import DialogoPerfilAutor

        logger = obter_logger(__name__)
        gerenciador = self.gerenciador_sessao or GerenciadorSessao()
        sessao = gerenciador.obter_sessao()

        clube_atual = sessao.clube_associacao if sessao else None
        avatar_atual = sessao.avatar_url if sessao else None

        dialogo = DialogoPerfilAutor(
            nome_sugerido=self.usuario,
            clube_atual=clube_atual,
            avatar_url_atual=avatar_atual,
            modo_edicao=True,
            parent=self,
        )
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            novo_nome = dialogo.obter_nome_publico()
            novo_clube = dialogo.obter_clube_associacao()
            bytes_avatar = dialogo.obter_bytes_avatar_webp()
            remover_avatar = dialogo.deseja_remover_avatar()

            self.usuario = novo_nome
            self.label_usuario_logado.setText(f"👤 Conectado como: <b>{novo_nome}</b>")

            if sessao:
                sessao.nome_completo = novo_nome
                sessao.clube_associacao = novo_clube
                if remover_avatar:
                    sessao.avatar_url = None

                if sessao.jwt_supabase and sessao.jwt_supabase != "legado":
                    try:
                        cliente_auth = self.cliente_auth or ClienteAuthSupabase()
                        uid = sessao.user_id
                        if not uid:
                            dados_usr = cliente_auth.obter_usuario_atual(sessao.jwt_supabase)
                            uid = str(dados_usr.get("id") or "usr_local")
                        salvo = cliente_auth.salvar_perfil_publico(
                            jwt=sessao.jwt_supabase,
                            user_id=uid,
                            autor_id_publico=sessao.autor_id_publico or None,
                            autor_nome_publico=novo_nome,
                            clube_associacao=novo_clube,
                            bytes_avatar_webp=bytes_avatar,
                            avatar_url_atual=sessao.avatar_url,
                            remover_avatar=remover_avatar,
                        )
                        sessao.user_id = salvo["user_id"]
                        sessao.autor_id_publico = salvo["autor_id_publico"]
                        sessao.avatar_url = salvo["avatar_url"]
                        sessao.clube_associacao = salvo["clube_associacao"]
                    except Exception as exc:
                        logger.warning(
                            "Não foi possível sincronizar perfil público com o servidor (modo offline): %s",
                            exc,
                        )
                gerenciador.salvar_sessao(sessao)

    def ao_clicar_desconectar(self) -> None:
        """Confirma a saída e limpa os tokens/sessão salvos localmente."""
        resposta = confirmar_acao(
            self,
            "Desconectar Conta",
            "Deseja realmente sair da sua conta e limpar as credenciais salvas neste computador?",
            botoes=BotaoPadrao.Yes | BotaoPadrao.No,
            botao_padrao=BotaoPadrao.No,
        )
        if resposta == BotaoPadrao.Yes:
            from editor.core.gerenciador_sessao import GerenciadorSessao

            gerenciador = self.gerenciador_sessao or GerenciadorSessao()
            gerenciador.limpar_sessao()
            self.solicitar_logout.emit()
            self.reject()

    def carregar_croquis(self) -> None:
        self.lista_croquis.clear()
        if not self.storage:
            self.atualizar_estado_vazio()
            return

        caminho_croquis = self.storage.obter_caminho_croquis_experimentais()
        if not caminho_croquis or not caminho_croquis.exists():
            self.atualizar_estado_vazio()
            return

        lista_dados: list[tuple[Path, dict[str, Any]]] = []

        for pasta in caminho_croquis.iterdir():
            if pasta.is_dir():
                nome_pasta = pasta.name
                nome_legivel = nome_pasta.replace("_", " ").title()

                # Tenta ler as datas do YAML de metadados experimentais
                dados_historico: dict[str, Any] = {
                    "nome": nome_legivel,
                    "id": nome_pasta,
                    "edicao": "N/A",
                    "dt_edicao_raw": datetime.min.replace(tzinfo=UTC),  # Para ordenação
                }

                # 1. Tenta ler o nome real do croqui do database/croqui.yaml
                croqui_yaml_path = pasta / "database" / "croqui.yaml"
                if croqui_yaml_path.is_file():
                    try:
                        c_yml = carregar_yaml(croqui_yaml_path.read_text(encoding="utf-8"))
                        if isinstance(c_yml, dict):
                            if "nome" in c_yml:
                                dados_historico["nome"] = c_yml["nome"]
                            if "id" in c_yml:
                                dados_historico["id_logico"] = c_yml["id"]
                    except Exception as exc:
                        logger.warning(
                            "Falha ao ler metadados de croqui em %s: %s",
                            croqui_yaml_path,
                            exc,
                        )

                # 2. Tenta ler os metadados experimentais
                yaml_path = pasta / "croqui_experimental.yaml"
                if yaml_path.is_file():
                    yml: Any = None
                    try:
                        yml = carregar_yaml(yaml_path.read_text(encoding="utf-8"))
                        if isinstance(yml, dict) and "ultima_edicao" in yml:
                            dt = datetime.fromisoformat(
                                str(yml["ultima_edicao"]).replace("Z", "+00:00")
                            )
                            dados_historico["dt_edicao_raw"] = dt
                            dt_local = dt.astimezone()
                            dados_historico["edicao"] = dt_local.strftime("%d/%m/%Y %H:%M")
                    except Exception as exc:
                        logger.warning(
                            "Falha ao ler data de última edição em %s: %s",
                            yaml_path,
                            exc,
                        )
                        if isinstance(yml, dict) and "ultima_edicao" in yml:
                            dados_historico["edicao"] = str(yml["ultima_edicao"])

                lista_dados.append((pasta, dados_historico))

        # Ordenar por data de edição decrescente
        lista_dados.sort(key=lambda x: x[1]["dt_edicao_raw"], reverse=True)

        for pasta, dados_historico in lista_dados:
            item = QListWidgetItem(self.lista_croquis)
            item.setSizeHint(QSize(0, 68))
            item.setData(Qt.ItemDataRole.UserRole, str(pasta))

            widget = WidgetItemHistorico(dados_historico, str(pasta))
            widget.excluir_clicado.connect(self.ao_clicar_excluir)

            self.lista_croquis.addItem(item)
            self.lista_croquis.setItemWidget(item, widget)

        self.atualizar_estado_vazio()

    def ao_clicar_excluir(self, caminho_str: str) -> None:
        assert self.gerenciador is not None
        caminho = Path(caminho_str)
        # Tenta pegar um nome legível para a confirmação
        partes = caminho.name.split("_", 1)
        nome_pasta = partes[1] if len(partes) > 1 and partes[0].isdigit() else caminho.name
        nome_exibicao = nome_pasta.replace("_", " ").title()

        resposta = confirmar_acao(
            self,
            "Excluir Croqui",
            f"Tem certeza que deseja excluir '{nome_exibicao}' permanentemente?\n\nEsta ação não pode ser desfeita.",
            botoes=BotaoPadrao.Yes | BotaoPadrao.No,
            botao_padrao=BotaoPadrao.No,
        )

        if resposta == BotaoPadrao.Yes:
            self.gerenciador.excluir_croqui(caminho)
            self.carregar_croquis()

    def _bloquear_se_croqui_ja_aberto(self, id_croqui: str) -> bool:
        """
        Verifica se o croqui `id_croqui` já está aberto em outra janela.
        Caso esteja, eleva a janela existente, informa o usuário e retorna True.
        """
        if not self._verificar_trava_croqui or not id_croqui:
            return False
        if verificar_croqui_ja_aberto(id_croqui):
            exibir_informacao(
                self,
                "Croqui já Aberto",
                f"O croqui '{id_croqui}' já está aberto no Aresta Editor. "
                "A janela correspondente foi trazida para o primeiro plano.",
                etapa="editor.tela_carregamento.instancia_unica",
            )
            return True
        return False

    def ao_clicar_novo(self) -> None:
        if not self.gerenciador:
            return
        dialogo = DialogoNovoCroqui(self.storage, self)
        if dialogo.exec() == QDialog.DialogCode.Accepted:
            metadados = dialogo.obter_dados()
            if self._bloquear_se_croqui_ja_aberto(metadados["id"]):
                return

            log_dialog = DialogoProgressoLog(f"Criando Croqui: {metadados['id']}", self)
            log_dialog.show()

            old_stdout = sys.stdout
            sys.stdout = StreamToCallback(log_dialog.adicionar_log)
            try:
                caminho = self.gerenciador.criar_novo_croqui(
                    metadados["id"],
                    metadados["pico"],
                    metadados["estado"],
                    self.usuario,
                    log_dialog,
                )

                from editor.core.carregador_croqui import carregar_pacote_croqui

                self.caminho_croqui_selecionado = caminho
                self.pacote_croqui_selecionado = carregar_pacote_croqui(
                    caminho / "database",
                    flags_experimentais=self.flags_experimentais,
                )
                self.carregar_croquis()
                log_dialog.adicionar_log("\n[SUCESSO] Croqui criado e compilado!")
                log_dialog.accept()
                self.accept()
            finally:
                sys.stdout = old_stdout
                log_dialog.btn_fechar.setEnabled(True)

    def ao_clicar_oficial(self) -> None:
        if not self.gerenciador:
            return
        if self.base_incompativel:
            exibir_aviso(
                self,
                "Atualização do Editor Necessária",
                "A base oficial de croquis está em um formato mais recente do que esta versão "
                "do Aresta Editor e não pôde ser sincronizada em modo compatível.\n\n"
                "Seus rascunhos locais continuam acessíveis normalmente. Para importar novos "
                "croquis oficiais, conecte-se à internet ou atualize o Aresta Editor.",
                etapa="editor.tela_carregamento.base_incompativel",
            )
            return
        dialogo = DialogoBuscaCroqui(self.storage, self)
        if dialogo.exec():
            id_oficial = dialogo.obter_id_selecionado()
            if id_oficial:
                if self._bloquear_se_croqui_ja_aberto(id_oficial):
                    return
                log_dialog = DialogoProgressoLog(f"Importando Oficial: {id_oficial}", self)
                log_dialog.show()

                old_stdout = sys.stdout
                sys.stdout = StreamToCallback(log_dialog.adicionar_log)
                try:
                    from editor.core.carregador_croqui import carregar_pacote_croqui
                    from scripts.migrador import ErroSchemaIncompativel

                    caminho = self.gerenciador.criar_croqui_a_partir_de_oficial(
                        id_oficial, self.usuario
                    )
                    self.caminho_croqui_selecionado = caminho
                    self.pacote_croqui_selecionado = carregar_pacote_croqui(
                        caminho / "database",
                        flags_experimentais=self.flags_experimentais,
                    )
                    log_dialog.adicionar_log(
                        "\n[SUCESSO] Croqui oficial importado e compilado com sucesso!"
                    )
                    log_dialog.accept()
                    self.accept()
                except ErroSchemaIncompativel as exc_schema:
                    log_dialog.adicionar_log(f"\n[AVISO] {exc_schema}")
                    exibir_aviso(
                        self,
                        "Atualização do Editor Necessária",
                        str(exc_schema),
                        etapa="editor.tela_carregamento.schema_incompativel",
                    )
                except Exception as e:
                    log_dialog.adicionar_log(f"\n[ERRO] {e}")
                    exibir_erro(
                        self,
                        "Erro",
                        f"Falha ao criar croqui a partir de oficial: {e}",
                        etapa="editor.tela_carregamento.importar_oficial",
                        erro=e,
                        id_croqui=id_oficial,
                    )
                finally:
                    sys.stdout = old_stdout
                    log_dialog.btn_fechar.setEnabled(True)

    def exec(self) -> int:
        self._em_execucao_modal = True
        try:
            return int(super().exec())
        finally:
            self._em_execucao_modal = False

    def ao_clicar_item(self, item: QListWidgetItem) -> None:
        assert self.gerenciador is not None
        caminho_str = item.data(Qt.ItemDataRole.UserRole)
        if caminho_str:
            caminho = Path(caminho_str)
            if self._bloquear_se_croqui_ja_aberto(extrair_id_croqui_de_pasta(caminho)):
                return
            try:
                self.gerenciador.abrir_croqui(caminho, self.usuario)
                self.caminho_croqui_selecionado = caminho
                if self._em_execucao_modal:
                    from editor.core.worker import TarefaCarregamentoCroqui
                    from editor.core.workspace import ExperimentalWorkspace

                    ws_temp = ExperimentalWorkspace(caminho)
                    self.lista_croquis.setEnabled(False)
                    worker = TarefaCarregamentoCroqui(
                        ws_temp.obter_caminho_database(),
                        obter_commit_sha=ws_temp.obter_commit_base_sha,
                        parent=self,
                        flags_experimentais=self.flags_experimentais,
                    )
                    self._worker_abertura = worker

                    def _ao_concluir(pacote: Any) -> None:
                        self.pacote_croqui_selecionado = pacote
                        self.lista_croquis.setEnabled(True)
                        self._worker_abertura = None
                        self.accept()

                    def _ao_falhar(msg_erro: str) -> None:
                        self.lista_croquis.setEnabled(True)
                        self._worker_abertura = None
                        exibir_erro(
                            self,
                            "Erro",
                            f"Falha ao abrir croqui: {msg_erro}",
                            etapa="editor.tela_carregamento.abrir_croqui",
                            ja_reportado=True,
                        )

                    worker.sucesso.connect(_ao_concluir)
                    worker.erro.connect(_ao_falhar)
                    worker.start()
                    return

                from editor.core.carregador_croqui import carregar_pacote_croqui
                from editor.core.workspace import ExperimentalWorkspace

                ws_sync = ExperimentalWorkspace(caminho)
                self.pacote_croqui_selecionado = carregar_pacote_croqui(
                    ws_sync.obter_caminho_database(),
                    obter_commit_sha=ws_sync.obter_commit_base_sha,
                    flags_experimentais=self.flags_experimentais,
                )
                self.accept()
            except Exception as e:
                exibir_erro(
                    self,
                    "Erro",
                    f"Falha ao abrir croqui: {e}",
                    etapa="editor.tela_carregamento.abrir_croqui",
                    erro=e,
                )

    def atualizar_estado_vazio(self) -> None:
        tem_itens = self.lista_croquis.count() > 0
        self.lista_croquis.setVisible(tem_itens)
        self.label_historico_vazio.setVisible(not tem_itens)

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        from editor.plataforma import aplicar_icone_janela_nativa

        aplicar_icone_janela_nativa(int(self.winId()), self._caminho_icone_janela)

    def _ao_clicar_btn_assistente_ia(self) -> None:
        self.ao_clicar_criar_com_ia()

    def _garantir_servidor_mcp_para_painel_ia(self) -> tuple[int, bool]:
        """Garante o servidor MCP ativo e retorna `(porta, ativo)` para a aba MCP embutida."""
        from editor.mcp.sessao import obter_porta_primaria_ativa

        servidor = self.garantir_servidor_mcp(iniciar_rede=self._iniciar_rede_mcp_painel_ia)
        return obter_porta_primaria_ativa(
            porta_fallback=servidor.porta if servidor.esta_ativo else None,
            diretorio_base=servidor.diretorio_sessao,
        )

    def ao_clicar_criar_com_ia(self, *, iniciar_rede_mcp: bool = True) -> Any:
        """
        Alterna (abre/fecha) o painel lateral unificado do Assistente de IA (Chat ACP +
        Agente Externo MCP) na Tela de Abertura, restaurando a largura anterior ao fechar
        e mantendo a sessão ACP viva em memória.
        """
        if not self.flags_experimentais.acp:
            return None

        if not self.container_agente_ia.isHidden():
            self.container_agente_ia.hide()
            self.btn_criar_com_ia.setChecked(False)
            largura_alvo = self._largura_antes_painel_ia or 750
            self._largura_antes_painel_ia = None
            self.resize(largura_alvo, self.height())
            return self.painel_agente_ia

        from editor.ia.catalogo_acp import GestorCatalogoAcp
        from editor.ia.gerenciador_agente_ia import GerenciadorAgenteIa
        from editor.ia.preferencias_ia import RepositorioPreferenciasIa
        from editor.mcp.sessao import PORTA_MCP_PADRAO
        from editor.views.painel_agente_ia import WidgetPainelAgenteIa

        self._iniciar_rede_mcp_painel_ia = bool(iniciar_rede_mcp)
        servidor = self.garantir_servidor_mcp(iniciar_rede=iniciar_rede_mcp)
        porta_mcp = (
            int(servidor.porta) if servidor is not None and servidor.porta else PORTA_MCP_PADRAO
        )

        if self._gerenciador_agente_ia is None:
            dir_base: Path | None = None
            if self.storage is not None and hasattr(self.storage, "obter_diretorio_base"):
                cand = self.storage.obter_diretorio_base()
                if isinstance(cand, Path):
                    dir_base = cand
            if dir_base is None and isinstance(self._diretorio_sessao_mcp, Path):
                dir_base = self._diretorio_sessao_mcp
            self._gerenciador_agente_ia = GerenciadorAgenteIa(
                catalogo=GestorCatalogoAcp(diretorio_base=dir_base),
                repositorio_preferencias=RepositorioPreferenciasIa(diretorio_base=dir_base),
                parent=self,
            )
            self._gerenciador_agente_ia_proprio = True

        if self.painel_agente_ia is None:
            self.painel_agente_ia = WidgetPainelAgenteIa(
                gerenciador=self._gerenciador_agente_ia,
                chave_janela=self._chave_sessao_ia,
                porta_mcp=porta_mcp,
                id_croqui="",
                ao_solicitar_conexao_mcp=self._garantir_servidor_mcp_para_painel_ia,
                dir_sessao_mcp=servidor.diretorio_sessao if servidor is not None else None,
                carregar_catalogo_automatico=self._carregar_catalogo_ia_automatico,
                parent=self.container_agente_ia,
            )
            self._layout_agente_ia.addWidget(self.painel_agente_ia)

        self._largura_antes_painel_ia = self.width()
        self.container_agente_ia.show()
        self.btn_criar_com_ia.setChecked(True)
        self.resize(max(self.width(), 1120), self.height())
        return self.painel_agente_ia

    def _encerrar_recursos_agente_ia(self) -> None:
        """Encerra o painel ACP e limpa a pasta temporária `cwd` caso não tenha havido handoff."""
        if self.painel_agente_ia is not None:
            self.painel_agente_ia.encerrar()
        if self._gerenciador_agente_ia is not None and not self._handoff_preparado:
            self._gerenciador_agente_ia.encerrar_sessao_janela(self._chave_sessao_ia)
            if self._gerenciador_agente_ia_proprio:
                self._gerenciador_agente_ia.encerrar()

    def reject(self) -> None:
        self._encerrar_recursos_agente_ia()
        super().reject()

    def accept(self) -> None:
        self._encerrar_recursos_agente_ia()
        super().accept()

    def closeEvent(self, event: Any) -> None:
        self._encerrar_recursos_agente_ia()
        super().closeEvent(event)

    def _abrir_croqui_via_mcp(self, caminho: Path) -> dict[str, Any]:
        """Seleciona o croqui solicitado via MCP, prepara handoff da sessão ACP e aceita o diálogo."""
        if self._gerenciador_agente_ia is not None and self.painel_agente_ia is not None:
            self._handoff_preparado = bool(
                self._gerenciador_agente_ia.preparar_handoff(self._chave_sessao_ia)
            )
        self.caminho_croqui_selecionado = caminho
        self.accept()
        return {"janela_aberta": True}

    def garantir_servidor_mcp(self, iniciar_rede: bool = True) -> Any:
        """Garante que o servidor MCP esteja configurado com as ferramentas globais da TelaDeCarregamento."""
        from editor.mcp.despachante import DespachanteQt
        from editor.mcp.ferramentas_ciclo_vida import registrar_ferramentas_gestao_croquis
        from editor.mcp.ferramentas_conhecimento import registrar_ferramentas_conhecimento
        from editor.mcp.servidor import ServidorMCP

        if self.servidor_mcp is None:
            self.servidor_mcp = ServidorMCP(
                despachante=DespachanteQt(),
                diretorio_sessao=self._diretorio_sessao_mcp,
            )
        self.servidor_mcp.definir_croqui_ativo("", croqui_aberto=False)
        registrar_ferramentas_conhecimento(
            self.servidor_mcp,
            flags_experimentais=self.flags_experimentais,
        )
        registrar_ferramentas_gestao_croquis(
            servidor=self.servidor_mcp,
            storage=self.storage,
            usuario=self.usuario,
            callback_abrir_croqui=self._abrir_croqui_via_mcp,
        )
        if iniciar_rede and not self.servidor_mcp.esta_ativo:
            self.servidor_mcp.iniciar()
        return self.servidor_mcp

    def ao_clicar_conectar_mcp(self) -> None:
        """Inicia o servidor MCP (se necessário) e abre o diálogo de instruções de conexão."""
        from editor.mcp.sessao import obter_porta_primaria_ativa
        from editor.views.dialogos.dialogo_conexao_mcp import DialogoConexaoMcp

        servidor = self.garantir_servidor_mcp(iniciar_rede=True)
        porta_exibida, ativo = obter_porta_primaria_ativa(
            porta_fallback=servidor.porta if servidor.esta_ativo else None,
            diretorio_base=servidor.diretorio_sessao,
        )
        dialogo = DialogoConexaoMcp(
            porta=porta_exibida,
            servidor_ativo=ativo,
            dir_sessao=servidor.diretorio_sessao,
            parent=self,
        )
        dialogo.exec()
