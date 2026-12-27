# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes comportamentais e de integração para o adaptador macOS em
`editor.plataforma.macos.integracao`, usando Fakes determinísticos sem `unittest.mock`.
"""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import keyring
from keyring.backends import fail
from PySide6.QtGui import QGuiApplication

from editor.plataforma.contrato import StatusAtualizacao
from editor.plataforma.macos.integracao import (
    AdaptadorMacOS,
    _ProvedorKeyringMacOSSistema,
)
from editor.plataforma.macos.integracao_fake import (
    JanelaMacOSFake,
    ProvedorDesktopMacOSFake,
    ProvedorFeedAppcastMacOSFake,
    ProvedorKeyringMacOSFake,
)


def test_adaptador_macos_operacoes_basicas_ambiente_icone_e_caminhos(tmp_path: Path) -> None:
    """Valida no-ops de ambiente/Dock, ícone preferencial `.icns` e normalização de caminhos."""
    adaptador = AdaptadorMacOS()
    adaptador.configurar_ambiente_plataforma()
    assert adaptador.configurar_presenca_barra_de_tarefas(1234) is True
    assert adaptador.aplicar_icone_janela_nativa(1234, "logo.icns") is True
    assert adaptador.obter_nome_icone_preferencial() == "logo.icns"
    assert adaptador.validar_dependencias_nativas() == []

    assert adaptador.normalizar_caminho_estendido("") == ""
    caminho = tmp_path / "croqui" / "imagem.png"
    res_str = adaptador.normalizar_caminho_estendido(str(caminho))
    assert not res_str.startswith("\\\\?\\")
    assert res_str == str(caminho.resolve())
    assert adaptador.normalizar_caminho_estendido(caminho) == str(caminho.resolve())


def test_adaptador_macos_identidade_janela_e_diretorio_dados() -> None:
    """Valida desktopFileName, elevação de janela e resolução de AppDataLocation com fake e Qt real."""
    janela = JanelaMacOSFake()
    desktop_ok = ProvedorDesktopMacOSFake(
        janela_ativa=janela,
        diretorio_appdata="/Users/usuario/Library/Application Support/EditorAresta",
    )
    adaptador = AdaptadorMacOS(provedor_desktop=desktop_ok)

    assert adaptador.configurar_identidade_processo("com.arestaclimb.Editor") is True
    assert desktop_ok.desktop_file_names == ["com.arestaclimb.Editor"]

    assert adaptador.trazer_janela_para_frente(1234) is True
    assert janela.chamadas_show_normal == 1
    assert janela.chamadas_raise == 1
    assert janela.chamadas_activate_window == 1

    assert adaptador.obter_diretorio_dados_usuario() == Path(
        "/Users/usuario/Library/Application Support/EditorAresta"
    )

    # Sem janela ativa e fallback para ~/Library/Application Support/EditorAresta
    desktop_vazio = ProvedorDesktopMacOSFake(janela_ativa=None, diretorio_appdata="")
    adaptador_vazio = AdaptadorMacOS(provedor_desktop=desktop_vazio)
    assert adaptador_vazio.trazer_janela_para_frente(1234) is True
    assert (
        adaptador_vazio.obter_diretorio_dados_usuario()
        == Path.home() / "Library" / "Application Support" / "EditorAresta"
    )

    # Cenários de erro defensivo
    desktop_erro = ProvedorDesktopMacOSFake(
        erro_desktop_file=RuntimeError("Erro macOS"),
        erro_janela_ativa=RuntimeError("Erro de janela"),
    )
    adaptador_erro = AdaptadorMacOS(provedor_desktop=desktop_erro)
    assert adaptador_erro.configurar_identidade_processo("com.arestaclimb.Editor") is False
    assert adaptador_erro.trazer_janela_para_frente(1234) is False

    # Integração real com PySide6 (`_ProvedorDesktopMacOSQt`)
    adaptador_real = AdaptadorMacOS()
    desktop_anterior = QGuiApplication.desktopFileName()
    try:
        assert adaptador_real.configurar_identidade_processo("com.arestaclimb.Editor") is True
        assert QGuiApplication.desktopFileName() == "com.arestaclimb.Editor"
        assert adaptador_real.trazer_janela_para_frente(1234) is True
        assert isinstance(adaptador_real.obter_diretorio_dados_usuario(), Path)
    finally:
        QGuiApplication.setDesktopFileName(desktop_anterior)


def test_adaptador_macos_verificar_atualizacoes_todos_cenarios_xml_e_rede() -> None:
    """Valida Appcast XML obrigatório, opcional, mesma versão, malformado, incompleto e erro de rede."""
    xml_obrigatoria = b"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:sparkle="http://www.andymatuschak.org/xml-namespaces/sparkle">
  <channel>
    <item>
      <sparkle:criticalUpdate />
      <enclosure url="https://serving.arestaclimb.com/editor-macos/EditorAresta-1.0.0.dmg"
                 sparkle:version="1.0.0" />
    </item>
  </channel>
</rss>
"""
    feed_obrig = ProvedorFeedAppcastMacOSFake(conteudo_xml=xml_obrigatoria)
    res_obrig = AdaptadorMacOS(
        versao_atual="0.4.0", provedor_feed=feed_obrig
    ).verificar_atualizacoes_disponiveis()
    assert res_obrig.status == StatusAtualizacao.ATUALIZACAO_OBRIGATORIA
    assert res_obrig.versao_disponivel == "1.0.0"
    assert feed_obrig.requisicoes == [(AdaptadorMacOS.URL_FEED_PADRAO, "EditorAresta/0.4.0", 2.0)]

    xml_opcional = b"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:sparkle="http://www.andymatuschak.org/xml-namespaces/sparkle">
  <channel>
    <item>
      <enclosure url="https://serving.arestaclimb.com/editor-macos/EditorAresta-1.0.0.dmg"
                 sparkle:version="1.0.0" />
    </item>
  </channel>
