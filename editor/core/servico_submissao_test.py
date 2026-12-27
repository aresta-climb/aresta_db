# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from __future__ import annotations

import base64
import contextlib
import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pygit2
import pytest

from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
from editor.core.gerenciador_sessao import SessaoUsuario
from editor.core.servico_submissao import (
    ErroSubmissao,
    ServicoSubmissao,
    StatusSincronizacao,
    gerar_nome_branch,
)
from editor.core.servidor_http_core_fake import (
    RespostaHttpCore,
    ServidorHttpCoreFake,
)
from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
from editor.core.telemetria_fake import TransporteSentryFake
from editor.core.workspace import ExperimentalWorkspace


@dataclass(frozen=True)
class _StatsTransferencia:
    """Estrutura tipada compatível com o objeto `stats` de `transfer_progress` do pygit2."""

    total_objects: int
    received_objects: int


@contextlib.contextmanager
def _telemetria_capturada(monkeypatch: pytest.MonkeyPatch) -> Iterator[TransporteSentryFake]:
    """Ativa telemetria Sentry em memória via `TransporteSentryFake` e encerra ao final."""
    monkeypatch.setenv("ARESTA_DESATIVAR_TELEMETRIA", "0")
    transporte = TransporteSentryFake()
    inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte)
    try:
        yield transporte
    finally:
        encerrar_telemetria(timeout=0.5)


@contextlib.contextmanager
def _isolar_config_git_global(pasta_vazia: Path) -> Iterator[None]:
    """Redireciona temporariamente os caminhos globais de config do libgit2 para uma pasta vazia."""
    pasta_vazia.mkdir(parents=True, exist_ok=True)
    niveis = (
        pygit2.enums.ConfigLevel.GLOBAL,
        pygit2.enums.ConfigLevel.SYSTEM,
        pygit2.enums.ConfigLevel.XDG,
        pygit2.enums.ConfigLevel.PROGRAMDATA,
    )
    originais: list[tuple[pygit2.enums.ConfigLevel, str]] = []
    for nivel in niveis:
        with contextlib.suppress(pygit2.GitError, ValueError, OSError):
            anterior = pygit2.option(pygit2.enums.Option.GET_SEARCH_PATH, nivel)
            originais.append((nivel, str(anterior)))
            pygit2.option(pygit2.enums.Option.SET_SEARCH_PATH, nivel, str(pasta_vazia))
    try:
        yield
    finally:
        for nivel, anterior in originais:
            with contextlib.suppress(pygit2.GitError, ValueError, OSError):
                pygit2.option(pygit2.enums.Option.SET_SEARCH_PATH, nivel, anterior)


def inicializar_repo_local(caminho: Path) -> pygit2.Repository:
    """Cria um repositório git local válido com `refs/heads/main` para testes."""
    repo = pygit2.init_repository(str(caminho), initial_head="main")
    repo.config["user.name"] = "Autor Teste"
    repo.config["user.email"] = "autor@aresta.local"

    readme = caminho / "README.md"
    readme.write_text("# Aresta DB\n", encoding="utf-8")
    index = repo.index
    index.add_all()
    index.write()
    tree = index.write_tree()

    autor = pygit2.Signature("Autor Teste", "autor@aresta.local")
    commit = repo.create_commit("refs/heads/main", autor, autor, "Commit inicial", tree, [])
    repo.set_head("refs/heads/main")
    repo.create_reference("refs/remotes/origin/main", commit)
    return repo


def _criar_arvore_commit_no_repo(
    repo: pygit2.Repository,
    ref_nome: str | None,
    arquivos: dict[str, bytes],
    pais: list[pygit2.Oid],
    mensagem: str,
    arvore_base: pygit2.Tree | None = None,
    remover: list[str] | None = None,
) -> pygit2.Oid:
    """Cria commit puro em memória no repositório `repo` sem tocar em working tree."""
    idx = pygit2.Index()
    if arvore_base is not None:
        idx.read_tree(arvore_base)
    for caminho_rem in remover or []:
        if caminho_rem in idx:
            idx.remove(caminho_rem)
    for caminho, conteudo in arquivos.items():
        blob_oid = repo.create_blob(conteudo)
        idx.add(pygit2.IndexEntry(caminho, blob_oid, pygit2.enums.FileMode.BLOB))
    tree_oid = idx.write_tree(repo)
    autor = pygit2.Signature("Autor Aresta", "autor@aresta.local")
    commit_oid = repo.create_commit(None, autor, autor, mensagem, tree_oid, pais)
    if ref_nome is not None:
        repo.create_reference(ref_nome, commit_oid, force=True)
    return commit_oid


def _criar_ambiente_bare_basico(
    tmp_path: Path,
) -> tuple[Path, pygit2.Repository, Path, pygit2.Repository, pygit2.Oid]:
    """Cria repositório bare real + clone local em `refs/heads/main` com README inicial."""
    bare_dir = tmp_path / "bare_basico.git"
    bare = pygit2.init_repository(str(bare_dir), bare=True, initial_head="main")
    c0_oid = _criar_arvore_commit_no_repo(
        bare,
        "refs/heads/main",
        {"README.md": b"# Aresta DB\n"},
        [],
        "Commit inicial",
    )
    local_dir = tmp_path / "local_basico"
    local = pygit2.clone_repository(str(bare_dir), str(local_dir))
    local.config["user.name"] = "Autor Teste"
    local.config["user.email"] = "autor@aresta.local"
    return bare_dir, bare, local_dir, local, c0_oid


def _criar_ambiente_bare_b1(
    tmp_path: Path,
) -> tuple[Path, pygit2.Repository, Path, pygit2.Repository, pygit2.Oid]:
    """Cria repositório remoto bare real + clone local em `refs/heads/main` com croqui `bau`."""
    bare_dir = tmp_path / "bare.git"
    bare = pygit2.init_repository(str(bare_dir), bare=True, initial_head="main")
    c0_oid = _criar_arvore_commit_no_repo(
        bare,
        "refs/heads/main",
        {
            "README.md": b"# Aresta DB\n",
            "database/bau/croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau\n",
            "database/bau/setor_a.md": b"Linha A base\n",
            "database/bau/setor_b.md": b"Linha B base\n",
            "database/bau/imagens/foto_manter.png": b"IMG_MANTER",
            "database/bau/imagens/obsoleta.png": b"IMG_OBSOLETA",
            "database/bau/imagens/sub/removida.png": b"IMG_SUB",
        },
        [],
        "Commit base c0",
    )
    local_dir = tmp_path / "local"
    local = pygit2.clone_repository(str(bare_dir), str(local_dir))
    return bare_dir, bare, local_dir, local, c0_oid


def _criar_workspace_rascunho_b1(
    tmp_path: Path, commit_base_sha: str, arquivos: dict[str, bytes]
) -> tuple[Path, Path]:
    """Cria pasta `ExperimentalWorkspace` com `croqui_experimental.yaml` e `database/`."""
    ws_dir = tmp_path / "ws_bau"
    db_dir = ws_dir / "database"
    db_dir.mkdir(parents=True, exist_ok=True)
    (ws_dir / "croqui_experimental.yaml").write_text(
        f"id: bau\ncommit_base_sha: {commit_base_sha}\n",
        encoding="utf-8",
    )
    for rel, conteudo in arquivos.items():
        alvo = db_dir / rel
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_bytes(conteudo)
    return ws_dir, db_dir


