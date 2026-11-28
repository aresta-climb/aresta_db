# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Aba visual `Navegação` do Editor Aresta com canvas geográfico, camadas e diagnóstico."""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from aresta_api.proto.generated import croqui_pb2
from editor.controllers.navegacao_controller import NavegacaoController
from editor.core.provedor_tiles_satelite import ProvedorTilesSatelite
from editor.models.croqui_model import CroquiModel
from editor.views.canvas_geografico_navegacao import (
    CanvasGeograficoNavegacao,
    ModoFerramentaNavegacao,
)
from editor.views.dialogos.dialogo_wizard_integracao_gpx import DialogoWizardIntegracaoGpx
from geoespacial.cliente_overpass import ClienteOverpass
from geoespacial.cliente_terrarium import ClienteTerrarium
from geoespacial.deduplicador_gpx import EntradaArquivoGpx
from geoespacial.extrator_contexto_osm import (
    calcular_envelope_pico_e7,
    sincronizar_contexto_osm_pico,
)
from geoespacial.extrator_curvas_nivel import extrair_curvas_nivel
from geoespacial.transporte_http_streaming import ErroOperacaoGeoespacialCancelada
from geoespacial.validador_navegacao import validar_mapa_navegacao_pico


def coletar_pontos_referencia_pico_e7(
    pico: Any,
    mapa: croqui_pb2.MapaNavegacaoPico,
) -> list[tuple[int, int]]:
    """Reúne todos os pontos geográficos conhecidos do pico para calcular o envelope."""
    pts: list[tuple[int, int]] = []
    for tr in mapa.trechos:
        for p in tr.pontos:
            pts.append((int(p.latitude), int(p.longitude)))
    for est in mapa.estacionamentos:
        pts.append((int(est.localizacao.latitude), int(est.localizacao.longitude)))
    for dest in mapa.destinos:
        pts.append((int(dest.localizacao.latitude), int(dest.localizacao.longitude)))
    if not pts and pico.HasField("localizacao"):
        if pico.localizacao.latitude != 0 or pico.localizacao.longitude != 0:
            pts.append((int(pico.localizacao.latitude), int(pico.localizacao.longitude)))
    return pts


