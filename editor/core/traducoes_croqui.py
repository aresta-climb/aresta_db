# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca pura central de traduções offline-first de croquis (PEA-0023).

Concentra em uma única fonte de verdade:
- Catálogo oficial de 9 idiomas em tags IETF BCP 47 (`pt-BR`, `en`, `es`, `fr`, `de`, `it`, `nl`, `ja`, `ar`),
  normalização/negociação hierárquica BCP 47 e rótulos autônimos;
- Cálculo determinístico de `hash_origem` sobre texto bruto pré-tabela de imagens;
- Extração canônica de campos traduzíveis (matriz de 10 entidades da PEA-0023);
- Validação fail-fast de integridade Markdown (links e imagens) e schema dos sidecars `i18n/<locale>.yaml`;
- Compilação para `PacoteTraducaoCroqui` (Protobuf) e diagnóstico unificado para GUI, Painel e MCP.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from google.protobuf.message import Message

from aresta_api.openapi.generated.python.idiomas_oficiais import CATALOGO_IDIOMAS_OFICIAIS_ARESTA
from aresta_api.proto.generated import traducao_croqui_pb2
from editor.core.serializacao_util import (
    carregar_yaml,
    escrever_texto_se_modificado,
    serializar_yaml,
)
from scripts.markdown_frontmatter_lib import (
    parse_md_com_frontmatter,
    parse_texto_md_com_frontmatter,
)

IDIOMAS_SUPORTADOS: tuple[str, ...] = tuple(
    item.codigo_bcp47 for item in CATALOGO_IDIOMAS_OFICIAIS_ARESTA
)
IDIOMAS_SUPORTADOS_SET: frozenset[str] = frozenset(IDIOMAS_SUPORTADOS)

NOMES_AUTONIMOS_IDIOMAS: dict[str, str] = {
    item.codigo_bcp47: item.nome_autonimo for item in CATALOGO_IDIOMAS_OFICIAIS_ARESTA
}

_CODIGOS_BASE_RTL: frozenset[str] = frozenset(
    item.codigo_base for item in CATALOGO_IDIOMAS_OFICIAIS_ARESTA if item.eh_rtl
)

ORIGENS_TRADUCAO: frozenset[str] = frozenset({"ia", "humano"})
TAMANHO_HASH_ORIGEM: int = 16
IDIOMA_ORIGINAL_PADRAO: str = next(
    item.codigo_bcp47 for item in CATALOGO_IDIOMAS_OFICIAIS_ARESTA if item.codigo_base == "pt"
)

_REGEX_BCP47 = re.compile(
    r"^[A-Za-z]{2,3}(?:-[A-Za-z]{4})?(?:-(?:[A-Za-z]{2}|\d{3}))?(?:-(?:[A-Za-z0-9]{5,8}|\d[A-Za-z0-9]{3}))*$"
)
_REGEX_HEX_HASH = re.compile(r"^[0-9a-f]{8,64}$")
_REGEX_BLOCO_CODIGO = re.compile(r"```[\s\S]*?```|~~~[\s\S]*?~~~")
_REGEX_CODIGO_INLINE = re.compile(r"`[^`\n]+`")
_REGEX_IMAGEM_TABELA = re.compile(r"!\[(.*?)\]\((.*?)\)")

_CHAVES_TOPO_SIDECAR: frozenset[str] = frozenset({"idioma", "entidades"})
_CHAVES_ENTRADA_SIDECAR: frozenset[str] = frozenset({"texto", "hash_origem", "origem"})


class ErroValidacaoTraducao(ValueError):
    """Erro fail-fast levantado quando um sidecar, idioma ou tradução Markdown viola o contrato."""


@dataclass(frozen=True)
class CampoOriginalTraduzivel:
    """Representa um único campo textual traduzível no idioma original do croqui."""

    uid: str
    campo: str
    tipo_entidade: str
    contexto_legivel: str
    texto_original: str
    hash_origem: str
    eh_markdown: bool = False
    aplica_tabela_imagens: bool = False


@dataclass(frozen=True)
class EntradaTraducao:
    """Valor traduzido de um campo em um sidecar `i18n/<locale>.yaml`."""

    texto: str
    hash_origem: str
    origem: str  # "ia" ou "humano"


@dataclass(frozen=True)
class SidecarTraducao:
    """Conteúdo validado de um arquivo `database/<croqui_id>/i18n/<locale>.yaml`."""

    idioma: str
    entidades: dict[str, dict[str, EntradaTraducao]]


@dataclass(frozen=True)
class ItemDiagnosticoTraducao:
    """Estado de cobertura de um par `(uid, campo)` em um idioma-alvo específico."""

    uid: str
    campo: str
    tipo_entidade: str
    contexto_legivel: str
    idioma: str
    status: str  # "faltando", "desatualizada", "ia", "humano"
    texto_original: str
    hash_origem: str
    eh_markdown: bool
    traducao_atual: str = ""
    traducao_anterior: str = ""
    origem_anterior: str = ""


@dataclass(frozen=True)
class ResumoIdiomaTraducao:
    """Contagem leve de cobertura de tradução para um único idioma-alvo."""

    idioma: str
    total: int
    atualizados: int
    desatualizados: int
    faltando: int


@dataclass(frozen=True)
class RelatorioTraducoesCroqui:
    """Diagnóstico consolidado das traduções de um croqui nos 8 idiomas-alvo."""

    idioma_original: str
    idiomas_alvo: tuple[str, ...]
    total_campos: int
    total_esperado: int
    atualizados: int
    desatualizados: int
    faltando: int
    itens: tuple[ItemDiagnosticoTraducao, ...]
    chaves_orfas: tuple[tuple[str, str, str], ...]


@dataclass(frozen=True)
class ChaveCampoTraduzivel:
    """Identificação canônica `(uid, campo)` de um campo traduzível em uma mensagem Protobuf."""

    uid: str
    campo: str
    contexto_legivel: str
    eh_markdown: bool = False


@dataclass(frozen=True)
class ItemIdiomaCampoInline:
    """Estado de tradução de um único campo em um idioma-alvo específico."""

    idioma: str
    status: str  # "faltando", "desatualizada", "ia", "humano"
    texto_traduzido: str = ""
    origem: str = ""
    traducao_anterior: str = ""
    origem_anterior: str = ""


@dataclass(frozen=True)
class DiagnosticoCampoInline:
    """Diagnóstico O(8) de cobertura de tradução para um único campo nos idiomas-alvo."""

    idioma_original: str
    uid: str
    campo: str
    itens: tuple[ItemIdiomaCampoInline, ...]
    atualizados: int
    desatualizados: int
    faltando: int
    total_idiomas: int


_SECOES_PAGINAS_TRADUZIVEIS: tuple[str, ...] = ("regras", "explorar", "comunidade")

_CAMPOS_TRADUZIVEIS_DIRETOS: dict[str, dict[str, tuple[str, bool]]] = {
    "Croqui": {"resumo": ("Resumo", False)},
    "PaginaTexto": {"titulo": ("título", False), "subtitulo": ("subtítulo", False)},
    "Grupo": {"descricao": ("Descrição", True)},
    "Setor": {"descricao": ("Descrição", True)},
    "PontoDeInteresse": {"texto_visivel": ("POI", False)},
    "Estacionamento": {"nome": ("nome", False), "descricao": ("descrição", False)},
    "TrechoNavegacao": {"nome": ("nome", False)},
    "MarcoNavegacao": {"titulo": ("título", False), "descricao": ("descrição", False)},
    "Patrocinador": {"mensagem": ("mensagem", False)},
}

_CAMPOS_ESCALADA_POR_MENSAGEM: dict[str, frozenset[str]] = {
    "ViaEsportiva": frozenset({"descricao", "tipo_ancoragem"}),
    "ViaMovel": frozenset({"descricao", "protecoes_moveis", "tipo_ancoragem"}),
    "Boulder": frozenset({"descricao"}),
    "ViaMultiplasEnfiadas": frozenset({"descricao", "equipamento_recomendado"}),
    "Highline": frozenset({"descricao", "descricao_acesso", "descricao_ancoragem"}),
}


def normalizar_tag_bcp47(tag: str) -> str:
    """Normaliza uma tag IETF BCP 47 (`lang[-Script][-REGION]`) para capitalização canônica ou `''` se inválida."""
    bruto = str(tag or "").strip().replace("_", "-")
    if not bruto or not _REGEX_BCP47.match(bruto):
        return ""
    partes = bruto.split("-")
    saida: list[str] = [partes[0].lower()]
    for subtag in partes[1:]:
        if len(subtag) == 4 and subtag.isalpha():
            saida.append(subtag[0].upper() + subtag[1:].lower())
        elif (len(subtag) == 2 and subtag.isalpha()) or (len(subtag) == 3 and subtag.isdigit()):
            saida.append(subtag.upper())
        else:
            saida.append(subtag.lower())
    return "-".join(saida)


