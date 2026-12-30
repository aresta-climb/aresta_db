# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import threading
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtCore import QThread, Signal

from editor.core.cliente_auth_supabase import (
    IDIOMA_PREFERIDO_EDITOR,
    ClienteAuthSupabase,
    ErroAutenticacaoSupabase,
    ErroContaBloqueadaEditor,
    eh_erro_jwt_ou_sessao_expirada,
    eh_erro_rede_offline,
)
from editor.core.cliente_commits_github import ClienteCommitsGithubProtocolo
from editor.core.flags_experimentais import FlagsExperimentais
from editor.core.gerenciador_sessao import (
    GerenciadorSessao,
    SessaoUsuario,
    normalizar_exclusao_agendada_em,
)
from editor.core.servico_submissao import (
    ResultadoSincronizacao,
    ResultadoSubmissao,
    ServicoSubmissao,
    StatusSincronizacao,
)
from editor.core.storage import GerenciadorCaminhos
from editor.core.sync import (
    ErroSincronizacaoGit,
    GerenciadorSincronizacao,
    ResultadoCompatibilidadeBase,
)
from editor.plataforma import AdaptadorPlataforma, obter_adaptador_plataforma
from scripts.migrador import ErroSchemaIncompativel, obter_ultima_versao_migracao


class TarefaInicializacao(QThread):
    """
    Thread responsável por coordenar a inicialização:
    1. Storage check
    2. Microsoft Store Update check
    3. Autenticação Supabase / GitHub
    4. Git Sync (Clone ou Pull/Reset)
    """

    progresso: Signal = Signal(int)
    mostrar_progresso: Signal = Signal(bool)
    status: Signal = Signal(str)
    atualizacao_disponivel: Signal = Signal(object)  # ResultadoAtualizacao
    auth_requerida: Signal = Signal(str)  # mantido para compatibilidade
    solicitar_login_ui: Signal = Signal()
    auth_concluida: Signal = Signal()
    sucesso: Signal = Signal()
    schema_incompativel: Signal = Signal(str)
    erro: Signal = Signal(str)

    def __init__(
        self,
        id_cliente: str = "",
        storage: GerenciadorCaminhos | None = None,
        gerenciador_sessao: Any | None = None,
        cliente_auth: Any | None = None,
        servico_loja: AdaptadorPlataforma | None = None,
        sincronizador_git: GerenciadorSincronizacao | None = None,
        intervalo_espera_cofre: float = 1.5,
        sincronizar_git: bool = True,
        caminho_croqui_local: Path | None = None,
        pre_aquecer_modulos: bool = True,
        flags_experimentais: FlagsExperimentais | None = None,
        cliente_commits_github: ClienteCommitsGithubProtocolo | None = None,
        versao_schema_editor: int | None = None,
    ) -> None:
        super().__init__()
        self.id_cliente: str = id_cliente
        self.storage: GerenciadorCaminhos = storage or GerenciadorCaminhos()
        self.gerenciador_sessao: Any = gerenciador_sessao or GerenciadorSessao()
        self.cliente_auth: Any = cliente_auth or ClienteAuthSupabase()
        self.servico_loja: AdaptadorPlataforma = servico_loja or obter_adaptador_plataforma()
        self.sincronizador_git: GerenciadorSincronizacao | None = sincronizador_git
        self.intervalo_espera_cofre: float = intervalo_espera_cofre
        self.sincronizar_git: bool = sincronizar_git
        self.caminho_croqui_local: Path | None = (
            Path(caminho_croqui_local) if caminho_croqui_local is not None else None
        )
        self.pre_aquecer_modulos: bool = pre_aquecer_modulos
        self.flags_experimentais: FlagsExperimentais = (
            flags_experimentais if flags_experimentais is not None else FlagsExperimentais()
        )
        self.cliente_commits_github: ClienteCommitsGithubProtocolo | None = cliente_commits_github
        self.versao_schema_editor: int | None = versao_schema_editor
        self.resultado_compatibilidade_base: ResultadoCompatibilidadeBase | None = None
        self.pacote_croqui_inicial: Any | None = None
        self.sessao_usuario: SessaoUsuario | None = None
        self._evento_autenticacao: threading.Event = threading.Event()
        self._lock_cancelamento: threading.Lock = threading.Lock()
        self._encerrar_solicitado: bool = False
        self._login_cancelado: bool = False
        self.erro_ja_reportado: bool = False

    def _emitir_erro(self, mensagem: str, *, ja_reportado: bool) -> None:
        """Emite `self.erro` registrando se a exceção original já foi reportada ao Sentry."""
        self.erro_ja_reportado = ja_reportado
        self.erro.emit(mensagem)

    def solicitar_cancelamento(self) -> None:
        """Cancela cooperativamente a inicialização sem risco de race condition com o login."""
        with self._lock_cancelamento:
            self._encerrar_solicitado = True
            self._login_cancelado = True
            self._evento_autenticacao.set()

    def definir_sessao_concluida(self, sessao: SessaoUsuario | None) -> None:
        """Desbloqueia a thread de inicialização com o resultado do diálogo de login."""
        with self._lock_cancelamento:
            if sessao:
                self.sessao_usuario = sessao
                self._login_cancelado = False
            else:
                self._login_cancelado = True
            self._evento_autenticacao.set()

    def _renovar_tokens_sessao(self, sessao: SessaoUsuario) -> tuple[str, SessaoUsuario | None]:
        """
        Tenta renovar a sessão salva utilizando `token_atualizacao`.
        Retorna `(estado, sessao)`:
        - `"renovada"`: tokens atualizados e persistidos;
        - `"offline"`: indisponibilidade de rede (preserva cache local);
        - `"expirada"`: refresh token inválido/revogado (requer login interativo);
        - `"erro_fatal"`: falha HTTP inesperada (ex.: 5xx, fail-closed já reportado).
        """
        from editor.core.registro_log import logger
        from editor.core.telemetria import registrar_falha_externa, reportar_erro

        try:
            novos_dados = self.cliente_auth.renovar_sessao(sessao.token_atualizacao)
        except Exception as exc_renovar:
            if eh_erro_rede_offline(exc_renovar):
                registrar_falha_externa(
                    etapa="editor.auth.renovar_sessao",
                    categoria="offline_rede",
                    erro=exc_renovar,
                    mensagem="Offline ao tentar renovar sessão salva; preservando estado em cache.",
                )
                return ("offline", sessao)
            if isinstance(exc_renovar, ErroContaBloqueadaEditor):
                self.gerenciador_sessao.limpar_sessao()
                registrar_falha_externa(
                    etapa="editor.auth.renovar_sessao",
                    categoria="conta_bloqueada_editor",
                    erro=exc_renovar,
                    mensagem="Conta bloqueada para uso do Editor ao renovar sessão salva.",
                )
                self._emitir_erro(str(exc_renovar), ja_reportado=True)
                return ("erro_fatal", None)
            if isinstance(
                exc_renovar, ErroAutenticacaoSupabase
            ) and not eh_erro_jwt_ou_sessao_expirada(exc_renovar, permitir_403_auth=True):
                reportar_erro(
                    exc_renovar,
                    etapa="editor.auth.renovar_sessao",
                    mensagem="Falha no servidor ao renovar sessão salva.",
                    origem="interna_editor",
                )
                self._emitir_erro(str(exc_renovar), ja_reportado=True)
                return ("erro_fatal", None)
            logger.warning("Não foi possível renovar a sessão salva: %s", exc_renovar)
            return ("expirada", None)

        sessao.jwt_supabase = novos_dados["access_token"]
        sessao.token_atualizacao = novos_dados.get("refresh_token", sessao.token_atualizacao)
        usuario_ren = novos_dados.get("user")
        if isinstance(usuario_ren, dict) and str(usuario_ren.get("id") or "").strip():
            sessao.user_id = str(usuario_ren["id"]).strip()
        self.gerenciador_sessao.salvar_sessao(sessao)
        return ("renovada", sessao)

    def _sincronizar_perfil_e_carencia(
        self,
        sessao: SessaoUsuario,
        *,
        permitir_renovacao: bool,
    ) -> tuple[bool, SessaoUsuario | None]:
        """
        Consulta `public.perfis` de forma *fail-closed* para hidratar `exclusao_agendada_em`
        e sincronizar `idioma_preferido = 'pt'` quando a conta está ativa sem idioma salvo.
        """
        from editor.core.telemetria import registrar_falha_externa, reportar_erro

        uid = sessao.user_id.strip()
        if not uid or not sessao.jwt_supabase.strip():
            erro_sessao = ErroAutenticacaoSupabase(
                "Sessão autenticada sem identificador de usuário ou token JWT."
            )
            reportar_erro(
                erro_sessao,
                etapa="editor.auth.consultar_perfil_inicializacao",
                mensagem="Sessão autenticada incompleta impede verificação de carência.",
                origem="interna_editor",
            )
            self._emitir_erro(str(erro_sessao), ja_reportado=True)
            return (False, None)

        tentou_renovar = False
        while True:
            try:
                perfil = self.cliente_auth.consultar_perfil_publico(sessao.jwt_supabase, uid)
                break
            except Exception as exc:
                if (
                    eh_erro_jwt_ou_sessao_expirada(exc, permitir_403_auth=False)
                    and permitir_renovacao
                    and not tentou_renovar
                ):
                    tentou_renovar = True
                    estado_ren, sessao_ren = self._renovar_tokens_sessao(sessao)
                    if estado_ren == "renovada" and sessao_ren is not None:
                        sessao = sessao_ren
                        continue
                    if estado_ren == "offline":
                        return (True, sessao)
                    if estado_ren == "erro_fatal":
                        return (False, None)
                    return (True, None)

                if eh_erro_jwt_ou_sessao_expirada(exc, permitir_403_auth=False):
                    return (True, None)

                if eh_erro_rede_offline(exc):
                    registrar_falha_externa(
                        etapa="editor.auth.consultar_perfil_inicializacao",
                        categoria="offline_rede",
                        erro=exc,
                        mensagem="Offline ao consultar public.perfis; preservando estado em cache.",
                    )
                    return (True, sessao)

                reportar_erro(
                    exc,
                    etapa="editor.auth.consultar_perfil_inicializacao",
                    mensagem="Falha ao consultar estado da conta em public.perfis.",
                    origem="interna_editor",
                )
                self._emitir_erro(str(exc), ja_reportado=True)
                return (False, None)

        if not isinstance(perfil, dict):
            return (True, sessao)

        nome_srv = str(perfil.get("autor_nome_publico") or "").strip()
        if nome_srv:
            sessao.nome_completo = nome_srv
        autor_id_srv = str(perfil.get("autor_id_publico") or "").strip()
        if autor_id_srv:
            sessao.autor_id_publico = autor_id_srv
        if "avatar_url" in perfil:
            sessao.avatar_url = perfil.get("avatar_url")
        if "clube_associacao" in perfil:
            sessao.clube_associacao = perfil.get("clube_associacao")

        sessao.exclusao_agendada_em = normalizar_exclusao_agendada_em(
            perfil.get("exclusao_agendada_em")
        )
        self.gerenciador_sessao.salvar_sessao(sessao)

        idioma_atual = str(perfil.get("idioma_preferido") or "").strip()
        if (
            sessao.exclusao_agendada_em is None
            and not idioma_atual
            and hasattr(self.cliente_auth, "sincronizar_idioma_preferido")
        ):
            try:
                self.cliente_auth.sincronizar_idioma_preferido(
                    sessao.jwt_supabase,
                    perfil,
                    IDIOMA_PREFERIDO_EDITOR,
                )
            except Exception as exc_idioma:
                if eh_erro_rede_offline(exc_idioma):
                    registrar_falha_externa(
                        etapa="editor.auth.sincronizar_idioma_preferido",
                        categoria="offline_rede",
                        erro=exc_idioma,
                        mensagem="Offline ao sincronizar idioma preferido do Editor.",
                    )
                else:
                    reportar_erro(
                        exc_idioma,
                        etapa="editor.auth.sincronizar_idioma_preferido",
                        mensagem="Falha ao sincronizar idioma preferido do Editor.",
                        origem="interna_editor",
                    )

        return (True, sessao)

    def run(self) -> None:
        self.erro_ja_reportado = False
        try:
            from editor.core.registro_log import logger
            from editor.core.telemetria import registrar_falha_externa, reportar_erro

            logger.info("Iniciando tarefa de inicialização...")

            # 1. Inicializar diretórios
            self.status.emit("Verificando pastas locais...")
            self.storage.inicializar_diretorios()
            self.progresso.emit(10)

            # 2. Inicializar cofre de credenciais
            self.status.emit("Acessando cofre de senhas do aplicativo...")
            self.progresso.emit(15)
            if self.intervalo_espera_cofre > 0:
                time.sleep(self.intervalo_espera_cofre)
            cofre_ok = self.gerenciador_sessao.inicializar_cofre()
            if not cofre_ok:
                logger.warning(
                    "Cofre de senhas não foi desbloqueado ou foi cancelado pelo usuário."
                )

            # 3. Verificação de Atualização
            if self.sincronizar_git:
                self.status.emit("Verificando atualizações...")
                resultado_update = self.servico_loja.verificar_atualizacoes_disponiveis()
                if resultado_update.tem_atualizacao:
                    logger.info(f"Atualização detectada: {resultado_update.versao_disponivel}")
                    self.atualizacao_disponivel.emit(resultado_update)
                    return

            self.progresso.emit(20)

            # 3. Autenticação
            self.status.emit("Verificando autenticação...")
            sessao = self.gerenciador_sessao.obter_sessao()

            if sessao and sessao.jwt_supabase:
                sessao_offline = False
                sessao_validada: SessaoUsuario | None = None
                try:
                    dados_usr = self.cliente_auth.obter_usuario_atual(sessao.jwt_supabase)
                    if isinstance(dados_usr, dict) and str(dados_usr.get("id") or "").strip():
                        sessao.user_id = str(dados_usr["id"]).strip()
                    sessao_validada = sessao
                except Exception as exc_validar:
                    if eh_erro_rede_offline(exc_validar):
                        registrar_falha_externa(
                            etapa="editor.auth.validar_sessao_salva",
                            categoria="offline_rede",
                            erro=exc_validar,
                            mensagem="Offline ao validar sessão salva; preservando estado em cache.",
                        )
                        sessao_offline = True
                        sessao_validada = sessao
                    elif isinstance(exc_validar, ErroContaBloqueadaEditor):
                        self.gerenciador_sessao.limpar_sessao()
                        registrar_falha_externa(
                            etapa="editor.auth.validar_sessao_salva",
                            categoria="conta_bloqueada_editor",
                            erro=exc_validar,
                            mensagem="Conta bloqueada para uso do Editor ao validar sessão salva.",
                        )
                        self._emitir_erro(str(exc_validar), ja_reportado=True)
                        return
                    elif isinstance(
                        exc_validar, ErroAutenticacaoSupabase
                    ) and not eh_erro_jwt_ou_sessao_expirada(exc_validar, permitir_403_auth=True):
                        reportar_erro(
                            exc_validar,
                            etapa="editor.auth.validar_sessao_salva",
                            mensagem="Falha no servidor ao validar sessão salva.",
                            origem="interna_editor",
                        )
                        self._emitir_erro(str(exc_validar), ja_reportado=True)
                        return
                    else:
                        logger.warning(
                            "Sessão salva indisponível ou expirada; tentando renovar: %s",
                            exc_validar,
                        )
                        estado_ren, sessao_ren = self._renovar_tokens_sessao(sessao)
                        if estado_ren == "erro_fatal":
                            return
                        if estado_ren == "offline":
                            sessao_offline = True
                        sessao_validada = sessao_ren

                if sessao_validada is not None:
                    if sessao_offline:
                        self.sessao_usuario = sessao_validada
                    else:
                        ok_perfil, sessao_sinc = self._sincronizar_perfil_e_carencia(
                            sessao_validada,
                            permitir_renovacao=True,
                        )
                        if not ok_perfil:
                            return
                        self.sessao_usuario = sessao_sinc

            if not self.sessao_usuario:
                with self._lock_cancelamento:
                    if self._encerrar_solicitado:
                        return
                    self._evento_autenticacao.clear()
                    self._login_cancelado = False
                self.status.emit("Autenticação necessária...")
                self.auth_requerida.emit("")
                self.solicitar_login_ui.emit()

                # Bloqueia a thread de inicialização até o usuário concluir ou cancelar o login
                self._evento_autenticacao.wait()

                if self._encerrar_solicitado:
                    return
                if self._login_cancelado or not self.sessao_usuario:
                    logger.warning("Autenticação não concluída ou cancelada pelo usuário.")
                    self._emitir_erro(
                        "Autenticação necessária para utilizar o Aresta Editor.",
                        ja_reportado=True,
                    )
                    return

                ok_pos_login, sessao_pos_login = self._sincronizar_perfil_e_carencia(
                    self.sessao_usuario,
                    permitir_renovacao=False,
                )
                if not ok_pos_login:
                    return
                if sessao_pos_login is None:
                    self._emitir_erro(
                        "Sessão expirada após login. Tente autenticar novamente.",
                        ja_reportado=False,
                    )
                    return
                self.sessao_usuario = sessao_pos_login

            self.progresso.emit(40)
            usuario_identificado = (
                self.sessao_usuario.nome_completo if self.sessao_usuario else "Convidado"
            )
            self.status.emit(f"Logado como: {usuario_identificado}")

            if self.sessao_usuario and self.sessao_usuario.exclusao_agendada_em:
                self.gerenciador_sessao.salvar_sessao(self.sessao_usuario)
                self.progresso.emit(100)
                self.status.emit("Conta agendada para exclusão.")
                self.sucesso.emit()
                return

            if self.sincronizar_git:
                # 4. Sincronização Git e alinhamento transparente de schema
                self.status.emit("Sincronizando repositório base...")
                self.mostrar_progresso.emit(True)

                sync = self.sincronizador_git or GerenciadorSincronizacao(
                    self.storage.obter_caminho_base_repo()
                )
                versao_editor = (
                    self.versao_schema_editor
                    if self.versao_schema_editor is not None
                    else obter_ultima_versao_migracao()
                )
                caminho_repo = self.storage.obter_caminho_base_repo()
                modo_offline = False
                sha_anterior: str | None = None

                if not caminho_repo.exists() or not any(caminho_repo.iterdir()):
                    logger.info(f"Repositório não encontrado em {caminho_repo}. Clonando...")
                    url_clone = sync.obter_url_clone()
                    logger.info(f"URL de clone obtida: {url_clone}")
                    sync.clonar(
                        url_clone,
                        progresso_callback=lambda p: self.progresso.emit(40 + int(p * 0.3)),
                        fazer_checkout=False,
                    )
                else:
                    logger.info(f"Repositório existente em {caminho_repo}. Configurando remotes...")
                    sha_anterior = sync.obter_sha_main_se_compativel(versao_editor)
                    sync.configurar_remotes()

                    logger.info("Executando fetch de dados de origin...")
                    self.status.emit("Fazendo fetch de dados...")
                    try:
                        sync.fazer_fetch(
                            progresso_callback=lambda p: self.progresso.emit(70 + int(p * 0.15))
                        )
                    except ErroSincronizacaoGit as e:
                        modo_offline = True
                        logger.warning(
                            f"Não foi possível sincronizar com o GitHub ({e}). Continuando em modo offline com a base local."
                        )
                        self.status.emit("GitHub inacessível. Usando dados locais offline...")

                if not modo_offline:
                    self.status.emit("Aplicando estado oficial mais recente...")
                self.resultado_compatibilidade_base = sync.garantir_base_compativel(
                    versao_editor,
                    sha_anterior_compativel=sha_anterior,
                    cliente_commits_github=self.cliente_commits_github,
                    usar_origin=not modo_offline,
                )

            if self.pre_aquecer_modulos:
                from editor.core.carregador_croqui import pre_aquecer_modulos_editor

                self.status.emit("Preparando interface do editor...")
                pre_aquecer_modulos_editor()

            if self.caminho_croqui_local is not None:
                from editor.core.carregador_croqui import carregar_pacote_croqui
                from editor.core.workspace import LocalRepoWorkspace

                self.status.emit("Carregando dados do croqui...")
                ws_local = LocalRepoWorkspace(self.caminho_croqui_local, storage=self.storage)
                try:
                    self.pacote_croqui_inicial = carregar_pacote_croqui(
                        ws_local.obter_caminho_database(),
                        obter_commit_sha=ws_local.obter_commit_base_sha,
                        flags_experimentais=self.flags_experimentais,
                    )
                except ErroSchemaIncompativel as exc_schema:
                    logger.warning("Schema futuro detectado em Modo Local: %s", exc_schema)
                    self.schema_incompativel.emit(str(exc_schema))
                    return

            logger.info("[Worker] Inicialização e sincronização finalizadas com sucesso!")
            self.progresso.emit(100)
            self.status.emit("Inicialização concluída!")
            self.sucesso.emit()

        except Exception as e:
            from editor.core.telemetria import reportar_erro

            reportar_erro(
                e,
                etapa="tarefa_inicializacao",
                mensagem=f"Erro durante a inicialização: {e}",
                fatal=True,
            )
            self._emitir_erro(str(e), ja_reportado=True)


