# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from PySide6.QtCore import Qt
from PySide6.QtGui import QUndoStack

from aresta_api.proto.generated import beta_pb2, croqui_pb2
from editor.controllers.croqui_controller import CroquiController
from editor.models.croqui_model import CroquiModel
from editor.views.widget_painel_qualidade import WidgetPainelQualidade
from scripts.gerar_malha_estrada_lib import VERSAO_ATUAL_MALHA_ESTRADA


def _criar_croqui_etapa1_completa() -> croqui_pb2.Croqui:
    """Cria um croqui Protobuf que cumpre todas as 7 tarefas da Etapa 1 com setor único."""
    croqui = croqui_pb2.Croqui(
        id="br_mg_painel_teste",
        uid="uid_croqui_0001",
        nome="Serra da Qualidade",
        cidade="Santana do Riacho",
        estado="MG",
        resumo="Croqui completo de teste para validação da nota de qualidade.",
        caminho_thumbnail="imagens/thumbnail.webp",
        url_google_maps="https://maps.google.com/?q=-19.5,-43.5",
    )
    croqui.localizacao.latitude = -195000000
    croqui.localizacao.longitude = -435000000
    croqui.malha_estrada.conteudo.latitude_referencia_e7 = -195000000
    croqui.malha_estrada.conteudo.longitude_referencia_e7 = -435000000
    croqui.malha_estrada.conteudo.versao = VERSAO_ATUAL_MALHA_ESTRADA
    no_malha = croqui.malha_estrada.conteudo.nos.add()
    no_malha.no_osm_id = 1001
    no_malha.latitude_e7 = -195000000
    no_malha.longitude_e7 = -435000000
    no_malha.distancia_metros = 0
    no_malha.duracao_minutos = 0

    sg = croqui.setores_ou_grupos.add()
    setor = sg.setor.conteudo
    setor.uid = "uid_setor_00001"
    setor.nome = "Setor Principal"

    mapa = setor.mapas.add(
        caminho_imagem_mapa="imagens/mapa_setor.webp",
        largura_mapa=1000,
        altura_mapa=800,
    )
    ponto = mapa.pontos_de_interesse.add(uid="uid_ponto_00001", rotulo="1")
    ponto.circulo.x = 100
    ponto.circulo.y = 200
    ponto.circulo.raio = 20

    esc = setor.escaladas.add(uid="uid_esc_0000001")
    esc.via_esportiva.nome = "Via Clássica"
    esc.via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_6SUP

    ref = mapa.referencias.add(alvo_uid="uid_esc_0000001")
    ref.pontos_uids.append("uid_ponto_00001")

    pagina_acesso = croqui.paginas.explorar.subpaginas.add(
        uid="uid_pagina_00001", titulo="Como Chegar"
    )
    pagina_acesso.conteudo.conteudo = "Acesso pela estrada principal."

    return croqui


def test_painel_exibe_nota_cascata_etapa1_e_bloqueia_publicacao_em_rascunho_incompleto(
    qtbot,
) -> None:
    """
    Dado um croqui em rascunho com a Etapa 1 incompleta,
    quando o WidgetPainelQualidade é instanciado,
    então exibe a nota parcial, abre a Etapa 1, recolhe as Etapas 2 e 3 e desabilita o botão de publicar.
    """
    croqui = croqui_pb2.Croqui()
    croqui.id = "br_mg_incompleto"
    croqui.nome = "Pedra Incompleta"
    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)

    painel = WidgetPainelQualidade(model, controller)
    qtbot.addWidget(painel)
    painel.show()

    assert "200" in painel.label_nota_qualidade.text()
    assert "Rascunho" in painel.label_status_publicacao.text()
    assert not painel.label_aviso_legado.isVisible()
    assert not painel.botao_publicar.isEnabled()

    assert painel.secoes_etapas[1].esta_expandida() is True
    assert painel.secoes_etapas[2].esta_expandida() is False
    assert painel.secoes_etapas[3].esta_expandida() is False

    # Alternância manual de expando funciona e é preservada enquanto a etapa não muda de conclusão
    qtbot.mouseClick(painel.secoes_etapas[2].botao_cabecalho, Qt.MouseButton.LeftButton)
    assert painel.secoes_etapas[2].esta_expandida() is True
    controller.alterar_primitivo(
        model.obter_croqui_readonly(),
        "caminho_thumbnail",
        "",
        "imagens/capa.webp",
    )
    assert "400" in painel.label_nota_qualidade.text()
    assert painel.secoes_etapas[2].esta_expandida() is True


