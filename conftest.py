# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import ctypes
import os
import shutil
import sys
import tempfile
import warnings
from collections.abc import MutableMapping
from pathlib import Path
from typing import Any

import pytest

# Suprime avisos de depreciação internos de tipos SWIG de extensões C++ compiladas em Python 3.13
warnings.filterwarnings("ignore", category=DeprecationWarning, message=r"builtin type SwigPy.*")
warnings.filterwarnings(
    "ignore", category=DeprecationWarning, message=r"builtin type swigvarlink.*"
)

# Garante saída padrão em UTF-8 no Windows (evita UnicodeEncodeError com cp1252 quando captura=-s)
for _stream in (sys.stdout, sys.stderr):
    getattr(_stream, "reconfigure", lambda **_kw: None)(encoding="utf-8", errors="replace")


_FONTES_ESSENCIAIS_WINDOWS_OFFSCREEN: tuple[str, ...] = (
    "segoeui.ttf",
    "SegoeIcons.ttf",
    "segmdl2.ttf",
)


def configurar_diretorio_fontes_offscreen_windows(
    ambiente: MutableMapping[str, str] | None = None,
    plataforma: str | None = None,
    diretorio_destino: Path | None = None,
) -> Path | None:
    """
    No Windows com `QT_QPA_PLATFORM=offscreen`, o plugin QPA headless do Qt 6.12+ não carrega
    fontes do sistema por padrão. Sem as fontes do sistema (como Segoe Fluent Icons), o registro
    de fontes de ícones pelo QtAwesome faz o `QWindows11Style` medir as setas do `QSpinBox` com
    largura zero (`SC_SpinBoxUp` vazio). Por outro lado, apontar `QT_QPA_FONTDIR` diretamente para
    todo `%WINDIR%\\Fonts` faz o `QFreeTypeFontDatabase` manter centenas de descritores abertos e
    estourar o limite da CRT do Windows (`Errno 24: Too many open files`).

    Cria/reutiliza um diretório enxuto com apenas as fontes Segoe essenciais (<= 3 arquivos) e
    define `QT_QPA_FONTDIR` apontando para ele quando ainda não estiver configurado.
    """
    env = os.environ if ambiente is None else ambiente
    plat = sys.platform if plataforma is None else plataforma
    if plat != "win32" or env.get("QT_QPA_PLATFORM") != "offscreen":
        return None
    if env.get("QT_QPA_FONTDIR"):
        return Path(env["QT_QPA_FONTDIR"])
    dir_fontes_so = Path(env.get("WINDIR") or r"C:\Windows") / "Fonts"
    if not dir_fontes_so.is_dir():
        return None

    fontes_encontradas = [
        dir_fontes_so / nome
        for nome in _FONTES_ESSENCIAIS_WINDOWS_OFFSCREEN
        if (dir_fontes_so / nome).is_file()
    ]
    if not fontes_encontradas:
        return None

    worker_id = env.get("PYTEST_XDIST_WORKER") or "main"
    destino = (
        diretorio_destino
        if diretorio_destino is not None
        else Path(tempfile.gettempdir()) / "aresta_qt_offscreen_fonts" / worker_id
    )
    destino.mkdir(parents=True, exist_ok=True)
    for fonte_origem in fontes_encontradas:
        fonte_destino = destino / fonte_origem.name
        tamanho_origem = fonte_origem.stat().st_size
        if fonte_destino.is_file() and fonte_destino.stat().st_size == tamanho_origem:
            continue
        arquivo_tmp = destino / f".{fonte_origem.name}.{os.getpid()}.tmp"
        shutil.copyfile(fonte_origem, arquivo_tmp)
        arquivo_tmp.replace(fonte_destino)

    env["QT_QPA_FONTDIR"] = str(destino)
    return destino


# Garante plataforma gráfica headless (offscreen) antes de qualquer importação de PySide6 ou plugins do pytest
if "QT_QPA_PLATFORM" not in os.environ:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
configurar_diretorio_fontes_offscreen_windows()


