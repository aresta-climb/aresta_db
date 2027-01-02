# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes comportamentais e de integração para `serving/integrador_pr_lib.py`,
utilizando repositórios Git reais em `tmp_path` e `ClienteGhIntegradorFake`.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from serving.cliente_gh_integrador_fake import ClienteGhIntegradorFake
from serving.integrador_pr_lib import (
    CODIGO_SAIDA_RECUSA_VALIDACAO,
    CheckPullRequest,
    ClienteGhIntegrador,
    ErroClienteGhIntegrador,
    EstadoMergePullRequest,
    InfoPullRequest,
    aguardar_check_dco,
    aguardar_e_validar_checks_pr,
    comando_aprovacao_em_linha_propria,
    commitar_e_enviar_alteracoes,
    configurar_identidade_git_bot,
    executar_cli,
    executar_deploy_generated_padrao,
    executar_subprocesso_padrao,
    obter_pastas_alteradas_pr,
    realizar_merge_com_ressincronizacao,
    sincronizar_branch_com_base,
    validar_gatilho_integracao,
)


def _criar_par_repositorios_git(tmp_path: Path) -> tuple[Path, Path]:
    """Cria um repositório bare (`origin`) e um clone de trabalho com branch `main` inicializada."""
    dir_origin = tmp_path / "origin.git"
    dir_clone = tmp_path / "trabalho"
    subprocess.run(["git", "init", "--bare", str(dir_origin)], check=True, capture_output=True)
    subprocess.run(
        ["git", "clone", str(dir_origin), str(dir_clone)], check=True, capture_output=True
    )
    subprocess.run(
        ["git", "config", "user.name", "Teste Inicial"],
        cwd=dir_clone,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.email", "teste@aresta.climb"],
        cwd=dir_clone,
        check=True,
    )
    subprocess.run(
        ["git", "checkout", "-b", "main"], cwd=dir_clone, check=True, capture_output=True
    )
    (dir_clone / "database" / "croqui_a").mkdir(parents=True)
    (dir_clone / "generated").mkdir(parents=True)
    (dir_clone / "generated" / "indice.yaml").write_text("versao: 1\n", encoding="utf-8")
    # Arquivo sem quebra de linha final no ancestral para exercitar merge de EOF
    (dir_clone / "database" / "croqui_a" / "setor.md").write_bytes(
        b"| - | Virose operaria | VIIIa |\n| - | Covidinho | VIIb |\n| - | Covide hepatica | VIIa (4+2) |"
    )
    subprocess.run(["git", "add", "."], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "chore: estado inicial"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "push", "-u", "origin", "main"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    return dir_origin, dir_clone


def test_cliente_gh_integrador_real_interpreta_respostas_e_trata_falhas() -> None:
    """Garante que `ClienteGhIntegrador` traduz saídas do `gh` CLI e trata códigos de erro."""
    comandos_recebidos: list[list[str]] = []

    def executor_sucesso(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        comandos_recebidos.append(cmd)
        if cmd[:3] == ["gh", "pr", "view"] and "headRefName,baseRefName,state,isDraft" in cmd:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=json.dumps(
                    {
                        "headRefName": "ai-fix/issue-76",
                        "baseRefName": "main",
                        "state": "OPEN",
                        "isDraft": False,
                    }
                ),
                stderr="",
            )
        if cmd[:3] == ["gh", "pr", "checks"]:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=json.dumps([{"name": "validate", "bucket": "pass", "state": "SUCCESS"}]),
                stderr="",
            )
        if cmd[:2] == ["gh", "api"]:
            return subprocess.CompletedProcess(cmd, 0, stdout="123456\n", stderr="")
        if cmd[:3] == ["gh", "pr", "view"] and "state,mergeable,mergeStateStatus" in cmd:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=json.dumps(
                    {"state": "OPEN", "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN"}
                ),
                stderr="",
            )
        return subprocess.CompletedProcess(cmd, 0, stdout="Merged", stderr="")

    cliente = ClienteGhIntegrador(
        repositorio="aresta-climb/aresta_db",
        executor_comando=executor_sucesso,
    )
    info = cliente.obter_info_pr(78)
    assert info == InfoPullRequest(
        numero=78,
        branch_head="ai-fix/issue-76",
        branch_base="main",
        estado="OPEN",
        rascunho=False,
    )

    checks = cliente.listar_checks_pr(78)
    assert checks == [CheckPullRequest(nome="validate", bucket="pass", state="SUCCESS")]
    assert cliente.obter_id_usuario_bot("aresta-bot[bot]") == "123456"
    assert cliente.obter_estado_merge_pr(78) == EstadoMergePullRequest(
        mergeable="MERGEABLE",
        merge_state_status="CLEAN",
        estado="OPEN",
    )
    assert cliente.realizar_merge_pr(78) is True
    cliente.comentar_pr(78, "Aviso teste")
    assert any(
        cmd
        == [
            "gh",
            "pr",
            "comment",
            "78",
            "--repo",
            "aresta-climb/aresta_db",
            "--body",
            "Aviso teste",
        ]
        for cmd in comandos_recebidos
    )

    def executor_falha(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="erro gh")

    cliente_falho = ClienteGhIntegrador(
        repositorio="aresta-climb/aresta_db",
        executor_comando=executor_falha,
    )
    with pytest.raises(ErroClienteGhIntegrador, match="erro gh"):
        cliente_falho.obter_info_pr(78)
    with pytest.raises(ErroClienteGhIntegrador, match="erro gh"):
        cliente_falho.comentar_pr(78, "Aviso teste")
    assert cliente_falho.listar_checks_pr(78) == []
    assert cliente_falho.obter_id_usuario_bot("aresta-bot[bot]") == ""
    assert cliente_falho.obter_estado_merge_pr(78) == EstadoMergePullRequest(
        mergeable="UNKNOWN",
        merge_state_status="UNKNOWN",
        estado="UNKNOWN",
    )
    assert cliente_falho.realizar_merge_pr(78) is False


def test_realizar_merge_encerra_idempotente_quando_merged_e_recusa_quando_closed(
    tmp_path: Path,
) -> None:
    """Garante retorno 0 quando PR já foi MERGED e código 10 quando PR foi CLOSED antes do merge."""
    _, dir_clone = _criar_par_repositorios_git(tmp_path)
    fake = ClienteGhIntegradorFake()

    fake.registrar_sequencia_estados_merge(
        156,
        [
            EstadoMergePullRequest(
                mergeable="UNKNOWN", merge_state_status="UNKNOWN", estado="MERGED"
            )
        ],
    )
    assert (
        realizar_merge_com_ressincronizacao(
            156,
            "main",
            fake,
            dir_clone,
            max_tentativas=2,
            funcao_espera=lambda _: None,
        )
        == 0
    )
    assert fake.merges_solicitados == []

    fake.registrar_sequencia_estados_merge(
        153,
        [
            EstadoMergePullRequest(
                mergeable="UNKNOWN", merge_state_status="UNKNOWN", estado="CLOSED"
            )
        ],
    )
    assert (
        realizar_merge_com_ressincronizacao(
            153,
            "main",
            fake,
            dir_clone,
            max_tentativas=2,
            funcao_espera=lambda _: None,
        )
        == CODIGO_SAIDA_RECUSA_VALIDACAO
    )
    assert fake.merges_solicitados == []


