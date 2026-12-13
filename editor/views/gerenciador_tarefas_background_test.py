# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMainWindow, QWidget

from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake
from editor.views.gerenciador_tarefas_background import (
    FaixaVinculoCroqui,
    GerenciadorTarefasBackground,
    configurar_janela_independente_top_level,
    formatar_titulo_janela_background,
    reforcar_icone_nativo_janela,
)


class _JanelaTarefaFake(QWidget):
    def __init__(self, ao_fechar=None) -> None:
        super().__init__(None)
        configurar_janela_independente_top_level(self)
        self._ao_fechar = ao_fechar
        self.encerrada_cooperativamente = False

    def encerrar_cooperativamente(self) -> None:
        self.encerrada_cooperativamente = True
        self.close()

    def closeEvent(self, event) -> None:
        if self._ao_fechar is not None:
            self._ao_fechar()
        event.accept()


def test_formatar_titulo_e_faixa_vinculo_croqui_aciona_foco_editor(qtbot) -> None:
    assert formatar_titulo_janela_background("Coletar Betas") == "Coletar Betas"
    assert (
        formatar_titulo_janela_background("Coletar Betas (10/30)", nome_croqui="Serra do Cipó")
        == "[Serra do Cipó] Coletar Betas (10/30)"
    )
    assert (
        formatar_titulo_janela_background(
            "Mapa de Pontos (64%)",
            nome_croqui="Serra do Cipó",
            subtitulo="Morro da Pedreira",
        )
        == "[Serra do Cipó • Morro da Pedreira] Mapa de Pontos (64%)"
    )

    focados: list[int] = []
    faixa = FaixaVinculoCroqui(
        nome_croqui="Serra do Cipó",
        subtitulo="Morro da Pedreira",
        ao_focar_editor=lambda: focados.append(1),
    )
    qtbot.addWidget(faixa)
    faixa.show()

    assert "Serra do Cipó" in faixa.label_contexto.text()
    assert "Morro da Pedreira" in faixa.label_contexto.text()
    assert faixa.btn_focar_editor is not None
    faixa.btn_focar_editor.click()
    assert focados == [1]

    faixa.atualizar_contexto("Gruta do Baú")
    assert "Gruta do Baú" in faixa.label_contexto.text()
    assert "Morro da Pedreira" not in faixa.label_contexto.text()

    faixa_sem_botao = FaixaVinculoCroqui(nome_croqui="")
    qtbot.addWidget(faixa_sem_botao)
    assert "Croqui atual" in faixa_sem_botao.label_contexto.text()
    assert faixa_sem_botao.btn_focar_editor is None


def test_configurar_janela_top_level_e_reforcar_icone_nativo(qtbot, tmp_path: Path) -> None:
    adaptador_fake = AdaptadorPlataformaFake(tmp_path)
    icone_custom = tmp_path / "icone_teste.png"
    icone_custom.write_bytes(b"")

    pai_temp = QWidget()
    qtbot.addWidget(pai_temp)
    filha = QWidget(pai_temp)
    caminho_usado = configurar_janela_independente_top_level(filha, caminho_icone=icone_custom)
    qtbot.addWidget(filha)

    assert caminho_usado == icone_custom
    assert filha.parentWidget() is None
    assert bool(filha.windowFlags() & Qt.WindowType.Window)

    # Caminho padrão de canal e reforço nativo com adaptador injetado e padrão
    janela_padrao = QWidget()
    qtbot.addWidget(janela_padrao)
    caminho_padrao = configurar_janela_independente_top_level(janela_padrao)
    assert caminho_padrao.name != ""
    reforcar_icone_nativo_janela(janela_padrao, caminho_icone=caminho_padrao)

    reforcar_icone_nativo_janela(
        filha,
        caminho_icone=icone_custom,
        adaptador_plataforma=adaptador_fake,
    )
    assert len(adaptador_fake.icones_aplicados) == 1
    assert adaptador_fake.icones_aplicados[0][1] == str(icone_custom)


