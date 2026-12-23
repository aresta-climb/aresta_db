# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import base64
from pathlib import Path

import pytest
from PySide6.QtGui import QUndoStack

from aresta_api.proto.generated import croqui_pb2
from editor.controllers.croqui_controller import CroquiController
from editor.controllers.mapas_controller import MapasController
from editor.mcp.despachante import DespachanteQt
from editor.mcp.ferramentas_comandos import registrar_ferramentas_comandos
from editor.mcp.servidor import ServidorMCP
from editor.models.croqui_model import CroquiModel


def _montar_ambiente_comandos(
    tmp_path: Path,
) -> tuple[CroquiModel, QUndoStack, CroquiController, MapasController, ServidorMCP]:
    croqui = croqui_pb2.Croqui(uid="uid_croqui_raiz", nome="Croqui Inicial")

    sg_setor = croqui.setores_ou_grupos.add()
    setor = sg_setor.setor.conteudo
    setor.uid = "uid_setor_base"
    setor.nome = "Setor Base"

    sg_grupo = croqui.setores_ou_grupos.add()
    grupo = sg_grupo.grupo.conteudo
    grupo.uid = "uid_grupo_base"
    grupo.nome = "Grupo Base"

    esc = setor.escaladas.add(uid="uid_via_base01")
    esc.via_esportiva.nome = "Via Antiga"
    esc.via_esportiva.extensao = 15

    mapa = setor.mapas.add(caminho_imagem_mapa="imagens/mapa_base.webp")
    mapa.pontos_de_interesse.add(uid="uid_poi_base01", rotulo="1")

    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    croqui_ctrl = CroquiController(model, undo_stack)
    mapas_ctrl = MapasController(model, undo_stack)
    servidor = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)
    registrar_ferramentas_comandos(servidor, croqui_ctrl, mapas_ctrl)
    return model, undo_stack, croqui_ctrl, mapas_ctrl, servidor


def _chamar(servidor: ServidorMCP, nome: str, argumentos: dict) -> dict:
    resp = servidor.processar_mensagem_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": nome, "arguments": argumentos},
        }
    )
    assert resp is not None
    res = resp["result"]
    if res.get("isError"):
        raise RuntimeError(res["content"][0]["text"])
    return res["structuredContent"]


