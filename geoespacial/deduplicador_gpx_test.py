# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para geoespacial/deduplicador_gpx.py."""

from __future__ import annotations

from aresta_api.proto.generated import croqui_pb2
from geoespacial.deduplicador_gpx import EntradaArquivoGpx, deduplicar_lote_gpx


def _montar_gpx(
    pontos_trk: list[tuple[float, float]],
    waypoints: list[tuple[float, float, str, str]] | None = None,
) -> bytes:
    linhas = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<gpx version="1.1" creator="ArestaTest" xmlns="http://www.topografix.com/GPX/1/1">',
    ]
    for lat, lon, nome, desc in waypoints or []:
        linhas.append(f'  <wpt lat="{lat:.7f}" lon="{lon:.7f}">')
        if nome:
            linhas.append(f"    <name>{nome}</name>")
        if desc:
            linhas.append(f"    <desc>{desc}</desc>")
        linhas.append("  </wpt>")
    if pontos_trk:
        linhas.append("  <trk><name>Trilha</name><trkseg>")
        for lat, lon in pontos_trk:
            linhas.append(f'    <trkpt lat="{lat:.7f}" lon="{lon:.7f}"><ele>0.0</ele></trkpt>')
        linhas.append("  </trkseg></trk>")
    linhas.append("</gpx>")
    return "\n".join(linhas).encode("utf-8")


def test_deduplicacao_bidirecional_auto_retracing_bifurcacao_e_preservacao_de_loop() -> None:
    """
    Valida em um cenário completo:
    1. Descarte de arquivo GPX com SHA-256 duplicado.
    2. Colapso de nuvem de parada (<= 5m).
    3. Absorção de trilha gravada em sentido oposto (180°) no corredor <= 10m.
    4. Eliminação de auto-retracing (ida e volta ao ramal no mesmo GPX) e fatiamento do tronco na bifurcação.
    5. Preservação de circuito fechado (loop) quando o retorno ocorre por encosta separada (> 10m).
    """
    # Tronco principal Norte-Sul: de -20.0680 a -20.0640 (~445m)
    tronco = [(-20.0680 + i * 0.0002, -44.3150) for i in range(21)]
    # Nuvem de parada de 8 pontos num raio < 2m no meio
    parada = [(-20.0660 + (i % 2) * 0.000005, -44.3150 + (i % 3) * 0.000005) for i in range(8)]
    tronco_com_parada = tronco[:10] + parada + tronco[10:]

    gpx_tronco = _montar_gpx(tronco_com_parada)
    gpx_duplicado_exato = bytes(gpx_tronco)

    # Mesmo tronco gravado em sentido inverso (volta) com desvio lateral de ~3m (0.00003 graus)
    tronco_inverso = [(-20.0640 - i * 0.0002, -44.31497) for i in range(21)]
    gpx_inverso = _montar_gpx(tronco_inverso)

    # Gravação estilo "teia": sobe até bifurcação (-20.0660), entra num ramal Leste até -44.3135 (~155m),
    # volta pelo mesmo ramal (auto-retracing 180°) até o tronco e segue pelo tronco até o fim!
    ida_ramal = [(-20.0660, -44.3150 + i * 0.00015) for i in range(11)]
    volta_ramal = list(reversed(ida_ramal))
    gpx_exploracao = _montar_gpx(tronco[:11] + ida_ramal[1:] + volta_ramal[1:] + tronco[11:])

    # Segunda rota formando LOOP real pelo Oeste (afastada ~80m do tronco -> fora do corredor de 10m)
    arco_oeste = (
        [(-20.0680, -44.3150)]
        + [(-20.0680 + i * 0.0004, -44.3158) for i in range(1, 10)]
        + [(-20.0640, -44.3150)]
    )
    gpx_loop = _montar_gpx(arco_oeste)

    proposta = deduplicar_lote_gpx(
        [
            EntradaArquivoGpx("01_tronco.gpx", gpx_tronco),
            EntradaArquivoGpx("02_copia.gpx", gpx_duplicado_exato),
            EntradaArquivoGpx("03_volta.gpx", gpx_inverso),
            EntradaArquivoGpx("04_teia_ramal.gpx", gpx_exploracao),
            EntradaArquivoGpx("05_loop_oeste.gpx", gpx_loop),
        ]
    )

    assert proposta.arquivos_duplicados_ignorados == ("02_copia.gpx",)
    # Esperamos: tronco fatiado na bifurcação (2 trechos) + 1 ramal único (sem duplicar volta) + 1 arco oeste = 4 trechos!
    assert len(proposta.mapa_proposto.trechos) == 4

    # Verifica que na bifurcação (-20.0660, -44.3150) há pelo menos 3 extremidades conectadas na MESMA coordenada E7!
    contagem_grau: dict[tuple[int, int], int] = {}
    for t in proposta.mapa_proposto.trechos:
        p_ini = (t.pontos[0].latitude, t.pontos[0].longitude)
        p_fim = (t.pontos[-1].latitude, t.pontos[-1].longitude)
        contagem_grau[p_ini] = contagem_grau.get(p_ini, 0) + 1
        contagem_grau[p_fim] = contagem_grau.get(p_fim, 0) + 1

    assert max(contagem_grau.values()) >= 3


