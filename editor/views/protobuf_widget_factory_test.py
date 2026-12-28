# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import pytest
from PySide6.QtWidgets import QApplication, QLineEdit, QSpinBox

from aresta_api.proto.generated.croqui_pb2 import Croqui, ViaMovel
from editor.views.protobuf_widget_factory import ProtobufWidgetFactory


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_primitive_widgets(qapp):
    croqui = Croqui()
    # id (string)
    widget_id = ProtobufWidgetFactory.create_widget(croqui.DESCRIPTOR.fields_by_name["id"])
    assert isinstance(widget_id, QLineEdit)

    viamovel = ViaMovel()
    # extensao (int32)
    widget_extensao = ProtobufWidgetFactory.create_widget(
        viamovel.DESCRIPTOR.fields_by_name["extensao"]
    )
    assert isinstance(widget_extensao, QSpinBox)


def test_label_extraction(qapp):
    # Testa a leitura de (aresta.texto_na_ui) ou fallback para o nome do campo
    croqui = Croqui()
    label = ProtobufWidgetFactory.get_label(croqui.DESCRIPTOR.fields_by_name["id"])
    # Se não tiver texto_na_ui, retorna o nome do campo capitalizado 'Id'
    assert label == "Id" or label == "Identificador"


def test_comment_extraction(qapp):
    croqui = Croqui()
    tooltip = ProtobufWidgetFactory.get_tooltip(croqui.DESCRIPTOR.fields_by_name["id"])
    assert isinstance(tooltip, str)


def test_booleano_widget_e_labels_customizados(qapp):
    from PySide6.QtWidgets import QComboBox

    from aresta_api.proto.generated.croqui_pb2 import Setor

    campo_sinal = Setor.DESCRIPTOR.fields_by_name["sinal_de_celular"]
    widget = ProtobufWidgetFactory.create_widget(campo_sinal)

    assert isinstance(widget, QComboBox)
    assert widget.count() == 3
    assert widget.itemText(0) == "Não informado"
    assert widget.itemData(0) is None
    assert widget.itemText(1) == "Possui sinal"
    assert widget.itemData(1) is True
    assert widget.itemText(2) == "Sem sinal"
    assert widget.itemData(2) is False


def test_booleano_widget_labels_padrao(qapp):

    from aresta_api.proto.generated.croqui_pb2 import Croqui

    # Campo booleano sem anotações específicas
    campo_rev = Croqui.DESCRIPTOR.fields_by_name["revisado_manualmente"]
    labels = ProtobufWidgetFactory.get_booleano_labels(campo_rev)
    assert labels == ("Não informado", "Revisado", "Não revisado")


def test_float_widget_como_qlineedit(qapp):
    from google.protobuf.descriptor import FieldDescriptor
    from PySide6.QtWidgets import QLineEdit

    from aresta_api.proto.generated.croqui_pb2 import Mapa

    campo_zoom = Mapa.AjusteDeCamera.DESCRIPTOR.fields_by_name["zoom"]
    assert campo_zoom.type == FieldDescriptor.TYPE_FLOAT

    widget = ProtobufWidgetFactory.create_widget(campo_zoom)
    assert isinstance(widget, QLineEdit)
    assert widget.validator() is not None


def test_inteiro_widget_spinbox_nullable(qapp):
    from aresta_api.proto.generated.croqui_pb2 import ViaEsportiva
    from editor.views.protobuf_widget_factory import SpinBoxVazio

    campo_extensao = ViaEsportiva.DESCRIPTOR.fields_by_name["extensao"]
    widget = ProtobufWidgetFactory.create_widget(campo_extensao)
    assert isinstance(widget, SpinBoxVazio)
    assert widget.textFromValue(widget.VALOR_NULO) == ""


def test_spinbox_vazio_comportamento_setas_e_esvaziamento(qapp):
    from editor.views.protobuf_widget_factory import SpinBoxVazio

    spin = SpinBoxVazio()
    spin.setValue(spin.VALOR_NULO)

    # 1. Estado inicial nulo é vazio
    assert spin.textFromValue(spin.VALOR_NULO) == ""
    assert spin.valueFromText("") == spin.VALOR_NULO

    # 2. Apertar para cima no estado vazio vira 0
    spin.stepBy(1)
    assert spin.value() == 0
    assert spin.textFromValue(0) == "0"

    # 3. Reset para vazio e apertar para baixo vira 0
    spin.setValue(spin.VALOR_NULO)
    spin.stepBy(-1)
    assert spin.value() == 0

    # 4. Incremento normal a partir de valor numérico
    spin.stepBy(1)
    assert spin.value() == 1
    spin.stepBy(-1)
    assert spin.value() == 0


