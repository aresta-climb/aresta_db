# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import copy
import re
from pathlib import Path
from typing import Any

from editor.core.serializacao_util import (
    carregar_yaml,
    escrever_texto_se_modificado,
    serializar_yaml,
)

MIGRATION_ID: int = 2

FALHAS_MIGRACAO: list[dict[str, Any]] = []


def parse_reference_groups(id_values: list[str]) -> list[dict[str, Any]]:
    split_values = [v.split("/") for v in id_values]
    max_len = max(len(v) for v in split_values) if split_values else 0
    if max_len == 0:
        return []

    groups: list[dict[str, Any]] = []
    for i in range(max_len):
        group_raws: list[str] = []
        group_parts: list[str] = []
        for v in split_values:
            part = v[i] if i < len(v) else v[-1]
            group_raws.append(part.strip())
            tokens = re.findall(r"\d+|[a-zA-Z]+|[^a-zA-Z\d\s]+", part)
            for t in tokens:
                group_parts.append(t)

        seen: set[str] = set()
        deduped: list[str] = []
        for t in group_parts:
            if t not in seen:
                seen.add(t)
                deduped.append(t)

        groups.append({"raws": group_raws, "tokens": deduped})
    return groups


def registrar_falha(
    tipo: str,
    nome: str,
    grupo: list[str] | str,
    ctx_setor: str | None,
    ctx_grupo: str | None,
    filename: str | None = None,
) -> dict[str, Any] | None:
    del tipo
    item: dict[str, Any] = {
        "escalada": nome,
        "ids_procurados": "/".join(grupo) if isinstance(grupo, list) else str(grupo),
        "setor_contexto": ctx_setor,
        "grupo_contexto": ctx_grupo,
    }
    item = {k: v for k, v in item.items() if v is not None}
    if filename:
        return item
    FALHAS_MIGRACAO.append(item)
    return None


def _associar_referencias_aos_mapas(
    mapas: list[dict[str, Any]],
    referencias: list[dict[str, Any]],
    filename: str | None = None,
) -> tuple[bool, list[dict[str, Any]]]:
    """Associa referências pendentes aos mapas disponíveis e retorna (modificado, falhas)."""
    modificado = False
    falhas: list[dict[str, Any]] = []

    for ref in referencias:
        tipo = ref["tipo"]
        nome = ref["nome"]
        grupos = ref["grupos"]
        c_setor = ref.get("setor_contexto")
        c_grupo = ref.get("grupo_contexto")

        if len(grupos) == 1:
            grupo = grupos[0]
            adicionado_em_algum = False
            for mapa in mapas:
                pontos = [str(p.get("id", "")) for p in mapa.get("pontos_de_interesse", [])]
                matched_ids = None
                if grupo["raws"] and all(r in pontos for r in grupo["raws"]):
                    matched_ids = grupo["raws"]
                elif grupo["tokens"] and all(g in pontos for g in grupo["tokens"]):
                    matched_ids = grupo["tokens"]

                if matched_ids:
                    if "referencias" not in mapa:
                        mapa["referencias"] = []
                    mapa["referencias"].append({tipo: nome, "ids": matched_ids})
                    adicionado_em_algum = True
                    modificado = True
            if not adicionado_em_algum:
                falha = registrar_falha(tipo, nome, grupo["raws"], c_setor, c_grupo, filename)
                if falha is not None:
                    falhas.append(falha)
        else:
            for i, grupo in enumerate(grupos):
                if i < len(mapas):
                    mapa = mapas[i]
                    pontos = [str(p.get("id", "")) for p in mapa.get("pontos_de_interesse", [])]
                    matched_ids = None
                    if grupo["raws"] and all(r in pontos for r in grupo["raws"]):
                        matched_ids = grupo["raws"]
                    elif grupo["tokens"] and all(g in pontos for g in grupo["tokens"]):
                        matched_ids = grupo["tokens"]

                    if matched_ids:
                        if "referencias" not in mapa:
                            mapa["referencias"] = []
                        mapa["referencias"].append({tipo: nome, "ids": matched_ids})
                        modificado = True
                    else:
                        falha = registrar_falha(
                            tipo, nome, grupo["raws"], c_setor, c_grupo, filename
                        )
                        if falha is not None:
                            falhas.append(falha)
                else:
                    falha = registrar_falha(tipo, nome, grupo["raws"], c_setor, c_grupo, filename)
                    if falha is not None:
                        falhas.append(falha)

    return modificado, falhas


