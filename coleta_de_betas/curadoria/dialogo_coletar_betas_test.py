# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import threading
from dataclasses import dataclass, field

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtGui import QUndoStack
from PySide6.QtWidgets import QApplication, QMessageBox

from aresta_api.proto.generated import beta_pb2, croqui_pb2
from coleta_de_betas.curadoria.dialogo_coletar_betas import (
    DialogoColetarBetas,
    WorkerColetaBetas,
    construir_alvos_roteador_do_croqui,
    criar_extratores_padrao,
    extrair_escaladas_do_croqui,
    obter_extrator_embeds_blog,
)
from coleta_de_betas.extratores.blog import ExtratorBlog, ItemMidiaColetada
from coleta_de_betas.extratores.youtube import ExtratorYouTube
from editor.controllers.croqui_controller import CroquiController
from editor.models.croqui_model import CroquiModel


@dataclass
class _ExtratorBrutoFake:
    """Extrator determinístico a nível de URL para testar o roteamento global no Wizard."""

    itens_por_via: dict[str, list[ItemMidiaColetada]] = field(default_factory=dict)
    falhar_em: str | None = None
    evento_bloqueio: threading.Event | None = None
    evento_entrou: threading.Event | None = None
    chamadas: list[tuple[str, str, str, str]] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def coletar_itens_brutos(
        self,
        nome_escalada: str = "",
        nome_setor: str = "",
        nome_pico: str = "",
        cidade: str = "",
    ) -> list[ItemMidiaColetada]:
        with self._lock:
            self.chamadas.append((nome_escalada, nome_setor, nome_pico, cidade))
        if self.evento_entrou is not None:
            self.evento_entrou.set()
        if self.evento_bloqueio is not None:
            self.evento_bloqueio.wait(timeout=2.0)
        if self.falhar_em == nome_escalada:
            raise RuntimeError("Erro de rede simulado")
        return list(self.itens_por_via.get(nome_escalada, []))

    def buscar(
        self,
        nome_escalada: str,
        nome_setor: str = "",
        nome_pico: str = "",
        max_resultados: int = 10,
        cidade: str = "",
        nome_croqui: str = "",
    ) -> list[beta_pb2.CandidatoMidiaBeta]:
        _ = (nome_escalada, nome_setor, nome_pico, max_resultados, cidade, nome_croqui)
        return []


def _criar_croqui_exemplo() -> croqui_pb2.Croqui:
    croqui = croqui_pb2.Croqui(
        uid="croqui_1",
        nome="Serra do Cipó",
        cidade="Santana do Riacho",
    )

    sg_setor = croqui.setores_ou_grupos.add()
    setor1 = sg_setor.setor.conteudo
    setor1.uid = "setor_1"
    setor1.nome = "Salão Principal"
    esc1 = setor1.escaladas.add(uid="esc_1")
    esc1.via_esportiva.nome = "Via do Sol"

    sg_grupo = croqui.setores_ou_grupos.add()
    grupo = sg_grupo.grupo.conteudo
    grupo.uid = "grupo_1"
    grupo.nome = "Grupo Norte"
    subsetor = grupo.setores.add().conteudo
    subsetor.uid = "setor_2"
    subsetor.nome = "Fendas"
    esc2 = subsetor.escaladas.add(uid="esc_2")
    esc2.boulder.nome = "Boulder da Lua"

    return croqui


def test_extrair_escaladas_e_alvos_roteador_do_croqui_lista_setores_grupos_e_ignora_placeholders() -> (
    None
):
    croqui = _criar_croqui_exemplo()
    setor_extra = croqui.setores_ou_grupos[0].setor.conteudo
    esc_ph = setor_extra.escaladas.add(uid="esc_ph")
    esc_ph.via_esportiva.nome = "Sem nome 1"
    setor_extra.escaladas.add(uid="esc_vazia")

    # Rejeição humana isolada NÃO marca ja_possui_coleta=True, mas entra nas chaves conhecidas do roteador
    cur1 = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_1")
    cur1.betas_rejeitados.add(
        url="https://www.youtube.com/watch?v=rej_humano_1",
        titulo="Rejeitado manualmente",
        fonte=beta_pb2.FonteMidia.YOUTUBE,
    )
    # Candidato pendente marca ja_possui_coleta=True
    cur2 = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_2")
    cand2 = cur2.betas_nao_scorados.add()
    cand2.midia.url = "https://instagram.com/reel/pendente2"

    itens = extrair_escaladas_do_croqui(croqui)
    assert len(itens) == 2
    assert itens[0].escalada_uid == "esc_1"
    assert itens[0].nome_escalada == "Via do Sol"
    assert itens[0].nome_setor == "Salão Principal"
    assert itens[0].nome_pico == "Serra do Cipó"
    assert itens[0].cidade == "Santana do Riacho"
    assert itens[0].nome_croqui == "Serra do Cipó"
    assert itens[0].ja_possui_coleta is False

    assert itens[1].escalada_uid == "esc_2"
    assert itens[1].nome_escalada == "Boulder da Lua"
    assert itens[1].nome_setor == "Fendas"
    assert itens[1].ja_possui_coleta is True

    alvos = construir_alvos_roteador_do_croqui(croqui)
    por_uid = {a.escalada_uid: a for a in alvos}
    assert "youtube:rej_humano_1" in por_uid["esc_1"].chaves_conhecidas
    assert "https://instagram.com/reel/pendente2" in por_uid["esc_2"].chaves_conhecidas


