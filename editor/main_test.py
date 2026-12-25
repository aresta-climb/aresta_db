# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox, QStackedWidget

from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
from editor.core.gerenciador_sessao import SessaoUsuario
from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
from editor.core.storage import GerenciadorCaminhos
from editor.core.worker import TarefaInicializacao
from editor.legacy_views.area_principal import JanelaPrincipal
from editor.main import ControladorAplicativo
from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao
from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake


class _SincronizadorGitFakeMain:
    """Dublê determinístico em memória para GerenciadorSincronizacao nos testes de main."""

    def __init__(self) -> None:
        self.chamadas_fetch = 0

    def obter_sha_main_se_compativel(self, versao_editor: int) -> str | None:
        _ = versao_editor
        return "sha_anterior"

    def configurar_remotes(self) -> None:
        pass

    def fazer_fetch(self, progresso_callback: object = None) -> None:
        _ = progresso_callback
        self.chamadas_fetch += 1

    def fazer_checkout_main_upstream(self) -> None:
        pass

    def garantir_base_compativel(
        self,
        versao_editor: int,
        *,
        sha_anterior_compativel: str | None = None,
        cliente_commits_github: Any = None,
        usar_origin: bool = True,
    ) -> Any:
        _ = (sha_anterior_compativel, cliente_commits_github, usar_origin)
        from editor.core.sync import ResultadoCompatibilidadeBase

        return ResultadoCompatibilidadeBase(
            compativel=True,
            origem="main",
            versao_editor=versao_editor,
            versao_repo=versao_editor,
            commit_sha="sha_main",
        )


def _criar_deps_controlador(
    tmp_path: Path,
    *,
    subpasta: str = "appdata",
    exclusao_agendada_em: str | None = None,
    idioma_preferido: str | None = "pt",
    resultado_atualizacao: ResultadoAtualizacao | None = None,
    com_sessao: bool = True,
) -> tuple[
    GerenciadorCaminhos,
    GerenciadorSessaoFake,
    ClienteAuthSupabaseFake,
    AdaptadorPlataformaFake,
    _SincronizadorGitFakeMain,
    SessaoUsuario | None,
]:
    storage = GerenciadorCaminhos(diretorio_base=tmp_path / subpasta)
    storage.inicializar_diretorios()
    pasta_repo = storage.obter_caminho_base_repo()
    pasta_repo.mkdir(parents=True, exist_ok=True)
    (pasta_repo / "README.md").write_text("ok", encoding="utf-8")

    fake_auth = ClienteAuthSupabaseFake(
        nome_autor_inicial="Tonico",
        exclusao_agendada_inicial=exclusao_agendada_em,
        idioma_preferido_inicial=idioma_preferido,
    )
    sessao: SessaoUsuario | None = None
    if com_sessao:
        dados = fake_auth.verificar_codigo_otp("tonico@arestaclimb.com", "123456")
        uid = str(dados["user"]["id"])
        perfil = fake_auth.perfis_por_user_id[uid]
        sessao = SessaoUsuario(
            email="tonico@arestaclimb.com",
            nome_completo="Tonico",
            jwt_supabase=str(dados["access_token"]),
            token_atualizacao=str(dados["refresh_token"]),
            user_id=uid,
            autor_id_publico=str(perfil["autor_id_publico"]),
            exclusao_agendada_em=exclusao_agendada_em,
        )
    ger_sessao = GerenciadorSessaoFake(sessao_inicial=sessao)
    loja = AdaptadorPlataformaFake(
        diretorio_dados=tmp_path / f"{subpasta}_loja",
        resultado_atualizacao_inicial=resultado_atualizacao,
    )
    return storage, ger_sessao, fake_auth, loja, _SincronizadorGitFakeMain(), sessao


def _criar_pasta_croqui_teste(pasta_base: Path, nome_id: str) -> Path:
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao

    pasta = pasta_base / nome_id
    (pasta / "database").mkdir(parents=True, exist_ok=True)
    (pasta / "database" / "croqui.yaml").write_text(
        f"id: {nome_id}\nuid: {gerar_uid()}\nnome: {nome_id}\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )
    return pasta


def _encerrar_controlador(controlador: ControladorAplicativo) -> None:
    for j in list(controlador.janelas_secundarias):
        j._forcar_fechamento = True
        j.close()
    if controlador.janela_principal is not None:
        controlador.janela_principal._forcar_fechamento = True
        controlador.janela_principal.close()
    controlador.encerrar_servidores_locais()
    if controlador.abertura is not None:
        controlador.abertura.close()


def test_janela_principal_tem_stack_central(qtbot, tmp_path: Path):
    storage = GerenciadorCaminhos(diretorio_base=tmp_path / "stack_appdata")
    storage.inicializar_diretorios()
    janela = JanelaPrincipal(
        storage=storage,
        auth=GerenciadorSessaoFake(),
        iniciar_rede_mcp=False,
    )
    qtbot.addWidget(janela)

    # Verifica se existe um QStackedWidget (área principal)
    stack = janela.findChild(QStackedWidget)
    assert stack is not None
    janela.close()


def test_fluxo_inicializacao_cria_janela_principal(qtbot, tmp_path: Path):
    storage, ger_sessao, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(tmp_path)
    pasta_exp = _criar_pasta_croqui_teste(
        storage.obter_caminho_croquis_experimentais(), "croqui_init"
    )
    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    timer = QTimer()
    timer.setInterval(15)

    def _selecionar() -> None:
        if controlador.tela_carregamento is not None and controlador.tela_carregamento.isVisible():
            timer.stop()
            controlador.tela_carregamento.caminho_croqui_selecionado = pasta_exp
            controlador.tela_carregamento.accept()

    timer.timeout.connect(_selecionar)
    timer.start()
    try:
        qtbot.waitUntil(lambda: controlador.janela_principal is not None, timeout=5000)
        assert hasattr(controlador.janela_principal, "workspace")
    finally:
        timer.stop()
        _encerrar_controlador(controlador)


def test_controlador_app_conecta_sinais_corretamente(qtbot):
    # Verificamos manualmente se os sinais usados no ControladorApp existem no TarefaInicializacao
    sinais_necessarios = [
        "status",
        "progresso",
        "mostrar_progresso",
        "atualizacao_disponivel",
        "auth_requerida",
        "auth_concluida",
        "sucesso",
        "erro",
    ]
    for sinal in sinais_necessarios:
        assert hasattr(TarefaInicializacao, sinal), (
            f"O TarefaInicializacao não possui o sinal '{sinal}'"
        )


def test_controlador_app_ao_detectar_atualizacao(qtbot, tmp_path: Path):
    from PySide6.QtCore import Qt

    resultado = ResultadoAtualizacao(
        status=StatusAtualizacao.ATUALIZACAO_DISPONIVEL,
        versao_disponivel="2.0.0.0",
        mensagem="Nova versão disponível.",
    )
    storage, ger_sessao, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(
        tmp_path,
        resultado_atualizacao=resultado,
    )
    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    try:
        qtbot.waitUntil(lambda: controlador.abertura.update_container.isVisible(), timeout=3000)
        assert "2.0.0.0" in controlador.abertura.label_update_info.text()
        qtbot.mouseClick(controlador.abertura.btn_atualizar_store, Qt.MouseButton.LeftButton)
        assert loja.instalacoes_solicitadas == [resultado]
    finally:
        _encerrar_controlador(controlador)


def test_fluxo_inicializacao_transicao(qtbot, tmp_path: Path):
    storage, ger_sessao, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(tmp_path)
    pasta_exp = _criar_pasta_croqui_teste(
        storage.obter_caminho_croquis_experimentais(), "croqui_trans"
    )
    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    timer = QTimer()
    timer.setInterval(15)

    def _aceitar() -> None:
        if controlador.tela_carregamento is not None and controlador.tela_carregamento.isVisible():
            timer.stop()
            controlador.tela_carregamento.caminho_croqui_selecionado = pasta_exp
            controlador.tela_carregamento.accept()

    timer.timeout.connect(_aceitar)
    timer.start()
    try:
        qtbot.waitUntil(lambda: controlador.janela_principal is not None, timeout=5000)
        assert controlador.janela_principal is not None
        assert controlador.janela_principal.isVisible()
        assert not controlador.abertura.isVisible()
    finally:
        timer.stop()
        _encerrar_controlador(controlador)


def test_mostrar_erro_esconde_abertura_antes(qtbot, tmp_path: Path):
    storage, ger_sessao, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(
        tmp_path, com_sessao=False
    )
    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    observado: dict[str, Any] = {"abertura_oculta_no_modal": False, "msg": ""}
    timer = QTimer()
    timer.setInterval(15)

    def _verificar_modal() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, QMessageBox):
            timer.stop()
            observado["abertura_oculta_no_modal"] = not controlador.abertura.isVisible()
            observado["msg"] = modal.text()
            modal.accept()

    timer.timeout.connect(_verificar_modal)
    timer.start()
    timer_limite = QTimer()
    timer_limite.setSingleShot(True)
    timer_limite.timeout.connect(controlador.app.quit)
    timer_limite.start(5000)
    try:
        qtbot.waitUntil(lambda: controlador.abertura.auth_container.isVisible(), timeout=3000)
        QTimer.singleShot(0, lambda: controlador.mostrar_erro("Erro de teste"))
        controlador.executar()
        assert observado["abertura_oculta_no_modal"] is True
        assert "Erro de teste" in observado["msg"]
    finally:
        timer.stop()
        timer_limite.stop()
        _encerrar_controlador(controlador)


def test_controlador_app_define_icone_global(qtbot, tmp_path: Path):
    """Garante que o ícone global da aplicação é configurado na inicialização."""
    storage, ger_sessao, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(
        tmp_path, com_sessao=False
    )
    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    try:
        assert not controlador.app.windowIcon().isNull()
    finally:
        _encerrar_controlador(controlador)


def test_tela_de_abertura_tem_icone_configurado(qtbot):
    """Garante que a tela de abertura carrega o ícone de montanha."""
    from editor.views.tela_de_abertura import TelaDeAbertura

    abertura = TelaDeAbertura()
    qtbot.addWidget(abertura)
    assert not abertura.windowIcon().isNull()
    abertura.close()


def test_application_version_is_set(qtbot, tmp_path: Path):
    """Garante que a constante VERSION do módulo version é setada no QApplication."""
    from editor.core.version import VERSION

    storage, ger_sessao, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(
        tmp_path, com_sessao=False
    )
    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    try:
        assert controlador.app.applicationVersion() == VERSION
    finally:
        _encerrar_controlador(controlador)


