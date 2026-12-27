# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import io
from collections.abc import Callable
from pathlib import Path

import pytest
from PIL import Image
from PySide6.QtCore import QTimer
from PySide6.QtGui import QUndoStack
from PySide6.QtWidgets import QApplication, QWidget

from aresta_api.proto.generated import croqui_pb2
from editor.controllers.croqui_controller import CroquiController
from editor.legacy_views.widget_editor_imagens import WidgetEditorImagens
from editor.models.croqui_model import CroquiModel
from editor.views.dialogos.dialogo_adicionar_mapa import DialogoAdicionarMapa


def _executar_com_dialogo_adicionar_mapa(
    parent: QWidget,
    acao: Callable[[], None],
    *,
    arquivo_imagem: Path | None = None,
    aceitar: bool = True,
    ao_abrir: Callable[[DialogoAdicionarMapa], None] | None = None,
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
        if ao_abrir is not None:
            ao_abrir(dialogo)
        if arquivo_imagem is not None:
            dialogo.carregar_imagem_arquivo(str(arquivo_imagem))
        if aceitar:
            dialogo.accept()
        else:
            dialogo.reject()

    timer = QTimer(parent)
    timer.timeout.connect(_interagir)
    timer.start(10)
    try:
        acao()
    finally:
        timer.stop()
    assert tratado is True


@pytest.fixture
def croqui_com_imagem_disco(tmp_path):
    croqui = croqui_pb2.Croqui()
    pasta_img = tmp_path / "imagens"
    pasta_img.mkdir(parents=True, exist_ok=True)

    img_path = pasta_img / "setor_foto.webp"
    img = Image.new("RGB", (400, 300), color=(120, 60, 180))
    img.save(img_path, format="WEBP")

    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)

    return model, str(pasta_img), str(img_path)


