# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import contextlib
import filecmp
import os
import shutil
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, cast

import pygit2
import requests

from aresta_api.openapi.generated.python.colaboracao import (
    ROTA_CRIAR_PULL_REQUEST,
    ROTA_GIT_PROXY_BASE,
    RequisicaoCriarPullRequest,
)
from aresta_api.openapi.generated.python.colaboracao import (
    URL_SERVIDOR_PADRAO as _URL_SUPABASE_FALLBACK,
)
from editor.core.cliente_auth_supabase import ClienteAuthSupabase
from editor.core.gerenciador_sessao import SessaoUsuario
from editor.core.storage import GerenciadorCaminhos
from editor.core.telemetria import (
    capturar_falha_submissao,
    registrar_breadcrumb_submissao,
)
from scripts.migrador import (
    obter_ultima_versao_migracao,
    obter_versao_migracao_bytes_yaml,
)

_CHAVE_PUBLICA_FALLBACK = "sb_publishable_ZOrO8ix2EsWlSHEWrZr42A_JycWrAV3"

_URL_SUPABASE_PADRAO = (os.getenv("ARESTA_SUPABASE_URL") or "").strip() or _URL_SUPABASE_FALLBACK
_CHAVE_PUBLICA_PADRAO = (
    os.getenv("ARESTA_SUPABASE_PUBLISHABLE_KEY") or ""
).strip() or _CHAVE_PUBLICA_FALLBACK
_TEMPO_LIMITE_PR_PADRAO: int = 60


class ErroSubmissao(Exception):
    """Exceção levantada em falhas no processo de submissão de sugestões."""

    pass


class StatusSincronizacao(Enum):
    """Representa os possíveis estados do processo de sincronização remota."""

    ATUALIZADO = "atualizado"
    MESCLADO = "mesclado"
    CONFLITO = "conflito"
    SCHEMA_INCOMPATIVEL = "schema_incompativel"
    ERRO = "erro"


@dataclass
class ResultadoSincronizacao:
    """Representa o resultado da operação de sincronização remota de uma PR."""

    status: StatusSincronizacao
    mensagem: str = ""
    arquivos_conflito: list[str] = field(default_factory=list)
    commit_merge: str | None = None
    commit_base_sha_atualizado: str | None = None


@dataclass
class ResultadoSubmissao:
    """Representa o resultado da operação de submissão de sugestão."""

    sucesso: bool
    pr_number: int | None = None
    pr_url: str | None = None
    nome_branch: str = ""
    mensagem: str = ""
    sem_alteracoes: bool = False
    houve_auto_merge: bool = False
    commit_base_sha_atualizado: str | None = None


def gerar_nome_branch(id_croqui: str) -> str:
    """Gera nome único de branch no formato edicao-<id_croqui>-<uuid8>."""
    sufixo_unico = uuid.uuid4().hex[:8]
    return f"edicao-{id_croqui}-{sufixo_unico}"


def _extrair_id_croqui_da_branch(branch: str) -> str:
    """Extrai o id_croqui de uma branch com prefixo edicao-, sugestao- ou proposta-."""
    for prefixo in ("edicao-", "sugestao-", "proposta-"):
        if branch.startswith(prefixo):
            resto = branch[len(prefixo) :]
            partes = resto.rsplit("-", 1)
            return partes[0] if len(partes) == 2 else resto
    return branch


_EXTENSOES_TEXTO_NORMALIZAVEL = {".md", ".yaml", ".yml", ".json"}


def _arquivos_iguais(arq_a: Path, arq_b: Path) -> bool:
    """Compara dois arquivos, ignorando diferenças puras de CRLF vs LF em arquivos de texto."""
    if filecmp.cmp(arq_a, arq_b, shallow=False):
        return True
    if arq_a.suffix.lower() in _EXTENSOES_TEXTO_NORMALIZAVEL:
        try:
            texto_a = arq_a.read_bytes().decode("utf-8").replace("\r\n", "\n")
            texto_b = arq_b.read_bytes().decode("utf-8").replace("\r\n", "\n")
            return texto_a == texto_b
        except UnicodeDecodeError:
            return False
    return False


def _normalizar_bytes_arquivo(caminho: Path) -> bytes:
    """Lê os bytes de `caminho`, normalizando CRLF -> LF para arquivos textuais UTF-8."""
    bruto = caminho.read_bytes()
    if caminho.suffix.lower() in _EXTENSOES_TEXTO_NORMALIZAVEL:
        try:
            return bruto.decode("utf-8").replace("\r\n", "\n").encode("utf-8")
        except UnicodeDecodeError:
            return bruto
    return bruto


def _coletar_mapa_rascunho_disco(caminho_database_croqui: Path) -> dict[str, bytes]:
    """Lê todos os arquivos visíveis do rascunho em disco normalizados para comparação/Git."""
    if not caminho_database_croqui.is_dir():
        return {}
    resultado: dict[str, bytes] = {}
    for arq in sorted(caminho_database_croqui.rglob("*")):
        if not arq.is_file():
            continue
        rel = arq.relative_to(caminho_database_croqui)
        if any(parte.startswith(".") for parte in rel.parts):
            continue
        resultado[rel.as_posix()] = _normalizar_bytes_arquivo(arq)
    return resultado


def _extrair_mapa_subarvore(
    repo: pygit2.Repository,
    arvore: pygit2.Tree,
    prefixo: str = "",
) -> dict[str, bytes]:
    """Extrai recursivamente `{caminho_relativo: bytes}` de uma `pygit2.Tree`."""
    mapa: dict[str, bytes] = {}
    for entrada in arvore:
        rel = f"{prefixo}/{entrada.name}" if prefixo else str(entrada.name)
        obj = repo[entrada.id]
        if isinstance(obj, pygit2.Tree):
            mapa.update(_extrair_mapa_subarvore(repo, obj, rel))
        elif isinstance(obj, pygit2.Blob):
            mapa[rel] = obj.data
    return mapa


def _extrair_mapa_subarvore_croqui(
    repo: pygit2.Repository,
    arvore: pygit2.Tree,
    id_croqui: str,
) -> dict[str, bytes]:
    """Extrai `{rel_posix: bytes}` da pasta `database/<id_croqui>` em `arvore`."""
    chave = f"database/{id_croqui}"
    try:
        entrada = arvore[chave]
    except KeyError:
        return {}
    return _extrair_mapa_subarvore(repo, cast(pygit2.Tree, repo[entrada.id]))


def _montar_arvore_com_rascunho(
    repo: pygit2.Repository,
    arvore_base: pygit2.Tree,
    caminho_database_croqui: Path,
    id_croqui: str,
) -> pygit2.Tree:
    """
    Constrói uma `pygit2.Tree` em memória partindo de `arvore_base` e substituindo
    estritamente `database/<id_croqui>/` pelo conteúdo atual de `caminho_database_croqui`.
    """
    idx = pygit2.Index()
    idx.read_tree(arvore_base)
    prefixo = f"database/{id_croqui}/"
    caminhos_remover = [entry.path for entry in idx if str(entry.path).startswith(prefixo)]
    for caminho_antigo in caminhos_remover:
        idx.remove(caminho_antigo)

    mapa_rascunho = _coletar_mapa_rascunho_disco(caminho_database_croqui)
    for rel_posix, conteudo in mapa_rascunho.items():
        blob_oid = repo.create_blob(conteudo)
        idx.add(pygit2.IndexEntry(f"{prefixo}{rel_posix}", blob_oid, pygit2.enums.FileMode.BLOB))

    tree_oid = idx.write_tree(repo)
    return cast(pygit2.Tree, repo[tree_oid])


