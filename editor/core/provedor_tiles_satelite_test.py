# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para ProvedorTilesSatelite (Bing/Esri, QuadKey, supersampling e unzoom)."""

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
    ATRIBUICAO_PADRAO_BING,
    ATRIBUICAO_PADRAO_ESRI,
    CAPACIDADE_PADRAO_CACHE_MEMORIA,
    TEMPLATE_PADRAO_BING_AERIAL,
    TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY,
    ErroTileSateliteSemDados,
    ProvedorTilesSatelite,
    calcular_zoom_satelite_viewport,
    eh_tile_placeholder_sem_dados,
    graus_para_tile_xyz,
    limites_graus_tile_xyz,
    listar_tiles_envelope,
    validar_template_url_satelite,
    xyz_para_quadkey,
)
from geoespacial.transporte_http_streaming import TransporteHttpStreaming
from geoespacial.transporte_http_streaming_fake import (
    RespostaStreamingSimulada,
    TransporteHttpStreamingFake,
)


def _gerar_tile_colorido_valido(cor_base: tuple[int, int, int]) -> bytes:
    """Gera tile fotográfico realista com gradiente contínuo (não chapado)."""
    img = Image.new("RGB", (256, 256))
    r0, g0, b0 = cor_base
    pixels = [
        (
            (r0 + (x * 5 + y * 3) % 90) % 256,
            (g0 + (x * 7 + y * 11) % 95) % 256,
            (b0 + (x * 13 + y * 5) % 85) % 256,
        )
        for y in range(256)
        for x in range(256)
    ]
    img.putdata(pixels)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _gerar_tile_pancromatico_real_drone() -> bytes:
    """Simula ortofoto pancromática real com gradiente contínuo de terreno."""
    img = Image.new("L", (256, 256))
    pixels = [((x * 7 + y * 13 + (x * y) % 97) % 220) + 15 for y in range(256) for x in range(256)]
    img.putdata(pixels)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _gerar_tile_placeholder_esri_com_ponto_vermelho() -> bytes:
    """Reproduz fielmente o tile HTTP 200 da Esri em z=20 (cinza #CCCCCC + ponto vermelho de 57px)."""
    img = Image.new("RGB", (256, 256), (204, 204, 204))
    draw = ImageDraw.Draw(img)
    draw.rectangle((40, 118, 216, 132), fill=(110, 110, 110))
    draw.rectangle((124, 92, 131, 99), fill=(215, 45, 45))  # artefato vermelho real de ~64px
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _gerar_tile_no_tile_bege_indexado_bing() -> bytes:
    """Reproduz fielmente o tile HTTP 200 'no-tile' do Bing (modo P bege #F5F3EE + ícone central)."""
    rgb = Image.new("RGB", (256, 256), (245, 243, 238))
    draw = ImageDraw.Draw(rgb)
    draw.rectangle((116, 116, 140, 140), fill=(190, 188, 182))
    pal = rgb.convert("P", palette=Image.Palette.ADAPTIVE, colors=16)
    buf = io.BytesIO()
    pal.save(buf, format="PNG")
    return buf.getvalue()


def _gerar_tile_totalmente_transparente() -> bytes:
    img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_quadkey_web_mercator_e_supersampling_zoom_intermediario() -> None:
    assert xyz_para_quadkey(0, 0, 0) == ""
    assert xyz_para_quadkey(3, 3, 5) == "213"

    tx, ty = graus_para_tile_xyz(-20.1218, -44.3591, 18)
    qk = xyz_para_quadkey(18, tx, ty)
    assert len(qk) == 18
    assert set(qk).issubset({"0", "1", "2", "3"})

    sul, oeste, norte, leste = limites_graus_tile_xyz(18, tx, ty)
    assert sul <= -20.1218 <= norte
    assert oeste <= -44.3591 <= leste
    assert (18, tx, ty) in listar_tiles_envelope(-20.1225, -44.3600, -20.1210, -44.3580, 18)

    # Supersampling: em zoom intermediário (ex.: z_continuo ~ 17.45 -> ~0.82 m/px), já puxa z=18!
    assert calcular_zoom_satelite_viewport(-20.12, metros_por_pixel_tela=500.0) == 10
    assert calcular_zoom_satelite_viewport(-20.12, metros_por_pixel_tela=1.10) == 17
    assert calcular_zoom_satelite_viewport(-20.12, metros_por_pixel_tela=0.82) == 18
    assert calcular_zoom_satelite_viewport(-20.12, metros_por_pixel_tela=0.01) == 23


