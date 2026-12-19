# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Classificação pura de exceções e falhas operacionais do Editor Aresta em:
- `externa_ambiental`: indisponibilidades transitórias de rede/DNS/TLS/timeout,
  códigos HTTP transitórios (408, 429, 502, 503, 504) e arquivos externos inválidos
  fornecidos pelo usuário; devem virar apenas breadcrumb + métrica de frequência.
- `interna_editor`: anomalias internas, bugs, corrupção de recursos gerenciados e
  erros HTTP definitivos (400, 401, 403, 404, 422, 500); devem abrir issue no Sentry.
"""

import re
import socket
import ssl
import urllib.error
from dataclasses import dataclass
from typing import Any, Literal

TipoOrigemErro = Literal["interna_editor", "externa_ambiental"]

CODIGOS_HTTP_TRANSITORIOS: frozenset[int] = frozenset({408, 429, 502, 503, 504})

_PADRAO_STATUS_HTTP = re.compile(
    r"(?:\b(?:http|status)\s*[:/]?\s*|\()([1-5]\d{2})\b",
    re.IGNORECASE,
)

_NOMES_CLASSE_TIMEOUT: frozenset[str] = frozenset(
    {
        "TimeoutException",
        "ConnectTimeout",
        "ReadTimeout",
        "WriteTimeout",
        "PoolTimeout",
        "Timeout",
        "ReadTimeoutError",
        "ConnectTimeoutError",
    }
)

_NOMES_CLASSE_REDE: frozenset[str] = frozenset(
    {
        "ConnectError",
        "NetworkError",
        "RemoteProtocolError",
        "ProxyError",
        "TransportError",
        "RequestError",
        "SSLError",
        "ConnectionError",
        "NewConnectionError",
        "MaxRetryError",
    }
)

_NOMES_CLASSE_ARQUIVO_EXTERNO: frozenset[str] = frozenset(
    {
        "UnidentifiedImageError",
        "DecompressionBombError",
        "FileDataError",
    }
)

_TERMOS_TIMEOUT: tuple[str, ...] = (
    "timed out",
    "timeout",
    "deadline exceeded",
    "tempo limite",
)

_TERMOS_REDE: tuple[str, ...] = (
    "failed host lookup",
    "getaddrinfo failed",
    "temporary failure in name resolution",
    "name or service not known",
    "nodename nor servname",
    "failed to resolve address",
    "failed to connect",
    "could not connect",
    "connection refused",
    "connection reset",
    "connection aborted",
    "connection closed",
    "network is unreachable",
    "no route to host",
    "internet connection appears to be offline",
    "sem conexão",
    "sem conexao",
    "falha de rede",
    "handshake",
    "bad gateway",
    "service unavailable",
    "gateway timeout",
    "too many requests",
)


@dataclass(frozen=True)
class ResultadoClassificacaoErro:
    """Resultado estruturado da classificação de uma falha operacional."""

    origem: TipoOrigemErro
    categoria: str
    codigo_http: int | None = None


def eh_codigo_http_transitorio(codigo: int) -> bool:
    """Retorna True se o código HTTP representa falha transitória de rede/gateway/rate-limit."""
    return codigo in CODIGOS_HTTP_TRANSITORIOS


def _extrair_codigo_http(erro: Any) -> int | None:
    """Extrai o status HTTP numérico de exceções urllib/httpx/requests ou customizadas."""
    if isinstance(erro, urllib.error.HTTPError):
        return int(erro.code)

    for attr in ("codigo_status_http", "status_code"):
        valor = getattr(erro, attr, None)
        if isinstance(valor, int):
            return valor

    resposta = getattr(erro, "response", None)
    if resposta is not None:
        status_resp = getattr(resposta, "status_code", None)
        if isinstance(status_resp, int):
            return status_resp

    return None


def _nomes_hierarquia(erro: BaseException) -> set[str]:
    return {cls.__name__ for cls in type(erro).__mro__}


def classificar_erro(
    erro: BaseException | int | str | None,
    *,
    arquivo_externo: bool = False,
) -> ResultadoClassificacaoErro:
    """
    Classifica um erro entre `externa_ambiental` e `interna_editor` com categoria taxonômica.
    Quando `arquivo_externo=True`, erros de I/O ou decodificação de arquivo fornecido pelo usuário
    (`OSError`, `ValueError` ou erros de imagem Pillow) são tratados como `externa_ambiental`.
    """
    if erro is None:
        return ResultadoClassificacaoErro(origem="interna_editor", categoria="interno")

    if isinstance(erro, int):
        if eh_codigo_http_transitorio(erro):
            return ResultadoClassificacaoErro(
                origem="externa_ambiental",
                categoria="http_transitorio",
                codigo_http=erro,
            )
        return ResultadoClassificacaoErro(
            origem="interna_editor",
            categoria="http_definitivo",
            codigo_http=erro,
        )

    if isinstance(erro, BaseException):
        codigo_http = _extrair_codigo_http(erro)
        if codigo_http is not None:
            if eh_codigo_http_transitorio(codigo_http):
                return ResultadoClassificacaoErro(
                    origem="externa_ambiental",
                    categoria="http_transitorio",
                    codigo_http=codigo_http,
                )
            return ResultadoClassificacaoErro(
                origem="interna_editor",
                categoria="http_definitivo",
                codigo_http=codigo_http,
            )

        nomes_mro = _nomes_hierarquia(erro)

        if isinstance(erro, TimeoutError) or (nomes_mro & _NOMES_CLASSE_TIMEOUT):
            return ResultadoClassificacaoErro(origem="externa_ambiental", categoria="timeout")

        if isinstance(
            erro,
            (ConnectionError, socket.gaierror, ssl.SSLError, urllib.error.URLError),
        ) or (nomes_mro & _NOMES_CLASSE_REDE):
            return ResultadoClassificacaoErro(origem="externa_ambiental", categoria="offline_rede")

        if arquivo_externo and (
            isinstance(erro, (OSError, ValueError)) or (nomes_mro & _NOMES_CLASSE_ARQUIVO_EXTERNO)
        ):
            return ResultadoClassificacaoErro(
                origem="externa_ambiental",
                categoria="arquivo_externo",
            )

    texto = str(erro).lower()
    correspondencia = _PADRAO_STATUS_HTTP.search(texto)
    if correspondencia:
        codigo_msg = int(correspondencia.group(1))
        if eh_codigo_http_transitorio(codigo_msg):
            return ResultadoClassificacaoErro(
                origem="externa_ambiental",
                categoria="http_transitorio",
                codigo_http=codigo_msg,
            )

    if any(termo in texto for termo in _TERMOS_TIMEOUT):
        return ResultadoClassificacaoErro(origem="externa_ambiental", categoria="timeout")

    if any(termo in texto for termo in _TERMOS_REDE):
        return ResultadoClassificacaoErro(origem="externa_ambiental", categoria="offline_rede")

    return ResultadoClassificacaoErro(origem="interna_editor", categoria="interno")


def eh_falha_externa_ou_conexao(
    erro: BaseException | int | str | None,
    *,
    arquivo_externo: bool = False,
) -> bool:
    """Atalho booleano que indica se a falha deve ir apenas para métricas/breadcrumb sem Issue."""
    return classificar_erro(erro, arquivo_externo=arquivo_externo).origem == "externa_ambiental"