def _aplicar_delta_arvore_no_rascunho(
    repo: pygit2.Repository,
    arvore_destino: pygit2.Tree,
    id_croqui: str,
    caminho_database_croqui: Path,
) -> bool:
    """
    Grava em `caminho_database_croqui` exclusivamente os arquivos adicionados, modificados
    ou removidos em relação à subárvore `database/<id_croqui>/` de `arvore_destino`.
    Retorna True se houve alteração efetiva em disco.
    """
    mapa_alvo = _extrair_mapa_subarvore_croqui(repo, arvore_destino, id_croqui)
    mapa_atual = _coletar_mapa_rascunho_disco(caminho_database_croqui)
    caminho_database_croqui.mkdir(parents=True, exist_ok=True)
    alterou = False

    for rel_posix, conteudo_novo in mapa_alvo.items():
        if mapa_atual.get(rel_posix) != conteudo_novo:
            destino = caminho_database_croqui / rel_posix
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(conteudo_novo)
            alterou = True

    for rel_posix in mapa_atual:
        if rel_posix not in mapa_alvo:
            alvo_remover = caminho_database_croqui / rel_posix
            alvo_remover.unlink(missing_ok=True)
            alterou = True

    if alterou:
        for pasta in sorted(
            (p for p in caminho_database_croqui.rglob("*") if p.is_dir()),
            key=lambda p: len(p.parts),
            reverse=True,
        ):
            if not any(pasta.iterdir()):
                pasta.rmdir()

    return alterou


def _obter_versao_migracao_arvore_croqui(
    repo: pygit2.Repository,
    arvore: pygit2.Tree,
    id_croqui: str,
) -> int:
    """Lê `ultima_migracao` de `database/<id_croqui>/croqui.yaml` diretamente na árvore Git."""
    caminho_yaml = f"database/{id_croqui}/croqui.yaml"
    try:
        entrada = arvore[caminho_yaml]
    except KeyError:
        return 0
    blob = cast(pygit2.Blob, repo[entrada.id])
    return obter_versao_migracao_bytes_yaml(
        blob.data.decode("utf-8"),
        origem=caminho_yaml,
    )


def _extrair_arquivos_conflito(idx: pygit2.Index) -> list[str]:
    """Extrai a lista ordenada e deduplicada de arquivos em conflito em um `pygit2.Index`."""
    assert idx.conflicts is not None
    arquivos: list[str] = []
    for tupla in idx.conflicts:
        for entry in tupla:
            if entry is not None and entry.path and entry.path not in arquivos:
                arquivos.append(entry.path)
    return arquivos


def _pai_pertence_linhagem_main(repo: pygit2.Repository, commit_pai: pygit2.Commit) -> bool:
    """
    Retorna True somente se `commit_pai` for igual ou ancestral comprovado de `refs/heads/main`
    ou `refs/remotes/origin/main`, ou corresponder ao commit de uma tag `schema-v*`.
    Opera *fail-closed* em clones rasos sem histórico suficiente.
    """
    for ref_nome in ("refs/heads/main", "refs/remotes/origin/main"):
        try:
            ref = repo.lookup_reference(ref_nome)
            commit_ref = ref.peel(pygit2.Commit)
        except (KeyError, ValueError):
            continue
        if commit_ref.id == commit_pai.id:
            return True
        if repo.descendant_of(commit_ref.id, commit_pai.id):
            return True

    for ref_nome in repo.references:
        if not ref_nome.startswith("refs/tags/schema-v"):
            continue
        with contextlib.suppress(KeyError, ValueError, pygit2.GitError):
            commit_tag = repo.lookup_reference(ref_nome).peel(pygit2.Commit)
            if commit_tag.id == commit_pai.id:
                return True

    return False


@dataclass(frozen=True)
class _PreparacaoSubmissao:
    """Resultado interno da preparação de commit antes do push e da mutação do rascunho."""

    nome_branch: str
    commit_para_push: pygit2.Commit | None
    criou_novo_commit: bool = False
    oid_ref_anterior: pygit2.Oid | None = None
    arvore_delta_rascunho: pygit2.Tree | None = None
    commit_base_sha_atualizado: str | None = None


def _branch_local_a_frente_do_remoto(
    repo: pygit2.Repository, nome_branch: str, commit_tip_pr: pygit2.Commit
) -> bool:
    """Retorna True se `commit_tip_pr` contém commits locais ainda não enviados para `origin/<branch>`."""
    ref_remota_nome = f"refs/remotes/origin/{nome_branch}"
    try:
        commit_remoto = repo.lookup_reference(ref_remota_nome).peel(pygit2.Commit)
    except (KeyError, ValueError):
        return False
    return commit_remoto.id != commit_tip_pr.id and repo.descendant_of(
        commit_tip_pr.id, commit_remoto.id
    )


def _obter_oid_ref_local(repo: pygit2.Repository, nome_branch: str) -> pygit2.Oid | None:
    """Retorna o OID atual de `refs/heads/<nome_branch>`, ou None se a ref ainda não existir."""
    try:
        return repo.lookup_reference(f"refs/heads/{nome_branch}").peel(pygit2.Commit).id
    except (KeyError, ValueError):
        return None


def _restaurar_ref_local(
    repo: pygit2.Repository, nome_branch: str, oid_anterior: pygit2.Oid | None
) -> None:
    """Restaura `refs/heads/<nome_branch>` ao estado anterior em caso de falha no push."""
    ref_nome = f"refs/heads/{nome_branch}"
    if oid_anterior is not None:
        repo.create_reference(ref_nome, oid_anterior, force=True)
    else:
        with contextlib.suppress(KeyError):
            repo.lookup_reference(ref_nome).delete()


def _atualizar_commit_base_sha_rascunho(caminho_database_croqui: Path, novo_sha: str) -> None:
    """Atualiza `commit_base_sha` em `croqui_experimental.yaml` caso o arquivo exista no workspace."""
    yaml_meta = caminho_database_croqui.parent / "croqui_experimental.yaml"
    if yaml_meta.is_file():
        from editor.core.workspace import ExperimentalWorkspace

        ExperimentalWorkspace(caminho_database_croqui.parent).atualizar_commit_base_sha(novo_sha)


