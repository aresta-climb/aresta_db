# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para o renderizador de resumo HTML e comentário Markdown da PR."""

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
from serving.renderizador_resumo_pr_lib import (
    ASSINATURA_COMENTARIO_PR,
    gerar_qr_code_svg,
    renderizar_comentario_falha_pr_markdown,
    renderizar_comentario_pr_markdown,
    renderizar_resumo_html,
)


def _construir_resumo_exemplo() -> ResumoDiffPullRequest:
    ponto_antes = PontoMapaVisual(
        uid="p1",
        rotulo="1",
        tipo_geometria="circulo",
        x=100,
        y=200,
        raio=12,
    )
    ponto_depois = PontoMapaVisual(
        uid="p1",
        rotulo="1",
        tipo_geometria="circulo",
        x=140,
        y=250,
        raio=12,
    )
    ponto_add_linha = PontoMapaVisual(
        uid="p2",
        rotulo="L2",
        tipo_geometria="linha",
        x=0,
        y=0,
        caminho_svg_linha="M 10 20 C 30 40 50 60 70 80",
    )
    ponto_rem_pol = PontoMapaVisual(
        uid="p3",
        rotulo="P3",
        tipo_geometria="poligono",
        x=10,
        y=10,
        coordenadas_poligono=((10, 10), (50, 10), (30, 40)),
    )
    ponto_inalterado_ret = PontoMapaVisual(
        uid="p4",
        rotulo="R4",
        tipo_geometria="retangulo",
        x=300,
        y=300,
        largura=40,
        altura=20,
    )

    mapa_sem_mudanca_foto = DiffMapa(
        caminho_imagem="imagens/mapa_parede.webp",
        contexto="Serra > Setor Principal",
        status="modificado",
        imagem_alterada=False,
        caminho_imagem_base_relativo=None,
        largura_antes=1000,
        altura_antes=800,
        largura_depois=1000,
        altura_depois=800,
        tamanho_kb_antes=120.5,
        tamanho_kb_depois=120.5,
        pontos=[
            DiffPontoMapa(
                uid="p1",
                status="modificado",
                ponto_antes=ponto_antes,
                ponto_depois=ponto_depois,
            ),
            DiffPontoMapa(
                uid="p2",
                status="adicionado",
                ponto_antes=None,
                ponto_depois=ponto_add_linha,
            ),
            DiffPontoMapa(
                uid="p3",
                status="removido",
                ponto_antes=ponto_rem_pol,
                ponto_depois=None,
            ),
            DiffPontoMapa(
                uid="p4",
                status="inalterado",
                ponto_antes=ponto_inalterado_ret,
                ponto_depois=ponto_inalterado_ret,
            ),
        ],
    )

    mapa_com_mudanca_foto = DiffMapa(
        caminho_imagem="imagens/mapa_cortado.webp",
        contexto="Serra > Setor Anexo",
        status="modificado",
        imagem_alterada=True,
        caminho_imagem_base_relativo="_base/serra_cipo/imagens/mapa_cortado.webp",
        largura_antes=1200,
        altura_antes=900,
        largura_depois=960,
        altura_depois=720,
        tamanho_kb_antes=210.0,
        tamanho_kb_depois=145.0,
        pontos=[],
    )

    croqui = DiffCroqui(
        id_croqui="serra_cipo",
        uid="uid_cipo",
        nome="Serra do Cipó",
        status="modificado",
        alteracoes_metadados=[
            AlteracaoCampo(
                nome_campo="Descrição do Croqui",
                valor_antes="Linha antiga\nOutra linha",
                valor_depois="Linha nova\nOutra linha",
                eh_markdown=True,
            )
        ],
        entidades=[
            DiffEntidade(
                tipo_entidade="setor",
                uid="uid_setor_1",
                nome_antes="Setor Antigo",
                nome_depois="Setor Principal",
                contexto="Serra",
                status="modificado",
                alteracoes_campos=[
                    AlteracaoCampo("Nome", "Setor Antigo", "Setor Principal"),
                ],
            ),
            DiffEntidade(
                tipo_entidade="escalada",
                uid="uid_via_1",
                nome_antes="Via 1",
                nome_depois="Via 1 Revisada",
                contexto="Serra > Setor Principal",
                status="modificado",
                subtipo_antes="via_esportiva",
                subtipo_depois="via_esportiva",
                resumo_curto="BR_6SUP · 25m",
                alteracoes_campos=[
                    AlteracaoCampo("Nome", "Via 1", "Via 1 Revisada"),
                    AlteracaoCampo("Dificuldade", "BR_6", "BR_6SUP"),
                    AlteracaoCampo("Descrição", "Beta antigo", "Beta novo", eh_markdown=True),
                ],
            ),
            DiffEntidade(
                tipo_entidade="escalada",
                uid="uid_via_2",
                nome_antes="",
                nome_depois="Via Nova",
                contexto="Serra > Setor Principal",
                status="adicionado",
                subtipo_depois="boulder",
                resumo_curto="V5",
            ),
            DiffEntidade(
                tipo_entidade="escalada",
                uid="uid_via_3",
                nome_antes="Via Removida",
                nome_depois="",
                contexto="Serra > Setor Principal",
                status="removido",
                subtipo_antes="via_movel",
                resumo_curto="BR_5",
            ),
        ],
        mapas=[mapa_sem_mudanca_foto, mapa_com_mudanca_foto],
        imagens=[
            DiffImagem(
                caminho_relativo="imagens/capa.webp",
                categoria="capa",
                onde_usada="Capa do Setor Principal",
                status="modificado",
                caminho_pr_relativo="serra_cipo/imagens/capa.webp",
                caminho_base_relativo="_base/serra_cipo/imagens/capa.webp",
                largura_antes=800,
                altura_antes=600,
                largura_depois=800,
                altura_depois=600,
                tamanho_kb_antes=95.0,
                tamanho_kb_depois=82.0,
            ),
            DiffImagem(
                caminho_relativo="imagens/nova.webp",
                categoria="markdown",
                onde_usada="Markdown",
                status="adicionado",
                caminho_pr_relativo="serra_cipo/imagens/nova.webp",
                caminho_base_relativo=None,
                largura_depois=500,
                altura_depois=400,
                tamanho_kb_depois=45.0,
            ),
            DiffImagem(
                caminho_relativo="imagens/antiga.webp",
                categoria="markdown",
                onde_usada="Markdown",
                status="removido",
                caminho_pr_relativo=None,
                caminho_base_relativo="_base/serra_cipo/imagens/antiga.webp",
                largura_antes=500,
                altura_antes=400,
                tamanho_kb_antes=50.0,
            ),
        ],
    )
    return ResumoDiffPullRequest(croquis=[croqui])


