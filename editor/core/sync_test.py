# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path
from types import SimpleNamespace

import pygit2
import pytest

from editor.core.sync import (
    ErroSincronizacaoGit,
    GerenciadorSincronizacao,
    _tratar_erro_git,
)


def _criar_commit_em_repo_local(
    repo: pygit2.Repository,
    arquivo_rel: str,
    conteudo: str,
    nome_branch: str = "main",
) -> str:
    caminho_arq = Path(repo.workdir) / arquivo_rel
    caminho_arq.parent.mkdir(parents=True, exist_ok=True)
    caminho_arq.write_text(conteudo, encoding="utf-8")

    repo.index.add(arquivo_rel)
    repo.index.write()
    tree = repo.index.write_tree()
    autor = pygit2.Signature("Autor Teste", "autor@arestaclimb.com")
    ref_nome = f"refs/heads/{nome_branch}"
    try:
        ref_existente = repo.lookup_reference(ref_nome)
        pais = [ref_existente.target]
    except KeyError:
        pais = []
    commit_oid = repo.create_commit(ref_nome, autor, autor, f"Commit {arquivo_rel}", tree, pais)
    repo.set_head(ref_nome)
    return str(commit_oid)


def test_obter_url_clone_padrao_personalizado_e_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deve retornar a URL oficial por padrão, permitindo repositório customizado ou override por env/arg."""
    monkeypatch.delenv("ARESTA_GIT_UPSTREAM_URL", raising=False)
    gerenciador = GerenciadorSincronizacao(tmp_path / "repo")
    assert gerenciador.obter_url_clone() == "https://github.com/aresta-climb/aresta_db.git"
    assert (
        gerenciador.obter_url_clone("outro-org/outro_repo")
        == "https://github.com/outro-org/outro_repo.git"
    )

    remoto_env = str(tmp_path / "remoto_env.git")
    monkeypatch.setenv("ARESTA_GIT_UPSTREAM_URL", remoto_env)
    assert gerenciador.obter_url_clone() == remoto_env

    remoto_explicito = str(tmp_path / "remoto_explicito.git")
    gerenciador_exp = GerenciadorSincronizacao(
        tmp_path / "clone_exp", url_upstream=remoto_explicito
    )
    assert gerenciador_exp.obter_url_clone() == remoto_explicito


def test_configurar_remotes_mantem_apenas_origin_e_remove_upstream_e_proxy_legados(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Deve garantir apenas o remote origin e remover quaisquer remotes upstream e proxy existentes."""
    monkeypatch.delenv("ARESTA_GIT_UPSTREAM_URL", raising=False)
    caminho_repo = tmp_path / "repo_local"
    repo = pygit2.init_repository(str(caminho_repo), False)
    sha_inicial = _criar_commit_em_repo_local(repo, "README.md", "v1\n")

    gerenciador = GerenciadorSincronizacao(caminho_repo)
    gerenciador.configurar_remotes()

    repo_reaberto = pygit2.Repository(str(caminho_repo))
    nomes_remotes = [r.name for r in repo_reaberto.remotes]
    assert nomes_remotes == ["origin"]
    assert repo_reaberto.remotes["origin"].url == "https://github.com/aresta-climb/aresta_db.git"

    # Simula estado legado com remote upstream congelado, proxy efêmero e origin com URL antiga
    repo_reaberto.remotes.set_url("origin", "https://github.com/antigo/aresta_db.git")
    repo_reaberto.remotes.create("upstream", "https://github.com/aresta-climb/aresta_db.git")
    repo_reaberto.remotes.create("proxy", "https://proxy.arestaclimb.com.br")
    repo_reaberto.create_reference(
        "refs/remotes/upstream/main", pygit2.Oid(hex=sha_inicial), force=True
    )

    nova_url = "https://github.com/aresta-climb/novo_aresta_db.git"
    gerenciador.configurar_remotes(url_upstream=nova_url)

    repo_limpo = pygit2.Repository(str(caminho_repo))
    assert [r.name for r in repo_limpo.remotes] == ["origin"]
    assert repo_limpo.remotes["origin"].url == nova_url
    assert "refs/remotes/upstream/main" not in repo_limpo.references


