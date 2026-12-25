# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMainWindow, QStackedWidget, QToolBar

from editor.legacy_views.area_principal import (
    JanelaPrincipal,
    PaginaBetas,
    PaginaDados,
    PaginaHistorico,
    PaginaImagens,
    PaginaMapas,
    PaginaNavegacao,
    PaginaPainel,
)


def test_paginas_especializadas_nao_alocam_label_placeholder(qtbot):
    """Garante que páginas especializadas não criam labels descartados com deleteLater."""
    p_painel = PaginaPainel()
    qtbot.addWidget(p_painel)
    assert not hasattr(p_painel, "label") or p_painel.label is None

    p_dados = PaginaDados()
    qtbot.addWidget(p_dados)
    assert not hasattr(p_dados, "label") or p_dados.label is None

    p_imagens = PaginaImagens()
    qtbot.addWidget(p_imagens)
    assert not hasattr(p_imagens, "label") or p_imagens.label is None

    p_mapas = PaginaMapas()
    qtbot.addWidget(p_mapas)
    assert not hasattr(p_mapas, "label") or p_mapas.label is None

    p_nav = PaginaNavegacao()
    qtbot.addWidget(p_nav)
    assert not hasattr(p_nav, "label") or p_nav.label is None
    assert p_nav.editor is None

    p_betas = PaginaBetas()
    qtbot.addWidget(p_betas)
    assert not hasattr(p_betas, "label") or p_betas.label is None

    p_historico = PaginaHistorico()
    qtbot.addWidget(p_historico)
    assert hasattr(p_historico, "label") and p_historico.label is not None


@pytest.fixture
def criar_janela(qtbot):
    """Factory fixture que instancia JanelaPrincipal e garante o close() de todas no teardown."""
    janelas = []

    def _criar(**kwargs):
        janela = JanelaPrincipal(**kwargs)
        qtbot.addWidget(janela)
        janelas.append(janela)
        return janela

    yield _criar
    for j in janelas:
        try:
            j.close()
        except Exception:
            pass


@pytest.fixture
def janela_principal(criar_janela):
    """Fixture que fornece uma JanelaPrincipal padrão com teardown garantido."""
    return criar_janela()


def test_janela_principal_usa_icones_qtawesome(criar_janela):
    with patch("editor.views.estilo.Icones.obter") as mock_obter:
        mock_obter.return_value = QIcon()
        janela = criar_janela()

        # Coleta os nomes de ícones solicitados ao helper
        nomes_solicitados = [chamada.args[0] for chamada in mock_obter.call_args_list]

        # Verifica se as principais ações solicitaram ícones ao helper
        acoes_obrigatorias = ["novo", "salvar", "publicar", "dados", "imagens", "mapas"]
        for acao in acoes_obrigatorias:
            assert acao in nomes_solicitados, (
                f"Ícone para '{acao}' não foi solicitado ao helper Icones"
            )


def test_janela_principal_e_uma_main_window(janela_principal):
    assert isinstance(janela_principal, QMainWindow)


def test_janela_principal_tem_areas_obrigatorias(janela_principal):
    janela = janela_principal

    # Verifica Toolbar Superior
    toolbar_superior = janela.findChild(QToolBar, "toolbar_superior")
    assert toolbar_superior is not None
    assert janela.toolBarArea(toolbar_superior) == Qt.ToolBarArea.TopToolBarArea

    # Verifica Toolbar Lateral
    toolbar_lateral = janela.findChild(QToolBar, "toolbar_lateral")
    assert toolbar_lateral is not None
    assert janela.toolBarArea(toolbar_lateral) == Qt.ToolBarArea.LeftToolBarArea

    # Verifica Widget Central (Stacked)
    widget_central = janela.findChild(QStackedWidget)
    assert widget_central is not None


def test_janela_principal_exibe_pagina_painel_inicialmente(janela_principal):
    janela = janela_principal

    stack = janela.findChild(QStackedWidget)
    assert isinstance(stack.currentWidget(), PaginaPainel)


def test_toolbar_superior_tem_acoes_globais(janela_principal):
    janela = janela_principal

    toolbar = janela.findChild(QToolBar, "toolbar_superior")
    acoes = toolbar.actions()
    textos_acoes = [a.toolTip() for a in acoes]  # Usando tooltip para identificar ações com ícone

    assert "Abrir Novo" in textos_acoes
    assert "Salvar" in textos_acoes
    assert "Desfazer" in textos_acoes
    assert "Refazer" in textos_acoes
    assert "Exportar .croqui" not in textos_acoes
    assert "Conectar com celular..." in textos_acoes
    assert "Enviar proposta de mudança no croqui" in textos_acoes


def test_toolbar_lateral_tem_navegacao_entre_visoes(janela_principal):
    janela = janela_principal

    toolbar = janela.findChild(QToolBar, "toolbar_lateral")
    acoes = toolbar.actions()
    textos_acoes = [a.toolTip() for a in acoes]

    assert "Painel" in textos_acoes
    assert "Dados" in textos_acoes
    assert "Imagens" in textos_acoes
    assert "Mapas" in textos_acoes
    assert "Navegação" in textos_acoes
    assert "Histórico" in textos_acoes


def test_navegacao_lateral_troca_paginas(janela_principal):
    janela = janela_principal
    stack = janela.findChild(QStackedWidget)

    toolbar = janela.findChild(QToolBar, "toolbar_lateral")
    acoes = toolbar.actions()

    # Encontra ação de Imagens
    acao_imagens = next(a for a in acoes if a.toolTip() == "Imagens")
    acao_imagens.trigger()
    assert isinstance(stack.currentWidget(), PaginaImagens)

    # Encontra ação de Mapas
    acao_mapas = next(a for a in acoes if a.toolTip() == "Mapas")
    acao_mapas.trigger()
    assert isinstance(stack.currentWidget(), PaginaMapas)

    # Encontra ação de Navegação (lazy loading na primeira abertura)
    assert janela.pagina_navegacao.editor is None
    acao_nav = next(a for a in acoes if a.toolTip() == "Navegação")
    acao_nav.trigger()
    assert isinstance(stack.currentWidget(), PaginaNavegacao)
    assert janela.pagina_navegacao.editor is not None

    # Encontra ação de Histórico
    acao_historico = next(a for a in acoes if a.toolTip() == "Histórico")
    acao_historico.trigger()
    assert isinstance(stack.currentWidget(), PaginaHistorico)

    # Vai para Dados
    acao_dados = next(a for a in acoes if a.toolTip() == "Dados")
    acao_dados.trigger()
    assert isinstance(stack.currentWidget(), PaginaDados)

    # Volta para Painel
    acao_painel = next(a for a in acoes if a.toolTip() == "Painel")
    acao_painel.trigger()
    assert isinstance(stack.currentWidget(), PaginaPainel)


def test_janela_principal_nao_gera_avisos_de_fonte_qt(qtbot, criar_janela):
    """Verifica se a inicialização da janela não dispara avisos de QFont no terminal."""
    avisos = []

    def message_handler(mode, context, message):
        # Captura avisos específicos de fonte
        if (
            "QFont" in message or "PointSize" in message
        ) and "Cannot find font directory" not in message:
            avisos.append(message)

    from PySide6.QtCore import qInstallMessageHandler

    # Instala o interceptor
    original_handler = qInstallMessageHandler(message_handler)

    try:
        janela = criar_janela()

        # Simula hover sobre os botões da barra lateral para disparar repaints
        for acao in janela.grupo_nav:
            botao = janela.toolbar_lateral.widgetForAction(acao)
            if botao:
                qtbot.mouseMove(botao)
                qtbot.wait(50)  # Pequena pausa para processar eventos de pintura
    finally:
        # Restaura o handler original
        qInstallMessageHandler(original_handler)

    assert len(avisos) == 0, f"Avisos de fonte detectados: {avisos}"


from editor.core.croqui_experimental import GerenciadorCroquiExperimental


def test_salvar_croqui_exibe_notificacao(qtbot, tmp_path, criar_janela):
    db_path = tmp_path / "temp_croqui"
    db_path.mkdir()
    with (
        patch.object(GerenciadorCroquiExperimental, "compilar_croqui"),
        patch("editor.views.dialogos_mensagem.QMessageBox.information") as mock_info,
    ):
        mock_workspace = MagicMock()
        mock_workspace.obter_caminho_database.return_value = db_path
        mock_workspace.caminho_raiz.name = "temp_croqui"
        mock_workspace.processar_renomeacao_e_compilacao.return_value = (db_path, [])
        janela = criar_janela(workspace=mock_workspace)
        janela.croqui_data = {"id": "teste"}  # Simula croqui carregado
        janela.croqui_model = MagicMock()
        janela.croqui_model.extrair_arquivos_e_serializar.return_value = {"id": "teste"}

        janela.pagina_dados = MagicMock()
        janela.pagina_mapas = MagicMock()
        janela.pagina_imagens = MagicMock()

        with (
            patch("editor.views.dialogos_mensagem.QMessageBox.critical") as mock_crit,
            patch.object(janela, "exibir_notificacao") as mock_notif,
        ):
            from PySide6.QtCore import QEventLoop, QTimer

            loop = QEventLoop()
            janela.salvamento_finalizado.connect(loop.quit)
            janela.salvar_croqui()
            QTimer.singleShot(5000, loop.quit)
            loop.exec()

            # Verifica que QMessageBox NÃO foi chamado
            mock_info.assert_not_called()
            if mock_crit.called:
                print("ERRO NO SALVAR:", mock_crit.call_args)
            assert not mock_crit.called
            # Verifica que a notificação FOI chamada
            mock_notif.assert_called_once_with("Croqui salvo e compilado com sucesso!")


def test_salvar_croqui_assincrono_nao_trava_ui(qtbot, tmp_path, criar_janela):
    """[TDD] Verifica se o salvamento ocorre de forma assíncrona, não bloqueando a UI."""
    with patch.object(GerenciadorCroquiExperimental, "compilar_croqui"):
        db_path = tmp_path / "temp_croqui"
        db_path.mkdir()
        mock_workspace = MagicMock()
        mock_workspace.obter_caminho_database.return_value = db_path
        mock_workspace.caminho_raiz.name = "temp_croqui"
        mock_workspace.processar_renomeacao_e_compilacao.return_value = (db_path, [])
        janela = criar_janela(workspace=mock_workspace)
        janela.croqui_data = {"id": "teste"}
        janela.croqui_model = MagicMock()
        janela.croqui_model.extrair_arquivos_e_serializar.return_value = {"id": "teste_serializado"}
        janela.pagina_dados = MagicMock()
        janela.pagina_mapas = MagicMock()
        janela.pagina_imagens = MagicMock()
        janela.pagina_imagens.editor.salvar_alteracoes = MagicMock()

        with (
            patch.object(janela, "exibir_notificacao"),
            patch("editor.views.dialogos_mensagem.QMessageBox.critical") as mock_crit,
        ):
            event_loop_ran = False

            def process_events_check():
                nonlocal event_loop_ran
                event_loop_ran = True

            from PySide6.QtCore import QTimer

            timer = QTimer()
            timer.timeout.connect(process_events_check)
            timer.start(10)

            original_processar = mock_workspace.processar_renomeacao_e_compilacao

            def mock_salvar_lento(*args, **kwargs):
                import time

                time.sleep(0.1)
                return (Path("temp_croqui"), [])

            mock_workspace.processar_renomeacao_e_compilacao.side_effect = mock_salvar_lento

            janela.resize(800, 600)
            janela.show()
            janela.salvar_croqui()

            assert (
                hasattr(janela, "label_status_salvamento")
                and janela.label_status_salvamento is not None
                and not janela.label_status_salvamento.isHidden()
            ), "Aviso de salvamento não está visível na UI"

            lbl = janela.label_status_salvamento
            assert lbl.x() == janela.width() - lbl.width() - 20
            assert lbl.y() == janela.height() - lbl.height() - 20

            janela.resize(1000, 750)
            assert lbl.x() == janela.width() - lbl.width() - 20
            assert lbl.y() == janela.height() - lbl.height() - 20

            if hasattr(janela, "salvamento_finalizado"):
                with qtbot.waitSignal(janela.salvamento_finalizado, timeout=1000):
                    pass
                timer.stop()
                if mock_crit.called:
                    print("ERRO CAPTURADO:", mock_crit.call_args)
                assert event_loop_ran, "O Event Loop travou e o QTimer não rodou!"
                qtbot.waitUntil(lambda: janela.label_status_salvamento.isHidden(), timeout=1000)


def test_salvar_croqui_sem_modificacao_database_nao_recarrega(qtbot, tmp_path, criar_janela):
    """Verifica que quando database_modificado=False, o editor não recarrega os dados."""
    db_path = tmp_path / "temp_croqui"
    db_path.mkdir()
    mock_workspace = MagicMock()
    mock_workspace.obter_caminho_database.return_value = db_path
    mock_workspace.caminho_raiz.name = "temp_croqui"
    mock_workspace.processar_renomeacao_e_compilacao.return_value = (db_path, [], False)

    janela = criar_janela(workspace=mock_workspace)
    janela.croqui_data = {"id": "teste"}
    janela.croqui_model = MagicMock()
    janela.croqui_model.extrair_arquivos_e_serializar.return_value = {"id": "teste"}
    janela.pagina_dados = MagicMock()
    janela.pagina_mapas = MagicMock()
    janela.pagina_imagens = MagicMock()

    with (
        patch.object(janela, "_recarregar_dados_apos_salvamento") as mock_recarregar,
        patch.object(janela, "exibir_notificacao"),
    ):
        with qtbot.waitSignal(janela.salvamento_finalizado, timeout=2000):
            janela.salvar_croqui()

        mock_recarregar.assert_not_called()


def test_salvar_croqui_com_modificacao_database_chama_recarregar(qtbot, tmp_path, criar_janela):
    """Verifica que quando database_modificado=True, o editor dispara _recarregar_dados_apos_salvamento."""
    db_path = tmp_path / "temp_croqui"
    db_path.mkdir()
    mock_workspace = MagicMock()
    mock_workspace.obter_caminho_database.return_value = db_path
    mock_workspace.caminho_raiz.name = "temp_croqui"
    mock_workspace.processar_renomeacao_e_compilacao.return_value = (db_path, [], True)

    janela = criar_janela(workspace=mock_workspace)
    janela.croqui_data = {"id": "teste"}
    janela.croqui_model = MagicMock()
    janela.croqui_model.extrair_arquivos_e_serializar.return_value = {"id": "teste"}
    janela.pagina_dados = MagicMock()
    janela.pagina_mapas = MagicMock()
    janela.pagina_imagens = MagicMock()

    with (
        patch.object(janela, "_recarregar_dados_apos_salvamento") as mock_recarregar,
        patch.object(janela, "exibir_notificacao"),
    ):
        with qtbot.waitSignal(janela.salvamento_finalizado, timeout=2000):
            janela.salvar_croqui()

        mock_recarregar.assert_called_once()


def test_recarregar_dados_apos_salvamento_reconstroi_dados_e_restaura_selecao(
    criar_janela, tmp_path
):
    """Verifica que _recarregar_dados_apos_salvamento recarrega arquivos e restaura a seleção ativa."""
    db_path = tmp_path / "temp_croqui"
    db_path.mkdir()
    yaml_file = db_path / "croqui.yaml"
    yaml_file.write_text("id: teste_recarga\nnome: Teste Recarga\n", encoding="utf-8")

    mock_workspace = MagicMock()
    mock_workspace.obter_caminho_database.return_value = db_path

    janela = criar_janela(workspace=mock_workspace)
    janela.croqui_data = {"id": "teste_recarga"}
    janela.croqui_model = MagicMock()
    janela.croqui_controller = MagicMock()
    janela.pagina_dados = MagicMock()

    editor_dados_mock = MagicMock()
    editor_dados_mock.obter_caminho_no_selecionado.return_value = (
        "node:croqui/expando:setores_ou_grupos/item:0"
    )
    janela.pagina_dados.editor_dados = editor_dados_mock

    janela._recarregar_dados_apos_salvamento()

    janela.croqui_model.carregar_arquivos_externos.assert_called_once_with(db_path)
    janela.pagina_dados.carregar_dados.assert_called_once_with(
        janela.croqui_model, janela.croqui_controller
    )
    editor_dados_mock.selecionar_por_caminho_no.assert_called_once_with(
        "node:croqui/expando:setores_ou_grupos/item:0"
    )


def test_janela_principal_tem_icone_configurado(janela_principal):
    """Garante que a Janela Principal carrega o ícone de montanha."""
    assert not janela_principal.windowIcon().isNull()


def test_atalhos_teclado_desfazer_refazer(janela_principal):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeySequence

    janela = janela_principal

    # Verifica desfazer
    shortcuts_undo = janela.acao_desfazer.shortcuts()
    assert QKeySequence.StandardKey.Undo in shortcuts_undo, "Atalho padrão de Undo (Ctrl+Z) ausente"
    assert janela.acao_desfazer.shortcutContext() == Qt.ShortcutContext.ApplicationShortcut, (
        "Contexto do atalho deve ser global (ApplicationShortcut)"
    )

    # Verifica refazer
    shortcuts_redo = janela.acao_refazer.shortcuts()
    assert QKeySequence.StandardKey.Redo in shortcuts_redo, (
        "Atalho padrão de Redo (Ctrl+Y/Ctrl+Shift+Z) ausente"
    )
    assert janela.acao_refazer.shortcutContext() == Qt.ShortcutContext.ApplicationShortcut, (
        "Contexto do atalho deve ser global (ApplicationShortcut)"
    )


def test_salvar_croqui_remove_foco_do_widget_ativo(qtbot, tmp_path, criar_janela):
    from PySide6.QtWidgets import QApplication, QLineEdit

    db_path = tmp_path / "temp_croqui_db"
    db_path.mkdir()
    with patch.object(GerenciadorCroquiExperimental, "compilar_croqui"):
        mock_workspace = MagicMock()
        mock_workspace.obter_caminho_database.return_value = db_path
        mock_workspace.processar_renomeacao_e_compilacao.return_value = (db_path, [])
        janela = criar_janela(auth=MagicMock(), workspace=mock_workspace)
        janela.croqui_data = {"id": "teste"}

        edit = QLineEdit(janela)

        with (
            patch.object(QApplication, "focusWidget", return_value=edit),
            patch.object(edit, "clearFocus") as mock_clear,
            patch("editor.views.dialogos_mensagem.QMessageBox.critical") as mock_crit,
            patch.object(janela.pagina_imagens.editor, "salvar_alteracoes"),
        ):
            from PySide6.QtCore import QEventLoop, QTimer

            loop = QEventLoop()
            janela.salvamento_finalizado.connect(loop.quit)
            janela.salvar_croqui()
            QTimer.singleShot(5000, loop.quit)
            loop.exec()

        mock_clear.assert_called_once()


from pathlib import Path


def test_salvar_croqui_renomeia_pasta_se_id_alterado(qtbot, tmp_path, criar_janela):
    # Setup de diretório simulando um croqui
    croquis_dir = tmp_path / "croquis_experimentais"
    croquis_dir.mkdir()
    pasta_croqui = croquis_dir / "20260501_old_id"
    pasta_croqui.mkdir()
    (pasta_croqui / "database").mkdir()

    with open(pasta_croqui / "database" / "croqui.yaml", "w", encoding="utf-8") as f:
        f.write("id: old_id\n")

    # Mocks para não chamar métodos pesados/reais do UI e Worker
    with (
        patch("editor.views.dialogos_mensagem.QMessageBox.information"),
        patch("editor.legacy_views.area_principal.NotificacaoToast"),
    ):
        nova_pasta = croquis_dir / "20260501_new_id"
        mock_workspace = MagicMock()
        mock_workspace.caminho_raiz = pasta_croqui
        mock_workspace.obter_caminho_database.return_value = pasta_croqui / "database"
        mock_workspace.processar_renomeacao_e_compilacao.return_value = (nova_pasta, [])

        janela = criar_janela(workspace=mock_workspace)

        # Simular a extração que retornaria o novo ID alterado na UI
        janela.croqui_model = MagicMock()
        janela.croqui_model.extrair_arquivos_e_serializar.return_value = {"id": "new_id"}

        # Simular editores de imagem e mapa
        janela.pagina_mapas.editor = MagicMock()
        janela.pagina_imagens.editor = MagicMock()
        janela.pagina_mapas.carregar_mapas = MagicMock()
        janela.pagina_imagens.carregar_imagens = MagicMock()
        janela.croqui_model.carregar_arquivos_externos = MagicMock()

        with patch("editor.views.dialogos_mensagem.QMessageBox.critical") as mock_crit:
            # Executar a ação alvo
            from PySide6.QtCore import QEventLoop, QTimer

            loop = QEventLoop()
            janela.salvamento_finalizado.connect(loop.quit)
            janela.salvar_croqui()
            QTimer.singleShot(5000, loop.quit)
            loop.exec()

            # Se chamou error dialog, printar o erro
            if mock_crit.called:
                print("ERRO:", mock_crit.call_args)
            assert not mock_crit.called

        # Verificações
        mock_workspace.processar_renomeacao_e_compilacao.assert_called_once_with(
            "new_id", "old_id", janela.storage
        )

        # Garantir que salvou as edições (para a pasta antes do reload)
        janela.pagina_imagens.editor.salvar_alteracoes.assert_called_once()

        # Garantir que os subeditores receberam a recarga do path com o novo diretório
        janela.pagina_mapas.carregar_mapas.assert_called_once_with(
            janela.croqui_model, janela.historico, pasta_croqui / "database"
        )
        janela.pagina_imagens.carregar_imagens.assert_called_once_with(pasta_croqui / "database")


def test_pagina_mapas_recebe_model_e_controller(qtbot):
    from unittest.mock import MagicMock

    from editor.legacy_views.area_principal import PaginaMapas

    pagina = PaginaMapas()
    qtbot.addWidget(pagina)

    # Mocks
    model_mock = MagicMock()
    controller_mock = MagicMock()

    # Mock do editor interno para verificar se recebe os argumentos corretos
    pagina.editor = MagicMock()

    # Executa o metodo
    # Como carregar_mapas instancia um MapasController internamente,
    # devemos mockar a classe MapasController do module editor.controllers.mapas_controller
    with patch("editor.controllers.mapas_controller.MapasController") as MockControllerClass:
        pagina.carregar_mapas(model_mock, controller_mock)

        # Verifica se o MapasController foi instanciado
        MockControllerClass.assert_called_once_with(model_mock, controller_mock)

        # E se o editor recebeu o controller criado
        assert pagina.editor.mapas_controller == MockControllerClass.return_value
        pagina.editor.configurar_lista_mapas.assert_called_once()


