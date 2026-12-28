# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QKeyEvent, QUndoCommand
from PySide6.QtWidgets import QMainWindow

from editor.core.historico import GerenciadorHistorico, contexto_execucao_mcp
from editor.ia.catalogo_acp import GestorCatalogoAcp
from editor.ia.gerenciador_agente_ia import GerenciadorAgenteIa
from editor.ia.preferencias_ia import RepositorioPreferenciasIa
from editor.ia.registro_acp_fake import (
    AmbienteSistemaAcpFake,
    RegistroAcpFake,
    criar_zip_bytes,
    sha256_bytes,
)
from editor.ia.servidor_acp_fake import AcaoPromptFake, ServidorAcpFake
from editor.views.painel_agente_ia import PainelAgenteIa, WidgetPainelAgenteIa


class _CmdTeste(QUndoCommand):
    def __init__(self, estado: dict[str, int], antigo: int, novo: int) -> None:
        super().__init__()
        self._estado = estado
        self._antigo = antigo
        self._novo = novo

    def undo(self) -> None:
        self._estado["v"] = self._antigo

    def redo(self) -> None:
        self._estado["v"] = self._novo


def _criar_ambiente_teste(
    tmp_path: Path,
    *,
    acoes_prompt: list[AcaoPromptFake] | None = None,
    com_agy_local: bool = True,
    erro_registry: Exception | None = None,
    exigir_auth: bool = False,
    erro_init: Exception | None = None,
) -> tuple[GerenciadorAgenteIa, ServidorAcpFake]:
    dir_dados = tmp_path / "appdata"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    if com_agy_local:
        (bin_dir / "agy.exe").write_text("stub", encoding="utf-8")

    pacote_zip = criar_zip_bytes({"agy.exe": b"binario-fake"})
    sha_pacote = sha256_bytes(pacote_zip)
    url_zip = "https://cdn.example/antigravity-win.zip"

    registro = RegistroAcpFake(
        manifesto={
            "version": "1.0.0",
            "agents": [
                {
                    "id": "antigravity-acp",
                    "name": "Google Antigravity",
                    "version": "1.6.1",
                    "description": "Agente recomendado",
                    "distribution": {
                        "windows-x86_64": {
                            "archive": url_zip,
                            "sha256": sha_pacote,
                            "cmd": "agy.exe",
                            "args": ["acp"],
                        }
                    },
                },
                {
                    "id": "claude-acp",
                    "name": "Claude Agent",
                    "version": "1.0.0",
                    "description": "Agente secundário",
                    "distribution": {
                        "binary": {
                            "windows-x86_64": {
                                "archive": url_zip,
                                "sha256": sha_pacote,
                                "cmd": "agy.exe",
                                "args": [],
                            }
                        }
                    },
                },
            ],
        },
        arquivos_por_url={url_zip: pacote_zip},
        erro_json=erro_registry,
    )
    # Coloca binary no lugar correto do schema do Registry para antigravity-acp
    registro.manifesto["agents"][0]["distribution"] = {
        "binary": {
            "windows-x86_64": {
                "archive": url_zip,
                "sha256": sha_pacote,
                "cmd": "agy.exe",
                "args": ["acp"],
            }
        }
    }

    catalogo = GestorCatalogoAcp(
        diretorio_base=dir_dados,
        cliente_http=registro,
        ambiente=AmbienteSistemaAcpFake(
            sistema="win32",
            arquitetura="amd64",
            diretorios_busca=[bin_dir],
        ),
    )
    repo_pref = RepositorioPreferenciasIa(diretorio_base=dir_dados)
    fake_acp = ServidorAcpFake(
        exigir_autenticacao=exigir_auth,
        erro_initialize=erro_init,
        modelos_disponiveis=[
            ("gemini-4-carbon-high", "Gemini Carbon (High)"),
            ("gemini-4-neon-high", "Gemini Neon (High)"),
        ],
        acoes_prompt=acoes_prompt or [],
    )
    gerenciador = GerenciadorAgenteIa(
        catalogo=catalogo,
        repositorio_preferencias=repo_pref,
        fabrica_conexao=fake_acp.fabrica_conexao,
    )
    return gerenciador, fake_acp


