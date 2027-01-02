# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca para sincronização transacional do catálogo SQLite com o Cloudflare D1.

Responsável por:
- Comunicar-se com a API REST do Cloudflare D1 via urllib.request.
- Garantir a criação e migração automática do schema (catalogo_croquis, catalogo_aresta, deltas_catalogo).
- Executar bootstrap completo em lotes seguros quando o banco D1 estiver vazio ou dessincronizado.
- Calcular e aplicar deltas incrementais (upserts e deletes) e registrar a versão em deltas_catalogo.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from aresta_api.sql.generated.python.catalogo_d1_sql import (
    DDL_INDICE_IDX_DELTAS_VERSAO_HASH,
    DDL_TABELA_DELTAS_CATALOGO,
)
from aresta_api.sql.generated.python.catalogo_sql import (
    DDL_INDICE_IDX_CATALOGO_ARESTA_CROQUI_TIPO,
    DDL_INDICE_IDX_CATALOGO_ARESTA_GRUPO_TIPO,
    DDL_INDICE_IDX_CATALOGO_ARESTA_NOME,
    DDL_INDICE_IDX_CATALOGO_ARESTA_SETOR_TIPO,
    DDL_INDICE_IDX_CATALOGO_ARESTA_TIPO,
    DDL_TABELA_CATALOGO_ARESTA,
    DDL_TABELA_CATALOGO_CROQUIS,
    DDL_TABELA_CATALOGO_DISTANCIAS_ESTRADA,
    DDL_TABELA_CATALOGO_NOS_ESTRADA,
)
from scripts.gerar_catalogo_sqlite_lib import obter_versao_catalogo
from scripts.gerar_deltas_catalogo import calcular_deltas_catalogo, gerar_payload_d1

TAMANHO_LOTE_DELETE = 50
TAMANHO_LOTE_UPSERT_CROQUIS = 10
TAMANHO_LOTE_UPSERT_ENTIDADES = 10
TAMANHO_LOTE_UPSERT_ESTRADA = 20