def test_spinbox_vazio_ignora_scroll_do_mouse(qapp):
    """Garante que eventos de scroll do mouse (wheelEvent) são ignorados pelo SpinBoxVazio,
    propagando para o pai e não alterando o valor do número."""
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication

    from editor.views.protobuf_widget_factory import SpinBoxVazio

    spin = SpinBoxVazio()
    spin.setValue(10)

    # Cria evento de rolagem para cima (angleDelta y = 120)
    event = QWheelEvent(
        QPointF(10, 10),
        QPointF(10, 10),
        QPoint(0, 0),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )

    QApplication.sendEvent(spin, event)

    # O evento não deve ser aceito (ignore) e o valor não deve mudar
    assert not event.isAccepted()
    assert spin.value() == 10


def test_combobox_sem_scroll_ignora_wheel_event(qapp):
    """Garante que eventos de scroll do mouse (wheelEvent) são ignorados pelo ComboBoxSemScroll,
    não alterando o índice selecionado."""
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication

    from editor.views.protobuf_widget_factory import ComboBoxSemScroll

    combo = ComboBoxSemScroll()
    combo.addItem("Opção 1", 1)
    combo.addItem("Opção 2", 2)
    combo.setCurrentIndex(0)

    # Cria evento de rolagem para baixo (angleDelta y = -120)
    event = QWheelEvent(
        QPointF(10, 10),
        QPointF(10, 10),
        QPoint(0, 0),
        QPoint(0, -120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )

    QApplication.sendEvent(combo, event)

    # O evento deve ser ignorado e a seleção deve permanecer no índice 0
    assert not event.isAccepted()
    assert combo.currentIndex() == 0


def test_booleano_e_enum_usam_combobox_sem_scroll(qapp):
    """Garante que campos booleanos e enums instanciam ComboBoxSemScroll."""
    from aresta_api.proto.generated.croqui_pb2 import Setor, ViaEsportiva
    from editor.views.protobuf_widget_factory import ComboBoxSemScroll

    campo_bool = Setor.DESCRIPTOR.fields_by_name["sinal_de_celular"]
    campo_enum = ViaEsportiva.DESCRIPTOR.fields_by_name["tipo_parede"]

    widget_bool = ProtobufWidgetFactory.create_widget(campo_bool)
    widget_enum = ProtobufWidgetFactory.create_widget(campo_enum)

    assert isinstance(widget_bool, ComboBoxSemScroll)
    assert isinstance(widget_enum, ComboBoxSemScroll)


def test_idioma_original_croqui_usa_combobox_sem_scroll_com_9_idiomas_autonimos(qapp):
    """Garante que Croqui.idioma_original renderiza ComboBoxSemScroll com os 9 idiomas (SIGLA · Autônimo)."""
    from aresta_api.proto.generated.croqui_pb2 import Croqui
    from editor.core.traducoes_croqui import IDIOMAS_SUPORTADOS, rotulo_idioma
    from editor.views.protobuf_widget_factory import ComboBoxSemScroll

    campo_idioma = Croqui.DESCRIPTOR.fields_by_name["idioma_original"]
    widget = ProtobufWidgetFactory.create_widget(campo_idioma)

    assert isinstance(widget, ComboBoxSemScroll)
    assert widget.count() == 9
    codigos = tuple(widget.itemData(i) for i in range(widget.count()))
    rotulos = [widget.itemText(i) for i in range(widget.count())]
    assert codigos == IDIOMAS_SUPORTADOS
    assert rotulos == [rotulo_idioma(c) for c in IDIOMAS_SUPORTADOS]
    assert widget.placeholderText() == "Não informado"


def test_spinbox_vazio_apagar_com_backspace_mantem_vazio_ao_perder_foco(qapp):
    """Garante que apagar o texto de um spinbox (deixando vazio) mantém o estado nulo/vazio
    ao perder o foco, em vez de reverter para o valor anterior ou 0."""
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QFocusEvent
    from PySide6.QtWidgets import QApplication

    from editor.views.protobuf_widget_factory import SpinBoxVazio

    spin = SpinBoxVazio()
    spin.setValue(5)
    assert spin.value() == 5
    assert spin.text() == "5"

    # Simula o usuário apagando o texto
    spin.lineEdit().setText("")

    # Simula a perda de foco (focusOutEvent)
    event = QFocusEvent(QEvent.Type.FocusOut)
    QApplication.sendEvent(spin, event)

    assert spin.value() == spin.VALOR_NULO
    assert spin.text() == ""
    assert spin.lineEdit().text() == ""


def test_widgets_coordenada_e_imagem(qapp):
    from aresta_api.proto.generated.croqui_pb2 import Coordenada, Croqui
    from editor.views.widget_campo_coordenada_e7 import TipoCoordenada, WidgetCampoCoordenadaE7
    from editor.views.widget_campo_imagem import WidgetCampoImagem

    campo_lat = Coordenada.DESCRIPTOR.fields_by_name["latitude"]
    campo_lon = Coordenada.DESCRIPTOR.fields_by_name["longitude"]
    campo_thumb = Croqui.DESCRIPTOR.fields_by_name["caminho_thumbnail"]

    w_lat = ProtobufWidgetFactory.create_widget(campo_lat)
    w_lon = ProtobufWidgetFactory.create_widget(campo_lon)
    w_thumb = ProtobufWidgetFactory.create_widget(campo_thumb)

    assert isinstance(w_lat, WidgetCampoCoordenadaE7)
    assert w_lat.tipo == TipoCoordenada.LATITUDE

    assert isinstance(w_lon, WidgetCampoCoordenadaE7)
    assert w_lon.tipo == TipoCoordenada.LONGITUDE

    assert isinstance(w_thumb, WidgetCampoImagem)
    assert w_thumb.nome_arquivo_fixo == "thumbnail.webp"

    from aresta_api.proto.generated.croqui_pb2 import Setor
    from editor.core.processamento_imagem_campo import AREA_MAXIMA_ESCALADA, AREA_MAXIMA_PADRAO

    campo_capa = Setor.DESCRIPTOR.fields_by_name["caminho_imagem_capa"]
    w_capa = ProtobufWidgetFactory.create_widget(campo_capa)
    assert isinstance(w_capa, WidgetCampoImagem)
    assert w_capa.nome_arquivo_fixo is None
    assert w_capa.area_maxima == AREA_MAXIMA_ESCALADA
    assert w_thumb.area_maxima == AREA_MAXIMA_PADRAO


def test_widget_nome_arquivo(qapp):
    """Garante que campos anotados com CampoFormatoUi.NOME_ARQUIVO instanciam WidgetCampoNomeArquivo."""
    from aresta_api.proto.generated.croqui_pb2 import MetadadosArquivoNoEditor
    from editor.views.widget_campo_nome_arquivo import WidgetCampoNomeArquivo

    campo_caminho_novo = MetadadosArquivoNoEditor.DESCRIPTOR.fields_by_name["caminho_novo"]
    widget = ProtobufWidgetFactory.create_widget(campo_caminho_novo)
    assert isinstance(widget, WidgetCampoNomeArquivo)
    assert ProtobufWidgetFactory.get_label(campo_caminho_novo) == "Nome do arquivo"


def test_spinbox_vazio_value_from_text_e_validate_completos(qapp):
    from PySide6.QtGui import QValidator

    from editor.views.protobuf_widget_factory import SpinBoxVazio

    spin = SpinBoxVazio()
    assert spin.valueFromText("42") == 42
    assert spin.valueFromText("  -7 ") == -7
    assert spin.valueFromText("invalido") == spin.VALOR_NULO

    assert spin.validate("", 0)[0] == QValidator.State.Acceptable
    assert spin.validate("-", 0)[0] == QValidator.State.Intermediate
    assert spin.validate("123", 0)[0] == QValidator.State.Acceptable
    assert spin.validate("99999999999999", 0)[0] == QValidator.State.Invalid
    assert spin.validate("abc", 0)[0] == QValidator.State.Invalid


def test_get_label_mensagem_e_tooltip_sem_containing_type(qapp):
    from types import SimpleNamespace

    from aresta_api.proto.generated.croqui_pb2 import Coordenada, Mapa, PaginaTexto

    # Descriptor de mensagem com mensagem_texto_na_ui e sem extensão
    assert ProtobufWidgetFactory.get_label(PaginaTexto.DESCRIPTOR) == "Página"
    assert ProtobufWidgetFactory.get_label(Coordenada.DESCRIPTOR) == "Coordenada"

    # Campo booleano sem extensões customizadas usa padrões (Não informado, Sim, Não)
    campo_preenchido = Mapa.PontoDeInteresse.DESCRIPTOR.fields_by_name["preenchido"]
    assert ProtobufWidgetFactory.get_booleano_labels(campo_preenchido) == (
        "Não informado",
        "Sim",
        "Não",
    )

    # Field descriptor sem containing_type retorna tooltip vazio
    desc_sem_pai = SimpleNamespace(containing_type=None, name="qualquer")
    assert ProtobufWidgetFactory.get_tooltip(desc_sem_pai) == ""