class TarefaCarregamentoCroqui(QThread):
    """Carrega em segundo plano o `PacoteCroquiCarregado` de um croqui antes de exibir a janela."""

    sucesso: Signal = Signal(object)
    erro: Signal = Signal(str)

    def __init__(
        self,
        caminho_db: Path,
        obter_commit_sha: Callable[[], str] | None = None,
        parent: Any = None,
        flags_experimentais: FlagsExperimentais | None = None,
    ) -> None:
        super().__init__(parent)
        self.caminho_db: Path = Path(caminho_db)
        self.obter_commit_sha: Callable[[], str] | None = obter_commit_sha
        self.flags_experimentais: FlagsExperimentais = (
            flags_experimentais if flags_experimentais is not None else FlagsExperimentais()
        )

    def run(self) -> None:
        self.erro_ja_reportado = False
        try:
            from editor.core.carregador_croqui import carregar_pacote_croqui

            pacote = carregar_pacote_croqui(
                self.caminho_db,
                obter_commit_sha=self.obter_commit_sha,
                flags_experimentais=self.flags_experimentais,
            )
            self.sucesso.emit(pacote)
        except ErroSchemaIncompativel as exc_schema:
            from editor.core.telemetria import reportar_erro

            reportar_erro(
                exc_schema,
                etapa="schema_incompativel_experimental",
                mensagem=f"Croqui experimental em formato futuro incompatível em {self.caminho_db}",
                contexto_extra={
                    "caminho_db": str(self.caminho_db),
                    "versao_croqui": exc_schema.versao_croqui,
                    "versao_suportada": exc_schema.versao_suportada,
                },
                origem="interna_editor",
            )
            self.erro.emit(str(exc_schema))
        except Exception as exc:
            from editor.core.telemetria import reportar_erro

            reportar_erro(
                exc,
                etapa="tarefa_carregamento_croqui",
                mensagem=f"Falha ao carregar pacote do croqui em {self.caminho_db}",
                contexto_extra={"caminho_db": str(self.caminho_db)},
            )
            self.erro.emit(str(exc))


