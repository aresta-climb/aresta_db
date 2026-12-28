# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import contextlib
import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import pygit2

from editor.core.cliente_commits_github import (
    ClienteCommitsGithubHttp,
    ClienteCommitsGithubProtocolo,
    ErroConsultaCommitsGithub,
    descobrir_commit_pai_schema_compativel,
)
from editor.core.instancia_unica import trava_arquivo_operacao
from editor.core.registro_log import obter_logger
from editor.core.telemetria import registrar_breadcrumb_submissao, reportar_erro
from scripts.migrador import obter_versao_migracao_nomes


class ErroSincronizacaoGit(Exception):
    """Exceção levantada em caso de falha de conexão, transporte ou sincronização com Git."""

    pass


@dataclass(frozen=True)
class ResultadoCompatibilidadeBase:
    """Resultado determinístico do alinhamento de schema da branch local `main` do `base_repo`."""

    compativel: bool
    origem: str
    versao_editor: int
    versao_repo: int
    commit_sha: str
    tag_utilizada: str | None = None


def _tratar_erro_git(e: pygit2.GitError) -> ErroSincronizacaoGit:
    """Traduz exceções pygit2.GitError, tratando especificamente a mensagem opaca 'no error'."""
    msg = str(e).strip()
    if msg.lower() == "no error" or "no error" in msg.lower():
        return ErroSincronizacaoGit(
            "Tempo limite esgotado ou falha de conexão segura (SSL) ao conectar com o GitHub."
        )
    return ErroSincronizacaoGit(f"Erro no Git ao sincronizar: {msg}")


def _obter_versao_migracao_arvore_commit(repo: pygit2.Repository, commit: pygit2.Commit) -> int:
    """Inspeciona `migracoes/` diretamente na árvore Git de `commit` sem alterar o working tree."""
    if "migracoes" not in commit.tree:
        return 0
    obj_mig = cast(pygit2.Tree, repo[commit.tree["migracoes"].id])
    return obter_versao_migracao_nomes(entrada.name for entrada in obj_mig if entrada.name)


def _posicionar_main_no_commit(repo: pygit2.Repository, commit: pygit2.Commit) -> None:
    """Atualiza (ou cria) `refs/heads/main` apontando para `commit` e aplica checkout forçado LF."""
    repo.config["core.autocrlf"] = False
    if "main" not in repo.branches.local:
        branch_local = repo.branches.local.create("main", commit)
    else:
        branch_local = repo.branches.local["main"]
        branch_local.set_target(commit.id)
    repo.checkout(branch_local, strategy=pygit2.GIT_CHECKOUT_FORCE)


def _eh_url_http(url: str | None) -> bool:
    return bool(url and url.startswith(("http://", "https://")))


