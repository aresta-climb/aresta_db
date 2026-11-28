# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Cliente de altimetria AWS Open Data Terrarium (SRTM 30m z=14) e interpolação Catmull-Rom."""

from __future__ import annotations

import io
import math
from collections.abc import Callable, Sequence

from PIL import Image

from aresta_api.proto.generated import croqui_pb2
from geoespacial.transporte_http_streaming import (
    ErroOperacaoGeoespacialCancelada,
    TransporteHttpStreaming,
)

URL_BASE_TERRARIUM_PADRAO = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium"
ZOOM_TERRARIUM_PADRAO = 14
TAMANHO_TILE_PX = 256


def coordenada_para_pixel_global(
    lat_graus: float,
    lon_graus: float,
    zoom: int = ZOOM_TERRARIUM_PADRAO,
) -> tuple[float, float]:
    """Converte `(lat, lon)` WGS84 para coordenadas fracionárias globais de pixel Web Mercator."""
    lat_clamped = max(-85.05112878, min(85.05112878, lat_graus))
    escala = float(TAMANHO_TILE_PX * (1 << zoom))
    px = ((lon_graus + 180.0) / 360.0) * escala
    seno = math.sin(math.radians(lat_clamped))
    py = (0.5 - math.log((1.0 + seno) / (1.0 - seno)) / (4.0 * math.pi)) * escala
    return px, py


def pixel_global_para_coordenada(
    px: float,
    py: float,
    zoom: int = ZOOM_TERRARIUM_PADRAO,
) -> tuple[float, float]:
    """Converte coordenadas globais de pixel Web Mercator de volta para `(lat_graus, lon_graus)`."""
    escala = float(TAMANHO_TILE_PX * (1 << zoom))
    lon_graus = (px / escala) * 360.0 - 180.0
    n = math.pi - (2.0 * math.pi * py) / escala
    lat_graus = math.degrees(math.atan(math.sinh(n)))
    return lat_graus, lon_graus


def coordenada_para_tile_xy(
    lat_graus: float,
    lon_graus: float,
    zoom: int = ZOOM_TERRARIUM_PADRAO,
) -> tuple[int, int]:
    """Retorna os índices inteiros `(x, y)` do tile XYZ contendo `(lat_graus, lon_graus)`."""
    px, py = coordenada_para_pixel_global(lat_graus, lon_graus, zoom)
    limite = (1 << zoom) - 1
    tx = max(0, min(limite, int(math.floor(px / TAMANHO_TILE_PX))))
    ty = max(0, min(limite, int(math.floor(py / TAMANHO_TILE_PX))))
    return tx, ty


def decodificar_png_terrarium(bytes_png: bytes) -> list[list[float]]:
    """Decodifica um PNG Terrarium RGB pela fórmula `(R * 256 + G + B / 256) - 32768`."""
    with Image.open(io.BytesIO(bytes_png)) as img_raw:
        img = img_raw.convert("RGB")
        largura, altura = img.size
        dados = img.tobytes()

    matriz: list[list[float]] = []
    pos = 0
    for _ in range(altura):
        linha: list[float] = []
        for _ in range(largura):
            r = dados[pos]
            g = dados[pos + 1]
            b = dados[pos + 2]
            pos += 3
            linha.append((r * 256.0 + g + b / 256.0) - 32768.0)
        matriz.append(linha)
    return matriz


def codificar_png_terrarium(matriz_cotas: Sequence[Sequence[float]]) -> bytes:
    """Codifica uma matriz de cotas em metros num PNG RGB no formato AWS Terrarium."""
    altura = len(matriz_cotas)
    largura = len(matriz_cotas[0])
    buf_rgb = bytearray(altura * largura * 3)
    pos = 0
    for linha in matriz_cotas:
        for cota in linha:
            deslocada = max(0.0, min(65535.996, float(cota) + 32768.0))
            inteiro = int(math.floor(deslocada))
            r = (inteiro >> 8) & 0xFF
            g = inteiro & 0xFF
            b = int(round((deslocada - inteiro) * 256.0)) & 0xFF
            buf_rgb[pos] = r
            buf_rgb[pos + 1] = g
            buf_rgb[pos + 2] = b
            pos += 3

    img = Image.frombytes("RGB", (largura, altura), bytes(buf_rgb))
    saida = io.BytesIO()
    img.save(saida, format="PNG")
    return saida.getvalue()


def _catmull_rom_1d(p0: float, p1: float, p2: float, p3: float, t: float) -> float:
    t2 = t * t
    t3 = t2 * t
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
    )


