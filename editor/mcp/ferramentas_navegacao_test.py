# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais das ferramentas MCP de navegação e omissão de campos INVISIVEL."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

from aresta_api.proto.generated import croqui_pb2
from editor.controllers.croqui_controller import CroquiController
from editor.core.historico import GerenciadorHistorico
from editor.mcp.despachante import DespachanteQt
from editor.mcp.ferramentas_navegacao import registrar_ferramentas_navegacao
from editor.mcp.ferramentas_visao import registrar_ferramentas_visao
from editor.mcp.servidor import ServidorMCP
from editor.models.croqui_model import CroquiModel
from geoespacial.cliente_overpass_fake import ClienteOverpassFake
from geoespacial.cliente_terrarium_fake import ClienteTerrariumFake


def _chamar(servidor: ServidorMCP, nome: str, argumentos: dict[str, Any]) -> dict[str, Any]:
    resp = servidor.processar_mensagem_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": nome, "arguments": argumentos},
        }
    )
    assert resp is not None
    return dict(resp["result"])


def test_fluxo_completo_ferramentas_mcp_navegacao_undo_e_invisibilidade_arvore(
    qapp: Any,
    tmp_path: Path,
) -> None:
    _ = qapp
    croqui = croqui_pb2.Croqui(id="br_mg_mcp_nav", nome="Pedra Grande", uid="croquiMcpNav001")
    croqui.localizacao.latitude = -200800000
    croqui.localizacao.longitude = -443200000
    sg = croqui.setores_ou_grupos.add()
    sg.setor.conteudo.uid = "setorTotemMcp01"
    sg.setor.conteudo.nome = "Setor Totem"

    model = CroquiModel(croqui)
    historico = GerenciadorHistorico()
    _ = CroquiController(model, historico)
    servidor = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)

    overpass_fake = ClienteOverpassFake(
        elementos_padrao=[
            {
                "type": "way",
                "tags": {"highway": "path", "name": "Trilha OSM"},
                "geometry": [
                    {"lat": -20.0800, "lon": -44.3200},
                    {"lat": -20.0815, "lon": -44.3215},
                ],
            }
        ]
    )
    terrarium_fake = ClienteTerrariumFake(
        funcao_elevacao=lambda lat, _lon: 1150.0 + (-20.0800 - lat) * 5000.0
    )

    from editor.core.flags_experimentais import FlagsExperimentais

    registrar_ferramentas_visao(
        servidor, model, flags_experimentais=FlagsExperimentais(navegacao=True)
    )
    registrar_ferramentas_navegacao(
        servidor,
        model,
        historico,
        cliente_overpass=overpass_fake,
        cliente_terrarium=terrarium_fake,
    )

    gpx_1 = (
        b'<?xml version="1.0" encoding="UTF-8"?><gpx version="1.1">'
        b'<wpt lat="-20.0800" lon="-44.3200"><name>Estacionamento</name></wpt>'
        b'<wpt lat="-20.0810" lon="-44.3210"><name>Bifurcacao A</name><desc>Esq</desc></wpt>'
        b'<wpt lat="-20.0820" lon="-44.3220"><name>Setor Totem</name></wpt>'
        b"<trk><name>Trilha Principal</name><trkseg>"
        b'<trkpt lat="-20.0800" lon="-44.3200"/>'
        b'<trkpt lat="-20.0810" lon="-44.3210"/>'
        b'<trkpt lat="-20.0820" lon="-44.3220"/>'
        b"</trkseg></trk></gpx>"
    )
    gpx_2_arq = tmp_path / "segundo.gpx"
    gpx_2_arq.write_bytes(
        b'<?xml version="1.0" encoding="UTF-8"?><gpx version="1.1">'
        b'<wpt lat="-20.0810" lon="-44.3210"><name>Bifurcacao B</name><desc>Dir</desc></wpt>'
        b"<trk><name>Trilha Principal</name><trkseg>"
        b'<trkpt lat="-20.0800" lon="-44.3200"/>'
        b'<trkpt lat="-20.0820" lon="-44.3220"/>'
        b"</trkseg></trk></gpx>"
    )

    # 1. Importar GPX (base64 + caminho em disco)
    res_imp = _chamar(
        servidor,
        "aresta_importar_gpx_navegacao",
        {
            "arquivos_gpx": [
                {
                    "nome_arquivo": "primeiro.gpx",
                    "conteudo_base64": base64.b64encode(gpx_1).decode("ascii"),
                },
                {"caminho_disco": str(gpx_2_arq)},
            ],
        },
    )
    assert res_imp.get("isError") is not True
    dados_imp = json.loads(res_imp["content"][0]["text"])
    assert dados_imp["conflitos_abertos"] == 1
    assert "indice_pico" not in dados_imp

    # Validação detecta conflito aberto -> saudavel == False
    res_val_1 = _chamar(servidor, "aresta_validar_navegacao_croqui", {})
    dados_val_1 = json.loads(res_val_1["content"][0]["text"])
    assert dados_val_1["saudavel"] is False
    assert dados_val_1["total_conflitos_abertos"] == 1

    # 2. Resolver conflito de waypoint -> saudavel == True!
    res_conf = _chamar(
        servidor,
        "aresta_resolver_conflito_waypoint",
        {
            "categoria_ponto": "marco",
            "indice_ponto": 0,
            "titulo": "Bifurcação Consolidada",
            "descricao": "Mantenha-se na trilha principal",
        },
    )
    assert res_conf.get("isError") is not True

    res_val_2 = _chamar(servidor, "aresta_validar_navegacao_croqui", {})
    dados_val_2 = json.loads(res_val_2["content"][0]["text"])
    assert dados_val_2["saudavel"] is True
    assert dados_val_2["destinos_conectados_uids"] == ["setorTotemMcp01"]

    # 3. Dividir e juntar trechos via MCP
    res_div = _chamar(
        servidor,
        "aresta_dividir_trecho_navegacao",
        {
            "indice_trecho": 0,
            "indice_segmento": 0,
            "latitude_e7": -200805000,
            "longitude_e7": -443205000,
        },
    )
    assert res_div.get("isError") is not True
    res_jun = _chamar(
        servidor,
        "aresta_juntar_trechos_navegacao",
        {"indice_a": 0, "indice_b": 1},
    )
    assert res_jun.get("isError") is not True

    # 4. Sincronizar base OSM + Terrarium z=14 via MCP
    res_sync = _chamar(
        servidor,
        "aresta_sincronizar_base_navegacao",
        {"margem_metros": 120.0},
    )
    assert res_sync.get("isError") is not True
    dados_sync = json.loads(res_sync["content"][0]["text"])
    assert dados_sync["feicoes_lineares"] == 1
    assert dados_sync["curvas_nivel"] >= 1
    assert "indice_pico" not in dados_sync

    # 5. Renderizar mapa de navegação retorna [JSON, PNG Base64]
    res_rend = _chamar(
        servidor,
        "aresta_renderizar_mapa_navegacao",
        {"largura_px": 500, "altura_px": 400},
    )
    assert res_rend.get("isError") is not True
    assert [c["type"] for c in res_rend["content"]] == ["text", "image"]

    # 6. aresta_obter_arvore omite campos INVISIVEL (base_vetorial e precomputados)
    res_arv = _chamar(
        servidor,
        "aresta_obter_arvore",
        {"alvo": "mapa_navegacao.conteudo"},
    )
    arvore_json = json.loads(res_arv["content"][0]["text"])
    dados_mapa = arvore_json["dados"]
    assert "trechos" in dados_mapa
    assert "base_vetorial" not in dados_mapa
    assert "precomputados" not in dados_mapa["trechos"][0]

    # 7. Entradas inválidas falham explicitamente (Fail-Fast)
    res_err_vazio = _chamar(
        servidor,
        "aresta_importar_gpx_navegacao",
        {"arquivos_gpx": []},
    )
    assert res_err_vazio["isError"] is True
    res_err_item = _chamar(
        servidor,
        "aresta_importar_gpx_navegacao",
        {"arquivos_gpx": [{"nome_arquivo": "sem_dados.gpx"}]},
    )
    assert res_err_item["isError"] is True

    # Croqui sem pontos falha explicitamente ao sincronizar base
    croqui_vazio = croqui_pb2.Croqui(id="vazio", nome="Croqui Vazio")
    srv_vazio = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path / "vazio")
    registrar_ferramentas_navegacao(
        srv_vazio,
        CroquiModel(croqui_vazio),
        GerenciadorHistorico(),
        cliente_overpass=overpass_fake,
        cliente_terrarium=terrarium_fake,
    )
    res_err_sync = _chamar(
        srv_vazio,
        "aresta_sincronizar_base_navegacao",
        {},
    )
    assert res_err_sync["isError"] is True
