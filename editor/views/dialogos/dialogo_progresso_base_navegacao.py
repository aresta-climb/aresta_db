# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Diálogo modal de progresso detalhado para download assíncrono da base cartográfica
OpenStreetMap (Overpass) e do modelo digital de elevação AWS Terrarium (`z=14`).
"""

from __future__ import annotations

import datetime
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from aresta_api.proto.generated import croqui_pb2
from editor.core.telemetria import reportar_erro
from geoespacial.cliente_overpass import ClienteOverpass
from geoespacial.cliente_terrarium import ClienteTerrarium, GradeElevacaoTerrarium
from geoespacial.extrator_contexto_osm import (
    calcular_envelope_e7,
    sincronizar_contexto_osm,
)
from geoespacial.extrator_curvas_nivel import extrair_curvas_nivel
from geoespacial.transporte_http_streaming import ErroOperacaoGeoespacialCancelada

_PREFIXOS_STREAMING_IN_PLACE = ("Recebendo ", "Baixando relevo ")


@dataclass(frozen=True)
class ResultadoSincronizacaoBaseModal:
    """Pacote imutável produzido pelo download assíncrono da base OSM + Terrarium."""

    base_vetorial: croqui_pb2.BaseContextoVetorial
    grade_terrarium: GradeElevacaoTerrarium


class _EmissorSinaisSincronizacao(QObject):
    progresso = Signal(str, int)
    sucesso = Signal(object)
    cancelado = Signal()
    erro = Signal(str)


class DialogoProgressoBaseNavegacao(QDialog):
    """
    Exibe o progresso em etapas cronometradas do download da base OSM + curvas de nível
    Terrarium, mantendo a interface responsiva e permitindo cancelamento cooperativo.
    """

    def __init__(
        self,
        *,
        pontos_referencia_e7: Sequence[tuple[int, int]],
        cliente_overpass: ClienteOverpass,
        cliente_terrarium: ClienteTerrarium,
        margem_metros: float = 1800.0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Baixando Base OSM + Relevo (AWS Terrarium)")
        self.setModal(True)
        self.resize(580, 360)

        self._pontos_referencia_e7 = list(pontos_referencia_e7)
        self._cliente_overpass = cliente_overpass
        self._cliente_terrarium = cliente_terrarium
        self._margem_metros = float(margem_metros)

        self._inicio_execucao = time.perf_counter()
        self._evento_cancelar = threading.Event()
        self._thread_worker: threading.Thread | None = None
        self._emissor = _EmissorSinaisSincronizacao(self)
        self._ultima_linha_streaming = False
        self._finalizado = False

        self.resultado: ResultadoSincronizacaoBaseModal | None = None
        self.erro_ocorrido: str = ""
        self.foi_cancelado: bool = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        self.rotulo_etapa = QLabel("Preparando download de feições OSM e relevo Terrarium...")
        self.rotulo_etapa.setWordWrap(True)
        self.rotulo_etapa.setStyleSheet("font-weight: bold;")
        layout.addWidget(self.rotulo_etapa)

        self.barra_progresso = QProgressBar()
        self.barra_progresso.setRange(0, 100)
        self.barra_progresso.setValue(0)
        layout.addWidget(self.barra_progresso)

        self.lista_etapas = QPlainTextEdit()
        self.lista_etapas.setReadOnly(True)
        self.lista_etapas.setPlaceholderText("Histórico detalhado da sincronização...")
        layout.addWidget(self.lista_etapas, stretch=1)

        rodape = QHBoxLayout()
        rodape.addStretch()
        self.btn_cancelar = QPushButton("Cancelar")
        self.btn_cancelar.clicked.connect(self._ao_clicar_cancelar)
        rodape.addWidget(self.btn_cancelar)

        self.btn_concluir = QPushButton("Concluir")
        self.btn_concluir.setEnabled(False)
        self.btn_concluir.setDefault(True)
        self.btn_concluir.clicked.connect(self.accept)
        rodape.addWidget(self.btn_concluir)
        layout.addLayout(rodape)

        self._emissor.progresso.connect(
            self._registrar_progresso, Qt.ConnectionType.QueuedConnection
        )
        self._emissor.sucesso.connect(self._ao_concluir_sucesso, Qt.ConnectionType.QueuedConnection)
        self._emissor.cancelado.connect(
            self._ao_concluir_cancelado, Qt.ConnectionType.QueuedConnection
        )
        self._emissor.erro.connect(self._ao_concluir_erro, Qt.ConnectionType.QueuedConnection)

    def _iniciar_worker(self) -> None:
        self._inicio_execucao = time.perf_counter()
        self._thread_worker = threading.Thread(
            target=self._executar_worker_thread,
            name="aresta-sync-base-navegacao",
            daemon=True,
        )
        self._thread_worker.start()

    def _executar_worker_thread(self) -> None:
        try:
            verif = self._evento_cancelar.is_set
            emitir = self._emissor.progresso.emit
            emitir("Calculando envelope geográfico do Croqui...", 3)
            envelope = calcular_envelope_e7(
                self._pontos_referencia_e7, margem_metros=self._margem_metros
            )

            lineares, poligonos = sincronizar_contexto_osm(
                envelope,
                self._cliente_overpass,
                ao_progresso=emitir,
                verificador_cancelamento=verif,
            )

            grade = self._cliente_terrarium.baixar_grade_elevacao(
                envelope,
                ao_progresso=emitir,
                verificador_cancelamento=verif,
            )

            emitir("Gerando curvas de nível suaves (10m / 50m)...", 90)
            curvas = extrair_curvas_nivel(grade, envelope)

            base = croqui_pb2.BaseContextoVetorial(versao=1)
            base.envelope.CopyFrom(envelope)
            base.feicoes_lineares.extend(lineares)
            base.poligonos.extend(poligonos)
            base.curvas_nivel.extend(curvas)

            emitir("Base OSM + Relevo pronta!", 100)
            self._emissor.sucesso.emit(
                ResultadoSincronizacaoBaseModal(base_vetorial=base, grade_terrarium=grade)
            )
        except ErroOperacaoGeoespacialCancelada:
            self._emissor.cancelado.emit()
        except Exception as exc:
            reportar_erro(exc, etapa="editor.navegacao.baixar_base")
            self._emissor.erro.emit(str(exc))

    @Slot(str, int)
    def _registrar_progresso(self, mensagem: str, percentual: int) -> None:
        self.rotulo_etapa.setText(mensagem)
        pct = max(0, min(100, int(percentual)))
        self.barra_progresso.setValue(pct)

        decorrido = time.perf_counter() - self._inicio_execucao
        relogio = datetime.datetime.now().strftime("%H:%M:%S")
        linha = f"[{relogio} +{decorrido:5.1f}s] [{pct:3d}%] {mensagem}"

        eh_streaming = mensagem.startswith(_PREFIXOS_STREAMING_IN_PLACE)
        if eh_streaming and self._ultima_linha_streaming:
            cursor = self.lista_etapas.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.movePosition(
                QTextCursor.MoveOperation.StartOfBlock,
                QTextCursor.MoveMode.KeepAnchor,
            )
            cursor.removeSelectedText()
            cursor.insertText(linha)
        else:
            self.lista_etapas.appendPlainText(linha)
        self._ultima_linha_streaming = eh_streaming

    @Slot(object)
    def _ao_concluir_sucesso(self, resultado: object) -> None:
        self._finalizado = True
        if isinstance(resultado, ResultadoSincronizacaoBaseModal):
            self.resultado = resultado
        self.barra_progresso.setValue(100)
        self.rotulo_etapa.setText("Base OSM e curvas de nível baixadas com sucesso!")
        self.rotulo_etapa.setStyleSheet("font-weight: bold; color: #15803d;")
        self.btn_cancelar.setEnabled(False)
        self.btn_concluir.setEnabled(True)
        self.btn_concluir.setFocus()

    @Slot()
    def _ao_concluir_cancelado(self) -> None:
        self._finalizado = True
        self.foi_cancelado = True
        self.reject()

    @Slot(str)
    def _ao_concluir_erro(self, mensagem_erro: str) -> None:
        self._finalizado = True
        self.erro_ocorrido = mensagem_erro
        self.rotulo_etapa.setText(f"Falha ao baixar base: {mensagem_erro}")
        self.rotulo_etapa.setStyleSheet("font-weight: bold; color: #b91c1c;")
        self.lista_etapas.appendPlainText(f"[ERRO] {mensagem_erro}")
        self.btn_cancelar.setText("Fechar")
        self.btn_cancelar.setEnabled(True)

    def _ao_clicar_cancelar(self) -> None:
        if self._finalizado:
            self.reject()
            return
        self.foi_cancelado = True
        self._evento_cancelar.set()
        self.rotulo_etapa.setText("Cancelando download...")
        self.btn_cancelar.setEnabled(False)

    def executar_em_background(self) -> int:
        """Inicia o download assíncrono em background e executa o loop modal do diálogo."""
        QTimer.singleShot(0, self._iniciar_worker)
        res = int(self.exec())
        self._evento_cancelar.set()
        if self._thread_worker is not None:
            self._thread_worker.join(timeout=2.0)
        return res