def test_aresta_alterar_campo_primitivo_enum_submensagem_oneof_e_lote(qapp, tmp_path: Path):
    """
    Testa aresta_alterar_campo unificado para primitivos, enums por nome, submensagens via dict,
    oneofs (por variante direta e pelo nome do oneof), itens indexados repeated e lote de campos.
    """
    model, undo_stack, _, _, servidor = _montar_ambiente_comandos(tmp_path)
    raiz = model.obter_croqui_readonly()

    # 1. Alterar primitivo na raiz e em uma escalada por UID (incluindo renomeação sincronizada)
    res_raiz = _chamar(
        servidor,
        "aresta_alterar_campo",
        {"alvo": "uid_croqui_raiz", "campo": "nome", "valor": "Croqui Novo"},
    )
    assert res_raiz["campos_alterados"] == ["nome"]
    assert raiz.nome == "Croqui Novo"

    # 2. Alterar múltiplos campos em lote (primitivo + enum por string + renomeação) em 1 CmdMacro
    res_lote = _chamar(
        servidor,
        "aresta_alterar_campo",
        {
            "alvo": "uid_via_base01",
            "campos": {
                "nome": "Via Atualizada Lote",
                "extensao": 35,
                "dificuldade": "BR_7a",
            },
        },
    )
    assert set(res_lote["campos_alterados"]) == {"nome", "extensao", "dificuldade"}
    esc_proxy = raiz.setores_ou_grupos[0].setor.conteudo.escaladas[0]
    assert esc_proxy.via_esportiva.nome == "Via Atualizada Lote"
    assert esc_proxy.via_esportiva.extensao == 35
    assert esc_proxy.via_esportiva.dificuldade == croqui_pb2.GrauVia.BR_7A
    assert model.indice_uids.obter("uid_via_base01").nome_escalada == "Via Atualizada Lote"

    # Um único undo desfaz o lote inteiro
    undo_stack.undo()
    assert esc_proxy.via_esportiva.nome == "Via Antiga"
    assert esc_proxy.via_esportiva.extensao == 15

    # 3. Alterar submensagem singular (localizacao em Croqui) passando dict JSON
    _chamar(
        servidor,
        "aresta_alterar_campo",
        {
            "alvo": "uid_croqui_raiz",
            "campo": "localizacao",
            "valor": {"latitude": -195000000, "longitude": -439000000},
        },
    )
    assert raiz.localizacao.latitude == -195000000
    assert raiz.localizacao.longitude == -439000000

    # 4. Alterar oneof passando diretamente o nome da variante (boulder) com dict
    _chamar(
        servidor,
        "aresta_alterar_campo",
        {
            "alvo": "uid_via_base01",
            "campo": "boulder",
            "valor": {"nome": "Boulder Convertido", "dificuldade": "V5"},
        },
    )
    assert esc_proxy.WhichOneof("tipo") == "boulder"
    assert esc_proxy.boulder.nome == "Boulder Convertido"
    assert esc_proxy.boulder.dificuldade == croqui_pb2.GrauBoulder.V5

    undo_stack.undo()
    assert esc_proxy.WhichOneof("tipo") == "via_esportiva"

    # Alterar oneof pelo nome do grupo oneof ("tipo") passando dict {variante: dados} e depois None
    _chamar(
        servidor,
        "aresta_alterar_campo",
        {
            "alvo": "uid_via_base01",
            "campo": "tipo",
            "valor": {"boulder": {"nome": "Boulder Via Tipo"}},
        },
    )
    assert esc_proxy.WhichOneof("tipo") == "boulder"
    assert esc_proxy.boulder.nome == "Boulder Via Tipo"

    _chamar(
        servidor,
        "aresta_alterar_campo",
        {"alvo": "uid_via_base01", "campo": "tipo", "valor": None},
    )
    assert esc_proxy.WhichOneof("tipo") is None
    undo_stack.undo()
    undo_stack.undo()

    # 4b. Troca de variante oneof com preservar_campos_compativeis=True preserva nome e extensao da Via Antiga
    _chamar(
        servidor,
        "aresta_alterar_campo",
        {
            "alvo": "uid_via_base01",
            "campo": "via_movel",
            "valor": {"descricao": "Convertida preservando campos"},
            "preservar_campos_compativeis": True,
        },
    )
    assert esc_proxy.WhichOneof("tipo") == "via_movel"
    assert esc_proxy.via_movel.nome == "Via Antiga"
    assert esc_proxy.via_movel.extensao == 15
    assert esc_proxy.via_movel.descricao == "Convertida preservando campos"
    undo_stack.undo()
    assert esc_proxy.WhichOneof("tipo") == "via_esportiva"

    # Alterar SetorOuGrupo trocando variante para grupo com atalho de dict sem chave 'conteudo'
    _chamar(
        servidor,
        "aresta_alterar_campo",
        {
            "alvo": "setores_ou_grupos.0",
            "campo": "grupo",
            "valor": {"nome": "Convertido em Grupo"},
        },
    )
    assert raiz.setores_ou_grupos[0].WhichOneof("tipo") == "grupo"
    assert raiz.setores_ou_grupos[0].grupo.conteudo.nome == "Convertido em Grupo"
    undo_stack.undo()

    # 5. Erros de validação defensiva (sem campo, enum inválido, campo inexistente, repeated sem índice)
    with pytest.raises(RuntimeError, match="Informe 'campo'"):
        _chamar(servidor, "aresta_alterar_campo", {"alvo": "uid_croqui_raiz"})

    with pytest.raises(RuntimeError, match="Opções válidas"):
        _chamar(
            servidor,
            "aresta_alterar_campo",
            {"alvo": "uid_via_base01", "campo": "dificuldade", "valor": "GRAU_INEXISTENTE"},
        )

    with pytest.raises(RuntimeError, match=r"Campo 'inexistente'.*Campos válidos:"):
        _chamar(
            servidor,
            "aresta_alterar_campo",
            {"alvo": "uid_croqui_raiz", "campo": "inexistente", "valor": "x"},
        )

    with pytest.raises(RuntimeError, match="repeated"):
        _chamar(
            servidor,
            "aresta_alterar_campo",
            {"alvo": "uid_croqui_raiz", "campo": "creditos", "valor": "nao_eh_lista"},
        )

    # 6. Substituição declarativa de listas repeated (primitivas e subárvores aninhadas) em chamada atômica
    _chamar(
        servidor,
        "aresta_alterar_campo",
        {"alvo": "uid_croqui_raiz", "campo": "creditos", "valor": ["Autor A", "Autor B"]},
    )
    assert list(raiz.creditos) == ["Autor A", "Autor B"]
    undo_stack.undo()
    assert list(raiz.creditos) == []

    _chamar(
        servidor,
        "aresta_alterar_campo",
        {
            "alvo": "uid_setor_base",
            "campos": {
                "nome": "Setor Substituido Atomico",
                "escaladas": [
                    {
                        "uid": "uid_via_base01",
                        "tipo": "via_esportiva",
                        "nome": "Via 1 Preservada",
                        "dificuldade": "BR_7a",
                    },
                    {
                        "boulder": {
                            "nome": "Boulder 2 Novo",
                            "dificuldade": "v4",
                        }
                    },
                ],
                "mapas": [
                    {
                        "caminho_imagem_mapa": "imagens/mapa_base.webp",
                        "pontos_de_interesse": [
                            {
                                "uid": "uid_poi_base01",
                                "rotulo": "1",
                                "circulo": {"x": 150, "y": 250, "raio": 18},
                            },
                            {
                                "rotulo": "2",
                                "circulo": {"x": 300, "y": 400, "raio": 18},
                            },
                        ],
                        "referencias": [
                            {
                                "alvo_uid": "uid_via_base01",
                                "pontos_uids": ["uid_poi_base01"],
                            }
                        ],
                    }
                ],
            },
        },
    )
    setor_atual = raiz.setores_ou_grupos[0].setor.conteudo
    assert setor_atual.nome == "Setor Substituido Atomico"
    assert len(setor_atual.escaladas) == 2
    assert setor_atual.escaladas[0].uid == "uid_via_base01"
    assert setor_atual.escaladas[0].via_esportiva.nome == "Via 1 Preservada"
    assert setor_atual.escaladas[0].via_esportiva.dificuldade == croqui_pb2.GrauVia.BR_7A
    assert len(setor_atual.escaladas[1].uid) == 14
    assert setor_atual.escaladas[1].boulder.nome == "Boulder 2 Novo"
    assert setor_atual.escaladas[1].boulder.dificuldade == croqui_pb2.GrauBoulder.V4
    assert len(setor_atual.mapas) == 1
    assert setor_atual.mapas[0].pontos_de_interesse[0].uid == "uid_poi_base01"
    assert setor_atual.mapas[0].pontos_de_interesse[0].circulo.x == 150
    assert len(setor_atual.mapas[0].pontos_de_interesse[1].uid) == 14
    assert setor_atual.mapas[0].referencias[0].alvo_uid == "uid_via_base01"

    # Um único undo reverte toda a substituição do setor
    undo_stack.undo()
    assert setor_atual.nome == "Setor Base"
    assert len(setor_atual.escaladas) == 1
    assert setor_atual.escaladas[0].via_esportiva.nome == "Via Antiga"

    with pytest.raises(RuntimeError, match="oneof 'tipo'"):
        _chamar(
            servidor,
            "aresta_alterar_campo",
            {"alvo": "uid_via_base01", "campo": "tipo", "valor": {"a": 1, "b": 2}},
        )


