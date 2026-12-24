# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca para cálculo de diff semântico (pareado por UID) e visual (mapas e imagens)
entre o estado base e o estado compilado de uma Pull Request.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image

from aresta_api.proto.generated import croqui_pb2, traducao_croqui_pb2
from editor.core.traducoes_croqui import extrair_campos_traduziveis_croqui

ValorCampoExtraido = str | tuple[str, ...]

_ROTULOS_CAMPOS_ESCALADA: dict[str, str] = {
    "nome": "Nome",
    "dificuldade": "Dificuldade",
    "extensao": "Extensão (m)",
    "quantidade_protecoes_intermediarias": "Proteções Intermediárias",
    "protecoes_moveis": "Proteções Móveis",
    "conquistadores": "Conquistadores",
    "descricao": "Descrição",
    "dificuldade_maxima": "Dificuldade Máxima",
    "comprimento_total": "Comprimento Total (m)",
    "numero_enfiadas": "Número de Enfiadas",
    "distancia": "Distância (m)",
    "altura": "Altura (m)",
}


@dataclass(frozen=True)
class AlteracaoCampo:
    """Representa a mudança de valor de um campo individual de uma entidade."""

    nome_campo: str
    valor_antes: str
    valor_depois: str
    eh_markdown: bool = False


@dataclass(frozen=True)
class MarcadorLinhaVisual:
    """Representação normalizada de um marcador compilado ao longo de uma linha no mapa."""

    tipo: str
    x: int
    y: int
    rotulo: str = ""
    raio: int = 0
    tamanho_fonte: int = 0
    angulo_graus_x100: int = 0
    cor: str = ""


@dataclass(frozen=True)
class PontoMapaVisual:
    """Representação geométrica normalizada de um PontoDeInteresse para overlay SVG."""

    uid: str
    rotulo: str
    tipo_geometria: str
    x: int
    y: int
    raio: int = 12
    largura: int = 0
    altura: int = 0
    coordenadas_poligono: tuple[tuple[int, int], ...] = ()
    caminho_svg_linha: str = ""
    cor: str = ""
    marcadores_linha: tuple[MarcadorLinhaVisual, ...] = ()
    espessura_linha: int = 0
    estilo_linha: str = ""


@dataclass(frozen=True)
class DiffPontoMapa:
    """Resultado da comparação de um ponto de interesse de mapa por UID."""

    uid: str
    status: str
    ponto_antes: PontoMapaVisual | None
    ponto_depois: PontoMapaVisual | None
    alteracoes_campos: list[AlteracaoCampo] = field(default_factory=list)


@dataclass(frozen=True)
class DiffMapa:
    """Resultado da comparação semântica e visual de um Mapa."""

    caminho_imagem: str
    contexto: str
    status: str
    imagem_alterada: bool
    caminho_imagem_base_relativo: str | None
    largura_antes: int
    altura_antes: int
    largura_depois: int
    altura_depois: int
    tamanho_kb_antes: float
    tamanho_kb_depois: float
    pontos: list[DiffPontoMapa] = field(default_factory=list)


@dataclass(frozen=True)
class DiffEntidade:
    """Resultado da comparação de uma entidade estrutural (Grupo, Setor, Escalada) por UID."""

    tipo_entidade: str
    uid: str
    nome_antes: str
    nome_depois: str
    contexto: str
    status: str
    subtipo_antes: str = ""
    subtipo_depois: str = ""
    resumo_curto: str = ""
    alteracoes_campos: list[AlteracaoCampo] = field(default_factory=list)


@dataclass(frozen=True)
class DiffImagem:
    """Resultado da comparação de um arquivo de imagem (mapa, capa, thumbnail ou Markdown)."""

    caminho_relativo: str
    categoria: str
    onde_usada: str
    status: str
    caminho_pr_relativo: str | None
    caminho_base_relativo: str | None
    largura_antes: int = 0
    altura_antes: int = 0
    largura_depois: int = 0
    altura_depois: int = 0
    tamanho_kb_antes: float = 0.0
    tamanho_kb_depois: float = 0.0


@dataclass(frozen=True)
class DiffTraducao:
    """Resultado da comparação semântica e de peso de um pacote binário de tradução (`traducoes/<locale>.binarypb`)."""

    idioma: str
    caminho_relativo: str
    status: str
    tamanho_kb_antes: float = 0.0
    tamanho_kb_depois: float = 0.0
    campos_adicionados: int = 0
    campos_modificados: int = 0
    campos_removidos: int = 0
    origem_geral: str = ""
    contem_traducao_desatualizada: bool = False
    alteracoes_campos: list[AlteracaoCampo] = field(default_factory=list)


@dataclass
class DiffCroqui:
    """Resumo completo de alterações de um croqui individual na Pull Request."""

    id_croqui: str
    uid: str
    nome: str
    status: str
    alteracoes_metadados: list[AlteracaoCampo] = field(default_factory=list)
    entidades: list[DiffEntidade] = field(default_factory=list)
    mapas: list[DiffMapa] = field(default_factory=list)
    imagens: list[DiffImagem] = field(default_factory=list)
    traducoes: list[DiffTraducao] = field(default_factory=list)
    arquivos_base_copiados: list[str] = field(default_factory=list)


