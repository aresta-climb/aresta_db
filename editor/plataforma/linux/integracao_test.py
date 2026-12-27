# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes comportamentais e de integração para o adaptador Linux em
`editor.plataforma.linux.integracao`, usando Fakes determinísticos sem `unittest.mock`.
"""

from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import keyring
import pytest
import requests
from keyring.backends import fail
from PySide6.QtGui import QGuiApplication

from editor.plataforma.contrato import StatusAtualizacao
from editor.plataforma.linux.integracao import (
    AdaptadorLinux,
    _ProvedorKeyringLinuxSistema,
)
from editor.plataforma.linux.integracao_fake import (
    JanelaLinuxFake,
    PortalChaveiroAtivoFake,
    ProvedorDesktopLinuxFake,
    ProvedorHttpLinuxFake,
    ProvedorKeyringLinuxFake,
    RespostaHttpLinuxFake,
)
from editor.plataforma.linux.portal_keyring import PortalKeyring


def test_adaptador_linux_configuracao_ambiente(monkeypatch: pytest.MonkeyPatch) -> None:
    """Valida a configuração inicial de ambiente no Linux definindo XKB_LOG_LEVEL=critical."""
    adaptador = AdaptadorLinux()

    monkeypatch.delenv("XKB_LOG_LEVEL", raising=False)
    adaptador.configurar_ambiente_plataforma()
    assert os.environ.get("XKB_LOG_LEVEL") == "critical"

    monkeypatch.setenv("XKB_LOG_LEVEL", "debug")
    adaptador.configurar_ambiente_plataforma()
    assert os.environ.get("XKB_LOG_LEVEL") == "debug"


def test_adaptador_linux_presenca_barra_de_tarefas_e_icone() -> None:
    """No Linux, a qualificação é transparente via QPA, retornando True e ícone PNG."""
    adaptador = AdaptadorLinux()
    assert adaptador.configurar_presenca_barra_de_tarefas(1234) is True
    assert adaptador.aplicar_icone_janela_nativa(1234, "logo_app.png") is True
    assert adaptador.obter_nome_icone_preferencial() == "logo_app.png"
    assert adaptador.solicitar_instalacao_atualizacao(None) is False
    assert adaptador.validar_dependencias_nativas() == []


def test_adaptador_linux_identidade_processo_e_janela_ativa() -> None:
    """Valida configuração de desktopFileName e elevação da janela com fake e Qt real."""
    janela = JanelaLinuxFake()
    desktop_ok = ProvedorDesktopLinuxFake(janela_ativa=janela)
    adaptador = AdaptadorLinux(provedor_desktop=desktop_ok)

    assert adaptador.configurar_identidade_processo("com.arestaclimb.Editor") is True
    assert desktop_ok.desktop_file_names == ["com.arestaclimb.Editor"]

    assert adaptador.trazer_janela_para_frente(1234) is True
    assert janela.chamadas_show_normal == 1
    assert janela.chamadas_raise == 1
    assert janela.chamadas_activate_window == 1

    # Sem janela ativa
    adaptador_sem_janela = AdaptadorLinux(
        provedor_desktop=ProvedorDesktopLinuxFake(janela_ativa=None)
    )
    assert adaptador_sem_janela.trazer_janela_para_frente(1234) is True

    # Falhas defensivas na fronteira Qt
    desktop_erro = ProvedorDesktopLinuxFake(
        erro_desktop_file=RuntimeError("Erro Qt"),
        erro_janela_ativa=RuntimeError("Erro de janela"),
    )
    adaptador_erro = AdaptadorLinux(provedor_desktop=desktop_erro)
    assert adaptador_erro.configurar_identidade_processo("com.arestaclimb.Editor") is False
    assert adaptador_erro.trazer_janela_para_frente(1234) is False

    # Integração real com PySide6 (`_ProvedorDesktopLinuxQt`)
    adaptador_real = AdaptadorLinux()
    desktop_anterior = QGuiApplication.desktopFileName()
    try:
        assert adaptador_real.configurar_identidade_processo("com.arestaclimb.Editor") is True
        assert QGuiApplication.desktopFileName() == "com.arestaclimb.Editor"
        assert adaptador_real.trazer_janela_para_frente(1234) is True
    finally:
        QGuiApplication.setDesktopFileName(desktop_anterior)


def test_adaptador_linux_diretorio_dados_padrao_xdg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Valida a resolução do diretório canônico com e sem XDG_DATA_HOME."""
    adaptador = AdaptadorLinux()

    custom_xdg = tmp_path / "custom_xdg"
    monkeypatch.setenv("XDG_DATA_HOME", str(custom_xdg))
    assert adaptador.obter_diretorio_dados_usuario() == custom_xdg / "EditorAresta"

    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    assert (
        adaptador.obter_diretorio_dados_usuario()
        == Path.home() / ".local" / "share" / "EditorAresta"
    )


