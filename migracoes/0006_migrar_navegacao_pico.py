# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Migração 0006: Migra coordenadas e trilhas legadas de Setor/Grupo para Pico.mapa_navegacao.

Deduplica estacionamentos em EstacionamentoPico, cria PontoDestinoEscalada vinculado por
alvo_uid, converte trilhas e marcos legados e remove as chaves antigas dos arquivos .md/.yaml.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from editor.core.serializacao_util import (
    carregar_yaml,
    escrever_texto_se_modificado,
    serializar_yaml,
)
from scripts.markdown_frontmatter_lib import parse_md_com_frontmatter, salvar_md_com_frontmatter

AFETA_VERSAO_SERVING: bool = False
MIGRATION_ID: int = 6

_CHAVES_LEGADAS = ("localizacao_estacionamento", "localizacao_escalada", "trilhas")


def normalizar_coordenada_e7(coord: Any) -> tuple[int, int] | None:
    """Converte um dicionário `{latitude, longitude}` (float graus ou int E7) para `(lat_e7, lon_e7)`."""
    if not isinstance(coord, dict):
        return None
    lat_raw = coord.get("latitude")
    lon_raw = coord.get("longitude")
    if not isinstance(lat_raw, int | float) or not isinstance(lon_raw, int | float):
        return None
    lat_e7 = round(lat_raw * 10_000_000) if abs(lat_raw) <= 180 else int(lat_raw)
    lon_e7 = round(lon_raw * 10_000_000) if abs(lon_raw) <= 180 else int(lon_raw)
    if lat_e7 == 0 and lon_e7 == 0:
        return None
    return lat_e7, lon_e7


def _extrair_entidade(
    dados_entidade: dict[str, Any],
    estacionamentos: list[dict[str, Any]],
    coords_est_vistos: set[tuple[int, int]],
    destinos: list[dict[str, Any]],
    alvos_vistos: set[str],
    trechos: list[dict[str, Any]],
    marcos: list[dict[str, Any]],
) -> bool:
    """Extrai dados legados de navegação de um dicionário de Setor ou Grupo e remove as chaves antigas."""
    alterou = False

    if "localizacao_estacionamento" in dados_entidade:
        coord_est = normalizar_coordenada_e7(dados_entidade.pop("localizacao_estacionamento"))
        alterou = True
        if coord_est is not None and coord_est not in coords_est_vistos:
            coords_est_vistos.add(coord_est)
            indice = len(estacionamentos) + 1
            nome_est = (
                "Estacionamento Principal" if indice == 1 else f"Estacionamento {indice}"
            )
            estacionamentos.append(
                {
                    "nome": nome_est,
                    "localizacao": {"latitude": coord_est[0], "longitude": coord_est[1]},
                }
            )

    if "localizacao_escalada" in dados_entidade:
        coord_esc = normalizar_coordenada_e7(dados_entidade.pop("localizacao_escalada"))
        alterou = True
        uid_alvo = str(dados_entidade.get("uid") or "").strip()
        if coord_esc is not None and uid_alvo and uid_alvo not in alvos_vistos:
            alvos_vistos.add(uid_alvo)
            destinos.append(
                {
                    "alvo_uid": uid_alvo,
                    "localizacao": {"latitude": coord_esc[0], "longitude": coord_esc[1]},
                }
            )

    if "trilhas" in dados_entidade:
        trilhas_legadas = dados_entidade.pop("trilhas")
        alterou = True
        if isinstance(trilhas_legadas, list):
            for trilha in trilhas_legadas:
                if not isinstance(trilha, dict):
                    continue
                pontos_validos: list[dict[str, int]] = []
                pontos_raw = trilha.get("pontos")
                if isinstance(pontos_raw, list):
                    for idx_pt, pt in enumerate(pontos_raw):
                        if not isinstance(pt, dict):
                            continue
                        coord_pt = normalizar_coordenada_e7(pt.get("localizacao"))
                        if coord_pt is None:
                            continue
                        pontos_validos.append(
                            {"latitude": coord_pt[0], "longitude": coord_pt[1]}
                        )
                        titulo_pt = str(pt.get("nome") or "").strip()
                        desc_pt = str(pt.get("descricao") or "").strip()
                        eh_intermediario_ou_unico = len(pontos_raw) == 1 or (
                            0 < idx_pt < len(pontos_raw) - 1
                        )
                        if eh_intermediario_ou_unico and (titulo_pt or desc_pt):
                            marco: dict[str, Any] = {
                                "localizacao": {
                                    "latitude": coord_pt[0],
                                    "longitude": coord_pt[1],
                                },
                                "tipo": "ORIENTACAO_BIFURCACAO",
                            }
                            if titulo_pt:
                                marco["titulo"] = titulo_pt
                            if desc_pt:
                                marco["descricao"] = desc_pt
                            marcos.append(marco)

                if len(pontos_validos) >= 2:
                    trecho: dict[str, Any] = {
                        "modalidade": "TRILHA_FACIL",
                        "pontos": pontos_validos,
                    }
                    nome_trilha = str(trilha.get("nome") or "").strip()
                    if nome_trilha:
                        trecho["nome"] = nome_trilha
                    trechos.append(trecho)

    return alterou