def test_aguardar_e_validar_checks_pr_ignora_proprio_integrate_e_aprova_apos_pending(
    tmp_path: Path,
) -> None:
    """Garante que o check 'integrate' é ignorado e o polling aguarda outros checks pendentes."""
    fake = ClienteGhIntegradorFake()
    fake.registrar_sequencia_checks(
        78,
        [
            # Tentativa 1: apenas o próprio 'integrate' está presente -> total filtrado = 0
            [CheckPullRequest(nome="integrate", bucket="pending", state="IN_PROGRESS")],
            # Tentativa 2: 'validate' pendente e 'integrate' falho de execução anterior
            [
                CheckPullRequest(nome="integrate", bucket="fail", state="FAILURE"),
                CheckPullRequest(nome="validate", bucket="pending", state="IN_PROGRESS"),
            ],
            # Tentativa 3: 'validate' e 'DCO' aprovados, 'integrate' pendente
            [
                CheckPullRequest(nome="integrate", bucket="pending", state="IN_PROGRESS"),
                CheckPullRequest(nome="validate", bucket="pass", state="SUCCESS"),
                CheckPullRequest(nome="DCO", bucket="pass", state="SUCCESS"),
            ],
        ],
    )
    esperas: list[float] = []
    arq_output = tmp_path / "output.txt"

    codigo = aguardar_e_validar_checks_pr(
        78,
        fake,
        max_tentativas=5,
        intervalo_segundos=10.0,
        funcao_espera=esperas.append,
        caminho_github_output=arq_output,
    )
    assert codigo == 0
    assert esperas == [10.0, 10.0]
    assert "codigo_saida=0\n" in arq_output.read_text(encoding="utf-8")


def test_aguardar_e_validar_checks_pr_fail_fast_timeout_e_pr_invalido(tmp_path: Path) -> None:
    """Garante retorno 2 para PR inválido e retorno 10 para falha de check ou timeout."""
    fake = ClienteGhIntegradorFake()
    arq_invalido = tmp_path / "out_invalido.txt"
    assert (
        aguardar_e_validar_checks_pr(
            0,
            fake,
            funcao_espera=lambda _: None,
            caminho_github_output=arq_invalido,
        )
        == 2
    )
    assert "codigo_saida=2\n" in arq_invalido.read_text(encoding="utf-8")

    # Fail-fast quando 'validate' falha
    fake.registrar_sequencia_checks(
        79,
        [[CheckPullRequest(nome="validate", bucket="fail", state="FAILURE")]],
    )
    arq_falha = tmp_path / "out_falha.txt"
    assert (
        aguardar_e_validar_checks_pr(
            79,
            fake,
            funcao_espera=lambda _: None,
            caminho_github_output=arq_falha,
        )
        == CODIGO_SAIDA_RECUSA_VALIDACAO
    )
    assert f"codigo_saida={CODIGO_SAIDA_RECUSA_VALIDACAO}\n" in arq_falha.read_text(
        encoding="utf-8"
    )

    # Timeout quando continua pending até esgotar max_tentativas
    fake.registrar_sequencia_checks(
        80,
        [[CheckPullRequest(nome="validate", bucket="pending", state="IN_PROGRESS")]],
    )
    arq_timeout = tmp_path / "out_timeout.txt"
    assert (
        aguardar_e_validar_checks_pr(
            80,
            fake,
            max_tentativas=2,
            funcao_espera=lambda _: None,
            caminho_github_output=arq_timeout,
        )
        == CODIGO_SAIDA_RECUSA_VALIDACAO
    )
    assert f"codigo_saida={CODIGO_SAIDA_RECUSA_VALIDACAO}\n" in arq_timeout.read_text(
        encoding="utf-8"
    )


def test_configurar_identidade_git_bot_com_e_sem_id(tmp_path: Path) -> None:
    """Garante configuração de user.name e user.email no Git com e sem ID numérico do bot."""
    _, dir_clone = _criar_par_repositorios_git(tmp_path)
    fake = ClienteGhIntegradorFake()
    fake.registrar_id_bot("aresta-bot[bot]", "554433")

    nome, email = configurar_identidade_git_bot("aresta-bot", fake, dir_clone)
    assert nome == "aresta-bot[bot]"
    assert email == "554433+aresta-bot[bot]@users.noreply.github.com"

    email_git = subprocess.check_output(
        ["git", "config", "user.email"], cwd=dir_clone, text=True
    ).strip()
    assert email_git == "554433+aresta-bot[bot]@users.noreply.github.com"

    fake_sem_id = ClienteGhIntegradorFake()
    _, email_sem_id = configurar_identidade_git_bot("outro-bot", fake_sem_id, dir_clone)
    assert email_sem_id == "outro-bot[bot]@users.noreply.github.com"