def test_operacoes_repeated_e_alterar_campo_indexado(qapp, tmp_path: Path):
    """Testa adicionar, remover, mover e alterar itens indexados via aresta_alterar_campo."""
    model, undo_stack, _, _, servidor = _montar_ambiente_comandos(tmp_path)
    raiz = model.obter_croqui_readonly()

    # 1. Adicionar escalada por UID do setor (atalho ergonômico com campos da variante e geração de UID)
    res_esc = _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {
            "alvo": "uid_setor_base",
            "campo": "escaladas",
            "valor": {"nome": "Nova Via MCP", "extensao": 22},
        },
    )
    novo_uid_esc = res_esc["uid"]
    assert len(novo_uid_esc) == 14
    assert res_esc["uid_gerado"] == novo_uid_esc
    assert res_esc["uids_gerados"] == [novo_uid_esc]
    assert res_esc["indice_inicial_inserido"] == 1
    assert res_esc["tamanho"] == 2
    assert model.indice_uids.existe(novo_uid_esc)
    setor_proxy = raiz.setores_ou_grupos[0].setor.conteudo
    assert setor_proxy.escaladas[1].via_esportiva.nome == "Nova Via MCP"
    assert setor_proxy.escaladas[1].via_esportiva.extensao == 22

    # 1b. Adicionar múltiplas escaladas em lote via 'valores' em um único CmdMacro
    res_lote_esc = _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {
            "alvo": "uid_setor_base",
            "campo": "escaladas",
            "valores": [
                {"nome": "Via Lote 1", "dificuldade": "BR_7A"},
                {"tipo": "boulder", "nome": "Boulder Lote 2", "dificuldade": "V3"},
            ],
        },
    )
    assert res_lote_esc["uid"] == ""
    assert "uid_gerado" not in res_lote_esc
    assert len(res_lote_esc["uids_gerados"]) == 2
    assert all(len(u) == 14 for u in res_lote_esc["uids_gerados"])
    assert res_lote_esc["indice_inicial_inserido"] == 2
    assert res_lote_esc["tamanho"] == 4
    assert setor_proxy.escaladas[2].via_esportiva.nome == "Via Lote 1"
    assert setor_proxy.escaladas[3].boulder.nome == "Boulder Lote 2"

    # Um único undo reverte ambas as escaladas inseridas em lote
    undo_stack.undo()
    model.indice_uids.carregar_do_croqui(model.obter_croqui_readonly())
    assert len(setor_proxy.escaladas) == 2

    # Chamada sem 'valor' nem 'valores' deve falhar com ValueError claro
    with pytest.raises(RuntimeError, match="Informe 'valor'"):
        _chamar(
            servidor,
            "aresta_adicionar_repeated",
            {"alvo": "uid_setor_base", "campo": "escaladas"},
        )

    # Adicionar escalada com variante explícita inválida deve falhar
    with pytest.raises(RuntimeError, match="Variante de escalada"):
        _chamar(
            servidor,
            "aresta_adicionar_repeated",
            {
                "alvo": "uid_setor_base",
                "campo": "escaladas",
                "valor": {"tipo": "variante_invalida", "nome": "Via Erro"},
            },
        )

    # Adicionar escalada passando o envelope explícito {"boulder": {"nome": "..."}}
    res_boulder = _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {
            "alvo": "uid_setor_base",
            "campo": "escaladas",
            "valor": {"boulder": {"nome": "Bloco Explicito"}},
        },
    )
    assert len(res_boulder["uid"]) == 14
    assert res_boulder["tamanho"] == 3

    # Adicionar setor em grupo (incluindo atalhos com 'setor', 'caminho' misto e fail-fast para não-dict)
    res_setor_grupo = _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {
            "alvo": "uid_grupo_base",
            "campo": "setores",
            "valor": {"nome": "Setor Dentro do Grupo"},
        },
    )
    assert len(res_setor_grupo["uid"]) == 14

    res_setor_env = _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {
            "alvo": "uid_grupo_base",
            "campo": "setores",
            "valor": {"caminho": "setor_palanque.md", "setor": {"nome": "Setor do Palanque"}},
        },
    )
    assert len(res_setor_env["uid"]) == 14
    grupo_proxy = raiz.setores_ou_grupos[1].grupo.conteudo
    assert grupo_proxy.setores[1].conteudo.nome == "Setor do Palanque"

    res_setor_cam_puro = _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {
            "alvo": "uid_grupo_base",
            "campo": "setores",
            "valor": {"caminho": "setor_referencia.md"},
        },
    )
    assert res_setor_cam_puro["uid"] == ""
    assert grupo_proxy.setores[2].caminho == "setor_referencia.md"

    res_setor_json_str = _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {
            "alvo": "uid_grupo_base",
            "campo": "setores",
            "valor": '{"nome": "Setor Stringificado Gemini"}',
        },
    )
    assert len(res_setor_json_str["uid"]) == 14
    assert grupo_proxy.setores[3].conteudo.nome == "Setor Stringificado Gemini"

    # Suporta subcaminho pontilhado em 'campo' e coerção de JSON stringificado para listas e inteiros
    _chamar(
        servidor,
        "aresta_alterar_campo",
        {
            "alvo": "uid_via_base01",
            "campo": "via_esportiva.conquistadores",
            "valor": '["Macena", "Samuel"]',
        },
    )
    esc_base_proxy = raiz.setores_ou_grupos[0].setor.conteudo.escaladas[0]
    assert list(esc_base_proxy.via_esportiva.conquistadores) == ["Macena", "Samuel"]

    _chamar(
        servidor,
        "aresta_alterar_campo",
        {
            "alvo": "uid_via_base01",
            "campos": {
                "via_esportiva.extensao": "28",
                "nome": "1984",
            },
        },
    )
    assert esc_base_proxy.via_esportiva.extensao == 28
    assert esc_base_proxy.via_esportiva.nome == "1984"

    _chamar(
        servidor,
        "aresta_alterar_campo",
        {
            "alvo": "uid_poi_base01",
            "campos": {
                "poligono": '{"coordenadas": [10, 20, 30, 40, 50, 60]}',
            },
        },
    )
    _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {
            "alvo": "uid_poi_base01.poligono",
            "campo": "coordenadas",
            "valores": ["70", "80"],
        },
    )
    poi_proxy = raiz.setores_ou_grupos[0].setor.conteudo.mapas[0].pontos_de_interesse[0]
    assert list(poi_proxy.poligono.coordenadas) == [10, 20, 30, 40, 50, 60, 70, 80]

    with pytest.raises(RuntimeError, match="Esperado um objeto JSON"):
        _chamar(
            servidor,
            "aresta_adicionar_repeated",
            {
                "alvo": "uid_grupo_base",
                "campo": "setores",
                "valor": "texto_simples_invalido",
            },
        )

    # Verifica que os parâmetros de aresta_adicionar_repeated possuem descrições no schema MCP
    ferramentas_lista = servidor.processar_mensagem_jsonrpc(
        {"jsonrpc": "2.0", "id": 77, "method": "tools/list", "params": {}}
    )["result"]["tools"]
    schema_add = next(
        t["inputSchema"] for t in ferramentas_lista if t["name"] == "aresta_adicionar_repeated"
    )
    assert "description" in schema_add["properties"]["valor"]
    assert "description" in schema_add["properties"]["alvo"]

    res_sg_croqui = _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {
            "alvo": "uid_croqui_raiz",
            "campo": "setores_ou_grupos",
            "valor": {"tipo": "grupo", "nome": "Segundo Grupo"},
        },
    )
    assert len(res_sg_croqui["uid"]) == 14

    res_sg_setor_croqui = _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {
            "alvo": "uid_croqui_raiz",
            "campo": "setores_ou_grupos",
            "valor": {"nome": "Setor Direto no Croqui"},
        },
    )
    assert len(res_sg_setor_croqui["uid"]) == 14

    # 2. Adicionar primitivos em repeated (creditos)
    res_c1 = _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {"alvo": "uid_croqui_raiz", "campo": "creditos", "valor": "Autor 1"},
    )
    assert res_c1["tamanho"] == 1
    res_c2 = _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {"alvo": "uid_croqui_raiz", "campo": "creditos", "valor": "Autor 2"},
    )
    assert res_c2["tamanho"] == 2
    assert list(raiz.creditos) == ["Autor 1", "Autor 2"]

    # 3. Mover repeated
    _chamar(
        servidor,
        "aresta_mover_repeated",
        {
            "alvo": "uid_croqui_raiz",
            "campo": "creditos",
            "indice_origem": 0,
            "indice_destino": 1,
        },
    )
    assert list(raiz.creditos) == ["Autor 2", "Autor 1"]

    # 4. Alterar item único e múltiplos itens repeated via aresta_alterar_campo ("creditos.0", "creditos.1")
    _chamar(
        servidor,
        "aresta_alterar_campo",
        {
            "alvo": "uid_croqui_raiz",
            "campo": "creditos.0",
            "valor": "Autor Principal",
        },
    )
    assert list(raiz.creditos) == ["Autor Principal", "Autor 1"]

    _chamar(
        servidor,
        "aresta_alterar_campo",
        {
            "alvo": "uid_croqui_raiz",
            "campos": {
                "creditos.0": "Coautor A",
                "creditos.1": "Coautor B",
            },
        },
    )
    assert list(raiz.creditos) == ["Coautor A", "Coautor B"]

    # Alterar item composto repeated via aresta_alterar_campo ("patrocinadores.0")
    _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {"alvo": "uid_croqui_raiz", "campo": "patrocinadores", "valor": {"nome": "Patro A"}},
    )
    _chamar(
        servidor,
        "aresta_alterar_campo",
        {
            "alvo": "uid_croqui_raiz",
            "campo": "patrocinadores.0",
            "valor": {"nome": "Patro B", "mensagem": "Apoio Local"},
        },
    )
    assert raiz.patrocinadores[0].nome == "Patro B"

    # 5. Remover item repeated e validações de erro
    res_rem = _chamar(
        servidor,
        "aresta_remover_repeated",
        {"alvo": "uid_croqui_raiz", "campo": "creditos", "indice": 1},
    )
    assert res_rem["tamanho"] == 1
    assert list(raiz.creditos) == ["Coautor A"]

    undo_stack.undo()
    assert list(raiz.creditos) == ["Coautor A", "Coautor B"]

    with pytest.raises(RuntimeError, match="Índice fora de alcance"):
        _chamar(
            servidor,
            "aresta_remover_repeated",
            {"alvo": "uid_croqui_raiz", "campo": "creditos", "indice": 99},
        )

    with pytest.raises(RuntimeError, match="não é uma coleção repeated"):
        _chamar(
            servidor,
            "aresta_adicionar_repeated",
            {"alvo": "uid_croqui_raiz", "campo": "nome", "valor": "x"},
        )


