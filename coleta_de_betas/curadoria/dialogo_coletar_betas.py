# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Wizard / Diálogo de coleta de betas multi-fonte em background (QThread) com processamento
paralelo de escaladas via ThreadPoolExecutor, roteamento multi-via contra todo o croqui
(`RoteadorMidiasCroqui`) e ciclo de botões Iniciar Coleta -> Cancelar Coleta -> Finalizar.
"""

from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any, Protocol, cast

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from aresta_api.proto.generated import beta_pb2
from coleta_de_betas.extratores.blog import eh_nome_escalada_placeholder
from coleta_de_betas.extratores.deduplicador import (
    chave_identidade_midia,
    obter_urls_conhecidas_escalada,
)
from coleta_de_betas.extratores.roteador_croqui import (
    AlvoEscaladaRoteador,
    RoteadorMidiasCroqui,
    coletar_itens_de_extrator,
)

MAX_WORKERS_COLETA_PARALELA = 4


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
    for pico in getattr(croqui, "picos", []):
        nome_pico = str(getattr(pico, "nome", "") or "").strip()
        cidade = str(getattr(pico, "cidade", "") or "").strip()
        for sg in getattr(pico, "setores_ou_grupos", []):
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
    Percorre todos os picos, setores e grupos do croqui e extrai os metadados das escaladas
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


def obter_extrator_embeds_blog(
    extratores: Sequence[Any],
) -> Callable[[str, str], Sequence[beta_pb2.CandidatoMidiaBeta]] | None:
    """Retorna o callback `extrair_embeds_de_blog` do primeiro extrator compatível, se houver."""
    for extrator in extratores:
        metodo = getattr(extrator, "extrair_embeds_de_blog", None)
        if callable(metodo):
            return cast(Callable[[str, str], Sequence[beta_pb2.CandidatoMidiaBeta]], metodo)
    return None


def criar_extratores_padrao() -> list[ExtratorBetaProtocolo]:
    """
    Cria a lista padrão com o extrator dedicado do YouTube (`InnerTube` JSON) e o
    extrator de redes sociais e blogs (`ddgs` sem YouTube).
    """
    from coleta_de_betas.extratores.blog import ExtratorBlog
    from coleta_de_betas.extratores.youtube import ExtratorYouTube

    return [ExtratorYouTube(), ExtratorBlog()]


class WorkerColetaBetas(QThread):
    """
    Worker em background (QThread) que executa os extratores de rede em paralelo
    (ThreadPoolExecutor) e roteia todas as URLs descobertas contra todas as vias
    não-placeholder do croqui via `RoteadorMidiasCroqui`, falhando explicitamente em erros.
    """

    progresso_alterado = Signal(int, int, str)
    concluido = Signal(object, bool)

    def __init__(
        self,
        escaladas: Sequence[InfoEscaladaColeta],
        extratores: Sequence[ExtratorBetaProtocolo],
        max_workers: int = MAX_WORKERS_COLETA_PARALELA,
        alvos_roteador: Sequence[AlvoEscaladaRoteador] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.escaladas = list(escaladas)
        self.extratores = list(extratores)
        self.max_workers = max(1, int(max_workers))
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
        self.erro_fatal: str | None = None

    def solicitar_cancelamento(self) -> None:
        """Sinaliza cancelamento cooperativo imediato para interromper o loop de busca."""
        self._cancelado = True

    def foi_cancelado(self) -> bool:
        """Retorna True se o cancelamento cooperativo foi solicitado."""
        return self._cancelado

    def _coletar_escalada(self, info: InfoEscaladaColeta, roteador: RoteadorMidiasCroqui) -> None:
        for extrator in self.extratores:
            if self._cancelado:
                return
            itens = coletar_itens_de_extrator(extrator, info)
            if self._cancelado:
                return
            roteador.registrar_itens(itens)

    def run(self) -> None:
        """Executa a coleta paralela e o roteamento em memória emitindo sinais para a UI."""
        self.erro_fatal = None
        total = len(self.escaladas)
        if total == 0 or self._cancelado:
            self.concluido.emit([], self._cancelado)
            return

        roteador = RoteadorMidiasCroqui(
            self.alvos_roteador,
            extrator_embeds_blog=obter_extrator_embeds_blog(self.extratores),
        )

        try:
            if self.max_workers == 1 or total == 1:
                for idx, info in enumerate(self.escaladas, start=1):
                    self._coletar_escalada(info, roteador)
                    self.progresso_alterado.emit(idx, total, info.nome_escalada)
                    if self._cancelado:
                        break
            else:
                concluidas = 0
                with ThreadPoolExecutor(max_workers=min(self.max_workers, total)) as executor:
                    futuros = {
                        executor.submit(self._coletar_escalada, info, roteador): info
                        for info in self.escaladas
                    }
                    try:
                        for futuro in as_completed(futuros):
                            info = futuros[futuro]
                            futuro.result()
                            concluidas += 1
                            self.progresso_alterado.emit(concluidas, total, info.nome_escalada)
                            if self._cancelado:
                                for f_rest in futuros:
                                    f_rest.cancel()
                                break
                    except Exception:
                        self._cancelado = True
                        for f_rest in futuros:
                            f_rest.cancel()
                        raise
        except Exception as exc:
            self.erro_fatal = str(exc) or type(exc).__name__

        resultados_coletados = roteador.drenar_novos_candidatos()
        self.concluido.emit(resultados_coletados, self._cancelado)


class DialogoColetarBetas(QDialog):
    """
    Wizard modal para selecionar escaladas do croqui, executar a busca multi-fonte
    em background via WorkerColetaBetas(QThread) com paralelismo, barra de progresso e
    roteamento multi-via, e injetar os novos candidatos em `betas_nao_scorados` via
    `CroquiController` sem poluir `betas_rejeitados` com auto-filtrados.
    """

    def __init__(
        self,
        model: Any,
        controller: Any,
        extratores: Sequence[ExtratorBetaProtocolo] | None = None,
        confirmador_cancelamento: Callable[[], bool] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.model = model
        self.controller = controller
        self.extratores: list[ExtratorBetaProtocolo] = (
            list(extratores) if extratores is not None else criar_extratores_padrao()
        )
        self._confirmador_cancelamento = confirmador_cancelamento
        self.cancelado: bool = False
        self._estado_botoes: str = "pronto"
        self.worker_ativo: WorkerColetaBetas | None = None
        self.checkboxes_por_uid: dict[str, QCheckBox] = {}

        self.setWindowTitle("Coletar Betas para Escaladas")
        self.setMinimumSize(520, 440)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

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

        croqui_ro = self.model.obter_croqui_readonly()
        self.escaladas_disponiveis = extrair_escaladas_do_croqui(croqui_ro)
        for info in self.escaladas_disponiveis:
            rotulo = f"{info.nome_escalada} ({info.nome_setor})"
            cb = QCheckBox(rotulo)
            cb.setChecked(True)
            self.checkboxes_por_uid[info.escalada_uid] = cb
            self.layout_escaladas.addWidget(cb)

        self.chk_apenas_sem_coleta = QCheckBox(
            "Ignorar na busca web escaladas que já possuem betas ou candidatos"
        )
        self.chk_apenas_sem_coleta.setChecked(False)
        layout.addWidget(self.chk_apenas_sem_coleta)

        self.label_progresso = QLabel("Pronto para iniciar a coleta.")
        layout.addWidget(self.label_progresso)

        self.barra_progresso = QProgressBar()
        self.barra_progresso.setMinimum(0)
        self.barra_progresso.setMaximum(max(1, len(self.escaladas_disponiveis)))
        self.barra_progresso.setValue(0)
        layout.addWidget(self.barra_progresso)

        botoes_rodape = QHBoxLayout()
        botoes_rodape.addStretch()
        self.btn_cancelar = QPushButton("Cancelar")
        self.btn_cancelar.clicked.connect(self._ao_clicar_cancelar)
        self.btn_iniciar = QPushButton("Iniciar Coleta")
        self.btn_iniciar.setDefault(True)
        self.btn_iniciar.clicked.connect(self.iniciar_coleta_assincrona)
        self.btn_finalizar = QPushButton("Finalizar")
        self.btn_finalizar.setVisible(False)
        self.btn_finalizar.clicked.connect(self.accept)
        botoes_rodape.addWidget(self.btn_cancelar)
        botoes_rodape.addWidget(self.btn_iniciar)
        botoes_rodape.addWidget(self.btn_finalizar)
        layout.addLayout(botoes_rodape)

        self._definir_estado_botoes("pronto")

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
        resposta = QMessageBox.question(
            self,
            "Cancelar Coleta",
            "Deseja realmente interromper a coleta em andamento?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return resposta == QMessageBox.StandardButton.Yes

    def solicitar_cancelamento(self) -> None:
        self.cancelado = True
        if self.worker_ativo is not None:
            self.worker_ativo.solicitar_cancelamento()
        self.label_progresso.setText("Coleta cancelada pelo usuário.")

    def _ao_clicar_cancelar(self) -> None:
        em_andamento = self._estado_botoes == "coletando" or (
            self.worker_ativo is not None and self.worker_ativo.isRunning()
        )
        if em_andamento and not self._confirmar_cancelamento_coleta():
            return
        self.solicitar_cancelamento()
        if self.worker_ativo is not None and self.worker_ativo.isRunning():
            self.worker_ativo.wait(1500)
        self.reject()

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

    def _aplicar_lote_coletado(
        self,
        resultados_por_uid: Sequence[tuple[str, list[beta_pb2.CandidatoMidiaBeta]]],
    ) -> int:
        if not resultados_por_uid:
            return 0
        total_adicionados = 0
        self.controller.iniciar_grupo_undo("Coletar Betas")
        try:
            for escalada_uid, candidatos in resultados_por_uid:
                total_adicionados += self.controller.adicionar_candidatos_nao_scorados(
                    escalada_uid, candidatos
                )
        finally:
            self.controller.finalizar_grupo_undo()
        return total_adicionados

    def iniciar_coleta_assincrona(self) -> None:
        """Dispara a coleta em uma QThread de background mantendo a interface responsiva."""
        if self.worker_ativo is not None and self.worker_ativo.isRunning():
            return
        selecionadas = self._obter_escaladas_selecionadas()
        if not selecionadas or self.cancelado:
            return

        alvos_rede = self._filtrar_alvos_rede(selecionadas)
        if not alvos_rede:
            self.barra_progresso.setMaximum(1)
            self.barra_progresso.setValue(1)
            self.label_progresso.setText("Coleta concluída: nenhuma escalada pendente de busca.")
            self._definir_estado_botoes("concluido")
            return

        self.barra_progresso.setMaximum(len(alvos_rede))
        self.barra_progresso.setValue(0)
        self._definir_estado_botoes("coletando")

        alvos_roteador = construir_alvos_roteador_do_croqui(self.model.obter_croqui_readonly())
        worker = WorkerColetaBetas(
            escaladas=alvos_rede,
            extratores=self.extratores,
            alvos_roteador=alvos_roteador,
            parent=self,
        )
        self.worker_ativo = worker
        worker.progresso_alterado.connect(self._ao_progresso_worker)
        worker.concluido.connect(self._ao_concluir_worker)
        worker.start()

    def _ao_progresso_worker(self, idx: int, total: int, nome_escalada: str) -> None:
        self.label_progresso.setText(f"Coletando ({idx}/{total}): {nome_escalada}...")
        self.barra_progresso.setValue(idx)

    def _ao_concluir_worker(
        self,
        resultados_por_uid: list[tuple[str, list[beta_pb2.CandidatoMidiaBeta]]],
        foi_cancelado: bool,
    ) -> None:
        erro_fatal = self.worker_ativo.erro_fatal if self.worker_ativo is not None else None
        total_adicionados = self._aplicar_lote_coletado(resultados_por_uid)
        if erro_fatal is not None:
            self.label_progresso.setText(f"Erro na coleta: {erro_fatal}")
            self._definir_estado_botoes("pronto")
        elif not foi_cancelado and not self.cancelado:
            self.barra_progresso.setValue(self.barra_progresso.maximum())
            self.label_progresso.setText(
                f"Coleta concluída: {total_adicionados} novo(s) candidato(s) adicionado(s)."
            )
            self._definir_estado_botoes("concluido")
        else:
            self.label_progresso.setText(
                f"Coleta cancelada ({total_adicionados} candidato(s) parcial(is) preservado(s))."
            )
            self._definir_estado_botoes("pronto")
        if self.worker_ativo is not None:
            self.worker_ativo.deleteLater()
            self.worker_ativo = None

    def executar_coleta_sincrona(self) -> int:
        """
        Executa a coleta de forma síncrona (útil para testes diretos) reutilizando
        o mesmo WorkerColetaBetas e a mesma injeção atômica no CroquiController.
        """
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
            alvos_roteador=alvos_roteador,
        )
        resultados_capturados: list[list[tuple[str, list[beta_pb2.CandidatoMidiaBeta]]]] = []
        worker.progresso_alterado.connect(self._ao_progresso_worker)
        worker.concluido.connect(lambda lote, _canc: resultados_capturados.append(lote))
        worker.run()

        lote_final = resultados_capturados[0] if resultados_capturados else []
        total_adicionados = self._aplicar_lote_coletado(lote_final)
        if worker.erro_fatal is not None:
            self.label_progresso.setText(f"Erro na coleta: {worker.erro_fatal}")
            self._definir_estado_botoes("pronto")
            raise RuntimeError(worker.erro_fatal)
        if not self.cancelado:
            self.label_progresso.setText(
                f"Coleta concluída: {total_adicionados} novo(s) candidato(s) adicionado(s)."
            )
            self._definir_estado_botoes("concluido")
        return total_adicionados
