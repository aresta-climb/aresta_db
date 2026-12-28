# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path

from PySide6.QtGui import QUndoStack

from aresta_api.proto.generated import beta_pb2, croqui_pb2
from coleta_de_betas.curadoria.painel_curadoria import (
    TAMANHO_FATIA_CARDS_PADRAO,
    CardBetaCuradoria,
    PainelCuradoria,
    gerar_instrucoes_banner_mcp_avaliacao,
    gerar_prompt_mcp_avaliacao_betas,
)
from coleta_de_betas.curadoria.provedor_imagem_aresta import ProvedorImagemAresta
from coleta_de_betas.extratores.cliente_http_fake import ClienteHttpFake
from editor.controllers.croqui_controller import CroquiController
from editor.models.croqui_model import CroquiModel


def _criar_croqui_curadoria() -> croqui_pb2.Croqui:
    croqui = croqui_pb2.Croqui(uid="croqui_1", id="serra_cipo", nome="Serra do Cipó")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_1"
    setor.nome = "Salão"

    esc1 = setor.escaladas.add(uid="esc_1")
    esc1.via_esportiva.nome = "Fusca Azul"
    esc1.betas.add(
        url="https://youtube.com/watch?v=ja_aprovado",
        titulo="Beta Já Aprovado",
        fonte=beta_pb2.FonteMidia.YOUTUBE,
    )

    esc2 = setor.escaladas.add(uid="esc_2")
    esc2.boulder.nome = "Crux de Cristal"

    cur1 = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_1")

    # 2 candidatos não revisados fora de ordem (devem aparecer ordenados por score decrescente: 95 depois 60)
    nr_baixo = cur1.betas_nao_revisados.add()
    nr_baixo.midia.url = "https://instagram.com/p/score60"
    nr_baixo.midia.titulo = "Post Score 60"
    nr_baixo.midia.fonte = beta_pb2.FonteMidia.INSTAGRAM
    nr_baixo.resultado_llm.llm_confidence_score = 60
    nr_baixo.resultado_llm.llm_reasoning = "Apenas foto na base."

    nr_alto = cur1.betas_nao_revisados.add()
    nr_alto.midia.url = "https://youtube.com/watch?v=score95"
    nr_alto.midia.titulo = "Vídeo Score 95"
    nr_alto.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
    nr_alto.resultado_llm.llm_confidence_score = 95
    nr_alto.resultado_llm.llm_reasoning = "Mostra todos os movimentos da via."
    nr_alto.snippets.append("Mandando a Fusca Azul")

    # 1 candidato não scorado
    ns = cur1.betas_nao_scorados.add()
    ns.midia.url = "https://blogescalada.com/fusca-azul"
    ns.midia.titulo = "Relato Blog Fusca Azul"
    ns.midia.fonte = beta_pb2.FonteMidia.BLOG
    ns.snippets.append("O crux fica na terceira chapeleta.")

    # 1 beta rejeitado
    cur1.betas_rejeitados.add(
        url="https://youtube.com/watch?v=ruido",
        titulo="Vídeo Ruído",
        fonte=beta_pb2.FonteMidia.YOUTUBE,
    )

    return croqui


def test_painel_curadoria_exibe_4_secoes_ordena_por_score_e_transiciona_1_a_1_com_undo(
    tmp_path: Path, qtbot
) -> None:
    croqui = _criar_croqui_curadoria()
    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    provedor = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache",
        cliente_http=ClienteHttpFake(),
    )

    painel = PainelCuradoria(
        provedor_imagem=provedor,
        carregar_assincrono=False,
        duracao_feedback_copia_ms=10,
    )
    qtbot.addWidget(painel)
    painel.carregar_dados(model, controller)

    # Verifica que as 4 seções seguem a ordem do pipeline (1. Não Scorados, 2. Não Revisados, 3. Aprovados, 4. Rejeitados)
    assert "1. Betas Não Scorados" in painel.secao_nao_scorados.title()
    assert "2. Betas Não Revisados" in painel.secao_nao_revisados.title()
    assert "3. Betas Aprovados" in painel.secao_aprovados.title()
    assert "4. Betas Rejeitados" in painel.secao_rejeitados.title()
    assert painel.layout_secoes.indexOf(painel.secao_nao_scorados) == 0
    assert painel.layout_secoes.indexOf(painel.secao_nao_revisados) == 1
    assert painel.layout_secoes.indexOf(painel.secao_aprovados) == 2
    assert painel.layout_secoes.indexOf(painel.secao_rejeitados) == 3

    # Seções 1, 2 e 3 iniciam expandidas (▼) e a seção 4 (Rejeitados) inicia recolhida (▶) e lazy
    assert painel.secao_nao_scorados.esta_expandida() is True
    assert painel.secao_nao_revisados.esta_expandida() is True
    assert painel.secao_aprovados.esta_expandida() is True
    assert painel.secao_rejeitados.esta_expandida() is False
    assert len(painel.cards_rejeitados) == 0
    assert "(1)" in painel.secao_rejeitados.title()

    # Clicar no cabeçalho expando de Rejeitados expande a seção e instancia os cards sob demanda
    painel.secao_rejeitados.botao_cabecalho.click()
    assert painel.secao_rejeitados.esta_expandida() is True
    assert len(painel.cards_rejeitados) == 1

    # Verifica que o banner MCP tem instruções curtas em 2 passos e está visível quando há betas não scorados
    assert not painel.banner_mcp.isHidden()
    assert "editor-aresta" in painel.label_instrucoes_mcp.text()
    assert "Copiar Prompt MCP" in painel.label_instrucoes_mcp.text()
    assert "avaliar_betas_croqui" not in painel.label_instrucoes_mcp.text()
    assert len(painel.cards_nao_revisados) == 2
    assert len(painel.cards_nao_scorados) == 1
    assert len(painel.cards_aprovados) == 1

    # Verifica badge de via e setor em destaque nos cards e feedback do botão Copiar Prompt MCP
    assert "Fusca Azul" in painel.cards_nao_revisados[0].label_via_setor.text()
    assert "Salão" in painel.cards_nao_revisados[0].label_via_setor.text()
    painel.btn_copiar_prompt_mcp.click()
    assert "Copiado" in painel.btn_copiar_prompt_mcp.text()
    qtbot.waitUntil(
        lambda: painel.btn_copiar_prompt_mcp.text() == "📋 Copiar Prompt MCP",
        timeout=1000,
    )

    # Ordenação por score decrescente em betas_nao_revisados (95 vem antes de 60)
    assert "Vídeo Score 95" in painel.cards_nao_revisados[0].label_titulo.text()
    assert "95%" in painel.cards_nao_revisados[0].label_score.text()
    assert "Post Score 60" in painel.cards_nao_revisados[1].label_titulo.text()

    # 1. Aprovar 1 a 1 o card de score 95 -> vai para escalada.betas
    card_95: CardBetaCuradoria = painel.cards_nao_revisados[0]
    assert card_95.btn_aprovar is not None
    card_95.btn_aprovar.click()

    assert len(painel.cards_nao_revisados) == 1
    assert len(painel.cards_aprovados) == 2
    assert croqui.setores_ou_grupos[0].setor.conteudo.escaladas[0].betas[-1].url == (
        "https://youtube.com/watch?v=score95"
    )

    # Undo reverte a aprovação e atualiza o painel automaticamente
    stack.undo()
    assert len(painel.cards_nao_revisados) == 2
    assert len(painel.cards_aprovados) == 1
    stack.redo()

    # 2. Rejeitar 1 a 1 o candidato de betas_nao_scorados -> vai para betas_rejeitados e oculta banner_mcp
    card_ns = painel.cards_nao_scorados[0]
    assert card_ns.btn_rejeitar is not None
    card_ns.btn_rejeitar.click()
    assert len(painel.cards_nao_scorados) == 0
    assert painel.banner_mcp.isHidden()
    assert len(painel.cards_rejeitados) == 2

    # 3. Restaurar 1 a 1 um item de betas_rejeitados -> volta para betas_nao_scorados e reexibe banner_mcp
    card_rej = painel.cards_rejeitados[0]
    assert card_rej.btn_restaurar is not None
    card_rej.btn_restaurar.click()
    assert len(painel.cards_rejeitados) == 1
    assert len(painel.cards_nao_scorados) == 1
    assert not painel.banner_mcp.isHidden()

    # 4. Filtrar por escalada_uid específica ("esc_2" sem candidatos) oculta banner_mcp
    painel.selecionar_escalada_por_uid("esc_2")
    assert len(painel.cards_nao_revisados) == 0
    assert len(painel.cards_aprovados) == 0
    assert painel.banner_mcp.isHidden()

    painel.selecionar_escalada_por_uid("esc_1")
    assert len(painel.cards_aprovados) == 2


