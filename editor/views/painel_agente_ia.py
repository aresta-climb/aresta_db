# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Painel lateral Qt nativo do Assistente de IA embutido via ACP + MCP."""

from __future__ import annotations

import shlex
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QThread, QTimer, Signal, Slot
from PySide6.QtGui import QCloseEvent, QDragEnterEvent, QDropEvent, QKeyEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDockWidget,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from editor.core.historico import (
    GerenciadorHistorico,
    RastreadorTurnoHistorico,
    StatusDesfazerTurnoIa,
)
from editor.ia.catalogo_acp import (
    ID_AGENTE_RECOMENDADO,
    ComandoAgenteResolvido,
    ErroCatalogoAcp,
    GestorCatalogoAcp,
    InfoAgenteAcp,
    preparar_comando_subprocesso,
)
from editor.ia.cliente_acp import (
    EventoFerramentaAcp,
    MetodoAuthAcp,
    ModeloDisponivelAcp,
    PedidoConfirmacaoAcp,
)
from editor.ia.gerenciador_agente_ia import GerenciadorAgenteIa, SessaoChatJanela
from editor.views.dialogos.dialogo_conexao_mcp import WidgetConexaoMcp
from editor.views.dialogos_mensagem import BotaoPadrao, confirmar_acao
from editor.views.dialogos_sistema import selecionar_arquivo_abrir

_EXTENSOES_ANEXO_ACEITAS: frozenset[str] = frozenset(
    {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".gpx"}
)
_THREADS_ORFAS_EM_ENCERRAMENTO: set[QThread] = set()


def _aguardar_ou_reter_thread(thread: QThread, *, timeout_ms: int = 2000) -> None:
    """Aguarda `QThread` após desconectar os slots do painel; se seguir ativa, retém referência até `finished`."""
    if thread.wait(timeout_ms):
        return
    _THREADS_ORFAS_EM_ENCERRAMENTO.add(thread)
    thread.finished.connect(lambda: _THREADS_ORFAS_EM_ENCERRAMENTO.discard(thread))


def _selecionar_arquivo_anexo_padrao(parent: QWidget | None) -> str:
    caminho, _ = selecionar_arquivo_abrir(
        parent,
        "Anexar arquivo para o Agente de IA",
        "",
        "Anexos suportados (*.pdf *.png *.jpg *.jpeg *.webp *.gif *.gpx);;Todos (*)",
    )
    return str(caminho or "")


def _confirmar_undo_intercalado_padrao(parent: QWidget | None, mensagem: str) -> bool:
    resp = confirmar_acao(
        parent,
        "Confirmar Reversão com Edições Manuais",
        mensagem,
        botoes=BotaoPadrao.Yes | BotaoPadrao.No,
        botao_padrao=BotaoPadrao.No,
    )
    return bool(resp == BotaoPadrao.Yes)


def _extrair_anexos_validos(urls: list[Any]) -> list[Path]:
    return [
        caminho
        for url in urls
        if url.isLocalFile()
        and (caminho := Path(url.toLocalFile())).suffix.lower() in _EXTENSOES_ANEXO_ACEITAS
        and caminho.is_file()
    ]


class _CampoMensagemChat(QPlainTextEdit):
    """Campo de entrada multi-linha onde Enter envia e Shift+Enter insere quebra de linha."""

    enviar_solicitado = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
            event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            event.accept()
            self.enviar_solicitado.emit()
            return
        super().keyPressEvent(event)