def test_migrar_imagens_markdown_e_mapas_sem_expor_macro(qapp, tmp_path: Path):
    """Testa migrar setor, alterar imagens, markdown, mapas e garante que macros manuais não são expostas."""
    model, undo_stack, croqui_ctrl, _, servidor = _montar_ambiente_comandos(tmp_path)
    raiz = model.obter_croqui_readonly()

    # Registrar sem passar mapas_controller explícito também deve instanciar MapasController automaticamente
    servidor_auto = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)
    registrar_ferramentas_comandos(servidor_auto, croqui_ctrl)

    # Garante que aresta_iniciar_macro e aresta_finalizar_macro não existem no catálogo MCP
    resp_list = servidor.processar_mensagem_jsonrpc(
        {"jsonrpc": "2.0", "id": 99, "method": "tools/list", "params": {}}
    )
    nomes_tools = {t["name"] for t in resp_list["result"]["tools"]}
    assert "aresta_iniciar_macro" not in nomes_tools
    assert "aresta_finalizar_macro" not in nomes_tools
    assert "aresta_alterar_primitivo" not in nomes_tools
    assert "aresta_alterar_campo" in nomes_tools

    # 1. Vincular referência no mapa apontando para uid_via_base01
    res_ref = _chamar(
        servidor,
        "aresta_vincular_referencia_mapa",
        {
            "alvo_mapa": "uid_setor_base.mapas.0",
            "alvo_uid": "uid_via_base01",
            "pontos_uids": ["uid_poi_base01", "uid_poi_extra"],
        },
    )
    assert res_ref["alvo_uid"] == "uid_via_base01"
    mapa_proxy = raiz.setores_ou_grupos[0].setor.conteudo.mapas[0]
    assert len(mapa_proxy.referencias) == 1

    # 1b. Remover parcialmente um ponto da referência via aresta_remover_referencia_mapa e depois remover tudo
    res_rem_parcial = _chamar(
        servidor,
        "aresta_remover_referencia_mapa",
        {
            "alvo_mapa": "uid_setor_base.mapas.0",
            "alvo_uid": "uid_via_base01",
            "pontos_uids": ["uid_poi_extra"],
        },
    )
    assert res_rem_parcial["referencias_afetadas"] == 1
    assert list(mapa_proxy.referencias[0].pontos_uids) == ["uid_poi_base01"]

    res_rem_total = _chamar(
        servidor,
        "aresta_remover_referencia_mapa",
        {
            "alvo_mapa": "uid_setor_base.mapas.0",
            "alvo_uid": "uid_via_base01",
        },
    )
    assert res_rem_total["referencias_afetadas"] == 1
    assert len(mapa_proxy.referencias) == 0
    undo_stack.undo()
    assert len(mapa_proxy.referencias) == 1

    # 2. Alterar campo de imagem e substituir imagem em RAM (via base64 e via arquivo em disco)
    bytes_img = b"webp_conteudo_teste"
    b64_img = base64.b64encode(bytes_img).decode("ascii")
    _chamar(
        servidor,
        "aresta_alterar_campo_imagem",
        {
            "alvo": "uid_croqui_raiz",
            "campo": "caminho_thumbnail",
            "caminho_novo": "imagens/thumb.webp",
            "imagem_base64": b64_img,
        },
    )
    assert raiz.caminho_thumbnail == "imagens/thumb.webp"
    assert model.obter_bytes_imagem("imagens/thumb.webp") == bytes_img

    bytes_subst = b"webp_substituido"
    _chamar(
        servidor,
        "aresta_alterar_imagem",
        {
            "caminho_relativo": "imagens/thumb.webp",
            "imagem_base64": base64.b64encode(bytes_subst).decode("ascii"),
        },
    )
    assert model.obter_bytes_imagem("imagens/thumb.webp") == bytes_subst

    with pytest.raises(RuntimeError, match="Informe 'imagem_base64' ou 'caminho_arquivo_disco'"):
        _chamar(
            servidor,
            "aresta_alterar_imagem",
            {"caminho_relativo": "imagens/thumb.webp"},
        )

    arq_disco = tmp_path / "mapa_disco.webp"
    arq_disco.write_bytes(b"bytes_disco")
    _chamar(
        servidor,
        "aresta_adicionar_mapa_arquivo",
        {
            "alvo": "uid_setor_base",
            "caminho_imagem_mapa": "imagens/mapa_disco.webp",
            "caminho_arquivo_disco": str(arq_disco),
            "indice": 1,
        },
    )
    assert len(raiz.setores_ou_grupos[0].setor.conteudo.mapas) == 2

    # 3. Inserir imagem e botão no Markdown (com e sem novos bytes)
    _chamar(
        servidor,
        "aresta_inserir_imagem_markdown",
        {
            "alvo": "uid_setor_base",
            "campo": "descricao",
            "texto_novo": "![Foto](imagens/foto_md.webp)",
            "caminho_imagem": "imagens/foto_md.webp",
            "imagem_base64": b64_img,
        },
    )
    assert raiz.setores_ou_grupos[0].setor.conteudo.descricao == "![Foto](imagens/foto_md.webp)"

    _chamar(
        servidor,
        "aresta_inserir_imagem_markdown",
        {
            "alvo": "uid_setor_base",
            "campo": "descricao",
            "texto_novo": "![Foto existente](imagens/foto_md.webp)",
        },
    )
    assert (
        raiz.setores_ou_grupos[0].setor.conteudo.descricao
        == "![Foto existente](imagens/foto_md.webp)"
    )

    # Adicionar entidade com campo uid recém-promovido (Patrocinador, PEA-0023) gera uid automaticamente
    res_patr = _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {"alvo": "uid_croqui_raiz", "campo": "patrocinadores", "valor": {"nome": "Patrocinador 2"}},
    )
    assert len(res_patr["uid"]) == 14
    assert len(raiz.patrocinadores) == 1

    # Adicionar item sem campo uid (creditos na raiz do croqui) retorna uid vazio
    res_cred = _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {"alvo": "uid_croqui_raiz", "campo": "creditos", "valor": "Colaborador Teste"},
    )
    assert res_cred["uid"] == ""

    _chamar(
        servidor,
        "aresta_inserir_botao_markdown",
        {
            "alvo": "uid_setor_base",
            "campo": "descricao",
            "texto_novo": "[Anexo](anexos/doc.pdf)",
            "caminho_anexo": "anexos/doc.pdf",
            "anexo_base64": b64_img,
        },
    )
    assert raiz.setores_ou_grupos[0].setor.conteudo.descricao == "[Anexo](anexos/doc.pdf)"

    # 4. Migrar setor da raiz do Croqui para dentro do Grupo Base
    _chamar(
        servidor,
        "aresta_migrar_setor",
        {
            "alvo_origem": "uid_croqui_raiz",
            "campo_origem": "setores_ou_grupos",
            "indice_origem": 0,
            "alvo_destino": "uid_grupo_base",
            "campo_destino": "setores",
            "indice_destino": 0,
            "caminho_novo": "grupo_base_setor_base.md",
            "caminho_antigo": "setor_base.md",
        },
    )
    assert len(raiz.setores_ou_grupos) == 1
    assert len(raiz.setores_ou_grupos[0].grupo.conteudo.setores) == 1
    undo_stack.undo()
    assert len(raiz.setores_ou_grupos) == 2


