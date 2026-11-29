# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from types import SimpleNamespace
from typing import Any

import pytest

from aresta_api.proto.generated import beta_pb2
from coleta_de_betas.extratores.blog import (
    ExtratorBlog,
    ItemMidiaColetada,
    _BuscadorDuckDuckGoPadrao,
    classificar_fonte_url,
    eh_nome_escalada_placeholder,
    eh_url_bloqueada,
    extrair_midias_embutidas_html,
    limpar_nome_pico_para_query,
    menciona_contexto_local,
    menciona_contexto_pico,
    menciona_nome_via,
    montar_bases_queries_geograficas,
    sanitizar_termo_busca,
)
from coleta_de_betas.extratores.cliente_http_fake import (
    BuscadorWebFake,
    ClienteHttpFake,
)


def test_sanitizar_termo_busca_e_bases_queries_geograficas_desacopladas() -> None:
    assert sanitizar_termo_busca("Lua Cheia (Setor Gruta - Mapa 3)") == "Lua Cheia"
    assert sanitizar_termo_busca("Setor Gruta - Mapa 3") == "Setor Gruta"
    assert sanitizar_termo_busca('"Ajoelhou tem que Rezar" [Projeto]') == "Ajoelhou tem que Rezar"
    assert sanitizar_termo_busca("  Karren-Glass! ") == "Karren Glass"

    # Quando cidade existe e não está no pico -> duas queries desacopladas (via+pico e via+cidade)
    assert montar_bases_queries_geograficas(
        "Um Lugar para ser Feliz", "Gruta do Baú", "Pedro Leopoldo"
    ) == [
        "Um Lugar para ser Feliz Gruta do Baú",
        "Um Lugar para ser Feliz Pedro Leopoldo",
    ]
    # Quando cidade já está contida no nome do pico -> evita duplicar
    assert montar_bases_queries_geograficas("Inanição", "Pedra Grande de Igarapé", "Igarapé") == [
        "Inanição Pedra Grande de Igarapé"
    ]
    # Apenas pico, apenas cidade ou ambos vazios
    assert montar_bases_queries_geograficas("Via do Sol", "Serra do Cipó", "") == [
        "Via do Sol Serra do Cipó"
    ]
    assert montar_bases_queries_geograficas("Via Sinuosa", "", "Sete Lagoas") == [
        "Via Sinuosa Sete Lagoas"
    ]
    assert montar_bases_queries_geograficas("Via Isolada", "", "") == ["Via Isolada"]


def test_menciona_nome_via_fronteira_tokens_colapso_typos_e_desambiguacao_setor() -> None:
    # Via separada ("Karren Glass") encontrando texto junto ("Karrenglass") e vice-versa
    assert menciona_nome_via("Mandando a clássica Karrenglass na Lapinha!", "Karren Glass") is True
    assert menciona_nome_via("Vídeo da via Karren Glass 7b", "Karrenglass") is True
    # Pequenos typos e variações ("Karenglass", "Escolhas de Sofia", "1 dose")
    assert menciona_nome_via("Cadena da via Karenglass hoje cedo", "Karren Glass") is True
    assert menciona_nome_via("Escalada na via Escolhas de Sofia 5o", "Escolha de Sophia") is True
    assert menciona_nome_via("Via 1 dose Gruta do Baú-MG", "1ª Dose") is True
    # Insensível a acentos e caixa
    assert menciona_nome_via("Subindo a via Sonho de Icaro no Cipo", "Sonho de Ícaro") is True

    # NÃO deve casar no meio de palavras maiores (fronteira estrita de tokens)
    assert menciona_nome_via("PineDrama Aplicativo Oficial de Curtas", "Drama") is False
    assert menciona_nome_via("Via Lobo Solitário no Setor Mr. Bean", "Sol") is False
    assert menciona_nome_via("Escalada da via Favo de Mel na Lapinha", "Karren Glass") is False
    assert menciona_nome_via("", "Karren Glass") is False
    assert menciona_nome_via("Qualquer texto", "") is False

    # Desambiguação quando nome da via coincide com nome de setor do croqui
    setores = ["Setor Onda de Calcário", "Setor Sentinela e Vale do Joga"]
    assert (
        menciona_nome_via(
            "Via Rayovac 8C Br. setor Onda de calcário. Gruta do baú.",
            "Onda de Calcário",
            nomes_setores=setores,
        )
        is False
    )
    assert (
        menciona_nome_via(
            "Maracutaia – 6º grau no Setor Sentinela",
            "Sentinela",
            nomes_setores=setores,
        )
        is False
    )
    assert (
        menciona_nome_via(
            "Cadena da via Onda de Calcário (7b) no Setor Onda de Calcário",
            "Onda de Calcário",
            nomes_setores=setores,
        )
        is True
    )


