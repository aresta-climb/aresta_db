# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes espelhados 1:1 para ProvedorTilesSateliteFake."""

from __future__ import annotations

import io

import pytest
from PIL import Image
from PySide6.QtWidgets import QApplication

from editor.core.provedor_tiles_satelite import (
    ATRIBUICAO_PADRAO_ESRI,
    TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY,
    ErroTileSateliteSemDados,
)
from editor.core.provedor_tiles_satelite_fake import ProvedorTilesSateliteFake


def test_fake_satelite_paridade_contrato_esri_quadtree_poda_e_falhas() -> None:
    _app = QApplication.instance() or QApplication([])
    fake = ProvedorTilesSateliteFake(zoom_maximo_nativo=19)

    assert fake.usa_fonte_padrao_esri() is True
    assert fake.obter_template_url() == TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY
    assert fake.obter_texto_atribuicao() == ATRIBUICAO_PADRAO_ESRI
    assert fake.construir_url_tile(18, 10, 20).endswith("/tile/18/20/10")
    assert fake.obter_melhor_tile_ou_ancestral_em_cache(20, 40, 80) is None

    # Funciona de fábrica sem chave e armazena tile para busca de ancestral na Quadtree
    dados_z18 = fake.obter_tile_bytes(18, 10, 20)
    img = Image.open(io.BytesIO(dados_z18))
    assert img.size == (256, 256)
    assert fake.obter_tile_em_cache(18, 10, 20) == dados_z18
    assert fake.obter_tile_bytes(18, 10, 20) == dados_z18
    assert fake.obter_melhor_tile_ou_ancestral_em_cache(20, 40, 80) == (
        18,
        10,
        20,
        dados_z18,
    )

    # Teto nativo (> 19) ou quadrante marcado sem dados emite tile_indisponivel e poda descendentes
    recebidos: list[tuple[int, int, int, int]] = []
    indisponiveis: list[tuple[int, int, int]] = []
    erros: list[tuple[int, int, int, str]] = []
    fake.tile_carregado.connect(lambda z, x, y, b: recebidos.append((z, x, y, len(b))))
    fake.tile_indisponivel.connect(lambda z, x, y: indisponiveis.append((z, x, y)))
    fake.erro_tile.connect(lambda z, x, y, m: erros.append((z, x, y, m)))

    fake.solicitar_tile_assincrono(18, 10, 20)  # já em cache
    fake.solicitar_tile_assincrono(19, 20, 40)  # dentro do teto -> carrega
    fake.solicitar_tile_assincrono(20, 40, 80)  # acima de zoom_maximo_nativo=19 -> indisponível
    fake.solicitar_tile_assincrono(21, 80, 160)  # podado pelo pai (20, 40, 80) -> ignorado!

    fake.configurar_tile_sem_dados(17, 5, 6)
    with pytest.raises(ErroTileSateliteSemDados):
        fake.obter_tile_bytes(18, 10, 12)

    fake.configurar_falha_tile(16, 8, 9, "HTTP 503 indisponível")
    fake.solicitar_tile_assincrono(16, 8, 9)
    fake.aguardar_tarefas_em_andamento()

    assert (18, 10, 20, len(dados_z18)) in recebidos
    assert any(r[:3] == (19, 20, 40) for r in recebidos)
    assert indisponiveis == [(20, 40, 80)]
    assert erros == [(16, 8, 9, "HTTP 503 indisponível")]

    # Customização de URL HTTP e restauração ao padrão Esri
    fake.definir_template_url_customizado("http://127.0.0.1:8000/drone/{z}/{x}/{tms_y}.png")
    assert fake.usa_fonte_padrao_esri() is False
    assert "127.0.0.1:8000" in fake.obter_texto_atribuicao()
    assert fake.obter_tile_em_cache(18, 10, 20) is None

    fake.definir_template_url_customizado(TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY)
    assert fake.usa_fonte_padrao_esri() is True
    fake.definir_template_url_customizado("https://tiles.exemplo.org/{z}/{x}/{y}.png")
    fake.restaurar_fonte_padrao()
    assert fake.usa_fonte_padrao_esri() is True
    fake.encerrar()