def test_cascata_automatica_etapas_1_2_3_e_publicacao_via_undo_redo(qtbot) -> None:
    """
    Dado um croqui que conclui a Etapa 1 e depois a Etapa 2,
    quando avaliado pelo WidgetPainelQualidade,
    então recolhe a Etapa 1 abrindo a Etapa 2, depois recolhe a Etapa 2 abrindo a Etapa 3,
    e permite publicar/despublicar o croqui via pilha de Undo/Redo.
    """
    croqui = _criar_croqui_etapa1_completa()
    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)

    from editor.core.flags_experimentais import FlagsExperimentais

    painel = WidgetPainelQualidade(
        model, controller, flags_experimentais=FlagsExperimentais.todas_habilitadas()
    )
    qtbot.addWidget(painel)
    painel.show()

    # Etapa 1 completa (7000 pts) -> Etapa 1 fechada, Etapa 2 aberta, Etapa 3 fechada
    assert painel.secoes_etapas[1].esta_expandida() is False
    assert painel.secoes_etapas[2].esta_expandida() is True
    assert painel.secoes_etapas[3].esta_expandida() is False
    assert painel.botao_publicar.isEnabled() is True

    # Clicar em publicar altera publicar_croqui via QUndoStack e suporta undo/redo
    qtbot.mouseClick(painel.botao_publicar, Qt.MouseButton.LeftButton)
    assert model.obter_croqui_readonly().publicar_croqui is True
    assert "Publicado" in painel.label_status_publicacao.text()

    stack.undo()
    assert model.obter_croqui_readonly().publicar_croqui is False
    assert "Rascunho" in painel.label_status_publicacao.text()

    stack.redo()
    assert model.obter_croqui_readonly().publicar_croqui is True

    # Agora completa a Etapa 2 no modelo e verifica transição da cascata para a Etapa 3
    croqui.status_desenho_extraivel = croqui_pb2.Croqui.StatusDesenhoExtraivel.DESENHO_EXTRAIDO
    pag_regras = croqui.paginas.regras.subpaginas.add(uid="uid_regras_0001", titulo="Regras")
    pag_regras.conteudo.conteudo = "Respeite o local."
    setor = croqui.setores_ou_grupos[0].setor.conteudo
    setor.caminho_imagem_capa = "imagens/capa.webp"
    setor.sinal_de_celular = True
    setor.amigavel_a_criancas = True
    setor.amigavel_a_bebes = False
    nav = croqui.mapa_navegacao.conteudo
    est = nav.estacionamentos.add(nome="Estacionamento")
    est.localizacao.latitude = -195000000
    est.localizacao.longitude = -435000000
    dest = nav.destinos.add(alvo_uid="uid_setor_00001")
    dest.localizacao.latitude = -195001000
    dest.localizacao.longitude = -435001000
    trilha = nav.trechos.add(
        nome="Trilha Principal",
        modalidade=croqui_pb2.ModalidadeTrecho.TRILHA_FACIL,
    )
    trilha.pontos.add(latitude=-195000000, longitude=-435000000)
    trilha.pontos.add(latitude=-195001000, longitude=-435001000)

    ponto_mapa = setor.mapas[0].pontos_de_interesse[0]
    ponto_mapa.ClearField("circulo")
    no1 = ponto_mapa.linha.conteudo.nos.add(
        x=100, y=500, tipo=croqui_pb2.NoTrajeto.CIRCULO_IDENTIFICADOR
    )
    no1.rotulo = "1"
    ponto_mapa.linha.conteudo.nos.add(x=100, y=100, tipo=croqui_pb2.NoTrajeto.TOP_PARADA)

    via = setor.escaladas[0].via_esportiva
    via.destaque = True
    via.extensao = 22
    via.quantidade_protecoes_intermediarias = 9
    via.quantidade_protecoes_parada = 2
    via.descricao = "Saída atlética em agarras boas seguida de crux técnico."
    beta = setor.escaladas[0].betas.add()
    beta.fonte = beta_pb2.FonteMidia.YOUTUBE
    beta.url = "https://youtube.com/watch?v=dQw4w9WgXcQ"

    # Completa traduções no buffer em memória e valida reatividade automática via `traducoes_alteradas`
    from editor.core.traducoes_croqui import (
        EntradaTraducao,
        SidecarTraducao,
        extrair_campos_traduziveis_croqui,
        idiomas_alvo_para,
    )

    croqui.idioma_original = "pt"
    nav.estacionamentos[0].uid = "EstPainel00001"
    nav.trechos[0].uid = "TrcPainel00001"
    campos_trad = extrair_campos_traduziveis_croqui(croqui)
    for loc in idiomas_alvo_para("pt"):
        ent_loc: dict[str, dict[str, EntradaTraducao]] = {}
        for c in campos_trad:
            ent_loc.setdefault(c.uid, {})[c.campo] = EntradaTraducao(
                texto=f"[{loc}] {c.texto_original}",
                hash_origem=c.hash_origem,
                origem="ia",
            )
        model.definir_sidecar_traducao_memoria(loc, SidecarTraducao(idioma=loc, entidades=ent_loc))

    assert painel.cards_tarefas["etapa2_traducoes_croqui"].label_pontos.text() == "+100 / 100 pts"
    assert painel.secoes_etapas[1].esta_expandida() is False
    assert painel.secoes_etapas[2].esta_expandida() is False
    assert painel.secoes_etapas[3].esta_expandida() is True