def resolver_idioma_suportado(codigo: str) -> str | None:
    """
    Resolve uma tag BCP 47 para o idioma oficial correspondente em `IDIOMAS_SUPORTADOS`
    via negociação hierárquica (ex.: `pt-BR` → `pt-BR`, `pt-PT` ou `pt` → `pt-BR`, `en-US` → `en`).
    """
    norm = normalizar_tag_bcp47(codigo)
    if not norm:
        return None
    partes = norm.lower().split("-")
    mapa_exato = {cod.lower(): cod for cod in IDIOMAS_SUPORTADOS}
    mapa_base = {cod.split("-")[0].lower(): cod for cod in IDIOMAS_SUPORTADOS}
    for tamanho in range(len(partes), 0, -1):
        candidato = "-".join(partes[:tamanho])
        if candidato in mapa_exato:
            return mapa_exato[candidato]
        if tamanho == 1 and candidato in mapa_base:
            return mapa_base[candidato]
    return None


def idioma_eh_rtl(idioma: str) -> bool:
    """Retorna True quando o idioma pertence ao conjunto RTL oficial de `aresta_api`."""
    return normalizar_tag_bcp47(idioma).split("-", 1)[0] in _CODIGOS_BASE_RTL


def rotulo_idioma(codigo: str) -> str:
    """Retorna o rótulo padronizado `SIGLA · Autônimo` sem bandeiras (ex.: `PT · Português`, `JA · 日本語`)."""
    norm = normalizar_tag_bcp47(codigo) or str(codigo or "").strip()
    if norm in NOMES_AUTONIMOS_IDIOMAS:
        sigla = norm.split("-")[0].upper()
        return f"{sigla} · {NOMES_AUTONIMOS_IDIOMAS[norm]}"
    return f"{norm.upper()} · {norm}"


def validar_idioma_original(idioma: str) -> str:
    """Valida e normaliza `Croqui.idioma_original` como tag IETF BCP 47 canônica."""
    norm = normalizar_tag_bcp47(idioma)
    if not norm:
        raise ErroValidacaoTraducao(
            f"Idioma original inválido (esperada tag BCP 47 válida, ex.: 'pt-BR', 'en', 'fr'): '{idioma}'."
        )
    return norm


def idiomas_alvo_para(idioma_original: str) -> tuple[str, ...]:
    """
    Retorna os idiomas-alvo oficiais diferentes do `idioma_original` (via negociação hierárquica BCP 47).

    Quando `idioma_original` pertence (ou negocia) para um dos 9 idiomas oficiais (ex.: `pt-BR` ou `pt-PT`),
    retorna os outros 8 idiomas-alvo; quando pertence a um idioma fora dos 9 (ex.: `ca` ou `zh-Hans`),
    retorna todos os 9 idiomas oficiais.
    """
    orig = validar_idioma_original(idioma_original)
    equivalente = resolver_idioma_suportado(orig)
    return tuple(cod for cod in IDIOMAS_SUPORTADOS if cod != equivalente)


def normalizar_texto_origem(texto: str) -> str:
    """Normaliza quebras de linha e espaços à direita para cálculo determinístico de hash."""
    unificado = texto.replace("\r\n", "\n").replace("\r", "\n")
    linhas = [linha.rstrip() for linha in unificado.split("\n")]
    return "\n".join(linhas).strip()


def calcular_hash_origem(texto: str) -> str:
    """Calcula a assinatura curta determinística (16 hex chars) do SHA-256 UTF-8 do texto bruto."""
    normalizado = normalizar_texto_origem(texto)
    return hashlib.sha256(normalizado.encode("utf-8")).hexdigest()[:TAMANHO_HASH_ORIGEM]


def _aplicar_tabela_nas_imagens_padrao(texto_md: str) -> str:
    """Replica a transformação canônica de legendas de imagem usada por `compilar_croqui`."""
    matches = list(_REGEX_IMAGEM_TABELA.finditer(texto_md))
    resultado = texto_md
    for match in reversed(matches):
        alt_text = match.group(1).strip()
        img_path = match.group(2)
        start, end = match.span()
        if alt_text:
            if start >= 2 and resultado[start - 2 : start] == "| ":
                continue
            nova_tag = f"| ![{alt_text}]({img_path}) |\n| :--: |\n| *{alt_text}* |"
            resultado = resultado[:start] + nova_tag + resultado[end:]
    return resultado


def _extrair_destinos_markdown(texto: str) -> tuple[Counter[str], Counter[str]]:
    """
    Extrai multiconjuntos `(imagens, links)` de destinos em Markdown, ignorando spans/blocos de código
    e tratando corretamente parênteses balanceados em URLs (ex.: Wikipedia) e títulos opcionais.
    """
    limpo = _REGEX_BLOCO_CODIGO.sub("", texto)
    limpo = _REGEX_CODIGO_INLINE.sub("", limpo)

    imagens: Counter[str] = Counter()
    links: Counter[str] = Counter()
    i = 0
    n = len(limpo)

    while i < n:
        ch = limpo[i]
        eh_imagem = ch == "!" and i + 1 < n and limpo[i + 1] == "["
        if not eh_imagem and ch != "[":
            i += 1
            continue

        pos_colchete = i + 1 if eh_imagem else i
        fim_rotulo = limpo.find("]", pos_colchete + 1)
        if fim_rotulo == -1 or fim_rotulo + 1 >= n or limpo[fim_rotulo + 1] != "(":
            i += 1
            continue

        # Percorre o destino tratando parênteses aninhados balanceados
        cursor = fim_rotulo + 2
        profundidade = 1
        while cursor < n and profundidade > 0:
            c = limpo[cursor]
            if c == "(":
                profundidade += 1
            elif c == ")":
                profundidade -= 1
            cursor += 1

        if profundidade != 0:
            i += 1
            continue

        bruto = limpo[fim_rotulo + 2 : cursor - 1].strip()
        destino = bruto.split(None, 1)[0] if bruto else ""
        if destino.startswith("<") and destino.endswith(">"):
            destino = destino[1:-1].strip()

        if eh_imagem:
            imagens[destino] += 1
        else:
            links[destino] += 1

        i = cursor

    return imagens, links


def validar_integridade_markdown(texto_original: str, texto_traduzido: str) -> None:
    """
    Garante que a tradução preservou integralmente todos os caminhos de imagens (`![...](...)`)
    e URLs de links (`[...](...)`) presentes no texto original.
    """
    imgs_orig, links_orig = _extrair_destinos_markdown(texto_original)
    imgs_trad, links_trad = _extrair_destinos_markdown(texto_traduzido)

    if imgs_orig != imgs_trad:
        raise ErroValidacaoTraducao(
            f"Integridade de imagens Markdown violada: esperado {dict(imgs_orig)}, obtido {dict(imgs_trad)}."
        )
    if links_orig != links_trad:
        raise ErroValidacaoTraducao(
            f"Integridade de links Markdown violada: esperado {dict(links_orig)}, obtido {dict(links_trad)}."
        )


def _dicts(itens: Any) -> list[Mapping[str, Any]]:
    """Retorna somente os itens que são mapeamentos de uma lista opcional."""
    return [item for item in itens if isinstance(item, Mapping)] if isinstance(itens, list) else []


def _resolver_arquivo_markdown(
    arq_md: Any,
    croqui_path: Path | None,
    cache_md: Mapping[str, Any] | None,
) -> str:
    """Extrai texto bruto (sem frontmatter) de um campo `ArquivoMarkdown` inline ou por `caminho`."""
    if not isinstance(arq_md, Mapping):
        return ""
    conteudo = arq_md.get("conteudo")
    if isinstance(conteudo, str) and conteudo.strip():
        return conteudo
    caminho = arq_md.get("caminho")
    if isinstance(caminho, str) and caminho.strip():
        rel = caminho.strip()
        if cache_md is not None and rel in cache_md:
            entrada_cache = cache_md[rel]
            if isinstance(entrada_cache, tuple) and len(entrada_cache) == 2:
                return str(entrada_cache[1])
            _, corpo = parse_texto_md_com_frontmatter(str(entrada_cache))
            return corpo
        if croqui_path is not None:
            arq = croqui_path / rel
            if arq.is_file():
                _, corpo = parse_md_com_frontmatter(arq)
                return corpo
    return ""


