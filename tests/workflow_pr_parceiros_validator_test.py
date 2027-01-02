# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes de contrato do workflow leve de validação de Pull Requests em `parceiros/**`."""

from __future__ import annotations

from pathlib import Path

from editor.core.serializacao_util import carregar_yaml

RAIZ_REPOSITORIO = Path(__file__).resolve().parent.parent
CAMINHO_WORKFLOW = RAIZ_REPOSITORIO / ".github" / "workflows" / "pr-parceiros-validator.yml"


def test_workflow_pr_parceiros_dispara_em_parceiros_sem_secrets_nem_qt() -> None:
    """Garante disparo leve em `parceiros/**`, menor privilégio, zero secrets/Qt e suporte a forks."""
    assert CAMINHO_WORKFLOW.is_file(), f"Workflow ausente: {CAMINHO_WORKFLOW}"
    dados = carregar_yaml(CAMINHO_WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(dados, dict)

    on_block = dados.get("on") or dados.get(True)
    assert isinstance(on_block, dict)
    pr_cfg = on_block["pull_request"]
    assert "parceiros/**" in pr_cfg["paths"]

    job = dados["jobs"]["validate-parceiros"]
    assert job.get("permissions") == {"contents": "read"}
    assert int(job.get("timeout-minutes", 0)) >= 25

    texto_job = str(job)
    assert "secrets." not in texto_job
    assert "app-token" not in texto_job
    assert "create-github-app-token" not in texto_job
    assert "xvfb" not in texto_job.lower()
    assert "libegl1" not in texto_job
    assert "tj-actions" not in texto_job


def test_workflow_pr_parceiros_faz_fetch_da_base_valida_srtm_incremental_e_usa_sentinelas() -> None:
    """Garante `git fetch` da base antes de `--base-ref`, grupo `deploy` e sentinelas 10 vs erro interno."""
    dados = carregar_yaml(CAMINHO_WORKFLOW.read_text(encoding="utf-8"))
    passos = dados["jobs"]["validate-parceiros"]["steps"]
    nomes = [p.get("name", "") for p in passos]

    assert "[VALIDACAO_PR] Recusa na Validação de Picos Parceiros" in nomes
    assert "[ERRO_INTERNO_CI] Erro Interno no Validador de Picos Parceiros" in nomes

    passo_deps = next((p for p in passos if "Depend" in p.get("name", "")), None)
    assert passo_deps is not None
    assert "uv sync --frozen --only-group deploy" in passo_deps.get("run", "")

    passo_val = next((p for p in passos if p.get("id") == "validacao_parceiros"), None)
    assert passo_val is not None
    script_val = passo_val.get("run", "")
    assert "git fetch --no-tags --depth=1 origin" in script_val
    assert "scripts.validador_picos_parceiros_lib validar" in script_val
    assert "--base-ref" in script_val
    assert "--no-verificar-srtm" not in script_val