def test_salvar_croqui_repassa_erros_ao_controller(qtbot, tmp_path, criar_janela):
    from unittest.mock import MagicMock, patch

    db_path = tmp_path / "temp_croqui_db"
    db_path.mkdir()
    mock_workspace = MagicMock()
    mock_workspace.obter_caminho_database.return_value = db_path
    mock_workspace.processar_renomeacao_e_compilacao.return_value = (
        db_path,
        ["Erro no mapa"],
    )

    janela = criar_janela(auth=MagicMock(), workspace=mock_workspace)

    janela.croqui_data = {"id": "teste"}
    janela.croqui_model = MagicMock()
    janela.croqui_model.extrair_arquivos_e_serializar.return_value = {"id": "teste"}
    janela.pagina_dados = MagicMock()
    janela.pagina_mapas = MagicMock()
    janela.pagina_imagens = MagicMock()

    with (
        patch.object(janela, "exibir_notificacao") as mock_notif,
        patch.object(janela.compilacao_controller, "processar_resultado") as mock_processar,
    ):
        from PySide6.QtCore import QEventLoop, QTimer

        loop = QEventLoop()
        janela.salvamento_finalizado.connect(loop.quit)
        janela.salvar_croqui()
        QTimer.singleShot(5000, loop.quit)
        loop.exec()

        # Verifica se os erros foram passados pro controlador
        mock_processar.assert_called_once_with(["Erro no mapa"])

        # Verifica que a notificação toast foi chamada informando avisos
        mock_notif.assert_called_once_with("Croqui salvo com avisos de compilação.")


@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_botao_abrir_habilitado_em_modo_normal(mock_carregar, qtbot, criar_janela):
    workspace_mock = MagicMock()
    workspace_mock.can_publish_pr.return_value = True

    janela = criar_janela(workspace=workspace_mock)
    assert janela.acao_abrir.isEnabled()


@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_botao_abrir_desabilitado_em_modo_local(mock_carregar, qtbot, criar_janela):
    workspace_mock = MagicMock()
    workspace_mock.can_publish_pr.return_value = False

    janela = criar_janela(workspace=workspace_mock)
    assert not janela.acao_abrir.isEnabled()


@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_atualizar_titulo_mantem_workspace_tag(mock_carregar, qtbot):
    workspace_mock = MagicMock()
    workspace_mock.obter_tag_titulo.return_value = "[Local Mode]"

    janela = JanelaPrincipal(workspace=workspace_mock)
    qtbot.addWidget(janela)

    janela.croqui_data = {"nome": "Croqui Teste"}
    janela.historico.obter_pilha().isClean = MagicMock(return_value=True)

    janela.atualizar_titulo()
    assert "Editor Aresta" in janela.windowTitle()
    assert "[Local Mode]" in janela.windowTitle()
    assert "Croqui Teste" in janela.windowTitle()
    janela.close()


@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_atualizar_titulo_dirty_state(mock_carregar, qtbot):
    workspace_mock = MagicMock()
    workspace_mock.obter_tag_titulo.return_value = "[Local Mode]"

    janela = JanelaPrincipal(workspace=workspace_mock)
    qtbot.addWidget(janela)

    janela.croqui_data = {"nome": "Croqui Teste"}
    janela.historico.obter_pilha().isClean = MagicMock(return_value=False)

    janela.atualizar_titulo()
    assert "Editor Aresta" in janela.windowTitle()
    assert "[Local Mode]" in janela.windowTitle()
    assert "Croqui Teste *" in janela.windowTitle()

    # Restaura para limpo para não abrir prompt de confirmação ao fechar
    janela.historico.obter_pilha().isClean.return_value = True
    janela.close()


@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_cancelar_fechamento_nao_deleta_undo_stack(mock_carregar, qtbot):
    from unittest.mock import MagicMock

    from PySide6.QtGui import QCloseEvent, QUndoCommand
    from PySide6.QtWidgets import QMessageBox

    workspace_mock = MagicMock()
    janela = JanelaPrincipal(workspace=workspace_mock)
    qtbot.addWidget(janela)

    # Suja o histórico para forçar a verificação no closeEvent
    cmd = QUndoCommand()
    janela.historico.obter_pilha().push(cmd)

    # Chama o closeEvent simulando o usuário clicando em "Cancel" no alerta
    with patch(
        "editor.views.dialogos_mensagem.QMessageBox.question",
        return_value=QMessageBox.StandardButton.Cancel,
    ):
        event = MagicMock(spec=QCloseEvent)
        janela.closeEvent(event)

        event.ignore.assert_called_once()

    # Agora testa se o QUndoStack ainda está vivo e não explode com RuntimeError
    try:
        janela.historico.obter_pilha().isClean()
    except RuntimeError:
        import pytest

        pytest.fail("O QUndoStack foi indevidamente deletado após cancelar o fechamento!")

    # Limpa o estado e fecha a janela corretamente
    janela.historico.limpar()
    janela.close()


from unittest.mock import patch


@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_area_principal_regex_mapas_gerais(mock_carregar, qtbot):
    from unittest.mock import MagicMock

    from editor.legacy_views.area_principal import JanelaPrincipal

    workspace_mock = MagicMock()
    workspace_mock.can_publish_pr.return_value = True

    janela = JanelaPrincipal(workspace=workspace_mock)
    qtbot.addWidget(janela)

    janela.pagina_mapas = MagicMock()
    janela.pagina_mapas.editor = MagicMock()

    janela._on_foco_requisitado("page:mapas/mapas_gerais/conteudo/mapas/expando:mapas/item:0")

    janela.pagina_mapas.editor.selecionar_mapa_por_indices.assert_called_with(-1, 0, -1)

    janela.close()


@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_area_principal_foco_mapa_escalada_setor(mock_carregar, qtbot):
    """[TDD] Verifica se foco em mapa de escalada em setor repassa e_idx e tipo corretamente."""
    from unittest.mock import MagicMock

    from editor.legacy_views.area_principal import JanelaPrincipal

    workspace_mock = MagicMock()
    workspace_mock.can_publish_pr.return_value = True

    janela = JanelaPrincipal(workspace=workspace_mock)
    qtbot.addWidget(janela)

    janela.pagina_mapas = MagicMock()
    janela.pagina_mapas.editor = MagicMock()

    uri = "page:mapas/node:Croqui/expando:setores_ou_grupos/item:1/node:setor/expando:escaladas/item:2/expando:mapas/item:0"
    janela._on_foco_requisitado(uri)

    janela.pagina_mapas.editor.selecionar_mapa_por_indices.assert_called_with(
        1, 0, -1, e_idx=2, tipo="escalada_setor"
    )
    janela.close()


@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_area_principal_foco_mapa_escalada_subsetor(mock_carregar, qtbot):
    """[TDD] Verifica se foco em mapa de escalada em sub-setor de grupo repassa e_idx, s_idx e tipo."""
    from unittest.mock import MagicMock

    from editor.legacy_views.area_principal import JanelaPrincipal

    workspace_mock = MagicMock()
    workspace_mock.can_publish_pr.return_value = True

    janela = JanelaPrincipal(workspace=workspace_mock)
    qtbot.addWidget(janela)

    janela.pagina_mapas = MagicMock()
    janela.pagina_mapas.editor = MagicMock()

    uri = "page:mapas/node:Croqui/expando:setores_ou_grupos/item:1/expando:setores/item:2/node:setor/expando:escaladas/item:3/expando:mapas/item:0"
    janela._on_foco_requisitado(uri)

    janela.pagina_mapas.editor.selecionar_mapa_por_indices.assert_called_with(
        1, 0, 2, e_idx=3, tipo="escalada_subsetor"
    )
    janela.close()


@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_area_principal_foco_arquivo_mapa_escalada(mock_carregar, qtbot):
    """[TDD] Verifica se busca por ctx.arquivo_mapa encontra mapas de escalada."""
    from unittest.mock import MagicMock

    from aresta_api.proto.generated import croqui_pb2
    from editor.legacy_views.area_principal import JanelaPrincipal
    from editor.models.readonly_proxy import ReadOnlyProxy

    workspace_mock = MagicMock()
    workspace_mock.can_publish_pr.return_value = True

    janela = JanelaPrincipal(workspace=workspace_mock)
    qtbot.addWidget(janela)

    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.nome = "Setor"
    esc = sg.setor.conteudo.escaladas.add()
    mapa = esc.mapas.add()
    mapa.caminho_imagem_mapa = "imagens/mapa_boulder_raro.webp"

    janela.croqui_model = MagicMock()
    janela.croqui_model.obter_croqui_readonly.return_value = ReadOnlyProxy(croqui)

    janela.pagina_mapas = MagicMock()
    janela.pagina_mapas.editor = MagicMock()

    janela._on_foco_requisitado("page:mapas/file:mapa_boulder_raro.webp")

    janela.pagina_mapas.editor.selecionar_mapa_por_indices.assert_called_with(
        0, 0, e_idx=0, tipo="escalada_setor"
    )
    janela.close()


@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_area_principal_foco_arquivo_mapa_grupo_e_subsetores(mock_carregar, qtbot):
    """[TDD] Verifica se busca por ctx.arquivo_mapa encontra mapas em grupo, subsetores e escaladas de subsetor."""
    from unittest.mock import MagicMock

    from aresta_api.proto.generated import croqui_pb2
    from editor.legacy_views.area_principal import JanelaPrincipal
    from editor.models.readonly_proxy import ReadOnlyProxy

    workspace_mock = MagicMock()
    workspace_mock.can_publish_pr.return_value = True

    janela = JanelaPrincipal(workspace=workspace_mock)
    qtbot.addWidget(janela)

    croqui = croqui_pb2.Croqui()
    sg = croqui.setores_ou_grupos.add()
    grupo = sg.grupo
    mapa_grp = grupo.conteudo.mapas.add()
    mapa_grp.caminho_imagem_mapa = "imagens/mapa_grupo.webp"

    sub = grupo.conteudo.setores.add()
    mapa_sub = sub.conteudo.mapas.add()
    mapa_sub.caminho_imagem_mapa = "imagens/mapa_sub.webp"

    esc = sub.conteudo.escaladas.add()
    mapa_esc_sub = esc.mapas.add()
    mapa_esc_sub.caminho_imagem_mapa = "imagens/mapa_esc_sub.webp"

    janela.croqui_model = MagicMock()
    janela.croqui_model.obter_croqui_readonly.return_value = ReadOnlyProxy(croqui)

    janela.pagina_mapas = MagicMock()
    janela.pagina_mapas.editor = MagicMock()

    # 1. Mapa do grupo
    janela._on_foco_requisitado("page:mapas/file:mapa_grupo.webp")
    janela.pagina_mapas.editor.selecionar_mapa_por_indices.assert_called_with(0, 0)

    # 2. Mapa do subsetor
    janela._on_foco_requisitado("page:mapas/file:mapa_sub.webp")
    janela.pagina_mapas.editor.selecionar_mapa_por_indices.assert_called_with(0, 0, s_idx=0)

    # 3. Mapa de escalada no subsetor
    janela._on_foco_requisitado("page:mapas/file:mapa_esc_sub.webp")
    janela.pagina_mapas.editor.selecionar_mapa_por_indices.assert_called_with(
        0, 0, s_idx=0, e_idx=0, tipo="escalada_subsetor"
    )

    janela.close()


@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_area_principal_foco_caminho_arvore_setor_e_subsetor(mock_carregar, qtbot):
    """[TDD] Verifica foco via caminho_local_arvore para setor e subsetor."""
    from unittest.mock import MagicMock

    from editor.legacy_views.area_principal import JanelaPrincipal

    workspace_mock = MagicMock()
    workspace_mock.can_publish_pr.return_value = True

    janela = JanelaPrincipal(workspace=workspace_mock)
    qtbot.addWidget(janela)

    janela.pagina_mapas = MagicMock()
    janela.pagina_mapas.editor = MagicMock()

    # Sub-setor
    uri_sub = "page:mapas/node:Croqui/expando:setores_ou_grupos/item:1/expando:setores/item:2/expando:mapas/item:0"
    janela._on_foco_requisitado(uri_sub)
    janela.pagina_mapas.editor.selecionar_mapa_por_indices.assert_called_with(1, 0, 2)

    # Setor
    uri_set = "page:mapas/node:Croqui/expando:setores_ou_grupos/item:1/expando:mapas/item:0"
    janela._on_foco_requisitado(uri_set)
    janela.pagina_mapas.editor.selecionar_mapa_por_indices.assert_called_with(1, 0, -1)

    janela.close()


@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_area_principal_foco_arquivo_mapa_geral_e_setor(mock_carregar, qtbot):
    """[TDD] Verifica busca por ctx.arquivo_mapa em mapas gerais do croqui e mapas de setor."""
    from unittest.mock import MagicMock

    from aresta_api.proto.generated import croqui_pb2
    from editor.legacy_views.area_principal import JanelaPrincipal
    from editor.models.readonly_proxy import ReadOnlyProxy

    workspace_mock = MagicMock()
    workspace_mock.can_publish_pr.return_value = True

    janela = JanelaPrincipal(workspace=workspace_mock)
    qtbot.addWidget(janela)

    croqui = croqui_pb2.Croqui()
    mg = croqui.mapas_gerais.conteudo.mapas.add()
    mg.caminho_imagem_mapa = "imagens/mapa_geral_croqui.webp"

    sg = croqui.setores_ou_grupos.add()
    mapa_setor = sg.setor.conteudo.mapas.add()
    mapa_setor.caminho_imagem_mapa = "imagens/mapa_setor_croqui.webp"

    janela.croqui_model = MagicMock()
    janela.croqui_model.obter_croqui_readonly.return_value = ReadOnlyProxy(croqui)

    janela.pagina_mapas = MagicMock()
    janela.pagina_mapas.editor = MagicMock()

    # 1. Mapa Geral
    janela._on_foco_requisitado("page:mapas/file:mapa_geral_croqui.webp")
    janela.pagina_mapas.editor.selecionar_mapa_por_indices.assert_called_with(-1, 0)

    # 2. Mapa de Setor
    janela._on_foco_requisitado("page:mapas/file:mapa_setor_croqui.webp")
    janela.pagina_mapas.editor.selecionar_mapa_por_indices.assert_called_with(0, 0)

    janela.close()


@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_area_principal_foco_editor_fallback_set_mapa_atual(mock_carregar, qtbot):
    """[TDD] Verifica fallback para editor.set_mapa_atual quando editor não possui selecionar_mapa_por_indices."""
    from unittest.mock import MagicMock

    from aresta_api.proto.generated import croqui_pb2
    from editor.legacy_views.area_principal import JanelaPrincipal
    from editor.models.readonly_proxy import ReadOnlyProxy

    class EditorDummy:
        def __init__(self):
            self.chamadas = []

        def set_mapa_atual(self, mapa, *args, **kwargs):
            self.chamadas.append((mapa, args, kwargs))

    workspace_mock = MagicMock()
    workspace_mock.can_publish_pr.return_value = True

    janela = JanelaPrincipal(workspace=workspace_mock)
    qtbot.addWidget(janela)

    croqui = croqui_pb2.Croqui()
    mg = croqui.mapas_gerais.conteudo.mapas.add()
    mg.caminho_imagem_mapa = "imagens/mg_fb.webp"

    sg_set = croqui.setores_ou_grupos.add()
    m_set = sg_set.setor.conteudo.mapas.add()
    m_set.caminho_imagem_mapa = "imagens/m_set_fb.webp"
    esc_set = sg_set.setor.conteudo.escaladas.add()
    m_esc_set = esc_set.mapas.add()
    m_esc_set.caminho_imagem_mapa = "imagens/m_esc_set_fb.webp"

    sg_grp = croqui.setores_ou_grupos.add()
    m_grp = sg_grp.grupo.conteudo.mapas.add()
    m_grp.caminho_imagem_mapa = "imagens/m_grp_fb.webp"
    sub = sg_grp.grupo.conteudo.setores.add()
    m_sub = sub.conteudo.mapas.add()
    m_sub.caminho_imagem_mapa = "imagens/m_sub_fb.webp"
    esc_sub = sub.conteudo.escaladas.add()
    m_esc_sub = esc_sub.mapas.add()
    m_esc_sub.caminho_imagem_mapa = "imagens/m_esc_sub_fb.webp"

    janela.croqui_model = MagicMock()
    janela.croqui_model.obter_croqui_readonly.return_value = ReadOnlyProxy(croqui)

    editor_dummy = EditorDummy()
    janela.pagina_mapas = MagicMock()
    janela.pagina_mapas.editor = editor_dummy

    # Mapa Geral
    janela._on_foco_requisitado("page:mapas/file:mg_fb.webp")
    assert editor_dummy.chamadas[-1][1] == (-1, 0)

    # Setor
    janela._on_foco_requisitado("page:mapas/file:m_set_fb.webp")
    assert editor_dummy.chamadas[-1][1] == (0, 0)

    # Escalada em Setor
    janela._on_foco_requisitado("page:mapas/file:m_esc_set_fb.webp")
    assert editor_dummy.chamadas[-1][2] == {"e_idx": 0, "tipo": "escalada_setor"}

    # Grupo
    janela._on_foco_requisitado("page:mapas/file:m_grp_fb.webp")
    assert editor_dummy.chamadas[-1][1] == (1, 0)

    # Subsetor
    janela._on_foco_requisitado("page:mapas/file:m_sub_fb.webp")
    assert editor_dummy.chamadas[-1][2] == {"s_idx": 0}

    # Escalada em Subsetor
    janela._on_foco_requisitado("page:mapas/file:m_esc_sub_fb.webp")
    assert editor_dummy.chamadas[-1][2] == {"s_idx": 0, "e_idx": 0, "tipo": "escalada_subsetor"}

    janela.close()


def test_close_event_enquanto_salva_marca_para_fechar(janela_principal):
    """[TDD] Verifica se tentar fechar a janela durante o salvamento marca _fechar_apos_salvar."""
    from unittest.mock import patch

    from PySide6.QtGui import QCloseEvent

    janela = janela_principal

    # Simula salvamento em andamento
    janela._salvando = True

    with patch.object(janela, "_mostrar_modal_espera") as mock_modal:
        event = QCloseEvent()
        janela.closeEvent(event)

        assert not event.isAccepted(), "O evento de fechamento deveria ser ignorado (adiado)."
        assert getattr(janela, "_fechar_apos_salvar", False) is True, (
            "A janela não foi marcada para fechar após o término do salvamento."
        )
        assert mock_modal.called, "O modal de 'Finalizando salvamento...' deveria ter sido exibido."


@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_publicar_croqui_instancia_publish_controller_corretamente(mock_carregar, qtbot):
    """Garante que o PublishController é instanciado corretamente evitando TypeErrors."""
    from unittest.mock import MagicMock, patch

    from editor.legacy_views.area_principal import JanelaPrincipal

    workspace_mock = MagicMock()
    janela = JanelaPrincipal(workspace=workspace_mock)
    qtbot.addWidget(janela)

    janela.auth = MagicMock()
    janela.storage = MagicMock()

    with patch(
        "editor.controllers.publish_controller.PublishController"
    ) as mock_publish_controller_class:
        # Execução
        janela.publicar_croqui()

        # Validação
        mock_publish_controller_class.assert_called_once_with(
            workspace=workspace_mock,
            auth=janela.auth,
            historico=janela.historico,
            storage=janela.storage,
            parent=janela,
        )

        mock_publish_controller_class.return_value.iniciar_publicacao.assert_called_once()

    # Limpa estado e fecha
    janela.historico.limpar()
    janela.close()


@patch(
    "editor.legacy_views.area_principal.QCoreApplication.applicationVersion",
    return_value="1.2.3-test",
)
@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_atualizar_titulo_mostra_versao_do_app_seguro(mock_carregar, mock_version, qtbot):
    from unittest.mock import MagicMock

    from editor.legacy_views.area_principal import JanelaPrincipal

    workspace_mock = MagicMock()
    workspace_mock.obter_tag_titulo.return_value = None

    janela = JanelaPrincipal(workspace=workspace_mock)
    qtbot.addWidget(janela)

    janela.croqui_data = {"nome": "Meu Croqui"}
    janela.historico.obter_pilha().isClean = MagicMock(return_value=True)

    janela.atualizar_titulo()
    assert janela.windowTitle() == "Editor Aresta v1.2.3-test - Meu Croqui"
    janela.close()


def test_ao_clicar_abrir_novo_sem_modificacoes_fecha_janela_e_emite_sinal(qtbot):
    janela = JanelaPrincipal()
    qtbot.addWidget(janela)

    janela.solicitar_abrir_novo = MagicMock()
    with patch.object(janela, "close", wraps=janela.close) as mock_close:
        janela._on_abrir_novo_clicado()
        janela.solicitar_abrir_novo.emit.assert_called_once()
        mock_close.assert_called_once()


def test_ao_clicar_abrir_novo_com_modificacoes_salva_fecha_janela_e_emite_sinal(qtbot):
    from PySide6.QtWidgets import QMessageBox

    janela = JanelaPrincipal()
    qtbot.addWidget(janela)

    janela.historico.obter_pilha().isClean = MagicMock(return_value=False)
    janela.solicitar_abrir_novo = MagicMock()

    with patch(
        "PySide6.QtWidgets.QMessageBox.question", return_value=QMessageBox.StandardButton.Save
    ):
        with patch.object(janela, "salvar_croqui") as mock_salvar:
            with patch.object(janela, "close", wraps=janela.close) as mock_close:
                janela._on_abrir_novo_clicado()
                mock_salvar.assert_called_once()
                # Simula o callback de sucesso de salvamento
                assert callable(janela._callback_sucesso_salvar)
                janela._callback_sucesso_salvar()
                janela.solicitar_abrir_novo.emit.assert_called_once()
                mock_close.assert_called_once()


def test_ao_clicar_abrir_novo_com_modificacoes_descarta_fecha_janela_e_emite_sinal(qtbot):
    from PySide6.QtWidgets import QMessageBox

    janela = JanelaPrincipal()
    qtbot.addWidget(janela)

    janela.historico.obter_pilha().isClean = MagicMock(return_value=False)
    janela.solicitar_abrir_novo = MagicMock()

    with patch(
        "PySide6.QtWidgets.QMessageBox.question", return_value=QMessageBox.StandardButton.Discard
    ):
        with patch.object(janela, "close", wraps=janela.close) as mock_close:
            janela._on_abrir_novo_clicado()
            janela.solicitar_abrir_novo.emit.assert_called_once()
            mock_close.assert_called_once()


