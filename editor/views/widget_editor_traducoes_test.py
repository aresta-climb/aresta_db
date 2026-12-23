# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais Qt (TDD) para o editor visual de traduções (`widget_editor_traducoes.py`)."""

from __future__ import annotations

from PySide6.QtCore import Qt

from aresta_api.proto.generated.croqui_pb2 import Croqui
from editor.core.historico import GerenciadorHistorico
from editor.core.traducoes_croqui import (
    EntradaTraducao,
    calcular_hash_origem,
    idiomas_alvo_para,
)
from editor.models.croqui_model import CroquiModel
from editor.views.widget_editor_traducoes import WidgetEditorTraducoes


def _criar_croqui_traducoes() -> tuple[CroquiModel, GerenciadorHistorico]:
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
    historico = GerenciadorHistorico()
    return model, historico


def test_widget_editor_traducoes_idiomas_filtros_salvar_humano_undo_e_erro_markdown(
    qtbot,
) -> None:
    """
    Dado um CroquiModel com campos simples e Markdown e estados variados (faltando, desatualizada, IA, humano),
    quando operado pelo WidgetEditorTraducoes,
    então lista exatamente os 8 idiomas-alvo em formato `SIGLA · Autônimo`, aplica filtros,
    exibe preview Markdown único sob demanda, bloqueia Markdown quebrado fail-fast e salva via
    `ComandoSalvarTraducao` (`origem='humano'`) com suporte integral a Undo/Redo e direção RTL em `ar`.
    """
    model, historico = _criar_croqui_traducoes()

    # Pré-popula em EN: resumo como desatualizada e setor como IA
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

    widget = WidgetEditorTraducoes(model=model, historico=historico)
    qtbot.addWidget(widget)
    widget.show()

    # 1. Exatamente 8 idiomas-alvo (exclui pt-BR), com rótulos SIGLA · Autônimo sem bandeiras
    idiomas_combo = [widget.combo_idioma.itemData(i) for i in range(widget.combo_idioma.count())]
    assert tuple(idiomas_combo) == idiomas_alvo_para("pt-BR")
    assert widget.combo_idioma.itemText(0) == "EN · English"
    idx_ar = widget.combo_idioma.findData("ar")
    assert widget.combo_idioma.itemText(idx_ar) == "AR · العربية"

    # 2. Filtros funcionam sobre o idioma selecionado ("en")
    assert widget.lista_campos.count() == 2
    widget.combo_filtro.setCurrentIndex(widget.combo_filtro.findData("desatualizada"))
    assert widget.lista_campos.count() == 1
    widget.combo_filtro.setCurrentIndex(widget.combo_filtro.findData("ia"))
    assert widget.lista_campos.count() == 1
    widget.combo_filtro.setCurrentIndex(widget.combo_filtro.findData("humano"))
    assert widget.lista_campos.count() == 0
    widget.combo_filtro.setCurrentIndex(widget.combo_filtro.findData("faltando"))
    assert widget.lista_campos.count() == 0
    widget.combo_filtro.setCurrentIndex(widget.combo_filtro.findData("todos"))
    assert widget.lista_campos.count() == 2

    # 3. Selecionar campo simples (resumo) oculta preview Markdown; tentar salvar vazio falha fail-fast
    widget.lista_campos.setCurrentRow(0)
    assert widget.preview_markdown.isVisible() is False
    assert widget.editor_original.toPlainText() == "Falésia clássica de calcário."
    widget.editor_traducao.setPlainText("   ")
    qtbot.mouseClick(widget.btn_salvar, Qt.MouseButton.LeftButton)
    assert widget.label_erro_validacao.isVisible() is True
    assert model.obter_entrada_traducao_memoria("en", "CrqUiTrad00001", "resumo") is not None

    # Salvar texto válido promove para 'humano' via ComandoSalvarTraducao
    widget.editor_traducao.setPlainText("Classic limestone crag.")
    qtbot.mouseClick(widget.btn_salvar, Qt.MouseButton.LeftButton)
    assert widget.label_erro_validacao.isVisible() is False

    ent_resumo = model.obter_entrada_traducao_memoria("en", "CrqUiTrad00001", "resumo")
    assert ent_resumo is not None
    assert ent_resumo.texto == "Classic limestone crag."
    assert ent_resumo.origem == "humano"
    assert ent_resumo.hash_origem == calcular_hash_origem("Falésia clássica de calcário.")

    # Undo/Redo funciona pelo GerenciadorHistorico
    historico.undo()
    ent_undo = model.obter_entrada_traducao_memoria("en", "CrqUiTrad00001", "resumo")
    assert ent_undo is not None and ent_undo.texto == "Old crag"
    historico.redo()
    ent_redo = model.obter_entrada_traducao_memoria("en", "CrqUiTrad00001", "resumo")
    assert ent_redo is not None and ent_redo.texto == "Classic limestone crag."

    # 4. Selecionar campo Markdown exibe preview único e rejeita Markdown quebrado fail-fast
    widget.lista_campos.setCurrentRow(1)
    assert widget.preview_markdown.isVisible() is True
    widget.editor_traducao.setPlainText("Broken link without image or URL!")
    qtbot.mouseClick(widget.btn_salvar, Qt.MouseButton.LeftButton)
    assert widget.label_erro_validacao.isVisible() is True
    # Entrada anterior preservada sem corrupção
    ent_setor = model.obter_entrada_traducao_memoria("en", "SetUiTrad00001", "descricao")
    assert ent_setor is not None and "imagens/mapa.webp" in ent_setor.texto

    # Corrigir Markdown permite salvar com sucesso e limpa erro
    widget.editor_traducao.setPlainText(
        "Check ![Wall](imagens/mapa.webp) and [Guide](https://arestaclimb.com)."
    )
    qtbot.mouseClick(widget.btn_salvar, Qt.MouseButton.LeftButton)
    assert widget.label_erro_validacao.isVisible() is False
    ent_setor2 = model.obter_entrada_traducao_memoria("en", "SetUiTrad00001", "descricao")
    assert ent_setor2 is not None and ent_setor2.origem == "humano"

    # 5. Botão Limpar tradução remove a entrada via Undo/Redo
    qtbot.mouseClick(widget.btn_limpar, Qt.MouseButton.LeftButton)
    assert model.obter_entrada_traducao_memoria("en", "SetUiTrad00001", "descricao") is None
    historico.undo()
    assert model.obter_entrada_traducao_memoria("en", "SetUiTrad00001", "descricao") is not None

    # 6. Aplicar contexto `page:traducoes/ar` seleciona árabe e ativa direção RTL no editor de tradução
    widget.aplicar_contexto("page:traducoes/ar")
    assert widget.combo_idioma.currentData() == "ar"
    assert widget.editor_traducao.layoutDirection() == Qt.LayoutDirection.RightToLeft

    widget.aplicar_contexto("page:traducoes/ja")
    assert widget.combo_idioma.currentData() == "ja"
    assert widget.editor_traducao.layoutDirection() == Qt.LayoutDirection.LeftToRight

    widget.desconectar_sinais()