def test_painel_agente_ia_estado_desconectado_instalacao_1_clique_e_mcp_externo(
    qtbot: Any, tmp_path: Path
) -> None:
    gerenciador, _fake = _criar_ambiente_teste(tmp_path, com_agy_local=False)
    cliques_mcp: list[bool] = []

    janela = QMainWindow()
    qtbot.addWidget(janela)
    dock = PainelAgenteIa(
        gerenciador=gerenciador,
        chave_janela="j_inst",
        porta_mcp=27378,
        ao_solicitar_conexao_mcp=lambda: cliques_mcp.append(True),
        parent=janela,
    )
    janela.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
    painel = dock.widget_conteudo

    try:
        assert dock.minimumWidth() >= 340
        assert painel.paginas.currentIndex() == 0

        # Aguarda catálogo carregar em segundo plano -> botão oferece instalação em 1 clique
        qtbot.waitUntil(lambda: len(painel.agentes_catalogo) == 2, timeout=3000)
        assert "Instalar" in painel.btn_conectar_antigravity.text()

        # Alternância de modo Chat <-> Agente Externo (MCP) embutido no painel + callback de ativação
        assert painel.paginas_modo.currentIndex() == 0
        assert painel.btn_modo_chat.isChecked() is True
        assert painel.btn_modo_mcp.isChecked() is False
        assert "menu-indicator" in painel.btn_configuracoes.styleSheet()
        assert painel.btn_configuracoes.width() >= 34

        painel.btn_modo_mcp.click()
        assert cliques_mcp == [True]
        assert painel.paginas_modo.currentIndex() == 1
        assert painel.btn_modo_mcp.isChecked() is True
        assert painel.btn_modo_chat.isChecked() is False
        assert "27378" in painel.widget_conexao_mcp.edit_url.text()

        # Volta ao modo Chat e valida que ação do menu ⚙ também alterna para o modo MCP embutido
        painel.btn_modo_chat.click()
        assert painel.paginas_modo.currentIndex() == 0
        painel.acao_mcp_externo.trigger()
        assert painel.paginas_modo.currentIndex() == 1
        painel.acao_trocar_agente.trigger()
        assert painel.paginas_modo.currentIndex() == 0

        # Expandir outros agentes exibe lista secundária e comando customizado
        assert painel.container_outros_agentes.isHidden()
        painel.btn_outros_agentes.click()
        assert not painel.container_outros_agentes.isHidden()
        assert painel.lista_outros_agentes.count() == 1

        # Clique no botão principal instala o binário SHA-256 em segundo plano e conecta automaticamente
        painel.btn_conectar_antigravity.click()
        qtbot.waitUntil(
            lambda: gerenciador.esta_conectado and painel.paginas.currentIndex() == 1, timeout=4000
        )
        assert "Antigravity" in painel.label_status_agente.text()
    finally:
        dock.encerrar()
        gerenciador.encerrar()