def test_dialogo_coletar_betas_roteia_url_entre_vias_do_croqui_sem_gravar_rejeitados_e_suporta_undo(
    qtbot,
) -> None:
    croqui = _criar_croqui_exemplo()
    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)

    extrator = _ExtratorBrutoFake(
        itens_por_via={
            "Via do Sol": [
                ItemMidiaColetada(
                    url="https://www.youtube.com/watch?v=sol123",
                    titulo="Via do Sol na Serra do Cipó",
                    descricao="Cadena completa",
                    fonte=beta_pb2.FonteMidia.YOUTUBE,
                    metadados_intrinsecos=True,
                ),
                ItemMidiaColetada(
                    url="https://www.youtube.com/shorts/duplo99",
                    titulo="Via do Sol e Boulder da Lua - Serra do Cipó",
                    descricao="Dois clássicos em Santana do Riacho",
                    fonte=beta_pb2.FonteMidia.YOUTUBE,
                    metadados_intrinsecos=True,
                ),
                ItemMidiaColetada(
                    url="https://pt.scribd.com/document/111/Croqui",
                    titulo="Via do Sol Serra do Cipó Croqui PDF",
                    descricao="Agregador bloqueado",
                    fonte=beta_pb2.FonteMidia.BLOG,
                ),
                ItemMidiaColetada(
                    url="https://www.youtube.com/watch?v=outro_pico",
                    titulo="Via do Sol em Itatiaia",
                    descricao="Fora do contexto geográfico",
                    fonte=beta_pb2.FonteMidia.YOUTUBE,
                    metadados_intrinsecos=True,
                ),
            ]
        }
    )

    dialogo = DialogoColetarBetas(
        model=model,
        controller=controller,
        extratores=[extrator],
    )
    qtbot.addWidget(dialogo)
    dialogo.show()

    assert dialogo.btn_iniciar.isVisible() is True
    assert dialogo.btn_cancelar.isVisible() is True
    assert dialogo.btn_finalizar.isVisible() is False
    assert len(dialogo.checkboxes_por_uid) == 2

    # Testa Desmarcar Todas e Marcar Todas
    dialogo.btn_desmarcar_todas.click()
    assert all(not cb.isChecked() for cb in dialogo.checkboxes_por_uid.values())
    assert dialogo.executar_coleta_sincrona() == 0

    dialogo.btn_marcar_todas.click()
    assert all(cb.isChecked() for cb in dialogo.checkboxes_por_uid.values())

    # Desmarca esc_2 ("Boulder da Lua") para buscar ativamente APENAS "Via do Sol":
    # o roteador global do croqui ainda deve aproveitar o vídeo duplo para "Boulder da Lua"!
    dialogo.checkboxes_por_uid["esc_2"].setChecked(False)

    total_adicionados = dialogo.executar_coleta_sincrona()
    assert total_adicionados == 3
    assert dialogo.barra_progresso.value() == 1
    assert extrator.chamadas == [
        ("Via do Sol", "Salão Principal", "Serra do Cipó", "Santana do Riacho")
    ]

    cur_por_uid = {c.escalada_uid: c for c in croqui.curadoria_betas.conteudo.escaladas}
    assert set(cur_por_uid) == {"esc_1", "esc_2"}
    assert [c.midia.url for c in cur_por_uid["esc_1"].betas_nao_scorados] == [
        "https://youtube.com/watch?v=sol123",
        "https://youtube.com/shorts/duplo99",
    ]
    assert [c.midia.url for c in cur_por_uid["esc_2"].betas_nao_scorados] == [
        "https://youtube.com/shorts/duplo99",
    ]
    # Nenhum auto-filtrado é gravado em betas_rejeitados
    assert len(cur_por_uid["esc_1"].betas_rejeitados) == 0
    assert len(cur_por_uid["esc_2"].betas_rejeitados) == 0

    assert dialogo.btn_iniciar.isVisible() is False
    assert dialogo.btn_cancelar.isVisible() is False
    assert dialogo.btn_finalizar.isVisible() is True
    assert dialogo.btn_finalizar.text() == "Fechar"

    # Um único Undo reverte toda a sessão de coleta nas duas vias (< 10 vias = 1 lote)
    assert stack.count() == 1
    stack.undo()
    assert len(croqui.curadoria_betas.conteudo.escaladas) == 0


