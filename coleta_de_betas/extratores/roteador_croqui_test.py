# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from aresta_api.proto.generated import beta_pb2
from coleta_de_betas.extratores.blog import ExtratorBlog, ItemMidiaColetada
from coleta_de_betas.extratores.cliente_http_fake import BuscadorWebFake, ClienteHttpFake
from coleta_de_betas.extratores.roteador_croqui import (
    AlvoEscaladaRoteador,
    RoteadorMidiasCroqui,
    coletar_itens_de_extrator,
)


def test_roteador_croqui_roteia_entre_vias_desambigua_setor_superstring_e_isola_snippets() -> None:
    alvos = [
        AlvoEscaladaRoteador(
            escalada_uid="uid_onda",
            nome_escalada="Onda de Calcário",
            nome_setor="Setor Entrada Superior",
            nome_pico="Gruta do Baú",
            cidade="Pedro Leopoldo",
            nome_croqui="Gruta do Baú",
        ),
        AlvoEscaladaRoteador(
            escalada_uid="uid_rayovac",
            nome_escalada="Rayovac",
            nome_setor="Setor Onda de Calcário",
            nome_pico="Gruta do Baú",
            cidade="Pedro Leopoldo",
            nome_croqui="Gruta do Baú",
        ),
        AlvoEscaladaRoteador(
            escalada_uid="uid_dose",
            nome_escalada="Dose",
            nome_setor="Setor Sentinela",
            nome_pico="Gruta do Baú",
            cidade="Pedro Leopoldo",
            nome_croqui="Gruta do Baú",
        ),
        AlvoEscaladaRoteador(
            escalada_uid="uid_dose_dupla",
            nome_escalada="Dose Dupla",
            nome_setor="Setor Sentinela",
            nome_pico="Gruta do Baú",
            cidade="Pedro Leopoldo",
            nome_croqui="Gruta do Baú",
        ),
        AlvoEscaladaRoteador(
            escalada_uid="uid_placeholder",
            nome_escalada="Projeto 1",
            nome_setor="Setor Sentinela",
            nome_pico="Gruta do Baú",
            cidade="Pedro Leopoldo",
            nome_croqui="Gruta do Baú",
        ),
    ]

    roteador = RoteadorMidiasCroqui(escaladas_croqui=alvos)

    # 1. Vídeo da Rayovac descoberto durante busca de "Onda de Calcário":
    #    Deve ir APENAS para uid_rayovac (e NÃO para uid_onda, pois "setor Onda de calcário" é setor!).
    # 2. TikTok com dois cards de SERP diferentes: só o snippet relevante entra em uid_dose_dupla,
    #    e "Dose Dupla" NÃO polui a via menor "Dose" (longest-match de superstring).
    # 3. Vídeo multi-via citando explicitamente "Dose" E "Dose Dupla" -> entra em AMBAS.
    # 4. Itens inválidos/bloqueados/outro pico -> descartados em memória.
    roteador.registrar_itens(
        [
            ItemMidiaColetada(
                url="   ",
                titulo="Vazio",
                descricao="",
                fonte=beta_pb2.FonteMidia.BLOG,
            ),
            ItemMidiaColetada(
                url="https://pt.scribd.com/doc/123/Rayovac-Gruta-do-Bau",
                titulo="Rayovac Gruta do Baú",
                descricao="",
                fonte=beta_pb2.FonteMidia.BLOG,
            ),
            ItemMidiaColetada(
                url="https://www.youtube.com/watch?v=Outr0P1co",
                titulo="Via Rayovac em Itatiaia",
                descricao="Canal: Outro",
                fonte=beta_pb2.FonteMidia.YOUTUBE,
                metadados_intrinsecos=True,
            ),
            ItemMidiaColetada(
                url="https://www.youtube.com/watch?v=QojDoe_80oE",
                titulo="Via Rayovac 8C Br. setor Onda de calcário. Gruta do baú em Pedro Leopoldo.",
                descricao="Canal: Essio Gomes",
                fonte=beta_pb2.FonteMidia.YOUTUBE,
                metadados_intrinsecos=True,
            ),
            ItemMidiaColetada(
                url="https://www.tiktok.com/@exploranduai/video/7305801447986482437",
                titulo="Explorando a Gruta do Baú",
                descricao="Via: Dose Dupla - grau 6+ em Pedro Leopoldo",
                fonte=beta_pb2.FonteMidia.TIKTOK,
                metadados_intrinsecos=False,
            ),
            ItemMidiaColetada(
                url="https://www.tiktok.com/@exploranduai/video/7305801447986482437",
                titulo="Explorando a Gruta do Baú",
                descricao="Snippet irrelevante de outra busca sobre culinária em Pedro Leopoldo",
                fonte=beta_pb2.FonteMidia.TIKTOK,
                metadados_intrinsecos=False,
            ),
            ItemMidiaColetada(
                url="https://www.youtube.com/shorts/MultiVias01",
                titulo="",
                descricao="Aquecendo na via Dose e mandando a Dose Dupla na Gruta do Baú",
                fonte=beta_pb2.FonteMidia.YOUTUBE,
                metadados_intrinsecos=True,
            ),
            ItemMidiaColetada(
                url="https://www.youtube.com/watch?v=MultiVias01",
                titulo="Vlog Dose + Dose Dupla - Gruta do Baú",
                descricao="Segundo snippet do mesmo vídeo",
                fonte=beta_pb2.FonteMidia.YOUTUBE,
                metadados_intrinsecos=True,
            ),
        ]
    )

    lote = dict(roteador.drenar_novos_candidatos())
    assert "uid_onda" not in lote
    assert "uid_placeholder" not in lote

    assert [c.midia.url for c in lote["uid_rayovac"]] == ["https://youtube.com/watch?v=QojDoe_80oE"]

    # Dose recebeu apenas MultiVias01 (unificado entre Short + Watch com match_multiplas_fontes=True)
    assert [c.midia.url for c in lote["uid_dose"]] == ["https://youtube.com/shorts/MultiVias01"]
    cand_multi_dose = lote["uid_dose"][0]
    assert cand_multi_dose.midia.titulo == "Vlog Dose + Dose Dupla - Gruta do Baú"
    assert cand_multi_dose.match_multiplas_fontes is True
    assert len(cand_multi_dose.snippets) == 2

    # Dose Dupla recebeu o TikTok (apenas com o snippet relevante!) e o MultiVias01
    cands_dd = {c.midia.url: c for c in lote["uid_dose_dupla"]}
    assert set(cands_dd) == {
        "https://tiktok.com/@exploranduai/video/7305801447986482437",
        "https://youtube.com/shorts/MultiVias01",
    }
    assert list(
        cands_dd["https://tiktok.com/@exploranduai/video/7305801447986482437"].snippets
    ) == ["Via: Dose Dupla - grau 6+ em Pedro Leopoldo"]

    # Segunda drenagem sem novos itens retorna vazio, e re-registro de vídeo já emitido é ignorado
    assert roteador.drenar_novos_candidatos() == []
    roteador.registrar_itens(
        [
            ItemMidiaColetada(
                url="https://youtu.be/QojDoe_80oE",
                titulo="Duplicado",
                descricao="",
                fonte=beta_pb2.FonteMidia.YOUTUBE,
                metadados_intrinsecos=True,
            )
        ]
    )
    assert roteador.drenar_novos_candidatos() == []