def test_aresta_migrar_escalada_e_alterar_em_lote(qapp, tmp_path: Path):
    """Testa aresta_migrar_escalada entre setores por UID e aresta_alterar_em_lote multi-alvo atômico."""
    model, undo_stack, _, _, servidor = _montar_ambiente_comandos(tmp_path)
    raiz = model.obter_croqui_readonly()

    # Adiciona um segundo setor para testar migração de escalada entre setores
    res_setor2 = _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {
            "alvo": "uid_croqui_raiz",
            "campo": "setores_ou_grupos",
            "valor": {"nome": "Setor Destino"},
        },
    )
    uid_setor_destino = res_setor2["uid"]

    # Adiciona uma segunda escalada no setor base
    res_via2 = _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {
            "alvo": "uid_setor_base",
            "campo": "escaladas",
            "valor": {"tipo": "via_movel", "nome": "Meio Cubanos", "dificuldade": "BR_6SUP"},
        },
    )
    uid_via2 = res_via2["uid"]

    # 1. Migrar uid_via2 do Setor Base para Setor Destino informando apenas UIDs
    res_mig = _chamar(
        servidor,
        "aresta_migrar_escalada",
        {
            "alvo_escalada": uid_via2,
            "alvo_setor_destino": uid_setor_destino,
        },
    )
    assert res_mig["status"] == "ok"
    assert res_mig["uid"] == uid_via2
    assert res_mig["indice_origem"] == 1
    assert res_mig["indice_destino"] == 0

    setor_orig_proxy = raiz.setores_ou_grupos[0].setor.conteudo
    setor_dest_proxy = raiz.setores_ou_grupos[2].setor.conteudo
    assert len(setor_orig_proxy.escaladas) == 1
    assert len(setor_dest_proxy.escaladas) == 1
    assert setor_dest_proxy.escaladas[0].uid == uid_via2
    assert model.indice_uids.obter(uid_via2).nome_setor == "Setor Destino"

    # Um único undo reverte a migração da escalada
    undo_stack.undo()
    model.indice_uids.carregar_do_croqui(model.obter_croqui_readonly())
    assert len(setor_orig_proxy.escaladas) == 2
    assert len(setor_dest_proxy.escaladas) == 0

    # Reaplica a migração
    undo_stack.redo()
    model.indice_uids.carregar_do_croqui(model.obter_croqui_readonly())

    # Tentar migrar um alvo que não é uma Escalada deve falhar com erro claro
    with pytest.raises(RuntimeError, match="não corresponde a uma Escalada"):
        _chamar(
            servidor,
            "aresta_migrar_escalada",
            {
                "alvo_escalada": "uid_setor_base",
                "alvo_setor_destino": uid_setor_destino,
            },
        )

    # 2. Alterar em lote múltiplos UIDs distintos em 1 único CmdMacro
    res_lote = _chamar(
        servidor,
        "aresta_alterar_em_lote",
        {
            "descricao_macro": "Revisão Lapinha Lote",
            "operacoes": [
                {
                    "alvo": "uid_croqui_raiz",
                    "campo": "nome",
                    "valor": "Gruta da Lapinha Revisada",
                },
                {
                    "alvo": "uid_via_base01",
                    "campos": {
                        "nome": "Escalador sem mãe",
                        "dificuldade": "BR_8A",
                        "data_abertura": "2002",
                        "conquistadores": ['Antônio Carlos Magalhães "Toninho"'],
                    },
                },
                {
                    "alvo": uid_via2,
                    "campos": {
                        "data_abertura": "2000",
                        "conquistadores": ["Roberto Lincoln de Freitas"],
                    },
                },
            ],
        },
    )
    assert res_lote["quantidade_operacoes"] == 3
    assert res_lote["total_campos_alterados"] == 7
    assert res_lote["alvos_alterados"] == ["uid_croqui_raiz", "uid_via_base01", uid_via2]
    assert raiz.nome == "Gruta da Lapinha Revisada"
    assert setor_orig_proxy.escaladas[0].via_esportiva.nome == "Escalador sem mãe"
    assert setor_orig_proxy.escaladas[0].via_esportiva.dificuldade == croqui_pb2.GrauVia.BR_8A
    assert list(setor_orig_proxy.escaladas[0].via_esportiva.conquistadores) == [
        'Antônio Carlos Magalhães "Toninho"'
    ]
    assert setor_dest_proxy.escaladas[0].via_movel.data_abertura == "2000"
    assert model.indice_uids.obter("uid_via_base01").nome_escalada == "Escalador sem mãe"

    # Um único undo reverte todas as 3 entidades alteradas no lote
    undo_stack.undo()
    assert raiz.nome == "Croqui Inicial"
    assert setor_orig_proxy.escaladas[0].via_esportiva.nome == "Via Antiga"
    assert setor_dest_proxy.escaladas[0].via_movel.data_abertura == ""

    # 3. Validações fail-fast de aresta_alterar_em_lote
    with pytest.raises(RuntimeError, match="lista não vazia"):
        _chamar(servidor, "aresta_alterar_em_lote", {"operacoes": []})

    with pytest.raises(RuntimeError, match="Opções válidas"):
        _chamar(
            servidor,
            "aresta_alterar_em_lote",
            {
                "operacoes": [
                    {"alvo": "uid_croqui_raiz", "campo": "nome", "valor": "Nao Deve Mudar"},
                    {"alvo": "uid_via_base01", "campo": "dificuldade", "valor": "GRAU_INVALIDO"},
                ]
            },
        )
    assert raiz.nome == "Croqui Inicial"