class TarefaPublicacao(QThread):
    """
    Thread responsável por coordenar a publicação de sugestões de croquis
    via ServicoSubmissao em segundo plano, emitindo sinais de progresso para a UI.
    """

    sucesso: Signal = Signal(str, str, str)
    aviso: Signal = Signal(str)
    erro: Signal = Signal(str)
    progresso: Signal = Signal(int)
    status: Signal = Signal(str)

    def __init__(
        self,
        token: str | None = None,
        storage: GerenciadorCaminhos | None = None,
        caminho_database_croqui: Path | None = None,
        id_croqui: str = "",
        dados_pr: dict[str, Any] | None = None,
        modo_atualizacao: bool = False,
        pr_branch: str | None = None,
        sessao: SessaoUsuario | None = None,
        servico_submissao: ServicoSubmissao | None = None,
        gerenciador_sessao: Any | None = None,
        commit_base_sha: str | None = None,
    ) -> None:
        super().__init__()
        _ = token
        self.storage: GerenciadorCaminhos = storage or GerenciadorCaminhos()
        self.caminho_database_croqui: Path | None = caminho_database_croqui
        self.id_croqui: str = id_croqui
        self.dados_pr: dict[str, Any] = dados_pr or {}
        self.modo_atualizacao: bool = modo_atualizacao
        self.pr_branch: str | None = pr_branch
        self.commit_base_sha: str | None = commit_base_sha
        self.ultimo_resultado: ResultadoSubmissao | None = None
        self.houve_auto_merge: bool = False
        self.commit_base_sha_atualizado: str | None = None

        if sessao is None:
            gerenciador = gerenciador_sessao or GerenciadorSessao()
            sessao = gerenciador.obter_sessao()
        self.sessao: SessaoUsuario | None = sessao
        self.servico_submissao: ServicoSubmissao = servico_submissao or ServicoSubmissao(
            caminho_repo_base=self.storage.obter_caminho_base_repo()
        )

    def run(self) -> None:
        self.erro_ja_reportado = False
        try:
            self.status.emit("Iniciando publicação...")
            self.progresso.emit(5)

            if self.sessao is None or not str(self.sessao.jwt_supabase or "").strip():
                self.erro.emit(
                    "Autenticação necessária: faça login no Aresta Editor antes de publicar uma Pull Request."
                )
                return

            def callback_progresso(pct: int, msg: str) -> None:
                self.progresso.emit(pct)
                self.status.emit(msg)

            dados = self.dados_pr or {}
            titulo = dados.get("titulo", f"Atualização do croqui {self.id_croqui}")
            descricao = dados.get("descricao", "Alterações enviadas via Aresta Editor")

            branch_alvo = self.pr_branch if self.modo_atualizacao else None

            if not self.caminho_database_croqui:
                self.erro.emit("Caminho do banco de dados do croqui não informado para submissão.")
                return

            resultado = self.servico_submissao.submeter_sugestao(
                caminho_database_croqui=self.caminho_database_croqui,
                id_croqui=self.id_croqui,
                titulo=titulo,
                descricao=descricao,
                sessao=self.sessao,
                branch_existente=branch_alvo,
                callback_progresso=callback_progresso,
                commit_base_sha=self.commit_base_sha,
            )
            self.ultimo_resultado = resultado
            self.houve_auto_merge = bool(resultado.houve_auto_merge)
            self.commit_base_sha_atualizado = resultado.commit_base_sha_atualizado

            if resultado.sem_alteracoes:
                self.aviso.emit(
                    resultado.mensagem
                    or "Nenhuma alteração foi detectada no croqui.\nO Pull Request já está atualizado!"
                )
            else:
                self.sucesso.emit(
                    resultado.pr_url or "atualizado",
                    resultado.nome_branch,
                    "aresta-climb",
                )
        except Exception as e:
            from editor.core.registro_log import logger
            from editor.core.telemetria import capturar_falha_submissao

            capturar_falha_submissao(
                erro=e,
                id_croqui=self.id_croqui,
                etapa="execucao_tarefa_publicacao",
                categoria="inesperado",
                contexto_extra={
                    "id_croqui": self.id_croqui,
                    "modo_atualizacao": self.modo_atualizacao,
                },
            )
            logger.critical(
                f"Erro durante a publicação do croqui {self.id_croqui}: {e}",
                exc_info=True,
                extra={"_sentry_ja_capturado": True},
            )
            self.erro.emit(str(e))


