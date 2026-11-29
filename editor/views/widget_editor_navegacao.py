# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Widget principal da aba `Navegação` do Editor Aresta.

Reúne em layout enxuto de 2 colunas:
- Coluna esquerda ampla (~78%): `CanvasGeograficoNavegacao` com trilhas em Spline Catmull-Rom,
  camadas OSM, curvas 10m/50m, satélite Azure Maps (Bing Aerial), menus de contexto e decluttering.
- Coluna direita única rolável com 3 sanfonas reativas (`SecaoExpansivelPainel`) que ficam
  fechadas (`▶`) quando zeradas/concluídas e abrem automaticamente (`▼`) sob pendência ou seleção:
  1. `Conflitos de Waypoint`
  2. `Inspetor da Seleção` (multi-tipo: Trecho, Destino, Estacionamento, Marco e seleção múltipla)
  3. `Setores e Grupos do Pico`
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QUndoStack
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QStackedWidget,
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
from editor.views.componentes.secao_expansivel_painel import SecaoExpansivelPainel
from editor.views.dialogos.dialogo_chave_satelite import DialogoConfigurarSateliteAzure
from editor.views.dialogos.dialogo_progresso_base_navegacao import (
    DialogoProgressoBaseNavegacao,
)
from editor.views.dialogos.dialogo_wizard_integracao_gpx import (
    DialogoWizardIntegracaoGpx,
)
from geoespacial.cliente_overpass import ClienteOverpass
from geoespacial.cliente_terrarium import ClienteTerrarium
from geoespacial.deduplicador_gpx import EntradaArquivoGpx
from geoespacial.validador_navegacao import validar_mapa_navegacao_pico


def _executar_dialogo_modal_padrao(dlg: QDialog) -> bool:
    return bool(dlg.exec() == QDialog.DialogCode.Accepted)


def _executar_dialogo_progresso_padrao(dlg: DialogoProgressoBaseNavegacao) -> bool:
    return bool(dlg.executar_em_background() == QDialog.DialogCode.Accepted)


def _notificar_aviso_padrao(parent: QWidget, mensagem: str) -> None:
    QMessageBox.warning(parent, "Base de Navegação", mensagem)


def coletar_pontos_referencia_pico_e7(
    pico: Any,
    mapa: croqui_pb2.MapaNavegacaoPico,
) -> list[tuple[int, int]]:
    """Extrai todas as coordenadas `E7` conhecidas do `Pico` e de seu `MapaNavegacaoPico`."""
    pts: list[tuple[int, int]] = []
    if pico.HasField("localizacao") and (
        pico.localizacao.latitude != 0 or pico.localizacao.longitude != 0
    ):
        pts.append((int(pico.localizacao.latitude), int(pico.localizacao.longitude)))
    for tr in mapa.trechos:
        for p in tr.pontos:
            pts.append((int(p.latitude), int(p.longitude)))
    for est in mapa.estacionamentos:
        pts.append((int(est.localizacao.latitude), int(est.localizacao.longitude)))
    for dest in mapa.destinos:
        pts.append((int(dest.localizacao.latitude), int(dest.localizacao.longitude)))
    return pts