def _resolver_arquivo_estruturado(
    envelope: Any,
    croqui_path: Path | None,
    cache_md: Mapping[str, Any] | None = None,
) -> Mapping[str, Any] | None:
    """
    Resolve um envelope Protobuf `oneof { caminho, conteudo }` (YAML ou Markdown com
    frontmatter YAML como `setor.md`, `grupo.md`, `mapas_gerais.md` ou `mapa_navegacao.yaml`)
    para um dicionário unificado. Em arquivos `.md`, o corpo Markdown alimenta `descricao`
    quando ausente no frontmatter, preservando paridade exata com `preparar_submissao_lib`.
    """
    if not isinstance(envelope, Mapping):
        return None
    conteudo = envelope.get("conteudo")
    if isinstance(conteudo, Mapping):
        return conteudo
    caminho = envelope.get("caminho")
    if not isinstance(caminho, str) or not caminho.strip():
        return None

    rel = caminho.strip()
    if cache_md is not None and rel in cache_md:
        entrada = cache_md[rel]
        if isinstance(entrada, tuple) and len(entrada) == 2:
            meta, corpo = entrada[0], str(entrada[1])
        else:
            meta, corpo = parse_texto_md_com_frontmatter(str(entrada))
        if isinstance(meta, Mapping):
            resultado = dict(meta)
            if corpo.strip() and not resultado.get("descricao"):
                resultado["descricao"] = corpo
            return resultado

    if croqui_path is None:
        return None

    arq = croqui_path / rel
    if not arq.is_file():
        return None

    if arq.suffix.lower() == ".md":
        meta, corpo = parse_md_com_frontmatter(arq)
        if not isinstance(meta, Mapping):
            return None
        resultado = dict(meta)
        if corpo.strip() and not resultado.get("descricao"):
            resultado["descricao"] = corpo
        return resultado

    carregado = carregar_yaml(arq.read_text(encoding="utf-8"))
    if isinstance(carregado, Mapping):
        return carregado
    return None


def _desembrulhar_proxy(obj: Any) -> Any:
    """Desembrulha `ReadOnlyProxy` sem copiar a árvore Protobuf."""
    if type(obj).__name__ == "ReadOnlyProxy":
        return object.__getattribute__(obj, "_obj")
    return obj


def _projetar_mapas_proto(mapas: Any) -> list[dict[str, Any]]:
    """Extrai somente `uid` e `texto_visivel` dos POIs de mapas Protobuf (sem splines/geometrias)."""
    saida: list[dict[str, Any]] = []
    for mapa in mapas:
        pois = [
            {"uid": poi.uid, "texto_visivel": poi.texto_visivel}
            for poi in mapa.pontos_de_interesse
            if poi.texto_visivel
        ]
        if pois:
            saida.append({"pontos_de_interesse": pois})
    return saida


def _projetar_escalada_proto(esc: Any) -> dict[str, Any]:
    """Extrai apenas os campos textuais traduzíveis de uma `Escalada` Protobuf."""
    item: dict[str, Any] = {"uid": esc.uid}
    mod_nome = esc.WhichOneof("tipo")
    if mod_nome == "via_esportiva":
        v = esc.via_esportiva
        item["via_esportiva"] = {
            "nome": v.nome,
            "descricao": v.descricao,
            "tipo_ancoragem": v.tipo_ancoragem,
        }
    elif mod_nome == "via_movel":
        v = esc.via_movel
        item["via_movel"] = {
            "nome": v.nome,
            "descricao": v.descricao,
            "protecoes_moveis": v.protecoes_moveis,
            "tipo_ancoragem": v.tipo_ancoragem,
        }
    elif mod_nome == "boulder":
        v = esc.boulder
        item["boulder"] = {"nome": v.nome, "descricao": v.descricao}
    elif mod_nome == "via_multiplas_enfiadas":
        v = esc.via_multiplas_enfiadas
        item["via_multiplas_enfiadas"] = {
            "nome": v.nome,
            "descricao": v.descricao,
            "equipamento_recomendado": v.equipamento_recomendado,
            "enfiadas": [_projetar_escalada_proto(e) for e in v.enfiadas],
        }
    elif mod_nome == "highline":
        v = esc.highline
        item["highline"] = {
            "nome": v.nome,
            "descricao": v.descricao,
            "descricao_acesso": v.descricao_acesso,
            "descricao_ancoragem": v.descricao_ancoragem,
        }
    mapas_esc = _projetar_mapas_proto(esc.mapas)
    if mapas_esc:
        item["mapas"] = mapas_esc
    return item


def _projetar_arquivo_markdown_proto(arq_md: Any) -> dict[str, Any]:
    tipo = arq_md.WhichOneof("arquivo")
    if tipo == "conteudo":
        return {"conteudo": arq_md.conteudo}
    if tipo == "caminho":
        return {"caminho": arq_md.caminho}
    return {}


def _projetar_setor_proto(arq_setor: Any) -> dict[str, Any]:
    tipo = arq_setor.WhichOneof("arquivo")
    if tipo == "caminho":
        return {"caminho": arq_setor.caminho}
    if tipo == "conteudo":
        s = arq_setor.conteudo
        return {
            "conteudo": {
                "uid": s.uid,
                "nome": s.nome,
                "descricao": s.descricao,
                "mapas": _projetar_mapas_proto(s.mapas),
                "escaladas": [_projetar_escalada_proto(e) for e in s.escaladas],
            }
        }
    return {}


def _projetar_croqui_proto(croqui_msg: Any) -> dict[str, Any]:
    """
    Projeta em `< 1 ms` somente os campos textuais/UIDs da matriz canônica a partir de uma
    mensagem Protobuf `Croqui`, sem invocar `MessageToDict` sobre `malha_estrada`,
    `base_vetorial`, `pontos` GPS, splines ou `curadoria_betas`.
    """
    dados: dict[str, Any] = {
        "uid": croqui_msg.uid,
        "id": croqui_msg.id,
        "nome": croqui_msg.nome,
        "idioma_original": croqui_msg.idioma_original,
        "resumo": croqui_msg.resumo,
    }

    if croqui_msg.HasField("paginas"):
        paginas_dict: dict[str, Any] = {}
        for secao in ("regras", "explorar", "comunidade"):
            if croqui_msg.paginas.HasField(secao):
                sec_msg = getattr(croqui_msg.paginas, secao)
                sec_dict: dict[str, Any] = {}
                if sec_msg.HasField("conteudo"):
                    sec_dict["conteudo"] = _projetar_arquivo_markdown_proto(sec_msg.conteudo)
                if sec_msg.subpaginas:
                    sec_dict["subpaginas"] = [
                        {
                            "uid": sub.uid,
                            "titulo": sub.titulo,
                            "subtitulo": sub.subtitulo,
                            "conteudo": _projetar_arquivo_markdown_proto(sub.conteudo)
                            if sub.HasField("conteudo")
                            else {},
                        }
                        for sub in sec_msg.subpaginas
                    ]
                paginas_dict[secao] = sec_dict
        dados["paginas"] = paginas_dict

    if croqui_msg.HasField("mapas_gerais"):
        mg = croqui_msg.mapas_gerais
        tipo_mg = mg.WhichOneof("arquivo")
        if tipo_mg == "conteudo":
            dados["mapas_gerais"] = {
                "conteudo": {"mapas": _projetar_mapas_proto(mg.conteudo.mapas)}
            }
        elif tipo_mg == "caminho":
            dados["mapas_gerais"] = {"caminho": mg.caminho}

    if croqui_msg.setores_ou_grupos:
        sgs: list[dict[str, Any]] = []
        for sg in croqui_msg.setores_ou_grupos:
            tipo_sg = sg.WhichOneof("tipo")
            if tipo_sg == "setor":
                sgs.append({"setor": _projetar_setor_proto(sg.setor)})
            elif tipo_sg == "grupo":
                tipo_g = sg.grupo.WhichOneof("arquivo")
                if tipo_g == "caminho":
                    sgs.append({"grupo": {"caminho": sg.grupo.caminho}})
                elif tipo_g == "conteudo":
                    g = sg.grupo.conteudo
                    sgs.append(
                        {
                            "grupo": {
                                "conteudo": {
                                    "uid": g.uid,
                                    "nome": g.nome,
                                    "descricao": g.descricao,
                                    "mapas": _projetar_mapas_proto(g.mapas),
                                    "setores": [_projetar_setor_proto(st) for st in g.setores],
                                }
                            }
                        }
                    )
        dados["setores_ou_grupos"] = sgs

    if croqui_msg.HasField("mapa_navegacao"):
        mn = croqui_msg.mapa_navegacao
        tipo_mn = mn.WhichOneof("arquivo")
        if tipo_mn == "caminho":
            dados["mapa_navegacao"] = {"caminho": mn.caminho}
        elif tipo_mn == "conteudo":
            c = mn.conteudo
            dados["mapa_navegacao"] = {
                "conteudo": {
                    "estacionamentos": [
                        {"uid": e.uid, "nome": e.nome, "descricao": e.descricao}
                        for e in c.estacionamentos
                    ],
                    "trechos": [{"uid": t.uid, "nome": t.nome} for t in c.trechos],
                    "marcos": [
                        {"uid": m.uid, "titulo": m.titulo, "descricao": m.descricao}
                        for m in c.marcos
                    ],
                }
            }

    if croqui_msg.patrocinadores:
        dados["patrocinadores"] = [
            {"uid": p.uid, "nome": p.nome, "mensagem": p.mensagem}
            for p in croqui_msg.patrocinadores
        ]

    return dados


