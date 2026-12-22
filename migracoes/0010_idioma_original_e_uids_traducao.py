# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Migração 0010: Preenche `idioma_original` em BCP 47 (`pt-BR`) e gera `uid` permanente nas 4 entidades de tradução.

Implementa a migração prevista na PEA-0023 (Seção 4.1 do Anexo Técnico), sem alterar a
versão de serving (`v4`, wire-compatible):
- Preenche `idioma_original: pt-BR` em `croqui.yaml` quando ausente, vazio ou legado (`pt`),
  preservando outras tags BCP 47 válidas normalizadas;
- Atribui `uid` NanoID 14c Base62 único no escopo do croqui (como primeira chave) para
  todo `Patrocinador`, `Estacionamento`, `TrechoNavegacao` e `MarcoNavegacao` sem `uid` válido;
- Atualiza `ultima_migracao: 10` de forma estritamente idempotente.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from editor.core.serializacao_util import (
    carregar_yaml,
    escrever_texto_se_modificado,
    serializar_yaml,
)
from editor.core.traducoes_croqui import IDIOMA_ORIGINAL_PADRAO, normalizar_tag_bcp47
from scripts.gerenciar_uids_lib import (
    _inserir_ou_mover_para_posicao,
    gerar_uid_unico,
    validar_uid,
)

AFETA_VERSAO_SERVING: bool = False
MIGRATION_ID: int = 10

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
    "idioma_original",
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


def _coletar_uids_recursivo(obj: Any, destino: set[str]) -> None:
    """Coleta todos os valores de `uid` válidos presentes em uma árvore YAML/dict."""
    if isinstance(obj, dict):
        uid = obj.get("uid")
        if validar_uid(uid):
            destino.add(str(uid))
        for valor in obj.values():
            _coletar_uids_recursivo(valor, destino)
    elif isinstance(obj, list):
        for item in obj:
            _coletar_uids_recursivo(item, destino)


def _garantir_uid_lista_entidades(lista: Any, uids_existentes: set[str]) -> bool:
    """Garante `uid` válido como primeira chave em cada dicionário da coleção informada."""
    if not isinstance(lista, list):
        return False
    modificado = False
    for item in (el for el in lista if isinstance(el, dict)):
        uid_atual = item.get("uid")
        if not validar_uid(uid_atual):
            uid_final = gerar_uid_unico(uids_existentes)
            _inserir_ou_mover_para_posicao(item, "uid", uid_final, 0)
            modificado = True
        elif list(item.keys())[0] != "uid":
            _inserir_ou_mover_para_posicao(item, "uid", str(uid_atual), 0)
            modificado = True
    return modificado


def migrar_dados_mapa_navegacao(nav_data: dict[str, Any], uids_existentes: set[str]) -> bool:
    """Garante UIDs em `estacionamentos`, `trechos` e `marcos` de um `MapaNavegacao`."""
    alterou = False
    for colecao in ("estacionamentos", "trechos", "marcos"):
        if _garantir_uid_lista_entidades(nav_data.get(colecao), uids_existentes):
            alterou = True
    return alterou


def transformar_dados_croqui(
    croqui_data: dict[str, Any],
    uids_existentes: set[str],
) -> dict[str, Any]:
    """Aplica a migração 0010 sobre os dados de `croqui.yaml` de forma idempotente."""
    dados = dict(croqui_data)

    idioma_bruto = str(dados.get("idioma_original") or "").strip()
    idioma_norm = normalizar_tag_bcp47(idioma_bruto)
    if not idioma_norm or idioma_norm == "pt":
        dados["idioma_original"] = IDIOMA_ORIGINAL_PADRAO
    else:
        dados["idioma_original"] = idioma_norm

    _garantir_uid_lista_entidades(dados.get("patrocinadores"), uids_existentes)

    mapa_nav = dados.get("mapa_navegacao")
    if isinstance(mapa_nav, dict) and isinstance(mapa_nav.get("conteudo"), dict):
        migrar_dados_mapa_navegacao(mapa_nav["conteudo"], uids_existentes)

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
    """Ponto de entrada da migração 0010 invocado pelo motor sequencial de migrações."""
    croqui_yaml_path = pico_path / "croqui.yaml"
    if not croqui_yaml_path.is_file():
        return

    croqui_data: dict[str, Any] = carregar_yaml(croqui_yaml_path.read_text(encoding="utf-8")) or {}
    uids_existentes: set[str] = set()
    _coletar_uids_recursivo(croqui_data, uids_existentes)

    nav_path: Path | None = None
    nav_data: dict[str, Any] | None = None
    mapa_nav = croqui_data.get("mapa_navegacao")
    if isinstance(mapa_nav, dict) and isinstance(mapa_nav.get("caminho"), str):
        candidato = pico_path / mapa_nav["caminho"].strip()
        if candidato.is_file():
            nav_path = candidato
            lido = carregar_yaml(candidato.read_text(encoding="utf-8"))
            if isinstance(lido, dict):
                nav_data = lido
                _coletar_uids_recursivo(nav_data, uids_existentes)

    migrado = transformar_dados_croqui(croqui_data, uids_existentes)
    escrever_texto_se_modificado(
        croqui_yaml_path,
        serializar_yaml(migrado, incluir_cabecalho_spdx=True),
    )

    if nav_path is not None and nav_data is not None:
        if migrar_dados_mapa_navegacao(nav_data, uids_existentes):
            escrever_texto_se_modificado(
                nav_path,
                serializar_yaml(nav_data, incluir_cabecalho_spdx=True),
            )
