# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Editor visual de traduções de croquis (`page:traducoes`, PEA-0023).

Opera estritamente sobre o buffer em memória do `CroquiModel` (zero I/O de disco na UI thread),
com edição direta coalescida por debounce (`TemporizadorCoalescencia`) e mesclagem de histórico
(`ComandoSalvarTraducao.mergeWith`), aprovação discreta de revisão humana, busca em tempo real,
atalho de próximo pendente, progresso por idioma, suporte RTL completo e cache de campos originais.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import shiboken6
from PySide6.QtCore import QEvent, QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from editor.commands.comandos_traducao import ComandoSalvarTraducao
from editor.core.temporizador_coalescencia import TemporizadorCoalescencia
from editor.core.traducoes_croqui import (
    IDIOMA_ORIGINAL_PADRAO,
    CampoOriginalTraduzivel,
    ErroValidacaoTraducao,
    ItemDiagnosticoTraducao,
    ResumoIdiomaTraducao,
    diagnosticar_idioma_traducoes,
    extrair_campos_traduziveis_croqui,
    gerar_prompt_mcp_traducao_croqui,
    idioma_eh_rtl,
    idiomas_alvo_para,
    normalizar_tag_bcp47,
    resumir_progresso_idiomas,
    rotulo_idioma,
    validar_integridade_markdown,
)
from editor.models.croqui_model import CroquiModel
from editor.views.dialogos_mensagem import BotaoPadrao, confirmar_acao
from editor.views.protobuf_widget_factory import ComboBoxSemScroll
from editor.views.widget_editor_dados import (
    AutoScalingTextBrowser,
    _garantir_filtro_sessao_foco,
    _garantir_filtro_undo_redo,
)

_ICONES_STATUS: dict[str, str] = {
    "faltando": "⭕",
    "desatualizada": "⚠️",
    "ia": "🤖",
    "humano": "✅",
}

_ROTULOS_STATUS: dict[str, str] = {
    "faltando": "Faltando",
    "desatualizada": "Desatualizada (texto original alterado)",
    "ia": "Traduzido por IA",
    "humano": "Revisado por humano",
}

_FILTROS_TRADUCAO: tuple[tuple[str, str], ...] = (
    ("Todos", "todos"),
    ("Faltando", "faltando"),
    ("Desatualizada", "desatualizada"),
    ("Traduzido por IA", "ia"),
    ("Revisado por humano", "humano"),
)

_ATRASO_DEBOUNCE_PADRAO_MS: int = 250
_ATRASO_FEEDBACK_COPIA_PADRAO_MS: int = 2000