def test_dialogo_coletar_betas_propaga_erro_fail_fast_em_sincrono_e_assincrono(qtbot) -> None:
    croqui = _criar_croqui_exemplo()
    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)

    extrator_falho = _ExtratorBrutoFake(falhar_em="Via do Sol")
    dialogo_sync = DialogoColetarBetas(
        model=model,
        controller=controller,
        extratores=[extrator_falho],
    )
    qtbot.addWidget(dialogo_sync)
    dialogo_sync.show()

    with pytest.raises(RuntimeError, match="Erro de rede simulado"):
        dialogo_sync.executar_coleta_sincrona()
    assert "Erro na coleta" in dialogo_sync.label_progresso.text()
    assert dialogo_sync.btn_finalizar.isVisible() is True
    assert dialogo_sync.btn_finalizar.text() == "Fechar"

    # Também valida propagação de erro na coleta assíncrona paralela (QThread + ThreadPoolExecutor)
    dialogo_async = DialogoColetarBetas(
        model=model,
        controller=controller,
        extratores=[_ExtratorBrutoFake(falhar_em="Boulder da Lua")],
    )
    qtbot.addWidget(dialogo_async)
    dialogo_async.show()
    dialogo_async.btn_iniciar.click()

    qtbot.waitUntil(lambda: dialogo_async.worker_ativo is None, timeout=3000)
    assert "Erro de rede simulado" in dialogo_async.label_progresso.text()
    assert dialogo_async.btn_iniciar.isVisible() is False
    assert dialogo_async.btn_cancelar.isVisible() is False
    assert dialogo_async.btn_finalizar.isVisible() is True


def test_dialogo_coletar_betas_cancelamento_com_confirmacao_customizada_e_padrao(qtbot) -> None:
    croqui = _criar_croqui_exemplo()
    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)

    ev_entrou = threading.Event()
    ev_bloq = threading.Event()
    respostas_confirmacao = [False, True]

    def _confirmar_custom() -> bool:
        resp = respostas_confirmacao.pop(0)
        if resp:
            ev_bloq.set()
        return resp

    dialogo = DialogoColetarBetas(
        model=model,
        controller=controller,
        extratores=[_ExtratorBrutoFake(evento_entrou=ev_entrou, evento_bloqueio=ev_bloq)],
        confirmador_cancelamento=_confirmar_custom,
    )
    qtbot.addWidget(dialogo)
    dialogo.show()

    try:
        dialogo.btn_iniciar.click()
        assert ev_entrou.wait(timeout=2.0)
        assert dialogo.btn_iniciar.isVisible() is False
        assert dialogo.btn_cancelar.isVisible() is True
        assert dialogo.btn_cancelar.text() == "Cancelar Coleta"
        assert dialogo.btn_finalizar.isVisible() is False

        dialogo.btn_cancelar.click()
        assert dialogo.cancelado is False

        dialogo.btn_cancelar.click()
        assert dialogo.cancelado is True
        assert dialogo.executar_coleta_sincrona() == 0
        dialogo.iniciar_coleta_assincrona()
        assert dialogo.worker_ativo is None
    finally:
        ev_bloq.set()

    # Valida também o QMessageBox padrão quando confirmador_cancelamento=None
    ev_entrou_msg = threading.Event()
    ev_bloq_msg = threading.Event()
    dialogo_msg = DialogoColetarBetas(
        model=model,
        controller=controller,
        extratores=[_ExtratorBrutoFake(evento_entrou=ev_entrou_msg, evento_bloqueio=ev_bloq_msg)],
    )
    qtbot.addWidget(dialogo_msg)
    dialogo_msg.show()

    def _aceitar_messagebox() -> None:
        widget_modal = QApplication.activeModalWidget()
        if isinstance(widget_modal, QMessageBox):
            btn_sim = widget_modal.button(QMessageBox.StandardButton.Yes)
            if btn_sim is not None:
                btn_sim.click()

    try:
        dialogo_msg.btn_iniciar.click()
        assert ev_entrou_msg.wait(timeout=2.0)
        QTimer.singleShot(20, _aceitar_messagebox)
        dialogo_msg.btn_cancelar.click()
        assert dialogo_msg.cancelado is True
    finally:
        ev_bloq_msg.set()

    # Cancelamento quando o worker já concluiu mas a gravação final aguarda o fim de um salvamento
    from PySide6.QtWidgets import QMainWindow

    from editor.views.gerenciador_tarefas_background import GerenciadorTarefasBackground

    janela_dona = QMainWindow()
    qtbot.addWidget(janela_dona)
    ger_salvando = GerenciadorTarefasBackground(
        janela_dona=janela_dona,
        esta_salvando=lambda: True,
    )
    dialogo_pendente = DialogoColetarBetas(
        model=model,
        controller=controller,
        extratores=[_ExtratorBrutoFake()],
        confirmador_cancelamento=lambda: True,
        gerenciador_bg=ger_salvando,
    )
    qtbot.addWidget(dialogo_pendente)
    dialogo_pendente.show()
    dialogo_pendente.btn_iniciar.click()
    qtbot.waitUntil(lambda: dialogo_pendente.worker_ativo is None, timeout=3000)
    dialogo_pendente.btn_cancelar.click()
    assert dialogo_pendente.cancelado is True


