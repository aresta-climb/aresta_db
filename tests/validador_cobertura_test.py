# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes comportamentais para o validador de cobertura linha+branch em modo ratchet.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.validador_cobertura import (
    CODIGO_SAIDA_ERRO_INTERNO,
    CODIGO_SAIDA_RECUSA_VALIDACAO,
    MetricasCoberturaArquivo,
    carregar_metricas_cobertura,
    gerar_dicionario_baseline_cobertura,
    main,
    validar_ratchet_cobertura,
)


def _escrever_coverage_json(caminho: Path, arquivos: dict[str, tuple[int, int]]) -> None:
    payload = {
        "files": {
            arq: {
                "summary": {
                    "missing_lines": ml,
                    "missing_branches": mb,
                }
            }
            for arq, (ml, mb) in arquivos.items()
        }
    }
    caminho.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def test_carregar_metricas_cobertura_normaliza_barras_windows(tmp_path: Path) -> None:
    cov_json = tmp_path / "coverage.json"
    _escrever_coverage_json(cov_json, {"editor\\core\\mod.py": (2, 3), "scripts/ok.py": (0, 0)})

    metricas = carregar_metricas_cobertura(cov_json)
    assert metricas["editor/core/mod.py"] == MetricasCoberturaArquivo(
        missing_lines=2, missing_branches=3
    )
    assert metricas["scripts/ok.py"] == MetricasCoberturaArquivo(
        missing_lines=0, missing_branches=0
    )


def test_validar_ratchet_cobertura_bloqueia_novo_abaixo_100_linha_e_permite_100_linha() -> None:
    baseline = {
        "legado.py": {"missing_lines": 5, "missing_branches": 4},
    }
    medido = {
        "legado.py": MetricasCoberturaArquivo(missing_lines=5, missing_branches=4),
        "novo_ok.py": MetricasCoberturaArquivo(missing_lines=0, missing_branches=1),
        "novo_incompleto.py": MetricasCoberturaArquivo(missing_lines=2, missing_branches=0),
    }

    erros = validar_ratchet_cobertura(medido, baseline)
    assert len(erros) == 1
    assert "novo_incompleto.py" in erros[0]


def test_validar_ratchet_cobertura_detecta_regressao_e_auto_aperto() -> None:
    baseline = {
        "piorou_linha.py": {"missing_lines": 3, "missing_branches": 2},
        "piorou_branch.py": {"missing_lines": 0, "missing_branches": 2},
        "melhorou.py": {"missing_lines": 20, "missing_branches": 3},
        "graduou_100.py": {"missing_lines": 2, "missing_branches": 1},
        "jitter_tolerado.py": {"missing_lines": 88, "missing_branches": 50},
        "removido.py": {"missing_lines": 1, "missing_branches": 0},
    }
    medido = {
        "piorou_linha.py": MetricasCoberturaArquivo(missing_lines=4, missing_branches=2),
        "piorou_branch.py": MetricasCoberturaArquivo(missing_lines=0, missing_branches=3),
        "melhorou.py": MetricasCoberturaArquivo(missing_lines=5, missing_branches=3),
        "graduou_100.py": MetricasCoberturaArquivo(missing_lines=0, missing_branches=1),
        "jitter_tolerado.py": MetricasCoberturaArquivo(missing_lines=80, missing_branches=50),
    }

    erros = validar_ratchet_cobertura(medido, baseline)
    texto = "\n".join(erros)
    assert "piorou_linha.py" in texto and "Regressão" in texto
    assert "piorou_branch.py" in texto and "Regressão" in texto
    assert "melhorou.py" in texto and "Auto-aperto" in texto
    assert "graduou_100.py" in texto and "Auto-aperto" in texto
    assert "jitter_tolerado.py" not in texto
    assert "removido.py" in texto and "Auto-aperto" in texto

    # Branch abaixo do teto não gera erro por padrão (anti-flakiness), mas gera com exigir_auto_aperto_branches=True
    erros_sem_br = validar_ratchet_cobertura(
        {"b.py": MetricasCoberturaArquivo(missing_lines=0, missing_branches=1)},
        {"b.py": {"missing_lines": 0, "missing_branches": 2}},
    )
    assert erros_sem_br == []
    erros_com_br = validar_ratchet_cobertura(
        {"b.py": MetricasCoberturaArquivo(missing_lines=0, missing_branches=1)},
        {"b.py": {"missing_lines": 0, "missing_branches": 2}},
        exigir_auto_aperto_branches=True,
    )
    assert len(erros_com_br) == 1 and "Auto-aperto de branch" in erros_com_br[0]


def test_gerar_dicionario_baseline_omite_arquivos_em_100_completo() -> None:
    medido = {
        "completo.py": MetricasCoberturaArquivo(missing_lines=0, missing_branches=0),
        "so_branch.py": MetricasCoberturaArquivo(missing_lines=0, missing_branches=2),
        "ambos.py": MetricasCoberturaArquivo(missing_lines=3, missing_branches=1),
    }
    baseline = gerar_dicionario_baseline_cobertura(medido)
    assert "completo.py" not in baseline
    assert baseline["so_branch.py"] == {"missing_lines": 0, "missing_branches": 2}
    assert baseline["ambos.py"] == {"missing_lines": 3, "missing_branches": 1}


def test_cli_main_retorna_0_10_e_2_conforme_contrato(tmp_path: Path) -> None:
    cov_json = tmp_path / "cov.json"
    base_json = tmp_path / "baseline.json"
    _escrever_coverage_json(cov_json, {"mod.py": (2, 1), "limpo.py": (0, 0)})

    # Gera baseline via CLI
    codigo_gen = main(["--cobertura", str(cov_json), "--baseline", str(base_json), "--atualizar"])
    assert codigo_gen == 0
    assert json.loads(base_json.read_text(encoding="utf-8")) == {
        "mod.py": {"missing_lines": 2, "missing_branches": 1}
    }

    # Validação bem-sucedida -> 0
    assert main(["--cobertura", str(cov_json), "--baseline", str(base_json)]) == 0

    # Melhoria para 0 linhas sem --sem-auto-aperto -> 10; com --sem-auto-aperto -> 0
    _escrever_coverage_json(cov_json, {"mod.py": (0, 1), "limpo.py": (0, 0)})
    assert (
        main(["--cobertura", str(cov_json), "--baseline", str(base_json)])
        == CODIGO_SAIDA_RECUSA_VALIDACAO
    )
    assert (
        main(["--cobertura", str(cov_json), "--baseline", str(base_json), "--sem-auto-aperto"]) == 0
    )

    # Regressão -> 10 (CODIGO_SAIDA_RECUSA_VALIDACAO)
    _escrever_coverage_json(cov_json, {"mod.py": (3, 1), "limpo.py": (0, 0)})
    assert (
        main(["--cobertura", str(cov_json), "--baseline", str(base_json)])
        == CODIGO_SAIDA_RECUSA_VALIDACAO
    )

    # Arquivo ausente ou JSON corrompido -> 2 (CODIGO_SAIDA_ERRO_INTERNO)
    assert (
        main(["--cobertura", str(tmp_path / "nao_existe.json"), "--baseline", str(base_json)])
        == CODIGO_SAIDA_ERRO_INTERNO
    )
    cov_json.write_text("{invalido", encoding="utf-8")
    assert (
        main(["--cobertura", str(cov_json), "--baseline", str(base_json)])
        == CODIGO_SAIDA_ERRO_INTERNO
    )