class TarefaDadosConexao(QThread):
    """
    Thread responsável por obter a URL canônica de prévia, IP local e gerar o QR Code de conexão.
    Evita travamentos da UI durante a abertura do diálogo.
    """

    concluido: Signal = Signal(str, bytes, str)  # url, qr_bytes, codigo_formatado
    erro: Signal = Signal(str)

    def __init__(
        self,
        servidor: Any,
        *,
        intervalo_espera_porta: float = 0.05,
        max_tentativas_porta: int = 100,
    ) -> None:
        super().__init__()
        self.servidor: Any = servidor
        self._cancelado: bool = False
        self._intervalo_espera_porta: float = intervalo_espera_porta
        self._max_tentativas_porta: int = max_tentativas_porta

    def solicitar_parada(self) -> None:
        """Sinaliza cancelamento cooperativo para interromper a espera da thread."""
        self._cancelado = True

    def run(self) -> None:
        self.erro_ja_reportado = False
        try:
            # Aguarda o servidor fazer o bind da porta em background
            tentativas = 0
            while (
                self.servidor.porta is None
                and tentativas < self._max_tentativas_porta
                and not self._cancelado
            ):
                time.sleep(self._intervalo_espera_porta)
                tentativas += 1

            if self._cancelado:
                return

            if self.servidor.porta is None:
                self.erro.emit("Tempo limite esgotado ao aguardar inicialização do servidor local.")
                return

            if not getattr(self.servidor, "codigo_sessao", None):
                self.servidor.solicitar_sessao_servidor()

            from editor.core.codigo_sessao import formatar_codigo

            url = self.servidor.obter_url_previa_canonica()

            codigo_raw = getattr(self.servidor, "codigo_sessao", None)
            codigo_formatado = formatar_codigo(codigo_raw) if codigo_raw else ""

            qr_bytes = self.servidor.gerar_qr_code(url)
            if not self._cancelado:
                self.concluido.emit(url, qr_bytes, codigo_formatado)
        except Exception as e:
            from editor.core.telemetria import reportar_erro

            reportar_erro(
                e,
                etapa="tarefa_dados_conexao",
                mensagem="Falha ao preparar dados de conexão com o celular",
            )
            if not self._cancelado:
                self.erro.emit(str(e))


