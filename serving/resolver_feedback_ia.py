# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
CLI determinística (sem chamadas diretas de LLM) para a Scheduled Automation
`triagem-de-feedbacks` no Google Antigravity Remote Agents:
`listar-pendentes`, `preparar-contexto`, `validar-e-publicar` e `marcar-aguardando-humano`.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import asdict
from pathlib import Path

_RAIZ_REPOSITORIO = Path(__file__).resolve().parent.parent
sys.path[:] = list(dict.fromkeys([*sys.path, str(_RAIZ_REPOSITORIO)]))

from aresta_api.src.triagem_github_bot import (
    URL_BASE_GITHUB_API_PADRAO,
    CredenciaisBotGithub,
    emitir_token_instalacao_downscoped,
    extrair_credenciais_bot_ambiente,
)
from serving.agente_feedback.cliente_github_feedback import (
    ClienteGithubFeedback,
    InterfaceClienteGithubFeedback,
)
from serving.agente_feedback.orquestrador_resolucao_feedback import OrquestradorResolucaoFeedback


def _extrair_ref_git(
    diretorio_repo: Path,
    ref_git: str,
    croqui_id: str,
    destino_pai: Path,
) -> Path | None:
    """Extrai via `git archive <ref_git>` a cópia de `database/<croqui_id>`, ou None se ausente na árvore."""
    verifica = subprocess.run(
        ["git", "cat-file", "-e", f"{ref_git}:database/{croqui_id}"],
        cwd=diretorio_repo,
        capture_output=True,
        check=False,
    )
    if verifica.returncode != 0:
        return None
    destino_pai.mkdir(parents=True, exist_ok=True)
    caminho_tar = destino_pai / f"{croqui_id}_{ref_git.replace('/', '_')}.tar"
    subprocess.run(
        [
            "git",
            "archive",
            "--format=tar",
            f"--output={caminho_tar}",
            ref_git,
            f"database/{croqui_id}",
        ],
        cwd=diretorio_repo,
        capture_output=True,
        check=True,
    )
    with tarfile.open(caminho_tar, "r") as tar:
        tar.extractall(path=destino_pai, filter="data")
    return destino_pai / "database" / croqui_id


def _extrair_base_de_head_git(
    diretorio_repo: Path,
    croqui_id: str,
    destino_pai: Path,
) -> Path:
    """Extrai via `git archive HEAD` a cópia limpa de `database/<croqui_id>` para validação."""
    extraido = _extrair_ref_git(diretorio_repo, "HEAD", croqui_id, destino_pai)
    if extraido is None:
        raise RuntimeError(f"Não foi possível extrair database/{croqui_id} de HEAD.")
    return extraido


def limpar_merge_pendente_git(diretorio_repo: Path = _RAIZ_REPOSITORIO) -> None:
    """Aborta qualquer merge pendente (`.git/MERGE_HEAD`) para deixar a árvore de trabalho limpa."""
    res_path = subprocess.run(
        ["git", "rev-parse", "--git-path", "MERGE_HEAD"],
        cwd=diretorio_repo,
        capture_output=True,
        text=True,
        check=False,
    )
    if res_path.returncode != 0:
        return
    caminho_merge_head = Path(res_path.stdout.strip())
    if not caminho_merge_head.is_absolute():
        caminho_merge_head = diretorio_repo / caminho_merge_head
    if caminho_merge_head.is_file():
        subprocess.run(
            ["git", "merge", "--abort"],
            cwd=diretorio_repo,
            check=False,
            capture_output=True,
        )


