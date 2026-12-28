# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import contextlib
import os
import sys

# Define explicitamente a API PySide6 para bibliotecas auxiliares como QtAwesome e QtPy
os.environ.setdefault("QT_API", "pyside6")


def configurar_streams_utf8(
    streams: tuple[object, ...] | None = None,
    *,
    incluir_stdin: bool = False,
) -> None:
    """
    Garante que sys.stdout e sys.stderr nunca sejam None (como ocorre em executáveis GUI com
    console=False abertos pelo Menu Iniciar / MSIX no Windows) e utilizem UTF-8 com substituição
    segura ('replace'), evitando AttributeError ('NoneType' has no attribute 'isatty' no Uvicorn)
    e UnicodeEncodeError (cp1252). Quando `incluir_stdin=True`, também reconfigura `sys.stdin`
    para UTF-8 (indispensável na ponte `--mcp-bridge`).
    """
    if streams is None:
        if sys.stdout is None:
            sys.stdout = open(os.devnull, "w", encoding="utf-8", errors="replace")
        if sys.stderr is None:
            sys.stderr = open(os.devnull, "w", encoding="utf-8", errors="replace")
        alvos_lista: list[object] = [sys.stdout, sys.stderr]
        if incluir_stdin and sys.stdin is not None:
            alvos_lista.insert(0, sys.stdin)
        alvos: tuple[object, ...] = tuple(alvos_lista)
    else:
        alvos = streams

    for stream in alvos:
        reconfigurar = getattr(stream, "reconfigure", None)
        if callable(reconfigurar):
            reconfigurar(encoding="utf-8", errors="replace")


configurar_streams_utf8()

from pathlib import Path


def garantir_raiz_no_sys_path(raiz: str, caminhos: list[str] | None = None) -> bool:
    """Garante que o diretório raiz do projeto esteja presente em `caminhos` (ou `sys.path`)."""
    alvo = sys.path if caminhos is None else caminhos
    if raiz not in alvo:
        alvo.insert(0, raiz)
        return True
    return False


# Adiciona o diretório raiz do projeto ao sys.path para permitir imports do pacote 'editor'
parent_dir = str(Path(__file__).resolve().parent.parent)
garantir_raiz_no_sys_path(parent_dir)

# Via expressa para ponte MCP stdio: executa antes de qualquer configuração/import do Qt
if __name__ == "__main__" and "--mcp-bridge" in sys.argv[1:]:  # pragma: no cover
    configurar_streams_utf8(incluir_stdin=True)
    from editor.mcp.bridge import executar_ponte_stdio

    sys.exit(executar_ponte_stdio())

# Via expressa para agente ACP mínimo de smoke test: executa antes de qualquer import do Qt
if __name__ == "__main__" and "--acp-smoke-agent" in sys.argv[1:]:  # pragma: no cover
    configurar_streams_utf8(incluir_stdin=True)
    from editor.ia.agente_acp_smoke import executar_agente_acp_smoke

    sys.exit(executar_agente_acp_smoke([a for a in sys.argv[1:] if a != "--acp-smoke-agent"]))

from editor.plataforma import (
    configurar_ambiente_plataforma,
    configurar_identidade_processo,
)

configurar_ambiente_plataforma()

from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QThread
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox


def __getattr__(name: str) -> Any:
    """Carregamento tardio e sob demanda de classes pesadas para acelerar o arranque do editor."""
    if name == "configurar_tema_claro_aplicacao":
        from editor.views.estilo import configurar_tema_claro_aplicacao

        return configurar_tema_claro_aplicacao
    if name == "TarefaInicializacao":
        from editor.core.worker import TarefaInicializacao

        return TarefaInicializacao
    if name == "TelaDeCarregamento":
        from editor.legacy_views.tela_de_carregamento import TelaDeCarregamento

        return TelaDeCarregamento
    if name == "TelaDeAbertura":
        from editor.views.tela_de_abertura import TelaDeAbertura

        return TelaDeAbertura
    if name == "GerenciadorCaminhos":
        from editor.core.storage import GerenciadorCaminhos

        return GerenciadorCaminhos
    raise AttributeError(f"module '{__name__}' has no attribute '{name}'")


from editor.core.configuracao_canal import obter_configuracao_canal
from editor.core.flags_experimentais import (
    FlagsExperimentais,
    interpretar_flags_experimentais_cli,
)

# Placeholder para o Client ID do GitHub (deve ser substituído por um real em produção)
ID_CLIENTE_GITHUB: str = "Iv23li5kcnSYgMgEfvAC"


