# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para ProvedorTilesSatelite (Esri pré-integrado, Quadtree e fonte HTTP)."""

from __future__ import annotations

import io
import threading
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageDraw
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from editor.core.provedor_tiles_satelite import (
    ATRIBUICAO_PADRAO_ESRI,
    TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY,
    ErroTileSateliteSemDados,
    ProvedorTilesSatelite,
    calcular_zoom_satelite_viewport,
    eh_tile_placeholder_sem_dados,
    graus_para_tile_xyz,
    limites_graus_tile_xyz,
    listar_tiles_envelope,
    validar_template_url_satelite,
)
from geoespacial.transporte_http_streaming import TransporteHttpStreaming
from geoespacial.transporte_http_streaming_fake import (
    RespostaStreamingSimulada,
    TransporteHttpStreamingFake,
)


def _gerar_tile_colorido_valido(cor_base: tuple[int, int, int]) -> bytes:
    img = Image.new("RGB", (256, 256), cor_base)
    draw = ImageDraw.Draw(img)
    draw.rectangle((20, 20, 180, 180), fill=(cor_base[0] + 25, cor_base[1] + 10, cor_base[2]))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _gerar_tile_pancromatico_real_drone() -> bytes:
    """Simula ortofoto pancromática real com gradiente contínuo de terreno (não chapada)."""
    img = Image.new("L", (256, 256))
    pixels = [((x * 7 + y * 13 + (x * y) % 97) % 220) + 15 for y in range(256) for x in range(256)]
    img.putdata(pixels)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _gerar_tile_placeholder_esri_sem_dados() -> bytes:
    """Simula o tile HTTP 200 cinza 'Map data not yet available' retornado pelo ArcGIS."""
    img = Image.new("RGB", (256, 256), (204, 204, 204))
    draw = ImageDraw.Draw(img)
    draw.rectangle((40, 118, 216, 132), fill=(110, 110, 110))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _gerar_tile_totalmente_transparente() -> bytes:
    img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_conversao_web_mercator_e_calculo_zoom_dinamico_ate_23() -> None:
    tx, ty = graus_para_tile_xyz(-20.1218, -44.3591, 18)
    sul, oeste, norte, leste = limites_graus_tile_xyz(18, tx, ty)
    assert sul <= -20.1218 <= norte
    assert oeste <= -44.3591 <= leste

    tiles = listar_tiles_envelope(-20.1225, -44.3600, -20.1210, -44.3580, 18)
    assert (18, tx, ty) in tiles

    # Visão afastada limita no piso z=10; visão sub-centimétrica de drone alcança até z=23
    assert calcular_zoom_satelite_viewport(-20.12, metros_por_pixel_tela=500.0) == 10
    assert calcular_zoom_satelite_viewport(-20.12, metros_por_pixel_tela=0.56) == 18
    assert calcular_zoom_satelite_viewport(-20.12, metros_por_pixel_tela=0.28) == 19
    assert calcular_zoom_satelite_viewport(-20.12, metros_por_pixel_tela=0.01) == 23


def test_deteccao_deterministica_de_placeholder_sem_dados_vs_fotos_reais() -> None:
    assert eh_tile_placeholder_sem_dados(b"") is True
    assert eh_tile_placeholder_sem_dados(b"bytes_corrompidos_nao_imagem") is True
    assert eh_tile_placeholder_sem_dados(_gerar_tile_totalmente_transparente()) is True
    assert eh_tile_placeholder_sem_dados(_gerar_tile_placeholder_esri_sem_dados()) is True

    assert eh_tile_placeholder_sem_dados(_gerar_tile_colorido_valido((40, 95, 55))) is False
    assert eh_tile_placeholder_sem_dados(_gerar_tile_pancromatico_real_drone()) is False


def test_validacao_estrita_template_http_https_e_placeholders() -> None:
    url_ok = validar_template_url_satelite("  http://127.0.0.1:8000/drone/{z}/{x}/{tms_y}.png  ")
    assert url_ok == "http://127.0.0.1:8000/drone/{z}/{x}/{tms_y}.png"

    with pytest.raises(ValueError, match="http:// ou https://"):
        validar_template_url_satelite("file:///C:/drones/{z}/{x}/{y}.png")

    with pytest.raises(ValueError, match=r"\{z\}"):
        validar_template_url_satelite("https://exemplo.com/tiles/{x}/{y}.png")

    with pytest.raises(ValueError, match=r"\{y\} ou \{tms_y\}"):
        validar_template_url_satelite("https://exemplo.com/tiles/{z}/{x}.png")

    with pytest.raises(ValueError, match="Placeholder inválido"):
        validar_template_url_satelite("https://exemplo.com/{z}/{x}/{y}/{desconhecido}.png")


