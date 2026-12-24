# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path

import pytest

from editor.mcp.despachante import DespachanteQt
from editor.mcp.ferramentas_conhecimento import registrar_ferramentas_conhecimento
from editor.mcp.servidor import ServidorMCP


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


def test_aresta_obter_esquema_proto_visao_geral_mensagem_e_enum(qapp, tmp_path: Path):
    """Valida a introspecção geral de croqui.proto, filtro por mensagem, wrapper de enum e enum direto."""
    servidor = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)
    registrar_ferramentas_conhecimento(servidor)

    # 1. Visão geral (sem filtro) e via recurso MCP aresta://esquema/proto
    geral = _chamar(servidor, "aresta_obter_esquema_proto", {})
    assert "aresta_alterar_campo" in geral["guia_uso_mcp"]
    assert "Croqui" in geral["mensagens_disponiveis"]
    assert "Escalada" in geral["mensagens_disponiveis"]
    assert "ViaEsportiva" in geral["mensagens_disponiveis"]
    assert "message Croqui" in geral["conteudo_proto"]

    resp_recurso = servidor.processar_mensagem_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "resources/read",
            "params": {"uri": "aresta://esquema/proto"},
        }
    )
    assert resp_recurso is not None
    assert "aresta_alterar_campo" in resp_recurso["result"]["contents"][0]["text"]

    # 2. Introspecção de mensagem com oneof (Escalada) e com enum/primitivos (ViaEsportiva)
    esc_info = _chamar(servidor, "aresta_obter_esquema_proto", {"tipo_mensagem": "Escalada"})
    assert esc_info["tipo"] == "message"
    assert esc_info["nome"] == "Escalada"
    assert "via_esportiva" in esc_info["oneofs"]["tipo"]
    assert "boulder" in esc_info["oneofs"]["tipo"]

    via_info = _chamar(servidor, "aresta_obter_esquema_proto", {"tipo_mensagem": "viaesportiva"})
    assert via_info["nome"] == "ViaEsportiva"
    campos_via = {c["nome"]: c for c in via_info["campos"]}
    assert campos_via["dificuldade"]["opcoes_enum"] is not None
    assert "BR_7A" in campos_via["dificuldade"]["opcoes_enum"]
    assert campos_via["conquistadores"]["repeated"] is True
    assert campos_via["nome"]["descricao"] != ""

    # 3. Introspecção de mensagem wrapper de Enum (GrauVia) e Enum direto (TipoNo)
    grau_info = _chamar(servidor, "aresta_obter_esquema_proto", {"tipo_mensagem": "GrauVia"})
    nomes_graus = [v["nome"] for v in grau_info["valores_enum"]]
    assert "BR_7A" in nomes_graus

    enum_direto = _chamar(servidor, "aresta_obter_esquema_proto", {"tipo_mensagem": "TipoNo"})
    assert enum_direto["tipo"] == "enum"
    nomes_no = [v["nome"] for v in enum_direto["valores_enum"]]
    assert "PROTECAO_FIXA" in nomes_no

    # 4. Tipo inexistente lança erro descritivo
    with pytest.raises(RuntimeError, match="não encontrado em croqui.proto"):
        _chamar(servidor, "aresta_obter_esquema_proto", {"tipo_mensagem": "TipoInexistenteXYZ"})


