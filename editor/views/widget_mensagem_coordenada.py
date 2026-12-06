# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Componente visual especializado para a mensagem Coordenada (MensagemFormatoUi.COORDENADA).
Exibe na primeira linha os botões de ação ('Colar', 'Abrir no Maps' e, em Pico.localizacao,
'Gerar Mapa de Pontos') unificados para a mensagem, e na segunda linha os campos de
Latitude e Longitude na mesma linha horizontal, executando a geração de malha rodoviária OSM
em janela top-level independente não-modal desacoplada do ciclo de vida do formulário.
"""

import threading
import time
import weakref
from collections.abc import Callable
from datetime import datetime
from typing import Any

import shiboken6
from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QCloseEvent, QDesktopServices, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from editor.core.coordenadas import (
    e7_para_graus,
    gerar_url_google_maps,
    graus_para_e7,
    interpretar_coordenada_individual,
    interpretar_par_coordenadas,
    obter_indicador_cardinal_latitude,
    obter_indicador_cardinal_longitude,
    validar_latitude,
    validar_longitude,
)
from editor.core.instancia_unica import ativar_janela_existente
from editor.plataforma import AdaptadorPlataforma
from editor.views.gerenciador_tarefas_background import (
    FaixaVinculoCroqui,
    GerenciadorTarefasBackground,
    configurar_janela_independente_top_level,
    formatar_titulo_janela_background,
    reforcar_icone_nativo_janela,
)
from editor.views.widget_campo_coordenada_e7 import DialogoConfirmarCoordenadas

_WORKERS_MALHA_EM_VOO: set["WorkerGeracaoMalhaEstrada"] = set()


class WorkerGeracaoMalhaEstrada(QObject):
    """
    Worker em background (thread daemon com sinais Qt) para consulta Overpass e cálculo da
    malha rodoviária OSM, desacoplado de `QThread` C++ para encerramento limpo ao cancelar.
    """

    progresso_alterado = Signal(str, int)
    concluido_com_sucesso = Signal(object)
    falhou = Signal(str)
    cancelado = Signal()

    def __init__(
        self,
        latitude_e7: int,
        longitude_e7: int,
        cliente: Any,
        parent: QWidget | None = None,
    ) -> None:
        _ = parent
        super().__init__(None)
        self.latitude_e7 = latitude_e7
        self.longitude_e7 = longitude_e7
        self.cliente = cliente
        self._cancelamento_solicitado = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Inicia a extração da malha rodoviária em thread daemon retendo o worker até o término."""
        _WORKERS_MALHA_EM_VOO.add(self)
        self._thread = threading.Thread(
            target=self._executar_em_thread,
            name="aresta-malha-estrada",
            daemon=True,
        )
        self._thread.start()

    def _executar_em_thread(self) -> None:
        try:
            self.run()
        finally:
            _WORKERS_MALHA_EM_VOO.discard(self)

    def isRunning(self) -> bool:
        """Retorna True enquanto a thread daemon da malha rodoviária estiver em execução."""
        return self._thread is not None and self._thread.is_alive()

    def wait(self, timeout_ms: int = 150) -> bool:
        """Aguarda até `timeout_ms` pelo término da thread e retorna True se finalizou."""
        assert self._thread is not None
        self._thread.join(timeout=max(0.0, timeout_ms / 1000.0))
        return not self._thread.is_alive()

    def solicitar_cancelamento(self) -> None:
        """Marca a flag de cancelamento cooperativo para interromper o processamento."""
        self._cancelamento_solicitado = True

    def foi_cancelado(self) -> bool:
        """Retorna True se o usuário solicitou o cancelamento da operação."""
        return self._cancelamento_solicitado

    def run(self) -> None:
        """Executa a extração da malha rodoviária em background emitindo sinais de progresso."""
        from scripts.gerar_malha_estrada_lib import (
            ErroMalhaEstradaCancelada,
            construir_malha_estrada_pico_proto,
        )

        try:
            malha = construir_malha_estrada_pico_proto(
                self.latitude_e7,
                self.longitude_e7,
                self.cliente,
                ao_progresso=lambda msg, pct: self.progresso_alterado.emit(msg, pct),
                verificador_cancelamento=self.foi_cancelado,
            )
            self.concluido_com_sucesso.emit(malha)
        except ErroMalhaEstradaCancelada:
            self.cancelado.emit()
        except Exception as erro:
            self.falhou.emit(str(erro))


