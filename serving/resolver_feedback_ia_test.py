# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes comportamentais e de integração para a CLI determinística `serving/resolver_feedback_ia.py`:
`listar-pendentes`, `preparar-contexto`, `validar-e-publicar`, `marcar-aguardando-humano`
e `executar_commit_e_push_git` com DCO (`-s`) e escopo restrito a `database/<croqui_id>/`.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from aresta_api.src.triagem_github_bot import ItemFilaTriagem
from serving.agente_feedback.cliente_github_feedback import DadosIssueOuPr
from serving.agente_feedback.cliente_github_feedback_fake import ClienteGithubFeedbackFake
from serving.resolver_feedback_ia import executar_cli, executar_commit_e_push_git


def _criar_croqui_compilavel(pasta_db: Path) -> Path:
    from scripts.migrador import obter_ultima_versao_migracao

    pasta_croqui = pasta_db / "br_mg_teste"
    (pasta_croqui / "imagens").mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (80, 80), color=(30, 50, 70)).save(
        pasta_croqui / "imagens" / "capa.webp", format="WEBP"
    )
    (pasta_croqui / "croqui.yaml").write_text(
        f"""# SPDX-License-Identifier: ODbL-1.0
# Copyright (C) 2026 Aresta Climb Contributors
uid: Ygo9aN5g9LtcLo
id: br_mg_teste
nome: Pico Teste
cidade: Araxá
estado: MG
idioma_original: pt
resumo: Descrição do pico
caminho_thumbnail: imagens/capa.webp
ultima_migracao: {obter_ultima_versao_migracao()}
publicar_croqui: true
setores_ou_grupos:
- setor:
    caminho: setor_a.md
""",
        encoding="utf-8",
    )
    (pasta_croqui / "setor_a.md").write_text(
        """---
# SPDX-License-Identifier: ODbL-1.0
# Copyright (C) 2026 Aresta Climb Contributors
uid: dwuQyJozrODbgq
nome: Setor A
escaladas:
- uid: 0u3XfCe434ygyF
  via_esportiva:
    nome: Excalibur
    dificuldade: BR_7C
---

Texto do setor A.
""",
        encoding="utf-8",
    )
    return pasta_croqui


