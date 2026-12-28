# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path

from PySide6.QtCore import QMimeData, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QImage

from editor.views.dialogos.dialogo_inserir_imagem_markdown import DialogoInserirImagemMarkdown
from editor.views.dialogos_sistema_fake import usar_dialogos_sistema_fake


def test_dialogo_galeria_listagem_e_busca(qapp, tmp_path):
    pasta_imagens = tmp_path / "imagens"
    pasta_imagens.mkdir(parents=True, exist_ok=True)

    # Cria duas imagens para teste
    img1 = QImage(100, 100, QImage.Format.Format_RGB32)
    img1.fill(0xFF0000)
    img1.save(str(pasta_imagens / "setor_bloco_a.webp"), "WEBP")

    img2 = QImage(100, 100, QImage.Format.Format_RGB32)
    img2.fill(0x00FF00)
    img2.save(str(pasta_imagens / "setor_bloco_b.webp"), "WEBP")

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path)
    dialogo.tab_widget.setCurrentIndex(1)  # Alterna para aba de galeria
    assert dialogo.tab_widget.currentIndex() == 1

    # Verifica que as 2 imagens aparecem na lista
    assert dialogo.lista_imagens.count() == 2

    # Testa o filtro de busca
    dialogo.input_busca.setText("bloco_a")
    assert dialogo.lista_imagens.item(0).isHidden() is False
    assert dialogo.lista_imagens.item(1).isHidden() is True

    # Limpa a busca
    dialogo.input_busca.setText("")
    assert dialogo.lista_imagens.item(0).isHidden() is False
    assert dialogo.lista_imagens.item(1).isHidden() is False

    # Seleciona o primeiro item e insere com legenda
    dialogo.lista_imagens.setCurrentRow(0)
    dialogo.input_legenda.setText("Bloco A Principal")

    assert dialogo.btn_inserir.isEnabled() is True
    assert dialogo.obter_tag_markdown() == "![Bloco A Principal](imagens/setor_bloco_a.webp)"
    assert dialogo.obter_nome_imagem() == "setor_bloco_a.webp"


def test_dialogo_galeria_legenda_obrigatoria(qapp, tmp_path):
    pasta_imagens = tmp_path / "imagens"
    pasta_imagens.mkdir(parents=True, exist_ok=True)

    img = QImage(50, 50, QImage.Format.Format_RGB32)
    img.save(str(pasta_imagens / "foto_teste.webp"), "WEBP")

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path)
    dialogo.tab_widget.setCurrentIndex(1)
    dialogo.lista_imagens.setCurrentRow(0)
    assert dialogo.nome_imagem_selecionada == "foto_teste.webp"

    # Sem legenda, botão Inserir deve estar desabilitado
    assert dialogo.btn_inserir.isEnabled() is False
    with usar_dialogos_sistema_fake():
        dialogo.accept()
    assert dialogo.result() == 0  # Não aceita

    # Digita legenda
    dialogo.input_legenda.setText("Foto da Base")
    assert dialogo.btn_inserir.isEnabled() is True
    dialogo.accept()
    assert dialogo.result() == 1
    assert dialogo.obter_tag_markdown() == "![Foto da Base](imagens/foto_teste.webp)"


def test_dialogo_imagem_inicial_interna(qapp, tmp_path):
    pasta_imagens = tmp_path / "imagens"
    pasta_imagens.mkdir(parents=True, exist_ok=True)

    caminho_img = pasta_imagens / "setor_interno.webp"
    img = QImage(50, 50, QImage.Format.Format_RGB32)
    img.save(str(caminho_img), "WEBP")

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path, imagem_inicial=caminho_img)
    assert dialogo.tab_widget.currentIndex() == 1  # Foca na galeria
    assert dialogo.nome_imagem_selecionada == "setor_interno.webp"