class _Kernel32Stub:
    """Stub mínimo de `kernel32` para ambientes não-Windows."""

    def GetCurrentProcess(self) -> int:
        return 0

    def TerminateProcess(self, _processo: Any, _codigo: int) -> bool:
        return True


class _WinDLLStub:
    """Stub tipado de `ctypes.windll` em plataformas não-Windows sem `unittest.mock`."""

    def __init__(self) -> None:
        self.kernel32 = _Kernel32Stub()


# Disponibiliza stub de ctypes.windll em plataformas não-Windows para testes unitários
if not hasattr(ctypes, "windll"):
    setattr(ctypes, "windll", _WinDLLStub())


def _eh_janela_top_level_destrutivel(widget: Any) -> bool:
    """
    Identifica janelas top-level da aplicação de propriedade Python (`QMainWindow`, `QDialog`
    ou janelas com `encerrar()`), ignorando popups internos gerenciados em C++ pelo Qt
    (como o `QListView` de `QCompleter` ou `QFrame` de `QComboBox`) e widgets auxiliares
    sem janela própria cujo descarte fora de ordem causa double-free no Shiboken6.
    """
    import shiboken6
    from PySide6.QtWidgets import QDialog, QMainWindow

    if not shiboken6.isValid(widget) or widget.parent() is not None:
        return False
    if not shiboken6.ownedByPython(widget):
        return False
    return isinstance(widget, (QMainWindow, QDialog)) or hasattr(widget, "encerrar")


def limpar_janelas_qt_ativas() -> None:
    """Fecha todas as janelas ativas da QApplication, limpa quitNow residual e drena eventos."""
    try:
        import shiboken6
        from PySide6.QtCore import QCoreApplication, QEvent, QEventLoop, QTimer
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setQuitOnLastWindowClosed(False)
            for w in list(app.topLevelWidgets()):
                if not shiboken6.isValid(w):
                    continue
                if hasattr(w, "_forcar_fechamento"):
                    setattr(w, "_forcar_fechamento", True)
                if hasattr(w, "encerrar"):
                    w.encerrar()
            app.closeAllWindows()
            for w in list(app.topLevelWidgets()):
                if _eh_janela_top_level_destrutivel(w):
                    w.deleteLater()
            QCoreApplication.sendPostedEvents(None, int(QEvent.Type.DeferredDelete))
            app.processEvents()
            if type(app) is QApplication:
                sonda = QEventLoop()
                QTimer.singleShot(0, sonda.quit)
                if sonda.exec() == -1:
                    QTimer.singleShot(0, app.quit)
                    app.exec()
    except Exception:
        pass