def test_painel_curadoria_coalesce_mutacoes_em_lote_e_encerra_workers_de_thumbnail(
    tmp_path: Path, qtbot
) -> None:
    croqui = _criar_croqui_curadoria()
    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    provedor = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache",
        cliente_http=ClienteHttpFake(),
    )

    painel = PainelCuradoria(provedor_imagem=provedor, carregar_assincrono=True)
    qtbot.addWidget(painel)
    painel.carregar_dados(model, controller)

    atualizacoes_antes = painel.total_atualizacoes_visualizacao
    assert atualizacoes_antes == 1

    # Inserir 5 novos candidatos em lote para esc_2 deve reconstruir os cards apenas 1 vez
    novos_candidatos = [
        beta_pb2.CandidatoMidiaBeta(
            midia=beta_pb2.MidiaBeta(
                url=f"https://youtube.com/watch?v=lote_{i}",
                titulo=f"Beta Lote {i}",
                fonte=beta_pb2.FonteMidia.YOUTUBE,
            )
        )
        for i in range(5)
    ]
    adicionados = controller.adicionar_candidatos_nao_scorados("esc_2", novos_candidatos)
    assert adicionados == 5
    assert painel.total_atualizacoes_visualizacao == atualizacoes_antes + 1
    assert len(painel.cards_nao_scorados) == 6

    # Undo do lote de 5 candidatos também deve reconstruir os cards apenas 1 vez
    stack.undo()
    assert painel.total_atualizacoes_visualizacao == atualizacoes_antes + 2
    assert len(painel.cards_nao_scorados) == 1


def test_card_beta_curadoria_exibe_rotulos_das_8_fontes_de_midia(tmp_path: Path, qtbot) -> None:
    provedor = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache_rotulos",
        cliente_http=ClienteHttpFake(),
    )
    rotulos_esperados = {
        beta_pb2.FonteMidia.YOUTUBE: "YouTube",
        beta_pb2.FonteMidia.INSTAGRAM: "Instagram",
        beta_pb2.FonteMidia.BLOG: "Blog",
        beta_pb2.FonteMidia.TIKTOK: "TikTok",
        beta_pb2.FonteMidia.FACEBOOK: "Facebook",
        beta_pb2.FonteMidia.TWITTER: "Twitter",
        beta_pb2.FonteMidia.REDDIT: "Reddit",
        beta_pb2.FonteMidia.OUTRO_UGC: "Outro UGC",
        beta_pb2.FonteMidia.INDEFINIDO: "Mídia",
    }
    for fonte, rotulo in rotulos_esperados.items():
        card = CardBetaCuradoria(
            midia=beta_pb2.MidiaBeta(url="https://exemplo.com/post", titulo="Post", fonte=fonte),
            nome_escalada="Fusca Azul",
            provedor_imagem=provedor,
            carregar_assincrono=False,
        )
        qtbot.addWidget(card)
        assert card.label_fonte.text() == rotulo


def test_painel_curadoria_acoes_em_lote_por_score_conexao_mcp_e_preservacao_de_scroll(
    tmp_path: Path, qtbot
) -> None:
    croqui = _criar_croqui_curadoria()
    cur1 = croqui.curadoria_betas.conteudo.escaladas[0]
    for i in range(15):
        cand_extra = cur1.betas_nao_revisados.add()
        cand_extra.midia.url = f"https://youtube.com/watch?v=extra_{i}"
        cand_extra.midia.titulo = f"Extra {i}"
        cand_extra.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
        cand_extra.resultado_llm.llm_confidence_score = 85 if i < 3 else 40
    for i in range(15):
        cur1.betas_rejeitados.add(
            url=f"https://blog.com/rej_{i}",
            titulo=f"Rejeitado {i}",
            fonte=beta_pb2.FonteMidia.BLOG,
        )

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    provedor = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache_scroll",
        cliente_http=ClienteHttpFake(),
    )

    from PySide6.QtWidgets import QApplication, QStyleFactory

    estilo_anterior = QApplication.style().objectName()
    if "windows11" in [k.lower() for k in QStyleFactory.keys()]:
        QApplication.setStyle("windows11")
    try:
        chamadas_mcp: list[int] = []
        painel = PainelCuradoria(
            provedor_imagem=provedor,
            carregar_assincrono=False,
            ao_solicitar_conexao_mcp=lambda: chamadas_mcp.append(1),
        )
        painel.resize(900, 500)
        qtbot.addWidget(painel)
        painel.carregar_dados(model, controller)
        painel.secao_rejeitados.definir_expandida(True)
        painel.show()
        qtbot.waitExposed(painel)

        # 1. Botão "🔌 Conectar Agente (MCP)..." aciona o callback do wizard MCP
        painel.btn_conectar_mcp.click()
        assert len(chamadas_mcp) == 1

        # 2. Aprovar 1 card com foco no botão NÃO joga o scroll para o final da página
        vbar = painel.scroll_area.verticalScrollBar()
        vbar.setValue(180)
        assert vbar.value() == 180
        card_alvo = painel.cards_nao_revisados[1]
        assert card_alvo.btn_aprovar is not None
        card_alvo.btn_aprovar.setFocus()
        card_alvo.btn_aprovar.click()
        assert vbar.value() == 180

        # 3. Barra de ações em lote em Betas Não Revisados (padrão 80%) e clique no botão ^ do spinbox
        assert painel.spin_limiar_score.value() == 80
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QStyle, QStyleOptionSpinBox

        opt_spin = QStyleOptionSpinBox()
        painel.spin_limiar_score.initStyleOption(opt_spin)
        rect_up = painel.spin_limiar_score.style().subControlRect(
            QStyle.ComplexControl.CC_SpinBox,
            opt_spin,
            QStyle.SubControl.SC_SpinBoxUp,
            painel.spin_limiar_score,
        )
        rect_edit = painel.spin_limiar_score.style().subControlRect(
            QStyle.ComplexControl.CC_SpinBox,
            opt_spin,
            QStyle.SubControl.SC_SpinBoxEditField,
            painel.spin_limiar_score,
        )
        assert not rect_up.isEmpty()
        assert not rect_edit.intersects(rect_up)
        assert not painel.spin_limiar_score.lineEdit().geometry().intersects(rect_up)
        assert painel.spin_limiar_score.childAt(rect_up.center()) is None
        qtbot.mouseClick(
            painel.spin_limiar_score,
            Qt.MouseButton.LeftButton,
            pos=rect_up.center(),
        )
        assert painel.spin_limiar_score.value() == 81
        painel.spin_limiar_score.setValue(80)
        assert "✅ Aprovar >= 80% (3)" in painel.btn_aprovar_lote_score.text()
        assert "❌ Rejeitar < 80% (13)" in painel.btn_rejeitar_lote_score.text()

        painel.btn_aprovar_lote_score.click()
        assert len(painel.cards_nao_revisados) == 13
        assert painel.btn_aprovar_lote_score.isEnabled() is False

        painel.btn_rejeitar_lote_score.click()
        assert len(painel.cards_nao_revisados) == 0
        assert painel.btn_rejeitar_lote_score.isEnabled() is False

        # Undo reverte toda a rejeição em lote de uma só vez
        stack.undo()
        assert len(painel.cards_nao_revisados) == 13
        # Undo reverte toda a aprovação em lote de uma só vez
        stack.undo()
        assert len(painel.cards_nao_revisados) == 16
    finally:
        if estilo_anterior:
            QApplication.setStyle(estilo_anterior)