def test_adaptador_linux_verificar_atualizacoes_cenarios_com_http_fake() -> None:
    """Valida atualização opcional, obrigatória, mesma versão, HTTP inválido, versão vazia e erro de rede."""
    # 1. Nova versão opcional
    http_opc = ProvedorHttpLinuxFake(
        resposta=RespostaHttpLinuxFake(
            status_code=200,
            payload_json={"versao": "0.5.0", "obrigatoria": False, "mensagem": "Novidades"},
        )
    )
    adaptador_opc = AdaptadorLinux(versao_atual="0.4.9", provedor_http=http_opc)
    res_opc = adaptador_opc.verificar_atualizacoes_disponiveis()
    assert res_opc.status == StatusAtualizacao.ATUALIZACAO_DISPONIVEL
    assert res_opc.versao_disponivel == "0.5.0"
    assert res_opc.obrigatoria is False
    assert res_opc.mensagem == "Novidades"
    assert http_opc.requisicoes == [(AdaptadorLinux.URL_VERSAO_PADRAO, 3)]

    # 2. Nova versão obrigatória
    http_obrig = ProvedorHttpLinuxFake(
        resposta=RespostaHttpLinuxFake(
            status_code=200, payload_json={"versao": "1.0.0", "obrigatoria": True}
        )
    )
    res_obrig = AdaptadorLinux(
        versao_atual="0.4.9", provedor_http=http_obrig
    ).verificar_atualizacoes_disponiveis()
    assert res_obrig.status == StatusAtualizacao.ATUALIZACAO_OBRIGATORIA
    assert res_obrig.versao_disponivel == "1.0.0"
    assert res_obrig.obrigatoria is True

    # 3. Mesma versão (sem atualização)
    http_igual = ProvedorHttpLinuxFake(
        resposta=RespostaHttpLinuxFake(
            status_code=200, payload_json={"versao": "0.4.9", "obrigatoria": True}
        )
    )
    res_igual = AdaptadorLinux(
        versao_atual="0.4.9", provedor_http=http_igual
    ).verificar_atualizacoes_disponiveis()
    assert res_igual.status == StatusAtualizacao.SEM_ATUALIZACAO

    # 4. Usando versão padrão do pacote (`versao_atual=None`)
    http_antiga = ProvedorHttpLinuxFake(
        resposta=RespostaHttpLinuxFake(status_code=200, payload_json={"versao": "0.0.1"})
    )
    res_padrao = AdaptadorLinux(provedor_http=http_antiga).verificar_atualizacoes_disponiveis()
    assert res_padrao.status == StatusAtualizacao.SEM_ATUALIZACAO

    # 5. Falha de rede
    http_erro = ProvedorHttpLinuxFake(erro=requests.RequestException("Timeout"))
    res_erro = AdaptadorLinux(
        versao_atual="0.4.9", provedor_http=http_erro
    ).verificar_atualizacoes_disponiveis()
    assert res_erro.status == StatusAtualizacao.ERRO_CHECAGEM

    # 6. HTTP != 200
    http_500 = ProvedorHttpLinuxFake(resposta=RespostaHttpLinuxFake(status_code=500))
    res_500 = AdaptadorLinux(
        versao_atual="0.4.9", provedor_http=http_500
    ).verificar_atualizacoes_disponiveis()
    assert res_500.status == StatusAtualizacao.ERRO_CHECAGEM

    # 7. Campo de versão vazio
    http_vazio = ProvedorHttpLinuxFake(
        resposta=RespostaHttpLinuxFake(status_code=200, payload_json={"versao": "   "})
    )
    res_vazio = AdaptadorLinux(
        versao_atual="0.4.9", provedor_http=http_vazio
    ).verificar_atualizacoes_disponiveis()
    assert res_vazio.status == StatusAtualizacao.ERRO_CHECAGEM


