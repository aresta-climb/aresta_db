# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Migração 0009: Converte `Croqui.paginas` para o formato simétrico `SecaoPaginas` (serving v4).

Promove `paginas.capa` para `paginas.explorar.conteudo`, promove seções unitárias (1 item)
de `paginas.regras` e `paginas.comunidade` para `conteudo` base da respectiva seção,
e preserva as demais listas em `subpaginas` sem alterar os arquivos Markdown em disco.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from editor.core.serializacao_util import (
    carregar_yaml,
    escrever_texto_se_modificado,
    serializar_yaml,
)

AFETA_VERSAO_SERVING: bool = False
MIGRATION_ID: int = 9

_SECOES_COM_PROMOCAO_UNITARIA: frozenset[str] = frozenset({"regras", "comunidade"})

_ORDEM_CHAVES_RAIZ: tuple[str, ...] = (
    "uid",
    "id",
    "nome",
    "cidade",
    "estado",
    "resumo",
    "localizacao",
    "url_google_maps",
    "caminho_thumbnail",
    "creditos",
    "publicar_croqui",
    "paginas",
    "mapas_gerais",
    "mapa_navegacao",
    "setores_ou_grupos",
    "nome_associacao",
    "url_filiacao_associacao",
    "chave_pix_manutencao",
    "patrocinadores",
    "revisado_manualmente",
    "revisado_bounding_circle",
    "status_desenho_extraivel",
    "malha_estrada",
    "curadoria_betas",
    "ultima_migracao",
)


def _normalizar_secao_paginas(
    nome_secao: str,
    valor_raw: Any,
    capa_explorar: dict[str, Any] | None,
) -> dict[str, Any]:
    """Converte uma seção do formato 0008 (lista) ou 0009 (dict SecaoPaginas) para SecaoPaginas."""
    conteudo: dict[str, Any] | None = None
    subpaginas: list[dict[str, Any]] = []

    if isinstance(valor_raw, dict):
        conteudo_raw = valor_raw.get("conteudo")
        if isinstance(conteudo_raw, dict) and conteudo_raw:
            conteudo = dict(conteudo_raw)
        subpaginas = [dict(p) for p in (valor_raw.get("subpaginas") or []) if isinstance(p, dict)]
    elif isinstance(valor_raw, list):
        itens = [dict(p) for p in valor_raw if isinstance(p, dict)]
        if (
            nome_secao in _SECOES_COM_PROMOCAO_UNITARIA
            and len(itens) == 1
            and isinstance(itens[0].get("conteudo"), dict)
            and bool(itens[0]["conteudo"])
        ):
            conteudo = dict(itens[0]["conteudo"])
        else:
            subpaginas = itens

    if nome_secao == "explorar" and conteudo is None and capa_explorar:
        conteudo = dict(capa_explorar)

    secao_final: dict[str, Any] = {}
    if conteudo:
        secao_final["conteudo"] = conteudo
    if subpaginas:
        secao_final["subpaginas"] = subpaginas
    return secao_final


def transformar_dados_croqui(croqui_data: dict[str, Any]) -> dict[str, Any]:
    """Converte `paginas` no formato 0008 para `SecaoPaginas` de forma idempotente."""
    dados = dict(croqui_data)
    paginas_raw = dados.get("paginas")

    paginas_final: dict[str, Any] = {}
    if isinstance(paginas_raw, dict):
        capa_raw = paginas_raw.get("capa")
        capa_explorar = dict(capa_raw) if isinstance(capa_raw, dict) and capa_raw else None
        for nome_secao in ("regras", "explorar", "comunidade"):
            secao_convertida = _normalizar_secao_paginas(
                nome_secao,
                paginas_raw.get(nome_secao),
                capa_explorar,
            )
            if secao_convertida:
                paginas_final[nome_secao] = secao_convertida

    if paginas_final:
        dados["paginas"] = paginas_final
    else:
        dados.pop("paginas", None)

    dados["ultima_migracao"] = MIGRATION_ID

    ordenado: dict[str, Any] = {}
    for chave in _ORDEM_CHAVES_RAIZ:
        if chave in dados:
            ordenado[chave] = dados[chave]
    for chave_extra, valor_extra in dados.items():
        if chave_extra not in ordenado:
            ordenado[chave_extra] = valor_extra
    return ordenado


def migrar(pico_path: Path) -> None:
    """Ponto de entrada da migração 0009 invocado pelo motor sequencial de migrações."""
    croqui_yaml_path = pico_path / "croqui.yaml"
    if not croqui_yaml_path.is_file():
        return

    croqui_data: dict[str, Any] = carregar_yaml(croqui_yaml_path.read_text(encoding="utf-8")) or {}
    migrado = transformar_dados_croqui(croqui_data)

    escrever_texto_se_modificado(
        croqui_yaml_path,
        serializar_yaml(migrado, incluir_cabecalho_spdx=True),
    )
