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
from serving.resolver_feedback_ia import (
    executar_cli,
    executar_commit_e_push_git,
    obter_token_github_ambiente,
)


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


def test_reconciliacao_pr_merge_fast_forward_invariantes_e_round_trip_editor(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """
    Valida em repositório Git bare real o protocolo linear de reconciliação (`--reconciliacao-pr`),
    suas guardas fail-fast (MERGE_HEAD, HEAD^1/HEAD^2, diff estrito, limpeza em erro) e o
    round-trip completo de volta ao `ServicoSubmissao.sincronizar_pr_remota()` no Editor.
    """
    import pygit2

    from editor.core.servico_submissao import ServicoSubmissao, StatusSincronizacao
    from editor.core.workspace import ExperimentalWorkspace
    from scripts.migrador import obter_ultima_versao_migracao
    from serving.resolver_feedback_ia import (
        executar_commit_e_push_reconciliacao_pr,
        limpar_merge_pendente_git,
    )

    esperada = obter_ultima_versao_migracao()
    bare_dir = tmp_path / "origin.git"
    subprocess.run(
        ["git", "init", "--bare", "-b", "main", str(bare_dir)],
        check=True,
        capture_output=True,
    )
    work = tmp_path / "triagem_work"
    subprocess.run(["git", "clone", str(bare_dir), str(work)], check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Aresta Triagem"], cwd=work, check=True)
    subprocess.run(["git", "config", "user.email", "triagem@aresta.local"], cwd=work, check=True)

    # Commit base c0 na main com croqui compilável
    pasta_db = work / "database"
    pasta_croqui = _criar_croqui_compilavel(pasta_db)
    (work / "README.md").write_text("# Base\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=work, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "chore: base c0"], cwd=work, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "push", "-u", "origin", "main"], cwd=work, check=True, capture_output=True
    )
    sha_c0 = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=work, text=True).strip()

    # Branch da PR aberta pelo autor (defasada em ultima_migracao: 5 + edição de grau)
    nome_branch = "edicao-br_mg_teste-15700001"
    subprocess.run(
        ["git", "checkout", "-b", nome_branch], cwd=work, check=True, capture_output=True
    )
    yaml_pr = (
        (pasta_croqui / "croqui.yaml")
        .read_text(encoding="utf-8")
        .replace(f"ultima_migracao: {esperada}", "ultima_migracao: 5")
    )
    (pasta_croqui / "croqui.yaml").write_text(yaml_pr, encoding="utf-8")
    (pasta_croqui / "setor_a.md").write_text(
        (pasta_croqui / "setor_a.md").read_text(encoding="utf-8").replace("BR_7C", "BR_8A"),
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=work, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "edicao(br_mg_teste): grau 8a"],
        cwd=work,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "push", "-u", "origin", nome_branch], cwd=work, check=True, capture_output=True
    )
    sha_pr_antigo = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=work, text=True
    ).strip()

    # Main avança com nova tradução em i18n/, arquivo extra fora de imagens/i18n + README
    subprocess.run(["git", "checkout", "main"], cwd=work, check=True, capture_output=True)
    (work / "README.md").write_text("# Base atualizada na main\n", encoding="utf-8")
    (pasta_croqui / "i18n").mkdir(exist_ok=True)
    (pasta_croqui / "i18n" / "en.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n"
        "# Copyright (C) 2026 Aresta Climb Contributors\n"
        "idioma: en\n"
        "entidades: {}\n",
        encoding="utf-8",
    )
    (pasta_croqui / "extras_main").mkdir(exist_ok=True)
    (pasta_croqui / "extras_main" / "doc_main.txt").write_text(
        "Herdado da main\n", encoding="utf-8"
    )
    subprocess.run(["git", "add", "."], cwd=work, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "feat: traducao na main"],
        cwd=work,
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "push", "origin", "main"], cwd=work, check=True, capture_output=True)
    sha_main = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=work, text=True).strip()

    # 1. Sem MERGE_HEAD, executar_commit_e_push_reconciliacao_pr falha fail-fast
    subprocess.run(["git", "checkout", nome_branch], cwd=work, check=True, capture_output=True)
    with pytest.raises(RuntimeError, match="MERGE_HEAD ausente"):
        executar_commit_e_push_reconciliacao_pr(
            nome_branch, "msg", pasta_croqui, "br_mg_teste", diretorio_repo=work
        )

    # 2. Violação de escopo fora de database/<id>/ (README alterado no índice) -> reseta e falha sem push
    subprocess.run(
        ["git", "merge", "--no-ff", "--no-commit", "origin/main"],
        cwd=work,
        check=False,
        capture_output=True,
    )
    (work / "README.md").write_text("# Alteracao indevida\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=work, check=True)
    with pytest.raises(RuntimeError, match="Invariantes de merge da reconciliação violadas"):
        executar_commit_e_push_reconciliacao_pr(
            nome_branch, "msg", pasta_croqui, "br_mg_teste", diretorio_repo=work
        )
    assert (
        subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=work, text=True).strip()
        == sha_pr_antigo
    )

    # 3. Fluxo linear real de reconciliação via CLI `--reconciliacao-pr`
    subprocess.run(
        ["git", "merge", "--no-ff", "--no-commit", "origin/main"],
        cwd=work,
        check=False,
        capture_output=True,
    )
    (pasta_croqui / "croqui.yaml").write_text(
        (pasta_croqui / "croqui.yaml")
        .read_text(encoding="utf-8")
        .replace("ultima_migracao: 5", f"ultima_migracao: {esperada}"),
        encoding="utf-8",
    )

    fake_gh = ClienteGithubFeedbackFake()
    fake_gh.registrar_issue_ou_pr(
        DadosIssueOuPr(
            numero=157,
            titulo="Croqui: Pico Teste",
            corpo="PR do autor",
            labels=[],
            eh_pull_request=True,
            branch_head=nome_branch,
        )
    )
    rc = executar_cli(
        [
            "--diretorio-database",
            str(pasta_db),
            "validar-e-publicar",
            "--reconciliacao-pr",
            "--numero",
            "157",
            "--croqui-id",
            "br_mg_teste",
            "--titulo-pr",
            "merge(br_mg_teste): reconcilia PR #157 com main",
            "--resumo",
            "Reconciliada com origin/main e migrada para versão atual.",
        ],
        cliente_github=fake_gh,
        diretorio_repo=work,
    )
    assert rc == 0
    saida = json.loads(capsys.readouterr().out)
    assert saida["status"] == "pr_reconciliada"
    assert fake_gh.labels_rastreio_por_issue[157] == ["ia:pr-reconciliada"]

    # Valida pais exatos no remoto bare (HEAD^1 == sha_pr_antigo, HEAD^2 == sha_main)
    bare_repo = pygit2.Repository(str(bare_dir))
    commit_remoto = bare_repo.lookup_reference(f"refs/heads/{nome_branch}").peel(pygit2.Commit)
    assert [str(p) for p in commit_remoto.parent_ids] == [sha_pr_antigo, sha_main]

    # 4. Round-trip de volta ao Editor (ServicoSubmissao.sincronizar_pr_remota):
    # preserva edição local não enviada do autor E atualiza commit_base_sha para sha_main!
    editor_repo_dir = tmp_path / "editor_base_repo"
    subprocess.run(
        ["git", "clone", str(bare_dir), str(editor_repo_dir)], check=True, capture_output=True
    )
    ws_dir = tmp_path / "ws_autor"
    ws_db = ws_dir / "database"
    ws_db.mkdir(parents=True)
    (ws_dir / "croqui_experimental.yaml").write_text(
        f"id: br_mg_teste\ncommit_base_sha: {sha_c0}\n", encoding="utf-8"
    )
    # Rascunho do autor tem sua edição enviada (BR_8A) + um arquivo novo ainda não enviado
    subprocess.run(["git", "checkout", sha_pr_antigo], cwd=work, check=True, capture_output=True)
    import shutil

    shutil.copytree(pasta_croqui, ws_db, dirs_exist_ok=True)
    (ws_db / "nota_rascunho_local.md").write_text("Edição pendente do autor\n", encoding="utf-8")

    # Configura ref local da PR no repo do editor em sha_pr_antigo
    repo_ed = pygit2.Repository(str(editor_repo_dir))
    repo_ed.remotes["origin"].fetch(
        [f"+refs/heads/{nome_branch}:refs/remotes/origin/{nome_branch}"]
    )
    repo_ed.create_reference(f"refs/heads/{nome_branch}", pygit2.Oid(hex=sha_pr_antigo), force=True)

    servico = ServicoSubmissao(caminho_repo_base=editor_repo_dir)
    res_sync = servico.sincronizar_pr_remota(
        id_croqui="br_mg_teste",
        nome_branch=nome_branch,
        caminho_database_croqui=ws_db,
        commit_base_sha=sha_c0,
    )
    assert res_sync.status == StatusSincronizacao.MESCLADO
    assert res_sync.commit_base_sha_atualizado == sha_main
    assert ExperimentalWorkspace(ws_dir).obter_commit_base_sha() == sha_main
    assert (ws_db / "nota_rascunho_local.md").read_text(
        encoding="utf-8"
    ) == "Edição pendente do autor\n"
    assert (ws_db / "i18n" / "en.yaml").is_file()
    assert (ws_db / "extras_main" / "doc_main.txt").read_text(
        encoding="utf-8"
    ) == "Herdado da main\n"
    assert f"ultima_migracao: {esperada}" in (ws_db / "croqui.yaml").read_text(encoding="utf-8")

    # 5. limpar_merge_pendente_git aborta merge pendente e é no-op em pasta sem .git
    subprocess.run(["git", "checkout", nome_branch], cwd=work, check=True, capture_output=True)
    subprocess.run(
        ["git", "reset", "--hard", sha_pr_antigo], cwd=work, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "merge", "--no-ff", "--no-commit", "origin/main"],
        cwd=work,
        check=False,
        capture_output=True,
    )
    assert (work / ".git" / "MERGE_HEAD").is_file()
    limpar_merge_pendente_git(work)
    assert not (work / ".git" / "MERGE_HEAD").exists()
    pasta_sem_git = tmp_path / "sem_git"
    pasta_sem_git.mkdir()
    limpar_merge_pendente_git(pasta_sem_git)

    # 6. Falha no git commit durante reconciliação (ex.: pasta fora do repo ou índice com conflito não resolvido) limpa MERGE_HEAD
    subprocess.run(
        ["git", "merge", "--no-ff", "--no-commit", "origin/main"],
        cwd=work,
        check=False,
        capture_output=True,
    )
    assert (work / ".git" / "MERGE_HEAD").is_file()
    with pytest.raises(subprocess.CalledProcessError):
        executar_commit_e_push_reconciliacao_pr(
            nome_branch,
            "msg",
            work / "caminho_inexistente_para_falhar_add",
            "br_mg_teste",
            diretorio_repo=work,
        )
    assert not (work / ".git" / "MERGE_HEAD").exists()

    # 7. Falha de extração de base para croqui inexistente via API pública executar_cli
    with pytest.raises(RuntimeError, match="Não foi possível extrair"):
        executar_cli(
            [
                "--diretorio-database",
                str(pasta_db),
                "validar-e-publicar",
                "--numero",
                "157",
                "--croqui-id",
                "croqui_que_nao_existe",
                "--titulo-pr",
                "fix: teste",
                "--resumo",
                "teste",
            ],
            cliente_github=fake_gh,
            diretorio_repo=work,
        )