def test_menciona_contexto_pico_e_local_validam_tokens_significativos() -> None:
    assert menciona_contexto_pico("Escalada na Lapinha MG", "Gruta da Lapinha") is True
    assert menciona_contexto_pico("Setor clássico no Cipó", "Serra do Cipó") is True
    assert menciona_contexto_pico("Visita à Gruta de Maquiné", "Gruta da Lapinha") is False
    assert menciona_contexto_pico("Qualquer relato de escalada", "") is True
    assert menciona_contexto_pico("Qualquer relato de escalada", "Sé") is True
    assert menciona_contexto_pico("", "Gruta da Lapinha") is False

    assert eh_nome_escalada_placeholder("") is True
    assert eh_nome_escalada_placeholder("Sem nome 8") is True
    assert eh_nome_escalada_placeholder("Projeto 1") is True
    assert eh_nome_escalada_placeholder("Via inacabada 2") is True
    assert eh_nome_escalada_placeholder("Inanição") is False

    assert limpar_nome_pico_para_query("Complexo Pedra Grande (Área Principal)") == "Pedra Grande"
    assert limpar_nome_pico_para_query("Serra do Cipó") == "Serra do Cipó"

    assert (
        menciona_contexto_local(
            "Via Inanição em Igarapé MG",
            nome_pico="Complexo Pedra Grande",
            cidade="Igarapé",
            nome_croqui="Pedra Grande - Igarapé (Igarameca)",
        )
        is True
    )
    assert (
        menciona_contexto_local(
            "Escalando no Igarameca neste sábado!",
            nome_pico="Complexo Pedra Grande",
            cidade="Igarapé",
            nome_croqui="Igarameca",
        )
        is True
    )
    assert (
        menciona_contexto_local(
            "Complexo esportivo em Atibaia",
            nome_pico="Complexo Pedra Grande",
            cidade="Igarapé",
            nome_croqui="Pedra Grande",
        )
        is False
    )


def test_eh_url_bloqueada_e_classificar_fonte_url_8_categorias() -> None:
    assert eh_url_bloqueada("") is False
    assert eh_url_bloqueada("https://pt.scribd.com/document/123/Guia-Lapinha") is True
    assert eh_url_bloqueada("https://www.thecrag.com/pt/escalando/brazil/route/123") is True
    assert eh_url_bloqueada("https://www.escaladas.com.br/via/castelinho") is True
    assert eh_url_bloqueada("https://pt.wikiloc.com/trilhas/lapinha") is True
    assert eh_url_bloqueada("https://www.instagram.com/reels/audio/123456/") is True
    assert eh_url_bloqueada("https://music.youtube.com/watch?v=abc") is True
    assert eh_url_bloqueada("https://www.instagram.com/reel/Cx123/") is False
    assert eh_url_bloqueada("https://www.youtube.com/watch?v=abc123") is False
    assert eh_url_bloqueada("https://blogmontanha.com.br/via-do-sol") is False

    assert classificar_fonte_url("") is None
    assert classificar_fonte_url("ftp://invalido.com/video") is None
    assert classificar_fonte_url("https://www.youtube.com/watch?v=abc123") == (
        beta_pb2.FonteMidia.YOUTUBE
    )
    assert classificar_fonte_url("https://youtu.be/abc123") == beta_pb2.FonteMidia.YOUTUBE
    assert classificar_fonte_url("https://www.youtube.com/shorts/xyz") == (
        beta_pb2.FonteMidia.YOUTUBE
    )
    assert classificar_fonte_url("https://www.youtube.com/@canal") is None
    assert classificar_fonte_url("https://www.instagram.com/reel/Cx123/") == (
        beta_pb2.FonteMidia.INSTAGRAM
    )
    assert classificar_fonte_url("https://www.instagram.com/p/Cx123/") == (
        beta_pb2.FonteMidia.INSTAGRAM
    )
    assert classificar_fonte_url("https://www.instagram.com/climbcipo/") is None
    assert classificar_fonte_url("https://www.tiktok.com/@user/video/123456") == (
        beta_pb2.FonteMidia.TIKTOK
    )
    assert classificar_fonte_url("https://vm.tiktok.com/ZM12345/") == beta_pb2.FonteMidia.TIKTOK
    assert classificar_fonte_url("https://www.tiktok.com/@user") is None
    assert classificar_fonte_url("https://www.facebook.com/user/videos/98765") == (
        beta_pb2.FonteMidia.FACEBOOK
    )
    assert classificar_fonte_url("https://fb.watch/abc123/") == beta_pb2.FonteMidia.FACEBOOK
    assert classificar_fonte_url("https://www.facebook.com/watch?v=12345") == (
        beta_pb2.FonteMidia.FACEBOOK
    )
    assert classificar_fonte_url("https://www.facebook.com/paginagenerica") is None
    assert classificar_fonte_url("https://x.com/climber/status/112233") == (
        beta_pb2.FonteMidia.TWITTER
    )
    assert classificar_fonte_url("https://twitter.com/climber") is None
    assert classificar_fonte_url("https://www.reddit.com/r/climbing/comments/abc/castelinho/") == (
        beta_pb2.FonteMidia.REDDIT
    )
    assert classificar_fonte_url("https://redd.it/abc123") == beta_pb2.FonteMidia.REDDIT
    assert classificar_fonte_url("https://www.reddit.com/r/climbing/") is None
    assert classificar_fonte_url("https://www.thecrag.com/pt/escalando/brazil/route/123") == (
        beta_pb2.FonteMidia.OUTRO_UGC
    )
    assert classificar_fonte_url("https://climbcipo.com.br/via-castelinho/") == (
        beta_pb2.FonteMidia.BLOG
    )


