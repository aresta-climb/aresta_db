# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais Qt (TDD) para o editor visual de traduções (`widget_editor_traducoes.py`)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, Qt, QUrl
from PySide6.QtGui import QFocusEvent, QUndoStack
from PySide6.QtWidgets import QApplication, QMainWindow, QStackedWidget, QWidget

from aresta_api.proto.generated.croqui_pb2 import Croqui
from editor.controllers.croqui_controller import CroquiController
from editor.core.historico import GerenciadorHistorico
from editor.core.traducoes_croqui import (
    EntradaTraducao,
    calcular_hash_origem,
    extrair_campos_traduziveis_croqui,
    idiomas_alvo_para,
)
from editor.models.croqui_model import CroquiModel
from editor.views.dialogos_mensagem import BotaoPadrao
from editor.views.widget_editor_traducoes import WidgetEditorTraducoes


def _criar_croqui_traducoes(
    caminho_db: Path | None = None,
) -> tuple[CroquiModel, GerenciadorHistorico]:
    croqui = Croqui(
        uid="CrqUiTrad00001",
        id="br_mg_ui_trad",
        nome="Serra Visual",
        idioma_original="pt-BR",
        resumo="Falésia clássica de calcário.",
    )
    setor = croqui.setores_ou_grupos.add().setor.conteudo
    setor.uid = "SetUiTrad00001"
    setor.nome = "Setor Parede"
    setor.descricao = "Veja ![Mapa](imagens/mapa.webp) e [Guia](https://arestaclimb.com)."
    model = CroquiModel(croqui)
    if caminho_db is not None:
        model.definir_caminho_db(caminho_db)
    historico = GerenciadorHistorico()
    return model, historico