class TarefaSalvamento(QThread):
    """
    Thread responsável por salvar em background (I/O intensivo e compilação).
    """

    sucesso: Signal = Signal(
        object, object, bool, int, bool
    )  # caminho_retornado, erros, houve_renomeacao, undo_index, database_modificado
    erro: Signal = Signal(str, str)  # mensagem_erro, traceback_detalhado

    def __init__(
        self,
        workspace: Any,
        storage: GerenciadorCaminhos | None,
        caminho_db: Path,
        croqui_data: dict[str, Any],
        novo_id: str,
        id_atual: str,
        undo_index: int,
        *,
        cache_md: dict[str, tuple[dict[str, Any] | None, str]] | None = None,
        corpos_brutos_md: dict[str, str] | None = None,
        traducoes_salvar: dict[str, Any] | None = None,
        traducoes_remover: set[str] | None = None,
    ) -> None:
        super().__init__()
        self.workspace: Any = workspace
        self.storage: GerenciadorCaminhos | None = storage
        self.caminho_db: Path = Path(caminho_db)
        self.croqui_data: dict[str, Any] = croqui_data
        self.novo_id: str = novo_id
        self.id_atual: str = id_atual
        self.undo_index: int = undo_index
        self.cache_md: dict[str, tuple[dict[str, Any] | None, str]] = (
            cache_md if cache_md is not None else {}
        )
        self.corpos_brutos_md: dict[str, str] = (
            corpos_brutos_md if corpos_brutos_md is not None else {}
        )
        self.traducoes_salvar: dict[str, Any] = (
            dict(traducoes_salvar) if traducoes_salvar is not None else {}
        )
        self.traducoes_remover: set[str] = (
            set(traducoes_remover) if traducoes_remover is not None else set()
        )

    def run(self) -> None:
        self.erro_ja_reportado = False
        try:
            from scripts.deploy_generated import (
                persistir_contexto_memoria_no_disco,
                usar_contexto_memoria_deploy,
            )

            houve_renomeacao = False
            if self.novo_id and self.id_atual and self.novo_id != self.id_atual:
                houve_renomeacao = True

            caminhos_contexto: list[Path] = [self.caminho_db]
            if houve_renomeacao and self.caminho_db.name != "database":
                caminhos_contexto.append(self.caminho_db.parent / self.novo_id)

            with usar_contexto_memoria_deploy(
                caminhos_contexto,
                self.croqui_data,
                cache_md=self.cache_md,
                corpos_brutos_md=self.corpos_brutos_md,
                traducoes_salvar=self.traducoes_salvar,
                traducoes_remover=self.traducoes_remover,
            ) as ctx_deploy:
                try:
                    resultado_proc = self.workspace.processar_renomeacao_e_compilacao(
                        self.novo_id, self.id_atual, self.storage
                    )
                    if len(resultado_proc) == 3:
                        caminho_retornado, erros, database_modificado = resultado_proc
                    else:
                        caminho_retornado, erros = resultado_proc
                        database_modificado = False
                except Exception as e:
                    from editor.core.workspace import eh_erro_validacao_compilacao_croqui

                    if eh_erro_validacao_compilacao_croqui(e):
                        from editor.core.registro_log import obter_logger

                        obter_logger("worker.salvamento").warning(
                            "Compilação durante salvamento encontrou erros de validação: %s", e
                        )
                    else:
                        from editor.core.telemetria import reportar_erro

                        reportar_erro(
                            e,
                            etapa="compilacao_salvamento",
                            id_croqui=self.novo_id or self.id_atual,
                            mensagem=f"Erro inesperado na compilação durante o salvamento: {e}",
                        )
                    caminho_retornado = (
                        self.caminho_db.parent
                        if self.caminho_db.name == "database"
                        else self.caminho_db
                    )
                    erros = [f"Erro na compilação: {e}"]
                    database_modificado = False

                if not ctx_deploy.persistido_no_disco:
                    caminho_persistir = self.caminho_db
                    if houve_renomeacao and self.caminho_db.name != "database":
                        candidato_renomeado = self.caminho_db.parent / self.novo_id
                        if candidato_renomeado.exists():
                            caminho_persistir = candidato_renomeado
                    persistir_contexto_memoria_no_disco(caminho_persistir, ctx_deploy)

            self.sucesso.emit(
                caminho_retornado, erros, houve_renomeacao, self.undo_index, database_modificado
            )
        except BaseException as e:
            tb_str = traceback.format_exc()
            from editor.core.registro_log import logger
            from editor.core.telemetria import capturar_excecao

            capturar_excecao(
                erro=e,
                id_croqui=self.novo_id or self.id_atual,
                etapa="tarefa_salvamento",
                contexto_extra={
                    "novo_id": self.novo_id,
                    "id_atual": self.id_atual,
                    "caminho_db": str(self.caminho_db),
                },
            )
            logger.critical(
                f"Erro durante o salvamento do croqui {self.novo_id or self.id_atual}: {e}",
                exc_info=True,
                extra={"_sentry_ja_capturado": True},
            )
            self.erro.emit(str(e), tb_str)