@dataclass
class ResumoDiffPullRequest:
    """Resumo consolidado de todos os croquis analisados na Pull Request."""

    croquis: list[DiffCroqui] = field(default_factory=list)

    def _contar_entidades(self, tipo: str, status: str) -> int:
        return sum(
            1
            for croqui in self.croquis
            for entidade in croqui.entidades
            if entidade.tipo_entidade == tipo and entidade.status == status
        )

    @property
    def total_escaladas_adicionadas(self) -> int:
        return self._contar_entidades("escalada", "adicionado")

    @property
    def total_escaladas_modificadas(self) -> int:
        return self._contar_entidades("escalada", "modificado")

    @property
    def total_escaladas_removidas(self) -> int:
        return self._contar_entidades("escalada", "removido")

    @property
    def total_setores_adicionados(self) -> int:
        return self._contar_entidades("setor", "adicionado")

    @property
    def total_setores_modificados(self) -> int:
        return self._contar_entidades("setor", "modificado")

    @property
    def total_setores_removidos(self) -> int:
        return self._contar_entidades("setor", "removido")

    @property
    def total_mapas_alterados(self) -> int:
        return sum(
            1 for croqui in self.croquis for mapa in croqui.mapas if mapa.status != "inalterado"
        )

    @property
    def total_imagens_alteradas(self) -> int:
        return sum(len(croqui.imagens) for croqui in self.croquis)

    @property
    def total_traducoes_alteradas(self) -> int:
        return sum(len(croqui.traducoes) for croqui in self.croquis)


def _carregar_pacote_traducao(caminho_pb: Path) -> traducao_croqui_pb2.PacoteTraducaoCroqui | None:
    if not caminho_pb.is_file():
        return None
    pacote = traducao_croqui_pb2.PacoteTraducaoCroqui()
    pacote.ParseFromString(caminho_pb.read_bytes())
    return pacote


def _mapear_campos_pacote_traducao(
    pacote: traducao_croqui_pb2.PacoteTraducaoCroqui | None,
) -> dict[tuple[str, str], str]:
    if pacote is None:
        return {}
    mapa: dict[tuple[str, str], str] = {}
    for uid, ent in sorted(pacote.entidades.items()):
        for campo, texto in sorted(ent.campos.items()):
            mapa[(uid, campo)] = texto
    return mapa


def _nome_origem_geral_pacote(
    pacote: traducao_croqui_pb2.PacoteTraducaoCroqui | None,
) -> tuple[str, bool]:
    if pacote is None or not pacote.HasField("precomputados"):
        return "", False
    pre = pacote.precomputados
    nomes = {
        traducao_croqui_pb2.OrigemTraducaoPacote.TOTALMENTE_HUMANA: "TOTALMENTE_HUMANA",
        traducao_croqui_pb2.OrigemTraducaoPacote.MISTA_IA_E_HUMANA: "MISTA_IA_E_HUMANA",
        traducao_croqui_pb2.OrigemTraducaoPacote.TOTALMENTE_IA: "TOTALMENTE_IA",
    }
    return nomes.get(pre.origem_geral, ""), bool(pre.contem_traducao_desatualizada)


_SUFIXOS_CAMPO_EQUIVALENTES: dict[str, tuple[str, ...]] = {
    "titulo": ("(titulo)", "(título)"),
    "subtitulo": ("(subtitulo)", "(subtítulo)"),
    "descricao": ("(descricao)", "(descrição)"),
}


def _rotulo_campo_traducao(contexto_legivel: str, nome_campo: str) -> str:
    """Anexa `(nome_campo)` somente quando `contexto_legivel` ainda não traz o sufixo do campo."""
    sufixos = _SUFIXOS_CAMPO_EQUIVALENTES.get(nome_campo, (f"({nome_campo})",))
    if any(contexto_legivel.endswith(f" {sufixo}") for sufixo in sufixos):
        return contexto_legivel
    return f"{contexto_legivel} ({nome_campo})"


def _construir_mapa_contextos_traducao(
    croqui_base: croqui_pb2.Croqui,
    croqui_pr: croqui_pb2.Croqui,
) -> dict[tuple[str, str], str]:
    mapa: dict[tuple[str, str], str] = {}
    for crq in (croqui_base, croqui_pr):
        for campo in extrair_campos_traduziveis_croqui(crq):
            mapa[(campo.uid, campo.campo)] = _rotulo_campo_traducao(
                campo.contexto_legivel, campo.campo
            )
    return mapa


def _comparar_pacote_traducao(
    *,
    idioma: str,
    caminho_relativo: str,
    status: str,
    arq_base: Path,
    arq_pr: Path,
    mapa_contextos: dict[tuple[str, str], str],
) -> DiffTraducao:
    kb_b = round(arq_base.stat().st_size / 1024.0, 1) if arq_base.is_file() else 0.0
    kb_p = round(arq_pr.stat().st_size / 1024.0, 1) if arq_pr.is_file() else 0.0
    pac_b = _carregar_pacote_traducao(arq_base)
    pac_p = _carregar_pacote_traducao(arq_pr)

    campos_b = _mapear_campos_pacote_traducao(pac_b)
    campos_p = _mapear_campos_pacote_traducao(pac_p)
    todas_chaves = sorted(set(campos_b) | set(campos_p))

    adicionados = 0
    modificados = 0
    removidos = 0
    alteracoes: list[AlteracaoCampo] = []
    for chave in todas_chaves:
        antes = campos_b.get(chave, "")
        depois = campos_p.get(chave, "")
        if antes == depois:
            continue
        if not antes and depois:
            adicionados += 1
        elif antes and not depois:
            removidos += 1
        else:
            modificados += 1
        uid, nome_campo = chave
        rotulo = mapa_contextos.get(chave, f"{uid} · {nome_campo}")
        eh_md = "\n" in antes or "\n" in depois or len(antes) > 120 or len(depois) > 120
        alteracoes.append(
            AlteracaoCampo(
                nome_campo=rotulo,
                valor_antes=antes,
                valor_depois=depois,
                eh_markdown=eh_md,
            )
        )

    origem_geral, desatualizada = _nome_origem_geral_pacote(pac_p if pac_p is not None else pac_b)
    return DiffTraducao(
        idioma=idioma,
        caminho_relativo=caminho_relativo,
        status=status,
        tamanho_kb_antes=kb_b,
        tamanho_kb_depois=kb_p,
        campos_adicionados=adicionados,
        campos_modificados=modificados,
        campos_removidos=removidos,
        origem_geral=origem_geral,
        contem_traducao_desatualizada=desatualizada,
        alteracoes_campos=alteracoes,
    )