def test_provedor_esri_pre_integrado_sem_chave_customizacao_http_e_lru(
    tmp_path: Path,
) -> None:
    _app = QApplication.instance() or QApplication([])
    arq_ini = tmp_path / "prefs_editor.ini"
    pasta_database = tmp_path / "database_croqui"
    pasta_database.mkdir()

    prefs = QSettings(str(arq_ini), QSettings.Format.IniFormat)
    prefs.setValue("navegacao/satelite_chave_api", "CHAVE_LEGADA_AZURE")
    prefs.sync()

    transporte = TransporteHttpStreamingFake()
    provedor = ProvedorTilesSatelite(
        configuracoes=prefs,
        transporte=transporte,
        capacidade_cache_memoria=2,
    )

    # Limpa chave legada Azure automaticamente e já inicia pronto com Esri World Imagery
    assert prefs.value("navegacao/satelite_chave_api", None) is None
    assert provedor.usa_fonte_padrao_esri() is True
    assert provedor.obter_template_url() == TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY
    assert provedor.obter_texto_atribuicao() == ATRIBUICAO_PADRAO_ESRI

    # Esri usa ordem /tile/{z}/{y}/{x}
    url_a = provedor.construir_url_tile(18, 98800, 147200)
    assert url_a.endswith("/tile/18/147200/98800")

    url_b = provedor.construir_url_tile(18, 98801, 147200)
    url_c = provedor.construir_url_tile(18, 98802, 147200)
    tile_a = _gerar_tile_colorido_valido((30, 80, 45))
    tile_b = _gerar_tile_colorido_valido((45, 90, 50))
    tile_c = _gerar_tile_colorido_valido((55, 100, 60))

    transporte.registrar_resposta(url_a, RespostaStreamingSimulada(corpo=tile_a))
    transporte.registrar_resposta(url_b, RespostaStreamingSimulada(corpo=tile_b))
    transporte.registrar_resposta(url_c, RespostaStreamingSimulada(corpo=tile_c))

    assert provedor.obter_tile_bytes(18, 98800, 147200) == tile_a
    assert provedor.obter_tile_bytes(18, 98800, 147200) == tile_a
    assert len(transporte.historico_requisicoes) == 1

    # Evicção LRU com capacidade=2
    assert provedor.obter_tile_bytes(18, 98801, 147200) == tile_b
    assert provedor.obter_tile_bytes(18, 98800, 147200) == tile_a
    assert provedor.obter_tile_bytes(18, 98802, 147200) == tile_c
    assert provedor.obter_tile_em_cache(18, 98800, 147200) == tile_a
    assert provedor.obter_tile_em_cache(18, 98801, 147200) is None
    assert list(pasta_database.iterdir()) == []

    # Fonte customizada HTTP com {tms_y} (ex.: drone local) e restauração ao padrão Esri
    provedor.definir_template_url_customizado("http://127.0.0.1:8080/ortofoto/{z}/{x}/{tms_y}.png")
    assert provedor.usa_fonte_padrao_esri() is False
    assert "127.0.0.1:8080" in provedor.obter_texto_atribuicao()
    assert provedor.obter_tile_em_cache(18, 98800, 147200) is None
    assert (
        provedor.construir_url_tile(10, 5, 12)
        == f"http://127.0.0.1:8080/ortofoto/10/5/{(1 << 10) - 1 - 12}.png"
    )

    # Informar explicitamente a própria URL padrão Esri ou chamar restaurar_fonte_padrao restaura Esri
    provedor.definir_template_url_customizado(TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY)
    assert provedor.usa_fonte_padrao_esri() is True
    provedor.definir_template_url_customizado("https://tiles.exemplo.org/{z}/{x}/{y}.jpg")
    provedor.restaurar_fonte_padrao()
    assert provedor.usa_fonte_padrao_esri() is True
    assert provedor.obter_texto_atribuicao() == ATRIBUICAO_PADRAO_ESRI


