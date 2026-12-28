# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para DialogoProgressoBaseNavegacao."""

from __future__ import annotations

import threading
import time
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog

from editor.views.dialogos.dialogo_progresso_base_navegacao import (
    DialogoProgressoBaseNavegacao,
)
from geoespacial.cliente_overpass_fake import ClienteOverpassFake
from geoespacial.cliente_terrarium_fake import ClienteTerrariumFake


def test_executar_em_background_atualiza_log_streaming_in_place_e_conclui(qtbot: Any) -> None:
    class _OverpassComStreaming(ClienteOverpassFake):
        def executar_query_ql(self, query_ql: str, **kwargs: Any) -> list[dict[str, Any]]:
            ao_progresso = kwargs.get("ao_progresso")
            if ao_progresso is not None:
                ao_progresso("Iniciando consulta Overpass...", 10)
                ao_progresso("Recebendo dados OSM (12 KB)...", 20)
                ao_progresso("Recebendo dados OSM (48 KB)...", 25)
            return super().executar_query_ql(query_ql, **kwargs)

    overpass_fake = _OverpassComStreaming(
        elementos_padrao=[
            {
                "type": "way",
                "tags": {"highway": "unclassified", "name": "Estrada da Serra"},
                "geometry": [
                    {"lat": -20.0800, "lon": -44.3200},
                    {"lat": -20.0815, "lon": -44.3215},
                ],
            }
        ]
    )
    terrarium_fake = ClienteTerrariumFake(
        funcao_elevacao=lambda lat, _lon: 1120.0 + (-20.0800 - lat) * 6000.0
    )

    dlg = DialogoProgressoBaseNavegacao(
        pontos_referencia_e7=[(-200800000, -443200000), (-200810000, -443210000)],
        cliente_overpass=overpass_fake,
        cliente_terrarium=terrarium_fake,
        margem_metros=150.0,
    )
    qtbot.addWidget(dlg)

    def _auto_concluir_quando_pronto() -> None:
        if dlg.btn_concluir.isEnabled():
            dlg.btn_concluir.click()
        else:
            QTimer.singleShot(15, _auto_concluir_quando_pronto)

    QTimer.singleShot(15, _auto_concluir_quando_pronto)
    codigo = dlg.executar_em_background()

    assert codigo == QDialog.DialogCode.Accepted
    assert dlg.barra_progresso.value() == 100
    linhas_streaming = [
        ln for ln in dlg.lista_etapas.toPlainText().splitlines() if "Recebendo dados OSM" in ln
    ]
    assert len(linhas_streaming) == 1
    assert "48 KB" in linhas_streaming[0]
    assert dlg.resultado is not None
    assert len(dlg.resultado.base_vetorial.feicoes_lineares) == 1
    assert len(dlg.resultado.base_vetorial.curvas_nivel) >= 1
    assert dlg.erro_ocorrido == ""


def test_falha_rede_e_cancelamento_cooperativo_no_dialogo_progresso(qtbot: Any) -> None:
    # 1. Falha de rede exibe erro claro no diálogo e mantém resultado vazio
    dlg_erro = DialogoProgressoBaseNavegacao(
        pontos_referencia_e7=[(-200800000, -443200000)],
        cliente_overpass=ClienteOverpassFake(simular_erro=RuntimeError("Timeout Overpass")),
        cliente_terrarium=ClienteTerrariumFake(),
        margem_metros=100.0,
    )
    qtbot.addWidget(dlg_erro)

    def _fechar_apos_erro() -> None:
        if dlg_erro.erro_ocorrido:
            dlg_erro.btn_cancelar.click()
        else:
            QTimer.singleShot(15, _fechar_apos_erro)

    QTimer.singleShot(15, _fechar_apos_erro)
    codigo_erro = dlg_erro.executar_em_background()
    assert codigo_erro == QDialog.DialogCode.Rejected
    assert "Timeout Overpass" in dlg_erro.erro_ocorrido
    assert dlg_erro.resultado is None

    # 2. Cancelamento cooperativo durante download interrompe worker e rejeita o diálogo
    evento_entrou = threading.Event()

    class _OverpassLentoCancelavel(ClienteOverpassFake):
        def executar_query_ql(self, query_ql: str, **kwargs: Any) -> list[dict[str, Any]]:
            verif = kwargs.get("verificador_cancelamento")
            evento_entrou.set()
            while verif is not None and not verif():
                time.sleep(0.01)
            return super().executar_query_ql(query_ql, **kwargs)

    dlg_canc = DialogoProgressoBaseNavegacao(
        pontos_referencia_e7=[(-200800000, -443200000)],
        cliente_overpass=_OverpassLentoCancelavel(),
        cliente_terrarium=ClienteTerrariumFake(),
        margem_metros=100.0,
    )
    qtbot.addWidget(dlg_canc)

    def _cancelar_assim_que_iniciar() -> None:
        if evento_entrou.is_set():
            dlg_canc.btn_cancelar.click()
        else:
            QTimer.singleShot(10, _cancelar_assim_que_iniciar)

    QTimer.singleShot(10, _cancelar_assim_que_iniciar)
    codigo_canc = dlg_canc.executar_em_background()
    assert codigo_canc == QDialog.DialogCode.Rejected
    assert dlg_canc.foi_cancelado is True
    assert dlg_canc.resultado is None


def test_dialogo_progresso_base_registra_slots_nativos_para_descarte_seguro(qtbot: Any) -> None:
    """
    Garante que os receptores de sinais do worker em DialogoProgressoBaseNavegacao usam
    QueuedConnection e @Slot nativos, permitindo cancelamento seguro de eventos em fila
    se o diálogo for destruído antes do processamento do event loop.
    """
    import shiboken6
    from PySide6.QtWidgets import QApplication

    dlg = DialogoProgressoBaseNavegacao(
        pontos_referencia_e7=[(-200800000, -443200000)],
        cliente_overpass=ClienteOverpassFake(),
        cliente_terrarium=ClienteTerrariumFake(),
    )
    meta = dlg.metaObject()
    assert meta.indexOfSlot("_registrar_progresso(QString,int)") >= 0
    assert meta.indexOfSlot("_ao_concluir_sucesso(PyObject)") >= 0
    assert meta.indexOfSlot("_ao_concluir_cancelado()") >= 0
    assert meta.indexOfSlot("_ao_concluir_erro(QString)") >= 0

    texto_inicial = dlg.rotulo_etapa.text()
    dlg._emissor.progresso.emit("Mensagem em fila", 50)
    # Com QueuedConnection, a atualização não ocorre sincronamente durante emit()
    assert dlg.rotulo_etapa.text() == texto_inicial
    shiboken6.delete(dlg)
    QApplication.processEvents()
