# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes comportamentais e guardião AST da governança da suíte de testes do `aresta_db`.
"""

from __future__ import annotations

from pathlib import Path

from tests.governanca_testes import (
    MetricasArquivoGovernanca,
    analisar_arquivo_governanca,
    coletar_arquivos_python_em_database,
    coletar_arquivos_sem_espelho_teste,
    coletar_imports_fake_em_producao,
    coletar_metricas_repositorio,
    coletar_testes_prefixo_legado,
    validar_governanca_zero,
)

RAIZ_REPOSITORIO = Path(__file__).resolve().parent.parent


def test_analisar_arquivo_detecta_unittest_mock_e_mocker(tmp_path: Path) -> None:
    arq = tmp_path / "modulo_test.py"
    arq.write_text(
        "from unittest.mock import MagicMock, patch\n"
        "\n"
        "def test_exemplo(mocker):\n"
        "    m = MagicMock()\n"
        "    with patch('os.getcwd'):\n"
        "        mocker.patch('os.listdir')\n"
        "        assert m is not None\n",
        encoding="utf-8",
    )
    metricas = analisar_arquivo_governanca(arq, eh_teste=True, raiz=tmp_path)
    # 1 import + 1 MagicMock + 1 patch + 1 mocker param + 1 mocker.patch = 5
    assert metricas.unittest_mock == 5
    assert metricas.monkeypatch_mutacao == 0


def test_analisar_arquivo_distingue_monkeypatch_mutacao_de_setenv(tmp_path: Path) -> None:
    arq = tmp_path / "env_test.py"
    arq.write_text(
        "def test_env(monkeypatch):\n"
        "    monkeypatch.setenv('ARESTA_CANAL', 'beta')\n"
        "    monkeypatch.delenv('OUTRA', raising=False)\n"
        "    monkeypatch.chdir('.')\n"
        "    monkeypatch.setattr('sys.platform', 'linux')\n"
        "    monkeypatch.delattr('sys', '_MEIPASS', raising=False)\n"
        "    monkeypatch.setitem({}, 'a', 1)\n"
        "    monkeypatch.delitem({'a': 1}, 'a')\n",
        encoding="utf-8",
    )
    metricas = analisar_arquivo_governanca(arq, eh_teste=True, raiz=tmp_path)
    assert metricas.monkeypatch_mutacao == 4
    assert metricas.unittest_mock == 0


def test_analisar_arquivo_conta_chamadas_privadas_exceto_self_e_models(tmp_path: Path) -> None:
    pasta_views = tmp_path / "editor" / "views"
    pasta_views.mkdir(parents=True)
    arq_view = pasta_views / "widget_test.py"
    arq_view.write_text(
        "class TestWidget:\n"
        "    def _helper(self): pass\n"
        "    def test_algo(self):\n"
        "        self._helper()\n"
        "        obj._interno()\n"
        "        obj.__str__()\n",
        encoding="utf-8",
    )
    m_view = analisar_arquivo_governanca(arq_view, eh_teste=True, raiz=tmp_path)
    assert m_view.chamadas_privadas == 1

    pasta_models = tmp_path / "editor" / "models"
    pasta_models.mkdir(parents=True)
    arq_model = pasta_models / "croqui_model_test.py"
    arq_model.write_text(
        "def test_model(model):\n    model._set_primitivo('a', 'b')\n",
        encoding="utf-8",
    )
    m_model = analisar_arquivo_governanca(arq_model, eh_teste=True, raiz=tmp_path)
    assert m_model.chamadas_privadas == 0


def test_analisar_arquivo_conta_pragma_e_except_silencioso_fora_editor(tmp_path: Path) -> None:
    pasta_scripts = tmp_path / "scripts"
    pasta_scripts.mkdir()
    arq = pasta_scripts / "ferramenta.py"
    arq.write_text(
        "LITERAL_IGNORADO = 'pragma: no cover em string literal nao conta'\n"
        "\n"
        "def rodar():\n"
        "    try:\n"
        "        return 1\n"
        "    except Exception:\n"
        "        pass  # pragma: no cover\n"
        "\n"
        "def rodar_com_log(log):\n"
        "    try:\n"
        "        return 1\n"
        "    except Exception as exc:\n"
        "        log.warning('erro: %s', exc)\n"
        "\n"
        "if __name__ == '__main__':  # pragma: no cover\n"
        "    rodar()\n",
        encoding="utf-8",
    )
    metricas = analisar_arquivo_governanca(arq, eh_teste=False, raiz=tmp_path)
    assert metricas.pragma_no_cover == 1
    assert metricas.except_silencioso_fora_editor == 1


def test_proibicoes_absolutas_detectam_fake_em_prod_sem_espelho_prefixo_e_py_em_database(
    tmp_path: Path,
) -> None:
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "ok.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "scripts" / "ok_test.py").write_text("def test_ok(): pass\n", encoding="utf-8")
    (tmp_path / "scripts" / "sem_teste.py").write_text(
        "from editor.core.telemetria_fake import TransporteSentryFake\n",
        encoding="utf-8",
    )
    (tmp_path / "scripts" / "test_legado.py").write_text("def test_x(): pass\n", encoding="utf-8")
    (tmp_path / "database" / "croqui_x").mkdir(parents=True)
    (tmp_path / "database" / "croqui_x" / "script_solto.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "editor" / "caos").mkdir(parents=True)
    (tmp_path / "editor" / "caos" / "motor.py").write_text(
        "from editor.core.telemetria_fake import TransporteSentryFake\n",
        encoding="utf-8",
    )
    (tmp_path / "editor" / "caos" / "motor_test.py").write_text("pass\n", encoding="utf-8")

    imports_fake = coletar_imports_fake_em_producao(tmp_path)
    assert any("scripts/sem_teste.py" in v for v in imports_fake)
    assert not any("editor/caos/motor.py" in v for v in imports_fake)

    sem_espelho = coletar_arquivos_sem_espelho_teste(tmp_path)
    assert sem_espelho == ["scripts/sem_teste.py"]

    prefixos = coletar_testes_prefixo_legado(tmp_path)
    assert prefixos == ["scripts/test_legado.py"]

    py_db = coletar_arquivos_python_em_database(tmp_path)
    assert py_db == ["database/croqui_x/script_solto.py"]


def test_validar_governanca_zero_rejeita_qualquer_violacao_nas_cinco_metricas() -> None:
    medido = {
        "a_test.py": MetricasArquivoGovernanca(unittest_mock=2, monkeypatch_mutacao=1),
        "b_test.py": MetricasArquivoGovernanca(chamadas_privadas=3),
        "c.py": MetricasArquivoGovernanca(pragma_no_cover=1, except_silencioso_fora_editor=1),
        "limpo_test.py": MetricasArquivoGovernanca(),
    }
    erros = validar_governanca_zero(medido)
    texto = "\n".join(erros)
    assert len(erros) == 5
    assert "a_test.py (unittest_mock): encontrado 2" in texto
    assert "a_test.py (monkeypatch_mutacao): encontrado 1" in texto
    assert "b_test.py (chamadas_privadas): encontrado 3" in texto
    assert "c.py (pragma_no_cover): encontrado 1" in texto
    assert "c.py (except_silencioso_fora_editor): encontrado 1" in texto
    assert "limpo_test.py" not in texto


def test_validar_governanca_zero_aceita_repositorio_limpo() -> None:
    assert validar_governanca_zero({"ok_test.py": MetricasArquivoGovernanca()}) == []


def test_guardiao_repositorio_proibicoes_absolutas() -> None:
    """Garante zero imports *_fake em produção, 100% espelhamento 1:1, zero test_*.py e zero .py em database/."""
    assert coletar_imports_fake_em_producao(RAIZ_REPOSITORIO) == []
    assert coletar_arquivos_sem_espelho_teste(RAIZ_REPOSITORIO) == []
    assert coletar_testes_prefixo_legado(RAIZ_REPOSITORIO) == []
    assert coletar_arquivos_python_em_database(RAIZ_REPOSITORIO) == []


def test_guardiao_repositorio_governanca_zero_absoluto() -> None:
    """Garante tolerância zero absoluta (sem baseline legado) nas 5 métricas AST em todo o repositório."""
    assert not (Path(__file__).resolve().parent / "baseline_governanca_testes.json").exists()
    medido = coletar_metricas_repositorio(RAIZ_REPOSITORIO)
    erros = validar_governanca_zero(medido)
    assert erros == [], "Violações de governança AST detectadas:\n" + "\n".join(erros)
