# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca test-only de Fakes determinísticos para a fronteira Win32, Loja e Keyring do Windows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from editor.plataforma.contrato import ResultadoAtualizacao, StatusAtualizacao


@dataclass
class ApiWin32Fake:
    """Dublê determinístico em memória da fronteira Win32 (user32, shell32, kernel32 e winreg)."""

    eh_windows: bool = True
    em_msix: bool = False
    falhar_operacao: bool = False
    hresult_aumid: int = 0
    estilos_janela: dict[tuple[int, int], int] = field(default_factory=dict)
    molduras_atualizadas: list[int] = field(default_factory=list)
    icones_hwnd: dict[int, str] = field(default_factory=dict)
    aumid_processo: str | None = None
    registro_aumid: dict[str, dict[str, str]] = field(default_factory=dict)
    janelas_focadas: list[int] = field(default_factory=list)

    def _verificar_falha(self) -> None:
        if self.falhar_operacao:
            raise OSError("Falha determinística simulada na fronteira Win32")

    def plataforma_eh_windows(self) -> bool:
        return self.eh_windows

    def esta_em_pacote_msix(self) -> bool:
        self._verificar_falha()
        if not self.eh_windows:
            return False
        return self.em_msix

    def definir_app_user_model_id(self, app_id: str) -> bool:
        self._verificar_falha()
        if self.hresult_aumid != 0:
            return False
        self.aumid_processo = app_id
        return True

    def registrar_metadados_aumid_usuario(
        self,
        app_id: str,
        nome_exibicao: str,
        caminho_icone: str,
    ) -> bool:
        self._verificar_falha()
        dados: dict[str, str] = {}
        if nome_exibicao:
            dados["DisplayName"] = nome_exibicao
        if caminho_icone:
            dados["IconUri"] = caminho_icone
        self.registro_aumid[app_id] = dados
        return True

    def obter_estilo_janela(self, identificador_janela: int, indice: int) -> int:
        self._verificar_falha()
        return self.estilos_janela.get((identificador_janela, indice), 0)

    def definir_estilo_janela(
        self, identificador_janela: int, indice: int, novo_estilo: int
    ) -> None:
        self._verificar_falha()
        self.estilos_janela[(identificador_janela, indice)] = novo_estilo

    def atualizar_moldura_janela(self, identificador_janela: int) -> None:
        self._verificar_falha()
        self.molduras_atualizadas.append(identificador_janela)

    def aplicar_icone_hwnd(self, identificador_janela: int, caminho_icone: str) -> bool:
        self._verificar_falha()
        if not caminho_icone:
            return False
        self.icones_hwnd[identificador_janela] = caminho_icone
        return True

    def restaurar_e_focar_janela(self, identificador_janela: int) -> None:
        self._verificar_falha()
        self.janelas_focadas.append(identificador_janela)


@dataclass
class ProvedorKeyringWindowsFake:
    """Dublê determinístico em memória para consulta e instalação do WinVaultKeyring."""

    backend_inicial_operacional: bool = True
    falhar_consulta: bool = False
    falhar_instalacao: bool = False
    backends_instalados: list[str] = field(default_factory=list)

    def backend_atual_eh_operacional(self) -> bool:
        if self.falhar_consulta:
            raise RuntimeError("Falha determinística ao consultar keyring")
        return self.backend_inicial_operacional

    def instalar_win_vault_keyring(self) -> Any:
        if self.falhar_instalacao:
            raise RuntimeError("Falha determinística ao instalar WinVaultKeyring")
        self.backends_instalados.append("WinVaultKeyring")
        self.backend_inicial_operacional = True
        return "WinVaultKeyring"


@dataclass
class ServicoLojaWindowsFake:
    """Dublê determinístico em memória para `ServicoLoja` da Microsoft Store."""

    resultado: ResultadoAtualizacao = field(
        default_factory=lambda: ResultadoAtualizacao(status=StatusAtualizacao.SEM_ATUALIZACAO)
    )
    instalacoes: list[ResultadoAtualizacao | None] = field(default_factory=list)

    def verificar_atualizacoes_disponiveis(self) -> ResultadoAtualizacao:
        return self.resultado

    def solicitar_instalacao_atualizacao(
        self, resultado: ResultadoAtualizacao | None = None
    ) -> bool:
        self.instalacoes.append(resultado)
        return True


class _FuncaoWin32Fake:
    """Espelho de função C carregada via `ctypes.windll`, aceitando `argtypes`/`restype`."""

    def __init__(self, manipulador: Any) -> None:
        self._manipulador = manipulador
        self.argtypes: list[Any] = []
        self.restype: Any = None

    def __call__(self, *args: Any) -> Any:
        return self._manipulador(*args)


class _ChaveRegistroFake:
    """Context manager espelhando `winreg.HKEYType` em memória."""

    def __init__(self, caminho: str) -> None:
        self.caminho = caminho

    def __enter__(self) -> _ChaveRegistroFake:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None


