# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para NavegacaoController e integração com QUndoStack."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QUndoStack

from aresta_api.proto.generated import croqui_pb2
from editor.controllers.navegacao_controller import NavegacaoController
from editor.models.croqui_model import CroquiModel
from scripts.gerenciar_uids_lib import validar_uid


def _criar_modelo_croqui() -> tuple[CroquiModel, QUndoStack, NavegacaoController]:
    croqui = croqui_pb2.Croqui(id="br_mg_teste", nome="Pedra Teste", uid="croquiUid00001")
    sg_grupo = croqui.setores_ou_grupos.add()
    sg_grupo.grupo.conteudo.uid = "grupoUid000001"
    sg_grupo.grupo.conteudo.nome = "Grupo Norte"
    setor_interno = sg_grupo.grupo.conteudo.setores.add()
    setor_interno.conteudo.uid = "setorUid000001"
    setor_interno.conteudo.nome = "Setor Totem"
    esc = setor_interno.conteudo.escaladas.add(uid="viaUid00000001")
    esc.via_esportiva.nome = "Via Clássica"

    sg_setor = croqui.setores_ou_grupos.add()
    sg_setor.setor.conteudo.uid = "setorUid000002"
    sg_setor.setor.conteudo.nome = "Setor Sul"

    model = CroquiModel(croqui)
    stack = QUndoStack()
    ctrl = NavegacaoController(model, stack)
    return model, stack, ctrl


def test_integrar_mapa_proposto_e_desfazer_restaura_estado_vazio() -> None:
    model, stack, ctrl = _criar_modelo_croqui()
    assert ctrl.obter_mapa_navegacao().trechos == []

    proposto = croqui_pb2.MapaNavegacao()
    est = proposto.estacionamentos.add(nome="Estacionamento Principal")
    est.localizacao.latitude = -200800000
    est.localizacao.longitude = -443200000
    tr = proposto.trechos.add(
        nome="Descida Rapel",
        modalidade=croqui_pb2.ModalidadeTrecho.RAPEL,
        sentido=croqui_pb2.SentidoTrecho.BIDIRECIONAL,
    )
    tr.pontos.add(latitude=-200800000, longitude=-443200000)
    tr.pontos.add(latitude=-200810000, longitude=-443210000)

    ctrl.integrar_mapa_proposto(proposto, amostrador_cota=lambda _lat, _lon: 1200.0)

    atual = ctrl.obter_mapa_navegacao()
    assert len(atual.estacionamentos) == 1
    assert len(atual.trechos) == 1
    # Rapel força sentido unidirecional e calcula precomputados
    assert atual.trechos[0].sentido == croqui_pb2.SentidoTrecho.APENAS_ORIGEM_DESTINO
    assert atual.trechos[0].precomputados.extensao_metros > 100
    assert atual.trechos[0].precomputados.duracao_volta_segundos == 0
    assert stack.count() == 1

    stack.undo()
    assert len(ctrl.obter_mapa_navegacao().trechos) == 0
    assert model.obter_croqui_readonly().mapa_navegacao.WhichOneof("arquivo") is None

    stack.redo()
    assert len(ctrl.obter_mapa_navegacao().trechos) == 1


def test_listar_entidades_catalogo() -> None:
    _, _, ctrl = _criar_modelo_croqui()
    entidades = ctrl.listar_entidades_catalogo()
    uids = [u for u, _, _ in entidades]
    assert uids == ["grupoUid000001", "setorUid000001", "viaUid00000001", "setorUid000002"]
    assert ctrl.listar_uids_setores_e_grupos() == [
        "grupoUid000001",
        "setorUid000001",
        "setorUid000002",
    ]


