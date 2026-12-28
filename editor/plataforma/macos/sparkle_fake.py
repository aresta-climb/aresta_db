# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca test-only de Fakes determinísticos para o carregamento do Sparkle.framework
e despacho ao runtime Objective-C em `editor.plataforma.macos.sparkle`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class SimboloObjcFake:
    """
    Dublê determinístico de um ponteiro de função C (`ctypes._FuncPtr`) do `libobjc`.
    Expõe atributos graváveis `argtypes` e `restype` e registra todas as chamadas recebidas.
    """

    def __init__(
        self,
        *,
        retorno: Any = None,
        erro: Exception | None = None,
        manipulador: Callable[..., Any] | None = None,
    ) -> None:
        self.argtypes: list[Any] | None = None
        self.restype: Any = None
        self._retorno: Any = retorno
        self._erro: Exception | None = erro
        self._manipulador: Callable[..., Any] | None = manipulador
        self.chamadas: list[tuple[Any, ...]] = []

    def __call__(self, *args: Any) -> Any:
        self.chamadas.append(args)
        if self._erro is not None:
            raise self._erro
        if self._manipulador is not None:
            return self._manipulador(*args)
        return self._retorno


class RuntimeObjcFake:
    """Dublê determinístico em memória da biblioteca `/usr/lib/libobjc.A.dylib`."""

    def __init__(
        self,
        *,
        classe_retornada: Any = 12345,
        seletor_retornado: Any = 67890,
        controlador_retornado: Any = 99999,
        erro_msg_send: Exception | None = None,
    ) -> None:
        self.objc_getClass: SimboloObjcFake = SimboloObjcFake(retorno=classe_retornada)
        self.sel_registerName: SimboloObjcFake = SimboloObjcFake(retorno=seletor_retornado)
        self.objc_msgSend: SimboloObjcFake = SimboloObjcFake(
            retorno=controlador_retornado,
            erro=erro_msg_send,
        )


@dataclass
class ProvedorRuntimeSparkleFake:
    """Dublê determinístico da fronteira `sys`/`ctypes` usada pela ponte Sparkle."""

    plataforma: str = "darwin"
    executavel: Path = field(
        default_factory=lambda: Path("/Applications/EditorAresta.app/Contents/MacOS/EditorAresta")
    )
    framework_sistema: Path = field(
        default_factory=lambda: Path("/Library/Frameworks/Sparkle.framework")
    )
    handle_cdll: Any = field(default_factory=object)
    erro_cdll: Exception | None = None
    runtime_objc: RuntimeObjcFake = field(default_factory=RuntimeObjcFake)
    erro_runtime_objc: Exception | None = None
    binarios_carregados: list[str] = field(default_factory=list)

    def plataforma_atual(self) -> str:
        return self.plataforma

    def caminho_executavel(self) -> Path:
        return self.executavel

    def caminho_framework_sistema(self) -> Path:
        return self.framework_sistema

    def carregar_cdll(self, caminho_binario: str) -> Any:
        self.binarios_carregados.append(caminho_binario)
        if self.erro_cdll is not None:
            raise self.erro_cdll
        return self.handle_cdll

    def carregar_runtime_objc(self) -> Any:
        if self.erro_runtime_objc is not None:
            raise self.erro_runtime_objc
        return self.runtime_objc
