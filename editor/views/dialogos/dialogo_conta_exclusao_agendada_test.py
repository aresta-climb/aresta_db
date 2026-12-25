# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from __future__ import annotations

import os
import threading
from datetime import UTC, datetime
from typing import Any

import pytest
from PySide6.QtCore import Qt

from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake
from editor.core.telemetria import encerrar_telemetria, inicializar_telemetria
from editor.core.telemetria_fake import TransporteSentryFake
from editor.views.dialogos.dialogo_conta_exclusao_agendada import (
    DialogoContaExclusaoAgendada,
    ResultadoPortaoExclusao,
    TarefaCancelarExclusao,
    formatar_data_exclusao_local,
)


def _criar_fake_com_sessao_em_carencia(
    exclusao_iso: str = "2027-01-10T04:15:00Z",
) -> tuple[ClienteAuthSupabaseFake, str, str]:
    fake = ClienteAuthSupabaseFake(
        nome_autor_inicial="Tonico",
        exclusao_agendada_inicial=exclusao_iso,
    )
    sessao = fake.verificar_codigo_otp("tonico@arestaclimb.com", "123456")
    return fake, str(sessao["access_token"]), str(sessao["user"]["id"])


def test_formatar_data_exclusao_local_converte_utc_para_fuso_local() -> None:
    iso_utc = "2027-01-10T04:15:00Z"
    esperado_dt = datetime(2027, 1, 10, 4, 15, tzinfo=UTC).astimezone()
    esperado = f"{esperado_dt:%d/%m/%Y} às {esperado_dt:%H:%M}"

    assert formatar_data_exclusao_local(iso_utc) == esperado


@pytest.mark.parametrize("valor_invalido", ["", "   ", "nao-e-data", "2027-01-10T04:15:00"])
def test_formatar_data_exclusao_local_falha_fast_para_string_invalida_ou_sem_fuso(
    valor_invalido: str,
) -> None:
    with pytest.raises(ValueError):
        formatar_data_exclusao_local(valor_invalido)


def test_tarefa_cancelar_exclusao_emite_concluido_e_erro_conforme_resultado(qtbot: Any) -> None:
    fake, jwt, _uid = _criar_fake_com_sessao_em_carencia()

    tarefa_ok = TarefaCancelarExclusao(fake, jwt)
    with qtbot.waitSignal(tarefa_ok.concluido, timeout=1000):
        tarefa_ok.run()
    assert fake.chamadas_cancelar_exclusao == [jwt]

    fake.configurar_falha_proxima_chamada(
        "Falha de teste", codigo_status=500, metodo="cancelar_exclusao_minha_conta"
    )
    tarefa_err = TarefaCancelarExclusao(fake, jwt)
    with qtbot.waitSignal(tarefa_err.erro, timeout=1000) as bloq:
        tarefa_err.run()
    assert "Falha de teste" in str(bloq.args[0])


def test_dialogo_exibe_data_local_email_e_resultado_inicial_fechou(qtbot: Any) -> None:
    fake, jwt, _uid = _criar_fake_com_sessao_em_carencia("2027-01-10T04:15:00Z")
    dialogo = DialogoContaExclusaoAgendada(
        exclusao_agendada_em="2027-01-10T04:15:00Z",
        jwt_supabase=jwt,
        cliente_auth=fake,
        email_usuario="tonico@arestaclimb.com",
    )
    qtbot.addWidget(dialogo)

    esperado = formatar_data_exclusao_local("2027-01-10T04:15:00Z")
    assert esperado in dialogo.label_data_prevista.text()
    assert "tonico@arestaclimb.com" in dialogo.label_email.text()
    assert dialogo.resultado == ResultadoPortaoExclusao.FECHOU
    assert dialogo.label_feedback.isHidden()
    dialogo.close()


def test_dialogo_cancelar_exclusao_sucesso_define_resultado_e_aceita(qtbot: Any) -> None:
    fake, jwt, uid = _criar_fake_com_sessao_em_carencia()
    dialogo = DialogoContaExclusaoAgendada(
        exclusao_agendada_em="2027-01-10T04:15:00Z",
        jwt_supabase=jwt,
        cliente_auth=fake,
    )
    dialogo.show()
    qtbot.addWidget(dialogo)

    with qtbot.waitSignal(dialogo.accepted, timeout=2000):
        qtbot.mouseClick(dialogo.btn_cancelar_exclusao, Qt.MouseButton.LeftButton)

    assert dialogo.resultado == ResultadoPortaoExclusao.CANCELOU_EXCLUSAO
    assert fake.chamadas_cancelar_exclusao == [jwt]
    perfil = fake.consultar_perfil_publico(jwt, uid)
    assert perfil is not None
    assert perfil.get("exclusao_agendada_em") is None