def test_obter_token_github_ambiente_e_defaults_cli_github_e_git_real(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Cobre emissão de token por ambiente, cliente HTTP padrão via loopback e push Git padrão via CLI."""
    import http.server
    import threading

    assert (
        obter_token_github_ambiente({"GH_TOKEN": "tok_direto"}, "aresta-climb/aresta_db")
        == "tok_direto"
    )
    token_bot = obter_token_github_ambiente(
        {
            "ARESTA_CLIMB_BOT_GITHUB_APP_CLIENT_ID": "Iv1.teste",
            "ARESTA_CLIMB_BOT_GITHUB_APP_PRIVATE_KEY": "PEM_FAKE",
            "ARESTA_CLIMB_BOT_GITHUB_APP_INSTALLATION_ID": "999",
        },
        "aresta-climb/aresta_db",
        emissor_token=lambda creds, repo: f"{creds.client_id}:{creds.installation_id}:{repo}",
    )
    assert token_bot == "Iv1.teste:999:aresta-climb/aresta_db"

    # Servidor HTTP loopback respondendo lista vazia para listar-pendentes com ClienteGithubFeedback real
    class _HandlerVazio(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b"[]")

        def log_message(self, _fmt: str, *_args: object) -> None:
            return

    servidor = http.server.HTTPServer(("127.0.0.1", 0), _HandlerVazio)
    porta = servidor.server_address[1]
    thread_srv = threading.Thread(target=servidor.serve_forever, daemon=True)
    thread_srv.start()

    remoto = tmp_path / "remoto_cli.git"
    subprocess.run(["git", "init", "--bare", str(remoto)], check=True, capture_output=True)
    clone = tmp_path / "clone_cli"
    subprocess.run(["git", "clone", str(remoto), str(clone)], check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Aresta Bot"], cwd=clone, check=True)
    subprocess.run(["git", "config", "user.email", "bot@arestaclimb.com"], cwd=clone, check=True)
    pasta_db = clone / "database"
    pasta_croqui = _criar_croqui_compilavel(pasta_db)
    subprocess.run(["git", "add", "."], cwd=clone, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "base"], cwd=clone, check=True, capture_output=True
    )
    subprocess.run(
        ["git", "push", "-u", "origin", "HEAD"], cwd=clone, check=True, capture_output=True
    )

    try:
        rc_http = executar_cli(
            ["--diretorio-database", str(pasta_db), "listar-pendentes"],
            ambiente={
                "GH_TOKEN": "tok_loopback",
                "GITHUB_API_URL": f"http://127.0.0.1:{porta}",
            },
            diretorio_repo=clone,
        )
        assert rc_http == 0
        assert json.loads(capsys.readouterr().out) == {"itens": []}
    finally:
        servidor.shutdown()
        thread_srv.join(timeout=2.0)
        servidor.server_close()

    # Exercita executor_git padrão (executar_commit_e_push_git) em validar-e-publicar via CLI
    setor_md = pasta_croqui / "setor_a.md"
    setor_md.write_text(
        setor_md.read_text(encoding="utf-8").replace("BR_7C", "BR_8A"),
        encoding="utf-8",
    )
    fake_gh = ClienteGithubFeedbackFake()
    fake_gh.registrar_issue_ou_pr(
        DadosIssueOuPr(
            numero=199,
            titulo="[Croqui | br_mg_teste] Grau",
            corpo="## Descrição\nExcalibur é 8a",
            labels=["feedback:croqui"],
            eh_pull_request=False,
            branch_head=None,
        )
    )
    rc_push = executar_cli(
        [
            "--diretorio-database",
            str(pasta_db),
            "validar-e-publicar",
            "--numero",
            "199",
            "--croqui-id",
            "br_mg_teste",
            "--titulo-pr",
            "fix(br_mg_teste): grau 8a",
            "--resumo",
            "Corrige grau via git padrão.",
        ],
        cliente_github=fake_gh,
        diretorio_repo=clone,
    )
    assert rc_push == 0
    assert json.loads(capsys.readouterr().out)["status"] == "pr_criada"
    refs = subprocess.check_output(["git", "show-ref"], cwd=remoto, text=True)
    assert "refs/heads/ai-fix/issue-199" in refs