class CardFerramentaAcp(QFrame):
    """Card compacto exibindo o progresso e status de uma chamada de ferramenta MCP/ACP."""

    def __init__(self, evento: EventoFerramentaAcp, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CardFerramentaAcp")
        self.setStyleSheet(
            "QFrame#CardFerramentaAcp { background: #f1f5f9; border: 1px solid #cbd5e1; "
            "border-radius: 6px; padding: 4px 8px; }"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        self.label_titulo = QLabel()
        self.label_titulo.setWordWrap(True)
        self.label_titulo.setStyleSheet("color: #334155; font-size: 11px;")
        layout.addWidget(self.label_titulo)
        self.atualizar(evento)

    def atualizar(self, evento: EventoFerramentaAcp) -> None:
        rotulo_status = {
            "completed": "concluída",
            "failed": "falhou",
            "in_progress": "em andamento",
        }.get(evento.status, evento.status)
        icone = (
            "✅" if evento.status == "completed" else ("❌" if evento.status == "failed" else "⚙️")
        )
        self.label_titulo.setText(f"{icone} {evento.titulo or evento.nome} — {rotulo_status}")


class CardConfirmacaoAcp(QFrame):
    """Card inline no chat solicitando aprovação explícita para ações externas irreversíveis."""

    decidido = Signal(str, bool)

    def __init__(self, pedido: PedidoConfirmacaoAcp, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.pedido = pedido
        self.setObjectName("CardConfirmacaoAcp")
        self.setStyleSheet(
            "QFrame#CardConfirmacaoAcp { background: #fffbeb; border: 1px solid #f59e0b; "
            "border-radius: 8px; padding: 8px; }"
        )
        layout = QVBoxLayout(self)
        layout.setSpacing(6)

        lbl_titulo = QLabel(f"<b>Confirmação necessária:</b> {pedido.ferramenta}")
        lbl_titulo.setWordWrap(True)
        lbl_motivo = QLabel(pedido.motivo)
        lbl_motivo.setWordWrap(True)
        lbl_motivo.setStyleSheet("color: #78350f; font-size: 11px;")
        layout.addWidget(lbl_titulo)
        layout.addWidget(lbl_motivo)

        linha_botoes = QHBoxLayout()
        self.btn_aprovar = QPushButton("Aprovar")
        self.btn_aprovar.setStyleSheet(
            "background: #16a34a; color: #ffffff; font-weight: bold; border-radius: 4px; padding: 5px 10px;"
        )
        self.btn_recusar = QPushButton("Recusar")
        self.btn_recusar.setStyleSheet(
            "background: #dc2626; color: #ffffff; font-weight: bold; border-radius: 4px; padding: 5px 10px;"
        )
        self.label_decisao = QLabel("")
        self.label_decisao.setStyleSheet("font-size: 11px; color: #475569;")
        self.label_decisao.hide()

        self.btn_aprovar.clicked.connect(lambda: self._responder(True))
        self.btn_recusar.clicked.connect(lambda: self._responder(False))

        linha_botoes.addWidget(self.btn_aprovar)
        linha_botoes.addWidget(self.btn_recusar)
        linha_botoes.addStretch()
        layout.addLayout(linha_botoes)
        layout.addWidget(self.label_decisao)

    def _responder(self, aprovado: bool) -> None:
        self.btn_aprovar.setEnabled(False)
        self.btn_recusar.setEnabled(False)
        self.label_decisao.setText(
            "Aprovado pelo usuário." if aprovado else "Recusado pelo usuário."
        )
        self.label_decisao.show()
        self.decidido.emit(self.pedido.id_pedido, aprovado)


class _CardMensagemAssistente(QFrame):
    """Card de resposta do assistente com renderização Markdown e atualização coalescida."""

    def __init__(self, texto_inicial: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("CardMensagemAssistente")
        self.setStyleSheet(
            "QFrame#CardMensagemAssistente { background: #ffffff; border: 1px solid #e2e8f0; "
            "border-radius: 8px; padding: 6px; }"
        )
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(8, 6, 8, 6)
        self._layout.setSpacing(6)

        self.label_pensamento = QLabel("")
        self.label_pensamento.setWordWrap(True)
        self.label_pensamento.setStyleSheet("color: #64748b; font-size: 11px; font-style: italic;")
        self.label_pensamento.hide()
        self._layout.addWidget(self.label_pensamento)

        self.visor_texto = QTextBrowser()
        self.visor_texto.setOpenExternalLinks(True)
        self.visor_texto.setFrameShape(QFrame.Shape.NoFrame)
        self.visor_texto.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.visor_texto.setStyleSheet("background: transparent; color: #0f172a; font-size: 12px;")
        self._layout.addWidget(self.visor_texto)

        self._texto_acumulado: str = ""
        self._pensamento_acumulado: str = ""
        if texto_inicial:
            self.acrescentar_texto(texto_inicial)

    def acrescentar_pensamento(self, pedaco: str) -> None:
        self._pensamento_acumulado += pedaco
        self.label_pensamento.setText(f"💭 {self._pensamento_acumulado.strip()}")
        self.label_pensamento.show()

    def acrescentar_texto(self, pedaco: str) -> None:
        self._texto_acumulado += pedaco
        self.visor_texto.setMarkdown(self._texto_acumulado)
        altura_doc = int(self.visor_texto.document().size().height()) + 14
        self.visor_texto.setFixedHeight(max(32, min(altura_doc, 480)))

    def adicionar_widget_rodape(self, widget: QWidget) -> None:
        self._layout.addWidget(widget)


class ThreadCarregarCatalogoAcp(QThread):
    """Thread Qt dedicada à consulta assíncrona do catálogo ACP."""

    catalogo_carregado = Signal(list, object)

    def __init__(
        self,
        *,
        gerenciador: GerenciadorAgenteIa,
        forcar_atualizacao: bool,
    ) -> None:
        super().__init__()
        self.setObjectName("aresta-catalogo-acp")
        self._gerenciador = gerenciador
        self._forcar_atualizacao = forcar_atualizacao

    def run(self) -> None:
        sys.settrace(sys.gettrace() or threading.gettrace())
        self._executar_carregamento()

    def _executar_carregamento(self) -> None:
        agentes, aviso = self._gerenciador.carregar_catalogo_agentes(
            forcar_atualizacao=self._forcar_atualizacao
        )
        self.catalogo_carregado.emit(agentes, aviso)


class ThreadInstalarAgenteAcp(QThread):
    """Thread Qt dedicada ao download e verificação SHA-256 de agente ACP."""

    instalacao_progresso = Signal(int, int)
    instalacao_concluida = Signal(str, str, list)

    def __init__(
        self,
        *,
        catalogo: GestorCatalogoAcp,
        agente: InfoAgenteAcp,
    ) -> None:
        super().__init__()
        self.setObjectName("aresta-instalar-acp")
        self._catalogo = catalogo
        self._agente = agente

    def _emitir_progresso(self, lidos: int, total: int) -> None:
        self.instalacao_progresso.emit(lidos, total)

    def run(self) -> None:
        sys.settrace(sys.gettrace() or threading.gettrace())
        self._executar_instalacao()

    def _executar_instalacao(self) -> None:
        try:
            self._catalogo.instalar_agente_binario(
                self._agente,
                ao_progresso=self._emitir_progresso,
            )
            agentes_atualizados, _aviso = self._catalogo.carregar_catalogo(forcar_atualizacao=False)
            self.instalacao_concluida.emit(self._agente.id, "", agentes_atualizados)
        except ErroCatalogoAcp as exc:
            self.instalacao_concluida.emit(self._agente.id, str(exc), [])


class WidgetPainelAgenteIa(QWidget):
    """
    Interface completa em widgets Qt nativos do assistente de IA ACP embutido no Editor.
    Reutilizável tanto no `PainelAgenteIa` (`QDockWidget` direito) quanto na `TelaDeCarregamento`.
    """

    def __init__(
        self,
        *,
        gerenciador: GerenciadorAgenteIa,
        chave_janela: str,
        porta_mcp: int,
        id_croqui: str = "",
        nome_croqui: str = "",
        historico: GerenciadorHistorico | None = None,
        ao_solicitar_conexao_mcp: Callable[[], Any] | None = None,
        dir_sessao_mcp: Path | None = None,
        selecionador_arquivo: Callable[[], str] | None = None,
        confirmador_undo_intercalado: Callable[[str], bool] | None = None,
        carregar_catalogo_automatico: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.gerenciador = gerenciador
        self.chave_janela = chave_janela
        self.porta_mcp = porta_mcp
        self.id_croqui = id_croqui
        self.nome_croqui = nome_croqui
        self.historico = historico
        self._ao_solicitar_conexao_mcp = ao_solicitar_conexao_mcp
        self._dir_sessao_mcp = dir_sessao_mcp
        self._selecionador_arquivo: Callable[[], str] | None = selecionador_arquivo or (
            lambda: _selecionar_arquivo_anexo_padrao(self)
        )
        self._confirmador_undo: Callable[[str], bool] | None = confirmador_undo_intercalado or (
            lambda msg: _confirmar_undo_intercalado_padrao(self, msg)
        )

        self.agentes_catalogo: list[InfoAgenteAcp] = []
        self.cards_confirmacao: list[CardConfirmacaoAcp] = []
        self.botoes_desfazer_turno: list[QPushButton] = []
        self._cards_ferramentas: dict[str, CardFerramentaAcp] = {}
        self._card_assistente_atual: _CardMensagemAssistente | None = None
        self._buffer_stream: list[str] = []
        self._prompt_pendente_pos_sessao: str | None = None
        self._acao_banner_atual: Callable[[], Any] | None = None
        self._metodos_auth_pendentes: list[MetodoAuthAcp] = []
        self._atualizando_modelos: bool = False
        self._encerrado: bool = False
        self._threads_catalogo: list[ThreadCarregarCatalogoAcp] = []
        self._threads_instalacao: list[ThreadInstalarAgenteAcp] = []

        self.setAcceptDrops(True)
        self._timer_stream = QTimer(self)
        self._timer_stream.setSingleShot(True)
        self._timer_stream.setInterval(25)
        self._timer_stream.timeout.connect(self._descarregar_buffer_stream)

        self._montar_interface()
        self._conectar_sinais()

        if self.gerenciador.esta_conectado:
            self._ao_estado_conexao_alterado(True, self.gerenciador.nome_agente_ativo)
        elif carregar_catalogo_automatico:
            self.carregar_catalogo_async()

    def _montar_interface(self) -> None:
        layout_raiz = QVBoxLayout(self)
        layout_raiz.setContentsMargins(8, 8, 8, 8)
        layout_raiz.setSpacing(6)

        # Barra compacta de 2 modos: Chat no Editor (ACP) | Agente Externo (MCP)
        barra_modos = QHBoxLayout()
        barra_modos.setSpacing(4)
        estilo_modo = (
            "QPushButton { padding: 5px 8px; font-size: 11px; color: #334155; "
            "background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 5px; }"
            "QPushButton:hover { background: #e2e8f0; }"
            "QPushButton:checked { background: #e7f1ff; border-color: #2b579a; "
            "color: #1e4079; font-weight: bold; }"
        )
        self.btn_modo_chat = QPushButton("Chat no Editor")
        self.btn_modo_chat.setCheckable(True)
        self.btn_modo_chat.setChecked(True)
        self.btn_modo_chat.setStyleSheet(estilo_modo)
        self.btn_modo_chat.clicked.connect(self._selecionar_modo_chat)

        self.btn_modo_mcp = QPushButton("Agente Externo (MCP)")
        self.btn_modo_mcp.setCheckable(True)
        self.btn_modo_mcp.setStyleSheet(estilo_modo)
        self.btn_modo_mcp.clicked.connect(self._selecionar_modo_mcp)

        barra_modos.addWidget(self.btn_modo_chat, stretch=1)
        barra_modos.addWidget(self.btn_modo_mcp, stretch=1)
        layout_raiz.addLayout(barra_modos)

        self.paginas_modo = QStackedWidget()

        # Página 0 de modo: Chat no Editor (ACP)
        self.pagina_modo_chat = QWidget()
        layout_chat_raiz = QVBoxLayout(self.pagina_modo_chat)
        layout_chat_raiz.setContentsMargins(0, 0, 0, 0)
        layout_chat_raiz.setSpacing(6)

        # Cabeçalho compacto
        cabecalho = QHBoxLayout()
        self.label_status_agente = QLabel("Desconectado")
        self.label_status_agente.setStyleSheet(
            "font-weight: bold; color: #1e293b; font-size: 12px;"
        )
        cabecalho.addWidget(self.label_status_agente, stretch=1)

        self.btn_nova_conversa = QPushButton("Nova conversa")
        self.btn_nova_conversa.setEnabled(False)
        self.btn_nova_conversa.clicked.connect(self._ao_nova_conversa)
        cabecalho.addWidget(self.btn_nova_conversa)

        self.btn_configuracoes = QPushButton("⚙")
        self.btn_configuracoes.setToolTip("Configurações do Assistente de IA")
        self.btn_configuracoes.setFixedSize(34, 28)
        self.btn_configuracoes.setStyleSheet(
            "QPushButton { padding: 0px; font-size: 14px; }"
            "QPushButton::menu-indicator { image: none; width: 0px; }"
        )
        self.menu_configuracoes = QMenu(self)
        self.acao_trocar_agente = self.menu_configuracoes.addAction("Trocar agente / Configurar...")
        self.acao_trocar_agente.triggered.connect(self._mostrar_tela_conexao)
        self.acao_reiniciar_agente = self.menu_configuracoes.addAction("Reiniciar agente")
        self.acao_reiniciar_agente.triggered.connect(self._ao_reiniciar_agente)
        self.menu_configuracoes.addSeparator()
        self.acao_mcp_externo = self.menu_configuracoes.addAction(
            "Conectar Agente Externo (MCP)..."
        )
        self.acao_mcp_externo.triggered.connect(self._abrir_mcp_externo)
        self.btn_configuracoes.setMenu(self.menu_configuracoes)
        cabecalho.addWidget(self.btn_configuracoes)
        layout_chat_raiz.addLayout(cabecalho)

        # Indicador de uso de contexto
        self.label_uso_contexto = QLabel("")
        self.label_uso_contexto.setStyleSheet("color: #64748b; font-size: 10px;")
        self.label_uso_contexto.hide()
        self.barra_uso_contexto = QProgressBar()
        self.barra_uso_contexto.setFixedHeight(6)
        self.barra_uso_contexto.setTextVisible(False)
        self.barra_uso_contexto.hide()
        layout_chat_raiz.addWidget(self.label_uso_contexto)
        layout_chat_raiz.addWidget(self.barra_uso_contexto)

        # Banner explícito de alertas (offline, login expirado, crash)
        self.banner_alerta = QFrame()
        self.banner_alerta.setStyleSheet(
            "QFrame { background: #fef2f2; border: 1px solid #fca5a5; border-radius: 6px; padding: 6px; }"
        )
        lay_banner = QVBoxLayout(self.banner_alerta)
        lay_banner.setContentsMargins(6, 4, 6, 4)
        lay_banner.setSpacing(4)
        self.label_banner = QLabel("")
        self.label_banner.setWordWrap(True)
        self.label_banner.setStyleSheet("color: #991b1b; font-size: 11px;")
        self.btn_acao_banner = QPushButton("")
        self.btn_acao_banner.hide()
        self.btn_acao_banner.clicked.connect(self._executar_acao_banner)
        lay_banner.addWidget(self.label_banner)
        lay_banner.addWidget(self.btn_acao_banner)
        self.banner_alerta.hide()
        layout_chat_raiz.addWidget(self.banner_alerta)

        # Pilha principal: 0 = Desconectado / Setup, 1 = Chat conectado
        self.paginas = QStackedWidget()
        self._montar_pagina_desconectado()
        self._montar_pagina_chat()
        self.paginas.addWidget(self.pagina_desconectado)
        self.paginas.addWidget(self.pagina_chat)
        layout_chat_raiz.addWidget(self.paginas, stretch=1)

        # Página 1 de modo: Agente Externo (MCP) embutido sem modal sobreposto
        self.widget_conexao_mcp = WidgetConexaoMcp(
            porta=self.porta_mcp,
            servidor_ativo=True,
            dir_sessao=self._dir_sessao_mcp,
            exibir_titulo=False,
            parent=self,
        )

        self.paginas_modo.addWidget(self.pagina_modo_chat)
        self.paginas_modo.addWidget(self.widget_conexao_mcp)
        layout_raiz.addWidget(self.paginas_modo, stretch=1)

    def _montar_pagina_desconectado(self) -> None:
        self.pagina_desconectado = QWidget()
        lay = QVBoxLayout(self.pagina_desconectado)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        lay.setSpacing(10)

        lbl_titulo = QLabel("<h3>✨ Assistente de IA no Editor</h3>")
        lbl_titulo.setWordWrap(True)
        lbl_desc = QLabel(
            "Conecte seu próprio agente ACP para editar vias, converter PDFs em croquis, "
            "avaliar betas e gerar descrições de Pull Request diretamente aqui — sem custo extra "
            "e com acesso restrito exclusivamente ao croqui aberto."
        )
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet("color: #475569; font-size: 12px;")
        lay.addWidget(lbl_titulo)
        lay.addWidget(lbl_desc)

        self.btn_conectar_antigravity = QPushButton("Conectar Google Antigravity")
        self.btn_conectar_antigravity.setStyleSheet(
            "QPushButton { background: #2b579a; color: #ffffff; font-weight: bold; "
            "border-radius: 6px; padding: 10px 14px; }"
            "QPushButton:hover { background: #1e4079; }"
        )
        self.btn_conectar_antigravity.clicked.connect(self._ao_clicar_antigravity)
        lay.addWidget(self.btn_conectar_antigravity)

        self.label_progresso_instalacao = QLabel("")
        self.label_progresso_instalacao.setWordWrap(True)
        self.label_progresso_instalacao.setStyleSheet("color: #334155; font-size: 11px;")
        self.label_progresso_instalacao.hide()
        self.barra_instalacao = QProgressBar()
        self.barra_instalacao.setRange(0, 100)
        self.barra_instalacao.hide()
        lay.addWidget(self.label_progresso_instalacao)
        lay.addWidget(self.barra_instalacao)

        self.btn_outros_agentes = QPushButton("▶ Usar outro agente (ACP Registry ou comando)")
        self.btn_outros_agentes.setFlat(True)
        self.btn_outros_agentes.setStyleSheet(
            "text-align: left; color: #2b579a; font-weight: bold;"
        )
        self.btn_outros_agentes.clicked.connect(self._alternar_outros_agentes)
        lay.addWidget(self.btn_outros_agentes)

        self.container_outros_agentes = QFrame()
        lay_outros = QVBoxLayout(self.container_outros_agentes)
        lay_outros.setContentsMargins(6, 6, 6, 6)
        lay_outros.setSpacing(6)
        self.lista_outros_agentes = QListWidget()
        self.lista_outros_agentes.setMaximumHeight(130)
        self.lista_outros_agentes.itemDoubleClicked.connect(self._ao_duplo_clique_outro_agente)
        lay_outros.addWidget(self.lista_outros_agentes)

        self.btn_conectar_selecionado = QPushButton("Conectar agente selecionado")
        self.btn_conectar_selecionado.clicked.connect(self._ao_conectar_outro_selecionado)
        lay_outros.addWidget(self.btn_conectar_selecionado)

        lbl_custom = QLabel("<b>Comando ACP customizado:</b>")
        self.edit_comando_custom = QLineEdit()
        self.edit_comando_custom.setPlaceholderText("Ex.: agy, claude-agent-acp, gemini")
        self.edit_args_custom = QLineEdit()
        self.edit_args_custom.setPlaceholderText("Argumentos (ex.: acp)")
        self.btn_conectar_custom = QPushButton("Conectar comando customizado")
        self.btn_conectar_custom.clicked.connect(self._ao_conectar_comando_custom)
        lay_outros.addWidget(lbl_custom)
        lay_outros.addWidget(self.edit_comando_custom)
        lay_outros.addWidget(self.edit_args_custom)
        lay_outros.addWidget(self.btn_conectar_custom)
        self.container_outros_agentes.hide()
        lay.addWidget(self.container_outros_agentes)
        lay.addStretch()

    def _montar_pagina_chat(self) -> None:
        self.pagina_chat = QWidget()
        lay = QVBoxLayout(self.pagina_chat)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        self.area_mensagens = QScrollArea()
        self.area_mensagens.setWidgetResizable(True)
        self.area_mensagens.setFrameShape(QFrame.Shape.NoFrame)
        self._container_mensagens = QWidget()
        self.layout_mensagens = QVBoxLayout(self._container_mensagens)
        self.layout_mensagens.setContentsMargins(2, 2, 2, 2)
        self.layout_mensagens.setSpacing(8)
        self.layout_mensagens.addStretch()
        self.area_mensagens.setWidget(self._container_mensagens)
        lay.addWidget(self.area_mensagens, stretch=1)

        self.label_anexos = QLabel("")
        self.label_anexos.setWordWrap(True)
        self.label_anexos.setStyleSheet(
            "background: #eff6ff; color: #1d4ed8; border-radius: 4px; padding: 4px 6px; font-size: 11px;"
        )
        self.label_anexos.hide()
        lay.addWidget(self.label_anexos)

        linha_controles = QHBoxLayout()
        self.combo_modelo = QComboBox()
        self.combo_modelo.currentIndexChanged.connect(self._ao_modelo_alterado)
        linha_controles.addWidget(self.combo_modelo, stretch=1)

        self.btn_anexar = QPushButton("📎 Anexar")
        self.btn_anexar.clicked.connect(self._ao_clicar_anexar)
        linha_controles.addWidget(self.btn_anexar)
        lay.addLayout(linha_controles)

        self.edit_mensagem = _CampoMensagemChat()
        self.edit_mensagem.setPlaceholderText(
            "Peça para editar vias, analisar um PDF ou avaliar betas... (Enter envia)"
        )
        self.edit_mensagem.setFixedHeight(72)
        self.edit_mensagem.enviar_solicitado.connect(self._ao_enviar_mensagem)
        lay.addWidget(self.edit_mensagem)

        linha_envio = QHBoxLayout()
        linha_envio.addStretch()
        self.btn_parar = QPushButton("Parar")
        self.btn_parar.setStyleSheet(
            "background: #dc2626; color: #ffffff; font-weight: bold; border-radius: 4px; padding: 6px 12px;"
        )
        self.btn_parar.hide()
        self.btn_parar.clicked.connect(self._ao_parar_turno)

        self.btn_enviar = QPushButton("Enviar")
        self.btn_enviar.setStyleSheet(
            "background: #2b579a; color: #ffffff; font-weight: bold; border-radius: 4px; padding: 6px 14px;"
        )
        self.btn_enviar.clicked.connect(self._ao_enviar_mensagem)
        linha_envio.addWidget(self.btn_parar)
        linha_envio.addWidget(self.btn_enviar)
        lay.addLayout(linha_envio)

    def _conectar_sinais(self) -> None:
        self.gerenciador.estado_conexao_alterado.connect(self._ao_estado_conexao_alterado)
        self.gerenciador.sessao_pronta.connect(self._ao_sessao_pronta)
        self.gerenciador.texto_recebido.connect(self._ao_texto_recebido)
        self.gerenciador.pensamento_recebido.connect(self._ao_pensamento_recebido)
        self.gerenciador.ferramenta_atualizada.connect(self._ao_ferramenta_atualizada)
        self.gerenciador.confirmacao_requerida.connect(self._ao_confirmacao_requerida)
        self.gerenciador.uso_contexto_atualizado.connect(self._ao_uso_contexto)
        self.gerenciador.turno_concluido.connect(self._ao_turno_concluido)
        self.gerenciador.autenticacao_necessaria.connect(self._ao_autenticacao_necessaria)
        self.gerenciador.autenticacao_concluida.connect(self._ao_autenticacao_concluida)
        self.gerenciador.erro_ocorrido.connect(self._ao_erro_ocorrido)

    # -- Gestão de catálogo e instalação em background --

    def carregar_catalogo_async(self, *, forcar_atualizacao: bool = False) -> None:
        """Consulta o catálogo ACP em `QThread` fora da thread principal Qt (`< 8 ms`)."""
        thread = ThreadCarregarCatalogoAcp(
            gerenciador=self.gerenciador,
            forcar_atualizacao=forcar_atualizacao,
        )
        thread.catalogo_carregado.connect(
            self._ao_catalogo_carregado, Qt.ConnectionType.QueuedConnection
        )
        self._threads_catalogo.append(thread)
        thread.start()

    @Slot(list, object)
    def _ao_catalogo_carregado(self, agentes: list[InfoAgenteAcp], aviso: str | None) -> None:
        self.agentes_catalogo = list(agentes)
        if aviso:
            self._exibir_banner(aviso)

        antigravity = next((a for a in agentes if a.id == ID_AGENTE_RECOMENDADO), None)
        if (
            antigravity is not None
            and not antigravity.instalado
            and antigravity.pode_instalar_binario
        ):
            self.btn_conectar_antigravity.setText("Instalar e Conectar Google Antigravity")
        else:
            self.btn_conectar_antigravity.setText("Conectar Google Antigravity")

        self.lista_outros_agentes.clear()
        for ag in agentes:
            if ag.id == ID_AGENTE_RECOMENDADO:
                continue
            status = (
                "instalado"
                if ag.instalado
                else ("instalação 1 clique" if ag.pode_instalar_binario else "manual")
            )
            item = QListWidgetItem(f"{ag.nome} ({status})")
            item.setData(Qt.ItemDataRole.UserRole, ag.id)
            self.lista_outros_agentes.addItem(item)

    def _alternar_outros_agentes(self) -> None:
        visivel = self.container_outros_agentes.isHidden()
        self.container_outros_agentes.setVisible(visivel)
        seta = "▼" if visivel else "▶"
        self.btn_outros_agentes.setText(f"{seta} Usar outro agente (ACP Registry ou comando)")

    def _ao_clicar_antigravity(self) -> None:
        self.conectar_agente_por_id(ID_AGENTE_RECOMENDADO)

    def _ao_duplo_clique_outro_agente(self, item: QListWidgetItem) -> None:
        agente_id = str(item.data(Qt.ItemDataRole.UserRole) or "")
        self.conectar_agente_por_id(agente_id)

    def _ao_conectar_outro_selecionado(self) -> None:
        item = self.lista_outros_agentes.currentItem()
        if item is not None:
            self.conectar_agente_por_id(str(item.data(Qt.ItemDataRole.UserRole) or ""))

    def conectar_agente_por_id(self, agente_id: str) -> None:
        """Conecta um agente já instalado ou dispara instalação verificada por SHA-256 em background."""
        agente = next((a for a in self.agentes_catalogo if a.id == agente_id), None)
        if agente is None:
            self._exibir_banner(f"Agente '{agente_id}' não está disponível no catálogo atual.")
            return
        if agente.instalado:
            self._conectar_info_agente(agente)
            return
        if not agente.pode_instalar_binario:
            self._exibir_banner(
                f"O agente '{agente.nome}' não possui instalador automático para esta plataforma. "
                "Instale-o manualmente ou informe um comando customizado."
            )
            return
        self._instalar_agente_async(agente)

    def _conectar_info_agente(self, agente: InfoAgenteAcp) -> None:
        cmd, args, t_kwargs = preparar_comando_subprocesso(
            agente.comando,
            agente.args,
            sistema=self.gerenciador.catalogo.sistema_atual,
        )
        self.label_status_agente.setText(f"Conectando {agente.nome}...")
        self._ocultar_banner()
        self.gerenciador.conectar_agente(
            ComandoAgenteResolvido(
                agente_id=agente.id,
                nome_exibicao=agente.nome,
                comando=cmd,
                args=args,
                transport_kwargs=t_kwargs,
            )
        )

    def _instalar_agente_async(self, agente: InfoAgenteAcp) -> None:
        self.btn_conectar_antigravity.setEnabled(False)
        self.label_progresso_instalacao.setText(
            f"Baixando e verificando {agente.nome} (SHA-256)..."
        )
        self.label_progresso_instalacao.show()
        self.barra_instalacao.setValue(0)
        self.barra_instalacao.show()

        thread = ThreadInstalarAgenteAcp(
            catalogo=self.gerenciador.catalogo,
            agente=agente,
        )
        thread.instalacao_progresso.connect(
            self._ao_progresso_instalacao, Qt.ConnectionType.QueuedConnection
        )
        thread.instalacao_concluida.connect(
            self._ao_instalacao_concluida, Qt.ConnectionType.QueuedConnection
        )
        self._threads_instalacao.append(thread)
        thread.start()

    @Slot(int, int)
    def _ao_progresso_instalacao(self, lidos: int, total: int) -> None:
        pct = int((lidos * 100) / total) if total > 0 else 50
        self.barra_instalacao.setValue(min(100, pct))

    @Slot(str, str, list)
    def _ao_instalacao_concluida(
        self, agente_id: str, erro: str, agentes: list[InfoAgenteAcp]
    ) -> None:
        self.btn_conectar_antigravity.setEnabled(True)
        self.barra_instalacao.hide()
        self.label_progresso_instalacao.hide()
        if erro:
            self._exibir_banner(f"Falha na instalação: {erro}")
            return
        self._ao_catalogo_carregado(agentes, None)
        agente = next(a for a in agentes if a.id == agente_id and a.instalado)
        self._conectar_info_agente(agente)

    def _ao_conectar_comando_custom(self) -> None:
        cmd_bruto = self.edit_comando_custom.text().strip()
        if not cmd_bruto:
            self._exibir_banner("Informe o executável do agente ACP customizado.")
            return
        args_brutos = (
            shlex.split(self.edit_args_custom.text().strip())
            if self.edit_args_custom.text().strip()
            else []
        )
        cmd, args, t_kwargs = preparar_comando_subprocesso(
            cmd_bruto,
            args_brutos,
            sistema=self.gerenciador.catalogo.sistema_atual,
        )
        self.label_status_agente.setText("Conectando agente customizado...")
        self._ocultar_banner()
        self.gerenciador.conectar_agente(
            ComandoAgenteResolvido(
                agente_id="customizado",
                nome_exibicao="Agente Customizado",
                comando=cmd,
                args=args,
                transport_kwargs=t_kwargs,
            )
        )

    # -- Sessão, Handoff e Chat --

    def anexar_sessao_existente(self, sessao: SessaoChatJanela) -> None:
        """Restaura visualmente uma sessão transferida por handoff (ex.: TelaDeCarregamento -> JanelaPrincipal)."""
        self.chave_janela = sessao.chave_janela
        self.id_croqui = sessao.id_croqui
        self.nome_croqui = sessao.nome_croqui
        self.porta_mcp = sessao.porta_mcp
        self.historico = sessao.historico
        self._limpar_mensagens_ui()
        for msg in sessao.transcript:
            if msg.papel == "usuario":
                self._adicionar_bolha_usuario(msg.conteudo)
            else:
                card = _CardMensagemAssistente(msg.conteudo)
                self._inserir_widget_mensagem(card)
                if msg.rastreador_turno is not None and msg.rastreador_turno.tem_alteracoes_mcp:
                    self._adicionar_botao_desfazer(
                        card, msg.rastreador_turno, cancelado=msg.cancelado
                    )
        if sessao.em_andamento:
            self._card_assistente_atual = _CardMensagemAssistente(
                "".join(sessao.buffer_resposta_atual)
            )
            self._inserir_widget_mensagem(self._card_assistente_atual)
            self.btn_enviar.hide()
            self.btn_parar.show()
        self._preencher_modelos(sessao.modelos_disponiveis, aplicar_na_sessao=False)
        self.selecionar_modo("chat")
        self.paginas.setCurrentIndex(1)
        self.btn_nova_conversa.setEnabled(True)
        self.label_status_agente.setText(self.gerenciador.nome_agente_ativo or "Conectado")

    def despachar_prompt_programatico(self, texto: str) -> None:
        """Envia um prompt disparado por outro painel (ex.: botão Avaliar Betas com IA)."""
        self.selecionar_modo("chat")
        if not self.gerenciador.esta_conectado:
            self._mostrar_tela_conexao()
            self._exibir_banner(
                "Conecte um agente de IA abaixo para executar esta ação automaticamente."
            )
            return
        if self.gerenciador.obter_sessao_janela(self.chave_janela) is None:
            self._prompt_pendente_pos_sessao = texto
            return
        self._enviar_texto_direto(texto)

    @Slot(bool, str)
    def _ao_estado_conexao_alterado(self, conectado: bool, nome_agente: str) -> None:
        if conectado:
            self.label_status_agente.setText(nome_agente or "Conectado")
            self.btn_nova_conversa.setEnabled(True)
            self._ocultar_banner()
            if self.gerenciador.obter_sessao_janela(self.chave_janela) is None:
                self.gerenciador.iniciar_sessao_janela(
                    chave_janela=self.chave_janela,
                    porta_mcp=self.porta_mcp,
                    id_croqui=self.id_croqui,
                    nome_croqui=self.nome_croqui,
                    historico=self.historico,
                )
        else:
            self.label_status_agente.setText("Desconectado")
            self.btn_nova_conversa.setEnabled(False)

    @Slot(str, str, list)
    def _ao_sessao_pronta(
        self, chave_janela: str, _session_id: str, modelos: list[ModeloDisponivelAcp]
    ) -> None:
        if chave_janela != self.chave_janela:
            return
        self._preencher_modelos(modelos, aplicar_na_sessao=True)
        self.paginas.setCurrentIndex(1)
        self._ocultar_banner()
        if self._prompt_pendente_pos_sessao is not None:
            pendente = self._prompt_pendente_pos_sessao
            self._prompt_pendente_pos_sessao = None
            self._enviar_texto_direto(pendente)

    def _preencher_modelos(
        self,
        modelos: list[ModeloDisponivelAcp],
        *,
        aplicar_na_sessao: bool = False,
    ) -> None:
        self._atualizando_modelos = True
        preferido = self.gerenciador.preferencias.modelo_preferido
        encontrou_preferido = False
        try:
            self.combo_modelo.clear()
            indice_selecionado = 0
            for idx, mod in enumerate(modelos):
                self.combo_modelo.addItem(mod.nome, mod.id)
                if preferido and mod.id == preferido:
                    indice_selecionado = idx
                    encontrou_preferido = True
            if self.combo_modelo.count() > 0:
                self.combo_modelo.setCurrentIndex(indice_selecionado)
        finally:
            self._atualizando_modelos = False
        if aplicar_na_sessao and encontrou_preferido:
            self.gerenciador.selecionar_modelo(self.chave_janela, preferido)

    def _ao_modelo_alterado(self, indice: int) -> None:
        if self._atualizando_modelos or indice < 0:
            return
        model_id = str(self.combo_modelo.itemData(indice) or "")
        self.gerenciador.selecionar_modelo(self.chave_janela, model_id)

    def _ao_clicar_anexar(self) -> None:
        assert self._selecionador_arquivo is not None
        caminho = self._selecionador_arquivo().strip()
        if caminho:
            self._anexar_caminho(Path(caminho))

    def _anexar_caminho(self, origem: Path) -> None:
        destino = self.gerenciador.anexar_arquivo(self.chave_janela, origem)
        atual = self.label_anexos.text()
        self.label_anexos.setText(
            f"{atual}, {destino.name}" if atual else f"📎 Anexos: {destino.name}"
        )
        self.label_anexos.show()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls() and _extrair_anexos_validos(event.mimeData().urls()):
            event.acceptProposedAction()
            return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        for caminho in _extrair_anexos_validos(event.mimeData().urls()):
            self._anexar_caminho(caminho)
        event.acceptProposedAction()

    def _ao_enviar_mensagem(self) -> None:
        texto = self.edit_mensagem.toPlainText().strip()
        if not texto:
            return
        self.edit_mensagem.clear()
        self._enviar_texto_direto(texto)

    def _enviar_texto_direto(self, texto: str) -> None:
        self.label_anexos.clear()
        self.label_anexos.hide()
        self._adicionar_bolha_usuario(texto)
        self._card_assistente_atual = _CardMensagemAssistente()
        self._inserir_widget_mensagem(self._card_assistente_atual)
        self._cards_ferramentas.clear()
        self.btn_enviar.hide()
        self.btn_parar.show()
        self.gerenciador.enviar_mensagem(self.chave_janela, texto)

    def _ao_parar_turno(self) -> None:
        self.gerenciador.cancelar_turno(self.chave_janela)

    def _ao_nova_conversa(self) -> None:
        self._limpar_mensagens_ui()
        self.label_uso_contexto.hide()
        self.barra_uso_contexto.hide()
        self.gerenciador.reiniciar_conversa(self.chave_janela)

    @Slot(str, str)
    def _ao_texto_recebido(self, chave_janela: str, pedaco: str) -> None:
        if chave_janela != self.chave_janela:
            return
        self._buffer_stream.append(pedaco)
        if not self._timer_stream.isActive():
            self._timer_stream.start()

    @Slot()
    def _descarregar_buffer_stream(self) -> None:
        if not self._buffer_stream or self._card_assistente_atual is None:
            return
        bloco = "".join(self._buffer_stream)
        self._buffer_stream.clear()
        self._card_assistente_atual.acrescentar_texto(bloco)
        barra = self.area_mensagens.verticalScrollBar()
        barra.setValue(barra.maximum())

    @Slot(str, str)
    def _ao_pensamento_recebido(self, chave_janela: str, pedaco: str) -> None:
        if chave_janela == self.chave_janela and self._card_assistente_atual is not None:
            self._card_assistente_atual.acrescentar_pensamento(pedaco)

    @Slot(str, object)
    def _ao_ferramenta_atualizada(self, chave_janela: str, evento: EventoFerramentaAcp) -> None:
        if chave_janela != self.chave_janela:
            return
        card = self._cards_ferramentas.get(evento.call_id)
        if card is None:
            card = CardFerramentaAcp(evento)
            self._cards_ferramentas[evento.call_id] = card
            self._inserir_widget_mensagem(card)
        else:
            card.atualizar(evento)

    @Slot(str, bool)
    def _ao_decisao_confirmacao(self, id_pedido: str, aprovado: bool) -> None:
        self.gerenciador.responder_confirmacao(id_pedido, aprovado=aprovado)

    @Slot(str, object)
    def _ao_confirmacao_requerida(self, chave_janela: str, pedido: PedidoConfirmacaoAcp) -> None:
        if chave_janela != self.chave_janela:
            return
        card = CardConfirmacaoAcp(pedido)
        card.decidido.connect(self._ao_decisao_confirmacao)
        self.cards_confirmacao.append(card)
        self._inserir_widget_mensagem(card)

    @Slot(str, int, int)
    def _ao_uso_contexto(self, chave_janela: str, usados: int, limite: int) -> None:
        if chave_janela != self.chave_janela or limite <= 0:
            return
        pct = min(100, int((usados * 100) / limite))
        usados_fmt = f"{usados:,}".replace(",", ".")
        limite_fmt = f"{limite:,}".replace(",", ".")
        self.label_uso_contexto.setText(f"Contexto: {usados_fmt} / {limite_fmt} tokens ({pct}%)")
        self.barra_uso_contexto.setValue(pct)
        self.label_uso_contexto.show()
        self.barra_uso_contexto.show()

    @Slot(str, str, object)
    def _ao_turno_concluido(
        self, chave_janela: str, razao: str, rastreador: RastreadorTurnoHistorico | None
    ) -> None:
        if chave_janela != self.chave_janela:
            return
        self._timer_stream.stop()
        self._descarregar_buffer_stream()
        self.btn_parar.hide()
        self.btn_enviar.show()
        if (
            self._card_assistente_atual is not None
            and rastreador is not None
            and rastreador.tem_alteracoes_mcp
        ):
            self._adicionar_botao_desfazer(
                self._card_assistente_atual,
                rastreador,
                cancelado=(razao == "cancelled"),
            )
        self._card_assistente_atual = None

    def _adicionar_botao_desfazer(
        self,
        card: _CardMensagemAssistente,
        rastreador: RastreadorTurnoHistorico,
        *,
        cancelado: bool,
    ) -> None:
        rotulo = "Desfazer alterações parciais" if cancelado else "Desfazer ações deste turno"
        btn = QPushButton(f"↩ {rotulo}")
        btn.setStyleSheet(
            "QPushButton { background: #f8fafc; color: #334155; border: 1px solid #cbd5e1; "
            "border-radius: 4px; padding: 4px 10px; font-size: 11px; }"
            "QPushButton:hover { background: #e2e8f0; }"
        )

        def _executar_undo() -> None:
            res = rastreador.desfazer_turno()
            if res.status == StatusDesfazerTurnoIa.REQUER_CONFIRMACAO_EDICAO_HUMANA:
                assert self._confirmador_undo is not None
                if self._confirmador_undo(res.mensagem):
                    res = rastreador.desfazer_turno(forcar_com_intercalacao=True)
                else:
                    return
            if res.status == StatusDesfazerTurnoIa.DESFEITO:
                btn.setEnabled(False)
                btn.setText(f"✓ {res.mensagem}")
            else:
                self._exibir_banner(res.mensagem)

        btn.clicked.connect(_executar_undo)
        self.botoes_desfazer_turno.append(btn)
        card.adicionar_widget_rodape(btn)

    # -- Autenticação, erros, banners e limpeza --

    @Slot(list)
    def _ao_autenticacao_necessaria(self, metodos: list[MetodoAuthAcp]) -> None:
        self._metodos_auth_pendentes = list(metodos)
        self.label_status_agente.setText("Autenticação necessária")
        self._exibir_banner(
            "Sua conta do agente de IA precisa ser conectada ou renovada para continuar.",
            rotulo_acao="Entrar novamente",
            callback_acao=self._ao_entrar_novamente,
        )

    def _ao_entrar_novamente(self) -> None:
        method_id = (
            self._metodos_auth_pendentes[0].id if self._metodos_auth_pendentes else "oauth-personal"
        )
        self._ocultar_banner()
        self.gerenciador.autenticar(method_id)

    @Slot()
    def _ao_autenticacao_concluida(self) -> None:
        if self.gerenciador.obter_sessao_janela(self.chave_janela) is None:
            self.gerenciador.iniciar_sessao_janela(
                chave_janela=self.chave_janela,
                porta_mcp=self.porta_mcp,
                id_croqui=self.id_croqui,
                nome_croqui=self.nome_croqui,
                historico=self.historico,
            )

    @Slot(str, str, str)
    def _ao_erro_ocorrido(self, chave_janela: str, categoria: str, mensagem: str) -> None:
        if chave_janela and chave_janela != self.chave_janela:
            return
        self.btn_parar.hide()
        self.btn_enviar.show()
        if categoria in ("handshake", "processo"):
            self._exibir_banner(
                f"Agente indisponível: {mensagem}",
                rotulo_acao="Reiniciar agente",
                callback_acao=self._ao_reiniciar_agente,
            )
        else:
            self._exibir_banner(mensagem)

    def _ao_reiniciar_agente(self) -> None:
        self._ocultar_banner()
        self.gerenciador.reconectar_ultimo_agente()

    def _selecionar_modo_chat(self) -> None:
        self.selecionar_modo("chat")

    def _selecionar_modo_mcp(self) -> None:
        self.selecionar_modo("mcp")

    def selecionar_modo(self, modo: str) -> None:
        """Alterna entre `chat` (ACP embutido) e `mcp` (Agente Externo MCP embutido)."""
        eh_mcp = modo == "mcp"
        self.btn_modo_chat.setChecked(not eh_mcp)
        self.btn_modo_mcp.setChecked(eh_mcp)
        self.paginas_modo.setCurrentIndex(1 if eh_mcp else 0)
        if eh_mcp:
            porta_alvo = self.porta_mcp
            ativo_alvo = True
            if self._ao_solicitar_conexao_mcp is not None:
                resultado = self._ao_solicitar_conexao_mcp()
                if isinstance(resultado, tuple) and len(resultado) == 2:
                    porta_alvo = int(resultado[0])
                    ativo_alvo = bool(resultado[1])
            self.widget_conexao_mcp.atualizar_status_porta(porta_alvo, ativo_alvo)

    def _mostrar_tela_conexao(self) -> None:
        self.selecionar_modo("chat")
        self.paginas.setCurrentIndex(0)

    def _abrir_mcp_externo(self) -> None:
        self.selecionar_modo("mcp")

    def _exibir_banner(
        self,
        mensagem: str,
        *,
        rotulo_acao: str = "",
        callback_acao: Callable[[], Any] | None = None,
    ) -> None:
        self.label_banner.setText(mensagem)
        self._acao_banner_atual = callback_acao
        if rotulo_acao and callback_acao is not None:
            self.btn_acao_banner.setText(rotulo_acao)
            self.btn_acao_banner.show()
        else:
            self.btn_acao_banner.hide()
        self.banner_alerta.show()

    def _ocultar_banner(self) -> None:
        self.banner_alerta.hide()
        self.btn_acao_banner.hide()
        self._acao_banner_atual = None

    def _executar_acao_banner(self) -> None:
        assert self._acao_banner_atual is not None
        self._acao_banner_atual()

    def _adicionar_bolha_usuario(self, texto: str) -> None:
        frame = QFrame()
        frame.setStyleSheet(
            "QFrame { background: #e0f2fe; border: 1px solid #bae6fd; border-radius: 8px; padding: 6px; }"
        )
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(8, 6, 8, 6)
        lbl = QLabel(texto)
        lbl.setWordWrap(True)
        lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lbl.setStyleSheet("color: #0c4a6e; font-size: 12px;")
        lay.addWidget(lbl)
        self._inserir_widget_mensagem(frame)

    def _inserir_widget_mensagem(self, widget: QWidget) -> None:
        pos = max(0, self.layout_mensagens.count() - 1)
        self.layout_mensagens.insertWidget(pos, widget)

    def _limpar_mensagens_ui(self) -> None:
        self._timer_stream.stop()
        self._buffer_stream.clear()
        self._card_assistente_atual = None
        self._cards_ferramentas.clear()
        self.cards_confirmacao.clear()
        self.botoes_desfazer_turno.clear()
        while self.layout_mensagens.count() > 1:
            item = self.layout_mensagens.takeAt(0)
            assert item is not None
            w = item.widget()
            assert w is not None
            w.deleteLater()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.encerrar()
        super().closeEvent(event)

    def encerrar(self, *, timeout_threads_ms: int = 2000) -> None:
        """Desconecta sinais, aguarda `QThread`s de catálogo/instalação e para timers antes da destruição."""
        if self._encerrado:
            return
        self._encerrado = True
        for thread_cat in self._threads_catalogo:
            thread_cat.catalogo_carregado.disconnect(self._ao_catalogo_carregado)
            _aguardar_ou_reter_thread(thread_cat, timeout_ms=timeout_threads_ms)
        self._threads_catalogo.clear()
        for thread_inst in self._threads_instalacao:
            thread_inst.instalacao_progresso.disconnect(self._ao_progresso_instalacao)
            thread_inst.instalacao_concluida.disconnect(self._ao_instalacao_concluida)
            _aguardar_ou_reter_thread(thread_inst, timeout_ms=timeout_threads_ms)
        self._threads_instalacao.clear()
        self.blockSignals(True)
        self._timer_stream.stop()
        self.gerenciador.estado_conexao_alterado.disconnect(self._ao_estado_conexao_alterado)
        self.gerenciador.sessao_pronta.disconnect(self._ao_sessao_pronta)
        self.gerenciador.texto_recebido.disconnect(self._ao_texto_recebido)
        self.gerenciador.pensamento_recebido.disconnect(self._ao_pensamento_recebido)
        self.gerenciador.ferramenta_atualizada.disconnect(self._ao_ferramenta_atualizada)
        self.gerenciador.confirmacao_requerida.disconnect(self._ao_confirmacao_requerida)
        self.gerenciador.uso_contexto_atualizado.disconnect(self._ao_uso_contexto)
        self.gerenciador.turno_concluido.disconnect(self._ao_turno_concluido)
        self.gerenciador.autenticacao_necessaria.disconnect(self._ao_autenticacao_necessaria)
        self.gerenciador.autenticacao_concluida.disconnect(self._ao_autenticacao_concluida)
        self.gerenciador.erro_ocorrido.disconnect(self._ao_erro_ocorrido)
        for btn_undo in self.botoes_desfazer_turno:
            btn_undo.clicked.disconnect()
        self.botoes_desfazer_turno.clear()
        self.cards_confirmacao.clear()
        self._cards_ferramentas.clear()
        self._card_assistente_atual = None
        self._acao_banner_atual = None
        self._selecionador_arquivo = None
        self._confirmador_undo = None
        self._ao_solicitar_conexao_mcp = None


class PainelAgenteIa(QDockWidget):
    """Dock direito do Editor Aresta contendo o `WidgetPainelAgenteIa`."""

    def __init__(
        self,
        *,
        gerenciador: GerenciadorAgenteIa,
        chave_janela: str,
        porta_mcp: int,
        id_croqui: str = "",
        nome_croqui: str = "",
        historico: GerenciadorHistorico | None = None,
        ao_solicitar_conexao_mcp: Callable[[], Any] | None = None,
        dir_sessao_mcp: Path | None = None,
        selecionador_arquivo: Callable[[], str] | None = None,
        confirmador_undo_intercalado: Callable[[str], bool] | None = None,
        carregar_catalogo_automatico: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("Agente IA", parent)
        self.setObjectName("PainelAgenteIa")
        self.setAllowedAreas(Qt.DockWidgetArea.RightDockWidgetArea)
        self.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable)
        self.setMinimumWidth(340)

        self.widget_conteudo = WidgetPainelAgenteIa(
            gerenciador=gerenciador,
            chave_janela=chave_janela,
            porta_mcp=porta_mcp,
            id_croqui=id_croqui,
            nome_croqui=nome_croqui,
            historico=historico,
            ao_solicitar_conexao_mcp=ao_solicitar_conexao_mcp,
            dir_sessao_mcp=dir_sessao_mcp,
            selecionador_arquivo=selecionador_arquivo,
            confirmador_undo_intercalado=confirmador_undo_intercalado,
            carregar_catalogo_automatico=carregar_catalogo_automatico,
            parent=self,
        )
        self.setWidget(self.widget_conteudo)

    def anexar_sessao_existente(self, sessao: SessaoChatJanela) -> None:
        self.widget_conteudo.anexar_sessao_existente(sessao)

    def despachar_prompt_programatico(self, texto: str) -> None:
        self.widget_conteudo.despachar_prompt_programatico(texto)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.parent() is None:
            self.encerrar()
        super().closeEvent(event)

    def encerrar(self, *, timeout_threads_ms: int = 2000) -> None:
        self.widget_conteudo.encerrar(timeout_threads_ms=timeout_threads_ms)
