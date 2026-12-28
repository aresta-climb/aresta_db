# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import os
import tempfile
from pathlib import Path

import pytest

from editor.release_tools.bump_version import (
    SemVerError,
    bump_version_file,
    bump_version_lockfile,
    bump_version_metainfo,
    compare_semver,
    main,
    sincronizar_versoes,
)


def test_bump_version_sucesso():
    # Cria um arquivo temporário simulando version.py
    with tempfile.NamedTemporaryFile(mode="w+", delete=False, suffix=".py", encoding="utf-8") as f:
        f.write('# Comentário inicial\nVERSION = "1.0.0"\n# Fim\n')
        temp_path = f.name

    try:
        bump_version_file(temp_path, "1.2.3")

        with open(temp_path, encoding="utf-8") as f:
            content = f.read()

        assert 'VERSION = "1.2.3"' in content
        assert "# Comentário inicial" in content
        assert "# Fim" in content
    finally:
        os.remove(temp_path)


def test_bump_version_toml_sucesso():
    # Cria um arquivo temporário simulando pyproject.toml
    with tempfile.NamedTemporaryFile(
        mode="w+", delete=False, suffix=".toml", encoding="utf-8"
    ) as f:
        f.write('[project]\nname = "aresta-db"\nversion = "1.0.0"\ndescription = "Teste"\n')
        temp_path = f.name

    try:
        bump_version_file(temp_path, "1.2.3")

        with open(temp_path, encoding="utf-8") as f:
            content = f.read()

        assert 'version = "1.2.3"' in content
        assert "[project]" in content
    finally:
        os.remove(temp_path)


def test_bump_version_nova_versao_com_dev():
    with tempfile.NamedTemporaryFile(mode="w+", delete=False, suffix=".py", encoding="utf-8") as f:
        f.write('VERSION = "1.2.3"\n')
        temp_path = f.name

    try:
        bump_version_file(temp_path, "1.3.0-dev")
        with open(temp_path, encoding="utf-8") as f:
            content = f.read()
        assert 'VERSION = "1.3.0-dev"' in content
    finally:
        os.remove(temp_path)


def test_bump_version_formato_semver_invalido():
    with tempfile.NamedTemporaryFile(mode="w+", delete=False, suffix=".py", encoding="utf-8") as f:
        f.write('VERSION = "1.2.3"\n')
        temp_path = f.name

    try:
        with pytest.raises(SemVerError):
            bump_version_file(temp_path, "versao-errada")
    finally:
        os.remove(temp_path)


def test_bump_version_arquivo_sem_versao():
    with tempfile.NamedTemporaryFile(mode="w+", delete=False, suffix=".py", encoding="utf-8") as f:
        f.write('ALGUM_OUTRO_ATRIBUTO = "1.2.3"\n')
        temp_path = f.name

    try:
        with pytest.raises(ValueError, match="Padrão VERSION = .* não encontrado"):
            bump_version_file(temp_path, "1.2.3")
    finally:
        os.remove(temp_path)


def test_sincronizar_versoes(tmp_path):
    # Cria estrutura simulada
    pasta_editor_core = tmp_path / "editor" / "core"
    pasta_editor_core.mkdir(parents=True)
    arquivo_version_py = pasta_editor_core / "version.py"
    arquivo_pyproject = tmp_path / "pyproject.toml"

    arquivo_version_py.write_text('VERSION = "1.0.0"\n', encoding="utf-8")
    arquivo_pyproject.write_text('[project]\nversion = "1.0.0"\n', encoding="utf-8")

    atualizados = sincronizar_versoes("1.1.0", raiz=tmp_path)
    assert len(atualizados) == 2

    assert 'VERSION = "1.1.0"' in arquivo_version_py.read_text(encoding="utf-8")
    assert 'version = "1.1.0"' in arquivo_pyproject.read_text(encoding="utf-8")


def test_bump_version_com_type_annotation_str():
    # Simula version.py com anotação de tipo VERSION: str = "0.0.7-dev"
    with tempfile.NamedTemporaryFile(mode="w+", delete=False, suffix=".py", encoding="utf-8") as f:
        f.write('# Comentário\nVERSION: str = "0.0.7-dev"\n')
        temp_path = f.name

    try:
        bump_version_file(temp_path, "0.2.1-dev")
        with open(temp_path, encoding="utf-8") as f:
            content = f.read()
        assert 'VERSION: str = "0.2.1-dev"' in content
        assert "# Comentário" in content
    finally:
        os.remove(temp_path)


