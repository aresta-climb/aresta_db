# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Motor leve e nativo em Python AST (zero dependências externas) de Mutation Testing para os
módulos críticos do `aresta_db` acrescidos dos arquivos Python modificados desde a última
execução concluída (`--base-sha`).
"""

from __future__ import annotations

import ast
import copy
import functools
import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AlvoMutacaoPython:
    """Par (arquivo fonte Python e teste espelhado 1:1) avaliado pelo auditor."""

    arquivo_fonte: str
    arquivo_teste: str


@dataclass(frozen=True)
class MutanteCodigoPython:
    """Mutação semântica determinística gerada via AST sobre um arquivo Python."""

    id: str
    linha: int
    operador: str
    original: str
    mutado: str
    codigo_mutado: str


@dataclass(frozen=True)
class ResultadoMutacaoAlvoPython:
    """Resultado consolidado de Mutation Testing para um módulo Python."""

    arquivo_fonte: str
    total_mutantes: int
    eliminados: int
    sobreviventes: tuple[MutanteCodigoPython, ...]
    score_percentual: float


ALVOS_MUTACAO_CRITICOS: tuple[AlvoMutacaoPython, ...] = (
    AlvoMutacaoPython("serving/integrador_pr_lib.py", "serving/integrador_pr_lib_test.py"),
    AlvoMutacaoPython("scripts/migrador.py", "scripts/migrador_test.py"),
    AlvoMutacaoPython("scripts/gerenciar_uids_lib.py", "scripts/gerenciar_uids_lib_test.py"),
    AlvoMutacaoPython(
        "editor/core/cliente_auth_supabase.py", "editor/core/cliente_auth_supabase_test.py"
    ),
    AlvoMutacaoPython("editor/core/telemetria.py", "editor/core/telemetria_test.py"),
    AlvoMutacaoPython("editor/core/serializacao_util.py", "editor/core/serializacao_util_test.py"),
)

_PREFIXOS_FONTE_ELEGIVEIS: tuple[str, ...] = (
    "editor/",
    "scripts/",
    "serving/",
    "migracoes/",
    "coleta_de_betas/",
    "geoespacial/",
)


def _calcular_score(eliminados: int, total: int) -> float:
    if total <= 0:
        return 100.0
    return round((eliminados / total) * 100.0, 1)


def _obter_caminho_no(arvore: ast.AST, alvo_no: ast.AST) -> list[tuple[str, int | None]] | None:
    """Retorna o caminho estrutural até `alvo_no` para mutação isolada em uma cópia profunda."""
    pilha: list[tuple[ast.AST, list[tuple[str, int | None]]]] = [(arvore, [])]
    while pilha:
        atual, caminho = pilha.pop()
        if atual is alvo_no:
            return caminho
        for campo, valor in ast.iter_fields(atual):
            if isinstance(valor, ast.AST):
                pilha.append((valor, [*caminho, (campo, None)]))
            elif isinstance(valor, list):
                for idx, item in enumerate(valor):
                    if isinstance(item, ast.AST):
                        pilha.append((item, [*caminho, (campo, idx)]))
    return None


def _navegar_para_no(arvore: ast.AST, caminho: list[tuple[str, int | None]]) -> ast.AST:
    atual: object = arvore
    for campo, idx in caminho:
        atual = getattr(atual, campo)
        if idx is not None:
            assert isinstance(atual, list)
            atual = atual[idx]
    assert isinstance(atual, ast.AST)
    return atual


def gerar_mutantes_codigo_python(
    codigo_fonte: str,
    *,
    limite_mutantes: int = 30,
) -> list[MutanteCodigoPython]:
    """Gera mutantes semânticos determinísticos usando `ast` da biblioteca padrão Python."""
    arvore_base = ast.parse(codigo_fonte)
    linhas_originais = codigo_fonte.splitlines()
    mutantes: list[MutanteCodigoPython] = []

    def _registrar(
        no_original: ast.AST,
        operador: str,
        mutar_no: Callable[[ast.AST], None],
    ) -> bool:
        caminho = _obter_caminho_no(arvore_base, no_original)
        if caminho is None:
            return False
        copia = copy.deepcopy(arvore_base)
        no_copia = _navegar_para_no(copia, caminho)
        linha = int(getattr(no_original, "lineno", 1))
        original_txt = (
            linhas_originais[linha - 1].strip()
            if 1 <= linha <= len(linhas_originais)
            else ast.unparse(no_original)
        )
        mutar_no(no_copia)
        ast.fix_missing_locations(copia)
        codigo_mutado = ast.unparse(copia) + "\n"
        mutado_txt = ast.unparse(no_copia)
        mutantes.append(
            MutanteCodigoPython(
                id=f"L{linha}:{operador}:{len(mutantes) + 1}",
                linha=linha,
                operador=operador,
                original=original_txt,
                mutado=mutado_txt,
                codigo_mutado=codigo_mutado,
            )
        )
        return len(mutantes) >= limite_mutantes

    for no in ast.walk(arvore_base):
        if isinstance(no, ast.Compare):
            for idx_op, op in enumerate(no.ops):
                if isinstance(op, ast.Eq):
                    if _registrar(
                        no,
                        "igualdade",
                        functools.partial(
                            _substituir_op_compare, indice=idx_op, novo_op=ast.NotEq()
                        ),
                    ):
                        return mutantes
                elif isinstance(op, ast.NotEq):
                    if _registrar(
                        no,
                        "igualdade",
                        functools.partial(_substituir_op_compare, indice=idx_op, novo_op=ast.Eq()),
                    ):
                        return mutantes
                elif isinstance(op, ast.GtE):
                    if _registrar(
                        no,
                        "fronteira",
                        functools.partial(_substituir_op_compare, indice=idx_op, novo_op=ast.Gt()),
                    ):
                        return mutantes
                elif isinstance(op, ast.LtE):
                    if _registrar(
                        no,
                        "fronteira",
                        functools.partial(_substituir_op_compare, indice=idx_op, novo_op=ast.Lt()),
                    ):
                        return mutantes
        elif isinstance(no, ast.BoolOp):
            if isinstance(no.op, ast.And):
                if _registrar(no, "logico", lambda n: _substituir_bool_op(n, ast.Or())):
                    return mutantes
            elif isinstance(no.op, ast.Or):
                if _registrar(no, "logico", lambda n: _substituir_bool_op(n, ast.And())):
                    return mutantes
        elif isinstance(no, ast.Return) and isinstance(no.value, ast.Constant):
            if no.value.value is False:
                if _registrar(no, "booleano", lambda n: _substituir_return_bool(n, True)):
                    return mutantes

    return mutantes


def _substituir_op_compare(no: ast.AST, indice: int, novo_op: ast.cmpop) -> None:
    assert isinstance(no, ast.Compare)
    no.ops[indice] = novo_op


def _substituir_bool_op(no: ast.AST, novo_op: ast.boolop) -> None:
    assert isinstance(no, ast.BoolOp)
    no.op = novo_op


def _substituir_return_bool(no: ast.AST, valor: bool) -> None:
    assert isinstance(no, ast.Return)
    no.value = ast.Constant(value=valor)


def resolver_alvos_modificados_python(
    caminhos_modificados: Iterable[str],
    *,
    existe_arquivo: Callable[[str], bool],
    alvos_ja_incluidos: Sequence[AlvoMutacaoPython] = ALVOS_MUTACAO_CRITICOS,
) -> list[AlvoMutacaoPython]:
    """Resolve caminhos `.py` modificados em alvos com teste espelhado 1:1 sem duplicatas."""
    fontes_incluidas = {a.arquivo_fonte for a in alvos_ja_incluidos}
    resolvidos: list[AlvoMutacaoPython] = []

    for bruto in caminhos_modificados:
        caminho = bruto.strip().replace("\\", "/").removeprefix("./")
        if (
            not caminho.endswith(".py")
            or caminho.endswith("_test.py")
            or caminho.endswith("_fake.py")
            or caminho.endswith("_pb2.py")
            or caminho.startswith("aresta_api/")
            or caminho.startswith("tests/")
            or not caminho.startswith(_PREFIXOS_FONTE_ELEGIVEIS)
            or caminho in fontes_incluidas
        ):
            continue

        teste_espelhado = caminho.removesuffix(".py") + "_test.py"
        if existe_arquivo(teste_espelhado):
            fontes_incluidas.add(caminho)
            resolvidos.append(AlvoMutacaoPython(caminho, teste_espelhado))

    return resolvidos


def avaliar_alvo_em_disco(
    *,
    alvo: AlvoMutacaoPython,
    raiz_repo: Path,
    executar_teste: Callable[[str], bool],
    limite_mutantes_por_arquivo: int = 30,
) -> ResultadoMutacaoAlvoPython:
    """Executa mutantes restaurando garantidamente o arquivo original em `finally`."""
    caminho_arq = raiz_repo / alvo.arquivo_fonte
    codigo_original = caminho_arq.read_text(encoding="utf-8")
    mutantes = gerar_mutantes_codigo_python(
        codigo_original, limite_mutantes=limite_mutantes_por_arquivo
    )
    sobreviventes: list[MutanteCodigoPython] = []

    try:
        for mutante in mutantes:
            caminho_arq.write_text(mutante.codigo_mutado, encoding="utf-8")
            if not executar_teste(alvo.arquivo_teste):
                sobreviventes.append(mutante)
    finally:
        caminho_arq.write_text(codigo_original, encoding="utf-8")

    eliminados = len(mutantes) - len(sobreviventes)
    return ResultadoMutacaoAlvoPython(
        arquivo_fonte=alvo.arquivo_fonte,
        total_mutantes=len(mutantes),
        eliminados=eliminados,
        sobreviventes=tuple(sobreviventes),
        score_percentual=_calcular_score(eliminados, len(mutantes)),
    )


def formatar_relatorio_mutacao_python(
    resultados: Sequence[ResultadoMutacaoAlvoPython],
    min_score: float,
) -> str:
    """Formata relatório textual consolidado com Mutation Score e mutantes sobreviventes."""
    total_mutantes = sum(r.total_mutantes for r in resultados)
    total_eliminados = sum(r.eliminados for r in resultados)
    linhas: list[str] = []
    for res in resultados:
        linhas.append(
            f"  - {res.arquivo_fonte}: {res.score_percentual:.1f}% "
            f"({res.eliminados}/{res.total_mutantes} eliminados)"
        )
        for s in res.sobreviventes:
            linhas.append(
                f"      [Sobrevivente] {s.id} (L{s.linha} {s.operador}): "
                f"{s.original}  ==>  {s.mutado}"
            )
    score_global = _calcular_score(total_eliminados, total_mutantes)
    status = "APROVADO" if score_global >= min_score else "REPROVADO"
    cabecalho = (
        f"[Auditoria Mutação Aresta DB: {status}] Score Global: {score_global:.1f}% "
        f"({total_eliminados}/{total_mutantes}, mínimo {min_score:.1f}%)"
    )
    return "\n".join([cabecalho, *linhas])


def _listar_modificados_git_padrao(base_sha: str, raiz_repo: Path) -> list[str]:
    proc = subprocess.run(
        ["git", "diff", "--name-only", f"{base_sha}...HEAD"],
        cwd=raiz_repo,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return []
    return [linha.strip() for linha in proc.stdout.splitlines() if linha.strip()]


def _executar_pytest_padrao(arquivo_teste: str, raiz_repo: Path) -> bool:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-o", "addopts=", "-q", "-x", arquivo_teste],
        cwd=raiz_repo,
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode != 0


def executar_cli_auditor_mutacao(
    args: Sequence[str],
    *,
    alvos: Sequence[AlvoMutacaoPython] | None = None,
    existe_arquivo: Callable[[str], bool] | None = None,
    listar_modificados_git: Callable[[str], list[str]] | None = None,
    avaliar_alvo: Callable[[AlvoMutacaoPython], ResultadoMutacaoAlvoPython] | None = None,
    imprimir: Callable[[str], None] = print,
    raiz_repo: Path | None = None,
) -> int:
    """Orquestra a CLI de Mutation Testing retornando `0` (aprovado) ou `1` (reprovado)."""
    min_score = 80.0
    filtro_alvo = ""
    base_sha = ""
    limite_mutantes = 30
    arquivos_modificados_cli: list[str] = []

    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--min-score" and i + 1 < len(args):
            min_score = float(args[i + 1])
            i += 2
        elif arg == "--alvo" and i + 1 < len(args):
            filtro_alvo = args[i + 1]
            i += 2
        elif arg == "--base-sha" and i + 1 < len(args):
            base_sha = args[i + 1].strip()
            i += 2
        elif arg == "--limite-mutantes" and i + 1 < len(args):
            limite_mutantes = int(args[i + 1])
            i += 2
        elif arg == "--arquivos-modificados" and i + 1 < len(args):
            arquivos_modificados_cli.extend(
                item.strip() for item in args[i + 1].split(",") if item.strip()
            )
            i += 2
        else:
            i += 1

    raiz = raiz_repo or Path.cwd()
    checar_existe = existe_arquivo or (lambda c: (raiz / c).is_file())

    alvos_efetivos: list[AlvoMutacaoPython] = list(
        alvos if alvos is not None else ALVOS_MUTACAO_CRITICOS
    )
    modificados = list(arquivos_modificados_cli)
    if base_sha:
        listar_git = listar_modificados_git or (
            lambda sha: _listar_modificados_git_padrao(sha, raiz)
        )
        modificados.extend(listar_git(base_sha))
    if modificados:
        alvos_efetivos.extend(
            resolver_alvos_modificados_python(
                modificados,
                existe_arquivo=checar_existe,
                alvos_ja_incluidos=alvos_efetivos,
            )
        )

    alvos_filtrados = (
        [a for a in alvos_efetivos if filtro_alvo in a.arquivo_fonte]
        if filtro_alvo
        else alvos_efetivos
    )

    avaliador = avaliar_alvo or (
        lambda alvo: avaliar_alvo_em_disco(
            alvo=alvo,
            raiz_repo=raiz,
            limite_mutantes_por_arquivo=limite_mutantes,
            executar_teste=lambda t: _executar_pytest_padrao(t, raiz),
        )
    )

    resultados = [avaliador(alvo) for alvo in alvos_filtrados]
    imprimir(formatar_relatorio_mutacao_python(resultados, min_score))

    total_mutantes = sum(r.total_mutantes for r in resultados)
    total_eliminados = sum(r.eliminados for r in resultados)
    score_global = _calcular_score(total_eliminados, total_mutantes)
    return 0 if score_global >= min_score else 1


if __name__ == "__main__":
    raise SystemExit(executar_cli_auditor_mutacao(sys.argv[1:]))