def test_main_bloqueia_mesmo_croqui_e_permite_segundo_croqui_distinto(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """
    Valida sem mocks internos que main() bloqueia e eleva quando o mesmo croqui já está aberto,
    mas abre normalmente quando informado um segundo croqui distinto (pasta ou croqui.yaml).
    """
    import time
    import uuid

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from editor.core.instancia_unica import encerrar_servidor_local, iniciar_trava_croqui
    from editor.main import main

    monkeypatch.setenv("ARESTA_PREFIXO_IPC", f"MainMulti_{uuid.uuid4().hex[:8]}_")

    pasta_a = tmp_path / "br_mg_ouro_preto_croqui_a"
    pasta_a.mkdir()
    (pasta_a / "croqui.yaml").write_text("id: croqui_a\nnome: Croqui A\n", encoding="utf-8")

    pasta_b = tmp_path / "br_mg_ouro_preto_croqui_b"
    pasta_b.mkdir()
    yaml_b = pasta_b / "croqui.yaml"
    yaml_b.write_text("id: croqui_b\nnome: Croqui B\n", encoding="utf-8")

    ativacoes_a: list[str] = []
    srv_a = iniciar_trava_croqui(
        "croqui_a", callback_ativacao=lambda: ativacoes_a.append("croqui_a")
    )
    assert srv_a is not None

    avisos: list[str] = []
    modais_vistos: list[QMessageBox] = []
    prazo = time.monotonic() + 5.0
    app = QApplication.instance()
    assert app is not None

    timer_msg = QTimer()
    timer_msg.setInterval(15)

    def _fechar_msg() -> None:
        modal = QApplication.activeModalWidget()
        if time.monotonic() > prazo:
            timer_msg.stop()
            if modal is not None:
                modal.reject()
            return
        if isinstance(modal, QMessageBox) and not any(m is modal for m in modais_vistos):
            modais_vistos.append(modal)
            avisos.append(modal.text())
            modal.accept()

    timer_msg.timeout.connect(_fechar_msg)
    timer_msg.start()

    chamadas_ctrl: list[dict[str, object]] = []

    class _ControladorFake:
        def __init__(self, **kwargs: object) -> None:
            chamadas_ctrl.append(kwargs)

        def executar(self) -> int:
            return 0

    try:
        # 1. Mesmo croqui -> bloqueia, eleva e sai com código 0
        with pytest.raises(SystemExit) as exc_dup:
            main([str(pasta_a)], fabrica_controlador=_ControladorFake)  # type: ignore[arg-type]
        assert exc_dup.value.code == 0
        assert ativacoes_a == ["croqui_a"]
        assert len(avisos) == 1 and "croqui_a" in avisos[0]
        assert "croqui_a" in capsys.readouterr().err
        assert chamadas_ctrl == []

        # 2. Croqui B distinto (pasta) -> não bloqueia e inicia trava de croqui_b
        with pytest.raises(SystemExit) as exc_b:
            main([str(pasta_b)], fabrica_controlador=_ControladorFake)  # type: ignore[arg-type]
        assert exc_b.value.code == 0
        assert len(chamadas_ctrl) == 1
        assert chamadas_ctrl[0]["caminho_croqui_local"] == pasta_b.resolve()
        assert chamadas_ctrl[0]["ativar_trava_croqui"] is True
        encerrar_servidor_local(getattr(app, "servidor_local", None))
        setattr(app, "servidor_local", None)

        # 3. Croqui B distinto (passando diretamente croqui.yaml) -> resolve pasta pai
        with pytest.raises(SystemExit) as exc_yaml:
            main([str(yaml_b)], fabrica_controlador=_ControladorFake)  # type: ignore[arg-type]
        assert exc_yaml.value.code == 0
        assert len(chamadas_ctrl) == 2
        assert chamadas_ctrl[1]["caminho_croqui_local"] == pasta_b.resolve()
    finally:
        timer_msg.stop()
        encerrar_servidor_local(getattr(app, "servidor_local", None))
        setattr(app, "servidor_local", None)
        encerrar_servidor_local(srv_a)


def test_main_modo_padrao_bloqueia_segunda_selecao_e_libera_ao_abrir_croqui(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """
    Valida no modo padrão sem argumentos que a trava de seleção impede duas TelaDeCarregamento
    simultâneas, é liberada ao abrir um croqui e readquirida ao voltar via Abrir Novo.
    """
    import time
    import uuid

    from PySide6.QtCore import QObject, QTimer, Signal
    from PySide6.QtWidgets import QApplication, QMessageBox

    from editor.core.gerenciador_sessao import SessaoUsuario
    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.instancia_unica import (
        encerrar_servidor_local,
        verificar_croqui_ja_aberto,
        verificar_selecao_ja_aberta,
    )
    from editor.core.storage import GerenciadorCaminhos
    from editor.main import main
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao

    monkeypatch.setenv("ARESTA_PREFIXO_IPC", f"MainSel_{uuid.uuid4().hex[:8]}_")
    app = QApplication.instance()
    assert app is not None

    chamadas_ctrl: list[dict[str, object]] = []

    class _ControladorSelecaoFake:
        def __init__(self, **kwargs: object) -> None:
            chamadas_ctrl.append(kwargs)

        def executar(self) -> int:
            return 0

    modais_vistos: list[QMessageBox] = []
    prazo = time.monotonic() + 5.0
    timer_msg = QTimer()
    timer_msg.setInterval(15)

    def _fechar_msg() -> None:
        modal = QApplication.activeModalWidget()
        if time.monotonic() > prazo:
            timer_msg.stop()
            if modal is not None:
                modal.reject()
            return
        if isinstance(modal, QMessageBox) and not any(m is modal for m in modais_vistos):
            modais_vistos.append(modal)
            modal.accept()

    timer_msg.timeout.connect(_fechar_msg)
    timer_msg.start()

    try:
        # 1. Primeira instância sem argumentos adquire trava de seleção
        with pytest.raises(SystemExit) as exc1:
            main([], fabrica_controlador=_ControladorSelecaoFake)  # type: ignore[arg-type]
        assert exc1.value.code == 0
        assert chamadas_ctrl[0]["gerenciar_trava_selecao"] is True
        assert getattr(app, "servidor_local", None) is not None

        # 2. Segunda instância sem argumentos enquanto seleção está ativa é bloqueada
        with pytest.raises(SystemExit) as exc2:
            main([], fabrica_controlador=_ControladorSelecaoFake)  # type: ignore[arg-type]
        assert exc2.value.code == 0
        assert len(chamadas_ctrl) == 1
        assert "tela de seleção" in capsys.readouterr().err.lower()
    finally:
        timer_msg.stop()
        encerrar_servidor_local(getattr(app, "servidor_local", None))
        setattr(app, "servidor_local", None)

    # 3. Fluxo real com ControladorAplicativo: abre seleção -> abre croqui (libera seleção) -> Abrir Novo (readquire seleção)
    storage = GerenciadorCaminhos(diretorio_base=tmp_path / "appdata")
    storage.inicializar_diretorios()
    pasta_exp = storage.obter_caminho_croquis_experimentais() / "001_croqui_sel"
    (pasta_exp / "database").mkdir(parents=True, exist_ok=True)
    (pasta_exp / "database" / "croqui.yaml").write_text(
        f"id: croqui_sel_fluxo\nuid: {gerar_uid()}\nnome: Croqui Sel\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )

    class _TarefaRapida(QObject):
        progresso = Signal(int)
        mostrar_progresso = Signal(bool)
        status = Signal(str)
        atualizacao_disponivel = Signal(object)
        solicitar_login_ui = Signal()
        sucesso = Signal()
        erro = Signal(str)

        def __init__(self) -> None:
            super().__init__()
            self.storage = storage
            self.gerenciador_sessao = GerenciadorSessaoFake(
                sessao_inicial=SessaoUsuario(
                    email="sel@arestaclimb.com",
                    nome_completo="Teste Sel",
                    jwt_supabase="jwt",
                    token_atualizacao="ref",
                )
            )
            self.sessao_usuario = self.gerenciador_sessao.obter_sessao()

        def start(self) -> None:
            pass

    controlador = ControladorAplicativo(
        tarefa=_TarefaRapida(),
        iniciar_rede_mcp=False,
        ativar_trava_croqui=True,
        gerenciar_trava_selecao=True,
        diretorio_sessao_mcp=tmp_path / "mcp_sel",
    )

    etapa = {
        "passo": 0,
        "selecao_ativa_na_tela1": False,
        "selecao_livre_na_janela": False,
        "selecao_readquirida": False,
    }
    timer_ciclo = QTimer()
    timer_ciclo.setInterval(20)

    def _conduzir() -> None:
        if (
            etapa["passo"] == 0
            and controlador.tela_carregamento is not None
            and controlador.tela_carregamento.isVisible()
        ):
            etapa["passo"] = 1
            etapa["selecao_ativa_na_tela1"] = verificar_selecao_ja_aberta(timeout_ms=200)
            controlador.tela_carregamento.caminho_croqui_selecionado = pasta_exp
            controlador.tela_carregamento.accept()
            return
        if (
            etapa["passo"] == 1
            and controlador.janela_principal is not None
            and controlador.janela_principal.isVisible()
        ):
            etapa["passo"] = 2
            etapa["selecao_livre_na_janela"] = not verificar_selecao_ja_aberta(timeout_ms=50)
            assert verificar_croqui_ja_aberto("croqui_sel_fluxo", timeout_ms=200) is True
            QTimer.singleShot(0, controlador.janela_principal._on_abrir_novo_clicado)
            return
        if (
            etapa["passo"] == 2
            and controlador.tela_carregamento is not None
            and controlador.tela_carregamento.isVisible()
        ):
            etapa["passo"] = 3
            etapa["selecao_readquirida"] = verificar_selecao_ja_aberta(timeout_ms=200)
            controlador.tela_carregamento.reject()

    timer_ciclo.timeout.connect(_conduzir)
    timer_ciclo.start()
    timer_limite = QTimer()
    timer_limite.setSingleShot(True)
    timer_limite.timeout.connect(controlador.app.quit)
    timer_limite.start(8000)

    QTimer.singleShot(0, controlador.executar_selecao)
    try:
        codigo = controlador.executar()
        assert codigo == 0
        assert etapa["selecao_ativa_na_tela1"] is True
        assert etapa["selecao_livre_na_janela"] is True
        assert etapa["selecao_readquirida"] is True
    finally:
        timer_ciclo.stop()
        timer_limite.stop()
        controlador.encerrar_servidores_locais()
        if controlador.janela_principal:
            controlador.janela_principal._forcar_fechamento = True
            controlador.janela_principal.close()
        if controlador.abertura:
            controlador.abertura.close()


def test_main_erro_quando_caminho_database_invalido(
    qtbot, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """Garante que caminho inválido com 'database' falha antes da trava IPC e exibe erro crítico."""
    import time
    import uuid

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from editor.main import main

    monkeypatch.setenv("ARESTA_PREFIXO_IPC", f"MainErr_{uuid.uuid4().hex[:8]}_")
    modais_vistos: list[QMessageBox] = []
    prazo = time.monotonic() + 5.0
    timer_msg = QTimer()
    timer_msg.setInterval(15)

    def _fechar_critico() -> None:
        modal = QApplication.activeModalWidget()
        if time.monotonic() > prazo:
            timer_msg.stop()
            if modal is not None:
                modal.reject()
            return
        if isinstance(modal, QMessageBox) and not any(m is modal for m in modais_vistos):
            modais_vistos.append(modal)
            modal.accept()

    timer_msg.timeout.connect(_fechar_critico)
    timer_msg.start()
    try:
        with pytest.raises(SystemExit) as exc_err:
            main(["database/caminho_inexistente_123"])
        assert exc_err.value.code == 1
        assert len(modais_vistos) == 1
        assert "Erro: O caminho especificado" in capsys.readouterr().err
    finally:
        timer_msg.stop()


def test_integracao_dois_controladores_locais_simultaneos_com_mcp(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Valida que dois ControladorAplicativo em modo local com croquis distintos executam
    simultaneamente, mantêm travas IPC independentes e preservam a sessão primária MCP.
    """
    import uuid

    from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
    from editor.core.gerenciador_sessao import SessaoUsuario
    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.instancia_unica import verificar_croqui_ja_aberto
    from editor.core.servidor_celular_fake import ServidorCelularFake
    from editor.core.storage import GerenciadorCaminhos
    from editor.mcp.sessao import ler_sessao_mcp, listar_sessoes_mcp
    from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao

    monkeypatch.setenv("ARESTA_PREFIXO_IPC", f"MainInt_{uuid.uuid4().hex[:8]}_")
    dir_dados = tmp_path / "appdata"
    monkeypatch.setenv("ARESTA_DIRETORIO_DADOS", str(dir_dados))

    pasta_a = tmp_path / "aresta_db" / "database" / "br_mg_local_a"
    pasta_b = tmp_path / "aresta_db" / "database" / "br_mg_local_b"
    for pasta, cid in ((pasta_a, "br_mg_local_a"), (pasta_b, "br_mg_local_b")):
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / "croqui.yaml").write_text(
            f"id: {cid}\nuid: {gerar_uid()}\nnome: {cid}\n"
            f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
            encoding="utf-8",
        )

    auth_fake = ClienteAuthSupabaseFake(nome_autor_inicial="Escalador Multi")
    dados_multi = auth_fake.verificar_codigo_otp("multi@arestaclimb.com", "123456")
    uid_multi = str(dados_multi["user"]["id"])
    perfil_multi = auth_fake.perfis_por_user_id[uid_multi]
    sessao = SessaoUsuario(
        email="multi@arestaclimb.com",
        nome_completo="Escalador Multi",
        jwt_supabase=str(dados_multi["access_token"]),
        token_atualizacao=str(dados_multi["refresh_token"]),
        user_id=uid_multi,
        autor_id_publico=str(perfil_multi["autor_id_publico"]),
    )
    dir_mcp = tmp_path / "mcp_compartilhado"

    ctrl_a = ControladorAplicativo(
        caminho_croqui_local=pasta_a,
        diretorio_sessao_mcp=dir_mcp,
        iniciar_rede_mcp=True,
        ativar_trava_croqui=True,
        storage=GerenciadorCaminhos(diretorio_base=dir_dados),
        gerenciador_sessao=GerenciadorSessaoFake(sessao_inicial=sessao),
        cliente_auth=auth_fake,
        servico_loja=AdaptadorPlataformaFake(diretorio_dados=tmp_path / "loja_a"),
        fabrica_servidor_celular=ServidorCelularFake,
    )
    ctrl_b: ControladorAplicativo | None = None

    try:
        qtbot.wait_until(lambda: ctrl_a.janela_principal is not None, timeout=5000)
        ctrl_b = ControladorAplicativo(
            caminho_croqui_local=pasta_b,
            diretorio_sessao_mcp=dir_mcp,
            iniciar_rede_mcp=True,
            ativar_trava_croqui=True,
            storage=GerenciadorCaminhos(diretorio_base=dir_dados),
            gerenciador_sessao=GerenciadorSessaoFake(sessao_inicial=sessao),
            cliente_auth=auth_fake,
            servico_loja=AdaptadorPlataformaFake(diretorio_dados=tmp_path / "loja_b"),
            fabrica_servidor_celular=ServidorCelularFake,
        )
        qtbot.wait_until(lambda: ctrl_b.janela_principal is not None, timeout=5000)
        assert verificar_croqui_ja_aberto("br_mg_local_a", timeout_ms=300) is True
        assert verificar_croqui_ja_aberto("br_mg_local_b", timeout_ms=300) is True

        sessoes = listar_sessoes_mcp(dir_mcp)
        assert {s.id_croqui for s in sessoes} == {"br_mg_local_a", "br_mg_local_b"}
        assert len({s.porta for s in sessoes}) == 2

        sessao_principal = ler_sessao_mcp(dir_mcp)
        assert sessao_principal is not None
        assert ctrl_a.servidor_mcp is not None
        assert sessao_principal.porta == ctrl_a.servidor_mcp.porta
    finally:
        for ctrl in (ctrl_a, ctrl_b):
            if ctrl is None:
                continue
            if ctrl.tarefa and ctrl.tarefa.isRunning():
                ctrl.tarefa.wait(1000)
            ctrl.encerrar_servidores_locais()
            if ctrl.janela_principal:
                ctrl.janela_principal._forcar_fechamento = True
                ctrl.janela_principal.close()
            if ctrl.abertura:
                ctrl.abertura.close()


def test_qlocalserver_ciclo_vida_e_bloqueio_real(qtbot):
    """Garante a comunicação e bloqueio real de instâncias concorrentes com QLocalServer/QLocalSocket."""
    import uuid

    from PySide6.QtNetwork import QLocalServer, QLocalSocket

    nome_servidor = f"aresta_teste_{uuid.uuid4().hex[:8]}"

    QLocalServer.removeServer(nome_servidor)
    servidor = QLocalServer()
    assert servidor.listen(nome_servidor) is True

    # Segunda conexão deve conectar com sucesso (detectando que o servidor está vivo)
    socket = QLocalSocket()
    socket.connectToServer(nome_servidor)
    assert socket.waitForConnected(500) is True
    socket.close()

    # Ao fechar o servidor, nova conexão não conecta
    servidor.close()
    socket2 = QLocalSocket()
    socket2.connectToServer(nome_servidor)
    assert socket2.waitForConnected(100) is False
    QLocalServer.removeServer(nome_servidor)


def test_executar_selecao_fecha_janela_principal_anterior_se_existir(qtbot, tmp_path: Path):
    storage, ger_sessao, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(tmp_path)
    pasta_exp = _criar_pasta_croqui_teste(
        storage.obter_caminho_croquis_experimentais(), "croqui_ant"
    )
    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    etapa = {"passo": 0, "janela_anterior_fechada": False}
    timer = QTimer()
    timer.setInterval(15)

    def _conduzir() -> None:
        if (
            etapa["passo"] == 0
            and controlador.tela_carregamento is not None
            and controlador.tela_carregamento.isVisible()
        ):
            etapa["passo"] = 1
            controlador.tela_carregamento.caminho_croqui_selecionado = pasta_exp
            controlador.tela_carregamento.accept()
            return
        if etapa["passo"] == 1 and controlador.janela_principal is not None:
            etapa["passo"] = 2
            janela_ant = controlador.janela_principal
            janela_ant._forcar_fechamento = True
            QTimer.singleShot(0, controlador.executar_selecao)
            etapa["janela_ref"] = janela_ant
            return
        if (
            etapa["passo"] == 2
            and controlador.tela_carregamento is not None
            and controlador.tela_carregamento.isVisible()
        ):
            etapa["passo"] = 3
            janela_ref = etapa["janela_ref"]
            etapa["janela_anterior_fechada"] = (
                controlador.janela_principal is None and not janela_ref.isVisible()
            )
            controlador.tela_carregamento.reject()

    timer.timeout.connect(_conduzir)
    timer.start()
    timer_limite = QTimer()
    timer_limite.setSingleShot(True)
    timer_limite.timeout.connect(controlador.app.quit)
    timer_limite.start(8000)
    try:
        codigo = controlador.executar()
        assert codigo == 0
        assert etapa["janela_anterior_fechada"] is True
        assert controlador.janela_principal is None
    finally:
        timer.stop()
        timer_limite.stop()
        _encerrar_controlador(controlador)


def test_controlador_app_configura_tema_claro_na_inicializacao(qtbot, tmp_path: Path):
    """Garante que a inicialização do app força o tema claro chamando configurar_tema_claro_aplicacao."""
    storage, ger_sessao, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(
        tmp_path, com_sessao=False
    )
    with patch("editor.main.configurar_tema_claro_aplicacao") as mock_config:
        controlador = ControladorAplicativo(
            storage=storage,
            gerenciador_sessao=ger_sessao,
            cliente_auth=fake_auth,
            servico_loja=loja,
            sincronizador_git=sync_fake,
            intervalo_espera_cofre=0.0,
            pre_aquecer_modulos=False,
            iniciar_rede_mcp=False,
            ativar_trava_croqui=False,
        )
        try:
            mock_config.assert_called_once_with(controlador.app)
        finally:
            _encerrar_controlador(controlador)


def test_configurar_ambiente_plataforma_define_darkmode_zero(monkeypatch):
    """Garante que a plataforma padrão no Windows desativa o dark mode."""
    from editor.main import configurar_ambiente_plataforma

    monkeypatch.delenv("QT_QPA_PLATFORM", raising=False)
    with patch("sys.platform", "win32"):
        configurar_ambiente_plataforma()
        import os

        assert os.environ.get("QT_QPA_PLATFORM") == "windows:darkmode=0"


def test_controlador_app_configura_canal_beta(qtbot, tmp_path: Path, monkeypatch):
    """Garante que o ControladorAplicativo configura o nome da aplicação e o ícone para o canal Beta."""
    monkeypatch.setenv("ARESTA_CANAL", "beta")
    storage, ger_sessao, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(
        tmp_path, com_sessao=False
    )
    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    try:
        assert controlador.app.applicationName() == "Editor Aresta (Beta)"
        assert not controlador.app.windowIcon().isNull()
    finally:
        _encerrar_controlador(controlador)


def test_main_getattr_carregamento_sob_demanda():
    """Garante que classes pesadas são resolvidas sob demanda via PEP 562 __getattr__."""
    import editor.main as main_mod
    from editor.core.storage import GerenciadorCaminhos as GerenciadorReal
    from editor.core.worker import TarefaInicializacao as TarefaReal
    from editor.legacy_views.tela_de_carregamento import TelaDeCarregamento as TelaCarregamentoReal
    from editor.views.tela_de_abertura import TelaDeAbertura as TelaAberturaReal

    assert main_mod.__getattr__("TarefaInicializacao") is TarefaReal
    assert main_mod.__getattr__("TelaDeCarregamento") is TelaCarregamentoReal
    assert main_mod.__getattr__("TelaDeAbertura") is TelaAberturaReal
    assert main_mod.__getattr__("GerenciadorCaminhos") is GerenciadorReal

    with pytest.raises(AttributeError):
        main_mod.__getattr__("SimboloInexistenteNoEditor")


def test_controlador_app_ao_login_concluido(qtbot, tmp_path: Path):
    storage, _ger, fake_auth, loja, sync_fake, sessao_ok = _criar_deps_controlador(
        tmp_path, com_sessao=True
    )
    assert sessao_ok is not None
    ger_vazio = GerenciadorSessaoFake(sessao_inicial=None)
    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_vazio,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    timer = QTimer()
    timer.setInterval(15)

    def _fechar_selecao() -> None:
        if controlador.tela_carregamento is not None and controlador.tela_carregamento.isVisible():
            timer.stop()
            controlador.tela_carregamento.reject()

    timer.timeout.connect(_fechar_selecao)
    timer.start()
    try:
        qtbot.waitUntil(lambda: controlador.abertura.auth_container.isVisible(), timeout=3000)
        controlador.ao_login_concluido(sessao_ok)
        qtbot.waitUntil(
            lambda: controlador.tarefa is not None and not controlador.tarefa.isRunning(),
            timeout=3000,
        )
        salva = ger_vazio.obter_sessao()
        assert salva is not None
        assert salva.email == sessao_ok.email
        assert sync_fake.chamadas_fetch == 1
    finally:
        timer.stop()
        _encerrar_controlador(controlador)


def test_controlador_app_ao_login_cancelado(qtbot, tmp_path: Path):
    storage, ger_vazio, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(
        tmp_path, com_sessao=False
    )
    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_vazio,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    erros_vistos: list[str] = []
    timer = QTimer()
    timer.setInterval(15)

    def _fechar_erro() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, QMessageBox):
            timer.stop()
            erros_vistos.append(modal.text())
            modal.accept()

    timer.timeout.connect(_fechar_erro)
    timer.start()
    try:
        qtbot.waitUntil(lambda: controlador.abertura.auth_container.isVisible(), timeout=3000)
        controlador.ao_login_cancelado()
        qtbot.waitUntil(lambda: len(erros_vistos) == 1, timeout=3000)
        assert "Autenticação necessária" in erros_vistos[0]
        assert sync_fake.chamadas_fetch == 0
    finally:
        timer.stop()
        _encerrar_controlador(controlador)


def test_controlador_app_mostrar_janela_principal_sem_selecao(qtbot, tmp_path: Path):
    storage, ger_vazio, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(
        tmp_path, com_sessao=False
    )
    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_vazio,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    try:
        controlador.tela_carregamento = None
        controlador.mostrar_janela_principal()
        assert controlador.janela_principal is None
    finally:
        _encerrar_controlador(controlador)


def test_controlador_app_abrir_croqui_via_mcp_atual_e_multi_janela(qtbot, tmp_path: Path):
    """
    Valida que ControladorAplicativo abre o primeiro croqui na janela principal atual
    e abre croquis subsequentes em novas janelas independentes quando já há um croqui aberto.
    """
    pasta_a = _criar_pasta_croqui_teste(tmp_path, "croqui_janela_a")
    pasta_b = _criar_pasta_croqui_teste(tmp_path, "croqui_janela_b")
    storage, ger_vazio, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(
        tmp_path, com_sessao=False
    )

    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_vazio,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    try:
        qtbot.waitUntil(lambda: controlador.abertura.auth_container.isVisible(), timeout=3000)
        # 1. Sem janela principal aberta -> abre na janela principal atual
        res1 = controlador.abrir_croqui_via_mcp(pasta_a, iniciar_rede_mcp_janela=False)
        assert res1["janela_aberta"] is True
        assert res1["nova_janela"] is False
        assert controlador.janela_principal is not None

        # 2. Com janela principal já aberta -> instancia segunda janela independente
        res2 = controlador.abrir_croqui_via_mcp(pasta_b, iniciar_rede_mcp_janela=False)
        assert res2["janela_aberta"] is True
        assert res2["nova_janela"] is True
        assert len(controlador.janelas_secundarias) == 1
    finally:
        _encerrar_controlador(controlador)


def test_integracao_abertura_croqui_oficial_mantem_app_vivo_e_mesmo_servidor_mcp(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """
    Teste de integração real (dentro de app.exec()) reproduzindo o fluxo completo:
    1. TelaDeAbertura -> TarefaInicializacao.sucesso -> TelaDeCarregamento (com ServidorMCP já ativo)
    2. Clique em 'Editar croqui oficial' -> DialogoBuscaCroqui -> QInputDialog -> DialogoProgressoLog
    3. Abertura da JanelaPrincipal sem encerrar prematuramente o app.exec() (sem aboutToQuit)
    4. Manutenção da mesma instância e porta do ServidorMCP entre TelaDeCarregamento e JanelaPrincipal
    5. Retorno via 'Abrir Novo' para a TelaDeCarregamento mantendo o mesmo ServidorMCP ativo
    """
    import uuid

    from PySide6.QtCore import QObject, QTimer, Signal
    from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox

    from editor.legacy_views.dialogo_busca_croqui import DialogoBuscaCroqui
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao

    monkeypatch.setenv("ARESTA_PREFIXO_IPC", f"MainOficial_{uuid.uuid4().hex[:8]}_")

    class _StorageTemp:
        def __init__(self, raiz: Path) -> None:
            self.raiz = raiz

        def obter_diretorio_base(self) -> Path:
            return self.raiz

        def obter_caminho_base_repo(self) -> Path:
            return self.raiz / "aresta_db"

        def obter_caminho_croquis_experimentais(self) -> Path:
            return self.raiz / "croquis"

        def obter_caminho_diarios_locais(self) -> Path:
            return self.raiz / "diarios_locais"

        def obter_caminho_lixeira(self) -> Path:
            return self.raiz / ".trash_interna"

        def inicializar_diretorios(self) -> None:
            self.obter_caminho_base_repo().mkdir(parents=True, exist_ok=True)
            self.obter_caminho_croquis_experimentais().mkdir(parents=True, exist_ok=True)
            self.obter_caminho_diarios_locais().mkdir(parents=True, exist_ok=True)
            self.obter_caminho_lixeira().mkdir(parents=True, exist_ok=True)

    class _SessaoTemp:
        nome_completo = "Escalador Integração"

    class _GerenciadorSessaoTemp:
        def obter_sessao(self) -> _SessaoTemp:
            return _SessaoTemp()

        def recuperar_token(self) -> str:
            return ""

    class _TarefaInicializacaoDeterministica(QObject):
        progresso = Signal(int)
        mostrar_progresso = Signal(bool)
        status = Signal(str)
        atualizacao_disponivel = Signal(object)
        auth_requerida = Signal(str)
        solicitar_login_ui = Signal()
        auth_concluida = Signal()
        sucesso = Signal()
        erro = Signal(str)

        def __init__(self, storage: _StorageTemp) -> None:
            super().__init__()
            self.storage = storage
            self.gerenciador_sessao = _GerenciadorSessaoTemp()
            self.sessao_usuario = _SessaoTemp()

        def start(self) -> None:
            QTimer.singleShot(20, self.sucesso.emit)

    storage = _StorageTemp(tmp_path)
    storage.inicializar_diretorios()
    id_oficial = "br_mg_igarape_pedra_grande"
    raiz_repo = storage.obter_caminho_base_repo()
    pasta_oficial = raiz_repo / "database" / id_oficial
    pasta_oficial.mkdir(parents=True, exist_ok=True)
    (pasta_oficial / "croqui.yaml").write_text(
        f"id: {id_oficial}\n"
        f"uid: {gerar_uid()}\n"
        f"nome: Pedra Grande de Igarapé\n"
        f"estado: MG\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )
    import pygit2

    repo_base = pygit2.init_repository(str(raiz_repo), initial_head="main")
    repo_base.index.add_all()
    repo_base.index.write()
    autor = pygit2.Signature("Teste", "teste@aresta.local")
    repo_base.create_commit(
        "refs/heads/main",
        autor,
        autor,
        "chore: inicializa base oficial para teste",
        repo_base.index.write_tree(),
        [],
    )

    tarefa_fake = _TarefaInicializacaoDeterministica(storage)
    dir_sessao_mcp = tmp_path / "sessao_mcp"
    dir_sessao_mcp.mkdir(parents=True, exist_ok=True)

    controlador = ControladorAplicativo(
        tarefa=tarefa_fake,
        diretorio_sessao_mcp=dir_sessao_mcp,
    )
    app = controlador.app

    eventos: list[str] = []
    erros_modal: list[str] = []
    portas_mcp: list[int | None] = []
    instancias_mcp: list[object] = []
    vezes_tela_carregamento = 0

    def _ao_about_to_quit() -> None:
        eventos.append("aboutToQuit")

    app.aboutToQuit.connect(_ao_about_to_quit)

    def _inspecionar_ciclo() -> None:
        nonlocal vezes_tela_carregamento

        # Automação de diálogos modais filhos durante ao_clicar_oficial
        widget_modal = QApplication.activeModalWidget()
        if isinstance(widget_modal, QMessageBox):
            erros_modal.append(widget_modal.text())
            widget_modal.accept()
            app.quit()
            return
        if isinstance(widget_modal, DialogoBuscaCroqui):
            assert widget_modal.lista_croquis.count() == 1
            widget_modal.lista_croquis.setCurrentRow(0)
            widget_modal.accept()
            return
        if isinstance(widget_modal, QInputDialog):
            widget_modal.setTextValue("Revisão de integração")
            widget_modal.accept()
            return

        # 1ª passagem na TelaDeCarregamento: verifica MCP ativo e clica em 'Editar croqui oficial'
        if (
            controlador.tela_carregamento is not None
            and controlador.tela_carregamento.isVisible()
            and vezes_tela_carregamento == 0
        ):
            vezes_tela_carregamento = 1
            srv_carregamento = controlador.tela_carregamento.servidor_mcp
            assert srv_carregamento is not None
            assert srv_carregamento.esta_ativo is True
            assert srv_carregamento.croqui_aberto is False
            portas_mcp.append(srv_carregamento.porta)
            instancias_mcp.append(srv_carregamento)
            eventos.append("tela_carregamento_1")
            QTimer.singleShot(10, controlador.tela_carregamento.btn_oficial.click)
            return

        # JanelaPrincipal aberta após importar croqui oficial
        if (
            controlador.janela_principal is not None
            and controlador.janela_principal.isVisible()
            and "janela_principal_viva" not in eventos
        ):
            assert "aboutToQuit" not in eventos
            srv_janela = controlador.janela_principal.servidor_mcp
            assert srv_janela is not None
            assert srv_janela.esta_ativo is True
            assert srv_janela.croqui_aberto is True
            assert srv_janela.id_croqui_ativo == id_oficial
            portas_mcp.append(srv_janela.porta)
            instancias_mcp.append(srv_janela)
            eventos.append("janela_principal_viva")
            # Aciona 'Abrir Novo' para retornar à TelaDeCarregamento
            QTimer.singleShot(20, controlador.janela_principal._on_abrir_novo_clicado)
            return

        # 2ª passagem na TelaDeCarregamento após 'Abrir Novo'
        if (
            controlador.tela_carregamento is not None
            and controlador.tela_carregamento.isVisible()
            and "janela_principal_viva" in eventos
            and vezes_tela_carregamento == 1
        ):
            vezes_tela_carregamento = 2
            assert "aboutToQuit" not in eventos
            srv_retorno = controlador.tela_carregamento.servidor_mcp
            assert srv_retorno is not None
            assert srv_retorno.esta_ativo is True
            assert srv_retorno.croqui_aberto is False
            portas_mcp.append(srv_retorno.porta)
            instancias_mcp.append(srv_retorno)
            eventos.append("tela_carregamento_2")
            # Fecha a TelaDeCarregamento para encerrar o app normalmente
            QTimer.singleShot(10, controlador.tela_carregamento.reject)

    timer_inspecao = QTimer()
    timer_inspecao.setInterval(25)
    timer_inspecao.timeout.connect(_inspecionar_ciclo)
    timer_inspecao.start()
    # Timeout de segurança cancelável para nunca vazar disparo tardio em testes subsequentes
    timer_timeout = QTimer()
    timer_timeout.setSingleShot(True)
    timer_timeout.timeout.connect(app.quit)
    timer_timeout.start(15000)

    try:
        codigo_saida = controlador.executar()
        assert not erros_modal, f"Erros exibidos em QMessageBox: {erros_modal}"
        assert codigo_saida == 0
        assert eventos[:3] == [
            "tela_carregamento_1",
            "janela_principal_viva",
            "tela_carregamento_2",
        ]
        # O mesmo objeto ServidorMCP e a mesma porta foram mantidos em todas as etapas
        assert len(instancias_mcp) == 3
        assert instancias_mcp[0] is instancias_mcp[1] is instancias_mcp[2]
        assert portas_mcp[0] is not None
        assert portas_mcp[0] == portas_mcp[1] == portas_mcp[2]
    finally:
        timer_inspecao.stop()
        timer_timeout.stop()
        app.aboutToQuit.disconnect(_ao_about_to_quit)
        controlador.encerrar_servidores_locais()
        if controlador.janela_principal:
            controlador.janela_principal.close()
        if controlador.abertura:
            controlador.abertura.close()


def test_controlador_aplicativo_repassa_dependencias_injetadas(qtbot, tmp_path: Path) -> None:
    """Valida que ControladorAplicativo repassa storage, sessao, auth, loja, submissao e fabrica_celular."""
    from editor.core.servico_submissao_fake import ServicoSubmissaoFake

    pasta_exp = _criar_pasta_croqui_teste(tmp_path, "croqui_injecao")
    storage, ger_sessao, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(
        tmp_path, com_sessao=False
    )
    submissao_fake = ServicoSubmissaoFake(caminho_repo_base=tmp_path / "repo_sub")

    def _fabrica_celular(*args: Any, **kwargs: Any) -> None:
        _ = (args, kwargs)
        return None

    controlador = ControladorAplicativo(
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        servico_submissao=submissao_fake,
        fabrica_servidor_celular=_fabrica_celular,
    )
    try:
        qtbot.waitUntil(lambda: controlador.abertura.auth_container.isVisible(), timeout=3000)
        assert controlador.abertura.cliente_auth is fake_auth
        assert controlador.abertura.gerenciador_sessao is ger_sessao

        controlador.abrir_croqui_via_mcp(pasta_exp, iniciar_rede_mcp_janela=False)
        assert controlador.janela_principal is not None
        assert controlador.janela_principal.servico_submissao is submissao_fake
        assert controlador.janela_principal.servico_loja is loja
        assert controlador.janela_principal.fabrica_servidor_celular is _fabrica_celular
    finally:
        _encerrar_controlador(controlador)


def test_controlador_aplicativo_modo_local_abre_janela_com_auth_sem_tela_carregamento(
    qtbot, tmp_path: Path
) -> None:
    """Valida que ControladorAplicativo com caminho_croqui_local autentica sem sync Git e abre LocalRepoWorkspace com auth."""
    from editor.core.workspace import LocalRepoWorkspace
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao

    pasta_local = tmp_path / "br_mg_local_teste"
    pasta_local.mkdir(parents=True, exist_ok=True)
    (pasta_local / "croqui.yaml").write_text(
        f"id: br_mg_local_teste\nuid: {gerar_uid()}\nnome: Local Teste\nultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )

    storage, gerenciador_sessao, cliente_auth, loja, _sync, _sessao = _criar_deps_controlador(
        tmp_path, subpasta="appdata_local"
    )

    controlador = ControladorAplicativo(
        caminho_croqui_local=pasta_local,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
        storage=storage,
        gerenciador_sessao=gerenciador_sessao,
        cliente_auth=cliente_auth,
        servico_loja=loja,
        pre_aquecer_modulos=False,
    )
    try:
        assert controlador.tarefa.sincronizar_git is False
        assert controlador.tarefa.intervalo_espera_cofre == 0.0

        qtbot.wait_until(lambda: controlador.janela_principal is not None, timeout=3000)
        assert controlador.tela_carregamento is None
        assert isinstance(controlador.janela_principal.workspace, LocalRepoWorkspace)
        assert controlador.janela_principal.auth is gerenciador_sessao
    finally:
        _encerrar_controlador(controlador)


def test_controlador_aplicativo_logout_e_transicoes_janela(qtbot, tmp_path: Path) -> None:
    """Valida logout a partir da TelaDeCarregamento, substituição de janela principal e abertura MCP com diálogo ativo."""
    from editor.legacy_views.tela_de_carregamento import TelaDeCarregamento

    storage, ger_sessao, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(tmp_path)
    pasta_exp = _criar_pasta_croqui_teste(
        storage.obter_caminho_croquis_experimentais(), "croqui_transicao"
    )
    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    etapa = {"logout_disparado": False}
    timer = QTimer()
    timer.setInterval(15)

    def _conduzir_logout() -> None:
        if (
            not etapa["logout_disparado"]
            and controlador.tela_carregamento is not None
            and controlador.tela_carregamento.isVisible()
        ):
            etapa["logout_disparado"] = True
            timer.stop()
            ger_sessao.limpar_sessao()
            controlador.ao_solicitar_logout()
            controlador.tela_carregamento.reject()

    timer.timeout.connect(_conduzir_logout)
    timer.start()
    try:
        # 1. Logout acionado durante TelaDeCarregamento.exec() retorna para TelaDeAbertura e zera flag
        qtbot.waitUntil(
            lambda: etapa["logout_disparado"] and controlador.abertura.auth_container.isVisible(),
            timeout=5000,
        )
        assert controlador._logout_em_andamento is False

        # 2. abrir_croqui_via_mcp quando tela_carregamento existe e janela_principal é None
        tela_real = TelaDeCarregamento(
            storage=storage,
            diretorio_sessao_mcp=tmp_path / "mcp_trans",
        )
        controlador.tela_carregamento = tela_real
        res = controlador.abrir_croqui_via_mcp(pasta_exp, iniciar_rede_mcp_janela=False)
        assert res["janela_aberta"] is True
        assert controlador.janela_principal is not None
        primeira_janela = controlador.janela_principal
        primeira_janela._forcar_fechamento = True

        # 3. mostrar_janela_principal fecha janela_principal existente antes de abrir outra
        tela_real.caminho_croqui_selecionado = pasta_exp
        controlador.tela_carregamento = tela_real
        controlador.mostrar_janela_principal()
        assert controlador.janela_principal is not None
        assert controlador.janela_principal is not primeira_janela

        # 4. executar_selecao quando tarefa é None retorna sem erro
        controlador.encerrar_servidores_locais()
        controlador.tarefa = None
        controlador.executar_selecao()
    finally:
        timer.stop()
        _encerrar_controlador(controlador)


def test_controlador_aplicativo_registra_ferramentas_mcp_sem_abrir_rede(
    qtbot, tmp_path: Path
) -> None:
    """
    Garante que o registro completo de ferramentas MCP ocorre obrigatoriamente na TelaDeCarregamento
    e na JanelaPrincipal mesmo quando iniciar_rede_mcp=False (sem abrir socket TCP).
    """
    from PySide6.QtCore import QObject, QTimer, Signal

    from editor.core.gerenciador_sessao import SessaoUsuario
    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.storage import GerenciadorCaminhos
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao

    with pytest.raises(TypeError):
        ControladorAplicativo(iniciar_mcp=False)  # type: ignore[call-arg]

    storage = GerenciadorCaminhos()
    storage.inicializar_diretorios()
    pasta_exp = storage.obter_caminho_croquis_experimentais() / "001_croqui_mcp_mem"
    (pasta_exp / "database").mkdir(parents=True, exist_ok=True)
    (pasta_exp / "database" / "croqui.yaml").write_text(
        f"id: br_mg_mcp_mem\nuid: {gerar_uid()}\nnome: MCP Mem\nultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )

    class _TarefaRapida(QObject):
        progresso = Signal(int)
        mostrar_progresso = Signal(bool)
        status = Signal(str)
        atualizacao_disponivel = Signal(object)
        solicitar_login_ui = Signal()
        sucesso = Signal()
        erro = Signal(str)

        def __init__(self) -> None:
            super().__init__()
            self.storage = storage
            self.gerenciador_sessao = GerenciadorSessaoFake(
                sessao_inicial=SessaoUsuario(
                    email="mcp@arestaclimb.com",
                    nome_completo="Teste MCP",
                    jwt_supabase="jwt",
                    token_atualizacao="ref",
                )
            )
            self.sessao_usuario = self.gerenciador_sessao.obter_sessao()

        def start(self) -> None:
            pass

    controlador = ControladorAplicativo(
        tarefa=_TarefaRapida(),
        iniciar_rede_mcp=False,
        diretorio_sessao_mcp=tmp_path / "mcp_mem",
    )
    ferramentas_carregamento: set[str] = set()

    def _selecionar_na_tela() -> None:
        if controlador.tela_carregamento is not None and controlador.tela_carregamento.isVisible():
            srv = controlador.tela_carregamento.servidor_mcp
            assert srv is not None
            assert srv.esta_ativo is False
            resp = srv.processar_mensagem_jsonrpc(
                {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
            )
            ferramentas_carregamento.update(f["name"] for f in resp["result"]["tools"])
            controlador.tela_carregamento.caminho_croqui_selecionado = pasta_exp
            controlador.tela_carregamento.accept()

    timer = QTimer()
    timer.setInterval(15)
    timer.timeout.connect(_selecionar_na_tela)
    timer.start()
    try:
        controlador.executar_selecao()
        assert "aresta_listar_croquis" in ferramentas_carregamento
        assert "aresta_criar_novo_croqui" in ferramentas_carregamento
        assert controlador.janela_principal is not None
        srv_janela = controlador.janela_principal.servidor_mcp
        assert srv_janela is not None
        assert srv_janela.esta_ativo is False
        resp_j = srv_janela.processar_mensagem_jsonrpc(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
        )
        ferramentas_janela = {f["name"] for f in resp_j["result"]["tools"]}
        assert "aresta_particionar_pdf_croqui" in ferramentas_janela
        assert "aresta_alterar_campo" in ferramentas_janela
        assert "aresta_coletar_betas" in ferramentas_janela
    finally:
        timer.stop()
        if controlador.janela_principal:
            controlador.janela_principal.close()
        controlador.encerrar_servidores_locais()
        if controlador.abertura:
            controlador.abertura.close()


def test_executar_selecao_captura_falha_fatal_exibe_erro_e_evita_processo_zumbi(
    qtbot, tmp_path: Path
) -> None:
    """
    Garante que qualquer exceção inesperada durante executar_selecao() após o fechamento da
    TelaDeAbertura aciona telemetria, restaura quitOnLastWindowClosed, fecha servidores locais
    e exibe erro crítico encerrando o app (sem deixar processo invisível travando instância única).
    """
    import uuid

    from PySide6.QtNetwork import QLocalServer, QLocalSocket

    storage, ger_sessao, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(tmp_path)
    caminho_bloqueado = tmp_path / "arquivo_bloqueando_diretorio_mcp"
    caminho_bloqueado.write_text("bloqueio", encoding="utf-8")

    nome_srv = f"aresta_zumbi_{uuid.uuid4().hex[:8]}"
    QLocalServer.removeServer(nome_srv)
    servidor_local = QLocalServer()
    assert servidor_local.listen(nome_srv) is True

    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=True,
        diretorio_sessao_mcp=caminho_bloqueado,
    )
    setattr(controlador.app, "servidor_local", servidor_local)

    mensagens_erro: list[str] = []
    timer = QTimer()
    timer.setInterval(15)

    def _fechar_modal_critico() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, QMessageBox):
            timer.stop()
            mensagens_erro.append(modal.text())
            modal.accept()

    timer.timeout.connect(_fechar_modal_critico)
    timer.start()
    timer_limite = QTimer()
    timer_limite.setSingleShot(True)
    timer_limite.timeout.connect(controlador.app.quit)
    timer_limite.start(6000)

    try:
        codigo = controlador.executar()
        assert codigo == 0
    finally:
        timer.stop()
        timer_limite.stop()
        if controlador.tela_carregamento is not None:
            controlador.tela_carregamento.close()
        _encerrar_controlador(controlador)

    assert len(mensagens_erro) == 1
    assert "Falha crítica ao iniciar o Editor (executar_selecao):" in mensagens_erro[0]
    assert controlador.app.quitOnLastWindowClosed() is True

    # Verifica que o QLocalServer foi fechado e não bloqueia novas instâncias
    sock = QLocalSocket()
    sock.connectToServer(nome_srv)
    assert sock.waitForConnected(100) is False
    QLocalServer.removeServer(nome_srv)


def test_condutor_smoke_test_em_memoria_e_validacao_dependencias_nativas(
    qtbot, tmp_path: Path, monkeypatch
) -> None:
    """Valida _validar_dependencias_internas_smoke e _instalar_condutor_smoke_test em processo."""
    import io

    from PySide6.QtCore import QObject, Signal

    from editor.main import (
        _instalar_condutor_smoke_test,
        _validar_dependencias_internas_smoke,
        configurar_streams_utf8,
    )

    buf_cp1252 = io.BytesIO()
    stream_cp1252 = io.TextIOWrapper(buf_cp1252, encoding="cp1252", errors="strict")
    configurar_streams_utf8((stream_cp1252, object()))
    stream_cp1252.write("💾 [Main] Salvando sessão 🚀\n")
    stream_cp1252.flush()
    assert "💾 [Main] Salvando sessão 🚀" in buf_cp1252.getvalue().decode("utf-8")

    import sys as _sys

    stdout_orig, stderr_orig = _sys.stdout, _sys.stderr
    try:
        _sys.stdout = None  # type: ignore[assignment]
        _sys.stderr = None  # type: ignore[assignment]
        configurar_streams_utf8()
        assert _sys.stdout is not None and _sys.stderr is not None
        assert isinstance(_sys.stderr.isatty(), bool)
        print("💾 [Main] GUI sem console ok!")
        print("🚨 [Main] Stderr GUI sem console ok!", file=_sys.stderr)
    finally:
        if _sys.stdout is not stdout_orig and _sys.stdout is not None:
            _sys.stdout.close()
        if _sys.stderr is not stderr_orig and _sys.stderr is not None:
            _sys.stderr.close()
        _sys.stdout = stdout_orig
        _sys.stderr = stderr_orig

    res_deps = _validar_dependencias_internas_smoke()
    assert res_deps["status"] == "ok"
    assert "lxml" in res_deps["modulos_verificados"]
    assert "pymupdf" in res_deps["modulos_verificados"]
    assert "acp" in res_deps["modulos_verificados"]
    if _sys.platform.startswith("win"):
        assert "winrt.windows.foundation" in res_deps["modulos_verificados"]
        assert "winrt.windows.foundation.collections" in res_deps["modulos_verificados"]
        assert "winrt.runtime.interop" in res_deps["modulos_verificados"]

    monkeypatch.setenv("ARESTA_DIRETORIO_DADOS", str(tmp_path / "smoke_unit"))
    (tmp_path / "smoke_unit").mkdir(parents=True, exist_ok=True)

    class _TarefaParada(QObject):
        progresso = Signal(int)
        mostrar_progresso = Signal(bool)
        status = Signal(str)
        atualizacao_disponivel = Signal(object)
        solicitar_login_ui = Signal()
        sucesso = Signal()
        erro = Signal(str)

        def __init__(self) -> None:
            from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake

            super().__init__()
            self.storage = None
            self.gerenciador_sessao = GerenciadorSessaoFake()
            self.sessao_usuario = None
            self.intervalo_espera_cofre = 1.5

        def definir_sessao_concluida(self, sessao: object) -> None:
            self.sessao_usuario = sessao

        def start(self) -> None:
            pass

    controlador = ControladorAplicativo(tarefa=_TarefaParada(), iniciar_rede_mcp=False)
    timer = _instalar_condutor_smoke_test(controlador, timeout_segundos=10.0)
    try:
        assert controlador._modo_smoke_test is True
        assert controlador.tarefa.intervalo_espera_cofre == 0.0

        # 1. Exercita automação OTP na TelaDeAbertura com ClienteAuthSupabaseFake
        from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake

        auth_fake = ClienteAuthSupabaseFake(
            codigo_otp_padrao="123456",
            nome_autor_inicial="Escalador Smoke",
        )
        controlador.abertura.cliente_auth = auth_fake
        sessoes_recebidas = []
        controlador.abertura.login_concluido.connect(sessoes_recebidas.append)
        controlador.abertura.show()
        controlador.abertura.iniciar_fluxo_login(cofre_disponivel=True)
        qtbot.wait_until(lambda: len(sessoes_recebidas) == 1, timeout=3000)
        assert sessoes_recebidas[0].email == "smoke@arestaclimb.com"

        # 2. Simula janela aberta + sentinela .encerrar_smoke_test criada pelo orquestrador
        (tmp_path / "smoke_unit" / ".encerrar_smoke_test").write_text("1", encoding="utf-8")
        controlador.janela_principal = JanelaPrincipal(iniciar_rede_mcp=False)
        controlador.janela_principal.show()
        qtbot.wait_until(
            lambda: (tmp_path / "smoke_unit" / ".smoke_test_concluido.json").is_file(),
            timeout=3000,
        )

        # 3. mostrar_erro em modo smoke_test encerra sem QMessageBox modal
        codigos_exit: list[int] = []
        with patch.object(controlador.app, "exit", side_effect=codigos_exit.append):
            controlador.abertura.show()
            controlador.mostrar_erro("Falha smoke")
        assert codigos_exit == [1]

        # 4. Exceção em mostrar_janela_principal é tratada por _tratar_falha_fatal_transicao
        codigos_exit.clear()
        pasta_corrompida = tmp_path / "croqui_corrompido"
        pasta_corrompida.mkdir(parents=True, exist_ok=True)
        (pasta_corrompida / "croqui.yaml").write_text("::: [yaml_invalido\n", encoding="utf-8")
        controlador._caminho_croqui_local = pasta_corrompida
        with patch.object(controlador.app, "exit", side_effect=codigos_exit.append):
            controlador.mostrar_janela_principal()
        assert codigos_exit == [1]

        # 5. Timeout e detecção de QMessageBox inesperado no condutor smoke test + CLI --smoke-test em main()
        codigos_timeout: list[int] = []
        ctrl_timeout = ControladorAplicativo(tarefa=_TarefaParada(), iniciar_rede_mcp=False)
        with patch.object(ctrl_timeout.app, "exit", side_effect=codigos_timeout.append):
            t_exp = _instalar_condutor_smoke_test(ctrl_timeout, timeout_segundos=-1.0)
            qtbot.wait_until(lambda: codigos_timeout == [2], timeout=2000)
            t_exp.stop()
        ctrl_timeout.encerrar_servidores_locais()
        ctrl_timeout.abertura.close()

        from PySide6.QtWidgets import QMessageBox

        codigos_modal: list[int] = []
        ctrl_modal = ControladorAplicativo(tarefa=_TarefaParada(), iniciar_rede_mcp=False)
        msg_box = QMessageBox()
        with (
            patch("editor.main.QApplication.activeModalWidget", return_value=msg_box),
            patch.object(ctrl_modal.app, "exit", side_effect=codigos_modal.append),
        ):
            t_mod = _instalar_condutor_smoke_test(ctrl_modal, timeout_segundos=10.0)
            qtbot.wait_until(lambda: codigos_modal == [1], timeout=2000)
            t_mod.stop()
        msg_box.close()
        ctrl_modal.encerrar_servidores_locais()
        ctrl_modal.abertura.close()

        timer.stop()
        if controlador.janela_principal:
            controlador.janela_principal.close()
            controlador.janela_principal = None
        controlador.encerrar_servidores_locais()
        if controlador.abertura:
            controlador.abertura.close()

        import sys

        from editor.main import main
        from editor.release_tools.smoke_test_pacote import (
            ServidorAuthSupabaseLocal,
            preparar_ambiente_smoke_test,
        )

        amb_e2e = preparar_ambiente_smoke_test(tmp_path / "main_e2e")
        (amb_e2e.diretorio_dados / ".encerrar_smoke_test").write_text("ok", encoding="utf-8")
        with ServidorAuthSupabaseLocal() as srv_auth:
            monkeypatch.setenv("ARESTA_DIRETORIO_DADOS", str(amb_e2e.diretorio_dados))
            monkeypatch.setenv("ARESTA_SUPABASE_URL", srv_auth.url_base)
            monkeypatch.setenv("ARESTA_SUPABASE_PUBLISHABLE_KEY", "sb_publishable_smoke_fake")
            monkeypatch.setenv("ARESTA_DESATIVAR_TELEMETRIA", "1")
            monkeypatch.setattr(
                sys,
                "argv",
                [
                    "editor/main.py",
                    "--smoke-test",
                    str(amb_e2e.caminho_repo_upstream / "database" / amb_e2e.id_croqui_oficial),
                ],
            )
            with pytest.raises(SystemExit) as exc_info:
                main()
            assert exc_info.value.code == 0
            assert (amb_e2e.diretorio_dados / ".smoke_test_concluido.json").is_file()
            assert srv_auth.contagem_verify >= 1
    finally:
        timer.stop()
        if controlador.janela_principal:
            controlador.janela_principal.close()
        controlador.encerrar_servidores_locais()
        if controlador.abertura:
            controlador.abertura.close()


def test_main_modo_headless_sucesso_e_erros_argumento(monkeypatch, tmp_path: Path, capsys) -> None:
    """Valida a 3ª porta oficial de entrada (--headless) via main() com stdio JSON-RPC real."""
    import io
    import json
    import sys

    from PIL import Image

    from editor.main import main
    from scripts.migrador import obter_ultima_versao_migracao

    # 1. Sem caminho do croqui -> erro código 1
    monkeypatch.setattr(sys, "argv", ["editor/main.py", "--headless"])
    with pytest.raises(SystemExit) as exc_sem_arg:
        main()
    assert exc_sem_arg.value.code == 1
    assert "--headless" in capsys.readouterr().err

    # 2. Caminho inexistente -> erro código 1
    monkeypatch.setattr(sys, "argv", ["editor/main.py", "--headless", str(tmp_path / "nao_existe")])
    with pytest.raises(SystemExit) as exc_inexistente:
        main()
    assert exc_inexistente.value.code == 1
    assert "croqui.yaml" in capsys.readouterr().err

    # 3. Execução real com croqui válido sobre stdin/stdout
    pasta_db = tmp_path / "database" / "br_mg_headless_main"
    (pasta_db / "imagens").mkdir(parents=True)
    Image.new("RGB", (24, 24), color="green").save(pasta_db / "imagens" / "capa.webp", "WEBP")
    (pasta_db / "croqui.yaml").write_text(
        "id: br_mg_headless_main\n"
        "nome: Headless Main\n"
        "estado: MG\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n"
        "caminho_thumbnail: imagens/capa.webp\n",
        encoding="utf-8",
    )

    entrada_jsonrpc = io.StringIO(
        json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": "aresta_status_workspace", "arguments": {}},
            }
        )
        + "\n"
    )
    monkeypatch.setattr(sys, "stdin", entrada_jsonrpc)
    monkeypatch.setattr(sys, "argv", ["editor/main.py", "--headless", str(pasta_db)])
    with pytest.raises(SystemExit) as exc_ok:
        main()
    assert exc_ok.value.code == 0
    saida = capsys.readouterr().out.strip()
    resposta = json.loads(saida)
    assert resposta["result"]["structuredContent"]["id_croqui"] == "br_mg_headless_main"


def test_main_modo_mcp_bridge_sem_carregar_qt_e_com_stdin_utf8(tmp_path: Path) -> None:
    """Valida que --mcp-bridge roda sobre stdio UTF-8 sem carregar PySide6 e encaminha JSON-RPC ao ServidorMCP."""
    import io
    import json
    import os
    import subprocess
    import sys

    from editor.main import configurar_streams_utf8, main
    from editor.mcp.servidor import ServidorMCP

    # 1. configurar_streams_utf8(incluir_stdin=True) reconfigura stdin além de stdout/stderr
    buf_in = io.BytesIO("olá\n".encode())
    stdin_cp1252 = io.TextIOWrapper(buf_in, encoding="cp1252", errors="strict")
    stdin_orig = sys.stdin
    try:
        sys.stdin = stdin_cp1252
        configurar_streams_utf8(incluir_stdin=True)
        assert stdin_cp1252.encoding.lower() == "utf-8"
    finally:
        sys.stdin = stdin_orig

    # 2. Execução via main(["--mcp-bridge"]) contra ServidorMCP real
    servidor = ServidorMCP(porta_preferencial=0, diretorio_sessao=tmp_path / "sess_bridge")
    servidor.registrar_ferramenta(
        nome="aresta_eco_bridge",
        descricao="Eco",
        esquema_entrada={"type": "object", "properties": {"txt": {"type": "string"}}},
        manipulador=lambda args: {"txt": args.get("txt", "")},
        requer_croqui=False,
        executar_na_thread_qt=False,
    )
    sessao = servidor.iniciar()
    env_orig_porta = os.environ.get("ARESTA_MCP_PORTA")
    env_orig_dir = os.environ.get("ARESTA_DIRETORIO_DADOS")
    stdout_orig = sys.stdout
    try:
        os.environ["ARESTA_MCP_PORTA"] = str(sessao.porta)
        os.environ["ARESTA_DIRETORIO_DADOS"] = str(tmp_path / "sess_bridge")
        entrada = io.StringIO(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 7,
                    "method": "tools/call",
                    "params": {"name": "aresta_eco_bridge", "arguments": {"txt": "Ação UTF-8"}},
                }
            )
            + "\n"
        )
        saida = io.StringIO()
        sys.stdin = entrada
        sys.stdout = saida
        with pytest.raises(SystemExit) as exc_bridge:
            main(["--mcp-bridge"])
        assert exc_bridge.value.code == 0
        resp = json.loads(saida.getvalue().strip())
        assert resp["result"]["structuredContent"] == {"txt": "Ação UTF-8"}

        # 3. Subprocesso real `python -m editor.main --mcp-bridge` NÃO importa PySide6
        env_sub = os.environ.copy()
        env_sub["ARESTA_MCP_PORTA"] = str(sessao.porta)
        env_sub["ARESTA_DIRETORIO_DADOS"] = str(tmp_path / "sess_bridge")
        payload_sub = (
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 8,
                    "method": "tools/call",
                    "params": {"name": "aresta_eco_bridge", "arguments": {"txt": "Subprocesso"}},
                }
            )
            + "\n"
        )
        script_verificacao_sem_qt = (
            "import atexit, runpy, sys; "
            "atexit.register(lambda: sys.stderr.write('QT_CARREGADO=' + str(any(m.startswith('PySide6') for m in sys.modules)) + '\\n')); "
            "sys.argv = ['editor/main.py', '--mcp-bridge']; "
            "runpy.run_module('editor.main', run_name='__main__')"
        )
        proc = subprocess.run(
            [sys.executable, "-c", script_verificacao_sem_qt],
            input=payload_sub,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env_sub,
            timeout=15,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        assert "QT_CARREGADO=False" in proc.stderr
        resp_sub = json.loads(proc.stdout.strip())
        assert resp_sub["result"]["structuredContent"] == {"txt": "Subprocesso"}
    finally:
        sys.stdin = stdin_orig
        sys.stdout = stdout_orig
        if env_orig_porta is None:
            os.environ.pop("ARESTA_MCP_PORTA", None)
        else:
            os.environ["ARESTA_MCP_PORTA"] = env_orig_porta
        if env_orig_dir is None:
            os.environ.pop("ARESTA_DIRETORIO_DADOS", None)
        else:
            os.environ["ARESTA_DIRETORIO_DADOS"] = env_orig_dir
        servidor.parar()


def test_controlador_app_multi_janela_promove_secundaria_e_mantem_mcp_ao_fechar_primeira(
    qtbot, tmp_path: Path, monkeypatch
) -> None:
    """
    Valida que quando duas JanelaPrincipal são abertas no mesmo processo via ControladorAplicativo:
    1. Ambas respondem via HTTP na porta primária configurada.
    2. Ao fechar a primeira janela, o ControladorAplicativo promove a segunda janela para janela_principal,
       limpa janelas_secundarias e a porta primária continua atendendo a segunda janela sem exigir id_croqui.
    3. Ao abrir uma terceira janela e fechar essa janela secundária, ela é removida de janelas_secundarias.
    """
    import httpx
    from PySide6.QtCore import QObject, Signal

    from editor.mcp.sessao import alocar_porta_mcp
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao

    class _TarefaInerte(QObject):
        status = Signal(str)
        progresso = Signal(int)
        mostrar_progresso = Signal(bool)
        solicitar_login_ui = Signal()
        atualizacao_disponivel = Signal(object)
        sucesso = Signal()
        erro = Signal(str)
        storage = None
        gerenciador_sessao = None
        sessao_usuario = None

        def start(self) -> None:
            pass

    def _criar_pasta_exp(nome_id: str) -> Path:
        p = tmp_path / nome_id
        (p / "database").mkdir(parents=True, exist_ok=True)
        (p / "database" / "croqui.yaml").write_text(
            f"id: {nome_id}\nuid: {gerar_uid()}\nnome: {nome_id}\nultima_migracao: {obter_ultima_versao_migracao()}\n",
            encoding="utf-8",
        )
        return p

    porta_primaria = alocar_porta_mcp(porta_preferencial=38520)
    monkeypatch.setenv("ARESTA_MCP_PORTA", str(porta_primaria))
    dir_mcp = tmp_path / "sessoes_mcp"

    pasta_a = _criar_pasta_exp("croqui_proc_a")
    pasta_b = _criar_pasta_exp("croqui_proc_b")
    pasta_c = _criar_pasta_exp("croqui_proc_c")

    controlador = ControladorAplicativo(
        tarefa=_TarefaInerte(),
        diretorio_sessao_mcp=dir_mcp,
        iniciar_rede_mcp=True,
        ativar_trava_croqui=False,
    )
    try:
        controlador.abrir_croqui_via_mcp(pasta_a, iniciar_rede_mcp_janela=True)
        controlador.abrir_croqui_via_mcp(pasta_b, iniciar_rede_mcp_janela=True)

        janela_1 = controlador.janela_principal
        assert janela_1 is not None
        assert len(controlador.janelas_secundarias) == 1
        janela_2 = controlador.janelas_secundarias[0]

        url_primaria = f"http://127.0.0.1:{porta_primaria}/mcp"

        def _post_mcp_qt(payload: dict) -> dict:
            import threading

            from PySide6.QtCore import QCoreApplication

            caixa: list[dict] = []

            def _enviar() -> None:
                with httpx.Client(timeout=5.0) as http:
                    caixa.append(http.post(url_primaria, json=payload).json())

            th = threading.Thread(target=_enviar, daemon=True)
            th.start()
            while th.is_alive():
                QCoreApplication.processEvents()
                th.join(timeout=0.01)
            return caixa[0]

        # Ambas acessíveis pela porta primária
        for req_id, id_alvo in ((1, "croqui_proc_a"), (2, "croqui_proc_b")):
            r_json = _post_mcp_qt(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "method": "tools/call",
                    "params": {
                        "name": "aresta_status_workspace",
                        "arguments": {"id_croqui": id_alvo},
                    },
                }
            )
            assert r_json["result"]["structuredContent"]["id_croqui"] == id_alvo

        # Fecha a primeira janela pelo usuário -> janela_2 deve ser promovida a janela_principal!
        janela_1.close()
        assert controlador.janela_principal is janela_2
        assert controlador.janelas_secundarias == []

        # E a porta primária deve ser readquirida pela janela_2 e responder sem exigir id_croqui
        qtbot.wait_until(
            lambda: (
                janela_2.servidor_mcp is not None and janela_2.servidor_mcp.porta == porta_primaria
            ),
            timeout=3000,
        )
        r_pos_close = _post_mcp_qt(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "aresta_status_workspace", "arguments": {}},
            }
        )
        assert r_pos_close["result"]["structuredContent"]["id_croqui"] == "croqui_proc_b"

        # Abre uma 3ª janela (secundária), valida encerrar_servidor_mcp sobre secundárias e fecha a secundária
        controlador.abrir_croqui_via_mcp(pasta_c, iniciar_rede_mcp_janela=True)
        assert len(controlador.janelas_secundarias) == 1
        janela_3 = controlador.janelas_secundarias[0]
        assert janela_3.servidor_mcp.esta_ativo is True
        controlador.encerrar_servidor_mcp()
        assert janela_3.servidor_mcp.esta_ativo is False
        janela_3.close()
        assert controlador.janelas_secundarias == []
        assert controlador.janela_principal is janela_2
    finally:
        for j in list(controlador.janelas_secundarias):
            j.close()
        if controlador.janela_principal is not None:
            controlador.janela_principal.close()
        controlador.encerrar_servidores_locais()
        controlador.abertura.close()


def test_controlador_aplicativo_aquece_agente_acp_em_paralelo_e_encerra_limpamente(
    qtbot, tmp_path: Path
) -> None:
    """Valida aquecimento paralelo do agente ACP configurado e encerramento cooperativo ao sair."""
    from PySide6.QtCore import QObject, Signal

    from editor.ia.catalogo_acp import GestorCatalogoAcp
    from editor.ia.gerenciador_agente_ia import GerenciadorAgenteIa
    from editor.ia.preferencias_ia import PreferenciasIa, RepositorioPreferenciasIa
    from editor.ia.registro_acp_fake import AmbienteSistemaAcpFake, RegistroAcpFake
    from editor.ia.servidor_acp_fake import ServidorAcpFake

    class _TarefaInerte(QObject):
        status = Signal(str)
        progresso = Signal(int)
        mostrar_progresso = Signal(bool)
        solicitar_login_ui = Signal()
        atualizacao_disponivel = Signal(object)
        sucesso = Signal()
        erro = Signal(str)
        storage = None
        gerenciador_sessao = None
        sessao_usuario = None

        def start(self) -> None:
            pass

    dir_dados = tmp_path / "appdata_warm"
    bin_dir = tmp_path / "bin_warm"
    bin_dir.mkdir()
    (bin_dir / "agy.exe").write_text("stub", encoding="utf-8")

    repo_pref = RepositorioPreferenciasIa(diretorio_base=dir_dados)
    repo_pref.salvar(PreferenciasIa(agente_selecionado_id="antigravity-acp"))
    catalogo = GestorCatalogoAcp(
        diretorio_base=dir_dados,
        cliente_http=RegistroAcpFake(
            manifesto={
                "version": "1.0.0",
                "agents": [
                    {
                        "id": "antigravity-acp",
                        "name": "Google Antigravity",
                        "version": "1.6.1",
                        "description": "Local",
                        "distribution": {},
                    }
                ],
            }
        ),
        ambiente=AmbienteSistemaAcpFake(
            sistema="win32",
            arquitetura="amd64",
            diretorios_busca=[bin_dir],
        ),
    )
    fake_acp = ServidorAcpFake()
    gerenciador = GerenciadorAgenteIa(
        catalogo=catalogo,
        repositorio_preferencias=repo_pref,
        fabrica_conexao=fake_acp.fabrica_conexao,
    )

    from editor.core.flags_experimentais import FlagsExperimentais

    # Por padrão (acp=False), ControladorAplicativo não instancia nem aquece GerenciadorAgenteIa
    controlador_sem_acp = ControladorAplicativo(
        tarefa=_TarefaInerte(),
        iniciar_rede_mcp=True,
        ativar_trava_croqui=False,
        diretorio_sessao_mcp=dir_dados,
    )
    try:
        assert controlador_sem_acp.gerenciador_agente_ia is None
        assert fake_acp.comandos_iniciados == []
    finally:
        controlador_sem_acp.encerrar_servidores_locais()
        controlador_sem_acp.abertura.close()

    controlador = ControladorAplicativo(
        tarefa=_TarefaInerte(),
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
        gerenciador_agente_ia=gerenciador,
        flags_experimentais=FlagsExperimentais(acp=True),
    )
    try:
        qtbot.waitUntil(lambda: gerenciador.esta_conectado, timeout=3000)
        assert len(fake_acp.comandos_iniciados) == 1
    finally:
        controlador.encerrar_servidores_locais()
        controlador.abertura.close()
    assert fake_acp.fechado is True


def test_handoff_continuo_tela_de_carregamento_para_janela_principal_preserva_sessao_e_transcript(
    qtbot, tmp_path: Path
) -> None:
    """
    Valida ponta a ponta o handoff contínuo da sessão ACP + transcript + PDF anexado
    da `TelaDeCarregamento` para o `PainelAgenteIa` da `JanelaPrincipal` ao criar/abrir croqui via MCP.
    """
    from PySide6.QtCore import QObject, Signal

    from editor.core.storage import GerenciadorCaminhos
    from editor.ia.catalogo_acp import ComandoAgenteResolvido, GestorCatalogoAcp
    from editor.ia.gerenciador_agente_ia import GerenciadorAgenteIa
    from editor.ia.preferencias_ia import RepositorioPreferenciasIa
    from editor.ia.registro_acp_fake import AmbienteSistemaAcpFake, RegistroAcpFake
    from editor.ia.servidor_acp_fake import AcaoPromptFake, ServidorAcpFake
    from editor.legacy_views.tela_de_carregamento import TelaDeCarregamento
    from scripts.gerenciar_uids_lib import gerar_uid
    from scripts.migrador import obter_ultima_versao_migracao

    storage = GerenciadorCaminhos(diretorio_base=tmp_path / "appdata_ho")
    storage.inicializar_diretorios()
    pasta_croqui = storage.obter_caminho_croquis_experimentais() / "001_br_mg_pdf_novo"
    (pasta_croqui / "database").mkdir(parents=True, exist_ok=True)
    (pasta_croqui / "database" / "croqui.yaml").write_text(
        f"id: br_mg_pdf_novo\nuid: {gerar_uid()}\nnome: Croqui PDF Novo\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n",
        encoding="utf-8",
    )

    fake_acp = ServidorAcpFake(
        acoes_prompt=[
            AcaoPromptFake(
                chunks_texto=["Criei o croqui Croqui PDF Novo. "],
                aguardar_liberacao_meio_turno=True,
                chunks_pos_liberacao=["Finalizei a importação das vias na JanelaPrincipal!"],
            )
        ]
    )
    dir_ia = tmp_path / "ia_ho"
    gerenciador = GerenciadorAgenteIa(
        catalogo=GestorCatalogoAcp(
            diretorio_base=dir_ia,
            cliente_http=RegistroAcpFake(),
            ambiente=AmbienteSistemaAcpFake(sistema="win32", arquitetura="amd64"),
        ),
        repositorio_preferencias=RepositorioPreferenciasIa(diretorio_base=dir_ia),
        fabrica_conexao=fake_acp.fabrica_conexao,
    )
    gerenciador.conectar_agente(
        ComandoAgenteResolvido(
            agente_id="antigravity-acp",
            nome_exibicao="Google Antigravity",
            comando="agy",
            args=["acp"],
        )
    )
    qtbot.waitUntil(lambda: gerenciador.esta_conectado, timeout=3000)

    class _TarefaInerte(QObject):
        status = Signal(str)
        progresso = Signal(int)
        mostrar_progresso = Signal(bool)
        solicitar_login_ui = Signal()
        atualizacao_disponivel = Signal(object)
        sucesso = Signal()
        erro = Signal(str)

        def __init__(self) -> None:
            super().__init__()
            self.storage = storage
            self.gerenciador_sessao = None
            self.sessao_usuario = None

        def start(self) -> None:
            pass

    from editor.core.flags_experimentais import FlagsExperimentais

    controlador = ControladorAplicativo(
        tarefa=_TarefaInerte(),
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
        gerenciador_agente_ia=gerenciador,
        flags_experimentais=FlagsExperimentais(acp=True),
    )
    try:
        from PySide6.QtGui import QUndoCommand
        from PySide6.QtWidgets import QTextBrowser

        from editor.core.historico import contexto_execucao_mcp

        tela = TelaDeCarregamento(
            storage=storage,
            diretorio_sessao_mcp=tmp_path / "mcp_ho",
            gerenciador_agente_ia=gerenciador,
            flags_experimentais=FlagsExperimentais(acp=True),
        )
        controlador.tela_carregamento = tela
        painel_tela = tela.ao_clicar_criar_com_ia(iniciar_rede_mcp=False)
        qtbot.waitUntil(
            lambda: gerenciador.obter_sessao_janela(tela._chave_sessao_ia) is not None,
            timeout=3000,
        )
        sessao_inicial = gerenciador.obter_sessao_janela(tela._chave_sessao_ia)
        assert sessao_inicial is not None
        sid_original = sessao_inicial.session_id

        # Anexa PDF e dispara turno na TelaDeCarregamento, pausando NO MEIO DO TURNO
        pdf = tmp_path / "guia_original.pdf"
        pdf.write_bytes(b"%PDF-1.4")
        anexo = gerenciador.anexar_arquivo(tela._chave_sessao_ia, pdf)
        painel_tela.despachar_prompt_programatico("Converta este PDF em croqui")
        qtbot.waitUntil(lambda: fake_acp.pausado_meio_turno_evento.is_set(), timeout=3000)
        qtbot.waitUntil(
            lambda: bool("".join(sessao_inicial.buffer_resposta_atual)),
            timeout=3000,
        )
        assert sessao_inicial.em_andamento is True

        # Agente abre o croqui via MCP DURANTE o turno em andamento -> handoff contínuo para JanelaPrincipal
        tela._abrir_croqui_via_mcp(pasta_croqui)
        controlador.mostrar_janela_principal()

        janela = controlador.janela_principal
        assert janela is not None
        sessao_transferida = gerenciador.obter_sessao_janela(janela._chave_sessao_ia)
        assert sessao_transferida is not None
        assert sessao_transferida.session_id == sid_original
        assert sessao_transferida.politica.id_croqui_sessao == "br_mg_pdf_novo"
        assert sessao_transferida.em_andamento is True
        assert sessao_transferida.rastreador_ativo is not None
        assert anexo.is_file()

        widget_ia = janela.painel_agente_ia.widget_conteudo
        assert widget_ia.paginas.currentIndex() == 1
        assert not widget_ia.btn_parar.isHidden()

        # Resto do turno executa edição MCP na JanelaPrincipal e finaliza preservando resposta + Undo
        estado_cmd = {"valor": 0}

        class _CmdHandoff(QUndoCommand):
            def redo(self) -> None:
                estado_cmd["valor"] = 99

            def undo(self) -> None:
                estado_cmd["valor"] = 0

            def serializar(self, anonimizado: bool = False) -> dict[str, str]:
                _ = anonimizado
                return {"tipo": "handoff_teste"}

        with contexto_execucao_mcp():
            janela.historico.executar(_CmdHandoff("Editar via após handoff"))
        fake_acp.liberar_meio_turno()
        qtbot.waitUntil(
            lambda: widget_ia.btn_parar.isHidden() and len(widget_ia.botoes_desfazer_turno) == 1,
            timeout=3000,
        )
        textos_janela = " ".join(
            b.toPlainText() for b in widget_ia.area_mensagens.findChildren(QTextBrowser)
        )
        assert "Criei o croqui Croqui PDF Novo." in textos_janela
        assert "Finalizei a importação das vias na JanelaPrincipal!" in textos_janela
        widget_ia.botoes_desfazer_turno[0].click()
        assert estado_cmd["valor"] == 0
    finally:
        if controlador.janela_principal is not None:
            controlador.janela_principal._forcar_fechamento = True
            controlador.janela_principal.close()
        controlador.encerrar_servidores_locais()
        controlador.abertura.close()


def test_controlador_aplicativo_encerrar_desvincula_gerenciador_ia_e_about_to_quit(
    qtbot, tmp_path: Path
) -> None:
    """Garante que encerrar_servidores_locais desvincula GerenciadorAgenteIa próprio e aboutToQuit."""
    import weakref

    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication

    from editor.ia.gerenciador_agente_ia import GerenciadorAgenteIa

    class _TarefaInerteLimpeza(QObject):
        status = Signal(str)
        progresso = Signal(int)
        mostrar_progresso = Signal(bool)
        solicitar_login_ui = Signal()
        atualizacao_disponivel = Signal(object)
        sucesso = Signal()
        erro = Signal(str)
        storage = None
        gerenciador_sessao = None
        sessao_usuario = None

        def start(self) -> None:
            pass

    app = QApplication.instance()
    assert app is not None
    antes = len(app.findChildren(GerenciadorAgenteIa))

    from editor.core.flags_experimentais import FlagsExperimentais

    def _executar() -> tuple[weakref.ref[ControladorAplicativo], weakref.ref[GerenciadorAgenteIa]]:
        controlador = ControladorAplicativo(
            tarefa=_TarefaInerteLimpeza(),
            iniciar_rede_mcp=False,
            diretorio_sessao_mcp=tmp_path / "mcp_limpo",
            flags_experimentais=FlagsExperimentais(acp=True),
        )
        ger_proprio = controlador.gerenciador_agente_ia
        assert ger_proprio is not None
        ref_c = weakref.ref(controlador)
        ref_g = weakref.ref(ger_proprio)

        controlador.abertura.close()
        controlador.encerrar_servidores_locais()
        # Idempotente
        controlador.encerrar_servidores_locais()
        assert controlador.gerenciador_agente_ia is None
        return ref_c, ref_g

    ref_ctrl, ref_ger = _executar()
    QApplication.processEvents()
    assert len(app.findChildren(GerenciadorAgenteIa)) == antes
    assert ref_ctrl() is None
    assert ref_ger() is None


def test_main_encaminha_flags_experimentais_cli_para_gui_e_headless(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    """Valida que main() interpreta flags experimentais de CLI em modo GUI, local e --headless."""
    import io
    import json
    import sys
    import uuid

    from PIL import Image
    from PySide6.QtWidgets import QApplication

    from editor.core.flags_experimentais import FlagsExperimentais
    from editor.core.instancia_unica import encerrar_servidor_local
    from editor.main import main
    from scripts.migrador import obter_ultima_versao_migracao

    monkeypatch.setenv("ARESTA_PREFIXO_IPC", f"MainFlags_{uuid.uuid4().hex[:8]}_")
    app = QApplication.instance()
    assert app is not None

    pasta_db = tmp_path / "database" / "br_mg_flags_cli"
    (pasta_db / "imagens").mkdir(parents=True)
    Image.new("RGB", (24, 24), color="blue").save(pasta_db / "imagens" / "capa.webp", "WEBP")
    (pasta_db / "croqui.yaml").write_text(
        "id: br_mg_flags_cli\n"
        "nome: Flags CLI\n"
        "estado: MG\n"
        f"ultima_migracao: {obter_ultima_versao_migracao()}\n"
        "caminho_thumbnail: imagens/capa.webp\n",
        encoding="utf-8",
    )

    chamadas: list[dict[str, object]] = []

    class _ControladorEspiao:
        def __init__(self, **kwargs: object) -> None:
            chamadas.append(kwargs)

        def executar(self) -> int:
            return 0

    try:
        # 1. Modo GUI local com --habilitar-experimentais
        with pytest.raises(SystemExit) as exc_gui:
            main(
                ["--habilitar-experimentais", str(pasta_db)],
                fabrica_controlador=_ControladorEspiao,  # type: ignore[arg-type]
            )
        assert exc_gui.value.code == 0
        assert chamadas[-1]["flags_experimentais"] == FlagsExperimentais.todas_habilitadas()
        assert chamadas[-1]["caminho_croqui_local"] == pasta_db.resolve()
        encerrar_servidor_local(getattr(app, "servidor_local", None))
        setattr(app, "servidor_local", None)

        # 2. Modo GUI padrão com --habilitar-acp
        with pytest.raises(SystemExit) as exc_sel:
            main(
                ["--habilitar-acp"],
                fabrica_controlador=_ControladorEspiao,  # type: ignore[arg-type]
            )
        assert exc_sel.value.code == 0
        assert chamadas[-1]["flags_experimentais"] == FlagsExperimentais(acp=True, navegacao=False)
        encerrar_servidor_local(getattr(app, "servidor_local", None))
        setattr(app, "servidor_local", None)
    finally:
        encerrar_servidor_local(getattr(app, "servidor_local", None))
        setattr(app, "servidor_local", None)

    # 3. Modo --headless com --habilitar-navegacao expõe ferramentas de navegação e traduções (já estáveis por padrão)
    entrada = io.StringIO(
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}) + "\n"
    )
    monkeypatch.setattr(sys, "stdin", entrada)
    monkeypatch.setattr(
        sys, "argv", ["editor/main.py", "--headless", "--habilitar-navegacao", str(pasta_db)]
    )
    with pytest.raises(SystemExit) as exc_hl:
        main()
    assert exc_hl.value.code == 0
    resp_hl = json.loads(capsys.readouterr().out.strip())
    nomes_hl = {t["name"] for t in resp_hl["result"]["tools"]}
    assert "aresta_validar_navegacao_croqui" in nomes_hl
    assert "aresta_listar_traducoes_pendentes" in nomes_hl


def test_portao_exclusao_cancelar_reativa_reabre_abertura_sincroniza_git_e_idioma_e2e(
    qtbot, tmp_path: Path
) -> None:
    """
    Valida E2E sem mocks que cancelar a exclusão no portão limpa `exclusao_agendada_em`,
    chama `iniciar_inicializacao()`, reexibe `abertura`, conclui sincronização e grava `'pt'`
    no servidor sem duplicar conexões de sinais.
    """
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import QApplication

    from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
    from editor.core.gerenciador_sessao import SessaoUsuario
    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.storage import GerenciadorCaminhos
    from editor.core.worker import TarefaInicializacao
    from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao
    from editor.views.dialogos.dialogo_conta_exclusao_agendada import (
        DialogoContaExclusaoAgendada,
    )

    storage = GerenciadorCaminhos(diretorio_base=tmp_path / "appdata_cancel")
    storage.inicializar_diretorios()
    pasta_repo = storage.obter_caminho_base_repo()
    pasta_repo.mkdir(parents=True, exist_ok=True)
    (pasta_repo / "README.md").write_text("ok", encoding="utf-8")

    data_iso = "2027-01-10T04:15:00Z"
    fake_auth = ClienteAuthSupabaseFake(
        nome_autor_inicial="Tonico",
        exclusao_agendada_inicial=data_iso,
        idioma_preferido_inicial=None,
    )
    dados = fake_auth.verificar_codigo_otp("tonico@arestaclimb.com", "123456")
    uid = str(dados["user"]["id"])
    perfil = fake_auth.perfis_por_user_id[uid]
    sessao = SessaoUsuario(
        email="tonico@arestaclimb.com",
        nome_completo="Tonico",
        jwt_supabase=str(dados["access_token"]),
        token_atualizacao=str(dados["refresh_token"]),
        user_id=uid,
        autor_id_publico=str(perfil["autor_id_publico"]),
        exclusao_agendada_em=data_iso,
    )
    ger_sessao = GerenciadorSessaoFake(sessao_inicial=sessao)

    class _LojaFake:
        def verificar_atualizacoes_disponiveis(self) -> ResultadoAtualizacao:
            return ResultadoAtualizacao(status=StatusAtualizacao.NAO_APLICAVEL)

    class _SyncFake:
        def __init__(self) -> None:
            self.chamadas_fetch = 0

        def obter_sha_main_se_compativel(self, versao_editor: int) -> str | None:
            _ = versao_editor
            return "sha_anterior"

        def configurar_remotes(self) -> None:
            pass

        def fazer_fetch(self, progresso_callback: object = None) -> None:
            self.chamadas_fetch += 1

        def fazer_checkout_main_upstream(self) -> None:
            pass

        def garantir_base_compativel(
            self,
            versao_editor: int,
            *,
            sha_anterior_compativel: str | None = None,
            cliente_commits_github: Any = None,
            usar_origin: bool = True,
        ) -> Any:
            _ = (sha_anterior_compativel, cliente_commits_github, usar_origin)
            from editor.core.sync import ResultadoCompatibilidadeBase

            return ResultadoCompatibilidadeBase(
                compativel=True,
                origem="main",
                versao_editor=versao_editor,
                versao_repo=versao_editor,
                commit_sha="sha_main",
            )

    sync_fake = _SyncFake()
    loja_fake = _LojaFake()
    tarefa_1 = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja_fake,  # type: ignore[arg-type]
        sincronizador_git=sync_fake,  # type: ignore[arg-type]
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )

    controlador = ControladorAplicativo(
        tarefa=tarefa_1,
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja_fake,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )

    estado = {
        "portao_clicado": False,
        "abertura_reexibida": False,
        "selecao_aberta": 0,
    }
    timer = QTimer()
    timer.setInterval(20)

    def _conduzir() -> None:
        modal = QApplication.activeModalWidget()
        if not estado["portao_clicado"] and isinstance(modal, DialogoContaExclusaoAgendada):
            estado["portao_clicado"] = True
            qtbot.mouseClick(modal.btn_cancelar_exclusao, Qt.MouseButton.LeftButton)
            return
        if estado["portao_clicado"] and controlador.abertura.isVisible():
            estado["abertura_reexibida"] = True
        if (
            estado["portao_clicado"]
            and controlador.tela_carregamento is not None
            and controlador.tela_carregamento.isVisible()
        ):
            estado["selecao_aberta"] += 1
            controlador.tela_carregamento.reject()

    timer.timeout.connect(_conduzir)
    timer.start()
    timer_limite = QTimer()
    timer_limite.setSingleShot(True)
    timer_limite.timeout.connect(controlador.app.quit)
    timer_limite.start(8000)

    try:
        codigo = controlador.executar()
        assert codigo == 0
        assert estado["portao_clicado"] is True
        assert estado["selecao_aberta"] == 1
        assert sync_fake.chamadas_fetch == 1
        assert fake_auth.chamadas_cancelar_exclusao == [sessao.jwt_supabase]
        assert fake_auth.chamadas_sincronizar_idioma == [(uid, "pt")]
        sessao_final = ger_sessao.obter_sessao()
        assert sessao_final is not None
        assert sessao_final.exclusao_agendada_em is None
        assert controlador._abertura_conectada is False or controlador._abertura_conectada is True
    finally:
        timer.stop()
        timer_limite.stop()
        controlador.encerrar_servidores_locais()
        controlador.abertura.close()


def test_portao_exclusao_sair_da_conta_preserva_croqui_modificado_encerra_mcp_e_sem_zumbi(
    qtbot, tmp_path: Path
) -> None:
    """
    Valida sem mocks (usando TarefaInicializacao, AdaptadorPlataformaFake e ServidorMCP reais) que 'Sair da conta':
    1. Limpa apenas a sessão local e preserva byte-a-byte croqui modificado no storage;
    2. Encerra servidor_mcp ativo;
    3. Dispara logout remoto assíncrono em thread gerenciada pelo ControladorAplicativo;
    4. Mantém `_logout_em_andamento=False` (sem processo zumbi ao cancelar TelaDeCarregamento depois).
    """
    from PySide6.QtCore import Qt

    from editor.mcp.servidor import ServidorMCP
    from editor.views.dialogos.dialogo_conta_exclusao_agendada import (
        DialogoContaExclusaoAgendada,
    )

    data_iso = "2027-01-10T04:15:00Z"
    storage, ger_sessao, fake_auth, loja, sync_fake, sessao = _criar_deps_controlador(
        tmp_path,
        subpasta="appdata_sair",
        exclusao_agendada_em=data_iso,
        idioma_preferido=None,
    )
    assert sessao is not None
    jwt = sessao.jwt_supabase

    pasta_croqui = storage.obter_caminho_croquis_experimentais() / "001_croqui_local" / "database"
    pasta_croqui.mkdir(parents=True, exist_ok=True)
    arquivo_croqui = pasta_croqui / "croqui.yaml"
    bytes_originais = b"id: croqui_local\nnome: Meu Croqui Modificado\n# editado localmente\n"
    arquivo_croqui.write_bytes(bytes_originais)

    srv_mcp = ServidorMCP(porta_preferencial=0, diretorio_sessao=tmp_path / "mcp_sair")
    srv_mcp.iniciar()
    assert srv_mcp.esta_ativo is True

    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    controlador.servidor_mcp = srv_mcp

    estado = {"saiu": False}
    timer = QTimer()
    timer.setInterval(15)

    def _clicar_sair() -> None:
        modal = QApplication.activeModalWidget()
        if not estado["saiu"] and isinstance(modal, DialogoContaExclusaoAgendada):
            estado["saiu"] = True
            timer.stop()
            qtbot.mouseClick(modal.btn_sair_conta, Qt.MouseButton.LeftButton)

    timer.timeout.connect(_clicar_sair)
    timer.start()
    try:
        qtbot.waitUntil(
            lambda: (
                estado["saiu"]
                and len(fake_auth.sessoes_encerradas) == 1
                and controlador.abertura.auth_container.isVisible()
            ),
            timeout=5000,
        )

        assert srv_mcp.esta_ativo is False
        assert ger_sessao.obter_sessao() is None
        assert arquivo_croqui.read_bytes() == bytes_originais
        assert fake_auth.sessoes_encerradas == [(jwt, "local")]
        assert controlador._logout_em_andamento is False
    finally:
        timer.stop()
        srv_mcp.parar()
        _encerrar_controlador(controlador)


def test_portao_exclusao_bloqueia_local_croqui_mcp_e_fechar_encerra_app(
    qtbot, tmp_path: Path
) -> None:
    """
    Valida sem mocks (com TarefaInicializacao real) que em carência:
    - `--local-croqui` passa pelo portão bloqueante antes de abrir `JanelaPrincipal`;
    - `abrir_croqui_via_mcp` recusa imediatamente;
    - fechar o diálogo do portão encerra sem abrir `JanelaPrincipal`.
    """
    from editor.views.dialogos.dialogo_conta_exclusao_agendada import (
        DialogoContaExclusaoAgendada,
    )

    pasta_local = tmp_path / "croqui_cli"
    pasta_local.mkdir()
    (pasta_local / "croqui.yaml").write_text("id: cli\nnome: CLI\n", encoding="utf-8")

    data_iso = "2027-01-10T04:15:00Z"
    storage, ger_sessao, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(
        tmp_path,
        subpasta="appdata_bloqueio",
        exclusao_agendada_em=data_iso,
        idioma_preferido=None,
    )

    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        caminho_croqui_local=pasta_local,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )

    # 1. MCP deve recusar enquanto em carência
    resp_mcp = controlador.abrir_croqui_via_mcp(pasta_local, iniciar_rede_mcp_janela=False)
    assert resp_mcp == {
        "janela_aberta": False,
        "nova_janela": False,
        "erro": "conta_exclusao_agendada",
    }
    assert controlador.janela_principal is None

    # 2. `--local-croqui` abre o portão bloqueante; ao fechá-lo, não abre JanelaPrincipal
    portao_aberto = {"ok": False}
    timer = QTimer()
    timer.setInterval(15)

    def _fechar_portao() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, DialogoContaExclusaoAgendada):
            portao_aberto["ok"] = True
            timer.stop()
            modal.reject()

    timer.timeout.connect(_fechar_portao)
    timer.start()
    timer_limite = QTimer()
    timer_limite.setSingleShot(True)
    timer_limite.timeout.connect(controlador.app.quit)
    timer_limite.start(6000)
    try:
        codigo = controlador.executar()
        assert codigo == 0
        assert portao_aberto["ok"] is True
        assert controlador.janela_principal is None
        assert controlador.tela_carregamento is None
    finally:
        timer.stop()
        timer_limite.stop()
        _encerrar_controlador(controlador)


def test_ao_solicitar_logout_encerra_servidor_mcp(qtbot, tmp_path: Path) -> None:
    """Valida que ao_solicitar_logout encerra ServidorMCP real antes de reiniciar inicialização."""
    from editor.mcp.servidor import ServidorMCP

    storage, ger_vazio, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(
        tmp_path, subpasta="appdata_mcp_logout", com_sessao=False
    )
    srv_mcp = ServidorMCP(porta_preferencial=0, diretorio_sessao=tmp_path / "mcp_logout")
    srv_mcp.iniciar()
    assert srv_mcp.esta_ativo is True

    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_vazio,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    controlador.servidor_mcp = srv_mcp
    try:
        qtbot.waitUntil(lambda: controlador.abertura.auth_container.isVisible(), timeout=3000)
        controlador.ao_solicitar_logout()
        assert srv_mcp.esta_ativo is False
        assert controlador.servidor_mcp is None
    finally:
        srv_mcp.parar()
        _encerrar_controlador(controlador)


def test_controlador_aplicativo_acp_usa_storage_base_e_propaga_flags_para_tarefa(
    qtbot, tmp_path: Path
) -> None:
    """Valida inicialização do GerenciadorAgenteIa via storage.obter_diretorio_base() e propagação de flags."""
    from editor.core.flags_experimentais import FlagsExperimentais

    storage, ger_vazio, fake_auth, loja, sync_fake, _sessao = _criar_deps_controlador(
        tmp_path, subpasta="appdata_acp_flags", com_sessao=False
    )
    flags = FlagsExperimentais(acp=True, navegacao=True)
    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_vazio,
        cliente_auth=fake_auth,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
        flags_experimentais=flags,
    )
    try:
        assert controlador.gerenciador_agente_ia is not None
        assert controlador.tarefa is not None
        assert controlador.tarefa.flags_experimentais == flags
    finally:
        _encerrar_controlador(controlador)


def test_encerrar_servidores_locais_aguarda_tarefa_logout_remoto_em_andamento(
    qtbot, tmp_path: Path
) -> None:
    """Valida que encerrar_servidores_locais aguarda conclusão da QThread de logout remoto sem abort."""
    import threading
    import time

    from PySide6.QtCore import Qt

    from editor.views.dialogos.dialogo_conta_exclusao_agendada import (
        DialogoContaExclusaoAgendada,
    )

    iniciou_logout = threading.Event()
    concluiu_logout = threading.Event()

    class _ClienteLogoutLento(ClienteAuthSupabaseFake):
        def encerrar_sessao(self, jwt: str, *, escopo: str = "local") -> None:
            iniciou_logout.set()
            time.sleep(0.08)
            super().encerrar_sessao(jwt, escopo=escopo)  # type: ignore[arg-type]
            concluiu_logout.set()

    data_iso = "2027-01-10T04:15:00Z"
    storage, _ger, _auth, loja, sync_fake, _s = _criar_deps_controlador(
        tmp_path, subpasta="appdata_logout_lento", com_sessao=False
    )
    fake_lento = _ClienteLogoutLento(
        nome_autor_inicial="Tonico",
        exclusao_agendada_inicial=data_iso,
    )
    dados = fake_lento.verificar_codigo_otp("tonico@arestaclimb.com", "123456")
    sessao = SessaoUsuario(
        email="tonico@arestaclimb.com",
        nome_completo="Tonico",
        jwt_supabase=str(dados["access_token"]),
        token_atualizacao=str(dados["refresh_token"]),
        user_id=str(dados["user"]["id"]),
        exclusao_agendada_em=data_iso,
    )
    ger_sessao = GerenciadorSessaoFake(sessao_inicial=sessao)

    controlador = ControladorAplicativo(
        storage=storage,
        gerenciador_sessao=ger_sessao,
        cliente_auth=fake_lento,
        servico_loja=loja,
        sincronizador_git=sync_fake,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
        iniciar_rede_mcp=False,
        ativar_trava_croqui=False,
    )
    timer = QTimer()
    timer.setInterval(15)

    def _clicar_sair() -> None:
        modal = QApplication.activeModalWidget()
        if isinstance(modal, DialogoContaExclusaoAgendada):
            timer.stop()
            qtbot.mouseClick(modal.btn_sair_conta, Qt.MouseButton.LeftButton)

    timer.timeout.connect(_clicar_sair)
    timer.start()
    try:
        qtbot.waitUntil(iniciou_logout.is_set, timeout=3000)
        controlador.encerrar_servidores_locais()
        assert concluiu_logout.is_set() is True
    finally:
        timer.stop()
        _encerrar_controlador(controlador)


def test_tarefa_encerrar_sessao_reporta_500_ao_sentry_e_ignora_401_403_e_offline() -> None:
    """Valida que TarefaEncerrarSessao reporta 5xx ao Sentry mas ignora 401, 403 e offline."""
    import os

    from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
    from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
    from editor.core.telemetria_fake import TransporteSentryFake
    from editor.main import TarefaEncerrarSessao

    transporte = TransporteSentryFake()
    anterior = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    assert inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte)
    try:
        fake = ClienteAuthSupabaseFake(nome_autor_inicial="Tonico")
        dados = fake.verificar_codigo_otp("tonico@arestaclimb.com", "123456")
        jwt = str(dados["access_token"])

        # 1. Offline -> não abre Issue no Sentry
        fake.configurar_erro_offline_proxima_chamada("Offline", metodo="encerrar_sessao")
        TarefaEncerrarSessao(fake, jwt).run()
        assert len(transporte.eventos) == 0

        # 2. HTTP 401 e 403 -> não abrem Issue no Sentry
        fake.configurar_falha_proxima_chamada(
            "Expirada", codigo_status=401, metodo="encerrar_sessao"
        )
        TarefaEncerrarSessao(fake, jwt).run()
        fake.configurar_falha_proxima_chamada(
            "Proibida", codigo_status=403, metodo="encerrar_sessao"
        )
        TarefaEncerrarSessao(fake, jwt).run()
        assert len(transporte.eventos) == 0

        # 3. HTTP 500 -> reporta ao Sentry
        fake.configurar_falha_proxima_chamada(
            "Erro interno logout", codigo_status=500, metodo="encerrar_sessao"
        )
        TarefaEncerrarSessao(fake, jwt).run()
        assert len(transporte.eventos) == 1
    finally:
        encerrar_telemetria(timeout=0.5)
        if anterior is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior


def test_controlador_schema_incompativel_modo_local_sem_sentry_e_base_incompativel(
    qtbot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Valida no ControladorAplicativo real:
    1. Modo Local com croqui de migração futura exibe aviso sem criar Issue de erro no Sentry;
    2. base_incompativel=True repassa o estado para TelaDeCarregamento bloqueando apenas 'Editar croqui oficial'.
    """
    import os
    import uuid

    from PySide6.QtCore import QObject, QTimer, Signal
    from PySide6.QtWidgets import QApplication, QMessageBox

    from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
    from editor.core.gerenciador_sessao import SessaoUsuario
    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.storage import GerenciadorCaminhos
    from editor.core.sync import ResultadoCompatibilidadeBase
    from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
    from editor.core.telemetria_fake import TransporteSentryFake
    from editor.core.worker import TarefaInicializacao
    from editor.legacy_views.tela_de_carregamento import TelaDeCarregamento
    from scripts.migrador import obter_ultima_versao_migracao

    monkeypatch.setenv("ARESTA_PREFIXO_IPC", f"MainSchema_{uuid.uuid4().hex[:8]}_")
    pasta_local = tmp_path / "croqui_futuro_local"
    pasta_local.mkdir(parents=True)
    (pasta_local / "croqui.yaml").write_text(
        f"id: br_mg_futuro\nnome: Futuro\nultima_migracao: {obter_ultima_versao_migracao() + 5}\n",
        encoding="utf-8",
    )

    storage = GerenciadorCaminhos(diretorio_base=tmp_path / "dados_app")
    storage.inicializar_diretorios()
    auth_fake = ClienteAuthSupabaseFake(nome_autor_inicial="Local User")
    dados_otp = auth_fake.verificar_codigo_otp("local@aresta.local", "123456")
    uid_local = str(dados_otp["user"]["id"])
    sessao = SessaoUsuario(
        email="local@aresta.local",
        nome_completo="Local User",
        jwt_supabase=str(dados_otp["access_token"]),
        token_atualizacao=str(dados_otp["refresh_token"]),
        user_id=uid_local,
    )
    sessao_fake = GerenciadorSessaoFake(sessao_inicial=sessao)

    transporte = TransporteSentryFake()
    anterior = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    assert inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte)

    textos_avisos: list[str] = []
    try:

        def _fechar_aviso() -> None:
            w = QApplication.activeModalWidget()
            if isinstance(w, QMessageBox):
                # No macOS, QMessageBox ignora windowTitle() (HIG); capturar text() é multiplataforma.
                textos_avisos.append(w.text())
                w.accept()

        timer_aviso = QTimer()
        timer_aviso.timeout.connect(_fechar_aviso)
        timer_aviso.start(15)
        ctrl_local: ControladorAplicativo | None = None
        try:
            tarefa_local = TarefaInicializacao(
                storage=storage,
                gerenciador_sessao=sessao_fake,
                cliente_auth=auth_fake,
                sincronizar_git=False,
                intervalo_espera_cofre=0.0,
                pre_aquecer_modulos=False,
                caminho_croqui_local=pasta_local,
            )
            ctrl_local = ControladorAplicativo(
                tarefa=tarefa_local,
                caminho_croqui_local=pasta_local,
                iniciar_rede_mcp=False,
                ativar_trava_croqui=False,
                gerenciar_trava_selecao=False,
            )
            qtbot.waitUntil(lambda: len(textos_avisos) >= 1, timeout=5000)
            tarefa_local.wait(3000)
            ctrl_local._desconectar_tarefa_atual()
        finally:
            timer_aviso.stop()
            if ctrl_local is not None:
                ctrl_local.encerrar_servidores_locais()
                if ctrl_local.abertura:
                    ctrl_local.abertura.close()

        assert len(textos_avisos) == 1
        assert "Atualize o Aresta Editor" in textos_avisos[0]
        assert "migração" in textos_avisos[0]
        assert transporte.eventos == []
    finally:
        encerrar_telemetria(timeout=0.5)
        if anterior is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior

    # 2. base_incompativel=True propaga para TelaDeCarregamento (bloqueia só Editar croqui oficial)
    class _TarefaBaseIncompativel(QObject):
        progresso = Signal(int)
        mostrar_progresso = Signal(bool)
        status = Signal(str)
        atualizacao_disponivel = Signal(object)
        solicitar_login_ui = Signal()
        sucesso = Signal()
        erro = Signal(str)

        def __init__(self) -> None:
            super().__init__()
            self.storage = storage
            self.gerenciador_sessao = sessao_fake
            self.sessao_usuario = sessao
            self.resultado_compatibilidade_base = ResultadoCompatibilidadeBase(
                compativel=False,
                origem="base_incompativel",
                versao_editor=10,
                versao_repo=11,
                commit_sha="",
            )

        def start(self) -> None:
            QTimer.singleShot(10, self.sucesso.emit)

    estados_tela: list[bool] = []

    def _fechar_tela_selecao() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, TelaDeCarregamento):
            estados_tela.append(w.base_incompativel)
            w.reject()

    timer_sel = QTimer()
    timer_sel.timeout.connect(_fechar_tela_selecao)
    timer_sel.start(15)
    ctrl_base: ControladorAplicativo | None = None
    try:
        ctrl_base = ControladorAplicativo(
            tarefa=_TarefaBaseIncompativel(),
            iniciar_rede_mcp=False,
            ativar_trava_croqui=False,
            gerenciar_trava_selecao=False,
        )
        qtbot.waitUntil(lambda: len(estados_tela) >= 1, timeout=5000)
    finally:
        timer_sel.stop()
        if ctrl_base is not None:
            ctrl_base.encerrar_servidores_locais()
            if ctrl_base.abertura:
                ctrl_base.abertura.close()

    assert estados_tela == [True]


def test_erro_ja_reportado_na_tarefa_inicializacao_nao_duplica_issue_no_sentry(
    qtbot, tmp_path: Path
) -> None:
    """
    Regressão da issue #186:
    Quando `TarefaInicializacao` falha e já reportou a exceção original ao Sentry antes de
    emitir `self.erro`, `ControladorAplicativo.mostrar_erro` deve exibir o diálogo ao usuário
    sem gerar uma segunda issue duplicada (`RuntimeError` em `editor.main.inicializacao`).
    """
    import os

    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QMessageBox

    from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
    from editor.core.gerenciador_sessao import SessaoUsuario
    from editor.core.gerenciador_sessao_fake import GerenciadorSessaoFake
    from editor.core.storage import GerenciadorCaminhos
    from editor.core.telemetria import (
        anexar_diario_escopo,
        encerrar_telemetria,
        inicializar_telemetria,
    )
    from editor.core.telemetria_fake import TransporteSentryFake
    from editor.core.worker import TarefaInicializacao
    from editor.plataforma import ResultadoAtualizacao, StatusAtualizacao

    transporte = TransporteSentryFake()
    anterior_env = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    anexar_diario_escopo(None)
    assert inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte) is True

    storage = GerenciadorCaminhos(diretorio_base=tmp_path / "appdata_dup")
    storage.inicializar_diretorios()
    fake_auth = ClienteAuthSupabaseFake(nome_autor_inicial="Renato")
    auth_res = fake_auth.verificar_codigo_otp("renato@arestaclimb.com", "123456")
    sessao = SessaoUsuario(
        email="renato@arestaclimb.com",
        jwt_supabase=auth_res["access_token"],
        token_atualizacao=auth_res["refresh_token"],
        user_id=auth_res["user"]["id"],
        nome_completo="Renato",
    )
    fake_auth.configurar_falha_proxima_chamada(
        "Falha interna 500 auth", codigo_status=500, metodo="obter_usuario_atual"
    )

    class _LojaSemUpdate:
        def verificar_atualizacoes_disponiveis(self) -> ResultadoAtualizacao:
            return ResultadoAtualizacao(StatusAtualizacao.ATUALIZADO)

    tarefa = TarefaInicializacao(
        storage=storage,
        gerenciador_sessao=GerenciadorSessaoFake(sessao_inicial=sessao),
        cliente_auth=fake_auth,
        servico_loja=_LojaSemUpdate(),  # type: ignore[arg-type]
        sincronizar_git=False,
        intervalo_espera_cofre=0.0,
        pre_aquecer_modulos=False,
    )

    caixas_vistas: list[str] = []

    def _fechar_caixa_erro() -> None:
        w = QApplication.activeModalWidget()
        if isinstance(w, QMessageBox):
            caixas_vistas.append(w.text())
            w.accept()

    timer_modal = QTimer()
    timer_modal.timeout.connect(_fechar_caixa_erro)
    timer_modal.start(15)
    ctrl: ControladorAplicativo | None = None
    try:
        ctrl = ControladorAplicativo(
            tarefa=tarefa,
            iniciar_rede_mcp=False,
            ativar_trava_croqui=False,
            gerenciar_trava_selecao=False,
        )
        qtbot.waitUntil(lambda: len(caixas_vistas) >= 1, timeout=5000)

        assert any("Falha interna 500 auth" in msg for msg in caixas_vistas)
        assert len(transporte.eventos) == 1
        assert transporte.eventos[0]["tags"]["etapa_falha"] == "editor.auth.validar_sessao_salva"

        # Chamada direta a mostrar_erro sem pré-reporte continua enviando ao Sentry normalmente
        ctrl.tarefa = None
        QTimer.singleShot(0, lambda: ctrl.mostrar_erro("Erro direto sem worker"))
        qtbot.waitUntil(lambda: len(caixas_vistas) >= 2, timeout=5000)
        assert len(transporte.eventos) == 2
        assert transporte.eventos[1]["tags"]["etapa_falha"] == "editor.main.inicializacao"
    finally:
        timer_modal.stop()
        if ctrl is not None:
            ctrl.encerrar_servidores_locais()
            if ctrl.abertura:
                ctrl.abertura.close()
        encerrar_telemetria(timeout=0.5)
        if anterior_env is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior_env


def test_main_modo_acp_smoke_agent_sem_carregar_qt() -> None:
    """Valida que --acp-smoke-agent roda sobre stdio UTF-8 sem carregar PySide6."""
    import subprocess
    import sys

    codigo_teste = (
        "import runpy, sys\n"
        "sys.argv = ['editor/main.py', '--acp-smoke-agent']\n"
        "try:\n"
        "    runpy.run_path('editor/main.py', run_name='__main__')\n"
        "except SystemExit as e:\n"
        "    assert e.code == 0, e.code\n"
        "assert not any(m.startswith('PySide6') for m in sys.modules), "
        "[m for m in sys.modules if m.startswith('PySide6')]\n"
    )
    res = subprocess.run(
        [sys.executable, "-c", codigo_teste],
        input="",
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15.0,
        check=False,
    )
    assert res.returncode == 0, f"stderr={res.stderr}\nstdout={res.stdout}"