def test_dialogo_coletar_betas_executa_em_background_via_qthread_e_permite_cancelar(qtbot) -> None:
    croqui = _criar_croqui_exemplo()
    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)

    extrator = _ExtratorBrutoFake(
        itens_por_via={
            "Via do Sol": [
                ItemMidiaColetada(
                    url="https://www.youtube.com/watch?v=sol_bg",
                    titulo="Via do Sol Serra do Cipó",
                    descricao="Vídeo background",
                    fonte=beta_pb2.FonteMidia.YOUTUBE,
                    metadados_intrinsecos=True,
                )
            ],
            "Boulder da Lua": [
                ItemMidiaColetada(
                    url="https://blog.com/boulder-lua-bg",
                    titulo="Boulder da Lua Santana do Riacho",
                    descricao="Post background",
                    fonte=beta_pb2.FonteMidia.BLOG,
                )
            ],
        }
    )

    dialogo = DialogoColetarBetas(
        model=model,
        controller=controller,
        extratores=[extrator],
    )
    qtbot.addWidget(dialogo)
    dialogo.show()

    dialogo.btn_iniciar.click()
    assert isinstance(dialogo.worker_ativo, WorkerColetaBetas)
    # Chamada reentrante enquanto o worker está rodando é ignorada com segurança
    dialogo.iniciar_coleta_assincrona()

    qtbot.waitUntil(
        lambda: (
            dialogo.worker_ativo is None and len(croqui.curadoria_betas.conteudo.escaladas) == 2
        ),
        timeout=3000,
    )
    assert dialogo.barra_progresso.value() == 2
    assert "2 novo(s) candidato(s)" in dialogo.label_progresso.text()
    assert dialogo.btn_finalizar.isVisible() is True
    assert dialogo.btn_iniciar.isVisible() is False
    assert dialogo.btn_cancelar.isVisible() is False
    assert stack.count() == 1

    dialogo.btn_finalizar.click()
    assert dialogo.result() == DialogoColetarBetas.DialogCode.Accepted

    # Cancelamento cooperativo real durante QThread em andamento pelo botão Cancelar preservando parciais
    ev_via1_retornou = threading.Event()
    ev_entrou = threading.Event()
    ev_bloq = threading.Event()

    class _ExtratorParcialLento:
        def coletar_itens_brutos(
            self,
            nome_escalada: str = "",
            nome_setor: str = "",
            nome_pico: str = "",
            cidade: str = "",
        ) -> list[ItemMidiaColetada]:
            _ = (nome_setor, nome_pico, cidade)
            if nome_escalada == "Via do Sol":
                ev_via1_retornou.set()
                return list(extrator.itens_por_via["Via do Sol"])
            ev_via1_retornou.wait(timeout=2.0)
            ev_entrou.set()
            ev_bloq.wait(timeout=2.0)
            return []

        def buscar(self, *args, **kwargs):
            return []

    croqui_lento = _criar_croqui_exemplo()
    model_lento = CroquiModel(croqui_lento)
    dialogo_canc = DialogoColetarBetas(
        model=model_lento,
        controller=CroquiController(model_lento, QUndoStack()),
        extratores=[_ExtratorParcialLento()],
        confirmador_cancelamento=lambda: ev_bloq.set() or True,
    )
    qtbot.addWidget(dialogo_canc)
    dialogo_canc.show()
    dialogo_canc.btn_iniciar.click()
    qtbot.waitUntil(lambda: dialogo_canc.barra_progresso.value() >= 1, timeout=2000)
    assert ev_entrou.wait(timeout=2.0)
    dialogo_canc.btn_cancelar.click()
    qtbot.waitUntil(lambda: dialogo_canc.worker_ativo is None, timeout=3000)
    assert dialogo_canc.cancelado is True
    assert len(croqui_lento.curadoria_betas.conteudo.escaladas) == 1

    # Testa cancelamento cooperativo diretamente no WorkerColetaBetas (sequencial e paralelo)
    escaladas = extrair_escaladas_do_croqui(_criar_croqui_exemplo())
    worker_cancel_seq = WorkerColetaBetas(
        escaladas=escaladas,
        extratores=[extrator],
        max_workers=1,
    )
    worker_cancel_seq.progresso_alterado.connect(
        lambda idx, _total, _nome: worker_cancel_seq.solicitar_cancelamento() if idx == 1 else None
    )
    resultados_finais: list = []
    worker_cancel_seq.concluido.connect(
        lambda lote, cancelado: resultados_finais.append((lote, cancelado))
    )
    worker_cancel_seq.run()
    assert len(resultados_finais) == 1
    lote_parcial, flag_cancelado = resultados_finais[0]
    assert flag_cancelado is True
    assert worker_cancel_seq.foi_cancelado() is True
    assert len(lote_parcial) == 1
    assert lote_parcial[0][0] == "esc_1"

    # Cancelamento no caminho paralelo (max_workers=2, 3 escaladas)
    croqui_3 = _criar_croqui_exemplo()
    esc3 = croqui_3.setores_ou_grupos[0].setor.conteudo.escaladas.add(uid="esc_3")
    esc3.via_esportiva.nome = "Aresta Norte"
    worker_cancel_par = WorkerColetaBetas(
        escaladas=extrair_escaladas_do_croqui(croqui_3),
        extratores=[extrator],
        max_workers=2,
    )
    worker_cancel_par.progresso_alterado.connect(
        lambda idx, _t, _n: worker_cancel_par.solicitar_cancelamento() if idx == 1 else None
    )
    res_par: list = []
    worker_cancel_par.concluido.connect(lambda lote, canc: res_par.append((lote, canc)))
    worker_cancel_par.run()
    assert res_par[0][1] is True


