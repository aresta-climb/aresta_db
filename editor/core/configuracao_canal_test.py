# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path

import pytest

from editor.core.configuracao_canal import (
    CANAL_BETA,
    CANAL_PRODUCAO,
    ConfiguracaoCanal,
    obter_configuracao_canal,
    obter_diretorio_base_recursos,
)


def test_configuracao_canal_producao_explicito() -> None:
    """Valida as propriedades do canal de produção quando fornecido explicitamente."""
    config = obter_configuracao_canal(CANAL_PRODUCAO)
    assert config.eh_beta is False
    assert config.nome_canal == CANAL_PRODUCAO
    assert config.nome_aplicativo == "Editor Aresta"
    assert config.app_user_model_id == "aresta.editor.v1"
    assert config.subdiretorio_recursos == "recursos"
    assert config.titulo_janela() == "Editor Aresta"
    assert config.titulo_janela("1.0.0") == "Editor Aresta v1.0.0"


def test_configuracao_canal_beta_explicito() -> None:
    """Valida as propriedades do canal Beta quando fornecido explicitamente."""
    config = obter_configuracao_canal(CANAL_BETA)
    assert config.eh_beta is True
    assert config.nome_canal == CANAL_BETA
    assert config.nome_aplicativo == "Editor Aresta (Beta)"
    assert config.app_user_model_id == "aresta.editor.beta"
    assert config.subdiretorio_recursos == "recursos_beta"
    assert config.titulo_janela() == "Editor Aresta (Beta)"
    assert config.titulo_janela("1.2.3") == "Editor Aresta (Beta) v1.2.3"


def test_configuracao_canal_variavel_ambiente_beta(monkeypatch: pytest.MonkeyPatch) -> None:
    """Valida a resolução do canal Beta a partir da variável de ambiente ARESTA_CANAL."""
    monkeypatch.setenv("ARESTA_CANAL", "BETA")
    config = obter_configuracao_canal()
    assert config.eh_beta is True
    assert config.nome_canal == CANAL_BETA
    assert config.nome_aplicativo == "Editor Aresta (Beta)"