def test_extrator_blog_executa_queries_duplas_pico_e_cidade_coleta_brutos_e_filtra() -> None:
    buscador = BuscadorWebFake()
    http = ClienteHttpFake()

    url_post = "https://blogmontanha.com.br/escaladas-gruta-do-bau"
    url_ig_cidade = "https://www.instagram.com/reel/ig_pedro_leopoldo/"
    buscador.registrar_resultados(
        "gruta do baú escalada",
        [
            {"href": "", "title": "Sem URL", "body": ""},
            {
                "href": "https://www.youtube.com/watch?v=yt_ignorado",
                "title": "Tetris Gruta do Baú",
                "body": "Ignorado pois YouTube tem extrator próprio",
            },
            {
                "href": "https://www.instagram.com/perfil_generico/",
                "title": "Perfil sem post",
                "body": "Tetris Gruta do Baú",
            },
            {
                "href": "https://pt.scribd.com/document/999/Croqui",
                "title": "Tetris Gruta do Baú PDF",
                "body": "Bloqueado",
            },
            {
                "href": url_ig_cidade,
                "title": "",
                "body": "Tetris na Gruta do Baú.",
            },
            {
                "href": url_post,
                "title": "Tetris - Escaladas na Gruta do Baú",
                "body": "Beta técnico da via Tetris na Gruta do Baú.",
            },
            {
                "href": "https://www.instagram.com/reel/outra_via/",
                "title": "Via Menopausa na Gruta do Baú",
                "body": "Outra via do croqui.",
            },
            {
                "href": "https://www.tiktok.com/@user/video/outro_pico",
                "title": "Via Tetris em Itatiaia",
                "body": "Outro estado.",
            },
        ],
    )
    buscador.registrar_resultados(
        "pedro leopoldo escalada site:instagram.com",
        [
            {
                "href": url_ig_cidade,
                "title": "",
                "body": "Tetris em Pedro Leopoldo.",
            }
        ],
    )
    buscador.registrar_resultados(
        "pedro leopoldo escalada",
        [
            {
                "href": url_ig_cidade,
                "title": "Guiando a Tetris em Pedro Leopoldo",
                "body": "Setor Mr. Bean.",
            },
            {
                "href": url_post,
                "title": "Tetris - Escaladas na Gruta do Baú",
                "body": "Snippet complementar de Pedro Leopoldo na via Tetris.",
            },
        ],
    )
    http.registrar_texto(
        url_post,
        '<html><body><a href="https://instagram.com/reel/ig_pedro_leopoldo">Embed ja visto</a></body></html>',
    )

    extrator = ExtratorBlog(buscador=buscador, cliente_http=http)
    queries = extrator.montar_queries_identificadas(
        nome_escalada="Tetris (Setor Mr. Bean - Mapa 1)",
        nome_pico="Gruta do Baú",
        cidade="Pedro Leopoldo",
    )
    # 4 fontes para (via+pico) + 4 fontes para (via+cidade) = 8 queries sem misturar pico e cidade
    assert len(queries) == 8
    assert queries[0] == ("instagram", "Tetris Gruta do Baú escalada site:instagram.com")
    assert queries[3] == ("geral", "Tetris Gruta do Baú escalada")
    assert queries[4] == ("instagram", "Tetris Pedro Leopoldo escalada site:instagram.com")
    assert queries[7] == ("geral", "Tetris Pedro Leopoldo escalada")
    assert extrator.montar_query("Tetris", "Setor Mr. Bean", "Gruta do Baú") == (
        "Tetris Gruta do Baú escalada"
    )

    # Coleta bruta retorna também mídias de outras vias (para o RoteadorMidiasCroqui), já sem bloqueados/YouTube/perfis
    itens_brutos = extrator.coletar_itens_brutos(
        nome_escalada="Tetris",
        nome_pico="Gruta do Baú",
        cidade="Pedro Leopoldo",
    )
    assert all(isinstance(it, ItemMidiaColetada) for it in itens_brutos)
    urls_brutas = {it.url for it in itens_brutos}
    assert url_post in urls_brutas
    assert "https://instagram.com/reel/ig_pedro_leopoldo" in urls_brutas
    assert "https://instagram.com/reel/outra_via" in urls_brutas
    assert "https://pt.scribd.com/document/999/Croqui" not in urls_brutas
    assert "https://youtube.com/watch?v=yt_ignorado" not in urls_brutas

    # Busca direta filtra apenas a via solicitada + contexto local, mescla snippets e baixa HTML 1x por BLOG aprovado
    buscador.queries_executadas.clear()
    candidatos = extrator.buscar(
        nome_escalada="Tetris",
        nome_setor="Setor Mr. Bean",
        nome_pico="Gruta do Baú",
        cidade="Pedro Leopoldo",
        nome_croqui="Gruta do Baú",
    )
    urls_aprov = {c.midia.url: c for c in candidatos}
    assert set(urls_aprov) == {url_post, "https://instagram.com/reel/ig_pedro_leopoldo"}
    assert urls_aprov["https://instagram.com/reel/ig_pedro_leopoldo"].midia.titulo == (
        "Guiando a Tetris em Pedro Leopoldo"
    )
    assert len(urls_aprov[url_post].snippets) == 2
    assert len(http.chamadas_get) == 1