</rss>
"""
    res_opc = AdaptadorMacOS(
        versao_atual="0.4.0", provedor_feed=ProvedorFeedAppcastMacOSFake(conteudo_xml=xml_opcional)
    ).verificar_atualizacoes_disponiveis()
    assert res_opc.status == StatusAtualizacao.ATUALIZACAO_DISPONIVEL
    assert res_opc.versao_disponivel == "1.0.0"

    # Mesma versão e versão padrão (`versao_atual=None`)
    xml_mesma = b"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:sparkle="http://www.andymatuschak.org/xml-namespaces/sparkle">
  <channel>
    <item>
      <enclosure url="https://serving.arestaclimb.com/editor-macos/EditorAresta-0.4.0.dmg"
                 sparkle:version="0.4.0" />
    </item>
  </channel>
</rss>
"""
    res_mesma = AdaptadorMacOS(
        versao_atual="0.4.0", provedor_feed=ProvedorFeedAppcastMacOSFake(conteudo_xml=xml_mesma)
    ).verificar_atualizacoes_disponiveis()
    assert res_mesma.status == StatusAtualizacao.SEM_ATUALIZACAO

    xml_antiga = b"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:sparkle="http://www.andymatuschak.org/xml-namespaces/sparkle">
  <channel>
    <item>
      <enclosure url="https://serving.arestaclimb.com/editor-macos/EditorAresta-0.0.1.dmg"
                 sparkle:version="0.0.1" />
    </item>
  </channel>
</rss>
"""
    res_padrao = AdaptadorMacOS(
        provedor_feed=ProvedorFeedAppcastMacOSFake(conteudo_xml=xml_antiga)
    ).verificar_atualizacoes_disponiveis()
    assert res_padrao.status == StatusAtualizacao.SEM_ATUALIZACAO

    # Falha de rede
    res_erro = AdaptadorMacOS(
        versao_atual="0.4.0", provedor_feed=ProvedorFeedAppcastMacOSFake(erro=OSError("Sem rede"))
    ).verificar_atualizacoes_disponiveis()
    assert res_erro.status == StatusAtualizacao.SEM_ATUALIZACAO

    # Casos de XML corrompido ou incompleto
    xmls_incompletos = [
        b"<invalido>",
        b"<rss></rss>",
        b"<rss><channel></channel></rss>",
        b"<rss><channel><item></item></channel></rss>",
        b'<rss><channel><item><enclosure url="teste.dmg" /></item></channel></rss>',
    ]
    for xml_bruto in xmls_incompletos:
        res_inc = AdaptadorMacOS(
            versao_atual="0.4.0",
            provedor_feed=ProvedorFeedAppcastMacOSFake(conteudo_xml=xml_bruto),
        ).verificar_atualizacoes_disponiveis()
        assert res_inc.status == StatusAtualizacao.SEM_ATUALIZACAO


def test_adaptador_macos_verificar_atualizacoes_integracao_urllib_loopback() -> None:
    """Exercita o provedor real `_ProvedorFeedAppcastUrllib` contra servidor loopback local."""
    xml_remoto = b"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:sparkle="http://www.andymatuschak.org/xml-namespaces/sparkle">
  <channel>
    <item>
      <enclosure url="https://serving.arestaclimb.com/editor-macos/EditorAresta-9.9.9.dmg"
                 sparkle:version="9.9.9" />
    </item>
  </channel>
</rss>
"""

    class _ManipuladorAppcast(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "application/xml")
            self.send_header("Content-Length", str(len(xml_remoto)))
            self.end_headers()
            self.wfile.write(xml_remoto)

        def log_message(self, format: str, *args: object) -> None:
            _ = (format, args)

    servidor = HTTPServer(("127.0.0.1", 0), _ManipuladorAppcast)
    porta = servidor.server_address[1]
    thread = threading.Thread(target=servidor.handle_request, daemon=True)
    thread.start()
    try:
        adaptador = AdaptadorMacOS(
            versao_atual="0.4.0",
            url_feed=f"http://127.0.0.1:{porta}/appcast.xml",
        )
        res = adaptador.verificar_atualizacoes_disponiveis()
        assert res.status == StatusAtualizacao.ATUALIZACAO_DISPONIVEL
        assert res.versao_disponivel == "9.9.9"
    finally:
        thread.join(timeout=2.0)
        servidor.server_close()