def test_fazer_fetch_e_checkout_usam_exclusivamente_origin_main(
    tmp_path: Path,
) -> None:
    """Deve atualizar origin/main no fetch e fazer checkout ignorando qualquer ref upstream/main obsoleta."""
    caminho_remoto = tmp_path / "remoto_oficial.git"
    repo_remoto = pygit2.init_repository(str(caminho_remoto), False)
    sha_v1 = _criar_commit_em_repo_local(
        repo_remoto, "database/croqui_teste/croqui.yaml", "id: croqui_teste\nnome: V1\n"
    )

    caminho_clone = tmp_path / "aresta_db_local"
    sync = GerenciadorSincronizacao(caminho_clone, url_upstream=str(caminho_remoto))
    sync.clonar(str(caminho_remoto))

    # Injeta uma referência legada upstream/main apontando para V1 enquanto o remoto avança para V2
    repo_local = pygit2.Repository(str(caminho_clone))
    repo_local.create_reference("refs/remotes/upstream/main", pygit2.Oid(hex=sha_v1), force=True)

    sha_v2 = _criar_commit_em_repo_local(
        repo_remoto, "database/croqui_teste/croqui.yaml", "id: croqui_teste\nnome: V2\n"
    )
    assert sha_v1 != sha_v2

    sync.configurar_remotes()
    sync.fazer_fetch()
    sync.fazer_checkout_main_upstream()

    conteudo_atualizado = (caminho_clone / "database/croqui_teste/croqui.yaml").read_text(
        encoding="utf-8"
    )
    assert "nome: V2" in conteudo_atualizado
    repo_verificado = pygit2.Repository(str(caminho_clone))
    assert str(repo_verificado.head.target) == sha_v2


def test_fazer_checkout_main_upstream_cria_branch_local_quando_ausente_e_ignora_sem_remoto(
    tmp_path: Path,
) -> None:
    """Deve criar a branch local main a partir de origin/main quando ausente, ou não fazer nada sem origin/main."""
    caminho_vazio = tmp_path / "repo_vazio"
    pygit2.init_repository(str(caminho_vazio), False)
    sync_vazio = GerenciadorSincronizacao(caminho_vazio)
    sync_vazio.fazer_checkout_main_upstream()

    caminho_repo = tmp_path / "repo_sem_main_local"
    repo = pygit2.init_repository(str(caminho_repo), False)
    sha = _criar_commit_em_repo_local(repo, "arquivo.txt", "conteudo\n", nome_branch="outra")
    repo.create_reference("refs/remotes/origin/main", pygit2.Oid(hex=sha), force=True)
    assert "main" not in repo.branches.local

    sync = GerenciadorSincronizacao(caminho_repo)
    sync.fazer_checkout_main_upstream()

    repo_apos = pygit2.Repository(str(caminho_repo))
    assert "main" in repo_apos.branches.local
    assert str(repo_apos.branches.local["main"].target) == sha
    assert repo_apos.config.get_bool("core.autocrlf") is False


