# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import os
from pathlib import Path
from typing import Any

import conftest


class _AppQtFake:
    """Dublê tipado de QApplication para testar o ciclo de encerramento do conftest."""

    def __init__(self) -> None:
        self.janelas_fechadas: int = 0
        self.eventos_processados: int = 0
        self.quit_on_last_closed: bool | None = None

    def setQuitOnLastWindowClosed(self, valor: bool) -> None:
        self.quit_on_last_closed = valor

    def topLevelWidgets(self) -> list[Any]:
        return []

    def closeAllWindows(self) -> None:
        self.janelas_fechadas += 1

    def processEvents(self) -> None:
        self.eventos_processados += 1


class _PoolThreadsFake:
    """Dublê tipado de QThreadPool."""

    def __init__(self) -> None:
        self.esperas_ms: list[int] = []

    def waitForDone(self, ms: int) -> bool:
        self.esperas_ms.append(ms)
        return True


class _Kernel32Fake:
    """Dublê tipado de kernel32 para validar TerminateProcess no Windows."""

    def __init__(self) -> None:
        self.terminacoes: list[tuple[int, int]] = []

    def GetCurrentProcess(self) -> int:
        return 42

    def TerminateProcess(self, processo: int, codigo: int) -> bool:
        self.terminacoes.append((processo, codigo))
        return True


class _StreamFlushFake:
    """Dublê tipado de stream para verificar flush() no fast-exit."""

    def __init__(self) -> None:
        self.flushes: int = 0

    def flush(self) -> None:
        self.flushes += 1


class _ConfigFake:
    """Dublê tipado de pytest.Config."""

    def __init__(self, exitstatus: int | None = None) -> None:
        if exitstatus is not None:
            self._aresta_exitstatus = exitstatus


class _SessionFake:
    """Dublê tipado de pytest.Session."""

    def __init__(self, config: _ConfigFake) -> None:
        self.config = config


def test_sessionfinish_executa_limpeza_janelas_e_pool_e_unconfigure_deleta_app() -> None:
    app_fake = _AppQtFake()
    pool_fake = _PoolThreadsFake()
    config = _ConfigFake()
    session = _SessionFake(config)
    deletados: list[Any] = []
    env_local = {"CI": "", "ARESTA_FAST_EXIT": "", "PYTEST_XDIST_WORKER": ""}

    conftest.finalizar_sessao_testes(
        session,
        0,
        obter_app=lambda: app_fake,
        obter_pool=lambda: pool_fake,
    )
    assert app_fake.janelas_fechadas == 1
    assert app_fake.eventos_processados == 1
    assert pool_fake.esperas_ms == [1000]
    assert deletados == []
    assert getattr(config, "_aresta_exitstatus", None) == 0

    conftest.desconfigurar_sessao_testes(
        config,
        ambiente=env_local,
        obter_app=lambda: app_fake,
        deletar_objeto=deletados.append,
    )
    assert deletados == [app_fake]


def test_sessionfinish_nao_deleta_qapplication_em_ambiente_ci() -> None:
    app_fake = _AppQtFake()
    pool_fake = _PoolThreadsFake()
    session = _SessionFake(_ConfigFake())

    conftest.finalizar_sessao_testes(
        session,
        0,
        obter_app=lambda: app_fake,
        obter_pool=lambda: pool_fake,
    )
    assert app_fake.janelas_fechadas == 1
    assert app_fake.eventos_processados == 1
    assert pool_fake.esperas_ms == [1000]


def test_unconfigure_nao_deleta_qapplication_sob_worker_xdist() -> None:
    app_fake = _AppQtFake()
    pool_fake = _PoolThreadsFake()
    config = _ConfigFake()
    session = _SessionFake(config)
    deletados: list[Any] = []
    env_xdist = {"CI": "", "ARESTA_FAST_EXIT": "", "PYTEST_XDIST_WORKER": "gw0"}

    conftest.finalizar_sessao_testes(
        session,
        0,
        obter_app=lambda: app_fake,
        obter_pool=lambda: pool_fake,
    )
    conftest.desconfigurar_sessao_testes(
        config,
        ambiente=env_xdist,
        obter_app=lambda: app_fake,
        deletar_objeto=deletados.append,
    )
    assert deletados == []


