# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para geoespacial/validador_navegacao.py."""

from __future__ import annotations

from aresta_api.proto.generated import croqui_pb2
from geoespacial.validador_navegacao import validar_mapa_navegacao_pico


def test_validador_conectividade_direcional_rapel_conflitos_e_pontas_proximas() -> None:
    """
    Valida:
    1. Setor conectado por trilha bidirecional consta como conectado.
    2. Setor acessível apenas tentando "subir" um trecho RAPEL (unidirecional contra o fluxo) consta como ilhado!
    3. Conflitos de waypoints abertos e entidades do pico sem PontoDestinoEscalada são reportados.
    4. Pontas desconectadas por poucos metros (0 < d <= 8m) são sinalizadas como quase conectadas.
    """
    mapa = croqui_pb2.MapaNavegacaoPico()
    est = mapa.estacionamentos.add(nome="Estacionamento")
    est.localizacao.latitude = -200680000
    est.localizacao.longitude = -443150000

    # Trecho 1 bidirecional: Estacionamento -> Base Setor Conectado
    t1 = mapa.trechos.add(
        modalidade=croqui_pb2.ModalidadeTrecho.TRILHA_FACIL,
        sentido=croqui_pb2.SentidoTrecho.BIDIRECIONAL,
    )
    t1.pontos.add(latitude=-200680000, longitude=-443150000)
    t1.pontos.add(latitude=-200660000, longitude=-443150000)

    # Trecho 2 de RAPEL unidirecional que DESCE do Cume (-200640000) para a Base (-200660000):
    # Logo NÃO permite subir da Base para o Cume!
    t_rapel = mapa.trechos.add(
        modalidade=croqui_pb2.ModalidadeTrecho.RAPEL,
        sentido=croqui_pb2.SentidoTrecho.APENAS_ORIGEM_DESTINO,
    )
    t_rapel.pontos.add(latitude=-200640000, longitude=-443150000)
    t_rapel.pontos.add(latitude=-200660000, longitude=-443150000)

    # Trecho 3 quase encostando em t1 (~4.4m de gap: 400 unidades E7)
    t_quase = mapa.trechos.add(modalidade=croqui_pb2.ModalidadeTrecho.TRILHA_FACIL)
    t_quase.pontos.add(latitude=-200659960, longitude=-443150000)
    t_quase.pontos.add(latitude=-200650000, longitude=-443140000)

    d_ok = mapa.destinos.add(alvo_uid="uid_setor_base")
    d_ok.localizacao.latitude = -200660000
    d_ok.localizacao.longitude = -443150000

    d_ilhado = mapa.destinos.add(alvo_uid="uid_setor_cume")
    d_ilhado.localizacao.latitude = -200640000
    d_ilhado.localizacao.longitude = -443150000

    m_conflito = mapa.marcos.add(titulo="Bifurcação")
    m_conflito.localizacao.latitude = -200670000
    m_conflito.localizacao.longitude = -443150000
    m_conflito.variantes_conflito.add(arquivo_origem="a.gpx", titulo="V1")
    m_conflito.variantes_conflito.add(arquivo_origem="b.gpx", titulo="V2")

    rel = validar_mapa_navegacao_pico(
        mapa,
        uids_entidades_esperadas=["uid_setor_base", "uid_setor_cume", "uid_setor_sem_ponto"],
    )
    assert rel.saudavel is False
    assert rel.destinos_conectados_uids == ("uid_setor_base",)
    assert rel.destinos_ilhados_uids == ("uid_setor_cume",)
    assert rel.entidades_sem_destino_uids == ("uid_setor_sem_ponto",)
    assert rel.total_conflitos_abertos == 1
    assert len(rel.pontas_quase_conectadas) >= 1

    # Ao adicionar trilha de subida até o Cume, vincular o terceiro setor, conectar a ponta e limpar o conflito -> saudavel!
    t_subida_cume = mapa.trechos.add(modalidade=croqui_pb2.ModalidadeTrecho.TRILHA_INGREME)
    t_subida_cume.pontos.add(latitude=-200660000, longitude=-443150000)
    t_subida_cume.pontos.add(latitude=-200640000, longitude=-443150000)

    t_quase.pontos[0].latitude = -200660000
    d_terceiro = mapa.destinos.add(alvo_uid="uid_setor_sem_ponto")
    d_terceiro.localizacao.latitude = -200650000
    d_terceiro.localizacao.longitude = -443140000
    del m_conflito.variantes_conflito[:]

    rel_ok = validar_mapa_navegacao_pico(
        mapa,
        uids_entidades_esperadas=["uid_setor_base", "uid_setor_cume", "uid_setor_sem_ponto"],
    )
    assert rel_ok.saudavel is True
    assert len(rel_ok.destinos_conectados_uids) == 3
    assert rel_ok.destinos_ilhados_uids == ()
    assert rel_ok.total_conflitos_abertos == 0

    # Estacionamento e destino posicionados no meio de um trecho bidirecional + trecho degenerado ignorado
    mapa_meio = croqui_pb2.MapaNavegacaoPico()
    t_deg = mapa_meio.trechos.add()
    t_deg.pontos.add(latitude=-200680000, longitude=-443150000)

    t_longo = mapa_meio.trechos.add(modalidade=croqui_pb2.ModalidadeTrecho.TRILHA_FACIL)
    t_longo.pontos.add(latitude=-200680000, longitude=-443150000)
    t_longo.pontos.add(latitude=-200640000, longitude=-443150000)

    est_m = mapa_meio.estacionamentos.add(nome="Est Meio")
    est_m.localizacao.latitude = -200670000
    est_m.localizacao.longitude = -443150000

    dest_m = mapa_meio.destinos.add(alvo_uid="uid_meio")
    dest_m.localizacao.latitude = -200650000
    dest_m.localizacao.longitude = -443150000

    rel_meio = validar_mapa_navegacao_pico(mapa_meio, uids_entidades_esperadas=["uid_meio"])
    assert rel_meio.saudavel is True