def test_executa_commit_assinado_e_push_capturando_novos_e_removidos_sem_tocar_fora(
    tmp_path: Path,
) -> None:
    remoto = tmp_path / "remoto.git"
    subprocess.run(["git", "init", "--bare", str(remoto)], check=True, capture_output=True)

    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", str(remoto), str(clone)], check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Aresta Bot"], cwd=clone, check=True)
    subprocess.run(["git", "config", "user.email", "bot@arestaclimb.com"], cwd=clone, check=True)

    pasta_croqui = clone / "database" / "br_mg_teste"
    pasta_croqui.mkdir(parents=True)
    arq_antigo = pasta_croqui / "antigo.md"
    arq_antigo.write_text("antigo", encoding="utf-8")
    arq_fora = clone / "README.md"
    arq_fora.write_text("original", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=clone, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=clone, check=True, capture_output=True)

    arq_antigo.unlink()
    (pasta_croqui / "setor_novo.md").write_text("novo setor", encoding="utf-8")
    arq_fora.write_text("sujo fora do escopo", encoding="utf-8")

    executar_commit_e_push_git(
        branch_alvo="ai-fix/issue-108",
        mensagem_commit="fix: migra setor\n\nFixes #108",
        pasta_croqui=pasta_croqui,
        diretorio_repo=clone,
    )

    arquivos_commit = subprocess.run(
        ["git", "show", "--name-status", "--format=", "refs/heads/ai-fix/issue-108"],
        cwd=remoto,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "D\tdatabase/br_mg_teste/antigo.md" in arquivos_commit
    assert "A\tdatabase/br_mg_teste/setor_novo.md" in arquivos_commit
    assert "README.md" not in arquivos_commit


def test_executar_cli_ponta_a_ponta_todos_os_subcomandos_deterministicos(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Exercita `listar-pendentes`, `preparar-contexto`, `validar-e-publicar` e `marcar-aguardando-humano`."""
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    subprocess.run(["git", "init"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Teste"], cwd=repo_dir, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo_dir, check=True)

    pasta_db = repo_dir / "database"
    pasta_croqui = _criar_croqui_compilavel(pasta_db)
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True)
    subprocess.run(["git", "commit", "-m", "base"], cwd=repo_dir, check=True, capture_output=True)

    fake_gh = ClienteGithubFeedbackFake()
    fake_gh.registrar_pendentes_croqui(
        [
            ItemFilaTriagem(
                repositorio="aresta-climb/aresta_db",
                numero=88,
                titulo="[Croqui | br_mg_teste] Grau",
                url_html="https://github.com/aresta-climb/aresta_db/issues/88",
                eh_pull_request=False,
                motivo_entrada="feedback_croqui",
                prioridade_ordenacao=1,
                instrucao_ai_fix=None,
                labels=("feedback:croqui",),
            )
        ]
    )
    fake_gh.registrar_issue_ou_pr(
        DadosIssueOuPr(
            numero=88,
            titulo="[Croqui | br_mg_teste] Grau",
            corpo="## Descrição\nExcalibur é 8a",
            labels=["feedback:croqui"],
            eh_pull_request=False,
            branch_head=None,
        )
    )

    # 1. listar-pendentes
    rc_lista = executar_cli(
        ["--diretorio-database", str(pasta_db), "listar-pendentes", "--limite", "5"],
        cliente_github=fake_gh,
        diretorio_repo=repo_dir,
    )
    assert rc_lista == 0
    dados_lista = json.loads(capsys.readouterr().out)
    assert [item["numero"] for item in dados_lista["itens"]] == [88]

    # 2. preparar-contexto
    dir_ctx = tmp_path / "ctx"
    rc_prep = executar_cli(
        [
            "--diretorio-database",
            str(pasta_db),
            "preparar-contexto",
            "--numero",
            "88",
            "--diretorio-saida",
            str(dir_ctx),
        ],
        cliente_github=fake_gh,
        diretorio_repo=repo_dir,
    )
    assert rc_prep == 0
    dados_prep = json.loads(capsys.readouterr().out)
    assert dados_prep["status"] == "pronto"
    assert dados_prep["croqui_id"] == "br_mg_teste"

    # 3. validar-e-publicar extraindo base automaticamente de HEAD do Git real
    setor_md = pasta_croqui / "setor_a.md"
    setor_md.write_text(
        setor_md.read_text(encoding="utf-8").replace("BR_7C", "BR_8A"),
        encoding="utf-8",
    )
    commits_feitos: list[str] = []
    rc_pub = executar_cli(
        [
            "--diretorio-database",
            str(pasta_db),
            "validar-e-publicar",
            "--numero",
            "88",
            "--croqui-id",
            "br_mg_teste",
            "--titulo-pr",
            "fix(br_mg_teste): corrige grau",
            "--resumo",
            "Atualizado para 8a.",
        ],
        cliente_github=fake_gh,
        executor_git=lambda branch, _msg, _pasta: commits_feitos.append(branch),
        diretorio_repo=repo_dir,
    )
    assert rc_pub == 0
    dados_pub = json.loads(capsys.readouterr().out)
    assert dados_pub["status"] == "pr_criada"
    assert commits_feitos == ["ai-fix/issue-88"]

    # 4. validar-e-publicar com erro de validação -> código de saída 1
    setor_md.write_text(
        setor_md.read_text(encoding="utf-8").replace("BR_8A", "GRAU_INVALIDO"),
        encoding="utf-8",
    )
    rc_err = executar_cli(
        [
            "--diretorio-database",
            str(pasta_db),
            "validar-e-publicar",
            "--numero",
            "88",
            "--croqui-id",
            "br_mg_teste",
            "--titulo-pr",
            "fix",
            "--resumo",
            "inválido",
            "--diretorio-base-referencia",
            dados_prep["diretorio_base_referencia"],
        ],
        cliente_github=fake_gh,
        executor_git=lambda _b, _m, _p: None,
        diretorio_repo=repo_dir,
    )
    assert rc_err == 1
    assert json.loads(capsys.readouterr().out)["status"] == "falha_validacao"

    # 5. marcar-aguardando-humano
    rc_hum = executar_cli(
        [
            "--diretorio-database",
            str(pasta_db),
            "marcar-aguardando-humano",
            "--numero",
            "88",
            "--motivo",
            "Ambiguidade na via citada.",
            "--croqui-id",
            "br_mg_teste",
            "--diretorio-base-referencia",
            dados_prep["diretorio_base_referencia"],
        ],
        cliente_github=fake_gh,
        diretorio_repo=repo_dir,
    )
    assert rc_hum == 0
    assert json.loads(capsys.readouterr().out)["status"] == "aguardando_humano"
    assert fake_gh.labels_estado_por_issue[88] == "ia:aguardando-humano"
