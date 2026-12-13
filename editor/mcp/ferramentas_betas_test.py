# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import threading
import time
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtGui import QUndoStack

from aresta_api.proto.generated import beta_pb2, croqui_pb2
from coleta_de_betas.extratores.blog import ExtratorBlog, ItemMidiaColetada
from coleta_de_betas.extratores.cliente_http_fake import BuscadorWebFake, ClienteHttpFake
from coleta_de_betas.extratores.youtube import URL_INNERTUBE_SEARCH, ExtratorYouTube
from editor.controllers.croqui_controller import CroquiController
from editor.mcp.despachante import DespachanteQt
from editor.mcp.ferramentas_betas import registrar_ferramentas_betas
from editor.mcp.servidor import ServidorMCP
from editor.models.croqui_model import CroquiModel


def _montar_croqui_betas(
    tmp_path: Path,
    extratores: list[Any] | None = None,
) -> tuple[CroquiModel, QUndoStack, CroquiController, ServidorMCP, BuscadorWebFake]:
    croqui = croqui_pb2.Croqui(
        uid="uid_croqui_lapinha",
        id="lapinha",
        nome="Gruta da Lapinha",
        cidade="Lagoa Santa",
        estado="MG",
    )

    # Setor direto no croqui
    sg1 = croqui.setores_ou_grupos.add()
    setor1 = sg1.setor.conteudo
    setor1.uid = "uid_setor_savassinha"
    setor1.nome = "Setor Savassinha"

    esc1 = setor1.escaladas.add(uid="uid_via_cova01")
    esc1.via_esportiva.nome = "Cova dos Leões"
    esc1.via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_7B
    esc1.via_esportiva.conquistadores.extend(["Emerson", "Gilberto"])

    esc2 = setor1.escaladas.add(uid="uid_via_rato02")
    esc2.via_esportiva.nome = "Rato Assassino"
    esc2.via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_8A

    esc_ph = setor1.escaladas.add(uid="uid_via_placeholder")
    esc_ph.via_esportiva.nome = "Sem nome 1"

    # Setor dentro de um grupo (com diversas modalidades para cobrir extração de metadados)
    sg2 = croqui.setores_ou_grupos.add()
    grupo = sg2.grupo.conteudo
    grupo.uid = "uid_grupo_gruta"
    grupo.nome = "Grupo Gruta"
    arq_setor2 = grupo.setores.add()
    setor2 = arq_setor2.conteudo
    setor2.uid = "uid_setor_tunel"
    setor2.nome = "Setor Túnel"

    esc3 = setor2.escaladas.add(uid="uid_via_gota03")
    esc3.via_movel.nome = "Gota D'água"
    esc3.via_movel.dificuldade = croqui_pb2.GrauVia.BR_6

    esc4 = setor2.escaladas.add(uid="uid_boulder_04")
    esc4.boulder.nome = "Bloco do Cristal"
    esc4.boulder.dificuldade = croqui_pb2.GrauBoulder.V5

    esc_sem_dif = setor2.escaladas.add(uid="uid_highline_05")
    esc_sem_dif.highline.nome = "Highline da Gruta"

    buscador = BuscadorWebFake()
    buscador.registrar_resultados(
        "cova dos leões",
        [
            {
                "href": "https://pt.scribd.com/document/123/Guia-Lapinha",
                "title": "Guia Gruta da Lapinha PDF",
                "body": "Cova dos Leões 7b na Gruta da Lapinha.",
            },
        ],
    )
    buscador.registrar_resultados(
        "rato assassino",
        [
            {
                "href": "https://instagram.com/reel/C7e8V1mulrh",
                "title": "Via Rato Assassino - 8a - Gruta da Lapinha",
                "body": "Cadena na Gruta da Lapinha setor Savassinha.",
            }
        ],
    )

    http_yt = ClienteHttpFake()
    http_yt.registrar_json(
        URL_INNERTUBE_SEARCH,
        {
            "contents": [
                {
                    "videoRenderer": {
                        "videoId": "EQYAydeVEsY",
                        "title": {"simpleText": "Cova dos Leões - Gruta da Lapinha"},
                    }
                },
                {
                    "videoRenderer": {
                        "videoId": "duploLapinha1",
                        "title": {"simpleText": "Cova dos Leões e Gota D'água na Gruta da Lapinha"},
                    }
                },
            ]
        },
    )

    lista_extratores = (
        extratores
        if extratores is not None
        else [
            ExtratorYouTube(cliente_http=http_yt, intervalo_minimo_s=0.0),
            ExtratorBlog(buscador=buscador, cliente_http=ClienteHttpFake()),
        ]
    )
    model = CroquiModel(croqui)
    undo_stack = QUndoStack()
    controller = CroquiController(model, undo_stack)
    servidor = ServidorMCP(despachante=DespachanteQt(), diretorio_sessao=tmp_path)
    registrar_ferramentas_betas(
        servidor=servidor,
        model=model,
        controller=controller,
        extratores=lista_extratores,
    )
    return model, undo_stack, controller, servidor, buscador