def extrair_referencias_recursivo(
    obj: Any, ctx_setor: str | None = None, ctx_grupo: str | None = None
) -> tuple[list[dict[str, Any]], bool]:
    modificado = False
    refs_para_subir: list[dict[str, Any]] = []

    if isinstance(obj, dict):
        if "mapas" in obj and isinstance(obj["mapas"], list):
            for mapa in obj["mapas"]:
                for ponto in mapa.get("pontos_de_interesse", []):
                    for key in ["id", "label"]:
                        pval = ponto.get(key)
                        if isinstance(pval, int) and not isinstance(pval, bool):
                            ponto[key] = str(pval)
                            modificado = True

    if isinstance(obj, list):
        for item in obj:
            refs_sub, mod_sub = extrair_referencias_recursivo(item, ctx_setor, ctx_grupo)
            refs_para_subir.extend(refs_sub)
            if mod_sub:
                modificado = True

    elif isinstance(obj, dict):
        chaves = list(obj.keys())
        is_via = False
        if (
            len(chaves) == 1
            and isinstance(obj[chaves[0]], dict)
            and "nome" in obj[chaves[0]]
            and chaves[0]
            in [
                "via_esportiva",
                "boulder",
                "via_multiplas_enfiadas",
                "psicobloc",
                "via_tradicional",
                "via_movel",
                "highline",
            ]
        ):
            is_via = True
            tipo = chaves[0]
            via = obj[tipo]

            nome_via = via.get("nome", "Sem Nome")
            ids = []
            for k in ["id_no_mapa", "id_no_mapa_meio", "id_no_mapa_fim"]:
                if k in via:
                    ids.append(str(via.pop(k)))
                    modificado = True
            if ids:
                refs_para_subir.append(
                    {
                        "tipo": "escalada",
                        "nome": nome_via,
                        "grupos": parse_reference_groups(ids),
                        "setor_contexto": ctx_setor,
                        "grupo_contexto": ctx_grupo,
                    }
                )

            if tipo == "via_multiplas_enfiadas" and "enfiadas" in via:
                refs_sub, mod_sub = extrair_referencias_recursivo(
                    via["enfiadas"], ctx_setor, ctx_grupo
                )
                refs_para_subir.extend(refs_sub)
                if mod_sub:
                    modificado = True

        if not is_via:
            for k, v in list(obj.items()):
                if isinstance(v, (dict, list)):
                    if k in ["setor", "grupo"] and isinstance(v, dict) and "conteudo" in v:
                        cont = v["conteudo"]
                        novo_setor = cont.get("nome") if k == "setor" else ctx_setor
                        novo_grupo = cont.get("nome") if k == "grupo" else ctx_grupo
                        if "id_no_mapa" in cont:
                            refs_para_subir.append(
                                {
                                    "tipo": k,
                                    "nome": cont.get("nome", "Sem Nome"),
                                    "grupos": parse_reference_groups([str(cont.pop("id_no_mapa"))]),
                                    "setor_contexto": ctx_setor,
                                    "grupo_contexto": ctx_grupo,
                                }
                            )
                            modificado = True
                        refs_sub, mod_sub = extrair_referencias_recursivo(
                            cont, novo_setor, novo_grupo
                        )
                        refs_para_subir.extend(refs_sub)
                        if mod_sub:
                            modificado = True

                    elif k == "setores" and isinstance(v, list):
                        for s_item in v:
                            if isinstance(s_item, dict) and "conteudo" in s_item:
                                cont = s_item["conteudo"]
                                novo_setor = cont.get("nome")
                                if "id_no_mapa" in cont:
                                    refs_para_subir.append(
                                        {
                                            "tipo": "setor",
                                            "nome": cont.get("nome", "Sem Nome"),
                                            "grupos": parse_reference_groups(
                                                [str(cont.pop("id_no_mapa"))]
                                            ),
                                            "setor_contexto": ctx_setor,
                                            "grupo_contexto": ctx_grupo,
                                        }
                                    )
                                    modificado = True
                                refs_sub, mod_sub = extrair_referencias_recursivo(
                                    cont, novo_setor, ctx_grupo
                                )
                                refs_para_subir.extend(refs_sub)
                                if mod_sub:
                                    modificado = True
                            else:
                                refs_sub, mod_sub = extrair_referencias_recursivo(
                                    s_item, ctx_setor, ctx_grupo
                                )
                                refs_para_subir.extend(refs_sub)
                                if mod_sub:
                                    modificado = True
                    else:
                        refs_sub, mod_sub = extrair_referencias_recursivo(v, ctx_setor, ctx_grupo)
                        refs_para_subir.extend(refs_sub)
                        if mod_sub:
                            modificado = True

        if "mapas" in obj and isinstance(obj["mapas"], list) and len(obj["mapas"]) > 0:
            if refs_para_subir:
                mod_mapas, _ = _associar_referencias_aos_mapas(obj["mapas"], refs_para_subir)
                if mod_mapas:
                    modificado = True
                refs_para_subir = []

    return refs_para_subir, modificado