def test_widget_editor_traducoes_edicao_direta_merge_aprovar_busca_proximo_e_rtl(
    qtbot,
    tmp_path: Path,
) -> None:
    """
    Valida edição direta com debounce + mergeWith (sem botão 'Salvar tradução'),
    progresso por idioma no combo, origem_anterior em desatualizada, aprovação humana,
    busca, 'Próximo pendente', guarda de rascunho Markdown inválido, limpeza e RTL completo.
    """
    model, historico = _criar_croqui_traducoes(tmp_path)

    desc_setor = "Veja ![Mapa](imagens/mapa.webp) e [Guia](https://arestaclimb.com)."
    model.definir_entrada_traducao_memoria(
        "en",
        "CrqUiTrad00001",
        "resumo",
        EntradaTraducao(texto="Old crag", hash_origem="0000000000000000", origem="ia"),
    )
    model.definir_entrada_traducao_memoria(
        "en",
        "SetUiTrad00001",
        "descricao",
        EntradaTraducao(
            texto="See ![Map](imagens/mapa.webp) and [Guide](https://arestaclimb.com).",
            hash_origem=calcular_hash_origem(desc_setor),
            origem="ia",
        ),
    )

    widget = WidgetEditorTraducoes(model=model, historico=historico, atraso_debounce_ms=20)
    qtbot.addWidget(widget)
    widget.show()

    # 1. Sem botão manual "Salvar tradução"; baseUrl aponta para o diretório do croqui
    assert not hasattr(widget, "btn_salvar")
    assert widget.preview_markdown.document().baseUrl() == QUrl.fromLocalFile(str(tmp_path) + "/")

    # 2. Exatamente 8 idiomas-alvo com contadores de progresso `(atualizados/total)`
    idiomas_combo = [widget.combo_idioma.itemData(i) for i in range(widget.combo_idioma.count())]
    assert tuple(idiomas_combo) == idiomas_alvo_para("pt-BR")
    assert widget.combo_idioma.itemText(0) == "EN · English (1/2)"
    idx_ar = widget.combo_idioma.findData("ar")
    assert widget.combo_idioma.itemText(idx_ar) == "AR · العربية (0/2)"

    # 3. Filtros e busca em tempo real funcionam sobre o idioma selecionado ("en")
    assert widget.lista_campos.count() == 2
    widget.combo_filtro.setCurrentIndex(widget.combo_filtro.findData("desatualizada"))
    assert widget.lista_campos.count() == 1
    assert "IA" in widget.label_status.text()
    widget.combo_filtro.setCurrentIndex(widget.combo_filtro.findData("ia"))
    assert widget.lista_campos.count() == 1
    widget.combo_filtro.setCurrentIndex(widget.combo_filtro.findData("humano"))
    assert widget.lista_campos.count() == 0
    widget.combo_filtro.setCurrentIndex(widget.combo_filtro.findData("faltando"))
    assert widget.lista_campos.count() == 0
    widget.combo_filtro.setCurrentIndex(widget.combo_filtro.findData("todos"))
    assert widget.lista_campos.count() == 2

    widget.campo_busca.setText("Parede")
    assert widget.lista_campos.count() == 1
    widget.campo_busca.setText("")
    assert widget.lista_campos.count() == 2

    # 4. Edição direta com debounce + mergeWith na mesma sessão de foco (1 único comando no histórico)
    widget.lista_campos.setCurrentRow(0)
    assert widget.preview_markdown.isVisible() is False
    assert widget.editor_original.toPlainText() == "Falésia clássica de calcário."
    widget.editor_traducao.setPlainText("Classic crag")
    widget.forcar_consolidacao_pendente()
    assert historico.obter_pilha().count() == 1

    widget.editor_traducao.setPlainText("Classic limestone crag.")
    qtbot.waitUntil(
        lambda: (
            (e := model.obter_entrada_traducao_memoria("en", "CrqUiTrad00001", "resumo"))
            is not None
            and e.texto == "Classic limestone crag."
        ),
        timeout=2000,
    )
    assert historico.obter_pilha().count() == 1
    ent_resumo = model.obter_entrada_traducao_memoria("en", "CrqUiTrad00001", "resumo")
    assert ent_resumo is not None
    assert ent_resumo.origem == "humano"
    assert ent_resumo.hash_origem == calcular_hash_origem("Falésia clássica de calcário.")
    assert widget.combo_idioma.itemText(0) == "EN · English (2/2)"
    assert widget.btn_aprovar_revisao.isEnabled() is False

    # 1 único Undo volta diretamente para "Old crag" (desatualizada)
    historico.undo()
    ent_undo = model.obter_entrada_traducao_memoria("en", "CrqUiTrad00001", "resumo")
    assert ent_undo is not None and ent_undo.texto == "Old crag"
    assert widget.btn_aprovar_revisao.isEnabled() is True

    # Aprovar revisão humana diretamente em item desatualizado promove para humano (comando discreto)
    qtbot.mouseClick(widget.btn_aprovar_revisao, Qt.MouseButton.LeftButton)
    ent_aprov_desat = model.obter_entrada_traducao_memoria("en", "CrqUiTrad00001", "resumo")
    assert ent_aprov_desat is not None
    assert ent_aprov_desat.origem == "humano"
    assert ent_aprov_desat.hash_origem == calcular_hash_origem("Falésia clássica de calcário.")

    # 5. Selecionar item IA (Markdown): aprovar revisão humana promove para humano e Undo volta para IA
    widget.lista_campos.setCurrentRow(1)
    assert widget.preview_markdown.isVisible() is True
    assert widget.btn_aprovar_revisao.isEnabled() is True
    qtbot.mouseClick(widget.btn_aprovar_revisao, Qt.MouseButton.LeftButton)
    ent_setor_hum = model.obter_entrada_traducao_memoria("en", "SetUiTrad00001", "descricao")
    assert ent_setor_hum is not None and ent_setor_hum.origem == "humano"
    assert widget.btn_aprovar_revisao.isEnabled() is False
    historico.undo()
    ent_setor_ia = model.obter_entrada_traducao_memoria("en", "SetUiTrad00001", "descricao")
    assert ent_setor_ia is not None and ent_setor_ia.origem == "ia"

    # 6. Rascunho Markdown inválido exibe erro inline sem corromper o modelo e pede confirmação ao sair
    respostas_descarte = [BotaoPadrao.Cancel, BotaoPadrao.Discard]
    chamadas_descarte: list[str] = []

    def _exec_descarte(_pai, _titulo, msg, _botoes, _padrao):
        chamadas_descarte.append(msg)
        return respostas_descarte.pop(0)

    widget._executor_confirmacao_descarte = _exec_descarte

    widget.editor_traducao.setPlainText("Broken link without image or URL!")
    assert widget.label_erro_validacao.isVisible() is True
    assert widget.btn_aprovar_revisao.isEnabled() is False
    widget.forcar_consolidacao_pendente()
    ent_preservada = model.obter_entrada_traducao_memoria("en", "SetUiTrad00001", "descricao")
    assert ent_preservada is not None and "imagens/mapa.webp" in ent_preservada.texto

    # Tentar trocar de linha e cancelar mantém na linha 1 com rascunho preservado
    widget.lista_campos.setCurrentRow(0)
    assert len(chamadas_descarte) == 1
    assert widget.lista_campos.currentRow() == 1
    assert widget.editor_traducao.toPlainText() == "Broken link without image or URL!"

    # Tentar trocar de idioma e descartar limpa o rascunho e muda para "es"
    widget.combo_idioma.setCurrentIndex(widget.combo_idioma.findData("es"))
    assert len(chamadas_descarte) == 2
    assert widget.combo_idioma.currentData() == "es"
    assert widget.label_erro_validacao.isVisible() is False

    # Voltar para "en", limpar tradução via botão e desfazer
    widget.combo_idioma.setCurrentIndex(widget.combo_idioma.findData("en"))
    widget.lista_campos.setCurrentRow(1)
    qtbot.mouseClick(widget.btn_limpar, Qt.MouseButton.LeftButton)
    assert model.obter_entrada_traducao_memoria("en", "SetUiTrad00001", "descricao") is None
    historico.undo()
    assert model.obter_entrada_traducao_memoria("en", "SetUiTrad00001", "descricao") is not None

    # 7. Próximo pendente (inclusive saindo de filtro 'humano' quando há pendentes no idioma)
    widget.combo_idioma.setCurrentIndex(widget.combo_idioma.findData("es"))
    widget.lista_campos.setCurrentRow(0)
    widget.ir_para_proximo_pendente()
    assert widget.lista_campos.currentRow() == 1
    widget.ir_para_proximo_pendente()
    assert widget.lista_campos.currentRow() == 0

    widget.combo_filtro.setCurrentIndex(widget.combo_filtro.findData("humano"))
    assert widget.lista_campos.count() == 0
    widget.ir_para_proximo_pendente()
    assert widget.combo_filtro.currentData() == "todos"
    assert widget.lista_campos.currentRow() == 0

    # 8. Árabe ativa RTL no editor E no preview Markdown (direção de layout e QTextOption)
    widget.aplicar_contexto("page:traducoes/ar")
    assert widget.combo_idioma.currentData() == "ar"
    assert widget.editor_traducao.layoutDirection() == Qt.LayoutDirection.RightToLeft
    assert widget.preview_markdown.layoutDirection() == Qt.LayoutDirection.RightToLeft
    assert (
        widget.editor_traducao.document().defaultTextOption().textDirection()
        == Qt.LayoutDirection.RightToLeft
    )
    assert (
        widget.preview_markdown.document().defaultTextOption().textDirection()
        == Qt.LayoutDirection.RightToLeft
    )

    widget.aplicar_contexto("page:traducoes/ja")
    assert widget.combo_idioma.currentData() == "ja"
    assert widget.editor_traducao.layoutDirection() == Qt.LayoutDirection.LeftToRight
    assert widget.preview_markdown.layoutDirection() == Qt.LayoutDirection.LeftToRight

    widget.encerrar_recursos()


