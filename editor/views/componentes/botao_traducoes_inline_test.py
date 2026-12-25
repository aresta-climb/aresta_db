# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent, QUndoStack
from PySide6.QtWidgets import QApplication

from aresta_api.proto.generated import croqui_pb2
from editor.controllers.croqui_controller import CroquiController
from editor.core.traducoes_croqui import (
    EntradaTraducao,
    SidecarTraducao,
    calcular_hash_origem,
    idiomas_alvo_para,
)
from editor.models.croqui_model import CroquiModel


def _criar_model_com_resumo(resumo: str = "Resumo inicial") -> CroquiModel:
    croqui = croqui_pb2.Croqui(
        uid="CrqPop00000001",
        id="pedra-pop",
        nome="Pedra Popover",
        idioma_original="pt-BR",
        resumo=resumo,
    )
    return CroquiModel(croqui)


def test_botao_traducoes_inline_oculta_vazio_e_reflete_estados_reativos(qtbot) -> None:
    """Valida ocultação quando vazio, cores/textos (neutro, âmbar desatualizada, verde 8/8) e reatividade."""
    from editor.views.componentes.botao_traducoes_inline import BotaoTraducoesInline

    model = _criar_model_com_resumo("")
    controller = CroquiController(model, QUndoStack())
    botao = BotaoTraducoesInline(
        model=model,
        uid="CrqPop00000001",
        campo="resumo",
        obter_texto_original=lambda: str(model.obter_croqui_readonly().resumo),
        contexto_legivel="Pedra Popover · Resumo",
    )
    qtbot.addWidget(botao)

    # Texto vazio: pílula oculta e abrir_popover retorna None
    assert botao.isHidden() is True
    assert botao.abrir_popover() is None

    # Preenche resumo -> aparece neutro 0/8
    controller.alterar_primitivo(model.obter_croqui_readonly(), "resumo", "", "Resumo inicial")
    assert botao.isHidden() is False
    assert botao.text() == "🌐 0/8"
    assert "0/8" in botao.toolTip()

    # Campo não relacionado não altera nada
    controller.alterar_primitivo(
        model.obter_croqui_readonly(), "nome", "Pedra Popover", "Pedra Renomeada"
    )
    assert botao.text() == "🌐 0/8"

    # Tradução desatualizada -> estado âmbar com contagem de desatualizadas
    model.definir_entrada_traducao_memoria(
        "en",
        "CrqPop00000001",
        "resumo",
        EntradaTraducao(texto="Old summary", hash_origem="0000000000000000", origem="humano"),
    )
    assert "0/8 · 1 desat." in botao.text()

    # Todos os 8 idiomas atualizados -> estado verde 8/8
    h_atual = calcular_hash_origem("Resumo inicial")
    for loc in idiomas_alvo_para("pt-BR"):
        model.definir_sidecar_traducao_memoria(
            loc,
            SidecarTraducao(
                idioma=loc,
                entidades={
                    "CrqPop00000001": {
                        "resumo": EntradaTraducao(
                            texto=f"Trad {loc}", hash_origem=h_atual, origem="ia"
                        )
                    }
                },
            ),
        )
    assert botao.text() == "🌐 8/8"

    # Limpar texto original esconde novamente a pílula
    controller.alterar_primitivo(model.obter_croqui_readonly(), "resumo", "Resumo inicial", "")
    assert botao.isHidden() is True

    # Pílula de página base reage a mutações de `paginas`/`regras`/`conteudo`
    botao_pag = BotaoTraducoesInline(
        model=model,
        uid="CrqPop00000001",
        campo="paginas.regras.conteudo",
        obter_texto_original=lambda: str(
            model.obter_croqui_readonly().paginas.regras.conteudo.conteudo
        ),
        contexto_legivel="Pedra Popover · Página Regras",
    )
    qtbot.addWidget(botao_pag)
    assert botao_pag.isHidden() is True
    controller.alterar_primitivo(
        model.obter_croqui_readonly().paginas.regras.conteudo, "conteudo", "", "Regra 1"
    )
    assert botao_pag.isHidden() is False
    assert botao_pag.text() == "🌐 0/8"
    model.dado_alterado.emit(model.obter_croqui_readonly(), "regras")
    assert botao_pag.text() == "🌐 0/8"

    botao_pag.encerrar_recursos()
    botao.encerrar_recursos()
    assert botao.atualizar_estado() is None