def _chamar(servidor: ServidorMCP, nome: str, argumentos: dict[str, Any]) -> dict[str, Any]:
    resp = servidor.processar_mensagem_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": nome, "arguments": argumentos},
        }
    )
    assert resp is not None
    res = resp["result"]
    if res.get("isError"):
        raise ValueError(res["content"][0]["text"])
    return res["structuredContent"]


def test_coletar_betas_conclui_no_long_polling_roteia_entre_setores_e_filtra_ja_coletadas(
    qapp, tmp_path: Path
):
    """
    Valida que aresta_coletar_betas(acao='iniciar'):
    - Ignora vias placeholder ('Sem nome 1')
    - Roteia URLs descobertas para TODAS as vias compatíveis do croqui (mesmo em outros setores)
    - Não grava descartes automáticos em betas_rejeitados nem expõe campos legados de auto-filtro
    - Ignora vias já com candidatos pendentes quando apenas_sem_coleta=True
    """
    model, undo_stack, _, servidor, _ = _montar_croqui_betas(tmp_path)

    status_inicial = _chamar(servidor, "aresta_coletar_betas", {"acao": "status"})
    assert status_inicial["status"] == "ocioso"
    assert status_inicial["total_escaladas_com_nao_scorados"] == 0
    assert "novos_rejeitados_adicionados" not in status_inicial
    assert "auto_filtrados_promovidos" not in status_inicial

    # Inicia coleta apenas para o Setor Savassinha (2 vias reais: Cova dos Leões e Rato Assassino;
    # a 3ª via do setor é 'Sem nome 1' e deve ser ignorada).
    # O vídeo 'duploLapinha1' cita Cova dos Leões E Gota D'água (Setor Túnel), devendo popular as 3 vias!
    res = _chamar(
        servidor,
        "aresta_coletar_betas",
        {
            "acao": "iniciar",
            "alvo_setor": "uid_setor_savassinha",
            "aguardar_segundos": 5.0,
            "tamanho_lote_flush": 1,
        },
    )
    assert res["status"] == "concluido"
    assert res["total_escaladas"] == 2
    assert res["escaladas_processadas"] == 2
    assert res["escaladas_restantes"] == 0
    # Cova dos Leões (2 vídeos YT) + Rato Assassino (1 reel IG) + Gota D'água (1 vídeo YT roteado!) = 4
    assert res["novos_candidatos_adicionados"] == 4
    assert res["total_escaladas_com_nao_scorados"] == 3
    assert res["total_candidatos_nao_scorados"] == 4
    assert "novos_rejeitados_adicionados" not in res
    assert "auto_filtrados_promovidos" not in res
    assert undo_stack.count() >= 1

    raiz = model.obter_croqui_readonly()
    for ent in raiz.curadoria_betas.conteudo.escaladas:
        assert len(ent.betas_rejeitados) == 0

    # Chamar novamente para o mesmo setor com apenas_sem_coleta=True pula as 2 vias já com candidatos
    res_repetido = _chamar(
        servidor,
        "aresta_coletar_betas",
        {
            "acao": "iniciar",
            "alvo_setor": "Setor Savassinha",
            "apenas_sem_coleta": True,
            "aguardar_segundos": 5.0,
        },
    )
    assert res_repetido["status"] == "concluido"
    assert res_repetido["total_escaladas"] == 0
    assert res_repetido["escaladas_processadas"] == 0

    # Filtrar por escaladas_uids específicas com apenas_sem_coleta=False permite re-executar sem duplicar
    res_forcado = _chamar(
        servidor,
        "aresta_coletar_betas",
        {
            "acao": "iniciar",
            "escaladas_uids": ["uid_via_cova01"],
            "apenas_sem_coleta": False,
            "aguardar_segundos": 5.0,
        },
    )
    assert res_forcado["status"] == "concluido"
    assert res_forcado["total_escaladas"] == 1
    assert res_forcado["novos_candidatos_adicionados"] == 0