def test_deteccao_universal_placeholders_esri_com_vermelho_e_bing_bege_vs_reais() -> None:
    assert eh_tile_placeholder_sem_dados(b"") is True
    assert eh_tile_placeholder_sem_dados(b"corrompido") is True
    assert eh_tile_placeholder_sem_dados(_gerar_tile_totalmente_transparente()) is True
    assert eh_tile_placeholder_sem_dados(_gerar_tile_placeholder_esri_com_ponto_vermelho()) is True
    assert eh_tile_placeholder_sem_dados(_gerar_tile_no_tile_bege_indexado_bing()) is True

    assert eh_tile_placeholder_sem_dados(_gerar_tile_colorido_valido((40, 95, 55))) is False
    assert eh_tile_placeholder_sem_dados(_gerar_tile_pancromatico_real_drone()) is False


def test_validacao_templates_quadkey_xyz_e_tms() -> None:
    assert (
        validar_template_url_satelite("  https://ecn.t0.tiles.virtualearth.net/tiles/a{q}.jpeg  ")
        == "https://ecn.t0.tiles.virtualearth.net/tiles/a{q}.jpeg"
    )
    assert (
        validar_template_url_satelite("http://127.0.0.1:8000/drone/{z}/{x}/{tms_y}.png")
        == "http://127.0.0.1:8000/drone/{z}/{x}/{tms_y}.png"
    )

    with pytest.raises(ValueError, match="http:// ou https://"):
        validar_template_url_satelite("file:///C:/drones/{z}/{x}/{y}.png")

    with pytest.raises(ValueError, match=r"\{q\}.*\{z\}"):
        validar_template_url_satelite("https://exemplo.com/tiles/{x}/{y}.png")

    with pytest.raises(ValueError, match=r"\{y\} ou \{tms_y\}"):
        validar_template_url_satelite("https://exemplo.com/tiles/{z}/{x}.png")

    with pytest.raises(ValueError, match="Placeholder inválido"):
        validar_template_url_satelite("https://exemplo.com/{z}/{x}/{y}/{invalido}.png")