def test_clique_acao_rapida_emite_foco_requisitado_e_aviso_croqui_legado_publicado(
    qtbot,
) -> None:
    """
    Dado um croqui legado já publicado mas com pendências na Etapa 1,
    quando exibido no WidgetPainelQualidade e clicado um botão de ação rápida,
    então exibe o aviso de pendências (sem despublicar) e emite foco_requisitado com a URI ContextoUIPath.
    """
    croqui = croqui_pb2.Croqui()
    croqui.id = "br_rj_legado"
    croqui.publicar_croqui = True

    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)

    painel = WidgetPainelQualidade()
    qtbot.addWidget(painel)
    painel.atualizar_painel()
    painel.set_model_e_controller(model, controller)
    painel.show()

    # Croqui legado publicado com Etapa 1 incompleta mostra aviso e mantém botão habilitado para voltar a rascunho
    assert painel.label_aviso_legado.isVisible() is True
    assert painel.botao_publicar.isEnabled() is True
    assert painel.secoes_etapas[1].esta_expandida() is True

    uris_recebidas: list[str] = []
    model.foco_requisitado.connect(lambda uri: uris_recebidas.append(str(uri)))

    card_identidade = painel.cards_tarefas["etapa1_identidade_capa"]
    assert [b.text() for b in card_identidade.botoes_acao] == [
        "Definir nome do croqui",
        "Informar cidade",
        "Informar estado",
        "Adicionar resumo do croqui",
    ]
    qtbot.mouseClick(card_identidade.botoes_acao[0], Qt.MouseButton.LeftButton)

    assert len(uris_recebidas) == 1
    assert uris_recebidas[0] == "page:dados/node:root/node:Croqui/campo:nome"


