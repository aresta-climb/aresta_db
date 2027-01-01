# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import quote

import pytest
from PySide6.QtCore import Qt

from aresta_api.openapi.generated.python.identidade_perfil import URL_REDIRECT_OTP_EDITOR
from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao
from editor.views.dialogos_sistema_fake import usar_dialogos_sistema_fake
from editor.views.tela_de_abertura import TelaDeAbertura


class _ServidorOAuthFake:
    """Dublê determinístico para ServidorCallbackOAuth em testes de UI."""

    def __init__(self) -> None:
        self.encerrado: int = 0

    def encerrar(self) -> None:
        self.encerrado += 1


def _emitir_callback_github(abertura: TelaDeAbertura, tokens: dict[str, Any]) -> None:
    """Inicia a escuta OAuth (sem abrir navegador real) e entrega tokens via sinal público."""
    if abertura.servidor_oauth is None:
        with usar_dialogos_sistema_fake():
            abertura.iniciar_login_github()
    assert abertura.servidor_oauth is not None
    abertura.servidor_oauth.tokens_recebidos.emit(tokens)


@pytest.fixture
def cliente_auth_fake() -> ClienteAuthSupabaseFake:
    return ClienteAuthSupabaseFake(
        codigo_otp_padrao="12345678",
        nome_autor_inicial="Renato Utsch",
    )


def test_tela_abertura_componentes_iniciais(qtbot):
    abertura = TelaDeAbertura()
    qtbot.addWidget(abertura)

    assert abertura.label_status.text() == "Iniciando..."
    assert not abertura.progress_bar.isVisible()
    assert not abertura.auth_container.isVisible()
    assert not abertura.update_container.isVisible()
    abertura.close()


def test_tela_abertura_exibir_barra_progresso(qtbot):
    abertura = TelaDeAbertura()
    abertura.show()
    qtbot.addWidget(abertura)

    abertura.exibir_barra_progresso(True)
    assert abertura.progress_bar.isVisible()

    abertura.exibir_barra_progresso(False)
    assert not abertura.progress_bar.isVisible()
    abertura.close()


def test_tela_abertura_iniciar_fluxo_login_exibe_selecao(qtbot):
    abertura = TelaDeAbertura()
    abertura.show()
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()

    assert abertura.auth_container.isVisible()
    assert abertura.container_auth_selecao.isVisible()
    assert not abertura.container_auth_email.isVisible()
    assert not abertura.container_auth_codigo.isVisible()
    assert not abertura.label_status.isVisible()
    abertura.close()


def test_tela_abertura_transicao_para_formulario_email(qtbot):
    abertura = TelaDeAbertura()
    abertura.show()
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()
    qtbot.mouseClick(abertura.btn_escolher_email, Qt.MouseButton.LeftButton)

    assert not abertura.container_auth_selecao.isVisible()
    assert abertura.container_auth_email.isVisible()
    assert abertura.edit_email.text() == ""
    abertura.close()


def test_tela_abertura_solicitar_otp_transicao_para_codigo(qtbot, cliente_auth_fake):
    abertura = TelaDeAbertura(cliente_auth=cliente_auth_fake)
    abertura.show()
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()
    abertura.mostrar_formulario_email()

    abertura.edit_email.setText("escalador@arestaclimb.com")
    abertura.solicitar_otp()
    qtbot.waitUntil(lambda: abertura.container_auth_codigo.isVisible(), timeout=2000)

    assert "escalador@arestaclimb.com" in cliente_auth_fake.codigos_otp_por_email
    assert not abertura.container_auth_email.isVisible()
    assert abertura.container_auth_codigo.isVisible()
    assert "escalador@arestaclimb.com" in abertura.label_info_codigo.text()
    abertura.close()


def test_tela_abertura_validador_apenas_digitos(qtbot):
    abertura = TelaDeAbertura()
    qtbot.addWidget(abertura)

    assert abertura.edit_codigo.maxLength() == 8
    assert abertura.edit_codigo.placeholderText() == ""
    assert abertura.label_info_codigo.textFormat() == Qt.TextFormat.RichText

    validator = abertura.edit_codigo.validator()
    assert validator is not None
    from PySide6.QtGui import QValidator

    assert validator.validate("12345678", 0)[0] == QValidator.State.Acceptable
    assert validator.validate("123abc", 0)[0] == QValidator.State.Invalid
    abertura.close()


def test_tela_abertura_validar_codigo_otp_8_digitos_sucesso(qtbot, cliente_auth_fake):
    abertura = TelaDeAbertura(cliente_auth=cliente_auth_fake)
    abertura.show()
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()
    abertura.mostrar_formulario_email()
    abertura.edit_email.setText("escalador@arestaclimb.com")
    abertura.solicitar_otp()
    qtbot.waitUntil(lambda: abertura.container_auth_codigo.isVisible(), timeout=2000)

    abertura.edit_codigo.setText("12345678")

    with qtbot.waitSignal(abertura.login_concluido, timeout=2000) as bloqueador:
        abertura.validar_otp()

    sessao = bloqueador.args[0]
    assert sessao.email == "escalador@arestaclimb.com"
    assert sessao.nome_completo == "Renato Utsch"
    assert not abertura.auth_container.isVisible()
    assert abertura.label_status.isVisible()
    abertura.close()


def test_tela_abertura_voltar_para_selecao(qtbot):
    abertura = TelaDeAbertura()
    abertura.show()
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()
    abertura.mostrar_formulario_email()
    assert abertura.container_auth_email.isVisible()

    qtbot.mouseClick(abertura.btn_voltar_email, Qt.MouseButton.LeftButton)
    assert abertura.container_auth_selecao.isVisible()
    assert not abertura.container_auth_email.isVisible()
    abertura.close()


def test_tela_abertura_feedback_reenviar_codigo(qtbot, cliente_auth_fake):
    abertura = TelaDeAbertura(cliente_auth=cliente_auth_fake)
    abertura.show()
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()
    abertura.mostrar_formulario_email()
    abertura.edit_email.setText("escalador@arestaclimb.com")
    abertura.solicitar_otp()
    qtbot.waitUntil(lambda: abertura.container_auth_codigo.isVisible(), timeout=2000)

    # Simula contagem zerando e reativando botão via sinal timeout do QTimer
    abertura._segundos_reenvio = 1
    abertura._timer_reenvio.timeout.emit()
    assert abertura.btn_reenviar_codigo.isEnabled()
    assert abertura.btn_reenviar_codigo.text() == "Reenviar código"

    # Clica em reenviar código e verifica feedback imediato
    abertura.solicitar_otp()
    assert not abertura.btn_reenviar_codigo.isEnabled()
    assert "Reenviando..." in abertura.btn_reenviar_codigo.text()

    qtbot.waitUntil(lambda: "Reenviar em" in abertura.btn_reenviar_codigo.text(), timeout=2000)
    abertura.close()