def test_provedor_bing_padrao_alternancia_esri_custom_cache_amplo_e_unzoom(
    tmp_path: Path,
) -> None:
    _app = QApplication.instance() or QApplication([])
    arq_ini = tmp_path / "prefs_editor.ini"
    prefs = QSettings(str(arq_ini), QSettings.Format.IniFormat)
    prefs.setValue("navegacao/satelite_chave_api", "CHAVE_LEGADA_AZURE")
    prefs.sync()

    transporte = TransporteHttpStreamingFake()
    provedor = ProvedorTilesSatelite(configuracoes=prefs, transporte=transporte)

    assert CAPACIDADE_PADRAO_CACHE_MEMORIA == 4096
    assert prefs.value("navegacao/satelite_chave_api", None) is None
    assert provedor.usa_fonte_padrao_bing() is True
    assert provedor.usa_fonte_padrao_esri() is False
    assert provedor.obter_template_url() == TEMPLATE_PADRAO_BING_AERIAL
    assert provedor.obter_texto_atribuicao() == ATRIBUICAO_PADRAO_BING
    assert "/tiles/a213.jpeg" in provedor.construir_url_tile(3, 3, 5)

    # Alterna para Esri World Imagery e valida URL /tile/{z}/{y}/{x} + atribuição Esri
    provedor.definir_template_url_customizado(TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY)
    assert provedor.usa_fonte_padrao_esri() is True
    assert provedor.usa_fonte_padrao_bing() is False
    assert provedor.obter_texto_atribuicao() == ATRIBUICAO_PADRAO_ESRI
    assert provedor.construir_url_tile(18, 98800, 147200).endswith("/tile/18/147200/98800")

    # Alterna para URL customizada HTTP (drone/TMS) e depois restaura padrão Bing
    provedor.definir_template_url_customizado("http://127.0.0.1:8080/drone/{z}/{x}/{tms_y}.png")
    assert provedor.usa_fonte_padrao_bing() is False
    assert provedor.usa_fonte_padrao_esri() is False
    assert "127.0.0.1:8080" in provedor.obter_texto_atribuicao()

    provedor.definir_template_url_customizado(TEMPLATE_PADRAO_BING_AERIAL)
    assert provedor.usa_fonte_padrao_bing() is True
    provedor.definir_template_url_customizado(TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY)
    provedor.restaurar_fonte_padrao()
    assert provedor.usa_fonte_padrao_bing() is True

    # Reuso de filhos (z+1) e netos (z+2) completos em cache durante unzoom + LRU
    prov_lru = ProvedorTilesSatelite(
        configuracoes=prefs,
        transporte=transporte,
        capacidade_cache_memoria=20,
    )
    assert prov_lru.obter_descendentes_completos_em_cache(18, 10, 20) is None
    assert prov_lru.obter_descendentes_completos_em_cache(23, 0, 0) is None

    # Popula apenas 3 dos 4 filhos em z=19 -> incompleto, retorna None
    for dx, dy in ((0, 0), (1, 0), (0, 1)):
        u = prov_lru.construir_url_tile(19, 20 + dx, 40 + dy)
        transporte.registrar_resposta(
            u, RespostaStreamingSimulada(corpo=_gerar_tile_colorido_valido((30 + dx * 10, 70, 50)))
        )
        prov_lru.obter_tile_bytes(19, 20 + dx, 40 + dy)
    assert prov_lru.obter_descendentes_completos_em_cache(18, 10, 20) is None

    # Popula o 4º filho (1, 1) -> agora z=18 (10, 20) tem 100% dos 4 filhos z=19 em cache!
    u4 = prov_lru.construir_url_tile(19, 21, 41)
    transporte.registrar_resposta(
        u4, RespostaStreamingSimulada(corpo=_gerar_tile_colorido_valido((60, 80, 55)))
    )
    prov_lru.obter_tile_bytes(19, 21, 41)
    filhos = prov_lru.obter_descendentes_completos_em_cache(18, 10, 20)
    assert filhos is not None
    assert len(filhos) == 4

    # Popula todos os 16 netos em z=20 para o pai z=18 (5, 5) -> reutiliza em delta=2!
    for dx in range(4):
        for dy in range(4):
            un = prov_lru.construir_url_tile(20, 20 + dx, 20 + dy)
            transporte.registrar_resposta(
                un,
                RespostaStreamingSimulada(
                    corpo=_gerar_tile_colorido_valido((20 + dx * 5, 40 + dy * 5, 60))
                ),
            )
            prov_lru.obter_tile_bytes(20, 20 + dx, 20 + dy)
    netos = prov_lru.obter_descendentes_completos_em_cache(18, 5, 5)
    assert netos is not None
    assert len(netos) == 16

    # Inserir 21º tile estoura capacidade_cache_memoria=20 (evicção LRU do mais antigo)
    u_extra = prov_lru.construir_url_tile(16, 1, 1)
    transporte.registrar_resposta(
        u_extra, RespostaStreamingSimulada(corpo=_gerar_tile_colorido_valido((90, 90, 40)))
    )
    prov_lru.obter_tile_bytes(16, 1, 1)
    assert prov_lru.obter_tile_em_cache(16, 1, 1) is not None