def test_popover_traducoes_inline_rtl_navegacao_e_acoes_acp_mcp(qtbot) -> None:
    """Valida exibição do popover com 8 idiomas, RTL em árabe, navegação exata, ACP, MCP e tecla Esc."""
    from editor.views.componentes.botao_traducoes_inline import BotaoTraducoesInline

    model = _criar_model_com_resumo("Texto original longo")
    h_atual = calcular_hash_origem("Texto original longo")
    model.definir_entrada_traducao_memoria(
        "en",
        "CrqPop00000001",
        "resumo",
        EntradaTraducao(texto="A" * 240, hash_origem=h_atual, origem="humano"),
    )
    model.definir_entrada_traducao_memoria(
        "es",
        "CrqPop00000001",
        "resumo",
        EntradaTraducao(texto="Resumen antiguo", hash_origem="1111111111111111", origem="ia"),
    )
    model.definir_entrada_traducao_memoria(
        "ar",
        "CrqPop00000001",
        "resumo",
        EntradaTraducao(texto="ملخص حديث", hash_origem=h_atual, origem="ia"),
    )

    uris_focadas: list[str] = []
    prompts_ia: list[str] = []
    model.foco_requisitado.connect(uris_focadas.append)

    botao = BotaoTraducoesInline(
        model=model,
        uid="CrqPop00000001",
        campo="resumo",
        obter_texto_original=lambda: str(model.obter_croqui_readonly().resumo),
        contexto_legivel="Pedra Popover · Resumo",
        habilitar_acp=True,
        ao_solicitar_traducao_ia=prompts_ia.append,
    )
    qtbot.addWidget(botao)
    botao.show()

    popover = botao.abrir_popover()
    assert popover is not None
    assert popover.isVisible() is True
    assert len(popover.botoes_idiomas) == 8
    # Trunca prévia longa e aplica RTL somente no árabe
    assert popover.labels_preview["en"].text().endswith("…")
    assert "Anterior (IA):" in popover.labels_preview["es"].text()
    assert popover.labels_preview["ar"].layoutDirection() == Qt.LayoutDirection.RightToLeft
    assert popover.labels_preview["en"].layoutDirection() == Qt.LayoutDirection.LeftToRight
    assert popover.labels_preview["fr"].text() == "Sem tradução"
    assert popover.btn_traduzir_ia.isHidden() is False

    # Copiar prompt MCP no popover
    popover.btn_copiar_prompt_mcp.click()
    clip = QApplication.clipboard().text()
    assert "traduzir_croqui" in clip
    assert "CrqPop00000001" in clip
    assert "resumo" in clip
    assert "Copiado" in popover.btn_copiar_prompt_mcp.text()

    # Clicar em idioma específico dispara navegação exata de 4 segmentos e fecha o popover
    popover.botoes_idiomas["ar"].click()
    assert uris_focadas[-1] == "page:traducoes/ar/CrqPop00000001/resumo"
    assert popover.isVisible() is False

    # Reabrir e clicar em "Abrir na aba Traduções" escolhe 1º idioma pendente (es, desatualizada)
    popover2 = botao.abrir_popover()
    assert popover2 is not None
    popover2.btn_abrir_aba.click()
    assert uris_focadas[-1] == "page:traducoes/es/CrqPop00000001/resumo"

    # Reabrir e clicar em "Traduzir este campo com IA" envia prompt ao callback ACP
    popover3 = botao.abrir_popover()
    assert popover3 is not None
    popover3.btn_traduzir_ia.click()
    assert len(prompts_ia) == 1
    assert "CrqPop00000001" in prompts_ia[0]
    assert "traduzir_croqui" in prompts_ia[0]

    # Reabrir e testar tecla Esc + tecla comum + encerrar_recursos com popover aberto
    popover4 = botao.abrir_popover()
    assert popover4 is not None
    popover4.keyPressEvent(
        QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_A, Qt.KeyboardModifier.NoModifier)
    )
    assert popover4.isVisible() is True
    popover4.keyPressEvent(
        QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    )
    assert popover4.isVisible() is False

    # Popover aberto no teardown é fechado com segurança sem vazamento
    popover5 = botao.abrir_popover()
    assert popover5 is not None
    botao.encerrar_recursos()
    assert popover5.isVisible() is False


def test_popover_sem_acp_oculta_botao_ia_e_todos_atualizados_abre_primeiro_idioma(qtbot) -> None:
    """Valida ocultação do botão ACP quando desabilitado e fallback de idioma quando 100% traduzido."""
    from editor.views.componentes.botao_traducoes_inline import BotaoTraducoesInline

    model = _criar_model_com_resumo("Completo")
    h_atual = calcular_hash_origem("Completo")
    for loc in idiomas_alvo_para("pt-BR"):
        model.definir_entrada_traducao_memoria(
            loc,
            "CrqPop00000001",
            "resumo",
            EntradaTraducao(texto=f"OK {loc}", hash_origem=h_atual, origem="humano"),
        )

    uris_focadas: list[str] = []
    model.foco_requisitado.connect(uris_focadas.append)

    botao = BotaoTraducoesInline(
        model=model,
        uid="CrqPop00000001",
        campo="resumo",
        obter_texto_original=lambda: str(model.obter_croqui_readonly().resumo),
        contexto_legivel="Pedra Popover · Resumo",
        habilitar_acp=False,
    )
    qtbot.addWidget(botao)
    popover = botao.abrir_popover()
    assert popover is not None
    assert popover.btn_traduzir_ia.isHidden() is True
    popover.btn_abrir_aba.click()
    assert uris_focadas == ["page:traducoes/en/CrqPop00000001/resumo"]
    botao.encerrar_recursos()
