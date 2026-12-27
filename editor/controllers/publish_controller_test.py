# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import json
import socket
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pygit2
import pytest
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QUndoCommand
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QTextBrowser, QWidget

from editor.controllers.publish_controller import (
    DialogoSucessoPR,
    PublishController,
    TarefaVerificacaoAtualizacao,
    _verificar_pr_aberta_no_github,
    extrair_numero_pr,
)
from editor.core.flags_experimentais import FlagsExperimentais
from editor.core.gerenciador_sessao import SessaoUsuario
from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
from editor.core.historico import GerenciadorHistorico
from editor.core.serializacao_util import (
    carregar_yaml,
    escrever_texto_se_modificado,
    serializar_yaml,
)
from editor.core.servico_submissao import (
    ErroSubmissao,
    ResultadoSubmissao,
    StatusSincronizacao,
)
from editor.core.servico_submissao_fake import ServicoSubmissaoFake
from editor.core.storage import GerenciadorCaminhos
from editor.core.worker import ResultadoPreVerificacaoBackground
from editor.ia.catalogo_acp import ComandoAgenteResolvido, GestorCatalogoAcp
from editor.ia.gerenciador_agente_ia import GerenciadorAgenteIa
from editor.ia.preferencias_ia import RepositorioPreferenciasIa
from editor.ia.registro_acp_fake import AmbienteSistemaAcpFake, RegistroAcpFake
from editor.ia.servidor_acp_fake import AcaoPromptFake, ServidorAcpFake
from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao
from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake
from editor.views.dialogos.dialogo_conflito_sincronizacao import DialogoConflitoSincronizacao
from editor.views.dialogos_mensagem import BotaoPadrao
from editor.views.dialogos_sistema_fake import usar_dialogos_sistema_fake
from editor.views.publish_dialog import PublishDialog


class _WorkspaceExperimentalComMensagens:
    """Workspace experimental real em disco temporário com controle determinístico da compilação."""

    def __init__(
        self,
        caminho_raiz: Path,
        id_croqui: str = "br_mg_teste_pr",
        mensagens_compilacao: list[str] | None = None,
        erro_compilacao: Exception | None = None,
        pode_publicar: bool = True,
        retorno_duplo: bool = False,
    ) -> None:
        self.caminho_raiz: Path | None = caminho_raiz
        self._id_croqui = id_croqui
        self._mensagens = list(mensagens_compilacao or [])
        self._erro_compilacao = erro_compilacao
        self._pode_publicar = pode_publicar
        self._retorno_duplo = retorno_duplo
        self.compilacoes = 0
        (caminho_raiz / "database").mkdir(parents=True, exist_ok=True)

    def obter_caminho_database(self) -> Path:
        assert self.caminho_raiz is not None
        return self.caminho_raiz / "database"

    def can_publish_pr(self) -> bool:
        return self._pode_publicar

    def obter_id_croqui_atual(self) -> str:
        return self._id_croqui

    def obter_commit_base_sha(self) -> str:
        if self.caminho_raiz is None:
            return ""
        yaml_meta = self.caminho_raiz / "croqui_experimental.yaml"
        if yaml_meta.is_file():
            dados = carregar_yaml(yaml_meta.read_text(encoding="utf-8"))
            if isinstance(dados, dict):
                return str(dados.get("commit_base_sha") or "").strip()
        return ""

    def processar_renomeacao_e_compilacao(
        self, novo_id: str, id_atual: str, _storage: Any
    ) -> tuple[Any, ...]:
        _ = (novo_id, id_atual)
        self.compilacoes += 1
        if self._erro_compilacao is not None:
            raise self._erro_compilacao
        if self._retorno_duplo:
            return self.caminho_raiz, list(self._mensagens)
        return self.caminho_raiz, list(self._mensagens), False


class _WorkspaceMinimoSemHooks:
    """Workspace mínimo sem caminho_raiz, commit_base_sha ou compilação para testar guardas."""

    def __init__(self, caminho_database: Path | None = None) -> None:
        self._caminho_database = caminho_database

    def obter_caminho_database(self) -> Path | None:
        return self._caminho_database


class _WorkspaceSemDatabase:
    """Workspace sem atributo obter_caminho_database nem caminho_raiz."""


class _JanelaParentFake(QWidget):
    """Janela Qt real mínima para verificar notificação, pausa de disco, salvamento e recarga."""

    def __init__(
        self,
        croqui_data: dict[str, Any] | None = None,
        ao_salvar: Callable[[Callable[[], None] | None], None] | None = None,
    ) -> None:
        super().__init__()
        self.croqui_data = (
            {"id": "br_mg_teste_pr", "nome": "Pico Teste PR"}
            if croqui_data is None
            else croqui_data
        )
        self._ao_salvar = ao_salvar
        self.notificacoes: list[str] = []
        self.sincronizacoes_atualizadas = 0
        self.pausas_disco = 0
        self.retomadas_disco = 0
        self.recarregamentos_disparados = 0
        self.salvamentos_chamados = 0
        self.eventos_disco: list[str] = []

    def salvar_croqui(self, callback_sucesso: Callable[[], None] | None = None) -> None:
        self.salvamentos_chamados += 1
        if self._ao_salvar is not None:
            self._ao_salvar(callback_sucesso)
        elif callback_sucesso is not None:
            callback_sucesso()

    def exibir_notificacao(self, mensagem: str) -> None:
        self.notificacoes.append(mensagem)

    def atualizar_estado_sincronizacao(self) -> None:
        self.sincronizacoes_atualizadas += 1

    def pausar_operacoes_disco(self) -> None:
        self.pausas_disco += 1
        self.eventos_disco.append("pausar")

    def retomar_operacoes_disco(self) -> None:
        self.retomadas_disco += 1
        self.eventos_disco.append("retomar")

    def _recarregar_apos_sincronizacao_externa(self) -> None:
        self.recarregamentos_disparados += 1
        self.eventos_disco.append("recarregar")


class _ServicoSubmissaoAtualizacaoSemUrl(ServicoSubmissaoFake):
    """Subclasse determinística que retorna pr_url=None em atualizações e suporta erro pós-sync."""

    def __init__(
        self,
        caminho_repo_base: Path,
        *,
        erro_na_submissao: str | None = None,
        forcar_url_none_em_atualizacao: bool = True,
    ) -> None:
        super().__init__(caminho_repo_base=caminho_repo_base)
        self._erro_na_submissao = erro_na_submissao
        self._forcar_url_none_em_atualizacao = forcar_url_none_em_atualizacao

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
        if self._erro_na_submissao is not None:
            msg = self._erro_na_submissao
            self._erro_na_submissao = None
            raise ErroSubmissao(msg)
        res = super().submeter_sugestao(
            caminho_database_croqui=caminho_database_croqui,
            id_croqui=id_croqui,
            titulo=titulo,
            descricao=descricao,
            sessao=sessao,
            branch_existente=branch_existente,
            callback_progresso=callback_progresso,
            commit_base_sha=commit_base_sha,
        )
        if (
            self._forcar_url_none_em_atualizacao
            and branch_existente is not None
            and not res.sem_alteracoes
        ):
            return ResultadoSubmissao(
                sucesso=res.sucesso,
                pr_number=None,
                pr_url=None,
                nome_branch=res.nome_branch,
                mensagem="Atualizado",
                houve_auto_merge=res.houve_auto_merge,
                commit_base_sha_atualizado=res.commit_base_sha_atualizado,
            )
        return res


def _criar_sessao_valida() -> SessaoUsuario:
    return SessaoUsuario(
        email="escalador@arestaclimb.com",
        nome_completo="Escalador Teste",
        jwt_supabase="jwt_valido_123",
        token_atualizacao="refresh_123",
        token_github="ghp_123",
    )


def _gravar_meta_experimental(caminho_raiz: Path, meta: dict[str, Any]) -> None:
    escrever_texto_se_modificado(
        caminho_raiz / "croqui_experimental.yaml",
        serializar_yaml(meta, incluir_cabecalho_spdx=False),
    )


def _ler_meta_experimental_disco(caminho_raiz: Path) -> dict[str, Any]:
    yaml_meta = caminho_raiz / "croqui_experimental.yaml"
    if not yaml_meta.is_file():
        return {}
    dados = carregar_yaml(yaml_meta.read_text(encoding="utf-8"))
    return dados if isinstance(dados, dict) else {}


def _aguardar_controller_ocioso(qtbot: Any, ctrl: PublishController) -> None:
    def _ocioso() -> bool:
        return (
            ctrl._worker_verificacao_atualizacao is None
            and ctrl._worker_pre_verificacao is None
            and ctrl._worker_conflito is None
            and ctrl._worker_pr is None
            and not ctrl._workers_finalizando
        )

    qtbot.waitUntil(_ocioso, timeout=5000)


def test_dialogo_sucesso_pr_abrir_link(qtbot: Any) -> None:
    """Testa abertura de link externo no DialogoSucessoPR via provedor fake."""
    dialogo = DialogoSucessoPR(pr_url="https://github.com/fake/pr/1")
    qtbot.addWidget(dialogo)
    with usar_dialogos_sistema_fake() as provedor:
        dialogo.abrir_link()
        assert provedor.urls_abertas == ["https://github.com/fake/pr/1"]


def test_publish_dialog_com_resumo_arquivos(qtbot: Any) -> None:
    """Testa instanciação do PublishDialog com lista de arquivos e link DCO."""
    dialogo = PublishDialog(
        titulo_padrao="Meu Croqui",
        resumo_arquivos=["croqui.yaml", "foto.jpg"],
    )
    qtbot.addWidget(dialogo)
    assert dialogo.windowTitle() == "Enviar Proposta de Mudança"
    assert dialogo.edit_titulo.text() == "Croqui: Meu Croqui"
    dados = dialogo.obter_dados()
    assert dados["titulo"] == "Croqui: Meu Croqui"

    labels = [c for c in dialogo.findChildren(QLabel) if "CONTRIBUINDO.md" in c.text()]
    assert len(labels) > 0
    assert "https://github.com/aresta-climb/aresta_db/blob/main/CONTRIBUINDO.md" in labels[0].text()


def test_extrair_numero_pr_casos_validos_e_invalidos() -> None:
    """Valida extração do número de PR a partir de URLs válidas, vazias ou sem segmento /pull/."""
    assert extrair_numero_pr("https://github.com/aresta-climb/aresta_db/pull/123") == 123
    assert extrair_numero_pr("http://127.0.0.1/pull/7/") == 7
    assert extrair_numero_pr("") is None
    assert extrair_numero_pr(None) is None
    assert extrair_numero_pr("https://github.com/aresta-climb/aresta_db/issues/9") is None


def test_verificar_pr_aberta_no_github_status_200_404_500_rede_e_url_sem_pull() -> None:
    """Valida consulta HTTP real em servidor loopback para 200 open/closed, 404, 500 e erro de rede."""
    assert (
        _verificar_pr_aberta_no_github("https://github.com/aresta-climb/aresta_db/issues/1") is True
    )

    class _HandlerPrStatus(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path.endswith("/pulls/42"):
                corpo = json.dumps({"state": "open"}).encode("utf-8")
                self.send_response(200)
            elif self.path.endswith("/pulls/43"):
                corpo = json.dumps({"state": "closed"}).encode("utf-8")
                self.send_response(200)
            elif self.path.endswith("/pulls/999"):
                corpo = json.dumps({"message": "Not Found"}).encode("utf-8")
                self.send_response(404)
            else:
                corpo = json.dumps({"message": "Server Error"}).encode("utf-8")
                self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def log_message(self, format: str, *args: object) -> None:
            _ = (format, args)

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), _HandlerPrStatus)
    porta = servidor.server_address[1]
    thread = threading.Thread(target=servidor.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{porta}"
        assert (
            _verificar_pr_aberta_no_github(
                "https://github.com/aresta-climb/aresta_db/pull/42", url_api_github=base
            )
            is True
        )
        assert (
            _verificar_pr_aberta_no_github(
                "https://github.com/aresta-climb/aresta_db/pull/43", url_api_github=base
            )
            is False
        )
        assert (
            _verificar_pr_aberta_no_github(
                "https://github.com/aresta-climb/aresta_db/pull/999", url_api_github=base
            )
            is False
        )
        assert (
            _verificar_pr_aberta_no_github(
                "https://github.com/aresta-climb/aresta_db/pull/500", url_api_github=base
            )
            is True
        )
    finally:
        servidor.shutdown()
        servidor.server_close()
        thread.join(timeout=2.0)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        porta_fechada = sock.getsockname()[1]

    assert (
        _verificar_pr_aberta_no_github(
            "https://github.com/aresta-climb/aresta_db/pull/1",
            url_api_github=f"http://127.0.0.1:{porta_fechada}",
            timeout=1.0,
        )
        is True
    )


def test_init_com_auth_none_instancia_gerenciador_sessao_e_ignora_publicacao_sem_auth(
    tmp_path: Path,
) -> None:
    """PublishController(auth=None) cria GerenciadorSessao padrão; auth/workspace None abortam."""
    ws = _WorkspaceExperimentalComMensagens(tmp_path / "exp_init")
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)
    ctrl = PublishController(
        workspace=ws,
        auth=None,
        historico=GerenciadorHistorico(),
        servico_loja=loja,
    )
    assert ctrl.auth is not None

    ctrl.auth = None
    ctrl.iniciar_publicacao()
    assert ctrl._worker_verificacao_atualizacao is None

    ctrl.auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())
    ctrl.workspace = None
    ctrl.iniciar_publicacao()
    assert ctrl._worker_verificacao_atualizacao is None


