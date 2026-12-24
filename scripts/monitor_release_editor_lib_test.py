# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes comportamentais e de integração para `scripts/monitor_release_editor_lib.py`
usando repositórios Git reais em `tmp_path` e relógio UTC determinístico injetado.
"""

from __future__ import annotations

import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pytest

from scripts.monitor_release_editor_lib import (
    avaliar_atraso_release_editor,
    executar_cli,
    listar_tags_estaveis_editor,
    obter_data_integracao_migracao_main_utc,
)


def _git_com_data(
    repo_dir: Path,
    args: list[str],
    *,
    data_autor_iso: str,
    data_committer_iso: str | None = None,
) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_DATE": data_autor_iso,
        "GIT_COMMITTER_DATE": data_committer_iso or data_autor_iso,
    }
    res = subprocess.run(
        ["git", *args],
        cwd=repo_dir,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    return res.stdout.strip()


def _inicializar_repo_migracoes(tmp_path: Path) -> Path:
    repo_dir = tmp_path / "repo_monitor"
    repo_dir.mkdir(parents=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Mantenedor"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.email", "m@aresta.local"], cwd=repo_dir, check=True)
    (repo_dir / "migracoes").mkdir()
    (repo_dir / "migracoes" / "0001_inicial.py").write_text("x = 1\n", encoding="utf-8")
    (repo_dir / "migracoes" / "0001_inicial_test.py").write_text("y = 1\n", encoding="utf-8")
    (repo_dir / "migracoes" / "README.md").write_text("# Migrações\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
    _git_com_data(
        repo_dir,
        ["commit", "-m", "chore: migracao 1"],
        data_autor_iso="2026-12-20T10:00:00Z",
    )
    return repo_dir


def test_falha_explicita_quando_nao_ha_tags_estaveis_ignorando_pre_releases(tmp_path: Path) -> None:
    """Deve retornar exit 1 quando não existem tags `editor-vX.Y.Z` estáveis (mesmo com pré-releases)."""
    repo_dir = _inicializar_repo_migracoes(tmp_path)
    subprocess.run(["git", "tag", "editor-v0.8.0-beta.1"], cwd=repo_dir, check=True)
    subprocess.run(["git", "tag", "schema-v1"], cwd=repo_dir, check=True)

    assert listar_tags_estaveis_editor(repo_dir) == []
    res = avaliar_atraso_release_editor(repo_dir)
    assert res.em_dia is False
    assert res.erro_sem_tags is True
    assert res.tag_mais_recente is None
    assert executar_cli(["--repo", str(repo_dir)]) == 1


def test_ordenacao_semantica_de_tags_estaveis_e_editor_em_dia(tmp_path: Path) -> None:
    """Deve selecionar `editor-v0.5.10` acima de `editor-v0.5.2`, ignorando pré-releases, e aprovar quando em dia."""
    repo_dir = _inicializar_repo_migracoes(tmp_path)
    subprocess.run(["git", "tag", "editor-v0.5.2"], cwd=repo_dir, check=True)

    (repo_dir / "migracoes" / "0002_segunda.py").write_text("x = 2\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
    _git_com_data(
        repo_dir,
        ["commit", "-m", "feat: migracao 2"],
        data_autor_iso="2026-12-21T10:00:00Z",
    )
    subprocess.run(["git", "tag", "editor-v0.5.10"], cwd=repo_dir, check=True)
    subprocess.run(["git", "tag", "editor-v0.6.0-rc.1"], cwd=repo_dir, check=True)

    res = avaliar_atraso_release_editor(
        repo_dir,
        agora_utc=lambda: datetime(2026, 12, 24, 12, 0, tzinfo=UTC),
    )
    assert res.em_dia is True
    assert res.tag_mais_recente == "editor-v0.5.10"
    assert res.versao_tag == 2
    assert res.versao_head == 2
    assert res.horas_atraso == 0.0
    assert executar_cli(["--repo", str(repo_dir)]) == 0


def test_merge_commit_de_branch_antiga_mede_atraso_pela_data_de_integracao_na_main(
    tmp_path: Path,
) -> None:
    """
    Dado uma branch de feature criada há > 24h (72h atrás) mas integrada na `main` via
    merge commit `--no-ff` há apenas 2h, `--first-parent` deve medir 2h (`em_dia=True`, exit 0);
    quando o relógio avança para 25h após o merge, deve disparar alerta (`em_dia=False`, exit 1).
    """
    repo_dir = _inicializar_repo_migracoes(tmp_path)
    subprocess.run(["git", "tag", "editor-v0.7.3"], cwd=repo_dir, check=True)

    # Feature branch com commit antigo (72h antes do merge!)
    subprocess.run(
        ["git", "checkout", "-b", "feat/nova-migracao"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    (repo_dir / "migracoes" / "0002_nova.py").write_text("x = 2\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
    _git_com_data(
        repo_dir,
        ["commit", "-m", "feat: cria migracao 0002 na branch"],
        data_autor_iso="2026-12-21T10:00:00Z",
    )

    # Merge --no-ff na main apenas em 2026-12-24T10:00:00Z
    subprocess.run(["git", "checkout", "main"], cwd=repo_dir, check=True, capture_output=True)
    _git_com_data(
        repo_dir,
        ["merge", "--no-ff", "feat/nova-migracao", "-m", "Merge PR #999"],
        data_autor_iso="2026-12-24T10:00:00Z",
        data_committer_iso="2026-12-24T10:00:00Z",
    )

    # 2h após o merge (embora o commit original tenha 74h) -> dentro da janela de 24h!
    res_2h = avaliar_atraso_release_editor(
        repo_dir,
        limite_horas=24.0,
        agora_utc=lambda: datetime(2026, 12, 24, 12, 0, tzinfo=UTC),
    )
    assert res_2h.em_dia is True
    assert res_2h.primeira_migracao_pendente == "0002_nova.py"
    assert res_2h.horas_atraso == pytest.approx(2.0)
    assert (
        executar_cli(
            ["--repo", str(repo_dir), "--limite-horas", "24"],
            agora_utc=lambda: datetime(2026, 12, 24, 12, 0, tzinfo=UTC),
        )
        == 0
    )

    # 25h após o merge -> atraso > 24h -> alerta de release (exit 1)!
    res_25h = avaliar_atraso_release_editor(
        repo_dir,
        limite_horas=24.0,
        agora_utc=lambda: datetime(2026, 12, 25, 11, 0, tzinfo=UTC),
    )
    assert res_25h.em_dia is False
    assert res_25h.horas_atraso == pytest.approx(25.0)
    assert "ALERTA DE RELEASE" in res_25h.mensagem
    assert (
        executar_cli(
            ["--repo", str(repo_dir), "--limite-horas", "24"],
            agora_utc=lambda: datetime(2026, 12, 25, 11, 0, tzinfo=UTC),
        )
        == 1
    )

    # Falha explícita para arquivo inexistente no histórico
    with pytest.raises(RuntimeError, match="Não foi possível determinar"):
        obter_data_integracao_migracao_main_utc(repo_dir, "9999_inexistente.py")