def test_adicionar_alterar_inverter_e_mover_bifurcacao_conjunta_com_mesclagem() -> None:
    _, stack, ctrl = _criar_modelo_croqui()
    bif = (-200805000, -443205000)
    idx_t0 = ctrl.adicionar_trecho(
        [(-200800000, -443200000), bif],
        nome="Tronco",
    )
    idx_t1 = ctrl.adicionar_trecho(
        [bif, (-200810000, -443210000)],
        nome="Ramal A",
    )
    idx_t2 = ctrl.adicionar_trecho(
        [(-200812000, -443202000), (-200808000, -443204000), bif],
        nome="Ramal B",
    )
    ctrl.adicionar_marco(bif, titulo="Placa Bifurcação")
    ctrl.adicionar_estacionamento(bif, nome="Vaga Auxiliar")
    ctrl.adicionar_destino("setorUid000001", bif)
    assert (idx_t0, idx_t1, idx_t2) == (0, 1, 2)

    with pytest.raises(ValueError, match="2 pontos"):
        ctrl.adicionar_trecho([bif])

    # Move vértice intermediário isolado
    ctrl.mover_vertice_trecho(2, 1, (-200808500, -443204500))
    assert ctrl.obter_mapa_navegacao().trechos[2].pontos[1].latitude == -200808500

    # Arrasta a bifurcação em duas etapas com mesmo session_id -> deve mesclar em 1 comando!
    contagem_antes = stack.count()
    nova_bif_1 = (-200805200, -443205200)
    nova_bif_2 = (-200805500, -443205500)
    ctrl.mover_vertice_trecho(0, 1, nova_bif_1, pode_mesclar=True, session_id="arraste_bif_1")
    ctrl.mover_vertice_trecho(0, 1, nova_bif_2, pode_mesclar=True, session_id="arraste_bif_1")
    assert stack.count() == contagem_antes + 1

    mapa = ctrl.obter_mapa_navegacao()
    assert (mapa.trechos[0].pontos[-1].latitude, mapa.trechos[0].pontos[-1].longitude) == nova_bif_2
    assert (mapa.trechos[1].pontos[0].latitude, mapa.trechos[1].pontos[0].longitude) == nova_bif_2
    assert (mapa.trechos[2].pontos[-1].latitude, mapa.trechos[2].pontos[-1].longitude) == nova_bif_2
    assert (mapa.marcos[0].localizacao.latitude, mapa.marcos[0].localizacao.longitude) == nova_bif_2
    assert (
        mapa.estacionamentos[0].localizacao.latitude,
        mapa.estacionamentos[0].localizacao.longitude,
    ) == nova_bif_2
    assert (
        mapa.destinos[0].localizacao.latitude,
        mapa.destinos[0].localizacao.longitude,
    ) == nova_bif_2

    # Alterar propriedades + inverter pontos + forçar unidirecional em RAPEL
    ctrl.alterar_propriedades_trecho(
        1,
        nome="Rapel Sul",
        modalidade=croqui_pb2.ModalidadeTrecho.RAPEL,
        ocultar_exportacao_osm=True,
        inverter_pontos=True,
    )
    tr_alt = ctrl.obter_mapa_navegacao().trechos[1]
    assert tr_alt.nome == "Rapel Sul"
    assert tr_alt.sentido == croqui_pb2.SentidoTrecho.APENAS_ORIGEM_DESTINO
    assert tr_alt.ocultar_exportacao_osm is True
    assert (tr_alt.pontos[-1].latitude, tr_alt.pontos[-1].longitude) == nova_bif_2


def test_dividir_e_juntar_trechos_preserva_topologia_e_rejeita_desconexos() -> None:
    _, stack, ctrl = _criar_modelo_croqui()
    ctrl.adicionar_trecho(
        [(-200800000, -443200000), (-200810000, -443210000)],
        nome="Trilha Longa",
    )
    corte = (-200805000, -443205000)
    with pytest.raises(ValueError, match="Segmento inválido"):
        ctrl.dividir_trecho(0, 5, corte)
    idx_a, idx_b = ctrl.dividir_trecho(0, 0, corte)
    assert (idx_a, idx_b) == (0, 1)

    mapa = ctrl.obter_mapa_navegacao()
    assert len(mapa.trechos) == 2
    assert (mapa.trechos[0].pontos[-1].latitude, mapa.trechos[0].pontos[-1].longitude) == corte
    assert (mapa.trechos[1].pontos[0].latitude, mapa.trechos[1].pontos[0].longitude) == corte

    idx_fundido = ctrl.juntar_trechos(0, 1)
    assert idx_fundido == 0
    assert len(ctrl.obter_mapa_navegacao().trechos) == 1
    assert len(ctrl.obter_mapa_navegacao().trechos[0].pontos) == 3

    # Adiciona trecho desconectado e verifica erro ao tentar juntar
    ctrl.adicionar_trecho([(-200900000, -443900000), (-200910000, -443910000)])
    with pytest.raises(ValueError, match="adjacentes"):
        ctrl.juntar_trechos(0, 1)
    with pytest.raises(ValueError, match="distintos"):
        ctrl.juntar_trechos(0, 0)

    stack.undo()
    stack.undo()
    assert len(ctrl.obter_mapa_navegacao().trechos) == 2