def migrar(croqui_dir: Path) -> None:
    global FALHAS_MIGRACAO
    FALHAS_MIGRACAO = []

    croqui_yaml_path = croqui_dir / "croqui.yaml"
    if not croqui_yaml_path.exists():
        return

    croqui_data = carregar_yaml(croqui_yaml_path.read_text(encoding="utf-8"))

    if croqui_data and croqui_data.get("ultima_migracao", 0) >= MIGRATION_ID:
        return

    files_data: dict[str, Any] = {}
    arquivos_modificados: set[str] = set()

    def _carregar_yaml_migracao(texto: str) -> Any:
        texto_norm = re.sub(r"(:\s+)(0\d+)(\s*(?:#.*)?$)", r"\1'\2'\3", texto, flags=re.MULTILINE)
        return carregar_yaml(texto_norm)

    for filepath in croqui_dir.iterdir():
        filename = filepath.name
        if filename.endswith(".md") or filename == "croqui.yaml":
            content = filepath.read_text(encoding="utf-8")
            if filename.endswith(".md"):
                if not content.startswith("---\n"):
                    continue
                parts = content.split("---\n", 2)
                if len(parts) < 3:
                    continue
                ydata = _carregar_yaml_migracao(parts[1])
                files_data[filename] = {"yaml": ydata, "parts": parts, "filepath": filepath}
            else:
                ydata = _carregar_yaml_migracao(content)
                files_data[filename] = {"yaml": ydata, "filepath": filepath}

    def process_file(
        filename: str, injected_setor: str | None = None, injected_grupo: str | None = None
    ) -> tuple[list[dict[str, Any]], str | None, str | None]:
        if files_data[filename].get("status") == "processed":
            return (
                files_data[filename]["unabsorbed_refs"],
                files_data[filename]["id_raiz"],
                files_data[filename]["nome"],
            )

        files_data[filename].update(
            {
                "status": "processing",
                "unabsorbed_refs": [],
                "id_raiz": None,
                "nome": "Sem Nome",
                "falhas": [],
            }
        )
        yaml_data = files_data[filename]["yaml"]
        if not yaml_data:
            files_data[filename]["status"] = "processed"
            return [], None, "Sem Nome"

        id_raiz: str | None = None
        if "id_no_mapa" in yaml_data:
            id_raiz = str(yaml_data.pop("id_no_mapa"))
            arquivos_modificados.add(filename)

        nome = str(yaml_data.get("nome", "Sem Nome"))

        refs_total: list[dict[str, Any]] = []

        def visitar_includes(
            obj: Any,
            context_type: str | None = None,
            parent_setor: str | None = None,
            parent_grupo: str | None = None,
        ) -> None:
            if isinstance(obj, list):
                for item in obj:
                    visitar_includes(item, context_type, parent_setor, parent_grupo)
            elif isinstance(obj, dict):
                for k, v in list(obj.items()):
                    if k == "setor":
                        visitar_includes(
                            v,
                            "setor",
                            v.get("nome") if isinstance(v, dict) else parent_setor,
                            parent_grupo,
                        )
                    elif k == "grupo":
                        visitar_includes(
                            v,
                            "grupo",
                            parent_setor,
                            v.get("nome") if isinstance(v, dict) else parent_grupo,
                        )
                    elif k == "arquivo_setor":
                        visitar_includes(v, "setor", parent_setor, parent_grupo)
                    elif k == "caminho" and isinstance(v, str) and v in files_data:
                        child_refs, child_id_raiz, child_nome = process_file(
                            v, parent_setor or ctx_setor_raiz, parent_grupo or ctx_grupo_raiz
                        )
                        if child_refs:
                            child_refs_copy = copy.deepcopy(child_refs)
                            for r in child_refs_copy:
                                if not r.get("grupo_contexto"):
                                    r["grupo_contexto"] = parent_grupo or ctx_grupo_raiz
                                if not r.get("setor_contexto"):
                                    r["setor_contexto"] = parent_setor or ctx_setor_raiz
                            refs_total.extend(child_refs_copy)
                            arquivos_modificados.add(filename)

                        if v in files_data and files_data[v].get("falhas"):
                            for f in files_data[v]["falhas"]:
                                if not f.get("grupo_contexto") and (parent_grupo or ctx_grupo_raiz):
                                    f["grupo_contexto"] = parent_grupo or ctx_grupo_raiz
                                if not f.get("setor_contexto") and (parent_setor or ctx_setor_raiz):
                                    f["setor_contexto"] = parent_setor or ctx_setor_raiz
                        if child_id_raiz:
                            tipo_contexto = context_type if context_type else "setor"
                            refs_total.append(
                                {
                                    "tipo": tipo_contexto,
                                    "nome": child_nome,
                                    "grupos": parse_reference_groups([child_id_raiz]),
                                    "setor_contexto": child_nome,
                                    "grupo_contexto": parent_grupo or ctx_grupo_raiz,
                                }
                            )
                            arquivos_modificados.add(filename)
                    else:
                        visitar_includes(v, context_type, parent_setor, parent_grupo)

        is_setor = "setor" in filename or "Setor" in nome
        is_grupo = ("grupo" in filename and "setor" not in filename) or ("Grupo" in nome)
        ctx_setor_raiz = nome if is_setor else injected_setor
        ctx_grupo_raiz = nome if is_grupo else injected_grupo

        visitar_includes(yaml_data)

        refs_aqui, modificado = extrair_referencias_recursivo(
            yaml_data, ctx_setor_raiz, ctx_grupo_raiz
        )
        if modificado:
            arquivos_modificados.add(filename)

        if refs_aqui:
            refs_total.extend(refs_aqui)
        if (
            "mapas" in yaml_data
            and isinstance(yaml_data["mapas"], list)
            and len(yaml_data["mapas"]) > 0
        ):
            if refs_total:
                mod_mapas, falhas_arq = _associar_referencias_aos_mapas(
                    yaml_data["mapas"], refs_total, filename=filename
                )
                if mod_mapas:
                    arquivos_modificados.add(filename)
                if falhas_arq:
                    files_data[filename]["falhas"].extend(falhas_arq)
                refs_total = []

        files_data[filename]["unabsorbed_refs"] = refs_total
        files_data[filename]["id_raiz"] = id_raiz
        files_data[filename]["nome"] = nome
        files_data[filename]["status"] = "processed"

        return refs_total, id_raiz, nome

    process_file("croqui.yaml")

    for filename in list(files_data.keys()):
        process_file(filename)

    for filename in list(files_data.keys()):
        data = files_data[filename]
        if data.get("falhas"):
            FALHAS_MIGRACAO.extend(data["falhas"])

    if "croqui.yaml" in files_data:
        arquivos_modificados.add("croqui.yaml")

    for filename in arquivos_modificados:
        data = files_data[filename]
        filepath = data["filepath"]

        if filename == "croqui.yaml":
            ydata = data["yaml"]
            ydata["ultima_migracao"] = MIGRATION_ID
            escrever_texto_se_modificado(
                filepath,
                serializar_yaml(ydata, incluir_cabecalho_spdx=True),
            )
        else:
            ydata = data["yaml"]
            new_frontmatter = serializar_yaml(ydata, incluir_cabecalho_spdx=True)
            novo_conteudo = f"---\n{new_frontmatter}---\n{data['parts'][2]}"
            escrever_texto_se_modificado(filepath, novo_conteudo)

    if FALHAS_MIGRACAO:
        unique_falhas: list[dict[str, Any]] = []
        seen: set[tuple[Any, ...]] = set()
        for falha in FALHAS_MIGRACAO:
            t = tuple(
                sorted(
                    (k, str(v))
                    for k, v in falha.items()
                    if isinstance(v, (str, int, float, bool, list))
                )
            )
            if t not in seen:
                seen.add(t)
                unique_falhas.append(falha)

        falhas_path = croqui_dir / "ids_no_mapa_nao_encontrados.yaml"
        falhas_existentes: list[dict[str, Any]] = []
        if falhas_path.exists():
            falhas_existentes = carregar_yaml(falhas_path.read_text(encoding="utf-8")) or []

        seen_all: set[tuple[Any, ...]] = set()
        final_list: list[dict[str, Any]] = []
        for falha in falhas_existentes + unique_falhas:
            t = tuple(
                sorted(
                    (k, str(v))
                    for k, v in falha.items()
                    if isinstance(v, (str, int, float, bool, list))
                )
            )
            if t not in seen_all:
                seen_all.add(t)
                final_list.append(falha)

        escrever_texto_se_modificado(
            falhas_path,
            serializar_yaml(final_list, incluir_cabecalho_spdx=True),
        )


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        migrar(Path(sys.argv[1]))
