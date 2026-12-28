# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from dataclasses import dataclass, field

from aresta_api.proto.generated import croqui_pb2
from scripts.visualizar_uso_protobuf_lib import (
    BinaryPbCounter,
    DescriptorParser,
    FieldInfo,
    GraphvizRenderer,
    HeatmapCalculator,
    MessageInfo,
)


@dataclass
class _CampoDescriptorLocal:
    name: str
    type: int
    message_type: "_MensagemDescriptorLocal | None" = None


@dataclass
class _MensagemDescriptorLocal:
    name: str
    full_name: str
    fields: list[_CampoDescriptorLocal] = field(default_factory=list)


def test_parse_descriptor_simples_protobuf_real() -> None:
    parser = DescriptorParser()
    messages = parser.parse(croqui_pb2.Patrocinador.DESCRIPTOR)

    full_name = croqui_pb2.Patrocinador.DESCRIPTOR.full_name
    assert full_name in messages
    msg_info = messages[full_name]
    assert msg_info.name == "Patrocinador"
    nomes_campos = {f.name for f in msg_info.fields}
    assert "nome" in nomes_campos
    campo_nome = next(f for f in msg_info.fields if f.name == "nome")
    assert campo_nome.is_message is False


def test_parse_descriptor_aninhado_protobuf_real() -> None:
    parser = DescriptorParser()
    messages = parser.parse(croqui_pb2.Croqui.DESCRIPTOR)

    croqui_full = croqui_pb2.Croqui.DESCRIPTOR.full_name
    patrocinador_full = croqui_pb2.Patrocinador.DESCRIPTOR.full_name
    assert croqui_full in messages
    assert patrocinador_full in messages

    croqui_info = messages[croqui_full]
    campo_patr = next(f for f in croqui_info.fields if f.name == "patrocinadores")
    assert campo_patr.is_message is True
    assert campo_patr.message_full_name == patrocinador_full


def test_parse_previne_recursao_infinita_em_grafo_ciclico() -> None:
    # Descriptor cíclico autorreferente não deve causar recursão infinita
    node = _MensagemDescriptorLocal(name="Node", full_name="pacote.Node")
    node.fields.append(_CampoDescriptorLocal(name="child", type=11, message_type=node))
    parsed_node = DescriptorParser().parse(node)
    assert list(parsed_node.keys()) == ["pacote.Node"]
    assert parsed_node["pacote.Node"].fields[0].message_full_name == "pacote.Node"


def test_binary_pb_counter_mensagem_simples_real() -> None:
    counter = BinaryPbCounter()
    patr = croqui_pb2.Patrocinador(nome="Aresta")
    full_name = patr.DESCRIPTOR.full_name

    counter.process_file_message(patr, is_published=True)

    assert counter.total_all == 1
    assert counter.total_published == 1
    assert counter.counts[full_name]["nome"]["all"] == 1
    assert counter.counts[full_name]["nome"]["published"] == 1


def test_binary_pb_counter_aninhado_e_repeated_protobuf_real() -> None:
    counter = BinaryPbCounter()
    croqui = croqui_pb2.Croqui(nome="Pedra do Baú")
    croqui.patrocinadores.add(nome="Patrocinador 1")
    croqui.patrocinadores.add(nome="Patrocinador 2")
    elem = croqui.setores_ou_grupos.add()
    elem.setor.conteudo.nome = "Setor Central"

    croqui_full = croqui.DESCRIPTOR.full_name
    patr_full = croqui_pb2.Patrocinador.DESCRIPTOR.full_name
    setor_full = croqui_pb2.Setor.DESCRIPTOR.full_name

    counter.process_file_message(croqui, is_published=False)

    assert counter.total_all == 1
    assert counter.total_published == 0
    # Campo repeated contado uma única vez por arquivo
    assert counter.counts[croqui_full]["patrocinadores"]["all"] == 1
    assert counter.counts[patr_full]["nome"]["all"] == 1
    assert counter.counts[patr_full]["nome"]["published"] == 0
    # Campo singular aninhado (setor -> conteudo) também percorrido
    assert counter.counts[setor_full]["nome"]["all"] == 1

    assert counter.message_totals[croqui_full]["all"] == 1
    assert counter.message_totals[patr_full]["all"] == 1
    assert counter.message_totals[patr_full]["published"] == 0


def test_heatmap_calculator() -> None:
    assert HeatmapCalculator.get_color(0, 10) == ("#cccccc", "black")
    assert HeatmapCalculator.get_color(10, 10) == ("#ff0000", "white")
    r, _ = HeatmapCalculator.get_color(5, 10)
    assert r == "#7f007f"