def test_extrator_blog_pula_placeholder_extrai_embeds_1x_e_propaga_erro() -> None:
    buscador = BuscadorWebFake()
    http = ClienteHttpFake()

    url_blog_ok = "https://serradaliberdade.com/routes-2/inanicao"
    url_blog_erro = "https://outroblog.com/inanicao"
    url_blog_404 = "https://blog404.com/inanicao"
    http.registrar_texto(
        url_blog_ok,
        (
            '<html><iframe src="https://www.youtube.com/embed/JZsMiVEl8YA"></iframe>'
            '<a href="https://youtube.com/shorts/JZsMiVEl8YA">Mesmo Vídeo como Short</a>'
            '<a href="https://www.instagram.com/reel/CreelABC12/">Instagram Reel</a></html>'
        ),
    )
    http.registrar_erro(url_blog_erro, "Timeout no blog")
    http.registrar_texto(url_blog_404, "Not Found", status_code=404)

    buscador.registrar_resultados(
        "igarapé",
        [
            {
                "href": url_blog_ok,
                "title": "Inanição — Serra da Liberdade",
                "body": "Croqui da via Inanição em Igarapé.",
            },
            {
                "href": url_blog_erro,
                "title": "Outro blog da Inanição em Igarapé",
                "body": "Relato da via Inanição em Igarapé.",
            },
            {
                "href": url_blog_404,
                "title": "Blog 404 Inanição Igarapé",
                "body": "Relato da via Inanição em Igarapé.",
            },
        ],
    )

    extrator = ExtratorBlog(buscador=buscador, cliente_http=http)
    assert extrator.coletar_itens_brutos("Sem nome 8", nome_pico="Pedra Grande") == []
    assert extrator.buscar("Projeto 1", nome_pico="Pedra Grande") == []
    assert buscador.queries_executadas == []

    cands = extrator.buscar(
        nome_escalada="Inanição",
        nome_pico="Complexo Pedra Grande",
        cidade="Igarapé",
        nome_croqui="Pedra Grande - Igarapé",
    )
    urls = {c.midia.url: c for c in cands}
    assert url_blog_ok in urls
    assert url_blog_erro in urls
    assert url_blog_404 in urls
    assert "https://youtube.com/watch?v=JZsMiVEl8YA" in urls
    assert "https://youtube.com/shorts/JZsMiVEl8YA" not in urls
    assert "https://instagram.com/reel/CreelABC12" in urls

    assert extrair_midias_embutidas_html("sem links", "Titulo", "https://b.com/p") == []
    dups = extrair_midias_embutidas_html(
        '<a href="https://youtube.com/watch?v=dup12345">1</a><a href="https://youtube.com/shorts/dup12345">2</a>',
        "Titulo",
        "https://b.com/p",
    )
    assert len(dups) == 1

    buscador_falho = BuscadorWebFake()
    buscador_falho.registrar_erro("Serviço indisponível")
    with pytest.raises(RuntimeError, match="Erro na busca de blogs"):
        ExtratorBlog(buscador=buscador_falho, cliente_http=ClienteHttpFake()).buscar("Via Teste")