@pytest.fixture(autouse=True)
def _isolar_ambiente_sessao_e_dados(
    tmp_path: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> Any:
    """
    Isola o cofre de credenciais (keyring) em memória e redireciona ARESTA_DIRETORIO_DADOS
    para um diretório temporário descartável em cada teste, impedindo vazamento para o SO.
    """
    import keyring

    from editor.core.gerenciador_sessao_fake import CofreChaveiroFake

    backend_anterior = keyring.get_keyring()
    cofre_isolado = CofreChaveiroFake()
    keyring.set_keyring(cofre_isolado)
    diretorio_dados = tmp_path / "aresta_dados_isolados"
    monkeypatch.setenv("ARESTA_DIRETORIO_DADOS", str(diretorio_dados))
    sys_path_anterior = list(sys.path)
    cwd_anterior = Path.cwd()
    try:
        yield cofre_isolado
    finally:
        keyring.set_keyring(backend_anterior)
        sys.path[:] = sys_path_anterior
        if cwd_anterior.is_dir():
            os.chdir(cwd_anterior)


@pytest.fixture(autouse=True)
def _limpar_janelas_qt_apos_teste() -> Any:
    """
    Garante isolamento completo do estado global Qt entre testes:
    fecha janelas abertas, drena eventos e restaura stylesheet/estilo da QApplication.
    """
    estilo_inicial: str | None = None
    try:
        from PySide6.QtWidgets import QApplication

        app_antes = QApplication.instance()
        if isinstance(app_antes, QApplication) and type(app_antes) is QApplication:
            estilo_inicial = app_antes.style().objectName()
    except Exception:
        pass

    yield

    limpar_janelas_qt_ativas()
    try:
        from PySide6.QtWidgets import QApplication

        app_depois = QApplication.instance()
        if isinstance(app_depois, QApplication) and type(app_depois) is QApplication:
            if app_depois.styleSheet():
                app_depois.setStyleSheet("")
            if estilo_inicial and app_depois.style().objectName() != estilo_inicial:
                app_depois.setStyle(estilo_inicial)
    except Exception:
        pass


def pytest_configure(config: Any) -> None:
    if "QT_QPA_PLATFORM" not in os.environ:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    configurar_diretorio_fontes_offscreen_windows()
    os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "1"

    import keyring

    from editor.core.gerenciador_sessao_fake import CofreChaveiroFake
    from tests.bloqueador_rede import bloquear_acesso_externo

    keyring.set_keyring(CofreChaveiroFake())
    bloquear_acesso_externo()


def pytest_sessionfinish(session: Any, exitstatus: int) -> None:
    if hasattr(session, "config"):
        session.config._aresta_exitstatus = exitstatus

    try:
        from tests.bloqueador_rede import restaurar_acesso_rede

        restaurar_acesso_rede()
    except Exception:
        pass

    try:
        from editor.core.telemetria import encerrar_telemetria

        encerrar_telemetria(timeout=1.0)
    except Exception:
        pass

    try:
        from PySide6.QtCore import QThreadPool

        limpar_janelas_qt_ativas()

        pool = QThreadPool.globalInstance()
        if pool is not None:
            pool.waitForDone(1000)
    except Exception:
        pass


def pytest_unconfigure(config: Any) -> None:
    """
    No ambiente de CI ou sob a flag ARESTA_FAST_EXIT, encerra o processo de forma atômica
    no nível de kernel (TerminateProcess no Windows / os._exit). Isso evita que o descarregamento
    de DLLs C++ (pyside6.abi3.dll) no DLL_PROCESS_DETACH do Windows dispare Access Violation (0xC0000005).
    Em execuções locais sem xdist, destrói ordenadamente widgets órfãos e a QApplication após todos os
    plugins (pytest-qt, pytest-cov) concluírem seus relatórios.
    """
    if os.environ.get("CI") or os.environ.get("ARESTA_FAST_EXIT"):
        try:
            import faulthandler

            faulthandler.disable()
        except Exception:
            pass

        sys.stdout.flush()
        sys.stderr.flush()
        status_armazenado = getattr(config, "_aresta_exitstatus", None)
        if status_armazenado is None:
            # Se _aresta_exitstatus não foi definido, pytest_sessionfinish não executou
            # (provavelmente devido a erro interno ou exceção durante pytest_configure).
            # Jamais mascarar o erro retornando 0; repassar ExitCode.INTERNAL_ERROR (3).
            status = 3
        else:
            status = int(status_armazenado)

        if sys.platform == "win32":
            try:
                import ctypes

                kernel32 = ctypes.windll.kernel32
                kernel32.GetCurrentProcess.restype = ctypes.c_void_p
                kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
                kernel32.TerminateProcess.restype = ctypes.c_bool
                kernel32.TerminateProcess(kernel32.GetCurrentProcess(), status)
            except Exception:
                pass
        os._exit(status)
        return

    if not os.environ.get("PYTEST_XDIST_WORKER") and isinstance(
        getattr(config, "_aresta_exitstatus", None), int
    ):
        try:
            import gc

            import shiboken6
            from PySide6.QtCore import QCoreApplication, QEvent
            from PySide6.QtWidgets import QApplication

            limpar_janelas_qt_ativas()
            gc.collect()
            app = QApplication.instance()
            if isinstance(app, QApplication):
                for widget_restante in list(app.topLevelWidgets()):
                    if _eh_janela_top_level_destrutivel(widget_restante):
                        shiboken6.delete(widget_restante)
                QCoreApplication.sendPostedEvents(None, int(QEvent.Type.DeferredDelete))
                app.processEvents()
                gc.collect()
                shiboken6.delete(app)
        except Exception:
            pass
