# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes unitários espelhados para ServidorHttpReleaseFake (100% cobertura linha e branch).
"""

import json
import urllib.error
import urllib.request

import pytest
import requests

from editor.release_tools.servidor_http_release_fake import ServidorHttpReleaseFake


def test_servidor_http_release_fake_post_com_json() -> None:
    """Registra método, caminho, cabeçalhos e corpo JSON em requisições POST reais."""
    with ServidorHttpReleaseFake(status_resposta=200) as servidor:
        req = urllib.request.Request(
            f"{servidor.url_base}/zones/z1/purge_cache",
            data=json.dumps({"files": ["https://exemplo/a"]}).encode("utf-8"),
            headers={"Authorization": "Bearer segredo", "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 200
            assert json.loads(resp.read().decode("utf-8")) == {"success": True}

        assert len(servidor.requisicoes) == 1
        recebida = servidor.requisicoes[0]
        assert recebida.metodo == "POST"
        assert recebida.caminho == "/zones/z1/purge_cache"
        assert recebida.cabecalhos["authorization"] == "Bearer segredo"
        assert recebida.corpo_json == {"files": ["https://exemplo/a"]}


def test_servidor_http_release_fake_post_sem_corpo_e_status_204() -> None:
    """Suporta resposta HTTP 204 sem corpo e POST com payload vazio."""
    with ServidorHttpReleaseFake(status_resposta=204) as servidor:
        req = urllib.request.Request(f"{servidor.url_base}/vazio", method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.status == 204
            assert resp.read() == b""

        assert servidor.requisicoes[0].corpo_json is None


def test_servidor_http_release_fake_head_e_status_erro() -> None:
    """Responde requisições HEAD corretamente com status configurável (ex.: 404)."""
    with ServidorHttpReleaseFake(status_resposta=404) as servidor:
        req = urllib.request.Request(f"{servidor.url_base}/summary", method="HEAD")
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req, timeout=5)
        assert exc_info.value.code == 404
        assert servidor.requisicoes[0].metodo == "HEAD"


def test_servidor_http_release_fake_fechar_conexao_sem_resposta() -> None:
    """Permite simular queda abrupta de rede disparando RequestException imediata."""
    with ServidorHttpReleaseFake(fechar_conexao_sem_resposta=True) as servidor:
        with pytest.raises(requests.RequestException):
            requests.post(f"{servidor.url_base}/queda", json={"files": []}, timeout=5)
        assert len(servidor.requisicoes) == 1
