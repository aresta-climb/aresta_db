# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais em repositórios Git reais para `scripts.etiquetar_schema_lib`."""

from __future__ import annotations

import subprocess
from pathlib import Path

from scripts.etiquetar_schema_lib import (
    etiquetar_schema_anterior_se_necessario,
    executar_cli,
    extrair_maior_migracao_arvore_git,
)


def _git(repo: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return res.stdout.strip()


def _inicializar_repo_com_remote(tmp_path: Path) -> tuple[Path, Path]:
    remoto = tmp_path / "remoto.git"
    remoto.mkdir()
    _git(remoto, "init", "--bare")

    local = tmp_path / "local"
    local.mkdir()
    _git(local, "init", "-b", "main")
    _git(local, "config", "user.name", "Bot Teste")
    _git(local, "config", "user.email", "bot@aresta.local")
    _git(local, "remote", "add", "origin", str(remoto))
    return local, remoto


def _commitar_arquivos(repo: Path, arquivos: dict[str, str], msg: str) -> str:
    for rel, conteudo in arquivos.items():
        destino = repo / rel
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(conteudo, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", msg)
    return _git(repo, "rev-parse", "HEAD")


def test_incremento_simples_cria_tag_anotada_e_faz_push(tmp_path: Path) -> None:
    """Ao elevar de migração 10 para 11, cria e envia tag anotada `schema-v10` em HEAD^1."""
    local, remoto = _inicializar_repo_com_remote(tmp_path)
    sha_v10 = _commitar_arquivos(
        local,
        {
            "migracoes/0010_traducoes.py": "def migrar(p): pass\n",
            "migracoes/0010_traducoes_test.py": "def test_ok(): pass\n",
        },
        "feat: migracao 10",
    )
    _git(local, "push", "-u", "origin", "main")
    _commitar_arquivos(
        local,
        {"migracoes/0011_nova.py": "def migrar(p): pass\n"},
        "feat: migracao 11",
    )
    _git(local, "push", "origin", "main")

    assert extrair_maior_migracao_arvore_git(local, "HEAD^1") == 10
    assert extrair_maior_migracao_arvore_git(local, "HEAD") == 11

    res = etiquetar_schema_anterior_se_necessario(local, fazer_push=True)
    assert res.criada is True
    assert res.ja_existia is False
    assert res.nome_tag == "schema-v10"
    assert res.versao_anterior == 10
    assert res.versao_atual == 11
    assert res.commit_alvo == sha_v10

    # Tag existe no remoto apontando para sha_v10 (peel da tag anotada)
    assert _git(local, "rev-parse", "refs/tags/schema-v10^{commit}") == sha_v10
    assert "refs/tags/schema-v10" in _git(remoto, "show-ref")


def test_salto_multiplo_e_push_com_varios_commits_usando_ref_anterior(tmp_path: Path) -> None:
    """Push com múltiplos commits saltando 10 -> 11 -> 12 cria `schema-v10` no commit `before`."""
    local, _ = _inicializar_repo_com_remote(tmp_path)
    sha_v10 = _commitar_arquivos(
        local,
        {"migracoes/0010_base.py": "def migrar(p): pass\n"},
        "feat: migracao 10",
    )
    _commitar_arquivos(
        local,
        {"migracoes/0011_meio.py": "def migrar(p): pass\n"},
        "feat: migracao 11",
    )
    _commitar_arquivos(
        local,
        {"migracoes/0012_topo.py": "def migrar(p): pass\n"},
        "feat: migracao 12",
    )

    res = etiquetar_schema_anterior_se_necessario(local, ref_anterior=sha_v10, fazer_push=False)
    assert res.criada is True
    assert res.nome_tag == "schema-v10"
    assert res.commit_alvo == sha_v10
    assert res.versao_anterior == 10
    assert res.versao_atual == 12


def test_idempotencia_local_e_remota_e_casos_sem_mudanca(tmp_path: Path) -> None:
    """Não recria tag existente (local ou remota), nem atua sem aumento de versão ou sem pai."""
    local, _ = _inicializar_repo_com_remote(tmp_path)
    # Commit raiz (sem pai) -> nada criado
    _commitar_arquivos(
        local,
        {"migracoes/0010_base.py": "def migrar(p): pass\n"},
        "feat: commit raiz",
    )
    res_raiz = etiquetar_schema_anterior_se_necessario(local, fazer_push=False)
    assert res_raiz.criada is False
    assert res_raiz.nome_tag is None

    # Commit alterando apenas teste da migração 10 -> versão não mudou
    _commitar_arquivos(
        local,
        {"migracoes/0010_base_test.py": "def test_ok(): pass\n"},
        "test: ajuste",
    )
    res_igual = etiquetar_schema_anterior_se_necessario(local, fazer_push=False)
    assert res_igual.criada is False
    assert res_igual.versao_anterior == 10
    assert res_igual.versao_atual == 10

    # Sobe para 11 e envia tag
    _git(local, "push", "-u", "origin", "main")
    _commitar_arquivos(
        local,
        {"migracoes/0011_nova.py": "def migrar(p): pass\n"},
        "feat: migracao 11",
    )
    _git(local, "push", "origin", "main")
    assert etiquetar_schema_anterior_se_necessario(local, fazer_push=True).criada is True

    # 2ª execução local: idempotente (ja_existia=True)
    res_local = etiquetar_schema_anterior_se_necessario(local, fazer_push=True)
    assert res_local.criada is False
    assert res_local.ja_existia is True
    assert res_local.nome_tag == "schema-v10"

    # Remove tag local mantendo-a apenas no remoto: ls-remote detecta e permanece idempotente
    _git(local, "tag", "-d", "schema-v10")
    res_remoto = etiquetar_schema_anterior_se_necessario(local, fazer_push=True)
    assert res_remoto.criada is False
    assert res_remoto.ja_existia is True


def test_primeira_migracao_saindo_de_zero_nao_cria_schema_v0(tmp_path: Path) -> None:
    """Quando o commit anterior não tinha nenhuma migração (versão 0), não cria `schema-v0`."""
    local, _ = _inicializar_repo_com_remote(tmp_path)
    _commitar_arquivos(local, {"README.md": "inicio\n"}, "chore: init")
    _commitar_arquivos(local, {"migracoes/0001_init.py": "def migrar(p): pass\n"}, "feat: m1")

    res = etiquetar_schema_anterior_se_necessario(local, fazer_push=False)
    assert res.criada is False
    assert res.versao_anterior == 0
    assert res.versao_atual == 1


def test_executar_cli_ignora_before_nulo_e_cria_tag(tmp_path: Path) -> None:
    """CLI trata `before` todo zeros, cria tag, reporta idempotência e caso sem avanço."""
    local, _ = _inicializar_repo_com_remote(tmp_path)
    _commitar_arquivos(local, {"migracoes/0010_a.py": "def migrar(p): pass\n"}, "feat: 10")
    _commitar_arquivos(local, {"migracoes/0011_b.py": "def migrar(p): pass\n"}, "feat: 11")

    args = [
        "--repo",
        str(local),
        "--ref-anterior",
        "0000000000000000000000000000000000000000",
    ]
    assert executar_cli(args) == 0
    assert "schema-v10" in _git(local, "tag", "-l")
    # 2ª execução -> tag já existe
    assert executar_cli(args) == 0
    # Commit sem elevação de migração -> sem avanço
    _commitar_arquivos(local, {"README.md": "doc\n"}, "docs: update")
    assert executar_cli(["--repo", str(local)]) == 0
