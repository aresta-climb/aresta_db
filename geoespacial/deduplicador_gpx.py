# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Motor determinístico de deduplicação bidirecional, costura topológica e waypoints GPX."""

from __future__ import annotations

import difflib
import hashlib
import math
import unicodedata
import xml.etree.ElementTree as ET
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from aresta_api.proto.generated import croqui_pb2
from editor.core.spline_catmull_rom import Ponto2D
from editor.core.topologia_2d import (
    projetar_ponto_em_segmento_2d,
    simplificar_polilinha_rdp_2d,
)
from scripts.gerenciar_uids_lib import gerar_uid, validar_uid

RAIO_PARADA_METROS = 5.0
PASSO_AMOSTRAGEM_METROS = 4.0
CORREDOR_COINCIDENCIA_METROS = 10.0
COS_ANGULO_MAX_COINCIDENCIA = math.cos(math.radians(40.0))
COMPRIMENTO_MINIMO_RAMAL_METROS = 15.0
RAIO_SNAP_PONTA_METROS = 12.0
RAIO_SNAP_VERTICE_DIRETO_METROS = 8.0
DISTANCIA_MAX_WAYPOINT_MALHA_METROS = 25.0
RAIO_CLUSTER_WAYPOINT_METROS = 12.0
TAMANHO_CELULA_GRADE_M = 15.0


@dataclass(frozen=True)
class EntradaArquivoGpx:
    """Par `(nome_arquivo, conteudo_bytes)` de entrada para o deduplicador GPX."""

    nome_arquivo: str
    conteudo_bytes: bytes


@dataclass(frozen=True)
class PropostaIntegracaoGpx:
    """Resultado consolidado da deduplicação de um lote de arquivos `.gpx`."""

    mapa_proposto: croqui_pb2.MapaNavegacao
    arquivos_duplicados_ignorados: tuple[str, ...]
    waypoints_descartados_desconectados: int
    total_pontos_brutos: int
    indices_trechos_novos: tuple[int, ...]


@dataclass(frozen=True)
class _WaypointBruto:
    arquivo_origem: str
    lat_e7: int
    lon_e7: int
    titulo: str
    descricao: str


@dataclass
class _ArestaMutavel:
    nome: str
    modalidade: int
    sentido: int
    ocultar_osm: bool
    pontos_e7: list[tuple[int, int]]
    pontos_xy: list[Ponto2D]
    eh_nova: bool
    uid: str = ""