def test_gerenciador_instancia_unica_estados_pilula_persistencia_e_foco(qtbot) -> None:
    janela_dona = QMainWindow()
    qtbot.addWidget(janela_dona)
    janela_dona.show()

    notificacoes: list[str] = []
    gerenciador = GerenciadorTarefasBackground(
        janela_dona=janela_dona,
        ao_notificar=notificacoes.append,
    )
    assert gerenciador.container_pilulas.isHidden() is True
    assert gerenciador.obter_janela_tarefa("inexistente") is None
    assert gerenciador.obter_pilula_tarefa("inexistente") is None
    assert gerenciador.focar_janela_tarefa("inexistente") is False
    gerenciador.atualizar_pilula("inexistente", "Ignorado", "rodando")
    gerenciador.remover_tarefa("inexistente")

    criadas: list[_JanelaTarefaFake] = []

    def _criar_betas() -> QWidget:
        jan = _JanelaTarefaFake(ao_fechar=lambda: gerenciador.remover_tarefa("betas"))
        criadas.append(jan)
        return jan

    jan1, eh_nova1 = gerenciador.abrir_ou_focar_tarefa(
        chave="betas",
        fabrica_janela=_criar_betas,
        texto_pilula_inicial="🗂️ Coletar Betas (seleção)",
        estado_inicial="selecao",
    )
    assert eh_nova1 is True
    assert len(criadas) == 1
    assert gerenciador.obter_janela_tarefa("betas") is jan1
    assert gerenciador.container_pilulas.isHidden() is False

    pilula = gerenciador.obter_pilula_tarefa("betas")
    assert pilula is not None
    assert pilula.text() == "🗂️ Coletar Betas (seleção)"

    # Segunda chamada com a mesma chave não cria nova janela e reativa mesmo se minimizada
    jan1.showMinimized()
    jan2, eh_nova2 = gerenciador.abrir_ou_focar_tarefa(
        chave="betas",
        fabrica_janela=_criar_betas,
        texto_pilula_inicial="Outro texto",
        estado_inicial="rodando",
    )
    assert eh_nova2 is False
    assert jan2 is jan1
    assert len(criadas) == 1

    # Transições de estado da pílula: rodando -> concluido -> erro, permanecendo visível até fechar
    gerenciador.atualizar_pilula("betas", "⏳ Betas (10/20)", "rodando")
    assert pilula.text() == "⏳ Betas (10/20)"
    assert "#1565c0" in pilula.styleSheet()

    gerenciador.atualizar_pilula("betas", "✅ Betas (+8)", "concluido")
    gerenciador.notificar("Coleta concluída (+8 novos).")
    assert pilula.text() == "✅ Betas (+8)"
    assert "#2e7d32" in pilula.styleSheet()
    assert notificacoes == ["Coleta concluída (+8 novos)."]
    assert gerenciador.obter_pilula_tarefa("betas") is not None

    gerenciador.atualizar_pilula("betas", "⚠️ Betas (erro)", "erro")
    assert "#e65100" in pilula.styleSheet()

    # Clicar na pílula foca a janela secundária; focar_janela_dona foca a JanelaPrincipal
    pilula.click()
    assert jan1.isVisible() is True
    assert gerenciador.focar_janela_dona() is True

    # Só desaparece quando o usuário fecha a janela secundária
    jan1.close()
    assert gerenciador.obter_janela_tarefa("betas") is None
    assert gerenciador.obter_pilula_tarefa("betas") is None
    assert gerenciador.container_pilulas.isHidden() is True


def test_gerenciador_adia_mutacoes_durante_salvamento_e_encerra_tudo_limpo(qtbot) -> None:
    janela_dona = QMainWindow()
    qtbot.addWidget(janela_dona)

    estado_salvando = [True]
    ordem_execucao: list[str] = []
    gerenciador = GerenciadorTarefasBackground(
        janela_dona=janela_dona,
        esta_salvando=lambda: estado_salvando[0],
    )
    # Sem callback de notificação configurado, notificar é no-op seguro
    gerenciador.notificar("Sem callback")

    gerenciador.executar_ou_agendar_mutacao(lambda: ordem_execucao.append("lote_1"))
    gerenciador.executar_ou_agendar_mutacao(
        lambda: (ordem_execucao.append("lote_2_reentrante"), estado_salvando.__setitem__(0, True))[
            0
        ]  # type: ignore[func-returns-value]
    )
    gerenciador.executar_ou_agendar_mutacao(lambda: ordem_execucao.append("lote_3_pos_novo_save"))
    assert ordem_execucao == []

    # Se drenar enquanto ainda está salvando, permanece retido
    gerenciador.drenar_mutacoes_pendentes()
    assert ordem_execucao == []

    # Primeiro salvamento termina; lote_2 inicia novo salvamento, retendo lote_3 para o próximo ciclo
    estado_salvando[0] = False
    gerenciador.drenar_mutacoes_pendentes()
    assert ordem_execucao == ["lote_1", "lote_2_reentrante"]

    estado_salvando[0] = False
    gerenciador.drenar_mutacoes_pendentes()
    assert ordem_execucao == ["lote_1", "lote_2_reentrante", "lote_3_pos_novo_save"]

    # Quando não está salvando, executa imediatamente
    gerenciador.executar_ou_agendar_mutacao(lambda: ordem_execucao.append("imediato"))
    assert ordem_execucao[-1] == "imediato"

    # encerrar_tudo descarta mutações pendentes e fecha cooperativamente janelas com e sem protocolo
    estado_salvando[0] = True
    gerenciador.executar_ou_agendar_mutacao(lambda: ordem_execucao.append("descartado"))

    jan_coop = _JanelaTarefaFake(ao_fechar=lambda: gerenciador.remover_tarefa("t1"))
    jan_simples = QWidget()
    configurar_janela_independente_top_level(jan_simples)

    gerenciador.abrir_ou_focar_tarefa("t1", lambda: jan_coop, "⏳ Tarefa 1")
    gerenciador.abrir_ou_focar_tarefa("t2", lambda: jan_simples, "⏳ Tarefa 2")
    assert gerenciador.possui_tarefas_abertas() is True

    gerenciador.encerrar_tudo()
    estado_salvando[0] = False
    gerenciador.drenar_mutacoes_pendentes()

    assert jan_coop.encerrada_cooperativamente is True
    assert jan_simples.isVisible() is False
    assert gerenciador.possui_tarefas_abertas() is False
    assert "descartado" not in ordem_execucao