class TarefaSincronizacaoPR(QThread):
    """
    Thread responsável por coordenar a sincronização assíncrona com a branch remota da PR.
    """

    progresso: Signal = Signal(str)
    sucesso: Signal = Signal(object)  # ResultadoSincronizacao
    conflito: Signal = Signal(object)  # ResultadoSincronizacao
    schema_incompativel: Signal = Signal(object)  # ResultadoSincronizacao
    aviso: Signal = Signal(str)
    erro: Signal = Signal(str)

    def __init__(
        self,
        servico_submissao: ServicoSubmissao,
        id_croqui: str,
        nome_branch: str,
        caminho_database_croqui: Path,
        sessao: SessaoUsuario | None = None,
        nome_remote: str = "origin",
        commit_base_sha: str | None = None,
    ) -> None:
        super().__init__()
        self.servico_submissao: ServicoSubmissao = servico_submissao
        self.id_croqui: str = id_croqui
        self.nome_branch: str = nome_branch
        self.caminho_database_croqui: Path = Path(caminho_database_croqui)
        self.sessao: SessaoUsuario | None = sessao
        self.nome_remote: str = nome_remote
        self.commit_base_sha: str | None = commit_base_sha

    def run(self) -> None:
        self.erro_ja_reportado = False
        try:
            self.progresso.emit("Buscando atualizações remotas...")
            resultado = self.servico_submissao.sincronizar_pr_remota(
                id_croqui=self.id_croqui,
                nome_branch=self.nome_branch,
                caminho_database_croqui=self.caminho_database_croqui,
                nome_remote=self.nome_remote,
                sessao=self.sessao,
                commit_base_sha=self.commit_base_sha,
            )
            if resultado.status == StatusSincronizacao.SCHEMA_INCOMPATIVEL:
                self.schema_incompativel.emit(resultado)
            elif resultado.status == StatusSincronizacao.CONFLITO:
                self.conflito.emit(resultado)
            elif resultado.status == StatusSincronizacao.ATUALIZADO:
                self.aviso.emit(resultado.mensagem)
            else:
                self.sucesso.emit(resultado)
        except Exception as e:
            from editor.core.telemetria import reportar_erro

            reportar_erro(
                e,
                etapa="tarefa_sincronizacao_pr",
                id_croqui=self.id_croqui,
                mensagem=f"Falha ao sincronizar branch remota '{self.nome_branch}'",
            )
            self.erro.emit(str(e))