class DialogoProgressoMalhaEstrada(QDialog):
    """
    Janela top-level independente não-modal de progresso da malha rodoviária OSM com faixa de
    vínculo ao croqui/pico, log detalhado em tempo real, gravação imediata e botão Fechar.
    """

    def __init__(
        self,
        worker: WorkerGeracaoMalhaEstrada,
        nome_croqui: str = "",
        nome_pico: str = "",
        gerenciador_bg: GerenciadorTarefasBackground | None = None,
        chave_tarefa: str = "",
        ao_gravar_malha: Callable[[Any], tuple[bool, str | None]] | None = None,
        confirmador_cancelamento: Callable[[], bool] | None = None,
        adaptador_plataforma: AdaptadorPlataforma | None = None,
        parent: QWidget | None = None,
    ) -> None:
        _ = parent
        super().__init__(None)
        self._caminho_icone = configurar_janela_independente_top_level(self)
        self._adaptador_plataforma = adaptador_plataforma
        self.worker = worker
        self._nome_croqui = nome_croqui.strip()
        self._nome_pico = nome_pico.strip()
        self._gerenciador_bg = gerenciador_bg
        self._chave_tarefa = chave_tarefa
        self._ao_gravar_malha = ao_gravar_malha
        self._confirmador_cancelamento = confirmador_cancelamento
        self._fechamento_forcado = False
        self._cancelamento_direto = False
        self._aceito_ao_fechar = False
        self.resultado_malha: Any | None = None
        self.mensagem_erro: str | None = None
        self._ultima_linha_eh_recebimento = False
        self._instante_inicio = time.monotonic()

        self.setMinimumWidth(500)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        self.faixa_vinculo = FaixaVinculoCroqui(
            nome_croqui=self._nome_croqui,
            subtitulo=self._nome_pico,
            ao_focar_editor=(
                self._gerenciador_bg.focar_janela_dona if self._gerenciador_bg is not None else None
            ),
            parent=self,
        )
        layout.addWidget(self.faixa_vinculo)

        self.rotulo_etapa = QLabel("Iniciando consulta ao OpenStreetMap...")
        self.rotulo_etapa.setWordWrap(True)

        self.barra_progresso = QProgressBar()
        self.barra_progresso.setRange(0, 100)
        self.barra_progresso.setValue(0)

        self.lista_etapas = QPlainTextEdit()
        self.lista_etapas.setReadOnly(True)
        self.lista_etapas.setMinimumHeight(110)

        linha_botoes = QHBoxLayout()
        linha_botoes.addStretch()
        self.btn_cancelar = QPushButton("Cancelar")
        self.btn_cancelar.clicked.connect(self.cancelar_geracao)
        self.btn_fechar = QPushButton("Fechar")
        self.btn_fechar.setVisible(False)
        self.btn_fechar.clicked.connect(self._ao_clicar_fechar)
        linha_botoes.addWidget(self.btn_cancelar)
        linha_botoes.addWidget(self.btn_fechar)

        layout.addWidget(self.rotulo_etapa)
        layout.addWidget(self.barra_progresso)
        layout.addWidget(self.lista_etapas)
        layout.addLayout(linha_botoes)

        self._atualizar_titulo("Gerando Mapa de Pontos Rodoviários")
        self.worker.progresso_alterado.connect(self._ao_progresso)
        self.worker.concluido_com_sucesso.connect(self._ao_concluir)
        self.worker.falhou.connect(self._ao_falhar)
        self.worker.cancelado.connect(self._ao_cancelar_worker)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        reforcar_icone_nativo_janela(
            self,
            self._caminho_icone,
            adaptador_plataforma=self._adaptador_plataforma,
        )

    def _rotulo_pilula_curto(self) -> str:
        return f"Estrada: {self._nome_pico}" if self._nome_pico else "Mapa de Pontos"

    def _atualizar_titulo(self, titulo_base: str) -> None:
        self.setWindowTitle(
            formatar_titulo_janela_background(
                titulo_base,
                nome_croqui=self._nome_croqui,
                subtitulo=self._nome_pico,
            )
        )

    def _exibir_botao_fechar(self) -> None:
        self.btn_cancelar.setVisible(False)
        self.btn_fechar.setVisible(True)
        self.btn_fechar.setDefault(True)
        self.btn_fechar.setFocus()

    def _executar_ou_agendar(self, acao: Callable[[], Any]) -> None:
        if self._gerenciador_bg is not None:
            self._gerenciador_bg.executar_ou_agendar_mutacao(acao)
            return
        acao()

    def _ao_progresso(self, mensagem: str, percentual: int) -> None:
        self.rotulo_etapa.setText(mensagem)
        self.barra_progresso.setValue(percentual)
        self._atualizar_titulo(f"Mapa de Pontos ({percentual}%)")
        if self._gerenciador_bg is not None and self._chave_tarefa:
            self._gerenciador_bg.atualizar_pilula(
                self._chave_tarefa,
                f"⏳ {self._rotulo_pilula_curto()} ({percentual}%)",
                "rodando",
            )
        decorrido = max(0.0, time.monotonic() - self._instante_inicio)
        horario = datetime.now().strftime("%H:%M:%S")
        nova_linha = f"[{horario} +{decorrido:.1f}s] [{percentual}%] {mensagem}"
        eh_recebimento = mensagem.startswith("Recebendo malha viária")
        if eh_recebimento and self._ultima_linha_eh_recebimento:
            linhas = self.lista_etapas.toPlainText().splitlines()
            linhas[-1] = nova_linha
            self.lista_etapas.setPlainText("\n".join(linhas))
            barra = self.lista_etapas.verticalScrollBar()
            barra.setValue(barra.maximum())
        else:
            self.lista_etapas.appendPlainText(nova_linha)
        self._ultima_linha_eh_recebimento = eh_recebimento

    def _ao_concluir(self, malha: Any) -> None:
        def _aplicar_conclusao() -> None:
            if self._ao_gravar_malha is not None:
                gravou, erro_validacao = self._ao_gravar_malha(malha)
                if not gravou:
                    self._registrar_erro_final(erro_validacao or "Falha ao gravar malha.")
                    return

            self.resultado_malha = malha
            qtd_nos = len(getattr(malha, "nos", []))
            self.barra_progresso.setValue(100)
            self.rotulo_etapa.setText(f"Concluído: mapa de pontos gerado ({qtd_nos} nós).")
            self._atualizar_titulo(f"Mapa de Pontos — Concluído ({qtd_nos} nós)")
            self._exibir_botao_fechar()
            if self._gerenciador_bg is not None and self._chave_tarefa:
                self._gerenciador_bg.atualizar_pilula(
                    self._chave_tarefa,
                    f"✅ {self._rotulo_pilula_curto()} ({qtd_nos} nós)",
                    "concluido",
                )
                self._gerenciador_bg.notificar(f"Mapa de pontos gerado ({qtd_nos} nós).")

        self._executar_ou_agendar(_aplicar_conclusao)

    def _ao_falhar(self, erro_msg: str) -> None:
        self._executar_ou_agendar(lambda: self._registrar_erro_final(erro_msg))

    def _registrar_erro_final(self, erro_msg: str) -> None:
        self.mensagem_erro = erro_msg
        self.rotulo_etapa.setText(f"⚠️ {erro_msg}")
        self.lista_etapas.appendPlainText(f"[ERRO] {erro_msg}")
        self._atualizar_titulo("Mapa de Pontos — Falha")
        self._exibir_botao_fechar()
        if self._gerenciador_bg is not None and self._chave_tarefa:
            self._gerenciador_bg.atualizar_pilula(
                self._chave_tarefa,
                f"⚠️ {self._rotulo_pilula_curto()} (erro)",
                "erro",
            )
            self._gerenciador_bg.notificar(f"Mapa de pontos: {erro_msg}")

    def _ao_cancelar_worker(self) -> None:
        self._cancelamento_direto = True
        self.close()

    def _ao_clicar_fechar(self) -> None:
        self._aceito_ao_fechar = True
        self.close()

    def _confirmar_cancelamento(self) -> bool:
        if self._confirmador_cancelamento is not None:
            return bool(self._confirmador_cancelamento())
        resposta = QMessageBox.question(
            self,
            "Cancelar Geração",
            "Deseja realmente interromper a geração do mapa de pontos em andamento?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return resposta == QMessageBox.StandardButton.Yes

    def _desconectar_sinais_worker(self) -> None:
        self.worker.progresso_alterado.disconnect(self._ao_progresso)
        self.worker.concluido_com_sucesso.disconnect(self._ao_concluir)
        self.worker.falhou.disconnect(self._ao_falhar)
        self.worker.cancelado.disconnect(self._ao_cancelar_worker)

    def iniciar_em_background(self) -> None:
        """Inicia o worker de extração da malha rodoviária em background sem bloquear o editor."""
        self.worker.start()

    def cancelar_geracao(self) -> None:
        """Solicita o cancelamento cooperativo ao worker e fecha a janela de progresso."""
        self._cancelamento_direto = True
        self.worker.solicitar_cancelamento()
        self.close()

    def encerrar_cooperativamente(self) -> None:
        """Cancela e aguarda o worker sem diálogo de confirmação ao encerrar a sessão do croqui."""
        self._fechamento_forcado = True
        self.worker.solicitar_cancelamento()
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        if (
            self.worker.isRunning()
            and not self._fechamento_forcado
            and not self._cancelamento_direto
            and not self._confirmar_cancelamento()
        ):
            event.ignore()
            return

        if self.worker.isRunning():
            self._desconectar_sinais_worker()
            self.worker.solicitar_cancelamento()
            self.worker.wait(150)

        if self._gerenciador_bg is not None and self._chave_tarefa:
            self._gerenciador_bg.remover_tarefa(self._chave_tarefa)

        super().closeEvent(event)
        if self._aceito_ao_fechar:
            self.setResult(QDialog.DialogCode.Accepted)
        else:
            self.setResult(QDialog.DialogCode.Rejected)


def _construir_gravador_malha_pico(
    pico_raw: Any,
    lat_inicial_e7: int,
    lon_inicial_e7: int,
    model: Any | None,
    controller: Any | None,
    ref_widget: weakref.ReferenceType["WidgetMensagemCoordenada"],
) -> Callable[[Any], tuple[bool, str | None]]:
    """
    Cria callback independente do ciclo de vida do widget que valida se o `Pico` continua vivo
    no modelo e com as mesmas coordenadas iniciais antes de persistir `malha_estrada`.
    """

    def _gravar(malha: Any) -> tuple[bool, str | None]:
        from aresta_api.proto.generated import croqui_pb2

        if model is not None:
            croqui_ro = model.obter_croqui_readonly()
            picos_atuais = [getattr(p, "_obj", p) for p in getattr(croqui_ro, "picos", [])]
            if pico_raw not in picos_atuais:
                return (
                    False,
                    "O pico alvo foi removido do croqui durante a geração. Nenhum dado foi gravado.",
                )

        coordenada_inalterada = (
            pico_raw.HasField("localizacao")
            and int(pico_raw.localizacao.latitude) == lat_inicial_e7
            and int(pico_raw.localizacao.longitude) == lon_inicial_e7
        )
        if not coordenada_inalterada:
            return (
                False,
                "A localização do pico foi alterada durante a geração. "
                "Nenhum dado foi gravado — gere novamente.",
            )

        arq_malha = croqui_pb2.ArquivoMalhaEstrada()
        arq_malha.conteudo.CopyFrom(malha)

        if controller is not None:
            controller.alterar_campo(pico_raw, "malha_estrada", arq_malha)
        else:
            pico_raw.malha_estrada.CopyFrom(arq_malha)
            widget_vivo = ref_widget()
            if widget_vivo is not None and shiboken6.isValid(widget_vivo):
                widget_vivo._atualizar_status_malha_pico()

        return True, None

    return _gravar


class WidgetMensagemCoordenada(QWidget):
    """
    Widget para edição integrada da mensagem Coordenada.
    Linha 1: Botões 'Colar', 'Abrir no Maps' (e 'Gerar Mapa de Pontos' em Pico.localizacao).
    Linha 2: 'Latitude:' [Input] [Card] | 'Longitude:' [Input] [Card].
    Linha 3 (apenas Pico.localizacao): Indicador de status / warning da malha rodoviária OSM.
    """

    sinal_coordenadas_alteradas = Signal(object, object)  # (lat_e7, lon_e7)

    def __init__(
        self,
        msg: Any,
        controller: Any | None = None,
        model: Any | None = None,
        parent: QWidget | None = None,
        msg_pai: Any | None = None,
        campo_pai: str | None = None,
        cliente_overpass: Any | None = None,
    ) -> None:
        super().__init__(parent)
        self.msg: Any = msg
        self.msg_pai: Any = msg_pai
        self.campo_pai: str | None = campo_pai
        self.controller: Any | None = controller
        self.model: Any | None = model
        self.cliente_overpass: Any | None = cliente_overpass
        self.btn_gerar_malha: QPushButton | None = None
        self.rotulo_status_malha: QLabel | None = None
        self.ultimo_dialogo_progresso: DialogoProgressoMalhaEstrada | None = None
        self._janela_malha_local: DialogoProgressoMalhaEstrada | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # Linha 1: Ações unificadas
        linha_acoes = QHBoxLayout()
        linha_acoes.setSpacing(8)

        self.btn_colar = QPushButton("Colar")
        self.btn_colar.setToolTip(
            "Colar coordenada ou par (latitude, longitude) da área de transferência"
        )
        self.btn_colar.clicked.connect(self._ao_clicar_colar)

        self.btn_maps = QPushButton("Abrir no Maps")
        self.btn_maps.setToolTip("Abrir localização no Google Maps")
        self.btn_maps.clicked.connect(self.abrir_no_google_maps)

        linha_acoes.addWidget(self.btn_colar)
        linha_acoes.addWidget(self.btn_maps)

        if self._eh_localizacao_pico():
            self.btn_gerar_malha = QPushButton("Gerar Mapa de Pontos")
            self.btn_gerar_malha.setToolTip(
                "Consultar OpenStreetMap e pré-computar o mapa de pontos de estrada para esta localização"
            )
            self.btn_gerar_malha.clicked.connect(self.gerar_malha_pontos_estrada)
            linha_acoes.addWidget(self.btn_gerar_malha)

            self.rotulo_status_malha = QLabel()
            self.rotulo_status_malha.setWordWrap(True)

        linha_acoes.addStretch()

        # Linha 2: Inputs de Latitude e Longitude na mesma linha
        linha_campos = QHBoxLayout()
        linha_campos.setSpacing(8)

        lbl_lat = QLabel("Latitude:")
        self.edit_lat = QLineEdit()
        self.edit_lat.setPlaceholderText("Opcional")
        self.edit_lat.setMaximumWidth(130)

        self.rotulo_cardinal_lat = QLabel()
        self.rotulo_cardinal_lat.setMinimumWidth(65)

        lbl_lon = QLabel("Longitude:")
        self.edit_lon = QLineEdit()
        self.edit_lon.setPlaceholderText("Opcional")
        self.edit_lon.setMaximumWidth(130)

        self.rotulo_cardinal_lon = QLabel()
        self.rotulo_cardinal_lon.setMinimumWidth(65)

        linha_campos.addWidget(lbl_lat)
        linha_campos.addWidget(self.edit_lat)
        linha_campos.addWidget(self.rotulo_cardinal_lat)
        linha_campos.addSpacing(12)
        linha_campos.addWidget(lbl_lon)
        linha_campos.addWidget(self.edit_lon)
        linha_campos.addWidget(self.rotulo_cardinal_lon)
        linha_campos.addStretch()

        layout.addLayout(linha_acoes)
        layout.addLayout(linha_campos)
        if self.rotulo_status_malha is not None:
            layout.addWidget(self.rotulo_status_malha)

        self.edit_lat.textChanged.connect(self._ao_alterar_texto_lat)
        self.edit_lat.editingFinished.connect(self._confirmar_edicao_lat)

        self.edit_lon.textChanged.connect(self._ao_alterar_texto_lon)
        self.edit_lon.editingFinished.connect(self._confirmar_edicao_lon)

        if self.model and hasattr(self.model, "dado_alterado"):
            self.model.dado_alterado.connect(self._on_model_dado_alterado)

        self._carregar_da_mensagem()

    def _eh_localizacao_pico(self) -> bool:
        return (
            self.msg_pai is not None
            and self.campo_pai == "localizacao"
            and getattr(getattr(self.msg_pai, "DESCRIPTOR", None), "name", None) == "Pico"
        )

    def _resolver_msg_atual(self) -> Any:
        if self.msg_pai is not None and self.campo_pai:
            self.msg = getattr(self.msg_pai, self.campo_pai)
        return self.msg

    def _on_model_dado_alterado(self, msg: Any, campo_nome: str) -> None:
        from editor.models.readonly_proxy import ReadOnlyProxy

        if campo_nome == "malha_estrada":
            self._atualizar_status_malha_pico()
            return

        msg_atual = self._resolver_msg_atual()
        unwrapped_msg = (
            object.__getattribute__(msg_atual, "_obj")
            if isinstance(msg_atual, ReadOnlyProxy)
            else msg_atual
        )
        unwrapped_target = (
            object.__getattribute__(msg, "_obj") if isinstance(msg, ReadOnlyProxy) else msg
        )
        if unwrapped_msg is unwrapped_target or msg_atual == msg:
            if campo_nome in ("latitude", "longitude"):
                self._carregar_da_mensagem()

    def _obter_has_field(self, msg: Any, field_name: str) -> bool:
        if hasattr(msg, "HasField"):
            return bool(msg.HasField(field_name))
        return getattr(msg, field_name, None) is not None

    def _carregar_da_mensagem(self) -> None:
        msg = self._resolver_msg_atual()
        lat = getattr(msg, "latitude", None) if self._obter_has_field(msg, "latitude") else None
        lon = getattr(msg, "longitude", None) if self._obter_has_field(msg, "longitude") else None
        self.definir_valores(lat, lon)

    def definir_valores(self, lat_e7: int | None, lon_e7: int | None) -> None:
        self.edit_lat.blockSignals(True)
        self.edit_lon.blockSignals(True)

        if lat_e7 is None:
            self.edit_lat.setText("")
            self.rotulo_cardinal_lat.setText("")
        else:
            graus_lat = e7_para_graus(lat_e7)
            self.edit_lat.setText(
                "0" if graus_lat == 0.0 else f"{graus_lat:.7f}".rstrip("0").rstrip(".")
            )
            self._atualizar_rotulo_lat(graus_lat)

        if lon_e7 is None:
            self.edit_lon.setText("")
            self.rotulo_cardinal_lon.setText("")
        else:
            graus_lon = e7_para_graus(lon_e7)
            self.edit_lon.setText(
                "0" if graus_lon == 0.0 else f"{graus_lon:.7f}".rstrip("0").rstrip(".")
            )
            self._atualizar_rotulo_lon(graus_lon)

        self.btn_maps.setEnabled(lat_e7 is not None or lon_e7 is not None)

        self.edit_lat.blockSignals(False)
        self.edit_lon.blockSignals(False)
        self._atualizar_status_malha_pico()

    def obter_latitude_e7(self) -> int | None:
        txt = self.edit_lat.text().strip().replace(",", ".")
        if not txt:
            return None
        try:
            val = float(txt)
            return graus_para_e7(val) if validar_latitude(val) else None
        except ValueError:
            return None

    def obter_longitude_e7(self) -> int | None:
        txt = self.edit_lon.text().strip().replace(",", ".")
        if not txt:
            return None
        try:
            val = float(txt)
            return graus_para_e7(val) if validar_longitude(val) else None
        except ValueError:
            return None

    def obter_latitude_graus(self) -> float | None:
        e7 = self.obter_latitude_e7()
        return e7_para_graus(e7) if e7 is not None else None

    def obter_longitude_graus(self) -> float | None:
        e7 = self.obter_longitude_e7()
        return e7_para_graus(e7) if e7 is not None else None

    def _ao_alterar_texto_lat(self, texto: str) -> None:
        txt = texto.strip().replace(",", ".")
        if not txt:
            self.rotulo_cardinal_lat.setText("")
            self._atualizar_estado_maps()
            return
        try:
            val = float(txt)
            if validar_latitude(val):
                self._atualizar_rotulo_lat(val)
                self._atualizar_estado_maps()
            else:
                self.rotulo_cardinal_lat.setText("Inválido")
                self._atualizar_estado_maps()
        except ValueError:
            self.rotulo_cardinal_lat.setText("Inválido")
            self._atualizar_estado_maps()

    def _ao_alterar_texto_lon(self, texto: str) -> None:
        txt = texto.strip().replace(",", ".")
        if not txt:
            self.rotulo_cardinal_lon.setText("")
            self._atualizar_estado_maps()
            return
        try:
            val = float(txt)
            if validar_longitude(val):
                self._atualizar_rotulo_lon(val)
                self._atualizar_estado_maps()
            else:
                self.rotulo_cardinal_lon.setText("Inválido")
                self._atualizar_estado_maps()
        except ValueError:
            self.rotulo_cardinal_lon.setText("Inválido")
            self._atualizar_estado_maps()

    def _atualizar_rotulo_lat(self, val: float) -> None:
        sigla, nome = obter_indicador_cardinal_latitude(val)
        self.rotulo_cardinal_lat.setText(nome if not sigla else f"{sigla} ({nome})")

    def _atualizar_rotulo_lon(self, val: float) -> None:
        sigla, nome = obter_indicador_cardinal_longitude(val)
        self.rotulo_cardinal_lon.setText(nome if not sigla else f"{sigla} ({nome})")

    def _atualizar_estado_maps(self) -> None:
        lat = self.obter_latitude_e7()
        lon = self.obter_longitude_e7()
        self.btn_maps.setEnabled(lat is not None or lon is not None)
        self._atualizar_status_malha_pico()

    def _atualizar_status_malha_pico(self) -> None:
        if self.btn_gerar_malha is None or self.rotulo_status_malha is None:
            return

        lat_e7 = self.obter_latitude_e7()
        lon_e7 = self.obter_longitude_e7()
        coordenadas_validas = (
            lat_e7 is not None and lon_e7 is not None and (lat_e7 != 0 or lon_e7 != 0)
        )
        self.btn_gerar_malha.setEnabled(coordenadas_validas)
        if not coordenadas_validas:
            self.rotulo_status_malha.setText("")
            self.rotulo_status_malha.setVisible(False)
            return

        from scripts.gerar_malha_estrada_lib import (
            VERSAO_ATUAL_MALHA_ESTRADA,
            malha_estrada_pico_atualizada,
            malha_estrada_pico_sincronizada,
            obter_versao_malha_estrada_pico,
        )

        if (
            malha_estrada_pico_atualizada(self.msg_pai)
            and self.msg_pai.malha_estrada.conteudo.latitude_referencia_e7 == lat_e7
            and self.msg_pai.malha_estrada.conteudo.longitude_referencia_e7 == lon_e7
        ):
            qtd_nos = len(self.msg_pai.malha_estrada.conteudo.nos)
            versao_atual = obter_versao_malha_estrada_pico(self.msg_pai)
            self.rotulo_status_malha.setText(
                f"✅ Mapa de pontos de estrada gerado ({qtd_nos} nós, v{versao_atual})."
            )
            self.rotulo_status_malha.setStyleSheet("color: #2e7d32; font-size: 11px;")
        elif (
            malha_estrada_pico_sincronizada(self.msg_pai)
            and self.msg_pai.malha_estrada.conteudo.latitude_referencia_e7 == lat_e7
            and self.msg_pai.malha_estrada.conteudo.longitude_referencia_e7 == lon_e7
        ):
            versao_antiga = obter_versao_malha_estrada_pico(self.msg_pai)
            self.rotulo_status_malha.setText(
                f"⚠️ Mapa de pontos de estrada desatualizado (v{versao_antiga} → v{VERSAO_ATUAL_MALHA_ESTRADA}) — clique em Gerar Mapa de Pontos."
            )
            self.rotulo_status_malha.setStyleSheet(
                "color: #ef6c00; font-size: 11px; font-weight: bold;"
            )
        elif any(
            int(n.distancia_metros or 0) > 0 and int(n.duracao_minutos or 0) <= 0
            for n in self.msg_pai.malha_estrada.conteudo.nos
        ):
            self.rotulo_status_malha.setText(
                "⚠️ Mapa de pontos de estrada sem tempo em minutos (clique em Gerar Mapa de Pontos)."
            )
            self.rotulo_status_malha.setStyleSheet(
                "color: #ef6c00; font-size: 11px; font-weight: bold;"
            )
        else:
            self.rotulo_status_malha.setText(
                "⚠️ Mapa de pontos de estrada não gerado para esta localização."
            )
            self.rotulo_status_malha.setStyleSheet(
                "color: #ef6c00; font-size: 11px; font-weight: bold;"
            )
        self.rotulo_status_malha.setVisible(True)

    def _obter_nomes_croqui_e_pico(self, pico_raw: Any) -> tuple[str, str]:
        nome_pico = str(getattr(pico_raw, "nome", "") or "").strip()
        nome_croqui = ""
        if self.model is not None and hasattr(self.model, "obter_croqui_readonly"):
            croqui_ro = self.model.obter_croqui_readonly()
            nome_croqui = str(getattr(croqui_ro, "nome", "") or "").strip()
        return nome_croqui, nome_pico

    def gerar_malha_pontos_estrada(self) -> DialogoProgressoMalhaEstrada | None:
        """
        Abre (ou foca) a janela independente não-modal de geração da malha rodoviária OSM em
        segundo plano e persiste automaticamente em `Pico.malha_estrada` ao concluir.
        """
        lat_e7 = self.obter_latitude_e7()
        lon_e7 = self.obter_longitude_e7()
        if not self._eh_localizacao_pico() or lat_e7 is None or lon_e7 is None:
            return None

        from scripts.gerar_malha_estrada_lib import ClienteOverpass

        pico_raw = getattr(self.msg_pai, "_obj", self.msg_pai)
        nome_croqui, nome_pico = self._obter_nomes_croqui_e_pico(pico_raw)
        uid_pico = str(getattr(pico_raw, "uid", "") or "").strip()
        chave_tarefa = f"malha_estrada:{uid_pico or id(pico_raw)}"
        gravador = _construir_gravador_malha_pico(
            pico_raw=pico_raw,
            lat_inicial_e7=lat_e7,
            lon_inicial_e7=lon_e7,
            model=self.model,
            controller=self.controller,
            ref_widget=weakref.ref(self),
        )

        gerenciador_bg = getattr(self.window(), "gerenciador_tarefas_bg", None)
        if isinstance(gerenciador_bg, GerenciadorTarefasBackground):
            rotulo_curto = f"Estrada: {nome_pico}" if nome_pico else "Mapa de Pontos"
            janela, eh_nova = gerenciador_bg.abrir_ou_focar_tarefa(
                chave=chave_tarefa,
                fabrica_janela=lambda: DialogoProgressoMalhaEstrada(
                    worker=WorkerGeracaoMalhaEstrada(
                        lat_e7,
                        lon_e7,
                        self.cliente_overpass
                        if self.cliente_overpass is not None
                        else ClienteOverpass(),
                    ),
                    nome_croqui=nome_croqui,
                    nome_pico=nome_pico,
                    gerenciador_bg=gerenciador_bg,
                    chave_tarefa=chave_tarefa,
                    ao_gravar_malha=gravador,
                ),
                texto_pilula_inicial=f"⏳ {rotulo_curto} (0%)",
                estado_inicial="rodando",
            )
            assert isinstance(janela, DialogoProgressoMalhaEstrada)
            self.ultimo_dialogo_progresso = janela
            if eh_nova:
                janela.iniciar_em_background()
            return janela

        if self._janela_malha_local is not None and self._janela_malha_local.isVisible():
            ativar_janela_existente(self._janela_malha_local)
            return self._janela_malha_local

        cliente = self.cliente_overpass if self.cliente_overpass is not None else ClienteOverpass()
        worker = WorkerGeracaoMalhaEstrada(lat_e7, lon_e7, cliente)
        dialogo = DialogoProgressoMalhaEstrada(
            worker=worker,
            nome_croqui=nome_croqui,
            nome_pico=nome_pico,
            ao_gravar_malha=gravador,
        )
        self._janela_malha_local = dialogo
        self.ultimo_dialogo_progresso = dialogo
        dialogo.show()
        ativar_janela_existente(dialogo)
        dialogo.iniciar_em_background()
        return dialogo

    def _sincronizar_malha_apos_edicao_pico(self) -> None:
        if not self._eh_localizacao_pico():
            return
        if (
            self.cliente_overpass is not None
            and self.obter_latitude_e7() is not None
            and self.obter_longitude_e7() is not None
        ):
            self.gerar_malha_pontos_estrada()
        else:
            self._atualizar_status_malha_pico()

    def _confirmar_edicao_lat(self) -> None:
        msg = self._resolver_msg_atual()
        lat_novo = self.obter_latitude_e7()
        lat_antigo = (
            getattr(msg, "latitude", None) if self._obter_has_field(msg, "latitude") else None
        )
        if lat_novo != lat_antigo:
            if self.controller:
                self.controller.alterar_primitivo(
                    msg, "latitude", lat_antigo, lat_novo, pode_mesclar=True
                )
            else:
                if lat_novo is None:
                    if hasattr(msg, "ClearField"):
                        msg.ClearField("latitude")
                else:
                    msg.latitude = lat_novo
            self.sinal_coordenadas_alteradas.emit(lat_novo, self.obter_longitude_e7())
            self._sincronizar_malha_apos_edicao_pico()

    def _confirmar_edicao_lon(self) -> None:
        msg = self._resolver_msg_atual()
        lon_novo = self.obter_longitude_e7()
        lon_antigo = (
            getattr(msg, "longitude", None) if self._obter_has_field(msg, "longitude") else None
        )
        if lon_novo != lon_antigo:
            if self.controller:
                self.controller.alterar_primitivo(
                    msg, "longitude", lon_antigo, lon_novo, pode_mesclar=True
                )
            else:
                if lon_novo is None:
                    if hasattr(msg, "ClearField"):
                        msg.ClearField("longitude")
                else:
                    msg.longitude = lon_novo
            self.sinal_coordenadas_alteradas.emit(self.obter_latitude_e7(), lon_novo)
            self._sincronizar_malha_apos_edicao_pico()

    def _ao_clicar_colar(self) -> None:
        clipboard = QApplication.clipboard()
        texto = clipboard.text() if clipboard else ""
        if texto:
            self.processar_texto_colado(texto)

    def processar_texto_colado(self, texto: str) -> bool:
        par = interpretar_par_coordenadas(texto)
        if par:
            lat, lon = par
            dialogo = DialogoConfirmarCoordenadas(lat, lon, parent=self)
            if dialogo.exec() == QDialog.DialogCode.Accepted:
                msg = self._resolver_msg_atual()
                lat_final = dialogo.obter_latitude()
                lon_final = dialogo.obter_longitude()
                lat_e7 = graus_para_e7(lat_final)
                lon_e7 = graus_para_e7(lon_final)

                lat_antigo = (
                    getattr(msg, "latitude", None)
                    if self._obter_has_field(msg, "latitude")
                    else None
                )
                lon_antigo = (
                    getattr(msg, "longitude", None)
                    if self._obter_has_field(msg, "longitude")
                    else None
                )

                self.definir_valores(lat_e7, lon_e7)

                if self.controller:
                    if lat_antigo != lat_e7:
                        self.controller.alterar_primitivo(msg, "latitude", lat_antigo, lat_e7)
                    if lon_antigo != lon_e7:
                        self.controller.alterar_primitivo(msg, "longitude", lon_antigo, lon_e7)
                else:
                    msg.latitude = lat_e7
                    msg.longitude = lon_e7

                self.sinal_coordenadas_alteradas.emit(lat_e7, lon_e7)
                self._sincronizar_malha_apos_edicao_pico()
                return True
            return False

        individual = interpretar_coordenada_individual(texto)
        if individual is not None:
            txt_upper = texto.upper()
            is_lon_cardinal = any(c in txt_upper for c in ("W", "O", "E", "L", "OESTE", "LESTE"))
            is_lat_cardinal = any(c in txt_upper for c in ("N", "S", "NORTE", "SUL"))
            tem_foco_lon = self.edit_lon.hasFocus() or (QApplication.focusWidget() == self.edit_lon)

            if is_lon_cardinal and validar_longitude(individual):
                self.edit_lon.setText(str(individual))
                self._confirmar_edicao_lon()
                return True
            elif is_lat_cardinal and validar_latitude(individual):
                self.edit_lat.setText(str(individual))
                self._confirmar_edicao_lat()
                return True
            elif tem_foco_lon and validar_longitude(individual):
                self.edit_lon.setText(str(individual))
                self._confirmar_edicao_lon()
                return True
            elif abs(individual) > 90.0 and validar_longitude(individual):
                self.edit_lon.setText(str(individual))
                self._confirmar_edicao_lon()
                return True
            elif validar_latitude(individual):
                self.edit_lat.setText(str(individual))
                self._confirmar_edicao_lat()
                return True

        return False

    def abrir_no_google_maps(self) -> None:
        lat = self.obter_latitude_graus()
        lon = self.obter_longitude_graus()
        if lat is None and lon is None:
            return
        url = gerar_url_google_maps(lat or 0.0, lon or 0.0)
        QDesktopServices.openUrl(QUrl(url))
