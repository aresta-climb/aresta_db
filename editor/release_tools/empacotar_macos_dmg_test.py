# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes unitários para a ferramenta de empacotamento, assinatura e notarização macOS (DMG).
"""

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from editor.executor_build_fake import ExecutorBuildFake
from editor.release_tools.empacotar_macos_dmg import (
    ENTITLEMENTS_PADRAO_MACOS,
    OPERACOES_FS_BUNDLE_PADRAO,
    OperacoesFsBundlePadrao,
    OperacoesFsBundleProtocolo,
    assinar_bundle_macos,
    assinar_dmg_macos,
    assinar_subcomponentes_de_framework,
    criar_estrutura_bundle_macos,
    eh_binario_mach_o,
    empacotar_distribuicao_macos,
    gerar_conteudo_info_plist,
    gerar_dmg_macos,
    inspecionar_itens_inesperados_macos,
    notarizar_dmg_macos,
    precompilar_scripts_para_bytecode,
    sanitizar_bundle_para_codesign,
)


class _OperacoesFsBundleTeste(OperacoesFsBundlePadrao):
    """Subclasse determinística para simular permissões POSIX e falhas de I/O em testes multi-SO."""

    def __init__(
        self,
        *,
        modos_por_nome: dict[str, int] | None = None,
        falhar_symlink: bool = False,
        falhar_mover: bool = False,
        falhar_chmod: bool = False,
    ) -> None:
        self.modos_por_nome = dict(modos_por_nome or {})
        self.falhar_symlink = falhar_symlink
        self.falhar_mover = falhar_mover
        self.falhar_chmod = falhar_chmod
        self.chmod_chamados: list[Path] = []

    def criar_symlink(self, origem: Path, alvo: str, *, eh_diretorio: bool = False) -> None:
        if self.falhar_symlink:
            raise OSError("Symlink proibido")
        super().criar_symlink(origem, alvo, eh_diretorio=eh_diretorio)

    def mover(self, origem: Path, destino: Path) -> None:
        if self.falhar_mover:
            raise OSError("Falha de IO")
        super().mover(origem, destino)

    def obter_modo(self, caminho: Path) -> int:
        if caminho.name in self.modos_por_nome:
            return self.modos_por_nome[caminho.name]
        return super().obter_modo(caminho)

    def definir_modo(self, caminho: Path, modo: int) -> None:
        self.chmod_chamados.append(caminho)
        if self.falhar_chmod:
            raise OSError("Permissao negada")
        if caminho.name not in self.modos_por_nome:
            super().definir_modo(caminho, modo)


def test_operacoes_fs_bundle_padrao(tmp_path: Path) -> None:
    """Valida a implementação padrão das operações de sistema de arquivos do bundle."""
    assert isinstance(OPERACOES_FS_BUNDLE_PADRAO, OperacoesFsBundleProtocolo)

    origem = tmp_path / "origem.txt"
    origem.write_text("conteudo", encoding="utf-8")
    movido = tmp_path / "movido.txt"
    OPERACOES_FS_BUNDLE_PADRAO.mover(origem, movido)
    assert movido.exists()
    assert not origem.exists()

    modo = OPERACOES_FS_BUNDLE_PADRAO.obter_modo(movido)
    assert modo > 0
    OPERACOES_FS_BUNDLE_PADRAO.definir_modo(movido, modo)

    link = tmp_path / "link.txt"
    OPERACOES_FS_BUNDLE_PADRAO.criar_symlink(link, str(movido), eh_diretorio=False)
    assert link.is_symlink()


def test_gerar_conteudo_info_plist() -> None:
    """Valida as chaves obrigatórias no Info.plist para macOS e Sparkle."""
    plist = gerar_conteudo_info_plist(
        versao="0.4.0",
        identificador_bundle="com.arestaclimb.Editor",
        nome_executavel="EditorAresta",
    )

    assert '<?xml version="1.0" encoding="UTF-8"?>' in plist
    assert "<key>CFBundleExecutable</key>" in plist
    assert "<string>EditorAresta</string>" in plist
    assert "<key>CFBundleIdentifier</key>" in plist
    assert "<string>com.arestaclimb.Editor</string>" in plist
    assert "<key>CFBundleShortVersionString</key>" in plist
    assert "<string>0.4.0</string>" in plist
    assert "<key>SUFeedURL</key>" in plist
    assert "https://serving.arestaclimb.com/editor-macos/appcast.xml" in plist
    assert "<key>SUEnableAutomaticChecks</key>" in plist
    assert "<key>SUAutomaticallyUpdate</key>" in plist
    assert "<key>SUScheduledCheckInterval</key>" in plist
    assert "<integer>3600</integer>" in plist
    assert "<key>SUPublicEDKey</key>" in plist
    assert "<string>BZ+UB+PvZmLAVAKiAoUtFUrrJSBECPFIc2dzvvlVruY=</string>" in plist


def test_gerar_conteudo_info_plist_sem_chave_publica_sparkle() -> None:
    """Valida a omissão da SUPublicEDKey quando explicitamente desabilitada com None."""
    plist = gerar_conteudo_info_plist(
        versao="0.4.0",
        chave_publica_sparkle=None,
    )
    assert "<key>SUPublicEDKey</key>" not in plist


def test_gerar_conteudo_info_plist_com_chave_publica_sparkle() -> None:
    """Valida a inclusão da SUPublicEDKey customizada quando informada."""
    plist = gerar_conteudo_info_plist(
        versao="0.4.0",
        chave_publica_sparkle="CHAVE_PUBLICA_ED25519_BASE64",
    )
    assert "<key>SUPublicEDKey</key>" in plist
    assert "<string>CHAVE_PUBLICA_ED25519_BASE64</string>" in plist


def test_gerar_conteudo_info_plist_sem_atualizacao_automatica() -> None:
    """Valida a omissão de SUAutomaticallyUpdate quando atualizar_automaticamente=False."""
    plist = gerar_conteudo_info_plist(
        versao="0.4.0",
        atualizar_automaticamente=False,
        intervalo_checagem_segundos=7200,
    )
    assert "<key>SUAutomaticallyUpdate</key>" not in plist
    assert "<key>SUScheduledCheckInterval</key>" in plist
    assert "<integer>7200</integer>" in plist


def test_criar_estrutura_bundle_macos(tmp_path: Path) -> None:
    """Valida a montagem do bundle .app com Info.plist, binários e ícone."""
    dir_onedir = tmp_path / "EditorAresta_onedir"
    dir_onedir.mkdir()
    (dir_onedir / "EditorAresta").write_bytes(b"binario_executavel")
    (dir_onedir / "arquivo_dados.txt").write_text("dados", encoding="utf-8")

    caminho_icns = tmp_path / "logo.icns"
    caminho_icns.write_bytes(b"icns_bytes")

    dir_saida_app = tmp_path / "EditorAresta.app"

    app_criado = criar_estrutura_bundle_macos(
        diretorio_origem_onedir=dir_onedir,
        diretorio_destino_app=dir_saida_app,
        versao="0.4.0",
        caminho_icone_icns=caminho_icns,
    )

    assert app_criado.exists()
    assert (app_criado / "Contents" / "Info.plist").exists()
    assert (app_criado / "Contents" / "MacOS" / "EditorAresta").exists()
    assert (app_criado / "Contents" / "Resources" / "logo.icns").exists()


def test_assinar_bundle_macos_dry_run(tmp_path: Path) -> None:
    """Garante que em dry-run os comandos codesign sejam gerados sem invocar o SO."""
    dir_app = tmp_path / "EditorAresta.app"
    dir_app.mkdir(parents=True)
    (dir_app / "Contents").mkdir()
    (dir_app / "Contents" / "MacOS").mkdir()
    (dir_app / "Contents" / "MacOS" / "EditorAresta").write_bytes(b"bin")

    fake = ExecutorBuildFake()
    comandos = assinar_bundle_macos(
        caminho_app=dir_app,
        identidade_assinatura="Developer ID Application: Aresta Climb (ABC123XYZ)",
        dry_run=True,
        executor=fake,
    )

    assert len(comandos) > 0
    assert fake.comandos_executados == []
    assert any("codesign" in cmd and "Developer ID Application" in cmd for cmd in comandos)


def test_assinar_bundle_macos_execucao_real(tmp_path: Path) -> None:
    """Valida a invocação do executor durante assinatura quando dry_run é False."""
    dir_app = tmp_path / "EditorAresta.app"
    dir_app.mkdir(parents=True)
    (dir_app / "Contents").mkdir()
    (dir_app / "Contents" / "MacOS").mkdir()
    (dir_app / "Contents" / "MacOS" / "EditorAresta").write_bytes(b"bin")

    fake = ExecutorBuildFake()
    comandos = assinar_bundle_macos(
        caminho_app=dir_app,
        identidade_assinatura="Developer ID",
        dry_run=False,
        executor=fake,
    )
    assert len(fake.comandos_executados) >= 1
    assert len(comandos) >= 1


def test_gerar_dmg_macos_dry_run(tmp_path: Path) -> None:
    """Valida a geração do comando hdiutil em dry-run."""
    dir_app = tmp_path / "EditorAresta.app"
    dir_app.mkdir()
    dmg_saida = tmp_path / "EditorAresta.dmg"

    fake = ExecutorBuildFake()
    comandos = gerar_dmg_macos(
        caminho_app=dir_app,
        caminho_saida_dmg=dmg_saida,
        nome_volume="Editor Aresta",
        dry_run=True,
        executor=fake,
    )

    assert len(comandos) == 1
    assert fake.comandos_executados == []
    assert "hdiutil create" in comandos[0]
    assert "EditorAresta.dmg" in comandos[0]


def test_gerar_dmg_macos_execucao_real(tmp_path: Path) -> None:
    """Valida a execução do executor para geração do DMG."""
    dir_app = tmp_path / "EditorAresta.app"
    dir_app.mkdir()
    dmg_saida = tmp_path / "EditorAresta.dmg"

    fake = ExecutorBuildFake()
    comandos = gerar_dmg_macos(
        caminho_app=dir_app,
        caminho_saida_dmg=dmg_saida,
        dry_run=False,
        executor=fake,
    )
    assert len(fake.comandos_executados) == 1
    assert fake.comandos_executados[0][:2] == ["hdiutil", "create"]
    assert len(comandos) == 1


def test_notarizar_dmg_macos_dry_run(tmp_path: Path) -> None:
    """Valida os comandos de notarização (notarytool e stapler) em dry-run."""
    dmg = tmp_path / "EditorAresta.dmg"
    dmg.write_bytes(b"dmg")

    fake = ExecutorBuildFake()
    comandos_profile = notarizar_dmg_macos(
        caminho_dmg=dmg,
        profile="AC_NOTARY_PROFILE",
        dry_run=True,
        executor=fake,
    )
    assert any("notarytool submit" in c for c in comandos_profile)
    assert any("stapler staple" in c for c in comandos_profile)
    assert fake.comandos_executados == []

    comandos_creds = notarizar_dmg_macos(
        caminho_dmg=dmg,
        apple_id="autor@aresta.com",
        app_password="senha-app-especifica",
        team_id="TEAM123",
        dry_run=True,
        executor=fake,
    )
    assert any("apple-id" in c for c in comandos_creds)


def test_notarizar_dmg_macos_execucao_real(tmp_path: Path) -> None:
    """Valida a execução do executor na notarização com sucesso."""
    dmg = tmp_path / "EditorAresta.dmg"
    dmg.write_bytes(b"dmg")

    fake = ExecutorBuildFake()
    fake.enfileirar_resposta_comando(
        returncode=0,
        stdout='{"id": "sub-123", "status": "Accepted", "message": "Processing complete"}',
    )
    fake.enfileirar_resposta_comando(returncode=0)

    comandos = notarizar_dmg_macos(
        caminho_dmg=dmg,
        profile="AC_PROFILE",
        dry_run=False,
        executor=fake,
    )
    assert len(fake.comandos_executados) == 2
    assert len(comandos) == 2


def test_empacotar_distribuicao_macos_fluxo_completo(tmp_path: Path) -> None:
    """Valida o fluxo coordenado de empacotamento completo em dry-run."""
    dir_onedir = tmp_path / "onedir"
    dir_onedir.mkdir()
    (dir_onedir / "EditorAresta").write_bytes(b"bin")

    pasta_saida = tmp_path / "dist_macos"

    dmg_gerado = empacotar_distribuicao_macos(
        diretorio_onedir=dir_onedir,
        diretorio_saida=pasta_saida,
        versao="0.4.0",
        identidade_assinatura="Developer ID",
        notarizar=True,
        profile="MEU_PERFIL",
        dry_run=True,
    )

    assert dmg_gerado == pasta_saida / "EditorAresta-0.4.0.dmg"


def test_empacotar_distribuicao_macos_com_sufixo_arm64(tmp_path: Path) -> None:
    """Valida o nome do DMG gerado quando sufixo_arquitetura é arm64."""
    dir_onedir = tmp_path / "onedir"
    dir_onedir.mkdir()
    (dir_onedir / "EditorAresta").write_bytes(b"bin")

    pasta_saida = tmp_path / "dist_macos_arm64"

    dmg_gerado = empacotar_distribuicao_macos(
        diretorio_onedir=dir_onedir,
        diretorio_saida=pasta_saida,
        versao="0.4.0",
        sufixo_arquitetura="arm64",
        dry_run=True,
    )

    assert dmg_gerado == pasta_saida / "EditorAresta-0.4.0-arm64.dmg"


def test_empacotar_distribuicao_macos_com_sufixo_intel(tmp_path: Path) -> None:
    """Valida o nome do DMG gerado quando sufixo_arquitetura é intel."""
    dir_onedir = tmp_path / "onedir"
    dir_onedir.mkdir()
    (dir_onedir / "EditorAresta").write_bytes(b"bin")

    pasta_saida = tmp_path / "dist_macos_intel"

    dmg_gerado = empacotar_distribuicao_macos(
        diretorio_onedir=dir_onedir,
        diretorio_saida=pasta_saida,
        versao="0.4.0",
        sufixo_arquitetura="intel",
        dry_run=True,
    )

    assert dmg_gerado == pasta_saida / "EditorAresta-0.4.0-intel.dmg"


def test_criar_estrutura_bundle_macos_sobrescreve_destino_e_copia_subpastas(tmp_path: Path) -> None:
    """Valida que diretório .app pré-existente é limpo e subpastas são copiadas."""
    dir_onedir = tmp_path / "onedir"
    dir_onedir.mkdir()
    (dir_onedir / "EditorAresta").write_bytes(b"bin")
    subpasta = dir_onedir / "recursos"
    subpasta.mkdir()
    (subpasta / "item.png").write_bytes(b"png")

    dir_app = tmp_path / "EditorAresta.app"
    dir_app.mkdir()
    (dir_app / "lixo.txt").write_bytes(b"lixo")

    criar_estrutura_bundle_macos(
        diretorio_origem_onedir=dir_onedir,
        diretorio_destino_app=dir_app,
        versao="0.4.0",
    )

    assert not (dir_app / "lixo.txt").exists()
    assert (dir_app / "Contents" / "MacOS" / "recursos" / "item.png").exists()


def test_assinar_bundle_macos_com_dylib_e_entitlements(tmp_path: Path) -> None:
    """Valida assinatura recursiva de .dylib e uso de entitlements."""
    dir_app = tmp_path / "EditorAresta.app"
    macos_dir = dir_app / "Contents" / "MacOS"
    macos_dir.mkdir(parents=True)
    (macos_dir / "EditorAresta").write_bytes(b"bin")
    (macos_dir / "libteste.dylib").write_bytes(b"dylib")
    (macos_dir / "libextra.so").write_bytes(b"so")

    entitlements = tmp_path / "entitlements.plist"
    entitlements.write_text("<plist></plist>", encoding="utf-8")

    fake = ExecutorBuildFake()
    comandos = assinar_bundle_macos(
        caminho_app=dir_app,
        identidade_assinatura="Dev ID",
        caminho_entitlements=entitlements,
        dry_run=False,
        executor=fake,
    )
    assert any("--entitlements" in c for c in comandos)
    assert any("libteste.dylib" in c for c in comandos)
    assert any("libextra.so" in c for c in comandos)
    assert len(fake.comandos_executados) >= 4


def test_gerar_dmg_macos_remove_dmg_pre_existente(tmp_path: Path) -> None:
    """Valida remoção de DMG existente antes da nova geração."""
    dir_app = tmp_path / "EditorAresta.app"
    dir_app.mkdir()
    dmg_saida = tmp_path / "EditorAresta.dmg"
    dmg_saida.write_bytes(b"antigo")

    fake = ExecutorBuildFake()
    gerar_dmg_macos(
        caminho_app=dir_app,
        caminho_saida_dmg=dmg_saida,
        dry_run=False,
        executor=fake,
    )
    assert not dmg_saida.exists()
    assert len(fake.comandos_executados) == 1


def test_criar_estrutura_bundle_macos_com_sparkle_framework(tmp_path: Path) -> None:
    """Valida a cópia do Sparkle.framework para Contents/Frameworks."""
    dir_onedir = tmp_path / "EditorAresta_onedir"
    dir_onedir.mkdir()
    (dir_onedir / "EditorAresta").write_bytes(b"bin")

    sparkle_dir = tmp_path / "Sparkle.framework"
    sparkle_dir.mkdir()
    (sparkle_dir / "Sparkle").write_bytes(b"sparkle_binary")

    dir_saida_app = tmp_path / "EditorAresta.app"

    criar_estrutura_bundle_macos(
        diretorio_origem_onedir=dir_onedir,
        diretorio_destino_app=dir_saida_app,
        versao="0.4.0",
        caminho_sparkle_framework=sparkle_dir,
    )

    frameworks_dir = dir_saida_app / "Contents" / "Frameworks" / "Sparkle.framework"
    assert frameworks_dir.exists()
    assert (frameworks_dir / "Sparkle").exists()

    # Chama novamente com destino já existente para cobrir a remoção prévia
    criar_estrutura_bundle_macos(
        diretorio_origem_onedir=dir_onedir,
        diretorio_destino_app=dir_saida_app,
        versao="0.4.0",
        caminho_sparkle_framework=sparkle_dir,
    )
    assert frameworks_dir.exists()


def test_assinar_bundle_macos_com_sparkle_framework(tmp_path: Path) -> None:
    """Valida assinatura explícita do Sparkle.framework antes do bundle principal."""
    dir_app = tmp_path / "EditorAresta.app"
    frameworks_dir = dir_app / "Contents" / "Frameworks" / "Sparkle.framework"
    frameworks_dir.mkdir(parents=True)
    (frameworks_dir / "Autoupdate").write_bytes(b"autoupdate_bin")

    fake = ExecutorBuildFake()
    comandos = assinar_bundle_macos(
        caminho_app=dir_app,
        identidade_assinatura="Dev ID",
        dry_run=False,
        executor=fake,
    )
    assert any("Sparkle.framework" in c for c in comandos)
    assert len(fake.comandos_executados) >= 2


def test_sanitizar_bundle_para_codesign_remove_dist_info_egg_info_e_pycache(tmp_path: Path) -> None:
    """Valida se a sanitização do bundle expurga pastas com ponto (.dist-info, .egg-info) e arquivos residuais."""
    app_dir = tmp_path / "EditorAresta.app"
    macos_dir = app_dir / "Contents" / "MacOS"
    internal_dir = macos_dir / "_internal"
    internal_dir.mkdir(parents=True)

    (macos_dir / "EditorAresta").write_bytes(b"bin")

    dist_info = internal_dir / "websockets-17.2.dist-info"
    dist_info.mkdir()
    (dist_info / "METADATA").write_text("info", encoding="utf-8")

    egg_info = internal_dir / "modulo.egg-info"
    egg_info.mkdir()
    (egg_info / "PKG-INFO").write_text("info", encoding="utf-8")

    pycache = internal_dir / "__pycache__"
    pycache.mkdir()
    (pycache / "cache.pyc").write_bytes(b"pyc")

    ds_store = macos_dir / ".DS_Store"
    ds_store.write_bytes(b"ds_store")

    removidos = sanitizar_bundle_para_codesign(app_dir, dry_run=False)

    assert not dist_info.exists()
    assert not egg_info.exists()
    assert not pycache.exists()
    assert not ds_store.exists()
    assert (macos_dir / "EditorAresta").exists()
    assert len(removidos) >= 4


def test_sanitizar_bundle_para_codesign_dry_run_nao_deleta_arquivos(tmp_path: Path) -> None:
    """Valida que em modo dry_run a sanitização identifica os itens sem removê-los do disco."""
    app_dir = tmp_path / "EditorAresta.app"
    macos_dir = app_dir / "Contents" / "MacOS"
    macos_dir.mkdir(parents=True)

    dist_info = macos_dir / "pacote-1.0.0.dist-info"
    dist_info.mkdir()
    (dist_info / "METADATA").write_text("info", encoding="utf-8")

    removidos = sanitizar_bundle_para_codesign(app_dir, dry_run=True)

    assert dist_info.exists()
    assert any("pacote-1.0.0.dist-info" in str(r) for r in removidos)


def test_sanitizar_bundle_para_codesign_executa_xattr_no_darwin(tmp_path: Path) -> None:
    """Valida chamada ao utilitário xattr -cr no macOS."""
    app_dir = tmp_path / "EditorAresta.app"
    app_dir.mkdir()

    fake = ExecutorBuildFake()
    sanitizar_bundle_para_codesign(app_dir, dry_run=False, plataforma="darwin", executor=fake)

    assert len(fake.comandos_executados) == 1
    assert fake.comandos_executados[0][:2] == ["xattr", "-cr"]


def test_sanitizar_bundle_para_codesign_ignora_ausencia_xattr(tmp_path: Path) -> None:
    """Valida tolerância graciosa caso o utilitário xattr não exista no ambiente."""
    app_dir = tmp_path / "EditorAresta.app"
    app_dir.mkdir()

    def lancar_xattr_ausente(
        cmd: list[str],
        cwd: Path | None,
        capturar_saida: bool,
        verificar: bool,
    ) -> subprocess.CompletedProcess[str]:
        del cmd, cwd, capturar_saida, verificar
        raise FileNotFoundError("xattr missing")

    fake = ExecutorBuildFake(manipulador_comando=lancar_xattr_ausente)
    removidos = sanitizar_bundle_para_codesign(
        app_dir, dry_run=False, plataforma="darwin", executor=fake
    )
    assert isinstance(removidos, list)


def test_criar_estrutura_bundle_macos_sanitiza_subcomponentes_automaticamente(
    tmp_path: Path,
) -> None:
    """Valida que criar_estrutura_bundle_macos elimina metadados .dist-info ao montar o bundle."""
    dir_onedir = tmp_path / "onedir"
    dir_onedir.mkdir()
    (dir_onedir / "EditorAresta").write_bytes(b"bin")

    internal_onedir = dir_onedir / "_internal"
    internal_onedir.mkdir()
    dist_info = internal_onedir / "websockets-17.2.dist-info"
    dist_info.mkdir()
    (dist_info / "METADATA").write_text("info", encoding="utf-8")

    dir_app = tmp_path / "EditorAresta.app"

    criar_estrutura_bundle_macos(
        diretorio_origem_onedir=dir_onedir,
        diretorio_destino_app=dir_app,
        versao="0.4.0",
    )

    app_dist_info = dir_app / "Contents" / "MacOS" / "_internal" / "websockets-17.2.dist-info"
    assert not app_dist_info.exists()
    assert (dir_app / "Contents" / "MacOS" / "EditorAresta").exists()


def test_sanitizar_bundle_para_codesign_caminho_inexistente_retorna_vazio(tmp_path: Path) -> None:
    """Valida retorno de lista vazia ao sanitizar caminho inexistente."""
    caminho_inexistente = tmp_path / "NaoExiste.app"
    assert sanitizar_bundle_para_codesign(caminho_inexistente) == []


def test_sanitizar_bundle_para_codesign_remove_arquivos_de_teste_e_pasta_tests(
    tmp_path: Path,
) -> None:
    """Valida que arquivos de teste (*_test.py, conftest.py) e pastas tests são expurgados do bundle."""
    app_dir = tmp_path / "EditorAresta.app"
    macos_dir = app_dir / "Contents" / "MacOS"
    resources_dir = app_dir / "Contents" / "Resources"
    internal_dir = macos_dir / "_internal"
    migracoes_dir = internal_dir / "migracoes"
    tests_dir = internal_dir / "tests"
    migracoes_dir.mkdir(parents=True)
    tests_dir.mkdir(parents=True)

    arquivo_prod = migracoes_dir / "0005_migrar_uids_e_rotulos.py"
    arquivo_prod.write_text("print('migracao')", encoding="utf-8")

    arquivo_teste = migracoes_dir / "0005_migrar_uids_e_rotulos_test.py"
    arquivo_teste.write_text("def test_migracao(): pass", encoding="utf-8")

    conftest = internal_dir / "conftest.py"
    conftest.write_text("# conftest", encoding="utf-8")

    teste_dummy = tests_dir / "test_modulo.py"
    teste_dummy.write_text("def test(): pass", encoding="utf-8")

    removidos = sanitizar_bundle_para_codesign(app_dir, dry_run=False)

    assert not migracoes_dir.exists()
    assert (resources_dir / "migracoes" / "0005_migrar_uids_e_rotulos.py").exists()
    assert not (resources_dir / "migracoes" / "0005_migrar_uids_e_rotulos_test.py").exists()
    assert not arquivo_teste.exists()
    assert not conftest.exists()
    assert not tests_dir.exists()
    assert any("0005_migrar_uids_e_rotulos_test.py" in str(r) for r in removidos)
    assert any("conftest.py" in str(r) for r in removidos)


def test_sanitizar_bundle_para_codesign_remove_permissao_execucao_de_arquivos_comuns(
    tmp_path: Path,
) -> None:
    """Valida que arquivos não-binários perdem o bit executável (+x) e tolera OSError em chmod."""
    app_dir = tmp_path / "EditorAresta.app"
    macos_dir = app_dir / "Contents" / "MacOS"
    internal_dir = macos_dir / "_internal"
    internal_dir.mkdir(parents=True)

    (internal_dir / "dados.txt").write_text("dados", encoding="utf-8")
    (macos_dir / "EditorAresta").write_bytes(b"binario_mach_o")

    fs_ok = _OperacoesFsBundleTeste(modos_por_nome={"dados.txt": 0o100755})
    sanitizar_bundle_para_codesign(app_dir, dry_run=False, operacoes_fs=fs_ok)
    assert any(p.name == "dados.txt" for p in fs_ok.chmod_chamados)

    fs_erro = _OperacoesFsBundleTeste(modos_por_nome={"dados.txt": 0o100755}, falhar_chmod=True)
    sanitizar_bundle_para_codesign(app_dir, dry_run=False, operacoes_fs=fs_erro)
    assert any(p.name == "dados.txt" for p in fs_erro.chmod_chamados)


def test_assinar_bundle_macos_assina_executavel_principal_antes_do_bundle(tmp_path: Path) -> None:
    """Valida que o executável principal em Contents/MacOS é assinado individualmente antes do bundle raiz."""
    app_dir = tmp_path / "EditorAresta.app"
    macos_dir = app_dir / "Contents" / "MacOS"
    macos_dir.mkdir(parents=True)
    (macos_dir / "EditorAresta").write_bytes(b"binario_executavel")

    fake = ExecutorBuildFake()
    comandos = assinar_bundle_macos(
        caminho_app=app_dir,
        identidade_assinatura="Developer ID",
        dry_run=False,
        executor=fake,
    )

    cmd_executavel = next((c for c in comandos if c.endswith("EditorAresta")), None)
    cmd_app = next((c for c in comandos if c.endswith("EditorAresta.app")), None)

    assert cmd_executavel is not None, (
        "Executável principal Contents/MacOS/EditorAresta deve ser assinado."
    )
    assert cmd_app is not None, "Bundle EditorAresta.app raiz deve ser assinado."
    assert comandos.index(cmd_executavel) < comandos.index(cmd_app), (
        "O executável principal deve ser assinado ANTES do bundle pai."
    )


def test_eh_binario_mach_o(tmp_path: Path) -> None:
    """Valida identificação de binários Mach-O por assinatura magic bytes de 4 bytes."""
    arq_macho_64 = tmp_path / "bin_macho_64"
    arq_macho_64.write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 20)

    arq_macho_fat = tmp_path / "bin_macho_fat"
    arq_macho_fat.write_bytes(b"\xca\xfe\xba\xbe" + b"\x00" * 20)

    arq_texto = tmp_path / "script.py"
    arq_texto.write_text("print(1)", encoding="utf-8")

    arq_curto = tmp_path / "curto"
    arq_curto.write_bytes(b"\x01\x02")

    pasta = tmp_path / "subpasta"
    pasta.mkdir()

    assert eh_binario_mach_o(arq_macho_64) is True
    assert eh_binario_mach_o(arq_macho_fat) is True
    assert eh_binario_mach_o(arq_texto) is False
    assert eh_binario_mach_o(arq_curto) is False
    assert eh_binario_mach_o(pasta) is False
    assert eh_binario_mach_o(tmp_path / "inexistente") is False


def test_sanitizar_bundle_para_codesign_move_migracoes_e_preserva_fontes_py(
    tmp_path: Path,
) -> None:
    """Valida que a pasta migracoes é movida de Contents/MacOS/_internal para Contents/Resources preservando .py."""
    app_dir = tmp_path / "EditorAresta.app"
    migracoes_macos = app_dir / "Contents" / "MacOS" / "_internal" / "migracoes"
    migracoes_macos.mkdir(parents=True)

    script_migracao = migracoes_macos / "0003_migrar_mapas_gerais.py"
    script_migracao.write_text("MIGRATION_ID = 3\ndef migrar(c): pass\n", encoding="utf-8")

    removidos = sanitizar_bundle_para_codesign(app_dir, dry_run=False)

    assert not migracoes_macos.exists(), "migracoes não pode ficar em Contents/MacOS/_internal"
    destino_resources = (
        app_dir / "Contents" / "Resources" / "migracoes" / "0003_migrar_mapas_gerais.py"
    )
    destino_resources_pyc = (
        app_dir / "Contents" / "Resources" / "migracoes" / "0003_migrar_mapas_gerais.pyc"
    )
    assert destino_resources.exists()
    assert destino_resources_pyc.exists()
    assert "MIGRATION_ID = 3" in destino_resources.read_text(encoding="utf-8")
    assert any("migracoes" in str(r) for r in removidos)


def test_precompilar_scripts_para_bytecode_sucesso(tmp_path: Path) -> None:
    """Valida que scripts .py são compilados para .pyc preservando os fontes e ignorando testes."""
    pasta = tmp_path / "scripts"
    pasta.mkdir()

    script_prod = pasta / "0001_migracao.py"
    script_prod.write_text("def migrar(): pass\n", encoding="utf-8")

    script_teste = pasta / "0001_migracao_test.py"
    script_teste.write_text("def test_migrar(): pass\n", encoding="utf-8")

    compilados = precompilar_scripts_para_bytecode(pasta)

    assert (pasta / "0001_migracao.py").exists()
    assert (pasta / "0001_migracao.pyc").exists()
    assert not (pasta / "0001_migracao_test.pyc").exists()
    assert (pasta / "0001_migracao.pyc") in compilados


def test_precompilar_scripts_para_bytecode_diretorio_inexistente(tmp_path: Path) -> None:
    """Valida retorno de lista vazia para diretório inexistente."""
    assert precompilar_scripts_para_bytecode(tmp_path / "inexistente") == []


def test_precompilar_scripts_para_bytecode_trata_erros(tmp_path: Path) -> None:
    """Valida tratamento resiliente para PyCompileError (sintaxe inválida) e OSError (diretório .py)."""
    pasta = tmp_path / "scripts"
    pasta.mkdir()
    (pasta / "erro_sintaxe.py").write_text("def quebrado(:\n", encoding="utf-8")
    (pasta / "diretorio_falso.py").mkdir()

    assert precompilar_scripts_para_bytecode(pasta) == []


def test_sanitizar_bundle_para_codesign_remove_scripts_soltos_em_contents_macos(
    tmp_path: Path,
) -> None:
    """Valida que scripts .py e .pyc residuais soltos em Contents/MacOS são removidos."""
    app_dir = tmp_path / "EditorAresta.app"
    macos_dir = app_dir / "Contents" / "MacOS"
    macos_dir.mkdir(parents=True)

    script_solto = macos_dir / "script_residual.py"
    script_solto.write_text("print(1)", encoding="utf-8")
    pyc_solto = macos_dir / "bytecode_residual.pyc"
    pyc_solto.write_bytes(b"pyc")

    removidos = sanitizar_bundle_para_codesign(app_dir, dry_run=False)

    assert not script_solto.exists()
    assert not pyc_solto.exists()
    assert any("script_residual.py" in str(r) for r in removidos)
    assert any("bytecode_residual.pyc" in str(r) for r in removidos)


def test_sanitizar_bundle_para_codesign_remove_arquivos_ico_e_artefatos_windows(
    tmp_path: Path,
) -> None:
    """Valida que arquivos .ico, .exe, .bat e .cmd do ecossistema Windows são removidos."""
    app_dir = tmp_path / "EditorAresta.app"
    internal_dir = app_dir / "Contents" / "MacOS" / "_internal"
    recursos_dir = internal_dir / "recursos"
    recursos_dir.mkdir(parents=True)

    ico_raiz = internal_dir / "logo.ico"
    ico_raiz.write_bytes(b"\x00\x00\x01\x00")
    ico_recursos = recursos_dir / "logo.ico"
    ico_recursos.write_bytes(b"\x00\x00\x01\x00")
    bat_arquivo = internal_dir / "script.bat"
    bat_arquivo.write_text("@echo off", encoding="utf-8")
    png_recursos = recursos_dir / "logo_app.png"
    png_recursos.write_bytes(b"\x89PNG")

    removidos = sanitizar_bundle_para_codesign(app_dir, dry_run=False)

    assert not ico_raiz.exists()
    assert not ico_recursos.exists()
    assert not bat_arquivo.exists()
    assert (app_dir / "Contents" / "Resources" / "_internal" / "recursos" / "logo_app.png").exists()
    assert any("logo.ico" in str(r) for r in removidos)
    assert any("script.bat" in str(r) for r in removidos)


def test_criar_estrutura_bundle_macos_move_migracoes_para_contents_resources(
    tmp_path: Path,
) -> None:
    """Valida que criar_estrutura_bundle_macos posiciona a pasta migracoes em Contents/Resources."""
    dir_onedir = tmp_path / "EditorAresta_onedir"
    dir_onedir.mkdir()
    (dir_onedir / "EditorAresta").write_bytes(b"binario")
    migracoes_onedir = dir_onedir / "_internal" / "migracoes"
    migracoes_onedir.mkdir(parents=True)
    (migracoes_onedir / "0001_migrar.py").write_text("print('m')", encoding="utf-8")

    dir_app = tmp_path / "EditorAresta.app"

    criar_estrutura_bundle_macos(
        diretorio_origem_onedir=dir_onedir,
        diretorio_destino_app=dir_app,
        versao="0.4.0",
    )

    assert not (dir_app / "Contents" / "MacOS" / "_internal" / "migracoes").exists()
    assert (dir_app / "Contents" / "Resources" / "migracoes" / "0001_migrar.py").exists()
    assert (dir_app / "Contents" / "Resources" / "migracoes" / "0001_migrar.pyc").exists()


def test_sanitizar_bundle_para_codesign_movimentacao_migracoes_trata_oserror(
    tmp_path: Path,
) -> None:
    """Valida tratamento defensivo de falha de IO ao mover _internal/migracoes."""
    app_dir = tmp_path / "EditorAresta.app"
    migracoes_macos = app_dir / "Contents" / "MacOS" / "_internal" / "migracoes"
    migracoes_macos.mkdir(parents=True)

    fs_erro = _OperacoesFsBundleTeste(falhar_mover=True)
    removidos = sanitizar_bundle_para_codesign(app_dir, dry_run=False, operacoes_fs=fs_erro)
    assert isinstance(removidos, list)


def test_assinar_bundle_macos_detecta_binario_macho_por_magic_bytes(tmp_path: Path) -> None:
    """Valida que binários Mach-O sem extensão .dylib/.so dentro de _internal são assinados."""
    app_dir = tmp_path / "EditorAresta.app"
    internal_bin_dir = app_dir / "Contents" / "MacOS" / "_internal" / "bin"
    internal_bin_dir.mkdir(parents=True)

    bin_auxiliar = internal_bin_dir / "python_helper"
    bin_auxiliar.write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 30)

    executavel_principal = app_dir / "Contents" / "MacOS" / "EditorAresta"
    executavel_principal.write_bytes(b"binario_executavel")

    fake = ExecutorBuildFake()
    comandos = assinar_bundle_macos(
        caminho_app=app_dir,
        identidade_assinatura="Developer ID",
        dry_run=False,
        executor=fake,
    )

    assert any("python_helper" in cmd for cmd in comandos), (
        "Binário Mach-O auxiliar deve ser assinado"
    )
    assert len(fake.comandos_executados) >= 3


def test_eh_binario_mach_o_captura_oserror(tmp_path: Path) -> None:
    """Valida que falha de IO ao ler cabeçalho retorna False."""
    arquivo = tmp_path / "arquivo_com_erro"
    arquivo.write_bytes(b"1234")

    def leitor_falho(caminho: Path) -> bytes:
        del caminho
        raise OSError("Erro de permissao")

    assert eh_binario_mach_o(arquivo, leitor_cabecalho=leitor_falho) is False


def test_assinar_bundle_macos_ignora_symlinks(tmp_path: Path) -> None:
    """Valida que links simbólicos reais não são adicionados na lista de binários a assinar."""
    app_dir = tmp_path / "EditorAresta.app"
    internal_bin_dir = app_dir / "Contents" / "MacOS" / "_internal"
    internal_bin_dir.mkdir(parents=True)

    arquivo_dylib = internal_bin_dir / "libreal.dylib"
    arquivo_dylib.write_bytes(b"real")

    symlink_dylib = internal_bin_dir / "liblink.dylib"
    symlink_dylib.symlink_to(arquivo_dylib)

    comandos = assinar_bundle_macos(
        caminho_app=app_dir,
        identidade_assinatura="Dev",
        dry_run=True,
    )

    assert any("libreal.dylib" in c for c in comandos)
    assert not any("liblink.dylib" in c for c in comandos)


def test_assinar_bundle_macos_assina_frameworks_aninhados_como_bundle_e_nao_binarios_internos(
    tmp_path: Path,
) -> None:
    """Valida que frameworks aninhados são assinados no nível do diretório e não seus binários internos soltos."""
    app_dir = tmp_path / "EditorAresta.app"
    macos_dir = app_dir / "Contents" / "MacOS"
    macos_dir.mkdir(parents=True)
    (macos_dir / "EditorAresta").write_bytes(b"binario_executavel")

    frameworks_dir = app_dir / "Contents" / "Frameworks" / "Sparkle.framework"
    frameworks_dir.mkdir(parents=True)
    (frameworks_dir / "Sparkle").write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 20)

    qt_framework_dir = macos_dir / "_internal" / "PySide6" / "Qt" / "lib" / "QtGui.framework"
    versoes_a_dir = qt_framework_dir / "Versions" / "A"
    versoes_a_dir.mkdir(parents=True)
    binario_qtgui = versoes_a_dir / "QtGui"
    binario_qtgui.write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 20)

    comandos = assinar_bundle_macos(
        caminho_app=app_dir,
        identidade_assinatura="Developer ID",
        dry_run=True,
    )

    assert not any(str(binario_qtgui) in cmd for cmd in comandos)
    cmd_qtgui_fw = next((cmd for cmd in comandos if cmd.endswith(str(qt_framework_dir))), None)
    cmd_sparkle_fw = next((cmd for cmd in comandos if cmd.endswith(str(frameworks_dir))), None)

    assert cmd_qtgui_fw is not None
    assert cmd_sparkle_fw is not None

    idx_qtgui = comandos.index(cmd_qtgui_fw)
    cmd_app = next(cmd for cmd in comandos if cmd.endswith(str(app_dir)))
    assert idx_qtgui < comandos.index(cmd_app)


def test_sanitizar_bundle_para_codesign_preserva_executavel_de_binario_macho_e_arquivos_em_framework(
    tmp_path: Path,
) -> None:
    """Valida que binários Mach-O e arquivos dentro de .framework não perdem a permissão de execução."""
    app_dir = tmp_path / "EditorAresta.app"
    macos_dir = app_dir / "Contents" / "MacOS"
    internal_dir = macos_dir / "_internal"
    internal_dir.mkdir(parents=True)

    bin_macho = internal_dir / "executavel_auxiliar"
    bin_macho.write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 20)

    framework_dir = internal_dir / "Meu.framework"
    framework_dir.mkdir()
    bin_fw = framework_dir / "Meu"
    bin_fw.write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 20)

    arquivo_txt = internal_dir / "readme.txt"
    arquivo_txt.write_text("texto", encoding="utf-8")

    fs_teste = _OperacoesFsBundleTeste(
        modos_por_nome={
            "readme.txt": 0o100755,
            "executavel_auxiliar": 0o100755,
            "Meu": 0o100755,
        }
    )
    sanitizar_bundle_para_codesign(app_dir, dry_run=False, operacoes_fs=fs_teste)

    nomes_chmod = [p.name for p in fs_teste.chmod_chamados]
    assert "executavel_auxiliar" not in nomes_chmod
    assert "Meu" not in nomes_chmod
    assert "readme.txt" in nomes_chmod


def test_criar_estrutura_bundle_macos_preserva_symlinks(tmp_path: Path) -> None:
    """Valida que a cópia de diretórios onedir preserva links simbólicos reais no destino."""
    dir_onedir = tmp_path / "EditorAresta_onedir"
    dir_onedir.mkdir()
    subpasta = dir_onedir / "subpasta"
    subpasta.mkdir()
    item_real = subpasta / "item.txt"
    item_real.write_text("item", encoding="utf-8")
    link_item = subpasta / "link.txt"
    link_item.symlink_to(item_real)

    dir_saida_app = tmp_path / "EditorAresta.app"

    criar_estrutura_bundle_macos(
        diretorio_origem_onedir=dir_onedir,
        diretorio_destino_app=dir_saida_app,
        versao="0.4.0",
    )

    assert (dir_saida_app / "Contents" / "MacOS" / "subpasta" / "link.txt").is_symlink()


def test_criar_estrutura_bundle_macos_trata_oserror_ao_criar_symlink(
    tmp_path: Path,
) -> None:
    """Valida que falha em criar_symlink não impede a criação do bundle."""
    dir_origem = tmp_path / "origem_onedir"
    (dir_origem / "_internal").mkdir(parents=True)
    (dir_origem / "_internal" / "lib.so").write_bytes(b"so")
    dir_destino = tmp_path / "EditorAresta.app"

    fs_erro = _OperacoesFsBundleTeste(falhar_symlink=True)
    criar_estrutura_bundle_macos(
        diretorio_origem_onedir=dir_origem,
        diretorio_destino_app=dir_destino,
        versao="0.4.0",
        operacoes_fs=fs_erro,
    )
    assert (dir_destino / "Contents" / "Resources" / "_internal" / "lib.so").exists()


def test_sanitizar_bundle_para_codesign_limpa_internal_resources_se_ja_existente(
    tmp_path: Path,
) -> None:
    """Valida limpeza de Contents/Resources/_internal existente ao mover a pasta física de Contents/MacOS."""
    app_dir = tmp_path / "EditorAresta.app"
    macos_internal = app_dir / "Contents" / "MacOS" / "_internal"
    macos_internal.mkdir(parents=True)
    (macos_internal / "novo.txt").write_text("novo", encoding="utf-8")

    resources_internal = app_dir / "Contents" / "Resources" / "_internal"
    resources_internal.mkdir(parents=True)
    (resources_internal / "antigo.txt").write_text("antigo", encoding="utf-8")

    sanitizar_bundle_para_codesign(app_dir, dry_run=False)

    assert (app_dir / "Contents" / "Resources" / "_internal" / "novo.txt").exists()
    assert not (app_dir / "Contents" / "Resources" / "_internal" / "antigo.txt").exists()


def test_sanitizar_bundle_para_codesign_trata_oserror_ao_criar_symlink(
    tmp_path: Path,
) -> None:
    """Valida tratamento seguro de OSError ao criar symlink em sanitizar_bundle_para_codesign."""
    app_dir = tmp_path / "EditorAresta.app"
    macos_internal = app_dir / "Contents" / "MacOS" / "_internal"
    macos_internal.mkdir(parents=True)
    (macos_internal / "lib.so").write_bytes(b"so")

    fs_erro = _OperacoesFsBundleTeste(falhar_symlink=True)
    sanitizar_bundle_para_codesign(app_dir, dry_run=False, operacoes_fs=fs_erro)

    assert (app_dir / "Contents" / "Resources" / "_internal" / "lib.so").exists()


def test_sanitizar_bundle_para_codesign_remove_migracoes_internal_se_resources_migracoes_ja_existe(
    tmp_path: Path,
) -> None:
    """Valida remoção de migracoes em _internal quando Contents/Resources/migracoes já existir."""
    app_dir = tmp_path / "EditorAresta.app"
    internal_migracoes = app_dir / "Contents" / "Resources" / "_internal" / "migracoes"
    internal_migracoes.mkdir(parents=True)
    (internal_migracoes / "migracao.py").write_text("pass", encoding="utf-8")

    resources_migracoes = app_dir / "Contents" / "Resources" / "migracoes"
    resources_migracoes.mkdir(parents=True)
    (resources_migracoes / "original.py").write_text("pass", encoding="utf-8")

    sanitizar_bundle_para_codesign(app_dir, dry_run=False)

    assert not internal_migracoes.exists()
    assert (resources_migracoes / "original.py").exists()


def test_inspecionar_itens_inesperados_macos_diretorio_inexistente(
    tmp_path: Path,
) -> None:
    """Valida retorno vazio caso Contents/MacOS não exista."""
    app_dir = tmp_path / "EditorAresta.app"
    assert inspecionar_itens_inesperados_macos(app_dir) == []


def test_inspecionar_itens_inesperados_macos_bundle_valido(tmp_path: Path, capsys: Any) -> None:
    """Valida retorno vazio quando Contents/MacOS contém apenas o executável principal e symlink _internal."""
    app_dir = tmp_path / "EditorAresta.app"
    macos_dir = app_dir / "Contents" / "MacOS"
    macos_dir.mkdir(parents=True)
    (macos_dir / "EditorAresta").write_bytes(b"binario")

    resources_dir = app_dir / "Contents" / "Resources" / "_internal"
    resources_dir.mkdir(parents=True)
    (macos_dir / "_internal").symlink_to(
        str(resources_dir.resolve())
        if sys.platform.startswith("win")
        else "../Resources/_internal",
        target_is_directory=True,
    )

    inesperados = inspecionar_itens_inesperados_macos(app_dir)
    assert inesperados == []

    saida = capsys.readouterr().out
    assert "EditorAresta" in saida
    assert "symlink" in saida
    assert "Nenhum arquivo ou pasta física inesperada" in saida


def test_inspecionar_itens_inesperados_macos_detecta_arquivos_e_pastas_indevidos(
    tmp_path: Path, capsys: Any
) -> None:
    """Valida detecção e impressão detalhada de arquivos e pastas físicas indesejadas em Contents/MacOS."""
    app_dir = tmp_path / "EditorAresta.app"
    macos_dir = app_dir / "Contents" / "MacOS"
    internal_dir = macos_dir / "_internal"
    internal_dir.mkdir(parents=True)
    (macos_dir / "EditorAresta").write_bytes(b"binario")
    arquivo_intruso = internal_dir / "models.bin"
    arquivo_intruso.write_bytes(b"dados")
    script_intruso = macos_dir / "logo.ico"
    script_intruso.write_bytes(b"icone")

    inesperados = inspecionar_itens_inesperados_macos(app_dir)

    assert internal_dir in inesperados
    assert arquivo_intruso in inesperados
    assert script_intruso in inesperados

    saida = capsys.readouterr().out
    assert "ARQUIVO INESPERADO" in saida
    assert "PASTA INESPERADA" in saida
    assert "models.bin" in saida
    assert "logo.ico" in saida
    assert "Total de 3 itens inesperados" in saida


def test_assinar_dmg_macos_dry_run_e_execucao(tmp_path: Path) -> None:
    """Valida o comando de assinatura codesign aplicado diretamente ao arquivo .dmg."""
    dmg = tmp_path / "EditorAresta.dmg"
    dmg.write_bytes(b"dmg")

    fake_dry = ExecutorBuildFake()
    comandos_dry = assinar_dmg_macos(
        dmg, "Developer ID Application: Aresta", dry_run=True, executor=fake_dry
    )
    assert len(comandos_dry) == 1
    assert fake_dry.comandos_executados == []
    assert "codesign --force --timestamp --sign" in comandos_dry[0]
    assert str(dmg) in comandos_dry[0]

    fake_real = ExecutorBuildFake()
    comandos_real = assinar_dmg_macos(
        dmg, "Developer ID Application: Aresta", dry_run=False, executor=fake_real
    )
    assert len(comandos_real) == 1
    assert len(fake_real.comandos_executados) == 1


def test_entitlements_padrao_macos() -> None:
    """Valida a presença de entitlements necessários para Hardened Runtime do PySide6/CPython."""
    assert "<key>com.apple.security.cs.allow-jit</key>" in ENTITLEMENTS_PADRAO_MACOS
    assert (
        "<key>com.apple.security.cs.allow-unsigned-executable-memory</key>"
        in ENTITLEMENTS_PADRAO_MACOS
    )
    assert (
        "<key>com.apple.security.cs.disable-library-validation</key>" in ENTITLEMENTS_PADRAO_MACOS
    )


def test_notarizar_dmg_macos_status_invalid_busca_log_e_lanca_erro(
    tmp_path: Path, capsys: Any
) -> None:
    """Valida que quando a Apple retorna Invalid, o log de auditoria é consultado e um erro é lançado."""
    dmg = tmp_path / "EditorAresta.dmg"
    dmg.write_bytes(b"dmg")

    fake = ExecutorBuildFake()
    fake.enfileirar_resposta_comando(
        returncode=0,
        stdout='{"id": "70a48d46-b66b", "status": "Invalid", "message": "Processing complete"}',
    )
    fake.enfileirar_resposta_comando(
        returncode=0,
        stdout='{"issues": [{"message": "The binary is not signed with a valid Developer ID certificate"}]}',
    )

    with pytest.raises(
        RuntimeError,
        match="A notarização Apple da imagem DMG falhou com status 'Invalid'",
    ):
        notarizar_dmg_macos(
            caminho_dmg=dmg,
            profile="MEU_PERFIL",
            dry_run=False,
            executor=fake,
        )

    assert len(fake.comandos_executados) == 2
    cmd_log = fake.comandos_executados[1]
    assert "notarytool" in cmd_log
    assert "log" in cmd_log
    assert "70a48d46-b66b" in cmd_log

    saida = capsys.readouterr().out
    assert "RELATÓRIO DE AUDITORIA APPLE" in saida
    assert "The binary is not signed with a valid Developer ID certificate" in saida


def test_notarizar_dmg_macos_saida_texto_invalido_busca_log_e_lanca_erro(
    tmp_path: Path,
) -> None:
    """Valida tratamento quando a saída do notarytool não é JSON puro mas contém status Invalid e id."""
    dmg = tmp_path / "EditorAresta.dmg"
    dmg.write_bytes(b"dmg")

    fake = ExecutorBuildFake()
    fake.enfileirar_resposta_comando(
        returncode=0,
        stdout="Submission ID received\n  id: 1111-2222\nstatus: Invalid",
    )
    fake.enfileirar_resposta_comando(
        returncode=0,
        stdout="Erro no DMG",
        stderr="Detalhes no stderr",
    )

    with pytest.raises(RuntimeError, match="A notarização Apple da imagem DMG falhou"):
        notarizar_dmg_macos(
            caminho_dmg=dmg,
            apple_id="a@b.com",
            app_password="pwd",
            team_id="T1",
            dry_run=False,
            executor=fake,
        )


def test_notarizar_dmg_macos_saida_texto_accepted(tmp_path: Path) -> None:
    """Valida fluxo de sucesso quando a saída do notarytool não é JSON puro mas contém status: Accepted."""
    dmg = tmp_path / "EditorAresta.dmg"
    dmg.write_bytes(b"dmg")

    fake = ExecutorBuildFake()
    fake.enfileirar_resposta_comando(
        returncode=0,
        stdout="Submission ID received\n  id: 1111-2222\nstatus: Accepted",
    )
    fake.enfileirar_resposta_comando(returncode=0)

    notarizar_dmg_macos(
        caminho_dmg=dmg,
        profile="MEU_PERFIL",
        dry_run=False,
        executor=fake,
    )
    assert len(fake.comandos_executados) == 2


def test_assinar_bundle_macos_assina_subcomponentes_do_sparkle_inside_out(
    tmp_path: Path,
) -> None:
    """Valida assinatura recursiva de sub-bundles e executáveis do Sparkle.framework (inside-out)."""
    app_dir = tmp_path / "EditorAresta.app"
    macos_dir = app_dir / "Contents" / "MacOS"
    macos_dir.mkdir(parents=True)
    (macos_dir / "EditorAresta").write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 20)

    sparkle_dir = app_dir / "Contents" / "Frameworks" / "Sparkle.framework"
    versoes_b = sparkle_dir / "Versions" / "B"
    versoes_b.mkdir(parents=True)

    (versoes_b / "Sparkle").write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 20)
    autoupdate = versoes_b / "Autoupdate"
    autoupdate.write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 20)

    updater_macos = versoes_b / "Updater.app" / "Contents" / "MacOS"
    updater_macos.mkdir(parents=True)
    updater_bin = updater_macos / "Updater"
    updater_bin.write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 20)

    downloader_macos = versoes_b / "XPCServices" / "Downloader.xpc" / "Contents" / "MacOS"
    downloader_macos.mkdir(parents=True)
    downloader_bin = downloader_macos / "Downloader"
    downloader_bin.write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 20)

    installer_macos = versoes_b / "XPCServices" / "Installer.xpc" / "Contents" / "MacOS"
    installer_macos.mkdir(parents=True)
    installer_bin = installer_macos / "Installer"
    installer_bin.write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 20)

    comandos = assinar_bundle_macos(
        caminho_app=app_dir,
        identidade_assinatura="Developer ID Application: Aresta",
        dry_run=True,
    )

    cmd_downloader_bin = next((c for c in comandos if c.endswith(str(downloader_bin))), None)
    cmd_downloader_bundle = next(
        (c for c in comandos if c.endswith(str(downloader_macos.parent.parent))),
        None,
    )
    cmd_installer_bin = next((c for c in comandos if c.endswith(str(installer_bin))), None)
    cmd_installer_bundle = next(
        (c for c in comandos if c.endswith(str(installer_macos.parent.parent))),
        None,
    )
    cmd_updater_bin = next((c for c in comandos if c.endswith(str(updater_bin))), None)
    cmd_updater_bundle = next(
        (c for c in comandos if c.endswith(str(updater_macos.parent.parent))),
        None,
    )
    cmd_autoupdate = next((c for c in comandos if c.endswith(str(autoupdate))), None)
    cmd_sparkle_fw = next((c for c in comandos if c.endswith(str(sparkle_dir))), None)

    assert cmd_downloader_bin is not None
    assert cmd_downloader_bundle is not None
    assert cmd_installer_bin is not None
    assert cmd_installer_bundle is not None
    assert cmd_updater_bin is not None
    assert cmd_updater_bundle is not None
    assert cmd_autoupdate is not None
    assert cmd_sparkle_fw is not None

    idx_sparkle = comandos.index(cmd_sparkle_fw)
    assert comandos.index(cmd_downloader_bin) < idx_sparkle
    assert comandos.index(cmd_downloader_bundle) < idx_sparkle
    assert comandos.index(cmd_installer_bin) < idx_sparkle
    assert comandos.index(cmd_installer_bundle) < idx_sparkle
    assert comandos.index(cmd_updater_bin) < idx_sparkle
    assert comandos.index(cmd_updater_bundle) < idx_sparkle
    assert comandos.index(cmd_autoupdate) < idx_sparkle


def test_assinar_subcomponentes_de_framework_execucao_real(
    tmp_path: Path,
) -> None:
    """Valida execução real (ExecutorBuildFake) de assinar_subcomponentes_de_framework."""
    sparkle_dir = tmp_path / "Sparkle.framework"
    versoes_b = sparkle_dir / "Versions" / "B"
    versoes_b.mkdir(parents=True)

    autoupdate = versoes_b / "Autoupdate"
    autoupdate.write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 20)

    updater_macos = versoes_b / "Updater.app" / "Contents" / "MacOS"
    updater_macos.mkdir(parents=True)
    (updater_macos / "Updater").write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 20)
    (updater_macos.parent / "Resources").mkdir()
    (updater_macos.parent / "Resources" / "script.bin").write_bytes(
        b"\xcf\xfa\xed\xfe" + b"\x00" * 20
    )

    downloader_macos = versoes_b / "XPCServices" / "Downloader.xpc" / "Contents" / "MacOS"
    downloader_macos.mkdir(parents=True)
    (downloader_macos / "Downloader").write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 20)

    fake = ExecutorBuildFake()
    comandos = assinar_subcomponentes_de_framework(
        caminho_framework=sparkle_dir,
        cmd_base=["codesign", "--sign", "DevID"],
        dry_run=False,
        executor=fake,
    )
    assert len(fake.comandos_executados) >= 5
    assert len(comandos) >= 5


def test_criar_estrutura_bundle_macos_usa_app_nativo_pyinstaller_preservando_frameworks_python(
    tmp_path: Path,
) -> None:
    """
    Garante que quando PyInstaller 6 gera EditorAresta.app nativamente via BUNDLE() ao lado do onedir,
    criar_estrutura_bundle_macos preserva Contents/Frameworks/Python, mantém metadados .dist-info em
    Contents/Resources, ignora symlinks válidos e remove symlinks órfãos.
    """
    dist_dir = tmp_path / "dist"
    onedir_dir = dist_dir / "EditorAresta"
    onedir_dir.mkdir(parents=True)
    (onedir_dir / "EditorAresta").write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 20)

    app_nativo = dist_dir / "EditorAresta.app"
    macos_src = app_nativo / "Contents" / "MacOS"
    fw_src = app_nativo / "Contents" / "Frameworks"
    res_src = app_nativo / "Contents" / "Resources"
    macos_src.mkdir(parents=True)
    fw_src.mkdir(parents=True)
    res_src.mkdir(parents=True)

    exe_src = macos_src / "EditorAresta"
    exe_src.write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 20)
    exe_src.chmod(0o755)
    (fw_src / "Python").write_bytes(b"\xcf\xfa\xed\xfe" + b"\x00" * 20)
    (fw_src / "base_library.zip").write_bytes(b"PK\x03\x04")

    dist_info_res = res_src / "keyring-25.6.0.dist-info"
    dist_info_res.mkdir()
    (dist_info_res / "METADATA").write_text("Name: keyring\n", encoding="utf-8")
    migracoes_res = res_src / "migracoes"
    migracoes_res.mkdir()
    (migracoes_res / "m001.py").write_text("VERSAO = 1\n", encoding="utf-8")

    suporta_symlink = True
    try:
        (macos_src / "logo.icns").symlink_to(
            str(res_src / "logo_alvo.icns") if os.name == "nt" else "../Resources/logo_alvo.icns"
        )
        (res_src / "logo_alvo.icns").write_bytes(b"icns")
        (fw_src / "pasta_link").symlink_to(
            str(dist_info_res) if os.name == "nt" else "../Resources/keyring-25.6.0.dist-info",
            target_is_directory=True,
        )
        (fw_src / "link_orfao.so").symlink_to("inexistente_absoluto.so")
    except OSError:
        suporta_symlink = False

    destino_app = tmp_path / "saida" / "EditorAresta.app"
    criar_estrutura_bundle_macos(
        diretorio_origem_onedir=onedir_dir,
        diretorio_destino_app=destino_app,
        versao="0.6.4",
    )

    assert (destino_app / "Contents" / "Frameworks" / "Python").is_file()
    assert (destino_app / "Contents" / "Resources" / "keyring-25.6.0.dist-info").is_dir()
    assert (destino_app / "Contents" / "Resources" / "migracoes" / "m001.pyc").is_file()
    assert "0.6.4" in (destino_app / "Contents" / "Info.plist").read_text(encoding="utf-8")

    comandos = assinar_bundle_macos(
        caminho_app=destino_app,
        identidade_assinatura="Developer ID Application",
        dry_run=True,
    )
    assert not any(c.endswith("logo.icns") for c in comandos)

    itens_inesperados = inspecionar_itens_inesperados_macos(destino_app)
    assert itens_inesperados == []

    if suporta_symlink:
        assert not (destino_app / "Contents" / "Frameworks" / "link_orfao.so").is_symlink()
        assert (destino_app / "Contents" / "Frameworks" / "pasta_link").is_symlink()
