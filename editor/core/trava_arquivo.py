# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Primitiva pura (sem dependências Qt) de exclusão mútua via arquivo de lock atômico."""

import contextlib
import os
import time
from collections.abc import Iterator
from pathlib import Path


@contextlib.contextmanager
def trava_arquivo_operacao(
    caminho_lock: Path, timeout_s: float = 10.0, idade_maxima_orfao_s: float = 120.0
) -> Iterator[None]:
    """
    Gerenciador de contexto que garante exclusão mútua via arquivo de lock atômico (`O_CREAT | O_EXCL`),
    útil para proteger operações compartilhadas entre múltiplas janelas ou processos do Editor.
    """
    caminho_lock.parent.mkdir(parents=True, exist_ok=True)
    inicio = time.monotonic()

    while True:
        try:
            fd = os.open(str(caminho_lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()}\n".encode("ascii"))
            os.close(fd)
            break
        except (FileExistsError, PermissionError):
            if (time.monotonic() - inicio) >= timeout_s:
                raise TimeoutError(
                    f"Não foi possível adquirir trava em '{caminho_lock}' após {timeout_s}s."
                ) from None
            try:
                mtime_lock = caminho_lock.stat().st_mtime
            except FileNotFoundError:
                continue
            if (time.time() - mtime_lock) > idade_maxima_orfao_s:
                caminho_lock.unlink(missing_ok=True)
                continue
            time.sleep(0.01)

    try:
        yield
    finally:
        caminho_lock.unlink(missing_ok=True)