class TestWidgetEditorImagensSubstituicao:
    def test_inicializacao_botao_substituir(self, qtbot, croqui_com_imagem_disco):
        model, pasta_img, _ = croqui_com_imagem_disco
        widget = WidgetEditorImagens(imagens_path=pasta_img, croqui_model=model)
        qtbot.addWidget(widget)

        assert hasattr(widget, "btn_substituir_imagem")
        assert widget.btn_substituir_imagem.text() == "Substituir Imagem..."

    def test_substituir_imagem_selecionada_com_undo_redo(
        self, qtbot, croqui_com_imagem_disco, tmp_path
    ):
        model, pasta_img, img_orig_path = croqui_com_imagem_disco
        undo_stack = QUndoStack()
        controller = CroquiController(model, undo_stack)
        widget = WidgetEditorImagens(
            imagens_path=pasta_img, croqui_model=model, croqui_controller=controller
        )
        qtbot.addWidget(widget)

        widget.select_image_by_name("setor_foto.webp")
        bytes_originais = Path(img_orig_path).read_bytes()

        # Cria novo arquivo de imagem para substituir via wizard unificado
        novo_arq = tmp_path / "nova_imagem.png"
        img_nova = Image.new("RGB", (600, 400), color=(255, 200, 0))
        img_nova.save(novo_arq, format="PNG")

        destinos_vistos: list[str | None] = []
        _executar_com_dialogo_adicionar_mapa(
            widget,
            widget.substituir_imagem_selecionada,
            arquivo_imagem=novo_arq,
            aceitar=True,
            ao_abrir=lambda dlg: destinos_vistos.append(dlg.caminho_destino_fixo),
        )
        assert destinos_vistos == ["setor_foto.webp"]

        bytes_em_ram = model.obter_bytes_imagem("imagens/setor_foto.webp")
        assert bytes_em_ram is not None
        assert bytes_em_ram != bytes_originais
        assert bytes_em_ram.startswith(b"RIFF")
        assert undo_stack.count() == 1

        # Undo
        undo_stack.undo()
        assert model.obter_bytes_imagem("imagens/setor_foto.webp") == bytes_originais

        # Redo
        undo_stack.redo()
        assert model.obter_bytes_imagem("imagens/setor_foto.webp") == bytes_em_ram

    def test_sincronizacao_reativa_ao_sinal_imagem_alterada(self, qtbot, croqui_com_imagem_disco):
        model, pasta_img, _ = croqui_com_imagem_disco
        widget = WidgetEditorImagens(imagens_path=pasta_img, croqui_model=model)
        qtbot.addWidget(widget)

        widget.select_image_by_name("setor_foto.webp")

        # Modifica externamente via model
        buf = io.BytesIO()
        img = Image.new("RGB", (300, 300), color=(0, 100, 255))
        img.save(buf, format="WEBP")
        bytes_externos = buf.getvalue()

        model.definir_imagem_memoria("imagens/setor_foto.webp", bytes_externos)

        # Deve estar carregado na memória do modelo
        assert model.obter_bytes_imagem("imagens/setor_foto.webp") == bytes_externos

    def test_casos_borda_substituicao(self, qtbot, croqui_com_imagem_disco):
        model, pasta_img, _ = croqui_com_imagem_disco
        widget = WidgetEditorImagens(imagens_path=pasta_img, croqui_model=model)
        qtbot.addWidget(widget)

        # Sem imagem selecionada
        widget.current_file = None
        widget.substituir_imagem_selecionada()

        widget.select_image_by_name("setor_foto.webp")

        # Cancelar diálogo
        _executar_com_dialogo_adicionar_mapa(
            widget,
            widget.substituir_imagem_selecionada,
            aceitar=False,
        )

        # Substituir sem controller (apenas model) via carregamento direto no diálogo real
        novo_arq = Path(pasta_img).parent / "outra.png"
        Image.new("RGB", (250, 250), color=(10, 200, 80)).save(novo_arq, format="PNG")

        _executar_com_dialogo_adicionar_mapa(
            widget,
            widget.substituir_imagem_selecionada,
            arquivo_imagem=novo_arq,
            aceitar=True,
        )
        assert model.obter_bytes_imagem("imagens/setor_foto.webp") is not None

    def test_inicializacao_botao_abrir_no_editor_mapas(self, qtbot, croqui_com_imagem_disco):
        model, pasta_img, _ = croqui_com_imagem_disco
        widget = WidgetEditorImagens(imagens_path=pasta_img, croqui_model=model)
        qtbot.addWidget(widget)

        assert hasattr(widget, "btn_abrir_no_editor_mapas")
        assert widget.btn_abrir_no_editor_mapas.text() == "Abrir no Editor de Mapas"

    def test_botao_abrir_no_editor_mapas_habilitado_apenas_para_mapas(self, qtbot, tmp_path):
        croqui = croqui_pb2.Croqui(nome="Croqui 1")
        sg = croqui.setores_ou_grupos.add()
        setor = sg.setor.conteudo
        setor.nome = "Setor A"
        mapa = setor.mapas.add()
        mapa.caminho_imagem_mapa = "imagens/mapa_setor.webp"

        pasta_img = tmp_path / "imagens"
        pasta_img.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (200, 200), color=(10, 20, 30)).save(
            pasta_img / "mapa_setor.webp", format="WEBP"
        )
        Image.new("RGB", (200, 200), color=(50, 60, 70)).save(
            pasta_img / "foto_via.webp", format="WEBP"
        )

        model = CroquiModel(croqui)
        model.definir_caminho_db(tmp_path)

        widget = WidgetEditorImagens(imagens_path=str(pasta_img), croqui_model=model)
        qtbot.addWidget(widget)

        # Seleciona foto normal (não vinculada a mapa)
        widget.select_image_by_name("foto_via.webp")
        assert widget.btn_abrir_no_editor_mapas.isEnabled() is False

        # Seleciona imagem de mapa
        widget.select_image_by_name("mapa_setor.webp")
        assert widget.btn_abrir_no_editor_mapas.isEnabled() is True

    def test_abrir_no_editor_mapas_emite_foco(self, qtbot, tmp_path):
        croqui = croqui_pb2.Croqui(nome="Croqui 1")
        mapa_geral = croqui.mapas_gerais.conteudo.mapas.add()
        mapa_geral.caminho_imagem_mapa = "imagens/mapa_geral.webp"

        pasta_img = tmp_path / "imagens"
        pasta_img.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (200, 200), color=(10, 20, 30)).save(
            pasta_img / "mapa_geral.webp", format="WEBP"
        )

        model = CroquiModel(croqui)
        model.definir_caminho_db(tmp_path)

        widget = WidgetEditorImagens(imagens_path=str(pasta_img), croqui_model=model)
        qtbot.addWidget(widget)

        focos = []
        model.foco_requisitado.connect(lambda ctx: focos.append(ctx))

        widget.select_image_by_name("mapa_geral.webp")
        widget.abrir_no_editor_mapas()

        assert len(focos) == 1
        assert focos[0] == "page:mapas/file:mapa_geral.webp"

    def test_imagem_pertence_a_mapa_grupo_e_subsetor_e_casos_borda(self, qtbot, tmp_path):
        croqui = croqui_pb2.Croqui(nome="Croqui 1")
        sg = croqui.setores_ou_grupos.add()
        grupo = sg.grupo.conteudo
        grupo.nome = "Grupo Principal"

        mapa_g = grupo.mapas.add()
        mapa_g.caminho_imagem_mapa = "imagens/mapa_grupo.webp"

        sub = grupo.setores.add()
        sub.conteudo.nome = "Subsetor 1"
        mapa_sub = sub.conteudo.mapas.add()
        mapa_sub.caminho_imagem_mapa = "imagens/mapa_subsetor.webp"

        pasta_img = tmp_path / "imagens"
        pasta_img.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (100, 100)).save(pasta_img / "mapa_grupo.webp", format="WEBP")
        Image.new("RGB", (100, 100)).save(pasta_img / "mapa_subsetor.webp", format="WEBP")

        model = CroquiModel(croqui)
        model.definir_caminho_db(tmp_path)
        undo_stack = QUndoStack()
        controller = CroquiController(model, undo_stack)

        widget = WidgetEditorImagens(
            imagens_path=str(pasta_img), croqui_model=model, croqui_controller=controller
        )
        qtbot.addWidget(widget)

        # Mapa de grupo
        widget.select_image_by_name("mapa_grupo.webp")
        assert widget.btn_abrir_no_editor_mapas.isEnabled() is True
        assert widget.imagem_pertence_a_mapa("mapa_grupo.webp") is True

        # Mapa de subsetor
        widget.select_image_by_name("mapa_subsetor.webp")
        assert widget.btn_abrir_no_editor_mapas.isEnabled() is True
        assert widget.imagem_pertence_a_mapa("mapa_subsetor.webp") is True

        # Testa abertura com controller setando contexto
        widget.abrir_no_editor_mapas()
        assert controller.contexto_atual_path == "page:mapas/file:mapa_subsetor.webp"

        # Casos de borda
        assert widget.imagem_pertence_a_mapa("") is False
        assert widget.imagem_pertence_a_mapa(None) is False

        widget.current_file = None
        widget.abrir_no_editor_mapas()  # Não deve quebrar

        widget_sem_model = WidgetEditorImagens(imagens_path=str(pasta_img))
        qtbot.addWidget(widget_sem_model)
        assert widget_sem_model.imagem_pertence_a_mapa("mapa_grupo.webp") is False

    def test_invalida_cache_de_imagem_alterada_mesmo_nao_selecionada(self, qtbot, tmp_path):
        pasta_img = tmp_path / "imagens"
        pasta_img.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (200, 150), color=(220, 20, 20)).save(
            pasta_img / "img_a.webp", format="WEBP"
        )
        Image.new("RGB", (200, 150), color=(20, 20, 220)).save(
            pasta_img / "img_b.webp", format="WEBP"
        )

        model = CroquiModel(croqui_pb2.Croqui())
        model.definir_caminho_db(tmp_path)

        widget = WidgetEditorImagens(imagens_path=str(pasta_img), croqui_model=model)
        qtbot.addWidget(widget)

        # Popula cache de img_a e muda seleção para img_b
        widget.select_image_by_name("img_a.webp")
        assert str(pasta_img / "img_a.webp") in widget.states
        widget.select_image_by_name("img_b.webp")
        assert Path(widget.current_file).name == "img_b.webp"

        # Altera img_a no modelo enquanto img_b está selecionada
        buf = io.BytesIO()
        Image.new("RGB", (320, 240), color=(20, 210, 40)).save(buf, format="WEBP")
        model.definir_imagem_memoria("imagens/img_a.webp", buf.getvalue())

        assert str(pasta_img / "img_a.webp") not in widget.states

        # Ao voltar para img_a, deve carregar a nova versão (320x240)
        widget.select_image_by_name("img_a.webp")
        assert widget.states[str(pasta_img / "img_a.webp")].working_image.size == (320, 240)
        assert widget.viewer.scene().sceneRect().width() == 320.0
        assert widget.viewer.scene().sceneRect().height() == 240.0

    def test_remocao_tombstone_remove_da_lista_e_limpa_visualizador_sem_erro(self, qtbot, tmp_path):
        pasta_img = tmp_path / "imagens"
        pasta_img.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (180, 120), color=(100, 40, 200)).save(
            pasta_img / "mapa_antigo.webp", format="WEBP"
        )
        Image.new("RGB", (150, 150), color=(40, 180, 120)).save(
            pasta_img / "foto_outra.webp", format="WEBP"
        )
        bytes_mapa_antigo = (pasta_img / "mapa_antigo.webp").read_bytes()

        model = CroquiModel(croqui_pb2.Croqui())
        model.definir_caminho_db(tmp_path)

        widget = WidgetEditorImagens(imagens_path=str(pasta_img), croqui_model=model)
        qtbot.addWidget(widget)
        widget.select_image_by_name("mapa_antigo.webp")

        # Remove a imagem atualmente selecionada (cria tombstone)
        model.remover_imagem_memoria("imagens/mapa_antigo.webp")

        nomes = [widget.list_widget.item(i).text() for i in range(widget.list_widget.count())]
        assert nomes == ["foto_outra.webp"]
        assert str(pasta_img / "mapa_antigo.webp") not in widget.states
        assert widget.current_file is not None
        assert Path(widget.current_file).name == "foto_outra.webp"

        # Remove também a última imagem restante -> limpa visualizador sem erro
        model.remover_imagem_memoria("imagens/foto_outra.webp")
        assert widget.list_widget.count() == 0
        assert widget.current_file is None
        assert widget.viewer.scene() is not None
        assert widget.viewer.scene().sceneRect().isEmpty()
        assert widget.btn_abrir_no_editor_mapas.isEnabled() is False

        # Restaura imagem (como ocorre no Undo) -> reaparece e seleciona automaticamente
        model.definir_imagem_memoria("imagens/mapa_antigo.webp", bytes_mapa_antigo)
        nomes_restaurados = [
            widget.list_widget.item(i).text() for i in range(widget.list_widget.count())
        ]
        assert nomes_restaurados == ["mapa_antigo.webp"]
        assert widget.current_file is not None
        assert Path(widget.current_file).name == "mapa_antigo.webp"

    def test_substituicao_de_mapa_via_controller_remove_antiga_e_exibe_nova_no_editor_imagens(
        self, qtbot, tmp_path
    ):
        croqui = croqui_pb2.Croqui(nome="Croqui Mapa")
        mapa = croqui.mapas_gerais.conteudo.mapas.add()
        mapa.caminho_imagem_mapa = "imagens/mapa_v1.webp"
        mapa.largura_mapa = 200
        mapa.altura_mapa = 150

        pasta_img = tmp_path / "imagens"
        pasta_img.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (200, 150), color=(80, 90, 100)).save(
            pasta_img / "mapa_v1.webp", format="WEBP"
        )

        model = CroquiModel(croqui)
        model.definir_caminho_db(tmp_path)
        undo_stack = QUndoStack()
        controller = CroquiController(model, undo_stack)

        widget = WidgetEditorImagens(
            imagens_path=str(pasta_img), croqui_model=model, croqui_controller=controller
        )
        qtbot.addWidget(widget)
        widget.select_image_by_name("mapa_v1.webp")
        assert widget.btn_abrir_no_editor_mapas.isEnabled() is True

        buf_v2 = io.BytesIO()
        Image.new("RGB", (400, 300), color=(20, 190, 90)).save(buf_v2, format="WEBP")
        controller.alterar_campo_imagem(
            mapa,
            "caminho_imagem_mapa",
            "imagens/mapa_v1.webp",
            None,
            "imagens/mapa_v2.webp",
            buf_v2.getvalue(),
        )

        nomes = [widget.list_widget.item(i).text() for i in range(widget.list_widget.count())]
        assert nomes == ["mapa_v2.webp"]
        assert widget.current_file is not None
        assert Path(widget.current_file).name == "mapa_v2.webp"
        assert widget.viewer.scene().sceneRect().width() == 400.0
        assert widget.btn_abrir_no_editor_mapas.isEnabled() is True

        # Undo restaura mapa_v1 e remove mapa_v2
        undo_stack.undo()
        nomes_undo = [widget.list_widget.item(i).text() for i in range(widget.list_widget.count())]
        assert nomes_undo == ["mapa_v1.webp"]
        assert Path(widget.current_file).name == "mapa_v1.webp"
        assert widget.btn_abrir_no_editor_mapas.isEnabled() is True

    def test_atualiza_botao_abrir_no_editor_mapas_reativamente_ao_alterar_vinculo(
        self, qtbot, tmp_path
    ):
        croqui = croqui_pb2.Croqui(nome="Croqui Vinculo")
        mapa = croqui.mapas_gerais.conteudo.mapas.add()
        mapa.caminho_imagem_mapa = "imagens/outro.webp"

        pasta_img = tmp_path / "imagens"
        pasta_img.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (120, 120), color=(30, 30, 30)).save(
            pasta_img / "foto_x.webp", format="WEBP"
        )
        Image.new("RGB", (120, 120), color=(70, 70, 70)).save(
            pasta_img / "outro.webp", format="WEBP"
        )

        model = CroquiModel(croqui)
        model.definir_caminho_db(tmp_path)
        undo_stack = QUndoStack()
        controller = CroquiController(model, undo_stack)

        widget = WidgetEditorImagens(
            imagens_path=str(pasta_img), croqui_model=model, croqui_controller=controller
        )
        qtbot.addWidget(widget)
        widget.select_image_by_name("foto_x.webp")
        assert widget.btn_abrir_no_editor_mapas.isEnabled() is False

        controller.alterar_primitivo(
            mapa, "caminho_imagem_mapa", "imagens/outro.webp", "imagens/foto_x.webp"
        )
        assert widget.btn_abrir_no_editor_mapas.isEnabled() is True

        undo_stack.undo()
        assert widget.btn_abrir_no_editor_mapas.isEnabled() is False

    def test_sincronizar_com_disco_detecta_adicao_remocao_e_modificacao_externa(
        self, qtbot, tmp_path
    ):
        pasta_img = tmp_path / "imagens"
        pasta_img.mkdir(parents=True, exist_ok=True)
        caminho_f1 = pasta_img / "foto_1.webp"
        Image.new("RGB", (100, 100), color=(10, 10, 10)).save(caminho_f1, format="WEBP")

        model = CroquiModel(croqui_pb2.Croqui())
        model.definir_caminho_db(tmp_path)

        widget = WidgetEditorImagens(imagens_path=str(pasta_img), croqui_model=model)
        qtbot.addWidget(widget)
        widget.select_image_by_name("foto_1.webp")
        assert widget.viewer.scene().sceneRect().width() == 100.0

        # Modifica foto_1 no disco com tamanho diferente e adiciona foto_2
        Image.new("RGB", (240, 160), color=(200, 150, 50)).save(caminho_f1, format="WEBP")
        Image.new("RGB", (120, 120), color=(50, 100, 200)).save(
            pasta_img / "foto_2.webp", format="WEBP"
        )

        widget.sincronizar_com_disco()
        nomes = [widget.list_widget.item(i).text() for i in range(widget.list_widget.count())]
        assert nomes == ["foto_1.webp", "foto_2.webp"]
        assert widget.viewer.scene().sceneRect().width() == 240.0
        assert widget.viewer.scene().sceneRect().height() == 160.0

        # Remove foto_1 diretamente do disco -> muda para foto_2 sem erro
        caminho_f1.unlink()
        widget.sincronizar_com_disco()
        nomes_pos = [widget.list_widget.item(i).text() for i in range(widget.list_widget.count())]
        assert nomes_pos == ["foto_2.webp"]
        assert Path(widget.current_file).name == "foto_2.webp"

    def test_croqui_salvo_reconcilia_editor_imagens_apos_persistencia(self, qtbot, tmp_path):
        pasta_img = tmp_path / "imagens"
        pasta_img.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (100, 100), color=(255, 0, 0)).save(pasta_img / "capa.webp", format="WEBP")

        model = CroquiModel(croqui_pb2.Croqui(id="teste", nome="Teste"))
        model.definir_caminho_db(tmp_path)

        widget = WidgetEditorImagens(imagens_path=str(pasta_img), croqui_model=model)
        qtbot.addWidget(widget)
        widget.select_image_by_name("capa.webp")

        # Atualiza imagem em RAM, persiste no disco e dispara croqui_salvo
        buf = io.BytesIO()
        Image.new("RGB", (310, 210), color=(0, 255, 0)).save(buf, format="WEBP")
        model.definir_imagem_memoria("imagens/capa.webp", buf.getvalue())
        model.extrair_arquivos_e_serializar(tmp_path, persistir_no_disco=True)
        model.notificar_croqui_salvo()

        assert widget.viewer.scene().sceneRect().width() == 310.0
        assert widget.viewer.scene().sceneRect().height() == 210.0

    def test_modo_autonomo_transformacao_e_salvar_alteracoes_com_confirmacoes(
        self, qtbot, tmp_path
    ):
        from editor.views.dialogos_mensagem import BotaoPadrao
        from editor.views.dialogos_sistema_fake import usar_dialogos_sistema_fake

        pasta_img = tmp_path / "imagens"
        pasta_img.mkdir(parents=True, exist_ok=True)
        caminho_webp = pasta_img / "autonoma.webp"
        Image.new("RGB", (200, 100), color=(30, 60, 90)).save(caminho_webp, format="WEBP")

        widget = WidgetEditorImagens(imagens_path=str(pasta_img), modo_integrado=False)
        qtbot.addWidget(widget)
        widget.select_image_by_name("autonoma.webp")

        with usar_dialogos_sistema_fake() as dialogos_fake:
            # 1. Sem modificações -> informa ao usuário e retorna True
            assert widget.salvar_alteracoes(mostrar_mensagem=True) is True
            assert len(dialogos_fake.informacoes) == 1
            assert "Nenhuma imagem" in dialogos_fake.informacoes[0].mensagem

            # 2. Rotaciona em modo autônomo (sem croqui_model/controller) -> marca modificado com '* '
            widget.rotate_cw_btn.click()
            assert widget.states[str(caminho_webp)].is_modified is True
            assert widget.list_widget.item(0).text().startswith("* ")

            # 3. Cancela confirmação -> retorna False e preserva marcador '* '
            dialogos_fake.enfileirar_confirmacao(BotaoPadrao.No)
            assert widget.salvar_alteracoes(mostrar_mensagem=True) is False
            assert widget.states[str(caminho_webp)].is_modified is True

            # 4. Confirma salvamento -> grava no disco, limpa '* ' e mostra sucesso
            dialogos_fake.enfileirar_confirmacao(BotaoPadrao.Yes)
            assert widget.salvar_alteracoes(mostrar_mensagem=True) is True
            assert widget.states[str(caminho_webp)].is_modified is False
            assert not widget.list_widget.item(0).text().startswith("* ")
            assert "salva(s) com sucesso" in dialogos_fake.informacoes[-1].mensagem

        with Image.open(caminho_webp) as im_salva:
            assert (im_salva.width, im_salva.height) == (100, 200)
