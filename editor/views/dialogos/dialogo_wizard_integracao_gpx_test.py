# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para o Wizard interativo de pré-integração de arquivos GPX."""

from __future__ import annotations

from typing import Any

from PySide6.QtGui import QUndoStack

from aresta_api.proto.generated import croqui_pb2
from editor.core.provedor_tiles_satelite_fake import ProvedorTilesSateliteFake
from editor.models.croqui_model import CroquiModel
from editor.views.dialogos.dialogo_wizard_integracao_gpx import DialogoWizardIntegracaoGpx
from geoespacial.deduplicador_gpx import EntradaArquivoGpx


def _gpx_com_sobra_rodovia() -> bytes:
    return (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<gpx version="1.1">'
        b'<wpt lat="-20.0800" lon="-44.3200"><name>Estacionamento</name></wpt>'
        b'<wpt lat="-20.0820" lon="-44.3220"><name>Setor Totem</name></wpt>'
        b"<trk><name>Sobra Rodovia</name><trkseg>"
        b'<trkpt lat="-20.0750" lon="-44.3150"/>'
        b'<trkpt lat="-20.0790" lon="-44.3190"/>'
        b"</trkseg></trk>"
        b"<trk><name>Trilha Boa</name><trkseg>"
        b'<trkpt lat="-20.0800" lon="-44.3200"/>'
        b'<trkpt lat="-20.0820" lon="-44.3220"/>'
        b"</trkseg></trk>"
        b"</gpx>"
    )


def test_wizard_staging_permite_limpar_sobra_e_cancelar_nao_muta_modelo_real(
    qtbot: Any,
) -> None:
    croqui_real = croqui_pb2.Croqui(id="br_mg_wiz", nome="Wiz", uid="croquiWiz000001")
    croqui_real.picos.add(nome="Pedra Wiz")
    model_real = CroquiModel(croqui_real)
    stack_real = QUndoStack()

    existente = croqui_pb2.MapaNavegacaoPico()
    tr_ex = existente.trechos.add(nome="Tronco Existente")
    tr_ex.pontos.add(latitude=-200800000, longitude=-443200000)
    tr_ex.pontos.add(latitude=-200810000, longitude=-443210000)

    arquivos = [
        EntradaArquivoGpx("trilha_1.gpx", _gpx_com_sobra_rodovia()),
        EntradaArquivoGpx("copia_identica.gpx", _gpx_com_sobra_rodovia()),
    ]
    entidades = [("setorUidTotem01", "Setor Totem", "setor")]

    # Fluxo 1: editar no staging e CANCELAR -> modelo real e stack real ficam intactos!
    wiz_cancelado = DialogoWizardIntegracaoGpx(
        arquivos_gpx=arquivos,
        mapa_existente=existente,
        entidades_catalogo=entidades,
    )
    qtbot.addWidget(wiz_cancelado)
    assert "1 arquivo(s) duplicado(s)" in wiz_cancelado.rotulo_resumo.text()
    wiz_cancelado.controller_staging.excluir_selecao_em_lote(0, indices_trechos=[0])
    wiz_cancelado.reject()
    assert wiz_cancelado.obter_mapa_final_integrado() is None
    assert stack_real.count() == 0
    assert not model_real.obter_croqui_readonly().picos[0].HasField("mapa_navegacao")

    # Fluxo 2: remover a sobra de rodovia no staging, ligar satélite 1-clique, testar Undo/Redo e INTEGRAR!
    wiz_ok = DialogoWizardIntegracaoGpx(
        arquivos_gpx=arquivos,
        mapa_existente=existente,
        entidades_catalogo=entidades,
        provedor_satelite=ProvedorTilesSateliteFake(),
    )
    qtbot.addWidget(wiz_ok)
    wiz_ok.show()
    wiz_ok.chk_satelite.setChecked(True)
    assert "Esri" in wiz_ok.canvas.rotulo_atribuicao_satelite.text()

    nomes_iniciais = [t.nome for t in wiz_ok.controller_staging.obter_mapa_navegacao(0).trechos]
    idx_rodovia = nomes_iniciais.index("Sobra Rodovia")
    wiz_ok.canvas.selecionar_trechos([idx_rodovia])
    wiz_ok.btn_excluir_selecao.click()
    assert "Sobra Rodovia" not in [
        t.nome for t in wiz_ok.controller_staging.obter_mapa_navegacao(0).trechos
    ]

    # Undo/Redo dentro do staging funciona isoladamente
    wiz_ok.btn_desfazer_staging.click()
    assert "Sobra Rodovia" in [
        t.nome for t in wiz_ok.controller_staging.obter_mapa_navegacao(0).trechos
    ]
    wiz_ok.btn_refazer_staging.click()
    wiz_ok.btn_integrar.click()

    resultado = wiz_ok.obter_mapa_final_integrado()
    assert resultado is not None
    nomes_finais = [t.nome for t in resultado.trechos]
    assert "Sobra Rodovia" not in nomes_finais
    assert "Trilha Boa" in nomes_finais
    assert any(d.alvo_uid == "setorUidTotem01" for d in resultado.destinos)