def test_clonar_suporta_branch_master_e_falha_em_repositorio_vazio_ou_url_invalida(
    tmp_path: Path,
) -> None:
    """Deve aceitar origin/master quando origin/main não existir, e levantar erros adequados em falhas."""
    caminho_remoto_master = tmp_path / "remoto_master.git"
    repo_master = pygit2.init_repository(str(caminho_remoto_master), False)
    _criar_commit_em_repo_local(repo_master, "README.md", "ramo master\n", nome_branch="master")

    caminho_clone_master = tmp_path / "clone_master"
    sync_master = GerenciadorSincronizacao(caminho_clone_master)
    sync_master.clonar(str(caminho_remoto_master))
    assert (caminho_clone_master / "README.md").read_text(encoding="utf-8") == "ramo master\n"

    caminho_remoto_vazio = tmp_path / "remoto_vazio.git"
    pygit2.init_repository(str(caminho_remoto_vazio), True)
    sync_vazio = GerenciadorSincronizacao(tmp_path / "clone_vazio")
    with pytest.raises(RuntimeError, match="Não foi possível encontrar a branch main ou master"):
        sync_vazio.clonar(str(caminho_remoto_vazio))

    sync_http_invalido = GerenciadorSincronizacao(tmp_path / "clone_http_invalido")
    with pytest.raises(ErroSincronizacaoGit):
        sync_http_invalido.clonar("http://127.0.0.1:1/repo_inexistente.git")


def test_fazer_fetch_traduz_giterror_e_tratar_erro_git_no_error(tmp_path: Path) -> None:
    """Deve traduzir falhas de fetch em ErroSincronizacaoGit e mapear 'no error' para mensagem amigável."""
    caminho_repo = tmp_path / "repo_fetch_falho"
    repo = pygit2.init_repository(str(caminho_repo), False)
    repo.remotes.create("origin", str(tmp_path / "nao_existe.git"))

    sync = GerenciadorSincronizacao(caminho_repo)
    with pytest.raises(ErroSincronizacaoGit, match="Erro no Git ao sincronizar"):
        sync.fazer_fetch()

    erro_opaco = _tratar_erro_git(pygit2.GitError("no error"))
    assert "tempo limite" in str(erro_opaco).lower()


def test_reset_hard_restaura_arvore_de_trabalho(tmp_path: Path) -> None:
    """Deve restaurar alterações locais para o commit atual de HEAD ao executar reset_hard."""
    caminho_repo = tmp_path / "repo_reset"
    repo = pygit2.init_repository(str(caminho_repo), False)
    _criar_commit_em_repo_local(repo, "dados.txt", "original\n")

    arquivo = caminho_repo / "dados.txt"
    arquivo.write_text("modificado\n", encoding="utf-8")
    assert arquivo.read_text(encoding="utf-8") == "modificado\n"

    sync = GerenciadorSincronizacao(caminho_repo)
    sync.reset_hard()
    assert arquivo.read_text(encoding="utf-8") == "original\n"


def test_callbacks_credenciais_e_progresso(tmp_path: Path) -> None:
    """Deve fornecer credenciais UserPass quando houver token, Passthrough sem token e reportar progresso."""
    progresso_valores: list[float] = []
    gerenciador_com_token = GerenciadorSincronizacao(tmp_path / "repo", token="token-secreto")
    callbacks = gerenciador_com_token.criar_callbacks_remotos(lambda p: progresso_valores.append(p))

    cred = callbacks.credentials("https://github.com", "git", 0)
    assert isinstance(cred, pygit2.UserPass)

    gerenciador_sem_token = GerenciadorSincronizacao(tmp_path / "repo", token=None)
    callbacks_sem_token = gerenciador_sem_token.criar_callbacks_remotos()
    with pytest.raises(pygit2.Passthrough):
        callbacks_sem_token.credentials("https://github.com", "git", 0)

    callbacks.transfer_progress(SimpleNamespace(total_objects=100, received_objects=50))
    assert progresso_valores == [50.0]

    callbacks.transfer_progress(SimpleNamespace(total_objects=0, received_objects=0))
    assert len(progresso_valores) == 1


