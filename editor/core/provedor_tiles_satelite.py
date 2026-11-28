# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Provedor assíncrono de tiles de satélite online por cota individual (BYOK em QSettings)."""

from __future__ import annotations

import math
import threading
from collections import OrderedDict
from typing import Any

from PySide6.QtCore import QObject, QSettings, Signal

from geoespacial.transporte_http_streaming import TransporteHttpStreaming

TEMPLATE_PADRAO_AZURE_MAPS = (
    "https://atlas.microsoft.com/map/tile?api-version=2024-04-01"
    "&tilesetId=microsoft.imagery&zoom={z}&x={x}&y={y}&tileSize=256"
    "&subscription-key={chave}"
)

CHAVE_QSETTINGS_API_KEY = "navegacao/satelite_chave_api"
CHAVE_QSETTINGS_TEMPLATE_URL = "navegacao/satelite_template_url"


def graus_para_tile_xyz(latitude: float, longitude: float, zoom: int) -> tuple[int, int]:
    """Converte `(latitude, longitude)` WGS84 em índices inteiros `(x, y)` Web Mercator."""
    lat_lim = max(-85.05112878, min(85.05112878, latitude))
    n = 1 << zoom
    x = int(math.floor(((longitude + 180.0) / 360.0) * n))
    lat_rad = math.radians(lat_lim)
    y = int(
        math.floor(
            (1.0 - math.log(math.tan(lat_rad) + (1.0 / math.cos(lat_rad))) / math.pi)
            * 0.5
            * n
        )
    )
    return max(0, min(n - 1, x)), max(0, min(n - 1, y))


def limites_graus_tile_xyz(zoom: int, x: int, y: int) -> tuple[float, float, float, float]:
    """Retorna `(sul, oeste, norte, leste)` em graus decimais para o tile `(zoom, x, y)`."""
    n = float(1 << zoom)
    oeste = (x / n) * 360.0 - 180.0
    leste = ((x + 1) / n) * 360.0 - 180.0
    norte = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * y / n))))
    sul = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * (y + 1) / n))))
    return sul, oeste, norte, leste


def listar_tiles_envelope(
    min_lat: float,
    min_lon: float,
    max_lat: float,
    max_lon: float,
    zoom: int,
) -> list[tuple[int, int, int]]:
    """Lista `(zoom, x, y)` cobrindo a caixa geográfica especificada."""
    x0, y1 = graus_para_tile_xyz(min_lat, min_lon, zoom)
    x1, y0 = graus_para_tile_xyz(max_lat, max_lon, zoom)
    saida: list[tuple[int, int, int]] = []
    for tx in range(min(x0, x1), max(x0, x1) + 1):
        for ty in range(min(y0, y1), max(y0, y1) + 1):
            saida.append((zoom, tx, ty))
    return saida


class _TarefaTileSatelite:
    """Tarefa em thread Python rastreada para requisitar 1 tile de satélite sem bloquear a UI."""

    def __init__(
        self,
        provedor: ProvedorTilesSatelite,
        zoom: int,
        x: int,
        y: int,
    ) -> None:
        self._provedor = provedor
        self._zoom = zoom
        self._x = x
        self._y = y
        self._cancelado = False
        self._thread = threading.Thread(target=self._executar, daemon=True)

    def iniciar(self) -> None:
        self._thread.start()

    def cancelar(self) -> None:
        self._cancelado = True

    def aguardar(self, timeout_s: float) -> None:
        self._thread.join(timeout=timeout_s)

    def _executar(self) -> None:
        try:
            dados = self._provedor.obter_tile_bytes(
                self._zoom,
                self._x,
                self._y,
                verificador_cancelamento=lambda: self._cancelado,
            )
            if not self._cancelado:
                self._provedor.tile_carregado.emit(self._zoom, self._x, self._y, dados)
        except Exception as erro:
            if not self._cancelado:
                self._provedor.erro_tile.emit(self._zoom, self._x, self._y, str(erro))
        finally:
            self._provedor._finalizar_tarefa(self._zoom, self._x, self._y)


