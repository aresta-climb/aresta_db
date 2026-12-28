# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from PIL import Image
from PySide6.QtGui import QUndoCommand

from editor.core.workspace import ExperimentalWorkspace
from editor.legacy_views.area_principal import JanelaPrincipal
from scripts.migrador import obter_ultima_versao_migracao


class ComandoEdicaoTeste(QUndoCommand):
    def __init__(self, estado: dict[str, int]) -> None:
        super().__init__()
        self.estado = estado

    def undo(self) -> None:
        self.estado["valor"] = 0

    def redo(self) -> None:
        self.estado["valor"] = 1


def test_area_principal_historico_conexoes(qtbot):
    janela = JanelaPrincipal(iniciar_rede_mcp=False, ativar_trava_croqui=False)
    qtbot.addWidget(janela)
    try:
        # Inicialmente, desfazer e refazer devem estar desabilitados
        assert not janela.acao_desfazer.isEnabled()
        assert not janela.acao_refazer.isEnabled()

        # Empilha um comando
        estado = {"valor": -1}
        cmd = ComandoEdicaoTeste(estado)
        janela.historico.executar(cmd)

        # O comando roda (redo) imediatamente ao ser empilhado no QUndoStack
        assert estado["valor"] == 1

        # Desfazer deve habilitar, refazer continua desabilitado
        assert janela.acao_desfazer.isEnabled()
        assert not janela.acao_refazer.isEnabled()

        # Simula clique/gatilho no acao_desfazer
        janela.acao_desfazer.trigger()
        assert estado["valor"] == 0

        # Agora refazer deve estar habilitado, desfazer desabilitado
        assert not janela.acao_desfazer.isEnabled()
        assert janela.acao_refazer.isEnabled()

        # Simula clique/gatilho no acao_refazer
        janela.acao_refazer.trigger()
        assert estado["valor"] == 1

        # Limpa a pilha para que o closeEvent do Qtbot no teardown não trave mostrando messagebox
        janela.historico.obter_pilha().setClean()
    finally:
        janela._forcar_fechamento = True
        janela.close()


def test_janela_roteamento_foco(qtbot, tmp_path):
    pasta_raiz = tmp_path / "croqui_foco_hist"
    pasta_db = pasta_raiz / "database"
    pasta_imagens = pasta_db / "imagens"
    pasta_imagens.mkdir(parents=True)
    Image.new("RGB", (120, 120), color=(40, 120, 200)).save(
        pasta_imagens / "setor.webp", format="WEBP"
    )
    (pasta_db / "croqui.yaml").write_text(
        f"id: croqui_foco_hist\n"
        f"nome: Croqui Foco\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n"
        f"setores_ou_grupos:\n"
        f"  - setor:\n"
        f"      conteudo:\n"
        f"        nome: Setor Principal\n"
        f"        mapas:\n"
        f"          - caminho_imagem_mapa: imagens/setor.webp\n"
        f"            largura_mapa: 120\n"
        f"            altura_mapa: 120\n",
        encoding="utf-8",
    )

    janela = JanelaPrincipal(
        workspace=ExperimentalWorkspace(pasta_raiz),
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    qtbot.addWidget(janela)
    try:
        assert janela.croqui_model is not None

        # Muda para Imagens antes para confirmar a troca para Dados
        janela.acao_nav_imagens.trigger()
        assert janela.stack.currentIndex() == 2

        # Roteamento para Dados via sinal real do modelo
        janela.croqui_model.notificar_foco_requisitado("page:dados/node:root")
        assert janela.stack.currentIndex() == 1
        assert janela.pagina_dados.tem_editor_instanciado() is True

        # Roteamento para Mapas selecionando exatamente o mapa do setor
        janela.croqui_model.notificar_foco_requisitado("page:mapas/file:setor.webp")
        assert janela.stack.currentIndex() == 3
        assert janela.pagina_mapas.editor is not None
        assert janela.pagina_mapas.editor.msg_mapa_proxy is not None
        assert janela.pagina_mapas.editor.msg_mapa_proxy.caminho_imagem_mapa == "imagens/setor.webp"
    finally:
        janela._forcar_fechamento = True
        janela.close()
