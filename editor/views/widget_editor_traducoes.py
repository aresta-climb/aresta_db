# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Editor visual de traduções de croquis (`page:traducoes`, PEA-0023).

Opera estritamente sobre o buffer em memória do `CroquiModel` (zero I/O de disco na UI thread),
despachando edições via `ComandoSalvarTraducao` (`origem='humano'`) no `GerenciadorHistorico`,
com preview Markdown único sob demanda (`AutoScalingTextBrowser`) e validação fail-fast.
"""

from __future__ import annotations

from typing import Any

import shiboken6
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from editor.commands.comandos_traducao import ComandoSalvarTraducao
from editor.core.traducoes_croqui import (
    ErroValidacaoTraducao,
    ItemDiagnosticoTraducao,
    diagnosticar_traducoes_croqui,
    normalizar_tag_bcp47,
    rotulo_idioma,
    validar_integridade_markdown,
)
from editor.models.croqui_model import CroquiModel
from editor.views.protobuf_widget_factory import ComboBoxSemScroll
from editor.views.widget_editor_dados import AutoScalingTextBrowser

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


class WidgetEditorTraducoes(QWidget):
    """Interface visual lado a lado para revisão e edição manual das traduções de um croqui."""

    def __init__(
        self,
        model: CroquiModel | None = None,
        historico: Any | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._model: CroquiModel | None = None
        self._historico: Any | None = None
        self._itens_atuais: list[ItemDiagnosticoTraducao] = []
        self._chave_selecionada: tuple[str, str] | None = None
        self._atualizando_ui: bool = False
        self._atualizacao_pendente: bool = False

        self._construir_interface()
        if model is not None:
            self.carregar_dados(model, historico)

    def _construir_interface(self) -> None:
        layout_raiz = QVBoxLayout(self)
        layout_raiz.setContentsMargins(16, 12, 16, 12)
        layout_raiz.setSpacing(10)

        # Barra superior: seletor de idioma-alvo, filtro de status e resumo
        barra = QHBoxLayout()
        barra.setSpacing(10)

        barra.addWidget(QLabel("Idioma-alvo:", self))
        self.combo_idioma = ComboBoxSemScroll(self)
        self.combo_idioma.setMinimumWidth(180)
        self.combo_idioma.currentIndexChanged.connect(self._ao_alterar_filtros)
        barra.addWidget(self.combo_idioma)

        barra.addWidget(QLabel("Filtro:", self))
        self.combo_filtro = ComboBoxSemScroll(self)
        for rotulo, codigo in _FILTROS_TRADUCAO:
            self.combo_filtro.addItem(rotulo, codigo)
        self.combo_filtro.currentIndexChanged.connect(self._ao_alterar_filtros)
        barra.addWidget(self.combo_filtro)

        self.label_resumo_idioma = QLabel(self)
        self.label_resumo_idioma.setStyleSheet("color: #495057; font-weight: 600;")
        barra.addWidget(self.label_resumo_idioma, stretch=1)
        layout_raiz.addLayout(barra)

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
        col_trad.addWidget(QLabel("Tradução", painel_direito))
        self.editor_traducao = QPlainTextEdit(painel_direito)
        self.editor_traducao.textChanged.connect(self._atualizar_preview_markdown)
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
        self.btn_limpar.clicked.connect(self._ao_limpar_traducao)
        rodape.addWidget(self.btn_limpar)

        self.btn_salvar = QPushButton("Salvar tradução", painel_direito)
        self.btn_salvar.setStyleSheet(
            "QPushButton { background-color: #2b579a; color: #ffffff; border-radius: 4px; "
            "padding: 6px 16px; font-weight: 600; }"
        )
        self.btn_salvar.clicked.connect(self._ao_salvar_traducao)
        rodape.addWidget(self.btn_salvar)
        layout_dir.addLayout(rodape)

        splitter.addWidget(painel_direito)
        splitter.setSizes([300, 700])

    def desconectar_sinais(self) -> None:
        """Desconecta sinais do `CroquiModel` atual com segurança."""
        if self._model is not None and shiboken6.isValid(self._model):
            self._model.traducoes_alteradas.disconnect(self._ao_mutar_modelo)
            self._model.dado_alterado.disconnect(self._ao_mutar_modelo)
            self._model.repeated_adicionado.disconnect(self._ao_mutar_modelo)
            self._model.repeated_removido.disconnect(self._ao_mutar_modelo)
            self._model.repeated_item_alterado.disconnect(self._ao_mutar_modelo)
            self._model.oneof_alterado.disconnect(self._ao_mutar_modelo)
        self._model = None
        self._historico = None

    def carregar_dados(self, model: CroquiModel, historico: Any | None = None) -> None:
        """Vincula o editor a um `CroquiModel` e `GerenciadorHistorico` e recarrega a lista."""
        self.desconectar_sinais()
        self._model = model
        self._historico = historico
        self.preview_markdown.model = model

        model.traducoes_alteradas.connect(self._ao_mutar_modelo)
        model.dado_alterado.connect(self._ao_mutar_modelo)
        model.repeated_adicionado.connect(self._ao_mutar_modelo)
        model.repeated_removido.connect(self._ao_mutar_modelo)
        model.repeated_item_alterado.connect(self._ao_mutar_modelo)
        model.oneof_alterado.connect(self._ao_mutar_modelo)

        self.atualizar_vista()

    def aplicar_contexto(self, uri: str) -> None:
        """Aplica contexto `page:traducoes` ou `page:traducoes/<idioma>` selecionando o idioma."""
        partes = [p for p in str(uri or "").split("/") if p]
        if len(partes) >= 2:
            codigo = normalizar_tag_bcp47(partes[1]) or partes[1].strip()
            idx = self.combo_idioma.findData(codigo)
            if idx >= 0:
                self.combo_idioma.setCurrentIndex(idx)

    def _esta_oculto_em_janela_visivel(self) -> bool:
        janela = self.window()
        return janela is not self and janela.isVisible() and not self.isVisible()

    def _ao_mutar_modelo(self, *_args: Any) -> None:
        if self._esta_oculto_em_janela_visivel():
            self._atualizacao_pendente = True
            return
        self._atualizacao_pendente = False
        self.atualizar_vista()

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)
        if self._atualizacao_pendente:
            self._atualizacao_pendente = False
            self.atualizar_vista()

    def _ao_alterar_filtros(self) -> None:
        if not self._atualizando_ui:
            self.atualizar_vista()

    def atualizar_vista(self) -> None:
        """Recalcula diagnóstico em memória (zero I/O) e sincroniza combo de idiomas, lista e editor."""
        if self._model is None:
            return
        self._atualizando_ui = True
        try:
            relatorio = diagnosticar_traducoes_croqui(
                self._model.obter_croqui_readonly(),
                traducoes_em_memoria=self._model.obter_traducoes_em_memoria(),
            )
            idioma_anterior = str(self.combo_idioma.currentData() or "")
            codigos_atuais = tuple(
                self.combo_idioma.itemData(i) for i in range(self.combo_idioma.count())
            )
            if codigos_atuais != relatorio.idiomas_alvo:
                self.combo_idioma.clear()
                for loc in relatorio.idiomas_alvo:
                    self.combo_idioma.addItem(rotulo_idioma(loc), loc)
                idx_ant = self.combo_idioma.findData(idioma_anterior)
                self.combo_idioma.setCurrentIndex(idx_ant if idx_ant >= 0 else 0)

            idioma_ativo = str(self.combo_idioma.currentData() or relatorio.idiomas_alvo[0])
            filtro_ativo = str(self.combo_filtro.currentData() or "todos")

            self.editor_traducao.setLayoutDirection(
                Qt.LayoutDirection.RightToLeft
                if idioma_ativo.split("-")[0] == "ar"
                else Qt.LayoutDirection.LeftToRight
            )

            itens_idioma = [i for i in relatorio.itens if i.idioma == idioma_ativo]
            atualizados_loc = sum(1 for i in itens_idioma if i.status in ("ia", "humano"))
            faltando_loc = sum(1 for i in itens_idioma if i.status == "faltando")
            desat_loc = sum(1 for i in itens_idioma if i.status == "desatualizada")
            self.label_resumo_idioma.setText(
                f"{rotulo_idioma(idioma_ativo)} — {atualizados_loc}/{len(itens_idioma)} atualizados "
                f"({faltando_loc} faltando, {desat_loc} desatualizada(s))"
            )

            if filtro_ativo == "todos":
                filtrados = itens_idioma
            else:
                filtrados = [i for i in itens_idioma if i.status == filtro_ativo]

            self._itens_atuais = filtrados
            self.lista_campos.clear()
            indice_restaurar = -1
            for idx, item in enumerate(filtrados):
                icone = _ICONES_STATUS.get(item.status, "•")
                ql = QListWidgetItem(f"{icone} {item.contexto_legivel} [{item.campo}]")
                self.lista_campos.addItem(ql)
                if self._chave_selecionada == (item.uid, item.campo):
                    indice_restaurar = idx

            if filtrados:
                alvo_row = indice_restaurar if indice_restaurar >= 0 else 0
                self.lista_campos.setCurrentRow(alvo_row)
            else:
                self._limpar_painel_edicao()
        finally:
            self._atualizando_ui = False

        if self._itens_atuais:
            self._ao_selecionar_campo(self.lista_campos.currentRow())

    def _limpar_painel_edicao(self) -> None:
        self._chave_selecionada = None
        self.label_contexto.setText("Nenhum campo correspondente ao filtro atual.")
        self.label_status.setText("")
        self.editor_original.setPlainText("")
        self.editor_traducao.setPlainText("")
        self.label_titulo_preview.setVisible(False)
        self.preview_markdown.setVisible(False)
        self.label_erro_validacao.setVisible(False)
        self.btn_salvar.setEnabled(False)
        self.btn_limpar.setEnabled(False)

    def _obter_item_selecionado(self) -> ItemDiagnosticoTraducao | None:
        row = self.lista_campos.currentRow()
        if 0 <= row < len(self._itens_atuais):
            return self._itens_atuais[row]
        return None

    def _ao_selecionar_campo(self, row: int) -> None:
        if self._atualizando_ui:
            return
        if row < 0 or row >= len(self._itens_atuais):
            self._limpar_painel_edicao()
            return

        item = self._itens_atuais[row]
        self._chave_selecionada = (item.uid, item.campo)
        self.label_contexto.setText(f"{item.contexto_legivel} ({item.campo})")
        self.label_status.setText(
            f"Status: {_ICONES_STATUS.get(item.status, '')} "
            f"{_ROTULOS_STATUS.get(item.status, item.status)}"
        )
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
        self.btn_salvar.setEnabled(True)
        self.btn_limpar.setEnabled(bool(texto_editavel.strip()))
        self._atualizar_preview_markdown()

    def _atualizar_preview_markdown(self) -> None:
        item = self._obter_item_selecionado()
        if item is not None and item.eh_markdown:
            self.preview_markdown.setMarkdown(self.editor_traducao.toPlainText())

    def _despachar_comando(self, cmd: ComandoSalvarTraducao) -> None:
        if self._historico is not None:
            if hasattr(self._historico, "executar"):
                self._historico.executar(cmd)
            else:
                self._historico.push(cmd)
        else:
            cmd.redo()

    def _aplicar_traducao_selecionada(self, texto_novo: str, *, permitir_vazio: bool) -> None:
        item = self._obter_item_selecionado()
        if item is None or self._model is None:
            return

        if not permitir_vazio and not texto_novo.strip():
            self.label_erro_validacao.setText(
                "A tradução não pode ficar vazia. Use 'Limpar tradução' para remover."
            )
            self.label_erro_validacao.setVisible(True)
            return

        if texto_novo.strip():
            try:
                validar_integridade_markdown(item.texto_original, texto_novo)
            except ErroValidacaoTraducao as exc:
                self.label_erro_validacao.setText(str(exc))
                self.label_erro_validacao.setVisible(True)
                return

        self.label_erro_validacao.setVisible(False)
        cmd = ComandoSalvarTraducao(
            model=self._model,
            idioma=item.idioma,
            uid=item.uid,
            campo=item.campo,
            texto_novo=texto_novo,
            hash_origem=item.hash_origem,
            origem="humano",
        )
        self._despachar_comando(cmd)

    def _ao_salvar_traducao(self) -> None:
        self._aplicar_traducao_selecionada(self.editor_traducao.toPlainText(), permitir_vazio=False)

    def _ao_limpar_traducao(self) -> None:
        self._aplicar_traducao_selecionada("", permitir_vazio=True)
