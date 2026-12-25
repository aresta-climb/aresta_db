# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais TDD para as ferramentas MCP de tradução (`ferramentas_traducao.py`)."""

from __future__ import annotations

import json
from typing import Any

from PySide6.QtGui import QUndoStack

from aresta_api.proto.generated.croqui_pb2 import Croqui
from editor.controllers.croqui_controller import CroquiController
from editor.core.diario import GerenciadorDiario
from editor.core.historico import GerenciadorHistorico
from editor.core.traducoes_croqui import EntradaTraducao, calcular_hash_origem
from editor.mcp.ferramentas_traducao import registrar_ferramentas_traducao
from editor.mcp.registro_ferramentas import registrar_catalogo_ferramentas_croqui
from editor.mcp.servidor import ServidorMCP
from editor.models.croqui_model import CroquiModel


def _chamar_raw(servidor: ServidorMCP, nome: str, argumentos: dict[str, Any]) -> dict[str, Any]:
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


def _chamar_ok(servidor: ServidorMCP, nome: str, argumentos: dict[str, Any]) -> dict[str, Any]:
    res = _chamar_raw(servidor, nome, argumentos)
    assert not res.get("isError"), f"Erro inesperado na ferramenta {nome}: {res}"
    texto = res["content"][0]["text"]
    return dict(json.loads(texto))


def _chamar_erro(servidor: ServidorMCP, nome: str, argumentos: dict[str, Any]) -> str:
    res = _chamar_raw(servidor, nome, argumentos)
    assert res.get("isError") is True, f"Esperava erro em {nome}, recebeu: {res}"
    return str(res["content"][0]["text"])


def _montar_servidor_mcp_traducao(tmp_path):
    croqui = Croqui(
        uid="CrqMcpTrad0001",
        id="br_mg_mcp_trad",
        nome="Serra MCP",
        idioma_original="pt-BR",
        resumo="Falésia clássica.",
    )
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "SetMcpTrad0001"
    setor.nome = "Setor Norte"
    setor.descricao = "Veja ![Foto](imagens/foto.webp)."

    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    diario = GerenciadorDiario(tmp_path)
    historico = GerenciadorHistorico(diario=diario)
    controller = CroquiController(model, historico)
    servidor = ServidorMCP()
    registrar_catalogo_ferramentas_croqui(
        servidor=servidor,
        croqui_model=model,
        croqui_controller=controller,
        historico=historico,
    )
    return servidor, model, historico, diario