def test_painel_qualidade_coalesce_atualizacoes_durante_lote_curadoria_betas(qtbot) -> None:
    """
    Dado o WidgetPainelQualidade conectado ao modelo e controlador,
    quando dezenas de candidatos e rejeitados são inseridos em lote via macro de Undo/Redo,
    então o painel recalcula a nota de qualidade apenas 1 única vez ao final do lote.
    """
    croqui = _criar_croqui_etapa1_completa()
    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)

    painel = WidgetPainelQualidade(model, controller)
    qtbot.addWidget(painel)
    ct_inicial = painel.total_atualizacoes_painel

    candidatos = [
        beta_pb2.CandidatoMidiaBeta(
            midia=beta_pb2.MidiaBeta(
                url=f"https://example.com/cand/{i}",
                titulo=f"Post Candidato {i}",
                fonte=beta_pb2.FonteMidia.BLOG,
            )
        )
        for i in range(40)
    ]
    controller.adicionar_candidatos_nao_scorados("uid_esc_0000001", candidatos)

    assert painel.total_atualizacoes_painel == ct_inicial + 1


def test_painel_qualidade_adia_recalculo_quando_aba_oculta_e_atualiza_no_show_event(
    qtbot,
) -> None:
    """
    Dado o WidgetPainelQualidade em uma aba oculta de um QTabWidget visível,
    quando mutações ocorrem na aba Betas ativa,
    então o painel não recalcula enquanto oculto e recalcula imediatamente ao exibir a aba.
    """
    from PySide6.QtWidgets import QTabWidget, QWidget

    croqui = _criar_croqui_etapa1_completa()
    model = CroquiModel(croqui)
    stack = QUndoStack()
    controller = CroquiController(model, stack)

    abas = QTabWidget()
    aba_betas = QWidget()
    painel = WidgetPainelQualidade(model, controller)
    abas.addTab(aba_betas, "Betas")
    abas.addTab(painel, "Painel")
    abas.setCurrentWidget(aba_betas)
    qtbot.addWidget(abas)
    abas.show()
    qtbot.waitExposed(abas)

    ct_antes = painel.total_atualizacoes_painel
    candidatos = [
        beta_pb2.CandidatoMidiaBeta(
            midia=beta_pb2.MidiaBeta(
                url="https://example.com/cand/oculto",
                titulo="Post Oculto",
                fonte=beta_pb2.FonteMidia.BLOG,
            )
        )
    ]
    controller.adicionar_candidatos_nao_scorados("uid_esc_0000001", candidatos)
    assert painel.total_atualizacoes_painel == ct_antes

    abas.setCurrentWidget(painel)
    assert painel.total_atualizacoes_painel == ct_antes + 1


