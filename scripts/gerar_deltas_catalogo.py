# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Utilitário para cálculo e extração de deltas SQL do catálogo para o Cloudflare D1.

Compara duas versões do catálogo SQLite (versão anterior vs. versão nova gerada)
utilizando operações de conjunto nativas do SQLite (EXCEPT), produzindo o changeset
de inserções/atualizações (upserts) e deleções (deletes) em formato JSON para a tabela
deltas_catalogo no Cloudflare D1.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from aresta_api.openapi.generated.python.catalogo import (
    DeletesSyncCatalogo,
    UpsertsSyncCatalogo,
)
from scripts.gerar_catalogo_sqlite_lib import obter_versao_catalogo


def calcular_deltas_catalogo(
    caminho_anterior: Path | str | None,
    caminho_novo: Path | str,
) -> dict[str, Any]:
    """
    Compara o banco SQLite novo com o banco anterior e calcula os deltas de croquis e entidades.

    Retorna:
        dict: Estrutura contendo:
            {
                "versao_hash": str,
                "croquis": {"upserts": [...], "deletes": [...]},
                "entidades": {"upserts": [...], "deletes": [...]},
            }
    """
    novo_path = Path(caminho_novo)
    versao_hash = obter_versao_catalogo(novo_path)
    con_novo = sqlite3.connect(str(novo_path))
    con_novo.row_factory = sqlite3.Row
    cur = con_novo.cursor()

    resultado: dict[str, Any] = {
        "versao_hash": versao_hash,
        "croquis": {"upserts": [], "deletes": []},
        "entidades": {"upserts": [], "deletes": []},
        "nos_estrada": {"upserts": [], "deletes": []},
        "distancias_estrada": {"upserts": [], "deletes": []},
    }

    try:
        # Se não há banco anterior, todos os registros do novo são upserts
        if caminho_anterior is None or not Path(caminho_anterior).exists():
            cur.execute(
                "SELECT croqui_uid, id_slug, nome, cidade, estado, latitude_e7, longitude_e7, url_google_maps "
                "FROM catalogo_croquis ORDER BY croqui_uid"
            )
            resultado["croquis"]["upserts"] = [dict(row) for row in cur.fetchall()]

            cur.execute(
                "SELECT uid, tipo, croqui_uid, nome, escalada_grau, escalada_tipo, setor_uid, grupo_uid "
                "FROM catalogo_aresta ORDER BY uid"
            )
            resultado["entidades"]["upserts"] = [dict(row) for row in cur.fetchall()]

            cur.execute(
                "SELECT no_osm_id, latitude_e7, longitude_e7 "
                "FROM catalogo_nos_estrada ORDER BY no_osm_id"
            )
            resultado["nos_estrada"]["upserts"] = [dict(row) for row in cur.fetchall()]

            cur.execute(
                "SELECT croqui_uid, no_osm_id, distancia_metros, na_borda, duracao_minutos "
                "FROM catalogo_distancias_estrada ORDER BY croqui_uid, no_osm_id"
            )
            resultado["distancias_estrada"]["upserts"] = [dict(row) for row in cur.fetchall()]

            return resultado

        # Anexa o banco anterior
        ant_path = Path(caminho_anterior)
        cur.execute("ATTACH DATABASE ? AS anterior", (str(ant_path),))

        colunas_ant_croquis = {
            row["name"]
            for row in cur.execute("PRAGMA anterior.table_info(catalogo_croquis)").fetchall()
        }
        proj_lat_ant = (
            "latitude_e7" if "latitude_e7" in colunas_ant_croquis else "NULL AS latitude_e7"
        )
        proj_lon_ant = (
            "longitude_e7" if "longitude_e7" in colunas_ant_croquis else "NULL AS longitude_e7"
        )
        proj_url_ant = (
            "url_google_maps"
            if "url_google_maps" in colunas_ant_croquis
            else "NULL AS url_google_maps"
        )

        # 1. Croquis: Upserts (novos ou modificados)
        cur.execute(
            f"""
            SELECT croqui_uid, id_slug, nome, cidade, estado, latitude_e7, longitude_e7, url_google_maps
            FROM catalogo_croquis
            EXCEPT
            SELECT croqui_uid, id_slug, nome, cidade, estado, {proj_lat_ant}, {proj_lon_ant}, {proj_url_ant}
            FROM anterior.catalogo_croquis
            ORDER BY croqui_uid
            """
        )
        resultado["croquis"]["upserts"] = [dict(row) for row in cur.fetchall()]

        # 2. Croquis: Deletes (presentes no anterior mas não no novo)
        cur.execute(
            """
            SELECT croqui_uid FROM anterior.catalogo_croquis
            EXCEPT
            SELECT croqui_uid FROM catalogo_croquis
            ORDER BY croqui_uid
            """
        )
        resultado["croquis"]["deletes"] = [row["croqui_uid"] for row in cur.fetchall()]

        # 3. Entidades Aresta: Upserts (novas ou modificadas)
        cur.execute(
            """
            SELECT uid, tipo, croqui_uid, nome, escalada_grau, escalada_tipo, setor_uid, grupo_uid FROM catalogo_aresta
            EXCEPT
            SELECT uid, tipo, croqui_uid, nome, escalada_grau, escalada_tipo, setor_uid, grupo_uid FROM anterior.catalogo_aresta
            ORDER BY uid
            """
        )
        resultado["entidades"]["upserts"] = [dict(row) for row in cur.fetchall()]

        # 4. Entidades Aresta: Deletes (presentes no anterior mas não no novo)
        cur.execute(
            """
            SELECT uid FROM anterior.catalogo_aresta
            EXCEPT
            SELECT uid FROM catalogo_aresta
            ORDER BY uid
            """
        )
        resultado["entidades"]["deletes"] = [row["uid"] for row in cur.fetchall()]

        # 5. Nós de Estrada: Upserts e Deletes
        cur.execute(
            """
            SELECT no_osm_id, latitude_e7, longitude_e7 FROM catalogo_nos_estrada
            EXCEPT
            SELECT no_osm_id, latitude_e7, longitude_e7 FROM anterior.catalogo_nos_estrada
            ORDER BY no_osm_id
            """
        )
        resultado["nos_estrada"]["upserts"] = [dict(row) for row in cur.fetchall()]

        cur.execute(
            """
            SELECT no_osm_id FROM anterior.catalogo_nos_estrada
            EXCEPT
            SELECT no_osm_id FROM catalogo_nos_estrada
            ORDER BY no_osm_id
            """
        )
        resultado["nos_estrada"]["deletes"] = [int(row["no_osm_id"]) for row in cur.fetchall()]

        # 6. Distâncias de Estrada: Upserts e Deletes (por croqui_uid)
        cur.execute(
            """
            SELECT croqui_uid, no_osm_id, distancia_metros, na_borda, duracao_minutos FROM catalogo_distancias_estrada
            EXCEPT
            SELECT croqui_uid, no_osm_id, distancia_metros, na_borda, duracao_minutos FROM anterior.catalogo_distancias_estrada
            ORDER BY croqui_uid, no_osm_id
            """
        )
        resultado["distancias_estrada"]["upserts"] = [dict(row) for row in cur.fetchall()]

        cur.execute(
            """
            SELECT DISTINCT croqui_uid FROM anterior.catalogo_distancias_estrada
            WHERE croqui_uid NOT IN (SELECT DISTINCT croqui_uid FROM catalogo_distancias_estrada)
               OR (croqui_uid, no_osm_id) IN (
                   SELECT croqui_uid, no_osm_id FROM anterior.catalogo_distancias_estrada
                   EXCEPT
                   SELECT croqui_uid, no_osm_id FROM catalogo_distancias_estrada
               )
            ORDER BY croqui_uid
            """
        )
        resultado["distancias_estrada"]["deletes"] = [row["croqui_uid"] for row in cur.fetchall()]

    finally:
        con_novo.close()

    return resultado