def test_crud_pontos_foto_marco_exclusao_em_lote_e_resolucao_conflitos() -> None:
    model, stack, ctrl = _criar_modelo_croqui()
    ctrl.adicionar_estacionamento(
        (-200800000, -443200000),
        nome="Estacionamento A",
        tipo_veiculo=croqui_pb2.TipoAcessoVeiculo.QUATRO_POR_QUATRO,
        url_google_maps="https://maps.google.com/?q=-20.08,-44.32",
        descricao="4 vagas",
    )
    ctrl.atualizar_estacionamento(
        0,
        nome="Estacionamento Principal",
        localizacao_e7=(-200800100, -443200100),
        tipo_veiculo=croqui_pb2.TipoAcessoVeiculo.PASSEIO,
        url_google_maps="https://maps.google.com/?q=-20.08001,-44.32001",
        descricao="10 vagas",
    )
    ctrl.adicionar_destino(
        "setorUid000001",
        (-200805000, -443205000),
        poligono_area_e7=[
            (-200804900, -443204900),
            (-200805100, -443204900),
            (-200805100, -443205100),
        ],
    )
    ctrl.atualizar_destino(
        0,
        alvo_uid="setorUid000002",
        localizacao_e7=(-200805200, -443205200),
        poligono_area_e7=[(-200805100, -443205100), (-200805300, -443205300)],
    )
    ctrl.adicionar_marco(
        (-200802000, -443202000),
        titulo="Bifurcação",
        caminho_foto="imagens/marco_bif.webp",
        bytes_foto_webp=b"WEBP_FAKE_1",
    )
    assert model.obter_bytes_imagem("imagens/marco_bif.webp") == b"WEBP_FAKE_1"

    ctrl.atualizar_marco(
        0,
        localizacao_e7=(-200802100, -443202100),
        titulo="Bifurcação Atualizada",
        tipo=croqui_pb2.TipoMarco.PORTEIRA,
        descricao="Porteira azul",
        caminho_foto="imagens/marco_porteira.webp",
        bytes_foto_webp=b"WEBP_FAKE_2",
    )
    assert model.obter_bytes_imagem("imagens/marco_porteira.webp") == b"WEBP_FAKE_2"

    # Simula conflitos em um marco e em um destino via integrar_mapa_proposto
    mapa_c = ctrl.obter_mapa_navegacao()
    m_conf = mapa_c.marcos.add(titulo="Wpt 1", descricao="A")
    m_conf.localizacao.latitude = -200803000
    m_conf.localizacao.longitude = -443203000
    m_conf.variantes_conflito.add(arquivo_origem="a.gpx", titulo="Wpt 1", descricao="A")
    m_conf.variantes_conflito.add(arquivo_origem="b.gpx", titulo="Wpt 2", descricao="B")

    m_para_dest = mapa_c.marcos.add(titulo="Setor Totem", descricao="Bloco")
    m_para_dest.localizacao.latitude = -200804000
    m_para_dest.localizacao.longitude = -443204000
    m_para_dest.variantes_conflito.add(arquivo_origem="a.gpx", titulo="Totem")

    mapa_c.destinos[0].variantes_conflito.add(arquivo_origem="c.gpx", titulo="Sul")
    ctrl.integrar_mapa_proposto(mapa_c)

    # Resolve conflito mantendo como Marco único
    ctrl.resolver_conflito_waypoint(
        "marco",
        1,
        titulo="Bifurcação Consolidada",
        descricao="Siga à direita na pedra grande",
        tipo_marco=croqui_pb2.TipoMarco.ORIENTACAO_BIFURCACAO,
    )
    assert len(ctrl.obter_mapa_navegacao().marcos[1].variantes_conflito) == 0
    assert ctrl.obter_mapa_navegacao().marcos[1].titulo == "Bifurcação Consolidada"

    # Resolve conflito de marco promovendo-o para PontoDestinoEscalada vinculado a alvo_uid
    ctrl.resolver_conflito_waypoint("marco", 2, alvo_uid="setorUid000001")
    mapa_pos_conv = ctrl.obter_mapa_navegacao()
    assert len(mapa_pos_conv.marcos) == 2
    assert len(mapa_pos_conv.destinos) == 2
    assert mapa_pos_conv.destinos[1].alvo_uid == "setorUid000001"

    # Resolve conflito diretamente em destino
    ctrl.resolver_conflito_waypoint("destino", 0, alvo_uid="setorUid000002")
    assert len(ctrl.obter_mapa_navegacao().destinos[0].variantes_conflito) == 0

    with pytest.raises(ValueError, match="Categoria"):
        ctrl.resolver_conflito_waypoint("invalida", 0)

    # Exclusão em lote (trechos, vértices parciais e degeneração de trecho de 2 pts)
    ctrl.adicionar_trecho(
        [(-200800000, -443200000), (-200801000, -443201000), (-200802000, -443202000)],
        nome="Trilha 3 pts",
    )
    ctrl.adicionar_trecho(
        [(-200810000, -443210000), (-200811000, -443211000)],
        nome="Trilha 2 pts excluída por índice",
    )
    ctrl.adicionar_trecho(
        [(-200820000, -443220000), (-200821000, -443221000)],
        nome="Trilha 2 pts degenerada por remoção de vértice",
    )
    ctrl.excluir_selecao_em_lote(
        indices_trechos=[1],
        vertices_trechos=[(0, 1), (2, 0)],
        indices_estacionamentos=[0],
        indices_destinos=[0],
        indices_marcos=[0],
    )
    mapa_limpo = ctrl.obter_mapa_navegacao()
    assert len(mapa_limpo.trechos) == 1
    assert len(mapa_limpo.trechos[0].pontos) == 2
    assert len(mapa_limpo.estacionamentos) == 0
    assert len(mapa_limpo.destinos) == 1
    assert len(mapa_limpo.marcos) == 1

    stack.undo()
    assert len(ctrl.obter_mapa_navegacao().trechos) == 3


