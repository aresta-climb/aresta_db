# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes ponta a ponta contra servidor HTTP real em loopback para `cliente_commits_github`."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from editor.core.cliente_commits_github import (
    ArquivoCommitGithub,
    ClienteCommitsGithubHttp,
    ErroConsultaCommitsGithub,
    descobrir_commit_pai_schema_compativel,
)
from editor.core.cliente_commits_github_fake import ClienteCommitsGithubFake


def _iniciar_servidor_github_local(
    respostas: dict[str, tuple[int, Any]],
) -> tuple[ThreadingHTTPServer, str, list[str]]:
    rotas_chamadas: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            rotas_chamadas.append(self.path)
            status, corpo = respostas.get(self.path, (404, {"message": "Not Found"}))
            payload = json.dumps(corpo).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: Any) -> None:
            _ = (format, args)

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    porta = servidor.server_address[1]
    thread = threading.Thread(target=servidor.serve_forever, daemon=True)
    thread.start()
    return servidor, f"http://127.0.0.1:{porta}", rotas_chamadas


def test_cliente_http_descobre_commit_pai_da_primeira_migracao_superior() -> None:
    """Consulta API REST em loopback e retorna parents[0] do commit mais antigo com migração > N."""
    respostas = {
        "/repos/aresta-climb/aresta_db/commits?sha=main&path=migracoes&per_page=30": (
            200,
            [
                {"sha": "sha_m12", "parents": [{"sha": "sha_m11"}]},
                {"sha": "sha_m11", "parents": [{"sha": "sha_v10_limpo"}]},
                {"sha": "sha_v10_limpo", "parents": [{"sha": "sha_v09"}]},
            ],
        ),
        "/repos/aresta-climb/aresta_db/commits/sha_m12": (
            200,
            {
                "sha": "sha_m12",
                "parents": [{"sha": "sha_m11"}],
                "files": [{"filename": "migracoes/0012_futura.py", "status": "added"}],
            },
        ),
        "/repos/aresta-climb/aresta_db/commits/sha_m11": (
            200,
            {
                "sha": "sha_m11",
                "parents": [{"sha": "sha_v10_limpo"}],
                "files": [
                    {"filename": "migracoes/0011_nova.py", "status": "added"},
                    {"filename": "migracoes/0011_nova_test.py", "status": "added"},
                ],
            },
        ),
        "/repos/aresta-climb/aresta_db/commits/sha_v10_limpo": (
            200,
            {
                "sha": "sha_v10_limpo",
                "parents": [{"sha": "sha_v09"}],
                "files": [{"filename": "migracoes/0010_atual.py", "status": "added"}],
            },
        ),
    }
    servidor, url_base, rotas = _iniciar_servidor_github_local(respostas)
    try:
        cliente = ClienteCommitsGithubHttp(url_base_api=url_base, timeout_segundos=5.0)
        sha_pai = descobrir_commit_pai_schema_compativel(versao_editor=10, cliente=cliente)
        assert sha_pai == "sha_v10_limpo"
        assert len(rotas) == 4
    finally:
        servidor.shutdown()
        servidor.server_close()


def test_cliente_http_trata_rate_limit_403_e_erro_de_rede() -> None:
    """HTTP 403 (rate limit) e falha de conexão lançam ErroConsultaCommitsGithub explícito."""
    servidor, url_base, _ = _iniciar_servidor_github_local(
        {
            "/repos/aresta-climb/aresta_db/commits?sha=main&path=migracoes&per_page=30": (
                403,
                {"message": "API rate limit exceeded"},
            )
        }
    )
    try:
        cliente = ClienteCommitsGithubHttp(url_base_api=url_base, timeout_segundos=5.0)
        with pytest.raises(ErroConsultaCommitsGithub, match="403"):
            descobrir_commit_pai_schema_compativel(versao_editor=10, cliente=cliente)
    finally:
        servidor.shutdown()
        servidor.server_close()

    # Servidor já encerrado -> falha de rede
    cliente_offline = ClienteCommitsGithubHttp(url_base_api=url_base, timeout_segundos=1.0)
    with pytest.raises(ErroConsultaCommitsGithub):
        descobrir_commit_pai_schema_compativel(versao_editor=10, cliente=cliente_offline)


def test_descobrir_commit_pai_respeita_teto_de_10_inspecoes_e_ignora_modificacoes() -> None:
    """Respeita teto máximo de 10 detalhes e ignora modificações, arquivos fora de migracoes/ e testes."""
    fake = ClienteCommitsGithubFake()
    fake.registrar_commit(
        sha="sha_readme",
        pai_sha="pai_readme",
        arquivos=(
            ArquivoCommitGithub(caminho="README.md", status="added"),
            ArquivoCommitGithub(caminho="migracoes/0015_so_teste_test.py", status="added"),
        ),
    )
    for i in range(15):
        fake.registrar_commit(
            sha=f"sha_{i}",
            pai_sha=f"pai_{i}",
            arquivos=(
                ArquivoCommitGithub(
                    caminho=f"migracoes/00{20 + i}_mod.py",
                    status="modified",
                ),
            ),
        )

    assert descobrir_commit_pai_schema_compativel(versao_editor=10, cliente=fake) is None
    assert len(fake.shas_detalhados_consultados) == 10