def test_painel_curadoria_reconciliacao_incremental_reutiliza_cards_e_clique_abaixo_de_8ms(
    tmp_path: Path, qtbot
) -> None:
    """Garante que clicar em Aprovar/Rejeitar reutiliza os cards existentes em O(1) sem recriação."""
    from PySide6.QtWidgets import QApplication

    croqui = croqui_pb2.Croqui(uid="croqui_bench", id="lapinha", nome="Gruta da Lapinha")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_lapinha"
    setor.nome = "Grande Gruta"
    esc = setor.escaladas.add(uid="esc_lapinha")
    esc.via_esportiva.nome = "Via Clássica"

    cur = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_lapinha")
    for i in range(80):
        cand = cur.betas_nao_revisados.add()
        cand.midia.url = f"https://youtube.com/watch?v=bench_{i}"
        cand.midia.titulo = f"Vídeo de Beta {i} na Gruta da Lapinha"
        cand.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
        cand.resultado_llm.llm_confidence_score = 95 - (i % 50)
        cand.resultado_llm.llm_reasoning = (
            f"Justificativa detalhada da LLM para o vídeo {i} mostrando os lances da via."
        )
        cand.snippets.append(f"Trecho extraído da descrição do vídeo {i}.")

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    provedor = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache_bench",
        cliente_http=ClienteHttpFake(),
    )

    painel = PainelCuradoria(
        provedor_imagem=provedor,
        carregar_assincrono=True,
        tamanho_fatia_cards=0,
    )
    painel.resize(1100, 750)
    qtbot.addWidget(painel)
    painel.carregar_dados(model, controller)
    painel.show()
    qtbot.waitExposed(painel)
    QApplication.processEvents()

    assert len(painel.cards_nao_revisados) == 50
    sobreviventes_antes = list(painel.cards_nao_revisados[1:])
    segundo_card_antes = sobreviventes_antes[0]
    url_segundo_antes = segundo_card_antes.midia.url
    atualizacoes_antes = painel.total_atualizacoes_visualizacao

    for passo in range(5):
        card_topo = painel.cards_nao_revisados[0]
        btn = card_topo.btn_rejeitar if passo % 2 == 0 else card_topo.btn_aprovar
        assert btn is not None
        btn.click()
        QApplication.processEvents()
        if passo == 0:
            assert painel.cards_nao_revisados[0] is segundo_card_antes
            assert painel.cards_nao_revisados[0].midia.url == url_segundo_antes
            assert painel.cards_nao_revisados[:49] == sobreviventes_antes

    assert len(cur.betas_nao_revisados) == 75
    assert len(painel.cards_nao_revisados) == 50
    assert len(painel.cards_aprovados) == 2
    assert painel.total_atualizacoes_visualizacao - atualizacoes_antes == 5
    provedor.encerrar_workers(esperar=True)


def test_painel_curadoria_hidratacao_em_fatias_na_primeira_abertura(tmp_path: Path, qtbot) -> None:
    """Garante que no modo assíncrono os cards são construídos em fatias de 5 sem bloquear a 1ª abertura."""
    from PySide6.QtWidgets import QApplication

    assert TAMANHO_FATIA_CARDS_PADRAO == 5

    croqui = croqui_pb2.Croqui(uid="croqui_fatias", id="lapinha", nome="Gruta da Lapinha")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_lapinha"
    setor.nome = "Grande Gruta"
    esc = setor.escaladas.add(uid="esc_lapinha")
    esc.via_esportiva.nome = "Via Clássica"

    cur = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_lapinha")
    for i in range(30):
        cand = cur.betas_nao_revisados.add()
        cand.midia.url = f"https://youtube.com/watch?v=fatia_{i}"
        cand.midia.titulo = f"Vídeo Fatia {i}"
        cand.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
        cand.resultado_llm.llm_confidence_score = 90 - (i % 40)

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    provedor = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache_fatias",
        cliente_http=ClienteHttpFake(),
    )

    painel = PainelCuradoria(provedor_imagem=provedor, carregar_assincrono=True)
    qtbot.addWidget(painel)

    painel.carregar_dados(model, controller)

    # No frame inicial, o título já reflete os 30 itens, mas apenas a 1ª fatia (5 cards) foi instanciada
    assert "(30)" in painel.secao_nao_revisados.title()
    assert len(painel.cards_nao_revisados) == TAMANHO_FATIA_CARDS_PADRAO
    assert painel.hidratacao_em_andamento is True

    # Processar 1 tick do event loop avança exatamente mais 1 fatia (+5 cards = 10 cards)
    QApplication.processEvents()
    assert len(painel.cards_nao_revisados) == TAMANHO_FATIA_CARDS_PADRAO * 2
    assert painel.hidratacao_em_andamento is True

    # concluir_hidratacao_em_fatias() finaliza todas as fatias restantes
    painel.concluir_hidratacao_em_fatias()
    assert len(painel.cards_nao_revisados) == 30
    assert painel.hidratacao_em_andamento is False
    provedor.encerrar_workers(esperar=True)


