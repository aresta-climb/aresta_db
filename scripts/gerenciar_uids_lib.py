# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Biblioteca pura de gerenciamento de UIDs universais e links canônicos aresta.cc.

Esta biblioteca é o ponto único da verdade para criação, validação e formatação
de identificadores imutáveis NanoID 14c em Base62 para todo o ecossistema Aresta Climb.
O uso da biblioteca externa 'nanoid' é estritamente encapsulado neste módulo.
"""

import logging
import re
import string
import urllib.parse
from collections.abc import Callable
from pathlib import Path
from typing import Any

import nanoid

logger = logging.getLogger(__name__)

from editor.core.serializacao_util import (
    carregar_yaml,
    escrever_texto_se_modificado,
    serializar_yaml,
)
from scripts.markdown_frontmatter_lib import (
    parse_md_com_frontmatter,
    salvar_md_com_frontmatter,
)

# Alfabeto Base62 estritamente alfanumérico contínuo: [0-9a-zA-Z]
ALFABETO_BASE62: str = string.digits + string.ascii_letters
TAMANHO_UID: int = 14
DOMINIO_CURTO: str = "aresta.cc"
PREFIXO_URL: str = f"https://{DOMINIO_CURTO}/"

_REGEX_UID = re.compile(r"^[0-9a-zA-Z]{14}$")


def gerar_uid() -> str:
    """Gera um NanoID de 14 caracteres Base62 contínuo, seguro e sem viés estatístico.

    Utiliza o algoritmo oficial do nanoid com CSPRNG do sistema operacional
    e o alfabeto Base62 [0-9a-zA-Z].
    """
    return str(nanoid.generate(alphabet=ALFABETO_BASE62, size=TAMANHO_UID))


def gerar_uid_unico(
    uids_existentes: set[str],
    *,
    gerador: Callable[[], str] = gerar_uid,
) -> str:
    """Gera um UID válido ausente em `uids_existentes` e registra-o no conjunto."""
    uid_final = gerador()
    while uid_final in uids_existentes:
        uid_final = gerador()
    uids_existentes.add(uid_final)
    return uid_final


def validar_uid(uid: str | None) -> bool:
    """Valida se o identificador possui exatamente 14 caracteres alfanuméricos Base62.

    Rejeita nulos, tamanhos diferentes de 14, caracteres especiais (incluindo
    hífens e underscores) e espaços.
    """
    if not isinstance(uid, str):
        return False
    return bool(_REGEX_UID.match(uid))


def formatar_url_aresta(uid: str) -> str:
    """Retorna a URL canônica encurtada correspondente ao UID informado.

    Formato: https://aresta.cc/<uid> (exatamente 32 caracteres).
    Levanta ValueError se o UID for inválido.
    """
    if not validar_uid(uid):
        raise ValueError(f"UID inválido: '{uid}'. Deve conter exatamente 14 caracteres Base62.")
    return f"{PREFIXO_URL}{uid}"


def extrair_uid_de_url(url: str) -> str | None:
    """Extrai e valida o UID a partir de uma URL curta ou link escaneado.

    Aceita variações com http, https, com ou sem barra final, e parâmetros de consulta.
    Retorna None se a URL não pertencer ao domínio aresta.cc ou se o UID for inválido.
    """
    if not isinstance(url, str) or not url.strip():
        return None

    texto = url.strip()
    if not texto.startswith(("http://", "https://")):
        texto = f"https://{texto}"

    try:
        parsed = urllib.parse.urlparse(texto)
    except Exception as exc:
        logger.warning("URL malformada ao extrair UID (%r): %s", url, exc)
        return None

    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]

    if host != DOMINIO_CURTO:
        return None

    caminho = parsed.path.strip("/")
    if not caminho:
        return None

    segmentos = caminho.split("/")
    candidato = segmentos[0]

    if validar_uid(candidato):
        return candidato

    return None


def _inserir_ou_mover_para_posicao(
    mapa: dict[str, Any], chave: str, valor: Any = None, pos: int = 0
) -> None:
    """Insere ou move uma chave para uma posição específica (padrão 0 = início) em um dicionário."""
    if chave in mapa:
        val = mapa.pop(chave)
        novo_val = valor if valor is not None else val
    else:
        novo_val = valor
    itens = list(mapa.items())
    itens.insert(pos, (chave, novo_val))
    mapa.clear()
    for k, v in itens:
        mapa[k] = v


def _extrair_nome_escalada(escalada: dict[str, Any]) -> str:
    """Extrai o nome de uma escalada suportando modelo plano ou polimórfico."""
    if "nome" in escalada and isinstance(escalada["nome"], str):
        return escalada["nome"].strip()
    for subtipo in (
        "via_esportiva",
        "via_movel",
        "via_tradicional",
        "boulder",
        "via_psicobloc",
        "via_artificial",
        "highline",
        "via_multiplas_enfiadas",
    ):
        conteudo_sub = escalada.get(subtipo)
        if isinstance(conteudo_sub, dict) and "nome" in conteudo_sub:
            return str(conteudo_sub.get("nome", "")).strip()
    return ""


def sanear_uids_croqui(
    pico_path: str | Path,
    *,
    dados_croqui_memoria: dict[str, Any] | None = None,
    cache_md_memoria: dict[str, tuple[dict[str, Any] | None, str]] | None = None,
    persistir_no_disco: bool = True,
) -> bool:
    """Executa o saneamento contínuo e idempotente de UIDs e referências de mapas em um croqui.

    Garante que todas as entidades (Croqui, Grupo, Setor, Escalada, PontoDeInteresse e Botao)
    possuam NanoIDs 14c Base62 válidos, que labels legados sejam convertidos para rotulo,
    e que referências semânticas textuais (escalada/setor/grupo) sejam convertidas para alvo_uid/pontos_uids,
    preservando integralmente os UIDs pré-existentes.
    Quando dados_croqui_memoria e/ou cache_md_memoria são fornecidos, opera e atualiza
    diretamente esses objetos em memória além de persistir no disco apenas os arquivos modificados.
    Retorna True se houve modificação, False caso contrário.
    """
    pico_path = Path(pico_path)
    houve_modificacao = False

    # 1. Saneia croqui.yaml
    caminho_yaml = pico_path / "croqui.yaml"
    dados_croqui: dict[str, Any] = {}
    if dados_croqui_memoria is not None:
        dados_croqui = dados_croqui_memoria
    elif caminho_yaml.exists():
        try:
            lido = carregar_yaml(caminho_yaml.read_text(encoding="utf-8"))
            if isinstance(lido, dict):
                dados_croqui = lido
        except Exception as exc:
            logger.warning("Falha ao ler %s durante saneamento de UIDs: %s", caminho_yaml, exc)
            dados_croqui = {}

    if dados_croqui:
        modificado_yaml = False
        croqui_uid = dados_croqui.get("uid")
        if croqui_uid is None or str(croqui_uid).strip() == "":
            croqui_uid = gerar_uid()
            _inserir_ou_mover_para_posicao(dados_croqui, "uid", croqui_uid, 0)
            modificado_yaml = True

        paginas = dados_croqui.get("paginas")
        if isinstance(paginas, dict):
            for secao_nome in ("regras", "explorar", "comunidade"):
                secao_dict = paginas.get(secao_nome)
                if not isinstance(secao_dict, dict):
                    continue
                for pagina in secao_dict.get("subpaginas") or []:
                    if isinstance(pagina, dict):
                        pagina_uid = pagina.get("uid")
                        if pagina_uid is None or str(pagina_uid).strip() == "":
                            pagina_uid = gerar_uid()
                            _inserir_ou_mover_para_posicao(pagina, "uid", pagina_uid, 0)
                            modificado_yaml = True

        for pat in dados_croqui.get("patrocinadores") or []:
            if isinstance(pat, dict):
                pat_uid = pat.get("uid")
                if not validar_uid(pat_uid):
                    _inserir_ou_mover_para_posicao(pat, "uid", gerar_uid(), 0)
                    modificado_yaml = True
                elif list(pat.keys())[0] != "uid":
                    _inserir_ou_mover_para_posicao(pat, "uid", str(pat_uid), 0)
                    modificado_yaml = True

        def _sanear_colecoes_nav(nav_dict: dict[str, Any]) -> bool:
            alterou_nav = False
            for colecao_nav in ("estacionamentos", "trechos", "marcos"):
                for item_nav in (
                    el for el in (nav_dict.get(colecao_nav) or []) if isinstance(el, dict)
                ):
                    n_uid = item_nav.get("uid")
                    if not validar_uid(n_uid):
                        _inserir_ou_mover_para_posicao(item_nav, "uid", gerar_uid(), 0)
                        alterou_nav = True
                    elif list(item_nav.keys())[0] != "uid":
                        _inserir_ou_mover_para_posicao(item_nav, "uid", str(n_uid), 0)
                        alterou_nav = True
            return alterou_nav

        mapa_nav_raw = dados_croqui.get("mapa_navegacao")
        if isinstance(mapa_nav_raw, dict):
            if isinstance(mapa_nav_raw.get("conteudo"), dict):
                if _sanear_colecoes_nav(mapa_nav_raw["conteudo"]):
                    modificado_yaml = True
            elif isinstance(mapa_nav_raw.get("caminho"), str):
                nav_rel = mapa_nav_raw["caminho"].strip()
                nav_path = pico_path / nav_rel
                nav_dict_mem = None
                if cache_md_memoria is not None and nav_rel in cache_md_memoria:
                    fm_nav, _ = cache_md_memoria[nav_rel]
                    if isinstance(fm_nav, dict):
                        nav_dict_mem = fm_nav
                elif nav_path.is_file():
                    lido_nav = carregar_yaml(nav_path.read_text(encoding="utf-8"))
                    if isinstance(lido_nav, dict):
                        nav_dict_mem = lido_nav
                if nav_dict_mem is not None and _sanear_colecoes_nav(nav_dict_mem):
                    if persistir_no_disco and nav_path.is_file():
                        if escrever_texto_se_modificado(
                            nav_path,
                            serializar_yaml(nav_dict_mem, incluir_cabecalho_spdx=True),
                        ):
                            houve_modificacao = True
                    else:
                        houve_modificacao = True

        from scripts.gerar_catalogo_sqlite_lib import extrair_localidade_do_slug

        id_slug = str(dados_croqui.get("id") or pico_path.name).strip()
        cidade_slug, estado_slug = extrair_localidade_do_slug(id_slug)
        if cidade_slug or estado_slug:
            cidade_atual = str(dados_croqui.get("cidade") or "").strip()
            if not cidade_atual and cidade_slug:
                dados_croqui["cidade"] = cidade_slug
                modificado_yaml = True
            estado_atual = str(dados_croqui.get("estado") or "").strip()
            if not estado_atual and estado_slug:
                dados_croqui["estado"] = estado_slug
                modificado_yaml = True

        if modificado_yaml:
            if persistir_no_disco:
                if caminho_yaml.exists() and escrever_texto_se_modificado(
                    caminho_yaml,
                    serializar_yaml(dados_croqui, incluir_cabecalho_spdx=True),
                ):
                    houve_modificacao = True
            else:
                houve_modificacao = True

    # 2. Primeira passagem pelos arquivos .md: atribui UIDs a setores, grupos e escaladas,
    # e constrói o índice de resolução de nomes para referências
    if cache_md_memoria is None:
        cache_md_memoria = {}

    if (persistir_no_disco or not cache_md_memoria) and pico_path.exists():
        for md_path in sorted(p for p in pico_path.glob("*.md") if p.is_file()):
            if md_path.name not in cache_md_memoria:
                try:
                    fm, corpo_lido = parse_md_com_frontmatter(md_path, lancar_erro_yaml=True)
                    cache_md_memoria[md_path.name] = (fm, corpo_lido)
                except Exception as exc:
                    logger.warning(
                        "Ignorando Markdown inválido %s durante saneamento de UIDs: %s",
                        md_path,
                        exc,
                    )
                    continue

    dados_md_carregados: dict[Path, tuple[dict[str, Any], str, bool]] = {}

    mapa_escaladas_com_setor: dict[tuple[str, str], str] = {}
    mapa_escaladas_simples: dict[str, str] = {}
    mapa_setores: dict[str, str] = {}
    mapa_grupos: dict[str, str] = {}

    for nome_md, (dados, corpo) in list(cache_md_memoria.items()):
        md_path = pico_path / nome_md
        if md_path.suffix.lower() == ".yaml":
            continue
        if dados is None or not isinstance(dados, dict):
            continue

        nome_lower = str(dados.get("nome", "")).lower()
        eh_curadoria_betas = md_path.stem.startswith("curadoria_betas")
        eh_setor = not eh_curadoria_betas and (
            md_path.name.startswith("setor")
            or "escaladas" in dados
            or nome_lower.startswith("setor")
        )
        eh_grupo = not eh_curadoria_betas and (
            md_path.name.startswith("grupo")
            or "setores" in dados
            or "sub_setores" in dados
            or nome_lower.startswith("grupo")
        )
        eh_mapa = not eh_curadoria_betas and (md_path.name.startswith("mapas") or "mapas" in dados)

        if not (eh_setor or eh_grupo or eh_mapa):
            # Arquivo auxiliar de texto (ex: capa.md, avisos.md):
            # Garante que não possui UID nem ID no frontmatter
            if "uid" in dados or "id" in dados:
                dados.pop("uid", None)
                dados.pop("id", None)
                if persistir_no_disco:
                    if salvar_md_com_frontmatter(md_path, dados, corpo):
                        houve_modificacao = True
                else:
                    houve_modificacao = True
            continue

        modificado_md = False

        if eh_setor or eh_grupo:
            # Garante UID da entidade raiz (Setor ou Grupo) se ausente
            s_uid = dados.get("uid")
            if s_uid is None or str(s_uid).strip() == "":
                setor_ou_grupo_uid = gerar_uid()
                _inserir_ou_mover_para_posicao(dados, "uid", setor_ou_grupo_uid, 0)
                modificado_md = True
            else:
                setor_ou_grupo_uid = s_uid

            nome_entidade = str(dados.get("nome", "")).strip()
            if eh_setor:
                if nome_entidade:
                    mapa_setores[nome_entidade] = dados["uid"]
                    if nome_entidade.lower().startswith("setor "):
                        mapa_setores[nome_entidade[6:].strip()] = dados["uid"]
                    else:
                        mapa_setores[f"Setor {nome_entidade}"] = dados["uid"]
            else:
                if nome_entidade:
                    mapa_grupos[nome_entidade] = dados["uid"]
                    if nome_entidade.lower().startswith("grupo "):
                        mapa_grupos[nome_entidade[6:].strip()] = dados["uid"]
                    else:
                        mapa_grupos[f"Grupo {nome_entidade}"] = dados["uid"]

            # Garante UIDs de todas as escaladas se ausente
            for escalada in dados.get("escaladas", []):
                if isinstance(escalada, dict):
                    e_uid = escalada.get("uid")
                    if e_uid is None or str(e_uid).strip() == "":
                        esc_uid = gerar_uid()
                        _inserir_ou_mover_para_posicao(escalada, "uid", esc_uid, 0)
                        modificado_md = True
                    else:
                        esc_uid = e_uid

                    nome_via = _extrair_nome_escalada(escalada)
                    if nome_via:
                        if nome_entidade:
                            mapa_escaladas_com_setor[(nome_entidade, nome_via)] = escalada["uid"]
                        mapa_escaladas_simples[nome_via] = escalada["uid"]

                    vme = escalada.get("via_multiplas_enfiadas")
                    if isinstance(vme, dict):
                        for enfiada in (
                            el for el in (vme.get("enfiadas") or []) if isinstance(el, dict)
                        ):
                            enf_uid = enfiada.get("uid")
                            if not validar_uid(enf_uid):
                                _inserir_ou_mover_para_posicao(enfiada, "uid", gerar_uid(), 0)
                                modificado_md = True
                            elif list(enfiada.keys())[0] != "uid":
                                _inserir_ou_mover_para_posicao(enfiada, "uid", str(enf_uid), 0)
                                modificado_md = True

        dados_md_carregados[md_path] = (dados, corpo, modificado_md)

    # 3. Segunda passagem pelos arquivos .md: migra mapas (POIs e referências)
    for md_path, (dados, corpo, modificado_passagem1) in dados_md_carregados.items():
        modificado_md = modificado_passagem1
        nome_setor_atual = str(dados.get("nome", "")).strip()
        mapas = dados.get("mapas", [])
        if isinstance(mapas, list):
            for mapa in mapas:
                if not isinstance(mapa, dict):
                    continue

                # 3.1 Migra pontos de interesse: label -> rotulo e atribui UIDs, posicionando uid e rotulo no início
                poi_id_para_uid: dict[str, str] = {}
                for poi in mapa.get("pontos_de_interesse", []):
                    if not isinstance(poi, dict):
                        continue

                    # Extrai / remove label legado
                    if "label" in poi:
                        label_legado = poi.pop("label")
                        rotulo = poi.get("rotulo") or label_legado
                        poi["rotulo"] = rotulo
                        modificado_md = True

                    # Atribui UID se ausente
                    p_uid = poi.get("uid")
                    if p_uid is None or str(p_uid).strip() == "":
                        poi_uid = gerar_uid()
                        _inserir_ou_mover_para_posicao(poi, "uid", poi_uid, 0)
                        modificado_md = True
                    else:
                        poi_uid = p_uid

                    if "id" in poi:
                        poi_id_para_uid[str(poi["id"])] = poi_uid
                        del poi["id"]
                        modificado_md = True

                    # Garante posicionamento canônico: uid na pos 0 e rotulo na pos 1
                    if "rotulo" in poi:
                        chaves = list(poi.keys())
                        if len(chaves) >= 2 and (chaves[0] != "uid" or chaves[1] != "rotulo"):
                            _inserir_ou_mover_para_posicao(poi, "rotulo", str(poi["rotulo"]), 0)
                            _inserir_ou_mover_para_posicao(poi, "uid", poi_uid, 0)
                            modificado_md = True

                # 3.2 Migra referências: alvo_uid, pontos_uids e remove strings legadas
                for ref in mapa.get("referencias", []):
                    if not isinstance(ref, dict):
                        continue

                    # Converte alvo_uid se ausente
                    alvo_uid = ref.get("alvo_uid")
                    if alvo_uid is None or str(alvo_uid).strip() == "":
                        alvo_uid_encontrado: str | None = None
                        if "escalada" in ref:
                            nome_via = str(ref.get("escalada", "")).strip()
                            nome_setor = str(ref.get("setor", "")).strip() or nome_setor_atual
                            alvo_uid_encontrado = mapa_escaladas_com_setor.get(
                                (nome_setor, nome_via)
                            ) or mapa_escaladas_simples.get(nome_via)
                        elif "setor" in ref:
                            nome_setor = str(ref.get("setor", "")).strip()
                            alvo_uid_encontrado = mapa_setores.get(nome_setor) or mapa_grupos.get(
                                nome_setor
                            )
                        elif "grupo" in ref:
                            nome_grupo = str(ref.get("grupo", "")).strip()
                            alvo_uid_encontrado = mapa_grupos.get(nome_grupo) or mapa_setores.get(
                                nome_grupo
                            )

                        if alvo_uid_encontrado:
                            alvo_uid = alvo_uid_encontrado
                            _inserir_ou_mover_para_posicao(ref, "alvo_uid", alvo_uid, 0)
                            modificado_md = True

                    # Converte pontos_uids se ausente
                    if "pontos_uids" not in ref or ref.get("pontos_uids") is None:
                        ids_locais = ref.get("ids", [])
                        if isinstance(ids_locais, list):
                            pontos_uids = [poi_id_para_uid.get(str(pid), pid) for pid in ids_locais]
                            _inserir_ou_mover_para_posicao(ref, "pontos_uids", pontos_uids, 0)
                            modificado_md = True

                    # Remove campos legados ids e indice_mapa_alvo
                    if "ids" in ref:
                        del ref["ids"]
                        modificado_md = True
                    if "indice_mapa_alvo" in ref:
                        del ref["indice_mapa_alvo"]
                        modificado_md = True

                    # Remove obrigatoriamente campos textuais legados se alvo_uid foi resolvido
                    if validar_uid(str(ref.get("alvo_uid") or "")):
                        if "escalada" in ref:
                            del ref["escalada"]
                            modificado_md = True
                        if "setor" in ref:
                            del ref["setor"]
                            modificado_md = True
                        if "grupo" in ref:
                            del ref["grupo"]
                            modificado_md = True

                    # Garante posicionamento canônico: alvo_uid na pos 0 e pontos_uids na pos 1
                    if "alvo_uid" in ref and "pontos_uids" in ref:
                        chaves_ref = list(ref.keys())
                        if len(chaves_ref) >= 2 and (
                            chaves_ref[0] != "alvo_uid" or chaves_ref[1] != "pontos_uids"
                        ):
                            _inserir_ou_mover_para_posicao(
                                ref, "pontos_uids", ref["pontos_uids"], 0
                            )
                            _inserir_ou_mover_para_posicao(ref, "alvo_uid", ref["alvo_uid"], 0)
                            modificado_md = True

        # Salva o arquivo apenas se houve modificações reais
        if modificado_md:
            if not persistir_no_disco or salvar_md_com_frontmatter(md_path, dados, corpo):
                houve_modificacao = True

    return houve_modificacao