@dataclass(frozen=True)
class ResultadoPreVerificacaoBackground:
    """Resultado consolidado da pré-verificação de PR e sincronização remota em background."""

    pr_aberto: bool
    pr_branch: str
    pr_url: str
    resultado_sync: ResultadoSincronizacao | None = None


class TarefaPreVerificacaoPublicacao(QThread):
    """
    Executa fora da thread Qt a verificação de PR aberta no GitHub e a sincronização
    pré-publicação da branch remota, garantindo orçamento `< 8 ms` na UI thread.
    """

    concluido: Signal = Signal(object)  # ResultadoPreVerificacaoBackground
    erro: Signal = Signal(str)

    def __init__(
        self,
        *,
        verificador_pr_aberta: Callable[[str], bool],
        servico_submissao: ServicoSubmissao | None,
        id_croqui: str,
        pr_branch: str,
        pr_url: str,
        caminho_database_croqui: Path | None,
        sessao: SessaoUsuario | None = None,
        commit_base_sha: str | None = None,
    ) -> None:
        super().__init__()
        self.verificador_pr_aberta: Callable[[str], bool] = verificador_pr_aberta
        self.servico_submissao: ServicoSubmissao | None = servico_submissao
        self.id_croqui: str = id_croqui
        self.pr_branch: str = pr_branch
        self.pr_url: str = pr_url
        self.caminho_database_croqui: Path | None = (
            Path(caminho_database_croqui) if caminho_database_croqui is not None else None
        )
        self.sessao: SessaoUsuario | None = sessao
        self.commit_base_sha: str | None = commit_base_sha

    def run(self) -> None:
        self.erro_ja_reportado = False
        try:
            pr_aberto = self.verificador_pr_aberta(self.pr_url) if self.pr_url else True
            if not pr_aberto:
                self.concluido.emit(
                    ResultadoPreVerificacaoBackground(
                        pr_aberto=False,
                        pr_branch=self.pr_branch,
                        pr_url=self.pr_url,
                    )
                )
                return

            resultado_sync: ResultadoSincronizacao | None = None
            if (
                self.servico_submissao is not None
                and self.id_croqui
                and self.caminho_database_croqui is not None
            ):
                resultado_sync = self.servico_submissao.sincronizar_pr_remota(
                    id_croqui=self.id_croqui,
                    nome_branch=self.pr_branch,
                    caminho_database_croqui=self.caminho_database_croqui,
                    sessao=self.sessao,
                    commit_base_sha=self.commit_base_sha,
                )

            self.concluido.emit(
                ResultadoPreVerificacaoBackground(
                    pr_aberto=True,
                    pr_branch=self.pr_branch,
                    pr_url=self.pr_url,
                    resultado_sync=resultado_sync,
                )
            )
        except Exception as exc:
            from editor.core.telemetria import capturar_falha_submissao

            capturar_falha_submissao(
                erro=exc,
                id_croqui=self.id_croqui,
                etapa="pre_verificacao_publicacao",
                categoria="git_proxy",
                contexto_extra={"branch": self.pr_branch},
            )
            self.erro.emit(str(exc))


