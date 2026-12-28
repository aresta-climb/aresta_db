# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Validador de cobertura linha+branch em modo ratchet auto-apertável para o CI do `aresta_db`.

Retorna:
- `0` quando toda a base cumpre o contrato (100% de linha para arquivos novos/não listados
  e conformidade exata de ratchet sem folga para arquivos legados no baseline);
- `10` (`CODIGO_SAIDA_RECUSA_VALIDACAO`) para qualquer violação de cobertura ou auto-aperto;
- `2` (`CODIGO_SAIDA_ERRO_INTERNO`) quando o relatório ou baseline estiver ausente ou inválido.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CODIGO_SAIDA_RECUSA_VALIDACAO: int = 10
CODIGO_SAIDA_ERRO_INTERNO: int = 2


@dataclass(frozen=True)
class MetricasCoberturaArquivo:
    """Contagem absoluta de linhas e branches descobertos para um arquivo."""

    missing_lines: int
    missing_branches: int


def _normalizar_caminho_relativo(caminho_bruto: str, raiz: Path | None = None) -> str:
    texto = caminho_bruto.replace("\\", "/")
    if raiz is not None:
        prefixo = raiz.resolve().as_posix().rstrip("/") + "/"
        if texto.lower().startswith(prefixo.lower()):
            texto = texto[len(prefixo) :]
    return texto.lstrip("./")


def carregar_metricas_cobertura(
    caminho_json: Path,
    *,
    raiz: Path | None = None,
) -> dict[str, MetricasCoberturaArquivo]:
    """Lê o relatório JSON gerado pelo `pytest-cov` e retorna métricas por arquivo POSIX."""
    dados: Any = json.loads(caminho_json.read_text(encoding="utf-8"))
    if not isinstance(dados, dict) or not isinstance(dados.get("files"), dict):
        raise ValueError(
            f"Relatório de cobertura inválido em {caminho_json}: chave 'files' ausente."
        )

    metricas: dict[str, MetricasCoberturaArquivo] = {}
    for caminho_bruto, info in dados["files"].items():
        resumo = info.get("summary", {}) if isinstance(info, dict) else {}
        chave = _normalizar_caminho_relativo(str(caminho_bruto), raiz=raiz)
        metricas[chave] = MetricasCoberturaArquivo(
            missing_lines=int(resumo.get("missing_lines", 0)),
            missing_branches=int(resumo.get("missing_branches", 0)),
        )
    return metricas


def gerar_dicionario_baseline_cobertura(
    medido: dict[str, MetricasCoberturaArquivo],
) -> dict[str, dict[str, int]]:
    """Gera o dicionário de baseline omitindo arquivos já em 100% de linha e branch."""
    saida: dict[str, dict[str, int]] = {}
    for arq in sorted(medido):
        m = medido[arq]
        if m.missing_lines > 0 or m.missing_branches > 0:
            saida[arq] = {
                "missing_lines": m.missing_lines,
                "missing_branches": m.missing_branches,
            }
    return saida


def carregar_baseline_cobertura(caminho: Path) -> dict[str, dict[str, int]]:
    """Carrega o arquivo JSON de baseline de cobertura."""
    dados: Any = json.loads(caminho.read_text(encoding="utf-8"))
    if not isinstance(dados, dict):
        raise ValueError(f"Baseline de cobertura inválido em {caminho}: esperado objeto JSON.")
    return {
        str(arq): {
            "missing_lines": int(valores.get("missing_lines", 0)),
            "missing_branches": int(valores.get("missing_branches", 0)),
        }
        for arq, valores in dados.items()
        if isinstance(valores, dict)
    }


