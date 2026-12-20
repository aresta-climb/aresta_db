# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import os
import time
from pathlib import Path

import pytest

from editor.core.trava_arquivo import trava_arquivo_operacao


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
