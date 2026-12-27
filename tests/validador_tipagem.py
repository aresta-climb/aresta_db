# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import ast
import os
import sys
import tempfile
from collections.abc import Sequence

from mypy import api, modulefinder


def executar_verificacao_mypy(
    caminhos: Sequence[str],
    config_path: str | None = None,
) -> tuple[int, str, str]:
    """
    Executa o MyPy programaticamente sobre os caminhos fornecidos.

    Retorna uma tupla contendo (codigo_saida, stdout, stderr).
    """
    argumentos: list[str] = list(caminhos)
    sys_path_original = list(sys.path)
    cwd_original = os.getcwd()
    pythonpath_original = os.environ.get("PYTHONPATH")
    mypypath_original = os.environ.get("MYPYPATH")
    worker_xdist = os.environ.get("PYTEST_XDIST_WORKER", "").strip()
    pasta_cache_temp: tempfile.TemporaryDirectory[str] | None = None
    try:
        if config_path and os.path.exists(config_path):
            raiz_config = os.path.abspath(os.path.dirname(config_path))
            os.chdir(raiz_config)
            if worker_xdist:
                cache_dir = os.path.join(raiz_config, ".mypy_cache", f"xdist_{worker_xdist}")
                argumentos.insert(0, f"--cache-dir={cache_dir}")
            argumentos.insert(0, f"--config-file={config_path}")
            prefixo_aresta_api = os.path.normcase(os.path.join(raiz_config, "aresta_api"))
            sys.path[:] = [
                p
                for p in sys.path
                if not os.path.normcase(os.path.abspath(p)).startswith(prefixo_aresta_api)
            ]
            for var_env in ("PYTHONPATH", "MYPYPATH"):
                val_atual = os.environ.get(var_env)
                if val_atual:
                    partes_limpas = [
                        p
                        for p in val_atual.split(os.pathsep)
                        if p
                        and not os.path.normcase(os.path.abspath(p)).startswith(prefixo_aresta_api)
                    ]
                    os.environ[var_env] = os.pathsep.join(partes_limpas)
        else:
            pasta_cache_temp = tempfile.TemporaryDirectory()
            argumentos.insert(0, f"--cache-dir={pasta_cache_temp.name}")

        modulefinder.get_search_dirs.cache_clear()
        stdout, stderr, codigo_saida = api.run(argumentos)
        return codigo_saida, stdout, stderr
    finally:
        sys.path[:] = sys_path_original
        modulefinder.get_search_dirs.cache_clear()
        if pythonpath_original is None:
            os.environ.pop("PYTHONPATH", None)
        else:
            os.environ["PYTHONPATH"] = pythonpath_original
        if mypypath_original is None:
            os.environ.pop("MYPYPATH", None)
        else:
            os.environ["MYPYPATH"] = mypypath_original
        if os.path.isdir(cwd_original):
            os.chdir(cwd_original)
        if pasta_cache_temp is not None:
            pasta_cache_temp.cleanup()


def verificar_anotacoes_ast(codigo_fonte: str) -> list[str]:
    """
    Inspeciona o código-fonte via AST para assegurar que todas as funções
    e métodos possuem anotações de tipos nos parâmetros e tipo de retorno.

    Retorna uma lista de strings descrevendo quaisquer ausências de anotações.
    """
    arvore = ast.parse(codigo_fonte)
    erros: list[str] = []

    for no in ast.walk(arvore):
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
            nome_funcao = no.name

            # Verifica parâmetros posicionais e nomeados
            todos_args = no.args.posonlyargs + no.args.args + no.args.kwonlyargs

            for arg in todos_args:
                # Ignora o primeiro argumento convencional de métodos de classe e instância
                if arg.arg in ("self", "cls"):
                    continue
                if arg.annotation is None:
                    erros.append(
                        f"Função/método '{nome_funcao}' (linha {no.lineno}): "
                        f"parâmetro '{arg.arg}' não possui anotação de tipo."
                    )

            if no.args.vararg and no.args.vararg.annotation is None:
                erros.append(
                    f"Função/método '{nome_funcao}' (linha {no.lineno}): "
                    f"parâmetro *{no.args.vararg.arg} não possui anotação de tipo."
                )

            if no.args.kwarg and no.args.kwarg.annotation is None:
                erros.append(
                    f"Função/método '{nome_funcao}' (linha {no.lineno}): "
                    f"parâmetro **{no.args.kwarg.arg} não possui anotação de tipo."
                )

            # Verifica retorno
            if no.returns is None:
                erros.append(
                    f"Função/método '{nome_funcao}' (linha {no.lineno}): "
                    f"não possui anotação de tipo de retorno (ex: -> None ou -> Tipo)."
                )

    return erros


def verificar_arquivo_ast(caminho_arquivo: str) -> list[str]:
    """Lê um arquivo Python do disco e valida suas anotações via AST."""
    with open(caminho_arquivo, encoding="utf-8-sig") as f:
        conteudo = f.read()
    return verificar_anotacoes_ast(conteudo)
