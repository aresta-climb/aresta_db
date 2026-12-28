# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QWidget

from editor.controllers.publish_controller import DialogoSucessoPR, PublishController
from editor.views.publish_dialog import PublishDialog


class TestPublishController(unittest.TestCase):
    """Testes de integração para o PublishController."""

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.workspace_mock = MagicMock()
        self.auth_mock = MagicMock()
        self.historico_mock = MagicMock()
        self.storage_mock = MagicMock()
        self.parent_mock = MagicMock()

        # Configura o histórico e compilação como limpos por padrão
        self.historico_mock.obter_pilha().isClean.return_value = True
        self.auth_mock.recuperar_token.return_value = "fake_token"
        self.workspace_mock.processar_renomeacao_e_compilacao.return_value = (
            Path("/fake"),
            [],
            False,
        )
        self.workspace_mock.obter_caminho_database.return_value = Path("/fake/database")
        self.workspace_mock.caminho_raiz = None

        self.controller = PublishController(
            workspace=self.workspace_mock,
            auth=self.auth_mock,
            historico=self.historico_mock,
            storage=self.storage_mock,
            parent=self.parent_mock,
        )

    def _aguardar_verificacao_atualizacao(self) -> None:
        worker = self.controller._worker_verificacao_atualizacao
        if worker is not None:
            worker.wait(5000)
        self.app.processEvents()

    def tearDown(self) -> None:
        for attr in (
            "_worker_verificacao_atualizacao",
            "_worker_pre_verificacao",
            "_worker_conflito",
            "_worker_pr",
        ):
            w = getattr(self.controller, attr, None)
            if w is not None and hasattr(w, "wait"):
                w.wait(2000)
        for w in list(self.controller._workers_finalizando):
            if hasattr(w, "wait"):
                w.wait(2000)
        self.app.processEvents()

    def test_dialogo_sucesso_pr_abrir_link(self):
        """Testa abertura de link no DialogoSucessoPR."""
        from editor.views.dialogos_sistema_fake import usar_dialogos_sistema_fake

        dialogo = DialogoSucessoPR(pr_url="https://github.com/fake/pr/1")
        with usar_dialogos_sistema_fake() as provedor:
            dialogo.abrir_link()
            self.assertEqual(provedor.urls_abertas, ["https://github.com/fake/pr/1"])

    def test_ler_salvar_meta_experimental_sem_caminho_raiz(self):
        """Testa _ler e _salvar_meta_experimental quando workspace não tem caminho_raiz."""
        self.controller.workspace = MagicMock(spec=[])
        self.assertEqual(self.controller._ler_meta_experimental(), {})
        # Não deve lançar erro ao salvar
        self.controller._salvar_meta_experimental({"teste": 1})

    def test_ler_salvar_meta_experimental_com_arquivo(self):
        """Testa leitura e escrita no arquivo croqui_experimental.yaml."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            self.controller.workspace.caminho_raiz = tmp_path

            # Inicialmente vazio
            self.assertEqual(self.controller._ler_meta_experimental(), {})

            # Salva dados
            meta_dados = {"pull_request_branch": "branch1", "pull_request_url": "url1"}
            self.controller._salvar_meta_experimental(meta_dados)

            # Lê de volta
            lido = self.controller._ler_meta_experimental()
            self.assertEqual(lido, meta_dados)

    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_nao_deve_publicar_se_nao_autenticado(self, messagebox_mock):
        """Se auth ou workspace não existirem, não deve prosseguir."""
        self.controller.auth = None
        self.controller.iniciar_publicacao()
        self.historico_mock.obter_pilha().isClean.assert_not_called()

    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_deve_perguntar_salvamento_se_historico_sujo(self, messagebox_mock):
        """Se o histórico tiver modificações, deve perguntar se quer salvar."""
        self.historico_mock.obter_pilha().isClean.return_value = False
        messagebox_mock.question.return_value = QMessageBox.StandardButton.Cancel

        self.controller.iniciar_publicacao()
        self._aguardar_verificacao_atualizacao()

        messagebox_mock.question.assert_called_once()
        self.parent_mock.salvar_croqui.assert_not_called()

    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_deve_salvar_e_prosseguir_se_usuario_confirmar_salvamento(self, messagebox_mock):
        """Se o usuário clicar em Salvar no diálogo de histórico sujo, deve acionar salvar_croqui."""
        self.historico_mock.obter_pilha().isClean.return_value = False
        messagebox_mock.question.return_value = QMessageBox.StandardButton.Save

        with patch.object(self.controller, "_prosseguir_publicacao") as mock_prosseguir:

            def mock_salvar(callback_sucesso=None):
                if callback_sucesso:
                    callback_sucesso()

            self.parent_mock.salvar_croqui.side_effect = mock_salvar

            self.controller.iniciar_publicacao()
            self._aguardar_verificacao_atualizacao()

            self.parent_mock.salvar_croqui.assert_called_once()
            mock_prosseguir.assert_called_once()

    @patch("editor.controllers.publish_controller.QProgressDialog")
    @patch("editor.controllers.publish_controller.PublishDialog")
    @patch("editor.controllers.publish_controller.PublishController._ler_meta_experimental")
    def test_deve_abrir_dialogo_se_pr_nao_existe(
        self, ler_meta_mock, dialog_mock_class, progress_mock
    ):
        """Se o croqui não tem PR aberta, deve pedir título e descrição."""
        ler_meta_mock.return_value = {}
        self.controller.croqui_data = {"id": "novo_croqui"}
        dialog_mock = dialog_mock_class.return_value
        dialog_mock.exec.return_value = 1  # Accepted
        dialog_mock.obter_dados.return_value = {"titulo": "Test", "descricao": "Desc"}

        with patch("editor.controllers.publish_controller.TarefaPublicacao") as tarefa_mock_class:
            tarefa_mock = tarefa_mock_class.return_value
            self.controller.iniciar_publicacao()
            self._aguardar_verificacao_atualizacao()

            dialog_mock_class.assert_called_once()
            dialog_mock.exec.assert_called_once()
            tarefa_mock_class.assert_called_once()
            tarefa_mock.start.assert_called_once()

    def test_deve_pular_dialogo_se_pr_ja_existe_e_esta_aberta(self):
        """Se o croqui já tem PR aberta, pré-verifica em QThread e inicia atualização sem PublishDialog."""
        from editor.core.servico_submissao import StatusSincronizacao
        from editor.core.servico_submissao_fake import ServicoSubmissaoFake

        with tempfile.TemporaryDirectory() as tmpdir:
            from PySide6.QtCore import QTimer

            raiz = Path(tmpdir)
            (raiz / "database").mkdir()
            (raiz / "database" / "croqui.yaml").write_text("id: meu_croqui\n", encoding="utf-8")
            servico = ServicoSubmissaoFake(caminho_repo_base=raiz / "repo_base")
            (raiz / "repo_base").mkdir()
            servico.configurar_proxima_sincronizacao(StatusSincronizacao.ATUALIZADO)
            servico.configurar_proximo_auto_merge(
                houve_auto_merge=False, commit_base_sha_atualizado="b" * 40
            )
            parent = _JanelaParentFake({"id": "meu_croqui", "nome": "Meu Croqui"})
            self.controller.parent = parent
            self.controller.servico_submissao = servico
            self.controller.croqui_data = {"id": "meu_croqui"}
            self.controller.workspace.caminho_raiz = raiz
            self.controller.workspace.obter_caminho_database.return_value = raiz / "database"
            self.controller.auth.obter_sessao.return_value = _criar_sessao_valida()
            self.controller._salvar_meta_experimental(
                {
                    "pull_request_branch": "edicao-meu_croqui-1234",
                    "pull_request_url": "https://github.com/aresta-climb/aresta_db/pull/1",
                }
            )
            self.controller._verificador_pr_aberta = lambda _u: True

            dialogos_vistos: list[str] = []

            def _fechar_modais() -> None:
                w = QApplication.activeModalWidget()
                if isinstance(w, DialogoSucessoPR):
                    dialogos_vistos.append("sucesso")
                    w.accept()

            timer = QTimer(parent)
            timer.timeout.connect(_fechar_modais)
            timer.start(15)
            try:
                self.controller.iniciar_publicacao()
                self._aguardar_verificacao_atualizacao()
                assert self.controller._worker_pre_verificacao is not None
                self.controller._worker_pre_verificacao.wait(5000)
                self.app.processEvents()
                assert self.controller._worker_pr is not None
                self.controller._worker_pr.wait(5000)
                self.app.processEvents()
            finally:
                timer.stop()

            self.assertEqual(len(servico.submissoes_registradas), 1)
            self.assertEqual(
                servico.submissoes_registradas[0]["branch"],
                "edicao-meu_croqui-1234",
            )
            self.assertEqual(
                self.controller._ler_meta_experimental().get("commit_base_sha"), "b" * 40
            )
            self.assertEqual(dialogos_vistos, ["sucesso"])
            self.assertEqual(parent.pausas_disco, parent.retomadas_disco)

    def test_prosseguir_publicacao_erro_api_github_continua_aberto(self):
        """Quando _verificar_pr_aberta_no_github sofre erro de rede, mantém PR como aberta e sincroniza."""
        import socket

        from editor.controllers.publish_controller import _verificar_pr_aberta_no_github

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            porta_fechada = sock.getsockname()[1]

        self.assertTrue(
            _verificar_pr_aberta_no_github(
                "https://github.com/aresta-climb/aresta_db/pull/1",
                url_api_github=f"http://127.0.0.1:{porta_fechada}",
                timeout=1.0,
            )
        )

    def test_deve_abrir_dialogo_se_pr_fechado_ou_merged(self):
        """Se a PR foi fechada/merged, limpa o meta antigo e abre PublishDialog real para nova PR."""
        from PySide6.QtCore import QTimer

        from editor.core.servico_submissao_fake import ServicoSubmissaoFake

        with tempfile.TemporaryDirectory() as tmpdir:
            raiz = Path(tmpdir)
            (raiz / "database").mkdir()
            (raiz / "database" / "croqui.yaml").write_text("id: meu_croqui\n", encoding="utf-8")
            (raiz / "repo_base").mkdir()
            parent = _JanelaParentFake({"id": "meu_croqui", "nome": "Meu Croqui"})
            self.controller.parent = parent
            servico_fake = ServicoSubmissaoFake(caminho_repo_base=raiz / "repo_base")
            self.controller.servico_submissao = servico_fake
            self.controller.croqui_data = {"id": "meu_croqui"}
            self.controller.workspace.caminho_raiz = raiz
            self.controller.workspace.obter_caminho_database.return_value = raiz / "database"
            self.controller.auth.obter_sessao.return_value = _criar_sessao_valida()
            self.controller._salvar_meta_experimental(
                {
                    "pull_request_branch": "edicao-meu_croqui-1234",
                    "pull_request_url": "https://github.com/aresta-climb/aresta_db/pull/1",
                    "pull_request_fork_owner": "renato",
                }
            )
            self.controller._verificador_pr_aberta = lambda _u: False

            eventos_dialogo: list[str] = []

            def _responder_modais() -> None:
                w = QApplication.activeModalWidget()
                if isinstance(w, PublishDialog):
                    eventos_dialogo.append("publish_dialog")
                    w.edit_titulo.setText("Nova PR limpa")
                    w.edit_descricao.setPlainText("Descrição nova")
                    w.accept()
                elif isinstance(w, DialogoSucessoPR):
                    eventos_dialogo.append("sucesso")
                    w.accept()

            timer = QTimer(parent)
            timer.timeout.connect(_responder_modais)
            timer.start(15)
            try:
                self.controller.iniciar_publicacao()
                self._aguardar_verificacao_atualizacao()
                assert self.controller._worker_pre_verificacao is not None
                self.controller._worker_pre_verificacao.wait(5000)
                self.app.processEvents()
                assert self.controller._worker_pr is not None
                self.controller._worker_pr.wait(5000)
                self.app.processEvents()
            finally:
                timer.stop()

            self.assertEqual(eventos_dialogo, ["publish_dialog", "sucesso"])
            self.assertEqual(len(servico_fake.submissoes_registradas), 1)
            self.assertNotEqual(
                servico_fake.submissoes_registradas[0]["branch"], "edicao-meu_croqui-1234"
            )
            self.assertEqual(
                self.controller._ler_meta_experimental().get("pull_request_fork_owner"),
                "aresta-climb",
            )
            self.assertEqual(parent.pausas_disco, parent.retomadas_disco)

    @patch("editor.controllers.publish_controller.DialogoSucessoPR")
    @patch("editor.controllers.publish_controller.PublishController._ler_meta_experimental")
    @patch("editor.controllers.publish_controller.PublishController._salvar_meta_experimental")
    def test_on_sucesso_deve_exibir_dialogo_sucesso(
        self, salvar_meta_mock, ler_meta_mock, dialog_mock_class
    ):
        """No sucesso, deve salvar yaml direto e abrir DialogoSucessoPR."""
        ler_meta_mock.return_value = {}
        self.controller.croqui_data = {"id": "meu_croqui"}

        self.controller._on_sucesso("https://github.com/fake/pr/1", "minha_branch", "renato")

        salvar_meta_mock.assert_called_once()
        dados_salvos = salvar_meta_mock.call_args[0][0]
        self.assertEqual(dados_salvos["pull_request_url"], "https://github.com/fake/pr/1")

        # Verifica se o dialogo foi aberto com a mensagem de criacao
        dialog_mock_class.assert_called_once_with(
            "https://github.com/fake/pr/1",
            self.parent_mock,
            titulo="Sucesso",
            mensagem_personalizada="Proposta de mudança publicada com sucesso!",
        )

    @patch("editor.controllers.publish_controller.DialogoSucessoPR")
    @patch("editor.controllers.publish_controller.PublishController._ler_meta_experimental")
    @patch("editor.controllers.publish_controller.PublishController._salvar_meta_experimental")
    def test_on_sucesso_deve_exibir_dialogo_sucesso_para_atualizacao(
        self, salvar_meta_mock, ler_meta_mock, dialog_mock_class
    ):
        """Ao receber 'atualizado', deve ler a URL original do YAML e usar msg de atualizacao."""
        ler_meta_mock.return_value = {"pull_request_url": "https://github.com/fake/pr/existente"}
        self.controller.croqui_data = {"id": "meu_croqui"}

        self.controller._on_sucesso("atualizado", "branch_existente", "renato")

        salvar_meta_mock.assert_called_once()
        dados_salvos = salvar_meta_mock.call_args[0][0]
        self.assertEqual(dados_salvos["pull_request_branch"], "branch_existente")
        self.assertEqual(dados_salvos["pull_request_fork_owner"], "renato")
        self.assertEqual(dados_salvos["pull_request_url"], "https://github.com/fake/pr/existente")

        dialog_mock_class.assert_called_once_with(
            "https://github.com/fake/pr/existente",
            self.parent_mock,
            titulo="Sucesso",
            mensagem_personalizada="Proposta de mudança atualizada com sucesso!",
        )
        dialog_mock = dialog_mock_class.return_value
        dialog_mock.exec.assert_called_once()

    def test_on_aviso_deve_exibir_dialogo_sucesso(self):
        """Quando ocorre aviso com PR vinculada, fecha o progresso e exibe DialogoSucessoPR real."""
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QProgressDialog

        with tempfile.TemporaryDirectory() as tmpdir:
            raiz = Path(tmpdir)
            parent = _JanelaParentFake()
            self.controller.parent = parent
            self.controller.workspace.caminho_raiz = raiz
            self.controller._salvar_meta_experimental(
                {"pull_request_url": "https://github.com/fake/pr/1"}
            )
            progresso = QProgressDialog("Enviando...", "", 0, 100, parent)
            progresso.show()
            self.controller.progresso_pr = progresso

            mensagem_aviso = "Nenhuma alteração foi detectada."
            dialogos: list[tuple[str, str, str]] = []

            def _fechar_dialogo() -> None:
                w = QApplication.activeModalWidget()
                if isinstance(w, DialogoSucessoPR):
                    dialogos.append((w.pr_url, w.windowTitle(), w.label_mensagem.text()))
                    w.accept()

            timer = QTimer(parent)
            timer.timeout.connect(_fechar_dialogo)
            timer.start(15)
            try:
                self.controller._on_aviso(mensagem_aviso)
            finally:
                timer.stop()

            self.assertIsNone(self.controller.progresso_pr)
            self.assertFalse(progresso.isVisible())
            self.assertEqual(
                dialogos,
                [("https://github.com/fake/pr/1", "Tudo Atualizado", mensagem_aviso)],
            )

    @patch("editor.controllers.publish_controller.DialogoSucessoPR")
    @patch("editor.views.dialogos_mensagem.QMessageBox")
    @patch("editor.controllers.publish_controller.PublishController._ler_meta_experimental")
    def test_on_aviso_sem_pr_url_exibe_information(
        self, ler_meta_mock, messagebox_mock, dialog_mock_class
    ):
        """Testa aviso sem PR salvo exibindo QMessageBox.information."""
        ler_meta_mock.return_value = {}
        self.controller.progresso_pr = MagicMock()

        self.controller._on_aviso("Aviso sem PR")

        messagebox_mock.information.assert_called_once_with(
            self.parent_mock, "Tudo Atualizado", "Aviso sem PR"
        )

    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_on_erro_exibe_critical(self, messagebox_mock):
        """Testa exibição de erro crítico no callback _on_erro."""
        self.controller.progresso_pr = MagicMock()
        self.controller._on_erro("Erro de teste na publicação")
        messagebox_mock.critical.assert_called_once_with(
            self.parent_mock,
            "Erro na Publicação",
            "Falha ao enviar proposta de mudança:\nErro de teste na publicação",
        )

    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_on_erro_exibe_critical_com_arquivos_fora_do_escopo(self, messagebox_mock):
        """Testa exibição de erro crítico enriquecido com arquivos fora do escopo."""
        self.controller.progresso_pr = MagicMock()
        msg_erro = (
            "Erro ao formalizar proposta de mudança no GitHub (400):\n"
            "Violação de segurança: apenas alterações dentro da pasta 'database/' são permitidas. A branch foi removida.\n\n"
            "Arquivos fora do escopo permitidos:\n"
            "• README.md\n"
            "• uv.lock"
        )
        self.controller._on_erro(msg_erro)
        messagebox_mock.critical.assert_called_once()
        texto_exibido = messagebox_mock.critical.call_args[0][2]
        self.assertIn("Arquivos fora do escopo permitidos:", texto_exibido)
        self.assertIn("• README.md", texto_exibido)
        self.assertIn("• uv.lock", texto_exibido)

    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_on_erro_sessao_expirada_exibe_warning(self, messagebox_mock):
        """Testa exibição de warning quando a sessão do usuário estiver expirada."""
        self.controller.progresso_pr = MagicMock()
        self.controller._on_erro("Sessão expirada. Por favor, entre novamente no app.")
        messagebox_mock.warning.assert_called_once()
        self.assertIn("Sessão Expirada", messagebox_mock.warning.call_args[0][1])

    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_iniciar_publicacao_bloqueia_quando_detectada_atualizacao_na_store(
        self, messagebox_mock
    ):
        """Se o ServicoLoja detectar nova versão, deve bloquear a publicação e permitir atualizar."""
        from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao

        self.controller.servico_loja = MagicMock()
        res = ResultadoAtualizacao(
            status=StatusAtualizacao.ATUALIZACAO_DISPONIVEL, versao_disponivel="2.0.0.0"
        )
        self.controller.servico_loja.verificar_atualizacoes_disponiveis.return_value = res

        # Simula usuário clicando no botão de atualizar (Sim/Ok)
        messagebox_mock.warning.return_value = QMessageBox.StandardButton.Ok

        self.controller.iniciar_publicacao()
        self._aguardar_verificacao_atualizacao()

        self.controller.servico_loja.verificar_atualizacoes_disponiveis.assert_called_once()
        messagebox_mock.warning.assert_called_once()
        self.controller.servico_loja.solicitar_instalacao_atualizacao.assert_called_once_with(res)
        # O histórico nem deve ter sido checado para salvar
        self.historico_mock.obter_pilha().isClean.assert_not_called()

    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_iniciar_publicacao_bloqueia_e_cancela_se_usuario_recusar_atualizar(
        self, messagebox_mock
    ):
        """Se o usuário cancelar o diálogo de atualização da Store, não chama a instalação."""
        from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao

        self.controller.servico_loja = MagicMock()
        res = ResultadoAtualizacao(
            status=StatusAtualizacao.ATUALIZACAO_DISPONIVEL, versao_disponivel="2.0.0.0"
        )
        self.controller.servico_loja.verificar_atualizacoes_disponiveis.return_value = res

        # Simula usuário clicando em Cancelar
        messagebox_mock.warning.return_value = QMessageBox.StandardButton.Cancel

        self.controller.iniciar_publicacao()
        self._aguardar_verificacao_atualizacao()

        messagebox_mock.warning.assert_called_once()
        self.controller.servico_loja.solicitar_instalacao_atualizacao.assert_not_called()
        self.historico_mock.obter_pilha().isClean.assert_not_called()

    @patch.object(PublishController, "_prosseguir_publicacao")
    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_iniciar_publicacao_bypass_quando_fora_da_store(self, messagebox_mock, mock_prosseguir):
        """Quando fora da Store (NAO_APLICAVEL), deve prosseguir com a verificação de histórico/salvamento."""
        from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao

        self.controller.servico_loja = MagicMock()
        self.controller.servico_loja.verificar_atualizacoes_disponiveis.return_value = (
            ResultadoAtualizacao(status=StatusAtualizacao.NAO_APLICAVEL)
        )

        self.controller.iniciar_publicacao()
        self._aguardar_verificacao_atualizacao()

        self.controller.servico_loja.verificar_atualizacoes_disponiveis.assert_called_once()
        # Segue para checar o histórico e prosseguir normalmente
        self.historico_mock.obter_pilha().isClean.assert_called_once()
        mock_prosseguir.assert_called_once()

    @patch.object(PublishController, "_prosseguir_publicacao")
    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_iniciar_publicacao_bypass_em_erro_de_conexao(self, messagebox_mock, mock_prosseguir):
        """Em caso de falha de conexão na checagem da Store (ERRO_CHECAGEM), concede fallback aberto."""
        from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao

        self.controller.servico_loja = MagicMock()
        self.controller.servico_loja.verificar_atualizacoes_disponiveis.return_value = (
            ResultadoAtualizacao(status=StatusAtualizacao.ERRO_CHECAGEM, mensagem="Timeout")
        )

        self.controller.iniciar_publicacao()
        self._aguardar_verificacao_atualizacao()

        self.controller.servico_loja.verificar_atualizacoes_disponiveis.assert_called_once()
        self.historico_mock.obter_pilha().isClean.assert_called_once()
        mock_prosseguir.assert_called_once()

    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_iniciar_publicacao_bloqueia_se_houver_erro_de_compilacao_e_usuario_recusar(
        self, messagebox_mock
    ):
        """Se a compilação do croqui falhar com erro e o usuário recusar envio, não deve prosseguir."""
        from PySide6.QtWidgets import QMessageBox

        messagebox_mock.StandardButton = QMessageBox.StandardButton
        messagebox_mock.question.return_value = QMessageBox.StandardButton.No

        self.controller.workspace.processar_renomeacao_e_compilacao.return_value = (
            Path("/fake"),
            ["[ERRO] Campo obrigatório ausente no croqui.yaml"],
        )
        self.controller.croqui_data = {"id": "meu_croqui"}

        with patch.object(self.controller, "_prosseguir_publicacao") as mock_prosseguir:
            self.controller.iniciar_publicacao()
            self._aguardar_verificacao_atualizacao()

            messagebox_mock.question.assert_called_once()
            self.assertIn("possui erros de compilação", messagebox_mock.question.call_args[0][2])
            mock_prosseguir.assert_not_called()

    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_iniciar_publicacao_prossegue_se_houver_erro_mas_usuario_confirmar(
        self, messagebox_mock
    ):
        """Se a compilação do croqui falhar com erro mas o usuário confirmar envio, deve prosseguir."""
        from PySide6.QtWidgets import QMessageBox

        messagebox_mock.StandardButton = QMessageBox.StandardButton
        messagebox_mock.question.return_value = QMessageBox.StandardButton.Yes

        self.controller.workspace.processar_renomeacao_e_compilacao.return_value = (
            Path("/fake"),
            ["[ERRO] Campo obrigatório ausente no croqui.yaml"],
        )
        self.controller.croqui_data = {"id": "meu_croqui"}

        with patch.object(self.controller, "_prosseguir_publicacao") as mock_prosseguir:
            self.controller.iniciar_publicacao()
            self._aguardar_verificacao_atualizacao()

            messagebox_mock.question.assert_called_once()
            mock_prosseguir.assert_called_once()

    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_iniciar_publicacao_bloqueia_se_compilacao_lancar_excecao_e_usuario_recusar(
        self, messagebox_mock
    ):
        """Se a compilação lançar exceção e o usuário recusar, deve exibir question e bloquear."""
        from PySide6.QtWidgets import QMessageBox

        messagebox_mock.StandardButton = QMessageBox.StandardButton
        messagebox_mock.question.return_value = QMessageBox.StandardButton.No

        self.controller.workspace.processar_renomeacao_e_compilacao.side_effect = Exception(
            "Falha grave de parser"
        )
        self.controller.croqui_data = {"id": "meu_croqui"}

        with patch.object(self.controller, "_prosseguir_publicacao") as mock_prosseguir:
            self.controller.iniciar_publicacao()
            self._aguardar_verificacao_atualizacao()

            messagebox_mock.question.assert_called_once()
            self.assertIn(
                "Ocorreu um erro ao validar a compilação", messagebox_mock.question.call_args[0][2]
            )
            mock_prosseguir.assert_not_called()

    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_validar_compilacao_limpa_com_retorno_triplo(self, messagebox_mock):
        """Valida que o retorno de 3 elementos (Path, list[str], bool) é tratado sem erro de desempacotamento."""
        self.controller.workspace.processar_renomeacao_e_compilacao.return_value = (
            Path("/fake"),
            [],
            False,
        )
        self.controller.croqui_data = {"id": "meu_croqui"}
        self.assertTrue(self.controller._validar_compilacao_limpa())
        messagebox_mock.critical.assert_not_called()

    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_validar_compilacao_limpa_com_retorno_triplo_com_erros(self, messagebox_mock):
        """Valida que erros na lista solicitam confirmação e retornam False se o usuário cancelar."""
        from PySide6.QtWidgets import QMessageBox

        messagebox_mock.StandardButton = QMessageBox.StandardButton
        messagebox_mock.question.return_value = QMessageBox.StandardButton.No

        self.controller.workspace.processar_renomeacao_e_compilacao.return_value = (
            Path("/fake"),
            ["[ERRO] Falha de validação"],
            False,
        )
        self.controller.croqui_data = {"id": "meu_croqui"}
        self.assertFalse(self.controller._validar_compilacao_limpa())
        messagebox_mock.question.assert_called_once()
        self.assertIn("possui erros de compilação", messagebox_mock.question.call_args[0][2])

    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_validar_compilacao_limpa_com_erros_usuario_confirma_envio(self, messagebox_mock):
        """Valida que se o usuário confirmar o envio com erros de compilação, o método retorna True."""
        from PySide6.QtWidgets import QMessageBox

        messagebox_mock.StandardButton = QMessageBox.StandardButton
        messagebox_mock.question.return_value = QMessageBox.StandardButton.Yes

        self.controller.workspace.processar_renomeacao_e_compilacao.return_value = (
            Path("/fake"),
            ["[ERRO] Falha de validação"],
            False,
        )
        self.controller.croqui_data = {"id": "meu_croqui"}
        self.assertTrue(self.controller._validar_compilacao_limpa())
        messagebox_mock.question.assert_called_once()

    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_validar_compilacao_limpa_com_ferros_sem_erro(self, messagebox_mock):
        """Valida que menção a 'ferros' em mensagens normais não bloqueia a submissão."""
        self.controller.workspace.processar_renomeacao_e_compilacao.return_value = (
            Path("/fake"),
            ["[br_mg_ferros_ferros] (1/1)", "  Gerando thumbnail: imagens/capa_p0_i0.webp"],
            False,
        )
        self.controller.croqui_data = {"id": "br_mg_ferros_ferros"}
        self.assertTrue(self.controller._validar_compilacao_limpa())
        messagebox_mock.critical.assert_not_called()

    @patch("editor.views.dialogos_mensagem.QMessageBox")
    def test_validar_compilacao_limpa_com_retorno_duplo(self, messagebox_mock):
        """Garante compatibilidade retroativa com workspaces que retornam tupla de 2 elementos."""
        self.controller.workspace.processar_renomeacao_e_compilacao.return_value = (
            Path("/fake"),
            [],
        )
        self.controller.croqui_data = {"id": "meu_croqui"}
        self.assertTrue(self.controller._validar_compilacao_limpa())
        messagebox_mock.critical.assert_not_called()

    def test_obter_resumo_arquivos_com_servico_injetado(self):
        """Testa _obter_resumo_arquivos delegando para servico_submissao."""
        self.controller.servico_submissao = MagicMock()
        self.controller.servico_submissao.obter_arquivos_modificados.return_value = [
            "croqui.yaml",
            "imagens/nova_foto.jpg",
        ]
        self.controller.croqui_data = {"id": "meu_croqui"}
        self.controller.workspace.obter_caminho_database.return_value = Path("/fake/dir")

        with patch("pathlib.Path.is_dir", return_value=True):
            resumo = self.controller._obter_resumo_arquivos()
            self.assertEqual(resumo, ["croqui.yaml", "imagens/nova_foto.jpg"])
            self.controller.servico_submissao.obter_arquivos_modificados.assert_called_once_with(
                Path("/fake/dir"), "meu_croqui"
            )

    def test_obter_resumo_arquivos_com_storage_fallback(self):
        """Testa instanciação automática de ServicoSubmissao a partir do storage."""
        self.controller.servico_submissao = None
        self.controller.storage.obter_caminho_base_repo.return_value = Path("/fake/repo")
        self.controller.croqui_data = {"id": "meu_croqui"}
        self.controller.workspace.obter_caminho_database.return_value = Path("/fake/dir")

        with patch("pathlib.Path.is_dir", return_value=True):
            with patch(
                "editor.core.servico_submissao.ServicoSubmissao.obter_arquivos_modificados",
                return_value=["croqui.yaml"],
            ):
                resumo = self.controller._obter_resumo_arquivos()
                self.assertEqual(resumo, ["croqui.yaml"])

    def test_obter_resumo_arquivos_sem_database_ou_id(self):
        """Testa retorno vazio quando caminho_db ou id_croqui não existem."""
        self.controller.croqui_data = None
        self.controller.workspace.caminho_raiz = None
        self.controller.workspace.obter_caminho_database.return_value = None
        self.assertEqual(self.controller._obter_resumo_arquivos(), [])

        # Sem método obter_caminho_database no workspace
        self.controller.workspace = MagicMock(spec=[])
        self.assertEqual(self.controller._obter_resumo_arquivos(), [])

        # caminho_db não é diretório
        self.controller.workspace = MagicMock()
        self.controller.workspace.obter_caminho_database.return_value = Path("/nao_diretorio")
        with patch("pathlib.Path.is_dir", return_value=False):
            self.assertEqual(self.controller._obter_resumo_arquivos(), [])

        # storage sem obter_caminho_base_repo
        self.controller.croqui_data = {"id": "croqui"}
        self.controller.servico_submissao = None
        self.controller.storage = MagicMock(spec=[])
        with patch("pathlib.Path.is_dir", return_value=True):
            self.assertEqual(self.controller._obter_resumo_arquivos(), [])

    def test_publish_dialog_com_resumo_arquivos(self):
        """Testa instanciação do PublishDialog com lista de arquivos e DCO."""
        dialogo = PublishDialog(
            titulo_padrao="Meu Croqui",
            resumo_arquivos=["croqui.yaml", "foto.jpg"],
        )
        self.assertEqual(dialogo.windowTitle(), "Enviar Proposta de Mudança")
        self.assertEqual(dialogo.edit_titulo.text(), "Croqui: Meu Croqui")
        dados = dialogo.obter_dados()
        self.assertEqual(dados["titulo"], "Croqui: Meu Croqui")

        # Verifica se o link do DCO aponta para CONTRIBUINDO.md
        labels = [c for c in dialogo.findChildren(QLabel) if "CONTRIBUINDO.md" in c.text()]
        self.assertTrue(len(labels) > 0)
        self.assertIn(
            "https://github.com/aresta-climb/aresta_db/blob/main/CONTRIBUINDO.md", labels[0].text()
        )

    def test_deve_abrir_dialogo_se_pr_retornar_404(self):
        """Se o status do PR retornar 404 na API pública, _verificar_pr_aberta_no_github retorna False."""
        import json
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        from editor.controllers.publish_controller import _verificar_pr_aberta_no_github

        class _Handler404(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                corpo = json.dumps({"message": "Not Found"}).encode("utf-8")
                self.send_response(404)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def log_message(self, format: str, *args: object) -> None:
                _ = (format, args)

        servidor = ThreadingHTTPServer(("127.0.0.1", 0), _Handler404)
        porta = servidor.server_address[1]
        thread = threading.Thread(target=servidor.serve_forever, daemon=True)
        thread.start()
        try:
            self.assertFalse(
                _verificar_pr_aberta_no_github(
                    "https://github.com/aresta-climb/aresta_db/pull/999",
                    url_api_github=f"http://127.0.0.1:{porta}",
                )
            )
        finally:
            servidor.shutdown()
            servidor.server_close()
            thread.join(timeout=2.0)

    def test_init_com_auth_none_instancia_gerenciador_sessao(self):
        """PublishController(workspace, auth=None) deve instanciar GerenciadorSessao padrão."""
        controller = PublishController(
            workspace=self.workspace_mock,
            auth=None,
            historico=self.historico_mock,
            storage=self.storage_mock,
            parent=self.parent_mock,
        )
        self.assertIsNotNone(controller.auth)

    @patch("editor.controllers.publish_controller.QProgressDialog")
    @patch("editor.controllers.publish_controller.PublishDialog")
    @patch("editor.controllers.publish_controller.TarefaPublicacao")
    def test_prosseguir_publicacao_com_obter_sessao(
        self, tarefa_mock_class, dialog_mock_class, progress_mock
    ):
        """Testa _prosseguir_publicacao quando auth tem método obter_sessao."""
        dialog_mock = dialog_mock_class.return_value
        dialog_mock.exec.return_value = 1
        dialog_mock.obter_dados.return_value = {"titulo": "T", "descricao": "D"}

        mock_sessao = MagicMock()
        mock_sessao.jwt_supabase = "jwt_ativo"
        self.controller.auth = MagicMock(spec=["obter_sessao"])
        self.controller.auth.obter_sessao.return_value = mock_sessao

        self.controller._prosseguir_publicacao()

        args, kwargs = tarefa_mock_class.call_args
        self.assertEqual(kwargs.get("token"), "jwt_ativo")
        self.assertEqual(kwargs.get("sessao"), mock_sessao)

    @patch("editor.controllers.publish_controller.QProgressDialog")
    @patch("editor.controllers.publish_controller.PublishDialog")
    @patch("editor.controllers.publish_controller.TarefaPublicacao")
    def test_prosseguir_publicacao_sem_croqui_data_usa_caminho_raiz(
        self, tarefa_mock_class, dialog_mock_class, progress_mock
    ):
        """Quando croqui_data é None, usa o nome do caminho_raiz."""
        self.controller.croqui_data = None
        self.controller.workspace.caminho_raiz = Path("/caminho/meu_croqui_pasta")

        self.controller.auth = MagicMock(spec=["obter_sessao"])
        self.controller.auth.obter_sessao.return_value = None

        dialog_mock = dialog_mock_class.return_value
        dialog_mock.exec.return_value = 1
        dialog_mock.obter_dados.return_value = {"titulo": "T", "descricao": "D"}

        self.controller._prosseguir_publicacao()

        # Verifica se o diálogo foi chamado com o nome da pasta como título padrão
        dialog_mock_class.assert_called_once_with(
            titulo_padrao="meu_croqui_pasta",
            resumo_arquivos=unittest.mock.ANY,
            parent=self.parent_mock,
        )

    def test_obter_resumo_arquivos_sem_id_croqui(self):
        """Quando id_croqui for vazio, deve retornar lista vazia."""
        mock_dir = MagicMock(spec=Path)
        mock_dir.is_dir.return_value = True
        self.controller.workspace.obter_caminho_database.return_value = mock_dir
        self.controller.croqui_data = {}
        self.controller.workspace.caminho_raiz = None
        self.assertEqual(self.controller._obter_resumo_arquivos(), [])

    @patch("editor.controllers.publish_controller.QProgressDialog")
    @patch("editor.controllers.publish_controller.PublishDialog")
    @patch("editor.controllers.publish_controller.TarefaPublicacao")
    def test_prosseguir_publicacao_com_recuperar_token(
        self, tarefa_mock_class, dialog_mock_class, progress_mock
    ):
        """Testa _iniciar_worker quando auth possui apenas recuperar_token."""
        dialog_mock = dialog_mock_class.return_value
        dialog_mock.exec.return_value = 1
        dialog_mock.obter_dados.return_value = {"titulo": "T", "descricao": "D"}

        self.controller.auth = MagicMock(spec=["recuperar_token"])
        self.controller.auth.recuperar_token.return_value = "token_legado"

        self.controller._prosseguir_publicacao()

        args, kwargs = tarefa_mock_class.call_args
        self.assertEqual(kwargs.get("token"), "token_legado")
        self.assertIsNone(kwargs.get("sessao"))

    @patch("editor.controllers.publish_controller.DialogoSucessoPR")
    def test_on_sucesso_fecha_progresso_pr(self, dialogo_mock_class):
        """Garante que self.progresso_pr é fechado em _on_sucesso se estiver ativo."""
        mock_progresso = MagicMock()
        self.controller.progresso_pr = mock_progresso
        self.controller._on_sucesso("https://github.com/fake/pr/1", "branch_teste", "usuario_teste")
        mock_progresso.close.assert_called_once()


class _WorkspaceExperimentalComMensagens:
    """Workspace experimental real em disco temporário com controle determinístico das mensagens de compilação."""

    def __init__(
        self,
        caminho_raiz: Path,
        id_croqui: str = "br_mg_teste_pr",
        mensagens_compilacao: list[str] | None = None,
        erro_compilacao: Exception | None = None,
        pode_publicar: bool = True,
    ) -> None:
        self.caminho_raiz = caminho_raiz
        self._id_croqui = id_croqui
        self._mensagens = list(mensagens_compilacao or [])
        self._erro_compilacao = erro_compilacao
        self._pode_publicar = pode_publicar
        self.compilacoes = 0
        (self.caminho_raiz / "database").mkdir(parents=True, exist_ok=True)

    def obter_caminho_database(self) -> Path:
        return self.caminho_raiz / "database"

    def can_publish_pr(self) -> bool:
        return self._pode_publicar

    def obter_id_croqui_atual(self) -> str:
        return self._id_croqui

    def obter_commit_base_sha(self) -> str:
        yaml_meta = self.caminho_raiz / "croqui_experimental.yaml"
        if yaml_meta.is_file():
            from editor.core.serializacao_util import carregar_yaml

            dados = carregar_yaml(yaml_meta.read_text(encoding="utf-8"))
            if isinstance(dados, dict):
                return str(dados.get("commit_base_sha") or "").strip()
        return ""

    def processar_renomeacao_e_compilacao(self, novo_id: str, id_atual: str, _storage: Any):
        _ = (novo_id, id_atual)
        self.compilacoes += 1
        if self._erro_compilacao is not None:
            raise self._erro_compilacao
        return self.caminho_raiz, list(self._mensagens), False


class _JanelaParentFake(QWidget):
    """Janela Qt real mínima para verificar notificação, pausa de disco e recarga assíncrona."""

    def __init__(self, croqui_data: dict[str, Any] | None = None) -> None:
        super().__init__()
        self.croqui_data = croqui_data or {"id": "br_mg_teste_pr", "nome": "Pico Teste PR"}
        self.notificacoes: list[str] = []
        self.sincronizacoes_atualizadas = 0
        self.pausas_disco = 0
        self.retomadas_disco = 0
        self.recarregamentos_disparados = 0
        self.eventos_disco: list[str] = []

    def exibir_notificacao(self, mensagem: str) -> None:
        self.notificacoes.append(mensagem)

    def atualizar_estado_sincronizacao(self) -> None:
        self.sincronizacoes_atualizadas += 1

    def pausar_operacoes_disco(self) -> None:
        self.pausas_disco += 1
        self.eventos_disco.append("pausar")

    def retomar_operacoes_disco(self) -> None:
        self.retomadas_disco += 1
        self.eventos_disco.append("retomar")

    def _recarregar_apos_sincronizacao_externa(self) -> None:
        self.recarregamentos_disparados += 1
        self.eventos_disco.append("recarregar")


def _criar_sessao_valida():
    from editor.core.gerenciador_sessao import SessaoUsuario

    return SessaoUsuario(
        email="escalador@arestaclimb.com",
        nome_completo="Escalador Teste",
        jwt_supabase="jwt_valido_123",
        token_atualizacao="refresh_123",
        token_github="ghp_123",
    )


def test_publicacao_programatica_cria_pr_atualiza_meta_e_exibe_dialogo_nao_modal(
    qtbot, tmp_path: Path
) -> None:
    """Dado um croqui experimental modificado, quando publicado programaticamente, cria PR e abre diálogo não-modal."""
    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.historico import GerenciadorHistorico
    from editor.core.servico_submissao_fake import ServicoSubmissaoFake
    from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake

    pasta_exp = tmp_path / "exp_pr"
    pasta_repo = tmp_path / "repo_base"
    pasta_repo.mkdir()
    ws = _WorkspaceExperimentalComMensagens(pasta_exp)
    (ws.obter_caminho_database() / "croqui.yaml").write_text(
        "id: br_mg_teste_pr\nnome: Pico Teste PR\n", encoding="utf-8"
    )
    parent = _JanelaParentFake()
    qtbot.addWidget(parent)

    servico = ServicoSubmissaoFake(caminho_repo_base=pasta_repo)
    auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)
    historico = GerenciadorHistorico()

    ctrl = PublishController(
        workspace=ws,
        auth=auth,
        historico=historico,
        parent=parent,
        servico_loja=loja,
        servico_submissao=servico,
    )

    prep = ctrl.preparar_publicacao_programatica(
        titulo="Melhoria de qualidade",
        descricao="Adiciona metadados e betas",
    )
    assert prep.arquivos_modificados == ["croqui.yaml"]
    pre_ver = ctrl.sincronizar_e_verificar_pr_programatica(prep, dry_run=False)
    assert pre_ver.modo_atualizacao is False

    futuro = ctrl.disparar_publicacao_programatica(prep, pre_ver)
    qtbot.waitUntil(futuro.done, timeout=5000)
    resultado = futuro.result()

    assert resultado["status"] == "ok"
    assert resultado["modo"] == "criada"
    assert resultado["pr_number"] == 1
    assert resultado["pr_url"] == "http://127.0.0.1/pull/1"
    assert resultado["nome_branch"].startswith("edicao-br_mg_teste_pr-")
    assert parent.sincronizacoes_atualizadas == 1
    assert ctrl._dialogo_sucesso_ativo is not None
    assert ctrl._dialogo_sucesso_ativo.isModal() is False
    assert ctrl._dialogo_sucesso_ativo.isVisible() is True
    ctrl._dialogo_sucesso_ativo.close()

    meta_salva = ctrl._ler_meta_experimental()
    assert meta_salva["pull_request_url"] == "http://127.0.0.1/pull/1"
    assert meta_salva["pull_request_branch"] == resultado["nome_branch"]


def test_publicacao_programatica_atualiza_pr_aberta_sem_alteracoes_e_limpa_pr_fechada(
    qtbot, tmp_path: Path
) -> None:
    """Valida dry_run, atualização de PR aberta, aviso sem alterações, conflito remoto e limpeza de PR fechada."""
    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.historico import GerenciadorHistorico
    from editor.core.servico_submissao import StatusSincronizacao
    from editor.core.servico_submissao_fake import ServicoSubmissaoFake
    from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake

    pasta_exp = tmp_path / "exp_upd"
    pasta_repo = tmp_path / "repo_upd"
    pasta_repo.mkdir()
    ws = _WorkspaceExperimentalComMensagens(pasta_exp)
    arq_yaml = ws.obter_caminho_database() / "croqui.yaml"
    arq_yaml.write_text("id: br_mg_teste_pr\nnome: V1\n", encoding="utf-8")
    parent = _JanelaParentFake()
    qtbot.addWidget(parent)

    servico = ServicoSubmissaoFake(caminho_repo_base=pasta_repo)
    auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)
    estado_pr_aberta = {"aberta": True}

    ctrl = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
        servico_submissao=servico,
        verificador_pr_aberta=lambda _url: estado_pr_aberta["aberta"],
    )
    ctrl._salvar_meta_experimental(
        {
            "pull_request_branch": "edicao-br_mg_teste_pr-0001",
            "pull_request_url": "http://127.0.0.1/pull/1",
        }
    )

    # 1. dry_run em PR aberta
    prep = ctrl.preparar_publicacao_programatica()
    pre_dry = ctrl.sincronizar_e_verificar_pr_programatica(prep, dry_run=True)
    assert pre_dry.modo_atualizacao is True
    assert pre_dry.pr_branch == "edicao-br_mg_teste_pr-0001"
    assert servico.submissoes_registradas == []

    # 2. Conflito remoto na sincronização retorna estruturado sem diálogo bloqueante
    servico.configurar_proxima_sincronizacao(
        StatusSincronizacao.CONFLITO,
        arquivos_conflito=["database/br_mg_teste_pr/croqui.yaml"],
    )
    pre_conf = ctrl.sincronizar_e_verificar_pr_programatica(prep, dry_run=False)
    assert pre_conf.conflito is True
    assert pre_conf.arquivos_conflito == ["database/br_mg_teste_pr/croqui.yaml"]

    # 3. Sincronização limpa atualiza a PR existente
    servico.configurar_proxima_sincronizacao(StatusSincronizacao.ATUALIZADO)
    pre_ok = ctrl.sincronizar_e_verificar_pr_programatica(prep, dry_run=False)
    futuro_upd = ctrl.disparar_publicacao_programatica(prep, pre_ok)
    qtbot.waitUntil(futuro_upd.done, timeout=5000)
    res_upd = futuro_upd.result()
    assert res_upd["status"] == "ok"
    assert res_upd["modo"] == "atualizada"
    assert ctrl._dialogo_sucesso_ativo is not None
    ctrl._dialogo_sucesso_ativo.close()

    # 4. Segunda execução sem mudanças retorna sem_alteracoes
    prep_sem = ctrl.preparar_publicacao_programatica()
    pre_sem = ctrl.sincronizar_e_verificar_pr_programatica(prep_sem, dry_run=False)
    futuro_sem = ctrl.disparar_publicacao_programatica(prep_sem, pre_sem)
    qtbot.waitUntil(futuro_sem.done, timeout=5000)
    res_sem = futuro_sem.result()
    assert res_sem["status"] == "sem_alteracoes"
    if ctrl._dialogo_sucesso_ativo is not None:
        ctrl._dialogo_sucesso_ativo.close()

    # 5. PR fechada no GitHub limpa metadados antigos e volta para nova PR
    estado_pr_aberta["aberta"] = False
    pre_fechada = ctrl.sincronizar_e_verificar_pr_programatica(prep_sem, dry_run=False)
    assert pre_fechada.modo_atualizacao is False
    assert ctrl._ler_meta_experimental().get("pull_request_branch") is None


def test_publicacao_programatica_guardas_escape_gate_e_erros(qtbot, tmp_path: Path) -> None:
    """Valida modo local bloqueado, atualização Store, sem sessão, histórico sujo, escape gate de compilação e erro no worker."""
    import pytest
    from PySide6.QtGui import QUndoCommand

    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.historico import GerenciadorHistorico
    from editor.core.servico_submissao_fake import ServicoSubmissaoFake
    from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake
    from editor.plataforma.contrato import ResultadoAtualizacao, StatusAtualizacao

    pasta_exp = tmp_path / "exp_guardas"
    pasta_repo = tmp_path / "repo_guardas"
    pasta_repo.mkdir()
    parent = _JanelaParentFake()
    qtbot.addWidget(parent)
    servico = ServicoSubmissaoFake(caminho_repo_base=pasta_repo)
    auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)

    # 1. Workspace sem suporte (Local/Headless)
    ws_local = _WorkspaceExperimentalComMensagens(pasta_exp, pode_publicar=False)
    ctrl_local = PublishController(
        workspace=ws_local,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
        servico_submissao=servico,
    )
    with pytest.raises(ValueError, match="ExperimentalWorkspace"):
        ctrl_local.preparar_publicacao_programatica()

    # 2. Atualização pendente na Store
    ws_ok = _WorkspaceExperimentalComMensagens(pasta_exp, pode_publicar=True)
    loja.configurar_resultado_atualizacao(
        ResultadoAtualizacao(
            status=StatusAtualizacao.ATUALIZACAO_DISPONIVEL, versao_disponivel="9.9.9"
        )
    )
    ctrl = PublishController(
        workspace=ws_ok,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
        servico_submissao=servico,
    )
    with pytest.raises(RuntimeError, match="9.9.9"):
        ctrl.preparar_publicacao_programatica()
    loja.configurar_resultado_atualizacao(
        ResultadoAtualizacao(status=StatusAtualizacao.NAO_APLICAVEL)
    )

    # 3. Sem sessão autenticada
    auth.limpar_sessao()
    with pytest.raises(RuntimeError, match="Autenticação necessária"):
        ctrl.preparar_publicacao_programatica()
    auth.salvar_sessao(_criar_sessao_valida())

    # 4. Histórico sujo com salvar_antes=False vs salvar_antes=True
    ctrl.historico.obter_pilha().push(QUndoCommand("Edição pendente"))
    with pytest.raises(ValueError, match="alterações não salvas"):
        ctrl.preparar_publicacao_programatica(salvar_antes=False)

    salvou = {"chamado": False}

    def _cb_salvar() -> dict[str, Any]:
        salvou["chamado"] = True
        ctrl.historico.obter_pilha().setClean()
        return {"mensagens": ["ERRO: campo obrigatório ausente"]}

    # 5. Escape gate de erros de compilação (via callback e via exceção de compilação)
    with pytest.raises(ValueError, match="permitir_com_erros_compilacao=True"):
        ctrl.preparar_publicacao_programatica(
            salvar_antes=True,
            permitir_com_erros_compilacao=False,
            callback_salvar=_cb_salvar,
        )
    assert salvou["chamado"] is True

    ws_exc = _WorkspaceExperimentalComMensagens(
        pasta_exp,
        erro_compilacao=RuntimeError("YAML inválido"),
    )
    ctrl_exc = PublishController(
        workspace=ws_exc,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=None,
        servico_loja=loja,
        servico_submissao=servico,
    )
    with pytest.raises(ValueError, match="YAML inválido"):
        ctrl_exc.preparar_publicacao_programatica()

    ctrl.historico.obter_pilha().push(QUndoCommand("Edição pendente 2"))
    prep_permitido = ctrl.preparar_publicacao_programatica(
        salvar_antes=True,
        permitir_com_erros_compilacao=True,
        callback_salvar=_cb_salvar,
    )
    assert prep_permitido.erros_compilacao == ["ERRO: campo obrigatório ausente"]

    # 6. Falha na sincronização remota propaga erro fail-fast
    from editor.core.servico_submissao import ErroSubmissao

    ctrl._salvar_meta_experimental(
        {
            "pull_request_branch": "edicao-br_mg_teste_pr-0001",
            "pull_request_url": "http://127.0.0.1/pull/1",
        }
    )
    ctrl._verificador_pr_aberta = lambda _u: True
    prep_com_pr = ctrl.preparar_publicacao_programatica(permitir_com_erros_compilacao=True)
    servico.configurar_falha_proxima_chamada("Erro de rede na sincronização")
    with pytest.raises(ErroSubmissao, match="Erro de rede na sincronização"):
        ctrl.sincronizar_e_verificar_pr_programatica(prep_com_pr, dry_run=False)

    # 7. Falha durante execução do worker rejeita Future e notifica parent
    (ws_ok.obter_caminho_database() / "croqui.yaml").write_text(
        "id: br_mg_teste_pr\n", encoding="utf-8"
    )
    servico.configurar_falha_proxima_chamada("Falha simulada no Git Proxy")
    pre_ver = ctrl.sincronizar_e_verificar_pr_programatica(prep_permitido, dry_run=False)
    futuro_err = ctrl.disparar_publicacao_programatica(prep_permitido, pre_ver)
    qtbot.waitUntil(futuro_err.done, timeout=5000)
    with pytest.raises(RuntimeError, match="Falha simulada no Git Proxy"):
        futuro_err.result()
    assert any("Falha simulada no Git Proxy" in msg for msg in parent.notificacoes)


def test_extrair_numero_pr_casos_validos_e_invalidos() -> None:
    """Valida extração do número de PR a partir de URLs válidas, vazias ou sem segmento /pull/."""
    from editor.controllers.publish_controller import extrair_numero_pr

    assert extrair_numero_pr("https://github.com/aresta-climb/aresta_db/pull/123") == 123
    assert extrair_numero_pr("http://127.0.0.1/pull/7/") == 7
    assert extrair_numero_pr("") is None
    assert extrair_numero_pr(None) is None
    assert extrair_numero_pr("https://github.com/aresta-climb/aresta_db/issues/9") is None


def test_publish_controller_geracao_pr_com_ia_em_workspace_real_sem_mocks(
    qtbot: Any, tmp_path: Path
) -> None:
    """
    Valida sem MagicMock/patch a geração sob demanda de título e descrição no PublishController
    e PublishDialog usando ServidorAcpFake e ExperimentalWorkspace real em tmp_path.
    """
    from editor.core.gerenciador_sessao import SessaoUsuario
    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.historico import GerenciadorHistorico
    from editor.core.storage import GerenciadorCaminhos
    from editor.ia.catalogo_acp import ComandoAgenteResolvido, GestorCatalogoAcp
    from editor.ia.gerenciador_agente_ia import GerenciadorAgenteIa
    from editor.ia.preferencias_ia import RepositorioPreferenciasIa
    from editor.ia.registro_acp_fake import AmbienteSistemaAcpFake, RegistroAcpFake
    from editor.ia.servidor_acp_fake import AcaoPromptFake, ServidorAcpFake

    storage = GerenciadorCaminhos(diretorio_base=tmp_path / "appdata")
    storage.inicializar_diretorios()
    base_croqui = storage.obter_caminho_base_repo() / "database" / "br_mg_cipo"
    base_croqui.mkdir(parents=True)
    (base_croqui / "croqui.yaml").write_text("id: br_mg_cipo\nnome: Antigo\n", encoding="utf-8")

    pasta_exp = storage.obter_caminho_croquis_experimentais() / "001_br_mg_cipo"
    ws = _WorkspaceExperimentalComMensagens(pasta_exp, id_croqui="br_mg_cipo")
    (pasta_exp / "database" / "imagens").mkdir(parents=True, exist_ok=True)
    (pasta_exp / "database" / "croqui.yaml").write_text(
        "id: br_mg_cipo\nnome: Serra do Cipó Atualizada\n", encoding="utf-8"
    )
    (pasta_exp / "database" / "imagens" / "capa.webp").write_bytes(b"\x00\xffBIN")
    (pasta_exp / "database" / "base_navegacao.yaml").write_text("cache: pesado\n", encoding="utf-8")

    fake_acp = ServidorAcpFake(
        acoes_prompt=[
            AcaoPromptFake(
                chunks_texto=[
                    '{"titulo": "Croqui: Serra do Cipó — atualização de nome", '
                    '"descricao": "Atualiza o nome do croqui e inclui nova capa."}'
                ]
            )
        ]
    )
    dir_ia = tmp_path / "ia_ctrl"
    gerenciador = GerenciadorAgenteIa(
        catalogo=GestorCatalogoAcp(
            diretorio_base=dir_ia,
            cliente_http=RegistroAcpFake(),
            ambiente=AmbienteSistemaAcpFake(sistema="win32", arquitetura="amd64"),
        ),
        repositorio_preferencias=RepositorioPreferenciasIa(diretorio_base=dir_ia),
        fabrica_conexao=fake_acp.fabrica_conexao,
    )
    gerenciador.conectar_agente(
        ComandoAgenteResolvido(
            agente_id="antigravity-acp",
            nome_exibicao="Google Antigravity",
            comando="agy",
            args=["acp"],
        )
    )
    qtbot.waitUntil(lambda: gerenciador.esta_conectado, timeout=3000)

    auth = GerenciadorSessaoFake(
        sessao_inicial=SessaoUsuario(
            email="pr@arestaclimb.com",
            nome_completo="Escalador PR",
            jwt_supabase="jwt_pr",
            token_atualizacao="ref_pr",
        )
    )
    from PySide6.QtGui import QUndoCommand

    historico_real = GerenciadorHistorico()
    historico_real.executar(QUndoCommand("Renomear croqui para Serra do Cipó Atualizada"))
    # Sem habilitar_acp (padrão False), criar_fabrica_gerador_ia_pr retorna None mesmo com gerenciador injetado
    ctrl_padrao = PublishController(
        workspace=ws,
        auth=auth,
        historico=historico_real,
        storage=storage,
        gerenciador_agente_ia=gerenciador,
    )
    ctrl_padrao.croqui_data = {"id": "br_mg_cipo", "nome": "Serra do Cipó Atualizada"}
    assert (
        ctrl_padrao.criar_fabrica_gerador_ia_pr(
            resumo_arquivos=["croqui.yaml"],
            titulo_padrao="Serra do Cipó Atualizada",
        )
        is None
    )

    ctrl = PublishController(
        workspace=ws,
        auth=auth,
        historico=historico_real,
        storage=storage,
        gerenciador_agente_ia=gerenciador,
        habilitar_acp=True,
    )
    ctrl.croqui_data = {"id": "br_mg_cipo", "nome": "Serra do Cipó Atualizada"}

    try:
        arquivos = ["croqui.yaml", "imagens/capa.webp", "base_navegacao.yaml"]
        fabrica = ctrl.criar_fabrica_gerador_ia_pr(
            resumo_arquivos=arquivos,
            titulo_padrao="Serra do Cipó Atualizada",
        )
        assert fabrica is not None

        dialogo = PublishDialog(
            titulo_padrao="Serra do Cipó Atualizada",
            resumo_arquivos=arquivos,
            fabrica_gerador_ia=fabrica,
            habilitar_ia=True,
        )
        qtbot.addWidget(dialogo)
        assert fake_acp.prompts_recebidos == []

        dialogo.btn_gerar_ia.click()
        qtbot.waitUntil(lambda: dialogo.btn_gerar_ia.isEnabled(), timeout=3000)
        assert dialogo.edit_titulo.text() == "Croqui: Serra do Cipó — atualização de nome"
        assert "nova capa" in dialogo.edit_descricao.toPlainText()
        # Confirma diff textual, lista de arquivos não textuais, histórico recente e ZERO servidores MCP
        sid_pr, blocos_pr = fake_acp.prompts_recebidos[0]
        assert fake_acp.sessoes_criadas[sid_pr]["mcp_servers"] == []
        prompt_enviado = str(blocos_pr[0].text)
        assert "Serra do Cipó Atualizada" in prompt_enviado
        assert "imagens/capa.webp" in prompt_enviado
        assert "Renomear croqui para Serra do Cipó Atualizada" in prompt_enviado
        assert "cache: pesado" not in prompt_enviado
        dialogo.accept()

        # Também resolve GerenciadorAgenteIa via janela pai para croqui novo (sem base_repo)
        # e integra com PublishDialog real aberto por iniciar_publicacao()
        from PySide6.QtCore import QTimer

        from editor.core.flags_experimentais import FlagsExperimentais

        parent_com_ia = _JanelaParentFake(
            croqui_data={"id": "br_mg_cipo", "nome": "Serra do Cipó Atualizada"}
        )
        setattr(parent_com_ia, "gerenciador_agente_ia", gerenciador)
        setattr(parent_com_ia, "flags_experimentais", FlagsExperimentais(acp=True))
        qtbot.addWidget(parent_com_ia)
        ctrl_via_parent = PublishController(
            workspace=ws,
            auth=auth,
            historico=GerenciadorHistorico(),
            storage=None,
            parent=parent_com_ia,
        )
        assert (
            ctrl_via_parent.criar_fabrica_gerador_ia_pr(
                resumo_arquivos=arquivos,
                titulo_padrao="Serra do Cipó Atualizada",
            )
            is not None
        )
        visibilidade_botao_ia: list[bool] = []

        def _fechar_dialogo_modal() -> None:
            ativo = QApplication.activeModalWidget()
            if isinstance(ativo, PublishDialog):
                visibilidade_botao_ia.append(ativo.btn_gerar_ia.isVisible())
                ativo.reject()

        timer_ia = QTimer()
        timer_ia.timeout.connect(_fechar_dialogo_modal)
        timer_ia.start(15)
        try:
            ctrl_via_parent.iniciar_publicacao()
            qtbot.waitUntil(lambda: len(visibilidade_botao_ia) == 1, timeout=5000)
        finally:
            timer_ia.stop()
        assert visibilidade_botao_ia == [True]
    finally:
        gerenciador.encerrar()


def test_publicacao_gui_assincrona_schema_incompativel_erro_conflito_e_auto_merge(
    qtbot: Any, tmp_path: Path
) -> None:
    """Valida sem mocks internos: QThread pré-verificação, aborto em SCHEMA_INCOMPATIVEL/erro, conflito em QThread, pausa/retomada e recarga pós auto-merge."""
    from PySide6.QtCore import QTimer

    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.historico import GerenciadorHistorico
    from editor.core.servico_submissao import StatusSincronizacao
    from editor.core.servico_submissao_fake import ServicoSubmissaoFake
    from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake
    from editor.views.dialogos.dialogo_conflito_sincronizacao import DialogoConflitoSincronizacao

    pasta_exp = tmp_path / "exp_gui_b1"
    pasta_repo = tmp_path / "repo_gui_b1"
    pasta_repo.mkdir()
    ws = _WorkspaceExperimentalComMensagens(pasta_exp)
    (ws.obter_caminho_database() / "croqui.yaml").write_text(
        "id: br_mg_teste_pr\nnome: Pico B1\n", encoding="utf-8"
    )
    parent = _JanelaParentFake()
    qtbot.addWidget(parent)
    servico = ServicoSubmissaoFake(caminho_repo_base=pasta_repo)
    auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)

    ctrl = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
        servico_submissao=servico,
        verificador_pr_aberta=lambda _u: True,
    )
    ctrl._salvar_meta_experimental(
        {
            "pull_request_branch": "edicao-br_mg_teste_pr-0001",
            "pull_request_url": "http://127.0.0.1/pull/1",
            "commit_base_sha": "a" * 40,
        }
    )

    modais_fechados: list[str] = []

    def _fechar_modais() -> None:
        ativo = QApplication.activeModalWidget()
        if isinstance(ativo, QMessageBox):
            # No macOS, QMessageBox ignora windowTitle() (HIG); capturar text() é multiplataforma.
            modais_fechados.append(ativo.text())
            ativo.accept()
        elif isinstance(ativo, DialogoSucessoPR):
            modais_fechados.append(ativo.windowTitle())
            ativo.accept()

    timer = QTimer(parent)
    timer.timeout.connect(_fechar_modais)
    timer.start(15)
    try:
        # 1. SCHEMA_INCOMPATIVEL aborta publicação e retoma disco
        servico.configurar_proxima_sincronizacao(
            StatusSincronizacao.SCHEMA_INCOMPATIVEL,
            mensagem="PR migrada para versão 99.",
        )
        ctrl.iniciar_publicacao()
        qtbot.waitUntil(
            lambda: (
                ctrl._worker_pre_verificacao is None
                and parent.retomadas_disco == parent.pausas_disco
                and any("PR migrada para versão 99." in m for m in modais_fechados)
            ),
            timeout=5000,
        )
        assert servico.submissoes_registradas == []
        assert parent.pausas_disco == parent.retomadas_disco

        # 2. Falha na sincronização aborta publicação e retoma disco
        servico.configurar_falha_proxima_chamada("Falha na rede durante pre-verificacao")
        ctrl.iniciar_publicacao()
        qtbot.waitUntil(
            lambda: (
                ctrl._worker_pre_verificacao is None
                and any("Falha na rede durante pre-verificacao" in m for m in modais_fechados)
                and parent.retomadas_disco == parent.pausas_disco
            ),
            timeout=5000,
        )
        assert servico.submissoes_registradas == []

        # 3. Conflito -> aceita MANTER_LOCAL -> resolve em QThread -> publica com auto-merge -> recarrega!
        servico.configurar_proxima_sincronizacao(
            StatusSincronizacao.CONFLITO,
            arquivos_conflito=["database/br_mg_teste_pr/croqui.yaml"],
        )
        servico.configurar_proximo_auto_merge(
            houve_auto_merge=True, commit_base_sha_atualizado="b" * 40
        )

        def _aceitar_conflito() -> None:
            ativo = QApplication.activeModalWidget()
            if isinstance(ativo, DialogoConflitoSincronizacao):
                ativo.botao_manter_local.click()

        timer_conf = QTimer(parent)
        timer_conf.timeout.connect(_aceitar_conflito)
        timer_conf.start(15)
        try:
            ctrl.iniciar_publicacao()
            qtbot.waitUntil(
                lambda: (
                    ctrl._worker_pr is None
                    and len(servico.submissoes_registradas) == 1
                    and "Sucesso" in modais_fechados
                    and parent.retomadas_disco == parent.pausas_disco
                ),
                timeout=5000,
            )
        finally:
            timer_conf.stop()

        assert servico.conflitos_resolvidos == [
            ("br_mg_teste_pr", "edicao-br_mg_teste_pr-0001", True)
        ]
        assert parent.recarregamentos_disparados >= 1
        assert parent.pausas_disco == parent.retomadas_disco
    finally:
        timer.stop()


def test_publicacao_mcp_pausa_retoma_disco_em_todos_sinais_e_aborta_schema_incompativel(
    qtbot: Any, tmp_path: Path
) -> None:
    """Valida caminho MCP: pausa/retomada em sucesso, sem_alteracoes e erro, recarga pós auto-merge e aborto em SCHEMA_INCOMPATIVEL."""
    import pytest

    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.historico import GerenciadorHistorico
    from editor.core.servico_submissao import StatusSincronizacao
    from editor.core.servico_submissao_fake import ServicoSubmissaoFake
    from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake

    pasta_exp = tmp_path / "exp_mcp_b1"
    pasta_repo = tmp_path / "repo_mcp_b1"
    pasta_repo.mkdir()
    ws = _WorkspaceExperimentalComMensagens(pasta_exp)
    (ws.obter_caminho_database() / "croqui.yaml").write_text(
        "id: br_mg_teste_pr\nnome: MCP B1\n", encoding="utf-8"
    )
    parent = _JanelaParentFake()
    qtbot.addWidget(parent)
    servico = ServicoSubmissaoFake(caminho_repo_base=pasta_repo)
    auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())
    loja = AdaptadorPlataformaFake(diretorio_dados=tmp_path)

    ctrl = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
        servico_submissao=servico,
        verificador_pr_aberta=lambda _u: True,
    )
    ctrl._salvar_meta_experimental(
        {
            "pull_request_branch": "edicao-br_mg_teste_pr-0001",
            "pull_request_url": "http://127.0.0.1/pull/1",
        }
    )

    prep = ctrl.preparar_publicacao_programatica()
    # 1. SCHEMA_INCOMPATIVEL aborta imediatamente
    servico.configurar_proxima_sincronizacao(
        StatusSincronizacao.SCHEMA_INCOMPATIVEL,
        mensagem="Migração 99 incompatível",
    )
    with pytest.raises(RuntimeError, match="Migração 99"):
        ctrl.sincronizar_e_verificar_pr_programatica(prep, dry_run=False)

    # 2. Sucesso com auto-merge -> pausa/retoma disco, persiste commit_base_sha e dispara recarga ANTES da retomada
    servico.configurar_proxima_sincronizacao(StatusSincronizacao.ATUALIZADO)
    servico.configurar_proximo_auto_merge(
        houve_auto_merge=True, commit_base_sha_atualizado="c" * 40
    )
    parent.eventos_disco.clear()
    pre_ok = ctrl.sincronizar_e_verificar_pr_programatica(prep, dry_run=False)
    assert parent.eventos_disco == ["pausar", "retomar"]
    parent.eventos_disco.clear()
    fut_ok = ctrl.disparar_publicacao_programatica(prep, pre_ok)
    qtbot.waitUntil(fut_ok.done, timeout=5000)
    res_ok = fut_ok.result()
    assert res_ok["houve_auto_merge"] is True
    assert ctrl._ler_meta_experimental().get("commit_base_sha") == "c" * 40
    assert parent.eventos_disco == ["pausar", "recarregar", "retomar"]
    assert parent.recarregamentos_disparados == 1
    if ctrl._dialogo_sucesso_ativo is not None:
        ctrl._dialogo_sucesso_ativo.close()

    # 3. Sem alterações (aviso) com houve_mesclagem_sync -> dispara recarga ANTES de retomar disco
    servico.configurar_proxima_sincronizacao(StatusSincronizacao.MESCLADO)
    pre_mesclado = ctrl.sincronizar_e_verificar_pr_programatica(prep, dry_run=False)
    assert pre_mesclado.houve_mesclagem_sync is True
    parent.eventos_disco.clear()
    fut_aviso = ctrl.disparar_publicacao_programatica(prep, pre_mesclado)
    qtbot.waitUntil(fut_aviso.done, timeout=5000)
    assert fut_aviso.result()["status"] == "sem_alteracoes"
    assert parent.eventos_disco == ["pausar", "recarregar", "retomar"]
    assert parent.recarregamentos_disparados == 2
    if ctrl._dialogo_sucesso_ativo is not None:
        ctrl._dialogo_sucesso_ativo.close()

    # 4. Erro no worker após pré-sync com mesclagem -> dispara recarga ANTES de retomar disco (MCP e GUI)
    servico.configurar_falha_proxima_chamada("Erro simulado MCP")
    parent.eventos_disco.clear()
    fut_err = ctrl.disparar_publicacao_programatica(prep, pre_mesclado)
    qtbot.waitUntil(fut_err.done, timeout=5000)
    with pytest.raises(RuntimeError, match="Erro simulado MCP"):
        fut_err.result()
    assert parent.eventos_disco == ["pausar", "recarregar", "retomar"]
    assert parent.recarregamentos_disparados == 3

    # 5. Falha ao iniciar worker (com e sem executar_com_disco_pausado) retoma operações de disco sem vazamento
    class _WorkerFalhaStart:
        def start(self) -> None:
            raise RuntimeError("Falha ao iniciar thread")

    pausas_antes = parent.pausas_disco
    retomadas_antes = parent.retomadas_disco
    with pytest.raises(RuntimeError, match="Falha ao iniciar thread"):
        ctrl._iniciar_tarefa_com_disco_pausado(_WorkerFalhaStart())
    assert parent.pausas_disco == pausas_antes + 1
    assert parent.retomadas_disco == retomadas_antes + 1

    class _ParentComEncadeamento(_JanelaParentFake):
        def executar_com_disco_pausado(self, acao: Any) -> None:
            self.pausar_operacoes_disco()
            try:
                acao()
            except Exception:
                self.retomar_operacoes_disco()
                raise

    parent_enc = _ParentComEncadeamento()
    qtbot.addWidget(parent_enc)
    ctrl_enc = PublishController(
        workspace=_WorkspaceExperimentalComMensagens(pasta_exp),
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent_enc,
        servico_loja=loja,
        servico_submissao=servico,
    )
    iniciado = {"ok": False}

    class _WorkerSimples:
        def start(self) -> None:
            iniciado["ok"] = True

    ctrl_enc._iniciar_tarefa_com_disco_pausado(_WorkerSimples())
    assert iniciado["ok"] is True
    assert parent_enc.pausas_disco == 1
    ctrl_enc._retomar_disco_parent()
    assert parent_enc.retomadas_disco == 1

    with pytest.raises(RuntimeError, match="Falha ao iniciar thread"):
        ctrl_enc._iniciar_tarefa_com_disco_pausado(_WorkerFalhaStart())
    assert parent_enc.pausas_disco == 2
    assert parent_enc.retomadas_disco == 2

    # 5a. P2-R2-1: transição de estágio quando worker anterior ainda reporta isRunning()==True NÃO aborta!
    from editor.core.worker import ResultadoPreVerificacaoBackground

    class _WorkerAindaFinalizando:
        def isRunning(self) -> bool:
            return True

    w_pre_rodando = _WorkerAindaFinalizando()
    ctrl._worker_pre_verificacao = w_pre_rodando  # type: ignore[assignment]
    ctrl._pausar_disco_parent()
    (pasta_exp / "database" / "croqui.yaml").write_text(
        "id: br_mg_teste_pr\nnome: Transicao Sem Aborto\n", encoding="utf-8"
    )
    modais_transicao: list[str] = []

    def _fechar_sucesso_transicao() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, DialogoSucessoPR):
            modais_transicao.append("sucesso")
            w.accept()

    timer_tr = QTimer(parent)
    timer_tr.timeout.connect(_fechar_sucesso_transicao)
    timer_tr.start(15)
    try:
        ctrl._on_pre_verificacao_concluida(
            ResultadoPreVerificacaoBackground(
                pr_aberto=True,
                pr_branch="edicao-br_mg_teste_pr-0001",
                pr_url="http://127.0.0.1/pull/1",
                resultado_sync=None,
            )
        )
        assert w_pre_rodando in ctrl._workers_finalizando
        assert ctrl._worker_pr is not None
        qtbot.waitUntil(
            lambda: ctrl._worker_pr is None and "sucesso" in modais_transicao,
            timeout=5000,
        )
    finally:
        timer_tr.stop()
        ctrl._workers_finalizando.discard(w_pre_rodando)
    assert parent.pausas_disco == parent.retomadas_disco

    # 5a2. P2-R2-2: worker enfileirado durante _salvando=True (isRunning()==False) já bloqueia reentrância
    class _ParentSalvando(_JanelaParentFake):
        def __init__(self) -> None:
            super().__init__()
            self.acoes_enfileiradas: list[Any] = []

        def executar_com_disco_pausado(self, acao: Any) -> None:
            self.pausar_operacoes_disco()
            self.acoes_enfileiradas.append(acao)

    parent_salv = _ParentSalvando()
    qtbot.addWidget(parent_salv)
    ctrl_salv = PublishController(
        workspace=_WorkspaceExperimentalComMensagens(pasta_exp),
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent_salv,
        servico_loja=loja,
        servico_submissao=servico,
    )
    fut_fila = ctrl_salv.disparar_publicacao_programatica(prep, pre_ok)
    assert len(parent_salv.acoes_enfileiradas) == 1
    assert ctrl_salv._tem_worker_ativo() is True
    # Segundo disparo enquanto salvamento ainda não terminou DEVE falhar (não inicia worker concorrente)
    with pytest.raises(RuntimeError, match="em andamento"):
        ctrl_salv.disparar_publicacao_programatica(prep, pre_ok)
    assert len(parent_salv.acoes_enfileiradas) == 1
    # Ao drenar após salvamento, o worker único executa e conclui normalmente
    parent_salv.acoes_enfileiradas.pop(0)()
    qtbot.waitUntil(fut_fila.done, timeout=5000)
    if ctrl_salv._dialogo_sucesso_ativo is not None:
        ctrl_salv._dialogo_sucesso_ativo.close()
    assert parent_salv.pausas_disco == parent_salv.retomadas_disco

    # Falha ao iniciar com slot preenchido limpa o slot em _limpar_slot_worker_falho
    w_falha_slot = _WorkerFalhaStart()
    ctrl_enc._worker_pr = w_falha_slot  # type: ignore[assignment]
    with pytest.raises(RuntimeError, match="Falha ao iniciar thread"):
        ctrl_enc._iniciar_tarefa_com_disco_pausado(w_falha_slot)
    assert ctrl_enc._worker_pr is None

    # 5b. Guarda de reentrância bloqueia novo worker enquanto outro está ativo (GUI e MCP)
    class _WorkerAtivo:
        def isRunning(self) -> bool:
            return True

    ctrl._worker_pr = _WorkerAtivo()  # type: ignore[assignment]
    assert ctrl._tem_worker_ativo() is True
    ctrl.iniciar_publicacao()
    ctrl._iniciar_pre_verificacao_pr("edicao-x", "http://127.0.0.1/pull/1")
    ctrl._iniciar_resolucao_conflito_pre_publicacao(
        id_croqui="br_mg_teste_pr", pr_branch="edicao-x", manter_local=True
    )
    ctrl._iniciar_worker(dados_pr=None, modo_atualizacao=True)
    with pytest.raises(RuntimeError, match="em andamento"):
        ctrl.disparar_publicacao_programatica(prep, pre_ok)
    ctrl._worker_pr = None

    # 5c. GUI _on_erro com _recarregar_apos_publicacao=True recarrega antes de retomar disco
    ctrl._pausar_disco_parent()
    ctrl._recarregar_apos_publicacao = True
    parent.eventos_disco.clear()

    def _fechar_modal_erro() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, QMessageBox):
            w.accept()

    QTimer.singleShot(20, _fechar_modal_erro)
    ctrl._on_erro("Erro após merge prévio")
    assert parent.eventos_disco == ["recarregar", "retomar"]

    # 5d. Exceção inesperada dentro dos callbacks MCP (_ao_sucesso / _ao_aviso) rejeita o Future sem travar 120s
    class _ParentQuebraNotif(_JanelaParentFake):
        def atualizar_estado_sincronizacao(self) -> None:
            raise RuntimeError("Falha inesperada na UI pos-sucesso")

        def _recarregar_apos_sincronizacao_externa(self) -> None:
            raise RuntimeError("Falha inesperada na UI pos-aviso")

    parent_quebra = _ParentQuebraNotif()
    qtbot.addWidget(parent_quebra)
    ctrl_quebra = PublishController(
        workspace=_WorkspaceExperimentalComMensagens(pasta_exp),
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent_quebra,
        servico_loja=loja,
        servico_submissao=servico,
    )
    (pasta_exp / "database" / "croqui.yaml").write_text(
        "id: br_mg_teste_pr\nnome: Novo Conteudo Para Quebra Sucesso\n", encoding="utf-8"
    )
    fut_q_ok = ctrl_quebra.disparar_publicacao_programatica(prep, pre_ok)
    qtbot.waitUntil(fut_q_ok.done, timeout=5000)
    with pytest.raises(RuntimeError, match="pos-sucesso"):
        fut_q_ok.result()
    assert parent_quebra.pausas_disco == parent_quebra.retomadas_disco

    # Sem novas modificações no disco após o envio acima -> aciona _ao_aviso e captura exceção no Future
    fut_q_av = ctrl_quebra.disparar_publicacao_programatica(prep, pre_mesclado)
    qtbot.waitUntil(fut_q_av.done, timeout=5000)
    with pytest.raises(RuntimeError, match="pos-aviso"):
        fut_q_av.result()
    assert parent_quebra.pausas_disco == parent_quebra.retomadas_disco

    # 6. _verificar_pr_aberta_no_github (200 open/closed e URL sem /pull/)
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    from editor.controllers.publish_controller import _verificar_pr_aberta_no_github

    assert (
        _verificar_pr_aberta_no_github("https://github.com/aresta-climb/aresta_db/issues/1") is True
    )

    class _HandlerPrStatus(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            estado = "open" if self.path.endswith("/pulls/42") else "closed"
            corpo = json.dumps({"state": estado}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def log_message(self, format: str, *args: object) -> None:
            _ = (format, args)

    servidor_gh = ThreadingHTTPServer(("127.0.0.1", 0), _HandlerPrStatus)
    porta_gh = servidor_gh.server_address[1]
    thread_gh = threading.Thread(target=servidor_gh.serve_forever, daemon=True)
    thread_gh.start()
    try:
        assert (
            _verificar_pr_aberta_no_github(
                "https://github.com/aresta-climb/aresta_db/pull/42",
                url_api_github=f"http://127.0.0.1:{porta_gh}",
            )
            is True
        )
        assert (
            _verificar_pr_aberta_no_github(
                "https://github.com/aresta-climb/aresta_db/pull/43",
                url_api_github=f"http://127.0.0.1:{porta_gh}",
            )
            is False
        )
    finally:
        servidor_gh.shutdown()
        servidor_gh.server_close()
        thread_gh.join(timeout=2.0)

    # 7. _on_aviso dispara recarga quando _recarregar_apos_publicacao=True
    ctrl._recarregar_apos_publicacao = True
    ctrl._salvar_meta_experimental({})

    def _fechar_info() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, QMessageBox):
            w.accept()

    QTimer.singleShot(20, _fechar_info)
    ctrl._on_aviso("Sem alterações após merge")
    assert parent.recarregamentos_disparados == 5

    # 8. _obter_servico_submissao_efetivo instancia via storage e criar_fabrica_gerador_ia_pr sem gerenciador retorna None
    from editor.core.storage import GerenciadorCaminhos

    ctrl_sem_serv = PublishController(
        workspace=_WorkspaceExperimentalComMensagens(pasta_exp),
        auth=auth,
        historico=GerenciadorHistorico(),
        storage=GerenciadorCaminhos(diretorio_base=tmp_path / "app_serv"),
        parent=parent,
        habilitar_acp=True,
    )
    assert ctrl_sem_serv._obter_servico_submissao_efetivo() is not None
    ctrl_sem_serv.storage = None
    assert ctrl_sem_serv._obter_servico_submissao_efetivo() is None
    assert (
        ctrl_sem_serv.criar_fabrica_gerador_ia_pr(
            resumo_arquivos=["croqui.yaml"], titulo_padrao="T"
        )
        is None
    )
    ctrl_sem_serv.croqui_data = {}
    ctrl_sem_serv.workspace.caminho_raiz = None
    assert ctrl_sem_serv._obter_id_croqui_atual() == ""


def test_iniciar_publicacao_verifica_atualizacao_em_qthread_fora_da_ui_thread_e_bloqueia_reentrancia(
    qtbot: Any, tmp_path: Path
) -> None:
    """Valida sem mocks: guarda de versão roda em QThread fora da UI thread, impede reentrância e trata exceção."""
    import threading

    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.historico import GerenciadorHistorico
    from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake
    from editor.plataforma.contrato import ResultadoAtualizacao, StatusAtualizacao

    class _LojaAssincronaControlada(AdaptadorPlataformaFake):
        def __init__(self, diretorio_dados: Path) -> None:
            super().__init__(diretorio_dados=diretorio_dados)
            self.evento_iniciou = threading.Event()
            self.evento_liberar = threading.Event()
            self.rodou_fora_da_ui: list[bool] = []
            self.chamadas_verificacao: int = 0
            self.lancar_excecao: bool = False
            self.instalacao_na_ui: list[bool] = []

        def verificar_atualizacoes_disponiveis(self) -> ResultadoAtualizacao:
            self.chamadas_verificacao += 1
            self.rodou_fora_da_ui.append(threading.current_thread() is not threading.main_thread())
            self.evento_iniciou.set()
            self.evento_liberar.wait(timeout=3.0)
            if self.lancar_excecao:
                raise RuntimeError("Exceção inesperada na consulta da loja")
            return super().verificar_atualizacoes_disponiveis()

        def solicitar_instalacao_atualizacao(
            self, resultado: ResultadoAtualizacao | None = None
        ) -> bool:
            self.instalacao_na_ui.append(threading.current_thread() is threading.main_thread())
            return super().solicitar_instalacao_atualizacao(resultado)

    pasta_exp = tmp_path / "exp_guarda_async"
    ws = _WorkspaceExperimentalComMensagens(pasta_exp)
    (ws.obter_caminho_database() / "croqui.yaml").write_text("id: pico_guarda\n", encoding="utf-8")
    parent = _JanelaParentFake({"id": "pico_guarda", "nome": "Pico Guarda"})
    qtbot.addWidget(parent)
    auth = GerenciadorSessaoFake(sessao_inicial=_criar_sessao_valida())
    loja = _LojaAssincronaControlada(diretorio_dados=tmp_path)
    res_disp = ResultadoAtualizacao(
        status=StatusAtualizacao.ATUALIZACAO_DISPONIVEL,
        versao_disponivel="9.0.0.0",
    )
    loja.configurar_resultado_atualizacao(res_disp)

    ctrl = PublishController(
        workspace=ws,
        auth=auth,
        historico=GerenciadorHistorico(),
        parent=parent,
        servico_loja=loja,
    )

    # 1. Disparo não bloqueia a UI thread e impede reentrância enquanto consulta está ativa
    ctrl.iniciar_publicacao()
    assert ctrl._worker_verificacao_atualizacao is not None
    assert ctrl._tem_worker_ativo() is True
    assert loja.evento_iniciou.wait(timeout=2.0)

    # Segundo clique concorrente é ignorado pela guarda de reentrância
    ctrl.iniciar_publicacao()
    assert loja.chamadas_verificacao == 1

    # Libera worker -> diálogo modal abre na UI thread -> confirma OK -> aciona instalação na UI thread
    def _aceitar_aviso() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, QMessageBox):
            btn_ok = w.button(QMessageBox.StandardButton.Ok)
            if btn_ok is not None:
                btn_ok.click()
            else:
                w.accept()

    timer = QTimer(parent)
    timer.timeout.connect(_aceitar_aviso)
    timer.start(15)
    try:
        loja.evento_liberar.set()
        qtbot.waitUntil(
            lambda: (
                ctrl._worker_verificacao_atualizacao is None
                and len(loja.instalacoes_solicitadas) == 1
            ),
            timeout=5000,
        )
    finally:
        timer.stop()

    assert loja.rodou_fora_da_ui == [True]
    assert loja.instalacoes_solicitadas == [res_disp]
    assert loja.instalacao_na_ui == [True]

    # 2. Exceção inesperada dentro do worker vira ERRO_CHECAGEM e permite prosseguir até PublishDialog
    loja.evento_iniciou.clear()
    loja.evento_liberar.set()
    loja.lancar_excecao = True
    dialogo_aberto: list[bool] = []

    def _fechar_publish_dialog() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, PublishDialog):
            dialogo_aberto.append(True)
            w.reject()

    timer_pub = QTimer(parent)
    timer_pub.timeout.connect(_fechar_publish_dialog)
    timer_pub.start(15)
    try:
        ctrl.iniciar_publicacao()
        qtbot.waitUntil(
            lambda: ctrl._worker_verificacao_atualizacao is None and len(dialogo_aberto) == 1,
            timeout=5000,
        )
    finally:
        timer_pub.stop()

    assert dialogo_aberto == [True]
    assert loja.rodou_fora_da_ui == [True, True]


def test_tarefa_verificacao_atualizacao_emite_resultado_e_trata_erro_inesperado(
    tmp_path: Path,
) -> None:
    """Garante o contrato da TarefaVerificacaoAtualizacao em sucesso e falha inesperada."""
    from editor.controllers.publish_controller import TarefaVerificacaoAtualizacao
    from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao
    from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake

    loja_ok = AdaptadorPlataformaFake(diretorio_dados=tmp_path)
    esperado = ResultadoAtualizacao(
        status=StatusAtualizacao.ATUALIZACAO_DISPONIVEL,
        versao_disponivel="2.1.0.0",
    )
    loja_ok.configurar_resultado_atualizacao(esperado)

    emitidos_ok: list[ResultadoAtualizacao] = []
    tarefa_ok = TarefaVerificacaoAtualizacao(loja_ok)
    tarefa_ok.concluido.connect(emitidos_ok.append)
    tarefa_ok.run()
    assert emitidos_ok == [esperado]

    class _LojaComExcecao(AdaptadorPlataformaFake):
        def verificar_atualizacoes_disponiveis(self) -> ResultadoAtualizacao:
            raise RuntimeError("falha inesperada simulada")

    emitidos_erro: list[ResultadoAtualizacao] = []
    tarefa_erro = TarefaVerificacaoAtualizacao(_LojaComExcecao(diretorio_dados=tmp_path))
    tarefa_erro.concluido.connect(emitidos_erro.append)
    tarefa_erro.run()

    assert len(emitidos_erro) == 1
    assert emitidos_erro[0].status == StatusAtualizacao.ERRO_CHECAGEM
    assert "falha inesperada simulada" in (emitidos_erro[0].mensagem or "")


if __name__ == "__main__":
    unittest.main()