def test_ao_clicar_abrir_novo_com_modificacoes_cancela_nao_fecha_janela(qtbot):
    from PySide6.QtWidgets import QMessageBox

    janela = JanelaPrincipal()
    qtbot.addWidget(janela)

    janela.historico.obter_pilha().isClean = MagicMock(return_value=False)
    janela.solicitar_abrir_novo = MagicMock()

    with patch(
        "PySide6.QtWidgets.QMessageBox.question", return_value=QMessageBox.StandardButton.Cancel
    ):
        with patch.object(janela, "close", wraps=janela.close) as mock_close:
            janela._on_abrir_novo_clicado()
            janela.solicitar_abrir_novo.emit.assert_not_called()
            mock_close.assert_not_called()

    janela._forcar_fechamento = True
    janela.close()


def test_edicao_na_janela_principal_grava_diario_e_salva_consolida(qtbot, tmp_path):
    from editor.core.workspace import ExperimentalWorkspace

    pasta_croqui = tmp_path / "croqui_teste"
    pasta_db = pasta_croqui / "database"
    pasta_db.mkdir(parents=True)
    (pasta_db / "croqui.yaml").write_text("id: teste\nnome: Croqui Original\n", encoding="utf-8")

    ws = ExperimentalWorkspace(pasta_croqui)
    janela = JanelaPrincipal(workspace=ws)
    qtbot.addWidget(janela)

    diario = ws.obter_diario()
    assert diario is not None
    assert not diario.tem_alteracoes_pendentes()

    # Faz uma alteração usando o controller da janela
    proxy = janela.croqui_model.obter_croqui_readonly()
    janela.croqui_controller.alterar_primitivo(proxy, "nome", "Croqui Original", "Croqui Alterado")

    # Verifica que gravou no disco em diario_pendente.bin
    assert diario.tem_alteracoes_pendentes()
    pendentes = diario.ler_diario_pendente()
    assert len(pendentes) == 1
    assert pendentes[0]["valor_novo"] == "Croqui Alterado"

    # Simula salvamento
    with (
        patch("editor.core.croqui_experimental.GerenciadorCroquiExperimental") as mock_cls,
        patch("editor.views.dialogos_mensagem.QMessageBox.critical") as mock_crit,
        patch("editor.legacy_views.area_principal.NotificacaoToast"),
    ):
        mock_gerenciador = mock_cls.return_value
        mock_gerenciador.compilar_croqui.return_value = None

        from PySide6.QtCore import QEventLoop, QTimer

        loop = QEventLoop()
        janela.salvamento_finalizado.connect(loop.quit)
        janela.salvar_croqui()
        QTimer.singleShot(3000, loop.quit)
        loop.exec()

        assert not mock_crit.called

    # Após salvar, pendente deve estar limpo e consolidado no salvo
    assert not diario.tem_alteracoes_pendentes()
    salvos = diario.ler_diario_salvo()
    assert len(salvos) == 1
    assert salvos[0]["valor_novo"] == "Croqui Alterado"

    janela._forcar_fechamento = True
    janela.close()


def test_recuperacao_de_crash_ao_reabrir_croqui_com_pendencias(qtbot, tmp_path):
    from editor.core.diario import GerenciadorDiario
    from editor.core.workspace import ExperimentalWorkspace
    from scripts.migrador import obter_ultima_versao_migracao

    pasta_croqui = tmp_path / "croqui_crash"
    pasta_db = pasta_croqui / "database"
    pasta_db.mkdir(parents=True)
    (pasta_db / "croqui.yaml").write_text(
        f"id: teste_crash\nnome: Nome Original\nultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )

    # Simula gravação prévia no diário pendente (como se tivesse crashado)
    diario = GerenciadorDiario(pasta_croqui)
    diario.gravar_comando_pendente(
        {
            "classe": "CmdAlterarCampo",
            "caminho_msg": "node:root",
            "campo_nome": "nome",
            "valor_antigo": "Nome Original",
            "valor_novo": "Nome Recuperado do Crash",
            "context_path": None,
        }
    )
    assert diario.tem_alteracoes_pendentes()

    ws = ExperimentalWorkspace(pasta_croqui)

    # Ao abrir, usuário aceita recuperar
    with patch.object(JanelaPrincipal, "_perguntar_recuperacao_sessao", return_value=True):
        janela = JanelaPrincipal(workspace=ws)
        qtbot.addWidget(janela)

        # Verifica se o modelo foi recuperado
        proxy = janela.croqui_model.obter_croqui_readonly()
        assert proxy.nome == "Nome Recuperado do Crash"

        # Verifica se a pilha de Undo funciona
        assert janela.historico.obter_pilha().count() == 1
        janela.historico.desfazer()
        assert proxy.nome == "Nome Original"

        janela._forcar_fechamento = True
        janela.close()


def test_reabrir_croqui_com_diario_salvo_habilita_undo_e_preserva_historico(qtbot, tmp_path):
    from editor.core.diario import GerenciadorDiario
    from editor.core.workspace import ExperimentalWorkspace
    from scripts.migrador import obter_ultima_versao_migracao

    pasta_croqui = tmp_path / "croqui_salvo"
    pasta_db = pasta_croqui / "database"
    pasta_db.mkdir(parents=True)
    # O YAML salvo reflete o estado pós-edição
    (pasta_db / "croqui.yaml").write_text(
        f"id: teste_salvo\nnome: Nome Pos Salvamento\nultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )

    # diario_salvo.bin contém o comando que gerou essa modificação
    diario = GerenciadorDiario(pasta_croqui)
    diario.gravar_comando_pendente(
        {
            "classe": "CmdAlterarCampo",
            "caminho_msg": "",
            "campo_nome": "nome",
            "valor_antigo": "Nome Base Original",
            "valor_novo": "Nome Pos Salvamento",
            "context_path": None,
        }
    )
    diario.consolidar_salvamento()
    assert not diario.tem_alteracoes_pendentes()
    assert len(diario.ler_diario_salvo()) == 1

    ws = ExperimentalWorkspace(pasta_croqui)
    janela = JanelaPrincipal(workspace=ws)
    qtbot.addWidget(janela)

    # Ao abrir, o modelo deve estar com o valor salvo
    proxy = janela.croqui_model.obter_croqui_readonly()
    assert proxy.nome == "Nome Pos Salvamento"

    # A pilha de Undo DEVE estar populada e permitir desfazer!
    assert janela.historico.obter_pilha().count() == 1
    assert janela.historico.obter_pilha().canUndo()
    assert janela.historico.obter_pilha().isClean()

    # Executa Desfazer
    janela.historico.desfazer()
    assert proxy.nome == "Nome Base Original"
    assert not janela.historico.obter_pilha().isClean()

    # Executa Refazer
    janela.historico.refazer()
    assert proxy.nome == "Nome Pos Salvamento"
    assert janela.historico.obter_pilha().isClean()

    janela._forcar_fechamento = True
    janela.close()


def test_recuperacao_de_crash_com_diario_salvo_e_pendente_permite_undo_imediato_de_ambos(
    qtbot, tmp_path
):
    from editor.core.diario import GerenciadorDiario
    from editor.core.workspace import ExperimentalWorkspace
    from scripts.migrador import obter_ultima_versao_migracao

    pasta_croqui = tmp_path / "croqui_misto"
    pasta_db = pasta_croqui / "database"
    pasta_db.mkdir(parents=True)
    # O YAML salvo reflete o estado pós-salvamento anterior
    (pasta_db / "croqui.yaml").write_text(
        f"id: teste_misto\nnome: Nome Salvo\nultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )

    diario = GerenciadorDiario(pasta_croqui)
    # 1. Comando que foi consolidado no passado
    diario.gravar_comando_pendente(
        {
            "classe": "CmdAlterarCampo",
            "caminho_msg": "",
            "campo_nome": "nome",
            "valor_antigo": "Nome Base Original",
            "valor_novo": "Nome Salvo",
            "context_path": None,
        }
    )
    diario.consolidar_salvamento()

    # 2. Comando que estava pendente quando ocorreu o crash
    diario.gravar_comando_pendente(
        {
            "classe": "CmdAlterarCampo",
            "caminho_msg": "",
            "campo_nome": "nome",
            "valor_antigo": "Nome Salvo",
            "valor_novo": "Nome Pendente Final",
            "context_path": None,
        }
    )

    assert diario.tem_alteracoes_pendentes()
    assert len(diario.ler_diario_salvo()) == 1
    assert len(diario.ler_diario_pendente()) == 1

    ws = ExperimentalWorkspace(pasta_croqui)

    # Ao abrir, o usuário aceita recuperar a sessão do crash
    with patch.object(JanelaPrincipal, "_perguntar_recuperacao_sessao", return_value=True):
        janela = JanelaPrincipal(workspace=ws)
        qtbot.addWidget(janela)

        # O modelo deve refletir a mudança pendente recuperada
        proxy = janela.croqui_model.obter_croqui_readonly()
        assert proxy.nome == "Nome Pendente Final"

        # A pilha contém ambos os passos (salvo e pendente)
        assert janela.historico.obter_pilha().count() == 2
        assert janela.historico.obter_pilha().canUndo()

        # 1º Undo: Desfaz imediatamente a alteração pendente de volta para o estado salvo
        janela.historico.desfazer()
        assert proxy.nome == "Nome Salvo"

        # 2º Undo: Desfaz o histórico salvo anterior de volta para a base original
        janela.historico.desfazer()
        assert proxy.nome == "Nome Base Original"

        # 1º Redo: Refaz para o estado salvo
        janela.historico.refazer()
        assert proxy.nome == "Nome Salvo"

        # 2º Redo: Refaz para a alteração pendente
        janela.historico.refazer()
        assert proxy.nome == "Nome Pendente Final"

        janela._forcar_fechamento = True
        janela.close()


def test_fechar_croqui_sem_salvar_descarta_diario_pendente(qtbot, tmp_path):
    from PySide6.QtGui import QCloseEvent
    from PySide6.QtWidgets import QMessageBox

    from editor.core.workspace import ExperimentalWorkspace

    pasta_croqui = tmp_path / "croqui_fechar_descarte"
    pasta_db = pasta_croqui / "database"
    pasta_db.mkdir(parents=True)
    (pasta_db / "croqui.yaml").write_text("id: teste_fechar\nnome: Original\n", encoding="utf-8")

    ws = ExperimentalWorkspace(pasta_croqui)
    janela = JanelaPrincipal(workspace=ws)
    qtbot.addWidget(janela)

    # Realiza uma alteração pendente
    janela.croqui_controller.alterar_primitivo(
        janela.croqui_model.obter_croqui_readonly(),
        "nome",
        "Original",
        "Modificado",
        pode_mesclar=True,
    )
    diario = ws.obter_diario()
    assert diario.tem_alteracoes_pendentes()

    # Simula o usuário fechando a janela e clicando em "Descartar" no diálogo
    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Discard):
        close_event = QCloseEvent()
        janela.closeEvent(close_event)
        assert close_event.isAccepted()

    # O diário pendente deve ter sido limpo!
    assert not diario.tem_alteracoes_pendentes()
    janela._forcar_fechamento = True
    janela.close()


def test_abrir_novo_sem_salvar_descarta_diario_pendente(qtbot, tmp_path):
    from PySide6.QtWidgets import QMessageBox

    from editor.core.workspace import ExperimentalWorkspace

    pasta_croqui = tmp_path / "croqui_voltar_descarte"
    pasta_db = pasta_croqui / "database"
    pasta_db.mkdir(parents=True)
    (pasta_db / "croqui.yaml").write_text("id: teste_voltar\nnome: Original\n", encoding="utf-8")

    ws = ExperimentalWorkspace(pasta_croqui)
    janela = JanelaPrincipal(workspace=ws)
    qtbot.addWidget(janela)

    # Realiza uma alteração pendente
    janela.croqui_controller.alterar_primitivo(
        janela.croqui_model.obter_croqui_readonly(),
        "nome",
        "Original",
        "Modificado",
        pode_mesclar=True,
    )
    diario = ws.obter_diario()
    assert diario.tem_alteracoes_pendentes()

    # Simula o usuário clicando em "Voltar / Abrir Novo" e escolhendo "Descartar"
    with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Discard):
        janela._on_abrir_novo_clicado()

    # O diário pendente deve ter sido limpo!
    assert not diario.tem_alteracoes_pendentes()
    janela._forcar_fechamento = True
    janela.close()


def test_recuperacao_crash_exatas_3_acoes_com_undos_perfeitos(qtbot, tmp_path):
    from aresta_api.proto.generated import croqui_pb2
    from editor.core.workspace import ExperimentalWorkspace
    from scripts.migrador import obter_ultima_versao_migracao

    pasta_croqui = tmp_path / "croqui_3_acoes"
    pasta_db = pasta_croqui / "database"
    pasta_db.mkdir(parents=True)
    (pasta_db / "croqui.yaml").write_text(
        f"id: teste_3_acoes\nnome: Croqui Original\nultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )

    ws1 = ExperimentalWorkspace(pasta_croqui)
    janela1 = JanelaPrincipal(workspace=ws1)
    qtbot.addWidget(janela1)

    # 1. Ação 1: Adiciona uma Subpágina em Regras
    pagina = croqui_pb2.PaginaTexto(uid="pag_rec_000001", titulo="Regras 1")
    janela1.croqui_controller.adicionar_repeated("paginas.regras", "subpaginas", 0, pagina)

    # 2. Ação 2: Adiciona um Setor
    sg = croqui_pb2.SetorOuGrupo()
    sg.setor.conteudo.nome = "Setor 1"
    janela1.croqui_controller.adicionar_repeated(
        janela1.croqui_model.obter_croqui_readonly(), "setores_ou_grupos", 0, sg
    )

    # 3. Ação 3: Digita interativamente 7 caracteres no nome do setor
    for texto in ["S", "Se", "Set", "Seto", "Setor", "Setor ", "Setor Final"]:
        janela1.croqui_controller.alterar_primitivo(
            janela1.croqui_model.obter_croqui_readonly().setores_ou_grupos[0].setor.conteudo,
            "nome",
            "Setor 1" if texto == "S" else "S",
            texto,
            pode_mesclar=True,
        )

    # Verifica que a sessão ativa possui exatamente 3 comandos consolidados
    assert janela1.historico.obter_pilha().count() == 3
    diario1 = ws1.obter_diario()
    comandos_pendentes = diario1.ler_diario_pendente()
    assert len(comandos_pendentes) == 3

    # Simula crash abrupto (fechamento sem salvar, preservando o diário)
    janela1._forcar_fechamento = True
    janela1.close()

    # Reabre a aplicação
    ws2 = ExperimentalWorkspace(pasta_croqui)
    perguntas_acoes = []

    def mock_perguntar(total):
        perguntas_acoes.append(total)
        return True

    with patch.object(JanelaPrincipal, "_perguntar_recuperacao_sessao", side_effect=mock_perguntar):
        janela2 = JanelaPrincipal(workspace=ws2)
        qtbot.addWidget(janela2)

        # O diálogo de recuperação deve reportar EXATAMENTE 3 ações não salvas!
        assert perguntas_acoes == [3]

        # O modelo restaurado possui os 3 passos aplicados
        croqui_rec = janela2.croqui_model.obter_croqui_readonly()
        assert len(croqui_rec.paginas.regras.subpaginas) == 1
        assert len(croqui_rec.setores_ou_grupos) == 1
        assert croqui_rec.setores_ou_grupos[0].setor.conteudo.nome == "Setor Final"
        assert janela2.historico.obter_pilha().count() == 3

        # 1º Undo: Desfaz a Ação 3 (Setor volta a ter o nome 'Setor 1')
        janela2.historico.desfazer()
        croqui_rec = janela2.croqui_model.obter_croqui_readonly()
        assert croqui_rec.setores_ou_grupos[0].setor.conteudo.nome == "Setor 1"

        # 2º Undo: Desfaz a Ação 2 (Remove o Setor adicionado)
        janela2.historico.desfazer()
        croqui_rec = janela2.croqui_model.obter_croqui_readonly()
        assert len(croqui_rec.setores_ou_grupos) == 0

        # 3º Undo: Desfaz a Ação 1 (Remove a Página adicionada)
        janela2.historico.desfazer()
        croqui_rec = janela2.croqui_model.obter_croqui_readonly()
        assert len(croqui_rec.paginas.regras.subpaginas) == 0
        assert not janela2.historico.obter_pilha().canUndo()

        janela2._forcar_fechamento = True
        janela2.close()


def test_recuperacao_crash_edicao_repeated_creditos_com_undo_visual_imediato(qtbot, tmp_path):
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit

    from editor.core.workspace import ExperimentalWorkspace
    from scripts.migrador import obter_ultima_versao_migracao

    pasta_croqui = tmp_path / "croqui_creditos"
    pasta_db = pasta_croqui / "database"
    pasta_db.mkdir(parents=True)
    (pasta_db / "croqui.yaml").write_text(
        f"id: teste_cred\nnome: Meu Croqui\nultima_migracao: {obter_ultima_versao_migracao()}\ncreditos:\n  - Autor Original\n",
        encoding="utf-8",
    )

    ws1 = ExperimentalWorkspace(pasta_croqui)
    janela1 = JanelaPrincipal(workspace=ws1)
    qtbot.addWidget(janela1)

    form1 = janela1.pagina_dados.editor_dados.form_padrao

    # Ação 1: Digita em 'nome'
    nome_le = [w for w in form1.findChildren(QLineEdit) if w.property("protobuf_field") == "nome"][
        0
    ]
    QTest.keyClicks(nome_le, " Oficial")

    # Ação 2: Digita em 'cidade'
    cidade_le = [
        w for w in form1.findChildren(QLineEdit) if w.property("protobuf_field") == "cidade"
    ][0]
    QTest.keyClicks(cidade_le, "Igarape")

    # Ação 3: Digita no primeiro item de 'creditos'
    cred_le = [
        w for w in form1.findChildren(QLineEdit) if w.property("protobuf_field") == "creditos[0]"
    ][0]
    QTest.keyClicks(cred_le, " Extra")

    assert nome_le.text() == "Meu Croqui Oficial"
    assert cidade_le.text() == "Igarape"
    assert cred_le.text() == "Autor Original Extra"
    assert janela1.historico.obter_pilha().count() == 3

    # Simula crash abrupto
    janela1._forcar_fechamento = True
    janela1.close()

    # Reabre com recuperação
    ws2 = ExperimentalWorkspace(pasta_croqui)
    with patch.object(JanelaPrincipal, "_perguntar_recuperacao_sessao", return_value=True):
        janela2 = JanelaPrincipal(workspace=ws2)
        qtbot.addWidget(janela2)

        form2 = janela2.pagina_dados.editor_dados.form_padrao
        nome_le2 = [
            w for w in form2.findChildren(QLineEdit) if w.property("protobuf_field") == "nome"
        ][0]
        cidade_le2 = [
            w for w in form2.findChildren(QLineEdit) if w.property("protobuf_field") == "cidade"
        ][0]
        cred_le2 = [
            w
            for w in form2.findChildren(QLineEdit)
            if w.property("protobuf_field") == "creditos[0]"
        ][0]

        assert nome_le2.text() == "Meu Croqui Oficial"
        assert cidade_le2.text() == "Igarape"
        assert cred_le2.text() == "Autor Original Extra"
        assert janela2.historico.obter_pilha().count() == 3

        # 1º Undo: Desfaz a Ação 3 (Crédito volta visualmente para 'Autor Original')
        janela2.historico.desfazer()
        assert cred_le2.text() == "Autor Original"
        assert cidade_le2.text() == "Igarape"
        assert nome_le2.text() == "Meu Croqui Oficial"

        # 2º Undo: Desfaz a Ação 2 (Cidade volta para vazia)
        janela2.historico.desfazer()
        assert cidade_le2.text() == ""
        assert cred_le2.text() == "Autor Original"
        assert nome_le2.text() == "Meu Croqui Oficial"

        # 3º Undo: Desfaz a Ação 1 (Nome volta para 'Meu Croqui')
        janela2.historico.desfazer()
        assert nome_le2.text() == "Meu Croqui"
        assert cidade_le2.text() == ""
        assert cred_le2.text() == "Autor Original"
        assert not janela2.historico.obter_pilha().canUndo()

        janela2._forcar_fechamento = True
        janela2.close()


def test_on_salvar_erro_delega_para_exibir_dialogo_erro_salvamento(janela_principal):
    janela = janela_principal
    janela._salvando = True

    with patch(
        "editor.views.dialogo_erro_salvamento.exibir_dialogo_erro_salvamento"
    ) as mock_exibir:
        janela._on_salvar_erro("Erro de compilação teste", "Traceback detalhado teste")

        assert janela._salvando is False
        mock_exibir.assert_called_once_with(
            janela, "Erro de compilação teste", "Traceback detalhado teste"
        )


def test_salvar_croqui_trata_excecao_e_delega_dialogo(janela_principal):
    janela = janela_principal
    janela.workspace = MagicMock()
    janela.croqui_data = {"id": "teste"}

    with patch(
        "editor.core.worker.TarefaSalvamento",
        side_effect=RuntimeError("Falha ao instanciar thread"),
    ):
        with patch(
            "editor.views.dialogo_erro_salvamento.exibir_dialogo_erro_salvamento"
        ) as mock_exibir:
            janela.salvar_croqui()
            mock_exibir.assert_called_once()
            args, _ = mock_exibir.call_args
            assert args[0] == janela
            assert isinstance(args[1], RuntimeError)
            assert "Falha ao instanciar thread" in str(args[1])


@patch(
    "editor.legacy_views.area_principal.QCoreApplication.applicationVersion", return_value="0.3.3"
)
@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_atualizar_titulo_canal_beta(mock_carregar, mock_version, qtbot, monkeypatch):
    """Garante que o título da janela principal exiba (Beta) quando executando no canal Beta."""
    monkeypatch.setenv("ARESTA_CANAL", "beta")
    from editor.legacy_views.area_principal import JanelaPrincipal

    workspace_mock = MagicMock()
    workspace_mock.obter_tag_titulo.return_value = "Bocaina Park (Esportivas)"

    janela = JanelaPrincipal(workspace=workspace_mock)
    qtbot.addWidget(janela)

    janela.croqui_data = {"nome": "setor_ensolarado.md"}
    janela.historico.obter_pilha().isClean = MagicMock(return_value=True)

    janela.atualizar_titulo()
    assert (
        janela.windowTitle()
        == "Editor Aresta (Beta) v0.3.3 - Bocaina Park (Esportivas) - setor_ensolarado.md"
    )
    janela.close()


@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_janela_principal_logo_e_icone_canal_beta(mock_carregar, qtbot, monkeypatch):
    """Garante que a barra superior e o ícone da janela principal utilizem o logo azul no canal Beta."""
    monkeypatch.setenv("ARESTA_CANAL", "beta")
    from editor.legacy_views.area_principal import JanelaPrincipal

    janela = JanelaPrincipal()
    qtbot.addWidget(janela)

    pixmap = janela.espacador_superior.pixmap()
    assert pixmap is not None
    assert not pixmap.isNull()

    # O logo Beta (#4196e9) possui tom predominantemente azul, enquanto o padrão (#e95441) é vermelho/laranja
    img = pixmap.toImage()
    cor_centro = img.pixelColor(img.width() // 2, img.height() // 2)
    assert cor_centro.blue() > cor_centro.red(), (
        f"Esperado azul > vermelho, obteve {cor_centro.name()}"
    )

    icone = janela.windowIcon()
    assert not icone.isNull()
    janela.close()


def test_pagina_mapas_carregamento_sob_demanda(qtbot):
    """Garante que WidgetEditorMapas não é criado na inicialização de PaginaMapas."""
    from editor.legacy_views.area_principal import PaginaMapas

    pagina = PaginaMapas()
    qtbot.addWidget(pagina)
    assert pagina.editor is None

    model_mock = MagicMock()
    undo_mock = MagicMock()
    pagina.carregar_mapas(model_mock, undo_mock)
    assert pagina.editor is None

    editor = pagina.garantir_editor_criado()
    assert editor is not None
    assert pagina.editor is editor


def test_pagina_betas_carregamento_sob_demanda(qtbot):
    """Garante que PainelCuradoria não é criado na inicialização de PaginaBetas."""
    from editor.legacy_views.area_principal import PaginaBetas

    pagina = PaginaBetas()
    qtbot.addWidget(pagina)
    assert pagina.painel is None

    painel = pagina.garantir_painel_criado()
    assert painel is not None
    assert pagina.painel is painel


def test_janela_principal_lazy_loading_mapas_ao_trocar_pagina(criar_janela):
    """Garante que JanelaPrincipal só instancia o editor de mapas ao navegar para a aba."""
    janela = criar_janela()
    assert janela.pagina_mapas.editor is None
    assert janela.pagina_betas.painel is None

    janela._trocar_pagina(3)
    assert janela.pagina_mapas.editor is not None


def test_on_salvar_sucesso_com_erros_de_compilacao_define_clean_e_alimenta_compilacao_controller(
    janela_principal,
):
    """Garante que _on_salvar_sucesso define setClean e alimenta compilacao_controller mesmo com erros."""
    from pathlib import Path
    from unittest.mock import MagicMock

    janela = janela_principal
    janela._salvando = True
    janela.compilacao_controller = MagicMock()
    janela.exibir_notificacao = MagicMock()

    erros = ["Erro de sintaxe no croqui.yaml", "Aviso: via sem grau"]
    undo_idx = janela.historico.obter_pilha().index()

    janela._on_salvar_sucesso(
        caminho_retornado=Path("/fake/path"),
        erros=erros,
        houve_renomeacao=False,
        undo_index=undo_idx,
        database_modificado=False,
    )

    assert janela._salvando is False
    assert janela.historico.obter_pilha().isClean()
    janela.compilacao_controller.processar_resultado.assert_called_once_with(erros)
    janela.exibir_notificacao.assert_called_once_with("Croqui salvo com avisos de compilação.")


def test_acao_sincronizar_desabilitada_em_local_mode(criar_janela, tmp_path):
    mock_ws = MagicMock()
    mock_ws.can_publish_pr.return_value = False
    mock_ws.obter_caminho_database.return_value = tmp_path
    janela = criar_janela(workspace=mock_ws)

    assert hasattr(janela, "acao_sincronizar")
    assert janela.acao_sincronizar.isEnabled() is False
    assert "local mode" in janela.acao_sincronizar.toolTip().lower()


def test_acao_sincronizar_desabilitada_sem_pr_branch(criar_janela, tmp_path):
    mock_ws = MagicMock()
    mock_ws.can_publish_pr.return_value = True
    mock_ws.ler_metadados_experimentais.return_value = {}
    mock_ws.obter_caminho_database.return_value = tmp_path
    janela = criar_janela(workspace=mock_ws)

    assert janela.acao_sincronizar.isEnabled() is False
    assert "nenhuma pull request" in janela.acao_sincronizar.toolTip().lower()


def test_acao_sincronizar_habilitada_com_pr_branch(criar_janela, tmp_path):
    mock_ws = MagicMock()
    mock_ws.can_publish_pr.return_value = True
    mock_ws.ler_metadados_experimentais.return_value = {"pull_request_branch": "edicao-bau-1234"}
    mock_ws.obter_caminho_database.return_value = tmp_path
    janela = criar_janela(workspace=mock_ws)

    assert janela.acao_sincronizar.isEnabled() is True
    assert "edicao-bau-1234" in janela.acao_sincronizar.toolTip()


def test_sincronizar_croqui_dispara_worker(criar_janela, tmp_path):
    mock_ws = MagicMock()
    mock_ws.can_publish_pr.return_value = True
    mock_ws.ler_metadados_experimentais.return_value = {"pull_request_branch": "edicao-bau-1234"}
    mock_ws.obter_caminho_database.return_value = tmp_path
    janela = criar_janela(workspace=mock_ws)
    janela.croqui_data = {"id": "bau"}

    with patch("editor.core.worker.TarefaSincronizacaoPR") as mock_tarefa_cls:
        instancia = MagicMock()
        mock_tarefa_cls.return_value = instancia
        janela.sincronizar_croqui(silencioso=False)

        mock_tarefa_cls.assert_called_once()
        instancia.start.assert_called_once()


def _criar_janela_com_workspace_sincronizavel(criar_janela, tmp_path, sufixo: str):
    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.serializacao_util import serializar_yaml
    from editor.core.servico_submissao_fake import ServicoSubmissaoFake
    from editor.core.servidor_celular_fake import ServidorCelularFake
    from editor.core.workspace import ExperimentalWorkspace
    from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake
    from scripts.migrador import obter_ultima_versao_migracao

    repo_base = tmp_path / f"repo_{sufixo}"
    repo_base.mkdir(parents=True, exist_ok=True)
    pasta_exp = tmp_path / f"exp_{sufixo}"
    pasta_db = pasta_exp / "database"
    pasta_db.mkdir(parents=True, exist_ok=True)
    (pasta_db / "croqui.yaml").write_text(
        serializar_yaml(
            {
                "id": "bau",
                "uid": "crq_bau_0001",
                "nome": "Pedra do Baú Inicial",
                "ultima_migracao": obter_ultima_versao_migracao(),
            }
        ),
        encoding="utf-8",
    )
    ws = ExperimentalWorkspace(pasta_exp)
    submissao_fake = ServicoSubmissaoFake(caminho_repo_base=repo_base)
    janela = criar_janela(
        workspace=ws,
        auth=GerenciadorSessaoFake(),
        iniciar_rede_mcp=False,
        servico_submissao=submissao_fake,
        fabrica_servidor_celular=ServidorCelularFake,
        servico_loja=AdaptadorPlataformaFake(diretorio_dados=tmp_path / f"loja_{sufixo}"),
    )
    return janela, ws, submissao_fake, pasta_db


def test_on_sincronizacao_conflito_exibe_dialogo_e_resolve_manter_local(criar_janela, tmp_path):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from editor.core.serializacao_util import serializar_yaml
    from editor.core.servico_submissao import ResultadoSincronizacao, StatusSincronizacao
    from editor.views.dialogos.dialogo_conflito_sincronizacao import DialogoConflitoSincronizacao
    from scripts.migrador import obter_ultima_versao_migracao

    janela, ws, submissao_fake, pasta_db = _criar_janela_com_workspace_sincronizavel(
        criar_janela, tmp_path, "conflito_local"
    )
    diario = ws.obter_diario()
    diario.gravar_comando_pendente({"classe": "CmdAlterarCampo", "valor_novo": "Antigo"})

    (pasta_db / "croqui.yaml").write_text(
        serializar_yaml(
            {
                "id": "bau",
                "uid": "crq_bau_0001",
                "nome": "Pedra do Baú Resolvida Local",
                "ultima_migracao": obter_ultima_versao_migracao(),
            }
        ),
        encoding="utf-8",
    )

    def _interagir_modais() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, DialogoConflitoSincronizacao):
            w.botao_manter_local.click()
        elif isinstance(w, QMessageBox):
            w.accept()

    timer = QTimer(janela)
    timer.timeout.connect(_interagir_modais)
    timer.start(10)
    try:
        janela._on_sincronizacao_conflito(
            resultado=ResultadoSincronizacao(
                status=StatusSincronizacao.CONFLITO,
                mensagem="Conflito",
                arquivos_conflito=["database/bau/croqui.yaml"],
            ),
            servico=submissao_fake,
            id_croqui="bau",
            nome_branch="edicao-bau-1234",
            caminho_db=pasta_db,
            sessao=None,
        )
        for _ in range(200):
            QApplication.processEvents()
            t_conf = getattr(janela, "_tarefa_resolucao_conflito", None)
            t_rec = getattr(janela, "_tarefa_recarregamento", None)
            if (
                submissao_fake.conflitos_resolvidos
                and (t_conf is None or not t_conf.isRunning())
                and (t_rec is None or not t_rec.isRunning())
                and janela.croqui_model.obter_croqui_readonly().nome
                == "Pedra do Baú Resolvida Local"
            ):
                break
            import time

            time.sleep(0.01)
    finally:
        timer.stop()

    assert submissao_fake.conflitos_resolvidos == [("bau", "edicao-bau-1234", True)]
    assert diario.ler_diario_pendente() == []
    assert janela.croqui_model.obter_croqui_readonly().nome == "Pedra do Baú Resolvida Local"


def test_on_sincronizacao_conflito_exibe_dialogo_e_resolve_usar_remoto(criar_janela, tmp_path):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from editor.core.serializacao_util import serializar_yaml
    from editor.core.servico_submissao import ResultadoSincronizacao, StatusSincronizacao
    from editor.views.dialogos.dialogo_conflito_sincronizacao import DialogoConflitoSincronizacao
    from scripts.migrador import obter_ultima_versao_migracao

    janela, ws, submissao_fake, pasta_db = _criar_janela_com_workspace_sincronizavel(
        criar_janela, tmp_path, "conflito_remoto"
    )
    diario = ws.obter_diario()
    diario.gravar_comando_pendente({"classe": "CmdAlterarCampo", "valor_novo": "Antigo"})

    (pasta_db / "croqui.yaml").write_text(
        serializar_yaml(
            {
                "id": "bau",
                "uid": "crq_bau_0001",
                "nome": "Pedra do Baú Do GitHub",
                "ultima_migracao": obter_ultima_versao_migracao(),
            }
        ),
        encoding="utf-8",
    )

    def _interagir_modais() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, DialogoConflitoSincronizacao):
            w.botao_usar_remoto.click()
        elif isinstance(w, QMessageBox):
            w.accept()

    timer = QTimer(janela)
    timer.timeout.connect(_interagir_modais)
    timer.start(10)
    try:
        janela._on_sincronizacao_conflito(
            resultado=ResultadoSincronizacao(
                status=StatusSincronizacao.CONFLITO,
                mensagem="Conflito",
                arquivos_conflito=["database/bau/croqui.yaml"],
            ),
            servico=submissao_fake,
            id_croqui="bau",
            nome_branch="edicao-bau-1234",
            caminho_db=pasta_db,
            sessao=None,
        )
        for _ in range(200):
            QApplication.processEvents()
            t_conf = getattr(janela, "_tarefa_resolucao_conflito", None)
            t_rec = getattr(janela, "_tarefa_recarregamento", None)
            if (
                submissao_fake.conflitos_resolvidos
                and (t_conf is None or not t_conf.isRunning())
                and (t_rec is None or not t_rec.isRunning())
                and janela.croqui_model.obter_croqui_readonly().nome == "Pedra do Baú Do GitHub"
            ):
                break
            import time

            time.sleep(0.01)
    finally:
        timer.stop()

    assert submissao_fake.conflitos_resolvidos == [("bau", "edicao-bau-1234", False)]
    assert diario.ler_diario_pendente() == []
    assert janela.croqui_model.obter_croqui_readonly().nome == "Pedra do Baú Do GitHub"


def test_on_sincronizacao_conflito_cancelar_nao_chama_resolver(criar_janela, tmp_path):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from editor.core.servico_submissao import ResultadoSincronizacao, StatusSincronizacao
    from editor.views.dialogos.dialogo_conflito_sincronizacao import DialogoConflitoSincronizacao

    janela, ws, submissao_fake, pasta_db = _criar_janela_com_workspace_sincronizavel(
        criar_janela, tmp_path, "conflito_cancelar"
    )
    diario = ws.obter_diario()
    diario.gravar_comando_pendente({"classe": "CmdAlterarCampo", "valor_novo": "Mantido"})

    def _interagir_modais() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, DialogoConflitoSincronizacao):
            w.botao_cancelar.click()

    timer = QTimer(janela)
    timer.timeout.connect(_interagir_modais)
    timer.start(10)
    try:
        janela._on_sincronizacao_conflito(
            resultado=ResultadoSincronizacao(
                status=StatusSincronizacao.CONFLITO,
                mensagem="Conflito",
                arquivos_conflito=["database/bau/croqui.yaml"],
            ),
            servico=submissao_fake,
            id_croqui="bau",
            nome_branch="edicao-bau-1234",
            caminho_db=pasta_db,
            sessao=None,
        )
    finally:
        timer.stop()

    assert submissao_fake.conflitos_resolvidos == []
    assert len(diario.ler_diario_pendente()) == 1


