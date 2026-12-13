# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Implementação `test-only` determinística em memória para `ProvedorTilesSatelite`."""

from __future__ import annotations

import io
import urllib.parse

from PIL import Image
from PySide6.QtCore import QObject, Signal

from editor.core.provedor_tiles_satelite import (
    ATRIBUICAO_PADRAO_BING,
    ATRIBUICAO_PADRAO_ESRI,
    TEMPLATE_PADRAO_BING_AERIAL,
    TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY,
    ZOOM_MAXIMO_SATELITE,
    ZOOM_MINIMO_SATELITE,
    ErroTileSateliteSemDados,
    validar_template_url_satelite,
    xyz_para_quadkey,
)


class ProvedorTilesSateliteFake(QObject):
    """Fake determinístico em memória em paridade 1:1 de contrato com `ProvedorTilesSatelite`."""

    tile_carregado = Signal(int, int, int, bytes)
    tile_indisponivel = Signal(int, int, int)
    erro_tile = Signal(int, int, int, str)

    def __init__(
        self,
        *,
        template_inicial: str = "",
        zoom_maximo_nativo: int = 19,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._template_customizado = (
            validar_template_url_satelite(template_inicial) if template_inicial.strip() else ""
        )
        self.zoom_maximo_nativo = int(zoom_maximo_nativo)
        self._cache: dict[tuple[int, int, int], bytes] = {}
        self._tiles_sem_dados: set[tuple[int, int, int]] = set()
        self._falhas: dict[tuple[int, int, int], str] = {}
        self.historico_solicitacoes: list[tuple[int, int, int]] = []

    def obter_template_url(self) -> str:
        return self._template_customizado or TEMPLATE_PADRAO_BING_AERIAL

    def usa_fonte_padrao_bing(self) -> bool:
        return self.obter_template_url() == TEMPLATE_PADRAO_BING_AERIAL

    def usa_fonte_padrao_esri(self) -> bool:
        return self.obter_template_url() == TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY

    def obter_texto_atribuicao(self) -> str:
        if self.usa_fonte_padrao_bing():
            return ATRIBUICAO_PADRAO_BING
        if self.usa_fonte_padrao_esri():
            return ATRIBUICAO_PADRAO_ESRI
        host = urllib.parse.urlparse(self.obter_template_url()).netloc
        return f"Fonte de tiles: {host}"

    def definir_template_url_customizado(self, template_url: str) -> None:
        validada = validar_template_url_satelite(template_url)
        self._template_customizado = "" if validada == TEMPLATE_PADRAO_BING_AERIAL else validada
        self._cache.clear()
        self._tiles_sem_dados.clear()

    def restaurar_fonte_padrao(self) -> None:
        self._template_customizado = ""
        self._cache.clear()
        self._tiles_sem_dados.clear()

    def construir_url_tile(self, zoom: int, x: int, y: int) -> str:
        tms_y = (1 << zoom) - 1 - y
        quadkey = xyz_para_quadkey(zoom, x, y)
        return self.obter_template_url().format(z=zoom, x=x, y=y, tms_y=tms_y, q=quadkey)

    def configurar_tile_sem_dados(self, zoom: int, x: int, y: int) -> None:
        """Marca `(zoom, x, y)` como teto sem cobertura nativa para testar poda e overzoom."""
        self._tiles_sem_dados.add((zoom, x, y))

    def configurar_falha_tile(self, zoom: int, x: int, y: int, mensagem: str) -> None:
        """Configura falha transiente determinística ao requisitar `(zoom, x, y)`."""
        self._falhas[(zoom, x, y)] = mensagem

    def possui_ancestral_sem_dados(self, zoom: int, x: int, y: int) -> bool:
        if not self._tiles_sem_dados:
            return False
        for d in range(0, max(0, zoom - ZOOM_MINIMO_SATELITE) + 1):
            if (zoom - d, x >> d, y >> d) in self._tiles_sem_dados:
                return True
        return False

    def gerar_png_sintetico(self, zoom: int, x: int, y: int) -> bytes:
        """Gera PNG colorido `256x256` determinístico dependente de `(zoom, x, y)`."""
        cor = ((zoom * 17 + x * 31) % 200 + 30, (y * 29 + 50) % 200 + 30, 75)
        img = Image.new("RGB", (256, 256), cor)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    def obter_tile_em_cache(self, zoom: int, x: int, y: int) -> bytes | None:
        return self._cache.get((zoom, x, y))

    def obter_descendentes_completos_em_cache(
        self,
        zoom: int,
        x: int,
        y: int,
        *,
        max_delta_zoom: int = 2,
    ) -> list[tuple[int, int, int, bytes]] | None:
        for delta in range(1, max(1, max_delta_zoom) + 1):
            z_desc = zoom + delta
            if z_desc > ZOOM_MAXIMO_SATELITE:
                break
            fator = 1 << delta
            base_x = x * fator
            base_y = y * fator
            encontrados: list[tuple[int, int, int, bytes]] = []
            completo = True
            for dy in range(fator):
                for dx in range(fator):
                    dados = self._cache.get((z_desc, base_x + dx, base_y + dy))
                    if dados is None:
                        completo = False
                        break
                    encontrados.append((z_desc, base_x + dx, base_y + dy, dados))
                if not completo:
                    break
            if completo:
                return encontrados
        return None

    def obter_melhor_tile_ou_ancestral_em_cache(
        self,
        zoom: int,
        x: int,
        y: int,
        *,
        zoom_minimo: int = ZOOM_MINIMO_SATELITE,
    ) -> tuple[int, int, int, bytes] | None:
        for d in range(0, max(0, zoom - zoom_minimo) + 1):
            chave_anc = (zoom - d, x >> d, y >> d)
            dados = self._cache.get(chave_anc)
            if dados is not None:
                return chave_anc[0], chave_anc[1], chave_anc[2], dados
        return None

    def obter_tile_bytes(self, zoom: int, x: int, y: int) -> bytes:
        chave_t = (zoom, x, y)
        if chave_t in self._cache:
            return self._cache[chave_t]
        if self.possui_ancestral_sem_dados(zoom, x, y) or zoom > self.zoom_maximo_nativo:
            self._tiles_sem_dados.add(chave_t)
            raise ErroTileSateliteSemDados(f"Sem cobertura nativa em {zoom}/{x}/{y}.")
        if chave_t in self._falhas:
            raise RuntimeError(self._falhas[chave_t])
        self._cache[chave_t] = self.gerar_png_sintetico(zoom, x, y)
        return self._cache[chave_t]

    def solicitar_tile_assincrono(self, zoom: int, x: int, y: int) -> None:
        em_cache = self.obter_tile_em_cache(zoom, x, y)
        if em_cache is not None:
            self.tile_carregado.emit(zoom, x, y, em_cache)
            return
        if self.possui_ancestral_sem_dados(zoom, x, y):
            return
        self.historico_solicitacoes.append((zoom, x, y))
        try:
            dados = self.obter_tile_bytes(zoom, x, y)
            self.tile_carregado.emit(zoom, x, y, dados)
        except ErroTileSateliteSemDados:
            self.tile_indisponivel.emit(zoom, x, y)
        except Exception as erro:
            self.erro_tile.emit(zoom, x, y, str(erro))

    def aguardar_tarefas_em_andamento(self, timeout_ms: int = 1000) -> None:
        _ = timeout_ms

    def encerrar(self) -> None:
        self._cache.clear()
        self._tiles_sem_dados.clear()