def test_dialogo_cancelar_exclusao_pt404_informa_exclusao_definitiva_e_desabilita_botao(
    qtbot: Any,
) -> None:
    fake, jwt, uid = _criar_fake_com_sessao_em_carencia()
    fake.marcar_conta_purgada(uid)

    dialogo = DialogoContaExclusaoAgendada(
        exclusao_agendada_em="2027-01-10T04:15:00Z",
        jwt_supabase=jwt,
        cliente_auth=fake,
    )
    dialogo.show()
    qtbot.addWidget(dialogo)

    qtbot.mouseClick(dialogo.btn_cancelar_exclusao, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: not dialogo.label_feedback.isHidden(), timeout=2000)

    assert "excluída definitivamente" in dialogo.label_feedback.text().lower()
    assert not dialogo.btn_cancelar_exclusao.isEnabled()
    assert dialogo.btn_sair_conta.isEnabled()
    assert dialogo.resultado == ResultadoPortaoExclusao.FECHOU
    dialogo.close()


def test_dialogo_cancelar_exclusao_401_orienta_sair_e_fazer_login(qtbot: Any) -> None:
    fake, _jwt, _uid = _criar_fake_com_sessao_em_carencia()
    dialogo = DialogoContaExclusaoAgendada(
        exclusao_agendada_em="2027-01-10T04:15:00Z",
        jwt_supabase="jwt_expirado_401",
        cliente_auth=fake,
    )
    dialogo.show()
    qtbot.addWidget(dialogo)

    qtbot.mouseClick(dialogo.btn_cancelar_exclusao, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: not dialogo.label_feedback.isHidden(), timeout=2000)

    assert "sessão expirou" in dialogo.label_feedback.text().lower()
    assert dialogo.btn_cancelar_exclusao.isEnabled()
    assert dialogo.btn_sair_conta.isEnabled()
    dialogo.close()


