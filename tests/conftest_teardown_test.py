# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import ctypes
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

import conftest

if not hasattr(ctypes, "windll"):
    ctypes.windll = MagicMock()


class TestConftestTeardown(unittest.TestCase):
    def test_pytest_sessionfinish_executa_limpeza_janelas_e_pool_e_unconfigure_deleta_app(
        self,
    ) -> None:
        """
        Valida que pytest_sessionfinish encerra janelas ativas e aguarda o QThreadPool sem destruir
        prematuramente a QApplication antes dos plugins (pytest-cov/pytest-qt), e pytest_unconfigure
        executa a destruição ordenada via shiboken6.delete ao final da sessão local.
        """
        from PySide6.QtCore import QThreadPool
        from PySide6.QtWidgets import QApplication

        mock_app = MagicMock(spec=QApplication)
        mock_app.topLevelWidgets.return_value = []
        mock_pool = MagicMock(spec=QThreadPool)
        mock_session = MagicMock()
        mock_config = MagicMock()
        mock_session.config = mock_config

        with (
            patch.dict(
                os.environ,
                {"CI": "", "ARESTA_FAST_EXIT": "", "PYTEST_XDIST_WORKER": ""},
                clear=False,
            ),
            patch("PySide6.QtWidgets.QApplication.instance", return_value=mock_app),
            patch("PySide6.QtCore.QThreadPool.globalInstance", return_value=mock_pool),
            patch("shiboken6.delete") as mock_shiboken_delete,
        ):
            conftest.pytest_sessionfinish(mock_session, 0)
            mock_app.closeAllWindows.assert_called_once()
            mock_app.processEvents.assert_called_once()
            mock_pool.waitForDone.assert_called_once_with(1000)
            mock_shiboken_delete.assert_not_called()
            self.assertEqual(getattr(mock_config, "_aresta_exitstatus", None), 0)

            conftest.pytest_unconfigure(mock_config)
            mock_shiboken_delete.assert_called_once_with(mock_app)

    def test_pytest_sessionfinish_nao_deleta_qapplication_em_ambiente_ci(self) -> None:
        """Valida que no ambiente CI o shiboken6.delete não é chamado para evitar conflito com fast exit."""
        from PySide6.QtCore import QThreadPool
        from PySide6.QtWidgets import QApplication

        mock_app = MagicMock(spec=QApplication)
        mock_app.topLevelWidgets.return_value = []
        mock_pool = MagicMock(spec=QThreadPool)
        mock_session = MagicMock()

        with (
            patch.dict(os.environ, {"CI": "true", "ARESTA_FAST_EXIT": ""}, clear=False),
            patch("PySide6.QtWidgets.QApplication.instance", return_value=mock_app),
            patch("PySide6.QtCore.QThreadPool.globalInstance", return_value=mock_pool),
            patch("shiboken6.delete") as mock_shiboken_delete,
        ):
            conftest.pytest_sessionfinish(mock_session, 0)
            mock_app.closeAllWindows.assert_called_once()
            mock_app.processEvents.assert_called_once()
            mock_pool.waitForDone.assert_called_once_with(1000)
            mock_shiboken_delete.assert_not_called()

    def test_pytest_sessionfinish_nao_deleta_qapplication_com_aresta_fast_exit(self) -> None:
        """Valida que sob a flag ARESTA_FAST_EXIT o shiboken6.delete não é chamado."""
        from PySide6.QtCore import QThreadPool
        from PySide6.QtWidgets import QApplication

        mock_app = MagicMock(spec=QApplication)
        mock_app.topLevelWidgets.return_value = []
        mock_pool = MagicMock(spec=QThreadPool)
        mock_session = MagicMock()

        with (
            patch.dict(os.environ, {"CI": "", "ARESTA_FAST_EXIT": "1"}, clear=False),
            patch("PySide6.QtWidgets.QApplication.instance", return_value=mock_app),
            patch("PySide6.QtCore.QThreadPool.globalInstance", return_value=mock_pool),
            patch("shiboken6.delete") as mock_shiboken_delete,
        ):
            conftest.pytest_sessionfinish(mock_session, 0)
            mock_app.closeAllWindows.assert_called_once()
            mock_app.processEvents.assert_called_once()
            mock_pool.waitForDone.assert_called_once_with(1000)
            mock_shiboken_delete.assert_not_called()

    def test_pytest_unconfigure_nao_deleta_qapplication_sob_worker_xdist(self) -> None:
        """Valida que sob workers do pytest-xdist o shiboken6.delete não é chamado para evitar crash no execnet."""
        from PySide6.QtCore import QThreadPool
        from PySide6.QtWidgets import QApplication

        mock_app = MagicMock(spec=QApplication)
        mock_app.topLevelWidgets.return_value = []
        mock_pool = MagicMock(spec=QThreadPool)
        mock_session = MagicMock()
        mock_config = MagicMock()
        mock_session.config = mock_config

        with (
            patch.dict(
                os.environ,
                {"CI": "", "ARESTA_FAST_EXIT": "", "PYTEST_XDIST_WORKER": "gw0"},
                clear=False,
            ),
            patch("PySide6.QtWidgets.QApplication.instance", return_value=mock_app),
            patch("PySide6.QtCore.QThreadPool.globalInstance", return_value=mock_pool),
            patch("shiboken6.delete") as mock_shiboken_delete,
        ):
            conftest.pytest_sessionfinish(mock_session, 0)
            mock_app.closeAllWindows.assert_called_once()
            mock_app.processEvents.assert_called_once()
            mock_pool.waitForDone.assert_called_once_with(1000)
            conftest.pytest_unconfigure(mock_config)
            mock_shiboken_delete.assert_not_called()

    def test_pytest_unconfigure_trata_excecao_no_shiboken_delete(self) -> None:
        """Valida que falha no shiboken6.delete durante unconfigure é tratada graciosamente sem propagar exceção."""
        from PySide6.QtWidgets import QApplication

        mock_app = MagicMock(spec=QApplication)
        mock_app.topLevelWidgets.return_value = []
        mock_config = MagicMock()
        mock_config._aresta_exitstatus = 0

        with (
            patch.dict(
                os.environ,
                {"CI": "", "ARESTA_FAST_EXIT": "", "PYTEST_XDIST_WORKER": ""},
                clear=False,
            ),
            patch("PySide6.QtWidgets.QApplication.instance", return_value=mock_app),
            patch("shiboken6.delete", side_effect=RuntimeError("Erro no shiboken")),
        ):
            conftest.pytest_unconfigure(mock_config)
            mock_app.closeAllWindows.assert_called_once()

    def test_pytest_sessionfinish_ignora_quando_sem_qapplication(self) -> None:
        """Valida que o teardown conclui sem erros quando nenhuma QApplication estiver instanciada."""
        mock_session = MagicMock()
        with (
            patch("PySide6.QtWidgets.QApplication.instance", return_value=None),
            patch("PySide6.QtCore.QThreadPool.globalInstance", return_value=None),
        ):
            conftest.pytest_sessionfinish(mock_session, 0)

    def test_pytest_sessionfinish_trata_excecoes_graciosamente(self) -> None:
        """Valida que falhas inesperadas no teardown não quebram o encerramento do teste."""
        with patch(
            "PySide6.QtWidgets.QApplication.instance", side_effect=RuntimeError("Erro simulado")
        ):
            conftest.pytest_sessionfinish(None, 0)

    def test_pytest_unconfigure_executa_fast_exit_em_ambiente_ci(self) -> None:
        """Valida que no CI o processo encerra via fast-exit para contornar crash de teardown de DLLs."""
        mock_config = MagicMock()
        mock_config._aresta_exitstatus = 0

        with (
            patch.dict(os.environ, {"CI": "true"}),
            patch("faulthandler.disable") as mock_fh_disable,
            patch("sys.stdout.flush") as mock_stdout_flush,
            patch("sys.stderr.flush") as mock_stderr_flush,
            patch("ctypes.windll.kernel32.TerminateProcess", create=True) as mock_tp,
            patch("os._exit") as mock_exit,
        ):
            conftest.pytest_unconfigure(mock_config)
            mock_fh_disable.assert_called_once()
            mock_stdout_flush.assert_called_once()
            mock_stderr_flush.assert_called_once()
            if sys.platform == "win32":
                mock_tp.assert_called_once()
            mock_exit.assert_called_once_with(0)

    def test_pytest_unconfigure_preserva_status_de_falha_no_fast_exit(self) -> None:
        """Valida que status de falha do pytest (ex: 1) é repassado ao fast-exit."""
        mock_config = MagicMock()
        mock_config._aresta_exitstatus = 1

        with (
            patch.dict(os.environ, {"ARESTA_FAST_EXIT": "1"}, clear=False),
            patch("faulthandler.disable"),
            patch("sys.stdout.flush"),
            patch("sys.stderr.flush"),
            patch("ctypes.windll.kernel32.TerminateProcess", create=True) as mock_tp,
            patch("os._exit") as mock_exit,
        ):
            conftest.pytest_unconfigure(mock_config)
            if sys.platform == "win32":
                mock_tp.assert_called_once()
            mock_exit.assert_called_once_with(1)

    def test_pytest_unconfigure_nao_executa_exit_fora_do_ci(self) -> None:
        """Valida que fora do CI/ARESTA_FAST_EXIT o fast-exit não é invocado."""
        mock_config = MagicMock()
        with (
            patch.dict(os.environ, {"CI": "", "ARESTA_FAST_EXIT": ""}, clear=False),
            patch("ctypes.windll.kernel32.TerminateProcess", create=True) as mock_tp,
            patch("os._exit") as mock_exit,
        ):
            conftest.pytest_unconfigure(mock_config)
            mock_tp.assert_not_called()
            mock_exit.assert_not_called()

    def test_pytest_unconfigure_falha_com_codigo_erro_se_sessionfinish_nao_executou(self) -> None:
        """
        Valida que se o teardown ocorrer sem que pytest_sessionfinish tenha sido chamado
        (ex: exceção em pytest_configure ou erro interno do pytest), o unconfigure NÃO
        mascara o erro com status 0, repassando o código de erro interno (3).
        """
        mock_config = MagicMock(spec=[])  # Não possui o atributo _aresta_exitstatus

        with (
            patch.dict(os.environ, {"CI": "true"}),
            patch("faulthandler.disable"),
            patch("sys.stdout.flush"),
            patch("sys.stderr.flush"),
            patch("ctypes.windll.kernel32.TerminateProcess", create=True) as mock_tp,
            patch("os._exit") as mock_exit,
        ):
            conftest.pytest_unconfigure(mock_config)
            if sys.platform == "win32":
                mock_tp.assert_called_once()
            mock_exit.assert_called_once_with(3)

    def test_limpar_janelas_qt_ativas_fecha_janelas_e_processa_eventos(self) -> None:
        """Valida que a função fecha janelas e drena a fila de eventos do Qt."""
        from PySide6.QtWidgets import QApplication

        mock_app = MagicMock(spec=QApplication)
        with patch("PySide6.QtWidgets.QApplication.instance", return_value=mock_app):
            conftest.limpar_janelas_qt_ativas()
            mock_app.closeAllWindows.assert_called_once()
            mock_app.processEvents.assert_called_once()

    def test_limpar_janelas_qt_ativas_trata_excecao(self) -> None:
        """Valida que falha inesperada na limpeza de janelas é tratada sem propagar exceção."""
        with patch(
            "PySide6.QtWidgets.QApplication.instance", side_effect=RuntimeError("Falha simulada")
        ):
            conftest.limpar_janelas_qt_ativas()

    def test_pytest_configure_define_qt_qpa_platform_offscreen(self) -> None:
        """Valida que pytest_configure define QT_QPA_PLATFORM como offscreen se ausente."""
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("tests.bloqueador_rede.bloquear_acesso_externo"),
        ):
            mock_config = MagicMock()
            conftest.pytest_configure(mock_config)
            self.assertEqual(os.environ.get("QT_QPA_PLATFORM"), "offscreen")
            self.assertEqual(os.environ.get("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"), "True")
            self.assertEqual(os.environ.get("ARESTA_DESATIVAR_TELEMETRIA"), "1")

    def test_isolamento_automatico_de_keyring_e_diretorio_dados_em_testes(self) -> None:
        """
        Valida que a fixture autouse do conftest instala CofreChaveiroFake no keyring
        e redireciona ARESTA_DIRETORIO_DADOS para um diretório temporário isolado.
        """
        import keyring

        from editor.core.gerenciador_sessao import GerenciadorSessao, SessaoUsuario
        from editor.core.gerenciador_sessao_fake import CofreChaveiroFake
        from editor.core.storage import obter_diretorio_base_app

        backend = keyring.get_keyring()
        self.assertIsInstance(backend, CofreChaveiroFake)

        dir_dados_env = os.environ.get("ARESTA_DIRETORIO_DADOS", "")
        self.assertTrue(bool(dir_dados_env))
        self.assertEqual(str(obter_diretorio_base_app()), dir_dados_env)

        gerenciador = GerenciadorSessao()
        sessao = SessaoUsuario(
            email="isolado@arestaclimb.com",
            nome_completo="Teste Isolado",
            jwt_supabase="jwt.isolado.123",
            token_atualizacao="refresh.isolado.123",
        )
        gerenciador.salvar_sessao(sessao)
        self.assertIsNotNone(gerenciador.obter_sessao())
        gerenciador.limpar_sessao()
        self.assertIsNone(gerenciador.obter_sessao())

    def test_limpar_janelas_qt_ativas_encerra_e_destroi_janelas_top_level_fechadas(self) -> None:
        """Valida que limpar_janelas_qt_ativas aciona encerrar() e remove janelas top-level zumbis."""
        from PySide6.QtWidgets import QApplication, QWidget

        app = QApplication.instance()
        if app is None:
            app = QApplication([])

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
        assert isinstance(app, QApplication)
        assert janela in app.topLevelWidgets()

        import shiboken6

        conftest.limpar_janelas_qt_ativas()
        app.processEvents()

        self.assertTrue(encerrado["chamado"])
        self.assertFalse(shiboken6.isValid(janela))

    def test_limpar_janelas_qt_ativas_nao_destroi_popup_interno_de_completer_nem_widget_auxiliar(
        self,
    ) -> None:
        """
        Valida que limpar_janelas_qt_ativas não agenda deleteLater em popups C++ internos
        (como o QListView de QCompleter) nem em widgets auxiliares não-janela, evitando
        double-free / SIGSEGV durante DeferredDelete.
        """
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

        self.assertTrue(shiboken6.isValid(widget_auxiliar))
        self.assertTrue(shiboken6.isValid(popup))

        widget_auxiliar.deleteLater()
        app.processEvents()

    def test_limpar_janelas_qt_ativas_destroi_qmainwindow_com_completer_ativo_sem_double_free(
        self,
    ) -> None:
        """
        Valida que uma QMainWindow contendo QCompleter com popup ativo é destruída
        limpamente (levando o popup junto pelo destrutor C++ do QCompleter) sem double-free.
        """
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

        self.assertFalse(shiboken6.isValid(janela))
        self.assertFalse(shiboken6.isValid(popup))

    def test_configurar_diretorio_fontes_offscreen_windows_aponta_para_fonts_quando_disponivel(
        self,
    ) -> None:
        """
        Valida que configurar_diretorio_fontes_offscreen_windows copia apenas as fontes Segoe
        essenciais para um diretório enxuto no Windows em modo offscreen (evitando esgotar FDs),
        preserva QT_QPA_FONTDIR pré-configurado e não atua fora do Windows/offscreen.
        """
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmpdir:
            raiz_win = Path(tmpdir) / "win"
            dir_fonts = raiz_win / "Fonts"
            dir_fonts.mkdir(parents=True)
            (dir_fonts / "segoeui.ttf").write_bytes(b"font-ui")
            (dir_fonts / "SegoeIcons.ttf").write_bytes(b"font-icons")
            (dir_fonts / "arial_extra.ttf").write_bytes(b"nao-copiar")
            dir_destino = Path(tmpdir) / "cache_fonts"

            env_win = {"QT_QPA_PLATFORM": "offscreen", "WINDIR": str(raiz_win)}
            resultado = conftest.configurar_diretorio_fontes_offscreen_windows(
                ambiente=env_win,
                plataforma="win32",
                diretorio_destino=dir_destino,
            )
            self.assertEqual(resultado, dir_destino)
            self.assertEqual(env_win["QT_QPA_FONTDIR"], str(dir_destino))
            self.assertEqual(
                sorted(p.name for p in dir_destino.iterdir()),
                ["SegoeIcons.ttf", "segoeui.ttf"],
            )

            # Reexecução idempotente reutiliza arquivos já copiados com mesmo tamanho
            env_win_2 = {"QT_QPA_PLATFORM": "offscreen", "WINDIR": str(raiz_win)}
            self.assertEqual(
                conftest.configurar_diretorio_fontes_offscreen_windows(
                    ambiente=env_win_2,
                    plataforma="win32",
                    diretorio_destino=dir_destino,
                ),
                dir_destino,
            )

            # Preserva QT_QPA_FONTDIR pré-configurado
            env_custom = {
                "QT_QPA_PLATFORM": "offscreen",
                "WINDIR": str(raiz_win),
                "QT_QPA_FONTDIR": str(raiz_win / "CustomFonts"),
            }
            self.assertEqual(
                conftest.configurar_diretorio_fontes_offscreen_windows(
                    ambiente=env_custom,
                    plataforma="win32",
                    diretorio_destino=dir_destino,
                ),
                raiz_win / "CustomFonts",
            )

            # Não atua fora do Windows, fora de offscreen, quando Fonts não existe ou sem fontes Segoe
            self.assertIsNone(
                conftest.configurar_diretorio_fontes_offscreen_windows(
                    ambiente={"QT_QPA_PLATFORM": "offscreen", "WINDIR": str(raiz_win)},
                    plataforma="linux",
                    diretorio_destino=dir_destino,
                )
            )
            self.assertIsNone(
                conftest.configurar_diretorio_fontes_offscreen_windows(
                    ambiente={"QT_QPA_PLATFORM": "windows", "WINDIR": str(raiz_win)},
                    plataforma="win32",
                    diretorio_destino=dir_destino,
                )
            )
            self.assertIsNone(
                conftest.configurar_diretorio_fontes_offscreen_windows(
                    ambiente={"QT_QPA_PLATFORM": "offscreen", "WINDIR": str(raiz_win / "ausente")},
                    plataforma="win32",
                    diretorio_destino=dir_destino,
                )
            )
            dir_sem_segoe = Path(tmpdir) / "win_vazio"
            (dir_sem_segoe / "Fonts").mkdir(parents=True)
            self.assertIsNone(
                conftest.configurar_diretorio_fontes_offscreen_windows(
                    ambiente={"QT_QPA_PLATFORM": "offscreen", "WINDIR": str(dir_sem_segoe)},
                    plataforma="win32",
                    diretorio_destino=dir_destino,
                )
            )

    def test_stub_windll_nao_usa_unittest_mock(self) -> None:
        """Valida que _WinDLLStub em conftest provê kernel32 sem depender de unittest.mock."""
        stub = conftest._WinDLLStub()
        self.assertEqual(stub.kernel32.GetCurrentProcess(), 0)
        self.assertTrue(stub.kernel32.TerminateProcess(0, 0))
