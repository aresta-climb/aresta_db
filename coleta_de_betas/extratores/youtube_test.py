# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import pytest

from aresta_api.proto.generated import beta_pb2
from coleta_de_betas.extratores.cliente_http_fake import ClienteHttpFake
from coleta_de_betas.extratores.youtube import (
    MAX_RESULTADOS_PAGINA_INNERTUBE,
    URL_INNERTUBE_SEARCH,
    ExtratorYouTube,
)


def test_extrator_youtube_monta_queries_duplas_desacopladas_sem_escalada() -> None:
    extrator = ExtratorYouTube(intervalo_minimo_s=0.0)
    assert MAX_RESULTADOS_PAGINA_INNERTUBE == 50

    queries = extrator.montar_queries(
        nome_escalada="Um Lugar para ser Feliz (Setor Entrada Superior - Mapa 1)",
        nome_setor="Setor Entrada Superior",
        nome_pico="Complexo Gruta do Baú",
        cidade="Pedro Leopoldo",
    )
    assert queries == [
        "Um Lugar para ser Feliz Gruta do Baú",
        "Um Lugar para ser Feliz Pedro Leopoldo",
    ]
    assert (
        extrator.montar_query(
            nome_escalada="Um Lugar para ser Feliz",
            nome_setor="Setor Entrada Superior",
            nome_pico="Gruta do Baú",
            cidade="Pedro Leopoldo",
        )
        == "Um Lugar para ser Feliz Gruta do Baú"
    )

    # Evita duplicar query quando a cidade já consta no nome do pico
    assert extrator.montar_queries(
        nome_escalada="Inanição",
        nome_pico="Pedra Grande de Igarapé",
        cidade="Igarapé",
    ) == ["Inanição Pedra Grande de Igarapé"]