def test_unconfigure_trata_excecao_no_shiboken_delete() -> None:
    app_fake = _AppQtFake()
    config = _ConfigFake(exitstatus=0)
    env_local = {"CI": "", "ARESTA_FAST_EXIT": "", "PYTEST_XDIST_WORKER": ""}

    def _falhar_delete(_obj: Any) -> None:
        raise RuntimeError("Erro no shiboken")

    conftest.desconfigurar_sessao_testes(
        config,
        ambiente=env_local,
        obter_app=lambda: app_fake,
        deletar_objeto=_falhar_delete,
    )
    assert app_fake.janelas_fechadas == 1


def test_sessionfinish_ignora_quando_sem_qapplication_e_trata_excecoes() -> None:
    session = _SessionFake(_ConfigFake())
    conftest.finalizar_sessao_testes(
        session,
        0,
        obter_app=lambda: None,
        obter_pool=lambda: None,
    )

    def _falhar_app() -> Any:
        raise RuntimeError("Erro simulado")

    conftest.finalizar_sessao_testes(None, 0, obter_app=_falhar_app)


def test_unconfigure_executa_fast_exit_em_ambiente_ci() -> None:
    config = _ConfigFake(exitstatus=0)
    fh_chamadas: list[bool] = []
    out_fake = _StreamFlushFake()
    err_fake = _StreamFlushFake()
    k32_fake = _Kernel32Fake()
    codigos_exit: list[int] = []

    conftest.desconfigurar_sessao_testes(
        config,
        ambiente={"CI": "true"},
        plataforma="win32",
        desativar_faulthandler=lambda: fh_chamadas.append(True),
        streams_flush=(out_fake, err_fake),
        kernel32=k32_fake,
        encerrar_processo=codigos_exit.append,
    )
    assert fh_chamadas == [True]
    assert out_fake.flushes == 1
    assert err_fake.flushes == 1
    assert k32_fake.terminacoes == [(42, 0)]
    assert codigos_exit == [0]


def test_unconfigure_preserva_status_de_falha_no_fast_exit() -> None:
    config = _ConfigFake(exitstatus=1)
    out_fake = _StreamFlushFake()
    err_fake = _StreamFlushFake()
    k32_fake = _Kernel32Fake()
    codigos_exit: list[int] = []

    conftest.desconfigurar_sessao_testes(
        config,
        ambiente={"ARESTA_FAST_EXIT": "1"},
        plataforma="win32",
        desativar_faulthandler=lambda: None,
        streams_flush=(out_fake, err_fake),
        kernel32=k32_fake,
        encerrar_processo=codigos_exit.append,
    )
    assert k32_fake.terminacoes == [(42, 1)]
    assert codigos_exit == [1]


def test_unconfigure_nao_executa_exit_fora_do_ci() -> None:
    config = _ConfigFake()
    k32_fake = _Kernel32Fake()
    codigos_exit: list[int] = []

    conftest.desconfigurar_sessao_testes(
        config,
        ambiente={"CI": "", "ARESTA_FAST_EXIT": ""},
        plataforma="win32",
        kernel32=k32_fake,
        encerrar_processo=codigos_exit.append,
    )
    assert k32_fake.terminacoes == []
    assert codigos_exit == []


def test_unconfigure_falha_com_codigo_erro_se_sessionfinish_nao_executou() -> None:
    config = _ConfigFake(exitstatus=None)
    out_fake = _StreamFlushFake()
    err_fake = _StreamFlushFake()
    k32_fake = _Kernel32Fake()
    codigos_exit: list[int] = []

    conftest.desconfigurar_sessao_testes(
        config,
        ambiente={"CI": "true"},
        plataforma="win32",
        desativar_faulthandler=lambda: None,
        streams_flush=(out_fake, err_fake),
        kernel32=k32_fake,
        encerrar_processo=codigos_exit.append,
    )
    assert k32_fake.terminacoes == [(42, 3)]
    assert codigos_exit == [3]