def _carregar_croqui(caminho_pb: Path) -> croqui_pb2.Croqui:
    croqui = croqui_pb2.Croqui()
    croqui.ParseFromString(caminho_pb.read_bytes())
    return croqui


def _calcular_sha256_arquivo(caminho: Path) -> str:
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


_EXTENSOES_IMAGEM_RASTER: frozenset[str] = frozenset(
    {".webp", ".png", ".jpg", ".jpeg", ".gif", ".bmp"}
)


def _obter_dimensoes_e_peso_imagem(caminho: Path) -> tuple[int, int, float]:
    if not caminho.is_file():
        return (0, 0, 0.0)
    tamanho_kb = round(caminho.stat().st_size / 1024.0, 1)
    if caminho.suffix.lower() not in _EXTENSOES_IMAGEM_RASTER:
        return (0, 0, tamanho_kb)
    with Image.open(caminho) as img:
        largura, altura = img.size
    return (largura, altura, tamanho_kb)


def _comparar_valores(
    alteracoes: list[AlteracaoCampo],
    nome_campo: str,
    antes: ValorCampoExtraido,
    depois: ValorCampoExtraido,
    *,
    eh_markdown: bool = False,
) -> None:
    if antes == depois:
        return
    if isinstance(antes, tuple) and isinstance(depois, tuple):
        junto_antes = ", ".join(antes)
        junto_depois = ", ".join(depois)
        if junto_antes != junto_depois:
            str_antes, str_depois = junto_antes, junto_depois
        else:
            str_antes = json.dumps(list(antes), ensure_ascii=False)
            str_depois = json.dumps(list(depois), ensure_ascii=False)
    else:
        str_antes = ", ".join(antes) if isinstance(antes, tuple) else antes
        str_depois = ", ".join(depois) if isinstance(depois, tuple) else depois
    alteracoes.append(
        AlteracaoCampo(
            nome_campo=nome_campo,
            valor_antes=str_antes,
            valor_depois=str_depois,
            eh_markdown=eh_markdown,
        )
    )


def _resumo_curto_escalada(subtipo: str, escalada: croqui_pb2.Escalada) -> str:
    if subtipo == "via_esportiva":
        v = escalada.via_esportiva
        grau = croqui_pb2.GrauVia.GrauVia.Name(v.dificuldade)
        return f"{grau} · {v.extensao}m" if v.extensao else grau
    if subtipo == "via_movel":
        vm = escalada.via_movel
        grau = croqui_pb2.GrauVia.GrauVia.Name(vm.dificuldade)
        return f"{grau} · {vm.extensao}m" if vm.extensao else grau
    if subtipo == "boulder":
        return croqui_pb2.GrauBoulder.GrauBoulder.Name(escalada.boulder.dificuldade)
    if subtipo == "via_multiplas_enfiadas":
        vme = escalada.via_multiplas_enfiadas
        grau = croqui_pb2.GrauVia.GrauVia.Name(vme.dificuldade_maxima)
        return f"{grau} · {vme.comprimento_total}m ({vme.numero_enfiadas} enf.)"
    hl = escalada.highline
    return f"{hl.distancia}m · alt {hl.altura}m"


def _extrair_campos_escalada(
    escalada: croqui_pb2.Escalada,
) -> tuple[str, str, str, list[tuple[str, ValorCampoExtraido, bool]]]:
    """Retorna (subtipo, nome, resumo_curto, lista de (nome_campo, valor, eh_markdown)) cobrindo todos os campos da variante e betas."""
    subtipo = escalada.WhichOneof("tipo") or "via_esportiva"
    msg_var = getattr(escalada, subtipo)
    nome_esc = str(getattr(msg_var, "nome", ""))
    resumo = _resumo_curto_escalada(subtipo, escalada)

    campos: list[tuple[str, ValorCampoExtraido, bool]] = []
    for field_desc in msg_var.DESCRIPTOR.fields:
        opcoes = field_desc.GetOptions()
        rotulo = _ROTULOS_CAMPOS_ESCALADA.get(field_desc.name) or str(
            opcoes.Extensions[croqui_pb2.texto_na_ui] or field_desc.name.replace("_", " ").title()
        )
        eh_markdown = bool(opcoes.Extensions[croqui_pb2.conteudo_markdown])
        val_bruto = getattr(msg_var, field_desc.name)
        if field_desc.is_repeated:
            valor: ValorCampoExtraido = tuple(str(item) for item in val_bruto)
        elif field_desc.enum_type is not None:
            valor = field_desc.enum_type.values_by_number[int(val_bruto)].name
        else:
            valor = str(val_bruto)
        campos.append((rotulo, valor, eh_markdown))

    campos.append(("Betas da Escalada", tuple(b.url for b in escalada.betas), False))
    return (subtipo, nome_esc, resumo, campos)