def executar_commit_e_push_reconciliacao_pr(
    branch_alvo: str,
    mensagem_commit: str,
    pasta_croqui: Path,
    croqui_id: str,
    diretorio_repo: Path = _RAIZ_REPOSITORIO,
) -> None:
    """
    Finaliza o merge pendente com `origin/main` na branch da PR:
    - Exige `.git/MERGE_HEAD` ativo;
    - Adiciona exclusivamente `database/<croqui_id>` e cria um único commit de merge com DCO (`-s`);
    - Valida `HEAD^1 == origin/<branch_alvo>`, `HEAD^2 == origin/main` e diff contra `origin/main`
      estritamente contido em `database/<croqui_id>/`;
    - Faz `git push` estritamente *fast-forward* (sem `--force` nem `--force-with-lease`).
    """
    caminho_mh_str = subprocess.check_output(
        ["git", "rev-parse", "--git-path", "MERGE_HEAD"],
        cwd=diretorio_repo,
        text=True,
    ).strip()
    caminho_mh = Path(caminho_mh_str)
    if not caminho_mh.is_absolute():
        caminho_mh = diretorio_repo / caminho_mh
    if not caminho_mh.is_file():
        raise RuntimeError(
            "Reconciliação de PR exige um merge ativo com origin/main (.git/MERGE_HEAD ausente)."
        )

    sha_pr_esperado = subprocess.check_output(
        ["git", "rev-parse", f"origin/{branch_alvo}"],
        cwd=diretorio_repo,
        text=True,
    ).strip()
    sha_main_esperado = subprocess.check_output(
        ["git", "rev-parse", "origin/main"],
        cwd=diretorio_repo,
        text=True,
    ).strip()

    try:
        subprocess.run(
            ["git", "add", "-A", "--", str(pasta_croqui)], cwd=diretorio_repo, check=True
        )
        subprocess.run(
            ["git", "commit", "-s", "-m", mensagem_commit], cwd=diretorio_repo, check=True
        )
    except Exception:
        limpar_merge_pendente_git(diretorio_repo)
        raise

    linha_pais = subprocess.check_output(
        ["git", "rev-list", "--parents", "-n", "1", "HEAD"],
        cwd=diretorio_repo,
        text=True,
    ).strip()
    pais_reais = linha_pais.split()[1:]
    prefixo_esperado = f"database/{croqui_id}/"
    arquivos_diff = [
        linha.strip()
        for linha in subprocess.check_output(
            ["git", "diff", "--name-only", "origin/main", "HEAD"],
            cwd=diretorio_repo,
            text=True,
        ).splitlines()
        if linha.strip()
    ]
    fora_escopo = [arq for arq in arquivos_diff if not arq.startswith(prefixo_esperado)]

    if pais_reais != [sha_pr_esperado, sha_main_esperado] or fora_escopo:
        subprocess.run(["git", "reset", "--hard", sha_pr_esperado], cwd=diretorio_repo, check=True)
        raise RuntimeError(
            "Invariantes de merge da reconciliação violadas "
            f"(pais={pais_reais}, esperado={[sha_pr_esperado, sha_main_esperado]}; "
            f"fora_escopo={fora_escopo})."
        )

    subprocess.run(
        ["git", "push", "origin", f"HEAD:refs/heads/{branch_alvo}"],
        cwd=diretorio_repo,
        check=True,
    )


def executar_commit_e_push_git(
    branch_alvo: str,
    mensagem_commit: str,
    pasta_croqui: Path,
    diretorio_repo: Path = _RAIZ_REPOSITORIO,
) -> None:
    """
    Cria/atualiza `branch_alvo`, adiciona exclusivamente alterações dentro de `pasta_croqui`
    (`git add -A -- <pasta_croqui>`), realiza commit assinado com DCO (`-s`) e faz push.
    """
    subprocess.run(["git", "checkout", "-B", branch_alvo], cwd=diretorio_repo, check=True)
    subprocess.run(["git", "add", "-A", "--", str(pasta_croqui)], cwd=diretorio_repo, check=True)
    subprocess.run(["git", "commit", "-s", "-m", mensagem_commit], cwd=diretorio_repo, check=True)
    subprocess.run(
        ["git", "push", "--force-with-lease", "origin", f"HEAD:refs/heads/{branch_alvo}"],
        cwd=diretorio_repo,
        check=True,
    )


def obter_token_github_ambiente(
    env: Mapping[str, str],
    repositorio: str,
    *,
    emissor_token: Callable[[CredenciaisBotGithub, str], str] = emitir_token_instalacao_downscoped,
) -> str:
    """Usa `GH_TOKEN` se presente ou emite token downscoped do `Aresta Climb Triagem` via `aresta_api`."""
    token_existente = env.get("GH_TOKEN", "").strip()
    if token_existente:
        return token_existente
    creds = extrair_credenciais_bot_ambiente(env)
    return emissor_token(creds, repositorio)