def test_limpar_janelas_qt_ativas_fecha_janelas_e_trata_excecao() -> None:
    app_fake = _AppQtFake()
    conftest.limpar_janelas_qt_ativas(obter_app=lambda: app_fake)
    assert app_fake.janelas_fechadas == 1
    assert app_fake.eventos_processados == 1

    def _falhar_app() -> Any:
        raise RuntimeError("Falha simulada")

    conftest.limpar_janelas_qt_ativas(obter_app=_falhar_app)


def test_configurar_sessao_testes_define_variaveis_headless() -> None:
    env_vazio: dict[str, str] = {}
    bloqueios: list[bool] = []
    conftest.configurar_sessao_testes(
        _ConfigFake(),
        ambiente=env_vazio,
        bloqueador_rede=lambda: bloqueios.append(True),
    )
    assert env_vazio.get("QT_QPA_PLATFORM") == "offscreen"
    assert env_vazio.get("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK") == "True"
    assert env_vazio.get("ARESTA_DESATIVAR_TELEMETRIA") == "1"
    assert bloqueios == [True]


def test_isolamento_automatico_de_keyring_e_diretorio_dados_em_testes() -> None:
    import keyring

    from editor.core.gerenciador_sessao import GerenciadorSessao, SessaoUsuario
    from editor.core.gerenciador_sessao_fake import CofreChaveiroFake
    from editor.core.storage import obter_diretorio_base_app

    backend = keyring.get_keyring()
    assert isinstance(backend, CofreChaveiroFake)

    dir_dados_env = os.environ.get("ARESTA_DIRETORIO_DADOS", "")
    assert bool(dir_dados_env)
    assert str(obter_diretorio_base_app()) == dir_dados_env

    gerenciador = GerenciadorSessao()
    sessao = SessaoUsuario(
        email="isolado@arestaclimb.com",
        nome_completo="Teste Isolado",
        jwt_supabase="jwt.isolado.123",
        token_atualizacao="refresh.isolado.123",
    )
    gerenciador.salvar_sessao(sessao)
    assert gerenciador.obter_sessao() is not None
    gerenciador.limpar_sessao()
    assert gerenciador.obter_sessao() is None


def test_limpar_janelas_qt_ativas_encerra_e_destroi_janelas_top_level_fechadas() -> None:
    import shiboken6
    from PySide6.QtWidgets import QApplication, QWidget

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)

    encerrado = {"chamado": False}

    class _JanelaComEncerrar(QWidget):
        def __init__(self) -> None:
            super().__init__()
            self._forcar_fechamento = False

        def encerrar(self) -> None:
            encerrado["chamado"] = True

    janela = _JanelaComEncerrar()
    janela.show()
    janela.close()
    assert janela in app.topLevelWidgets()

    conftest.limpar_janelas_qt_ativas()
    app.processEvents()

    assert encerrado["chamado"] is True
    assert not shiboken6.isValid(janela)


def test_limpar_janelas_qt_ativas_nao_destroi_popup_interno_de_completer_nem_widget_auxiliar() -> (
    None
):
    import shiboken6
    from PySide6.QtWidgets import QApplication, QCompleter, QLineEdit, QWidget

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)

    widget_auxiliar = QWidget()
    campo = QLineEdit(widget_auxiliar)
    completer = QCompleter(["via_lactea.webp", "bloco_central.webp"], widget_auxiliar)
    completer.setWidget(campo)
    popup = completer.popup()
    completer.complete()

    assert popup.parent() is None
    assert popup in app.topLevelWidgets()

    conftest.limpar_janelas_qt_ativas()

    assert shiboken6.isValid(widget_auxiliar)
    assert shiboken6.isValid(popup)

    widget_auxiliar.deleteLater()
    app.processEvents()