def test_renderiza_resumo_html_autocontido_com_mapas_svg_modos_imagem_e_qrcode() -> None:
    """Deve gerar HTML autocontido com código pr00-0042, QR Code SVG, overlays de mapa e comparador Antes/Depois."""
    resumo = _construir_resumo_exemplo()

    html = renderizar_resumo_html(
        resumo=resumo,
        numero_pr=42,
        url_base_serving="https://serving.arestaclimb.com",
        url_base_previa="https://previa.arestaclimb.com",
        commit_sha="abcdef1234567890",
    )

    assert "<!DOCTYPE html>" in html
    assert 'data-theme="dark"' in html
    assert "--bg: #f4f1e9" in html
    assert "--bg: #11120f" in html
    assert "--accent: #b53e29" in html
    assert "aresta-theme" in html
    assert 'id="themeToggle"' in html
    assert "https://arestaclimb.com/assets/logo_app.png" in html
    assert "ARESTA CLIMB" in html
    assert "pr00-0042" in html
    assert "https://previa.arestaclimb.com/pr00-0042" in html
    assert "aresta://previa/pr00-0042" in html
    assert "<svg" in html
    # Controles do mapa sem mudança de foto
    assert "Diff" in html
    assert "Antes" in html
    assert "Depois" in html
    assert "Ocultar" in html
    # Controles do mapa com mudança de foto
    assert "Lado a Lado" in html
    assert "Slider Cortina" in html
    assert "1200x900" in html
    assert "960x720" in html
    # Links de imagens apontando para o namespace da PR e _base
    assert "https://serving.arestaclimb.com/pr/42/serra_cipo/imagens/mapa_parede.webp" in html
    assert (
        "https://serving.arestaclimb.com/pr/42/_base/serra_cipo/imagens/mapa_cortado.webp" in html
    )
    assert "https://serving.arestaclimb.com/pr/42/_base/serra_cipo/imagens/capa.webp" in html
    assert "https://serving.arestaclimb.com/pr/42/serra_cipo/imagens/capa.webp" in html
    # Entidades e diffs
    assert "Via 1 Revisada" in html
    assert "BR_6SUP" in html


