# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import argparse
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

# Diretório raiz do repositório
ROOT_DIR = Path(__file__).resolve().parent

if str(ROOT_DIR) not in sys.path:
    sys.path.append(str(ROOT_DIR))

ExecutorSubprocesso = Callable[..., subprocess.CompletedProcess[Any]]


def _executar_subprocesso_padrao(
    cmd: Sequence[str],
    *,
    cwd: str | None = None,
    check: bool = False,
) -> subprocess.CompletedProcess[Any]:
    return subprocess.run(list(cmd), cwd=cwd, check=check)


def generate_protos(
    force: bool = False,
    *,
    raiz_dir: Path | None = None,
    executor: ExecutorSubprocesso | None = None,
) -> None:
    raiz = raiz_dir or ROOT_DIR
    rodar = executor or _executar_subprocesso_padrao

    if not (raiz / "aresta_api" / "proto").exists():
        print("Erro: aresta_api/proto não encontrado. O submódulo aresta_api foi clonado?")
        sys.exit(1)

    argv = ["-f"] if force else []
    script = str(raiz / "aresta_api" / "build.py")
    try:
        rodar([sys.executable, script, *argv], check=True)
    except subprocess.CalledProcessError as e:
        print(f"Erro ao compilar protos via aresta_api/build.py. Código de saída: {e.returncode}")
        sys.exit(e.returncode)


def run_tests(
    testmon: bool = False,
    parallel: bool = False,
    *,
    raiz_dir: Path | None = None,
    executor: ExecutorSubprocesso | None = None,
) -> None:
    print("Executando testes unitários e de integração...")
    raiz = raiz_dir or ROOT_DIR
    rodar = executor or _executar_subprocesso_padrao

    test_paths = [
        "scripts",
        "serving",
        "geoespacial",
        "aresta_api",
        "editor",
        "migracoes",
        "coleta_de_betas",
        "build_test.py",
    ]
    if (raiz / "tests").exists():
        test_paths.append("tests")

    pytest_args = ["--import-mode=importlib"]
    if testmon:
        pytest_args.append("--testmon")
    if parallel:
        num_workers = min(4, os.cpu_count() or 1)
        pytest_args.extend(["-n", str(num_workers)])

    cmd = [sys.executable, "-m", "pytest", *pytest_args, *test_paths]
    result = rodar(cmd, cwd=str(raiz), check=False)

    if result.returncode != 0 and result.returncode != 5:
        sys.exit(result.returncode)


def run_coverage(
    *,
    raiz_dir: Path | None = None,
    executor: ExecutorSubprocesso | None = None,
) -> None:
    print("Executando testes com cobertura...")
    raiz = raiz_dir or ROOT_DIR
    rodar = executor or _executar_subprocesso_padrao

    test_paths = [
        "scripts",
        "serving",
        "geoespacial",
        "aresta_api",
        "editor",
        "migracoes",
        "coleta_de_betas",
        "build_test.py",
    ]
    if (raiz / "tests").exists():
        test_paths.append("tests")

    pytest_args = [
        "--import-mode=importlib",
        "--cov=editor",
        "--cov=scripts",
        "--cov=serving",
        "--cov=coleta_de_betas",
        "--cov=geoespacial",
        "--cov=migracoes",
        "--cov-branch",
        "--cov-report=html:reports/coverage",
    ]
    cmd = [sys.executable, "-m", "pytest", *pytest_args, *test_paths]
    result = rodar(cmd, cwd=str(raiz), check=False)

    if result.returncode != 0 and result.returncode != 5:
        sys.exit(result.returncode)


def run_deploy(
    *,
    raiz_dir: Path | None = None,
    executor: ExecutorSubprocesso | None = None,
) -> None:
    print("\nExecutando deploy_generated...")
    raiz = raiz_dir or ROOT_DIR
    rodar = executor or _executar_subprocesso_padrao
    script_path = raiz / "scripts" / "deploy_generated.py"
    rodar([sys.executable, str(script_path)], check=True)


def run_health_check(
    *,
    raiz_dir: Path | None = None,
    executor: ExecutorSubprocesso | None = None,
) -> None:
    print("\nMedindo saúde dos croquis...")
    raiz = raiz_dir or ROOT_DIR
    rodar = executor or _executar_subprocesso_padrao
    script_path = raiz / "scripts" / "medir_saude_croquis.py"
    rodar([sys.executable, str(script_path)], check=True)


def main(
    argv: Sequence[str] | None = None,
    *,
    raiz_dir: Path | None = None,
    executor: ExecutorSubprocesso | None = None,
) -> None:
    raiz = raiz_dir or ROOT_DIR

    parser = argparse.ArgumentParser(description="Sistema de Build do Aresta DB.")
    parser.add_argument(
        "cmd",
        nargs="?",
        default="tudo",
        choices=["protos", "test", "coverage", "deploy", "saude", "tudo"],
        help="Comando a ser executado (padrão: tudo)",
    )
    parser.add_argument(
        "-f",
        "--force",
        action="store_true",
        help="Força a re-geração dos arquivos do Protobuf e limpa o cache do testmon.",
    )
    parser.add_argument(
        "--no-testmon",
        dest="testmon",
        action="store_false",
        default=True,
        help="Desativa a execução incremental (pytest-testmon).",
    )
    parser.add_argument(
        "--parallel",
        dest="parallel",
        action="store_true",
        default=False,
        help="Ativa a paralelização com pytest-xdist.",
    )
    parser.add_argument(
        "--drop-cache",
        action="store_true",
        help="Exclui o cache do pytest-testmon (.testmondata).",
    )

    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.force or args.drop_cache:
        testmon_db = raiz / ".testmondata"
        if testmon_db.exists():
            print("Removendo cache .testmondata...")
            testmon_db.unlink()

    if args.cmd == "protos":
        generate_protos(force=args.force, raiz_dir=raiz, executor=executor)
    elif args.cmd == "test":
        generate_protos(force=args.force, raiz_dir=raiz, executor=executor)
        run_tests(testmon=args.testmon, parallel=args.parallel, raiz_dir=raiz, executor=executor)
    elif args.cmd == "coverage":
        generate_protos(force=args.force, raiz_dir=raiz, executor=executor)
        run_coverage(raiz_dir=raiz, executor=executor)
    elif args.cmd == "deploy":
        generate_protos(force=args.force, raiz_dir=raiz, executor=executor)
        run_deploy(raiz_dir=raiz, executor=executor)
    elif args.cmd == "saude":
        run_health_check(raiz_dir=raiz, executor=executor)
    elif args.cmd == "tudo":
        generate_protos(force=args.force, raiz_dir=raiz, executor=executor)
        run_tests(testmon=args.testmon, parallel=args.parallel, raiz_dir=raiz, executor=executor)
        run_deploy(raiz_dir=raiz, executor=executor)


if __name__ == "__main__":
    main()