def test_adaptador_linux_verificar_atualizacoes_integracao_http_loopback() -> None:
    """Exercita o provedor HTTP real (`_ProvedorHttpRequests`) contra servidor loopback local."""
    payload = json.dumps({"versao": "9.9.9", "obrigatoria": False}).encode("utf-8")

    class _ManipuladorVersao(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: object) -> None:
            _ = (format, args)

    servidor = HTTPServer(("127.0.0.1", 0), _ManipuladorVersao)
    porta = servidor.server_address[1]
    thread = threading.Thread(target=servidor.handle_request, daemon=True)
    thread.start()
    try:
        adaptador = AdaptadorLinux(
            versao_atual="0.4.9",
            url_versao=f"http://127.0.0.1:{porta}/version.json",
        )
        res = adaptador.verificar_atualizacoes_disponiveis()
        assert res.status == StatusAtualizacao.ATUALIZACAO_DISPONIVEL
        assert res.versao_disponivel == "9.9.9"
    finally:
        thread.join(timeout=2.0)
        servidor.server_close()


def test_adaptador_linux_configurar_cofre_credenciais_com_fakes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Valida todos os fluxos de configuração do cofre (Portal, backend padrão, SecretService, KWallet)."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))

    # 1. Portal disponível e ainda não instalado -> instala e valida master key
    portal_novo = PortalChaveiroAtivoFake()
    cofre_portal = ProvedorKeyringLinuxFake(
        portal_esta_disponivel=True,
        portal_ativo_inicial=None,
        portal_a_instalar=portal_novo,
    )
    assert AdaptadorLinux(provedor_keyring=cofre_portal).configurar_cofre_credenciais() is True
    assert cofre_portal.portais_instalados == [tmp_path / "EditorAresta" / "keyring.enc"]
    assert portal_novo.consultas_chave_mestra == 1

    # 2. Portal já configurado -> não reinstala e retorna True
    portal_existente = PortalChaveiroAtivoFake()
    cofre_ja_portal = ProvedorKeyringLinuxFake(
        portal_esta_disponivel=True,
        portal_ativo_inicial=portal_existente,
    )
    assert AdaptadorLinux(provedor_keyring=cofre_ja_portal).configurar_cofre_credenciais() is True
    assert cofre_ja_portal.portais_instalados == []
    assert portal_existente.consultas_chave_mestra == 1

    # 3. Portal disponível mas chaveiro trancado -> retorna False
    cofre_trancado = ProvedorKeyringLinuxFake(
        portal_esta_disponivel=True,
        portal_a_instalar=PortalChaveiroAtivoFake(erro_chave_mestra=RuntimeError("Keyring locked")),
    )
    assert AdaptadorLinux(provedor_keyring=cofre_trancado).configurar_cofre_credenciais() is False

    # 4. Erro ao consultar portal -> fallback para SecretService
    cofre_fallback_ss = ProvedorKeyringLinuxFake(
        erro_portal_disponivel=RuntimeError("Erro D-Bus"),
        backend_inicial_operacional=False,
    )
    assert AdaptadorLinux(provedor_keyring=cofre_fallback_ss).configurar_cofre_credenciais() is True
    assert cofre_fallback_ss.backends_instalados == ["SecretService"]

    # 5. Portal indisponível e backend padrão já operacional -> preserva sem instalar
    cofre_padrao = ProvedorKeyringLinuxFake(
        portal_esta_disponivel=False,
        backend_inicial_operacional=True,
    )
    assert AdaptadorLinux(provedor_keyring=cofre_padrao).configurar_cofre_credenciais() is True
    assert cofre_padrao.backends_instalados == []

    # 6. Falha ao consultar backend padrão -> retorna False
    cofre_erro_consulta = ProvedorKeyringLinuxFake(
        portal_esta_disponivel=False,
        erro_consulta_backend=RuntimeError("Falha de introspecção do keyring"),
    )
    assert (
        AdaptadorLinux(provedor_keyring=cofre_erro_consulta).configurar_cofre_credenciais() is False
    )

    # 7. Portal indisponível, backend fail e SecretService disponível -> instala SecretService
    cofre_ss = ProvedorKeyringLinuxFake(
        portal_esta_disponivel=False,
        backend_inicial_operacional=False,
    )
    assert AdaptadorLinux(provedor_keyring=cofre_ss).configurar_cofre_credenciais() is True
    assert cofre_ss.backends_instalados == ["SecretService"]

    # 8. SecretService falha -> fallback para KWallet
    cofre_kw = ProvedorKeyringLinuxFake(
        portal_esta_disponivel=False,
        backend_inicial_operacional=False,
        erro_secret_service=RuntimeError("SecretService ausente"),
    )
    assert AdaptadorLinux(provedor_keyring=cofre_kw).configurar_cofre_credenciais() is True
    assert cofre_kw.backends_instalados == ["KWallet"]

    # 9. Todos os backends falham -> retorna False
    cofre_todos_falham = ProvedorKeyringLinuxFake(
        portal_esta_disponivel=False,
        backend_inicial_operacional=False,
        erro_secret_service=RuntimeError("Falha 1"),
        erro_kwallet=RuntimeError("Falha 2"),
    )
    assert (
        AdaptadorLinux(provedor_keyring=cofre_todos_falham).configurar_cofre_credenciais() is False
    )
    assert cofre_todos_falham.backends_instalados == []