class CarregadorModulosWin32Fake:
    """
    Carregador de módulos determinístico para exercitar `_ApiWin32Sistema` e
    `_ProvedorKeyringWindowsSistema` em qualquer plataforma (Windows, Linux e macOS).
    """

    def __init__(
        self,
        *,
        resultado_msix: int = 15700,
        hresult_aumid: int = 0,
        carregar_icone_ok: bool = True,
    ) -> None:
        self.resultado_msix = resultado_msix
        self.hresult_aumid = hresult_aumid
        self.carregar_icone_ok = carregar_icone_ok
        self.estilos: dict[tuple[int, int], int] = {}
        self.registro: dict[str, dict[str, str]] = {}
        self.aumid_definido: str | None = None
        self.mensagens_enviadas: list[tuple[int, int, int, int]] = []
        self.posicoes_definidas: list[int] = []
        self.janelas_mostradas: list[tuple[int, int]] = []
        self.janelas_focadas: list[int] = []

        class _FailKeyring:
            pass

        class _WinVaultKeyring:
            pass

        self._classe_fail = _FailKeyring
        self._classe_vault = _WinVaultKeyring
        self.keyring_ativo: Any = _FailKeyring()

    def _criar_modulo_ctypes(self) -> Any:
        dono = self

        def _get_window_long(hwnd: int, idx: int) -> int:
            return dono.estilos.get((int(hwnd), int(idx)), 0)

        def _set_window_long(hwnd: int, idx: int, val: int) -> int:
            dono.estilos[(int(hwnd), int(idx))] = int(val)
            return int(val)

        def _show_window(hwnd: int, cmd: int) -> bool:
            dono.janelas_mostradas.append((int(hwnd), int(cmd)))
            return True

        def _set_foreground_window(hwnd: int) -> bool:
            dono.janelas_focadas.append(int(hwnd))
            return True

        def _set_window_pos(hwnd: int, *_resto: Any) -> bool:
            dono.posicoes_definidas.append(int(hwnd))
            return True

        def _load_image(_hinst: Any, _cam: str, _tipo: int, cx: int, _cy: int, _flags: int) -> int:
            return (100 + int(cx)) if dono.carregar_icone_ok else 0

        def _send_message(hwnd: int, msg: int, wp: int, lp: int) -> int:
            dono.mensagens_enviadas.append((int(hwnd), int(msg), int(wp), int(lp)))
            return 0

        def _definir_aumid(app_id: str) -> int:
            dono.aumid_definido = app_id
            return dono.hresult_aumid

        class _User32:
            GetWindowLongW = _FuncaoWin32Fake(_get_window_long)
            SetWindowLongW = _FuncaoWin32Fake(_set_window_long)
            ShowWindow = _FuncaoWin32Fake(_show_window)
            SetForegroundWindow = _FuncaoWin32Fake(_set_foreground_window)
            SetWindowPos = _FuncaoWin32Fake(_set_window_pos)
            LoadImageW = _FuncaoWin32Fake(_load_image)
            SendMessageW = _FuncaoWin32Fake(_send_message)

        class _Kernel32:
            GetCurrentPackageFamilyName = _FuncaoWin32Fake(
                lambda _len_ptr, _buf: dono.resultado_msix
            )

        class _Shell32:
            SetCurrentProcessExplicitAppUserModelID = _FuncaoWin32Fake(_definir_aumid)

        class _WinDLL:
            user32 = _User32()
            kernel32 = _Kernel32()
            shell32 = _Shell32()

        class _CtypesFake:
            c_int = int
            c_long = int
            c_wchar_p = str
            windll = _WinDLL()

            @staticmethod
            def byref(obj: Any) -> Any:
                return obj

        return _CtypesFake

    def _criar_modulo_wintypes(self) -> Any:
        class _WintypesFake:
            HWND = int
            LONG = int
            BOOL = bool
            UINT = int
            HINSTANCE = int
            LPCWSTR = str
            HANDLE = int
            WPARAM = int
            LPARAM = int

        return _WintypesFake

    def _criar_modulo_winreg(self) -> Any:
        dono = self

        class _WinregFake:
            HKEY_CURRENT_USER = 1
            KEY_WRITE = 2
            REG_SZ = 1

            @staticmethod
            def CreateKeyEx(
                _raiz: int, caminho: str, _res: int, _acesso: int
            ) -> _ChaveRegistroFake:
                dono.registro.setdefault(caminho, {})
                return _ChaveRegistroFake(caminho)

            @staticmethod
            def SetValueEx(
                chave: _ChaveRegistroFake, nome: str, _res: int, _tipo: int, valor: str
            ) -> None:
                dono.registro[chave.caminho][nome] = valor

        return _WinregFake

    def _criar_modulo_keyring(self) -> Any:
        dono = self

        class _KeyringFake:
            @staticmethod
            def get_keyring() -> Any:
                return dono.keyring_ativo

            @staticmethod
            def set_keyring(instancia: Any) -> None:
                dono.keyring_ativo = instancia

        return _KeyringFake

    def _criar_modulo_fail(self) -> Any:
        dono = self

        class _FailMod:
            Keyring = dono._classe_fail

        return _FailMod

    def _criar_modulo_windows_kr(self) -> Any:
        dono = self

        class _WinKrMod:
            WinVaultKeyring = dono._classe_vault

        return _WinKrMod

    def __call__(self, nome_modulo: str) -> Any:
        mapa: dict[str, Any] = {
            "ctypes": self._criar_modulo_ctypes(),
            "ctypes.wintypes": self._criar_modulo_wintypes(),
            "winreg": self._criar_modulo_winreg(),
            "keyring": self._criar_modulo_keyring(),
            "keyring.backends.fail": self._criar_modulo_fail(),
            "keyring.backends.Windows": self._criar_modulo_windows_kr(),
        }
        if nome_modulo not in mapa:
            raise ModuleNotFoundError(f"Módulo não suportado pelo fake: {nome_modulo}")
        return mapa[nome_modulo]
