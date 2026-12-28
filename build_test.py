# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import importlib.util
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from editor.executor_build_fake import ExecutorBuildFake

_ROOT_DIR = Path(__file__).resolve().parent
_BUILD_PATH = _ROOT_DIR / "build.py"
_SPEC = importlib.util.spec_from_file_location("root_build", str(_BUILD_PATH))
assert _SPEC is not None and _SPEC.loader is not None
root_build = importlib.util.module_from_spec(_SPEC)
sys.modules["root_build"] = root_build
_SPEC.loader.exec_module(root_build)


def _adaptar_executor(
    fake: ExecutorBuildFake,
) -> Any:
    def _rodar(
        cmd: Sequence[str],
        *,
        cwd: str | None = None,
        check: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        return fake.executar_comando(
            list(cmd),
            cwd=Path(cwd) if cwd else None,
            verificar=check,
        )

    return _rodar


def _preparar_raiz_falsa(tmp_path: Path, *, com_tests: bool = True, com_proto: bool = True) -> Path:
    raiz = tmp_path / "repo"
    raiz.mkdir(parents=True, exist_ok=True)
    if com_proto:
        (raiz / "aresta_api" / "proto").mkdir(parents=True)
    if com_tests:
        (raiz / "tests").mkdir()
    return raiz


def test_generate_protos_com_e_sem_force_e_erros(tmp_path: Path) -> None:
    raiz = _preparar_raiz_falsa(tmp_path)
    fake = ExecutorBuildFake()
    executor = _adaptar_executor(fake)

    root_build.generate_protos(force=False, raiz_dir=raiz, executor=executor)
    assert "-f" not in fake.comandos_executados[-1]

    root_build.generate_protos(force=True, raiz_dir=raiz, executor=executor)
    assert "-f" in fake.comandos_executados[-1]

    # Submódulo ausente -> SystemExit(1)
    raiz_sem_proto = _preparar_raiz_falsa(tmp_path / "sem_proto", com_proto=False)
    with pytest.raises(SystemExit) as exc_ausente:
        root_build.generate_protos(raiz_dir=raiz_sem_proto, executor=executor)
    assert exc_ausente.value.code == 1

    # Erro de subprocesso -> propaga returncode
    fake.enfileirar_resposta_comando(returncode=7)
    with pytest.raises(SystemExit) as exc_erro:
        root_build.generate_protos(raiz_dir=raiz, executor=executor)
    assert exc_erro.value.code == 7


def test_run_tests_inclui_todos_pacotes_e_flags(tmp_path: Path) -> None:
    raiz = _preparar_raiz_falsa(tmp_path, com_tests=True)
    fake = ExecutorBuildFake()
    executor = _adaptar_executor(fake)

    root_build.run_tests(raiz_dir=raiz, executor=executor)
    cmd = fake.comandos_executados[-1]
    for esperado in (
        "pytest",
        "scripts",
        "serving",
        "geoespacial",
        "coleta_de_betas",
        "editor",
        "tests",
    ):
        assert esperado in cmd

    raiz_sem_tests = _preparar_raiz_falsa(tmp_path / "sem_tests", com_tests=False)
    root_build.run_tests(raiz_dir=raiz_sem_tests, executor=executor)
    assert "tests" not in fake.comandos_executados[-1]

    root_build.run_tests(testmon=True, parallel=True, raiz_dir=raiz, executor=executor)
    cmd_flags = fake.comandos_executados[-1]
    assert "--testmon" in cmd_flags
    assert "-n" in cmd_flags
    idx = cmd_flags.index("-n")
    assert cmd_flags[idx + 1].isdigit()

    # Exit code 5 (sem testes coletados) não aborta; outro erro aborta
    fake.enfileirar_resposta_comando(returncode=5)
    root_build.run_tests(raiz_dir=raiz, executor=executor)

    fake.enfileirar_resposta_comando(returncode=2)
    with pytest.raises(SystemExit) as exc:
        root_build.run_tests(raiz_dir=raiz, executor=executor)
    assert exc.value.code == 2


def test_run_coverage_e_deploy_e_saude(tmp_path: Path) -> None:
    raiz = _preparar_raiz_falsa(tmp_path, com_tests=True)
    fake = ExecutorBuildFake()
    executor = _adaptar_executor(fake)

    root_build.run_coverage(raiz_dir=raiz, executor=executor)
    cmd_cov = fake.comandos_executados[-1]
    for esperado in ("tests", "serving", "geoespacial", "coleta_de_betas", "--cov-branch"):
        assert esperado in cmd_cov
    assert "--cov-report=html:reports/coverage" in cmd_cov

    raiz_sem_tests = _preparar_raiz_falsa(tmp_path / "sem_tests", com_tests=False)
    root_build.run_coverage(raiz_dir=raiz_sem_tests, executor=executor)
    assert "tests" not in fake.comandos_executados[-1]

    fake.enfileirar_resposta_comando(returncode=3)
    with pytest.raises(SystemExit) as exc:
        root_build.run_coverage(raiz_dir=raiz, executor=executor)
    assert exc.value.code == 3

    root_build.run_deploy(raiz_dir=raiz, executor=executor)
    assert "deploy_generated.py" in fake.comandos_executados[-1][1]

    root_build.run_health_check(raiz_dir=raiz, executor=executor)
    assert "medir_saude_croquis.py" in fake.comandos_executados[-1][1]


def test_main_despacha_todos_os_comandos_e_drop_cache(tmp_path: Path) -> None:
    raiz = _preparar_raiz_falsa(tmp_path)
    fake = ExecutorBuildFake()
    executor = _adaptar_executor(fake)

    root_build.main(["protos"], raiz_dir=raiz, executor=executor)
    assert len(fake.comandos_executados) == 1
    assert "aresta_api" in fake.comandos_executados[-1][1]

    fake.comandos_executados.clear()
    cache = raiz / ".testmondata"
    cache.write_text("cache", encoding="utf-8")
    root_build.main(["test", "-f", "--drop-cache"], raiz_dir=raiz, executor=executor)
    assert not cache.exists()
    assert len(fake.comandos_executados) == 2
    assert "-f" in fake.comandos_executados[0]
    assert "pytest" in fake.comandos_executados[1]

    fake.comandos_executados.clear()
    root_build.main([], raiz_dir=raiz, executor=executor)
    assert len(fake.comandos_executados) == 3
    assert "deploy_generated.py" in fake.comandos_executados[2][1]

    fake.comandos_executados.clear()
    root_build.main(["coverage"], raiz_dir=raiz, executor=executor)
    assert len(fake.comandos_executados) == 2
    assert "--cov-branch" in fake.comandos_executados[1]

    fake.comandos_executados.clear()
    root_build.main(["saude"], raiz_dir=raiz, executor=executor)
    assert len(fake.comandos_executados) == 1
    assert "medir_saude_croquis.py" in fake.comandos_executados[0][1]

    fake.comandos_executados.clear()
    root_build.main(["deploy"], raiz_dir=raiz, executor=executor)
    assert len(fake.comandos_executados) == 2
    assert "deploy_generated.py" in fake.comandos_executados[1][1]


def test_main_rejeita_comando_ou_flag_invalida(tmp_path: Path) -> None:
    raiz = _preparar_raiz_falsa(tmp_path)
    executor = _adaptar_executor(ExecutorBuildFake())

    with pytest.raises(SystemExit) as exc_cmd:
        root_build.main(["invalido"], raiz_dir=raiz, executor=executor)
    assert exc_cmd.value.code == 2

    with pytest.raises(SystemExit) as exc_flag:
        root_build.main(["--flag-desconhecida"], raiz_dir=raiz, executor=executor)
    assert exc_flag.value.code == 2
