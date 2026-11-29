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
        ExtratorYouTube(cliente_http=http_rede, intervalo_minimo_s=0.0).buscar(
            "Inanição", nome_pico="Pedra Grande"
        )