def test_listar_betas_nao_scorados_paginacao_enriquecimento_e_omissao_rejeitados(
    qapp, tmp_path: Path
):
    """
    Valida que aresta_listar_betas_nao_scorados retorna apenas escaladas com betas_nao_scorados > 0,
    enriquecidas com metadados (indice_curadoria, nome, dificuldade, modalidade, setor, pico, cidade),
    suportando paginação (offset, limite) e omitindo betas_rejeitados.
    """
    model, _, _, servidor, _ = _montar_croqui_betas(tmp_path)
    raiz_raw = getattr(model.obter_croqui_readonly(), "_obj", model.obter_croqui_readonly())

    # Coleta as vias do Setor Savassinha (popula Cova dos Leões, Rato Assassino e roteia Gota D'água)
    _chamar(
        servidor,
        "aresta_coletar_betas",
        {"acao": "iniciar", "alvo_setor": "uid_setor_savassinha", "aguardar_segundos": 5.0},
    )

    # Adiciona uma escalada com apenas beta rejeitado manualmente (0 não scorados) e uma órfã
    cur_boulder = raiz_raw.curadoria_betas.conteudo.escaladas.add(escalada_uid="uid_boulder_04")
    cur_boulder.betas_rejeitados.add(
        url="https://youtube.com/watch?v=rej999",
        titulo="Descartado pelo curador",
        fonte=beta_pb2.FonteMidia.YOUTUBE,
    )
    cur_orfa = raiz_raw.curadoria_betas.conteudo.escaladas.add(escalada_uid="uid_orfa_removida")
    cand_orfa = cur_orfa.betas_nao_scorados.add()
    cand_orfa.midia.url = "https://youtube.com/watch?v=orfa1"

    # Página 1: offset=0, limite=2 -> deve retornar 2 escaladas e tem_mais=True
    pag1 = _chamar(
        servidor,
        "aresta_listar_betas_nao_scorados",
        {"offset": 0, "limite": 2},
    )
    assert pag1["total_escaladas_pendentes"] == 3
    assert pag1["total_candidatos_pendentes"] == 4
    assert pag1["offset"] == 0
    assert pag1["limite"] == 2
    assert pag1["tem_mais"] is True
    assert len(pag1["escaladas"]) == 2

    item0 = pag1["escaladas"][0]
    assert item0["indice_curadoria"] == 0
    assert item0["escalada_uid"] == "uid_via_cova01"
    assert item0["nome"] == "Cova dos Leões"
    assert item0["dificuldade"] == "BR_7B"
    assert item0["modalidade"] == "via_esportiva"
    assert item0["setor_uid"] == "uid_setor_savassinha"
    assert item0["setor_nome"] == "Setor Savassinha"
    assert item0["croqui_nome"] == "Gruta da Lapinha"
    assert item0["cidade"] == "Lagoa Santa"
    assert item0["estado"] == "MG"
    assert "pico_nome" not in item0
    assert "pico_cidade" not in item0
    assert item0["conquistadores"] == ["Emerson", "Gilberto"]
    assert len(item0["betas_nao_scorados"]) == 2
    assert "betas_rejeitados" not in item0

    # Página 2: offset=2, limite=2 -> deve retornar a 3ª escalada (Gota D'água) e tem_mais=False
    pag2 = _chamar(
        servidor,
        "aresta_listar_betas_nao_scorados",
        {"offset": 2, "limite": 2},
    )
    assert pag2["tem_mais"] is False
    assert len(pag2["escaladas"]) == 1
    assert pag2["escaladas"][0]["escalada_uid"] == "uid_via_gota03"
    assert pag2["escaladas"][0]["modalidade"] == "via_movel"
    assert pag2["escaladas"][0]["setor_nome"] == "Setor Túnel"

    # Filtro por alvo_setor na listagem paginada
    pag_setor = _chamar(
        servidor,
        "aresta_listar_betas_nao_scorados",
        {"alvo_setor": "uid_setor_tunel"},
    )
    assert pag_setor["total_escaladas_pendentes"] == 1
    assert pag_setor["escaladas"][0]["escalada_uid"] == "uid_via_gota03"