def test_on_sincronizacao_sucesso_nao_silencioso_exibe_messagebox(criar_janela, tmp_path):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from editor.core.serializacao_util import serializar_yaml
    from editor.core.servico_submissao import ResultadoSincronizacao, StatusSincronizacao
    from scripts.migrador import obter_ultima_versao_migracao

    janela, ws, _submissao_fake, pasta_db = _criar_janela_com_workspace_sincronizavel(
        criar_janela, tmp_path, "sucesso_dialogo"
    )
    diario = ws.obter_diario()
    diario.gravar_comando_pendente({"classe": "CmdAlterarCampo", "valor_novo": "Antigo"})

    (pasta_db / "croqui.yaml").write_text(
        serializar_yaml(
            {
                "id": "bau",
                "uid": "crq_bau_0001",
                "nome": "Sincronizado Manualmente",
                "ultima_migracao": obter_ultima_versao_migracao(),
            }
        ),
        encoding="utf-8",
    )

    exibiu_messagebox = False

    def _fechar_msgbox() -> None:
        nonlocal exibiu_messagebox
        w = QApplication.activeModalWidget()
        if isinstance(w, QMessageBox):
            exibiu_messagebox = True
            w.accept()

    timer = QTimer(janela)
    timer.timeout.connect(_fechar_msgbox)
    timer.start(10)
    try:
        janela._on_sincronizacao_sucesso(
            ResultadoSincronizacao(
                status=StatusSincronizacao.MESCLADO,
                mensagem="Sincronizado 100%",
                commit_merge="sha_ok",
            ),
            silencioso=False,
        )
        for _ in range(200):
            QApplication.processEvents()
            if exibiu_messagebox:
                break
            import time

            time.sleep(0.01)
    finally:
        timer.stop()

    assert exibiu_messagebox is True
    assert diario.ler_diario_pendente() == []
    assert janela.croqui_model.obter_croqui_readonly().nome == "Sincronizado Manualmente"


def test_pausar_retomar_disco_silencioso_conflito_e_schema_incompativel(criar_janela, tmp_path):
    """Valida pausa/retomada de disco, supressão do diálogo binário em modo silencioso e aviso de schema incompatível."""
    from PySide6.QtWidgets import QApplication

    from editor.core.monitor_inatividade import MonitorInatividade
    from editor.core.servico_submissao import ResultadoSincronizacao, StatusSincronizacao

    janela, _ws, submissao_fake, pasta_db = _criar_janela_com_workspace_sincronizavel(
        criar_janela, tmp_path, "silencioso_b1"
    )
    janela.monitor_inatividade = MonitorInatividade(timeout_ms=60000, parent=janela)
    janela.monitor_inatividade.iniciar()
    assert janela.monitor_inatividade.timer.isActive() is True

    # 1. Pausa bloqueia monitor de inatividade e salvar_croqui; retomada restaura
    janela.pausar_operacoes_disco()
    assert janela.monitor_inatividade.timer.isActive() is False
    janela.salvar_croqui()
    assert janela._salvando is False
    janela.retomar_operacoes_disco()
    assert janela.monitor_inatividade.timer.isActive() is True
    janela.monitor_inatividade.parar()

    # 2. Conflito em modo silencioso NÃO abre diálogo modal e emite notificação discreta
    notificacoes: list[str] = []
    janela.exibir_notificacao = notificacoes.append  # type: ignore[method-assign]
    janela._on_sincronizacao_conflito(
        resultado=ResultadoSincronizacao(
            status=StatusSincronizacao.CONFLITO,
            mensagem="Conflito silencioso",
            arquivos_conflito=["database/bau/croqui.yaml"],
        ),
        servico=submissao_fake,
        id_croqui="bau",
        nome_branch="edicao-bau-1234",
        caminho_db=pasta_db,
        sessao=None,
        silencioso=True,
    )
    assert QApplication.activeModalWidget() is None
    assert submissao_fake.conflitos_resolvidos == []
    assert any("conflitantes" in m.lower() for m in notificacoes)

    # 3. SCHEMA_INCOMPATIVEL em modo silencioso notifica e retoma operações de disco
    janela.pausar_operacoes_disco()
    janela._on_sincronizacao_schema_incompativel(
        ResultadoSincronizacao(
            status=StatusSincronizacao.SCHEMA_INCOMPATIVEL,
            mensagem="Migração 99 incompatível com o editor",
        ),
        silencioso=True,
    )
    assert janela._operacoes_disco_pausadas == 0
    assert any("99" in m for m in notificacoes)


def test_on_sincronizacao_sucesso_silencioso_exibe_notificacao(criar_janela, tmp_path):
    from PySide6.QtWidgets import QApplication

    from editor.core.serializacao_util import serializar_yaml
    from editor.core.servico_submissao import ResultadoSincronizacao, StatusSincronizacao
    from scripts.migrador import obter_ultima_versao_migracao

    janela, ws, _submissao_fake, pasta_db = _criar_janela_com_workspace_sincronizavel(
        criar_janela, tmp_path, "sucesso_silencioso"
    )
    diario = ws.obter_diario()
    diario.gravar_comando_pendente({"classe": "CmdAlterarCampo", "valor_novo": "Antigo"})

    (pasta_db / "croqui.yaml").write_text(
        serializar_yaml(
            {
                "id": "bau",
                "uid": "crq_bau_0001",
                "nome": "Sincronizado Silenciosamente",
                "ultima_migracao": obter_ultima_versao_migracao(),
            }
        ),
        encoding="utf-8",
    )

    janela._on_sincronizacao_sucesso(
        ResultadoSincronizacao(
            status=StatusSincronizacao.MESCLADO,
            mensagem="Sincronizado em segundo plano",
            commit_merge="sha_silencioso",
        ),
        silencioso=True,
    )
    for _ in range(200):
        QApplication.processEvents()
        t_rec = getattr(janela, "_tarefa_recarregamento", None)
        if (
            t_rec is None or not t_rec.isRunning()
        ) and janela.croqui_model.obter_croqui_readonly().nome == "Sincronizado Silenciosamente":
            break
        import time

        time.sleep(0.01)

    assert diario.ler_diario_pendente() == []
    assert janela.croqui_model.obter_croqui_readonly().nome == "Sincronizado Silenciosamente"


def test_on_sincronizacao_aviso_nao_silencioso_exibe_messagebox(janela_principal):
    janela = janela_principal
    with patch("PySide6.QtWidgets.QMessageBox.information") as mock_info:
        janela._on_sincronizacao_aviso("Já atualizado", silencioso=False)
        mock_info.assert_called_once()


def test_on_sincronizacao_erro_nao_silencioso_exibe_warning(janela_principal):
    janela = janela_principal
    with patch("PySide6.QtWidgets.QMessageBox.warning") as mock_warn:
        janela._on_sincronizacao_erro("Falha de rede", silencioso=False)
        mock_warn.assert_called_once()


def test_carregar_croqui_com_pr_branch_dispara_sincronizacao_silenciosa(criar_janela, tmp_path):
    mock_ws = MagicMock()
    mock_ws.can_publish_pr.return_value = True
    mock_ws.ler_metadados_experimentais.return_value = {"pull_request_branch": "edicao-bau-1234"}

    caminho_yaml = tmp_path / "croqui.yaml"
    caminho_yaml.write_text("id: bau\nnome: Bau\n", encoding="utf-8")
    mock_ws.obter_caminho_database.return_value = tmp_path

    with patch.object(JanelaPrincipal, "sincronizar_croqui") as mock_sinc:
        janela = criar_janela(workspace=mock_ws)
        mock_sinc.assert_called_with(silencioso=True)


