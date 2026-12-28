# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca para renderização do relatório interativo `resumo.html` e do comentário
Markdown enxuto para Pull Requests que modificam croquis.
"""

from __future__ import annotations

import difflib
import html

import qrcode

from editor.core.codigo_sessao import (
    DOMINIO_PREVIA_CANONICO,
    gerar_codigo_pull_request,
    obter_url_previa,
    obter_url_resumo_previa,
)
from editor.core.traducoes_croqui import idioma_eh_rtl
from serving.diff_croqui_pr_lib import (
    AlteracaoCampo,
    DiffCroqui,
    DiffEntidade,
    DiffImagem,
    DiffMapa,
    DiffPontoMapa,
    DiffTraducao,
    MarcadorLinhaVisual,
    PontoMapaVisual,
    ResumoDiffPullRequest,
)

ASSINATURA_COMENTARIO_PR = "<!-- aresta-pr-validator -->"


def gerar_qr_code_svg(url: str) -> str:
    """Gera um elemento `<svg>` vetorial compacto representando o QR Code da URL."""
    qr = qrcode.QRCode(border=2, box_size=4)
    qr.add_data(url)
    qr.make(fit=True)
    matriz = qr.get_matrix()
    tamanho = len(matriz)
    retangulos: list[str] = []
    for y, linha in enumerate(matriz):
        for x, ativo in enumerate(linha):
            if ativo:
                retangulos.append(f'<rect x="{x}" y="{y}" width="1" height="1" fill="#0d1117"/>')
    corpo = "".join(retangulos)
    return (
        f'<svg class="qr-svg" viewBox="0 0 {tamanho} {tamanho}" '
        f'width="136" height="136" xmlns="http://www.w3.org/2000/svg">'
        f'<rect width="100%" height="100%" fill="#ffffff" rx="1.5"/>'
        f"{corpo}</svg>"
    )


def _renderizar_marcador_linha_svg(marcador: MarcadorLinhaVisual, cor: str) -> str:
    """
    Renderiza um marcador compilado de `LinhaTrajeto` em SVG mantendo paridade visual
    com o renderizador do aplicativo (`mapa_interativo.dart`) e preservando a cor da
    camada de diff (adicionado, removido, modificado ou inalterado).
    """
    if marcador.tipo in ("CIRCULO_IDENTIFICADOR", "INICIO_AGACHADO", "FIM_TOP"):
        raio = marcador.raio if marcador.raio > 0 else 19
        circulo = (
            f'<circle cx="{marcador.x}" cy="{marcador.y}" r="{raio}" '
            f'fill="#1A1A1A" stroke="{cor}" stroke-width="2.5"/>'
        )
        if not marcador.rotulo:
            return circulo
        rotulo_esc = html.escape(marcador.rotulo)
        if marcador.tamanho_fonte > 0:
            tamanho_fonte = marcador.tamanho_fonte
        else:
            fator = (
                1.50 if len(marcador.rotulo) <= 1 else (1.30 if len(marcador.rotulo) == 2 else 1.15)
            )
            tamanho_fonte = max(9, round(raio * fator))
        texto = (
            f'<text x="{marcador.x}" y="{marcador.y}" fill="#ffffff" '
            f'font-size="{tamanho_fonte}" font-weight="bold" '
            f'text-anchor="middle" dominant-baseline="central">{rotulo_esc}</text>'
        )
        return circulo + texto

    if marcador.tipo == "SETA_DIRECIONAL":
        raio = marcador.raio if marcador.raio > 0 else 12
        fator = raio / 12.0
        angulo_graus = marcador.angulo_graus_x100 / 100.0
        d_seta = (
            f"M {8.0 * fator:.1f} 0 "
            f"L {-6.0 * fator:.1f} {-6.0 * fator:.1f} "
            f"L {-3.0 * fator:.1f} 0 "
            f"L {-6.0 * fator:.1f} {6.0 * fator:.1f} Z"
        )
        return (
            f'<path d="{d_seta}" fill="{cor}" stroke="#000000" '
            f'stroke-width="{max(1.0, 1.8 * fator):.1f}" stroke-linejoin="round" '
            f'transform="translate({marcador.x} {marcador.y}) rotate({angulo_graus:.2f})"/>'
        )

    if marcador.tipo == "PROTECAO_FIXA":
        d = 5
        return (
            f'<line x1="{marcador.x - d}" y1="{marcador.y - d}" '
            f'x2="{marcador.x + d}" y2="{marcador.y + d}" '
            f'stroke="{cor}" stroke-width="2.5" stroke-linecap="round"/>'
            f'<line x1="{marcador.x - d}" y1="{marcador.y + d}" '
            f'x2="{marcador.x + d}" y2="{marcador.y - d}" '
            f'stroke="{cor}" stroke-width="2.5" stroke-linecap="round"/>'
        )

    if marcador.tipo in ("PARADA_INTERMEDIARIA", "TOP_PARADA"):
        d = 4
        cx1 = marcador.x - 5
        cx2 = marcador.x + 5
        return (
            f'<line x1="{cx1 - d}" y1="{marcador.y - d}" x2="{cx1 + d}" y2="{marcador.y + d}" '
            f'stroke="{cor}" stroke-width="2.5" stroke-linecap="round"/>'
            f'<line x1="{cx1 - d}" y1="{marcador.y + d}" x2="{cx1 + d}" y2="{marcador.y - d}" '
            f'stroke="{cor}" stroke-width="2.5" stroke-linecap="round"/>'
            f'<line x1="{cx2 - d}" y1="{marcador.y - d}" x2="{cx2 + d}" y2="{marcador.y + d}" '
            f'stroke="{cor}" stroke-width="2.5" stroke-linecap="round"/>'
            f'<line x1="{cx2 - d}" y1="{marcador.y + d}" x2="{cx2 + d}" y2="{marcador.y - d}" '
            f'stroke="{cor}" stroke-width="2.5" stroke-linecap="round"/>'
        )

    if marcador.tipo == "CRUX":
        cd = 6
        pts = (
            f"{marcador.x},{marcador.y - cd} "
            f"{marcador.x + cd},{marcador.y} "
            f"{marcador.x},{marcador.y + cd} "
            f"{marcador.x - cd},{marcador.y}"
        )
        return f'<polygon points="{pts}" fill="#FF1744" stroke="{cor}" stroke-width="1.5"/>'

    return ""


def _renderizar_geometria_svg(ponto: PontoMapaVisual, cor: str, classe_camada: str) -> str:
    rotulo_esc = html.escape(ponto.rotulo)
    if ponto.tipo_geometria == "linha":
        d_esc = html.escape(ponto.caminho_svg_linha)
        espessura = ponto.espessura_linha if ponto.espessura_linha > 0 else 4
        if ponto.estilo_linha == "SOLIDO":
            attr_traco = ""
        elif ponto.estilo_linha == "PONTILHADO":
            attr_traco = ' stroke-dasharray="2,6"'
        else:
            attr_traco = ' stroke-dasharray="8,5"'
        marcadores_svg = "".join(
            _renderizar_marcador_linha_svg(m, cor) for m in ponto.marcadores_linha
        )
        return (
            f'<g class="{classe_camada}">'
            f'<path d="{d_esc}" fill="none" stroke="rgba(0,0,0,0.45)" '
            f'stroke-width="{espessura + 2}"{attr_traco} '
            f'stroke-linecap="round" stroke-linejoin="round"/>'
            f'<path d="{d_esc}" fill="none" stroke="{cor}" '
            f'stroke-width="{espessura}"{attr_traco} '
            f'stroke-linecap="round" stroke-linejoin="round"/>'
            f"{marcadores_svg}"
            f"</g>"
        )
    if ponto.tipo_geometria == "poligono":
        pts = " ".join(f"{x},{y}" for x, y in ponto.coordenadas_poligono)
        return (
            f'<g class="{classe_camada}">'
            f'<polygon points="{pts}" fill="{cor}33" stroke="{cor}" stroke-width="3"/>'
            f'<text x="{ponto.x}" y="{ponto.y}" fill="#ffffff" font-size="14" '
            f'font-weight="bold" text-anchor="middle">{rotulo_esc}</text>'
            f"</g>"
        )
    if ponto.tipo_geometria in ("quadrado", "retangulo"):
        x0 = ponto.x - ponto.largura // 2
        y0 = ponto.y - ponto.altura // 2
        return (
            f'<g class="{classe_camada}">'
            f'<rect x="{x0}" y="{y0}" width="{ponto.largura}" height="{ponto.altura}" '
            f'fill="{cor}33" stroke="{cor}" stroke-width="3" rx="3"/>'
            f'<text x="{ponto.x}" y="{ponto.y + 5}" fill="#ffffff" font-size="13" '
            f'font-weight="bold" text-anchor="middle">{rotulo_esc}</text>'
            f"</g>"
        )
    return (
        f'<g class="{classe_camada}">'
        f'<circle cx="{ponto.x}" cy="{ponto.y}" r="{ponto.raio}" '
        f'fill="{cor}44" stroke="{cor}" stroke-width="3"/>'
        f'<text x="{ponto.x}" y="{ponto.y + 4}" fill="#ffffff" font-size="12" '
        f'font-weight="bold" text-anchor="middle">{rotulo_esc}</text>'
        f"</g>"
    )


def _renderizar_svg_pontos_mapa(
    pontos: list[DiffPontoMapa],
    largura: int,
    altura: int,
) -> str:
    larg = largura or 1000
    alt = altura or 800
    elementos: list[str] = []

    for dp in pontos:
        if dp.status == "adicionado" and dp.ponto_depois is not None:
            elementos.append(
                _renderizar_geometria_svg(dp.ponto_depois, "#2ea043", "camada-depois camada-diff")
            )
        elif dp.status == "removido" and dp.ponto_antes is not None:
            elementos.append(
                _renderizar_geometria_svg(dp.ponto_antes, "#f85149", "camada-antes camada-diff")
            )
        elif (
            dp.status == "modificado" and dp.ponto_antes is not None and dp.ponto_depois is not None
        ):
            elementos.append(
                _renderizar_geometria_svg(dp.ponto_antes, "#f85149", "camada-antes camada-diff")
            )
            elementos.append(
                f'<g class="camada-diff">'
                f'<line x1="{dp.ponto_antes.x}" y1="{dp.ponto_antes.y}" '
                f'x2="{dp.ponto_depois.x}" y2="{dp.ponto_depois.y}" '
                f'stroke="#d29922" stroke-width="3" stroke-dasharray="6,4"/>'
                f"</g>"
            )
            elementos.append(
                _renderizar_geometria_svg(dp.ponto_depois, "#d29922", "camada-depois camada-diff")
            )
        elif dp.ponto_depois is not None:
            elementos.append(
                _renderizar_geometria_svg(
                    dp.ponto_depois, "#58a6ff", "camada-antes camada-depois camada-diff"
                )
            )

    corpo_svg = "".join(elementos)
    return (
        f'<svg class="mapa-svg-overlay" viewBox="0 0 {larg} {alt}" '
        f'xmlns="http://www.w3.org/2000/svg">{corpo_svg}</svg>'
    )


def _renderizar_secao_mapa(
    id_croqui: str,
    indice_mapa: int,
    mapa: DiffMapa,
    numero_pr: int,
    url_base_serving: str,
) -> str:
    id_dom = f"mapa-{html.escape(id_croqui)}-{indice_mapa}"
    url_depois = f"{url_base_serving}/pr/{numero_pr}/{id_croqui}/{mapa.caminho_imagem}"
    ctx_esc = html.escape(mapa.contexto)
    caminho_esc = html.escape(mapa.caminho_imagem)
    svg_overlay = _renderizar_svg_pontos_mapa(
        mapa.pontos,
        mapa.largura_depois or mapa.largura_antes,
        mapa.altura_depois or mapa.altura_antes,
    )

    if mapa.imagem_alterada and mapa.caminho_imagem_base_relativo:
        url_antes = f"{url_base_serving}/pr/{numero_pr}/{mapa.caminho_imagem_base_relativo}"
        res_info = (
            f"{mapa.largura_antes}x{mapa.altura_antes} ({mapa.tamanho_kb_antes} KB) → "
            f"{mapa.largura_depois}x{mapa.altura_depois} ({mapa.tamanho_kb_depois} KB)"
        )
        return f"""
        <div class="cartao-item item-filtravel" data-categoria="mapa" data-status="{mapa.status}" id="{id_dom}">
          <div class="cabecalho-cartao">
            <div>
              <span class="badge badge-modificado">IMAGEM DO MAPA ALTERADA</span>
              <strong>{ctx_esc}</strong>
              <span class="subtexto">({caminho_esc} · {res_info})</span>
            </div>
            <div class="grupo-botoes-modo">
              <button type="button" class="btn-modo ativo" onclick="alternarVisualizacaoMapaImagem('{id_dom}', 'lado-a-lado', this)">Lado a Lado</button>
              <button type="button" class="btn-modo" onclick="alternarVisualizacaoMapaImagem('{id_dom}', 'cortina', this)">Slider Cortina</button>
            </div>
          </div>
          <div class="comparador-mapa-imagem modo-lado-a-lado">
            <div class="painel-antes">
              <div class="rotulo-painel">Antes ({mapa.largura_antes}x{mapa.altura_antes})</div>
              <div class="container-mapa mode-antes">
                <img src="{html.escape(url_antes)}" alt="Mapa Antes" loading="lazy"/>
                {svg_overlay}
              </div>
            </div>
            <div class="painel-depois">
              <div class="rotulo-painel">Depois ({mapa.largura_depois}x{mapa.altura_depois})</div>
              <div class="container-mapa mode-depois">
                <img src="{html.escape(url_depois)}" alt="Mapa Depois" loading="lazy"/>
                {svg_overlay}
              </div>
            </div>
            <input type="range" min="0" max="100" value="50" class="slider-cortina" oninput="atualizarCortina('{id_dom}', this.value)"/>
          </div>
        </div>
        """

    return f"""
    <div class="cartao-item item-filtravel" data-categoria="mapa" data-status="{mapa.status}" id="{id_dom}">
      <div class="cabecalho-cartao">
        <div>
          <span class="badge badge-{mapa.status}">MAPA {mapa.status.upper()}</span>
          <strong>{ctx_esc}</strong>
          <span class="subtexto">({caminho_esc} · {mapa.largura_depois}x{mapa.altura_depois})</span>
        </div>
        <div class="grupo-botoes-modo">
          <button type="button" class="btn-modo ativo" onclick="definirModoSvg('{id_dom}', 'mode-diff', this)">Diff</button>
          <button type="button" class="btn-modo" onclick="definirModoSvg('{id_dom}', 'mode-antes', this)">Antes</button>
          <button type="button" class="btn-modo" onclick="definirModoSvg('{id_dom}', 'mode-depois', this)">Depois</button>
          <button type="button" class="btn-modo" onclick="definirModoSvg('{id_dom}', 'mode-ocultar', this)">Ocultar</button>
        </div>
      </div>
      <div class="container-mapa mode-diff">
        <img src="{html.escape(url_depois)}" alt="Mapa {ctx_esc}" loading="lazy"/>
        {svg_overlay}
      </div>
    </div>
    """


def _idioma_eh_rtl(idioma: str) -> bool:
    """Retorna True para idiomas com escrita da direita para a esquerda (ex.: árabe, hebraico, persa, urdu)."""
    codigo_base = idioma.strip().replace("_", "-").split("-", 1)[0].lower()
    return idioma_eh_rtl(idioma) or codigo_base in {"he", "fa", "ur"}


def _formatar_valor_inline(valor: str, *, eh_rtl: bool, lang_attr: str) -> str:
    """Formata valor inline isolando trechos RTL em `<bdi>` sem inverter rótulos em português ou `(vazio)`."""
    if not valor:
        return "<em>(vazio)</em>"
    esc = html.escape(valor)
    if eh_rtl:
        return f'<bdi dir="rtl"{lang_attr}>{esc}</bdi>'
    return esc


def _renderizar_diff_markdown(antes: str, depois: str, *, idioma_texto: str = "") -> str:
    """Renderiza diff linha a linha em fluxo LTR com gutter fixo (`+`/`-`) à esquerda e quebra segura de linha."""
    linhas_diff = list(difflib.ndiff(antes.splitlines(), depois.splitlines()))
    lang_attr = f' lang="{html.escape(idioma_texto)}"' if idioma_texto else ""
    partes: list[str] = ['<div class="diff-markdown" dir="ltr">']
    for linha in linhas_diff:
        if linha.startswith("? "):
            continue
        prefixo = linha[:1]
        conteudo = html.escape(linha[2:])
        if prefixo == "+":
            classe = "diff-linha linha-add"
        elif prefixo == "-":
            classe = "diff-linha linha-rem"
        else:
            classe = "diff-linha"
        texto_html = f'<bdi dir="ltr"{lang_attr}>{conteudo}</bdi>' if conteudo else "&nbsp;"
        partes.append(
            f'<div class="{classe}">'
            f'<span class="diff-sinal" aria-hidden="true">{html.escape(prefixo)}</span>'
            f'<span class="diff-conteudo">{texto_html}</span>'
            f"</div>"
        )
    partes.append("</div>")
    return "\n".join(partes)


def _renderizar_alteracoes_campos(
    alteracoes: list[AlteracaoCampo],
    *,
    idioma_texto: str = "",
) -> str:
    eh_rtl = _idioma_eh_rtl(idioma_texto)
    lang_attr = f' lang="{html.escape(idioma_texto)}"' if idioma_texto else ""
    linhas: list[str] = ['<div class="lista-campos">']
    for alt in alteracoes:
        nome_esc = html.escape(alt.nome_campo)
        if alt.eh_markdown:
            corpo = _renderizar_diff_markdown(
                alt.valor_antes, alt.valor_depois, idioma_texto=idioma_texto
            )
            linhas.append(f'<div class="item-campo"><strong>{nome_esc}:</strong>{corpo}</div>')
        else:
            antes_html = _formatar_valor_inline(alt.valor_antes, eh_rtl=eh_rtl, lang_attr=lang_attr)
            depois_html = _formatar_valor_inline(
                alt.valor_depois, eh_rtl=eh_rtl, lang_attr=lang_attr
            )
            linhas.append(
                f'<div class="item-campo"><strong>{nome_esc}:</strong> '
                f'<span class="val-antes">{antes_html}</span> → '
                f'<span class="val-depois">{depois_html}</span></div>'
            )
    linhas.append("</div>")
    return "".join(linhas)


def _renderizar_cartao_entidade(ent: DiffEntidade) -> str:
    titulo = ent.nome_depois or ent.nome_antes
    renomeado = (
        f' <span class="subtexto">(antes: {html.escape(ent.nome_antes)})</span>'
        if ent.nome_antes and ent.nome_depois and ent.nome_antes != ent.nome_depois
        else ""
    )
    resumo_badge = (
        f' <span class="badge-neutro">{html.escape(ent.resumo_curto)}</span>'
        if ent.resumo_curto
        else ""
    )
    campos_html = (
        _renderizar_alteracoes_campos(ent.alteracoes_campos) if ent.alteracoes_campos else ""
    )
    return f"""
    <div class="cartao-item item-filtravel" data-categoria="entidade" data-status="{ent.status}">
      <div class="cabecalho-cartao">
        <div>
          <span class="badge badge-{ent.status}">{ent.tipo_entidade.upper()} · {ent.status.upper()}</span>
          <strong>{html.escape(titulo)}</strong>{renomeado}{resumo_badge}
          <span class="subtexto">({html.escape(ent.contexto)} · UID: <code>{html.escape(ent.uid)}</code>)</span>
        </div>
      </div>
      {campos_html}
    </div>
    """


def _renderizar_cartao_imagem(
    img: DiffImagem,
    numero_pr: int,
    url_base_serving: str,
) -> str:
    url_antes = (
        f"{url_base_serving}/pr/{numero_pr}/{img.caminho_base_relativo}"
        if img.caminho_base_relativo
        else ""
    )
    url_depois = (
        f"{url_base_serving}/pr/{numero_pr}/{img.caminho_pr_relativo}"
        if img.caminho_pr_relativo
        else ""
    )
    if img.status == "modificado":
        corpo_midia = f"""
        <div class="galeria-antes-depois">
          <div class="coluna-img">
            <div class="rotulo-painel">Antes ({img.largura_antes}x{img.altura_antes} · {img.tamanho_kb_antes} KB)</div>
            <img src="{html.escape(url_antes)}" alt="Antes" loading="lazy"/>
          </div>
          <div class="coluna-img">
            <div class="rotulo-painel">Depois ({img.largura_depois}x{img.altura_depois} · {img.tamanho_kb_depois} KB)</div>
            <img src="{html.escape(url_depois)}" alt="Depois" loading="lazy"/>
          </div>
        </div>
        """
    elif img.status == "adicionado":
        corpo_midia = f"""
        <div class="galeria-unica">
          <div class="rotulo-painel">Adicionada ({img.largura_depois}x{img.altura_depois} · {img.tamanho_kb_depois} KB)</div>
          <img src="{html.escape(url_depois)}" alt="Nova imagem" loading="lazy"/>
        </div>
        """
    else:
        corpo_midia = f"""
        <div class="galeria-unica">
          <div class="rotulo-painel">Removida ({img.largura_antes}x{img.altura_antes} · {img.tamanho_kb_antes} KB)</div>
          <img src="{html.escape(url_antes)}" alt="Imagem removida" loading="lazy"/>
        </div>
        """

    return f"""
    <div class="cartao-item item-filtravel" data-categoria="imagem" data-status="{img.status}">
      <div class="cabecalho-cartao">
        <div>
          <span class="badge badge-{img.status}">IMAGEM {img.status.upper()}</span>
          <strong>{html.escape(img.onde_usada)}</strong>
          <span class="subtexto">({html.escape(img.caminho_relativo)})</span>
        </div>
      </div>
      {corpo_midia}
    </div>
    """


_ROTULOS_ORIGEM_TRADUCAO: dict[str, str] = {
    "TOTALMENTE_HUMANA": "Totalmente humana",
    "MISTA_IA_E_HUMANA": "Mista (IA + humana)",
    "TOTALMENTE_IA": "Totalmente IA",
}


def _renderizar_cartao_traducao(trad: DiffTraducao) -> str:
    """Renderiza um pacote de tradução binário alterado com resumo de campos e diff expansível."""
    if trad.status == "modificado":
        detalhe = f"Antes: {trad.tamanho_kb_antes} KB → Depois: {trad.tamanho_kb_depois} KB"
    elif trad.status == "adicionado":
        detalhe = f"Adicionado ({trad.tamanho_kb_depois} KB)"
    else:
        detalhe = f"Removido ({trad.tamanho_kb_antes} KB)"

    extras: list[str] = [detalhe]
    total_alt = trad.campos_adicionados + trad.campos_modificados + trad.campos_removidos
    if total_alt > 0:
        extras.append(
            f"+{trad.campos_adicionados} / ~{trad.campos_modificados} / -{trad.campos_removidos} campo(s)"
        )
    rotulo_origem = _ROTULOS_ORIGEM_TRADUCAO.get(trad.origem_geral, "")
    if rotulo_origem:
        extras.append(rotulo_origem)
    if trad.contem_traducao_desatualizada:
        extras.append("⚠️ contém campos desatualizados")

    corpo_diff = ""
    if trad.alteracoes_campos:
        campos_html = _renderizar_alteracoes_campos(
            trad.alteracoes_campos, idioma_texto=trad.idioma
        )
        corpo_diff = f"""
      <details class="detalhes-traducao">
        <summary>Ver {len(trad.alteracoes_campos)} alteração(ões) de tradução em {html.escape(trad.idioma.upper())}</summary>
        {campos_html}
      </details>"""

    return f"""
    <div class="cartao-item item-filtravel" data-categoria="traducao" data-status="{trad.status}">
      <div class="cabecalho-cartao">
        <div>
          <span class="badge badge-{trad.status}">TRADUÇÃO {trad.status.upper()}</span>
          <strong>{html.escape(trad.idioma.upper())}</strong>
          <span class="subtexto">({html.escape(trad.caminho_relativo)} · {" · ".join(extras)})</span>
        </div>
      </div>{corpo_diff}
    </div>
    """


def _renderizar_bloco_croqui(
    croqui: DiffCroqui,
    numero_pr: int,
    url_base_serving: str,
) -> str:
    meta_html = (
        _renderizar_alteracoes_campos(croqui.alteracoes_metadados)
        if croqui.alteracoes_metadados
        else ""
    )
    mapas_html = "".join(
        _renderizar_secao_mapa(croqui.id_croqui, idx, m, numero_pr, url_base_serving)
        for idx, m in enumerate(croqui.mapas)
        if m.status != "inalterado"
    )
    imagens_html = "".join(
        _renderizar_cartao_imagem(img, numero_pr, url_base_serving) for img in croqui.imagens
    )
    traducoes_html = "".join(_renderizar_cartao_traducao(t) for t in croqui.traducoes)
    entidades_html = "".join(_renderizar_cartao_entidade(e) for e in croqui.entidades)

    return f"""
    <section class="secao-croqui">
      <div class="cabecalho-croqui">
        <h2>{html.escape(croqui.nome)} <code>({html.escape(croqui.id_croqui)})</code></h2>
        <span class="badge badge-{croqui.status}">CROQUI {croqui.status.upper()}</span>
      </div>
      {meta_html}
      {mapas_html}
      {imagens_html}
      {traducoes_html}
      {entidades_html}
    </section>
    """


def renderizar_resumo_html(
    resumo: ResumoDiffPullRequest,
    numero_pr: int,
    url_base_serving: str = "https://serving.arestaclimb.com",
    url_base_previa: str = DOMINIO_PREVIA_CANONICO,
    commit_sha: str = "",
) -> str:
    """
    Gera a página HTML5 autocontida (`resumo.html`) com o Design System unificado
    Light/Dark do `arestaclimb.com`, diffs estruturais, overlays SVG de mapas,
    comparadores visuais de imagens e acesso rápido ao aplicativo.
    """
    codigo_formatado = gerar_codigo_pull_request(numero_pr)
    url_app = obter_url_previa(codigo_formatado, base_url=url_base_previa)
    deep_link_app = f"aresta://previa/{codigo_formatado}"
    qr_svg = gerar_qr_code_svg(url_app)
    commit_curto = commit_sha[:7] if commit_sha else "HEAD"

    blocos_croquis = "".join(
        _renderizar_bloco_croqui(c, numero_pr, url_base_serving.rstrip("/")) for c in resumo.croquis
    )

    return f"""<!DOCTYPE html>
