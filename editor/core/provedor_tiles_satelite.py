# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Provedor assíncrono multi-fonte de tiles de satélite online (`Bing Aerial` padrão via QuadKey,
`Esri World Imagery` e URL HTTP/HTTPS customizável) com poda em Quadtree, reuso em unzoom e cache LRU.
"""

from __future__ import annotations

import io
import math
import threading
import urllib.parse
from collections import OrderedDict
from typing import Any

from PIL import Image
from PySide6.QtCore import QObject, QSettings, Signal

from geoespacial.transporte_http_streaming import TransporteHttpStreaming

TEMPLATE_PADRAO_BING_AERIAL = "https://ecn.t0.tiles.virtualearth.net/tiles/a{q}.jpeg?g=14500"
ATRIBUICAO_PADRAO_BING = "© Microsoft Bing Maps — Imagens: Maxar, Earthstar Geographics"

TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
)
ATRIBUICAO_PADRAO_ESRI = (
    "Tiles © Esri — Source: Esri, Maxar, Earthstar Geographics, and the GIS User Community"
)

CHAVE_QSETTINGS_TEMPLATE_URL = "navegacao/satelite_template_url"
_CHAVE_LEGADA_API_KEY = "navegacao/satelite_chave_api"

ZOOM_MINIMO_SATELITE = 10
ZOOM_MAXIMO_SATELITE = 23
CAPACIDADE_PADRAO_CACHE_MEMORIA = 4096
_CIRCUNFERENCIA_EQUATORIAL_M = 40_075_016.686


class ErroTileSateliteSemDados(RuntimeError):
    """Indica que o quadrante `(zoom, x, y)` atingiu o limite de cobertura nativa da fonte."""


def xyz_para_quadkey(zoom: int, x: int, y: int) -> str:
    """Converte `(zoom, x, y)` Web Mercator em string QuadKey base-4 usada pelo Bing Aerial."""
    digitos: list[str] = []
    for i in range(zoom, 0, -1):
        mascara = 1 << (i - 1)
        d = (1 if (x & mascara) else 0) + (2 if (y & mascara) else 0)
        digitos.append(str(d))
    return "".join(digitos)


def graus_para_tile_xyz(latitude: float, longitude: float, zoom: int) -> tuple[int, int]:
    """Converte `(latitude, longitude)` WGS84 em índices inteiros `(x, y)` Web Mercator."""
    lat_lim = max(-85.05112878, min(85.05112878, latitude))
    n = 1 << zoom
    x = int(math.floor(((longitude + 180.0) / 360.0) * n))
    lat_rad = math.radians(lat_lim)
    y = int(
        math.floor(
            (1.0 - math.log(math.tan(lat_rad) + (1.0 / math.cos(lat_rad))) / math.pi) * 0.5 * n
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


def calcular_zoom_satelite_viewport(
    latitude_graus: float,
    metros_por_pixel_tela: float,
) -> int:
    """
    Calcula o nível Web Mercator no intervalo `[10, 23]` aplicando *supersampling* (`ceil(z - 0.15)`),
    antecipando a busca do próximo nível em zooms intermediários para reduzir suavemente em vez de esticar.
    """
    cos_lat = max(0.05, math.cos(math.radians(max(-85.0, min(85.0, latitude_graus)))))
    m_px_seguro = max(1e-4, float(metros_por_pixel_tela))
    z_continuo = math.log2((_CIRCUNFERENCIA_EQUATORIAL_M * cos_lat) / (256.0 * m_px_seguro))
    z_super = math.ceil(z_continuo - 0.15)
    return max(ZOOM_MINIMO_SATELITE, min(ZOOM_MAXIMO_SATELITE, z_super))


def validar_template_url_satelite(template_url: str) -> str:
    """
    Valida que a URL utiliza `http://` ou `https://` e declara `{q}` (QuadKey) ou `{z}` + `{x}` + (`{y}`/`{tms_y}`).
    """
    limpa = template_url.strip()
    analisada = urllib.parse.urlparse(limpa)
    if analisada.scheme not in ("http", "https") or not analisada.netloc:
        raise ValueError(
            "A URL de tiles deve iniciar com http:// ou https:// e conter um host válido."
        )
    usa_quadkey = "{q}" in limpa
    if not usa_quadkey:
        if "{z}" not in limpa or "{x}" not in limpa:
            raise ValueError(
                "A URL de tiles deve conter {q} (QuadKey) ou os placeholders {z} e {x}."
            )
        if "{y}" not in limpa and "{tms_y}" not in limpa:
            raise ValueError("A URL de tiles deve conter o placeholder {y} ou {tms_y}.")
    try:
        limpa.format(z=10, x=1, y=2, tms_y=1021, q="0302010012")
    except (KeyError, ValueError) as erro:
        raise ValueError(f"Placeholder inválido na URL de tiles: {erro}") from erro
    return limpa


def eh_tile_placeholder_sem_dados(dados_imagem: bytes) -> bool:
    """
    Identifica em `~0,03 ms` se o payload corresponde a um tile vazio, inválido, 100% transparente
    ou a cartões sintéticos de indisponibilidade (`"Map data not yet available"` da Esri mesmo com
    ponto vermelho pontual e `no-tile` bege indexado do Bing).
    """
    if not dados_imagem:
        return True
    try:
        with Image.open(io.BytesIO(dados_imagem)) as img:
            img.load()
            if "A" in img.getbands():
                hist_alpha = img.getchannel("A").histogram()
                if hist_alpha[0] == img.width * img.height:
                    return True
            rgb = img.convert("RGB")
    except Exception as exc:
        from editor.core.registro_log import obter_logger

        obter_logger("satelite").warning("Falha ao decodificar tile de satélite: %s", exc)
        return True

    total_pixels = max(1, rgb.width * rgb.height)
    for canal in rgb.split():
        hist = canal.histogram()
        maior_janela_chapada = max(hist[i] + hist[i + 1] + hist[i + 2] for i in range(254))
        if maior_janela_chapada < 0.85 * total_pixels:
            return False
    return True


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
        except ErroTileSateliteSemDados:
            if not self._cancelado:
                self._provedor.tile_indisponivel.emit(self._zoom, self._x, self._y)
        except Exception as erro:
            from editor.core.telemetria import reportar_erro

            reportar_erro(
                erro,
                etapa="satelite_tiles",
                mensagem=f"Falha ao baixar tile de satélite ({self._zoom}/{self._x}/{self._y})",
            )
            if not self._cancelado:
                self._provedor.erro_tile.emit(self._zoom, self._x, self._y, str(erro))
        finally:
            self._provedor._finalizar_tarefa(self._zoom, self._x, self._y)


class ProvedorTilesSatelite(QObject):
    """
    Gerencia fonte de tiles HTTP/HTTPS (padrão `Bing Aerial` pré-integrado, opção `Esri World Imagery`
    e URL customizável), cache amplo LRU de sessão (`4.096` tiles), poda em Quadtree e reuso em unzoom.
    """

    tile_carregado = Signal(int, int, int, bytes)
    tile_indisponivel = Signal(int, int, int)
    erro_tile = Signal(int, int, int, str)

    def __init__(
        self,
        *,
        configuracoes: QSettings | None = None,
        transporte: TransporteHttpStreaming | None = None,
        capacidade_cache_memoria: int = CAPACIDADE_PADRAO_CACHE_MEMORIA,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._prefs = configuracoes or QSettings("ArestaClimb", "EditorAresta")
        if self._prefs.contains(_CHAVE_LEGADA_API_KEY):
            self._prefs.remove(_CHAVE_LEGADA_API_KEY)
            self._prefs.sync()
        self._transporte = transporte or TransporteHttpStreaming()
        self._capacidade = max(1, capacidade_cache_memoria)
        self._cache_lru: OrderedDict[tuple[int, int, int], bytes] = OrderedDict()
        self._tiles_sem_dados: set[tuple[int, int, int]] = set()
        self._trava_cache = threading.Lock()
        self._workers_ativos: dict[tuple[int, int, int], _TarefaTileSatelite] = {}

    def obter_template_url(self) -> str:
        """Retorna a URL HTTP/HTTPS ativa (padrão `Bing Aerial` via QuadKey)."""
        val = str(self._prefs.value(CHAVE_QSETTINGS_TEMPLATE_URL, "") or "").strip()
        return val or TEMPLATE_PADRAO_BING_AERIAL

    def usa_fonte_padrao_bing(self) -> bool:
        """Indica se o provedor está utilizando o endpoint padrão `Bing Aerial`."""
        return self.obter_template_url() == TEMPLATE_PADRAO_BING_AERIAL

    def usa_fonte_padrao_esri(self) -> bool:
        """Indica se o provedor está utilizando o endpoint integrado `Esri World Imagery`."""
        return self.obter_template_url() == TEMPLATE_PADRAO_ESRI_WORLD_IMAGERY

    def obter_texto_atribuicao(self) -> str:
        """Retorna o texto legal de atribuição correspondente à fonte de satélite ativa."""
        if self.usa_fonte_padrao_bing():
            return ATRIBUICAO_PADRAO_BING
        if self.usa_fonte_padrao_esri():
            return ATRIBUICAO_PADRAO_ESRI
        host = urllib.parse.urlparse(self.obter_template_url()).netloc
        return f"Fonte de tiles: {host}"

    def definir_template_url_customizado(self, template_url: str) -> None:
        """Valida e salva uma URL HTTP/HTTPS nas preferências locais, limpando o cache de sessão."""
        validada = validar_template_url_satelite(template_url)
        if validada == TEMPLATE_PADRAO_BING_AERIAL:
            self._prefs.remove(CHAVE_QSETTINGS_TEMPLATE_URL)
        else:
            self._prefs.setValue(CHAVE_QSETTINGS_TEMPLATE_URL, validada)
        self._prefs.sync()
        self._limpar_estado_sessao()

    def restaurar_fonte_padrao(self) -> None:
        """Restaura o provedor padrão `Bing Aerial` e esvazia o cache em memória."""
        self._prefs.remove(CHAVE_QSETTINGS_TEMPLATE_URL)
        self._prefs.remove(_CHAVE_LEGADA_API_KEY)
        self._prefs.sync()
        self._limpar_estado_sessao()

    def _limpar_estado_sessao(self) -> None:
        with self._trava_cache:
            self._cache_lru.clear()
            self._tiles_sem_dados.clear()

    def construir_url_tile(self, zoom: int, x: int, y: int) -> str:
        """Monta a URL HTTP/HTTPS do tile preenchendo `{z}`, `{x}`, `{y}`, `{tms_y}` e `{q}`."""
        tms_y = (1 << zoom) - 1 - y
        quadkey = xyz_para_quadkey(zoom, x, y)
        return self.obter_template_url().format(z=zoom, x=x, y=y, tms_y=tms_y, q=quadkey)

    def possui_ancestral_sem_dados(self, zoom: int, x: int, y: int) -> bool:
        """Informa se `(zoom, x, y)` ou qualquer ancestral em sua Quadtree já atingiu o teto sem dados."""
        with self._trava_cache:
            if not self._tiles_sem_dados:
                return False
            for d in range(0, max(0, zoom - ZOOM_MINIMO_SATELITE) + 1):
                if (zoom - d, x >> d, y >> d) in self._tiles_sem_dados:
                    return True
            return False

    def _marcar_tile_sem_dados(self, zoom: int, x: int, y: int) -> None:
        with self._trava_cache:
            self._tiles_sem_dados.add((zoom, x, y))

    def obter_tile_em_cache(self, zoom: int, x: int, y: int) -> bytes | None:
        """Consulta o cache LRU em memória da sessão para `(zoom, x, y)` exato."""
        chave_t = (zoom, x, y)
        with self._trava_cache:
            dados = self._cache_lru.get(chave_t)
            if dados is not None:
                self._cache_lru.move_to_end(chave_t)
            return dados

    def obter_descendentes_completos_em_cache(
        self,
        zoom: int,
        x: int,
        y: int,
        *,
        max_delta_zoom: int = 2,
    ) -> list[tuple[int, int, int, bytes]] | None:
        """
        Retorna os `4` filhos (`zoom + 1`) ou `16` netos (`zoom + 2`) se toda a sub-grade daquele
        quadrante já estiver em cache, evitando re-baixar tiles menos precisos durante *unzoom*.
        """
        with self._trava_cache:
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
                        chave_f = (z_desc, base_x + dx, base_y + dy)
                        dados = self._cache_lru.get(chave_f)
                        if dados is None:
                            completo = False
                            break
                        encontrados.append((z_desc, base_x + dx, base_y + dy, dados))
                    if not completo:
                        break
                if completo:
                    for z_f, x_f, y_f, _ in encontrados:
                        self._cache_lru.move_to_end((z_f, x_f, y_f))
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
        """
        Retorna `(z_enc, x_enc, y_enc, bytes_img)` do próprio tile ou de seu ancestral mais
        profundo já presente no cache LRU para renderização imediata e *overzoom* sem piscadas.
        """
        with self._trava_cache:
            limite_d = max(0, zoom - zoom_minimo)
            for d in range(0, limite_d + 1):
                chave_anc = (zoom - d, x >> d, y >> d)
                dados = self._cache_lru.get(chave_anc)
                if dados is not None:
                    self._cache_lru.move_to_end(chave_anc)
                    return chave_anc[0], chave_anc[1], chave_anc[2], dados
            return None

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
        """Retorna os bytes válidos do tile via cache LRU ou HTTP, detectando teto de cobertura."""
        em_cache = self.obter_tile_em_cache(zoom, x, y)
        if em_cache is not None:
            return em_cache

        if self.possui_ancestral_sem_dados(zoom, x, y):
            raise ErroTileSateliteSemDados(
                f"Quadrante sem cobertura nativa em ou acima de {zoom}/{x}/{y}."
            )

        url = self.construir_url_tile(zoom, x, y)
        try:
            dados = self._transporte.requisitar_bytes(
                [url],
                timeout_segundos=20.0,
                verificador_cancelamento=verificador_cancelamento,
                rotulo_operacao=f"tile satélite {zoom}/{x}/{y}",
                nome_servico="Satélite Online",
            )
        except RuntimeError as erro:
            texto_erro = str(erro)
            if "HTTP 404" in texto_erro or "HTTP 204" in texto_erro or "HTTP 400" in texto_erro:
                self._marcar_tile_sem_dados(zoom, x, y)
                raise ErroTileSateliteSemDados(texto_erro) from erro
            raise

        if eh_tile_placeholder_sem_dados(dados):
            self._marcar_tile_sem_dados(zoom, x, y)
            raise ErroTileSateliteSemDados(
                f"Tile placeholder sem cobertura nativa em {zoom}/{x}/{y}."
            )

        self._armazenar_em_cache(zoom, x, y, dados)
        return dados

    def _finalizar_tarefa(self, zoom: int, x: int, y: int) -> None:
        with self._trava_cache:
            self._workers_ativos.pop((zoom, x, y), None)

    def solicitar_tile_assincrono(self, zoom: int, x: int, y: int) -> None:
        """Dispara carregamento não bloqueante em background respeitando poda de Quadtree."""
        em_cache = self.obter_tile_em_cache(zoom, x, y)
        if em_cache is not None:
            self.tile_carregado.emit(zoom, x, y, em_cache)
            return

        if self.possui_ancestral_sem_dados(zoom, x, y):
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
