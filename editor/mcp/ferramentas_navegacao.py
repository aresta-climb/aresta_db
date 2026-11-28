# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Ferramentas MCP de importação GPX, sincronização OSM/Terrarium, topologia e validação de navegação."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from aresta_api.proto.generated import croqui_pb2
from editor.controllers.navegacao_controller import NavegacaoController
from editor.mcp.renderizador_navegacao_mcp import renderizar_pacote_visual_mapa_navegacao
from editor.mcp.servidor import ServidorMCP
from editor.models.croqui_model import CroquiModel
from editor.views.widget_editor_navegacao import coletar_pontos_referencia_pico_e7
from geoespacial.cliente_overpass import ClienteOverpass
from geoespacial.cliente_terrarium import ClienteTerrarium
from geoespacial.deduplicador_gpx import EntradaArquivoGpx, deduplicar_lote_gpx
from geoespacial.extrator_contexto_osm import (
    calcular_envelope_pico_e7,
    sincronizar_contexto_osm_pico,
)
from geoespacial.extrator_curvas_nivel import extrair_curvas_nivel
from geoespacial.validador_navegacao import validar_mapa_navegacao_pico


def registrar_ferramentas_navegacao(
    servidor: ServidorMCP,
    model: CroquiModel,
    historico: Any,
    *,
    cliente_overpass: Any = None,
    cliente_terrarium: Any = None,
) -> NavegacaoController:
    """Registra no `ServidorMCP` as 7 ferramentas de curadoria e visão do grafo de navegação."""
    nav_ctrl = NavegacaoController(model, historico)
    overpass_efetivo = cliente_overpass or ClienteOverpass()
    terrarium_efetivo = cliente_terrarium or ClienteTerrarium()

    def _importar_gpx(args: dict[str, Any]) -> dict[str, Any]:
        indice_pico = int(args.get("indice_pico", 0))
        itens_raw = args.get("arquivos_gpx")
        if not isinstance(itens_raw, list) or not itens_raw:
            raise ValueError("Informe uma lista não vazia em 'arquivos_gpx'.")

        entradas: list[EntradaArquivoGpx] = []
        for item in itens_raw:
            caminho_disco = str(item.get("caminho_disco") or "").strip()
            conteudo_b64 = str(item.get("conteudo_base64") or "").strip()
            if caminho_disco:
                arq = Path(caminho_disco)
                entradas.append(EntradaArquivoGpx(arq.name, arq.read_bytes()))
            elif conteudo_b64:
                nome = str(item.get("nome_arquivo") or "trilha.gpx").strip()
                entradas.append(EntradaArquivoGpx(nome, base64.b64decode(conteudo_b64)))
            else:
                raise ValueError(
                    "Cada item de 'arquivos_gpx' deve conter 'caminho_disco' ou 'conteudo_base64'."
                )

        mapa_atual = nav_ctrl.obter_mapa_navegacao(indice_pico)
        entidades = [
            (uid, nome)
            for uid, nome, _tipo in nav_ctrl.listar_entidades_catalogo_pico(indice_pico)
        ]
        proposta = deduplicar_lote_gpx(
            entradas,
            mapa_existente=mapa_atual,
            entidades_catalogo=entidades,
        )
        nav_ctrl.integrar_mapa_proposto(indice_pico, proposta.mapa_proposto)
        conflitos = sum(
            1 for m in proposta.mapa_proposto.marcos if len(m.variantes_conflito) > 0
        ) + sum(
            1 for d in proposta.mapa_proposto.destinos if len(d.variantes_conflito) > 0
        )
        return {
            "indice_pico": indice_pico,
            "trechos_total": len(proposta.mapa_proposto.trechos),
            "trechos_novos": len(proposta.indices_trechos_novos),
            "arquivos_duplicados_ignorados": list(proposta.arquivos_duplicados_ignorados),
            "waypoints_descartados_desconectados": proposta.waypoints_descartados_desconectados,
            "conflitos_abertos": conflitos,
        }

    def _sincronizar_base(args: dict[str, Any]) -> dict[str, Any]:
        indice_pico = int(args.get("indice_pico", 0))
        margem_m = float(args.get("margem_metros", 1800.0))
        croqui = model.obter_croqui_readonly()
        mapa = nav_ctrl.obter_mapa_navegacao(indice_pico)
        pico = croqui.picos[indice_pico]
        pts = coletar_pontos_referencia_pico_e7(pico, mapa)
        if not pts:
            raise ValueError(
                "O pico não possui trilhas, estacionamentos nem coordenada de referência."
            )

        envelope = calcular_envelope_pico_e7(pts, margem_metros=margem_m)
        lineares, poligonos = sincronizar_contexto_osm_pico(envelope, overpass_efetivo)
        grade = terrarium_efetivo.baixar_grade_elevacao(envelope)
        curvas = extrair_curvas_nivel(grade, envelope)

        base_pb = croqui_pb2.BaseContextoVetorial(versao=1)
        base_pb.envelope.CopyFrom(envelope)
        base_pb.feicoes_lineares.extend(lineares)
        base_pb.poligonos.extend(poligonos)
        base_pb.curvas_nivel.extend(curvas)

        nav_ctrl.aplicar_base_vetorial_sincronizada(
            indice_pico,
            base_pb,
            amostrador_cota=grade.amostrar_cota_metros,
        )
        return {
            "indice_pico": indice_pico,
            "feicoes_lineares": len(lineares),
            "poligonos": len(poligonos),
            "curvas_nivel": len(curvas),
        }

    def _dividir_trecho(args: dict[str, Any]) -> dict[str, Any]:
        indice_pico = int(args.get("indice_pico", 0))
        idx_a, idx_b = nav_ctrl.dividir_trecho(
            indice_pico,
            int(args["indice_trecho"]),
            int(args["indice_segmento"]),
            (int(args["latitude_e7"]), int(args["longitude_e7"])),
        )
        return {"indice_a": idx_a, "indice_b": idx_b}

    def _juntar_trechos(args: dict[str, Any]) -> dict[str, Any]:
        indice_pico = int(args.get("indice_pico", 0))
        idx_novo = nav_ctrl.juntar_trechos(
            indice_pico,
            int(args["indice_a"]),
            int(args["indice_b"]),
        )
        return {"indice_fundido": idx_novo}

    def _resolver_conflito(args: dict[str, Any]) -> dict[str, Any]:
        indice_pico = int(args.get("indice_pico", 0))
        tipo_m_raw = args.get("tipo_marco")
        nav_ctrl.resolver_conflito_waypoint(
            indice_pico,
            str(args["categoria_ponto"]),
            int(args["indice_ponto"]),
            titulo=str(args.get("titulo") or ""),
            descricao=str(args.get("descricao") or ""),
            tipo_marco=int(tipo_m_raw) if tipo_m_raw is not None else None,
            alvo_uid=str(args["alvo_uid"]) if args.get("alvo_uid") else None,
        )
        return {"resolvido": True}

    def _validar_navegacao(args: dict[str, Any]) -> dict[str, Any]:
        indice_pico = int(args.get("indice_pico", 0))
        mapa = nav_ctrl.obter_mapa_navegacao(indice_pico)
        uids_sg = nav_ctrl.listar_uids_setores_e_grupos_pico(indice_pico)
        rel = validar_mapa_navegacao_pico(mapa, uids_entidades_esperadas=uids_sg)
        return {
            "saudavel": rel.saudavel,
            "estacionamentos_total": rel.estacionamentos_total,
            "destinos_conectados_uids": list(rel.destinos_conectados_uids),
            "destinos_ilhados_uids": list(rel.destinos_ilhados_uids),
            "entidades_sem_destino_uids": list(rel.entidades_sem_destino_uids),
            "total_conflitos_abertos": rel.total_conflitos_abertos,
            "pontas_quase_conectadas": [
                {"ponta_a": list(a), "ponta_b": list(b), "distancia_metros": d}
                for a, b, d in rel.pontas_quase_conectadas
            ],
        }

    def _renderizar_mapa_nav(args: dict[str, Any]) -> dict[str, Any]:
        indice_pico = int(args.get("indice_pico", 0))
        mapa = nav_ctrl.obter_mapa_navegacao(indice_pico)
        pacote = renderizar_pacote_visual_mapa_navegacao(
            mapa,
            largura_px=int(args.get("largura_px", 800)),
            altura_px=int(args.get("altura_px", 640)),
            incluir_grade=bool(args.get("incluir_grade", True)),
        )
        return {"_mcp_content": pacote}

    servidor.registrar_ferramenta(
        nome="aresta_importar_gpx_navegacao",
        descricao="Importa e deduplica um lote de arquivos .gpx no MapaNavegacaoPico via QUndoStack.",
        esquema_entrada={
            "type": "object",
            "properties": {
                "indice_pico": {"type": "integer"},
                "arquivos_gpx": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "caminho_disco": {"type": "string"},
                            "nome_arquivo": {"type": "string"},
                            "conteudo_base64": {"type": "string"},
                        },
                    },
                },
            },
            "required": ["arquivos_gpx"],
        },
        manipulador=_importar_gpx,
    )
    servidor.registrar_ferramenta(
        nome="aresta_sincronizar_base_navegacao",
        descricao="Sincroniza feições locais OSM e curvas de nível SRTM z=14 (Terrarium) para o pico.",
        esquema_entrada={
            "type": "object",
            "properties": {
                "indice_pico": {"type": "integer"},
                "margem_metros": {"type": "number"},
            },
        },
        manipulador=_sincronizar_base,
    )
    servidor.registrar_ferramenta(
        nome="aresta_dividir_trecho_navegacao",
        descricao="Divide um TrechoNavegacao em dois na coordenada E7 informada.",
        esquema_entrada={
            "type": "object",
            "properties": {
                "indice_pico": {"type": "integer"},
                "indice_trecho": {"type": "integer"},
                "indice_segmento": {"type": "integer"},
                "latitude_e7": {"type": "integer"},
                "longitude_e7": {"type": "integer"},
            },
            "required": ["indice_trecho", "indice_segmento", "latitude_e7", "longitude_e7"],
        },
        manipulador=_dividir_trecho,
    )
    servidor.registrar_ferramenta(
        nome="aresta_juntar_trechos_navegacao",
        descricao="Funde dois TrechoNavegacao adjacentes que compartilham extremidade E7.",
        esquema_entrada={
            "type": "object",
            "properties": {
                "indice_pico": {"type": "integer"},
                "indice_a": {"type": "integer"},
                "indice_b": {"type": "integer"},
            },
            "required": ["indice_a", "indice_b"],
        },
        manipulador=_juntar_trechos,
    )
    servidor.registrar_ferramenta(
        nome="aresta_resolver_conflito_waypoint",
        descricao="Consolida variantes em conflito de um waypoint em um único Marco ou Destino.",
        esquema_entrada={
            "type": "object",
            "properties": {
                "indice_pico": {"type": "integer"},
                "categoria_ponto": {"type": "string"},
                "indice_ponto": {"type": "integer"},
                "titulo": {"type": "string"},
                "descricao": {"type": "string"},
                "tipo_marco": {"type": "integer"},
                "alvo_uid": {"type": "string"},
            },
            "required": ["categoria_ponto", "indice_ponto"],
        },
        manipulador=_resolver_conflito,
    )
    servidor.registrar_ferramenta(
        nome="aresta_validar_navegacao_pico",
        descricao="Valida conectividade direcional, setores sem destino e conflitos abertos no pico.",
        esquema_entrada={
            "type": "object",
            "properties": {"indice_pico": {"type": "integer"}},
        },
        manipulador=_validar_navegacao,
    )
    servidor.registrar_ferramenta(
        nome="aresta_renderizar_mapa_navegacao",
        descricao="Renderiza o mapa geográfico de navegação com grade graduada retornando [JSON, PNG].",
        esquema_entrada={
            "type": "object",
            "properties": {
                "indice_pico": {"type": "integer"},
                "largura_px": {"type": "integer"},
                "altura_px": {"type": "integer"},
                "incluir_grade": {"type": "boolean"},
            },
        },
        manipulador=_renderizar_mapa_nav,
    )
    return nav_ctrl
