# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Painel de curadoria e revisão de mídias de beta (YouTube, Instagram, Blogs, TikTok, Facebook)
integrado ao CroquiModel e ao CroquiController (Undo/Redo).
"""

import unicodedata
from collections.abc import Callable, Sequence
from functools import partial
from typing import Any

import shiboken6
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QFont, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from aresta_api.proto.generated import beta_pb2
from coleta_de_betas.curadoria.dialogo_coletar_betas import (
    CHAVE_TAREFA_COLETA_BETAS,
    DialogoColetarBetas,
    InfoEscaladaColeta,
    extrair_escaladas_do_croqui,
)
from coleta_de_betas.curadoria.provedor_imagem_aresta import (
    ProvedorImagemAresta,
    obter_pixmap_fallback,
)
from editor.controllers.croqui_controller import (
    LIMIAR_APROVACAO_AUTO_BETA,
    LIMIAR_REJEICAO_AUTO_BETA,
)
from editor.core.instancia_unica import ativar_janela_existente
from editor.views.gerenciador_tarefas_background import GerenciadorTarefasBackground

TAMANHO_FATIA_CARDS_PADRAO = 5
TAMANHO_PAGINA_CURADORIA = 50


def normalizar_texto_busca(texto: str) -> str:
    """Normaliza texto para busca insensível a maiúsculas/minúsculas e diacríticos."""
    decomposto = unicodedata.normalize("NFKD", texto)
    sem_acentos = "".join(ch for ch in decomposto if not unicodedata.combining(ch))
    return sem_acentos.casefold().strip()


def gerar_prompt_mcp_avaliacao_betas(id_croqui: str = "", nome_croqui: str = "") -> str:
    """
    Gera o comando MCP contextualizado para o agente avaliar todos os `betas_nao_scorados`
    do croqui ativo utilizando o servidor `editor-aresta`.
    """
    id_limpo = id_croqui.strip()
    nome_limpo = nome_croqui.strip()
    if id_limpo:
        identificacao = (
            f'"{nome_limpo}" (`id_croqui="{id_limpo}"`)'
            if nome_limpo
            else f'`id_croqui="{id_limpo}"`'
        )
        return (
            f"Usando o servidor MCP `editor-aresta`, avalie e pontue todos os `betas_nao_scorados` "
            f"do croqui {identificacao}:\n"
            "1. Siga as instruções da skill `avaliar_betas_croqui` (se não estiver no seu workspace local, "
            'carregue-a chamando `aresta_ler_skill(nome_skill="avaliar_betas_croqui")` no MCP `editor-aresta`).\n'
            f'2. Passe sempre `id_croqui="{id_limpo}"` em todas as chamadas ao `editor-aresta` '
            "(`aresta_listar_betas_nao_scorados`, `aresta_pontuar_betas`, `aresta_status_workspace`)."
        )
    return (
        "Usando o servidor MCP `editor-aresta`, avalie e pontue todos os `betas_nao_scorados` deste croqui.\n"
        "Siga as instruções da skill `avaliar_betas_croqui` (se não estiver no seu workspace local, "
        'carregue-a chamando `aresta_ler_skill(nome_skill="avaliar_betas_croqui")` no MCP `editor-aresta`).'
    )


def gerar_instrucoes_banner_mcp_avaliacao(id_croqui: str = "", nome_croqui: str = "") -> str:
    """Gera o texto resumido do banner da seção `1. Betas Não Scorados` com apenas 2 passos."""
    _ = id_croqui
    nome_limpo = nome_croqui.strip()
    alvo = f' do croqui "{nome_limpo}"' if nome_limpo else " deste croqui"
    return (
        "💡 Passo 1: Conecte seu agente de IA (Cursor, Claude, Antigravity) ao servidor MCP "
        '`editor-aresta` clicando em "🔌 Conectar Agente (MCP)...".\n'
        'Passo 2: Clique em "📋 Copiar Prompt MCP" e cole o comando no chat do agente '
        f"para avaliar todos os betas não scorados{alvo}."
    )


INSTRUCOES_MCP_AVALIACAO = gerar_instrucoes_banner_mcp_avaliacao()


_ROTULOS_POR_FONTE: dict[int, str] = {
    beta_pb2.FonteMidia.YOUTUBE: "YouTube",
    beta_pb2.FonteMidia.INSTAGRAM: "Instagram",
    beta_pb2.FonteMidia.BLOG: "Blog",
    beta_pb2.FonteMidia.TIKTOK: "TikTok",
    beta_pb2.FonteMidia.FACEBOOK: "Facebook",
    beta_pb2.FonteMidia.TWITTER: "Twitter",
    beta_pb2.FonteMidia.REDDIT: "Reddit",
    beta_pb2.FonteMidia.OUTRO_UGC: "Outro UGC",
}


def _rotulo_fonte(fonte: int) -> str:
    return _ROTULOS_POR_FONTE.get(fonte, "Mídia")


class SecaoExpansivelCuradoria(QFrame):
    """
    Seção de curadoria com cabeçalho clicável estilo Expando (▼ / ▶) que oculta ou exibe
    seu container de conteúdo sem exibir checkboxes enganosos de seleção.
    """

    expansao_alterada = Signal(bool)

    def __init__(
        self,
        titulo: str = "",
        expandida: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._titulo: str = titulo
        self._expandida: bool = expandida

        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet("""
            SecaoExpansivelCuradoria {
                background-color: #f8fafc;
                border: 1px solid #cbd5e1;
                border-radius: 8px;
            }
        """)

        layout_externo = QVBoxLayout(self)
        layout_externo.setContentsMargins(8, 8, 8, 8)
        layout_externo.setSpacing(8)

        self.botao_cabecalho = QPushButton()
        self.botao_cabecalho.setCursor(Qt.CursorShape.PointingHandCursor)
        self.botao_cabecalho.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.botao_cabecalho.setStyleSheet("""
            QPushButton {
                text-align: left;
                font-weight: bold;
                font-size: 13px;
                color: #0f172a;
                background-color: #e2e8f0;
                border: none;
                border-radius: 6px;
                padding: 8px 12px;
            }
            QPushButton:hover {
                background-color: #cbd5e1;
            }
        """)
        self.botao_cabecalho.clicked.connect(self.alternar_expansao)
        layout_externo.addWidget(self.botao_cabecalho)

        self.container_conteudo = QWidget()
        self.layout_conteudo = QVBoxLayout(self.container_conteudo)
        self.layout_conteudo.setContentsMargins(4, 4, 4, 4)
        self.layout_conteudo.setSpacing(8)
        layout_externo.addWidget(self.container_conteudo)

        self._atualizar_estado_visual()

    def _atualizar_estado_visual(self) -> None:
        seta = "▼" if self._expandida else "▶"
        self.botao_cabecalho.setText(f"{seta}  {self._titulo}")
        self.container_conteudo.setVisible(self._expandida)

    def esta_expandida(self) -> bool:
        """Retorna True se o conteúdo da seção está expandido."""
        return self._expandida

    def definir_expandida(self, expandida: bool) -> None:
        """Expande ou recolhe a seção e emite `expansao_alterada` quando o estado muda."""
        expandida_bool = bool(expandida)
        if self._expandida == expandida_bool:
            return
        self._expandida = expandida_bool
        self._atualizar_estado_visual()
        self.expansao_alterada.emit(self._expandida)

    def alternar_expansao(self) -> None:
        """Inverte o estado de expansão da seção ao clicar no cabeçalho."""
        self.definir_expandida(not self._expandida)

    def setTitle(self, titulo: str) -> None:
        """Atualiza o título exibido no botão de cabeçalho preservando o ícone ▼/▶."""
        self._titulo = titulo
        self._atualizar_estado_visual()

    def title(self) -> str:
        """Retorna o texto atual do cabeçalho (incluindo o indicador ▼/▶)."""
        return str(self.botao_cabecalho.text())


_ESTILO_CARDS_CURADORIA = """
CardBetaCuradoria {
    background-color: #ffffff;
    border: 1px solid #e0e0e0;
    border-radius: 8px;
    margin-bottom: 4px;
    padding: 6px;
}
CardBetaCuradoria:hover {
    border: 1px solid #0066cc;
}
QLabel#LabelViaSetor {
    background-color: #f0fdf4;
    color: #166534;
    font-weight: bold;
    border: 1px solid #bbf7d0;
    border-radius: 4px;
    padding: 2px 8px;
    font-size: 11px;
}
QLabel#LabelFonteBeta {
    background-color: #eef2ff;
    color: #1e40af;
    font-weight: bold;
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 10px;
}
QLabel#LabelScoreAlto {
    background-color: #28a745;
    color: #ffffff;
    font-weight: bold;
    border-radius: 4px;
    padding: 3px 6px;
}
QLabel#LabelScoreMedio {
    background-color: #ffc107;
    color: #ffffff;
    font-weight: bold;
    border-radius: 4px;
    padding: 3px 6px;
}
QLabel#LabelScoreBaixo {
    background-color: #dc3545;
    color: #ffffff;
    font-weight: bold;
    border-radius: 4px;
    padding: 3px 6px;
}
QLabel#LabelUrlBeta {
    color: #0066cc;
    font-size: 11px;
}
QLabel#LabelReasoningBeta {
    background-color: #f1f5f9;
    border-left: 3px solid #2b579a;
    border-radius: 3px;
    padding: 4px 8px;
    color: #1e293b;
    font-size: 11px;
}
QLabel#LabelSnippetsBeta {
    color: #666666;
    font-size: 11px;
}
QPushButton#BtnAprovarBeta {
    background-color: #28a745;
    color: white;
    font-weight: bold;
    padding: 5px 10px;
    border-radius: 4px;
}
QPushButton#BtnRejeitarBeta {
    background-color: #dc3545;
    color: white;
    font-weight: bold;
    padding: 5px 10px;
    border-radius: 4px;
}
QPushButton#BtnRestaurarBeta {
    background-color: #0969da;
    color: white;
    font-weight: bold;
    padding: 5px 10px;
    border-radius: 4px;
}
"""
_FONTE_TITULO_CARD: QFont | None = None


def _obter_fonte_titulo_card() -> QFont:
    global _FONTE_TITULO_CARD
    if _FONTE_TITULO_CARD is None:
        _FONTE_TITULO_CARD = QFont("Segoe UI", 10, QFont.Weight.Bold)
    return _FONTE_TITULO_CARD


class CardBetaCuradoria(QFrame):
    """
    Card individual de revisão 1 a 1 de uma mídia ou candidato a beta, exibindo
    thumbnail estilo preview do WhatsApp (com cache offline), metadados e botões de ação.
    """

    def __init__(
        self,
        midia: beta_pb2.MidiaBeta,
        nome_escalada: str,
        nome_setor: str = "",
        score_llm: int | None = None,
        justificativa_llm: str = "",
        snippets: Sequence[str] = (),
        ao_aprovar: Callable[[], Any] | None = None,
        ao_rejeitar: Callable[[], Any] | None = None,
        ao_restaurar: Callable[[], Any] | None = None,
        provedor_imagem: ProvedorImagemAresta | None = None,
        carregar_assincrono: bool = True,
        usar_apenas_fallback: bool = False,
        chave_reconciliacao: tuple[Any, ...] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.midia = midia
        self.nome_escalada = nome_escalada
        self.nome_setor = nome_setor
        self.chave_reconciliacao = chave_reconciliacao
        self._ao_aprovar_cb: Callable[[], Any] = ao_aprovar or (lambda: None)
        self._ao_rejeitar_cb: Callable[[], Any] = ao_rejeitar or (lambda: None)
        self._ao_restaurar_cb: Callable[[], Any] = ao_restaurar or (lambda: None)
        self._chave_thumb: str = ""
        self._provedor = provedor_imagem or ProvedorImagemAresta()

        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setMinimumHeight(112)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        layout_principal = QHBoxLayout(self)
        layout_principal.setContentsMargins(8, 6, 8, 6)
        layout_principal.setSpacing(12)

        self.label_thumbnail = QLabel()
        self.label_thumbnail.setFixedSize(120, 90)
        self.label_thumbnail.setScaledContents(True)
        if usar_apenas_fallback or not self.midia.url:
            self.label_thumbnail.setPixmap(obter_pixmap_fallback(self.midia.fonte))
        elif carregar_assincrono:
            pixmap_imediato = self._provedor.obter_pixmap_imediato(self.midia.url, self.midia.fonte)
            if pixmap_imediato is not None:
                self.label_thumbnail.setPixmap(pixmap_imediato)
            else:
                self.label_thumbnail.setPixmap(obter_pixmap_fallback(self.midia.fonte))
                self._chave_thumb = self._provedor.solicitar_pixmap_assincrono(
                    self.midia.url,
                    self.midia.fonte,
                    self._ao_carregar_thumbnail,
                )
        else:
            self.label_thumbnail.setPixmap(
                self._provedor.obter_pixmap(self.midia.url, self.midia.fonte)
            )
        layout_principal.addWidget(self.label_thumbnail, alignment=Qt.AlignmentFlag.AlignTop)

        layout_textos = QVBoxLayout()
        layout_textos.setSpacing(4)

        texto_via_setor = (
            f"🧗 Via: {nome_escalada}  •  📍 {nome_setor}"
            if nome_setor
            else f"🧗 Via: {nome_escalada}"
        )
        self.label_via_setor = QLabel(texto_via_setor)
        self.label_via_setor.setObjectName("LabelViaSetor")
        self.label_via_setor.setWordWrap(True)
        self.label_via_setor.setMinimumWidth(80)
        layout_textos.addWidget(self.label_via_setor)

        layout_cabecalho = QHBoxLayout()
        titulo_exibido = self.midia.titulo or self.midia.url
        self.label_titulo = QLabel(titulo_exibido)
        self.label_titulo.setFont(_obter_fonte_titulo_card())
        self.label_titulo.setWordWrap(True)
        self.label_titulo.setMinimumWidth(80)
        layout_cabecalho.addWidget(self.label_titulo, stretch=1)

        self.label_fonte = QLabel(_rotulo_fonte(self.midia.fonte))
        self.label_fonte.setObjectName("LabelFonteBeta")
        layout_cabecalho.addWidget(self.label_fonte)

        self.label_score: QLabel | None = None
        if score_llm is not None:
            nome_obj_score = (
                "LabelScoreAlto"
                if score_llm >= LIMIAR_APROVACAO_AUTO_BETA
                else (
                    "LabelScoreMedio"
                    if score_llm >= LIMIAR_REJEICAO_AUTO_BETA
                    else "LabelScoreBaixo"
                )
            )
            self.label_score = QLabel(f"Confiança: {score_llm}%")
            self.label_score.setObjectName(nome_obj_score)
            layout_cabecalho.addWidget(self.label_score)

        layout_textos.addLayout(layout_cabecalho)

        self.label_url = QLabel(f'<a href="{self.midia.url}">{self.midia.url}</a>')
        self.label_url.setObjectName("LabelUrlBeta")
        self.label_url.setOpenExternalLinks(True)
        self.label_url.setMinimumWidth(80)
        layout_textos.addWidget(self.label_url)

        self.label_reasoning: QLabel | None = None
        if justificativa_llm:
            self.label_reasoning = QLabel(f"💡 Justificativa LLM: {justificativa_llm}")
            self.label_reasoning.setObjectName("LabelReasoningBeta")
            self.label_reasoning.setWordWrap(True)
            self.label_reasoning.setMinimumWidth(80)
            layout_textos.addWidget(self.label_reasoning)

        self.label_snippets: QLabel | None = None
        if snippets:
            texto_snippets = " | ".join(snippets)
            self.label_snippets = QLabel(f"Trechos: {texto_snippets}")
            self.label_snippets.setObjectName("LabelSnippetsBeta")
            self.label_snippets.setWordWrap(True)
            self.label_snippets.setMinimumWidth(80)
            layout_textos.addWidget(self.label_snippets)

        layout_principal.addLayout(layout_textos, stretch=1)

        # Coluna de ações individuais (1 a 1)
        layout_botoes = QVBoxLayout()
        layout_botoes.setSpacing(6)

        self.btn_aprovar: QPushButton | None = None
        if ao_aprovar is not None:
            self.btn_aprovar = QPushButton("✅ Aprovar")
            self.btn_aprovar.setObjectName("BtnAprovarBeta")
            self.btn_aprovar.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_aprovar.clicked.connect(self._disparar_aprovar)
            layout_botoes.addWidget(self.btn_aprovar)

        self.btn_rejeitar: QPushButton | None = None
        if ao_rejeitar is not None:
            self.btn_rejeitar = QPushButton("❌ Rejeitar")
            self.btn_rejeitar.setObjectName("BtnRejeitarBeta")
            self.btn_rejeitar.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_rejeitar.clicked.connect(self._disparar_rejeitar)
            layout_botoes.addWidget(self.btn_rejeitar)

        self.btn_restaurar: QPushButton | None = None
        if ao_restaurar is not None:
            self.btn_restaurar = QPushButton("↩️ Restaurar")
            self.btn_restaurar.setObjectName("BtnRestaurarBeta")
            self.btn_restaurar.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_restaurar.clicked.connect(self._disparar_restaurar)
            layout_botoes.addWidget(self.btn_restaurar)

        layout_botoes.addStretch()
        layout_principal.addLayout(layout_botoes)

    def _disparar_aprovar(self, _checked: bool = False) -> None:
        self._ao_aprovar_cb()

    def _disparar_rejeitar(self, _checked: bool = False) -> None:
        self._ao_rejeitar_cb()

    def _disparar_restaurar(self, _checked: bool = False) -> None:
        self._ao_restaurar_cb()

    def atualizar_acoes(
        self,
        ao_aprovar: Callable[[], Any] | None = None,
        ao_rejeitar: Callable[[], Any] | None = None,
        ao_restaurar: Callable[[], Any] | None = None,
    ) -> None:
        """Atualiza em O(1) os callbacks de clique do card sem reconstruir widgets ou sinais."""
        self._ao_aprovar_cb = ao_aprovar or (lambda: None)
        self._ao_rejeitar_cb = ao_rejeitar or (lambda: None)
        self._ao_restaurar_cb = ao_restaurar or (lambda: None)

    def _ao_carregar_thumbnail(self, pixmap: QPixmap) -> None:
        self._chave_thumb = ""
        if shiboken6.isValid(self.label_thumbnail):
            self.label_thumbnail.setPixmap(pixmap)

    def encerrar_worker(self) -> None:
        """Cancela sem bloquear a UI thread o callback pendente no pool de thumbnails."""
        if self._chave_thumb:
            self._provedor.cancelar_callback_assincrono(
                self._chave_thumb, self._ao_carregar_thumbnail
            )
            self._chave_thumb = ""


class BarraPaginacaoSecao(QFrame):
    """Barra compacta de paginação ('◀ Anterior', indicador e 'Próxima ▶') para seções extensas."""

    pagina_alterada = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pagina_atual: int = 0
        self._total_paginas: int = 1
        self.setObjectName("BarraPaginacaoCuradoria")
        self.setStyleSheet(
            "#BarraPaginacaoCuradoria { background-color: #f1f5f9; border: 1px solid #cbd5e1; "
            "border-radius: 6px; padding: 4px 8px; }"
        )
        self.setVisible(False)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(8)

        self.btn_anterior = QPushButton("◀ Anterior")
        self.btn_anterior.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_anterior.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_anterior.clicked.connect(self._ir_pagina_anterior)
        layout.addWidget(self.btn_anterior)

        self.label_pagina = QLabel("")
        self.label_pagina.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.label_pagina, stretch=1)

        self.btn_proxima = QPushButton("Próxima ▶")
        self.btn_proxima.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_proxima.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.btn_proxima.clicked.connect(self._ir_proxima_pagina)
        layout.addWidget(self.btn_proxima)

    def _ir_pagina_anterior(self) -> None:
        self.pagina_alterada.emit(self._pagina_atual - 1)

    def _ir_proxima_pagina(self) -> None:
        self.pagina_alterada.emit(self._pagina_atual + 1)

    def atualizar_estado(self, total_itens: int, tamanho_pagina: int, pagina_atual: int) -> int:
        """
        Ajusta a página atual ao intervalo válido, atualiza rótulo/botões e oculta a barra
        quando `total_itens <= tamanho_pagina`. Retorna o índice de página efetivo (base 0).
        """
        if total_itens <= tamanho_pagina:
            self._pagina_atual = 0
            self._total_paginas = 1
            self.setVisible(False)
            return 0

        total_paginas = (total_itens + tamanho_pagina - 1) // tamanho_pagina
        pagina_efetiva = max(0, min(pagina_atual, total_paginas - 1))
        self._pagina_atual = pagina_efetiva
        self._total_paginas = total_paginas

        inicio = pagina_efetiva * tamanho_pagina + 1
        fim = min(total_itens, (pagina_efetiva + 1) * tamanho_pagina)
        self.label_pagina.setText(
            f"Mostrando {inicio}–{fim} de {total_itens} "
            f"(Página {pagina_efetiva + 1} de {total_paginas})"
        )
        self.btn_anterior.setEnabled(pagina_efetiva > 0)
        self.btn_proxima.setEnabled(pagina_efetiva + 1 < total_paginas)
        self.setVisible(True)
        return pagina_efetiva


class PainelCuradoria(QWidget):
    """
    Aba de revisão e curadoria de betas com 4 seções expansíveis na ordem do pipeline:
    1. Betas Não Scorados (coletados, aguardando avaliação LLM via MCP)
    2. Betas Não Revisados (avaliados pelo LLM, ordenados por score decrescente, com ações em lote)
    3. Betas Aprovados (publicados em Escalada.betas)
    4. Betas Rejeitados (mantidos em curadoria_betas.md para bloquear re-scraping; inicia recolhida)
    """

    def __init__(
        self,
        provedor_imagem: ProvedorImagemAresta | None = None,
        carregar_assincrono: bool = True,
        ao_solicitar_conexao_mcp: Callable[[], Any] | None = None,
        ao_solicitar_avaliacao_ia: Callable[[str], Any] | None = None,
        tamanho_fatia_cards: int | None = None,
        tamanho_pagina: int = TAMANHO_PAGINA_CURADORIA,
        habilitar_acp: bool = False,
        duracao_feedback_copia_ms: int = 2000,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.model: Any | None = None
        self.controller: Any | None = None
        self.provedor_imagem = provedor_imagem or ProvedorImagemAresta()
        self.carregar_assincrono = carregar_assincrono
        self.ao_solicitar_conexao_mcp = ao_solicitar_conexao_mcp
        self.ao_solicitar_avaliacao_ia = ao_solicitar_avaliacao_ia
        self._habilitar_acp: bool = bool(habilitar_acp)
        self._duracao_feedback_copia_ms: int = max(0, int(duracao_feedback_copia_ms))
        self.tamanho_fatia_cards: int = (
            (TAMANHO_FATIA_CARDS_PADRAO if carregar_assincrono else 0)
            if tamanho_fatia_cards is None
            else max(0, int(tamanho_fatia_cards))
        )
        self.tamanho_pagina: int = max(1, int(tamanho_pagina))
        self.filtro_escalada_uid: str = ""
        self.termo_busca_normalizado: str = ""
        self._paginas_secao: dict[str, int] = {"ns": 0, "nr": 0, "ap": 0, "rej": 0}

        self.cards_nao_scorados: list[CardBetaCuradoria] = []
        self.cards_nao_revisados: list[CardBetaCuradoria] = []
        self.cards_aprovados: list[CardBetaCuradoria] = []
        self.cards_rejeitados: list[CardBetaCuradoria] = []
        self._scores_nao_revisados_atuais: list[int] = []
        self._alvos_nao_revisados_filtrados: set[tuple[str, int]] = set()
        self._itens_rejeitados_atuais: list[tuple[str, int, Any, InfoEscaladaColeta]] = []
        self._assinatura_combo_escaladas: tuple[tuple[str, str, str], ...] | None = None
        self._fatias_pendentes: list[
            tuple[QVBoxLayout, list[CardBetaCuradoria], dict[str, Any], QWidget]
        ] = []
        self._timer_fatia_agendado: bool = False
        self._atualizacao_pendente: bool = False
        self._agendado_timer: bool = False
        self._encerrado: bool = False
        self._janela_coleta_local: DialogoColetarBetas | None = None
        self.total_atualizacoes_visualizacao: int = 0

        layout_principal = QVBoxLayout(self)
        layout_principal.setContentsMargins(12, 12, 12, 12)
        layout_principal.setSpacing(10)

        # Barra superior: Filtro por escalada + Busca textual + Resumo + Botão Coletar Betas
        barra_superior = QHBoxLayout()
        barra_superior.addWidget(QLabel("Escalada:"))

        self.combo_escalada = QComboBox()
        self.combo_escalada.setMinimumWidth(220)
        self.combo_escalada.currentIndexChanged.connect(self._ao_trocar_filtro_escalada)
        barra_superior.addWidget(self.combo_escalada)

        self.campo_busca = QLineEdit()
        self.campo_busca.setObjectName("CampoBuscaCuradoria")
        self.campo_busca.setPlaceholderText("🔍 Filtrar por título, URL, via ou setor...")
        self.campo_busca.setClearButtonEnabled(True)
        self.campo_busca.setMinimumWidth(200)
        self.campo_busca.textChanged.connect(self._ao_alterar_texto_busca)
        barra_superior.addWidget(self.campo_busca, stretch=1)

        self.label_status = QLabel("Nenhum croqui carregado.")
        self.label_status.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        barra_superior.addWidget(self.label_status)

        self.btn_coletar_betas = QPushButton("🌐 Coletar Betas...")
        self.btn_coletar_betas.setObjectName("BtnColetarBetas")
        self.btn_coletar_betas.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_coletar_betas.setStyleSheet(
            "background-color: #0969da; color: white; font-weight: bold; "
            "padding: 6px 14px; border-radius: 4px;"
        )
        self.btn_coletar_betas.clicked.connect(self.abrir_wizard_coleta)
        barra_superior.addWidget(self.btn_coletar_betas)

        layout_principal.addLayout(barra_superior)

        # Scroll principal com as 4 seções expansíveis
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.container_secoes = QWidget()
        self.container_secoes.setStyleSheet(_ESTILO_CARDS_CURADORIA)
        self.layout_secoes = QVBoxLayout(self.container_secoes)
        self.layout_secoes.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.layout_secoes.setSpacing(12)
        self.scroll_area.setWidget(self.container_secoes)
        layout_principal.addWidget(self.scroll_area, stretch=1)

        # 1. Seção Betas Não Scorados (Aguardando Avaliação LLM via MCP) — 1ª na pipeline
        self.secao_nao_scorados = SecaoExpansivelCuradoria(
            "1. Betas Não Scorados - Aguardando Avaliação LLM",
            expandida=True,
        )
        self.banner_mcp = QFrame()
        self.banner_mcp.setObjectName("BannerMcpCuradoria")
        self.banner_mcp.setStyleSheet(
            "#BannerMcpCuradoria { background-color: #fff8c5; border: 1px solid #d4a72c; border-radius: 6px; padding: 6px; }"
        )
        self.banner_mcp.setVisible(False)
        layout_banner = QHBoxLayout(self.banner_mcp)
        self.label_instrucoes_mcp = QLabel(INSTRUCOES_MCP_AVALIACAO)
        self.label_instrucoes_mcp.setWordWrap(True)
        layout_banner.addWidget(self.label_instrucoes_mcp, stretch=1)

        layout_botoes_mcp = QVBoxLayout()
        self.btn_avaliar_betas_ia = QPushButton("✨ Avaliar Betas com IA")
        self.btn_avaliar_betas_ia.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_avaliar_betas_ia.setStyleSheet(
            "QPushButton { background-color: #2b579a; color: #ffffff; font-weight: bold; "
            "border-radius: 4px; padding: 5px 10px; }"
            "QPushButton:hover { background-color: #1e4079; }"
        )
        self.btn_avaliar_betas_ia.clicked.connect(self.avaliar_betas_com_ia)
        self.btn_avaliar_betas_ia.setVisible(self._habilitar_acp)
        layout_botoes_mcp.addWidget(self.btn_avaliar_betas_ia)

        self.btn_conectar_mcp = QPushButton("🔌 Conectar Agente (MCP)...")
        self.btn_conectar_mcp.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_conectar_mcp.clicked.connect(self.abrir_conexao_mcp)
        layout_botoes_mcp.addWidget(self.btn_conectar_mcp)

        self.btn_copiar_prompt_mcp = QPushButton("📋 Copiar Prompt MCP")
        self.btn_copiar_prompt_mcp.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copiar_prompt_mcp.clicked.connect(self._copiar_prompt_mcp)
        layout_botoes_mcp.addWidget(self.btn_copiar_prompt_mcp)
        layout_banner.addLayout(layout_botoes_mcp)

        self.secao_nao_scorados.layout_conteudo.addWidget(self.banner_mcp)
        self.barra_paginacao_nao_scorados = BarraPaginacaoSecao()
        self.barra_paginacao_nao_scorados.pagina_alterada.connect(
            partial(self._ao_trocar_pagina_secao, "ns")
        )
        self.secao_nao_scorados.layout_conteudo.addWidget(self.barra_paginacao_nao_scorados)
        self.layout_nao_scorados = QVBoxLayout()
        self.secao_nao_scorados.layout_conteudo.addLayout(self.layout_nao_scorados)
        self.layout_secoes.addWidget(self.secao_nao_scorados)

        # 2. Seção Betas Não Revisados (Avaliados pelo LLM) — 2ª na pipeline, com ações em lote por score
        self.secao_nao_revisados = SecaoExpansivelCuradoria(
            "2. Betas Não Revisados - Avaliados pelo LLM",
            expandida=True,
        )
        barra_lote = QFrame()
        barra_lote.setObjectName("BarraLoteCuradoria")
        barra_lote.setStyleSheet(
            "#BarraLoteCuradoria { background-color: #f1f5f9; border: 1px solid #cbd5e1; border-radius: 6px; padding: 6px; }"
        )
        layout_lote = QHBoxLayout(barra_lote)
        layout_lote.addWidget(QLabel("Limiar de confiança LLM:"))

        self.spin_limiar_score = QSpinBox()
        self.spin_limiar_score.setMinimumWidth(85)
        self.spin_limiar_score.setRange(0, 100)
        self.spin_limiar_score.setSuffix("%")
        self.spin_limiar_score.setValue(LIMIAR_APROVACAO_AUTO_BETA)
        self.spin_limiar_score.valueChanged.connect(self._atualizar_botoes_lote_score)
        layout_lote.addWidget(self.spin_limiar_score)

        self.btn_aprovar_lote_score = QPushButton(
            f"✅ Aprovar >= {LIMIAR_APROVACAO_AUTO_BETA}% (0)"
        )
        self.btn_aprovar_lote_score.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_aprovar_lote_score.setStyleSheet(
            "background-color: #28a745; color: white; font-weight: bold; "
            "padding: 5px 10px; border-radius: 4px;"
        )
        self.btn_aprovar_lote_score.clicked.connect(self._aprovar_lote_por_score)
        layout_lote.addWidget(self.btn_aprovar_lote_score)

        self.btn_rejeitar_lote_score = QPushButton("❌ Rejeitar < 80% (0)")
        self.btn_rejeitar_lote_score.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rejeitar_lote_score.setStyleSheet(
            "background-color: #dc3545; color: white; font-weight: bold; "
            "padding: 5px 10px; border-radius: 4px;"
        )
        self.btn_rejeitar_lote_score.clicked.connect(self._rejeitar_lote_por_score)
        layout_lote.addWidget(self.btn_rejeitar_lote_score)
        layout_lote.addStretch(1)

        self.secao_nao_revisados.layout_conteudo.addWidget(barra_lote)
        self.barra_paginacao_nao_revisados = BarraPaginacaoSecao()
        self.barra_paginacao_nao_revisados.pagina_alterada.connect(
            partial(self._ao_trocar_pagina_secao, "nr")
        )
        self.secao_nao_revisados.layout_conteudo.addWidget(self.barra_paginacao_nao_revisados)
        self.layout_nao_revisados = QVBoxLayout()
        self.secao_nao_revisados.layout_conteudo.addLayout(self.layout_nao_revisados)
        self.layout_secoes.addWidget(self.secao_nao_revisados)

        # 3. Seção Betas Aprovados (Publicados na Escalada)
        self.secao_aprovados = SecaoExpansivelCuradoria(
            "3. Betas Aprovados - Publicados na Escalada",
            expandida=True,
        )
        self.barra_paginacao_aprovados = BarraPaginacaoSecao()
        self.barra_paginacao_aprovados.pagina_alterada.connect(
            partial(self._ao_trocar_pagina_secao, "ap")
        )
        self.secao_aprovados.layout_conteudo.addWidget(self.barra_paginacao_aprovados)
        self.layout_aprovados = QVBoxLayout()
        self.secao_aprovados.layout_conteudo.addLayout(self.layout_aprovados)
        self.layout_secoes.addWidget(self.secao_aprovados)

        # 4. Seção Betas Rejeitados (Bloqueados contra Re-Scraping) — inicia recolhida e lazy
        self.secao_rejeitados = SecaoExpansivelCuradoria(
            "4. Betas Rejeitados - Ignorados em Futuras Coletas",
            expandida=False,
        )
        self.barra_paginacao_rejeitados = BarraPaginacaoSecao()
        self.barra_paginacao_rejeitados.pagina_alterada.connect(
            partial(self._ao_trocar_pagina_secao, "rej")
        )
        self.secao_rejeitados.layout_conteudo.addWidget(self.barra_paginacao_rejeitados)
        self.layout_rejeitados = QVBoxLayout()
        self.secao_rejeitados.layout_conteudo.addLayout(self.layout_rejeitados)
        self.secao_rejeitados.expansao_alterada.connect(self._ao_alternar_expansao_rejeitados)
        self.layout_secoes.addWidget(self.secao_rejeitados)
        self._atualizar_botoes_lote_score()

    def abrir_conexao_mcp(self) -> None:
        """Abre o diálogo/assistente de conexão MCP da janela principal ou callback configurado."""
        if self.ao_solicitar_conexao_mcp is not None:
            self.ao_solicitar_conexao_mcp()
            return
        janela = self.window()
        exibir_mcp = getattr(janela, "_exibir_conexao_mcp", None)
        if callable(exibir_mcp):
            exibir_mcp()

    def avaliar_betas_com_ia(self) -> None:
        """Despacha o prompt contextualizado de avaliação de betas para o callback desacoplado de IA."""
        id_croqui, nome_croqui = self._obter_identificacao_croqui_ativo()
        prompt = gerar_prompt_mcp_avaliacao_betas(id_croqui=id_croqui, nome_croqui=nome_croqui)
        if self.ao_solicitar_avaliacao_ia is not None:
            self.ao_solicitar_avaliacao_ia(prompt)
            return
        janela = self.window()
        despachar_ia = getattr(janela, "abrir_e_enviar_prompt_agente_ia", None)
        if callable(despachar_ia):
            despachar_ia(prompt)

    def _obter_identificacao_croqui_ativo(self) -> tuple[str, str]:
        if self.model is None:
            return "", ""
        croqui_ro = self.model.obter_croqui_readonly()
        return str(getattr(croqui_ro, "id", "") or ""), str(getattr(croqui_ro, "nome", "") or "")

    def _copiar_prompt_mcp(self) -> None:
        id_croqui, nome_croqui = self._obter_identificacao_croqui_ativo()
        QApplication.clipboard().setText(
            gerar_prompt_mcp_avaliacao_betas(id_croqui=id_croqui, nome_croqui=nome_croqui)
        )
        self.btn_copiar_prompt_mcp.setText("✅ Copiado para a área de transferência!")
        QTimer.singleShot(self._duracao_feedback_copia_ms, self._restaurar_botao_copiar_prompt_mcp)

    def _restaurar_botao_copiar_prompt_mcp(self) -> None:
        self.btn_copiar_prompt_mcp.setText("📋 Copiar Prompt MCP")

    def _atualizar_botoes_lote_score(self) -> None:
        limiar = int(self.spin_limiar_score.value())
        qtd_aprovar = sum(1 for s in self._scores_nao_revisados_atuais if s >= limiar)
        qtd_rejeitar = sum(1 for s in self._scores_nao_revisados_atuais if s < limiar)
        self.btn_aprovar_lote_score.setText(f"✅ Aprovar >= {limiar}% ({qtd_aprovar})")
        self.btn_aprovar_lote_score.setEnabled(qtd_aprovar > 0)
        self.btn_rejeitar_lote_score.setText(f"❌ Rejeitar < {limiar}% ({qtd_rejeitar})")
        self.btn_rejeitar_lote_score.setEnabled(qtd_rejeitar > 0)

    def _aprovar_lote_por_score(self) -> None:
        assert self.controller is not None
        limiar = int(self.spin_limiar_score.value())
        alvos = self._alvos_nao_revisados_filtrados if self.termo_busca_normalizado else None
        self.controller.aprovar_betas_nao_revisados_por_score(
            score_minimo=limiar,
            escalada_uid=self.filtro_escalada_uid,
            alvos_filtrados=alvos,
        )

    def _rejeitar_lote_por_score(self) -> None:
        assert self.controller is not None
        limiar = int(self.spin_limiar_score.value())
        alvos = self._alvos_nao_revisados_filtrados if self.termo_busca_normalizado else None
        self.controller.rejeitar_betas_nao_revisados_por_score(
            score_maximo_exclusivo=limiar,
            escalada_uid=self.filtro_escalada_uid,
            alvos_filtrados=alvos,
        )

    def _resetar_paginas(self) -> None:
        for chave in self._paginas_secao:
            self._paginas_secao[chave] = 0

    def _ao_alterar_texto_busca(self, texto: str) -> None:
        self.termo_busca_normalizado = normalizar_texto_busca(texto)
        self._resetar_paginas()
        self.atualizar_visualizacao()

    def _ao_trocar_pagina_secao(self, chave_secao: str, nova_pagina: int) -> None:
        self._paginas_secao[chave_secao] = max(0, int(nova_pagina))
        self.atualizar_visualizacao()

    def _fatiar_pagina_secao(
        self,
        chave_secao: str,
        barra: BarraPaginacaoSecao,
        itens: Sequence[Any],
    ) -> Sequence[Any]:
        pagina_efetiva = barra.atualizar_estado(
            len(itens),
            self.tamanho_pagina,
            self._paginas_secao[chave_secao],
        )
        self._paginas_secao[chave_secao] = pagina_efetiva
        inicio = pagina_efetiva * self.tamanho_pagina
        return itens[inicio : inicio + self.tamanho_pagina]

    @staticmethod
    def _corresponde_busca_midia(
        termo_norm: str,
        texto_via_setor_norm: str,
        midia: Any,
        justificativa_llm: str = "",
        snippets: Sequence[str] = (),
    ) -> bool:
        if not termo_norm:
            return True
        if termo_norm in texto_via_setor_norm:
            return True
        campos = (
            str(midia.titulo),
            str(midia.url),
            _rotulo_fonte(int(midia.fonte)),
            justificativa_llm,
            *snippets,
        )
        return any(termo_norm in normalizar_texto_busca(c) for c in campos if c)

    @staticmethod
    def _formatar_contagem_secao(filtrados: int, total: int, busca_ativa: bool) -> str:
        return f"{filtrados} de {total}" if busca_ativa else str(total)

    def _ao_alternar_expansao_rejeitados(self, expandida: bool) -> None:
        if expandida:
            self._renderizar_cards_rejeitados()
        else:
            self._limpar_layout(self.layout_rejeitados, self.cards_rejeitados)
            self.barra_paginacao_rejeitados.atualizar_estado(0, self.tamanho_pagina, 0)

    def _renderizar_cards_rejeitados(self) -> None:
        if self.controller is None:
            return
        ctrl = self.controller
        fatia_rej = self._fatiar_pagina_secao(
            "rej",
            self.barra_paginacao_rejeitados,
            self._itens_rejeitados_atuais,
        )
        especificacoes_rej: list[dict[str, Any]] = []
        for uid, idx_rej, midia_rej, info in fatia_rej:
            especificacoes_rej.append(
                {
                    "chave": (
                        "rej",
                        uid,
                        str(midia_rej.url),
                        str(midia_rej.titulo),
                        int(midia_rej.fonte),
                    ),
                    "midia": midia_rej,
                    "nome_escalada": info.nome_escalada,
                    "nome_setor": info.nome_setor,
                    "ao_restaurar": partial(ctrl.restaurar_beta_rejeitado, uid, idx_rej),
                    "carregar_assincrono": False,
                    "usar_apenas_fallback": True,
                }
            )
        orcamento_rej = [self.tamanho_fatia_cards] if self.tamanho_fatia_cards > 0 else None
        self._reconciliar_secao(
            self.layout_rejeitados,
            self.cards_rejeitados,
            especificacoes_rej,
            self.secao_rejeitados.container_conteudo,
            orcamento_novos=orcamento_rej,
        )
        self._agendar_proxima_fatia()

    @staticmethod
    def _obter_pilha_undo(controller: Any) -> Any | None:
        pilha = getattr(controller, "undo_stack", None)
        if pilha is not None and hasattr(pilha, "obter_pilha"):
            return pilha.obter_pilha()
        return pilha

    def _encerrar_janela_coleta_local(self) -> None:
        if self._janela_coleta_local is not None:
            self._janela_coleta_local.encerrar_cooperativamente()
            self._janela_coleta_local = None

    def carregar_dados(self, model: Any, controller: Any) -> None:
        """Conecta o painel ao CroquiModel e ao CroquiController ativos e renderiza as 4 seções."""
        if self.model is not None and self.model is not model:
            self._encerrar_janela_coleta_local()
            for sig_name in ("repeated_adicionado", "repeated_removido", "dado_alterado"):
                getattr(self.model, sig_name).disconnect(self._ao_mutar_modelo)

        pilha_antiga = self._obter_pilha_undo(self.controller)
        if pilha_antiga is not None and self.controller is not controller:
            pilha_antiga.indexChanged.disconnect(self._ao_alterar_indice_undo)

        mesmo_model = self.model is model
        mesmo_ctrl = self.controller is controller
        self.model = model
        self.controller = controller
        self._assinatura_combo_escaladas = None

        if self.model is not None and not mesmo_model:
            for sig_name in ("repeated_adicionado", "repeated_removido", "dado_alterado"):
                getattr(self.model, sig_name).connect(self._ao_mutar_modelo)

        pilha_nova = self._obter_pilha_undo(self.controller)
        if pilha_nova is not None and not mesmo_ctrl:
            pilha_nova.indexChanged.connect(self._ao_alterar_indice_undo)

        self.atualizar_visualizacao()

    def _ao_mutar_modelo(self, *_args: Any) -> None:
        self._atualizacao_pendente = True
        if not self._agendado_timer:
            self._agendado_timer = True
            QTimer.singleShot(0, self._processar_atualizacao_pendente)

    def _ao_alterar_indice_undo(self, *_args: Any) -> None:
        self._processar_atualizacao_pendente()

    def _processar_atualizacao_pendente(self) -> None:
        self._agendado_timer = False
        if self._encerrado or not self._atualizacao_pendente:
            return
        self._atualizacao_pendente = False
        self.atualizar_visualizacao()

    def encerrar_recursos(self, esperar_workers: bool = True) -> None:
        """Cancela timers/fatias pendentes e encerra as worker threads de carregamento de thumbnails."""
        self._encerrado = True
        self._atualizacao_pendente = False
        self._fatias_pendentes.clear()
        self._encerrar_janela_coleta_local()
        self.provedor_imagem.encerrar_workers(esperar=esperar_workers)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.encerrar_recursos(esperar_workers=True)
        super().closeEvent(event)

    def _popular_combo_escaladas(self, infos: Sequence[InfoEscaladaColeta]) -> None:
        nova_assinatura = tuple(
            (info.escalada_uid, info.nome_escalada, info.nome_setor) for info in infos
        )
        if self._assinatura_combo_escaladas == nova_assinatura:
            return
        self._assinatura_combo_escaladas = nova_assinatura

        self.combo_escalada.blockSignals(True)
        try:
            self.combo_escalada.clear()
            self.combo_escalada.addItem("Todas as Escaladas", "")
            for info in infos:
                self.combo_escalada.addItem(
                    f"{info.nome_escalada} ({info.nome_setor})",
                    info.escalada_uid,
                )
            idx = self.combo_escalada.findData(self.filtro_escalada_uid)
            self.combo_escalada.setCurrentIndex(idx if idx >= 0 else 0)
        finally:
            self.combo_escalada.blockSignals(False)

    def _ao_trocar_filtro_escalada(self) -> None:
        self.filtro_escalada_uid = str(self.combo_escalada.currentData() or "")
        self._resetar_paginas()
        self.atualizar_visualizacao()

    def selecionar_escalada_por_uid(self, escalada_uid: str) -> None:
        """Filtra e foca o painel de curadoria em uma escalada específica pelo seu UID."""
        self.filtro_escalada_uid = escalada_uid.strip()
        self._resetar_paginas()
        idx = self.combo_escalada.findData(self.filtro_escalada_uid)
        if idx >= 0:
            self.combo_escalada.setCurrentIndex(idx)
        else:
            self.atualizar_visualizacao()

    @staticmethod
    def _limpar_layout(layout: QVBoxLayout, lista_cards: list[CardBetaCuradoria]) -> None:
        for card in lista_cards:
            card.encerrar_worker()
        lista_cards.clear()
        while layout.count():
            item = layout.takeAt(layout.count() - 1)
            assert item is not None
            w = item.widget()
            assert w is not None
            w.hide()
            w.setParent(None)
            w.deleteLater()

    @property
    def hidratacao_em_andamento(self) -> bool:
        """Retorna True enquanto ainda houver fatias de cards aguardando instanciação."""
        return len(self._fatias_pendentes) > 0

    def _instanciar_card_de_spec(
        self, spec: dict[str, Any], parent_secao: QWidget
    ) -> CardBetaCuradoria:
        return CardBetaCuradoria(
            midia=spec["midia"],
            nome_escalada=spec["nome_escalada"],
            nome_setor=spec.get("nome_setor", ""),
            score_llm=spec.get("score_llm"),
            justificativa_llm=spec.get("justificativa_llm", ""),
            snippets=spec.get("snippets", ()),
            ao_aprovar=spec.get("ao_aprovar"),
            ao_rejeitar=spec.get("ao_rejeitar"),
            ao_restaurar=spec.get("ao_restaurar"),
            provedor_imagem=self.provedor_imagem,
            carregar_assincrono=spec.get("carregar_assincrono", self.carregar_assincrono),
            usar_apenas_fallback=spec.get("usar_apenas_fallback", False),
            chave_reconciliacao=spec["chave"],
            parent=parent_secao,
        )

    def _agendar_proxima_fatia(self) -> None:
        if self._fatias_pendentes and not self._timer_fatia_agendado:
            self._timer_fatia_agendado = True
            QTimer.singleShot(0, self._processar_proxima_fatia_cards)

    def _processar_proxima_fatia_cards(self) -> None:
        self._timer_fatia_agendado = False
        if self._encerrado or not self._fatias_pendentes:
            return
        limite = (
            self.tamanho_fatia_cards
            if self.tamanho_fatia_cards > 0
            else len(self._fatias_pendentes)
        )
        lote = self._fatias_pendentes[:limite]
        del self._fatias_pendentes[:limite]

        for layout, lista_cards, spec, parent_secao in lote:
            card = self._instanciar_card_de_spec(spec, parent_secao)
            lista_cards.append(card)
            layout.addWidget(card)

        self._agendar_proxima_fatia()

    def concluir_hidratacao_em_fatias(self) -> None:
        """Instancia imediatamente todas as fatias pendentes de cards."""
        while self._fatias_pendentes:
            self._processar_proxima_fatia_cards()

    def _reconciliar_secao(
        self,
        layout: QVBoxLayout,
        lista_cards: list[CardBetaCuradoria],
        especificacoes: list[dict[str, Any]],
        parent_secao: QWidget,
        orcamento_novos: list[int] | None = None,
    ) -> None:
        pool: dict[tuple[Any, ...], list[CardBetaCuradoria]] = {}
        for card_existente in lista_cards:
            pool.setdefault(card_existente.chave_reconciliacao, []).append(card_existente)

        novos_cards: list[CardBetaCuradoria] = []
        for spec in especificacoes:
            chave = spec["chave"]
            disponiveis = pool.get(chave)
            if disponiveis:
                card = disponiveis.pop(0)
                card.atualizar_acoes(
                    ao_aprovar=spec.get("ao_aprovar"),
                    ao_rejeitar=spec.get("ao_rejeitar"),
                    ao_restaurar=spec.get("ao_restaurar"),
                )
                novos_cards.append(card)
            elif orcamento_novos is None or orcamento_novos[0] > 0:
                if orcamento_novos is not None:
                    orcamento_novos[0] -= 1
                card = self._instanciar_card_de_spec(spec, parent_secao)
                novos_cards.append(card)
            else:
                self._fatias_pendentes.append((layout, lista_cards, spec, parent_secao))

        removidos_ids: set[int] = set()
        for sobras in pool.values():
            for card_removido in sobras:
                removidos_ids.add(id(card_removido))
                card_removido.encerrar_worker()
                layout.removeWidget(card_removido)
                card_removido.hide()
                card_removido.setParent(None)
                card_removido.deleteLater()

        existentes_mantidos = [c for c in lista_cards if id(c) not in removidos_ids]
        n_mantidos = len(existentes_mantidos)
        if novos_cards[:n_mantidos] == existentes_mantidos:
            for card_novo in novos_cards[n_mantidos:]:
                layout.addWidget(card_novo)
        else:
            for idx, card in enumerate(novos_cards):
                item_atual = layout.itemAt(idx)
                if item_atual is None or item_atual.widget() is not card:
                    layout.insertWidget(idx, card)

        lista_cards[:] = novos_cards

    def atualizar_visualizacao(self) -> None:
        """Reconcilia incrementalmente os cards das 4 seções refletindo o estado atual do CroquiModel sem perder o scroll."""
        self._atualizacao_pendente = False
        self._fatias_pendentes.clear()
        self.total_atualizacoes_visualizacao += 1

        vbar = self.scroll_area.verticalScrollBar()
        pos_scroll = vbar.value() if vbar is not None else 0

        foco_atual = QApplication.focusWidget()
        if foco_atual is not None and self.container_secoes.isAncestorOf(foco_atual):
            foco_atual.clearFocus()

        try:
            self._scores_nao_revisados_atuais.clear()
            self._alvos_nao_revisados_filtrados.clear()
            self._itens_rejeitados_atuais.clear()

            if self.model is None or self.controller is None:
                self.banner_mcp.setVisible(False)
                self.label_instrucoes_mcp.setText(gerar_instrucoes_banner_mcp_avaliacao())
                self._limpar_layout(self.layout_nao_scorados, self.cards_nao_scorados)
                self._limpar_layout(self.layout_nao_revisados, self.cards_nao_revisados)
                self._limpar_layout(self.layout_aprovados, self.cards_aprovados)
                self._limpar_layout(self.layout_rejeitados, self.cards_rejeitados)
                self.barra_paginacao_nao_scorados.atualizar_estado(0, self.tamanho_pagina, 0)
                self.barra_paginacao_nao_revisados.atualizar_estado(0, self.tamanho_pagina, 0)
                self.barra_paginacao_aprovados.atualizar_estado(0, self.tamanho_pagina, 0)
                self.barra_paginacao_rejeitados.atualizar_estado(0, self.tamanho_pagina, 0)
                self._atualizar_botoes_lote_score()
                self.label_status.setText("Nenhum croqui carregado.")
                return

            ctrl = self.controller
            croqui_ro = self.model.obter_croqui_readonly()
            self.label_instrucoes_mcp.setText(
                gerar_instrucoes_banner_mcp_avaliacao(
                    id_croqui=str(getattr(croqui_ro, "id", "") or ""),
                    nome_croqui=str(getattr(croqui_ro, "nome", "") or ""),
                )
            )
            infos_escaladas = extrair_escaladas_do_croqui(croqui_ro)
            self._popular_combo_escaladas(infos_escaladas)
            mapa_info: dict[str, InfoEscaladaColeta] = {
                info.escalada_uid: info for info in infos_escaladas
            }
            mapa_curadoria: dict[str, Any] = {
                cur.escalada_uid: cur for cur in croqui_ro.curadoria_betas.conteudo.escaladas
            }

            uids_alvo = (
                [self.filtro_escalada_uid]
                if self.filtro_escalada_uid and self.filtro_escalada_uid in mapa_info
                else list(mapa_info.keys())
            )
            termo_norm = self.termo_busca_normalizado
            busca_ativa = bool(termo_norm)
            texto_via_por_uid: dict[str, str] = (
                {
                    uid: normalizar_texto_busca(
                        f"{mapa_info[uid].nome_escalada} {mapa_info[uid].nome_setor}"
                    )
                    for uid in uids_alvo
                }
                if busca_ativa
                else {}
            )
            orcamento_novos = [self.tamanho_fatia_cards] if self.tamanho_fatia_cards > 0 else None

            # 1. Betas Não Scorados
            total_ns = 0
            itens_ns: list[tuple[str, int, Any, InfoEscaladaColeta, tuple[str, ...]]] = []
            for uid in uids_alvo:
                cur = mapa_curadoria.get(uid)
                if cur is None:
                    continue
                info = mapa_info[uid]
                txt_via = texto_via_por_uid.get(uid, "")
                for idx_ns, cand in enumerate(cur.betas_nao_scorados):
                    total_ns += 1
                    tupla_snippets = tuple(cand.snippets)
                    if self._corresponde_busca_midia(
                        termo_norm,
                        txt_via,
                        cand.midia,
                        snippets=tupla_snippets,
                    ):
                        itens_ns.append((uid, idx_ns, cand, info, tupla_snippets))

            self.banner_mcp.setVisible(len(itens_ns) > 0)
            fatia_ns = self._fatiar_pagina_secao("ns", self.barra_paginacao_nao_scorados, itens_ns)
            especificacoes_ns = [
                {
                    "chave": (
                        "ns",
                        uid,
                        str(cand.midia.url),
                        str(cand.midia.titulo),
                        int(cand.midia.fonte),
                        tupla_snippets,
                    ),
                    "midia": cand.midia,
                    "nome_escalada": info.nome_escalada,
                    "nome_setor": info.nome_setor,
                    "snippets": tupla_snippets,
                    "ao_aprovar": partial(
                        ctrl.aprovar_beta_curadoria, uid, "betas_nao_scorados", idx_ns
                    ),
                    "ao_rejeitar": partial(
                        ctrl.rejeitar_beta_curadoria, uid, "betas_nao_scorados", idx_ns
                    ),
                }
                for uid, idx_ns, cand, info, tupla_snippets in fatia_ns
            ]
            self._reconciliar_secao(
                self.layout_nao_scorados,
                self.cards_nao_scorados,
                especificacoes_ns,
                self.secao_nao_scorados.container_conteudo,
                orcamento_novos=orcamento_novos,
            )

            # 2. Betas Não Revisados (ordenados globalmente por score decrescente)
            total_nr = 0
            itens_nr: list[tuple[int, str, int, Any, str, tuple[str, ...]]] = []
            for uid in uids_alvo:
                cur = mapa_curadoria.get(uid)
                if cur is not None:
                    txt_via = texto_via_por_uid.get(uid, "")
                    for idx_orig, cand in enumerate(cur.betas_nao_revisados):
                        total_nr += 1
                        score = int(cand.resultado_llm.llm_confidence_score)
                        justificativa = str(cand.resultado_llm.llm_reasoning or "")
                        tupla_snippets = tuple(cand.snippets)
                        if self._corresponde_busca_midia(
                            termo_norm,
                            txt_via,
                            cand.midia,
                            justificativa_llm=justificativa,
                            snippets=tupla_snippets,
                        ):
                            itens_nr.append(
                                (score, uid, idx_orig, cand, justificativa, tupla_snippets)
                            )
            itens_nr.sort(key=lambda t: t[0], reverse=True)

            for score, uid, idx_orig, _cand, _just, _snip in itens_nr:
                self._scores_nao_revisados_atuais.append(score)
                self._alvos_nao_revisados_filtrados.add((uid, idx_orig))

            fatia_nr = self._fatiar_pagina_secao("nr", self.barra_paginacao_nao_revisados, itens_nr)
            especificacoes_nr = [
                {
                    "chave": (
                        "nr",
                        uid,
                        str(cand.midia.url),
                        str(cand.midia.titulo),
                        int(cand.midia.fonte),
                        score,
                        justificativa,
                        tupla_snippets,
                    ),
                    "midia": cand.midia,
                    "nome_escalada": mapa_info[uid].nome_escalada,
                    "nome_setor": mapa_info[uid].nome_setor,
                    "score_llm": score,
                    "justificativa_llm": justificativa,
                    "snippets": tupla_snippets,
                    "ao_aprovar": partial(
                        ctrl.aprovar_beta_curadoria, uid, "betas_nao_revisados", idx_orig
                    ),
                    "ao_rejeitar": partial(
                        ctrl.rejeitar_beta_curadoria, uid, "betas_nao_revisados", idx_orig
                    ),
                }
                for score, uid, idx_orig, cand, justificativa, tupla_snippets in fatia_nr
            ]
            self._reconciliar_secao(
                self.layout_nao_revisados,
                self.cards_nao_revisados,
                especificacoes_nr,
                self.secao_nao_revisados.container_conteudo,
                orcamento_novos=orcamento_novos,
            )

            self._atualizar_botoes_lote_score()

            # 3. Betas Aprovados (em escalada.betas)
            total_ap = 0
            itens_ap: list[tuple[str, int, Any, InfoEscaladaColeta]] = []
            for uid in uids_alvo:
                esc_obj = self.model.obter_objeto_por_uid(uid)
                assert esc_obj is not None
                info = mapa_info[uid]
                txt_via = texto_via_por_uid.get(uid, "")
                for idx_ap, midia in enumerate(esc_obj.betas):
                    total_ap += 1
                    if self._corresponde_busca_midia(termo_norm, txt_via, midia):
                        itens_ap.append((uid, idx_ap, midia, info))

            fatia_ap = self._fatiar_pagina_secao("ap", self.barra_paginacao_aprovados, itens_ap)
            especificacoes_ap = [
                {
                    "chave": (
                        "ap",
                        uid,
                        str(midia.url),
                        str(midia.titulo),
                        int(midia.fonte),
                    ),
                    "midia": midia,
                    "nome_escalada": info.nome_escalada,
                    "nome_setor": info.nome_setor,
                    "ao_rejeitar": partial(ctrl.rejeitar_beta_curadoria, uid, "betas", idx_ap),
                }
                for uid, idx_ap, midia, info in fatia_ap
            ]
            self._reconciliar_secao(
                self.layout_aprovados,
                self.cards_aprovados,
                especificacoes_ap,
                self.secao_aprovados.container_conteudo,
                orcamento_novos=orcamento_novos,
            )

            # 4. Betas Rejeitados (instanciados apenas se a seção estiver expandida)
            total_rejeitados = 0
            for uid in uids_alvo:
                cur = mapa_curadoria.get(uid)
                if cur is None:
                    continue
                info = mapa_info[uid]
                txt_via = texto_via_por_uid.get(uid, "")
                for idx_rej, midia_rej in enumerate(cur.betas_rejeitados):
                    total_rejeitados += 1
                    if self._corresponde_busca_midia(termo_norm, txt_via, midia_rej):
                        self._itens_rejeitados_atuais.append((uid, idx_rej, midia_rej, info))

            if self.secao_rejeitados.esta_expandida():
                self._renderizar_cards_rejeitados()

            cnt_ns = self._formatar_contagem_secao(len(itens_ns), total_ns, busca_ativa)
            cnt_nr = self._formatar_contagem_secao(len(itens_nr), total_nr, busca_ativa)
            cnt_ap = self._formatar_contagem_secao(len(itens_ap), total_ap, busca_ativa)
            cnt_rej = self._formatar_contagem_secao(
                len(self._itens_rejeitados_atuais), total_rejeitados, busca_ativa
            )
            self.secao_nao_scorados.setTitle(
                f"1. Betas Não Scorados - Aguardando Avaliação LLM ({cnt_ns})"
            )
            self.secao_nao_revisados.setTitle(
                f"2. Betas Não Revisados - Avaliados pelo LLM ({cnt_nr})"
            )
            self.secao_aprovados.setTitle(f"3. Betas Aprovados - Publicados na Escalada ({cnt_ap})")
            self.secao_rejeitados.setTitle(
                f"4. Betas Rejeitados - Ignorados em Futuras Coletas ({cnt_rej})"
            )

            self.label_status.setText(
                f"{len(itens_ap)} aprovado(s) • "
                f"{len(itens_nr)} não revisado(s) • "
                f"{len(itens_ns)} não scorado(s) • "
                f"{len(self._itens_rejeitados_atuais)} rejeitado(s)"
            )
            self._agendar_proxima_fatia()
        finally:
            assert vbar is not None
            vbar.setValue(pos_scroll)

    def abrir_wizard_coleta(self) -> DialogoColetarBetas | None:
        """Abre ou foca a janela independente não-modal de coleta de betas do croqui."""
        if self.model is None or self.controller is None:
            return None

        gerenciador_bg = getattr(self.window(), "gerenciador_tarefas_bg", None)
        if isinstance(gerenciador_bg, GerenciadorTarefasBackground):
            janela, _nova = gerenciador_bg.abrir_ou_focar_tarefa(
                chave=CHAVE_TAREFA_COLETA_BETAS,
                fabrica_janela=lambda: DialogoColetarBetas(
                    model=self.model,
                    controller=self.controller,
                    gerenciador_bg=gerenciador_bg,
                    chave_tarefa=CHAVE_TAREFA_COLETA_BETAS,
                ),
                texto_pilula_inicial="🗂️ Coletar Betas (seleção)",
                estado_inicial="selecao",
            )
            assert isinstance(janela, DialogoColetarBetas)
            return janela

        if self._janela_coleta_local is not None and self._janela_coleta_local.isVisible():
            ativar_janela_existente(self._janela_coleta_local)
            return self._janela_coleta_local

        dialogo = DialogoColetarBetas(model=self.model, controller=self.controller)
        self._janela_coleta_local = dialogo
        dialogo.show()
        ativar_janela_existente(dialogo)
        return dialogo
