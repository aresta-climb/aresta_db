# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import logging
import os
from pathlib import Path
from typing import Any

import pytest
import sentry_sdk
from PySide6.QtWidgets import QMessageBox

from editor.core.registro_log import obter_logger
from editor.core.telemetria import (
    anexar_diario_escopo,
    encerrar_telemetria,
    inicializar_telemetria,
)
from editor.core.telemetria_fake import TransporteSentryFake
from editor.views.dialogos_mensagem import (
    confirmar_acao,
    criar_caixa_mensagem_detalhada,
    exibir_aviso,
    exibir_erro,
    exibir_informacao,
)


class _CapturadorLogUI(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.registros: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.registros.append(record)


@pytest.fixture
def transporte_sentry() -> Any:
    transporte = TransporteSentryFake()
    anterior = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    anexar_diario_escopo(None)
    assert inicializar_telemetria(dsn="https://public@example.com/1", transporte=transporte) is True
    try:
        yield transporte
    finally:
        encerrar_telemetria(timeout=0.5)
        if anterior is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior


def test_exibir_erro_interno_reporta_sentry_loga_e_aciona_executor(
    transporte_sentry: TransporteSentryFake,
) -> None:
    chamadas_ui: list[tuple[str, str]] = []

    def _executor(pai: Any, titulo: str, mensagem: str) -> int:
        _ = pai
        chamadas_ui.append((titulo, mensagem))
        return int(QMessageBox.StandardButton.Ok)

    capturador = _CapturadorLogUI()
    logger_raiz = obter_logger()
    logger_raiz.addHandler(capturador)
    try:
        res = exibir_erro(
            None,
            "Erro",
            "Falha ao carregar imagem",
            etapa="editor_imagens_carregar",
            erro=FileNotFoundError("imagens/ausente.webp"),
            executor=_executor,
        )
    finally:
        logger_raiz.removeHandler(capturador)

    assert res == int(QMessageBox.StandardButton.Ok)
    assert chamadas_ui == [("Erro", "Falha ao carregar imagem")]
    assert len(transporte_sentry.eventos) == 1
    assert transporte_sentry.eventos[0]["tags"]["etapa_falha"] == "editor_imagens_carregar"
    assert transporte_sentry.chamadas_flush == 0
    assert any(r.levelno == logging.ERROR for r in capturador.registros)


def test_exibir_erro_externo_gera_metrica_sem_abrir_issue(
    transporte_sentry: TransporteSentryFake,
) -> None:
    chamadas_ui: list[tuple[str, str]] = []
    res = exibir_erro(
        None,
        "Falha na Conexão",
        "Não foi possível conectar ao servidor",
        etapa="login_otp",
        erro=TimeoutError("timed out"),
        executor=lambda _p, t, m: (chamadas_ui.append((t, m)), 0)[1],
    )
    sentry_sdk.flush(timeout=1.0)

    assert res == 0
    assert chamadas_ui == [("Falha na Conexão", "Não foi possível conectar ao servidor")]
    assert transporte_sentry.eventos == []
    assert len(transporte_sentry.metricas) == 1
    assert transporte_sentry.metricas[0]["attributes"]["etapa"]["value"] == "login_otp"


def test_exibir_aviso_normal_e_aviso_com_categoria_externa(
    transporte_sentry: TransporteSentryFake,
) -> None:
    capturador = _CapturadorLogUI()
    logger_raiz = obter_logger()
    logger_raiz.addHandler(capturador)
    chamadas_ui: list[tuple[str, str]] = []
    try:
        r1 = exibir_aviso(
            None,
            "E-mail Inválido",
            "Digite um e-mail válido.",
            etapa="login_validacao",
            executor=lambda _p, t, m: (chamadas_ui.append((t, m)), QMessageBox.StandardButton.Ok)[
                1
            ],
        )
        r2 = exibir_aviso(
            None,
            "Arquivo Inválido",
            "Formato não suportado.",
            etapa="importar_imagem_mapa",
            categoria_externa="arquivo_externo",
            erro=ValueError("formato desconhecido"),
            executor=lambda _p, t, m: (chamadas_ui.append((t, m)), QMessageBox.StandardButton.Ok)[
                1
            ],
        )
        sentry_sdk.flush(timeout=1.0)
    finally:
        logger_raiz.removeHandler(capturador)

    assert r1 == QMessageBox.StandardButton.Ok
    assert r2 == QMessageBox.StandardButton.Ok
    assert len(chamadas_ui) == 2
    assert transporte_sentry.eventos == []
    assert len(transporte_sentry.metricas) == 1
    assert transporte_sentry.metricas[0]["attributes"]["categoria"]["value"] == "arquivo_externo"
    assert len([r for r in capturador.registros if r.levelno == logging.WARNING]) >= 2


def test_exibir_informacao_e_confirmar_acao(
    transporte_sentry: TransporteSentryFake,
) -> None:
    infos: list[tuple[str, str]] = []
    res_info = exibir_informacao(
        None,
        "Sucesso",
        "Operação concluída.",
        etapa="teste_info",
        executor=lambda _p, t, m: (infos.append((t, m)), QMessageBox.StandardButton.Ok)[1],
    )
    assert res_info == QMessageBox.StandardButton.Ok
    assert infos == [("Sucesso", "Operação concluída.")]

    res_conf = confirmar_acao(
        None,
        "Confirmar",
        "Deseja prosseguir?",
        botoes=QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        botao_padrao=QMessageBox.StandardButton.No,
        executor=lambda _p, _t, _m, _b, padrao: padrao,
    )
    assert res_conf == QMessageBox.StandardButton.No
    assert transporte_sentry.eventos == []


def test_criar_caixa_mensagem_detalhada_sanitiza_caminhos(qapp: Any) -> None:
    _ = qapp
    home = str(Path.home())
    caixa = criar_caixa_mensagem_detalhada(
        None,
        titulo="Falha crítica",
        texto="Não foi possível concluir a operação.",
        texto_informativo="Seus dados permanecem seguros.",
        detalhes_tecnicos=f"Erro em {home}\\croqui.yaml",
    )
    assert isinstance(caixa, QMessageBox)
    assert caixa.icon() == QMessageBox.Icon.Critical
    assert home not in caixa.detailedText()
    assert "%userprofile%" in caixa.detailedText().lower()


def test_caminhos_padrao_qt_sem_executor_customizado(
    qapp: Any, transporte_sentry: TransporteSentryFake
) -> None:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    _ = qapp

    def _agendar_fechamento(botao_alvo: QMessageBox.StandardButton) -> None:
        def _fechar() -> None:
            modal = QApplication.activeModalWidget()
            if isinstance(modal, QMessageBox):
                btn = modal.button(botao_alvo)
                if btn is not None:
                    btn.click()
                else:
                    modal.accept()

        QTimer.singleShot(25, _fechar)

    _agendar_fechamento(QMessageBox.StandardButton.Ok)
    assert (
        exibir_erro(None, "Erro Qt", "Falha real", etapa="teste_qt_erro")
        == QMessageBox.StandardButton.Ok
    )

    _agendar_fechamento(QMessageBox.StandardButton.Ok)
    assert exibir_aviso(None, "Aviso Qt", "Mensagem") == QMessageBox.StandardButton.Ok

    _agendar_fechamento(QMessageBox.StandardButton.Cancel)
    assert (
        exibir_aviso(
            None,
            "Aviso Botões",
            "Escolha",
            botoes=QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
        )
        == QMessageBox.StandardButton.Cancel
    )

    _agendar_fechamento(QMessageBox.StandardButton.Ok)
    assert (
        exibir_aviso(
            None,
            "Aviso Padrão",
            "Escolha",
            botoes=QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
            botao_padrao=QMessageBox.StandardButton.Ok,
        )
        == QMessageBox.StandardButton.Ok
    )

    _agendar_fechamento(QMessageBox.StandardButton.Ok)
    assert exibir_informacao(None, "Info Qt", "Tudo certo") == QMessageBox.StandardButton.Ok

    _agendar_fechamento(QMessageBox.StandardButton.Yes)
    assert (
        confirmar_acao(
            None,
            "Pergunta Qt",
            "Confirma?",
            botoes=QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            botao_padrao=QMessageBox.StandardButton.Yes,
        )
        == QMessageBox.StandardButton.Yes
    )
    assert len(transporte_sentry.eventos) == 1


def test_exibir_erro_ja_reportado_nao_duplica_evento_sentry(
    transporte_sentry: TransporteSentryFake,
) -> None:
    chamadas_ui: list[tuple[str, str]] = []
    res = exibir_erro(
        None,
        "Erro",
        "Falha já reportada pelo worker",
        etapa="worker_ja_reportou",
        ja_reportado=True,
        executor=lambda _p, t, m: (chamadas_ui.append((t, m)), QMessageBox.StandardButton.Ok)[1],
    )
    assert res == QMessageBox.StandardButton.Ok
    assert chamadas_ui == [("Erro", "Falha já reportada pelo worker")]
    assert transporte_sentry.eventos == []