<html lang="pt-BR" data-theme="dark">
<head>
  <script>try{{var t=localStorage.getItem('aresta-theme')||(window.matchMedia('(prefers-color-scheme: light)').matches?'light':'dark');document.documentElement.setAttribute('data-theme',t);}}catch(e){{}}</script>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <link rel="icon" type="image/svg+xml" href="https://arestaclimb.com/favicon.svg"/>
  <title>Resumo da PR #{numero_pr} ({codigo_formatado}) | Aresta Climb</title>
  <style>
    :root {{
      --bg: #f4f1e9;
      --bg-soft: #ece7dd;
      --surface: #faf8f2;
      --surface-2: #e6e0d5;
      --text: #1d1c19;
      --muted: #6c675f;
      --line: #d6cfc2;
      --accent: #b53e29;
      --accent-2: #9d2e1b;
      --sage: #90a989;
      --sage-deep: #596e55;
      --shadow: 0 24px 70px rgba(57, 43, 33, 0.14);
      --shadow-sm: 0 8px 24px rgba(57, 43, 33, 0.08);
      --topo: rgba(109, 92, 72, 0.11);
      --radius-sm: 12px;
      --radius-md: 18px;
      --radius-lg: 28px;
      --radius-full: 9999px;
      --green: #2ea043;
      --yellow: #d29922;
      --red: #f85149;
    }}
    html[data-theme="dark"] {{
      --bg: #11120f;
      --bg-soft: #171813;
      --surface: #1c1d18;
      --surface-2: #24251f;
      --text: #f3f0e8;
      --muted: #aaa69c;
      --line: #35362e;
      --accent: #cf563d;
      --accent-2: #b53e29;
      --sage: #90a989;
      --sage-deep: #8ca684;
      --shadow: 0 28px 90px rgba(0, 0, 0, 0.45);
      --shadow-sm: 0 8px 24px rgba(0, 0, 0, 0.28);
      --topo: rgba(144, 169, 137, 0.07);
    }}
    * {{ box-sizing: border-box; }}
    html {{ color-scheme: light dark; scroll-behavior: smooth; }}
    body {{
      margin: 0;
      font-family: Inter, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background-color: var(--bg);
      background-image:
        radial-gradient(circle at 90% 10%, var(--topo), transparent 30%),
        radial-gradient(circle at 10% 80%, var(--topo), transparent 30%);
      color: var(--text);
      min-height: 100vh;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
      transition: background-color 0.2s ease, color 0.2s ease;
    }}
    a {{ color: inherit; text-decoration: none; }}
    .header {{
      position: sticky;
      top: 0;
      z-index: 100;
      backdrop-filter: blur(18px);
      -webkit-backdrop-filter: blur(18px);
      background: color-mix(in srgb, var(--bg) 85%, transparent);
      border-bottom: 1px solid color-mix(in srgb, var(--line) 75%, transparent);
    }}
    .nav {{
      max-width: 1180px;
      margin: 0 auto;
      height: 64px;
      padding: 0 20px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
    }}
    .logo {{
      display: inline-flex;
      align-items: center;
      gap: 10px;
      font-weight: 850;
      letter-spacing: -0.04em;
      font-size: 1.05rem;
      color: var(--text);
    }}
    .logo-img {{
      width: 32px;
      height: 32px;
      border-radius: 8px;
      display: block;
    }}
    .nav-actions {{
      display: flex;
      align-items: center;
      gap: 10px;
    }}
    .theme-toggle {{
      width: 38px;
      height: 38px;
      border-radius: 50%;
      border: 1px solid var(--line);
      background: var(--surface);
      color: var(--text);
      display: grid;
      place-items: center;
      font-size: 1.05rem;
      cursor: pointer;
      transition: transform 0.15s ease, border-color 0.15s ease;
    }}
    .theme-toggle:hover {{
      transform: scale(1.05);
      border-color: var(--accent);
    }}
    .btn-site {{
      padding: 8px 16px;
      border-radius: var(--radius-full);
      background: var(--surface);
      border: 1px solid var(--line);
      color: var(--text);
      font-size: 0.84rem;
      font-weight: 650;
      transition: border-color 0.15s ease;
    }}
    .btn-site:hover {{ border-color: var(--accent); }}
    .container {{ flex: 1; width: 100%; max-width: 1180px; margin: 0 auto; padding: 24px 20px 40px; }}
    .etiqueta {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      font-size: 12px;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.1em;
      color: var(--accent);
      margin-bottom: 4px;
    }}
    .etiqueta::before {{
      content: "";
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: var(--accent);
    }}
    .hero {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 20px;
      background: var(--surface);
      border: 1px solid var(--line);
      border-radius: var(--radius-lg);
      padding: 24px 28px;
      margin-bottom: 24px;
      box-shadow: var(--shadow-sm);
    }}
    .hero h1 {{ margin: 0 0 6px; font-size: clamp(22px, 4vw, 30px); font-weight: 900; letter-spacing: -0.03em; }}
    .codigo-box {{
      display: inline-flex;
      align-items: center;
      gap: 10px;
      background: var(--bg-soft);
      border: 1px dashed var(--accent);
      padding: 8px 14px;
      border-radius: var(--radius-sm);
      font-family: monospace;
      font-size: 1.25rem;
      font-weight: 800;
      color: var(--accent);
    }}
    .btn-acao {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      background: var(--accent);
      color: #fff;
      text-decoration: none;
      padding: 10px 18px;
      border-radius: var(--radius-full);
      font-weight: 700;
      border: none;
      cursor: pointer;
      transition: background-color 0.15s ease;
    }}
    .btn-acao:hover {{ background: var(--accent-2); }}
    .btn-secundario {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      background: var(--bg-soft);
      color: var(--text);
      border: 1px solid var(--line);
      padding: 8px 14px;
      border-radius: var(--radius-full);
      font-weight: 650;
      cursor: pointer;
      transition: border-color 0.15s ease;
    }}
    .btn-secundario:hover {{ border-color: var(--accent); }}
    .qr-box {{
      background: #ffffff;
      padding: 8px;
      border-radius: var(--radius-sm);
      border: 1px solid var(--line);
      display: inline-flex;
    }}
    .filtros {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 20px; }}
    .btn-modo {{
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--line);
      padding: 6px 14px;
      border-radius: var(--radius-full);
      cursor: pointer;
      font-size: 0.85rem;
      font-weight: 600;
    }}
    .btn-modo.ativo {{ background: var(--accent); color: #ffffff; font-weight: 700; border-color: var(--accent); }}
    .secao-croqui {{ margin-bottom: 32px; }}
    .cabecalho-croqui {{ display: flex; align-items: center; justify-content: space-between; border-bottom: 1px solid var(--line); padding-bottom: 8px; margin-bottom: 16px; }}
    .cartao-item {{ background: var(--surface); border: 1px solid var(--line); border-radius: var(--radius-md); padding: 16px; margin-bottom: 14px; box-shadow: var(--shadow-sm); }}
    .cabecalho-cartao {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; margin-bottom: 10px; }}
    .badge {{ display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 0.75rem; font-weight: 700; margin-right: 6px; }}
    .badge-adicionado, .badge-novo {{ background: rgba(46,160,67,0.18); color: #2ea043; border: 1px solid #2ea043; }}
    .badge-modificado {{ background: rgba(210,153,34,0.18); color: #d29922; border: 1px solid #d29922; }}
    .badge-removido {{ background: rgba(248,81,73,0.18); color: #f85149; border: 1px solid #f85149; }}
    .badge-neutro {{ background: var(--bg-soft); color: var(--muted); padding: 2px 8px; border-radius: 6px; font-size: 0.8rem; margin-left: 6px; }}
    .subtexto {{ color: var(--muted); font-size: 0.85rem; margin-left: 6px; }}
    .container-mapa {{ position: relative; display: inline-block; width: 100%; max-width: 900px; overflow: hidden; border-radius: 8px; border: 1px solid var(--line); }}
    .container-mapa img {{ display: block; width: 100%; height: auto; }}
    .mapa-svg-overlay {{ position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }}
    .container-mapa.mode-antes .camada-depois {{ display: none; }}
    .container-mapa.mode-depois .camada-antes {{ display: none; }}
    .container-mapa.mode-ocultar .mapa-svg-overlay {{ display: none; }}
    .comparador-mapa-imagem.modo-lado-a-lado {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }}
    .comparador-mapa-imagem.modo-lado-a-lado .slider-cortina {{ display: none; }}
    .comparador-mapa-imagem.modo-cortina {{ position: relative; max-width: 900px; }}
    .comparador-mapa-imagem.modo-cortina .painel-depois {{ position: absolute; inset: 0; clip-path: inset(0 0 0 50%); }}
    .galeria-antes-depois {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }}
    .galeria-antes-depois img, .galeria-unica img {{ max-width: 100%; border-radius: 6px; border: 1px solid var(--line); }}
    .detalhes-traducao {{ margin-top: 8px; }}
    .detalhes-traducao > summary {{ cursor: pointer; font-weight: 600; color: var(--accent); user-select: none; }}
    .lista-campos {{ display: flex; flex-direction: column; gap: 6px; margin-top: 10px; }}
    .item-campo {{ font-size: 0.9rem; line-height: 1.5; }}
    .val-antes {{ color: #f85149; text-decoration: line-through; }}
    .val-depois {{ color: #2ea043; font-weight: 600; }}
    .diff-markdown {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; background: var(--bg-soft); border: 1px solid var(--line); padding: 8px 0; margin-top: 6px; border-radius: 8px; overflow-x: auto; font-size: 0.84rem; line-height: 1.5; direction: ltr; text-align: left; }}
    .diff-linha {{ display: flex; align-items: flex-start; gap: 8px; padding: 1px 10px; }}
    .diff-sinal {{ flex: 0 0 14px; text-align: center; white-space: pre; user-select: none; opacity: 0.75; }}
    .diff-conteudo {{ flex: 1; min-width: 0; white-space: pre-wrap; overflow-wrap: anywhere; }}
    .linha-add {{ color: #2ea043; background: rgba(46,160,67,0.12); }}
    .linha-rem {{ color: #f85149; background: rgba(248,81,73,0.12); }}
    .site-footer {{
      border-top: 1px solid var(--line);
      padding: 20px;
      color: var(--muted);
      font-size: 0.82rem;
    }}
    .footer-inner {{
      max-width: 1180px;
      margin: 0 auto;
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 12px;
    }}
    .footer-links {{ display: flex; gap: 14px; flex-wrap: wrap; }}
    .footer-links a:hover {{ color: var(--accent); text-decoration: underline; }}
  </style>
</head>
<body>
  <header class="header">
    <div class="nav">
      <a href="https://arestaclimb.com" class="logo" aria-label="Aresta Climb - Início">
        <img src="https://arestaclimb.com/assets/logo_app.png" alt="Aresta Climb Logo" class="logo-img" width="32" height="32"/>
        <span>ARESTA CLIMB</span>
      </a>
      <div class="nav-actions">
        <a href="{html.escape(url_app)}" class="btn-site">Página da Prévia</a>
        <button class="theme-toggle" id="themeToggle" type="button" aria-label="Alternar tema claro e escuro">◐</button>
        <a href="https://arestaclimb.com" class="btn-site">Conhecer o Aresta ↗</a>
      </div>
    </div>
  </header>
  <main class="container">
    <header class="hero">
      <div>
        <div class="etiqueta">Resumo Visual de Alterações</div>
        <h1>Prévia da Pull Request #{numero_pr}</h1>
        <p class="subtexto" style="margin-left: 0;">Commit: <code>{html.escape(commit_curto)}</code> · Escaladas: +{resumo.total_escaladas_adicionadas} / ~{resumo.total_escaladas_modificadas} / -{resumo.total_escaladas_removidas} · Mapas: {resumo.total_mapas_alterados} · Imagens: {resumo.total_imagens_alteradas} · Traduções: {resumo.total_traducoes_alteradas}</p>
        <div style="margin-top: 14px; display: flex; flex-wrap: wrap; gap: 10px; align-items: center;">
          <span class="codigo-box" id="codigo-pr">{codigo_formatado}</span>
          <button type="button" class="btn-secundario" onclick="navigator.clipboard.writeText('{codigo_formatado}')">Copiar Código</button>
          <a class="btn-acao" href="{html.escape(deep_link_app)}">Abrir no Aplicativo Aresta Climb</a>
          <a class="btn-secundario" href="{html.escape(url_app)}">Ver Página de Pareamento</a>
        </div>
      </div>
      <div style="text-align: center;">
        <a class="qr-box" href="{html.escape(url_app)}" title="Abrir Prévia ({codigo_formatado})">
          {qr_svg}
        </a>
        <div class="subtexto" style="margin-top: 6px; margin-left: 0;">Escaneie no celular</div>
      </div>
    </header>

    <nav class="filtros">
      <button type="button" class="btn-modo ativo" onclick="filtrarItens('todos', this)">Todas</button>
      <button type="button" class="btn-modo" onclick="filtrarItens('adicionado', this)">Adicionadas (+{resumo.total_escaladas_adicionadas})</button>
      <button type="button" class="btn-modo" onclick="filtrarItens('modificado', this)">Modificadas (~{resumo.total_escaladas_modificadas})</button>
      <button type="button" class="btn-modo" onclick="filtrarItens('removido', this)">Removidas (-{resumo.total_escaladas_removidas})</button>
      <button type="button" class="btn-modo" onclick="filtrarCategoria('mapa', this)">Mapas ({resumo.total_mapas_alterados})</button>
      <button type="button" class="btn-modo" onclick="filtrarCategoria('imagem', this)">Imagens ({resumo.total_imagens_alteradas})</button>
      <button type="button" class="btn-modo" onclick="filtrarCategoria('traducao', this)">Traduções ({resumo.total_traducoes_alteradas})</button>
    </nav>

    {blocos_croquis}
  </main>
  <footer class="site-footer">
    <div class="footer-inner">
      <span>© 2026 Aresta Climb · Croquis de escalada 100% offline</span>
      <div class="footer-links">
        <a href="https://arestaclimb.com">arestaclimb.com</a>
        <a href="https://apps.apple.com/app/id6776467893" target="_blank" rel="noopener noreferrer">App Store</a>
        <a href="https://play.google.com/store/apps/details?id=app.escalada.croquis" target="_blank" rel="noopener noreferrer">Google Play</a>
      </div>
    </div>
  </footer>
  <script>
    (function () {{
      var btnTema = document.getElementById("themeToggle");
      if (btnTema) {{
        btnTema.addEventListener("click", function () {{
          var atual = document.documentElement.getAttribute("data-theme") || "dark";
          var proximo = atual === "dark" ? "light" : "dark";
          document.documentElement.setAttribute("data-theme", proximo);
          try {{ localStorage.setItem("aresta-theme", proximo); }} catch (e) {{}}
        }});
      }}
    }})();
    function definirModoSvg(idDom, classeModo, btn) {{
      const card = document.getElementById(idDom);
      const container = card.querySelector('.container-mapa');
      container.className = 'container-mapa ' + classeModo;
      card.querySelectorAll('.btn-modo').forEach(b => b.classList.remove('ativo'));
      btn.classList.add('ativo');
    }}
    function alternarVisualizacaoMapaImagem(idDom, modo, btn) {{
      const card = document.getElementById(idDom);
      const comp = card.querySelector('.comparador-mapa-imagem');
      comp.className = 'comparador-mapa-imagem modo-' + modo;
      card.querySelectorAll('.btn-modo').forEach(b => b.classList.remove('ativo'));
      btn.classList.add('ativo');
    }}
    function atualizarCortina(idDom, valor) {{
      const card = document.getElementById(idDom);
      const depois = card.querySelector('.painel-depois');
      depois.style.clipPath = 'inset(0 0 0 ' + valor + '%)';
    }}
    function filtrarItens(status, btn) {{
      document.querySelectorAll('.filtros .btn-modo').forEach(b => b.classList.remove('ativo'));
      btn.classList.add('ativo');
      document.querySelectorAll('.item-filtravel').forEach(el => {{
        el.style.display = (status === 'todos' || el.dataset.status === status) ? '' : 'none';
      }});
    }}
    function filtrarCategoria(cat, btn) {{
      document.querySelectorAll('.filtros .btn-modo').forEach(b => b.classList.remove('ativo'));
      btn.classList.add('ativo');
      document.querySelectorAll('.item-filtravel').forEach(el => {{
        el.style.display = (el.dataset.categoria === cat) ? '' : 'none';
      }});
    }}
  </script>
</body>
</html>"""


def renderizar_comentario_pr_markdown(
    resumo: ResumoDiffPullRequest,
    numero_pr: int,
    url_base_previa: str = DOMINIO_PREVIA_CANONICO,
    url_base_serving: str = "https://serving.arestaclimb.com",
    publicado_no_r2: bool = True,
) -> str:
    """
    Gera o comentário Markdown enxuto da Pull Request contendo a assinatura invisível
    `<!-- aresta-pr-validator -->`, resumo das alterações, QR Code e links diretos.
    """
    codigo_formatado = gerar_codigo_pull_request(numero_pr)
    link_app = obter_url_previa(codigo_formatado, base_url=url_base_previa)
    link_resumo = obter_url_resumo_previa(codigo_formatado, base_url=url_base_previa)

    nomes_croquis = ", ".join(f"**{c.nome}** (`{c.id_croqui}`)" for c in resumo.croquis)
    linhas = [
        ASSINATURA_COMENTARIO_PR,
        "### ✅ Validação Concluída e Prévia da Pull Request Disponível",
        "",
        f"Croquis analisados: {nomes_croquis}",
        "",
        "| Métrica | Adicionadas | Modificadas | Removidas |",
        "| :--- | :---: | :---: | :---: |",
        f"| **Escaladas** | +{resumo.total_escaladas_adicionadas} | ~{resumo.total_escaladas_modificadas} | -{resumo.total_escaladas_removidas} |",
        f"| **Setores** | +{resumo.total_setores_adicionados} | ~{resumo.total_setores_modificados} | -{resumo.total_setores_removidos} |",
        "",
        f"- 🗺️ **Mapas alterados:** {resumo.total_mapas_alterados} · 🖼️ **Imagens alteradas:** {resumo.total_imagens_alteradas} · 🌐 **Traduções alteradas:** {resumo.total_traducoes_alteradas}",
        f"- 🔑 **Código de pareamento no App:** `{codigo_formatado}`",
        f"- 📱 **Abrir direto no App Aresta Climb:** [{link_app}]({link_app})",
        f"- 🔍 **Ver Resumo Visual e Diff Interativo:** [{link_resumo}]({link_resumo})",
    ]
    if publicado_no_r2:
        url_qr_code = f"{url_base_serving.rstrip('/')}/pr/{numero_pr}/qrcode.svg"
        linhas.extend(
            [
                "",
                f"[![QR Code da Prévia ({codigo_formatado})]({url_qr_code})]({link_app})",
            ]
        )
    else:
        linhas.extend(
            [
                "",
                "> ⚠️ **Aviso:** Credenciais do R2 ausentes no ambiente (ex: PR originada de fork externo). A validação estrutural passou, mas os artefatos da prévia não foram enviados ao bucket.",
            ]
        )
    return "\n".join(linhas) + "\n"


def renderizar_comentario_falha_pr_markdown(erros: list[str]) -> str:
    """
    Gera o comentário Markdown de falha na validação da Pull Request mantendo
    a assinatura invisível `<!-- aresta-pr-validator -->`.
    """
    bloco_erros = "\n".join(erros)
    return "\n".join(
        [
            ASSINATURA_COMENTARIO_PR,
            "### ❌ Falha na Validação da Pull Request",
            "",
            "```text",
            bloco_erros,
            "```",
            "",
        ]
    )