def test_quadtree_ancestral_poda_automatica_404_placeholder_e_erro_transiente_503(
    tmp_path: Path,
    qtbot: Any,
) -> None:
    _app = QApplication.instance() or QApplication([])
    prefs = QSettings(str(tmp_path / "prefs_quad.ini"), QSettings.Format.IniFormat)
    transporte = TransporteHttpStreamingFake()
    provedor = ProvedorTilesSatelite(configuracoes=prefs, transporte=transporte)

    tile_z18 = _gerar_tile_colorido_valido((35, 85, 40))
    placeholder_z19 = _gerar_tile_placeholder_esri_sem_dados()

    # Coordenada pai em z=18: (100, 200) -> filhos em z=19: (200, 400), em z=20: (400, 800)
    url_z18 = provedor.construir_url_tile(18, 100, 200)
    url_z19_placeholder = provedor.construir_url_tile(19, 200, 400)
    url_z19_404 = provedor.construir_url_tile(19, 201, 400)
    url_z18_503 = provedor.construir_url_tile(18, 55, 66)

    transporte.registrar_resposta(url_z18, RespostaStreamingSimulada(corpo=tile_z18))
    transporte.registrar_resposta(
        url_z19_placeholder, RespostaStreamingSimulada(corpo=placeholder_z19)
    )
    transporte.enfileirar_erro_http(url_z19_404, 404, b"Not Found")
    transporte.enfileirar_erro_http(url_z18_503, 503, b"Service Unavailable")

    assert provedor.obter_melhor_tile_ou_ancestral_em_cache(21, 800, 1600) is None

    # Carrega z=18 válido; consulta em z=21 retorna o ancestral z=18 em cache para overzoom suave
    assert provedor.obter_tile_bytes(18, 100, 200) == tile_z18
    anc = provedor.obter_melhor_tile_ou_ancestral_em_cache(21, 800, 1600)
    assert anc == (18, 100, 200, tile_z18)

    # Placeholder HTTP 200 em z=19 levanta ErroTileSateliteSemDados e poda z=20..23 naquele quadrante
    with pytest.raises(ErroTileSateliteSemDados):
        provedor.obter_tile_bytes(19, 200, 400)
    assert provedor.possui_ancestral_sem_dados(19, 200, 400) is True
    assert provedor.possui_ancestral_sem_dados(22, 1600, 3200) is True
    with pytest.raises(ErroTileSateliteSemDados):
        provedor.obter_tile_bytes(20, 400, 800)

    # Solicitação assíncrona de descendente podado não dispara nenhuma requisição HTTP
    qtd_reqs_antes = len(transporte.historico_requisicoes)
    provedor.solicitar_tile_assincrono(22, 1600, 3200)
    assert len(transporte.historico_requisicoes) == qtd_reqs_antes

    # Assíncrono: tile válido inédito, 404 (tile_indisponivel) e 503 (erro_tile sem envenenar)
    tile_async_ok = _gerar_tile_colorido_valido((25, 70, 95))
    url_z18_ok = provedor.construir_url_tile(18, 101, 200)
    transporte.registrar_resposta(url_z18_ok, RespostaStreamingSimulada(corpo=tile_async_ok))

    indisponiveis: list[tuple[int, int, int]] = []
    erros_transientes: list[tuple[int, int, int, str]] = []
    carregados: list[tuple[int, int, int]] = []

    provedor.tile_indisponivel.connect(lambda z, x, y: indisponiveis.append((z, x, y)))
    provedor.erro_tile.connect(lambda z, x, y, m: erros_transientes.append((z, x, y, m)))
    provedor.tile_carregado.connect(lambda z, x, y, _b: carregados.append((z, x, y)))

    with qtbot.waitSignals(
        [provedor.tile_carregado, provedor.tile_indisponivel, provedor.erro_tile],
        timeout=5000,
    ):
        provedor.solicitar_tile_assincrono(18, 101, 200)
        provedor.solicitar_tile_assincrono(19, 201, 400)
        provedor.solicitar_tile_assincrono(18, 55, 66)

    provedor.aguardar_tarefas_em_andamento(timeout_ms=5000)

    assert (18, 101, 200) in carregados
    assert (19, 201, 400) in indisponiveis
    assert provedor.possui_ancestral_sem_dados(20, 402, 800) is True
    assert any(e[:3] == (18, 55, 66) for e in erros_transientes)
    assert provedor.possui_ancestral_sem_dados(18, 55, 66) is False

    # Tile já em cache emite imediatamente sem abrir thread
    provedor.solicitar_tile_assincrono(18, 100, 200)
    assert (18, 100, 200) in carregados

    # Deduplicação determinística de requisição concorrente em voo + encerrar() cooperativo
    entrou_em_voo = threading.Event()
    liberar_voo = threading.Event()

    class _StreamLento(io.BytesIO):
        status = 200
        headers: dict[str, str] = {}

    def _abridor_controlado(_req: Any, timeout: float = 20.0) -> Any:
        _ = timeout
        entrou_em_voo.set()
        liberar_voo.wait(timeout=2.0)
        return _StreamLento(tile_async_ok)

    prov_lento = ProvedorTilesSatelite(
        configuracoes=prefs,
        transporte=TransporteHttpStreaming(abridor_url=_abridor_controlado),
    )
    prov_lento.solicitar_tile_assincrono(17, 10, 20)
    assert entrou_em_voo.wait(timeout=2.0) is True
    prov_lento.solicitar_tile_assincrono(17, 10, 20)  # dedup determinístico em voo
    liberar_voo.set()
    prov_lento.encerrar()
