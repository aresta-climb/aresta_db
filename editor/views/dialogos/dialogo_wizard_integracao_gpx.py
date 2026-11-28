# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Wizard modal de pré-integração (*staging*) para curadoria de arquivos `.gpx` antes do merge."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtGui import QUndoStack
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from aresta_api.proto.generated import croqui_pb2
from editor.controllers.navegacao_controller import NavegacaoController
from editor.models.croqui_model import CroquiModel
from editor.views.canvas_geografico_navegacao import (
    CanvasGeograficoNavegacao,
    ModoFerramentaNavegacao,
)
from geoespacial.deduplicador_gpx import (
    EntradaArquivoGpx,
    PropostaIntegracaoGpx,
    deduplicar_lote_gpx,
)


class DialogoWizardIntegracaoGpx(QDialog):
    """
    Apresenta a proposta deduplicada de um lote `.gpx` em um `CroquiModel` isolado (*staging*),
    exibindo o grafo atual esmaecido (`40%`) ao fundo e permitindo cortar, arrastar e deletar
    sobras (ex.: trechos de rodovia) antes de integrar em um único comando no modelo principal.
    """

    def __init__(
        self,
        *,
        arquivos_gpx: Sequence[EntradaArquivoGpx],
        mapa_existente: croqui_pb2.MapaNavegacaoPico,
        entidades_catalogo: Sequence[tuple[str, str, str]] = (),
        provedor_satelite: Any = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Pré-Integração de Trilhas GPX (Staging)")
        self.resize(980, 680)

        pares_catalogo = [(uid, nome) for uid, nome, _tipo in entidades_catalogo]
        self.proposta: PropostaIntegracaoGpx = deduplicar_lote_gpx(
            arquivos_gpx,
            mapa_existente=mapa_existente,
            entidades_catalogo=pares_catalogo,
        )

        # Ambiente isolado de staging: nenhuma mutação toca o CroquiModel real!
        croqui_staging = croqui_pb2.Croqui(id="staging_gpx", nome="Staging GPX")
        pico_st = croqui_staging.picos.add(nome="Pico Staging")
        pico_st.mapa_navegacao.conteudo.CopyFrom(self.proposta.mapa_proposto)

        self.model_staging = CroquiModel(croqui_staging)
        self.stack_staging = QUndoStack(self)
        self.controller_staging = NavegacaoController(self.model_staging, self.stack_staging)
        self._confirmado = False

        layout = QVBoxLayout(self)

        conflitos = sum(
            1 for m in self.proposta.mapa_proposto.marcos if len(m.variantes_conflito) > 0
        ) + sum(
            1 for d in self.proposta.mapa_proposto.destinos if len(d.variantes_conflito) > 0
        )
        self.rotulo_resumo = QLabel(
            f"Proposta: {len(self.proposta.indices_trechos_novos)} trecho(s) inédito(s) | "
            f"{len(self.proposta.arquivos_duplicados_ignorados)} arquivo(s) duplicado(s) ignorado(s) | "
            f"{self.proposta.waypoints_descartados_desconectados} waypoint(s) desconectado(s) descartado(s) | "
            f"{conflitos} conflito(s) de waypoint para revisão."
        )
        self.rotulo_resumo.setWordWrap(True)
        layout.addWidget(self.rotulo_resumo)

        barra = QHBoxLayout()
        self.btn_selecionar = QPushButton("Selecionar / Mover")
        self.btn_tesoura = QPushButton("Tesoura (Dividir)")
        self.btn_excluir_selecao = QPushButton("Excluir Seleção")
        self.btn_desfazer_staging = QPushButton("Desfazer")
        self.btn_refazer_staging = QPushButton("Refazer")
        self.chk_osm = QCheckBox("Base OSM")
        self.chk_osm.setChecked(True)
        self.chk_curvas = QCheckBox("Curvas 10m/50m")
        self.chk_curvas.setChecked(True)
        self.chk_satelite = QCheckBox("Satélite Online")

        for w in (
            self.btn_selecionar,
            self.btn_tesoura,
            self.btn_excluir_selecao,
            self.btn_desfazer_staging,
            self.btn_refazer_staging,
            self.chk_osm,
            self.chk_curvas,
            self.chk_satelite,
        ):
            barra.addWidget(w)
        barra.addStretch()
        layout.addLayout(barra)

        self.canvas = CanvasGeograficoNavegacao(
            self.controller_staging,
            indice_pico=0,
            parent=self,
        )
        self.canvas.definir_mapa_referencia_esmaecido(mapa_existente)
        if provedor_satelite is not None:
            self.canvas.definir_provedor_satelite(provedor_satelite)
        layout.addWidget(self.canvas, stretch=1)

        rodape = QHBoxLayout()
        rodape.addStretch()
        self.btn_cancelar = QPushButton("Cancelar")
        self.btn_integrar = QPushButton("Integrar ao Mapa")
        rodape.addWidget(self.btn_cancelar)
        rodape.addWidget(self.btn_integrar)
        layout.addLayout(rodape)

        self.btn_selecionar.clicked.connect(
            lambda: self.canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.SELECIONAR_MOVER)
        )
        self.btn_tesoura.clicked.connect(
            lambda: self.canvas.definir_modo_ferramenta(ModoFerramentaNavegacao.DIVIDIR_TESOURA)
        )
        self.btn_excluir_selecao.clicked.connect(self.canvas.excluir_selecao_atual)
        self.btn_desfazer_staging.clicked.connect(self.stack_staging.undo)
        self.btn_refazer_staging.clicked.connect(self.stack_staging.redo)
        self.chk_osm.toggled.connect(
            lambda ativo: self.canvas.definir_visibilidade_camadas(osm=ativo)
        )
        self.chk_curvas.toggled.connect(
            lambda ativo: self.canvas.definir_visibilidade_camadas(curvas=ativo)
        )
        self.chk_satelite.toggled.connect(
            lambda ativo: self.canvas.definir_visibilidade_camadas(satelite=ativo)
        )
        self.btn_cancelar.clicked.connect(self.reject)
        self.btn_integrar.clicked.connect(self._confirmar_integracao)

        self.canvas.enquadrar_tudo()

    def _confirmar_integracao(self) -> None:
        self._confirmado = True
        self.accept()

    def obter_mapa_final_integrado(self) -> croqui_pb2.MapaNavegacaoPico | None:
        """Retorna o `MapaNavegacaoPico` limpo no *staging* se aceito, ou `None` se cancelado."""
        if not self._confirmado:
            return None
        return self.controller_staging.obter_mapa_navegacao(0)
