# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Migração 0008: Converte Croqui.botoes na estrutura tipada Croqui.paginas (serving v4).

Classifica deterministicamente cada botão legado em paginas.capa, paginas.regras,
paginas.explorar ou paginas.comunidade, preservando os UIDs NanoID permanentes e
os caminhos dos arquivos Markdown.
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
MIGRATION_ID: int = 8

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

_PALAVRAS_REGRAS: tuple[str, ...] = (
    "regra",
    "ética",
    "etica",
    "conduta",
    "aviso",
    "advertência",
    "advertencia",
    "segurança",
    "seguranca",
    "mínimo impacto",
    "minimo impacto",
    "preservação",
    "preservacao",
    "orientações",
    "orientacoes",
    "recomendações",
    "recomendacoes",
    "responsabilidade",
    "observações importantes",
    "observacoes importantes",
)

_PALAVRAS_COMUNIDADE: tuple[str, ...] = (
    "crédito",
    "credito",
    "agradecimento",
    "parceir",
    "parceri",
    "patrocinador",
    "apoio",
    "apoiador",
    "contato",
    "comunidade",
    "associação",
    "associacao",
    "comércio",
    "comercio",
    "hospedagem",
    "onde ficar",
    "pousada",
    "autor",
    "ficha técnica",
    "ficha tecnica",
    "manutenção",
    "manutencao",
    "telefones",
    "referência",
    "referencia",
    "fontes",
    "artista",
)


def classificar_destino_botao(texto: str, caminho: str = "") -> str:
    """Retorna a seção de destino ('capa', 'regras', 'comunidade' ou 'explorar')."""
    t = texto.lower().strip()
    c = caminho.lower().strip()

    if c == "capa.md" or ("capa" in t and "contra" not in t):
        return "capa"
    if any(palavra in t for palavra in _PALAVRAS_REGRAS):
        return "regras"
    if any(palavra in t for palavra in _PALAVRAS_COMUNIDADE):
        return "comunidade"
    return "explorar"


def transformar_dados_croqui(croqui_data: dict[str, Any]) -> dict[str, Any]:
    """Converte a chave legada `botoes` em `paginas` (`PaginasCroqui`) de forma idempotente."""
    dados = dict(croqui_data)
    botoes = dados.pop("botoes", None)

    paginas_existentes = dados.get("paginas")
    paginas_base = dict(paginas_existentes) if isinstance(paginas_existentes, dict) else {}

    capa: dict[str, Any] | None = (
        dict(paginas_base["capa"]) if isinstance(paginas_base.get("capa"), dict) else None
    )
    secoes: dict[str, list[dict[str, Any]]] = {
        "regras": list(paginas_base.get("regras") or []),
        "explorar": list(paginas_base.get("explorar") or []),
        "comunidade": list(paginas_base.get("comunidade") or []),
    }

    if isinstance(botoes, list):
        for item in botoes:
            if not isinstance(item, dict):
                continue
            titulo = str(item.get("texto") or "").strip()
            destino = item.get("destino")
            secao_textual = (
                dict(destino["secao_textual"])
                if isinstance(destino, dict) and isinstance(destino.get("secao_textual"), dict)
                else {}
            )
            caminho = str(secao_textual.get("caminho") or "")
            categoria = classificar_destino_botao(titulo, caminho)

            if categoria == "capa" and capa is None and secao_textual:
                capa = secao_textual
                continue

            secao_alvo = "explorar" if categoria == "capa" else categoria
            uid_pagina = str(item.get("uid") or "").strip() or gerar_uid()
            pagina: dict[str, Any] = {
                "uid": uid_pagina,
                "titulo": titulo,
            }
            if secao_textual:
                pagina["conteudo"] = secao_textual
            secoes[secao_alvo].append(pagina)

    paginas_final: dict[str, Any] = {}
    if capa:
        paginas_final["capa"] = capa
    for nome_secao in ("regras", "explorar", "comunidade"):
        if secoes[nome_secao]:
            paginas_final[nome_secao] = secoes[nome_secao]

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
    """Ponto de entrada da migração 0008 invocado pelo motor sequencial de migrações."""
    croqui_yaml_path = pico_path / "croqui.yaml"
    if not croqui_yaml_path.is_file():
        return

    croqui_data: dict[str, Any] = carregar_yaml(croqui_yaml_path.read_text(encoding="utf-8")) or {}
    migrado = transformar_dados_croqui(croqui_data)

    escrever_texto_se_modificado(
        croqui_yaml_path,
        serializar_yaml(migrado, incluir_cabecalho_spdx=True),
    )
