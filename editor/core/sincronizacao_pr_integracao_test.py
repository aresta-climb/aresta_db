# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path
from typing import Any

import pygit2
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from editor.controllers.publish_controller import PublishController
from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
from editor.core.historico import GerenciadorHistorico
from editor.core.servico_submissao import (
    ResultadoSincronizacao,
    ServicoSubmissao,
    StatusSincronizacao,
)
from editor.core.storage import GerenciadorCaminhos
from editor.core.worker import TarefaSalvamento, TarefaSincronizacaoPR
from editor.core.workspace import ExperimentalWorkspace
from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake
from editor.views.dialogos_mensagem import BotaoPadrao
from editor.views.dialogos_sistema_fake import usar_dialogos_sistema_fake
from editor.views.publish_dialog import PublishDialog


def _inicializar_repo_com_origem_local(
    caminho_origem: Path, caminho_local: Path
) -> tuple[pygit2.Repository, pygit2.Repository, pygit2.Commit]:
    """Cria um repositório bare local (`origin`) e um clone local sincronizado sem rede."""
    repo_origem = pygit2.init_repository(str(caminho_origem), bare=True)
    repo_local = pygit2.init_repository(str(caminho_local), bare=False)
    repo_local.config["user.name"] = "Integracao Teste"
    repo_local.config["user.email"] = "integracao@aresta.local"

    (caminho_local / "README.md").write_text("# Aresta DB\n", encoding="utf-8")
    repo_local.index.add_all()
    repo_local.index.write()
    tree = repo_local.index.write_tree()

    autor = pygit2.Signature("Integracao Teste", "integracao@aresta.local")
    commit_oid = repo_local.create_commit(
        "refs/heads/main", autor, autor, "Commit inicial", tree, []
    )
    repo_local.set_head("refs/heads/main")
    repo_local.remotes.create("origin", str(caminho_origem))
    repo_local.remotes["origin"].push(["refs/heads/main:refs/heads/main"])
    repo_local.remotes["origin"].fetch()
    commit_base = repo_local.get(commit_oid)
    assert isinstance(commit_base, pygit2.Commit)
    return repo_origem, repo_local, commit_base


def _gravar_commit_na_origem(
    repo_origem: pygit2.Repository,
    tmp_clone: Path,
    nome_branch: str,
    rel_arquivo: str,
    conteudo: bytes,
    mensagem: str,
    nome_autor: str = "Colaborador Remoto",
    email_autor: str = "remoto@aresta.local",
) -> pygit2.Oid:
    """Empurra um commit real na branch do repositório `origin` bare usando um clone auxiliar."""
    if tmp_clone.exists():
        repo_aux = pygit2.Repository(str(tmp_clone))
    else:
        repo_aux = pygit2.clone_repository(str(repo_origem.path), str(tmp_clone))
        repo_aux.config["user.name"] = nome_autor
        repo_aux.config["user.email"] = email_autor

    repo_aux.remotes["origin"].fetch()
    ref_remota = f"refs/remotes/origin/{nome_branch}"
    if ref_remota in repo_aux.references:
        commit_pai = repo_aux.lookup_reference(ref_remota).peel(pygit2.Commit)
    else:
        commit_pai = repo_aux.lookup_reference("refs/remotes/origin/main").peel(pygit2.Commit)

    if nome_branch in repo_aux.branches.local:
        branch_aux = repo_aux.branches.local[nome_branch]
        branch_aux.set_target(commit_pai.id)
    else:
        branch_aux = repo_aux.create_branch(nome_branch, commit_pai)
    repo_aux.checkout(branch_aux, strategy=pygit2.enums.CheckoutStrategy.FORCE)

    alvo = tmp_clone / rel_arquivo
    alvo.parent.mkdir(parents=True, exist_ok=True)
    alvo.write_bytes(conteudo)
    repo_aux.index.add_all()
    repo_aux.index.write()
    tree = repo_aux.index.write_tree()
    autor = pygit2.Signature(nome_autor, email_autor)
    oid = repo_aux.create_commit(
        f"refs/heads/{nome_branch}",
        autor,
        autor,
        mensagem,
        tree,
        [commit_pai.id],
    )
    repo_aux.remotes["origin"].push([f"refs/heads/{nome_branch}:refs/heads/{nome_branch}"])
    return oid


