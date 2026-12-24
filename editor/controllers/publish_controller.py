# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from collections.abc import Callable, Sequence
from concurrent.futures import Future
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import requests
from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices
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
from editor.core.worker import TarefaPublicacao
from editor.plataforma import AdaptadorPlataforma, obter_adaptador_plataforma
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


def extrair_numero_pr(pr_url: str | None) -> int | None:
    """Extrai o número inteiro da Pull Request a partir de uma URL contendo `/pull/<n>`."""
    if not pr_url:
        return None
    partes = pr_url.rstrip("/").split("/")
    if "pull" in partes and partes[-1].isdigit():
        return int(partes[-1])
    return None


def _verificar_pr_aberta_no_github(pr_url: str) -> bool:
    """Consulta a API pública do GitHub para checar se a PR vinculada ainda está aberta."""
    pr_number = extrair_numero_pr(pr_url)
    if pr_number is None:
        return True
    try:
        resp = requests.get(
            f"https://api.github.com/repos/aresta-climb/aresta_db/pulls/{pr_number}",
            headers={"User-Agent": "Aresta-Editor"},
            timeout=5,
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
        QDesktopServices.openUrl(QUrl(self.pr_url))
        self.accept()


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
        self.croqui_data: Any = getattr(parent, "croqui_data", None)
        self._worker_pr: TarefaPublicacao | None = None
        self.progresso_pr: QProgressDialog | None = None
        self._dialogo_sucesso_ativo: DialogoSucessoPR | None = None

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
        Inicia o fluxo de publicação.
        Valida a versão da Store, autenticação, compilação e modificações não salvas antes de prosseguir.
        """
        if not self.workspace or not self.auth:
            return

        # Guarda de Publicação: Valida se há atualização na Microsoft Store
        resultado_update = self.servico_loja.verificar_atualizacoes_disponiveis()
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
        Verifica a existência de PR e exibe diálogo se necessário.
        """
        meta = self._ler_meta_experimental()
        pr_branch = meta.get("pull_request_branch")
        pr_url = meta.get("pull_request_url")

        pr_aberto = False
        if pr_branch:
            pr_aberto = self._verificador_pr_aberta(pr_url) if pr_url else True

        if pr_aberto and isinstance(pr_branch, str):
            if not self._sincronizar_pre_publicacao(pr_branch):
                return
            # Fluxo Silencioso de Atualização
            self._iniciar_worker(dados_pr=None, modo_atualizacao=True)
        else:
            if pr_branch:
                # O PR foi fechado/merged. Limpar os dados antigos do meta
                meta.pop("pull_request_branch", None)
                meta.pop("pull_request_url", None)
                meta.pop("pull_request_fork_owner", None)
                self._salvar_meta_experimental(meta)

            # Fluxo Novo PR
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

    def _sincronizar_pre_publicacao(self, pr_branch: str) -> bool:
        """
        Executa a verificação e reconciliação remota da branch da PR antes de enviar novas atualizações.
        Retorna True para prosseguir com a publicação, ou False caso o usuário cancele a resolução de conflito.
        """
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
            return True

        servico = self._obter_servico_submissao_efetivo()

        if not servico:
            return True

        caminho_db = (
            self.workspace.obter_caminho_database()
            if hasattr(self.workspace, "obter_caminho_database")
            else None
        )
        if not caminho_db:
            return True

        sessao = self.auth.obter_sessao() if hasattr(self.auth, "obter_sessao") else None

        try:
            from editor.core.servico_submissao import StatusSincronizacao

            resultado = servico.sincronizar_pr_remota(
                id_croqui=id_croqui,
                nome_branch=pr_branch,
                caminho_database_croqui=caminho_db,
                sessao=sessao,
            )
            if resultado.status == StatusSincronizacao.CONFLITO:
                from editor.views.dialogos.dialogo_conflito_sincronizacao import (
                    DecisaoConflito,
                    DialogoConflitoSincronizacao,
                )

                dialogo = DialogoConflitoSincronizacao(
                    id_croqui=id_croqui,
                    nome_branch=pr_branch,
                    arquivos_conflito=resultado.arquivos_conflito,
                    parent=self.parent,
                )
                if dialogo.exec() == QDialog.DialogCode.Accepted:
                    decisao = dialogo.obter_decisao()
                    if decisao in (DecisaoConflito.MANTER_LOCAL, DecisaoConflito.USAR_REMOTO):
                        manter_local = decisao == DecisaoConflito.MANTER_LOCAL
                        servico.resolver_conflito_pr(
                            id_croqui=id_croqui,
                            nome_branch=pr_branch,
                            caminho_database_croqui=caminho_db,
                            manter_local=manter_local,
                            sessao=sessao,
                        )
                        return True
                return False
        except Exception as e:
            reportar_erro(
                e,
                etapa="verificar_novidades_remotas_pr",
                mensagem="Não foi possível verificar novidades remotas antes da publicação",
            )

        return True

    def _iniciar_worker(self, dados_pr: dict[str, Any] | None, modo_atualizacao: bool) -> None:
        """
        Configura e inicia a tarefa de background para publicação.
        """
        texto = "Atualizando Pull Request..." if modo_atualizacao else "Iniciando publicação..."

        # A janela de progresso fica amarrada ao parent para exibição modal
        self.progresso_pr = QProgressDialog(texto, "Cancelar", 0, 100, self.parent)
        self.progresso_pr.setWindowTitle("Enviando Sugestão")
        self.progresso_pr.setWindowModality(Qt.WindowModality.WindowModal)
        self.progresso_pr.setAutoClose(True)
        self.progresso_pr.show()

        id_croqui = (
            self.croqui_data.get("id")
            if self.croqui_data
            else (
                self.workspace.caminho_raiz.name
                if getattr(self.workspace, "caminho_raiz", None)
                else ""
            )
        )
        meta = self._ler_meta_experimental()

        token = None
        sessao = None
        if hasattr(self.auth, "obter_sessao"):
            sessao = self.auth.obter_sessao()
            token = sessao.jwt_supabase if sessao else None
        elif hasattr(self.auth, "recuperar_token"):
            token = self.auth.recuperar_token()

        self._worker_pr = TarefaPublicacao(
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
        )

        self._worker_pr.status.connect(self.progresso_pr.setLabelText)
        self._worker_pr.progresso.connect(self.progresso_pr.setValue)
        self._worker_pr.sucesso.connect(self._on_sucesso)
        self._worker_pr.aviso.connect(self._on_aviso)
        self._worker_pr.erro.connect(self._on_erro)

        self._worker_pr.start()

    def _on_aviso(self, mensagem: str) -> None:
        """Callback acionado quando não há alterações para enviar."""
        if self.progresso_pr:
            self.progresso_pr.close()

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
        if self.progresso_pr:
            self.progresso_pr.close()

        meta = self._ler_meta_experimental()
        if pr_url and pr_url != "atualizado":
            meta["pull_request_url"] = pr_url
        if pr_branch:
            meta["pull_request_branch"] = pr_branch
        if pr_owner:
            meta["pull_request_fork_owner"] = pr_owner
        self._salvar_meta_experimental(meta)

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
        if self.progresso_pr:
            self.progresso_pr.close()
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

        if pr_aberto:
            servico = self._obter_servico_submissao_efetivo()
            if servico is not None:
                try:
                    res_sync = servico.sincronizar_pr_remota(
                        id_croqui=prep.id_croqui,
                        nome_branch=prep.pr_branch_registrada,
                        caminho_database_croqui=prep.caminho_database,
                        sessao=prep.sessao,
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
                if res_sync.status == StatusSincronizacao.CONFLITO:
                    return ResultadoPreVerificacaoPR(
                        modo_atualizacao=True,
                        pr_branch=prep.pr_branch_registrada,
                        pr_url=prep.pr_url_registrada or None,
                        conflito=True,
                        arquivos_conflito=list(res_sync.arquivos_conflito),
                        mensagem_conflito=res_sync.mensagem,
                    )
            return ResultadoPreVerificacaoPR(
                modo_atualizacao=True,
                pr_branch=prep.pr_branch_registrada,
                pr_url=prep.pr_url_registrada or None,
            )

        if prep.pr_branch_registrada:
            meta = self._ler_meta_experimental()
            meta.pop("pull_request_branch", None)
            meta.pop("pull_request_url", None)
            meta.pop("pull_request_fork_owner", None)
            self._salvar_meta_experimental(meta)

        return ResultadoPreVerificacaoPR(modo_atualizacao=False)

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
        Inicia `TarefaPublicacao` (`QThread`) na thread Qt com progresso visível na GUI e
        `DialogoSucessoPR` não-modal ao final, retornando um `Future` resolvido ao término.
        """
        futuro: Future[dict[str, Any]] = Future()
        texto = (
            "Atualizando Pull Request..."
            if pre_verificacao.modo_atualizacao
            else "Iniciando publicação..."
        )
        self.progresso_pr = QProgressDialog(texto, "", 0, 100, self.parent)
        self.progresso_pr.setCancelButton(None)
        self.progresso_pr.setWindowTitle("Enviando Sugestão")
        self.progresso_pr.setWindowModality(Qt.WindowModality.NonModal)
        self.progresso_pr.setAutoClose(True)
        self.progresso_pr.show()

        self._worker_pr = TarefaPublicacao(
            sessao=prep.sessao,
            storage=self.storage,
            caminho_database_croqui=prep.caminho_database,
            id_croqui=prep.id_croqui,
            dados_pr={"titulo": prep.titulo, "descricao": prep.descricao},
            modo_atualizacao=pre_verificacao.modo_atualizacao,
            pr_branch=pre_verificacao.pr_branch,
            servico_submissao=self.servico_submissao,
        )

        def _ao_sucesso(pr_url: str, pr_branch: str, pr_owner: str) -> None:
            if self.progresso_pr:
                self.progresso_pr.close()
            meta = self._ler_meta_experimental()
            if pr_url and pr_url != "atualizado":
                meta["pull_request_url"] = pr_url
            if pr_branch:
                meta["pull_request_branch"] = pr_branch
            if pr_owner:
                meta["pull_request_fork_owner"] = pr_owner
            self._salvar_meta_experimental(meta)

            if self.parent is not None and hasattr(self.parent, "atualizar_estado_sincronizacao"):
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
            self._exibir_dialogo_sucesso_nao_modal(url_final, titulo="Sucesso", mensagem=mensagem)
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
                    }
                )

        def _ao_aviso(mensagem: str) -> None:
            if self.progresso_pr:
                self.progresso_pr.close()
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

        def _ao_erro(erro: str) -> None:
            if self.progresso_pr:
                self.progresso_pr.close()
            if self.parent is not None and hasattr(self.parent, "exibir_notificacao"):
                self.parent.exibir_notificacao(f"Falha ao enviar Pull Request: {erro}")
            if not futuro.done():
                futuro.set_exception(RuntimeError(erro))

        self._worker_pr.status.connect(self.progresso_pr.setLabelText)
        self._worker_pr.progresso.connect(self.progresso_pr.setValue)
        self._worker_pr.sucesso.connect(_ao_sucesso)
        self._worker_pr.aviso.connect(_ao_aviso)
        self._worker_pr.erro.connect(_ao_erro)
        self._worker_pr.start()
        return futuro
