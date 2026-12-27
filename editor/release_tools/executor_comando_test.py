# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes unitários para a fronteira de execução de comandos externos das ferramentas de release.
"""

import subprocess
import sys
from pathlib import Path

import pytest

from editor.executor_build_fake import ExecutorBuildFake
from editor.release_tools.executor_comando import (
    EXECUTOR_COMANDO_PADRAO,
    ExecutorComandoProtocolo,
)


def test_executor_comando_padrao_captura_saida_e_cwd(tmp_path: Path) -> None:
    """Executa comando real capturando saída e respeitando diretório de trabalho."""
    resultado = EXECUTOR_COMANDO_PADRAO.executar_comando(
        [sys.executable, "-c", "import os; print(os.getcwd())"],
        cwd=tmp_path,
        capturar_saida=True,
        verificar=True,
    )

    assert resultado.returncode == 0
    assert Path(resultado.stdout.strip()).resolve() == tmp_path.resolve()


def test_executor_comando_padrao_retorna_codigo_erro_sem_verificar() -> None:
    """Sem verificar=True, retorna CompletedProcess com returncode diferente de zero."""
    resultado = EXECUTOR_COMANDO_PADRAO.executar_comando(
        [sys.executable, "-c", "import sys; sys.exit(3)"],
        capturar_saida=False,
        verificar=False,
    )

    assert resultado.returncode == 3


def test_executor_comando_padrao_lanca_erro_com_verificar() -> None:
    """Com verificar=True, propaga CalledProcessError quando o comando falha."""
    with pytest.raises(subprocess.CalledProcessError) as exc_info:
        EXECUTOR_COMANDO_PADRAO.executar_comando(
            [sys.executable, "-c", "import sys; sys.stderr.write('falhou'); sys.exit(2)"],
            capturar_saida=True,
            verificar=True,
        )

    assert exc_info.value.returncode == 2
    assert "falhou" in (exc_info.value.stderr or "")


def test_executor_build_fake_cumpre_protocolo_comando() -> None:
    """Garante compatibilidade estrutural de ExecutorBuildFake com ExecutorComandoProtocolo."""
    assert isinstance(EXECUTOR_COMANDO_PADRAO, ExecutorComandoProtocolo)
    assert isinstance(ExecutorBuildFake(), ExecutorComandoProtocolo)