def test_painel_qualidade_desconecta_modelo_anterior_e_suporta_destruicao_cpp_com_pendencia(
    qtbot,
) -> None:
    """
    Dado um WidgetPainelQualidade reassociado a um novo CroquiModel ou destruído pelo Qt C++
    enquanto possui atualização pendente em aba oculta,
    quando o modelo antigo emite sinais ou a QMainWindow pai é destruída junto à QUndoStack,
    então o painel ignora sinais órfãos e não acessa widgets filhos C++ já destruídos.
    """
    import shiboken6
    from PySide6.QtWidgets import QMainWindow, QStackedWidget, QWidget

    croqui_1 = _criar_croqui_etapa1_completa()
    model_1 = CroquiModel(croqui_1)
    stack_1 = QUndoStack()
    ctrl_1 = CroquiController(model_1, stack_1)

    croqui_2 = _criar_croqui_etapa1_completa()
    model_2 = CroquiModel(croqui_2)
    stack_2 = QUndoStack()
    ctrl_2 = CroquiController(model_2, stack_2)

    painel_troca = WidgetPainelQualidade(model_1, ctrl_1)
    qtbot.addWidget(painel_troca)
    painel_troca.set_model_e_controller(model_2, ctrl_2)
    ct_apos_troca = painel_troca.total_atualizacoes_painel

    # Mutação no modelo antigo não deve disparar recálculo no painel já vinculado ao model_2
    ctrl_1.alterar_primitivo(
        model_1.obter_croqui_readonly(), "nome", "Serra da Qualidade", "Nome Antigo"
    )
    assert painel_troca.total_atualizacoes_painel == ct_apos_troca

    painel_troca.desconectar_sinais()
    ctrl_2.alterar_primitivo(
        model_2.obter_croqui_readonly(), "nome", "Serra da Qualidade", "Nome Ignorado"
    )
    assert painel_troca.total_atualizacoes_painel == ct_apos_troca

    from editor.core.historico import GerenciadorHistorico

    # Simula a ordem exata da JanelaPrincipal: GerenciadorHistorico criado como 1º filho antes dos QWidgets
    janela = QMainWindow()
    stack_janela = GerenciadorHistorico(janela)
    model_j = CroquiModel(_criar_croqui_etapa1_completa())
    ctrl_j = CroquiController(model_j, stack_janela)

    stack_paginas = QStackedWidget(janela)
    pagina_painel = WidgetPainelQualidade(model_j, ctrl_j, parent=stack_paginas)
    pagina_dados = QWidget(stack_paginas)
    stack_paginas.addWidget(pagina_painel)
    stack_paginas.addWidget(pagina_dados)
    stack_paginas.setCurrentWidget(pagina_dados)
    janela.setCentralWidget(stack_paginas)
    janela.show()
    qtbot.waitExposed(janela)

    # Gera atualização pendente com o painel oculto e um comando na QUndoStack
    ctrl_j.alterar_primitivo(
        model_j.obter_croqui_readonly(), "nome", "Serra da Qualidade", "Mutação Oculta"
    )
    assert pagina_painel._atualizacao_pendente is True

    # Destrói a janela C++ diretamente (QWidget::~QWidget destrói os filhos visuais antes de ~QUndoStack)
    shiboken6.delete(janela)


def test_card_painel_qualidade_limita_botoes_visuais_mesmo_com_muitas_pendencias(qtbot) -> None:
    """Garante que o truncamento visual de botões rápidos ocorre na View mesmo quando o motor retorna 10+ pendências."""
    croqui = _criar_croqui_etapa1_completa()
    setor = croqui.setores_ou_grupos[0].setor.conteudo
    setor.ClearField("escaladas")
    for i in range(10):
        esc = setor.escaladas.add(uid=f"uid_view_p_{i:02d}")
        esc.via_esportiva.nome = f"Via Sem Grau {i + 1}"

    model = CroquiModel(croqui)
    painel = WidgetPainelQualidade(model, CroquiController(model, QUndoStack()))
    qtbot.addWidget(painel)

    card_grau = painel.cards_tarefas["etapa1_grau_dificuldade"]
    assert len(card_grau.botoes_acao) == 4


def test_painel_qualidade_oculta_navegacao_e_traducoes_por_padrao_mantendo_malha_estrada(
    qtbot,
) -> None:
    """Com flags padrão=False, oculta tarefas de Navegação e Traduções e mantém Mapa de Pontos ativo."""
    croqui = _criar_croqui_etapa1_completa()
    model = CroquiModel(croqui)
    painel = WidgetPainelQualidade(model, CroquiController(model, QUndoStack()))
    qtbot.addWidget(painel)

    assert "etapa1_malha_estrada_croqui" in painel.cards_tarefas
    assert "etapa2_coordenadas_setores" not in painel.cards_tarefas
    assert "etapa2_trilhas_aproximacao" not in painel.cards_tarefas
    assert "etapa2_traducoes_croqui" not in painel.cards_tarefas
    assert "Navegação" not in painel.secoes_etapas[2].botao_cabecalho.text()
    assert "Etapa 2: Qualidade e Segurança" in painel.secoes_etapas[2].botao_cabecalho.text()
