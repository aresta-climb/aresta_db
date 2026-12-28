# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from editor.controllers.compilacao_controller import CompilacaoController
from editor.models.compilacao_log import CompilacaoLog


class _PainelCompilacaoRegistrador:
    """View em memória que observa visibilidade e HTML renderizado pelo controlador."""

    def __init__(self) -> None:
        self.visivel: bool = False
        self.exibicoes: int = 0
        self.ocultacoes: int = 0
        self.html_atual: str = ""

    def exibir_painel(self) -> None:
        self.visivel = True
        self.exibicoes += 1

    def ocultar_painel(self) -> None:
        self.visivel = False
        self.ocultacoes += 1

    def atualizar_texto(self, html: str) -> None:
        self.html_atual = html


def test_controller_com_sucesso_oculta_painel_e_atualiza_modelo() -> None:
    model = CompilacaoLog()
    view = _PainelCompilacaoRegistrador()
    view.visivel = True

    controller = CompilacaoController(model, view)
    controller.processar_resultado(["Compilado."])

    assert model.obter_logs() == ["Compilado."]
    assert model.tem_avisos_ou_erros() is False
    assert view.visivel is False
    assert view.ocultacoes == 1
    assert view.exibicoes == 0


def test_controller_com_erros_e_avisos_exibe_painel_e_aplica_cores_html() -> None:
    model = CompilacaoLog()
    view = _PainelCompilacaoRegistrador()

    controller = CompilacaoController(model, view)
    mensagens = ["Erro: <X> & Y", "aviso: Z", "  normal"]
    controller.processar_resultado(mensagens)

    assert model.obter_logs() == mensagens
    assert model.tem_avisos_ou_erros() is True
    assert view.visivel is True
    assert view.exibicoes == 1
    assert '<span style="color: #D32F2F;">Erro: &lt;X&gt; &amp; Y</span>' in view.html_atual
    assert '<span style="color: #F57C00;">aviso: Z</span>' in view.html_atual
    assert '<span style="color: #333333;">&nbsp;&nbsp;normal</span>' in view.html_atual
    assert "<br>" in view.html_atual
    assert "white-space: pre-wrap" in view.html_atual


def test_controller_nao_marca_ferros_como_erro() -> None:
    model = CompilacaoLog()
    view = _PainelCompilacaoRegistrador()

    controller = CompilacaoController(model, view)
    controller.processar_resultado(
        [
            "[br_mg_ferros_ferros] (1/1)",
            "  Gerando thumbnail: imagens/capa_p0_i0.webp -> thumbnails\\br_mg_ferros_ferros.webp",
            "Aviso: apenas para exercitar a renderizacao HTML",
        ]
    )

    assert view.visivel is True
    assert "#D32F2F" not in view.html_atual
    assert '<span style="color: #333333;">[br_mg_ferros_ferros] (1/1)</span>' in view.html_atual