def test_widget_editor_traducoes_sem_modelo_foco_qundostack_oculto_e_teardown(qtbot) -> None:
    """Valida estados vazios, FocusOut, QUndoStack, sem histórico, adiamento oculto e teardown."""
    widget_vazio = WidgetEditorTraducoes()
    qtbot.addWidget(widget_vazio)
    widget_vazio.atualizar_vista()
    widget_vazio.campo_busca.setText("sem modelo")
    widget_vazio.campo_busca.setText("")
    widget_vazio.forcar_consolidacao_pendente()
    widget_vazio.ir_para_proximo_pendente()
    widget_vazio.encerrar_recursos()
    assert widget_vazio.lista_campos.count() == 0

    model, _ = _criar_croqui_traducoes()
    stack = QUndoStack()
    widget_vazio.carregar_dados(model, stack)
    widget_vazio.lista_campos.setCurrentRow(-1)
    assert widget_vazio.btn_aprovar_revisao.isEnabled() is False
    assert widget_vazio.btn_limpar.isEnabled() is False

    # Digitar espaço e apagar em item ainda faltando é no-op sem poluir histórico
    widget_vazio.lista_campos.setCurrentRow(0)
    widget_vazio.editor_traducao.setPlainText("   ")
    widget_vazio.forcar_consolidacao_pendente()
    assert stack.count() == 0

    # FocusOut consolida edição pendente imediatamente via QUndoStack
    widget_vazio.editor_traducao.setPlainText("Summary via QUndoStack")
    focus_out = QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.OtherFocusReason)
    QApplication.sendEvent(widget_vazio.editor_traducao, focus_out)
    assert stack.count() == 1
    assert model.obter_entrada_traducao_memoria("en", "CrqUiTrad00001", "resumo") is not None

    # Redigitar exatamente o mesmo texto humano já salvo é no-op sem empilhar comando extra
    widget_vazio.editor_traducao.setPlainText("Summary via QUndoStack!")
    widget_vazio.editor_traducao.setPlainText("Summary via QUndoStack")
    widget_vazio.forcar_consolidacao_pendente()
    assert stack.count() == 1

    # Apagar texto completamente na caixa de edição remove entrada reversivelmente
    widget_vazio.editor_traducao.setPlainText("")
    widget_vazio.forcar_consolidacao_pendente()
    assert model.obter_entrada_traducao_memoria("en", "CrqUiTrad00001", "resumo") is None
    stack.undo()
    assert model.obter_entrada_traducao_memoria("en", "CrqUiTrad00001", "resumo") is not None

    # Sem histórico -> executa redo diretamente
    widget_direto = WidgetEditorTraducoes(model=model, historico=None)
    qtbot.addWidget(widget_direto)
    widget_direto.lista_campos.setCurrentRow(0)
    widget_direto.editor_traducao.setPlainText("Direct save")
    widget_direto.forcar_consolidacao_pendente()
    ent = model.obter_entrada_traducao_memoria("en", "CrqUiTrad00001", "resumo")
    assert ent is not None and ent.texto == "Direct save"

    # Adiamento quando oculto em janela visível e recálculo no showEvent (tradução e Protobuf)
    janela = QMainWindow()
    stack_w = QStackedWidget(janela)
    janela.setCentralWidget(stack_w)
    outro = WidgetEditorTraducoes(model=model, historico=None)
    placeholder = QWidget()
    stack_w.addWidget(placeholder)
    stack_w.addWidget(outro)
    stack_w.setCurrentWidget(placeholder)
    qtbot.addWidget(janela)
    janela.show()

    model.definir_entrada_traducao_memoria(
        "en",
        "CrqUiTrad00001",
        "resumo",
        EntradaTraducao(texto="Deferred update", hash_origem="0000000000000000", origem="humano"),
    )
    assert outro._atualizacao_pendente is True
    ctrl_oculto = CroquiController(model, stack)
    ctrl_oculto.alterar_primitivo(
        model.obter_croqui_readonly(),
        "resumo",
        "Falésia clássica de calcário.",
        "Falésia clássica atualizada.",
    )
    assert outro._atualizacao_pendente is True
    stack_w.setCurrentWidget(outro)
    qtbot.waitUntil(lambda: outro._atualizacao_pendente is False, timeout=2000)
    assert outro.editor_traducao.toPlainText() == "Deferred update"
    assert "humano" in outro.label_status.text()

    # Cancelar troca de filtro ou busca quando há rascunho Markdown inválido
    outro.lista_campos.setCurrentRow(1)
    outro._executor_confirmacao_descarte = lambda *_args: BotaoPadrao.Cancel
    outro.editor_traducao.setPlainText("Sem imagem nem link")
    outro.combo_filtro.setCurrentIndex(outro.combo_filtro.findData("faltando"))
    assert outro.combo_filtro.currentData() == "todos"
    outro.combo_idioma.setCurrentIndex(outro.combo_idioma.findData("fr"))
    assert outro.combo_idioma.currentData() == "en"
    outro.ir_para_proximo_pendente()
    assert outro.lista_campos.currentRow() == 1

    # Quando todos os itens do idioma já estão atualizados, ir_para_proximo_pendente é no-op seguro
    outro._executor_confirmacao_descarte = lambda *_args: BotaoPadrao.Discard
    outro.editor_traducao.setPlainText(
        "See ![Map](imagens/mapa.webp) and [Guide](https://arestaclimb.com)."
    )
    outro.forcar_consolidacao_pendente()
    outro.lista_campos.setCurrentRow(0)
    outro.editor_traducao.setPlainText("Up to date summary")
    outro.forcar_consolidacao_pendente()
    outro.ir_para_proximo_pendente()
    assert outro.lista_campos.currentRow() == 0

    outro.encerrar_recursos()
    widget_vazio.encerrar_recursos()
    widget_direto.encerrar_recursos()


