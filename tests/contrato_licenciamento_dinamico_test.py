# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors
"""Testes de contrato do licenciamento bipartido e corte limpo (PEA-0037 / PMA-0068)."""

from __future__ import annotations

import subprocess
from pathlib import Path

RAIZ_REPOSITORIO = Path(__file__).resolve().parent.parent
CAMINHO_LICENCAS_RESUMO = RAIZ_REPOSITORIO / "LICENCAS_RESUMO.md"
CAMINHO_README = RAIZ_REPOSITORIO / "README.md"


def test_licencas_resumo_documenta_camada_comunitaria_dinamica_sob_odbl() -> None:
    """Garante que LICENCAS_RESUMO.md cobre comunidade.* e parceiros/ sob ODbL 1.0 e privacidade."""
    conteudo = CAMINHO_LICENCAS_RESUMO.read_text(encoding="utf-8")

    assert "### 3.3." in conteudo
    assert "dinamico.arestaclimb.com" in conteudo
    assert "comunidade.binarypb" in conteudo
    assert "comunidade.yaml" in conteudo
    assert "parceiros/" in conteudo
    assert "https://opendatacommons.org/licenses/odbl/1-0/" in conteudo
    assert (
        "Contém dados comunitários do Aresta Climb (arestaclimb.com), "
        "disponibilizados sob licença ODbL 1.0."
    ) in conteudo
    assert "não são exportadas para o histórico Git" in conteudo
    assert "exclusão de conta" in conteudo


def test_licencas_resumo_delimita_camadas_meteorologicas_fora_da_odbl() -> None:
    """Garante que v2/consenso/* (sem previsao.* legado) e indice.* ficam fora da ODbL com todas as 14 fontes."""
    conteudo = CAMINHO_LICENCAS_RESUMO.read_text(encoding="utf-8")

    assert "### 3.4." in conteudo
    assert "v2/consenso/" in conteudo
    assert "sem_wn3" in conteudo
    assert "v1/indice.binarypb" in conteudo
    assert "previsao.binarypb" not in conteudo
    assert "previsao.yaml" not in conteudo
    assert "https://dinamico.arestaclimb.com/LICENCA.txt" in conteudo
    for fonte in (
        "ECMWF",
        "Open-Meteo",
        "NOAA/NCEP",
        "DWD ICON",
        "UKMO",
        "MET Norway",
        "WeatherNext 3",
        "PARDIG-NRT",
        "CPTEC/INPE MERGE",
        "NASA GPM IMERG",
        "GOES-19 GLM",
        "CEMADEN",
        "INMET",
        "RainViewer",
        "NASA FIRMS",
    ):
        assert fonte in conteudo, f"Fonte meteorológica ausente em LICENCAS_RESUMO.md: {fonte}"


def test_readme_espelha_delimitacao_bipartida_do_dinamico_e_picos_parceiros() -> None:
    """Garante que README.md reflete ODbL 1.0 para database/parceiros/comunidade e v2/consenso fora da ODbL."""
    conteudo = CAMINHO_README.read_text(encoding="utf-8")

    assert "dinamico.arestaclimb.com" in conteudo
    assert "comunidade." in conteudo
    assert "parceiros/" in conteudo
    assert "picos_parceiros.binarypb" in conteudo
    assert "https://opendatacommons.org/licenses/odbl/1-0/" in conteudo
    assert "v2/consenso/" in conteudo
    assert "previsao.*" not in conteudo
    assert "v1/indice.binarypb" in conteudo
    assert "https://dinamico.arestaclimb.com/LICENCA.txt" in conteudo


def test_repositorio_nao_versiona_interacoes_nem_pdf_legado_obsoleto() -> None:
    """Garante corte limpo sem pasta interacoes/ nem PDF arquitetural obsoleto no Git."""
    resultado = subprocess.run(
        ["git", "ls-files"],
        cwd=RAIZ_REPOSITORIO,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    arquivos_versionados = [
        linha.strip() for linha in resultado.stdout.splitlines() if linha.strip()
    ]

    assert not any(caminho.startswith("interacoes/") for caminho in arquivos_versionados), (
        "Diretório legado interacoes/ não pode ser versionado no aresta_db"
    )
    assert "docs/arquitetura_contas_cadenas_comunidade.pdf" not in arquivos_versionados, (
        "PDF arquitetural obsoleto de fila_interacoes/Aresta Bot deve ser removido"
    )