def test_renderiza_comentario_markdown_com_assinatura_links_qrcode_e_aviso_sem_r2() -> None:
    """Deve gerar o comentário Markdown enxuto contendo a assinatura invisível, QR Code e os links da prévia."""
    resumo = _construir_resumo_exemplo()

    svg_qr = gerar_qr_code_svg("https://previa.arestaclimb.com/pr00-0042")
    assert svg_qr.startswith('<svg class="qr-svg"')
    assert svg_qr.endswith("</svg>")

    md_com_r2 = renderizar_comentario_pr_markdown(
        resumo=resumo,
        numero_pr=42,
        url_base_previa="https://previa.arestaclimb.com",
        url_base_serving="https://serving.arestaclimb.com",
        publicado_no_r2=True,
    )
    assert md_com_r2.startswith(ASSINATURA_COMENTARIO_PR)
    assert "`pr00-0042`" in md_com_r2
    assert "https://previa.arestaclimb.com/pr00-0042" in md_com_r2
    assert "https://previa.arestaclimb.com/resumo/pr00-0042" in md_com_r2
    assert "https://serving.arestaclimb.com/pr/42/qrcode.svg" in md_com_r2
    assert "Serra do Cipó" in md_com_r2

    md_sem_r2 = renderizar_comentario_pr_markdown(
        resumo=resumo,
        numero_pr=42,
        url_base_previa="https://previa.arestaclimb.com",
        url_base_serving="https://serving.arestaclimb.com",
        publicado_no_r2=False,
    )
    assert ASSINATURA_COMENTARIO_PR in md_sem_r2
    assert "Credenciais do R2 ausentes" in md_sem_r2
    assert "qrcode.svg" not in md_sem_r2

    md_falha = renderizar_comentario_falha_pr_markdown(["Erro de schema no croqui X"])
    assert md_falha.startswith(ASSINATURA_COMENTARIO_PR)
    assert "Erro de schema no croqui X" in md_falha


