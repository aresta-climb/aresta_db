# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes unitários espelhados para a biblioteca test-only `editor.plataforma.macos.integracao_fake`."""

from __future__ import annotations

import pytest

from editor.plataforma.macos.integracao_fake import (
    JanelaMacOSFake,
    ProvedorDesktopMacOSFake,
    ProvedorFeedAppcastMacOSFake,
    ProvedorKeyringMacOSFake,
)


def test_provedor_desktop_macos_fake_e_janela_fake() -> None:
    """Valida desktopFileName, janela ativa, AppDataLocation e falhas simuladas."""
    janela = JanelaMacOSFake()
    desktop = ProvedorDesktopMacOSFake(
        janela_ativa=janela,
        diretorio_appdata="/Users/escalador/Library/Application Support/EditorAresta",
    )

    desktop.definir_desktop_file_name("com.arestaclimb.Editor")
    assert desktop.desktop_file_names == ["com.arestaclimb.Editor"]
    assert (
        desktop.obter_diretorio_appdata_qt()
        == "/Users/escalador/Library/Application Support/EditorAresta"
    )

    ativa = desktop.obter_janela_ativa()
    assert ativa is janela
    janela.showNormal()
    janela.raise_()
    janela.activateWindow()
    assert janela.chamadas_show_normal == 1
    assert janela.chamadas_raise == 1
    assert janela.chamadas_activate_window == 1

    desktop_erro = ProvedorDesktopMacOSFake(
        erro_desktop_file=RuntimeError("erro desktop macos"),
        erro_janela_ativa=RuntimeError("erro janela macos"),
    )
    with pytest.raises(RuntimeError, match="erro desktop macos"):
        desktop_erro.definir_desktop_file_name("app")
    with pytest.raises(RuntimeError, match="erro janela macos"):
        desktop_erro.obter_janela_ativa()


def test_provedor_feed_appcast_macos_fake_sucesso_e_erro() -> None:
    """Valida retorno de XML do Appcast, registro da requisição e erro de rede."""
    feed = ProvedorFeedAppcastMacOSFake(conteudo_xml=b"<rss />")
    xml = feed.baixar_feed_xml(
        "https://exemplo.invalid/appcast.xml",
        user_agent="EditorAresta/1.0.0",
        timeout=2.0,
    )
    assert xml == b"<rss />"
    assert feed.requisicoes == [("https://exemplo.invalid/appcast.xml", "EditorAresta/1.0.0", 2.0)]

    feed_erro = ProvedorFeedAppcastMacOSFake(erro=OSError("sem rede"))
    with pytest.raises(OSError, match="sem rede"):
        feed_erro.baixar_feed_xml(
            "https://exemplo.invalid/appcast.xml",
            user_agent="EditorAresta/1.0.0",
            timeout=2.0,
        )


def test_provedor_keyring_macos_fake_comportamentos() -> None:
    """Valida consulta, instalação e simulação determinística de falhas no Keychain."""
    cofre = ProvedorKeyringMacOSFake(backend_inicial_operacional=False)
    assert cofre.backend_atual_eh_operacional() is False
    assert cofre.instalar_macos_keyring() == "macOS.Keyring"
    assert cofre.backend_atual_eh_operacional() is True
    assert cofre.backends_instalados == ["macOS.Keyring"]

    cofre_erro_consulta = ProvedorKeyringMacOSFake(falhar_consulta=True)
    with pytest.raises(RuntimeError, match="consultar keyring macOS"):
        cofre_erro_consulta.backend_atual_eh_operacional()

    cofre_erro_inst = ProvedorKeyringMacOSFake(
        backend_inicial_operacional=False, falhar_instalacao=True
    )
    with pytest.raises(RuntimeError, match="instalar macOS.Keyring"):
        cofre_erro_inst.instalar_macos_keyring()