def _desembrulhar_dados_croqui(
    dados_croqui: Mapping[str, Any] | Message | Any,
) -> Mapping[str, Any]:
    """Retorna Mapping diretamente ou projeta mensagem Protobuf/ReadOnlyProxy sem `MessageToDict`."""
    if isinstance(dados_croqui, Mapping):
        return dados_croqui
    return _projetar_croqui_proto(_desembrulhar_proxy(dados_croqui))


def extrair_campos_traduziveis_croqui(
    dados_croqui: Mapping[str, Any] | Message,
    *,
    croqui_path: Path | None = None,
    cache_md: Mapping[str, Any] | None = None,
) -> list[CampoOriginalTraduzivel]:
    """
    Extrai em ordem determinística todos os campos textuais não vazios cobertos pela matriz
    canônica da PEA-0023 (10 entidades), preservando nomes próprios sem tradução.
    """
    dados = _desembrulhar_dados_croqui(dados_croqui)

    campos: list[CampoOriginalTraduzivel] = []

    def _adicionar(
        uid: str,
        campo: str,
        tipo_entidade: str,
        contexto_legivel: str,
        texto: Any,
        *,
        eh_markdown: bool = False,
        aplica_tabela_imagens: bool = False,
    ) -> None:
        uid_limpo = str(uid or "").strip()
        if not uid_limpo or not isinstance(texto, str) or not texto.strip():
            return
        campos.append(
            CampoOriginalTraduzivel(
                uid=uid_limpo,
                campo=campo,
                tipo_entidade=tipo_entidade,
                contexto_legivel=contexto_legivel,
                texto_original=texto,
                hash_origem=calcular_hash_origem(texto),
                eh_markdown=eh_markdown,
                aplica_tabela_imagens=aplica_tabela_imagens,
            )
        )

    def _coletar_pois_mapas(lista_mapas: Any, prefixo_ctx: str) -> None:
        for idx_mapa, mapa in enumerate(_dicts(lista_mapas), 1):
            for poi in _dicts(mapa.get("pontos_de_interesse")):
                _adicionar(
                    str(poi.get("uid") or ""),
                    "texto_visivel",
                    "PontoDeInteresse",
                    f"{prefixo_ctx} · Mapa {idx_mapa} · POI",
                    poi.get("texto_visivel"),
                )

    def _coletar_escalada(esc: Mapping[str, Any], prefixo_ctx: str) -> None:
        esc_uid = str(esc.get("uid") or "")
        for chave_mod, campos_mod in (
            ("via_esportiva", ("descricao", "tipo_ancoragem")),
            (
                "via_movel",
                ("descricao", "protecoes_moveis", "equipamento_recomendado", "tipo_ancoragem"),
            ),
            ("boulder", ("descricao",)),
            (
                "via_multiplas_enfiadas",
                ("descricao", "protecoes_moveis", "equipamento_recomendado", "tipo_ancoragem"),
            ),
            ("highline", ("descricao", "descricao_acesso", "descricao_ancoragem")),
        ):
            mod = esc.get(chave_mod)
            if not isinstance(mod, Mapping):
                continue
            nome_esc = str(mod.get("nome") or esc_uid or "Escalada")
            ctx = f"{prefixo_ctx} › {nome_esc}"
            for nome_campo in campos_mod:
                _adicionar(
                    esc_uid,
                    nome_campo,
                    "Escalada",
                    f"{ctx} ({nome_campo})",
                    mod.get(nome_campo),
                    eh_markdown=(nome_campo == "descricao"),
                )
            if chave_mod == "via_multiplas_enfiadas":
                for idx_enf, enf in enumerate(_dicts(mod.get("enfiadas")), 1):
                    _coletar_escalada(enf, f"{ctx} › Enfiada {idx_enf}")
        _coletar_pois_mapas(esc.get("mapas"), f"{prefixo_ctx} · Escalada")

    def _coletar_setor(setor: Mapping[str, Any], prefixo_ctx: str) -> None:
        s_uid = str(setor.get("uid") or "")
        s_nome = str(setor.get("nome") or s_uid or "Setor")
        ctx = f"{prefixo_ctx} › {s_nome}" if prefixo_ctx else s_nome
        _adicionar(
            s_uid,
            "descricao",
            "Setor",
            f"Setor {ctx}",
            setor.get("descricao"),
            eh_markdown=True,
            aplica_tabela_imagens=True,
        )
        _coletar_pois_mapas(setor.get("mapas"), f"Setor {ctx}")
        for esc in _dicts(setor.get("escaladas")):
            _coletar_escalada(esc, ctx)

    def _coletar_elementos(elementos: Any, prefixo_ctx: str) -> None:
        for elem in _dicts(elementos):
            if "grupo" in elem:
                grupo = _resolver_arquivo_estruturado(elem.get("grupo"), croqui_path, cache_md)
                if grupo is not None:
                    g_uid = str(grupo.get("uid") or "")
                    g_nome = str(grupo.get("nome") or g_uid or "Grupo")
                    ctx = f"{prefixo_ctx} › {g_nome}" if prefixo_ctx else g_nome
                    _adicionar(
                        g_uid,
                        "descricao",
                        "Grupo",
                        f"Grupo {ctx}",
                        grupo.get("descricao"),
                        eh_markdown=True,
                        aplica_tabela_imagens=True,
                    )
                    _coletar_pois_mapas(grupo.get("mapas"), f"Grupo {ctx}")
                    for arq_setor in _dicts(grupo.get("setores")):
                        setor_filho = _resolver_arquivo_estruturado(
                            arq_setor, croqui_path, cache_md
                        )
                        if setor_filho is not None:
                            _coletar_setor(setor_filho, ctx)
            if "setor" in elem:
                setor = _resolver_arquivo_estruturado(elem.get("setor"), croqui_path, cache_md)
                if setor is not None:
                    _coletar_setor(setor, prefixo_ctx)

    # 1. Raiz do Croqui e PaginasCroqui
    croqui_uid = str(dados.get("uid") or "")
    croqui_nome = str(dados.get("nome") or dados.get("id") or "Croqui")
    _adicionar(croqui_uid, "resumo", "Croqui", f"{croqui_nome} · Resumo", dados.get("resumo"))

    paginas = dados.get("paginas")
    if isinstance(paginas, Mapping):
        for secao in ("regras", "explorar", "comunidade"):
            secao_dados = paginas.get(secao)
            if not isinstance(secao_dados, Mapping):
                continue
            texto_base = _resolver_arquivo_markdown(
                secao_dados.get("conteudo"), croqui_path, cache_md
            )
            _adicionar(
                croqui_uid,
                f"paginas.{secao}.conteudo",
                "Croqui",
                f"{croqui_nome} · Página {secao.capitalize()}",
                texto_base,
                eh_markdown=True,
                aplica_tabela_imagens=True,
            )
            for sub in _dicts(secao_dados.get("subpaginas")):
                p_uid = str(sub.get("uid") or "")
                p_rotulo = str(sub.get("titulo") or p_uid or "Subpágina")
                _adicionar(
                    p_uid,
                    "titulo",
                    "PaginaTexto",
                    f"Página {secao.capitalize()} › {p_rotulo} (título)",
                    sub.get("titulo"),
                )
                _adicionar(
                    p_uid,
                    "subtitulo",
                    "PaginaTexto",
                    f"Página {secao.capitalize()} › {p_rotulo} (subtítulo)",
                    sub.get("subtitulo"),
                )
                texto_sub = _resolver_arquivo_markdown(sub.get("conteudo"), croqui_path, cache_md)
                _adicionar(
                    p_uid,
                    "conteudo",
                    "PaginaTexto",
                    f"Página {secao.capitalize()} › {p_rotulo}",
                    texto_sub,
                    eh_markdown=True,
                    aplica_tabela_imagens=True,
                )

    # 2. Mapas Gerais (POIs com texto_visivel)
    mapas_gerais = _resolver_arquivo_estruturado(dados.get("mapas_gerais"), croqui_path, cache_md)
    if mapas_gerais is not None:
        _coletar_pois_mapas(mapas_gerais.get("mapas"), "Mapas Gerais")

    # 3. Grupos, Setores e Escaladas
    _coletar_elementos(dados.get("setores_ou_grupos"), "")

    # 4. Mapa de Navegação (Estacionamento, TrechoNavegacao, MarcoNavegacao)
    mapa_nav = _resolver_arquivo_estruturado(dados.get("mapa_navegacao"), croqui_path, cache_md)
    if mapa_nav is not None:
        for idx_est, est in enumerate(_dicts(mapa_nav.get("estacionamentos")), 1):
            e_uid = str(est.get("uid") or "")
            e_nome = str(est.get("nome") or f"Estacionamento {idx_est}")
            _adicionar(
                e_uid, "nome", "Estacionamento", f"Estacionamento {e_nome} (nome)", est.get("nome")
            )
            _adicionar(
                e_uid,
                "descricao",
                "Estacionamento",
                f"Estacionamento {e_nome} (descrição)",
                est.get("descricao"),
            )
        for idx_tr, trecho in enumerate(_dicts(mapa_nav.get("trechos")), 1):
            _adicionar(
                str(trecho.get("uid") or ""),
                "nome",
                "TrechoNavegacao",
                f"Trecho {idx_tr} (nome)",
                trecho.get("nome"),
            )
        for idx_mc, marco in enumerate(_dicts(mapa_nav.get("marcos")), 1):
            m_uid = str(marco.get("uid") or "")
            m_tit = str(marco.get("titulo") or f"Marco {idx_mc}")
            _adicionar(
                m_uid, "titulo", "MarcoNavegacao", f"Marco {m_tit} (título)", marco.get("titulo")
            )
            _adicionar(
                m_uid,
                "descricao",
                "MarcoNavegacao",
                f"Marco {m_tit} (descrição)",
                marco.get("descricao"),
            )

    # 5. Patrocinadores
    for pat in _dicts(dados.get("patrocinadores")):
        p_nome = str(pat.get("nome") or "Patrocinador")
        _adicionar(
            str(pat.get("uid") or ""),
            "mensagem",
            "Patrocinador",
            f"Patrocinador {p_nome} (mensagem)",
            pat.get("mensagem"),
        )

    return campos