class TarefaEncerrarSessao(QThread):
    """
    Revoga a sessão no Supabase Auth fora da thread de UI.
    Pertence ao `ControladorAplicativo` (parent=`QApplication`) para nunca bloquear o fechamento
    do diálogo nem destruir `QThread` em execução.
    """

    def __init__(
        self,
        cliente_auth: Any,
        jwt_supabase: str,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._cliente_auth = cliente_auth
        self._jwt_supabase = jwt_supabase

    def run(self) -> None:
        from editor.core.cliente_auth_supabase import (
            ErroAutenticacaoSupabase,
            eh_erro_rede_offline,
        )
        from editor.core.registro_log import obter_logger
        from editor.core.telemetria import registrar_falha_externa, reportar_erro

        try:
            self._cliente_auth.encerrar_sessao(self._jwt_supabase, escopo="local")
        except Exception as exc:
            if eh_erro_rede_offline(exc):
                registrar_falha_externa(
                    etapa="editor.portao_exclusao.encerrar_sessao",
                    categoria="offline_rede",
                    erro=exc,
                    mensagem="Logout remoto ignorado em modo offline.",
                )
                return
            if isinstance(exc, ErroAutenticacaoSupabase) and exc.codigo_status in (401, 403):
                obter_logger("main").info(
                    "Sessão já revogada ou expirada no servidor durante logout (%s).",
                    exc.codigo_status,
                )
                return
            reportar_erro(
                exc,
                etapa="editor.portao_exclusao.encerrar_sessao",
                mensagem="Falha ao revogar sessão remota durante saída do portão de exclusão.",
                origem="interna_editor",
            )


class ControladorAplicativo:
    """
    Controla o ciclo de vida da aplicação (Abertura -> Diálogo de Seleção -> Janela Principal).
    Permite a navegação de retorno da Janela Principal para a Seleção.
    """

    def __init__(
        self,
        tarefa: Any | None = None,
        diretorio_sessao_mcp: Path | None = None,
        iniciar_rede_mcp: bool = True,
        storage: Any | None = None,
        gerenciador_sessao: Any | None = None,
        cliente_auth: Any | None = None,
        servico_loja: Any | None = None,
        servico_submissao: Any | None = None,
        fabrica_servidor_celular: Any | None = None,
        caminho_croqui_local: Path | None = None,
        ativar_trava_croqui: bool | None = None,
        gerenciar_trava_selecao: bool = False,
        gerenciador_agente_ia: Any | None = None,
        flags_experimentais: FlagsExperimentais | None = None,
        sincronizador_git: Any | None = None,
        intervalo_espera_cofre: float | None = None,
        pre_aquecer_modulos: bool | None = None,
        *,
        configurador_tema: Callable[[QApplication], Any] | None = None,
        ao_encerrar_app: Callable[[int], None] | None = None,
    ) -> None:
        inst = QApplication.instance()
        self.app: QApplication = inst if isinstance(inst, QApplication) else QApplication(sys.argv)
        self._encerrar_app: Callable[[int], None] = ao_encerrar_app or self.app.exit

        config_canal = obter_configuracao_canal()
        self.app.setApplicationName(config_canal.nome_aplicativo)
        if configurador_tema is not None:
            configurador_tema(self.app)
        else:
            sys.modules[__name__].configurar_tema_claro_aplicacao(self.app)

        caminho_logo_app = config_canal.obter_caminho_icone_aplicacao()
        self.app.setWindowIcon(QIcon(str(caminho_logo_app)))

        from editor.core.version import VERSION

        self.app.setApplicationVersion(VERSION)

        self._storage: Any | None = storage
        self._gerenciador_sessao: Any | None = gerenciador_sessao
        self._cliente_auth: Any | None = cliente_auth
        self._servico_loja: Any | None = servico_loja
        self._servico_submissao: Any | None = servico_submissao
        self._fabrica_servidor_celular: Any | None = fabrica_servidor_celular
        self._sincronizador_git: Any | None = sincronizador_git
        self._intervalo_espera_cofre: float | None = intervalo_espera_cofre
        self._pre_aquecer_modulos: bool | None = pre_aquecer_modulos
        self._caminho_croqui_local: Path | None = (
            Path(caminho_croqui_local) if caminho_croqui_local is not None else None
        )

        abertura_cls = sys.modules[__name__].TelaDeAbertura
        self.abertura: Any = abertura_cls()
        if self._cliente_auth is not None:
            self.abertura.cliente_auth = self._cliente_auth
        if self._gerenciador_sessao is not None:
            self.abertura.gerenciador_sessao = self._gerenciador_sessao
        self.janela_principal: Any | None = None
        self.janelas_secundarias: list[Any] = []
        self.tela_carregamento: Any | None = None
        self.tarefa: Any | None = None
        self._tarefa_injetada: Any | None = tarefa
        self._diretorio_sessao_mcp: Path | None = diretorio_sessao_mcp
        self._iniciar_rede_mcp: bool = iniciar_rede_mcp
        self._ativar_trava_croqui: bool = (
            iniciar_rede_mcp if ativar_trava_croqui is None else bool(ativar_trava_croqui)
        )
        self._gerenciar_trava_selecao: bool = bool(gerenciar_trava_selecao)
        self.servidor_mcp: Any | None = None
        self._logout_em_andamento: bool = False
        self._modo_smoke_test: bool = False
        self._tarefas_logout: list[TarefaEncerrarSessao] = []
        self.flags_experimentais: FlagsExperimentais = (
            flags_experimentais if flags_experimentais is not None else FlagsExperimentais()
        )
        self._gerenciador_agente_ia_proprio: bool = (
            self.flags_experimentais.acp and gerenciador_agente_ia is None
        )
        self.gerenciador_agente_ia: Any | None = (
            self._inicializar_gerenciador_agente_ia(gerenciador_agente_ia)
            if self.flags_experimentais.acp
            else None
        )
        self._conectado_about_to_quit: bool = True
        self._abertura_conectada: bool = False
        self._tarefa_conectada: QObject | None = None

        self.app.aboutToQuit.connect(self.encerrar_servidores_locais)
        if self.gerenciador_agente_ia is not None and (
            self._iniciar_rede_mcp or gerenciador_agente_ia is not None
        ):
            self.gerenciador_agente_ia.aquecer_se_configurado()
        self.iniciar_inicializacao()

    def _inicializar_gerenciador_agente_ia(self, injetado: Any | None) -> Any:
        if injetado is not None:
            return injetado
        from editor.ia.catalogo_acp import GestorCatalogoAcp
        from editor.ia.gerenciador_agente_ia import GerenciadorAgenteIa
        from editor.ia.preferencias_ia import RepositorioPreferenciasIa

        dir_base: Path | None = None
        if self._storage is not None and hasattr(self._storage, "obter_diretorio_base"):
            cand = self._storage.obter_diretorio_base()
            if isinstance(cand, Path):
                dir_base = cand
        if dir_base is None and isinstance(self._diretorio_sessao_mcp, Path):
            dir_base = self._diretorio_sessao_mcp
        return GerenciadorAgenteIa(
            catalogo=GestorCatalogoAcp(diretorio_base=dir_base),
            repositorio_preferencias=RepositorioPreferenciasIa(diretorio_base=dir_base),
            parent=self.app,
        )

    def iniciar_inicializacao(self) -> None:
        """Inicia ou reinicia a tarefa de inicialização e sincronização."""
        tarefa_anterior = self.tarefa
        if (
            tarefa_anterior is not None
            and isinstance(tarefa_anterior, QThread)
            and tarefa_anterior.isRunning()
        ):
            if hasattr(tarefa_anterior, "solicitar_cancelamento"):
                tarefa_anterior.solicitar_cancelamento()
            tarefa_anterior.wait(2000)
        if self._tarefa_injetada is not None:
            self.tarefa = self._tarefa_injetada
            self._tarefa_injetada = None
        else:
            tarefa_cls = sys.modules[__name__].TarefaInicializacao
            kwargs_tarefa: dict[str, Any] = {}
            if self._storage is not None:
                kwargs_tarefa["storage"] = self._storage
            if self._gerenciador_sessao is not None:
                kwargs_tarefa["gerenciador_sessao"] = self._gerenciador_sessao
            if self._cliente_auth is not None:
                kwargs_tarefa["cliente_auth"] = self._cliente_auth
            if self._servico_loja is not None:
                kwargs_tarefa["servico_loja"] = self._servico_loja
            if self._sincronizador_git is not None:
                kwargs_tarefa["sincronizador_git"] = self._sincronizador_git
            if self._intervalo_espera_cofre is not None:
                kwargs_tarefa["intervalo_espera_cofre"] = self._intervalo_espera_cofre
            if self._pre_aquecer_modulos is not None:
                kwargs_tarefa["pre_aquecer_modulos"] = self._pre_aquecer_modulos
            if self._caminho_croqui_local is not None:
                kwargs_tarefa["sincronizar_git"] = False
                kwargs_tarefa["intervalo_espera_cofre"] = 0.0
                kwargs_tarefa["caminho_croqui_local"] = self._caminho_croqui_local
            if self.flags_experimentais != FlagsExperimentais():
                kwargs_tarefa["flags_experimentais"] = self.flags_experimentais
            self.tarefa = (
                tarefa_cls(ID_CLIENTE_GITHUB, **kwargs_tarefa)
                if kwargs_tarefa
                else tarefa_cls(ID_CLIENTE_GITHUB)
            )
        if (
            hasattr(self.tarefa, "gerenciador_sessao")
            and self.tarefa.gerenciador_sessao is not None
        ):
            self.abertura.gerenciador_sessao = self.tarefa.gerenciador_sessao
        if hasattr(self.tarefa, "cliente_auth") and self.tarefa.cliente_auth is not None:
            self.abertura.cliente_auth = self.tarefa.cliente_auth
        self._desconectar_tarefa_atual()
        self.tarefa.status.connect(self.abertura.atualizar_status)
        self.tarefa.progresso.connect(self.abertura.atualizar_progresso)
        self.tarefa.mostrar_progresso.connect(self.abertura.exibir_barra_progresso)
        self.tarefa.solicitar_login_ui.connect(self.abertura.iniciar_fluxo_login)
        self.tarefa.atualizacao_disponivel.connect(self.ao_detectar_atualizacao)
        self.tarefa.sucesso.connect(self.executar_selecao)
        if hasattr(self.tarefa, "schema_incompativel"):
            self.tarefa.schema_incompativel.connect(self.mostrar_aviso_schema_incompativel)
        self.tarefa.erro.connect(self.mostrar_erro)
        if isinstance(self.tarefa, QObject):
            self._tarefa_conectada = self.tarefa

        if not self._abertura_conectada:
            self.abertura.login_concluido.connect(self.ao_login_concluido)
            self.abertura.login_cancelado.connect(self.ao_login_cancelado)
            self._abertura_conectada = True

        self.abertura.show()
        self.tarefa.start()

    def _desconectar_tarefa_atual(self) -> None:
        tarefa = self._tarefa_conectada
        if tarefa is None:
            return
        self._tarefa_conectada = None
        tarefa.status.disconnect(self.abertura.atualizar_status)  # type: ignore[attr-defined]
        tarefa.progresso.disconnect(self.abertura.atualizar_progresso)  # type: ignore[attr-defined]
        tarefa.mostrar_progresso.disconnect(self.abertura.exibir_barra_progresso)  # type: ignore[attr-defined]
        tarefa.solicitar_login_ui.disconnect(self.abertura.iniciar_fluxo_login)  # type: ignore[attr-defined]
        tarefa.atualizacao_disponivel.disconnect(self.ao_detectar_atualizacao)  # type: ignore[attr-defined]
        tarefa.sucesso.disconnect(self.executar_selecao)  # type: ignore[attr-defined]
        if hasattr(tarefa, "schema_incompativel"):
            with contextlib.suppress(RuntimeError, TypeError):
                tarefa.schema_incompativel.disconnect(self.mostrar_aviso_schema_incompativel)
        tarefa.erro.disconnect(self.mostrar_erro)  # type: ignore[attr-defined]

    def ao_login_concluido(self, sessao: Any | None) -> None:
        """Persiste a sessão e desbloqueia a tarefa de inicialização."""
        from editor.core.registro_log import obter_logger

        if sessao and self.tarefa:
            logger_main = obter_logger("main")
            logger_main.info("Salvando sessão de %s...", sessao.nome_completo)
            self.tarefa.gerenciador_sessao.salvar_sessao(sessao)
            logger_main.info("Desbloqueando thread de inicialização...")
            self.tarefa.definir_sessao_concluida(sessao)

    def ao_login_cancelado(self) -> None:
        """Cancela a inicialização se o usuário desistir do login."""
        from editor.core.registro_log import obter_logger

        obter_logger("main").warning("Login cancelado pelo usuário.")
        if self.tarefa:
            self.tarefa.definir_sessao_concluida(None)

    def ao_detectar_atualizacao(self, resultado: Any) -> None:
        """
        Exibe a notificação de atualização na Tela de Abertura e configura a ação de atualização.
        """
        if self.tarefa:
            self.abertura.exibir_aviso_atualizacao(
                resultado,
                callback_atualizar=lambda: (
                    self.tarefa.servico_loja.solicitar_instalacao_atualizacao(resultado)
                    if self.tarefa
                    else None
                ),
            )

    def _obter_sessao_ativa(self) -> Any | None:
        """Retorna a `SessaoUsuario` ativa (da tarefa atual ou do gerenciador de sessão)."""
        sessao_tarefa = getattr(self.tarefa, "sessao_usuario", None) if self.tarefa else None
        if sessao_tarefa is not None:
            return sessao_tarefa
        ger_sessao = (
            getattr(self.tarefa, "gerenciador_sessao", None) if self.tarefa else None
        ) or self._gerenciador_sessao
        if ger_sessao is not None and hasattr(ger_sessao, "obter_sessao"):
            return ger_sessao.obter_sessao()
        return None

    def _obter_cliente_auth_ativo(self) -> Any:
        from editor.core.cliente_auth_supabase import ClienteAuthSupabase

        return (
            self._cliente_auth
            or (getattr(self.tarefa, "cliente_auth", None) if self.tarefa else None)
            or ClienteAuthSupabase()
        )

    def _disparar_logout_remoto_assincrono(self, jwt_supabase: str) -> None:
        """Dispara revogação remota de sessão em `QThread` pertencente ao `ControladorAplicativo`."""
        tarefa = TarefaEncerrarSessao(
            self._obter_cliente_auth_ativo(),
            jwt_supabase.strip(),
            parent=self.app,
        )
        self._tarefas_logout.append(tarefa)

        def _limpar(t: TarefaEncerrarSessao = tarefa) -> None:
            if t in self._tarefas_logout:
                self._tarefas_logout.remove(t)
            t.deleteLater()

        tarefa.finished.connect(_limpar)
        tarefa.start()

    def _sair_da_conta_do_portao(self, jwt_supabase: str) -> None:
        """
        Limpa exclusivamente as credenciais de conta (preservando croquis modificados locais),
        encerra o servidor MCP e retorna à `TelaDeAbertura` sem ativar `_logout_em_andamento`.
        """
        self.encerrar_servidor_mcp()
        ger_sessao = (
            getattr(self.tarefa, "gerenciador_sessao", None) if self.tarefa else None
        ) or self._gerenciador_sessao
        if ger_sessao is not None and hasattr(ger_sessao, "limpar_sessao"):
            ger_sessao.limpar_sessao()
        if self.tarefa is not None:
            self.tarefa.sessao_usuario = None
        self._disparar_logout_remoto_assincrono(jwt_supabase)
        self._logout_em_andamento = False
        self.iniciar_inicializacao()
        self.app.setQuitOnLastWindowClosed(True)

    def _executar_portao_exclusao_agendada(self, sessao: Any) -> None:
        """Exibe o portão bloqueante de carência (7 dias) antes de qualquer janela do Editor."""
        from editor.views.dialogos.dialogo_conta_exclusao_agendada import (
            DialogoContaExclusaoAgendada,
            ResultadoPortaoExclusao,
        )

        if self.abertura:
            self.abertura.close()

        dialogo = DialogoContaExclusaoAgendada(
            exclusao_agendada_em=str(sessao.exclusao_agendada_em),
            jwt_supabase=str(sessao.jwt_supabase),
            cliente_auth=self._obter_cliente_auth_ativo(),
            email_usuario=str(getattr(sessao, "email", "") or ""),
        )
        dialogo.exec()

        if dialogo.resultado == ResultadoPortaoExclusao.CANCELOU_EXCLUSAO:
            sessao.exclusao_agendada_em = None
            ger_sessao = (
                getattr(self.tarefa, "gerenciador_sessao", None) if self.tarefa else None
            ) or self._gerenciador_sessao
            if ger_sessao is not None and hasattr(ger_sessao, "salvar_sessao"):
                ger_sessao.salvar_sessao(sessao)
            self.iniciar_inicializacao()
            self.app.setQuitOnLastWindowClosed(True)
            return

        if dialogo.resultado == ResultadoPortaoExclusao.SAIU_DA_CONTA:
            self._sair_da_conta_do_portao(str(sessao.jwt_supabase))
            return

        self.encerrar_servidores_locais()
        self.app.setQuitOnLastWindowClosed(True)
        QApplication.quit()

    def executar_selecao(self) -> None:
        """
        Exibe a Tela de Carregamento como um diálogo modal (ou o portão bloqueante se a conta
        estiver em período de carência de exclusão).
        """
        from editor.core.registro_log import obter_logger

        obter_logger("main").info(
            "Inicialização de dados concluída. Avaliando transição de tela..."
        )
        # Desativa temporariamente quitOnLastWindowClosed durante a transição entre janelas
        # para evitar que o fechamento da abertura/janela anterior ou do diálogo encerre o app.exec()
        self.app.setQuitOnLastWindowClosed(False)

        if self.janela_principal:
            self.janela_principal._forcar_fechamento = True
            self.janela_principal.close()
            self.janela_principal = None

        if not self.tarefa:
            if self.abertura:
                self.abertura.close()
            self.app.setQuitOnLastWindowClosed(True)
            return

        try:
            sessao_ativa = self._obter_sessao_ativa()
            if (
                sessao_ativa is not None
                and isinstance(getattr(sessao_ativa, "exclusao_agendada_em", None), str)
                and sessao_ativa.exclusao_agendada_em.strip()
            ):
                self._executar_portao_exclusao_agendada(sessao_ativa)
                return

            if self._caminho_croqui_local is not None:
                self.mostrar_janela_principal()
                return

            if self.abertura:
                self.abertura.close()

            if self._gerenciar_trava_selecao and getattr(self.app, "servidor_local", None) is None:
                from editor.core.instancia_unica import iniciar_trava_selecao

                setattr(self.app, "servidor_local", iniciar_trava_selecao())

            usuario = self.tarefa.sessao_usuario.nome_completo if self.tarefa.sessao_usuario else ""
            res_compat = getattr(self.tarefa, "resultado_compatibilidade_base", None)
            base_incompativel = bool(res_compat is not None and not res_compat.compativel)
            tela_carregamento_cls = sys.modules[__name__].TelaDeCarregamento
            kwargs_tela: dict[str, Any] = {
                "usuario": usuario,
                "servidor_mcp": self.servidor_mcp,
                "diretorio_sessao_mcp": self._diretorio_sessao_mcp,
                "verificar_trava_croqui": self._ativar_trava_croqui,
                "gerenciador_agente_ia": self.gerenciador_agente_ia,
                "carregar_catalogo_ia_automatico": self._iniciar_rede_mcp,
                "flags_experimentais": self.flags_experimentais,
            }
            if base_incompativel:
                kwargs_tela["base_incompativel"] = True
            self.tela_carregamento = tela_carregamento_cls(
                self.tarefa.storage,
                **kwargs_tela,
            )

            if hasattr(self.tela_carregamento, "garantir_servidor_mcp"):
                srv = self.tela_carregamento.garantir_servidor_mcp(
                    iniciar_rede=self._iniciar_rede_mcp
                )
                if srv is not None and hasattr(srv, "parar"):
                    self.servidor_mcp = srv

            self.tela_carregamento.solicitar_logout.connect(self.ao_solicitar_logout)

            resultado = self.tela_carregamento.exec()
            print(f"📋 [Main] TelaDeCarregamento finalizou com resultado: {resultado}")
            if resultado == QDialog.DialogCode.Accepted:
                self.mostrar_janela_principal()
            elif self._logout_em_andamento:
                self._logout_em_andamento = False
                self.app.setQuitOnLastWindowClosed(True)
            else:
                # Se cancelar na tela de seleção, sai do app
                print("👋 [Main] Aplicação encerrada pelo usuário a partir da TelaDeCarregamento.")
                self.encerrar_servidores_locais()
                self.app.setQuitOnLastWindowClosed(True)
                QApplication.quit()
        except Exception as erro:
            self._tratar_falha_fatal_transicao(erro, etapa="executar_selecao")

    def ao_solicitar_logout(self) -> None:
        """Encerra servidor MCP, reinicia a inicialização e exibe a Tela de Abertura para novo login."""
        self.encerrar_servidor_mcp()
        self._logout_em_andamento = True
        self.iniciar_inicializacao()

    def mostrar_janela_principal(self) -> None:
        """
        Cria e exibe a Janela Principal do Editor.
        """
        self.app.setQuitOnLastWindowClosed(False)
        if self.janela_principal:
            self.janela_principal._forcar_fechamento = True
            self.janela_principal.close()
            self.janela_principal = None

        try:
            from editor.core.carregador_croqui import PacoteCroquiCarregado
            from editor.core.workspace import ExperimentalWorkspace, LocalRepoWorkspace
            from editor.legacy_views.area_principal import JanelaPrincipal

            if self._caminho_croqui_local is not None and self.tarefa:
                workspace: Any = LocalRepoWorkspace(self._caminho_croqui_local)
                cand_pacote = getattr(self.tarefa, "pacote_croqui_inicial", None)
                pacote_inicial = (
                    cand_pacote if isinstance(cand_pacote, PacoteCroquiCarregado) else None
                )
                setattr(self.tarefa, "pacote_croqui_inicial", None)
            else:
                if (
                    not self.tela_carregamento
                    or not self.tela_carregamento.caminho_croqui_selecionado
                    or not self.tarefa
                ):
                    if self.abertura:
                        self.abertura.close()
                    self.app.setQuitOnLastWindowClosed(True)
                    return
                workspace = ExperimentalWorkspace(self.tela_carregamento.caminho_croqui_selecionado)
                cand_pacote = getattr(self.tela_carregamento, "pacote_croqui_selecionado", None)
                pacote_inicial = (
                    cand_pacote if isinstance(cand_pacote, PacoteCroquiCarregado) else None
                )
                setattr(self.tela_carregamento, "pacote_croqui_selecionado", None)

            self._liberar_servidor_local_app()
            self.janela_principal = JanelaPrincipal(
                storage=self.tarefa.storage,
                auth=getattr(self.tarefa, "gerenciador_sessao", None),
                workspace=workspace,
                iniciar_rede_mcp=self._iniciar_rede_mcp,
                diretorio_sessao_mcp=self._diretorio_sessao_mcp,
                servidor_mcp=self.servidor_mcp,
                callback_abrir_croqui_mcp=self.abrir_croqui_via_mcp,
                servico_submissao=self._servico_submissao,
                fabrica_servidor_celular=self._fabrica_servidor_celular,
                servico_loja=self._servico_loja,
                ativar_trava_croqui=self._ativar_trava_croqui,
                pacote_croqui=pacote_inicial,
                adiar_recuperacao_sessao=True,
                gerenciador_agente_ia=self.gerenciador_agente_ia,
                flags_experimentais=self.flags_experimentais,
            )
            if getattr(self.janela_principal, "servidor_mcp", None) is not None:
                self.servidor_mcp = self.janela_principal.servidor_mcp
            self._conectar_janela_gerenciada(self.janela_principal)
            # Conecta o sinal para permitir voltar para a seleção
            self.janela_principal.solicitar_abrir_novo.connect(self.executar_selecao)
            self.janela_principal.show()
            if self.abertura:
                self.abertura.close()
            self.janela_principal.processar_recuperacao_sessao_pendente()
            self.app.setQuitOnLastWindowClosed(True)
        except Exception as erro:
            self._tratar_falha_fatal_transicao(erro, etapa="mostrar_janela_principal")

    def _conectar_janela_gerenciada(self, janela: Any) -> None:
        if hasattr(janela, "janela_fechada"):
            janela.janela_fechada.connect(self._ao_fechar_janela_gerenciada)

    def _ao_fechar_janela_gerenciada(self, janela: Any) -> None:
        if janela in self.janelas_secundarias:
            self.janelas_secundarias.remove(janela)
            return
        if janela is self.janela_principal:
            if self.servidor_mcp is getattr(janela, "servidor_mcp", None):
                self.servidor_mcp = None
            if self.janelas_secundarias:
                promovida = self.janelas_secundarias.pop(0)
                self.janela_principal = promovida
                self.servidor_mcp = getattr(promovida, "servidor_mcp", None)
                promovida.solicitar_abrir_novo.connect(self.executar_selecao)
            else:
                self.janela_principal = None

    def abrir_croqui_via_mcp(
        self, caminho_croqui: Path, iniciar_rede_mcp_janela: bool = True
    ) -> dict[str, Any]:
        """
        Abre um croqui solicitado via ferramenta MCP:
        - Se a conta estiver em período de carência de exclusão, recusa imediatamente.
        - Se não houver janela principal aberta, abre na janela principal atual.
        - Se já houver uma janela principal com outro croqui aberto, instancia uma nova janela independente.
        """
        sessao_ativa = self._obter_sessao_ativa()
        if (
            sessao_ativa is not None
            and isinstance(getattr(sessao_ativa, "exclusao_agendada_em", None), str)
            and sessao_ativa.exclusao_agendada_em.strip()
        ):
            return {
                "janela_aberta": False,
                "nova_janela": False,
                "erro": "conta_exclusao_agendada",
            }

        from editor.core.workspace import ExperimentalWorkspace
        from editor.legacy_views.area_principal import JanelaPrincipal

        storage = self.tarefa.storage if self.tarefa else None
        auth = getattr(self.tarefa, "gerenciador_sessao", None) if self.tarefa else None
        workspace = ExperimentalWorkspace(caminho_croqui)

        if self.janela_principal is None:
            self.app.setQuitOnLastWindowClosed(False)
            if self.tela_carregamento is not None:
                self.tela_carregamento.caminho_croqui_selecionado = caminho_croqui
                self.tela_carregamento.accept()
            if self.janela_principal is None:
                self._liberar_servidor_local_app()
                self.janela_principal = JanelaPrincipal(
                    storage=storage,
                    auth=auth,
                    workspace=workspace,
                    iniciar_rede_mcp=iniciar_rede_mcp_janela,
                    diretorio_sessao_mcp=self._diretorio_sessao_mcp,
                    servidor_mcp=self.servidor_mcp if iniciar_rede_mcp_janela else None,
                    callback_abrir_croqui_mcp=self.abrir_croqui_via_mcp,
                    servico_submissao=self._servico_submissao,
                    fabrica_servidor_celular=self._fabrica_servidor_celular,
                    servico_loja=self._servico_loja,
                    ativar_trava_croqui=self._ativar_trava_croqui,
                    gerenciador_agente_ia=self.gerenciador_agente_ia,
                    flags_experimentais=self.flags_experimentais,
                )
                if getattr(self.janela_principal, "servidor_mcp", None) is not None:
                    self.servidor_mcp = self.janela_principal.servidor_mcp
                self._conectar_janela_gerenciada(self.janela_principal)
                self.janela_principal.solicitar_abrir_novo.connect(self.executar_selecao)
                self.janela_principal.show()
            self.app.setQuitOnLastWindowClosed(True)
            return {"janela_aberta": True, "nova_janela": False}

        nova_janela = JanelaPrincipal(
            storage=storage,
            auth=auth,
            workspace=workspace,
            iniciar_rede_mcp=iniciar_rede_mcp_janela,
            diretorio_sessao_mcp=self._diretorio_sessao_mcp,
            callback_abrir_croqui_mcp=self.abrir_croqui_via_mcp,
            servico_submissao=self._servico_submissao,
            fabrica_servidor_celular=self._fabrica_servidor_celular,
            servico_loja=self._servico_loja,
            ativar_trava_croqui=self._ativar_trava_croqui,
            gerenciador_agente_ia=self.gerenciador_agente_ia,
            flags_experimentais=self.flags_experimentais,
        )
        self._conectar_janela_gerenciada(nova_janela)
        self.janelas_secundarias.append(nova_janela)
        nova_janela.show()
        return {"janela_aberta": True, "nova_janela": True}

    def encerrar_servidor_mcp(self) -> None:
        """Encerra o servidor MCP primário compartilhado e os das janelas secundárias da aplicação."""
        srv_carregamento = getattr(self.tela_carregamento, "servidor_mcp", None)
        if (
            srv_carregamento is not None
            and srv_carregamento is not self.servidor_mcp
            and hasattr(srv_carregamento, "parar")
        ):
            srv_carregamento.parar()
        if self.servidor_mcp is not None and hasattr(self.servidor_mcp, "parar"):
            self.servidor_mcp.parar()
            self.servidor_mcp = None
        for janela_sec in list(self.janelas_secundarias):
            srv_sec = getattr(janela_sec, "servidor_mcp", None)
            if srv_sec is not None and hasattr(srv_sec, "parar"):
                srv_sec.parar()

    def _liberar_servidor_local_app(self) -> None:
        from editor.core.instancia_unica import encerrar_servidor_local

        encerrar_servidor_local(getattr(self.app, "servidor_local", None))
        setattr(self.app, "servidor_local", None)

    def encerrar_servidores_locais(self) -> None:
        """Encerra o agente ACP compartilhado, o servidor MCP e libera a trava IPC local."""
        if self._conectado_about_to_quit:
            self._conectado_about_to_quit = False
            self.app.aboutToQuit.disconnect(self.encerrar_servidores_locais)
        self._desconectar_tarefa_atual()
        if self._abertura_conectada and self.abertura is not None:
            self._abertura_conectada = False
            self.abertura.login_concluido.disconnect(self.ao_login_concluido)
            self.abertura.login_cancelado.disconnect(self.ao_login_cancelado)
        ger_ia = getattr(self, "gerenciador_agente_ia", None)
        if ger_ia is not None:
            ger_ia.encerrar()
            if self._gerenciador_agente_ia_proprio:
                ger_ia.setParent(None)
                self.gerenciador_agente_ia = None
        self.encerrar_servidor_mcp()
        self._liberar_servidor_local_app()
        if self.tarefa is not None:
            if hasattr(self.tarefa, "solicitar_cancelamento"):
                self.tarefa.solicitar_cancelamento()
            elif hasattr(self.tarefa, "definir_sessao_concluida"):
                self.tarefa.definir_sessao_concluida(None)
            if isinstance(self.tarefa, QThread) and self.tarefa.isRunning():
                self.tarefa.wait(2000)
        for tarefa_logout in list(self._tarefas_logout):
            tarefa_logout.wait(2000)

    def _tratar_falha_fatal_transicao(self, erro: Exception, etapa: str) -> None:
        """
        Captura falhas inesperadas ocorridas após o fechamento da TelaDeAbertura,
        envia ao Sentry, fecha servidores locais e encerra o app exibindo erro visível.
        """
        import traceback

        from editor.core.telemetria import capturar_excecao

        traceback.print_exc(file=sys.stderr)
        capturar_excecao(erro, etapa=etapa, nivel_severidade="fatal", aguardar_envio=True)
        self.encerrar_servidores_locais()
        self.app.setQuitOnLastWindowClosed(True)
        self.mostrar_erro(
            f"Falha crítica ao iniciar o Editor ({etapa}):\n{erro}",
            ja_reportado=True,
        )

    def mostrar_aviso_schema_incompativel(self, mensagem: str) -> None:
        """Exibe aviso amigável sem abrir Issue no Sentry quando o croqui local exige editor mais novo."""
        if self.abertura:
            self.abertura.hide()
        from editor.views.dialogos_mensagem import exibir_aviso

        exibir_aviso(
            None,
            "Atualização Necessária",
            mensagem,
            etapa="editor.main.schema_incompativel_local",
        )
        if self.abertura:
            self.abertura.close()
        QApplication.quit()

    def mostrar_erro(self, mensagem: str, *, ja_reportado: bool | None = None) -> None:
        if self.abertura:
            self.abertura.hide()
        if self._modo_smoke_test:
            print(f"🚨 [SmokeTest] {mensagem}", file=sys.stderr)
            dir_env = os.environ.get("ARESTA_DIRETORIO_DADOS", "").strip()
            if dir_env:
                (Path(dir_env) / ".smoke_test_erro.log").write_text(mensagem, encoding="utf-8")
            if self.abertura:
                self.abertura.close()
            self.encerrar_servidores_locais()
            self._encerrar_app(1)
            return
        from editor.views.dialogos_mensagem import exibir_erro

        reportado_efetivo = (
            ja_reportado
            if ja_reportado is not None
            else bool(getattr(self.tarefa, "erro_ja_reportado", False))
        )
        exibir_erro(
            None,
            "Erro de Inicialização",
            mensagem,
            etapa="editor.main.inicializacao",
            ja_reportado=reportado_efetivo,
        )
        if self.abertura:
            self.abertura.close()
        QApplication.quit()

    def executar(self) -> int:
        return int(self.app.exec())


def _validar_dependencias_internas_smoke() -> dict[str, Any]:
    """
    Valida em tempo de execução dentro do interpretador empacotado que todas as extensões
    C/C++/Rust críticas do Editor importam e executam suas operações base sem erro.
    """
    import acp
    import brotli  # type: ignore[import-untyped]
    import pillow_heif
    import pymupdf as _pymupdf
    import zstandard
    from ddgs import DDGS
    from lxml import html as lxml_html

    from editor.core.serializacao_util import carregar_yaml, serializar_yaml
    from editor.plataforma import validar_dependencias_nativas

    pymupdf_mod: Any = _pymupdf
    _ = (acp.__name__, pillow_heif.__name__, DDGS.__name__)
    doc = pymupdf_mod.open()
    pagina = doc.new_page(width=120, height=80)
    _ = pagina.rect
    doc.close()

    arvore_html = lxml_html.fromstring(
        '<html><body><div class="algo-sr"><a href="https://arestaclimb.com/v">Beta</a></div></body></html>'
    )
    links = arvore_html.xpath('//div[@class="algo-sr"]/a/@href')
    assert links == ["https://arestaclimb.com/v"]

    amostra = b"aresta-smoke-test"
    assert (
        zstandard.ZstdDecompressor().decompress(zstandard.ZstdCompressor().compress(amostra))
        == amostra
    )
    assert brotli.decompress(brotli.compress(amostra)) == amostra
    assert carregar_yaml(serializar_yaml({"ok": True})) == {"ok": True}
    modulos_nativos = validar_dependencias_nativas()

    return {
        "status": "ok",
        "modulos_verificados": [
            "pymupdf",
            "ddgs",
            "lxml",
            "pillow_heif",
            "zstandard",
            "brotli",
            "libyaml",
            "acp",
            *modulos_nativos,
        ],
    }


def _criar_condutor_smoke_acp(
    controlador: ControladorAplicativo,
    dir_dados: Path,
) -> Callable[[], bool] | None:
    """
    Cria o passo incremental do smoke test ACP (`--smoke-test --habilitar-acp`) quando o
    orquestrador gravar `.smoke_acp_comando.json`. Retorna `True` quando o fluxo concluir.
    """
    import json

    arq_cfg = dir_dados / ".smoke_acp_comando.json"
    if not controlador.flags_experimentais.acp or not arq_cfg.is_file():
        return None

    cfg = json.loads(arq_cfg.read_text(encoding="utf-8"))
    id_croqui = str(cfg.get("id_croqui") or "br_mg_smoke_oficial")
    nome_original = str(cfg.get("nome_original") or "Serra do Smoke Test")
    estado_acp: dict[str, Any] = {"etapa": "aguardando_tela"}

    def _resolver_comando() -> tuple[str, list[str]]:
        if cfg.get("comando"):
            return str(cfg["comando"]), [str(a) for a in (cfg.get("args") or ())]
        if getattr(sys, "frozen", False):
            return sys.executable, ["--acp-smoke-agent"]
        return sys.executable, [str(Path(__file__).resolve()), "--acp-smoke-agent"]

    def _passo_acp() -> bool:
        from editor.ia.catalogo_acp import ComandoAgenteResolvido, preparar_comando_subprocesso

        etapa = estado_acp["etapa"]
        ger_ia = controlador.gerenciador_agente_ia
        assert ger_ia is not None

        if etapa == "aguardando_tela":
            tela = controlador.tela_carregamento
            if (
                tela is not None
                and tela.isVisible()
                and controlador.servidor_mcp is not None
                and controlador.servidor_mcp.esta_ativo
            ):
                painel = tela.ao_clicar_criar_com_ia(iniciar_rede_mcp=True)
                assert painel is not None and tela.btn_criar_com_ia.isChecked()
                painel.btn_modo_mcp.click()
                assert painel.paginas_modo.currentIndex() == 1
                painel.btn_modo_chat.click()
                assert painel.paginas_modo.currentIndex() == 0

                cmd_raw, args_raw = _resolver_comando()
                cmd_exe, cmd_args, t_kwargs = preparar_comando_subprocesso(
                    cmd_raw,
                    args_raw,
                    sistema=ger_ia.catalogo.sistema_atual,
                )
                ger_ia.conectar_agente(
                    ComandoAgenteResolvido(
                        agente_id="smoke-acp-pacote",
                        nome_exibicao="Agente ACP Smoke",
                        comando=cmd_exe,
                        args=cmd_args,
                        transport_kwargs=t_kwargs,
                    ),
                    persistir_preferencia=False,
                )
                estado_acp["etapa"] = "aguardando_sessao_tela"
            return False

        if etapa == "aguardando_sessao_tela":
            tela = controlador.tela_carregamento
            assert tela is not None and tela.painel_agente_ia is not None
            sessao_tela = ger_ia.obter_sessao_janela(tela._chave_sessao_ia)
            if sessao_tela is not None and not sessao_tela.em_andamento:
                tela.painel_agente_ia.despachar_prompt_programatico(
                    "SMOKE:MCP:aresta_listar_croquis:{}"
                )
                estado_acp["etapa"] = "aguardando_listar_tela"
            return False

        if etapa == "aguardando_listar_tela":
            tela = controlador.tela_carregamento
            assert tela is not None and tela.painel_agente_ia is not None
            sessao_tela = ger_ia.obter_sessao_janela(tela._chave_sessao_ia)
            if (
                sessao_tela is not None
                and not sessao_tela.em_andamento
                and len(sessao_tela.transcript) >= 2
            ):
                ultima = sessao_tela.transcript[-1].conteudo
                if "MCP_OK:" not in ultima or id_croqui not in ultima:
                    raise RuntimeError(f"Listagem ACP na tela inicial falhou: {ultima}")
                tela.painel_agente_ia.despachar_prompt_programatico(
                    f'SMOKE:MCP:aresta_importar_croqui_oficial:{{"id_oficial": "{id_croqui}"}}'
                )
                estado_acp["etapa"] = "aguardando_janela"
            return False

        if etapa == "aguardando_janela":
            janela = controlador.janela_principal
            if janela is not None and janela.isVisible() and janela.painel_agente_ia is not None:
                sessao_j = ger_ia.obter_sessao_janela(janela._chave_sessao_ia)
                if (
                    sessao_j is not None
                    and not sessao_j.em_andamento
                    and len(sessao_j.transcript) >= 4
                ):
                    if sessao_j.politica.id_croqui_sessao != id_croqui:
                        raise RuntimeError(
                            f"Política ACP pós-handoff divergente: {sessao_j.politica.id_croqui_sessao}"
                        )
                    janela.painel_agente_ia.despachar_prompt_programatico(
                        'SMOKE:MCP:aresta_alterar_campo:{"caminho": "", "campo": "nome", "valor": "Serra Smoke ACP"}'
                    )
                    estado_acp["etapa"] = "aguardando_edicao_janela"
            return False

        if etapa == "aguardando_edicao_janela":
            janela = controlador.janela_principal
            assert janela is not None and janela.painel_agente_ia is not None
            sessao_j = ger_ia.obter_sessao_janela(janela._chave_sessao_ia)
            if sessao_j is not None and not sessao_j.em_andamento and len(sessao_j.transcript) >= 6:
                assert janela.croqui_model is not None
                nome_pos_edicao = janela.croqui_model.obter_croqui_readonly().nome
                if nome_pos_edicao != "Serra Smoke ACP":
                    raise RuntimeError(
                        f"Edição MCP via ACP não refletida no modelo: {nome_pos_edicao!r}"
                    )
                botoes_undo = janela.painel_agente_ia.widget_conteudo.botoes_desfazer_turno
                if not botoes_undo:
                    raise RuntimeError("Botão 'Desfazer ações deste turno' ausente pós-edição ACP.")
                botoes_undo[-1].click()
                nome_pos_undo = janela.croqui_model.obter_croqui_readonly().nome
                if nome_pos_undo != nome_original:
                    raise RuntimeError(
                        f"Undo por turno não restaurou nome original: {nome_pos_undo!r}"
                    )
                janela.painel_agente_ia.despachar_prompt_programatico("SMOKE:TERMINAL:whoami")
                estado_acp["etapa"] = "aguardando_terminal_negado"
            return False

        if etapa == "aguardando_terminal_negado":
            janela = controlador.janela_principal
            assert janela is not None
            sessao_j = ger_ia.obter_sessao_janela(janela._chave_sessao_ia)
            if sessao_j is not None and not sessao_j.em_andamento and len(sessao_j.transcript) >= 8:
                ultima = sessao_j.transcript[-1].conteudo
                if "TERMINAL_BLOQUEADO" not in ultima:
                    raise RuntimeError(f"Política fail-closed não bloqueou run_command: {ultima}")
                rel_acp = {
                    "status": "ok",
                    "agente_conectado": ger_ia.nome_agente_ativo,
                    "handoff_preservado": True,
                    "edicao_mcp_e_undo": True,
                    "terminal_bloqueado": True,
                }
                (dir_dados / ".smoke_test_acp_concluido.json").write_text(
                    json.dumps(rel_acp, ensure_ascii=False),
                    encoding="utf-8",
                )
                return True
            return False

        return False

    return _passo_acp


def _instalar_condutor_smoke_test(
    controlador: ControladorAplicativo,
    timeout_segundos: float = 40.0,
    *,
    obter_modal_ativo: Callable[[], Any] = QApplication.activeModalWidget,
) -> Any:
    """
    Instala um temporizador não-bloqueante para conduzir o login OTP na TelaDeAbertura
    e aguardar o sinal de conclusão do orquestrador externo durante --smoke-test.
    """
    import json
    import time

    from PySide6.QtCore import QTimer

    from editor.core.storage import GerenciadorCaminhos

    controlador._modo_smoke_test = True
    if controlador.tarefa is not None and hasattr(controlador.tarefa, "intervalo_espera_cofre"):
        controlador.tarefa.intervalo_espera_cofre = 0.0

    dir_env = os.environ.get("ARESTA_DIRETORIO_DADOS", "").strip()
    dir_dados = Path(dir_env) if dir_env else GerenciadorCaminhos().obter_diretorio_base()
    prazo = time.monotonic() + timeout_segundos
    estado = {"otp_solicitado": False, "otp_validado": False, "concluido": False}
    passo_acp = _criar_condutor_smoke_acp(controlador, dir_dados)

    timer = QTimer(controlador.app)
    timer.setInterval(25)

    def _pulso() -> None:
        if time.monotonic() > prazo:
            estado["concluido"] = True
            timer.stop()
            print("🚨 [SmokeTest] Tempo limite excedido.", file=sys.stderr)
            controlador.encerrar_servidores_locais()
            controlador._encerrar_app(2)
            return

        modal = obter_modal_ativo()
        if isinstance(modal, QMessageBox):
            estado["concluido"] = True
            timer.stop()
            print(f"🚨 [SmokeTest] QMessageBox inesperado: {modal.text()}", file=sys.stderr)
            modal.reject()
            controlador.encerrar_servidores_locais()
            controlador._encerrar_app(1)
            return

        abertura = controlador.abertura
        if (
            not estado["otp_solicitado"]
            and abertura is not None
            and abertura.isVisible()
            and abertura.auth_container.isVisible()
            and abertura.container_auth_selecao.isVisible()
        ):
            estado["otp_solicitado"] = True
            abertura.mostrar_formulario_email()
            abertura.edit_email.setText("smoke@arestaclimb.com")
            abertura.solicitar_otp()
            return

        if (
            not estado["otp_validado"]
            and abertura is not None
            and abertura.isVisible()
            and abertura.container_auth_codigo.isVisible()
            and abertura.btn_validar_codigo.isEnabled()
        ):
            estado["otp_validado"] = True
            abertura.edit_codigo.setText("123456")
            abertura.validar_otp()
            return

        if passo_acp is not None:
            try:
                concluiu_acp = passo_acp()
            except Exception as exc_acp:
                from editor.core.registro_log import obter_logger

                estado["concluido"] = True
                timer.stop()
                msg_erro = f"Falha no condutor smoke ACP: {exc_acp}"
                obter_logger("main").error("%s", msg_erro)
                print(f"🚨 [SmokeTest] {msg_erro}", file=sys.stderr)
                (dir_dados / ".smoke_test_erro.log").write_text(msg_erro, encoding="utf-8")
                if controlador.tela_carregamento is not None:
                    controlador.tela_carregamento.reject()
                if controlador.janela_principal is not None:
                    controlador.janela_principal._forcar_fechamento = True
                    controlador.janela_principal.close()
                controlador.encerrar_servidores_locais()
                controlador._encerrar_app(1)
                return
            if concluiu_acp:
                estado["concluido"] = True
                timer.stop()
                relatorio = _validar_dependencias_internas_smoke()
                (dir_dados / ".smoke_test_concluido.json").write_text(
                    json.dumps(relatorio, ensure_ascii=False),
                    encoding="utf-8",
                )
                assert controlador.janela_principal is not None
                controlador.janela_principal._forcar_fechamento = True
                controlador.janela_principal.close()
                controlador.encerrar_servidores_locais()
                controlador.app.quit()
            return

        if (
            controlador.janela_principal is not None
            and (dir_dados / ".encerrar_smoke_test").is_file()
        ):
            estado["concluido"] = True
            timer.stop()
            relatorio = _validar_dependencias_internas_smoke()
            (dir_dados / ".smoke_test_concluido.json").write_text(
                json.dumps(relatorio, ensure_ascii=False),
                encoding="utf-8",
            )
            controlador.janela_principal._forcar_fechamento = True
            controlador.janela_principal.close()
            controlador.encerrar_servidores_locais()
            controlador.app.quit()

    timer.timeout.connect(_pulso)
    timer.start()
    return timer


def main(
    argv: list[str] | None = None,
    fabrica_controlador: Callable[..., ControladorAplicativo] | None = None,
    *,
    entrada_stdio: Any | None = None,
) -> None:
    args_brutos = list(argv) if argv is not None else sys.argv[1:]
    if "--mcp-bridge" in args_brutos:
        configurar_streams_utf8(incluir_stdin=True)
        from editor.mcp.bridge import executar_ponte_stdio

        sys.exit(executar_ponte_stdio())

    if "--acp-smoke-agent" in args_brutos:
        configurar_streams_utf8(incluir_stdin=True)
        from editor.ia.agente_acp_smoke import executar_agente_acp_smoke

        sys.exit(executar_agente_acp_smoke([a for a in args_brutos if a != "--acp-smoke-agent"]))

    configurar_streams_utf8()
    flags_experimentais, args_sem_flags = interpretar_flags_experimentais_cli(args_brutos)

    if "--headless" in args_sem_flags:
        args_headless = [arg for arg in args_sem_flags if arg not in ("--headless", "--smoke-test")]
        if not args_headless:
            print(
                "Erro: Informe o caminho do croqui ao utilizar --headless "
                "(ex: editor/main.py --headless database/<id_croqui>).",
                file=sys.stderr,
            )
            sys.exit(1)

        from editor.mcp.sessao_headless import (
            abrir_editor_headless,
            executar_servidor_stdio_headless,
        )

        try:
            with abrir_editor_headless(
                args_headless[0],
                flags_experimentais=flags_experimentais,
            ) as sessao_hl:
                sys.exit(executar_servidor_stdio_headless(sessao_hl, entrada=entrada_stdio))
        except FileNotFoundError as erro_hl:
            print(f"Erro: {erro_hl}", file=sys.stderr)
            sys.exit(1)

    modo_smoke_test = "--smoke-test" in args_sem_flags
    argumentos_posicionais = [arg for arg in args_sem_flags if arg != "--smoke-test"]

    # Inicializa telemetria Sentry com sanitização universal de dados e canal de distribuição
    from editor.core.captura_qt import instalar_captura_mensagens_qt
    from editor.core.configuracao_canal import obter_configuracao_canal
    from editor.core.telemetria import inicializar_telemetria

    config_canal = obter_configuracao_canal()
    inicializar_telemetria(
        ambiente="smoke_ci" if modo_smoke_test else None,
        canal=config_canal.nome_canal,
    )
    instalar_captura_mensagens_qt()
    caminho_icone_app = config_canal.obter_caminho_icone_aplicacao()
    configurar_identidade_processo(
        config_canal.app_user_model_id,
        nome_exibicao=config_canal.nome_aplicativo,
        caminho_icone=caminho_icone_app,
    )

    # Garante a instância global do QApplication
    inst = QApplication.instance()
    app: QApplication = inst if isinstance(inst, QApplication) else QApplication(sys.argv)
    app.setApplicationName(config_canal.nome_aplicativo)
    sys.modules[__name__].configurar_tema_claro_aplicacao(app)

    app.setWindowIcon(QIcon(str(caminho_icone_app)))
    app.processEvents()

    # Verificação de modo LocalRepo: argumento fornecido na linha de comando
    caminho_croqui_local: Path | None = None
    if argumentos_posicionais:
        caminho_str = argumentos_posicionais[0]
        caminho_path = Path(caminho_str).resolve()

        # Se apontar diretamente para o arquivo croqui.yaml, obtém a pasta pai
        if caminho_path.is_file() and caminho_path.name == "croqui.yaml":
            caminho_path = caminho_path.parent

        if caminho_path.is_dir() and (caminho_path / "croqui.yaml").exists():
            caminho_croqui_local = caminho_path
        elif "database" in caminho_str or caminho_str.endswith("croqui.yaml"):
            from editor.views.dialogos_mensagem import exibir_erro

            msg_erro = (
                f"Erro: O caminho especificado '{caminho_str}' não contém um croqui.yaml válido."
            )
            print(msg_erro, file=sys.stderr)
            exibir_erro(
                None,
                "Erro ao Abrir Croqui",
                msg_erro,
                etapa="editor.main.abrir_croqui_cli",
                origem="externa_ambiental",
            )
            sys.exit(1)

    # Previne duplicação por tela de seleção ou por croqui usando QLocalServer / QLocalSocket
    from editor.core.instancia_unica import (
        extrair_id_croqui_de_pasta,
        iniciar_servidor_instancia_unica,
        iniciar_trava_croqui,
        iniciar_trava_selecao,
        obter_nome_servidor_selecao,
        verificar_croqui_ja_aberto,
        verificar_selecao_ja_aberta,
    )

    if modo_smoke_test:
        servidor_local = iniciar_servidor_instancia_unica(
            f"{obter_nome_servidor_selecao()}_Smoke_{os.getpid()}"
        )
    elif caminho_croqui_local is not None:
        id_croqui_local = extrair_id_croqui_de_pasta(caminho_croqui_local)
        if verificar_croqui_ja_aberto(id_croqui_local):
            from editor.views.dialogos_mensagem import exibir_informacao

            msg = (
                f"O croqui '{id_croqui_local}' já está aberto no Aresta Editor. "
                "A janela correspondente foi trazida para o primeiro plano."
            )
            print(msg, file=sys.stderr)
            exibir_informacao(None, "Aresta Editor", msg, etapa="editor.main.instancia_unica")
            sys.exit(0)
        servidor_local = iniciar_trava_croqui(id_croqui_local)
    else:
        if verificar_selecao_ja_aberta():
            from editor.views.dialogos_mensagem import exibir_informacao

            msg = (
                "A tela de seleção do Aresta Editor já está aberta e foi trazida "
                "para o primeiro plano."
            )
            print(msg, file=sys.stderr)
            exibir_informacao(None, "Aresta Editor", msg, etapa="editor.main.instancia_unica")
            sys.exit(0)
        servidor_local = iniciar_trava_selecao()

    setattr(app, "servidor_local", servidor_local)

    # Inicialização Unificada (com Autenticação; sincronização Git apenas no modo padrão)
    construtor_ctrl = fabrica_controlador or ControladorAplicativo
    controlador = (
        construtor_ctrl(
            caminho_croqui_local=caminho_croqui_local,
            ativar_trava_croqui=not modo_smoke_test,
            flags_experimentais=flags_experimentais,
        )
        if caminho_croqui_local is not None
        else construtor_ctrl(
            ativar_trava_croqui=not modo_smoke_test,
            gerenciar_trava_selecao=not modo_smoke_test,
            flags_experimentais=flags_experimentais,
        )
    )
    if modo_smoke_test:
        _instalar_condutor_smoke_test(controlador)
    sys.exit(controlador.executar())


if __name__ == "__main__":  # pragma: no cover
    main()