def test_aresta_gerar_malha_estrada_persiste_com_undo_e_valida_erros(qapp, tmp_path: Path):
    """Testa a ferramenta MCP aresta_gerar_malha_estrada com ClienteOverpassFake e validações."""
    from geoespacial.cliente_overpass_fake import ClienteOverpassFake

    model, undo_stack, croqui_ctrl, mapas_ctrl, _ = _montar_ambiente_comandos(tmp_path)
    fake_overpass = ClienteOverpassFake(
        elementos_padrao=[
            {"type": "node", "id": 101, "lat": -19.5622616, "lon": -43.9595684},
            {"type": "node", "id": 102, "lat": -19.5000000, "lon": -43.9000000},
            {
                "type": "way",
                "id": 900,
                "nodes": [101, 102],
                "tags": {"highway": "primary", "surface": "asphalt"},
            },
        ]
    )
    servidor = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)
    registrar_ferramentas_comandos(
        servidor, croqui_ctrl, mapas_ctrl, cliente_overpass=fake_overpass
    )
    raiz = model.obter_croqui_readonly()

    # 1. Falha se o croqui não tiver coordenadas preenchidas
    with pytest.raises(RuntimeError, match="não possui coordenadas de localização válidas"):
        _chamar(servidor, "aresta_gerar_malha_estrada", {"alvo": ""})

    # 2. Falha se o alvo não for a mensagem Croqui raiz
    with pytest.raises(RuntimeError, match="não corresponde ao Croqui"):
        _chamar(servidor, "aresta_gerar_malha_estrada", {"alvo": "uid_setor_base"})

    # 3. Preenche coordenadas na raiz do croqui e gera a malha omitindo alvo (usa a raiz "" por padrão)
    _chamar(
        servidor,
        "aresta_alterar_campo",
        {
            "alvo": "uid_croqui_raiz",
            "campo": "localizacao",
            "valor": {"latitude": -195622616, "longitude": -439595684},
        },
    )
    res_malha = _chamar(servidor, "aresta_gerar_malha_estrada", {})
    assert res_malha["status"] == "ok"
    assert res_malha["alvo"] == ""
    assert res_malha["latitude_referencia_e7"] == -195622616
    assert res_malha["longitude_referencia_e7"] == -439595684
    assert res_malha["quantidade_nos"] == 2
    assert len(raiz.malha_estrada.conteudo.nos) == 2

    # 4. Suporta Undo/Redo na pilha QUndoStack
    undo_stack.undo()
    assert len(raiz.malha_estrada.conteudo.nos) == 0
    undo_stack.redo()
    assert len(raiz.malha_estrada.conteudo.nos) == 2


