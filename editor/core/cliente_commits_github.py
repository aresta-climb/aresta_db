# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Fronteira HTTP injetável para descoberta do último commit compatível na linhagem `main`
via API REST pública do GitHub (`commits?sha=main&path=migracoes`), utilizada exclusivamente
como contingência explícita quando a tag `schema-v{N}` estiver ausente no remoto.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol

from scripts.migrador import EXPRESSAO_MIGRACAO

URL_BASE_GITHUB_API_PADRAO = "https://api.github.com"
REPOSITORIO_PADRAO = "aresta-climb/aresta_db"
LIMITE_INSPECOES_DETALHE_PADRAO = 10


class ErroConsultaCommitsGithub(RuntimeError):
    """Exceção lançada quando a consulta de commits na API do GitHub falha ou sofre rate limit."""


@dataclass(frozen=True)
class ArquivoCommitGithub:
    """Representa um arquivo alterado em um commit retornado pela API REST do GitHub."""

    caminho: str
    status: str


@dataclass(frozen=True)
class ResumoCommitGithub:
    """Metadados essenciais de um commit da linhagem `main` que tocou `migracoes/`."""

    sha: str
    pai_sha: str | None


class ClienteCommitsGithubProtocolo(Protocol):
    """Contrato compartilhado entre `ClienteCommitsGithubHttp` e `ClienteCommitsGithubFake`."""

    def listar_commits_migracoes(self, limite: int = 30) -> list[ResumoCommitGithub]: ...

    def obter_arquivos_commit(self, sha: str) -> tuple[ArquivoCommitGithub, ...]: ...


class ClienteCommitsGithubHttp:
    """Cliente HTTP leve (timeout curto) para consultar commits de `migracoes/` na API do GitHub."""

    def __init__(
        self,
        *,
        repositorio: str = REPOSITORIO_PADRAO,
        url_base_api: str = URL_BASE_GITHUB_API_PADRAO,
        timeout_segundos: float = 5.0,
    ) -> None:
        self._repositorio = repositorio
        self._url_base_api = url_base_api.rstrip("/")
        self._timeout = timeout_segundos

    def _requisitar_json(self, caminho: str) -> Any:
        url = f"{self._url_base_api}{caminho}"
        req = urllib.request.Request(
            url=url,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": "Aresta-Editor",
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detalhe = exc.read().decode("utf-8", errors="replace")
            raise ErroConsultaCommitsGithub(
                f"Erro HTTP {exc.code} ao consultar commits de migrações no GitHub: {detalhe}"
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            raise ErroConsultaCommitsGithub(
                f"Falha de comunicação com a API do GitHub ao consultar migrações: {exc}"
            ) from exc

    def listar_commits_migracoes(self, limite: int = 30) -> list[ResumoCommitGithub]:
        """Lista os commits mais recentes na branch `main` que tocaram o diretório `migracoes/`."""
        query = urllib.parse.urlencode({"sha": "main", "path": "migracoes", "per_page": limite})
        itens: list[dict[str, Any]] = self._requisitar_json(
            f"/repos/{self._repositorio}/commits?{query}"
        )
        resultado: list[ResumoCommitGithub] = []
        for item in itens:
            pais = item.get("parents") or []
            pai_sha = str(pais[0]["sha"]) if pais and isinstance(pais[0], dict) else None
            resultado.append(ResumoCommitGithub(sha=str(item["sha"]), pai_sha=pai_sha))
        return resultado

    def obter_arquivos_commit(self, sha: str) -> tuple[ArquivoCommitGithub, ...]:
        """Retorna a tupla de arquivos (`filename`, `status`) modificados no commit `sha`."""
        dados: dict[str, Any] = self._requisitar_json(
            f"/repos/{self._repositorio}/commits/{urllib.parse.quote(sha, safe='')}"
        )
        arquivos = dados.get("files") or []
        return tuple(
            ArquivoCommitGithub(
                caminho=str(arq.get("filename") or ""),
                status=str(arq.get("status") or ""),
            )
            for arq in arquivos
            if isinstance(arq, dict)
        )


def _commit_introduziu_migracao_superior(
    arquivos: tuple[ArquivoCommitGithub, ...],
    versao_editor: int,
) -> bool:
    for arq in arquivos:
        if arq.status not in ("added", "renamed"):
            continue
        if not arq.caminho.startswith("migracoes/"):
            continue
        nome = arq.caminho.rsplit("/", 1)[-1]
        if nome.endswith(("_test.py", "_test.pyc")):
            continue
        match = EXPRESSAO_MIGRACAO.match(nome)
        if match and int(match.group(1)) > versao_editor:
            return True
    return False


def descobrir_commit_pai_schema_compativel(
    versao_editor: int,
    cliente: ClienteCommitsGithubProtocolo,
    *,
    limite_listagem: int = 30,
    max_inspecoes_detalhe: int = LIMITE_INSPECOES_DETALHE_PADRAO,
) -> str | None:
    """
    Identifica na linhagem `main` o commit pai (`parents[0]`) imediatamente anterior ao commit
    mais antigo que introduziu (`added`/`renamed`) uma migração com versão `> versao_editor`,
    respeitando o limite máximo de consultas de detalhe na API do GitHub.
    """
    commits = cliente.listar_commits_migracoes(limite=limite_listagem)
    candidato_pai: str | None = None
    for resumo in commits[:max_inspecoes_detalhe]:
        arquivos = cliente.obter_arquivos_commit(resumo.sha)
        if _commit_introduziu_migracao_superior(arquivos, versao_editor):
            candidato_pai = resumo.pai_sha
    return candidato_pai