def test_bump_version_com_type_annotation_complexa():
    with tempfile.NamedTemporaryFile(mode="w+", delete=False, suffix=".py", encoding="utf-8") as f:
        f.write('VERSION: Final[str] = "1.0.0"\n')
        temp_path = f.name

    try:
        bump_version_file(temp_path, "1.1.0")
        with open(temp_path, encoding="utf-8") as f:
            content = f.read()
        assert 'VERSION: Final[str] = "1.1.0"' in content
    finally:
        os.remove(temp_path)


def test_bump_version_lockfile_sucesso(tmp_path):
    arquivo_lock = tmp_path / "uv.lock"
    conteudo_inicial = (
        "[[package]]\n"
        'name = "outra-lib"\n'
        'version = "1.0.0"\n\n'
        "[[package]]\n"
        'name = "aresta-db"\n'
        'version = "1.0.0"\n'
        'source = { virtual = "." }\n\n'
        "[[package]]\n"
        'name = "mais-uma"\n'
        'version = "2.0.0"\n'
    )
    arquivo_lock.write_text(conteudo_inicial, encoding="utf-8")

    bump_version_lockfile(arquivo_lock, "1.2.3")

    conteudo_final = arquivo_lock.read_text(encoding="utf-8")
    assert 'version = "1.2.3"' in conteudo_final
    assert 'name = "outra-lib"\nversion = "1.0.0"' in conteudo_final
    assert 'name = "mais-uma"\nversion = "2.0.0"' in conteudo_final


def test_bump_version_lockfile_pacote_inexistente(tmp_path):
    arquivo_lock = tmp_path / "uv.lock"
    arquivo_lock.write_text(
        '[[package]]\nname = "outra-lib"\nversion = "1.0.0"\n', encoding="utf-8"
    )

    with pytest.raises(ValueError, match="Pacote 'aresta-db' não encontrado"):
        bump_version_lockfile(arquivo_lock, "1.2.3")


def test_bump_version_lockfile_versao_menor_ou_igual(tmp_path):
    arquivo_lock = tmp_path / "uv.lock"
    arquivo_lock.write_text(
        '[[package]]\nname = "aresta-db"\nversion = "1.5.0"\n', encoding="utf-8"
    )

    with pytest.raises(SemVerError):
        bump_version_lockfile(arquivo_lock, "1.4.0")


def test_sincronizar_versoes_com_uv_lock(tmp_path):
    pasta_editor_core = tmp_path / "editor" / "core"
    pasta_editor_core.mkdir(parents=True)
    arquivo_version_py = pasta_editor_core / "version.py"
    arquivo_pyproject = tmp_path / "pyproject.toml"
    arquivo_uv_lock = tmp_path / "uv.lock"

    arquivo_version_py.write_text('VERSION = "1.0.0"\n', encoding="utf-8")
    arquivo_pyproject.write_text(
        '[project]\nname = "aresta-db"\nversion = "1.0.0"\n', encoding="utf-8"
    )
    arquivo_uv_lock.write_text(
        '[[package]]\nname = "aresta-db"\nversion = "1.0.0"\n', encoding="utf-8"
    )

    atualizados = sincronizar_versoes("1.1.0", raiz=tmp_path)
    assert len(atualizados) == 3
    assert arquivo_uv_lock in atualizados

    assert 'VERSION = "1.1.0"' in arquivo_version_py.read_text(encoding="utf-8")
    assert 'version = "1.1.0"' in arquivo_pyproject.read_text(encoding="utf-8")
    assert 'version = "1.1.0"' in arquivo_uv_lock.read_text(encoding="utf-8")


def test_bump_version_lockfile_versao_antes_do_nome(tmp_path):
    arquivo_lock = tmp_path / "uv.lock"
    conteudo_inicial = (
        '[[package]]\nversion = "1.0.0"\nname = "aresta-db"\nsource = { virtual = "." }\n'
    )
    arquivo_lock.write_text(conteudo_inicial, encoding="utf-8")

    bump_version_lockfile(arquivo_lock, "1.2.3")

    conteudo_final = arquivo_lock.read_text(encoding="utf-8")
    assert 'version = "1.2.3"' in conteudo_final
    assert 'name = "aresta-db"' in conteudo_final