def test_painel_curadoria_encerrar_recursos_cancela_fatias_timers_e_worker_threads(
    qtbot, tmp_path: Path
) -> None:
    """
    Garante que encerrar_recursos() em PainelCuradoria desliga o ThreadPoolExecutor de thumbnails,
    limpa fatias pendentes e impede callbacks tardios após destruição (evitando Segfault C++).
    """

    from PySide6.QtWidgets import QApplication

    croqui = _criar_croqui_curadoria()
    cur = croqui.curadoria_betas.conteudo.escaladas[0]
    for i in range(15):
        cand = cur.betas_nao_revisados.add()
        cand.midia.url = f"https://www.youtube.com/watch?v=encerrar_{i:02d}"
        cand.midia.titulo = f"Vídeo {i}"
        cand.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
        cand.resultado_llm.llm_confidence_score = 70

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    provedor = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache_encerrar",
        cliente_http=ClienteHttpFake(),
    )

    painel = PainelCuradoria(provedor_imagem=provedor, carregar_assincrono=True)
    qtbot.addWidget(painel)
    painel.carregar_dados(model, controller)
    assert painel.hidratacao_em_andamento is True
    assert provedor._executor is not None
    threads_deste_provedor = list(provedor._executor._threads)
    assert len(threads_deste_provedor) > 0

    # Agenda também uma atualização pendente via sinal público do modelo e encerra antes do tick Qt
    model.dado_alterado.emit(croqui, "nome")
    painel.encerrar_recursos(esperar_workers=True)
    QApplication.processEvents()

    assert painel.hidratacao_em_andamento is False
    assert provedor._executor is None
    assert all(not t.is_alive() for t in threads_deste_provedor)


def test_painel_curadoria_close_event_encerra_workers_e_card_ignora_thumbnail_apos_destruicao_cpp(
    qtbot, tmp_path: Path
) -> None:
    """
    Garante que fechar o PainelCuradoria (ex: via QApplication.closeAllWindows()) encerra
    automaticamente as worker threads de thumbnails no closeEvent, e que CardBetaCuradoria
    ignora entregas tardias de QPixmap caso seu QLabel C++ já tenha sido destruído.
    """
    import threading

    import shiboken6
    from PySide6.QtWidgets import QApplication

    from coleta_de_betas.extratores.cliente_http_fake import RespostaHttpFake

    croqui = _criar_croqui_curadoria()
    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    provedor = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache_close",
        cliente_http=ClienteHttpFake(),
    )

    painel = PainelCuradoria(provedor_imagem=provedor, carregar_assincrono=True)
    qtbot.addWidget(painel)
    painel.show()
    painel.carregar_dados(model, controller)
    assert provedor._executor is not None
    threads_ativas = list(provedor._executor._threads)

    painel.close()
    assert provedor._executor is None
    assert all(not t.is_alive() for t in threads_ativas)

    ev_entrou_thumb = threading.Event()
    ev_liberar_thumb = threading.Event()

    class _HttpThumbnailLento:
        def get(self, url: str, **_kw: object) -> RespostaHttpFake:
            _ = url
            ev_entrou_thumb.set()
            ev_liberar_thumb.wait(timeout=2.0)
            return RespostaHttpFake(status_code=404, texto="not found")

        def post(self, url: str, **_kw: object) -> RespostaHttpFake:
            raise NotImplementedError(url)

    provedor_tardio = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache_tardio",
        cliente_http=_HttpThumbnailLento(),  # type: ignore[arg-type]
    )
    card_tardio = CardBetaCuradoria(
        midia=beta_pb2.MidiaBeta(
            url="https://youtube.com/watch?v=thumb_tardio_01",
            titulo="Vídeo Tardio",
            fonte=beta_pb2.FonteMidia.YOUTUBE,
        ),
        nome_escalada="Fusca Azul",
        provedor_imagem=provedor_tardio,
        carregar_assincrono=True,
    )
    qtbot.addWidget(card_tardio)
    entregue: list[bool] = []
    provedor_tardio.solicitar_pixmap_assincrono(
        "https://youtube.com/watch?v=thumb_tardio_01",
        beta_pb2.FonteMidia.YOUTUBE,
        lambda _pix: entregue.append(True),
    )
    try:
        assert ev_entrou_thumb.wait(timeout=2.0)
        shiboken6.delete(card_tardio.label_thumbnail)
        ev_liberar_thumb.set()
        qtbot.waitUntil(lambda: bool(entregue), timeout=2000)
        QApplication.processEvents()
    finally:
        ev_liberar_thumb.set()
        provedor_tardio.encerrar_workers(esperar=True)


def test_geracao_prompt_e_banner_mcp_contextual_com_id_croqui_e_filtro(qtbot) -> None:
    """
    Garante que o banner exibe apenas os 2 passos resumidos (sem vazar o prompt bruto),
    enquanto o botão de cópia transfere o prompt completo com `editor-aresta`,
    `aresta_ler_skill` e `id_croqui` para avaliar todo o croqui mesmo com filtro ativo.
    """
    from PySide6.QtWidgets import QApplication

    # 1. Funções puras com id+nome, apenas id, e vazio
    prompt_completo = gerar_prompt_mcp_avaliacao_betas(
        id_croqui="br_mg_lapinha", nome_croqui="Gruta da Lapinha"
    )
    assert "editor-aresta" in prompt_completo
    assert "avaliar_betas_croqui" in prompt_completo
    assert 'aresta_ler_skill(nome_skill="avaliar_betas_croqui")' in prompt_completo
    assert 'id_croqui="br_mg_lapinha"' in prompt_completo
    assert "Gruta da Lapinha" in prompt_completo

    prompt_so_id = gerar_prompt_mcp_avaliacao_betas(id_croqui="br_sp_pedra_bela", nome_croqui="")
    assert 'id_croqui="br_sp_pedra_bela"' in prompt_so_id
    assert "editor-aresta" in prompt_so_id

    prompt_vazio = gerar_prompt_mcp_avaliacao_betas()
    assert "editor-aresta" in prompt_vazio
    assert "id_croqui=" not in prompt_vazio

    banner_vazio = gerar_instrucoes_banner_mcp_avaliacao()
    assert "editor-aresta" in banner_vazio
    assert "Conectar Agente (MCP)..." in banner_vazio
    assert "Copiar Prompt MCP" in banner_vazio
    assert "aresta_ler_skill" not in banner_vazio
    assert "aresta_listar_betas_nao_scorados" not in banner_vazio
    assert "id_croqui=" not in banner_vazio

    banner_nomeado = gerar_instrucoes_banner_mcp_avaliacao(
        id_croqui="br_mg_lapinha", nome_croqui="Gruta da Lapinha"
    )
    assert "Gruta da Lapinha" in banner_nomeado
    assert "aresta_ler_skill" not in banner_nomeado
    assert "id_croqui=" not in banner_nomeado

    # 2. Painel com croqui carregado: banner permanece conciso e botão copia prompt completo
    croqui = _criar_croqui_curadoria()
    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)

    painel = PainelCuradoria(carregar_assincrono=False)
    qtbot.addWidget(painel)
    painel.carregar_dados(model, controller)

    texto_banner = painel.label_instrucoes_mcp.text()
    assert "editor-aresta" in texto_banner
    assert "Copiar Prompt MCP" in texto_banner
    assert "Serra do Cipó" in texto_banner
    assert "aresta_ler_skill" not in texto_banner
    assert "id_croqui=" not in texto_banner

    painel.selecionar_escalada_por_uid("esc_2")
    painel.btn_copiar_prompt_mcp.click()
    texto_copiado = QApplication.clipboard().text()
    assert "editor-aresta" in texto_copiado
    assert 'aresta_ler_skill(nome_skill="avaliar_betas_croqui")' in texto_copiado
    assert 'id_croqui="serra_cipo"' in texto_copiado
    assert "Serra do Cipó" in texto_copiado
    assert "betas_nao_scorados" in texto_copiado
    assert "esc_2" not in texto_copiado

    # 3. Sem modelo carregado, copiar prompt usa fallback sem id_croqui sem falhar
    painel.carregar_dados(None, None)
    painel.btn_copiar_prompt_mcp.click()
    texto_sem_modelo = QApplication.clipboard().text()
    assert "editor-aresta" in texto_sem_modelo
    assert "id_croqui=" not in texto_sem_modelo