def test_aplicar_base_vetorial_sincronizada_e_gerenciador_historico() -> None:
    from editor.core.historico import GerenciadorHistorico

    croqui = croqui_pb2.Croqui(id="br_mg_hist", nome="Pedra", uid="croquiUid00009")
    model = CroquiModel(croqui)
    historico = GerenciadorHistorico()
    ctrl = NavegacaoController(model, historico)

    ctrl.adicionar_trecho(
        [(-200800000, -443200000), (-200805000, -443205000)],
        nome="Subida",
    )
    base = croqui_pb2.BaseContextoVetorial(versao=1)
    base.envelope.min_latitude_e7 = -201000000
    base.envelope.min_longitude_e7 = -443500000
    base.envelope.max_latitude_e7 = -200600000
    base.envelope.max_longitude_e7 = -443000000
    base.curvas_nivel.add(
        cota_metros=1250,
        mestra=True,
        lat_inicial_e7=-200800000,
        lon_inicial_e7=-443200000,
        deltas_lat_lon_e7=[1000, 1000],
    )

    ctrl.aplicar_base_vetorial_sincronizada(
        base,
        amostrador_cota=lambda lat, _lon: 1100.0 if lat > -20.0802 else 1280.0,
    )
    # Alterar sentido sem novo amostrador preserva as cotas_metros já salvas no trecho
    ctrl.alterar_propriedades_trecho(
        0,
        sentido=croqui_pb2.SentidoTrecho.APENAS_ORIGEM_DESTINO,
    )
    mapa = ctrl.obter_mapa_navegacao()
    assert mapa.base_vetorial.conteudo.versao == 1
    assert len(mapa.base_vetorial.conteudo.curvas_nivel) == 1
    assert mapa.trechos[0].precomputados.subida_ida_metros == 180
    assert mapa.trechos[0].precomputados.duracao_volta_segundos == 0
    assert list(mapa.trechos[0].precomputados.cotas_metros) == [1100, 1280]

    historico.undo()
    historico.undo()
    assert not ctrl.obter_mapa_navegacao().HasField("base_vetorial")