def test_dialogo_importar_nova_imagem_arquivo(qapp, tmp_path):
    caminho_db = tmp_path / "croqui_db"
    caminho_db.mkdir()
    pasta_externa = tmp_path / "externo"
    pasta_externa.mkdir()

    # Cria uma imagem externa PNG
    caminho_png_externo = pasta_externa / "Entrada Do Setor.png"
    img_externa = QImage(300, 200, QImage.Format.Format_RGB32)
    img_externa.fill(0x0000FF)
    img_externa.save(str(caminho_png_externo), "PNG")

    dialogo = DialogoInserirImagemMarkdown(caminho_db=caminho_db)
    assert dialogo.tab_widget.currentIndex() == 0  # Aba de importação

    # Carrega o arquivo externo
    dialogo.carregar_imagem_externa(caminho_png_externo)

    # O nome sugerido deve ser sanitizado em snake_case com extensão .webp
    assert dialogo.input_nome_arquivo.text() == "entrada_do_setor.webp"
    # Sem legenda, botão Inserir fica desabilitado
    assert dialogo.btn_inserir.isEnabled() is False

    dialogo.input_legenda.setText("Vista da entrada")
    assert dialogo.btn_inserir.isEnabled() is True
    # Executa a ação de inserir/salvar
    dialogo.accept()

    # Verifica que o arquivo foi gravado na pasta imagens/ do croqui
    arquivo_salvo = caminho_db / "imagens" / "entrada_do_setor.webp"
    assert arquivo_salvo.exists()
    assert dialogo.obter_tag_markdown() == "![Vista da entrada](imagens/entrada_do_setor.webp)"


def test_dialogo_importar_imagem_clipboard(qapp, tmp_path):
    caminho_db = tmp_path / "croqui_db"
    caminho_db.mkdir()

    img_clipboard = QImage(150, 150, QImage.Format.Format_RGB32)
    img_clipboard.fill(0xFFFF00)

    # Inicia o diálogo já com a imagem do clipboard
    dialogo = DialogoInserirImagemMarkdown(caminho_db=caminho_db, imagem_inicial=img_clipboard)
    assert dialogo.tab_widget.currentIndex() == 0  # Deve focar na aba de importação
    assert dialogo.input_nome_arquivo.text().startswith("imagem_")
    assert dialogo.input_nome_arquivo.text().endswith(".webp")

    # Permite editar o nome antes de salvar
    dialogo.input_nome_arquivo.setText("meu_print_personalizado.webp")
    dialogo.input_legenda.setText("Croqui esquemático")
    dialogo.accept()

    arquivo_salvo = caminho_db / "imagens" / "meu_print_personalizado.webp"
    assert arquivo_salvo.exists()
    assert (
        dialogo.obter_tag_markdown()
        == "![Croqui esquemático](imagens/meu_print_personalizado.webp)"
    )


def test_dialogo_importar_validacao_nome_vazio(qapp, tmp_path):
    caminho_db = tmp_path / "croqui_db"
    caminho_db.mkdir()

    img = QImage(50, 50, QImage.Format.Format_RGB32)
    dialogo = DialogoInserirImagemMarkdown(caminho_db=caminho_db, imagem_inicial=img)
    dialogo.input_legenda.setText("Legenda válida")
    dialogo.input_nome_arquivo.setText("")

    # Com nome vazio, não deve permitir aceitar
    assert dialogo.btn_inserir.isEnabled() is False
    dialogo.accept()
    assert dialogo.result() == 0  # Não aceitou


def test_dialogo_galeria_duplo_clique(qapp, tmp_path):
    pasta_imagens = tmp_path / "imagens"
    pasta_imagens.mkdir(parents=True, exist_ok=True)

    img = QImage(50, 50, QImage.Format.Format_RGB32)
    img.save(str(pasta_imagens / "duplo_clique.webp"), "WEBP")

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path)
    dialogo.tab_widget.setCurrentIndex(1)
    item = dialogo.lista_imagens.item(0)

    # Duplo clique sem legenda não fecha e foca na legenda
    dialogo.lista_imagens.itemDoubleClicked.emit(item)
    assert dialogo.result() == 0

    # Duplo clique com legenda aceita
    dialogo.input_legenda.setText("Legenda do duplo clique")
    dialogo.lista_imagens.itemDoubleClicked.emit(item)
    assert dialogo.obter_nome_imagem() == "duplo_clique.webp"
    assert dialogo.result() == 1  # Accepted