def test_graphviz_renderer() -> None:
    msg_info = MessageInfo(name="Croqui", full_name="pacote.Croqui")
    msg_info.fields.append(FieldInfo(name="nome", is_message=False))
    msg_info.fields.append(FieldInfo(name="vias", is_message=True, message_full_name="pacote.Via"))

    messages = {
        "pacote.Croqui": msg_info,
        "pacote.Via": MessageInfo(name="Via", full_name="pacote.Via"),
    }

    counter = BinaryPbCounter()
    counter.total_all = 10
    counter.total_published = 5
    counter.counts = {
        "pacote.Croqui": {"nome": {"all": 10, "published": 5}, "vias": {"all": 2, "published": 0}}
    }
    custom_totals = {"pacote.Croqui": 10, "pacote.Via": 20}
    custom_comments = {
        ("Croqui", "__message__"): "Isto eh um croqui",
        ("Croqui", "vias"): "Lista de vias",
        ("Via", "__message__"): "Isto eh uma via",
    }

    renderer = GraphvizRenderer(
        messages, counter, custom_totals=custom_totals, comments=custom_comments
    )
    dot = renderer.render()

    assert "digraph" in dot
    assert "rankdir=LR" in dot
    assert "label=<" in dot
    assert "pacote.Croqui" in dot
    assert "<table" in dot
    assert "nome" in dot
    assert "bgcolor" in dot
    assert "color" in dot
    assert 'tooltip="Isto eh um croqui"' in dot
    assert 'tooltip="Lista de vias"' in dot
    assert 'tooltip="Isto eh uma via"' in dot
    assert "100%" in dot
    assert "20% (2/10)" in dot
    assert "0% (0/10)" in dot
    assert '"pacote.Croqui":"vias":e -> "pacote.Via":w;' in dot


def test_graphviz_renderer_filter_unused() -> None:
    msg_info = MessageInfo(name="Croqui", full_name="pacote.Croqui")
    msg_info.fields.append(FieldInfo(name="usado", is_message=False))
    msg_info.fields.append(FieldInfo(name="nao_usado", is_message=False))
    msg_info.fields.append(FieldInfo(name="vias", is_message=True, message_full_name="pacote.Via"))

    msg_via = MessageInfo(name="Via", full_name="pacote.Via")
    msg_via.fields.append(FieldInfo(name="nao_usado_via", is_message=False))

    msg_isolada = MessageInfo(name="Isolada", full_name="pacote.Isolada")
    msg_isolada.fields.append(FieldInfo(name="nao_usado_iso", is_message=False))

    messages = {"pacote.Croqui": msg_info, "pacote.Via": msg_via, "pacote.Isolada": msg_isolada}

    counter = BinaryPbCounter()
    counter.total_all = 10
    counter.total_published = 10
    counter.counts = {
        "pacote.Croqui": {
            "usado": {"all": 10, "published": 10},
            "nao_usado": {"all": 0, "published": 0},
            "vias": {"all": 5, "published": 5},
        },
        "pacote.Via": {"nao_usado_via": {"all": 0, "published": 0}},
        "pacote.Isolada": {"nao_usado_iso": {"all": 0, "published": 0}},
    }

    renderer = GraphvizRenderer(messages, counter, filter_unused=True)
    dot = renderer.render()

    assert "usado" in dot
    assert "vias" in dot
    assert '"pacote.Croqui":"vias":e -> "pacote.Via":w;' in dot
    assert "nao_usado" not in dot
    assert "nao_usado_via" not in dot
    assert "Isolada" not in dot
    assert "<i>Nenhum campo utilizado</i>" in dot


def test_graphviz_renderer_single_column_e_tooltips_fallback() -> None:
    msg_indice = MessageInfo(name="Indice", full_name="pacote.Indice")
    msg_indice.fields.append(
        FieldInfo(name="resumo", is_message=True, message_full_name="pacote.Resumo")
    )
    msg_indice.fields.append(
        FieldInfo(name="fonte", is_message=False, is_enum=True, enum_full_name="pacote.Fonte.Enum")
    )
    msg_indice.fields.append(
        FieldInfo(name="grau", is_message=False, is_enum=True, enum_full_name="pacote.Grau")
    )

    msg_resumo = MessageInfo(name="Resumo", full_name="pacote.Resumo")
    messages = {"pacote.Indice": msg_indice, "pacote.Resumo": msg_resumo}

    counter = BinaryPbCounter()
    counter.total_all = 2
    counter.total_published = 2
    counter.message_totals = {"pacote.Indice": {"all": 2, "published": 2}}
    counter.counts = {
        "pacote.Indice": {
            "resumo": {"all": 2, "published": 2},
            "fonte": {"all": 1, "published": 1},
            "grau": {"all": 1, "published": 1},
        }
    }
    comments = {
        ("Resumo", "__message__"): "Doc de Resumo",
        ("Fonte", "__message__"): "Doc de Fonte Enum",
        ("Grau", "__message__"): "Doc de Grau",
    }

    renderer = GraphvizRenderer(
        messages,
        counter,
        single_column=True,
        comments=comments,
    )
    dot = renderer.render()

    assert 'colspan="3"' in dot
    assert "<b>Relativo</b>" in dot
    assert "<b>Absoluto</b>" in dot
    assert 'tooltip="Doc de Resumo"' in dot
    assert 'tooltip="Doc de Fonte Enum"' in dot
    assert 'tooltip="Doc de Grau"' in dot
