# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path

from scripts.validador_cabecalhos import (
    obter_raiz_repositorio,
    validar_todos_cabecalhos_e_licencas,
    verificar_gpl_residual_py,
    verificar_odbl_e_copyright_database,
    verificar_odbl_e_copyright_parceiros,
    verificar_spdx_e_copyright_py,
)


def test_verificar_spdx_e_copyright_py_sucesso(tmp_path: Path):
    arquivo_ok = tmp_path / "modulo_ok.py"
    arquivo_ok.write_text(
        "# SPDX-License-Identifier: MPL-2.0\n# Copyright (C) 2026 Aresta Climb Contributors\n\ndef foo(): pass\n",
        encoding="utf-8",
    )
    erros = verificar_spdx_e_copyright_py(tmp_path)
    assert len(erros) == 0


def test_verificar_spdx_e_copyright_py_falhas(tmp_path: Path):
    arquivo_sem_spdx = tmp_path / "sem_spdx.py"
    arquivo_sem_spdx.write_text(
        "# Copyright (C) 2026 Aresta Climb Contributors\ndef foo(): pass\n",
        encoding="utf-8",
    )

    arquivo_sem_copy = tmp_path / "sem_copy.py"
    arquivo_sem_copy.write_text(
        "# SPDX-License-Identifier: MPL-2.0\ndef bar(): pass\n",
        encoding="utf-8",
    )

    erros = verificar_spdx_e_copyright_py(tmp_path)
    assert any("SPDX incorreto" in e for e in erros)
    assert any("sem Copyright" in e for e in erros)


def test_verificar_spdx_e_copyright_py_vazio(tmp_path: Path):
    erros = verificar_spdx_e_copyright_py(tmp_path)
    assert len(erros) == 1
    assert "Nenhum arquivo .py encontrado" in erros[0]


def test_verificar_gpl_residual_py_sucesso(tmp_path: Path):
    arquivo_ok = tmp_path / "codigo.py"
    arquivo_ok.write_text("# SPDX-License-Identifier: MPL-2.0\n", encoding="utf-8")
    erros = verificar_gpl_residual_py(tmp_path)
    assert len(erros) == 0


def test_verificar_gpl_residual_py_falha(tmp_path: Path):
    arquivo_gpl = tmp_path / "antigo.py"
    arquivo_gpl.write_text("# SPDX-License-Identifier: GPL-3.0\n", encoding="utf-8")
    erros = verificar_gpl_residual_py(tmp_path)
    assert len(erros) == 1
    assert "menção residual a GPL" in erros[0]


def test_verificar_odbl_e_copyright_database_sucesso(tmp_path: Path):
    db_dir = tmp_path / "database" / "pico_1"
    db_dir.mkdir(parents=True)

    yaml_file = db_dir / "dados.yaml"
    yaml_file.write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n# Copyright (C) 2026 Aresta Climb Contributors\nchave: valor\n",
        encoding="utf-8",
    )

    md_file = db_dir / "info.md"
    md_file.write_text(
        "---\n# SPDX-License-Identifier: ODbL-1.0\n# Copyright (C) 2026 Aresta Climb Contributors\n---\n# Info",
        encoding="utf-8",
    )

    # Markdown sem frontmatter deve ser ignorado
    md_sem_front = db_dir / "notas.md"
    md_sem_front.write_text("# Apenas notas sem frontmatter", encoding="utf-8")

    erros = verificar_odbl_e_copyright_database(tmp_path)
    assert len(erros) == 0


def test_verificar_odbl_e_copyright_database_falhas(tmp_path: Path):
    db_dir = tmp_path / "database" / "pico_2"
    db_dir.mkdir(parents=True)

    yaml_sem_odbl = db_dir / "croqui.yaml"
    yaml_sem_odbl.write_text(
        "# Copyright (C) 2026 Aresta Contributors\nchave: 1\n", encoding="utf-8"
    )

    erros = verificar_odbl_e_copyright_database(tmp_path)
    assert any("sem ODbL-1.0" in e for e in erros)


def test_validar_todos_cabecalhos_e_licencas_integracao(tmp_path: Path):
    # Cria uma estrutura válida completa
    py_file = tmp_path / "script.py"
    py_file.write_text(
        "# SPDX-License-Identifier: MPL-2.0\n# Copyright (C) 2026 Aresta Climb Contributors\n",
        encoding="utf-8",
    )
    db_dir = tmp_path / "database" / "setor"
    db_dir.mkdir(parents=True)
    yaml_file = db_dir / "info.yaml"
    yaml_file.write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n# Copyright (C) 2026 Aresta Climb Contributors\n",
        encoding="utf-8",
    )

    erros = validar_todos_cabecalhos_e_licencas(tmp_path)
    assert len(erros) == 0