def test_limpar_janelas_qt_ativas_destroi_qmainwindow_com_completer_ativo_sem_double_free() -> None:
    import shiboken6
    from PySide6.QtWidgets import QApplication, QCompleter, QLineEdit, QMainWindow

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)

    janela = QMainWindow()
    campo = QLineEdit(janela)
    janela.setCentralWidget(campo)
    completer = QCompleter(["imagem_a.webp", "imagem_b.webp"], janela)
    completer.setWidget(campo)
    popup = completer.popup()
    janela.show()
    completer.complete()

    conftest.limpar_janelas_qt_ativas()

    assert not shiboken6.isValid(janela)
    assert not shiboken6.isValid(popup)


def test_configurar_diretorio_fontes_offscreen_windows_aponta_para_fonts_quando_disponivel(
    tmp_path: Path,
) -> None:
    raiz_win = tmp_path / "win"
    dir_fonts = raiz_win / "Fonts"
    dir_fonts.mkdir(parents=True)
    (dir_fonts / "segoeui.ttf").write_bytes(b"font-ui")
    (dir_fonts / "SegoeIcons.ttf").write_bytes(b"font-icons")
    (dir_fonts / "arial_extra.ttf").write_bytes(b"nao-copiar")
    dir_destino = tmp_path / "cache_fonts"

    env_win = {"QT_QPA_PLATFORM": "offscreen", "WINDIR": str(raiz_win)}
    resultado = conftest.configurar_diretorio_fontes_offscreen_windows(
        ambiente=env_win,
        plataforma="win32",
        diretorio_destino=dir_destino,
    )
    assert resultado == dir_destino
    assert env_win["QT_QPA_FONTDIR"] == str(dir_destino)
    assert sorted(p.name for p in dir_destino.iterdir()) == ["SegoeIcons.ttf", "segoeui.ttf"]

    env_win_2 = {"QT_QPA_PLATFORM": "offscreen", "WINDIR": str(raiz_win)}
    assert (
        conftest.configurar_diretorio_fontes_offscreen_windows(
            ambiente=env_win_2,
            plataforma="win32",
            diretorio_destino=dir_destino,
        )
        == dir_destino
    )

    env_custom = {
        "QT_QPA_PLATFORM": "offscreen",
        "WINDIR": str(raiz_win),
        "QT_QPA_FONTDIR": str(raiz_win / "CustomFonts"),
    }
    assert (
        conftest.configurar_diretorio_fontes_offscreen_windows(
            ambiente=env_custom,
            plataforma="win32",
            diretorio_destino=dir_destino,
        )
        == raiz_win / "CustomFonts"
    )

    assert (
        conftest.configurar_diretorio_fontes_offscreen_windows(
            ambiente={"QT_QPA_PLATFORM": "offscreen", "WINDIR": str(raiz_win)},
            plataforma="linux",
            diretorio_destino=dir_destino,
        )
        is None
    )
    assert (
        conftest.configurar_diretorio_fontes_offscreen_windows(
            ambiente={"QT_QPA_PLATFORM": "windows", "WINDIR": str(raiz_win)},
            plataforma="win32",
            diretorio_destino=dir_destino,
        )
        is None
    )
    assert (
        conftest.configurar_diretorio_fontes_offscreen_windows(
            ambiente={"QT_QPA_PLATFORM": "offscreen", "WINDIR": str(raiz_win / "ausente")},
            plataforma="win32",
            diretorio_destino=dir_destino,
        )
        is None
    )
    dir_sem_segoe = tmp_path / "win_vazio"
    (dir_sem_segoe / "Fonts").mkdir(parents=True)
    assert (
        conftest.configurar_diretorio_fontes_offscreen_windows(
            ambiente={"QT_QPA_PLATFORM": "offscreen", "WINDIR": str(dir_sem_segoe)},
            plataforma="win32",
            diretorio_destino=dir_destino,
        )
        is None
    )


def test_stub_windll_nao_usa_unittest_mock() -> None:
    from conftest import _WinDLLStub

    stub = _WinDLLStub()
    assert stub.kernel32.GetCurrentProcess() == 0
    assert stub.kernel32.TerminateProcess(0, 0) is True
