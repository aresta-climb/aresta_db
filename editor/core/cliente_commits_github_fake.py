# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca test-only de Fake determinístico em memória para `ClienteCommitsGithubProtocolo`.
"""

from __future__ import annotations

from editor.core.cliente_commits_github import (
    ArquivoCommitGithub,
    ErroConsultaCommitsGithub,
    ResumoCommitGithub,
)


class ClienteCommitsGithubFake:
    """Fake determinístico em memória que cumpre `ClienteCommitsGithubProtocolo`."""

    def __init__(self, erro_simulado: str | None = None) -> None:
        self._erro_simulado = erro_simulado
        self._commits: list[ResumoCommitGithub] = []
        self._arquivos_por_sha: dict[str, tuple[ArquivoCommitGithub, ...]] = {}
        self.shas_detalhados_consultados: list[str] = []

    def registrar_commit(
        self,
        *,
        sha: str,
        pai_sha: str | None,
        arquivos: tuple[ArquivoCommitGithub, ...],
    ) -> None:
        """Registra um commit em ordem cronológica reversa (mais recente primeiro)."""
        self._commits.append(ResumoCommitGithub(sha=sha, pai_sha=pai_sha))
        self._arquivos_por_sha[sha] = arquivos

    def listar_commits_migracoes(self, limite: int = 30) -> list[ResumoCommitGithub]:
        """Retorna até `limite` commits registrados ou lança o erro simulado."""
        if self._erro_simulado is not None:
            raise ErroConsultaCommitsGithub(self._erro_simulado)
        return list(self._commits[:limite])

    def obter_arquivos_commit(self, sha: str) -> tuple[ArquivoCommitGithub, ...]:
        """Retorna os arquivos registrados para `sha` ou lança `ErroConsultaCommitsGithub`."""
        if self._erro_simulado is not None:
            raise ErroConsultaCommitsGithub(self._erro_simulado)
        if sha not in self._arquivos_por_sha:
            raise ErroConsultaCommitsGithub(f"Commit desconhecido no Fake: '{sha}'.")
        self.shas_detalhados_consultados.append(sha)
        return self._arquivos_por_sha[sha]