def test_waypoints_contra_malha_unificada_descarte_distante_conflito_e_alvo_uid() -> None:
    """
    Valida:
    1. Waypoint em GPX cuja própria trilha está longe (350m), mas colado (2m) à trilha de outro GPX do lote -> PRESERVADO!
    2. Waypoint a > 25m de toda a malha unificada (ex: trevo na BR a 3km) -> DESCARTADO!
    3. Waypoints repetidos <= 12m com mesmo texto -> FUNDIDOS sem conflito.
    4. Waypoints <= 12m com textos diferentes -> 1 ÚNICO ponto com variantes_conflito populado.
    5. Correspondência difusa com Setor do catálogo -> pré-vinculado como PontoDestinoEscalada(alvo_uid).
    """
    trilha_sul = [(-20.0680 + i * 0.0002, -44.3150) for i in range(11)]  # -20.0680 .. -20.0660
    trilha_norte = [(-20.0660 + i * 0.0002, -44.3150) for i in range(11)]  # -20.0660 .. -20.0640

    # Arquivo 1 traz trilha_sul, mas tem um waypoint lá na trilha_norte (-20.0640) + um outlier a 3 km (-20.0950)!
    gpx_1 = _montar_gpx(
        trilha_sul,
        waypoints=[
            (-20.0680, -44.3150, "Estacionamento Principal", "Vagas na estrada"),
            (-20.06401, -44.31501, "Setor Totem", "Base principal do setor"),
            (-20.06601, -44.31501, "Bifurcação", "Pegar trilha da direita"),
            (-20.09500, -44.34000, "Trevo Rodovia", "Fora da serra"),
        ],
    )
    # Arquivo 2 traz trilha_norte, repete Estacionamento idêntico e diverge no texto da Bifurcação!
    gpx_2 = _montar_gpx(
        trilha_norte,
        waypoints=[
            (-20.06801, -44.31500, "Estacionamento Principal", "Vagas na estrada"),
            (-20.06602, -44.31499, "Bifurcação das Águas", "Seguir reto pela pedra"),
            (-20.06500, -44.31500, " Água Nascente ", "Bica sazonal"),
        ],
    )

    catalogo = [("uid_setor_totem", "Totem"), ("uid_outro", "Igarameca")]
    proposta = deduplicar_lote_gpx(
        [
            EntradaArquivoGpx("sul.gpx", gpx_1),
            EntradaArquivoGpx("norte.gpx", gpx_2),
        ],
        entidades_catalogo=catalogo,
    )

    assert proposta.waypoints_descartados_desconectados == 1
    assert len(proposta.mapa_proposto.estacionamentos) == 1
    assert len(proposta.mapa_proposto.destinos) == 1
    assert proposta.mapa_proposto.destinos[0].alvo_uid == "uid_setor_totem"

    # Marcos: 1 bifurcação (com 2 variantes em conflito!) + 1 ponto de água (sem conflito)
    assert len(proposta.mapa_proposto.marcos) == 2
    marcos_conflito = [m for m in proposta.mapa_proposto.marcos if len(m.variantes_conflito) > 0]
    assert len(marcos_conflito) == 1
    assert len(marcos_conflito[0].variantes_conflito) == 2

    marco_agua = next(m for m in proposta.mapa_proposto.marcos if len(m.variantes_conflito) == 0)
    assert marco_agua.tipo == croqui_pb2.TipoMarco.AGUA

    # Integração incremental sobre um MapaNavegacao pré-existente preserva trechos e base_vetorial
    proposta.mapa_proposto.base_vetorial.caminho = "base_navegacao.yaml"
    proposta_inc = deduplicar_lote_gpx(
        [
            EntradaArquivoGpx(
                "ramal_novo.gpx",
                _montar_gpx([(-20.0650, -44.3150 + i * 0.0002) for i in range(6)]),
            )
        ],
        mapa_existente=proposta.mapa_proposto,
        entidades_catalogo=catalogo,
    )
    assert len(proposta_inc.mapa_proposto.trechos) >= len(proposta.mapa_proposto.trechos) + 1
    assert proposta_inc.mapa_proposto.base_vetorial.caminho == "base_navegacao.yaml"