def test_widget_editor_traducoes_escala_deterministica_500_campos_sem_io_nem_reextracao(
    qtbot,
    tmp_path: Path,
) -> None:
    """
    Validação anti-flaky em fixture sintética fixa (~511 campos traduzíveis):
    garante 1 única extração de `campos_originais` na abertura, ZERO re-extrações em trocas
    de idioma, filtro, busca, digitação ou aprovação, ZERO I/O de disco em `i18n/` e
    re-extração apenas quando o Protobuf sofre mutação real.
    """
    croqui = Croqui(
        uid="CrqScale000001",
        id="br_mg_escala",
        nome="Serra Grande Sintética",
        idioma_original="pt-BR",
        resumo="Resumo fixo para teste determinístico de escala.",
    )
    for idx_s in range(10):
        setor = croqui.setores_ou_grupos.add().setor.conteudo
        setor.uid = f"SetScale{idx_s:06d}"
        setor.nome = f"Setor {idx_s:02d}"
        setor.descricao = f"Descrição fixa do setor {idx_s:02d}."
        for idx_v in range(25):
            esc = setor.escaladas.add(uid=f"Esc{idx_s:02d}v{idx_v:08d}")
            esc.via_esportiva.nome = f"Via {idx_s:02d}-{idx_v:02d}"
            esc.via_esportiva.descricao = f"Linha técnica {idx_s:02d}-{idx_v:02d} em calcário."
            esc.via_esportiva.tipo_ancoragem = f"Parada dupla {idx_v:02d}"

    model = CroquiModel(croqui)
    model.definir_caminho_db(tmp_path)
    historico = GerenciadorHistorico()
    controller = CroquiController(model, historico.obter_pilha())

    contagem_extracoes = 0

    def _extrator_observavel(dados: Any, **kwargs: Any):
        nonlocal contagem_extracoes
        contagem_extracoes += 1
        return extrair_campos_traduziveis_croqui(dados, **kwargs)

    widget = WidgetEditorTraducoes(
        model=model,
        historico=historico,
        extrator_campos=_extrator_observavel,
        atraso_debounce_ms=10,
    )
    qtbot.addWidget(widget)
    widget.show()

    # 1 resumo + 10 setores + 250 descrições de vias + 250 ancoragens = 511 campos
    assert contagem_extracoes == 1
    assert widget.lista_campos.count() == 511

    # Troca de idiomas, filtros, busca, digitação e próximo pendente: ZERO re-extrações do Protobuf
    for loc in ("es", "ar", "ja", "en"):
        widget.combo_idioma.setCurrentIndex(widget.combo_idioma.findData(loc))
    assert widget.lista_campos.count() == 511

    widget.combo_filtro.setCurrentIndex(widget.combo_filtro.findData("faltando"))
    assert widget.lista_campos.count() == 511

    widget.campo_busca.setText("Via 05-12")
    assert widget.lista_campos.count() == 2
    widget.campo_busca.setText("")
    assert widget.lista_campos.count() == 511

    for row in range(5):
        widget.lista_campos.setCurrentRow(row)
        widget.editor_traducao.setPlainText(f"Translated field {row}")
        widget.forcar_consolidacao_pendente()

    widget.ir_para_proximo_pendente()
    assert contagem_extracoes == 1
    assert not (tmp_path / "i18n").exists()

    # Mutação real do Protobuf invalida o cache e dispara exatamente 1 re-extração
    controller.alterar_primitivo(
        model.obter_croqui_readonly(),
        "resumo",
        "Resumo fixo para teste determinístico de escala.",
        "Resumo alterado no Protobuf.",
    )
    assert contagem_extracoes == 2
    assert widget.lista_campos.count() == 506
    widget.combo_filtro.setCurrentIndex(widget.combo_filtro.findData("todos"))
    assert widget.lista_campos.count() == 511
    widget.encerrar_recursos()