class ServicoSubmissao:
    """
    Biblioteca pura para empacotamento, auto-merge 3-way em memória, commit assinado com pygit2,
    push via Git Proxy, formalização de Pull Requests e sincronização segura no Aresta DB.
    """

    def __init__(
        self,
        caminho_repo_base: Path | None = None,
        url_supabase: str | None = None,
        chave_publica: str | None = None,
        cliente_auth: ClienteAuthSupabase | None = None,
        tempo_limite_requisicao: float = _TEMPO_LIMITE_PR_PADRAO,
        url_git_proxy: str | None = None,
        *,
        executor_push_remote: Callable[[pygit2.Remote, list[str], pygit2.RemoteCallbacks], None]
        | None = None,
    ) -> None:
        self.caminho_repo_base: Path = (
            caminho_repo_base or GerenciadorCaminhos().obter_caminho_base_repo()
        )
        url = (url_supabase or "").strip()
        if not url.startswith("http://") and not url.startswith("https://"):
            url = _URL_SUPABASE_PADRAO
        self.url_supabase: str = url.rstrip("/")
        chave = (chave_publica or "").strip() or _CHAVE_PUBLICA_PADRAO
        self.chave_publica: str = chave
        self.cliente_auth: ClienteAuthSupabase = cliente_auth or ClienteAuthSupabase(
            url_supabase=self.url_supabase, chave_publica=self.chave_publica
        )
        self.tempo_limite_requisicao: float = tempo_limite_requisicao
        self.url_git_proxy: str | None = url_git_proxy
        self._executor_push_remote: (
            Callable[[pygit2.Remote, list[str], pygit2.RemoteCallbacks], None] | None
        ) = executor_push_remote

    def sincronizar_arquivos_croqui(self, origem: Path, destino_repo: Path, id_croqui: str) -> Path:
        """
        Espelha estritamente os arquivos da pasta do croqui experimental
        para database/<id_croqui>/ no repositório base local.
        """
        destino_croqui = destino_repo / "database" / id_croqui
        self._espelhar_diretorio(origem, destino_croqui)
        return destino_croqui

    def _espelhar_diretorio(self, origem: Path, destino: Path) -> None:
        """Sincroniza recursivamente o conteúdo de origem para destino."""
        destino.mkdir(parents=True, exist_ok=True)

        for item in origem.iterdir():
            destino_item = destino / item.name
            if item.is_dir():
                self._espelhar_diretorio(item, destino_item)
            else:
                if not destino_item.exists() or not _arquivos_iguais(item, destino_item):
                    shutil.copy2(item, destino_item)

        for item in destino.iterdir():
            origem_item = origem / item.name
            if not origem_item.exists():
                if item.is_dir():
                    shutil.rmtree(item)
                else:
                    item.unlink()

    def obter_arquivos_modificados(
        self, caminho_database_croqui: Path, id_croqui: str
    ) -> list[str]:
        """
        Calcula a lista de arquivos modificados, adicionados ou removidos
        entre a pasta de trabalho do croqui e o repositório base oficial.
        """
        if not caminho_database_croqui or not caminho_database_croqui.is_dir():
            return []

        caminho_base_croqui = self.caminho_repo_base / "database" / id_croqui
        modificados: list[str] = []

        arquivos_origem = {
            f.relative_to(caminho_database_croqui).as_posix(): f
            for f in caminho_database_croqui.rglob("*")
            if f.is_file()
            and not f.name.startswith(".")
            and not any(p.startswith(".") for p in f.relative_to(caminho_database_croqui).parts)
        }

        if not caminho_base_croqui.is_dir():
            return sorted(arquivos_origem.keys())

        arquivos_base = {
            f.relative_to(caminho_base_croqui).as_posix(): f
            for f in caminho_base_croqui.rglob("*")
            if f.is_file()
            and not f.name.startswith(".")
            and not any(p.startswith(".") for p in f.relative_to(caminho_base_croqui).parts)
        }

        for rel_path, arquivo_origem in arquivos_origem.items():
            if rel_path not in arquivos_base:
                modificados.append(rel_path)
            else:
                arquivo_base = arquivos_base[rel_path]
                if not _arquivos_iguais(arquivo_origem, arquivo_base):
                    modificados.append(rel_path)

        for rel_path in arquivos_base:
            if rel_path not in arquivos_origem:
                modificados.append(rel_path)

        return sorted(modificados)

    def criar_commit_sugestao(
        self,
        repo: pygit2.Repository,
        nome_branch: str,
        id_croqui: str,
        titulo: str,
        descricao: str,
        sessao: SessaoUsuario,
    ) -> pygit2.Commit | None:
        """
        Realiza staging dos arquivos em database/<id_croqui>/ e cria o commit assinado.
        Retorna o Commit criado ou None se não houver modificações reais na árvore.
        """
        head_commit = cast(pygit2.Commit, repo.head.peel())
        caminho_relativo = f"database/{id_croqui}"
        index = repo.index

        index.read_tree(head_commit.tree_id)
        index.add_all([caminho_relativo])
        index.write()

        tree_id = index.write_tree()
        if tree_id == head_commit.tree_id:
            return None

        autor = pygit2.Signature(sessao.nome_completo, sessao.email)
        mensagem_commit = (
            f"edicao({id_croqui}): {titulo}\n\n"
            f"{descricao}\n\n"
            f"Signed-off-by: {sessao.nome_completo} <{sessao.email}>"
        )

        commit_oid = repo.create_commit(
            f"refs/heads/{nome_branch}",
            autor,
            autor,
            mensagem_commit,
            tree_id,
            [head_commit.id],
        )
        return cast(pygit2.Commit, repo[commit_oid])

    def _obter_callbacks_push(
        self, jwt: str, callback_progresso: Callable[[float], None] | None = None
    ) -> pygit2.RemoteCallbacks:
        """Configura credenciais HTTP e callback de progresso para o push."""

        class CallbacksProxy(pygit2.RemoteCallbacks):
            def __init__(self, token_jwt: str, prog_cb: Callable[[float], None] | None) -> None:
                super().__init__()
                self.token_jwt: str = token_jwt
                self.prog_cb: Callable[[float], None] | None = prog_cb
                self._tentativas: int = 0
                self.erros_referencia: dict[str, str] = {}

            def credentials(
                self, url: str, username_from_url: str | None, allowed_types: int
            ) -> Any:
                if self._tentativas >= 3:
                    return None
                self._tentativas += 1
                return pygit2.UserPass("bearer", self.token_jwt)

            def transfer_progress(self, stats: Any) -> None:
                if self.prog_cb and getattr(stats, "total_objects", 0) > 0:
                    percentual = (stats.received_objects / stats.total_objects) * 100
                    self.prog_cb(percentual)

            def push_update_reference(self, refname: str, message: str | None) -> None:
                if message is not None:
                    self.erros_referencia[refname] = message

        return CallbacksProxy(jwt, callback_progresso)

    def fazer_push_proxy(
        self,
        repo: pygit2.Repository,
        nome_branch: str,
        jwt: str,
        callback_progresso: Callable[[float], None] | None = None,
    ) -> None:
        """Configura o remote efêmero proxy e realiza o push via Git Smart HTTP."""
        url_proxy = self.url_git_proxy or f"{self.url_supabase}{ROTA_GIT_PROXY_BASE}"

        try:
            _ = repo.remotes["proxy"]
            repo.remotes.set_url("proxy", url_proxy)
            remote = repo.remotes["proxy"]
        except (KeyError, ValueError):
            remote = repo.remotes.create("proxy", url_proxy)

        callbacks = self._obter_callbacks_push(jwt, callback_progresso)
        id_croqui_extraido = _extrair_id_croqui_da_branch(nome_branch)
        try:
            refspecs = [f"refs/heads/{nome_branch}"]
            if self._executor_push_remote is not None:
                self._executor_push_remote(remote, refspecs, callbacks)
            else:
                remote.push(refspecs, callbacks=callbacks)
            erros_ref = getattr(callbacks, "erros_referencia", None)
            if isinstance(erros_ref, dict) and erros_ref:
                detalhes = "; ".join(f"{ref}: {motivo}" for ref, motivo in erros_ref.items())
                raise pygit2.GitError(f"Recusa ao atualizar referência remota ({detalhes})")
        except Exception as e:
            msg = str(e)
            contexto = {"url_proxy": url_proxy, "branch": nome_branch}
            if (
                "too many redirects" in msg.lower()
                or "authentication" in msg.lower()
                or "auth schemes" in msg.lower()
                or "credential does not implement" in msg.lower()
            ):
                capturar_falha_submissao(
                    erro=e,
                    id_croqui=id_croqui_extraido,
                    etapa="push_proxy",
                    categoria="autenticacao",
                    contexto_extra=contexto,
                )
                raise ErroSubmissao(
                    f"Falha na autenticação com o Git Proxy (sessão inválida ou expirada):\n{e}"
                )
            capturar_falha_submissao(
                erro=e,
                id_croqui=id_croqui_extraido,
                etapa="push_proxy",
                categoria="git_proxy",
                contexto_extra=contexto,
            )
            raise ErroSubmissao(f"Falha ao enviar proposta de mudança para o Git Proxy:\n{e}")

    def _executar_push_git(
        self,
        nome_branch: str,
        jwt: str,
        repo: pygit2.Repository,
        callback_progresso: Callable[[float], None] | None = None,
    ) -> None:
        """Método auxiliar encapsulado para o comando de push do Git."""
        self.fazer_push_proxy(repo, nome_branch, jwt, callback_progresso)

    def solicitar_abertura_pr(
        self,
        jwt: str,
        branch: str,
        titulo: str,
        descricao: str,
        token_usuario_github: str | None = None,
        tempo_limite: float | None = None,
    ) -> dict[str, Any]:
        """Dispara a criação/registro da Pull Request via Edge Function create-pr."""
        url_endpoint = f"{self.url_supabase}{ROTA_CRIAR_PULL_REQUEST}"
        cabecalhos = {
            "Authorization": f"Bearer {jwt}",
            "apikey": self.chave_publica,
            "Content-Type": "application/json",
        }
        payload: RequisicaoCriarPullRequest = {
            "branch": branch,
            "title": titulo,
            "description": descricao,
        }
        if token_usuario_github:
            payload["token_usuario_github"] = token_usuario_github

        id_croqui_extraido = _extrair_id_croqui_da_branch(branch)
        timeout_efetivo = tempo_limite if tempo_limite is not None else self.tempo_limite_requisicao

        try:
            resposta = requests.post(
                url_endpoint, json=payload, headers=cabecalhos, timeout=timeout_efetivo
            )
        except Exception as e:
            contexto = {"url_endpoint": url_endpoint, "branch": branch, "titulo": titulo}
            categoria = (
                "rede"
                if isinstance(e, (requests.ConnectionError, requests.Timeout))
                else "github_api"
            )
            capturar_falha_submissao(
                erro=e,
                id_croqui=id_croqui_extraido,
                etapa="abertura_pr",
                categoria=categoria,
                contexto_extra=contexto,
            )
            raise ErroSubmissao(f"Falha na comunicação com o servidor ao abrir Pull Request:\n{e}")

        if resposta.status_code != 200:
            msg = resposta.text
            arquivos_invalidos = None
            try:
                corpo_json = resposta.json()
                msg = corpo_json.get("erro", msg)
                arquivos_invalidos = corpo_json.get("arquivos_invalidos")
                if isinstance(arquivos_invalidos, list):
                    if len(arquivos_invalidos) > 0:
                        itens = "\n".join(f"• {arq}" for arq in arquivos_invalidos)
                        msg = f"{msg}\n\nArquivos fora do escopo permitidos:\n{itens}"
                    else:
                        msg = f"{msg}\n\n(Nenhum arquivo modificado foi detectado pelo servidor na branch)."
            except Exception as exc_json:
                from editor.core.registro_log import obter_logger

                obter_logger("servico_submissao").warning(
                    "Corpo de erro HTTP não-JSON ao criar PR: %s", exc_json
                )
            erro_http = ErroSubmissao(
                f"Erro ao formalizar proposta de mudança no GitHub ({resposta.status_code}):\n{msg}"
            )
            contexto_erro: dict[str, Any] = {
                "url_endpoint": url_endpoint,
                "branch": branch,
                "codigo_status_http": resposta.status_code,
                "resposta_servidor": msg,
            }
            if arquivos_invalidos is not None:
                contexto_erro["arquivos_invalidos"] = arquivos_invalidos
            capturar_falha_submissao(
                erro=erro_http,
                id_croqui=id_croqui_extraido,
                etapa="abertura_pr",
                categoria="github_api",
                contexto_extra=contexto_erro,
            )
            raise erro_http

        try:
            dados = resposta.json()
        except Exception as e:
            erro_json = ErroSubmissao(f"Resposta inválida do servidor ao abrir Pull Request:\n{e}")
            contexto_json: dict[str, Any] = {
                "url_endpoint": url_endpoint,
                "branch": branch,
                "resposta_texto": resposta.text,
            }
            capturar_falha_submissao(
                erro=erro_json,
                id_croqui=id_croqui_extraido,
                etapa="abertura_pr",
                categoria="github_api",
                contexto_extra=contexto_json,
            )
            raise erro_json

        pr_number = dados.get("pr_number") or dados.get("numero_pr")
        pr_url = dados.get("pr_url") or dados.get("url_pr")

        return {
            "pr_number": pr_number,
            "pr_url": pr_url,
            "numero_pr": pr_number,
            "url_pr": pr_url,
        }

    def _obter_commit_base(self, repo: pygit2.Repository) -> pygit2.Commit:
        """
        Exige estritamente a referência local canônica `refs/heads/main` posicionada pela
        sincronização compatível de schema, sem fallback para `origin/main` ou `HEAD`.
        """
        try:
            ref = repo.lookup_reference("refs/heads/main")
            return ref.peel(pygit2.Commit)
        except Exception as exc:
            raise ErroSubmissao(
                "Não foi possível determinar o commit base em 'refs/heads/main' do repositório."
            ) from exc

    def _resolver_commit_por_sha_com_fetch(
        self,
        repo: pygit2.Repository,
        sha: str,
        id_croqui: str,
    ) -> pygit2.Commit:
        """Resolve `sha` localmente ou realiza fetch raso explícito em `origin`, falhando com Sentry se indisponível."""
        obj = repo.get(sha)
        if isinstance(obj, pygit2.Commit):
            return obj

        try:
            remote = repo.remotes["origin"]
            refspec = f"+{sha}:refs/remotes/origin/base-merge-temp"
            if remote.url and remote.url.startswith(("http://", "https://")):
                remote.fetch([refspec], depth=1)
            else:
                remote.fetch([refspec])
            obj_baixado = repo.get(sha)
            if not isinstance(obj_baixado, pygit2.Commit):
                raise ErroSubmissao(f"Commit base '{sha}' não encontrado após fetch em origin.")
            return obj_baixado
        except Exception as exc:
            capturar_falha_submissao(
                erro=exc,
                id_croqui=id_croqui,
                etapa="fetch_commit_base_auto_merge",
                categoria="git_local",
                contexto_extra={"commit_base_sha": sha},
            )
            if isinstance(exc, ErroSubmissao):
                raise
            raise ErroSubmissao(
                f"Não foi possível baixar o commit base original ({sha[:8]}) para mesclar com segurança:\n{exc}"
            ) from exc

    def _resolver_tip_pr_existente(
        self,
        repo: pygit2.Repository,
        nome_branch: str,
    ) -> pygit2.Commit:
        """
        Resolve o commit mais recente da branch de uma PR existente a partir da ponta remota
        sincronizada (`refs/remotes/origin/<branch>`) ou da branch local existente, sem jamais
        recriar silenciosamente a branch a partir da `main`.
        """
        ref_remota_nome = f"refs/remotes/origin/{nome_branch}"
        ref_local_nome = f"refs/heads/{nome_branch}"

        commit_remoto: pygit2.Commit | None = None
        with contextlib.suppress(KeyError, ValueError):
            commit_remoto = repo.lookup_reference(ref_remota_nome).peel(pygit2.Commit)

        commit_local: pygit2.Commit | None = None
        with contextlib.suppress(KeyError, ValueError):
            commit_local = repo.lookup_reference(ref_local_nome).peel(pygit2.Commit)

        if commit_remoto is None and commit_local is None:
            if "origin" in [r.name for r in repo.remotes]:
                remote = repo.remotes["origin"]
                with contextlib.suppress(pygit2.GitError):
                    remote.fetch([f"+refs/heads/{nome_branch}:{ref_remota_nome}"])
                with contextlib.suppress(KeyError, ValueError):
                    commit_remoto = repo.lookup_reference(ref_remota_nome).peel(pygit2.Commit)

        if commit_local is not None and commit_remoto is not None:
            if commit_remoto.id == commit_local.id or repo.descendant_of(
                commit_local.id, commit_remoto.id
            ):
                return commit_local
            if repo.descendant_of(commit_remoto.id, commit_local.id):
                repo.create_reference(ref_local_nome, commit_remoto.id, force=True)
                return commit_remoto
            return commit_local

        if commit_remoto is not None:
            repo.create_reference(ref_local_nome, commit_remoto.id, force=True)
            return commit_remoto

        if commit_local is not None:
            return commit_local

        raise ErroSubmissao(
            f"Não foi possível localizar a branch remota ou local '{nome_branch}' da Pull Request existente."
        )

    def _criar_commit_na_branch(
        self,
        repo: pygit2.Repository,
        *,
        nome_branch: str,
        id_croqui: str,
        titulo: str,
        descricao: str,
        sessao: SessaoUsuario,
        tree_id: pygit2.Oid,
        pais: list[pygit2.Oid],
    ) -> pygit2.Commit:
        autor = pygit2.Signature(sessao.nome_completo, sessao.email)
        mensagem_commit = (
            f"edicao({id_croqui}): {titulo}\n\n"
            f"{descricao}\n\n"
            f"Signed-off-by: {sessao.nome_completo} <{sessao.email}>"
        )
        commit_oid = repo.create_commit(
            None,
            autor,
            autor,
            mensagem_commit,
            tree_id,
            pais,
        )
        repo.create_reference(f"refs/heads/{nome_branch}", commit_oid, force=True)
        return cast(pygit2.Commit, repo[commit_oid])

    def _preparar_commit_com_auto_merge(
        self,
        *,
        repo: pygit2.Repository,
        caminho_database_croqui: Path,
        id_croqui: str,
        titulo: str,
        descricao: str,
        sessao: SessaoUsuario,
        commit_base_sha: str | None,
        branch_existente: str | None,
    ) -> _PreparacaoSubmissao:
        """
        Prepara a branch e o commit de submissão em memória com auto-merge 3-way quando
        `commit_base_sha` divergir de `refs/heads/main`, sem mutar o rascunho em disco antes
        da confirmação de push e abertura da PR.
        """
        commit_head = self._obter_commit_base(repo)
        eh_pr_existente = bool(
            branch_existente and branch_existente.startswith(("edicao-", "sugestao-", "proposta-"))
        )
        if eh_pr_existente:
            assert branch_existente is not None
            nome_branch = branch_existente
            commit_tip_pr: pygit2.Commit | None = self._resolver_tip_pr_existente(repo, nome_branch)
        else:
            nome_branch = gerar_nome_branch(id_croqui)
            commit_tip_pr = None

        oid_ref_anterior = _obter_oid_ref_local(repo, nome_branch)
        sha_base_limpo = (commit_base_sha or "").strip()
        croqui_existe_em_head = f"database/{id_croqui}" in commit_head.tree

        def _sem_novo_commit() -> _PreparacaoSubmissao:
            if commit_tip_pr is not None and _branch_local_a_frente_do_remoto(
                repo, nome_branch, commit_tip_pr
            ):
                return _PreparacaoSubmissao(
                    nome_branch=nome_branch,
                    commit_para_push=commit_tip_pr,
                    criou_novo_commit=False,
                    oid_ref_anterior=oid_ref_anterior,
                )
            return _PreparacaoSubmissao(nome_branch=nome_branch, commit_para_push=None)

        # Casos triviais: sem commit_base_sha, já na HEAD compatível ou croqui novo do zero
        if not sha_base_limpo or sha_base_limpo == str(commit_head.id) or not croqui_existe_em_head:
            commit_pai = commit_tip_pr if commit_tip_pr is not None else commit_head
            tree_novo = _montar_arvore_com_rascunho(
                repo, commit_pai.tree, caminho_database_croqui, id_croqui
            )
            if tree_novo.id == commit_pai.tree.id:
                return _sem_novo_commit()
            commit_criado = self._criar_commit_na_branch(
                repo,
                nome_branch=nome_branch,
                id_croqui=id_croqui,
                titulo=titulo,
                descricao=descricao,
                sessao=sessao,
                tree_id=tree_novo.id,
                pais=[commit_pai.id],
            )
            sha_atualizado = str(commit_head.id) if not eh_pr_existente else None
            return _PreparacaoSubmissao(
                nome_branch=nome_branch,
                commit_para_push=commit_criado,
                criou_novo_commit=True,
                oid_ref_anterior=oid_ref_anterior,
                commit_base_sha_atualizado=sha_atualizado,
            )

        # Caso 3-way auto-merge em memória: Base vs Local vs Head compatível
        commit_base = self._resolver_commit_por_sha_com_fetch(repo, sha_base_limpo, id_croqui)
        tree_local = _montar_arvore_com_rascunho(
            repo, commit_base.tree, caminho_database_croqui, id_croqui
        )
        if not eh_pr_existente and tree_local.id == commit_base.tree.id:
            return _PreparacaoSubmissao(nome_branch=nome_branch, commit_para_push=None)

        idx_merge = repo.merge_trees(commit_base.tree, tree_local, commit_head.tree)
        if idx_merge.conflicts is None:
            tree_final_oid = idx_merge.write_tree(repo)
            tree_final = cast(pygit2.Tree, repo[tree_final_oid])

            if commit_tip_pr is not None:
                if tree_final.id == commit_tip_pr.tree.id:
                    return _sem_novo_commit()
                ja_ancestral = commit_tip_pr.id == commit_head.id or repo.descendant_of(
                    commit_tip_pr.id, commit_head.id
                )
                pais = [commit_tip_pr.id] if ja_ancestral else [commit_tip_pr.id, commit_head.id]
            else:
                if tree_final.id == commit_head.tree.id:
                    return _PreparacaoSubmissao(nome_branch=nome_branch, commit_para_push=None)
                pais = [commit_head.id]

            commit_criado = self._criar_commit_na_branch(
                repo,
                nome_branch=nome_branch,
                id_croqui=id_croqui,
                titulo=titulo,
                descricao=descricao,
                sessao=sessao,
                tree_id=tree_final.id,
                pais=pais,
            )
            return _PreparacaoSubmissao(
                nome_branch=nome_branch,
                commit_para_push=commit_criado,
                criou_novo_commit=True,
                oid_ref_anterior=oid_ref_anterior,
                arvore_delta_rascunho=tree_final,
                commit_base_sha_atualizado=str(commit_head.id),
            )

        # Conflito detectado: descarta idx_merge sem tocar no rascunho local e ancora em commit_base / tip
        if commit_tip_pr is not None:
            tree_sobre_tip = _montar_arvore_com_rascunho(
                repo, commit_tip_pr.tree, caminho_database_croqui, id_croqui
            )
            if tree_sobre_tip.id == commit_tip_pr.tree.id:
                return _sem_novo_commit()
            commit_criado = self._criar_commit_na_branch(
                repo,
                nome_branch=nome_branch,
                id_croqui=id_croqui,
                titulo=titulo,
                descricao=descricao,
                sessao=sessao,
                tree_id=tree_sobre_tip.id,
                pais=[commit_tip_pr.id],
            )
            return _PreparacaoSubmissao(
                nome_branch=nome_branch,
                commit_para_push=commit_criado,
                criou_novo_commit=True,
                oid_ref_anterior=oid_ref_anterior,
            )

        commit_criado = self._criar_commit_na_branch(
            repo,
            nome_branch=nome_branch,
            id_croqui=id_croqui,
            titulo=titulo,
            descricao=descricao,
            sessao=sessao,
            tree_id=tree_local.id,
            pais=[commit_base.id],
        )
        return _PreparacaoSubmissao(
            nome_branch=nome_branch,
            commit_para_push=commit_criado,
            criou_novo_commit=True,
            oid_ref_anterior=oid_ref_anterior,
        )

    def submeter_sugestao(
        self,
        caminho_database_croqui: Path,
        id_croqui: str,
        titulo: str,
        descricao: str,
        sessao: SessaoUsuario,
        branch_existente: str | None = None,
        callback_progresso: Callable[[int, str], None] | None = None,
        commit_base_sha: str | None = None,
    ) -> ResultadoSubmissao:
        """
        Orquestra o fluxo fim-a-fim de submissão:
        1. Validação/Renovação preventiva de sessão
        2. Preparação em memória com auto-merge 3-way ancorado em `commit_base_sha`
        3. Commit assinado DCO na branch da proposta
        4. Push para o Git Proxy
        5. Abertura ou confirmação de PR
        """

        def reportar(porcentagem: int, mensagem: str) -> None:
            registrar_breadcrumb_submissao(
                mensagem=mensagem,
                categoria="submissao_pr",
                dados={
                    "id_croqui": id_croqui,
                    "porcentagem": porcentagem,
                    "branch": branch_existente or "",
                },
            )
            if callback_progresso:
                callback_progresso(porcentagem, mensagem)

        reportar(10, "Verificando autenticação...")
        jwt_ativo = sessao.jwt_supabase
        try:
            self.cliente_auth.obter_usuario_atual(jwt_ativo)
        except Exception:
            try:
                novos_tokens = self.cliente_auth.renovar_sessao(sessao.token_atualizacao)
                jwt_ativo = novos_tokens["access_token"]
                sessao.jwt_supabase = jwt_ativo
                sessao.token_atualizacao = novos_tokens.get(
                    "refresh_token", sessao.token_atualizacao
                )
            except Exception as e:
                capturar_falha_submissao(
                    erro=e,
                    id_croqui=id_croqui,
                    etapa="verificacao_auth",
                    categoria="autenticacao",
                    contexto_extra={"id_croqui": id_croqui},
                )
                raise ErroSubmissao(
                    f"Sessão expirada. Por favor, salve seu croqui e entre novamente no aplicativo:\n{e}"
                )

        reportar(25, "Preparando repositório e mesclagem segura...")
        try:
            repo = pygit2.Repository(str(self.caminho_repo_base))
            preparacao = self._preparar_commit_com_auto_merge(
                repo=repo,
                caminho_database_croqui=caminho_database_croqui,
                id_croqui=id_croqui,
                titulo=titulo,
                descricao=descricao,
                sessao=sessao,
                commit_base_sha=commit_base_sha,
                branch_existente=branch_existente,
            )
        except ErroSubmissao:
            raise
        except Exception as e:
            capturar_falha_submissao(
                erro=e,
                id_croqui=id_croqui,
                etapa="commit_local",
                categoria="git_local",
                contexto_extra={
                    "id_croqui": id_croqui,
                    "caminho_repo": str(self.caminho_repo_base),
                },
            )
            raise ErroSubmissao(f"Falha ao preparar repositório e gerar commit assinado:\n{e}")

        nome_branch = preparacao.nome_branch
        commit = preparacao.commit_para_push
        if commit is None:
            return ResultadoSubmissao(
                sucesso=True,
                nome_branch=nome_branch,
                mensagem="Nenhuma alteração foi detectada no croqui.",
                sem_alteracoes=True,
            )

        reportar(80, "Enviando alterações através do Git Proxy...")
        try:
            self._executar_push_git(nome_branch, jwt_ativo, repo)
        except Exception:
            if preparacao.criou_novo_commit:
                _restaurar_ref_local(repo, nome_branch, preparacao.oid_ref_anterior)
            raise

        repo.create_reference(f"refs/remotes/origin/{nome_branch}", commit.id, force=True)

        reportar(90, "Registrando Pull Request...")
        dados_pr = self.solicitar_abertura_pr(
            jwt=jwt_ativo,
            branch=nome_branch,
            titulo=titulo,
            descricao=descricao,
            token_usuario_github=sessao.token_github,
        )

        houve_auto_merge = False
        if preparacao.arvore_delta_rascunho is not None:
            houve_auto_merge = _aplicar_delta_arvore_no_rascunho(
                repo, preparacao.arvore_delta_rascunho, id_croqui, caminho_database_croqui
            )
        if preparacao.commit_base_sha_atualizado:
            _atualizar_commit_base_sha_rascunho(
                caminho_database_croqui, preparacao.commit_base_sha_atualizado
            )

        reportar(100, "Proposta de mudança enviada com sucesso!")
        return ResultadoSubmissao(
            sucesso=True,
            pr_number=dados_pr.get("pr_number"),
            pr_url=dados_pr.get("pr_url"),
            nome_branch=nome_branch,
            mensagem="Proposta de mudança publicada com sucesso!",
            houve_auto_merge=houve_auto_merge,
            commit_base_sha_atualizado=preparacao.commit_base_sha_atualizado,
        )

    def verificar_atualizacoes_remotas_pr(
        self,
        id_croqui: str,
        nome_branch: str,
        nome_remote: str = "origin",
        callbacks: pygit2.RemoteCallbacks | None = None,
    ) -> tuple[bool, str | None]:
        """
        Executa fetch da branch remota e compara com a referência local.
        Retorna (tem_atualizacoes, id_commit_remoto).
        """
        _ = id_croqui
        repo = pygit2.Repository(str(self.caminho_repo_base))
        try:
            remote = repo.remotes[nome_remote]
        except (KeyError, ValueError):
            raise ErroSubmissao(f"Remote '{nome_remote}' não configurado no repositório base.")

        refspec = f"+refs/heads/{nome_branch}:refs/remotes/{nome_remote}/{nome_branch}"
        try:
            remote.fetch([refspec], callbacks=callbacks)
        except Exception as e:
            raise ErroSubmissao(
                f"Falha ao buscar atualizações remotas para a branch {nome_branch}:\n{e}"
            )

        ref_remota_nome = f"refs/remotes/{nome_remote}/{nome_branch}"
        try:
            ref_remota = repo.lookup_reference(ref_remota_nome)
        except (KeyError, ValueError):
            return False, None

        commit_remoto = ref_remota.peel(pygit2.Commit)
        ref_local_nome = f"refs/heads/{nome_branch}"

        try:
            ref_local = repo.lookup_reference(ref_local_nome)
            commit_local = ref_local.peel(pygit2.Commit)
        except (KeyError, ValueError):
            return True, str(commit_remoto.id)

        if commit_local.id == commit_remoto.id:
            return False, str(commit_remoto.id)

        if repo.descendant_of(commit_local.id, commit_remoto.id):
            return False, str(commit_remoto.id)

        return True, str(commit_remoto.id)

    def _atualizar_base_se_merge_da_main(
        self,
        repo: pygit2.Repository,
        commit_remoto: pygit2.Commit,
        caminho_database_croqui: Path,
        id_croqui: str,
    ) -> str | None:
        if len(commit_remoto.parents) < 2:
            return None
        pai_candidato = commit_remoto.parents[1]
        if _pai_pertence_linhagem_main(repo, pai_candidato):
            novo_sha = str(pai_candidato.id)
            _atualizar_commit_base_sha_rascunho(caminho_database_croqui, novo_sha)
            return novo_sha

        registrar_breadcrumb_submissao(
            mensagem=(
                "Segundo pai do merge remoto fora da linhagem comprovada da main; "
                "mantendo commit_base_sha atual (fail-closed)."
            ),
            categoria="sincronizacao_pr",
            nivel="warning",
            dados={
                "id_croqui": id_croqui,
                "pai_candidato": str(pai_candidato.id),
                "commit_remoto": str(commit_remoto.id),
            },
        )
        return None

    def sincronizar_pr_remota(
        self,
        id_croqui: str,
        nome_branch: str,
        caminho_database_croqui: Path,
        nome_remote: str = "origin",
        sessao: SessaoUsuario | None = None,
        callbacks: pygit2.RemoteCallbacks | None = None,
        commit_base_sha: str | None = None,
        versao_editor: int | None = None,
    ) -> ResultadoSincronizacao:
        """
        Verifica novidades remotas na branch da PR, valida compatibilidade de schema antes
        de qualquer mutação, mescla preservando edições locais não enviadas no rascunho e
        atualiza `commit_base_sha` apenas quando comprovadamente oriundo da linhagem da `main`.
        """
        tem_novidades, commit_remoto_sha = self.verificar_atualizacoes_remotas_pr(
            id_croqui=id_croqui,
            nome_branch=nome_branch,
            nome_remote=nome_remote,
            callbacks=callbacks,
        )

        if not tem_novidades:
            return ResultadoSincronizacao(
                status=StatusSincronizacao.ATUALIZADO,
                mensagem="O croqui já está atualizado com a versão remota.",
                commit_merge=commit_remoto_sha,
            )

        repo = pygit2.Repository(str(self.caminho_repo_base))
        ref_remota_nome = f"refs/remotes/{nome_remote}/{nome_branch}"
        commit_remoto = repo.lookup_reference(ref_remota_nome).peel(pygit2.Commit)

        # 1. Guarda precoce de schema ANTES de qualquer mutação de ref ou arquivo
        versao_suportada = (
            obter_ultima_versao_migracao() if versao_editor is None else versao_editor
        )
        versao_remota = _obter_versao_migracao_arvore_croqui(repo, commit_remoto.tree, id_croqui)
        if versao_remota > versao_suportada:
            return ResultadoSincronizacao(
                status=StatusSincronizacao.SCHEMA_INCOMPATIVEL,
                mensagem=(
                    f"A Pull Request no GitHub foi atualizada para um formato mais recente "
                    f"(migração {versao_remota}), mas esta versão do Aresta Editor suporta "
                    f"até a migração {versao_suportada}. Atualize o Aresta Editor para baixar "
                    "essas alterações sem perder seu rascunho local."
                ),
                commit_merge=str(commit_remoto.id),
            )

        ref_local_nome = f"refs/heads/{nome_branch}"
        ref_local: pygit2.Reference | None = None
        commit_local: pygit2.Commit | None = None
        with contextlib.suppress(KeyError, ValueError):
            ref_local = repo.lookup_reference(ref_local_nome)
            commit_local = ref_local.peel(pygit2.Commit)

        # 2. Branch local ainda não existe
        if commit_local is None:
            ancestral: pygit2.Commit | None = None
            if commit_base_sha:
                obj_base = repo.get(commit_base_sha)
                if isinstance(obj_base, pygit2.Commit):
                    ancestral = obj_base

            if ancestral is not None:
                tree_rascunho = _montar_arvore_com_rascunho(
                    repo, ancestral.tree, caminho_database_croqui, id_croqui
                )
                if tree_rascunho.id != ancestral.tree.id:
                    idx_rasc = repo.merge_trees(ancestral.tree, tree_rascunho, commit_remoto.tree)
                    if idx_rasc.conflicts is not None:
                        return ResultadoSincronizacao(
                            status=StatusSincronizacao.CONFLITO,
                            mensagem="Conflitos detectados entre as alterações locais pendentes e a branch remota.",
                            arquivos_conflito=_extrair_arquivos_conflito(idx_rasc),
                        )
                    tree_para_rascunho = cast(pygit2.Tree, repo[idx_rasc.write_tree(repo)])
                else:
                    tree_para_rascunho = commit_remoto.tree
            else:
                mapa_local = _coletar_mapa_rascunho_disco(caminho_database_croqui)
                mapa_remoto = _extrair_mapa_subarvore_croqui(repo, commit_remoto.tree, id_croqui)
                if mapa_local and mapa_local != mapa_remoto:
                    arquivos_div = sorted(
                        f"database/{id_croqui}/{k}"
                        for k in (set(mapa_local) | set(mapa_remoto))
                        if mapa_local.get(k) != mapa_remoto.get(k)
                    )
                    return ResultadoSincronizacao(
                        status=StatusSincronizacao.CONFLITO,
                        mensagem="Existem alterações locais no rascunho divergentes da branch remota.",
                        arquivos_conflito=arquivos_div,
                    )
                tree_para_rascunho = commit_remoto.tree

            repo.create_reference(ref_local_nome, commit_remoto.id, force=True)
            _aplicar_delta_arvore_no_rascunho(
                repo, tree_para_rascunho, id_croqui, caminho_database_croqui
            )
            sha_base_novo = self._atualizar_base_se_merge_da_main(
                repo, commit_remoto, caminho_database_croqui, id_croqui
            )
            return ResultadoSincronizacao(
                status=StatusSincronizacao.MESCLADO,
                mensagem="Branch remota sincronizada com sucesso.",
                commit_merge=str(commit_remoto.id),
                commit_base_sha_atualizado=sha_base_novo,
            )

        # 3. Fast-forward da branch local para commit_remoto (preservando edições pendentes do rascunho)
        tree_rascunho = _montar_arvore_com_rascunho(
            repo, commit_local.tree, caminho_database_croqui, id_croqui
        )
        rascunho_tem_edicoes = tree_rascunho.id != commit_local.tree.id

        if repo.descendant_of(commit_remoto.id, commit_local.id):
            if rascunho_tem_edicoes:
                idx_rasc = repo.merge_trees(commit_local.tree, tree_rascunho, commit_remoto.tree)
                if idx_rasc.conflicts is not None:
                    return ResultadoSincronizacao(
                        status=StatusSincronizacao.CONFLITO,
                        mensagem="Conflitos detectados entre as alterações locais pendentes e a branch remota.",
                        arquivos_conflito=_extrair_arquivos_conflito(idx_rasc),
                    )
                tree_para_rascunho = cast(pygit2.Tree, repo[idx_rasc.write_tree(repo)])
            else:
                tree_para_rascunho = commit_remoto.tree

            assert ref_local is not None
            ref_local.set_target(commit_remoto.id)
            _aplicar_delta_arvore_no_rascunho(
                repo, tree_para_rascunho, id_croqui, caminho_database_croqui
            )
            sha_base_novo = self._atualizar_base_se_merge_da_main(
                repo, commit_remoto, caminho_database_croqui, id_croqui
            )
            return ResultadoSincronizacao(
                status=StatusSincronizacao.MESCLADO,
                mensagem="Atualizações remotas aplicadas com sucesso (fast-forward).",
                commit_merge=str(commit_remoto.id),
                commit_base_sha_atualizado=sha_base_novo,
            )

        # 4. Branch local e remota divergiram: 3-way merge de branch + preservação do rascunho
        idx_branch = repo.merge_commits(
            commit_local, commit_remoto, favor=pygit2.enums.MergeFavor.NORMAL
        )
        if idx_branch.conflicts is not None:
            return ResultadoSincronizacao(
                status=StatusSincronizacao.CONFLITO,
                mensagem="Conflitos detectados entre as alterações locais e remotas.",
                arquivos_conflito=_extrair_arquivos_conflito(idx_branch),
            )

        tree_branch_oid = idx_branch.write_tree(repo)
        tree_branch = cast(pygit2.Tree, repo[tree_branch_oid])
        if rascunho_tem_edicoes:
            idx_rasc = repo.merge_trees(commit_local.tree, tree_rascunho, tree_branch)
            if idx_rasc.conflicts is not None:
                return ResultadoSincronizacao(
                    status=StatusSincronizacao.CONFLITO,
                    mensagem="Conflitos detectados entre as alterações locais pendentes e a branch remota.",
                    arquivos_conflito=_extrair_arquivos_conflito(idx_rasc),
                )
            tree_para_rascunho = cast(pygit2.Tree, repo[idx_rasc.write_tree(repo)])
        else:
            tree_para_rascunho = tree_branch

        autor = self._obter_autor_assinatura(repo, sessao)
        mensagem_commit = (
            f"merge({id_croqui}): sincronizacao com branch remota {nome_branch}\n\n"
            f"Signed-off-by: {autor.name} <{autor.email}>"
        )
        commit_merge_oid = repo.create_commit(
            None,
            autor,
            autor,
            mensagem_commit,
            tree_branch_oid,
            [commit_local.id, commit_remoto.id],
        )
        repo.create_reference(ref_local_nome, commit_merge_oid, force=True)
        _aplicar_delta_arvore_no_rascunho(
            repo, tree_para_rascunho, id_croqui, caminho_database_croqui
        )
        sha_base_novo = self._atualizar_base_se_merge_da_main(
            repo, commit_remoto, caminho_database_croqui, id_croqui
        )
        return ResultadoSincronizacao(
            status=StatusSincronizacao.MESCLADO,
            mensagem="Alterações remotas mescladas com sucesso.",
            commit_merge=str(commit_merge_oid),
            commit_base_sha_atualizado=sha_base_novo,
        )

    def _obter_autor_assinatura(
        self, repo: pygit2.Repository, sessao: SessaoUsuario | None
    ) -> pygit2.Signature:
        """Obtém a assinatura do autor a partir da sessão ativa ou da configuração local do Git."""
        if sessao and sessao.nome_completo and sessao.email:
            return pygit2.Signature(sessao.nome_completo, sessao.email)

        nome = "Aresta Editor"
        email = "editor@aresta.local"
        try:
            cfg_nome = repo.config["user.name"]
            if cfg_nome:
                nome = str(cfg_nome)
        except (KeyError, ValueError):
            pass
        try:
            cfg_email = repo.config["user.email"]
            if cfg_email:
                email = str(cfg_email)
        except (KeyError, ValueError):
            pass
        return pygit2.Signature(nome, email)

    def resolver_conflito_pr(
        self,
        id_croqui: str,
        nome_branch: str,
        caminho_database_croqui: Path,
        manter_local: bool,
        nome_remote: str = "origin",
        sessao: SessaoUsuario | None = None,
        commit_base_sha: str | None = None,
    ) -> ResultadoSincronizacao:
        """
        Resolve conflito de sincronização mesclando o rascunho atual do disco (`tree_rascunho`)
        com `commit_remoto` via `merge_trees(..., favor=OURS|THEIRS)` em memória, preservando
        edições locais não enviadas quando `manter_local=True` e gravando apenas o delta alterado.
        """
        repo = pygit2.Repository(str(self.caminho_repo_base))
        ref_remota = repo.lookup_reference(f"refs/remotes/{nome_remote}/{nome_branch}")
        commit_remoto = ref_remota.peel(pygit2.Commit)

        ref_local_nome = f"refs/heads/{nome_branch}"
        commit_local: pygit2.Commit | None = None
        with contextlib.suppress(KeyError, ValueError):
            commit_local = repo.lookup_reference(ref_local_nome).peel(pygit2.Commit)

        ancestral: pygit2.Commit | None = None
        if commit_local is not None:
            if repo.descendant_of(commit_remoto.id, commit_local.id):
                ancestral = commit_local
            else:
                oid_mb = repo.merge_base(commit_local.id, commit_remoto.id)
                ancestral = (
                    cast(pygit2.Commit, repo[oid_mb]) if oid_mb is not None else commit_local
                )
        elif commit_base_sha:
            obj_base = repo.get(commit_base_sha)
            if isinstance(obj_base, pygit2.Commit):
                ancestral = obj_base

        if ancestral is None:
            if manter_local:
                tree_merge = _montar_arvore_com_rascunho(
                    repo, commit_remoto.tree, caminho_database_croqui, id_croqui
                )
            else:
                tree_merge = commit_remoto.tree
            tree_merge_oid = tree_merge.id
        else:
            tree_rascunho = _montar_arvore_com_rascunho(
                repo, ancestral.tree, caminho_database_croqui, id_croqui
            )
            favor = pygit2.enums.MergeFavor.OURS if manter_local else pygit2.enums.MergeFavor.THEIRS
            idx = repo.merge_trees(ancestral.tree, tree_rascunho, commit_remoto.tree, favor=favor)
            tree_merge_oid = idx.write_tree(repo)
            tree_merge = cast(pygit2.Tree, repo[tree_merge_oid])

        autor = self._obter_autor_assinatura(repo, sessao)
        resolucao = "mantendo versao local" if manter_local else "adotando versao remota"
        mensagem_commit = (
            f"merge({id_croqui}): resolucao de conflito {resolucao}\n\n"
            f"Signed-off-by: {autor.name} <{autor.email}>"
        )
        if commit_local is not None and not (
            commit_local.id == commit_remoto.id
            or repo.descendant_of(commit_remoto.id, commit_local.id)
        ):
            pais = [commit_local.id, commit_remoto.id]
        else:
            pais = [commit_remoto.id]
        commit_merge_oid = repo.create_commit(
            None,
            autor,
            autor,
            mensagem_commit,
            tree_merge_oid,
            pais,
        )
        repo.create_reference(ref_local_nome, commit_merge_oid, force=True)
        _aplicar_delta_arvore_no_rascunho(repo, tree_merge, id_croqui, caminho_database_croqui)
        sha_base_novo = self._atualizar_base_se_merge_da_main(
            repo, commit_remoto, caminho_database_croqui, id_croqui
        )

        return ResultadoSincronizacao(
            status=StatusSincronizacao.MESCLADO,
            mensagem=f"Conflito resolvido ({resolucao}).",
            commit_merge=str(commit_merge_oid),
            commit_base_sha_atualizado=sha_base_novo,
        )