def test_janela_principal_integra_servidor_mcp_e_dialogo_conexao(
    qtbot, criar_janela, tmp_path
) -> None:
    """Verifica a ação Conectar Agente de IA (MCP)..., o registro de ferramentas e o ciclo de vida do ServidorMCP."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from editor.core.workspace import LocalRepoWorkspace
    from editor.views.dialogos.dialogo_conexao_mcp import DialogoConexaoMcp

    pasta_croqui = tmp_path / "croqui_mcp"
    pasta_croqui.mkdir(parents=True, exist_ok=True)
    (pasta_croqui / "croqui.yaml").write_text("id: mcp_teste\nnome: Croqui MCP\n", encoding="utf-8")
    workspace = LocalRepoWorkspace(pasta_croqui)
    dir_sessao = tmp_path / "sessao_mcp"

    janela_mem = criar_janela(
        workspace=workspace,
        iniciar_rede_mcp=False,
        diretorio_sessao_mcp=dir_sessao,
    )
    assert janela_mem.servidor_mcp is not None
    assert not janela_mem.servidor_mcp.esta_ativo

    janela = criar_janela(
        workspace=workspace,
        iniciar_rede_mcp=True,
        diretorio_sessao_mcp=dir_sessao,
    )

    assert not hasattr(janela, "acao_mcp")
    assert hasattr(janela, "acao_agente_ia")
    assert janela.acao_agente_ia.isCheckable() is False
    assert janela.painel_agente_ia is None
    assert janela.gerenciador_agente_ia is None
    assert janela.acao_nav_navegacao.isVisible() is False
    assert janela.acao_nav_traducoes.isVisible() is True
    assert janela._obter_widget_alvo_mcp("navegacao") is None
    assert janela._obter_widget_alvo_mcp("traducoes") is not None
    assert janela.servidor_mcp is not None
    assert janela.servidor_mcp.esta_ativo

    # Verifica que as ferramentas de comandos, visão e ciclo de vida foram registradas
    resposta_tools = janela.servidor_mcp.processar_mensagem_jsonrpc(
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    )
    ferramentas = {f["name"] for f in resposta_tools["result"]["tools"]}
    assert "aresta_alterar_campo" in ferramentas
    assert "aresta_obter_esquema_proto" in ferramentas
    assert "aresta_listar_skills" in ferramentas
    assert "aresta_capturar_canvas" in ferramentas
    assert "aresta_compilar" in ferramentas
    assert "aresta_coletar_betas" in ferramentas
    assert "aresta_listar_betas_nao_scorados" in ferramentas

    # Verifica os callbacks de visão e seleção da JanelaPrincipal
    assert janela._obter_widget_alvo_mcp("painel") is not None
    assert janela._obter_widget_alvo_mcp("dados") is not None
    assert janela._obter_widget_alvo_mcp("imagens") is not None
    assert janela._obter_widget_alvo_mcp("mapas") is not None
    assert janela._obter_widget_alvo_mcp("janela") is janela

    selecao = janela._obter_selecao_mcp()
    assert selecao["pagina"] == "painel"

    # Aciona a ação de menu e fecha o DialogoConexaoMcp real via QTimer
    dialogos_abertos: list[DialogoConexaoMcp] = []

    def _fechar_dialogo_mcp() -> None:
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, DialogoConexaoMcp) and widget.isVisible():
                dialogos_abertos.append(widget)
                widget.btn_fechar.click()

    QTimer.singleShot(50, _fechar_dialogo_mcp)
    janela.acao_agente_ia.trigger()
    assert len(dialogos_abertos) == 1
    assert dialogos_abertos[0].servidor_ativo is True

    # Ao fechar a janela, o servidor MCP deve ser encerrado
    janela.close()
    assert janela.servidor_mcp is None


def test_janela_secundaria_exibe_porta_primaria_no_dialogo_mcp(
    criar_janela, tmp_path: Path
) -> None:
    """
    Quando duas janelas estão abertas simultaneamente compartilhando o diretório de sessão MCP,
    abrir Conectar Agente (MCP) na janela secundária deve exibir a porta da sessão primária.
    """
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from editor.core.workspace import LocalRepoWorkspace
    from editor.mcp.sessao import alocar_porta_mcp
    from editor.views.dialogos.dialogo_conexao_mcp import DialogoConexaoMcp

    dir_sessao = tmp_path / "sessao_multi"
    pasta_1 = tmp_path / "croqui_1"
    pasta_2 = tmp_path / "croqui_2"
    pasta_1.mkdir(parents=True)
    pasta_2.mkdir(parents=True)
    (pasta_1 / "croqui.yaml").write_text("id: croqui_1\nnome: Croqui 1\n", encoding="utf-8")
    (pasta_2 / "croqui.yaml").write_text("id: croqui_2\nnome: Croqui 2\n", encoding="utf-8")

    porta_primaria = alocar_porta_mcp()
    janela_1 = criar_janela(
        workspace=LocalRepoWorkspace(pasta_1),
        iniciar_rede_mcp=False,
        diretorio_sessao_mcp=dir_sessao,
    )
    janela_1.iniciar_servidor_mcp(
        porta_preferencial=porta_primaria,
        diretorio_sessao=dir_sessao,
        iniciar_rede=True,
    )
    janela_2 = criar_janela(
        workspace=LocalRepoWorkspace(pasta_2),
        iniciar_rede_mcp=False,
        diretorio_sessao_mcp=dir_sessao,
    )
    janela_2.iniciar_servidor_mcp(
        porta_preferencial=porta_primaria + 1,
        diretorio_sessao=dir_sessao,
        iniciar_rede=True,
    )

    try:
        assert janela_1.servidor_mcp is not None
        assert janela_2.servidor_mcp is not None
        assert janela_1.servidor_mcp.porta != janela_2.servidor_mcp.porta

        portas_exibidas: list[int] = []

        def _capturar_e_fechar() -> None:
            for widget in QApplication.topLevelWidgets():
                if isinstance(widget, DialogoConexaoMcp) and widget.isVisible():
                    portas_exibidas.append(widget.porta)
                    widget.btn_fechar.click()

        QTimer.singleShot(50, _capturar_e_fechar)
        janela_2.acao_agente_ia.trigger()

        assert portas_exibidas == [janela_1.servidor_mcp.porta]
    finally:
        janela_2.close()
        janela_1.close()


@patch("editor.legacy_views.area_principal.JanelaPrincipal.carregar_croqui")
def test_janela_principal_usa_dependencias_injetadas_submissao_loja_e_celular(
    mock_carregar, qtbot, tmp_path
) -> None:
    """Valida que JanelaPrincipal repassa servico_submissao, servico_loja e fabrica_servidor_celular injetados."""
    from PySide6.QtCore import QObject, Signal

    from editor.core.servico_submissao import ResultadoSincronizacao, StatusSincronizacao

    class _ServicoSubmissaoEspiao:
        def __init__(self) -> None:
            self.sincronizacoes: list[tuple[str, str]] = []

        def sincronizar_pr_remota(
            self, id_croqui: str, nome_branch: str, caminho_database_croqui, **kwargs
        ) -> ResultadoSincronizacao:
            self.sincronizacoes.append((id_croqui, nome_branch))
            return ResultadoSincronizacao(
                status=StatusSincronizacao.ATUALIZADO,
                mensagem="OK",
            )

    class _ServidorCelularEspiao(QObject):
        dispositivo_conectado = Signal()

        def __init__(self, pasta_compilado, jwt_token=None, parent=None) -> None:
            super().__init__(parent)
            self.pasta_compilado = pasta_compilado
            self.jwt_token = jwt_token
            self.porta = 9999
            self.codigo_sessao = "abcd1234"
            self.conectado = True
            self.iniciado = False
            self.parado = False

        def iniciar(self) -> None:
            self.iniciado = True

        def parar(self) -> None:
            self.parado = True

        def obter_url_previa_canonica(self) -> str:
            return "http://127.0.0.1:9999"

        def gerar_qr_code(self, url: str) -> bytes:
            return b""

    class _WorkspaceStub:
        caminho_raiz = tmp_path

        def can_publish_pr(self) -> bool:
            return True

        def ler_metadados_experimentais(self) -> dict[str, str]:
            return {"pull_request_branch": "sugestao-bau-123"}

        def obter_caminho_database(self):
            return tmp_path / "database"

        def obter_pasta_servidor_celular(self):
            return tmp_path / "compilado"

        def obter_tag_titulo(self) -> str:
            return "[Teste]"

    servico_submissao = _ServicoSubmissaoEspiao()
    servico_loja = object()
    instancias_celular: list[_ServidorCelularEspiao] = []

    def _fabrica_celular(pasta_compilado, jwt_token=None, parent=None):
        srv = _ServidorCelularEspiao(pasta_compilado, jwt_token=jwt_token, parent=parent)
        instancias_celular.append(srv)
        return srv

    janela = JanelaPrincipal(
        workspace=_WorkspaceStub(),
        servico_submissao=servico_submissao,
        servico_loja=servico_loja,
        fabrica_servidor_celular=_fabrica_celular,
    )
    qtbot.addWidget(janela)
    janela.croqui_data = {"id": "bau"}

    # 1. Publicar deve repassar servico_submissao e servico_loja para PublishController
    with patch("editor.controllers.publish_controller.PublishController") as mock_pub_cls:
        janela.publicar_croqui()
        kwargs_pub = mock_pub_cls.call_args[1]
        assert kwargs_pub["servico_submissao"] is servico_submissao
        assert kwargs_pub["servico_loja"] is servico_loja

    # 2. Sincronizar deve usar servico_submissao injetado sem instanciar ServicoSubmissao real
    with patch.object(janela, "_on_sincronizacao_aviso"):
        janela.sincronizar_croqui(silencioso=True)
        if janela._tarefa_sincronizacao is not None:
            janela._tarefa_sincronizacao.wait(2000)
    assert servico_submissao.sincronizacoes == [("bau", "sugestao-bau-123")]

    # 3. Abrir diálogo de celular deve usar fabrica_servidor_celular injetada
    from PySide6.QtCore import QTimer

    QTimer.singleShot(30, lambda: janela.dialogo_celular and janela.dialogo_celular.accept())
    janela._abrir_dialogo_conexao_celular()
    assert len(instancias_celular) == 1
    assert instancias_celular[0].iniciado is True
    janela._encerrar_servidor_celular()
    assert instancias_celular[0].parado is True
    janela.close()


def test_fechar_janela_e_recarregar_pagina_dados_limpa_recursos_celular_e_timers_markdown(
    qtbot, tmp_path
) -> None:
    """Garante que recarregar PaginaDados cancela timers Markdown órfãos e fechar JanelaPrincipal encerra servidor celular e monitor de inatividade."""
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated.croqui_pb2 import Setor
    from editor.controllers.croqui_controller import CroquiController
    from editor.core.servidor_celular_fake import ServidorCelularFake
    from editor.legacy_views.area_principal import JanelaPrincipal, PaginaDados
    from editor.models.croqui_model import CroquiModel
    from editor.views.widget_editor_dados import WidgetEditorMarkdown

    # 1. PaginaDados.carregar_dados deve cancelar temporizador de coalescência pendente do editor substituído
    pagina = PaginaDados()
    qtbot.addWidget(pagina)
    setor1 = Setor(uid="setr0000000001", nome="Setor 1", descricao="Inicial")
    model1 = CroquiModel(setor1)
    ctrl1 = CroquiController(model1, QUndoStack())
    pagina.carregar_dados(model1, ctrl1)

    idx_raiz = pagina.editor_dados.tree_model.index(0, 0)
    pagina.editor_dados.form_padrao.load_node(idx_raiz.internalPointer())
    w_md_antigo = pagina.editor_dados.form_padrao.currentWidget().findChild(WidgetEditorMarkdown)
    assert w_md_antigo is not None
    w_md_antigo.editor.setPlainText("Edicao antes de recarregar")
    assert w_md_antigo.temporizador.esta_ativo() is True

    setor2 = Setor(uid="setr0000000002", nome="Setor 2", descricao="Novo")
    model2 = CroquiModel(setor2)
    ctrl2 = CroquiController(model2, QUndoStack())
    pagina.carregar_dados(model2, ctrl2)
    assert w_md_antigo.temporizador.esta_ativo() is False

    # 2. Fechar JanelaPrincipal deve encerrar servidor_celular e monitor_inatividade ativos
    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.workspace import ExperimentalWorkspace

    pasta_exp = tmp_path / "001_teste_celular"
    (pasta_exp / "database").mkdir(parents=True, exist_ok=True)
    ws = ExperimentalWorkspace(pasta_exp)

    janela = JanelaPrincipal(
        workspace=ws,
        auth=GerenciadorSessaoFake(),
        fabrica_servidor_celular=ServidorCelularFake,
    )
    qtbot.addWidget(janela)
    QTimer.singleShot(20, lambda: janela.dialogo_celular and janela.dialogo_celular.accept())
    janela._abrir_dialogo_conexao_celular()
    assert janela.servidor_celular is not None
    assert janela.monitor_inatividade is not None

    janela.close()
    assert janela.servidor_celular is None
    assert janela.monitor_inatividade is None


def test_janela_principal_aba_betas_visivel_e_foco_requisitado_navega_para_escalada(
    criar_janela,
) -> None:
    """Valida que a aba Betas está visível e que _on_foco_requisitado('page:betas/<uid>') abre e filtra o PainelCuradoria."""
    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel

    janela = criar_janela()
    assert janela.acao_nav_betas.isVisible() is True

    croqui = croqui_pb2.Croqui(uid="croqui_1", nome="Croqui Betas")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_1"
    setor.nome = "Setor 1"
    esc = setor.escaladas.add(uid="esc_alvo")
    esc.via_esportiva.nome = "Via Alvo"

    model = CroquiModel(croqui)
    ctrl = CroquiController(model, QUndoStack())
    janela.pagina_betas.carregar_betas(model=model, controller=ctrl)

    janela._on_foco_requisitado("page:betas/esc_alvo")
    assert janela.stack.currentWidget() is janela.pagina_betas
    assert janela.pagina_betas.painel is not None
    assert janela.pagina_betas.painel.filtro_escalada_uid == "esc_alvo"


def test_janela_principal_foco_requisitado_navega_entre_painel_e_dados(
    criar_janela,
) -> None:
    """Valida que _on_foco_requisitado('page:dados/...') e ('page:painel') alternam entre PaginaDados e PaginaPainel."""
    janela = criar_janela()
    assert janela.stack.currentWidget() is janela.pagina_painel

    janela._on_foco_requisitado("page:dados/node:root/node:Croqui")
    assert janela.stack.currentWidget() is janela.pagina_dados

    janela._on_foco_requisitado("page:painel")
    assert janela.stack.currentWidget() is janela.pagina_painel


def test_janela_principal_close_encerra_workers_e_fatias_de_pagina_betas(
    criar_janela, tmp_path: Path
) -> None:
    """
    Garante que ao fechar a JanelaPrincipal (normal ou _forcar_fechamento), os worker threads
    thumb_aresta e fatias pendentes do PainelCuradoria em PaginaBetas são encerrados sem vazar threads.
    """

    from PySide6.QtGui import QUndoStack

    from aresta_api.proto.generated import beta_pb2, croqui_pb2
    from coleta_de_betas.curadoria.provedor_imagem_aresta import ProvedorImagemAresta
    from coleta_de_betas.extratores.cliente_http_fake import ClienteHttpFake
    from editor.controllers.croqui_controller import CroquiController
    from editor.models.croqui_model import CroquiModel

    janela = criar_janela()
    croqui = croqui_pb2.Croqui(uid="croqui_leak", nome="Croqui Leak")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_1"
    setor.nome = "Setor 1"
    esc = setor.escaladas.add(uid="esc_1")
    esc.via_esportiva.nome = "Via 1"
    cur = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_1")
    for i in range(12):
        cand = cur.betas_nao_revisados.add()
        cand.midia.url = f"https://www.youtube.com/watch?v=leak_{i:02d}"
        cand.midia.titulo = f"Beta {i}"
        cand.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
        cand.resultado_llm.llm_confidence_score = 80

    model = CroquiModel(croqui)
    ctrl = CroquiController(model, QUndoStack())
    painel = janela.pagina_betas.garantir_painel_criado()
    painel.provedor_imagem = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache_close",
        cliente_http=ClienteHttpFake(),
    )
    janela.pagina_betas.carregar_betas(model=model, controller=ctrl)
    assert painel.provedor_imagem._executor is not None
    threads_deste_provedor = list(painel.provedor_imagem._executor._threads)

    janela._forcar_fechamento = True
    janela.close()

    assert painel.provedor_imagem._executor is None
    assert all(not t.is_alive() for t in threads_deste_provedor)


def test_carregar_croqui_invalida_diarios_quando_migracao_executa_e_preserva_sem_migracao(
    qtbot, tmp_path: Path
) -> None:
    """
    Garante sem mocks internos que:
    1. Quando aplicar_migracoes executa uma migração real na abertura do croqui, diario_salvo.bin e
       diario_pendente.bin obsoletos são invalidados e nenhum diálogo de recuperação é exibido;
    2. Quando nenhuma migração é necessária, diario_salvo.bin é preservado e carregado na QUndoStack.
    """
    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.serializacao_util import serializar_yaml
    from editor.core.servico_submissao_fake import ServicoSubmissaoFake
    from editor.core.servidor_celular_fake import ServidorCelularFake
    from editor.core.workspace import ExperimentalWorkspace
    from editor.legacy_views.area_principal import JanelaPrincipal
    from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake
    from scripts.migrador import obter_ultima_versao_migracao

    ultima_versao = obter_ultima_versao_migracao()
    repo_base = tmp_path / "repo_base"
    repo_base.mkdir(parents=True, exist_ok=True)

    # Caso 1: Croqui com ultima_migracao desatualizada (dispara migração real!)
    pasta_exp_migrado = tmp_path / "exp_migrado"
    pasta_db_migrado = pasta_exp_migrado / "database"
    pasta_db_migrado.mkdir(parents=True, exist_ok=True)
    (pasta_db_migrado / "croqui.yaml").write_text(
        serializar_yaml(
            {
                "id": "br_mg_teste_migracao",
                "nome": "Croqui Pré-Migração",
                "ultima_migracao": ultima_versao - 1,
                "picos": [{"nome": "Pico Pré"}],
            }
        ),
        encoding="utf-8",
    )
    ws_migrado = ExperimentalWorkspace(pasta_exp_migrado)
    diario_migrado = ws_migrado.obter_diario()
    diario_migrado.gravar_comando_pendente(
        {
            "classe": "CmdAlterarCampo",
            "caminho_msg": "picos.0.inexistente_pos_migracao",
            "campo_nome": "nome",
            "valor_antigo": "A",
            "valor_novo": "B",
        }
    )
    diario_migrado.consolidar_salvamento()
    diario_migrado.gravar_comando_pendente(
        {
            "classe": "CmdAlterarCampo",
            "caminho_msg": "",
            "campo_nome": "nome",
            "valor_antigo": "Croqui Pré-Migração",
            "valor_novo": "Pendente Obsoleto",
        }
    )

    janela1 = JanelaPrincipal(
        workspace=ws_migrado,
        auth=GerenciadorSessaoFake(),
        iniciar_rede_mcp=False,
        servico_submissao=ServicoSubmissaoFake(caminho_repo_base=repo_base),
        fabrica_servidor_celular=ServidorCelularFake,
        servico_loja=AdaptadorPlataformaFake(diretorio_dados=tmp_path / "loja1"),
    )
    qtbot.addWidget(janela1)

    assert diario_migrado.ler_diario_salvo() == []
    assert diario_migrado.ler_diario_pendente() == []
    assert janela1.historico.obter_pilha().count() == 0
    janela1._forcar_fechamento = True
    janela1.close()

    # Caso 2: Croqui já na última migração (preserva diario_salvo.bin!)
    pasta_exp_atual = tmp_path / "exp_atual"
    pasta_db_atual = pasta_exp_atual / "database"
    pasta_db_atual.mkdir(parents=True, exist_ok=True)
    (pasta_db_atual / "croqui.yaml").write_text(
        serializar_yaml(
            {
                "id": "br_mg_teste_atual",
                "uid": "crq_atual_0001",
                "nome": "Croqui Atualizado",
                "ultima_migracao": ultima_versao,
            }
        ),
        encoding="utf-8",
    )
    ws_atual = ExperimentalWorkspace(pasta_exp_atual)
    diario_atual = ws_atual.obter_diario()
    diario_atual.gravar_comando_pendente(
        {
            "classe": "CmdAlterarCampo",
            "caminho_msg": "",
            "campo_nome": "nome",
            "valor_antigo": "Croqui Antigo",
            "valor_novo": "Croqui Atualizado",
        }
    )
    diario_atual.consolidar_salvamento()

    janela2 = JanelaPrincipal(
        workspace=ws_atual,
        auth=GerenciadorSessaoFake(),
        iniciar_rede_mcp=False,
        servico_submissao=ServicoSubmissaoFake(caminho_repo_base=repo_base),
        fabrica_servidor_celular=ServidorCelularFake,
        servico_loja=AdaptadorPlataformaFake(diretorio_dados=tmp_path / "loja2"),
    )
    qtbot.addWidget(janela2)

    assert len(diario_atual.ler_diario_salvo()) == 1
    assert janela2.historico.obter_pilha().count() == 1
    janela2._forcar_fechamento = True
    janela2.close()

    # Caso 3: Croqui já atualizado no disco via Git (houve_migracao == False), mas com diário de versão anterior
    pasta_exp_divergente = tmp_path / "exp_divergente"
    pasta_db_divergente = pasta_exp_divergente / "database"
    pasta_db_divergente.mkdir(parents=True, exist_ok=True)
    (pasta_db_divergente / "croqui.yaml").write_text(
        serializar_yaml(
            {
                "id": "br_mg_teste_divergente",
                "uid": "crq_diverg_001",
                "nome": "Croqui Sincronizado Externamente",
                "ultima_migracao": ultima_versao,
            }
        ),
        encoding="utf-8",
    )
    ws_divergente = ExperimentalWorkspace(pasta_exp_divergente)
    diario_divergente = ws_divergente.obter_diario()
    diario_divergente.definir_ultima_migracao(ultima_versao - 1)
    diario_divergente.gravar_comando_pendente(
        {
            "classe": "CmdAlterarCampo",
            "caminho_msg": "picos.0",
            "campo_nome": "nome",
            "valor_antigo": "A",
            "valor_novo": "B",
        }
    )
    diario_divergente.consolidar_salvamento()
    diario_divergente.gravar_comando_pendente(
        {
            "classe": "CmdAlterarCampo",
            "caminho_msg": "picos.0",
            "campo_nome": "cidade",
            "valor_antigo": "X",
            "valor_novo": "Y",
        }
    )

    janela3 = JanelaPrincipal(
        workspace=ws_divergente,
        auth=GerenciadorSessaoFake(),
        iniciar_rede_mcp=False,
        servico_submissao=ServicoSubmissaoFake(caminho_repo_base=repo_base),
        fabrica_servidor_celular=ServidorCelularFake,
        servico_loja=AdaptadorPlataformaFake(diretorio_dados=tmp_path / "loja3"),
    )
    qtbot.addWidget(janela3)

    assert diario_divergente.ler_diario_salvo() == []
    assert diario_divergente.ler_diario_pendente() == []
    assert janela3.historico.obter_pilha().count() == 0
    janela3._forcar_fechamento = True
    janela3.close()


def test_sincronizacao_externa_mesclada_invalida_diarios_e_recarrega_croqui_sem_recursao(
    qtbot, tmp_path
):
    """
    Valida que quando uma sincronização de PR mescla alterações externas no disco,
    os diários locais (salvo e pendente) e a pilha de Undo são invalidados e o CroquiModel
    inteiro é recarregado sem disparar recursão infinita de sincronização remota.
    """
    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.serializacao_util import serializar_yaml
    from editor.core.servico_submissao import ResultadoSincronizacao, StatusSincronizacao
    from editor.core.servico_submissao_fake import ServicoSubmissaoFake
    from editor.core.servidor_celular_fake import ServidorCelularFake
    from editor.core.workspace import ExperimentalWorkspace
    from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake
    from scripts.migrador import obter_ultima_versao_migracao

    ultima_versao = obter_ultima_versao_migracao()
    repo_base = tmp_path / "repo_sync"
    repo_base.mkdir(parents=True, exist_ok=True)

    pasta_exp = tmp_path / "exp_sync"
    pasta_db = pasta_exp / "database"
    pasta_db.mkdir(parents=True, exist_ok=True)
    (pasta_db / "croqui.yaml").write_text(
        serializar_yaml(
            {
                "id": "br_mg_sync_teste",
                "uid": "crq_sync_0001",
                "nome": "Nome Antes do Merge",
                "ultima_migracao": ultima_versao,
            }
        ),
        encoding="utf-8",
    )

    ws = ExperimentalWorkspace(pasta_exp)
    diario = ws.obter_diario()
    diario.gravar_comando_pendente(
        {
            "classe": "CmdAlterarCampo",
            "caminho_msg": "",
            "campo_nome": "nome",
            "valor_antigo": "Inicial",
            "valor_novo": "Nome Antes do Merge",
        }
    )
    diario.consolidar_salvamento()

    auth_fake = GerenciadorSessaoFake()
    submissao_fake = ServicoSubmissaoFake(caminho_repo_base=repo_base)

    janela = JanelaPrincipal(
        workspace=ws,
        auth=auth_fake,
        iniciar_rede_mcp=False,
        servico_submissao=submissao_fake,
        fabrica_servidor_celular=ServidorCelularFake,
        servico_loja=AdaptadorPlataformaFake(diretorio_dados=tmp_path / "loja_sync"),
    )
    qtbot.addWidget(janela)
    tarefa_sync = getattr(janela, "_tarefa_sincronizacao", None)
    if tarefa_sync is not None:
        tarefa_sync.wait(2000)

    # Faz uma edição pendente local antes de chegar um merge remoto
    janela.croqui_controller.alterar_campo(
        janela.croqui_model.obter_croqui_readonly(),
        campo_nome="nome",
        valor_novo="Edição Local Efêmera",
    )
    janela.historico.flush_diario_pendente()
    assert len(diario.ler_diario_salvo()) == 1
    assert len(diario.ler_diario_pendente()) == 1

    # Simula gravação externa no disco trazida pelo merge remoto e dispara callback
    (pasta_db / "croqui.yaml").write_text(
        serializar_yaml(
            {
                "id": "br_mg_sync_teste",
                "uid": "crq_sync_0001",
                "nome": "Nome Trazido Pelo Merge Remoto",
                "ultima_migracao": ultima_versao,
            }
        ),
        encoding="utf-8",
    )
    janela._on_sincronizacao_sucesso(
        ResultadoSincronizacao(
            status=StatusSincronizacao.MESCLADO,
            mensagem="Commits mesclados.",
            commit_merge="sha_remoto_123",
        ),
        silencioso=True,
    )
    qtbot.waitUntil(
        lambda: (
            janela.croqui_model.obter_croqui_readonly().nome == "Nome Trazido Pelo Merge Remoto"
        ),
        timeout=5000,
    )

    assert diario.ler_diario_salvo() == []
    assert diario.ler_diario_pendente() == []
    assert janela.historico.obter_pilha().count() == 0
    assert janela.croqui_model.obter_croqui_readonly().nome == "Nome Trazido Pelo Merge Remoto"
    janela._forcar_fechamento = True
    janela.close()


def test_janela_principal_ciclo_vida_trava_por_croqui_e_renomeacao(
    qtbot, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Valida em modo real (sem mocks internos) que duas JanelaPrincipal com croquis distintos
    coexistem, cada uma responde à sua própria trava IPC, atualiza a trava ao renomear o ID
    no salvamento e libera a trava ao fechar.
    """
    import uuid

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QDialog

    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.instancia_unica import verificar_croqui_ja_aberto
    from editor.core.servidor_celular_fake import ServidorCelularFake
    from editor.core.storage import GerenciadorCaminhos
    from editor.core.workspace import ExperimentalWorkspace
    from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake

    monkeypatch.setenv("ARESTA_PREFIXO_IPC", f"JanTrava_{uuid.uuid4().hex[:8]}_")
    storage = GerenciadorCaminhos(diretorio_base=tmp_path / "appdata")
    storage.inicializar_diretorios()
    gerenciador = GerenciadorCroquiExperimental(storage)

    pasta_a = gerenciador.criar_novo_croqui("croqui_trava_a", "Pico A", "MG", "Autor Teste")
    pasta_b = gerenciador.criar_novo_croqui("croqui_trava_b", "Pico B", "SP", "Autor Teste")

    janela_a = JanelaPrincipal(
        storage=storage,
        auth=GerenciadorSessaoFake(),
        workspace=ExperimentalWorkspace(pasta_a),
        iniciar_rede_mcp=False,
        ativar_trava_croqui=True,
        fabrica_servidor_celular=ServidorCelularFake,
        servico_loja=AdaptadorPlataformaFake(diretorio_dados=tmp_path / "loja_a"),
    )
    janela_b = JanelaPrincipal(
        storage=storage,
        auth=GerenciadorSessaoFake(),
        workspace=ExperimentalWorkspace(pasta_b),
        iniciar_rede_mcp=False,
        ativar_trava_croqui=True,
        fabrica_servidor_celular=ServidorCelularFake,
        servico_loja=AdaptadorPlataformaFake(diretorio_dados=tmp_path / "loja_b"),
    )
    qtbot.addWidget(janela_a)
    qtbot.addWidget(janela_b)

    modais_inesperados: list[str] = []
    watchdog_modais = QTimer(janela_a)
    watchdog_modais.setInterval(25)

    def _fechar_modal_inesperado() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, QDialog):
            modais_inesperados.append(modal.windowTitle())
            modal.reject()

    watchdog_modais.timeout.connect(_fechar_modal_inesperado)
    watchdog_modais.start()

    try:
        janela_a.setWindowState(Qt.WindowState.WindowMinimized)
        janela_b.setWindowState(Qt.WindowState.WindowMinimized)
        assert janela_a.isMinimized() is True
        assert janela_b.isMinimized() is True

        # Ping no croqui A restaura apenas a janela A
        assert verificar_croqui_ja_aberto("croqui_trava_a", timeout_ms=500) is True
        assert janela_a.isMinimized() is False
        assert janela_b.isMinimized() is True

        # Ping no croqui B restaura a janela B
        assert verificar_croqui_ja_aberto("croqui_trava_b", timeout_ms=500) is True
        assert janela_b.isMinimized() is False

        # Renomear ID no salvamento migra a trava para o novo ID
        assert janela_a.croqui_controller is not None and janela_a.croqui_model is not None
        janela_a.croqui_controller.alterar_campo(
            janela_a.croqui_model.obter_croqui_readonly(),
            campo_nome="id",
            valor_novo="croqui_trava_a_novo",
        )
        with qtbot.waitSignal(janela_a.salvamento_finalizado, timeout=10000):
            janela_a.salvar_croqui()

        assert modais_inesperados == []
        assert verificar_croqui_ja_aberto("croqui_trava_a", timeout_ms=80) is False
        assert verificar_croqui_ja_aberto("croqui_trava_a_novo", timeout_ms=500) is True

        # Chamada idempotente para o mesmo ID e para ID vazio mantém a trava ativa intacta
        srv_atual = janela_a.servidor_trava_croqui
        janela_a._atualizar_trava_croqui("croqui_trava_a_novo")
        janela_a._atualizar_trava_croqui("")
        assert janela_a.servidor_trava_croqui is srv_atual
    finally:
        watchdog_modais.stop()
        janela_a._forcar_fechamento = True
        janela_b._forcar_fechamento = True
        janela_a.close()
        janela_b.close()

    assert verificar_croqui_ja_aberto("croqui_trava_a_novo", timeout_ms=80) is False
    assert verificar_croqui_ja_aberto("croqui_trava_b", timeout_ms=80) is False


