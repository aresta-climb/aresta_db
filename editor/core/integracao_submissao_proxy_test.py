# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from __future__ import annotations

from pathlib import Path
from typing import Any

import pygit2
import pytest

from editor.core.gerenciador_sessao import SessaoUsuario
from editor.core.servico_submissao import ResultadoSubmissao, ServicoSubmissao
from editor.core.servidor_http_core_fake import (
    RequisicaoHttpCore,
    RespostaHttpCore,
    ServidorHttpCoreFake,
)


def criar_ambiente_git_real(
    tmp_path: Path,
) -> tuple[Path, pygit2.Repository, Path, pygit2.Repository]:
    """Inicializa um repositório bare remoto real e seu clone local na branch `main`."""
    caminho_bare = tmp_path / "remoto_bare.git"
    bare = pygit2.init_repository(str(caminho_bare), bare=True, initial_head="main")

    idx = pygit2.Index()
    blob_readme = bare.create_blob(b"# Repositorio Aresta DB\n")
    idx.add(pygit2.IndexEntry("README.md", blob_readme, pygit2.enums.FileMode.BLOB))
    tree = idx.write_tree(bare)
    autor = pygit2.Signature("Sistema Aresta", "sistema@aresta.local")
    bare.create_commit("refs/heads/main", autor, autor, "Commit inicial oficial", tree, [])

    caminho_repo = tmp_path / "aresta_db"
    repo = pygit2.clone_repository(str(caminho_bare), str(caminho_repo))
    repo.config["user.name"] = "Sistema Aresta"
    repo.config["user.email"] = "sistema@aresta.local"
    return caminho_bare, bare, caminho_repo, repo


@pytest.fixture
def ambiente_submissao(tmp_path: Path) -> dict[str, Any]:
    caminho_bare, bare, caminho_repo, repo = criar_ambiente_git_real(tmp_path)

    caminho_croqui = tmp_path / "croqui_experimental" / "database" / "pedra_do_bau"
    caminho_croqui.mkdir(parents=True)

    arquivo_croqui = caminho_croqui / "croqui.yaml"
    arquivo_croqui.write_text("id: pedra_do_bau\nnome: Pedra do Baú\n", encoding="utf-8")

    arquivo_imagem = caminho_croqui / "foto1.jpg"
    arquivo_imagem.write_bytes(b"\xff\xd8\xff\xe0_TESTE_IMAGEM")

    sessao = SessaoUsuario(
        email="colaborador@arestaclimb.com",
        nome_completo="Carlos Escalador",
        jwt_supabase="jwt.valido.teste",
        token_atualizacao="refresh.valido.teste",
        token_github=None,
    )

    return {
        "caminho_bare": caminho_bare,
        "bare": bare,
        "repo": repo,
        "caminho_repo": caminho_repo,
        "caminho_croqui": caminho_croqui,
        "sessao": sessao,
    }