def test_tela_abertura_erro_solicitar_otp(qtbot, cliente_auth_fake):
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    cliente_auth_fake.configurar_falha_proxima_chamada(
        "Rate limit", codigo_status=429, metodo="solicitar_codigo_otp"
    )
    abertura = TelaDeAbertura(cliente_auth=cliente_auth_fake)
    abertura.show()
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()
    abertura.mostrar_formulario_email()
    abertura.edit_email.setText("invalido@arestaclimb.com")

    erro_visto = {"ok": False}
    timer = QTimer()
    timer.setInterval(15)

    def _fechar_erro() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, QMessageBox):
            timer.stop()
            erro_visto["ok"] = True
            modal.accept()

    timer.timeout.connect(_fechar_erro)
    timer.start()
    try:
        abertura.solicitar_otp()
        qtbot.waitUntil(lambda: erro_visto["ok"], timeout=2000)
        assert abertura.container_auth_email.isVisible()
    finally:
        timer.stop()
        abertura.close()


def test_tela_abertura_botao_fechar(qtbot):
    encerramentos: list[bool] = []
    abertura = TelaDeAbertura(ao_fechar_aplicacao=lambda: encerramentos.append(True))
    qtbot.addWidget(abertura)
    qtbot.mouseClick(abertura.btn_close, Qt.MouseButton.LeftButton)
    assert encerramentos == [True]
    abertura.close()


def test_tela_abertura_nao_fica_no_topo(qtbot):
    abertura = TelaDeAbertura()
    qtbot.addWidget(abertura)

    flags = abertura.windowFlags()
    assert not (flags & Qt.WindowType.WindowStaysOnTopHint)
    assert flags & Qt.WindowType.FramelessWindowHint
    abertura.close()


def test_tela_abertura_logo_oficial(qtbot):
    abertura = TelaDeAbertura()
    qtbot.addWidget(abertura)

    pixmap = abertura.label_logo.pixmap()
    assert pixmap is not None
    assert not pixmap.isNull()
    abertura.close()


def test_tela_abertura_logo_canal_beta(qtbot, monkeypatch):
    monkeypatch.setenv("ARESTA_CANAL", "beta")
    abertura = TelaDeAbertura()
    qtbot.addWidget(abertura)

    pixmap = abertura.label_logo.pixmap()
    assert pixmap is not None
    assert not pixmap.isNull()
    assert abertura.windowTitle() == "Editor Aresta (Beta)"
    abertura.close()


def test_tela_abertura_exibir_aviso_atualizacao(qtbot):
    abertura = TelaDeAbertura()
    abertura.show()
    qtbot.addWidget(abertura)

    resultado = ResultadoAtualizacao(
        status=StatusAtualizacao.ATUALIZACAO_DISPONIVEL,
        versao_disponivel="1.5.0.0",
        mensagem="Nova versão disponível na Microsoft Store.",
    )

    cliques: list[bool] = []
    abertura.exibir_aviso_atualizacao(resultado, callback_atualizar=lambda: cliques.append(True))

    assert abertura.update_container.isVisible()
    assert not abertura.label_status.isVisible()
    assert "1.5.0.0" in abertura.label_update_info.text()
    assert "Microsoft Store" not in abertura.label_update_info.text()
    assert "Editor Aresta" in abertura.label_update_info.text()

    qtbot.mouseClick(abertura.btn_atualizar_store, Qt.MouseButton.LeftButton)

    assert cliques == [True]

    abertura.esconder_aviso_atualizacao()
    assert not abertura.update_container.isVisible()
    abertura.close()


def test_tela_abertura_iniciar_login_github_configuracao_url(qtbot):
    abertura = TelaDeAbertura()
    abertura.show()
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()

    with usar_dialogos_sistema_fake() as provedor:
        abertura.iniciar_login_github()
        assert abertura.container_auth_github.isVisible()
        assert not abertura.container_auth_selecao.isVisible()

        assert len(provedor.urls_abertas) == 1
        url = provedor.urls_abertas[0]
        assert "provider=github" in url
        assert "public_repo" in url
        assert "user%3Aemail" in url or "user:email" in url
        assert "redirect_to=http" in url
        assert "/callback" in url
        abertura.close()


def test_tela_abertura_fechamento_encerra_servidor_oauth(qtbot):
    abertura = TelaDeAbertura()
    abertura.show()
    qtbot.addWidget(abertura)

    with usar_dialogos_sistema_fake():
        abertura.iniciar_login_github()
        assert abertura.servidor_oauth is not None
        servidor = abertura.servidor_oauth

        abertura.close()
        assert abertura.servidor_oauth is None
        assert servidor._thread is None


def test_tela_abertura_login_github_retorna_erro_trata_e_volta_para_selecao(qtbot):
    abertura = TelaDeAbertura()
    abertura.show()
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()

    with usar_dialogos_sistema_fake() as provedor:
        abertura.iniciar_login_github()
        servidor = abertura.servidor_oauth
        assert servidor is not None
        servidor.tokens_recebidos.emit({"erro": "access_denied"})
        assert len(provedor.avisos) == 1
        assert abertura.servidor_oauth is None
        assert servidor._thread is None
        assert abertura.container_auth_selecao.isVisible()
        assert not abertura.container_auth_github.isVisible()
    abertura.close()