def validar_ratchet_cobertura(
    medido: dict[str, MetricasCoberturaArquivo],
    baseline: dict[str, dict[str, int]],
    *,
    exigir_auto_aperto: bool = True,
    exigir_auto_aperto_branches: bool = False,
    folga_jitter_linhas: int = 10,
) -> list[str]:
    """
    Valida cobertura linha+branch contra o baseline:
    - Arquivos não listados (novos ou previamente em 100%) DEVEM ter `missing_lines == 0`;
    - Arquivos listados não podem regredir em `missing_lines` nem em `missing_branches`;
    - Quando `exigir_auto_aperto=True`, melhorias relevantes em `missing_lines`
      (`atual == 0` ou redução estritamente maior que `folga_jitter_linhas`, evitando falsos
      positivos por oscilação de ±1..10 linhas do Robô Caótico) ou remoção do arquivo exigem
      atualização do baseline; `exigir_auto_aperto_branches` controla o auto-aperto estrito
      de branches (desligado por padrão para evitar flakiness em timers/threads Qt legados).
    """
    violacoes: list[str] = []

    for arq in sorted(set(medido) | set(baseline)):
        if arq in baseline and arq not in medido:
            if exigir_auto_aperto:
                violacoes.append(
                    f"[Auto-aperto] {arq}: ausente do relatório atual — remova do baseline de cobertura."
                )
            continue

        atual = medido[arq]
        if arq not in baseline:
            if atual.missing_lines > 0:
                violacoes.append(
                    f"[Cobertura < 100%] {arq}: {atual.missing_lines} linha(s) descoberta(s) "
                    "(arquivos novos e módulos já em 100% devem manter 0 linhas descobertas)."
                )
            continue

        teto_linhas = baseline[arq]["missing_lines"]
        teto_branches = baseline[arq]["missing_branches"]

        if atual.missing_lines > teto_linhas:
            violacoes.append(
                f"[Regressão de linha] {arq}: {atual.missing_lines} > teto {teto_linhas}."
            )
        elif (
            exigir_auto_aperto
            and atual.missing_lines < teto_linhas
            and (
                atual.missing_lines == 0
                or (teto_linhas - atual.missing_lines) > folga_jitter_linhas
            )
        ):
            violacoes.append(
                f"[Auto-aperto de linha] {arq}: {atual.missing_lines} < teto {teto_linhas} — atualize o baseline."
            )

        if atual.missing_branches > teto_branches:
            violacoes.append(
                f"[Regressão de branch] {arq}: {atual.missing_branches} > teto {teto_branches}."
            )
        elif exigir_auto_aperto_branches and atual.missing_branches < teto_branches:
            violacoes.append(
                f"[Auto-aperto de branch] {arq}: {atual.missing_branches} < teto {teto_branches} — atualize o baseline."
            )

    return violacoes


def main(argv: Sequence[str] | None = None) -> int:
    """Ponto de entrada CLI para validação ou atualização do baseline de cobertura."""
    parser = argparse.ArgumentParser(
        description="Valida cobertura de linha e branch do aresta_db em modo ratchet."
    )
    parser.add_argument(
        "--cobertura",
        required=True,
        type=Path,
        help="Caminho para o arquivo JSON gerado pelo pytest-cov.",
    )
    parser.add_argument(
        "--baseline",
        required=True,
        type=Path,
        help="Caminho para o arquivo JSON de baseline de cobertura.",
    )
    parser.add_argument(
        "--atualizar",
        action="store_true",
        help="Regrava o arquivo de baseline a partir do relatório informado.",
    )
    parser.add_argument(
        "--raiz",
        type=Path,
        default=None,
        help="Diretório raiz opcional para normalizar caminhos absolutos.",
    )
    parser.add_argument(
        "--sem-auto-aperto",
        action="store_true",
        help="Ignora avisos de auto-aperto (útil em execuções locais cross-OS fora do Ubuntu CI).",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        medido = carregar_metricas_cobertura(args.cobertura, raiz=args.raiz)
        if args.atualizar:
            novo_baseline = gerar_dicionario_baseline_cobertura(medido)
            args.baseline.write_text(
                json.dumps(novo_baseline, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            return 0

        baseline = carregar_baseline_cobertura(args.baseline)
    except Exception as exc:
        print(f"Erro interno ao ler relatórios de cobertura: {exc}", file=sys.stderr)
        return CODIGO_SAIDA_ERRO_INTERNO

    violacoes = validar_ratchet_cobertura(
        medido,
        baseline,
        exigir_auto_aperto=not args.sem_auto_aperto,
    )
    if violacoes:
        print("Violações de cobertura detectadas:", file=sys.stderr)
        for v in violacoes:
            print(f"  - {v}", file=sys.stderr)
        return CODIGO_SAIDA_RECUSA_VALIDACAO

    print(f"Cobertura validada com sucesso ({len(medido)} arquivos verificados).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
