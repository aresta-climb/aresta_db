# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from collections.abc import Callable, Sequence
from concurrent.futures import Future
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests
from PySide6.QtCore import QSize, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QProgressDialog,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from editor.core.classificador_mensagens import eh_linha_de_erro
from editor.core.flags_experimentais import FlagsExperimentais
from editor.core.gerenciador_sessao import SessaoUsuario
from editor.core.servico_submissao import ServicoSubmissao, StatusSincronizacao
from editor.core.telemetria import capturar_falha_submissao, reportar_erro
from editor.core.worker import (
    ResultadoPreVerificacaoBackground,
    TarefaPreVerificacaoPublicacao,
    TarefaPublicacao,
    TarefaResolucaoConflitoPR,
)
from editor.plataforma import (
    AdaptadorPlataforma,
    ResultadoAtualizacao,
    StatusAtualizacao,
    obter_adaptador_plataforma,
)
from editor.views.dialogos_mensagem import (
    BotaoPadrao,
    confirmar_acao,
    exibir_aviso,
    exibir_erro,
    exibir_informacao,
)
from editor.views.estilo import Icones
from editor.views.publish_dialog import PublishDialog


@dataclass(frozen=True)
class PreparacaoPublicacaoProgramatica:
    """Snapshot validado na thread Qt para disparar publicação de PR sem diálogos modais."""

    id_croqui: str
    caminho_database: Path
    titulo: str
    descricao: str
    sessao: SessaoUsuario
    arquivos_modificados: list[str]
    erros_compilacao: list[str]
    pr_branch_registrada: str
    pr_url_registrada: str


@dataclass(frozen=True)
class ResultadoPreVerificacaoPR:
    """Resultado da etapa de rede/Git executada fora da UI thread antes do push da PR."""

    modo_atualizacao: bool
    pr_branch: str | None = None
    pr_url: str | None = None
    conflito: bool = False
    arquivos_conflito: list[str] = field(default_factory=list)
    mensagem_conflito: str = ""
    houve_mesclagem_sync: bool = False


def extrair_numero_pr(pr_url: str | None) -> int | None:
    """Extrai o número inteiro da Pull Request a partir de uma URL contendo `/pull/<n>`."""
    if not pr_url:
        return None
    partes = pr_url.rstrip("/").split("/")
    if "pull" in partes and partes[-1].isdigit():
        return int(partes[-1])
    return None


def _verificar_pr_aberta_no_github(
    pr_url: str,
    *,
    url_api_github: str = "https://api.github.com",
    timeout: float = 5.0,
) -> bool:
    """Consulta a API pública do GitHub para checar se a PR vinculada ainda está aberta."""
    pr_number = extrair_numero_pr(pr_url)
    if pr_number is None:
        return True
    try:
        resp = requests.get(
            f"{url_api_github.rstrip('/')}/repos/aresta-climb/aresta_db/pulls/{pr_number}",
            headers={"User-Agent": "Aresta-Editor"},
            timeout=timeout,
        )
        if resp.status_code == 200:
            dados = resp.json()
            return bool(dados.get("state") == "open")
        if resp.status_code == 404:
            return False
    except Exception as e:
        reportar_erro(
            e,
            etapa="verificar_pr_aberta_github",
            mensagem="Erro ao verificar status do PR no GitHub",
        )
    return True


class DialogoSucessoPR(QDialog):
    """Diálogo de sucesso com botão customizado para abrir no GitHub."""

    def __init__(
        self,
        pr_url: str,
        parent: QWidget | None = None,
        titulo: str = "Sucesso",
        mensagem_personalizada: str = "Pull Request publicada com sucesso!",
    ) -> None:
        super().__init__(parent)
        self.pr_url: str = pr_url
        self.setWindowTitle(titulo)
        self.setMinimumSize(400, 160)

        layout = QVBoxLayout(self)
        layout.setSpacing(15)
        layout.setContentsMargins(20, 20, 20, 20)

        self.label_mensagem = QLabel(mensagem_personalizada)
        self.label_mensagem.setWordWrap(True)
        self.label_mensagem.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label_mensagem.setStyleSheet("font-size: 14px; font-weight: bold; color: #28a745;")
        layout.addWidget(self.label_mensagem)

        self.btn_abrir_link = QPushButton(" Visualizar Proposta na Web")
        self.btn_abrir_link.setIcon(Icones.obter("externo", cor="#ffffff", cor_ativa="#ffffff"))
        self.btn_abrir_link.setIconSize(QSize(20, 20))
        self.btn_abrir_link.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_abrir_link.setStyleSheet("""
            QPushButton {
                background: #28a745;
                color: #ffffff;
                border: none;
                border-radius: 4px;
                padding: 10px;
                font-weight: bold;
                font-size: 14px;
            }
            QPushButton:hover { background: #218838; }
        """)
        self.btn_abrir_link.clicked.connect(self.abrir_link)
        self.btn_abrir_github = self.btn_abrir_link
        layout.addWidget(self.btn_abrir_link, alignment=Qt.AlignmentFlag.AlignCenter)

    def abrir_link(self) -> None:
        from editor.views.dialogos_sistema import abrir_url

        abrir_url(self.pr_url)
        self.accept()


class TarefaVerificacaoAtualizacao(QThread):
    """Consulta atualizações do canal da plataforma em background sem bloquear a UI thread Qt."""

    concluido: Signal = Signal(object)

    def __init__(self, servico_loja: AdaptadorPlataforma) -> None:
        super().__init__()
        self.servico_loja: AdaptadorPlataforma = servico_loja

    def run(self) -> None:
        try:
            resultado = self.servico_loja.verificar_atualizacoes_disponiveis()
        except Exception as exc:
            reportar_erro(
                exc,
                etapa="guarda_atualizacao_publicacao_worker",
                mensagem="Erro inesperado ao verificar atualizações antes da publicação",
            )
            resultado = ResultadoAtualizacao(
                status=StatusAtualizacao.ERRO_CHECAGEM,
                mensagem=str(exc),
            )
        self.concluido.emit(resultado)


