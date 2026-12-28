# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Serviço autônomo para gerenciamento de atualizações via Microsoft Store no Windows.
Utiliza a API WinRT `StoreContext`, `Package`, `IAsyncOperation` e `IInitializeWithWindow`
para consulta assíncrona com timeout e instalação híbrida in-app sem bloquear a UI Qt.
"""

from __future__ import annotations

import importlib
import sys
import threading
from collections.abc import Callable
from typing import Any, Protocol

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication

from editor.core.registro_log import obter_logger
from editor.plataforma.contrato import ResultadoAtualizacao, StatusAtualizacao

log = obter_logger("plataforma.windows.servico_loja")

# Valores inteiros canônicos dos enums WinRT (PackageSignatureKind / AsyncStatus / StorePackageUpdateState)
ASSINATURA_PACOTE_STORE: int = 3
ASYNC_STATUS_CANCELED: int = 2
ESTADO_UPDATE_STORE_CONCLUIDO: int = 3
ESTADO_UPDATE_STORE_CANCELADO: int = 4
TIMEOUT_CONSULTA_LOJA_PADRAO: float = 10.0


class ProvedorWinrtLoja(Protocol):
    """Contrato para isolamento determinístico das chamadas PyWinRT da Microsoft Store."""

    def plataforma_eh_windows(self) -> bool: ...
    def obter_pacote_atual(self) -> Any: ...
    def obter_contexto_loja(self) -> Any: ...
    def inicializar_com_janela(self, contexto: Any, hwnd: int) -> None: ...


class ProvedorUiLoja(Protocol):
    """Contrato para isolamento das operações de janela, despacho Qt e abertura da Microsoft Store."""

    def obter_hwnd_janela_ativa(self) -> int | None: ...
    def despachar_na_ui(self, callback: Callable[[], None]) -> None: ...
    def abrir_url_loja(self, url: str) -> bool: ...
    def encerrar_aplicacao(self) -> None: ...


class _ProvedorWinrtLojaSistema:
    """Implementação de produção sobre `winrt.windows.*` e `winrt.runtime.interop`."""

    def __init__(
        self,
        plataforma: str | None = None,
        *,
        carregador_modulo: Callable[[str], Any] = importlib.import_module,
    ) -> None:
        self._plataforma: str = plataforma if plataforma is not None else sys.platform
        self._carregador_modulo: Callable[[str], Any] = carregador_modulo

    def plataforma_eh_windows(self) -> bool:
        return self._plataforma == "win32"

    def obter_pacote_atual(self) -> Any:
        if not self.plataforma_eh_windows():
            raise OSError(15700, "Ambiente não-Windows: identidade de pacote MSIX não suportada.")
        try:
            mod_app = self._carregador_modulo("winrt.windows.applicationmodel")
            return mod_app.Package.current
        except Exception as exc:
            raise OSError(15700, f"Processo sem identidade de pacote: {exc}")

    def obter_contexto_loja(self) -> Any:
        if not self.plataforma_eh_windows():
            raise OSError(15700, "Ambiente não-Windows: StoreContext não suportado.")
        mod_store = self._carregador_modulo("winrt.windows.services.store")
        return mod_store.StoreContext.get_default()

    def inicializar_com_janela(self, contexto: Any, hwnd: int) -> None:
        if not self.plataforma_eh_windows():
            raise OSError(15700, "Ambiente não-Windows: IInitializeWithWindow não suportado.")
        mod_interop = self._carregador_modulo("winrt.runtime.interop")
        mod_interop.initialize_with_window(contexto, hwnd)


class _ProvedorUiLojaQt:
    """Implementação de produção sobre PySide6 para janela ativa, despacho cross-thread e URI da Store."""

    def __init__(
        self,
        *,
        abridor_url: Callable[[QUrl], bool] | None = None,
        encerrador_app: Callable[[], None] | None = None,
        obter_app: Callable[[], Any] | None = None,
        obter_janela_ativa: Callable[[], Any] | None = None,
        listar_janelas_topo: Callable[[], list[Any]] | None = None,
    ) -> None:
        self._abridor_url: Callable[[QUrl], bool] = abridor_url or QDesktopServices.openUrl
        self._encerrador_app: Callable[[], None] = encerrador_app or QApplication.quit
        self._obter_app: Callable[[], Any] = obter_app or QApplication.instance
        self._obter_janela_ativa: Callable[[], Any] = (
            obter_janela_ativa or QApplication.activeWindow
        )
        self._listar_janelas_topo: Callable[[], list[Any]] = (
            listar_janelas_topo or QApplication.topLevelWidgets
        )

    def obter_hwnd_janela_ativa(self) -> int | None:
        janela = self._obter_janela_ativa()
        if janela is None:
            for candidata in self._listar_janelas_topo():
                if candidata.isVisible():
                    janela = candidata
                    break
        if janela is None:
            return None
        hwnd = int(janela.winId())
        return hwnd if hwnd > 0 else None

    def despachar_na_ui(self, callback: Callable[[], None]) -> None:
        app = self._obter_app()
        if app is not None:
            QTimer.singleShot(0, app, callback)
        else:
            callback()

    def abrir_url_loja(self, url: str) -> bool:
        return bool(self._abridor_url(QUrl(url)))

    def encerrar_aplicacao(self) -> None:
        self._encerrador_app()


def _reportar_erro_sentry(erro: BaseException, *, etapa: str, mensagem: str) -> None:
    from editor.core.telemetria import reportar_erro

    reportar_erro(erro, etapa=etapa, mensagem=mensagem)


def _aguardar_operacao_winrt(operacao: Any, timeout_segundos: float) -> Any:
    """
    Aguarda a conclusão de uma `IAsyncOperation` do PyWinRT registrando callback em `.completed`
    com tempo limite explícito, sem exigir criação de event loop `asyncio`.
    """
    evento = threading.Event()
    estado: dict[str, Any] = {}

    def _ao_concluir(_op: Any, status: Any) -> None:
        estado["status"] = status
        evento.set()

    operacao.completed = _ao_concluir
    if not evento.wait(timeout=timeout_segundos):
        raise TimeoutError(
            f"Tempo limite excedido ({timeout_segundos:.1f}s) aguardando operação da Microsoft Store."
        )

    if int(estado["status"]) == ASYNC_STATUS_CANCELED:
        raise RuntimeError("Consulta de atualização da Microsoft Store foi cancelada.")
    return operacao.get_results()


class ServicoLoja:
    """
    Serviço autônomo (Library-First) para gerenciamento de atualizações via Microsoft Store.
    Fornece verificação assíncrona, estratégia híbrida de instalação e bypass fora da Store.
    """

    ID_PRODUTO_PADRAO = "9N6CQNH78WN8"  # ID oficial do produto na Microsoft Store

    def __init__(
        self,
        id_produto: str | None = None,
        *,
        provedor_winrt: ProvedorWinrtLoja | None = None,
        provedor_ui: ProvedorUiLoja | None = None,
        relator_erro: Callable[..., None] | None = None,
        timeout_consulta_segundos: float = TIMEOUT_CONSULTA_LOJA_PADRAO,
    ) -> None:
        self.id_produto: str = id_produto or self.ID_PRODUTO_PADRAO
        self._provedor_winrt: ProvedorWinrtLoja = provedor_winrt or _ProvedorWinrtLojaSistema()
        self._provedor_ui: ProvedorUiLoja = provedor_ui or _ProvedorUiLojaQt()
        self._relator_erro: Callable[..., None] = relator_erro or _reportar_erro_sentry
        self._timeout_consulta_segundos: float = timeout_consulta_segundos
        self._operacao_instalacao_ativa: Any | None = None

    def possui_identidade_pacote(self) -> bool:
        """
        Verifica se o processo atual está executando dentro de um pacote MSIX assinado pela
        Microsoft Store (`PackageSignatureKind.STORE`), ignorando dev local e canal Beta sideloaded.
        """
        try:
            pacote = self._provedor_winrt.obter_pacote_atual()
            if pacote is None or not bool(pacote.id.name):
                return False
            return int(pacote.signature_kind) == ASSINATURA_PACOTE_STORE
        except Exception as exc:
            from editor.core.registro_log import obter_logger

            obter_logger("servico_loja").warning("Pacote MSIX da Store não detectado: %s", exc)
            return False

    def verificar_atualizacoes_disponiveis(self) -> ResultadoAtualizacao:
        """
        Consulta a Microsoft Store por atualizações disponíveis aguardando a `IAsyncOperation`.
        Fora da Microsoft Store (dev local ou canal Beta AppInstaller), retorna NAO_APLICAVEL.
        """
        if not self.possui_identidade_pacote():
            return ResultadoAtualizacao(
                status=StatusAtualizacao.NAO_APLICAVEL,
                mensagem="Executando fora do ambiente Microsoft Store (bypass ativo).",
            )

        try:
            contexto = self._provedor_winrt.obter_contexto_loja()
            operacao = contexto.get_app_and_optional_store_package_updates_async()
            updates = list(_aguardar_operacao_winrt(operacao, self._timeout_consulta_segundos))

            if not updates:
                return ResultadoAtualizacao(
                    status=StatusAtualizacao.SEM_ATUALIZACAO,
                    mensagem="O aplicativo está na versão mais recente.",
                )

            eh_obrigatoria = any(bool(u.mandatory) for u in updates)
            primeiro_update = updates[0]

            versao_str: str | None = None
            try:
                pkg_version = primeiro_update.package.id.version
                versao_str = (
                    f"{pkg_version.major}.{pkg_version.minor}."
                    f"{pkg_version.build}.{pkg_version.revision}"
                )
            except Exception as exc_ver:
                from editor.core.registro_log import obter_logger

                obter_logger("servico_loja").warning(
                    "Falha ao ler versão do pacote na Microsoft Store: %s", exc_ver
                )

            status = (
                StatusAtualizacao.ATUALIZACAO_OBRIGATORIA
                if eh_obrigatoria
                else StatusAtualizacao.ATUALIZACAO_DISPONIVEL
            )

            return ResultadoAtualizacao(
                status=status,
                versao_disponivel=versao_str,
                mensagem="Nova versão disponível na Microsoft Store.",
                pacotes_atualizacao=updates,
            )

        except Exception as e:
            log.warning("Erro ao consultar atualizações na Microsoft Store: %s", e)
            self._relator_erro(
                e,
                etapa="microsoft_store_verificar_atualizacao",
                mensagem="Erro ao consultar atualizações na Microsoft Store",
            )
            return ResultadoAtualizacao(
                status=StatusAtualizacao.ERRO_CHECAGEM,
                mensagem=f"Erro ao consultar a Microsoft Store: {e!s}",
            )

    def _processar_conclusao_instalacao(self, operacao: Any, status_op: Any) -> None:
        """Trata o resultado da `IAsyncOperationWithProgress` na thread principal Qt."""
        self._operacao_instalacao_ativa = None
        if int(status_op) == ASYNC_STATUS_CANCELED:
            return
        try:
            resultado_op = operacao.get_results()
            estado_geral = int(resultado_op.overall_state)
            if estado_geral in (
                ESTADO_UPDATE_STORE_CONCLUIDO,
                ESTADO_UPDATE_STORE_CANCELADO,
            ):
                return
            raise RuntimeError(
                f"Instalação in-app da Microsoft Store terminou com estado {estado_geral}."
            )
        except Exception as exc_async:
            log.warning("Falha assíncrona na instalação in-app pela Microsoft Store: %s", exc_async)
            self._relator_erro(
                exc_async,
                etapa="microsoft_store_conclusao_instalacao",
                mensagem="Falha assíncrona na instalação in-app pela Microsoft Store; acionando fallback.",
            )
            self.abrir_pagina_na_loja()

    def solicitar_instalacao_atualizacao(
        self, resultado: ResultadoAtualizacao | None = None, parent_hwnd: int | None = None
    ) -> bool:
        """
        Executa a instalação da atualização adotando a estratégia híbrida:
        1. Associa `StoreContext` ao `HWND` da janela ativa via `IInitializeWithWindow` e aciona
           `request_download_and_install_store_package_updates_async` sem bloquear a UI Qt.
        2. Em falha síncrona/assíncrona ou ausência de `HWND` válido, reporta ao Sentry e faz
           fallback abrindo o protocolo `ms-windows-store://`.
        """
        try:
            pacotes = list(resultado.pacotes_atualizacao) if resultado else []
            if not pacotes:
                res = self.verificar_atualizacoes_disponiveis()
                pacotes = list(res.pacotes_atualizacao)

            if not pacotes:
                return self.abrir_pagina_na_loja()

            hwnd = (
                int(parent_hwnd)
                if isinstance(parent_hwnd, int) and parent_hwnd > 0
                else self._provedor_ui.obter_hwnd_janela_ativa()
            )
            if not hwnd or hwnd <= 0:
                raise RuntimeError(
                    "Janela ativa sem HWND válido para ancorar diálogo in-app da Microsoft Store."
                )

            contexto = self._provedor_winrt.obter_contexto_loja()
            self._provedor_winrt.inicializar_com_janela(contexto, hwnd)
            operacao = contexto.request_download_and_install_store_package_updates_async(pacotes)
            self._operacao_instalacao_ativa = operacao

            def _ao_concluir_instalacao(op_concluida: Any, status_op: Any) -> None:
                self._provedor_ui.despachar_na_ui(
                    lambda: self._processar_conclusao_instalacao(op_concluida, status_op)
                )

            operacao.completed = _ao_concluir_instalacao
            return True
        except Exception as exc_inst:
            log.warning("Falha ao iniciar instalação in-app pela Microsoft Store: %s", exc_inst)
            self._relator_erro(
                exc_inst,
                etapa="microsoft_store_solicitar_instalacao",
                mensagem="Falha ao iniciar instalação in-app pela Microsoft Store; acionando fallback.",
            )
            return self.abrir_pagina_na_loja()

    def abrir_pagina_na_loja(self, id_produto: str | None = None) -> bool:
        """
        Abre a página do produto diretamente na Microsoft Store via protocolo URI e encerra o app.
        """
        pid = id_produto or self.id_produto
        url_loja = f"ms-windows-store://pdp/?ProductId={pid}"
        aberto = self._provedor_ui.abrir_url_loja(url_loja)
        self._provedor_ui.encerrar_aplicacao()
        return aberto
