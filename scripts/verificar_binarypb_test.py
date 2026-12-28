# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import sys
from pathlib import Path

# Adiciona o diretório raiz ao sys.path para garantir que imports funcionem nos testes também
sys.path.append(str(Path(__file__).resolve().parent.parent))

from aresta_api.proto.generated import croqui_pb2
from scripts.verificar_binarypb import verify_pb


def test_verificacao_de_pb(tmp_path: Path, capsys):
    # Cria uma estrutura fictícia unificada em Croqui
    croqui = croqui_pb2.Croqui(
        id="br_mg_bh",
        nome="Serra do Curral",
    )
    pag = croqui.paginas.explorar.subpaginas.add(titulo="Sobre")
    pag.conteudo.conteudo = "# Sobre"
    elemento = croqui.setores_ou_grupos.add()
    elemento.setor.conteudo.nome = "Setor Ficticio"

    escalada = elemento.setor.conteudo.escaladas.add()
    escalada.via_esportiva.nome = "Toca"
    escalada.via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_5SUP

    elem_grupo = croqui.setores_ou_grupos.add()
    elem_grupo.grupo.conteudo.nome = "Grupo Sul"

    pb_path = tmp_path / "fake_file.binarypb"
    pb_path.write_bytes(croqui.SerializeToString())

    verify_pb(pb_path)

    captured = capsys.readouterr()
    assert f"Lendo {pb_path}..." in captured.out
    assert "ID: br_mg_bh" in captured.out
    assert "Nome: Serra do Curral" in captured.out
    assert "Páginas: 1" in captured.out
    assert "Elementos: 2" in captured.out
    assert "Setor 1: Setor Ficticio (1 escaladas)" in captured.out
    assert "Primeira via: Toca (Grau: 11)" in captured.out
    assert "Grupo 2: Grupo Sul (0 setores)" in captured.out