def test_quadtree_ancestral_poda_automatica_404_placeholder_e_erro_transiente_503(
    tmp_path: Path,
    qtbot: Any,
) -> None:
    _app = QApplication.instance() or QApplication([])
    prefs = QSettings(str(tmp_path / "prefs_quad.ini"), QSettings.Format.IniFormat)
    transporte = TransporteHttpStreamingFake()
    provedor = ProvedorTilesSatelite(configuracoes=prefs, transporte=transporte)

    tile_z18 = _gerar_tile_colorido_valido((35, 85, 40))
    placeholder_z19 = _gerar_tile_placeholder_esri_com_ponto_vermelho()

    url_z18 = provedor.construir_url_tile(18, 100, 200)
    url_z19_placeholder = provedor.construir_url_tile(19, 200, 400)
    url_z19_404 = provedor.construir_url_tile(19, 201, 400)
    url_z18_503 = provedor.construir_url_tile(18, 55, 66)
    url_z18_ok = provedor.construir_url_tile(18, 101, 200)

    transporte.registrar_resposta(url_z18, RespostaStreamingSimulada(corpo=tile_z18))
    transporte.registrar_resposta(url_z18_ok, RespostaStreamingSimulada(corpo=tile_z18))
    transporte.registrar_resposta(
        url_z19_placeholder, RespostaStreamingSimulada(corpo=placeholder_z19)
    )
    transporte.enfileirar_erro_http(url_z19_404, 404, b"Not Found")
    transporte.enfileirar_erro_http(url_z18_503, 503, b"Service Unavailable")

    assert provedor.obter_melhor_tile_ou_ancestral_em_cache(21, 800, 1600) is None
    assert provedor.obter_tile_bytes(18, 100, 200) == tile_z18
    assert provedor.obter_tile_bytes(18, 100, 200) == tile_z18
    assert provedor.obter_melhor_tile_ou_ancestral_em_cache(21, 800, 1600) == (
        18,
        100,
        200,
        tile_z18,
    )

    with pytest.raises(ErroTileSateliteSemDados):
        provedor.obter_tile_bytes(19, 200, 400)
    assert provedor.possui_ancestral_sem_dados(22, 1600, 3200) is True
    with pytest.raises(ErroTileSateliteSemDados):
        provedor.obter_tile_bytes(20, 400, 800)

    qtd_reqs_antes = len(transporte.historico_requisicoes)
    provedor.solicitar_tile_assincrono(22, 1600, 3200)
    assert len(transporte.historico_requisicoes) == qtd_reqs_antes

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
    provedor.solicitar_tile_assincrono(18, 100, 200)

    assert (18, 101, 200) in carregados
    assert (18, 100, 200) in carregados
    assert (19, 201, 400) in indisponiveis
    assert any(e[:3] == (18, 55, 66) for e in erros_transientes)
    assert provedor.possui_ancestral_sem_dados(18, 55, 66) is False

    entrou_em_voo = threading.Event()
    liberar_voo = threading.Event()

    class _StreamLento(io.BytesIO):
        status = 200
        headers: dict[str, str] = {}

    def _abridor_controlado(_req: Any, timeout: float = 20.0) -> Any:
        _ = timeout
        entrou_em_voo.set()
        liberar_voo.wait(timeout=2.0)
        return _StreamLento(tile_z18)

    prov_lento = ProvedorTilesSatelite(
        configuracoes=prefs,
        transporte=TransporteHttpStreaming(abridor_url=_abridor_controlado),
    )
    prov_lento.solicitar_tile_assincrono(17, 10, 20)
    assert entrou_em_voo.wait(timeout=2.0) is True
    prov_lento.solicitar_tile_assincrono(17, 10, 20)
    liberar_voo.set()
    prov_lento.encerrar()
