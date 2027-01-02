# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import unittest
from pathlib import Path

from editor.core.serializacao_util import carregar_yaml


class TestWorkflowPrCodeValidator(unittest.TestCase):
    def setUp(self) -> None:
        self.raiz_projeto = Path(__file__).resolve().parent.parent
        self.workflow_path = self.raiz_projeto / ".github" / "workflows" / "pr-code-validator.yml"

        if not self.workflow_path.exists():
            self.skipTest(f"Workflow {self.workflow_path} não encontrado no checkout.")

        with open(self.workflow_path, encoding="utf-8") as f:
            self.conteudo_yaml = carregar_yaml(f)

    def test_workflow_instala_dependencias_graficas_qt(self) -> None:
        """Garante que o validador de PR instala dependências de sistema para Qt/PySide6 no Ubuntu."""
        passos = self.conteudo_yaml["jobs"]["test"]["steps"]
        passo_deps = next(
            (
                s
                for s in passos
                if "dependências gráficas" in s.get("name", "").lower()
                or "qt" in s.get("name", "").lower()
            ),
            None,
        )
        self.assertIsNotNone(
            passo_deps, "Passo de instalação de dependências do Qt não encontrado."
        )
        assert passo_deps is not None
        run_cmd = passo_deps.get("run", "")
        self.assertIn("libegl1", run_cmd)
        self.assertIn("libgl1", run_cmd)
        self.assertIn("libxkbcommon-x11-0", run_cmd)

    def test_etapa_pytest_executa_com_xvfb_e_offscreen(self) -> None:
        """Garante que os testes rodam com xvfb-run e variáveis de ambiente apropriadas para headless."""
        passos = self.conteudo_yaml["jobs"]["test"]["steps"]
        passo_pytest = next((s for s in passos if "pytest" in s.get("name", "").lower()), None)
        self.assertIsNotNone(passo_pytest, "Passo do pytest não encontrado.")
        assert passo_pytest is not None

        run_cmd = passo_pytest.get("run", "")
        env_vars = passo_pytest.get("env", {})

        self.assertIn("xvfb-run", run_cmd)
        self.assertIn("uv run pytest", run_cmd)
        self.assertIn("--cov-branch", run_cmd)
        self.assertIn("--cov-report=json:coverage.json", run_cmd)
        self.assertEqual(str(env_vars.get("CI", "")).lower(), "true")
        self.assertEqual(str(env_vars.get("QT_QPA_PLATFORM", "")), "offscreen")

    def test_workflow_executa_checagem_qualidade_ruff(self) -> None:
        """Garante que a verificação de lint e formatação do Ruff ocorre antes das dependências do Qt."""
        passos = self.conteudo_yaml["jobs"]["test"]["steps"]
        idx_ruff = next(
            (i for i, s in enumerate(passos) if "ruff" in s.get("name", "").lower()),
            None,
        )
        self.assertIsNotNone(idx_ruff, "Passo do Ruff não encontrado.")
        assert idx_ruff is not None

        idx_qt = next(
            (
                i
                for i, s in enumerate(passos)
                if "dependências gráficas" in s.get("name", "").lower()
            ),
            None,
        )
        self.assertIsNotNone(idx_qt, "Passo do Qt não encontrado.")
        assert idx_qt is not None

        # O Ruff deve rodar antes da instalação pesada do Qt para fail-fast imediato
        self.assertLess(idx_ruff, idx_qt)

        run_cmd = passos[idx_ruff].get("run", "")
        self.assertIn("uv run ruff check --output-format=github .", run_cmd)
        self.assertIn("uv run ruff format --check .", run_cmd)

    def test_workflows_pr_possuem_step_sentinela_erro_interno_script_validacao(self) -> None:
        """Garante que pr-code-validator.yml e pr-db-validator.yml separam exit code 10 ([VALIDACAO_PR]) de falhas internas ([ERRO_INTERNO_CI])."""
        passos_code = self.conteudo_yaml["jobs"]["test"]["steps"]
        nomes_code = [s.get("name", "") for s in passos_code]
        self.assertIn("[VALIDACAO_PR] Qualidade de Código (Ruff)", nomes_code)
        self.assertIn("[ERRO_INTERNO_CI] Erro Interno no Validador de Código (Ruff)", nomes_code)
        self.assertIn("[VALIDACAO_PR] Testes Unitários (Pytest)", nomes_code)
        self.assertIn("[ERRO_INTERNO_CI] Erro Interno no Validador de Código (Pytest)", nomes_code)
        self.assertIn("[VALIDACAO_PR] Cobertura de Testes (Ratchet)", nomes_code)
        self.assertIn("[ERRO_INTERNO_CI] Erro Interno no Validador de Cobertura", nomes_code)

        db_workflow_path = self.raiz_projeto / ".github" / "workflows" / "pr-db-validator.yml"
        with open(db_workflow_path, encoding="utf-8") as f:
            conteudo_db = carregar_yaml(f)
        passos_db = conteudo_db["jobs"]["validate"]["steps"]
        nomes_db = [s.get("name", "") for s in passos_db]
        self.assertIn("[VALIDACAO_PR] Recusa na Validação do Database", nomes_db)
        self.assertIn("[ERRO_INTERNO_CI] Erro Interno no Validador do Database", nomes_db)
        passo_coletor_db = next(
            (s for s in passos_db if s.get("id") == "validacao_pr"),
            None,
        )
        self.assertIsNotNone(passo_coletor_db)
        assert passo_coletor_db is not None
        self.assertIn("--commit-head-sha", passo_coletor_db.get("run", ""))

    def test_pr_db_validator_usa_diff_local_e_repositorio_nao_usa_tj_actions(self) -> None:
        """Garante diff local 3-dot com fetch-depth 0 no pr-db-validator e zero uso de tj-actions no repositório."""
        dir_workflows = self.raiz_projeto / ".github" / "workflows"
        for arq_wf in sorted(dir_workflows.glob("*.yml")):
            self.assertNotIn(
                "tj-actions",
                arq_wf.read_text(encoding="utf-8"),
                f"Dependência externa tj-actions encontrada em {arq_wf.name}.",
            )

        db_workflow_path = dir_workflows / "pr-db-validator.yml"
        with open(db_workflow_path, encoding="utf-8") as f:
            conteudo_db = carregar_yaml(f)

        passos_db = conteudo_db["jobs"]["validate"]["steps"]
        passo_checkout = next(
            (s for s in passos_db if str(s.get("uses", "")).startswith("actions/checkout@")),
            None,
        )
        self.assertIsNotNone(passo_checkout)
        assert passo_checkout is not None
        self.assertEqual(passo_checkout.get("with", {}).get("fetch-depth"), 0)

        passo_diff = next((s for s in passos_db if s.get("id") == "changed-files"), None)
        self.assertIsNotNone(passo_diff)
        assert passo_diff is not None
        self.assertNotIn("uses", passo_diff)
        script_diff = passo_diff.get("run", "")
        self.assertIn("serving/integrador_pr_lib.py arquivos-alterados", script_diff)
        self.assertIn("--base-branch", script_diff)
        self.assertIn("--head-ref", script_diff)
        self.assertIn("--sem-blobs", script_diff)
        self.assertIn("--github-output", script_diff)

    def test_workflow_nao_exige_secrets_nem_app_token_para_dependabot_e_forks(self) -> None:
        """Garante que o validador de PR roda sem secrets/GitHub App Token em PRs do Dependabot e de forks."""
        job_test = self.conteudo_yaml["jobs"]["test"]
        passos = job_test["steps"]

        for passo in passos:
            uses = str(passo.get("uses", ""))
            self.assertNotIn(
                "create-github-app-token",
                uses,
                "pr-code-validator.yml não deve exigir actions/create-github-app-token.",
            )
            if uses.startswith("actions/checkout@"):
                self.assertNotIn(
                    "token",
                    passo.get("with", {}),
                    "actions/checkout deve usar o token padrão do workflow sem exigir app-token.",
                )

        texto_job_test = str(job_test)
        self.assertNotIn("secrets.", texto_job_test)
        self.assertNotIn("app-token", texto_job_test)

    def test_job_test_restringe_permissoes_para_leitura_de_conteudo(self) -> None:
        """Garante princípio do menor privilégio no job que executa código de PR."""
        job_test = self.conteudo_yaml["jobs"]["test"]
        self.assertEqual(job_test.get("permissions"), {"contents": "read"})

    def test_pr_code_validator_ignora_parceiros_no_gatilho_mas_inclui_no_sparse_checkout(
        self,
    ) -> None:
        """Garante que PRs exclusivas de `parceiros/**` não acionam Qt/pytest, mas testes enxergam `parceiros/`."""
        on_block = self.conteudo_yaml.get("on") or self.conteudo_yaml.get(True)
        assert isinstance(on_block, dict)
        paths_ignore = on_block["pull_request"]["paths-ignore"]
        self.assertIn("parceiros/**", paths_ignore)

        passos = self.conteudo_yaml["jobs"]["test"]["steps"]
        passo_checkout = next(
            (s for s in passos if str(s.get("uses", "")).startswith("actions/checkout@")),
            None,
        )
        assert passo_checkout is not None
        sparse = str(passo_checkout.get("with", {}).get("sparse-checkout", ""))
        self.assertIn("parceiros", sparse.splitlines())