def _converter_ponto_visual(ponto: croqui_pb2.Mapa.PontoDeInteresse) -> PontoMapaVisual:
    uid = ponto.uid
    rotulo = ponto.rotulo or ponto.texto_visivel
    tipo_area = ponto.WhichOneof("tipo_area") or "circulo"
    if tipo_area == "circulo":
        return PontoMapaVisual(
            uid=uid,
            rotulo=rotulo,
            tipo_geometria="circulo",
            x=ponto.circulo.x,
            y=ponto.circulo.y,
            raio=ponto.circulo.raio or 12,
            cor=ponto.cor,
        )
    if tipo_area == "quadrado":
        lado = ponto.quadrado.lado or 20
        return PontoMapaVisual(
            uid=uid,
            rotulo=rotulo,
            tipo_geometria="quadrado",
            x=ponto.quadrado.x,
            y=ponto.quadrado.y,
            largura=lado,
            altura=lado,
            cor=ponto.cor,
        )
    if tipo_area == "retangulo":
        return PontoMapaVisual(
            uid=uid,
            rotulo=rotulo,
            tipo_geometria="retangulo",
            x=ponto.retangulo.x,
            y=ponto.retangulo.y,
            largura=ponto.retangulo.comprimento or 30,
            altura=ponto.retangulo.largura or 20,
            cor=ponto.cor,
        )
    if tipo_area == "poligono":
        coords = list(ponto.poligono.coordenadas)
        pares = tuple((coords[i], coords[i + 1]) for i in range(0, len(coords) - 1, 2))
        cx = pares[0][0] if pares else 0
        cy = pares[0][1] if pares else 0
        return PontoMapaVisual(
            uid=uid,
            rotulo=rotulo,
            tipo_geometria="poligono",
            x=cx,
            y=cy,
            coordenadas_poligono=pares,
            cor=ponto.cor,
        )
    compilado = ponto.linha.compilado
    marcadores = tuple(
        MarcadorLinhaVisual(
            tipo=croqui_pb2.NoTrajeto.TipoNo.Name(m.tipo),
            x=m.x,
            y=m.y,
            rotulo=m.rotulo,
            raio=m.raio,
            tamanho_fonte=m.tamanho_fonte,
            angulo_graus_x100=m.angulo_graus_x100,
            cor=m.cor,
        )
        for m in compilado.marcadores
    )
    return PontoMapaVisual(
        uid=uid,
        rotulo=rotulo,
        tipo_geometria="linha",
        x=0,
        y=0,
        caminho_svg_linha=compilado.caminho_svg,
        cor=ponto.cor,
        marcadores_linha=marcadores,
        espessura_linha=ponto.linha.espessura,
        estilo_linha=croqui_pb2.LinhaTrajeto.EstiloTraco.Name(ponto.linha.estilo),
    )


@dataclass
class _ColecaoExtraida:
    grupos: dict[str, tuple[str, croqui_pb2.Grupo]] = field(default_factory=dict)
    setores: dict[str, tuple[str, str, croqui_pb2.Setor]] = field(default_factory=dict)
    escaladas: dict[str, tuple[str, str, croqui_pb2.Escalada]] = field(default_factory=dict)
    mapas: dict[str, tuple[str, croqui_pb2.Mapa]] = field(default_factory=dict)
    usos_imagens: dict[str, tuple[str, str]] = field(default_factory=dict)


def _extrair_colecao_croqui(croqui: croqui_pb2.Croqui) -> _ColecaoExtraida:
    col = _ColecaoExtraida()
    if croqui.caminho_thumbnail:
        col.usos_imagens[croqui.caminho_thumbnail] = ("thumbnail", f"Thumbnail de {croqui.nome}")

    def _registrar_mapa(contexto: str, mapa: croqui_pb2.Mapa) -> None:
        if mapa.caminho_imagem_mapa:
            col.mapas[mapa.caminho_imagem_mapa] = (contexto, mapa)
            col.usos_imagens[mapa.caminho_imagem_mapa] = ("mapa", f"Mapa ({contexto})")

    def _processar_setor(uid_pai: str, contexto_pai: str, setor: croqui_pb2.Setor) -> None:
        uid_setor = setor.uid or f"setor:{setor.nome}"
        col.setores[uid_setor] = (uid_pai, contexto_pai, setor)
        ctx_setor = f"{contexto_pai} > {setor.nome}"
        if setor.caminho_imagem_capa:
            col.usos_imagens[setor.caminho_imagem_capa] = ("capa", f"Capa do Setor {setor.nome}")
        for m in setor.mapas:
            _registrar_mapa(ctx_setor, m)
        for esc in setor.escaladas:
            _, nome_esc, _, _ = _extrair_campos_escalada(esc)
            uid_esc = esc.uid or f"escalada:{nome_esc}"
            col.escaladas[uid_esc] = (uid_setor, ctx_setor, esc)
            for m_esc in esc.mapas:
                _registrar_mapa(f"{ctx_setor} > {nome_esc}", m_esc)

    uid_raiz = f"croqui:{croqui.uid or croqui.id}"
    ctx_raiz = croqui.nome
    for m_geral in croqui.mapas_gerais.conteudo.mapas:
        _registrar_mapa(ctx_raiz, m_geral)
    for item in croqui.setores_ou_grupos:
        if item.WhichOneof("tipo") == "grupo":
            grupo = item.grupo.conteudo
            uid_grupo = grupo.uid or f"grupo:{grupo.nome}"
            col.grupos[uid_grupo] = (ctx_raiz, grupo)
            ctx_grupo = f"{ctx_raiz} > {grupo.nome}"
            if grupo.caminho_imagem_capa:
                col.usos_imagens[grupo.caminho_imagem_capa] = (
                    "capa",
                    f"Capa do Grupo {grupo.nome}",
                )
            for m_grupo in grupo.mapas:
                _registrar_mapa(ctx_grupo, m_grupo)
            for arq_setor in grupo.setores:
                _processar_setor(uid_grupo, ctx_grupo, arq_setor.conteudo)
        else:
            _processar_setor(uid_raiz, ctx_raiz, item.setor.conteudo)

    return col


