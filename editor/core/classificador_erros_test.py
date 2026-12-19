# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import socket
import ssl
import urllib.error

import httpx
import pytest

from editor.core.classificador_erros import (
    CODIGOS_HTTP_TRANSITORIOS,
    classificar_erro,
    eh_codigo_http_transitorio,
    eh_falha_externa_ou_conexao,
)


@pytest.mark.parametrize("codigo", sorted(CODIGOS_HTTP_TRANSITORIOS))
def test_codigos_http_transitorios_classificados_como_externos(codigo: int) -> None:
    assert eh_codigo_http_transitorio(codigo) is True
    res = classificar_erro(codigo)
    assert res.origem == "externa_ambiental"
    assert res.categoria == "http_transitorio"
    assert res.codigo_http == codigo
    assert eh_falha_externa_ou_conexao(codigo) is True


@pytest.mark.parametrize("codigo", [200, 400, 401, 403, 404, 422, 500])
def test_codigos_http_definitivos_classificados_como_internos(codigo: int) -> None:
    assert eh_codigo_http_transitorio(codigo) is False
    res = classificar_erro(codigo)
    assert res.origem == "interna_editor"
    assert res.categoria == "http_definitivo"
    assert res.codigo_http == codigo
    assert eh_falha_externa_ou_conexao(codigo) is False


def test_excecoes_timeout_e_rede_stdlib_classificadas_como_externas() -> None:
    res_timeout = classificar_erro(TimeoutError("tempo esgotado"))
    assert res_timeout.origem == "externa_ambiental"
    assert res_timeout.categoria == "timeout"

    res_conn = classificar_erro(ConnectionRefusedError("recusado"))
    assert res_conn.origem == "externa_ambiental"
    assert res_conn.categoria == "offline_rede"

    res_dns = classificar_erro(socket.gaierror(11001, "getaddrinfo failed"))
    assert res_dns.origem == "externa_ambiental"
    assert res_dns.categoria == "offline_rede"

    res_tls = classificar_erro(ssl.SSLError("handshake failure"))
    assert res_tls.origem == "externa_ambiental"
    assert res_tls.categoria == "offline_rede"

    res_url = classificar_erro(urllib.error.URLError("sem rede"))
    assert res_url.origem == "externa_ambiental"
    assert res_url.categoria == "offline_rede"


def test_excecoes_httpx_e_urllib_http_error_diferenciam_transitorio_de_definitivo() -> None:
    req = httpx.Request("GET", "https://api.arestaclimb.com/ping")
    resp_503 = httpx.Response(503, request=req)
    erro_503 = httpx.HTTPStatusError("indisponivel", request=req, response=resp_503)
    res_503 = classificar_erro(erro_503)
    assert res_503.origem == "externa_ambiental"
    assert res_503.categoria == "http_transitorio"
    assert res_503.codigo_http == 503

    resp_500 = httpx.Response(500, request=req)
    erro_500 = httpx.HTTPStatusError("erro interno", request=req, response=resp_500)
    res_500 = classificar_erro(erro_500)
    assert res_500.origem == "interna_editor"
    assert res_500.categoria == "http_definitivo"
    assert res_500.codigo_http == 500

    res_connect = classificar_erro(httpx.ConnectError("sem rota", request=req))
    assert res_connect.origem == "externa_ambiental"
    assert res_connect.categoria == "offline_rede"

    res_read_to = classificar_erro(httpx.ReadTimeout("demorou", request=req))
    assert res_read_to.origem == "externa_ambiental"
    assert res_read_to.categoria == "timeout"

    http_err_429 = urllib.error.HTTPError("https://x", 429, "Too Many", {}, None)  # type: ignore[arg-type]
    assert classificar_erro(http_err_429).origem == "externa_ambiental"
    http_err_404 = urllib.error.HTTPError("https://x", 404, "Not Found", {}, None)  # type: ignore[arg-type]
    assert classificar_erro(http_err_404).origem == "interna_editor"


def test_excecao_customizada_com_status_http() -> None:
    class ErroServico(Exception):
        def __init__(self, status: int) -> None:
            super().__init__(f"status {status}")
            self.status_code = status

    assert classificar_erro(ErroServico(504)).origem == "externa_ambiental"
    assert classificar_erro(ErroServico(403)).origem == "interna_editor"


def test_classificacao_por_mensagem_textual() -> None:
    res_502 = classificar_erro(RuntimeError("Falha no proxy: HTTP 502 Bad Gateway"))
    assert res_502.origem == "externa_ambiental"
    assert res_502.categoria == "http_transitorio"
    assert res_502.codigo_http == 502

    res_rede = classificar_erro(RuntimeError("failed to resolve address for github.com"))
    assert res_rede.origem == "externa_ambiental"
    assert res_rede.categoria == "offline_rede"

    res_to = classificar_erro("Operation timed out after 10s")
    assert res_to.origem == "externa_ambiental"
    assert res_to.categoria == "timeout"

    res_interno = classificar_erro(RuntimeError("Campo Protobuf inesperado"))
    assert res_interno.origem == "interna_editor"
    assert res_interno.categoria == "interno"

    assert classificar_erro(None).origem == "interna_editor"


def test_arquivo_externo_fornecido_pelo_usuario_classificado_como_externo() -> None:
    res_io = classificar_erro(OSError("arquivo corrompido"), arquivo_externo=True)
    assert res_io.origem == "externa_ambiental"
    assert res_io.categoria == "arquivo_externo"

    res_val = classificar_erro(ValueError("formato invalido"), arquivo_externo=True)
    assert res_val.origem == "externa_ambiental"
    assert res_val.categoria == "arquivo_externo"

    # Erro de programação continua sendo interno mesmo com arquivo_externo=True
    res_prog = classificar_erro(TypeError("bug interno"), arquivo_externo=True)
    assert res_prog.origem == "interna_editor"
    assert res_prog.categoria == "interno"