def test_aresta_obter_esquema_proto_omite_campos_invisiveis_preservando_uids(qapp, tmp_path: Path):
    """Valida que campos INVISIVEL internos/legados são omitidos do schema, mantendo uid, alvo_uid e pontos_uids."""
    servidor = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)
    registrar_ferramentas_conhecimento(servidor)

    croqui_info = _chamar(servidor, "aresta_obter_esquema_proto", {"tipo_mensagem": "Croqui"})
    nomes_croqui = {c["nome"] for c in croqui_info["campos"]}
    assert "uid" in nomes_croqui
    assert "nome" in nomes_croqui
    assert "cidade" in nomes_croqui
    assert "estado" in nomes_croqui
    assert "resumo" in nomes_croqui
    assert "paginas" in nomes_croqui
    assert "botoes" not in nomes_croqui
    assert "arquivos_externos" not in nomes_croqui
    assert "ultima_migracao" not in nomes_croqui
    assert "curadoria_betas" not in nomes_croqui
    assert "precomputados" not in nomes_croqui
    assert "malha_estrada" not in nomes_croqui
    assert "mapa_navegacao" not in nomes_croqui
    assert "idioma_original" not in nomes_croqui
    assert "descricao" not in nomes_croqui
    assert "picos" not in nomes_croqui

    # Com flags habilitadas, mapa_navegacao, idioma_original e tipos de navegação aparecem no esquema
    from editor.core.flags_experimentais import FlagsExperimentais

    geral_padrao = _chamar(servidor, "aresta_obter_esquema_proto", {})
    assert "MapaNavegacao" not in geral_padrao["mensagens_disponiveis"]
    with pytest.raises(RuntimeError, match="não encontrado em croqui.proto"):
        _chamar(servidor, "aresta_obter_esquema_proto", {"tipo_mensagem": "MapaNavegacao"})

    servidor_exp = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path / "exp")
    registrar_ferramentas_conhecimento(
        servidor_exp, flags_experimentais=FlagsExperimentais.todas_habilitadas()
    )
    geral_exp = _chamar(servidor_exp, "aresta_obter_esquema_proto", {})
    assert "MapaNavegacao" in geral_exp["mensagens_disponiveis"]
    croqui_exp = _chamar(servidor_exp, "aresta_obter_esquema_proto", {"tipo_mensagem": "Croqui"})
    nomes_croqui_exp = {c["nome"] for c in croqui_exp["campos"]}
    assert "mapa_navegacao" in nomes_croqui_exp
    assert "idioma_original" in nomes_croqui_exp

    setor_info = _chamar(servidor, "aresta_obter_esquema_proto", {"tipo_mensagem": "Setor"})
    nomes_setor = {c["nome"] for c in setor_info["campos"]}
    assert "uid" in nomes_setor
    assert "precomputados" not in nomes_setor

    ref_info = _chamar(servidor, "aresta_obter_esquema_proto", {"tipo_mensagem": "Referencia"})
    nomes_ref = {c["nome"] for c in ref_info["campos"]}
    assert "alvo_uid" in nomes_ref
    assert "pontos_uids" in nomes_ref
    assert "id" not in nomes_ref
    assert "ids" not in nomes_ref
    assert "escalada" not in nomes_ref
    assert "setor" not in nomes_ref
    assert "grupo" not in nomes_ref
    assert "alvo_referencia" not in ref_info["oneofs"]
    assert "identificador_ponto" not in ref_info["oneofs"]

    poi_info = _chamar(
        servidor, "aresta_obter_esquema_proto", {"tipo_mensagem": "PontoDeInteresse"}
    )
    nomes_poi = {c["nome"] for c in poi_info["campos"]}
    assert "uid" in nomes_poi
    assert "rotulo" in nomes_poi
    assert "id" not in nomes_poi
    assert "label" not in nomes_poi

    linha_info = _chamar(servidor, "aresta_obter_esquema_proto", {"tipo_mensagem": "LinhaTrajeto"})
    nomes_linha = {c["nome"] for c in linha_info["campos"]}
    assert "compilado" not in nomes_linha