def test_gerenciador_sincronizacao_serializa_com_lock_externo(tmp_path: Path) -> None:
    """Deve serializar operações Git usando lockfile externo sem poluir a pasta do repositório."""
    import threading
    import time

    from editor.core.instancia_unica import trava_arquivo_operacao

    caminho_repo = tmp_path / "aresta_db"
    repo = pygit2.init_repository(str(caminho_repo), False)
    _criar_commit_em_repo_local(repo, "README.md", "base\n")

    lock_esperado = tmp_path / ".aresta_db_git.lock"
    eventos: list[str] = []
    lock_adquirido = threading.Event()

    def _segurar_lock() -> None:
        with trava_arquivo_operacao(lock_esperado, timeout_s=2.0):
            eventos.append("lock_inicio")
            lock_adquirido.set()
            time.sleep(0.12)
            eventos.append("lock_fim")

    t = threading.Thread(target=_segurar_lock)
    t.start()
    assert lock_adquirido.wait(timeout=1.0)

    sync = GerenciadorSincronizacao(caminho_repo, url_upstream=str(tmp_path / "remoto.git"))
    sync.configurar_remotes()
    eventos.append("remotes_fim")
    t.join()

    assert eventos == ["lock_inicio", "lock_fim", "remotes_fim"]
    assert not lock_esperado.exists()
    assert not list(caminho_repo.glob("*.lock"))


def _criar_remoto_com_schema(tmp_path: Path, *, criar_tag: bool) -> tuple[Path, str, str]:
    """Cria remoto bare com commit v10 (e opcional tag anotada `schema-v10`) e commit v11 na main."""
    remoto_bare = tmp_path / "remoto_schema.git"
    pygit2.init_repository(str(remoto_bare), bare=True)

    staging = tmp_path / "staging_schema"
    repo_st = pygit2.init_repository(str(staging), initial_head="main")
    repo_st.remotes.create("origin", str(remoto_bare))

    sha_v10 = _criar_commit_em_repo_local(
        repo_st,
        "migracoes/0010_traducoes.py",
        "def migrar(p): pass\n",
    )
    sha_v10 = _criar_commit_em_repo_local(
        repo_st,
        "database/capelinha/croqui.yaml",
        "id: capelinha\nnome: Capelinha V10\nultima_migracao: 10\n",
    )
    if criar_tag:
        autor = pygit2.Signature("Bot", "bot@aresta.local")
        repo_st.create_tag(
            "schema-v10",
            pygit2.Oid(hex=sha_v10),
            pygit2.enums.ObjectType.COMMIT,
            autor,
            "Marco schema v10",
        )
    sha_v11 = _criar_commit_em_repo_local(
        repo_st,
        "migracoes/0011_futura.py",
        "def migrar(p): pass\n",
    )
    sha_v11 = _criar_commit_em_repo_local(
        repo_st,
        "database/capelinha/croqui.yaml",
        "id: capelinha\nnome: Capelinha V11\nultima_migracao: 11\n",
    )

    refspecs = ["refs/heads/main:refs/heads/main"]
    if criar_tag:
        refspecs.append("refs/tags/schema-v10:refs/tags/schema-v10")
    repo_st.remotes["origin"].push(refspecs)
    return remoto_bare, sha_v10, sha_v11


def test_garantir_base_compativel_main_ja_compativel(tmp_path: Path) -> None:
    """Quando origin/main tem versão <= versao_editor, faz checkout único em origin/main."""
    remoto_bare, _, sha_v11 = _criar_remoto_com_schema(tmp_path, criar_tag=True)
    clone_dir = tmp_path / "base_repo"
    sync = GerenciadorSincronizacao(clone_dir, url_upstream=str(remoto_bare))
    sync.clonar(str(remoto_bare), fazer_checkout=False)

    res = sync.garantir_base_compativel(versao_editor=11)
    assert res.compativel is True
    assert res.origem == "main"
    assert res.versao_repo == 11
    assert res.commit_sha == sha_v11
    assert "Capelinha V11" in (clone_dir / "database/capelinha/croqui.yaml").read_text("utf-8")