def test_validador_cabecalhos_borda_raiz_padrao_arquivos_ilegivel_e_database_vazia(
    tmp_path: Path,
) -> None:
    # obter_raiz_repositorio sem argumento aponta para a raiz real do projeto
    raiz_real = obter_raiz_repositorio()
    assert (raiz_real / "pyproject.toml").is_file()

    # Diretório database/ ausente
    erros_sem_db = verificar_odbl_e_copyright_database(tmp_path)
    assert any("Diretório database/ não encontrado" in e for e in erros_sem_db)

    # Diretório database/ vazio (ou só com arquivo sem frontmatter e arquivo ilegível)
    db_dir = tmp_path / "database" / "pico_borda"
    db_dir.mkdir(parents=True)
    (db_dir / "binario.yaml").write_bytes(b"\xff\xfe\xfd")
    (db_dir / "nota.md").write_text("# Sem frontmatter\n", encoding="utf-8")
    (db_dir / "imagem.webp").write_bytes(b"RIFF")
    erros_db_vazia = verificar_odbl_e_copyright_database(tmp_path)
    assert any("Nenhum arquivo de database encontrado" in e for e in erros_db_vazia)

    # Arquivo database com ODbL mas sem Copyright
    (db_dir / "sem_copy.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\nid: teste\n", encoding="utf-8"
    )
    erros_sem_copy = verificar_odbl_e_copyright_database(tmp_path)
    assert any("sem Copyright correto" in e for e in erros_sem_copy)

    # Arquivo .py ilegível (UTF-8 inválido) ignorado nas duas validações de código
    (tmp_path / "ilegivel.py").write_bytes(b"\xff\xfe\xfd")
    (tmp_path / "validador_cabecalhos.py").write_text(
        "# SPDX-License-Identifier: MPL-2.0\n# Copyright (C) 2026 Aresta Climb Contributors\n# GPL ignorado\n",
        encoding="utf-8",
    )
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "ignorado.py").write_text("# GPL ignorado\n", encoding="utf-8")
    (tmp_path / "ok.py").write_text(
        "# SPDX-License-Identifier: MPL-2.0\n# Copyright (C) 2026 Aresta Climb Contributors\n",
        encoding="utf-8",
    )
    assert verificar_spdx_e_copyright_py(tmp_path) == []
    assert verificar_gpl_residual_py(tmp_path) == []


def test_verificar_odbl_e_copyright_parceiros_vazio_sucesso_e_falhas(tmp_path: Path) -> None:
    """Aceita parceiros/ ausente ou vazio (apenas README) e exige ODbL-1.0 + Copyright nos YAMLs."""
    assert verificar_odbl_e_copyright_parceiros(tmp_path) == []

    pasta_parceiros = tmp_path / "parceiros"
    pasta_parceiros.mkdir()
    (pasta_parceiros / "README.md").write_text("# Parceiros\n", encoding="utf-8")
    assert verificar_odbl_e_copyright_parceiros(tmp_path) == []

    (pasta_parceiros / "dapraescalar.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n# Copyright (C) 2026 Aresta Climb Contributors\npicos: []\n",
        encoding="utf-8",
    )
    assert verificar_odbl_e_copyright_parceiros(tmp_path) == []

    (pasta_parceiros / "binario.yaml").write_bytes(b"\xff\xfe\xfd")
    (pasta_parceiros / "sem_odbl.yaml").write_text(
        "# Copyright (C) 2026 Aresta Climb Contributors\npicos: []\n",
        encoding="utf-8",
    )
    (pasta_parceiros / "sem_copy.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\npicos: []\n",
        encoding="utf-8",
    )

    erros = verificar_odbl_e_copyright_parceiros(tmp_path)
    assert any("sem ODbL-1.0" in e for e in erros)
    assert any("sem Copyright correto" in e for e in erros)

    # validar_todos_cabecalhos_e_licencas deve incluir erros de parceiros/
    (tmp_path / "ok.py").write_text(
        "# SPDX-License-Identifier: MPL-2.0\n# Copyright (C) 2026 Aresta Climb Contributors\n",
        encoding="utf-8",
    )
    db_dir = tmp_path / "database" / "pico"
    db_dir.mkdir(parents=True)
    (db_dir / "croqui.yaml").write_text(
        "# SPDX-License-Identifier: ODbL-1.0\n# Copyright (C) 2026 Aresta Climb Contributors\n",
        encoding="utf-8",
    )
    erros_totais = validar_todos_cabecalhos_e_licencas(tmp_path)
    assert any("parceiros" in e for e in erros_totais)