def test_casos_borda_rte_marcos_semanticos_conflito_em_destino_e_lote_vazio() -> None:
    """
    Valida elementos <rte>, todos os tipos de MarcoNavegacao, conflito textual sobre
    um PontoDestinoEscalada, GPX apenas com waypoints e lote vazio.
    """
    vazio_previo = croqui_pb2.MapaNavegacao()
    res_vazio = deduplicar_lote_gpx([], mapa_existente=vazio_previo)
    assert res_vazio.total_pontos_brutos == 0

    # GPX apenas com waypoints sem trilhas
    gpx_so_wpt = _montar_gpx(
        [],
        waypoints=[
            (-20.0680, -44.3150, "", ""),
            (-20.0670, -44.3150, "A1", "curto"),
        ],
    )
    res_so_wpt = deduplicar_lote_gpx(
        [EntradaArquivoGpx("so_wpt.gpx", gpx_so_wpt)],
        entidades_catalogo=[("u_vazio", "   "), ("u_igarameca", "Setor Igarameca")],
    )
    assert len(res_so_wpt.mapa_proposto.marcos) == 2

    # Ramal cuja ponta fica entre 8m e 12m além da extremidade do tronco projeta na extremidade sem fatiar
    gpx_ext = _montar_gpx([(-20.06809, -44.3150), (-20.07000, -44.3150)])
    base_tronco = croqui_pb2.MapaNavegacao()
    t_b = base_tronco.trechos.add()
    t_b.pontos.add(latitude=-200680000, longitude=-443150000)
    t_b.pontos.add(latitude=-200650000, longitude=-443150000)
    res_ext = deduplicar_lote_gpx(
        [EntradaArquivoGpx("ext.gpx", gpx_ext)], mapa_existente=base_tronco
    )
    assert len(res_ext.mapa_proposto.trechos) == 2

    # GPX com <rte> + todos os tipos semânticos de marco + conflito em destino difuso
    xml_rte = (
        b'<?xml version="1.0" encoding="UTF-8"?>\n'
        b'<gpx version="1.1">\n'
        b'  <wpt lat="-20.0680000" lon="-44.3150000"><name>Ancoragem Rapel</name></wpt>\n'
        b'  <wpt lat="-20.0675000" lon="-44.3150000"><name>Porteira Azul</name></wpt>\n'
        b'  <wpt lat="-20.0670000" lon="-44.3150000"><name>Perigo Abelha</name></wpt>\n'
        b'  <wpt lat="-20.0665000" lon="-44.3150000"><name>Sinal Celular 4G</name></wpt>\n'
        b'  <wpt lat="-20.0660000" lon="-44.3150000"><name>Cabo Fixo Trepa</name></wpt>\n'
        b'  <wpt lat="-20.0655000" lon="-44.3150000"><name>Bloco Igarameca Norte</name><desc>Desc 1</desc></wpt>\n'
        b'  <wpt lat="-20.0655010" lon="-44.3150010"><name>Igarameca Norte</name><desc>Desc 2</desc></wpt>\n'
        b"  <rte>\n"
        b'    <rtept lat="-20.0680000" lon="-44.3150000" />\n'
        b'    <rtept lat="-20.0650000" lon="-44.3150000" />\n'
        b"  </rte>\n"
        b"</gpx>"
    )

    res_rte = deduplicar_lote_gpx(
        [EntradaArquivoGpx("rota.gpx", xml_rte)],
        entidades_catalogo=[("u_vazio", "   "), ("u_igarameca", "Setor Igarameca")],
    )
    assert len(res_rte.mapa_proposto.trechos) == 1
    assert len(res_rte.mapa_proposto.destinos) == 1
    assert res_rte.mapa_proposto.destinos[0].alvo_uid == "u_igarameca"
    assert len(res_rte.mapa_proposto.destinos[0].variantes_conflito) == 2
    tipos_marcos = {m.tipo for m in res_rte.mapa_proposto.marcos}
    assert tipos_marcos == {
        croqui_pb2.TipoMarco.ANCORAGEM_RAPEL,
        croqui_pb2.TipoMarco.PORTEIRA,
        croqui_pb2.TipoMarco.PERIGO,
        croqui_pb2.TipoMarco.SINAL_CELULAR,
        croqui_pb2.TipoMarco.TRECHO_TECNICO,
    }


