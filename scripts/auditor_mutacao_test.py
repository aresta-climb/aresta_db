# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path

from scripts.auditor_mutacao import (
    ALVOS_MUTACAO_CRITICOS,
    AlvoMutacaoPython,
    MutanteCodigoPython,
    ResultadoMutacaoAlvoPython,
    avaliar_alvo_em_disco,
    executar_cli_auditor_mutacao,
    gerar_mutantes_codigo_python,
    resolver_alvos_modificados_python,
)


def test_gera_mutantes_ast_semanticos_em_linhas_executaveis() -> None:
    codigo = (
        "def validar(x: int, ativo: bool) -> bool:\n"
        "    if not ativo:\n"
        "        return False\n"
        "    if x >= 10 and x <= 20 and x != 15 and x == 12:\n"
        "        return True\n"
        "    return False\n"
    )
    mutantes = gerar_mutantes_codigo_python(codigo)
    assert len(mutantes) >= 6
    assert any(m.operador == "igualdade" and "x != 12" in m.codigo_mutado for m in mutantes)
    assert any(m.operador == "logico" and " or " in m.codigo_mutado for m in mutantes)
    assert any(m.operador == "fronteira" and "x > 10" in m.codigo_mutado for m in mutantes)
    assert any(m.operador == "booleano" and "return True" in m.codigo_mutado for m in mutantes)
    assert len(gerar_mutantes_codigo_python(codigo, limite_mutantes=2)) == 2


def test_resolver_alvos_modificados_mapeia_teste_espelhado_e_deduplica_criticos() -> None:
    existentes = {
        "serving/integrador_pr_lib_test.py",
        "scripts/compilar_croqui_test.py",
        "editor/core/modelo_test.py",
    }
    alvos = resolver_alvos_modificados_python(
        [
            "serving/integrador_pr_lib.py",
            "scripts/compilar_croqui.py",
            "scripts/compilar_croqui_test.py",
            "editor/core/modelo.py",
            "editor/core/cliente_fake.py",
            "aresta_api/proto/croqui_pb2.py",
            "README.md",
        ],
        existe_arquivo=lambda c: c in existentes,
    )
    assert [a.arquivo_fonte for a in alvos] == [
        "scripts/compilar_croqui.py",
        "editor/core/modelo.py",
    ]
    assert [a.arquivo_teste for a in alvos] == [
        "scripts/compilar_croqui_test.py",
        "editor/core/modelo_test.py",
    ]


def test_avaliar_alvo_em_disco_sempre_restaura_arquivo_original(tmp_path: Path) -> None:
    arq = tmp_path / "scripts" / "exemplo.py"
    arq.parent.mkdir(parents=True, exist_ok=True)
    original = "def checar(x: int) -> bool:\n    return x == 1\n"
    arq.write_text(original, encoding="utf-8")

    alvo = AlvoMutacaoPython("scripts/exemplo.py", "scripts/exemplo_test.py")

    def _executar(teste: str) -> bool:
        assert teste == "scripts/exemplo_test.py"
        return "!=" in arq.read_text(encoding="utf-8")

    res = avaliar_alvo_em_disco(alvo=alvo, raiz_repo=tmp_path, executar_teste=_executar)
    assert arq.read_text(encoding="utf-8") == original
    assert res.total_mutantes >= 1
    assert res.eliminados == res.total_mutantes
    assert res.score_percentual == 100.0


def test_cli_auditor_mutacao_combina_criticos_com_base_sha_e_respeita_limiar() -> None:
    assert len(ALVOS_MUTACAO_CRITICOS) == 6
    saidas: list[str] = []
    avaliados: list[str] = []

    def _avaliar_ok(alvo: AlvoMutacaoPython) -> ResultadoMutacaoAlvoPython:
        avaliados.append(alvo.arquivo_fonte)
        return ResultadoMutacaoAlvoPython(
            arquivo_fonte=alvo.arquivo_fonte,
            total_mutantes=10,
            eliminados=9,
            sobreviventes=(),
            score_percentual=90.0,
        )

    rc_ok = executar_cli_auditor_mutacao(
        ["--min-score", "80", "--base-sha", "abc1234"],
        existe_arquivo=lambda c: c == "scripts/compilar_croqui_test.py",
        listar_modificados_git=lambda sha: (
            ["scripts/compilar_croqui.py"] if sha == "abc1234" else []
        ),
        avaliar_alvo=_avaliar_ok,
        imprimir=saidas.append,
    )
    assert rc_ok == 0
    assert len(avaliados) == len(ALVOS_MUTACAO_CRITICOS) + 1
    assert "APROVADO" in "\n".join(saidas)

    rc_falha = executar_cli_auditor_mutacao(
        ["--min-score", "80", "--alvo", "migrador.py"],
        avaliar_alvo=lambda alvo: ResultadoMutacaoAlvoPython(
            arquivo_fonte=alvo.arquivo_fonte,
            total_mutantes=10,
            eliminados=6,
            sobreviventes=(
                MutanteCodigoPython(
                    id="L1:igualdade:1",
                    linha=1,
                    operador="igualdade",
                    original="x == 1",
                    mutado="x != 1",
                    codigo_mutado="",
                ),
            ),
            score_percentual=60.0,
        ),
        imprimir=saidas.append,
    )
    assert rc_falha == 1
    assert "REPROVADO" in "\n".join(saidas)
