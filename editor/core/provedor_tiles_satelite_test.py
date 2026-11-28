# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para ProvedorTilesSatelite (BYOK em QSettings + cache de sessão)."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from editor.core.provedor_tiles_satelite import (
    ProvedorTilesSatelite,
    graus_para_tile_xyz,
    limites_graus_tile_xyz,
    listar_tiles_envelope,
)
from geoespacial.transporte_http_streaming_fake import (
    RespostaStreamingSimulada,
    TransporteHttpStreamingFake,
)


def _gerar_png_teste(cor: tuple[int, int, int]) -> bytes:
    img = Image.new("RGB", (256, 256), cor)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_conversao_web_mercator_tiles_e_envelope() -> None:
    tx, ty = graus_para_tile_xyz(-20.0812, -44.3215, 16)
    sul, oeste, norte, leste = limites_graus_tile_xyz(16, tx, ty)
    assert sul <= -20.0812 <= norte
    assert oeste <= -44.3215 <= leste

    tiles = listar_tiles_envelope(-20.082, -44.322, -20.080, -44.320, 16)
    assert (16, tx, ty) in tiles


def test_persistencia_chave_apenas_em_qsettings_local_e_cache_lru_sessao(
    tmp_path: Path,
) -> None:
    _app = QApplication.instance() or QApplication([])
    arq_ini = tmp_path / "preferencias_usuario.ini"
    pasta_database = tmp_path / "database_croqui"
    pasta_database.mkdir()

    prefs = QSettings(str(arq_ini), QSettings.Format.IniFormat)
    transporte = TransporteHttpStreamingFake()
    provedor = ProvedorTilesSatelite(
        configuracoes=prefs,
        transporte=transporte,
        capacidade_cache_memoria=2,
    )

    assert provedor.possui_chave_configurada() is False
    with pytest.raises(RuntimeError, match="chave"):
        provedor.obter_tile_bytes(16, 24700, 36800)

    provedor.definir_credencial_usuario("CHAVE_PESSOAL_AZURE_123")
    assert provedor.possui_chave_configurada() is True
    assert provedor.obter_chave_configurada() == "CHAVE_PESSOAL_AZURE_123"

    png_a = _gerar_png_teste((20, 60, 30))
    png_b = _gerar_png_teste((30, 70, 40))
    png_c = _gerar_png_teste((40, 80, 50))
    url_a = provedor.construir_url_tile(16, 10, 20)
    url_b = provedor.construir_url_tile(16, 11, 20)
    url_c = provedor.construir_url_tile(16, 12, 20)
    assert "microsoft.imagery" in url_a
    assert "CHAVE_PESSOAL_AZURE_123" in url_a

    transporte.registrar_resposta(url_a, RespostaStreamingSimulada(corpo=png_a))
    transporte.registrar_resposta(url_b, RespostaStreamingSimulada(corpo=png_b))
    transporte.registrar_resposta(url_c, RespostaStreamingSimulada(corpo=png_c))

    # Primeira leitura baixa da rede; segunda vem do cache LRU da sessão
    assert provedor.obter_tile_bytes(16, 10, 20) == png_a
    assert provedor.obter_tile_bytes(16, 10, 20) == png_a
    assert len(transporte.historico_requisicoes) == 1

    # Estoura capacidade_cache_memoria=2 -> descarta o mais antigo (16, 11, 20 se acessarmos 10 antes)
    assert provedor.obter_tile_bytes(16, 11, 20) == png_b
    assert provedor.obter_tile_bytes(16, 10, 20) == png_a  # promove (16, 10, 20) a mais recente
    assert provedor.obter_tile_bytes(16, 12, 20) == png_c  # remove (16, 11, 20)
    assert provedor.obter_tile_em_cache(16, 10, 20) == png_a
    assert provedor.obter_tile_em_cache(16, 11, 20) is None

    # Nenhum arquivo ou chave vazou para a pasta database do croqui
    assert list(pasta_database.iterdir()) == []

    # Template XYZ customizado também funciona e limpa cache ao trocar credencial
    provedor.definir_credencial_usuario(
        "TOKEN_XYZ",
        template_url="https://tiles.exemplo.org/{z}/{x}/{y}.png?key={chave}",
    )
    assert provedor.obter_tile_em_cache(16, 10, 20) is None
    assert (
        provedor.construir_url_tile(15, 1, 2)
        == "https://tiles.exemplo.org/15/1/2.png?key=TOKEN_XYZ"
    )
    provedor.limpar_credencial_usuario()
    assert provedor.possui_chave_configurada() is False


def test_carregamento_assincrono_em_worker_e_encerramento_limpo(
    tmp_path: Path, qtbot: object
) -> None:
    from typing import Any

    bot: Any = qtbot
    _app = QApplication.instance() or QApplication([])
    prefs = QSettings(str(tmp_path / "prefs_async.ini"), QSettings.Format.IniFormat)
    transporte = TransporteHttpStreamingFake()
    provedor = ProvedorTilesSatelite(configuracoes=prefs, transporte=transporte)
    provedor.definir_credencial_usuario("CHAVE_ASYNC")

    png = _gerar_png_teste((80, 90, 100))
    url_ok = provedor.construir_url_tile(15, 5, 6)
    transporte.registrar_resposta(url_ok, RespostaStreamingSimulada(corpo=png))

    recebidos: list[tuple[int, int, int, bytes]] = []
    erros: list[tuple[int, int, int, str]] = []
    provedor.tile_carregado.connect(
        lambda z, x, y, b: recebidos.append((z, x, y, b)),
    )
    provedor.erro_tile.connect(
        lambda z, x, y, m: erros.append((z, x, y, m)),
    )

    with bot.waitSignals([provedor.tile_carregado, provedor.erro_tile], timeout=5000):
        provedor.solicitar_tile_assincrono(15, 5, 6)
        provedor.solicitar_tile_assincrono(15, 5, 6)  # duplicada com worker ativo -> ignorada
        provedor.solicitar_tile_assincrono(15, 99, 99)  # URL não registrada -> erro HTTP 404

    provedor.aguardar_tarefas_em_andamento(timeout_ms=5000)

    # Nova solicitação já em cache emite imediatamente sem nova thread
    provedor.solicitar_tile_assincrono(15, 5, 6)

    # Inicia mais uma requisição e aciona encerrar() imediato para cobrir cancelamento cooperativo
    provedor.solicitar_tile_assincrono(15, 77, 88)
    provedor.encerrar()

    assert (15, 5, 6, png) in recebidos
    assert len(erros) >= 1
    assert erros[0][:3] == (15, 99, 99)