def test_provedor_keyring_linux_sistema_real(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercita a implementação real `_ProvedorKeyringLinuxSistema` com restauração segura do keyring."""
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    provedor = _ProvedorKeyringLinuxSistema()
    backend_anterior = keyring.get_keyring()
    try:
        assert provedor.portal_disponivel() is False

        keyring.set_keyring(fail.Keyring())
        assert provedor.backend_atual_eh_operacional() is False
        assert provedor.obter_portal_ativo() is None

        portal_instalado = provedor.instalar_portal_keyring(tmp_path / "keyring.enc")
        assert isinstance(portal_instalado, PortalKeyring)
        assert provedor.obter_portal_ativo() is portal_instalado
        assert provedor.backend_atual_eh_operacional() is True

        ss = provedor.instalar_secret_service()
        assert keyring.get_keyring() is ss

        kw = provedor.instalar_kwallet()
        assert keyring.get_keyring() is kw
    finally:
        keyring.set_keyring(backend_anterior)


def test_adaptador_linux_normalizar_caminho_estendido(tmp_path: Path) -> None:
    """Valida a resolução canônica de caminhos no Linux sem prefixo Win32."""
    adaptador = AdaptadorLinux()

    assert adaptador.normalizar_caminho_estendido("") == ""

    caminho = tmp_path / "croqui" / "imagem.png"
    resultado_str = adaptador.normalizar_caminho_estendido(str(caminho))
    assert not resultado_str.startswith("\\\\?\\")
    assert resultado_str == str(caminho.resolve())

    resultado_path = adaptador.normalizar_caminho_estendido(caminho)
    assert resultado_path == str(caminho.resolve())