def test_iniciar_publicacao_guarda_atualizacao_store_aceita_recusa_bypass_e_erro(
    qtbot: Any, tmp_path: Path
) -> None:
    """Valida bloqueio por atualização na Store (aceita/recusa) e bypass em NAO_APLICAVEL/ERRO_CHECAGEM."""
    ws = _WorkspaceExperimentalComMensagens(tmp_path / "exp_store")
    parent = _JanelaParentFake()
    qtbot.addWidget(parent)
    auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())
    historico = GerenciadorHistorico()
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)
    ctrl = PublishController(
        workspace=ws,
        auth=auth,
        historico=historico,
        parent=parent,
        servico_loja=loja,
    )

    res_update = ResultadoAtualizacao(
        status=StatusAtualizacao.ATUALIZACAO_DISPONIVEL, versao_disponivel="2.0.0.0"
    )
    loja.configurar_resultado_atualizacao(res_update)

    # 1. Usuário confirma atualização -> solicita instalação e não segue
    with usar_dialogos_sistema_fake() as provedor:
        provedor.enfileirar_aviso(BotaoPadrao.Ok)
        ctrl.iniciar_publicacao()
        _aguardar_controller_ocioso(qtbot, ctrl)
        assert len(provedor.avisos) == 1
        assert "2.0.0.0" in provedor.avisos[0].mensagem
        assert loja.instalacoes_solicitadas == [res_update]

    # 2. Usuário cancela atualização -> não solicita instalação
    loja.instalacoes_solicitadas.clear()
    with usar_dialogos_sistema_fake() as provedor:
        provedor.enfileirar_aviso(BotaoPadrao.Cancel)
        ctrl.iniciar_publicacao()
        _aguardar_controller_ocioso(qtbot, ctrl)
        assert len(provedor.avisos) == 1
        assert loja.instalacoes_solicitadas == []

    # 3. NAO_APLICAVEL e ERRO_CHECAGEM liberam abertura do PublishDialog
    for status in (StatusAtualizacao.NAO_APLICAVEL, StatusAtualizacao.ERRO_CHECAGEM):
        loja.configurar_resultado_atualizacao(
            ResultadoAtualizacao(status=status, mensagem="Bypass")
        )
        dialogos_abertos: list[bool] = []

        def _rejeitar_publish() -> None:
            w = QApplication.activeModalWidget()
            if isinstance(w, PublishDialog):
                dialogos_abertos.append(True)
                w.reject()

        timer = QTimer(parent)
        timer.timeout.connect(_rejeitar_publish)
        timer.start(15)
        try:
            ctrl.iniciar_publicacao()
            qtbot.waitUntil(lambda: len(dialogos_abertos) == 1, timeout=5000)
            _aguardar_controller_ocioso(qtbot, ctrl)
        finally:
            timer.stop()
        assert dialogos_abertos == [True]


def test_iniciar_publicacao_historico_sujo_cancelar_e_confirmar_salvamento(
    qtbot: Any, tmp_path: Path
) -> None:
    """Com histórico sujo, pergunta se quer salvar; cancelar aborta e salvar prossegue ao diálogo."""
    ws = _WorkspaceExperimentalComMensagens(tmp_path / "exp_hist")
    historico = GerenciadorHistorico()
    historico.executar(QUndoCommand("Alteração pendente"))

    def _salvar_e_limpar(cb: Callable[[], None] | None) -> None:
        historico.obter_pilha().setClean()
        if cb is not None:
            cb()

    parent = _JanelaParentFake(ao_salvar=_salvar_e_limpar)
    qtbot.addWidget(parent)
    ctrl = PublishController(
        workspace=ws,
        auth=GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida()),
        historico=historico,
        parent=parent,
        servico_loja=AdaptadorPlataformaFake(diretorio_dados=tmp_path),
    )

    # 1. Cancelar salvamento -> não chama salvar_croqui
    with usar_dialogos_sistema_fake() as provedor:
        provedor.enfileirar_confirmacao(BotaoPadrao.Cancel)
        ctrl.iniciar_publicacao()
        _aguardar_controller_ocioso(qtbot, ctrl)
        assert len(provedor.confirmacoes) == 1
        assert parent.salvamentos_chamados == 0

    # 2. Confirmar salvamento -> chama salvar_croqui e abre PublishDialog
    dialogo_visto: list[bool] = []

    def _fechar_publish() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, PublishDialog):
            dialogo_visto.append(True)
            w.reject()

    timer = QTimer(parent)
    timer.timeout.connect(_fechar_publish)
    timer.start(15)
    try:
        with usar_dialogos_sistema_fake() as provedor:
            provedor.enfileirar_confirmacao(BotaoPadrao.Save)
            ctrl.iniciar_publicacao()
            qtbot.waitUntil(lambda: len(dialogo_visto) == 1, timeout=5000)
            _aguardar_controller_ocioso(qtbot, ctrl)
    finally:
        timer.stop()

    assert parent.salvamentos_chamados == 1
    assert dialogo_visto == [True]


def test_iniciar_publicacao_validacao_compilacao_tuplas_ferros_erros_e_excecao(
    qtbot: Any, tmp_path: Path
) -> None:
    """Valida compilação limpa (3-tupla, 2-tupla, 'ferros', sem método), erros e exceções."""
    parent = _JanelaParentFake({"id": "br_mg_ferros_ferros", "nome": "Ferros"})
    qtbot.addWidget(parent)
    auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)

    def _executar_esperando_dialogo(ws: Any, confirmacao: Any | None = None) -> tuple[bool, Any]:
        ctrl = PublishController(
            workspace=ws,
            auth=auth,
            historico=GerenciadorHistorico(),
            parent=parent,
            servico_loja=loja,
        )
        visto = {"aberto": False}

        def _rejeitar() -> None:
            w = QApplication.activeModalWidget()
            if isinstance(w, PublishDialog):
                visto["aberto"] = True
                w.reject()

        timer = QTimer(parent)
        timer.timeout.connect(_rejeitar)
        timer.start(15)
        try:
            with usar_dialogos_sistema_fake() as provedor:
                if confirmacao is not None:
                    provedor.enfileirar_confirmacao(confirmacao)
                ctrl.iniciar_publicacao()
                if confirmacao is None or confirmacao == BotaoPadrao.Yes:
                    qtbot.waitUntil(lambda: visto["aberto"], timeout=5000)
                _aguardar_controller_ocioso(qtbot, ctrl)
                return visto["aberto"], provedor
        finally:
            timer.stop()

    # 1. Workspace sem processar_renomeacao_e_compilacao -> prossegue sem erro
    aberto_min, prov_min = _executar_esperando_dialogo(_WorkspaceMinimoSemHooks(tmp_path))
    assert aberto_min is True
    assert prov_min.confirmacoes == []

    # 2. Retorno triplo limpo e retorno duplo limpo -> prosseguem sem confirmação
    aberto_3, prov_3 = _executar_esperando_dialogo(
        _WorkspaceExperimentalComMensagens(tmp_path / "exp_3")
    )
    assert aberto_3 is True and prov_3.confirmacoes == []

    aberto_2, prov_2 = _executar_esperando_dialogo(
        _WorkspaceExperimentalComMensagens(tmp_path / "exp_2", retorno_duplo=True)
    )
    assert aberto_2 is True and prov_2.confirmacoes == []

    # 3. Mensagem com 'ferros' não é classificada como erro
    aberto_ferros, prov_ferros = _executar_esperando_dialogo(
        _WorkspaceExperimentalComMensagens(
            tmp_path / "exp_ferros",
            mensagens_compilacao=[
                "[br_mg_ferros_ferros] (1/1)",
                "  Gerando thumbnail: imagens/capa_p0_i0.webp",
            ],
        )
    )
    assert aberto_ferros is True and prov_ferros.confirmacoes == []

    # 4. Erro de compilação + recusa bloqueia; confirmação prossegue
    ws_erro = _WorkspaceExperimentalComMensagens(
        tmp_path / "exp_erro",
        mensagens_compilacao=["[ERRO] Campo obrigatório ausente no croqui.yaml"],
    )
    aberto_nao, prov_nao = _executar_esperando_dialogo(ws_erro, BotaoPadrao.No)
    assert aberto_nao is False
    assert len(prov_nao.confirmacoes) == 1
    assert "possui erros de compilação" in prov_nao.confirmacoes[0].mensagem

    aberto_sim, prov_sim = _executar_esperando_dialogo(ws_erro, BotaoPadrao.Yes)
    assert aberto_sim is True
    assert len(prov_sim.confirmacoes) == 1

    # 5. Exceção na compilação + recusa bloqueia; confirmação prossegue
    ws_exc = _WorkspaceExperimentalComMensagens(
        tmp_path / "exp_exc",
        erro_compilacao=RuntimeError("Falha grave de parser"),
    )
    aberto_exc_nao, prov_exc_nao = _executar_esperando_dialogo(ws_exc, BotaoPadrao.No)
    assert aberto_exc_nao is False
    assert "Ocorreu um erro ao validar a compilação" in prov_exc_nao.confirmacoes[0].mensagem

    aberto_exc_sim, _ = _executar_esperando_dialogo(ws_exc, BotaoPadrao.Yes)
    assert aberto_exc_sim is True