def test_bump_version_lockfile_versao_antes_do_nome_menor_ou_igual(tmp_path):
    arquivo_lock = tmp_path / "uv.lock"
    conteudo_inicial = (
        '[[package]]\nversion = "1.5.0"\nname = "aresta-db"\nsource = { virtual = "." }\n'
    )
    arquivo_lock.write_text(conteudo_inicial, encoding="utf-8")

    with pytest.raises(SemVerError):
        bump_version_lockfile(arquivo_lock, "1.4.0")


def test_main_cli_com_um_argumento(tmp_path: Path) -> None:
    pasta_core = tmp_path / "editor" / "core"
    pasta_core.mkdir(parents=True)
    arquivo_version = pasta_core / "version.py"
    arquivo_version.write_text('VERSION = "1.0.0"\n', encoding="utf-8")

    codigo = main(["1.2.0"], raiz=tmp_path)
    assert codigo == 0
    assert 'VERSION = "1.2.0"' in arquivo_version.read_text(encoding="utf-8")


def test_main_cli_sincroniza_a_partir_de_version_py(tmp_path):
    pasta_core = tmp_path / "editor" / "core"
    pasta_core.mkdir(parents=True)
    arquivo_version = pasta_core / "version.py"
    arquivo_version.write_text('VERSION = "1.0.0"\n', encoding="utf-8")

    codigo = main([str(arquivo_version), "1.2.0"])
    assert codigo == 0
    assert 'VERSION = "1.2.0"' in arquivo_version.read_text(encoding="utf-8")


def test_main_cli_argumentos_invalidos_ou_excecao(capsys):
    codigo_sem_args = main(["arg1", "arg2", "arg3"])
    assert codigo_sem_args == 1

    codigo_erro_semver = main(["arquivo.py", "versao-invalida"])
    assert codigo_erro_semver == 1
    saida = capsys.readouterr().err
    assert "Erro:" in saida


def test_bump_version_metainfo_sucesso(tmp_path: Path) -> None:
    arquivo_xml = tmp_path / "com.arestaclimb.Editor.metainfo.xml"
    conteudo_inicial = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<component type="desktop-application">\n'
        "  <id>com.arestaclimb.Editor</id>\n"
        "  <name>Editor Aresta</name>\n"
        "  <releases>\n"
        '    <release version="0.4.4" date="2026-10-09">\n'
        "      <description><p>Versão anterior</p></description>\n"
        "    </release>\n"
        "  </releases>\n"
        "</component>\n"
    )
    arquivo_xml.write_text(conteudo_inicial, encoding="utf-8")

    bump_version_metainfo(arquivo_xml, "0.5.15", data="2026-10-15")

    conteudo_final = arquivo_xml.read_text(encoding="utf-8")
    assert 'version="0.5.15"' in conteudo_final
    assert 'date="2026-10-15"' in conteudo_final
    # Garante que a versão nova está no topo de releases
    idx_nova = conteudo_final.find('version="0.5.15"')
    idx_antiga = conteudo_final.find('version="0.4.4"')
    assert idx_nova < idx_antiga


def test_bump_version_metainfo_ignora_versao_dev(tmp_path: Path) -> None:
    arquivo_xml = tmp_path / "com.arestaclimb.Editor.metainfo.xml"
    conteudo_inicial = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<component type="desktop-application">\n'
        "  <id>com.arestaclimb.Editor</id>\n"
        "  <releases>\n"
        '    <release version="0.5.14" date="2026-10-14" />\n'
        "  </releases>\n"
        "</component>\n"
    )
    arquivo_xml.write_text(conteudo_inicial, encoding="utf-8")

    bump_version_metainfo(arquivo_xml, "0.5.15-dev")

    # Não deve adicionar versão -dev
    conteudo_final = arquivo_xml.read_text(encoding="utf-8")
    assert "0.5.15-dev" not in conteudo_final
    assert "0.5.14" in conteudo_final


def test_sincronizar_versoes_com_metainfo(tmp_path: Path) -> None:
    pasta_core = tmp_path / "editor" / "core"
    pasta_core.mkdir(parents=True)
    arquivo_version_py = pasta_core / "version.py"
    arquivo_pyproject = tmp_path / "pyproject.toml"
    arquivo_uv_lock = tmp_path / "uv.lock"

    pasta_flatpak = tmp_path / "editor" / "flatpak"
    pasta_flatpak.mkdir(parents=True)
    arquivo_metainfo = pasta_flatpak / "com.arestaclimb.Editor.metainfo.xml"

    arquivo_version_py.write_text('VERSION = "1.0.0"\n', encoding="utf-8")
    arquivo_pyproject.write_text(
        '[project]\nname = "aresta-db"\nversion = "1.0.0"\n', encoding="utf-8"
    )
    arquivo_uv_lock.write_text(
        '[[package]]\nname = "aresta-db"\nversion = "1.0.0"\n', encoding="utf-8"
    )
    arquivo_metainfo.write_text(
        '<component><releases><release version="1.0.0" date="2026-10-01"/></releases></component>\n',
        encoding="utf-8",
    )

    atualizados = sincronizar_versoes("1.1.0", raiz=tmp_path)
    assert len(atualizados) == 4
    assert arquivo_metainfo in atualizados
    assert 'version="1.1.0"' in arquivo_metainfo.read_text(encoding="utf-8")