def _comparar_pontos_mapa(
    mapa_base: croqui_pb2.Mapa | None,
    mapa_pr: croqui_pb2.Mapa | None,
) -> list[DiffPontoMapa]:
    pontos_base = {
        p.uid: _converter_ponto_visual(p)
        for p in (mapa_base.pontos_de_interesse if mapa_base else [])
    }
    pontos_pr = {
        p.uid: _converter_ponto_visual(p) for p in (mapa_pr.pontos_de_interesse if mapa_pr else [])
    }
    todos_uids = list(dict.fromkeys(list(pontos_base.keys()) + list(pontos_pr.keys())))
    resultado: list[DiffPontoMapa] = []

    for uid in todos_uids:
        antes = pontos_base.get(uid)
        depois = pontos_pr.get(uid)
        if antes is None:
            resultado.append(
                DiffPontoMapa(uid=uid, status="adicionado", ponto_antes=None, ponto_depois=depois)
            )
        elif depois is None:
            resultado.append(
                DiffPontoMapa(uid=uid, status="removido", ponto_antes=antes, ponto_depois=None)
            )
        elif antes != depois:
            alteracoes: list[AlteracaoCampo] = []
            _comparar_valores(alteracoes, "Rótulo", antes.rotulo, depois.rotulo)
            _comparar_valores(
                alteracoes,
                "Posição",
                f"({antes.x}, {antes.y})",
                f"({depois.x}, {depois.y})",
            )
            _comparar_valores(
                alteracoes,
                "Traçado SVG",
                antes.caminho_svg_linha,
                depois.caminho_svg_linha,
            )
            _comparar_valores(
                alteracoes,
                "Marcadores",
                tuple(f"{m.tipo}:{m.rotulo}@({m.x},{m.y})" for m in antes.marcadores_linha),
                tuple(f"{m.tipo}:{m.rotulo}@({m.x},{m.y})" for m in depois.marcadores_linha),
            )
            resultado.append(
                DiffPontoMapa(
                    uid=uid,
                    status="modificado",
                    ponto_antes=antes,
                    ponto_depois=depois,
                    alteracoes_campos=alteracoes,
                )
            )
        else:
            resultado.append(
                DiffPontoMapa(uid=uid, status="inalterado", ponto_antes=antes, ponto_depois=depois)
            )
    return resultado


def _copiar_para_base(
    origem: Path, dir_pr: Path, rel_destino_base: str, copiados: list[str]
) -> str:
    destino = dir_pr / rel_destino_base
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(origem, destino)
    copiados.append(rel_destino_base)
    return rel_destino_base