def test_tela_abertura_drag_and_drop(qtbot):
    abertura = TelaDeAbertura()
    abertura.show()
    qtbot.addWidget(abertura)

    pos_inicial = abertura.pos()

    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent

    pos_local = QPointF(10.0, 10.0)
    pos_global = abertura.mapToGlobal(pos_local.toPoint())

    evento_press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        pos_local,
        QPointF(pos_global.x(), pos_global.y()),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    abertura.mousePressEvent(evento_press)

    pos_global_movida = QPointF(pos_global.x() + 50, pos_global.y() + 50)
    pos_local_movida = QPointF(60.0, 60.0)

    evento_move = QMouseEvent(
        QEvent.Type.MouseMove,
        pos_local_movida,
        pos_global_movida,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    abertura.mouseMoveEvent(evento_move)

    nova_pos = abertura.pos()
    assert nova_pos.x() == pos_inicial.x() + 50
    assert nova_pos.y() == pos_inicial.y() + 50
    abertura.close()


def test_tela_abertura_solicitar_otp_com_cliente_padrao_chama_url_absoluta(
    qtbot,
    monkeypatch,
):
    requisicoes: list[tuple[str, str, dict[str, object]]] = []

    class _HandlerOtp(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            tamanho = int(self.headers.get("Content-Length", "0"))
            corpo_recebido = json.loads(self.rfile.read(tamanho).decode("utf-8"))
            requisicoes.append((self.command, self.path, corpo_recebido))
            corpo = json.dumps({"message": "ok"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def log_message(self, format: str, *args: object) -> None:
            _ = (format, args)

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), _HandlerOtp)
    porta = servidor.server_address[1]
    thread = threading.Thread(target=servidor.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("ARESTA_SUPABASE_URL", f"http://127.0.0.1:{porta}")

    try:
        abertura = TelaDeAbertura()
        abertura.show()
        qtbot.addWidget(abertura)

        abertura.iniciar_fluxo_login()
        abertura.mostrar_formulario_email()
        abertura.edit_email.setText("renatoutsch@gmail.com")
        abertura.solicitar_otp()

        qtbot.waitUntil(lambda: abertura.container_auth_codigo.isVisible(), timeout=3000)

        assert abertura.container_auth_codigo.isVisible()
        assert requisicoes == [
            (
                "POST",
                f"/auth/v1/otp?redirect_to={quote(URL_REDIRECT_OTP_EDITOR, safe='')}",
                {
                    "email": "renatoutsch@gmail.com",
                    "create_user": True,
                    "data": {"idioma_preferido": "pt-BR"},
                },
            )
        ]
        abertura.close()
    finally:
        servidor.shutdown()
        servidor.server_close()
        thread.join(timeout=2.0)


def test_tela_abertura_define_titulo_e_configura_barra_de_tarefas(qtbot):
    janelas_configuradas: list[int] = []
    abertura = TelaDeAbertura(configurador_barra_tarefas=janelas_configuradas.append)
    qtbot.addWidget(abertura)

    assert abertura.windowTitle() == "Editor Aresta"
    assert janelas_configuradas == [int(abertura.winId())]
    abertura.close()


def test_tela_abertura_estilo_campos_entrada_fundo_claro(qtbot):
    """Garante que os campos de entrada definem fundo claro e cor de texto explícitos prevenindo preenchimento escuro no Linux."""
    abertura = TelaDeAbertura()
    qtbot.addWidget(abertura)

    folha_email = abertura.edit_email.styleSheet().lower()
    assert "background-color" in folha_email
    assert "#ffffff" in folha_email
    assert "color:" in folha_email

    folha_codigo = abertura.edit_codigo.styleSheet().lower()
    assert "background-color" in folha_codigo
    assert "#ffffff" in folha_codigo
    assert "color:" in folha_codigo
    abertura.close()


def test_tela_abertura_janela_deslizante_permite_ate_6_envios(qtbot, cliente_auth_fake):
    """Valida que envios abaixo de 6 por minuto usam apenas cooldown curto (3s), sem bloquear por 60s."""
    abertura = TelaDeAbertura(cliente_auth=cliente_auth_fake, relogio=lambda: 100.0)
    abertura.show()
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()
    abertura.mostrar_formulario_email()
    abertura.edit_email.setText("escalador@arestaclimb.com")

    abertura.solicitar_otp()
    qtbot.waitUntil(lambda: abertura.container_auth_codigo.isVisible(), timeout=2000)

    # 1º envio: espera deve ser de apenas 3 segundos de cooldown
    assert abertura._segundos_reenvio == 3
    assert abertura.btn_reenviar_codigo.text() == "Reenviar em (3s)"
    assert len(abertura._historico_envios_otp) == 1

    # Simula passagem dos 3s via sinal timeout do QTimer
    for _ in range(3):
        abertura._timer_reenvio.timeout.emit()
    assert abertura.btn_reenviar_codigo.isEnabled()
    assert abertura.btn_reenviar_codigo.text() == "Reenviar código"
    abertura.close()


def test_tela_abertura_janela_deslizante_bloqueia_no_sexto_envio(qtbot, cliente_auth_fake):
    """Valida que ao atingir 6 envios em 60s, o botão bloqueia calculando o tempo até expirar o 1º envio."""
    abertura = TelaDeAbertura(cliente_auth=cliente_auth_fake, relogio=lambda: 40.0)
    abertura.show()
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()
    abertura.mostrar_formulario_email()
    abertura.edit_email.setText("escalador@arestaclimb.com")

    # Pré-popula 5 envios anteriores: t=10, 15, 20, 25, 30
    abertura._historico_envios_otp = [10.0, 15.0, 20.0, 25.0, 30.0]

    # Realiza o 6º envio no instante t=40.0
    abertura.solicitar_otp()
    qtbot.waitUntil(lambda: abertura.container_auth_codigo.isVisible(), timeout=2000)

    # O 1º envio foi aos 10.0s. Janela de 60s expira em: 60 - (40 - 10) = 30 segundos!
    assert len(abertura._historico_envios_otp) == 6
    assert abertura._segundos_reenvio == 30
    assert not abertura.btn_reenviar_codigo.isEnabled()
    assert abertura.btn_reenviar_codigo.text() == "Reenviar em (30s)"
    abertura.close()


def test_tela_abertura_janela_deslizante_limpeza_expirados(qtbot, cliente_auth_fake):
    """Valida que envios mais antigos que 60 segundos são descartados da janela deslizante."""
    abertura = TelaDeAbertura(cliente_auth=cliente_auth_fake, relogio=lambda: 100.0)
    abertura.show()
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()
    abertura.mostrar_formulario_email()
    abertura.edit_email.setText("escalador@arestaclimb.com")

    # 3 envios velhos (> 60s) e 2 recentes (< 60s)
    abertura._historico_envios_otp = [10.0, 20.0, 30.0, 80.0, 90.0]

    # Novo envio em t=100.0 (os envios em 10, 20 e 30 devem ser descartados)
    abertura.solicitar_otp()
    qtbot.waitUntil(lambda: abertura.container_auth_codigo.isVisible(), timeout=2000)

    # Sobram: 80.0, 90.0 e o novo 100.0 = 3 envios na janela
    assert abertura._historico_envios_otp == [80.0, 90.0, 100.0]
    # Como são 3 (< 6), cooldown padrão de 3s
    assert abertura._segundos_reenvio == 3
    assert abertura.btn_reenviar_codigo.text() == "Reenviar em (3s)"
    abertura.close()


def test_tela_abertura_banner_cofre_trancado_visivel_quando_cofre_indisponivel(qtbot):
    """Valida que o banner de aviso é exibido com o texto correto quando o cofre está indisponível."""
    gerenciador = GerenciadorSessaoFake(cofre_ativo=False)

    abertura = TelaDeAbertura(gerenciador_sessao=gerenciador)
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()

    assert not abertura.label_aviso_cofre.isHidden()
    assert (
        abertura.label_aviso_cofre.text()
        == "O cofre de senhas não foi desbloqueado. Você pode fazer login normalmente, mas sua sessão só será lembrada durante esta execução do app."
    )
    abertura.close()


def test_tela_abertura_banner_cofre_trancado_oculto_quando_cofre_disponivel(qtbot):
    """Valida que o banner de aviso fica oculto quando o cofre está disponível e operacional."""
    gerenciador = GerenciadorSessaoFake(cofre_ativo=True)

    abertura = TelaDeAbertura(gerenciador_sessao=gerenciador)
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()

    assert abertura.label_aviso_cofre.isHidden()
    abertura.close()


def test_tela_abertura_banner_cofre_trancado_parametro_explicito(qtbot):
    """Valida que o parâmetro cofre_disponivel em iniciar_fluxo_login controla a visibilidade."""
    abertura = TelaDeAbertura()
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login(cofre_disponivel=False)
    assert not abertura.label_aviso_cofre.isHidden()

    abertura.iniciar_fluxo_login(cofre_disponivel=True)
    assert abertura.label_aviso_cofre.isHidden()
    abertura.close()


def test_tela_abertura_banner_cofre_trancado_quando_cofre_disponivel_lanca_excecao(qtbot):
    """Valida que se cofre_disponivel() lançar exceção, o banner é exibido preventivamente."""

    class _GerenciadorCofreErro(GerenciadorSessaoFake):
        def cofre_disponivel(self) -> bool:
            raise RuntimeError("Erro de barramento")

    abertura = TelaDeAbertura(gerenciador_sessao=_GerenciadorCofreErro())
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()
    assert not abertura.label_aviso_cofre.isHidden()
    abertura.close()


def test_tela_abertura_banner_cofre_quando_gerenciador_sessao_none(qtbot):
    """Valida que quando gerenciador_sessao for None, o banner permanece oculto."""
    abertura = TelaDeAbertura(gerenciador_sessao=None)
    abertura.gerenciador_sessao = None
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()
    assert abertura.label_aviso_cofre.isHidden()
    abertura.close()


def test_tela_abertura_init_trata_excecao_ao_instanciar_gerenciador_sessao(qtbot):
    """Valida que se a instanciação do GerenciadorSessao falhar no __init__, define como None."""

    def _falhar_init() -> object:
        raise RuntimeError("Falha init")

    abertura = TelaDeAbertura(fabrica_gerenciador_sessao=_falhar_init)
    qtbot.addWidget(abertura)
    assert abertura.gerenciador_sessao is None
    abertura.close()


def test_tarefa_assincrona_executa_e_emite_sinais(qtbot):
    """Valida que TarefaAssincrona emite sucesso com retorno e erro quando exceção ocorre."""
    from editor.views.tela_de_abertura import TarefaAssincrona

    tarefa_ok = TarefaAssincrona(lambda x: x * 2, 21)
    with qtbot.waitSignal(tarefa_ok.sucesso, timeout=1000) as bloqueador_ok:
        tarefa_ok.run()
    assert bloqueador_ok.args[0] == 42

    def _falhar():
        raise ValueError("Erro assíncrono")

    tarefa_err = TarefaAssincrona(_falhar)
    with qtbot.waitSignal(tarefa_err.erro, timeout=1000) as bloqueador_err:
        tarefa_err.run()
    assert isinstance(bloqueador_err.args[0], ValueError)


def test_tela_abertura_atualizar_status_e_progresso(qtbot):
    """Valida métodos utilitários de atualização de texto de status e barra de progresso."""
    abertura = TelaDeAbertura()
    qtbot.addWidget(abertura)

    abertura.atualizar_status("Carregando mapa...")
    assert abertura.label_status.text() == "Carregando mapa..."

    abertura.atualizar_progresso(75)
    assert abertura.progress_bar.value() == 75
    abertura.close()


def test_tela_abertura_voltar_para_selecao_encerra_servidor_oauth(qtbot):
    """Valida que voltar_para_selecao encerra qualquer servidor oauth ativo."""
    abertura = TelaDeAbertura()
    qtbot.addWidget(abertura)

    servidor_fake = _ServidorOAuthFake()
    abertura.servidor_oauth = servidor_fake  # type: ignore[assignment]

    abertura.voltar_para_selecao()
    assert servidor_fake.encerrado == 1
    assert abertura.servidor_oauth is None
    abertura.close()


def test_tela_abertura_solicitar_otp_email_invalido(qtbot):
    """Valida que e-mails vazios ou sem '@' exibem aviso e não disparam tarefa assíncrona."""
    abertura = TelaDeAbertura()
    qtbot.addWidget(abertura)

    with usar_dialogos_sistema_fake() as provedor:
        abertura.edit_email.setText("emailinvalido")
        abertura.solicitar_otp()
        assert len(provedor.avisos) == 1

    with usar_dialogos_sistema_fake() as provedor:
        abertura.edit_email.setText("   ")
        abertura.solicitar_otp()
        assert len(provedor.avisos) == 1
    abertura.close()


def test_tela_abertura_validar_otp_codigo_tamanho_invalido(qtbot):
    """Valida que código com tamanho fora do intervalo (6 a 8 dígitos) exibe aviso."""
    abertura = TelaDeAbertura()
    qtbot.addWidget(abertura)

    with usar_dialogos_sistema_fake() as provedor:
        abertura.edit_codigo.setText("123")
        abertura.validar_otp()
        assert len(provedor.avisos) == 1
    abertura.close()


def test_tela_abertura_ao_erro_validar_otp(qtbot, cliente_auth_fake):
    """Valida que falha na validação do OTP exibe mensagem crítica e reabilita o botão."""
    cliente_auth_fake.configurar_falha_proxima_chamada(
        "Código expirado", codigo_status=400, metodo="verificar_codigo_otp"
    )
    abertura = TelaDeAbertura(cliente_auth=cliente_auth_fake)
    abertura.show()
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()
    abertura.mostrar_formulario_email()
    abertura.edit_email.setText("escalador@arestaclimb.com")
    abertura.solicitar_otp()
    qtbot.waitUntil(lambda: abertura.container_auth_codigo.isVisible(), timeout=2000)

    with usar_dialogos_sistema_fake() as provedor:
        abertura.edit_codigo.setText("123456")
        abertura.validar_otp()
        qtbot.waitUntil(lambda: len(provedor.erros) == 1, timeout=2000)
        assert abertura.btn_validar_codigo.isEnabled()
    abertura.close()


def test_tela_abertura_bloqueio_granular_editor_otp_user_banned_e_github_sem_issue_sentry(qtbot):
    """
    Jornada ponta a ponta na TelaDeAbertura para:
    1. Login OTP com app_metadata.editor_bloqueado = True;
    2. Login OTP com User is banned (user_banned);
    3. Login OAuth GitHub com app_metadata.editor_bloqueado = True.
    Exibe aviso 'Acesso Restrito ao Editor' (sem 'Código incorreto ou expirado:') e não abre Issue no Sentry.
    """
    import os

    from editor.core.cliente_auth_supabase import MENSAGEM_CONTA_BLOQUEADA_EDITOR
    from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
    from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
    from editor.core.telemetria_fake import TransporteSentryFake

    transporte = TransporteSentryFake()
    anterior = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    assert inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte)
    try:
        fake = ClienteAuthSupabaseFake(codigo_otp_padrao="123456", nome_autor_inicial="Tonico")
        fake.definir_bloqueio_editor("moderado@arestaclimb.com", True)
        fake.definir_banimento_global("banido@arestaclimb.com", True)

        dados_gh = fake.verificar_codigo_otp("gh_mod@arestaclimb.com", "123456")
        jwt_gh = str(dados_gh["access_token"])
        fake.definir_bloqueio_editor(str(dados_gh["user"]["id"]), True)

        abertura = TelaDeAbertura(cliente_auth=fake)
        abertura.show()
        qtbot.addWidget(abertura)
        concluidos: list[object] = []
        abertura.login_concluido.connect(concluidos.append)

        # 1. OTP com editor_bloqueado=True
        abertura.iniciar_fluxo_login()
        abertura.mostrar_formulario_email()
        abertura.edit_email.setText("moderado@arestaclimb.com")
        abertura.solicitar_otp()
        qtbot.waitUntil(lambda: abertura.container_auth_codigo.isVisible(), timeout=2000)

        with usar_dialogos_sistema_fake() as provedor:
            abertura.edit_codigo.setText("123456")
            abertura.validar_otp()
            qtbot.waitUntil(lambda: len(provedor.avisos) == 1, timeout=2000)
            titulo_1, msg_1 = provedor.avisos[0].titulo, provedor.avisos[0].mensagem
            assert titulo_1 == "Acesso Restrito ao Editor"
            assert msg_1 == MENSAGEM_CONTA_BLOQUEADA_EDITOR
            assert "Código incorreto ou expirado" not in msg_1
            assert provedor.erros == []
            assert abertura.btn_validar_codigo.isEnabled()

        # 2. OTP com user_banned global
        abertura.voltar_para_selecao()
        abertura.mostrar_formulario_email()
        abertura.edit_email.setText("banido@arestaclimb.com")
        abertura.solicitar_otp()
        qtbot.waitUntil(lambda: abertura.container_auth_codigo.isVisible(), timeout=2000)

        with usar_dialogos_sistema_fake() as provedor:
            abertura.edit_codigo.setText("123456")
            abertura.validar_otp()
            qtbot.waitUntil(lambda: len(provedor.avisos) == 1, timeout=2000)
            assert provedor.avisos[0].titulo == "Acesso Restrito ao Editor"
            assert provedor.avisos[0].mensagem == MENSAGEM_CONTA_BLOQUEADA_EDITOR
            assert provedor.erros == []

        # 3. OAuth GitHub com editor_bloqueado=True (revoga token e volta para seleção)
        with usar_dialogos_sistema_fake() as provedor:
            _emitir_callback_github(abertura, {"access_token": jwt_gh})
            qtbot.waitUntil(lambda: len(provedor.avisos) == 1, timeout=3000)
            assert provedor.avisos[0].titulo == "Acesso Restrito ao Editor"
            assert provedor.avisos[0].mensagem == MENSAGEM_CONTA_BLOQUEADA_EDITOR
            assert provedor.erros == []
            assert not abertura.container_auth_selecao.isHidden()
            assert (jwt_gh, "local") in fake.sessoes_encerradas

        # 4. OAuth GitHub com editor_bloqueado=True mesmo quando revogação best-effort falha
        dados_gh2 = fake.verificar_codigo_otp("gh_mod2@arestaclimb.com", "123456")
        jwt_gh2 = str(dados_gh2["access_token"])
        fake.definir_bloqueio_editor(str(dados_gh2["user"]["id"]), True)
        fake.configurar_falha_proxima_chamada(
            "Falha logout OAuth", codigo_status=500, metodo="encerrar_sessao"
        )
        with usar_dialogos_sistema_fake() as provedor:
            _emitir_callback_github(abertura, {"access_token": jwt_gh2})
            qtbot.waitUntil(lambda: len(provedor.avisos) == 1, timeout=3000)
            assert provedor.avisos[0].titulo == "Acesso Restrito ao Editor"
            assert provedor.erros == []

        assert concluidos == []
        assert transporte.eventos == []
        abertura.close()
    finally:
        encerrar_telemetria(timeout=0.5)
        if anterior is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior


def test_tela_abertura_validar_otp_primeiro_login_solicita_perfil_publico(qtbot):
    """Valida 1º login via OTP usando ClienteAuthSupabaseFake e DialogoPerfilAutor real gravando idioma 'pt'."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
    from editor.views.dialogos.dialogo_perfil_autor import DialogoPerfilAutor

    fake = ClienteAuthSupabaseFake(codigo_otp_padrao="123456", nome_autor_inicial="")
    abertura = TelaDeAbertura(cliente_auth=fake)
    abertura.show()
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()
    abertura.mostrar_formulario_email()
    abertura.edit_email.setText("escalador@arestaclimb.com")
    abertura.solicitar_otp()
    qtbot.waitUntil(lambda: abertura.container_auth_codigo.isVisible(), timeout=2000)

    timer = QTimer()
    timer.setInterval(15)

    def _confirmar_perfil() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, DialogoPerfilAutor):
            timer.stop()
            modal.edit_nome.setText("Tonico")
            modal.confirmar_e_fechar()

    timer.timeout.connect(_confirmar_perfil)
    timer.start()
    try:
        abertura.edit_codigo.setText("123456")
        with qtbot.waitSignal(abertura.login_concluido, timeout=3000) as bloqueador:
            abertura.validar_otp()
    finally:
        timer.stop()

    sessao = bloqueador.args[0]
    assert sessao.nome_completo == "Tonico"
    assert sessao.exclusao_agendada_em is None
    perfil_salvo = fake.perfis_por_user_id[sessao.user_id]
    assert perfil_salvo.get("idioma_preferido") == "pt"
    abertura.close()


def test_tela_abertura_validar_otp_dialogo_perfil_rejeitado_cancela(qtbot):
    """Valida que rejeitar DialogoPerfilAutor no 1º login aborta a conclusão da sessão."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
    from editor.views.dialogos.dialogo_perfil_autor import DialogoPerfilAutor

    fake = ClienteAuthSupabaseFake(codigo_otp_padrao="123456", nome_autor_inicial="")
    abertura = TelaDeAbertura(cliente_auth=fake)
    abertura.show()
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()
    abertura.mostrar_formulario_email()
    abertura.edit_email.setText("escalador@arestaclimb.com")
    abertura.solicitar_otp()
    qtbot.waitUntil(lambda: abertura.container_auth_codigo.isVisible(), timeout=2000)

    rejeitado = {"feito": False}
    concluidos: list[object] = []
    abertura.login_concluido.connect(concluidos.append)

    timer = QTimer()
    timer.setInterval(15)

    def _rejeitar_perfil() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, DialogoPerfilAutor):
            timer.stop()
            rejeitado["feito"] = True
            modal.reject()

    timer.timeout.connect(_rejeitar_perfil)
    timer.start()
    try:
        abertura.edit_codigo.setText("123456")
        abertura.validar_otp()
        qtbot.waitUntil(lambda: rejeitado["feito"], timeout=3000)
    finally:
        timer.stop()

    assert concluidos == []
    assert fake.perfis_por_user_id == {}
    abertura.close()


def test_tela_abertura_validar_otp_em_carencia_conclui_sem_abrir_onboarding(qtbot):
    """Valida que login OTP de conta em carência preserva exclusao_agendada_em sem abrir DialogoPerfilAutor."""
    from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake

    data_iso = "2027-01-10T04:15:00Z"
    fake = ClienteAuthSupabaseFake(
        codigo_otp_padrao="123456",
        nome_autor_inicial="Tonico",
        exclusao_agendada_inicial=data_iso,
    )
    abertura = TelaDeAbertura(cliente_auth=fake)
    abertura.show()
    qtbot.addWidget(abertura)

    abertura.iniciar_fluxo_login()
    abertura.mostrar_formulario_email()
    abertura.edit_email.setText("carencia@arestaclimb.com")
    abertura.solicitar_otp()
    qtbot.waitUntil(lambda: abertura.container_auth_codigo.isVisible(), timeout=2000)

    abertura.edit_codigo.setText("123456")
    with qtbot.waitSignal(abertura.login_concluido, timeout=3000) as bloqueador:
        abertura.validar_otp()

    sessao = bloqueador.args[0]
    assert sessao.exclusao_agendada_em == data_iso
    assert fake.chamadas_sincronizar_idioma == []
    abertura.close()


def test_tela_abertura_validar_otp_falha_consultar_perfil_falha_fast_e_reporta_sentry(qtbot):
    """Valida que erro HTTP 500 ao consultar public.perfis no login não emite login_concluido e reporta ao Sentry."""
    import os

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
    from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
    from editor.core.telemetria_fake import TransporteSentryFake

    transporte = TransporteSentryFake()
    anterior = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    assert inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte)
    try:
        fake = ClienteAuthSupabaseFake(codigo_otp_padrao="123456", nome_autor_inicial="Tonico")
        fake.configurar_falha_proxima_chamada(
            "Erro 500 PostgREST", codigo_status=500, metodo="consultar_perfil_publico"
        )
        abertura = TelaDeAbertura(cliente_auth=fake)
        abertura.show()
        qtbot.addWidget(abertura)
        concluidos: list[object] = []
        abertura.login_concluido.connect(concluidos.append)

        abertura.iniciar_fluxo_login()
        abertura.mostrar_formulario_email()
        abertura.edit_email.setText("tonico@arestaclimb.com")
        abertura.solicitar_otp()
        qtbot.waitUntil(lambda: abertura.container_auth_codigo.isVisible(), timeout=2000)

        erro_exibido = {"visto": False}
        timer = QTimer()
        timer.setInterval(15)

        def _fechar_erro() -> None:
            modal = QApplication.activeModalWidget()
            if isinstance(modal, QMessageBox):
                timer.stop()
                erro_exibido["visto"] = True
                modal.accept()

        timer.timeout.connect(_fechar_erro)
        timer.start()
        try:
            abertura.edit_codigo.setText("123456")
            abertura.validar_otp()
            qtbot.waitUntil(lambda: erro_exibido["visto"], timeout=3000)
        finally:
            timer.stop()

        assert concluidos == []
        assert abertura.btn_validar_codigo.isEnabled()
        assert len(transporte.eventos) == 1
        abertura.close()
    finally:
        encerrar_telemetria(timeout=0.5)
        if anterior is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior


def test_tela_abertura_validar_otp_falha_salvar_perfil_nao_emite_sessao_e_reporta_sentry(qtbot):
    """Valida que erro ao salvar perfil no 1º login falha explicitamente sem emitir sessão parcial."""
    import os

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
    from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
    from editor.core.telemetria_fake import TransporteSentryFake
    from editor.views.dialogos.dialogo_perfil_autor import DialogoPerfilAutor

    transporte = TransporteSentryFake()
    anterior = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    assert inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte)
    try:
        fake = ClienteAuthSupabaseFake(codigo_otp_padrao="123456", nome_autor_inicial="")
        fake.configurar_falha_proxima_chamada(
            "Erro 500 salvar perfil", codigo_status=500, metodo="salvar_perfil_publico"
        )
        abertura = TelaDeAbertura(cliente_auth=fake)
        abertura.show()
        qtbot.addWidget(abertura)
        concluidos: list[object] = []
        abertura.login_concluido.connect(concluidos.append)

        abertura.iniciar_fluxo_login()
        abertura.mostrar_formulario_email()
        abertura.edit_email.setText("novo@arestaclimb.com")
        abertura.solicitar_otp()
        qtbot.waitUntil(lambda: abertura.container_auth_codigo.isVisible(), timeout=2000)

        estado = {"erro_visto": False}
        timer = QTimer()
        timer.setInterval(15)

        def _conduzir() -> None:
            modal = QApplication.activeModalWidget()
            if isinstance(modal, DialogoPerfilAutor):
                modal.edit_nome.setText("Tonico")
                modal.confirmar_e_fechar()
            elif isinstance(modal, QMessageBox):
                timer.stop()
                estado["erro_visto"] = True
                modal.accept()

        timer.timeout.connect(_conduzir)
        timer.start()
        try:
            abertura.edit_codigo.setText("123456")
            abertura.validar_otp()
            qtbot.waitUntil(lambda: estado["erro_visto"], timeout=3000)
        finally:
            timer.stop()

        assert concluidos == []
        assert len(transporte.eventos) == 1
        abertura.close()
    finally:
        encerrar_telemetria(timeout=0.5)
        if anterior is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior


def test_tela_abertura_receber_tokens_github_vazio_ou_tipo_invalido(qtbot):
    """Valida que callback OAuth com dicionário vazio é ignorado sem encerrar a escuta."""
    abertura = TelaDeAbertura()
    qtbot.addWidget(abertura)

    _emitir_callback_github(abertura, {})
    assert abertura.servidor_oauth is not None
    abertura.close()


def test_tela_abertura_receber_tokens_github_sucesso_com_perfil_em_carencia(qtbot):
    """Valida login GitHub assíncrono em QThread preservando exclusao_agendada_em do perfil existente."""
    from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake

    data_iso = "2027-01-11T04:15:00Z"
    fake = ClienteAuthSupabaseFake(
        nome_autor_inicial="Tonico",
        clube_inicial="FEMERJ",
        exclusao_agendada_inicial=data_iso,
    )
    dados = fake.verificar_codigo_otp("github@arestaclimb.com", "123456")
    abertura = TelaDeAbertura(cliente_auth=fake)
    qtbot.addWidget(abertura)

    tokens = {
        "access_token": dados["access_token"],
        "refresh_token": dados["refresh_token"],
        "provider_token": "gh-pat-123",
    }

    with qtbot.waitSignal(abertura.login_concluido, timeout=3000) as bloqueador:
        _emitir_callback_github(abertura, tokens)

    sessao = bloqueador.args[0]
    assert sessao.email == "github@arestaclimb.com"
    assert sessao.nome_completo == "Tonico"
    assert sessao.token_github == "gh-pat-123"
    assert sessao.exclusao_agendada_em == data_iso
    abertura.close()