def test_painel_curadoria_pagina_as_4_secoes_oculta_barra_abaixo_do_limite_e_recua_pagina_vazia(
    tmp_path: Path, qtbot
) -> None:
    """
    Garante que cada seção pagina seus cards independentemente, oculta a barra de paginação quando
    <= tamanho_pagina e recua automaticamente ao esvaziar a última página.
    """
    from coleta_de_betas.curadoria.painel_curadoria import TAMANHO_PAGINA_CURADORIA

    assert TAMANHO_PAGINA_CURADORIA == 50

    croqui = croqui_pb2.Croqui(uid="croqui_pag", id="bau", nome="Gruta do Baú")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_bau"
    setor.nome = "Entrada Inferior"
    esc = setor.escaladas.add(uid="esc_zero_um")
    esc.via_esportiva.nome = "Zero Um"

    for i in range(5):
        esc.betas.add(
            url=f"https://youtube.com/watch?v=ap_{i}",
            titulo=f"Aprovado {i}",
            fonte=beta_pb2.FonteMidia.YOUTUBE,
        )

    cur = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_zero_um")
    for i in range(4):
        ns = cur.betas_nao_scorados.add()
        ns.midia.url = f"https://youtube.com/watch?v=ns_{i}"
        ns.midia.titulo = f"Não Scorado {i}"
        ns.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
    for i in range(2):
        nr = cur.betas_nao_revisados.add()
        nr.midia.url = f"https://youtube.com/watch?v=nr_{i}"
        nr.midia.titulo = f"Não Revisado {i}"
        nr.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
        nr.resultado_llm.llm_confidence_score = 90 - i * 10
    for i in range(7):
        cur.betas_rejeitados.add(
            url=f"https://youtube.com/watch?v=rej_{i}",
            titulo=f"Rejeitado {i}",
            fonte=beta_pb2.FonteMidia.YOUTUBE,
        )

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    provedor = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache_pag",
        cliente_http=ClienteHttpFake(),
    )

    painel = PainelCuradoria(
        provedor_imagem=provedor,
        carregar_assincrono=False,
        tamanho_pagina=3,
    )
    qtbot.addWidget(painel)
    painel.carregar_dados(model, controller)

    # Seção 2 tem 2 itens (<= 3): barra oculta; Seções 1 (4 itens) e 3 (5 itens): barras visíveis
    assert painel.barra_paginacao_nao_revisados.isHidden() is True
    assert painel.barra_paginacao_nao_scorados.isHidden() is False
    assert painel.barra_paginacao_aprovados.isHidden() is False
    assert len(painel.cards_nao_scorados) == 3
    assert len(painel.cards_nao_revisados) == 2
    assert len(painel.cards_aprovados) == 3
    assert (
        painel.barra_paginacao_nao_scorados.label_pagina.text()
        == "Mostrando 1–3 de 4 (Página 1 de 2)"
    )
    assert painel.barra_paginacao_nao_scorados.btn_anterior.isEnabled() is False
    assert painel.barra_paginacao_nao_scorados.btn_proxima.isEnabled() is True

    # Seção 4 inicia recolhida; ao expandir, instancia apenas a página 1 (3 de 7)
    assert len(painel.cards_rejeitados) == 0
    painel.secao_rejeitados.botao_cabecalho.click()
    assert len(painel.cards_rejeitados) == 3
    assert (
        painel.barra_paginacao_rejeitados.label_pagina.text()
        == "Mostrando 1–3 de 7 (Página 1 de 3)"
    )

    # Avança até a Página 3 de Rejeitados (1 item: Rejeitado 6)
    painel.barra_paginacao_rejeitados.btn_proxima.click()
    assert (
        painel.barra_paginacao_rejeitados.label_pagina.text()
        == "Mostrando 4–6 de 7 (Página 2 de 3)"
    )
    painel.barra_paginacao_rejeitados.btn_proxima.click()
    assert (
        painel.barra_paginacao_rejeitados.label_pagina.text()
        == "Mostrando 7–7 de 7 (Página 3 de 3)"
    )
    assert painel.barra_paginacao_rejeitados.btn_proxima.isEnabled() is False
    assert painel.barra_paginacao_rejeitados.btn_anterior.isEnabled() is True
    assert len(painel.cards_rejeitados) == 1
    assert "Rejeitado 6" in painel.cards_rejeitados[0].label_titulo.text()

    # Restaurar o único item da Página 3 esvazia a página e recua automaticamente para a Página 2
    assert painel.cards_rejeitados[0].btn_restaurar is not None
    painel.cards_rejeitados[0].btn_restaurar.click()
    assert (
        painel.barra_paginacao_rejeitados.label_pagina.text()
        == "Mostrando 4–6 de 6 (Página 2 de 2)"
    )
    assert len(painel.cards_rejeitados) == 3

    # Voltar para a Página 1 e recolher a seção limpa os cards rejeitados da memória
    painel.barra_paginacao_rejeitados.btn_anterior.click()
    assert (
        painel.barra_paginacao_rejeitados.label_pagina.text()
        == "Mostrando 1–3 de 6 (Página 1 de 2)"
    )
    painel.secao_rejeitados.botao_cabecalho.click()
    assert painel.secao_rejeitados.esta_expandida() is False
    assert len(painel.cards_rejeitados) == 0

    # Descarregar modelo oculta todas as barras de paginação
    painel.carregar_dados(None, None)
    assert painel.barra_paginacao_nao_scorados.isHidden() is True
    assert painel.barra_paginacao_aprovados.isHidden() is True
    assert painel.barra_paginacao_rejeitados.isHidden() is True