def test_roteador_croqui_respeita_chaves_conhecidas_extrai_embeds_blog_1x_e_adapta_protocolos() -> (
    None
):
    http = ClienteHttpFake()
    url_blog = "https://blogescalada.com.br/relato-gruta-do-bau"
    http.registrar_texto(
        url_blog,
        (
            '<html><iframe src="https://www.youtube.com/embed/GJvrBatjVso"></iframe>'
            '<a href="https://www.instagram.com/reel/C5gS9OOOLtm/">Titanic Reel</a></html>'
        ),
    )
    ext_blog = ExtratorBlog(buscador=BuscadorWebFake(), cliente_http=http)

    alvos = [
        AlvoEscaladaRoteador(
            escalada_uid="uid_feliz",
            nome_escalada="Um Lugar para ser Feliz",
            nome_setor="Setor Entrada Superior",
            nome_pico="Gruta do Baú",
            cidade="Pedro Leopoldo",
            nome_croqui="Gruta do Baú",
        ),
        AlvoEscaladaRoteador(
            escalada_uid="uid_titanic",
            nome_escalada="Titanic",
            nome_setor="Setor Mr. Bean",
            nome_pico="Gruta do Baú",
            cidade="Pedro Leopoldo",
            nome_croqui="Gruta do Baú",
            chaves_conhecidas=frozenset({"https://instagram.com/reel/C5gS9OOOLtm"}),
        ),
    ]

    roteador = RoteadorMidiasCroqui(
        escaladas_croqui=alvos,
        extrator_embeds_blog=ext_blog.extrair_embeds_de_blog,
    )

    # Registrar o mesmo blog duas vezes só deve disparar 1 requisição HTTP GET
    item_blog = ItemMidiaColetada(
        url=url_blog,
        titulo="Relato: Um Lugar para ser Feliz e Titanic na Gruta do Baú",
        descricao="Dois clássicos de Pedro Leopoldo.",
        fonte=beta_pb2.FonteMidia.BLOG,
    )
    roteador.registrar_itens([item_blog, item_blog])
    assert len(http.chamadas_get) == 1

    lote = dict(roteador.drenar_novos_candidatos())
    urls_feliz = {c.midia.url for c in lote["uid_feliz"]}
    assert url_blog in urls_feliz
    assert "https://youtube.com/watch?v=GJvrBatjVso" in urls_feliz
    assert "https://instagram.com/reel/C5gS9OOOLtm" in urls_feliz

    # Em uid_titanic, C5gS9OOOLtm já estava em chaves_conhecidas -> não é reemitido!
    urls_titanic = {c.midia.url for c in lote["uid_titanic"]}
    assert urls_titanic == {url_blog, "https://youtube.com/watch?v=GJvrBatjVso"}

    # Valida adaptador coletar_itens_de_extrator tanto para extrator nativo quanto protocolo customizado
    ext_blog._buscador.registrar_resultados(  # type: ignore[attr-defined]
        "titanic",
        [{"href": "https://instagram.com/p/Cnovo123", "title": "Titanic Baú", "body": "Beta"}],
    )
    itens_nativos = coletar_itens_de_extrator(ext_blog, alvos[1])
    assert [i.url for i in itens_nativos] == ["https://instagram.com/p/Cnovo123"]

    class _ExtratorProtocoloCompleto:
        def buscar(
            self,
            nome_escalada: str,
            nome_setor: str = "",
            nome_pico: str = "",
            max_resultados: int = 10,
            cidade: str = "",
            nome_croqui: str = "",
        ) -> list[beta_pb2.CandidatoMidiaBeta]:
            _ = (nome_setor, max_resultados)
            c = beta_pb2.CandidatoMidiaBeta()
            c.midia.url = "https://youtube.com/watch?v=custom1"
            c.midia.titulo = f"{nome_escalada} - {nome_pico} - {cidade} - {nome_croqui}"
            c.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
            c.snippets.append("Snippet protocolo")
            return [c]

    class _ExtratorProtocoloMinimo:
        def buscar(
            self,
            nome_escalada: str,
            nome_setor: str = "",
            nome_pico: str = "",
        ) -> list[beta_pb2.CandidatoMidiaBeta]:
            _ = (nome_escalada, nome_setor, nome_pico)
            return []

    itens_proto = coletar_itens_de_extrator(_ExtratorProtocoloCompleto(), alvos[1])
    assert len(itens_proto) == 1
    assert itens_proto[0].url == "https://youtube.com/watch?v=custom1"
    assert "Pedro Leopoldo" in itens_proto[0].titulo
    assert itens_proto[0].descricao == "Snippet protocolo"
    assert itens_proto[0].metadados_intrinsecos is True
    assert coletar_itens_de_extrator(_ExtratorProtocoloMinimo(), alvos[1]) == []