def test_ciclo_completo_salvamento_publicacao_e_sincronizacao(tmp_path: Path, qtbot: Any) -> None:
    """
    Teste de integração fim-a-fim sem mocks cobrindo:
    1. Salvamento resiliente com compilação real reportando erro de validação
    2. Validação de publicação com confirmação do usuário abrindo PublishDialog
    3. Sincronização remota real (`pygit2.Remote.fetch` contra bare repo) e merge limpo
    4. Resolução de conflito atômica com commit de duplo parentesco no Git
    """
    origem_dir = tmp_path / "origin.git"
    repo_dir = tmp_path / "repo_base"
    clone_aux_dir = tmp_path / "clone_remoto"
    repo_origem, repo_local, commit_base = _inicializar_repo_com_origem_local(origem_dir, repo_dir)

    storage = GerenciadorCaminhos(diretorio_base=tmp_path / "appdata")
    storage.obter_caminho_base_repo = lambda: repo_dir  # type: ignore[method-assign]

    dir_experimental = tmp_path / "croqui_exp"
    caminho_db_croqui = dir_experimental / "database"
    caminho_db_croqui.mkdir(parents=True)
    workspace = ExperimentalWorkspace(dir_experimental)

    # -------------------------------------------------------------
    # 1. Salvamento Resiliente: grava YAML mesmo com compilação real falhando
    # -------------------------------------------------------------
    dados_croqui = {
        "id": "falesia_sul",
        "nome": "Falésia Sul",
        "campo_invalido_schema": "quebra_compilacao",
    }
    tarefa_salvar = TarefaSalvamento(
        workspace=workspace,
        storage=storage,
        caminho_db=caminho_db_croqui,
        croqui_data=dados_croqui,
        novo_id="falesia_sul",
        id_atual="falesia_sul",
        undo_index=1,
    )
    resultados_salvar: list[tuple[Any, list[str], int, bool]] = []
    erros_salvar: list[str] = []
    tarefa_salvar.sucesso.connect(
        lambda caminho, msgs, idx, mod: resultados_salvar.append((caminho, msgs, idx, mod))
    )
    tarefa_salvar.erro.connect(erros_salvar.append)

    tarefa_salvar.run()

    yaml_salvo = caminho_db_croqui / "croqui.yaml"
    assert yaml_salvo.is_file()
    assert "Falésia Sul" in yaml_salvo.read_text(encoding="utf-8")
    assert erros_salvar == []
    assert len(resultados_salvar) == 1
    mensagens_compilacao = resultados_salvar[0][1]
    assert any("erro" in m.lower() for m in mensagens_compilacao)

    # -------------------------------------------------------------
    # 2. Publicação com Confirmação para Croqui com Erro (fluxo Qt real)
    # -------------------------------------------------------------
    historico = GerenciadorHistorico()
    servico_submissao = ServicoSubmissao(caminho_repo_base=repo_dir)
    controller_pub = PublishController(
        workspace=workspace,
        auth=GerenciadorSessaoFake(),
        historico=historico,
        storage=storage,
        servico_loja=AdaptadorPlataformaFake(tmp_path / "plataforma"),
        servico_submissao=servico_submissao,
    )
    controller_pub.croqui_data = dados_croqui

    dialogo_pr_aberto = {"visto": False}
    timer = QTimer()
    timer.setInterval(15)

    def _fechar_dialogo_publicacao() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, PublishDialog):
            timer.stop()
            dialogo_pr_aberto["visto"] = True
            modal.reject()

    timer.timeout.connect(_fechar_dialogo_publicacao)
    timer.start()
    try:
        with usar_dialogos_sistema_fake() as provedor:
            provedor.enfileirar_confirmacao(BotaoPadrao.Yes)
            controller_pub.iniciar_publicacao()
            qtbot.waitUntil(lambda: dialogo_pr_aberto["visto"], timeout=5000)

        assert len(provedor.confirmacoes) == 1
        assert "possui erros de compilação" in provedor.confirmacoes[0].mensagem
    finally:
        timer.stop()
        worker_upd = getattr(controller_pub, "_worker_verificacao_atualizacao", None)
        if worker_upd is not None:
            worker_upd.wait(2000)

    # -------------------------------------------------------------
    # 3. Sincronização Remota Bidirecional Real (fetch + merge limpo)
    # -------------------------------------------------------------
    nome_branch = "edicao-falesia_sul-integracao"
    branch_local = repo_local.create_branch(nome_branch, commit_base)
    repo_local.checkout(branch_local)
    repo_local.remotes["origin"].push([f"refs/heads/{nome_branch}:refs/heads/{nome_branch}"])

    # Colaborador remoto adiciona foto.png na origem real
    commit_remoto_oid = _gravar_commit_na_origem(
        repo_origem,
        clone_aux_dir,
        nome_branch,
        "database/falesia_sul/foto.png",
        b"BYTES_FOTO_REMOTA",
        "Adiciona foto remota",
    )

    tarefa_sinc = TarefaSincronizacaoPR(
        servico_submissao=servico_submissao,
        id_croqui="falesia_sul",
        nome_branch=nome_branch,
        caminho_database_croqui=caminho_db_croqui,
    )
    resultados_sinc: list[ResultadoSincronizacao] = []
    tarefa_sinc.sucesso.connect(resultados_sinc.append)

    tarefa_sinc.run()

    assert len(resultados_sinc) == 1
    assert resultados_sinc[0].status == StatusSincronizacao.MESCLADO
    assert (caminho_db_croqui / "foto.png").is_file()
    assert (caminho_db_croqui / "foto.png").read_bytes() == b"BYTES_FOTO_REMOTA"

    # -------------------------------------------------------------
    # 4. Resolução de Conflito Preservando Histórico Git (Duplo Parentesco)
    # -------------------------------------------------------------
    dir_repo_croqui = repo_dir / "database" / "falesia_sul"
    dir_repo_croqui.mkdir(parents=True, exist_ok=True)
    (dir_repo_croqui / "croqui.yaml").write_text("nome: Falésia Local\n", encoding="utf-8")
    repo_local.index.add_all()
    repo_local.index.write()
    t_loc = repo_local.index.write_tree()
    autor_local = pygit2.Signature("Autor Local", "local@aresta.local")
    c_loc_oid = repo_local.create_commit(
        f"refs/heads/{nome_branch}",
        autor_local,
        autor_local,
        "Edicao local conflitante",
        t_loc,
        [commit_remoto_oid],
    )

    c_rem_conflito_oid = _gravar_commit_na_origem(
        repo_origem,
        clone_aux_dir,
        nome_branch,
        "database/falesia_sul/croqui.yaml",
        "nome: Falésia Remota\n".encode(),
        "Edicao remota conflitante",
    )

    repo_local.checkout(branch_local, strategy=pygit2.enums.CheckoutStrategy.FORCE)
    (caminho_db_croqui / "croqui.yaml").write_text("nome: Falésia Local\n", encoding="utf-8")

    # Sincronização real contra bare repo acusa CONFLITO sem sobrescrever arquivos locais
    res_conflito = servico_submissao.sincronizar_pr_remota(
        id_croqui="falesia_sul",
        nome_branch=nome_branch,
        caminho_database_croqui=caminho_db_croqui,
    )

    assert res_conflito.status == StatusSincronizacao.CONFLITO
    assert (caminho_db_croqui / "croqui.yaml").read_text(
        encoding="utf-8"
    ) == "nome: Falésia Local\n"

    # Resolve conflito a favor da versão local mantendo o histórico de ambos (duplo parentesco)
    res_resolucao = servico_submissao.resolver_conflito_pr(
        id_croqui="falesia_sul",
        nome_branch=nome_branch,
        caminho_database_croqui=caminho_db_croqui,
        manter_local=True,
    )

    assert res_resolucao.status == StatusSincronizacao.MESCLADO
    commit_merge_final = repo_local.lookup_reference(f"refs/heads/{nome_branch}").peel(
        pygit2.Commit
    )
    assert len(commit_merge_final.parent_ids) == 2
    assert commit_merge_final.parent_ids[0] == c_loc_oid
    assert commit_merge_final.parent_ids[1] == c_rem_conflito_oid
    assert (caminho_db_croqui / "croqui.yaml").read_text(
        encoding="utf-8"
    ) == "nome: Falésia Local\n"