def test_mcp_listar_e_salvar_traducoes_em_memoria_com_desatualizada_undo_e_diario(
    qapp, tmp_path
) -> None:
    """
    Dado um croqui carregado no ServidorMCP com 1 tradução desatualizada em memória,
    quando o agente chama `aresta_listar_traducoes_pendentes` e `aresta_salvar_traducoes_croqui`,
    então lista pendências sem I/O de disco (expondo `traducao_anterior` e `origem_anterior`),
    grava via `ComandoSalvarLoteTraducoes` no `GerenciadorHistorico`/diário com `hash_origem`
    automático e suporta Undo completo.
    """
    _ = qapp
    servidor, model, historico, diario = _montar_servidor_mcp_traducao(tmp_path)

    model.definir_entrada_traducao_memoria(
        "en",
        "CrqMcpTrad0001",
        "resumo",
        EntradaTraducao(texto="Outdated summary", hash_origem="0000000000000000", origem="humano"),
    )

    # 1. Listar pendentes filtrando por idioma 'en'
    res_lista = _chamar_ok(
        servidor,
        "aresta_listar_traducoes_pendentes",
        {"idioma": "en", "status": "pendentes"},
    )
    assert res_lista["idioma_original"] == "pt-BR"
    assert res_lista["total_retornados"] == 2
    itens_en = {(i["uid"], i["campo"]): i for i in res_lista["itens"]}
    assert itens_en[("CrqMcpTrad0001", "resumo")]["status"] == "desatualizada"
    assert itens_en[("CrqMcpTrad0001", "resumo")]["traducao_anterior"] == "Outdated summary"
    assert itens_en[("CrqMcpTrad0001", "resumo")]["origem_anterior"] == "humano"
    assert itens_en[("SetMcpTrad0001", "descricao")]["status"] == "faltando"
    assert itens_en[("SetMcpTrad0001", "descricao")]["eh_markdown"] is True

    # Filtro status='faltando' + limite e status='todos' sem filtro de idioma
    res_lim = _chamar_ok(
        servidor,
        "aresta_listar_traducoes_pendentes",
        {"idioma": "en", "status": "faltando", "limite": 1},
    )
    assert res_lim["total_retornados"] == 1
    assert res_lim["itens"][0]["uid"] == "SetMcpTrad0001"

    res_todos = _chamar_ok(
        servidor,
        "aresta_listar_traducoes_pendentes",
        {"status": "todos"},
    )
    assert res_todos["total_retornados"] == 16  # 8 idiomas * 2 campos

    # 2. Salvar lote de traduções em 'en'
    res_save = _chamar_ok(
        servidor,
        "aresta_salvar_traducoes_croqui",
        {
            "idioma": "en",
            "traducoes": [
                {"uid": "CrqMcpTrad0001", "campo": "resumo", "texto": "Classic crag."},
                {
                    "uid": "SetMcpTrad0001",
                    "campo": "descricao",
                    "texto": "See ![Photo](imagens/foto.webp).",
                    "origem": "humano",
                },
            ],
        },
    )
    assert res_save["status"] == "ok"
    assert res_save["idioma"] == "en"
    assert res_save["total_salvas"] == 2
    assert res_save["resumo_atualizado"]["atualizados"] == 2

    e1 = model.obter_entrada_traducao_memoria("en", "CrqMcpTrad0001", "resumo")
    e2 = model.obter_entrada_traducao_memoria("en", "SetMcpTrad0001", "descricao")
    assert e1 is not None
    assert e1.texto == "Classic crag."
    assert e1.hash_origem == calcular_hash_origem("Falésia clássica.")
    assert e1.origem == "ia"
    assert e2 is not None and e2.origem == "humano"
    assert not (tmp_path / "i18n").exists()
    assert len(diario.ler_diario_pendente()) == 1

    # 3. Listar novamente em 'en' retorna 0 pendentes
    res_vazio = _chamar_ok(
        servidor,
        "aresta_listar_traducoes_pendentes",
        {"idioma": "en"},
    )
    assert res_vazio["total_retornados"] == 0

    # 4. Undo restaura exatamente o estado anterior
    historico.undo()
    e1_ant = model.obter_entrada_traducao_memoria("en", "CrqMcpTrad0001", "resumo")
    assert e1_ant is not None and e1_ant.texto == "Outdated summary"
    assert model.obter_entrada_traducao_memoria("en", "SetMcpTrad0001", "descricao") is None


