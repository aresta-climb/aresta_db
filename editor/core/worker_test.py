# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from editor.core.gerenciador_sessao import SessaoUsuario
from editor.core.servico_submissao import ResultadoSubmissao
from editor.core.sync import ErroSincronizacaoGit
from editor.core.worker import TarefaInicializacao, TarefaPublicacao


class TestWorker(unittest.TestCase):
    """Testes unitários para as tarefas de background do editor."""

    def setUp(self):
        import tempfile

        patcher = patch("time.sleep")
        self.mock_sleep = patcher.start()
        self.addCleanup(patcher.stop)
        self.tmp_dir_obj = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_dir_obj.cleanup)
        self.caminho_fake_db = Path(self.tmp_dir_obj.name) / "db"
        self.caminho_fake_db.mkdir(parents=True, exist_ok=True)

    def test_tarefa_publicacao_nova_pr(self):
        """Testa o fluxo de publicação de uma PR com sucesso."""
        storage_mock = MagicMock()
        storage_mock.obter_caminho_base_repo.return_value = Path("/fake/repo")
        caminho_database = Path("/fake/repo/database/teste")
        dados_pr = {"titulo": "Meu Titulo", "descricao": "Minha Descricao"}

        sessao = SessaoUsuario(
            email="autor@teste.com",
            nome_completo="Autor Teste",
            jwt_supabase="jwt_123",
            token_atualizacao="ref_123",
        )

        mock_servico = MagicMock()
        mock_servico.submeter_sugestao.return_value = ResultadoSubmissao(
            sucesso=True,
            pr_number=42,
            pr_url="https://github.com/aresta-climb/aresta_db/pull/42",
            nome_branch="sugestao-teste-12345678",
            mensagem="OK",
        )

        tarefa = TarefaPublicacao(
            sessao=sessao,
            storage=storage_mock,
            caminho_database_croqui=caminho_database,
            id_croqui="teste",
            dados_pr=dados_pr,
            modo_atualizacao=False,
            servico_submissao=mock_servico,
        )

        tarefa.sucesso = MagicMock()
        tarefa.aviso = MagicMock()
        tarefa.erro = MagicMock()
        tarefa.progresso = MagicMock()
        tarefa.status = MagicMock()

        tarefa.run()

        mock_servico.submeter_sugestao.assert_called_once()
        args = mock_servico.submeter_sugestao.call_args[1]
        self.assertEqual(args["titulo"], "Meu Titulo")
        self.assertEqual(args["descricao"], "Minha Descricao")
        self.assertEqual(args["sessao"], sessao)
        self.assertEqual(args["id_croqui"], "teste")

        tarefa.sucesso.emit.assert_called_once_with(
            "https://github.com/aresta-climb/aresta_db/pull/42",
            "sugestao-teste-12345678",
            "aresta-climb",
        )

    def test_tarefa_publicacao_modo_atualizacao(self):
        """Testa o fluxo de atualização de uma PR existente."""
        storage_mock = MagicMock()
        caminho_database = Path("/fake/repo/database/teste")
        sessao = SessaoUsuario(
            email="autor@teste.com",
            nome_completo="Autor Teste",
            jwt_supabase="jwt_123",
            token_atualizacao="ref_123",
        )

        mock_servico = MagicMock()
        mock_servico.submeter_sugestao.return_value = ResultadoSubmissao(
            sucesso=True,
            pr_number=None,
            pr_url=None,
            nome_branch="sugestao-teste-existente",
            mensagem="Atualizado",
        )

        tarefa = TarefaPublicacao(
            sessao=sessao,
            storage=storage_mock,
            caminho_database_croqui=caminho_database,
            id_croqui="teste",
            dados_pr=None,
            modo_atualizacao=True,
            pr_branch="sugestao-teste-existente",
            servico_submissao=mock_servico,
        )

        tarefa.sucesso = MagicMock()
        tarefa.run()

        args = mock_servico.submeter_sugestao.call_args[1]
        self.assertEqual(args["branch_existente"], "sugestao-teste-existente")
        tarefa.sucesso.emit.assert_called_once_with(
            "atualizado",
            "sugestao-teste-existente",
            "aresta-climb",
        )

    def test_tarefa_publicacao_sem_alteracoes(self):
        """Testa quando nenhuma alteração é detectada."""
        storage_mock = MagicMock()
        sessao = SessaoUsuario(
            email="autor@teste.com",
            nome_completo="Autor Teste",
            jwt_supabase="jwt_123",
            token_atualizacao="ref_123",
        )

        mock_servico = MagicMock()
        mock_servico.submeter_sugestao.return_value = ResultadoSubmissao(
            sucesso=True,
            nome_branch="sugestao-teste-12345678",
            mensagem="Nenhuma alteração foi detectada no croqui.",
            sem_alteracoes=True,
        )

        tarefa = TarefaPublicacao(
            sessao=sessao,
            storage=storage_mock,
            caminho_database_croqui=Path("/fake"),
            id_croqui="teste",
            servico_submissao=mock_servico,
        )

        tarefa.aviso = MagicMock()
        tarefa.sucesso = MagicMock()
        tarefa.run()

        tarefa.aviso.emit.assert_called_once()
        self.assertIn("Nenhuma alteração", tarefa.aviso.emit.call_args[0][0])
        tarefa.sucesso.emit.assert_not_called()

    @patch("editor.core.telemetria.capturar_falha_submissao")
    @patch("editor.core.registro_log.logger.critical")
    def test_tarefa_publicacao_erro_emite_sinal_e_registra_telemetria(
        self, mock_logger, mock_capturar
    ):
        """Testa emissão de sinal de erro, logging crítico e telemetria em caso de exceção."""
        from editor.core.servico_submissao_fake import ServicoSubmissaoFake

        sessao = SessaoUsuario(
            email="dev@arestaclimb.com",
            nome_completo="Dev Aresta",
            jwt_supabase="jwt_valido",
            token_atualizacao="ref_valido",
        )
        servico_fake = ServicoSubmissaoFake(caminho_repo_base=Path(self.tmp_dir_obj.name))
        servico_fake.configurar_falha_proxima_chamada("Falha de rede")

        tarefa = TarefaPublicacao(
            sessao=sessao,
            caminho_database_croqui=self.caminho_fake_db,
            id_croqui="teste",
            servico_submissao=servico_fake,
        )

        erros_emitidos: list[str] = []
        tarefa.erro.connect(erros_emitidos.append)
        tarefa.run()

        self.assertEqual(erros_emitidos, ["Falha de rede"])
        mock_logger.assert_called_once()
        self.assertIn("teste", mock_logger.call_args[0][0])
        mock_capturar.assert_called_once()
        kwargs = mock_capturar.call_args[1]
        self.assertEqual(kwargs["id_croqui"], "teste")
        self.assertEqual(kwargs["categoria"], "inesperado")
        self.assertEqual(kwargs["etapa"], "execucao_tarefa_publicacao")

    @patch("editor.core.worker.GerenciadorCaminhos")
    @patch("editor.core.worker.obter_adaptador_plataforma")
    def test_tarefa_inicializacao_detecta_atualizacao_store(
        self, mock_servico_loja_class, mock_storage_class
    ):
        """Quando a Store tem atualização, TarefaInicializacao deve emitir atualizacao_disponivel e interromper."""
        from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao

        mock_servico = mock_servico_loja_class.return_value
        res = ResultadoAtualizacao(
            status=StatusAtualizacao.ATUALIZACAO_DISPONIVEL, versao_disponivel="1.5.0.0"
        )
        mock_servico.verificar_atualizacoes_disponiveis.return_value = res

        tarefa = TarefaInicializacao("test_client")
        tarefa.atualizacao_disponivel = MagicMock()
        tarefa.sucesso = MagicMock()
        tarefa.status = MagicMock()
        tarefa.progresso = MagicMock()

        tarefa.run()

        mock_servico.verificar_atualizacoes_disponiveis.assert_called_once()
        tarefa.atualizacao_disponivel.emit.assert_called_once_with(res)
        tarefa.sucesso.emit.assert_not_called()

    @patch("editor.core.worker.GerenciadorSincronizacao")
    @patch("editor.core.worker.GerenciadorCaminhos")
    @patch("editor.core.worker.obter_adaptador_plataforma")
    def test_tarefa_inicializacao_bypass_fora_da_store(
        self, mock_servico_loja_class, mock_storage_class, mock_sync_class
    ):
        """Quando fora da Store (NAO_APLICAVEL), TarefaInicializacao deve seguir normalmente."""
        from editor.core.gerenciador_sessao import SessaoUsuario
        from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao

        mock_servico = mock_servico_loja_class.return_value
        res = ResultadoAtualizacao(status=StatusAtualizacao.NAO_APLICAVEL, mensagem="Bypass ativo")
        mock_servico.verificar_atualizacoes_disponiveis.return_value = res

        mock_storage = mock_storage_class.return_value
        caminho_repo = MagicMock()
        caminho_repo.exists.return_value = True
        caminho_repo.iterdir.return_value = ["dummy"]
        mock_storage.obter_caminho_base_repo.return_value = caminho_repo

        tarefa = TarefaInicializacao("test_client")
        tarefa.gerenciador_sessao = MagicMock()
        tarefa.cliente_auth = MagicMock()
        sessao_mock = SessaoUsuario(
            email="autor@arestaclimb.com",
            nome_completo="Renato Autor",
            jwt_supabase="jwt.valido",
            token_atualizacao="refresh.valido",
            token_github="fake_token",
        )
        tarefa.gerenciador_sessao.obter_sessao.return_value = sessao_mock
        tarefa.cliente_auth.obter_usuario_atual.return_value = {
            "email": "autor@arestaclimb.com",
            "user_metadata": {"nome_completo": "Renato Autor"},
        }

        tarefa.atualizacao_disponivel = MagicMock()
        tarefa.sucesso = MagicMock()
        tarefa.status = MagicMock()
        tarefa.progresso = MagicMock()
        tarefa.mostrar_progresso = MagicMock()

        tarefa.run()

        mock_servico.verificar_atualizacoes_disponiveis.assert_called_once()
        tarefa.atualizacao_disponivel.emit.assert_not_called()
        tarefa.sucesso.emit.assert_called_once()

    @patch("editor.core.worker.GerenciadorSincronizacao")
    @patch("editor.core.worker.GerenciadorCaminhos")
    @patch("editor.core.worker.obter_adaptador_plataforma")
    def test_tarefa_inicializacao_com_sessao_supabase_valida(
        self, mock_servico_loja_class, mock_storage_class, mock_sync_class
    ):
        """Valida que TarefaInicializacao utiliza SessaoUsuario válida do Supabase Auth."""
        from editor.core.gerenciador_sessao import SessaoUsuario
        from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao

        mock_servico = mock_servico_loja_class.return_value
        mock_servico.verificar_atualizacoes_disponiveis.return_value = ResultadoAtualizacao(
            status=StatusAtualizacao.NAO_APLICAVEL
        )

        mock_storage = mock_storage_class.return_value
        caminho_repo = MagicMock()
        caminho_repo.exists.return_value = True
        caminho_repo.iterdir.return_value = ["dummy"]
        mock_storage.obter_caminho_base_repo.return_value = caminho_repo

        tarefa = TarefaInicializacao()
        tarefa.gerenciador_sessao = MagicMock()
        tarefa.cliente_auth = MagicMock()

        sessao_mock = SessaoUsuario(
            email="autor@arestaclimb.com",
            nome_completo="Renato Autor",
            jwt_supabase="jwt.valido",
            token_atualizacao="refresh.valido",
        )
        tarefa.gerenciador_sessao.obter_sessao.return_value = sessao_mock
        tarefa.cliente_auth.obter_usuario_atual.return_value = {
            "email": "autor@arestaclimb.com",
            "user_metadata": {"nome_completo": "Renato Autor"},
        }

        tarefa.atualizacao_disponivel = MagicMock()
        tarefa.sucesso = MagicMock()
        tarefa.status = MagicMock()
        tarefa.progresso = MagicMock()
        tarefa.mostrar_progresso = MagicMock()

        tarefa.run()

        tarefa.cliente_auth.obter_usuario_atual.assert_called_once_with("jwt.valido")
        tarefa.sucesso.emit.assert_called_once()
        self.assertEqual(tarefa.sessao_usuario.nome_completo, "Renato Autor")

    @patch("editor.core.worker.GerenciadorCaminhos")
    @patch("editor.core.worker.obter_adaptador_plataforma")
    def test_tarefa_inicializacao_bloqueia_e_aborta_quando_login_cancelado(
        self, mock_servico_loja_class, mock_storage_class
    ):
        """Valida que TarefaInicializacao para a execução se o login for cancelado na UI."""
        from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao

        mock_servico = mock_servico_loja_class.return_value
        mock_servico.verificar_atualizacoes_disponiveis.return_value = ResultadoAtualizacao(
            status=StatusAtualizacao.NAO_APLICAVEL
        )

        tarefa = TarefaInicializacao()
        tarefa.gerenciador_sessao = MagicMock()
        tarefa.gerenciador_sessao.obter_sessao.return_value = None

        tarefa.atualizacao_disponivel = MagicMock()
        tarefa.sucesso = MagicMock()
        tarefa.erro = MagicMock()
        tarefa.status = MagicMock()
        tarefa.progresso = MagicMock()

        # Conecta ao sinal real do PySide6 para simular cancelamento da UI
        tarefa.solicitar_login_ui.connect(lambda: tarefa.definir_sessao_concluida(None))

        tarefa.run()

        tarefa.sucesso.emit.assert_not_called()
        tarefa.erro.emit.assert_called_once_with(
            "Autenticação necessária para utilizar o Aresta Editor."
        )

    @patch("editor.core.worker.GerenciadorSincronizacao")
    @patch("editor.core.worker.GerenciadorCaminhos")
    @patch("editor.core.worker.obter_adaptador_plataforma")
    def test_tarefa_inicializacao_falha_fetch_com_base_existente_continua_offline(
        self, mock_servico_loja_class, mock_storage_class, mock_sync_class
    ):
        """Quando o repositório já existe e o fetch falha, deve emitir aviso e continuar com sucesso em modo offline."""
        from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao

        mock_servico = mock_servico_loja_class.return_value
        mock_servico.verificar_atualizacoes_disponiveis.return_value = ResultadoAtualizacao(
            status=StatusAtualizacao.NAO_APLICAVEL
        )

        mock_storage = mock_storage_class.return_value
        caminho_repo = MagicMock()
        caminho_repo.exists.return_value = True
        caminho_repo.iterdir.return_value = ["dummy"]
        mock_storage.obter_caminho_base_repo.return_value = caminho_repo

        mock_sync = mock_sync_class.return_value
        mock_sync.fazer_fetch.side_effect = ErroSincronizacaoGit("Tempo limite esgotado...")

        tarefa = TarefaInicializacao()
        tarefa.gerenciador_sessao = MagicMock()
        tarefa.cliente_auth = MagicMock()
        tarefa.sessao_usuario = SessaoUsuario(
            email="autor@arestaclimb.com",
            nome_completo="Renato Autor",
            jwt_supabase="jwt.valido",
            token_atualizacao="refresh.valido",
            token_github="fake_token",
        )
        tarefa.gerenciador_sessao.obter_sessao.return_value = tarefa.sessao_usuario

        tarefa.sucesso = MagicMock()
        tarefa.erro = MagicMock()
        tarefa.status = MagicMock()
        tarefa.progresso = MagicMock()
        tarefa.mostrar_progresso = MagicMock()

        tarefa.run()

        # Deve configurar remotes e tentar fetch
        mock_sync.configurar_remotes.assert_called_once()
        mock_sync.fazer_fetch.assert_called_once()
        # Não deve tentar checkout do upstream se o fetch falhou
        mock_sync.fazer_checkout_main_upstream.assert_not_called()
        # Não deve emitir erro crítico
        tarefa.erro.emit.assert_not_called()
        # Deve emitir sucesso concluindo em modo offline
        tarefa.sucesso.emit.assert_called_once()
        # Deve notificar modo offline no status
        mensagens_status = [call[0][0].lower() for call in tarefa.status.emit.call_args_list]
        self.assertTrue(any("offline" in msg for msg in mensagens_status))

    @patch("editor.core.worker.GerenciadorSincronizacao")
    @patch("editor.core.worker.GerenciadorCaminhos")
    @patch("editor.core.worker.obter_adaptador_plataforma")
    def test_tarefa_inicializacao_falha_clone_base_limpa_emite_erro_critico(
        self, mock_servico_loja_class, mock_storage_class, mock_sync_class
    ):
        """Quando o repositório ainda não existe no disco e o clone falha, deve emitir erro crítico."""
        from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao

        mock_servico = mock_servico_loja_class.return_value
        mock_servico.verificar_atualizacoes_disponiveis.return_value = ResultadoAtualizacao(
            status=StatusAtualizacao.NAO_APLICAVEL
        )

        mock_storage = mock_storage_class.return_value
        caminho_repo = MagicMock()
        caminho_repo.exists.return_value = False
        mock_storage.obter_caminho_base_repo.return_value = caminho_repo

        mock_sync = mock_sync_class.return_value
        mock_sync.clonar.side_effect = ErroSincronizacaoGit("Falha ao clonar repositório")

        tarefa = TarefaInicializacao()
        tarefa.gerenciador_sessao = MagicMock()
        tarefa.cliente_auth = MagicMock()
        tarefa.sessao_usuario = SessaoUsuario(
            email="autor@arestaclimb.com",
            nome_completo="Renato Autor",
            jwt_supabase="jwt.valido",
            token_atualizacao="refresh.valido",
        )
        tarefa.gerenciador_sessao.obter_sessao.return_value = tarefa.sessao_usuario

        tarefa.sucesso = MagicMock()
        tarefa.erro = MagicMock()
        tarefa.status = MagicMock()
        tarefa.progresso = MagicMock()
        tarefa.mostrar_progresso = MagicMock()

        tarefa.run()

        mock_sync.clonar.assert_called_once()
        tarefa.erro.emit.assert_called_once_with("Falha ao clonar repositório")
        tarefa.sucesso.emit.assert_not_called()

    @patch("editor.core.worker.GerenciadorSincronizacao")
    @patch("editor.core.worker.GerenciadorCaminhos")
    @patch("editor.core.worker.obter_adaptador_plataforma")
    def test_tarefa_inicializacao_etapa_cofre_sucesso(
        self, mock_servico_loja_class, mock_storage_class, mock_sync_class
    ):
        """Valida que TarefaInicializacao executa etapa de inicialização do cofre aos 15%."""
        from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao

        mock_servico = mock_servico_loja_class.return_value
        mock_servico.verificar_atualizacoes_disponiveis.return_value = ResultadoAtualizacao(
            status=StatusAtualizacao.NAO_APLICAVEL
        )

        mock_storage = mock_storage_class.return_value
        caminho_repo = MagicMock()
        caminho_repo.exists.return_value = True
        caminho_repo.iterdir.return_value = ["dummy"]
        mock_storage.obter_caminho_base_repo.return_value = caminho_repo

        tarefa = TarefaInicializacao()
        tarefa.gerenciador_sessao = MagicMock()
        tarefa.gerenciador_sessao.inicializar_cofre.return_value = True
        tarefa.cliente_auth = MagicMock()
        tarefa.sessao_usuario = SessaoUsuario(
            email="autor@arestaclimb.com",
            nome_completo="Renato Autor",
            jwt_supabase="jwt.valido",
            token_atualizacao="refresh.valido",
        )
        tarefa.gerenciador_sessao.obter_sessao.return_value = tarefa.sessao_usuario

        tarefa.sucesso = MagicMock()
        tarefa.erro = MagicMock()
        tarefa.status = MagicMock()
        tarefa.progresso = MagicMock()
        tarefa.mostrar_progresso = MagicMock()

        tarefa.run()

        self.mock_sleep.assert_called_with(1.5)
        tarefa.gerenciador_sessao.inicializar_cofre.assert_called_once()
        tarefa.progresso.emit.assert_any_call(15)
        tarefa.status.emit.assert_any_call("Acessando cofre de senhas do aplicativo...")
        tarefa.sucesso.emit.assert_called_once()

    @patch("editor.core.worker.GerenciadorSincronizacao")
    @patch("editor.core.worker.GerenciadorCaminhos")
    @patch("editor.core.worker.obter_adaptador_plataforma")
    def test_tarefa_inicializacao_etapa_cofre_falha_ou_cancelado(
        self, mock_servico_loja_class, mock_storage_class, mock_sync_class
    ):
        """Valida que falha ou cancelamento no cofre prossegue sem travar a inicialização."""
        from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao

        mock_servico = mock_servico_loja_class.return_value
        mock_servico.verificar_atualizacoes_disponiveis.return_value = ResultadoAtualizacao(
            status=StatusAtualizacao.NAO_APLICAVEL
        )

        mock_storage = mock_storage_class.return_value
        caminho_repo = MagicMock()
        caminho_repo.exists.return_value = True
        caminho_repo.iterdir.return_value = ["dummy"]
        mock_storage.obter_caminho_base_repo.return_value = caminho_repo

        tarefa = TarefaInicializacao()
        tarefa.gerenciador_sessao = MagicMock()
        tarefa.gerenciador_sessao.inicializar_cofre.return_value = False
        tarefa.cliente_auth = MagicMock()
        tarefa.sessao_usuario = SessaoUsuario(
            email="autor@arestaclimb.com",
            nome_completo="Renato Autor",
            jwt_supabase="jwt.valido",
            token_atualizacao="refresh.valido",
        )
        tarefa.gerenciador_sessao.obter_sessao.return_value = tarefa.sessao_usuario

        tarefa.sucesso = MagicMock()
        tarefa.erro = MagicMock()
        tarefa.status = MagicMock()
        tarefa.progresso = MagicMock()
        tarefa.mostrar_progresso = MagicMock()

        tarefa.run()

        self.mock_sleep.assert_called_with(1.5)
        tarefa.gerenciador_sessao.inicializar_cofre.assert_called_once()
        tarefa.progresso.emit.assert_any_call(15)
        tarefa.status.emit.assert_any_call("Acessando cofre de senhas do aplicativo...")
        tarefa.sucesso.emit.assert_called_once()

    def test_tarefa_dados_conexao_emite_dados_completos(self):
        """Valida que TarefaDadosConexao executa solicitar_sessao_servidor e emite sinais corretamente."""
        from editor.core.worker import TarefaDadosConexao

        mock_servidor = MagicMock()
        mock_servidor.porta = 8888
        mock_servidor.codigo_sessao = "f0zbudvq"
        mock_servidor.obter_url_previa_canonica.return_value = (
            "https://previa.arestaclimb.com/f0zb-udvq"
        )
        mock_servidor.gerar_qr_code.return_value = b"png_fake_bytes"

        tarefa = TarefaDadosConexao(mock_servidor)
        tarefa.concluido = MagicMock()

        tarefa.run()

        mock_servidor.solicitar_sessao_servidor.assert_not_called()
        tarefa.concluido.emit.assert_called_once_with(
            "https://previa.arestaclimb.com/f0zb-udvq",
            b"png_fake_bytes",
            "f0zb-udvq",
        )

    def test_tarefa_dados_conexao_solicitar_parada_interrompe_execucao(self):
        """Valida que solicitar_parada cancela cooperativamente TarefaDadosConexao sem emitir concluido."""
        from editor.core.servidor_celular_fake import ServidorCelularFake
        from editor.core.worker import TarefaDadosConexao

        servidor = ServidorCelularFake(Path("."))
        emissoes: list[tuple[str, bytes, str]] = []

        tarefa = TarefaDadosConexao(servidor)
        tarefa.concluido.connect(lambda u, q, c: emissoes.append((u, q, c)))
        tarefa.solicitar_parada()

        tarefa.run()

        self.assertEqual(emissoes, [])

    def test_tarefa_dados_conexao_emite_erro_quando_obter_url_previa_falha(self):
        """Valida que TarefaDadosConexao emite sinal erro quando obter_url_previa_canonica falha."""
        from editor.core.servidor_celular_fake import ServidorCelularFake
        from editor.core.worker import TarefaDadosConexao

        servidor = ServidorCelularFake(
            Path("."),
            erro_previa=RuntimeError("Não foi possível iniciar sessão de prévia."),
        )
        servidor.iniciar()

        erros_recebidos: list[str] = []
        concluidos: list[str] = []

        tarefa = TarefaDadosConexao(servidor)
        tarefa.erro.connect(erros_recebidos.append)
        tarefa.concluido.connect(lambda u, _q, _c: concluidos.append(u))

        tarefa.run()

        self.assertEqual(concluidos, [])
        self.assertEqual(len(erros_recebidos), 1)
        self.assertIn("sessão de prévia", erros_recebidos[0])

    def test_tarefa_dados_conexao_emite_erro_quando_porta_nao_alocada(self):
        """Valida que TarefaDadosConexao emite erro se o servidor não alocar porta após as tentativas."""
        from editor.core.servidor_celular_fake import ServidorCelularFake
        from editor.core.worker import TarefaDadosConexao

        servidor = ServidorCelularFake(Path("."))
        # porta permanece None (iniciar() não chamado)
        erros_recebidos: list[str] = []

        tarefa = TarefaDadosConexao(servidor)
        tarefa.erro.connect(erros_recebidos.append)

        tarefa.run()

        self.assertEqual(len(erros_recebidos), 1)
        self.assertIn("servidor", erros_recebidos[0].lower())

    def test_tarefa_dados_conexao_solicita_sessao_quando_codigo_ausente(self):
        """Valida que TarefaDadosConexao chama solicitar_sessao_servidor quando codigo_sessao é None."""
        from editor.core.servidor_celular_fake import ServidorCelularFake
        from editor.core.worker import TarefaDadosConexao

        servidor = ServidorCelularFake(Path("."))
        servidor.codigo_sessao = None
        servidor.iniciar()

        concluidos: list[tuple[str, str]] = []
        tarefa = TarefaDadosConexao(servidor)
        tarefa.concluido.connect(lambda u, _q, c: concluidos.append((u, c)))

        tarefa.run()

        self.assertEqual(len(concluidos), 1)
        self.assertEqual(concluidos[0][1], "abcd-2345")

    def test_tarefa_salvamento_sucesso(self):
        """Valida que TarefaSalvamento salva croqui.yaml, processa compilação e emite sucesso."""
        from editor.core.worker import TarefaSalvamento

        mock_ws = MagicMock()
        mock_ws.processar_renomeacao_e_compilacao.return_value = (Path("/fake/compilado"), [])

        tarefa = TarefaSalvamento(
            workspace=mock_ws,
            storage=None,
            caminho_db=self.caminho_fake_db,
            croqui_data={"id": "teste", "nome": "Teste"},
            novo_id="teste",
            id_atual="teste",
            undo_index=3,
        )
        tarefa.sucesso = MagicMock()
        tarefa.erro = MagicMock()

        with patch("builtins.open", MagicMock()):
            with patch("yaml.dump"):
                tarefa.run()

        mock_ws.processar_renomeacao_e_compilacao.assert_called_once_with("teste", "teste", None)
        tarefa.sucesso.emit.assert_called_once_with(Path("/fake/compilado"), [], False, 3, False)
        tarefa.erro.emit.assert_not_called()

    def test_tarefa_salvamento_sucesso_com_database_modificado(self):
        """Valida que TarefaSalvamento propaga database_modificado=True quando reportado pelo workspace."""
        from editor.core.worker import TarefaSalvamento

        mock_ws = MagicMock()
        mock_ws.processar_renomeacao_e_compilacao.return_value = (
            Path("/fake/compilado"),
            ["Aviso"],
            True,
        )

        tarefa = TarefaSalvamento(
            workspace=mock_ws,
            storage=None,
            caminho_db=self.caminho_fake_db,
            croqui_data={"id": "teste", "nome": "Teste"},
            novo_id="teste",
            id_atual="teste",
            undo_index=3,
        )
        tarefa.sucesso = MagicMock()
        tarefa.erro = MagicMock()

        with patch("builtins.open", MagicMock()):
            with patch("yaml.dump"):
                tarefa.run()

        tarefa.sucesso.emit.assert_called_once_with(
            Path("/fake/compilado"), ["Aviso"], False, 3, True
        )
        tarefa.erro.emit.assert_not_called()

    @patch("editor.core.telemetria.capturar_excecao")
    def test_tarefa_salvamento_erro_envia_sentry_e_emite_sinal(self, mock_capturar_excecao):
        """Valida que falhas reais de I/O em TarefaSalvamento são enviadas ao Sentry e emitem erro."""
        from editor.core.worker import TarefaSalvamento

        mock_ws = MagicMock()
        mock_ws.processar_renomeacao_e_compilacao.return_value = (
            self.caminho_fake_db,
            [],
            False,
        )

        tarefa = TarefaSalvamento(
            workspace=mock_ws,
            storage=None,
            caminho_db=self.caminho_fake_db,
            croqui_data={"id": "teste"},
            novo_id="teste",
            id_atual="teste",
            undo_index=1,
        )
        tarefa.sucesso = MagicMock()
        tarefa.erro = MagicMock()

        with patch("builtins.open", side_effect=OSError("Permissão negada")):
            tarefa.run()

        tarefa.sucesso.emit.assert_not_called()
        tarefa.erro.emit.assert_called_once()
        args_emit, _ = tarefa.erro.emit.call_args
        assert args_emit[0] == "Permissão negada"
        assert "Permissão negada" in args_emit[1]
        mock_capturar_excecao.assert_called_once()
        args, kwargs = mock_capturar_excecao.call_args
        assert isinstance(kwargs.get("erro") or args[0], IOError)

    def test_tarefa_salvamento_com_erros_de_compilacao_emite_sucesso(self):
        """Valida que TarefaSalvamento emite sucesso com a lista de erros quando a compilação retorna erros."""
        from editor.core.worker import TarefaSalvamento

        mock_ws = MagicMock()
        erros_compilacao = ["Erro: campo nome obrigatório", "Aviso: ID duplicado"]
        mock_ws.processar_renomeacao_e_compilacao.return_value = (
            Path("/fake/compilado"),
            erros_compilacao,
            False,
        )

        tarefa = TarefaSalvamento(
            workspace=mock_ws,
            storage=None,
            caminho_db=self.caminho_fake_db,
            croqui_data={"id": "teste", "nome": "Teste"},
            novo_id="teste",
            id_atual="teste",
            undo_index=3,
        )
        tarefa.sucesso = MagicMock()
        tarefa.erro = MagicMock()

        with patch("builtins.open", unittest.mock.mock_open()):
            with patch("yaml.dump"):
                tarefa.run()

        tarefa.sucesso.emit.assert_called_once_with(
            Path("/fake/compilado"), erros_compilacao, False, 3, False
        )
        tarefa.erro.emit.assert_not_called()

    def test_tarefa_salvamento_excecao_compilacao_emite_sucesso_com_mensagem_erro(self):
        """Valida que se a compilação levantar exceção inesperada, o salvamento físico é preservado e emite sucesso com erro."""
        from editor.core.worker import TarefaSalvamento

        mock_ws = MagicMock()
        mock_ws.processar_renomeacao_e_compilacao.side_effect = RuntimeError(
            "Falha inesperada no deploy"
        )

        tarefa = TarefaSalvamento(
            workspace=mock_ws,
            storage=None,
            caminho_db=self.caminho_fake_db,
            croqui_data={"id": "teste", "nome": "Teste"},
            novo_id="teste",
            id_atual="teste",
            undo_index=5,
        )
        tarefa.sucesso = MagicMock()
        tarefa.erro = MagicMock()

        with patch("builtins.open", unittest.mock.mock_open()):
            with patch("yaml.dump"):
                tarefa.run()

        tarefa.sucesso.emit.assert_called_once()
        args = tarefa.sucesso.emit.call_args[0]
        self.assertTrue(any("Falha inesperada no deploy" in str(msg) for msg in args[1]))
        tarefa.erro.emit.assert_not_called()

    @patch("editor.core.telemetria.capturar_excecao")
    def test_tarefa_salvamento_protege_contra_base_exception(self, mock_capturar_excecao):
        """Valida que mesmo BaseException (como SystemExit) é capturada e reportada sem matar o Qt runtime."""
        from editor.core.worker import TarefaSalvamento

        mock_ws = MagicMock()
        mock_ws.processar_renomeacao_e_compilacao.side_effect = SystemExit(1)

        tarefa = TarefaSalvamento(
            workspace=mock_ws,
            storage=None,
            caminho_db=self.caminho_fake_db,
            croqui_data={"id": "teste"},
            novo_id="teste",
            id_atual="teste",
            undo_index=1,
        )
        tarefa.sucesso = MagicMock()
        tarefa.erro = MagicMock()

        with patch("builtins.open", MagicMock()):
            with patch("yaml.dump"):
                tarefa.run()

        tarefa.sucesso.emit.assert_not_called()
        tarefa.erro.emit.assert_called_once()
        mock_capturar_excecao.assert_called_once()

    def test_tarefa_salvamento_grava_croqui_yaml_com_spdx_e_copyright(self):
        """Valida que TarefaSalvamento salva croqui.yaml em LF com SPDX, Copyright e bloco literal multilinha."""
        import shutil
        import tempfile

        from editor.core.worker import TarefaSalvamento

        mock_ws = MagicMock()
        tmp_dir = Path(tempfile.mkdtemp())
        try:
            mock_ws.processar_renomeacao_e_compilacao.return_value = (tmp_dir, [])

            caminho_db = tmp_dir / "croqui_teste"
            caminho_db.mkdir()

            tarefa = TarefaSalvamento(
                workspace=mock_ws,
                storage=None,
                caminho_db=caminho_db,
                croqui_data={
                    "id": "08",
                    "nome": "Croqui Teste",
                    "descricao": "Linha 1\n\nLinha 2",
                },
                novo_id="08",
                id_atual="08",
                undo_index=1,
            )
            tarefa.sucesso = MagicMock()
            tarefa.erro = MagicMock()

            tarefa.run()

            yaml_salvo = caminho_db / "croqui.yaml"
            assert yaml_salvo.exists()
            raw_bytes = yaml_salvo.read_bytes()
            assert b"\r\n" not in raw_bytes
            conteudo = raw_bytes.decode("utf-8")
            linhas = conteudo.splitlines()
            assert len(linhas) >= 2
            assert linhas[0].strip() == "# SPDX-License-Identifier: ODbL-1.0"
            assert linhas[1].strip() == "# Copyright (C) 2026 Aresta Climb Contributors"
            assert "id: '08'" in conteudo
            assert "descricao: |-\n  Linha 1\n\n  Linha 2" in conteudo
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_tarefa_salvamento_propaga_cache_md_e_corpos_brutos_para_deploy_em_ram(self):
        """Valida que TarefaSalvamento registra o contexto em RAM para o deploy e persiste markdowns e croqui.yaml."""
        import shutil
        import tempfile

        from editor.core.worker import TarefaSalvamento
        from scripts.deploy_generated import obter_contexto_memoria_deploy

        tmp_dir = Path(tempfile.mkdtemp())
        try:
            caminho_db = tmp_dir / "old_id"
            caminho_db.mkdir()
            caminho_renomeado = tmp_dir / "new_id"

            contextos_observados = []

            class WorkspaceFake:
                def processar_renomeacao_e_compilacao(self, novo_id, id_atual, storage):
                    ctx_antigo = obter_contexto_memoria_deploy(caminho_db)
                    ctx_novo = obter_contexto_memoria_deploy(caminho_renomeado)
                    contextos_observados.append((ctx_antigo, ctx_novo))
                    shutil.move(str(caminho_db), str(caminho_renomeado))
                    return (caminho_renomeado, [], False)

            tarefa = TarefaSalvamento(
                workspace=WorkspaceFake(),
                storage=None,
                caminho_db=caminho_db,
                croqui_data={"id": "new_id", "nome": "Croqui Novo"},
                novo_id="new_id",
                id_atual="old_id",
                undo_index=2,
                cache_md={"setor_a.md": ({"uid": "setr1234567890", "nome": "Setor A"}, "Corpo A")},
                corpos_brutos_md={"setor_a.md": "Corpo A\n"},
            )
            tarefa.sucesso = MagicMock()
            tarefa.erro = MagicMock()

            tarefa.run()

            assert len(contextos_observados) == 1
            ctx_antigo, ctx_novo = contextos_observados[0]
            assert ctx_antigo is not None
            assert ctx_antigo is ctx_novo
            assert (caminho_renomeado / "croqui.yaml").is_file()
            assert (caminho_renomeado / "setor_a.md").is_file()
            assert (
                (caminho_renomeado / "setor_a.md")
                .read_text(encoding="utf-8")
                .endswith("---\nCorpo A\n")
            )
            tarefa.sucesso.emit.assert_called_once_with(caminho_renomeado, [], True, 2, False)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    def test_tarefa_sincronizacao_pr_sucesso(self):
        """Testa que TarefaSincronizacaoPR emite sucesso ao mesclar alterações remotas."""
        from editor.core.servico_submissao import ResultadoSincronizacao, StatusSincronizacao
        from editor.core.worker import TarefaSincronizacaoPR

        mock_servico = MagicMock()
        res = ResultadoSincronizacao(
            status=StatusSincronizacao.MESCLADO,
            mensagem="Alterações remotas mescladas.",
            commit_merge="sha_merge_123",
        )
        mock_servico.sincronizar_pr_remota.return_value = res

        tarefa = TarefaSincronizacaoPR(
            servico_submissao=mock_servico,
            id_croqui="bau",
            nome_branch="edicao-bau-1234",
            caminho_database_croqui=Path("/fake/croqui"),
        )
        tarefa.sucesso = MagicMock()
        tarefa.conflito = MagicMock()
        tarefa.aviso = MagicMock()
        tarefa.erro = MagicMock()
        tarefa.progresso = MagicMock()

        tarefa.run()

        mock_servico.sincronizar_pr_remota.assert_called_once_with(
            id_croqui="bau",
            nome_branch="edicao-bau-1234",
            caminho_database_croqui=Path("/fake/croqui"),
            nome_remote="origin",
            sessao=None,
            commit_base_sha=None,
        )
        tarefa.sucesso.emit.assert_called_once_with(res)
        tarefa.conflito.emit.assert_not_called()
        tarefa.aviso.emit.assert_not_called()
        tarefa.erro.emit.assert_not_called()

    def test_tarefa_sincronizacao_pr_aviso_quando_atualizado(self):
        """Testa que TarefaSincronizacaoPR emite aviso se já estiver atualizado."""
        from editor.core.servico_submissao import ResultadoSincronizacao, StatusSincronizacao
        from editor.core.worker import TarefaSincronizacaoPR

        mock_servico = MagicMock()
        res = ResultadoSincronizacao(
            status=StatusSincronizacao.ATUALIZADO,
            mensagem="Já está atualizado.",
        )
        mock_servico.sincronizar_pr_remota.return_value = res

        tarefa = TarefaSincronizacaoPR(
            servico_submissao=mock_servico,
            id_croqui="bau",
            nome_branch="edicao-bau-1234",
            caminho_database_croqui=Path("/fake/croqui"),
        )
        tarefa.sucesso = MagicMock()
        tarefa.conflito = MagicMock()
        tarefa.aviso = MagicMock()
        tarefa.erro = MagicMock()

        tarefa.run()

        tarefa.aviso.emit.assert_called_once_with("Já está atualizado.")
        tarefa.sucesso.emit.assert_not_called()
        tarefa.conflito.emit.assert_not_called()
        tarefa.erro.emit.assert_not_called()

    def test_tarefa_sincronizacao_pr_conflito(self):
        """Testa que TarefaSincronizacaoPR emite conflito com os arquivos conflitantes."""
        from editor.core.servico_submissao import ResultadoSincronizacao, StatusSincronizacao
        from editor.core.worker import TarefaSincronizacaoPR

        mock_servico = MagicMock()
        res = ResultadoSincronizacao(
            status=StatusSincronizacao.CONFLITO,
            mensagem="Conflito detectado.",
            arquivos_conflito=["database/bau/croqui.yaml"],
        )
        mock_servico.sincronizar_pr_remota.return_value = res

        tarefa = TarefaSincronizacaoPR(
            servico_submissao=mock_servico,
            id_croqui="bau",
            nome_branch="edicao-bau-1234",
            caminho_database_croqui=Path("/fake/croqui"),
        )
        tarefa.sucesso = MagicMock()
        tarefa.conflito = MagicMock()
        tarefa.aviso = MagicMock()
        tarefa.erro = MagicMock()

        tarefa.run()

        tarefa.conflito.emit.assert_called_once_with(res)
        tarefa.sucesso.emit.assert_not_called()
        tarefa.aviso.emit.assert_not_called()
        tarefa.erro.emit.assert_not_called()

    def test_tarefa_sincronizacao_pr_erro_excecao(self):
        """Testa que TarefaSincronizacaoPR captura exceções e emite erro."""
        from editor.core.worker import TarefaSincronizacaoPR

        mock_servico = MagicMock()
        mock_servico.sincronizar_pr_remota.side_effect = RuntimeError("Erro de conexão de rede")

        tarefa = TarefaSincronizacaoPR(
            servico_submissao=mock_servico,
            id_croqui="bau",
            nome_branch="edicao-bau-1234",
            caminho_database_croqui=Path("/fake/croqui"),
        )
        tarefa.sucesso = MagicMock()
        tarefa.conflito = MagicMock()
        tarefa.aviso = MagicMock()
        tarefa.erro = MagicMock()

        tarefa.run()

        tarefa.erro.emit.assert_called_once()
        self.assertIn("Erro de conexão de rede", tarefa.erro.emit.call_args[0][0])
        tarefa.sucesso.emit.assert_not_called()
        tarefa.conflito.emit.assert_not_called()

    def test_tarefa_sincronizacao_pr_emite_schema_incompativel_e_repassa_commit_base_sha(self):
        """TarefaSincronizacaoPR emite schema_incompativel e repassa commit_base_sha ao serviço."""
        from editor.core.servico_submissao import StatusSincronizacao
        from editor.core.servico_submissao_fake import ServicoSubmissaoFake
        from editor.core.worker import TarefaSincronizacaoPR

        with tempfile.TemporaryDirectory() as tmpdir:
            raiz = Path(tmpdir)
            servico = ServicoSubmissaoFake(caminho_repo_base=raiz)
            servico.configurar_proxima_sincronizacao(
                StatusSincronizacao.SCHEMA_INCOMPATIVEL,
                mensagem="Migração 99 incompatível",
            )
            tarefa = TarefaSincronizacaoPR(
                servico_submissao=servico,
                id_croqui="bau",
                nome_branch="edicao-bau-1234",
                caminho_database_croqui=raiz / "db",
                commit_base_sha="a" * 40,
            )
            incompativeis = []
            tarefa.schema_incompativel.connect(incompativeis.append)
            tarefa.run()

            self.assertEqual(len(incompativeis), 1)
            self.assertEqual(incompativeis[0].status, StatusSincronizacao.SCHEMA_INCOMPATIVEL)
            self.assertEqual(servico.sincronizacoes_registradas[0]["commit_base_sha"], "a" * 40)

    def test_tarefa_publicacao_repassa_commit_base_sha_e_expoe_houve_auto_merge(self):
        """TarefaPublicacao repassa commit_base_sha e expõe houve_auto_merge e commit_base_sha_atualizado."""
        from editor.core.servico_submissao_fake import ServicoSubmissaoFake
        from editor.core.worker import TarefaPublicacao

        with tempfile.TemporaryDirectory() as tmpdir:
            raiz = Path(tmpdir)
            db = raiz / "db"
            db.mkdir()
            (db / "croqui.yaml").write_text("id: bau\n", encoding="utf-8")
            servico = ServicoSubmissaoFake(caminho_repo_base=raiz)
            servico.configurar_proximo_auto_merge(
                houve_auto_merge=True, commit_base_sha_atualizado="b" * 40
            )
            sessao = SessaoUsuario(
                email="a@a.com",
                nome_completo="Autor",
                jwt_supabase="jwt_ok",
                token_atualizacao="ref_ok",
            )
            tarefa = TarefaPublicacao(
                caminho_database_croqui=db,
                id_croqui="bau",
                dados_pr={"titulo": "T", "descricao": "D"},
                sessao=sessao,
                servico_submissao=servico,
                commit_base_sha="a" * 40,
            )
            sucessos = []
            tarefa.sucesso.connect(lambda u, b, o: sucessos.append((u, b, o)))
            tarefa.run()

            self.assertEqual(len(sucessos), 1)
            self.assertTrue(tarefa.houve_auto_merge)
            self.assertEqual(tarefa.commit_base_sha_atualizado, "b" * 40)
            self.assertEqual(servico.submissoes_registradas[0]["commit_base_sha"], "a" * 40)

    def test_tarefa_pre_verificacao_publicacao_fechada_aberta_e_erro_sentry(self):
        """TarefaPreVerificacaoPublicacao trata PR fechada, aberta e reporta falha de sync ao Sentry."""
        import os

        from editor.core.servico_submissao import StatusSincronizacao
        from editor.core.servico_submissao_fake import ServicoSubmissaoFake
        from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
        from editor.core.telemetria_fake import TransporteSentryFake
        from editor.core.worker import TarefaPreVerificacaoPublicacao

        with tempfile.TemporaryDirectory() as tmpdir:
            raiz = Path(tmpdir)
            servico = ServicoSubmissaoFake(caminho_repo_base=raiz)

            # 1. PR fechada -> não chama sincronizar_pr_remota
            res_fechada = []
            t_fechada = TarefaPreVerificacaoPublicacao(
                verificador_pr_aberta=lambda _u: False,
                servico_submissao=servico,
                id_croqui="bau",
                pr_branch="edicao-bau-1",
                pr_url="https://github.com/aresta-climb/aresta_db/pull/1",
                caminho_database_croqui=raiz / "db",
            )
            t_fechada.concluido.connect(res_fechada.append)
            t_fechada.run()
            self.assertEqual(len(res_fechada), 1)
            self.assertFalse(res_fechada[0].pr_aberto)
            self.assertEqual(servico.sincronizacoes_registradas, [])

            # 2. PR aberta -> sincroniza e retorna resultado_sync
            servico.configurar_proxima_sincronizacao(StatusSincronizacao.MESCLADO)
            res_aberta = []
            t_aberta = TarefaPreVerificacaoPublicacao(
                verificador_pr_aberta=lambda _u: True,
                servico_submissao=servico,
                id_croqui="bau",
                pr_branch="edicao-bau-1",
                pr_url="https://github.com/aresta-climb/aresta_db/pull/1",
                caminho_database_croqui=raiz / "db",
                commit_base_sha="c" * 40,
            )
            t_aberta.concluido.connect(res_aberta.append)
            t_aberta.run()
            self.assertTrue(res_aberta[0].pr_aberto)
            self.assertEqual(res_aberta[0].resultado_sync.status, StatusSincronizacao.MESCLADO)
            self.assertEqual(servico.sincronizacoes_registradas[0]["commit_base_sha"], "c" * 40)

            # 3. Falha na sincronização -> captura no Sentry e emite erro
            servico.configurar_falha_proxima_chamada("Falha remota simulada")
            erros = []
            antigo = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
            transporte = TransporteSentryFake()
            inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte)
            try:
                t_err = TarefaPreVerificacaoPublicacao(
                    verificador_pr_aberta=lambda _u: True,
                    servico_submissao=servico,
                    id_croqui="bau",
                    pr_branch="edicao-bau-1",
                    pr_url="",
                    caminho_database_croqui=raiz / "db",
                )
                t_err.erro.connect(erros.append)
                t_err.run()
            finally:
                encerrar_telemetria(timeout=0.5)
                if antigo is None:
                    os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
                else:
                    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = antigo

            self.assertEqual(erros, ["Falha remota simulada"])
            self.assertTrue(
                any(
                    e.get("tags", {}).get("etapa_falha") == "pre_verificacao_publicacao"
                    for e in transporte.eventos
                )
            )

    def test_tarefa_resolucao_conflito_pr_sucesso_e_erro_sentry(self):
        """TarefaResolucaoConflitoPR executa resolver_conflito_pr em background e reporta erros ao Sentry."""
        import os

        from editor.core.servico_submissao import StatusSincronizacao
        from editor.core.servico_submissao_fake import ServicoSubmissaoFake
        from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
        from editor.core.telemetria_fake import TransporteSentryFake
        from editor.core.worker import TarefaResolucaoConflitoPR

        with tempfile.TemporaryDirectory() as tmpdir:
            raiz = Path(tmpdir)
            servico = ServicoSubmissaoFake(caminho_repo_base=raiz)
            sucessos = []
            t_ok = TarefaResolucaoConflitoPR(
                servico_submissao=servico,
                id_croqui="bau",
                nome_branch="edicao-bau-1",
                caminho_database_croqui=raiz / "db",
                manter_local=True,
                commit_base_sha="d" * 40,
            )
            t_ok.sucesso.connect(sucessos.append)
            t_ok.run()
            self.assertEqual(len(sucessos), 1)
            self.assertEqual(sucessos[0].status, StatusSincronizacao.MESCLADO)
            self.assertEqual(servico.conflitos_resolvidos, [("bau", "edicao-bau-1", True)])

            # Falha na resolução
            servico.configurar_falha_proxima_chamada("Erro ao mesclar")
            erros = []
            antigo = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
            transporte = TransporteSentryFake()
            inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte)
            try:
                t_err = TarefaResolucaoConflitoPR(
                    servico_submissao=servico,
                    id_croqui="bau",
                    nome_branch="edicao-bau-1",
                    caminho_database_croqui=raiz / "db",
                    manter_local=False,
                )
                t_err.erro.connect(erros.append)
                t_err.run()
            finally:
                encerrar_telemetria(timeout=0.5)
                if antigo is None:
                    os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
                else:
                    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = antigo
            self.assertEqual(erros, ["Erro ao mesclar"])
            self.assertTrue(
                any(
                    e.get("tags", {}).get("etapa_falha") == "tarefa_resolucao_conflito_pr"
                    for e in transporte.eventos
                )
            )

    def test_tarefa_inicializacao_aceita_dependencias_injetadas_no_construtor(self):
        """Valida que TarefaInicializacao aceita storage, gerenciador_sessao, cliente_auth, servico_loja e sincronizador_git injetados."""
        from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao

        class _StorageInjetado:
            def __init__(self, raiz: Path) -> None:
                self.raiz = raiz
                self.inicializado = False

            def inicializar_diretorios(self) -> None:
                self.inicializado = True
                (self.raiz / "aresta_db").mkdir(parents=True, exist_ok=True)
                (self.raiz / "aresta_db" / "README.md").write_text("ok", encoding="utf-8")

            def obter_caminho_base_repo(self) -> Path:
                return self.raiz / "aresta_db"

        class _SessaoInjetada:
            def inicializar_cofre(self) -> bool:
                return True

            def obter_sessao(self) -> SessaoUsuario:
                return SessaoUsuario(
                    email="caos@arestaclimb.com",
                    nome_completo="Robô Caótico",
                    jwt_supabase="jwt_caos",
                    token_atualizacao="refresh_caos",
                )

        class _AuthInjetado:
            def __init__(self) -> None:
                self.tokens_validados: list[str] = []

            def obter_usuario_atual(self, jwt: str) -> dict:
                self.tokens_validados.append(jwt)
                return {"email": "caos@arestaclimb.com"}

        class _LojaInjetada:
            def verificar_atualizacoes_disponiveis(self) -> ResultadoAtualizacao:
                return ResultadoAtualizacao(status=StatusAtualizacao.NAO_APLICAVEL)

        class _SyncInjetado:
            def __init__(self) -> None:
                self.remotes_configurados = False
                self.fetch_executado = False
                self.base_garantida = False

            def obter_sha_main_se_compativel(self, versao_editor: int) -> str | None:
                _ = versao_editor
                return "sha_anterior"

            def configurar_remotes(self) -> None:
                self.remotes_configurados = True

            def fazer_fetch(self, progresso_callback=None) -> None:
                self.fetch_executado = True
                if progresso_callback:
                    progresso_callback(100)

            def garantir_base_compativel(
                self,
                versao_editor: int,
                *,
                sha_anterior_compativel=None,
                cliente_commits_github=None,
                usar_origin: bool = True,
            ):
                _ = (sha_anterior_compativel, cliente_commits_github, usar_origin)
                self.base_garantida = True
                from editor.core.sync import ResultadoCompatibilidadeBase

                return ResultadoCompatibilidadeBase(
                    compativel=True,
                    origem="main",
                    versao_editor=versao_editor,
                    versao_repo=versao_editor,
                    commit_sha="sha_main",
                )

        storage = _StorageInjetado(self.caminho_fake_db)
        sessao_mgr = _SessaoInjetada()
        auth_cli = _AuthInjetado()
        loja = _LojaInjetada()
        sync_git = _SyncInjetado()

        tarefa = TarefaInicializacao(
            id_cliente="cli_caos",
            storage=storage,  # type: ignore[arg-type]
            gerenciador_sessao=sessao_mgr,  # type: ignore[arg-type]
            cliente_auth=auth_cli,  # type: ignore[arg-type]
            servico_loja=loja,  # type: ignore[arg-type]
            sincronizador_git=sync_git,  # type: ignore[arg-type]
            intervalo_espera_cofre=0.0,
        )
        sucesso_emitido: list[bool] = []
        tarefa.sucesso.connect(lambda: sucesso_emitido.append(True))
        tarefa.run()

        self.assertTrue(storage.inicializado)
        self.assertEqual(auth_cli.tokens_validados, ["jwt_caos"])
        self.assertTrue(sync_git.remotes_configurados)
        self.assertTrue(sync_git.fetch_executado)
        self.assertTrue(sync_git.base_garantida)
        self.assertEqual(sucesso_emitido, [True])

    def test_tarefa_inicializacao_modo_local_sem_sincronizar_git_valida_sessao_e_renova_token(self):
        """Valida que sincronizar_git=False autentica/renova sessão no Supabase sem acionar loja nem sync Git."""
        from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
        from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake

        class _StorageLocal:
            def __init__(self, raiz: Path) -> None:
                self.raiz = raiz
                self.inicializado = False

            def inicializar_diretorios(self) -> None:
                self.inicializado = True

            def obter_caminho_base_repo(self) -> Path:
                raise AssertionError(
                    "Não deve consultar repositório base quando sincronizar_git=False"
                )

        class _LojaProibida:
            def verificar_atualizacoes_disponiveis(self):
                raise AssertionError("Não deve verificar loja quando sincronizar_git=False")

        sessao_expirada = SessaoUsuario(
            email="local@arestaclimb.com",
            nome_completo="Autor Local",
            jwt_supabase="jwt_antigo_expirado",
            token_atualizacao="refresh_valido_local",
        )
        gerenciador_sessao = GerenciadorSessaoFake(sessao_inicial=sessao_expirada)
        cliente_auth = ClienteAuthSupabaseFake()
        cliente_auth.usuarios_por_jwt["jwt_antigo_expirado"] = {"email": "local@arestaclimb.com"}
        cliente_auth.jwt_por_refresh["refresh_valido_local"] = "jwt_antigo_expirado"
        cliente_auth.configurar_falha_proxima_chamada("JWT expirado", codigo_status=401)

        storage = _StorageLocal(self.caminho_fake_db)
        tarefa = TarefaInicializacao(
            storage=storage,  # type: ignore[arg-type]
            gerenciador_sessao=gerenciador_sessao,
            cliente_auth=cliente_auth,
            servico_loja=_LojaProibida(),  # type: ignore[arg-type]
            intervalo_espera_cofre=0.0,
            sincronizar_git=False,
        )

        sucesso_emitido: list[bool] = []
        tarefa.sucesso.connect(lambda: sucesso_emitido.append(True))
        tarefa.run()

        self.assertTrue(storage.inicializado)
        self.assertEqual(sucesso_emitido, [True])
        self.assertIsNotNone(tarefa.sessao_usuario)
        assert tarefa.sessao_usuario is not None
        self.assertEqual(tarefa.sessao_usuario.jwt_supabase, "jwt_fake_1")
        sessao_salva = gerenciador_sessao.obter_sessao()
        assert sessao_salva is not None
        self.assertEqual(sessao_salva.jwt_supabase, "jwt_fake_1")

    def test_tarefa_inicializacao_modo_local_solicita_login_quando_renovacao_falha(self):
        """Valida que quando validação e renovação falham no modo local, solicita login na UI e conclui após autenticar."""
        from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
        from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake

        class _StorageSimples:
            def inicializar_diretorios(self) -> None:
                pass

        sessao_invalida = SessaoUsuario(
            email="invalido@arestaclimb.com",
            nome_completo="Invalido",
            jwt_supabase="jwt_invalido",
            token_atualizacao="refresh_invalido",
        )
        gerenciador_sessao = GerenciadorSessaoFake(sessao_inicial=sessao_invalida)
        cliente_auth = ClienteAuthSupabaseFake()

        nova_sessao = SessaoUsuario(
            email="novo@arestaclimb.com",
            nome_completo="Novo Escalador",
            jwt_supabase="jwt_novo_login",
            token_atualizacao="refresh_novo_login",
        )

        tarefa = TarefaInicializacao(
            storage=_StorageSimples(),  # type: ignore[arg-type]
            gerenciador_sessao=gerenciador_sessao,
            cliente_auth=cliente_auth,
            intervalo_espera_cofre=0.0,
            sincronizar_git=False,
        )
        tarefa.solicitar_login_ui.connect(lambda: tarefa.definir_sessao_concluida(nova_sessao))

        sucesso_emitido: list[bool] = []
        tarefa.sucesso.connect(lambda: sucesso_emitido.append(True))
        tarefa.run()

        self.assertEqual(sucesso_emitido, [True])
        self.assertEqual(tarefa.sessao_usuario, nova_sessao)

    def test_tarefa_publicacao_falha_explicitamente_sem_sessao_autenticada(self):
        """Dado nenhuma sessão autenticada válida, quando TarefaPublicacao executa, então falha explicitamente sem criar sessão anônima."""
        from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
        from editor.core.servico_submissao_fake import ServicoSubmissaoFake

        servico_fake = ServicoSubmissaoFake(caminho_repo_base=Path(self.tmp_dir_obj.name))
        erros: list[str] = []
        sucessos: list[tuple[str, str, str]] = []

        tarefa = TarefaPublicacao(
            sessao=None,
            gerenciador_sessao=GerenciadorSessaoFake(sessao_inicial=None),
            caminho_database_croqui=self.caminho_fake_db,
            id_croqui="teste",
            servico_submissao=servico_fake,
        )
        tarefa.erro.connect(erros.append)
        tarefa.sucesso.connect(lambda u, b, o: sucessos.append((u, b, o)))
        tarefa.run()

        self.assertIsNone(tarefa.sessao)
        self.assertEqual(len(erros), 1)
        self.assertIn("Autenticação necessária", erros[0])
        self.assertEqual(sucessos, [])
        self.assertEqual(servico_fake.submissoes_registradas, [])

        # Também falha quando a sessão existe mas não possui jwt_supabase preenchido
        erros_sem_jwt: list[str] = []
        sessao_sem_jwt = SessaoUsuario(
            email="dev@arestaclimb.com",
            nome_completo="Dev",
            jwt_supabase="",
            token_atualizacao="",
        )
        tarefa_sem_jwt = TarefaPublicacao(
            sessao=sessao_sem_jwt,
            caminho_database_croqui=self.caminho_fake_db,
            id_croqui="teste",
            servico_submissao=servico_fake,
        )
        tarefa_sem_jwt.erro.connect(erros_sem_jwt.append)
        tarefa_sem_jwt.run()
        self.assertEqual(len(erros_sem_jwt), 1)
        self.assertIn("Autenticação necessária", erros_sem_jwt[0])

    def test_tarefa_publicacao_callback_progresso_e_validacao_caminho_ausente(self):
        """Valida emissão de erro quando caminho_database_croqui é None e repasse do callback_progresso."""
        from editor.core.servico_submissao_fake import ServicoSubmissaoFake

        sessao = SessaoUsuario(
            email="dev@arestaclimb.com",
            nome_completo="Dev Aresta",
            jwt_supabase="jwt_valido",
            token_atualizacao="ref_valido",
        )
        erros: list[str] = []
        tarefa_sem_caminho = TarefaPublicacao(
            sessao=sessao,
            caminho_database_croqui=None,
            id_croqui="teste",
        )
        tarefa_sem_caminho.erro.connect(erros.append)
        tarefa_sem_caminho.run()
        self.assertEqual(len(erros), 1)
        self.assertIn("Caminho do banco de dados", erros[0])

        (self.caminho_fake_db / "croqui.yaml").write_text("id: teste\n", encoding="utf-8")
        servico_fake = ServicoSubmissaoFake(caminho_repo_base=Path(self.tmp_dir_obj.name) / "repo")
        progressos: list[tuple[int, str]] = []
        tarefa_prog = TarefaPublicacao(
            sessao=sessao,
            caminho_database_croqui=self.caminho_fake_db,
            id_croqui="teste",
            servico_submissao=servico_fake,
        )
        tarefa_prog.progresso.connect(lambda p: progressos.append((p, "")))
        tarefa_prog.status.connect(lambda s: progressos.append((-1, s)))
        tarefa_prog.run()
        self.assertIn((50, ""), progressos)
        self.assertIn((-1, "Verificando arquivos modificados..."), progressos)

    def test_tarefa_inicializacao_pre_carrega_pacote_croqui_local_e_tarefa_carregamento(self):
        """Valida pré-carregamento em background na TarefaInicializacao (modo CLI) e TarefaCarregamentoCroqui."""
        from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
        from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
        from editor.core.storage import GerenciadorCaminhos
        from editor.core.worker import TarefaCarregamentoCroqui
        from scripts.gerenciar_uids_lib import gerar_uid
        from scripts.migrador import obter_ultima_versao_migracao

        pasta_repo = Path(self.tmp_dir_obj.name) / "aresta_db"
        pasta_croqui = pasta_repo / "database" / "br_mg_local"
        pasta_croqui.mkdir(parents=True, exist_ok=True)
        (pasta_croqui / "croqui.yaml").write_text(
            f"id: br_mg_local\nuid: {gerar_uid()}\nnome: Local CLI\nultima_migracao: {obter_ultima_versao_migracao()}\n",
            encoding="utf-8",
        )

        sessao = SessaoUsuario(
            email="cli@arestaclimb.com",
            nome_completo="Dev CLI",
            jwt_supabase="jwt_cli",
            token_atualizacao="ref_cli",
        )
        ger_sessao = GerenciadorSessaoFake(sessao_inicial=sessao)
        cli_auth = ClienteAuthSupabaseFake()
        cli_auth.usuarios_por_jwt["jwt_cli"] = {"email": sessao.email}
        storage = GerenciadorCaminhos(diretorio_base=Path(self.tmp_dir_obj.name) / "dados_app")

        tarefa_init = TarefaInicializacao(
            storage=storage,
            gerenciador_sessao=ger_sessao,
            cliente_auth=cli_auth,
            intervalo_espera_cofre=0.0,
            sincronizar_git=False,
            caminho_croqui_local=pasta_croqui,
        )
        mensagens_status: list[str] = []
        tarefa_init.status.connect(mensagens_status.append)
        tarefa_init.run()

        self.assertIsNotNone(tarefa_init.pacote_croqui_inicial)
        assert tarefa_init.pacote_croqui_inicial is not None
        self.assertEqual(tarefa_init.pacote_croqui_inicial.croqui_data["nome"], "Local CLI")
        self.assertTrue(any("Carregando dados do croqui" in m for m in mensagens_status))

        # TarefaCarregamentoCroqui: sucesso, propagação de flags e erro determinístico
        from editor.core.flags_experimentais import FlagsExperimentais

        pacotes: list[object] = []
        tarefa_carga = TarefaCarregamentoCroqui(
            pasta_croqui,
            obter_commit_sha=lambda: "sha_teste",
            flags_experimentais=FlagsExperimentais(navegacao=True),
        )
        tarefa_carga.sucesso.connect(pacotes.append)
        tarefa_carga.run()
        self.assertEqual(len(pacotes), 1)
        ids_carga = {
            t.id_tarefa
            for e in pacotes[0].resultado_qualidade_inicial.etapas  # type: ignore[attr-defined]
            for t in e.tarefas
        }
        self.assertIn("etapa2_coordenadas_setores", ids_carga)
        self.assertNotIn("etapa2_traducoes_croqui", ids_carga)

        # TarefaInicializacao também propaga flags_experimentais para o carregamento inicial
        ids_init_padrao = {
            t.id_tarefa
            for e in tarefa_init.pacote_croqui_inicial.resultado_qualidade_inicial.etapas
            for t in e.tarefas
        }
        self.assertNotIn("etapa2_coordenadas_setores", ids_init_padrao)
        self.assertNotIn("etapa2_traducoes_croqui", ids_init_padrao)

        erros_carga: list[str] = []

        def _falhar_sha() -> str:
            raise RuntimeError("Falha git determinística")

        tarefa_erro = TarefaCarregamentoCroqui(pasta_croqui, obter_commit_sha=_falhar_sha)
        tarefa_erro.erro.connect(erros_carga.append)
        tarefa_erro.run()
        self.assertEqual(len(erros_carga), 1)
        self.assertIn("Falha git determinística", erros_carga[0])

    def test_tarefa_salvamento_reporta_erro_interno_compilacao_e_ignora_validacao_no_sentry(self):
        """Valida que TarefaSalvamento envia bug interno ao Sentry mas silencia ErroValidacaoCompilacao."""
        import os

        from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
        from editor.core.telemetria_fake import TransporteSentryFake
        from editor.core.worker import TarefaSalvamento
        from scripts.deploy_generated import ErroValidacaoCompilacao

        class WorkspaceErroFake:
            def __init__(self, erro_para_lancar: Exception) -> None:
                self._erro = erro_para_lancar

            def processar_renomeacao_e_compilacao(self, novo_id, id_atual, storage):
                raise self._erro

        transporte = TransporteSentryFake()
        anterior = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
        os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
        self.assertTrue(
            inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte)
        )
        try:
            # 1. Erro genuíno de validação -> NÃO envia evento ao Sentry
            tarefa_val = TarefaSalvamento(
                workspace=WorkspaceErroFake(ErroValidacaoCompilacao("PNG proibido")),
                storage=None,
                caminho_db=self.caminho_fake_db,
                croqui_data={"id": "teste", "nome": "Teste"},
                novo_id="teste",
                id_atual="teste",
                undo_index=1,
            )
            tarefa_val.run()
            self.assertEqual(len(transporte.eventos), 0)

            # 2. RuntimeError interno com mensagem semelhante -> ENVIA evento ao Sentry
            tarefa_bug = TarefaSalvamento(
                workspace=WorkspaceErroFake(
                    RuntimeError("Erro durante a compilação do croqui: KeyError interno")
                ),
                storage=None,
                caminho_db=self.caminho_fake_db,
                croqui_data={"id": "teste", "nome": "Teste"},
                novo_id="teste",
                id_atual="teste",
                undo_index=1,
            )
            tarefa_bug.run()
            self.assertEqual(len(transporte.eventos), 1)
        finally:
            encerrar_telemetria(timeout=0.5)
            if anterior is None:
                os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
            else:
                os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior

    def test_tarefa_inicializacao_garante_base_compativel_via_tag_schema_com_repo_real(self):
        """Com repo remoto bare em v11 + tag schema-v10 e editor v10, posiciona base_repo em v10."""
        import pygit2

        from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
        from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
        from editor.core.storage import GerenciadorCaminhos
        from editor.core.sync import GerenciadorSincronizacao
        from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao

        raiz = self.caminho_fake_db
        remoto_bare = raiz / "remoto.git"
        pygit2.init_repository(str(remoto_bare), bare=True)
        staging = raiz / "staging"
        repo_st = pygit2.init_repository(str(staging), initial_head="main")
        repo_st.remotes.create("origin", str(remoto_bare))

        autor = pygit2.Signature("Bot", "bot@aresta.local")
        (staging / "migracoes").mkdir()
        (staging / "migracoes" / "0010_a.py").write_text("def migrar(p): pass\n", encoding="utf-8")
        repo_st.index.add_all()
        repo_st.index.write()
        oid_v10 = repo_st.create_commit(
            "refs/heads/main", autor, autor, "v10", repo_st.index.write_tree(), []
        )
        repo_st.create_tag(
            "schema-v10", oid_v10, pygit2.enums.ObjectType.COMMIT, autor, "schema v10"
        )
        (staging / "migracoes" / "0011_b.py").write_text("def migrar(p): pass\n", encoding="utf-8")
        repo_st.index.add_all()
        repo_st.index.write()
        repo_st.create_commit(
            "refs/heads/main", autor, autor, "v11", repo_st.index.write_tree(), [oid_v10]
        )
        repo_st.remotes["origin"].push(
            ["refs/heads/main:refs/heads/main", "refs/tags/schema-v10:refs/tags/schema-v10"]
        )

        storage = GerenciadorCaminhos()
        storage.obter_diretorio_base = lambda: raiz / "app_data"  # type: ignore[method-assign]
        storage.inicializar_diretorios()

        sessao = SessaoUsuario(
            email="autor@arestaclimb.com",
            nome_completo="Autor Real",
            jwt_supabase="jwt_ok",
            token_atualizacao="ref_ok",
        )
        auth_fake = ClienteAuthSupabaseFake()
        auth_fake.usuarios_por_jwt["jwt_ok"] = {"email": sessao.email}
        sessao_fake = GerenciadorSessaoFake(sessao_inicial=sessao)

        class _LojaFake:
            def verificar_atualizacoes_disponiveis(self) -> ResultadoAtualizacao:
                return ResultadoAtualizacao(status=StatusAtualizacao.NAO_APLICAVEL)

        sync_real = GerenciadorSincronizacao(
            storage.obter_caminho_base_repo(),
            url_upstream=str(remoto_bare),
        )
        tarefa = TarefaInicializacao(
            storage=storage,
            gerenciador_sessao=sessao_fake,
            cliente_auth=auth_fake,
            servico_loja=_LojaFake(),  # type: ignore[arg-type]
            sincronizador_git=sync_real,
            intervalo_espera_cofre=0.0,
            pre_aquecer_modulos=False,
            versao_schema_editor=10,
        )
        sucesso: list[bool] = []
        tarefa.sucesso.connect(lambda: sucesso.append(True))
        tarefa.run()

        self.assertEqual(sucesso, [True])
        self.assertIsNotNone(tarefa.resultado_compatibilidade_base)
        assert tarefa.resultado_compatibilidade_base is not None
        self.assertTrue(tarefa.resultado_compatibilidade_base.compativel)
        self.assertEqual(tarefa.resultado_compatibilidade_base.origem, "tag_schema")
        self.assertEqual(tarefa.resultado_compatibilidade_base.commit_sha, str(oid_v10))
        import gc

        repo_st.free()
        del repo_st
        gc.collect()

    def test_telemetria_diferenciada_schema_incompativel_modo_local_vs_experimental(self):
        """Modo Local não reporta ErroSchemaIncompativel ao Sentry; ExperimentalWorkspace reporta."""
        import os

        from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
        from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
        from editor.core.storage import GerenciadorCaminhos
        from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
        from editor.core.telemetria_fake import TransporteSentryFake
        from editor.core.worker import TarefaCarregamentoCroqui
        from scripts.migrador import obter_ultima_versao_migracao

        versao_futura = obter_ultima_versao_migracao() + 5
        pasta_croqui = self.caminho_fake_db / "database" / "croqui_futuro"
        pasta_croqui.mkdir(parents=True)
        (pasta_croqui / "croqui.yaml").write_text(
            f"id: croqui_futuro\nnome: Futuro\nultima_migracao: {versao_futura}\n",
            encoding="utf-8",
        )

        storage = GerenciadorCaminhos()
        storage.obter_diretorio_base = lambda: self.caminho_fake_db / "app_local"  # type: ignore[method-assign]
        storage.inicializar_diretorios()
        sessao = SessaoUsuario(
            email="dev@arestaclimb.com",
            nome_completo="Dev",
            jwt_supabase="jwt_dev",
            token_atualizacao="ref_dev",
        )
        auth_fake = ClienteAuthSupabaseFake()
        auth_fake.usuarios_por_jwt["jwt_dev"] = {"email": sessao.email}
        sessao_fake = GerenciadorSessaoFake(sessao_inicial=sessao)

        transporte = TransporteSentryFake()
        anterior = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
        os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
        self.assertTrue(
            inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte)
        )
        try:
            # 1. Modo Local -> emite sinal dedicado schema_incompativel, ZERO eventos no Sentry
            erros_local: list[str] = []
            erros_genericos: list[str] = []
            tarefa_local = TarefaInicializacao(
                storage=storage,
                gerenciador_sessao=sessao_fake,
                cliente_auth=auth_fake,
                sincronizar_git=False,
                intervalo_espera_cofre=0.0,
                pre_aquecer_modulos=False,
                caminho_croqui_local=pasta_croqui,
            )
            tarefa_local.schema_incompativel.connect(erros_local.append)
            tarefa_local.erro.connect(erros_genericos.append)
            tarefa_local.run()
            self.assertEqual(len(erros_local), 1)
            self.assertEqual(erros_genericos, [])
            self.assertIn("Atualize", erros_local[0])
            self.assertEqual(len(transporte.eventos), 0)

            # 2. ExperimentalWorkspace (TarefaCarregamentoCroqui) -> reporta ao Sentry + emite erro
            erros_exp: list[str] = []
            tarefa_exp = TarefaCarregamentoCroqui(pasta_croqui)
            tarefa_exp.erro.connect(erros_exp.append)
            tarefa_exp.run()
            self.assertEqual(len(erros_exp), 1)
            self.assertIn("Atualize", erros_exp[0])
            self.assertEqual(len(transporte.eventos), 1)
            self.assertEqual(
                transporte.eventos[0].get("tags", {}).get("etapa_falha"),
                "schema_incompativel_experimental",
            )
        finally:
            encerrar_telemetria(timeout=0.5)
            if anterior is None:
                os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
            else:
                os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior

    def test_tarefa_inicializacao_offline_real_em_tmp_path_preserva_base_compativel(self):
        """Com repositório Git real e remoto inacessível, TarefaInicializacao valida base local em modo offline."""
        import gc

        import pygit2

        from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
        from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
        from editor.core.storage import GerenciadorCaminhos
        from editor.core.sync import GerenciadorSincronizacao
        from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao

        storage = GerenciadorCaminhos()
        storage.obter_diretorio_base = lambda: self.caminho_fake_db / "app_offline_real"  # type: ignore[method-assign]
        storage.inicializar_diretorios()
        base_repo = storage.obter_caminho_base_repo()

        # Prepara repo Git local real na migração 10 apontando para um remoto inexistente (força ErroSincronizacaoGit)
        repo = pygit2.init_repository(str(base_repo), initial_head="main")
        (base_repo / "migracoes").mkdir(parents=True, exist_ok=True)
        (base_repo / "migracoes" / "0010_ok.py").write_text(
            "def migrar(p): pass\n", encoding="utf-8"
        )
        repo.index.add_all()
        repo.index.write()
        autor = pygit2.Signature("Autor", "autor@aresta.local")
        oid_v10 = repo.create_commit(
            "refs/heads/main", autor, autor, "base v10", repo.index.write_tree(), []
        )
        repo.set_head("refs/heads/main")
        repo.remotes.create("origin", str(self.caminho_fake_db / "remoto_inexistente.git"))
        repo.free()
        del repo
        gc.collect()

        sessao = SessaoUsuario(
            email="autor@arestaclimb.com",
            nome_completo="Autor Offline",
            jwt_supabase="jwt_ok",
            token_atualizacao="ref_ok",
        )
        auth_fake = ClienteAuthSupabaseFake()
        auth_fake.usuarios_por_jwt["jwt_ok"] = {"email": sessao.email}
        sessao_fake = GerenciadorSessaoFake(sessao_inicial=sessao)

        class _LojaFake:
            def verificar_atualizacoes_disponiveis(self) -> ResultadoAtualizacao:
                return ResultadoAtualizacao(status=StatusAtualizacao.NAO_APLICAVEL)

        sync_real = GerenciadorSincronizacao(
            base_repo, url_upstream=str(self.caminho_fake_db / "remoto_inexistente.git")
        )
        tarefa = TarefaInicializacao(
            storage=storage,
            gerenciador_sessao=sessao_fake,
            cliente_auth=auth_fake,
            servico_loja=_LojaFake(),  # type: ignore[arg-type]
            sincronizador_git=sync_real,
            intervalo_espera_cofre=0.0,
            pre_aquecer_modulos=False,
            versao_schema_editor=10,
        )
        sucessos: list[bool] = []
        status_msgs: list[str] = []
        tarefa.sucesso.connect(lambda: sucessos.append(True))
        tarefa.status.connect(status_msgs.append)
        tarefa.run()

        self.assertEqual(sucessos, [True])
        self.assertTrue(any("offline" in m.lower() for m in status_msgs))
        assert tarefa.resultado_compatibilidade_base is not None
        self.assertTrue(tarefa.resultado_compatibilidade_base.compativel)
        self.assertEqual(tarefa.resultado_compatibilidade_base.commit_sha, str(oid_v10))


if __name__ == "__main__":
    unittest.main()