def test_iniciar_publicacao_nova_pr_cria_meta_dialogo_sucesso_e_variantes_auth_workspace(
    qtbot: Any, tmp_path: Path
) -> None:
    """Valida criação de PR pela GUI, gravação de croqui_experimental.yaml, variantes de workspace e auth."""
    pasta_exp = tmp_path / "exp_nova_gui"
    pasta_repo = tmp_path / "repo_nova_gui"
    pasta_repo.mkdir()
    ws = _WorkspaceExperimentalComMensagens(pasta_exp, id_croqui="novo_croqui")
    (ws.obter_caminho_database() / "croqui.yaml").write_text(
        "id: novo_croqui\nnome: Novo\n", encoding="utf-8"
    )
    parent = _JanelaParentFake({"id": "novo_croqui", "nome": "Novo Croqui"})
    qtbot.addWidget(parent)
    servico = ServicoSubmissaoFake(caminho_repo_base=pasta_repo)
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)

    ctrl = PublishController(
        workspace=ws,
        auth=GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida()),
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
        servico_submissao=servico,
    )

    dialogos_sucesso: list[tuple[str, str, str]] = []
    titulos_publish: list[str] = []

    def _responder() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, PublishDialog):
            titulos_publish.append(w.edit_titulo.text())
            w.edit_titulo.setText("Test")
            w.edit_descricao.setPlainText("Desc")
            w.accept()
        elif isinstance(w, DialogoSucessoPR):
            dialogos_sucesso.append((w.pr_url, w.windowTitle(), w.label_mensagem.text()))
            w.accept()

    timer = QTimer(parent)
    timer.timeout.connect(_responder)
    timer.start(15)
    try:
        ctrl.iniciar_publicacao()
        qtbot.waitUntil(lambda: len(dialogos_sucesso) == 1, timeout=5000)
        _aguardar_controller_ocioso(qtbot, ctrl)
    finally:
        timer.stop()

    assert titulos_publish == ["Croqui: Novo Croqui"]
    assert dialogos_sucesso == [
        (
            "http://127.0.0.1/pull/1",
            "Sucesso",
            "Proposta de mudança publicada com sucesso!",
        )
    ]
    assert ctrl.progresso_pr is None
    meta = _ler_meta_experimental_disco(pasta_exp)
    assert meta["pull_request_url"] == "http://127.0.0.1/pull/1"
    assert meta["pull_request_branch"].startswith("edicao-novo_croqui-")
    assert meta["pull_request_fork_owner"] == "aresta-climb"

    # 2. croqui_data=None usa nome da pasta caminho_raiz como título sugerido e id_croqui
    pasta_pasta = tmp_path / "meu_croqui_pasta"
    ws_pasta = _WorkspaceExperimentalComMensagens(pasta_pasta, id_croqui="meu_croqui_pasta")
    ids_capturados_sem_data: list[str] = []

    class _WorkerCapturaSemData(QObject):
        status = Signal(str)
        progresso = Signal(int)
        sucesso = Signal(str, str, str)
        aviso = Signal(str)
        erro = Signal(str)
        finished = Signal()

        def __init__(self, **kwargs: Any) -> None:
            super().__init__()
            ids_capturados_sem_data.append(str(kwargs.get("id_croqui")))

        def start(self) -> None:
            self.sucesso.emit("http://127.0.0.1/pull/8", "branch-pasta", "aresta-climb")
            self.finished.emit()

    ctrl_sem_data = PublishController(
        workspace=ws_pasta,
        auth=GerenciadorSessaoFake(sessao_inicial=None),
        historico=GerenciadorHistorico(),
        parent=None,
        servico_loja=loja,
        fabrica_tarefa_publicacao=_WorkerCapturaSemData,
    )
    ctrl_sem_data.croqui_data = None
    titulos_pasta: list[str] = []
    fechou_pasta = {"ok": False}

    def _ler_e_aceitar() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, PublishDialog):
            titulos_pasta.append(w.edit_titulo.text())
            w.accept()
        elif isinstance(w, DialogoSucessoPR):
            fechou_pasta["ok"] = True
            w.accept()

    timer_p = QTimer(parent)
    timer_p.timeout.connect(_ler_e_aceitar)
    timer_p.start(15)
    try:
        ctrl_sem_data.iniciar_publicacao()
        qtbot.waitUntil(lambda: fechou_pasta["ok"], timeout=5000)
        _aguardar_controller_ocioso(qtbot, ctrl_sem_data)
    finally:
        timer_p.stop()
    assert titulos_pasta == ["Croqui: meu_croqui_pasta"]
    assert ids_capturados_sem_data == ["meu_croqui_pasta"]

    # 3. Workspace sem caminho_raiz nem obter_commit_base_sha + auth legado (apenas recuperar_token) e auth vazio
    class _AuthApenasToken:
        def recuperar_token(self) -> str:
            return "token_legado"

    class _AuthVazio:
        pass

    for auth_variante in (_AuthApenasToken(), _AuthVazio()):
        tokens_capturados: list[tuple[Any, Any, str]] = []

        class _WorkerCaptura(QObject):
            status = Signal(str)
            progresso = Signal(int)
            sucesso = Signal(str, str, str)
            aviso = Signal(str)
            erro = Signal(str)
            finished = Signal()

            def __init__(self, **kwargs: Any) -> None:
                super().__init__()
                tokens_capturados.append(
                    (kwargs.get("token"), kwargs.get("sessao"), str(kwargs.get("id_croqui")))
                )

            def start(self) -> None:
                self.sucesso.emit("http://127.0.0.1/pull/9", "branch-min", "aresta-climb")
                self.finished.emit()

        ctrl_var = PublishController(
            workspace=_WorkspaceMinimoSemHooks(tmp_path),
            auth=auth_variante,
            historico=GerenciadorHistorico(),
            parent=None,
            servico_loja=loja,
            fabrica_tarefa_publicacao=_WorkerCaptura,
        )
        ctrl_var.croqui_data = {}
        ok_var = {"fechou": False}

        def _aceitar_tudo() -> None:
            w = QApplication.activeModalWidget()
            if isinstance(w, PublishDialog):
                w.edit_titulo.setText("T")
                w.accept()
            elif isinstance(w, DialogoSucessoPR):
                ok_var["fechou"] = True
                w.accept()

        timer_v = QTimer(parent)
        timer_v.timeout.connect(_aceitar_tudo)
        timer_v.start(15)
        try:
            ctrl_var.iniciar_publicacao()
            qtbot.waitUntil(lambda: ok_var["fechou"], timeout=5000)
            _aguardar_controller_ocioso(qtbot, ctrl_var)
        finally:
            timer_v.stop()

        if isinstance(auth_variante, _AuthApenasToken):
            assert tokens_capturados == [("token_legado", None, "")]
        else:
            assert tokens_capturados == [(None, None, "")]


def test_resumo_arquivos_injetado_storage_e_casos_vazios(qtbot: Any, tmp_path: Path) -> None:
    """Valida cálculo de resumo de arquivos via serviço injetado, storage fallback e casos vazios."""
    storage = GerenciadorCaminhos(diretorio_base=tmp_path / "app_resumo")
    storage.inicializar_diretorios()
    repo_base = storage.obter_caminho_base_repo()
    (repo_base / "database" / "meu_croqui").mkdir(parents=True)
    (repo_base / "database" / "meu_croqui" / "croqui.yaml").write_text(
        "id: meu_croqui\nnome: Antigo\n", encoding="utf-8"
    )

    pasta_exp = tmp_path / "exp_resumo"
    ws = _WorkspaceExperimentalComMensagens(pasta_exp, id_croqui="meu_croqui")
    (ws.obter_caminho_database() / "croqui.yaml").write_text(
        "id: meu_croqui\nnome: Novo\n", encoding="utf-8"
    )
    (ws.obter_caminho_database() / "foto.jpg").write_bytes(b"JPG")

    auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)

    # 1. Com serviço injetado
    ctrl_srv = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        storage=storage,
        servico_loja=loja,
        servico_submissao=ServicoSubmissaoFake(caminho_repo_base=repo_base),
    )
    ctrl_srv.croqui_data = {"id": "meu_croqui"}
    prep_srv = ctrl_srv.preparar_publicacao_programatica()
    assert sorted(prep_srv.arquivos_modificados) == ["croqui.yaml", "foto.jpg"]

    # 2. Sem serviço injetado -> instancia ServicoSubmissao real usando storage
    ctrl_st = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        storage=storage,
        servico_loja=loja,
        servico_submissao=None,
    )
    ctrl_st.croqui_data = {"id": "meu_croqui"}
    prep_st = ctrl_st.preparar_publicacao_programatica()
    assert sorted(prep_st.arquivos_modificados) == ["croqui.yaml", "foto.jpg"]

    # 3. Sem serviço e storage sem obter_caminho_base_repo -> retorna []
    ctrl_sem_st = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        storage=object(),
        servico_loja=loja,
        servico_submissao=None,
    )
    ctrl_sem_st.croqui_data = {"id": "meu_croqui"}
    assert ctrl_sem_st.preparar_publicacao_programatica().arquivos_modificados == []

    # 4. Casos vazios via GUI (sem obter_caminho_database, pasta inexistente, sem id_croqui)
    parent = _JanelaParentFake({})
    qtbot.addWidget(parent)
    casos_ws: list[tuple[Any, dict[str, Any] | None]] = [
        (_WorkspaceSemDatabase(), {"id": "x"}),
        (_WorkspaceMinimoSemHooks(tmp_path / "nao_existe"), {"id": "x"}),
        (_WorkspaceMinimoSemHooks(ws.obter_caminho_database()), {}),
    ]
    for ws_caso, dados_caso in casos_ws:
        ctrl_caso = PublishController(
            workspace=ws_caso,
            auth=auth,
            historico=GerenciadorHistorico(),
            parent=parent,
            servico_loja=loja,
        )
        ctrl_caso.croqui_data = dados_caso
        resumos_vistos: list[int] = []

        def _inspecionar() -> None:
            w = QApplication.activeModalWidget()
            if isinstance(w, PublishDialog):
                try:
                    resumos_vistos.append(len(w.findChildren(QTextBrowser)))
                finally:
                    w.reject()

        timer = QTimer(parent)
        timer.timeout.connect(_inspecionar)
        timer.start(15)
        try:
            ctrl_caso.iniciar_publicacao()
            qtbot.waitUntil(lambda: len(resumos_vistos) == 1, timeout=5000)
            _aguardar_controller_ocioso(qtbot, ctrl_caso)
        finally:
            timer.stop()
        assert resumos_vistos == [0]


def test_iniciar_publicacao_pr_aberta_pula_dialogo_atualiza_meta_e_cobre_url_atualizado(
    qtbot: Any, tmp_path: Path
) -> None:
    """Se PR já existe e está aberta, pula PublishDialog, atualiza e preserva URL ao receber 'atualizado'."""
    raiz = tmp_path / "exp_pr_aberta"
    repo_base = tmp_path / "repo_pr_aberta"
    repo_base.mkdir()
    ws = _WorkspaceExperimentalComMensagens(raiz, id_croqui="meu_croqui")
    (ws.obter_caminho_database() / "croqui.yaml").write_text("id: meu_croqui\n", encoding="utf-8")

    servico = _ServicoSubmissaoAtualizacaoSemUrl(caminho_repo_base=repo_base)
    servico.configurar_proxima_sincronizacao(StatusSincronizacao.ATUALIZADO)
    servico.configurar_proximo_auto_merge(
        houve_auto_merge=False, commit_base_sha_atualizado="b" * 40
    )

    parent = _JanelaParentFake({"id": "meu_croqui", "nome": "Meu Croqui"})
    qtbot.addWidget(parent)
    _gravar_meta_experimental(
        raiz,
        {
            "pull_request_branch": "edicao-meu_croqui-1234",
            "pull_request_url": "https://github.com/aresta-climb/aresta_db/pull/1",
        },
    )

    ctrl = PublishController(
        workspace=ws,
        auth=GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida()),
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=AdaptadorPlataformaFake(diretorio_dados=tmp_path),
        servico_submissao=servico,
        verificador_pr_aberta=lambda _u: True,
    )

    dialogos_vistos: list[tuple[str, str, str]] = []

    def _fechar_modais() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, PublishDialog):
            raise AssertionError("PublishDialog não deveria abrir quando a PR já está aberta")
        if isinstance(w, DialogoSucessoPR):
            dialogos_vistos.append((w.pr_url, w.windowTitle(), w.label_mensagem.text()))
            w.accept()

    timer = QTimer(parent)
    timer.timeout.connect(_fechar_modais)
    timer.start(15)
    try:
        ctrl.iniciar_publicacao()
        qtbot.waitUntil(lambda: len(dialogos_vistos) == 1, timeout=5000)
        _aguardar_controller_ocioso(qtbot, ctrl)
    finally:
        timer.stop()

    assert len(servico.submissoes_registradas) == 1
    assert servico.submissoes_registradas[0]["branch"] == "edicao-meu_croqui-1234"
    meta = _ler_meta_experimental_disco(raiz)
    assert meta["commit_base_sha"] == "b" * 40
    assert meta["pull_request_url"] == "https://github.com/aresta-climb/aresta_db/pull/1"
    assert dialogos_vistos == [
        (
            "https://github.com/aresta-climb/aresta_db/pull/1",
            "Sucesso",
            "Proposta de mudança atualizada com sucesso!",
        )
    ]
    assert parent.pausas_disco == parent.retomadas_disco


def test_iniciar_publicacao_pr_fechada_limpa_meta_e_abre_publish_dialog(
    qtbot: Any, tmp_path: Path
) -> None:
    """Se a PR foi fechada/merged, limpa o meta antigo e abre PublishDialog real para nova PR."""
    raiz = tmp_path / "exp_pr_fechada"
    repo_base = tmp_path / "repo_pr_fechada"
    repo_base.mkdir()
    ws = _WorkspaceExperimentalComMensagens(raiz, id_croqui="meu_croqui")
    (ws.obter_caminho_database() / "croqui.yaml").write_text("id: meu_croqui\n", encoding="utf-8")
    parent = _JanelaParentFake({"id": "meu_croqui", "nome": "Meu Croqui"})
    qtbot.addWidget(parent)
    servico = ServicoSubmissaoFake(caminho_repo_base=repo_base)
    _gravar_meta_experimental(
        raiz,
        {
            "pull_request_branch": "edicao-meu_croqui-1234",
            "pull_request_url": "https://github.com/aresta-climb/aresta_db/pull/1",
            "pull_request_fork_owner": "renato",
        },
    )

    ctrl = PublishController(
        workspace=ws,
        auth=GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida()),
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=AdaptadorPlataformaFake(diretorio_dados=tmp_path),
        servico_submissao=servico,
        verificador_pr_aberta=lambda _u: False,
    )

    eventos_dialogo: list[str] = []

    def _responder_modais() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, PublishDialog):
            eventos_dialogo.append("publish_dialog")
            w.edit_titulo.setText("Nova PR limpa")
            w.edit_descricao.setPlainText("Descrição nova")
            w.accept()
        elif isinstance(w, DialogoSucessoPR):
            eventos_dialogo.append("sucesso")
            w.accept()

    timer = QTimer(parent)
    timer.timeout.connect(_responder_modais)
    timer.start(15)
    try:
        ctrl.iniciar_publicacao()
        qtbot.waitUntil(lambda: eventos_dialogo == ["publish_dialog", "sucesso"], timeout=5000)
        _aguardar_controller_ocioso(qtbot, ctrl)
    finally:
        timer.stop()

    assert len(servico.submissoes_registradas) == 1
    assert servico.submissoes_registradas[0]["branch"] != "edicao-meu_croqui-1234"
    assert _ler_meta_experimental_disco(raiz).get("pull_request_fork_owner") == "aresta-climb"
    assert parent.pausas_disco == parent.retomadas_disco


