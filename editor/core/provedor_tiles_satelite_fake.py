# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Implementação `test-only` determinística em memória para `ProvedorTilesSatelite`."""

from __future__ import annotations

import io

from PIL import Image
from PySide6.QtCore import QObject, Signal


class ProvedorTilesSateliteFake(QObject):
    """Fake determinístico em memória que gera tiles `256x256` sem tocar rede nem `QSettings`."""

    tile_carregado = Signal(int, int, int, bytes)
    erro_tile = Signal(int, int, int, str)

    def __init__(self, *, chave_inicial: str = "", parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._chave = chave_inicial.strip()
        self._cache: dict[tuple[int, int, int], bytes] = {}
        self._falhas: dict[tuple[int, int, int], str] = {}

    def possui_chave_configurada(self) -> bool:
        return bool(self._chave)

    def obter_chave_configurada(self) -> str:
        return self._chave

    def definir_credencial_usuario(
        self,
        chave_api: str,
        *,
        template_url: str = "",
    ) -> None:
        _ = template_url
        self._chave = chave_api.strip()
        self._cache.clear()

    def limpar_credencial_usuario(self) -> None:
        self._chave = ""
        self._cache.clear()

    def configurar_falha_tile(self, zoom: int, x: int, y: int, mensagem: str) -> None:
        """Configura falha determinística ao requisitar `(zoom, x, y)`."""
        self._falhas[(zoom, x, y)] = mensagem

    def gerar_png_sintetico(self, zoom: int, x: int, y: int) -> bytes:
        """Gera PNG `256x256` determinístico dependente de `(zoom, x, y)`."""
        cor = ((zoom * 17 + x * 31) % 200 + 30, (y * 29 + 50) % 200 + 30, 60)
        img = Image.new("RGB", (256, 256), cor)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    def obter_tile_em_cache(self, zoom: int, x: int, y: int) -> bytes | None:
        return self._cache.get((zoom, x, y))

    def obter_tile_bytes(self, zoom: int, x: int, y: int) -> bytes:
        if not self._chave:
            raise RuntimeError("Nenhuma chave pessoal configurada no Fake de satélite.")
        chave_t = (zoom, x, y)
        if chave_t in self._falhas:
            raise RuntimeError(self._falhas[chave_t])
        if chave_t not in self._cache:
            self._cache[chave_t] = self.gerar_png_sintetico(zoom, x, y)
        return self._cache[chave_t]

    def solicitar_tile_assincrono(self, zoom: int, x: int, y: int) -> None:
        try:
            dados = self.obter_tile_bytes(zoom, x, y)
            self.tile_carregado.emit(zoom, x, y, dados)
        except Exception as erro:
            self.erro_tile.emit(zoom, x, y, str(erro))

    def aguardar_tarefas_em_andamento(self, timeout_ms: int = 1000) -> None:
        _ = timeout_ms

    def encerrar(self) -> None:
        self._cache.clear()
