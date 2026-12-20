# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Janela independente não-modal de coleta de betas multi-fonte em background com
processamento paralelo por provedor (`CoordenadorColetaParalela`), roteamento multi-via
contra todo o croqui (`RoteadorMidiasCroqui`), gravação incremental em micro-lotes de 10 vias
e integração com `GerenciadorTarefasBackground`.
"""

import threading
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QCloseEvent, QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from aresta_api.proto.generated import beta_pb2
from coleta_de_betas.extratores.blog import eh_nome_escalada_placeholder
from coleta_de_betas.extratores.coordenador_coleta import (
    CoordenadorColetaParalela,
    obter_callback_embeds_blog,
)
from coleta_de_betas.extratores.deduplicador import (
    chave_identidade_midia,
    obter_urls_conhecidas_escalada,
)
from coleta_de_betas.extratores.roteador_croqui import AlvoEscaladaRoteador
from editor.core.telemetria import reportar_erro
from editor.plataforma import AdaptadorPlataforma
from editor.views.dialogos_mensagem import BotaoPadrao, confirmar_acao
from editor.views.gerenciador_tarefas_background import (
    FaixaVinculoCroqui,
    GerenciadorTarefasBackground,
    configurar_janela_independente_top_level,
    formatar_titulo_janela_background,
    reforcar_icone_nativo_janela,
)

MAX_WORKERS_COLETA_PARALELA = 4
TAMANHO_LOTE_FLUSH_PADRAO = 10
CHAVE_TAREFA_COLETA_BETAS = "coleta_betas"


class ExtratorBetaProtocolo(Protocol):
    def buscar(
        self,
        nome_escalada: str,
        nome_setor: str = "",
        nome_pico: str = "",
        max_resultados: int = 10,
        cidade: str = "",
        nome_croqui: str = "",
    ) -> list[beta_pb2.CandidatoMidiaBeta]: ...


@dataclass(frozen=True)
class InfoEscaladaColeta:
    escalada_uid: str
    nome_escalada: str
    nome_setor: str
    nome_pico: str
    cidade: str = ""
    nome_croqui: str = ""
    ja_possui_coleta: bool = False


def _obter_nome_escalada(esc: Any) -> str:
    for campo in (
        "via_esportiva",
        "via_movel",
        "boulder",
        "via_multiplas_enfiadas",
        "highline",
    ):
        if hasattr(esc, "HasField") and esc.HasField(campo):
            sub = getattr(esc, campo)
            nome = str(getattr(sub, "nome", "") or "").strip()
            if nome:
                return nome
    return ""


def _iterar_escaladas_brutas_do_croqui(
    croqui: Any,
) -> Iterator[tuple[Any, str, str, str, str, str]]:
    """Itera sobre `(esc, uid, nome_esc, nome_setor, nome_pico, cidade)` de todas as vias com nome."""
    nome_pico = str(getattr(croqui, "nome", "") or "").strip()
    cidade = str(getattr(croqui, "cidade", "") or "").strip()
    for sg in getattr(croqui, "setores_ou_grupos", []):
        setores = []
        if hasattr(sg, "HasField") and sg.HasField("setor"):
            setores.append(sg.setor.conteudo)
        elif hasattr(sg, "HasField") and sg.HasField("grupo"):
            setores.extend(arq.conteudo for arq in getattr(sg.grupo.conteudo, "setores", []))
        for setor in setores:
            nome_setor = str(getattr(setor, "nome", "") or "").strip()
            for esc in getattr(setor, "escaladas", []):
                uid = str(getattr(esc, "uid", "") or "").strip()
                nome_esc = _obter_nome_escalada(esc)
                if uid and nome_esc and not eh_nome_escalada_placeholder(nome_esc):
                    yield esc, uid, nome_esc, nome_setor, nome_pico, cidade


def extrair_escaladas_do_croqui(croqui: Any) -> list[InfoEscaladaColeta]:
    """
    Percorre todos os setores e grupos do croqui e extrai os metadados das escaladas
    não-placeholder. Considera `ja_possui_coleta=True` apenas quando a escalada já possui betas
    aprovados (`betas`) ou candidatos pendentes (`betas_nao_scorados` ou `betas_nao_revisados`),
    permitindo re-crawlear vias com 0 resultados anteriores mesmo se houver rejeições manuais.
    """
    nome_croqui = str(getattr(croqui, "nome", "") or "").strip()
    uids_com_candidatos_pendentes: set[str] = set()
    cur_conteudo = getattr(getattr(croqui, "curadoria_betas", None), "conteudo", None)
    for ent in getattr(cur_conteudo, "escaladas", []):
        if ent.betas_nao_scorados or ent.betas_nao_revisados:
            uids_com_candidatos_pendentes.add(ent.escalada_uid)

    resultado: list[InfoEscaladaColeta] = []
    for esc, uid, nome_esc, nome_setor, nome_pico, cidade in _iterar_escaladas_brutas_do_croqui(
        croqui
    ):
        ja_coletada = bool(getattr(esc, "betas", [])) or (uid in uids_com_candidatos_pendentes)
        resultado.append(
            InfoEscaladaColeta(
                escalada_uid=uid,
                nome_escalada=nome_esc,
                nome_setor=nome_setor,
                nome_pico=nome_pico,
                cidade=cidade,
                nome_croqui=nome_croqui,
                ja_possui_coleta=ja_coletada,
            )
        )
    return resultado


def construir_alvos_roteador_do_croqui(croqui: Any) -> list[AlvoEscaladaRoteador]:
    """
    Constrói a lista completa de `AlvoEscaladaRoteador` de todas as escaladas não-placeholder
    do croqui, populando `chaves_conhecidas` com as identidades já presentes nas 4 listas
    (incluindo `betas_rejeitados` humanos como blocklist por via).
    """
    nome_croqui = str(getattr(croqui, "nome", "") or "").strip()
    cur_conteudo = getattr(getattr(croqui, "curadoria_betas", None), "conteudo", None)
    cur_por_uid = {ent.escalada_uid: ent for ent in getattr(cur_conteudo, "escaladas", [])}

    alvos: list[AlvoEscaladaRoteador] = []
    for esc, uid, nome_esc, nome_setor, nome_pico, cidade in _iterar_escaladas_brutas_do_croqui(
        croqui
    ):
        chaves = frozenset(
            chave_identidade_midia(u)
            for u in obter_urls_conhecidas_escalada(esc, cur_por_uid.get(uid))
        )
        alvos.append(
            AlvoEscaladaRoteador(
                escalada_uid=uid,
                nome_escalada=nome_esc,
                nome_setor=nome_setor,
                nome_pico=nome_pico,
                cidade=cidade,
                nome_croqui=nome_croqui,
                chaves_conhecidas=chaves,
            )
        )
    return alvos


obter_extrator_embeds_blog = obter_callback_embeds_blog


def criar_extratores_padrao() -> list[ExtratorBetaProtocolo]:
    """
    Cria a lista padrão com o extrator dedicado do YouTube (`InnerTube` JSON) e o
    extrator de redes sociais e blogs (`ddgs` sem YouTube).
    """
    from coleta_de_betas.extratores.blog import ExtratorBlog
    from coleta_de_betas.extratores.youtube import ExtratorYouTube

    return [ExtratorYouTube(), ExtratorBlog()]


_WORKERS_COLETA_EM_VOO: set["WorkerColetaBetas"] = set()


class WorkerColetaBetas(QObject):
    """
    Worker em background (thread daemon com sinais Qt) que coordena pools paralelos separados
    por provedor (`CoordenadorColetaParalela`), roteia todas as URLs descobertas contra todas as
    vias não-placeholder do croqui via `RoteadorMidiasCroqui` e emite micro-lotes incrementais
    a cada `tamanho_lote_flush` escaladas concluídas, sem acoplar `QThread` C++ à janela.
    """

    progresso_alterado = Signal(int, int, str)
    lote_pronto = Signal(object)
    concluido = Signal(object, bool)

    def __init__(
        self,
        escaladas: Sequence[InfoEscaladaColeta],
        extratores: Sequence[ExtratorBetaProtocolo],
        max_workers: int = MAX_WORKERS_COLETA_PARALELA,
        alvos_roteador: Sequence[AlvoEscaladaRoteador] | None = None,
        tamanho_lote_flush: int = TAMANHO_LOTE_FLUSH_PADRAO,
        parent: QWidget | None = None,
    ) -> None:
        _ = parent
        super().__init__(None)
        self.escaladas = list(escaladas)
        self.extratores = list(extratores)
        self.max_workers = max(1, int(max_workers))
        self.tamanho_lote_flush = max(1, int(tamanho_lote_flush))
        self.alvos_roteador: list[AlvoEscaladaRoteador] = (
            list(alvos_roteador)
            if alvos_roteador is not None
            else [
                AlvoEscaladaRoteador(
                    escalada_uid=i.escalada_uid,
                    nome_escalada=i.nome_escalada,
                    nome_setor=i.nome_setor,
                    nome_pico=i.nome_pico,
                    cidade=i.cidade,
                    nome_croqui=i.nome_croqui,
                )
                for i in self.escaladas
            ]
        )
        self._cancelado = False
        self._thread: threading.Thread | None = None
        self.erro_fatal: str | None = None
        self._saldo_final: list[tuple[str, list[beta_pb2.CandidatoMidiaBeta]]] = []
        self.coordenador = CoordenadorColetaParalela(
            escaladas=self.escaladas,
            extratores=self.extratores,
            alvos_roteador=self.alvos_roteador,
            workers_youtube=self.max_workers,
            workers_web=self.max_workers,
            workers_customizados=self.max_workers,
            deve_cancelar=self.foi_cancelado,
        )

    def start(self) -> None:
        """Inicia a execução assíncrona em thread daemon retendo o worker até o término."""
        _WORKERS_COLETA_EM_VOO.add(self)
        self._thread = threading.Thread(
            target=self._executar_em_thread,
            name="aresta-coleta-betas",
            daemon=True,
        )
        self._thread.start()

    def _executar_em_thread(self) -> None:
        try:
            self.run()
        finally:
            _WORKERS_COLETA_EM_VOO.discard(self)

    def isRunning(self) -> bool:
        """Retorna True enquanto a thread de coleta em background estiver em execução."""
        return self._thread is not None and self._thread.is_alive()

    def wait(self, timeout_ms: int = 200) -> bool:
        """Aguarda até `timeout_ms` pelo término da thread e retorna True se finalizou."""
        assert self._thread is not None
        self._thread.join(timeout=max(0.0, timeout_ms / 1000.0))
        return not self._thread.is_alive()

    def solicitar_cancelamento(self) -> None:
        """Sinaliza cancelamento cooperativo imediato para interromper o loop de busca."""
        self._cancelado = True

    def foi_cancelado(self) -> bool:
        """Retorna True se o cancelamento cooperativo foi solicitado."""
        return self._cancelado

    def drenar_pendentes_atomico(self) -> list[tuple[str, list[beta_pb2.CandidatoMidiaBeta]]]:
        """Drena atomicamente candidatos residuais tanto do roteador ativo quanto do saldo de saída."""
        pendentes = list(self._saldo_final)
        self._saldo_final.clear()
        pendentes.extend(self.coordenador.roteador.drenar_novos_candidatos())
        return pendentes

    def run(self) -> None:
        """Executa a coleta multi-pool emitindo micro-lotes a cada N vias e o saldo no término."""
        self.erro_fatal = None
        self._saldo_final.clear()
        if not self.escaladas or self._cancelado:
            self.concluido.emit([], self._cancelado)
            return

        desde_ultimo_flush = [0]

        def _ao_concluir_escalada(idx: int, tot: int, info: InfoEscaladaColeta) -> None:
            desde_ultimo_flush[0] += 1
            if desde_ultimo_flush[0] >= self.tamanho_lote_flush:
                desde_ultimo_flush[0] = 0
                lote_parcial = self.coordenador.roteador.drenar_novos_candidatos()
                if lote_parcial:
                    self.lote_pronto.emit(lote_parcial)
            self.progresso_alterado.emit(idx, tot, info.nome_escalada)

        try:
            self.coordenador.executar(ao_concluir_escalada=_ao_concluir_escalada)
        except Exception as exc:
            reportar_erro(exc, etapa="coleta_betas.worker")
            self._cancelado = True
            self.erro_fatal = str(exc) or type(exc).__name__

        self._saldo_final = self.coordenador.roteador.drenar_novos_candidatos()
        self.concluido.emit(list(self._saldo_final), self._cancelado)


class DialogoColetarBetas(QDialog):
    """
    Janela top-level independente não-modal para selecionar escaladas do croqui, executar a busca
    multi-fonte em background via `WorkerColetaBetas(QThread)` e injetar candidatos em micro-lotes
    de 10 vias em `betas_nao_scorados` via `CroquiController` sem bloquear o editor principal.
    """

    def __init__(
        self,
        model: Any,
        controller: Any,
        extratores: Sequence[ExtratorBetaProtocolo] | None = None,
        confirmador_cancelamento: Callable[[], bool] | None = None,
        gerenciador_bg: GerenciadorTarefasBackground | None = None,
        chave_tarefa: str = CHAVE_TAREFA_COLETA_BETAS,
        tamanho_lote_flush: int = TAMANHO_LOTE_FLUSH_PADRAO,
        adaptador_plataforma: AdaptadorPlataforma | None = None,
        parent: QWidget | None = None,
    ) -> None:
        _ = parent
        super().__init__(None)
        self._caminho_icone = configurar_janela_independente_top_level(self)
        self._adaptador_plataforma = adaptador_plataforma
        self.model = model
        self.controller = controller
        self.extratores: list[ExtratorBetaProtocolo] = (
            list(extratores) if extratores is not None else criar_extratores_padrao()
        )
        self._confirmador_cancelamento = confirmador_cancelamento
        self._gerenciador_bg = gerenciador_bg
        self._chave_tarefa = chave_tarefa
        self._tamanho_lote_flush = max(1, int(tamanho_lote_flush))
        self.cancelado: bool = False
        self._fechamento_forcado: bool = False
        self._aceito_ao_fechar: bool = False
        self._sinais_modelo_conectados: bool = False
        self._sincronizacao_agendada: bool = False
        self._adicionados_sessao: int = 0
        self._estado_botoes: str = "pronto"
        self.worker_ativo: WorkerColetaBetas | None = None
        self.escaladas_disponiveis: list[InfoEscaladaColeta] = []
        self.checkboxes_por_uid: dict[str, QCheckBox] = {}
        self._assinatura_escaladas: tuple[tuple[str, str, str, bool], ...] | None = None

        self.setMinimumSize(520, 460)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        self.faixa_vinculo = FaixaVinculoCroqui(
            nome_croqui=self._obter_nome_croqui(),
            ao_focar_editor=(
                self._gerenciador_bg.focar_janela_dona if self._gerenciador_bg is not None else None
            ),
            parent=self,
        )
        layout.addWidget(self.faixa_vinculo)

        lbl_intro = QLabel(
            "Selecione as escaladas para buscar candidatos de beta (Instagram, YouTube, TikTok, Facebook e Blogs).\n"
            "Mídias válidas encontradas são aproveitadas para todas as vias do croqui; URLs já conhecidas são ignoradas."
        )
        lbl_intro.setWordWrap(True)
        layout.addWidget(lbl_intro)

        botoes_sel = QHBoxLayout()
        self.btn_marcar_todas = QPushButton("Marcar Todas")
        self.btn_desmarcar_todas = QPushButton("Desmarcar Todas")
        self.btn_marcar_todas.clicked.connect(lambda: self._definir_marcacao_todas(True))
        self.btn_desmarcar_todas.clicked.connect(lambda: self._definir_marcacao_todas(False))
        botoes_sel.addWidget(self.btn_marcar_todas)
        botoes_sel.addWidget(self.btn_desmarcar_todas)
        botoes_sel.addStretch()
        layout.addLayout(botoes_sel)

        self.scroll_escaladas = QScrollArea()
        self.scroll_escaladas.setWidgetResizable(True)
        container_esc = QWidget()
        self.layout_escaladas = QVBoxLayout(container_esc)
        self.layout_escaladas.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll_escaladas.setWidget(container_esc)
        layout.addWidget(self.scroll_escaladas, stretch=1)

        self.chk_apenas_sem_coleta = QCheckBox(
            "Ignorar na busca web escaladas que já possuem betas ou candidatos"
        )
        self.chk_apenas_sem_coleta.setChecked(False)
        layout.addWidget(self.chk_apenas_sem_coleta)

        self.label_progresso = QLabel("Pronto para iniciar a coleta.")
        layout.addWidget(self.label_progresso)

        self.barra_progresso = QProgressBar()
        self.barra_progresso.setMinimum(0)
        self.barra_progresso.setMaximum(1)
        self.barra_progresso.setValue(0)
        layout.addWidget(self.barra_progresso)

        botoes_rodape = QHBoxLayout()
        botoes_rodape.addStretch()
        self.btn_cancelar = QPushButton("Cancelar")
        self.btn_cancelar.clicked.connect(self._ao_clicar_cancelar)
        self.btn_iniciar = QPushButton("Iniciar Coleta")
        self.btn_iniciar.setDefault(True)
        self.btn_iniciar.clicked.connect(self.iniciar_coleta_assincrona)
        self.btn_finalizar = QPushButton("Fechar")
        self.btn_finalizar.setVisible(False)
        self.btn_finalizar.clicked.connect(self._ao_clicar_fechar)
        botoes_rodape.addWidget(self.btn_cancelar)
        botoes_rodape.addWidget(self.btn_iniciar)
        botoes_rodape.addWidget(self.btn_finalizar)
        layout.addLayout(botoes_rodape)

        self.sincronizar_escaladas_disponiveis()
        self._conectar_sinais_modelo()
        self._definir_estado_botoes("pronto")

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        reforcar_icone_nativo_janela(
            self,
            self._caminho_icone,
            adaptador_plataforma=self._adaptador_plataforma,
        )

    def _obter_nome_croqui(self) -> str:
        return str(getattr(self.model.obter_croqui_readonly(), "nome", "") or "").strip()

    def _atualizar_titulo_e_vinculo(self, titulo_base: str) -> None:
        nome_croqui = self._obter_nome_croqui()
        self.faixa_vinculo.atualizar_contexto(nome_croqui)
        self.setWindowTitle(formatar_titulo_janela_background(titulo_base, nome_croqui=nome_croqui))

    def _conectar_sinais_modelo(self) -> None:
        for sig_name in ("repeated_adicionado", "repeated_removido", "dado_alterado"):
            getattr(self.model, sig_name).connect(self._agendar_sincronizacao_escaladas)
        self._sinais_modelo_conectados = True

    def _desconectar_sinais_modelo(self) -> None:
        if not self._sinais_modelo_conectados:
            return
        for sig_name in ("repeated_adicionado", "repeated_removido", "dado_alterado"):
            getattr(self.model, sig_name).disconnect(self._agendar_sincronizacao_escaladas)
        self._sinais_modelo_conectados = False

    def _agendar_sincronizacao_escaladas(self, *_args: Any) -> None:
        if self._estado_botoes != "pronto" or self._sincronizacao_agendada:
            return
        self._sincronizacao_agendada = True
        QTimer.singleShot(0, self.sincronizar_escaladas_disponiveis)

    def sincronizar_escaladas_disponiveis(self) -> None:
        """Sincroniza os checkboxes de escaladas caso o croqui seja editado antes de iniciar a coleta."""
        self._sincronizacao_agendada = False
        if self._estado_botoes != "pronto":
            return

        self._atualizar_titulo_e_vinculo("Coletar Betas para Escaladas")
        novas = extrair_escaladas_do_croqui(self.model.obter_croqui_readonly())
        nova_assinatura = tuple(
            (i.escalada_uid, i.nome_escalada, i.nome_setor, i.ja_possui_coleta) for i in novas
        )
        if nova_assinatura == self._assinatura_escaladas:
            return

        marcacoes = {uid: cb.isChecked() for uid, cb in self.checkboxes_por_uid.items()}
        for cb_antigo in self.checkboxes_por_uid.values():
            self.layout_escaladas.removeWidget(cb_antigo)
            cb_antigo.hide()
            cb_antigo.setParent(None)
            cb_antigo.deleteLater()
        self.checkboxes_por_uid.clear()

        self.escaladas_disponiveis = novas
        self._assinatura_escaladas = nova_assinatura
        for info in novas:
            rotulo = f"{info.nome_escalada} ({info.nome_setor})"
            cb = QCheckBox(rotulo)
            cb.setChecked(marcacoes.get(info.escalada_uid, True))
            self.checkboxes_por_uid[info.escalada_uid] = cb
            self.layout_escaladas.addWidget(cb)

        self.barra_progresso.setMaximum(max(1, len(novas)))

    def _definir_estado_botoes(self, estado: str) -> None:
        self._estado_botoes = estado
        if estado == "pronto":
            self.btn_iniciar.setVisible(True)
            self.btn_iniciar.setEnabled(True)
            self.btn_cancelar.setVisible(True)
            self.btn_cancelar.setText("Cancelar")
            self.btn_finalizar.setVisible(False)
            self._definir_controles_selecao_habilitados(True)
        elif estado == "coletando":
            self.btn_iniciar.setVisible(False)
            self.btn_cancelar.setVisible(True)
            self.btn_cancelar.setText("Cancelar Coleta")
            self.btn_finalizar.setVisible(False)
            self._definir_controles_selecao_habilitados(False)
        elif estado == "concluido":
            self.btn_iniciar.setVisible(False)
            self.btn_cancelar.setVisible(False)
            self.btn_finalizar.setVisible(True)
            self.btn_finalizar.setDefault(True)
            self._definir_controles_selecao_habilitados(False)

    def _definir_marcacao_todas(self, marcado: bool) -> None:
        for cb in self.checkboxes_por_uid.values():
            cb.setChecked(marcado)

    def _definir_controles_selecao_habilitados(self, habilitado: bool) -> None:
        self.btn_marcar_todas.setEnabled(habilitado)
        self.btn_desmarcar_todas.setEnabled(habilitado)
        self.chk_apenas_sem_coleta.setEnabled(habilitado)
        for cb in self.checkboxes_por_uid.values():
            cb.setEnabled(habilitado)

    def _confirmar_cancelamento_coleta(self) -> bool:
        if self._confirmador_cancelamento is not None:
            return bool(self._confirmador_cancelamento())
        resposta = confirmar_acao(
            self,
            "Cancelar Coleta",
            "Deseja realmente interromper a coleta em andamento?",
            botoes=BotaoPadrao.Yes | BotaoPadrao.No,
            botao_padrao=BotaoPadrao.No,
        )
        return bool(resposta == BotaoPadrao.Yes)

    def solicitar_cancelamento(self) -> None:
        self.cancelado = True
        if self.worker_ativo is not None:
            self.worker_ativo.solicitar_cancelamento()
        self.label_progresso.setText("Coleta cancelada pelo usuário.")

    def _em_andamento(self) -> bool:
        return self._estado_botoes == "coletando" or (
            self.worker_ativo is not None and self.worker_ativo.isRunning()
        )

    def _encerrar_worker_em_voo(self, aplicar_parciais: bool) -> None:
        worker = self.worker_ativo
        if worker is None:
            return
        worker.lote_pronto.disconnect(self._ao_receber_lote_worker)
        worker.concluido.disconnect(self._ao_concluir_worker)
        worker.progresso_alterado.disconnect(self._ao_progresso_worker)
        worker.solicitar_cancelamento()
        if worker.isRunning():
            worker.wait(200)
        if aplicar_parciais:
            parciais = worker.drenar_pendentes_atomico()
            if parciais:
                self._executar_ou_agendar(lambda: self._aplicar_lote_coletado(parciais))
        self.worker_ativo = None

    def _ao_clicar_cancelar(self) -> None:
        self.close()

    def _ao_clicar_fechar(self) -> None:
        self._aceito_ao_fechar = True
        self.close()

    def encerrar_cooperativamente(self) -> None:
        """Cancela imediatamente o worker sem diálogo de confirmação ao fechar a sessão do croqui."""
        self._fechamento_forcado = True
        self._desconectar_sinais_modelo()
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._fechamento_forcado and self._em_andamento():
            if not self._confirmar_cancelamento_coleta():
                event.ignore()
                return
            self.solicitar_cancelamento()
            self._encerrar_worker_em_voo(aplicar_parciais=True)
        elif self._fechamento_forcado and self.worker_ativo is not None:
            self.solicitar_cancelamento()
            self._encerrar_worker_em_voo(aplicar_parciais=False)

        self._desconectar_sinais_modelo()
        if self._gerenciador_bg is not None:
            self._gerenciador_bg.remover_tarefa(self._chave_tarefa)
        super().closeEvent(event)
        if self._aceito_ao_fechar:
            self.setResult(QDialog.DialogCode.Accepted)
        else:
            self.setResult(QDialog.DialogCode.Rejected)

    def _obter_escaladas_selecionadas(self) -> list[InfoEscaladaColeta]:
        return [
            info
            for info in self.escaladas_disponiveis
            if self.checkboxes_por_uid[info.escalada_uid].isChecked()
        ]

    def _filtrar_alvos_rede(
        self, selecionadas: Sequence[InfoEscaladaColeta]
    ) -> list[InfoEscaladaColeta]:
        if self.chk_apenas_sem_coleta.isChecked():
            return [i for i in selecionadas if not i.ja_possui_coleta]
        return list(selecionadas)

    def _executar_ou_agendar(self, acao: Callable[[], Any]) -> None:
        if self._gerenciador_bg is not None:
            self._gerenciador_bg.executar_ou_agendar_mutacao(acao)
            return
        acao()

    def _aplicar_lote_coletado(
        self,
        resultados_por_uid: Sequence[tuple[str, list[beta_pb2.CandidatoMidiaBeta]]],
    ) -> int:
        validos = [
            (uid, candidatos)
            for uid, candidatos in resultados_por_uid
            if candidatos and self.model.obter_objeto_por_uid(uid) is not None
        ]
        if not validos:
            return 0
        total_adicionados = 0
        self.controller.iniciar_grupo_undo("Coletar Betas")
        try:
            for escalada_uid, candidatos in validos:
                total_adicionados += self.controller.adicionar_candidatos_nao_scorados(
                    escalada_uid, candidatos
                )
        finally:
            self.controller.finalizar_grupo_undo()
        return total_adicionados

    def iniciar_coleta_assincrona(self) -> None:
        """Dispara a coleta em uma QThread de background mantendo o editor principal livre."""
        if self.worker_ativo is not None and self.worker_ativo.isRunning():
            return
        self.sincronizar_escaladas_disponiveis()
        selecionadas = self._obter_escaladas_selecionadas()
        if not selecionadas or self.cancelado:
            return

        self._adicionados_sessao = 0
        alvos_rede = self._filtrar_alvos_rede(selecionadas)
        if not alvos_rede:
            self.barra_progresso.setMaximum(1)
            self.barra_progresso.setValue(1)
            self.label_progresso.setText("Coleta concluída: nenhuma escalada pendente de busca.")
            self._atualizar_titulo_e_vinculo("Coletar Betas — Concluído")
            self._definir_estado_botoes("concluido")
            if self._gerenciador_bg is not None:
                self._gerenciador_bg.atualizar_pilula(
                    self._chave_tarefa, "✅ Betas (+0)", "concluido"
                )
                self._gerenciador_bg.notificar(
                    "Coleta de betas concluída: nenhuma escalada pendente de busca."
                )
            return

        total = len(alvos_rede)
        self.barra_progresso.setMaximum(total)
        self.barra_progresso.setValue(0)
        self._atualizar_titulo_e_vinculo(f"Coletar Betas (0/{total})")
        self._definir_estado_botoes("coletando")
        if self._gerenciador_bg is not None:
            self._gerenciador_bg.atualizar_pilula(
                self._chave_tarefa, f"⏳ Betas (0/{total})", "rodando"
            )

        alvos_roteador = construir_alvos_roteador_do_croqui(self.model.obter_croqui_readonly())
        worker = WorkerColetaBetas(
            escaladas=alvos_rede,
            extratores=self.extratores,
            alvos_roteador=alvos_roteador,
            tamanho_lote_flush=self._tamanho_lote_flush,
            parent=self,
        )
        self.worker_ativo = worker
        worker.progresso_alterado.connect(
            self._ao_progresso_worker, Qt.ConnectionType.QueuedConnection
        )
        worker.lote_pronto.connect(self._ao_receber_lote_worker, Qt.ConnectionType.QueuedConnection)
        worker.concluido.connect(self._ao_concluir_worker, Qt.ConnectionType.QueuedConnection)
        worker.start()

    @Slot(int, int, str)
    def _ao_progresso_worker(self, idx: int, total: int, nome_escalada: str) -> None:
        self.label_progresso.setText(f"Coletando ({idx}/{total}): {nome_escalada}...")
        self.barra_progresso.setValue(idx)
        self._atualizar_titulo_e_vinculo(f"Coletar Betas ({idx}/{total})")
        if self._gerenciador_bg is not None:
            self._gerenciador_bg.atualizar_pilula(
                self._chave_tarefa, f"⏳ Betas ({idx}/{total})", "rodando"
            )

    @Slot(object)
    def _ao_receber_lote_worker(
        self,
        lote: list[tuple[str, list[beta_pb2.CandidatoMidiaBeta]]],
    ) -> None:
        def _gravar_lote() -> None:
            self._adicionados_sessao += self._aplicar_lote_coletado(lote)

        self._executar_ou_agendar(_gravar_lote)

    @Slot(object, bool)
    def _ao_concluir_worker(
        self,
        resultados_por_uid: list[tuple[str, list[beta_pb2.CandidatoMidiaBeta]]],
        foi_cancelado: bool,
    ) -> None:
        erro_fatal = self.worker_ativo.erro_fatal if self.worker_ativo is not None else None
        self.worker_ativo = None

        def _finalizar_gravacao() -> None:
            self._adicionados_sessao += self._aplicar_lote_coletado(resultados_por_uid)
            total_adicionados = self._adicionados_sessao
            if erro_fatal is not None:
                self.label_progresso.setText(f"Erro na coleta: {erro_fatal}")
                self._atualizar_titulo_e_vinculo("Coletar Betas — Falha")
                self._definir_estado_botoes("concluido")
                if self._gerenciador_bg is not None:
                    self._gerenciador_bg.atualizar_pilula(
                        self._chave_tarefa, "⚠️ Betas (erro)", "erro"
                    )
                    self._gerenciador_bg.notificar(f"Falha na coleta de betas: {erro_fatal}")
            else:
                self.barra_progresso.setValue(self.barra_progresso.maximum())
                self.label_progresso.setText(
                    f"Coleta concluída: {total_adicionados} novo(s) candidato(s) adicionado(s)."
                )
                self._atualizar_titulo_e_vinculo(
                    f"Coletar Betas — Concluído (+{total_adicionados})"
                )
                self._definir_estado_botoes("concluido")
                if self._gerenciador_bg is not None:
                    self._gerenciador_bg.atualizar_pilula(
                        self._chave_tarefa, f"✅ Betas (+{total_adicionados})", "concluido"
                    )
                    self._gerenciador_bg.notificar(
                        f"Coleta de betas concluída: {total_adicionados} novo(s) candidato(s)."
                    )

        _ = foi_cancelado
        self._executar_ou_agendar(_finalizar_gravacao)

    def executar_coleta_sincrona(self) -> int:
        """
        Executa a coleta de forma síncrona (útil para testes diretos) reutilizando
        o mesmo WorkerColetaBetas e a mesma injeção incremental no CroquiController.
        """
        self.sincronizar_escaladas_disponiveis()
        selecionadas = self._obter_escaladas_selecionadas()
        if not selecionadas or self.cancelado:
            return 0

        alvos_rede = self._filtrar_alvos_rede(selecionadas)
        if not alvos_rede:
            self.barra_progresso.setMaximum(1)
            self.barra_progresso.setValue(1)
            self.label_progresso.setText("Coleta concluída: nenhuma escalada pendente de busca.")
            self._definir_estado_botoes("concluido")
            return 0

        self.barra_progresso.setMaximum(len(alvos_rede))
        self.barra_progresso.setValue(0)
        self._definir_estado_botoes("coletando")

        alvos_roteador = construir_alvos_roteador_do_croqui(self.model.obter_croqui_readonly())
        worker = WorkerColetaBetas(
            escaladas=alvos_rede,
            extratores=self.extratores,
            max_workers=1,
            alvos_roteador=alvos_roteador,
            tamanho_lote_flush=self._tamanho_lote_flush,
        )
        lotes_capturados: list[list[tuple[str, list[beta_pb2.CandidatoMidiaBeta]]]] = []
        worker.progresso_alterado.connect(self._ao_progresso_worker)
        worker.lote_pronto.connect(lotes_capturados.append)
        worker.concluido.connect(lambda lote, _canc: lotes_capturados.append(lote))
        worker.run()

        total_adicionados = sum(self._aplicar_lote_coletado(lote) for lote in lotes_capturados)
        if worker.erro_fatal is not None:
            self.label_progresso.setText(f"Erro na coleta: {worker.erro_fatal}")
            self._definir_estado_botoes("concluido")
            raise RuntimeError(worker.erro_fatal)
        if not self.cancelado:
            self.label_progresso.setText(
                f"Coleta concluída: {total_adicionados} novo(s) candidato(s) adicionado(s)."
            )
            self._definir_estado_botoes("concluido")
        return total_adicionados