def test_dialogo_coletar_betas_recrawleia_vias_apenas_com_rejeitados_e_pula_vias_com_pendentes(
    qtbot,
) -> None:
    croqui = _criar_croqui_exemplo()
    # esc_1 possui apenas rejeição humana (0 betas aprovados e 0 candidatos pendentes):
    # DEVE ser re-crawleada com chk_apenas_sem_coleta=True, mas mantendo o vídeo rejeitado bloqueado!
    cur1 = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_1")
    cur1.betas_rejeitados.add(
        url="https://www.youtube.com/watch?v=rej_antigo",
        titulo="Vídeo rejeitado pelo curador",
        fonte=beta_pb2.FonteMidia.YOUTUBE,
    )
    # esc_2 já possui beta aprovado em Escalada.betas -> ja_possui_coleta=True
    esc2 = croqui.setores_ou_grupos[1].grupo.conteudo.setores[0].conteudo.escaladas[0]
    esc2.betas.add(
        url="https://www.youtube.com/watch?v=aprovado_lua",
        titulo="Boulder da Lua Oficial",
        fonte=beta_pb2.FonteMidia.YOUTUBE,
    )

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)

    extrator = _ExtratorBrutoFake(
        itens_por_via={
            "Via do Sol": [
                # Variante /shorts/ do mesmo ID rejeitado manualmente -> deve ser bloqueada!
                ItemMidiaColetada(
                    url="https://www.youtube.com/shorts/rej_antigo",
                    titulo="Via do Sol Serra do Cipó Antigo",
                    descricao="",
                    fonte=beta_pb2.FonteMidia.YOUTUBE,
                    metadados_intrinsecos=True,
                ),
                # Vídeo novo legítimo -> deve entrar em betas_nao_scorados!
                ItemMidiaColetada(
                    url="https://www.youtube.com/watch?v=novo_sol",
                    titulo="Via do Sol Santana do Riacho",
                    descricao="",
                    fonte=beta_pb2.FonteMidia.YOUTUBE,
                    metadados_intrinsecos=True,
                ),
            ]
        }
    )

    dialogo = DialogoColetarBetas(
        model=model,
        controller=controller,
        extratores=[extrator],
    )
    qtbot.addWidget(dialogo)
    dialogo.show()

    dialogo.chk_apenas_sem_coleta.setChecked(True)
    adicionados = dialogo.executar_coleta_sincrona()
    assert adicionados == 1
    assert extrator.chamadas == [
        ("Via do Sol", "Salão Principal", "Serra do Cipó", "Santana do Riacho")
    ]
    assert [c.midia.url for c in cur1.betas_nao_scorados] == [
        "https://youtube.com/watch?v=novo_sol"
    ]
    assert [r.url for r in cur1.betas_rejeitados] == ["https://www.youtube.com/watch?v=rej_antigo"]

    # Agora tanto esc_1 (com candidato pendente) quanto esc_2 (com beta aprovado) têm coleta:
    # com chk_apenas_sem_coleta=True, finaliza imediatamente em modo síncrono e assíncrono
    dialogo2 = DialogoColetarBetas(model=model, controller=controller, extratores=[extrator])
    qtbot.addWidget(dialogo2)
    dialogo2.show()
    dialogo2.chk_apenas_sem_coleta.setChecked(True)
    assert dialogo2.executar_coleta_sincrona() == 0
    assert dialogo2.btn_finalizar.isVisible() is True

    dialogo2b = DialogoColetarBetas(model=model, controller=controller, extratores=[extrator])
    qtbot.addWidget(dialogo2b)
    dialogo2b.show()
    dialogo2b.chk_apenas_sem_coleta.setChecked(True)
    dialogo2b.btn_iniciar.click()
    assert dialogo2b.btn_finalizar.isVisible() is True

    # E quando chk_apenas_sem_coleta está desmarcado, volta a buscar na rede
    dialogo3 = DialogoColetarBetas(model=model, controller=controller, extratores=[extrator])
    qtbot.addWidget(dialogo3)
    dialogo3.checkboxes_por_uid["esc_2"].setChecked(False)
    dialogo3.chk_apenas_sem_coleta.setChecked(False)
    extrator.chamadas.clear()
    assert dialogo3.executar_coleta_sincrona() == 0
    assert extrator.chamadas == [
        ("Via do Sol", "Salão Principal", "Serra do Cipó", "Santana do Riacho")
    ]