class PublishController:
    """
    Controlador responsável pelo fluxo de publicação de sugestões (Pull Request).
    Gerencia as validações pré-envio, interface de diálogo e acionamento da TarefaPublicacao.
    """

    def __init__(
        self,
        workspace: Any,
        auth: Any = None,
        historico: Any = None,
        storage: Any = None,
        parent: Any = None,
        servico_loja: AdaptadorPlataforma | None = None,
        servico_submissao: ServicoSubmissao | None = None,
        verificador_pr_aberta: Callable[[str], bool] | None = None,
        gerenciador_agente_ia: Any | None = None,
        habilitar_acp: bool | None = None,
        *,
        fabrica_tarefa_publicacao: Callable[..., Any] = TarefaPublicacao,
        fabrica_tarefa_pre_verificacao: Callable[..., Any] = TarefaPreVerificacaoPublicacao,
    ) -> None:
        self.workspace: Any = workspace
        if auth is None:
            from editor.core.gerenciador_sessao import GerenciadorSessao

            auth = GerenciadorSessao()
        self.auth: Any = auth
        self.historico: Any = historico
        self.storage: Any = storage
        self.parent: Any = parent
        self.servico_loja: AdaptadorPlataforma = servico_loja or obter_adaptador_plataforma()
        self.servico_submissao: ServicoSubmissao | None = servico_submissao
        self.gerenciador_agente_ia: Any | None = gerenciador_agente_ia
        flags_parent = getattr(parent, "flags_experimentais", None)
        self._habilitar_acp: bool = (
            bool(flags_parent.acp)
            if habilitar_acp is None and isinstance(flags_parent, FlagsExperimentais)
            else bool(habilitar_acp)
        )
        self._verificador_pr_aberta: Callable[[str], bool] = (
            verificador_pr_aberta or _verificar_pr_aberta_no_github
        )
        self._fabrica_tarefa_publicacao: Callable[..., Any] = fabrica_tarefa_publicacao
        self._fabrica_tarefa_pre_verificacao: Callable[..., Any] = fabrica_tarefa_pre_verificacao
        self.croqui_data: Any = getattr(parent, "croqui_data", None)
        self._worker_pr: TarefaPublicacao | None = None
        self._worker_verificacao_atualizacao: TarefaVerificacaoAtualizacao | None = None
        self._worker_pre_verificacao: TarefaPreVerificacaoPublicacao | None = None
        self._worker_conflito: TarefaResolucaoConflitoPR | None = None
        self._workers_finalizando: set[Any] = set()
        self._recarregar_apos_publicacao: bool = False
        self._disco_pausado: bool = False
        self.progresso_pr: QProgressDialog | None = None
        self._dialogo_sucesso_ativo: DialogoSucessoPR | None = None

    def _tem_worker_ativo(self) -> bool:
        """Retorna True se houver qualquer worker criado, enfileirado pós-salvamento ou em execução."""
        return any(
            w is not None
            for w in (
                self._worker_verificacao_atualizacao,
                self._worker_pre_verificacao,
                self._worker_conflito,
                self._worker_pr,
            )
        )

    def _desanexar_worker(self, attr_nome: str) -> Any:
        """Move o worker concluído para `_workers_finalizando` até `finished`, liberando o slot ativo."""
        worker = getattr(self, attr_nome, None)
        if worker is not None:
            setattr(self, attr_nome, None)
            self._workers_finalizando.add(worker)
        return worker

    def _conectar_limpeza_worker(self, _attr_nome: str, worker: Any) -> None:
        """Garante liberação final da referência em `_workers_finalizando` e `deleteLater()` ao término."""

        def _ao_finalizar() -> None:
            self._workers_finalizando.discard(worker)

        worker.finished.connect(_ao_finalizar)
        worker.finished.connect(worker.deleteLater)

    def pausar_disco_programatico(self) -> None:
        """Pausa operações concorrentes de disco na janela pai (chamado na thread Qt pelo MCP)."""
        if self.parent is not None and hasattr(self.parent, "pausar_operacoes_disco"):
            self.parent.pausar_operacoes_disco()

    def retomar_disco_programatico(self) -> None:
        """Retoma operações de disco pausadas na janela pai (chamado na thread Qt pelo MCP)."""
        if self.parent is not None and hasattr(self.parent, "retomar_operacoes_disco"):
            self.parent.retomar_operacoes_disco()

    def _pausar_disco_parent(self) -> None:
        if not self._disco_pausado:
            self._disco_pausado = True
            self.pausar_disco_programatico()

    def _retomar_disco_parent(self) -> None:
        if self._disco_pausado:
            self._disco_pausado = False
            self.retomar_disco_programatico()

    def _fechar_progresso_pr(self) -> None:
        """Fecha o diálogo de progresso ativo com segurança contra deleção C++ (`WA_DeleteOnClose`)."""
        progresso = self.progresso_pr
        self.progresso_pr = None
        if progresso is None:
            return
        from shiboken6 import Object as ShibokenObject
        from shiboken6 import isValid

        if not isinstance(progresso, ShibokenObject) or isValid(progresso):
            progresso.close()

    def _limpar_slot_worker_falho(self, worker: Any) -> None:
        for attr in (
            "_worker_verificacao_atualizacao",
            "_worker_pre_verificacao",
            "_worker_conflito",
            "_worker_pr",
        ):
            if getattr(self, attr, None) is worker:
                setattr(self, attr, None)

    def _iniciar_tarefa_com_disco_pausado(self, worker: Any) -> None:
        """Pausa operações concorrentes de disco e inicia `worker`, encadeando após salvamento ativo se houver."""
        if (
            not self._disco_pausado
            and self.parent is not None
            and hasattr(type(self.parent), "executar_com_disco_pausado")
        ):
            self._disco_pausado = True

            def _iniciar_ou_limpar() -> None:
                try:
                    worker.start()
                except Exception:
                    self._limpar_slot_worker_falho(worker)
                    self._fechar_progresso_pr()
                    self._disco_pausado = False
                    raise

            self.parent.executar_com_disco_pausado(_iniciar_ou_limpar)
            return

        self._pausar_disco_parent()
        try:
            worker.start()
        except Exception:
            self._limpar_slot_worker_falho(worker)
            self._fechar_progresso_pr()
            self._retomar_disco_parent()
            raise

    def _disparar_recarregamento_parent(self) -> None:
        if self.parent is not None and hasattr(
            self.parent, "_recarregar_apos_sincronizacao_externa"
        ):
            self.parent._recarregar_apos_sincronizacao_externa()

    def _obter_commit_base_sha_workspace(self) -> str | None:
        if self.workspace is not None and hasattr(self.workspace, "obter_commit_base_sha"):
            sha = self.workspace.obter_commit_base_sha()
            if isinstance(sha, str) and sha.strip():
                return sha.strip()
        return None

    def _obter_id_croqui_atual(self) -> str:
        if self.croqui_data and self.croqui_data.get("id"):
            return str(self.croqui_data["id"]).strip()
        if getattr(self.workspace, "caminho_raiz", None):
            return str(self.workspace.caminho_raiz.name).strip()
        return ""

    def _ler_meta_experimental(self) -> dict[str, Any]:
        if not hasattr(self.workspace, "caminho_raiz") or not self.workspace.caminho_raiz:
            return {}
        yaml_meta = self.workspace.caminho_raiz / "croqui_experimental.yaml"
        if yaml_meta.is_file():
            from editor.core.serializacao_util import carregar_yaml

            res = carregar_yaml(yaml_meta.read_text(encoding="utf-8"))
            return res if isinstance(res, dict) else {}
        return {}

    def _salvar_meta_experimental(self, meta: dict[str, Any]) -> None:
        if not hasattr(self.workspace, "caminho_raiz") or not self.workspace.caminho_raiz:
            return
        yaml_meta = self.workspace.caminho_raiz / "croqui_experimental.yaml"
        from editor.core.serializacao_util import escrever_texto_se_modificado, serializar_yaml

        escrever_texto_se_modificado(
            yaml_meta,
            serializar_yaml(meta, incluir_cabecalho_spdx=False),
        )

    def _obter_resumo_arquivos(self) -> list[str]:
        """Retorna a lista de arquivos modificados na pasta database do croqui."""
        if not hasattr(self.workspace, "obter_caminho_database"):
            return []
        caminho_db = self.workspace.obter_caminho_database()
        if not caminho_db or not caminho_db.is_dir():
            return []

        id_croqui = (
            self.croqui_data.get("id")
            if self.croqui_data
            else (
                self.workspace.caminho_raiz.name
                if getattr(self.workspace, "caminho_raiz", None)
                else ""
            )
        )
        if not id_croqui:
            return []

        servico = self.servico_submissao
        if not servico and hasattr(self.storage, "obter_caminho_base_repo"):
            from editor.core.servico_submissao import ServicoSubmissao

            caminho_repo = self.storage.obter_caminho_base_repo()
            servico = ServicoSubmissao(caminho_repo_base=caminho_repo)

        if servico and hasattr(servico, "obter_arquivos_modificados"):
            return servico.obter_arquivos_modificados(caminho_db, id_croqui)

        return []

    def _validar_compilacao_limpa(self) -> bool:
        """Verifica se o croqui compila sem erros ou solicita confirmação para prosseguir com erros."""
        try:
            if hasattr(self.workspace, "processar_renomeacao_e_compilacao"):
                id_atual = self.croqui_data.get("id", "") if self.croqui_data else ""
                resultado_compilacao = self.workspace.processar_renomeacao_e_compilacao(
                    id_atual, id_atual, self.storage
                )
                mensagens = resultado_compilacao[1] if len(resultado_compilacao) > 1 else []
                erros = [m for m in mensagens if eh_linha_de_erro(m)]
                if erros:
                    resposta = confirmar_acao(
                        self.parent,
                        "Erros de Compilação",
                        "O croqui possui erros de compilação:\n\n"
                        + "\n".join(erros[:5])
                        + ("\n..." if len(erros) > 5 else "")
                        + "\n\nDeseja enviar a proposta de mudança mesmo assim para solicitar ajuda ou revisão remota?",
                        botoes=BotaoPadrao.Yes | BotaoPadrao.No,
                        botao_padrao=BotaoPadrao.No,
                    )
                    return bool(resposta == BotaoPadrao.Yes)
            return True
        except Exception as e:
            reportar_erro(
                e,
                etapa="validar_compilacao_publicacao",
                mensagem="Erro inesperado ao validar a compilação do croqui antes da publicação",
            )
            resposta = confirmar_acao(
                self.parent,
                "Aviso de Compilação",
                f"Ocorreu um erro ao validar a compilação do croqui:\n{e}\n\nDeseja prosseguir com o envio mesmo assim?",
                botoes=BotaoPadrao.Yes | BotaoPadrao.No,
                botao_padrao=BotaoPadrao.No,
            )
            return bool(resposta == BotaoPadrao.Yes)

    def iniciar_publicacao(self) -> None:
        """
        Inicia o fluxo de publicação consultando atualizações da loja em `QThread` fora da UI thread,
        mantendo o bloqueio de publicação até a resposta sem congelar a interface gráfica.
        """
        if not self.workspace or not self.auth or self._tem_worker_ativo():
            return

        parent_dialogo = self.parent if isinstance(self.parent, QWidget) else None
        self.progresso_pr = QProgressDialog("Verificando atualizações...", "", 0, 0, parent_dialogo)
        self.progresso_pr.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.progresso_pr.setCancelButton(None)
        self.progresso_pr.setWindowTitle("Verificando Atualizações")
        self.progresso_pr.setWindowModality(Qt.WindowModality.WindowModal)
        self.progresso_pr.show()

        self._worker_verificacao_atualizacao = TarefaVerificacaoAtualizacao(self.servico_loja)
        self._worker_verificacao_atualizacao.concluido.connect(
            self._on_verificacao_atualizacao_concluida
        )
        self._conectar_limpeza_worker(
            "_worker_verificacao_atualizacao", self._worker_verificacao_atualizacao
        )
        self._worker_verificacao_atualizacao.start()

    def _on_verificacao_atualizacao_concluida(self, resultado_update: ResultadoAtualizacao) -> None:
        """Trata o resultado da guarda de atualização na UI thread e continua ou bloqueia o envio."""
        self._fechar_progresso_pr()
        self._desanexar_worker("_worker_verificacao_atualizacao")

        if resultado_update.tem_atualizacao:
            versao_txt = (
                f" (versão {resultado_update.versao_disponivel})"
                if resultado_update.versao_disponivel
                else ""
            )
            resposta = exibir_aviso(
                self.parent,
                "Atualização Necessária",
                f"Existe uma nova versão do Aresta Editor{versao_txt} disponível na Microsoft Store.\n\n"
                "Para manter a integridade do banco de dados, é necessário atualizar o aplicativo antes de publicar alterações.\n\n"
                "Deseja atualizar agora?",
                etapa="guarda_atualizacao_publicacao",
                botoes=BotaoPadrao.Ok | BotaoPadrao.Cancel,
            )
            if resposta == BotaoPadrao.Ok:
                self.servico_loja.solicitar_instalacao_atualizacao(resultado_update)
            return

        if not self.historico.obter_pilha().isClean():
            resposta = confirmar_acao(
                self.parent,
                "Salvar Necessário",
                "Você precisa salvar suas alterações antes de publicar. Deseja salvar agora?",
                botoes=BotaoPadrao.Save | BotaoPadrao.Cancel,
            )
            if resposta == BotaoPadrao.Save:
                self.parent.salvar_croqui(callback_sucesso=self._prosseguir_publicacao)
                return
            else:
                return

        if not self._validar_compilacao_limpa():
            return

        self._prosseguir_publicacao()

    def _prosseguir_publicacao(self) -> None:
        """
        Continua o fluxo após validação de salvamento.
        Verifica estado da PR e sincroniza em `QThread` fora da UI thread antes de enviar.
        """
        meta = self._ler_meta_experimental()
        pr_branch = meta.get("pull_request_branch")
        pr_url = str(meta.get("pull_request_url") or "").strip()

        if isinstance(pr_branch, str) and pr_branch.strip():
            self._iniciar_pre_verificacao_pr(pr_branch.strip(), pr_url)
            return

        self._abrir_dialogo_nova_pr()

    def _abrir_dialogo_nova_pr(self) -> None:
        """Exibe o diálogo de metadados para abertura de uma nova Pull Request."""
        titulo_sugerido = ""
        if self.croqui_data:
            titulo_sugerido = self.croqui_data.get("nome") or self.croqui_data.get("id", "")
        if not titulo_sugerido and getattr(self.workspace, "caminho_raiz", None):
            titulo_sugerido = self.workspace.caminho_raiz.name
        resumo_arquivos = self._obter_resumo_arquivos()
        fabrica_ia = self.criar_fabrica_gerador_ia_pr(
            resumo_arquivos=resumo_arquivos,
            titulo_padrao=titulo_sugerido,
        )
        kwargs_dialogo: dict[str, Any] = {
            "titulo_padrao": titulo_sugerido,
            "resumo_arquivos": resumo_arquivos,
            "parent": self.parent,
        }
        if self._habilitar_acp:
            kwargs_dialogo["habilitar_ia"] = True
        if fabrica_ia is not None:
            kwargs_dialogo["fabrica_gerador_ia"] = fabrica_ia
        dialogo = PublishDialog(**kwargs_dialogo)
        if dialogo.exec() == 1:  # QDialog.DialogCode.Accepted
            dados_pr = dialogo.obter_dados()
            self._iniciar_worker(dados_pr=dados_pr, modo_atualizacao=False)

    def _iniciar_pre_verificacao_pr(self, pr_branch: str, pr_url: str) -> None:
        """Executa verificação da PR aberta e sincronização remota em `QThread` com autosave pausado."""
        if self._tem_worker_ativo():
            return
        id_croqui = self._obter_id_croqui_atual()
        caminho_db = (
            self.workspace.obter_caminho_database()
            if hasattr(self.workspace, "obter_caminho_database")
            else None
        )
        sessao = self.auth.obter_sessao() if hasattr(self.auth, "obter_sessao") else None
        servico = self._obter_servico_submissao_efetivo()

        self.progresso_pr = QProgressDialog(
            "Verificando estado da Pull Request...", "", 0, 0, self.parent
        )
        self.progresso_pr.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.progresso_pr.setCancelButton(None)
        self.progresso_pr.setWindowTitle("Verificando Pull Request")
        self.progresso_pr.setWindowModality(Qt.WindowModality.WindowModal)
        self.progresso_pr.show()

        self._worker_pre_verificacao = self._fabrica_tarefa_pre_verificacao(
            verificador_pr_aberta=self._verificador_pr_aberta,
            servico_submissao=servico,
            id_croqui=id_croqui,
            pr_branch=pr_branch,
            pr_url=pr_url,
            caminho_database_croqui=caminho_db,
            sessao=sessao,
            commit_base_sha=self._obter_commit_base_sha_workspace(),
        )
        self._worker_pre_verificacao.concluido.connect(self._on_pre_verificacao_concluida)
        self._worker_pre_verificacao.erro.connect(self._on_pre_verificacao_erro)
        self._conectar_limpeza_worker("_worker_pre_verificacao", self._worker_pre_verificacao)
        self._iniciar_tarefa_com_disco_pausado(self._worker_pre_verificacao)

    def _on_pre_verificacao_erro(self, erro: str) -> None:
        """Aborta publicação quando a verificação ou sincronização pré-publicação falhar."""
        self._fechar_progresso_pr()
        self._desanexar_worker("_worker_pre_verificacao")
        self._desanexar_worker("_worker_conflito")
        self._retomar_disco_parent()
        exibir_erro(
            self.parent,
            "Erro na Sincronização",
            f"Não foi possível verificar ou sincronizar a Pull Request antes do envio:\n{erro}",
            etapa="pre_verificacao_publicacao_ui",
            erro=erro,
            ja_reportado=True,
        )

    def _on_pre_verificacao_concluida(self, resultado: ResultadoPreVerificacaoBackground) -> None:
        """Processa o resultado da pré-verificação assíncrona na thread Qt."""
        self._fechar_progresso_pr()
        self._desanexar_worker("_worker_pre_verificacao")

        if not resultado.pr_aberto:
            self._retomar_disco_parent()
            meta = self._ler_meta_experimental()
            meta.pop("pull_request_branch", None)
            meta.pop("pull_request_url", None)
            meta.pop("pull_request_fork_owner", None)
            self._salvar_meta_experimental(meta)
            self._abrir_dialogo_nova_pr()
            return

        res_sync = resultado.resultado_sync
        if res_sync is not None:
            if res_sync.status == StatusSincronizacao.SCHEMA_INCOMPATIVEL:
                self._retomar_disco_parent()
                exibir_aviso(
                    self.parent,
                    "Atualização Necessária",
                    res_sync.mensagem,
                    etapa="publicacao_schema_incompativel",
                )
                return

            if res_sync.status == StatusSincronizacao.CONFLITO:
                self._retomar_disco_parent()
                from editor.views.dialogos.dialogo_conflito_sincronizacao import (
                    DecisaoConflito,
                    DialogoConflitoSincronizacao,
                )

                id_croqui = self._obter_id_croqui_atual()
                dialogo = DialogoConflitoSincronizacao(
                    id_croqui=id_croqui,
                    nome_branch=resultado.pr_branch,
                    arquivos_conflito=res_sync.arquivos_conflito,
                    parent=self.parent,
                )
                if dialogo.exec() == QDialog.DialogCode.Accepted:
                    decisao = dialogo.obter_decisao()
                    if decisao in (DecisaoConflito.MANTER_LOCAL, DecisaoConflito.USAR_REMOTO):
                        self._iniciar_resolucao_conflito_pre_publicacao(
                            id_croqui=id_croqui,
                            pr_branch=resultado.pr_branch,
                            manter_local=(decisao == DecisaoConflito.MANTER_LOCAL),
                        )
                return

        houve_mesclagem = res_sync is not None and res_sync.status == StatusSincronizacao.MESCLADO
        self._iniciar_worker(
            dados_pr=None,
            modo_atualizacao=True,
            recarregar_ao_final=houve_mesclagem,
        )

    def _iniciar_resolucao_conflito_pre_publicacao(
        self,
        *,
        id_croqui: str,
        pr_branch: str,
        manter_local: bool,
    ) -> None:
        """Executa resolução explícita de conflito em `QThread` antes de atualizar a PR."""
        if self._tem_worker_ativo():
            return
        servico = self._obter_servico_submissao_efetivo()
        caminho_db = self.workspace.obter_caminho_database()
        assert servico is not None and caminho_db is not None
        sessao = self.auth.obter_sessao() if hasattr(self.auth, "obter_sessao") else None

        self.progresso_pr = QProgressDialog(
            "Resolvendo conflitos da Pull Request...", "", 0, 0, self.parent
        )
        self.progresso_pr.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.progresso_pr.setCancelButton(None)
        self.progresso_pr.setWindowTitle("Resolvendo Conflitos")
        self.progresso_pr.setWindowModality(Qt.WindowModality.WindowModal)
        self.progresso_pr.show()

        self._worker_conflito = TarefaResolucaoConflitoPR(
            servico_submissao=servico,
            id_croqui=id_croqui,
            nome_branch=pr_branch,
            caminho_database_croqui=caminho_db,
            manter_local=manter_local,
            sessao=sessao,
            commit_base_sha=self._obter_commit_base_sha_workspace(),
        )
        self._worker_conflito.sucesso.connect(self._on_conflito_resolvido_pre_publicacao)
        self._worker_conflito.erro.connect(self._on_pre_verificacao_erro)
        self._conectar_limpeza_worker("_worker_conflito", self._worker_conflito)
        self._iniciar_tarefa_com_disco_pausado(self._worker_conflito)

    def _on_conflito_resolvido_pre_publicacao(self, _resultado: Any) -> None:
        self._fechar_progresso_pr()
        self._desanexar_worker("_worker_conflito")
        self._iniciar_worker(dados_pr=None, modo_atualizacao=True, recarregar_ao_final=True)

    def criar_fabrica_gerador_ia_pr(
        self,
        *,
        resumo_arquivos: Sequence[str],
        titulo_padrao: str,
    ) -> Callable[[], Any] | None:
        """
        Constrói a fábrica sob demanda de `WorkerGeracaoResumoPr` caso ACP esteja habilitado
        e exista um `GerenciadorAgenteIa` disponível no controlador ou na janela pai.
        """
        if not self._habilitar_acp:
            return None

        from editor.ia.gerenciador_agente_ia import GerenciadorAgenteIa

        gerenciador = self.gerenciador_agente_ia
        if gerenciador is None and self.parent is not None:
            cand = getattr(self.parent, "gerenciador_agente_ia", None)
            if isinstance(cand, GerenciadorAgenteIa):
                gerenciador = cand
        if gerenciador is None or not hasattr(self.workspace, "obter_caminho_database"):
            return None

        caminho_db_atual = Path(self.workspace.obter_caminho_database())
        id_croqui = (
            str(self.croqui_data.get("id") or "")
            if self.croqui_data
            else (
                self.workspace.caminho_raiz.name
                if getattr(self.workspace, "caminho_raiz", None)
                else ""
            )
        )
        base_repo = (
            self.storage.obter_caminho_base_repo()
            if self.storage is not None and hasattr(self.storage, "obter_caminho_base_repo")
            else None
        )
        cand_base = (
            base_repo / "database" / id_croqui
            if isinstance(base_repo, Path) and id_croqui
            else None
        )
        caminho_db_base = cand_base if cand_base is not None and cand_base.is_dir() else None

        historico_comandos: list[str] = []
        if self.historico is not None and hasattr(self.historico, "obter_pilha"):
            pilha = self.historico.obter_pilha()
            indice_atual = int(pilha.index())
            for idx in range(max(0, indice_atual - 20), indice_atual):
                cmd = pilha.command(idx)
                texto_cmd = str(cmd.text()).strip() if cmd is not None else ""
                if texto_cmd:
                    historico_comandos.append(texto_cmd)

        arquivos_lista = list(resumo_arquivos)

        return lambda: gerenciador.criar_gerador_resumo_pr(
            caminho_db_atual=caminho_db_atual,
            caminho_db_base=caminho_db_base,
            arquivos_modificados=arquivos_lista,
            titulo_padrao=titulo_padrao,
            historico_comandos=historico_comandos,
        )

    def _iniciar_worker(
        self,
        dados_pr: dict[str, Any] | None,
        modo_atualizacao: bool,
        recarregar_ao_final: bool = False,
    ) -> None:
        """
        Configura e inicia a tarefa de background para publicação com autosave pausado.
        """
        if self._tem_worker_ativo():
            return
        texto = "Atualizando Pull Request..." if modo_atualizacao else "Iniciando publicação..."
        self._recarregar_apos_publicacao = recarregar_ao_final

        # A janela de progresso fica amarrada ao parent para exibição modal (sem botão Cancelar sem ação)
        self.progresso_pr = QProgressDialog(texto, "", 0, 100, self.parent)
        self.progresso_pr.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.progresso_pr.setCancelButton(None)
        self.progresso_pr.setWindowTitle("Enviando Sugestão")
        self.progresso_pr.setWindowModality(Qt.WindowModality.WindowModal)
        self.progresso_pr.setAutoClose(True)
        self.progresso_pr.show()

        id_croqui = self._obter_id_croqui_atual()
        meta = self._ler_meta_experimental()

        token = None
        sessao = None
        if hasattr(self.auth, "obter_sessao"):
            sessao = self.auth.obter_sessao()
            token = sessao.jwt_supabase if sessao else None
        elif hasattr(self.auth, "recuperar_token"):
            token = self.auth.recuperar_token()

        self._worker_pr = self._fabrica_tarefa_publicacao(
            token=token,
            sessao=sessao,
            storage=self.storage,
            caminho_database_croqui=self.workspace.obter_caminho_database()
            if hasattr(self.workspace, "obter_caminho_database")
            else None,
            id_croqui=id_croqui,
            dados_pr=dados_pr,
            modo_atualizacao=modo_atualizacao,
            pr_branch=meta.get("pull_request_branch"),
            servico_submissao=self.servico_submissao,
            commit_base_sha=self._obter_commit_base_sha_workspace(),
        )

        self._worker_pr.status.connect(self.progresso_pr.setLabelText)
        self._worker_pr.progresso.connect(self.progresso_pr.setValue)
        self._worker_pr.sucesso.connect(self._on_sucesso)
        self._worker_pr.aviso.connect(self._on_aviso)
        self._worker_pr.erro.connect(self._on_erro)
        self._conectar_limpeza_worker("_worker_pr", self._worker_pr)

        self._iniciar_tarefa_com_disco_pausado(self._worker_pr)

    def _on_aviso(self, mensagem: str) -> None:
        """Callback acionado quando não há alterações para enviar."""
        self._fechar_progresso_pr()
        self._desanexar_worker("_worker_pr")

        if self._recarregar_apos_publicacao:
            self._recarregar_apos_publicacao = False
            self._disparar_recarregamento_parent()
        self._retomar_disco_parent()

        meta = self._ler_meta_experimental()
        pr_url = meta.get("pull_request_url")

        if pr_url:
            dialogo = DialogoSucessoPR(
                pr_url, self.parent, titulo="Tudo Atualizado", mensagem_personalizada=mensagem
            )
            dialogo.exec()
        else:
            exibir_informacao(
                self.parent, "Tudo Atualizado", mensagem, etapa="publicacao_tudo_atualizado"
            )

    def _on_sucesso(self, pr_url: str, pr_branch: str, pr_owner: str) -> None:
        """Callback acionado pelo sucesso do worker."""
        self._fechar_progresso_pr()
        worker_concluido = self._desanexar_worker("_worker_pr")

        meta = self._ler_meta_experimental()
        if pr_url and pr_url != "atualizado":
            meta["pull_request_url"] = pr_url
        if pr_branch:
            meta["pull_request_branch"] = pr_branch
        if pr_owner:
            meta["pull_request_fork_owner"] = pr_owner
        sha_base_novo = getattr(worker_concluido, "commit_base_sha_atualizado", None)
        if isinstance(sha_base_novo, str) and sha_base_novo.strip():
            meta["commit_base_sha"] = sha_base_novo.strip()
        self._salvar_meta_experimental(meta)

        houve_auto_merge = bool(getattr(worker_concluido, "houve_auto_merge", False))
        precisa_recarregar = self._recarregar_apos_publicacao or houve_auto_merge
        self._recarregar_apos_publicacao = False
        if precisa_recarregar:
            self._disparar_recarregamento_parent()
        self._retomar_disco_parent()

        url_final = meta.get("pull_request_url", pr_url if pr_url != "atualizado" else "")
        mensagem = (
            "Proposta de mudança publicada com sucesso!"
            if pr_url and pr_url != "atualizado"
            else "Proposta de mudança atualizada com sucesso!"
        )

        dialogo = DialogoSucessoPR(
            url_final, self.parent, titulo="Sucesso", mensagem_personalizada=mensagem
        )
        dialogo.exec()

    def _on_erro(self, erro: str) -> None:
        """Callback acionado por falha no worker."""
        self._fechar_progresso_pr()
        self._desanexar_worker("_worker_pr")
        precisa_recarregar = self._recarregar_apos_publicacao
        self._recarregar_apos_publicacao = False
        if precisa_recarregar:
            self._disparar_recarregamento_parent()
        self._retomar_disco_parent()
        if "sessão expirada" in erro.lower() or "sessao expirada" in erro.lower():
            exibir_aviso(
                self.parent,
                "Sessão Expirada",
                "Sua sessão de login expirou.\n\nPor favor, salve suas alterações locais e faça login novamente no aplicativo para enviar sua proposta de mudança.",
                etapa="publicacao_sessao_expirada",
            )
        else:
            exibir_erro(
                self.parent,
                "Erro na Publicação",
                f"Falha ao enviar proposta de mudança:\n{erro}",
                etapa="publicacao_pr_ui",
                erro=erro,
            )

    def _obter_servico_submissao_efetivo(self) -> ServicoSubmissao | None:
        if self.servico_submissao is not None:
            return self.servico_submissao
        if self.storage is not None and hasattr(self.storage, "obter_caminho_base_repo"):
            return ServicoSubmissao(caminho_repo_base=self.storage.obter_caminho_base_repo())
        return None

    def _resolver_id_croqui_programatico(self) -> str:
        if self.croqui_data and self.croqui_data.get("id"):
            return str(self.croqui_data["id"]).strip()
        return str(self.workspace.obter_id_croqui_atual()).strip()

    def _resolver_titulo_padrao(self, id_croqui: str) -> str:
        nome = str(self.croqui_data.get("nome") or "").strip() if self.croqui_data else ""
        return f"Croqui: {nome or id_croqui}"

    def preparar_publicacao_programatica(
        self,
        *,
        titulo: str = "",
        descricao: str = "",
        salvar_antes: bool = True,
        permitir_com_erros_compilacao: bool = False,
        callback_salvar: Callable[[], dict[str, Any]] | None = None,
    ) -> PreparacaoPublicacaoProgramatica:
        """
        Executa validações rápidas na thread Qt para criação/atualização de PR via MCP,
        sem abrir diálogos modais bloqueantes.
        """
        if not self.workspace or not self.workspace.can_publish_pr():
            raise ValueError(
                "A criação de Pull Request via MCP está disponível apenas no modo padrão desktop "
                "(ExperimentalWorkspace). No modo local ou headless, utilize git/gh diretamente."
            )

        resultado_update = self.servico_loja.verificar_atualizacoes_disponiveis()
        if resultado_update.tem_atualizacao:
            versao_txt = (
                f" (versão {resultado_update.versao_disponivel})"
                if resultado_update.versao_disponivel
                else ""
            )
            raise RuntimeError(
                f"Existe uma nova versão do Aresta Editor{versao_txt} disponível na loja. "
                "Atualize o aplicativo antes de publicar alterações."
            )

        sessao = self.auth.obter_sessao() if hasattr(self.auth, "obter_sessao") else None
        if sessao is None or not str(sessao.jwt_supabase or "").strip():
            raise RuntimeError(
                "Autenticação necessária: faça login no Aresta Editor antes de publicar uma Pull Request."
            )

        mensagens: list[str] | None = None
        pilha = (
            self.historico.obter_pilha()
            if self.historico is not None and hasattr(self.historico, "obter_pilha")
            else self.historico
        )
        if pilha is not None and not pilha.isClean():
            if not salvar_antes:
                raise ValueError(
                    "Existem alterações não salvas no croqui. Salve antes com 'aresta_salvar' "
                    "ou informe salvar_antes=True."
                )
            if callback_salvar is not None:
                res_salvar = callback_salvar()
                mensagens = list(res_salvar.get("mensagens") or [])

        id_croqui = self._resolver_id_croqui_programatico()
        if mensagens is None:
            try:
                resultado_comp = self.workspace.processar_renomeacao_e_compilacao(
                    id_croqui, id_croqui, self.storage
                )
                mensagens = list(resultado_comp[1]) if len(resultado_comp) > 1 else []
            except Exception as exc:
                reportar_erro(
                    exc,
                    etapa="validar_compilacao_programatica_pr",
                    id_croqui=id_croqui,
                    mensagem="Erro ao validar compilação do croqui para publicação programática",
                )
                mensagens = [f"ERRO ao validar compilação do croqui: {exc}"]

        erros_compilacao = [m for m in mensagens if eh_linha_de_erro(m)]
        if erros_compilacao and not permitir_com_erros_compilacao:
            resumo_erros = "\n".join(erros_compilacao[:10])
            raise ValueError(
                "O croqui possui erros de compilação:\n"
                f"{resumo_erros}\n\n"
                "Corrija os erros antes de abrir a Pull Request ou confirme explicitamente "
                "passando permitir_com_erros_compilacao=True para enviar para revisão remota."
            )

        meta = self._ler_meta_experimental()
        caminho_db = Path(self.workspace.obter_caminho_database())
        arquivos_modificados = self._obter_resumo_arquivos()

        return PreparacaoPublicacaoProgramatica(
            id_croqui=id_croqui,
            caminho_database=caminho_db,
            titulo=titulo.strip() or self._resolver_titulo_padrao(id_croqui),
            descricao=descricao.strip() or "Alterações enviadas via Aresta Editor",
            sessao=sessao,
            arquivos_modificados=arquivos_modificados,
            erros_compilacao=erros_compilacao,
            pr_branch_registrada=str(meta.get("pull_request_branch") or "").strip(),
            pr_url_registrada=str(meta.get("pull_request_url") or "").strip(),
        )

    def sincronizar_e_verificar_pr_programatica(
        self,
        prep: PreparacaoPublicacaoProgramatica,
        *,
        dry_run: bool = False,
    ) -> ResultadoPreVerificacaoPR:
        """
        Verifica fora da UI thread se a PR registrada ainda está aberta e sincroniza
        commits remotos antes do envio (retornando conflito estruturado sem diálogo modal).
        """
        pr_aberto = False
        if prep.pr_branch_registrada:
            pr_aberto = (
                self._verificador_pr_aberta(prep.pr_url_registrada)
                if prep.pr_url_registrada
                else True
            )

        if dry_run:
            return ResultadoPreVerificacaoPR(
                modo_atualizacao=pr_aberto,
                pr_branch=prep.pr_branch_registrada if pr_aberto else None,
                pr_url=prep.pr_url_registrada if pr_aberto else None,
            )

        from PySide6.QtCore import QCoreApplication, QThread

        app = QCoreApplication.instance()
        na_thread_qt = app is not None and QThread.currentThread() == app.thread()
        if na_thread_qt:
            self.pausar_disco_programatico()
        try:
            if pr_aberto:
                servico = self._obter_servico_submissao_efetivo()
                houve_mesclagem_sync = False
                if servico is not None:
                    try:
                        res_sync = servico.sincronizar_pr_remota(
                            id_croqui=prep.id_croqui,
                            nome_branch=prep.pr_branch_registrada,
                            caminho_database_croqui=prep.caminho_database,
                            sessao=prep.sessao,
                            commit_base_sha=self._obter_commit_base_sha_workspace(),
                        )
                    except Exception as exc:
                        capturar_falha_submissao(
                            erro=exc,
                            id_croqui=prep.id_croqui,
                            etapa="sincronizacao_pre_publicacao_mcp",
                            categoria="git_proxy",
                            contexto_extra={"branch": prep.pr_branch_registrada},
                        )
                        raise
                    if res_sync.status == StatusSincronizacao.SCHEMA_INCOMPATIVEL:
                        raise RuntimeError(res_sync.mensagem)
                    if res_sync.status == StatusSincronizacao.CONFLITO:
                        return ResultadoPreVerificacaoPR(
                            modo_atualizacao=True,
                            pr_branch=prep.pr_branch_registrada,
                            pr_url=prep.pr_url_registrada or None,
                            conflito=True,
                            arquivos_conflito=list(res_sync.arquivos_conflito),
                            mensagem_conflito=res_sync.mensagem,
                        )
                    houve_mesclagem_sync = res_sync.status == StatusSincronizacao.MESCLADO
                return ResultadoPreVerificacaoPR(
                    modo_atualizacao=True,
                    pr_branch=prep.pr_branch_registrada,
                    pr_url=prep.pr_url_registrada or None,
                    houve_mesclagem_sync=houve_mesclagem_sync,
                )

            if prep.pr_branch_registrada:
                meta = self._ler_meta_experimental()
                meta.pop("pull_request_branch", None)
                meta.pop("pull_request_url", None)
                meta.pop("pull_request_fork_owner", None)
                self._salvar_meta_experimental(meta)

            return ResultadoPreVerificacaoPR(modo_atualizacao=False)
        finally:
            if na_thread_qt:
                self.retomar_disco_programatico()

    def _exibir_dialogo_sucesso_nao_modal(self, pr_url: str, *, titulo: str, mensagem: str) -> None:
        dialogo = DialogoSucessoPR(
            pr_url,
            self.parent,
            titulo=titulo,
            mensagem_personalizada=mensagem,
        )
        dialogo.setModal(False)
        self._dialogo_sucesso_ativo = dialogo
        dialogo.finished.connect(lambda _code: setattr(self, "_dialogo_sucesso_ativo", None))
        dialogo.show()
        dialogo.raise_()

    def disparar_publicacao_programatica(
        self,
        prep: PreparacaoPublicacaoProgramatica,
        pre_verificacao: ResultadoPreVerificacaoPR,
    ) -> Future[dict[str, Any]]:
        """
        Inicia `TarefaPublicacao` (`QThread`) na thread Qt com autosave pausado, progresso visível
        na GUI e `DialogoSucessoPR` não-modal ao final, retornando um `Future` resolvido ao término.
        """
        if self._tem_worker_ativo():
            raise RuntimeError(
                "Já existe uma publicação ou verificação de Pull Request em andamento."
            )

        futuro: Future[dict[str, Any]] = Future()
        texto = (
            "Atualizando Pull Request..."
            if pre_verificacao.modo_atualizacao
            else "Iniciando publicação..."
        )
        self.progresso_pr = QProgressDialog(texto, "", 0, 100, self.parent)
        self.progresso_pr.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.progresso_pr.setCancelButton(None)
        self.progresso_pr.setWindowTitle("Enviando Sugestão")
        self.progresso_pr.setWindowModality(Qt.WindowModality.NonModal)
        self.progresso_pr.setAutoClose(True)
        self.progresso_pr.show()

        self._worker_pr = self._fabrica_tarefa_publicacao(
            sessao=prep.sessao,
            storage=self.storage,
            caminho_database_croqui=prep.caminho_database,
            id_croqui=prep.id_croqui,
            dados_pr={"titulo": prep.titulo, "descricao": prep.descricao},
            modo_atualizacao=pre_verificacao.modo_atualizacao,
            pr_branch=pre_verificacao.pr_branch,
            servico_submissao=self.servico_submissao,
            commit_base_sha=self._obter_commit_base_sha_workspace(),
        )

        def _ao_sucesso(pr_url: str, pr_branch: str, pr_owner: str) -> None:
            try:
                self._fechar_progresso_pr()
                worker_concluido = self._desanexar_worker("_worker_pr")
                meta = self._ler_meta_experimental()
                if pr_url and pr_url != "atualizado":
                    meta["pull_request_url"] = pr_url
                if pr_branch:
                    meta["pull_request_branch"] = pr_branch
                if pr_owner:
                    meta["pull_request_fork_owner"] = pr_owner
                sha_base_novo = getattr(worker_concluido, "commit_base_sha_atualizado", None)
                if isinstance(sha_base_novo, str) and sha_base_novo.strip():
                    meta["commit_base_sha"] = sha_base_novo.strip()
                self._salvar_meta_experimental(meta)

                houve_auto_merge = bool(getattr(worker_concluido, "houve_auto_merge", False))
                if houve_auto_merge or pre_verificacao.houve_mesclagem_sync:
                    self._disparar_recarregamento_parent()
                self._retomar_disco_parent()

                if self.parent is not None and hasattr(
                    self.parent, "atualizar_estado_sincronizacao"
                ):
                    self.parent.atualizar_estado_sincronizacao()

                url_final = str(
                    meta.get("pull_request_url") or (pr_url if pr_url != "atualizado" else "")
                )
                modo = "atualizada" if pre_verificacao.modo_atualizacao else "criada"
                mensagem = (
                    "Proposta de mudança atualizada com sucesso!"
                    if pre_verificacao.modo_atualizacao
                    else "Proposta de mudança publicada com sucesso!"
                )
                self._exibir_dialogo_sucesso_nao_modal(
                    url_final, titulo="Sucesso", mensagem=mensagem
                )
                if not futuro.done():
                    futuro.set_result(
                        {
                            "status": "ok",
                            "modo": modo,
                            "id_croqui": prep.id_croqui,
                            "pr_number": extrair_numero_pr(url_final),
                            "pr_url": url_final,
                            "nome_branch": pr_branch,
                            "arquivos_modificados": list(prep.arquivos_modificados),
                            "mensagem": mensagem,
                            "houve_auto_merge": houve_auto_merge,
                        }
                    )
            except Exception as exc:
                self._retomar_disco_parent()
                if not futuro.done():
                    futuro.set_exception(exc)

        def _ao_aviso(mensagem: str) -> None:
            try:
                self._fechar_progresso_pr()
                self._desanexar_worker("_worker_pr")
                if pre_verificacao.houve_mesclagem_sync:
                    self._disparar_recarregamento_parent()
                self._retomar_disco_parent()
                meta = self._ler_meta_experimental()
                url_pr = str(meta.get("pull_request_url") or "")
                branch_pr = str(meta.get("pull_request_branch") or pre_verificacao.pr_branch or "")
                if url_pr:
                    self._exibir_dialogo_sucesso_nao_modal(
                        url_pr, titulo="Tudo Atualizado", mensagem=mensagem
                    )
                if not futuro.done():
                    futuro.set_result(
                        {
                            "status": "sem_alteracoes",
                            "modo": "sem_alteracoes",
                            "id_croqui": prep.id_croqui,
                            "pr_number": extrair_numero_pr(url_pr),
                            "pr_url": url_pr or None,
                            "nome_branch": branch_pr,
                            "arquivos_modificados": [],
                            "mensagem": mensagem,
                        }
                    )
            except Exception as exc:
                self._retomar_disco_parent()
                if not futuro.done():
                    futuro.set_exception(exc)

        def _ao_erro(erro: str) -> None:
            self._fechar_progresso_pr()
            self._desanexar_worker("_worker_pr")
            if pre_verificacao.houve_mesclagem_sync:
                self._disparar_recarregamento_parent()
            self._retomar_disco_parent()
            if self.parent is not None and hasattr(self.parent, "exibir_notificacao"):
                self.parent.exibir_notificacao(f"Falha ao enviar Pull Request: {erro}")
            if not futuro.done():
                futuro.set_exception(RuntimeError(erro))

        self._worker_pr.status.connect(self.progresso_pr.setLabelText)
        self._worker_pr.progresso.connect(self.progresso_pr.setValue)
        self._worker_pr.sucesso.connect(_ao_sucesso)
        self._worker_pr.aviso.connect(_ao_aviso)
        self._worker_pr.erro.connect(_ao_erro)
        self._conectar_limpeza_worker("_worker_pr", self._worker_pr)
        self._iniciar_tarefa_com_disco_pausado(self._worker_pr)
        return futuro