def test_bump_version_metainfo_com_descricao_personalizada(tmp_path: Path) -> None:
    arquivo_xml = tmp_path / "com.arestaclimb.Editor.metainfo.xml"
    conteudo_inicial = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<component type="desktop-application">\n'
        "  <releases>\n"
        '    <release version="0.4.4" date="2026-10-09">\n'
        "      <description><p>Versão anterior</p></description>\n"
        "    </release>\n"
        "  </releases>\n"
        "</component>\n"
    )
    arquivo_xml.write_text(conteudo_inicial, encoding="utf-8")

    bump_version_metainfo(
        arquivo_xml,
        "0.5.15",
        data="2026-10-15",
        descricao_release="Novas funcionalidades e correção de bugs na diagramação.",
    )

    conteudo_final = arquivo_xml.read_text(encoding="utf-8")
    assert "<p>Novas funcionalidades e correção de bugs na diagramação.</p>" in conteudo_final


def test_main_cli_com_flag_descricao(tmp_path: Path) -> None:
    pasta_core = tmp_path / "editor" / "core"
    pasta_core.mkdir(parents=True)
    arquivo_version = pasta_core / "version.py"
    arquivo_version.write_text('VERSION = "1.0.0"\n', encoding="utf-8")

    pasta_flatpak = tmp_path / "editor" / "flatpak"
    pasta_flatpak.mkdir(parents=True)
    arquivo_metainfo = pasta_flatpak / "com.arestaclimb.Editor.metainfo.xml"
    arquivo_metainfo.write_text(
        '<component><releases><release version="1.0.0" date="2026-10-01"/></releases></component>\n',
        encoding="utf-8",
    )

    codigo = main(
        [
            str(arquivo_version),
            "1.2.0",
            "--descricao",
            "Melhorias no traçado de vias.",
        ]
    )
    assert codigo == 0
    assert 'VERSION = "1.2.0"' in arquivo_version.read_text(encoding="utf-8")
    assert "<p>Melhorias no traçado de vias.</p>" in arquivo_metainfo.read_text(encoding="utf-8")


def test_bump_version_lockfile_promove_pep440_dev0_para_versao_final(tmp_path: Path) -> None:
    """Deve permitir promover versão PEP 440 '0.6.10.dev0' do uv.lock para '0.6.10'."""
    arquivo_lock = tmp_path / "uv.lock"
    arquivo_lock.write_text(
        '[[package]]\nname = "aresta-db"\nversion = "0.6.10.dev0"\nsource = { virtual = "." }\n',
        encoding="utf-8",
    )

    bump_version_lockfile(arquivo_lock, "0.6.10")

    assert 'version = "0.6.10"' in arquivo_lock.read_text(encoding="utf-8")


def test_bump_version_lockfile_promove_pep440_rc_para_versao_final(tmp_path: Path) -> None:
    """Deve permitir promover pré-lançamento PEP 440 '0.6.10rc1' para '0.6.10'."""
    arquivo_lock = tmp_path / "uv.lock"
    arquivo_lock.write_text(
        '[[package]]\nname = "aresta-db"\nversion = "0.6.10rc1"\nsource = { virtual = "." }\n',
        encoding="utf-8",
    )

    bump_version_lockfile(arquivo_lock, "0.6.10")

    assert 'version = "0.6.10"' in arquivo_lock.read_text(encoding="utf-8")


def test_bump_version_lockfile_rejeita_rebaixamento_de_final_para_dev(tmp_path: Path) -> None:
    """Não deve permitir rebaixar versão estável '0.6.10' para '0.6.10-dev'."""
    arquivo_lock = tmp_path / "uv.lock"
    arquivo_lock.write_text(
        '[[package]]\nname = "aresta-db"\nversion = "0.6.10"\nsource = { virtual = "." }\n',
        encoding="utf-8",
    )

    with pytest.raises(SemVerError):
        bump_version_lockfile(arquivo_lock, "0.6.10-dev")