def test_coleta_em_background_micro_lotes_status_e_cancelamento_preservando_progresso(
    qapp, tmp_path: Path
):
    """
    Valida que uma coleta mais longa retorna status='em_andamento' quando excede aguardar_segundos,
    persiste micro-lotes incrementalmente via DespachanteQt e preserva o progresso parcial ao cancelar.
    """
    evento_liberar_segunda_via = threading.Event()
    primeira_via_concluida = threading.Event()

    class _ExtratorControlado:
        def __init__(self) -> None:
            self.chamadas = 0
            self._lock = threading.Lock()

        def coletar_itens_brutos(
            self,
            nome_escalada: str = "",
            nome_setor: str = "",
            nome_pico: str = "",
            cidade: str = "",
        ) -> list[ItemMidiaColetada]:
            _ = (nome_setor, cidade)
            with self._lock:
                self.chamadas += 1
                num = self.chamadas
            if num == 1:
                primeira_via_concluida.set()
                return [
                    ItemMidiaColetada(
                        url=f"https://youtube.com/watch?v=via_{num}",
                        titulo=f"Beta {nome_escalada} - {nome_pico}",
                        descricao="",
                        fonte=beta_pb2.FonteMidia.YOUTUBE,
                        metadados_intrinsecos=True,
                    )
                ]

            evento_liberar_segunda_via.wait(timeout=2.0)
            return []

    model, _, _, servidor, _ = _montar_croqui_betas(
        tmp_path,
        extratores=[_ExtratorControlado()],
    )

    caixa_inicio: list[dict[str, Any]] = []

    def _iniciar_remoto() -> None:
        res = _chamar(
            servidor,
            "aresta_coletar_betas",
            {
                "acao": "iniciar",
                "aguardar_segundos": 0.05,
                "tamanho_lote_flush": 1,
                "max_workers": 1,
            },
        )
        caixa_inicio.append(res)

    t_req = threading.Thread(target=_iniciar_remoto)
    t_req.start()

    prazo = time.monotonic() + 3.0
    while t_req.is_alive() and time.monotonic() < prazo:
        QCoreApplication.processEvents()
        time.sleep(0.01)
    t_req.join(timeout=1.0)

    assert len(caixa_inicio) == 1
    assert caixa_inicio[0]["status"] == "em_andamento"

    prazo_via1 = time.monotonic() + 3.0
    while not primeira_via_concluida.is_set() and time.monotonic() < prazo_via1:
        QCoreApplication.processEvents()
        time.sleep(0.01)
    for _ in range(10):
        QCoreApplication.processEvents()
        time.sleep(0.01)

    caixa_status: list[dict[str, Any]] = []
    t_status = threading.Thread(
        target=lambda: caixa_status.append(
            _chamar(servidor, "aresta_coletar_betas", {"acao": "status", "aguardar_segundos": 0.02})
        )
    )
    t_status.start()
    while t_status.is_alive():
        QCoreApplication.processEvents()
        time.sleep(0.01)
    assert caixa_status[0]["status"] == "em_andamento"

    caixa_dup: list[dict[str, Any]] = []
    t_dup = threading.Thread(
        target=lambda: caixa_dup.append(
            _chamar(
                servidor, "aresta_coletar_betas", {"acao": "iniciar", "aguardar_segundos": 0.01}
            )
        )
    )
    t_dup.start()
    while t_dup.is_alive():
        QCoreApplication.processEvents()
        time.sleep(0.01)
    assert caixa_dup[0]["status"] == "em_andamento"
    assert caixa_dup[0]["escaladas_processadas"] >= 1
    assert caixa_dup[0]["novos_candidatos_adicionados"] == 1

    caixa_canc: list[dict[str, Any]] = []
    t_canc = threading.Thread(
        target=lambda: caixa_canc.append(
            _chamar(servidor, "aresta_coletar_betas", {"acao": "cancelar"})
        )
    )
    t_canc.start()
    time.sleep(0.02)
    evento_liberar_segunda_via.set()
    while t_canc.is_alive():
        QCoreApplication.processEvents()
        time.sleep(0.01)

    assert caixa_canc[0]["status"] == "cancelado"
    raiz = model.obter_croqui_readonly()
    assert len(raiz.curadoria_betas.conteudo.escaladas) == 1
    assert len(raiz.curadoria_betas.conteudo.escaladas[0].betas_nao_scorados) == 1


