# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import os
import threading
import time
from pathlib import Path

import pytest

from editor.core.trava_arquivo import trava_arquivo_operacao


class _CaminhoLockLiberadoNaCorrida(type(Path())):
    """Subclasse real de Path que simula outro processo removendo o lock entre open e stat."""

    _simulou_liberacao: bool = False

    def stat(self, *, follow_symlinks: bool = True) -> os.stat_result:
        if self.suffix == ".lock" and not self._simulou_liberacao:
            self._simulou_liberacao = True
            super().unlink(missing_ok=True)
        return super().stat(follow_symlinks=follow_symlinks)


def test_trava_arquivo_operacao_adquire_libera_timeout_e_remove_orfao(tmp_path: Path) -> None:
    lock_path = tmp_path / "sub" / "operacao.lock"

    with trava_arquivo_operacao(lock_path, timeout_s=0.5):
        assert lock_path.is_file()
        with pytest.raises(TimeoutError, match="Não foi possível adquirir trava"):
            with trava_arquivo_operacao(lock_path, timeout_s=0.03):
                pass
    assert not lock_path.exists()

    # Lock órfão antigo é limpo automaticamente
    lock_path.write_text("999999\n", encoding="utf-8")
    antigo = time.time() - 300.0
    os.utime(lock_path, (antigo, antigo))
    with trava_arquivo_operacao(lock_path, timeout_s=0.5, idade_maxima_orfao_s=10.0):
        assert lock_path.is_file()
    assert not lock_path.exists()


def test_trava_arquivo_operacao_tolera_liberacao_concorrente_entre_open_e_stat(
    tmp_path: Path,
) -> None:
    """
    Garante que a liberação do lock por outro processo exatamente entre `os.open(O_EXCL)`
    e `stat()` (TOCTOU) não falhe com FileNotFoundError, tentando readquirir imediatamente.
    """
    lock_path = _CaminhoLockLiberadoNaCorrida(tmp_path / "corrida.lock")
    lock_path.write_text("12345\n", encoding="utf-8")

    with trava_arquivo_operacao(lock_path, timeout_s=0.5):
        assert lock_path.is_file()
    assert not lock_path.exists()


def test_trava_arquivo_operacao_serializa_multiplas_threads_sem_colisao(tmp_path: Path) -> None:
    """Valida exclusão mútua real sob contenção concorrente de múltiplas threads."""
    lock_path = tmp_path / "concorrente.lock"
    ativos = 0
    colisoes = 0
    total_entradas = 0
    erros: list[BaseException] = []

    def _trabalhador() -> None:
        nonlocal ativos, colisoes, total_entradas
        try:
            for _ in range(15):
                with trava_arquivo_operacao(lock_path, timeout_s=5.0):
                    ativos += 1
                    if ativos > 1:
                        colisoes += 1
                    total_entradas += 1
                    time.sleep(0.001)
                    ativos -= 1
        except BaseException as exc:
            erros.append(exc)

    threads = [threading.Thread(target=_trabalhador) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert erros == []
    assert colisoes == 0
    assert total_entradas == 60
    assert not lock_path.exists()