def test_aplicar_contexto_seleciona_idioma_e_campo_exato_mesmo_sob_filtro_e_busca(qtbot) -> None:
    """Valida foco `page:traducoes/<idioma>/<uid>/<campo>` limpando filtro/busca e consolidando rascunho."""
    model, historico = _criar_croqui_traducoes()
    croqui_ro = model.obter_croqui_readonly()
    h_resumo = calcular_hash_origem(croqui_ro.resumo)
    model.definir_entrada_traducao_memoria(
        "ar",
        "CrqUiTrad00001",
        "resumo",
        EntradaTraducao(texto="ملخص القطاع", hash_origem=h_resumo, origem="humano"),
    )

    widget = WidgetEditorTraducoes(model=model, historico=historico, atraso_debounce_ms=5000)
    qtbot.addWidget(widget)
    widget.show()

    # Digita no primeiro campo em 'en' sem esperar debounce, depois aplica filtro restritivo + busca
    widget.editor_traducao.setPlainText("Draft summary EN")
    widget.combo_filtro.setCurrentIndex(widget.combo_filtro.findData("faltando"))
    widget.campo_busca.setText("termo_inexistente")
    assert widget.lista_campos.count() == 0

    # Foco exato de 4 segmentos em 'ar' -> limpa filtro/busca, seleciona campo e ativa RTL
    widget.aplicar_contexto("page:traducoes/ar/CrqUiTrad00001/resumo")
    assert widget.combo_idioma.currentData() == "ar"
    assert widget.combo_filtro.currentData() == "todos"
    assert widget.campo_busca.text() == ""
    assert widget._chave_selecionada == ("CrqUiTrad00001", "resumo")
    assert widget.editor_traducao.toPlainText() == "ملخص القطاع"
    assert widget.editor_traducao.layoutDirection() == Qt.LayoutDirection.RightToLeft

    # Edição anterior em 'en' foi consolidada antes da troca
    entrada_en = model.obter_entrada_traducao_memoria("en", "CrqUiTrad00001", "resumo")
    assert entrada_en is not None and entrada_en.texto == "Draft summary EN"

    # Foco exato em campo já visível sem precisar limpar filtro/busca
    widget.aplicar_contexto("page:traducoes/es/SetUiTrad00001/descricao")
    assert widget.combo_idioma.currentData() == "es"
    assert widget._chave_selecionada == ("SetUiTrad00001", "descricao")

    # UID inexistente seleciona o idioma normalmente sem falhar
    widget.aplicar_contexto("page:traducoes/fr/UidInexistente/resumo")
    assert widget.combo_idioma.currentData() == "fr"

    widget.encerrar_recursos()


