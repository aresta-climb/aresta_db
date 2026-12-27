# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import importlib
import sys
from pathlib import Path

import pytest

from editor.release_tools import calculate_release_version
from editor.release_tools.calculate_release_version import (
    calcular_versao_release,
    extrair_versao_de_arquivo,
    main,
)


def test_calcular_patch_de_versao_dev() -> None:
    """Versão -dev com patch deve simplesmente remover o sufixo -dev."""
    assert calcular_versao_release("0.2.1-dev", "patch") == "0.2.1"


def test_calcular_patch_de_versao_limpa() -> None:
    """Versão limpa sem -dev deve incrementar o patch em 1."""
    assert calcular_versao_release("0.2.0", "patch") == "0.2.1"


def test_calcular_minor_de_versao_dev() -> None:
    """Versão -dev com minor deve incrementar o minor e zerar o patch."""
    assert calcular_versao_release("0.2.1-dev", "minor") == "0.3.0"


def test_calcular_minor_de_versao_limpa() -> None:
    """Versão limpa com minor deve incrementar o minor e zerar o patch."""
    assert calcular_versao_release("0.2.0", "minor") == "0.3.0"


def test_calcular_major_de_versao_dev() -> None:
    """Versão -dev com major deve incrementar o major e zerar minor e patch."""
    assert calcular_versao_release("0.2.1-dev", "major") == "1.0.0"


def test_calcular_major_de_versao_limpa() -> None:
    """Versão limpa com major deve incrementar o major e zerar minor e patch."""
    assert calcular_versao_release("0.2.0", "major") == "1.0.0"


def test_calcular_custom_valida() -> None:
    """Quando tipo for custom e a versão for estritamente maior, deve retornar a versão customizada."""
    assert calcular_versao_release("0.2.1-dev", "custom", custom="0.5.0") == "0.5.0"


def test_calcular_custom_sem_versao_informada() -> None:
    """Quando tipo for custom mas nenhuma versão for fornecida, deve levantar ValueError."""
    with pytest.raises(ValueError, match="Versão customizada obrigatória"):
        calcular_versao_release("0.2.1-dev", "custom", custom=None)

    with pytest.raises(ValueError, match="Versão customizada obrigatória"):
        calcular_versao_release("0.2.1-dev", "custom", custom="   ")


def test_calcular_custom_invalida_semver() -> None:
    """Versão customizada que não siga SemVer deve levantar ValueError."""
    with pytest.raises(ValueError, match="não segue o formato SemVer"):
        calcular_versao_release("0.2.1-dev", "custom", custom="invalido")


def test_calcular_custom_menor_ou_igual() -> None:
    """Versão customizada que não seja estritamente superior à atual deve levantar ValueError."""
    with pytest.raises(ValueError, match="deve ser estritamente maior"):
        calcular_versao_release("0.2.1-dev", "custom", custom="0.2.0")


def test_tipo_bump_invalido() -> None:
    """Tipo de incremento desconhecido deve levantar ValueError."""
    with pytest.raises(ValueError, match="Tipo de incremento inválido"):
        calcular_versao_release("0.2.1-dev", "super_bump")


def test_versao_atual_invalida() -> None:
    """Versão atual que não siga o formato SemVer deve levantar ValueError."""
    with pytest.raises(ValueError, match="Versão atual inválida"):
        calcular_versao_release("versao_errada", "patch")


def test_extrair_versao_de_arquivo_sucesso(tmp_path: Path) -> None:
    """Deve extrair corretamente a versão a partir de um arquivo python."""
    caminho = tmp_path / "version.py"
    caminho.write_text('VERSION: str = "1.2.3-dev"\n', encoding="utf-8")
    assert extrair_versao_de_arquivo(caminho) == "1.2.3-dev"


def test_extrair_versao_de_arquivo_nao_encontrado(tmp_path: Path) -> None:
    """Deve levantar FileNotFoundError se o arquivo não existir."""
    with pytest.raises(FileNotFoundError):
        extrair_versao_de_arquivo(tmp_path / "caminho_inexistente_12345.py")


def test_extrair_versao_de_arquivo_padrao_nao_encontrado(tmp_path: Path) -> None:
    """Deve levantar ValueError se o arquivo existir mas não contiver o padrão VERSION."""
    caminho = tmp_path / "version.py"
    caminho.write_text('FOO = "bar"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="Padrão VERSION não encontrado"):
        extrair_versao_de_arquivo(caminho)


def test_cli_com_versao_atual_imprime_versao(capsys: pytest.CaptureFixture[str]) -> None:
    """CLI deve calcular e imprimir a versão na saída padrão com código de saída 0."""
    codigo = main(["--versao-atual", "0.2.1-dev", "--tipo", "patch"])
    assert codigo == 0
    assert capsys.readouterr().out.strip() == "0.2.1"


def test_cli_com_arquivo_imprime_versao(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """CLI deve ler do arquivo informado e calcular a versão."""
    caminho = tmp_path / "version.py"
    caminho.write_text('VERSION: str = "0.2.1-dev"\n', encoding="utf-8")
    codigo = main(["--arquivo", str(caminho), "--tipo", "minor"])
    assert codigo == 0
    assert capsys.readouterr().out.strip() == "0.3.0"


def test_cli_com_erro_retorna_codigo_1_e_escreve_stderr(capsys: pytest.CaptureFixture[str]) -> None:
    """CLI deve capturar erros, imprimir em stderr e retornar código de saída 1."""
    codigo = main(["--versao-atual", "0.2.1-dev", "--tipo", "custom", "--custom", ""])
    assert codigo == 1
    assert "Erro:" in capsys.readouterr().err


def test_import_insere_raiz_no_sys_path_quando_ausente() -> None:
    """Garante bootstrap do sys.path tanto quando a raiz está ausente quanto presente."""
    raiz_repo = str(Path(calculate_release_version.__file__).resolve().parents[2])
    sys_path_original = list(sys.path)
    try:
        sys.path[:] = [p for p in sys.path if p != raiz_repo]
        importlib.reload(calculate_release_version)
        assert sys.path[0] == raiz_repo
        # Recarrega novamente com a raiz já presente para cobrir ambos os ramos
        importlib.reload(calculate_release_version)
        assert raiz_repo in sys.path
    finally:
        sys.path[:] = sys_path_original