def gerar_payload_d1(deltas: dict[str, Any]) -> tuple[str, str]:
    """
    Formata o dicionário de deltas nos campos JSON para armazenamento no Cloudflare D1.

    Retorna:
        tuple[str, str]: (upserts_json, deletes_json)
    """
    lista_entidades_upsert = deltas.get("entidades", {}).get("upserts", [])
    lista_entidades_delete = deltas.get("entidades", {}).get("deletes", [])

    upserts: UpsertsSyncCatalogo = {
        "croquis": deltas["croquis"]["upserts"],
        "entidades": lista_entidades_upsert,
        "nos_estrada": deltas.get("nos_estrada", {}).get("upserts", []),
        "distancias_estrada": deltas.get("distancias_estrada", {}).get("upserts", []),
    }
    deletes: DeletesSyncCatalogo = {
        "croquis": deltas["croquis"]["deletes"],
        "entidades": lista_entidades_delete,
        "nos_estrada": deltas.get("nos_estrada", {}).get("deletes", []),
        "distancias_estrada": deltas.get("distancias_estrada", {}).get("deletes", []),
    }
    return json.dumps(upserts, ensure_ascii=False), json.dumps(deletes, ensure_ascii=False)


def gerar_sql_insercao_delta_d1(deltas: dict[str, Any]) -> str:
    """
    Gera o comando SQL parametrizável para inserir o delta na tabela deltas_catalogo no D1.
    """
    versao_hash = deltas.get("versao_hash", "")
    upserts_json, deletes_json = gerar_payload_d1(deltas)
    sql = (
        "INSERT INTO deltas_catalogo (versao_hash, criado_em, upserts_json, deletes_json)\n"
        f"VALUES ('{versao_hash}', datetime('now'), '{upserts_json}', '{deletes_json}');"
    )
    return sql