def test_painel_agente_ia_chat_streaming_anexo_confirmacao_pr_undo_e_cancelamento(
    qtbot: Any, tmp_path: Path
) -> None:
    gerenciador, fake = _criar_ambiente_teste(
        tmp_path,
        com_agy_local=True,
        acoes_prompt=[
            AcaoPromptFake(
                pensamento="Consultando croqui...",
                pedir_permissao_ferramenta="call_mcp_tool",
                raw_input_permissao={
                    "ServerName": "editor-aresta",
                    "ToolName": "aresta_criar_pull_request",
                    "Arguments": {"titulo": "Atualiza Serra"},
                },
                chunks_texto=["**Pronto!** ", "Via atualizada."],
                tokens_usados=1500,
                limite_tokens=100000,
            ),
            AcaoPromptFake(aguardar_cancelamento=True, chunks_texto=["Parcial."]),
            AcaoPromptFake(chunks_texto=["Avaliação de betas iniciada."]),
        ],
    )
    historico = GerenciadorHistorico()
    estado = {"v": 0}
    confirmacoes_undo: list[str] = []
    pdf_teste = tmp_path / "setor.pdf"
    pdf_teste.write_bytes(b"%PDF-1.4")

    painel = WidgetPainelAgenteIa(
        gerenciador=gerenciador,
        chave_janela="j_chat",
        porta_mcp=27378,
        id_croqui="br_mg_cipo",
        nome_croqui="Serra do Cipó",
        historico=historico,
        selecionador_arquivo=lambda: str(pdf_teste),
        confirmador_undo_intercalado=lambda msg: confirmacoes_undo.append(msg) or True,
    )
    qtbot.addWidget(painel)

    try:
        qtbot.waitUntil(lambda: len(painel.agentes_catalogo) == 2, timeout=3000)
        # Conecta Antigravity já detectado localmente
        painel.btn_conectar_antigravity.click()
        qtbot.waitUntil(
            lambda: painel.paginas.currentIndex() == 1 and painel.combo_modelo.count() == 2,
            timeout=3000,
        )

        # Anexa arquivo via botão + também via Drag & Drop
        painel.btn_anexar.click()
        assert "setor.pdf" in painel.label_anexos.text()

        img_drop = tmp_path / "topo.png"
        img_drop.write_bytes(b"\x89PNG\r\n\x1a\n")
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(img_drop))])
        ev_enter = QDragEnterEvent(
            QPointF(10, 10),
            Qt.DropAction.CopyAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        painel.dragEnterEvent(ev_enter)
        assert ev_enter.isAccepted()
        ev_drop = QDropEvent(
            QPointF(10, 10),
            Qt.DropAction.CopyAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        painel.dropEvent(ev_drop)
        assert "topo.png" in painel.label_anexos.text()

        # Troca de modelo
        painel.combo_modelo.setCurrentIndex(1)
        qtbot.waitUntil(lambda: len(fake.modelos_selecionados) == 1, timeout=3000)

        # Envia mensagem via Enter no campo de texto e executa mutação MCP no histórico
        painel.edit_mensagem.setPlainText("Envie o PR do croqui")
        ev_enter_key = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier
        )
        painel.edit_mensagem.keyPressEvent(ev_enter_key)
        with contexto_execucao_mcp():
            historico.executar(_CmdTeste(estado, 0, 10))

        # Confirmação inline de aresta_criar_pull_request aparece no chat -> usuário aprova
        qtbot.waitUntil(lambda: len(painel.cards_confirmacao) == 1, timeout=3000)
        card_conf = painel.cards_confirmacao[0]
        card_conf.btn_aprovar.click()

        # Aguarda fim do turno, streaming coalescido e botão "Desfazer ações deste turno"
        qtbot.waitUntil(
            lambda: len(painel.botoes_desfazer_turno) == 1 and not painel.btn_enviar.isHidden(),
            timeout=3000,
        )
        qtbot.wait(50)
        assert (
            "1.500" in painel.label_uso_contexto.text()
            or "1,500" in painel.label_uso_contexto.text()
            or "1500" in painel.label_uso_contexto.text()
        )
        assert "Desfazer ações deste turno" in painel.botoes_desfazer_turno[0].text()

        # Intercala edição humana antes de clicar em Desfazer -> aciona confirmação e reverte tudo
        historico.executar(_CmdTeste(estado, 10, 20))
        painel.botoes_desfazer_turno[0].click()
        assert len(confirmacoes_undo) == 1
        assert estado["v"] == 0

        # Turno cancelado cooperativamente com mutação parcial -> botão "Desfazer alterações parciais"
        painel.edit_mensagem.setPlainText("Operação longa")
        painel.btn_enviar.click()
        with contexto_execucao_mcp():
            historico.executar(_CmdTeste(estado, 0, 5))
        qtbot.waitUntil(lambda: fake.aguardando_cancelamento_evento.is_set(), timeout=3000)
        painel.btn_parar.click()
        qtbot.waitUntil(lambda: len(painel.botoes_desfazer_turno) == 2, timeout=3000)
        assert "Desfazer alterações parciais" in painel.botoes_desfazer_turno[1].text()
        painel.botoes_desfazer_turno[1].click()
        assert estado["v"] == 0

        # Despacho programático (ex: botão Avaliar Betas com IA) + Nova conversa
        painel.despachar_prompt_programatico("Avalie os betas não scorados")
        qtbot.waitUntil(lambda: len(fake.prompts_recebidos) == 3, timeout=3000)
        qtbot.waitUntil(lambda: painel.btn_parar.isHidden(), timeout=3000)

        painel.btn_nova_conversa.click()
        qtbot.waitUntil(lambda: len(fake.sessoes_criadas) == 2, timeout=3000)
    finally:
        painel.encerrar()
        gerenciador.encerrar()


def test_painel_agente_ia_offline_auth_expirada_crash_comando_custom_e_handoff(
    qtbot: Any, tmp_path: Path
) -> None:
    # 1. Modo offline + comando customizado + auth expirada + handoff
    gerenciador, fake = _criar_ambiente_teste(
        tmp_path,
        com_agy_local=False,
        erro_registry=ConnectionError("sem rede"),
        exigir_auth=True,
        acoes_prompt=[AcaoPromptFake(chunks_texto=["Resposta após login"])],
    )
    painel = WidgetPainelAgenteIa(
        gerenciador=gerenciador,
        chave_janela="j_off",
        porta_mcp=27378,
    )
    qtbot.addWidget(painel)

    try:
        qtbot.waitUntil(lambda: not painel.banner_alerta.isHidden(), timeout=3000)
        assert (
            "internet" in painel.label_banner.text().lower()
            or "offline" in painel.label_banner.text().lower()
        )

        # Despacho programático enquanto desconectado exibe orientação sem travar
        painel.despachar_prompt_programatico("Prompt desconectado")
        assert not painel.banner_alerta.isHidden()

        # Conecta comando customizado -> erro de autenticação -> banner "Entrar novamente" -> autentica -> cria sessão
        painel.edit_comando_custom.setText("agy")
        painel.edit_args_custom.setText("acp")
        painel.btn_conectar_custom.click()
        qtbot.waitUntil(lambda: "Entrar" in painel.btn_acao_banner.text(), timeout=3000)
        painel.btn_acao_banner.click()
        qtbot.waitUntil(lambda: "oauth-personal" in fake.metodos_autenticados, timeout=3000)
        qtbot.waitUntil(lambda: gerenciador.obter_sessao_janela("j_off") is not None, timeout=3000)

        # Envia 1 mensagem e faz handoff para um segundo painel (simulando TelaDeCarregamento -> JanelaPrincipal)
        painel.despachar_prompt_programatico("Oi após login")
        qtbot.waitUntil(
            lambda: painel.btn_parar.isHidden() and len(fake.prompts_recebidos) == 1, timeout=3000
        )
        assert gerenciador.preparar_handoff("j_off") is True
        sessao_ho = gerenciador.consumir_handoff(chave_destino="j_destino", id_croqui="c_novo")
        assert sessao_ho is not None

        painel_dest = WidgetPainelAgenteIa(
            gerenciador=gerenciador,
            chave_janela="j_destino",
            porta_mcp=27378,
            id_croqui="c_novo",
        )
        qtbot.addWidget(painel_dest)
        painel_dest.anexar_sessao_existente(sessao_ho)
        assert painel_dest.paginas.currentIndex() == 1
        assert painel_dest.layout_mensagens.count() >= 2
        painel_dest.encerrar()
    finally:
        painel.encerrar()
        gerenciador.encerrar()

    # 2. Crash no handshake -> banner explícito com botão "Reiniciar agente"
    gerenciador_err, fake_err = _criar_ambiente_teste(
        tmp_path / "crash",
        com_agy_local=True,
        erro_init=RuntimeError("crash processo"),
    )
    painel_err = WidgetPainelAgenteIa(
        gerenciador=gerenciador_err,
        chave_janela="j_err",
        porta_mcp=27378,
    )
    qtbot.addWidget(painel_err)
    try:
        qtbot.waitUntil(lambda: len(painel_err.agentes_catalogo) == 2, timeout=3000)
        painel_err.btn_conectar_antigravity.click()
        qtbot.waitUntil(lambda: "Reiniciar" in painel_err.btn_acao_banner.text(), timeout=3000)
        fake_err.erro_initialize = None
        painel_err.btn_acao_banner.click()
        qtbot.waitUntil(
            lambda: (
                gerenciador_err.esta_conectado
                and gerenciador_err.obter_sessao_janela("j_err") is not None
                and painel_err.banner_alerta.isHidden()
            ),
            timeout=3000,
        )
    finally:
        painel_err.encerrar()
        gerenciador_err.encerrar()


def test_painel_agente_ia_multi_janela_erros_instalacao_manual_shift_enter_e_undo_recusado(
    qtbot: Any, tmp_path: Path
) -> None:
    dir_dados = tmp_path / "appdata_m"
    bin_dir = tmp_path / "bin_m"
    bin_dir.mkdir(parents=True)
    (bin_dir / "agy.exe").write_text("stub", encoding="utf-8")

    url_bad = "https://cdn.example/bad.zip"
    registro = RegistroAcpFake(
        manifesto={
            "version": "1.0.0",
            "agents": [
                {
                    "id": "antigravity-acp",
                    "name": "Google Antigravity",
                    "version": "1.6.1",
                    "description": "Local",
                    "distribution": {},
                },
                {
                    "id": "agente-manual",
                    "name": "Agente Manual",
                    "version": "1.0.0",
                    "description": "Sem binário",
                    "distribution": {},
                },
                {
                    "id": "agente-hash-errado",
                    "name": "Agente Hash Errado",
                    "version": "1.0.0",
                    "description": "Falha SHA-256",
                    "distribution": {
                        "binary": {
                            "windows-x86_64": {
                                "archive": url_bad,
                                "sha256": "0" * 64,
                                "cmd": "x.exe",
                                "args": [],
                            }
                        }
                    },
                },
            ],
        },
        arquivos_por_url={url_bad: criar_zip_bytes({"x.exe": b"corrompido"})},
    )
    catalogo = GestorCatalogoAcp(
        diretorio_base=dir_dados,
        cliente_http=registro,
        ambiente=AmbienteSistemaAcpFake(
            sistema="win32",
            arquitetura="amd64",
            diretorios_busca=[bin_dir],
        ),
    )
    repo_pref = RepositorioPreferenciasIa(diretorio_base=dir_dados)
    fake = ServidorAcpFake(
        modelos_disponiveis=[
            ("gemini-4-carbon-high", "Gemini Carbon (High)"),
            ("gemini-4-neon-high", "Gemini Neon (High)"),
        ],
        acoes_prompt=[
            AcaoPromptFake(chunks_texto=["Prompt enfileirado ok"]),
            AcaoPromptFake(
                pensamento="Pensando em j1...",
                pedir_permissao_ferramenta="call_mcp_tool",
                raw_input_permissao={
                    "ServerName": "editor-aresta",
                    "ToolName": "aresta_criar_pull_request",
                    "Arguments": {},
                },
                chunks_texto=["Resposta janela 1"],
                tokens_usados=500,
                limite_tokens=10000,
            ),
            AcaoPromptFake(erro_prompt=RuntimeError("erro prompt generico")),
        ],
    )
    gerenciador = GerenciadorAgenteIa(
        catalogo=catalogo,
        repositorio_preferencias=repo_pref,
        fabrica_conexao=fake.fabrica_conexao,
    )

    historico = GerenciadorHistorico()
    estado = {"v": 0}
    historico.executar(_CmdTeste(estado, 0, 1))  # índice base = 1 antes do turno
    dock_1 = PainelAgenteIa(
        gerenciador=gerenciador,
        chave_janela="j1",
        porta_mcp=27378,
        id_croqui="c1",
        historico=historico,
        selecionador_arquivo=lambda: "",
        confirmador_undo_intercalado=lambda _m: False,
        carregar_catalogo_automatico=True,
    )
    qtbot.addWidget(dock_1)
    p1 = dock_1.widget_conteudo

    # Segundo painel sem catálogo automático e sem callback MCP (para testar isolamento multi-janela)
    p2 = WidgetPainelAgenteIa(
        gerenciador=gerenciador,
        chave_janela="j2",
        porta_mcp=27379,
        id_croqui="c2",
        carregar_catalogo_automatico=False,
    )
    qtbot.addWidget(p2)

    try:
        qtbot.waitUntil(lambda: len(p1.agentes_catalogo) == 3, timeout=3000)

        # 1. Agente inexistente, agente sem binário, comando custom vazio e seleção vazia na lista
        p1.conectar_agente_por_id("nao_existe")
        assert "não está disponível" in p1.label_banner.text()

        p1.btn_conectar_selecionado.click()  # nada selecionado -> no-op
        # Ordenação alfabética: row 0 = Agente Hash Errado, row 1 = Agente Manual
        p1.lista_outros_agentes.setCurrentRow(1)  # agente-manual (sem binário)
        p1.btn_conectar_selecionado.click()
        assert "instalador automático" in p1.label_banner.text()

        # Duplo clique no agente com SHA-256 inválido -> falha de instalação exibida no banner
        item_hash = p1.lista_outros_agentes.item(0)
        assert item_hash is not None
        p1.lista_outros_agentes.itemDoubleClicked.emit(item_hash)
        qtbot.waitUntil(lambda: "Falha na instalação" in p1.label_banner.text(), timeout=3000)

        p1.btn_conectar_custom.click()
        assert "Informe o executável" in p1.label_banner.text()

        # Sem callback MCP em p2, alternar para modo MCP embutido funciona normalmente sem erro
        p2.btn_modo_mcp.click()
        assert p2.paginas_modo.currentIndex() == 1
        assert "27379" in p2.widget_conexao_mcp.edit_url.text()
        p2.btn_modo_chat.click()
        assert p2.paginas_modo.currentIndex() == 0

        # 2. Conecta Antigravity -> j1 e j2 recebem sessões isoladas; enfileira prompt antes de j2 estar pronta
        fake.atraso_new_session_s = 0.08
        p1.btn_conectar_antigravity.click()
        qtbot.waitUntil(lambda: gerenciador.esta_conectado, timeout=3000)
        p2.despachar_prompt_programatico("Prompt enfileirado antes de sessao_pronta")
        qtbot.waitUntil(
            lambda: (
                gerenciador.obter_sessao_janela("j1") is not None
                and gerenciador.obter_sessao_janela("j2") is not None
                and len(fake.prompts_recebidos) == 1
            ),
            timeout=3000,
        )
        fake.atraso_new_session_s = 0.0

        # 3. Shift+Enter insere quebra de linha (não envia), envio vazio ignorado, anexo cancelado e drag inválido ignorado
        ev_shift = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier
        )
        p1.edit_mensagem.keyPressEvent(ev_shift)
        p1.btn_enviar.click()  # texto vazio -> ignorado
        p1.btn_anexar.click()  # selecionador retorna "" -> ignorado

        txt_invalido = tmp_path / "script.exe"
        txt_invalido.write_text("x", encoding="utf-8")
        mime_inv = QMimeData()
        mime_inv.setUrls([QUrl.fromLocalFile(str(txt_invalido))])
        ev_drag_inv = QDragEnterEvent(
            QPointF(5, 5),
            Qt.DropAction.CopyAction,
            mime_inv,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        p1.dragEnterEvent(ev_drag_inv)
        assert not ev_drag_inv.isAccepted()

        # 4. Turno em j1 (p2 ignora eventos de j1!) + undo recusado + recuo manual além do turno + erro de prompt
        dock_1.despachar_prompt_programatico("Atualize j1")
        with contexto_execucao_mcp():
            historico.executar(_CmdTeste(estado, 0, 5))
        qtbot.waitUntil(lambda: len(p1.cards_confirmacao) == 1, timeout=3000)
        assert len(p2.cards_confirmacao) == 0
        p1.cards_confirmacao[0].btn_recusar.click()
        qtbot.waitUntil(lambda: len(p1.botoes_desfazer_turno) == 1, timeout=3000)

        # Intercala edição humana -> usuário recusa confirmação -> estado mantido
        historico.executar(_CmdTeste(estado, 5, 9))
        p1.botoes_desfazer_turno[0].click()
        assert estado["v"] == 9

        # Handoff com botão de desfazer preservado via dock_1.anexar_sessao_existente
        assert gerenciador.preparar_handoff("j1") is True
        sessao_j1 = gerenciador.consumir_handoff(
            chave_destino="j1", id_croqui="c1", historico=historico
        )
        assert sessao_j1 is not None
        dock_1.anexar_sessao_existente(sessao_j1)
        assert len(p1.botoes_desfazer_turno) == 1

        # Recua manualmente abaixo do índice inicial (1 -> 0) -> clicar em Desfazer exibe aviso no banner
        historico.desfazer()
        historico.desfazer()
        historico.desfazer()
        p1.botoes_desfazer_turno[0].click()
        assert "recuado manualmente" in p1.label_banner.text()

        # Erro de prompt genérico exibido no banner (sanitizado)
        p1.edit_mensagem.setPlainText("Disparar erro prompt")
        p1.btn_enviar.click()
        qtbot.waitUntil(
            lambda: "Erro durante a execução da conversa" in p1.label_banner.text(),
            timeout=3000,
        )

        # Autenticação expirada durante uma sessão já existente -> clicar Entrar novamente reautentica sem recriar sessão
        gerenciador.autenticacao_necessaria.emit([])
        p1.btn_acao_banner.click()
        qtbot.waitUntil(lambda: "oauth-personal" in fake.metodos_autenticados, timeout=3000)

        # Sessão sem lista de modelos (combo vazio) e erro direcionado a outra janela
        gerenciador.sessao_pronta.emit("j1", "sid-sem-modelos", [])
        assert p1.combo_modelo.count() == 0

        gerenciador.erro_ocorrido.emit("outra_janela", "sessao", "erro alheio")
        assert "erro alheio" not in p1.label_banner.text()

        # Estado de desconexão e encerrar() idempotente
        gerenciador.estado_conexao_alterado.emit(False, "")
        assert p1.label_status_agente.text() == "Desconectado"
        dock_1.encerrar()
        dock_1.encerrar()
    finally:
        dock_1.encerrar()
        p2.encerrar()
        gerenciador.encerrar()


def test_painel_aplica_modelo_preferido_handoff_meio_turno_e_banner_crash_processo(
    qtbot: Any, tmp_path: Path
) -> None:
    from PySide6.QtWidgets import QTextBrowser

    from editor.ia.catalogo_acp import ComandoAgenteResolvido
    from editor.ia.preferencias_ia import PreferenciasIa

    dir_dados = tmp_path / "appdata_v2"
    repo_pref = RepositorioPreferenciasIa(diretorio_base=dir_dados)
    repo_pref.salvar(
        PreferenciasIa(
            agente_selecionado_id="antigravity-acp",
            modelo_preferido="gemini-4-neon-high",
        )
    )
    catalogo = GestorCatalogoAcp(
        diretorio_base=dir_dados,
        cliente_http=RegistroAcpFake(),
        ambiente=AmbienteSistemaAcpFake(sistema="win32", arquitetura="amd64"),
    )
    fake = ServidorAcpFake(
        modelos_disponiveis=[
            ("gemini-4-carbon-high", "Gemini Carbon (High)"),
            ("gemini-4-neon-high", "Gemini Neon (High)"),
        ],
        acoes_prompt=[
            AcaoPromptFake(
                chunks_texto=["Começo da resposta. "],
                aguardar_liberacao_meio_turno=True,
                chunks_pos_liberacao=["Final da resposta pós-handoff!"],
            )
        ],
    )
    gerenciador = GerenciadorAgenteIa(
        catalogo=catalogo,
        repositorio_preferencias=repo_pref,
        fabrica_conexao=fake.fabrica_conexao,
    )
    historico = GerenciadorHistorico()
    estado = {"v": 0}
    painel_origem = WidgetPainelAgenteIa(
        gerenciador=gerenciador,
        chave_janela="origem_mid",
        porta_mcp=27378,
        carregar_catalogo_automatico=False,
    )
    painel_destino = WidgetPainelAgenteIa(
        gerenciador=gerenciador,
        chave_janela="destino_mid",
        porta_mcp=27378,
        id_croqui="c_mid",
        historico=historico,
        carregar_catalogo_automatico=False,
    )
    qtbot.addWidget(painel_origem)
    qtbot.addWidget(painel_destino)

    try:
        gerenciador.conectar_agente(
            ComandoAgenteResolvido(
                agente_id="antigravity-acp",
                nome_exibicao="Google Antigravity",
                comando="agy",
                args=["acp"],
            ),
            persistir_preferencia=False,
        )
        # 1. Ao criar a sessão, modelo_preferido salvo é tanto selecionado na UI quanto enviado ao agente ACP
        qtbot.waitUntil(
            lambda: any(mid == "gemini-4-neon-high" for _, mid in fake.modelos_selecionados),
            timeout=3000,
        )
        assert painel_origem.combo_modelo.currentData() == "gemini-4-neon-high"

        # 2. Inicia turno na origem, faz handoff NO MEIO DO TURNO e continua recebendo stream + Undo no destino
        painel_origem.despachar_prompt_programatico("Converta PDF no meio do turno")
        qtbot.waitUntil(lambda: fake.pausado_meio_turno_evento.is_set(), timeout=3000)
        qtbot.waitUntil(
            lambda: bool(
                (s := gerenciador.obter_sessao_janela("origem_mid"))
                and "".join(s.buffer_resposta_atual)
            ),
            timeout=3000,
        )

        assert gerenciador.preparar_handoff("origem_mid") is True
        sessao_mid = gerenciador.consumir_handoff(
            chave_destino="destino_mid",
            id_croqui="c_mid",
            historico=historico,
        )
        assert sessao_mid is not None
        painel_destino.anexar_sessao_existente(sessao_mid)
        assert not painel_destino.btn_parar.isHidden()
        assert painel_destino.btn_enviar.isHidden()

        with contexto_execucao_mcp():
            historico.executar(_CmdTeste(estado, 0, 55))
        fake.liberar_meio_turno()
        qtbot.waitUntil(
            lambda: (
                painel_destino.btn_parar.isHidden()
                and len(painel_destino.botoes_desfazer_turno) == 1
            ),
            timeout=3000,
        )
        textos_renderizados = " ".join(
            b.toPlainText() for b in painel_destino.area_mensagens.findChildren(QTextBrowser)
        )
        assert "Começo da resposta." in textos_renderizados
        assert "Final da resposta pós-handoff!" in textos_renderizados

        painel_destino.botoes_desfazer_turno[0].click()
        assert estado["v"] == 0

        # 3. Queda inesperada do subprocesso ACP pós-handshake exibe banner com "Reiniciar agente"
        fake.simular_queda_processo(codigo_saida=137)
        qtbot.waitUntil(
            lambda: (
                not painel_destino.banner_alerta.isHidden()
                and painel_destino.btn_acao_banner.text() == "Reiniciar agente"
            ),
            timeout=3000,
        )
        painel_destino.btn_acao_banner.click()
        qtbot.waitUntil(
            lambda: (
                len(fake.comandos_iniciados) >= 2
                and gerenciador.esta_conectado
                and painel_destino.banner_alerta.isHidden()
            ),
            timeout=3000,
        )
    finally:
        painel_origem.encerrar()
        painel_destino.encerrar()
        gerenciador.encerrar()


def test_painel_agente_ia_usa_qthread_close_event_e_coleta_sem_ciclos(
    qtbot: Any, tmp_path: Path
) -> None:
    """Garante QThread no painel, closeEvent seguro (standalone vs docked) e coleta sem ciclos."""
    import threading
    import weakref

    from PySide6.QtWidgets import QApplication, QMainWindow

    def _executar() -> tuple[
        weakref.ref[WidgetPainelAgenteIa],
        weakref.ref[PainelAgenteIa],
        weakref.ref[GerenciadorAgenteIa],
    ]:
        ger, _fake = _criar_ambiente_teste(tmp_path / "ciclo", com_agy_local=True)
        painel = WidgetPainelAgenteIa(
            gerenciador=ger,
            chave_janela="j_ciclo",
            porta_mcp=27378,
            carregar_catalogo_automatico=True,
        )
        assert not any(t.name == "aresta-catalogo-acp" for t in threading.enumerate())
        qtbot.waitUntil(lambda: len(painel.agentes_catalogo) == 2, timeout=3000)

        # closeEvent em WidgetPainelAgenteIa encerra e desconecta sinais de forma determinística
        ref_p = weakref.ref(painel)
        painel.close()
        ger.erro_ocorrido.emit("j_ciclo", "prompt", "Erro ignorado pós-close")
        assert painel.label_banner.text() == ""

        # PainelAgenteIa acoplado em QMainWindow NÃO se desconecta ao ser ocultado via close()
        janela = QMainWindow()
        dock_acoplado = PainelAgenteIa(
            gerenciador=ger,
            chave_janela="j_dock_acoplado",
            porta_mcp=27378,
            carregar_catalogo_automatico=False,
            parent=janela,
        )
        dock_acoplado.close()
        ger.erro_ocorrido.emit("j_dock_acoplado", "prompt", "Dock acoplado continua conectado")
        assert (
            dock_acoplado.widget_conteudo.label_banner.text() == "Dock acoplado continua conectado"
        )
        dock_acoplado.encerrar()
        janela.close()

        # PainelAgenteIa top-level (sem pai) encerra via closeEvent
        dock_avulso = PainelAgenteIa(
            gerenciador=ger,
            chave_janela="j_dock_avulso",
            porta_mcp=27378,
            carregar_catalogo_automatico=False,
        )
        ref_d = weakref.ref(dock_avulso)
        dock_avulso.close()
        ger.erro_ocorrido.emit("j_dock_avulso", "prompt", "Erro ignorado dock avulso")
        assert dock_avulso.widget_conteudo.label_banner.text() == ""

        # Callback MCP retornando (porta, ativo) atualiza dinamicamente o WidgetConexaoMcp embutido
        p_porta = WidgetPainelAgenteIa(
            gerenciador=ger,
            chave_janela="j_porta",
            porta_mcp=27378,
            ao_solicitar_conexao_mcp=lambda: (27999, True),
            carregar_catalogo_automatico=False,
        )
        p_porta.btn_modo_mcp.click()
        assert p_porta.paginas_modo.currentIndex() == 1
        assert p_porta.widget_conexao_mcp.edit_url.text() == "http://127.0.0.1:27999/mcp"
        p_porta.encerrar()

        ger.encerrar()
        return ref_p, ref_d, weakref.ref(ger)

    ref_painel, ref_dock, ref_ger = _executar()
    QApplication.processEvents()
    assert ref_painel() is None
    assert ref_dock() is None
    assert ref_ger() is None


def test_painel_agente_ia_wrappers_padrao_anexo_e_undo_via_provedor_dialogos(
    qtbot: Any,
    tmp_path: Path,
) -> None:
    """Exercita os wrappers padrão de seleção de anexo e confirmação de undo intercalado via provedor de diálogos."""
    from editor.views.dialogos_mensagem import BotaoPadrao
    from editor.views.dialogos_sistema_fake import usar_dialogos_sistema_fake

    gerenciador, _fake = _criar_ambiente_teste(tmp_path)
    historico = GerenciadorHistorico()
    estado = {"v": 0}
    historico.executar(_CmdTeste(estado, 0, 1))

    painel = WidgetPainelAgenteIa(
        gerenciador=gerenciador,
        chave_janela="j_padrao",
        porta_mcp=27380,
        id_croqui="c_padrao",
        historico=historico,
        carregar_catalogo_automatico=True,
    )
    qtbot.addWidget(painel)
    anexo = tmp_path / "croqui.pdf"
    anexo.write_bytes(b"%PDF-1.4")

    try:
        qtbot.waitUntil(lambda: len(painel.agentes_catalogo) >= 1, timeout=3000)
        painel.conectar_agente_por_id("antigravity-acp")
        qtbot.waitUntil(
            lambda: gerenciador.obter_sessao_janela("j_padrao") is not None, timeout=3000
        )

        with usar_dialogos_sistema_fake() as provedor:
            provedor.enfileirar_arquivo_abrir(str(anexo))
            painel.btn_anexar.click()
            assert len(provedor.arquivos_solicitados) == 1
        assert "croqui.pdf" in painel.label_anexos.text()

        painel.despachar_prompt_programatico("Aplicar edição")
        with contexto_execucao_mcp():
            historico.executar(_CmdTeste(estado, 1, 5))
        qtbot.waitUntil(lambda: len(painel.botoes_desfazer_turno) == 1, timeout=3000)

        # Edição humana posterior ao turno dispara o confirmador padrão via dialogos_sistema
        historico.executar(_CmdTeste(estado, 5, 9))
        with usar_dialogos_sistema_fake() as provedor:
            provedor.enfileirar_confirmacao(BotaoPadrao.Yes)
            painel.botoes_desfazer_turno[0].click()

        assert estado["v"] == 1
        assert len(provedor.confirmacoes) == 1
    finally:
        painel.encerrar()
        gerenciador.encerrar()


def test_threads_catalogo_e_instalacao_acp_executam_e_emitem_sinais(
    qtbot: Any, tmp_path: Path
) -> None:
    """Valida execução direta de ThreadCarregarCatalogoAcp e ThreadInstalarAgenteAcp pelos seus sinais públicos."""
    from editor.views.painel_agente_ia import (
        ThreadCarregarCatalogoAcp,
        ThreadInstalarAgenteAcp,
    )

    gerenciador, _fake = _criar_ambiente_teste(tmp_path / "threads_acp", com_agy_local=False)
    try:
        t_cat = ThreadCarregarCatalogoAcp(gerenciador=gerenciador, forcar_atualizacao=False)
        carregados: list[tuple[list[Any], object]] = []
        t_cat.catalogo_carregado.connect(lambda ags, av: carregados.append((ags, av)))
        t_cat.run()
        assert len(carregados) == 1
        agentes, aviso = carregados[0]
        assert aviso is None
        agente_alvo = next(a for a in agentes if a.id == "antigravity-acp")

        t_inst = ThreadInstalarAgenteAcp(catalogo=gerenciador.catalogo, agente=agente_alvo)
        progressos: list[tuple[int, int]] = []
        concluidos: list[tuple[str, str, list[Any]]] = []
        t_inst.instalacao_progresso.connect(lambda lidos, tot: progressos.append((lidos, tot)))
        t_inst.instalacao_concluida.connect(
            lambda aid, err, ags: concluidos.append((aid, err, ags))
        )
        t_inst.run()
        assert len(progressos) >= 1
        assert len(concluidos) == 1
        assert concluidos[0][0] == "antigravity-acp"
        assert concluidos[0][1] == ""
        assert any(a.id == "antigravity-acp" and a.instalado for a in concluidos[0][2])
    finally:
        gerenciador.encerrar()


def test_encerrar_painel_com_thread_catalogo_lenta_nao_destroi_qthread_em_execucao(
    qtbot: Any, tmp_path: Path
) -> None:
    """Garante que fechar o painel antes do fim da consulta do catálogo retém a QThread até `finished`."""
    import threading

    from editor.views.painel_agente_ia import _THREADS_ORFAS_EM_ENCERRAMENTO

    evento_iniciou = threading.Event()
    evento_liberar = threading.Event()

    class _RegistroLento(RegistroAcpFake):
        def obter_json(self, url: str, timeout: float = 10.0) -> dict[str, Any]:
            evento_iniciou.set()
            evento_liberar.wait(timeout=5.0)
            return super().obter_json(url, timeout=timeout)

    dir_dados = tmp_path / "thread_lenta"
    catalogo = GestorCatalogoAcp(
        diretorio_base=dir_dados,
        cliente_http=_RegistroLento(manifesto={"version": "1.0.0", "agents": []}),
        ambiente=AmbienteSistemaAcpFake(sistema="win32", arquitetura="amd64", diretorios_busca=[]),
    )
    gerenciador = GerenciadorAgenteIa(
        catalogo=catalogo,
        repositorio_preferencias=RepositorioPreferenciasIa(diretorio_base=dir_dados),
        fabrica_conexao=ServidorAcpFake().fabrica_conexao,
    )
    painel = WidgetPainelAgenteIa(
        gerenciador=gerenciador,
        chave_janela="j_lento",
        porta_mcp=27381,
        carregar_catalogo_automatico=True,
    )
    qtbot.addWidget(painel)
    try:
        assert evento_iniciou.wait(timeout=3.0)
        painel.encerrar(timeout_threads_ms=10)
        assert len(_THREADS_ORFAS_EM_ENCERRAMENTO) == 1
    finally:
        evento_liberar.set()
        qtbot.waitUntil(lambda: len(_THREADS_ORFAS_EM_ENCERRAMENTO) == 0, timeout=3000)
        gerenciador.encerrar()