def test_garantir_base_compativel_usa_tag_schema_v_n_transparentemente(tmp_path: Path) -> None:
    """Quando origin/main está em v11 e editor suporta v10, posiciona main na tag anotada schema-v10."""
    remoto_bare, sha_v10, _ = _criar_remoto_com_schema(tmp_path, criar_tag=True)
    clone_dir = tmp_path / "base_repo"
    sync = GerenciadorSincronizacao(clone_dir, url_upstream=str(remoto_bare))
    sync.clonar(str(remoto_bare), fazer_checkout=False)

    res = sync.garantir_base_compativel(versao_editor=10)
    assert res.compativel is True
    assert res.origem == "tag_schema"
    assert res.tag_utilizada == "schema-v10"
    assert res.commit_sha == sha_v10
    assert res.versao_repo == 11
    assert "Capelinha V10" in (clone_dir / "database/capelinha/croqui.yaml").read_text("utf-8")
    assert sync.obter_sha_main_se_compativel(versao_editor=10) == sha_v10
    assert sync.obter_sha_main_se_compativel(versao_editor=9) is None


def test_garantir_base_compativel_contingencia_api_commits_quando_tag_ausente(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sem tag schema-v10 no remoto, reporta Sentry e descobre commit pai via ClienteCommitsGithubFake."""
    from editor.core.cliente_commits_github import ArquivoCommitGithub
    from editor.core.cliente_commits_github_fake import ClienteCommitsGithubFake
    from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
    from editor.core.telemetria_fake import TransporteSentryFake

    monkeypatch.setenv("ARESTA_DESATIVAR_TELEMETRIA", "0")
    transporte = TransporteSentryFake()

    remoto_bare, sha_v10, sha_v11 = _criar_remoto_com_schema(tmp_path, criar_tag=False)
    clone_dir = tmp_path / "base_repo"
    sync = GerenciadorSincronizacao(clone_dir, url_upstream=str(remoto_bare))
    sync.clonar(str(remoto_bare), fazer_checkout=False)

    fake_api = ClienteCommitsGithubFake()
    fake_api.registrar_commit(
        sha=sha_v11,
        pai_sha=sha_v10,
        arquivos=(ArquivoCommitGithub("migracoes/0011_futura.py", "added"),),
    )

    assert inicializar_telemetria(
        dsn="https://public@example.com/1",
        ambiente="test",
        transporte=transporte,
    )
    try:
        res = sync.garantir_base_compativel(versao_editor=10, cliente_commits_github=fake_api)
    finally:
        encerrar_telemetria(timeout=0.5)

    assert res.compativel is True
    assert res.origem == "api_commits_fallback"
    assert res.commit_sha == sha_v10
    assert "Capelinha V10" in (clone_dir / "database/capelinha/croqui.yaml").read_text("utf-8")
    assert any(
        ev.get("tags", {}).get("etapa_falha") == "tag_schema_ausente" for ev in transporte.eventos
    )


def test_garantir_base_compativel_casos_borda_sem_migracoes_sem_refs_e_fetch_sha_falho(
    tmp_path: Path,
) -> None:
    """Cobre repo vazio sem refs, repo sem pasta migracoes, API retornando None e fetch HTTP falho de SHA."""
    from editor.core.cliente_commits_github import ArquivoCommitGithub
    from editor.core.cliente_commits_github_fake import ClienteCommitsGithubFake

    # 1. Pasta sem .git -> obter_sha_main_se_compativel retorna None
    sync_inexistente = GerenciadorSincronizacao(tmp_path / "sem_git")
    assert sync_inexistente.obter_sha_main_se_compativel(10) is None

    # 2. Repo Git vazio sem branches -> obter_sha_main_se_compativel None e garantir_base_compativel False
    repo_vazio_dir = tmp_path / "repo_vazio"
    pygit2.init_repository(str(repo_vazio_dir), False)
    sync_vazio = GerenciadorSincronizacao(repo_vazio_dir)
    assert sync_vazio.obter_sha_main_se_compativel(10) is None
    res_vazio = sync_vazio.garantir_base_compativel(10)
    assert res_vazio.compativel is False
    assert res_vazio.origem == "base_incompativel"

    # 3. Repo sem pasta migracoes/ -> versão 0 <= 10 (compatível)
    repo_sem_mig = tmp_path / "repo_sem_mig"
    r_sm = pygit2.init_repository(str(repo_sem_mig), initial_head="main")
    sha_sm = _criar_commit_em_repo_local(r_sm, "README.md", "oi\n")
    sync_sm = GerenciadorSincronizacao(repo_sem_mig)
    res_sm = sync_sm.garantir_base_compativel(10, usar_origin=False)
    assert res_sm.compativel is True
    assert res_sm.versao_repo == 0
    assert res_sm.commit_sha == sha_sm

    # 4. API retorna None (nenhum commit compatível) e API retorna SHA ausente localmente com remote HTTP falho
    remoto_bare, _, sha_v11 = _criar_remoto_com_schema(tmp_path, criar_tag=False)
    clone_dir = tmp_path / "base_repo_http"
    sync_http = GerenciadorSincronizacao(clone_dir, url_upstream=str(remoto_bare))
    sync_http.clonar(str(remoto_bare), fazer_checkout=False)
    repo_local = pygit2.Repository(str(clone_dir))
    repo_local.remotes.set_url("origin", "http://127.0.0.1:1/inexistente.git")

    fake_sem_pai = ClienteCommitsGithubFake()
    res_sem_pai = sync_http.garantir_base_compativel(10, cliente_commits_github=fake_sem_pai)
    assert res_sem_pai.compativel is False

    fake_sha_ausente = ClienteCommitsGithubFake()
    fake_sha_ausente.registrar_commit(
        sha=sha_v11,
        pai_sha="a" * 40,
        arquivos=(ArquivoCommitGithub("migracoes/0011_futura.py", "added"),),
    )
    res_fetch_falho = sync_http.garantir_base_compativel(
        10, cliente_commits_github=fake_sha_ausente
    )
    assert res_fetch_falho.compativel is False

    # 5. Fetch real de SHA ausente localmente a partir de remoto bare via refspec explícito
    # Cria um segundo repo contendo apenas sha_v11 (branch órfã) e busca sha_v10 do remoto_bare
    remoto_orfao = tmp_path / "remoto_orfao.git"
    r_orfao = pygit2.init_repository(str(remoto_orfao), bare=True)
    # Adiciona o commit v10 em um ref do remoto_orfao para o fetch por refspec baixar
    staging2 = tmp_path / "staging2"
    r_st2 = pygit2.init_repository(str(staging2), initial_head="main")
    r_st2.remotes.create("origin", str(remoto_orfao))
    sha_alvo = _criar_commit_em_repo_local(r_st2, "migracoes/0010_ok.py", "def migrar(p): pass\n")
    r_st2.remotes["origin"].push(["refs/heads/main:refs/heads/outra"])
    _ = r_orfao

    # Aponta clone local para remoto_orfao (origin/main continua em v11 localmente, sha_alvo não está local)
    repo_local.remotes.set_url("origin", str(remoto_orfao))
    fake_sha_remoto = ClienteCommitsGithubFake()
    fake_sha_remoto.registrar_commit(
        sha=sha_v11,
        pai_sha=sha_alvo,
        arquivos=(ArquivoCommitGithub("migracoes/0011_futura.py", "added"),),
    )
    res_baixado = sync_http.garantir_base_compativel(10, cliente_commits_github=fake_sha_remoto)
    assert res_baixado.compativel is True
    assert res_baixado.origem == "api_commits_fallback"
    assert res_baixado.commit_sha == sha_alvo


def test_garantir_base_compativel_preserva_base_local_ou_sinaliza_incompativel_offline(
    tmp_path: Path,
) -> None:
    """Em falha total (sem tag e API indisponível), preserva base local compatível ou marca base_incompativel."""
    from editor.core.cliente_commits_github_fake import ClienteCommitsGithubFake

    remoto_bare, sha_v10, _ = _criar_remoto_com_schema(tmp_path, criar_tag=False)
    clone_dir = tmp_path / "base_repo"
    sync = GerenciadorSincronizacao(clone_dir, url_upstream=str(remoto_bare))
    sync.clonar(str(remoto_bare), fazer_checkout=False)

    fake_offline = ClienteCommitsGithubFake(erro_simulado="HTTP 403 rate limit")

    # 1. Instalação limpa (sem sha_anterior_compativel) -> base_incompativel
    res_limpo = sync.garantir_base_compativel(
        versao_editor=10,
        sha_anterior_compativel=None,
        cliente_commits_github=fake_offline,
    )
    assert res_limpo.compativel is False
    assert res_limpo.origem == "base_incompativel"

    # 2. Com base local anterior compatível já presente no repo -> restaura e preserva
    res_preservado = sync.garantir_base_compativel(
        versao_editor=10,
        sha_anterior_compativel=sha_v10,
        cliente_commits_github=fake_offline,
    )
    assert res_preservado.compativel is True
    assert res_preservado.origem == "base_local_preservada"
    assert res_preservado.commit_sha == sha_v10
    assert "Capelinha V10" in (clone_dir / "database/capelinha/croqui.yaml").read_text("utf-8")

    # 3. Modo offline explícito (usar_origin=False) valida a branch local main já posicionada em v10
    res_offline = sync.garantir_base_compativel(versao_editor=10, usar_origin=False)
    assert res_offline.compativel is True
    assert res_offline.origem == "main"
    assert res_offline.commit_sha == sha_v10


def test_garantir_base_compativel_rejeita_tag_e_api_com_schema_futuro_e_reporta_sentry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Valida pós-condição versao <= versao_editor em tag schema-v{N} e API de commits antes de posicionar main."""
    from editor.core.cliente_commits_github import ArquivoCommitGithub
    from editor.core.cliente_commits_github_fake import ClienteCommitsGithubFake
    from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
    from editor.core.telemetria_fake import TransporteSentryFake

    monkeypatch.setenv("ARESTA_DESATIVAR_TELEMETRIA", "0")
    remoto_bare, sha_v10, sha_v11 = _criar_remoto_com_schema(tmp_path, criar_tag=False)
    # Cria intencionalmente uma tag schema-v10 apontando para sha_v11 (schema futuro inválido)
    repo_bare = pygit2.Repository(str(remoto_bare))
    autor = pygit2.Signature("Bot", "bot@aresta.local")
    repo_bare.create_tag(
        "schema-v10",
        pygit2.Oid(hex=sha_v11),
        pygit2.enums.ObjectType.COMMIT,
        autor,
        "Tag corrompida apontando para v11",
    )

    # API também retorna um commit cujo pai ainda está em v11 (simulando teto de 10 commits antes de v10)
    fake_api_invalida = ClienteCommitsGithubFake()
    fake_api_invalida.registrar_commit(
        sha="commit_v12_topo",
        pai_sha=sha_v11,
        arquivos=(ArquivoCommitGithub("migracoes/0012_futura.py", "added"),),
    )

    clone_dir = tmp_path / "base_repo_validacao"
    sync = GerenciadorSincronizacao(clone_dir, url_upstream=str(remoto_bare))
    sync.clonar(str(remoto_bare), fazer_checkout=False)

    transporte = TransporteSentryFake()
    assert inicializar_telemetria(
        dsn="https://public@example.com/1",
        ambiente="test",
        transporte=transporte,
    )
    try:
        res = sync.garantir_base_compativel(
            versao_editor=10,
            sha_anterior_compativel=sha_v10,
            cliente_commits_github=fake_api_invalida,
        )
    finally:
        encerrar_telemetria(timeout=0.5)

    assert res.compativel is True
    assert res.origem == "base_local_preservada"
    assert res.commit_sha == sha_v10
    etapas = [ev.get("tags", {}).get("etapa_falha") for ev in transporte.eventos]
    assert "tag_schema_invalida" in etapas
    assert "api_commits_schema_incompativel" in etapas
