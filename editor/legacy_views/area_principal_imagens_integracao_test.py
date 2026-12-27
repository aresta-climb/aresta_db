# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import io
from collections.abc import Callable
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QWidget

from editor.core.workspace import ExperimentalWorkspace
from editor.legacy_views.area_principal import JanelaPrincipal
from editor.views.dialogos.dialogo_adicionar_mapa import DialogoAdicionarMapa
from editor.views.dialogos_mensagem import BotaoPadrao
from editor.views.dialogos_sistema_fake import usar_dialogos_sistema_fake
from editor.views.notificacao import NotificacaoToast
from scripts.gerenciar_uids_lib import gerar_uid
from scripts.migrador import obter_ultima_versao_migracao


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


def _encerrar_janela(janela: JanelaPrincipal) -> None:
    for toast in janela.findChildren(NotificacaoToast):
        toast.close()
    janela._forcar_fechamento = True
    janela.close()


@pytest.fixture
def imagem_valida_bytes():
    buf = io.BytesIO()
    img = Image.new("RGB", (200, 200), color=(100, 150, 200))
    img.save(buf, format="WEBP")
    return buf.getvalue()


class TestAreaPrincipalImagensIntegracao:
    def test_foco_requisitado_pagina_imagens_seleciona_arquivo(self, qtbot, tmp_path):
        pasta_raiz = tmp_path / "croqui_teste"
        pasta_db = pasta_raiz / "database"
        pasta_db.mkdir(parents=True)
        pasta_imagens = pasta_db / "imagens"
        pasta_imagens.mkdir()

        # Cria imagens no disco
        img = Image.new("RGB", (100, 100), color=(255, 0, 0))
        img.save(pasta_imagens / "thumbnail.webp", format="WEBP")
        img.save(pasta_imagens / "mapa_1.webp", format="WEBP")

        # Cria croqui.yaml mínimo
        (pasta_db / "croqui.yaml").write_text("id: teste\nnome: Teste\n", encoding="utf-8")

        workspace = ExperimentalWorkspace(pasta_raiz)
        area_principal = JanelaPrincipal(
            workspace=workspace, iniciar_rede_mcp=False, ativar_trava_croqui=False
        )
        qtbot.addWidget(area_principal)
        try:
            area_principal.carregar_croqui()

            # Verifica que a lista de imagens tem os 2 arquivos
            assert area_principal.pagina_imagens.editor.list_widget.count() == 2

            # Dispara requisição de foco para imagens/mapa_1.webp pelo sinal público do modelo
            area_principal.croqui_model.notificar_foco_requisitado("page:imagens/mapa_1.webp")

            # Deve ter trocado para a aba de imagens (índice 2)
            assert area_principal.stack.currentIndex() == 2
            item_atual = area_principal.pagina_imagens.editor.list_widget.currentItem()
            assert item_atual is not None
            assert item_atual.text() == "mapa_1.webp"
        finally:
            _encerrar_janela(area_principal)

    def test_salvar_croqui_recarrega_imagens_e_mapas(self, qtbot, tmp_path, imagem_valida_bytes):
        pasta_raiz = tmp_path / "croqui_teste_salvar"
        pasta_db = pasta_raiz / "database"
        pasta_db.mkdir(parents=True)
        pasta_imagens = pasta_db / "imagens"
        pasta_imagens.mkdir()

        Image.new("RGB", (100, 100), color=(40, 80, 120)).save(
            pasta_imagens / "capa.webp", format="WEBP"
        )
        (pasta_db / "croqui.yaml").write_text(
            f"uid: {gerar_uid()}\n"
            f"id: teste\n"
            f"nome: Teste\n"
            f"estado: MG\n"
            f"caminho_thumbnail: imagens/capa.webp\n"
            f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
            encoding="utf-8",
        )

        workspace = ExperimentalWorkspace(pasta_raiz)
        area_principal = JanelaPrincipal(
            workspace=workspace, iniciar_rede_mcp=False, ativar_trava_croqui=False
        )
        qtbot.addWidget(area_principal)
        try:
            # Abre Mapas e Imagens para observar o recarregamento real pós-salvamento
            area_principal.acao_nav_mapas.trigger()
            area_principal.acao_nav_imagens.trigger()
            ctrl_mapas_antes = area_principal.pagina_mapas.editor.mapas_controller

            # Define imagem referenciada em memória no croqui_model
            croqui_ro = area_principal.croqui_model.obter_croqui_readonly()
            area_principal.croqui_controller.alterar_campo_imagem(
                croqui_ro,
                "caminho_thumbnail",
                "imagens/capa.webp",
                None,
                "imagens/nova_foto.webp",
                imagem_valida_bytes,
            )

            sinais_salvo: list[bool] = []
            area_principal.croqui_model.croqui_salvo.connect(lambda: sinais_salvo.append(True))

            with qtbot.waitSignal(area_principal.salvamento_finalizado, timeout=10000):
                area_principal.salvar_croqui()

            assert (pasta_imagens / "nova_foto.webp").is_file()
            nomes_imagens = [
                area_principal.pagina_imagens.editor.list_widget.item(i).text()
                for i in range(area_principal.pagina_imagens.editor.list_widget.count())
            ]
            assert "nova_foto.webp" in nomes_imagens
            assert area_principal.pagina_mapas.editor.mapas_controller is not ctrl_mapas_antes
            assert sinais_salvo == [True]
        finally:
            _encerrar_janela(area_principal)

    def test_substituir_imagem_no_editor_imagens_mantem_pagina_imagens(self, qtbot, tmp_path):
        pasta_raiz = tmp_path / "croqui_teste_subst"
        pasta_db = pasta_raiz / "database"
        pasta_db.mkdir(parents=True)
        pasta_imagens = pasta_db / "imagens"
        pasta_imagens.mkdir()

        # Cria imagens no disco
        img = Image.new("RGB", (100, 100), color=(255, 0, 0))
        img.save(pasta_imagens / "thumbnail.webp", format="WEBP")

        # Cria croqui.yaml com nó selecionado no editor de dados
        (pasta_db / "croqui.yaml").write_text("id: teste\nnome: Teste\n", encoding="utf-8")

        with usar_dialogos_sistema_fake() as dialogos_fake:
            dialogos_fake.enfileirar_confirmacao(BotaoPadrao.Discard)
            workspace = ExperimentalWorkspace(pasta_raiz)
            area_principal = JanelaPrincipal(
                workspace=workspace, iniciar_rede_mcp=False, ativar_trava_croqui=False
            )
            qtbot.addWidget(area_principal)
            try:
                area_principal.carregar_croqui()

                # Simula que o usuário estava anteriormente no editor de dados e selecionou um nó
                area_principal.croqui_controller.set_contexto("node:Croqui/picos/item:0")

                # Usuário clica na aba Imagens
                area_principal.acao_nav_imagens.trigger()
                assert area_principal.stack.currentIndex() == 2

                # Usuário seleciona imagem e clica em Substituir Imagem
                area_principal.pagina_imagens.editor.select_image_by_name("thumbnail.webp")

                nova_img = tmp_path / "nova_foto.png"
                Image.new("RGB", (300, 300), color=(0, 255, 100)).save(nova_img, format="PNG")

                _executar_com_dialogo_adicionar_mapa(
                    area_principal,
                    area_principal.pagina_imagens.editor.substituir_imagem_selecionada,
                    arquivo_imagem=nova_img,
                )

                # DEVE continuar na aba de imagens (índice 2) e NÃO voltar para a aba de dados (índice 1)
                assert area_principal.stack.currentIndex() == 2

                # Undo também deve manter na aba de imagens
                area_principal.historico.obter_pilha().undo()
                assert area_principal.stack.currentIndex() == 2

                # Redo também deve manter na aba de imagens
                area_principal.historico.obter_pilha().redo()
                assert area_principal.stack.currentIndex() == 2

                area_principal.historico.obter_pilha().setClean()
            finally:
                _encerrar_janela(area_principal)

    def test_rotacao_imagem_integrada_com_undo_redo(self, qtbot, tmp_path):
        pasta_raiz = tmp_path / "croqui_teste_rotacao"
        pasta_db = pasta_raiz / "database"
        pasta_db.mkdir(parents=True)
        pasta_imagens = pasta_db / "imagens"
        pasta_imagens.mkdir()

        # Cria imagem 200 de largura por 100 de altura
        img = Image.new("RGB", (200, 100), color=(10, 20, 30))
        img.save(pasta_imagens / "foto_setor.webp", format="WEBP")
        (pasta_db / "croqui.yaml").write_text("id: teste\nnome: Teste\n", encoding="utf-8")

        workspace = ExperimentalWorkspace(pasta_raiz)
        area_principal = JanelaPrincipal(
            workspace=workspace, iniciar_rede_mcp=False, ativar_trava_croqui=False
        )
        qtbot.addWidget(area_principal)
        try:
            area_principal.carregar_croqui()

            area_principal.acao_nav_imagens.trigger()
            editor = area_principal.pagina_imagens.editor
            editor.select_image_by_name("foto_setor.webp")

            pilha = area_principal.historico.obter_pilha()
            count_inicial = pilha.count()

            # Executa rotação horária de 90°
            editor.rotate_cw_btn.click()

            bytes_rot = area_principal.croqui_model.obter_bytes_imagem("imagens/foto_setor.webp")
            assert bytes_rot is not None
            with Image.open(io.BytesIO(bytes_rot)) as img_rot:
                assert (img_rot.width, img_rot.height) == (100, 200)

            assert pilha.count() == count_inicial + 1

            # Desfazer (Undo)
            pilha.undo()
            bytes_undo = area_principal.croqui_model.obter_bytes_imagem("imagens/foto_setor.webp")
            with Image.open(io.BytesIO(bytes_undo)) as img_undo:
                assert (img_undo.width, img_undo.height) == (200, 100)

            # Refazer (Redo)
            pilha.redo()
            bytes_redo = area_principal.croqui_model.obter_bytes_imagem("imagens/foto_setor.webp")
            with Image.open(io.BytesIO(bytes_redo)) as img_redo:
                assert (img_redo.width, img_redo.height) == (100, 200)
            pilha.setClean()
        finally:
            _encerrar_janela(area_principal)

    def test_corte_imagem_integrado_com_undo_redo(self, qtbot, tmp_path):
        pasta_raiz = tmp_path / "croqui_teste_corte"
        pasta_db = pasta_raiz / "database"
        pasta_db.mkdir(parents=True)
        pasta_imagens = pasta_db / "imagens"
        pasta_imagens.mkdir()

        # Cria imagem 200x200
        img = Image.new("RGB", (200, 200), color=(50, 60, 70))
        img.save(pasta_imagens / "foto_corte.webp", format="WEBP")
        (pasta_db / "croqui.yaml").write_text("id: teste\nnome: Teste\n", encoding="utf-8")

        workspace = ExperimentalWorkspace(pasta_raiz)
        area_principal = JanelaPrincipal(
            workspace=workspace, iniciar_rede_mcp=False, ativar_trava_croqui=False
        )
        qtbot.addWidget(area_principal)
        try:
            area_principal.carregar_croqui()

            area_principal.acao_nav_imagens.trigger()
            editor = area_principal.pagina_imagens.editor
            editor.select_image_by_name("foto_corte.webp")

            pilha = area_principal.historico.obter_pilha()
            count_inicial = pilha.count()

            # Ativa o modo de corte e executa seleção (10, 20) até (60, 80) -> width=50, height=60
            editor.crop_btn.click()
            assert editor.modo_corte is True

            # Executa o corte através da seleção de retângulo
            editor.executar_corte_selecao(10, 20, 60, 80)

            # Modo de corte deve ser desativado após o corte
            assert editor.modo_corte is False
            assert pilha.count() == count_inicial + 1

            bytes_cortados = area_principal.croqui_model.obter_bytes_imagem(
                "imagens/foto_corte.webp"
            )
            assert bytes_cortados is not None
            with Image.open(io.BytesIO(bytes_cortados)) as img_c:
                assert (img_c.width, img_c.height) == (50, 60)

            # Desfazer restaura 200x200
            pilha.undo()
            bytes_undo = area_principal.croqui_model.obter_bytes_imagem("imagens/foto_corte.webp")
            with Image.open(io.BytesIO(bytes_undo)) as img_u:
                assert (img_u.width, img_u.height) == (200, 200)

            # Refazer reaplica 50x60
            pilha.redo()
            bytes_redo = area_principal.croqui_model.obter_bytes_imagem("imagens/foto_corte.webp")
            with Image.open(io.BytesIO(bytes_redo)) as img_r:
                assert (img_r.width, img_r.height) == (50, 60)
            pilha.setClean()
        finally:
            _encerrar_janela(area_principal)

    def test_mascara_imagem_integrada_com_undo_redo(self, qtbot, tmp_path):
        pasta_raiz = tmp_path / "croqui_teste_mascara"
        pasta_db = pasta_raiz / "database"
        pasta_db.mkdir(parents=True)
        pasta_imagens = pasta_db / "imagens"
        pasta_imagens.mkdir()

        # Imagem 100x100 preta, com uma região vermelha em [0, 0, 10, 10]
        img = Image.new("RGB", (100, 100), color=(0, 0, 0))
        ImageDraw.Draw(img).rectangle([0, 0, 10, 10], fill=(255, 0, 0))
        img.save(pasta_imagens / "foto_mascara.webp", format="WEBP")
        (pasta_db / "croqui.yaml").write_text("id: teste\nnome: Teste\n", encoding="utf-8")

        workspace = ExperimentalWorkspace(pasta_raiz)
        area_principal = JanelaPrincipal(
            workspace=workspace, iniciar_rede_mcp=False, ativar_trava_croqui=False
        )
        qtbot.addWidget(area_principal)
        try:
            area_principal.carregar_croqui()

            area_principal.acao_nav_imagens.trigger()
            editor = area_principal.pagina_imagens.editor
            editor.select_image_by_name("foto_mascara.webp")

            pilha = area_principal.historico.obter_pilha()
            count_inicial = pilha.count()

            # Ativa máscara e captura a cor do pixel (5, 5) que é vermelho (255, 0, 0)
            editor.add_mask_btn.click()
            assert editor.modo_mascara is True
            editor.capturar_cor_ponto(5, 5)
            assert all(abs(a - b) <= 3 for a, b in zip(editor.cor_mascara_atual, (255, 0, 0)))

            # Aplica máscara retangular cobrindo (20, 20) até (40, 40)
            editor.aplicar_mascara_selecao(20, 20, 40, 40)
            assert pilha.count() == count_inicial + 1

            bytes_mascarados = area_principal.croqui_model.obter_bytes_imagem(
                "imagens/foto_mascara.webp"
            )
            with Image.open(io.BytesIO(bytes_mascarados)) as img_m:
                # O ponto (25, 25) deve ter sido pintado de vermelho
                assert all(
                    abs(a - b) <= 3 for a, b in zip(img_m.getpixel((25, 25))[:3], (255, 0, 0))
                )

            # Desfazer: volta a ser preto (0, 0, 0)
            pilha.undo()
            bytes_undo = area_principal.croqui_model.obter_bytes_imagem("imagens/foto_mascara.webp")
            with Image.open(io.BytesIO(bytes_undo)) as img_u:
                assert all(abs(a - b) <= 3 for a, b in zip(img_u.getpixel((25, 25))[:3], (0, 0, 0)))

            # Refazer: volta a ser vermelho (255, 0, 0)
            pilha.redo()
            bytes_redo = area_principal.croqui_model.obter_bytes_imagem("imagens/foto_mascara.webp")
            with Image.open(io.BytesIO(bytes_redo)) as img_r:
                assert all(
                    abs(a - b) <= 3 for a, b in zip(img_r.getpixel((25, 25))[:3], (255, 0, 0))
                )
            pilha.setClean()
        finally:
            _encerrar_janela(area_principal)

    def test_trocar_para_aba_imagens_sincroniza_alteracoes_externas_no_disco(self, qtbot, tmp_path):
        pasta_raiz = tmp_path / "croqui_sync_aba_img"
        pasta_db = pasta_raiz / "database"
        pasta_db.mkdir(parents=True)
        pasta_imagens = pasta_db / "imagens"
        pasta_imagens.mkdir()

        Image.new("RGB", (100, 100), color=(255, 0, 0)).save(
            pasta_imagens / "inicial.webp", format="WEBP"
        )
        (pasta_db / "croqui.yaml").write_text("id: teste\nnome: Teste\n", encoding="utf-8")

        workspace = ExperimentalWorkspace(pasta_raiz)
        area_principal = JanelaPrincipal(
            workspace=workspace, iniciar_rede_mcp=False, ativar_trava_croqui=False
        )
        qtbot.addWidget(area_principal)
        try:
            area_principal.carregar_croqui()

            # Abre aba Imagens (instancia editor) e depois sai para Painel
            area_principal.acao_nav_imagens.trigger()
            editor = area_principal.pagina_imagens.editor
            assert editor.list_widget.count() == 1
            area_principal.acao_nav_painel.trigger()

            # Altera imagem no disco e adiciona outra enquanto usuário está em outra aba
            Image.new("RGB", (260, 180), color=(0, 180, 90)).save(
                pasta_imagens / "inicial.webp", format="WEBP"
            )
            Image.new("RGB", (120, 120), color=(90, 90, 220)).save(
                pasta_imagens / "externa_nova.webp", format="WEBP"
            )

            # Retorna à aba Imagens -> deve sincronizar automaticamente
            area_principal.acao_nav_imagens.trigger()
            nomes = [editor.list_widget.item(i).text() for i in range(editor.list_widget.count())]
            assert nomes == ["externa_nova.webp", "inicial.webp"]
            assert editor.viewer.scene().sceneRect().width() == 260.0
            assert editor.viewer.scene().sceneRect().height() == 180.0
        finally:
            _encerrar_janela(area_principal)
