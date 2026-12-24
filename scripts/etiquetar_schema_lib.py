# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca pura (stdlib Python 3.13 + CLI `git`) para criar automaticamente tags anotadas
`schema-v{N}` no último commit íntegro anterior a um avanço de versão em `migracoes/`.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

_EXPRESSAO_MIGRACAO_PY = re.compile(r"^(\d{4})_.*\.py$")
_SHA_NULO = "0" * 40


@dataclass(frozen=True)
class ResultadoEtiquetagemSchema:
    """Resultado determinístico da tentativa de etiquetar o schema anterior na branch `main`."""

    criada: bool
    ja_existia: bool
    nome_tag: str | None
    versao_anterior: int
    versao_atual: int
    commit_alvo: str | None


def _executar_git(
    diretorio_repo: Path, *args: str, check: bool = True
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=diretorio_repo,
        check=check,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def extrair_maior_migracao_arvore_git(diretorio_repo: Path, ref_git: str) -> int:
    """Retorna a maior versão numérica `00XX_*.py` (excluindo `*_test.py`) em `<ref_git>:migracoes/`."""
    res = _executar_git(diretorio_repo, "ls-tree", "--name-only", ref_git, "migracoes/")
    max_versao = 0
    for linha in res.stdout.splitlines():
        nome = linha.strip().rsplit("/", 1)[-1]
        if not nome or nome.endswith("_test.py"):
            continue
        match = _EXPRESSAO_MIGRACAO_PY.match(nome)
        if match:
            versao = int(match.group(1))
            if versao > max_versao:
                max_versao = versao
    return max_versao


def _resolver_commit_sha(diretorio_repo: Path, ref_git: str) -> str | None:
    res = _executar_git(
        diretorio_repo, "rev-parse", "--verify", f"{ref_git}^{{commit}}", check=False
    )
    if res.returncode != 0:
        return None
    return res.stdout.strip()


def _tag_existe_local(diretorio_repo: Path, nome_tag: str) -> bool:
    res = _executar_git(
        diretorio_repo, "rev-parse", "--verify", f"refs/tags/{nome_tag}", check=False
    )
    return res.returncode == 0


def _tag_existe_remoto(diretorio_repo: Path, remote: str, nome_tag: str) -> bool:
    res = _executar_git(
        diretorio_repo,
        "ls-remote",
        "--tags",
        remote,
        f"refs/tags/{nome_tag}",
        check=True,
    )
    return bool(res.stdout.strip())


def etiquetar_schema_anterior_se_necessario(
    diretorio_repo: Path,
    *,
    ref_atual: str = "HEAD",
    ref_anterior: str = "HEAD^1",
    fazer_push: bool = False,
    remote: str = "origin",
) -> ResultadoEtiquetagemSchema:
    """
    Compara a maior migração entre `ref_anterior` e `ref_atual`. Se `versao_atual > versao_anterior`
    e `versao_anterior > 0`, cria a tag anotada `schema-v{versao_anterior}` apontando para
    `ref_anterior` de forma idempotente (verificando existência local e remota).
    """
    sha_anterior = _resolver_commit_sha(diretorio_repo, ref_anterior)
    versao_atual = extrair_maior_migracao_arvore_git(diretorio_repo, ref_atual)
    if sha_anterior is None:
        return ResultadoEtiquetagemSchema(
            criada=False,
            ja_existia=False,
            nome_tag=None,
            versao_anterior=0,
            versao_atual=versao_atual,
            commit_alvo=None,
        )

    versao_anterior = extrair_maior_migracao_arvore_git(diretorio_repo, sha_anterior)
    if versao_anterior <= 0 or versao_atual <= versao_anterior:
        return ResultadoEtiquetagemSchema(
            criada=False,
            ja_existia=False,
            nome_tag=None,
            versao_anterior=versao_anterior,
            versao_atual=versao_atual,
            commit_alvo=sha_anterior,
        )

    nome_tag = f"schema-v{versao_anterior}"
    if _tag_existe_local(diretorio_repo, nome_tag) or (
        fazer_push and _tag_existe_remoto(diretorio_repo, remote, nome_tag)
    ):
        return ResultadoEtiquetagemSchema(
            criada=False,
            ja_existia=True,
            nome_tag=nome_tag,
            versao_anterior=versao_anterior,
            versao_atual=versao_atual,
            commit_alvo=sha_anterior,
        )

    mensagem_tag = (
        f"Último commit compatível com o schema de migração v{versao_anterior} "
        f"(antes da migração v{versao_atual})."
    )
    _executar_git(diretorio_repo, "tag", "-a", nome_tag, "-m", mensagem_tag, sha_anterior)
    if fazer_push:
        _executar_git(diretorio_repo, "push", remote, f"refs/tags/{nome_tag}")

    return ResultadoEtiquetagemSchema(
        criada=True,
        ja_existia=False,
        nome_tag=nome_tag,
        versao_anterior=versao_anterior,
        versao_atual=versao_atual,
        commit_alvo=sha_anterior,
    )


def executar_cli(argv: list[str] | None = None) -> int:
    """Ponto de entrada CLI utilizado pelo workflow `.github/workflows/etiquetar-schema-migracao.yml`."""
    parser = argparse.ArgumentParser(
        description="Cria automaticamente a tag anotada schema-v{N} quando a main eleva migrações."
    )
    parser.add_argument("--repo", type=str, default=".", help="Caminho do repositório Git.")
    parser.add_argument("--ref-atual", type=str, default="HEAD")
    parser.add_argument("--ref-anterior", type=str, default="HEAD^1")
    parser.add_argument("--remote", type=str, default="origin")
    parser.add_argument("--push", action="store_true", help="Envia a tag criada para o remote.")
    args = parser.parse_args(argv)

    ref_ant = args.ref_anterior.strip()
    if not ref_ant or ref_ant == _SHA_NULO:
        ref_ant = "HEAD^1"

    resultado = etiquetar_schema_anterior_se_necessario(
        Path(args.repo),
        ref_atual=args.ref_atual,
        ref_anterior=ref_ant,
        fazer_push=bool(args.push),
        remote=args.remote,
    )
    if resultado.criada:
        print(
            f"✅ Tag '{resultado.nome_tag}' criada em {resultado.commit_alvo} "
            f"(migração {resultado.versao_anterior} -> {resultado.versao_atual})."
        )
    elif resultado.ja_existia:
        print(f"ℹ️ Tag '{resultado.nome_tag}' já existe; nenhuma ação necessária.")
    else:
        print(
            f"ℹ️ Sem avanço de migração para etiquetar "
            f"(anterior={resultado.versao_anterior}, atual={resultado.versao_atual})."
        )
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(executar_cli())