def test_adaptador_macos_solicitar_instalacao_atualizacao() -> None:
    """Valida delegação para Sparkle (sucesso, False, erro e ponte real em ambiente não-macOS)."""
    assert AdaptadorMacOS(verificador_sparkle=lambda: True).solicitar_instalacao_atualizacao()
    assert (
        AdaptadorMacOS(verificador_sparkle=lambda: False).solicitar_instalacao_atualizacao()
        is False
    )

    def _falhar_sparkle() -> bool:
        raise RuntimeError("Erro Sparkle")

    assert (
        AdaptadorMacOS(verificador_sparkle=_falhar_sparkle).solicitar_instalacao_atualizacao()
        is False
    )

    # Exercita a delegação padrão `_verificar_sparkle_padrao`
    resultado_padrao = AdaptadorMacOS().solicitar_instalacao_atualizacao()
    assert isinstance(resultado_padrao, bool)


def test_adaptador_macos_configurar_cofre_credenciais_com_fake_e_sistema_real() -> None:
    """Valida configuração do cofre Keychain (já válido, instalação, falhas e implementação real)."""
    # 1. Já válido
    cofre_ok = ProvedorKeyringMacOSFake(backend_inicial_operacional=True)
    assert AdaptadorMacOS(provedor_keyring=cofre_ok).configurar_cofre_credenciais() is True
    assert cofre_ok.backends_instalados == []

    # 2. Erro ao consultar backend
    cofre_erro_consulta = ProvedorKeyringMacOSFake(falhar_consulta=True)
    assert (
        AdaptadorMacOS(provedor_keyring=cofre_erro_consulta).configurar_cofre_credenciais() is False
    )
    assert cofre_erro_consulta.backends_instalados == []

    # 3. Backend fail -> instala macOS.Keyring com sucesso
    cofre_inst = ProvedorKeyringMacOSFake(backend_inicial_operacional=False)
    assert AdaptadorMacOS(provedor_keyring=cofre_inst).configurar_cofre_credenciais() is True
    assert cofre_inst.backends_instalados == ["macOS.Keyring"]

    # 4. Falha ao instalar macOS.Keyring
    cofre_erro_inst = ProvedorKeyringMacOSFake(
        backend_inicial_operacional=False, falhar_instalacao=True
    )
    assert AdaptadorMacOS(provedor_keyring=cofre_erro_inst).configurar_cofre_credenciais() is False
    assert cofre_erro_inst.backends_instalados == []

    # 5. Exercita implementação real `_ProvedorKeyringMacOSSistema` com restauração segura
    provedor_real = _ProvedorKeyringMacOSSistema()
    backend_anterior = keyring.get_keyring()
    try:
        keyring.set_keyring(fail.Keyring())
        assert provedor_real.backend_atual_eh_operacional() is False
        instancia = provedor_real.instalar_macos_keyring()
        assert keyring.get_keyring() is instancia
        assert provedor_real.backend_atual_eh_operacional() is True
    finally:
        keyring.set_keyring(backend_anterior)