class TesteIntegracaoSubmissaoProxy:
    """Valida o contrato de fronteira fim-a-fim da submissão com Git bare real e HTTP loopback."""

    def teste_fluxo_submissao_fim_a_fim_sucesso(self, ambiente_submissao: dict[str, Any]) -> None:
        caminho_bare: Path = ambiente_submissao["caminho_bare"]
        bare: pygit2.Repository = ambiente_submissao["bare"]
        caminho_repo: Path = ambiente_submissao["caminho_repo"]
        caminho_croqui: Path = ambiente_submissao["caminho_croqui"]
        sessao: SessaoUsuario = ambiente_submissao["sessao"]
        repo: pygit2.Repository = ambiente_submissao["repo"]

        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "GET",
                "/auth/v1/user",
                corpo_json={
                    "id": "user-123",
                    "email": "colaborador@arestaclimb.com",
                    "user_metadata": {"autor_nome_publico": "Carlos Escalador"},
                },
                status=200,
            )

            def _responder_create_pr(req: RequisicaoHttpCore) -> RespostaHttpCore:
                payload = req.corpo_json
                return RespostaHttpCore.de_json(
                    {
                        "sucesso": True,
                        "pr_number": 42,
                        "pr_url": "https://github.com/aresta-climb/aresta_db/pull/42",
                        "branch": payload["branch"],
                    },
                    status=200,
                )

            srv.registrar_manipulador("POST", "/functions/v1/create-pr", _responder_create_pr)

            servico = ServicoSubmissao(
                caminho_repo_base=caminho_repo,
                url_supabase=srv.url_base,
                chave_publica="chave-publica-teste",
                url_git_proxy=str(caminho_bare),
            )

            resultado = servico.submeter_sugestao(
                caminho_database_croqui=caminho_croqui,
                id_croqui="pedra_do_bau",
                titulo="Adição de novas vias no Baú",
                descricao="Vias conquistadas no setor sul",
                sessao=sessao,
            )

            assert isinstance(resultado, ResultadoSubmissao)
            assert resultado.sucesso is True
            assert resultado.pr_number == 42
            assert resultado.pr_url == "https://github.com/aresta-climb/aresta_db/pull/42"
            assert resultado.nome_branch.startswith("edicao-pedra_do_bau-")

            # Valida que o commit foi assinado com a SessaoUsuario na branch da PR local e remota (bare)
            branch_commit = repo.lookup_reference(f"refs/heads/{resultado.nome_branch}").peel(
                pygit2.Commit
            )
            commit_remoto = bare.lookup_reference(f"refs/heads/{resultado.nome_branch}").peel(
                pygit2.Commit
            )
            assert commit_remoto.id == branch_commit.id
            assert commit_remoto.author.name == "Carlos Escalador"
            assert commit_remoto.author.email == "colaborador@arestaclimb.com"
            assert "edicao(pedra_do_bau): Adição de novas vias no Baú" in commit_remoto.message
            assert (
                "Signed-off-by: Carlos Escalador <colaborador@arestaclimb.com>"
                in commit_remoto.message
            )
            blob_yaml = bare[commit_remoto.tree["database/pedra_do_bau/croqui.yaml"].id]
            assert isinstance(blob_yaml, pygit2.Blob)
            assert b"Pedra do Ba" in blob_yaml.data

            # Valida autenticação HTTP nas chamadas ao Supabase Auth e à Edge Function create-pr
            assert len(srv.requisicoes) == 2
            assert srv.requisicoes[0].caminho == "/auth/v1/user"
            assert srv.requisicoes[0].cabecalhos["authorization"] == "Bearer jwt.valido.teste"
            assert srv.requisicoes[1].caminho == "/functions/v1/create-pr"
            assert srv.requisicoes[1].cabecalhos["authorization"] == "Bearer jwt.valido.teste"
            assert srv.requisicoes[1].corpo_json["branch"] == resultado.nome_branch

    def teste_fluxo_submissao_com_token_github_usuario(
        self, ambiente_submissao: dict[str, Any]
    ) -> None:
        """Verifica a propagação do token_github do usuário até a chamada real de abertura do PR."""
        caminho_bare: Path = ambiente_submissao["caminho_bare"]
        bare: pygit2.Repository = ambiente_submissao["bare"]
        caminho_repo: Path = ambiente_submissao["caminho_repo"]
        caminho_croqui: Path = ambiente_submissao["caminho_croqui"]
        sessao: SessaoUsuario = ambiente_submissao["sessao"]
        sessao.token_github = "gho_token_usuario_oauth_123"

        chamadas_create_pr: list[dict[str, Any]] = []

        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "GET",
                "/auth/v1/user",
                corpo_json={
                    "id": "user-123",
                    "email": "colaborador@arestaclimb.com",
                    "user_metadata": {"autor_nome_publico": "Carlos Escalador"},
                },
                status=200,
            )

            def _responder_create_pr(req: RequisicaoHttpCore) -> RespostaHttpCore:
                payload = req.corpo_json
                chamadas_create_pr.append(payload)
                return RespostaHttpCore.de_json(
                    {
                        "sucesso": True,
                        "pr_number": 88,
                        "pr_url": "https://github.com/aresta-climb/aresta_db/pull/88",
                        "branch": payload.get("branch"),
                    },
                    status=200,
                )

            srv.registrar_manipulador("POST", "/functions/v1/create-pr", _responder_create_pr)

            servico = ServicoSubmissao(
                caminho_repo_base=caminho_repo,
                url_supabase=srv.url_base,
                chave_publica="chave-publica-teste",
                url_git_proxy=str(caminho_bare),
            )

            resultado = servico.submeter_sugestao(
                caminho_database_croqui=caminho_croqui,
                id_croqui="pedra_do_bau",
                titulo="Adição de vias",
                descricao="Descrição",
                sessao=sessao,
            )

            assert resultado.sucesso is True
            assert resultado.pr_number == 88
            assert f"refs/heads/{resultado.nome_branch}" in bare.references
            assert len(chamadas_create_pr) == 1
            assert (
                chamadas_create_pr[0].get("token_usuario_github") == "gho_token_usuario_oauth_123"
            )
