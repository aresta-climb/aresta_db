# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Primitivas topológicas e geométricas 2D puras compartilhadas entre Mapas e Navegação."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any

from editor.core.spline_catmull_rom import Ponto2D


class TipoSnap2D(Enum):
    """Natureza geométrica do alvo capturado pelo snap magnético 2D."""

    LIVRE = "livre"
    VERTICE = "vertice"
    SEGMENTO = "segmento"


@dataclass(frozen=True)
class AlvoSnap2D:
    """Representa um elemento geométrico 2D (ponto discreto, conjunto de vértices ou polilinha)."""

    id_alvo: str
    pontos: tuple[Ponto2D, ...]
    eh_polilinha: bool = True
    rotulo: str | None = None


@dataclass(frozen=True)
class ResultadoSnap2D:
    """Resultado imutável do cálculo de atração magnética 2D."""

    tipo: TipoSnap2D
    coordenada: Ponto2D
    id_alvo: str | None = None
    indice_vertice: int | None = None
    indice_segmento: int | None = None
    fator_t: float | None = None
    rotulo: str | None = None


def projetar_ponto_em_segmento_2d(
    p: Ponto2D,
    a: Ponto2D,
    b: Ponto2D,
) -> tuple[Ponto2D, float, float]:
    """Projeta `p` ortogonalmente sobre o segmento `ab`, retornando `(projecao, t, distancia)`."""
    dx = b.x - a.x
    dy = b.y - a.y
    comp2 = dx * dx + dy * dy
    if comp2 <= 1e-9:
        return a, 0.0, p.distancia_ate(a)

    t = max(0.0, min(1.0, ((p.x - a.x) * dx + (p.y - a.y) * dy) / comp2))
    proj = Ponto2D(a.x + t * dx, a.y + t * dy)
    return proj, t, p.distancia_ate(proj)


def calcular_snap_2d(
    ponto: Ponto2D,
    alvos: Sequence[AlvoSnap2D],
    *,
    raio_snap: float = 15.0,
    ignorar_ids: frozenset[str] = frozenset(),
    snap_ativo: bool = True,
) -> ResultadoSnap2D:
    """
    Calcula o snap magnético 2D priorizando vértices/centros discretos sobre segmentos.
    Quando `snap_ativo` é `False` (ex.: tecla `Alt`), retorna `TipoSnap2D.LIVRE`.
    """
    if not snap_ativo:
        return ResultadoSnap2D(tipo=TipoSnap2D.LIVRE, coordenada=ponto)

    melhor_dist_v = float("inf")
    snap_v: ResultadoSnap2D | None = None
    for alvo in alvos:
        if alvo.id_alvo in ignorar_ids:
            continue
        for idx_v, pt_v in enumerate(alvo.pontos):
            d = ponto.distancia_ate(pt_v)
            if d <= raio_snap and d < melhor_dist_v:
                melhor_dist_v = d
                snap_v = ResultadoSnap2D(
                    tipo=TipoSnap2D.VERTICE,
                    coordenada=pt_v,
                    id_alvo=alvo.id_alvo,
                    indice_vertice=idx_v,
                    rotulo=alvo.rotulo,
                )
    if snap_v is not None:
        return snap_v

    melhor_dist_s = float("inf")
    snap_s: ResultadoSnap2D | None = None
    for alvo in alvos:
        if not alvo.eh_polilinha or alvo.id_alvo in ignorar_ids or len(alvo.pontos) < 2:
            continue
        for idx_s in range(len(alvo.pontos) - 1):
            proj, t, d = projetar_ponto_em_segmento_2d(
                ponto, alvo.pontos[idx_s], alvo.pontos[idx_s + 1]
            )
            if d <= raio_snap and d < melhor_dist_s:
                melhor_dist_s = d
                snap_s = ResultadoSnap2D(
                    tipo=TipoSnap2D.SEGMENTO,
                    coordenada=proj,
                    id_alvo=alvo.id_alvo,
                    indice_segmento=idx_s,
                    fator_t=t,
                    rotulo=alvo.rotulo,
                )
    if snap_s is not None:
        return snap_s

    return ResultadoSnap2D(tipo=TipoSnap2D.LIVRE, coordenada=ponto)


def simplificar_polilinha_rdp_2d(pontos: Sequence[Ponto2D], tolerancia: float) -> list[Ponto2D]:
    """Simplifica uma polilinha 2D via Ramer-Douglas-Peucker preservando as extremidades."""
    if len(pontos) <= 2:
        return list(pontos)

    manter = [False] * len(pontos)
    manter[0] = True
    manter[-1] = True
    pilha: list[tuple[int, int]] = [(0, len(pontos) - 1)]

    while pilha:
        ini, fim = pilha.pop()
        if fim - ini <= 1:
            continue
        max_dist = -1.0
        idx_max = ini
        p_ini = pontos[ini]
        p_fim = pontos[fim]
        for i in range(ini + 1, fim):
            _, _, d = projetar_ponto_em_segmento_2d(pontos[i], p_ini, p_fim)
            if d > max_dist:
                max_dist = d
                idx_max = i
        if max_dist > tolerancia:
            manter[idx_max] = True
            pilha.append((ini, idx_max))
            pilha.append((idx_max, fim))

    return [pt for pt, ok in zip(pontos, manter) if ok]


