# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca test-only de Fakes determinísticos para o contrato PyWinRT e UI
da Microsoft Store (`editor.plataforma.windows.servico_loja`).

Espelha fielmente os tipos reais de `winrt-Windows.ApplicationModel`,
`winrt-Windows.Services.Store`, `winrt-Windows.Foundation` e `winrt.runtime.interop`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any


class AssinaturaPacoteFake(IntEnum):
    """Espelho determinístico de `winrt.windows.applicationmodel.PackageSignatureKind`."""

    NONE = 0
    DEVELOPER = 1
    ENTERPRISE = 2
    STORE = 3
    SYSTEM = 4


class StatusAsyncWinrtFake(IntEnum):
    """Espelho determinístico de `winrt.windows.foundation.AsyncStatus`."""

    STARTED = 0
    COMPLETED = 1
    CANCELED = 2
    ERROR = 3


class EstadoUpdateStoreFake(IntEnum):
    """Espelho determinístico de `winrt.windows.services.store.StorePackageUpdateState`."""

    PENDING = 0
    DOWNLOADING = 1
    DEPLOYING = 2
    COMPLETED = 3
    CANCELED = 4
    OTHER_ERROR = 5
    ERROR_LOW_BATTERY = 6
    ERROR_WI_FI_RECOMMENDED = 7
    ERROR_WI_FI_REQUIRED = 8


@dataclass(frozen=True)
class VersaoPacoteFake:
    """Espelho de `Windows.ApplicationModel.PackageVersion`."""

    major: int = 1
    minor: int = 0
    build: int = 0
    revision: int = 0


@dataclass(frozen=True)
class IdPacoteFake:
    """Espelho de `Windows.ApplicationModel.PackageId`."""

    name: str = "ArestaClimbApps.EditorArestaClimb"
    version: VersaoPacoteFake | None = field(default_factory=VersaoPacoteFake)


@dataclass(frozen=True)
class PacoteWinrtFake:
    """Espelho de `Windows.ApplicationModel.Package`."""

    id: IdPacoteFake = field(default_factory=IdPacoteFake)
    signature_kind: AssinaturaPacoteFake = AssinaturaPacoteFake.STORE


@dataclass(frozen=True)
class AtualizacaoPacoteStoreFake:
    """Espelho de `Windows.Services.Store.StorePackageUpdate` (propriedade real `.mandatory`)."""

    package: PacoteWinrtFake = field(default_factory=PacoteWinrtFake)
    mandatory: bool = False


@dataclass(frozen=True)
class ResultadoInstalacaoStoreFake:
    """Espelho de `Windows.Services.Store.StorePackageUpdateResult`."""

    overall_state: EstadoUpdateStoreFake = EstadoUpdateStoreFake.COMPLETED


class OperacaoAssincronaWinrtFake:
    """
    Espelho determinístico de `IAsyncOperation` / `IAsyncOperationWithProgress`.

    - Se `concluir_ao_registrar=True` (padrão), atribuir `op.completed = handler`
      invoca imediatamente o callback com o `status` configurado (comportamento
      documentado de `IAsyncOperation::put_Completed` para operações concluídas).
    - Se `concluir_ao_registrar=False`, permanece em `STARTED` até `concluir(...)`
      ser chamado manualmente (ideal para testar timeout ou conclusão assíncrona tardia).
    """

    def __init__(
        self,
        *,
        resultado: Any = None,
        status: StatusAsyncWinrtFake = StatusAsyncWinrtFake.COMPLETED,
        erro: Exception | None = None,
        concluir_ao_registrar: bool = True,
    ) -> None:
        self._resultado: Any = resultado
        self._status: StatusAsyncWinrtFake = status
        self._erro: Exception | None = erro
        self._concluir_ao_registrar: bool = concluir_ao_registrar
        self._completed: Callable[[Any, Any], None] | None = None
        if not concluir_ao_registrar:
            self._status = StatusAsyncWinrtFake.STARTED

    @property
    def status(self) -> StatusAsyncWinrtFake:
        return self._status

    @property
    def completed(self) -> Callable[[Any, Any], None] | None:
        return self._completed

    @completed.setter
    def completed(self, handler: Callable[[Any, Any], None]) -> None:
        self._completed = handler
        if self._concluir_ao_registrar:
            handler(self, self._status)

    def concluir(
        self,
        *,
        resultado: Any = None,
        status: StatusAsyncWinrtFake = StatusAsyncWinrtFake.COMPLETED,
        erro: Exception | None = None,
    ) -> None:
        """Dispara deterministicamente a conclusão tardia da operação pendente."""
        self._resultado = resultado
        self._status = status
        self._erro = erro
        if self._completed is not None:
            self._completed(self, self._status)

    def get_results(self) -> Any:
        if self._erro is not None:
            raise self._erro
        if self._status == StatusAsyncWinrtFake.ERROR:
            raise OSError("Erro WinRT simulado na operação assíncrona.")
        return self._resultado