def test_iniciar_publicacao_sem_alteracoes_exibe_dialogo_ou_informacao_e_recarrega_apos_merge(
    qtbot: Any, tmp_path: Path
) -> None:
    """Sem alterações: exibe DialogoSucessoPR com URL vinculada (recarregando pós-merge) ou info sem URL."""
    raiz = tmp_path / "exp_sem_alt"
    repo_base = tmp_path / "repo_sem_alt"
    (repo_base / "database" / "meu_croqui").mkdir(parents=True)
    (repo_base / "database" / "meu_croqui" / "croqui.yaml").write_text(
        "id: meu_croqui\n", encoding="utf-8"
    )
    ws = _WorkspaceExperimentalComMensagens(raiz, id_croqui="meu_croqui")
    (ws.obter_caminho_database() / "croqui.yaml").write_text("id: meu_croqui\n", encoding="utf-8")

    parent = _JanelaParentFake({"id": "meu_croqui", "nome": "Meu Croqui"})
    qtbot.addWidget(parent)
    servico = ServicoSubmissaoFake(caminho_repo_base=repo_base)
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)
    auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())

    # 1. Com PR vinculada + pré-sync MESCLADO -> recarrega antes de retomar disco e abre DialogoSucessoPR
    _gravar_meta_experimental(
        raiz,
        {
            "pull_request_branch": "edicao-meu_croqui-0001",
            "pull_request_url": "https://github.com/fake/pr/1",
        },
    )
    servico.configurar_proxima_sincronizacao(StatusSincronizacao.MESCLADO)
    ctrl = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
        servico_submissao=servico,
        verificador_pr_aberta=lambda _u: True,
    )

    dialogos: list[tuple[str, str, str]] = []

    def _fechar_dialogo() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, DialogoSucessoPR):
            dialogos.append((w.pr_url, w.windowTitle(), w.label_mensagem.text()))
            w.accept()

    timer = QTimer(parent)
    timer.timeout.connect(_fechar_dialogo)
    timer.start(15)
    try:
        ctrl.iniciar_publicacao()
        qtbot.waitUntil(lambda: len(dialogos) == 1, timeout=5000)
        _aguardar_controller_ocioso(qtbot, ctrl)
    finally:
        timer.stop()

    assert ctrl.progresso_pr is None
    assert dialogos[0][0] == "https://github.com/fake/pr/1"
    assert dialogos[0][1] == "Tudo Atualizado"
    assert "Nenhuma alteração" in dialogos[0][2]
    assert parent.eventos_disco == ["pausar", "recarregar", "retomar"]

    # 2. Sem PR vinculada -> aceita PublishDialog, sem alterações -> exibir_informacao
    _gravar_meta_experimental(raiz, {})

    def _aceitar_publish() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, PublishDialog):
            w.edit_titulo.setText("Sem mudanca")
            w.accept()

    timer2 = QTimer(parent)
    timer2.timeout.connect(_aceitar_publish)
    timer2.start(15)
    try:
        with usar_dialogos_sistema_fake() as provedor:
            ctrl.iniciar_publicacao()
            qtbot.waitUntil(lambda: len(provedor.informacoes) == 1, timeout=5000)
            _aguardar_controller_ocioso(qtbot, ctrl)
            assert provedor.informacoes[0].titulo == "Tudo Atualizado"
            assert "Nenhuma alteração" in provedor.informacoes[0].mensagem
    finally:
        timer2.stop()


def test_iniciar_publicacao_erros_exibe_critico_escopo_sessao_expirada_e_recarrega_apos_merge(
    qtbot: Any, tmp_path: Path
) -> None:
    """Valida tratamento de erro genérico, arquivos fora do escopo, sessão expirada e erro pós-merge."""
    raiz = tmp_path / "exp_erros"
    repo_base = tmp_path / "repo_erros"
    repo_base.mkdir()
    ws = _WorkspaceExperimentalComMensagens(raiz, id_croqui="meu_croqui")
    (ws.obter_caminho_database() / "croqui.yaml").write_text("id: meu_croqui\n", encoding="utf-8")
    parent = _JanelaParentFake({"id": "meu_croqui", "nome": "Meu Croqui"})
    qtbot.addWidget(parent)
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)
    auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())

    def _executar_com_erro_nova_pr(mensagem_erro: str) -> Any:
        servico = ServicoSubmissaoFake(caminho_repo_base=repo_base)
        servico.configurar_falha_proxima_chamada(mensagem_erro)
        ctrl = PublishController(
            workspace=ws,
            auth=auth,
            historico=GerenciadorHistorico(),
            parent=parent,
            servico_loja=loja,
            servico_submissao=servico,
        )

        def _aceitar() -> None:
            w = QApplication.activeModalWidget()
            if isinstance(w, PublishDialog):
                w.edit_titulo.setText("T")
                w.accept()

        timer = QTimer(parent)
        timer.timeout.connect(_aceitar)
        timer.start(15)
        try:
            with usar_dialogos_sistema_fake() as provedor:
                ctrl.iniciar_publicacao()
                qtbot.waitUntil(
                    lambda: len(provedor.erros) + len(provedor.avisos) >= 1, timeout=5000
                )
                _aguardar_controller_ocioso(qtbot, ctrl)
                return provedor
        finally:
            timer.stop()

    # 1. Erro genérico
    prov_gen = _executar_com_erro_nova_pr("Erro de teste na publicação")
    assert len(prov_gen.erros) == 1
    assert prov_gen.erros[0].titulo == "Erro na Publicação"
    assert "Erro de teste na publicação" in prov_gen.erros[0].mensagem

    # 2. Erro com arquivos fora do escopo
    msg_escopo = (
        "Erro ao formalizar proposta de mudança no GitHub (400):\n"
        "Violação de segurança: apenas alterações dentro da pasta 'database/' são permitidas.\n\n"
        "Arquivos fora do escopo permitidos:\n• README.md\n• uv.lock"
    )
    prov_esc = _executar_com_erro_nova_pr(msg_escopo)
    assert len(prov_esc.erros) == 1
    assert "Arquivos fora do escopo permitidos:" in prov_esc.erros[0].mensagem
    assert "• README.md" in prov_esc.erros[0].mensagem
    assert "• uv.lock" in prov_esc.erros[0].mensagem

    # 3. Erro de sessão expirada -> exibe aviso específico
    prov_sessao = _executar_com_erro_nova_pr("Sessão expirada. Por favor, entre novamente no app.")
    assert prov_sessao.erros == []
    assert len(prov_sessao.avisos) == 1
    assert "Sessão Expirada" in prov_sessao.avisos[0].titulo

    # 4. Erro no push após pré-sync MESCLADO -> recarrega parent antes de retomar disco
    _gravar_meta_experimental(
        raiz,
        {
            "pull_request_branch": "edicao-meu_croqui-0001",
            "pull_request_url": "https://github.com/fake/pr/1",
        },
    )
    servico_pos_merge = _ServicoSubmissaoAtualizacaoSemUrl(
        caminho_repo_base=repo_base,
        erro_na_submissao="Erro após merge prévio",
    )
    servico_pos_merge.configurar_proxima_sincronizacao(StatusSincronizacao.MESCLADO)
    parent.eventos_disco.clear()
    ctrl_pos = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
        servico_submissao=servico_pos_merge,
        verificador_pr_aberta=lambda _u: True,
    )
    with usar_dialogos_sistema_fake() as provedor:
        ctrl_pos.iniciar_publicacao()
        qtbot.waitUntil(lambda: len(provedor.erros) == 1, timeout=5000)
        _aguardar_controller_ocioso(qtbot, ctrl_pos)
    assert parent.eventos_disco == ["pausar", "recarregar", "retomar"]


def test_publicacao_programatica_cria_pr_atualiza_meta_e_exibe_dialogo_nao_modal(
    qtbot: Any, tmp_path: Path
) -> None:
    """Dado um croqui experimental modificado, cria PR programática e abre diálogo não-modal."""
    pasta_exp = tmp_path / "exp_pr"
    pasta_repo = tmp_path / "repo_base"
    pasta_repo.mkdir()
    ws = _WorkspaceExperimentalComMensagens(pasta_exp)
    (ws.obter_caminho_database() / "croqui.yaml").write_text(
        "id: br_mg_teste_pr\nnome: Pico Teste PR\n", encoding="utf-8"
    )
    parent = _JanelaParentFake()
    qtbot.addWidget(parent)

    servico = ServicoSubmissaoFake(caminho_repo_base=pasta_repo)
    auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)

    ctrl = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
        servico_submissao=servico,
    )

    prep = ctrl.preparar_publicacao_programatica(
        titulo="Melhoria de qualidade",
        descricao="Adiciona metadados e betas",
    )
    assert prep.arquivos_modificados == ["croqui.yaml"]
    pre_ver = ctrl.sincronizar_e_verificar_pr_programatica(prep, dry_run=False)
    assert pre_ver.modo_atualizacao is False

    futuro = ctrl.disparar_publicacao_programatica(prep, pre_ver)
    qtbot.waitUntil(futuro.done, timeout=5000)
    resultado = futuro.result()

    assert resultado["status"] == "ok"
    assert resultado["modo"] == "criada"
    assert resultado["pr_number"] == 1
    assert resultado["pr_url"] == "http://127.0.0.1/pull/1"
    assert resultado["nome_branch"].startswith("edicao-br_mg_teste_pr-")
    assert parent.sincronizacoes_atualizadas == 1
    assert ctrl._dialogo_sucesso_ativo is not None
    assert ctrl._dialogo_sucesso_ativo.isModal() is False
    assert ctrl._dialogo_sucesso_ativo.isVisible() is True
    ctrl._dialogo_sucesso_ativo.close()
    _aguardar_controller_ocioso(qtbot, ctrl)

    meta_salva = _ler_meta_experimental_disco(pasta_exp)
    assert meta_salva["pull_request_url"] == "http://127.0.0.1/pull/1"
    assert meta_salva["pull_request_branch"] == resultado["nome_branch"]

    # Variante com parent=None (cobre guardas opcionais de parent em sucesso, sem_alteracoes e erro)
    pasta_exp_sem = tmp_path / "exp_pr_sem_parent"
    pasta_repo_sem = tmp_path / "repo_sem_parent"
    pasta_repo_sem.mkdir()
    ws_sem = _WorkspaceExperimentalComMensagens(pasta_exp_sem)
    (ws_sem.obter_caminho_database() / "croqui.yaml").write_text(
        "id: br_mg_teste_pr\nnome: Sem Parent\n", encoding="utf-8"
    )
    servico_sem = _ServicoSubmissaoAtualizacaoSemUrl(caminho_repo_base=pasta_repo_sem)
    ctrl_sem = PublishController(
        workspace=ws_sem,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=None,
        servico_loja=loja,
        servico_submissao=servico_sem,
        verificador_pr_aberta=lambda _u: True,
    )
    # 1) sem_alteracoes sem pull_request_url em meta (não abre diálogo)
    (pasta_repo_sem / "database" / "br_mg_teste_pr").mkdir(parents=True)
    (pasta_repo_sem / "database" / "br_mg_teste_pr" / "croqui.yaml").write_text(
        "id: br_mg_teste_pr\nnome: Sem Parent\n", encoding="utf-8"
    )
    prep_sem = ctrl_sem.preparar_publicacao_programatica()
    pre_sem = ctrl_sem.sincronizar_e_verificar_pr_programatica(prep_sem, dry_run=False)
    fut_sem_url = ctrl_sem.disparar_publicacao_programatica(prep_sem, pre_sem)
    qtbot.waitUntil(fut_sem_url.done, timeout=5000)
    assert fut_sem_url.result()["status"] == "sem_alteracoes"
    assert ctrl_sem._dialogo_sucesso_ativo is None
    _aguardar_controller_ocioso(qtbot, ctrl_sem)

    # 2) atualização emitindo pr_url='atualizado' + auto-merge com parent=None
    _gravar_meta_experimental(
        pasta_exp_sem,
        {
            "pull_request_branch": "edicao-br_mg_teste_pr-0001",
            "pull_request_url": "http://127.0.0.1/pull/10",
        },
    )
    (ws_sem.obter_caminho_database() / "croqui.yaml").write_text(
        "id: br_mg_teste_pr\nnome: Sem Parent V2\n", encoding="utf-8"
    )
    servico_sem.configurar_proximo_auto_merge(houve_auto_merge=True)
    prep_upd = ctrl_sem.preparar_publicacao_programatica()
    pre_upd = ctrl_sem.sincronizar_e_verificar_pr_programatica(prep_upd, dry_run=False)
    fut_upd = ctrl_sem.disparar_publicacao_programatica(prep_upd, pre_upd)
    qtbot.waitUntil(fut_upd.done, timeout=5000)
    assert fut_upd.result()["pr_url"] == "http://127.0.0.1/pull/10"
    if ctrl_sem._dialogo_sucesso_ativo is not None:
        ctrl_sem._dialogo_sucesso_ativo.close()
    _aguardar_controller_ocioso(qtbot, ctrl_sem)

    # 3) erro com parent=None
    servico_sem.configurar_falha_proxima_chamada("Erro sem parent")
    fut_err = ctrl_sem.disparar_publicacao_programatica(prep_upd, pre_upd)
    qtbot.waitUntil(fut_err.done, timeout=5000)
    with pytest.raises(RuntimeError, match="Erro sem parent"):
        fut_err.result()
    _aguardar_controller_ocioso(qtbot, ctrl_sem)


