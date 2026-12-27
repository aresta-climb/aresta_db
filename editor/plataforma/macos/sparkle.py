# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Ponte de integração entre o Editor Aresta e o Sparkle Framework no macOS.
Permite o carregamento dinâmico e invocação do controlador de atualizações nativo
utilizando chamadas ao runtime Objective-C via ctypes de forma não-bloqueante.
"""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path
from typing import Any, Protocol

from editor.core.registro_log import obter_logger

log = obter_logger("plataforma.sparkle")


class ProvedorRuntimeSparkle(Protocol):
    """Contrato para isolamento determinístico do Sparkle.framework e runtime Objective-C."""

    def plataforma_atual(self) -> str:
        """Retorna o identificador de plataforma ativo (`sys.platform`)."""
        ...

    def caminho_executavel(self) -> Path:
        """Retorna o caminho do executável em execução."""
        ...

    def caminho_framework_sistema(self) -> Path:
        """Retorna o caminho padrão de sistema do `Sparkle.framework`."""
        ...

    def carregar_cdll(self, caminho_binario: str) -> Any:
        """Carrega dinamicamente a biblioteca nativa do Sparkle."""
        ...

    def carregar_runtime_objc(self) -> Any:
        """Retorna a biblioteca `libobjc` do runtime Objective-C no macOS."""
        ...


class _ProvedorRuntimeSparkleSistema:
    """Implementação de produção sobre `sys` e `ctypes` para o runtime macOS."""

    def plataforma_atual(self) -> str:
        return sys.platform

    def caminho_executavel(self) -> Path:
        return Path(sys.executable)

    def caminho_framework_sistema(self) -> Path:
        return Path("/Library/Frameworks/Sparkle.framework")

    def carregar_cdll(self, caminho_binario: str) -> Any:
        return ctypes.CDLL(caminho_binario)

    def carregar_runtime_objc(self) -> Any:
        return ctypes.cdll.LoadLibrary("/usr/lib/libobjc.A.dylib")


def localizar_caminho_sparkle_framework(
    provedor: ProvedorRuntimeSparkle | None = None,
) -> Path | None:
    """
    Localiza o diretório do Sparkle.framework dentro da estrutura de bundle macOS
    (Contents/Frameworks/Sparkle.framework) ou em diretórios do sistema.
    """
    prov = provedor or _ProvedorRuntimeSparkleSistema()

    # 1. Tenta a partir do executável em execução (bundle .app)
    caminho_exe = prov.caminho_executavel().resolve()
    candidato_bundle = caminho_exe.parent.parent / "Frameworks" / "Sparkle.framework"
    if candidato_bundle.exists():
        return candidato_bundle

    # 2. Tenta a partir do diretório do sistema
    candidato_sistema = prov.caminho_framework_sistema()
    if candidato_sistema.exists():
        return candidato_sistema

    return None


def carregar_biblioteca_sparkle(
    caminho_framework: Path | None = None,
    provedor: ProvedorRuntimeSparkle | None = None,
) -> Any | None:
    """
    Carrega o binário dinâmico do Sparkle.framework utilizando ctypes.CDLL.
    Retorna a instância da biblioteca carregada ou None se indisponível.
    """
    prov = provedor or _ProvedorRuntimeSparkleSistema()
    if prov.plataforma_atual() != "darwin":
        return None

    caminho = caminho_framework or localizar_caminho_sparkle_framework(provedor=prov)
    if not caminho or not caminho.exists():
        return None

    binario = caminho / "Versions" / "Current" / "Sparkle"
    if not binario.exists():
        binario = caminho / "Sparkle"

    try:
        return prov.carregar_cdll(str(binario))
    except Exception as exc:
        log.warning("Falha ao carregar binário Sparkle: %s", exc)
        return None


def obter_controlador_sparkle(
    provedor: ProvedorRuntimeSparkle | None = None,
) -> Any | None:
    """
    Obtém ou instancia o controlador SPUStandardUpdaterController do Sparkle 2.
    Retorna o ponteiro para o objeto Objective-C ou None em caso de falha.
    """
    prov = provedor or _ProvedorRuntimeSparkleSistema()
    handle_lib = carregar_biblioteca_sparkle(provedor=prov)
    if not handle_lib:
        return None

    try:
        objc = prov.carregar_runtime_objc()
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        objc.objc_msgSend.restype = ctypes.c_void_p
        objc.objc_msgSend.argtypes = [ctypes.c_void_p, ctypes.c_void_p]

        cls = objc.objc_getClass(b"SPUStandardUpdaterController")
        if not cls:
            return None

        sel_shared = objc.sel_registerName(b"sharedUpdaterController")
        controlador = objc.objc_msgSend(cls, sel_shared)
        return controlador
    except Exception as exc:
        log.warning("Controlador Sparkle indisponível: %s", exc)
        return None


def solicitar_verificacao_sparkle(
    controlador: Any | None = None,
    provedor: ProvedorRuntimeSparkle | None = None,
) -> bool:
    """
    Dispara a verificação imediata de novas versões através do Sparkle Framework,
    exibindo a interface gráfica nativa de diálogo e progresso do macOS.
    """
    prov = provedor or _ProvedorRuntimeSparkleSistema()
    instancia = controlador if controlador is not None else obter_controlador_sparkle(provedor=prov)
    if not instancia:
        return False

    try:
        objc = prov.carregar_runtime_objc()
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        objc.objc_msgSend.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]

        sel_check = objc.sel_registerName(b"checkForUpdates:")
        objc.objc_msgSend(instancia, sel_check, None)
        return True
    except Exception as exc:
        log.warning("Falha ao invocar checkForUpdates no Sparkle: %s", exc)
        return False