def test_dialogo_area_drop_drag_and_drop_events(qapp, tmp_path):
    pasta_externa = tmp_path / "ext"
    pasta_externa.mkdir()
    caminho_img = pasta_externa / "drop_teste.jpg"
    img = QImage(50, 50, QImage.Format.Format_RGB32)
    img.save(str(caminho_img), "JPEG")

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path)
    area = dialogo.area_drop

    from PySide6.QtCore import QPointF

    # Simula DragEnter com arquivo válido
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(caminho_img))])
    event_enter = QDragEnterEvent(
        QPointF(10.0, 10.0),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    area.dragEnterEvent(event_enter)
    assert event_enter.isAccepted()

    # Simula DragEnter com arquivo inválido (.txt)
    mime_txt = QMimeData()
    mime_txt.setUrls([QUrl.fromLocalFile(str(tmp_path / "arquivo.txt"))])
    event_enter_txt = QDragEnterEvent(
        QPointF(10.0, 10.0),
        Qt.DropAction.CopyAction,
        mime_txt,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    area.dragEnterEvent(event_enter_txt)
    assert not event_enter_txt.isAccepted()

    # Simula DropEvent
    event_drop = QDropEvent(
        QPointF(10.0, 10.0),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    area.dropEvent(event_drop)
    assert event_drop.isAccepted()
    assert dialogo.input_nome_arquivo.text() == "drop_teste.webp"


def test_dialogo_area_drop_mouse_press_qfiledialog(qapp, tmp_path):
    caminho_img = tmp_path / "arquivo_dialogo.png"
    img = QImage(50, 50, QImage.Format.Format_RGB32)
    img.save(str(caminho_img), "PNG")

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path)
    area = dialogo.area_drop

    class FakeMouseEvent:
        def button(self):
            return Qt.MouseButton.LeftButton

    with usar_dialogos_sistema_fake() as dialogos:
        dialogos.enfileirar_arquivo_abrir(str(caminho_img), "PNG")
        area.mousePressEvent(FakeMouseEvent())
    assert dialogo.input_nome_arquivo.text() == "arquivo_dialogo.webp"


def test_dialogo_carregar_bytes(qapp, tmp_path):
    caminho_db = tmp_path / "croqui_db"
    caminho_db.mkdir()

    dialogo = DialogoInserirImagemMarkdown(caminho_db=caminho_db)
    dialogo.carregar_imagem_externa(b"fake_bytes")
    assert dialogo.input_nome_arquivo.text().startswith("imagem_")


def test_dialogo_pasta_imagens_inexistente(qapp, tmp_path):
    caminho_db = tmp_path / "croqui_vazio"
    # Não cria a pasta imagens
    dialogo = DialogoInserirImagemMarkdown(caminho_db=caminho_db)
    dialogo.tab_widget.setCurrentIndex(1)
    assert dialogo.lista_imagens.count() == 0


def test_dialogo_area_drop_imagem_invalida(qapp, tmp_path):
    caminho_txt = tmp_path / "fake.png"
    caminho_txt.write_text("not an image")

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path)
    area = dialogo.area_drop

    with usar_dialogos_sistema_fake() as dialogos:
        area.processar_caminho(str(caminho_txt))
        assert len(dialogos.avisos) == 1

    # processar_qimage com QImage nula
    qimg_nula = QImage()
    area.processar_qimage(qimg_nula)


def test_dialogo_deselecao_e_accept_vazios(qapp, tmp_path):
    pasta_imagens = tmp_path / "imagens"
    pasta_imagens.mkdir(parents=True, exist_ok=True)
    img = QImage(10, 10, QImage.Format.Format_RGB32)
    img.save(str(pasta_imagens / "img.webp"), "WEBP")

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path)
    dialogo.tab_widget.setCurrentIndex(1)
    dialogo.input_legenda.setText("Legenda válida")
    dialogo.lista_imagens.setCurrentRow(0)
    assert dialogo.btn_inserir.isEnabled() is True

    # Limpa selecao na galeria
    dialogo.lista_imagens.clearSelection()
    assert dialogo.nome_imagem_selecionada == ""
    assert dialogo.btn_inserir.isEnabled() is False
    dialogo.accept()
    assert dialogo.result() == 0

    # Vai para aba de importacao sem fonte carregada
    dialogo.tab_widget.setCurrentIndex(0)
    dialogo.fonte_imagem_importacao = None
    dialogo.bytes_processados_webp = None
    dialogo.accept()
    assert dialogo.result() == 0

    # Com fonte mas com nome vazio
    dialogo.fonte_imagem_importacao = img
    dialogo.bytes_processados_webp = b"dummy"
    dialogo.input_nome_arquivo.setText("")
    dialogo.accept()
    assert dialogo.result() == 0