def test_validacoes_fail_fast_e_erro_de_extrator_ferramentas_betas(qapp, tmp_path: Path):
    """Valida erros descritivos para parâmetros inválidos e propagação Fail-Fast de exceções dos extratores."""
    _, _, _, servidor, _ = _montar_croqui_betas(tmp_path)

    with pytest.raises(ValueError, match="Ação inválida"):
        _chamar(servidor, "aresta_coletar_betas", {"acao": "invalida"})

    with pytest.raises(ValueError, match="Setor"):
        _chamar(
            servidor,
            "aresta_coletar_betas",
            {"acao": "iniciar", "alvo_setor": "setor_inexistente"},
        )

    with pytest.raises(ValueError, match="Nenhuma escalada encontrada"):
        _chamar(
            servidor,
            "aresta_coletar_betas",
            {"acao": "iniciar", "escaladas_uids": ["uid_inexistente"]},
        )

    with pytest.raises(ValueError, match="offset"):
        _chamar(servidor, "aresta_listar_betas_nao_scorados", {"offset": -1})

    with pytest.raises(ValueError, match="limite"):
        _chamar(servidor, "aresta_listar_betas_nao_scorados", {"limite": 0})

    with pytest.raises(ValueError, match="Setor"):
        _chamar(
            servidor,
            "aresta_listar_betas_nao_scorados",
            {"alvo_setor": "setor_inexistente"},
        )

    class _ExtratorFalho:
        def coletar_itens_brutos(self, **_kwargs: Any) -> list[ItemMidiaColetada]:
            raise RuntimeError("Falha de conexão simulada no extrator")

    _, _, _, srv_erro, _ = _montar_croqui_betas(
        tmp_path / "falho",
        extratores=[_ExtratorFalho()],
    )
    with pytest.raises(ValueError, match="Falha de conexão simulada no extrator"):
        _chamar(
            srv_erro,
            "aresta_coletar_betas",
            {"acao": "iniciar", "aguardar_segundos": 5.0},
        )


