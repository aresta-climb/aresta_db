# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Teste de arquitetura e fronteiras de contratos canônicos do ecossistema Aresta em `aresta_db`.

Valida estaticamente que:
1. O repositório não possui diretórios `supabase/` nem `cloudflare/` (restritos ao `aresta_backend`).
2. Nenhum arquivo `.proto` existe fora do submódulo `aresta_api/`.
3. Nenhum módulo Python de produção declara literais hardcoded de hosts ou rotas REST próprios do
   ecossistema (`*.supabase.co`, `previa.arestaclimb.com`, `catalogo.arestaclimb.com`,
   `feedback.arestaclimb.com`, `perfil.arestaclimb.com`, `serving.arestaclimb.com/perfil/`,
   `/rest/v1/`, `/functions/v1/`, `/auth/v1/`, `/storage/v1/`) fora
   dos artefatos gerados em `aresta_api/openapi/generated/python/`.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PASTA_RAIZ_REPOSITORIO: Path = Path(__file__).resolve().parent.parent

DIRETORIOS_IGNORADOS: frozenset[str] = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        "database",
        "generated",
        "build",
        "dist",
    }
)

TRECHOS_ROTAS_E_HOSTS_PROIBIDOS: tuple[str, ...] = (
    ".supabase.co",
    "previa.arestaclimb.com",
    "catalogo.arestaclimb.com",
    "feedback.arestaclimb.com",
    "perfil.arestaclimb.com",
    "serving.arestaclimb.com/perfil/",
    "/rest/v1/",
    "/functions/v1/",
    "/auth/v1/",
    "/storage/v1/",
    "/api/v1/perfil/",
)


def _obter_nos_docstring(arvore: ast.AST) -> set[int]:
    """Retorna os `id()` dos nós `ast.Constant` que são docstrings de módulo, classe ou função."""
    ids_docstrings: set[int] = set()
    for no in ast.walk(arvore):
        if isinstance(no, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (
                no.body
                and isinstance(no.body[0], ast.Expr)
                and isinstance(no.body[0].value, ast.Constant)
                and isinstance(no.body[0].value.value, str)
            ):
                ids_docstrings.add(id(no.body[0].value))
    return ids_docstrings


def inspecionar_literais_contrato_hardcoded(codigo: str) -> list[str]:
    """Analisa código Python via AST e retorna violações de hosts/rotas próprios hardcoded."""
    arvore = ast.parse(codigo)
    docstrings = _obter_nos_docstring(arvore)
    violacoes: list[str] = []

    for no in ast.walk(arvore):
        if isinstance(no, ast.Constant) and isinstance(no.value, str) and id(no) not in docstrings:
            texto = no.value
            for trecho in TRECHOS_ROTAS_E_HOSTS_PROIBIDOS:
                if trecho in texto:
                    violacoes.append(
                        f"Linha {no.lineno}: literal hardcoded '{trecho}' em {texto!r} "
                        "(importe de aresta_api.openapi.generated.python.*)"
                    )
    return violacoes


def _coletar_arquivos_producao_python(raiz: Path) -> list[Path]:
    arquivos: list[Path] = []
    pasta_api = raiz / "aresta_api"
    pasta_tests = raiz / "tests"
    for caminho in sorted(raiz.rglob("*.py")):
        if any(parte in DIRETORIOS_IGNORADOS for parte in caminho.parts):
            continue
        if caminho.is_relative_to(pasta_api) or caminho.is_relative_to(pasta_tests):
            continue
        if (
            caminho.name.endswith("_test.py")
            or caminho.name.endswith("_fake.py")
            or caminho.name.startswith("test_")
        ):
            continue
        arquivos.append(caminho)
    return arquivos


def test_repositorio_nao_contem_pastas_supabase_ou_cloudflare() -> None:
    """Garante que infraestrutura `supabase/` e `cloudflare/` resida apenas em `aresta_backend`."""
    for nome_proibido in ("supabase", "cloudflare"):
        alvo = PASTA_RAIZ_REPOSITORIO / nome_proibido
        assert not alvo.exists(), (
            f"Diretório proibido '{nome_proibido}/' encontrado em aresta_db ({alvo}). "
            "Infraestrutura Supabase e Cloudflare deve residir exclusivamente em aresta_backend."
        )


def test_nenhum_arquivo_proto_fora_de_aresta_api() -> None:
    """Garante que 100% dos contratos `.proto` vivam exclusivamente no submódulo `aresta_api`."""
    pasta_api = PASTA_RAIZ_REPOSITORIO / "aresta_api"
    protos_locais: list[str] = []
    for caminho in sorted(PASTA_RAIZ_REPOSITORIO.rglob("*.proto")):
        if any(parte in DIRETORIOS_IGNORADOS for parte in caminho.parts):
            continue
        if not caminho.is_relative_to(pasta_api):
            protos_locais.append(caminho.relative_to(PASTA_RAIZ_REPOSITORIO).as_posix())

    assert protos_locais == [], (
        f"Arquivos .proto fora de aresta_api/ são proibidos: {protos_locais}"
    )


def test_modulos_producao_usam_contratos_gerados_sem_urls_ou_rotas_hardcoded() -> None:
    """Garante que clientes Python importem hosts e rotas de `aresta_api.openapi.generated.python`."""
    arquivos = _coletar_arquivos_producao_python(PASTA_RAIZ_REPOSITORIO)
    assert len(arquivos) > 0

    todas_violacoes: list[str] = []
    for arq in arquivos:
        violacoes = inspecionar_literais_contrato_hardcoded(arq.read_text(encoding="utf-8"))
        if violacoes:
            rel = arq.relative_to(PASTA_RAIZ_REPOSITORIO).as_posix()
            for v in violacoes:
                todas_violacoes.append(f"{rel} -> {v}")

    if todas_violacoes:
        pytest.fail(
            "URLs ou rotas próprias do ecossistema hardcoded fora de aresta_api:\n"
            + "\n".join(f"  - {item}" for item in todas_violacoes)
        )


def test_inspecao_ast_ignora_docstrings_e_detecta_literais_reais() -> None:
    """Garante que menções documentais em docstrings são permitidas e strings reais são barradas."""
    codigo = '''
"""Docstring mencionando previa.arestaclimb.com, perfil.arestaclimb.com e /auth/v1/otp."""

def exemplo() -> tuple[str, str, str]:
    """Outra docstring citando yzkhiaoqtxvvcyyuwmqg.supabase.co e serving.arestaclimb.com/perfil/."""
    url = "https://yzkhiaoqtxvvcyyuwmqg.supabase.co/auth/v1/otp"
    avatar = "https://perfil.arestaclimb.com/x8siJek3FiG3aB/avatar.webp"
    legado = "https://serving.arestaclimb.com/perfil/x8siJek3FiG3aB/avatar.webp"
    return (url, avatar, legado)
'''
    violacoes = inspecionar_literais_contrato_hardcoded(codigo)
    assert len(violacoes) == 4
    assert any("literal hardcoded '.supabase.co'" in v for v in violacoes)
    assert any("literal hardcoded '/auth/v1/'" in v for v in violacoes)
    assert any("literal hardcoded 'perfil.arestaclimb.com'" in v for v in violacoes)
    assert any("literal hardcoded 'serving.arestaclimb.com/perfil/'" in v for v in violacoes)
