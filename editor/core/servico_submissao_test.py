# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path
from unittest.mock import MagicMock, patch

import pygit2
import pytest
import requests
import responses

from editor.core.gerenciador_sessao import SessaoUsuario
from editor.core.servico_submissao import (
    ErroSubmissao,
    ServicoSubmissao,
    StatusSincronizacao,
    gerar_nome_branch,
)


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


class TesteServicoSubmissaoUnitario:
    """Testes unitários da biblioteca ServicoSubmissao (Princípios II, III e IV)."""

    def teste_gerar_nome_branch(self):
        nome = gerar_nome_branch("bauzinho")
        assert nome.startswith("edicao-bauzinho-")
        partes = nome.split("-")
        assert len(partes) == 3
        assert len(partes[2]) == 8
        # Deve conter apenas caracteres hexadecimais no sufixo
        int(partes[2], 16)

    def teste_sincronizar_arquivos_croqui_escopo_estrito(self, tmp_path):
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

    def teste_criar_commit_sugestao_com_assinatura_e_mensagem(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        nome_branch = "edicao-setor_norte-abcdef12"
        commit_base = repo.lookup_reference("refs/remotes/origin/main").peel()
        branch = repo.create_branch(nome_branch, commit_base)
        repo.checkout(branch)

        # Adiciona modificação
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

    def teste_criar_commit_sugestao_sem_alteracoes_retorna_none(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        nome_branch = "sugestao-setor_norte-abcdef12"
        commit_base = repo.lookup_reference("refs/remotes/origin/main").peel()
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
        self, tmp_path
    ):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        nome_branch = "edicao-setor_norte-isolamento123"
        commit_base = repo.lookup_reference("refs/remotes/origin/main").peel()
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

        # Adiciona modificação legítima dentro do escopo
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

        # Apenas database/setor_norte/croqui.yaml deve estar no commit
        assert caminhos_modificados == ["database/setor_norte/croqui.yaml"]
        assert "README.md" not in caminhos_modificados
        assert "arquivo_externo.txt" not in caminhos_modificados

    def teste_criar_commit_sugestao_remove_arquivos_excluidos_do_indice(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)

        # Adiciona foto no commit base
        foto = repo_dir / "database" / "setor_norte" / "foto_antiga.png"
        foto.parent.mkdir(parents=True, exist_ok=True)
        foto.write_bytes(b"FOTO_ANTIGA")
        croqui = repo_dir / "database" / "setor_norte" / "croqui.yaml"
        croqui.write_text("nome: Base\n", encoding="utf-8")

        repo.index.add_all(["database/setor_norte"])
        repo.index.write()
        tree_base = repo.index.write_tree()
        autor = pygit2.Signature("Autor", "a@a.local")
        head_commit = repo[repo.head.target]
        commit_com_foto = repo[
            repo.create_commit(
                "refs/heads/main", autor, autor, "Base com foto", tree_base, [head_commit.id]
            )
        ]
        repo.create_reference("refs/remotes/origin/main", commit_com_foto.id, force=True)
        repo.set_head("refs/heads/main")
        repo.checkout_head(strategy=pygit2.GIT_CHECKOUT_FORCE)

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        nome_branch = "edicao-setor_norte-exclusao123"
        branch = repo.create_branch(nome_branch, commit_com_foto)
        repo.checkout(branch)

        # Remove a foto fisicamente no croqui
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
        assert deltas_map["database/setor_norte/foto_antiga.png"] == pygit2.GIT_DELTA_DELETED

    @responses.activate
    def teste_solicitar_abertura_pr_sucesso(self, tmp_path):
        url_supabase = "https://teste.supabase.co"
        responses.add(
            responses.POST,
            f"{url_supabase}/functions/v1/create-pr",
            json={
                "sucesso": True,
                "pr_number": 99,
                "pr_url": "https://github.com/aresta-climb/aresta_db/pull/99",
                "branch": "sugestao-itacolomi-11223344",
            },
            status=200,
        )

        servico = ServicoSubmissao(
            caminho_repo_base=tmp_path,
            url_supabase=url_supabase,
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

        chamada = responses.calls[0]
        assert "Bearer jwt.token.valido" in chamada.request.headers["Authorization"]
        assert chamada.request.headers["apikey"] == "chave-teste"

    @responses.activate
    def teste_solicitar_abertura_pr_com_token_usuario_github(self, tmp_path):
        url_supabase = "https://teste.supabase.co"
        responses.add(
            responses.POST,
            f"{url_supabase}/functions/v1/create-pr",
            json={
                "numero_pr": 100,
                "url_pr": "https://github.com/aresta-climb/aresta_db/pull/100",
            },
            status=200,
        )

        servico = ServicoSubmissao(
            caminho_repo_base=tmp_path,
            url_supabase=url_supabase,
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
        import json

        corpo = json.loads(responses.calls[0].request.body)
        assert corpo["token_usuario_github"] == "gho_token_usuario_123"

    @patch("requests.post")
    def teste_solicitar_abertura_pr_respeita_tempo_limite_padrao(self, mock_post, tmp_path):
        mock_resposta = MagicMock()
        mock_resposta.status_code = 200
        mock_resposta.json.return_value = {"pr_number": 1, "pr_url": "https://github.com/test/pr/1"}
        mock_post.return_value = mock_resposta

        servico = ServicoSubmissao(caminho_repo_base=tmp_path)
        assert servico.tempo_limite_requisicao == 60

        servico.solicitar_abertura_pr(
            jwt="jwt.token",
            branch="edicao-teste-123",
            titulo="Título",
            descricao="Desc",
        )
        assert mock_post.call_args.kwargs["timeout"] == 60

    @patch("requests.post")
    def teste_solicitar_abertura_pr_permite_tempo_limite_customizado(self, mock_post, tmp_path):
        mock_resposta = MagicMock()
        mock_resposta.status_code = 200
        mock_resposta.json.return_value = {"pr_number": 2, "pr_url": "https://github.com/test/pr/2"}
        mock_post.return_value = mock_resposta

        servico = ServicoSubmissao(caminho_repo_base=tmp_path, tempo_limite_requisicao=45)
        assert servico.tempo_limite_requisicao == 45

        servico.solicitar_abertura_pr(
            jwt="jwt.token",
            branch="edicao-teste-123",
            titulo="Título",
            descricao="Desc",
            tempo_limite=30,
        )
        assert mock_post.call_args.kwargs["timeout"] == 30

    @responses.activate
    def teste_solicitar_abertura_pr_erro_servidor_lanca_excecao(self, tmp_path):
        url_supabase = "https://teste.supabase.co"
        responses.add(
            responses.POST,
            f"{url_supabase}/functions/v1/create-pr",
            json={"erro": "Arquivos fora do escopo database/ detectados."},
            status=400,
        )

        servico = ServicoSubmissao(
            caminho_repo_base=tmp_path,
            url_supabase=url_supabase,
        )

        with pytest.raises(ErroSubmissao) as info:
            servico.solicitar_abertura_pr(
                jwt="jwt.token.valido",
                branch="edicao-itacolomi-11223344",
                titulo="Inválido",
                descricao="Teste",
            )

        assert "Arquivos fora do escopo" in str(info.value)

    @responses.activate
    def teste_solicitar_abertura_pr_erro_com_arquivos_invalidos_lista(self, tmp_path):
        url_supabase = "https://teste.supabase.co"
        responses.add(
            responses.POST,
            f"{url_supabase}/functions/v1/create-pr",
            json={
                "erro": "Violação de segurança: apenas alterações dentro da pasta 'database/' são permitidas. A branch foi removida.",
                "arquivos_invalidos": ["README.md", "uv.lock"],
            },
            status=400,
        )

        servico = ServicoSubmissao(caminho_repo_base=tmp_path, url_supabase=url_supabase)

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

    @responses.activate
    def teste_solicitar_abertura_pr_erro_com_arquivos_invalidos_vazio(self, tmp_path):
        url_supabase = "https://teste.supabase.co"
        responses.add(
            responses.POST,
            f"{url_supabase}/functions/v1/create-pr",
            json={
                "erro": "Violação de segurança: apenas alterações dentro da pasta 'database/' são permitidas. A branch foi removida.",
                "arquivos_invalidos": [],
            },
            status=400,
        )

        servico = ServicoSubmissao(caminho_repo_base=tmp_path, url_supabase=url_supabase)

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

    @responses.activate
    def teste_solicitar_abertura_pr_erro_servidor_texto_puro(self, tmp_path):
        url_supabase = "https://teste.supabase.co"
        responses.add(
            responses.POST,
            f"{url_supabase}/functions/v1/create-pr",
            body="Erro interno de infraestrutura",
            status=500,
        )

        servico = ServicoSubmissao(caminho_repo_base=tmp_path, url_supabase=url_supabase)
        with pytest.raises(ErroSubmissao, match="Erro interno de infraestrutura"):
            servico.solicitar_abertura_pr("jwt", "edicao-1", "T", "D")

    @responses.activate
    def teste_solicitar_abertura_pr_resposta_sucesso_nao_json(self, tmp_path):
        url_supabase = "https://teste.supabase.co"
        responses.add(
            responses.POST,
            f"{url_supabase}/functions/v1/create-pr",
            body="Nao e json",
            status=200,
        )

        servico = ServicoSubmissao(caminho_repo_base=tmp_path, url_supabase=url_supabase)
        with pytest.raises(ErroSubmissao, match="Resposta inválida do servidor"):
            servico.solicitar_abertura_pr("jwt", "edicao-1", "T", "D")

    def teste_solicitar_abertura_pr_erro_conexao(self, tmp_path):
        servico = ServicoSubmissao(
            caminho_repo_base=tmp_path, url_supabase="https://teste.supabase.co"
        )
        with patch("requests.post", side_effect=requests.ConnectionError("Sem conexao")):
            with pytest.raises(ErroSubmissao, match="Falha na comunicação com o servidor"):
                servico.solicitar_abertura_pr("jwt", "edicao-1", "T", "D")

    def teste_fazer_push_proxy_configura_callbacks_corretamente(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)

        servico = ServicoSubmissao(
            caminho_repo_base=repo_dir,
            url_supabase="https://teste.supabase.co",
        )

        mock_remote = MagicMock()

        def mock_getitem(nome):
            raise KeyError("proxy")

        with patch.object(repo.remotes, "create", return_value=mock_remote) as mock_create:
            with patch.object(repo.remotes, "__getitem__", side_effect=mock_getitem):
                with patch.object(servico, "_obter_callbacks_push") as mock_callbacks:
                    mock_callbacks.return_value = MagicMock()
                    servico.fazer_push_proxy(
                        repo=repo,
                        nome_branch="sugestao-teste-123",
                        jwt="jwt_teste",
                    )

                    mock_create.assert_called_once_with(
                        "proxy", "https://teste.supabase.co/functions/v1/git-proxy"
                    )
                    mock_remote.push.assert_called_once()

    def teste_fazer_push_proxy_quando_remote_ja_existe(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        repo.remotes.create("proxy", "https://url_antiga.com")
        servico = ServicoSubmissao(
            caminho_repo_base=repo_dir, url_supabase="https://teste.supabase.co"
        )

        with patch("pygit2.Remote.push") as mock_push:
            servico.fazer_push_proxy(repo=repo, nome_branch="sugestao-teste-123", jwt="jwt_teste")
            assert repo.remotes["proxy"].url == "https://teste.supabase.co/functions/v1/git-proxy"
            mock_push.assert_called_once()

    def teste_executar_push_git_chama_fazer_push_proxy(self, tmp_path):
        servico = ServicoSubmissao(caminho_repo_base=tmp_path)
        with patch.object(servico, "fazer_push_proxy") as mock_push:
            servico._executar_push_git("branch", "jwt", MagicMock())
            mock_push.assert_called_once()

    def teste_callbacks_push_credentials_e_progress(self, tmp_path):
        servico = ServicoSubmissao(caminho_repo_base=tmp_path)
        progresso_chamado = []
        cb = servico._obter_callbacks_push(
            "jwt_123", callback_progresso=lambda p: progresso_chamado.append(p)
        )

        # Até 3 tentativas retorna UserPass
        assert isinstance(cb.credentials("https://proxy", "bearer", 0), pygit2.UserPass)
        assert isinstance(cb.credentials("https://proxy", "bearer", 0), pygit2.UserPass)
        assert isinstance(cb.credentials("https://proxy", "bearer", 0), pygit2.UserPass)
        # Na 4ª tentativa retorna None para evitar loop
        assert cb.credentials("https://proxy", "bearer", 0) is None

        stats = MagicMock()
        stats.total_objects = 10
        stats.received_objects = 5
        cb.transfer_progress(stats)
        assert progresso_chamado == [50.0]

        # Testa stats com 0 objetos (não divide por zero)
        stats.total_objects = 0
        cb.transfer_progress(stats)
        assert len(progresso_chamado) == 1

    def teste_fazer_push_proxy_erro_autenticacao(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

        with patch(
            "pygit2.Remote.push",
            side_effect=Exception("too many redirects or authentication replays"),
        ):
            with pytest.raises(ErroSubmissao, match="Falha na autenticação com o Git Proxy"):
                servico.fazer_push_proxy(repo=repo, nome_branch="sugestao-1", jwt="jwt_invalido")

    def teste_fazer_push_proxy_erro_interface_credencial(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

        with patch(
            "pygit2.Remote.push", side_effect=TypeError("credential does not implement interface")
        ):
            with pytest.raises(ErroSubmissao, match="Falha na autenticação com o Git Proxy"):
                servico.fazer_push_proxy(repo=repo, nome_branch="sugestao-1", jwt="jwt_invalido")

    def teste_fazer_push_proxy_erro_generico(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

        with patch("pygit2.Remote.push", side_effect=Exception("Connection reset by peer")):
            with pytest.raises(ErroSubmissao, match="Falha ao enviar proposta de mudança"):
                servico.fazer_push_proxy(repo=repo, nome_branch="sugestao-1", jwt="jwt_valido")

    def teste_fazer_push_proxy_rejeicao_referencia_push_update_reference(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

        def simular_push_com_recusa(refs, callbacks=None):
            callbacks.push_update_reference("refs/heads/outra", None)
            callbacks.push_update_reference(
                "refs/heads/edicao-lapinha-bf4b154e", "unpack error: missing blob"
            )

        with patch("pygit2.Remote.push", side_effect=simular_push_com_recusa):
            with patch("editor.core.servico_submissao.capturar_falha_submissao") as mock_telemetria:
                with pytest.raises(
                    ErroSubmissao,
                    match="refs/heads/edicao-lapinha-bf4b154e: unpack error: missing blob",
                ):
                    servico.fazer_push_proxy(
                        repo=repo,
                        nome_branch="edicao-lapinha-bf4b154e",
                        jwt="jwt_valido",
                    )
                mock_telemetria.assert_called_once()
                assert mock_telemetria.call_args.kwargs["etapa"] == "push_proxy"
                assert mock_telemetria.call_args.kwargs["categoria"] == "git_proxy"

    def teste_obter_commit_base_ignora_upstream_legado_e_usa_refs_heads_main(self, tmp_path):
        """Exige estritamente `refs/heads/main` mesmo quando `origin/main` aponta para outro commit."""
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        commit_main_compativel = repo.lookup_reference("refs/heads/main").peel(pygit2.Commit)
        repo.create_reference("refs/remotes/upstream/main", commit_main_compativel.id, force=True)

        # Cria commit futuro apenas em origin/main (simulando schema futuro à frente da base local)
        (repo_dir / "README.md").write_text("# Aresta DB v2 futuro\n", encoding="utf-8")
        repo.index.add_all()
        repo.index.write()
        autor = pygit2.Signature("Autor Teste", "autor@aresta.local")
        commit_futuro_id = repo.create_commit(
            None,
            autor,
            autor,
            "Commit futuro em origin/main",
            repo.index.write_tree(),
            [commit_main_compativel.id],
        )
        repo.create_reference("refs/remotes/origin/main", commit_futuro_id, force=True)

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        commit_base = servico._obter_commit_base(repo)
        assert commit_base.id == commit_main_compativel.id

    def teste_inicializacao_padrao_com_gerenciador_caminhos(self, tmp_path):
        with patch("editor.core.servico_submissao.GerenciadorCaminhos") as mock_gc:
            mock_gc.return_value.obter_caminho_base_repo.return_value = tmp_path
            servico = ServicoSubmissao()
            assert servico.caminho_repo_base == tmp_path

    def teste_sincronizar_arquivos_com_subdiretorios_e_remocoes(self, tmp_path):
        origem = tmp_path / "origem" / "database" / "setor_sul"
        origem.mkdir(parents=True)
        sub_origem = origem / "fotos"
        sub_origem.mkdir()
        (sub_origem / "foto_antiga.jpg").write_text("foto antiga")

        destino_repo = tmp_path / "repo"
        destino_repo.mkdir(parents=True)
        destino_croqui = destino_repo / "database" / "setor_sul"
        destino_sub = destino_croqui / "antiga_pasta"
        destino_sub.mkdir(parents=True)
        (destino_sub / "lixo.txt").write_text("lixo")

        servico = ServicoSubmissao(caminho_repo_base=destino_repo)
        servico.sincronizar_arquivos_croqui(origem, destino_repo, "setor_sul")

        assert (destino_croqui / "fotos" / "foto_antiga.jpg").is_file()
        assert not (destino_croqui / "antiga_pasta").exists()

    @responses.activate
    def teste_solicitar_abertura_pr_resposta_nao_json(self, tmp_path):
        url_supabase = "https://teste.supabase.co"
        responses.add(
            responses.POST,
            f"{url_supabase}/functions/v1/create-pr",
            body="502 Bad Gateway - Timeout",
            status=502,
        )

        servico = ServicoSubmissao(caminho_repo_base=tmp_path, url_supabase=url_supabase)
        with pytest.raises(ErroSubmissao) as info:
            servico.solicitar_abertura_pr("jwt", "branch", "titulo", "desc")
        assert "502 Bad Gateway" in str(info.value)

    def teste_submeter_sugestao_sem_alteracoes(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)

        croqui_dir = tmp_path / "croqui" / "database" / "bau"
        croqui_dir.mkdir(parents=True)
        # Cria arquivos idênticos aos que já estariam sincronizados
        servico = ServicoSubmissao(
            caminho_repo_base=repo_dir, url_supabase="https://teste.supabase.co"
        )

        sessao = SessaoUsuario(
            email="autor@teste.com",
            nome_completo="Autor Teste",
            jwt_supabase="jwt_123",
            token_atualizacao="ref_123",
        )

        with patch.object(servico.cliente_auth, "obter_usuario_atual", return_value={"id": "123"}):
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

    def teste_submeter_sugestao_com_renovacao_jwt_sucesso(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)

        croqui_dir = tmp_path / "croqui" / "database" / "bau"
        croqui_dir.mkdir(parents=True)
        (croqui_dir / "croqui.yaml").write_text("nome: Bau Novo\n", encoding="utf-8")

        servico = ServicoSubmissao(
            caminho_repo_base=repo_dir, url_supabase="https://teste.supabase.co"
        )

        sessao = SessaoUsuario(
            email="autor@teste.com",
            nome_completo="Autor Teste",
            jwt_supabase="jwt_expirado",
            token_atualizacao="ref_valido",
        )

        with patch.object(
            servico.cliente_auth, "obter_usuario_atual", side_effect=Exception("Expirado")
        ):
            with patch.object(
                servico.cliente_auth,
                "renovar_sessao",
                return_value={"access_token": "jwt_renovado", "refresh_token": "ref_novo"},
            ) as mock_renovar:
                with patch.object(servico, "_executar_push_git") as mock_push:
                    with patch.object(
                        servico,
                        "solicitar_abertura_pr",
                        return_value={"pr_number": 5, "pr_url": "url_pr"},
                    ):
                        progresso = []
                        resultado = servico.submeter_sugestao(
                            caminho_database_croqui=croqui_dir,
                            id_croqui="bau",
                            titulo="Titulo",
                            descricao="Desc",
                            sessao=sessao,
                            callback_progresso=lambda pct, msg: progresso.append((pct, msg)),
                        )

                        mock_renovar.assert_called_once_with("ref_valido")
                        assert sessao.jwt_supabase == "jwt_renovado"
                        assert sessao.token_atualizacao == "ref_novo"
                        assert resultado.sucesso is True
                        assert resultado.pr_number == 5
                        assert len(progresso) > 0

    def teste_submeter_sugestao_com_renovacao_jwt_falha(self, tmp_path):
        repo_dir = tmp_path / "repo"
        inicializar_repo_local(repo_dir)
        croqui_dir = tmp_path / "croqui" / "database" / "bau"
        croqui_dir.mkdir(parents=True)

        servico = ServicoSubmissao(
            caminho_repo_base=repo_dir, url_supabase="https://teste.supabase.co"
        )
        sessao = SessaoUsuario(
            email="autor@teste.com",
            nome_completo="Autor Teste",
            jwt_supabase="jwt_invalido",
            token_atualizacao="ref_invalido",
        )

        with patch.object(
            servico.cliente_auth, "obter_usuario_atual", side_effect=Exception("Expirado")
        ):
            with patch.object(
                servico.cliente_auth, "renovar_sessao", side_effect=Exception("Refresh revogado")
            ):
                with pytest.raises(ErroSubmissao) as info:
                    servico.submeter_sugestao(
                        caminho_database_croqui=croqui_dir,
                        id_croqui="bau",
                        titulo="Titulo",
                        descricao="Desc",
                        sessao=sessao,
                    )
                assert "Sessão expirada" in str(info.value)

    def teste_submeter_sugestao_com_branch_existente_local_e_remota(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)

        # Cria branch local existente
        ref_upstream = repo.lookup_reference("refs/remotes/origin/main")
        repo.create_branch("sugestao-bau-existente1", ref_upstream.peel())

        croqui_dir = tmp_path / "croqui" / "database" / "bau"
        croqui_dir.mkdir(parents=True)
        (croqui_dir / "croqui.yaml").write_text("nome: Bau Atualizado\n", encoding="utf-8")

        servico = ServicoSubmissao(
            caminho_repo_base=repo_dir, url_supabase="https://teste.supabase.co"
        )
        sessao = SessaoUsuario(
            email="autor@teste.com",
            nome_completo="Autor Teste",
            jwt_supabase="jwt_123",
            token_atualizacao="ref_123",
        )

        with patch.object(servico.cliente_auth, "obter_usuario_atual", return_value={"id": "123"}):
            with patch.object(servico, "_executar_push_git"):
                with patch.object(
                    servico,
                    "solicitar_abertura_pr",
                    return_value={"pr_number": 7, "pr_url": "url_pr"},
                ):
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

                    # 2. Branch existe apenas na referência remota (origin/<branch>)
                    repo.create_reference(
                        "refs/remotes/origin/sugestao-bau-remota1",
                        ref_upstream.peel().id,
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

                    # 3. Branch inexistente local e remotamente -> falha explícita (não recria da main)
                    with pytest.raises(ErroSubmissao, match="Não foi possível localizar"):
                        servico.submeter_sugestao(
                            caminho_database_croqui=croqui_dir,
                            id_croqui="bau",
                            titulo="Titulo 3",
                            descricao="Desc 3",
                            sessao=sessao,
                            branch_existente="sugestao-bau-inexistente",
                        )

    def teste_obter_commit_base_falha_sem_refs_heads_main(self, tmp_path):
        """Sem `refs/heads/main` (apenas origin/main ou outra branch), falha explicitamente (sem fallback)."""
        repo_dir = tmp_path / "repo_sem_main"
        repo = pygit2.init_repository(str(repo_dir), initial_head="outra")
        (repo_dir / "README.md").write_text("# Sem Main\n", encoding="utf-8")
        repo.index.add_all()
        repo.index.write()
        commit = repo.create_commit(
            "refs/heads/outra",
            pygit2.Signature("A", "a@a.com"),
            pygit2.Signature("A", "a@a.com"),
            "init",
            repo.index.write_tree(),
            [],
        )
        repo.set_head("refs/heads/outra")
        repo.create_reference("refs/remotes/origin/main", commit)

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        with pytest.raises(ErroSubmissao, match="refs/heads/main"):
            servico._obter_commit_base(repo)

    def teste_obter_commit_base_repo_vazio_lanca_erro(self, tmp_path):
        """Testa erro ao tentar obter commit base de repositório vazio."""
        repo_dir = tmp_path / "repo_vazio"
        pygit2.init_repository(str(repo_dir), False)
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        repo = pygit2.Repository(str(repo_dir))
        with pytest.raises(ErroSubmissao, match="Não foi possível determinar o commit base"):
            servico._obter_commit_base(repo)

    def teste_obter_commit_base_ref_main_apontando_para_blob_lanca_erro(self, tmp_path):
        """Falha explicitamente quando refs/heads/main não pode ser resolvida para commit."""
        repo_dir = tmp_path / "repo_ref_invalida"
        repo = pygit2.init_repository(str(repo_dir), initial_head="main")
        blob_oid = repo.create_blob(b"conteudo nao commit")
        repo.create_reference("refs/heads/main", blob_oid, force=True)

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        with pytest.raises(ErroSubmissao, match="Não foi possível determinar o commit base"):
            servico._obter_commit_base(repo)

    def teste_obter_arquivos_modificados_apenas_retorna_arquivos_alterados_adicionados_ou_removidos(
        self, tmp_path
    ):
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
        # Modificado: croqui.yaml
        (croqui_trabalho / "croqui.yaml").write_text("nome: Bau v2 (Alterado)\n", encoding="utf-8")
        img_trabalho = croqui_trabalho / "imagens"
        img_trabalho.mkdir()
        # Inalterado: foto1.jpg
        (img_trabalho / "foto1.jpg").write_bytes(b"FOTO1_ORIGINAL")
        # Adicionado: foto_nova.jpg
        (img_trabalho / "foto_nova.jpg").write_bytes(b"FOTO_NOVA")
        # Removido: foto_para_deletar.jpg (não existe na pasta de trabalho)

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        modificados = servico.obter_arquivos_modificados(croqui_trabalho, "meu_croqui")

        # Deve conter apenas o modificado, o novo e o removido
        assert "croqui.yaml" in modificados
        assert "imagens/foto_nova.jpg" in modificados
        assert "imagens/foto_para_deletar.jpg" in modificados
        # O arquivo inalterado NÃO deve estar presente
        assert "imagens/foto1.jpg" not in modificados
        assert len(modificados) == 3

    def teste_obter_arquivos_modificados_novo_croqui(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo_dir.mkdir()

        croqui_trabalho = tmp_path / "trabalho" / "database" / "novo_setor"
        croqui_trabalho.mkdir(parents=True)
        (croqui_trabalho / "croqui.yaml").write_text("nome: Novo\n", encoding="utf-8")
        (croqui_trabalho / "mapa.png").write_bytes(b"MAPA")

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        modificados = servico.obter_arquivos_modificados(croqui_trabalho, "novo_setor")

        assert sorted(modificados) == ["croqui.yaml", "mapa.png"]

    def teste_obter_arquivos_modificados_sem_alteracoes(self, tmp_path):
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

    def teste_obter_arquivos_modificados_diretorio_invalido(self, tmp_path):
        servico = ServicoSubmissao(caminho_repo_base=tmp_path)
        assert servico.obter_arquivos_modificados(Path("/diretorio/inexistente"), "id") == []


class TesteTelemetriaSubmissaoIntegracao:
    """Testes de integração para captura e reporte de falhas no ServicoSubmissao (Princípios IV e V)."""

    @patch("editor.core.servico_submissao.capturar_falha_submissao")
    @patch("editor.core.servico_submissao.registrar_breadcrumb_submissao")
    def teste_falha_push_proxy_dispara_telemetria_git_proxy(
        self, mock_breadcrumb, mock_capturar, tmp_path
    ):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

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
            patch.object(servico.cliente_auth, "obter_usuario_atual", return_value={"id": "u1"}),
            patch(
                "pygit2.Remote.push",
                side_effect=Exception("HTTP 500 Internal Server Error no Proxy"),
            ),
        ):
            with pytest.raises(ErroSubmissao) as excinfo:
                servico.submeter_sugestao(
                    caminho_database_croqui=caminho_db,
                    id_croqui="croqui_teste",
                    titulo="Adicionando nova via",
                    descricao="Detalhes",
                    sessao=sessao,
                )
            assert "Proxy" in str(excinfo.value)
            mock_capturar.assert_called_once()
            args, kwargs = mock_capturar.call_args
            assert kwargs.get("id_croqui") == "croqui_teste" or args[1] == "croqui_teste"
            assert kwargs.get("categoria") == "git_proxy" or (
                len(args) > 3 and args[3] == "git_proxy"
            )
            assert mock_breadcrumb.called

    @patch("editor.core.servico_submissao.capturar_falha_submissao")
    @patch("editor.core.servico_submissao.registrar_breadcrumb_submissao")
    def teste_falha_edge_function_create_pr_dispara_telemetria_github_api(
        self, mock_breadcrumb, mock_capturar, tmp_path
    ):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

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
            patch.object(servico.cliente_auth, "obter_usuario_atual", return_value={"id": "u1"}),
            patch.object(servico, "_executar_push_git"),
            patch("requests.post", side_effect=Exception("Edge Function create-pr falhou")),
        ):
            with pytest.raises(ErroSubmissao):
                servico.submeter_sugestao(
                    caminho_database_croqui=caminho_db,
                    id_croqui="croqui_teste",
                    titulo="Adicionando via",
                    descricao="Desc",
                    sessao=sessao,
                )
            mock_capturar.assert_called_once()
            args, kwargs = mock_capturar.call_args
            categoria = kwargs.get("categoria") or (args[3] if len(args) > 3 else None)
            assert categoria == "github_api"
            assert kwargs.get("id_croqui") == "croqui_teste" or args[1] == "croqui_teste"

    def teste_falha_commit_sugestao_dispara_telemetria_git_local(self, tmp_path, monkeypatch):
        from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
        from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
        from editor.core.telemetria_fake import TransporteSentryFake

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

        monkeypatch.setenv("ARESTA_DESATIVAR_TELEMETRIA", "0")
        transporte = TransporteSentryFake()
        inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte)
        try:
            with pytest.raises(ErroSubmissao) as excinfo:
                servico.submeter_sugestao(
                    caminho_database_croqui=caminho_db,
                    id_croqui="croqui_teste",
                    titulo="Titulo",
                    descricao="Desc",
                    sessao=sessao,
                )
            assert "commit assinado" in str(excinfo.value)
        finally:
            encerrar_telemetria(timeout=0.5)

        eventos = [
            e for e in transporte.eventos if e.get("tags", {}).get("etapa_falha") == "commit_local"
        ]
        assert len(eventos) == 1
        assert eventos[0]["tags"]["categoria_erro"] == "git_local"
        assert eventos[0]["tags"]["id_croqui"] == "croqui_teste"

    @patch("editor.core.servico_submissao.capturar_falha_submissao")
    def teste_fazer_push_proxy_falha_autenticacao(self, mock_capturar, tmp_path):
        servico = ServicoSubmissao(caminho_repo_base=tmp_path)
        repo_mock = MagicMock()
        remote_mock = MagicMock()
        repo_mock.remotes.__getitem__.return_value = remote_mock
        remote_mock.push.side_effect = Exception("credential does not implement authentication")

        with pytest.raises(ErroSubmissao) as excinfo:
            servico.fazer_push_proxy(
                repo=repo_mock,
                nome_branch="edicao-croqui_xyz-abcdef12",
                jwt="jwt_invalido",
            )
        assert "Falha na autenticação" in str(excinfo.value)
        mock_capturar.assert_called_once()
        kwargs = mock_capturar.call_args[1]
        assert kwargs["categoria"] == "autenticacao"
        assert kwargs["id_croqui"] == "croqui_xyz"

    @patch("editor.core.servico_submissao.capturar_falha_submissao")
    def teste_falha_renovacao_sessao_dispara_telemetria_autenticacao(self, mock_capturar, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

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
            patch.object(
                servico.cliente_auth, "obter_usuario_atual", side_effect=Exception("Token inválido")
            ),
            patch.object(
                servico.cliente_auth,
                "renovar_sessao",
                side_effect=Exception("Refresh token revogado"),
            ),
        ):
            with pytest.raises(ErroSubmissao) as excinfo:
                servico.submeter_sugestao(
                    caminho_database_croqui=caminho_db,
                    id_croqui="croqui_teste",
                    titulo="Titulo",
                    descricao="Desc",
                    sessao=sessao,
                )
            assert "Sessão expirada" in str(excinfo.value)
            mock_capturar.assert_called_once()
            args, kwargs = mock_capturar.call_args
            categoria = kwargs.get("categoria") or (args[3] if len(args) > 3 else None)
            assert categoria == "autenticacao"

    @patch("editor.core.servico_submissao.capturar_falha_submissao")
    def teste_falha_git_local_dispara_telemetria_git_local(self, mock_capturar, tmp_path):
        repo_dir = tmp_path / "repo"
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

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
            patch.object(servico.cliente_auth, "obter_usuario_atual", return_value={"id": "u1"}),
            patch(
                "pygit2.Repository", side_effect=pygit2.GitError("Falha ao abrir repositório local")
            ),
        ):
            with pytest.raises((ErroSubmissao, pygit2.GitError)):
                servico.submeter_sugestao(
                    caminho_database_croqui=caminho_db,
                    id_croqui="croqui_teste",
                    titulo="Titulo",
                    descricao="Desc",
                    sessao=sessao,
                )
            mock_capturar.assert_called_once()
            args, kwargs = mock_capturar.call_args
            categoria = kwargs.get("categoria") or (args[3] if len(args) > 3 else None)
            assert categoria == "git_local"

    def teste_submeter_sugestao_propaga_erro_submissao_obter_commit_base(self, tmp_path):
        repo_dir = tmp_path / "repo"
        inicializar_repo_local(repo_dir)
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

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
            patch.object(servico.cliente_auth, "obter_usuario_atual", return_value={"id": "u1"}),
            patch.object(
                servico, "_obter_commit_base", side_effect=ErroSubmissao("Falha commit base")
            ),
        ):
            with pytest.raises(ErroSubmissao, match="Falha commit base"):
                servico.submeter_sugestao(
                    caminho_database_croqui=caminho_db,
                    id_croqui="croqui_teste",
                    titulo="Titulo",
                    descricao="Desc",
                    sessao=sessao,
                )

    def teste_submeter_sugestao_propaga_erro_submissao_criar_commit_sugestao(self, tmp_path):
        repo_dir = tmp_path / "repo"
        inicializar_repo_local(repo_dir)
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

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
            patch.object(servico.cliente_auth, "obter_usuario_atual", return_value={"id": "u1"}),
            patch.object(
                servico,
                "_preparar_commit_com_auto_merge",
                side_effect=ErroSubmissao("Falha criar commit"),
            ),
        ):
            with pytest.raises(ErroSubmissao, match="Falha criar commit"):
                servico.submeter_sugestao(
                    caminho_database_croqui=caminho_db,
                    id_croqui="croqui_teste",
                    titulo="Titulo",
                    descricao="Desc",
                    sessao=sessao,
                )


class TesteSincronizacaoPRServico:
    """Testes unitários para sincronização bidirecional e resolução de conflitos via pygit2."""

    def teste_verificar_atualizacoes_remotas_pr_sem_remote_lanca_erro(self, tmp_path):
        repo_dir = tmp_path / "repo"
        inicializar_repo_local(repo_dir)
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

        with pytest.raises(ErroSubmissao, match="Remote 'origin' não configurado"):
            servico.verificar_atualizacoes_remotas_pr(
                id_croqui="bau",
                nome_branch="edicao-bau-1234",
                nome_remote="origin",
            )

    def teste_verificar_atualizacoes_remotas_pr_falha_fetch_lanca_erro(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        repo.remotes.create("origin", "https://github.com/exemplo/repo.git")
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

        with patch.object(pygit2.Remote, "fetch", side_effect=Exception("Timeout de rede")):
            with pytest.raises(ErroSubmissao, match="Falha ao buscar atualizações remotas"):
                servico.verificar_atualizacoes_remotas_pr(
                    id_croqui="bau",
                    nome_branch="edicao-bau-1234",
                    nome_remote="origin",
                )

    def teste_verificar_atualizacoes_remotas_pr_branch_remota_inexistente(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        repo.remotes.create("origin", "https://github.com/exemplo/repo.git")
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

        with patch.object(pygit2.Remote, "fetch"):
            tem_novidades, sha = servico.verificar_atualizacoes_remotas_pr(
                id_croqui="bau",
                nome_branch="edicao-bau-inexistente",
                nome_remote="origin",
            )
            assert tem_novidades is False
            assert sha is None

    def teste_verificar_atualizacoes_remotas_pr_local_inexistente_retorna_novidades(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        repo.remotes.create("origin", "https://github.com/exemplo/repo.git")
        commit_base = repo.lookup_reference("refs/remotes/origin/main").peel()
        repo.create_reference("refs/remotes/origin/edicao-bau-nova", commit_base.id)

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        with patch.object(pygit2.Remote, "fetch"):
            tem_novidades, sha = servico.verificar_atualizacoes_remotas_pr(
                id_croqui="bau",
                nome_branch="edicao-bau-nova",
                nome_remote="origin",
            )
            assert tem_novidades is True
            assert sha == str(commit_base.id)

    def teste_verificar_atualizacoes_remotas_pr_mesmo_commit_retorna_sem_novidades(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        repo.remotes.create("origin", "https://github.com/exemplo/repo.git")
        commit_base = repo.lookup_reference("refs/remotes/origin/main").peel()
        repo.create_branch("edicao-bau-igual", commit_base)
        repo.create_reference("refs/remotes/origin/edicao-bau-igual", commit_base.id)

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        with patch.object(pygit2.Remote, "fetch"):
            tem_novidades, sha = servico.verificar_atualizacoes_remotas_pr(
                id_croqui="bau",
                nome_branch="edicao-bau-igual",
                nome_remote="origin",
            )
            assert tem_novidades is False
            assert sha == str(commit_base.id)

    def teste_verificar_atualizacoes_remotas_pr_local_a_frente_retorna_sem_novidades(
        self, tmp_path
    ):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        repo.remotes.create("origin", "https://github.com/exemplo/repo.git")
        commit_base = repo.lookup_reference("refs/remotes/origin/main").peel()
        repo.create_reference("refs/remotes/origin/edicao-bau-ahead", commit_base.id)

        branch = repo.create_branch("edicao-bau-ahead", commit_base)
        repo.checkout(branch)
        (repo_dir / "database" / "bau").mkdir(parents=True, exist_ok=True)
        (repo_dir / "database" / "bau" / "novo.txt").write_text(
            "conteudo local\n", encoding="utf-8"
        )
        repo.index.add_all()
        repo.index.write()
        tree = repo.index.write_tree()
        autor = pygit2.Signature("Autor", "autor@aresta.local")
        repo.create_commit(
            "refs/heads/edicao-bau-ahead", autor, autor, "local ahead", tree, [commit_base.id]
        )

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        with patch.object(pygit2.Remote, "fetch"):
            tem_novidades, sha = servico.verificar_atualizacoes_remotas_pr(
                id_croqui="bau",
                nome_branch="edicao-bau-ahead",
                nome_remote="origin",
            )
            assert tem_novidades is False

    def teste_verificar_atualizacoes_remotas_pr_remoto_a_frente_retorna_novidades(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        repo.remotes.create("origin", "https://github.com/exemplo/repo.git")
        commit_base = repo.lookup_reference("refs/remotes/origin/main").peel()
        repo.create_branch("edicao-bau-behind", commit_base)

        (repo_dir / "database" / "bau").mkdir(parents=True, exist_ok=True)
        (repo_dir / "database" / "bau" / "remoto.txt").write_text(
            "conteudo remoto\n", encoding="utf-8"
        )
        repo.index.add_all()
        repo.index.write()
        tree = repo.index.write_tree()
        autor = pygit2.Signature("Remoto", "remoto@aresta.local")
        commit_remoto_oid = repo.create_commit(
            "refs/remotes/origin/edicao-bau-behind",
            autor,
            autor,
            "remoto ahead",
            tree,
            [commit_base.id],
        )

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        with patch.object(pygit2.Remote, "fetch"):
            tem_novidades, sha = servico.verificar_atualizacoes_remotas_pr(
                id_croqui="bau",
                nome_branch="edicao-bau-behind",
                nome_remote="origin",
            )
            assert tem_novidades is True
            assert sha == str(commit_remoto_oid)

    def teste_sincronizar_pr_remota_sem_novidades_retorna_atualizado(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

        pasta_croqui = tmp_path / "croqui_local"
        pasta_croqui.mkdir()

        with patch.object(
            servico, "verificar_atualizacoes_remotas_pr", return_value=(False, "sha123")
        ):
            resultado = servico.sincronizar_pr_remota(
                id_croqui="bau",
                nome_branch="edicao-bau-semnovidades",
                caminho_database_croqui=pasta_croqui,
            )
            assert resultado.status == StatusSincronizacao.ATUALIZADO
            assert "atualizado" in resultado.mensagem.lower()

    def teste_sincronizar_pr_remota_fast_forward_atualiza_pasta_croqui(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        repo.remotes.create("origin", "https://github.com/exemplo/repo.git")
        commit_base = repo.lookup_reference("refs/heads/main").peel(pygit2.Commit)
        autor = pygit2.Signature("Remoto", "remoto@aresta.local")

        f = repo_dir / "database" / "bau" / "croqui.yaml"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("nome: Bau Inicial\n", encoding="utf-8")
        repo.index.add_all()
        repo.index.write()
        commit_local_oid = repo.create_commit(
            "refs/heads/edicao-bau-ff",
            autor,
            autor,
            "local inicial",
            repo.index.write_tree(),
            [commit_base.id],
        )

        f.write_text("nome: Bau Remoto\n", encoding="utf-8")
        repo.index.add_all()
        repo.index.write()
        tree_rem = repo.index.write_tree()
        commit_remoto_oid = repo.create_commit(
            "refs/remotes/origin/edicao-bau-ff",
            autor,
            autor,
            "remoto ff",
            tree_rem,
            [commit_local_oid],
        )

        pasta_croqui = tmp_path / "croqui_local"
        pasta_croqui.mkdir()
        (pasta_croqui / "croqui.yaml").write_text("nome: Bau Inicial\n", encoding="utf-8")

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        with patch.object(pygit2.Remote, "fetch"):
            resultado = servico.sincronizar_pr_remota(
                id_croqui="bau",
                nome_branch="edicao-bau-ff",
                caminho_database_croqui=pasta_croqui,
            )
            assert resultado.status == StatusSincronizacao.MESCLADO
            assert (pasta_croqui / "croqui.yaml").read_text(
                encoding="utf-8"
            ) == "nome: Bau Remoto\n"
            assert repo.lookup_reference("refs/heads/edicao-bau-ff").target == commit_remoto_oid

    def teste_sincronizar_pr_remota_branch_local_inexistente(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        repo.remotes.create("origin", "https://github.com/exemplo/repo.git")
        commit_base = repo.lookup_reference("refs/remotes/origin/main").peel()

        f = repo_dir / "database" / "bau" / "croqui.yaml"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("nome: Bau Remoto Novo\n", encoding="utf-8")
        repo.index.add_all()
        repo.index.write()
        tree_rem = repo.index.write_tree()
        autor = pygit2.Signature("Remoto", "remoto@aresta.local")
        commit_remoto_oid = repo.create_commit(
            "refs/remotes/origin/edicao-bau-nova",
            autor,
            autor,
            "remoto nova",
            tree_rem,
            [commit_base.id],
        )

        pasta_croqui = tmp_path / "croqui_local"
        pasta_croqui.mkdir()

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        with patch.object(pygit2.Remote, "fetch"):
            resultado = servico.sincronizar_pr_remota(
                id_croqui="bau",
                nome_branch="edicao-bau-nova",
                caminho_database_croqui=pasta_croqui,
            )
            assert resultado.status == StatusSincronizacao.MESCLADO
            assert (pasta_croqui / "croqui.yaml").read_text(
                encoding="utf-8"
            ) == "nome: Bau Remoto Novo\n"
            assert repo.lookup_reference("refs/heads/edicao-bau-nova").target == commit_remoto_oid

    def teste_sincronizar_pr_remota_3way_merge_limpo(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        repo.remotes.create("origin", "https://github.com/exemplo/repo.git")
        commit_base = repo.lookup_reference("refs/remotes/origin/main").peel()

        branch_local = repo.create_branch("edicao-bau-limpo", commit_base)
        repo.checkout(branch_local)
        dir_croqui = repo_dir / "database" / "bau"
        dir_croqui.mkdir(parents=True, exist_ok=True)
        (dir_croqui / "local.txt").write_text("texto local\n", encoding="utf-8")
        repo.index.add_all()
        repo.index.write()
        t_loc = repo.index.write_tree()
        autor = pygit2.Signature("Local", "local@aresta.local")
        c_loc_oid = repo.create_commit(
            "refs/heads/edicao-bau-limpo", autor, autor, "commit local", t_loc, [commit_base.id]
        )

        (dir_croqui / "local.txt").unlink()
        (dir_croqui / "remoto.txt").write_text("texto remoto\n", encoding="utf-8")
        repo.index.add_all()
        repo.index.write()
        t_rem = repo.index.write_tree()
        c_rem_oid = repo.create_commit(
            "refs/remotes/origin/edicao-bau-limpo",
            autor,
            autor,
            "commit remoto",
            t_rem,
            [commit_base.id],
        )

        repo.checkout(branch_local, strategy=pygit2.enums.CheckoutStrategy.FORCE)

        pasta_croqui = tmp_path / "croqui_local"
        pasta_croqui.mkdir()
        (pasta_croqui / "local.txt").write_text("texto local\n", encoding="utf-8")

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        with patch.object(pygit2.Remote, "fetch"):
            resultado = servico.sincronizar_pr_remota(
                id_croqui="bau",
                nome_branch="edicao-bau-limpo",
                caminho_database_croqui=pasta_croqui,
            )
            assert resultado.status == StatusSincronizacao.MESCLADO
            commit_merge = repo.lookup_reference("refs/heads/edicao-bau-limpo").peel(pygit2.Commit)
            assert len(commit_merge.parent_ids) == 2
            assert commit_merge.parent_ids[0] == c_loc_oid
            assert commit_merge.parent_ids[1] == c_rem_oid
            assert (pasta_croqui / "local.txt").read_text(encoding="utf-8") == "texto local\n"
            assert (pasta_croqui / "remoto.txt").read_text(encoding="utf-8") == "texto remoto\n"

    def teste_sincronizar_pr_remota_conflito_nao_altera_pasta_trabalho(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        repo.remotes.create("origin", "https://github.com/exemplo/repo.git")
        commit_base = repo.lookup_reference("refs/remotes/origin/main").peel()

        branch_local = repo.create_branch("edicao-bau-conflito", commit_base)
        repo.checkout(branch_local)
        dir_croqui = repo_dir / "database" / "bau"
        dir_croqui.mkdir(parents=True, exist_ok=True)
        (dir_croqui / "croqui.yaml").write_text("nome: Versao Local\n", encoding="utf-8")
        repo.index.add_all()
        repo.index.write()
        t_loc = repo.index.write_tree()
        autor = pygit2.Signature("Local", "local@aresta.local")
        c_loc_oid = repo.create_commit(
            "refs/heads/edicao-bau-conflito", autor, autor, "commit local", t_loc, [commit_base.id]
        )

        (dir_croqui / "croqui.yaml").write_text("nome: Versao Remota\n", encoding="utf-8")
        repo.index.add_all()
        repo.index.write()
        t_rem = repo.index.write_tree()
        repo.create_commit(
            "refs/remotes/origin/edicao-bau-conflito",
            autor,
            autor,
            "commit remoto",
            t_rem,
            [commit_base.id],
        )

        repo.checkout(branch_local, strategy=pygit2.enums.CheckoutStrategy.FORCE)

        pasta_croqui = tmp_path / "croqui_local"
        pasta_croqui.mkdir()
        (pasta_croqui / "croqui.yaml").write_text("nome: Versao Local\n", encoding="utf-8")

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        with patch.object(pygit2.Remote, "fetch"):
            resultado = servico.sincronizar_pr_remota(
                id_croqui="bau",
                nome_branch="edicao-bau-conflito",
                caminho_database_croqui=pasta_croqui,
            )
            assert resultado.status == StatusSincronizacao.CONFLITO
            assert any("croqui.yaml" in a for a in resultado.arquivos_conflito)
            assert (pasta_croqui / "croqui.yaml").read_text(
                encoding="utf-8"
            ) == "nome: Versao Local\n"
            assert repo.lookup_reference("refs/heads/edicao-bau-conflito").target == c_loc_oid

    def teste_resolver_conflito_pr_manter_local(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        repo.remotes.create("origin", "https://github.com/exemplo/repo.git")
        commit_base = repo.lookup_reference("refs/remotes/origin/main").peel()

        branch_local = repo.create_branch("edicao-bau-res-local", commit_base)
        repo.checkout(branch_local)
        dir_croqui = repo_dir / "database" / "bau"
        dir_croqui.mkdir(parents=True, exist_ok=True)
        (dir_croqui / "croqui.yaml").write_text("nome: Versao Local\n", encoding="utf-8")
        repo.index.add_all()
        repo.index.write()
        t_loc = repo.index.write_tree()
        autor = pygit2.Signature("Local", "local@aresta.local")
        c_loc_oid = repo.create_commit(
            "refs/heads/edicao-bau-res-local", autor, autor, "local", t_loc, [commit_base.id]
        )

        (dir_croqui / "croqui.yaml").write_text("nome: Versao Remota\n", encoding="utf-8")
        repo.index.add_all()
        repo.index.write()
        t_rem = repo.index.write_tree()
        c_rem_oid = repo.create_commit(
            "refs/remotes/origin/edicao-bau-res-local",
            autor,
            autor,
            "remoto",
            t_rem,
            [commit_base.id],
        )

        repo.checkout(branch_local, strategy=pygit2.enums.CheckoutStrategy.FORCE)

        pasta_croqui = tmp_path / "croqui_local"
        pasta_croqui.mkdir()
        (pasta_croqui / "croqui.yaml").write_text("nome: Versao Local\n", encoding="utf-8")

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        resultado = servico.resolver_conflito_pr(
            id_croqui="bau",
            nome_branch="edicao-bau-res-local",
            caminho_database_croqui=pasta_croqui,
            manter_local=True,
        )
        assert resultado.status == StatusSincronizacao.MESCLADO
        commit_merge = repo.lookup_reference("refs/heads/edicao-bau-res-local").peel(pygit2.Commit)
        assert len(commit_merge.parent_ids) == 2
        assert commit_merge.parent_ids[0] == c_loc_oid
        assert commit_merge.parent_ids[1] == c_rem_oid
        assert (pasta_croqui / "croqui.yaml").read_text(encoding="utf-8") == "nome: Versao Local\n"

    def teste_resolver_conflito_pr_adotar_remoto(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        repo.remotes.create("origin", "https://github.com/exemplo/repo.git")
        commit_base = repo.lookup_reference("refs/remotes/origin/main").peel()

        branch_local = repo.create_branch("edicao-bau-res-remoto", commit_base)
        repo.checkout(branch_local)
        dir_croqui = repo_dir / "database" / "bau"
        dir_croqui.mkdir(parents=True, exist_ok=True)
        (dir_croqui / "croqui.yaml").write_text("nome: Versao Local\n", encoding="utf-8")
        repo.index.add_all()
        repo.index.write()
        t_loc = repo.index.write_tree()
        autor = pygit2.Signature("Local", "local@aresta.local")
        c_loc_oid = repo.create_commit(
            "refs/heads/edicao-bau-res-remoto", autor, autor, "local", t_loc, [commit_base.id]
        )

        (dir_croqui / "croqui.yaml").write_text("nome: Versao Remota\n", encoding="utf-8")
        repo.index.add_all()
        repo.index.write()
        t_rem = repo.index.write_tree()
        c_rem_oid = repo.create_commit(
            "refs/remotes/origin/edicao-bau-res-remoto",
            autor,
            autor,
            "remoto",
            t_rem,
            [commit_base.id],
        )

        repo.checkout(branch_local, strategy=pygit2.enums.CheckoutStrategy.FORCE)

        pasta_croqui = tmp_path / "croqui_local"
        pasta_croqui.mkdir()
        (pasta_croqui / "croqui.yaml").write_text("nome: Versao Local\n", encoding="utf-8")

        servico = ServicoSubmissao(caminho_repo_base=repo_dir)
        resultado = servico.resolver_conflito_pr(
            id_croqui="bau",
            nome_branch="edicao-bau-res-remoto",
            caminho_database_croqui=pasta_croqui,
            manter_local=False,
        )
        assert resultado.status == StatusSincronizacao.MESCLADO
        commit_merge = repo.lookup_reference("refs/heads/edicao-bau-res-remoto").peel(pygit2.Commit)
        assert len(commit_merge.parent_ids) == 2
        assert commit_merge.parent_ids[0] == c_loc_oid
        assert commit_merge.parent_ids[1] == c_rem_oid
        assert (pasta_croqui / "croqui.yaml").read_text(encoding="utf-8") == "nome: Versao Remota\n"

    def teste_obter_autor_assinatura_com_sessao(self, tmp_path):
        repo_dir = tmp_path / "repo"
        repo = inicializar_repo_local(repo_dir)
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

        sessao = SessaoUsuario(
            email="escalador@teste.local",
            nome_completo="Escalador da Montanha",
            jwt_supabase="jwt",
            token_atualizacao="ref",
        )
        autor = servico._obter_autor_assinatura(repo, sessao)
        assert autor.name == "Escalador da Montanha"
        assert autor.email == "escalador@teste.local"

    def teste_obter_autor_assinatura_sem_config_git(self, tmp_path):
        repo_dir = tmp_path / "repo_vazio"
        repo = pygit2.init_repository(str(repo_dir), False)
        servico = ServicoSubmissao(caminho_repo_base=repo_dir)

        mock_config = MagicMock()
        mock_config.__getitem__.side_effect = KeyError("user.name")
        with patch.object(pygit2.Repository, "config", property(lambda s: mock_config)):
            autor = servico._obter_autor_assinatura(repo, None)
            assert autor.name == "Aresta Editor"
            assert autor.email == "editor@aresta.local"

    def teste_obter_arquivos_modificados_e_espelhar_ignoram_diferenca_crlf_lf(self, tmp_path):
        """Garante que diferenças puras de CRLF vs LF em arquivos de texto são ignoradas na submissão."""
        import os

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
        idx.add(pygit2.IndexEntry(caminho, blob_oid, pygit2.GIT_FILEMODE_BLOB))
    tree_oid = idx.write_tree(repo)
    autor = pygit2.Signature("Autor Aresta", "autor@aresta.local")
    commit_oid = repo.create_commit(None, autor, autor, mensagem, tree_oid, pais)
    if ref_nome is not None:
        repo.create_reference(ref_nome, commit_oid, force=True)
    return commit_oid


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


class TesteAutoMergeESincronizacaoSeguraB1:
    """Testes comportamentais sem mocks internos para a Frente B1 (PEA-0043)."""

    @responses.activate
    def teste_auto_merge_nova_pr_mescla_limpo_grava_delta_e_atualiza_commit_base_sha(
        self, tmp_path
    ):
        import os

        from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
        from editor.core.workspace import ExperimentalWorkspace

        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]

        # Avança main no bare modificando setor_b.md, removendo imagens e adicionando nova imagem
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
        url_supabase = "https://teste.supabase.co"
        responses.add(
            responses.POST,
            f"{url_supabase}/functions/v1/create-pr",
            json={
                "sucesso": True,
                "pr_number": 201,
                "pr_url": "https://github.com/aresta-climb/aresta_db/pull/201",
            },
            status=200,
        )

        servico = ServicoSubmissao(
            caminho_repo_base=local_dir,
            url_supabase=url_supabase,
            cliente_auth=auth_fake,
            url_git_proxy=str(bare_dir),
        )
        sessao = SessaoUsuario(
            email="autor@aresta.local",
            nome_completo="Autor Aresta",
            jwt_supabase="jwt_ok",
            token_atualizacao="ref_ok",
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

        # Commit realmente enviado ao bare com pai único [c1_oid]
        commit_remoto = bare.lookup_reference(f"refs/heads/{resultado.nome_branch}").peel(
            pygit2.Commit
        )
        assert commit_remoto.parent_ids == [c1_oid]

        # Rascunho recebeu apenas o delta: foto_manter preservou mtime, subpasta vazia foi removida
        assert int(foto_manter.stat().st_mtime) == mtime_antigo
        assert (db_dir / "setor_a.md").read_bytes() == b"Linha A editada pelo usuario\n"
        assert (db_dir / "setor_b.md").read_bytes() == b"Linha B atualizada na main\n"
        assert (db_dir / "imagens" / "nova_main.png").read_bytes() == b"IMG_MAIN"
        assert not (db_dir / "imagens" / "obsoleta.png").exists()
        assert not (db_dir / "imagens" / "sub").exists()

    @responses.activate
    def teste_auto_merge_pr_existente_cria_merge_commit_tip_head_e_push_fast_forward(
        self, tmp_path
    ):
        from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
        from editor.core.workspace import ExperimentalWorkspace

        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]

        # Cria PR existente no bare a partir de c0
        nome_branch = "edicao-bau-pr123456"
        c_tip_oid = _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{nome_branch}",
            {"database/bau/setor_a.md": b"Linha A v1 da PR\n"},
            [c0_oid],
            "Primeiro commit da PR",
            arvore_base=c0.tree,
        )
        # Avança main no bare em arquivo distinto
        c1_oid = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/main",
            {"database/bau/setor_b.md": b"Linha B v2 da main\n"},
            [c0_oid],
            "Commit paralelo na main",
            arvore_base=c0.tree,
        )

        # Sincroniza refs no clone local (main em c1; PR existente ainda apenas remota -> testa fetch automático!)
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
        url_supabase = "https://teste.supabase.co"
        responses.add(
            responses.POST,
            f"{url_supabase}/functions/v1/create-pr",
            json={
                "sucesso": True,
                "pr_number": 202,
                "pr_url": "https://github.com/aresta-climb/aresta_db/pull/202",
            },
            status=200,
        )

        servico = ServicoSubmissao(
            caminho_repo_base=local_dir,
            url_supabase=url_supabase,
            cliente_auth=auth_fake,
            url_git_proxy=str(bare_dir),
        )
        sessao = SessaoUsuario(
            email="autor@aresta.local",
            nome_completo="Autor Aresta",
            jwt_supabase="jwt_ok",
            token_atualizacao="ref_ok",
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

        # Valida ordem exata de pais [commit_tip_pr, commit_head] e push fast-forward real no bare
        commit_pr_bare = bare.lookup_reference(f"refs/heads/{nome_branch}").peel(pygit2.Commit)
        assert commit_pr_bare.parent_ids == [c_tip_oid, c1_oid]

        # Reenvio imediato com o mesmo conteúdo após merge (tree == tip) -> sem_alteracoes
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

        # Nova edição com tip já descendente de main (commit_base_sha antigo) -> pai único [commit_pr_bare]
        (db_dir / "setor_a.md").write_bytes(b"Linha A v3 apos merge\n")
        responses.add(
            responses.POST,
            f"{url_supabase}/functions/v1/create-pr",
            json={
                "sucesso": True,
                "pr_number": 202,
                "pr_url": "https://github.com/aresta-climb/aresta_db/pull/202",
            },
            status=200,
        )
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

    @responses.activate
    def teste_auto_merge_conflito_nova_pr_e_pr_existente_ancoram_sem_tocar_rascunho(self, tmp_path):
        from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
        from editor.core.workspace import ExperimentalWorkspace

        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]

        # Main altera a mesma linha de croqui.yaml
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
        url_supabase = "https://teste.supabase.co"
        responses.add(
            responses.POST,
            f"{url_supabase}/functions/v1/create-pr",
            json={
                "sucesso": True,
                "pr_number": 203,
                "pr_url": "https://github.com/aresta-climb/aresta_db/pull/203",
            },
            status=200,
        )

        servico = ServicoSubmissao(
            caminho_repo_base=local_dir,
            url_supabase=url_supabase,
            cliente_auth=auth_fake,
            url_git_proxy=str(bare_dir),
        )
        sessao = SessaoUsuario(
            email="autor@aresta.local",
            nome_completo="Autor Aresta",
            jwt_supabase="jwt_ok",
            token_atualizacao="ref_ok",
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
        responses.add(
            responses.POST,
            f"{url_supabase}/functions/v1/create-pr",
            json={
                "sucesso": True,
                "pr_number": 203,
                "pr_url": "https://github.com/aresta-climb/aresta_db/pull/203",
            },
            status=200,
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

    def teste_auto_merge_sem_alteracoes_em_relacao_ao_base_ou_head(self, tmp_path):
        from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake

        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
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

    @responses.activate
    def teste_auto_merge_fetch_commit_base_ausente_e_falha_explicita_com_sentry(
        self, tmp_path, monkeypatch
    ):
        from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
        from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
        from editor.core.telemetria_fake import TransporteSentryFake

        # Bare começa apenas com c1 em main; clone local busca main antes de c0 existir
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

        # Clone local só conhece c1 inicialmente (não tem o objeto c0)
        local_dir = tmp_path / "local_raso"
        local = pygit2.init_repository(str(local_dir), initial_head="main")
        local.remotes.create("origin", str(bare_dir))
        local.remotes["origin"].fetch(["+refs/heads/main:refs/remotes/origin/main"])
        local.create_reference("refs/heads/main", c1_oid, force=True)
        local.set_head("refs/heads/main")

        # Agora cria c0 no bare (simulando commit antigo não presente no clone raso)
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
        url_supabase = "https://teste.supabase.co"
        responses.add(
            responses.POST,
            f"{url_supabase}/functions/v1/create-pr",
            json={
                "sucesso": True,
                "pr_number": 204,
                "pr_url": "https://github.com/aresta-climb/aresta_db/pull/204",
            },
            status=200,
        )

        servico = ServicoSubmissao(
            caminho_repo_base=local_dir,
            url_supabase=url_supabase,
            cliente_auth=auth_fake,
            url_git_proxy=str(bare_dir),
        )
        sessao = SessaoUsuario(
            email="autor@aresta.local",
            nome_completo="Autor Aresta",
            jwt_supabase="jwt_ok",
            token_atualizacao="ref_ok",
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
        local.remotes.set_url("origin", "http://127.0.0.1:1/repo-inexistente.git")
        monkeypatch.setenv("ARESTA_DESATIVAR_TELEMETRIA", "0")
        transporte = TransporteSentryFake()
        inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte)
        try:
            with pytest.raises(ErroSubmissao, match="Não foi possível baixar o commit base"):
                servico.submeter_sugestao(
                    caminho_database_croqui=db_dir,
                    id_croqui="bau",
                    titulo="Base indisponivel",
                    descricao="Falha no fetch",
                    sessao=sessao,
                    commit_base_sha="a" * 40,
                )
        finally:
            encerrar_telemetria(timeout=0.5)

        eventos = [
            e
            for e in transporte.eventos
            if e.get("tags", {}).get("etapa_falha") == "fetch_commit_base_auto_merge"
        ]
        assert len(eventos) == 1

        # 3. SHA que aponta para árvore (não-commit) após fetch falha explicitamente com ErroSubmissao
        local.remotes.set_url("origin", str(bare_dir))
        tree_oid_str = str(local[c1_oid].tree.id)
        with pytest.raises(ErroSubmissao, match="não encontrado após fetch"):
            servico.submeter_sugestao(
                caminho_database_croqui=db_dir,
                id_croqui="bau",
                titulo="Base nao commit",
                descricao="SHA de tree",
                sessao=sessao,
                commit_base_sha=tree_oid_str,
            )

    def teste_resolver_tip_pr_existente_caminhos_local_e_remoto(self, tmp_path):
        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
        nome_branch = "edicao-bau-tipcheck"

        c_pr1 = _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{nome_branch}",
            {"database/bau/setor_a.md": b"v1\n"},
            [c0_oid],
            "PR v1",
            arvore_base=c0.tree,
        )
        c_pr2 = _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{nome_branch}",
            {"database/bau/setor_a.md": b"v2\n"},
            [c_pr1],
            "PR v2",
            arvore_base=bare[c_pr1].tree,
        )
        local.remotes["origin"].fetch(
            [f"+refs/heads/{nome_branch}:refs/remotes/origin/{nome_branch}"]
        )
        servico = ServicoSubmissao(caminho_repo_base=local_dir)

        # 1. Local atrás do remoto -> avança local para remoto (c_pr2)
        local.create_reference(f"refs/heads/{nome_branch}", c_pr1, force=True)
        tip = servico._resolver_tip_pr_existente(local, nome_branch)
        assert tip.id == c_pr2
        assert local.lookup_reference(f"refs/heads/{nome_branch}").target == c_pr2

        # 2. Local à frente do remoto -> retorna local
        c_local_ahead = _criar_arvore_commit_no_repo(
            local,
            f"refs/heads/{nome_branch}",
            {"database/bau/setor_a.md": b"v3 local\n"},
            [c_pr2],
            "Local ahead",
            arvore_base=local[c_pr2].tree,
        )
        assert servico._resolver_tip_pr_existente(local, nome_branch).id == c_local_ahead

        # 3. Divergentes (nem ancestral nem descendente) -> retorna local
        c_div = _criar_arvore_commit_no_repo(
            local,
            f"refs/remotes/origin/{nome_branch}",
            {"database/bau/setor_b.md": b"remoto div\n"},
            [c_pr2],
            "Remoto div",
            arvore_base=local[c_pr2].tree,
        )
        assert c_div != c_local_ahead
        assert servico._resolver_tip_pr_existente(local, nome_branch).id == c_local_ahead

    def teste_sincronizar_pr_remota_bloqueia_schema_futuro_antes_de_mutar_ref_ou_disco(
        self, tmp_path
    ):
        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
        nome_branch = "edicao-bau-schema99"
        local.create_reference(f"refs/heads/{nome_branch}", c0_oid, force=True)

        # Remoto avança com ultima_migracao: 99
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
        # Ref local e disco intocados
        assert local.lookup_reference(f"refs/heads/{nome_branch}").target == c0_oid
        assert (db_dir / "croqui.yaml").read_bytes() == (
            b"id: bau\nultima_migracao: 1\nnome: Rascunho Local\n"
        )

    def teste_sincronizar_pr_remota_preserva_edicoes_locais_em_ff_divergencia_e_sem_branch_local(
        self, tmp_path
    ):
        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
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

        # Caso C: Branch local inexistente com commit_base_sha (limpo e conflito) e sem commit_base_sha
        br_sem_local = "edicao-bau-sem-local"
        _criar_arvore_commit_no_repo(
            bare,
            f"refs/heads/{br_sem_local}",
            {"database/bau/setor_b.md": b"Linha B remota nova\n"},
            [c0_oid],
            "Commit remoto",
            arvore_base=c0.tree,
        )
        # C1: sem commit_base_sha e rascunho divergente -> CONFLITO sem criar ref local
        _, db_c1 = _criar_workspace_rascunho_b1(
            tmp_path / "caso_c1",
            "",
            {"setor_b.md": b"Rascunho divergente\n"},
        )
        res_c1 = servico.sincronizar_pr_remota(
            id_croqui="bau",
            nome_branch=br_sem_local,
            caminho_database_croqui=db_c1,
            versao_editor=1,
        )
        assert res_c1.status == StatusSincronizacao.CONFLITO
        assert f"refs/heads/{br_sem_local}" not in local.references

        # C2: com commit_base_sha e conflito no rascunho -> CONFLITO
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

        # Caso E: Branch divergente com rascunho pendente LIMPO em arquivo terceiro -> MESCLADO preservando tudo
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

        # Caso E2: Branch divergente sem edições pendentes no rascunho (tree_rascunho == commit_local.tree)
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
        self, tmp_path
    ):
        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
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

        # 3. Sem branch local e sem commit_base_sha: manter_local=True e manter_local=False
        local.references.delete(f"refs/heads/{br_sem}")
        res_sem_anc_local = servico.resolver_conflito_pr(
            id_croqui="bau",
            nome_branch=br_sem,
            caminho_database_croqui=db_sem,
            manter_local=True,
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
        self, tmp_path
    ):
        from editor.core.workspace import ExperimentalWorkspace

        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
        servico = ServicoSubmissao(caminho_repo_base=local_dir)

        # Subcaso A: merge remoto [c_pr, c_main] onde c_main pertence à linhagem da main
        c_main1 = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/main",
            {"database/bau/setor_b.md": b"B na main 1\n"},
            [c0_oid],
            "Main 1",
            arvore_base=c0.tree,
        )
        c_main2 = _criar_arvore_commit_no_repo(
            bare,
            "refs/heads/main",
            {"README.md": b"# Main 2\n"},
            [c_main1],
            "Main 2",
            arvore_base=bare[c_main1].tree,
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

        # Merge commit da reconciliação com parents=[c_pr, c_main1] (ancestral da main)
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

        # Subcaso B: merge remoto [c_pr, c_tag] onde c_tag corresponde a tag `schema-v1` (fora de main)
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

        # Subcaso C (fail-closed): merge interno [c_pr, c_interno] fora de main/tags -> NÃO atualiza commit_base_sha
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

        # Subcaso D: merge com commit exatamente igual a refs/remotes/origin/main quando refs/heads/main não existe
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

    @responses.activate
    def teste_auto_merge_nao_muta_rascunho_e_restaura_ref_em_falha_de_push_ou_pr(self, tmp_path):
        """Em falha de push ou create-pr, rascunho e commit_base_sha não mudam e refs/heads/<branch> é restaurada."""
        from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
        from editor.core.workspace import ExperimentalWorkspace

        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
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
        url_supabase = "https://teste.supabase.co"
        servico_pr_falha = ServicoSubmissao(
            caminho_repo_base=local_dir,
            url_supabase=url_supabase,
            cliente_auth=auth_fake,
            url_git_proxy=str(bare_dir),
        )
        responses.add(
            responses.POST,
            f"{url_supabase}/functions/v1/create-pr",
            json={"error": "Erro interno 500"},
            status=500,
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

    @responses.activate
    def teste_ciclo_conflito_resolvido_envia_push_ao_remoto_sem_merge_degenerado(self, tmp_path):
        """Prova o ciclo completo sincronizar(CONFLITO) -> resolver_conflito_pr -> submeter_sugestao no bare real."""
        from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake

        bare_dir, bare, local_dir, local, c0_oid = _criar_ambiente_bare_b1(tmp_path)
        c0 = bare[c0_oid]
        nome_br = "edicao-bau-ciclo-conflito"

        # Commit inicial da PR em bare e local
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

        # Remoto avança em fast-forward (ex.: robô de triagem) mexendo em setor_a.md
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

        # Rascunho local do autor tem edição conflitante em setor_a.md
        ws_dir, db_dir = _criar_workspace_rascunho_b1(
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
        url_supabase = "https://teste.supabase.co"
        servico = ServicoSubmissao(
            caminho_repo_base=local_dir,
            url_supabase=url_supabase,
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

        # 3. Submissão em seguida DEVE fazer push do commit resolvido (não retornar sem_alteracoes=True)
        responses.add(
            responses.POST,
            f"{url_supabase}/functions/v1/create-pr",
            json={"pr_number": 99, "pr_url": "https://github.com/aresta-climb/aresta_db/pull/99"},
            status=200,
        )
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
        local.create_reference(f"refs/heads/{nome_local_apenas}", commit_resolvido.id, force=True)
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
