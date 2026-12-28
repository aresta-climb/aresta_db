# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes comportamentais para a ponte Sparkle Framework em `editor.plataforma.macos.sparkle`,
utilizando `sparkle_fake` sem `unittest.mock`.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from editor.plataforma.macos.sparkle import (
    _ProvedorRuntimeSparkleSistema,
    carregar_biblioteca_sparkle,
    localizar_caminho_sparkle_framework,
    obter_controlador_sparkle,
    solicitar_verificacao_sparkle,
)
from editor.plataforma.macos.sparkle_fake import (
    ProvedorRuntimeSparkleFake,
    RuntimeObjcFake,
)


def _criar_bundle_sparkle(base: Path, *, usar_versions_current: bool = False) -> tuple[Path, Path]:
    """Cria estrutura realista de bundle `.app` contendo `Sparkle.framework` em `tmp_path`."""
    app_dir = base / "EditorAresta.app"
    macos_dir = app_dir / "Contents" / "MacOS"
    fw_dir = app_dir / "Contents" / "Frameworks" / "Sparkle.framework"
    macos_dir.mkdir(parents=True)
    if usar_versions_current:
        binario_dir = fw_dir / "Versions" / "Current"
        binario_dir.mkdir(parents=True)
        (binario_dir / "Sparkle").write_bytes(b"dylib_versioned")
    else:
        fw_dir.mkdir(parents=True)
        (fw_dir / "Sparkle").write_bytes(b"dylib_flat")

    executavel = macos_dir / "EditorAresta"
    executavel.write_bytes(b"binario")
    return executavel, fw_dir


def test_localizar_caminho_sparkle_framework_bundle_sistema_e_inexistente(tmp_path: Path) -> None:
    """Valida a resolução do Sparkle.framework no bundle `.app`, no fallback do sistema e quando ausente."""
    # 1. Presente no bundle .app
    executavel, fw_bundle = _criar_bundle_sparkle(tmp_path / "bundle")
    prov_bundle = ProvedorRuntimeSparkleFake(
        executavel=executavel,
        framework_sistema=tmp_path / "sistema_ausente" / "Sparkle.framework",
    )
    encontrado_bundle = localizar_caminho_sparkle_framework(provedor=prov_bundle)
    assert encontrado_bundle is not None
    assert encontrado_bundle.resolve() == fw_bundle.resolve()

    # 2. Ausente no bundle -> fallback para diretório de sistema
    exe_solto = tmp_path / "solto" / "main.py"
    exe_solto.parent.mkdir(parents=True)
    exe_solto.write_bytes(b"")
    fw_sistema = tmp_path / "Library" / "Frameworks" / "Sparkle.framework"
    fw_sistema.mkdir(parents=True)

    prov_sistema = ProvedorRuntimeSparkleFake(
        executavel=exe_solto,
        framework_sistema=fw_sistema,
    )
    assert localizar_caminho_sparkle_framework(provedor=prov_sistema) == fw_sistema

    # 3. Inexistente no bundle e no sistema -> None
    prov_ausente = ProvedorRuntimeSparkleFake(
        executavel=exe_solto,
        framework_sistema=tmp_path / "nao_existe" / "Sparkle.framework",
    )
    assert localizar_caminho_sparkle_framework(provedor=prov_ausente) is None


def test_carregar_biblioteca_sparkle_plataformas_layouts_e_erros(tmp_path: Path) -> None:
    """Valida guarda de plataforma, layouts plano e Versions/Current, ausência e OSError."""
    # 1. Sistemas não-darwin retornam None sem carregar CDLL
    for plat in ("linux", "win32"):
        prov_nao_mac = ProvedorRuntimeSparkleFake(plataforma=plat)
        assert carregar_biblioteca_sparkle(provedor=prov_nao_mac) is None
        assert prov_nao_mac.binarios_carregados == []

    # 2. Darwin com layout plano (`Sparkle.framework/Sparkle`)
    _, fw_plano = _criar_bundle_sparkle(tmp_path / "plano", usar_versions_current=False)
    handle_plano = object()
    prov_plano = ProvedorRuntimeSparkleFake(plataforma="darwin", handle_cdll=handle_plano)
    assert carregar_biblioteca_sparkle(caminho_framework=fw_plano, provedor=prov_plano) is (
        handle_plano
    )
    assert prov_plano.binarios_carregados == [str(fw_plano / "Sparkle")]

    # 3. Darwin com layout canônico versionado (`Versions/Current/Sparkle`)
    _, fw_versionado = _criar_bundle_sparkle(tmp_path / "versionado", usar_versions_current=True)
    handle_vers = object()
    prov_vers = ProvedorRuntimeSparkleFake(plataforma="darwin", handle_cdll=handle_vers)
    assert carregar_biblioteca_sparkle(caminho_framework=fw_versionado, provedor=prov_vers) is (
        handle_vers
    )
    assert prov_vers.binarios_carregados == [
        str(fw_versionado / "Versions" / "Current" / "Sparkle")
    ]

    # 4. Darwin sem framework localizado -> None
    exe_sem_fw = tmp_path / "sem_fw" / "main.py"
    exe_sem_fw.parent.mkdir(parents=True)
    exe_sem_fw.write_bytes(b"")
    prov_sem_fw = ProvedorRuntimeSparkleFake(
        plataforma="darwin",
        executavel=exe_sem_fw,
        framework_sistema=tmp_path / "inexistente" / "Sparkle.framework",
    )
    assert carregar_biblioteca_sparkle(caminho_framework=None, provedor=prov_sem_fw) is None

    # 5. Darwin com OSError ao carregar binário corrompido -> None
    prov_erro = ProvedorRuntimeSparkleFake(
        plataforma="darwin",
        erro_cdll=OSError("Biblioteca corrompida"),
    )
    assert carregar_biblioteca_sparkle(caminho_framework=fw_plano, provedor=prov_erro) is None


