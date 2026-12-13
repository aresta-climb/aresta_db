# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes espelhados para geoespacial/cliente_overpass_fake.py."""

from __future__ import annotations

import pytest

from geoespacial.cliente_overpass_fake import ClienteOverpassFake
from geoespacial.transporte_http_streaming import ErroOperacaoGeoespacialCancelada


def test_fake_atende_por_coordenada_por_query_e_padrao() -> None:
    """Valida respostas registradas por coordenada, por trecho de query QL e padrão."""
    padrao = [{"type": "node", "id": 1, "lat": -19.5, "lon": -43.9}]
    por_coord = [{"type": "node", "id": 2, "lat": -20.0, "lon": -44.0}]
    por_query = [{"type": "way", "id": 3, "tags": {"waterway": "stream"}}]

    fake = ClienteOverpassFake(elementos_padrao=padrao)
    fake.registrar_resposta(-20.0, -44.0, por_coord)
    fake.registrar_resposta_query("waterway", por_query)

    assert fake.consultar_malha(-19.5, -43.9) == padrao
    progresso: list[tuple[str, int]] = []
    assert (
        fake.consultar_malha(
            -20.0,
            -44.0,
            ao_progresso=lambda m, p: progresso.append((m, p)),
        )
        == por_coord
    )
    assert (
        fake.executar_query_ql(
            '[out:json];way["waterway"];out geom;',
            ao_progresso=lambda m, p: progresso.append((m, p)),
        )
        == por_query
    )
    assert len(progresso) == 2
    assert fake.executar_query_ql("[out:json];node(1);out;") == padrao
    assert fake.historico_consultas == [(-19.5, -43.9), (-20.0, -44.0)]
    assert len(fake.historico_queries_ql) == 2


def test_fake_respeita_erro_simulado_e_cancelamento_cooperativo() -> None:
    """Valida simulação de erro e interrupção imediata por cancelamento."""
    fake_erro = ClienteOverpassFake(simular_erro=RuntimeError("Falha simulada Overpass"))
    with pytest.raises(RuntimeError, match="Falha simulada Overpass"):
        fake_erro.consultar_malha(-19.5, -43.9)
    with pytest.raises(RuntimeError, match="Falha simulada Overpass"):
        fake_erro.executar_query_ql("[out:json];out;")

    fake_canc = ClienteOverpassFake()
    with pytest.raises(ErroOperacaoGeoespacialCancelada):
        fake_canc.executar_query_ql(
            "[out:json];out;",
            verificador_cancelamento=lambda: True,
        )
    with pytest.raises(ErroOperacaoGeoespacialCancelada):
        fake_canc.consultar_malha(
            -19.5,
            -43.9,
            verificador_cancelamento=lambda: True,
        )

    import threading

    ev_in = threading.Event()
    ev_out = threading.Event()
    ev_out.set()
    fake_sync = ClienteOverpassFake(
        elementos_padrao=[{"type": "node", "id": 9, "lat": -20.0, "lon": -44.0}],
        evento_entrou=ev_in,
        evento_liberar=ev_out,
    )
    assert len(fake_sync.consultar_malha(-20.0, -44.0)) == 1
    assert ev_in.is_set() is True