def test_publicacao_programatica_atualiza_pr_aberta_sem_alteracoes_e_limpa_pr_fechada(
    qtbot: Any, tmp_path: Path
) -> None:
    """Valida dry_run, atualização de PR aberta, conflito remoto, thread worker, sem serviço e PR fechada."""
    pasta_exp = tmp_path / "exp_upd"
    pasta_repo = tmp_path / "repo_upd"
    pasta_repo.mkdir()
    ws = _WorkspaceExperimentalComMensagens(pasta_exp)
    arq_yaml = ws.obter_caminho_database() / "croqui.yaml"
    arq_yaml.write_text("id: br_mg_teste_pr\nnome: V1\n", encoding="utf-8")
    parent = _JanelaParentFake()
    qtbot.addWidget(parent)

    servico = ServicoSubmissaoFake(caminho_repo_base=pasta_repo)
    auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)
    estado_pr_aberta = {"aberta": True}

    ctrl = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
        servico_submissao=servico,
        verificador_pr_aberta=lambda _url: estado_pr_aberta["aberta"],
    )
    _gravar_meta_experimental(
        pasta_exp,
        {
            "pull_request_branch": "edicao-br_mg_teste_pr-0001",
            "pull_request_url": "http://127.0.0.1/pull/1",
        },
    )

    # 1. dry_run em PR aberta
    prep = ctrl.preparar_publicacao_programatica()
    pre_dry = ctrl.sincronizar_e_verificar_pr_programatica(prep, dry_run=True)
    assert pre_dry.modo_atualizacao is True
    assert pre_dry.pr_branch == "edicao-br_mg_teste_pr-0001"
    assert servico.submissoes_registradas == []

    # 2. Conflito remoto na sincronização retorna estruturado sem diálogo bloqueante
    servico.configurar_proxima_sincronizacao(
        StatusSincronizacao.CONFLITO,
        arquivos_conflito=["database/br_mg_teste_pr/croqui.yaml"],
    )
    pre_conf = ctrl.sincronizar_e_verificar_pr_programatica(prep, dry_run=False)
    assert pre_conf.conflito is True
    assert pre_conf.arquivos_conflito == ["database/br_mg_teste_pr/croqui.yaml"]

    # 3. Sincronização a partir de thread não-Qt (como o servidor MCP) não pausa disco na thread errada
    servico.configurar_proxima_sincronizacao(StatusSincronizacao.ATUALIZADO)
    resultado_bg: list[Any] = []
    parent.eventos_disco.clear()

    def _rodar_sync_bg() -> None:
        resultado_bg.append(ctrl.sincronizar_e_verificar_pr_programatica(prep, dry_run=False))

    t_bg = threading.Thread(target=_rodar_sync_bg)
    t_bg.start()
    t_bg.join(timeout=3.0)
    assert len(resultado_bg) == 1
    assert resultado_bg[0].modo_atualizacao is True
    assert parent.eventos_disco == []

    # 4. Sincronização limpa atualiza a PR existente
    pre_ok = ctrl.sincronizar_e_verificar_pr_programatica(prep, dry_run=False)
    futuro_upd = ctrl.disparar_publicacao_programatica(prep, pre_ok)
    qtbot.waitUntil(futuro_upd.done, timeout=5000)
    res_upd = futuro_upd.result()
    assert res_upd["status"] == "ok"
    assert res_upd["modo"] == "atualizada"
    assert ctrl._dialogo_sucesso_ativo is not None
    ctrl._dialogo_sucesso_ativo.close()
    _aguardar_controller_ocioso(qtbot, ctrl)

    # 5. Segunda execução sem mudanças retorna sem_alteracoes
    prep_sem = ctrl.preparar_publicacao_programatica()
    pre_sem = ctrl.sincronizar_e_verificar_pr_programatica(prep_sem, dry_run=False)
    futuro_sem = ctrl.disparar_publicacao_programatica(prep_sem, pre_sem)
    qtbot.waitUntil(futuro_sem.done, timeout=5000)
    res_sem = futuro_sem.result()
    assert res_sem["status"] == "sem_alteracoes"
    if ctrl._dialogo_sucesso_ativo is not None:
        ctrl._dialogo_sucesso_ativo.close()
    _aguardar_controller_ocioso(qtbot, ctrl)

    # 6. Sem servico_submissao e sem storage -> sincronização ignora serviço e mantém modo_atualizacao
    ctrl_sem_srv = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        storage=None,
        parent=parent,
        servico_loja=loja,
        servico_submissao=None,
        verificador_pr_aberta=lambda _u: True,
    )
    pre_sem_srv = ctrl_sem_srv.sincronizar_e_verificar_pr_programatica(prep_sem, dry_run=False)
    assert pre_sem_srv.modo_atualizacao is True
    assert pre_sem_srv.houve_mesclagem_sync is False

    # 6b. Sem servico_submissao mas com storage -> instancia ServicoSubmissao real a partir do storage
    storage_eff = GerenciadorCaminhos(diretorio_base=tmp_path / "app_srv_eff")
    storage_eff.inicializar_diretorios()
    ctrl_com_st = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        storage=storage_eff,
        parent=parent,
        servico_loja=loja,
        servico_submissao=None,
        verificador_pr_aberta=lambda _u: True,
    )
    with pytest.raises(pygit2.GitError):
        ctrl_com_st.sincronizar_e_verificar_pr_programatica(prep_sem, dry_run=False)

    # 7. PR fechada no GitHub limpa metadados antigos e volta para nova PR
    estado_pr_aberta["aberta"] = False
    pre_fechada = ctrl.sincronizar_e_verificar_pr_programatica(prep_sem, dry_run=False)
    assert pre_fechada.modo_atualizacao is False
    assert _ler_meta_experimental_disco(pasta_exp).get("pull_request_branch") is None


def test_publicacao_programatica_guardas_escape_gate_e_erros(qtbot: Any, tmp_path: Path) -> None:
    """Valida modo local bloqueado, atualização Store, sem sessão, histórico sujo, escape gate e erros."""
    pasta_exp = tmp_path / "exp_guardas"
    pasta_repo = tmp_path / "repo_guardas"
    pasta_repo.mkdir()
    parent = _JanelaParentFake()
    qtbot.addWidget(parent)
    servico = ServicoSubmissaoFake(caminho_repo_base=pasta_repo)
    auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)

    # 1. Workspace sem suporte (Local/Headless)
    ws_local = _WorkspaceExperimentalComMensagens(pasta_exp, pode_publicar=False)
    ctrl_local = PublishController(
        workspace=ws_local,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
        servico_submissao=servico,
    )
    with pytest.raises(ValueError, match="ExperimentalWorkspace"):
        ctrl_local.preparar_publicacao_programatica()

    # 2. Atualização pendente na Store
    ws_ok = _WorkspaceExperimentalComMensagens(pasta_exp, pode_publicar=True)
    loja.configurar_resultado_atualizacao(
        ResultadoAtualizacao(
            status=StatusAtualizacao.ATUALIZACAO_DISPONIVEL, versao_disponivel="9.9.9"
        )
    )
    ctrl = PublishController(
        workspace=ws_ok,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
        servico_submissao=servico,
    )
    with pytest.raises(RuntimeError, match="9.9.9"):
        ctrl.preparar_publicacao_programatica()
    loja.configurar_resultado_atualizacao(
        ResultadoAtualizacao(status=StatusAtualizacao.NAO_APLICAVEL)
    )

    # 3. Sem sessão autenticada
    auth.limpar_sessao()
    with pytest.raises(RuntimeError, match="Autenticação necessária"):
        ctrl.preparar_publicacao_programatica()
    auth.salvar_sessao(_criar_sessao_valida())

    # 4. Histórico sujo: salvar_antes=False, salvar_antes=True sem callback, e com callback
    ctrl.historico.obter_pilha().push(QUndoCommand("Edição pendente"))
    with pytest.raises(ValueError, match="alterações não salvas"):
        ctrl.preparar_publicacao_programatica(salvar_antes=False)

    prep_sem_cb = ctrl.preparar_publicacao_programatica(salvar_antes=True, callback_salvar=None)
    assert prep_sem_cb.id_croqui == "br_mg_teste_pr"

    salvou = {"chamado": False}

    def _cb_salvar() -> dict[str, Any]:
        salvou["chamado"] = True
        ctrl.historico.obter_pilha().setClean()
        return {"mensagens": ["ERRO: campo obrigatório ausente"]}

    # 5. Escape gate de erros de compilação (via callback e via exceção de compilação)
    with pytest.raises(ValueError, match="permitir_com_erros_compilacao=True"):
        ctrl.preparar_publicacao_programatica(
            salvar_antes=True,
            permitir_com_erros_compilacao=False,
            callback_salvar=_cb_salvar,
        )
    assert salvou["chamado"] is True

    ws_exc = _WorkspaceExperimentalComMensagens(
        pasta_exp,
        erro_compilacao=RuntimeError("YAML inválido"),
    )
    ctrl_exc = PublishController(
        workspace=ws_exc,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=None,
        servico_loja=loja,
        servico_submissao=servico,
    )
    with pytest.raises(ValueError, match="YAML inválido"):
        ctrl_exc.preparar_publicacao_programatica()

    ctrl.historico.obter_pilha().push(QUndoCommand("Edição pendente 2"))
    prep_permitido = ctrl.preparar_publicacao_programatica(
        salvar_antes=True,
        permitir_com_erros_compilacao=True,
        callback_salvar=_cb_salvar,
    )
    assert prep_permitido.erros_compilacao == ["ERRO: campo obrigatório ausente"]

    # 6. Falha na sincronização remota propaga erro fail-fast
    _gravar_meta_experimental(
        pasta_exp,
        {
            "pull_request_branch": "edicao-br_mg_teste_pr-0001",
            "pull_request_url": "http://127.0.0.1/pull/1",
        },
    )
    ctrl._verificador_pr_aberta = lambda _u: True
    prep_com_pr = ctrl.preparar_publicacao_programatica(permitir_com_erros_compilacao=True)
    servico.configurar_falha_proxima_chamada("Erro de rede na sincronização")
    with pytest.raises(ErroSubmissao, match="Erro de rede na sincronização"):
        ctrl.sincronizar_e_verificar_pr_programatica(prep_com_pr, dry_run=False)

    # 7. Falha durante execução do worker rejeita Future e notifica parent
    (ws_ok.obter_caminho_database() / "croqui.yaml").write_text(
        "id: br_mg_teste_pr\n", encoding="utf-8"
    )
    servico.configurar_falha_proxima_chamada("Falha simulada no Git Proxy")
    pre_ver = ctrl.sincronizar_e_verificar_pr_programatica(prep_permitido, dry_run=False)
    futuro_err = ctrl.disparar_publicacao_programatica(prep_permitido, pre_ver)
    qtbot.waitUntil(futuro_err.done, timeout=5000)
    with pytest.raises(RuntimeError, match="Falha simulada no Git Proxy"):
        futuro_err.result()
    assert any("Falha simulada no Git Proxy" in msg for msg in parent.notificacoes)
    _aguardar_controller_ocioso(qtbot, ctrl)