def test_sincronizar_branch_com_base_resolve_generated_e_eof_newline(tmp_path: Path) -> None:
    """Garante que o merge prévio resolve conflitos em `generated/` e conflitos de EOF newline em `database/`."""
    dir_origin, dir_clone = _criar_par_repositorios_git(tmp_path)

    # Cria branch do PR #80 a partir do commit inicial da main
    subprocess.run(
        ["git", "checkout", "-b", "ai-fix/issue-75"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    (dir_clone / "generated" / "indice.yaml").write_text("versao: pr80\n", encoding="utf-8")
    (dir_clone / "database" / "croqui_a" / "setor.md").write_text(
        "| - | Virose operaria | VIIIa |\n| - | Covidinho | VIIb |\n| - | Covide hepatica | VIIa (7+2) |\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "feat: atualiza Covide hepatica para 7+2"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )

    # Enquanto isso, a main avança com as mudanças do PR #78 (alterando Virose operaria + EOF newline + generated/)
    subprocess.run(["git", "checkout", "main"], cwd=dir_clone, check=True, capture_output=True)
    (dir_clone / "generated" / "indice.yaml").write_text("versao: main_pr78\n", encoding="utf-8")
    (dir_clone / "database" / "croqui_a" / "setor.md").write_text(
        "| - | Virose operaria | VIIIc |\n| - | Covidinho | VIIb |\n| - | Covide hepatica | VIIa (4+2) |\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "feat: atualiza Virose operaria para 8c"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "push", "origin", "main"], cwd=dir_clone, check=True, capture_output=True
    )

    # Volta para a branch do PR #80 e sincroniza com origin/main
    subprocess.run(
        ["git", "checkout", "ai-fix/issue-75"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    codigo = sincronizar_branch_com_base("main", dir_clone)
    assert codigo == 0

    # Verifica que generated/indice.yaml assumiu a base (main_pr78) e setor.md combinou ambas as edições!
    assert (dir_clone / "generated" / "indice.yaml").read_text(
        encoding="utf-8"
    ) == "versao: main_pr78\n"
    conteudo_md = (dir_clone / "database" / "croqui_a" / "setor.md").read_text(encoding="utf-8")
    assert "| - | Virose operaria | VIIIc |" in conteudo_md
    assert "| - | Covide hepatica | VIIa (7+2) |" in conteudo_md


def test_sincronizar_branch_com_base_retorna_erro_em_conflito_real(tmp_path: Path) -> None:
    """Garante retorno 1 quando há conflito real na mesma linha de um arquivo em `database/`."""
    _, dir_clone = _criar_par_repositorios_git(tmp_path)

    subprocess.run(
        ["git", "checkout", "-b", "branch-conflito"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    (dir_clone / "database" / "croqui_a" / "setor.md").write_text(
        "linha 1: edicao da branch\n", encoding="utf-8"
    )
    subprocess.run(["git", "add", "."], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "feat: edicao branch"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )

    subprocess.run(["git", "checkout", "main"], cwd=dir_clone, check=True, capture_output=True)
    (dir_clone / "database" / "croqui_a" / "setor.md").write_text(
        "linha 1: edicao conflitante na main\n", encoding="utf-8"
    )
    subprocess.run(["git", "add", "."], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "feat: edicao main"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "push", "origin", "main"], cwd=dir_clone, check=True, capture_output=True
    )

    subprocess.run(
        ["git", "checkout", "branch-conflito"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    assert sincronizar_branch_com_base("main", dir_clone) == CODIGO_SAIDA_RECUSA_VALIDACAO


def test_sincronizar_branch_com_base_atualiza_submodulos_apos_merge(tmp_path: Path) -> None:
    """
    Dado um PR de croqui aberto antes de um avanço do submódulo `aresta_api` na `main`,
    quando `sincronizar_branch_com_base` mescla `origin/main`,
    então atualiza a árvore de trabalho do submódulo no disco (`git submodule update --init --recursive`)
    para que os bindings gerados reflitam o ponteiro da `main`.
    """
    env_git = {**os.environ, "GIT_ALLOW_PROTOCOL": "file"}
    dir_sub_bare = tmp_path / "aresta_api_origin.git"
    subprocess.run(
        ["git", "init", "--bare", "-b", "main", str(dir_sub_bare)],
        check=True,
        capture_output=True,
    )
    dir_sub_work = tmp_path / "aresta_api_work"
    subprocess.run(
        ["git", "clone", str(dir_sub_bare), str(dir_sub_work)],
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "config", "user.name", "Sub Bot"], cwd=dir_sub_work, check=True)
    subprocess.run(["git", "config", "user.email", "sub@aresta.com"], cwd=dir_sub_work, check=True)
    (dir_sub_work / "versao_proto.py").write_text("VERSAO = 'v_antiga'\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=dir_sub_work, check=True)
    subprocess.run(
        ["git", "commit", "-m", "chore: proto v_antiga"],
        cwd=dir_sub_work,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "push", "-u", "origin", "main"],
        cwd=dir_sub_work,
        check=True,
        capture_output=True,
    )

    _, dir_clone = _criar_par_repositorios_git(tmp_path)
    subprocess.run(
        [
            "git",
            "-c",
            "protocol.file.allow=always",
            "submodule",
            "add",
            str(dir_sub_bare),
            "aresta_api",
        ],
        cwd=dir_clone,
        env=env_git,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "commit", "-s", "-m", "chore: add submodule"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "push", "origin", "main"], cwd=dir_clone, check=True, capture_output=True
    )

    # Branch do PR criada com o submódulo na versão antiga
    subprocess.run(
        ["git", "checkout", "-b", "pr-croqui-antigo"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    (dir_clone / "database" / "croqui_novo" / "croqui.yaml").parent.mkdir(
        parents=True, exist_ok=True
    )
    (dir_clone / "database" / "croqui_novo" / "croqui.yaml").write_text(
        "id: croqui_novo\n", encoding="utf-8"
    )
    subprocess.run(["git", "add", "."], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "feat: novo croqui"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )

    # Enquanto isso, aresta_api avança e a main de aresta_db atualiza o ponteiro do submódulo
    (dir_sub_work / "versao_proto.py").write_text("VERSAO = 'v_unificada'\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=dir_sub_work, check=True)
    subprocess.run(
        ["git", "commit", "-m", "feat: proto unificado"],
        cwd=dir_sub_work,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "push", "origin", "main"], cwd=dir_sub_work, check=True, capture_output=True
    )

    subprocess.run(["git", "checkout", "main"], cwd=dir_clone, check=True, capture_output=True)
    subprocess.run(
        ["git", "-C", "aresta_api", "pull", "origin", "main"],
        cwd=dir_clone,
        env=env_git,
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "add", "aresta_api"], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "chore: bump aresta_api"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "push", "origin", "main"], cwd=dir_clone, check=True, capture_output=True
    )

    # Checkout de volta na branch do PR (com submódulo antigo no disco)
    subprocess.run(
        ["git", "checkout", "pr-croqui-antigo"], cwd=dir_clone, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "-c", "protocol.file.allow=always", "submodule", "update", "--init", "--recursive"],
        cwd=dir_clone,
        env=env_git,
        check=True,
        capture_output=True,
    )
    assert "v_antiga" in (dir_clone / "aresta_api" / "versao_proto.py").read_text(encoding="utf-8")

    # Ao sincronizar com origin/main, o submódulo em disco DEVE avançar para v_unificada
    antigo_allow = os.environ.get("GIT_ALLOW_PROTOCOL")
    os.environ["GIT_ALLOW_PROTOCOL"] = "file"
    try:
        assert sincronizar_branch_com_base("main", dir_clone) == 0
    finally:
        if antigo_allow is None:
            os.environ.pop("GIT_ALLOW_PROTOCOL", None)
        else:
            os.environ["GIT_ALLOW_PROTOCOL"] = antigo_allow

    assert "v_unificada" in (dir_clone / "aresta_api" / "versao_proto.py").read_text(
        encoding="utf-8"
    )


def test_commitar_e_enviar_alteracoes_com_e_sem_mudancas(tmp_path: Path) -> None:
    """Garante que `commitar_e_enviar_alteracoes` faz commit assinado e push apenas quando há diffs."""
    _, dir_clone = _criar_par_repositorios_git(tmp_path)

    # Sem alterações -> retorna False
    assert commitar_e_enviar_alteracoes(dir_clone) is False

    # Com alterações em generated/ -> faz commit -s e push para origin
    (dir_clone / "generated" / "indice.yaml").write_text("versao: 2\n", encoding="utf-8")
    assert commitar_e_enviar_alteracoes(dir_clone) is True

    mensagem_ultimo_commit = subprocess.check_output(
        ["git", "log", "-1", "--format=%B"], cwd=dir_clone, text=True
    )
    assert "Signed-off-by:" in mensagem_ultimo_commit


def test_aguardar_check_dco_sucesso_falha_e_timeout() -> None:
    """Garante que `aguardar_check_dco` valida aprovação, falha explícita e esgotamento de tempo."""
    fake = ClienteGhIntegradorFake()
    fake.registrar_sequencia_checks(
        78,
        [
            [CheckPullRequest(nome="validate", bucket="pass", state="SUCCESS")],
            [CheckPullRequest(nome="DCO", bucket="pending", state="PENDING")],
            [CheckPullRequest(nome="DCO", bucket="pass", state="SUCCESS")],
        ],
    )
    assert aguardar_check_dco(78, fake, max_tentativas=4, funcao_espera=lambda _: None) == 0

    # Falha explícita do DCO
    fake.registrar_sequencia_checks(
        79,
        [[CheckPullRequest(nome="DCO", bucket="fail", state="ACTION_REQUIRED")]],
    )
    assert (
        aguardar_check_dco(79, fake, max_tentativas=3, funcao_espera=lambda _: None)
        == CODIGO_SAIDA_RECUSA_VALIDACAO
    )

    # Timeout aguardando DCO
    fake.registrar_sequencia_checks(
        80,
        [[CheckPullRequest(nome="DCO", bucket="pending", state="PENDING")]],
    )
    assert (
        aguardar_check_dco(80, fake, max_tentativas=2, funcao_espera=lambda _: None)
        == CODIGO_SAIDA_RECUSA_VALIDACAO
    )


def test_realizar_merge_com_ressincronizacao_quando_base_avanca(tmp_path: Path) -> None:
    """Garante que `realizar_merge_com_ressincronizacao` recompila e envia quando detecta CONFLICTING."""
    _, dir_clone = _criar_par_repositorios_git(tmp_path)
    fake = ClienteGhIntegradorFake()
    fake.registrar_sequencia_estados_merge(
        78,
        [
            EstadoMergePullRequest(mergeable="CONFLICTING", merge_state_status="DIRTY"),
            EstadoMergePullRequest(mergeable="MERGEABLE", merge_state_status="CLEAN"),
        ],
    )
    fake.registrar_sequencia_resultados_merge(78, [True])

    compilacoes: list[list[str]] = []

    def compilador_falso(pastas: list[str], repo: Path) -> None:
        compilacoes.append(pastas)
        (repo / "generated" / "indice.yaml").write_text("versao: recompilado\n", encoding="utf-8")

    codigo = realizar_merge_com_ressincronizacao(
        78,
        "main",
        fake,
        dir_clone,
        pastas_alteradas=["database/croqui_a"],
        compilador_deploy=compilador_falso,
        max_tentativas=3,
        funcao_espera=lambda _: None,
    )
    assert codigo == 0
    assert compilacoes == [["database/croqui_a"]]
    assert fake.merges_solicitados == [78]

    # Ressincronização sem pastas_alteradas em database/
    fake.registrar_sequencia_estados_merge(
        78,
        [
            EstadoMergePullRequest(mergeable="CONFLICTING", merge_state_status="DIRTY"),
            EstadoMergePullRequest(mergeable="MERGEABLE", merge_state_status="CLEAN"),
        ],
    )
    assert (
        realizar_merge_com_ressincronizacao(
            78,
            "main",
            fake,
            dir_clone,
            pastas_alteradas=None,
            max_tentativas=2,
            funcao_espera=lambda _: None,
        )
        == 0
    )


def test_realizar_merge_com_ressincronizacao_falha_em_conflito_real_ou_esgotamento(
    tmp_path: Path,
) -> None:
    """Garante retorno 1 se o merge falhar em todas as tentativas ou encontrar conflito real."""
    _, dir_clone = _criar_par_repositorios_git(tmp_path)
    fake = ClienteGhIntegradorFake()
    fake.registrar_sequencia_estados_merge(
        78,
        [EstadoMergePullRequest(mergeable="MERGEABLE", merge_state_status="BLOCKED")],
    )
    fake.registrar_sequencia_resultados_merge(78, [False])

    assert (
        realizar_merge_com_ressincronizacao(
            78,
            "main",
            fake,
            dir_clone,
            max_tentativas=2,
            funcao_espera=lambda _: None,
        )
        == 1
    )

    # Cria conflito real entre branch atual e origin/main e simula estado CONFLICTING
    subprocess.run(
        ["git", "checkout", "-b", "branch-conflito-merge"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    (dir_clone / "database" / "croqui_a" / "setor.md").write_text("conflito A\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "feat: A"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "checkout", "main"], cwd=dir_clone, check=True, capture_output=True)
    (dir_clone / "database" / "croqui_a" / "setor.md").write_text("conflito B\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "feat: B"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "push", "origin", "main"], cwd=dir_clone, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "checkout", "branch-conflito-merge"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )

    fake.registrar_sequencia_estados_merge(
        79,
        [EstadoMergePullRequest(mergeable="CONFLICTING", merge_state_status="DIRTY")],
    )
    assert (
        realizar_merge_com_ressincronizacao(
            79,
            "main",
            fake,
            dir_clone,
            max_tentativas=2,
            funcao_espera=lambda _: None,
        )
        == CODIGO_SAIDA_RECUSA_VALIDACAO
    )

    # Esgota tentativas permanecendo CONFLICTING mesmo com sync limpo -> código 10
    subprocess.run(["git", "merge", "--abort"], cwd=dir_clone, check=False, capture_output=True)
    subprocess.run(["git", "checkout", "main"], cwd=dir_clone, check=True, capture_output=True)
    fake.registrar_sequencia_estados_merge(
        81,
        [EstadoMergePullRequest(mergeable="CONFLICTING", merge_state_status="DIRTY")],
    )
    fake.registrar_sequencia_resultados_merge(81, [False])
    assert (
        realizar_merge_com_ressincronizacao(
            81,
            "main",
            fake,
            dir_clone,
            max_tentativas=1,
            funcao_espera=lambda _: None,
        )
        == CODIGO_SAIDA_RECUSA_VALIDACAO
    )


def test_sincronizar_branch_com_base_conflito_aa_ud_retorna_10_e_generated_removido_resolve(
    tmp_path: Path,
) -> None:
    """Conflito AA/UD em arquivo normal retorna código 10 (não crash 1) e deleção sob generated/ resolve via base."""
    _, dir_clone = _criar_par_repositorios_git(tmp_path)

    # Cria um arquivo generated/antigo.txt e outro arquivo normal base_ud.txt na base comum e push para origin/main
    (dir_clone / "generated").mkdir(exist_ok=True)
    (dir_clone / "generated" / "antigo.txt").write_text("v1\n", encoding="utf-8")
    (dir_clone / "base_ud.txt").write_text("v1 ud\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "base com generated e ud"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "push", "origin", "main"], cwd=dir_clone, check=True, capture_output=True
    )

    # Branch PR: modifica generated/antigo.txt, modifica base_ud.txt (UD: tem :1: e :2:, falta :3:) e adiciona novo_aa.txt (AA: falta :1:)
    subprocess.run(
        ["git", "checkout", "-b", "pr-aa-ud"], cwd=dir_clone, check=True, capture_output=True
    )
    (dir_clone / "generated" / "antigo.txt").write_text("v2 pr\n", encoding="utf-8")
    (dir_clone / "base_ud.txt").write_text("v2 pr ud\n", encoding="utf-8")
    (dir_clone / "novo_aa.txt").write_text("conteudo pr\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "edicao na PR"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )

    # Main: remove generated/antigo.txt e base_ud.txt, e adiciona novo_aa.txt
    subprocess.run(["git", "checkout", "main"], cwd=dir_clone, check=True, capture_output=True)
    (dir_clone / "generated" / "antigo.txt").unlink()
    (dir_clone / "base_ud.txt").unlink()
    (dir_clone / "novo_aa.txt").write_text("conteudo main\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "remove generated e cria novo_aa na main"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "push", "origin", "main"], cwd=dir_clone, check=True, capture_output=True
    )

    # Volta para branch da PR -> sincronizar_branch_com_base deve resolver generated/ via rm e retornar 10 para AA
    subprocess.run(["git", "checkout", "pr-aa-ud"], cwd=dir_clone, check=True, capture_output=True)
    rc = sincronizar_branch_com_base("main", dir_clone)
    assert rc == CODIGO_SAIDA_RECUSA_VALIDACAO
    assert not (dir_clone / "generated" / "antigo.txt").exists()


def test_executar_cli_todos_subcomandos(tmp_path: Path) -> None:
    """Exercita todos os subcomandos públicos de `executar_cli` de ponta a ponta."""
    _, dir_clone = _criar_par_repositorios_git(tmp_path)
    fake = ClienteGhIntegradorFake()
    fake.registrar_info_pr(
        InfoPullRequest(numero=78, branch_head="ai-fix/issue-76", branch_base="main")
    )
    fake.registrar_sequencia_checks(
        78,
        [
            [
                CheckPullRequest(nome="validate", bucket="pass", state="SUCCESS"),
                CheckPullRequest(nome="DCO", bucket="pass", state="SUCCESS"),
            ]
        ],
    )
    fake.registrar_id_bot("aresta-bot[bot]", "112233")

    arq_out = tmp_path / "gh_out.txt"
    fake.registrar_permissao("RenatoUtsch", "admin")
    assert (
        executar_cli(
            [
                "validar-gatilho",
                "--evento",
                "issue_comment",
                "--autor",
                "RenatoUtsch",
                "--corpo",
                "/approve",
                "--pr",
                "78",
                "--repo",
                "aresta-climb/aresta_db",
                "--github-output",
                str(arq_out),
            ],
            cliente_gh=fake,
            diretorio_repo=dir_clone,
            funcao_espera=lambda _: None,
        )
        == 0
    )
    conteudo_gatilho = arq_out.read_text(encoding="utf-8")
    assert "autorizado=true\n" in conteudo_gatilho
    assert "branch=ai-fix/issue-76\n" in conteudo_gatilho
    assert "base_branch=main\n" in conteudo_gatilho
    assert "pr_number=78\n" in conteudo_gatilho

    assert (
        executar_cli(
            [
                "validar-checks",
                "--pr",
                "78",
                "--repo",
                "aresta-climb/aresta_db",
                "--github-output",
                str(arq_out),
            ],
            cliente_gh=fake,
            diretorio_repo=dir_clone,
            funcao_espera=lambda _: None,
        )
        == 0
    )

    assert (
        executar_cli(
            [
                "sincronizar-base",
                "--base-branch",
                "main",
                "--app-slug",
                "aresta-bot",
                "--repo",
                "aresta-climb/aresta_db",
            ],
            cliente_gh=fake,
            diretorio_repo=dir_clone,
            funcao_espera=lambda _: None,
        )
        == 0
    )

    (dir_clone / "generated" / "indice.yaml").write_text("versao: 3\n", encoding="utf-8")
    assert (
        executar_cli(
            [
                "commitar-e-enviar",
                "--app-slug",
                "aresta-bot",
                "--repo",
                "aresta-climb/aresta_db",
            ],
            cliente_gh=fake,
            diretorio_repo=dir_clone,
            funcao_espera=lambda _: None,
        )
        == 0
    )

    assert (
        executar_cli(
            [
                "verificar-dco",
                "--pr",
                "78",
                "--repo",
                "aresta-climb/aresta_db",
            ],
            cliente_gh=fake,
            diretorio_repo=dir_clone,
            funcao_espera=lambda _: None,
        )
        == 0
    )

    assert (
        executar_cli(
            [
                "realizar-merge",
                "--pr",
                "78",
                "--repo",
                "aresta-climb/aresta_db",
                "--base-branch",
                "main",
                "--pastas",
                "database/croqui_a",
            ],
            cliente_gh=fake,
            diretorio_repo=dir_clone,
            funcao_espera=lambda _: None,
            compilador_deploy=lambda _p, _r: None,
        )
        == 0
    )


def test_executar_cli_reconfigura_stdout_cp1252_para_utf8(tmp_path: Path) -> None:
    """Garante que `executar_cli` reconfigura streams cp1252 para UTF-8 evitando UnicodeEncodeError."""
    import io

    stream_cp1252 = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")

    fake = ClienteGhIntegradorFake()
    fake.registrar_sequencia_checks(
        78,
        [[CheckPullRequest(nome="validate", bucket="pass", state="SUCCESS")]],
    )
    arq_out = tmp_path / "gh_out.txt"
    codigo = executar_cli(
        [
            "validar-checks",
            "--pr",
            "78",
            "--repo",
            "aresta-climb/aresta_db",
            "--github-output",
            str(arq_out),
        ],
        cliente_gh=fake,
        diretorio_repo=tmp_path,
        funcao_espera=lambda _: None,
        streams_saida=(stream_cp1252,),
    )
    assert codigo == 0
    assert stream_cp1252.encoding.lower() == "utf-8"


def test_comando_aprovacao_em_linha_propria_aceita_approve_e_aprovar() -> None:
    """Garante que apenas `/approve` ou `/aprovar` em linha própria disparam o integrador."""
    assert comando_aprovacao_em_linha_propria("/approve") is True
    assert comando_aprovacao_em_linha_propria("/aprovar") is True
    assert comando_aprovacao_em_linha_propria("Tudo certo!\n  /Aprovar  \n") is True
    assert comando_aprovacao_em_linha_propria("Não rode /approve ainda") is False
    assert comando_aprovacao_em_linha_propria("Podemos /aprovar amanhã") is False
    assert comando_aprovacao_em_linha_propria("") is False


def test_validar_gatilho_integracao_valida_permissao_estado_pr_e_rascunho(tmp_path: Path) -> None:
    """Valida permissão real, comando em linha própria, estado OPEN/CLOSED/MERGED e rascunho Draft."""
    fake = ClienteGhIntegradorFake()
    fake.registrar_permissao("RenatoUtsch", "admin")
    fake.registrar_permissao("eduardoutsch", "write")
    fake.registrar_permissao("leitor", "read")
    fake.registrar_info_pr(
        InfoPullRequest(
            numero=154, branch_head="feat/piloto", branch_base="main", estado="OPEN", rascunho=False
        )
    )
    fake.registrar_info_pr(
        InfoPullRequest(
            numero=153,
            branch_head="feat/piloto",
            branch_base="feat/base-deletada",
            estado="CLOSED",
            rascunho=False,
        )
    )
    fake.registrar_info_pr(
        InfoPullRequest(
            numero=156,
            branch_head="feat/traducoes",
            branch_base="main",
            estado="MERGED",
            rascunho=False,
        )
    )
    fake.registrar_info_pr(
        InfoPullRequest(
            numero=160,
            branch_head="feat/wip",
            branch_base="main",
            estado="OPEN",
            rascunho=True,
        )
    )

    arq_ok = tmp_path / "out_ok.txt"
    assert (
        validar_gatilho_integracao(
            evento="issue_comment",
            autor="RenatoUtsch",
            corpo_comentario="/aprovar",
            numero_pr=154,
            cliente_gh=fake,
            caminho_github_output=arq_ok,
        )
        == 0
    )
    conteudo_ok = arq_ok.read_text(encoding="utf-8")
    assert "autorizado=true\n" in conteudo_ok
    assert "branch=feat/piloto\n" in conteudo_ok
    assert "base_branch=main\n" in conteudo_ok
    assert "pr_number=154\n" in conteudo_ok

    # Comentário sem comando em linha própria é ignorado com retorno 0
    arq_frase = tmp_path / "out_frase.txt"
    assert (
        validar_gatilho_integracao(
            evento="issue_comment",
            autor="RenatoUtsch",
            corpo_comentario="não use /approve agora",
            numero_pr=154,
            cliente_gh=fake,
            caminho_github_output=arq_frase,
        )
        == 0
    )
    assert "autorizado=false\n" in arq_frase.read_text(encoding="utf-8")

    # Usuário somente-leitura é recusado sem erro de infraestrutura
    arq_leitor = tmp_path / "out_leitor.txt"
    assert (
        validar_gatilho_integracao(
            evento="issue_comment",
            autor="leitor",
            corpo_comentario="/approve",
            numero_pr=154,
            cliente_gh=fake,
            caminho_github_output=arq_leitor,
        )
        == 0
    )
    assert "autorizado=false\n" in arq_leitor.read_text(encoding="utf-8")

    # PR CLOSED e PR MERGED via issue_comment avisam na PR e encerram com exit 0 / autorizado=false
    arq_closed = tmp_path / "out_153.txt"
    assert (
        validar_gatilho_integracao(
            evento="issue_comment",
            autor="RenatoUtsch",
            corpo_comentario="/approve",
            numero_pr=153,
            cliente_gh=fake,
            caminho_github_output=arq_closed,
        )
        == 0
    )
    assert "autorizado=false\n" in arq_closed.read_text(encoding="utf-8")
    assert len(fake.comentarios_publicados) == 1
    assert fake.comentarios_publicados[0][0] == 153
    assert "@RenatoUtsch" in fake.comentarios_publicados[0][1]
    assert "CLOSED" in fake.comentarios_publicados[0][1]

    arq_merged = tmp_path / "out_156.txt"
    assert (
        validar_gatilho_integracao(
            evento="issue_comment",
            autor="RenatoUtsch",
            corpo_comentario="/approve",
            numero_pr=156,
            cliente_gh=fake,
            caminho_github_output=arq_merged,
        )
        == 0
    )
    assert "autorizado=false\n" in arq_merged.read_text(encoding="utf-8")
    assert len(fake.comentarios_publicados) == 2
    assert fake.comentarios_publicados[1][0] == 156
    assert "@RenatoUtsch" in fake.comentarios_publicados[1][1]
    assert "MERGED" in fake.comentarios_publicados[1][1]

    # Revisão em PR já encerrada (ex.: corrida na fila) não publica comentário extra
    assert (
        validar_gatilho_integracao(
            evento="pull_request_review",
            autor="RenatoUtsch",
            corpo_comentario="",
            numero_pr=156,
            cliente_gh=fake,
        )
        == 0
    )
    assert len(fake.comentarios_publicados) == 2

    # PR Draft retorna código 10 (recusa legítima de validação [VALIDACAO_PR])
    arq_draft = tmp_path / "out_draft.txt"
    assert (
        validar_gatilho_integracao(
            evento="issue_comment",
            autor="RenatoUtsch",
            corpo_comentario="/approve",
            numero_pr=160,
            cliente_gh=fake,
            caminho_github_output=arq_draft,
        )
        == CODIGO_SAIDA_RECUSA_VALIDACAO
    )
    assert "autorizado=false\n" in arq_draft.read_text(encoding="utf-8")

    # Revisão aprovada exige permissão de escrita e PR aberta
    assert (
        validar_gatilho_integracao(
            evento="pull_request_review",
            autor="eduardoutsch",
            corpo_comentario="",
            numero_pr=154,
            cliente_gh=fake,
        )
        == 0
    )
    assert (
        validar_gatilho_integracao(
            evento="pull_request_review",
            autor="leitor",
            corpo_comentario="",
            numero_pr=154,
            cliente_gh=fake,
        )
        == 0
    )


def test_cliente_gh_integrador_obter_permissao_usuario_e_cli_validar_gatilho(
    tmp_path: Path,
) -> None:
    """Garante tradução de /collaborators/{user}/permission e despacho CLI de validar-gatilho."""

    def executor(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        if any("RenatoUtsch" in arg for arg in cmd):
            return subprocess.CompletedProcess(
                cmd, 0, stdout=json.dumps({"permission": "admin"}), stderr=""
            )
        if any("externo" in arg for arg in cmd):
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="HTTP 404 Not Found")
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="HTTP 500 Erro")

    cliente = ClienteGhIntegrador("aresta-climb/aresta_db", executor_comando=executor)
    assert cliente.obter_permissao_usuario("RenatoUtsch") == "admin"
    assert cliente.obter_permissao_usuario("externo") == "none"
    with pytest.raises(ErroClienteGhIntegrador, match="HTTP 500"):
        cliente.obter_permissao_usuario("falha")

    fake = ClienteGhIntegradorFake()
    fake.registrar_permissao("RenatoUtsch", "write")
    fake.registrar_info_pr(
        InfoPullRequest(
            numero=160,
            branch_head="feat/wip",
            branch_base="main",
            estado="OPEN",
            rascunho=True,
        )
    )
    arq_out = tmp_path / "cli_gatilho_draft.txt"
    codigo = executar_cli(
        [
            "validar-gatilho",
            "--repo",
            "aresta-climb/aresta_db",
            "--evento",
            "issue_comment",
            "--autor",
            "RenatoUtsch",
            "--corpo",
            "/aprovar",
            "--pr",
            "160",
            "--github-output",
            str(arq_out),
        ],
        cliente_gh=fake,
        diretorio_repo=tmp_path,
    )
    assert codigo == CODIGO_SAIDA_RECUSA_VALIDACAO
    assert "autorizado=false\n" in arq_out.read_text(encoding="utf-8")


def test_obter_pastas_alteradas_pr_git_3dot_multiplos_commits_utf8_renomeacao_e_merge(
    tmp_path: Path,
) -> None:
    """
    Garante que `obter_pastas_alteradas_pr` usa diff 3-dot (merge-base), captura todos os commits
    da PR (inclusive UTF-8/espaços, renomeações com --no-renames e merges intermediários da base),
    ignora arquivos soltos em `database/` e não inclui croquis alterados concorrentemente na base.
    """
    _, dir_clone = _criar_par_repositorios_git(tmp_path)

    # Cria estrutura inicial com croqui_velho na main
    (dir_clone / "database" / "croqui_velho").mkdir(parents=True)
    (dir_clone / "database" / "croqui_velho" / "croqui.yaml").write_text(
        "id: croqui_velho\n", encoding="utf-8"
    )
    subprocess.run(["git", "add", "."], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "chore: adiciona croqui_velho"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "push", "origin", "main"], cwd=dir_clone, check=True, capture_output=True
    )

    # Branch da PR faz múltiplos commits:
    # 1) Edita croqui_a e adiciona arquivo solto database/README.md (deve ser ignorado)
    # 2) Adiciona arquivo UTF-8 com espaço em croqui_c/imagens/setor ação/foto 1.webp
    # 3) Renomeia croqui_velho -> croqui_novo (com --no-renames ambos devem aparecer)
    subprocess.run(
        ["git", "checkout", "-b", "feat/multiplos-commits"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    (dir_clone / "database" / "croqui_a" / "setor.md").write_text("v2\n", encoding="utf-8")
    (dir_clone / "database" / "README.md").write_text("# Docs\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "feat: commit 1"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )

    (dir_clone / "database" / "croqui_c" / "imagens" / "setor ação").mkdir(parents=True)
    (dir_clone / "database" / "croqui_c" / "imagens" / "setor ação" / "foto 1.webp").write_bytes(
        b"webp"
    )
    subprocess.run(["git", "add", "."], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "feat: commit 2 utf8"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )

    (dir_clone / "database" / "croqui_novo").mkdir(parents=True)
    subprocess.run(
        ["git", "mv", "database/croqui_velho/croqui.yaml", "database/croqui_novo/croqui.yaml"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "commit", "-s", "-m", "feat: commit 3 rename"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )

    # Enquanto isso, a main avança alterando database/croqui_b (NÃO pode aparecer no diff 3-dot!)
    subprocess.run(["git", "checkout", "main"], cwd=dir_clone, check=True, capture_output=True)
    (dir_clone / "database" / "croqui_b").mkdir(parents=True)
    (dir_clone / "database" / "croqui_b" / "croqui.yaml").write_text(
        "id: croqui_b\n", encoding="utf-8"
    )
    subprocess.run(["git", "add", "."], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "feat: outro PR na main"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "push", "origin", "main"], cwd=dir_clone, check=True, capture_output=True
    )

    # Volta para a PR e valida diff 3-dot antes de sincronizar com main
    subprocess.run(
        ["git", "checkout", "feat/multiplos-commits"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    arq_out = tmp_path / "changed_out.txt"
    pastas = obter_pastas_alteradas_pr(
        "main",
        dir_clone,
        caminho_github_output=arq_out,
    )
    assert pastas == [
        "database/croqui_a",
        "database/croqui_c",
        "database/croqui_novo",
        "database/croqui_velho",
    ]
    conteudo_out = arq_out.read_text(encoding="utf-8")
    assert "any_changed=true\n" in conteudo_out
    assert (
        "all_changed_files=database/croqui_a database/croqui_c "
        "database/croqui_novo database/croqui_velho\n" in conteudo_out
    )

    # Faz merge intermediário de origin/main na PR e adiciona commit 4 em croqui_d -> croqui_b segue fora!
    subprocess.run(
        ["git", "merge", "--no-edit", "origin/main"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    (dir_clone / "database" / "croqui_d").mkdir(parents=True)
    (dir_clone / "database" / "croqui_d" / "croqui.yaml").write_text(
        "id: croqui_d\n", encoding="utf-8"
    )
    subprocess.run(["git", "add", "."], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "feat: commit 4 apos merge"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    pastas_pos_merge = obter_pastas_alteradas_pr("main", dir_clone)
    assert pastas_pos_merge == [
        "database/croqui_a",
        "database/croqui_c",
        "database/croqui_d",
        "database/croqui_novo",
        "database/croqui_velho",
    ]


def test_cli_arquivos_alterados_diff_vazio_head_ref_explicito_e_sem_blobs(tmp_path: Path) -> None:
    """Garante CLI `arquivos-alterados` sem --repo, diff vazio, --head-ref explícito e --sem-blobs."""
    dir_origin, dir_clone = _criar_par_repositorios_git(tmp_path)
    # Habilita suporte a --filter=blob:none no repositório bare local para testar --sem-blobs de verdade
    subprocess.run(
        ["git", "config", "uploadpack.allowFilter", "true"],
        cwd=dir_origin,
        check=True,
    )

    # Branch só com alteração fora de database/ e arquivo solto database/README.md -> diff vazio
    subprocess.run(
        ["git", "checkout", "-b", "feat/sem-croquis"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    (dir_clone / "README.md").write_text("# Raiz\n", encoding="utf-8")
    (dir_clone / "database" / "README.md").write_text("# Solto\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "docs: sem croquis"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )

    arq_vazio = tmp_path / "out_vazio.txt"
    assert (
        executar_cli(
            [
                "arquivos-alterados",
                "--base-branch",
                "main",
                "--prefixo",
                "database",
                "--profundidade-max",
                "2",
                "--github-output",
                str(arq_vazio),
            ],
            diretorio_repo=dir_clone,
        )
        == 0
    )
    conteudo_vazio = arq_vazio.read_text(encoding="utf-8")
    assert "any_changed=false\n" in conteudo_vazio
    assert "all_changed_files=\n" in conteudo_vazio

    # Simula pr-db-validator: branch PR altera croqui_a, mas HEAD está em merge commit sintético
    subprocess.run(
        ["git", "checkout", "-b", "feat/head-explicito", "main"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    (dir_clone / "database" / "croqui_a" / "setor.md").write_text("novo\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=dir_clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "feat: altera croqui_a"],
        cwd=dir_clone,
        check=True,
        capture_output=True,
    )
    head_sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=dir_clone, text=True
    ).strip()
    subprocess.run(
        ["git", "checkout", "--detach", "main"], cwd=dir_clone, check=True, capture_output=True
    )

    arq_head = tmp_path / "out_head.txt"
    assert (
        executar_cli(
            [
                "arquivos-alterados",
                "--base-branch",
                "main",
                "--head-ref",
                head_sha,
                "--diretorio-repo",
                str(dir_clone),
                "--sem-blobs",
                "--github-output",
                str(arq_head),
            ],
        )
        == 0
    )
    conteudo_head = arq_head.read_text(encoding="utf-8")
    assert "any_changed=true\n" in conteudo_head
    assert "all_changed_files=database/croqui_a\n" in conteudo_head


def test_executores_padrao_e_instanciamento_padrao_cliente_gh_na_cli(tmp_path: Path) -> None:
    """Valida executores padrão de subprocesso/deploy e criação padrão de `ClienteGhIntegrador` na CLI."""
    res = executar_subprocesso_padrao([sys.executable, "-c", "print('ok_integrador')"])
    assert res.returncode == 0
    assert res.stdout.strip() == "ok_integrador"

    repo_falso = tmp_path / "repo_deploy"
    (repo_falso / "scripts").mkdir(parents=True)
    arq_args = repo_falso / "args.json"
    (repo_falso / "scripts" / "deploy_generated.py").write_text(
        "import json, sys\n"
        "from pathlib import Path\n"
        f"Path({str(arq_args)!r}).write_text(json.dumps(sys.argv[1:]), encoding='utf-8')\n",
        encoding="utf-8",
    )
    executar_deploy_generated_padrao(["database/croqui_a", "database/croqui_b"], repo_falso)
    assert json.loads(arq_args.read_text(encoding="utf-8")) == [
        "--target",
        "database/croqui_a",
        "database/croqui_b",
    ]

    # Exercita `cliente_gh is None` na CLI em comentário comum (sem chamar rede/gh)
    arq_out = tmp_path / "gatilho_padrao.txt"
    rc = executar_cli(
        [
            "validar-gatilho",
            "--evento",
            "issue_comment",
            "--autor",
            "visitante",
            "--corpo",
            "Comentário sem comando de aprovação",
            "--pr",
            "42",
            "--repo",
            "aresta-climb/aresta_db",
            "--github-output",
            str(arq_out),
        ]
    )
    assert rc == 0
    assert "autorizado=false\n" in arq_out.read_text(encoding="utf-8")


def test_realizar_merge_com_ressincronizacao_recompila_parceiros_em_conflito(
    tmp_path: Path,
) -> None:
    """Quando há conflito concorrente em PR de `parceiros/`, ressincroniza e chama compilador de parceiros."""
    from serving.integrador_pr_lib import executar_deploy_parceiros_padrao

    # Testa executor padrão de compilação de parceiros
    repo_exec = tmp_path / "repo_exec_parc"
    (repo_exec / "scripts").mkdir(parents=True)
    arq_args = repo_exec / "args_parc.json"
    (repo_exec / "scripts" / "deploy_generated.py").write_text(
        "import json, sys\n"
        "from pathlib import Path\n"
        f"Path({str(arq_args)!r}).write_text(json.dumps(sys.argv[1:]), encoding='utf-8')\n",
        encoding="utf-8",
    )
    executar_deploy_parceiros_padrao(repo_exec)
    assert json.loads(arq_args.read_text(encoding="utf-8")) == ["--apenas-parceiros"]

    # Testa fluxo completo de conflito concorrente em realizar_merge_com_ressincronizacao via CLI
    _origin, clone = _criar_par_repositorios_git(tmp_path)
    subprocess.run(
        ["git", "checkout", "-b", "feat/parceiro-pr", "main"],
        cwd=clone,
        check=True,
        capture_output=True,
    )
    (clone / "generated" / "indice.yaml").write_text("versao: pr\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "feat: pr parceiro"],
        cwd=clone,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "push", "-u", "origin", "feat/parceiro-pr"],
        cwd=clone,
        check=True,
        capture_output=True,
    )

    gh_fake = ClienteGhIntegradorFake()
    gh_fake.registrar_sequencia_estados_merge(
        77,
        [
            EstadoMergePullRequest(mergeable="CONFLICTING", merge_state_status="DIRTY"),
            EstadoMergePullRequest(mergeable="MERGEABLE", merge_state_status="CLEAN"),
        ],
    )
    gh_fake.registrar_sequencia_resultados_merge(77, [False, True])

    recompilou_parceiros: list[Path] = []
    rc = executar_cli(
        [
            "realizar-merge",
            "--pr",
            "77",
            "--repo",
            "aresta-climb/aresta_db",
            "--base-branch",
            "main",
            "--parceiros-alterados",
        ],
        cliente_gh=gh_fake,
        diretorio_repo=clone,
        funcao_espera=lambda _s: None,
        compilador_parceiros=lambda repo_dir: recompilou_parceiros.append(repo_dir),
    )
    assert rc == 0
    assert recompilou_parceiros == [clone]
