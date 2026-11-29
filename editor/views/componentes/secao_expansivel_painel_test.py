# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para SecaoExpansivelPainel."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QLabel, QWidget

from editor.views.componentes.secao_expansivel_painel import SecaoExpansivelPainel


def test_secao_expansivel_inicia_fechada_quando_zero_abre_em_pendencia_e_permite_clique_manual(
    qtbot: Any,
) -> None:
    corpo = QWidget()
    lbl = QLabel("Conteúdo interno", corpo)
    _ = lbl

    secao = SecaoExpansivelPainel("Conflitos de Waypoint", iniciar_expandida=False)
    secao.definir_widget_conteudo(corpo)
    qtbot.addWidget(secao)
    secao.show()

    # 1. Quando atualizada com 0 pendências, permanece fechada exibindo seta ▶ e resumo "0"
    secao.atualizar_estado_reativo(possui_foco_ou_pendencia=False, texto_resumo="0")
    assert secao.esta_expandida is False
    assert secao.container_conteudo.isHidden() is True
    assert "▶" in secao.botao_cabecalho.text()
    assert secao.rotulo_resumo.text() == "0"

    # 2. Quando surge pendência ou seleção ativa, expande automaticamente com seta ▼!
    secao.atualizar_estado_reativo(
        possui_foco_ou_pendencia=True,
        texto_resumo="2 pendentes",
        cor_badge="#dc2626",
    )
    assert secao.esta_expandida is True
    assert secao.container_conteudo.isHidden() is False
    assert "▼" in secao.botao_cabecalho.text()
    assert secao.rotulo_resumo.text() == "2 pendentes"

    # 3. Quando a pendência zera novamente, fecha sozinha se não foi forçada aberta manualmente
    secao.atualizar_estado_reativo(possui_foco_ou_pendencia=False, texto_resumo="0")
    assert secao.esta_expandida is False

    # 4. Clique manual no cabeçalho abre e fecha livremente mesmo com 0 pendências
    secao.botao_cabecalho.click()
    assert secao.esta_expandida is True
    secao.atualizar_estado_reativo(possui_foco_ou_pendencia=False, texto_resumo="0")
    assert secao.esta_expandida is True  # respeita abertura manual
    secao.botao_cabecalho.click()
    assert secao.esta_expandida is False