def test_aresta_listar_e_ler_skills_reais_e_customizadas(qapp, tmp_path: Path):
    """Valida a listagem e leitura de skills do repositório e de um diretório customizado."""
    servidor = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)
    registrar_ferramentas_conhecimento(servidor)

    # 1. Listar skills reais do repositório e ler recurso aresta://skills
    lista = _chamar(servidor, "aresta_listar_skills", {})
    nomes_skills = {s["nome"] for s in lista["skills"]}
    assert "preencher_croqui_yaml" in nomes_skills
    assert "mapa_extrair_pontos_de_interesse" in nomes_skills
    assert "coletar_betas_croqui" in nomes_skills
    assert "avaliar_betas_croqui" in nomes_skills

    resp_rec_skills = servidor.processar_mensagem_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "resources/read",
            "params": {"uri": "aresta://skills"},
        }
    )
    assert resp_rec_skills is not None
    assert "preencher_croqui_yaml" in resp_rec_skills["result"]["contents"][0]["text"]

    # 2. Ler uma skill específica real
    detalhe = _chamar(servidor, "aresta_ler_skill", {"nome_skill": "preencher_croqui_yaml"})
    assert detalhe["nome"] == "preencher_croqui_yaml"
    assert len(detalhe["conteudo_markdown"]) > 50
    assert isinstance(detalhe["arquivos_auxiliares"], list)

    # 3. Skill inexistente deve falhar listando as disponíveis
    with pytest.raises(RuntimeError, match="Skill 'skill_inexistente' não encontrada"):
        _chamar(servidor, "aresta_ler_skill", {"nome_skill": "skill_inexistente"})

    # 4. Diretório de skills customizado (incluindo SKILL.md sem frontmatter YAML e arquivo proto customizado)
    dir_skills_tmp = tmp_path / "skills_custom"
    pasta_s1 = dir_skills_tmp / "minha_skill"
    pasta_s1.mkdir(parents=True)
    (pasta_s1 / "SKILL.md").write_text("# Minha Skill Sem Frontmatter\nConteúdo.", encoding="utf-8")
    (pasta_s1 / "exemplo.txt").write_text("exemplo", encoding="utf-8")

    arq_proto_tmp = tmp_path / "custom.proto"
    arq_proto_tmp.write_text('syntax = "proto3";\n', encoding="utf-8")

    servidor_custom = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)
    registrar_ferramentas_conhecimento(
        servidor_custom,
        diretorio_skills=dir_skills_tmp,
        caminho_proto=arq_proto_tmp,
    )
    lista_custom = _chamar(servidor_custom, "aresta_listar_skills", {})
    assert len(lista_custom["skills"]) == 1
    assert lista_custom["skills"][0]["nome"] == "minha_skill"

    lida_custom = _chamar(servidor_custom, "aresta_ler_skill", {"nome_skill": "minha_skill"})
    assert "exemplo.txt" in lida_custom["arquivos_auxiliares"]


