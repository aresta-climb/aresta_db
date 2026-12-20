# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para geoespacial/cliente_overpass.py."""

from __future__ import annotations

import json
import zlib

import pytest

from geoespacial.cliente_overpass import (
    ESPELHOS_OVERPASS_PADRAO,
    RAIO_ANEL_3_KM_PADRAO,
    RAIO_ANEL_4_KM_PADRAO,
    ClienteOverpass,
    calcular_bbox_graus_por_raio,
    construir_query_overpass_malha_viaria,
)
from geoespacial.transporte_http_streaming import ErroOperacaoGeoespacialCancelada
from geoespacial.transporte_http_streaming_fake import (
    RespostaStreamingSimulada,
    TransporteHttpStreamingFake,
)


def test_executar_query_ql_com_failover_descompressao_e_progresso() -> None:
    """Valida execução Overpass QL via transporte streaming com failover e progresso percentual."""
    transporte = TransporteHttpStreamingFake(tamanho_bloco=32)
    transporte.enfileirar_erro_http(ESPELHOS_OVERPASS_PADRAO[0], 504, b"Timeout")
    payload = json.dumps(
        {"elements": [{"type": "way", "id": 101, "tags": {"highway": "path"}}]}
    ).encode("utf-8")
    transporte.registrar_resposta(
        ESPELHOS_OVERPASS_PADRAO[1],
        RespostaStreamingSimulada(
            corpo=zlib.compress(payload, wbits=16 + zlib.MAX_WBITS),
            content_encoding="gzip",
        ),
    )

    progresso: list[tuple[str, int]] = []
    cliente = ClienteOverpass(transporte=transporte)
    elementos = cliente.executar_query_ql(
        "[out:json];way(1);out geom;",
        ao_progresso=lambda msg, pct: progresso.append((msg, pct)),
        pct_inicio=10,
        pct_fim=50,
    )
    assert elementos == [{"type": "way", "id": 101, "tags": {"highway": "path"}}]
    assert any("Falha em lz4.overpass-api.de" in m for m, _ in progresso)
    assert all(10 <= p <= 50 for _, p in progresso)

    # consultar_malha com lista explícita de espelhos
    transporte.registrar_resposta(
        "https://espelho.malha/api/interpreter",
        RespostaStreamingSimulada(corpo=payload),
    )
    cliente_malha = ClienteOverpass(
        url_endpoint=["https://espelho.malha/api/interpreter"],
        transporte=transporte,
    )
    assert cliente_malha.timeout_segundos == 90
    assert RAIO_ANEL_3_KM_PADRAO == 150.0
    assert RAIO_ANEL_4_KM_PADRAO == 250.0
    query_malha = construir_query_overpass_malha_viaria(-20.0, -44.0)
    bbox_150 = calcular_bbox_graus_por_raio(-20.0, -44.0, 150.0)
    bbox_250 = calcular_bbox_graus_por_raio(-20.0, -44.0, 250.0)
    assert "[out:json][timeout:90];" in query_malha
    assert f'way["highway"="secondary"]({bbox_150});' in query_malha
    assert f'way["highway"="primary"]({bbox_250});' in query_malha
    assert f'way["highway"="motorway"]({bbox_250});' in query_malha
    assert len(cliente_malha.consultar_malha(-20.0, -44.0)) == 1


def test_cancelamento_aciona_kill_my_queries_resiliente_a_falha_no_kill() -> None:
    """Garante chamada best-effort a /kill_my_queries ao cancelar ou sofrer timeout."""
    transporte = TransporteHttpStreamingFake(tamanho_bloco=8)
    transporte.registrar_resposta(
        "https://overpass.teste/api/interpreter",
        RespostaStreamingSimulada(corpo=b'{"elements": [{"type": "node", "id": 1}]}'),
    )
    transporte.enfileirar_erro(
        "https://overpass.teste/api/kill_my_queries",
        TimeoutError("kill offline"),
    )

    cliente = ClienteOverpass(
        url_endpoint="https://overpass.teste/api/interpreter",
        transporte=transporte,
    )
    etapa = 0

    def cancelar_durante_leitura() -> bool:
        nonlocal etapa
        etapa += 1
        return etapa >= 2

    with pytest.raises(ErroOperacaoGeoespacialCancelada):
        cliente.executar_query_ql(
            "[out:json];node(1);out;",
            verificador_cancelamento=cancelar_durante_leitura,
        )

    urls_vistas = [r.url for r in transporte.historico_requisicoes]
    assert urls_vistas == [
        "https://overpass.teste/api/interpreter",
        "https://overpass.teste/api/kill_my_queries",
    ]
