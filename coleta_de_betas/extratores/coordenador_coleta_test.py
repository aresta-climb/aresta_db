# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import threading
from dataclasses import dataclass

import pytest

from aresta_api.proto.generated import beta_pb2
from coleta_de_betas.extratores.blog import ExtratorBlog, ItemMidiaColetada
from coleta_de_betas.extratores.cliente_http_fake import (
    BuscadorWebFake,
    ClienteHttpFake,
    RespostaHttpFake,
)
from coleta_de_betas.extratores.coordenador_coleta import CoordenadorColetaParalela
from coleta_de_betas.extratores.roteador_croqui import AlvoEscaladaRoteador
from coleta_de_betas.extratores.youtube import URL_INNERTUBE_SEARCH, ExtratorYouTube


@dataclass(frozen=True)
class _AlvoSimples:
    escalada_uid: str
    nome_escalada: str
    nome_setor: str = ""
    nome_pico: str = ""
    cidade: str = ""
    nome_croqui: str = ""


def test_coordenador_executa_pools_youtube_ddgs_e_embeds_em_paralelo_e_deduplica_queries() -> None:
    """
    Valida que:
    1. O pool do YouTube e o pool do DDGS rodam concorrentemente em threads distintas
       (sincronizados por uma barreira que travaria se fossem sequenciais);
    2. Duas escaladas que sanitizam para a mesma query ('Via Gêmea (Esq.)' e 'Via Gêmea (Dir.)')
       disparam cada query na rede apenas 1 única vez;
    3. Embeds HTML de blogs aprovados rodam no pool de embeds antes da conclusão da escalada.
    """
    barreira_concorrencia = threading.Barrier(2, timeout=2.0)
    barreira_usada_yt = [False]
    barreira_usada_ddgs = [False]
    threads_yt: set[int] = set()
    threads_ddgs: set[int] = set()
    threads_embed: set[int] = set()
    chamadas_yt: list[str] = []
    chamadas_ddgs: list[str] = []
    lock = threading.Lock()

    class _HttpYtConcorrente:
        def get(self, url: str, **_kw: object) -> RespostaHttpFake:  # pragma: no cover
            raise NotImplementedError(url)

        def post(self, url: str, json: dict | None = None, **_kw: object) -> RespostaHttpFake:
            _ = url
            q = str((json or {}).get("query") or "")
            with lock:
                threads_yt.add(threading.get_ident())
                chamadas_yt.append(q)
                primeira = not barreira_usada_yt[0]
                barreira_usada_yt[0] = True
            if primeira:
                barreira_concorrencia.wait()
            return RespostaHttpFake(
                status_code=200,
                dados_json={
                    "items": [
                        {
                            "videoRenderer": {
                                "videoId": "VidGemea01",
                                "title": {"simpleText": "Via Gêmea na Gruta do Baú"},
                            }
                        }
                    ]
                },
            )

    class _BuscadorConcorrente:
        def buscar_texto(self, query: str, max_resultados: int = 10) -> list[dict[str, str]]:
            _ = max_resultados
            with lock:
                threads_ddgs.add(threading.get_ident())
                chamadas_ddgs.append(query)
                primeira = not barreira_usada_ddgs[0]
                barreira_usada_ddgs[0] = True
            if primeira:
                barreira_concorrencia.wait()
            if "site:" not in query:
                return [
                    {
                        "href": "https://blogescalada.com/via-gemea-bau",
                        "title": "Relato Via Gêmea na Gruta do Baú",
                        "body": "Pedro Leopoldo",
                    }
                ]
            return []

    class _HttpEmbedConcorrente:
        def get(self, url: str, **_kw: object) -> RespostaHttpFake:
            _ = url
            with lock:
                threads_embed.add(threading.get_ident())
            return RespostaHttpFake(
                status_code=200,
                texto='<iframe src="https://www.youtube.com/embed/EmbGemea99"></iframe>',
            )

        def post(self, url: str, **_kw: object) -> RespostaHttpFake:  # pragma: no cover
            raise NotImplementedError(url)

    ext_yt = ExtratorYouTube(cliente_http=_HttpYtConcorrente(), intervalo_minimo_s=0.0)
    ext_blog = ExtratorBlog(
        buscador=_BuscadorConcorrente(),
        cliente_http=_HttpEmbedConcorrente(),
    )

    escaladas = [
        _AlvoSimples(
            escalada_uid="uid_gemea_esq",
            nome_escalada="Via Gêmea (Esq.)",
            nome_pico="Gruta do Baú",
            cidade="Pedro Leopoldo",
            nome_croqui="Gruta do Baú",
        ),
        _AlvoSimples(
            escalada_uid="uid_gemea_dir",
            nome_escalada="Via Gêmea (Dir.)",
            nome_pico="Gruta do Baú",
            cidade="Pedro Leopoldo",
            nome_croqui="Gruta do Baú",
        ),
        _AlvoSimples(
            escalada_uid="uid_ph",
            nome_escalada="Sem nome 1",
            nome_pico="Gruta do Baú",
            cidade="Pedro Leopoldo",
            nome_croqui="Gruta do Baú",
        ),
    ]
    alvos_rot = [
        AlvoEscaladaRoteador(
            escalada_uid=e.escalada_uid,
            nome_escalada=e.nome_escalada,
            nome_pico=e.nome_pico,
            cidade=e.cidade,
            nome_croqui=e.nome_croqui,
        )
        for e in escaladas
    ]

    progresso: list[tuple[int, int, str]] = []
    coordenador = CoordenadorColetaParalela(
        escaladas=escaladas,
        extratores=[ext_yt, ext_blog],
        alvos_roteador=alvos_rot,
    )
    coordenador.executar(
        ao_concluir_escalada=lambda idx, tot, info: progresso.append((idx, tot, info.escalada_uid))
    )

    # Todas as 3 escaladas (incluindo placeholder imediata e via deduplicada) reportaram conclusão
    assert [p[0] for p in progresso] == [1, 2, 3]
    assert all(p[1] == 3 for p in progresso)
    assert {p[2] for p in progresso} == {"uid_gemea_esq", "uid_gemea_dir", "uid_ph"}

    # Deduplicação de queries na sessão: apenas 2 queries YT e 8 queries DDGS para as 2 vias gêmeas!
    assert len(chamadas_yt) == 2
    assert len(chamadas_ddgs) == 8

    # Pools separados por tipo de request usaram conjuntos disjuntos de worker threads
    assert threads_yt and threads_ddgs and threads_embed
    assert threads_yt.isdisjoint(threads_ddgs)
    assert threads_embed.isdisjoint(threads_yt)
    assert threads_embed.isdisjoint(threads_ddgs)

    candidatos = dict(coordenador.roteador.drenar_novos_candidatos())
    for uid in ("uid_gemea_esq", "uid_gemea_dir"):
        urls = {c.midia.url for c in candidatos[uid]}
        assert urls == {
            "https://youtube.com/watch?v=VidGemea01",
            "https://blogescalada.com/via-gemea-bau",
            "https://youtube.com/watch?v=EmbGemea99",
        }