def test_dialogo_importar_imagem_em_memoria_com_model(qapp, tmp_path):
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.models.croqui_model import CroquiModel

    croqui = Croqui()
    model = CroquiModel(croqui)
    model._caminho_db_atual = tmp_path

    img = QImage(60, 40, QImage.Format.Format_RGB32)
    img.fill(0x00FF00)

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path, model=model, imagem_inicial=img)
    dialogo.input_nome_arquivo.setText("foto_na_ram.webp")
    dialogo.input_legenda.setText("Foto em memória")
    dialogo.accept()

    # O arquivo NÃO deve ter sido salvo no disco ainda
    arquivo_disco = tmp_path / "imagens" / "foto_na_ram.webp"
    assert not arquivo_disco.exists()

    # A imagem DEVE estar no buffer em memória do model
    imagens_ram = model.obter_imagens_em_memoria()
    assert "imagens/foto_na_ram.webp" in imagens_ram
    assert len(imagens_ram["imagens/foto_na_ram.webp"]) > 0


def test_dialogo_gerar_nome_unico_com_colisao(qapp, tmp_path):
    pasta_imagens = tmp_path / "imagens"
    pasta_imagens.mkdir(parents=True, exist_ok=True)
    (pasta_imagens / "foto.webp").write_bytes(b"dummy")
    (pasta_imagens / "foto_1.webp").write_bytes(b"dummy")

    pasta_ext = tmp_path / "ext"
    pasta_ext.mkdir(parents=True, exist_ok=True)
    caminho_foto = pasta_ext / "foto.png"
    img = QImage(30, 30, QImage.Format.Format_RGB32)
    img.fill(0x224466)
    img.save(str(caminho_foto), "PNG")

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path)
    # Testa colisão com múltiplos arquivos em disco pelo fluxo real de carregamento
    dialogo.carregar_imagem_arquivo(caminho_foto)
    assert dialogo.input_nome_arquivo.text() == "foto_2.webp"

    # Testa com entrada de bytes brutos em carregar_imagem_externa
    dialogo.carregar_imagem_externa(b"fakebytes")
    assert dialogo.input_nome_arquivo.text().startswith("imagem_")


def test_dialogo_galeria_lista_imagens_em_memoria(qapp, tmp_path):
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.models.croqui_model import CroquiModel

    croqui = Croqui()
    model = CroquiModel(croqui)
    model._caminho_db_atual = tmp_path

    img = QImage(20, 20, QImage.Format.Format_RGB32)
    from PySide6.QtCore import QBuffer, QIODevice

    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.ReadWrite)
    img.save(buf, "WEBP")
    bytes_webp = bytes(buf.data())

    # Adiciona imagem apenas na RAM
    model.definir_imagem_memoria("imagens/apenas_na_ram.webp", bytes_webp)

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path, model=model)
    dialogo.tab_widget.setCurrentIndex(1)
    assert dialogo.lista_imagens.count() == 1
    assert dialogo.lista_imagens.item(0).text() == "apenas_na_ram.webp"


