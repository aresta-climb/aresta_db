# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes unitários espelhados para a biblioteca test-only `editor.plataforma.linux.integracao_fake`."""

from __future__ import annotations

from pathlib import Path

import pytest

from editor.plataforma.linux.integracao_fake import (
    JanelaLinuxFake,
    PortalChaveiroAtivoFake,
    ProvedorDesktopLinuxFake,
    ProvedorHttpLinuxFake,
    ProvedorKeyringLinuxFake,
    RespostaHttpLinuxFake,
)


def test_provedor_desktop_linux_fake_e_janela_fake() -> None:
    """Valida registro de desktopFileName, elevação de janela e simulação de erros."""
    janela = JanelaLinuxFake()
    desktop = ProvedorDesktopLinuxFake(janela_ativa=janela)

    desktop.definir_desktop_file_name("com.arestaclimb.Editor")
    assert desktop.desktop_file_names == ["com.arestaclimb.Editor"]

    ativa = desktop.obter_janela_ativa()
    assert ativa is janela
    janela.showNormal()
    janela.raise_()
    janela.activateWindow()
    assert janela.chamadas_show_normal == 1
    assert janela.chamadas_raise == 1
    assert janela.chamadas_activate_window == 1

    desktop_erro = ProvedorDesktopLinuxFake(
        erro_desktop_file=RuntimeError("erro desktop"),
        erro_janela_ativa=RuntimeError("erro janela"),
    )
    with pytest.raises(RuntimeError, match="erro desktop"):
        desktop_erro.definir_desktop_file_name("app")
    with pytest.raises(RuntimeError, match="erro janela"):
        desktop_erro.obter_janela_ativa()


def test_provedor_http_linux_fake_sucesso_e_erros() -> None:
    """Valida retorno de payload JSON, erro de parsing JSON e erro de rede."""
    resp = RespostaHttpLinuxFake(status_code=200, payload_json={"versao": "1.2.3"})
    http = ProvedorHttpLinuxFake(resposta=resp)
    obtida = http.obter("https://exemplo.invalid/version.json", timeout=3.0)
    assert obtida.status_code == 200
    assert obtida.json() == {"versao": "1.2.3"}
    assert http.requisicoes == [("https://exemplo.invalid/version.json", 3.0)]

    resp_json_erro = RespostaHttpLinuxFake(erro_json=ValueError("json inválido"))
    with pytest.raises(ValueError, match="json inválido"):
        resp_json_erro.json()

    http_erro = ProvedorHttpLinuxFake(erro=OSError("timeout"))
    with pytest.raises(OSError, match="timeout"):
        http_erro.obter("https://exemplo.invalid/version.json", timeout=3.0)


def test_provedor_keyring_linux_fake_todos_fluxos_e_erros(tmp_path: Path) -> None:
    """Valida todos os ramos de PortalKeyring, SecretService e KWallet do fake."""
    portal = PortalChaveiroAtivoFake(chave_mestra=b"k" * 32)
    assert portal.get_master_key() == b"k" * 32
    assert portal.consultas_chave_mestra == 1

    portal_trancado = PortalChaveiroAtivoFake(erro_chave_mestra=RuntimeError("trancado"))
    with pytest.raises(RuntimeError, match="trancado"):
        portal_trancado.get_master_key()

    cofre = ProvedorKeyringLinuxFake(
        portal_esta_disponivel=True,
        portal_a_instalar=portal,
        backend_inicial_operacional=False,
    )
    assert cofre.portal_disponivel() is True
    assert cofre.obter_portal_ativo() is None
    assert cofre.instalar_portal_keyring(tmp_path / "keyring.enc") is portal
    assert cofre.obter_portal_ativo() is portal
    assert cofre.portais_instalados == [tmp_path / "keyring.enc"]

    assert cofre.backend_atual_eh_operacional() is False
    assert cofre.instalar_secret_service() == "SecretService"
    assert cofre.backend_atual_eh_operacional() is True
    assert cofre.instalar_kwallet() == "KWallet"
    assert cofre.backends_instalados == ["SecretService", "KWallet"]

    cofre_erros = ProvedorKeyringLinuxFake(
        erro_portal_disponivel=RuntimeError("erro portal"),
        erro_instalar_portal=RuntimeError("erro instalar portal"),
        erro_consulta_backend=RuntimeError("erro consulta"),
        erro_secret_service=RuntimeError("erro secret"),
        erro_kwallet=RuntimeError("erro kwallet"),
    )
    with pytest.raises(RuntimeError, match="erro portal"):
        cofre_erros.portal_disponivel()
    with pytest.raises(RuntimeError, match="erro instalar portal"):
        cofre_erros.instalar_portal_keyring(tmp_path / "keyring.enc")
    with pytest.raises(RuntimeError, match="erro consulta"):
        cofre_erros.backend_atual_eh_operacional()
    with pytest.raises(RuntimeError, match="erro secret"):
        cofre_erros.instalar_secret_service()
    with pytest.raises(RuntimeError, match="erro kwallet"):
        cofre_erros.instalar_kwallet()