def executar_cli(
    argv: list[str] | None = None,
    *,
    cliente_github: InterfaceClienteGithubFeedback | None = None,
    executor_git: Callable[[str, str, Path], None] | None = None,
    ambiente: Mapping[str, str] | None = None,
    diretorio_repo: Path = _RAIZ_REPOSITORIO,
) -> int:
    """Analisa subcomandos CLI determinísticos, emite JSON no stdout e retorna código POSIX."""
    env = os.environ if ambiente is None else ambiente

    parser = argparse.ArgumentParser(
        description="CLI determinística para triagem de feedbacks de croqui via Antigravity."
    )
    parser.add_argument(
        "--diretorio-database",
        type=str,
        default=str(diretorio_repo / "database"),
        help="Caminho para o diretório database/ do repositório.",
    )
    parser.add_argument(
        "--repositorio",
        type=str,
        default=env.get("GITHUB_REPOSITORY", "aresta-climb/aresta_db"),
        help="Repositório GitHub no formato dono/nome.",
    )

    sub = parser.add_subparsers(dest="subcomando", required=True)

    p_listar = sub.add_parser("listar-pendentes", help="Lista pendências priorizadas em JSON.")
    p_listar.add_argument("--limite", type=int, default=5)

    p_prep = sub.add_parser(
        "preparar-contexto",
        help="Gera pacote Warm-Start, baixa screenshot e copia base limpa do croqui.",
    )
    p_prep.add_argument("--numero", type=int, required=True)
    p_prep.add_argument("--diretorio-saida", type=str, required=True)
    p_prep.add_argument("--instrucao-ai-fix", type=str, default="")

    p_pub = sub.add_parser(
        "validar-e-publicar",
        help="Aplica Hard Jail, SPDX, compilação, Guarda de Mudança Maior e abre/atualiza PR.",
    )
    p_pub.add_argument("--numero", type=int, required=True)
    p_pub.add_argument("--croqui-id", type=str, required=True)
    p_pub.add_argument("--titulo-pr", type=str, required=True)
    p_pub.add_argument("--resumo", type=str, required=True)
    p_pub.add_argument("--diretorio-base-referencia", type=str, default="")
    p_pub.add_argument("--autorizado-ai-fix", action="store_true")
    p_pub.add_argument(
        "--reconciliacao-pr",
        action="store_true",
        help="Executa validação e commit de merge fast-forward para reconciliação automática de PR.",
    )

    p_hum = sub.add_parser(
        "marcar-aguardando-humano",
        help="Restaura alterações locais (se aplicável), comenta motivo e aplica ia:aguardando-humano.",
    )
    p_hum.add_argument("--numero", type=int, required=True)
    p_hum.add_argument("--motivo", type=str, required=True)
    p_hum.add_argument("--croqui-id", type=str, default="")
    p_hum.add_argument("--diretorio-base-referencia", type=str, default="")

    args = parser.parse_args(argv)

    github_inst = cliente_github or ClienteGithubFeedback(
        token=obter_token_github_ambiente(env, args.repositorio),
        repositorio=args.repositorio,
        url_base_api=env.get("GITHUB_API_URL", URL_BASE_GITHUB_API_PADRAO),
    )
    modo_reconciliacao = args.subcomando == "validar-e-publicar" and bool(args.reconciliacao_pr)
    if executor_git is not None:
        git_fn = executor_git
    elif modo_reconciliacao:
        git_fn = lambda branch, msg, pasta: executar_commit_e_push_reconciliacao_pr(  # noqa: E731
            branch,
            msg,
            pasta,
            croqui_id=args.croqui_id,
            diretorio_repo=diretorio_repo,
        )
    else:
        git_fn = lambda branch, msg, pasta: executar_commit_e_push_git(  # noqa: E731
            branch, msg, pasta, diretorio_repo=diretorio_repo
        )
    orquestrador = OrquestradorResolucaoFeedback(
        diretorio_database=Path(args.diretorio_database),
        cliente_github=github_inst,
        executor_git=git_fn,
        repositorio=args.repositorio,
    )

    if args.subcomando == "listar-pendentes":
        itens = orquestrador.listar_pendentes(limite=args.limite)
        print(json.dumps({"itens": [asdict(item) for item in itens]}, ensure_ascii=False))
        return 0

    if args.subcomando == "preparar-contexto":
        res_prep = orquestrador.preparar_contexto(
            numero_issue_ou_pr=args.numero,
            diretorio_saida=Path(args.diretorio_saida),
            instrucao_ai_fix=args.instrucao_ai_fix,
        )
        print(json.dumps(asdict(res_prep), ensure_ascii=False))
        return 0 if res_prep.status == "pronto" else 1

    if args.subcomando == "validar-e-publicar":
        with tempfile.TemporaryDirectory(prefix=f"aresta_git_base_{args.croqui_id}_") as tmp:
            tmp_path = Path(tmp)
            if args.diretorio_base_referencia:
                base_ref = Path(args.diretorio_base_referencia)
            else:
                base_ref = _extrair_base_de_head_git(diretorio_repo, args.croqui_id, tmp_path)
            dir_main_ref = (
                _extrair_ref_git(diretorio_repo, "origin/main", args.croqui_id, tmp_path / "main")
                if modo_reconciliacao
                else None
            )
            res_pub = orquestrador.validar_e_publicar(
                numero_issue_ou_pr=args.numero,
                croqui_id=args.croqui_id,
                titulo_pr=args.titulo_pr,
                resumo_mudanca=args.resumo,
                diretorio_base_referencia=base_ref,
                autorizado_por_mantenedor=bool(args.autorizado_ai_fix),
                modo_reconciliacao_pr=modo_reconciliacao,
                diretorio_main_referencia=dir_main_ref,
                limpar_merge_em_falha=lambda: limpar_merge_pendente_git(diretorio_repo),
            )
        print(json.dumps(asdict(res_pub), ensure_ascii=False))
        return 1 if res_pub.status == "falha_validacao" else 0

    res_hum = orquestrador.marcar_aguardando_humano(
        numero_issue_ou_pr=args.numero,
        motivo=args.motivo,
        croqui_id=args.croqui_id or None,
        diretorio_base_referencia=(
            Path(args.diretorio_base_referencia) if args.diretorio_base_referencia else None
        ),
        limpar_merge_em_falha=lambda: limpar_merge_pendente_git(diretorio_repo),
    )
    print(json.dumps(asdict(res_hum), ensure_ascii=False))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(executar_cli())
