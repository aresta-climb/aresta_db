# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Fake determinístico em memória para ClienteTerrarium (gera tiles PNG sintéticos z=14)."""

from __future__ import annotations

import re
import urllib.request
from collections.abc import Callable
from typing import Any

from geoespacial.cliente_terrarium import (
    TAMANHO_TILE_PX,
    URL_BASE_TERRARIUM_PADRAO,
    ZOOM_TERRARIUM_PADRAO,
    ClienteTerrarium,
    codificar_png_terrarium,
    pixel_global_para_coordenada,
)
from geoespacial.transporte_http_streaming_fake import (
    RespostaStreamingSimulada,
    TransporteHttpStreamingFake,
)

_PADRAO_URL_TILE = re.compile(r"/(\d+)/(\d+)/(\d+)\.png$")


class ClienteTerrariumFake(ClienteTerrarium):
    """Fake determinístico para elevação Terrarium usando função analítica $z(lat, lon)$."""

    def __init__(
        self,
        *,
        funcao_elevacao: Callable[[float, float], float] | None = None,
        cota_constante: float = 1000.0,
        zoom: int = ZOOM_TERRARIUM_PADRAO,
    ) -> None:
        self.funcao_elevacao: Callable[[float, float], float] = funcao_elevacao or (
            lambda _lat, _lon: cota_constante
        )
        self.tiles_requisitados: list[tuple[int, int, int]] = []
        self._cache_png_tiles: dict[tuple[int, int, int], bytes] = {}
        self.transporte_fake = TransporteHttpStreamingFake()
        abridor_base = self.transporte_fake.abridor_url

        def _abridor_dinamico(req: urllib.request.Request, timeout: float = 30.0) -> Any:
            m = _PADRAO_URL_TILE.search(req.full_url)
            if m and req.full_url not in self.transporte_fake.respostas_por_url:
                z, tx, ty = int(m.group(1)), int(m.group(2)), int(m.group(3))
                self.tiles_requisitados.append((z, tx, ty))
                chave = (z, tx, ty)
                if chave not in self._cache_png_tiles:
                    self._cache_png_tiles[chave] = self._gerar_png_tile(z, tx, ty)
                self.transporte_fake.registrar_resposta(
                    req.full_url,
                    RespostaStreamingSimulada(corpo=self._cache_png_tiles[chave]),
                )
            return abridor_base(req, timeout=timeout)

        self.transporte_fake.abridor_url = _abridor_dinamico
        super().__init__(
            url_base=URL_BASE_TERRARIUM_PADRAO,
            zoom=zoom,
            transporte=self.transporte_fake,
        )

    def enfileirar_erro_tile(self, zoom: int, tx: int, ty: int, codigo_http: int) -> None:
        """Simula erro HTTP no download do tile `(zoom, tx, ty)`."""
        url = f"{URL_BASE_TERRARIUM_PADRAO}/{zoom}/{tx}/{ty}.png"
        self.transporte_fake.enfileirar_erro_http(url, codigo_http, b"Erro simulado Terrarium")

    def _gerar_png_tile(self, zoom: int, tx: int, ty: int) -> bytes:
        matriz: list[list[float]] = []
        py_base = ty * TAMANHO_TILE_PX
        px_base = tx * TAMANHO_TILE_PX
        for ry in range(TAMANHO_TILE_PX):
            linha: list[float] = []
            for rx in range(TAMANHO_TILE_PX):
                lat, lon = pixel_global_para_coordenada(
                    px_base + rx + 0.5,
                    py_base + ry + 0.5,
                    zoom,
                )
                linha.append(float(self.funcao_elevacao(lat, lon)))
            matriz.append(linha)
        return codificar_png_terrarium(matriz)
