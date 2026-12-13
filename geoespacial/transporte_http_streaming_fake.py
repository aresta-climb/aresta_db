# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Fake determinístico em memória para TransporteHttpStreaming (zero rede externa)."""

from __future__ import annotations

import io
import urllib.error
import urllib.request
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

from geoespacial.transporte_http_streaming import (
    ACCEPT_ENCODING_PADRAO,
    USER_AGENT_GEOESPACIAL,
    TransporteHttpStreaming,
)


@dataclass(frozen=True)
class RespostaStreamingSimulada:
    """Representa o payload bruto (opcionalmente comprimido) e cabeçalhos retornados pelo Fake."""

    corpo: bytes
    content_encoding: str = "identity"
    status: int = 200


@dataclass(frozen=True)
class RegistroRequisicaoHttp:
    """Registra uma requisição interceptada pelo Fake para inspeção em testes."""

    url: str
    metodo: str
    corpo: bytes | None
    timeout: float
    cabecalhos: dict[str, str] = field(default_factory=dict)


class _StreamBytesMemoria(io.BytesIO):
    """Stream em memória compatível com a resposta retornada por `urllib.request.urlopen`."""

    def __init__(self, dados: bytes, status: int, headers: dict[str, str]) -> None:
        super().__init__(dados)
        self.status = status
        self.headers = headers


class TransporteHttpStreamingFake(TransporteHttpStreaming):
    """Implementação determinística em memória de `TransporteHttpStreaming` para testes."""

    def __init__(
        self,
        *,
        resposta_padrao: RespostaStreamingSimulada | None = None,
        tamanho_bloco: int = 65536,
    ) -> None:
        self.respostas_por_url: dict[str, RespostaStreamingSimulada] = {}
        self.filas_erros_por_url: dict[str, deque[Exception]] = defaultdict(deque)
        self.historico_requisicoes: list[RegistroRequisicaoHttp] = []
        self.resposta_padrao = resposta_padrao
        super().__init__(
            user_agent=USER_AGENT_GEOESPACIAL,
            accept_encoding=ACCEPT_ENCODING_PADRAO,
            tamanho_bloco=tamanho_bloco,
            abridor_url=self._abrir_em_memoria,
        )

    def registrar_resposta(self, url: str, resposta: RespostaStreamingSimulada) -> None:
        """Associa uma resposta simulada determinística a `url`."""
        self.respostas_por_url[url] = resposta

    def enfileirar_erro(self, url: str, erro: Exception) -> None:
        """Enfileira uma exceção de rede/timeout a ser lançada na próxima chamada a `url`."""
        self.filas_erros_por_url[url].append(erro)

    def enfileirar_erro_http(self, url: str, codigo: int, detalhe: bytes = b"Erro") -> None:
        """Enfileira um `urllib.error.HTTPError` para `url`."""
        erro_http = urllib.error.HTTPError(
            url,
            codigo,
            f"HTTP {codigo}",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(detalhe),
        )
        self.filas_erros_por_url[url].append(erro_http)

    def _abrir_em_memoria(self, req: urllib.request.Request, timeout: float = 60.0) -> Any:
        url = req.full_url
        cabecalhos = {str(k): str(v) for k, v in req.header_items()}
        dados_req = bytes(req.data) if isinstance(req.data, (bytes, bytearray)) else None
        self.historico_requisicoes.append(
            RegistroRequisicaoHttp(
                url=url,
                metodo=req.get_method(),
                corpo=dados_req,
                timeout=timeout,
                cabecalhos=cabecalhos,
            )
        )

        fila = self.filas_erros_por_url.get(url)
        if fila:
            raise fila.popleft()

        resposta = self.respostas_por_url.get(url, self.resposta_padrao)
        if resposta is None:
            raise urllib.error.HTTPError(
                url,
                404,
                "Not Found",
                hdrs=None,  # type: ignore[arg-type]
                fp=io.BytesIO(b"URL nao registrada no TransporteHttpStreamingFake"),
            )

        headers_resp: dict[str, str] = {}
        if resposta.content_encoding and resposta.content_encoding != "identity":
            headers_resp["Content-Encoding"] = resposta.content_encoding
        return _StreamBytesMemoria(resposta.corpo, resposta.status, headers_resp)