def test_tela_abertura_receber_tokens_github_primeiro_login_pre_preenche_oauth_e_salva_pt(qtbot):
    """Valida 1º login GitHub assíncrono pré-preenchendo OAuth e salvando idioma_preferido='pt'."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
    from editor.views.dialogos.dialogo_perfil_autor import DialogoPerfilAutor

    fake = ClienteAuthSupabaseFake(nome_autor_inicial="")
    dados = fake.verificar_codigo_otp("github@arestaclimb.com", "123456")
    jwt = str(dados["access_token"])
    uid = str(dados["user"]["id"])
    fake.usuarios_por_jwt[jwt]["user_metadata"] = {
        "full_name": "Tonico GitHub",
        "avatar_url": "https://avatars.githubusercontent.com/u/1",
    }

    abertura = TelaDeAbertura(cliente_auth=fake)
    qtbot.addWidget(abertura)
    observado: dict[str, Any] = {}

    timer = QTimer()
    timer.setInterval(15)

    def _confirmar() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, DialogoPerfilAutor):
            timer.stop()
            observado["nome_sugerido"] = modal.edit_nome.text()
            modal.edit_nome.setText("Tonico")
            modal.confirmar_e_fechar()

    timer.timeout.connect(_confirmar)
    timer.start()
    try:
        tokens = {"access_token": jwt, "refresh_token": dados["refresh_token"]}
        with qtbot.waitSignal(abertura.login_concluido, timeout=3000) as bloqueador:
            _emitir_callback_github(abertura, tokens)
    finally:
        timer.stop()

    sessao = bloqueador.args[0]
    assert sessao.nome_completo == "Tonico"
    assert observado["nome_sugerido"] == "Tonico GitHub"
    assert fake.perfis_por_user_id[uid].get("idioma_preferido") == "pt"
    abertura.close()


def test_tela_abertura_receber_tokens_github_dialogo_perfil_cancelado(qtbot):
    """Valida cancelamento do login GitHub quando usuário rejeita o diálogo de perfil."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
    from editor.views.dialogos.dialogo_perfil_autor import DialogoPerfilAutor

    fake = ClienteAuthSupabaseFake(nome_autor_inicial="")
    dados = fake.verificar_codigo_otp("github@arestaclimb.com", "123456")
    abertura = TelaDeAbertura(cliente_auth=fake)
    abertura.show()
    qtbot.addWidget(abertura)

    rejeitado = {"feito": False}
    timer = QTimer()
    timer.setInterval(15)

    def _rejeitar() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, DialogoPerfilAutor):
            timer.stop()
            rejeitado["feito"] = True
            modal.reject()

    timer.timeout.connect(_rejeitar)
    timer.start()
    try:
        _emitir_callback_github(abertura, {"access_token": dados["access_token"]})
        qtbot.waitUntil(lambda: rejeitado["feito"], timeout=3000)
    finally:
        timer.stop()

    assert not abertura.container_auth_selecao.isHidden()
    abertura.close()