def test_renderiza_marcadores_compilados_e_estilos_de_linha_no_overlay_svg() -> None:
    """
    Dado um mapa com linhas vetoriais de estilos distintos (sólido, pontilhado, tracejado)
    contendo marcadores compilados (círculo identificador com rótulo, início agachado,
    fim/top sem rótulo, seta direcional, proteção fixa, parada final, crux e passagem),
    quando `renderizar_resumo_html` é chamado,
    então o overlay SVG renderiza os traços com estilo/espessura corretos e desenha
    cada marcador visualmente (incluindo o círculo numerado no início da via).
    """
    linha_solida_com_marcadores = PontoMapaVisual(
        uid="linha_coronavaco",
        rotulo="4",
        tipo_geometria="linha",
        x=0,
        y=0,
        caminho_svg_linha="M 2005 835 L 1630 35",
        cor="#E6A800",
        estilo_linha="SOLIDO",
        espessura_linha=8,
        marcadores_linha=(
            MarcadorLinhaVisual(
                tipo="CIRCULO_IDENTIFICADOR",
                x=2005,
                y=835,
                rotulo="4",
                raio=23,
            ),
            MarcadorLinhaVisual(
                tipo="INICIO_AGACHADO",
                x=1950,
                y=780,
                rotulo="SS",
                raio=0,
            ),
            MarcadorLinhaVisual(
                tipo="FIM_TOP",
                x=1900,
                y=700,
                rotulo="TOP",
                raio=20,
            ),
            MarcadorLinhaVisual(
                tipo="CIRCULO_IDENTIFICADOR",
                x=1880,
                y=660,
                rotulo="",
                raio=15,
                tamanho_fonte=22,
            ),
            MarcadorLinhaVisual(
                tipo="CIRCULO_IDENTIFICADOR",
                x=1860,
                y=620,
                rotulo="12",
                raio=18,
                tamanho_fonte=26,
            ),
            MarcadorLinhaVisual(
                tipo="SETA_DIRECIONAL",
                x=1800,
                y=500,
                angulo_graus_x100=-9000,
                raio=12,
            ),
            MarcadorLinhaVisual(
                tipo="PROTECAO_FIXA",
                x=1750,
                y=400,
            ),
            MarcadorLinhaVisual(
                tipo="PARADA_INTERMEDIARIA",
                x=1700,
                y=250,
            ),
            MarcadorLinhaVisual(
                tipo="TOP_PARADA",
                x=1630,
                y=35,
            ),
            MarcadorLinhaVisual(
                tipo="CRUX",
                x=1660,
                y=150,
            ),
            MarcadorLinhaVisual(
                tipo="PASSAGEM",
                x=1690,
                y=200,
            ),
        ),
    )
    linha_pontilhada = PontoMapaVisual(
        uid="linha_art",
        rotulo="5",
        tipo_geometria="linha",
        x=0,
        y=0,
        caminho_svg_linha="M 100 200 L 120 50",
        estilo_linha="PONTILHADO",
        espessura_linha=5,
    )

    mapa = DiffMapa(
        caminho_imagem="imagens/ala.webp",
        contexto="Carrapato > Ala Aderência",
        status="modificado",
        imagem_alterada=False,
        caminho_imagem_base_relativo=None,
        largura_antes=2067,
        altura_antes=1209,
        largura_depois=2067,
        altura_depois=1209,
        tamanho_kb_antes=100.0,
        tamanho_kb_depois=100.0,
        pontos=[
            DiffPontoMapa(
                uid="linha_coronavaco",
                status="adicionado",
                ponto_antes=None,
                ponto_depois=linha_solida_com_marcadores,
            ),
            DiffPontoMapa(
                uid="linha_art",
                status="inalterado",
                ponto_antes=linha_pontilhada,
                ponto_depois=linha_pontilhada,
            ),
        ],
    )
    resumo = ResumoDiffPullRequest(
        croquis=[
            DiffCroqui(
                id_croqui="covide",
                uid="uid_covide0001",
                nome="Setor Covide",
                status="modificado",
                mapas=[mapa],
            )
        ]
    )

    html = renderizar_resumo_html(resumo=resumo, numero_pr=132)

    # Linha sólida com espessura 8 (sem dasharray) e pontilhada com dasharray 2,6
    assert 'd="M 2005 835 L 1630 35" fill="none" stroke="#2ea043" stroke-width="8"' in html
    assert 'stroke-dasharray="2,6"' in html
    # Círculo identificador "4" na base da Coronavaco (fundo #1A1A1A + borda verde do diff + texto "4")
    assert '<circle cx="2005" cy="835" r="23" fill="#1A1A1A" stroke="#2ea043"' in html
    assert ">4</text>" in html
    # Início agachado com raio padrão 19 e rótulo "SS"
    assert '<circle cx="1950" cy="780" r="19" fill="#1A1A1A" stroke="#2ea043"' in html
    assert ">SS</text>" in html
    # FIM_TOP com rótulo "TOP" e fonte explícita 26 em "12"
    assert ">TOP</text>" in html
    assert 'font-size="26"' in html
    assert ">12</text>" in html
    # Seta direcional rotacionada em -90.0 graus
    assert 'transform="translate(1800 500) rotate(-90.00)"' in html
    # Proteção fixa (X) e paradas (XX)
    assert '<line x1="1745" y1="395" x2="1755" y2="405"' in html
    assert '<line x1="1621" y1="31" x2="1629" y2="39"' in html
    # Crux (losango vermelho #FF1744)
    assert '<polygon points="1660,144 1666,150 1660,156 1654,150" fill="#FF1744"' in html


