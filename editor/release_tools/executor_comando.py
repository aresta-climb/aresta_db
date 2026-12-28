# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Fronteira de execução de comandos externos para as ferramentas de release do Editor Aresta.
Compatível estruturalmente com ExecutorBuildFake (editor/executor_build_fake.py).
"""

import subprocess
from pathlib import Path
from typing import Protocol, runtime_checkable


@runtime_checkable
class ExecutorComandoProtocolo(Protocol):
    """Contrato da fronteira de invocação de processos externos nas ferramentas de release."""

    def executar_comando(
        self,
        cmd: list[str],
        *,
        cwd: Path | None = None,
        capturar_saida: bool = False,
        verificar: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        """Executa um comando externo de sistema operacional e retorna o resultado."""
        ...


class ExecutorComandoPadrao:
    """Implementação real de produção que delega para subprocess.run em modo texto."""

    def executar_comando(
        self,
        cmd: list[str],
        *,
        cwd: Path | None = None,
        capturar_saida: bool = False,
        verificar: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            cmd,
            cwd=str(cwd) if cwd is not None else None,
            capture_output=capturar_saida,
            text=True,
            errors="replace",
            check=verificar,
        )


EXECUTOR_COMANDO_PADRAO = ExecutorComandoPadrao()
