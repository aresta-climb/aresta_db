# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import io
from collections.abc import Callable
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QTimer
from PySide6.QtGui import QUndoStack
from PySide6.QtWidgets import QApplication, QWidget

from aresta_api.proto.generated import croqui_pb2
from editor.controllers.croqui_controller import CroquiController
from editor.core.workspace import ExperimentalWorkspace
from editor.legacy_views.area_principal import JanelaPrincipal
from editor.legacy_views.widget_editor_imagens import WidgetEditorImagens
from editor.models.croqui_model import CroquiModel
from editor.views.dialogos.dialogo_adicionar_mapa import DialogoAdicionarMapa
from editor.views.dialogos_mensagem import BotaoPadrao
from editor.views.dialogos_sistema_fake import usar_dialogos_sistema_fake
from editor.views.widget_editor_mapas import WidgetEditorMapas


def criar_imagem_webp_bytes(cor=(100, 100, 100), tamanho=(200, 150)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", tamanho, color=cor)
    img.save(buf, format="WEBP")
    return buf.getvalue()


def _executar_com_dialogo_adicionar_mapa(
    parent: QWidget,
    acao: Callable[[], None],
    *,
    arquivo_imagem: Path,
) -> None:
    """Interage com o `DialogoAdicionarMapa` real durante seu `exec()` sem mocks ou monkeypatch."""
    tratado = False

    def _interagir() -> None:
        nonlocal tratado
        if tratado:
            return
        ativo = QApplication.activeModalWidget()
        dialogo: DialogoAdicionarMapa | None = (
            ativo if isinstance(ativo, DialogoAdicionarMapa) else None
        )
        if dialogo is None:
            for w in QApplication.topLevelWidgets():
                if isinstance(w, DialogoAdicionarMapa) and w.isVisible():
                    dialogo = w
                    break
        if dialogo is None:
            return
        tratado = True
        dialogo.carregar_imagem_arquivo(str(arquivo_imagem))
        dialogo.accept()

    timer = QTimer(parent)
    timer.timeout.connect(_interagir)
    timer.start(10)
    try:
        acao()
    finally:
        timer.stop()
    assert tratado is True


class TestMapasImagensIntegracao:
    def test_sincronizacao_cruzada_mapas_e_imagens_com_undo_redo(self, qtbot, tmp_path):
        # 1. Setup Croqui com 1 mapa
        croqui = croqui_pb2.Croqui(nome="Croqui Teste Sincronização")
        sg = croqui.setores_ou_grupos.add()
        setor = sg.setor.conteudo
        setor.nome = "Setor Principal"

        mapa = setor.mapas.add()
        mapa.caminho_imagem_mapa = "imagens/mapa_setor.webp"
        mapa.largura_mapa = 200
        mapa.altura_mapa = 150

        # Ponto de interesse no mapa
        poi = mapa.pontos_de_interesse.add(uid="P1", rotulo="Via dos Sonhos")
        poi.circulo.x = 50
        poi.circulo.y = 50
        poi.circulo.raio = 20

        bytes_iniciais = criar_imagem_webp_bytes(cor=(50, 50, 200))

        # Cria pasta imagens no disco
        pasta_imagens = tmp_path / "imagens"
        pasta_imagens.mkdir(parents=True, exist_ok=True)
        (pasta_imagens / "mapa_setor.webp").write_bytes(bytes_iniciais)

        model = CroquiModel(croqui)
        model.definir_caminho_db(tmp_path)
        undo_stack = QUndoStack()
        controller = CroquiController(model, undo_stack)

        # 2. Instancia ambos os widgets
        widget_mapas = WidgetEditorMapas(croqui_model=model, croqui_controller=controller)
        widget_imagens = WidgetEditorImagens(
            imagens_path=str(pasta_imagens),
            croqui_model=model,
            croqui_controller=controller,
        )
        qtbot.addWidget(widget_mapas)
        qtbot.addWidget(widget_imagens)

        widget_mapas.carregar_mapa(mapa)
        widget_imagens.select_image_by_name("mapa_setor.webp")

        # 3. Substitui a imagem a partir do WidgetEditorMapas
        nova_foto_1 = tmp_path / "nova_foto_1.png"
        img1 = Image.new("RGB", (300, 200), color=(255, 0, 0))
        img1.save(nova_foto_1, format="PNG")

        _executar_com_dialogo_adicionar_mapa(
            widget_mapas,
            widget_mapas.substituir_imagem_mapa,
            arquivo_imagem=nova_foto_1,
        )

        bytes_alterados_1 = model.obter_bytes_imagem("imagens/mapa_setor.webp")
        assert bytes_alterados_1 != bytes_iniciais
        assert bytes_alterados_1.startswith(b"RIFF")

        # Verifica se o editor de imagens recarregou em RAM
        assert (
            widget_imagens.states[str(pasta_imagens / "mapa_setor.webp")].working_image is not None
        )

        # 4. Substitui a imagem a partir do WidgetEditorImagens
        nova_foto_2 = tmp_path / "nova_foto_2.png"
        img2 = Image.new("RGB", (400, 250), color=(0, 255, 0))
        img2.save(nova_foto_2, format="PNG")

        _executar_com_dialogo_adicionar_mapa(
            widget_imagens,
            widget_imagens.substituir_imagem_selecionada,
            arquivo_imagem=nova_foto_2,
        )

        bytes_alterados_2 = model.obter_bytes_imagem("imagens/mapa_setor.webp")
        assert bytes_alterados_2 != bytes_alterados_1
        assert undo_stack.count() == 2

        # Os POIs no mapa continuam preservados
        assert len(widget_mapas.msg_mapa_proxy.pontos_de_interesse) == 1
        assert widget_mapas.msg_mapa_proxy.pontos_de_interesse[0].rotulo == "Via dos Sonhos"

        # 5. Undo duplo no histórico de comandos
        undo_stack.undo()
        assert model.obter_bytes_imagem("imagens/mapa_setor.webp") == bytes_alterados_1

        undo_stack.undo()
        assert model.obter_bytes_imagem("imagens/mapa_setor.webp") == bytes_iniciais

        # 6. Redo duplo
        undo_stack.redo()
        assert model.obter_bytes_imagem("imagens/mapa_setor.webp") == bytes_alterados_1

        undo_stack.redo()
        assert model.obter_bytes_imagem("imagens/mapa_setor.webp") == bytes_alterados_2

    def test_abrir_no_editor_imagens_a_partir_de_mapas_seleciona_imagem_exata_na_ui(
        self, qtbot, tmp_path
    ):
        pasta_raiz = tmp_path / "croqui_teste_nav"
        pasta_db = pasta_raiz / "database"
        pasta_db.mkdir(parents=True)
        pasta_imagens = pasta_db / "imagens"
        pasta_imagens.mkdir()

        # Cria 2 imagens no disco
        Image.new("RGB", (100, 100), color=(255, 0, 0)).save(
            pasta_imagens / "thumb.webp", format="WEBP"
        )
        Image.new("RGB", (200, 200), color=(0, 255, 0)).save(
            pasta_imagens / "mapa_setor_b.webp", format="WEBP"
        )

        # Cria croqui com mapa apontando para mapa_setor_b.webp
        yaml_content = """
id: teste_nav
nome: Teste Nav
ultima_migracao: 7
setores_ou_grupos:
  - setor:
      conteudo:
        nome: Setor B
        mapas:
          - caminho_imagem_mapa: imagens/mapa_setor_b.webp
            largura_mapa: 200
            altura_mapa: 200
"""
        (pasta_db / "croqui.yaml").write_text(yaml_content, encoding="utf-8")

        workspace = ExperimentalWorkspace(pasta_raiz)
        area_principal = JanelaPrincipal(
            workspace=workspace, iniciar_rede_mcp=False, ativar_trava_croqui=False
        )
        qtbot.addWidget(area_principal)
        try:
            area_principal.carregar_croqui()

            # Navega para a aba de Mapas
            area_principal.acao_nav_mapas.trigger()
            assert area_principal.stack.currentIndex() == 3

            # Seleciona o mapa na lista do editor de mapas
            editor_mapas = area_principal.pagina_mapas.editor
            editor_mapas.list_widget.setCurrentRow(0)
            assert editor_mapas.msg_mapa_proxy is not None

            # Clica no botão "Abrir no Editor de Imagens"
            editor_mapas.btn_abrir_editor_imagens.click()

            # Deve ter navegado para a aba de imagens (índice 2)
            assert area_principal.stack.currentIndex() == 2

            # Deve ter selecionado exatamente o arquivo 'mapa_setor_b.webp' na lista de imagens
            item_selecionado = area_principal.pagina_imagens.editor.list_widget.currentItem()
            assert item_selecionado is not None
            assert item_selecionado.text() == "mapa_setor_b.webp"
            assert "mapa_setor_b.webp" in str(area_principal.pagina_imagens.editor.current_file)

            area_principal.historico.obter_pilha().setClean()
        finally:
            area_principal._forcar_fechamento = True
            area_principal.close()

    def test_substituir_imagem_mapa_no_editor_mapas_integrado_com_foco_sem_crash(
        self, qtbot, tmp_path
    ):
        pasta_raiz = tmp_path / "croqui_subst_mapa_integrado"
        pasta_db = pasta_raiz / "database"
        pasta_db.mkdir(parents=True)
        pasta_imagens = pasta_db / "imagens"
        pasta_imagens.mkdir()

        # Imagem original do mapa
        Image.new("RGB", (200, 200), color=(10, 20, 30)).save(
            pasta_imagens / "mapa_principal.webp", format="WEBP"
        )

        yaml_content = """
id: croqui_mapa_subst
nome: Croqui Mapa Subst
ultima_migracao: 7
setores_ou_grupos:
  - setor:
      conteudo:
        nome: Setor 1
        mapas:
          - caminho_imagem_mapa: imagens/mapa_principal.webp
            largura_mapa: 200
            altura_mapa: 200
"""
        (pasta_db / "croqui.yaml").write_text(yaml_content, encoding="utf-8")

        with usar_dialogos_sistema_fake() as dialogos_fake:
            dialogos_fake.enfileirar_confirmacao(BotaoPadrao.Discard)
            workspace = ExperimentalWorkspace(pasta_raiz)
            area_principal = JanelaPrincipal(
                workspace=workspace, iniciar_rede_mcp=False, ativar_trava_croqui=False
            )
            qtbot.addWidget(area_principal)
            try:
                area_principal.carregar_croqui()

                # Vai para a aba de mapas
                area_principal.acao_nav_mapas.trigger()
                assert area_principal.stack.currentIndex() == 3

                # Seleciona o mapa
                editor_mapas = area_principal.pagina_mapas.editor
                editor_mapas.list_widget.setCurrentRow(0)

                # Prepara nova imagem
                nova_img = tmp_path / "nova_foto_mapa.png"
                Image.new("RGB", (350, 350), color=(100, 200, 50)).save(nova_img, format="PNG")

                # Executa substituição de imagem do mapa
                _executar_com_dialogo_adicionar_mapa(
                    area_principal,
                    editor_mapas.substituir_imagem_mapa,
                    arquivo_imagem=nova_img,
                )

                # Deve permanecer na aba de mapas (índice 3) sem crash
                assert area_principal.stack.currentIndex() == 3
                assert (
                    area_principal.croqui_model.obter_bytes_imagem("imagens/mapa_principal.webp")
                    is not None
                )

                # Testa Undo
                area_principal.historico.obter_pilha().undo()
                assert area_principal.stack.currentIndex() == 3

                # Testa Redo
                area_principal.historico.obter_pilha().redo()
                assert area_principal.stack.currentIndex() == 3

                area_principal.historico.obter_pilha().setClean()
            finally:
                area_principal._forcar_fechamento = True
                area_principal.close()

    def test_abrir_no_editor_mapas_a_partir_de_imagens_seleciona_mapa_na_janela_principal(
        self, qtbot, tmp_path
    ):
        pasta_raiz = tmp_path / "croqui_nav_img_para_mapa"
        pasta_db = pasta_raiz / "database"
        pasta_db.mkdir(parents=True)
        pasta_imagens = pasta_db / "imagens"
        pasta_imagens.mkdir()

        # Cria 2 imagens no disco: uma foto avulsa e uma imagem de mapa
        Image.new("RGB", (100, 100), color=(255, 0, 0)).save(
            pasta_imagens / "foto_avulsa.webp", format="WEBP"
        )
        Image.new("RGB", (200, 200), color=(0, 255, 0)).save(
            pasta_imagens / "mapa_setor_c.webp", format="WEBP"
        )

        yaml_content = """
id: croqui_nav_img_mapa
nome: Croqui Nav Img Mapa
ultima_migracao: 7
setores_ou_grupos:
  - setor:
      conteudo:
        nome: Setor C
        mapas:
          - caminho_imagem_mapa: imagens/mapa_setor_c.webp
            largura_mapa: 200
            altura_mapa: 200
"""
        (pasta_db / "croqui.yaml").write_text(yaml_content, encoding="utf-8")

        workspace = ExperimentalWorkspace(pasta_raiz)
        area_principal = JanelaPrincipal(
            workspace=workspace, iniciar_rede_mcp=False, ativar_trava_croqui=False
        )
        qtbot.addWidget(area_principal)
        try:
            area_principal.carregar_croqui()

            # Vai para a aba de imagens
            area_principal.acao_nav_imagens.trigger()
            assert area_principal.stack.currentIndex() == 2

            editor_imagens = area_principal.pagina_imagens.editor

            # Seleciona foto avulsa -> botão abrir no editor de mapas desabilitado
            editor_imagens.select_image_by_name("foto_avulsa.webp")
            assert editor_imagens.btn_abrir_no_editor_mapas.isEnabled() is False

            # Seleciona imagem que é mapa -> botão abrir no editor de mapas habilitado
            editor_imagens.select_image_by_name("mapa_setor_c.webp")
            assert editor_imagens.btn_abrir_no_editor_mapas.isEnabled() is True

            # Clica no botão
            editor_imagens.btn_abrir_no_editor_mapas.click()

            # Deve ter navegado para a aba de mapas (índice 3)
            assert area_principal.stack.currentIndex() == 3

            # Deve ter selecionado o mapa correspondente
            editor_mapas = area_principal.pagina_mapas.editor
            assert editor_mapas.msg_mapa_proxy is not None
            assert "mapa_setor_c.webp" in str(editor_mapas.msg_mapa_proxy.caminho_imagem_mapa)

            area_principal.historico.obter_pilha().setClean()
        finally:
            area_principal._forcar_fechamento = True
            area_principal.close()