def test_renderiza_pacotes_traducao_sem_tags_img_e_com_contadores_dedicados() -> None:
    """Pacotes de tradução devem aparecer na categoria dedicada sem gerar tags `<img>` quebradas."""
    resumo = ResumoDiffPullRequest(
        croquis=[
            DiffCroqui(
                id_croqui="serra_cipo",
                uid="uid_cipo",
                nome="Serra do Cipó",
                status="modificado",
                traducoes=[
                    DiffTraducao(
                        caminho_relativo="traducoes/en.binarypb",
                        idioma="en",
                        status="modificado",
                        tamanho_kb_antes=1.2,
                        tamanho_kb_depois=1.8,
                        campos_adicionados=1,
                        campos_modificados=2,
                        campos_removidos=0,
                        origem_geral="MISTA_IA_E_HUMANA",
                        contem_traducao_desatualizada=True,
                        alteracoes_campos=[
                            AlteracaoCampo(
                                nome_campo="Serra do Cipó · Resumo (resumo)",
                                valor_antes="Old summary",
                                valor_depois="New summary",
                            )
                        ],
                    ),
                    DiffTraducao(
                        caminho_relativo="traducoes/ar.binarypb",
                        idioma="ar",
                        status="adicionado",
                        tamanho_kb_depois=2.1,
                        campos_adicionados=1,
                        origem_geral="TOTALMENTE_IA",
                        alteracoes_campos=[
                            AlteracaoCampo(
                                nome_campo="Serra do Cipó · Resumo (resumo)",
                                valor_antes="",
                                valor_depois="ملخص بالعربية",
                            )
                        ],
                    ),
                    DiffTraducao(
                        caminho_relativo="traducoes/fr.binarypb",
                        idioma="fr",
                        status="removido",
                        tamanho_kb_antes=0.9,
                        origem_geral="TOTALMENTE_HUMANA",
                    ),
                ],
            )
        ]
    )

    html = renderizar_resumo_html(resumo=resumo, numero_pr=88)
    assert 'data-categoria="traducao"' in html
    assert "Traduções (3)" in html
    assert "Traduções: 3" in html
    assert "traducoes/en.binarypb" in html
    assert "Antes: 1.2 KB → Depois: 1.8 KB" in html
    assert "+1 / ~2 / -0 campo(s)" in html
    assert "Mista (IA + humana)" in html
    assert "contém campos desatualizados" in html
    assert "Old summary" in html
    assert "New summary" in html
    assert "Adicionado (2.1 KB)" in html
    assert 'dir="rtl"' in html
    assert "ملخص بالعربية" in html
    assert "Removido (0.9 KB)" in html
    assert "Totalmente humana" in html
    assert ".binarypb" not in "".join(parte.split(">")[0] for parte in html.split("<img")[1:])

    md = renderizar_comentario_pr_markdown(resumo=resumo, numero_pr=88)
    assert "Traduções alteradas:** 3" in md