def _processar_diff_croqui(
    id_croqui: str,
    dir_base: Path,
    dir_pr: Path,
) -> DiffCroqui:
    caminho_pb_pr = dir_pr / id_croqui / "compilado.binarypb"
    croqui_pr = _carregar_croqui(caminho_pb_pr)
    caminho_pb_base = dir_base / id_croqui / "compilado.binarypb"
    eh_novo = not caminho_pb_base.is_file()
    croqui_base = croqui_pb2.Croqui() if eh_novo else _carregar_croqui(caminho_pb_base)

    col_base = _extrair_colecao_croqui(croqui_base)
    col_pr = _extrair_colecao_croqui(croqui_pr)
    copiados_base: list[str] = []

    alteracoes_meta: list[AlteracaoCampo] = []
    if not eh_novo:
        _comparar_valores(alteracoes_meta, "Nome do Croqui", croqui_base.nome, croqui_pr.nome)
        _comparar_valores(alteracoes_meta, "Cidade", croqui_base.cidade, croqui_pr.cidade)
        _comparar_valores(alteracoes_meta, "Estado", croqui_base.estado, croqui_pr.estado)
        _comparar_valores(
            alteracoes_meta,
            "Resumo do Croqui",
            croqui_base.resumo,
            croqui_pr.resumo,
            eh_markdown=True,
        )

    entidades: list[DiffEntidade] = []

    # 1. Grupos
    uids_grupos = list(dict.fromkeys(list(col_base.grupos.keys()) + list(col_pr.grupos.keys())))
    for uid in uids_grupos:
        item_b = col_base.grupos.get(uid)
        item_p = col_pr.grupos.get(uid)
        if item_b is None and item_p is not None:
            ctx, g_p = item_p
            entidades.append(
                DiffEntidade(
                    tipo_entidade="grupo",
                    uid=uid,
                    nome_antes="",
                    nome_depois=g_p.nome,
                    contexto=ctx,
                    status="adicionado",
                )
            )
        elif item_p is None and item_b is not None:
            ctx, g_b = item_b
            entidades.append(
                DiffEntidade(
                    tipo_entidade="grupo",
                    uid=uid,
                    nome_antes=g_b.nome,
                    nome_depois="",
                    contexto=ctx,
                    status="removido",
                )
            )
        elif item_b is not None and item_p is not None:
            ctx, g_p = item_p
            _, g_b = item_b
            alt_g: list[AlteracaoCampo] = []
            _comparar_valores(alt_g, "Nome", g_b.nome, g_p.nome)
            _comparar_valores(alt_g, "Descrição", g_b.descricao, g_p.descricao, eh_markdown=True)
            if alt_g:
                entidades.append(
                    DiffEntidade(
                        tipo_entidade="grupo",
                        uid=uid,
                        nome_antes=g_b.nome,
                        nome_depois=g_p.nome,
                        contexto=ctx,
                        status="modificado",
                        alteracoes_campos=alt_g,
                    )
                )

    # 2. Setores
    uids_setores = list(dict.fromkeys(list(col_base.setores.keys()) + list(col_pr.setores.keys())))
    for uid in uids_setores:
        setor_b = col_base.setores.get(uid)
        setor_p = col_pr.setores.get(uid)
        if setor_b is None and setor_p is not None:
            _, ctx, s_p = setor_p
            entidades.append(
                DiffEntidade(
                    tipo_entidade="setor",
                    uid=uid,
                    nome_antes="",
                    nome_depois=s_p.nome,
                    contexto=ctx,
                    status="adicionado",
                )
            )
        elif setor_p is None and setor_b is not None:
            _, ctx, s_b = setor_b
            entidades.append(
                DiffEntidade(
                    tipo_entidade="setor",
                    uid=uid,
                    nome_antes=s_b.nome,
                    nome_depois="",
                    contexto=ctx,
                    status="removido",
                )
            )
        elif setor_b is not None and setor_p is not None:
            uid_pai_b, ctx_b, s_b = setor_b
            uid_pai_p, ctx_p, s_p = setor_p
            alt_s: list[AlteracaoCampo] = []
            if uid_pai_b != uid_pai_p:
                _comparar_valores(alt_s, "Localização", ctx_b, ctx_p)
            _comparar_valores(alt_s, "Nome", s_b.nome, s_p.nome)
            _comparar_valores(alt_s, "Descrição", s_b.descricao, s_p.descricao, eh_markdown=True)
            _comparar_valores(
                alt_s,
                "Foto de Capa",
                s_b.caminho_imagem_capa,
                s_p.caminho_imagem_capa,
            )
            if alt_s:
                entidades.append(
                    DiffEntidade(
                        tipo_entidade="setor",
                        uid=uid,
                        nome_antes=s_b.nome,
                        nome_depois=s_p.nome,
                        contexto=ctx_p,
                        status="modificado",
                        alteracoes_campos=alt_s,
                    )
                )

    # 3. Escaladas
    uids_escaladas = list(
        dict.fromkeys(list(col_base.escaladas.keys()) + list(col_pr.escaladas.keys()))
    )
    for uid in uids_escaladas:
        esc_b = col_base.escaladas.get(uid)
        esc_p = col_pr.escaladas.get(uid)
        if esc_b is None and esc_p is not None:
            _, ctx, e_p = esc_p
            sub_p, nome_p, resumo_p, campos_p = _extrair_campos_escalada(e_p)
            alteracoes_nova: list[AlteracaoCampo] = []
            for nome_c, val_c, md in campos_p:
                texto_val = ", ".join(val_c) if isinstance(val_c, tuple) else val_c
                if texto_val not in ("", "0", "False", "INDEFINIDO"):
                    alteracoes_nova.append(
                        AlteracaoCampo(
                            nome_campo=nome_c,
                            valor_antes="",
                            valor_depois=texto_val,
                            eh_markdown=md,
                        )
                    )
            entidades.append(
                DiffEntidade(
                    tipo_entidade="escalada",
                    uid=uid,
                    nome_antes="",
                    nome_depois=nome_p,
                    contexto=ctx,
                    status="adicionado",
                    subtipo_depois=sub_p,
                    resumo_curto=resumo_p,
                    alteracoes_campos=alteracoes_nova,
                )
            )
        elif esc_p is None and esc_b is not None:
            _, ctx, e_b = esc_b
            sub_b, nome_b, resumo_b, _ = _extrair_campos_escalada(e_b)
            entidades.append(
                DiffEntidade(
                    tipo_entidade="escalada",
                    uid=uid,
                    nome_antes=nome_b,
                    nome_depois="",
                    contexto=ctx,
                    status="removido",
                    subtipo_antes=sub_b,
                    resumo_curto=resumo_b,
                )
            )
        elif esc_b is not None and esc_p is not None:
            uid_setor_b, ctx_b, e_b = esc_b
            uid_setor_p, ctx_p, e_p = esc_p
            sub_b, nome_b, _, campos_b = _extrair_campos_escalada(e_b)
            sub_p, nome_p, resumo_p, campos_p = _extrair_campos_escalada(e_p)
            alt_e: list[AlteracaoCampo] = []
            if uid_setor_b != uid_setor_p:
                _comparar_valores(alt_e, "Setor", ctx_b, ctx_p)
            _comparar_valores(alt_e, "Modalidade", sub_b, sub_p)
            mapa_b = {c: (v, md) for c, v, md in campos_b}
            for nome_c, val_p, md in campos_p:
                padrao_vazio: ValorCampoExtraido = () if isinstance(val_p, tuple) else ""
                val_b, _ = mapa_b.get(nome_c, (padrao_vazio, md))
                _comparar_valores(alt_e, nome_c, val_b, val_p, eh_markdown=md)
            if alt_e:
                entidades.append(
                    DiffEntidade(
                        tipo_entidade="escalada",
                        uid=uid,
                        nome_antes=nome_b,
                        nome_depois=nome_p,
                        contexto=ctx_p,
                        status="modificado",
                        subtipo_antes=sub_b,
                        subtipo_depois=sub_p,
                        resumo_curto=resumo_p,
                        alteracoes_campos=alt_e,
                    )
                )

    # 4. Imagens e arquivos externos (incluindo cópia seletiva para _base/)
    checksums_base = {a.caminho: a.checksum_sha256 for a in croqui_base.arquivos_externos}
    checksums_pr = {a.caminho: a.checksum_sha256 for a in croqui_pr.arquivos_externos}
    todos_caminhos_arq = list(
        dict.fromkeys(list(checksums_base.keys()) + list(checksums_pr.keys()))
    )
    diffs_imagens: list[DiffImagem] = []
    diffs_traducoes: list[DiffTraducao] = []
    imagens_alteradas_set: set[str] = set()
    caminhos_base_por_img: dict[str, str] = {}
    mapa_contextos_trad: dict[tuple[str, str], str] | None = None

    for caminho_rel in todos_caminhos_arq:
        sha_b = checksums_base.get(caminho_rel)
        sha_p = checksums_pr.get(caminho_rel)
        if sha_b == sha_p:
            continue
        if caminho_rel.startswith("traducoes/"):
            if mapa_contextos_trad is None:
                mapa_contextos_trad = _construir_mapa_contextos_traducao(croqui_base, croqui_pr)
            arq_b = dir_base / id_croqui / caminho_rel
            arq_p = dir_pr / id_croqui / caminho_rel
            idioma_pac = Path(caminho_rel).stem
            status_trad = (
                "adicionado" if sha_b is None else ("removido" if sha_p is None else "modificado")
            )
            diffs_traducoes.append(
                _comparar_pacote_traducao(
                    idioma=idioma_pac,
                    caminho_relativo=caminho_rel,
                    status=status_trad,
                    arq_base=arq_b,
                    arq_pr=arq_p,
                    mapa_contextos=mapa_contextos_trad,
                )
            )
            continue
        cat, onde = col_pr.usos_imagens.get(
            caminho_rel,
            col_base.usos_imagens.get(caminho_rel, ("markdown", f"Imagem em {caminho_rel}")),
        )
        arq_b = dir_base / id_croqui / caminho_rel
        arq_p = dir_pr / id_croqui / caminho_rel
        larg_b, alt_b, kb_b = _obter_dimensoes_e_peso_imagem(arq_b)
        larg_p, alt_p, kb_p = _obter_dimensoes_e_peso_imagem(arq_p)

        if sha_b is None:
            diffs_imagens.append(
                DiffImagem(
                    caminho_relativo=caminho_rel,
                    categoria=cat,
                    onde_usada=onde,
                    status="adicionado",
                    caminho_pr_relativo=f"{id_croqui}/{caminho_rel}",
                    caminho_base_relativo=None,
                    largura_depois=larg_p,
                    altura_depois=alt_p,
                    tamanho_kb_depois=kb_p,
                )
            )
            imagens_alteradas_set.add(caminho_rel)
        elif sha_p is None:
            rel_base = f"_base/{id_croqui}/{caminho_rel}"
            if arq_b.is_file():
                _copiar_para_base(arq_b, dir_pr, rel_base, copiados_base)
            caminhos_base_por_img[caminho_rel] = rel_base
            diffs_imagens.append(
                DiffImagem(
                    caminho_relativo=caminho_rel,
                    categoria=cat,
                    onde_usada=onde,
                    status="removido",
                    caminho_pr_relativo=None,
                    caminho_base_relativo=rel_base,
                    largura_antes=larg_b,
                    altura_antes=alt_b,
                    tamanho_kb_antes=kb_b,
                )
            )
            imagens_alteradas_set.add(caminho_rel)
        elif sha_b != sha_p:
            rel_base = f"_base/{id_croqui}/{caminho_rel}"
            if arq_b.is_file():
                _copiar_para_base(arq_b, dir_pr, rel_base, copiados_base)
            caminhos_base_por_img[caminho_rel] = rel_base
            diffs_imagens.append(
                DiffImagem(
                    caminho_relativo=caminho_rel,
                    categoria=cat,
                    onde_usada=onde,
                    status="modificado",
                    caminho_pr_relativo=f"{id_croqui}/{caminho_rel}",
                    caminho_base_relativo=rel_base,
                    largura_antes=larg_b,
                    altura_antes=alt_b,
                    largura_depois=larg_p,
                    altura_depois=alt_p,
                    tamanho_kb_antes=kb_b,
                    tamanho_kb_depois=kb_p,
                )
            )
            imagens_alteradas_set.add(caminho_rel)

    # Verifica thumbnail gerada em thumbnails/<id>.webp
    thumb_rel = f"thumbnails/{id_croqui}.webp"
    thumb_b = dir_base / thumb_rel
    thumb_p = dir_pr / thumb_rel
    if thumb_b.is_file() and thumb_p.is_file():
        if _calcular_sha256_arquivo(thumb_b) != _calcular_sha256_arquivo(thumb_p):
            rel_base_thumb = f"_base/{id_croqui}/{thumb_rel}"
            _copiar_para_base(thumb_b, dir_pr, rel_base_thumb, copiados_base)
            larg_b, alt_b, kb_b = _obter_dimensoes_e_peso_imagem(thumb_b)
            larg_p, alt_p, kb_p = _obter_dimensoes_e_peso_imagem(thumb_p)
            diffs_imagens.append(
                DiffImagem(
                    caminho_relativo=thumb_rel,
                    categoria="thumbnail",
                    onde_usada=f"Thumbnail global ({id_croqui})",
                    status="modificado",
                    caminho_pr_relativo=thumb_rel,
                    caminho_base_relativo=rel_base_thumb,
                    largura_antes=larg_b,
                    altura_antes=alt_b,
                    largura_depois=larg_p,
                    altura_depois=alt_p,
                    tamanho_kb_antes=kb_b,
                    tamanho_kb_depois=kb_p,
                )
            )

    # 5. Mapas
    caminhos_mapas = list(dict.fromkeys(list(col_base.mapas.keys()) + list(col_pr.mapas.keys())))
    diffs_mapas: list[DiffMapa] = []
    for caminho_m in caminhos_mapas:
        m_b_tupla = col_base.mapas.get(caminho_m)
        m_p_tupla = col_pr.mapas.get(caminho_m)
        m_b = m_b_tupla[1] if m_b_tupla else None
        m_p = m_p_tupla[1] if m_p_tupla else None
        ctx_m = m_p_tupla[0] if m_p_tupla else (m_b_tupla[0] if m_b_tupla else id_croqui)
        pontos_diff = _comparar_pontos_mapa(m_b, m_p)
        img_alterada = caminho_m in imagens_alteradas_set and m_b is not None and m_p is not None
        tem_ponto_alterado = any(p.status != "inalterado" for p in pontos_diff)

        if m_b is None:
            status_mapa = "adicionado"
        elif m_p is None:
            status_mapa = "removido"
        elif img_alterada or tem_ponto_alterado:
            status_mapa = "modificado"
        else:
            status_mapa = "inalterado"

        arq_mb = dir_base / id_croqui / caminho_m
        arq_mp = dir_pr / id_croqui / caminho_m
        _, _, kb_mb = _obter_dimensoes_e_peso_imagem(arq_mb)
        _, _, kb_mp = _obter_dimensoes_e_peso_imagem(arq_mp)

        diffs_mapas.append(
            DiffMapa(
                caminho_imagem=caminho_m,
                contexto=ctx_m,
                status=status_mapa,
                imagem_alterada=img_alterada,
                caminho_imagem_base_relativo=caminhos_base_por_img.get(caminho_m),
                largura_antes=m_b.largura_mapa if m_b else 0,
                altura_antes=m_b.altura_mapa if m_b else 0,
                largura_depois=m_p.largura_mapa if m_p else 0,
                altura_depois=m_p.altura_mapa if m_p else 0,
                tamanho_kb_antes=kb_mb,
                tamanho_kb_depois=kb_mp,
                pontos=pontos_diff,
            )
        )

    tem_mudanca = bool(
        eh_novo
        or alteracoes_meta
        or entidades
        or diffs_imagens
        or diffs_traducoes
        or any(m.status != "inalterado" for m in diffs_mapas)
    )
    status_croqui = "novo" if eh_novo else ("modificado" if tem_mudanca else "inalterado")

    return DiffCroqui(
        id_croqui=id_croqui,
        uid=croqui_pr.uid,
        nome=croqui_pr.nome,
        status=status_croqui,
        alteracoes_metadados=alteracoes_meta,
        entidades=entidades,
        mapas=diffs_mapas,
        imagens=diffs_imagens,
        traducoes=diffs_traducoes,
        arquivos_base_copiados=copiados_base,
    )


def calcular_diff_pull_request(
    dir_base: Path,
    dir_pr: Path,
    ids_croquis: list[str] | None = None,
) -> ResumoDiffPullRequest:
    """
    Calcula o diff semântico e visual entre os artefatos compilados na base e na Pull Request.
    Também copia seletivamente para `dir_pr/_base/<id>/` as imagens da base que foram
    modificadas ou removidas na PR.
    """
    if ids_croquis is None:
        ids_descobertos = sorted(
            p.name
            for p in dir_pr.iterdir()
            if p.is_dir() and not p.name.startswith("_") and (p / "compilado.binarypb").is_file()
        )
    else:
        ids_descobertos = [
            cid for cid in ids_croquis if (dir_pr / cid / "compilado.binarypb").is_file()
        ]

    resumo = ResumoDiffPullRequest()
    for cid in ids_descobertos:
        resumo.croquis.append(_processar_diff_croqui(cid, dir_base, dir_pr))
    return resumo