def test_aresta_pontuar_betas_promove_e_expoe_cidade_croqui_na_listagem(qapp, tmp_path: Path):
    """
    Valida que aresta_listar_betas_nao_scorados expõe pico_cidade e croqui_nome, e que
    aresta_pontuar_betas promove candidatos via MCP preservando snippets sem reenviar a lista completa.
    """
    model, undo_stack, controller, servidor, _ = _montar_croqui_betas(tmp_path)
    raiz_raw = getattr(model.obter_croqui_readonly(), "_obj", model.obter_croqui_readonly())

    cand = beta_pb2.CandidatoMidiaBeta()
    cand.midia.url = "https://youtube.com/watch?v=EQYAydeVEsY"
    cand.midia.titulo = "Cova dos Leões - Lagoa Santa"
    cand.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
    cand.snippets.append("Cadena clássica em Lagoa Santa.")
    cand_amarelo = beta_pb2.CandidatoMidiaBeta()
    cand_amarelo.midia.url = "https://instagram.com/p/AmareloCova"
    cand_amarelo.midia.titulo = "Foto ambígua Cova dos Leões"
    cand_amarelo.midia.fonte = beta_pb2.FonteMidia.INSTAGRAM
    cand_amarelo.snippets.append("Foto na base da Cova dos Leões.")

    cand_vermelho = beta_pb2.CandidatoMidiaBeta()
    cand_vermelho.midia.url = "https://pt.scribd.com/document/777/PDF"
    cand_vermelho.midia.titulo = "PDF antigo"
    cand_vermelho.midia.fonte = beta_pb2.FonteMidia.OUTRO_UGC

    controller.adicionar_candidatos_nao_scorados(
        "uid_via_cova01", [cand, cand_amarelo, cand_vermelho]
    )

    # Verifica que a descrição da ferramenta explicita os limiares 80 e 30 e a faixa de revisão humana
    desc_pontuar = servidor.ferramentas["aresta_pontuar_betas"].descricao
    assert "80" in desc_pontuar
    assert "30" in desc_pontuar
    assert "revisão humana" in desc_pontuar.lower()

    pag = _chamar(servidor, "aresta_listar_betas_nao_scorados", {"offset": 0, "limite": 10})
    assert pag["escaladas"][0]["cidade"] == "Lagoa Santa"
    assert pag["escaladas"][0]["estado"] == "MG"
    assert pag["escaladas"][0]["croqui_nome"] == "Gruta da Lapinha"

    res_pont = _chamar(
        servidor,
        "aresta_pontuar_betas",
        {
            "escaladas": [
                {
                    "escalada_uid": "uid_via_cova01",
                    "avaliacoes": [
                        {
                            "url": "https://youtube.com/watch?v=EQYAydeVEsY",
                            "llm_confidence_score": 96,
                            "llm_reasoning": "Cadena exata da via Cova dos Leões na Lapinha.",
                        },
                        {
                            "url": "https://instagram.com/p/AmareloCova",
                            "llm_confidence_score": 55,
                            "llm_reasoning": "Foto ambígua na base, requer revisão humana.",
                        },
                        {
                            "url": "https://pt.scribd.com/document/777/PDF",
                            "llm_confidence_score": 15,
                            "llm_reasoning": "Apenas agregador PDF.",
                        },
                    ],
                }
            ]
        },
    )
    assert res_pont["status"] == "ok"
    assert res_pont["escaladas_atualizadas"] == 1
    assert res_pont["candidatos_pontuados"] == 3
    assert res_pont["aprovados_automaticamente"] == 1
    assert res_pont["enviados_revisao_humana"] == 1
    assert res_pont["rejeitados_automaticamente"] == 1
    assert res_pont["total_escaladas_pendentes"] == 0
    assert res_pont["total_candidatos_pendentes"] == 0

    cur = raiz_raw.curadoria_betas.conteudo.escaladas[0]
    esc_cova = raiz_raw.setores_ou_grupos[0].setor.conteudo.escaladas[0]
    assert len(cur.betas_nao_scorados) == 0
    assert [b.url for b in esc_cova.betas] == ["https://youtube.com/watch?v=EQYAydeVEsY"]
    assert len(cur.betas_nao_revisados) == 1
    assert list(cur.betas_nao_revisados[0].snippets) == ["Foto na base da Cova dos Leões."]
    assert cur.betas_nao_revisados[0].resultado_llm.llm_confidence_score == 55
    assert [r.url for r in cur.betas_rejeitados] == ["https://pt.scribd.com/document/777/PDF"]

    # Listagem também serializa betas_nao_revisados quando também há um novo candidato não scorado
    cand2 = beta_pb2.CandidatoMidiaBeta()
    cand2.midia.url = "https://youtube.com/watch?v=novo2"
    cand2.midia.titulo = "Segundo Vídeo"
    cand2.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
    controller.adicionar_candidatos_nao_scorados("uid_via_cova01", [cand2])
    pag_com_nr = _chamar(servidor, "aresta_listar_betas_nao_scorados", {"offset": 0, "limite": 10})
    assert len(pag_com_nr["escaladas"][0]["betas_nao_revisados"]) == 1

    undo_stack.undo()
    undo_stack.undo()
    assert len(cur.betas_nao_scorados) == 3
    assert len(cur.betas_nao_revisados) == 0
    assert len(esc_cova.betas) == 0
    assert len(cur.betas_rejeitados) == 0

    with pytest.raises(ValueError, match="Informe uma lista em 'escaladas'"):
        _chamar(servidor, "aresta_pontuar_betas", {"escaladas": "nao_e_lista"})