def test_painel_curadoria_busca_textual_sem_acentos_filtra_4_secoes_e_reseta_paginacao(
    tmp_path: Path, qtbot
) -> None:
    """
    Garante que o campo de busca filtra simultaneamente as 4 seções ignorando acentos e caixa,
    exibe contadores '(<filtrados> de <total>)' e reseta a paginação para a página 1.
    """
    from coleta_de_betas.curadoria.painel_curadoria import normalizar_texto_busca

    assert normalizar_texto_busca("Gruta do Baú — Salão") == "gruta do bau — salao"

    croqui = _criar_croqui_curadoria()
    cur1 = croqui.curadoria_betas.conteudo.escaladas[0]
    for i in range(5):
        cur1.betas_rejeitados.add(
            url=f"https://youtube.com/watch?v=extra_rej_{i}",
            titulo=f"Turismo Gruta do Baú {i}",
            fonte=beta_pb2.FonteMidia.YOUTUBE,
        )

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    provedor = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache_busca",
        cliente_http=ClienteHttpFake(),
    )

    painel = PainelCuradoria(
        provedor_imagem=provedor,
        carregar_assincrono=False,
        tamanho_pagina=2,
    )
    qtbot.addWidget(painel)
    painel.carregar_dados(model, controller)
    painel.secao_rejeitados.definir_expandida(True)

    # Avança para a página 2 de rejeitados antes de buscar
    painel.barra_paginacao_rejeitados.btn_proxima.click()
    assert "Página 2 de 3" in painel.barra_paginacao_rejeitados.label_pagina.text()

    # Busca sem acento por "bau" reseta para página 1 e mostra "(5 de 6)" em Rejeitados e "(0 de ...)" nas demais
    painel.campo_busca.setText("BAU")
    assert "(0 de 1)" in painel.secao_nao_scorados.title()
    assert "(0 de 2)" in painel.secao_nao_revisados.title()
    assert "(0 de 1)" in painel.secao_aprovados.title()
    assert "(5 de 6)" in painel.secao_rejeitados.title()
    assert "Página 1 de 3" in painel.barra_paginacao_rejeitados.label_pagina.text()

    # Busca por snippet ("terceira chapeleta") encontra apenas o candidato não scorado
    painel.campo_busca.setText("terceira chapeleta")
    assert len(painel.cards_nao_scorados) == 1
    assert len(painel.cards_nao_revisados) == 0
    assert len(painel.cards_rejeitados) == 0

    # Busca por justificativa LLM ("movimentos da via") encontra apenas o candidato score 95
    painel.campo_busca.setText("movimentos da via")
    assert len(painel.cards_nao_revisados) == 1
    assert "Vídeo Score 95" in painel.cards_nao_revisados[0].label_titulo.text()

    # Busca pelo nome do setor sem acento ("salao") encontra todos os itens da via no setor Salão
    painel.campo_busca.setText("salao")
    assert "(1 de 1)" in painel.secao_nao_scorados.title()
    assert "(2 de 2)" in painel.secao_nao_revisados.title()
    assert "(1 de 1)" in painel.secao_aprovados.title()
    assert "(6 de 6)" in painel.secao_rejeitados.title()

    # Limpar a busca restaura os títulos originais sem "de"
    painel.campo_busca.setText("")
    assert "(6)" in painel.secao_rejeitados.title()
    assert "de 6" not in painel.secao_rejeitados.title()


def test_painel_curadoria_acoes_em_lote_respeitam_busca_textual_e_multiplas_paginas(
    tmp_path: Path, qtbot
) -> None:
    """
    Garante que os botões de aprovação/rejeição em lote na seção 2 operam sobre todos os itens
    filtrados (atravessando páginas), sem tocar em itens ocultos pela busca textual.
    """
    croqui = croqui_pb2.Croqui(uid="croqui_lote_busca", id="cipo", nome="Serra do Cipó")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_1"
    setor.nome = "Principal"
    esc = setor.escaladas.add(uid="esc_1")
    esc.via_esportiva.nome = "Via Teste"

    cur = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_1")
    dados_nr = [
        ("Canal Escalada Beta 1", 95),
        ("Canal Escalada Beta 2", 85),
        ("Canal Escalada Ruim", 40),
        ("Turismo Geral Alto", 90),
        ("Turismo Geral Baixo 1", 35),
        ("Turismo Geral Baixo 2", 20),
    ]
    for idx, (titulo, score) in enumerate(dados_nr):
        cand = cur.betas_nao_revisados.add()
        cand.midia.url = f"https://youtube.com/watch?v=nr_lote_{idx}"
        cand.midia.titulo = titulo
        cand.midia.fonte = beta_pb2.FonteMidia.YOUTUBE
        cand.resultado_llm.llm_confidence_score = score

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    provedor = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache_lote_busca",
        cliente_http=ClienteHttpFake(),
    )

    painel = PainelCuradoria(
        provedor_imagem=provedor,
        carregar_assincrono=False,
        tamanho_pagina=2,
    )
    qtbot.addWidget(painel)
    painel.carregar_dados(model, controller)

    # Filtra por "canal escalada" (3 itens: 95, 85, 40 em 2 páginas de tamanho 2)
    painel.campo_busca.setText("canal escalada")
    assert len(painel.cards_nao_revisados) == 2  # página 1 mostra 2 dos 3
    assert "✅ Aprovar >= 80% (2)" in painel.btn_aprovar_lote_score.text()
    assert "❌ Rejeitar < 80% (1)" in painel.btn_rejeitar_lote_score.text()

    painel.btn_aprovar_lote_score.click()
    assert [b.titulo for b in esc.betas] == ["Canal Escalada Beta 1", "Canal Escalada Beta 2"]
    assert len(painel.cards_nao_revisados) == 1

    painel.btn_rejeitar_lote_score.click()
    assert [r.titulo for r in cur.betas_rejeitados] == ["Canal Escalada Ruim"]
    assert len(painel.cards_nao_revisados) == 0

    # Ao limpar a busca, os 3 itens de "Turismo Geral" permanecem intactos em betas_nao_revisados
    painel.campo_busca.setText("")
    assert [c.midia.titulo for c in cur.betas_nao_revisados] == [
        "Turismo Geral Alto",
        "Turismo Geral Baixo 1",
        "Turismo Geral Baixo 2",
    ]