def test_aresta_avaliar_qualidade_diagnostico_hillclimb_paginacao_e_roteamento(
    qapp, tmp_path: Path
):
    """Valida aresta_avaliar_qualidade com requer_croqui=True, diagnóstico rico, filtro/paginação e proxy multi-janela."""
    import httpx

    from aresta_api.proto.generated import croqui_pb2
    from editor.core.avaliador_nota_qualidade import obter_resumo_escala_qualidade
    from editor.mcp.sessao import alocar_porta_mcp
    from editor.models.croqui_model import CroquiModel

    croqui = croqui_pb2.Croqui(
        id="br_mg_lapinha",
        uid="uid_lapinha_01",
        nome="Gruta da Lapinha",
        cidade="Lagoa Santa",
        estado="MG",
        resumo="Clássico de calcário em Lagoa Santa.",
        caminho_thumbnail="imagens/capa.webp",
    )
    croqui.localizacao.latitude = -195622616
    croqui.localizacao.longitude = -439595684
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "uid_setor_lap"
    setor.nome = "Setor Principal"
    for i in range(6):
        esc = setor.escaladas.add(uid=f"uid_lap_v{i}")
        esc.via_esportiva.nome = f"Via Lapinha {i + 1}"
    model = CroquiModel(croqui)

    servidor = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)
    servidor.definir_croqui_ativo("br_mg_lapinha", str(tmp_path), croqui_aberto=True)
    registrar_ferramentas_conhecimento(servidor, model=model)

    # 1. Requer croqui aberto e usa descrição dinâmica sincronizada com a escala ativa (flags padrão=False)
    escala_padrao = obter_resumo_escala_qualidade(incluir_navegacao=False, incluir_traducoes=False)
    def_tool = servidor.ferramentas["aresta_avaliar_qualidade"]
    assert def_tool.requer_croqui is True
    assert str(escala_padrao["nota_maxima"]) in def_tool.descricao

    # 2. Diagnóstico completo em memória com campos de hillclimb, tools MCP e pendências paginadas por UID
    diag = _chamar(servidor, "aresta_avaliar_qualidade", {"limite_pendencias": 2})
    assert diag["nota_maxima"] == escala_padrao["nota_maxima"]
    assert diag["nota_qualidade"] >= 1000
    assert diag["pronto_para_publicar"] is False
    assert len(diag["etapas"]) == 3
    tarefas_por_id = {t["id_tarefa"]: t for e in diag["etapas"] for t in e["tarefas"]}
    assert "etapa2_coordenadas_setores" not in tarefas_por_id
    assert "etapa2_trilhas_aproximacao" not in tarefas_por_id
    assert "etapa2_traducoes_croqui" not in tarefas_por_id
    assert "etapa1_malha_estrada_croqui" in tarefas_por_id
    t_grau = tarefas_por_id["etapa1_grau_dificuldade"]
    assert t_grau["meta_proporcao"] == 0.90
    assert t_grau["minimo_para_concluir"] == 6
    assert t_grau["faltam_para_concluir"] == 6
    assert t_grau["ganho_por_item_aprox"] > 0
    assert t_grau["autonomia_ia"] == "parcial"
    assert "aresta_alterar_em_lote" in t_grau["ferramentas_mcp"]
    assert t_grau["total_pendencias"] == 6
    assert t_grau["tem_mais_pendencias"] is True
    assert [p["uid"] for p in t_grau["pendencias"]] == ["uid_lap_v0", "uid_lap_v1"]

    # 3. Filtro por id_tarefa + offset_pendencias para paginação sob demanda
    diag_pag = _chamar(
        servidor,
        "aresta_avaliar_qualidade",
        {"id_tarefa": "etapa1_grau_dificuldade", "offset_pendencias": 2, "limite_pendencias": 3},
    )
    assert len(diag_pag["tarefas_pendentes"]) == 1
    t_pag = diag_pag["tarefas_pendentes"][0]
    assert [p["uid"] for p in t_pag["pendencias"]] == ["uid_lap_v2", "uid_lap_v3", "uid_lap_v4"]
    assert t_pag["tem_mais_pendencias"] is True

    with pytest.raises(RuntimeError, match="não encontrada"):
        _chamar(servidor, "aresta_avaliar_qualidade", {"id_tarefa": "tarefa_inexistente"})

    # 4. Guarda defensiva quando nenhum croqui está aberto
    servidor_vazio = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path / "vazio")
    servidor_vazio.definir_croqui_ativo("", "", croqui_aberto=False)
    registrar_ferramentas_conhecimento(servidor_vazio, model=None)
    with pytest.raises(RuntimeError, match="Nenhum croqui está aberto"):
        _chamar(servidor_vazio, "aresta_avaliar_qualidade", {})

    # 5. Roteamento multi-janela avalia o modelo em memória da janela secundária via proxy
    dir_multi = tmp_path / "multi"
    dir_multi.mkdir()
    porta_base = alocar_porta_mcp(porta_preferencial=38500)
    croqui_b = croqui_pb2.Croqui(
        id="br_rj_urca",
        uid="uid_urca_01",
        nome="Morro da Urca",
        cidade="Rio de Janeiro",
        estado="RJ",
        resumo="Clássico do Rio",
        caminho_thumbnail="imagens/urca.webp",
    )
    srv_a = ServidorMCP(
        despachante=DespachanteQt(), porta_preferencial=porta_base, diretorio_sessao=dir_multi
    )
    srv_a.definir_croqui_ativo("br_mg_lapinha", str(dir_multi / "a"), croqui_aberto=True)
    registrar_ferramentas_conhecimento(srv_a, model=model)

    srv_b = ServidorMCP(
        despachante=DespachanteQt(), porta_preferencial=porta_base, diretorio_sessao=dir_multi
    )
    srv_b.definir_croqui_ativo("br_rj_urca", str(dir_multi / "b"), croqui_aberto=True)
    registrar_ferramentas_conhecimento(srv_b, model=CroquiModel(croqui_b))

    srv_a.iniciar()
    srv_b.iniciar()
    try:
        import threading

        resultado_http: dict = {}

        def _enviar_requisicao() -> None:
            with httpx.Client(timeout=5.0) as http:
                resp = http.post(
                    f"http://127.0.0.1:{srv_a.porta}/mcp",
                    json={
                        "jsonrpc": "2.0",
                        "id": 91,
                        "method": "tools/call",
                        "params": {
                            "name": "aresta_avaliar_qualidade",
                            "arguments": {"id_croqui": "br_rj_urca"},
                        },
                    },
                )
                resultado_http["status"] = resp.status_code
                resultado_http["body"] = resp.json()

        thread_req = threading.Thread(target=_enviar_requisicao, daemon=True)
        thread_req.start()
        while thread_req.is_alive():
            qapp.processEvents()
            thread_req.join(timeout=0.01)

        assert resultado_http["status"] == 200
        dados_urca = resultado_http["body"]["result"]["structuredContent"]
        assert dados_urca["nota_qualidade"] == 1000
    finally:
        srv_b.parar()
        srv_a.parar()


