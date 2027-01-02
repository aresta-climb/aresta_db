# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca e utilitário de linha de comando para integração automatizada de Pull Requests
aprovadas no repositório Aresta (`pr-integrator.yml`).

Responsabilidades:
- Validar o gatilho de aprovação (`/approve`, `/aprovar` ou revisão aprovada), a permissão
  efetiva na API, o estado ao vivo da Pull Request (`OPEN`/`CLOSED`/`MERGED` e `Draft`) e
  exportar os metadados (`branch`, `base_branch`, `pr_number`).
- Calcular localmente as pastas alteradas em `database/` via diff Git de 3 pontos
  (`origin/<base_branch>...<ref_head>`) sem depender de actions de terceiros.
- Validar todos os status checks ativos com fail-fast, ignorando o próprio check `integrate`
  para evitar auto-deadlock em eventos `pull_request_review` e bloqueios em re-execuções.
- Sincronizar previamente a branch da PR com `origin/<base_branch>`, resolvendo conflitos
  em artefatos compilados (`generated/`) e conflitos espúrios de quebra de linha final (EOF).
- Realizar commit assinado com DCO (`-s`), verificar aprovação do check `DCO` e efetuar merge
  idempotente com ressincronização automática caso outro PR avance a branch base concorrentemente.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Protocol

_PADRAO_COMANDO_APROVACAO = re.compile(r"^\s*/(approve|aprovar)\s*$", re.IGNORECASE)
CODIGO_SAIDA_RECUSA_VALIDACAO = 10

_RAIZ_REPOSITORIO = Path(__file__).resolve().parent.parent
sys.path[:] = list(dict.fromkeys([*sys.path, str(_RAIZ_REPOSITORIO)]))


class ErroClienteGhIntegrador(RuntimeError):
    """Exceção lançada quando a consulta de metadados obrigatórios via GitHub CLI falha."""


@dataclass(frozen=True)
class InfoPullRequest:
    """Metadados de branches, estado e identificação de uma Pull Request."""

    numero: int
    branch_head: str
    branch_base: str
    estado: str = "OPEN"
    rascunho: bool = False


@dataclass(frozen=True)
class CheckPullRequest:
    """Representa um status check individual associado a uma Pull Request."""

    nome: str
    bucket: str
    state: str


@dataclass(frozen=True)
class EstadoMergePullRequest:
    """Estado de ciclo de vida e mergeabilidade calculado pelo GitHub para uma Pull Request."""

    mergeable: str
    merge_state_status: str
    estado: str = "OPEN"


class InterfaceClienteGhIntegrador(Protocol):
    """Protocolo compartilhado entre `ClienteGhIntegrador` e `ClienteGhIntegradorFake`."""

    def obter_info_pr(self, numero_pr: int) -> InfoPullRequest: ...

    def listar_checks_pr(self, numero_pr: int) -> list[CheckPullRequest]: ...

    def obter_id_usuario_bot(self, nome_bot: str) -> str: ...

    def obter_permissao_usuario(self, usuario: str) -> str: ...

    def obter_estado_merge_pr(self, numero_pr: int) -> EstadoMergePullRequest: ...

    def realizar_merge_pr(self, numero_pr: int) -> bool: ...

    def comentar_pr(self, numero_pr: int, corpo: str) -> None: ...