def test_coordenador_suporta_extrator_customizado_cancelamento_e_fail_fast() -> None:
    class _ExtratorCustom:
        def __init__(self, falhar_em: str | None = None) -> None:
            self.falhar_em = falhar_em

        def coletar_itens_brutos(
            self,
            nome_escalada: str = "",
            nome_setor: str = "",
            nome_pico: str = "",
            cidade: str = "",
        ) -> list[ItemMidiaColetada]:
            _ = (nome_setor, cidade)
            if self.falhar_em == nome_escalada:
                raise RuntimeError(f"Falha simulada em {nome_escalada}")
            return [
                ItemMidiaColetada(
                    url=f"https://youtube.com/watch?v=id_{nome_escalada.replace(' ', '_')}",
                    titulo=f"{nome_escalada} - {nome_pico}",
                    descricao="",
                    fonte=beta_pb2.FonteMidia.YOUTUBE,
                    metadados_intrinsecos=True,
                )
            ]

    escaladas = [
        _AlvoSimples("u1", "Via Alfa", nome_pico="Lapinha"),
        _AlvoSimples("u2", "Via Beta", nome_pico="Lapinha"),
        _AlvoSimples("u3", "Via Gama", nome_pico="Lapinha"),
    ]
    alvos = [
        AlvoEscaladaRoteador(e.escalada_uid, e.nome_escalada, nome_pico=e.nome_pico)
        for e in escaladas
    ]

    # 1. Lista vazia ou cancelamento prévio retorna imediatamente sem erro
    coord_vazio = CoordenadorColetaParalela(escaladas=[], extratores=[], alvos_roteador=[])
    coord_vazio.executar()
    coord_pre_canc = CoordenadorColetaParalela(
        escaladas=escaladas,
        extratores=[_ExtratorCustom()],
        alvos_roteador=alvos,
        deve_cancelar=lambda: True,
    )
    coord_pre_canc.executar()
    assert coord_pre_canc.roteador.drenar_novos_candidatos() == []

    # 2. Cancelamento cooperativo após a 1ª escalada (workers_customizados=1 determinístico)
    cancelado = [False]
    concluidas_canc: list[str] = []
    coord_canc = CoordenadorColetaParalela(
        escaladas=escaladas,
        extratores=[_ExtratorCustom()],
        alvos_roteador=alvos,
        workers_customizados=1,
        deve_cancelar=lambda: cancelado[0],
    )

    def _ao_progresso(_idx: int, _tot: int, info: _AlvoSimples) -> None:
        concluidas_canc.append(info.escalada_uid)
        cancelado[0] = True

    coord_canc.executar(ao_concluir_escalada=_ao_progresso)
    assert concluidas_canc == ["u1"]
    parciais = dict(coord_canc.roteador.drenar_novos_candidatos())
    assert "u1" in parciais

    # 3. Fail-Fast: exceção em qualquer extrator aborta e propaga imediatamente
    coord_erro = CoordenadorColetaParalela(
        escaladas=escaladas,
        extratores=[_ExtratorCustom(falhar_em="Via Beta")],
        alvos_roteador=alvos,
        workers_customizados=2,
    )
    with pytest.raises(RuntimeError, match="Falha simulada em Via Beta"):
        coord_erro.executar()

    # 4. Cancelamento solicitado durante conclusão imediata de vias sem tarefas de rede
    canc_imediato = [False]
    prog_sem_ext: list[int] = []
    coord_sem_ext = CoordenadorColetaParalela(
        escaladas=escaladas[:2],
        extratores=[],
        alvos_roteador=alvos[:2],
        deve_cancelar=lambda: canc_imediato[0],
    )

    def _ao_imediato(i: int, _t: int, _inf: _AlvoSimples) -> None:
        prog_sem_ext.append(i)
        canc_imediato[0] = True

    coord_sem_ext.executar(ao_concluir_escalada=_ao_imediato)
    assert prog_sem_ext == [1]
    CoordenadorColetaParalela(
        escaladas=escaladas[:1], extratores=[], alvos_roteador=alvos[:1]
    ).executar()
    _ = (URL_INNERTUBE_SEARCH, BuscadorWebFake, ClienteHttpFake)