def test_ferramentas_comandos_nao_reconstroem_indice_uids_para_campos_sem_uid(qapp, tmp_path: Path):
    """Alterar creditos ou betas via MCP não deve reconstruir IndiceUidsModel; alterar escaladas deve."""
    model, _, _, _, servidor = _montar_ambiente_comandos(tmp_path)
    emissoes: list[bool] = []
    model.indice_uids.indice_alterado.connect(lambda: emissoes.append(True))

    _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {"alvo": "uid_croqui_raiz", "campo": "creditos", "valor": "Autor Sem UID"},
    )
    _chamar(
        servidor,
        "aresta_alterar_campo",
        {"alvo": "uid_croqui_raiz", "campo": "creditos.0", "valor": "Autor Editado"},
    )
    _chamar(
        servidor,
        "aresta_remover_repeated",
        {"alvo": "uid_croqui_raiz", "campo": "creditos", "indice": 0},
    )
    assert len(emissoes) == 0

    res_via = _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {"alvo": "uid_setor_base", "campo": "escaladas", "valor": {"nome": "Via Indexada"}},
    )
    assert len(emissoes) >= 1
    assert model.indice_uids.existe(res_via["uid"]) is True

    _chamar(
        servidor,
        "aresta_remover_repeated",
        {"alvo": "uid_setor_base", "campo": "escaladas", "indice": 1},
    )
    assert model.indice_uids.existe(res_via["uid"]) is False


