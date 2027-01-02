# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes automatizados para validação do arquivo de configuração do DCO (.github/dco.yml)
e do workflow do integrador de Pull Requests (.github/workflows/pr-integrator.yml).
"""

import unittest
from pathlib import Path

from editor.core.serializacao_util import carregar_yaml


class TestWorkflowPrIntegratorDco(unittest.TestCase):
    """Testa a configuração do DCO e a delegação do workflow do integrador para `serving/integrador_pr_lib.py`."""

    def setUp(self) -> None:
        self.raiz_projeto = Path(__file__).resolve().parent.parent
        self.caminho_dco = self.raiz_projeto / ".github" / "dco.yml"
        self.caminho_workflow = self.raiz_projeto / ".github" / "workflows" / "pr-integrator.yml"

    def test_arquivo_dco_config_existe_e_desativa_exigencia_para_membros(self) -> None:
        """Garante que .github/dco.yml existe e possui a diretiva require.members configurada como false."""
        self.assertTrue(
            self.caminho_dco.exists(), "O arquivo .github/dco.yml deve existir na raiz."
        )

        with open(self.caminho_dco, encoding="utf-8") as f:
            conteudo = carregar_yaml(f)

        self.assertIsInstance(
            conteudo, dict, "O conteúdo de .github/dco.yml deve ser um dicionário YAML."
        )
        self.assertIn(
            "require", conteudo, "A chave 'require' deve estar presente no .github/dco.yml."
        )
        self.assertIn(
            "members",
            conteudo["require"],
            "A subchave 'members' deve estar presente sob 'require'.",
        )
        self.assertFalse(
            conteudo["require"]["members"],
            "A diretiva require.members deve ser explicitamente False para isentar membros com commits verificados.",
        )

    def test_workflow_pr_integrator_possui_passo_verificacao_dco_antes_do_merge(self) -> None:
        """Garante que pr-integrator.yml possui uma etapa dedicada para verificar o DCO antes do merge."""
        self.assertTrue(
            self.caminho_workflow.exists(), "O workflow pr-integrator.yml deve existir."
        )

        with open(self.caminho_workflow, encoding="utf-8") as f:
            conteudo_workflow = carregar_yaml(f)

        passos = conteudo_workflow["jobs"]["integrate"]["steps"]
        nomes_passos = [p.get("name", "") for p in passos]

        passo_dco = next((p for p in passos if "DCO" in p.get("name", "")), None)
        self.assertIsNotNone(
            passo_dco,
            f"Passo de verificação de DCO não encontrado em pr-integrator.yml. Passos atuais: {nomes_passos}",
        )
        assert passo_dco is not None

        indice_dco = passos.index(passo_dco)
        passo_push = next((p for p in passos if "Commitar" in p.get("name", "")), None)
        self.assertIsNotNone(passo_push, "Passo de commit e push não encontrado.")
        assert passo_push is not None
        indice_push = passos.index(passo_push)

        self.assertLess(
            indice_push,
            indice_dco,
            "A verificação do DCO deve ser executada após o push das compilações de deploy.",
        )

        passo_merge = next((p for p in passos if "Merge" in p.get("name", "")), None)
        self.assertIsNotNone(passo_merge, "Passo de merge do PR não encontrado.")
        assert passo_merge is not None
        indice_merge = passos.index(passo_merge)

        self.assertLess(
            indice_dco,
            indice_merge,
            "A verificação do DCO deve ser executada obrigatoriamente antes do merge do PR.",
        )

        env_dco = passo_dco.get("env", {})
        self.assertEqual(
            env_dco.get("GH_TOKEN"),
            "${{ steps.app-token.outputs.token }}",
            "O token usado deve ser o app-token com credenciais do bot.",
        )

        script_dco = passo_dco.get("run", "")
        self.assertIn("serving/integrador_pr_lib.py", script_dco)
        self.assertIn("verificar-dco", script_dco)

    def test_workflow_pr_integrator_possui_passo_aguardar_e_validar_checagens_antes_do_deploy(
        self,
    ) -> None:
        """Garante que pr-integrator.yml valida todos os checks ativos antes de instalar dependências e rodar deploy."""
        self.assertTrue(
            self.caminho_workflow.exists(), "O workflow pr-integrator.yml deve existir."
        )

        with open(self.caminho_workflow, encoding="utf-8") as f:
            conteudo_workflow = carregar_yaml(f)

        passos = conteudo_workflow["jobs"]["integrate"]["steps"]
        nomes_passos = [p.get("name", "") for p in passos]

        passo_checks = next(
            (
                p
                for p in passos
                if "Coletar Validação de Checagens do Pull Request" in p.get("name", "")
            ),
            None,
        )
        self.assertIsNotNone(
            passo_checks,
            f"Passo 'Coletar Validação de Checagens do Pull Request' não encontrado. Passos atuais: {nomes_passos}",
        )
        assert passo_checks is not None
        self.assertIn("[VALIDACAO_PR] Checagens da Pull Request", nomes_passos)
        self.assertIn("[ERRO_INTERNO_CI] Erro Interno ao Validar Checagens da PR", nomes_passos)

        indice_checks = passos.index(passo_checks)
        passo_deps = next((p for p in passos if "Instalar Dependências" in p.get("name", "")), None)
        self.assertIsNotNone(passo_deps, "Passo 'Instalar Dependências' não encontrado.")
        assert passo_deps is not None
        indice_deps = passos.index(passo_deps)

        self.assertLess(
            indice_checks,
            indice_deps,
            "A etapa de validação de checks deve ocorrer antes da instalação de dependências para garantir fail-fast.",
        )

        env_checks = passo_checks.get("env", {})
        self.assertEqual(
            env_checks.get("GH_TOKEN"),
            "${{ steps.app-token.outputs.token }}",
            "O token usado deve ser o app-token com credenciais do bot.",
        )

        script_checks = passo_checks.get("run", "")
        self.assertIn("serving/integrador_pr_lib.py", script_checks)
        self.assertIn("validar-checks", script_checks)

    def test_workflow_pr_integrator_sincroniza_branch_base_e_delega_commit_e_merge(
        self,
    ) -> None:
        """Garante que pr-integrator.yml delega sincronização da base, commit e merge para integrador_pr_lib.py."""
        self.assertTrue(
            self.caminho_workflow.exists(), "O workflow pr-integrator.yml deve existir."
        )

        with open(self.caminho_workflow, encoding="utf-8") as f:
            conteudo_workflow = carregar_yaml(f)

        passos = conteudo_workflow["jobs"]["integrate"]["steps"]
        nomes_passos = [p.get("name", "") for p in passos]

        passo_sync = next(
            (
                p
                for p in passos
                if "Coletar Sincronização da Branch com a Branch Base" in p.get("name", "")
            ),
            None,
        )
        self.assertIsNotNone(
            passo_sync,
            f"Passo 'Coletar Sincronização da Branch com a Branch Base' não encontrado. Passos atuais: {nomes_passos}",
        )
        assert passo_sync is not None
        self.assertIn("[VALIDACAO_PR] Conflito com a Branch Base (Sincronização)", nomes_passos)
        self.assertIn(
            "[ERRO_INTERNO_CI] Erro Interno ao Sincronizar Branch com a Base", nomes_passos
        )

        passo_deploy = next(
            (p for p in passos if "Executar Deploy Generated" in p.get("name", "")), None
        )
        self.assertIsNotNone(passo_deploy)
        assert passo_deploy is not None

        self.assertLess(
            passos.index(passo_sync),
            passos.index(passo_deploy),
            "A sincronização com a branch base deve ocorrer antes da execução do deploy_generated.py.",
        )

        script_sync = passo_sync.get("run", "")
        self.assertIn("serving/integrador_pr_lib.py", script_sync)
        self.assertIn("sincronizar-base", script_sync)

        passo_commit = next((p for p in passos if "Commitar" in p.get("name", "")), None)
        self.assertIsNotNone(passo_commit)
        assert passo_commit is not None
        script_commit = passo_commit.get("run", "")
        self.assertIn("serving/integrador_pr_lib.py", script_commit)
        self.assertIn("commitar-e-enviar", script_commit)

        passo_merge = next((p for p in passos if "Coletar Merge do PR" in p.get("name", "")), None)
        self.assertIsNotNone(passo_merge)
        assert passo_merge is not None
        script_merge = passo_merge.get("run", "")
        self.assertIn("serving/integrador_pr_lib.py", script_merge)
        self.assertIn("realizar-merge", script_merge)
        self.assertIn("[VALIDACAO_PR] Conflito com a Branch Base (Merge)", nomes_passos)
        self.assertIn("[ERRO_INTERNO_CI] Erro Interno ao Realizar Merge da PR", nomes_passos)

    def test_workflow_pr_integrator_filtra_pr_aberta_serializa_concorrencia_e_valida_draft(
        self,
    ) -> None:
        """Garante filtro state=='open', concurrency no job, passo confiável consolidado e sentinela Draft."""
        with open(self.caminho_workflow, encoding="utf-8") as f:
            conteudo_workflow = carregar_yaml(f)

        self.assertNotIn(
            "concurrency",
            conteudo_workflow,
            "concurrency deve ficar no nível do job para não sofrer interferência de comentários comuns.",
        )

        job = conteudo_workflow["jobs"]["integrate"]
        condicao_job = job["if"]
        self.assertIn("github.event.pull_request.state == 'open'", condicao_job)
        self.assertNotIn("github.event.issue.state == 'open'", condicao_job)

        concorrencia = job.get("concurrency")
        self.assertIsInstance(concorrencia, dict)
        assert isinstance(concorrencia, dict)
        self.assertIn(
            "github.event.pull_request.number || github.event.issue.number",
            concorrencia.get("group", ""),
        )
        self.assertIs(concorrencia.get("cancel-in-progress"), False)

        passos = job["steps"]
        nomes_passos = [p.get("name", "") for p in passos]
        self.assertNotIn("Obter Informações do PR", nomes_passos)
        self.assertIn("[VALIDACAO_PR] Pull Request em Rascunho (Draft)", nomes_passos)
        self.assertIn("[ERRO_INTERNO_CI] Erro Interno ao Validar Gatilho da PR", nomes_passos)

        passo_gatilho = next((p for p in passos if p.get("id") == "gatilho"), None)
        self.assertIsNotNone(passo_gatilho)
        assert passo_gatilho is not None
        script_gatilho = passo_gatilho.get("run", "")
        self.assertIn(
            ".integrador-confiavel/serving/integrador_pr_lib.py validar-gatilho", script_gatilho
        )
        self.assertIn("--pr", script_gatilho)
        self.assertIn("rm -rf .integrador-confiavel", script_gatilho)

        passo_checkout = next(
            (p for p in passos if p.get("name") == "Checkout do Repositório"), None
        )
        self.assertIsNotNone(passo_checkout)
        assert passo_checkout is not None
        self.assertLess(passos.index(passo_gatilho), passos.index(passo_checkout))
        self.assertEqual(
            passo_checkout.get("with", {}).get("ref"),
            "${{ steps.gatilho.outputs.branch }}",
        )

    def test_workflow_pr_integrator_calcula_arquivos_alterados_localmente_sem_tj_actions(
        self,
    ) -> None:
        """Garante cálculo local de pastas alteradas em database/ sem dependência de tj-actions."""
        texto_bruto = self.caminho_workflow.read_text(encoding="utf-8")
        self.assertNotIn("tj-actions", texto_bruto)

        with open(self.caminho_workflow, encoding="utf-8") as f:
            conteudo_workflow = carregar_yaml(f)

        passos = conteudo_workflow["jobs"]["integrate"]["steps"]
        passo_diff = next((p for p in passos if p.get("id") == "changed-files"), None)
        self.assertIsNotNone(passo_diff)
        assert passo_diff is not None
        self.assertNotIn("uses", passo_diff)
        script_diff = passo_diff.get("run", "")
        self.assertIn("serving/integrador_pr_lib.py", script_diff)
        self.assertIn("arquivos-alterados", script_diff)
        self.assertIn("--base-branch", script_diff)
        self.assertIn("--diretorio-repo", script_diff)
        self.assertIn("--github-output", script_diff)

    def test_workflow_pr_integrator_detecta_e_compila_picos_parceiros_alterados(self) -> None:
        """Garante que PRs alterando `parceiros/**` compilam `--apenas-parceiros` e passam flag ao merge."""
        with open(self.caminho_workflow, encoding="utf-8") as f:
            conteudo_workflow = carregar_yaml(f)

        passos = conteudo_workflow["jobs"]["integrate"]["steps"]
        passo_parceiros_diff = next((p for p in passos if p.get("id") == "changed-parceiros"), None)
        self.assertIsNotNone(passo_parceiros_diff)
        assert passo_parceiros_diff is not None
        self.assertIn("--prefixo parceiros", passo_parceiros_diff.get("run", ""))
        self.assertIn("--profundidade-max 1", passo_parceiros_diff.get("run", ""))

        passo_comp_parc = next(
            (p for p in passos if p.get("name") == "Executar Compilação de Picos Parceiros"), None
        )
        self.assertIsNotNone(passo_comp_parc)
        assert passo_comp_parc is not None
        self.assertIn(
            "steps.changed-parceiros.outputs.any_changed == 'true'",
            passo_comp_parc.get("if", ""),
        )
        self.assertIn(
            "scripts/deploy_generated.py --apenas-parceiros", passo_comp_parc.get("run", "")
        )

        passo_merge = next((p for p in passos if p.get("id") == "merge_pr"), None)
        self.assertIsNotNone(passo_merge)
        assert passo_merge is not None
        self.assertIn("--parceiros-alterados", passo_merge.get("run", ""))

        passo_conflito_cruzado = next(
            (p for p in passos if "Conflitos Cruzados" in p.get("name", "")), None
        )
        self.assertIsNotNone(passo_conflito_cruzado)
        assert passo_conflito_cruzado is not None
        self.assertIn(
            "scripts.validador_picos_parceiros_lib validar", passo_conflito_cruzado.get("run", "")
        )
        self.assertIn("--no-verificar-srtm", passo_conflito_cruzado.get("run", ""))


if __name__ == "__main__":
    unittest.main()
