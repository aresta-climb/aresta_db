# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Contratos (Protocolos) de fronteira externa para requisições HTTP e busca web utilizados
pelos extratores e provedores de mídia de betas.
"""

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class RespostaHttpProtocolo(Protocol):
    """Contrato mínimo de uma resposta HTTP consumida pelos extratores de betas."""

    @property
    def status_code(self) -> int: ...

    @property
    def text(self) -> str: ...

    @property
    def content(self) -> bytes: ...

    def json(self) -> Any: ...


@runtime_checkable
class ClienteHttpProtocolo(Protocol):
    """Contrato mínimo de cliente HTTP (GET/POST) para coleta e download de mídia."""

    def get(
        self,
        url: str,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = 10,
    ) -> RespostaHttpProtocolo: ...

    def post(
        self,
        url: str,
        json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = 10,
    ) -> RespostaHttpProtocolo: ...


@runtime_checkable
class BuscadorWebProtocolo(Protocol):
    """Contrato mínimo de buscador textual web para descoberta de relatos e blogs."""

    def buscar_texto(self, query: str, max_resultados: int = 10) -> list[dict[str, str]]: ...
