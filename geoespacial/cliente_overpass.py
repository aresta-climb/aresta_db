# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Cliente compartilhado para consultas Overpass QL (OpenStreetMap) com failover e streaming."""

from __future__ import annotations

import json
import logging
import math
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from typing import Any

logger = logging.getLogger(__name__)

from geoespacial.transporte_http_streaming import (
    ACCEPT_ENCODING_PADRAO,
    USER_AGENT_GEOESPACIAL,
    TransporteHttpStreaming,
)

ESPELHOS_OVERPASS_PADRAO: tuple[str, ...] = (
    "https://lz4.overpass-api.de/api/interpreter",
    "https://z.overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
)

RAIO_ANEL_3_KM_PADRAO = 150.0
RAIO_ANEL_4_KM_PADRAO = 250.0
TIMEOUT_OVERPASS_PADRAO_SEGUNDOS = 90


def calcular_bbox_graus_por_raio(latitude: float, longitude: float, raio_km: float) -> str:
    """Converte um raio em quilômetros para uma Bounding Box Overpass `sul,oeste,norte,leste`."""
    delta_lat = raio_km / 111.32
    fator_lon = max(0.01, math.cos(math.radians(latitude)))
    delta_lon = raio_km / (111.32 * fator_lon)
    sul = latitude - delta_lat
    oeste = longitude - delta_lon
    norte = latitude + delta_lat
    leste = longitude + delta_lon
    return f"{sul:.5f},{oeste:.5f},{norte:.5f},{leste:.5f}"


def construir_query_overpass_malha_viaria(latitude: float, longitude: float) -> str:
    """
    Constrói a query Overpass QL particionada em 4 Bounding Boxes disjuntas
    (4 km local, 60 km tertiary, 150 km secondary e 250 km motorway..primary) com `out geom qt;`.
    """
    bbox_4km = calcular_bbox_graus_por_raio(latitude, longitude, 4.0)
    bbox_60km = calcular_bbox_graus_por_raio(latitude, longitude, 60.0)
    bbox_150km = calcular_bbox_graus_por_raio(latitude, longitude, RAIO_ANEL_3_KM_PADRAO)
    bbox_250km = calcular_bbox_graus_por_raio(latitude, longitude, RAIO_ANEL_4_KM_PADRAO)
    vias_locais = "residential|living_street|road|track|service|unclassified"
    tipos_60km = ("tertiary", "tertiary_link")
    tipos_150km = ("secondary", "secondary_link")
    tipos_250km = (
        "motorway",
        "motorway_link",
        "trunk",
        "trunk_link",
        "primary",
        "primary_link",
    )
    clausulas = [f'  way["highway"~"^({vias_locais})$"]({bbox_4km});']
    for tipo in tipos_60km:
        clausulas.append(f'  way["highway"="{tipo}"]({bbox_60km});')
    for tipo in tipos_150km:
        clausulas.append(f'  way["highway"="{tipo}"]({bbox_150km});')
    for tipo in tipos_250km:
        clausulas.append(f'  way["highway"="{tipo}"]({bbox_250km});')
    corpo_clausulas = "\n".join(clausulas)
    return (
        f"[out:json][timeout:{TIMEOUT_OVERPASS_PADRAO_SEGUNDOS}];\n"
        f"(\n{corpo_clausulas}\n);\n"
        "out geom qt;\n"
    )


class ClienteOverpass:
    """Cliente HTTP unificado para consultas Overpass API sobre `TransporteHttpStreaming`."""

    def __init__(
        self,
        url_endpoint: str | Sequence[str] | None = None,
        timeout_segundos: int = TIMEOUT_OVERPASS_PADRAO_SEGUNDOS,
        abridor_url: Callable[..., Any] | None = None,
        transporte: TransporteHttpStreaming | None = None,
    ) -> None:
        if url_endpoint is None:
            self.urls_endpoints: tuple[str, ...] = ESPELHOS_OVERPASS_PADRAO
        elif isinstance(url_endpoint, str):
            self.urls_endpoints = (url_endpoint,)
        else:
            self.urls_endpoints = tuple(url_endpoint)
        self.url_endpoint = self.urls_endpoints[0]
        self.timeout_segundos = timeout_segundos
        self.transporte = transporte or TransporteHttpStreaming(
            user_agent=USER_AGENT_GEOESPACIAL,
            accept_encoding=ACCEPT_ENCODING_PADRAO,
            abridor_url=abridor_url,
        )

    def _encerrar_queries_pendentes_espelho(self, url_interpreter: str) -> None:
        """Aciona `/api/kill_my_queries` em best-effort para liberar slots no espelho."""
        url_kill = url_interpreter.removesuffix("/interpreter") + "/kill_my_queries"
        req_kill = urllib.request.Request(
            url_kill,
            headers={"User-Agent": self.transporte.user_agent},
            method="GET",
        )
        try:
            self.transporte.abridor_url(req_kill, timeout=2.0)
        except Exception as exc:
            logger.warning("Falha ao encerrar queries pendentes no espelho %s: %s", url_kill, exc)
            return

    def executar_query_ql(
        self,
        query_ql: str,
        *,
        ao_progresso: Callable[[str, int], None] | None = None,
        verificador_cancelamento: Callable[[], bool] | None = None,
        rotulo_operacao: str = "dados OSM",
        pct_inicio: int = 16,
        pct_fim: int = 42,
    ) -> list[dict[str, Any]]:
        """Executa uma query Overpass QL via POST em streaming e retorna `elements`."""
        corpo = urllib.parse.urlencode({"data": query_ql}).encode("utf-8")
        amplitude = max(2, pct_fim - pct_inicio)

        def _adaptar_progresso(msg: str, total_bytes: int, _idx_espelho: int) -> None:
            if ao_progresso is None:
                return
            if total_bytes <= 0:
                ao_progresso(msg, pct_inicio)
            else:
                mb = total_bytes / (1024.0 * 1024.0)
                pct = min(pct_fim, pct_inicio + 2 + int(min(float(amplitude - 2), mb * 2.0)))
                ao_progresso(msg, pct)

        payload_bytes = self.transporte.requisitar_bytes(
            self.urls_endpoints,
            metodo="POST",
            corpo=corpo,
            cabecalhos={"Content-Type": "application/x-www-form-urlencoded; charset=utf-8"},
            timeout_segundos=float(self.timeout_segundos),
            ao_progresso=_adaptar_progresso,
            verificador_cancelamento=verificador_cancelamento,
            ao_limpar_espelho=self._encerrar_queries_pendentes_espelho,
            rotulo_operacao=rotulo_operacao,
            nome_servico="Overpass API",
        )
        dados = json.loads(payload_bytes.decode("utf-8"))
        return list(dados.get("elements", []))

    def consultar_malha(
        self,
        latitude: float,
        longitude: float,
        *,
        ao_progresso: Callable[[str, int], None] | None = None,
        verificador_cancelamento: Callable[[], bool] | None = None,
    ) -> list[dict[str, Any]]:
        """Executa a consulta particionada de malha rodoviária regional para `(lat, lon)`."""
        query = construir_query_overpass_malha_viaria(latitude, longitude)
        return self.executar_query_ql(
            query,
            ao_progresso=ao_progresso,
            verificador_cancelamento=verificador_cancelamento,
            rotulo_operacao="malha viária",
            pct_inicio=16,
            pct_fim=42,
        )
