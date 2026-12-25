# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes de comportamento e integração para `ClienteGithubFeedback` usando
micro-servidor HTTP local real para exercitar endpoints REST do GitHub,
fila de pendências `feedback:croqui`, labels `ia:*`, identidade do bot e download de anexos.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from aresta_api.src.triagem_github_bot import NOME_BOT_ARESTA
from serving.agente_feedback.cliente_github_feedback import (
    ClienteGithubFeedback,
    ErroComunicacaoGithub,
)


class _ManipuladorGithubLocal(BaseHTTPRequestHandler):
    rotas_get: dict[str, tuple[int, Any, str]] = {}
    rotas_post: dict[str, tuple[int, Any]] = {}
    requisicoes_post: list[tuple[str, dict[str, Any]]] = []
    requisicoes_delete: list[str] = []

    def do_GET(self) -> None:
        status, conteudo, content_type = _ManipuladorGithubLocal.rotas_get.get(
            self.path, (404, {"message": "Not Found"}, "application/json")
        )
        corpo_bytes = (
            conteudo if isinstance(conteudo, bytes) else json.dumps(conteudo).encode("utf-8")
        )
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(corpo_bytes)))
        self.end_headers()
        self.wfile.write(corpo_bytes)

    def do_POST(self) -> None:
        tamanho = int(self.headers.get("Content-Length", "0"))
        corpo = json.loads(self.rfile.read(tamanho).decode("utf-8"))
        _ManipuladorGithubLocal.requisicoes_post.append((self.path, corpo))
        status, payload = _ManipuladorGithubLocal.rotas_post.get(
            self.path, (201, {"number": 101, "html_url": "https://github.com/org/repo/pull/101"})
        )
        corpo_bytes = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo_bytes)))
        self.end_headers()
        self.wfile.write(corpo_bytes)

    def do_DELETE(self) -> None:
        _ManipuladorGithubLocal.requisicoes_delete.append(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"[]")

    def log_message(self, format: str, *args: Any) -> None:
        pass


