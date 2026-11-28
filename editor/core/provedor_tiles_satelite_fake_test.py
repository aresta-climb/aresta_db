# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes espelhados 1:1 para ProvedorTilesSateliteFake."""

from __future__ import annotations

import io

import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication

from editor.core.provedor_tiles_satelite_fake import ProvedorTilesSateliteFake


def test_fake_satelite_gera_tiles_png_deterministicos_e_simula_falhas() -> None:
    _app = QApplication.instance() or QApplication([])
    fake = ProvedorTilesSateliteFake()
    assert fake.possui_chave_configurada() is False

    with pytest.raises(RuntimeError, match="chave"):
        fake.obter_tile_bytes(16, 1, 2)

    fake.definir_credencial_usuario("CHAVE_TESTE")
    assert fake.possui_chave_configurada() is True
    assert fake.obter_chave_configurada() == "CHAVE_TESTE"

    dados = fake.obter_tile_bytes(16, 1, 2)
    img = Image.open(io.BytesIO(dados))
    assert img.size == (256, 256)
    assert fake.obter_tile_em_cache(16, 1, 2) == dados

    recebidos: list[tuple[int, int, int, int]] = []
    erros: list[tuple[int, int, int, str]] = []
    fake.tile_carregado.connect(lambda z, x, y, b: recebidos.append((z, x, y, len(b))))
    fake.erro_tile.connect(lambda z, x, y, m: erros.append((z, x, y, m)))

    fake.solicitar_tile_assincrono(16, 3, 4)
    fake.configurar_falha_tile(16, 8, 9, "HTTP 401 chave inválida")
    fake.solicitar_tile_assincrono(16, 8, 9)
    fake.aguardar_tarefas_em_andamento()
    fake.limpar_credencial_usuario()
    fake.encerrar()

    assert recebidos == [(16, 3, 4, len(fake.gerar_png_sintetico(16, 3, 4)))]
    assert erros == [(16, 8, 9, "HTTP 401 chave inválida")]
    assert fake.possui_chave_configurada() is False
