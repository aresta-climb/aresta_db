# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes unitários espelhados para a biblioteca test-only `portal_keyring_fake`."""

from __future__ import annotations

import os

import pytest
from jeepney import DBusAddress, MatchRule, new_method_call
from jeepney.low_level import MessageType

from editor.plataforma.linux.portal_keyring_fake import (
    ConexaoDbusPortalFake,
    ProvedorDbusPortalFake,
    ProvedorPipePortalFake,
)


def test_conexao_dbus_portal_fake_ping_retrieve_e_erros() -> None:
    """Valida respostas determinísticas de Ping, RetrieveSecret (com pipe real) e falhas."""
    segredo = b"segredo_32_bytes_deterministico!"
    leitura_fd, escrita_fd = os.pipe()
    try:
        provedor = ProvedorDbusPortalFake(
            unique_name=":1.55",
            segredo=segredo,
            corpo_sinal_response=(0, {"ok": True}),
        )
        with provedor.abrir_conexao_sessao() as conn:
            assert conn.aberta is True
            assert conn.unique_name == ":1.55"

            msg_ping = new_method_call(
                DBusAddress(
                    "/org/freedesktop/portal/desktop",
                    bus_name="org.freedesktop.portal.Desktop",
                    interface="org.freedesktop.DBus.Peer",
                ),
                "Ping",
            )
            resp_ping = conn.send_and_get_reply(msg_ping, timeout=2.0)
            assert resp_ping.header.message_type == MessageType.method_return

            regra = MatchRule(type="signal", interface="org.freedesktop.portal.Request")
            with conn.filter(regra) as filtro:
                assert filtro.ativo is True
                msg_ret = new_method_call(
                    DBusAddress(
                        "/org/freedesktop/portal/desktop",
                        bus_name="org.freedesktop.portal.Desktop",
                        interface="org.freedesktop.portal.Secret",
                    ),
                    "RetrieveSecret",
                    "ha{sv}",
                    (escrita_fd, {"handle_token": ("s", "tok")}),
                )
                resp_ret = conn.send_and_get_reply(msg_ret, timeout=10.0)
                assert resp_ret.header.message_type == MessageType.method_return
                sinal = conn.recv_until_filtered(filtro, timeout=None)
                assert sinal.body == (0, {"ok": True})
            assert filtro.ativo is False

        assert provedor.conexoes_abertas == 1
        assert provedor.ultima_conexao is not None
        assert provedor.ultima_conexao.aberta is False
        assert os.read(leitura_fd, 64) == segredo
    finally:
        os.close(leitura_fd)
        os.close(escrita_fd)

    # Sem escrita no pipe quando rejeitado ou sem corpo inteiro
    conn_rejeitada = ConexaoDbusPortalFake(
        tipo_resposta_retrieve=MessageType.error,
        corpo_resposta_retrieve=("org.freedesktop.DBus.Error.Failed",),
    )
    resp_err = conn_rejeitada.send_and_get_reply(object(), timeout=1.0)
    assert resp_err.header.message_type == MessageType.error
    assert resp_err.body == ("org.freedesktop.DBus.Error.Failed",)

    conn_sem_pipe = ConexaoDbusPortalFake(escrever_no_pipe=True, segredo=b"x")
    resp_sem_fd = conn_sem_pipe.send_and_get_reply(object(), timeout=1.0)
    assert resp_sem_fd.header.message_type == MessageType.method_return

    # Erros configuráveis em conexão, envio e recebimento
    provedor_erro_conn = ProvedorDbusPortalFake(erro_conexao=OSError("D-Bus offline"))
    with pytest.raises(OSError, match="D-Bus offline"):
        provedor_erro_conn.abrir_conexao_sessao()

    conn_erro_send = ConexaoDbusPortalFake(erro_send=RuntimeError("Falha send"))
    with pytest.raises(RuntimeError, match="Falha send"):
        conn_erro_send.send_and_get_reply(object())

    conn_erro_recv = ConexaoDbusPortalFake(erro_recv=TimeoutError("Falha recv"))
    with pytest.raises(TimeoutError, match="Falha recv"):
        conn_erro_recv.recv_until_filtered(object())


def test_provedor_pipe_portal_fake_leitura_fechamento_e_erros() -> None:
    """Valida criação de pipe, leitura truncada por tamanho, fechamento e simulação de OSError."""
    pipe = ProvedorPipePortalFake(dados_leitura=b"abcdef", par_fds=(10, 11))
    assert pipe.criar_pipe() == (10, 11)
    assert pipe.pipes_criados == 1
    assert pipe.ler_fd(10, 4) == b"abcd"
    assert pipe.leituras_realizadas == [(10, 4)]
    pipe.fechar_fd(10)
    pipe.fechar_fd(11)
    assert pipe.fds_fechados == [10, 11]

    pipe_erro = ProvedorPipePortalFake(
        erro_leitura=OSError("erro leitura"),
        erro_fechamento=OSError("erro fechamento"),
    )
    with pytest.raises(OSError, match="erro leitura"):
        pipe_erro.ler_fd(10, 16)
    with pytest.raises(OSError, match="erro fechamento"):
        pipe_erro.fechar_fd(10)