class GradeElevacaoTerrarium:
    """Mosaico contínuo de elevação em memória com interpolação bicúbica Catmull-Rom."""

    def __init__(
        self,
        *,
        zoom: int,
        tile_x_min: int,
        tile_y_min: int,
        mosaico_metros: list[list[float]],
    ) -> None:
        self.zoom = zoom
        self.tile_x_min = tile_x_min
        self.tile_y_min = tile_y_min
        self.mosaico_metros = mosaico_metros
        self.altura = len(mosaico_metros)
        self.largura = len(mosaico_metros[0])
        self._px_origem = float(tile_x_min * TAMANHO_TILE_PX)
        self._py_origem = float(tile_y_min * TAMANHO_TILE_PX)

    def _cota_clamped(self, ix: int, iy: int) -> float:
        cx = max(0, min(self.largura - 1, ix))
        cy = max(0, min(self.altura - 1, iy))
        return self.mosaico_metros[cy][cx]

    def amostrar_cota_metros(self, lat_graus: float, lon_graus: float) -> float:
        """Retorna a elevação interpolada bicubicamente (Catmull-Rom 4x4) em metros."""
        px_global, py_global = coordenada_para_pixel_global(lat_graus, lon_graus, self.zoom)
        u = px_global - self._px_origem - 0.5
        v = py_global - self._py_origem - 0.5

        ix = int(math.floor(u))
        iy = int(math.floor(v))
        tx = u - ix
        ty = v - iy

        colunas: list[float] = []
        for dy in (-1, 0, 1, 2):
            c0 = self._cota_clamped(ix - 1, iy + dy)
            c1 = self._cota_clamped(ix, iy + dy)
            c2 = self._cota_clamped(ix + 1, iy + dy)
            c3 = self._cota_clamped(ix + 2, iy + dy)
            colunas.append(_catmull_rom_1d(c0, c1, c2, c3, tx))

        return _catmull_rom_1d(colunas[0], colunas[1], colunas[2], colunas[3], ty)


class ClienteTerrarium:
    """Cliente para download em lote dos tiles de elevação AWS Open Data Terrarium."""

    def __init__(
        self,
        *,
        url_base: str = URL_BASE_TERRARIUM_PADRAO,
        zoom: int = ZOOM_TERRARIUM_PADRAO,
        timeout_segundos: float = 30.0,
        transporte: TransporteHttpStreaming | None = None,
    ) -> None:
        self.url_base = url_base.rstrip("/")
        self.zoom = zoom
        self.timeout_segundos = timeout_segundos
        self.transporte = transporte or TransporteHttpStreaming(accept_encoding="identity")

    def baixar_grade_elevacao(
        self,
        envelope: croqui_pb2.CaixaGeografica,
        *,
        ao_progresso: Callable[[str, int], None] | None = None,
        verificador_cancelamento: Callable[[], bool] | None = None,
    ) -> GradeElevacaoTerrarium:
        """Baixa os tiles PNG `z=14` cobrindo o `envelope` e constrói o mosaico contínuo."""
        norte = envelope.max_latitude_e7 / 10_000_000.0
        sul = envelope.min_latitude_e7 / 10_000_000.0
        oeste = envelope.min_longitude_e7 / 10_000_000.0
        leste = envelope.max_longitude_e7 / 10_000_000.0

        tx_min, ty_min = coordenada_para_tile_xy(norte, oeste, self.zoom)
        tx_max, ty_max = coordenada_para_tile_xy(sul, leste, self.zoom)

        num_tx = tx_max - tx_min + 1
        num_ty = ty_max - ty_min + 1
        total_tiles = num_tx * num_ty

        largura_total = num_tx * TAMANHO_TILE_PX
        altura_total = num_ty * TAMANHO_TILE_PX
        mosaico = [[0.0] * largura_total for _ in range(altura_total)]

        concluidos = 0
        for ty in range(ty_min, ty_max + 1):
            for tx in range(tx_min, tx_max + 1):
                if verificador_cancelamento is not None and verificador_cancelamento():
                    raise ErroOperacaoGeoespacialCancelada("Download Terrarium cancelado.")

                url_tile = f"{self.url_base}/{self.zoom}/{tx}/{ty}.png"
                pct = 50 + int((concluidos / max(1, total_tiles)) * 35)
                if ao_progresso is not None:
                    ao_progresso(
                        f"Baixando relevo SRTM z={self.zoom} ({concluidos + 1}/{total_tiles})...",
                        pct,
                    )

                bytes_png = self.transporte.requisitar_bytes(
                    [url_tile],
                    timeout_segundos=self.timeout_segundos,
                    verificador_cancelamento=verificador_cancelamento,
                    rotulo_operacao="relevo Terrarium",
                    nome_servico="AWS Terrarium",
                )
                matriz_tile = decodificar_png_terrarium(bytes_png)
                off_x = (tx - tx_min) * TAMANHO_TILE_PX
                off_y = (ty - ty_min) * TAMANHO_TILE_PX
                for ry in range(TAMANHO_TILE_PX):
                    mosaico[off_y + ry][off_x : off_x + TAMANHO_TILE_PX] = matriz_tile[ry]

                concluidos += 1

        return GradeElevacaoTerrarium(
            zoom=self.zoom,
            tile_x_min=tx_min,
            tile_y_min=ty_min,
            mosaico_metros=mosaico,
        )
