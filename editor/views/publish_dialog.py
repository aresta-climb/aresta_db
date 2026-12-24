# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


class PublishDialog(QDialog):
    """
    Diálogo para coletar informações para a submissão da sugestão de Pull Request.
    Permite ao usuário definir o título, descrição, visualizar resumo das alterações e,
    sob demanda, gerar sugestões com IA via sessão ACP descartável em segundo plano.
    """

    def __init__(
        self,
        titulo_padrao: str = "",
        resumo_arquivos: Sequence[str] | None = None,
        parent: QWidget | None = None,
        fabrica_gerador_ia: Callable[[], Any] | None = None,
        habilitar_ia: bool = False,
    ) -> None:
        super().__init__(parent)
        self._fabrica_gerador_ia: Callable[[], Any] | None = (
            fabrica_gerador_ia if habilitar_ia else None
        )
        self._habilitar_ia: bool = bool(habilitar_ia)
        self._worker_ia: Any | None = None
        self.setWindowTitle("Enviar Proposta de Mudança")
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        if resumo_arquivos:
            qtd = len(resumo_arquivos)
            label_resumo = QLabel(
                f"📦 <b>Alterações incluídas nesta proposta de mudança ({qtd} {'arquivo' if qtd == 1 else 'arquivos'}):</b>"
            )
            layout.addWidget(label_resumo)

            texto_arquivos = QTextBrowser()
            texto_arquivos.setReadOnly(True)
            texto_arquivos.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            texto_arquivos.setMaximumHeight(80)
            texto_arquivos.setPlainText("\n".join(f"• {arq}" for arq in resumo_arquivos))
            texto_arquivos.setStyleSheet("""
                QTextBrowser {
                    background: #f8f9fa;
                    border: 1px solid #dee2e6;
                    border-radius: 6px;
                    padding: 6px 8px;
                    font-family: Consolas, 'Courier New', monospace;
                    font-size: 11px;
                    line-height: 120%;
                    color: #212529;
                }
            """)
            layout.addWidget(texto_arquivos)

        linha_ia = QHBoxLayout()
        self.btn_gerar_ia = QPushButton("✨ Gerar com IA")
        self.btn_gerar_ia.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_gerar_ia.setStyleSheet(
            "QPushButton { background: #eef3f9; color: #2b579a; border: 1px solid #bfdbfe; "
            "border-radius: 4px; padding: 4px 10px; font-weight: bold; }"
            "QPushButton:hover { background: #dbeafe; }"
        )
        self.btn_gerar_ia.clicked.connect(self._ao_clicar_gerar_com_ia)
        self.btn_gerar_ia.setVisible(self._habilitar_ia)
        self.label_status_ia = QLabel("")
        self.label_status_ia.setWordWrap(True)
        self.label_status_ia.setStyleSheet("color: #475569; font-size: 11px;")
        self.label_status_ia.hide()
        linha_ia.addWidget(self.btn_gerar_ia)
        linha_ia.addWidget(self.label_status_ia, stretch=1)
        layout.addLayout(linha_ia)

        form = QFormLayout()
        self.edit_titulo = QLineEdit(f"Croqui: {titulo_padrao}")
        self.edit_descricao = QTextEdit()
        self.edit_descricao.setPlaceholderText("Descreva as alterações feitas...")
        self.edit_descricao.setMinimumHeight(80)

        form.addRow("Título:", self.edit_titulo)
        form.addRow("Descrição:", self.edit_descricao)
        layout.addLayout(form)

        texto_dco = QLabel(
            "Ao enviar, você certifica que tem o direito de compartilhar este conteúdo<br>e concorda com o <a href='https://github.com/aresta-climb/aresta_db/blob/main/CONTRIBUINDO.md'>Developer Certificate of Origin (DCO)</a>."
        )
        texto_dco.setOpenExternalLinks(True)
        texto_dco.setStyleSheet("color: #777; font-size: 11px;")
        layout.addWidget(texto_dco)

        botoes = QHBoxLayout()
        self.btn_cancelar = QPushButton("Cancelar")
        self.btn_cancelar.clicked.connect(self.reject)
        self.btn_publicar = QPushButton("Enviar Proposta de Mudança")
        self.btn_publicar.setDefault(True)
        self.btn_publicar.clicked.connect(self.accept)

        botoes.addStretch()
        botoes.addWidget(self.btn_cancelar)
        botoes.addWidget(self.btn_publicar)
        layout.addLayout(botoes)

    def _ao_clicar_gerar_com_ia(self) -> None:
        if self._fabrica_gerador_ia is None:
            self.label_status_ia.setStyleSheet("color: #b45309; font-size: 11px;")
            self.label_status_ia.setText(
                "Nenhum agente de IA está conectado. Conecte um agente no painel lateral ou preencha manualmente."
            )
            self.label_status_ia.show()
            return

        self._encerrar_worker_ia()
        self.btn_gerar_ia.setEnabled(False)
        self.btn_gerar_ia.setText("⏳ Gerando com IA...")
        self.label_status_ia.setStyleSheet("color: #475569; font-size: 11px;")
        self.label_status_ia.setText("Analisando alterações em segundo plano...")
        self.label_status_ia.show()

        worker = self._fabrica_gerador_ia()
        self._worker_ia = worker
        worker.concluido.connect(self._ao_sugestao_ia_concluida)
        worker.erro.connect(self._ao_sugestao_ia_erro)
        worker.iniciar()

    def _desconectar_worker_atual(self) -> Any | None:
        worker = self._worker_ia
        self._worker_ia = None
        if worker is not None:
            worker.concluido.disconnect(self._ao_sugestao_ia_concluida)
            worker.erro.disconnect(self._ao_sugestao_ia_erro)
        return worker

    def _encerrar_worker_ia(self) -> None:
        worker = self._desconectar_worker_atual()
        if worker is not None:
            worker.cancelar()

    @Slot(str, str)
    def _ao_sugestao_ia_concluida(self, titulo: str, descricao: str) -> None:
        self._desconectar_worker_atual()
        self.edit_titulo.setText(titulo)
        self.edit_descricao.setPlainText(descricao)
        self.btn_gerar_ia.setText("✨ Gerar com IA")
        self.btn_gerar_ia.setEnabled(True)
        self.label_status_ia.setStyleSheet("color: #15803d; font-size: 11px;")
        self.label_status_ia.setText("Sugestão gerada — revise antes de enviar.")
        self.label_status_ia.show()

    @Slot(str)
    def _ao_sugestao_ia_erro(self, mensagem: str) -> None:
        self._desconectar_worker_atual()
        self.btn_gerar_ia.setText("✨ Gerar com IA")
        self.btn_gerar_ia.setEnabled(True)
        self.label_status_ia.setStyleSheet("color: #b91c1c; font-size: 11px;")
        self.label_status_ia.setText(mensagem)
        self.label_status_ia.show()

    def reject(self) -> None:
        self._encerrar_worker_ia()
        super().reject()

    def accept(self) -> None:
        self._encerrar_worker_ia()
        super().accept()

    def closeEvent(self, event: QCloseEvent) -> None:
        self._encerrar_worker_ia()
        super().closeEvent(event)

    def obter_dados(self) -> dict[str, str]:
        """
        Retorna os dados inseridos pelo usuário.

        Returns:
            dict: Dicionário contendo as chaves 'titulo' e 'descricao'.
        """
        return {"titulo": self.edit_titulo.text(), "descricao": self.edit_descricao.toPlainText()}
