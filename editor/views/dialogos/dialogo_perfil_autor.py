# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from __future__ import annotations

import sys
import threading
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from aresta_api.openapi.generated.python.identidade_perfil import (
    CATALOGO_CLUBES_ASSOCIACOES_BRASIL,
    LIMITE_CARACTERES_CLUBE_ASSOCIACAO,
    LIMITE_CARACTERES_NOME_PUBLICO,
    OPCAO_NAO_ASSOCIADO,
    OPCAO_OUTRO_CLUBE,
    normalizar_clube_associacao,
)
from editor.core.cliente_auth_supabase import converter_imagem_para_avatar_webp
from editor.core.telemetria import reportar_erro
from editor.views.dialogos_mensagem import exibir_aviso
from editor.views.dialogos_sistema import selecionar_arquivo_abrir

URL_POLITICA_PRIVACIDADE_EDITOR = "https://arestaclimb.com/politica-de-privacidade-editor"


class TarefaConversaoAvatarWebp(QThread):
    """Converte um arquivo local de imagem para `512x512` WebP (`q=80`) fora da thread de UI."""

    concluida = Signal(bytes)
    falhou = Signal(str)

    def __init__(self, caminho_arquivo: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._caminho_arquivo = caminho_arquivo

    def run(self) -> None:
        sys.settrace(sys.gettrace() or threading.gettrace())
        self._executar_conversao()

    def _executar_conversao(self) -> None:
        try:
            dados_brutos = self._caminho_arquivo.read_bytes()
            webp = converter_imagem_para_avatar_webp(dados_brutos)
            self.concluida.emit(webp)
        except Exception as exc:
            reportar_erro(
                exc,
                etapa="editor.perfil_autor.converter_avatar",
                arquivo_externo=True,
            )
            self.falhou.emit(str(exc))


class DialogoPerfilAutor(QDialog):
    """
    Diálogo unificado de Completar Perfil (1º login) e Editar Perfil no Aresta Editor.
    Sincroniza nome público livre (sem restrição de 2 palavras), foto de perfil `512x512` WebP
    no Cloudflare R2 (ou avatar padrão Aresta) e Clube / Associação de escalada do Brasil.
    """

    def __init__(
        self,
        nome_sugerido: str = "",
        clube_atual: str | None = None,
        avatar_url_atual: str | None = None,
        modo_edicao: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        from editor.core.configuracao_canal import obter_configuracao_canal

        config_canal = obter_configuracao_canal()
        caminho_logo_janela = config_canal.obter_caminho_icone_aplicacao()
        self.setWindowIcon(QIcon(str(caminho_logo_janela)))

        self._avatar_url_atual: str | None = (
            avatar_url_atual.strip() if avatar_url_atual and avatar_url_atual.strip() else None
        )
        self._bytes_avatar_webp: bytes | None = None
        self._remover_avatar: bool = False
        self._tarefa_avatar: TarefaConversaoAvatarWebp | None = None
        self._modo_edicao = modo_edicao

        self.setWindowTitle("Editar Perfil Público" if modo_edicao else "Completar Perfil Público")
        self.setMinimumWidth(460)
        self._init_ui(nome_sugerido, clube_atual)

    def _init_ui(self, nome_sugerido: str, clube_atual: str | None) -> None:
        from editor.core.configuracao_canal import obter_configuracao_canal

        estilo_input = """
            QLineEdit, QComboBox {
                background-color: #ffffff;
                color: #212529;
                padding: 9px 10px;
                border: 1px solid #ced4da;
                border-radius: 6px;
                font-size: 13px;
            }
            QLineEdit:focus, QComboBox:focus {
                border-color: #80bdff;
                background-color: #ffffff;
            }
        """

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(24, 22, 24, 22)

        config_canal = obter_configuracao_canal()
        caminho_logo = config_canal.obter_caminho_recurso("logo_splash.png")
        if caminho_logo.exists():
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

        titulo = QLabel(
            "Editar Perfil Público Aresta"
            if self._modo_edicao
            else "Completar Perfil Público Aresta"
        )
        titulo.setStyleSheet("font-size: 16px; font-weight: bold; color: #212529;")
        layout.addWidget(titulo)

        self.label_aviso_publico = QLabel(
            "Outros usuários poderão ver este nome público nos croquis, colaborações e comentários "
            "em todo o ecossistema Aresta Climb."
        )
        self.label_aviso_publico.setWordWrap(True)
        self.label_aviso_publico.setStyleSheet(
            "color: #495057; font-size: 12.5px; line-height: 1.4;"
        )
        layout.addWidget(self.label_aviso_publico)

        # Seção Avatar 512x512 WebP ou Avatar Padrão Aresta
        linha_avatar = QHBoxLayout()
        self.label_preview_avatar = QLabel("🧗")
        self.label_preview_avatar.setFixedSize(56, 56)
        self.label_preview_avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label_preview_avatar.setStyleSheet(
            "background-color: #e9ecef; color: #212529; border-radius: 28px; font-size: 24px;"
        )
        linha_avatar.addWidget(self.label_preview_avatar)

        coluna_botoes_avatar = QVBoxLayout()
        self.label_status_avatar = QLabel(
            "Foto personalizada ativa" if self._avatar_url_atual else "Usando avatar padrão Aresta"
        )
        self.label_status_avatar.setStyleSheet("color: #495057; font-size: 12px;")
        coluna_botoes_avatar.addWidget(self.label_status_avatar)

        botoes_avatar_row = QHBoxLayout()
        self.btn_escolher_foto = QPushButton("Escolher foto...")
        self.btn_escolher_foto.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_escolher_foto.setStyleSheet(
            "QPushButton { background: #f8f9fa; color: #212529; border: 1px solid #ced4da; "
            "border-radius: 5px; padding: 5px 10px; font-size: 12px; }"
        )
        self.btn_escolher_foto.clicked.connect(self.selecionar_foto_avatar)
        botoes_avatar_row.addWidget(self.btn_escolher_foto)

        self.btn_avatar_padrao = QPushButton("Usar avatar padrão")
        self.btn_avatar_padrao.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_avatar_padrao.setStyleSheet(
            "QPushButton { background: transparent; color: #6c757d; border: none; "
            "padding: 5px 8px; font-size: 12px; text-decoration: underline; }"
        )
        self.btn_avatar_padrao.clicked.connect(self.usar_avatar_padrao)
        botoes_avatar_row.addWidget(self.btn_avatar_padrao)
        botoes_avatar_row.addStretch()

        coluna_botoes_avatar.addLayout(botoes_avatar_row)
        linha_avatar.addLayout(coluna_botoes_avatar)
        layout.addLayout(linha_avatar)

        # Nome Público Livre (1..50 caracteres, sem restrição de 2 palavras)
        label_nome = QLabel("Nome público de exibição *")
        label_nome.setStyleSheet("font-weight: bold; color: #212529; font-size: 12.5px;")
        layout.addWidget(label_nome)

        self.edit_nome = QLineEdit()
        self.edit_nome.setMaxLength(LIMITE_CARACTERES_NOME_PUBLICO)
        self.edit_nome.setPlaceholderText("Ex: Tonico ou João da Silva")
        self.edit_nome.setText(nome_sugerido)
        self.edit_nome.setStyleSheet(estilo_input)
        layout.addWidget(self.edit_nome)

        # Clube / Associação Pesquisável (Opcional)
        label_clube = QLabel("Clube ou associação de escalada (opcional)")
        label_clube.setStyleSheet("font-weight: bold; color: #212529; font-size: 12.5px;")
        layout.addWidget(label_clube)

        self.edit_busca_clube = QLineEdit()
        self.edit_busca_clube.setPlaceholderText("Filtrar federação, associação ou clube...")
        self.edit_busca_clube.setStyleSheet(estilo_input)
        self.edit_busca_clube.textChanged.connect(self._filtrar_opcoes_clube)
        layout.addWidget(self.edit_busca_clube)

        self.combo_clube = QComboBox()
        self.combo_clube.setStyleSheet(estilo_input)
        layout.addWidget(self.combo_clube)

        self.edit_clube_outro = QLineEdit()
        self.edit_clube_outro.setMaxLength(LIMITE_CARACTERES_CLUBE_ASSOCIACAO)
        self.edit_clube_outro.setPlaceholderText("Informe o nome do clube ou associação")
        self.edit_clube_outro.setStyleSheet(estilo_input)
        self.edit_clube_outro.hide()
        layout.addWidget(self.edit_clube_outro)

        self._popular_combo_clube("")
        self.combo_clube.currentTextChanged.connect(self._ao_alterar_opcao_clube)

        self._aplicar_clube_inicial(clube_atual)

        # Link direto para a Política de Privacidade do Aresta Editor
        self.label_privacidade = QLabel(
            f'<a href="{URL_POLITICA_PRIVACIDADE_EDITOR}" style="color: #0d6efd;">'
            "Política de Privacidade do Aresta Editor</a>"
        )
        self.label_privacidade.setOpenExternalLinks(True)
        self.label_privacidade.setStyleSheet("font-size: 12px; margin-top: 4px;")
        layout.addWidget(self.label_privacidade)

        botoes_layout = QHBoxLayout()
        botoes_layout.addStretch()

        if self._modo_edicao:
            self.btn_cancelar = QPushButton("Cancelar")
            self.btn_cancelar.clicked.connect(self.reject)
            botoes_layout.addWidget(self.btn_cancelar)

        self.btn_confirmar = QPushButton(
            "Salvar Perfil" if self._modo_edicao else "Salvar e Continuar"
        )
        self.btn_confirmar.setDefault(True)
        self.btn_confirmar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_confirmar.setStyleSheet("""
            QPushButton {
                background: #28a745;
                color: white;
                font-weight: bold;
                padding: 10px 18px;
                border: none;
                border-radius: 6px;
                font-size: 14px;
            }
            QPushButton:hover { background: #218838; }
        """)
        self.btn_confirmar.clicked.connect(self.confirmar_e_fechar)
        botoes_layout.addWidget(self.btn_confirmar)

        layout.addLayout(botoes_layout)

    def _popular_combo_clube(self, filtro: str) -> None:
        selecionado_anterior = self.combo_clube.currentText()
        termo = filtro.strip().lower()
        clubes_filtrados = [
            clube
            for clube in CATALOGO_CLUBES_ASSOCIACOES_BRASIL
            if not termo or termo in clube.lower()
        ]
        opcoes = [OPCAO_NAO_ASSOCIADO, *clubes_filtrados, OPCAO_OUTRO_CLUBE]

        self.combo_clube.blockSignals(True)
        self.combo_clube.clear()
        self.combo_clube.addItems(opcoes)
        if selecionado_anterior in opcoes:
            self.combo_clube.setCurrentText(selecionado_anterior)
        elif termo and clubes_filtrados:
            self.combo_clube.setCurrentText(clubes_filtrados[0])
        else:
            self.combo_clube.setCurrentText(OPCAO_NAO_ASSOCIADO)
        self.combo_clube.blockSignals(False)
        self._ao_alterar_opcao_clube(self.combo_clube.currentText())

    def _filtrar_opcoes_clube(self, texto: str) -> None:
        self._popular_combo_clube(texto)

    def _ao_alterar_opcao_clube(self, opcao: str) -> None:
        if opcao == OPCAO_OUTRO_CLUBE:
            self.edit_clube_outro.show()
        else:
            self.edit_clube_outro.hide()

    def _aplicar_clube_inicial(self, clube_atual: str | None) -> None:
        limpo = (clube_atual or "").strip()
        if not limpo or limpo == OPCAO_NAO_ASSOCIADO:
            self.combo_clube.setCurrentText(OPCAO_NAO_ASSOCIADO)
        elif limpo in CATALOGO_CLUBES_ASSOCIACOES_BRASIL:
            self.combo_clube.setCurrentText(limpo)
        else:
            self.combo_clube.setCurrentText(OPCAO_OUTRO_CLUBE)
            self.edit_clube_outro.setText(limpo)
            self.edit_clube_outro.show()

    def selecionar_foto_avatar(self) -> None:
        """Abre seletor de imagem e dispara conversão assíncrona `512x512` WebP em `QThread`."""
        caminho_str, _ = selecionar_arquivo_abrir(
            self,
            "Escolher Foto de Perfil",
            "",
            "Imagens (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if not caminho_str:
            return
        self.btn_escolher_foto.setEnabled(False)
        self.btn_confirmar.setEnabled(False)
        self.label_status_avatar.setText("Convertendo foto para WebP 512x512...")

        tarefa = TarefaConversaoAvatarWebp(Path(caminho_str), parent=self)
        tarefa.concluida.connect(self._ao_concluir_conversao_avatar)
        tarefa.falhou.connect(self._ao_falhar_conversao_avatar)
        self._tarefa_avatar = tarefa
        tarefa.start()

    def _ao_concluir_conversao_avatar(self, webp_bytes: bytes) -> None:
        self._bytes_avatar_webp = webp_bytes
        self._remover_avatar = False
        self.btn_escolher_foto.setEnabled(True)
        self.btn_confirmar.setEnabled(True)
        self.label_status_avatar.setText(f"Foto WebP pronta ({len(webp_bytes) // 1024 or 1} KB)")

        imagem_qt = QImage.fromData(webp_bytes)
        if not imagem_qt.isNull():
            pix = QPixmap.fromImage(imagem_qt).scaled(
                56,
                56,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.label_preview_avatar.setText("")
            self.label_preview_avatar.setPixmap(pix)

    def _ao_falhar_conversao_avatar(self, mensagem_erro: str) -> None:
        self.btn_escolher_foto.setEnabled(True)
        self.btn_confirmar.setEnabled(True)
        self.label_status_avatar.setText("Falha ao processar imagem")
        exibir_aviso(
            self,
            "Imagem Inválida",
            mensagem_erro,
            etapa="editor.perfil_autor.imagem_invalida",
            categoria_externa="arquivo_externo",
        )

    def usar_avatar_padrao(self) -> None:
        """Remove foto personalizada e reverte para o avatar padrão do Aresta."""
        self._bytes_avatar_webp = None
        self._remover_avatar = True
        self._avatar_url_atual = None
        self.label_preview_avatar.setPixmap(QPixmap())
        self.label_preview_avatar.setText("🧗")
        self.label_status_avatar.setText("Usando avatar padrão Aresta")

    def confirmar_e_fechar(self) -> None:
        nome = self.obter_nome_publico()
        if not nome:
            exibir_aviso(
                self,
                "Nome Obrigatório",
                "Por favor, informe seu nome público de exibição (até 50 caracteres).",
                etapa="editor.perfil_autor.validacao",
            )
            return

        if (
            self.combo_clube.currentText() == OPCAO_OUTRO_CLUBE
            and not self.edit_clube_outro.text().strip()
        ):
            exibir_aviso(
                self,
                "Clube / Associação",
                "Informe o nome do clube ou selecione 'Não sou associado'.",
                etapa="editor.perfil_autor.validacao",
            )
            return

        self.accept()

    def obter_nome_publico(self) -> str:
        return self.edit_nome.text().strip()

    def obter_nome_completo(self) -> str:
        """Alias compatível com fluxos existentes do editor retornando o nome público unificado."""
        return self.obter_nome_publico()

    def obter_clube_associacao(self) -> str | None:
        opcao = self.combo_clube.currentText()
        if opcao == OPCAO_NAO_ASSOCIADO:
            return None
        if opcao == OPCAO_OUTRO_CLUBE:
            return normalizar_clube_associacao(self.edit_clube_outro.text())
        return normalizar_clube_associacao(opcao)

    def obter_bytes_avatar_webp(self) -> bytes | None:
        return self._bytes_avatar_webp

    def deseja_remover_avatar(self) -> bool:
        return self._remover_avatar