def test_sincronizar_versoes_com_uv_lock_pep440_dev0(tmp_path: Path) -> None:
    """Sincroniza version.py (-dev), pyproject.toml (-dev) e uv.lock (.dev0) para a release oficial."""
    pasta_core = tmp_path / "editor" / "core"
    pasta_core.mkdir(parents=True)
    arquivo_version = pasta_core / "version.py"
    arquivo_pyproject = tmp_path / "pyproject.toml"
    arquivo_uv_lock = tmp_path / "uv.lock"

    arquivo_version.write_text('VERSION: str = "0.6.10-dev"\n', encoding="utf-8")
    arquivo_pyproject.write_text(
        '[project]\nname = "aresta-db"\nversion = "0.6.10-dev"\n', encoding="utf-8"
    )
    arquivo_uv_lock.write_text(
        '[[package]]\nname = "aresta-db"\nversion = "0.6.10.dev0"\nsource = { virtual = "." }\n',
        encoding="utf-8",
    )

    atualizados = sincronizar_versoes("0.6.10", raiz=tmp_path)

    assert len(atualizados) == 3
    assert 'VERSION: str = "0.6.10"' in arquivo_version.read_text(encoding="utf-8")
    assert 'version = "0.6.10"' in arquivo_pyproject.read_text(encoding="utf-8")
    assert 'version = "0.6.10"' in arquivo_uv_lock.read_text(encoding="utf-8")


def test_compare_semver_pre_releases_e_casos_de_borda() -> None:
    """Cobre comparações inválidas, iguais, numéricas, textuais e tamanhos distintos de pré-release."""
    assert compare_semver("invalida", "1.0.0") == 0
    assert compare_semver("1.0.0", "invalida") == 0
    assert compare_semver("1.0.0", "1.0.0") == 0
    assert compare_semver("1.0.0-alpha.1", "1.0.0-alpha.1") == 0
    assert compare_semver("1.0.0-alpha.2", "1.0.0-alpha.1") == 1
    assert compare_semver("1.0.0-alpha.1", "1.0.0-alpha.2") == -1
    assert compare_semver("1.0.0-beta", "1.0.0-alpha") == 1
    assert compare_semver("1.0.0-alpha", "1.0.0-beta") == -1
    assert compare_semver("1.0.0-alpha.1", "1.0.0-alpha") == 1
    assert compare_semver("1.0.0-alpha", "1.0.0-alpha.1") == -1