class TarefaResolucaoConflitoPR(QThread):
    """Executa `resolver_conflito_pr` em segundo plano, sem bloquear a thread principal Qt."""

    sucesso: Signal = Signal(object)  # ResultadoSincronizacao
    erro: Signal = Signal(str)

    def __init__(
        self,
        *,
        servico_submissao: ServicoSubmissao,
        id_croqui: str,
        nome_branch: str,
        caminho_database_croqui: Path,
        manter_local: bool,
        sessao: SessaoUsuario | None = None,
        nome_remote: str = "origin",
        commit_base_sha: str | None = None,
    ) -> None:
        super().__init__()
        self.servico_submissao: ServicoSubmissao = servico_submissao
        self.id_croqui: str = id_croqui
        self.nome_branch: str = nome_branch
        self.caminho_database_croqui: Path = Path(caminho_database_croqui)
        self.manter_local: bool = manter_local
        self.sessao: SessaoUsuario | None = sessao
        self.nome_remote: str = nome_remote
        self.commit_base_sha: str | None = commit_base_sha

    def run(self) -> None:
        self.erro_ja_reportado = False
        try:
            resultado = self.servico_submissao.resolver_conflito_pr(
                id_croqui=self.id_croqui,
                nome_branch=self.nome_branch,
                caminho_database_croqui=self.caminho_database_croqui,
                manter_local=self.manter_local,
                nome_remote=self.nome_remote,
                sessao=self.sessao,
                commit_base_sha=self.commit_base_sha,
            )
            self.sucesso.emit(resultado)
        except Exception as exc:
            from editor.core.telemetria import reportar_erro

            reportar_erro(
                exc,
                etapa="tarefa_resolucao_conflito_pr",
                id_croqui=self.id_croqui,
                mensagem=f"Falha ao resolver conflito na branch '{self.nome_branch}'",
            )
            self.erro.emit(str(exc))
