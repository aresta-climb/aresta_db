# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Ferramentas MCP de diagnóstico e salvamento em lote de traduções de croquis (PEA-0023):
- `aresta_listar_traducoes_pendentes`: lê exclusivamente do buffer em memória do `CroquiModel`;
- `aresta_salvar_traducoes_croqui`: valida atomicamente idioma, UID/campo, origem e integridade
  Markdown, calcula `hash_origem` automaticamente e grava via `ComandoSalvarLoteTraducoes` no
  `GerenciadorHistorico` (integrado a Undo/Redo e `GerenciadorDiario`).
"""

from __future__ import annotations

from typing import Any

from editor.commands.comandos_traducao import ComandoSalvarLoteTraducoes
from editor.core.traducoes_croqui import (
    IDIOMA_ORIGINAL_PADRAO,
    ORIGENS_TRADUCAO,
    ErroValidacaoTraducao,
    diagnosticar_traducoes_croqui,
    extrair_campos_traduziveis_croqui,
    idiomas_alvo_para,
    normalizar_tag_bcp47,
    validar_integridade_markdown,
)
from editor.mcp.servidor import ServidorMCP
from editor.models.croqui_model import CroquiModel

_STATUS_FILTRO_VALIDOS: frozenset[str] = frozenset(
    {"pendentes", "faltando", "desatualizada", "ia", "humano", "todos"}
)


def _obter_idioma_original_modelo(model: CroquiModel) -> str:
    croqui_ro = model.obter_croqui_readonly()
    bruto = str(getattr(croqui_ro, "idioma_original", "") or "").strip()
    norm = normalizar_tag_bcp47(bruto)
    return norm if norm else IDIOMA_ORIGINAL_PADRAO


def _executar_no_historico(historico: Any, cmd: ComandoSalvarLoteTraducoes) -> None:
    if hasattr(historico, "executar"):
        historico.executar(cmd)
    else:
        historico.push(cmd)


def registrar_ferramentas_traducao(
    servidor: ServidorMCP,
    model: CroquiModel,
    historico: Any,
) -> None:
    """Registra `aresta_listar_traducoes_pendentes` e `aresta_salvar_traducoes_croqui` no servidor MCP."""

    def _listar_traducoes_pendentes(args: dict[str, Any]) -> dict[str, Any]:
        idioma_bruto = str(args.get("idioma") or "").strip()
        idioma_filtro = normalizar_tag_bcp47(idioma_bruto) if idioma_bruto else ""
        if idioma_bruto and not idioma_filtro:
            idioma_filtro = idioma_bruto
        status_filtro = str(args.get("status") or "pendentes").strip().lower()
        uid_filtro = str(args.get("uid") or "").strip()
        campo_filtro = str(args.get("campo") or "").strip()
        limite_raw = args.get("limite")

        if status_filtro not in _STATUS_FILTRO_VALIDOS:
            raise ValueError(
                f"Valor inválido em 'status': '{status_filtro}'. "
                f"Permitidos: {sorted(_STATUS_FILTRO_VALIDOS)}."
            )

        relatorio = diagnosticar_traducoes_croqui(
            model.obter_croqui_readonly(),
            traducoes_em_memoria=model.obter_traducoes_em_memoria(),
        )
        if idioma_filtro and idioma_filtro not in relatorio.idiomas_alvo:
            raise ValueError(
                f"Parâmetro 'idioma' inválido ('{idioma_filtro}'). "
                f"Idiomas-alvo válidos para '{relatorio.idioma_original}': {list(relatorio.idiomas_alvo)}."
            )

        itens_filtrados = []
        for item in relatorio.itens:
            if idioma_filtro and item.idioma != idioma_filtro:
                continue
            if uid_filtro and item.uid != uid_filtro:
                continue
            if campo_filtro and item.campo != campo_filtro:
                continue
            if status_filtro == "pendentes" and item.status not in ("faltando", "desatualizada"):
                continue
            if status_filtro not in ("pendentes", "todos") and item.status != status_filtro:
                continue
            itens_filtrados.append(
                {
                    "uid": item.uid,
                    "campo": item.campo,
                    "tipo_entidade": item.tipo_entidade,
                    "contexto_legivel": item.contexto_legivel,
                    "idioma": item.idioma,
                    "status": item.status,
                    "texto_original": item.texto_original,
                    "hash_origem": item.hash_origem,
                    "eh_markdown": item.eh_markdown,
                    "traducao_atual": item.traducao_atual,
                    "traducao_anterior": item.traducao_anterior,
                    "origem_anterior": item.origem_anterior,
                }
            )

        if limite_raw is not None:
            limite = max(0, int(limite_raw))
            itens_filtrados = itens_filtrados[:limite]

        return {
            "idioma_original": relatorio.idioma_original,
            "idiomas_alvo": list(relatorio.idiomas_alvo),
            "resumo": {
                "total_campos": relatorio.total_campos,
                "total_esperado": relatorio.total_esperado,
                "atualizados": relatorio.atualizados,
                "desatualizados": relatorio.desatualizados,
                "faltando": relatorio.faltando,
            },
            "total_retornados": len(itens_filtrados),
            "itens": itens_filtrados,
        }

    def _salvar_traducoes_croqui(args: dict[str, Any]) -> dict[str, Any]:
        idioma_orig = _obter_idioma_original_modelo(model)
        idiomas_validos = idiomas_alvo_para(idioma_orig)
        idioma_bruto = str(args.get("idioma") or "").strip()
        idioma = normalizar_tag_bcp47(idioma_bruto) or idioma_bruto
        if idioma not in idiomas_validos:
            raise ValueError(
                f"Parâmetro 'idioma' inválido ('{idioma}'). "
                f"Idiomas-alvo válidos para '{idioma_orig}': {list(idiomas_validos)}."
            )

        traducoes_raw = args.get("traducoes")
        if not isinstance(traducoes_raw, list) or not traducoes_raw:
            raise ValueError("Informe uma lista não vazia em 'traducoes'.")

        campos_atuais = extrair_campos_traduziveis_croqui(model.obter_croqui_readonly())
        mapa_campos = {(c.uid, c.campo): c for c in campos_atuais}

        itens_validados: list[dict[str, Any]] = []
        for idx, item in enumerate(traducoes_raw):
            if not isinstance(item, dict):
                raise ValueError(f"Item #{idx} em 'traducoes' deve ser um objeto JSON.")
            uid = str(item.get("uid") or "").strip()
            campo = str(item.get("campo") or "").strip()
            texto = str(item.get("texto") or "")
            origem = str(item.get("origem") or "ia").strip().lower()

            if not texto.strip():
                raise ValueError(
                    f"Campo 'texto' não pode ser vazio no item #{idx} ({uid!r}, {campo!r})."
                )
            if origem not in ORIGENS_TRADUCAO:
                raise ValueError(
                    f"Valor inválido em 'origem' no item #{idx}: '{origem}'. Use 'ia' ou 'humano'."
                )
            campo_orig = mapa_campos.get((uid, campo))
            if campo_orig is None:
                raise ValueError(
                    f"Par UID/campo inexistente na matriz traduzível atual: ({uid!r}, {campo!r})."
                )
            try:
                validar_integridade_markdown(campo_orig.texto_original, texto)
            except ErroValidacaoTraducao as exc:
                raise ValueError(str(exc)) from exc

            itens_validados.append(
                {
                    "uid": uid,
                    "campo": campo,
                    "texto": texto,
                    "hash_origem": campo_orig.hash_origem,
                    "origem": origem,
                }
            )

        cmd = ComandoSalvarLoteTraducoes(
            model=model,
            idioma=idioma,
            itens=itens_validados,
        )
        _executar_no_historico(historico, cmd)

        relatorio_pos = diagnosticar_traducoes_croqui(
            model.obter_croqui_readonly(),
            traducoes_em_memoria=model.obter_traducoes_em_memoria(),
        )
        return {
            "status": "ok",
            "idioma": idioma,
            "total_salvas": len(itens_validados),
            "resumo_atualizado": {
                "total_campos": relatorio_pos.total_campos,
                "total_esperado": relatorio_pos.total_esperado,
                "atualizados": relatorio_pos.atualizados,
                "desatualizados": relatorio_pos.desatualizados,
                "faltando": relatorio_pos.faltando,
            },
        }

    servidor.registrar_ferramenta(
        nome="aresta_listar_traducoes_pendentes",
        descricao=(
            "Lista em memória (sem I/O de disco) os campos traduzíveis faltando ou desatualizados "
            "nos 8 idiomas-alvo do croqui aberto, incluindo traducao_anterior e origem_anterior."
        ),
        esquema_entrada={
            "type": "object",
            "properties": {
                "idioma": {
                    "type": "string",
                    "description": "Tag BCP 47 opcional de um dos idiomas-alvo para filtrar (ex.: 'en', 'pt-BR', 'ja', 'ar').",
                },
                "status": {
                    "type": "string",
                    "description": (
                        "Filtro de status: 'pendentes' (padrão), 'faltando', 'desatualizada', "
                        "'ia', 'humano' ou 'todos'."
                    ),
                },
                "uid": {
                    "type": "string",
                    "description": "UID opcional da entidade para filtrar apenas os campos daquele item.",
                },
                "campo": {
                    "type": "string",
                    "description": "Nome opcional do campo traduzível para filtrar (ex.: 'resumo', 'descricao', 'paginas.regras.conteudo').",
                },
                "limite": {
                    "type": "integer",
                    "description": "Limite máximo opcional de itens retornados.",
                },
            },
        },
        manipulador=_listar_traducoes_pendentes,
    )

    servidor.registrar_ferramenta(
        nome="aresta_salvar_traducoes_croqui",
        descricao=(
            "Valida atomicamente (idioma, UID/campo, origem e integridade Markdown) e salva em lote "
            "traduções de um idioma-alvo no buffer transacional via ComandoSalvarLoteTraducoes "
            "(com suporte a Undo/Redo e GerenciadorDiario)."
        ),
        esquema_entrada={
            "type": "object",
            "properties": {
                "idioma": {
                    "type": "string",
                    "description": "Tag BCP 47 de um dos idiomas-alvo do croqui (ex.: 'en', 'pt-BR', 'ja', 'ar').",
                },
                "traducoes": {
                    "type": "array",
                    "description": "Lista não vazia de traduções {uid, campo, texto, origem?}.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "uid": {"type": "string"},
                            "campo": {"type": "string"},
                            "texto": {"type": "string"},
                            "origem": {"type": "string", "enum": ["ia", "humano"]},
                        },
                        "required": ["uid", "campo", "texto"],
                    },
                },
            },
            "required": ["idioma", "traducoes"],
        },
        manipulador=_salvar_traducoes_croqui,
    )