def test_extrator_youtube_executa_duas_queries_unifica_shorts_watch_e_coleta_brutos() -> None:
    http = ClienteHttpFake()
    tempos_dormidos: list[float] = []
    relogio = [100.0]

    def _relogio() -> float:
        return relogio[0]

    def _dormir(s: float) -> None:
        tempos_dormidos.append(round(s, 3))
        relogio[0] += s

    # Resposta que simula vídeos após o 10º item (garantindo leitura da página inteira) + Short/Watch do mesmo ID
    conteudos_secao = [
        {
            "shortsLockupViewModel": {
                "onTap": {
                    "innertubeCommand": {"reelWatchEndpoint": {"videoId": f"Turismo{i:02d}"}}
                },
                "overlayMetadata": {"primaryText": {"content": f"Passeio Gruta do Baú {i}"}},
            }
        }
        for i in range(12)
    ]
    conteudos_secao.extend(
        [
            {
                "videoRenderer": {
                    "videoId": "GJvrBatjVso",
                    "title": {"runs": [{"text": "Um Lugar Para Ser Feliz 6sup - Gruta do Baú"}]},
                    "ownerText": {"runs": [{"text": "Lucas Lima"}]},
                    "descriptionSnippet": {"runs": [{"text": "Setor Entrada Superior."}]},
                    "detailedMetadataSnippets": [
                        {"snippetText": {"runs": [{"text": "Setor Entrada Superior."}]}},
                        {"snippetText": {"runs": [{"text": "Comparando graus no baú."}]}},
                    ],
                }
            },
            {
                "reelItemRenderer": {
                    "videoId": "Sh0rtMesmoId",
                    "headline": {"simpleText": ""},
                }
            },
            {
                "shortsLockupViewModel": {
                    "onTap": {
                        "innertubeCommand": {
                            "reelWatchEndpoint": {"videoId": "Sh0rtAcessibilidade"}
                        }
                    },
                    "accessibilityText": "Um Lugar para ser Feliz em Pedro Leopoldo",
                }
            },
            {
                "videoRenderer": {
                    "videoId": "Sh0rtMesmoId",
                    "title": {"simpleText": "Um Lugar para ser Feliz - Pedro Leopoldo"},
                    "longBylineText": {"runs": [{"text": "Canal Secundário"}]},
                }
            },
            {
                "videoRenderer": {
                    "videoId": "Outr0P1co",
                    "title": {"simpleText": "Um Lugar para ser Feliz em Itatiaia"},
                }
            },
        ]
    )

    http.registrar_json(
        URL_INNERTUBE_SEARCH,
        {
            "contents": {
                "twoColumnSearchResultsRenderer": {
                    "primaryContents": {
                        "sectionListRenderer": {
                            "contents": [{"itemSectionRenderer": {"contents": conteudos_secao}}]
                        }
                    }
                }
            }
        },
        status_code=200,
    )

    extrator = ExtratorYouTube(
        cliente_http=http,
        intervalo_minimo_s=0.4,
        relogio=_relogio,
        dormir=_dormir,
    )

    # Placeholder retorna vazio com zero requisições HTTP
    assert extrator.coletar_itens_brutos("Projeto 2", nome_pico="Gruta do Baú") == []
    assert extrator.buscar("Sem nome 1", nome_pico="Gruta do Baú") == []
    assert len(http.chamadas_post) == 0

    # Executa as 2 queries separadas (via+pico e via+cidade) respeitando pacing de 0.4s entre elas
    cands = extrator.buscar(
        nome_escalada="Um Lugar para ser Feliz",
        nome_setor="Setor Entrada Superior",
        nome_pico="Gruta do Baú",
        cidade="Pedro Leopoldo",
        nome_croqui="Gruta do Baú",
    )

    assert len(http.chamadas_post) == 2
    queries_post = [chamada[1]["query"] for chamada in http.chamadas_post if chamada[1]]
    assert queries_post == [
        "Um Lugar para ser Feliz Gruta do Baú",
        "Um Lugar para ser Feliz Pedro Leopoldo",
    ]
    assert tempos_dormidos == [0.4]

    # Encontrou o vídeo na posição #13 (além do antigo limite 10) e unificou Sh0rtMesmoId (Short + Watch)
    assert len(cands) == 3
    por_url = {c.midia.url: c for c in cands}
    assert "https://youtube.com/watch?v=GJvrBatjVso" in por_url
    vid_principal = por_url["https://youtube.com/watch?v=GJvrBatjVso"]
    assert vid_principal.midia.fonte == beta_pb2.FonteMidia.YOUTUBE
    assert "Lucas Lima" in vid_principal.snippets[0]
    assert "Comparando graus no baú." in vid_principal.snippets[0]

    assert "https://youtube.com/shorts/Sh0rtMesmoId" in por_url
    vid_unif = por_url["https://youtube.com/shorts/Sh0rtMesmoId"]
    assert vid_unif.midia.titulo == "Um Lugar para ser Feliz - Pedro Leopoldo"
    assert "Canal Secundário" in vid_unif.snippets[0]

    assert "https://youtube.com/shorts/Sh0rtAcessibilidade" in por_url


def test_extrator_youtube_respeita_max_resultados_e_trata_erros() -> None:
    http_lim = ClienteHttpFake()
    http_lim.registrar_json(
        URL_INNERTUBE_SEARCH,
        {
            "items": [
                {"videoRenderer": {"videoId": "v1", "title": {"content": "Via A Pico"}}},
                {"videoRenderer": {"videoId": "v1", "title": {"content": "Duplicado"}}},
                {"videoRenderer": {"videoId": "v2", "title": {"content": "Via B Pico"}}},
            ]
        },
    )
    ext_lim = ExtratorYouTube(cliente_http=http_lim, intervalo_minimo_s=0.0)
    brutos = ext_lim.coletar_itens_brutos("Via A", nome_pico="Pico", max_resultados=1)
    assert len(brutos) == 1
    assert brutos[0].url == "https://youtube.com/watch?v=v1"

    http_500 = ClienteHttpFake()
    http_500.registrar_texto(URL_INNERTUBE_SEARCH, "Erro interno", status_code=500)
    with pytest.raises(RuntimeError, match="Erro no YouTube InnerTube"):
        ExtratorYouTube(cliente_http=http_500, intervalo_minimo_s=0.0).buscar(
            "Inanição", nome_pico="Pedra Grande"
        )

    http_rede = ClienteHttpFake()
    http_rede.registrar_erro(URL_INNERTUBE_SEARCH, "Sem internet")
    with pytest.raises(RuntimeError, match="Erro na conexão com o YouTube InnerTube"):
        ExtratorYouTube(cliente_http=http_rede, intervalo_minimo_s=0.0, backoff_retry_s=0.0).buscar(
            "Inanição", nome_pico="Pedra Grande"
        )