def test_publish_controller_geracao_pr_com_ia_em_workspace_real_sem_mocks(
    qtbot: Any, tmp_path: Path
) -> None:
    """Valida geração sob demanda de título/descrição via ACP com ServidorAcpFake e workspace real."""
    storage = GerenciadorCaminhos(diretorio_base=tmp_path / "appdata")
    storage.inicializar_diretorios()
    base_croqui = storage.obter_caminho_base_repo() / "database" / "br_mg_cipo"
    base_croqui.mkdir(parents=True)
    (base_croqui / "croqui.yaml").write_text("id: br_mg_cipo\nnome: Antigo\n", encoding="utf-8")

    pasta_exp = storage.obter_caminho_croquis_experimentais() / "001_br_mg_cipo"
    ws = _WorkspaceExperimentalComMensagens(pasta_exp, id_croqui="br_mg_cipo")
    (pasta_exp / "database" / "imagens").mkdir(parents=True, exist_ok=True)
    (pasta_exp / "database" / "croqui.yaml").write_text(
        "id: br_mg_cipo\nnome: Serra do Cipó Atualizada\n", encoding="utf-8"
    )
    (pasta_exp / "database" / "imagens" / "capa.webp").write_bytes(b"\x00\xffBIN")
    (pasta_exp / "database" / "base_navegacao.yaml").write_text("cache: pesado\n", encoding="utf-8")

    fake_acp = ServidorAcpFake(
        acoes_prompt=[
            AcaoPromptFake(
                chunks_texto=[
                    '{"titulo": "Croqui: Serra do Cipó — atualização de nome", '
                    '"descricao": "Atualiza o nome do croqui e inclui nova capa."}'
                ]
            )
        ]
    )
    dir_ia = tmp_path / "ia_ctrl"
    gerenciador = GerenciadorAgenteIa(
        catalogo=GestorCatalogoAcp(
            diretorio_base=dir_ia,
            cliente_http=RegistroAcpFake(),
            ambiente=AmbienteSistemaAcpFake(sistema="win32", arquitetura="amd64"),
        ),
        repositorio_preferencias=RepositorioPreferenciasIa(diretorio_base=dir_ia),
        fabrica_conexao=fake_acp.fabrica_conexao,
    )
    gerenciador.conectar_agente(
        ComandoAgenteResolvido(
            agente_id="antigravity-acp",
            nome_exibicao="Google Antigravity",
            comando="agy",
            args=["acp"],
        )
    )
    qtbot.waitUntil(lambda: gerenciador.esta_conectado, timeout=3000)

    auth = GerenciadorSessaoFake(
        sessao_inicial=SessaoUsuario(
            email="pr@arestaclimb.com",
            nome_completo="Escalador PR",
            jwt_supabase="jwt_pr",
            token_atualizacao="ref_pr",
        )
    )
    historico_real = GerenciadorHistorico()
    historico_real.executar(QUndoCommand(""))
    historico_real.executar(QUndoCommand("Renomear croqui para Serra do Cipó Atualizada"))

    ctrl_padrao = PublishController(
        workspace=ws,
        auth=auth,
        historico=historico_real,
        storage=storage,
        gerenciador_agente_ia=gerenciador,
    )
    ctrl_padrao.croqui_data = {"id": "br_mg_cipo", "nome": "Serra do Cipó Atualizada"}
    assert (
        ctrl_padrao.criar_fabrica_gerador_ia_pr(
            resumo_arquivos=["croqui.yaml"],
            titulo_padrao="Serra do Cipó Atualizada",
        )
        is None
    )

    parent_sem_ger = _JanelaParentFake({"id": "br_mg_cipo", "nome": "Serra do Cipó Atualizada"})
    qtbot.addWidget(parent_sem_ger)
    ctrl_sem_ger = PublishController(
        workspace=ws,
        auth=auth,
        historico=None,
        storage=storage,
        parent=parent_sem_ger,
        habilitar_acp=True,
    )
    assert (
        ctrl_sem_ger.criar_fabrica_gerador_ia_pr(resumo_arquivos=["croqui.yaml"], titulo_padrao="T")
        is None
    )

    ctrl_sem_hist = PublishController(
        workspace=ws,
        auth=auth,
        historico=None,
        storage=storage,
        gerenciador_agente_ia=gerenciador,
        habilitar_acp=True,
    )
    assert (
        ctrl_sem_hist.criar_fabrica_gerador_ia_pr(
            resumo_arquivos=["croqui.yaml"], titulo_padrao="T"
        )
        is not None
    )

    ctrl = PublishController(
        workspace=ws,
        auth=auth,
        historico=historico_real,
        storage=storage,
        gerenciador_agente_ia=gerenciador,
        habilitar_acp=True,
    )
    ctrl.croqui_data = {"id": "br_mg_cipo", "nome": "Serra do Cipó Atualizada"}

    try:
        arquivos = ["croqui.yaml", "imagens/capa.webp", "base_navegacao.yaml"]
        fabrica = ctrl.criar_fabrica_gerador_ia_pr(
            resumo_arquivos=arquivos,
            titulo_padrao="Serra do Cipó Atualizada",
        )
        assert fabrica is not None

        dialogo = PublishDialog(
            titulo_padrao="Serra do Cipó Atualizada",
            resumo_arquivos=arquivos,
            fabrica_gerador_ia=fabrica,
            habilitar_ia=True,
        )
        qtbot.addWidget(dialogo)
        assert fake_acp.prompts_recebidos == []

        dialogo.btn_gerar_ia.click()
        qtbot.waitUntil(lambda: dialogo.btn_gerar_ia.isEnabled(), timeout=3000)
        assert dialogo.edit_titulo.text() == "Croqui: Serra do Cipó — atualização de nome"
        assert "nova capa" in dialogo.edit_descricao.toPlainText()
        sid_pr, blocos_pr = fake_acp.prompts_recebidos[0]
        assert fake_acp.sessoes_criadas[sid_pr]["mcp_servers"] == []
        prompt_enviado = str(blocos_pr[0].text)
        assert "Serra do Cipó Atualizada" in prompt_enviado
        assert "imagens/capa.webp" in prompt_enviado
        assert "Renomear croqui para Serra do Cipó Atualizada" in prompt_enviado
        assert "cache: pesado" not in prompt_enviado
        dialogo.accept()

        parent_com_ia = _JanelaParentFake(
            croqui_data={"id": "br_mg_cipo", "nome": "Serra do Cipó Atualizada"}
        )
        setattr(parent_com_ia, "gerenciador_agente_ia", gerenciador)
        setattr(parent_com_ia, "flags_experimentais", FlagsExperimentais(acp=True))
        qtbot.addWidget(parent_com_ia)
        ctrl_via_parent = PublishController(
            workspace=ws,
            auth=auth,
            historico=GerenciadorHistorico(),
            storage=None,
            parent=parent_com_ia,
            servico_loja=AdaptadorPlataformaFake(diretorio_dados=tmp_path),
        )
        assert (
            ctrl_via_parent.criar_fabrica_gerador_ia_pr(
                resumo_arquivos=arquivos,
                titulo_padrao="Serra do Cipó Atualizada",
            )
            is not None
        )
        visibilidade_botao_ia: list[bool] = []

        def _fechar_dialogo_modal() -> None:
            ativo = QApplication.activeModalWidget()
            if isinstance(ativo, PublishDialog):
                visibilidade_botao_ia.append(ativo.btn_gerar_ia.isVisible())
                ativo.reject()

        timer_ia = QTimer(parent_com_ia)
        timer_ia.timeout.connect(_fechar_dialogo_modal)
        timer_ia.start(15)
        try:
            ctrl_via_parent.iniciar_publicacao()
            qtbot.waitUntil(lambda: len(visibilidade_botao_ia) == 1, timeout=5000)
            _aguardar_controller_ocioso(qtbot, ctrl_via_parent)
        finally:
            timer_ia.stop()
        assert visibilidade_botao_ia == [True]
    finally:
        gerenciador.encerrar()


def test_publicacao_gui_assincrona_schema_incompativel_erro_conflito_e_auto_merge(
    qtbot: Any, tmp_path: Path
) -> None:
    """Valida QThread pré-verificação, aborto em SCHEMA_INCOMPATIVEL/erro, conflito cancelado/aceito e auto-merge."""
    pasta_exp = tmp_path / "exp_gui_b1"
    pasta_repo = tmp_path / "repo_gui_b1"
    pasta_repo.mkdir()
    ws = _WorkspaceExperimentalComMensagens(pasta_exp)
    (ws.obter_caminho_database() / "croqui.yaml").write_text(
        "id: br_mg_teste_pr\nnome: Pico B1\n", encoding="utf-8"
    )
    parent = _JanelaParentFake()
    qtbot.addWidget(parent)
    servico = ServicoSubmissaoFake(caminho_repo_base=pasta_repo)
    auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)

    ctrl = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
        servico_submissao=servico,
        verificador_pr_aberta=lambda _u: True,
    )
    _gravar_meta_experimental(
        pasta_exp,
        {
            "pull_request_branch": "edicao-br_mg_teste_pr-0001",
            "pull_request_url": "http://127.0.0.1/pull/1",
            "commit_base_sha": "a" * 40,
        },
    )

    # 1. SCHEMA_INCOMPATIVEL aborta publicação e retoma disco
    servico.configurar_proxima_sincronizacao(
        StatusSincronizacao.SCHEMA_INCOMPATIVEL,
        mensagem="PR migrada para versão 99.",
    )
    with usar_dialogos_sistema_fake() as provedor:
        ctrl.iniciar_publicacao()
        qtbot.waitUntil(lambda: len(provedor.avisos) == 1, timeout=5000)
        _aguardar_controller_ocioso(qtbot, ctrl)
        assert "PR migrada para versão 99." in provedor.avisos[0].mensagem
    assert servico.submissoes_registradas == []
    assert parent.pausas_disco == parent.retomadas_disco

    # 2. Falha na sincronização aborta publicação e retoma disco
    servico.configurar_falha_proxima_chamada("Falha na rede durante pre-verificacao")
    with usar_dialogos_sistema_fake() as provedor:
        ctrl.iniciar_publicacao()
        qtbot.waitUntil(lambda: len(provedor.erros) == 1, timeout=5000)
        _aguardar_controller_ocioso(qtbot, ctrl)
        assert "Falha na rede durante pre-verificacao" in provedor.erros[0].mensagem
    assert servico.submissoes_registradas == []
    assert parent.pausas_disco == parent.retomadas_disco

    # 3a. Conflito -> usuário cancela diálogo (reject) -> não resolve nem publica
    servico.configurar_proxima_sincronizacao(
        StatusSincronizacao.CONFLITO,
        arquivos_conflito=["database/br_mg_teste_pr/croqui.yaml"],
    )
    conflito_visto: list[str] = []

    def _cancelar_conflito() -> None:
        ativo = QApplication.activeModalWidget()
        if isinstance(ativo, DialogoConflitoSincronizacao):
            conflito_visto.append("cancelado")
            ativo.reject()

    timer_c = QTimer(parent)
    timer_c.timeout.connect(_cancelar_conflito)
    timer_c.start(15)
    try:
        ctrl.iniciar_publicacao()
        qtbot.waitUntil(lambda: conflito_visto == ["cancelado"], timeout=5000)
        _aguardar_controller_ocioso(qtbot, ctrl)
    finally:
        timer_c.stop()
    assert servico.conflitos_resolvidos == []

    # 3b. Conflito -> diálogo aceito sem decisão explícita (CANCELAR) -> não resolve
    servico.configurar_proxima_sincronizacao(
        StatusSincronizacao.CONFLITO,
        arquivos_conflito=["database/br_mg_teste_pr/croqui.yaml"],
    )
    conflito_visto.clear()

    def _aceitar_sem_decisao() -> None:
        ativo = QApplication.activeModalWidget()
        if isinstance(ativo, DialogoConflitoSincronizacao):
            conflito_visto.append("sem_decisao")
            ativo.accept()

    timer_sd = QTimer(parent)
    timer_sd.timeout.connect(_aceitar_sem_decisao)
    timer_sd.start(15)
    try:
        ctrl.iniciar_publicacao()
        qtbot.waitUntil(lambda: conflito_visto == ["sem_decisao"], timeout=5000)
        _aguardar_controller_ocioso(qtbot, ctrl)
    finally:
        timer_sd.stop()
    assert servico.conflitos_resolvidos == []

    # 3c. Conflito -> aceita MANTER_LOCAL -> resolve em QThread -> publica com auto-merge -> recarrega
    servico.configurar_proxima_sincronizacao(
        StatusSincronizacao.CONFLITO,
        arquivos_conflito=["database/br_mg_teste_pr/croqui.yaml"],
    )
    servico.configurar_proximo_auto_merge(
        houve_auto_merge=True, commit_base_sha_atualizado="b" * 40
    )
    modais_fechados: list[str] = []

    def _resolver_e_aceitar() -> None:
        ativo = QApplication.activeModalWidget()
        if isinstance(ativo, DialogoConflitoSincronizacao):
            ativo.botao_manter_local.click()
        elif isinstance(ativo, DialogoSucessoPR):
            modais_fechados.append(ativo.windowTitle())
            ativo.accept()

    timer_ok = QTimer(parent)
    timer_ok.timeout.connect(_resolver_e_aceitar)
    timer_ok.start(15)
    try:
        ctrl.iniciar_publicacao()
        qtbot.waitUntil(
            lambda: len(servico.submissoes_registradas) == 1 and "Sucesso" in modais_fechados,
            timeout=5000,
        )
        _aguardar_controller_ocioso(qtbot, ctrl)
    finally:
        timer_ok.stop()

    assert servico.conflitos_resolvidos == [("br_mg_teste_pr", "edicao-br_mg_teste_pr-0001", True)]
    assert parent.recarregamentos_disparados >= 1
    assert parent.pausas_disco == parent.retomadas_disco