class GerenciadorSincronizacao:
    """
    Gerencia operações Git (clone, fetch, reset e compatibilidade de schema) usando pygit2.
    """

    def __init__(
        self, caminho_repo: Path, token: str | None = None, url_upstream: str | None = None
    ) -> None:
        self.caminho_repo: Path = caminho_repo
        self.token: str | None = token
        self.url_upstream: str | None = url_upstream

    @contextlib.contextmanager
    def _trava_operacao(self) -> Iterator[None]:
        caminho_lock = self.caminho_repo.parent / f".{self.caminho_repo.name}_git.lock"
        with trava_arquivo_operacao(caminho_lock, timeout_s=60.0):
            yield

    def criar_callbacks_remotos(
        self, progresso_callback: Callable[[float], None] | None = None
    ) -> pygit2.RemoteCallbacks:
        """
        Cria os callbacks do pygit2 com suporte a autenticação e progresso.
        """

        class ChamadasGit(pygit2.RemoteCallbacks):
            def __init__(
                self, token: str | None, p_callback: Callable[[float], None] | None
            ) -> None:
                super().__init__()
                self.token: str | None = token
                self.p_callback: Callable[[float], None] | None = p_callback

            def credentials(
                self, url: str, username_from_url: str | None, allowed_types: int
            ) -> Any:
                if self.token:
                    return pygit2.UserPass(self.token, "x-oauth-basic")
                raise pygit2.Passthrough()

            def transfer_progress(self, stats: Any) -> None:
                if self.p_callback:
                    if getattr(stats, "total_objects", 0) > 0:
                        percentual = (stats.received_objects / stats.total_objects) * 100
                        self.p_callback(percentual)

        return ChamadasGit(self.token, progresso_callback)

    def clonar(
        self,
        url_repositorio: str,
        progresso_callback: Callable[[float], None] | None = None,
        *,
        fazer_checkout: bool = True,
    ) -> None:
        """
        Clona um repositório para o caminho especificado garantindo suporte a caminhos longos
        (`core.longpaths`) e preservação de LF (`core.autocrlf = False`).
        """
        with self._trava_operacao():
            callbacks = self.criar_callbacks_remotos(progresso_callback)

            repo = pygit2.init_repository(str(self.caminho_repo), False)
            repo.config["core.longpaths"] = True
            repo.config["core.autocrlf"] = False

            remote = repo.remotes.create("origin", url_repositorio)
            try:
                if _eh_url_http(url_repositorio):
                    remote.fetch(callbacks=callbacks, depth=1)
                else:
                    remote.fetch(callbacks=callbacks)
            except pygit2.GitError as e:
                raise _tratar_erro_git(e) from e

            branch_remota = repo.branches.remote.get("origin/main")
            if not branch_remota:
                branch_remota = repo.branches.remote.get("origin/master")

            if not branch_remota:
                raise RuntimeError(
                    f"Não foi possível encontrar a branch main ou master no repositório {url_repositorio}"
                )

            if fazer_checkout:
                nome_local = branch_remota.branch_name.replace("origin/", "")
                branch_local = repo.branches.local.create(
                    nome_local, cast(pygit2.Commit, repo[branch_remota.target])
                )
                repo.checkout(branch_local)

    def obter_url_clone(self, repositorio_base: str = "aresta-climb/aresta_db") -> str:
        """
        Retorna a URL oficial do repositório base público, respeitando override explícito ou ARESTA_GIT_UPSTREAM_URL.
        """
        if self.url_upstream:
            return self.url_upstream
        if repositorio_base == "aresta-climb/aresta_db":
            override_env = os.environ.get("ARESTA_GIT_UPSTREAM_URL", "").strip()
            if override_env:
                return override_env
        return f"https://github.com/{repositorio_base}.git"

    def configurar_remotes(self, url_upstream: str | None = None) -> None:
        """
        Garante que o repositório local possui exclusivamente o remote oficial 'origin',
        removendo remotes legados ('upstream') ou efêmeros ('proxy').
        """
        with self._trava_operacao():
            url_alvo = url_upstream or self.obter_url_clone()
            repo = pygit2.Repository(str(self.caminho_repo))
            remotes_names = [r.name for r in repo.remotes]

            if "origin" not in remotes_names:
                repo.remotes.create("origin", url_alvo)
            else:
                repo.remotes.set_url("origin", url_alvo)

            for nome_obsoleto in ("upstream", "proxy"):
                if nome_obsoleto in remotes_names:
                    repo.remotes.delete(nome_obsoleto)

    def fazer_fetch(self, progresso_callback: Callable[[float], None] | None = None) -> None:
        """
        Faz fetch do remote oficial (origin).
        """
        with self._trava_operacao():
            repo = pygit2.Repository(str(self.caminho_repo))
            callbacks = self.criar_callbacks_remotos(progresso_callback)
            remote = repo.remotes["origin"]

            try:
                remote.fetch(callbacks=callbacks)
            except pygit2.GitError as e:
                raise _tratar_erro_git(e) from e

    def fazer_checkout_main_upstream(self) -> None:
        """
        Faz checkout da branch main a partir de origin/main de forma limpa.
        """
        with self._trava_operacao():
            repo = pygit2.Repository(str(self.caminho_repo))
            branch_remota = repo.branches.remote.get("origin/main")
            if not branch_remota:
                return
            _posicionar_main_no_commit(repo, cast(pygit2.Commit, repo[branch_remota.target]))

    def obter_sha_main_se_compativel(self, versao_editor: int) -> str | None:
        """
        Retorna o SHA atual de `refs/heads/main` no `base_repo` caso sua árvore `migracoes/`
        seja compatível (`<= versao_editor`), ou `None` caso contrário.
        """
        if not (self.caminho_repo / ".git").exists():
            return None
        with self._trava_operacao():
            repo = pygit2.Repository(str(self.caminho_repo))
            try:
                ref_main = repo.lookup_reference("refs/heads/main")
            except KeyError:
                return None
            commit_main = ref_main.peel(pygit2.Commit)
            if _obter_versao_migracao_arvore_commit(repo, commit_main) <= versao_editor:
                return str(commit_main.id)
            return None

    def _fazer_fetch_refspec(
        self,
        remote: Any,
        refspec: str,
        callbacks: pygit2.RemoteCallbacks,
    ) -> None:
        if _eh_url_http(remote.url):
            remote.fetch([refspec], callbacks=callbacks, depth=1)
        else:
            remote.fetch([refspec], callbacks=callbacks)

    def _tentar_resolver_por_tag_schema(
        self,
        repo: pygit2.Repository,
        versao_editor: int,
        callbacks: pygit2.RemoteCallbacks,
    ) -> tuple[pygit2.Commit, str] | None:
        nome_tag = f"schema-v{versao_editor}"
        ref_tag_nome = f"refs/tags/{nome_tag}"
        if "origin" in [r.name for r in repo.remotes]:
            remote = repo.remotes["origin"]
            with contextlib.suppress(pygit2.GitError):
                self._fazer_fetch_refspec(remote, f"+{ref_tag_nome}:{ref_tag_nome}", callbacks)

        try:
            ref_tag = repo.lookup_reference(ref_tag_nome)
        except KeyError:
            return None
        return ref_tag.peel(pygit2.Commit), nome_tag

    def _tentar_resolver_por_api_commits(
        self,
        repo: pygit2.Repository,
        versao_editor: int,
        cliente_commits_github: ClienteCommitsGithubProtocolo | None,
        callbacks: pygit2.RemoteCallbacks,
    ) -> pygit2.Commit | None:
        cliente = cliente_commits_github or ClienteCommitsGithubHttp()
        try:
            sha_pai = descobrir_commit_pai_schema_compativel(versao_editor, cliente)
        except ErroConsultaCommitsGithub as exc:
            reportar_erro(
                exc,
                etapa="api_commits_schema_fallback",
                mensagem="Falha ao consultar API de commits do GitHub para descoberta de schema compatível",
                contexto_extra={"versao_editor": versao_editor},
            )
            return None

        if not sha_pai:
            return None

        obj_local = repo.get(sha_pai)
        if isinstance(obj_local, pygit2.Commit):
            return obj_local

        remote = repo.remotes["origin"]
        try:
            self._fazer_fetch_refspec(
                remote,
                f"+{sha_pai}:refs/remotes/origin/schema-compat",
                callbacks,
            )
        except pygit2.GitError as exc:
            reportar_erro(
                exc,
                etapa="api_commits_schema_fallback",
                mensagem=f"Falha ao baixar commit pai compatível {sha_pai}",
                contexto_extra={"versao_editor": versao_editor, "sha_pai": sha_pai},
            )
            return None

        obj_baixado = repo.get(sha_pai)
        return obj_baixado if isinstance(obj_baixado, pygit2.Commit) else None

    def garantir_base_compativel(
        self,
        versao_editor: int,
        *,
        sha_anterior_compativel: str | None = None,
        cliente_commits_github: ClienteCommitsGithubProtocolo | None = None,
        progresso_callback: Callable[[float], None] | None = None,
        usar_origin: bool = True,
    ) -> ResultadoCompatibilidadeBase:
        """
        Garante que `refs/heads/main` no `base_repo` esteja posicionado em um commit cuja
        maior migração seja `<= versao_editor`, inspecionando `origin/main` antes de realizar
        checkout forçado (evitando checkout duplo e exposição a schemas futuros).
        """
        logger = obter_logger("sync")
        with self._trava_operacao():
            repo = pygit2.Repository(str(self.caminho_repo))
            callbacks = self.criar_callbacks_remotos(progresso_callback)

            commit_candidato: pygit2.Commit | None = None
            if usar_origin:
                branch_remota = repo.branches.remote.get("origin/main") or repo.branches.remote.get(
                    "origin/master"
                )
                if branch_remota is not None:
                    commit_candidato = cast(pygit2.Commit, repo[branch_remota.target])
            if commit_candidato is None:
                ref_main = repo.branches.local.get("main") or repo.branches.local.get("master")
                if ref_main is not None:
                    commit_candidato = ref_main.peel(pygit2.Commit)

            if commit_candidato is None:
                reportar_erro(
                    RuntimeError("Nenhuma referência base disponível no repositório local."),
                    etapa="sync_schema_base_incompativel",
                    origem="interna_editor",
                    contexto_extra={"versao_editor": versao_editor},
                )
                return ResultadoCompatibilidadeBase(
                    compativel=False,
                    origem="base_incompativel",
                    versao_editor=versao_editor,
                    versao_repo=0,
                    commit_sha="",
                )

            versao_repo = _obter_versao_migracao_arvore_commit(repo, commit_candidato)
            if versao_repo <= versao_editor:
                _posicionar_main_no_commit(repo, commit_candidato)
                return ResultadoCompatibilidadeBase(
                    compativel=True,
                    origem="main",
                    versao_editor=versao_editor,
                    versao_repo=versao_repo,
                    commit_sha=str(commit_candidato.id),
                )

            if usar_origin:
                resolvido_tag = self._tentar_resolver_por_tag_schema(repo, versao_editor, callbacks)
                if resolvido_tag is not None:
                    commit_tag, nome_tag = resolvido_tag
                    versao_tag = _obter_versao_migracao_arvore_commit(repo, commit_tag)
                    if versao_tag <= versao_editor:
                        _posicionar_main_no_commit(repo, commit_tag)
                        logger.info(
                            "Base sincronizada transparentemente na tag compatível %s (editor=%s, main=%s).",
                            nome_tag,
                            versao_editor,
                            versao_repo,
                        )
                        registrar_breadcrumb_submissao(
                            mensagem=f"Base compatível posicionada na tag {nome_tag}",
                            categoria="sync_schema_compativel",
                            dados={
                                "versao_editor": versao_editor,
                                "versao_repo": versao_repo,
                                "tag": nome_tag,
                            },
                        )
                        return ResultadoCompatibilidadeBase(
                            compativel=True,
                            origem="tag_schema",
                            versao_editor=versao_editor,
                            versao_repo=versao_repo,
                            commit_sha=str(commit_tag.id),
                            tag_utilizada=nome_tag,
                        )
                    reportar_erro(
                        RuntimeError(
                            f"Tag de compatibilidade '{nome_tag}' aponta para schema incompatível "
                            f"(migração {versao_tag} > editor {versao_editor})."
                        ),
                        etapa="tag_schema_invalida",
                        origem="interna_editor",
                        contexto_extra={
                            "versao_editor": versao_editor,
                            "versao_tag": versao_tag,
                            "tag": nome_tag,
                            "commit_tag": str(commit_tag.id),
                        },
                    )
                else:
                    reportar_erro(
                        RuntimeError(
                            f"Tag de compatibilidade 'schema-v{versao_editor}' ausente no remoto "
                            f"(main está na migração {versao_repo})."
                        ),
                        etapa="tag_schema_ausente",
                        origem="interna_editor",
                        contexto_extra={
                            "versao_editor": versao_editor,
                            "versao_repo": versao_repo,
                            "tag": f"schema-v{versao_editor}",
                        },
                    )

                commit_api = self._tentar_resolver_por_api_commits(
                    repo, versao_editor, cliente_commits_github, callbacks
                )
                if commit_api is not None:
                    versao_api = _obter_versao_migracao_arvore_commit(repo, commit_api)
                    if versao_api <= versao_editor:
                        _posicionar_main_no_commit(repo, commit_api)
                        return ResultadoCompatibilidadeBase(
                            compativel=True,
                            origem="api_commits_fallback",
                            versao_editor=versao_editor,
                            versao_repo=versao_repo,
                            commit_sha=str(commit_api.id),
                        )
                    reportar_erro(
                        RuntimeError(
                            f"Commit descoberto via API ({str(commit_api.id)[:8]}) ainda exige "
                            f"migração incompatível ({versao_api} > editor {versao_editor})."
                        ),
                        etapa="api_commits_schema_incompativel",
                        origem="interna_editor",
                        contexto_extra={
                            "versao_editor": versao_editor,
                            "versao_api": versao_api,
                            "commit_api": str(commit_api.id),
                        },
                    )

            if sha_anterior_compativel:
                obj_ant = repo.get(sha_anterior_compativel)
                if (
                    isinstance(obj_ant, pygit2.Commit)
                    and _obter_versao_migracao_arvore_commit(repo, obj_ant) <= versao_editor
                ):
                    _posicionar_main_no_commit(repo, obj_ant)
                    reportar_erro(
                        RuntimeError(
                            f"Mantida base local anterior compatível ({sha_anterior_compativel[:8]}) "
                            f"pois a main exige migração {versao_repo} (editor suporta {versao_editor})."
                        ),
                        etapa="sync_schema_base_local_preservada",
                        origem="externa_ambiental",
                        contexto_extra={
                            "versao_editor": versao_editor,
                            "versao_repo": versao_repo,
                            "sha_preservado": sha_anterior_compativel,
                        },
                    )
                    return ResultadoCompatibilidadeBase(
                        compativel=True,
                        origem="base_local_preservada",
                        versao_editor=versao_editor,
                        versao_repo=versao_repo,
                        commit_sha=str(obj_ant.id),
                    )

            reportar_erro(
                RuntimeError(
                    f"Nenhuma base local compatível disponível: a main está na migração {versao_repo}, "
                    f"mas este editor suporta até a migração {versao_editor}."
                ),
                etapa="sync_schema_base_incompativel",
                origem="interna_editor",
                contexto_extra={
                    "versao_editor": versao_editor,
                    "versao_repo": versao_repo,
                },
            )
            return ResultadoCompatibilidadeBase(
                compativel=False,
                origem="base_incompativel",
                versao_editor=versao_editor,
                versao_repo=versao_repo,
                commit_sha=str(commit_candidato.id),
            )

    def reset_hard(self) -> None:
        """
        Reseta o workspace local para o commit atual da branch HEAD.
        """
        with self._trava_operacao():
            repo = pygit2.Repository(str(self.caminho_repo))
            repo.reset(repo.head.target, cast(Any, pygit2.GIT_RESET_HARD))