class ProvedorTilesSatelite(QObject):
    """
    Gerencia credencial individual BYOK (`QSettings` local do sistema operacional) e cache LRU
    exclusivamente em memória da sessão para tiles de satélite (`Azure Maps / Bing Aerial`).
    """

    tile_carregado = Signal(int, int, int, bytes)
    erro_tile = Signal(int, int, int, str)

    def __init__(
        self,
        *,
        configuracoes: QSettings | None = None,
        transporte: TransporteHttpStreaming | None = None,
        capacidade_cache_memoria: int = 256,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._prefs = configuracoes or QSettings("ArestaClimb", "EditorAresta")
        self._transporte = transporte or TransporteHttpStreaming()
        self._capacidade = max(1, capacidade_cache_memoria)
        self._cache_lru: OrderedDict[tuple[int, int, int], bytes] = OrderedDict()
        self._trava_cache = threading.Lock()
        self._workers_ativos: dict[tuple[int, int, int], _TarefaTileSatelite] = {}

    def possui_chave_configurada(self) -> bool:
        """Retorna `True` se o colaborador já informou sua chave pessoal local."""
        return bool(self.obter_chave_configurada())

    def obter_chave_configurada(self) -> str:
        """Lê a chave de API salva nas preferências locais do colaborador."""
        val = self._prefs.value(CHAVE_QSETTINGS_API_KEY, "")
        return str(val or "").strip()

    def obter_template_url(self) -> str:
        """Retorna o template XYZ ativo (padrão `microsoft.imagery` do Azure Maps)."""
        val = str(self._prefs.value(CHAVE_QSETTINGS_TEMPLATE_URL, "") or "").strip()
        return val or TEMPLATE_PADRAO_AZURE_MAPS

    def definir_credencial_usuario(
        self,
        chave_api: str,
        *,
        template_url: str = "",
    ) -> None:
        """Salva a chave apenas no `QSettings` local do colaborador e limpa o cache de sessão."""
        self._prefs.setValue(CHAVE_QSETTINGS_API_KEY, chave_api.strip())
        self._prefs.setValue(CHAVE_QSETTINGS_TEMPLATE_URL, template_url.strip())
        self._prefs.sync()
        with self._trava_cache:
            self._cache_lru.clear()

    def limpar_credencial_usuario(self) -> None:
        """Remove a chave pessoal salva no `QSettings` local e esvazia o cache em memória."""
        self._prefs.remove(CHAVE_QSETTINGS_API_KEY)
        self._prefs.remove(CHAVE_QSETTINGS_TEMPLATE_URL)
        self._prefs.sync()
        with self._trava_cache:
            self._cache_lru.clear()

    def construir_url_tile(self, zoom: int, x: int, y: int) -> str:
        """Monta a URL HTTP do tile aplicando a chave individual do colaborador."""
        chave = self.obter_chave_configurada()
        if not chave:
            raise RuntimeError(
                "Nenhuma chave pessoal de satélite configurada nas preferências locais."
            )
        return self.obter_template_url().format(z=zoom, x=x, y=y, chave=chave)

    def obter_tile_em_cache(self, zoom: int, x: int, y: int) -> bytes | None:
        """Consulta o cache LRU em memória da sessão sem realizar I/O de rede."""
        chave_t = (zoom, x, y)
        with self._trava_cache:
            dados = self._cache_lru.get(chave_t)
            if dados is not None:
                self._cache_lru.move_to_end(chave_t)
            return dados

    def _armazenar_em_cache(self, zoom: int, x: int, y: int, dados: bytes) -> None:
        chave_t = (zoom, x, y)
        with self._trava_cache:
            self._cache_lru[chave_t] = dados
            self._cache_lru.move_to_end(chave_t)
            while len(self._cache_lru) > self._capacidade:
                self._cache_lru.popitem(last=False)

    def obter_tile_bytes(
        self,
        zoom: int,
        x: int,
        y: int,
        *,
        verificador_cancelamento: Any = None,
    ) -> bytes:
        """Retorna os bytes do tile a partir do cache LRU ou baixando via transporte streaming."""
        em_cache = self.obter_tile_em_cache(zoom, x, y)
        if em_cache is not None:
            return em_cache

        url = self.construir_url_tile(zoom, x, y)
        dados = self._transporte.requisitar_bytes(
            [url],
            timeout_segundos=20.0,
            verificador_cancelamento=verificador_cancelamento,
            rotulo_operacao=f"tile satélite {zoom}/{x}/{y}",
            nome_servico="Azure Maps Satellite",
        )
        self._armazenar_em_cache(zoom, x, y, dados)
        return dados

    def _finalizar_tarefa(self, zoom: int, x: int, y: int) -> None:
        with self._trava_cache:
            self._workers_ativos.pop((zoom, x, y), None)

    def solicitar_tile_assincrono(self, zoom: int, x: int, y: int) -> None:
        """Dispara carregamento não bloqueante em background se o tile não estiver em cache."""
        em_cache = self.obter_tile_em_cache(zoom, x, y)
        if em_cache is not None:
            self.tile_carregado.emit(zoom, x, y, em_cache)
            return

        chave_t = (zoom, x, y)
        with self._trava_cache:
            if chave_t in self._workers_ativos:
                return
            tarefa = _TarefaTileSatelite(self, zoom, x, y)
            self._workers_ativos[chave_t] = tarefa
        tarefa.iniciar()

    def aguardar_tarefas_em_andamento(self, timeout_ms: int = 5000) -> None:
        """Aguarda a conclusão das tarefas ativas (útil em encerramento e testes)."""
        with self._trava_cache:
            tarefas = list(self._workers_ativos.values())
        for tarefa in tarefas:
            tarefa.aguardar(max(0.1, timeout_ms / 1000.0))

    def encerrar(self) -> None:
        """Cancela cooperativamente e aguarda todas as threads ativas de satélite."""
        with self._trava_cache:
            tarefas = list(self._workers_ativos.values())
        for tarefa in tarefas:
            tarefa.cancelar()
        self.aguardar_tarefas_em_andamento(timeout_ms=3000)
