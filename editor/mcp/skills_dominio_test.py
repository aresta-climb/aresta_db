# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import subprocess
import sys

from editor.mcp.skills_dominio import SKILLS_DOMINIO_CROQUI


def test_skills_dominio_croqui_exporta_lista_canonica_sem_carregar_pyside6() -> None:
    """Garante que skills_dominio expõe as 8 skills canônicas sem importar PySide6."""
    assert set(SKILLS_DOMINIO_CROQUI) == {
        "separar_croqui_pdf_em_partes",
        "converter_parte_croqui_para_markdown",
        "preencher_croqui_yaml",
        "mapa_extrair_pontos_de_interesse",
        "mapa_corrigir_pontos_de_interesse",
        "coletar_betas_croqui",
        "avaliar_betas_croqui",
        "traduzir_croqui",
    }
    res = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, editor.mcp.skills_dominio; "
            "assert not any(m.startswith('PySide6') for m in sys.modules), list(sys.modules)",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