def test_extrator_youtube_isola_cliente_por_thread_retry_h2_e_executar_query_bruta() -> None:
    import threading

    clientes_criados_por_thread: list[int] = []
    chamadas_por_instancia: list[int] = []
    sleeps: list[float] = []
    lock = threading.Lock()

    class _ClienteH2Transitorio:
        def __init__(self, falhar_primeira: bool) -> None:
            self.falhar_primeira = falhar_primeira
            self.reqs = 0
            with lock:
                clientes_criados_por_thread.append(threading.get_ident())

        def get(self, url: str, **_kwargs: object) -> object:  # pragma: no cover
            raise NotImplementedError(url)

        def post(self, url: str, **_kwargs: object) -> object:
            _ = url
            self.reqs += 1
            with lock:
                chamadas_por_instancia.append(self.reqs)
            if self.falhar_primeira:
                self.falhar_primeira = False
                raise ConnectionError(
                    "h2 connection driver error: peer closed connection without sending TLS close_notify"
                )
            from coleta_de_betas.extratores.cliente_http_fake import RespostaHttpFake

            return RespostaHttpFake(
                status_code=200,
                dados_json={
                    "items": [
                        {
                            "videoRenderer": {
                                "videoId": "RecupH201",
                                "title": {"simpleText": "Inanição Pedra Grande"},
                            }
                        }
                    ]
                },
            )

    contador_fabrica = [0]

    def _fabrica() -> _ClienteH2Transitorio:
        with lock:
            contador_fabrica[0] += 1
            falhar = contador_fabrica[0] == 1
        return _ClienteH2Transitorio(falhar_primeira=falhar)

    extrator = ExtratorYouTube(
        fabrica_cliente_http=_fabrica,  # type: ignore[arg-type]
        intervalo_minimo_s=0.0,
        backoff_retry_s=0.25,
        dormir=lambda s: sleeps.append(round(s, 2)),
    )

    # 1ª chamada falha com unexpected-eof -> descarta cliente da thread, aguarda backoff 0.25s e recupera!
    itens = extrator.executar_query_bruta("Inanição Pedra Grande")
    assert [i.url for i in itens] == ["https://youtube.com/watch?v=RecupH201"]
    assert sleeps == [0.25]
    # 2ª chamada na mesma thread reutiliza o cliente keep-alive saudável (reqs == 2 na mesma instância!)
    itens_2 = extrator.executar_query_bruta("Inanição Igarapé")
    assert len(itens_2) == 1
    assert 2 in chamadas_por_instancia
    assert ExtratorYouTube()._obter_cliente_http() is not None

    # Outra thread recebe sua própria instância isolada em threading.local()
    t = threading.Thread(target=lambda: extrator.executar_query_bruta("Outra Thread"))
    t.start()
    t.join()
    assert len(set(clientes_criados_por_thread)) == 2

    # Também faz retry em HTTP 429 transitório
    respostas_429 = [429, 200]

    class _Cliente429:
        def get(self, url: str, **_kw: object) -> object:  # pragma: no cover
            raise NotImplementedError(url)

        def post(self, url: str, **_kw: object) -> object:
            _ = url
            from coleta_de_betas.extratores.cliente_http_fake import RespostaHttpFake

            codigo = respostas_429.pop(0)
            return RespostaHttpFake(
                status_code=codigo, texto="Rate limit", dados_json={"items": []}
            )

    ext_429 = ExtratorYouTube(
        fabrica_cliente_http=_Cliente429,  # type: ignore[arg-type]
        intervalo_minimo_s=0.0,
        backoff_retry_s=0.0,
    )
    assert ext_429.executar_query_bruta("Teste 429") == []
