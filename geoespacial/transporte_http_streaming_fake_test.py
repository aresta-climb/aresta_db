# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes espelhados do contrato de geoespacial/transporte_http_streaming_fake.py."""

from __future__ import annotations

import pytest

from geoespacial.transporte_http_streaming_fake import (
    RespostaStreamingSimulada,
    TransporteHttpStreamingFake,
)


def test_fake_registra_historico_de_requisicoes_e_consome_fila_de_falhas() -> None:
    """Valida que o Fake consome erros enfileirados em ordem FIFO e registra cabeçalhos/método."""
    fake = TransporteHttpStreamingFake()
    fake.enfileirar_erro_http("https://espelho.a/tile", 429, b"Rate limit")
    fake.registrar_resposta(
        "https://espelho.a/tile",
        RespostaStreamingSimulada(corpo=b"PNG_DATA"),
    )

    # Primeira tentativa no espelho A falha com 429; segunda tentativa (ou próximo espelho) sucede
    dados = fake.requisitar_bytes(
        ["https://espelho.a/tile", "https://espelho.a/tile"],
        cabecalhos={"X-Teste": "1"},
    )
    assert dados == b"PNG_DATA"
    assert len(fake.historico_requisicoes) == 2
    assert fake.historico_requisicoes[0].url == "https://espelho.a/tile"
    assert fake.historico_requisicoes[0].metodo == "GET"
    assert fake.historico_requisicoes[0].cabecalhos["X-teste"] == "1"


def test_fake_levanta_erro_404_para_url_nao_registrada_sem_resposta_padrao() -> None:
    """Garante fail-fast determinístico quando uma URL inesperada é requisitada sem cadastro."""
    fake = TransporteHttpStreamingFake()
    with pytest.raises(RuntimeError, match="HTTP 404"):
        fake.requisitar_bytes(["https://nao-cadastrada.teste/x"])

    # Com resposta padrão configurada, atende URLs genéricas
    fake_padrao = TransporteHttpStreamingFake(
        resposta_padrao=RespostaStreamingSimulada(corpo=b"PADRAO")
    )
    assert fake_padrao.requisitar_bytes(["https://qualquer.teste/y"]) == b"PADRAO"