def test_coordenador_cancela_imediatamente_mesmo_com_queries_bloqueadas_em_rede() -> None:
    import time

    ev_entrou = threading.Event()
    ev_liberar_socket = threading.Event()
    cancelar = [False]

    class _ExtratorSocketLento:
        def coletar_itens_brutos(
            self,
            nome_escalada: str = "",
            nome_setor: str = "",
            nome_pico: str = "",
            cidade: str = "",
        ) -> list[ItemMidiaColetada]:
            _ = (nome_escalada, nome_setor, nome_pico, cidade)
            ev_entrou.set()
            ev_liberar_socket.wait(timeout=5.0)
            return [
                ItemMidiaColetada(
                    url="https://youtube.com/watch?v=atrasado",
                    titulo="Via Alfa - Lapinha",
                    descricao="",
                    fonte=beta_pb2.FonteMidia.YOUTUBE,
                    metadados_intrinsecos=True,
                )
            ]

    escaladas = [
        _AlvoSimples("u1", "Via Alfa", nome_pico="Lapinha"),
        _AlvoSimples("u2", "Via Beta", nome_pico="Lapinha"),
        _AlvoSimples("u3", "Via Gama", nome_pico="Lapinha"),
        _AlvoSimples("u4", "Via Delta", nome_pico="Lapinha"),
    ]
    alvos = [
        AlvoEscaladaRoteador(e.escalada_uid, e.nome_escalada, nome_pico=e.nome_pico)
        for e in escaladas
    ]
    coordenador = CoordenadorColetaParalela(
        escaladas=escaladas,
        extratores=[_ExtratorSocketLento()],
        alvos_roteador=alvos,
        workers_customizados=2,
        deve_cancelar=lambda: cancelar[0],
    )

    def _acionar_cancelamento() -> None:
        ev_entrou.wait(timeout=2.0)
        time.sleep(0.06)
        cancelar[0] = True

    threading.Thread(target=_acionar_cancelamento, daemon=True).start()
    inicio = time.monotonic()
    try:
        coordenador.executar()
        decorrido = time.monotonic() - inicio
        assert decorrido < 0.6
        assert coordenador.roteador.drenar_novos_candidatos() == []
    finally:
        ev_liberar_socket.set()
        time.sleep(0.03)