def test_dialogo_cancelar_exclusao_offline_informa_conexao_mantendo_portao(qtbot: Any) -> None:
    fake, jwt, _uid = _criar_fake_com_sessao_em_carencia()
    fake.configurar_erro_offline_proxima_chamada("Sem rede", metodo="cancelar_exclusao_minha_conta")
    dialogo = DialogoContaExclusaoAgendada(
        exclusao_agendada_em="2027-01-10T04:15:00Z",
        jwt_supabase=jwt,
        cliente_auth=fake,
    )
    dialogo.show()
    qtbot.addWidget(dialogo)

    qtbot.mouseClick(dialogo.btn_cancelar_exclusao, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(lambda: not dialogo.label_feedback.isHidden(), timeout=2000)

    assert "conexão com a internet" in dialogo.label_feedback.text().lower()
    assert dialogo.btn_cancelar_exclusao.isEnabled()
    assert dialogo.resultado == ResultadoPortaoExclusao.FECHOU
    dialogo.close()


@pytest.mark.parametrize(
    ("status_http", "codigo_erro"),
    [(404, "PGRST202"), (500, None)],
)
def test_dialogo_cancelar_exclusao_erro_tecnico_reporta_sentry_sem_afirmar_exclusao(
    qtbot: Any,
    status_http: int,
    codigo_erro: str | None,
) -> None:
    transporte = TransporteSentryFake()
    anterior = os.environ.get("ARESTA_DESATIVAR_TELEMETRIA")
    os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = "0"
    assert (
        inicializar_telemetria(
            dsn="https://public@example.com/1",
            ambiente="teste",
            transporte=transporte,
        )
        is True
    )
    try:
        fake, jwt, _uid = _criar_fake_com_sessao_em_carencia()
        fake.configurar_falha_proxima_chamada(
            "Erro técnico de servidor",
            codigo_status=status_http,
            codigo_erro=codigo_erro,
            metodo="cancelar_exclusao_minha_conta",
        )
        dialogo = DialogoContaExclusaoAgendada(
            exclusao_agendada_em="2027-01-10T04:15:00Z",
            jwt_supabase=jwt,
            cliente_auth=fake,
        )
        dialogo.show()
        qtbot.addWidget(dialogo)

        qtbot.mouseClick(dialogo.btn_cancelar_exclusao, Qt.MouseButton.LeftButton)
        qtbot.waitUntil(lambda: not dialogo.label_feedback.isHidden(), timeout=2000)

        texto = dialogo.label_feedback.text().lower()
        assert "erro técnico" in texto
        assert "excluída definitivamente" not in texto
        assert dialogo.btn_cancelar_exclusao.isEnabled()
        assert len(transporte.eventos) == 1
        dialogo.close()
    finally:
        encerrar_telemetria(timeout=0.5)
        if anterior is None:
            os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
        else:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = anterior


def test_dialogo_sair_da_conta_define_resultado_e_fecha_imediatamente(qtbot: Any) -> None:
    fake, jwt, _uid = _criar_fake_com_sessao_em_carencia()
    dialogo = DialogoContaExclusaoAgendada(
        exclusao_agendada_em="2027-01-10T04:15:00Z",
        jwt_supabase=jwt,
        cliente_auth=fake,
    )
    dialogo.show()
    qtbot.addWidget(dialogo)

    with qtbot.waitSignal(dialogo.accepted, timeout=1000):
        qtbot.mouseClick(dialogo.btn_sair_conta, Qt.MouseButton.LeftButton)

    assert dialogo.resultado == ResultadoPortaoExclusao.SAIU_DA_CONTA


def test_dialogo_fechar_enquanto_cancelamento_em_andamento_desanexa_thread_sem_travar(
    qtbot: Any,
) -> None:
    iniciou = threading.Event()
    liberar = threading.Event()

    class _ClienteCancelamentoLento:
        def cancelar_exclusao_minha_conta(self, _jwt: str) -> None:
            iniciou.set()
            liberar.wait(timeout=2.0)

    dialogo = DialogoContaExclusaoAgendada(
        exclusao_agendada_em="2027-01-10T04:15:00Z",
        jwt_supabase="jwt-lento",
        cliente_auth=_ClienteCancelamentoLento(),
    )
    dialogo.show()
    qtbot.addWidget(dialogo)

    qtbot.mouseClick(dialogo.btn_cancelar_exclusao, Qt.MouseButton.LeftButton)
    assert iniciou.wait(timeout=2.0)

    # Fecha imediatamente sem bloquear a UI mesmo com a chamada em andamento
    dialogo.close()
    assert dialogo.resultado == ResultadoPortaoExclusao.FECHOU
    liberar.set()
    qtbot.wait(50)


def test_dialogo_sair_da_conta_durante_cancelamento_em_andamento_desanexa_thread_via_done(
    qtbot: Any,
) -> None:
    iniciou = threading.Event()
    liberar = threading.Event()

    class _ClienteCancelamentoLento:
        def cancelar_exclusao_minha_conta(self, _jwt: str) -> None:
            iniciou.set()
            liberar.wait(timeout=2.0)

    dialogo = DialogoContaExclusaoAgendada(
        exclusao_agendada_em="2027-01-10T04:15:00Z",
        jwt_supabase="jwt-lento",
        cliente_auth=_ClienteCancelamentoLento(),
    )
    dialogo.show()
    qtbot.addWidget(dialogo)

    qtbot.mouseClick(dialogo.btn_cancelar_exclusao, Qt.MouseButton.LeftButton)
    assert iniciou.wait(timeout=2.0)

    # Clica em "Sair da conta" (accept -> done) enquanto a thread ainda roda
    with qtbot.waitSignal(dialogo.accepted, timeout=1000):
        qtbot.mouseClick(dialogo.btn_sair_conta, Qt.MouseButton.LeftButton)

    assert dialogo.resultado == ResultadoPortaoExclusao.SAIU_DA_CONTA
    liberar.set()
    qtbot.wait(50)


def test_dialogo_esc_durante_cancelamento_em_andamento_desanexa_thread_via_done(
    qtbot: Any,
) -> None:
    iniciou = threading.Event()
    liberar = threading.Event()

    class _ClienteCancelamentoLento:
        def cancelar_exclusao_minha_conta(self, _jwt: str) -> None:
            iniciou.set()
            liberar.wait(timeout=2.0)

    dialogo = DialogoContaExclusaoAgendada(
        exclusao_agendada_em="2027-01-10T04:15:00Z",
        jwt_supabase="jwt-lento",
        cliente_auth=_ClienteCancelamentoLento(),
    )
    dialogo.show()
    qtbot.addWidget(dialogo)

    qtbot.mouseClick(dialogo.btn_cancelar_exclusao, Qt.MouseButton.LeftButton)
    assert iniciou.wait(timeout=2.0)

    # Pressiona Esc (reject -> done) enquanto a thread ainda roda
    with qtbot.waitSignal(dialogo.rejected, timeout=1000):
        qtbot.keyClick(dialogo, Qt.Key.Key_Escape)

    assert dialogo.resultado == ResultadoPortaoExclusao.FECHOU
    liberar.set()
    qtbot.wait(50)
