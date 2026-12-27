# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes unitários espelhados para a biblioteca test-only `editor.plataforma.macos.sparkle_fake`."""

from __future__ import annotations

import ctypes
from pathlib import Path

import pytest

from editor.plataforma.macos.sparkle_fake import (
    ProvedorRuntimeSparkleFake,
    RuntimeObjcFake,
    SimboloObjcFake,
)


def test_simbolo_objc_fake_retorno_manipulador_e_erro() -> None:
    """Valida registro de chamadas, atribuição de tipos ctypes, manipulador e erro."""
    simbolo = SimboloObjcFake(retorno=42)
    simbolo.argtypes = [ctypes.c_char_p]
    simbolo.restype = ctypes.c_void_p
    assert simbolo(b"SPUStandardUpdaterController") == 42
    assert simbolo.chamadas == [(b"SPUStandardUpdaterController",)]

    simbolo_fn = SimboloObjcFake(manipulador=lambda a, b: a + b)
    assert simbolo_fn(10, 5) == 15

    simbolo_erro = SimboloObjcFake(erro=RuntimeError("erro objc"))
    with pytest.raises(RuntimeError, match="erro objc"):
        simbolo_erro(1, 2)


def test_runtime_e_provedor_sparkle_fake_comportamentos(tmp_path: Path) -> None:
    """Valida retorno de plataforma, caminhos, carregamento de CDLL e runtime Objective-C."""
    runtime = RuntimeObjcFake(
        classe_retornada=111,
        seletor_retornado=222,
        controlador_retornado=333,
    )
    provedor = ProvedorRuntimeSparkleFake(
        plataforma="darwin",
        executavel=tmp_path / "app",
        framework_sistema=tmp_path / "Sparkle.framework",
        handle_cdll="handle_teste",
        runtime_objc=runtime,
    )

    assert provedor.plataforma_atual() == "darwin"
    assert provedor.caminho_executavel() == tmp_path / "app"
    assert provedor.caminho_framework_sistema() == tmp_path / "Sparkle.framework"
    assert provedor.carregar_cdll("/tmp/Sparkle") == "handle_teste"
    assert provedor.binarios_carregados == ["/tmp/Sparkle"]

    objc = provedor.carregar_runtime_objc()
    assert objc is runtime
    assert objc.objc_getClass(b"Cls") == 111
    assert objc.sel_registerName(b"sel") == 222
    assert objc.objc_msgSend(111, 222) == 333

    provedor_erro = ProvedorRuntimeSparkleFake(
        erro_cdll=OSError("binario invalido"),
        erro_runtime_objc=OSError("libobjc ausente"),
    )
    with pytest.raises(OSError, match="binario invalido"):
        provedor_erro.carregar_cdll("/tmp/Sparkle")
    with pytest.raises(OSError, match="libobjc ausente"):
        provedor_erro.carregar_runtime_objc()