def sidecar_para_dict(sidecar: SidecarTraducao) -> dict[str, Any]:
    """Converte `SidecarTraducao` em dicionário determinístico ordenado pronto para YAML/JSON."""
    entidades_ord: dict[str, dict[str, dict[str, str]]] = {}
    for uid in sorted(sidecar.entidades.keys()):
        campos_map = sidecar.entidades[uid]
        if not campos_map:
            continue
        entidades_ord[uid] = {
            campo: {
                "texto": entrada.texto,
                "hash_origem": entrada.hash_origem,
                "origem": entrada.origem,
            }
            for campo, entrada in sorted(campos_map.items())
        }
    return {"idioma": sidecar.idioma, "entidades": entidades_ord}


def validar_dict_sidecar(
    dados: Any,
    *,
    idioma_esperado: str | None = None,
    idioma_original: str | None = None,
    origem_contexto: str = "sidecar",
) -> SidecarTraducao:
    """Valida fail-fast um dicionário de sidecar de tradução e retorna `SidecarTraducao`."""
    if not isinstance(dados, Mapping):
        raise ErroValidacaoTraducao(f"{origem_contexto}: conteúdo YAML deve ser um mapeamento.")

    chaves_extra = set(dados.keys()) - _CHAVES_TOPO_SIDECAR
    if chaves_extra:
        raise ErroValidacaoTraducao(
            f"{origem_contexto}: chaves desconhecidas no topo: {sorted(chaves_extra)}."
        )

    idioma = normalizar_tag_bcp47(str(dados.get("idioma") or ""))
    if idioma not in IDIOMAS_SUPORTADOS_SET:
        raise ErroValidacaoTraducao(
            f"{origem_contexto}: idioma '{dados.get('idioma')}' não suportado."
        )
    if idioma_esperado is not None and idioma != normalizar_tag_bcp47(idioma_esperado):
        raise ErroValidacaoTraducao(
            f"{origem_contexto}: idioma '{idioma}' diverge do nome esperado '{idioma_esperado}'."
        )
    if idioma_original is not None:
        orig_equiv = resolver_idioma_suportado(idioma_original)
        if orig_equiv is not None and idioma == orig_equiv:
            raise ErroValidacaoTraducao(
                f"{origem_contexto}: sidecar não pode ter o mesmo idioma do original ('{idioma}')."
            )

    entidades_raw = dados.get("entidades")
    if not isinstance(entidades_raw, Mapping):
        raise ErroValidacaoTraducao(f"{origem_contexto}: 'entidades' deve ser um mapeamento.")

    entidades: dict[str, dict[str, EntradaTraducao]] = {}
    for uid, campos_raw in entidades_raw.items():
        if not isinstance(uid, str) or not uid.strip() or not isinstance(campos_raw, Mapping):
            raise ErroValidacaoTraducao(f"{origem_contexto}: entrada da entidade '{uid}' inválida.")
        campos_ent: dict[str, EntradaTraducao] = {}
        for nome_campo, entrada_raw in campos_raw.items():
            if not isinstance(nome_campo, str) or not isinstance(entrada_raw, Mapping):
                raise ErroValidacaoTraducao(
                    f"{origem_contexto}: campo '{uid}.{nome_campo}' deve ser um mapeamento."
                )
            extras_ent = set(entrada_raw.keys()) - _CHAVES_ENTRADA_SIDECAR
            if extras_ent:
                raise ErroValidacaoTraducao(
                    f"{origem_contexto}: chaves desconhecidas em '{uid}.{nome_campo}': {sorted(extras_ent)}."
                )
            texto = entrada_raw.get("texto")
            if not isinstance(texto, str) or not texto.strip():
                raise ErroValidacaoTraducao(
                    f"{origem_contexto}: texto vazio em '{uid}.{nome_campo}'."
                )
            origem = str(entrada_raw.get("origem") or "").strip().lower()
            if origem not in ORIGENS_TRADUCAO:
                raise ErroValidacaoTraducao(
                    f"{origem_contexto}: origem inválida '{entrada_raw.get('origem')}' em '{uid}.{nome_campo}'."
                )
            hash_orig = str(entrada_raw.get("hash_origem") or "").strip().lower()
            if not _REGEX_HEX_HASH.match(hash_orig):
                raise ErroValidacaoTraducao(
                    f"{origem_contexto}: hash_origem inválido '{entrada_raw.get('hash_origem')}' em '{uid}.{nome_campo}'."
                )
            campos_ent[nome_campo] = EntradaTraducao(
                texto=texto,
                hash_origem=hash_orig,
                origem=origem,
            )
        entidades[uid] = campos_ent

    return SidecarTraducao(idioma=idioma, entidades=entidades)


def serializar_sidecar_traducao_yaml(sidecar: SidecarTraducao) -> str:
    """Serializa `SidecarTraducao` em YAML determinístico com cabeçalho SPDX ODbL-1.0."""
    return serializar_yaml(sidecar_para_dict(sidecar), incluir_cabecalho_spdx=True)


def salvar_sidecar_traducao(caminho_yaml: Path, sidecar: SidecarTraducao) -> bool:
    """Persiste `SidecarTraducao` com cabeçalho SPDX ODbL-1.0 apenas se houver mudança real."""
    caminho_yaml.parent.mkdir(parents=True, exist_ok=True)
    return escrever_texto_se_modificado(caminho_yaml, serializar_sidecar_traducao_yaml(sidecar))