def test_dialogo_area_drop_clique_cancelado(qapp, tmp_path):
    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path)
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    event = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPointF(10, 10),
        QPointF(10, 10),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    with usar_dialogos_sistema_fake():
        dialogo.area_drop.mousePressEvent(event)
    assert dialogo.fonte_imagem_importacao is None


def test_dialogo_area_drop_clique_selecionado(qapp, tmp_path):
    arquivo_png = tmp_path / "selecionado.png"
    img = QImage(20, 20, QImage.Format.Format_RGB32)
    img.save(str(arquivo_png), "PNG")

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path)
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    event = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPointF(10, 10),
        QPointF(10, 10),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    with usar_dialogos_sistema_fake() as dialogos:
        dialogos.enfileirar_arquivo_abrir(str(arquivo_png), "PNG")
        dialogo.area_drop.mousePressEvent(event)
    assert dialogo.fonte_imagem_importacao == str(arquivo_png)


def test_dialogo_cabecalho_botao_selecionar(qapp, tmp_path):
    caminho_img = tmp_path / "foto_cabecalho.png"
    img = QImage(30, 30, QImage.Format.Format_RGB32)
    img.save(str(caminho_img), "PNG")

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path)
    assert hasattr(dialogo, "btn_selecionar")
    assert dialogo.btn_selecionar.text() == "Selecionar Imagem..."

    with usar_dialogos_sistema_fake() as dialogos:
        dialogos.enfileirar_arquivo_abrir(str(caminho_img), "PNG")
        dialogo.btn_selecionar.click()

    assert dialogo.input_nome_arquivo.text() == "foto_cabecalho.webp"


def test_dialogo_painel_metadados_ricos(qapp, tmp_path):
    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path)
    dialogo.show()
    assert hasattr(dialogo, "rotulo_metadados")
    assert dialogo.rotulo_metadados.isHidden() is True

    img = QImage(120, 80, QImage.Format.Format_RGB32)
    dialogo.carregar_imagem_externa(img)

    assert dialogo.rotulo_metadados.isVisible() is True
    texto_meta = dialogo.rotulo_metadados.text()
    assert "120 x 80 px" in texto_meta
    assert "WebP" in texto_meta


def test_dialogo_validacao_colisao_tempo_real(qapp, tmp_path):
    pasta_img = tmp_path / "imagens"
    pasta_img.mkdir(parents=True, exist_ok=True)
    (pasta_img / "conflito_disco.webp").write_bytes(b"dummy")

    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.models.croqui_model import CroquiModel

    croqui = Croqui()
    model = CroquiModel(croqui)
    model.definir_imagem_memoria("imagens/conflito_ram.webp", b"dummy")

    img = QImage(40, 40, QImage.Format.Format_RGB32)
    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path, model=model, imagem_inicial=img)
    dialogo.input_legenda.setText("Legenda válida")

    # Nome sem conflito
    dialogo.input_nome_arquivo.setText("nome_livre.webp")
    assert dialogo.rotulo_aviso.text() == ""
    assert dialogo.btn_inserir.isEnabled() is True

    # Conflito em disco
    dialogo.input_nome_arquivo.setText("conflito_disco.webp")
    assert "já existe na pasta imagens/" in dialogo.rotulo_aviso.text()
    assert dialogo.btn_inserir.isEnabled() is False

    # Conflito na RAM
    dialogo.input_nome_arquivo.setText("conflito_ram.webp")
    assert "já existe na memória RAM" in dialogo.rotulo_aviso.text()
    assert dialogo.btn_inserir.isEnabled() is False


def test_dialogo_obter_bytes_e_dimensoes(qapp, tmp_path):
    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path)
    assert dialogo.obter_bytes_imagem_processada() is None
    assert dialogo.obter_dimensoes_imagem() is None

    img = QImage(64, 32, QImage.Format.Format_RGB32)
    dialogo.carregar_imagem_externa(img)

    assert dialogo.obter_bytes_imagem_processada() is not None
    assert dialogo.obter_dimensoes_imagem() == (64, 32)