def test_aresta_coletar_betas_recrawleia_vias_apenas_com_rejeitados_humanos_usando_query_cidade(
    qapp, tmp_path: Path
):
    """
    Valida que escaladas sem betas aprovados nem candidatos pendentes (mesmo tendo betas_rejeitados
    humanos) SÃO re-crawleadas com apenas_sem_coleta=True, mantendo os vídeos rejeitados bloqueados
    e descobrindo vídeos que citam apenas a cidade ('Lagoa Santa').
    """
    http_yt = ClienteHttpFake()
    http_yt.registrar_json(
        URL_INNERTUBE_SEARCH,
        {
            "contents": [
                {
                    "videoRenderer": {
                        "videoId": "rejCristal1",
                        "title": {"simpleText": "Bloco do Cristal Lagoa Santa Antigo"},
                    }
                },
                {
                    "videoRenderer": {
                        "videoId": "novoCristal2",
                        "title": {"simpleText": "Bloco do Cristal V5 em Lagoa Santa"},
                    }
                },
            ]
        },
    )
    model, _, _, servidor, _ = _montar_croqui_betas(
        tmp_path,
        extratores=[ExtratorYouTube(cliente_http=http_yt, intervalo_minimo_s=0.0)],
    )
    raiz_raw = getattr(model.obter_croqui_readonly(), "_obj", model.obter_croqui_readonly())

    cur = raiz_raw.curadoria_betas.conteudo.escaladas.add(escalada_uid="uid_boulder_04")
    cur.betas_rejeitados.add(
        url="https://www.youtube.com/shorts/rejCristal1",
        titulo="Rejeitado manualmente antes",
        fonte=beta_pb2.FonteMidia.YOUTUBE,
    )

    res = _chamar(
        servidor,
        "aresta_coletar_betas",
        {
            "acao": "iniciar",
            "escaladas_uids": ["uid_boulder_04"],
            "apenas_sem_coleta": True,
            "aguardar_segundos": 5.0,
        },
    )
    assert res["status"] == "concluido"
    assert res["total_escaladas"] == 1
    assert res["novos_candidatos_adicionados"] == 1
    assert [c.midia.url for c in cur.betas_nao_scorados] == [
        "https://youtube.com/watch?v=novoCristal2"
    ]
    assert [r.url for r in cur.betas_rejeitados] == ["https://www.youtube.com/shorts/rejCristal1"]
    # Verifica que ExtratorYouTube disparou as 2 queries separadas (<via> <pico> e <via> <cidade>)
    queries_yt = [(p or {}).get("query") for _, p, _ in http_yt.chamadas_post]
    assert sorted(queries_yt) == [
        "Bloco do Cristal Gruta da Lapinha",
        "Bloco do Cristal Lagoa Santa",
    ]