def test_publicacao_mcp_pausa_retoma_disco_reentrancia_transicao_e_falhas_start(
    qtbot: Any, tmp_path: Path
) -> None:
    """Valida caminho MCP/GUI: pausa/retomada, auto-merge, falhas no start(), transição sem aborto e reentrância."""
    pasta_exp = tmp_path / "exp_mcp_b1"
    pasta_repo = tmp_path / "repo_mcp_b1"
    pasta_repo.mkdir()
    ws = _WorkspaceExperimentalComMensagens(pasta_exp)
    (ws.obter_caminho_database() / "croqui.yaml").write_text(
        "id: br_mg_teste_pr\nnome: MCP B1\n", encoding="utf-8"
    )
    parent = _JanelaParentFake()
    qtbot.addWidget(parent)
    servico = ServicoSubmissaoFake(caminho_repo_base=pasta_repo)
    auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)

    ctrl = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
        servico_submissao=servico,
        verificador_pr_aberta=lambda _u: True,
    )
    _gravar_meta_experimental(
        pasta_exp,
        {
            "pull_request_branch": "edicao-br_mg_teste_pr-0001",
            "pull_request_url": "http://127.0.0.1/pull/1",
        },
    )

    prep = ctrl.preparar_publicacao_programatica()
    # 1. SCHEMA_INCOMPATIVEL aborta imediatamente
    servico.configurar_proxima_sincronizacao(
        StatusSincronizacao.SCHEMA_INCOMPATIVEL,
        mensagem="Migração 99 incompatível",
    )
    with pytest.raises(RuntimeError, match="Migração 99"):
        ctrl.sincronizar_e_verificar_pr_programatica(prep, dry_run=False)

    # 2. Sucesso com auto-merge -> pausa/retoma disco, persiste commit_base_sha e recarrega ANTES da retomada
    servico.configurar_proxima_sincronizacao(StatusSincronizacao.ATUALIZADO)
    servico.configurar_proximo_auto_merge(
        houve_auto_merge=True, commit_base_sha_atualizado="c" * 40
    )
    parent.eventos_disco.clear()
    pre_ok = ctrl.sincronizar_e_verificar_pr_programatica(prep, dry_run=False)
    assert parent.eventos_disco == ["pausar", "retomar"]
    parent.eventos_disco.clear()
    fut_ok = ctrl.disparar_publicacao_programatica(prep, pre_ok)
    qtbot.waitUntil(fut_ok.done, timeout=5000)
    res_ok = fut_ok.result()
    assert res_ok["houve_auto_merge"] is True
    assert _ler_meta_experimental_disco(pasta_exp).get("commit_base_sha") == "c" * 40
    assert parent.eventos_disco == ["pausar", "recarregar", "retomar"]
    assert parent.recarregamentos_disparados == 1
    if ctrl._dialogo_sucesso_ativo is not None:
        ctrl._dialogo_sucesso_ativo.close()
    _aguardar_controller_ocioso(qtbot, ctrl)

    # 3. Sem alterações (aviso) com houve_mesclagem_sync -> recarrega ANTES de retomar disco
    servico.configurar_proxima_sincronizacao(StatusSincronizacao.MESCLADO)
    pre_mesclado = ctrl.sincronizar_e_verificar_pr_programatica(prep, dry_run=False)
    assert pre_mesclado.houve_mesclagem_sync is True
    parent.eventos_disco.clear()
    fut_aviso = ctrl.disparar_publicacao_programatica(prep, pre_mesclado)
    qtbot.waitUntil(fut_aviso.done, timeout=5000)
    assert fut_aviso.result()["status"] == "sem_alteracoes"
    assert parent.eventos_disco == ["pausar", "recarregar", "retomar"]
    assert parent.recarregamentos_disparados == 2
    if ctrl._dialogo_sucesso_ativo is not None:
        ctrl._dialogo_sucesso_ativo.close()
    _aguardar_controller_ocioso(qtbot, ctrl)

    # 4. Erro no worker após pré-sync com mesclagem -> recarrega ANTES de retomar disco
    servico.configurar_falha_proxima_chamada("Erro simulado MCP")
    parent.eventos_disco.clear()
    fut_err = ctrl.disparar_publicacao_programatica(prep, pre_mesclado)
    qtbot.waitUntil(fut_err.done, timeout=5000)
    with pytest.raises(RuntimeError, match="Erro simulado MCP"):
        fut_err.result()
    assert parent.eventos_disco == ["pausar", "recarregar", "retomar"]
    assert parent.recarregamentos_disparados == 3
    _aguardar_controller_ocioso(qtbot, ctrl)

    # 5. Falha em worker.start() sem e com executar_com_disco_pausado limpa slot e retoma disco
    class _WorkerFalhaStart(QObject):
        status = Signal(str)
        progresso = Signal(int)
        sucesso = Signal(str, str, str)
        aviso = Signal(str)
        erro = Signal(str)
        finished = Signal()

        def __init__(self, **_kwargs: Any) -> None:
            super().__init__()

        def start(self) -> None:
            raise RuntimeError("Falha ao iniciar thread")

    ctrl_falha = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
        servico_submissao=servico,
        fabrica_tarefa_publicacao=_WorkerFalhaStart,
    )
    pausas_antes = parent.pausas_disco
    retomadas_antes = parent.retomadas_disco
    with pytest.raises(RuntimeError, match="Falha ao iniciar thread"):
        ctrl_falha.disparar_publicacao_programatica(prep, pre_ok)
    assert parent.pausas_disco == pausas_antes + 1
    assert parent.retomadas_disco == retomadas_antes + 1
    assert ctrl_falha._worker_pr is None

    class _ParentComEncadeamento(_JanelaParentFake):
        def executar_com_disco_pausado(self, acao: Callable[[], None]) -> None:
            self.pausar_operacoes_disco()
            try:
                acao()
            except Exception:
                self.retomar_operacoes_disco()
                raise

    parent_enc = _ParentComEncadeamento()
    qtbot.addWidget(parent_enc)
    ctrl_enc_ok = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent_enc,
        servico_loja=loja,
        servico_submissao=servico,
    )
    fut_enc = ctrl_enc_ok.disparar_publicacao_programatica(prep, pre_ok)
    qtbot.waitUntil(fut_enc.done, timeout=5000)
    if ctrl_enc_ok._dialogo_sucesso_ativo is not None:
        ctrl_enc_ok._dialogo_sucesso_ativo.close()
    _aguardar_controller_ocioso(qtbot, ctrl_enc_ok)
    assert parent_enc.pausas_disco == 1
    assert parent_enc.retomadas_disco == 1

    ctrl_enc_falha = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent_enc,
        servico_loja=loja,
        servico_submissao=servico,
        fabrica_tarefa_publicacao=_WorkerFalhaStart,
    )
    with pytest.raises(RuntimeError, match="Falha ao iniciar thread"):
        ctrl_enc_falha.disparar_publicacao_programatica(prep, pre_ok)
    assert parent_enc.pausas_disco == 2
    assert parent_enc.retomadas_disco == 2
    assert ctrl_enc_falha._worker_pr is None

    # 6. P2-R2-1: transição quando pré-verificação emite concluido ainda com isRunning()==True NÃO aborta
    class _WorkerPreAindaFinalizando(QObject):
        concluido = Signal(object)
        erro = Signal(str)
        finished = Signal()

        def __init__(self, **kwargs: Any) -> None:
            super().__init__()
            self._pr_branch = str(kwargs["pr_branch"])
            self._pr_url = str(kwargs["pr_url"])

        def isRunning(self) -> bool:
            return True

        def start(self) -> None:
            self.concluido.emit(
                ResultadoPreVerificacaoBackground(
                    pr_aberto=True,
                    pr_branch=self._pr_branch,
                    pr_url=self._pr_url,
                    resultado_sync=None,
                )
            )
            QTimer.singleShot(20, self.finished.emit)

    (pasta_exp / "database" / "croqui.yaml").write_text(
        "id: br_mg_teste_pr\nnome: Transicao Sem Aborto\n", encoding="utf-8"
    )
    ctrl_tr = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
        servico_submissao=servico,
        fabrica_tarefa_pre_verificacao=_WorkerPreAindaFinalizando,
    )
    modais_tr: list[str] = []

    def _fechar_tr() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, DialogoSucessoPR):
            modais_tr.append("sucesso")
            w.accept()

    timer_tr = QTimer(parent)
    timer_tr.timeout.connect(_fechar_tr)
    timer_tr.start(15)
    try:
        ctrl_tr.iniciar_publicacao()
        qtbot.waitUntil(lambda: "sucesso" in modais_tr, timeout=5000)
        _aguardar_controller_ocioso(qtbot, ctrl_tr)
    finally:
        timer_tr.stop()
    assert parent.pausas_disco == parent.retomadas_disco

    # 7. P2-R2-2 + guardas de reentrância concorrente (durante salvar, PublishDialog e DialogoConflito)
    class _ParentSalvando(_JanelaParentFake):
        def __init__(self) -> None:
            super().__init__()
            self.acoes_enfileiradas: list[Callable[[], None]] = []

        def executar_com_disco_pausado(self, acao: Callable[[], None]) -> None:
            self.pausar_operacoes_disco()
            self.acoes_enfileiradas.append(acao)

    parent_salv = _ParentSalvando()
    qtbot.addWidget(parent_salv)
    ctrl_salv = PublishController(
        workspace=_WorkspaceExperimentalComMensagens(pasta_exp),
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent_salv,
        servico_loja=loja,
        servico_submissao=servico,
    )
    fut_fila = ctrl_salv.disparar_publicacao_programatica(prep, pre_ok)
    assert len(parent_salv.acoes_enfileiradas) == 1
    with pytest.raises(RuntimeError, match="em andamento"):
        ctrl_salv.disparar_publicacao_programatica(prep, pre_ok)
    # Fecha progresso antecipadamente para cobrir guarda isValid(progresso) em _fechar_progresso_pr
    if ctrl_salv.progresso_pr is not None:
        ctrl_salv.progresso_pr.close()
        QApplication.processEvents()
    parent_salv.acoes_enfileiradas.pop(0)()
    qtbot.waitUntil(fut_fila.done, timeout=5000)
    if ctrl_salv._dialogo_sucesso_ativo is not None:
        ctrl_salv._dialogo_sucesso_ativo.close()
    _aguardar_controller_ocioso(qtbot, ctrl_salv)
    assert parent_salv.pausas_disco == parent_salv.retomadas_disco

    # Segunda execução com progresso_pr limpo antes do retorno (cobre progresso is None)
    fut_sem_prog = ctrl_salv.disparar_publicacao_programatica(prep, pre_ok)
    if ctrl_salv.progresso_pr is not None:
        ctrl_salv.progresso_pr.close()
        ctrl_salv.progresso_pr = None
    parent_salv.acoes_enfileiradas.pop(0)()
    qtbot.waitUntil(fut_sem_prog.done, timeout=5000)
    if ctrl_salv._dialogo_sucesso_ativo is not None:
        ctrl_salv._dialogo_sucesso_ativo.close()
    _aguardar_controller_ocioso(qtbot, ctrl_salv)

    # 7a. Concorrência durante salvar_croqui -> _iniciar_pre_verificacao_pr respeita guarda de reentrância
    hist_conc = GerenciadorHistorico()
    hist_conc.executar(QUndoCommand("Pendente"))
    fut_conc_holder: list[Any] = []

    def _salvar_com_concorrencia(cb: Callable[[], None] | None) -> None:
        hist_conc.obter_pilha().setClean()
        fut_conc_holder.append(ctrl_conc_pre.disparar_publicacao_programatica(prep, pre_ok))
        if cb is not None:
            cb()

    parent_conc_pre = _ParentSalvando()
    parent_conc_pre._ao_salvar = _salvar_com_concorrencia
    qtbot.addWidget(parent_conc_pre)
    ctrl_conc_pre = PublishController(
        workspace=ws,
        auth=auth,
        historico=hist_conc,
        parent=parent_conc_pre,
        servico_loja=loja,
        servico_submissao=servico,
    )
    with usar_dialogos_sistema_fake() as provedor:
        provedor.enfileirar_confirmacao(BotaoPadrao.Save)
        ctrl_conc_pre.iniciar_publicacao()
        qtbot.waitUntil(lambda: len(fut_conc_holder) == 1, timeout=5000)
    assert len(parent_conc_pre.acoes_enfileiradas) == 1
    parent_conc_pre.acoes_enfileiradas.pop(0)()
    qtbot.waitUntil(fut_conc_holder[0].done, timeout=5000)
    if ctrl_conc_pre._dialogo_sucesso_ativo is not None:
        ctrl_conc_pre._dialogo_sucesso_ativo.close()
    _aguardar_controller_ocioso(qtbot, ctrl_conc_pre)

    # 7b. Concorrência durante PublishDialog.exec() -> _iniciar_worker respeita guarda de reentrância
    pasta_conc_dlg = tmp_path / "exp_conc_dlg"
    ws_conc_dlg = _WorkspaceExperimentalComMensagens(pasta_conc_dlg)
    (ws_conc_dlg.obter_caminho_database() / "croqui.yaml").write_text(
        "id: br_mg_teste_pr\nnome: Conc Dlg\n", encoding="utf-8"
    )
    parent_conc_dlg = _ParentSalvando()
    qtbot.addWidget(parent_conc_dlg)
    ctrl_conc_dlg = PublishController(
        workspace=ws_conc_dlg,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent_conc_dlg,
        servico_loja=loja,
        servico_submissao=servico,
    )
    fut_dlg_holder: list[Any] = []

    def _injetar_concorrencia_no_publish() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, PublishDialog) and not fut_dlg_holder:
            fut_dlg_holder.append(ctrl_conc_dlg.disparar_publicacao_programatica(prep, pre_ok))
            w.edit_titulo.setText("Concorrente")
            w.accept()

    timer_cd = QTimer(parent_conc_dlg)
    timer_cd.timeout.connect(_injetar_concorrencia_no_publish)
    timer_cd.start(15)
    try:
        ctrl_conc_dlg.iniciar_publicacao()
        qtbot.waitUntil(lambda: len(fut_dlg_holder) == 1, timeout=5000)
    finally:
        timer_cd.stop()
    assert len(parent_conc_dlg.acoes_enfileiradas) == 1
    parent_conc_dlg.acoes_enfileiradas.pop(0)()
    qtbot.waitUntil(fut_dlg_holder[0].done, timeout=5000)
    if ctrl_conc_dlg._dialogo_sucesso_ativo is not None:
        ctrl_conc_dlg._dialogo_sucesso_ativo.close()
    _aguardar_controller_ocioso(qtbot, ctrl_conc_dlg)

    # 7c. Concorrência durante DialogoConflitoSincronizacao.exec() -> resolução respeita guarda
    parent_conc_cf = _ParentSalvando()
    qtbot.addWidget(parent_conc_cf)
    ctrl_conc_cf = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent_conc_cf,
        servico_loja=loja,
        servico_submissao=servico,
        verificador_pr_aberta=lambda _u: True,
    )
    servico.configurar_proxima_sincronizacao(
        StatusSincronizacao.CONFLITO,
        arquivos_conflito=["database/br_mg_teste_pr/croqui.yaml"],
    )
    fut_cf_holder: list[Any] = []

    def _drenar_e_concorrer_conflito() -> None:
        if parent_conc_cf.acoes_enfileiradas and not fut_cf_holder:
            parent_conc_cf.acoes_enfileiradas.pop(0)()
        w = QApplication.activeModalWidget()
        if isinstance(w, DialogoConflitoSincronizacao) and not fut_cf_holder:
            fut_cf_holder.append(ctrl_conc_cf.disparar_publicacao_programatica(prep, pre_ok))
            w.botao_manter_local.click()

    timer_cf = QTimer(parent_conc_cf)
    timer_cf.timeout.connect(_drenar_e_concorrer_conflito)
    timer_cf.start(15)
    try:
        ctrl_conc_cf.iniciar_publicacao()
        qtbot.waitUntil(lambda: len(fut_cf_holder) == 1, timeout=5000)
    finally:
        timer_cf.stop()
    assert len(parent_conc_cf.acoes_enfileiradas) == 1
    parent_conc_cf.acoes_enfileiradas.pop(0)()
    qtbot.waitUntil(fut_cf_holder[0].done, timeout=5000)
    if ctrl_conc_cf._dialogo_sucesso_ativo is not None:
        ctrl_conc_cf._dialogo_sucesso_ativo.close()
    _aguardar_controller_ocioso(qtbot, ctrl_conc_cf)

    # 8. Exceção inesperada dentro dos callbacks MCP (_ao_sucesso / _ao_aviso) rejeita Future sem travar
    class _ParentQuebraNotif(_JanelaParentFake):
        def atualizar_estado_sincronizacao(self) -> None:
            raise RuntimeError("Falha inesperada na UI pos-sucesso")

        def _recarregar_apos_sincronizacao_externa(self) -> None:
            raise RuntimeError("Falha inesperada na UI pos-aviso")

    parent_quebra = _ParentQuebraNotif()
    qtbot.addWidget(parent_quebra)
    ctrl_quebra = PublishController(
        workspace=_WorkspaceExperimentalComMensagens(pasta_exp),
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent_quebra,
        servico_loja=loja,
        servico_submissao=servico,
    )
    (pasta_exp / "database" / "croqui.yaml").write_text(
        "id: br_mg_teste_pr\nnome: Novo Conteudo Para Quebra Sucesso\n", encoding="utf-8"
    )
    fut_q_ok = ctrl_quebra.disparar_publicacao_programatica(prep, pre_ok)
    qtbot.waitUntil(fut_q_ok.done, timeout=5000)
    with pytest.raises(RuntimeError, match="pos-sucesso"):
        fut_q_ok.result()
    assert parent_quebra.pausas_disco == parent_quebra.retomadas_disco
    _aguardar_controller_ocioso(qtbot, ctrl_quebra)

    fut_q_av = ctrl_quebra.disparar_publicacao_programatica(prep, pre_mesclado)
    qtbot.waitUntil(fut_q_av.done, timeout=5000)
    with pytest.raises(RuntimeError, match="pos-aviso"):
        fut_q_av.result()
    assert parent_quebra.pausas_disco == parent_quebra.retomadas_disco
    _aguardar_controller_ocioso(qtbot, ctrl_quebra)