def test_obter_controlador_sparkle_sucesso_ausencias_e_erro(tmp_path: Path) -> None:
    """Valida resolução de SPUStandardUpdaterController e tratamento de ausências/erros Objective-C."""
    executavel, _ = _criar_bundle_sparkle(tmp_path / "ctrl")

    # 1. Sucesso completo
    runtime_ok = RuntimeObjcFake(
        classe_retornada=12345,
        seletor_retornado=67890,
        controlador_retornado=77777,
    )
    prov_ok = ProvedorRuntimeSparkleFake(
        plataforma="darwin",
        executavel=executavel,
        runtime_objc=runtime_ok,
    )
    assert obter_controlador_sparkle(provedor=prov_ok) == 77777
    assert runtime_ok.objc_getClass.chamadas == [(b"SPUStandardUpdaterController",)]
    assert runtime_ok.sel_registerName.chamadas == [(b"sharedUpdaterController",)]
    assert runtime_ok.objc_msgSend.chamadas == [(12345, 67890)]

    # 2. Sem framework disponível -> None
    prov_sem_fw = ProvedorRuntimeSparkleFake(plataforma="linux")
    assert obter_controlador_sparkle(provedor=prov_sem_fw) is None

    # 3. Classe SPUStandardUpdaterController inexistente -> None
    prov_sem_cls = ProvedorRuntimeSparkleFake(
        plataforma="darwin",
        executavel=executavel,
        runtime_objc=RuntimeObjcFake(classe_retornada=None),
    )
    assert obter_controlador_sparkle(provedor=prov_sem_cls) is None

    # 4. Erro de despacho no runtime Objective-C -> None
    prov_erro_dispatch = ProvedorRuntimeSparkleFake(
        plataforma="darwin",
        executavel=executavel,
        runtime_objc=RuntimeObjcFake(erro_msg_send=RuntimeError("Falha de runtime Cocoa")),
    )
    assert obter_controlador_sparkle(provedor=prov_erro_dispatch) is None


def test_solicitar_verificacao_sparkle_sucesso_sem_controlador_e_erro(tmp_path: Path) -> None:
    """Valida invocação de `checkForUpdates:`, resolução automática de controlador e falhas."""
    # 1. Controlador explicitamente informado -> sucesso
    runtime_ok = RuntimeObjcFake(seletor_retornado=55555)
    prov_ok = ProvedorRuntimeSparkleFake(runtime_objc=runtime_ok)
    assert solicitar_verificacao_sparkle(controlador=99999, provedor=prov_ok) is True
    assert runtime_ok.sel_registerName.chamadas == [(b"checkForUpdates:",)]
    assert runtime_ok.objc_msgSend.chamadas == [(99999, 55555, None)]

    # 2. Controlador omitido e resolvido automaticamente pelo bundle
    executavel, _ = _criar_bundle_sparkle(tmp_path / "auto")
    runtime_auto = RuntimeObjcFake(
        classe_retornada=100,
        seletor_retornado=200,
        controlador_retornado=300,
    )
    prov_auto = ProvedorRuntimeSparkleFake(
        plataforma="darwin",
        executavel=executavel,
        runtime_objc=runtime_auto,
    )
    assert solicitar_verificacao_sparkle(controlador=None, provedor=prov_auto) is True
    assert runtime_auto.objc_msgSend.chamadas == [(100, 200), (300, 200, None)]

    # 3. Controlador indisponível -> False
    prov_sem_ctrl = ProvedorRuntimeSparkleFake(plataforma="linux")
    assert solicitar_verificacao_sparkle(controlador=None, provedor=prov_sem_ctrl) is False

    # 4. Erro ao enviar checkForUpdates: -> False
    prov_erro = ProvedorRuntimeSparkleFake(
        runtime_objc=RuntimeObjcFake(erro_msg_send=RuntimeError("Erro de envio de mensagem"))
    )
    assert solicitar_verificacao_sparkle(controlador=12345, provedor=prov_erro) is False


def test_provedor_runtime_sparkle_sistema_real(tmp_path: Path) -> None:
    """Exercita a implementação real `_ProvedorRuntimeSparkleSistema` de forma segura em qualquer SO."""
    prov = _ProvedorRuntimeSparkleSistema()
    assert prov.plataforma_atual() == sys.platform
    assert prov.caminho_executavel() == Path(sys.executable)
    assert prov.caminho_framework_sistema() == Path("/Library/Frameworks/Sparkle.framework")

    # Localização padrão no ambiente de teste não deve falhar
    resultado_loc = localizar_caminho_sparkle_framework()
    assert resultado_loc is None or isinstance(resultado_loc, Path)

    # Carregamento de arquivo inválido via ctypes.CDLL levanta OSError em qualquer SO
    binario_invalido = tmp_path / "invalido.dylib"
    binario_invalido.write_bytes(b"nao-eh-mach-o")
    with pytest.raises(OSError):
        prov.carregar_cdll(str(binario_invalido))

    if sys.platform == "darwin":
        assert prov.carregar_runtime_objc() is not None
    else:
        with pytest.raises(OSError):
            prov.carregar_runtime_objc()
        assert carregar_biblioteca_sparkle() is None
        assert solicitar_verificacao_sparkle() is False
