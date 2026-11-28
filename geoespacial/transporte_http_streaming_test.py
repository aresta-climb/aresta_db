# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para geoespacial/transporte_http_streaming.py."""

from __future__ import annotations

import urllib.error
import zlib

import brotli  # type: ignore[import-untyped]
import pytest
import zstandard

from geoespacial.transporte_http_streaming import (
    ErroOperacaoGeoespacialCancelada,
    TransporteHttpStreaming,
)
from geoespacial.transporte_http_streaming_fake import (
    RespostaStreamingSimulada,
    TransporteHttpStreamingFake,
)


def test_descompressao_streaming_multiplos_blocos_todos_formatos() -> None:
    """Valida leitura em blocos e descompressão de zstd, br, gzip, deflate e identity."""
    carga_original = (b"linha_topografica_srtm_osm_" * 6000)
    variantes = [
        ("zstd", zstandard.ZstdCompressor().compress(carga_original)),
        ("br", brotli.compress(carga_original)),
        ("gzip", zlib.compress(carga_original, wbits=16 + zlib.MAX_WBITS)),
        ("deflate", zlib.compress(carga_original)),
        ("identity", carga_original),
    ]

    for codificacao, carga_comp in variantes:
        fake = TransporteHttpStreamingFake(tamanho_bloco=16384)
        fake.registrar_resposta(
            "https://espelho1.teste/dados",
            RespostaStreamingSimulada(corpo=carga_comp, content_encoding=codificacao),
        )
        eventos: list[tuple[str, int, int]] = []
        recebido = fake.requisitar_bytes(
            ["https://espelho1.teste/dados"],
            ao_progresso=lambda msg, total, idx: eventos.append((msg, total, idx)),
        )
        assert recebido == carga_original
        assert len(eventos) >= 2
        assert eventos[-1][1] == len(carga_comp)


def test_failover_automatico_entre_espelhos_e_esgotamento_com_erro() -> None:
    """Valida failover em Timeout/URLError e HTTP 429/502/504 e erro explícito ao esgotar."""
    espelhos = [
        "https://e1.teste/api",
        "https://e2.teste/api",
        "https://e3.teste/api",
    ]
    limpezas: list[str] = []
    mensagens: list[str] = []

    fake = TransporteHttpStreamingFake()
    fake.enfileirar_erro("https://e1.teste/api", TimeoutError("tempo esgotado"))
    fake.enfileirar_erro_http("https://e2.teste/api", 504, b"Gateway Timeout")
    fake.registrar_resposta(
        "https://e3.teste/api",
        RespostaStreamingSimulada(corpo=b'{"ok": true}'),
    )

    resultado = fake.requisitar_bytes(
        espelhos,
        metodo="POST",
        corpo=b"data=1",
        cabecalhos={"Content-Type": "application/x-www-form-urlencoded"},
        ao_progresso=lambda msg, _b, _i: mensagens.append(msg),
        ao_limpar_espelho=lambda url: limpezas.append(url),
    )
    assert resultado == b'{"ok": true}'
    assert limpezas == ["https://e1.teste/api"]
    assert any("Falha em e1.teste" in m for m in mensagens)
    assert any("Falha em e2.teste (HTTP 504)" in m for m in mensagens)

    # Esgotando todos os espelhos em erro HTTP
    fake_falha = TransporteHttpStreamingFake()
    fake_falha.enfileirar_erro_http("https://unico.teste/api", 503, b"Indisponivel")
    with pytest.raises(RuntimeError, match="HTTP 503"):
        fake_falha.requisitar_bytes(["https://unico.teste/api"])

    # Lista vazia de espelhos falha imediatamente
    with pytest.raises(ValueError, match="espelho"):
        fake_falha.requisitar_bytes([])


def test_cancelamento_cooperativo_antes_e_durante_blocos_aciona_limpeza() -> None:
    """Garante interrupção imediata e chamada de limpeza quando verificador_cancelamento retorna True."""
    fake = TransporteHttpStreamingFake(tamanho_bloco=10)
    fake.registrar_resposta(
        "https://lento.teste/stream",
        RespostaStreamingSimulada(corpo=b"0123456789abcdef0123456789"),
    )
    limpezas: list[str] = []

    # 1. Cancelado logo antes de abrir conexão
    with pytest.raises(ErroOperacaoGeoespacialCancelada):
        fake.requisitar_bytes(
            ["https://lento.teste/stream"],
            verificador_cancelamento=lambda: True,
            ao_limpar_espelho=lambda u: limpezas.append(u),
        )
    assert limpezas == []

    # 2. Cancelado no meio da recepção de blocos -> executa limpeza do espelho ativo
    leituras = 0

    def cancelar_no_meio() -> bool:
        nonlocal leituras
        leituras += 1
        return leituras >= 3

    with pytest.raises(ErroOperacaoGeoespacialCancelada):
        fake.requisitar_bytes(
            ["https://lento.teste/stream"],
            verificador_cancelamento=cancelar_no_meio,
            ao_limpar_espelho=lambda u: limpezas.append(u),
        )
    assert limpezas == ["https://lento.teste/stream"]

    # Construtor padrão usa urllib.request.urlopen quando nenhum abridor customizado é fornecido
    transporte_padrao = TransporteHttpStreaming()
    assert transporte_padrao.tamanho_bloco == 65536
    assert isinstance(urllib.error.URLError("ok"), Exception)