class TesteServicoSubmissaoUnitario:
    """Testes comportamentais da biblioteca ServicoSubmissao (Princípios II, III, IV e V)."""

    def teste_gerar_nome_branch(self) -> None:
        nome = gerar_nome_branch("bauzinho")
        assert nome.startswith("edicao-bauzinho-")
        partes = nome.split("-")
        assert len(partes) == 3
        assert len(partes[2]) == 8
        int(partes[2], 16)

    def teste_sincronizar_arquivos_croqui_escopo_estrito(self, tmp_path: Path) -> None:
        origem = tmp_path / "origem" / "database" / "setor_norte"
        origem.mkdir(parents=True)
        (origem / "croqui.yaml").write_text("nome: Norte\n", encoding="utf-8")
        (origem / "foto.png").write_bytes(b"PNG_BYTES")

        destino_repo = tmp_path / "repo"
        destino_repo.mkdir(parents=True)

        servico = ServicoSubmissao(caminho_repo_base=destino_repo)
        destino_final = servico.sincronizar_arquivos_croqui(origem, destino_repo, "setor_norte")

        assert destino_final == destino_repo / "database" / "setor_norte"
        assert (destino_final / "croqui.yaml").is_file()
        assert (destino_final / "foto.png").is_file()

        # Testa remoção de arquivo na sincronização
        (origem / "foto.png").unlink()
        servico.sincronizar_arquivos_croqui(origem, destino_repo, "setor_norte")
        assert not (destino_final / "foto.png").exists()

    def teste_criar_commit_sugestao_com_assinatura_e_mensagem(self, tmp_path: Path) -> None:
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        nome_branch = "edicao-setor_norte-abcdef12"
        commit_base = repo.lookup_reference("refs/remotes/origin/main").peel(pygit2.Commit)
        branch = repo.create_branch(nome_branch, commit_base)
        repo.checkout(branch)

        arquivo = repo_dir / "database" / "setor_norte" / "croqui.yaml"
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text("nome: Novo Setor Norte\n", encoding="utf-8")

        sessao = SessaoUsuario(
            email="mariana@escalada.com",
            nome_completo="Mariana Conquistadora",
            jwt_supabase="jwt_fake",
            token_atualizacao="refresh_fake",
        )

        commit = servico.criar_commit_sugestao(
            repo=repo,
            nome_branch=nome_branch,
            id_croqui="setor_norte",
            titulo="Nova via adicionada",
            descricao="Linha de 6b aberta em julho",
            sessao=sessao,
        )

        assert commit is not None
        assert commit.author.name == "Mariana Conquistadora"
        assert commit.author.email == "mariana@escalada.com"
        assert "edicao(setor_norte): Nova via adicionada" in commit.message
        assert "Linha de 6b aberta em julho" in commit.message
        assert "Signed-off-by: Mariana Conquistadora <mariana@escalada.com>" in commit.message

    def teste_criar_commit_sugestao_sem_alteracoes_retorna_none(self, tmp_path: Path) -> None:
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        nome_branch = "sugestao-setor_norte-abcdef12"
        commit_base = repo.lookup_reference("refs/remotes/origin/main").peel(pygit2.Commit)
        branch = repo.create_branch(nome_branch, commit_base)
        repo.checkout(branch)

        sessao = SessaoUsuario(
            email="mariana@escalada.com",
            nome_completo="Mariana Conquistadora",
            jwt_supabase="jwt_fake",
            token_atualizacao="refresh_fake",
        )

        commit = servico.criar_commit_sugestao(
            repo=repo,
            nome_branch=nome_branch,
            id_croqui="setor_norte",
            titulo="Sem mudanças",
            descricao="Nada mudou",
            sessao=sessao,
        )
        assert commit is None

    def teste_criar_commit_sugestao_isola_staging_contra_arquivos_sujos_fora_de_escopo(
        self, tmp_path: Path
    ) -> None:
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        nome_branch = "edicao-setor_norte-isolamento123"
        commit_base = repo.lookup_reference("refs/remotes/origin/main").peel(pygit2.Commit)
        branch = repo.create_branch(nome_branch, commit_base)
        repo.checkout(branch)

        # Suja arquivos fora de database/
        readme = repo_dir / "README.md"
        readme.write_text("# README MODIFICADO FORA DE ESCOPO\n", encoding="utf-8")
        arquivo_fora = repo_dir / "arquivo_externo.txt"
        arquivo_fora.write_text("conteudo indevido\n", encoding="utf-8")
        repo.index.add("README.md")
        repo.index.add("arquivo_externo.txt")
        repo.index.write()

        croqui_yaml = repo_dir / "database" / "setor_norte" / "croqui.yaml"
        croqui_yaml.parent.mkdir(parents=True, exist_ok=True)
        croqui_yaml.write_text("nome: Setor Norte com Isolamento\n", encoding="utf-8")

        sessao = SessaoUsuario(
            email="mariana@escalada.com",
            nome_completo="Mariana Conquistadora",
            jwt_supabase="jwt_fake",
            token_atualizacao="refresh_fake",
        )

        commit = servico.criar_commit_sugestao(
            repo=repo,
            nome_branch=nome_branch,
            id_croqui="setor_norte",
            titulo="Mudança com isolamento",
            descricao="Apenas database/setor_norte deve entrar",
            sessao=sessao,
        )

        assert commit is not None
        diff = repo.diff(commit_base, commit)
        caminhos_modificados = [delta.new_file.path for delta in diff.deltas]

        assert caminhos_modificados == ["database/setor_norte/croqui.yaml"]
        assert "README.md" not in caminhos_modificados
        assert "arquivo_externo.txt" not in caminhos_modificados

    def teste_criar_commit_sugestao_remove_arquivos_excluidos_do_indice(
        self, tmp_path: Path
    ) -> None:
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)

        foto = repo_dir / "database" / "setor_norte" / "foto_antiga.png"
        foto.parent.mkdir(parents=True, exist_ok=True)
        foto.write_bytes(b"FOTO_ANTIGA")
        croqui = repo_dir / "database" / "setor_norte" / "croqui.yaml"
        croqui.write_text("nome: Base\n", encoding="utf-8")

        repo.index.add_all(["database/setor_norte"])
        repo.index.write()
        tree_base = repo.index.write_tree()
        autor = pygit2.Signature("Autor", "a@a.local")
        head_commit = repo.head.peel(pygit2.Commit)
        commit_com_foto_oid = repo.create_commit(
            "refs/heads/main", autor, autor, "Base com foto", tree_base, [head_commit.id]
        )
        commit_com_foto = repo.lookup_reference("refs/heads/main").peel(pygit2.Commit)
        repo.create_reference("refs/remotes/origin/main", commit_com_foto_oid, force=True)
        repo.set_head("refs/heads/main")
        repo.checkout_head(strategy=pygit2.enums.CheckoutStrategy.FORCE)

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        nome_branch = "edicao-setor_norte-exclusao123"
        branch = repo.create_branch(nome_branch, commit_com_foto)
        repo.checkout(branch)

        foto.unlink()
        croqui.write_text("nome: Base Atualizada Sem Foto\n", encoding="utf-8")

        sessao = SessaoUsuario(
            email="mariana@escalada.com",
            nome_completo="Mariana Conquistadora",
            jwt_supabase="jwt_fake",
            token_atualizacao="refresh_fake",
        )

        commit = servico.criar_commit_sugestao(
            repo=repo,
            nome_branch=nome_branch,
            id_croqui="setor_norte",
            titulo="Remoção de foto antiga",
            descricao="Foto foi excluída",
            sessao=sessao,
        )

        assert commit is not None
        diff = repo.diff(commit_com_foto, commit)
        deltas_map = {delta.old_file.path: delta.status for delta in diff.deltas}

        assert "database/setor_norte/foto_antiga.png" in deltas_map
        assert (
            deltas_map["database/setor_norte/foto_antiga.png"] == pygit2.enums.DeltaStatus.DELETED
        )

    def teste_solicitar_abertura_pr_sucesso(self, tmp_path: Path) -> None:
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_json={
                    "sucesso": True,
                    "pr_number": 99,
                    "pr_url": "https://github.com/aresta-climb/aresta_db/pull/99",
                    "branch": "sugestao-itacolomi-11223344",
                },
                status=200,
            )

            servico = ServicoSubmissao(
                caminho_repo_base=tmp_path,
                url_supabase=srv.url_base,
                chave_publica="chave-teste",
            )

            resultado = servico.solicitar_abertura_pr(
                jwt="jwt.token.valido",
                branch="sugestao-itacolomi-11223344",
                titulo="Adição do Pico do Itacolomi",
                descricao="Todas as vias tradicionais",
            )

            assert resultado["pr_number"] == 99
            assert resultado["pr_url"] == "https://github.com/aresta-climb/aresta_db/pull/99"

            chamada = srv.requisicoes[0]
            assert chamada.cabecalhos["authorization"] == "Bearer jwt.token.valido"
            assert chamada.cabecalhos["apikey"] == "chave-teste"

    def teste_solicitar_abertura_pr_com_token_usuario_github(self, tmp_path: Path) -> None:
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_json={
                    "numero_pr": 100,
                    "url_pr": "https://github.com/aresta-climb/aresta_db/pull/100",
                },
                status=200,
            )

            servico = ServicoSubmissao(
                caminho_repo_base=tmp_path,
                url_supabase=srv.url_base,
                chave_publica="chave-teste",
            )

            resultado = servico.solicitar_abertura_pr(
                jwt="jwt.token.valido",
                branch="edicao-bau-123",
                titulo="Título",
                descricao="Desc",
                token_usuario_github="gho_token_usuario_123",
            )

            assert resultado["pr_number"] == 100
            assert srv.requisicoes[0].corpo_json["token_usuario_github"] == "gho_token_usuario_123"

    def teste_solicitar_abertura_pr_respeita_tempo_limite_padrao_e_customizado(
        self, tmp_path: Path
    ) -> None:
        servico_padrao = ServicoSubmissao(caminho_repo_base=tmp_path)
        assert servico_padrao.tempo_limite_requisicao == 60

        servico_custom = ServicoSubmissao(caminho_repo_base=tmp_path, tempo_limite_requisicao=45)
        assert servico_custom.tempo_limite_requisicao == 45

        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_json={"pr_number": 1, "pr_url": "https://github.com/test/pr/1"},
                status=200,
                atraso_segundos=2.0,
            )
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_json={"pr_number": 2, "pr_url": "https://github.com/test/pr/2"},
                status=200,
                atraso_segundos=2.0,
            )
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_json={"pr_number": 3, "pr_url": "https://github.com/test/pr/3"},
                status=200,
            )

            # 1. Timeout herdado da instância (`tempo_limite_requisicao=0.05`)
            servico_curto = ServicoSubmissao(
                caminho_repo_base=tmp_path,
                url_supabase=srv.url_base,
                tempo_limite_requisicao=0.05,
            )
            with pytest.raises(ErroSubmissao, match="Falha na comunicação com o servidor"):
                servico_curto.solicitar_abertura_pr("jwt.token", "edicao-teste-123", "Título", "D")

            # 2. Override explícito `tempo_limite=0.05` sobrepõe padrão de 60s
            servico_longo = ServicoSubmissao(
                caminho_repo_base=tmp_path,
                url_supabase=srv.url_base,
            )
            with pytest.raises(ErroSubmissao, match="Falha na comunicação com o servidor"):
                servico_longo.solicitar_abertura_pr(
                    "jwt.token",
                    "edicao-teste-123",
                    "Título",
                    "D",
                    tempo_limite=0.05,
                )

            # 3. Chamada com prazo suficiente conclui com sucesso
            res = servico_longo.solicitar_abertura_pr(
                "jwt.token",
                "edicao-teste-123",
                "Título",
                "D",
                tempo_limite=5.0,
            )
            assert res["pr_number"] == 3

    def teste_solicitar_abertura_pr_erro_servidor_lanca_excecao(self, tmp_path: Path) -> None:
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_json={"erro": "Arquivos fora do escopo database/ detectados."},
                status=400,
            )

            servico = ServicoSubmissao(
                caminho_repo_base=tmp_path,
                url_supabase=srv.url_base,
            )

            with pytest.raises(ErroSubmissao) as info:
                servico.solicitar_abertura_pr(
                    jwt="jwt.token.valido",
                    branch="edicao-itacolomi-11223344",
                    titulo="Inválido",
                    descricao="Teste",
                )

            assert "Arquivos fora do escopo" in str(info.value)

    def teste_solicitar_abertura_pr_erro_com_arquivos_invalidos_lista(self, tmp_path: Path) -> None:
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_json={
                    "erro": "Violação de segurança: apenas alterações dentro da pasta 'database/' são permitidas. A branch foi removida.",
                    "arquivos_invalidos": ["README.md", "uv.lock"],
                },
                status=400,
            )

            servico = ServicoSubmissao(caminho_repo_base=tmp_path, url_supabase=srv.url_base)

            with pytest.raises(ErroSubmissao) as info:
                servico.solicitar_abertura_pr(
                    jwt="jwt.token.valido",
                    branch="edicao-itacolomi-11223344",
                    titulo="Inválido",
                    descricao="Teste",
                )

            msg = str(info.value)
            assert "Violação de segurança" in msg
            assert "Arquivos fora do escopo permitidos:" in msg
            assert "• README.md" in msg
            assert "• uv.lock" in msg

    def teste_solicitar_abertura_pr_erro_com_arquivos_invalidos_vazio(self, tmp_path: Path) -> None:
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_json={
                    "erro": "Violação de segurança: apenas alterações dentro da pasta 'database/' são permitidas. A branch foi removida.",
                    "arquivos_invalidos": [],
                },
                status=400,
            )

            servico = ServicoSubmissao(caminho_repo_base=tmp_path, url_supabase=srv.url_base)

            with pytest.raises(ErroSubmissao) as info:
                servico.solicitar_abertura_pr(
                    jwt="jwt.token.valido",
                    branch="edicao-itacolomi-11223344",
                    titulo="Inválido",
                    descricao="Teste",
                )

            msg = str(info.value)
            assert "Violação de segurança" in msg
            assert "(Nenhum arquivo modificado foi detectado pelo servidor na branch)" in msg

    def teste_solicitar_abertura_pr_erro_servidor_texto_puro(self, tmp_path: Path) -> None:
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_texto="Erro interno de infraestrutura",
                status=500,
            )

            servico = ServicoSubmissao(caminho_repo_base=tmp_path, url_supabase=srv.url_base)
            with pytest.raises(ErroSubmissao, match="Erro interno de infraestrutura"):
                servico.solicitar_abertura_pr("jwt", "edicao-1", "T", "D")

    def teste_solicitar_abertura_pr_resposta_sucesso_nao_json(self, tmp_path: Path) -> None:
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_texto="Nao e json",
                status=200,
            )

            servico = ServicoSubmissao(caminho_repo_base=tmp_path, url_supabase=srv.url_base)
            with pytest.raises(ErroSubmissao, match="Resposta inválida do servidor"):
                servico.solicitar_abertura_pr("jwt", "edicao-1", "T", "D")

    def teste_solicitar_abertura_pr_resposta_nao_json(self, tmp_path: Path) -> None:
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_texto="502 Bad Gateway - Timeout",
                status=502,
            )

            servico = ServicoSubmissao(caminho_repo_base=tmp_path, url_supabase=srv.url_base)
            with pytest.raises(ErroSubmissao) as info:
                servico.solicitar_abertura_pr("jwt", "branch", "titulo", "desc")
            assert "502 Bad Gateway" in str(info.value)

    def teste_solicitar_abertura_pr_erro_conexao(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        with (
            ServidorHttpCoreFake() as srv,
            _telemetria_capturada(monkeypatch) as transporte,
        ):
            srv.adicionar_resposta("POST", "/functions/v1/create-pr", fechar_conexao=True)
            servico = ServicoSubmissao(caminho_repo_base=tmp_path, url_supabase=srv.url_base)

            with pytest.raises(ErroSubmissao, match="Falha na comunicação com o servidor"):
                servico.solicitar_abertura_pr("jwt", "edicao-1", "T", "D")

            assert transporte.eventos == []

    def teste_fazer_push_proxy_cria_e_atualiza_remote_em_bare_real(self, tmp_path: Path) -> None:
        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_basico(tmp_path)
        nome_branch = "sugestao-teste-123"
        c1_oid = _criar_arvore_commit_no_repo(
            local,
            f"refs/heads/{nome_branch}",
            {"README.md": b"# Aresta DB\n", "database/teste/croqui.yaml": b"nome: Teste\n"},
            [c0_oid],
            "Commit teste push",
        )

        # 1. Remote "proxy" ainda não existe -> cria e executa push real ao bare
        servico = ServicoSubmissao(
            caminho_repo_base=local_dir,
            url_git_proxy=str(bare_dir),
        )
        servico.fazer_push_proxy(repo=local, nome_branch=nome_branch, jwt="jwt_teste")
        assert local.remotes["proxy"].url == str(bare_dir)
        assert bare.lookup_reference(f"refs/heads/{nome_branch}").target == c1_oid

        # 2. Remote "proxy" já existe com URL obsoleta -> atualiza URL e executa novo push real
        local.remotes.set_url("proxy", "https://url_antiga.com")
        c2_oid = _criar_arvore_commit_no_repo(
            local,
            f"refs/heads/{nome_branch}",
            {"README.md": b"# Aresta DB\n", "database/teste/croqui.yaml": b"nome: Teste v2\n"},
            [c1_oid],
            "Segundo commit teste push",
        )
        servico.fazer_push_proxy(repo=local, nome_branch=nome_branch, jwt="jwt_teste")
        assert local.remotes["proxy"].url == str(bare_dir)
        assert bare.lookup_reference(f"refs/heads/{nome_branch}").target == c2_oid

    def teste_fazer_push_proxy_callbacks_credenciais_401_e_progresso(self, tmp_path: Path) -> None:
        _, _, local_dir, local, c0_oid = _criar_ambiente_bare_basico(tmp_path)
        nome_branch = "sugestao-teste-123"
        local.create_reference(f"refs/heads/{nome_branch}", c0_oid, force=True)

        # 1. Callback de progresso (ignora total_objects=0, calcula percentual quando > 0)
        progresso_chamado: list[float] = []
        urls_observadas: list[str] = []

        def _executar_push_observando(
            remote: pygit2.Remote,
            refspecs: list[str],
            callbacks: pygit2.RemoteCallbacks,
        ) -> None:
            _ = refspecs
            assert remote.url is not None
            urls_observadas.append(remote.url)
            callbacks.transfer_progress(_StatsTransferencia(total_objects=10, received_objects=5))  # type: ignore[arg-type]
            callbacks.transfer_progress(_StatsTransferencia(total_objects=0, received_objects=0))  # type: ignore[arg-type]

        servico_prog = ServicoSubmissao(
            caminho_repo_base=local_dir,
            url_supabase="https://teste.supabase.co",
            executor_push_remote=_executar_push_observando,
        )
        servico_prog.fazer_push_proxy(
            repo=local,
            nome_branch=nome_branch,
            jwt="jwt_123",
            callback_progresso=progresso_chamado.append,
        )
        assert urls_observadas == ["https://teste.supabase.co/functions/v1/git-proxy"]
        assert progresso_chamado == [50.0]

        # 2. HTTP 401 Basic Auth real exercita credenciais (3 tentativas UserPass + 4ª retorna None)
        with ServidorHttpCoreFake() as srv:
            srv.registrar_manipulador(
                "GET",
                "/functions/v1/git-proxy/",
                lambda _req: RespostaHttpCore(
                    status=401,
                    corpo=b"",
                    cabecalhos={"WWW-Authenticate": "Basic realm=git-proxy"},
                ),
                por_prefixo=True,
            )
            servico_401 = ServicoSubmissao(
                caminho_repo_base=local_dir,
                url_supabase=srv.url_base,
            )
            with pytest.raises(ErroSubmissao, match="Falha na autenticação com o Git Proxy"):
                servico_401.fazer_push_proxy(repo=local, nome_branch=nome_branch, jwt="jwt_123")

            esperado_b64 = base64.b64encode(b"bearer:jwt_123").decode("ascii")
            requisicoes_basic = [
                r
                for r in srv.requisicoes
                if r.cabecalhos.get("authorization") == f"Basic {esperado_b64}"
            ]
            assert len(requisicoes_basic) >= 1

    def teste_fazer_push_proxy_erro_autenticacao_redirecionamento_e_erro_generico(
        self, tmp_path: Path
    ) -> None:
        _, _, local_dir, local, c0_oid = _criar_ambiente_bare_basico(tmp_path)
        local.create_reference("refs/heads/sugestao-1", c0_oid, force=True)

        # 1. Loop 302 real no HTTP loopback dispara "too many redirects" no libgit2 -> erro de autenticação
        with ServidorHttpCoreFake() as srv:
            srv.registrar_manipulador(
                "GET",
                "/functions/v1/git-proxy/",
                lambda req: RespostaHttpCore(
                    status=302,
                    corpo=b"",
                    cabecalhos={"Location": req.caminho_completo},
                ),
                por_prefixo=True,
            )
            servico = ServicoSubmissao(caminho_repo_base=local_dir, url_supabase=srv.url_base)
            with pytest.raises(ErroSubmissao, match="Falha na autenticação com o Git Proxy"):
                servico.fazer_push_proxy(repo=local, nome_branch="sugestao-1", jwt="jwt_invalido")

        # 2. HTTP 500 real no HTTP loopback dispara erro genérico de transporte do Git Proxy
        with ServidorHttpCoreFake() as srv:
            srv.registrar_manipulador(
                "GET",
                "/functions/v1/git-proxy/",
                lambda _req: RespostaHttpCore.de_texto("Erro interno", status=500),
                por_prefixo=True,
            )
            servico = ServicoSubmissao(caminho_repo_base=local_dir, url_supabase=srv.url_base)
            with pytest.raises(ErroSubmissao, match="Falha ao enviar proposta de mudança"):
                servico.fazer_push_proxy(repo=local, nome_branch="sugestao-1", jwt="jwt_valido")

    def teste_fazer_push_proxy_rejeicao_referencia_push_update_reference(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)

        def _simular_push_com_recusa(
            remote: pygit2.Remote,
            refspecs: list[str],
            callbacks: pygit2.RemoteCallbacks,
        ) -> None:
            _ = (remote, refspecs)
            callbacks.push_update_reference("refs/heads/outra", None)
            callbacks.push_update_reference(
                "refs/heads/edicao-lapinha-bf4b154e", "unpack error: missing blob"
            )

        servico = ServicoSubmissao(
            caminho_repo_base=repo_dir,
            executor_push_remote=_simular_push_com_recusa,
        )

        with _telemetria_capturada(monkeypatch) as transporte:
            with pytest.raises(
                ErroSubmissao,
                match="refs/heads/edicao-lapinha-bf4b154e: unpack error: missing blob",
            ):
                servico.fazer_push_proxy(
                    repo=repo,
                    nome_branch="edicao-lapinha-bf4b154e",
                    jwt="jwt_valido",
                )

        eventos = [
            e for e in transporte.eventos if e.get("tags", {}).get("etapa_falha") == "push_proxy"
        ]
        assert len(eventos) == 1
        assert eventos[0]["tags"]["categoria_erro"] == "git_proxy"
        assert eventos[0]["tags"]["id_croqui"] == "lapinha"

    def teste_submeter_sugestao_ignora_upstream_legado_e_usa_refs_heads_main(
        self, tmp_path: Path
    ) -> None:
        """Exige estritamente `refs/heads/main` mesmo quando `origin/main` aponta para outro commit."""
        bare_dir, bare, local_dir, local, commit_main_compativel_oid = _criar_ambiente_bare_basico(
            tmp_path
        )
        local.create_reference("refs/remotes/upstream/main", commit_main_compativel_oid, force=True)

        # Cria commit futuro apenas em origin/main (simulando schema futuro à frente da base local)
        commit_futuro_id = _criar_arvore_commit_no_repo(
            local,
            "refs/remotes/origin/main",
            {"README.md": b"# Aresta DB v2 futuro\n"},
            [commit_main_compativel_oid],
            "Commit futuro em origin/main",
        )
        assert commit_futuro_id != commit_main_compativel_oid

        croqui_dir = tmp_path / "rascunho" / "database" / "bau"
        croqui_dir.mkdir(parents=True)
        (croqui_dir / "croqui.yaml").write_text("nome: Bau Compativel\n", encoding="utf-8")

        sessao = SessaoUsuario(
            email="autor@aresta.local",
            nome_completo="Autor Teste",
            jwt_supabase="jwt_ok",
            token_atualizacao="ref_ok",
        )

        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta("GET", "/auth/v1/user", corpo_json={"id": "u1"}, status=200)
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_json={"pr_number": 11, "pr_url": "https://github.com/test/pr/11"},
                status=200,
            )
            servico = ServicoSubmissao(
                caminho_repo_base=local_dir,
                url_supabase=srv.url_base,
                url_git_proxy=str(bare_dir),
            )
            res = servico.submeter_sugestao(
                caminho_database_croqui=croqui_dir,
                id_croqui="bau",
                titulo="Base compativel",
                descricao="Ancora em refs/heads/main",
                sessao=sessao,
            )

        commit_enviado = bare.lookup_reference(f"refs/heads/{res.nome_branch}").peel(pygit2.Commit)
        assert commit_enviado.parent_ids == [commit_main_compativel_oid]

    def teste_inicializacao_padrao_com_gerenciador_caminhos(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("ARESTA_DIRETORIO_DADOS", str(tmp_path))
        servico = ServicoSubmissao()
        assert servico.caminho_repo_base == tmp_path / "aresta_db"

    def teste_sincronizar_arquivos_com_subdiretorios_e_remocoes(self, tmp_path: Path) -> None:
        origem = tmp_path / "origem" / "database" / "setor_sul"
        origem.mkdir(parents=True)
        sub_origem = origem / "fotos"
        sub_origem.mkdir()
        (sub_origem / "foto_antiga.jpg").write_text("foto antiga", encoding="utf-8")

        destino_repo = tmp_path / "repo"
        destino_repo.mkdir(parents=True)
        destino_croqui = destino_repo / "database" / "setor_sul"
        destino_sub = destino_croqui / "antiga_pasta"
        destino_sub.mkdir(parents=True)
        (destino_sub / "lixo.txt").write_text("lixo", encoding="utf-8")

        servico = ServicoSubmissao(caminho_repo_base=destino_repo)
        servico.sincronizar_arquivos_croqui(origem, destino_repo, "setor_sul")

        assert (destino_croqui / "fotos" / "foto_antiga.jpg").is_file()
        assert not (destino_croqui / "antiga_pasta").exists()

    def teste_submeter_sugestao_sem_alteracoes(self, tmp_path: Path) -> None:
        repo_dir = tmp_path / "repo"
        inicializar_repo_local(repo_dir)

        croqui_dir = tmp_path / "croqui" / "database" / "bau"
        croqui_dir.mkdir(parents=True)

        auth_fake = ClienteAuthSupabaseFake()
        auth_fake.usuarios_por_jwt["jwt_123"] = {"id": "123", "email": "autor@teste.com"}
        servico = ServicoSubmissao(caminho_repo_base=repo_dir, cliente_auth=auth_fake)

        sessao = SessaoUsuario(
            email="autor@teste.com",
            nome_completo="Autor Teste",
            jwt_supabase="jwt_123",
            token_atualizacao="ref_123",
        )

        resultado = servico.submeter_sugestao(
            caminho_database_croqui=croqui_dir,
            id_croqui="bau",
            titulo="Sem mudanças",
            descricao="desc",
            sessao=sessao,
        )

        assert resultado.sucesso is True
        assert resultado.sem_alteracoes is True
        assert "Nenhuma alteração" in resultado.mensagem

    def teste_submeter_sugestao_com_renovacao_jwt_sucesso(self, tmp_path: Path) -> None:
        bare_dir, bare, local_dir, _, _ = _criar_ambiente_bare_basico(tmp_path)

        croqui_dir = tmp_path / "croqui" / "database" / "bau"
        croqui_dir.mkdir(parents=True)
        (croqui_dir / "croqui.yaml").write_text("nome: Bau Novo\n", encoding="utf-8")

        sessao = SessaoUsuario(
            email="autor@teste.com",
            nome_completo="Autor Teste",
            jwt_supabase="jwt_expirado",
            token_atualizacao="ref_valido",
        )

        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "GET",
                "/auth/v1/user",
                status=403,
                corpo_json={"code": 403, "error_code": "bad_jwt", "msg": "Expirado"},
            )
            srv.adicionar_resposta(
                "POST",
                "/auth/v1/token?grant_type=refresh_token",
                status=200,
                corpo_json={"access_token": "jwt_renovado", "refresh_token": "ref_novo"},
            )
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                status=200,
                corpo_json={"pr_number": 5, "pr_url": "https://github.com/test/pr/5"},
            )

            servico = ServicoSubmissao(
                caminho_repo_base=local_dir,
                url_supabase=srv.url_base,
                url_git_proxy=str(bare_dir),
            )
            progresso: list[tuple[int, str]] = []
            resultado = servico.submeter_sugestao(
                caminho_database_croqui=croqui_dir,
                id_croqui="bau",
                titulo="Titulo",
                descricao="Desc",
                sessao=sessao,
                callback_progresso=lambda pct, msg: progresso.append((pct, msg)),
            )

            assert sessao.jwt_supabase == "jwt_renovado"
            assert sessao.token_atualizacao == "ref_novo"
            assert resultado.sucesso is True
            assert resultado.pr_number == 5
            assert len(progresso) > 0
            assert f"refs/heads/{resultado.nome_branch}" in bare.references
            assert srv.requisicoes[1].corpo_json == {"refresh_token": "ref_valido"}
            assert srv.requisicoes[2].cabecalhos["authorization"] == "Bearer jwt_renovado"

    def teste_submeter_sugestao_com_renovacao_jwt_falha(self, tmp_path: Path) -> None:
        repo_dir = tmp_path / "repo"
        inicializar_repo_local(repo_dir)
        croqui_dir = tmp_path / "croqui" / "database" / "bau"
        croqui_dir.mkdir(parents=True)

        sessao = SessaoUsuario(
            email="autor@teste.com",
            nome_completo="Autor Teste",
            jwt_supabase="jwt_invalido",
            token_atualizacao="ref_invalido",
        )

        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "GET",
                "/auth/v1/user",
                status=403,
                corpo_json={"code": 403, "error_code": "bad_jwt", "msg": "Expirado"},
            )
            srv.adicionar_resposta(
                "POST",
                "/auth/v1/token?grant_type=refresh_token",
                status=400,
                corpo_json={"msg": "Refresh revogado"},
            )
            servico = ServicoSubmissao(caminho_repo_base=repo_dir, url_supabase=srv.url_base)

            with pytest.raises(ErroSubmissao) as info:
                servico.submeter_sugestao(
                    caminho_database_croqui=croqui_dir,
                    id_croqui="bau",
                    titulo="Titulo",
                    descricao="Desc",
                    sessao=sessao,
                )
            assert "Sessão expirada" in str(info.value)

    def teste_submeter_sugestao_com_branch_existente_local_e_remota(self, tmp_path: Path) -> None:
        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_basico(tmp_path)
        local.create_reference("refs/heads/sugestao-bau-existente1", c0_oid, force=True)

        croqui_dir = tmp_path / "croqui" / "database" / "bau"
        croqui_dir.mkdir(parents=True)
        (croqui_dir / "croqui.yaml").write_text("nome: Bau Atualizado\n", encoding="utf-8")

        sessao = SessaoUsuario(
            email="autor@teste.com",
            nome_completo="Autor Teste",
            jwt_supabase="jwt_123",
            token_atualizacao="ref_123",
        )

        with ServidorHttpCoreFake() as srv:
            srv.registrar_manipulador(
                "GET", "/auth/v1/user", lambda _r: RespostaHttpCore.de_json({"id": "123"})
            )
            srv.registrar_manipulador(
                "POST",
                "/functions/v1/create-pr",
                lambda _r: RespostaHttpCore.de_json(
                    {"pr_number": 7, "pr_url": "https://github.com/test/pr/7"}
                ),
            )
            servico = ServicoSubmissao(
                caminho_repo_base=local_dir,
                url_supabase=srv.url_base,
                url_git_proxy=str(bare_dir),
            )

            # 1. Branch já existe localmente
            res1 = servico.submeter_sugestao(
                caminho_database_croqui=croqui_dir,
                id_croqui="bau",
                titulo="Titulo",
                descricao="Desc",
                sessao=sessao,
                branch_existente="sugestao-bau-existente1",
            )
            assert res1.nome_branch == "sugestao-bau-existente1"
            assert "refs/heads/sugestao-bau-existente1" in bare.references

            # 2. Branch existe apenas na referência remota (origin/<branch>)
            local.create_reference(
                "refs/remotes/origin/sugestao-bau-remota1",
                c0_oid,
                force=True,
            )
            (croqui_dir / "croqui.yaml").write_text("nome: Bau 2\n", encoding="utf-8")
            res2 = servico.submeter_sugestao(
                caminho_database_croqui=croqui_dir,
                id_croqui="bau",
                titulo="Titulo 2",
                descricao="Desc 2",
                sessao=sessao,
                branch_existente="sugestao-bau-remota1",
            )
            assert res2.nome_branch == "sugestao-bau-remota1"
            assert "refs/heads/sugestao-bau-remota1" in bare.references

            # 3. Branch inexistente local e remotamente (com e sem remote origin) -> falha explícita
            with pytest.raises(ErroSubmissao, match="Não foi possível localizar"):
                servico.submeter_sugestao(
                    caminho_database_croqui=croqui_dir,
                    id_croqui="bau",
                    titulo="Titulo 3",
                    descricao="Desc 3",
                    sessao=sessao,
                    branch_existente="sugestao-bau-inexistente",
                )

            local.remotes.delete("origin")
            with pytest.raises(ErroSubmissao, match="Não foi possível localizar"):
                servico.submeter_sugestao(
                    caminho_database_croqui=croqui_dir,
                    id_croqui="bau",
                    titulo="Titulo 4",
                    descricao="Desc 4",
                    sessao=sessao,
                    branch_existente="sugestao-bau-inexistente-sem-origin",
                )

    def teste_submeter_sugestao_falha_sem_refs_heads_main_repo_vazio_ou_ref_invalida(
        self, tmp_path: Path
    ) -> None:
        """Sem `refs/heads/main` válida (outra branch, repo vazio ou blob), falha explicitamente."""
        auth_fake = ClienteAuthSupabaseFake()
        auth_fake.usuarios_por_jwt["jwt_ok"] = {"id": "u1", "email": "a@a.com"}
        sessao = SessaoUsuario(
            email="a@a.com",
            nome_completo="Autor",
            jwt_supabase="jwt_ok",
            token_atualizacao="ref_ok",
        )
        croqui_dir = tmp_path / "croqui"
        croqui_dir.mkdir()
        (croqui_dir / "croqui.yaml").write_text("nome: Teste\n", encoding="utf-8")

        # 1. Repo apenas com refs/heads/outra e origin/main (sem refs/heads/main)
        repo_sem_main_dir = tmp_path / "repo_sem_main"
        repo_sem_main = pygit2.init_repository(str(repo_sem_main_dir), initial_head="outra")
        (repo_sem_main_dir / "README.md").write_text("# Sem Main\n", encoding="utf-8")
        repo_sem_main.index.add_all()
        repo_sem_main.index.write()
        commit = repo_sem_main.create_commit(
            "refs/heads/outra",
            pygit2.Signature("A", "a@a.com"),
            pygit2.Signature("A", "a@a.com"),
            "init",
            repo_sem_main.index.write_tree(),
            [],
        )
        repo_sem_main.set_head("refs/heads/outra")
        repo_sem_main.create_reference("refs/remotes/origin/main", commit)

        servico_sem_main = ServicoSubmissao(
            caminho_repo_base=repo_sem_main_dir, cliente_auth=auth_fake
        )
        with pytest.raises(ErroSubmissao, match="refs/heads/main"):
            servico_sem_main.submeter_sugestao(
                caminho_database_croqui=croqui_dir,
                id_croqui="bau",
                titulo="T",
                descricao="D",
                sessao=sessao,
            )

        # 2. Repositório vazio sem commits
        repo_vazio_dir = tmp_path / "repo_vazio"
        pygit2.init_repository(str(repo_vazio_dir), False)
        servico_vazio = ServicoSubmissao(caminho_repo_base=repo_vazio_dir, cliente_auth=auth_fake)
        with pytest.raises(ErroSubmissao, match="Não foi possível determinar o commit base"):
            servico_vazio.submeter_sugestao(
                caminho_database_croqui=croqui_dir,
                id_croqui="bau",
                titulo="T",
                descricao="D",
                sessao=sessao,
            )

        # 3. refs/heads/main apontando para blob (não-commit)
        repo_blob_dir = tmp_path / "repo_ref_invalida"
        repo_blob = pygit2.init_repository(str(repo_blob_dir), initial_head="main")
        blob_oid = repo_blob.create_blob(b"conteudo nao commit")
        repo_blob.create_reference("refs/heads/main", blob_oid, force=True)
        servico_blob = ServicoSubmissao(caminho_repo_base=repo_blob_dir, cliente_auth=auth_fake)
        with pytest.raises(ErroSubmissao, match="Não foi possível determinar o commit base"):
            servico_blob.submeter_sugestao(
                caminho_database_croqui=croqui_dir,
                id_croqui="bau",
                titulo="T",
                descricao="D",
                sessao=sessao,
            )

    def teste_obter_arquivos_modificados_apenas_retorna_arquivos_alterados_adicionados_ou_removidos(
        self, tmp_path: Path
    ) -> None:
        repo_dir = tmp_path / "repo"
        repo_dir.mkdir()
        base_croqui_dir = repo_dir / "database" / "meu_croqui"
        base_croqui_dir.mkdir(parents=True)
        (base_croqui_dir / "croqui.yaml").write_text("nome: Bau v1\n", encoding="utf-8")
        img_base = base_croqui_dir / "imagens"
        img_base.mkdir()
        (img_base / "foto1.jpg").write_bytes(b"FOTO1_ORIGINAL")
        (img_base / "foto_para_deletar.jpg").write_bytes(b"DELETAR")

        croqui_trabalho = tmp_path / "trabalho" / "database" / "meu_croqui"
        croqui_trabalho.mkdir(parents=True)
        (croqui_trabalho / "croqui.yaml").write_text("nome: Bau v2 (Alterado)\n", encoding="utf-8")
        img_trabalho = croqui_trabalho / "imagens"
        img_trabalho.mkdir()
        (img_trabalho / "foto1.jpg").write_bytes(b"FOTO1_ORIGINAL")
        (img_trabalho / "foto_nova.jpg").write_bytes(b"FOTO_NOVA")

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        modificados = servico.obter_arquivos_modificados(croqui_trabalho, "meu_croqui")

        assert "croqui.yaml" in modificados
        assert "imagens/foto_nova.jpg" in modificados
        assert "imagens/foto_para_deletar.jpg" in modificados
        assert "imagens/foto1.jpg" not in modificados
        assert len(modificados) == 3

    def teste_obter_arquivos_modificados_novo_croqui(self, tmp_path: Path) -> None:
        repo_dir = tmp_path / "repo"
        repo_dir.mkdir()

        croqui_trabalho = tmp_path / "trabalho" / "database" / "novo_setor"
        croqui_trabalho.mkdir(parents=True)
        (croqui_trabalho / "croqui.yaml").write_text("nome: Novo\n", encoding="utf-8")
        (croqui_trabalho / "mapa.png").write_bytes(b"MAPA")

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        modificados = servico.obter_arquivos_modificados(croqui_trabalho, "novo_setor")

        assert sorted(modificados) == ["croqui.yaml", "mapa.png"]

    def teste_obter_arquivos_modificados_sem_alteracoes(self, tmp_path: Path) -> None:
        repo_dir = tmp_path / "repo"
        base_croqui = repo_dir / "database" / "croqui_identico"
        base_croqui.mkdir(parents=True)
        (base_croqui / "croqui.yaml").write_text("nome: Igual\n", encoding="utf-8")

        croqui_trabalho = tmp_path / "trabalho"
        croqui_trabalho.mkdir()
        (croqui_trabalho / "croqui.yaml").write_text("nome: Igual\n", encoding="utf-8")

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        modificados = servico.obter_arquivos_modificados(croqui_trabalho, "croqui_identico")
        assert modificados == []

    def teste_obter_arquivos_modificados_diretorio_invalido(self, tmp_path: Path) -> None:
        servico = ServicoSubmissao(caminho_repo_base=tmp_path)
        assert servico.obter_arquivos_modificados(Path("/diretorio/inexistente"), "id") == []