def test_buscador_duckduckgo_padrao_sessao_por_thread_renovacao_e_fallback() -> None:
    import threading

    chamadas: list[tuple[str, str, str, int]] = []
    tempos_dormidos: list[float] = []
    instancias_por_thread: list[int] = []
    engines_configuradas: list[Any] = []
    relogio_atual = [100.0]
    lock_lista = threading.Lock()

    def _relogio_fake() -> float:
        return relogio_atual[0]

    def _dormir_fake(segundos: float) -> None:
        tempos_dormidos.append(round(segundos, 3))
        relogio_atual[0] += segundos

    class _SessaoDdgsFake:
        def __init__(self) -> None:
            with lock_lista:
                instancias_por_thread.append(threading.get_ident())

        def _get_engines(self, categoria: str, backend: str) -> list[Any]:
            _ = (categoria, backend)
            eng = SimpleNamespace(http_client=SimpleNamespace(client=None))
            engines_configuradas.append(eng)
            return [eng]

        def text(
            self,
            query: str,
            *,
            region: str = "us-en",
            backend: str = "auto",
            max_results: int = 10,
        ) -> list[dict[str, str]]:
            chamadas.append((query, region, backend, max_results))
            if query == "Via Sem Resultado":
                raise RuntimeError("No results found.")
            if query == "Via Falha Total":
                raise RuntimeError("Falha de rede em todos os motores")
            if backend == "yahoo" and query == "Via Com Rate Limit":
                raise RuntimeError("HTTP 429 Rate Limit")
            return [{"href": "https://blog.com/post", "title": query, "body": backend}]

    buscador_padrao = _BuscadorDuckDuckGoPadrao(
        fabrica_ddgs=_SessaoDdgsFake,
        backends=("yahoo", "brave"),
        intervalo_minimo_s=0.5,
        max_requisicoes_por_sessao=2,
        relogio=_relogio_fake,
        dormir=_dormir_fake,
    )

    res1 = buscador_padrao.buscar_texto("Via 1", max_resultados=5)
    assert res1 == [{"href": "https://blog.com/post", "title": "Via 1", "body": "yahoo"}]
    assert engines_configuradas[0].http_client.client is not None

    relogio_atual[0] += 0.2
    assert buscador_padrao.buscar_texto("Via Sem Resultado", max_resultados=5) == []
    assert tempos_dormidos[0] == 0.3

    # 3ª chamada excede max_requisicoes_por_sessao=2 -> renova sessão; erro no yahoo faz fallback para brave
    relogio_atual[0] += 1.0
    res_fb = buscador_padrao.buscar_texto("Via Com Rate Limit", max_resultados=5)
    assert res_fb == [
        {"href": "https://blog.com/post", "title": "Via Com Rate Limit", "body": "brave"}
    ]

    def _outra_thread() -> None:
        relogio_atual[0] += 1.0
        buscador_padrao.buscar_texto("Via Thread 2")

    t = threading.Thread(target=_outra_thread)
    t.start()
    t.join()
    assert len(set(instancias_por_thread)) == 2

    relogio_atual[0] += 1.0
    with pytest.raises(RuntimeError, match="Falha de rede em todos os motores"):
        buscador_padrao.buscar_texto("Via Falha Total", max_resultados=5)