def test_tela_abertura_receber_tokens_github_erro_obter_usuario_falha_fast_e_volta_selecao(qtbot):
    """Valida que falha em obter_usuario_atual no login GitHub reporta ao Sentry e volta para seleção."""
    import os

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
    from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
    from editor.core.telemetria_fake import TransporteSentryFake

    transporte = TransporteSentryFake()
    anterior = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    assert inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte)
    try:
        fake = ClienteAuthSupabaseFake(nome_autor_inicial="Tonico")
        fake.configurar_falha_proxima_chamada(
            "Erro 500 auth/user", codigo_status=500, metodo="obter_usuario_atual"
        )
        abertura = TelaDeAbertura(cliente_auth=fake)
        abertura.show()
        qtbot.addWidget(abertura)
        concluidos: list[object] = []
        abertura.login_concluido.connect(concluidos.append)

        erro_visto = {"ok": False}
        timer = QTimer()
        timer.setInterval(15)

        def _fechar_erro() -> None:
            modal = QApplication.activeModalWidget()
            if isinstance(modal, QMessageBox):
                timer.stop()
                erro_visto["ok"] = True
                modal.accept()

        timer.timeout.connect(_fechar_erro)
        timer.start()
        try:
            _emitir_callback_github(abertura, {"access_token": "jwt-qualquer"})
            qtbot.waitUntil(lambda: erro_visto["ok"], timeout=3000)
        finally:
            timer.stop()

        assert concluidos == []
        assert not abertura.container_auth_selecao.isHidden()
        assert len(transporte.eventos) == 1
        abertura.close()
    finally:
        encerrar_telemetria(timeout=0.5)
        if anterior is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior


