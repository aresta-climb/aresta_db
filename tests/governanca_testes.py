# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca de análise estática (AST) para governança absoluta da suíte de testes do `aresta_db`.

Valida com tolerância zero (sem baseline legado) o isolamento de `*_fake.py` fora de produção,
espelhamento 1:1, ausência de prefixo legado `test_*.py`, ausência de `.py` em `database/`,
proibição de `unittest.mock`/`pytest-mock`, `monkeypatch` mutável (`setattr`/`delattr`/`setitem`/`delitem`),
chamadas diretas a métodos privados `._*()` em testes, comentários `# pragma: no cover`
e blocos `except` amplos silenciosos fora de `editor/`.
"""

from __future__ import annotations

import ast
import io
import tokenize
from dataclasses import asdict, dataclass
from pathlib import Path

DIRETORIOS_IGNORADOS: frozenset[str] = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "aresta_api",
        "database",
        "generated",
        "build",
        "dist",
        "scratch",
        "reports",
        "output",
        "fake_path",
        ".agent",
        ".agents",
        ".gemini",
        "legacy_specs",
        "openspec",
    }
)

SIMBOLOS_MOCK: frozenset[str] = frozenset(
    {
        "MagicMock",
        "Mock",
        "AsyncMock",
        "NonCallableMock",
        "NonCallableMagicMock",
        "PropertyMock",
        "create_autospec",
    }
)

METODOS_PATCH: frozenset[str] = frozenset(
    {
        "patch",
        "patch.object",
        "patch.dict",
        "patch.multiple",
    }
)

METODOS_MONKEYPATCH_PROIBIDOS: frozenset[str] = frozenset(
    {
        "setattr",
        "delattr",
        "setitem",
        "delitem",
    }
)

METODOS_OBSERVABILIDADE_EXCEPT: frozenset[str] = frozenset(
    {
        "warning",
        "error",
        "critical",
        "exception",
        "print",
        "reportar_erro",
        "registrar_falha_externa",
        "capturar_excecao",
        "capturar_falha_submissao",
        "exibir_erro",
        "exibir_aviso",
    }
)


@dataclass(frozen=True)
class MetricasArquivoGovernanca:
    """Contadores AST de dívida de governança para um único arquivo Python."""

    unittest_mock: int = 0
    monkeypatch_mutacao: int = 0
    chamadas_privadas: int = 0
    pragma_no_cover: int = 0
    except_silencioso_fora_editor: int = 0

    def para_dicionario_nao_zero(self) -> dict[str, int]:
        """Retorna apenas métricas com contagem estritamente positiva."""
        return {chave: valor for chave, valor in asdict(self).items() if valor > 0}


def _eh_arquivo_teste(caminho: Path) -> bool:
    return caminho.name.endswith("_test.py") or caminho.name.startswith("test_")


def _eh_arquivo_fake(caminho: Path) -> bool:
    return caminho.name.endswith("_fake.py")


def iterar_arquivos_python_repositorio(raiz: Path) -> list[Path]:
    """Retorna todos os arquivos `.py` ativos sob `raiz` (fora de `DIRETORIOS_IGNORADOS`)."""
    arquivos: list[Path] = []
    for caminho in sorted(raiz.rglob("*.py")):
        rel = caminho.relative_to(raiz)
        if any(parte in DIRETORIOS_IGNORADOS for parte in rel.parts):
            continue
        arquivos.append(caminho)
    return arquivos


def coletar_imports_fake_em_producao(raiz: Path) -> list[str]:
    """
    Retorna violações de módulos de produção importando bibliotecas `*_fake.py`.
    Testes (`*_test.py`), fakes (`*_fake.py`), `tests/`, `conftest.py` e `editor/caos/` são excluídos.
    """
    violacoes: list[str] = []
    for caminho in iterar_arquivos_python_repositorio(raiz):
        rel = caminho.relative_to(raiz)
        if (
            _eh_arquivo_teste(caminho)
            or _eh_arquivo_fake(caminho)
            or caminho.name == "conftest.py"
            or "tests" in rel.parts
            or (len(rel.parts) >= 2 and rel.parts[0] == "editor" and rel.parts[1] == "caos")
        ):
            continue

        arvore = ast.parse(caminho.read_text(encoding="utf-8-sig"), filename=rel.as_posix())
        for no in ast.walk(arvore):
            if isinstance(no, ast.Import):
                for alias in no.names:
                    if any(parte.endswith("_fake") for parte in alias.name.split(".")):
                        violacoes.append(f"{rel.as_posix()}:{no.lineno}: import {alias.name}")
            elif isinstance(no, ast.ImportFrom):
                modulo = no.module or ""
                partes_modulo = modulo.split(".") if modulo else []
                nomes_importados = [alias.name for alias in no.names]
                if any(parte.endswith("_fake") for parte in partes_modulo) or any(
                    nome.endswith("_fake") for nome in nomes_importados
                ):
                    violacoes.append(
                        f"{rel.as_posix()}:{no.lineno}: from {modulo} import {nomes_importados}"
                    )
    return violacoes


def coletar_arquivos_sem_espelho_teste(raiz: Path) -> list[str]:
    """
    Retorna todos os arquivos `.py` de produção e `*_fake.py` que não possuem
    seu arquivo espelhado `<nome>_test.py` no mesmo diretório.
    """
    arquivos = iterar_arquivos_python_repositorio(raiz)
    conjunto = {arq.relative_to(raiz).as_posix() for arq in arquivos}
    sem_espelho: list[str] = []

    for arq in arquivos:
        if (
            _eh_arquivo_teste(arq)
            or arq.name in ("__init__.py", "conftest.py")
            or arq.name.endswith("_pb2.py")
        ):
            continue
        rel = arq.relative_to(raiz)
        esperado = (rel.parent / f"{rel.stem}_test.py").as_posix()
        if esperado not in conjunto:
            sem_espelho.append(rel.as_posix())
    return sem_espelho


def coletar_testes_prefixo_legado(raiz: Path) -> list[str]:
    """Retorna arquivos de teste usando o prefixo legado `test_*.py`."""
    return [
        arq.relative_to(raiz).as_posix()
        for arq in iterar_arquivos_python_repositorio(raiz)
        if arq.name.startswith("test_")
    ]


def coletar_arquivos_python_em_database(raiz: Path) -> list[str]:
    """Retorna quaisquer arquivos `.py` encontrados indevidamente dentro de `database/`."""
    pasta_db = raiz / "database"
    if not pasta_db.is_dir():
        return []
    return [arq.relative_to(raiz).as_posix() for arq in sorted(pasta_db.rglob("*.py"))]


def _eh_except_amplo(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True
    if isinstance(handler.type, ast.Name) and handler.type.id in ("Exception", "BaseException"):
        return True
    if isinstance(handler.type, ast.Tuple):
        return any(
            isinstance(el, ast.Name) and el.id in ("Exception", "BaseException")
            for el in handler.type.elts
        )
    return False


def _bloco_tem_observabilidade_ou_propagacao(stmts: list[ast.stmt]) -> bool:
    for stmt in stmts:
        for no in ast.walk(stmt):
            if isinstance(no, ast.Raise):
                return True
            if isinstance(no, ast.Call):
                if isinstance(no.func, ast.Name) and no.func.id in METODOS_OBSERVABILIDADE_EXCEPT:
                    return True
                if (
                    isinstance(no.func, ast.Attribute)
                    and no.func.attr in METODOS_OBSERVABILIDADE_EXCEPT
                ):
                    return True
    return False


def _eh_chamada_patch(texto_func: str) -> bool:
    return texto_func in METODOS_PATCH or any(
        texto_func.endswith(f".{sufixo}") for sufixo in METODOS_PATCH
    )


def _deve_ignorar_pragma_linha(linha: str) -> bool:
    limpa = linha.strip()
    return (
        limpa.startswith('if __name__ == "__main__"')
        or limpa.startswith("if __name__ == '__main__'")
        or limpa.startswith("if TYPE_CHECKING:")
    )


def _contar_comentarios_pragma_no_cover(conteudo: str) -> int:
    """Conta apenas comentários reais `# pragma: no cover`, ignorando strings literais e blocos excluídos."""
    total = 0
    for token in tokenize.generate_tokens(io.StringIO(conteudo).readline):
        if (
            token.type == tokenize.COMMENT
            and "pragma: no cover" in token.string
            and not _deve_ignorar_pragma_linha(token.line)
        ):
            total += 1
    return total


def analisar_arquivo_governanca(
    caminho: Path,
    *,
    eh_teste: bool,
    raiz: Path,
) -> MetricasArquivoGovernanca:
    """Analisa um arquivo Python via AST e retorna suas métricas de governança."""
    conteudo = caminho.read_text(encoding="utf-8-sig")
    rel = caminho.relative_to(raiz)
    rel_posix = rel.as_posix()
    arvore = ast.parse(conteudo, filename=rel_posix)

    unittest_mock = 0
    monkeypatch_mutacao = 0
    chamadas_privadas = 0
    except_silencioso = 0

    pragma_no_cover = _contar_comentarios_pragma_no_cover(conteudo)

    eh_teste_model = eh_teste and rel_posix.startswith("editor/models/")
    eh_producao_fora_editor = (
        not eh_teste
        and not _eh_arquivo_fake(caminho)
        and caminho.name != "conftest.py"
        and not rel_posix.startswith("tests/")
        and not rel_posix.startswith("editor/")
        and not rel_posix.startswith("coleta_de_betas/curadoria/")
    )

    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            for alias in no.names:
                if (
                    alias.name == "unittest.mock"
                    or alias.name.startswith("unittest.mock.")
                    or alias.name == "mock"
                ):
                    unittest_mock += 1
        elif isinstance(no, ast.ImportFrom):
            mod = no.module or ""
            if (
                mod == "unittest.mock"
                or mod.startswith("unittest.mock.")
                or mod == "mock"
                or (mod == "unittest" and any(a.name == "mock" for a in no.names))
            ):
                unittest_mock += 1
        elif isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)):
            todos_args = no.args.posonlyargs + no.args.args + no.args.kwonlyargs
            if any(arg.arg == "mocker" for arg in todos_args):
                unittest_mock += 1
        elif isinstance(no, ast.Call):
            fn = no.func
            if isinstance(fn, ast.Name):
                if fn.id in SIMBOLOS_MOCK or fn.id == "patch":
                    unittest_mock += 1
            elif isinstance(fn, ast.Attribute):
                texto_fn = ast.unparse(fn)
                if isinstance(fn.value, ast.Name) and fn.value.id == "monkeypatch":
                    if fn.attr in METODOS_MONKEYPATCH_PROIBIDOS:
                        monkeypatch_mutacao += 1
                elif isinstance(fn.value, ast.Name) and fn.value.id == "mocker":
                    unittest_mock += 1
                elif fn.attr in SIMBOLOS_MOCK or _eh_chamada_patch(texto_fn):
                    unittest_mock += 1

                if (
                    eh_teste
                    and not eh_teste_model
                    and fn.attr.startswith("_")
                    and not fn.attr.startswith("__")
                    and not (isinstance(fn.value, ast.Name) and fn.value.id in ("self", "cls"))
                ):
                    chamadas_privadas += 1
        elif (
            eh_producao_fora_editor
            and isinstance(no, ast.ExceptHandler)
            and _eh_except_amplo(no)
            and not _bloco_tem_observabilidade_ou_propagacao(no.body)
        ):
            except_silencioso += 1

    return MetricasArquivoGovernanca(
        unittest_mock=unittest_mock,
        monkeypatch_mutacao=monkeypatch_mutacao,
        chamadas_privadas=chamadas_privadas,
        pragma_no_cover=pragma_no_cover,
        except_silencioso_fora_editor=except_silencioso,
    )


def coletar_metricas_repositorio(raiz: Path) -> dict[str, MetricasArquivoGovernanca]:
    """Coleta as métricas de governança de todos os arquivos Python do repositório."""
    resultado: dict[str, MetricasArquivoGovernanca] = {}
    for caminho in iterar_arquivos_python_repositorio(raiz):
        rel_posix = caminho.relative_to(raiz).as_posix()
        eh_teste = _eh_arquivo_teste(caminho) or caminho.name == "conftest.py"
        resultado[rel_posix] = analisar_arquivo_governanca(caminho, eh_teste=eh_teste, raiz=raiz)
    return resultado


def validar_governanca_zero(
    medido: dict[str, MetricasArquivoGovernanca],
) -> list[str]:
    """
    Valida tolerância zero absoluta em todas as métricas AST de governança da suíte:
    nenhum arquivo pode conter `unittest_mock`, `monkeypatch_mutacao`, `chamadas_privadas`,
    `pragma_no_cover` ou `except_silencioso_fora_editor`.
    """
    orientacoes: dict[str, str] = {
        "unittest_mock": "use implementações reais ou Fakes determinísticos (*_fake.py).",
        "monkeypatch_mutacao": "use injeção de dependência explícita ou Fake determinístico (*_fake.py).",
        "chamadas_privadas": "exercite o comportamento pela API pública, sinais ou estado observável.",
        "pragma_no_cover": "cubra o caminho via teste comportamental ou remova o código morto.",
        "except_silencioso_fora_editor": "registre observabilidade explícita (log.warning/error) ou propague fail-fast.",
    }
    violacoes: list[str] = []
    for caminho in sorted(medido):
        nao_zero = medido[caminho].para_dicionario_nao_zero()
        for metrica, valor in sorted(nao_zero.items()):
            orientacao = orientacoes[metrica]
            violacoes.append(
                f"[Proibição absoluta] {caminho} ({metrica}): encontrado {valor} — {orientacao}"
            )
    return violacoes