class ClienteCloudflareD1:
    """Cliente REST para execução de queries SQL parametrizadas no Cloudflare D1."""

    def __init__(
        self,
        account_id: str,
        database_id: str,
        api_token: str,
        base_url: str = "https://api.cloudflare.com/client/v4",
    ) -> None:
        self.account_id = account_id
        self.database_id = database_id
        self.api_token = api_token
        self.base_url = base_url.rstrip("/")

    @classmethod
    def a_partir_do_ambiente(cls) -> ClienteCloudflareD1:
        """Instancia o cliente lendo as variáveis de ambiente exigidas no pipeline."""
        account_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
        database_id = os.environ.get("CLOUDFLARE_CATALOGO_D1_DATABASE_ID", "").strip()
        api_token = os.environ.get("CLOUDFLARE_CATALOGO_D1_API_TOKEN", "").strip()
        base_url = (
            os.environ.get("CLOUDFLARE_D1_BASE_URL", "").strip()
            or "https://api.cloudflare.com/client/v4"
        )

        if not account_id or not database_id or not api_token:
            raise ValueError(
                "Credenciais do Cloudflare D1 ausentes "
                "(CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_CATALOGO_D1_DATABASE_ID ou "
                "CLOUDFLARE_CATALOGO_D1_API_TOKEN)."
            )
        return cls(
            account_id=account_id,
            database_id=database_id,
            api_token=api_token,
            base_url=base_url,
        )

    def executar_query(self, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
        """Executa uma instrução SQL parametrizada no Cloudflare D1 via API REST."""
        url = f"{self.base_url}/accounts/{self.account_id}/d1/database/{self.database_id}/query"
        corpo = json.dumps({"sql": sql, "params": params or []}).encode("utf-8")
        requisicao = urllib.request.Request(
            url,
            data=corpo,
            headers={
                "Authorization": f"Bearer {self.api_token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(requisicao) as resposta:
                dados = json.loads(resposta.read().decode("utf-8"))
        except urllib.error.HTTPError as erro:
            detalhe = erro.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Erro HTTP {erro.code} no Cloudflare D1: {detalhe}") from erro

        if not dados.get("success", False):
            erros = dados.get("errors", [])
            raise RuntimeError(f"Falha na query do Cloudflare D1: {erros}")

        resultados = dados.get("result", [])
        if resultados and isinstance(resultados, list):
            return list(resultados[0].get("results", []))
        return []


def inicializar_schema_d1(cliente: ClienteCloudflareD1) -> None:
    """Garante que as tabelas e índices do catálogo e de deltas existam no Cloudflare D1."""
    # Detecta se catalogo_croquis já existe com formato legado (sem estado ou metadados geográficos)
    info_croquis = cliente.executar_query("PRAGMA table_info(catalogo_croquis)")
    colunas_croquis = {linha["name"] for linha in info_croquis if "name" in linha}
    colunas_croquis_esperadas = {"estado", "latitude_e7", "longitude_e7", "url_google_maps"}
    if colunas_croquis and not colunas_croquis_esperadas.issubset(colunas_croquis):
        cliente.executar_query("DROP TABLE catalogo_croquis")
        cliente.executar_query("DELETE FROM deltas_catalogo")

    # Detecta se catalogo_aresta já existe com formato legado (sem a coluna escalada_tipo)
    info_tabela = cliente.executar_query("PRAGMA table_info(catalogo_aresta)")
    colunas = [linha["name"] for linha in info_tabela if "name" in linha]
    if colunas and "escalada_tipo" not in colunas:
        cliente.executar_query("DROP TABLE catalogo_aresta")
        cliente.executar_query("DELETE FROM deltas_catalogo")

    # Detecta se catalogo_distancias_estrada já existe com formato legado (sem a coluna duracao_minutos)
    info_distancias = cliente.executar_query("PRAGMA table_info(catalogo_distancias_estrada)")
    colunas_distancias = [linha["name"] for linha in info_distancias if "name" in linha]
    if colunas_distancias and "duracao_minutos" not in colunas_distancias:
        cliente.executar_query("DROP TABLE catalogo_distancias_estrada")
        cliente.executar_query("DELETE FROM deltas_catalogo")

    cliente.executar_query(DDL_TABELA_CATALOGO_CROQUIS)
    cliente.executar_query(DDL_TABELA_CATALOGO_ARESTA)
    cliente.executar_query(DDL_TABELA_CATALOGO_NOS_ESTRADA)
    cliente.executar_query(DDL_TABELA_CATALOGO_DISTANCIAS_ESTRADA)
    cliente.executar_query(DDL_TABELA_DELTAS_CATALOGO)
    cliente.executar_query(DDL_INDICE_IDX_CATALOGO_ARESTA_CROQUI_TIPO)
    cliente.executar_query(DDL_INDICE_IDX_CATALOGO_ARESTA_SETOR_TIPO)
    cliente.executar_query(DDL_INDICE_IDX_CATALOGO_ARESTA_GRUPO_TIPO)
    cliente.executar_query(DDL_INDICE_IDX_CATALOGO_ARESTA_NOME)
    cliente.executar_query(DDL_INDICE_IDX_CATALOGO_ARESTA_TIPO)
    cliente.executar_query("DROP INDEX IF EXISTS idx_catalogo_aresta_croqui")
    cliente.executar_query("DROP INDEX IF EXISTS idx_catalogo_distancias_estrada_no")
    cliente.executar_query(DDL_INDICE_IDX_DELTAS_VERSAO_HASH)


def obter_ultima_versao_d1(cliente: ClienteCloudflareD1) -> str | None:
    """Retorna o versao_hash do último delta registrado no Cloudflare D1, ou None se vazio."""
    linhas = cliente.executar_query(
        "SELECT versao_hash FROM deltas_catalogo ORDER BY id DESC LIMIT 1"
    )
    if linhas and linhas[0].get("versao_hash"):
        return str(linhas[0]["versao_hash"])
    return None


def aplicar_upserts_e_deletes_d1(cliente: ClienteCloudflareD1, deltas: dict[str, Any]) -> None:
    """
    Aplica as deleções e inserções/atualizações nas tabelas espelho do D1 em lotes
    compatíveis com o limite de bind parameters da API D1.
    """
    entidades_deletes: list[str] = deltas.get("entidades", {}).get("deletes", [])
    for i in range(0, len(entidades_deletes), TAMANHO_LOTE_DELETE):
        lote = entidades_deletes[i : i + TAMANHO_LOTE_DELETE]
        marcadores = ", ".join("?" for _ in lote)
        cliente.executar_query(
            f"DELETE FROM catalogo_aresta WHERE uid IN ({marcadores})",
            lote,
        )

    croquis_deletes: list[str] = deltas["croquis"]["deletes"]
    for i in range(0, len(croquis_deletes), TAMANHO_LOTE_DELETE):
        lote = croquis_deletes[i : i + TAMANHO_LOTE_DELETE]
        marcadores = ", ".join("?" for _ in lote)
        cliente.executar_query(
            f"DELETE FROM catalogo_croquis WHERE croqui_uid IN ({marcadores})",
            lote,
        )

    croquis_upserts: list[dict[str, Any]] = deltas["croquis"]["upserts"]
    for i in range(0, len(croquis_upserts), TAMANHO_LOTE_UPSERT_CROQUIS):
        lote_croquis = croquis_upserts[i : i + TAMANHO_LOTE_UPSERT_CROQUIS]
        marcadores = ", ".join("(?, ?, ?, ?, ?, ?, ?, ?)" for _ in lote_croquis)
        parametros: list[Any] = []
        for c in lote_croquis:
            parametros.extend(
                [
                    c["croqui_uid"],
                    c["id_slug"],
                    c["nome"],
                    c.get("cidade", ""),
                    c.get("estado", ""),
                    c.get("latitude_e7"),
                    c.get("longitude_e7"),
                    c.get("url_google_maps"),
                ]
            )
        cliente.executar_query(
            "INSERT OR REPLACE INTO catalogo_croquis "
            "(croqui_uid, id_slug, nome, cidade, estado, latitude_e7, longitude_e7, url_google_maps) "
            f"VALUES {marcadores}",
            parametros,
        )

    entidades_upserts: list[dict[str, Any]] = deltas.get("entidades", {}).get("upserts", [])
    for i in range(0, len(entidades_upserts), TAMANHO_LOTE_UPSERT_ENTIDADES):
        lote_entidades = entidades_upserts[i : i + TAMANHO_LOTE_UPSERT_ENTIDADES]
        marcadores = ", ".join("(?, ?, ?, ?, ?, ?, ?, ?)" for _ in lote_entidades)
        parametros_entidades: list[Any] = []
        for e in lote_entidades:
            parametros_entidades.extend(
                [
                    e["uid"],
                    e["tipo"],
                    e["croqui_uid"],
                    e["nome"],
                    e.get("escalada_grau"),
                    e.get("escalada_tipo"),
                    e.get("setor_uid"),
                    e.get("grupo_uid"),
                ]
            )
        cliente.executar_query(
            "INSERT OR REPLACE INTO catalogo_aresta "
            "(uid, tipo, croqui_uid, nome, escalada_grau, escalada_tipo, setor_uid, grupo_uid) "
            f"VALUES {marcadores}",
            parametros_entidades,
        )

    distancias_deletes: list[str] = deltas.get("distancias_estrada", {}).get("deletes", [])
    for i in range(0, len(distancias_deletes), TAMANHO_LOTE_DELETE):
        lote_dist_del = distancias_deletes[i : i + TAMANHO_LOTE_DELETE]
        marcadores = ", ".join("?" for _ in lote_dist_del)
        cliente.executar_query(
            f"DELETE FROM catalogo_distancias_estrada WHERE croqui_uid IN ({marcadores})",
            lote_dist_del,
        )

    nos_deletes: list[int] = deltas.get("nos_estrada", {}).get("deletes", [])
    for i in range(0, len(nos_deletes), TAMANHO_LOTE_DELETE):
        lote_nos_del = nos_deletes[i : i + TAMANHO_LOTE_DELETE]
        marcadores = ", ".join("?" for _ in lote_nos_del)
        cliente.executar_query(
            f"DELETE FROM catalogo_nos_estrada WHERE no_osm_id IN ({marcadores})",
            lote_nos_del,
        )

    nos_upserts: list[dict[str, Any]] = deltas.get("nos_estrada", {}).get("upserts", [])
    for i in range(0, len(nos_upserts), TAMANHO_LOTE_UPSERT_ESTRADA):
        lote_nos = nos_upserts[i : i + TAMANHO_LOTE_UPSERT_ESTRADA]
        marcadores = ", ".join("(?, ?, ?)" for _ in lote_nos)
        parametros_nos: list[Any] = []
        for n in lote_nos:
            parametros_nos.extend([n["no_osm_id"], n["latitude_e7"], n["longitude_e7"]])
        cliente.executar_query(
            "INSERT OR REPLACE INTO catalogo_nos_estrada (no_osm_id, latitude_e7, longitude_e7) "
            f"VALUES {marcadores}",
            parametros_nos,
        )

    distancias_upserts: list[dict[str, Any]] = deltas.get("distancias_estrada", {}).get(
        "upserts", []
    )
    for i in range(0, len(distancias_upserts), TAMANHO_LOTE_UPSERT_ESTRADA):
        lote_dists = distancias_upserts[i : i + TAMANHO_LOTE_UPSERT_ESTRADA]
        marcadores = ", ".join("(?, ?, ?, ?, ?)" for _ in lote_dists)
        parametros_dists: list[Any] = []
        for d in lote_dists:
            parametros_dists.extend(
                [
                    d["croqui_uid"],
                    d["no_osm_id"],
                    d["distancia_metros"],
                    d.get("na_borda", 0),
                    d.get("duracao_minutos", 0),
                ]
            )
        cliente.executar_query(
            "INSERT OR REPLACE INTO catalogo_distancias_estrada "
            "(croqui_uid, no_osm_id, distancia_metros, na_borda, duracao_minutos) "
            f"VALUES {marcadores}",
            parametros_dists,
        )


def sincronizar_catalogo_d1(
    caminho_catalogo_novo: Path | str,
    caminho_catalogo_anterior_r2: Path | str | None = None,
    cliente: ClienteCloudflareD1 | None = None,
) -> str:
    """
    Sincroniza o estado do catálogo local com o banco Cloudflare D1.

    Retorna:
        str: "atualizado" se o D1 já estava na versão destino,
             "bootstrap" se foi realizado o carregamento completo inicial,
             "delta" se foi aplicado um delta incremental.
    """
    if cliente is None:
        cliente = ClienteCloudflareD1.a_partir_do_ambiente()

    novo_path = Path(caminho_catalogo_novo)
    versao_nova = obter_versao_catalogo(novo_path)

    inicializar_schema_d1(cliente)
    ultima_versao_d1 = obter_ultima_versao_d1(cliente)

    if ultima_versao_d1 == versao_nova:
        print(f"Cloudflare D1 já está sincronizado na versão {versao_nova}.")
        return "atualizado"

    ant_path = Path(caminho_catalogo_anterior_r2) if caminho_catalogo_anterior_r2 else None
    versao_anterior_r2 = (
        obter_versao_catalogo(ant_path) if (ant_path is not None and ant_path.exists()) else ""
    )

    precisa_bootstrap = (
        ultima_versao_d1 is None or not versao_anterior_r2 or ultima_versao_d1 != versao_anterior_r2
    )

    if precisa_bootstrap:
        print(f"Executando bootstrap completo do Cloudflare D1 para versão {versao_nova}...")
        cliente.executar_query("DELETE FROM catalogo_distancias_estrada")
        cliente.executar_query("DELETE FROM catalogo_nos_estrada")
        cliente.executar_query("DELETE FROM catalogo_aresta")
        cliente.executar_query("DELETE FROM catalogo_croquis")
        cliente.executar_query("DELETE FROM deltas_catalogo")

        deltas_completos = calcular_deltas_catalogo(None, novo_path)
        aplicar_upserts_e_deletes_d1(cliente, deltas_completos)

        vazio_json = json.dumps({"croquis": [], "entidades": []}, ensure_ascii=False)
        cliente.executar_query(
            "INSERT INTO deltas_catalogo (versao_hash, criado_em, upserts_json, deletes_json) "
            "VALUES (?, datetime('now'), ?, ?)",
            [versao_nova, vazio_json, vazio_json],
        )
        return "bootstrap"

    print(
        f"Aplicando delta incremental no Cloudflare D1 ({versao_anterior_r2} -> {versao_nova})..."
    )
    deltas = calcular_deltas_catalogo(ant_path, novo_path)
    aplicar_upserts_e_deletes_d1(cliente, deltas)
    upserts_json, deletes_json = gerar_payload_d1(deltas)
    cliente.executar_query(
        "INSERT INTO deltas_catalogo (versao_hash, criado_em, upserts_json, deletes_json) "
        "VALUES (?, datetime('now'), ?, ?)",
        [versao_nova, upserts_json, deletes_json],
    )
    return "delta"