def carregar_sidecar_traducao(
    caminho_yaml: Path,
    *,
    idioma_esperado: str | None = None,
    idioma_original: str | None = None,
) -> SidecarTraducao:
    """Lê e valida fail-fast um arquivo `i18n/<locale>.yaml` do disco."""
    try:
        dados = carregar_yaml(caminho_yaml.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ErroValidacaoTraducao(f"Erro ao ler YAML '{caminho_yaml.name}': {exc}") from exc
    return validar_dict_sidecar(
        dados,
        idioma_esperado=idioma_esperado,
        idioma_original=idioma_original,
        origem_contexto=caminho_yaml.name,
    )


def carregar_todos_sidecars_disco(
    croqui_dir: Path,
    *,
    idioma_original: str | None = None,
) -> dict[str, SidecarTraducao]:
    """Carrega e valida todos os sidecars existentes em `croqui_dir / 'i18n' / '*.yaml'`."""
    pasta_i18n = croqui_dir / "i18n"
    if not pasta_i18n.is_dir():
        return {}
    resultado: dict[str, SidecarTraducao] = {}
    for arq in sorted(pasta_i18n.glob("*.yaml")):
        locale = normalizar_tag_bcp47(arq.stem)
        if locale not in IDIOMAS_SUPORTADOS_SET or arq.stem != locale:
            raise ErroValidacaoTraducao(
                f"Arquivo de tradução com idioma não suportado: 'i18n/{arq.name}'."
            )
        resultado[locale] = carregar_sidecar_traducao(
            arq,
            idioma_esperado=locale,
            idioma_original=idioma_original,
        )
    return resultado


def compilar_pacote_traducao(
    croqui_uid: str,
    idioma_original: str,
    campos_originais: Sequence[CampoOriginalTraduzivel],
    sidecar: SidecarTraducao,
    *,
    transformador_markdown: Callable[[str], str] | None = None,
) -> traducao_croqui_pb2.PacoteTraducaoCroqui:
    """
    Valida e compila um `SidecarTraducao` no contrato binário enxuto `PacoteTraducaoCroqui`.

    Emite mapa direto `uid -> campo -> texto` e calcula `PrecomputadosTraducaoCroqui`
    (origem agregada do pacote e flag/contagem de desatualização). Entradas órfãs cujo
    `(uid, campo)` não exista mais em `campos_originais` são podadas silenciosamente.
    Aplica `transformador_markdown` somente nos campos Markdown marcados com
    `aplica_tabela_imagens=True`, mantendo `hash_origem` comparado sempre contra o texto
    bruto pré-tabela.
    """
    orig_valido = validar_idioma_original(idioma_original)
    if resolver_idioma_suportado(orig_valido) == sidecar.idioma:
        raise ErroValidacaoTraducao(
            f"Pacote de tradução '{sidecar.idioma}' não pode coincidir com idioma_original ('{orig_valido}')."
        )

    mapa_originais = {(c.uid, c.campo): c for c in campos_originais}
    transformar = (
        transformador_markdown
        if transformador_markdown is not None
        else _aplicar_tabela_nas_imagens_padrao
    )

    pacote = traducao_croqui_pb2.PacoteTraducaoCroqui(
        croqui_uid=croqui_uid,
        idioma=sidecar.idioma,
        idioma_original=orig_valido,
    )

    total_traduzidos = 0
    total_desatualizados = 0
    qtd_ia = 0
    qtd_humano = 0

    for uid, campos_ent in sorted(sidecar.entidades.items()):
        for nome_campo, entrada in sorted(campos_ent.items()):
            campo_orig = mapa_originais.get((uid, nome_campo))
            if campo_orig is None:
                continue

            validar_integridade_markdown(campo_orig.texto_original, entrada.texto)

            texto_final = (
                transformar(entrada.texto) if campo_orig.aplica_tabela_imagens else entrada.texto
            )
            pacote.entidades[uid].campos[nome_campo] = texto_final
            total_traduzidos += 1
            if entrada.origem == "humano":
                qtd_humano += 1
            else:
                qtd_ia += 1
            if entrada.hash_origem != campo_orig.hash_origem:
                total_desatualizados += 1

    if total_traduzidos == 0:
        origem_geral = traducao_croqui_pb2.OrigemTraducaoPacote.INDEFINIDO
    elif qtd_ia == 0:
        origem_geral = traducao_croqui_pb2.OrigemTraducaoPacote.TOTALMENTE_HUMANA
    elif qtd_humano == 0:
        origem_geral = traducao_croqui_pb2.OrigemTraducaoPacote.TOTALMENTE_IA
    else:
        origem_geral = traducao_croqui_pb2.OrigemTraducaoPacote.MISTA_IA_E_HUMANA

    pacote.precomputados.CopyFrom(
        traducao_croqui_pb2.PrecomputadosTraducaoCroqui(
            origem_geral=origem_geral,
            contem_traducao_desatualizada=total_desatualizados > 0,
            total_campos_traduzidos=total_traduzidos,
            total_campos_desatualizados=total_desatualizados,
        )
    )

    return pacote


def diagnosticar_idioma_traducoes(
    campos_originais: Sequence[CampoOriginalTraduzivel],
    sidecar: SidecarTraducao | None,
    idioma: str,
) -> list[ItemDiagnosticoTraducao]:
    """Diagnostica o estado de tradução de `campos_originais` para um único idioma-alvo."""
    itens: list[ItemDiagnosticoTraducao] = []
    entidades = sidecar.entidades if sidecar is not None else {}
    for campo in campos_originais:
        campos_ent = entidades.get(campo.uid)
        entrada = campos_ent.get(campo.campo) if campos_ent is not None else None
        if entrada is None:
            itens.append(
                ItemDiagnosticoTraducao(
                    uid=campo.uid,
                    campo=campo.campo,
                    tipo_entidade=campo.tipo_entidade,
                    contexto_legivel=campo.contexto_legivel,
                    idioma=idioma,
                    status="faltando",
                    texto_original=campo.texto_original,
                    hash_origem=campo.hash_origem,
                    eh_markdown=campo.eh_markdown,
                )
            )
        elif entrada.hash_origem != campo.hash_origem:
            itens.append(
                ItemDiagnosticoTraducao(
                    uid=campo.uid,
                    campo=campo.campo,
                    tipo_entidade=campo.tipo_entidade,
                    contexto_legivel=campo.contexto_legivel,
                    idioma=idioma,
                    status="desatualizada",
                    texto_original=campo.texto_original,
                    hash_origem=campo.hash_origem,
                    eh_markdown=campo.eh_markdown,
                    traducao_atual=entrada.texto,
                    traducao_anterior=entrada.texto,
                    origem_anterior=entrada.origem,
                )
            )
        else:
            itens.append(
                ItemDiagnosticoTraducao(
                    uid=campo.uid,
                    campo=campo.campo,
                    tipo_entidade=campo.tipo_entidade,
                    contexto_legivel=campo.contexto_legivel,
                    idioma=idioma,
                    status=entrada.origem,
                    texto_original=campo.texto_original,
                    hash_origem=campo.hash_origem,
                    eh_markdown=campo.eh_markdown,
                    traducao_atual=entrada.texto,
                )
            )
    return itens


def resumir_progresso_idiomas(
    campos_originais: Sequence[CampoOriginalTraduzivel],
    traducoes_em_memoria: Mapping[str, SidecarTraducao] | None,
    idiomas_alvo: Sequence[str],
) -> dict[str, ResumoIdiomaTraducao]:
    """Calcula contadores leves de progresso por idioma sem alocar `ItemDiagnosticoTraducao`."""
    sidecars = traducoes_em_memoria or {}
    total = len(campos_originais)
    resumos: dict[str, ResumoIdiomaTraducao] = {}
    for locale in idiomas_alvo:
        sidecar = sidecars.get(locale)
        if sidecar is None or not sidecar.entidades:
            resumos[locale] = ResumoIdiomaTraducao(
                idioma=locale,
                total=total,
                atualizados=0,
                desatualizados=0,
                faltando=total,
            )
            continue
        entidades = sidecar.entidades
        atualizados = 0
        desatualizados = 0
        faltando = 0
        for campo in campos_originais:
            campos_ent = entidades.get(campo.uid)
            entrada = campos_ent.get(campo.campo) if campos_ent is not None else None
            if entrada is None:
                faltando += 1
            elif entrada.hash_origem != campo.hash_origem:
                desatualizados += 1
            else:
                atualizados += 1
        resumos[locale] = ResumoIdiomaTraducao(
            idioma=locale,
            total=total,
            atualizados=atualizados,
            desatualizados=desatualizados,
            faltando=faltando,
        )
    return resumos


def obter_traducoes_conflitantes_idioma_original(
    novo_idioma_original: str,
    traducoes_em_memoria: Mapping[str, SidecarTraducao] | None,
) -> dict[str, dict[str, dict[str, dict[str, str]]]]:
    """
    Retorna o snapshot serializável do sidecar em memória que conflita com `novo_idioma_original`
    via negociação hierárquica BCP 47, ou `{}` se não houver conflito.
    """
    if not novo_idioma_original or not traducoes_em_memoria:
        return {}
    equivalente = resolver_idioma_suportado(novo_idioma_original)
    if equivalente is None:
        return {}
    sidecar = traducoes_em_memoria.get(equivalente)
    if sidecar is None or not sidecar.entidades:
        return {}
    entidades_snap: dict[str, dict[str, dict[str, str]]] = {
        uid: {
            campo: {
                "texto": entrada.texto,
                "hash_origem": entrada.hash_origem,
                "origem": entrada.origem,
            }
            for campo, entrada in sorted(campos_ent.items())
        }
        for uid, campos_ent in sorted(sidecar.entidades.items())
        if campos_ent
    }
    return {equivalente: entidades_snap} if entidades_snap else {}


def diagnosticar_traducoes_croqui(
    dados_croqui: Mapping[str, Any] | Message,
    *,
    croqui_path: Path | None = None,
    cache_md: Mapping[str, Any] | None = None,
    traducoes_em_memoria: Mapping[str, SidecarTraducao] | None = None,
) -> RelatorioTraducoesCroqui:
    """
    Diagnostica a cobertura de tradução de um croqui nos 8 idiomas-alvo.

    Quando `traducoes_em_memoria` é fornecido (GUI / MCP), evita qualquer I/O de disco
    na thread principal. Entradas órfãs em sidecars são listadas em `chaves_orfas` e
    ignoradas no denominador de pontuação.
    """
    dados = _desembrulhar_dados_croqui(dados_croqui)
    idioma_bruto = str(dados.get("idioma_original") or "").strip()
    idioma_norm = normalizar_tag_bcp47(idioma_bruto)
    idioma_orig = idioma_norm if idioma_norm else IDIOMA_ORIGINAL_PADRAO
    alvos = idiomas_alvo_para(idioma_orig)

    campos = extrair_campos_traduziveis_croqui(
        dados,
        croqui_path=croqui_path,
        cache_md=cache_md,
    )
    chaves_validas = {(c.uid, c.campo) for c in campos}

    if traducoes_em_memoria is not None:
        sidecars: Mapping[str, SidecarTraducao] = traducoes_em_memoria
    elif croqui_path is not None:
        sidecars = carregar_todos_sidecars_disco(croqui_path, idioma_original=idioma_orig)
    else:
        sidecars = {}

    orfas: list[tuple[str, str, str]] = []
    for locale, sidecar in sorted(sidecars.items()):
        for uid, campos_ent in sorted(sidecar.entidades.items()):
            for nome_campo in sorted(campos_ent.keys()):
                if (uid, nome_campo) not in chaves_validas:
                    orfas.append((locale, uid, nome_campo))

    itens: list[ItemDiagnosticoTraducao] = []
    atualizados = 0
    desatualizados = 0
    faltando = 0

    for locale in alvos:
        itens_loc = diagnosticar_idioma_traducoes(campos, sidecars.get(locale), locale)
        for item in itens_loc:
            if item.status == "faltando":
                faltando += 1
            elif item.status == "desatualizada":
                desatualizados += 1
            else:
                atualizados += 1
        itens.extend(itens_loc)

    return RelatorioTraducoesCroqui(
        idioma_original=idioma_orig,
        idiomas_alvo=alvos,
        total_campos=len(campos),
        total_esperado=len(campos) * len(alvos),
        atualizados=atualizados,
        desatualizados=desatualizados,
        faltando=faltando,
        itens=tuple(itens),
        chaves_orfas=tuple(orfas),
    )


def extrair_uids_de_mensagem(msg: Any) -> list[str]:
    """
    Extrai recursivamente todos os `uid` não vazios presentes em uma mensagem
    Protobuf ou `ReadOnlyProxy`, preservando multiplicidade para contagem.
    """
    uids: list[str] = []
    if msg is None:
        return uids

    msg_real = getattr(msg, "_obj", msg)
    if not hasattr(msg_real, "ListFields"):
        return uids

    for descriptor, valor in msg_real.ListFields():
        if descriptor.name == "uid" and isinstance(valor, str):
            uid_limpo = valor.strip()
            if uid_limpo:
                uids.append(uid_limpo)
        elif descriptor.type == descriptor.TYPE_MESSAGE:
            if isinstance(valor, (list, tuple)) or hasattr(valor, "extend"):
                for item in valor:
                    uids.extend(extrair_uids_de_mensagem(item))
            else:
                uids.extend(extrair_uids_de_mensagem(valor))
    return uids


def obter_traducoes_orfas_ao_remover(
    croqui_raiz: Any,
    item_removido: Any,
    traducoes_em_memoria: Mapping[str, SidecarTraducao] | None,
    *,
    item_substituto: Any = None,
) -> dict[str, dict[str, dict[str, dict[str, str]]]]:
    """
    Calcula quais entradas de tradução em memória se tornarão órfãs ao remover
    `item_removido` de `croqui_raiz` (descontando UIDs preservados em `item_substituto`).

    Retorna um snapshot serializável no formato:
    `{idioma: {uid: {campo: {"texto": ..., "hash_origem": ..., "origem": ...}}}}`.
    """
    if croqui_raiz is None or item_removido is None or not traducoes_em_memoria:
        return {}

    uids_removidos = extrair_uids_de_mensagem(item_removido)
    if not uids_removidos:
        return {}

    contagem_croqui = Counter(extrair_uids_de_mensagem(croqui_raiz))
    contagem_removidos = Counter(uids_removidos)
    contagem_substituto = Counter(extrair_uids_de_mensagem(item_substituto))

    uids_orfaos = {
        uid
        for uid, qtd_rem in contagem_removidos.items()
        if (contagem_croqui[uid] - qtd_rem + contagem_substituto[uid]) <= 0
    }
    if not uids_orfaos:
        return {}

    snapshot: dict[str, dict[str, dict[str, dict[str, str]]]] = {}
    for idioma, sidecar in sorted(traducoes_em_memoria.items()):
        entidades_idioma: dict[str, dict[str, dict[str, str]]] = {}
        for uid in sorted(uids_orfaos):
            campos_ent = sidecar.entidades.get(uid)
            if not campos_ent:
                continue
            entidades_idioma[uid] = {
                campo: {
                    "texto": entrada.texto,
                    "hash_origem": entrada.hash_origem,
                    "origem": entrada.origem,
                }
                for campo, entrada in sorted(campos_ent.items())
            }
        if entidades_idioma:
            snapshot[idioma] = entidades_idioma
    return snapshot


def podar_sidecar_traducao(
    sidecar: SidecarTraducao,
    chaves_validas: Collection[tuple[str, str]],
) -> tuple[SidecarTraducao | None, int]:
    """
    Remove de `sidecar` todas as entradas `(uid, campo)` ausentes em `chaves_validas`.

    Retorna `(sidecar_podado_ou_none, quantidade_removida)`. Quando nenhuma entrada
    válida resta após a poda, o primeiro elemento é `None`.
    """
    conjunto_valido = (
        chaves_validas if isinstance(chaves_validas, (set, frozenset)) else set(chaves_validas)
    )
    entidades_validas: dict[str, dict[str, EntradaTraducao]] = {}
    qtd_removidas = 0

    for uid, campos_ent in sidecar.entidades.items():
        campos_mantidos: dict[str, EntradaTraducao] = {}
        for nome_campo, entrada in campos_ent.items():
            if (uid, nome_campo) in conjunto_valido:
                campos_mantidos[nome_campo] = entrada
            else:
                qtd_removidas += 1
        if campos_mantidos:
            entidades_validas[uid] = campos_mantidos

    if not entidades_validas:
        return None, qtd_removidas
    return SidecarTraducao(idioma=sidecar.idioma, entidades=entidades_validas), qtd_removidas


def podar_traducoes_orfas_disco(
    croqui_dir: Path,
    campos_originais: Sequence[CampoOriginalTraduzivel],
    *,
    idioma_original: str,
    persistir_no_disco: bool = True,
) -> bool:
    """
    Poda entradas órfãs nos arquivos `i18n/<locale>.yaml` de `croqui_dir`.

    Mantém as validações Fail-Fast de `idioma_original`, nomes BCP 47 e estrutura YAML.
    Reescreve apenas os idiomas que perderam ao menos uma entrada órfã, remove o arquivo
    `.yaml` caso todas as suas entradas tenham sido podadas e remove a pasta `i18n/` se
    ela ficar vazia. Retorna `True` somente quando houve poda efetiva.
    """
    pasta_i18n = croqui_dir / "i18n"
    if not pasta_i18n.is_dir():
        return False

    orig_valido = validar_idioma_original(idioma_original)
    sidecars = carregar_todos_sidecars_disco(croqui_dir, idioma_original=orig_valido)
    if not sidecars:
        return False

    chaves_validas = {(c.uid, c.campo) for c in campos_originais}
    houve_poda = False
    for locale, sidecar in sorted(sidecars.items()):
        sidecar_podado, qtd_removidas = podar_sidecar_traducao(sidecar, chaves_validas)
        if qtd_removidas == 0:
            continue
        houve_poda = True
        if not persistir_no_disco:
            continue
        arq_yaml = pasta_i18n / f"{locale}.yaml"
        if sidecar_podado is None:
            arq_yaml.unlink(missing_ok=True)
        else:
            salvar_sidecar_traducao(arq_yaml, sidecar_podado)

    if houve_poda and persistir_no_disco and pasta_i18n.is_dir() and not any(pasta_i18n.iterdir()):
        pasta_i18n.rmdir()
    return houve_poda


def _identificar_secao_paginas(croqui_real: Any, msg_pai_real: Any, caminho_extra: str) -> str:
    if croqui_real is not None and croqui_real.HasField("paginas"):
        for cand in _SECOES_PAGINAS_TRADUZIVEIS:
            if (
                croqui_real.paginas.HasField(cand)
                and getattr(croqui_real.paginas, cand) is msg_pai_real
            ):
                return cand
    for seg in str(caminho_extra or "").replace("\\", "/").split("/"):
        if seg in _SECOES_PAGINAS_TRADUZIVEIS:
            return seg
    return ""


def resolver_chave_traducao_campo(
    croqui_msg: Any,
    msg: Any,
    nome_campo: str,
    *,
    msg_pai: Any | None = None,
    caminho_extra: str = "",
) -> ChaveCampoTraduzivel | None:
    """
    Resolve um campo Protobuf renderizado no Editor de Dados para sua chave canônica `(uid, campo)`.

    Espelha integralmente a matriz de 10 entidades de `extrair_campos_traduziveis_croqui`,
    retornando `None` para campos não traduzíveis ou mensagens sem UID/contexto válido.
    """
    msg_real = _desembrulhar_proxy(msg)
    if msg_real is None or not hasattr(msg_real, "DESCRIPTOR"):
        return None

    tipo_msg = str(msg_real.DESCRIPTOR.name)
    msg_pai_real = _desembrulhar_proxy(msg_pai) if msg_pai is not None else None
    croqui_real = _desembrulhar_proxy(croqui_msg) if croqui_msg is not None else None

    uid = ""
    campo_final = nome_campo
    contexto = ""
    eh_markdown = False

    if tipo_msg == "ArquivoMarkdown" and nome_campo == "conteudo":
        tipo_pai = (
            str(msg_pai_real.DESCRIPTOR.name)
            if msg_pai_real is not None and hasattr(msg_pai_real, "DESCRIPTOR")
            else ""
        )
        if tipo_pai == "PaginaTexto":
            uid = str(getattr(msg_pai_real, "uid", "") or "")
            rotulo = str(getattr(msg_pai_real, "titulo", "") or uid)
            contexto = f"Subpágina › {rotulo}"
            eh_markdown = True
        elif tipo_pai == "SecaoPaginas":
            secao = _identificar_secao_paginas(croqui_real, msg_pai_real, caminho_extra)
            if not secao:
                return None
            uid = str(getattr(croqui_real, "uid", "") or "")
            nome_croqui = str(
                getattr(croqui_real, "nome", "") or getattr(croqui_real, "id", "") or "Croqui"
            )
            campo_final = f"paginas.{secao}.conteudo"
            contexto = f"{nome_croqui} · Página {secao.capitalize()}"
            eh_markdown = True
        else:
            return None
    elif tipo_msg in _CAMPOS_ESCALADA_POR_MENSAGEM:
        if nome_campo not in _CAMPOS_ESCALADA_POR_MENSAGEM[tipo_msg]:
            return None
        tipo_pai = (
            str(msg_pai_real.DESCRIPTOR.name)
            if msg_pai_real is not None and hasattr(msg_pai_real, "DESCRIPTOR")
            else ""
        )
        if tipo_pai != "Escalada":
            return None
        uid = str(getattr(msg_pai_real, "uid", "") or "")
        nome_esc = str(getattr(msg_real, "nome", "") or uid or "Escalada")
        contexto = f"{nome_esc} ({nome_campo})"
        eh_markdown = nome_campo == "descricao"
    else:
        campos_diretos = _CAMPOS_TRADUZIVEIS_DIRETOS.get(tipo_msg)
        if campos_diretos is None or nome_campo not in campos_diretos:
            return None
        uid = str(getattr(msg_real, "uid", "") or "")
        rotulo_campo, eh_markdown = campos_diretos[nome_campo]
        nome_ent = str(
            getattr(msg_real, "nome", "")
            or getattr(msg_real, "titulo", "")
            or getattr(msg_real, "id", "")
            or uid
        )
        separador = " · " if rotulo_campo[0].isupper() else " ("
        fechamento = "" if rotulo_campo[0].isupper() else ")"
        contexto = f"{nome_ent}{separador}{rotulo_campo}{fechamento}"

    if not uid:
        return None
    return ChaveCampoTraduzivel(
        uid=uid,
        campo=campo_final,
        contexto_legivel=contexto,
        eh_markdown=eh_markdown,
    )


def diagnosticar_campo_todos_idiomas(
    idioma_original: str,
    uid: str,
    campo: str,
    texto_original: str,
    traducoes_em_memoria: Mapping[str, SidecarTraducao],
) -> DiagnosticoCampoInline:
    """
    Calcula o estado de tradução de um único campo nos 8 idiomas-alvo em tempo O(8) e zero I/O.
    """
    idioma_norm = normalizar_tag_bcp47(idioma_original)
    idioma_orig = idioma_norm if idioma_norm else IDIOMA_ORIGINAL_PADRAO
    alvos = idiomas_alvo_para(idioma_orig)
    hash_atual = calcular_hash_origem(texto_original)

    itens: list[ItemIdiomaCampoInline] = []
    atualizados = 0
    desatualizados = 0
    faltando = 0

    for idioma in alvos:
        sidecar = traducoes_em_memoria.get(idioma)
        entrada = sidecar.entidades.get(uid, {}).get(campo) if sidecar is not None else None
        if entrada is None:
            faltando += 1
            itens.append(ItemIdiomaCampoInline(idioma=idioma, status="faltando"))
        elif entrada.hash_origem == hash_atual:
            atualizados += 1
            itens.append(
                ItemIdiomaCampoInline(
                    idioma=idioma,
                    status=entrada.origem,
                    texto_traduzido=entrada.texto,
                    origem=entrada.origem,
                )
            )
        else:
            desatualizados += 1
            itens.append(
                ItemIdiomaCampoInline(
                    idioma=idioma,
                    status="desatualizada",
                    traducao_anterior=entrada.texto,
                    origem_anterior=entrada.origem,
                )
            )

    return DiagnosticoCampoInline(
        idioma_original=idioma_orig,
        uid=uid,
        campo=campo,
        itens=tuple(itens),
        atualizados=atualizados,
        desatualizados=desatualizados,
        faltando=faltando,
        total_idiomas=len(alvos),
    )


def gerar_prompt_mcp_traducao_croqui(
    *,
    id_croqui: str = "",
    nome_croqui: str = "",
    total_pendentes: int = 0,
) -> str:
    """Gera o prompt canônico para traduzir todos os idiomas pendentes do croqui via MCP/ACP."""
    ident_partes = [p for p in (nome_croqui.strip(), id_croqui.strip()) if p]
    alvo = f"do croqui {' / '.join(ident_partes)}" if ident_partes else "do croqui aberto"
    resumo_pend = f" ({total_pendentes} entrada(s) pendente(s))" if total_pendentes > 0 else ""
    return (
        f"Traduza todos os idiomas pendentes {alvo}{resumo_pend} no Editor Aresta via MCP.\n\n"
        "Siga rigorosamente o protocolo da skill `traduzir_croqui`:\n"
        '1. Leia primeiro `aresta_ler_skill({"nome_skill": "traduzir_croqui"})`.\n'
        "2. Consulte os campos `faltando` e `desatualizada` em TODOS os idiomas-alvo pendentes "
        "usando `aresta_listar_traducoes_pendentes` (paginando até concluir).\n"
        "3. Traduza preservando integralmente links, URLs e imagens Markdown, nomes próprios e "
        "graus, e persista em lotes por idioma com `aresta_salvar_traducoes_croqui` (`origem='ia'`)."
    )


def gerar_prompt_mcp_traducao_campo(
    uid: str,
    campo: str,
    *,
    contexto_legivel: str = "",
    id_croqui: str = "",
    nome_croqui: str = "",
) -> str:
    """Gera o prompt canônico para traduzir todos os idiomas pendentes de um único campo via MCP/ACP."""
    ident_partes = [p for p in (nome_croqui.strip(), id_croqui.strip()) if p]
    croqui_txt = f" no croqui {' / '.join(ident_partes)}" if ident_partes else " no croqui aberto"
    ctx_txt = f" ({contexto_legivel.strip()})" if contexto_legivel.strip() else ""
    return (
        f"Traduza todos os idiomas pendentes do campo `{campo}` (UID `{uid}`){ctx_txt}{croqui_txt} "
        "no Editor Aresta via MCP.\n\n"
        "Siga rigorosamente o protocolo da skill `traduzir_croqui`:\n"
        '1. Leia primeiro `aresta_ler_skill({"nome_skill": "traduzir_croqui"})`.\n'
        f'2. Liste as pendências exatas deste campo chamando `aresta_listar_traducoes_pendentes({{"uid": "{uid}", "campo": "{campo}"}})`.\n'
        "3. Traduza todos os idiomas pendentes preservando links/imagens Markdown e salve o lote "
        "via `aresta_salvar_traducoes_croqui` (`origem='ia'`)."
    )