def test_deduplicar_lote_gpx_gera_e_preserva_uids_unicos_14c() -> None:
    """Valida que deduplicar_lote_gpx preserva UIDs existentes válidos e gera UIDs 14c sem colisão para novos itens."""
    from scripts.gerenciar_uids_lib import validar_uid

    base = croqui_pb2.MapaNavegacao()
    t_exist = base.trechos.add(uid="TrcExist000001", nome="Tronco Existente")
    t_exist.pontos.add(latitude=-200680000, longitude=-443150000)
    t_exist.pontos.add(latitude=-200650000, longitude=-443150000)
    e_exist = base.estacionamentos.add(uid="EstExist000001", nome="Est Existente")
    e_exist.localizacao.latitude = -200680000
    e_exist.localizacao.longitude = -443150000
    m_exist = base.marcos.add(uid="MrcExist000001", titulo="Marco Existente")
    m_exist.localizacao.latitude = -200670000
    m_exist.localizacao.longitude = -443150000

    gpx_novo = _montar_gpx(
        [(-20.0680, -44.3150), (-20.0665, -44.3150), (-20.0665, -44.3120)],
        waypoints=[
            (-20.0695, -44.3160, "Estacionamento Novo", "Vagas extras"),
            (-20.0665, -44.3130, "Bifurcação Nova", "Pegar direita"),
        ],
    )
    res = deduplicar_lote_gpx(
        [EntradaArquivoGpx("novo.gpx", gpx_novo)],
        mapa_existente=base,
    )
    mapa = res.mapa_proposto
    uids_trechos = [t.uid for t in mapa.trechos]
    uids_ests = [e.uid for e in mapa.estacionamentos]
    uids_marcos = [m.uid for m in mapa.marcos]
    todos = uids_trechos + uids_ests + uids_marcos

    assert "TrcExist000001" in uids_trechos
    assert "EstExist000001" in uids_ests
    assert "MrcExist000001" in uids_marcos
    assert all(validar_uid(u) for u in todos)
    assert len(todos) == len(set(todos))