class ContextoLojaWinrtFake:
    """
    Espelho fiel de `Windows.Services.Store.StoreContext` expondo exclusivamente
    os métodos `*_async` reais existentes no PyWinRT 3.2.1.
    """

    def __init__(
        self,
        *,
        operacao_consulta: OperacaoAssincronaWinrtFake | None = None,
        operacao_instalacao: OperacaoAssincronaWinrtFake | None = None,
        erro_consulta: Exception | None = None,
        erro_instalacao: Exception | None = None,
    ) -> None:
        self._operacao_consulta = operacao_consulta or OperacaoAssincronaWinrtFake(resultado=[])
        self._operacao_instalacao = operacao_instalacao or OperacaoAssincronaWinrtFake(
            resultado=ResultadoInstalacaoStoreFake(overall_state=EstadoUpdateStoreFake.COMPLETED)
        )
        self._erro_consulta = erro_consulta
        self._erro_instalacao = erro_instalacao
        self.consultas_realizadas: int = 0
        self.pacotes_solicitados: list[list[Any]] = []
        self.hwnd_inicializado: int | None = None

    def get_app_and_optional_store_package_updates_async(self) -> OperacaoAssincronaWinrtFake:
        self.consultas_realizadas += 1
        if self._erro_consulta is not None:
            raise self._erro_consulta
        return self._operacao_consulta

    def request_download_and_install_store_package_updates_async(
        self, pacotes: list[Any]
    ) -> OperacaoAssincronaWinrtFake:
        self.pacotes_solicitados.append(list(pacotes))
        if self._erro_instalacao is not None:
            raise self._erro_instalacao
        return self._operacao_instalacao


@dataclass
class ProvedorWinrtLojaFake:
    """Dublê determinístico da fronteira PyWinRT usada por `ServicoLoja`."""

    eh_windows: bool = True
    pacote_atual: PacoteWinrtFake | None = field(default_factory=PacoteWinrtFake)
    erro_pacote: Exception | None = None
    contexto_loja: ContextoLojaWinrtFake = field(default_factory=ContextoLojaWinrtFake)
    erro_contexto: Exception | None = None
    erro_inicializar_janela: Exception | None = None
    janelas_inicializadas: list[int] = field(default_factory=list)

    def plataforma_eh_windows(self) -> bool:
        return self.eh_windows

    def obter_pacote_atual(self) -> Any:
        if not self.eh_windows:
            raise OSError(15700, "Ambiente não-Windows: identidade de pacote MSIX não suportada.")
        if self.erro_pacote is not None:
            raise self.erro_pacote
        return self.pacote_atual

    def obter_contexto_loja(self) -> Any:
        if not self.eh_windows:
            raise OSError(15700, "Ambiente não-Windows: StoreContext não suportado.")
        if self.erro_contexto is not None:
            raise self.erro_contexto
        return self.contexto_loja

    def inicializar_com_janela(self, contexto: Any, hwnd: int) -> None:
        if self.erro_inicializar_janela is not None:
            raise self.erro_inicializar_janela
        self.janelas_inicializadas.append(hwnd)
        if isinstance(contexto, ContextoLojaWinrtFake):
            contexto.hwnd_inicializado = hwnd


@dataclass
class ProvedorUiLojaFake:
    """Dublê determinístico da fronteira Qt UI usada por `ServicoLoja`."""

    hwnd_ativo: int | None = 4242
    retorno_abrir_url: bool = True
    urls_abertas: list[str] = field(default_factory=list)
    encerramentos: int = 0
    despachos_ui: int = 0

    def obter_hwnd_janela_ativa(self) -> int | None:
        return self.hwnd_ativo

    def despachar_na_ui(self, callback: Callable[[], None]) -> None:
        self.despachos_ui += 1
        callback()

    def abrir_url_loja(self, url: str) -> bool:
        self.urls_abertas.append(url)
        return self.retorno_abrir_url

    def encerrar_aplicacao(self) -> None:
        self.encerramentos += 1


class CarregadorModulosWinrtFake:
    """
    Carregador de módulos PyWinRT determinístico em memória para testar
    `_ProvedorWinrtLojaSistema` em qualquer plataforma (Windows, Linux e macOS).
    """

    def __init__(
        self,
        *,
        pacote_atual: PacoteWinrtFake | None = None,
        erro_pacote: Exception | None = None,
        contexto_loja: ContextoLojaWinrtFake | None = None,
    ) -> None:
        self.pacote_atual = pacote_atual if pacote_atual is not None else PacoteWinrtFake()
        self.erro_pacote = erro_pacote
        self.contexto_loja = contexto_loja if contexto_loja is not None else ContextoLojaWinrtFake()
        self.inicializacoes_janela: list[tuple[Any, int]] = []

    def __call__(self, nome_modulo: str) -> Any:
        dono = self
        if nome_modulo == "winrt.windows.applicationmodel":

            class _MetaPackage(type):
                @property
                def current(cls) -> Any:
                    if dono.erro_pacote is not None:
                        raise dono.erro_pacote
                    return dono.pacote_atual

            class _Package(metaclass=_MetaPackage):
                pass

            class _ModApp:
                Package = _Package

            return _ModApp

        if nome_modulo == "winrt.windows.services.store":

            class _StoreContext:
                @staticmethod
                def get_default() -> Any:
                    return dono.contexto_loja

            class _ModStore:
                StoreContext = _StoreContext

            return _ModStore

        if nome_modulo == "winrt.runtime.interop":

            class _ModInterop:
                @staticmethod
                def initialize_with_window(contexto: Any, hwnd: int) -> None:
                    dono.inicializacoes_janela.append((contexto, hwnd))

            return _ModInterop

        raise ModuleNotFoundError(f"Módulo WinRT não suportado pelo fake: {nome_modulo}")