def executar_subprocesso_padrao(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    """Executa um comando externo capturando saída textual sem lançar erro de retorno."""
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


class ClienteGhIntegrador:
    """Implementação real que interage com o GitHub via GitHub CLI (`gh`)."""

    def __init__(
        self,
        repositorio: str,
        executor_comando: Callable[
            [list[str]], subprocess.CompletedProcess[str]
        ] = executar_subprocesso_padrao,
    ) -> None:
        self._repositorio = repositorio
        self._executor = executor_comando

    def obter_info_pr(self, numero_pr: int) -> InfoPullRequest:
        """Obtém `headRefName`, `baseRefName`, `state` e `isDraft` da Pull Request."""
        res = self._executor(
            [
                "gh",
                "pr",
                "view",
                str(numero_pr),
                "--repo",
                self._repositorio,
                "--json",
                "headRefName,baseRefName,state,isDraft",
            ]
        )
        if res.returncode != 0:
            raise ErroClienteGhIntegrador(
                f"Falha ao obter informações da PR #{numero_pr}: {res.stderr.strip()}"
            )
        dados = json.loads(res.stdout)
        return InfoPullRequest(
            numero=numero_pr,
            branch_head=str(dados["headRefName"]),
            branch_base=str(dados["baseRefName"]),
            estado=str(dados["state"]).upper(),
            rascunho=bool(dados["isDraft"]),
        )

    def listar_checks_pr(self, numero_pr: int) -> list[CheckPullRequest]:
        """Lista todos os checks ativos da Pull Request; retorna lista vazia em caso de erro transitório."""
        res = self._executor(
            [
                "gh",
                "pr",
                "checks",
                str(numero_pr),
                "--repo",
                self._repositorio,
                "--json",
                "name,bucket,state",
            ]
        )
        if res.returncode != 0 or not res.stdout.strip():
            return []
        itens = json.loads(res.stdout)
        return [
            CheckPullRequest(
                nome=str(item.get("name", "")),
                bucket=str(item.get("bucket", "")),
                state=str(item.get("state", "")),
            )
            for item in itens
            if isinstance(item, dict)
        ]

    def obter_id_usuario_bot(self, nome_bot: str) -> str:
        """Obtém o ID numérico do usuário bot no GitHub para compor o e-mail noreply."""
        res = self._executor(["gh", "api", f"/users/{nome_bot}", "--jq", ".id"])
        if res.returncode != 0:
            return ""
        return res.stdout.strip()

    def obter_permissao_usuario(self, usuario: str) -> str:
        """Consulta a permissão efetiva (`admin`, `write`, `read`, `none`) na API REST."""
        res = self._executor(
            ["gh", "api", f"repos/{self._repositorio}/collaborators/{usuario}/permission"]
        )
        if res.returncode != 0:
            if "404" in res.stderr:
                return "none"
            raise ErroClienteGhIntegrador(
                f"Falha ao consultar permissão de @{usuario}: {res.stderr.strip()}"
            )
        dados = json.loads(res.stdout)
        return str(dados.get("permission", "none"))

    def obter_estado_merge_pr(self, numero_pr: int) -> EstadoMergePullRequest:
        """Consulta `state`, `mergeable` e `mergeStateStatus` da Pull Request."""
        res = self._executor(
            [
                "gh",
                "pr",
                "view",
                str(numero_pr),
                "--repo",
                self._repositorio,
                "--json",
                "state,mergeable,mergeStateStatus",
            ]
        )
        if res.returncode != 0 or not res.stdout.strip():
            return EstadoMergePullRequest(
                mergeable="UNKNOWN",
                merge_state_status="UNKNOWN",
                estado="UNKNOWN",
            )
        dados = json.loads(res.stdout)
        return EstadoMergePullRequest(
            mergeable=str(dados.get("mergeable", "UNKNOWN")),
            merge_state_status=str(dados.get("mergeStateStatus", "UNKNOWN")),
            estado=str(dados.get("state", "UNKNOWN")).upper(),
        )

    def realizar_merge_pr(self, numero_pr: int) -> bool:
        """Executa `gh pr merge --merge --delete-branch` e retorna True em caso de sucesso."""
        res = self._executor(
            [
                "gh",
                "pr",
                "merge",
                str(numero_pr),
                "--repo",
                self._repositorio,
                "--merge",
                "--delete-branch",
            ]
        )
        return res.returncode == 0

    def comentar_pr(self, numero_pr: int, corpo: str) -> None:
        """Publica um comentário na Pull Request via GitHub CLI (`gh pr comment`)."""
        res = self._executor(
            [
                "gh",
                "pr",
                "comment",
                str(numero_pr),
                "--repo",
                self._repositorio,
                "--body",
                corpo,
            ]
        )
        if res.returncode != 0:
            raise ErroClienteGhIntegrador(
                f"Falha ao comentar na PR #{numero_pr}: {res.stderr.strip()}"
            )


def _registrar_github_output(caminho: Path | None, chave: str, valor: str) -> None:
    if caminho is not None:
        with open(caminho, "a", encoding="utf-8") as arq:
            arq.write(f"{chave}={valor}\n")


def comando_aprovacao_em_linha_propria(corpo_comentario: str) -> bool:
    """Retorna True somente se alguma linha isolada contiver `/approve` ou `/aprovar`."""
    return any(_PADRAO_COMANDO_APROVACAO.match(linha) for linha in corpo_comentario.splitlines())


def validar_gatilho_integracao(
    *,
    evento: str,
    autor: str,
    corpo_comentario: str,
    numero_pr: int,
    cliente_gh: InterfaceClienteGhIntegrador,
    caminho_github_output: Path | None = None,
) -> int:
    """
    Valida se o evento (`issue_comment` ou `pull_request_review`) deve acionar a integração:
    exige comando `/approve` ou `/aprovar` em linha própria (para comentários), permissão
    efetiva de escrita (`admin` ou `write`) na API do GitHub e Pull Request aberta e não rascunho.

    Exporta `autorizado`, `branch`, `base_branch` e `pr_number` no `GITHUB_OUTPUT` quando
    autorizado. Retorna `0` em autorização ou no-op limpo (comentário comum, usuário sem
    permissão ou PR já `CLOSED`/`MERGED`) e `CODIGO_SAIDA_RECUSA_VALIDACAO` (`10`) para `Draft`.
    """
    if evento == "issue_comment" and not comando_aprovacao_em_linha_propria(corpo_comentario):
        print("Comentário ignorado: não contém `/approve` ou `/aprovar` em linha própria.")
        _registrar_github_output(caminho_github_output, "autorizado", "false")
        return 0

    permissao = cliente_gh.obter_permissao_usuario(autor)
    if permissao.strip().lower() not in {"admin", "write"}:
        print(f"Gatilho recusado: @{autor} possui permissão '{permissao}' (exigido admin/write).")
        _registrar_github_output(caminho_github_output, "autorizado", "false")
        return 0

    info = cliente_gh.obter_info_pr(numero_pr)
    if info.estado != "OPEN":
        print(
            f"Gatilho ignorado: PR #{numero_pr} já está em estado '{info.estado}' "
            "(não está aberta)."
        )
        if evento == "issue_comment":
            if info.estado == "MERGED":
                mensagem_pr = (
                    f"@{autor}, este Pull Request já foi integrado (`MERGED`). "
                    "Nenhuma ação foi executada."
                )
            else:
                mensagem_pr = (
                    f"@{autor}, este Pull Request já está fechado (`{info.estado}`) e não pode "
                    "ser integrado automaticamente. Se ele foi fechado após o merge da branch "
                    "base, reabra-o apontando para a branch base correta ou abra um novo "
                    "Pull Request."
                )
            cliente_gh.comentar_pr(numero_pr, mensagem_pr)
        _registrar_github_output(caminho_github_output, "autorizado", "false")
        return 0

    if info.rascunho:
        print(
            f"❌ ERRO: PR #{numero_pr} está em modo rascunho (Draft). "
            "Marque como pronta para revisão antes de aprovar."
        )
        _registrar_github_output(caminho_github_output, "autorizado", "false")
        return CODIGO_SAIDA_RECUSA_VALIDACAO

    print(
        f"Gatilho autorizado para @{autor} na PR #{numero_pr} "
        f"(permissão='{permissao}', evento='{evento}')."
    )
    _registrar_github_output(caminho_github_output, "autorizado", "true")
    _registrar_github_output(caminho_github_output, "branch", info.branch_head)
    _registrar_github_output(caminho_github_output, "base_branch", info.branch_base)
    _registrar_github_output(caminho_github_output, "pr_number", str(info.numero))
    return 0


def obter_pastas_alteradas_pr(
    branch_base: str,
    diretorio_repo: Path,
    *,
    ref_head: str = "HEAD",
    prefixo: str = "database",
    profundidade_max: int = 2,
    sem_blobs: bool = False,
    caminho_github_output: Path | None = None,
) -> list[str]:
    """
    Calcula localmente as pastas alteradas sob `prefixo` via diff Git de 3 pontos
    (`origin/<branch_base>...<ref_head>`) com `--no-renames -z`, agrupadas na profundidade
    `profundidade_max` (ignorando arquivos soltos com profundidade inferior).
    """
    cmd_fetch = ["git", "fetch", "--no-tags"]
    if sem_blobs:
        cmd_fetch.append("--filter=blob:none")
    cmd_fetch.extend(
        [
            "origin",
            f"+refs/heads/{branch_base}:refs/remotes/origin/{branch_base}",
        ]
    )
    subprocess.run(cmd_fetch, cwd=diretorio_repo, check=True)

    prefixo_limpo = prefixo.strip("/")
    res_diff = subprocess.run(
        [
            "git",
            "-c",
            "core.quotepath=false",
            "diff",
            "--name-only",
            "--no-renames",
            "-z",
            f"origin/{branch_base}...{ref_head}",
            "--",
            prefixo_limpo,
        ],
        cwd=diretorio_repo,
        capture_output=True,
        check=True,
    )

    pastas: set[str] = set()
    for caminho in res_diff.stdout.decode("utf-8").split("\0"):
        if not caminho:
            continue
        partes_dir = PurePosixPath(caminho).parts[:-1]
        if len(partes_dir) >= profundidade_max:
            pastas.add("/".join(partes_dir[:profundidade_max]))

    pastas_ordenadas = sorted(pastas)
    _registrar_github_output(
        caminho_github_output,
        "any_changed",
        "true" if pastas_ordenadas else "false",
    )
    _registrar_github_output(
        caminho_github_output,
        "all_changed_files",
        " ".join(pastas_ordenadas),
    )
    return pastas_ordenadas


def aguardar_e_validar_checks_pr(
    numero_pr: int,
    cliente_gh: InterfaceClienteGhIntegrador,
    *,
    max_tentativas: int = 72,
    intervalo_segundos: float = 10.0,
    funcao_espera: Callable[[float], None] = time.sleep,
    caminho_github_output: Path | None = None,
    nome_check_ignorado: str = "integrate",
) -> int:
    """
    Aguarda a conclusão de todas as checagens ativas do PR (exceto `nome_check_ignorado`),
    abortando imediatamente (fail-fast) em caso de falha ou cancelamento.
    """
    if numero_pr <= 0:
        _registrar_github_output(caminho_github_output, "codigo_saida", "2")
        return 2

    print(f"Aguardando e validando todas as checagens ativas do PR #{numero_pr}...")

    for tentativa in range(1, max_tentativas + 1):
        todos_checks = cliente_gh.listar_checks_pr(numero_pr)
        checks = [c for c in todos_checks if c.nome != nome_check_ignorado]

        if not checks:
            print(
                f"Tentativa {tentativa}/{max_tentativas}: Nenhuma checagem encontrada ainda. "
                f"Aguardando {int(intervalo_segundos)}s..."
            )
            funcao_espera(intervalo_segundos)
            continue

        falhas = [c for c in checks if c.bucket in ("fail", "cancel")]
        if falhas:
            print(f"❌ ERRO: Checagens com falha ou canceladas detectadas no PR #{numero_pr}:")
            for c in falhas:
                print(f"  - {c.nome} (bucket={c.bucket}, state={c.state})")
            print("Abortando execução do integrador (fail-fast).")
            _registrar_github_output(
                caminho_github_output, "codigo_saida", str(CODIGO_SAIDA_RECUSA_VALIDACAO)
            )
            return CODIGO_SAIDA_RECUSA_VALIDACAO

        pendentes = [c for c in checks if c.bucket == "pending"]
        if not pendentes:
            print(f"✅ Todas as checagens ativas ({len(checks)}) foram concluídas com sucesso!")
            for c in checks:
                print(f" - {c.nome}: {c.bucket} ({c.state})")
            _registrar_github_output(caminho_github_output, "codigo_saida", "0")
            return 0

        print(
            f"Tentativa {tentativa}/{max_tentativas}: Aguardando checagens pendentes no PR #{numero_pr}:"
        )
        for c in pendentes:
            print(f"  - {c.nome} (pendente)")
        funcao_espera(intervalo_segundos)

    print(f"❌ ERRO: Tempo limite esgotado aguardando checagens do PR #{numero_pr}.")
    _registrar_github_output(
        caminho_github_output, "codigo_saida", str(CODIGO_SAIDA_RECUSA_VALIDACAO)
    )
    return CODIGO_SAIDA_RECUSA_VALIDACAO


def configurar_identidade_git_bot(
    app_slug: str,
    cliente_gh: InterfaceClienteGhIntegrador,
    diretorio_repo: Path,
) -> tuple[str, str]:
    """Configura `user.name` e `user.email` no repositório Git local com a identidade DCO do bot."""
    nome_bot = f"{app_slug}[bot]"
    id_bot = cliente_gh.obter_id_usuario_bot(nome_bot)
    if id_bot:
        email_bot = f"{id_bot}+{nome_bot}@users.noreply.github.com"
    else:
        email_bot = f"{nome_bot}@users.noreply.github.com"

    subprocess.run(["git", "config", "user.name", nome_bot], cwd=diretorio_repo, check=True)
    subprocess.run(["git", "config", "user.email", email_bot], cwd=diretorio_repo, check=True)
    return nome_bot, email_bot


def _atualizar_submodulos_se_presentes(diretorio_repo: Path) -> None:
    if (diretorio_repo / ".gitmodules").is_file():
        subprocess.run(
            ["git", "submodule", "update", "--init", "--recursive"],
            cwd=diretorio_repo,
            check=True,
        )


def sincronizar_branch_com_base(
    branch_base: str,
    diretorio_repo: Path,
) -> int:
    """
    Faz `git fetch origin <branch_base>` e mescla `origin/<branch_base>` na árvore atual,
    resolvendo conflitos em `generated/` (via base) e conflitos de quebra de linha final (EOF).
    """
    print(f"Sincronizando a branch do PR com origin/{branch_base}...")
    subprocess.run(
        ["git", "fetch", "origin", branch_base],
        cwd=diretorio_repo,
        check=True,
    )

    res_merge = subprocess.run(
        ["git", "merge", "--no-commit", "--no-ff", f"origin/{branch_base}"],
        cwd=diretorio_repo,
        check=False,
    )
    if res_merge.returncode == 0:
        _atualizar_submodulos_se_presentes(diretorio_repo)
        return 0

    print(f"Verificando conflitos de merge com origin/{branch_base}...")
    conflitos = (
        subprocess.check_output(
            ["git", "diff", "--name-only", "--diff-filter=U"],
            cwd=diretorio_repo,
            text=True,
        )
        .strip()
        .splitlines()
    )

    for arq in conflitos:
        if arq.startswith("generated/"):
            res_theirs = subprocess.run(
                ["git", "checkout", "--theirs", "--", arq],
                cwd=diretorio_repo,
                capture_output=True,
                check=False,
            )
            if res_theirs.returncode == 0:
                subprocess.run(["git", "add", "--", arq], cwd=diretorio_repo, check=True)
            else:
                subprocess.run(["git", "rm", "-f", "--", arq], cwd=diretorio_repo, check=True)
            print(f"Conflito em artefato gerado resolvido via base: {arq}")
        else:
            caminhos_tmp: list[Path] = []
            estagio_ausente = False
            for estagio, sufixo in [
                ("1", ".merge_base"),
                ("2", ".merge_ours"),
                ("3", ".merge_theirs"),
            ]:
                res_show = subprocess.run(
                    ["git", "show", f":{estagio}:{arq}"],
                    cwd=diretorio_repo,
                    capture_output=True,
                    check=False,
                )
                if res_show.returncode != 0:
                    estagio_ausente = True
                    break
                blob = res_show.stdout
                if not blob.endswith(b"\n"):
                    blob += b"\n"
                caminho_tmp = diretorio_repo / sufixo
                caminho_tmp.write_bytes(blob)
                caminhos_tmp.append(caminho_tmp)

            if estagio_ausente:
                for caminho_tmp in caminhos_tmp:
                    caminho_tmp.unlink(missing_ok=True)
                continue

            res_mf = subprocess.run(
                [
                    "git",
                    "merge-file",
                    "-p",
                    str(caminhos_tmp[1]),
                    str(caminhos_tmp[0]),
                    str(caminhos_tmp[2]),
                ],
                cwd=diretorio_repo,
                capture_output=True,
                check=False,
            )
            for caminho_tmp in caminhos_tmp:
                caminho_tmp.unlink(missing_ok=True)

            if res_mf.returncode == 0:
                (diretorio_repo / arq).write_bytes(res_mf.stdout)
                subprocess.run(["git", "add", "--", arq], cwd=diretorio_repo, check=True)
                print(
                    f"Conflito de quebra de linha final (EOF) resolvido automaticamente em: {arq}"
                )

    restantes = (
        subprocess.check_output(
            ["git", "diff", "--name-only", "--diff-filter=U"],
            cwd=diretorio_repo,
            text=True,
        )
        .strip()
        .splitlines()
    )
    if restantes:
        print(f"❌ ERRO: Conflitos reais não resolvidos automaticamente: {restantes}")
        return CODIGO_SAIDA_RECUSA_VALIDACAO

    _atualizar_submodulos_se_presentes(diretorio_repo)
    return 0


def commitar_e_enviar_alteracoes(
    diretorio_repo: Path,
    mensagem_commit: str = "chore: compilação automática para deploy [skip ci]",
) -> bool:
    """Adiciona `generated/` e `database/`, realiza commit assinado (`-s`) e faz `git push`."""
    subprocess.run(
        ["git", "add", "generated/", "database/"],
        cwd=diretorio_repo,
        check=True,
    )
    res_commit = subprocess.run(
        ["git", "commit", "-s", "-m", mensagem_commit],
        cwd=diretorio_repo,
        check=False,
    )
    if res_commit.returncode != 0:
        print("Nenhuma alteração para commitar")
        return False

    subprocess.run(["git", "push"], cwd=diretorio_repo, check=True)
    return True


def aguardar_check_dco(
    numero_pr: int,
    cliente_gh: InterfaceClienteGhIntegrador,
    *,
    max_tentativas: int = 15,
    intervalo_segundos: float = 3.0,
    espera_inicial_segundos: float = 3.0,
    funcao_espera: Callable[[float], None] = time.sleep,
) -> int:
    """Aguarda e verifica se o status check `DCO` da Pull Request foi aprovado."""
    print(f"Verificando o status check do DCO para o PR #{numero_pr}...")
    funcao_espera(espera_inicial_segundos)

    for tentativa in range(1, max_tentativas + 1):
        checks = cliente_gh.listar_checks_pr(numero_pr)
        check_dco = next((c for c in checks if c.nome == "DCO"), None)
        status_str = f"{check_dco.bucket}|{check_dco.state}" if check_dco else ""
        print(f"Tentativa {tentativa} de {max_tentativas} - Status DCO: '{status_str}'")

        if check_dco is not None:
            if check_dco.bucket == "pass" or check_dco.state == "SUCCESS":
                print("✅ Check do DCO aprovado com sucesso!")
                return 0
            if check_dco.bucket in ("fail", "cancel") or check_dco.state in (
                "FAILURE",
                "ACTION_REQUIRED",
            ):
                print(
                    f"❌ ERRO: O status check do DCO falhou para o PR #{numero_pr}. Merge bloqueado."
                )
                return CODIGO_SAIDA_RECUSA_VALIDACAO

        print("Aguardando o processamento do check DCO...")
        funcao_espera(intervalo_segundos)

    print(
        f"❌ ERRO: Tempo limite esgotado aguardando aprovação do check DCO para o PR #{numero_pr}."
    )
    return CODIGO_SAIDA_RECUSA_VALIDACAO


def executar_deploy_generated_padrao(
    pastas_alteradas: list[str],
    diretorio_repo: Path,
) -> None:
    """Invoca `scripts/deploy_generated.py --target ...` no diretório do repositório."""
    subprocess.run(
        [sys.executable, "scripts/deploy_generated.py", "--target", *pastas_alteradas],
        cwd=diretorio_repo,
        check=True,
    )


def executar_deploy_parceiros_padrao(diretorio_repo: Path) -> None:
    """Invoca `scripts/deploy_generated.py --apenas-parceiros` no diretório do repositório."""
    subprocess.run(
        [sys.executable, "scripts/deploy_generated.py", "--apenas-parceiros"],
        cwd=diretorio_repo,
        check=True,
    )


def realizar_merge_com_ressincronizacao(
    numero_pr: int,
    branch_base: str,
    cliente_gh: InterfaceClienteGhIntegrador,
    diretorio_repo: Path,
    *,
    pastas_alteradas: list[str] | None = None,
    parceiros_alterados: bool = False,
    compilador_deploy: Callable[[list[str], Path], None] = executar_deploy_generated_padrao,
    compilador_parceiros: Callable[[Path], None] = executar_deploy_parceiros_padrao,
    max_tentativas: int = 10,
    intervalo_segundos: float = 4.0,
    espera_inicial_segundos: float = 3.0,
    funcao_espera: Callable[[float], None] = time.sleep,
) -> int:
    """
    Executa o merge da Pull Request com loop de tentativas e ressincronização automática
    caso `mergeable == 'CONFLICTING'` (por avanço concorrente de `origin/<branch_base>`).
    """
    print(f"Aguardando o GitHub processar o estado de merge do PR #{numero_pr} após o push...")
    funcao_espera(espera_inicial_segundos)

    ultimo_estado: EstadoMergePullRequest | None = None
    for tentativa in range(1, max_tentativas + 1):
        estado = cliente_gh.obter_estado_merge_pr(numero_pr)
        ultimo_estado = estado
        print(
            f"Tentativa {tentativa} de {max_tentativas} - Estado do PR: "
            f"state={estado.estado}, mergeable={estado.mergeable}, "
            f"status={estado.merge_state_status}"
        )

        if estado.estado == "MERGED":
            print(f"✅ PR #{numero_pr} já foi mergeada. Encerrando de forma idempotente.")
            return 0

        if estado.estado == "CLOSED":
            print(f"❌ PR #{numero_pr} foi fechada antes do merge. Abortando integração.")
            return CODIGO_SAIDA_RECUSA_VALIDACAO

        if estado.mergeable == "CONFLICTING":
            print(
                f"⚠️ Conflito detectado com origin/{branch_base} "
                "(outro PR pode ter sido integrado concorrentemente). Ressincronizando..."
            )
            codigo_sync = sincronizar_branch_com_base(branch_base, diretorio_repo)
            if codigo_sync != 0:
                return codigo_sync
            if pastas_alteradas:
                compilador_deploy(pastas_alteradas, diretorio_repo)
            if parceiros_alterados:
                compilador_parceiros(diretorio_repo)
            commitar_e_enviar_alteracoes(
                diretorio_repo,
                mensagem_commit="chore: ressincronizar e recompilar para deploy [skip ci]",
            )
            funcao_espera(intervalo_segundos)

        if cliente_gh.realizar_merge_pr(numero_pr):
            print("Merge realizado com sucesso!")
            return 0

        print("Aguardando o GitHub finalizar a análise de mergeabilidade...")
        funcao_espera(intervalo_segundos)

    print(
        "Falha ao realizar o merge após várias tentativas. "
        "Pode haver um conflito real ou bloqueio de branch protection."
    )
    if ultimo_estado is not None and ultimo_estado.mergeable == "CONFLICTING":
        return CODIGO_SAIDA_RECUSA_VALIDACAO
    return 1


def executar_cli(
    argv: list[str] | None = None,
    *,
    cliente_gh: InterfaceClienteGhIntegrador | None = None,
    diretorio_repo: Path | None = None,
    funcao_espera: Callable[[float], None] = time.sleep,
    compilador_deploy: Callable[[list[str], Path], None] = executar_deploy_generated_padrao,
    compilador_parceiros: Callable[[Path], None] = executar_deploy_parceiros_padrao,
    streams_saida: tuple[object, ...] | None = None,
) -> int:
    """Ponto de entrada CLI do integrador de Pull Requests."""
    for stream in (sys.stdout, sys.stderr) if streams_saida is None else streams_saida:
        getattr(stream, "reconfigure", lambda **_kw: None)(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Integrador automatizado de Pull Requests Aresta.")
    subparsers = parser.add_subparsers(dest="subcomando", required=True)

    p_gatilho = subparsers.add_parser("validar-gatilho")
    p_gatilho.add_argument("--evento", required=True)
    p_gatilho.add_argument("--autor", required=True)
    p_gatilho.add_argument("--corpo", default="")
    p_gatilho.add_argument("--pr", type=int, required=True)
    p_gatilho.add_argument("--repo", type=str, required=True)
    p_gatilho.add_argument("--github-output", type=str, default=None)

    p_arquivos = subparsers.add_parser("arquivos-alterados")
    p_arquivos.add_argument("--base-branch", type=str, required=True)
    p_arquivos.add_argument("--head-ref", type=str, default="HEAD")
    p_arquivos.add_argument("--diretorio-repo", type=str, default=None)
    p_arquivos.add_argument("--prefixo", type=str, default="database")
    p_arquivos.add_argument("--profundidade-max", type=int, default=2)
    p_arquivos.add_argument("--sem-blobs", action="store_true")
    p_arquivos.add_argument("--github-output", type=str, default=None)

    p_checks = subparsers.add_parser("validar-checks")
    p_checks.add_argument("--pr", type=int, default=0)
    p_checks.add_argument("--repo", type=str, required=True)
    p_checks.add_argument("--github-output", type=str, default=None)

    p_sync = subparsers.add_parser("sincronizar-base")
    p_sync.add_argument("--base-branch", type=str, required=True)
    p_sync.add_argument("--app-slug", type=str, required=True)
    p_sync.add_argument("--repo", type=str, required=True)

    p_commit = subparsers.add_parser("commitar-e-enviar")
    p_commit.add_argument("--app-slug", type=str, required=True)
    p_commit.add_argument("--repo", type=str, required=True)

    p_dco = subparsers.add_parser("verificar-dco")
    p_dco.add_argument("--pr", type=int, required=True)
    p_dco.add_argument("--repo", type=str, required=True)

    p_merge = subparsers.add_parser("realizar-merge")
    p_merge.add_argument("--pr", type=int, required=True)
    p_merge.add_argument("--repo", type=str, required=True)
    p_merge.add_argument("--base-branch", type=str, required=True)
    p_merge.add_argument("--pastas", nargs="*", default=[])
    p_merge.add_argument("--parceiros-alterados", action="store_true")

    args = parser.parse_args(argv)
    repo_dir = diretorio_repo or _RAIZ_REPOSITORIO

    if args.subcomando == "arquivos-alterados":
        caminho_out = Path(args.github_output) if args.github_output else None
        dir_alvo = Path(args.diretorio_repo) if args.diretorio_repo else repo_dir
        obter_pastas_alteradas_pr(
            args.base_branch,
            dir_alvo,
            ref_head=args.head_ref,
            prefixo=args.prefixo,
            profundidade_max=args.profundidade_max,
            sem_blobs=args.sem_blobs,
            caminho_github_output=caminho_out,
        )
        return 0

    gh_inst = cliente_gh or ClienteGhIntegrador(repositorio=args.repo)

    if args.subcomando == "validar-gatilho":
        caminho_out = Path(args.github_output) if args.github_output else None
        return validar_gatilho_integracao(
            evento=args.evento,
            autor=args.autor,
            corpo_comentario=args.corpo,
            numero_pr=args.pr,
            cliente_gh=gh_inst,
            caminho_github_output=caminho_out,
        )

    if args.subcomando == "validar-checks":
        caminho_out = Path(args.github_output) if args.github_output else None
        return aguardar_e_validar_checks_pr(
            args.pr,
            gh_inst,
            funcao_espera=funcao_espera,
            caminho_github_output=caminho_out,
        )

    if args.subcomando == "sincronizar-base":
        configurar_identidade_git_bot(args.app_slug, gh_inst, repo_dir)
        return sincronizar_branch_com_base(args.base_branch, repo_dir)

    if args.subcomando == "commitar-e-enviar":
        configurar_identidade_git_bot(args.app_slug, gh_inst, repo_dir)
        commitar_e_enviar_alteracoes(repo_dir)
        return 0

    if args.subcomando == "verificar-dco":
        return aguardar_check_dco(args.pr, gh_inst, funcao_espera=funcao_espera)

    return realizar_merge_com_ressincronizacao(
        args.pr,
        args.base_branch,
        gh_inst,
        repo_dir,
        pastas_alteradas=[p for p in args.pastas if p],
        parceiros_alterados=bool(args.parceiros_alterados),
        compilador_deploy=compilador_deploy,
        compilador_parceiros=compilador_parceiros,
        funcao_espera=funcao_espera,
    )


if __name__ == "__main__":  # pragma: no cover
    sys.exit(executar_cli())