def test_banner_acp_e_mcp_em_widget_editor_traducoes(qtbot) -> None:
    """Valida banner contextual (ACP ativo vs MCP externo), cópia de prompt com timer e ocultação em 100%."""
    model, historico = _criar_croqui_traducoes()
    prompts_ia: list[str] = []
    chamadas_mcp: list[bool] = []

    # 1. Modo ACP desabilitado: exibe Conectar MCP + Copiar Prompt MCP e oculta Traduzir com IA
    widget_mcp = WidgetEditorTraducoes(
        model=model,
        historico=historico,
        habilitar_acp=False,
        ao_solicitar_conexao_mcp=lambda: chamadas_mcp.append(True),
        atraso_feedback_copia_ms=15,
    )
    qtbot.addWidget(widget_mcp)
    widget_mcp.show()

    assert widget_mcp.banner_ia_traducoes.isHidden() is False
    assert widget_mcp.btn_traduzir_ia.isHidden() is True
    assert widget_mcp.btn_conectar_mcp.isHidden() is False
    assert widget_mcp.btn_copiar_prompt_mcp.isHidden() is False
    assert "16" in widget_mcp.label_banner_ia_traducoes.text()

    widget_mcp.btn_conectar_mcp.click()
    assert chamadas_mcp == [True]

    widget_mcp.btn_copiar_prompt_mcp.click()
    clip = QApplication.clipboard().text()
    assert "traduzir_croqui" in clip
    assert "Serra Visual" in clip
    assert "16" in clip
    assert "Copiado" in widget_mcp.btn_copiar_prompt_mcp.text()
    qtbot.waitUntil(lambda: widget_mcp.btn_copiar_prompt_mcp.text() == "📋 Copiar Prompt MCP")

    widget_mcp.encerrar_recursos()

    # 2. Modo ACP habilitado: exibe Traduzir pendentes com IA (todos idiomas) + Copiar Prompt MCP e oculta Conectar MCP
    widget_acp = WidgetEditorTraducoes(
        model=model,
        historico=historico,
        habilitar_acp=True,
        ao_solicitar_traducao_ia=prompts_ia.append,
        atraso_feedback_copia_ms=5000,
    )
    qtbot.addWidget(widget_acp)
    widget_acp.show()

    assert widget_acp.banner_ia_traducoes.isHidden() is False
    assert widget_acp.btn_traduzir_ia.isHidden() is False
    assert widget_acp.btn_conectar_mcp.isHidden() is True
    assert widget_acp.btn_copiar_prompt_mcp.isHidden() is False

    widget_acp.btn_traduzir_ia.click()
    assert len(prompts_ia) == 1
    assert "traduzir_croqui" in prompts_ia[0]
    assert "TODOS os idiomas-alvo pendentes" in prompts_ia[0]

    # 3. Ao completar todas as traduções nos 8 idiomas, o banner se oculta automaticamente (inclusive via commit local!)
    croqui_ro = model.obter_croqui_readonly()
    h_resumo = calcular_hash_origem(croqui_ro.resumo)
    desc_setor = croqui_ro.setores_ou_grupos[0].setor.conteudo.descricao
    h_desc = calcular_hash_origem(desc_setor)
    for loc in idiomas_alvo_para("pt-BR"):
        model.definir_entrada_traducao_memoria(
            loc,
            "SetUiTrad00001",
            "descricao",
            EntradaTraducao(
                texto=f"See ![Mapa](imagens/mapa.webp) and [Guia](https://arestaclimb.com) ({loc})",
                hash_origem=h_desc,
                origem="humano",
            ),
        )
        if loc != "en":
            model.definir_entrada_traducao_memoria(
                loc,
                "CrqUiTrad00001",
                "resumo",
                EntradaTraducao(texto=f"Summary {loc}", hash_origem=h_resumo, origem="humano"),
            )
    # Ainda falta 1 (resumo em 'en')
    assert widget_acp.banner_ia_traducoes.isHidden() is False
    assert "1 " in widget_acp.label_banner_ia_traducoes.text()

    # Preenche a última tradução via edição direta local -> banner oculta imediatamente
    widget_acp.aplicar_contexto("page:traducoes/en/CrqUiTrad00001/resumo")
    widget_acp.editor_traducao.setPlainText("Classic limestone crag.")
    widget_acp.forcar_consolidacao_pendente()
    assert widget_acp.banner_ia_traducoes.isHidden() is True

    # Sem modelo carregado, ações de prompt não falham
    widget_acp.encerrar_recursos()
    widget_acp.copiar_prompt_mcp()
    widget_acp.traduzir_pendentes_com_ia()
    widget_acp.abrir_conexao_mcp()