def test_dialogo_carregar_arquivo_inexistente_ou_erro(qapp, tmp_path):
    arquivo_bloqueado = tmp_path / "arquivo_bloqueado.png"
    arquivo_bloqueado.write_bytes(b"dummy")

    def falha_leitura_arquivo(caminho: Path) -> bytes:
        if "arquivo_bloqueado" in str(caminho):
            raise OSError("Falha de IO")
        return caminho.read_bytes()

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path, leitor_bytes=falha_leitura_arquivo)
    with usar_dialogos_sistema_fake() as dialogos:
        # Arquivo inexistente
        dialogo.carregar_imagem_arquivo(tmp_path / "nao_existe.png")
        assert len(dialogos.avisos) == 1

        # Erro de leitura
        dialogo.carregar_imagem_arquivo(arquivo_bloqueado)
        assert len(dialogos.avisos) == 2


def test_dialogo_heic_sem_suporte(qapp, tmp_path):
    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path, suporte_heif=lambda: False)
    bytes_fake_heic = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 30
    with usar_dialogos_sistema_fake() as dialogos:
        dialogo.carregar_imagem_bytes(bytes_fake_heic, nome_sugerido_origem="foto.heic")
        assert len(dialogos.avisos) == 1


def test_dialogo_imagem_inicial_caminho_com_excecao(qapp, tmp_path):
    caminho = tmp_path / "caminho_estranho.webp"
    img = QImage(20, 20, QImage.Format.Format_RGB32)
    img.save(str(caminho), "WEBP")

    def falha_resolve(p: Path) -> Path:
        if "caminho_estranho" in str(p):
            raise ValueError("Erro simulado")
        return p.resolve()

    with usar_dialogos_sistema_fake():
        dialogo = DialogoInserirImagemMarkdown(
            caminho_db=tmp_path, imagem_inicial=caminho, resolvedor_caminho=falha_resolve
        )
    assert dialogo.tab_widget.currentIndex() == 0


def test_dialogo_carregar_imagens_existentes_com_erro_de_leitura(qapp, tmp_path):
    pasta_img = tmp_path / "imagens"
    pasta_img.mkdir(parents=True, exist_ok=True)
    (pasta_img / "quebrada.webp").write_bytes(b"dados")

    def falha_leitura(caminho: Path) -> bytes:
        if caminho.name == "quebrada.webp":
            raise PermissionError("Sem permissão")
        return caminho.read_bytes()

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path, leitor_bytes=falha_leitura)
    dialogo.tab_widget.setCurrentIndex(1)
    assert dialogo.lista_imagens.count() == 0


def test_dialogo_markdown_abertura_lazy_sem_carregar_galeria_no_init(qapp, tmp_path):
    from editor.views.dialogos.componentes_dialogo_imagem import (
        limpar_cache_miniaturas_imagem,
    )

    limpar_cache_miniaturas_imagem()
    pasta_img = tmp_path / "imagens"
    pasta_img.mkdir(parents=True, exist_ok=True)
    img = QImage(80, 80, QImage.Format.Format_RGB32)
    img.fill(0x112233)
    img.save(str(pasta_img / "foto_lazy.webp"), "WEBP")

    leituras_disco: list[str] = []

    def contar_read_bytes(caminho: Path) -> bytes:
        leituras_disco.append(caminho.name)
        return caminho.read_bytes()

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path, leitor_bytes=contar_read_bytes)
    assert dialogo._galeria_carregada is False
    assert dialogo.lista_imagens.count() == 0
    assert leituras_disco == []

    # Ao trocar para a aba 1, carrega a galeria usando o cache
    dialogo.tab_widget.setCurrentIndex(1)
    assert dialogo._galeria_carregada is True
    assert dialogo.lista_imagens.count() == 1
    assert len(leituras_disco) == 1

    # Segunda instância do diálogo reutiliza o cache de miniaturas sem reler do disco
    dialogo_2 = DialogoInserirImagemMarkdown(caminho_db=tmp_path, leitor_bytes=contar_read_bytes)
    dialogo_2.tab_widget.setCurrentIndex(1)
    assert dialogo_2.lista_imagens.count() == 1
    assert len(leituras_disco) == 1