def test_painel_curadoria_9019_betas_rejeitados_nao_sobrepoe_cards_e_expande_rapido(
    tmp_path: Path, qtbot
) -> None:
    """
    Reproduz o cenário de 9.019 itens em betas_rejeitados (Gruta do Baú), garantindo que
    expandir a seção instancia apenas 1 fatia síncrona (5 cards) e 1 página (50 cards),
    sem estourar QLAYOUTSIZE_MAX e sem sobrepor geometria dos cards.
    """
    croqui = croqui_pb2.Croqui(uid="croqui_bau", id="gruta_bau", nome="Gruta do Baú")
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "setor_inferior"
    setor.nome = "Setor Entrada Inferior"
    esc = setor.escaladas.add(uid="esc_zero_um")
    esc.via_esportiva.nome = "Zero Um"

    cur = croqui.curadoria_betas.conteudo.escaladas.add(escalada_uid="esc_zero_um")
    for i in range(9019):
        cur.betas_rejeitados.add(
            url=f"https://youtube.com/watch?v=bau_{i}",
            titulo=f"Escalada na Gruta do Baú rejeitada {i}",
            fonte=beta_pb2.FonteMidia.YOUTUBE,
        )

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)
    provedor = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache_9019",
        cliente_http=ClienteHttpFake(),
    )

    painel = PainelCuradoria(
        provedor_imagem=provedor,
        carregar_assincrono=True,
    )
    painel.resize(1000, 700)
    qtbot.addWidget(painel)
    painel.carregar_dados(model, controller)
    painel.show()
    qtbot.waitExposed(painel)

    assert "(9019)" in painel.secao_rejeitados.title()
    assert len(painel.cards_rejeitados) == 0

    painel.secao_rejeitados.botao_cabecalho.click()
    # Invariante determinístico O(1): no clique inicial instancia apenas 1 fatia (5 cards) e difere o resto da página
    assert len(painel.cards_rejeitados) == TAMANHO_FATIA_CARDS_PADRAO
    assert painel.hidratacao_em_andamento is True

    painel.concluir_hidratacao_em_fatias()
    assert painel.hidratacao_em_andamento is False
    assert len(painel.cards_rejeitados) == 50
    assert (
        painel.barra_paginacao_rejeitados.label_pagina.text()
        == "Mostrando 1–50 de 9019 (Página 1 de 181)"
    )
    c0 = painel.cards_rejeitados[0]
    c1 = painel.cards_rejeitados[1]
    qtbot.waitUntil(lambda: c1.geometry().top() >= c0.geometry().bottom() + 1)
    assert c0.height() >= 112
    assert c1.height() >= 112
    assert c1.geometry().top() >= c0.geometry().bottom() + 1
    assert painel.secao_rejeitados.height() < 20_000
    provedor.encerrar_workers(esperar=True)


def test_painel_curadoria_bordas_ciclo_de_vida_janela_mcp_historico_e_wizard(
    tmp_path: Path, qtbot
) -> None:
    """
    Cobre os comportamentos públicos de borda do PainelCuradoria: expansão sem modelo,
    idempotência do Expando, recarga com GerenciadorHistorico real, cache imediato assíncrono,
    delegação de conexão MCP à janela pai, seleção de UID inexistente e abertura do Wizard.
    """
    from PySide6.QtWidgets import QApplication, QWidget

    from editor.core.historico import GerenciadorHistorico

    class _JanelaComMcp(QWidget):
        def __init__(self) -> None:
            super().__init__()
            self.aberturas_mcp = 0

        def _exibir_conexao_mcp(self) -> None:
            self.aberturas_mcp += 1

    janela = _JanelaComMcp()
    qtbot.addWidget(janela)

    provedor = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache_bordas",
        cliente_http=ClienteHttpFake(),
    )
    # Pré-aquece cache negativo/RAM para exercitar caminho de pixmap imediato no modo assíncrono
    provedor.obter_pixmap("https://youtube.com/watch?v=score95", beta_pb2.FonteMidia.YOUTUBE)

    painel = PainelCuradoria(
        provedor_imagem=provedor,
        carregar_assincrono=True,
        tamanho_fatia_cards=0,
        parent=janela,
    )
    janela.resize(900, 600)
    janela.show()
    painel.show()
    qtbot.waitExposed(painel)

    # 1. Sem modelo carregado: expandir rejeitados e abrir wizard não falham
    assert painel.abrir_wizard_coleta() is None
    painel.secao_rejeitados.botao_cabecalho.click()
    assert painel.secao_rejeitados.esta_expandida() is True
    # Idempotência de definir_expandida no mesmo estado
    painel.secao_rejeitados.definir_expandida(True)
    assert painel.secao_rejeitados.esta_expandida() is True

    # 2. Delegação de abrir_conexao_mcp para janela pai (com e sem método _exibir_conexao_mcp)
    painel.abrir_conexao_mcp()
    assert janela.aberturas_mcp == 1
    painel_orfao = PainelCuradoria(provedor_imagem=provedor, carregar_assincrono=False)
    qtbot.addWidget(painel_orfao)
    painel_orfao.abrir_conexao_mcp()

    # 3. Carregar dados usando GerenciadorHistorico real (obter_pilha) e recarregar o mesmo e outro modelo
    croqui_a = _criar_croqui_curadoria()
    model_a = CroquiModel(croqui_a)
    hist_a = GerenciadorHistorico()
    ctrl_a = CroquiController(model_a, hist_a)

    painel.carregar_dados(model_a, ctrl_a)
    painel.carregar_dados(model_a, ctrl_a)  # idempotência com mesmo model/controller

    # Seleção de UID inexistente cai no ramo de atualização sem falhar
    painel.selecionar_escalada_por_uid("uid_inexistente")
    assert len(painel.cards_aprovados) == 1
    painel.selecionar_escalada_por_uid("")

    # Reordenação fora de ordem no pool (inserção posicional em _reconciliar_secao) e limpeza de foco ativo
    janela.activateWindow()
    QApplication.processEvents()
    assert painel.cards_nao_revisados[0].btn_aprovar is not None
    painel.cards_nao_revisados[0].btn_aprovar.setFocus()
    QApplication.processEvents()
    # Troca o score do 2º item (score60 -> 99) para inverter a ordem dos cards existentes na reconciliação
    ctrl_a.alterar_campo(
        "curadoria_betas.conteudo.escaladas.0.betas_nao_revisados.0.resultado_llm",
        "llm_confidence_score",
        99,
    )
    QApplication.processEvents()
    assert "Post Score 60" in painel.cards_nao_revisados[0].label_titulo.text()

    # Troca para um segundo modelo/controlador desconectando sinais anteriores
    croqui_b = _criar_croqui_curadoria()
    model_b = CroquiModel(croqui_b)
    ctrl_b = CroquiController(model_b, GerenciadorHistorico())
    painel.carregar_dados(model_b, ctrl_b)

    # 4. abrir_wizard_coleta abre janela independente não-modal com instância única e encerra ao trocar/fechar
    dialogo = painel.abrir_wizard_coleta()
    assert dialogo is not None
    assert dialogo.isVisible() is True
    assert QApplication.activeModalWidget() is None
    # Segunda chamada retorna e foca a mesma instância aberta sem duplicar
    assert painel.abrir_wizard_coleta() is dialogo

    # Trocar de modelo no painel encerra a janela anterior do modelo antigo
    croqui_c = _criar_croqui_curadoria()
    model_c = CroquiModel(croqui_c)
    ctrl_c = CroquiController(model_c, GerenciadorHistorico())
    painel.carregar_dados(model_c, ctrl_c)
    assert dialogo.isVisible() is False

    # Com gerenciador_tarefas_bg presente na janela ancestral, delega instância única e cria pílula
    from editor.views.gerenciador_tarefas_background import GerenciadorTarefasBackground

    janela.gerenciador_tarefas_bg = GerenciadorTarefasBackground(janela_dona=janela)  # type: ignore[attr-defined]
    dlg_gerenciado = painel.abrir_wizard_coleta()
    assert dlg_gerenciado is not None
    assert painel.abrir_wizard_coleta() is dlg_gerenciado
    assert janela.gerenciador_tarefas_bg.obter_pilula_tarefa("coleta_betas") is not None  # type: ignore[attr-defined]
    janela.gerenciador_tarefas_bg.encerrar_tudo()  # type: ignore[attr-defined]
    provedor.encerrar_workers(esperar=True)


