# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes espelhados garantindo que `ClienteCommitsGithubFake` cumpre o contrato real."""

from __future__ import annotations

import pytest

from editor.core.cliente_commits_github import (
    ArquivoCommitGithub,
    ErroConsultaCommitsGithub,
    descobrir_commit_pai_schema_compativel,
)
from editor.core.cliente_commits_github_fake import ClienteCommitsGithubFake


def test_fake_lista_e_detalha_commits_deterministicamente() -> None:
    """Fake retorna commits registrados em ordem e resolve o commit pai compatível."""
    fake = ClienteCommitsGithubFake()
    fake.registrar_commit(
        sha="c2",
        pai_sha="c1",
        arquivos=(ArquivoCommitGithub("migracoes/0011_nova.py", "added"),),
    )
    fake.registrar_commit(
        sha="c1",
        pai_sha="c0",
        arquivos=(ArquivoCommitGithub("migracoes/0010_base.py", "added"),),
    )

    lista = fake.listar_commits_migracoes(limite=1)
    assert [c.sha for c in lista] == ["c2"]

    detalhes = fake.obter_arquivos_commit("c2")
    assert detalhes == (ArquivoCommitGithub("migracoes/0011_nova.py", "added"),)
    assert descobrir_commit_pai_schema_compativel(versao_editor=10, cliente=fake) == "c1"


def test_fake_simula_erro_deterministico_e_commit_inexistente() -> None:
    """Fake propaga ErroConsultaCommitsGithub quando configurado ou para SHA desconhecido."""
    fake_vazio = ClienteCommitsGithubFake()
    with pytest.raises(ErroConsultaCommitsGithub, match="desconhecido"):
        fake_vazio.obter_arquivos_commit("sha_inexistente")

    fake_erro = ClienteCommitsGithubFake(erro_simulado="HTTP 403: rate limit")
    with pytest.raises(ErroConsultaCommitsGithub, match="403"):
        fake_erro.listar_commits_migracoes()
    with pytest.raises(ErroConsultaCommitsGithub, match="403"):
        fake_erro.obter_arquivos_commit("qualquer")