def test_dialogo_markdown_recorte_interativo_e_reversao(qapp, tmp_path):
    from PySide6.QtCore import QPoint

    dialogo_vazio = DialogoInserirImagemMarkdown(caminho_db=tmp_path)
    dialogo_vazio.aplicar_corte((0, 0, 10, 10))
    dialogo_vazio.reverter_corte()

    img = QImage(300, 200, QImage.Format.Format_RGB32)
    img.fill(0x336699)

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path, imagem_inicial=img)
    dialogo.resize(580, 560)
    dialogo.show()
    assert dialogo.obter_dimensoes_imagem() == (300, 200)
    assert hasattr(dialogo, "btn_recortar")
    assert hasattr(dialogo, "btn_reverter_corte")
    assert dialogo.btn_reverter_corte.isEnabled() is False

    # Seleciona via rubber-band no area_drop e clica no botão recortar
    ponto_ini = dialogo.area_drop.rect().center()
    ponto_fim = ponto_ini + QPoint(80, 60)
    from PySide6.QtGui import QMouseEvent

    ev_press = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        ponto_ini,
        ponto_ini,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    ev_move = QMouseEvent(
        QMouseEvent.Type.MouseMove,
        ponto_fim,
        ponto_fim,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    ev_rel = QMouseEvent(
        QMouseEvent.Type.MouseButtonRelease,
        ponto_fim,
        ponto_fim,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    dialogo.area_drop.mousePressEvent(ev_press)
    dialogo.area_drop.mouseMoveEvent(ev_move)
    dialogo.area_drop.mouseReleaseEvent(ev_rel)
    assert dialogo.btn_recortar.isEnabled() is True
    dialogo.btn_recortar.click()
    assert dialogo.corte_ativo is True
    assert dialogo.btn_reverter_corte.isEnabled() is True
    assert "Recortado" in dialogo.rotulo_metadados.text()

    dialogo.reverter_corte()
    assert dialogo.obter_dimensoes_imagem() == (300, 200)
    assert dialogo.btn_reverter_corte.isEnabled() is False


def test_dialogo_markdown_ignora_imagens_tombstonadas_na_galeria_e_nome_unico(qapp, tmp_path):
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.models.croqui_model import CroquiModel

    pasta_imagens = tmp_path / "imagens"
    pasta_imagens.mkdir(parents=True, exist_ok=True)
    img = QImage(30, 30, QImage.Format.Format_RGB32)
    img.fill(0x112233)
    img.save(str(pasta_imagens / "removida.webp"), "WEBP")
    img.save(str(pasta_imagens / "vigente.webp"), "WEBP")

    model = CroquiModel(Croqui())
    model.definir_caminho_db(tmp_path)
    model.remover_imagem_memoria("imagens/removida.webp")

    dialogo = DialogoInserirImagemMarkdown(caminho_db=tmp_path, model=model, imagem_inicial=img)
    dialogo.tab_widget.setCurrentIndex(1)
    nomes = [dialogo.lista_imagens.item(i).text() for i in range(dialogo.lista_imagens.count())]
    assert nomes == ["vigente.webp"]

    dialogo.tab_widget.setCurrentIndex(0)
    caminho_removida = tmp_path / "removida.png"
    img.save(str(caminho_removida), "PNG")
    dialogo.carregar_imagem_arquivo(caminho_removida)
    assert dialogo.input_nome_arquivo.text() == "removida.webp"
    dialogo.input_legenda.setText("Nova foto")
    assert dialogo.btn_inserir.isEnabled() is True
    assert dialogo.rotulo_aviso.text() == ""

    # Imagem presente apenas em memória gera sufixo incremental no nome sugerido
    model.definir_imagem_memoria("imagens/somente_memoria.webp", b"RIFF")
    caminho_nova = tmp_path / "somente_memoria.png"
    img.save(str(caminho_nova), "PNG")
    dialogo.carregar_imagem_arquivo(caminho_nova)
    assert dialogo.input_nome_arquivo.text() == "somente_memoria_1.webp"