def main(argv: Sequence[str] | None = None) -> int:
    """Interface de linha de comando para cálculo de deltas."""
    parser = argparse.ArgumentParser(
        description="Calcula a diferença entre duas versões de catalogo.db para alimentar o Cloudflare D1."
    )
    parser.add_argument(
        "--anterior",
        type=Path,
        default=None,
        help="Caminho para o catalogo.db da versão anterior.",
    )
    parser.add_argument(
        "--novo",
        type=Path,
        required=True,
        help="Caminho para o catalogo.db da nova versão gerada.",
    )
    parser.add_argument(
        "--saida",
        type=Path,
        default=None,
        help="Caminho do arquivo JSON de saída para salvar os deltas.",
    )
    parser.add_argument(
        "--sql",
        type=Path,
        default=None,
        help="Caminho opcional para salvar o comando SQL de inserção no D1.",
    )

    args = parser.parse_args(list(argv) if argv is not None else None)

    deltas = calcular_deltas_catalogo(args.anterior, args.novo)

    qtd_croquis_upsert = len(deltas["croquis"]["upserts"])
    qtd_croquis_delete = len(deltas["croquis"]["deletes"])
    qtd_entidades_upsert = len(deltas["entidades"]["upserts"])
    qtd_entidades_delete = len(deltas["entidades"]["deletes"])

    print("Deltas calculados:")
    print(f"  Croquis   : {qtd_croquis_upsert} upserts, {qtd_croquis_delete} deletes")
    print(f"  Entidades : {qtd_entidades_upsert} upserts, {qtd_entidades_delete} deletes")

    if args.saida:
        args.saida.parent.mkdir(parents=True, exist_ok=True)
        args.saida.write_text(json.dumps(deltas, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Salvo em: {args.saida}")

    if args.sql:
        args.sql.parent.mkdir(parents=True, exist_ok=True)
        sql_content = gerar_sql_insercao_delta_d1(deltas)
        args.sql.write_text(sql_content, encoding="utf-8")
        print(f"SQL salvo em: {args.sql}")

    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