def test_criar_extratores_padrao_extrator_embeds_e_protocolo_buscar_customizado() -> None:
    extratores = criar_extratores_padrao()
    assert len(extratores) == 2
    assert isinstance(extratores[0], ExtratorYouTube)
    assert isinstance(extratores[1], ExtratorBlog)
    assert obter_extrator_embeds_blog(extratores) is not None
    assert obter_extrator_embeds_blog([]) is None

    class _ExtratorProtocoloSimples:
        def buscar(
            self,
            nome_escalada: str,
            nome_setor: str = "",
            nome_pico: str = "",
            max_resultados: int = 10,
        ) -> list[beta_pb2.CandidatoMidiaBeta]:
            _ = (nome_setor, max_resultados)
            cand = beta_pb2.CandidatoMidiaBeta()
            cand.midia.url = "https://youtube.com/watch?v=simples1"
            cand.midia.titulo = f"{nome_escalada} {nome_pico}"
            cand.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
            return [cand]

    croqui = _criar_croqui_exemplo()
    worker_simples = WorkerColetaBetas(
        escaladas=[extrair_escaladas_do_croqui(croqui)[0]],
        extratores=[_ExtratorProtocoloSimples()],
        max_workers=1,
    )
    lotes: list = []
    worker_simples.concluido.connect(lambda lote, _canc: lotes.append(lote))
    worker_simples.run()
    assert len(lotes[0]) == 1

    worker_cancel_inicial = WorkerColetaBetas(
        escaladas=extrair_escaladas_do_croqui(croqui),
        extratores=[_ExtratorProtocoloSimples()],
    )
    worker_cancel_inicial.solicitar_cancelamento()
    worker_cancel_inicial.run()


def test_dialogo_coletar_betas_janela_top_level_lotes_10_vias_pilula_salvamento_e_exclusao_concorrente(
    qtbot, tmp_path
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMainWindow

    from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake
    from editor.views.gerenciador_tarefas_background import GerenciadorTarefasBackground

    croqui = croqui_pb2.Croqui(uid="crq_lotes", nome="Cipó Grande", cidade="Santana do Riacho")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "set_lotes"
    setor.nome = "Principal"

    nomes_distintos = [
        "Aresta Alfa",
        "Diedro Bravo",
        "Fenda Charlie",
        "Chaminé Delta",
        "Teto Eco",
        "Placa Foxtrot",
        "Laca Golf",
        " Reglete Hotel",
        "Batente Índia",
        "Crista Juliete",
        "Pilar Kilo",
        " Agulha Lima",
    ]
    itens_por_via: dict[str, list[ItemMidiaColetada]] = {}
    for idx, nome_bruto in enumerate(nomes_distintos, start=1):
        nome_via = nome_bruto.strip()
        esc = setor.escaladas.add(uid=f"uid_lote_{idx}")
        esc.via_esportiva.nome = nome_via
        itens_por_via[nome_via] = [
            ItemMidiaColetada(
                url=f"https://www.youtube.com/watch?v=vid_lote_{idx}",
                titulo=f"{nome_via} Santana do Riacho",
                descricao="Beta oficial",
                fonte=beta_pb2.FonteMidia.YOUTUBE,
                metadados_intrinsecos=True,
            )
        ]

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)

    janela_dona = QMainWindow()
    qtbot.addWidget(janela_dona)
    janela_dona.show()

    salvando = [True]
    toasts: list[str] = []
    gerenciador = GerenciadorTarefasBackground(
        janela_dona=janela_dona,
        esta_salvando=lambda: salvando[0],
        ao_notificar=toasts.append,
    )
    adaptador_fake = AdaptadorPlataformaFake(tmp_path)

    dialogo, nova = gerenciador.abrir_ou_focar_tarefa(
        chave="coleta_betas",
        fabrica_janela=lambda: DialogoColetarBetas(
            model=model,
            controller=controller,
            extratores=[_ExtratorBrutoFake(itens_por_via=itens_por_via)],
            gerenciador_bg=gerenciador,
            adaptador_plataforma=adaptador_fake,
        ),
        texto_pilula_inicial="🗂️ Coletar Betas (seleção)",
        estado_inicial="selecao",
    )
    assert nova is True
    assert isinstance(dialogo, DialogoColetarBetas)
    assert dialogo.parentWidget() is None
    assert bool(dialogo.windowFlags() & Qt.WindowType.Window)
    assert "[Cipó Grande]" in dialogo.windowTitle()
    assert "Cipó Grande" in dialogo.faixa_vinculo.label_contexto.text()
    assert dialogo.faixa_vinculo.btn_focar_editor is not None
    dialogo.faixa_vinculo.btn_focar_editor.click()
    assert len(adaptador_fake.icones_aplicados) >= 1

    # Enquanto está em "pronto" (seleção), adicionar escalada e renomear croqui sincroniza os checkboxes
    dialogo.checkboxes_por_uid["uid_lote_1"].setChecked(False)
    nova_esc = croqui_pb2.Escalada(uid="uid_lote_13")
    nova_esc.via_esportiva.nome = " Diedro Mike".strip()
    itens_por_via["Diedro Mike"] = [
        ItemMidiaColetada(
            url="https://www.youtube.com/watch?v=vid_lote_13",
            titulo="Diedro Mike Santana do Riacho",
            descricao="Beta 13",
            fonte=beta_pb2.FonteMidia.YOUTUBE,
            metadados_intrinsecos=True,
        )
    ]
    controller.adicionar_repeated(setor, "escaladas", len(setor.escaladas), nova_esc)
    controller.alterar_campo(croqui, "nome", "Cipó Renomeado")
    QApplication.processEvents()

    assert "uid_lote_13" in dialogo.checkboxes_por_uid
    assert dialogo.checkboxes_por_uid["uid_lote_13"].isChecked() is True
    assert dialogo.checkboxes_por_uid["uid_lote_1"].isChecked() is False
    assert "[Cipó Renomeado]" in dialogo.windowTitle()

    # Remarca uid_lote_1 (total = 13 vias: 1 lote de 10 + 1 lote residual de 3)
    dialogo.checkboxes_por_uid["uid_lote_1"].setChecked(True)
    # Remove uid_lote_12 durante/antes da aplicação para garantir que UIDs excluídos sejam ignorados sem erro
    dialogo.btn_iniciar.click()
    controller.remover_repeated(setor, "escaladas", 11)

    qtbot.waitUntil(lambda: dialogo.worker_ativo is None, timeout=4000)

    # Como salvando[0] == True, os lotes ficaram retidos na fila até o salvamento terminar!
    assert len(croqui.curadoria_betas.conteudo.escaladas) == 0

    salvando[0] = False
    gerenciador.drenar_mutacoes_pendentes()

    # 12 vias vivas receberam candidatos em 2 grupos de Undo (lote de 10 + lote final), +1 comando de adicionar/renomear/remover
    cur_uids = {e.escalada_uid for e in croqui.curadoria_betas.conteudo.escaladas}
    assert "uid_lote_12" not in cur_uids
    assert len(cur_uids) == 12
    assert any("12 novo(s)" in t for t in toasts)

    # A pílula permanece visível em estado concluído até clicar em "Fechar"
    pilula = gerenciador.obter_pilula_tarefa("coleta_betas")
    assert pilula is not None
    assert "✅" in pilula.text()
    dialogo.btn_finalizar.click()
    assert gerenciador.obter_pilula_tarefa("coleta_betas") is None
    # Chamar encerrar_cooperativamente em janela já fechada é idempotente
    dialogo.encerrar_cooperativamente()

    # Verifica emissão de lote_pronto por micro-lote na execução síncrona (tamanho_lote_flush=1)
    croqui_micro = _criar_croqui_exemplo()
    model_micro = CroquiModel(croqui_micro)
    stack_micro = QUndoStack()
    ctrl_micro = CroquiController(model_micro, stack_micro)
    dlg_micro = DialogoColetarBetas(
        model=model_micro,
        controller=ctrl_micro,
        extratores=[
            _ExtratorBrutoFake(
                itens_por_via={
                    "Via do Sol": [
                        ItemMidiaColetada(
                            url="https://www.youtube.com/watch?v=sol_m1",
                            titulo="Via do Sol Serra do Cipó",
                            descricao="",
                            fonte=beta_pb2.FonteMidia.YOUTUBE,
                            metadados_intrinsecos=True,
                        )
                    ],
                    "Boulder da Lua": [
                        ItemMidiaColetada(
                            url="https://www.youtube.com/watch?v=lua_m2",
                            titulo="Boulder da Lua Santana do Riacho",
                            descricao="",
                            fonte=beta_pb2.FonteMidia.YOUTUBE,
                            metadados_intrinsecos=True,
                        )
                    ],
                }
            )
        ],
        tamanho_lote_flush=1,
    )
    assert dlg_micro.executar_coleta_sincrona() == 2
    assert stack_micro.count() == 2