@pytest.fixture
def servidor_github_local() -> Any:
    _ManipuladorGithubLocal.rotas_get = {}
    _ManipuladorGithubLocal.rotas_post = {}
    _ManipuladorGithubLocal.requisicoes_post = []
    _ManipuladorGithubLocal.requisicoes_delete = []
    servidor = HTTPServer(("127.0.0.1", 0), _ManipuladorGithubLocal)
    porta = servidor.server_port
    thread = threading.Thread(target=servidor.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{porta}", _ManipuladorGithubLocal
    servidor.shutdown()
    servidor.server_close()


def test_consulta_issue_pr_arquivos_fila_labels_cria_pr_comenta_e_baixa_anexo(
    servidor_github_local: Any,
) -> None:
    url_base, estado = servidor_github_local
    estado.rotas_get["/repos/aresta-climb/aresta_db/issues/10"] = (
        200,
        {
            "number": 10,
            "title": "[Croqui | br_mg_araxa] Feedback",
            "body": "Corpo da issue",
            "labels": [{"name": "feedback:croqui"}, {"name": "ia:aguardando-humano"}],
        },
        "application/json",
    )
    estado.rotas_get["/repos/aresta-climb/aresta_db/issues?state=open&per_page=100&page=1"] = (
        200,
        [
            {
                "number": 10,
                "title": "[Croqui | br_mg_araxa] Feedback",
                "body": "Corpo da issue",
                "labels": [{"name": "feedback:croqui"}],
                "created_at": "2026-12-10T10:00:00Z",
                "html_url": "https://github.com/aresta-climb/aresta_db/issues/10",
            }
        ],
        "application/json",
    )
    estado.rotas_get["/repos/aresta-climb/aresta_db/issues/10/comments?per_page=100"] = (
        200,
        [],
        "application/json",
    )
    estado.rotas_get[f"/users/{NOME_BOT_ARESTA}"] = (
        200,
        {"id": 777},
        "application/json",
    )
    estado.rotas_get["/repos/aresta-climb/aresta_db/issues/20"] = (
        200,
        {
            "number": 20,
            "title": "PR existente",
            "body": "Corpo PR",
            "labels": [],
            "pull_request": {"url": f"{url_base}/repos/aresta-climb/aresta_db/pulls/20"},
        },
        "application/json",
    )
    estado.rotas_get["/repos/aresta-climb/aresta_db/pulls/20"] = (
        200,
        {"number": 20, "head": {"ref": "ai-fix/issue-10"}},
        "application/json",
    )
    estado.rotas_get["/repos/aresta-climb/aresta_db/pulls/20/files?per_page=100"] = (
        200,
        [{"filename": "database/br_mg_araxa/setor_a.md"}],
        "application/json",
    )
    estado.rotas_get[
        "/repos/aresta-climb/aresta_db/pulls?head=aresta-climb%3Aai-fix%2Fissue-10&state=open"
    ] = (
        200,
        [{"number": 20, "html_url": "https://github.com/aresta-climb/aresta_db/pull/20"}],
        "application/json",
    )
    estado.rotas_get[
        "/repos/aresta-climb/aresta_db/pulls?head=aresta-climb%3Abranch-vazia&state=open"
    ] = (200, [], "application/json")
    estado.rotas_get["/anexos/10/screenshot.webp"] = (200, b"bytes_webp", "image/webp")

    cliente = ClienteGithubFeedback(
        token="ghs_teste",
        repositorio="aresta-climb/aresta_db",
        url_base_api=url_base,
    )

    issue = cliente.obter_issue_ou_pr(10)
    assert issue.numero == 10
    assert issue.eh_pull_request is False
    assert "feedback:croqui" in issue.labels

    pendentes = cliente.listar_pendentes_croqui(limite=5)
    assert [item.numero for item in pendentes] == [10]

    cliente.aplicar_label_estado_ia(10, "ia:pr-aberta")
    assert any("ia%3Aaguardando-humano" in rota for rota in estado.requisicoes_delete)
    assert (
        "/repos/aresta-climb/aresta_db/issues/10/labels",
        {"labels": ["ia:pr-aberta"]},
    ) in estado.requisicoes_post

    assert cliente.obter_identidade_git_bot() == (
        NOME_BOT_ARESTA,
        f"777+{NOME_BOT_ARESTA}@users.noreply.github.com",
    )

    pr_info = cliente.obter_issue_ou_pr(20)
    assert pr_info.eh_pull_request is True
    assert pr_info.branch_head == "ai-fix/issue-10"

    assert cliente.obter_arquivos_modificados_pr(20) == ["database/br_mg_araxa/setor_a.md"]

    pr_encontrada = cliente.buscar_pr_aberta_por_branch("ai-fix/issue-10")
    assert pr_encontrada is not None
    assert pr_encontrada.numero == 20
    assert cliente.buscar_pr_aberta_por_branch("branch-vazia") is None

    nova_pr = cliente.criar_pull_request(
        branch_head="ai-fix/issue-11",
        titulo="fix: ajuste",
        corpo="Fixes #11",
    )
    assert nova_pr.numero == 101

    cliente.publicar_comentario(10, "Comentário de teste")
    assert estado.requisicoes_post[-1] == (
        "/repos/aresta-climb/aresta_db/issues/10/comments",
        {"body": "Comentário de teste"},
    )

    anexo = cliente.baixar_imagem_anexo(f"{url_base}/anexos/10/screenshot.webp")
    assert anexo == (b"bytes_webp", "image/webp")
    assert cliente.baixar_imagem_anexo(f"{url_base}/anexos/404.webp") is None


def test_lanca_erro_comunicacao_em_resposta_http_de_erro(servidor_github_local: Any) -> None:
    url_base, _ = servidor_github_local
    cliente = ClienteGithubFeedback(
        token="ghs_teste",
        repositorio="aresta-climb/aresta_db",
        url_base_api=url_base,
    )

    with pytest.raises(ErroComunicacaoGithub, match="HTTP 404"):
        cliente.obter_issue_ou_pr(9999)


def test_listar_prs_abertas_croqui_conteudo_e_label_rastreio(
    servidor_github_local: Any,
) -> None:
    """Valida filtro de PRs internas de croqui, conflito REST (ignorando None), conteúdo base64 e label de rastreio."""
    import base64

    url_base, estado = servidor_github_local
    estado.rotas_get[
        "/repos/aresta-climb/aresta_db/pulls?state=open&base=main&sort=created&direction=asc&per_page=100"
    ] = (
        200,
        [
            # 1. Fork externo -> ignorado
            {
                "number": 101,
                "title": "PR de fork",
                "html_url": "https://github.com/aresta-climb/aresta_db/pull/101",
                "created_at": "2026-12-20T10:00:00Z",
                "labels": [],
                "head": {
                    "ref": "edicao-bau-1111",
                    "sha": "1" * 40,
                    "repo": {"full_name": "externo/aresta_db"},
                },
            },
            # 2. Branch de código (fora dos prefixos de croqui) -> ignorada
            {
                "number": 102,
                "title": "PR de código",
                "html_url": "https://github.com/aresta-climb/aresta_db/pull/102",
                "created_at": "2026-12-20T11:00:00Z",
                "labels": [],
                "head": {
                    "ref": "feat/editor-novo",
                    "sha": "2" * 40,
                    "repo": {"full_name": "aresta-climb/aresta_db"},
                },
            },
            # 3. Marcada com ia:aguardando-humano -> ignorada
            {
                "number": 103,
                "title": "PR aguardando humano",
                "html_url": "https://github.com/aresta-climb/aresta_db/pull/103",
                "created_at": "2026-12-20T12:00:00Z",
                "labels": [{"name": "ia:aguardando-humano"}],
                "head": {
                    "ref": "edicao-bau-3333",
                    "sha": "3" * 40,
                    "repo": {"full_name": "aresta-climb/aresta_db"},
                },
            },
            # 4. PR interna com mergeable=False -> em_conflito=True
            {
                "number": 104,
                "title": "Croqui A conflito",
                "html_url": "https://github.com/aresta-climb/aresta_db/pull/104",
                "created_at": "2026-12-21T10:00:00Z",
                "labels": [],
                "head": {
                    "ref": "edicao-bau-4444",
                    "sha": "4" * 40,
                    "repo": {"full_name": "aresta-climb/aresta_db"},
                },
            },
            # 5. PR interna com mergeable=None (calculando) -> em_conflito=False
            {
                "number": 105,
                "title": "Croqui B calculando",
                "html_url": "https://github.com/aresta-climb/aresta_db/pull/105",
                "created_at": "2026-12-21T11:00:00Z",
                "labels": [],
                "head": {
                    "ref": "sugestao-cipo-5555",
                    "sha": "5" * 40,
                    "repo": {"full_name": "aresta-climb/aresta_db"},
                },
            },
            # 6. PR interna com mergeable_state=dirty -> em_conflito=True
            {
                "number": 106,
                "title": "Croqui C dirty",
                "html_url": "https://github.com/aresta-climb/aresta_db/pull/106",
                "created_at": "2026-12-21T12:00:00Z",
                "labels": [{"name": "ia:pr-reconciliada"}],
                "head": {
                    "ref": "proposta-serra-6666",
                    "sha": "6" * 40,
                    "repo": {"full_name": "aresta-climb/aresta_db"},
                },
            },
        ],
        "application/json",
    )
    estado.rotas_get["/repos/aresta-climb/aresta_db/pulls/104"] = (
        200,
        {"number": 104, "mergeable": False, "mergeable_state": "dirty"},
        "application/json",
    )
    estado.rotas_get["/repos/aresta-climb/aresta_db/pulls/105"] = (
        200,
        {"number": 105, "mergeable": None, "mergeable_state": "unknown"},
        "application/json",
    )
    estado.rotas_get["/repos/aresta-climb/aresta_db/pulls/106"] = (
        200,
        {"number": 106, "mergeable": True, "mergeable_state": "dirty"},
        "application/json",
    )
    yaml_b64 = base64.b64encode(b"id: bau\nultima_migracao: 5\n").decode("ascii")
    estado.rotas_get[
        f"/repos/aresta-climb/aresta_db/contents/database/bau/croqui.yaml?ref={'4' * 40}"
    ] = (200, {"content": yaml_b64}, "application/json")
    estado.rotas_get[
        f"/repos/aresta-climb/aresta_db/contents/database/erro500/croqui.yaml?ref={'4' * 40}"
    ] = (500, {"message": "Internal Error"}, "application/json")

    cliente = ClienteGithubFeedback(
        token="ghs_teste",
        repositorio="aresta-climb/aresta_db",
        url_base_api=url_base,
    )

    prs = cliente.listar_prs_abertas_croqui()
    assert [p.numero for p in prs] == [104, 105, 106]
    assert prs[0].em_conflito is True
    assert prs[1].em_conflito is False
    assert prs[2].em_conflito is True

    # Conteúdo base64, 404 -> None e 500 -> ErroComunicacaoGithub
    assert (
        cliente.obter_conteudo_arquivo_pr("4" * 40, "database/bau/croqui.yaml")
        == b"id: bau\nultima_migracao: 5\n"
    )
    assert cliente.obter_conteudo_arquivo_pr("4" * 40, "database/nao_existe/croqui.yaml") is None
    with pytest.raises(ErroComunicacaoGithub, match="HTTP 500"):
        cliente.obter_conteudo_arquivo_pr("4" * 40, "database/erro500/croqui.yaml")

    # Label de rastreio garante criação e aplica sem deletar outras labels
    cliente.aplicar_label_rastreio(104, "ia:pr-reconciliada", "0e8a16", "Reconciliada")
    assert estado.requisicoes_delete == []
    assert (
        "/repos/aresta-climb/aresta_db/issues/104/labels",
        {"labels": ["ia:pr-reconciliada"]},
    ) in estado.requisicoes_post