def test_roteador_croqui_fila_assincrona_embeds_e_orcamento_cpu_300_vias() -> None:
    import time

    # 1. Modo agendar_embeds_assincrono=True enfileira cada blog aprovado 1 única vez sem GET síncrono
    alvos_async = [
        AlvoEscaladaRoteador(
            escalada_uid="uid_karren",
            nome_escalada="Karren Glass",
            nome_setor="Setor Principal",
            nome_pico="Gruta do Baú",
            cidade="Pedro Leopoldo",
            nome_croqui="Gruta do Baú",
        ),
        AlvoEscaladaRoteador(
            escalada_uid="uid_inanicao",
            nome_escalada="Inanição",
            nome_setor="Setor Principal",
            nome_pico="Gruta do Baú",
            cidade="Pedro Leopoldo",
            nome_croqui="Gruta do Baú",
        ),
    ]
    rot_async = RoteadorMidiasCroqui(
        escaladas_croqui=alvos_async,
        agendar_embeds_assincrono=True,
    )
    blog_item = ItemMidiaColetada(
        url="https://meu-blog.com/escalada-bau",
        titulo="Mandando Karrenglass e Inaniccao na Gruta do Baú",
        descricao="",
        fonte=beta_pb2.FonteMidia.BLOG,
    )
    rot_async.registrar_itens([blog_item, blog_item])
    tarefas_emb = rot_async.drenar_tarefas_embeds_pendentes()
    assert len(tarefas_emb) == 1
    url_t, tit_t, uids_t = tarefas_emb[0]
    assert url_t == "https://meu-blog.com/escalada-bau"
    assert "Karrenglass" in tit_t
    assert set(uids_t) == {"uid_karren", "uid_inanicao"}
    assert rot_async.drenar_tarefas_embeds_pendentes() == []

    cand_emb = beta_pb2.CandidatoMidiaBeta()
    cand_emb.midia.url = "https://youtu.be/EmbedBau99"
    cand_emb.midia.titulo = "Vídeo embutido"
    cand_emb.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
    cand_emb.snippets.append("Extraído do blog")
    rot_async.registrar_embeds_extraidos(uids_t, [cand_emb])

    drenados = dict(rot_async.drenar_novos_candidatos())
    assert {c.midia.url for c in drenados["uid_karren"]} == {
        "https://meu-blog.com/escalada-bau",
        "https://youtube.com/watch?v=EmbedBau99",
    }
    assert {c.midia.url for c in drenados["uid_inanicao"]} == {
        "https://meu-blog.com/escalada-bau",
        "https://youtube.com/watch?v=EmbedBau99",
    }

    # 2. Orçamento de performance: 320 vias x 20.000 itens brutos deve concluir em < 2.5s de CPU
    alvos_320 = [
        AlvoEscaladaRoteador(
            escalada_uid=f"uid_via_{i:03d}",
            nome_escalada=f"Via Rocha Calcária {i}",
            nome_setor=f"Setor {i % 12}",
            nome_pico="Gruta do Baú",
            cidade="Pedro Leopoldo",
            nome_croqui="Gruta do Baú",
        )
        for i in range(320)
    ]
    rot_perf = RoteadorMidiasCroqui(escaladas_croqui=alvos_320)
    itens_sessao = [
        ItemMidiaColetada(
            url=f"https://youtube.com/watch?v=turismo_{i % 350:04d}",
            titulo=f"Passeio aventura radical na Gruta do Baú trilha completa {i % 350}",
            descricao="Conhecendo as grutas e paredes de Pedro Leopoldo no fim de semana",
            fonte=beta_pb2.FonteMidia.YOUTUBE,
            metadados_intrinsecos=True,
        )
        for i in range(20_000)
    ]
    itens_sessao.append(
        ItemMidiaColetada(
            url="https://youtube.com/watch?v=match_real_150",
            titulo="Cadena da Via Rocha Calcária 150 na Gruta do Baú",
            descricao="Pedro Leopoldo",
            fonte=beta_pb2.FonteMidia.YOUTUBE,
            metadados_intrinsecos=True,
        )
    )

    t0 = time.perf_counter()
    rot_perf.registrar_itens(itens_sessao)
    duracao_s = time.perf_counter() - t0

    assert duracao_s < 2.5
    res_perf = dict(rot_perf.drenar_novos_candidatos())
    assert [c.midia.url for c in res_perf["uid_via_150"]] == [
        "https://youtube.com/watch?v=match_real_150"
    ]