def fatiar_polilinha_2d(
    pontos: Sequence[Ponto2D],
    indice_segmento: int,
    ponto_corte: Ponto2D,
    tolerancia_vertice: float = 1e-6,
) -> tuple[list[Ponto2D], list[Ponto2D]]:
    """Divide `pontos` em duas polilinhas conectadas exatamente em `ponto_corte`."""
    if indice_segmento < 0 or indice_segmento >= len(pontos) - 1:
        raise ValueError(f"Índice de segmento inválido para fatiamento: {indice_segmento}.")

    parte_1 = list(pontos[: indice_segmento + 1])
    if parte_1[-1].distancia_ate(ponto_corte) > tolerancia_vertice:
        parte_1.append(ponto_corte)

    parte_2 = [ponto_corte]
    for pt in pontos[indice_segmento + 1 :]:
        if parte_2[-1].distancia_ate(pt) > tolerancia_vertice:
            parte_2.append(pt)

    return parte_1, parte_2


def juntar_polilinhas_adjacentes_2d(
    pontos_a: Sequence[Ponto2D],
    pontos_b: Sequence[Ponto2D],
    tolerancia_conexao: float = 1e-6,
) -> list[Ponto2D] | None:
    """Funde duas polilinhas que compartilham uma extremidade dentro de `tolerancia_conexao`."""
    a = list(pontos_a)
    b = list(pontos_b)
    if a[-1].distancia_ate(b[0]) <= tolerancia_conexao:
        return a + b[1:]
    if a[-1].distancia_ate(b[-1]) <= tolerancia_conexao:
        return a + list(reversed(b))[1:]
    if a[0].distancia_ate(b[0]) <= tolerancia_conexao:
        return list(reversed(a)) + b[1:]
    if a[0].distancia_ate(b[-1]) <= tolerancia_conexao:
        return b + a[1:]
    return None


def ponto_em_caixa_2d(
    p: Ponto2D,
    caixa: tuple[float, float, float, float],
) -> bool:
    """Retorna `True` se `p` estiver dentro de `(min_x, min_y, max_x, max_y)`."""
    min_x, min_y, max_x, max_y = caixa
    return min_x <= p.x <= max_x and min_y <= p.y <= max_y


def _segmento_recorta_caixa(
    a: Ponto2D,
    b: Ponto2D,
    caixa: tuple[float, float, float, float],
) -> bool:
    """Teste paramétrico de Liang-Barsky para interseção segmento-retângulo."""
    min_x, min_y, max_x, max_y = caixa
    dx = b.x - a.x
    dy = b.y - a.y
    t0, t1 = 0.0, 1.0
    for p_val, q_val in (
        (-dx, a.x - min_x),
        (dx, max_x - a.x),
        (-dy, a.y - min_y),
        (dy, max_y - a.y),
    ):
        if abs(p_val) <= 1e-12:
            if q_val < 0.0:
                return False
        else:
            r = q_val / p_val
            if p_val < 0.0:
                if r > t1:
                    return False
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return False
                if r < t1:
                    t1 = r
    return t0 <= t1


def polilinha_intersecta_caixa_2d(
    pontos: Sequence[Ponto2D],
    caixa: tuple[float, float, float, float],
) -> bool:
    """Retorna `True` se qualquer vértice ou segmento da polilinha cruzar `caixa`."""
    if any(ponto_em_caixa_2d(pt, caixa) for pt in pontos):
        return True
    return any(
        _segmento_recorta_caixa(pontos[i], pontos[i + 1], caixa) for i in range(len(pontos) - 1)
    )


def extrair_alvos_snap_mapa_pois(
    pois: Sequence[Any],
    *,
    ignorar_uid: str = "",
) -> list[AlvoSnap2D]:
    """Converte `Mapa.PontoDeInteresse` (todos os formatos) em alvos magnéticos `AlvoSnap2D`."""
    alvos: list[AlvoSnap2D] = []
    for poi in pois:
        uid = str(getattr(poi, "uid", "") or getattr(poi, "id", ""))
        if ignorar_uid and uid == ignorar_uid:
            continue
        rotulo = str(getattr(poi, "rotulo", "") or "") or None
        if poi.HasField("linha"):
            pts_l = tuple(Ponto2D(float(n.x), float(n.y)) for n in poi.linha.conteudo.nos)
            if pts_l:
                alvos.append(
                    AlvoSnap2D(id_alvo=uid, pontos=pts_l, eh_polilinha=True, rotulo=rotulo)
                )
        elif poi.HasField("circulo"):
            alvos.append(
                AlvoSnap2D(
                    id_alvo=uid,
                    pontos=(Ponto2D(float(poi.circulo.x), float(poi.circulo.y)),),
                    eh_polilinha=False,
                    rotulo=rotulo,
                )
            )
        elif poi.HasField("quadrado"):
            alvos.append(
                AlvoSnap2D(
                    id_alvo=uid,
                    pontos=(Ponto2D(float(poi.quadrado.x), float(poi.quadrado.y)),),
                    eh_polilinha=False,
                    rotulo=rotulo,
                )
            )
        elif poi.HasField("retangulo"):
            alvos.append(
                AlvoSnap2D(
                    id_alvo=uid,
                    pontos=(Ponto2D(float(poi.retangulo.x), float(poi.retangulo.y)),),
                    eh_polilinha=False,
                    rotulo=rotulo,
                )
            )
        elif poi.HasField("poligono"):
            coords = list(poi.poligono.coordenadas)
            pts_p = tuple(
                Ponto2D(float(coords[i]), float(coords[i + 1]))
                for i in range(0, len(coords) - 1, 2)
            )
            if pts_p:
                alvos.append(
                    AlvoSnap2D(id_alvo=uid, pontos=pts_p, eh_polilinha=False, rotulo=rotulo)
                )
    return alvos