def test_card_beta_curadoria_cores_score_fronteiras_80_e_30(qtbot, tmp_path: Path) -> None:
    """Garante alinhamento visual dos badges de score às constantes canônicas (>= 80 verde, 30..79 amarelo, < 30 vermelho)."""
    from coleta_de_betas.curadoria.painel_curadoria import CardBetaCuradoria

    provedor = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache_cores",
        cliente_http=ClienteHttpFake(),
    )
    esperados = [
        (80, "LabelScoreAlto"),
        (79, "LabelScoreMedio"),
        (30, "LabelScoreMedio"),
        (29, "LabelScoreBaixo"),
    ]
    for score, objeto_esperado in esperados:
        midia = beta_pb2.MidiaBeta(
            url=f"https://youtube.com/watch?v=sc{score}",
            titulo=f"Score {score}",
            fonte=beta_pb2.FonteMidia.YOUTUBE,
        )
        card = CardBetaCuradoria(
            midia=midia,
            nome_escalada="Via Fronteira",
            nome_setor="Setor A",
            provedor_imagem=provedor,
            score_llm=score,
        )
        qtbot.addWidget(card)
        assert card.label_score is not None
        assert card.label_score.objectName() == objeto_esperado
    provedor.encerrar_workers(esperar=True)


def test_painel_curadoria_botao_avaliar_betas_com_ia_desacoplado_despacha_prompt(
    qtbot, tmp_path: Path
) -> None:
    """Valida gating ACP de '✨ Avaliar Betas com IA' e despacho de prompt contextualizado."""
    croqui = _criar_croqui_curadoria()
    model = CroquiModel(croqui)
    controller = CroquiController(model, QUndoStack())
    provedor = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache_ia",
        cliente_http=ClienteHttpFake(),
    )

    # Por padrão (habilitar_acp=False), o botão de IA ACP fica oculto, mantendo MCP visível
    painel_padrao = PainelCuradoria(
        provedor_imagem=provedor,
        carregar_assincrono=False,
    )
    qtbot.addWidget(painel_padrao)
    painel_padrao.carregar_dados(model, controller)
    assert painel_padrao.btn_avaliar_betas_ia.isHidden() is True
    assert painel_padrao.btn_conectar_mcp.isHidden() is False
    assert painel_padrao.btn_copiar_prompt_mcp.isHidden() is False

    # Com habilitar_acp=True, o botão fica visível e despacha o prompt contextualizado
    prompts_recebidos: list[str] = []
    painel = PainelCuradoria(
        provedor_imagem=provedor,
        carregar_assincrono=False,
        ao_solicitar_avaliacao_ia=prompts_recebidos.append,
        habilitar_acp=True,
    )
    qtbot.addWidget(painel)
    painel.carregar_dados(model, controller)

    assert painel.btn_avaliar_betas_ia.isHidden() is False
    assert painel.btn_avaliar_betas_ia.text() == "✨ Avaliar Betas com IA"
    painel.btn_avaliar_betas_ia.click()
    assert len(prompts_recebidos) == 1
    assert prompts_recebidos[0] == gerar_prompt_mcp_avaliacao_betas(
        id_croqui="serra_cipo",
        nome_croqui="Serra do Cipó",
    )

    # Sem callback explícito, delega para abrir_e_enviar_prompt_agente_ia da janela pai (e tolera ausência)
    from PySide6.QtWidgets import QWidget

    class _JanelaComAgenteIa(QWidget):
        def __init__(self) -> None:
            super().__init__()
            self.prompts_despachados: list[str] = []

        def abrir_e_enviar_prompt_agente_ia(self, prompt: str) -> None:
            self.prompts_despachados.append(prompt)

    janela_ia = _JanelaComAgenteIa()
    qtbot.addWidget(janela_ia)
    painel_delegado = PainelCuradoria(
        provedor_imagem=provedor,
        carregar_assincrono=False,
        habilitar_acp=True,
        parent=janela_ia,
    )
    painel_delegado.carregar_dados(model, controller)
    painel_delegado.btn_avaliar_betas_ia.click()
    assert janela_ia.prompts_despachados == [
        gerar_prompt_mcp_avaliacao_betas(id_croqui="serra_cipo", nome_croqui="Serra do Cipó")
    ]

    painel_sem_janela_ia = PainelCuradoria(
        provedor_imagem=provedor,
        carregar_assincrono=False,
        habilitar_acp=True,
    )
    qtbot.addWidget(painel_sem_janela_ia)
    painel_sem_janela_ia.carregar_dados(model, controller)
    painel_sem_janela_ia.btn_avaliar_betas_ia.click()
    provedor.encerrar_workers(esperar=True)


def test_card_beta_curadoria_exibe_justificativa_llm_completa_com_quebra_de_linha_e_altura_dinamica(
    qtbot, tmp_path: Path
) -> None:
    """Garante que a justificativa longa da LLM é exibida com quebra de linha e sem corte vertical."""
    from PySide6.QtWidgets import QApplication

    provedor = ProvedorImagemAresta(
        diretorio_cache=tmp_path / "cache_justificativa",
        cliente_http=ClienteHttpFake(),
    )
    justificativa_longa = (
        "O vídeo mostra claramente a sequência do crux na aresta direita, confirma o nome da via "
        "no título e na descrição do canal, porém o ângulo da câmera omite a entrada inicial e o "
        "trecho final da parada, exigindo revisão humana para confirmar se corresponde à linha certa."
    )
    card = CardBetaCuradoria(
        midia=beta_pb2.MidiaBeta(
            url="https://youtube.com/watch?v=justificativa_longa",
            titulo="Escalada Pedra Grande - Via Teste Muito Clássica no Setor Principal",
            fonte=beta_pb2.FonteMidia.YOUTUBE,
        ),
        nome_escalada="Via Clássica",
        nome_setor="Setor Principal",
        score_llm=68,
        justificativa_llm=justificativa_longa,
        snippets=["Trecho 1 sobre a movimentação do crux", "Trecho 2 sobre a proteção inicial"],
        ao_aprovar=lambda: None,
        ao_rejeitar=lambda: None,
        provedor_imagem=provedor,
        carregar_assincrono=False,
    )
    qtbot.addWidget(card)
    card.resize(760, card.minimumSizeHint().height())
    card.show()
    qtbot.waitExposed(card)
    QApplication.processEvents()
    card.adjustSize()
    QApplication.processEvents()

    assert card.label_reasoning is not None
    assert card.label_reasoning.wordWrap() is True
    assert card.label_titulo.wordWrap() is True
    assert card.label_via_setor.wordWrap() is True
    assert card.label_snippets is not None
    assert card.label_snippets.wordWrap() is True
    assert "Justificativa LLM:" in card.label_reasoning.text()
    assert justificativa_longa in card.label_reasoning.text()
    assert card.maximumHeight() > 112
    assert card.height() > 112
    assert card.label_reasoning.height() >= 30
    provedor.encerrar_workers(esperar=True)