def test_configuracao_canal_variavel_ambiente_ausente_ou_invalida(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Garante fallback seguro para produção caso a variável esteja ausente, vazia ou com valor desconhecido."""
    monkeypatch.delenv("ARESTA_CANAL", raising=False)
    config = obter_configuracao_canal()
    assert config.eh_beta is False
    assert config.nome_canal == CANAL_PRODUCAO

    monkeypatch.setenv("ARESTA_CANAL", "desconhecido")
    config = obter_configuracao_canal()
    assert config.eh_beta is False
    assert config.nome_canal == CANAL_PRODUCAO


def test_configuracao_canal_obter_caminho_recurso(tmp_path: Path) -> None:
    """Testa a resolução de caminhos de recursos gráficos com suporte a diretório base."""
    dir_editor = tmp_path / "editor"
    dir_recursos_padrao = dir_editor / "recursos"
    dir_recursos_beta = dir_editor / "recursos_beta"

    dir_recursos_padrao.mkdir(parents=True)
    dir_recursos_beta.mkdir(parents=True)

    logo_padrao = dir_recursos_padrao / "logo_splash.png"
    logo_padrao.write_bytes(b"logo_laranja")

    logo_beta = dir_recursos_beta / "logo_splash.png"
    logo_beta.write_bytes(b"logo_azul")

    # Canal Beta encontra o recurso em recursos_beta
    config_beta = ConfiguracaoCanal(CANAL_BETA, diretorio_base=dir_editor)
    assert config_beta.obter_caminho_recurso("logo_splash.png") == logo_beta

    # Se um recurso não existir em recursos_beta, faz fallback seguro para recursos padrão
    outro_recurso_padrao = dir_recursos_padrao / "outro.png"
    outro_recurso_padrao.write_bytes(b"outro")
    assert config_beta.obter_caminho_recurso("outro.png") == outro_recurso_padrao

    # Canal Produção busca direto em recursos padrão
    config_prod = ConfiguracaoCanal(CANAL_PRODUCAO, diretorio_base=dir_editor)
    assert config_prod.obter_caminho_recurso("logo_splash.png") == logo_padrao

    # Recurso inexistente retorna o caminho do canal
    assert (
        config_beta.obter_caminho_recurso("arquivo_inexistente.png")
        == dir_recursos_beta / "arquivo_inexistente.png"
    )


def test_configuracao_canal_obter_caminho_recurso_ambiente_pyinstaller(tmp_path: Path) -> None:
    """Garante que a resolução de recursos funcione no executável congelado com diretório _MEIPASS."""
    dir_meipass = tmp_path / "meipass_bundle"
    dir_recursos_beta = dir_meipass / "recursos_beta"
    dir_recursos_beta.mkdir(parents=True)
    logo_beta = dir_recursos_beta / "logo_splash.png"
    logo_beta.write_bytes(b"logo_azul_empacotada")

    base_resolvida = obter_diretorio_base_recursos(diretorio_meipass=dir_meipass)
    assert base_resolvida == dir_meipass

    config_beta = ConfiguracaoCanal(CANAL_BETA, diretorio_base=base_resolvida)
    assert config_beta.obter_caminho_recurso("logo_splash.png") == logo_beta


def test_configuracao_canal_deteccao_automatica_em_pacote_pyinstaller(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Garante que o canal Beta seja detectado no executável empacotado via canal.txt sem variável de ambiente."""
    monkeypatch.delenv("ARESTA_CANAL", raising=False)
    dir_meipass = tmp_path / "meipass_bundle"
    dir_meipass.mkdir(parents=True)
    (dir_meipass / "canal.txt").write_text("beta", encoding="utf-8")

    config = obter_configuracao_canal(congelado=True, diretorio_meipass=dir_meipass)
    assert config.eh_beta is True
    assert config.nome_canal == CANAL_BETA
    assert config.nome_aplicativo == "Editor Aresta (Beta)"


def test_configuracao_canal_deteccao_automatica_por_pasta_recursos_beta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Garante que o canal Beta seja detectado se recursos_beta existir no pacote PyInstaller."""
    monkeypatch.delenv("ARESTA_CANAL", raising=False)
    dir_meipass = tmp_path / "meipass_bundle"
    (dir_meipass / "recursos_beta").mkdir(parents=True)

    config = obter_configuracao_canal(congelado=True, diretorio_meipass=dir_meipass)
    assert config.eh_beta is True
    assert config.nome_canal == CANAL_BETA

    dir_sem_beta = tmp_path / "meipass_prod"
    dir_sem_beta.mkdir(parents=True)
    config_prod = obter_configuracao_canal(congelado=True, diretorio_meipass=dir_sem_beta)
    assert config_prod.eh_beta is False
    assert config_prod.nome_canal == CANAL_PRODUCAO


def test_obter_diretorio_base_recursos(tmp_path: Path) -> None:
    """Garante que obter_diretorio_base_recursos respeita o parâmetro informado."""
    caminho_customizado = tmp_path / "custom"
    assert obter_diretorio_base_recursos(caminho_customizado) == caminho_customizado


def test_obter_caminho_icone_aplicacao_ico_com_fallback_png(tmp_path: Path) -> None:
    """Valida a resolução do ícone nativo .ico com fallback para .png quando ausente."""
    dir_editor = tmp_path / "editor"
    dir_recursos_padrao = dir_editor / "recursos"
    dir_recursos_beta = dir_editor / "recursos_beta"
    dir_recursos_padrao.mkdir(parents=True)
    dir_recursos_beta.mkdir(parents=True)

    png_padrao = dir_recursos_padrao / "logo_app.png"
    png_padrao.write_bytes(b"png_padrao")
    (dir_recursos_beta / "logo_app.png").write_bytes(b"png_beta")
    ico_padrao = dir_recursos_padrao / "logo.ico"
    ico_padrao.write_bytes(b"ico_padrao")
    ico_beta = dir_recursos_beta / "logo.ico"
    ico_beta.write_bytes(b"ico_beta")

    config_prod = ConfiguracaoCanal(CANAL_PRODUCAO, diretorio_base=dir_editor)
    assert (
        config_prod.obter_caminho_icone_aplicacao(resolvedor_icone=lambda: "logo.ico") == ico_padrao
    )

    config_beta = ConfiguracaoCanal(CANAL_BETA, diretorio_base=dir_editor)
    assert (
        config_beta.obter_caminho_icone_aplicacao(resolvedor_icone=lambda: "logo.ico") == ico_beta
    )

    ico_padrao.unlink()
    assert (
        config_prod.obter_caminho_icone_aplicacao(resolvedor_icone=lambda: "logo.ico") == png_padrao
    )


def test_obter_caminho_icone_aplicacao_plataforma_padrao_e_png(tmp_path: Path) -> None:
    """Garante que a resolução padrão de plataforma e a preferência PNG funcionam sem mocks."""
    dir_editor = tmp_path / "editor"
    dir_recursos_padrao = dir_editor / "recursos"
    dir_recursos_padrao.mkdir(parents=True)

    png_padrao = dir_recursos_padrao / "logo_app.png"
    png_padrao.write_bytes(b"png_padrao")
    (dir_recursos_padrao / "logo.ico").write_bytes(b"ico_padrao")
    (dir_recursos_padrao / "logo.icns").write_bytes(b"icns_padrao")

    config_prod = ConfiguracaoCanal(CANAL_PRODUCAO, diretorio_base=dir_editor)
    # Caminho padrão de produção (consulta editor.plataforma real)
    assert config_prod.obter_caminho_icone_aplicacao().exists()
    assert (
        config_prod.obter_caminho_icone_aplicacao(resolvedor_icone=lambda: "logo_app.png")
        == png_padrao
    )


def test_obter_caminho_icone_aplicacao_plataforma_icns(tmp_path: Path) -> None:
    """Valida a resolução do ícone nativo .icns com fallback para .png quando ausente."""
    dir_editor = tmp_path / "editor"
    dir_recursos_padrao = dir_editor / "recursos"
    dir_recursos_beta = dir_editor / "recursos_beta"
    dir_recursos_padrao.mkdir(parents=True)
    dir_recursos_beta.mkdir(parents=True)

    png_padrao = dir_recursos_padrao / "logo_app.png"
    png_padrao.write_bytes(b"png_padrao")
    (dir_recursos_beta / "logo_app.png").write_bytes(b"png_beta")
    icns_padrao = dir_recursos_padrao / "logo.icns"
    icns_padrao.write_bytes(b"icns_padrao")
    icns_beta = dir_recursos_beta / "logo.icns"
    icns_beta.write_bytes(b"icns_beta")

    config_prod = ConfiguracaoCanal(CANAL_PRODUCAO, diretorio_base=dir_editor)
    assert (
        config_prod.obter_caminho_icone_aplicacao(resolvedor_icone=lambda: "logo.icns")
        == icns_padrao
    )

    config_beta = ConfiguracaoCanal(CANAL_BETA, diretorio_base=dir_editor)
    assert (
        config_beta.obter_caminho_icone_aplicacao(resolvedor_icone=lambda: "logo.icns") == icns_beta
    )

    icns_padrao.unlink()
    assert (
        config_prod.obter_caminho_icone_aplicacao(resolvedor_icone=lambda: "logo.icns")
        == png_padrao
    )


def test_obter_caminho_icone_aplicacao_falha_modulo_plataforma(tmp_path: Path) -> None:
    """Garante fallback gracioso para logo_app.png caso ocorra falha ao consultar a plataforma."""
    dir_editor = tmp_path / "editor"
    dir_recursos_padrao = dir_editor / "recursos"
    dir_recursos_padrao.mkdir(parents=True)

    png_padrao = dir_recursos_padrao / "logo_app.png"
    png_padrao.write_bytes(b"png_padrao")

    def _falhar() -> str:
        raise RuntimeError("Falha de plataforma")

    config_prod = ConfiguracaoCanal(CANAL_PRODUCAO, diretorio_base=dir_editor)
    assert config_prod.obter_caminho_icone_aplicacao(resolvedor_icone=_falhar) == png_padrao