def test_iniciar_publicacao_verifica_atualizacao_em_qthread_fora_da_ui_thread_e_bloqueia_reentrancia(
    qtbot: Any, tmp_path: Path
) -> None:
    """Valida que guarda de versão roda em QThread fora da UI thread, impede reentrância e trata exceção."""

    class _LojaAssincronaControlada(AdaptadorPlataformaFake):
        def __init__(self, diretorio_dados: Path) -> None:
            super().__init__(diretorio_dados=diretorio_dados)
            self.evento_iniciou = threading.Event()
            self.evento_liberar = threading.Event()
            self.rodou_fora_da_ui: list[bool] = []
            self.chamadas_verificacao: int = 0
            self.lancar_excecao: bool = False
            self.instalacao_na_ui: list[bool] = []

        def verificar_atualizacoes_disponiveis(self) -> ResultadoAtualizacao:
            self.chamadas_verificacao += 1
            self.rodou_fora_da_ui.append(threading.current_thread() is not threading.main_thread())
            self.evento_iniciou.set()
            self.evento_liberar.wait(timeout=3.0)
            if self.lancar_excecao:
                raise RuntimeError("Exceção inesperada na consulta da loja")
            return super().verificar_atualizacoes_disponiveis()

        def solicitar_instalacao_atualizacao(
            self, resultado: ResultadoAtualizacao | None = None
        ) -> bool:
            self.instalacao_na_ui.append(threading.current_thread() is threading.main_thread())
            return super().solicitar_instalacao_atualizacao(resultado)

    pasta_exp = tmp_path / "exp_guarda_async"
    ws = _WorkspaceExperimentalComMensagens(pasta_exp)
    (ws.obter_caminho_database() / "croqui.yaml").write_text("id: pico_guarda\n", encoding="utf-8")
    parent = _JanelaParentFake({"id": "pico_guarda", "nome": "Pico Guarda"})
    qtbot.addWidget(parent)
    auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())
    loja = _LojaAssincronaControlada(diretorio_dados=tmp_path)
    res_disp = ResultadoAtualizacao(
        status=StatusAtualizacao.ATUALIZACAO_DISPONIVEL,
        versao_disponivel="9.0.0.0",
    )
    loja.configurar_resultado_atualizacao(res_disp)

    ctrl = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
    )

    ctrl.iniciar_publicacao()
    assert ctrl._worker_verificacao_atualizacao is not None
    assert loja.evento_iniciou.wait(timeout=2.0)

    # Segundo clique concorrente é ignorado pela guarda de reentrância
    ctrl.iniciar_publicacao()
    assert loja.chamadas_verificacao == 1

    def _aceitar_aviso() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, QMessageBox):
            btn_ok = w.button(QMessageBox.StandardButton.Ok)
            if btn_ok is not None:
                btn_ok.click()
            else:
                w.accept()

    timer = QTimer(parent)
    timer.timeout.connect(_aceitar_aviso)
    timer.start(15)
    try:
        loja.evento_liberar.set()
        qtbot.waitUntil(
            lambda: (
                ctrl._worker_verificacao_atualizacao is None
                and len(loja.instalacoes_solicitadas) == 1
            ),
            timeout=5000,
        )
        _aguardar_controller_ocioso(qtbot, ctrl)
    finally:
        timer.stop()

    assert loja.rodou_fora_da_ui == [True]
    assert loja.instalacoes_solicitadas == [res_disp]
    assert loja.instalacao_na_ui == [True]

    # 2. Exceção inesperada dentro do worker vira ERRO_CHECAGEM e permite prosseguir até PublishDialog
    loja.evento_iniciou.clear()
    loja.evento_liberar.set()
    loja.lancar_excecao = True
    dialogo_aberto: list[bool] = []

    def _fechar_publish_dialog() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, PublishDialog):
            dialogo_aberto.append(True)
            w.reject()

    timer_pub = QTimer(parent)
    timer_pub.timeout.connect(_fechar_publish_dialog)
    timer_pub.start(15)
    try:
        ctrl.iniciar_publicacao()
        qtbot.waitUntil(
            lambda: ctrl._worker_verificacao_atualizacao is None and len(dialogo_aberto) == 1,
            timeout=5000,
        )
        _aguardar_controller_ocioso(qtbot, ctrl)
    finally:
        timer_pub.stop()

    assert dialogo_aberto == [True]
    assert loja.rodou_fora_da_ui == [True, True]


def test_tarefa_verificacao_atualizacao_emite_resultado_e_trata_erro_inesperado(
    tmp_path: Path,
) -> None:
    """Garante o contrato da TarefaVerificacaoAtualizacao em sucesso e falha inesperada."""
    loja_ok = AdaptadorPlataformaFake(diretorio_dados=tmp_path)
    esperado = ResultadoAtualizacao(
        status=StatusAtualizacao.ATUALIZACAO_DISPONIVEL,
        versao_disponivel="2.1.0.0",
    )
    loja_ok.configurar_resultado_atualizacao(esperado)

    emitidos_ok: list[ResultadoAtualizacao] = []
    tarefa_ok = TarefaVerificacaoAtualizacao(loja_ok)
    tarefa_ok.concluido.connect(emitidos_ok.append)
    tarefa_ok.run()
    assert emitidos_ok == [esperado]

    class _LojaComExcecao(AdaptadorPlataformaFake):
        def verificar_atualizacoes_disponiveis(self) -> ResultadoAtualizacao:
            raise RuntimeError("falha inesperada simulada")

    emitidos_erro: list[ResultadoAtualizacao] = []
    tarefa_erro = TarefaVerificacaoAtualizacao(_LojaComExcecao(diretorio_dados=tmp_path))
    tarefa_erro.concluido.connect(emitidos_erro.append)
    tarefa_erro.run()

    assert len(emitidos_erro) == 1
    assert emitidos_erro[0].status == StatusAtualizacao.ERRO_CHECAGEM
    assert "falha inesperada simulada" in (emitidos_erro[0].mensagem or "")