def migrar(pico_path: Path) -> None:
    """Ponto de entrada da migração 0006 invocado pelo motor sequencial de migrações."""
    croqui_yaml_path = pico_path / "croqui.yaml"
    if not croqui_yaml_path.is_file():
        return

    croqui_data: dict[str, Any] = carregar_yaml(croqui_yaml_path.read_text(encoding="utf-8")) or {}
    arquivos_md: dict[str, tuple[dict[str, Any], str]] = {}
    mds_modificados: set[str] = set()

    for md_file in sorted(pico_path.glob("*.md")):
        fm, corpo = parse_md_com_frontmatter(md_file)
        if fm is not None:
            arquivos_md[md_file.name] = (fm, corpo)

    picos = croqui_data.get("picos", [])
    croqui_modificado = False

    for idx_pico, pico in enumerate(picos):
        nome_arq_padrao = (
            "mapa_navegacao.yaml" if idx_pico == 0 else f"mapa_navegacao_{idx_pico + 1}.yaml"
        )
        ref_existente = pico.get("mapa_navegacao")
        nome_arq_nav = (
            str(ref_existente["caminho"])
            if isinstance(ref_existente, dict) and ref_existente.get("caminho")
            else nome_arq_padrao
        )
        caminho_nav = pico_path / nome_arq_nav
        mapa_previo: dict[str, Any] = (
            carregar_yaml(caminho_nav.read_text(encoding="utf-8")) or {}
            if caminho_nav.is_file()
            else {}
        )

        estacionamentos: list[dict[str, Any]] = list(mapa_previo.get("estacionamentos", []))
        coords_est_vistos: set[tuple[int, int]] = {
            c
            for e in estacionamentos
            if (c := normalizar_coordenada_e7(e.get("localizacao"))) is not None
        }
        destinos: list[dict[str, Any]] = list(mapa_previo.get("destinos", []))
        alvos_vistos: set[str] = {
            str(d["alvo_uid"]) for d in destinos if d.get("alvo_uid")
        }
        trechos: list[dict[str, Any]] = list(mapa_previo.get("trechos", []))
        marcos: list[dict[str, Any]] = list(mapa_previo.get("marcos", []))

        def _processar_bloco_arquivo(bloco: dict[str, Any], eh_grupo: bool) -> None:
            nonlocal croqui_modificado
            if "caminho" in bloco and bloco["caminho"] in arquivos_md:
                nome_md = str(bloco["caminho"])
                fm_md, _ = arquivos_md[nome_md]
                if _extrair_entidade(
                    fm_md,
                    estacionamentos,
                    coords_est_vistos,
                    destinos,
                    alvos_vistos,
                    trechos,
                    marcos,
                ):
                    mds_modificados.add(nome_md)
                if eh_grupo:
                    for sub in fm_md.get("setores", []):
                        _processar_bloco_arquivo(sub, False)
            elif isinstance(bloco.get("conteudo"), dict):
                conteudo_inline = bloco["conteudo"]
                if _extrair_entidade(
                    conteudo_inline,
                    estacionamentos,
                    coords_est_vistos,
                    destinos,
                    alvos_vistos,
                    trechos,
                    marcos,
                ):
                    croqui_modificado = True
                if eh_grupo:
                    for sub in conteudo_inline.get("setores", []):
                        _processar_bloco_arquivo(sub, False)

        for sg in pico.get("setores_ou_grupos", []):
            if "setor" in sg:
                _processar_bloco_arquivo(sg["setor"], False)
            elif "grupo" in sg:
                _processar_bloco_arquivo(sg["grupo"], True)

        possui_dados_nav = bool(estacionamentos or destinos or trechos or marcos)
        if possui_dados_nav:
            mapa_consolidado = dict(mapa_previo)
            if trechos:
                mapa_consolidado["trechos"] = trechos
            if estacionamentos:
                mapa_consolidado["estacionamentos"] = estacionamentos
            if destinos:
                mapa_consolidado["destinos"] = destinos
            if marcos:
                mapa_consolidado["marcos"] = marcos

            escrever_texto_se_modificado(
                caminho_nav,
                serializar_yaml(mapa_consolidado, incluir_cabecalho_spdx=True),
            )
            if pico.get("mapa_navegacao") != {"caminho": nome_arq_nav}:
                pico["mapa_navegacao"] = {"caminho": nome_arq_nav}
                croqui_modificado = True

    # Garante limpeza de eventuais arquivos .md órfãos na mesma pasta que ainda tenham chaves legadas
    for nome_md, (fm_md, _) in arquivos_md.items():
        for chave in _CHAVES_LEGADAS:
            if chave in fm_md:
                fm_md.pop(chave, None)
                mds_modificados.add(nome_md)

    for nome_md in sorted(mds_modificados):
        fm_md, corpo_md = arquivos_md[nome_md]
        salvar_md_com_frontmatter(pico_path / nome_md, fm_md, corpo_md)

    if croqui_modificado:
        escrever_texto_se_modificado(
            croqui_yaml_path,
            serializar_yaml(croqui_data, incluir_cabecalho_spdx=True),
        )
