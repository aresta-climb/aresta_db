# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Migração 0007: Unifica os campos de Pico diretamente na raiz de Croqui (mantendo serving v4).

Promove os metadados, mapas, navegação, malha rodoviária e setores_ou_grupos de picos[0]
para a raiz de croqui.yaml, converte Croqui.descricao em resumo e extrai Pico.descricao
relevante para um botão Markdown dedicado ("Sobre o Local").
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from editor.core.serializacao_util import (
    carregar_yaml,
    escrever_texto_se_modificado,
    serializar_yaml,
)
from scripts.gerenciar_uids_lib import gerar_uid

AFETA_VERSAO_SERVING: bool = False
MIGRATION_ID: int = 7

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
    "botoes",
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

_CAMPOS_PROMOVIDOS_DO_PICO: tuple[str, ...] = (
    "cidade",
    "estado",
    "localizacao",
    "url_google_maps",
    "nome_associacao",
    "url_filiacao_associacao",
    "chave_pix_manutencao",
    "patrocinadores",
    "mapas_gerais",
    "mapa_navegacao",
    "malha_estrada",
    "setores_ou_grupos",
)


def _escolher_nome_arquivo_sobre(arquivos_existentes: set[str]) -> str:
    """Retorna 'sobre_o_local.md' ou 'sobre_o_local_<n>.md' sem colidir com arquivos existentes."""
    existentes_lower = {a.lower() for a in arquivos_existentes}
    candidato = "sobre_o_local.md"
    indice = 2
    while candidato.lower() in existentes_lower:
        candidato = f"sobre_o_local_{indice}.md"
        indice += 1
    return candidato


def transformar_dados_croqui(
    croqui_data: dict[str, Any],
    arquivos_existentes: set[str],
) -> tuple[dict[str, Any], tuple[str, str] | None]:
    """
    Transforma o dicionário de `croqui.yaml` achatando `picos[0]` na raiz.

    Retorna `(dados_migrados, (nome_arquivo_md, conteudo_md) | None)`.
    """
    dados = dict(croqui_data)
    picos = dados.pop("picos", None)
    primeiro_pico: dict[str, Any] = (
        dict(picos[0]) if isinstance(picos, list) and picos and isinstance(picos[0], dict) else {}
    )

    nome_croqui = str(dados.get("nome") or "").strip()
    nome_pico = str(primeiro_pico.get("nome") or "").strip()
    if not nome_croqui and nome_pico:
        dados["nome"] = nome_pico

    desc_croqui_legada = str(dados.pop("descricao", "") or "").strip()
    resumo_atual = str(dados.get("resumo") or "").strip() or desc_croqui_legada
    desc_pico = str(primeiro_pico.get("descricao") or "").strip()

    novo_arquivo_md: tuple[str, str] | None = None
    if desc_pico and desc_pico != resumo_atual:
        eh_paragrafo_curto_simples = (
            "\n" not in desc_pico and len(desc_pico) <= 240 and not desc_pico.startswith(("#", "!"))
        )
        if not resumo_atual and eh_paragrafo_curto_simples:
            resumo_atual = desc_pico
        elif len(desc_pico) >= 45 or "\n" in desc_pico or desc_pico.startswith(("#", "!")):
            nome_md = _escolher_nome_arquivo_sobre(arquivos_existentes)
            texto_md = (
                "---\n"
                "# SPDX-License-Identifier: ODbL-1.0\n"
                "# Copyright (C) 2026 Aresta Climb Contributors\n"
                "---\n\n"
                f"{desc_pico}\n"
            )
            novo_arquivo_md = (nome_md, texto_md)
            botoes = list(dados.get("botoes") or [])
            botoes.append(
                {
                    "uid": gerar_uid(),
                    "texto": "Sobre o Local",
                    "destino": {"secao_textual": {"caminho": nome_md}},
                }
            )
            dados["botoes"] = botoes

    if resumo_atual:
        dados["resumo"] = resumo_atual

    for campo in _CAMPOS_PROMOVIDOS_DO_PICO:
        if (
            campo not in dados
            and campo in primeiro_pico
            and primeiro_pico[campo] not in (None, "", [])
        ):
            dados[campo] = primeiro_pico[campo]

    dados["ultima_migracao"] = MIGRATION_ID

    ordenado: dict[str, Any] = {}
    for chave in _ORDEM_CHAVES_RAIZ:
        if chave in dados:
            ordenado[chave] = dados[chave]
    for chave_extra, valor_extra in dados.items():
        if chave_extra not in ordenado:
            ordenado[chave_extra] = valor_extra

    return ordenado, novo_arquivo_md


def migrar(pico_path: Path) -> None:
    """Ponto de entrada da migração 0007 invocado pelo motor sequencial de migrações."""
    croqui_yaml_path = pico_path / "croqui.yaml"
    if not croqui_yaml_path.is_file():
        return

    croqui_data: dict[str, Any] = carregar_yaml(croqui_yaml_path.read_text(encoding="utf-8")) or {}
    arquivos_existentes = {p.name for p in pico_path.iterdir() if p.is_file()}
    migrado, novo_md = transformar_dados_croqui(croqui_data, arquivos_existentes)

    if novo_md is not None:
        nome_md, conteudo_md = novo_md
        escrever_texto_se_modificado(pico_path / nome_md, conteudo_md)

    escrever_texto_se_modificado(
        croqui_yaml_path,
        serializar_yaml(migrado, incluir_cabecalho_spdx=True),
    )