def test_dialogo_coletar_betas_close_event_em_execucao_erro_pilula_e_encerramento_cooperativo(
    qtbot,
) -> None:
    from PySide6.QtWidgets import QMainWindow

    from editor.views.gerenciador_tarefas_background import GerenciadorTarefasBackground

    janela_dona = QMainWindow()
    qtbot.addWidget(janela_dona)
    toasts: list[str] = []
    gerenciador = GerenciadorTarefasBackground(janela_dona=janela_dona, ao_notificar=toasts.append)

    # 1. Erro na coleta com gerenciador_bg marca pílula como erro e dispara Toast
    croqui_err = _criar_croqui_exemplo()
    model_err = CroquiModel(croqui_err)
    ctrl_err = CroquiController(model_err, QUndoStack())
    dlg_err, _ = gerenciador.abrir_ou_focar_tarefa(
        "coleta_betas",
        lambda: DialogoColetarBetas(
            model=model_err,
            controller=ctrl_err,
            extratores=[_ExtratorBrutoFake(falhar_em="Via do Sol")],
            gerenciador_bg=gerenciador,
        ),
        "🗂️ Coletar Betas",
        "selecao",
    )
    assert isinstance(dlg_err, DialogoColetarBetas)
    dlg_err.btn_iniciar.click()
    qtbot.waitUntil(lambda: dlg_err.worker_ativo is None, timeout=3000)
    pilula_err = gerenciador.obter_pilula_tarefa("coleta_betas")
    assert pilula_err is not None
    assert "⚠️" in pilula_err.text()
    assert any("Falha na coleta" in t for t in toasts)
    dlg_err.btn_finalizar.click()
    assert gerenciador.obter_pilula_tarefa("coleta_betas") is None

    # 2. Caso sem alvos de rede com gerenciador_bg também atualiza pílula e dispara Toast
    croqui_vazio = _criar_croqui_exemplo()
    for sg in croqui_vazio.setores_ou_grupos:
        setores = (
            [sg.setor.conteudo]
            if sg.HasField("setor")
            else [a.conteudo for a in sg.grupo.conteudo.setores]
        )
        for s in setores:
            for e in s.escaladas:
                e.betas.add(
                    url="https://youtube.com/watch?v=ja1", fonte=beta_pb2.FonteMidia.YOUTUBE
                )
    model_vz = CroquiModel(croqui_vazio)
    ctrl_vz = CroquiController(model_vz, QUndoStack())
    dlg_vz, _ = gerenciador.abrir_ou_focar_tarefa(
        "coleta_betas",
        lambda: DialogoColetarBetas(
            model=model_vz,
            controller=ctrl_vz,
            extratores=[],
            gerenciador_bg=gerenciador,
        ),
        "🗂️ Coletar Betas",
        "selecao",
    )
    assert isinstance(dlg_vz, DialogoColetarBetas)
    dlg_vz.chk_apenas_sem_coleta.setChecked(True)
    dlg_vz.btn_iniciar.click()
    pilula_vz = gerenciador.obter_pilula_tarefa("coleta_betas")
    assert pilula_vz is not None
    assert "✅" in pilula_vz.text()
    dlg_vz.close()
    assert gerenciador.obter_pilula_tarefa("coleta_betas") is None

    # 3. closeEvent com worker em andamento: recusar mantém aberto; confirmar fecha; encerrar_cooperativamente não pergunta
    ev_entrou = threading.Event()
    ev_bloq = threading.Event()
    respostas = [False, True]
    croqui_close = _criar_croqui_exemplo()
    dlg_close, _ = gerenciador.abrir_ou_focar_tarefa(
        "coleta_betas",
        lambda: DialogoColetarBetas(
            model=CroquiModel(croqui_close),
            controller=CroquiController(CroquiModel(croqui_close), QUndoStack()),
            extratores=[_ExtratorBrutoFake(evento_entrou=ev_entrou, evento_bloqueio=ev_bloq)],
            confirmador_cancelamento=lambda: (
                (ev_bloq.set() or True) if respostas[0] else respostas.pop(0)
            ),
            gerenciador_bg=gerenciador,
        ),
        "🗂️ Coletar Betas",
        "selecao",
    )
    assert isinstance(dlg_close, DialogoColetarBetas)
    dlg_close.btn_iniciar.click()
    assert ev_entrou.wait(timeout=2.0)

    # Recusa o fechamento no X -> janela permanece visível e pílula viva
    dlg_close.close()
    assert dlg_close.isVisible() is True
    assert gerenciador.obter_pilula_tarefa("coleta_betas") is not None

    # Agora aceita o fechamento -> cancela worker, fecha e limpa pílula
    dlg_close.close()
    assert gerenciador.obter_pilula_tarefa("coleta_betas") is None

    # E encerrar_cooperativamente fecha sem invocar confirmador
    ev_entrou2 = threading.Event()
    ev_bloq2 = threading.Event()
    chamou_confirmador: list[int] = []
    dlg_coop = DialogoColetarBetas(
        model=CroquiModel(_criar_croqui_exemplo()),
        controller=CroquiController(CroquiModel(_criar_croqui_exemplo()), QUndoStack()),
        extratores=[_ExtratorBrutoFake(evento_entrou=ev_entrou2, evento_bloqueio=ev_bloq2)],
        confirmador_cancelamento=lambda: chamou_confirmador.append(1) or False,
    )
    dlg_coop.show()
    dlg_coop.btn_iniciar.click()
    assert ev_entrou2.wait(timeout=2.0)
    ev_bloq2.set()
    dlg_coop.encerrar_cooperativamente()
    assert chamou_confirmador == []
    assert dlg_coop.isVisible() is False