def test_mcp_traducoes_rejeita_fail_fast_e_suporta_qundostack_direto(qapp, tmp_path) -> None:
    """Valida que entradas inválidas falham atomicamente e que QUndoStack direto também é suportado."""
    _ = qapp
    servidor, model, historico, _ = _montar_servidor_mcp_traducao(tmp_path)

    assert "idioma" in _chamar_erro(
        servidor, "aresta_listar_traducoes_pendentes", {"idioma": "pt-BR"}
    )
    assert "idioma" in _chamar_erro(
        servidor, "aresta_listar_traducoes_pendentes", {"idioma": "123!"}
    )
    assert "status" in _chamar_erro(
        servidor, "aresta_listar_traducoes_pendentes", {"status": "qualquer"}
    )
    assert "idioma" in _chamar_erro(
        servidor,
        "aresta_salvar_traducoes_croqui",
        {
            "idioma": "pt-BR",
            "traducoes": [{"uid": "CrqMcpTrad0001", "campo": "resumo", "texto": "X"}],
        },
    )
    assert "traducoes" in _chamar_erro(
        servidor,
        "aresta_salvar_traducoes_croqui",
        {"idioma": "en", "traducoes": []},
    )
    assert "objeto JSON" in _chamar_erro(
        servidor,
        "aresta_salvar_traducoes_croqui",
        {"idioma": "en", "traducoes": ["nao_dict"]},
    )
    assert "UID/campo" in _chamar_erro(
        servidor,
        "aresta_salvar_traducoes_croqui",
        {
            "idioma": "en",
            "traducoes": [{"uid": "UidInexistente", "campo": "resumo", "texto": "X"}],
        },
    )
    assert "origem" in _chamar_erro(
        servidor,
        "aresta_salvar_traducoes_croqui",
        {
            "idioma": "en",
            "traducoes": [
                {
                    "uid": "CrqMcpTrad0001",
                    "campo": "resumo",
                    "texto": "X",
                    "origem": "robo_alien",
                }
            ],
        },
    )
    assert "não pode ser vazio" in _chamar_erro(
        servidor,
        "aresta_salvar_traducoes_croqui",
        {
            "idioma": "en",
            "traducoes": [{"uid": "CrqMcpTrad0001", "campo": "resumo", "texto": "   "}],
        },
    )
    assert "links" in _chamar_erro(
        servidor,
        "aresta_salvar_traducoes_croqui",
        {
            "idioma": "en",
            "traducoes": [
                {
                    "uid": "CrqMcpTrad0001",
                    "campo": "resumo",
                    "texto": "Injeção de [link falso](https://evil.example).",
                }
            ],
        },
    )
    assert "imagens/foto.webp" in _chamar_erro(
        servidor,
        "aresta_salvar_traducoes_croqui",
        {
            "idioma": "en",
            "traducoes": [
                {"uid": "CrqMcpTrad0001", "campo": "resumo", "texto": "Classic crag."},
                {"uid": "SetMcpTrad0001", "campo": "descricao", "texto": "Imagem removida!"},
            ],
        },
    )
    assert model.obter_traducoes_em_memoria() == {}
    assert historico.obter_pilha().count() == 0

    # Valida também registro direto com QUndoStack sem GerenciadorHistorico
    stack_direta = QUndoStack()
    servidor_q = ServidorMCP()
    registrar_ferramentas_traducao(servidor_q, model, stack_direta)
    res_q = _chamar_ok(
        servidor_q,
        "aresta_salvar_traducoes_croqui",
        {
            "idioma": "fr",
            "traducoes": [
                {"uid": "CrqMcpTrad0001", "campo": "resumo", "texto": "Falaise classique."}
            ],
        },
    )
    assert res_q["total_salvas"] == 1
    assert stack_direta.count() == 1


def test_mcp_listar_traducoes_pendentes_filtra_por_uid_e_campo(qapp, tmp_path) -> None:
    """
    Dado um croqui com 2 campos traduzíveis em 8 idiomas-alvo,
    quando o agente filtra `aresta_listar_traducoes_pendentes` por `uid` e `campo`,
    então retorna apenas os itens daquele campo específico sem inflar com os demais.
    """
    _ = qapp
    servidor, _model, _historico, _ = _montar_servidor_mcp_traducao(tmp_path)

    res_so_uid = _chamar_ok(
        servidor,
        "aresta_listar_traducoes_pendentes",
        {"uid": "SetMcpTrad0001", "status": "pendentes"},
    )
    assert res_so_uid["total_retornados"] == 8
    assert all(i["uid"] == "SetMcpTrad0001" for i in res_so_uid["itens"])

    res_uid_campo = _chamar_ok(
        servidor,
        "aresta_listar_traducoes_pendentes",
        {"uid": "CrqMcpTrad0001", "campo": "resumo", "status": "pendentes"},
    )
    assert res_uid_campo["total_retornados"] == 8
    assert {i["idioma"] for i in res_uid_campo["itens"]} == {
        "en",
        "es",
        "fr",
        "de",
        "it",
        "nl",
        "ja",
        "ar",
    }
    assert all(
        i["uid"] == "CrqMcpTrad0001" and i["campo"] == "resumo" for i in res_uid_campo["itens"]
    )

    res_vazio = _chamar_ok(
        servidor,
        "aresta_listar_traducoes_pendentes",
        {"uid": "CrqMcpTrad0001", "campo": "descricao", "status": "todos"},
    )
    assert res_vazio["total_retornados"] == 0