def test_widget_editor_traducoes_sem_modelo_desselecao_qundostack_e_sem_historico(qtbot) -> None:
    """Valida estados vazios, desseleção da lista, QUndoStack direto e execução sem histórico."""
    from PySide6.QtGui import QUndoStack

    widget_vazio = WidgetEditorTraducoes()
    qtbot.addWidget(widget_vazio)
    widget_vazio.atualizar_vista()
    widget_vazio._ao_salvar_traducao()
    assert widget_vazio.lista_campos.count() == 0

    model, _ = _criar_croqui_traducoes()
    stack = QUndoStack()
    widget_vazio.carregar_dados(model, stack)
    widget_vazio.lista_campos.setCurrentRow(-1)
    assert widget_vazio.btn_salvar.isEnabled() is False

    widget_vazio.lista_campos.setCurrentRow(0)
    widget_vazio.editor_traducao.setPlainText("Summary via QUndoStack")
    qtbot.mouseClick(widget_vazio.btn_salvar, Qt.MouseButton.LeftButton)
    assert stack.count() == 1
    assert model.obter_entrada_traducao_memoria("en", "CrqUiTrad00001", "resumo") is not None

    # Sem histórico -> executa redo diretamente
    widget_direto = WidgetEditorTraducoes(model=model, historico=None)
    qtbot.addWidget(widget_direto)
    widget_direto.lista_campos.setCurrentRow(0)
    widget_direto.editor_traducao.setPlainText("Direct save")
    qtbot.mouseClick(widget_direto.btn_salvar, Qt.MouseButton.LeftButton)
    ent = model.obter_entrada_traducao_memoria("en", "CrqUiTrad00001", "resumo")
    assert ent is not None and ent.texto == "Direct save"

    # Adiamento quando oculto dentro de uma janela visível (orçamento de UI) e recálculo no showEvent
    from PySide6.QtWidgets import QMainWindow, QStackedWidget

    janela = QMainWindow()
    stack_w = QStackedWidget(janela)
    janela.setCentralWidget(stack_w)
    outro = WidgetEditorTraducoes(model=model, historico=None)
    from PySide6.QtWidgets import QWidget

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
        EntradaTraducao(texto="Deferred update", hash_origem="0000000000000000", origem="ia"),
    )
    assert outro._atualizacao_pendente is True
    stack_w.setCurrentWidget(outro)
    qtbot.waitUntil(lambda: outro._atualizacao_pendente is False, timeout=2000)
    assert outro.editor_traducao.toPlainText() == "Deferred update"