def test_janela_principal_abas_lazy_pacote_precarregado_e_recuperacao_pos_show(
    qtbot, tmp_path: Path
) -> None:
    """
    Valida que:
    1. Ao abrir com `pacote_croqui` pré-carregado, `PaginaDados` e `PaginaImagens` permanecem
       não instanciadas até navegação/acesso sob demanda.
    2. Com `adiar_recuperacao_sessao=True`, `DialogoRecuperacaoSessao` só é acionado em
       `processar_recuperacao_sessao_pendente()` após `janela.show()`.
    3. `salvar_croqui()` funciona mesmo sem nunca ter aberto `PaginaDados` nem `PaginaImagens`.
    """
    from PIL import Image

    from editor.core.carregador_croqui import carregar_pacote_croqui
    from editor.core.diario import GerenciadorDiario
    from editor.core.workspace import ExperimentalWorkspace
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao

    pasta_croqui = tmp_path / "croqui_lazy"
    pasta_db = pasta_croqui / "database"
    (pasta_db / "imagens").mkdir(parents=True)
    Image.new("RGB", (32, 32), (20, 40, 60)).save(pasta_db / "imagens" / "foto.webp", "WEBP")
    uid_raiz = gerar_uid()
    (pasta_db / "croqui.yaml").write_text(
        f"id: croqui_lazy\nuid: {uid_raiz}\nnome: Nome Base\ncaminho_thumbnail: imagens/foto.webp\nultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )

    diario = GerenciadorDiario(pasta_croqui)
    diario.gravar_comando_pendente(
        {
            "classe": "CmdAlterarCampo",
            "caminho_msg": "node:root",
            "campo_nome": "nome",
            "valor_antigo": "Nome Base",
            "valor_novo": "Nome Pos Show",
            "context_path": None,
        }
    )

    pacote = carregar_pacote_croqui(pasta_db, obter_commit_sha=lambda: "sha_lazy")
    assert pacote is not None

    visivel_no_dialogo: list[bool] = []

    class _JanelaTeste(JanelaPrincipal):
        def _perguntar_recuperacao_sessao(self, total_acoes: int) -> bool:
            _ = total_acoes
            visivel_no_dialogo.append(self.isVisible())
            return True

    ws = ExperimentalWorkspace(pasta_croqui)
    janela = _JanelaTeste(
        workspace=ws,
        pacote_croqui=pacote,
        adiar_recuperacao_sessao=True,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    qtbot.addWidget(janela)

    try:
        # Antes do show(): diálogo de recuperação ainda não foi exibido e abas secundárias estão lazy
        assert visivel_no_dialogo == []
        assert janela.pagina_dados.tem_editor_instanciado() is False
        assert janela.pagina_imagens.tem_editor_instanciado() is False
        assert janela.pagina_painel.painel.total_atualizacoes_painel == 1

        janela.show()
        janela.processar_recuperacao_sessao_pendente()

        assert visivel_no_dialogo == [True]
        assert janela.croqui_model is not None
        assert janela.croqui_model.obter_croqui_readonly().nome == "Nome Pos Show"

        # Salvar sem abrir Dados nem Imagens mantém ambas lazy e salva o novo nome
        with qtbot.waitSignal(janela.salvamento_finalizado, timeout=10000):
            janela.salvar_croqui()
        assert janela.pagina_dados.tem_editor_instanciado() is False
        assert janela.pagina_imagens.tem_editor_instanciado() is False
        assert "Nome Pos Show" in (pasta_db / "croqui.yaml").read_text(encoding="utf-8")

        # Navegar para Dados (1) e Imagens (2) instancia cada editor sob demanda
        janela._trocar_pagina(1)
        assert janela.pagina_dados.tem_editor_instanciado() is True
        janela._trocar_pagina(2)
        assert janela.pagina_imagens.tem_editor_instanciado() is True
        assert janela.pagina_imagens.editor.list_widget.count() == 1
    finally:
        janela._forcar_fechamento = True
        janela.close()

    # Caso complementar: usuário descarta recuperação pós-show
    diario.gravar_comando_pendente(
        {
            "classe": "CmdAlterarCampo",
            "caminho_msg": "node:root",
            "campo_nome": "nome",
            "valor_antigo": "Nome Pos Show",
            "valor_novo": "Descartado",
            "context_path": None,
        }
    )

    class _JanelaRecusa(JanelaPrincipal):
        def _perguntar_recuperacao_sessao(self, total_acoes: int) -> bool:
            _ = total_acoes
            return False

    janela_recusa = _JanelaRecusa(
        workspace=ExperimentalWorkspace(pasta_croqui),
        adiar_recuperacao_sessao=True,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    qtbot.addWidget(janela_recusa)
    try:
        janela_recusa.show()
        janela_recusa.processar_recuperacao_sessao_pendente()
        assert diario.tem_alteracoes_pendentes() is False
    finally:
        janela_recusa._forcar_fechamento = True
        janela_recusa.close()


def test_primeiro_clique_acao_painel_com_pagina_dados_lazy_seleciona_pico_rola_e_foca_campo(
    qtbot, tmp_path: Path
) -> None:
    """
    Garante que o primeiro clique em ações do Painel ('Adicionar link Google Maps' e
    'Adicionar localização') com PaginaDados ainda não instanciada (lazy loading) seleciona
    o Pico 0 imediatamente, rola o formulário e foca o campo correspondente sem exigir 2º clique.
    """
    from PySide6.QtWidgets import QApplication, QLineEdit, QScrollArea

    from editor.core.workspace import LocalRepoWorkspace
    from editor.views.widget_mensagem_coordenada import WidgetMensagemCoordenada
    from scripts.migrador import obter_ultima_versao_migracao

    ultima_migracao = obter_ultima_versao_migracao()
    desc_longa = "\n".join(f"  Linha {i} de instrucoes de acesso." for i in range(35))

    # 1. Caso: Croqui com coordenadas, faltando apenas url_google_maps
    pasta_gmaps = tmp_path / "croqui_gmaps"
    pasta_gmaps.mkdir()
    (pasta_gmaps / "croqui.yaml").write_text(
        "id: br_mg_gmaps_lazy\n"
        "nome: Croqui Lazy GMaps\n"
        f"ultima_migracao: {ultima_migracao}\n"
        "resumo: |\n"
        f"{desc_longa}\n"
        "localizacao:\n"
        "  latitude: -201176660\n"
        "  longitude: -443593480\n",
        encoding="utf-8",
    )

    janela_gmaps = JanelaPrincipal(
        workspace=LocalRepoWorkspace(pasta_gmaps),
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    qtbot.addWidget(janela_gmaps)
    try:
        janela_gmaps.resize(900, 300)
        janela_gmaps.show()
        QApplication.processEvents()

        assert janela_gmaps.stack.currentIndex() == 0
        assert janela_gmaps.pagina_dados.tem_editor_instanciado() is False

        card_loc = janela_gmaps.pagina_painel.painel.cards_tarefas["etapa1_localizacao_croqui"]
        botoes_gmaps = [b for b in card_loc.botoes_acao if "Google Maps" in b.text()]
        assert len(botoes_gmaps) == 1
        qtbot.mouseClick(botoes_gmaps[0], Qt.MouseButton.LeftButton)

        assert janela_gmaps.stack.currentIndex() == 1
        assert janela_gmaps.pagina_dados.tem_editor_instanciado() is True
        ed_gmaps = janela_gmaps.pagina_dados.editor_dados
        assert ed_gmaps.obter_caminho_no_selecionado() == "node:root/node:Croqui"

        def _gmaps_rolado_e_focado() -> None:
            sa = ed_gmaps.form_padrao.currentWidget()
            assert isinstance(sa, QScrollArea)
            assert sa.verticalScrollBar().value() > 0
            foco = QApplication.focusWidget()
            assert isinstance(foco, QLineEdit)
            assert foco.property("protobuf_field") == "url_google_maps"

        qtbot.waitUntil(_gmaps_rolado_e_focado, timeout=3000)
    finally:
        janela_gmaps._forcar_fechamento = True
        janela_gmaps.close()

    # 2. Caso: Croqui sem coordenadas -> 1º clique em 'Adicionar localização'
    pasta_loc = tmp_path / "croqui_loc"
    pasta_loc.mkdir()
    (pasta_loc / "croqui.yaml").write_text(
        "id: br_mg_loc_lazy\n"
        "nome: Croqui Lazy Loc\n"
        f"ultima_migracao: {ultima_migracao}\n"
        "resumo: |\n"
        f"{desc_longa}\n",
        encoding="utf-8",
    )

    janela_loc = JanelaPrincipal(
        workspace=LocalRepoWorkspace(pasta_loc),
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    qtbot.addWidget(janela_loc)
    try:
        janela_loc.resize(900, 260)
        janela_loc.show()
        QApplication.processEvents()

        assert janela_loc.stack.currentIndex() == 0
        assert janela_loc.pagina_dados.tem_editor_instanciado() is False

        card_loc2 = janela_loc.pagina_painel.painel.cards_tarefas["etapa1_localizacao_croqui"]
        botoes_loc = [b for b in card_loc2.botoes_acao if "localização" in b.text()]
        assert len(botoes_loc) == 1
        qtbot.mouseClick(botoes_loc[0], Qt.MouseButton.LeftButton)

        assert janela_loc.stack.currentIndex() == 1
        assert janela_loc.pagina_dados.tem_editor_instanciado() is True
        ed_loc = janela_loc.pagina_dados.editor_dados
        assert ed_loc.obter_caminho_no_selecionado() == "node:root/node:Croqui"

        def _loc_rolado_e_focado() -> None:
            sa = ed_loc.form_padrao.currentWidget()
            assert isinstance(sa, QScrollArea)
            assert sa.verticalScrollBar().value() > 0
            foco = QApplication.focusWidget()
            assert foco is not None
            anc = foco.parentWidget()
            while anc is not None and not isinstance(anc, WidgetMensagemCoordenada):
                anc = anc.parentWidget()
            assert isinstance(anc, WidgetMensagemCoordenada)

        qtbot.waitUntil(_loc_rolado_e_focado, timeout=3000)
    finally:
        janela_loc._forcar_fechamento = True
        janela_loc.close()


def test_botoes_toolbar_lateral_exibem_rotulos_sem_elisao_especialmente_navegacao(
    criar_janela,
) -> None:
    """Garante que nenhum botão da barra lateral trunque o rótulo (ex: 'Nav...ção')."""
    from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionToolButton, QToolButton

    from editor.core.flags_experimentais import FlagsExperimentais

    janela = criar_janela(flags_experimentais=FlagsExperimentais.todas_habilitadas())
    janela.show()
    QApplication.processEvents()

    botoes_verificados: list[str] = []
    for acao in janela.grupo_nav:
        if not acao.isVisible():
            continue
        botao = janela.toolbar_lateral.widgetForAction(acao)
        assert isinstance(botao, QToolButton)
        texto = botao.text()
        botoes_verificados.append(texto)

        opt = QStyleOptionToolButton()
        botao.initStyleOption(opt)
        ret_interno = botao.style().subElementRect(
            QStyle.SubElement.SE_ToolButtonLayoutItem, opt, botao
        )
        largura_disponivel = (
            ret_interno.width() if ret_interno.width() > 0 else botao.contentsRect().width()
        )
        texto_elidido = opt.fontMetrics.elidedText(
            texto, Qt.TextElideMode.ElideMiddle, largura_disponivel
        )
        largura_texto = opt.fontMetrics.horizontalAdvance(texto)
        assert texto_elidido == texto, (
            f"Rótulo '{texto}' sofreu elisão para '{texto_elidido}' "
            f"(largura disponível={largura_disponivel}px, texto={largura_texto}px)"
        )
        assert largura_disponivel >= largura_texto + 6, (
            f"Rótulo '{texto}' está sem folga lateral segura "
            f"(largura disponível={largura_disponivel}px, texto={largura_texto}px)"
        )

    assert "Navegação" in botoes_verificados


def test_janela_principal_integra_janelas_background_pilulas_toolbar_salvamento_e_isolamento_multi_croqui(
    qtbot, tmp_path
) -> None:
    """
    Valida de ponta a ponta na JanelaPrincipal:
    1. Coleta de Betas e Mapa de Pontos Rodoviários rodando em janelas top-level sem bloquear o editor;
    2. Pílulas ancoradas à extrema direita da toolbar_superior mesmo com ações contextuais de abas;
    3. Retenção durante _salvando até salvamento_finalizado e isolamento entre duas JanelaPrincipal;
    4. Encerramento cooperativo das janelas secundárias em carregar_croqui e close().
    """
    from PySide6.QtGui import QAction
    from PySide6.QtWidgets import QApplication

    from editor.core.workspace import LocalRepoWorkspace
    from editor.views.widget_mensagem_coordenada import WidgetMensagemCoordenada
    from geoespacial.cliente_overpass_fake import ClienteOverpassFake
    from scripts.migrador import obter_ultima_versao_migracao

    ultima_migracao = obter_ultima_versao_migracao()
    pasta_a = tmp_path / "croqui_bg_a"
    pasta_a.mkdir()
    (pasta_a / "setor_base.md").write_text(
        "---\nuid: set_a\nnome: Setor Base\nescaladas:\n"
        "  - uid: esc_a1\n    via_esportiva:\n      nome: Via Horizonte\n---\nTexto\n",
        encoding="utf-8",
    )
    (pasta_a / "croqui.yaml").write_text(
        "id: br_mg_bg_a\n"
        "nome: Croqui Background A\n"
        f"ultima_migracao: {ultima_migracao}\n"
        "cidade: Ouro Preto\n"
        "localizacao:\n"
        "  latitude: -203850000\n"
        "  longitude: -435030000\n"
        "setores_ou_grupos:\n"
        "  - setor:\n"
        "      caminho: setor_base.md\n",
        encoding="utf-8",
    )

    pasta_b = tmp_path / "croqui_bg_b"
    pasta_b.mkdir()
    (pasta_b / "croqui.yaml").write_text(
        f"id: br_mg_bg_b\nnome: Croqui Background B\nultima_migracao: {ultima_migracao}\n",
        encoding="utf-8",
    )

    janela_a = JanelaPrincipal(
        workspace=LocalRepoWorkspace(pasta_a),
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    janela_b = JanelaPrincipal(
        workspace=LocalRepoWorkspace(pasta_b),
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    qtbot.addWidget(janela_a)
    qtbot.addWidget(janela_b)

    try:
        janela_a.show()
        janela_b.show()
        QApplication.processEvents()

        # Inicialmente nenhuma pílula visível
        assert janela_a.gerenciador_tarefas_bg.possui_tarefas_abertas() is False
        assert janela_b.gerenciador_tarefas_bg.possui_tarefas_abertas() is False

        # Abre Coleta de Betas no Croqui A (não-modal) -> Croqui B permanece sem tarefas
        janela_a._trocar_pagina(5)  # Aba Betas
        painel_betas = janela_a.pagina_betas.garantir_painel_criado()
        dlg_betas = painel_betas.abrir_wizard_coleta()
        assert dlg_betas is not None
        assert QApplication.activeModalWidget() is None
        assert janela_a.gerenciador_tarefas_bg.possui_tarefas_abertas() is True
        assert janela_b.gerenciador_tarefas_bg.possui_tarefas_abertas() is False
        dlg_betas.extratores = []  # Coleta rápida determinística sem rede

        # Enquanto a janela de Betas está aberta, usuário navega livremente para Dados e inicia Mapa de Pontos!
        janela_a._trocar_pagina(1)  # Aba Dados
        ed_dados = janela_a.pagina_dados.garantir_editor_criado()
        ed_dados.selecionar_por_caminho_no("node:root/node:Croqui")
        QApplication.processEvents()

        widgets_coord = [
            w
            for w in ed_dados.findChildren(WidgetMensagemCoordenada)
            if w.btn_gerar_malha is not None
        ]
        assert len(widgets_coord) == 1
        w_coord = widgets_coord[0]
        w_coord.cliente_overpass = ClienteOverpassFake(
            elementos_padrao=[
                {"type": "node", "id": 100, "lat": -20.3850, "lon": -43.5030},
                {"type": "node", "id": 101, "lat": -20.4100, "lon": -43.5030},
                {"type": "way", "id": 10, "nodes": [100, 101], "tags": {"highway": "primary"}},
            ]
        )

        # Simula salvamento ativo no momento da conclusão das duas tarefas em background
        janela_a._salvando = True
        dlg_malha = w_coord.gerar_malha_pontos_estrada()
        dlg_betas.btn_iniciar.click()
        assert dlg_malha is not None

        # Verifica que ações contextuais de página entram ANTES do espaçador direito (pílulas sempre à direita)
        acao_ctx = QAction("Ação Contextual Teste", janela_a)
        janela_a.pagina_painel.obter_acoes_contextuais = lambda: [acao_ctx]  # type: ignore[method-assign]
        janela_a._trocar_pagina(0)
        acoes_tb = janela_a.toolbar_superior.actions()
        assert acoes_tb.index(acao_ctx) < acoes_tb.index(janela_a._acao_pilulas_background)

        qtbot.waitUntil(
            lambda: (
                (not dlg_malha.worker.isRunning())
                and (dlg_betas.worker_ativo is None)
                and len(janela_a.gerenciador_tarefas_bg._mutacoes_pendentes) >= 2
            ),
            timeout=3000,
        )
        croqui_a = janela_a.croqui_model.obter_croqui_readonly()
        assert len(croqui_a.malha_estrada.conteudo.nos) == 0

        # Fim do salvamento drena as mutações na ordem e atualiza as pílulas para concluído (✅)
        janela_a._salvando = False
        janela_a.salvamento_finalizado.emit()
        assert len(croqui_a.malha_estrada.conteudo.nos) == 2

        pilula_betas = janela_a.gerenciador_tarefas_bg.obter_pilula_tarefa("coleta_betas")
        assert pilula_betas is not None
        assert "✅" in pilula_betas.text()
        pilula_betas.click()  # Traz janela de betas à frente; pílula só some ao clicar Fechar
        assert janela_a.gerenciador_tarefas_bg.obter_pilula_tarefa("coleta_betas") is not None
        dlg_betas.btn_finalizar.click()
        assert janela_a.gerenciador_tarefas_bg.obter_pilula_tarefa("coleta_betas") is None

        # A janela de malha ainda está aberta; recarregar o croqui (ou fechar a janela) encerra tudo limpo
        assert dlg_malha.isVisible() is True
        janela_a.historico.flush_diario_pendente()
        janela_a._descartar_diario_pendente()
        janela_a.carregar_croqui(sincronizar_remoto=False)
        assert dlg_malha.isVisible() is False
        assert janela_a.gerenciador_tarefas_bg.possui_tarefas_abertas() is False
    finally:
        janela_a._forcar_fechamento = True
        janela_a.close()
        janela_b._forcar_fechamento = True
        janela_b.close()


def test_carregar_croqui_sem_diario_associado_limpa_historico_global(qtbot, tmp_path: Path) -> None:
    """
    Garante que JanelaPrincipal.carregar_croqui() limpa incondicionalmente self.historico
    mesmo quando workspace.obter_diario() retorna None (ex.: HeadlessWorkspace), impedindo
    que comandos referenciando um CroquiModel descartado sobrevivam na QUndoStack.
    """
    from editor.core.workspace import HeadlessWorkspace
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao

    pasta_db = tmp_path / "database" / "croqui_sem_diario"
    pasta_db.mkdir(parents=True)
    (pasta_db / "croqui.yaml").write_text(
        f"id: croqui_sem_diario\nuid: {gerar_uid()}\nnome: Inicial\nultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )

    with HeadlessWorkspace(pasta_db) as ws:
        janela = JanelaPrincipal(
            workspace=ws,
            iniciar_rede_mcp=False,
            ativar_trava_croqui=False,
        )
        qtbot.addWidget(janela)
        try:
            assert janela.croqui_model is not None
            assert janela.croqui_controller is not None
            janela.croqui_controller.alterar_campo(
                janela.croqui_model.obter_croqui_readonly(),
                "nome",
                "Editado Antes Recarregar",
            )
            assert janela.historico.obter_pilha().count() == 1
            janela.historico.desfazer()
            assert janela.historico.obter_pilha().canRedo() is True

            janela.carregar_croqui(sincronizar_remoto=False)

            assert janela.historico.obter_pilha().count() == 0
            assert janela.historico.obter_pilha().canUndo() is False
            assert janela.historico.obter_pilha().canRedo() is False
        finally:
            janela._forcar_fechamento = True
            janela.close()


def test_janela_principal_painel_agente_ia_persistencia_barreira_salvamento_e_limpeza_forcada(
    qtbot, tmp_path: Path
) -> None:
    """
    Valida a integração completa do PainelAgenteIa na JanelaPrincipal:
    1. Aberto por padrão na primeira execução com botão alternável `acao_agente_ia` persistido.
    2. Reabertura respeita a preferência `painel_agente_visivel=False`.
    3. Limpeza de sessão ACP e pasta `cwd` isolada garantida mesmo com `_forcar_fechamento=True`.
    4. Barreira de salvamento no `DespachanteQt` pausa e retoma corretamente no ciclo de salvamento.
    """
    from editor.core.workspace import HeadlessWorkspace
    from editor.ia.catalogo_acp import ComandoAgenteResolvido, GestorCatalogoAcp
    from editor.ia.gerenciador_agente_ia import GerenciadorAgenteIa
    from editor.ia.preferencias_ia import RepositorioPreferenciasIa
    from editor.ia.registro_acp_fake import AmbienteSistemaAcpFake, RegistroAcpFake
    from editor.ia.servidor_acp_fake import ServidorAcpFake
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao

    pasta_db = tmp_path / "database" / "croqui_ia"
    pasta_db.mkdir(parents=True)
    (pasta_db / "croqui.yaml").write_text(
        f"id: croqui_ia\nuid: {gerar_uid()}\nnome: Croqui IA\nultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )

    dir_dados = tmp_path / "dados_ia"
    repo_pref = RepositorioPreferenciasIa(diretorio_base=dir_dados)
    catalogo = GestorCatalogoAcp(
        diretorio_base=dir_dados,
        cliente_http=RegistroAcpFake(),
        ambiente=AmbienteSistemaAcpFake(sistema="win32", arquitetura="amd64"),
    )
    fake_acp = ServidorAcpFake()
    gerenciador = GerenciadorAgenteIa(
        catalogo=catalogo,
        repositorio_preferencias=repo_pref,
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

    try:
        from editor.core.flags_experimentais import FlagsExperimentais

        with HeadlessWorkspace(pasta_db) as ws:
            janela = JanelaPrincipal(
                workspace=ws,
                iniciar_rede_mcp=False,
                ativar_trava_croqui=False,
                gerenciador_agente_ia=gerenciador,
                carregar_catalogo_ia_automatico=False,
                flags_experimentais=FlagsExperimentais(acp=True),
            )
            qtbot.addWidget(janela)
            janela.show()
            assert janela.acao_agente_ia.isChecked() is True
            assert janela.painel_agente_ia.isVisible() is True
            qtbot.waitUntil(
                lambda: gerenciador.obter_sessao_janela(janela._chave_sessao_ia) is not None,
                timeout=3000,
            )
            sessao = gerenciador.obter_sessao_janela(janela._chave_sessao_ia)
            assert sessao is not None
            cwd_sessao = sessao.pasta_isolada.caminho
            assert cwd_sessao.is_dir()

            # Alternar para Agente Externo (MCP) no dock exibe o widget embutido sem modal DialogoConexaoMcp
            painel_conteudo = janela.painel_agente_ia.widget_conteudo
            painel_conteudo.btn_modo_mcp.click()
            assert painel_conteudo.paginas_modo.currentIndex() == 1
            assert "http://127.0.0.1:" in painel_conteudo.widget_conexao_mcp.edit_url.text()
            painel_conteudo.btn_modo_chat.click()
            assert painel_conteudo.paginas_modo.currentIndex() == 0

            # Alterna visibilidade na toolbar e persiste preferência = False
            janela.acao_agente_ia.setChecked(False)
            assert janela.painel_agente_ia.isVisible() is False
            assert repo_pref.carregar().painel_agente_visivel is False

            # Valida barreira de salvamento no DespachanteQt
            assert janela.despachante_mcp is not None
            assert janela.despachante_mcp.esta_pausado_para_salvamento() is False
            janela._pausar_despachante_mcp_salvamento()
            assert janela.despachante_mcp.esta_pausado_para_salvamento() is True
            janela._retomar_despachante_mcp_salvamento()
            assert janela.despachante_mcp.esta_pausado_para_salvamento() is False

            # Fechamento forçado (_forcar_fechamento=True) DEVE limpar sessão ACP e cwd isolado
            janela._forcar_fechamento = True
            janela.close()
            assert not cwd_sessao.exists()
            assert gerenciador.obter_sessao_janela(janela._chave_sessao_ia) is None

            # Nova janela respeita preferência persistida (painel oculto)
            janela2 = JanelaPrincipal(
                workspace=ws,
                iniciar_rede_mcp=False,
                ativar_trava_croqui=False,
                gerenciador_agente_ia=gerenciador,
                carregar_catalogo_ia_automatico=False,
                flags_experimentais=FlagsExperimentais(acp=True),
            )
            qtbot.addWidget(janela2)
            assert janela2.acao_agente_ia.isChecked() is False
            # Botão "✨ Avaliar Betas com IA" na aba Betas abre o PainelAgenteIa e envia o prompt
            painel_betas = janela2.pagina_betas.garantir_painel_criado()
            painel_betas.btn_avaliar_betas_ia.click()
            assert janela2.acao_agente_ia.isChecked() is True
            qtbot.waitUntil(lambda: len(fake_acp.prompts_recebidos) >= 1, timeout=3000)
            janela2._forcar_fechamento = True
            janela2.close()
    finally:
        gerenciador.encerrar()


def test_aba_traducoes_navegacao_introspeccao_mcp_e_submissao_i18n(qtbot, tmp_path):
    """
    Garante que `PaginaTraducoes` é lazy-loaded no índice 7 sem deslocar índices 0..6,
    integra `_on_foco_requisitado('page:traducoes')`, `_obter_widget_alvo_mcp('traducoes')`,
    `_obter_selecao_mcp()`, `aresta_focar_elemento`, e que `ServicoSubmissao` inclui `i18n/*.yaml`.
    """
    from editor.core.servico_submissao import ServicoSubmissao
    from editor.core.traducoes_croqui import (
        EntradaTraducao,
        SidecarTraducao,
        calcular_hash_origem,
        salvar_sidecar_traducao,
    )
    from editor.core.workspace import HeadlessWorkspace
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao

    pasta_db = tmp_path / "database" / "br_mg_trad_ui"
    pasta_db.mkdir(parents=True)
    uid_c = gerar_uid()
    (pasta_db / "croqui.yaml").write_text(
        f"uid: {uid_c}\n"
        "id: br_mg_trad_ui\n"
        "nome: Serra UI Trad\n"
        "idioma_original: pt\n"
        "resumo: Resumo para traduzir.\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )
    salvar_sidecar_traducao(
        pasta_db / "i18n" / "en.yaml",
        SidecarTraducao(
            idioma="en",
            entidades={
                uid_c: {
                    "resumo": EntradaTraducao(
                        texto="Summary to translate.",
                        hash_origem=calcular_hash_origem("Resumo para traduzir."),
                        origem="humano",
                    )
                }
            },
        ),
    )

    with HeadlessWorkspace(pasta_db) as ws:
        # Com flags padrão=False, Traduções já fica visível/ativa por padrão e apenas Navegação fica oculta
        janela = JanelaPrincipal(
            workspace=ws,
            iniciar_rede_mcp=False,
            ativar_trava_croqui=False,
            carregar_catalogo_ia_automatico=False,
        )
        qtbot.addWidget(janela)
        assert janela.acao_nav_traducoes.isVisible() is True
        assert janela.acao_nav_navegacao.isVisible() is False

        # Foco em page:navegacao continua ignorado sem flag experimental
        janela._on_foco_requisitado("page:navegacao")
        assert janela.stack.currentIndex() == 0
        assert janela.pagina_navegacao.editor is None

        # Lazy loading: editor de traduções não instanciado antes da aba ser aberta
        assert janela.pagina_traducoes.tem_editor_instanciado() is False
        assert janela.stack.indexOf(janela.pagina_historico) == 6
        assert janela.stack.indexOf(janela.pagina_traducoes) == 7

        # Navegação via URI page:traducoes e introspecção MCP funcionam por padrão
        janela._on_foco_requisitado("page:traducoes/ja")
        assert janela.stack.currentIndex() == 7
        assert janela.pagina_traducoes.tem_editor_instanciado() is True
        assert janela._obter_selecao_mcp()["pagina"] == "traducoes"
        widget_alvo = janela._obter_widget_alvo_mcp("traducoes")
        assert widget_alvo is janela.pagina_traducoes.editor
        assert janela.pagina_traducoes.editor.combo_idioma.currentData() == "ja"

        # Integração com ServicoSubmissao.sincronizar_arquivos_croqui preserva i18n/*.yaml
        destino_repo = tmp_path / "repo_base"
        (destino_repo / "database").mkdir(parents=True)
        svc = ServicoSubmissao(caminho_repo_base=destino_repo)
        pasta_espelhada = svc.sincronizar_arquivos_croqui(pasta_db, destino_repo, "br_mg_trad_ui")
        assert (pasta_espelhada / "i18n" / "en.yaml").is_file()

        janela._forcar_fechamento = True
        janela.close()


def test_desfazer_consolida_edicao_markdown_pendente_antes_de_executar_undo(
    qtbot, tmp_path: Path
) -> None:
    """
    Garante que acionar Desfazer/Refazer enquanto um WidgetEditorMarkdown tem temporizador de
    coalescência armado (250 ms) consolida antes de desfazer, evitando que o comando anterior seja
    desfeito por engano e que o temporizador dispare depois corrompendo a pilha de Undo/Redo.
    """
    from editor.core.workspace import LocalRepoWorkspace
    from editor.views.widget_editor_dados import WidgetEditorMarkdown
    from scripts.migrador import obter_ultima_versao_migracao

    pasta = tmp_path / "croqui_undo_debounce"
    pasta.mkdir()
    (pasta / "croqui.yaml").write_text(
        f"id: br_mg_undo_deb\nnome: Nome Original\nultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )

    ws = LocalRepoWorkspace(pasta)
    janela = JanelaPrincipal(
        workspace=ws,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
        carregar_catalogo_ia_automatico=False,
    )
    qtbot.addWidget(janela)
    try:
        assert janela.croqui_controller is not None and janela.croqui_model is not None
        # Empilha um comando prévio (índice 0 -> 1)
        janela.croqui_controller.alterar_campo(
            janela.croqui_model.obter_croqui_readonly(),
            campo_nome="nome",
            valor_novo="Nome Alterado",
        )
        assert janela.historico.obter_pilha().index() == 1

        # Abre aba Dados -> nó Explorar e digita no Markdown (armando o timer de 250 ms sem perder foco)
        janela._trocar_pagina(1)
        ed = janela.pagina_dados.editor_dados
        assert ed is not None
        modelo = ed.tree_model
        croqui_idx = modelo.index(0, 0)
        explorar_idx = next(
            modelo.index(r, 0, croqui_idx)
            for r in range(modelo.rowCount(croqui_idx))
            if str(modelo.data(modelo.index(r, 0, croqui_idx))).startswith("Explorar")
        )
        ed.tree_view.setCurrentIndex(explorar_idx)
        qtbot.wait(20)
        form_atual = ed.form_padrao.currentWidget()
        assert form_atual is not None
        w_md = form_atual.findChildren(WidgetEditorMarkdown)[0]

        w_md.editor.setPlainText("# Digitacao pendente")
        assert w_md.temporizador.esta_ativo() is True

        # Aciona Desfazer imediatamente: deve consolidar e desfazer o Markdown (mantendo Nome Alterado!)
        janela.acao_desfazer.trigger()
        assert w_md.temporizador.esta_ativo() is False
        assert janela.croqui_model.obter_croqui_readonly().nome == "Nome Alterado"
        assert not janela.croqui_model.obter_croqui_readonly().HasField("paginas")

        # Refazer restaura o Markdown consolidado
        janela.acao_refazer.trigger()
        assert (
            janela.croqui_model.obter_croqui_readonly().paginas.explorar.conteudo.conteudo
            == "# Digitacao pendente"
        )
    finally:
        janela._forcar_fechamento = True
        janela.close()


def test_area_principal_sincronizacao_assincrona_pausa_sem_wait_e_caminhos_erro_e_reentrancia(
    qtbot, tmp_path: Path
) -> None:
    """
    Valida sem mocks internos:
    - executar_com_disco_pausado encadeia em salvamento_finalizado quando _salvando=True (sem .wait());
    - sincronizar_croqui bloqueia reentrada e mantém disco pausado durante a recarga assíncrona;
    - SCHEMA_INCOMPATIVEL em modo explícito exibe aviso;
    - _recarregar_apos_sincronizacao_externa fila recarga pendente, trata erro de recarga e workspace=None;
    - _on_sincronizacao_conflito bloqueia reentrada e trata falha em TarefaResolucaoConflitoPR.
    """
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from editor.core.servico_submissao import StatusSincronizacao
    from editor.core.servico_submissao_fake import ServicoSubmissaoFake
    from editor.core.workspace import ExperimentalWorkspace
    from editor.views.dialogos.dialogo_conflito_sincronizacao import DialogoConflitoSincronizacao
    from scripts.migrador import obter_ultima_versao_migracao

    pasta_exp = tmp_path / "exp_sync_cov"
    (pasta_exp / "database").mkdir(parents=True)
    (pasta_exp / "croqui_experimental.yaml").write_text(
        "id: br_mg_sync_cov\npull_request_branch: edicao-br_mg_sync_cov-1\ncommit_base_sha: "
        + ("a" * 40)
        + "\n",
        encoding="utf-8",
    )
    yaml_valido = (
        f"id: br_mg_sync_cov\nnome: Sync Cov\nultima_migracao: {obter_ultima_versao_migracao()}\n"
    )
    (pasta_exp / "database" / "croqui.yaml").write_text(yaml_valido, encoding="utf-8")

    ws = ExperimentalWorkspace(pasta_exp)
    servico = ServicoSubmissaoFake(caminho_repo_base=tmp_path / "repo_base")
    servico.configurar_proxima_sincronizacao(StatusSincronizacao.ATUALIZADO)
    janela = JanelaPrincipal(
        workspace=ws,
        servico_submissao=servico,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
        carregar_catalogo_ia_automatico=False,
    )
    qtbot.addWidget(janela)
    qtbot.waitUntil(lambda: janela._tarefa_sincronizacao is None, timeout=5000)

    modais_vistos: list[str] = []

    falhar_resolucao = {"ativo": False}

    def _responder_modais() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, QMessageBox):
            # No macOS, QMessageBox ignora windowTitle() (HIG); capturar text() é multiplataforma.
            modais_vistos.append(w.text())
            w.accept()
        elif isinstance(w, DialogoConflitoSincronizacao):
            modais_vistos.append("conflito")
            if falhar_resolucao["ativo"]:
                falhar_resolucao["ativo"] = False
                servico.configurar_falha_proxima_chamada("Falha simulada ao resolver conflito")
            w.botao_manter_local.click()

    timer = QTimer(janela)
    timer.timeout.connect(_responder_modais)
    timer.start(15)
    try:
        # 1. executar_com_disco_pausado encadeia em salvamento_finalizado quando _salvando=True
        executado: list[str] = []
        janela._salvando = True
        janela.executar_com_disco_pausado(lambda: executado.append("apos_salvar"))
        assert executado == []
        assert janela._operacoes_disco_pausadas == 1
        janela._salvando = False
        janela.salvamento_finalizado.emit()
        assert executado == ["apos_salvar"]
        janela.retomar_operacoes_disco()
        assert janela._operacoes_disco_pausadas == 0

        # 2. SCHEMA_INCOMPATIVEL em modo explícito (silencioso=False) -> exibe aviso e retoma disco
        servico.configurar_proxima_sincronizacao(
            StatusSincronizacao.SCHEMA_INCOMPATIVEL,
            mensagem="PR migrada para versão 99",
        )
        janela.sincronizar_croqui(silencioso=False)
        qtbot.waitUntil(
            lambda: any("PR migrada para versão 99" in m for m in modais_vistos), timeout=5000
        )
        qtbot.waitUntil(lambda: janela._tarefa_sincronizacao is None, timeout=5000)
        assert janela._operacoes_disco_pausadas == 0

        # 2b. MESCLADO via sincronizar_croqui recarrega mantendo disco pausado até concluir e notifica
        servico.configurar_proxima_sincronizacao(StatusSincronizacao.MESCLADO)
        janela.sincronizar_croqui(silencioso=False)
        qtbot.waitUntil(
            lambda: any("Sincronização simulada (mesclado)" in m for m in modais_vistos),
            timeout=5000,
        )
        qtbot.waitUntil(
            lambda: janela._tarefa_sincronizacao is None and janela._tarefa_recarregamento is None,
            timeout=5000,
        )
        assert janela._operacoes_disco_pausadas == 0

        # 2c. Erro na sincronização remota exibe aviso e retoma disco
        servico.configurar_falha_proxima_chamada("Erro de rede simulado")
        janela.sincronizar_croqui(silencioso=False)
        qtbot.waitUntil(
            lambda: any("Erro de rede simulado" in m for m in modais_vistos), timeout=5000
        )
        qtbot.waitUntil(lambda: janela._tarefa_sincronizacao is None, timeout=5000)
        assert janela._operacoes_disco_pausadas == 0

        # 3. Reentrada em sincronizar_croqui enquanto worker está rodando é ignorada
        class _WorkerRodando:
            def isRunning(self) -> bool:
                return True

            def wait(self, _ms: int = 0) -> bool:
                return True

        janela._tarefa_sincronizacao = _WorkerRodando()
        janela.sincronizar_croqui(silencioso=True)
        assert janela._operacoes_disco_pausadas == 0
        janela._tarefa_sincronizacao = None

        # 4. _recarregar_apos_sincronizacao_externa enfileira recarga pendente e trata erro de recarga
        cb_pendentes: list[str] = []
        janela._tarefa_recarregamento = _WorkerRodando()
        janela._recarregar_apos_sincronizacao_externa(
            callback_concluido=lambda: cb_pendentes.append("ok")
        )
        assert janela._recarga_pendente is not None
        janela._tarefa_recarregamento = None
        janela._limpar_tarefa_recarregamento()
        qtbot.waitUntil(lambda: cb_pendentes == ["ok"], timeout=5000)
        qtbot.waitUntil(lambda: janela._tarefa_recarregamento is None, timeout=5000)
        assert janela._operacoes_disco_pausadas == 0

        # Erro no recarregamento (YAML corrompido -> TarefaCarregamentoCroqui emite erro)
        (pasta_exp / "database" / "croqui.yaml").write_text(
            ":::invalido:::\n  [\n", encoding="utf-8"
        )
        janela._recarregar_apos_sincronizacao_externa()
        qtbot.waitUntil(
            lambda: any("Não foi possível recarregar o croqui" in m for m in modais_vistos),
            timeout=5000,
        )
        qtbot.waitUntil(lambda: janela._tarefa_recarregamento is None, timeout=5000)
        assert janela._operacoes_disco_pausadas == 0
        (pasta_exp / "database" / "croqui.yaml").write_text(yaml_valido, encoding="utf-8")

        # 5. Conflito explícito com falha em resolver_conflito_pr -> exibe erro e retoma disco + guarda de reentrada
        janela._tarefa_resolucao_conflito = _WorkerRodando()
        janela._on_sincronizacao_conflito(
            resultado=type("_R", (), {"arquivos_conflito": ["croqui.yaml"]})(),
            servico=servico,
            id_croqui="br_mg_sync_cov",
            nome_branch="edicao-br_mg_sync_cov-1",
            caminho_db=pasta_exp / "database",
            sessao=None,
            silencioso=False,
        )
        janela._tarefa_resolucao_conflito = None

        servico.configurar_proxima_sincronizacao(
            StatusSincronizacao.CONFLITO, arquivos_conflito=["croqui.yaml"]
        )
        falhar_resolucao["ativo"] = True
        janela.sincronizar_croqui(silencioso=False)
        qtbot.waitUntil(
            lambda: any("Não foi possível resolver o conflito" in m for m in modais_vistos),
            timeout=5000,
        )
        qtbot.waitUntil(lambda: janela._tarefa_resolucao_conflito is None, timeout=5000)
        assert janela._operacoes_disco_pausadas == 0

        # 6. _recarregar_apos_sincronizacao_externa com workspace=None aciona callback imediatamente
        ws_orig = janela.workspace
        janela.workspace = None
        cb_sem_ws: list[bool] = []
        janela._recarregar_apos_sincronizacao_externa(
            callback_concluido=lambda: cb_sem_ws.append(True)
        )
        assert cb_sem_ws == [True]
        janela.workspace = ws_orig

        # 7. P2-R2-2: exceção em acao() de executar_com_disco_pausado / _drenar_acoes_pos_salvamento retoma disco
        # e segundo sincronizar_croqui durante _salvando=True é ignorado (sem duplicar fila)
        def _falha_acao() -> None:
            raise RuntimeError("falha acao disco")

        with pytest.raises(RuntimeError, match="falha acao disco"):
            janela.executar_com_disco_pausado(_falha_acao)
        assert janela._operacoes_disco_pausadas == 0

        janela._salvando = True
        janela.executar_com_disco_pausado(_falha_acao)
        janela._salvando = False
        with pytest.raises(RuntimeError, match="falha acao disco"):
            janela._drenar_acoes_pos_salvamento()
        assert janela._operacoes_disco_pausadas == 0

        janela._salvando = True
        servico.configurar_proxima_sincronizacao(StatusSincronizacao.ATUALIZADO)
        janela.sincronizar_croqui(silencioso=True)
        assert len(janela._acoes_pos_salvamento) == 1
        janela.sincronizar_croqui(silencioso=True)
        assert len(janela._acoes_pos_salvamento) == 1
        janela._salvando = False
        janela._tarefa_sincronizacao = None
        janela._encerrar_recursos_janela()
        assert janela._acoes_pos_salvamento == []
        janela.retomar_operacoes_disco()
        assert janela._operacoes_disco_pausadas == 0

        # 8. P2-R2-3: _obter_publish_controller_mcp reutiliza instância ativa com worker em curso
        ctrl_1 = janela._obter_publish_controller_mcp()
        ctrl_1._worker_pr = _WorkerRodando()
        ctrl_2 = janela._obter_publish_controller_mcp()
        assert ctrl_2 is ctrl_1
        ctrl_1._worker_pr = None

        # 9. _encerrar_recursos_janela aguarda tarefas ativas no encerramento
        janela._tarefa_recarregamento = _WorkerRodando()
        janela._encerrar_recursos_janela()
        janela._tarefa_recarregamento = None
    finally:
        timer.stop()
        janela._forcar_fechamento = True
        janela.close()


def test_jornada_e2e_traducoes_criar_traduzir_salvar_recompilar_trocar_idioma_e_fechar(
    qtbot, tmp_path: Path
) -> None:
    """
    Jornada real ponta a ponta (sem mocks internos):
    criar_novo_croqui -> JanelaPrincipal -> edição com debounce + troca de aba/idioma ->
    salvamento assíncrono em background (zero I/O na UI) -> compilado/traducoes/*.binarypb ->
    2ª recompilação removendo idioma -> troca de idioma_original com confirmação + 3ª compilação
    limpando compilado/traducoes/ -> Undo/Redo + teardown limpo.
    """
    from PySide6.QtWidgets import QComboBox

    from editor.core.croqui_experimental import GerenciadorCroquiExperimental
    from editor.core.storage import GerenciadorCaminhos
    from editor.core.workspace import ExperimentalWorkspace
    from editor.views.dialogos_mensagem import BotaoPadrao

    storage = GerenciadorCaminhos()
    storage.obter_diretorio_base = lambda: tmp_path / "aresta_e2e"  # type: ignore[method-assign]
    storage.inicializar_diretorios()

    gerenciador = GerenciadorCroquiExperimental(storage)
    caminho_exp = gerenciador.criar_novo_croqui("br_mg_e2e_trad", "Pico Jornada", "MG", "Renato")
    pasta_db = caminho_exp / "database"
    pasta_comp = caminho_exp / "compilado"

    ws = ExperimentalWorkspace(caminho_exp)
    janela = JanelaPrincipal(
        storage=storage,
        workspace=ws,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
        carregar_catalogo_ia_automatico=False,
    )
    qtbot.addWidget(janela)
    try:
        assert janela.croqui_model is not None and janela.croqui_controller is not None
        croqui_ro = janela.croqui_model.obter_croqui_readonly()
        assert croqui_ro.idioma_original == "pt-BR"

        # 1. Define um campo traduzível
        janela.croqui_controller.alterar_primitivo(
            croqui_ro, "resumo", None, "Falésia clássica de calcário."
        )

        # 2. Abre aba Traduções e traduz EN e AR sem esperar 250ms de debounce
        janela._trocar_pagina(7)
        editor_trad = janela.pagina_traducoes.editor
        assert editor_trad is not None
        assert editor_trad.combo_idioma.currentData() == "en"
        editor_trad.editor_traducao.setPlainText("Classic limestone crag.")

        # Troca para AR -> consolida EN automaticamente sem perder digitação
        editor_trad.combo_idioma.setCurrentIndex(editor_trad.combo_idioma.findData("ar"))
        ent_en = janela.croqui_model.obter_entrada_traducao_memoria("en", croqui_ro.uid, "resumo")
        assert ent_en is not None and ent_en.texto == "Classic limestone crag."

        editor_trad.editor_traducao.setPlainText("منحدر كلاسيكي.")
        # Troca de aba para Painel -> consolida AR automaticamente
        janela._trocar_pagina(0)
        ent_ar = janela.croqui_model.obter_entrada_traducao_memoria("ar", croqui_ro.uid, "resumo")
        assert ent_ar is not None and ent_ar.texto == "منحدر كلاسيكي."

        # Zero I/O de disco antes de salvar
        assert not (pasta_db / "i18n").exists()

        # 3. 1º Salvamento em background -> persiste i18n/{en,ar}.yaml e compila compilado/traducoes/{en,ar}.binarypb
        with qtbot.waitSignal(janela.salvamento_finalizado, timeout=15000):
            janela.salvar_croqui()
        assert (pasta_db / "i18n" / "en.yaml").is_file()
        assert (pasta_db / "i18n" / "ar.yaml").is_file()
        assert (pasta_comp / "traducoes" / "en.binarypb").is_file()
        assert (pasta_comp / "traducoes" / "ar.binarypb").is_file()
        assert not (pasta_comp / "br_mg_e2e_trad").exists()

        # 4. Remove tradução AR e faz 2º salvamento -> remove ar.yaml e compilado/traducoes/ar.binarypb
        janela._trocar_pagina(7)
        editor_trad.combo_idioma.setCurrentIndex(editor_trad.combo_idioma.findData("ar"))
        qtbot.mouseClick(editor_trad.btn_limpar, Qt.MouseButton.LeftButton)
        with qtbot.waitSignal(janela.salvamento_finalizado, timeout=15000):
            janela.salvar_croqui()
        assert not (pasta_db / "i18n" / "ar.yaml").exists()
        assert (pasta_db / "i18n" / "en.yaml").is_file()
        assert (pasta_comp / "traducoes" / "en.binarypb").is_file()
        assert not (pasta_comp / "traducoes" / "ar.binarypb").exists()

        # 5. Troca idioma_original para 'en' na aba Dados (com confirmação) e salva -> limpa i18n/ e compilado/traducoes/
        janela._trocar_pagina(1)
        form_dados = janela.pagina_dados.editor_dados.form_padrao
        confirmacoes: list[str] = []
        form_dados._executor_confirmacao_idioma = lambda _p, _t, m, _b, _d: (
            confirmacoes.append(m) or BotaoPadrao.Yes
        )
        combo_idioma_orig = next(
            c
            for c in form_dados.findChildren(QComboBox)
            if c.property("protobuf_field") == "idioma_original"
        )
        combo_idioma_orig.setCurrentIndex(combo_idioma_orig.findData("en"))
        assert len(confirmacoes) == 1
        assert janela.croqui_model.obter_sidecar_traducao("en") is None

        with qtbot.waitSignal(janela.salvamento_finalizado, timeout=15000):
            janela.salvar_croqui()
        assert not (pasta_db / "i18n").exists()
        assert not (pasta_comp / "traducoes").exists()

        # 6. Undo restaura idioma_original='pt-BR' e sidecar 'en'; desfazer consolida debounce pendente em Traduções
        janela.desfazer()
        assert janela.croqui_model.obter_croqui_readonly().idioma_original == "pt-BR"
        assert janela.croqui_model.obter_sidecar_traducao("en") is not None

        janela._trocar_pagina(7)
        editor_trad.combo_idioma.setCurrentIndex(editor_trad.combo_idioma.findData("en"))
        editor_trad.editor_traducao.setPlainText("Temp pending before undo")
        # Chama desfazer imediatamente com timer pendente -> consolida antes de desfazer (volta para Classic limestone crag.)
        janela.desfazer()
        ent_pos_undo = janela.croqui_model.obter_entrada_traducao_memoria(
            "en", croqui_ro.uid, "resumo"
        )
        assert ent_pos_undo is not None and ent_pos_undo.texto == "Classic limestone crag."
    finally:
        janela._forcar_fechamento = True
        janela.close()

    # 7. Teardown desconectou sinais e encerrou recursos da aba Traduções
    assert janela.pagina_traducoes.editor is not None
    assert janela.pagina_traducoes.editor._model is None


def test_jornada_e2e_traducoes_inline_popover_qualidade_e_banner_acp_mcp(
    qtbot, tmp_path: Path
) -> None:
    """
    Jornada E2E real (sem mocks internos):
    1. Painel de Qualidade direciona 'Abrir traduções' para `page:traducoes/<primeiro_idioma_pendente>`;
    2. Aba Dados exibe `BotaoTraducoesInline` -> abre `PopoverTraducoesInline` -> clicar em `ar`
       salta para `page:traducoes/ar/<uid>/<campo>` com RTL ativo;
    3. Banner na aba Traduções e rodapé do popover despacham prompts ACP (todos idiomas / campo)
       via `ServidorAcpFake` quando `acp=True`, e exibem fluxo MCP (`Conectar` + `Copiar Prompt MCP`)
       no modo padrão (`acp=False`);
    4. Encerramento limpo desconecta pílulas inline, fecha popups e para timers.
    """
    from PySide6.QtWidgets import QApplication, QPushButton

    from editor.core.croqui_experimental import GerenciadorCroquiExperimental
    from editor.core.flags_experimentais import FlagsExperimentais
    from editor.core.storage import GerenciadorCaminhos
    from editor.core.traducoes_croqui import EntradaTraducao, calcular_hash_origem
    from editor.core.workspace import ExperimentalWorkspace
    from editor.ia.catalogo_acp import ComandoAgenteResolvido, GestorCatalogoAcp
    from editor.ia.gerenciador_agente_ia import GerenciadorAgenteIa
    from editor.ia.preferencias_ia import RepositorioPreferenciasIa
    from editor.ia.registro_acp_fake import AmbienteSistemaAcpFake, RegistroAcpFake
    from editor.ia.servidor_acp_fake import ServidorAcpFake
    from editor.views.componentes.botao_traducoes_inline import BotaoTraducoesInline

    storage = GerenciadorCaminhos()
    storage.obter_diretorio_base = lambda: tmp_path / "aresta_e2e_inline"  # type: ignore[method-assign]
    storage.inicializar_diretorios()

    gerenciador_croqui = GerenciadorCroquiExperimental(storage)
    caminho_exp = gerenciador_croqui.criar_novo_croqui(
        "br_mg_e2e_inline", "Pico Inline", "MG", "Renato"
    )

    dir_dados_ia = tmp_path / "dados_ia_trad"
    repo_pref = RepositorioPreferenciasIa(diretorio_base=dir_dados_ia)
    catalogo = GestorCatalogoAcp(
        diretorio_base=dir_dados_ia,
        cliente_http=RegistroAcpFake(),
        ambiente=AmbienteSistemaAcpFake(sistema="win32", arquitetura="amd64"),
    )
    fake_acp = ServidorAcpFake()
    gerenciador_ia = GerenciadorAgenteIa(
        catalogo=catalogo,
        repositorio_preferencias=repo_pref,
        fabrica_conexao=fake_acp.fabrica_conexao,
    )
    gerenciador_ia.conectar_agente(
        ComandoAgenteResolvido(
            agente_id="antigravity-acp",
            nome_exibicao="Google Antigravity",
            comando="agy",
            args=["acp"],
        )
    )
    qtbot.waitUntil(lambda: gerenciador_ia.esta_conectado, timeout=3000)

    try:
        # 1. Janela com ACP habilitado
        janela_acp = JanelaPrincipal(
            storage=storage,
            workspace=ExperimentalWorkspace(caminho_exp),
            iniciar_rede_mcp=False,
            ativar_trava_croqui=False,
            gerenciador_agente_ia=gerenciador_ia,
            carregar_catalogo_ia_automatico=False,
            flags_experimentais=FlagsExperimentais(acp=True),
        )
        qtbot.addWidget(janela_acp)
        try:
            assert janela_acp.croqui_model is not None and janela_acp.croqui_controller is not None
            croqui_ro = janela_acp.croqui_model.obter_croqui_readonly()
            janela_acp.croqui_controller.alterar_primitivo(
                croqui_ro, "resumo", None, "Setor clássico de granito."
            )
            # Traduz somente 'en' -> próximo idioma pendente no Painel de Qualidade é 'es'
            h_resumo = calcular_hash_origem("Setor clássico de granito.")
            janela_acp.croqui_model.definir_entrada_traducao_memoria(
                "en",
                croqui_ro.uid,
                "resumo",
                EntradaTraducao(
                    texto="Classic granite crag.", hash_origem=h_resumo, origem="humano"
                ),
            )

            # Painel de Qualidade exibe botão "Abrir traduções" apontando para page:traducoes/es
            janela_acp.pagina_painel.painel.atualizar_painel()
            btn_abrir_trad = next(
                b
                for b in janela_acp.pagina_painel.painel.findChildren(QPushButton)
                if b.text() == "Abrir traduções"
            )
            btn_abrir_trad.click()
            assert janela_acp.stack.currentWidget() is janela_acp.pagina_traducoes
            editor_trad = janela_acp.pagina_traducoes.editor
            assert editor_trad is not None
            assert editor_trad.combo_idioma.currentData() == "es"

            # Banner ACP visível -> envia prompt cobrindo todos os idiomas pendentes via skill traduzir_croqui
            assert editor_trad.banner_ia_traducoes.isHidden() is False
            assert editor_trad.btn_traduzir_ia.isHidden() is False
            assert editor_trad.btn_conectar_mcp.isHidden() is True
            editor_trad.btn_traduzir_ia.click()
            qtbot.waitUntil(lambda: len(fake_acp.prompts_recebidos) >= 1, timeout=3000)
            prompt_croqui_enviado = fake_acp.prompts_recebidos[-1][1][0].text
            assert "traduzir_croqui" in prompt_croqui_enviado
            assert "TODOS os idiomas-alvo pendentes" in prompt_croqui_enviado

            # Aba Dados -> pílula inline no campo resumo -> popover -> clique em 'ar' salta com foco exato e RTL
            janela_acp._trocar_pagina(1)
            editor_dados = janela_acp.pagina_dados.editor_dados
            botoes = {
                (b.uid, b.campo): b
                for b in editor_dados.form_padrao.currentWidget().findChildren(BotaoTraducoesInline)
            }
            botao_resumo = botoes[(croqui_ro.uid, "resumo")]
            assert botao_resumo.text() == "🌐 1/8"
            popover = botao_resumo.abrir_popover()
            assert popover is not None
            popover.botoes_idiomas["ar"].click()
            assert janela_acp.stack.currentWidget() is janela_acp.pagina_traducoes
            assert editor_trad.combo_idioma.currentData() == "ar"
            assert editor_trad._chave_selecionada == (croqui_ro.uid, "resumo")
            assert editor_trad.editor_traducao.layoutDirection() == Qt.LayoutDirection.RightToLeft

            # Popover -> botão "Traduzir este campo com IA" envia prompt filtrado por uid/campo
            janela_acp._trocar_pagina(1)
            popover2 = botao_resumo.abrir_popover()
            assert popover2 is not None
            qtd_antes = len(fake_acp.prompts_recebidos)
            popover2.btn_traduzir_ia.click()
            qtbot.waitUntil(lambda: len(fake_acp.prompts_recebidos) > qtd_antes, timeout=3000)
            prompt_campo_enviado = fake_acp.prompts_recebidos[-1][1][0].text
            assert croqui_ro.uid in prompt_campo_enviado
            assert "resumo" in prompt_campo_enviado
        finally:
            janela_acp._forcar_fechamento = True
            janela_acp.close()

        assert janela_acp.pagina_traducoes.editor is not None
        assert janela_acp.pagina_traducoes.editor._model is None
        assert botao_resumo._model is None

        # 2. Janela padrão (sem ACP): banner exibe Conectar MCP + Copiar Prompt MCP
        caminho_exp_mcp = gerenciador_croqui.criar_novo_croqui(
            "br_mg_e2e_mcp", "Pico MCP", "MG", "Renato"
        )
        janela_mcp = JanelaPrincipal(
            storage=storage,
            workspace=ExperimentalWorkspace(caminho_exp_mcp),
            iniciar_rede_mcp=False,
            ativar_trava_croqui=False,
            carregar_catalogo_ia_automatico=False,
        )
        qtbot.addWidget(janela_mcp)
        try:
            assert janela_mcp.croqui_model is not None and janela_mcp.croqui_controller is not None
            janela_mcp.croqui_controller.alterar_primitivo(
                janela_mcp.croqui_model.obter_croqui_readonly(),
                "resumo",
                None,
                "Setor para fluxo MCP.",
            )
            janela_mcp._trocar_pagina(7)
            ed_mcp = janela_mcp.pagina_traducoes.editor
            assert ed_mcp is not None
            assert ed_mcp.banner_ia_traducoes.isHidden() is False
            assert ed_mcp.btn_traduzir_ia.isHidden() is True
            assert ed_mcp.btn_conectar_mcp.isHidden() is False
            ed_mcp.btn_copiar_prompt_mcp.click()
            assert "traduzir_croqui" in QApplication.clipboard().text()
        finally:
            janela_mcp._forcar_fechamento = True
            janela_mcp.close()
    finally:
        gerenciador_ia.encerrar()