class TesteTelemetriaSubmissaoIntegracao:
    """Testes de integração para captura e reporte de falhas no ServicoSubmissao via TransporteSentryFake."""

    def teste_falha_push_proxy_dispara_telemetria_git_proxy(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo_dir = tmp_path / "repo"
        inicializar_repo_local(repo_dir)

        caminho_db = tmp_path / "database" / "croqui_teste"
        caminho_db.mkdir(parents=True)
        (caminho_db / "croqui.yaml").write_text("nome: Croqui Teste\n", encoding="utf-8")

        sessao = SessaoUsuario(
            email="autor@aresta.local",
            nome_completo="Autor Teste",
            jwt_supabase="jwt_valido",
            token_atualizacao="refresh_valido",
        )

        with (
            ServidorHttpCoreFake() as srv,
            _telemetria_capturada(monkeypatch) as transporte,
        ):
            srv.adicionar_resposta("GET", "/auth/v1/user", corpo_json={"id": "u1"}, status=200)
            srv.registrar_manipulador(
                "GET",
                "/functions/v1/git-proxy/",
                lambda _req: RespostaHttpCore.de_texto("HTTP 500 no Proxy", status=500),
                por_prefixo=True,
            )
            servico = ServicoSubmissao(caminho_repo_base=repo_dir, url_supabase=srv.url_base)

            with pytest.raises(ErroSubmissao) as excinfo:
                servico.submeter_sugestao(
                    caminho_database_croqui=caminho_db,
                    id_croqui="croqui_teste",
                    titulo="Adicionando nova via",
                    descricao="Detalhes",
                    sessao=sessao,
                )
            assert "Proxy" in str(excinfo.value)

        eventos = [
            e for e in transporte.eventos if e.get("tags", {}).get("etapa_falha") == "push_proxy"
        ]
        assert len(eventos) == 1
        assert eventos[0]["tags"]["id_croqui"] == "croqui_teste"
        assert eventos[0]["tags"]["categoria_erro"] == "git_proxy"
        breadcrumbs = eventos[0].get("breadcrumbs", {}).get("values", [])
        assert any(b.get("category") == "submissao_pr" for b in breadcrumbs)

    def teste_falha_edge_function_create_pr_dispara_telemetria_github_api(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        bare_dir, _, local_dir, _, _ = _criar_ambiente_bare_basico(tmp_path)

        caminho_db = tmp_path / "database" / "croqui_teste"
        caminho_db.mkdir(parents=True)
        (caminho_db / "croqui.yaml").write_text("nome: Croqui Teste\n", encoding="utf-8")

        sessao = SessaoUsuario(
            email="autor@aresta.local",
            nome_completo="Autor Teste",
            jwt_supabase="jwt_valido",
            token_atualizacao="refresh_valido",
        )

        with (
            ServidorHttpCoreFake() as srv,
            _telemetria_capturada(monkeypatch) as transporte,
        ):
            srv.adicionar_resposta("GET", "/auth/v1/user", corpo_json={"id": "u1"}, status=200)
            # Resposta com Content-Encoding: gzip corrompido dispara ContentDecodingError real em requests.post
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                status=200,
                corpo_bytes=b"gzip-corrompido",
                cabecalhos={"Content-Encoding": "gzip"},
            )
            servico = ServicoSubmissao(
                caminho_repo_base=local_dir,
                url_supabase=srv.url_base,
                url_git_proxy=str(bare_dir),
            )

            with pytest.raises(ErroSubmissao):
                servico.submeter_sugestao(
                    caminho_database_croqui=caminho_db,
                    id_croqui="croqui_teste",
                    titulo="Adicionando via",
                    descricao="Desc",
                    sessao=sessao,
                )

        eventos = [
            e for e in transporte.eventos if e.get("tags", {}).get("etapa_falha") == "abertura_pr"
        ]
        assert len(eventos) == 1
        assert eventos[0]["tags"]["categoria_erro"] == "github_api"
        assert eventos[0]["tags"]["id_croqui"] == "croqui_teste"

    def teste_falha_commit_sugestao_dispara_telemetria_git_local(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo_dir = tmp_path / "repo"
        inicializar_repo_local(repo_dir)
        auth_fake = ClienteAuthSupabaseFake()
        auth_fake.usuarios_por_jwt["jwt_valido"] = {"id": "u1", "email": "autor@aresta.local"}
        servico = ServicoSubmissao(caminho_repo_base=repo_dir, cliente_auth=auth_fake)

        caminho_db = tmp_path / "database" / "croqui_teste"
        caminho_db.mkdir(parents=True)
        (caminho_db / "croqui.yaml").write_text("nome: Croqui Teste\n", encoding="utf-8")

        # Nome vazio dispara ValueError real em pygit2.Signature durante a criação do commit
        sessao = SessaoUsuario(
            email="autor@aresta.local",
            nome_completo="",
            jwt_supabase="jwt_valido",
            token_atualizacao="refresh_valido",
        )

        with _telemetria_capturada(monkeypatch) as transporte:
            with pytest.raises(ErroSubmissao) as excinfo:
                servico.submeter_sugestao(
                    caminho_database_croqui=caminho_db,
                    id_croqui="croqui_teste",
                    titulo="Titulo",
                    descricao="Desc",
                    sessao=sessao,
                )
            assert "commit assinado" in str(excinfo.value)

        eventos = [
            e for e in transporte.eventos if e.get("tags", {}).get("etapa_falha") == "commit_local"
        ]
        assert len(eventos) == 1
        assert eventos[0]["tags"]["categoria_erro"] == "git_local"
        assert eventos[0]["tags"]["id_croqui"] == "croqui_teste"

    def teste_fazer_push_proxy_falha_autenticacao(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _, _, local_dir, local, c0_oid = _criar_ambiente_bare_basico(tmp_path)
        nome_branch = "edicao-croqui_xyz-abcdef12"
        local.create_reference(f"refs/heads/{nome_branch}", c0_oid, force=True)

        with (
            ServidorHttpCoreFake() as srv,
            _telemetria_capturada(monkeypatch) as transporte,
        ):
            srv.registrar_manipulador(
                "GET",
                "/functions/v1/git-proxy/",
                lambda _req: RespostaHttpCore(
                    status=401,
                    corpo=b"",
                    cabecalhos={"WWW-Authenticate": "Basic realm=git-proxy"},
                ),
                por_prefixo=True,
            )
            servico = ServicoSubmissao(caminho_repo_base=local_dir, url_supabase=srv.url_base)

            with pytest.raises(ErroSubmissao) as excinfo:
                servico.fazer_push_proxy(
                    repo=local,
                    nome_branch=nome_branch,
                    jwt="jwt_invalido",
                )
            assert "Falha na autenticação" in str(excinfo.value)

        eventos = [
            e for e in transporte.eventos if e.get("tags", {}).get("etapa_falha") == "push_proxy"
        ]
        assert len(eventos) == 1
        assert eventos[0]["tags"]["categoria_erro"] == "autenticacao"
        assert eventos[0]["tags"]["id_croqui"] == "croqui_xyz"

    def teste_falha_renovacao_sessao_dispara_telemetria_autenticacao(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo_dir = tmp_path / "repo"
        inicializar_repo_local(repo_dir)

        caminho_db = tmp_path / "database" / "croqui_teste"
        caminho_db.mkdir(parents=True)
        (caminho_db / "croqui.yaml").write_text("nome: Croqui Teste\n", encoding="utf-8")

        sessao = SessaoUsuario(
            email="autor@aresta.local",
            nome_completo="Autor Teste",
            jwt_supabase="jwt_expirado",
            token_atualizacao="refresh_invalido",
        )

        with (
            ServidorHttpCoreFake() as srv,
            _telemetria_capturada(monkeypatch) as transporte,
        ):
            srv.adicionar_resposta(
                "GET",
                "/auth/v1/user",
                status=403,
                corpo_json={"code": 403, "error_code": "bad_jwt", "msg": "Token inválido"},
            )
            srv.adicionar_resposta(
                "POST",
                "/auth/v1/token?grant_type=refresh_token",
                status=400,
                corpo_json={"msg": "Refresh token revogado"},
            )
            servico = ServicoSubmissao(caminho_repo_base=repo_dir, url_supabase=srv.url_base)

            with pytest.raises(ErroSubmissao) as excinfo:
                servico.submeter_sugestao(
                    caminho_database_croqui=caminho_db,
                    id_croqui="croqui_teste",
                    titulo="Titulo",
                    descricao="Desc",
                    sessao=sessao,
                )
            assert "Sessão expirada" in str(excinfo.value)

        eventos = [
            e
            for e in transporte.eventos
            if e.get("tags", {}).get("etapa_falha") == "verificacao_auth"
        ]
        assert len(eventos) == 1
        assert eventos[0]["tags"]["categoria_erro"] == "autenticacao"

    def teste_falha_git_local_dispara_telemetria_git_local(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        repo_nao_git = tmp_path / "nao_eh_repo_git"
        repo_nao_git.mkdir()

        auth_fake = ClienteAuthSupabaseFake()
        auth_fake.usuarios_por_jwt["jwt_valido"] = {"id": "u1", "email": "autor@aresta.local"}
        servico = ServicoSubmissao(caminho_repo_base=repo_nao_git, cliente_auth=auth_fake)

        caminho_db = tmp_path / "database" / "croqui_teste"
        caminho_db.mkdir(parents=True)
        (caminho_db / "croqui.yaml").write_text("nome: Croqui Teste\n", encoding="utf-8")

        sessao = SessaoUsuario(
            email="autor@aresta.local",
            nome_completo="Autor Teste",
            jwt_supabase="jwt_valido",
            token_atualizacao="refresh_valido",
        )

        with _telemetria_capturada(monkeypatch) as transporte:
            with pytest.raises(ErroSubmissao):
                servico.submeter_sugestao(
                    caminho_database_croqui=caminho_db,
                    id_croqui="croqui_teste",
                    titulo="Titulo",
                    descricao="Desc",
                    sessao=sessao,
                )

        eventos = [
            e for e in transporte.eventos if e.get("tags", {}).get("etapa_falha") == "commit_local"
        ]
        assert len(eventos) == 1
        assert eventos[0]["tags"]["categoria_erro"] == "git_local"


class TesteSincronizacaoPRServico:
    """Testes comportamentais para sincronização bidirecional e resolução de conflitos via bare Git real."""

    def teste_verificar_atualizacoes_remotas_pr_sem_remote_lanca_erro(self, tmp_path: Path) -> None:
        repo_dir = tmp_path / "repo"
        inicializar_repo_local(repo_dir)
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

        with pytest.raises(ErroSubmissao, match="Remote 'origin' não configurado"):
            servico.verificar_atualizacoes_remotas_pr(
                id_croqui="bau",
                nome_branch="edicao-bau-1234",
                nome_remote="origin",
            )

    def teste_verificar_atualizacoes_remotas_pr_falha_fetch_lanca_erro(
        self, tmp_path: Path
    ) -> None:
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        repo.remotes.create("origin", str(tmp_path / "remoto_inexistente.git"))
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

        with pytest.raises(ErroSubmissao, match="Falha ao buscar atualizações remotas"):
            servico.verificar_atualizacoes_remotas_pr(
                id_croqui="bau",
                nome_branch="edicao-bau-1234",
                nome_remote="origin",
            )

    def teste_verificar_atualizacoes_remotas_pr_branch_remota_inexistente(
        self, tmp_path: Path
    ) -> None:
        _, _, local_dir, _, _ = _criar_ambiente_bare_basico(tmp_path)
        servico = ServicoSubmissao(caminho_repo_base=local_dir)

        tem_novidades, sha = servico.verificar_atualizacoes_remotas_pr(
            id_croqui="bau",
            nome_branch="edicao-bau-inexistente",
            nome_remote="origin",
        )
        assert tem_novidades is False
        assert sha is None

    def teste_verificar_atualizacoes_remotas_pr_local_inexistente_retorna_novidades(
        self, tmp_path: Path
    ) -> None:
        _, bare, local_dir, _, c0_oid = _criar_ambiente_bare_basico(tmp_path)
        bare.create_reference("refs/heads/edicao-bau-nova", c0_oid, force=True)

        servico = ServicoSubmissao(caminho_repo_base=local_dir)
        tem_novidades, sha = servico.verificar_atualizacoes_remotas_pr(
            id_croqui="bau",
            nome_branch="edicao-bau-nova",
            nome_remote="origin",
        )
        assert tem_novidades is True
        assert sha == str(c0_oid)

    def teste_verificar_atualizacoes_remotas_pr_mesmo_commit_retorna_sem_novidades(
        self, tmp_path: Path
    ) -> None:
        _, bare, local_dir, local, c0_oid = _criar_ambiente_bare_basico(tmp_path)
        bare.create_reference("refs/heads/edicao-bau-igual", c0_oid, force=True)
        local.create_reference("refs/heads/edicao-bau-igual", c0_oid, force=True)

        servico = ServicoSubmissao(caminho_repo_base=local_dir)
        tem_novidades, sha = servico.verificar_atualizacoes_remotas_pr(
            id_croqui="bau",
            nome_branch="edicao-bau-igual",
            nome_remote="origin",
        )
        assert tem_novidades is False
        assert sha == str(c0_oid)

    def teste_verificar_atualizacoes_remotas_pr_local_a_frente_retorna_sem_novidades(
        self, tmp_path: Path
    ) -> None:
        _, bare, local_dir, local, c0_oid = _criar_ambiente_bare_basico(tmp_path)
        bare.create_reference("refs/heads/edicao-bau-ahead", c0_oid, force=True)
        _criar_arvore_commit_no_repo(
            local,
            "refs/heads/edicao-bau-ahead",
            {"README.md": b"# Aresta DB\n", "database/bau/novo.txt": b"conteudo local\n"},
            [c0_oid],
            "local ahead",
        )

        servico = ServicoSubmissao(caminho_repo_base=local_dir)
        tem_novidades, sha = servico.verificar_atualizacoes_remotas_pr(
            id_croqui="bau",
            nome_branch="edicao-bau-ahead",
            nome_remote="origin",
        )
        assert tem_novidades is False
        assert sha == str(c0_oid)

    def teste_verificar_atualizacoes_remotas_pr_remoto_a_frente_retorna_novidades(
        self, tmp_path: Path
    ) -> None:
        _, bare, local_dir, local, c0_oid = _criar_ambiente_bare_basico(tmp_path)
        local.create_reference("refs/heads/edicao-bau-behind", c0_oid, force=True)
        commit_remoto_oid = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/edicao-bau-behind",
            {"README.md": b"# Aresta DB\n", "database/bau/remoto.txt": b"conteudo remoto\n"},
            [c0_oid],
            "remoto ahead",
        )

        servico = ServicoSubmissao(caminho_repo_base=local_dir)
        tem_novidades, sha = servico.verificar_atualizacoes_remotas_pr(
            id_croqui="bau",
            nome_branch="edicao-bau-behind",
            nome_remote="origin",
        )
        assert tem_novidades is True
        assert sha == str(commit_remoto_oid)

    def teste_sincronizar_pr_remota_sem_novidades_retorna_atualizado(self, tmp_path: Path) -> None:
        _, bare, local_dir, local, c0_oid = _criar_ambiente_bare_basico(tmp_path)
        bare.create_reference("refs/heads/edicao-bau-semnovidades", c0_oid, force=True)
        local.create_reference("refs/heads/edicao-bau-semnovidades", c0_oid, force=True)
        servico = ServicoSubmissao(caminho_repo_base=local_dir)

        pasta_croqui = tmp_path / "croqui_local"
        pasta_croqui.mkdir()

        resultado = servico.sincronizar_pr_remota(
            id_croqui="bau",
            nome_branch="edicao-bau-semnovidades",
            caminho_database_croqui=pasta_croqui,
        )
        assert resultado.status == StatusSincronizacao.ATUALIZADO
        assert resultado.commit_merge == str(c0_oid)
        assert "atualizado" in resultado.mensagem.lower()

    def teste_sincronizar_pr_remota_fast_forward_atualiza_pasta_croqui(
        self, tmp_path: Path
    ) -> None:
        _, bare, local_dir, local, c0_oid = _criar_ambiente_bare_basico(tmp_path)
        c_inicial_oid = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/edicao-bau-ff",
            {"README.md": b"# Aresta DB\n", "database/bau/croqui.yaml": b"nome: Bau Inicial\n"},
            [c0_oid],
            "local inicial",
        )
        local.remotes["origin"].fetch(
            ["+refs/heads/edicao-bau-ff:refs/remotes/origin/edicao-bau-ff"]
        )
        local.create_reference("refs/heads/edicao-bau-ff", c_inicial_oid, force=True)

        commit_remoto_oid = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/edicao-bau-ff",
            {"README.md": b"# Aresta DB\n", "database/bau/croqui.yaml": b"nome: Bau Remoto\n"},
            [c_inicial_oid],
            "remoto ff",
        )

        pasta_croqui = tmp_path / "croqui_local"
        pasta_croqui.mkdir()
        (pasta_croqui / "croqui.yaml").write_text("nome: Bau Inicial\n", encoding="utf-8")

        servico = ServicoSubmissao(caminho_repo_base=local_dir)
        resultado = servico.sincronizar_pr_remota(
            id_croqui="bau",
            nome_branch="edicao-bau-ff",
            caminho_database_croqui=pasta_croqui,
        )
        assert resultado.status == StatusSincronizacao.MESCLADO
        assert (pasta_croqui / "croqui.yaml").read_text(encoding="utf-8") == "nome: Bau Remoto\n"
        assert local.lookup_reference("refs/heads/edicao-bau-ff").target == commit_remoto_oid

    def teste_sincronizar_pr_remota_branch_local_inexistente(self, tmp_path: Path) -> None:
        _, bare, local_dir, local, c0_oid = _criar_ambiente_bare_basico(tmp_path)
        commit_remoto_oid = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/edicao-bau-nova",
            {"README.md": b"# Aresta DB\n", "database/bau/croqui.yaml": b"nome: Bau Remoto Novo\n"},
            [c0_oid],
            "remoto nova",
        )

        pasta_croqui = tmp_path / "croqui_local"
        pasta_croqui.mkdir()

        servico = ServicoSubmissao(caminho_repo_base=local_dir)
        resultado = servico.sincronizar_pr_remota(
            id_croqui="bau",
            nome_branch="edicao-bau-nova",
            caminho_database_croqui=pasta_croqui,
        )
        assert resultado.status == StatusSincronizacao.MESCLADO
        assert (pasta_croqui / "croqui.yaml").read_text(
            encoding="utf-8"
        ) == "nome: Bau Remoto Novo\n"
        assert local.lookup_reference("refs/heads/edicao-bau-nova").target == commit_remoto_oid

    def teste_sincronizar_pr_remota_3way_merge_limpo(self, tmp_path: Path) -> None:
        _, bare, local_dir, local, c0_oid = _criar_ambiente_bare_basico(tmp_path)
        c_loc_oid = _criar_arvore_commit_no_repo(
            local,
            "refs/heads/edicao-bau-limpo",
            {"README.md": b"# Aresta DB\n", "database/bau/local.txt": b"texto local\n"},
            [c0_oid],
            "commit local",
        )
        c_rem_oid = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/edicao-bau-limpo",
            {"README.md": b"# Aresta DB\n", "database/bau/remoto.txt": b"texto remoto\n"},
            [c0_oid],
            "commit remoto",
        )

        pasta_croqui = tmp_path / "croqui_local"
        pasta_croqui.mkdir()
        (pasta_croqui / "local.txt").write_text("texto local\n", encoding="utf-8")

        servico = ServicoSubmissao(caminho_repo_base=local_dir)
        resultado = servico.sincronizar_pr_remota(
            id_croqui="bau",
            nome_branch="edicao-bau-limpo",
            caminho_database_croqui=pasta_croqui,
        )
        assert resultado.status == StatusSincronizacao.MESCLADO
        commit_merge = local.lookup_reference("refs/heads/edicao-bau-limpo").peel(pygit2.Commit)
        assert len(commit_merge.parent_ids) == 2
        assert commit_merge.parent_ids[0] == c_loc_oid
        assert commit_merge.parent_ids[1] == c_rem_oid
        assert (pasta_croqui / "local.txt").read_text(encoding="utf-8") == "texto local\n"
        assert (pasta_croqui / "remoto.txt").read_text(encoding="utf-8") == "texto remoto\n"

    def teste_sincronizar_pr_remota_conflito_nao_altera_pasta_trabalho(
        self, tmp_path: Path
    ) -> None:
        _, bare, local_dir, local, c0_oid = _criar_ambiente_bare_basico(tmp_path)
        c_loc_oid = _criar_arvore_commit_no_repo(
            local,
            "refs/heads/edicao-bau-conflito",
            {"README.md": b"# Aresta DB\n", "database/bau/croqui.yaml": b"nome: Versao Local\n"},
            [c0_oid],
            "commit local",
        )
        _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/edicao-bau-conflito",
            {"README.md": b"# Aresta DB\n", "database/bau/croqui.yaml": b"nome: Versao Remota\n"},
            [c0_oid],
            "commit remoto",
        )

        pasta_croqui = tmp_path / "croqui_local"
        pasta_croqui.mkdir()
        (pasta_croqui / "croqui.yaml").write_text("nome: Versao Local\n", encoding="utf-8")

        servico = ServicoSubmissao(caminho_repo_base=local_dir)
        resultado = servico.sincronizar_pr_remota(
            id_croqui="bau",
            nome_branch="edicao-bau-conflito",
            caminho_database_croqui=pasta_croqui,
        )
        assert resultado.status == StatusSincronizacao.CONFLITO
        assert any("croqui.yaml" in a for a in resultado.arquivos_conflito)
        assert (pasta_croqui / "croqui.yaml").read_text(encoding="utf-8") == "nome: Versao Local\n"
        assert local.lookup_reference("refs/heads/edicao-bau-conflito").target == c_loc_oid

    def teste_resolver_conflito_pr_manter_local(self, tmp_path: Path) -> None:
        _, bare, local_dir, local, c0_oid = _criar_ambiente_bare_basico(tmp_path)
        c_loc_oid = _criar_arvore_commit_no_repo(
            local,
            "refs/heads/edicao-bau-res-local",
            {"README.md": b"# Aresta DB\n", "database/bau/croqui.yaml": b"nome: Versao Local\n"},
            [c0_oid],
            "local",
        )
        c_rem_oid = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/edicao-bau-res-local",
            {"README.md": b"# Aresta DB\n", "database/bau/croqui.yaml": b"nome: Versao Remota\n"},
            [c0_oid],
            "remoto",
        )
        local.remotes["origin"].fetch(
            ["+refs/heads/edicao-bau-res-local:refs/remotes/origin/edicao-bau-res-local"]
        )

        pasta_croqui = tmp_path / "croqui_local"
        pasta_croqui.mkdir()
        (pasta_croqui / "croqui.yaml").write_text("nome: Versao Local\n", encoding="utf-8")

        servico = ServicoSubmissao(caminho_repo_base=local_dir)
        resultado = servico.resolver_conflito_pr(
            id_croqui="bau",
            nome_branch="edicao-bau-res-local",
            caminho_database_croqui=pasta_croqui,
            manter_local=True,
        )
        assert resultado.status == StatusSincronizacao.MESCLADO
        commit_merge = local.lookup_reference("refs/heads/edicao-bau-res-local").peel(pygit2.Commit)
        assert commit_merge.parent_ids == [c_loc_oid, c_rem_oid]
        assert (pasta_croqui / "croqui.yaml").read_text(encoding="utf-8") == "nome: Versao Local\n"

    def teste_resolver_conflito_pr_adotar_remoto(self, tmp_path: Path) -> None:
        _, bare, local_dir, local, c0_oid = _criar_ambiente_bare_basico(tmp_path)
        c_loc_oid = _criar_arvore_commit_no_repo(
            local,
            "refs/heads/edicao-bau-res-remoto",
            {"README.md": b"# Aresta DB\n", "database/bau/croqui.yaml": b"nome: Versao Local\n"},
            [c0_oid],
            "local",
        )
        c_rem_oid = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/edicao-bau-res-remoto",
            {"README.md": b"# Aresta DB\n", "database/bau/croqui.yaml": b"nome: Versao Remota\n"},
            [c0_oid],
            "remoto",
        )
        local.remotes["origin"].fetch(
            ["+refs/heads/edicao-bau-res-remoto:refs/remotes/origin/edicao-bau-res-remoto"]
        )

        pasta_croqui = tmp_path / "croqui_local"
        pasta_croqui.mkdir()
        (pasta_croqui / "croqui.yaml").write_text("nome: Versao Local\n", encoding="utf-8")

        servico = ServicoSubmissao(caminho_repo_base=local_dir)
        resultado = servico.resolver_conflito_pr(
            id_croqui="bau",
            nome_branch="edicao-bau-res-remoto",
            caminho_database_croqui=pasta_croqui,
            manter_local=False,
        )
        assert resultado.status == StatusSincronizacao.MESCLADO
        commit_merge = local.lookup_reference("refs/heads/edicao-bau-res-remoto").peel(
            pygit2.Commit
        )
        assert commit_merge.parent_ids == [c_loc_oid, c_rem_oid]
        assert (pasta_croqui / "croqui.yaml").read_text(encoding="utf-8") == "nome: Versao Remota\n"

    def teste_resolver_conflito_pr_usa_assinatura_da_sessao_e_fallback_sem_config_git(
        self, tmp_path: Path
    ) -> None:
        _, bare, local_dir, local, c0_oid = _criar_ambiente_bare_basico(tmp_path)
        nome_br = "edicao-bau-assinatura"
        _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{nome_br}",
            {"README.md": b"# Aresta DB\n", "database/bau/croqui.yaml": b"nome: Remoto\n"},
            [c0_oid],
            "remoto",
        )
        local.remotes["origin"].fetch([f"+refs/heads/{nome_br}:refs/remotes/origin/{nome_br}"])

        pasta_croqui = tmp_path / "croqui_local"
        pasta_croqui.mkdir()
        (pasta_croqui / "croqui.yaml").write_text("nome: Local\n", encoding="utf-8")

        servico = ServicoSubmissao(caminho_repo_base=local_dir)

        # 1. Com SessaoUsuario ativa -> assina com nome e e-mail da sessão
        sessao = SessaoUsuario(
            email="escalador@teste.local",
            nome_completo="Escalador da Montanha",
            jwt_supabase="jwt",
            token_atualizacao="ref",
        )
        servico.resolver_conflito_pr(
            id_croqui="bau",
            nome_branch=nome_br,
            caminho_database_croqui=pasta_croqui,
            manter_local=True,
            sessao=sessao,
        )
        commit_sessao = local.lookup_reference(f"refs/heads/{nome_br}").peel(pygit2.Commit)
        assert commit_sessao.author.name == "Escalador da Montanha"
        assert commit_sessao.author.email == "escalador@teste.local"

        # 2. Sem sessão e com user.name/user.email vazios no config local -> fallback Aresta Editor
        local.config["user.name"] = ""
        local.config["user.email"] = ""
        servico.resolver_conflito_pr(
            id_croqui="bau",
            nome_branch=nome_br,
            caminho_database_croqui=pasta_croqui,
            manter_local=True,
            sessao=None,
        )
        commit_vazio = local.lookup_reference(f"refs/heads/{nome_br}").peel(pygit2.Commit)
        assert commit_vazio.author.name == "Aresta Editor"
        assert commit_vazio.author.email == "editor@aresta.local"

        # 3. Sem sessão e sem chaves user.name/user.email (KeyError real com config global isolada)
        del local.config["user.name"]
        del local.config["user.email"]
        with _isolar_config_git_global(tmp_path / "git_config_vazia"):
            servico.resolver_conflito_pr(
                id_croqui="bau",
                nome_branch=nome_br,
                caminho_database_croqui=pasta_croqui,
                manter_local=False,
                sessao=None,
            )
        commit_sem_cfg = local.lookup_reference(f"refs/heads/{nome_br}").peel(pygit2.Commit)
        assert commit_sem_cfg.author.name == "Aresta Editor"
        assert commit_sem_cfg.author.email == "editor@aresta.local"

    def teste_obter_arquivos_modificados_e_espelhar_ignoram_diferenca_crlf_lf(
        self, tmp_path: Path
    ) -> None:
        """Garante que diferenças puras de CRLF vs LF em arquivos de texto são ignoradas na submissão."""
        repo_base = tmp_path / "repo_base"
        base_croqui = repo_base / "database" / "bau"
        base_croqui.mkdir(parents=True)

        arq_base_intacto = base_croqui / "setor_1.md"
        arq_base_intacto.write_bytes(b"---\r\nnome: Setor 1\r\n---\r\nCorpo igual\r\n")
        (base_croqui / "setor_2.md").write_bytes(b"---\r\nnome: Setor 2\r\n---\r\nCorpo antigo\r\n")
        (base_croqui / "invalido.md").write_bytes(b"\xff\xfe\x00")
        (base_croqui / "foto.webp").write_bytes(b"WEBP_BYTES")
        (base_croqui / "foto_mod.webp").write_bytes(b"WEBP_ANTIGO")

        origem = tmp_path / "origem_experimental"
        origem.mkdir(parents=True)
        (origem / "setor_1.md").write_bytes(b"---\nnome: Setor 1\n---\nCorpo igual\n")
        (origem / "setor_2.md").write_bytes(b"---\nnome: Setor 2\n---\nCorpo novo\n")
        (origem / "invalido.md").write_bytes(b"\xff\xfe\x01")
        (origem / "foto.webp").write_bytes(b"WEBP_BYTES")
        (origem / "foto_mod.webp").write_bytes(b"WEBP_NOVO")

        servico = ServicoSubmissao(caminho_repo_base=repo_base)
        modificados = servico.obter_arquivos_modificados(origem, "bau")
        assert modificados == ["foto_mod.webp", "invalido.md", "setor_2.md"]

        mtime_antigo = 1_600_000_000
        os.utime(arq_base_intacto, (mtime_antigo, mtime_antigo))
        servico.sincronizar_arquivos_croqui(origem, repo_base, "bau")
        assert int(arq_base_intacto.stat().st_mtime) == mtime_antigo
        assert (base_croqui / "setor_2.md").read_bytes() == b"---\nnome: Setor 2\n---\nCorpo novo\n"