class WidgetEditorNavegacao(QWidget):
    """Editor geográfico completo da malha de aproximação, rapéis e retornos do Pico."""

    sincronizacao_concluida = Signal()
    sincronizacao_falhou = Signal(str)

    def __init__(
        self,
        model: CroquiModel,
        undo_stack: QUndoStack,
        *,
        cliente_overpass: ClienteOverpass | None = None,
        cliente_terrarium: ClienteTerrarium | None = None,
        provedor_satelite: Any | None = None,
        executor_dialogo_satelite: Callable[[DialogoConfigurarSateliteAzure], bool]
        | None = None,
        executor_dialogo_progresso: Callable[[DialogoProgressoBaseNavegacao], bool]
        | None = None,
        notificador_aviso: Callable[[str], None] | None = None,
        margem_metros_base: float = 1800.0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.model = model
        self.undo_stack = undo_stack
        self.controller = NavegacaoController(model, undo_stack)

        self._cliente_overpass = cliente_overpass or ClienteOverpass()
        self._cliente_terrarium = cliente_terrarium or ClienteTerrarium()
        self._provedor_satelite = (
            provedor_satelite
            if provedor_satelite is not None
            else ProvedorTilesSatelite(parent=self)
        )
        self._executor_dialogo_satelite: Callable[
            [DialogoConfigurarSateliteAzure], bool
        ] = executor_dialogo_satelite or _executar_dialogo_modal_padrao
        self._executor_dialogo_progresso: Callable[
            [DialogoProgressoBaseNavegacao], bool
        ] = executor_dialogo_progresso or _executar_dialogo_progresso_padrao
        self._notificador_aviso: Callable[[str], None] = notificador_aviso or (
            lambda msg: _notificar_aviso_padrao(self, msg)
        )
        self._margem_metros_base = float(margem_metros_base)
        self.ultimo_dialogo_progresso: DialogoProgressoBaseNavegacao | None = None
        self.canvas: CanvasGeograficoNavegacao

        self._construir_ui()
        self.model.dado_alterado.connect(self._ao_alterar_modelo)
        self.model.oneof_alterado.connect(self._ao_alterar_modelo)
        self.model.repeated_adicionado.connect(self._ao_alterar_modelo)
        self.model.repeated_removido.connect(self._ao_alterar_modelo)
        self._popular_seletor_picos()
        self._recarregar_paineis()

    def _ao_alterar_modelo(self, *_args: object) -> None:
        self._recarregar_paineis()

    def _construir_ui(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(8, 8, 8, 8)
        raiz.setSpacing(6)

        barra_topo = QHBoxLayout()
        barra_topo.addWidget(QLabel("<b>Pico:</b>"))
        self.combo_pico = QComboBox()
        self.combo_pico.currentIndexChanged.connect(self._ao_trocar_pico)
        barra_topo.addWidget(self.combo_pico)

        self.btn_importar_gpx = QPushButton("Importar GPX...")
        self.btn_importar_gpx.clicked.connect(self._abrir_seletor_importacao_gpx)
        barra_topo.addWidget(self.btn_importar_gpx)

        self.btn_sincronizar_base = QPushButton("Baixar Base OSM + Relevo")
        self.btn_sincronizar_base.setToolTip(
            "Abre o diálogo de download das estradas/rios do OpenStreetMap e curvas de nível Terrarium"
        )
        self.btn_sincronizar_base.clicked.connect(self.iniciar_sincronizacao_base)
        barra_topo.addWidget(self.btn_sincronizar_base)

        barra_topo.addSpacing(12)
        self.chk_camada_osm = QCheckBox("OSM")
        self.chk_camada_osm.setChecked(True)
        self.chk_camada_osm.toggled.connect(self._atualizar_camadas_canvas)
        barra_topo.addWidget(self.chk_camada_osm)

        self.chk_camada_curvas = QCheckBox("Curvas 10m/50m")
        self.chk_camada_curvas.setChecked(True)
        self.chk_camada_curvas.toggled.connect(self._atualizar_camadas_canvas)
        barra_topo.addWidget(self.chk_camada_curvas)

        self.chk_camada_satelite = QCheckBox("Satélite Online")
        self.chk_camada_satelite.setChecked(False)
        self.chk_camada_satelite.setToolTip(
            "Exibe fotos aéreas do Azure Maps (Bing Aerial) usando sua chave gratuita individual"
        )
        self.chk_camada_satelite.toggled.connect(self._ao_alternar_satelite)
        barra_topo.addWidget(self.chk_camada_satelite)

        self.btn_configurar_satelite = QPushButton("🔑")
        self.btn_configurar_satelite.setFixedWidth(30)
        self.btn_configurar_satelite.setToolTip(
            "Instruções e configuração da chave da conta Azure Maps (Satélite Online)"
        )
        self.btn_configurar_satelite.clicked.connect(
            lambda: self.configurar_chave_satelite()
        )
        barra_topo.addWidget(self.btn_configurar_satelite)

        barra_topo.addStretch()
        raiz.addLayout(barra_topo)

        barra_ferramentas = QHBoxLayout()
        self.btn_ferramenta_selecionar = QPushButton("Selecionar / Mover")
        self.btn_ferramenta_selecionar.setToolTip(
            "Arraste o fundo vazio para mover o mapa, clique em pinos/rótulos/splines "
            "ou use botão direito para abrir o menu contextual"
        )
        self.btn_ferramenta_selecionar.clicked.connect(
            lambda: self.canvas.definir_modo_ferramenta(
                ModoFerramentaNavegacao.SELECIONAR_MOVER
            )
        )
        barra_ferramentas.addWidget(self.btn_ferramenta_selecionar)

        self.btn_ferramenta_desenhar = QPushButton("Desenhar Trilha")
        self.btn_ferramenta_desenhar.clicked.connect(
            lambda: self.canvas.definir_modo_ferramenta(
                ModoFerramentaNavegacao.DESENHAR_TRILHA
            )
        )
        barra_ferramentas.addWidget(self.btn_ferramenta_desenhar)

        self.btn_finalizar_desenho = QPushButton("Concluir Desenho")
        self.btn_finalizar_desenho.clicked.connect(
            lambda: self.canvas.finalizar_desenho_trilha()
        )
        barra_ferramentas.addWidget(self.btn_finalizar_desenho)

        self.btn_ferramenta_tesoura = QPushButton("Dividir (Tesoura)")
        self.btn_ferramenta_tesoura.clicked.connect(
            lambda: self.canvas.definir_modo_ferramenta(
                ModoFerramentaNavegacao.DIVIDIR_TESOURA
            )
        )
        barra_ferramentas.addWidget(self.btn_ferramenta_tesoura)

        self.btn_juntar_trechos = QPushButton("Juntar 2 Trechos")
        self.btn_juntar_trechos.clicked.connect(self._juntar_trechos_selecionados)
        barra_ferramentas.addWidget(self.btn_juntar_trechos)

        self.btn_add_estacionamento = QPushButton("+ Estacionamento")
        self.btn_add_estacionamento.clicked.connect(
            lambda: self.canvas.definir_modo_ferramenta(
                ModoFerramentaNavegacao.ADICIONAR_ESTACIONAMENTO
            )
        )
        barra_ferramentas.addWidget(self.btn_add_estacionamento)

        self.btn_add_marco = QPushButton("+ Marco")
        self.btn_add_marco.clicked.connect(
            lambda: self.canvas.definir_modo_ferramenta(
                ModoFerramentaNavegacao.ADICIONAR_MARCO
            )
        )
        barra_ferramentas.addWidget(self.btn_add_marco)

        self.btn_excluir_selecao = QPushButton("Excluir Seleção")
        self.btn_excluir_selecao.clicked.connect(
            lambda: self.canvas.excluir_selecao_atual()
        )
        barra_ferramentas.addWidget(self.btn_excluir_selecao)

        self.btn_enquadrar = QPushButton("Enquadrar")
        self.btn_enquadrar.clicked.connect(lambda: self.canvas.enquadrar_tudo())
        barra_ferramentas.addWidget(self.btn_enquadrar)

        barra_ferramentas.addStretch()
        raiz.addLayout(barra_ferramentas)

        self.divisor_principal = QSplitter(Qt.Orientation.Horizontal)

        self.canvas = CanvasGeograficoNavegacao(
            self.controller, indice_pico=0, parent=self
        )
        self.canvas.definir_provedor_satelite(self._provedor_satelite)
        self.canvas.selecao_alterada.connect(self._atualizar_inspetor_selecao)
        self.divisor_principal.addWidget(self.canvas)

        area_rolagem_dir = QScrollArea()
        area_rolagem_dir.setWidgetResizable(True)
        area_rolagem_dir.setFrameShape(QFrame.Shape.NoFrame)
        area_rolagem_dir.setMinimumWidth(295)
        area_rolagem_dir.setMaximumWidth(410)

        conteudo_dir = QWidget()
        lay_dir = QVBoxLayout(conteudo_dir)
        lay_dir.setContentsMargins(4, 0, 0, 0)
        lay_dir.setSpacing(8)

        # Sanfona 1: Conflitos de Waypoint
        self.secao_conflitos = SecaoExpansivelPainel("Conflitos de Waypoint")
        corpo_conf = QWidget()
        lay_conf = QVBoxLayout(corpo_conf)
        lay_conf.setContentsMargins(0, 0, 0, 0)
        lay_conf.setSpacing(5)
        self.lista_conflitos = QListWidget()
        self.lista_conflitos.setMaximumHeight(120)
        self.lista_conflitos.currentRowChanged.connect(self._ao_selecionar_conflito)
        lay_conf.addWidget(self.lista_conflitos)

        self.combo_variantes_conflito = QComboBox()
        self.combo_variantes_conflito.currentIndexChanged.connect(
            self._ao_trocar_variante_conflito
        )
        lay_conf.addWidget(self.combo_variantes_conflito)

        self.campo_conflito_titulo = QLineEdit()
        self.campo_conflito_titulo.setPlaceholderText("Título consolidado")
        lay_conf.addWidget(self.campo_conflito_titulo)

        self.campo_conflito_descricao = QPlainTextEdit()
        self.campo_conflito_descricao.setPlaceholderText("Descrição consolidada")
        self.campo_conflito_descricao.setMaximumHeight(68)
        lay_conf.addWidget(self.campo_conflito_descricao)

        self.btn_consolidar_conflito = QPushButton("Consolidar Ponto Único")
        self.btn_consolidar_conflito.clicked.connect(
            self._consolidar_conflito_selecionado
        )
        lay_conf.addWidget(self.btn_consolidar_conflito)
        self.secao_conflitos.definir_widget_conteudo(corpo_conf)
        lay_dir.addWidget(self.secao_conflitos)

        # Sanfona 2: Inspetor da Seleção (multi-tipo)
        self.secao_inspetor = SecaoExpansivelPainel("Inspetor da Seleção")
        self.pilha_inspetor = QStackedWidget()
        self._construir_paginas_inspetor()
        self.secao_inspetor.definir_widget_conteudo(self.pilha_inspetor)
        lay_dir.addWidget(self.secao_inspetor)

        # Sanfona 3: Setores e Grupos do Pico
        self.secao_setores = SecaoExpansivelPainel("Setores e Grupos do Pico")
        corpo_setores = QWidget()
        lay_set = QVBoxLayout(corpo_setores)
        lay_set.setContentsMargins(0, 0, 0, 0)
        lay_set.setSpacing(5)
        dica_set = QLabel(
            "Clique em um setor sem destino para posicionar seu ponto de chegada na trilha:"
        )
        dica_set.setWordWrap(True)
        lay_set.addWidget(dica_set)
        self.lista_setores = QListWidget()
        self.lista_setores.setMinimumHeight(200)
        self.lista_setores.itemClicked.connect(self._ao_clicar_item_setor)
        lay_set.addWidget(self.lista_setores)
        self.secao_setores.definir_widget_conteudo(corpo_setores)
        lay_dir.addWidget(self.secao_setores)

        lay_dir.addStretch(1)
        area_rolagem_dir.setWidget(conteudo_dir)
        self.divisor_principal.addWidget(area_rolagem_dir)
        self.divisor_principal.setStretchFactor(0, 4)
        self.divisor_principal.setStretchFactor(1, 1)
        raiz.addWidget(self.divisor_principal, stretch=1)

    def _construir_paginas_inspetor(self) -> None:
        # Página 0: Vazio ou Múltipla Seleção
        pag_resumo = QWidget()
        lay_res = QVBoxLayout(pag_resumo)
        lay_res.setContentsMargins(0, 0, 0, 0)
        self.rotulo_inspetor_resumo = QLabel(
            "Clique em um trecho, destino, estacionamento ou marco no mapa para editar."
        )
        self.rotulo_inspetor_resumo.setWordWrap(True)
        lay_res.addWidget(self.rotulo_inspetor_resumo)
        self.btn_juntar_inspetor = QPushButton("Juntar 2 Trechos Selecionados")
        self.btn_juntar_inspetor.clicked.connect(self._juntar_trechos_selecionados)
        lay_res.addWidget(self.btn_juntar_inspetor)
        self.pilha_inspetor.addWidget(pag_resumo)

        # Página 1: TrechoNavegacao
        pag_trecho = QWidget()
        form_tr = QFormLayout(pag_trecho)
        form_tr.setContentsMargins(0, 0, 0, 0)
        self.campo_inspetor_nome = QLineEdit()
        form_tr.addRow("Nome:", self.campo_inspetor_nome)

        self.combo_inspetor_modalidade = QComboBox()
        self.combo_inspetor_modalidade.addItem(
            "Trilha Fácil", int(croqui_pb2.ModalidadeTrecho.TRILHA_FACIL)
        )
        self.combo_inspetor_modalidade.addItem(
            "Trilha Íngreme", int(croqui_pb2.ModalidadeTrecho.TRILHA_INGREME)
        )
        self.combo_inspetor_modalidade.addItem(
            "Trepa-Pedra / Cabo", int(croqui_pb2.ModalidadeTrecho.TREPA_PEDRA_CABO)
        )
        self.combo_inspetor_modalidade.addItem(
            "Rapel", int(croqui_pb2.ModalidadeTrecho.RAPEL)
        )
        form_tr.addRow("Modalidade:", self.combo_inspetor_modalidade)

        self.combo_inspetor_sentido = QComboBox()
        self.combo_inspetor_sentido.addItem(
            "Bidirecional", int(croqui_pb2.SentidoTrecho.BIDIRECIONAL)
        )
        self.combo_inspetor_sentido.addItem(
            "Mão Única (A → B)", int(croqui_pb2.SentidoTrecho.APENAS_ORIGEM_DESTINO)
        )
        form_tr.addRow("Sentido:", self.combo_inspetor_sentido)

        linha_tr = QHBoxLayout()
        self.btn_aplicar_inspetor = QPushButton("Aplicar")
        self.btn_aplicar_inspetor.clicked.connect(self._aplicar_edicao_inspetor)
        linha_tr.addWidget(self.btn_aplicar_inspetor)
        self.btn_inverter_trecho = QPushButton("Inverter A↔B")
        self.btn_inverter_trecho.clicked.connect(self._inverter_trecho_selecionado)
        linha_tr.addWidget(self.btn_inverter_trecho)
        form_tr.addRow(linha_tr)
        self.pilha_inspetor.addWidget(pag_trecho)

        # Página 2: PontoDestinoEscalada
        pag_dest = QWidget()
        form_dest = QFormLayout(pag_dest)
        form_dest.setContentsMargins(0, 0, 0, 0)
        self.combo_inspetor_destino_alvo = QComboBox()
        form_dest.addRow("Setor / Grupo:", self.combo_inspetor_destino_alvo)
        self.btn_aplicar_inspetor_destino = QPushButton("Salvar Vínculo")
        self.btn_aplicar_inspetor_destino.clicked.connect(
            self._aplicar_edicao_inspetor_destino
        )
        form_dest.addRow(self.btn_aplicar_inspetor_destino)
        self.pilha_inspetor.addWidget(pag_dest)

        # Página 3: EstacionamentoPico
        pag_est = QWidget()
        form_est = QFormLayout(pag_est)
        form_est.setContentsMargins(0, 0, 0, 0)
        self.campo_inspetor_est_nome = QLineEdit()
        form_est.addRow("Nome:", self.campo_inspetor_est_nome)
        self.combo_inspetor_est_veiculo = QComboBox()
        self.combo_inspetor_est_veiculo.addItem(
            "Carro de Passeio", int(croqui_pb2.TipoAcessoVeiculo.PASSEIO)
        )
        self.combo_inspetor_est_veiculo.addItem(
            "Veículo Alto", int(croqui_pb2.TipoAcessoVeiculo.ALTO)
        )
        self.combo_inspetor_est_veiculo.addItem(
            "4x4 Obrigatório", int(croqui_pb2.TipoAcessoVeiculo.QUATRO_POR_QUATRO)
        )
        form_est.addRow("Acesso:", self.combo_inspetor_est_veiculo)
        self.campo_inspetor_est_url = QLineEdit()
        self.campo_inspetor_est_url.setPlaceholderText("https://maps.google.com/...")
        form_est.addRow("URL Maps:", self.campo_inspetor_est_url)
        self.campo_inspetor_est_descricao = QPlainTextEdit()
        self.campo_inspetor_est_descricao.setMaximumHeight(60)
        form_est.addRow("Notas:", self.campo_inspetor_est_descricao)
        self.btn_aplicar_inspetor_est = QPushButton("Salvar Estacionamento")
        self.btn_aplicar_inspetor_est.clicked.connect(self._aplicar_edicao_inspetor_est)
        form_est.addRow(self.btn_aplicar_inspetor_est)
        self.pilha_inspetor.addWidget(pag_est)

        # Página 4: MarcoNavegacao
        pag_marco = QWidget()
        form_m = QFormLayout(pag_marco)
        form_m.setContentsMargins(0, 0, 0, 0)
        self.campo_inspetor_marco_titulo = QLineEdit()
        form_m.addRow("Título:", self.campo_inspetor_marco_titulo)
        self.combo_inspetor_marco_tipo = QComboBox()
        for rot, val_m in (
            (
                "Bifurcação / Orientação",
                int(croqui_pb2.TipoMarco.ORIENTACAO_BIFURCACAO),
            ),
            ("Água / Nascente", int(croqui_pb2.TipoMarco.AGUA)),
            ("Perigo / Atenção", int(croqui_pb2.TipoMarco.PERIGO)),
            ("Porteira / Cancela", int(croqui_pb2.TipoMarco.PORTEIRA)),
            ("Ancoragem de Rapel", int(croqui_pb2.TipoMarco.ANCORAGEM_RAPEL)),
            ("Trecho Técnico", int(croqui_pb2.TipoMarco.TRECHO_TECNICO)),
            ("Sinal de Celular", int(croqui_pb2.TipoMarco.SINAL_CELULAR)),
        ):
            self.combo_inspetor_marco_tipo.addItem(rot, val_m)
        form_m.addRow("Tipo:", self.combo_inspetor_marco_tipo)
        self.campo_inspetor_marco_descricao = QPlainTextEdit()
        self.campo_inspetor_marco_descricao.setMaximumHeight(64)
        form_m.addRow("Descrição:", self.campo_inspetor_marco_descricao)
        self.btn_aplicar_inspetor_marco = QPushButton("Salvar Marco")
        self.btn_aplicar_inspetor_marco.clicked.connect(
            self._aplicar_edicao_inspetor_marco
        )
        form_m.addRow(self.btn_aplicar_inspetor_marco)
        self.pilha_inspetor.addWidget(pag_marco)

    @property
    def indice_pico_atual(self) -> int:
        return max(0, self.combo_pico.currentIndex())

    def _popular_seletor_picos(self) -> None:
        self.combo_pico.blockSignals(True)
        self.combo_pico.clear()
        croqui = self.model.obter_croqui_readonly()
        for i, pico in enumerate(croqui.picos):
            self.combo_pico.addItem(pico.nome or f"Pico {i + 1}", i)
        self.combo_pico.blockSignals(False)

    def _ao_trocar_pico(self, novo_indice: int) -> None:
        if novo_indice >= 0:
            self.canvas.definir_indice_pico(novo_indice)
            self._recarregar_paineis()

    def aplicar_contexto(self, caminho_contexto: str) -> None:
        """Seleciona automaticamente o Pico correspondente ao contexto `pico:<idx>`."""
        for token in caminho_contexto.split("/"):
            if token.startswith("pico:"):
                partes = token.split(":", 1)
                if partes[1].isdigit():
                    idx = int(partes[1])
                    if 0 <= idx < self.combo_pico.count():
                        self.combo_pico.setCurrentIndex(idx)

    def _coletar_pontos_referencia_pico(
        self, indice_pico: int
    ) -> list[tuple[int, int]]:
        croqui = self.model.obter_croqui_readonly()
        if not croqui.picos:
            return []
        return coletar_pontos_referencia_pico_e7(
            croqui.picos[indice_pico],
            self.controller.obter_mapa_navegacao(indice_pico),
        )

    def _recarregar_paineis(self) -> None:
        croqui = self.model.obter_croqui_readonly()
        if not croqui.picos:
            self.lista_setores.clear()
            self.lista_conflitos.clear()
            self.secao_conflitos.atualizar_estado_reativo(
                possui_foco_ou_pendencia=False, texto_resumo="0"
            )
            self.secao_setores.atualizar_estado_reativo(
                possui_foco_ou_pendencia=False, texto_resumo="0/0"
            )
            self._atualizar_inspetor_selecao()
            return

        if self.combo_pico.count() != len(croqui.picos):
            self._popular_seletor_picos()

        idx_pico = self.indice_pico_atual
        mapa = self.controller.obter_mapa_navegacao(idx_pico)
        entidades = [
            (uid, nome)
            for uid, nome, tipo in self.controller.listar_entidades_catalogo_pico(
                idx_pico
            )
            if tipo in ("grupo", "setor")
        ]
        relatorio = validar_mapa_navegacao_pico(
            mapa,
            uids_entidades_esperadas=[uid for uid, _ in entidades],
        )
        conectados = set(relatorio.destinos_conectados_uids)
        ilhados = set(relatorio.destinos_ilhados_uids)

        self.combo_inspetor_destino_alvo.blockSignals(True)
        self.combo_inspetor_destino_alvo.clear()
        for uid, nome in entidades:
            self.combo_inspetor_destino_alvo.addItem(nome, uid)
        self.combo_inspetor_destino_alvo.blockSignals(False)

        self.lista_setores.clear()
        qtd_conectados = 0
        for uid, nome in entidades:
            if uid in conectados:
                prefixo, cor = "● Conectado", QColor("#15803d")
                qtd_conectados += 1
            elif uid in ilhados:
                prefixo, cor = "▲ Ilhado", QColor("#b45309")
            else:
                prefixo, cor = "○ Sem Destino", QColor("#b91c1c")
            item = QListWidgetItem(f"[{prefixo}] {nome}")
            item.setForeground(cor)
            item.setData(Qt.ItemDataRole.UserRole, uid)
            self.lista_setores.addItem(item)

        pendentes_setor = len(entidades) - qtd_conectados
        self.secao_setores.atualizar_estado_reativo(
            possui_foco_ou_pendencia=pendentes_setor > 0,
            texto_resumo=f"{qtd_conectados}/{len(entidades)} conectados",
            cor_badge="#b45309" if pendentes_setor > 0 else "#15803d",
        )

        self.lista_conflitos.clear()
        for i_m, marco in enumerate(mapa.marcos):
            if len(marco.variantes_conflito) > 0:
                it = QListWidgetItem(
                    f"Marco #{i_m}: {marco.titulo} ({len(marco.variantes_conflito)} variantes)"
                )
                it.setData(Qt.ItemDataRole.UserRole, ("marco", i_m))
                self.lista_conflitos.addItem(it)
        for i_d, dest in enumerate(mapa.destinos):
            if len(dest.variantes_conflito) > 0:
                it = QListWidgetItem(
                    f"Destino #{i_d}: {dest.alvo_uid[:8]} ({len(dest.variantes_conflito)} variantes)"
                )
                it.setData(Qt.ItemDataRole.UserRole, ("destino", i_d))
                self.lista_conflitos.addItem(it)

        qtd_conf = self.lista_conflitos.count()
        self.secao_conflitos.atualizar_estado_reativo(
            possui_foco_ou_pendencia=qtd_conf > 0,
            texto_resumo=str(qtd_conf),
            cor_badge="#b91c1c" if qtd_conf > 0 else "#475569",
        )

        self._atualizar_inspetor_selecao()

    def _ao_clicar_item_setor(self, item: QListWidgetItem) -> None:
        uid = str(item.data(Qt.ItemDataRole.UserRole))
        mapa = self.controller.obter_mapa_navegacao(self.indice_pico_atual)
        for dest in mapa.destinos:
            if dest.alvo_uid == uid:
                self.canvas.centralizar_em_e7(
                    dest.localizacao.latitude, dest.localizacao.longitude
                )
                return
        self.canvas.preparar_adicao_destino(uid)

    # --- Camadas e Satélite BYOK (Azure Maps) ---

    def configurar_chave_satelite(
        self,
        executor_dialogo: Callable[[DialogoConfigurarSateliteAzure], bool]
        | None = None,
    ) -> bool:
        """
        Abre o diálogo guiado com instruções passo a passo para conectar ou limpar
        a chave individual do Azure Maps (Satélite Online).
        """
        chave_atual = str(self._provedor_satelite.obter_chave_configurada())
        dlg = DialogoConfigurarSateliteAzure(chave_atual=chave_atual, parent=self)
        executor = executor_dialogo or self._executor_dialogo_satelite
        if not executor(dlg):
            return False

        if dlg.chave_limpa:
            self._provedor_satelite.limpar_credencial_usuario()
            if self.chk_camada_satelite.isChecked():
                self.chk_camada_satelite.setChecked(False)
            else:
                self._atualizar_camadas_canvas()
            return True

        self._provedor_satelite.definir_credencial_usuario(dlg.chave_informada)
        if not self.chk_camada_satelite.isChecked():
            self.chk_camada_satelite.setChecked(True)
        else:
            self._atualizar_camadas_canvas()
        return True

    def _ao_alternar_satelite(self, ativo: bool) -> None:
        if ativo and not self._provedor_satelite.possui_chave_configurada():
            if not self.configurar_chave_satelite():
                self.chk_camada_satelite.blockSignals(True)
                self.chk_camada_satelite.setChecked(False)
                self.chk_camada_satelite.blockSignals(False)
                return
        self._atualizar_camadas_canvas()

    def _atualizar_camadas_canvas(self) -> None:
        self.canvas.definir_visibilidade_camadas(
            osm=self.chk_camada_osm.isChecked(),
            curvas=self.chk_camada_curvas.isChecked(),
            satelite=self.chk_camada_satelite.isChecked(),
        )

    # --- Inspetor Contextual Multi-Tipo e Junção de Trechos ---

    def _atualizar_inspetor_selecao(self) -> None:
        croqui = self.model.obter_croqui_readonly()
        if not croqui.picos:
            self.btn_juntar_trechos.setEnabled(False)
            self.pilha_inspetor.setCurrentIndex(0)
            self.btn_juntar_inspetor.setVisible(False)
            self.secao_inspetor.atualizar_estado_reativo(
                possui_foco_ou_pendencia=False, texto_resumo="Nenhum"
            )
            return

        mapa = self.controller.obter_mapa_navegacao(self.indice_pico_atual)
        trechos_sel = sorted(self.canvas.trechos_selecionados)
        marc = self.canvas.marcador_selecionado
        self.btn_juntar_trechos.setEnabled(len(trechos_sel) == 2)

        if len(trechos_sel) == 1 and trechos_sel[0] < len(mapa.trechos):
            tr = mapa.trechos[trechos_sel[0]]
            self.campo_inspetor_nome.setText(tr.nome)
            idx_mod = self.combo_inspetor_modalidade.findData(int(tr.modalidade))
            if idx_mod >= 0:
                self.combo_inspetor_modalidade.setCurrentIndex(idx_mod)
            idx_sent = self.combo_inspetor_sentido.findData(int(tr.sentido))
            if idx_sent >= 0:
                self.combo_inspetor_sentido.setCurrentIndex(idx_sent)
            self.pilha_inspetor.setCurrentIndex(1)
            self.secao_inspetor.atualizar_estado_reativo(
                possui_foco_ou_pendencia=True,
                texto_resumo="Trecho",
                cor_badge="#1d4ed8",
            )
            return

        if marc is not None:
            tipo_m, idx_m = marc
            if tipo_m == "destino" and idx_m < len(mapa.destinos):
                dest = mapa.destinos[idx_m]
                idx_c = self.combo_inspetor_destino_alvo.findData(dest.alvo_uid)
                if idx_c >= 0:
                    self.combo_inspetor_destino_alvo.setCurrentIndex(idx_c)
                self.pilha_inspetor.setCurrentIndex(2)
                self.secao_inspetor.atualizar_estado_reativo(
                    possui_foco_ou_pendencia=True,
                    texto_resumo="Destino",
                    cor_badge="#15803d",
                )
                return
            if tipo_m == "estacionamento" and idx_m < len(mapa.estacionamentos):
                est = mapa.estacionamentos[idx_m]
                self.campo_inspetor_est_nome.setText(est.nome)
                idx_v = self.combo_inspetor_est_veiculo.findData(int(est.tipo_veiculo))
                if idx_v >= 0:
                    self.combo_inspetor_est_veiculo.setCurrentIndex(idx_v)
                self.campo_inspetor_est_url.setText(est.url_google_maps)
                self.campo_inspetor_est_descricao.setPlainText(est.descricao)
                self.pilha_inspetor.setCurrentIndex(3)
                self.secao_inspetor.atualizar_estado_reativo(
                    possui_foco_ou_pendencia=True,
                    texto_resumo="Estacionamento",
                    cor_badge="#1d4ed8",
                )
                return
            if tipo_m == "marco" and idx_m < len(mapa.marcos):
                marco = mapa.marcos[idx_m]
                self.campo_inspetor_marco_titulo.setText(marco.titulo)
                idx_tm = self.combo_inspetor_marco_tipo.findData(int(marco.tipo))
                if idx_tm >= 0:
                    self.combo_inspetor_marco_tipo.setCurrentIndex(idx_tm)
                self.campo_inspetor_marco_descricao.setPlainText(marco.descricao)
                self.pilha_inspetor.setCurrentIndex(4)
                self.secao_inspetor.atualizar_estado_reativo(
                    possui_foco_ou_pendencia=True,
                    texto_resumo="Marco",
                    cor_badge="#0f172a",
                )
                return

        if self.canvas.possui_selecao():
            self.pilha_inspetor.setCurrentIndex(0)
            eh_par_trechos = len(trechos_sel) == 2
            self.btn_juntar_inspetor.setVisible(eh_par_trechos)
            self.rotulo_inspetor_resumo.setText(
                "2 trechos selecionados. Se compartilharem uma extremidade, clique para juntá-los."
                if eh_par_trechos
                else "Múltiplos elementos selecionados."
            )
            self.secao_inspetor.atualizar_estado_reativo(
                possui_foco_ou_pendencia=True,
                texto_resumo=f"{len(trechos_sel)} trechos"
                if eh_par_trechos
                else "Seleção",
                cor_badge="#1d4ed8",
            )
            return

        self.pilha_inspetor.setCurrentIndex(0)
        self.btn_juntar_inspetor.setVisible(False)
        self.rotulo_inspetor_resumo.setText(
            "Clique em um trecho, destino, estacionamento ou marco no mapa para editar."
        )
        self.secao_inspetor.atualizar_estado_reativo(
            possui_foco_ou_pendencia=False,
            texto_resumo="Nenhum",
        )

    def _aplicar_edicao_inspetor(self) -> None:
        idx_trecho = min(self.canvas.trechos_selecionados)
        self.controller.alterar_propriedades_trecho(
            self.indice_pico_atual,
            idx_trecho,
            nome=self.campo_inspetor_nome.text(),
            modalidade=int(self.combo_inspetor_modalidade.currentData()),
            sentido=int(self.combo_inspetor_sentido.currentData()),
        )

    def _aplicar_edicao_inspetor_destino(self) -> None:
        marc = self.canvas.marcador_selecionado
        uid_novo = str(self.combo_inspetor_destino_alvo.currentData() or "")
        if marc is not None and marc[0] == "destino" and uid_novo:
            self.controller.atualizar_destino(
                self.indice_pico_atual, marc[1], alvo_uid=uid_novo
            )

    def _aplicar_edicao_inspetor_est(self) -> None:
        marc = self.canvas.marcador_selecionado
        if marc is not None and marc[0] == "estacionamento":
            self.controller.atualizar_estacionamento(
                self.indice_pico_atual,
                marc[1],
                nome=self.campo_inspetor_est_nome.text().strip() or "Estacionamento",
                tipo_veiculo=int(self.combo_inspetor_est_veiculo.currentData()),
                url_google_maps=self.campo_inspetor_est_url.text().strip(),
                descricao=self.campo_inspetor_est_descricao.toPlainText().strip(),
            )

    def _aplicar_edicao_inspetor_marco(self) -> None:
        marc = self.canvas.marcador_selecionado
        if marc is not None and marc[0] == "marco":
            self.controller.atualizar_marco(
                self.indice_pico_atual,
                marc[1],
                titulo=self.campo_inspetor_marco_titulo.text().strip() or "Marco",
                tipo=int(self.combo_inspetor_marco_tipo.currentData()),
                descricao=self.campo_inspetor_marco_descricao.toPlainText().strip(),
            )

    def _inverter_trecho_selecionado(self) -> None:
        idx_trecho = min(self.canvas.trechos_selecionados)
        self.controller.alterar_propriedades_trecho(
            self.indice_pico_atual, idx_trecho, inverter_pontos=True
        )

    def _juntar_trechos_selecionados(self) -> None:
        idx_a, idx_b = sorted(self.canvas.trechos_selecionados)
        self.controller.juntar_trechos(self.indice_pico_atual, idx_a, idx_b)
        self.canvas.limpar_selecao()

    # --- Resolução de Conflitos de Waypoint ---

    def _obter_item_conflito_atual(self) -> tuple[str, int, Any] | None:
        item = self.lista_conflitos.currentItem()
        if item is None:
            return None
        tipo, idx = item.data(Qt.ItemDataRole.UserRole)
        mapa = self.controller.obter_mapa_navegacao(self.indice_pico_atual)
        if tipo == "marco":
            return str(tipo), int(idx), mapa.marcos[int(idx)]
        return str(tipo), int(idx), mapa.destinos[int(idx)]

    def _ao_selecionar_conflito(self, _linha: int) -> None:
        self.combo_variantes_conflito.blockSignals(True)
        self.combo_variantes_conflito.clear()
        info = self._obter_item_conflito_atual()
        if info is None:
            self.combo_variantes_conflito.blockSignals(False)
            return
        tipo, _, obj = info
        self.canvas.centralizar_em_e7(
            obj.localizacao.latitude, obj.localizacao.longitude
        )
        for i_v, var in enumerate(obj.variantes_conflito):
            self.combo_variantes_conflito.addItem(
                f"[{var.arquivo_origem}] {var.titulo}", i_v
            )
        self.combo_variantes_conflito.blockSignals(False)
        if tipo == "marco":
            self.campo_conflito_titulo.setText(obj.titulo)
            self.campo_conflito_descricao.setPlainText(obj.descricao)
        else:
            self.campo_conflito_titulo.setText(obj.variantes_conflito[0].titulo)
            self.campo_conflito_descricao.setPlainText(
                obj.variantes_conflito[0].descricao
            )

    def _ao_trocar_variante_conflito(self, idx_var: int) -> None:
        info = self._obter_item_conflito_atual()
        if info is not None and idx_var >= 0:
            _, _, obj = info
            var = obj.variantes_conflito[idx_var]
            self.campo_conflito_titulo.setText(var.titulo)
            self.campo_conflito_descricao.setPlainText(var.descricao)

    def _consolidar_conflito_selecionado(self) -> None:
        info = self._obter_item_conflito_atual()
        if info is None:
            return
        tipo, idx, _ = info
        self.controller.resolver_conflito_waypoint(
            self.indice_pico_atual,
            categoria_ponto=tipo,
            indice_ponto=idx,
            titulo=self.campo_conflito_titulo.text().strip(),
            descricao=self.campo_conflito_descricao.toPlainText().strip(),
        )

    # --- Importação GPX via Wizard ---

    def _abrir_seletor_importacao_gpx(
        self,
    ) -> None:  # pragma: no cover - delegado a QFileDialog nativo
        arquivos, _ = QFileDialog.getOpenFileNames(
            self,
            "Selecionar arquivos GPX da região",
            "",
            "Arquivos GPX (*.gpx)",
        )
        if arquivos:
            self.importar_arquivos_gpx([Path(a) for a in arquivos])

    def importar_arquivos_gpx(
        self,
        caminhos_gpx: Sequence[Path],
        *,
        executor_dialogo: Callable[[DialogoWizardIntegracaoGpx], bool] | None = None,
    ) -> bool:
        """
        Abre o `DialogoWizardIntegracaoGpx` sobre os `.gpx` informados e, se aprovado,
        integra a malha pré-visualizada em um único comando Undo.
        """
        idx_pico = self.indice_pico_atual
        entradas = [
            EntradaArquivoGpx(nome_arquivo=p.name, conteudo_bytes=p.read_bytes())
            for p in caminhos_gpx
        ]
        wizard = DialogoWizardIntegracaoGpx(
            arquivos_gpx=entradas,
            mapa_existente=self.controller.obter_mapa_navegacao(idx_pico),
            entidades_catalogo=self.controller.listar_entidades_catalogo_pico(idx_pico),
            provedor_satelite=self._provedor_satelite,
            parent=self,
        )
        aceito = (
            executor_dialogo(wizard)
            if executor_dialogo is not None
            else wizard.exec() == QDialog.DialogCode.Accepted
        )
        mapa_integrado = wizard.obter_mapa_final_integrado()
        if aceito and mapa_integrado is not None:
            self.controller.integrar_mapa_proposto(
                idx_pico,
                mapa_integrado,
                texto_comando="Integrar trilhas GPX no grafo do Pico",
            )
            self.canvas.enquadrar_tudo()
            return True
        return False

    # --- Sincronização Assíncrona (Overpass + Terrarium z=14) em Diálogo Modal ---

    def iniciar_sincronizacao_base(self) -> None:
        """
        Abre o `DialogoProgressoBaseNavegacao` modal (mesmo padrão do Mapa de Pontos) para
        baixar Overpass OSM + AWS Terrarium `z=14` fora do UI thread e consolidar em 1 Undo.
        """
        idx_pico = self.indice_pico_atual
        pts = self._coletar_pontos_referencia_pico(idx_pico)
        if not pts:
            msg = "Cadastre a localização do Pico ou importe trilhas antes de baixar a base."
            self._notificador_aviso(msg)
            self.sincronizacao_falhou.emit(msg)
            return

        dlg = DialogoProgressoBaseNavegacao(
            pontos_referencia_e7=pts,
            cliente_overpass=self._cliente_overpass,
            cliente_terrarium=self._cliente_terrarium,
            margem_metros=self._margem_metros_base,
            parent=self,
        )
        self.ultimo_dialogo_progresso = dlg
        aceito = self._executor_dialogo_progresso(dlg)

        if aceito and dlg.resultado is not None:
            res = dlg.resultado
            self.controller.aplicar_base_vetorial_sincronizada(
                idx_pico,
                res.base_vetorial,
                amostrador_cota=res.grade_terrarium.amostrar_cota_metros,
            )
            self.sincronizacao_concluida.emit()
        elif dlg.erro_ocorrido:
            self.sincronizacao_falhou.emit(dlg.erro_ocorrido)

    def encerrar_recursos(self) -> None:
        """Encerra workers de satélite de forma segura ao destruir a página."""
        if hasattr(self._provedor_satelite, "encerrar"):
            self._provedor_satelite.encerrar()