def test_dialogo_coletar_betas_cancelar_com_rede_lenta_e_destruir_nao_emite_erro_qthread(
    qtbot,
) -> None:
    import time

    import shiboken6
    from PySide6.QtCore import qInstallMessageHandler

    mensagens_qt: list[str] = []

    def _capturar_msg(_tipo, _ctx, msg: str) -> None:
        mensagens_qt.append(msg)

    ev_entrou = threading.Event()
    ev_liberar_rede = threading.Event()
    croqui = _criar_croqui_exemplo()
    model = CroquiModel(croqui)
    ctrl = CroquiController(model, QUndoStack())

    anterior = qInstallMessageHandler(_capturar_msg)
    try:
        dlg = DialogoColetarBetas(
            model=model,
            controller=ctrl,
            extratores=[
                _ExtratorBrutoFake(evento_entrou=ev_entrou, evento_bloqueio=ev_liberar_rede)
            ],
            confirmador_cancelamento=lambda: True,
        )
        dlg.show()
        dlg.btn_iniciar.click()
        assert ev_entrou.wait(timeout=2.0)

        # Cancela e destrói a janela ANTES da requisição HTTP lenta terminar (simulando fechar o app)
        t0 = time.monotonic()
        dlg.btn_cancelar.click()
        decorrido = time.monotonic() - t0
        assert decorrido < 0.8

        shiboken6.delete(dlg)
        QApplication.processEvents()

        assert not any("QThread: Destroyed while thread" in m for m in mensagens_qt), mensagens_qt
        ev_liberar_rede.set()
        QApplication.processEvents()
        assert len(croqui.curadoria_betas.conteudo.escaladas) == 0
    finally:
        ev_liberar_rede.set()
        qInstallMessageHandler(anterior)