def _remover_acentos(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _normalizar_chave_texto(texto: str) -> str:
    limpo = " ".join(_remover_acentos(texto).casefold().split())
    return limpo


def _tag_local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _texto_filho(elem: ET.Element, nomes: tuple[str, ...]) -> str:
    for filho in elem:
        if _tag_local(filho.tag) in nomes and filho.text:
            txt = filho.text.strip()
            if txt:
                return txt
    return ""


def _parsear_xml_gpx(
    nome_arquivo: str, dados: bytes
) -> tuple[list[tuple[str, list[tuple[int, int]]]], list[_WaypointBruto]]:
    raiz = ET.fromstring(dados.decode("utf-8-sig", errors="replace"))
    trilhas: list[tuple[str, list[tuple[int, int]]]] = []
    waypoints: list[_WaypointBruto] = []

    for elem in raiz.iter():
        nome_tag = _tag_local(elem.tag)
        if nome_tag == "wpt":
            lat_s = elem.attrib.get("lat")
            lon_s = elem.attrib.get("lon")
            if lat_s is not None and lon_s is not None:
                waypoints.append(
                    _WaypointBruto(
                        arquivo_origem=nome_arquivo,
                        lat_e7=round(float(lat_s) * 10_000_000.0),
                        lon_e7=round(float(lon_s) * 10_000_000.0),
                        titulo=_texto_filho(elem, ("name",)),
                        descricao=_texto_filho(elem, ("desc", "cmt")),
                    )
                )
        elif nome_tag == "trk":
            nome_trk = _texto_filho(elem, ("name",)) or nome_arquivo.removesuffix(".gpx")
            for sub in elem:
                if _tag_local(sub.tag) == "trkseg":
                    pts_seg: list[tuple[int, int]] = []
                    for pt_el in sub:
                        if _tag_local(pt_el.tag) == "trkpt":
                            lat_s = pt_el.attrib.get("lat")
                            lon_s = pt_el.attrib.get("lon")
                            if lat_s is not None and lon_s is not None:
                                pts_seg.append(
                                    (
                                        round(float(lat_s) * 10_000_000.0),
                                        round(float(lon_s) * 10_000_000.0),
                                    )
                                )
                    if len(pts_seg) >= 2:
                        trilhas.append((nome_trk, pts_seg))
        elif nome_tag == "rte":
            nome_rte = _texto_filho(elem, ("name",)) or nome_arquivo.removesuffix(".gpx")
            pts_rte: list[tuple[int, int]] = []
            for pt_el in elem:
                if _tag_local(pt_el.tag) == "rtept":
                    lat_s = pt_el.attrib.get("lat")
                    lon_s = pt_el.attrib.get("lon")
                    if lat_s is not None and lon_s is not None:
                        pts_rte.append(
                            (
                                round(float(lat_s) * 10_000_000.0),
                                round(float(lon_s) * 10_000_000.0),
                            )
                        )
            if len(pts_rte) >= 2:
                trilhas.append((nome_rte, pts_rte))

    return trilhas, waypoints


class _ProjeccaoPlanaLocal:
    """Projeção métrica planar bijetiva centrada na área do croqui."""

    def __init__(self, lat_ref_e7: int, lon_ref_e7: int) -> None:
        self.lat_ref_e7 = lat_ref_e7
        self.lon_ref_e7 = lon_ref_e7
        self.escala_y = (math.pi / 180.0) * 6371000.0 / 10_000_000.0
        fator_lon = max(0.05, math.cos(math.radians(lat_ref_e7 / 10_000_000.0)))
        self.escala_x = self.escala_y * fator_lon

    def para_xy(self, lat_e7: int, lon_e7: int) -> Ponto2D:
        return Ponto2D(
            (lon_e7 - self.lon_ref_e7) * self.escala_x,
            (lat_e7 - self.lat_ref_e7) * self.escala_y,
        )

    def para_e7(self, p: Ponto2D) -> tuple[int, int]:
        return (
            self.lat_ref_e7 + round(p.y / self.escala_y),
            self.lon_ref_e7 + round(p.x / self.escala_x),
        )


def _colapsar_nuvens_parada(pontos: Sequence[Ponto2D]) -> list[Ponto2D]:
    """Colapsa janelas contíguas contidas em raio `<= 5m` preservando início e fim exatos."""
    n = len(pontos)
    limpos: list[Ponto2D] = [pontos[0]]
    i = 1
    while i < n - 1:
        ancora = pontos[i]
        j = i + 1
        while j < n - 1 and ancora.distancia_ate(pontos[j]) <= RAIO_PARADA_METROS:
            j += 1
        candidato = (
            Ponto2D(
                sum(pontos[k].x for k in range(i, j)) / (j - i),
                sum(pontos[k].y for k in range(i, j)) / (j - i),
            )
            if j - i > 1
            else ancora
        )
        if limpos[-1].distancia_ate(candidato) > 0.5:
            limpos.append(candidato)
        i = j
    if limpos[-1].distancia_ate(pontos[-1]) > 0.01:
        limpos.append(pontos[-1])
    return limpos if len(limpos) >= 2 else [pontos[0], pontos[-1]]


def _reamostrar_polilinha(
    pontos: Sequence[Ponto2D],
    passo_m: float = PASSO_AMOSTRAGEM_METROS,
) -> list[tuple[Ponto2D, float, float]]:
    """Reamostra a polilinha em passos regulares retornando `(ponto, tx, ty)`."""
    amostrados: list[Ponto2D] = [pontos[0]]
    restante = passo_m
    for i in range(len(pontos) - 1):
        p0 = pontos[i]
        p1 = pontos[i + 1]
        dx = p1.x - p0.x
        dy = p1.y - p0.y
        seg_len = math.hypot(dx, dy)
        if seg_len > 1e-6:
            ux = dx / seg_len
            uy = dy / seg_len
            avanco = restante
            while avanco <= seg_len:
                amostrados.append(Ponto2D(p0.x + ux * avanco, p0.y + uy * avanco))
                avanco += passo_m
            restante = avanco - seg_len

    if amostrados[-1].distancia_ate(pontos[-1]) > 0.25 or len(amostrados) == 1:
        amostrados.append(pontos[-1])

    resultado: list[tuple[Ponto2D, float, float]] = []
    total = len(amostrados)
    for k in range(total):
        pa = amostrados[max(0, k - 1)]
        pb = amostrados[min(total - 1, k + 1)]
        vx = pb.x - pa.x
        vy = pb.y - pa.y
        norma = math.hypot(vx, vy)
        tx, ty = (vx / norma, vy / norma) if norma > 1e-9 else (1.0, 0.0)
        resultado.append((amostrados[k], tx, ty))
    return resultado


def _comprimento_xy(pontos: Sequence[Ponto2D]) -> float:
    return sum(pontos[i].distancia_ate(pontos[i + 1]) for i in range(len(pontos) - 1))


def _inferir_tipo_marco(titulo: str, descricao: str) -> int:
    texto = _normalizar_chave_texto(f"{titulo} {descricao}")
    if "rapel" in texto:
        return int(croqui_pb2.TipoMarco.ANCORAGEM_RAPEL)
    if any(p in texto for p in ("agua", "nascente", "bica", "corrego")):
        return int(croqui_pb2.TipoMarco.AGUA)
    if any(p in texto for p in ("porteira", "cancela", "portao")):
        return int(croqui_pb2.TipoMarco.PORTEIRA)
    if any(p in texto for p in ("perigo", "abelha", "marimbondo", "vespa", "queda")):
        return int(croqui_pb2.TipoMarco.PERIGO)
    if any(p in texto for p in ("sinal", "celular", "4g", "5g")):
        return int(croqui_pb2.TipoMarco.SINAL_CELULAR)
    if any(p in texto for p in ("cabo", "corda fixa", "trepa")):
        return int(croqui_pb2.TipoMarco.TRECHO_TECNICO)
    return int(croqui_pb2.TipoMarco.ORIENTACAO_BIFURCACAO)


def _sugerir_alvo_uid_catalogo(
    titulo: str,
    entidades_catalogo: Sequence[tuple[str, str]],
) -> str | None:
    """Retorna `uid` quando `titulo` casa difusamente ou por prefixo limpo de setor/bloco."""
    if not titulo or not entidades_catalogo:
        return None
    chave_wpt = _normalizar_chave_texto(titulo)
    for prefixo in ("setor ", "bloco ", "boulder ", "via ", "grupo ", "parede "):
        if chave_wpt.startswith(prefixo):
            chave_wpt = chave_wpt[len(prefixo) :].strip()
    if len(chave_wpt) < 3:
        return None

    melhor_uid: str | None = None
    melhor_score = 0.0
    for uid, nome_ent in entidades_catalogo:
        chave_ent = _normalizar_chave_texto(nome_ent)
        for prefixo in ("setor ", "bloco ", "grupo "):
            if chave_ent.startswith(prefixo):
                chave_ent = chave_ent[len(prefixo) :].strip()
        if not chave_ent:
            continue
        if chave_wpt == chave_ent:
            return uid
        score = difflib.SequenceMatcher(None, chave_wpt, chave_ent).ratio()
        if len(chave_ent) >= 4 and (chave_ent in chave_wpt or chave_wpt in chave_ent):
            score = max(score, 0.86)
        if score >= 0.80 and score > melhor_score:
            melhor_score = score
            melhor_uid = uid
    return melhor_uid


def deduplicar_lote_gpx(
    arquivos: Sequence[EntradaArquivoGpx],
    *,
    mapa_existente: croqui_pb2.MapaNavegacao | None = None,
    entidades_catalogo: Sequence[tuple[str, str]] = (),
) -> PropostaIntegracaoGpx:
    """
    Deduplica um lote de arquivos `.gpx` contra `mapa_existente` (se houver), fatiando
    bifurcações, preservando loops e consolidando waypoints contra a malha total unificada.
    """
    hashes_vistos: set[str] = set()
    duplicados: list[str] = []
    trilhas_brutas: list[tuple[str, list[tuple[int, int]]]] = []
    waypoints_brutos: list[_WaypointBruto] = []
    total_pontos_brutos = 0

    for arq in arquivos:
        digest = hashlib.sha256(arq.conteudo_bytes).hexdigest()
        if digest in hashes_vistos:
            duplicados.append(arq.nome_arquivo)
            continue
        hashes_vistos.add(digest)
        trks, wpts = _parsear_xml_gpx(arq.nome_arquivo, arq.conteudo_bytes)
        for _, pts in trks:
            total_pontos_brutos += len(pts)
        trilhas_brutas.extend(trks)
        waypoints_brutos.extend(wpts)

    todos_ref: list[tuple[int, int]] = []
    if mapa_existente is not None:
        for t in mapa_existente.trechos:
            for p in t.pontos:
                todos_ref.append((p.latitude, p.longitude))
    for _, pts in trilhas_brutas:
        todos_ref.extend(pts)
    for w in waypoints_brutos:
        todos_ref.append((w.lat_e7, w.lon_e7))

    if not todos_ref:
        vazio = croqui_pb2.MapaNavegacao()
        if mapa_existente is not None:
            vazio.CopyFrom(mapa_existente)
        return PropostaIntegracaoGpx(
            mapa_proposto=vazio,
            arquivos_duplicados_ignorados=tuple(duplicados),
            waypoints_descartados_desconectados=0,
            total_pontos_brutos=0,
            indices_trechos_novos=(),
        )

    lat_ref = round(sum(p[0] for p in todos_ref) / len(todos_ref))
    lon_ref = round(sum(p[1] for p in todos_ref) / len(todos_ref))
    proj = _ProjeccaoPlanaLocal(lat_ref, lon_ref)

    arestas: list[_ArestaMutavel] = []
    if mapa_existente is not None:
        for t in mapa_existente.trechos:
            pts_e7 = [(p.latitude, p.longitude) for p in t.pontos]
            if len(pts_e7) >= 2:
                arestas.append(
                    _ArestaMutavel(
                        nome=t.nome,
                        modalidade=int(t.modalidade),
                        sentido=int(t.sentido),
                        ocultar_osm=bool(t.ocultar_exportacao_osm),
                        pontos_e7=pts_e7,
                        pontos_xy=[proj.para_xy(la, lo) for la, lo in pts_e7],
                        eh_nova=False,
                        uid=str(t.uid or ""),
                    )
                )

    grade_segs: dict[tuple[int, int], list[tuple[Ponto2D, Ponto2D, float, float]]] = defaultdict(
        list
    )

    def _indexar_segmento_na_grade(a: Ponto2D, b: Ponto2D) -> None:
        dx = b.x - a.x
        dy = b.y - a.y
        comp = max(1e-6, math.hypot(dx, dy))
        tx, ty = dx / comp, dy / comp
        ix0 = int(math.floor(min(a.x, b.x) / TAMANHO_CELULA_GRADE_M))
        ix1 = int(math.floor(max(a.x, b.x) / TAMANHO_CELULA_GRADE_M))
        iy0 = int(math.floor(min(a.y, b.y) / TAMANHO_CELULA_GRADE_M))
        iy1 = int(math.floor(max(a.y, b.y) / TAMANHO_CELULA_GRADE_M))
        item = (a, b, tx, ty)
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                grade_segs[(ix, iy)].append(item)

    def _reconstruir_grade() -> None:
        grade_segs.clear()
        for ar in arestas:
            for i in range(len(ar.pontos_xy) - 1):
                _indexar_segmento_na_grade(ar.pontos_xy[i], ar.pontos_xy[i + 1])

    _reconstruir_grade()

    def _coincide_com_grade(pt: Ponto2D, tx: float, ty: float) -> bool:
        cx = int(math.floor(pt.x / TAMANHO_CELULA_GRADE_M))
        cy = int(math.floor(pt.y / TAMANHO_CELULA_GRADE_M))
        for bx in (cx - 1, cx, cx + 1):
            for by in (cy - 1, cy, cy + 1):
                for sa, sb, stx, sty in grade_segs.get((bx, by), ()):
                    if abs(tx * stx + ty * sty) >= COS_ANGULO_MAX_COINCIDENCIA:
                        _, _, d = projetar_ponto_em_segmento_2d(pt, sa, sb)
                        if d <= CORREDOR_COINCIDENCIA_METROS:
                            return True
        return False

    def _distancia_minima_ate_malha(pt: Ponto2D) -> tuple[float, int, int, Ponto2D]:
        melhor_d = float("inf")
        melhor_ar = -1
        melhor_seg = -1
        melhor_proj = pt
        for idx_ar, ar in enumerate(arestas):
            for idx_s in range(len(ar.pontos_xy) - 1):
                p_proj, _, d = projetar_ponto_em_segmento_2d(
                    pt, ar.pontos_xy[idx_s], ar.pontos_xy[idx_s + 1]
                )
                if d < melhor_d:
                    melhor_d = d
                    melhor_ar = idx_ar
                    melhor_seg = idx_s
                    melhor_proj = p_proj
        return melhor_d, melhor_ar, melhor_seg, melhor_proj

    def _conectar_ponta_na_malha(pt: Ponto2D) -> tuple[tuple[int, int], Ponto2D]:
        if not arestas:
            e7 = proj.para_e7(pt)
            return e7, proj.para_xy(*e7)

        # 1. Snap direto em extremidade já existente (<= 8m)
        melhor_ext_d = float("inf")
        melhor_ext: tuple[tuple[int, int], Ponto2D] | None = None
        for ar in arestas:
            for idx_p in (0, -1):
                d_ext = pt.distancia_ate(ar.pontos_xy[idx_p])
                if d_ext <= RAIO_SNAP_VERTICE_DIRETO_METROS and d_ext < melhor_ext_d:
                    melhor_ext_d = d_ext
                    melhor_ext = (ar.pontos_e7[idx_p], ar.pontos_xy[idx_p])
        if melhor_ext is not None:
            return melhor_ext

        # 2. Projeção e fatiamento automático da aresta interceptada (<= 12m)
        d_seg, idx_ar, idx_s, p_proj = _distancia_minima_ate_malha(pt)
        if d_seg <= RAIO_SNAP_PONTA_METROS and idx_ar >= 0:
            ar_alvo = arestas[idx_ar]
            corte_e7 = proj.para_e7(p_proj)
            if corte_e7 in (ar_alvo.pontos_e7[0], ar_alvo.pontos_e7[-1]):
                idx_ext = 0 if corte_e7 == ar_alvo.pontos_e7[0] else -1
                return ar_alvo.pontos_e7[idx_ext], ar_alvo.pontos_xy[idx_ext]

            corte_xy = proj.para_xy(*corte_e7)
            e7_1 = [*ar_alvo.pontos_e7[: idx_s + 1], corte_e7]
            xy_1 = [*ar_alvo.pontos_xy[: idx_s + 1], corte_xy]
            e7_2 = [corte_e7, *ar_alvo.pontos_e7[idx_s + 1 :]]
            xy_2 = [corte_xy, *ar_alvo.pontos_xy[idx_s + 1 :]]

            sub1 = _ArestaMutavel(
                nome=ar_alvo.nome,
                modalidade=ar_alvo.modalidade,
                sentido=ar_alvo.sentido,
                ocultar_osm=ar_alvo.ocultar_osm,
                pontos_e7=e7_1,
                pontos_xy=xy_1,
                eh_nova=ar_alvo.eh_nova,
                uid=ar_alvo.uid,
            )
            sub2 = _ArestaMutavel(
                nome=ar_alvo.nome,
                modalidade=ar_alvo.modalidade,
                sentido=ar_alvo.sentido,
                ocultar_osm=ar_alvo.ocultar_osm,
                pontos_e7=e7_2,
                pontos_xy=xy_2,
                eh_nova=ar_alvo.eh_nova,
            )
            arestas[idx_ar : idx_ar + 1] = [sub1, sub2]
            _reconstruir_grade()
            return corte_e7, corte_xy

        e7_livre = proj.para_e7(pt)
        return e7_livre, proj.para_xy(*e7_livre)

    # Ordena trilhas novas das mais curtas/diretas para as mais longas
    trilhas_preparadas: list[tuple[float, str, list[tuple[Ponto2D, float, float]]]] = []
    for nome_trk, pts_e7 in trilhas_brutas:
        pts_xy = _colapsar_nuvens_parada([proj.para_xy(la, lo) for la, lo in pts_e7])
        amostrados = _reamostrar_polilinha(pts_xy)
        comp = _comprimento_xy([p for p, _, _ in amostrados])
        trilhas_preparadas.append((comp, nome_trk, amostrados))

    trilhas_preparadas.sort(key=lambda item: (round(item[0], 1), item[1]))

    for _, nome_trk, passos in trilhas_preparadas:
        m = len(passos)
        coincidente = [False] * m
        historico_proprio: list[tuple[int, Ponto2D, float, float]] = []

        for k, (pt_k, tx_k, ty_k) in enumerate(passos):
            if _coincide_com_grade(pt_k, tx_k, ty_k):
                coincidente[k] = True
                continue
            # Auto-retracing dentro da própria caminhada: sentido oposto exige delta >= 1; mesmo sentido exige delta >= 8
            achou_proprio = False
            for j_ant, pt_ant, tx_ant, ty_ant in historico_proprio:
                dot = tx_k * tx_ant + ty_k * ty_ant
                if (dot <= -COS_ANGULO_MAX_COINCIDENCIA and (k - j_ant) >= 1) or (
                    dot >= COS_ANGULO_MAX_COINCIDENCIA and (k - j_ant) >= 8
                ):
                    if pt_k.distancia_ate(pt_ant) <= CORREDOR_COINCIDENCIA_METROS:
                        achou_proprio = True
                        break
            if achou_proprio:
                coincidente[k] = True
            else:
                historico_proprio.append((k, pt_k, tx_k, ty_k))

        # Extrai intervalos contíguos INEDITO
        i = 0
        while i < m:
            if coincidente[i]:
                i += 1
                continue
            j = i
            while j < m and not coincidente[j]:
                j += 1

            # Estende 1 passo na transição para tocar suavemente o tronco
            ini_seg = max(0, i - 1) if i > 0 else i
            fim_seg = min(m - 1, j) if j < m else j - 1
            cadeia_xy = [passos[u][0] for u in range(ini_seg, fim_seg + 1)]
            comp_cadeia = _comprimento_xy(cadeia_xy)

            # Suprime micro-bolhas paralelas (< 15m com ambas as pontas coladas na malha)
            eh_micro_bolha = (
                comp_cadeia < COMPRIMENTO_MINIMO_RAMAL_METROS
                and bool(arestas)
                and _distancia_minima_ate_malha(cadeia_xy[0])[0] <= CORREDOR_COINCIDENCIA_METROS
                and _distancia_minima_ate_malha(cadeia_xy[-1])[0] <= CORREDOR_COINCIDENCIA_METROS
            )
            if not eh_micro_bolha and comp_cadeia >= 3.0:
                ini_e7, ini_xy = _conectar_ponta_na_malha(cadeia_xy[0])
                fim_e7, fim_xy = _conectar_ponta_na_malha(cadeia_xy[-1])
                ajustada_xy = [ini_xy, *cadeia_xy[1:-1], fim_xy]
                simplificada_xy = simplificar_polilinha_rdp_2d(ajustada_xy, tolerancia=1.8)
                pts_novos_e7 = [
                    ini_e7,
                    *(proj.para_e7(p) for p in simplificada_xy[1:-1]),
                    fim_e7,
                ]
                # Remove eventuais duplicatas adjacentes após quantização E7
                pts_limpos_e7: list[tuple[int, int]] = []
                for par in pts_novos_e7:
                    if not pts_limpos_e7 or pts_limpos_e7[-1] != par:
                        pts_limpos_e7.append(par)
                if len(pts_limpos_e7) >= 2:
                    pts_limpos_xy = [proj.para_xy(la, lo) for la, lo in pts_limpos_e7]
                    nova_ar = _ArestaMutavel(
                        nome=nome_trk,
                        modalidade=int(croqui_pb2.ModalidadeTrecho.TRILHA_FACIL),
                        sentido=int(croqui_pb2.SentidoTrecho.BIDIRECIONAL),
                        ocultar_osm=False,
                        pontos_e7=pts_limpos_e7,
                        pontos_xy=pts_limpos_xy,
                        eh_nova=True,
                    )
                    arestas.append(nova_ar)
                    for idx_s in range(len(pts_limpos_xy) - 1):
                        _indexar_segmento_na_grade(pts_limpos_xy[idx_s], pts_limpos_xy[idx_s + 1])
            i = j

    # Constrói MapaNavegacao proposto preservando estacionamentos/destinos/marcos existentes
    mapa_out = croqui_pb2.MapaNavegacao()
    if mapa_existente is not None:
        mapa_out.estacionamentos.extend(mapa_existente.estacionamentos)
        mapa_out.destinos.extend(mapa_existente.destinos)
        mapa_out.marcos.extend(mapa_existente.marcos)
        if mapa_existente.HasField("base_vetorial"):
            mapa_out.base_vetorial.CopyFrom(mapa_existente.base_vetorial)

    indices_novos: list[int] = []
    uids_trechos_usados: set[str] = set()
    for idx_t, ar in enumerate(arestas):
        uid_trecho = (
            ar.uid if validar_uid(ar.uid) and ar.uid not in uids_trechos_usados else gerar_uid()
        )
        uids_trechos_usados.add(uid_trecho)
        t_pb = mapa_out.trechos.add(
            uid=uid_trecho,
            nome=ar.nome,
            modalidade=ar.modalidade,
            sentido=ar.sentido,
            ocultar_exportacao_osm=ar.ocultar_osm,
        )
        for la, lo in ar.pontos_e7:
            t_pb.pontos.add(latitude=la, longitude=lo)
        if ar.eh_nova:
            indices_novos.append(idx_t)

    # Reconciliação de waypoints contra a malha total unificada
    descartados_wpt = 0
    ancorados: list[tuple[Ponto2D, tuple[int, int], _WaypointBruto]] = []

    extremidades_malha: list[tuple[tuple[int, int], Ponto2D]] = []
    for ar in arestas:
        extremidades_malha.append((ar.pontos_e7[0], ar.pontos_xy[0]))
        extremidades_malha.append((ar.pontos_e7[-1], ar.pontos_xy[-1]))

    for w in waypoints_brutos:
        w_xy = proj.para_xy(w.lat_e7, w.lon_e7)
        if arestas:
            d_malha, _, _, p_proj_w = _distancia_minima_ate_malha(w_xy)
            if d_malha > DISTANCIA_MAX_WAYPOINT_MALHA_METROS:
                descartados_wpt += 1
                continue
            # Ancora preferencialmente em bifurcação/extremidade próxima (<= 8m)
            melhor_no = next(
                (
                    (e7_n, xy_n)
                    for e7_n, xy_n in extremidades_malha
                    if w_xy.distancia_ate(xy_n) <= RAIO_SNAP_VERTICE_DIRETO_METROS
                ),
                None,
            )
            if melhor_no is not None:
                ancora_e7, ancora_xy = melhor_no
            else:
                ancora_e7 = proj.para_e7(p_proj_w)
                ancora_xy = proj.para_xy(*ancora_e7)
        else:
            ancora_e7 = (w.lat_e7, w.lon_e7)
            ancora_xy = w_xy

        ancorados.append((ancora_xy, ancora_e7, w))

    # Agrupa waypoints aceitos num raio <= 12m
    clusters: list[list[tuple[Ponto2D, tuple[int, int], _WaypointBruto]]] = []
    for item_w in ancorados:
        adicionado = False
        for cl in clusters:
            if item_w[0].distancia_ate(cl[0][0]) <= RAIO_CLUSTER_WAYPOINT_METROS:
                cl.append(item_w)
                adicionado = True
                break
        if not adicionado:
            clusters.append([item_w])

    coords_est_existentes = [
        proj.para_xy(e.localizacao.latitude, e.localizacao.longitude)
        for e in mapa_out.estacionamentos
    ]
    alvos_dest_existentes = {d.alvo_uid for d in mapa_out.destinos if d.alvo_uid}

    for cl in clusters:
        _, coord_e7_cl, primeiro_w = cl[0]
        variantes_unicas: dict[tuple[str, str], _WaypointBruto] = {}
        for _, _, wb in cl:
            chave_txt = (
                _normalizar_chave_texto(wb.titulo),
                _normalizar_chave_texto(wb.descricao),
            )
            if chave_txt not in variantes_unicas:
                variantes_unicas[chave_txt] = wb

        tem_conflito = len(variantes_unicas) > 1
        titulo_limpo = " ".join(primeiro_w.titulo.split())
        desc_limpa = primeiro_w.descricao.strip()
        chave_titulo = _normalizar_chave_texto(titulo_limpo)

        # 1. Estacionamento
        if any(p in chave_titulo for p in ("estacionamento", "parking", "parada carro")):
            xy_cl = cl[0][0]
            if not any(xy_cl.distancia_ate(ex) <= 20.0 for ex in coords_est_existentes):
                est_novo = mapa_out.estacionamentos.add(
                    uid=gerar_uid(),
                    nome=titulo_limpo or "Estacionamento",
                    descricao=desc_limpa,
                )
                est_novo.localizacao.latitude = coord_e7_cl[0]
                est_novo.localizacao.longitude = coord_e7_cl[1]
                coords_est_existentes.append(xy_cl)
            continue

        # 2. Destino de escalada vinculado por alvo_uid
        uid_sugerido = _sugerir_alvo_uid_catalogo(titulo_limpo, entidades_catalogo)
        if uid_sugerido is not None and uid_sugerido not in alvos_dest_existentes:
            dest_novo = mapa_out.destinos.add(alvo_uid=uid_sugerido)
            dest_novo.localizacao.latitude = coord_e7_cl[0]
            dest_novo.localizacao.longitude = coord_e7_cl[1]
            if tem_conflito:
                for wb_v in variantes_unicas.values():
                    vc = dest_novo.variantes_conflito.add(
                        arquivo_origem=wb_v.arquivo_origem,
                        titulo=" ".join(wb_v.titulo.split()),
                        descricao=wb_v.descricao.strip(),
                    )
                    vc.localizacao_original.latitude = wb_v.lat_e7
                    vc.localizacao_original.longitude = wb_v.lon_e7
            alvos_dest_existentes.add(uid_sugerido)
            continue

        # 3. Marco intermediário de navegação (ponto único, com variantes_conflito se divergir)
        marco_novo = mapa_out.marcos.add(
            uid=gerar_uid(),
            tipo=_inferir_tipo_marco(titulo_limpo, desc_limpa),
            titulo=titulo_limpo or "Marco",
            descricao=desc_limpa,
        )
        marco_novo.localizacao.latitude = coord_e7_cl[0]
        marco_novo.localizacao.longitude = coord_e7_cl[1]
        if tem_conflito:
            for wb_v in variantes_unicas.values():
                vc = marco_novo.variantes_conflito.add(
                    arquivo_origem=wb_v.arquivo_origem,
                    titulo=" ".join(wb_v.titulo.split()),
                    descricao=wb_v.descricao.strip(),
                )
                vc.localizacao_original.latitude = wb_v.lat_e7
                vc.localizacao_original.longitude = wb_v.lon_e7

    return PropostaIntegracaoGpx(
        mapa_proposto=mapa_out,
        arquivos_duplicados_ignorados=tuple(duplicados),
        waypoints_descartados_desconectados=descartados_wpt,
        total_pontos_brutos=total_pontos_brutos,
        indices_trechos_novos=tuple(indices_novos),
    )