def test_tela_abertura_github_falha_salvar_perfil_e_otp_sem_jwt_falham_fast(qtbot):
    """Valida retorno à seleção quando salvar perfil OAuth falha e Fail-Fast quando OTP vem sem JWT."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
    from editor.views.dialogos.dialogo_perfil_autor import DialogoPerfilAutor

    class _AuthOtpSemJwt(ClienteAuthSupabaseFake):
        def __init__(self) -> None:
            super().__init__(nome_autor_inicial="")
            self.retornar_otp_vazio: bool = False

        def verificar_codigo_otp(self, email: str, codigo: str) -> dict[str, Any]:
            if self.retornar_otp_vazio:
                return {"access_token": "", "user": {}}
            return super().verificar_codigo_otp(email, codigo)

    fake = _AuthOtpSemJwt()
    dados = fake.verificar_codigo_otp("github@arestaclimb.com", "123456")
    fake.configurar_falha_proxima_chamada(
        "Erro 500 salvar OAuth", codigo_status=500, metodo="salvar_perfil_publico"
    )
    abertura = TelaDeAbertura(cliente_auth=fake)
    abertura.show()
    qtbot.addWidget(abertura)
    estado = {"erros": 0}

    timer = QTimer()
    timer.setInterval(15)

    def _conduzir() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, DialogoPerfilAutor):
            modal.edit_nome.setText("Tonico")
            modal.confirmar_e_fechar()
        elif isinstance(modal, QMessageBox):
            estado["erros"] += 1
            modal.accept()

    timer.timeout.connect(_conduzir)
    timer.start()
    try:
        _emitir_callback_github(abertura, {"access_token": dados["access_token"]})
        qtbot.waitUntil(lambda: estado["erros"] >= 1, timeout=3000)
        assert not abertura.container_auth_selecao.isHidden()

        fake.retornar_otp_vazio = True
        abertura.iniciar_fluxo_login()
        abertura.mostrar_formulario_email()
        abertura.edit_email.setText("semjwt@arestaclimb.com")
        abertura.solicitar_otp()
        qtbot.waitUntil(lambda: abertura.container_auth_codigo.isVisible(), timeout=2000)
        abertura.edit_codigo.setText("123456")
        abertura.validar_otp()
        qtbot.waitUntil(lambda: estado["erros"] >= 2, timeout=3000)
    finally:
        timer.stop()
        abertura.close()


def test_tela_abertura_github_jwt_ou_usuario_invalido_falha_fast_e_reporta_sentry(qtbot):
    """Valida que OAuth GitHub sem JWT, com resposta não-dict ou sem id falha fast com Sentry."""
    import os

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
    from editor.core.telemetria_fake import TransporteSentryFake

    class _AuthUsuarioInvalido(ClienteAuthSupabaseFake):
        def __init__(self, respostas: list[Any]) -> None:
            super().__init__(nome_autor_inicial="Tonico")
            self._respostas = list(respostas)

        def obter_usuario_atual(self, jwt: str) -> Any:
            _ = jwt
            return self._respostas.pop(0)

    transporte = TransporteSentryFake()
    anterior = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    assert inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte)
    try:
        auth = _AuthUsuarioInvalido(["nao-eh-dict", {"email": "sem-id@arestaclimb.com"}])
        abertura = TelaDeAbertura(cliente_auth=auth)
        abertura.show()
        qtbot.addWidget(abertura)
        concluidos: list[object] = []
        abertura.login_concluido.connect(concluidos.append)

        estado = {"erros": 0}
        timer = QTimer()
        timer.setInterval(15)

        def _fechar_erro() -> None:
            modal = QApplication.activeModalWidget()
            if isinstance(modal, QMessageBox):
                estado["erros"] += 1
                modal.accept()

        timer.timeout.connect(_fechar_erro)
        timer.start()
        try:
            # 1. access_token vazio
            _emitir_callback_github(abertura, {"access_token": "   "})
            qtbot.waitUntil(lambda: estado["erros"] >= 1, timeout=3000)

            # 2. obter_usuario_atual retorna valor não-dict
            _emitir_callback_github(abertura, {"access_token": "jwt-1"})
            qtbot.waitUntil(lambda: estado["erros"] >= 2, timeout=3000)

            # 3. obter_usuario_atual retorna dict sem id
            _emitir_callback_github(abertura, {"access_token": "jwt-2"})
            qtbot.waitUntil(lambda: estado["erros"] >= 3, timeout=3000)
        finally:
            timer.stop()

        assert concluidos == []
        assert not abertura.container_auth_selecao.isHidden()
        assert len(transporte.eventos) == 3
        abertura.close()
    finally:
        encerrar_telemetria(timeout=0.5)
        if anterior is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior


def test_tela_abertura_cancelar_login_github(qtbot):
    """Valida que cancelar_login_github encerra servidor oauth e retorna para seleção."""
    abertura = TelaDeAbertura()
    qtbot.addWidget(abertura)

    servidor_fake = _ServidorOAuthFake()
    abertura.servidor_oauth = servidor_fake  # type: ignore[assignment]

    abertura.cancelar_login_github()
    assert servidor_fake.encerrado == 1
    assert abertura.servidor_oauth is None
    assert not abertura.container_auth_selecao.isHidden()

    # Testa também quando servidor_oauth for None
    abertura.cancelar_login_github()
    assert not abertura.container_auth_selecao.isHidden()
    abertura.close()


def test_tela_abertura_encerrar_desconecta_tarefas_para_timer_e_fecha_oauth(
    qtbot,
):
    """Valida encerramento determinístico de timer, tarefas assíncronas e servidor OAuth via encerrar()/closeEvent."""
    import threading

    liberador = threading.Event()
    bloquear_envio = {"ativo": False}

    class _ClienteOtpLento(ClienteAuthSupabaseFake):
        def solicitar_codigo_otp(self, email: str) -> bool:
            _ = email
            if bloquear_envio["ativo"]:
                liberador.wait(timeout=2.0)
            return True

    abertura = TelaDeAbertura(cliente_auth=_ClienteOtpLento())
    abertura.show()
    abertura.iniciar_fluxo_login()
    abertura.mostrar_formulario_email()
    abertura.edit_email.setText("escalador@arestaclimb.com")
    # 1º envio conclui normalmente para ativar o timer de reenvio pelo fluxo real
    abertura.solicitar_otp()
    qtbot.waitUntil(lambda: abertura._timer_reenvio.isActive(), timeout=2000)

    # Envios seguintes ficam pendentes em background para testar encerramento com tarefas concorrentes
    bloquear_envio["ativo"] = True
    abertura.solicitar_otp()
    servidor_fake = _ServidorOAuthFake()
    abertura.servidor_oauth = servidor_fake  # type: ignore[assignment]

    assert abertura._timer_reenvio.isActive()
    assert len(abertura._tarefas_ativas) == 1

    # Segunda tarefa concorrente mantém a primeira na lista enquanto ainda ativa
    abertura.solicitar_otp()
    assert len(abertura._tarefas_ativas) == 2

    liberador.set()
    abertura.close()

    assert not abertura._timer_reenvio.isActive()
    assert abertura._tarefas_ativas == []
    assert abertura.servidor_oauth is None
    assert servidor_fake.encerrado == 1
    # Chamada idempotente
    abertura.encerrar()
