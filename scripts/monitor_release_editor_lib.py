# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca pura (stdlib Python 3.13 + CLI `git`) para monitorar diariamente (e em cortes
de release) se existem novas migrações integradas à `main` há mais de 24 horas sem uma
tag estável de release do Aresta Editor (`editor-vX.Y.Z`).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

_PADRAO_TAG_EDITOR_ESTAVEL = re.compile(r"^editor-v(\d+)\.(\d+)\.(\d+)$")
_PADRAO_ARQUIVO_MIGRACAO = re.compile(r"^(\d{4})_.*\.py$")


@dataclass(frozen=True)
class ResultadoMonitorReleaseEditor:
    """Resultado determinístico da verificação de atraso de release do Aresta Editor."""

    em_dia: bool
    tag_mais_recente: str | None
    versao_tag: int
    versao_head: int
    primeira_migracao_pendente: str | None
    data_integracao_utc: datetime | None
    horas_atraso: float | None
    mensagem: str
    erro_sem_tags: bool = False


def _executar_git(
    diretorio_repo: Path,
    *args: str,
    check: bool = True,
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


def listar_tags_estaveis_editor(
    diretorio_repo: Path,
) -> list[tuple[tuple[int, int, int], str]]:
    """Lista tags estáveis `editor-vX.Y.Z` ordenadas semanticamente (ignorando pré-releases)."""
    res = _executar_git(diretorio_repo, "tag", "--list", "editor-v*")
    encontradas: list[tuple[tuple[int, int, int], str]] = []
    for linha in res.stdout.splitlines():
        nome = linha.strip()
        match = _PADRAO_TAG_EDITOR_ESTAVEL.match(nome)
        if not match:
            continue
        versao_semver = (int(match.group(1)), int(match.group(2)), int(match.group(3)))
        encontradas.append((versao_semver, nome))
    encontradas.sort(key=lambda item: item[0])
    return encontradas


def obter_ultima_tag_estavel_editor(diretorio_repo: Path) -> str | None:
    """Retorna a tag semântica estável `editor-vX.Y.Z` mais recente ou None se inexistente."""
    tags = listar_tags_estaveis_editor(diretorio_repo)
    if not tags:
        return None
    return tags[-1][1]


def listar_migracoes_na_arvore(diretorio_repo: Path, ref_git: str) -> dict[int, str]:
    """Mapeia `{numero_migracao: nome_arquivo}` em `<ref_git>:migracoes/` (ignorando `*_test.py`)."""
    res = _executar_git(diretorio_repo, "ls-tree", "--name-only", ref_git, "migracoes/")
    mapa: dict[int, str] = {}
    for linha in res.stdout.splitlines():
        nome = linha.strip().rsplit("/", 1)[-1]
        if not nome or nome.endswith("_test.py"):
            continue
        match = _PADRAO_ARQUIVO_MIGRACAO.match(nome)
        if match:
            mapa[int(match.group(1))] = nome
    return mapa


def obter_data_integracao_migracao_main_utc(
    diretorio_repo: Path,
    nome_arquivo_migracao: str,
    *,
    ref_head: str = "HEAD",
) -> datetime:
    """
    Obtém o instante UTC em que `migracoes/<nome_arquivo_migracao>` entrou na linhagem
    principal (`--first-parent --no-renames --diff-filter=A --format=%cI --reverse`).
    """
    caminho_rel = f"migracoes/{nome_arquivo_migracao}"
    res = _executar_git(
        diretorio_repo,
        "log",
        "--first-parent",
        "--no-renames",
        "--diff-filter=A",
        "--format=%cI",
        "--reverse",
        ref_head,
        "--",
        caminho_rel,
    )
    linhas = [linha.strip() for linha in res.stdout.splitlines() if linha.strip()]
    if not linhas:
        raise RuntimeError(
            f"Não foi possível determinar a data de integração na main para '{caminho_rel}'."
        )
    return datetime.fromisoformat(linhas[0]).astimezone(UTC)


def avaliar_atraso_release_editor(
    diretorio_repo: Path,
    *,
    limite_horas: float = 24.0,
    ref_head: str = "HEAD",
    agora_utc: Callable[[], datetime] | None = None,
) -> ResultadoMonitorReleaseEditor:
    """
    Verifica se a última tag estável `editor-vX.Y.Z` já cobre todas as migrações em `ref_head`
    ou se a primeira migração pendente ultrapassou `limite_horas` desde a integração na `main`.
    """
    migracoes_head = listar_migracoes_na_arvore(diretorio_repo, ref_head)
    versao_head = max(migracoes_head, default=0)

    tag_mais_recente = obter_ultima_tag_estavel_editor(diretorio_repo)
    if tag_mais_recente is None:
        return ResultadoMonitorReleaseEditor(
            em_dia=False,
            tag_mais_recente=None,
            versao_tag=0,
            versao_head=versao_head,
            primeira_migracao_pendente=None,
            data_integracao_utc=None,
            horas_atraso=None,
            mensagem=(
                "🚨 ERRO: Nenhuma tag estável `editor-vX.Y.Z` foi encontrada no repositório "
                "(tags de pré-release são ignoradas)."
            ),
            erro_sem_tags=True,
        )

    migracoes_tag = listar_migracoes_na_arvore(diretorio_repo, tag_mais_recente)
    versao_tag = max(migracoes_tag, default=0)

    if versao_head <= versao_tag:
        return ResultadoMonitorReleaseEditor(
            em_dia=True,
            tag_mais_recente=tag_mais_recente,
            versao_tag=versao_tag,
            versao_head=versao_head,
            primeira_migracao_pendente=None,
            data_integracao_utc=None,
            horas_atraso=0.0,
            mensagem=(
                f"✅ Aresta Editor em dia: última tag estável `{tag_mais_recente}` "
                f"(migração {versao_tag}) cobre `HEAD` (migração {versao_head})."
            ),
        )

    versao_pendente = min(v for v in migracoes_head if v > versao_tag)
    arquivo_pendente = migracoes_head[versao_pendente]
    data_integracao = obter_data_integracao_migracao_main_utc(
        diretorio_repo,
        arquivo_pendente,
        ref_head=ref_head,
    )
    instante_atual = (agora_utc() if agora_utc is not None else datetime.now(UTC)).astimezone(UTC)
    horas_atraso = max(0.0, (instante_atual - data_integracao).total_seconds() / 3600.0)

    if horas_atraso <= limite_horas:
        return ResultadoMonitorReleaseEditor(
            em_dia=True,
            tag_mais_recente=tag_mais_recente,
            versao_tag=versao_tag,
            versao_head=versao_head,
            primeira_migracao_pendente=arquivo_pendente,
            data_integracao_utc=data_integracao,
            horas_atraso=horas_atraso,
            mensagem=(
                f"⏳ Migração pendente `{arquivo_pendente}` (v{versao_tag} -> v{versao_head}) "
                f"integrada há {horas_atraso:.1f}h (dentro da janela de {limite_horas:.0f}h "
                f"desde `{tag_mais_recente}`)."
            ),
        )

    return ResultadoMonitorReleaseEditor(
        em_dia=False,
        tag_mais_recente=tag_mais_recente,
        versao_tag=versao_tag,
        versao_head=versao_head,
        primeira_migracao_pendente=arquivo_pendente,
        data_integracao_utc=data_integracao,
        horas_atraso=horas_atraso,
        mensagem=(
            f"🚨 ALERTA DE RELEASE DO EDITOR: a migração `{arquivo_pendente}` "
            f"(schema v{versao_tag} em `{tag_mais_recente}` -> v{versao_head} em `main`) "
            f"está na `main` há {horas_atraso:.1f}h (limite: {limite_horas:.0f}h). "
            "Publique uma nova versão estável do Aresta Editor para evitar acúmulo de PRs defasadas."
        ),
    )


def executar_cli(
    argv: list[str] | None = None,
    *,
    diretorio_repo: Path | None = None,
    agora_utc: Callable[[], datetime] | None = None,
) -> int:
    """Ponto de entrada CLI: retorna 0 se o Editor estiver em dia ou dentro do SLA, 1 se atrasado."""
    for stream in (sys.stdout, sys.stderr):
        getattr(stream, "reconfigure", lambda **_kw: None)(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description="Monitora atraso de release do Aresta Editor após novas migrações na main."
    )
    parser.add_argument(
        "--repo",
        type=Path,
        default=diretorio_repo or Path(__file__).resolve().parent.parent,
        help="Caminho raiz do repositório Git aresta_db.",
    )
    parser.add_argument(
        "--limite-horas",
        type=float,
        default=24.0,
        help="Janela máxima em horas entre a entrada da migração na main e a tag estável editor-v*.",
    )
    parser.add_argument(
        "--ref-head",
        type=str,
        default="HEAD",
        help="Referência Git de topo da branch principal (padrão: HEAD).",
    )
    args = parser.parse_args(argv)

    resultado = avaliar_atraso_release_editor(
        args.repo,
        limite_horas=args.limite_horas,
        ref_head=args.ref_head,
        agora_utc=agora_utc,
    )
    print(resultado.mensagem)
    return 0 if resultado.em_dia else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(executar_cli())