def test_inserir_e_remover_vertice_trecho_com_validacao_e_undo() -> None:
    croqui = croqui_pb2.Croqui(id="br_mg_nos", nome="Croqui Nós", uid="croquiNos000001")
    model = CroquiModel(croqui)
    stack = QUndoStack()
    ctrl = NavegacaoController(model, stack)

    ctrl.adicionar_trecho(
        [(-200800000, -443200000), (-200810000, -443210000)],
        nome="Trilha Base",
    )

    with pytest.raises(ValueError, match="Segmento"):
        ctrl.inserir_vertice_trecho(0, 5, (-200805000, -443205000))
    with pytest.raises(ValueError, match="2 pontos"):
        ctrl.remover_vertice_trecho(0, 0)

    idx_novo = ctrl.inserir_vertice_trecho(0, 0, (-200805000, -443205000))
    assert idx_novo == 1
    pts = [(p.latitude, p.longitude) for p in ctrl.obter_mapa_navegacao().trechos[0].pontos]
    assert pts == [
        (-200800000, -443200000),
        (-200805000, -443205000),
        (-200810000, -443210000),
    ]

    ctrl.remover_vertice_trecho(0, 1)
    assert len(ctrl.obter_mapa_navegacao().trechos[0].pontos) == 2

    stack.undo()
    assert len(ctrl.obter_mapa_navegacao().trechos[0].pontos) == 3
    stack.undo()
    assert len(ctrl.obter_mapa_navegacao().trechos[0].pontos) == 2


def test_ciclo_de_vida_uids_navegacao_controller_geracao_divisao_e_juncao() -> None:
    _, _, ctrl = _criar_modelo_croqui()
    p0 = (-200800000, -443200000)
    p1 = (-200805000, -443205000)
    p2 = (-200810000, -443210000)

    ctrl.adicionar_estacionamento(p0, nome="Estacionamento UID")
    ctrl.adicionar_marco(p1, titulo="Marco UID")
    ctrl.adicionar_trecho([p0, p2], nome="Trilha UID")

    mapa = ctrl.obter_mapa_navegacao()
    assert validar_uid(mapa.estacionamentos[0].uid)
    assert validar_uid(mapa.marcos[0].uid)
    uid_original = mapa.trechos[0].uid
    assert validar_uid(uid_original)

    # Dividir preserva o UID original no primeiro trecho e gera um novo distinto no segundo
    ctrl.dividir_trecho(0, 0, p1)
    mapa_dividido = ctrl.obter_mapa_navegacao()
    assert mapa_dividido.trechos[0].uid == uid_original
    uid_segunda_parte = mapa_dividido.trechos[1].uid
    assert validar_uid(uid_segunda_parte)
    assert uid_segunda_parte != uid_original

    # Juntar preserva o UID do primeiro trecho quando válido
    ctrl.juntar_trechos(0, 1)
    assert ctrl.obter_mapa_navegacao().trechos[0].uid == uid_original

    # Quando ambos os trechos adjacentes não têm UID válido, juntar gera novo UID válido
    proposto = croqui_pb2.MapaNavegacao()
    tr_a = proposto.trechos.add(nome="Sem UID A")
    tr_a.pontos.add(latitude=p0[0], longitude=p0[1])
    tr_a.pontos.add(latitude=p1[0], longitude=p1[1])
    tr_b = proposto.trechos.add(nome="Sem UID B")
    tr_b.pontos.add(latitude=p1[0], longitude=p1[1])
    tr_b.pontos.add(latitude=p2[0], longitude=p2[1])
    ctrl.integrar_mapa_proposto(proposto)

    ctrl.juntar_trechos(0, 1)
    assert validar_uid(ctrl.obter_mapa_navegacao().trechos[0].uid)