def test_bump_version_file_e_metainfo_casos_de_borda(tmp_path: Path) -> None:
    """Cobre erros em TOML sem versão, downgrade em version.py, metainfo ausente/duplicado/sem releases."""
    toml_sem_versao = tmp_path / "pyproject.toml"
    toml_sem_versao.write_text('[project]\nname = "aresta-db"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="Padrão version ="):
        bump_version_file(toml_sem_versao, "1.0.0")

    py_v2 = tmp_path / "version.py"
    py_v2.write_text('VERSION = "2.0.0"\n', encoding="utf-8")
    with pytest.raises(SemVerError, match="estritamente maior"):
        bump_version_file(py_v2, "1.5.0")

    # Metainfo inexistente retorna False
    assert bump_version_metainfo(tmp_path / "nao_existe.xml", "1.0.0") is False

    # Metainfo sem bloco <releases> cria bloco antes de </component> e evita duplicação
    xml_sem_releases = tmp_path / "app.metainfo.xml"
    xml_sem_releases.write_text(
        '<component type="desktop-application">\n  <id>com.arestaclimb.Editor</id>\n</component>\n',
        encoding="utf-8",
    )
    assert bump_version_metainfo(xml_sem_releases, "1.2.0", data="2026-10-20") is True
    conteudo_xml = xml_sem_releases.read_text(encoding="utf-8")
    assert "<releases>" in conteudo_xml and 'version="1.2.0"' in conteudo_xml
    assert bump_version_metainfo(xml_sem_releases, "1.2.0", data="2026-10-20") is False

    # sincronizar_versoes com metainfo presente e versão -dev não inclui metainfo nos atualizados
    raiz_vazia = tmp_path / "raiz_dev"
    pasta_fp = raiz_vazia / "editor" / "flatpak"
    pasta_fp.mkdir(parents=True)
    (pasta_fp / "com.arestaclimb.Editor.metainfo.xml").write_text(
        "<component></component>", encoding="utf-8"
    )
    assert sincronizar_versoes("1.3.0-dev", raiz=raiz_vazia) == []


def test_main_cli_sincroniza_a_partir_de_pyproject_uv_lock_e_arquivo_avulso(
    tmp_path: Path,
) -> None:
    """Cobre auto-sincronização via main() partindo de pyproject.toml, uv.lock, version.py e arquivo avulso."""
    # 1. A partir de pyproject.toml com todos os arquivos presentes
    raiz_toml = tmp_path / "r_toml"
    (raiz_toml / "editor" / "core").mkdir(parents=True)
    (raiz_toml / "editor" / "flatpak").mkdir(parents=True)
    py_t = raiz_toml / "editor" / "core" / "version.py"
    toml_t = raiz_toml / "pyproject.toml"
    lock_t = raiz_toml / "uv.lock"
    meta_t = raiz_toml / "editor" / "flatpak" / "com.arestaclimb.Editor.metainfo.xml"
    py_t.write_text('VERSION = "1.0.0"\n', encoding="utf-8")
    toml_t.write_text('[project]\nversion = "1.0.0"\n', encoding="utf-8")
    lock_t.write_text('[[package]]\nname = "aresta-db"\nversion = "1.0.0"\n', encoding="utf-8")
    meta_t.write_text("<component>\n  <releases>\n  </releases>\n</component>\n", encoding="utf-8")

    assert main([str(toml_t), "1.1.0"]) == 0
    assert 'VERSION = "1.1.0"' in py_t.read_text(encoding="utf-8")
    assert 'version = "1.1.0"' in lock_t.read_text(encoding="utf-8")
    assert 'version="1.1.0"' in meta_t.read_text(encoding="utf-8")

    # 2. A partir de version.py com todos os arquivos presentes
    assert main([str(py_t), "1.2.0"]) == 0
    assert 'version = "1.2.0"' in toml_t.read_text(encoding="utf-8")
    assert 'version = "1.2.0"' in lock_t.read_text(encoding="utf-8")

    # 3. A partir de uv.lock (via bump_version_file no arquivo lock tratado como arquivo com VERSION)
    raiz_lock = tmp_path / "r_lock"
    (raiz_lock / "editor" / "core").mkdir(parents=True)
    (raiz_lock / "editor" / "flatpak").mkdir(parents=True)
    py_l = raiz_lock / "editor" / "core" / "version.py"
    toml_l = raiz_lock / "pyproject.toml"
    lock_l = raiz_lock / "uv.lock"
    meta_l = raiz_lock / "editor" / "flatpak" / "com.arestaclimb.Editor.metainfo.xml"
    py_l.write_text('VERSION = "1.0.0"\n', encoding="utf-8")
    toml_l.write_text('[project]\nversion = "1.0.0"\n', encoding="utf-8")
    lock_l.write_text('VERSION = "1.0.0"\n', encoding="utf-8")
    meta_l.write_text("<component>\n  <releases>\n  </releases>\n</component>\n", encoding="utf-8")
    assert main([str(lock_l), "1.3.0"]) == 0
    assert 'VERSION = "1.3.0"' in py_l.read_text(encoding="utf-8")
    assert 'version = "1.3.0"' in toml_l.read_text(encoding="utf-8")
    assert 'version="1.3.0"' in meta_l.read_text(encoding="utf-8")

    # 4. Arquivo avulso fora da estrutura padrão (entra no else de dir_raiz)
    avulso = tmp_path / "outro_arquivo.py"
    avulso.write_text('VERSION = "1.0.0"\n', encoding="utf-8")
    assert main([str(avulso), "1.4.0"]) == 0
    assert 'VERSION = "1.4.0"' in avulso.read_text(encoding="utf-8")

    # 5. pyproject.toml e uv.lock isolados (ramos onde irmãos não existem)
    toml_solo = tmp_path / "solo_t" / "pyproject.toml"
    toml_solo.parent.mkdir()
    toml_solo.write_text('[project]\nversion = "1.0.0"\n', encoding="utf-8")
    assert main([str(toml_solo), "1.1.0"]) == 0

    lock_solo = tmp_path / "solo_l" / "uv.lock"
    lock_solo.parent.mkdir()
    lock_solo.write_text('VERSION = "1.0.0"\n', encoding="utf-8")
    assert main([str(lock_solo), "1.1.0"]) == 0