def test_filtrar_dict_mcp_remove_campos_invisiveis_e_extensoes_recursivamente():
    """Valida que filtrar_dict_mcp remove extensões e campos ocultos em dicts e listas de submensagens."""
    from aresta_api.proto.generated import croqui_pb2
    from editor.mcp.ferramentas_conhecimento import filtrar_dict_mcp

    dados = {
        "[aresta.extensao]": "ignorar",
        "uid": "uid_c1",
        "nome": "Gruta",
        "ultima_migracao": 5,
        "localizacao": {"latitude": -190000000, "longitude": -430000000},
        "setores_ou_grupos": [
            {
                "setor": {
                    "conteudo": {
                        "uid": "uid_s1",
                        "nome": "Setor A",
                        "precomputados": {"total_vias": 1},
                    }
                }
            }
        ],
    }
    filtrado = filtrar_dict_mcp(croqui_pb2.Croqui.DESCRIPTOR, dados)
    assert "[aresta.extensao]" not in filtrado
    assert "ultima_migracao" not in filtrado
    assert filtrado["uid"] == "uid_c1"
    assert filtrado["localizacao"]["latitude"] == -190000000
    conteudo_setor = filtrado["setores_ou_grupos"][0]["setor"]["conteudo"]
    assert conteudo_setor["uid"] == "uid_s1"
    assert "precomputados" not in conteudo_setor


def test_resolucao_skills_e_proto_em_ambiente_congelado_flatpak_e_dev(tmp_path: Path) -> None:
    """Valida a lista estrita de 7 skills de domínio e a resolução em _MEIPASS, Flatpak e dev."""
    from editor.mcp.ferramentas_conhecimento import (
        SKILLS_DOMINIO_CROQUI,
        resolver_caminho_proto_padrao,
        resolver_diretorio_skills_padrao,
    )

    assert set(SKILLS_DOMINIO_CROQUI) == {
        "separar_croqui_pdf_em_partes",
        "converter_parte_croqui_para_markdown",
        "preencher_croqui_yaml",
        "mapa_extrair_pontos_de_interesse",
        "mapa_corrigir_pontos_de_interesse",
        "coletar_betas_croqui",
        "avaliar_betas_croqui",
    }

    # 1. Ambiente congelado (_MEIPASS)
    from types import SimpleNamespace

    base_frozen = tmp_path / "meipass"
    sys_congelado = SimpleNamespace(frozen=True, _MEIPASS=str(base_frozen))
    assert resolver_diretorio_skills_padrao(modulo_sys=sys_congelado) == (
        base_frozen / "skills_croqui"
    )
    assert resolver_caminho_proto_padrao(modulo_sys=sys_congelado) == (
        base_frozen / "aresta_api" / "proto" / "croqui.proto"
    )

    # 2. Ambiente empacotado sem _MEIPASS (Flatpak com /app/share/aresta-editor/skills_croqui)
    raiz_flatpak = tmp_path / "flatpak_share"
    (raiz_flatpak / "skills_croqui").mkdir(parents=True)
    assert resolver_diretorio_skills_padrao(raiz_repositorio=raiz_flatpak) == (
        raiz_flatpak / "skills_croqui"
    )
    assert resolver_caminho_proto_padrao(raiz_repositorio=raiz_flatpak) == (
        raiz_flatpak / "aresta_api" / "proto" / "croqui.proto"
    )

    # 3. Ambiente de desenvolvimento (.agents/skills)
    raiz_dev = tmp_path / "repo_dev"
    (raiz_dev / ".agents" / "skills").mkdir(parents=True)
    assert resolver_diretorio_skills_padrao(raiz_repositorio=raiz_dev) == (
        raiz_dev / ".agents" / "skills"
    )