class TesteAutoMergeESincronizacaoSeguraB1:
    """Testes comportamentais sem mocks internos para a Frente B1 (PEA-0043)."""

    def teste_auto_merge_nova_pr_mescla_limpo_grava_delta_e_atualiza_commit_base_sha(
        self, tmp_path: Path
    ) -> None:
        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
        assert isinstance(c0, pygit2.Commit)

        c1_oid = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/main",
            {
                "database/bau/setor_b.md": b"Linha B atualizada na main\n",
                "database/bau/imagens/nova_main.png": b"IMG_MAIN",
            },
            [c0_oid],
            "Atualiza setor B na main",
            arvore_base=c0.tree,
            remover=[
                "database/bau/imagens/obsoleta.png",
                "database/bau/imagens/sub/removida.png",
            ],
        )
        local.remotes["origin"].fetch(["+refs/heads/main:refs/remotes/origin/main"])
        local.create_reference("refs/heads/main", c1_oid, force=True)

        ws_dir, db_dir = _criar_workspace_rascunho_b1(
            tmp_path,
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\r\nultima_migracao: 1\r\nnome: Pedra do Bau\r\n",
                "setor_a.md": b"Linha A editada pelo usuario\n",
                "setor_b.md": b"Linha B base\n",
                "nota_invalida.md": b"\xff\xfe\x00binario",
                ".oculto": b"ignorar",
                "imagens/foto_manter.png": b"IMG_MANTER",
                "imagens/obsoleta.png": b"IMG_OBSOLETA",
                "imagens/sub/removida.png": b"IMG_SUB",
            },
        )
        foto_manter = db_dir / "imagens" / "foto_manter.png"
        mtime_antigo = 1_650_000_000
        os.utime(foto_manter, (mtime_antigo, mtime_antigo))

        auth_fake = ClienteAuthSupabaseFake()
        auth_fake.usuarios_por_jwt["jwt_ok"] = {"id": "u1", "email": "autor@aresta.local"}
        sessao = SessaoUsuario(
            email="autor@aresta.local",
            nome_completo="Autor Aresta",
            jwt_supabase="jwt_ok",
            token_atualizacao="ref_ok",
        )

        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_json={
                    "sucesso": True,
                    "pr_number": 201,
                    "pr_url": "https://github.com/aresta-climb/aresta_db/pull/201",
                },
                status=200,
            )

            servico = ServicoSubmissao(
                caminho_repo_base=local_dir,
                url_supabase=srv.url_base,
                cliente_auth=auth_fake,
                url_git_proxy=str(bare_dir),
            )

            resultado = servico.submeter_sugestao(
                caminho_database_croqui=db_dir,
                id_croqui="bau",
                titulo="Atualizacao setor A",
                descricao="Adiciona texto no setor A",
                sessao=sessao,
                commit_base_sha=str(c0_oid),
            )

        assert resultado.sucesso is True
        assert resultado.houve_auto_merge is True
        assert resultado.commit_base_sha_atualizado == str(c1_oid)
        assert ExperimentalWorkspace(ws_dir).obter_commit_base_sha() == str(c1_oid)

        commit_remoto = bare.lookup_reference(f"refs/heads/{resultado.nome_branch}").peel(
            pygit2.Commit
        )
        assert commit_remoto.parent_ids == [c1_oid]

        assert int(foto_manter.stat().st_mtime) == mtime_antigo
        assert (db_dir / "setor_a.md").read_bytes() == b"Linha A editada pelo usuario\n"
        assert (db_dir / "setor_b.md").read_bytes() == b"Linha B atualizada na main\n"
        assert (db_dir / "imagens" / "nova_main.png").read_bytes() == b"IMG_MAIN"
        assert not (db_dir / "imagens" / "obsoleta.png").exists()
        assert not (db_dir / "imagens" / "sub").exists()

    def teste_auto_merge_pr_existente_cria_merge_commit_tip_head_e_push_fast_forward(
        self, tmp_path: Path
    ) -> None:
        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
        assert isinstance(c0, pygit2.Commit)

        nome_branch = "edicao-bau-pr123456"
        c_tip_oid = _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{nome_branch}",
            {"database/bau/setor_a.md": b"Linha A v1 da PR\n"},
            [c0_oid],
            "Primeiro commit da PR",
            arvore_base=c0.tree,
        )
        c1_oid = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/main",
            {"database/bau/setor_b.md": b"Linha B v2 da main\n"},
            [c0_oid],
            "Commit paralelo na main",
            arvore_base=c0.tree,
        )

        local.remotes["origin"].fetch(["+refs/heads/main:refs/remotes/origin/main"])
        local.create_reference("refs/heads/main", c1_oid, force=True)

        ws_dir, db_dir = _criar_workspace_rascunho_b1(
            tmp_path,
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau\n",
                "setor_a.md": b"Linha A v2 editada na PR\n",
                "setor_b.md": b"Linha B base\n",
                "imagens/foto_manter.png": b"IMG_MANTER",
                "imagens/obsoleta.png": b"IMG_OBSOLETA",
                "imagens/sub/removida.png": b"IMG_SUB",
            },
        )

        auth_fake = ClienteAuthSupabaseFake()
        auth_fake.usuarios_por_jwt["jwt_ok"] = {"id": "u1", "email": "autor@aresta.local"}
        sessao = SessaoUsuario(
            email="autor@aresta.local",
            nome_completo="Autor Aresta",
            jwt_supabase="jwt_ok",
            token_atualizacao="ref_ok",
        )

        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_json={
                    "sucesso": True,
                    "pr_number": 202,
                    "pr_url": "https://github.com/aresta-climb/aresta_db/pull/202",
                },
                status=200,
            )
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_json={
                    "sucesso": True,
                    "pr_number": 202,
                    "pr_url": "https://github.com/aresta-climb/aresta_db/pull/202",
                },
                status=200,
            )

            servico = ServicoSubmissao(
                caminho_repo_base=local_dir,
                url_supabase=srv.url_base,
                cliente_auth=auth_fake,
                url_git_proxy=str(bare_dir),
            )

            resultado = servico.submeter_sugestao(
                caminho_database_croqui=db_dir,
                id_croqui="bau",
                titulo="Atualiza PR existente",
                descricao="Segunda rodada",
                sessao=sessao,
                branch_existente=nome_branch,
                commit_base_sha=str(c0_oid),
            )

            assert resultado.sucesso is True
            assert resultado.houve_auto_merge is True
            assert resultado.commit_base_sha_atualizado == str(c1_oid)
            assert ExperimentalWorkspace(ws_dir).obter_commit_base_sha() == str(c1_oid)

            commit_pr_bare = bare.lookup_reference(f"refs/heads/{nome_branch}").peel(pygit2.Commit)
            assert commit_pr_bare.parent_ids == [c_tip_oid, c1_oid]

            # Reenvio imediato com o mesmo conteúdo após merge -> sem_alteracoes
            res_igual = servico.submeter_sugestao(
                caminho_database_croqui=db_dir,
                id_croqui="bau",
                titulo="Sem novas mudancas",
                descricao="Igual",
                sessao=sessao,
                branch_existente=nome_branch,
                commit_base_sha=str(c0_oid),
            )
            assert res_igual.sem_alteracoes is True

            # Nova edição com tip já descendente de main -> pai único [commit_pr_bare]
            (db_dir / "setor_a.md").write_bytes(b"Linha A v3 apos merge\n")
            res_v3 = servico.submeter_sugestao(
                caminho_database_croqui=db_dir,
                id_croqui="bau",
                titulo="Terceira rodada",
                descricao="Ja descendente da main",
                sessao=sessao,
                branch_existente=nome_branch,
                commit_base_sha=str(c0_oid),
            )
            assert res_v3.sucesso is True
            commit_v3 = bare.lookup_reference(f"refs/heads/{nome_branch}").peel(pygit2.Commit)
            assert commit_v3.parent_ids == [commit_pr_bare.id]

    def teste_auto_merge_conflito_nova_pr_e_pr_existente_ancoram_sem_tocar_rascunho(
        self, tmp_path: Path
    ) -> None:
        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
        assert isinstance(c0, pygit2.Commit)

        c1_oid = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/main",
            {"database/bau/croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau Main\n"},
            [c0_oid],
            "Altera nome na main",
            arvore_base=c0.tree,
        )
        local.remotes["origin"].fetch(["+refs/heads/main:refs/remotes/origin/main"])
        local.create_reference("refs/heads/main", c1_oid, force=True)

        ws_dir, db_dir = _criar_workspace_rascunho_b1(
            tmp_path,
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau Usuario\n",
                "setor_a.md": b"Linha A base\n",
                "setor_b.md": b"Linha B base\n",
                "imagens/foto_manter.png": b"IMG_MANTER",
                "imagens/obsoleta.png": b"IMG_OBSOLETA",
                "imagens/sub/removida.png": b"IMG_SUB",
            },
        )

        auth_fake = ClienteAuthSupabaseFake()
        auth_fake.usuarios_por_jwt["jwt_ok"] = {"id": "u1", "email": "autor@aresta.local"}
        sessao = SessaoUsuario(
            email="autor@aresta.local",
            nome_completo="Autor Aresta",
            jwt_supabase="jwt_ok",
            token_atualizacao="ref_ok",
        )

        with ServidorHttpCoreFake() as srv:
            srv.registrar_manipulador(
                "POST",
                "/functions/v1/create-pr",
                lambda _req: RespostaHttpCore.de_json(
                    {
                        "sucesso": True,
                        "pr_number": 203,
                        "pr_url": "https://github.com/aresta-climb/aresta_db/pull/203",
                    },
                    status=200,
                ),
            )
            servico = ServicoSubmissao(
                caminho_repo_base=local_dir,
                url_supabase=srv.url_base,
                cliente_auth=auth_fake,
                url_git_proxy=str(bare_dir),
            )

            # 1. Nova PR com conflito -> ancora em c0_oid, sem tocar no rascunho nem em commit_base_sha
            res_nova = servico.submeter_sugestao(
                caminho_database_croqui=db_dir,
                id_croqui="bau",
                titulo="Conflito nova PR",
                descricao="Ancora em c0",
                sessao=sessao,
                commit_base_sha=str(c0_oid),
            )
            assert res_nova.sucesso is True
            assert res_nova.houve_auto_merge is False
            assert res_nova.commit_base_sha_atualizado is None
            assert ExperimentalWorkspace(ws_dir).obter_commit_base_sha() == str(c0_oid)
            commit_nova = bare.lookup_reference(f"refs/heads/{res_nova.nome_branch}").peel(
                pygit2.Commit
            )
            assert commit_nova.parent_ids == [c0_oid]
            assert (db_dir / "croqui.yaml").read_bytes() == (
                b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau Usuario\n"
            )

            # 2. PR existente sem novas alterações sob conflito -> sem_alteracoes
            res_pr_sem_diff = servico.submeter_sugestao(
                caminho_database_croqui=db_dir,
                id_croqui="bau",
                titulo="Sem mudanca adicional",
                descricao="Mesmo conteudo",
                sessao=sessao,
                branch_existente=res_nova.nome_branch,
                commit_base_sha=str(c0_oid),
            )
            assert res_pr_sem_diff.sem_alteracoes is True

            # 3. PR existente com nova edição sob conflito -> ancora em commit_nova.id
            (db_dir / "croqui.yaml").write_bytes(
                b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau Usuario v2\n"
            )
            res_pr_conflito = servico.submeter_sugestao(
                caminho_database_croqui=db_dir,
                id_croqui="bau",
                titulo="Nova edicao sob conflito",
                descricao="Ancora no tip da PR",
                sessao=sessao,
                branch_existente=res_nova.nome_branch,
                commit_base_sha=str(c0_oid),
            )
            assert res_pr_conflito.sucesso is True
            assert res_pr_conflito.houve_auto_merge is False
            assert res_pr_conflito.commit_base_sha_atualizado is None
            commit_tip_atual = bare.lookup_reference(f"refs/heads/{res_nova.nome_branch}").peel(
                pygit2.Commit
            )
            assert commit_tip_atual.parent_ids == [commit_nova.id]

    def teste_auto_merge_sem_alteracoes_em_relacao_ao_base_ou_head(self, tmp_path: Path) -> None:
        _, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
        assert isinstance(c0, pygit2.Commit)
        c1_oid = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/main",
            {"database/bau/setor_a.md": b"Linha A igual a main\n"},
            [c0_oid],
            "Atualiza setor A na main",
            arvore_base=c0.tree,
        )
        local.remotes["origin"].fetch(["+refs/heads/main:refs/remotes/origin/main"])
        local.create_reference("refs/heads/main", c1_oid, force=True)

        _, db_dir = _criar_workspace_rascunho_b1(
            tmp_path,
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau\n",
                "setor_a.md": b"Linha A base\n",
                "setor_b.md": b"Linha B base\n",
                "imagens/foto_manter.png": b"IMG_MANTER",
                "imagens/obsoleta.png": b"IMG_OBSOLETA",
                "imagens/sub/removida.png": b"IMG_SUB",
            },
        )
        auth_fake = ClienteAuthSupabaseFake()
        auth_fake.usuarios_por_jwt["jwt_ok"] = {"id": "u1", "email": "autor@aresta.local"}
        servico = ServicoSubmissao(caminho_repo_base=local_dir, cliente_auth=auth_fake)
        sessao = SessaoUsuario(
            email="autor@aresta.local",
            nome_completo="Autor Aresta",
            jwt_supabase="jwt_ok",
            token_atualizacao="ref_ok",
        )

        # 1. Rascunho igual a c0 -> sem_alteracoes
        res_base = servico.submeter_sugestao(
            caminho_database_croqui=db_dir,
            id_croqui="bau",
            titulo="Igual base",
            descricao="Nada mudou",
            sessao=sessao,
            commit_base_sha=str(c0_oid),
        )
        assert res_base.sem_alteracoes is True

        # 2. Rascunho com a exata mesma alteração já aplicada na main -> sem_alteracoes
        (db_dir / "setor_a.md").write_bytes(b"Linha A igual a main\n")
        res_head = servico.submeter_sugestao(
            caminho_database_croqui=db_dir,
            id_croqui="bau",
            titulo="Igual head",
            descricao="Mesma edicao da main",
            sessao=sessao,
            commit_base_sha=str(c0_oid),
        )
        assert res_head.sem_alteracoes is True

    def teste_auto_merge_fetch_commit_base_ausente_e_falha_explicita_com_sentry(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        bare_dir = tmp_path / "bare.git"
        bare = pygit2.init_repository(str(bare_dir), bare=True, initial_head="main")
        c1_oid = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/main",
            {
                "database/bau/croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Bau\n",
                "database/bau/setor_a.md": b"A base\n",
                "database/bau/setor_b.md": b"B na main\n",
            },
            [],
            "Main sem historico de c0",
        )

        local_dir = tmp_path / "local_raso"
        local = pygit2.init_repository(str(local_dir), initial_head="main")
        local.remotes.create("origin", str(bare_dir))
        local.remotes["origin"].fetch(["+refs/heads/main:refs/remotes/origin/main"])
        local.create_reference("refs/heads/main", c1_oid, force=True)
        local.set_head("refs/heads/main")

        c0_oid = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/ancestral-c0",
            {
                "database/bau/croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Bau\n",
                "database/bau/setor_a.md": b"A base\n",
                "database/bau/setor_b.md": b"B base\n",
            },
            [],
            "Base c0",
        )
        assert local.get(str(c0_oid)) is None

        _, db_dir = _criar_workspace_rascunho_b1(
            tmp_path,
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Bau\n",
                "setor_a.md": b"A editado\n",
                "setor_b.md": b"B base\n",
            },
        )
        auth_fake = ClienteAuthSupabaseFake()
        auth_fake.usuarios_por_jwt["jwt_ok"] = {"id": "u1", "email": "autor@aresta.local"}
        sessao = SessaoUsuario(
            email="autor@aresta.local",
            nome_completo="Autor Aresta",
            jwt_supabase="jwt_ok",
            token_atualizacao="ref_ok",
        )

        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_json={
                    "sucesso": True,
                    "pr_number": 204,
                    "pr_url": "https://github.com/aresta-climb/aresta_db/pull/204",
                },
                status=200,
            )
            servico = ServicoSubmissao(
                caminho_repo_base=local_dir,
                url_supabase=srv.url_base,
                cliente_auth=auth_fake,
                url_git_proxy=str(bare_dir),
            )

            # 1. Fetch sob demanda do commit base ausente no clone local funciona
            res_ok = servico.submeter_sugestao(
                caminho_database_croqui=db_dir,
                id_croqui="bau",
                titulo="Merge com fetch de base",
                descricao="Recupera c0 de origin",
                sessao=sessao,
                commit_base_sha=str(c0_oid),
            )
            assert res_ok.sucesso is True
            assert res_ok.houve_auto_merge is True
            assert (db_dir / "setor_b.md").read_bytes() == b"B na main\n"

            # 2. Falha no fetch de SHA inexistente (via URL HTTP para exercitar depth=1) reporta ao Sentry
            local.remotes.set_url("origin", f"{srv.url_base}/repo-inexistente.git")
            with _telemetria_capturada(monkeypatch) as transporte:
                with pytest.raises(ErroSubmissao, match="Não foi possível baixar o commit base"):
                    servico.submeter_sugestao(
                        caminho_database_croqui=db_dir,
                        id_croqui="bau",
                        titulo="Base indisponivel",
                        descricao="Falha no fetch",
                        sessao=sessao,
                        commit_base_sha="a" * 40,
                    )

            eventos = [
                e
                for e in transporte.eventos
                if e.get("tags", {}).get("etapa_falha") == "fetch_commit_base_auto_merge"
            ]
            assert len(eventos) == 1

            # 3. SHA que aponta para árvore (não-commit) após fetch falha explicitamente com ErroSubmissao
            local.remotes.set_url("origin", str(bare_dir))
            c1_obj = local[c1_oid]
            assert isinstance(c1_obj, pygit2.Commit)
            tree_oid_str = str(c1_obj.tree.id)
            with pytest.raises(ErroSubmissao, match="não encontrado após fetch"):
                servico.submeter_sugestao(
                    caminho_database_croqui=db_dir,
                    id_croqui="bau",
                    titulo="Base nao commit",
                    descricao="SHA de tree",
                    sessao=sessao,
                    commit_base_sha=tree_oid_str,
                )

    def teste_submeter_sugestao_pr_existente_resolve_tip_local_e_remoto(
        self, tmp_path: Path
    ) -> None:
        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
        assert isinstance(c0, pygit2.Commit)
        nome_branch = "edicao-bau-tipcheck"

        c_pr1 = _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{nome_branch}",
            {"database/bau/setor_a.md": b"v1\n"},
            [c0_oid],
            "PR v1",
            arvore_base=c0.tree,
        )
        c_pr1_obj = bare[c_pr1]
        assert isinstance(c_pr1_obj, pygit2.Commit)
        c_pr2 = _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{nome_branch}",
            {"database/bau/setor_a.md": b"v2\n"},
            [c_pr1],
            "PR v2",
            arvore_base=c_pr1_obj.tree,
        )
        local.remotes["origin"].fetch(
            [f"+refs/heads/{nome_branch}:refs/remotes/origin/{nome_branch}"]
        )

        auth_fake = ClienteAuthSupabaseFake()
        auth_fake.usuarios_por_jwt["jwt_ok"] = {"id": "u1", "email": "autor@aresta.local"}
        sessao = SessaoUsuario(
            email="autor@aresta.local",
            nome_completo="Autor Aresta",
            jwt_supabase="jwt_ok",
            token_atualizacao="ref_ok",
        )
        _, db_dir = _criar_workspace_rascunho_b1(
            tmp_path,
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau\n",
                "setor_a.md": b"v3 atras do remoto\n",
                "setor_b.md": b"Linha B base\n",
                "imagens/foto_manter.png": b"IMG_MANTER",
                "imagens/obsoleta.png": b"IMG_OBSOLETA",
                "imagens/sub/removida.png": b"IMG_SUB",
            },
        )

        with ServidorHttpCoreFake() as srv:
            srv.registrar_manipulador(
                "POST",
                "/functions/v1/create-pr",
                lambda _req: RespostaHttpCore.de_json(
                    {"pr_number": 301, "pr_url": "https://github.com/test/pr/301"}
                ),
            )
            servico = ServicoSubmissao(
                caminho_repo_base=local_dir,
                url_supabase=srv.url_base,
                cliente_auth=auth_fake,
                url_git_proxy=str(bare_dir),
            )

            # 1. Local atrás do remoto -> avança para c_pr2 e cria commit com pai [c_pr2]
            local.create_reference(f"refs/heads/{nome_branch}", c_pr1, force=True)
            res1 = servico.submeter_sugestao(
                caminho_database_croqui=db_dir,
                id_croqui="bau",
                titulo="Local atras do remoto",
                descricao="Avanca tip",
                sessao=sessao,
                branch_existente=nome_branch,
            )
            assert res1.sucesso is True
            c_enviado1 = bare.lookup_reference(f"refs/heads/{nome_branch}").peel(pygit2.Commit)
            assert c_enviado1.parent_ids == [c_pr2]

            # 2. Local à frente do remoto -> mantém local como pai
            c_local_ahead = _criar_arvore_commit_no_repo(
                local,
                f"refs/heads/{nome_branch}",
                {"database/bau/setor_a.md": b"v4 local ahead\n"},
                [c_enviado1.id],
                "Local ahead",
                arvore_base=c_enviado1.tree,
            )
            (db_dir / "setor_a.md").write_bytes(b"v5 sobre local ahead\n")
            res2 = servico.submeter_sugestao(
                caminho_database_croqui=db_dir,
                id_croqui="bau",
                titulo="Local a frente do remoto",
                descricao="Ancora no local ahead",
                sessao=sessao,
                branch_existente=nome_branch,
            )
            assert res2.sucesso is True
            c_enviado2 = bare.lookup_reference(f"refs/heads/{nome_branch}").peel(pygit2.Commit)
            assert c_enviado2.parent_ids == [c_local_ahead]

            # 3. Local e remoto divergentes (nem ancestral nem descendente) -> escolhe local como pai
            c_local_div = _criar_arvore_commit_no_repo(
                local,
                f"refs/heads/{nome_branch}",
                {"database/bau/setor_a.md": b"v6 div local\n"},
                [c_enviado2.id],
                "Local div",
                arvore_base=c_enviado2.tree,
            )
            c_rem_div = _criar_arvore_commit_no_repo(
                local,
                f"refs/remotes/origin/{nome_branch}",
                {"database/bau/setor_b.md": b"v6 div remoto\n"},
                [c_enviado2.id],
                "Remoto div",
                arvore_base=c_enviado2.tree,
            )
            assert c_rem_div != c_local_div
            (db_dir / "setor_a.md").write_bytes(b"v7 sobre local div\n")
            res3 = servico.submeter_sugestao(
                caminho_database_croqui=db_dir,
                id_croqui="bau",
                titulo="Local divergente do remoto",
                descricao="Ancora no local div",
                sessao=sessao,
                branch_existente=nome_branch,
            )
            assert res3.sucesso is True
            c_enviado3 = bare.lookup_reference(f"refs/heads/{nome_branch}").peel(pygit2.Commit)
            assert c_enviado3.parent_ids == [c_local_div]

    def teste_sincronizar_pr_remota_bloqueia_schema_futuro_antes_de_mutar_ref_ou_disco(
        self, tmp_path: Path
    ) -> None:
        _, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
        assert isinstance(c0, pygit2.Commit)
        nome_branch = "edicao-bau-schema99"
        local.create_reference(f"refs/heads/{nome_branch}", c0_oid, force=True)

        _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{nome_branch}",
            {"database/bau/croqui.yaml": b"id: bau\nultima_migracao: 99\nnome: Futuro\n"},
            [c0_oid],
            "Migra PR para schema 99",
            arvore_base=c0.tree,
        )

        _, db_dir = _criar_workspace_rascunho_b1(
            tmp_path,
            str(c0_oid),
            {"croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Rascunho Local\n"},
        )
        servico = ServicoSubmissao(caminho_repo_base=local_dir)

        res = servico.sincronizar_pr_remota(
            id_croqui="bau",
            nome_branch=nome_branch,
            caminho_database_croqui=db_dir,
            versao_editor=1,
        )

        assert res.status == StatusSincronizacao.SCHEMA_INCOMPATIVEL
        assert "migração 99" in res.mensagem
        assert local.lookup_reference(f"refs/heads/{nome_branch}").target == c0_oid
        assert (db_dir / "croqui.yaml").read_bytes() == (
            b"id: bau\nultima_migracao: 1\nnome: Rascunho Local\n"
        )

    def teste_sincronizar_pr_remota_preserva_edicoes_locais_em_ff_divergencia_e_sem_branch_local(
        self, tmp_path: Path
    ) -> None:
        _, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
        assert isinstance(c0, pygit2.Commit)
        servico = ServicoSubmissao(caminho_repo_base=local_dir)

        # Caso A: Fast-forward preservando edição pendente em arquivo distinto
        br_ff = "edicao-bau-ff-rasc"
        local.create_reference(f"refs/heads/{br_ff}", c0_oid, force=True)
        c_rem_ff = _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{br_ff}",
            {"database/bau/setor_b.md": b"Linha B remota\n"},
            [c0_oid],
            "Edicao remota em B",
            arvore_base=c0.tree,
        )
        _, db_a = _criar_workspace_rascunho_b1(
            tmp_path / "caso_a",
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau\n",
                "setor_a.md": b"Linha A pendente nao enviada\n",
                "setor_b.md": b"Linha B base\n",
            },
        )
        res_a = servico.sincronizar_pr_remota(
            id_croqui="bau", nome_branch=br_ff, caminho_database_croqui=db_a, versao_editor=1
        )
        assert res_a.status == StatusSincronizacao.MESCLADO
        assert (db_a / "setor_a.md").read_bytes() == b"Linha A pendente nao enviada\n"
        assert (db_a / "setor_b.md").read_bytes() == b"Linha B remota\n"
        assert local.lookup_reference(f"refs/heads/{br_ff}").target == c_rem_ff

        # Caso B: Fast-forward com conflito no rascunho pendente -> CONFLITO sem avançar ref
        local.create_reference(f"refs/heads/{br_ff}", c0_oid, force=True)
        _, db_b = _criar_workspace_rascunho_b1(
            tmp_path / "caso_b",
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau\n",
                "setor_b.md": b"Linha B pendente conflitante\n",
            },
        )
        res_b = servico.sincronizar_pr_remota(
            id_croqui="bau", nome_branch=br_ff, caminho_database_croqui=db_b, versao_editor=1
        )
        assert res_b.status == StatusSincronizacao.CONFLITO
        assert local.lookup_reference(f"refs/heads/{br_ff}").target == c0_oid
        assert (db_b / "setor_b.md").read_bytes() == b"Linha B pendente conflitante\n"

        # Caso C: Branch local inexistente com commit_base_sha (ausente, conflito e limpo) e sem commit_base_sha
        br_sem_local = "edicao-bau-sem-local"
        _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{br_sem_local}",
            {"database/bau/setor_b.md": b"Linha B remota nova\n"},
            [c0_oid],
            "Commit remoto",
            arvore_base=c0.tree,
        )
        # C1: sem commit_base_sha (ou SHA ausente no repo) e rascunho divergente -> CONFLITO
        _, db_c1 = _criar_workspace_rascunho_b1(
            tmp_path / "caso_c1",
            "",
            {"setor_b.md": b"Rascunho divergente\n"},
        )
        res_c1 = servico.sincronizar_pr_remota(
            id_croqui="bau",
            nome_branch=br_sem_local,
            caminho_database_croqui=db_c1,
            commit_base_sha="b" * 40,
            versao_editor=1,
        )
        assert res_c1.status == StatusSincronizacao.CONFLITO
        assert f"refs/heads/{br_sem_local}" not in local.references

        # C2: com commit_base_sha válido e conflito no rascunho -> CONFLITO
        res_c2 = servico.sincronizar_pr_remota(
            id_croqui="bau",
            nome_branch=br_sem_local,
            caminho_database_croqui=db_c1,
            commit_base_sha=str(c0_oid),
            versao_editor=1,
        )
        assert res_c2.status == StatusSincronizacao.CONFLITO

        # C3: com commit_base_sha e rascunho limpo em outro arquivo -> MESCLADO preservando rascunho
        _, db_c3 = _criar_workspace_rascunho_b1(
            tmp_path / "caso_c3",
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau\n",
                "setor_a.md": b"A pendente preservado\n",
                "setor_b.md": b"Linha B base\n",
            },
        )
        res_c3 = servico.sincronizar_pr_remota(
            id_croqui="bau",
            nome_branch=br_sem_local,
            caminho_database_croqui=db_c3,
            commit_base_sha=str(c0_oid),
            versao_editor=1,
        )
        assert res_c3.status == StatusSincronizacao.MESCLADO
        assert (db_c3 / "setor_a.md").read_bytes() == b"A pendente preservado\n"
        assert (db_c3 / "setor_b.md").read_bytes() == b"Linha B remota nova\n"

        # C4: sem branch local, com commit_base_sha e rascunho idêntico ao ancestral
        local.references.delete(f"refs/heads/{br_sem_local}")
        _, db_c4 = _criar_workspace_rascunho_b1(
            tmp_path / "caso_c4",
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau\n",
                "setor_a.md": b"Linha A base\n",
                "setor_b.md": b"Linha B base\n",
                "imagens/foto_manter.png": b"IMG_MANTER",
                "imagens/obsoleta.png": b"IMG_OBSOLETA",
                "imagens/sub/removida.png": b"IMG_SUB",
            },
        )
        res_c4 = servico.sincronizar_pr_remota(
            id_croqui="bau",
            nome_branch=br_sem_local,
            caminho_database_croqui=db_c4,
            commit_base_sha=str(c0_oid),
            versao_editor=1,
        )
        assert res_c4.status == StatusSincronizacao.MESCLADO
        assert (db_c4 / "setor_b.md").read_bytes() == b"Linha B remota nova\n"

        # Caso D: Branch divergente com rascunho pendente em conflito com branch mesclada
        br_div = "edicao-bau-div-rasc"
        _criar_arvore_commit_no_repo(
            local,
            f"refs/heads/{br_div}",
            {"database/bau/setor_a.md": b"A commitado local\n"},
            [c0_oid],
            "Commit local A",
            arvore_base=c0.tree,
        )
        _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{br_div}",
            {"database/bau/setor_b.md": b"B commitado remoto\n"},
            [c0_oid],
            "Commit remoto B",
            arvore_base=c0.tree,
        )
        _, db_d = _criar_workspace_rascunho_b1(
            tmp_path / "caso_d",
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau\n",
                "setor_a.md": b"A commitado local\n",
                "setor_b.md": b"B pendente conflitante\n",
            },
        )
        res_d = servico.sincronizar_pr_remota(
            id_croqui="bau", nome_branch=br_div, caminho_database_croqui=db_d, versao_editor=1
        )
        assert res_d.status == StatusSincronizacao.CONFLITO

        # Caso E: Branch divergente com rascunho pendente LIMPO em arquivo terceiro -> MESCLADO
        _, db_e = _criar_workspace_rascunho_b1(
            tmp_path / "caso_e",
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau\n",
                "setor_a.md": b"A commitado local\n",
                "setor_b.md": b"Linha B base\n",
                "setor_c_pendente.md": b"C pendente nao enviado\n",
                "imagens/foto_manter.png": b"IMG_MANTER",
                "imagens/obsoleta.png": b"IMG_OBSOLETA",
                "imagens/sub/removida.png": b"IMG_SUB",
            },
        )
        res_e = servico.sincronizar_pr_remota(
            id_croqui="bau", nome_branch=br_div, caminho_database_croqui=db_e, versao_editor=1
        )
        assert res_e.status == StatusSincronizacao.MESCLADO
        assert (db_e / "setor_a.md").read_bytes() == b"A commitado local\n"
        assert (db_e / "setor_b.md").read_bytes() == b"B commitado remoto\n"
        assert (db_e / "setor_c_pendente.md").read_bytes() == b"C pendente nao enviado\n"

        # Caso E2: Branch divergente sem edições pendentes no rascunho
        br_div_limpo = "edicao-bau-div-sem-pendente"
        _criar_arvore_commit_no_repo(
            local,
            f"refs/heads/{br_div_limpo}",
            {"database/bau/setor_a.md": b"A commitado local\n"},
            [c0_oid],
            "Commit local limpo",
            arvore_base=c0.tree,
        )
        _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{br_div_limpo}",
            {"database/bau/setor_b.md": b"B commitado remoto\n"},
            [c0_oid],
            "Commit remoto limpo",
            arvore_base=c0.tree,
        )
        _, db_e2 = _criar_workspace_rascunho_b1(
            tmp_path / "caso_e2",
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau\n",
                "setor_a.md": b"A commitado local\n",
                "setor_b.md": b"Linha B base\n",
                "imagens/foto_manter.png": b"IMG_MANTER",
                "imagens/obsoleta.png": b"IMG_OBSOLETA",
                "imagens/sub/removida.png": b"IMG_SUB",
            },
        )
        res_e2 = servico.sincronizar_pr_remota(
            id_croqui="bau",
            nome_branch=br_div_limpo,
            caminho_database_croqui=db_e2,
            versao_editor=1,
        )
        assert res_e2.status == StatusSincronizacao.MESCLADO
        assert (db_e2 / "setor_a.md").read_bytes() == b"A commitado local\n"
        assert (db_e2 / "setor_b.md").read_bytes() == b"B commitado remoto\n"

        # Caso F: Sincronização com pasta de rascunho ainda inexistente e croqui ausente na árvore remota
        br_vazio = "edicao-outro-vazio"
        _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{br_vazio}",
            {"README.md": b"# Sem pasta do croqui\n"},
            [c0_oid],
            "Commit sem pasta outro",
            arvore_base=c0.tree,
        )
        db_inexistente = tmp_path / "caso_f" / "nao_existe_ainda"
        res_f = servico.sincronizar_pr_remota(
            id_croqui="croqui_inexistente",
            nome_branch=br_vazio,
            caminho_database_croqui=db_inexistente,
            versao_editor=1,
        )
        assert res_f.status == StatusSincronizacao.MESCLADO
        assert db_inexistente.is_dir()

    def teste_resolver_conflito_pr_preserva_rascunho_nao_enviado_e_respeita_escolha_explicita(
        self, tmp_path: Path
    ) -> None:
        _, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
        assert isinstance(c0, pygit2.Commit)
        servico = ServicoSubmissao(caminho_repo_base=local_dir)

        # 1. Conflito fast-forward com edição não enviada + arquivo remoto não conflitante
        br_ff = "edicao-bau-res-ff"
        local.create_reference(f"refs/heads/{br_ff}", c0_oid, force=True)
        _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{br_ff}",
            {
                "database/bau/croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Remoto\n",
                "database/bau/setor_b.md": b"B adicionado remoto\n",
            },
            [c0_oid],
            "Remoto ff",
            arvore_base=c0.tree,
        )
        local.remotes["origin"].fetch([f"+refs/heads/{br_ff}:refs/remotes/origin/{br_ff}"])
        _, db_ff = _criar_workspace_rascunho_b1(
            tmp_path / "res_ff",
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Local Conflito\n",
                "setor_a.md": b"A edicao local nao enviada\n",
                "setor_b.md": b"Linha B base\n",
            },
        )
        res_manter = servico.resolver_conflito_pr(
            id_croqui="bau",
            nome_branch=br_ff,
            caminho_database_croqui=db_ff,
            manter_local=True,
        )
        assert res_manter.status == StatusSincronizacao.MESCLADO
        assert (db_ff / "croqui.yaml").read_bytes() == (
            b"id: bau\nultima_migracao: 1\nnome: Local Conflito\n"
        )
        assert (db_ff / "setor_a.md").read_bytes() == b"A edicao local nao enviada\n"
        assert (db_ff / "setor_b.md").read_bytes() == b"B adicionado remoto\n"

        # 2. Sem branch local com commit_base_sha -> manter_local=True preserva rascunho
        br_sem = "edicao-bau-res-semlocal"
        _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{br_sem}",
            {"database/bau/croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Remoto SemLocal\n"},
            [c0_oid],
            "Remoto sem local",
            arvore_base=c0.tree,
        )
        local.remotes["origin"].fetch([f"+refs/heads/{br_sem}:refs/remotes/origin/{br_sem}"])
        _, db_sem = _criar_workspace_rascunho_b1(
            tmp_path / "res_sem",
            str(c0_oid),
            {"croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Local SemLocal\n"},
        )
        res_sem = servico.resolver_conflito_pr(
            id_croqui="bau",
            nome_branch=br_sem,
            caminho_database_croqui=db_sem,
            manter_local=True,
            commit_base_sha=str(c0_oid),
        )
        assert res_sem.status == StatusSincronizacao.MESCLADO
        assert (db_sem / "croqui.yaml").read_bytes() == (
            b"id: bau\nultima_migracao: 1\nnome: Local SemLocal\n"
        )

        # 3. Sem branch local e com commit_base_sha ausente no repo (ancestral=None): manter_local=True/False
        local.references.delete(f"refs/heads/{br_sem}")
        res_sem_anc_local = servico.resolver_conflito_pr(
            id_croqui="bau",
            nome_branch=br_sem,
            caminho_database_croqui=db_sem,
            manter_local=True,
            commit_base_sha="c" * 40,
        )
        assert res_sem_anc_local.status == StatusSincronizacao.MESCLADO
        assert (db_sem / "croqui.yaml").read_bytes() == (
            b"id: bau\nultima_migracao: 1\nnome: Local SemLocal\n"
        )

        local.references.delete(f"refs/heads/{br_sem}")
        res_sem_anc_remoto = servico.resolver_conflito_pr(
            id_croqui="bau",
            nome_branch=br_sem,
            caminho_database_croqui=db_sem,
            manter_local=False,
        )
        assert res_sem_anc_remoto.status == StatusSincronizacao.MESCLADO
        assert (db_sem / "croqui.yaml").read_bytes() == (
            b"id: bau\nultima_migracao: 1\nnome: Remoto SemLocal\n"
        )

    def teste_sincronizar_pr_remota_atualiza_commit_base_sha_apenas_para_linhagem_main_ou_tag_schema(
        self, tmp_path: Path
    ) -> None:
        _, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
        assert isinstance(c0, pygit2.Commit)
        servico = ServicoSubmissao(caminho_repo_base=local_dir)

        c_main1 = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/main",
            {"database/bau/setor_b.md": b"B na main 1\n"},
            [c0_oid],
            "Main 1",
            arvore_base=c0.tree,
        )
        c_main1_obj = bare[c_main1]
        assert isinstance(c_main1_obj, pygit2.Commit)
        c_main2 = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/main",
            {"README.md": b"# Main 2\n"},
            [c_main1],
            "Main 2",
            arvore_base=c_main1_obj.tree,
        )
        local.remotes["origin"].fetch(["+refs/heads/main:refs/remotes/origin/main"])
        local.create_reference("refs/heads/main", c_main2, force=True)

        br_main = "edicao-bau-merge-main"
        c_pr = _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{br_main}",
            {"database/bau/setor_a.md": b"A na PR\n"},
            [c0_oid],
            "PR commit",
            arvore_base=c0.tree,
        )
        local.remotes["origin"].fetch([f"+refs/heads/{br_main}:refs/remotes/origin/{br_main}"])
        local.create_reference(f"refs/heads/{br_main}", c_pr, force=True)

        # Subcaso A: merge commit da reconciliação com parents=[c_pr, c_main1] (ancestral da main)
        _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{br_main}",
            {"database/bau/setor_a.md": b"A na PR\n", "database/bau/setor_b.md": b"B na main 1\n"},
            [c_pr, c_main1],
            "Reconciliacao com main",
            arvore_base=c0.tree,
        )
        ws_a, db_a = _criar_workspace_rascunho_b1(
            tmp_path / "linhagem_a",
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau\n",
                "setor_a.md": b"A na PR\n",
                "setor_b.md": b"Linha B base\n",
                "imagens/foto_manter.png": b"IMG_MANTER",
                "imagens/obsoleta.png": b"IMG_OBSOLETA",
                "imagens/sub/removida.png": b"IMG_SUB",
            },
        )
        res_a = servico.sincronizar_pr_remota(
            id_croqui="bau", nome_branch=br_main, caminho_database_croqui=db_a, versao_editor=1
        )
        assert res_a.status == StatusSincronizacao.MESCLADO
        assert res_a.commit_base_sha_atualizado == str(c_main1)
        assert ExperimentalWorkspace(ws_a).obter_commit_base_sha() == str(c_main1)

        # Subcaso B: merge remoto [c_pr, c_tag] onde c_tag corresponde a tag `schema-v1`
        c_tag_oid = _criar_arvore_commit_no_repo(
            bare,
            "refs/tags/schema-v1",
            {"database/bau/setor_b.md": b"B tag schema\n"},
            [c0_oid],
            "Tag schema-v1",
            arvore_base=c0.tree,
        )
        local.remotes["origin"].fetch(["+refs/tags/schema-v1:refs/tags/schema-v1"])
        br_tag = "edicao-bau-merge-tag"
        local.create_reference(f"refs/heads/{br_tag}", c_pr, force=True)
        _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{br_tag}",
            {"database/bau/setor_a.md": b"A na PR\n", "database/bau/setor_b.md": b"B tag schema\n"},
            [c_pr, c_tag_oid],
            "Merge com tag schema",
            arvore_base=c0.tree,
        )
        ws_b, db_b = _criar_workspace_rascunho_b1(
            tmp_path / "linhagem_b",
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau\n",
                "setor_a.md": b"A na PR\n",
                "setor_b.md": b"Linha B base\n",
                "imagens/foto_manter.png": b"IMG_MANTER",
                "imagens/obsoleta.png": b"IMG_OBSOLETA",
                "imagens/sub/removida.png": b"IMG_SUB",
            },
        )
        res_b = servico.sincronizar_pr_remota(
            id_croqui="bau", nome_branch=br_tag, caminho_database_croqui=db_b, versao_editor=1
        )
        assert res_b.status == StatusSincronizacao.MESCLADO
        assert res_b.commit_base_sha_atualizado == str(c_tag_oid)
        assert ExperimentalWorkspace(ws_b).obter_commit_base_sha() == str(c_tag_oid)

        # Subcaso C (fail-closed): merge interno [c_pr, c_interno] fora de main/tags
        c_interno = _criar_arvore_commit_no_repo(
            bare,
            None,
            {"database/bau/setor_b.md": b"B branch interna\n"},
            [c0_oid],
            "Branch interna aleatoria",
            arvore_base=c0.tree,
        )
        br_int = "edicao-bau-merge-interno"
        local.create_reference(f"refs/heads/{br_int}", c_pr, force=True)
        _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{br_int}",
            {
                "database/bau/setor_a.md": b"A na PR\n",
                "database/bau/setor_b.md": b"B branch interna\n",
            },
            [c_pr, c_interno],
            "Merge interno de PR",
            arvore_base=c0.tree,
        )
        ws_c, db_c = _criar_workspace_rascunho_b1(
            tmp_path / "linhagem_c",
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau\n",
                "setor_a.md": b"A na PR\n",
                "setor_b.md": b"Linha B base\n",
                "imagens/foto_manter.png": b"IMG_MANTER",
                "imagens/obsoleta.png": b"IMG_OBSOLETA",
                "imagens/sub/removida.png": b"IMG_SUB",
            },
        )
        res_c = servico.sincronizar_pr_remota(
            id_croqui="bau", nome_branch=br_int, caminho_database_croqui=db_c, versao_editor=1
        )
        assert res_c.status == StatusSincronizacao.MESCLADO
        assert res_c.commit_base_sha_atualizado is None
        assert ExperimentalWorkspace(ws_c).obter_commit_base_sha() == str(c0_oid)

        # Subcaso D: merge com commit igual a refs/remotes/origin/main quando refs/heads/main não existe
        local.references.delete("refs/heads/main")
        br_igual = "edicao-bau-merge-igual"
        local.create_reference(f"refs/heads/{br_igual}", c_pr, force=True)
        _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{br_igual}",
            {"database/bau/setor_a.md": b"A na PR\n", "database/bau/setor_b.md": b"B na main 1\n"},
            [c_pr, c_main2],
            "Merge exato com origin/main",
            arvore_base=c0.tree,
        )
        ws_d, db_d = _criar_workspace_rascunho_b1(
            tmp_path / "linhagem_d",
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau\n",
                "setor_a.md": b"A na PR\n",
                "setor_b.md": b"Linha B base\n",
                "imagens/foto_manter.png": b"IMG_MANTER",
                "imagens/obsoleta.png": b"IMG_OBSOLETA",
                "imagens/sub/removida.png": b"IMG_SUB",
            },
        )
        res_d = servico.sincronizar_pr_remota(
            id_croqui="bau", nome_branch=br_igual, caminho_database_croqui=db_d, versao_editor=1
        )
        assert res_d.status == StatusSincronizacao.MESCLADO
        assert res_d.commit_base_sha_atualizado == str(c_main2)
        assert ExperimentalWorkspace(ws_d).obter_commit_base_sha() == str(c_main2)

    def teste_auto_merge_nao_muta_rascunho_e_restaura_ref_em_falha_de_push_ou_pr(
        self, tmp_path: Path
    ) -> None:
        """Em falha de push ou create-pr, rascunho e commit_base_sha não mudam e refs/heads/<branch> é restaurada."""
        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
        assert isinstance(c0, pygit2.Commit)
        c1_oid = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/main",
            {"database/bau/setor_b.md": b"Linha B atualizada na main\n"},
            [c0_oid],
            "Atualiza setor B na main",
            arvore_base=c0.tree,
        )
        local.remotes["origin"].fetch(["+refs/heads/main:refs/remotes/origin/main"])
        local.create_reference("refs/heads/main", c1_oid, force=True)

        ws_dir, db_dir = _criar_workspace_rascunho_b1(
            tmp_path / "ws_rollback",
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau\n",
                "setor_a.md": b"Linha A editada localmente\n",
                "setor_b.md": b"Linha B base\n",
            },
        )
        sessao = SessaoUsuario(
            nome_completo="Ana Escaladora",
            email="ana@aresta.local",
            jwt_supabase="jwt_ok",
            token_atualizacao="ref_ok",
        )

        # 1. Falha no push (nova branch) -> ref local removida e rascunho/commit_base_sha intactos
        auth_fake = ClienteAuthSupabaseFake()
        auth_fake.usuarios_por_jwt["jwt_ok"] = {"id": "u1", "email": "ana@aresta.local"}
        servico_push_falho = ServicoSubmissao(
            caminho_repo_base=local_dir,
            cliente_auth=auth_fake,
            url_git_proxy=str(tmp_path / "remoto_inexistente.git"),
        )
        refs_antes = set(local.references)
        with pytest.raises(ErroSubmissao):
            servico_push_falho.submeter_sugestao(
                caminho_database_croqui=db_dir,
                id_croqui="bau",
                titulo="Nova PR com falha push",
                descricao="Desc",
                sessao=sessao,
                commit_base_sha=str(c0_oid),
            )
        assert set(local.references) == refs_antes
        assert (db_dir / "setor_b.md").read_bytes() == b"Linha B base\n"
        assert ExperimentalWorkspace(ws_dir).obter_commit_base_sha() == str(c0_oid)

        # 2. Falha no push (PR existente) -> ref local restaurada ao OID anterior
        nome_br = "edicao-bau-rollback-pr"
        c_tip_antigo = _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{nome_br}",
            {"database/bau/setor_a.md": b"Linha A v1 PR\n"},
            [c0_oid],
            "Commit anterior da PR",
            arvore_base=c0.tree,
        )
        local.remotes["origin"].fetch([f"+refs/heads/{nome_br}:refs/remotes/origin/{nome_br}"])
        local.create_reference(f"refs/heads/{nome_br}", c_tip_antigo, force=True)

        with pytest.raises(ErroSubmissao):
            servico_push_falho.submeter_sugestao(
                caminho_database_croqui=db_dir,
                id_croqui="bau",
                titulo="Update PR com falha push",
                descricao="Desc",
                sessao=sessao,
                branch_existente=nome_br,
                commit_base_sha=str(c0_oid),
            )
        assert local.lookup_reference(f"refs/heads/{nome_br}").target == c_tip_antigo
        assert (db_dir / "setor_b.md").read_bytes() == b"Linha B base\n"
        assert ExperimentalWorkspace(ws_dir).obter_commit_base_sha() == str(c0_oid)

        # 3. Falha em solicitar_abertura_pr (HTTP 500) -> rascunho e commit_base_sha permanecem intactos
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_json={"error": "Erro interno 500"},
                status=500,
            )
            servico_pr_falha = ServicoSubmissao(
                caminho_repo_base=local_dir,
                url_supabase=srv.url_base,
                cliente_auth=auth_fake,
                url_git_proxy=str(bare_dir),
            )
            with pytest.raises(ErroSubmissao):
                servico_pr_falha.submeter_sugestao(
                    caminho_database_croqui=db_dir,
                    id_croqui="bau",
                    titulo="Falha create-pr",
                    descricao="Desc",
                    sessao=sessao,
                    branch_existente=nome_br,
                    commit_base_sha=str(c0_oid),
                )
        assert (db_dir / "setor_b.md").read_bytes() == b"Linha B base\n"
        assert ExperimentalWorkspace(ws_dir).obter_commit_base_sha() == str(c0_oid)

    def teste_ciclo_conflito_resolvido_envia_push_ao_remoto_sem_merge_degenerado(
        self, tmp_path: Path
    ) -> None:
        """Prova o ciclo completo sincronizar(CONFLITO) -> resolver_conflito_pr -> submeter_sugestao no bare real."""
        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
        assert isinstance(c0, pygit2.Commit)
        nome_br = "edicao-bau-ciclo-conflito"

        c_pr_base = _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{nome_br}",
            {"database/bau/setor_a.md": b"Linha A v1 PR\n"},
            [c0_oid],
            "Commit v1 PR",
            arvore_base=c0.tree,
        )
        local.remotes["origin"].fetch([f"+refs/heads/{nome_br}:refs/remotes/origin/{nome_br}"])
        local.create_reference(f"refs/heads/{nome_br}", c_pr_base, force=True)

        c_pr_remoto = _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{nome_br}",
            {
                "database/bau/setor_a.md": b"Linha A v2 Robo\n",
                "database/bau/setor_b.md": b"Linha B v2 Robo\n",
            },
            [c_pr_base],
            "Commit v2 Robo",
            arvore_base=c0.tree,
        )

        _, db_dir = _criar_workspace_rascunho_b1(
            tmp_path / "ws_ciclo",
            str(c0_oid),
            {
                "croqui.yaml": b"id: bau\nultima_migracao: 1\nnome: Pedra do Bau\n",
                "setor_a.md": b"Linha A v2 Autor\n",
                "setor_b.md": b"Linha B base\n",
            },
        )
        sessao = SessaoUsuario(
            nome_completo="Ana Escaladora",
            email="ana@aresta.local",
            jwt_supabase="jwt_ok",
            token_atualizacao="ref_ok",
        )
        auth_fake_ciclo = ClienteAuthSupabaseFake()
        auth_fake_ciclo.usuarios_por_jwt["jwt_ok"] = {"id": "u1", "email": "ana@aresta.local"}

        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "POST",
                "/functions/v1/create-pr",
                corpo_json={
                    "pr_number": 99,
                    "pr_url": "https://github.com/aresta-climb/aresta_db/pull/99",
                },
                status=200,
            )
            servico = ServicoSubmissao(
                caminho_repo_base=local_dir,
                url_supabase=srv.url_base,
                cliente_auth=auth_fake_ciclo,
                url_git_proxy=str(bare_dir),
            )

            # 1. Sincronização detecta CONFLITO
            res_sync = servico.sincronizar_pr_remota(
                id_croqui="bau",
                nome_branch=nome_br,
                caminho_database_croqui=db_dir,
                sessao=sessao,
                versao_editor=1,
            )
            assert res_sync.status == StatusSincronizacao.CONFLITO

            # 2. Resolução mantendo local (commit_local é ancestral de commit_remoto -> pai único [c_pr_remoto])
            res_conf = servico.resolver_conflito_pr(
                id_croqui="bau",
                nome_branch=nome_br,
                caminho_database_croqui=db_dir,
                manter_local=True,
                sessao=sessao,
            )
            assert res_conf.status == StatusSincronizacao.MESCLADO
            commit_resolvido = local.lookup_reference(f"refs/heads/{nome_br}").peel(pygit2.Commit)
            assert commit_resolvido.parent_ids == [c_pr_remoto]
            assert (db_dir / "setor_a.md").read_bytes() == b"Linha A v2 Autor\n"
            assert (db_dir / "setor_b.md").read_bytes() == b"Linha B v2 Robo\n"

            # 2b. Falha transitória de push sobre commit já resolvido (criou_novo_commit=False) preserva commit local
            servico_falho = ServicoSubmissao(
                caminho_repo_base=local_dir,
                url_supabase=srv.url_base,
                cliente_auth=auth_fake_ciclo,
                url_git_proxy=str(tmp_path / "remoto_inexistente.git"),
            )
            with pytest.raises(ErroSubmissao):
                servico_falho.submeter_sugestao(
                    caminho_database_croqui=db_dir,
                    id_croqui="bau",
                    titulo="Push falho pos conflito",
                    descricao="Nao deve desfazer commit resolvido",
                    sessao=sessao,
                    branch_existente=nome_br,
                    commit_base_sha=str(c0_oid),
                )
            assert local.lookup_reference(f"refs/heads/{nome_br}").target == commit_resolvido.id

            # 3. Submissão em seguida DEVE fazer push do commit resolvido (não retornar sem_alteracoes=True)
            res_sub = servico.submeter_sugestao(
                caminho_database_croqui=db_dir,
                id_croqui="bau",
                titulo="Atualiza PR pos conflito",
                descricao="Resolvido",
                sessao=sessao,
                branch_existente=nome_br,
                commit_base_sha=str(c0_oid),
            )
            assert res_sub.sucesso is True
            assert res_sub.sem_alteracoes is False
            commit_no_bare = bare.lookup_reference(f"refs/heads/{nome_br}").peel(pygit2.Commit)
            assert commit_no_bare.id == commit_resolvido.id
            blob_a = bare[commit_no_bare.tree["database/bau/setor_a.md"].id]
            assert isinstance(blob_a, pygit2.Blob)
            assert blob_a.data == b"Linha A v2 Autor\n"

            # 4. Reenvio imediato sem novas edições agora retorna sem_alteracoes=True
            res_rep = servico.submeter_sugestao(
                caminho_database_croqui=db_dir,
                id_croqui="bau",
                titulo="Reenvio sem mudancas",
                descricao="Nada",
                sessao=sessao,
                branch_existente=nome_br,
                commit_base_sha=str(c0_oid),
            )
            assert res_rep.sem_alteracoes is True

            # 5. Subcaso: branch local e remota divergentes -> merge commit com 2 pais [local, remoto]
            c_div_local = _criar_arvore_commit_no_repo(
                local,
                f"refs/heads/{nome_br}",
                {"database/bau/setor_a.md": b"Linha A divergente local\n"},
                [commit_resolvido.id],
                "Local divergente",
                arvore_base=commit_resolvido.tree,
            )
            c_div_remoto = _criar_arvore_commit_no_repo(
                bare,
                f"refs/heads/{nome_br}",
                {"database/bau/setor_a.md": b"Linha A divergente remoto\n"},
                [commit_resolvido.id],
                "Remoto divergente",
                arvore_base=commit_resolvido.tree,
            )
            local.remotes["origin"].fetch([f"+refs/heads/{nome_br}:refs/remotes/origin/{nome_br}"])
            (db_dir / "setor_a.md").write_bytes(b"Linha A divergente local\n")
            res_div = servico.resolver_conflito_pr(
                id_croqui="bau",
                nome_branch=nome_br,
                caminho_database_croqui=db_dir,
                manter_local=True,
                sessao=sessao,
            )
            assert res_div.status == StatusSincronizacao.MESCLADO
            commit_merge_div = local.lookup_reference(f"refs/heads/{nome_br}").peel(pygit2.Commit)
            assert commit_merge_div.parent_ids == [c_div_local, c_div_remoto]

            # 6. Branch local existente sem tracking ref origin/<branch> e sem alterações -> sem_alteracoes
            nome_local_apenas = "edicao-bau-sem-tracking"
            local.create_reference(
                f"refs/heads/{nome_local_apenas}", commit_resolvido.id, force=True
            )
            (db_dir / "setor_a.md").write_bytes(b"Linha A v2 Autor\n")
            (db_dir / "setor_b.md").write_bytes(b"Linha B v2 Robo\n")
            res_sem_track = servico.submeter_sugestao(
                caminho_database_croqui=db_dir,
                id_croqui="bau",
                titulo="Sem tracking",
                descricao="Desc",
                sessao=sessao,
                branch_existente=nome_local_apenas,
                commit_base_sha=str(c0_oid),
            )
            assert res_sem_track.sem_alteracoes is True