class _FiltroConsolidacaoFocoOut(QObject):
    """Consolida imediatamente a digitação pendente quando o editor perde o foco."""

    def __init__(self, callback: Callable[[], None], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._callback = callback

    def eventFilter(self, obj: Any, event: Any) -> bool:
        if event.type() == QEvent.Type.FocusOut:
            self._callback()
        return False


class WidgetEditorTraducoes(QWidget):
    """Interface visual lado a lado para revisão e edição fluida das traduções de um croqui."""

    def __init__(
        self,
        model: CroquiModel | None = None,
        historico: Any | None = None,
        parent: QWidget | None = None,
        *,
        extrator_campos: Callable[..., list[CampoOriginalTraduzivel]] = (
            extrair_campos_traduziveis_croqui
        ),
        atraso_debounce_ms: int = _ATRASO_DEBOUNCE_PADRAO_MS,
        habilitar_acp: bool = False,
        ao_solicitar_traducao_ia: Callable[[str], None] | None = None,
        ao_solicitar_conexao_mcp: Callable[[], None] | None = None,
        atraso_feedback_copia_ms: int = _ATRASO_FEEDBACK_COPIA_PADRAO_MS,
    ) -> None:
        super().__init__(parent)
        self._model: CroquiModel | None = None
        self._historico: Any | None = None
        self._extrator_campos: Callable[..., list[CampoOriginalTraduzivel]] = extrator_campos
        self._habilitar_acp: bool = bool(habilitar_acp)
        self._ao_solicitar_traducao_ia: Callable[[str], None] | None = ao_solicitar_traducao_ia
        self._ao_solicitar_conexao_mcp: Callable[[], None] | None = ao_solicitar_conexao_mcp
        self._atraso_feedback_copia_ms: int = atraso_feedback_copia_ms
        self._temporizador_edicao: TemporizadorCoalescencia = TemporizadorCoalescencia(
            atraso_padrao_ms=atraso_debounce_ms, parent=self
        )
        self._timer_feedback_copia: QTimer = QTimer(self)
        self._timer_feedback_copia.setSingleShot(True)
        self._timer_feedback_copia.timeout.connect(self._restaurar_botao_copiar_prompt_mcp)
        self._campos_originais_cache: list[CampoOriginalTraduzivel] | None = None
        self._idiomas_alvo_cache: tuple[str, ...] = ()
        self._resumos_idiomas: dict[str, ResumoIdiomaTraducao] = {}
        self._itens_idioma_atual: list[ItemDiagnosticoTraducao] = []
        self._itens_atuais: list[ItemDiagnosticoTraducao] = []
        self._chave_selecionada: tuple[str, str] | None = None
        self._indice_linha_atual: int = -1
        self._indice_idioma_atual: int = -1
        self._indice_filtro_atual: int = 0
        self._atualizando_ui: bool = False
        self._atualizacao_pendente: bool = False
        self._em_commit_local: bool = False
        self._rascunho_invalido: bool = False
        self._direcao_atual: Qt.LayoutDirection = Qt.LayoutDirection.LeftToRight
        self._executor_confirmacao_descarte: Callable[..., Any] | None = None

        self._construir_interface()
        if model is not None:
            self.carregar_dados(model, historico)

    def _construir_interface(self) -> None:
        layout_raiz = QVBoxLayout(self)
        layout_raiz.setContentsMargins(16, 12, 16, 12)
        layout_raiz.setSpacing(10)

        # Barra superior: idioma-alvo com progresso, filtro, busca e próximo pendente
        barra = QHBoxLayout()
        barra.setSpacing(10)

        barra.addWidget(QLabel("Idioma-alvo:", self))
        self.combo_idioma = ComboBoxSemScroll(self)
        self.combo_idioma.setMinimumWidth(210)
        self.combo_idioma.currentIndexChanged.connect(self._ao_alterar_idioma)
        barra.addWidget(self.combo_idioma)

        barra.addWidget(QLabel("Filtro:", self))
        self.combo_filtro = ComboBoxSemScroll(self)
        for rotulo, codigo in _FILTROS_TRADUCAO:
            self.combo_filtro.addItem(rotulo, codigo)
        self.combo_filtro.currentIndexChanged.connect(self._ao_alterar_filtro)
        barra.addWidget(self.combo_filtro)

        self.campo_busca = QLineEdit(self)
        self.campo_busca.setPlaceholderText("Buscar setor, via, campo ou texto...")
        self.campo_busca.setClearButtonEnabled(True)
        self.campo_busca.setMinimumWidth(180)
        self.campo_busca.textChanged.connect(self._ao_alterar_busca)
        barra.addWidget(self.campo_busca, stretch=1)

        self.btn_proximo_pendente = QPushButton("Próximo pendente", self)
        self.btn_proximo_pendente.setToolTip(
            "Avançar para o próximo campo faltando ou desatualizado (Alt+↓ ou F3)"
        )
        self.btn_proximo_pendente.clicked.connect(self.ir_para_proximo_pendente)
        barra.addWidget(self.btn_proximo_pendente)

        self._atalho_proximo_alt = QShortcut(QKeySequence("Alt+Down"), self)
        self._atalho_proximo_alt.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._atalho_proximo_alt.activated.connect(self.ir_para_proximo_pendente)

        self._atalho_proximo_f3 = QShortcut(QKeySequence("F3"), self)
        self._atalho_proximo_f3.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._atalho_proximo_f3.activated.connect(self.ir_para_proximo_pendente)

        layout_raiz.addLayout(barra)

        self.label_resumo_idioma = QLabel(self)
        self.label_resumo_idioma.setStyleSheet("color: #495057; font-weight: 600;")
        layout_raiz.addWidget(self.label_resumo_idioma)

        # Banner contextual de tradução assistida por IA (ACP embutido ou MCP externo)
        self.banner_ia_traducoes = QFrame(self)
        self.banner_ia_traducoes.setObjectName("BannerIaTraducoes")
        self.banner_ia_traducoes.setStyleSheet(
            "#BannerIaTraducoes { background-color: #fff8c5; border: 1px solid #d4a72c; "
            "border-radius: 6px; padding: 4px 8px; }"
        )
        self.banner_ia_traducoes.setVisible(False)
        layout_banner = QHBoxLayout(self.banner_ia_traducoes)
        layout_banner.setContentsMargins(8, 4, 8, 4)
        layout_banner.setSpacing(8)

        self.label_banner_ia_traducoes = QLabel(self.banner_ia_traducoes)
        self.label_banner_ia_traducoes.setWordWrap(True)
        self.label_banner_ia_traducoes.setStyleSheet("color: #5c4400; font-size: 9pt;")
        layout_banner.addWidget(self.label_banner_ia_traducoes, stretch=1)

        self.btn_traduzir_ia = QPushButton("✨ Traduzir pendentes com IA", self.banner_ia_traducoes)
        self.btn_traduzir_ia.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_traduzir_ia.setStyleSheet(
            "QPushButton { background-color: #2b579a; color: #ffffff; font-weight: bold; "
            "border-radius: 4px; padding: 5px 10px; } "
            "QPushButton:hover { background-color: #1e4079; }"
        )
        self.btn_traduzir_ia.clicked.connect(self.traduzir_pendentes_com_ia)
        self.btn_traduzir_ia.setVisible(self._habilitar_acp)
        layout_banner.addWidget(self.btn_traduzir_ia)

        self.btn_conectar_mcp = QPushButton("🔌 Conectar Agente (MCP)...", self.banner_ia_traducoes)
        self.btn_conectar_mcp.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_conectar_mcp.clicked.connect(self.abrir_conexao_mcp)
        self.btn_conectar_mcp.setVisible(not self._habilitar_acp)
        layout_banner.addWidget(self.btn_conectar_mcp)

        self.btn_copiar_prompt_mcp = QPushButton("📋 Copiar Prompt MCP", self.banner_ia_traducoes)
        self.btn_copiar_prompt_mcp.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copiar_prompt_mcp.clicked.connect(self.copiar_prompt_mcp)
        layout_banner.addWidget(self.btn_copiar_prompt_mcp)

        layout_raiz.addWidget(self.banner_ia_traducoes)

        # Corpo dividido: lista leve à esquerda + editor lado a lado à direita
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        layout_raiz.addWidget(splitter, stretch=1)

        self.lista_campos = QListWidget(splitter)
        self.lista_campos.setMinimumWidth(260)
        self.lista_campos.currentRowChanged.connect(self._ao_selecionar_campo)
        splitter.addWidget(self.lista_campos)

        painel_direito = QWidget(splitter)
        layout_dir = QVBoxLayout(painel_direito)
        layout_dir.setContentsMargins(8, 0, 0, 0)
        layout_dir.setSpacing(8)

        self.label_contexto = QLabel("Selecione um campo na lista à esquerda.", painel_direito)
        self.label_contexto.setStyleSheet("font-weight: 700; font-size: 10.5pt;")
        layout_dir.addWidget(self.label_contexto)

        self.label_status = QLabel("", painel_direito)
        self.label_status.setStyleSheet("color: #6c757d; font-size: 9pt;")
        layout_dir.addWidget(self.label_status)

        area_lado_a_lado = QHBoxLayout()
        area_lado_a_lado.setSpacing(10)

        col_orig = QVBoxLayout()
        col_orig.addWidget(QLabel("Original (somente leitura)", painel_direito))
        self.editor_original = QPlainTextEdit(painel_direito)
        self.editor_original.setReadOnly(True)
        col_orig.addWidget(self.editor_original, stretch=1)
        area_lado_a_lado.addLayout(col_orig, stretch=1)

        col_trad = QVBoxLayout()
        col_trad.addWidget(QLabel("Tradução (edição automática com Undo/Redo)", painel_direito))
        self.editor_traducao = QPlainTextEdit(painel_direito)
        self.editor_traducao.setUndoRedoEnabled(False)
        _garantir_filtro_undo_redo(self.editor_traducao)
        _garantir_filtro_sessao_foco(self.editor_traducao)
        self._filtro_foco_out = _FiltroConsolidacaoFocoOut(
            self.forcar_consolidacao_pendente, self.editor_traducao
        )
        self.editor_traducao.installEventFilter(self._filtro_foco_out)
        self.editor_traducao.textChanged.connect(self._ao_digitar_traducao)
        col_trad.addWidget(self.editor_traducao, stretch=1)
        area_lado_a_lado.addLayout(col_trad, stretch=1)

        layout_dir.addLayout(area_lado_a_lado, stretch=2)

        # Preview único sob demanda (apenas para campos Markdown)
        self.label_titulo_preview = QLabel("Pré-visualização Markdown", painel_direito)
        self.label_titulo_preview.setVisible(False)
        layout_dir.addWidget(self.label_titulo_preview)

        self.preview_markdown = AutoScalingTextBrowser(parent=painel_direito)
        self.preview_markdown.setVisible(False)
        self.preview_markdown.setMaximumHeight(200)
        layout_dir.addWidget(self.preview_markdown, stretch=1)

        self.label_erro_validacao = QLabel("", painel_direito)
        self.label_erro_validacao.setWordWrap(True)
        self.label_erro_validacao.setStyleSheet(
            "color: #b02a37; background-color: #f8d7da; border: 1px solid #f1aeb5; "
            "border-radius: 4px; padding: 6px 10px; font-weight: 600;"
        )
        self.label_erro_validacao.setVisible(False)
        layout_dir.addWidget(self.label_erro_validacao)

        rodape = QHBoxLayout()
        rodape.addStretch(1)
        self.btn_limpar = QPushButton("Limpar tradução", painel_direito)
        self.btn_limpar.setEnabled(False)
        self.btn_limpar.clicked.connect(self._ao_limpar_traducao)
        rodape.addWidget(self.btn_limpar)

        self.btn_aprovar_revisao = QPushButton("Aprovar revisão humana", painel_direito)
        self.btn_aprovar_revisao.setEnabled(False)
        self.btn_aprovar_revisao.setStyleSheet(
            "QPushButton { background-color: #198754; color: #ffffff; border-radius: 4px; "
            "padding: 6px 16px; font-weight: 600; } "
            "QPushButton:disabled { background-color: #adb5bd; color: #f8f9fa; }"
        )
        self.btn_aprovar_revisao.clicked.connect(self._ao_aprovar_revisao_humana)
        rodape.addWidget(self.btn_aprovar_revisao)
        layout_dir.addLayout(rodape)

        splitter.addWidget(painel_direito)
        splitter.setSizes([300, 700])

    def desconectar_sinais(self) -> None:
        """Desconecta sinais do `CroquiModel` atual com segurança."""
        if self._model is not None and shiboken6.isValid(self._model):
            self._model.traducoes_alteradas.disconnect(self._ao_mutar_traducoes)
            self._model.dado_alterado.disconnect(self._ao_mutar_protobuf)
            self._model.repeated_adicionado.disconnect(self._ao_mutar_protobuf)
            self._model.repeated_removido.disconnect(self._ao_mutar_protobuf)
            self._model.repeated_item_alterado.disconnect(self._ao_mutar_protobuf)
            self._model.oneof_alterado.disconnect(self._ao_mutar_protobuf)
        self._model = None
        self._historico = None
        self._campos_originais_cache = None

    def encerrar_recursos(self) -> None:
        """Descarta temporizadores pendentes e desconecta todos os sinais do modelo."""
        self._timer_feedback_copia.stop()
        self._temporizador_edicao.descartar()
        self._rascunho_invalido = False
        self.desconectar_sinais()

    def _obter_identificacao_croqui_ativo(self) -> tuple[str, str]:
        if self._model is None or not shiboken6.isValid(self._model):
            return "", ""
        croqui_ro = self._model.obter_croqui_readonly()
        return str(getattr(croqui_ro, "id", "") or ""), str(getattr(croqui_ro, "nome", "") or "")

    def _total_pendentes_global(self) -> int:
        return sum(r.faltando + r.desatualizados for r in self._resumos_idiomas.values())

    def _atualizar_banner_ia(self) -> None:
        total_pend = self._total_pendentes_global()
        self.banner_ia_traducoes.setVisible(total_pend > 0)
        if total_pend > 0:
            self.label_banner_ia_traducoes.setText(
                f"🤖 {total_pend} tradução(ões) pendente(s) nos idiomas-alvo — "
                "traduza automaticamente com agente de IA via skill traduzir_croqui."
            )

    def _gerar_prompt_traducao_croqui(self) -> str:
        id_croqui, nome_croqui = self._obter_identificacao_croqui_ativo()
        return gerar_prompt_mcp_traducao_croqui(
            id_croqui=id_croqui,
            nome_croqui=nome_croqui,
            total_pendentes=self._total_pendentes_global(),
        )

    def traduzir_pendentes_com_ia(self) -> None:
        """Envia o prompt de tradução de todos os idiomas pendentes ao agente ACP embutido."""
        if self._ao_solicitar_traducao_ia is not None and self._model is not None:
            self._ao_solicitar_traducao_ia(self._gerar_prompt_traducao_croqui())

    def abrir_conexao_mcp(self) -> None:
        """Abre o assistente de conexão MCP externa."""
        if self._ao_solicitar_conexao_mcp is not None:
            self._ao_solicitar_conexao_mcp()

    def copiar_prompt_mcp(self) -> None:
        """Copia o prompt canônico de tradução MCP (todos os idiomas) para a área de transferência."""
        QApplication.clipboard().setText(self._gerar_prompt_traducao_croqui())
        self.btn_copiar_prompt_mcp.setText("✅ Copiado!")
        self._timer_feedback_copia.start(self._atraso_feedback_copia_ms)

    def _restaurar_botao_copiar_prompt_mcp(self) -> None:
        self.btn_copiar_prompt_mcp.setText("📋 Copiar Prompt MCP")

    def carregar_dados(self, model: CroquiModel, historico: Any | None = None) -> None:
        """Vincula o editor a um `CroquiModel` e `GerenciadorHistorico` e recarrega a lista."""
        self._temporizador_edicao.descartar()
        self._rascunho_invalido = False
        self.desconectar_sinais()
        self._model = model
        self._historico = historico
        self.preview_markdown.model = model
        caminho_db = model.obter_caminho_db_atual()
        if caminho_db is not None:
            self.preview_markdown.document().setBaseUrl(
                QUrl.fromLocalFile(str(Path(caminho_db)) + "/")
            )
        else:
            self.preview_markdown.document().setBaseUrl(QUrl())

        model.traducoes_alteradas.connect(self._ao_mutar_traducoes)
        model.dado_alterado.connect(self._ao_mutar_protobuf)
        model.repeated_adicionado.connect(self._ao_mutar_protobuf)
        model.repeated_removido.connect(self._ao_mutar_protobuf)
        model.repeated_item_alterado.connect(self._ao_mutar_protobuf)
        model.oneof_alterado.connect(self._ao_mutar_protobuf)

        self._campos_originais_cache = None
        self.atualizar_vista()

    def aplicar_contexto(self, uri: str) -> None:
        """Aplica `page:traducoes[/<idioma>[/<uid>[/<campo>]]]`, selecionando idioma e campo exato."""
        self.forcar_consolidacao_pendente()
        partes = [p for p in str(uri or "").split("/") if p]
        if len(partes) >= 2:
            codigo = normalizar_tag_bcp47(partes[1]) or partes[1].strip()
            idx = self.combo_idioma.findData(codigo)
            if idx >= 0 and idx != self.combo_idioma.currentIndex():
                self.combo_idioma.setCurrentIndex(idx)
        if len(partes) >= 4:
            uid_alvo = partes[2].strip()
            campo_alvo = "/".join(partes[3:]).strip()
            self._selecionar_campo_exato(uid_alvo, campo_alvo)

    def _selecionar_campo_exato(self, uid: str, campo: str) -> None:
        chave = (uid, campo)
        idx_visivel = next(
            (idx for idx, it in enumerate(self._itens_atuais) if (it.uid, it.campo) == chave),
            -1,
        )
        if idx_visivel >= 0:
            self.lista_campos.setCurrentRow(idx_visivel)
            self.editor_traducao.setFocus()
            return

        if not any((it.uid, it.campo) == chave for it in self._itens_idioma_atual):
            return

        self._atualizando_ui = True
        try:
            idx_todos = self.combo_filtro.findData("todos")
            self.combo_filtro.setCurrentIndex(idx_todos)
            self._indice_filtro_atual = idx_todos
            self.campo_busca.setText("")
            self._chave_selecionada = chave
            self._popular_lista_filtrada()
        finally:
            self._atualizando_ui = False
        self._carregar_item_no_painel(self.lista_campos.currentRow())
        self.editor_traducao.setFocus()

    def forcar_consolidacao_pendente(self) -> None:
        """Consolida imediatamente qualquer edição válida pendente no temporizador de debounce."""
        self._temporizador_edicao.forcar_descarga()

    def _esta_oculto_em_janela_visivel(self) -> bool:
        janela = self.window()
        return janela is not self and janela.isVisible() and not self.isVisible()

    def _ao_mutar_protobuf(self, *_args: Any) -> None:
        self._campos_originais_cache = None
        if self._esta_oculto_em_janela_visivel():
            self._atualizacao_pendente = True
            return
        self._atualizacao_pendente = False
        self.atualizar_vista()

    def _ao_mutar_traducoes(self, idioma_mutado: str = "") -> None:
        if self._esta_oculto_em_janela_visivel():
            self._atualizacao_pendente = True
            return
        self._atualizacao_pendente = False
        if self._em_commit_local:
            self._atualizar_linha_em_lugar(idioma_mutado)
            return
        self._atualizar_com_cache_existente()

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        if self._atualizacao_pendente:
            self._atualizacao_pendente = False
            self.atualizar_vista()

    def _garantir_campos_originais_cacheados(self) -> list[CampoOriginalTraduzivel]:
        assert self._model is not None
        croqui_ro = self._model.obter_croqui_readonly()
        idioma_bruto = str(getattr(croqui_ro, "idioma_original", "") or "").strip()
        idioma_norm = normalizar_tag_bcp47(idioma_bruto)
        idioma_orig = idioma_norm if idioma_norm else IDIOMA_ORIGINAL_PADRAO
        self._idiomas_alvo_cache = idiomas_alvo_para(idioma_orig)
        if self._campos_originais_cache is None:
            self._campos_originais_cache = self._extrator_campos(croqui_ro)
        return self._campos_originais_cache

    def _formatar_rotulo_combo_idioma(self, locale: str) -> str:
        resumo = self._resumos_idiomas[locale]
        return f"{rotulo_idioma(locale)} ({resumo.atualizados}/{resumo.total})"

    def _sincronizar_combo_idiomas(self) -> str:
        assert self._model is not None
        campos = self._garantir_campos_originais_cacheados()
        traducoes_mem = self._model.obter_traducoes_em_memoria()
        self._resumos_idiomas = resumir_progresso_idiomas(
            campos, traducoes_mem, self._idiomas_alvo_cache
        )

        idioma_anterior = str(self.combo_idioma.currentData() or "")
        codigos_atuais = tuple(
            self.combo_idioma.itemData(i) for i in range(self.combo_idioma.count())
        )
        if codigos_atuais != self._idiomas_alvo_cache:
            self.combo_idioma.clear()
            for loc in self._idiomas_alvo_cache:
                self.combo_idioma.addItem(self._formatar_rotulo_combo_idioma(loc), loc)
            idx_ant = self.combo_idioma.findData(idioma_anterior)
            novo_idx = idx_ant if idx_ant >= 0 else 0
            self.combo_idioma.setCurrentIndex(novo_idx)
            self._indice_idioma_atual = novo_idx
        else:
            for i, loc in enumerate(self._idiomas_alvo_cache):
                self.combo_idioma.setItemText(i, self._formatar_rotulo_combo_idioma(loc))
            self._indice_idioma_atual = self.combo_idioma.currentIndex()

        return str(self.combo_idioma.currentData() or self._idiomas_alvo_cache[0])

    def _aplicar_direcao_idioma(self, idioma: str) -> None:
        eh_rtl = idioma_eh_rtl(idioma)
        direcao = Qt.LayoutDirection.RightToLeft if eh_rtl else Qt.LayoutDirection.LeftToRight
        self._direcao_atual = direcao
        self.editor_traducao.setLayoutDirection(direcao)
        opt_editor = self.editor_traducao.document().defaultTextOption()
        opt_editor.setTextDirection(direcao)
        self.editor_traducao.document().setDefaultTextOption(opt_editor)
        self._aplicar_direcao_preview()

    def _aplicar_direcao_preview(self) -> None:
        self.preview_markdown.setLayoutDirection(self._direcao_atual)
        opt_prev = self.preview_markdown.document().defaultTextOption()
        opt_prev.setTextDirection(self._direcao_atual)
        self.preview_markdown.document().setDefaultTextOption(opt_prev)

    def _atualizar_label_resumo_idioma(self, idioma_ativo: str) -> None:
        resumo = self._resumos_idiomas[idioma_ativo]
        self.label_resumo_idioma.setText(
            f"{rotulo_idioma(idioma_ativo)} — {resumo.atualizados}/{resumo.total} atualizados "
            f"({resumo.faltando} faltando, {resumo.desatualizados} desatualizada(s))"
        )

    def _formatar_texto_item_lista(self, item: ItemDiagnosticoTraducao) -> str:
        icone = _ICONES_STATUS.get(item.status, "•")
        return f"{icone} {item.contexto_legivel} [{item.campo}]"

    def _formatar_texto_status(self, item: ItemDiagnosticoTraducao) -> str:
        icone = _ICONES_STATUS.get(item.status, "")
        if item.status == "desatualizada":
            origem_ant_txt = "humano" if item.origem_anterior == "humano" else "IA"
            return (
                f"Status: {icone} Desatualizada "
                f"(texto original alterado · tradução anterior: {origem_ant_txt})"
            )
        return f"Status: {icone} {_ROTULOS_STATUS.get(item.status, item.status)}"

    def _atualizar_estado_botoes_item(
        self, item: ItemDiagnosticoTraducao, texto_atual: str
    ) -> None:
        tem_texto = bool(texto_atual.strip())
        pode_aprovar = (
            not self._rascunho_invalido and tem_texto and item.status in ("ia", "desatualizada")
        )
        self.btn_aprovar_revisao.setEnabled(pode_aprovar)
        self.btn_limpar.setEnabled(tem_texto or bool(item.traducao_atual))

    def _filtrar_itens_idioma(self) -> list[ItemDiagnosticoTraducao]:
        filtro_ativo = str(self.combo_filtro.currentData() or "todos")
        termo = self.campo_busca.text().strip().lower()
        resultado: list[ItemDiagnosticoTraducao] = []
        for item in self._itens_idioma_atual:
            if filtro_ativo != "todos" and item.status != filtro_ativo:
                continue
            if termo:
                alvo_busca = (
                    f"{item.contexto_legivel}\n{item.campo}\n"
                    f"{item.texto_original}\n{item.traducao_atual}\n{item.traducao_anterior}"
                ).lower()
                if termo not in alvo_busca:
                    continue
            resultado.append(item)
        return resultado

    def _popular_lista_filtrada(self) -> None:
        filtrados = self._filtrar_itens_idioma()
        self._itens_atuais = filtrados
        self.lista_campos.clear()
        indice_restaurar = -1
        for idx, item in enumerate(filtrados):
            self.lista_campos.addItem(QListWidgetItem(self._formatar_texto_item_lista(item)))
            if self._chave_selecionada == (item.uid, item.campo):
                indice_restaurar = idx

        if filtrados:
            alvo_row = indice_restaurar if indice_restaurar >= 0 else 0
            self.lista_campos.setCurrentRow(alvo_row)
            self._indice_linha_atual = alvo_row
        else:
            self._indice_linha_atual = -1
            self._limpar_painel_edicao()

    def _atualizar_com_cache_existente(self) -> None:
        assert self._model is not None
        self._atualizando_ui = True
        try:
            idioma_ativo = self._sincronizar_combo_idiomas()
            self._aplicar_direcao_idioma(idioma_ativo)
            self._atualizar_label_resumo_idioma(idioma_ativo)
            self._atualizar_banner_ia()
            campos = self._garantir_campos_originais_cacheados()
            self._itens_idioma_atual = diagnosticar_idioma_traducoes(
                campos, self._model.obter_sidecar_traducao(idioma_ativo), idioma_ativo
            )
            self._popular_lista_filtrada()
        finally:
            self._atualizando_ui = False

        if self._itens_atuais:
            self._carregar_item_no_painel(self.lista_campos.currentRow())

    def atualizar_vista(self) -> None:
        """Recalcula diagnóstico em memória (zero I/O) e sincroniza combo de idiomas, lista e editor."""
        if self._model is None:
            return
        self._atualizar_com_cache_existente()

    def _atualizar_linha_em_lugar(self, idioma_mutado: str) -> None:
        assert self._model is not None
        self._atualizando_ui = True
        try:
            campos = self._garantir_campos_originais_cacheados()
            idioma_ativo = str(self.combo_idioma.currentData() or "")
            self._resumos_idiomas = resumir_progresso_idiomas(
                campos, self._model.obter_traducoes_em_memoria(), self._idiomas_alvo_cache
            )
            for i, loc in enumerate(self._idiomas_alvo_cache):
                self.combo_idioma.setItemText(i, self._formatar_rotulo_combo_idioma(loc))
            if idioma_ativo:
                self._atualizar_label_resumo_idioma(idioma_ativo)
            self._atualizar_banner_ia()

            row = self.lista_campos.currentRow()
            if idioma_mutado == idioma_ativo and 0 <= row < len(self._itens_atuais):
                item_ant = self._itens_atuais[row]
                campo_orig = next(
                    (c for c in campos if c.uid == item_ant.uid and c.campo == item_ant.campo),
                    None,
                )
                if campo_orig is not None:
                    novo_item = diagnosticar_idioma_traducoes(
                        [campo_orig],
                        self._model.obter_sidecar_traducao(idioma_ativo),
                        idioma_ativo,
                    )[0]
                    self._itens_atuais[row] = novo_item
                    for idx_all, it_all in enumerate(self._itens_idioma_atual):
                        if it_all.uid == novo_item.uid and it_all.campo == novo_item.campo:
                            self._itens_idioma_atual[idx_all] = novo_item
                            break
                    ql = self.lista_campos.item(row)
                    if ql is not None:
                        ql.setText(self._formatar_texto_item_lista(novo_item))
                    self.label_status.setText(self._formatar_texto_status(novo_item))
                    self._atualizar_estado_botoes_item(
                        novo_item, self.editor_traducao.toPlainText()
                    )
        finally:
            self._atualizando_ui = False

    def _confirmar_saida_rascunho_invalido(self) -> bool:
        if not self._rascunho_invalido:
            return True
        resposta = confirmar_acao(
            self,
            "Rascunho de tradução inválido",
            "A tradução atual contém erro de integridade Markdown e não pôde ser aplicada.\n\n"
            "Deseja descartar o rascunho inválido e continuar?",
            botoes=BotaoPadrao.Discard | BotaoPadrao.Cancel,
            botao_padrao=BotaoPadrao.Cancel,
            executor=self._executor_confirmacao_descarte,
        )
        if resposta == BotaoPadrao.Discard:
            self._rascunho_invalido = False
            self.label_erro_validacao.setVisible(False)
            self._temporizador_edicao.descartar()
            return True
        return False

    def _ao_alterar_idioma(self, idx: int) -> None:
        if self._atualizando_ui or idx < 0:
            return
        if idx != self._indice_idioma_atual:
            if not self._confirmar_saida_rascunho_invalido():
                self._atualizando_ui = True
                try:
                    self.combo_idioma.setCurrentIndex(self._indice_idioma_atual)
                finally:
                    self._atualizando_ui = False
                return
            self.forcar_consolidacao_pendente()
            self._indice_idioma_atual = idx
        self._atualizar_com_cache_existente()

    def _ao_alterar_filtro(self, idx: int) -> None:
        if self._atualizando_ui or idx < 0:
            return
        if idx != self._indice_filtro_atual:
            if not self._confirmar_saida_rascunho_invalido():
                self._atualizando_ui = True
                try:
                    self.combo_filtro.setCurrentIndex(self._indice_filtro_atual)
                finally:
                    self._atualizando_ui = False
                return
            self.forcar_consolidacao_pendente()
            self._indice_filtro_atual = idx
        self._aplicar_filtro_e_busca()

    def _ao_alterar_busca(self, _texto: str) -> None:
        if self._atualizando_ui or self._model is None:
            return
        self.forcar_consolidacao_pendente()
        self._aplicar_filtro_e_busca()

    def _aplicar_filtro_e_busca(self) -> None:
        self._atualizando_ui = True
        try:
            self._popular_lista_filtrada()
        finally:
            self._atualizando_ui = False
        if self._itens_atuais:
            self._carregar_item_no_painel(self.lista_campos.currentRow())

    def _limpar_painel_edicao(self) -> None:
        self._chave_selecionada = None
        self._rascunho_invalido = False
        self._temporizador_edicao.descartar()
        self.label_contexto.setText("Nenhum campo correspondente ao filtro atual.")
        self.label_status.setText("")
        self.editor_original.setPlainText("")
        self.editor_traducao.setPlainText("")
        self.label_titulo_preview.setVisible(False)
        self.preview_markdown.setVisible(False)
        self.label_erro_validacao.setVisible(False)
        self.btn_aprovar_revisao.setEnabled(False)
        self.btn_limpar.setEnabled(False)

    def _obter_item_selecionado(self) -> ItemDiagnosticoTraducao | None:
        row = self.lista_campos.currentRow()
        if 0 <= row < len(self._itens_atuais):
            return self._itens_atuais[row]
        return None

    def _carregar_item_no_painel(self, row: int) -> None:
        if row < 0 or row >= len(self._itens_atuais):
            self._indice_linha_atual = -1
            self._limpar_painel_edicao()
            return

        item = self._itens_atuais[row]
        self._indice_linha_atual = row
        self._chave_selecionada = (item.uid, item.campo)
        self._rascunho_invalido = False
        self.label_contexto.setText(f"{item.contexto_legivel} ({item.campo})")
        self.label_status.setText(self._formatar_texto_status(item))
        self.editor_original.setPlainText(item.texto_original)
        texto_editavel = (
            item.traducao_anterior if item.status == "desatualizada" else item.traducao_atual
        )
        self._atualizando_ui = True
        try:
            self.editor_traducao.setPlainText(texto_editavel)
        finally:
            self._atualizando_ui = False

        self.label_titulo_preview.setVisible(item.eh_markdown)
        self.preview_markdown.setVisible(item.eh_markdown)
        self.label_erro_validacao.setVisible(False)
        self._atualizar_estado_botoes_item(item, texto_editavel)
        self._atualizar_preview_markdown()

    def _ao_selecionar_campo(self, row: int) -> None:
        if self._atualizando_ui:
            return
        if row != self._indice_linha_atual:
            if not self._confirmar_saida_rascunho_invalido():
                self._atualizando_ui = True
                try:
                    self.lista_campos.setCurrentRow(self._indice_linha_atual)
                finally:
                    self._atualizando_ui = False
                return
            self.forcar_consolidacao_pendente()
        self._carregar_item_no_painel(row)

    def _atualizar_preview_markdown(self) -> None:
        item = self._obter_item_selecionado()
        if item is not None and item.eh_markdown:
            self.preview_markdown.setMarkdown(self.editor_traducao.toPlainText())
            self._aplicar_direcao_preview()

    def _ao_digitar_traducao(self) -> None:
        if self._atualizando_ui:
            return
        self._atualizar_preview_markdown()
        item = self._obter_item_selecionado()
        if item is None or self._model is None:
            return
        texto = self.editor_traducao.toPlainText()
        if texto.strip():
            try:
                validar_integridade_markdown(item.texto_original, texto)
            except ErroValidacaoTraducao as exc:
                self._rascunho_invalido = True
                self._temporizador_edicao.descartar()
                self.label_erro_validacao.setText(str(exc))
                self.label_erro_validacao.setVisible(True)
                self._atualizar_estado_botoes_item(item, texto)
                return

        self._rascunho_invalido = False
        self.label_erro_validacao.setVisible(False)
        self._atualizar_estado_botoes_item(item, texto)
        self._temporizador_edicao.agendar(self._consolidar_edicao_atual)

    def _despachar_comando(self, cmd: ComandoSalvarTraducao) -> None:
        if self._historico is not None:
            if hasattr(self._historico, "executar"):
                self._historico.executar(cmd)
            else:
                self._historico.push(cmd)
        else:
            cmd.redo()

    def _consolidar_edicao_atual(self) -> None:
        item = self._obter_item_selecionado()
        assert item is not None and self._model is not None
        texto = self.editor_traducao.toPlainText()
        atual = self._model.obter_entrada_traducao_memoria(item.idioma, item.uid, item.campo)
        if not texto.strip():
            if atual is None:
                return
        elif (
            atual is not None
            and atual.texto == texto
            and atual.hash_origem == item.hash_origem
            and atual.origem == "humano"
        ):
            return

        pode_mesclar = bool(texto.strip())
        cmd = ComandoSalvarTraducao(
            model=self._model,
            idioma=item.idioma,
            uid=item.uid,
            campo=item.campo,
            texto_novo=texto,
            hash_origem=item.hash_origem,
            origem="humano",
            pode_mesclar=pode_mesclar,
            session_id=self.editor_traducao.property("_session_id") if pode_mesclar else None,
        )
        self._em_commit_local = True
        try:
            self._despachar_comando(cmd)
        finally:
            self._em_commit_local = False

    def _ao_aprovar_revisao_humana(self) -> None:
        self._temporizador_edicao.descartar()
        item = self._obter_item_selecionado()
        assert item is not None and self._model is not None
        texto = self.editor_traducao.toPlainText()
        cmd = ComandoSalvarTraducao(
            model=self._model,
            idioma=item.idioma,
            uid=item.uid,
            campo=item.campo,
            texto_novo=texto,
            hash_origem=item.hash_origem,
            origem="humano",
            pode_mesclar=False,
        )
        self._despachar_comando(cmd)

    def _ao_limpar_traducao(self) -> None:
        self._temporizador_edicao.descartar()
        self._rascunho_invalido = False
        self.label_erro_validacao.setVisible(False)
        item = self._obter_item_selecionado()
        assert item is not None and self._model is not None
        cmd = ComandoSalvarTraducao(
            model=self._model,
            idioma=item.idioma,
            uid=item.uid,
            campo=item.campo,
            texto_novo="",
            hash_origem=item.hash_origem,
            origem="humano",
            pode_mesclar=False,
        )
        self._despachar_comando(cmd)

    def ir_para_proximo_pendente(self) -> None:
        """Avança circularmente para o próximo item `faltando` ou `desatualizada` no idioma ativo."""
        if self._model is None:
            return
        if not self._confirmar_saida_rascunho_invalido():
            return
        self.forcar_consolidacao_pendente()

        total_atual = len(self._itens_atuais)
        if total_atual > 0:
            inicio = max(self.lista_campos.currentRow(), -1)
            for passo in range(1, total_atual + 1):
                cand_idx = (inicio + passo) % total_atual
                if self._itens_atuais[cand_idx].status in ("faltando", "desatualizada"):
                    self.lista_campos.setCurrentRow(cand_idx)
                    self.editor_traducao.setFocus()
                    return

        primeiro_pendente = next(
            (i for i in self._itens_idioma_atual if i.status in ("faltando", "desatualizada")),
            None,
        )
        if primeiro_pendente is None:
            return

        self._atualizando_ui = True
        try:
            self.combo_filtro.setCurrentIndex(self.combo_filtro.findData("todos"))
            self._indice_filtro_atual = self.combo_filtro.currentIndex()
            self.campo_busca.setText("")
            self._chave_selecionada = (primeiro_pendente.uid, primeiro_pendente.campo)
            self._popular_lista_filtrada()
        finally:
            self._atualizando_ui = False
        self._carregar_item_no_painel(self.lista_campos.currentRow())
        self.editor_traducao.setFocus()