def test_aresta_criar_pagina_croqui_e_rejeicao_fail_fast_de_uid(qapp, tmp_path: Path):
    """
    Valida aresta_criar_pagina_croqui para seções simétricas regras/explorar/comunidade
    (tanto destino='subpagina' quanto destino='conteudo_base', NanoID CSPRNG, caminho_novo
    sanitizado, QUndoStack, IndiceUidsModel) e rejeição fail-fast de qualquer uid enviado
    pelo agente ou seção/destino inválidos.
    """
    model, undo_stack, _, _, servidor = _montar_ambiente_comandos(tmp_path)
    raiz = model.obter_croqui_readonly()

    # 1. Criar subpágina em 'regras' com nome de arquivo automático a partir do título
    res_regras = _chamar(
        servidor,
        "aresta_criar_pagina_croqui",
        {
            "secao": "regras",
            "titulo": "Código de Conduta",
            "subtitulo": "Boas práticas",
            "conteudo_markdown": "# Conduta\nRespeite o local.",
        },
    )
    assert res_regras["status"] == "ok"
    assert res_regras["secao"] == "regras"
    assert res_regras["destino"] == "subpagina"
    assert len(res_regras["uid"]) == 14
    assert res_regras["caminho"] == "paginas.regras.subpaginas.0"
    assert res_regras["arquivo"] == "codigo_de_conduta.md"
    assert len(raiz.paginas.regras.subpaginas) == 1
    pag_regras = raiz.paginas.regras.subpaginas[0]
    assert pag_regras.uid == res_regras["uid"]
    assert pag_regras.titulo == "Código de Conduta"
    assert pag_regras.subtitulo == "Boas práticas"
    assert pag_regras.conteudo.conteudo == "# Conduta\nRespeite o local."
    assert (
        pag_regras.conteudo.Extensions[
            croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo
        ].caminho_novo
        == "codigo_de_conduta.md"
    )
    assert model.indice_uids.existe(res_regras["uid"]) is True

    # Undo/Redo reverte e reaplica a criação da página
    undo_stack.undo()
    assert len(raiz.paginas.regras.subpaginas) == 0
    assert model.indice_uids.existe(res_regras["uid"]) is False
    undo_stack.redo()
    assert len(raiz.paginas.regras.subpaginas) == 1
    assert model.indice_uids.existe(res_regras["uid"]) is True

    # 2. Definir conteúdo base inline em Explorar com caminho_novo padrão explorar.md
    res_base_exp = _chamar(
        servidor,
        "aresta_criar_pagina_croqui",
        {
            "secao": "explorar",
            "destino": "conteudo_base",
            "conteudo_markdown": "![Capa](imagens/capa.webp)\nBem-vindo!",
        },
    )
    assert res_base_exp == {
        "status": "ok",
        "secao": "explorar",
        "destino": "conteudo_base",
        "uid": "",
        "caminho": "paginas.explorar.conteudo",
        "arquivo": "explorar.md",
    }
    assert raiz.paginas.explorar.conteudo.conteudo == "![Capa](imagens/capa.webp)\nBem-vindo!"
    assert (
        raiz.paginas.explorar.conteudo.Extensions[
            croqui_pb2.ArquivoMarkdown.ext_metadados_arquivo
        ].caminho_novo
        == "explorar.md"
    )

    # 3. Criar subpáginas em 'explorar' e 'comunidade' com nome_arquivo personalizado e sanitizado
    res_exp = _chamar(
        servidor,
        "aresta_criar_pagina_croqui",
        {
            "secao": "explorar",
            "titulo": "Como Chegar",
            "conteudo_markdown": "Pegue a rodovia MG-010.",
            "nome_arquivo": "Acesso Principal",
        },
    )
    assert res_exp["caminho"] == "paginas.explorar.subpaginas.0"
    assert res_exp["arquivo"] == "acesso_principal.md"
    assert len(res_exp["uid"]) == 14

    res_com = _chamar(
        servidor,
        "aresta_criar_pagina_croqui",
        {
            "secao": "comunidade",
            "titulo": "Créditos",
            "conteudo_markdown": "Agradecimentos à comunidade local.",
        },
    )
    assert res_com["caminho"] == "paginas.comunidade.subpaginas.0"
    assert res_com["arquivo"] == "creditos.md"
    assert len(res_com["uid"]) == 14

    # 4. Criação limpa via aresta_adicionar_repeated em SecaoPaginas gera UID e retorna caminho
    res_add_pag = _chamar(
        servidor,
        "aresta_adicionar_repeated",
        {
            "alvo": "paginas.explorar",
            "campo": "subpaginas",
            "valor": {
                "titulo": "História",
                "conteudo": {"conteudo": "Primeiras conquistas nos anos 90."},
            },
        },
    )
    assert len(res_add_pag["uid"]) == 14
    assert res_add_pag["uid_gerado"] == res_add_pag["uid"]
    assert res_add_pag["caminho"] == "paginas.explorar.subpaginas.1"
    assert model.indice_uids.existe(res_add_pag["uid"]) is True

    # 5. Validações fail-fast em aresta_criar_pagina_croqui sem empilhar comandos na QUndoStack
    comandos_antes = undo_stack.count()
    with pytest.raises(RuntimeError, match="Seção 'capa' inválida"):
        _chamar(
            servidor,
            "aresta_criar_pagina_croqui",
            {"secao": "capa", "conteudo_markdown": "Legado proibido"},
        )
    with pytest.raises(RuntimeError, match="Destino 'invalido' inválido"):
        _chamar(
            servidor,
            "aresta_criar_pagina_croqui",
            {"secao": "regras", "destino": "invalido", "conteudo_markdown": "Texto"},
        )
    with pytest.raises(RuntimeError, match="obrigatório"):
        _chamar(
            servidor,
            "aresta_criar_pagina_croqui",
            {"secao": "regras", "conteudo_markdown": "Sem título"},
        )
    with pytest.raises(RuntimeError, match="UIDs NanoID são gerados exclusivamente pelo servidor"):
        _chamar(
            servidor,
            "aresta_criar_pagina_croqui",
            {
                "secao": "regras",
                "titulo": "Tentativa",
                "conteudo_markdown": "Texto",
                "uid": "uid_forjado_01",
            },
        )
    assert undo_stack.count() == comandos_antes

    # 6. Rejeição fail-fast de UID enviado pelo agente em aresta_adicionar_repeated (direto e aninhado)
    payloads_uid_proibidos = [
        (
            "paginas.regras",
            "subpaginas",
            {"valor": {"uid": "uid_forjado_01", "titulo": "Regra Forjada"}},
        ),
        (
            "uid_setor_base",
            "escaladas",
            {"valor": {"uid": "uid_forjado_02", "nome": "Via Forjada"}},
        ),
        (
            "uid_croqui_raiz",
            "setores_ou_grupos",
            {"valor": {"uid": "uid_forjado_03", "nome": "Setor Forjado"}},
        ),
        (
            "uid_croqui_raiz",
            "setores_ou_grupos",
            {
                "valor": {
                    "nome": "Setor Com Subitem Forjado",
                    "escaladas": [{"uid": "uid_forjado_04", "nome": "Via Interna"}],
                }
            },
        ),
        (
            "uid_setor_base",
            "escaladas",
            {
                "valores": [
                    {"nome": "Via Válida"},
                    {"boulder": {"nome": "Boulder"}, "uid": "uid_forjado_05"},
                ]
            },
        ),
        (
            "uid_setor_base.mapas.0",
            "pontos_de_interesse",
            {"valor": {"uid": "uid_forjado_06", "rotulo": "9"}},
        ),
    ]
    for alvo_err, campo_err, extra_err in payloads_uid_proibidos:
        with pytest.raises(
            RuntimeError, match="UIDs NanoID são gerados exclusivamente pelo servidor"
        ):
            _chamar(
                servidor,
                "aresta_adicionar_repeated",
                {"alvo": alvo_err, "campo": campo_err, **extra_err},
            )
    assert undo_stack.count() == comandos_antes