def test_aresta_adicionar_betas_revisao_e_remover_betas_via_mcp_e_multi_croqui(
    qapp, tmp_path: Path
):
    """
    Valida as ferramentas MCP `aresta_adicionar_betas_revisao` e `aresta_remover_betas`,
    incluindo string JSON, roteamento proxy multi-janela com `id_croqui` e erros fail-fast.
    """
    import json

    from editor.mcp.despachante import DespachanteQt
    from editor.mcp.ferramentas_betas import registrar_ferramentas_betas
    from editor.mcp.servidor import ServidorMCP
    from editor.mcp.sessao import alocar_porta_mcp

    dir_sessao = tmp_path / "sessao_betas_multi"
    model_1, undo_1, ctrl_1, srv_1, _ = _montar_croqui_betas(tmp_path / "c1")
    raiz_1 = getattr(model_1.obter_croqui_readonly(), "_obj", model_1.obter_croqui_readonly())

    itens_json = json.dumps(
        [
            {
                "escalada_uid": "uid_via_cova01",
                "url": "https://youtu.be/beta_manual_01",
                "titulo": "Beta Adicionado via MCP",
                "llm_confidence_score": 91,
                "llm_reasoning": "Vídeo claro da cadena da via.",
            }
        ]
    )
    res_add = _chamar(srv_1, "aresta_adicionar_betas_revisao", {"itens": itens_json})
    assert res_add["status"] == "ok"
    assert res_add["adicionados_nao_revisados"] == 1
    assert res_add["total_escaladas_pendentes"] == 0
    assert len(raiz_1.curadoria_betas.conteudo.escaladas[0].betas_nao_revisados) == 1

    res_add_ns = _chamar(
        srv_1,
        "aresta_adicionar_betas_revisao",
        {
            "itens": [
                {
                    "escalada_uid": "uid_via_cova01",
                    "url": "https://instagram.com/reel/CreelNovo1",
                    "titulo": "Reel Pendente",
                }
            ]
        },
    )
    assert res_add_ns["adicionados_nao_scorados"] == 1
    assert res_add_ns["total_escaladas_pendentes"] == 1
    assert res_add_ns["total_candidatos_pendentes"] == 1

    res_rem = _chamar(
        srv_1,
        "aresta_remover_betas",
        {
            "itens": [
                {
                    "escalada_uid": "uid_via_cova01",
                    "url": "https://youtube.com/watch?v=beta_manual_01",
                }
            ]
        },
    )
    assert res_rem["status"] == "ok"
    assert res_rem["removidos_de_pendentes"] == 1
    assert res_rem["movidos_para_rejeitados"] == 1
    assert [m.url for m in raiz_1.curadoria_betas.conteudo.escaladas[0].betas_rejeitados] == [
        "https://youtube.com/watch?v=beta_manual_01"
    ]

    with pytest.raises(ValueError, match="lista"):
        _chamar(srv_1, "aresta_adicionar_betas_revisao", {"itens": "invalido"})
    with pytest.raises(ValueError, match="lista"):
        _chamar(srv_1, "aresta_remover_betas", {"itens": "invalido"})

    porta_1 = alocar_porta_mcp()
    srv_proxy_1 = ServidorMCP(
        despachante=DespachanteQt(),
        porta_preferencial=porta_1,
        diretorio_sessao=dir_sessao,
    )
    srv_proxy_1.definir_croqui_ativo("croqui_alfa", croqui_aberto=True)
    registrar_ferramentas_betas(srv_proxy_1, model_1, ctrl_1, extratores=[])

    croqui_2 = croqui_pb2.Croqui(uid="uid_croqui_2", id="croqui_beta", nome="Croqui Beta")
    setor_2 = croqui_2.setores_ou_grupos.add().setor.conteudo
    setor_2.uid = "setor_beta"
    esc_2 = setor_2.escaladas.add(uid="esc_beta_01")
    esc_2.via_esportiva.nome = "Via Beta"
    model_2 = CroquiModel(croqui_2)
    ctrl_2 = CroquiController(model_2, undo_1.__class__())
    srv_proxy_2 = ServidorMCP(
        despachante=DespachanteQt(),
        porta_preferencial=porta_1 + 1,
        diretorio_sessao=dir_sessao,
    )
    srv_proxy_2.definir_croqui_ativo("croqui_beta", croqui_aberto=True)
    registrar_ferramentas_betas(srv_proxy_2, model_2, ctrl_2, extratores=[])

    srv_proxy_1.iniciar()
    srv_proxy_2.iniciar()
    try:
        resp_roteada = srv_proxy_1.processar_mensagem_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": 99,
                "method": "tools/call",
                "params": {
                    "name": "aresta_adicionar_betas_revisao",
                    "arguments": {
                        "id_croqui": "croqui_beta",
                        "itens": [
                            {
                                "escalada_uid": "esc_beta_01",
                                "url": "https://youtube.com/watch?v=beta_croqui_2",
                                "titulo": "Beta Croqui 2",
                            }
                        ],
                    },
                },
            }
        )
        assert resp_roteada is not None
        assert resp_roteada["result"]["isError"] is False
        assert resp_roteada["result"]["structuredContent"]["adicionados_nao_scorados"] == 1
        assert (
            len(
                model_2.obter_croqui_readonly()
                .curadoria_betas.conteudo.escaladas[0]
                .betas_nao_scorados
            )
            == 1
        )
    finally:
        srv_proxy_2.parar()
        srv_proxy_1.parar()