def test_renderiza_diff_traducao_arabe_com_isolamento_bdi_e_markdown_ltr() -> None:
    """
    Dado um diff de tradução em árabe com campos inline (novo e modificado) e Markdown multilinha,
    quando `renderizar_resumo_html` é chamado,
    então:
    - rótulos em português, `(vazio)` e a seta `→` permanecem em fluxo LTR (sem `<div dir="rtl">` externo);
    - apenas os valores inline não vazios em árabe recebem `<bdi dir="rtl" lang="ar">`;
    - o diff Markdown multilinha mantém gutter `+`/`-` à esquerda e texto em `dir="ltr"` com quebra de linha.
    """
    resumo = ResumoDiffPullRequest(
        croquis=[
            DiffCroqui(
                id_croqui="atlantida",
                uid="uid_atl",
                nome="Atlântida",
                status="modificado",
                traducoes=[
                    DiffTraducao(
                        caminho_relativo="traducoes/ar.binarypb",
                        idioma="ar",
                        status="modificado",
                        tamanho_kb_antes=4.8,
                        tamanho_kb_depois=5.1,
                        campos_adicionados=2,
                        campos_modificados=1,
                        origem_geral="TOTALMENTE_IA",
                        alteracoes_campos=[
                            AlteracaoCampo(
                                nome_campo="Setor Ilhas › Medo e Delírio (protecoes_moveis)",
                                valor_antes="",
                                valor_depois="كامالوت من #0.4 حتى #2",
                                eh_markdown=False,
                            ),
                            AlteracaoCampo(
                                nome_campo="Setor Ilhas › Medo e Delírio (tipo_ancoragem)",
                                valor_antes="مرساة قديمة",
                                valor_depois="مرساة مزدوجة",
                                eh_markdown=False,
                            ),
                            AlteracaoCampo(
                                nome_campo="Página Explorar › Como Chegar (conteudo)",
                                valor_antes="## كيفية الوصول إلى منطقة قديمة\n\nسطر ثابت",
                                valor_depois=(
                                    "## كيفية الوصول إلى منطقة Atlântida\n\n"
                                    "سطر ثابت\n"
                                    "- **الموقع:** [Atlântida](https://maps.app.goo.gl/abc) (`-17.70, -48.49`)"
                                ),
                                eh_markdown=True,
                            ),
                        ],
                    )
                ],
            )
        ]
    )

    html_out = renderizar_resumo_html(resumo=resumo, numero_pr=156)

    # Nunca aplicar dir="rtl" no contêiner externo que envolve rótulos em português e setas
    assert '<div dir="rtl">' not in html_out

    # Inline: rótulo LTR, (vazio) fora de dir="rtl", valores árabes isolados em <bdi dir="rtl" lang="ar">
    assert (
        "<strong>Setor Ilhas › Medo e Delírio (protecoes_moveis):</strong> "
        '<span class="val-antes"><em>(vazio)</em></span> → '
        '<span class="val-depois"><bdi dir="rtl" lang="ar">كامالوت من #0.4 حتى #2</bdi></span>'
        in html_out
    )
    assert (
        "<strong>Setor Ilhas › Medo e Delírio (tipo_ancoragem):</strong> "
        '<span class="val-antes"><bdi dir="rtl" lang="ar">مرساة قديمة</bdi></span> → '
        '<span class="val-depois"><bdi dir="rtl" lang="ar">مرساة مزدوجة</bdi></span>' in html_out
    )

    # Markdown multilinha: bloco LTR com gutter separado (+/-) à esquerda e linhas quebráveis
    assert '<div class="diff-markdown" dir="ltr">' in html_out
    assert (
        '<div class="diff-linha linha-rem">'
        '<span class="diff-sinal" aria-hidden="true">-</span>'
        '<span class="diff-conteudo"><bdi dir="ltr" lang="ar">## كيفية الوصول إلى منطقة قديمة</bdi></span>'
        "</div>" in html_out
    )
    assert (
        '<div class="diff-linha linha-add">'
        '<span class="diff-sinal" aria-hidden="true">+</span>'
        '<span class="diff-conteudo"><bdi dir="ltr" lang="ar">## كيفية الوصول إلى منطقة Atlântida</bdi></span>'
        "</div>" in html_out
    )
    assert (
        '<div class="diff-linha">'
        '<span class="diff-sinal" aria-hidden="true"> </span>'
        '<span class="diff-conteudo"><bdi dir="ltr" lang="ar">سطر ثابت</bdi></span>'
        "</div>" in html_out
    )
    # Linha em branco mantém altura consistente com &nbsp;
    assert '<span class="diff-conteudo">&nbsp;</span>' in html_out
    # CSS garante quebra de linha sem vazamento para fora do cartão
    assert "white-space: pre-wrap; overflow-wrap: anywhere;" in html_out