class WidgetEditorNavegacao(QWidget):
    """
    Visão principal da aba `Navegação` (`page:navegacao`), integrando canvas Web Mercator,
    download assíncrono de OSM + relevo `AWS Terrarium z=14`, camada opcional de satélite BYOK,
    fila de resolução de conflitos de waypoints e diagnóstico de setores conectados/ilhados.
    """

    sincronizacao_concluida = Signal()
    sincronizacao_falhou = Signal(str)
    _sinal_progresso_interno = Signal(str, int)
    _sinal_sucesso_interno = Signal(object, object)
    _sinal_erro_interno = Signal(str)

    def __init__(
        self,
        model: CroquiModel,
        undo_stack: Any,
        *,
        cliente_overpass: Any = None,
        cliente_terrarium: Any = None,
        provedor_satelite: Any = None,
        solicitador_chave_satelite: Callable[[], str] | None = None,
        margem_metros_base: float = 1800.0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.model = model
        self.undo_stack = undo_stack
        self.controller = NavegacaoController(model, undo_stack)
        self._cliente_overpass = cliente_overpass or ClienteOverpass()
        self._cliente_terrarium = cliente_terrarium or ClienteTerrarium()
        self._provedor_satelite = provedor_satelite or ProvedorTilesSatelite(parent=self)
        self._solicitador_chave = solicitador_chave_satelite
        self._margem_metros_base = margem_metros_base
        self._indice_pico = 0
        self._cancelar_sync = False
        self._thread_sync: threading.Thread | None = None
        self._conflitos_atuais: list[tuple[str, int, Any]] = []

        self._sinal_progresso_interno.connect(self._atualizar_progresso_ui)
        self._sinal_sucesso_interno.connect(self._finalizar_sincronizacao_com_sucesso)
        self._sinal_erro_interno.connect(self._finalizar_sincronizacao_com_erro)

        self._montar_interface()
        self.model.dado_alterado.connect(self._recarregar_paineis)
        self.model.oneof_alterado.connect(self._recarregar_paineis)
        self.model.repeated_adicionado.connect(self._recarregar_picos_e_paineis)
        self.model.repeated_removido.connect(self._recarregar_picos_e_paineis)
        self._recarregar_picos_e_paineis()

    def _montar_interface(self) -> None:
        layout_raiz = QVBoxLayout(self)
        layout_raiz.setContentsMargins(6, 6, 6, 6)

        barra = QHBoxLayout()
        self.combo_pico = QComboBox()
        self.btn_importar_gpx = QPushButton("Importar GPX...")
        self.btn_sincronizar_base = QPushButton("Baixar Base OSM + Relevo")
        self.btn_cancelar_sync = QPushButton("Cancelar")
        self.btn_cancelar_sync.setVisible(False)

        self.btn_ferramenta_selecionar = QPushButton("Selecionar")
        self.btn_ferramenta_desenhar = QPushButton("Desenhar Trilha")
        self.btn_ferramenta_tesoura = QPushButton("Tesoura")
        self.btn_juntar_trechos = QPushButton("Juntar Trechos")
        self.btn_add_estacionamento = QPushButton("+ Estacionamento")
        self.btn_add_marco = QPushButton("+ Marco")

        self.chk_camada_osm = QCheckBox("Base OSM")
        self.chk_camada_osm.setChecked(True)
        self.chk_camada_curvas = QCheckBox("Curvas 10m/50m")
        self.chk_camada_curvas.setChecked(True)
        self.chk_camada_satelite = QCheckBox("Satélite Online")

        for w in (
            self.combo_pico,
            self.btn_importar_gpx,
            self.btn_sincronizar_base,
            self.btn_cancelar_sync,
            self.btn_ferramenta_selecionar,
            self.btn_ferramenta_desenhar,
            self.btn_ferramenta_tesoura,
            self.btn_juntar_trechos,
            self.btn_add_estacionamento,
            self.btn_add_marco,
            self.chk_camada_osm,
            self.chk_camada_curvas,
            self.chk_camada_satelite,
        ):
            barra.addWidget(w)
        barra.addStretch()
        layout_raiz.addLayout(barra)

        linha_prog = QHBoxLayout()
        self.rotulo_progresso = QLabel("")
        self.barra_progresso = QProgressBar()
        self.barra_progresso.setRange(0, 100)
        self.barra_progresso.setVisible(False)
        linha_prog.addWidget(self.rotulo_progresso, stretch=1)
        linha_prog.addWidget(self.barra_progresso)
        layout_raiz.addLayout(linha_prog)

        divisor = QSplitter(Qt.Orientation.Horizontal, self)
        self.canvas = CanvasGeograficoNavegacao(self.controller, indice_pico=0, parent=self)
        self.canvas.definir_provedor_satelite(self._provedor_satelite)
        divisor.addWidget(self.canvas)

        lateral = QWidget()
        layout_lat = QVBoxLayout(lateral)
        layout_lat.setContentsMargins(4, 0, 0, 0)

        # 1. Diagnóstico de setores e grupos
        grupo_setores = QGroupBox("Setores e Grupos (Conectividade)")
        v_set = QVBoxLayout(grupo_setores)
        self.lista_setores = QListWidget()
        v_set.addWidget(self.lista_setores)
        layout_lat.addWidget(grupo_setores)

        # 2. Fila de conflitos de waypoints (resolução em ponto único)
        grupo_conf = QGroupBox("Conflitos de Waypoints")
        v_conf = QVBoxLayout(grupo_conf)
        self.lista_conflitos = QListWidget()
        self.combo_variantes_conflito = QComboBox()
        self.campo_conflito_titulo = QLineEdit()
        self.campo_conflito_descricao = QPlainTextEdit()
        self.campo_conflito_descricao.setMaximumHeight(65)
        self.btn_consolidar_conflito = QPushButton("Consolidar Ponto Único")
        v_conf.addWidget(self.lista_conflitos)
        v_conf.addWidget(self.combo_variantes_conflito)
        v_conf.addWidget(self.campo_conflito_titulo)
        v_conf.addWidget(self.campo_conflito_descricao)
        v_conf.addWidget(self.btn_consolidar_conflito)
        layout_lat.addWidget(grupo_conf)

        # 3. Inspetor de trecho selecionado
        grupo_insp = QGroupBox("Inspetor do Trecho Selecionado")
        form_insp = QFormLayout(grupo_insp)
        self.campo_inspetor_nome = QLineEdit()
        self.combo_inspetor_modalidade = QComboBox()
        for val_enum in croqui_pb2.ModalidadeTrecho.Enum.values():
            if val_enum != croqui_pb2.ModalidadeTrecho.INDEFINIDO:
                self.combo_inspetor_modalidade.addItem(
                    croqui_pb2.ModalidadeTrecho.Enum.Name(val_enum),
                    int(val_enum),
                )
        self.combo_inspetor_sentido = QComboBox()
        self.combo_inspetor_sentido.addItem(
            "Bidirecional", int(croqui_pb2.SentidoTrecho.BIDIRECIONAL)
        )
        self.combo_inspetor_sentido.addItem(
            "Unidirecional (Origem -> Destino)",
            int(croqui_pb2.SentidoTrecho.APENAS_ORIGEM_DESTINO),
        )
        self.chk_inspetor_ocultar_osm = QCheckBox("Ocultar na exportação OSM")
        self.btn_inverter_trecho = QPushButton("Inverter Sentido")
        self.btn_aplicar_inspetor = QPushButton("Aplicar ao Trecho")
        form_insp.addRow("Nome:", self.campo_inspetor_nome)
        form_insp.addRow("Modalidade:", self.combo_inspetor_modalidade)
        form_insp.addRow("Sentido:", self.combo_inspetor_sentido)
        form_insp.addRow("", self.chk_inspetor_ocultar_osm)
        form_insp.addRow(self.btn_inverter_trecho, self.btn_aplicar_inspetor)
        layout_lat.addWidget(grupo_insp)

        divisor.addWidget(lateral)
        divisor.setStretchFactor(0, 3)
        divisor.setStretchFactor(1, 1)
        layout_raiz.addWidget(divisor, stretch=1)

        # Conexões de eventos
        self.combo_pico.currentIndexChanged.connect(self._ao_trocar_pico)
        self.btn_importar_gpx.clicked.connect(self._abrir_dialogo_arquivos_gpx)
        self.btn_sincronizar_base.clicked.connect(self.iniciar_sincronizacao_base)
        self.btn_cancelar_sync.clicked.connect(self.solicitar_cancelamento_sincronizacao)

        self.btn_ferramenta_selecionar.clicked.connect(
            lambda: self.canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.SELECIONAR_MOVER)
        )
        self.btn_ferramenta_desenhar.clicked.connect(
            lambda: self.canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.DESENHAR_TRILHA)
        )
        self.btn_ferramenta_tesoura.clicked.connect(
            lambda: self.canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.DIVIDIR_TESOURA)
        )
        self.btn_juntar_trechos.clicked.connect(self._juntar_trechos_selecionados)
        self.btn_add_estacionamento.clicked.connect(
            lambda: self.canvas.definir_modo_ferramenta(
                ModoFerramentaNavegacao.ADICIONAR_ESTACIONAMENTO
            )
        )
        self.btn_add_marco.clicked.connect(
            lambda: self.canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.ADICIONAR_MARCO)
        )

        self.chk_camada_osm.toggled.connect(
            lambda ativo: self.canvas.definir_visibilidade_camadas(osm=ativo)
        )
        self.chk_camada_curvas.toggled.connect(
            lambda ativo: self.canvas.definir_visibilidade_camadas(curvas=ativo)
        )
        self.chk_camada_satelite.toggled.connect(self._ao_alternar_satelite)

        self.lista_setores.itemClicked.connect(self._ao_clicar_setor)
        self.lista_conflitos.currentRowChanged.connect(self._ao_selecionar_conflito)
        self.combo_variantes_conflito.currentIndexChanged.connect(self._ao_escolher_variante)
        self.btn_consolidar_conflito.clicked.connect(self._consolidar_conflito_selecionado)
        self.canvas.selecao_alterada.connect(self._atualizar_inspetor_selecao)
        self.btn_aplicar_inspetor.clicked.connect(self._aplicar_edicao_inspetor)
        self.btn_inverter_trecho.clicked.connect(self._inverter_trecho_selecionado)

    def _recarregar_picos_e_paineis(self, *_args: Any) -> None:
        croqui = self.model.obter_croqui_readonly()
        self.combo_pico.blockSignals(True)
        self.combo_pico.clear()
        for idx, p in enumerate(croqui.picos):
            self.combo_pico.addItem(p.nome or f"Pico {idx + 1}", idx)
        if 0 <= self._indice_pico < len(croqui.picos):
            self.combo_pico.setCurrentIndex(self._indice_pico)
        self.combo_pico.setVisible(len(croqui.picos) > 1)
        self.combo_pico.blockSignals(False)
        self._recarregar_paineis()

    def _ao_trocar_pico(self, novo_idx: int) -> None:
        if novo_idx >= 0:
            self._indice_pico = novo_idx
            self.canvas.definir_indice_pico(novo_idx)
            self._recarregar_paineis()

    def _recarregar_paineis(self, *_args: Any) -> None:
        croqui = self.model.obter_croqui_readonly()
        if not croqui.picos:
            return
        mapa = self.controller.obter_mapa_navegacao(self._indice_pico)
        entidades = self.controller.listar_entidades_catalogo_pico(self._indice_pico)
        uids_sg = [uid for uid, _, tipo in entidades if tipo in ("grupo", "setor")]
        relatorio = validar_mapa_navegacao_pico(mapa, uids_entidades_esperadas=uids_sg)

        # Popula lista de setores/grupos
        self.lista_setores.clear()
        for uid, nome, tipo in entidades:
            if tipo not in ("grupo", "setor"):
                continue
            if uid in relatorio.destinos_conectados_uids:
                status = "Conectado"
            elif uid in relatorio.destinos_ilhados_uids:
                status = "Ilhado"
            else:
                status = "Sem Destino"
            item = QListWidgetItem(f"[{status}] {nome}")
            item.setData(Qt.ItemDataRole.UserRole, uid)
            self.lista_setores.addItem(item)

        # Popula fila de conflitos abertos
        self._conflitos_atuais.clear()
        self.lista_conflitos.blockSignals(True)
        self.lista_conflitos.clear()
        for idx_m, m in enumerate(mapa.marcos):
            if len(m.variantes_conflito) > 0:
                self._conflitos_atuais.append(("marco", idx_m, m))
                self.lista_conflitos.addItem(
                    f"Marco: {m.titulo} ({len(m.variantes_conflito)} variantes)"
                )
        for idx_d, d in enumerate(mapa.destinos):
            if len(d.variantes_conflito) > 0:
                self._conflitos_atuais.append(("destino", idx_d, d))
                self.lista_conflitos.addItem(
                    f"Destino: {d.alvo_uid} ({len(d.variantes_conflito)} variantes)"
                )
        self.lista_conflitos.blockSignals(False)
        if self._conflitos_atuais:
            self.lista_conflitos.setCurrentRow(0)
            self._ao_selecionar_conflito(0)
        else:
            self.combo_variantes_conflito.clear()
            self.campo_conflito_titulo.clear()
            self.campo_conflito_descricao.clear()

        self._atualizar_inspetor_selecao()

    def _ao_clicar_setor(self, item: QListWidgetItem) -> None:
        uid = str(item.data(Qt.ItemDataRole.UserRole) or "")
        mapa = self.controller.obter_mapa_navegacao(self._indice_pico)
        for dest in mapa.destinos:
            if dest.alvo_uid == uid:
                self.canvas.centralizar_em_e7(dest.localizacao.latitude, dest.localizacao.longitude)
                return
        self.canvas.preparar_adicao_destino(uid)

    def _ao_selecionar_conflito(self, linha: int) -> None:
        if linha < 0 or linha >= len(self._conflitos_atuais):
            return
        cat, _idx, obj = self._conflitos_atuais[linha]
        self.combo_variantes_conflito.blockSignals(True)
        self.combo_variantes_conflito.clear()
        for vc in obj.variantes_conflito:
            self.combo_variantes_conflito.addItem(f"{vc.arquivo_origem}: {vc.titulo}")
        self.combo_variantes_conflito.blockSignals(False)
        if cat == "marco":
            self.campo_conflito_titulo.setText(obj.titulo)
            self.campo_conflito_descricao.setPlainText(obj.descricao)
        self.canvas.centralizar_em_e7(obj.localizacao.latitude, obj.localizacao.longitude)

    def _ao_escolher_variante(self, idx_var: int) -> None:
        linha = self.lista_conflitos.currentRow()
        if 0 <= linha < len(self._conflitos_atuais):
            _cat, _idx, obj = self._conflitos_atuais[linha]
            if 0 <= idx_var < len(obj.variantes_conflito):
                vc = obj.variantes_conflito[idx_var]
                self.campo_conflito_titulo.setText(vc.titulo)
                self.campo_conflito_descricao.setPlainText(vc.descricao)

    def _consolidar_conflito_selecionado(self) -> None:
        linha = self.lista_conflitos.currentRow()
        if linha < 0 or linha >= len(self._conflitos_atuais):
            return
        cat, idx_ponto, _obj = self._conflitos_atuais[linha]
        self.controller.resolver_conflito_waypoint(
            self._indice_pico,
            cat,
            idx_ponto,
            titulo=self.campo_conflito_titulo.text().strip(),
            descricao=self.campo_conflito_descricao.toPlainText().strip(),
        )

    def _ao_alternar_satelite(self, ativado: bool) -> None:
        if ativado and not self._provedor_satelite.possui_chave_configurada():
            chave = (
                self._solicitador_chave()
                if self._solicitador_chave is not None
                else self._solicitar_chave_satelite_dialogo()
            )
            if not chave.strip():
                self.chk_camada_satelite.blockSignals(True)
                self.chk_camada_satelite.setChecked(False)
                self.chk_camada_satelite.blockSignals(False)
                return
            self._provedor_satelite.definir_credencial_usuario(chave.strip())
        self.canvas.definir_visibilidade_camadas(satelite=ativado)

    def _solicitar_chave_satelite_dialogo(self) -> str:  # pragma: no cover
        chave, ok = QInputDialog.getText(
            self,
            "Chave Pessoal Azure Maps (Bing Aerial)",
            "Informe sua chave individual do Azure Maps (salva apenas localmente no seu computador):",
        )
        return chave if ok else ""

    def _abrir_dialogo_arquivos_gpx(self) -> None:  # pragma: no cover
        arquivos, _ = QFileDialog.getOpenFileNames(
            self,
            "Selecionar arquivos GPX",
            "",
            "Arquivos GPX (*.gpx)",
        )
        if arquivos:
            self.importar_arquivos_gpx([Path(a) for a in arquivos])

    def importar_arquivos_gpx(
        self,
        caminhos: Sequence[Path],
        *,
        executor_dialogo: Callable[[DialogoWizardIntegracaoGpx], bool] | None = None,
    ) -> bool:
        """Abre o Wizard de *staging* para os `.gpx` informados e comita em 1 `QUndoCommand`."""
        entradas = [EntradaArquivoGpx(c.name, c.read_bytes()) for c in caminhos]
        mapa_atual = self.controller.obter_mapa_navegacao(self._indice_pico)
        entidades = self.controller.listar_entidades_catalogo_pico(self._indice_pico)

        wizard = DialogoWizardIntegracaoGpx(
            arquivos_gpx=entradas,
            mapa_existente=mapa_atual,
            entidades_catalogo=entidades,
            provedor_satelite=self._provedor_satelite,
            parent=self,
        )
        aceito = (
            executor_dialogo(wizard)
            if executor_dialogo is not None
            else (wizard.exec() == DialogoWizardIntegracaoGpx.DialogCode.Accepted)  # pragma: no cover
        )
        integrado = wizard.obter_mapa_final_integrado() if aceito else None
        if integrado is None:
            return False
        self.controller.integrar_mapa_proposto(self._indice_pico, integrado)
        self.canvas.enquadrar_tudo()
        return True

    def iniciar_sincronizacao_base(self) -> None:
        """Executa o download de OSM + relevo `AWS Terrarium z=14` em thread de background."""
        if self._thread_sync is not None and self._thread_sync.is_alive():
            return
        croqui = self.model.obter_croqui_readonly()
        pico = croqui.picos[self._indice_pico]
        mapa = self.controller.obter_mapa_navegacao(self._indice_pico)
        pts = coletar_pontos_referencia_pico_e7(pico, mapa)
        if not pts:
            self.sincronizacao_falhou.emit(
                "Adicione uma trilha, estacionamento ou localização no pico antes de baixar a base."
            )
            return

        self._cancelar_sync = False
        self.barra_progresso.setValue(0)
        self.barra_progresso.setVisible(True)
        self.btn_cancelar_sync.setVisible(True)
        self.btn_sincronizar_base.setEnabled(False)

        envelope = calcular_envelope_pico_e7(pts, margem_metros=self._margem_metros_base)

        def _executar_worker() -> None:
            try:
                lineares, poligonos = sincronizar_contexto_osm_pico(
                    envelope,
                    self._cliente_overpass,
                    ao_progresso=lambda msg, pct: self._sinal_progresso_interno.emit(msg, pct),
                    verificador_cancelamento=lambda: self._cancelar_sync,
                )
                grade = self._cliente_terrarium.baixar_grade_elevacao(
                    envelope,
                    ao_progresso=lambda msg, pct: self._sinal_progresso_interno.emit(msg, pct),
                    verificador_cancelamento=lambda: self._cancelar_sync,
                )
                curvas = extrair_curvas_nivel(grade, envelope)
                base_pb = croqui_pb2.BaseContextoVetorial(versao=1)
                base_pb.envelope.CopyFrom(envelope)
                base_pb.feicoes_lineares.extend(lineares)
                base_pb.poligonos.extend(poligonos)
                base_pb.curvas_nivel.extend(curvas)
                self._sinal_sucesso_interno.emit(base_pb, grade.amostrar_cota_metros)
            except ErroOperacaoGeoespacialCancelada:
                self._sinal_erro_interno.emit("Sincronização cancelada pelo usuário.")
            except Exception as erro:
                self._sinal_erro_interno.emit(str(erro))

        self._thread_sync = threading.Thread(target=_executar_worker, daemon=True)
        self._thread_sync.start()

    def solicitar_cancelamento_sincronizacao(self) -> None:
        self._cancelar_sync = True

    def _atualizar_progresso_ui(self, mensagem: str, percentual: int) -> None:
        self.rotulo_progresso.setText(mensagem)
        self.barra_progresso.setValue(percentual)

    def _finalizar_sincronizacao_com_sucesso(
        self,
        base_pb: croqui_pb2.BaseContextoVetorial,
        amostrador_cota: Callable[[float, float], float],
    ) -> None:
        self.barra_progresso.setVisible(False)
        self.btn_cancelar_sync.setVisible(False)
        self.btn_sincronizar_base.setEnabled(True)
        self.rotulo_progresso.setText("Base OSM e relevo Terrarium sincronizados.")
        self.controller.aplicar_base_vetorial_sincronizada(
            self._indice_pico,
            base_pb,
            amostrador_cota=amostrador_cota,
        )
        self.sincronizacao_concluida.emit()

    def _finalizar_sincronizacao_com_erro(self, mensagem: str) -> None:
        self.barra_progresso.setVisible(False)
        self.btn_cancelar_sync.setVisible(False)
        self.btn_sincronizar_base.setEnabled(True)
        self.rotulo_progresso.setText(mensagem)
        self.sincronizacao_falhou.emit(mensagem)

    def _juntar_trechos_selecionados(self) -> None:
        selecionados = sorted(self.canvas.trechos_selecionados)
        if len(selecionados) == 2:
            novo_idx = self.controller.juntar_trechos(
                self._indice_pico, selecionados[0], selecionados[1]
            )
            self.canvas.selecionar_trechos([novo_idx])

    def _atualizar_inspetor_selecao(self) -> None:
        mapa = self.controller.obter_mapa_navegacao(self._indice_pico)
        selecionados = sorted(self.canvas.trechos_selecionados)
        habilitado = len(selecionados) == 1 and selecionados[0] < len(mapa.trechos)
        self.campo_inspetor_nome.setEnabled(habilitado)
        self.combo_inspetor_modalidade.setEnabled(habilitado)
        self.combo_inspetor_sentido.setEnabled(habilitado)
        self.chk_inspetor_ocultar_osm.setEnabled(habilitado)
        self.btn_aplicar_inspetor.setEnabled(habilitado)
        self.btn_inverter_trecho.setEnabled(habilitado)
        if habilitado:
            tr = mapa.trechos[selecionados[0]]
            self.campo_inspetor_nome.setText(tr.nome)
            idx_mod = self.combo_inspetor_modalidade.findData(int(tr.modalidade))
            if idx_mod >= 0:
                self.combo_inspetor_modalidade.setCurrentIndex(idx_mod)
            idx_sent = self.combo_inspetor_sentido.findData(int(tr.sentido))
            if idx_sent >= 0:
                self.combo_inspetor_sentido.setCurrentIndex(idx_sent)
            self.chk_inspetor_ocultar_osm.setChecked(bool(tr.ocultar_exportacao_osm))

    def _aplicar_edicao_inspetor(self) -> None:
        selecionados = sorted(self.canvas.trechos_selecionados)
        if len(selecionados) == 1:
            self.controller.alterar_propriedades_trecho(
                self._indice_pico,
                selecionados[0],
                nome=self.campo_inspetor_nome.text().strip(),
                modalidade=int(self.combo_inspetor_modalidade.currentData()),
                sentido=int(self.combo_inspetor_sentido.currentData()),
                ocultar_exportacao_osm=self.chk_inspetor_ocultar_osm.isChecked(),
            )

    def _inverter_trecho_selecionado(self) -> None:
        selecionados = sorted(self.canvas.trechos_selecionados)
        if len(selecionados) == 1:
            self.controller.alterar_propriedades_trecho(
                self._indice_pico,
                selecionados[0],
                inverter_pontos=True,
            )

    def aplicar_contexto(self, uri_contexto: str) -> None:
        """Foca no pico referenciado por `page:navegacao/pico:<idx>`."""
        if "pico:" in uri_contexto:
            sufixo = uri_contexto.split("pico:", 1)[1].split("/", 1)[0]
            if sufixo.isdigit():
                idx = int(sufixo)
                if 0 <= idx < self.combo_pico.count():
                    self.combo_pico.setCurrentIndex(idx)
                    self._ao_trocar_pico(idx)

    def encerrar_recursos(self) -> None:
        """Cancela tarefas assíncronas em andamento de forma cooperativa."""
        self._cancelar_sync = True
        if self._thread_sync is not None and self._thread_sync.is_alive():
            self._thread_sync.join(timeout=2.0)
        self._provedor_satelite.encerrar()
