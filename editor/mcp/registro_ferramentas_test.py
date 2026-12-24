# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path
from typing import Any

from aresta_api.proto.generated import croqui_pb2
from editor.controllers.croqui_controller import CroquiController
from editor.core.historico import GerenciadorHistorico
from editor.core.workspace import HeadlessWorkspace
from editor.mcp.despachante import DespachanteQt
from editor.mcp.registro_ferramentas import registrar_catalogo_ferramentas_croqui
from editor.mcp.servidor import ServidorMCP
from editor.models.croqui_model import CroquiModel


def test_registrar_catalogo_ferramentas_croqui_unificado_sem_widgets(
    qapp: Any, tmp_path: Path
) -> None:
    """Garante que o registrador unificado expõe todo o catálogo MCP em modo headless e orienta quando capturar_canvas é chamado sem widget."""
    pasta_db = tmp_path / "database" / "br_mg_teste"
    pasta_db.mkdir(parents=True)

    croqui = croqui_pb2.Croqui(uid="uid_croqui_reg", id="br_mg_teste", nome="Croqui Teste")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "uid_setor_reg1"
    setor.nome = "Setor Central"

    model = CroquiModel(croqui)
    historico = GerenciadorHistorico()
    controller = CroquiController(model, historico)
    servidor = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)

    from editor.core.flags_experimentais import FlagsExperimentais

    with HeadlessWorkspace(pasta_db) as ws:
        # Por padrão, ferramentas de navegação e tradução ficam ocultas
        mapas_ctrl = registrar_catalogo_ferramentas_croqui(
            servidor=servidor,
            croqui_model=model,
            croqui_controller=controller,
            historico=historico,
            workspace=ws,
        )
        assert mapas_ctrl is not None

        resp_lista = servidor.processar_mensagem_jsonrpc(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        )
        assert resp_lista is not None
        nomes = {t["name"] for t in resp_lista["result"]["tools"]}
        ferramentas_estaveis = {
            "aresta_alterar_campo",
            "aresta_alterar_em_lote",
            "aresta_criar_pagina_croqui",
            "aresta_adicionar_repeated",
            "aresta_remover_repeated",
            "aresta_mover_repeated",
            "aresta_migrar_escalada",
            "aresta_migrar_setor",
            "aresta_obter_arvore",
            "aresta_listar_escaladas",
            "aresta_renderizar_mapa",
            "aresta_obter_esquema_proto",
            "aresta_listar_skills",
            "aresta_ler_skill",
            "aresta_compilar",
            "aresta_salvar",
            "aresta_status_workspace",
            "aresta_criar_pull_request",
            "aresta_listar_betas_nao_scorados",
            "aresta_pontuar_betas",
            "aresta_adicionar_betas_revisao",
            "aresta_remover_betas",
            "aresta_gerar_malha_estrada",
        }
        ferramentas_navegacao = {
            "aresta_importar_gpx_navegacao",
            "aresta_sincronizar_base_navegacao",
            "aresta_dividir_trecho_navegacao",
            "aresta_juntar_trechos_navegacao",
            "aresta_resolver_conflito_waypoint",
            "aresta_validar_navegacao_croqui",
            "aresta_renderizar_mapa_navegacao",
        }
        ferramentas_traducao = {
            "aresta_listar_traducoes_pendentes",
            "aresta_salvar_traducoes_croqui",
        }
        assert ferramentas_estaveis.issubset(nomes)
        assert ferramentas_navegacao.isdisjoint(nomes)
        assert ferramentas_traducao.isdisjoint(nomes)
        assert "aresta_validar_navegacao_pico" not in nomes

        # Com flags experimentais habilitadas, todas as ferramentas de navegação e tradução são registradas
        servidor_exp = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path / "exp")
        registrar_catalogo_ferramentas_croqui(
            servidor=servidor_exp,
            croqui_model=model,
            croqui_controller=controller,
            historico=historico,
            workspace=ws,
            flags_experimentais=FlagsExperimentais.todas_habilitadas(),
        )
        resp_exp = servidor_exp.processar_mensagem_jsonrpc(
            {"jsonrpc": "2.0", "id": 10, "method": "tools/list", "params": {}}
        )
        assert resp_exp is not None
        nomes_exp = {t["name"] for t in resp_exp["result"]["tools"]}
        assert ferramentas_navegacao.issubset(nomes_exp)
        assert ferramentas_traducao.issubset(nomes_exp)

        # Sem provedor de widget (modo headless), aresta_capturar_canvas retorna erro orientativo
        resp_canvas = servidor.processar_mensagem_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "aresta_capturar_canvas",
                    "arguments": {"alvo_viewport": "mapa"},
                },
            }
        )
        assert resp_canvas is not None
        res_canvas = resp_canvas["result"]
        assert res_canvas["isError"] is True
        texto_erro = res_canvas["content"][0]["text"]
        assert "aresta_renderizar_mapa" in texto_erro
        assert "aresta_obter_arvore" in texto_erro


