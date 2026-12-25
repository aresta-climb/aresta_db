# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import logging
import os
import sys
import threading
from pathlib import Path
from typing import Any

import pytest
import sentry_sdk as sdk_real

import editor.core.telemetria as telemetria_mod
from editor.core.registro_log import obter_logger
from editor.core.telemetria import (
    anexar_diario_escopo,
    ativar_sessao_sentry_robo_caotico,
    capturar_crash_robo_caotico,
    capturar_excecao,
    capturar_falha_submissao,
    configurar_tratamento_excecoes_globais,
    encerrar_telemetria,
    escopo_isolado_semente_sentry,
    escopo_silencioso_ddmin_sentry,
    inicializar_telemetria,
    limpar_caminhos_extras_sanitizacao,
    registrar_breadcrumb_comando,
    registrar_breadcrumb_submissao,
    registrar_caminho_repo_local,
    registrar_contexto_croqui,
    registrar_falha_externa,
    reportar_erro,
    resolver_ambiente_telemetria,
    sanitizar_evento_sentry,
    sanitizar_metrica_sentry,
    sanitizar_texto_caminhos,
)
from editor.core.telemetria_fake import TransporteSentryFake


class _CapturadorLog(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.registros: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.registros.append(record)


@pytest.fixture
def sessao_sentry_fake() -> Any:
    transporte = TransporteSentryFake()
    anterior_desativar = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    anterior_ambiente = os.environ.pop("ARESTA_SENTRY_AMBIENTE", None)
    hook_sys_orig = sys.excepthook
    hook_thread_orig = threading.excepthook
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    anexar_diario_escopo(None)
    assert (
        inicializar_telemetria(
            dsn="https://public@example.com/1",
            transporte=transporte,
        )
        is True
    )
    try:
        yield transporte
    finally:
        encerrar_telemetria(timeout=0.5)
        anexar_diario_escopo(None)
        sys.excepthook = hook_sys_orig
        threading.excepthook = hook_thread_orig
        if anterior_desativar is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior_desativar
        if anterior_ambiente is not None:
            os.environ["ARESTA_SENTRY_AMBIENTE"] = anterior_ambiente


def test_sanitizar_texto_caminhos() -> None:
    user_dir = str(Path.home())
    appdata_dir = os.environ.get("APPDATA", user_dir)

    texto_com_caminho = f"Erro no arquivo {appdata_dir}\\aresta\\croqui.yaml linha 42"
    sanitizado = sanitizar_texto_caminhos(texto_com_caminho)

    assert appdata_dir not in sanitizado
    assert "%appdata%" in sanitizado or "%userprofile%" in sanitizado


def test_sanitizar_texto_caminhos_barras_duplas_escapadas() -> None:
    user_dir = str(Path.home())
    localappdata_dir = os.environ.get("LOCALAPPDATA", user_dir)
    appdata_dir = os.environ.get("APPDATA", user_dir)

    localappdata_escapado = localappdata_dir.replace("\\", "\\\\")
    appdata_escapado = appdata_dir.replace("\\", "\\\\")

    texto_repr = (
        f"[('{localappdata_escapado}\\\\Packages\\\\App\\\\imagem.webp', "
        f"'{appdata_escapado}\\\\Editor Aresta\\\\croquis\\\\compilado\\\\imagem.webp')]"
    )

    sanitizado = sanitizar_texto_caminhos(texto_repr)

    assert localappdata_escapado not in sanitizado
    assert appdata_escapado not in sanitizado
    assert "%localappdata%" in sanitizado or "%userprofile%" in sanitizado
    assert "%appdata%" in sanitizado or "%userprofile%" in sanitizado


def test_sanitizar_tokens_github_e_jwt() -> None:
    texto = (
        "Falha com ghp_1234567890abcdefghijklmnop e gho_AbCdEfGhIjKlMnOpQrSt "
        "e github_pat_11AA22BB_33CC44DD e Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.assinatura_xyz"
    )
    sanitizado = sanitizar_texto_caminhos(texto)
    assert "ghp_" not in sanitizado
    assert "gho_" not in sanitizado
    assert "github_pat_" not in sanitizado
    assert "eyJhbGciOiJIUzI1NiJ9" not in sanitizado
    assert sanitizado.count("[TOKEN_OCULTADO]") == 4


def test_sanitizar_caminho_repo_local() -> None:
    limpar_caminhos_extras_sanitizacao()
    repo_ficticio = r"D:\Projetos\EmpresaX\aresta_db"
    registrar_caminho_repo_local(repo_ficticio)

    texto = r"Carregando database em D:\Projetos\EmpresaX\aresta_db\database\croqui_mg\croqui.yaml"
    sanitizado = sanitizar_texto_caminhos(texto)

    assert "D:\\Projetos\\EmpresaX" not in sanitizado
    assert r"<aresta_db>\database\croqui_mg\croqui.yaml" in sanitizado
    limpar_caminhos_extras_sanitizacao()


def test_sanitizar_evento_e_metrica_sentry() -> None:
    user_dir = str(Path.home())
    evento = {
        "message": f"Falha ao carregar {user_dir}\\aresta\\db com ghp_secret1234567890",
        "exception": {
            "values": [
                {
                    "value": f"Arquivo não encontrado: {user_dir}\\aresta\\arquivo.png",
                    "stacktrace": {"frames": [{"filename": f"{user_dir}\\Devel\\aresta\\main.py"}]},
                }
            ]
        },
        "breadcrumbs": {"values": [{"message": f"Abrindo {user_dir}\\croqui"}]},
    }

    evento_limpo = sanitizar_evento_sentry(evento, hint={})
    assert user_dir not in evento_limpo["message"]
    assert "ghp_secret1234567890" not in evento_limpo["message"]
    assert "[TOKEN_OCULTADO]" in evento_limpo["message"]
    assert user_dir not in evento_limpo["exception"]["values"][0]["value"]
    assert (
        user_dir
        not in evento_limpo["exception"]["values"][0]["stacktrace"]["frames"][0]["filename"]
    )
    assert user_dir not in evento_limpo["breadcrumbs"]["values"][0]["message"]

    metrica = {
        "name": "editor.falha_externa",
        "attributes": {"detalhe": f"Erro em {user_dir}\\arq.webp token gho_abcdef123456"},
    }
    metrica_limpa = sanitizar_metrica_sentry(metrica, hint={})
    assert user_dir not in metrica_limpa["attributes"]["detalhe"]
    assert "[TOKEN_OCULTADO]" in metrica_limpa["attributes"]["detalhe"]


def test_inicializar_telemetria(sessao_sentry_fake: TransporteSentryFake) -> None:
    _ = sessao_sentry_fake
    cliente = sdk_real.get_client()
    assert cliente.is_active() is True
    assert cliente.options["before_send"] == sanitizar_evento_sentry
    assert cliente.options["before_send_metric"] == sanitizar_metrica_sentry
    assert cliente.options["auto_enabling_integrations"] is False
    assert cliente.options["environment"] == "development"


def test_inicializar_telemetria_desativada_por_variavel_ambiente() -> None:
    anterior_desativar = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "1"
    try:
        sucesso = inicializar_telemetria(dsn="https://public@example.com/1")
        assert sucesso is False
    finally:
        if anterior_desativar is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior_desativar


def test_logging_integration_anexa_diario_automaticamente_sem_duplicar(
    sessao_sentry_fake: TransporteSentryFake, tmp_path: Path
) -> None:
    from editor.core.diario import GerenciadorDiario

    diario = GerenciadorDiario(tmp_path)
    diario.caminho_pendente.write_bytes(b"dados_pendente_real")
    diario.caminho_salvo.write_bytes(b"dados_salvo_real")
    anexar_diario_escopo(diario)

    log = obter_logger("teste_logging_diario")
    log.info("Acao informativa gera apenas breadcrumb")
    log.warning("Aviso operacional gera apenas breadcrumb")
    assert len(sessao_sentry_fake.eventos) == 0

    log.error("Anomalia real capturada via logger.error")

    assert len(sessao_sentry_fake.eventos) == 1
    evento = sessao_sentry_fake.eventos[0]
    assert evento["level"] == "error"
    nomes_anexos = [nome for nome, _ in sessao_sentry_fake.anexos_por_evento[0]]
    assert nomes_anexos.count("diario_pendente.bin") == 1
    assert nomes_anexos.count("diario_salvo.bin") == 1


def test_capturar_excecao_isola_escopo_e_nao_bloqueia_com_flush_por_padrao(
    sessao_sentry_fake: TransporteSentryFake,
) -> None:
    registrar_contexto_croqui(id_croqui="croqui_padrao", commit_base_sha="sha123")

    ev_fatal = capturar_excecao(
        RuntimeError("falha fatal de boot"),
        etapa="boot",
        nivel_severidade="fatal",
        aguardar_envio=True,
    )
    assert ev_fatal is not None
    assert sessao_sentry_fake.chamadas_flush == 1

    ev_recuperavel = capturar_excecao(
        ValueError("falha recuperavel na UI"),
        etapa="editor_imagens",
        contexto_extra={"caminho": f"{Path.home()}\\foto.webp"},
    )
    assert ev_recuperavel is not None
    # Envio assíncrono não chama flush síncrono
    assert sessao_sentry_fake.chamadas_flush == 1

    assert len(sessao_sentry_fake.eventos) == 2
    e1, e2 = sessao_sentry_fake.eventos
    assert e1["level"] == "fatal"
    assert e1["tags"]["etapa_falha"] == "boot"
    assert e2["level"] == "error"
    assert e2["tags"]["etapa_falha"] == "editor_imagens"
    assert e2["tags"]["id_croqui"] == "croqui_padrao"
    assert str(Path.home()) not in str(e2["contexts"]["detalhes_erro"]["caminho"])


def test_reportar_erro_interno_gera_um_unico_evento_e_loga_no_terminal(
    sessao_sentry_fake: TransporteSentryFake, tmp_path: Path
) -> None:
    from editor.core.diario import GerenciadorDiario

    diario = GerenciadorDiario(tmp_path)
    diario.caminho_pendente.write_bytes(b"cmd_bin")
    anexar_diario_escopo(diario)

    capturador = _CapturadorLog()
    logger_raiz = obter_logger()
    logger_raiz.addHandler(capturador)
    try:
        ev_id = reportar_erro(
            FileNotFoundError("imagens/ausente.webp"),
            etapa="editor_imagens_carregar",
            mensagem="Falha ao carregar imagem no editor",
            contexto_extra={"arquivo": f"{Path.home()}\\imagens\\ausente.webp"},
        )
    finally:
        logger_raiz.removeHandler(capturador)

    assert ev_id is not None
    assert sessao_sentry_fake.chamadas_flush == 0
    # Exatamente 1 evento no Sentry (sem duplicação com LoggingIntegration)
    assert len(sessao_sentry_fake.eventos) == 1
    evento = sessao_sentry_fake.eventos[0]
    assert evento["tags"]["etapa_falha"] == "editor_imagens_carregar"
    assert evento["level"] == "error"
    nomes_anexos = [nome for nome, _ in sessao_sentry_fake.anexos_por_evento[0]]
    assert "diario_pendente.bin" in nomes_anexos

    # Log local emitido em nível ERROR (visível no terminal e interceptável pelo Robô Caótico)
    erros_log = [r for r in capturador.registros if r.levelno == logging.ERROR]
    assert len(erros_log) == 1
    assert "Falha ao carregar imagem no editor" in erros_log[0].getMessage()


def test_reportar_erro_externo_e_registrar_falha_externa_viram_metricas_sem_issue(
    sessao_sentry_fake: TransporteSentryFake,
) -> None:
    capturador = _CapturadorLog()
    logger_raiz = obter_logger()
    logger_raiz.addHandler(capturador)
    try:
        ev_rede = reportar_erro(
            TimeoutError("Connection timed out"),
            etapa="sync_overpass",
            mensagem="Timeout no Overpass",
        )
        registrar_falha_externa(
            etapa="satelite_tiles",
            categoria="http_transitorio",
            erro=RuntimeError(f"HTTP 503 em {Path.home()}\\cache"),
            contexto={"codigo_http": 503},
        )
        sdk_real.flush(timeout=1.0)
    finally:
        logger_raiz.removeHandler(capturador)

    assert ev_rede is None
    assert sessao_sentry_fake.eventos == []
    assert len(sessao_sentry_fake.metricas) == 2

    m1, m2 = sessao_sentry_fake.metricas
    assert m1["name"] == "editor.falha_externa"
    assert m1["attributes"]["etapa"]["value"] == "sync_overpass"
    assert m1["attributes"]["categoria"]["value"] == "timeout"

    assert m2["name"] == "editor.falha_externa"
    assert m2["attributes"]["etapa"]["value"] == "satelite_tiles"
    assert m2["attributes"]["categoria"]["value"] == "http_transitorio"

    avisos = [r for r in capturador.registros if r.levelno == logging.WARNING]
    assert len(avisos) == 2


def test_capturar_falha_submissao_separa_rede_como_metrica_e_falhas_internas_como_evento(
    sessao_sentry_fake: TransporteSentryFake, tmp_path: Path
) -> None:
    from editor.core.diario import GerenciadorDiario

    diario = GerenciadorDiario(tmp_path)
    diario.caminho_pendente.write_bytes(b"123")
    anexar_diario_escopo(diario)

    ev_proxy = capturar_falha_submissao(
        erro=RuntimeError("Erro 500 no git proxy"),
        id_croqui="setor_norte",
        etapa="push_proxy",
        categoria="git_proxy",
        contexto_extra={"url": f"https://proxy.local/{Path.home()}/repo"},
    )
    assert ev_proxy is not None

    ev_rede = capturar_falha_submissao(
        erro=ConnectionError("DNS Timeout"),
        id_croqui="setor_norte",
        etapa="conexao_remota",
        categoria="rede",
    )
    sdk_real.flush(timeout=1.0)

    assert ev_rede is None
    assert len(sessao_sentry_fake.eventos) == 1
    ev = sessao_sentry_fake.eventos[0]
    assert ev["tags"]["tipo_evento"] == "falha_publicacao_pr"
    assert ev["tags"]["categoria_erro"] == "git_proxy"
    assert ev["tags"]["nivel_severidade"] == "fatal"
    assert ev["level"] == "fatal"
    assert str(Path.home()) not in str(ev["contexts"]["detalhes_submissao"]["url"])
    assert any(n == "diario_pendente.bin" for n, _ in sessao_sentry_fake.anexos_por_evento[0])

    assert len(sessao_sentry_fake.metricas) == 1
    assert sessao_sentry_fake.metricas[0]["attributes"]["categoria"]["value"] == "rede"


def test_excecao_global_anexa_diario_e_faz_flush(
    sessao_sentry_fake: TransporteSentryFake, tmp_path: Path
) -> None:
    from aresta_api.proto.generated import croqui_pb2
    from editor.controllers.croqui_controller import CroquiController
    from editor.core.diario import GerenciadorDiario
    from editor.core.historico import GerenciadorHistorico
    from editor.models.croqui_model import CroquiModel

    croqui_proto = croqui_pb2.Croqui(id="teste_e2e_sentry", nome="Croqui Original")
    model = CroquiModel(croqui_proto)
    diario = GerenciadorDiario(tmp_path)
    historico = GerenciadorHistorico()
    historico.definir_gerenciador_diario(diario)
    controller = CroquiController(model, historico)

    controller.alterar_primitivo(croqui_proto, "nome", "Croqui Original", "Nome Alterado")
    controller.adicionar_repeated(croqui_proto, "creditos", 0, "Autor Teste")

    chamadas_orig: list[tuple[Any, ...]] = []
    sys.excepthook = lambda t, v, tb: chamadas_orig.append((t, v, tb))
    configurar_tratamento_excecoes_globais()

    try:
        raise RuntimeError("Falha inesperada global no editor")
    except RuntimeError:
        exc_info = sys.exc_info()
        sys.excepthook(*exc_info)

    assert len(chamadas_orig) == 1
    assert sessao_sentry_fake.chamadas_flush >= 1
    assert len(sessao_sentry_fake.eventos) == 1
    ev = sessao_sentry_fake.eventos[0]
    assert len(ev["contexts"]["historico_comandos"]["comandos"]) == 2
    assert any(n == "diario_pendente.bin" for n, _ in sessao_sentry_fake.anexos_por_evento[0])

    # Exercita também threading.excepthook
    chamadas_thread: list[Any] = []
    threading.excepthook = chamadas_thread.append
    configurar_tratamento_excecoes_globais()

    class _ArgsThread:
        def __init__(self, exc: BaseException) -> None:
            self.exc_type = type(exc)
            self.exc_value = exc
            self.exc_traceback = exc.__traceback__

    threading.excepthook(_ArgsThread(ValueError("Erro em thread secundaria")))  # type: ignore[arg-type]
    assert len(chamadas_thread) == 1
    assert len(sessao_sentry_fake.eventos) == 2


def test_registrar_breadcrumbs_comando_e_submissao(
    sessao_sentry_fake: TransporteSentryFake,
) -> None:
    class _CmdSimples:
        campo_nome = "nome"
        context_path = "setores_ou_grupos.0"

    registrar_breadcrumb_comando(_CmdSimples())
    registrar_breadcrumb_submissao(
        mensagem="Sincronizando arquivos",
        categoria="submissao_pr",
        dados={"caminho": f"{Path.home()}/db/croqui.yaml", "porcentagem": 40},
    )
    capturar_excecao(RuntimeError("disparo para inspecionar breadcrumbs"), etapa="teste_bc")

    bcs = sessao_sentry_fake.eventos[0]["breadcrumbs"]["values"]
    bc_cmd = [b for b in bcs if b.get("category") == "historico"]
    bc_sub = [b for b in bcs if b.get("category") == "submissao_pr"]
    assert bc_cmd and bc_cmd[-1]["data"]["campo"] == "nome"
    assert bc_sub and str(Path.home()) not in str(bc_sub[-1]["data"]["caminho"])


def test_funcoes_telemetria_sem_sentry_instalado() -> None:
    original_sentry = telemetria_mod.sentry_sdk
    try:
        telemetria_mod.sentry_sdk = None
        assert telemetria_mod.inicializar_telemetria(dsn="https://public@example.com/1") is False
        assert telemetria_mod.capturar_excecao(ValueError("teste")) is None
        assert (
            telemetria_mod.capturar_falha_submissao(
                erro=Exception("Erro"),
                id_croqui="bau",
                etapa="push",
                categoria="inesperado",
            )
            is None
        )
        assert (
            telemetria_mod.capturar_crash_robo_caotico(
                ValueError("teste"), {"seed": 42, "dataset": "toxico"}
            )
            is None
        )
        assert telemetria_mod.reportar_erro(RuntimeError("x"), etapa="sem_sdk") is None
        telemetria_mod.registrar_falha_externa(etapa="rede", categoria="timeout")
        telemetria_mod.encerrar_telemetria()
    finally:
        telemetria_mod.sentry_sdk = original_sentry


def test_capturar_crash_robo_caotico_anexa_receita_json_e_reabilita_telemetria(
    tmp_path: Path,
) -> None:
    import tests.bloqueador_rede as mod_rede

    transporte = TransporteSentryFake()
    anexar_diario_escopo(None)
    mod_rede.bloquear_acesso_externo()
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "1"
    caminho_sensivel = f"{Path.home()}\\croquis\\toxico.yaml"
    receita = {
        "seed": 4242,
        "dataset": "toxico",
        "passos_minimos": [{"acao": "digitar_fuzz", "valor_texto": caminho_sensivel}],
        "passos_originais": [{"acao": "digitar_fuzz", "valor_texto": caminho_sensivel}],
    }
    arquivo_json = tmp_path / "crash_seed_4242_runtimeerror.json"
    arquivo_json.write_text('{"seed": 4242}\n', encoding="utf-8")
    erro = RuntimeError("Crash descoberto pelo Robô Caótico")

    with ativar_sessao_sentry_robo_caotico(
        dsn="https://public@example.com/1", transporte=transporte
    ):
        event_id = capturar_crash_robo_caotico(
            erro=erro,
            receita_robo_caotico=receita,
            id_croqui="croqui_toxico",
            caminho_arquivo_json=arquivo_json,
        )

    assert event_id is not None
    assert len(transporte.eventos) == 1
    ev = transporte.eventos[0]
    assert ev["level"] == "fatal"
    assert ev["tags"]["nivel_severidade"] == "fatal"
    assert ev["tags"]["origem_crash"] == "robo_caotico"
    assert ev["tags"]["id_croqui"] == "croqui_toxico"
    assert ev["tags"]["etapa_falha"] == "robo_caotico"
    assert ev["contexts"]["receita_robo_caotico"]["seed"] == 4242
    assert (
        str(Path.home())
        not in ev["contexts"]["receita_robo_caotico"]["passos_minimos"][0]["valor_texto"]
    )
    assert transporte.chamadas_flush >= 1
    assert any(
        nome == "crash_seed_4242_runtimeerror.json" for nome, _ in transporte.anexos_por_evento[0]
    )
    assert os.environ.get("ARESTA_DESATIVAR_TELEMETRIA") == "1"
    assert mod_rede._bloqueio_ativo is True


def test_sessao_continua_robo_caotico_preserva_breadcrumbs_isola_ddmin_e_anexa_json(
    tmp_path: Path,
) -> None:
    transporte = TransporteSentryFake()

    class _CmdFalso:
        def __init__(self, campo: str, caminho: str) -> None:
            self.campo_nome = campo
            self.context_path = caminho

    class _DiarioFalso:
        def __init__(self, pasta: Path, etiqueta: str) -> None:
            self.etiqueta = etiqueta
            self.caminho_pendente = pasta / f"pend_{etiqueta}.bin"
            self.caminho_pendente.write_bytes(b"dados_diario")
            self.caminho_salvo = pasta / f"salv_{etiqueta}.bin"

        def exportar_diario_anonimizado(self, limite_comandos: int = 50) -> list[dict[str, str]]:
            _ = limite_comandos
            return [{"etiqueta": self.etiqueta}]

    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "1"
    with ativar_sessao_sentry_robo_caotico(
        dsn="https://public@example.com/1", transporte=transporte
    ):
        with escopo_isolado_semente_sentry(seed=777, dataset="toxico", escopo="completo"):
            diario_original = _DiarioFalso(tmp_path, "semente_777")
            anexar_diario_escopo(diario_original)
            registrar_breadcrumb_comando(_CmdFalso("nome", "croqui"))
            registrar_breadcrumb_comando(_CmdFalso("altura", "setores_ou_grupos.0"))

            capturar_excecao(RuntimeError("Erro intermediário em tempo real"))
            assert len(transporte.eventos) == 1

            with escopo_silencioso_ddmin_sentry():
                diario_ddmin = _DiarioFalso(tmp_path, "ddmin_temporario")
                anexar_diario_escopo(diario_ddmin)
                registrar_breadcrumb_comando(_CmdFalso("lixo_ddmin", "setores.99"))

            arquivo_json = tmp_path / "crash_seed_777_oserror.json"
            arquivo_json.write_text('{"seed": 777}\n', encoding="utf-8")

            try:
                raise OSError(22, "Invalid argument")
            except OSError as erro_real:
                capturar_crash_robo_caotico(
                    erro=erro_real,
                    receita_robo_caotico={"seed": 777, "dataset": "toxico"},
                    id_croqui="br_sp_caos_toxico",
                    caminho_arquivo_json=arquivo_json,
                )

    assert len(transporte.eventos) == 2
    evento = transporte.eventos[-1]
    mensagens_breadcrumbs = [b["message"] for b in evento["breadcrumbs"]["values"]]
    assert "_CmdFalso: nome" in mensagens_breadcrumbs
    assert "_CmdFalso: altura" in mensagens_breadcrumbs
    assert "_CmdFalso: lixo_ddmin" not in mensagens_breadcrumbs

    frames = evento["exception"]["values"][0]["stacktrace"]["frames"]
    assert len(frames) >= 1

    nomes_anexos = [nome for nome, _ in transporte.anexos_por_evento[-1]]
    assert "crash_seed_777_oserror.json" in nomes_anexos
    assert "diario_pendente.bin" in nomes_anexos
    assert evento["contexts"]["historico_comandos"]["comandos"] == [{"etiqueta": "semente_777"}]


def test_inicializar_telemetria_define_release_explicita_do_editor() -> None:
    from editor.core.version import VERSION

    transporte = TransporteSentryFake()
    with ativar_sessao_sentry_robo_caotico(
        dsn="https://public@example.com/1", transporte=transporte
    ):
        cliente = sdk_real.get_client()
        assert cliente.options.get("release") == f"aresta-editor@{VERSION}"
        capturar_excecao(ValueError("Teste release Sentry"))

    assert len(transporte.eventos) == 1
    assert transporte.eventos[0].get("release") == f"aresta-editor@{VERSION}"
    assert transporte.eventos[0].get("environment") == "robo_caotico"


def test_resolver_ambiente_telemetria_e_sobrescrita_por_variavel() -> None:
    anterior_desativar = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    anterior_ambiente = os.environ.pop("ARESTA_SENTRY_AMBIENTE", None)
    try:
        assert (
            resolver_ambiente_telemetria(congelado=False, sessao_robo_caotico=False)
            == "development"
        )
        assert (
            resolver_ambiente_telemetria(
                congelado=True, sessao_robo_caotico=False, canal="producao"
            )
            == "production"
        )
        assert (
            resolver_ambiente_telemetria(congelado=True, sessao_robo_caotico=False, canal="beta")
            == "beta"
        )
        assert (
            resolver_ambiente_telemetria(congelado=False, sessao_robo_caotico=False, canal="beta")
            == "development"
        )
        assert (
            resolver_ambiente_telemetria(congelado=True, sessao_robo_caotico=True) == "robo_caotico"
        )
        assert (
            resolver_ambiente_telemetria(
                ambiente_explicito="smoke_ci",
                congelado=True,
                sessao_robo_caotico=False,
                canal="beta",
            )
            == "smoke_ci"
        )

        os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
        transporte = TransporteSentryFake()
        try:
            assert (
                inicializar_telemetria(
                    dsn="https://public@example.com/1",
                    ambiente="smoke_ci",
                    canal="beta",
                    transporte=transporte,
                )
                is True
            )
            capturar_excecao(RuntimeError("Falha simulada no canal Beta / Smoke CI"))
            assert len(transporte.eventos) == 1
            assert transporte.eventos[0]["environment"] == "smoke_ci"
            assert transporte.eventos[0]["tags"]["canal"] == "beta"
        finally:
            encerrar_telemetria(timeout=0.5)

        os.environ["ARESTA_SENTRY_AMBIENTE"] = "homologacao"
        try:
            assert (
                inicializar_telemetria(
                    dsn="https://public@example.com/1",
                    transporte=TransporteSentryFake(),
                )
                is True
            )
            assert sdk_real.get_client().options["environment"] == "homologacao"
        finally:
            encerrar_telemetria(timeout=0.5)
    finally:
        if anterior_desativar is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior_desativar
        if anterior_ambiente is not None:
            os.environ["ARESTA_SENTRY_AMBIENTE"] = anterior_ambiente


def test_sanitizar_texto_caminhos_oculta_tokens_oauth_bearer_e_api_keys() -> None:
    texto = (
        "oauth=ya29.a0AfH6SMBxSecretToken12345 "
        "auth=Bearer secreto_bearer_token_98765 "
        "openai=sk-proj-1234567890abcdef123456 "
        "google=AIzaSyDaGmWKa4JsXZ-HjGw7ISLn_3namBGqe"
    )

    sanitizado = sanitizar_texto_caminhos(texto)

    assert "ya29." not in sanitizado
    assert "secreto_bearer_token_98765" not in sanitizado
    assert "sk-proj-1234567890abcdef123456" not in sanitizado
    assert "AIzaSyDaGmWKa4JsXZ" not in sanitizado
    assert sanitizado.count("[TOKEN_OCULTADO]") == 4


def test_reportar_erro_acp_forca_interna_editor_para_handshake_e_timeout_sem_vazar_f_locals() -> (
    None
):
    import json

    from editor.core.telemetria import ErroAcpSanitizado, reportar_erro_acp

    anterior_desativar = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    transporte = TransporteSentryFake()

    def _disparar_falha_com_segredo_local() -> BaseException:
        prompt_privado = "SEGREDO_CONVERSA_NAO_PODE_VAZAR"
        _ = prompt_privado
        try:
            raise TimeoutError("ACP handshake timeout com prompt SEGREDO_CONVERSA_NAO_PODE_VAZAR")
        except TimeoutError as exc:
            return exc

    try:
        assert inicializar_telemetria(
            dsn="https://public@example.com/1",
            ambiente="development",
            transporte=transporte,
        )
        erro_real = _disparar_falha_com_segredo_local()
        event_id = reportar_erro_acp(
            erro_real,
            etapa="acp.handshake",
            agente_id="antigravity-acp",
            codigo_saida=137,
            categoria_falha="handshake",
            id_croqui="pedra_da_gavea",
            contexto_extra={
                "prompt": "TEXTO_PROIBIDO_PROMPT",
                "resposta": "TEXTO_PROIBIDO_RESPOSTA",
                "stderr_bruto": "ya29.segredo_total",
                "transporte": "http",
                "tentativa": 1,
                "objeto_ignorado": {"nested": "nao_entra"},
            },
        )
        assert event_id is not None
        assert len(transporte.eventos) == 1
        evento = transporte.eventos[0]
        serializado = json.dumps(evento, ensure_ascii=False)
        assert "SEGREDO_CONVERSA_NAO_PODE_VAZAR" not in serializado
        assert "TEXTO_PROIBIDO_PROMPT" not in serializado
        assert "TEXTO_PROIBIDO_RESPOSTA" not in serializado
        assert "ya29.segredo_total" not in serializado
        assert "ErroAcpSanitizado" in serializado
        assert evento["tags"]["etapa_falha"] == "acp.handshake"
        assert evento["tags"]["id_croqui"] == "pedra_da_gavea"
        detalhes = evento["contexts"]["detalhes_erro"]
        assert detalhes["agente_id"] == "antigravity-acp"
        assert detalhes["codigo_saida"] == 137
        assert detalhes["categoria_falha"] == "handshake"
        assert detalhes["transporte"] == "http"
        assert detalhes["tentativa"] == 1
        assert "objeto_ignorado" not in detalhes
        pilha = detalhes["pilha_sanitizada"]
        assert isinstance(pilha, list) and len(pilha) >= 1
        assert any(
            "editor/core/telemetria_test.py:" in frame
            and "em _disparar_falha_com_segredo_local" in frame
            for frame in pilha
        )
        assert all("C:\\" not in frame and "/home/" not in frame for frame in pilha)
        assert isinstance(ErroAcpSanitizado("x"), RuntimeError)
    finally:
        encerrar_telemetria(timeout=0.5)
        if anterior_desativar is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior_desativar


def test_reportar_erro_acp_sanitiza_frame_externo_para_basename_sem_diretorio_pessoal() -> None:
    import json

    from editor.core.telemetria import reportar_erro_acp

    anterior_desativar = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    transporte = TransporteSentryFake()
    erro_externo: BaseException | None = None
    try:
        exec(
            compile(
                "def fn_externa():\n    raise TypeError('falha externa')\nfn_externa()\n",
                r"C:\Users\escalador_privado\Desktop\script_externo.py",
                "exec",
            ),
            {},
        )
    except TypeError as exc:
        erro_externo = exc

    assert erro_externo is not None
    try:
        assert inicializar_telemetria(
            dsn="https://public@example.com/1",
            ambiente="development",
            transporte=transporte,
        )
        reportar_erro_acp(
            erro_externo,
            etapa="acp.handshake",
            agente_id="antigravity-acp",
            categoria_falha="handshake",
        )
        assert len(transporte.eventos) == 1
        evento = transporte.eventos[0]
        serializado = json.dumps(evento, ensure_ascii=False)
        assert "escalador_privado" not in serializado
        pilha = evento["contexts"]["detalhes_erro"]["pilha_sanitizada"]
        assert any(frame == "script_externo.py:2 em fn_externa" for frame in pilha)
    finally:
        encerrar_telemetria(timeout=0.5)
        if anterior_desativar is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior_desativar


def test_reportar_erro_acp_falha_rede_registry_classifica_como_externa_ambiental() -> None:
    from editor.core.telemetria import reportar_erro_acp

    anterior_desativar = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    transporte = TransporteSentryFake()
    try:
        assert inicializar_telemetria(
            dsn="https://public@example.com/1",
            ambiente="development",
            transporte=transporte,
        )
        event_id = reportar_erro_acp(
            "Falha de rede no Registry",
            etapa="acp.registry",
            agente_id="antigravity-acp",
            categoria_falha="rede_registry",
            falha_rede_registry=True,
        )
        assert event_id is None
        assert transporte.eventos == []
    finally:
        encerrar_telemetria(timeout=0.5)
        if anterior_desativar is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior_desativar


def _listar_threads_sentry_ativas() -> list[threading.Thread]:
    """Retorna threads vivas de monitoramento ou batcher criadas pelo Sentry SDK."""
    ativas: list[threading.Thread] = []
    for thread in threading.enumerate():
        if thread is threading.main_thread() or not thread.is_alive():
            continue
        alvo = repr(getattr(thread, "_target", ""))
        if (
            thread.name == "sentry.monitor"
            or "Batcher._flush_loop" in alvo
            or "Monitor._ensure_running" in alvo
        ):
            ativas.append(thread)
    return ativas


def test_encerrar_telemetria_desinstala_cliente_e_evita_threads_zumbis_em_metricas_tardias() -> (
    None
):
    anterior_desativar = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    transporte = TransporteSentryFake()
    try:
        assert (
            inicializar_telemetria(
                dsn="https://public@example.com/1",
                transporte=transporte,
            )
            is True
        )
        # Com transporte injetado em memória, o monitor periódico de backpressure HTTP não deve ser criado
        assert _listar_threads_sentry_ativas() == []

        encerrar_telemetria(timeout=0.5)
        assert sdk_real.get_client().is_active() is False

        # Chamada tardia de métrica (como em testes subsequentes com telemetria desligada)
        # não pode reativar Batcher._flush_loop sobre cliente fechado
        os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "1"
        registrar_falha_externa(
            etapa="satelite",
            categoria="timeout",
            mensagem="Falha externa após encerrar telemetria",
        )
        assert _listar_threads_sentry_ativas() == []
    finally:
        encerrar_telemetria(timeout=0.5)
        if anterior_desativar is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior_desativar


def test_encerrar_telemetria_encerra_thread_batcher_reinicializacao_e_restaura_excepthooks() -> (
    None
):
    anterior_desativar = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    hook_sys_antes = sys.excepthook
    hook_thread_antes = threading.excepthook
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    try:
        transporte_1 = TransporteSentryFake()
        assert inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte_1)
        registrar_falha_externa(etapa="rede", categoria="timeout", mensagem="Primeira metrica")
        assert len(_listar_threads_sentry_ativas()) == 1

        # Reinicializar sem encerrar explicitamente deve fechar e finalizar a thread da 1ª sessão
        transporte_2 = TransporteSentryFake()
        assert inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte_2)
        assert _listar_threads_sentry_ativas() == []

        # Chamada repetida de configurar_tratamento_excecoes_globais deve ser idempotente
        hook_sys_instalado = sys.excepthook
        hook_thread_instalado = threading.excepthook
        configurar_tratamento_excecoes_globais()
        assert sys.excepthook is hook_sys_instalado
        assert threading.excepthook is hook_thread_instalado

        registrar_falha_externa(etapa="rede", categoria="http_503", mensagem="Segunda metrica")
        assert len(_listar_threads_sentry_ativas()) == 1

        encerrar_telemetria(timeout=0.5)
        assert _listar_threads_sentry_ativas() == []
        assert sys.excepthook is hook_sys_antes
        assert threading.excepthook is hook_thread_antes
    finally:
        encerrar_telemetria(timeout=0.5)
        sys.excepthook = hook_sys_antes
        threading.excepthook = hook_thread_antes
        if anterior_desativar is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior_desativar