def test_registrar_catalogo_ferramentas_croqui_sem_workspace(qapp: Any, tmp_path: Path) -> None:
    """Verifica registro limpo mesmo quando workspace=None."""
    croqui = croqui_pb2.Croqui(uid="uid_croqui_sw", id="sem_ws", nome="Sem WS")
    model = CroquiModel(croqui)
    historico = GerenciadorHistorico()
    controller = CroquiController(model, historico)
    servidor = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)

    registrar_catalogo_ferramentas_croqui(
        servidor=servidor,
        croqui_model=model,
        croqui_controller=controller,
        historico=historico,
        workspace=None,
    )
    assert "aresta_alterar_campo" in servidor.ferramentas


def test_invariante_anti_drift_catalogo_qualidade_ferramentas_mcp_e_skills(
    qapp: Any, tmp_path: Path
) -> None:
    """
    Garante estruturalmente (anti-drift) que:
    1. Toda ferramenta MCP referenciada em CATALOGO_ESPECIFICACOES_TAREFAS existe no catálogo real do ServidorMCP.
    2. Toda skill referenciada existe em `.agents/skills/<nome>/SKILL.md`.
    3. A soma de pontos máximos e os IDs de tarefa do catálogo batem 1:1 com avaliar_nota_qualidade_croqui.
    """
    from editor.core.avaliador_nota_qualidade import (
        CATALOGO_ESPECIFICACOES_TAREFAS,
        avaliar_nota_qualidade_croqui,
        obter_resumo_escala_qualidade,
    )
    from editor.core.flags_experimentais import FlagsExperimentais

    croqui = croqui_pb2.Croqui(uid="uid_croqui_inv", id="invariante_mcp", nome="Invariante")
    model = CroquiModel(croqui)
    historico = GerenciadorHistorico()
    controller = CroquiController(model, historico)

    # 1. Catálogo completo (todas flags habilitadas) bate 1:1 com CATALOGO_ESPECIFICACOES_TAREFAS
    servidor_completo = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)
    registrar_catalogo_ferramentas_croqui(
        servidor=servidor_completo,
        croqui_model=model,
        croqui_controller=controller,
        historico=historico,
        workspace=None,
        flags_experimentais=FlagsExperimentais.todas_habilitadas(),
    )

    nomes_registrados = set(servidor_completo.ferramentas.keys())
    raiz_skills = Path(__file__).resolve().parents[2] / ".agents" / "skills"

    for espec in CATALOGO_ESPECIFICACOES_TAREFAS:
        assert espec.ferramentas_mcp, f"Tarefa '{espec.id_tarefa}' deve listar ferramentas MCP."
        for nome_tool in espec.ferramentas_mcp:
            assert nome_tool in nomes_registrados, (
                f"Ferramenta '{nome_tool}' referenciada em '{espec.id_tarefa}' não está registrada no ServidorMCP."
            )
        for nome_skill in espec.skills_recomendadas:
            assert (raiz_skills / nome_skill / "SKILL.md").is_file(), (
                f"Skill '{nome_skill}' referenciada em '{espec.id_tarefa}' não existe em .agents/skills/."
            )

    resultado = avaliar_nota_qualidade_croqui(croqui)
    ids_avaliados = [t.id_tarefa for e in resultado.etapas for t in e.tarefas]
    ids_catalogo = [e.id_tarefa for e in CATALOGO_ESPECIFICACOES_TAREFAS]
    assert ids_avaliados == ids_catalogo
    assert resultado.nota_maxima == obter_resumo_escala_qualidade()["nota_maxima"]

    # 2. Catálogo padrão (flags=False): toda tarefa ativa só referencia ferramentas realmente registradas
    servidor_padrao = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path / "pad")
    registrar_catalogo_ferramentas_croqui(
        servidor=servidor_padrao,
        croqui_model=model,
        croqui_controller=controller,
        historico=historico,
        workspace=None,
    )
    nomes_padrao = set(servidor_padrao.ferramentas.keys())
    res_padrao = avaliar_nota_qualidade_croqui(
        croqui, incluir_navegacao=False, incluir_traducoes=False
    )
    for etapa in res_padrao.etapas:
        for tarefa in etapa.tarefas:
            for nome_tool in tarefa.ferramentas_mcp:
                assert nome_tool in nomes_padrao, (
                    f"Ferramenta '{nome_tool}' da tarefa ativa '{tarefa.id_tarefa}' ausente no modo padrão."
                )
