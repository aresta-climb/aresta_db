# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes orientados a comportamento para a fachada pública `editor.plataforma`,
utilizando `AdaptadorPlataformaFake` sem mocks internos nem `monkeypatch.setattr`.
"""

import sys
from pathlib import Path

from editor.plataforma import (
    StatusAtualizacao,
    _AdaptadorPadraoFallback,
    aplicar_icone_janela_nativa,
    configurar_ambiente_plataforma,
    configurar_cofre_credenciais,
    configurar_identidade_processo,
    configurar_presenca_barra_de_tarefas,
    definir_adaptador_plataforma,
    limpar_cache_adaptadores_plataforma,
    normalizar_caminho_estendido,
    obter_adaptador_plataforma,
    obter_diretorio_dados_usuario,
    obter_identificador_plataforma,
    obter_nome_icone_preferencial,
    solicitar_instalacao_atualizacao,
    trazer_janela_para_frente,
    validar_dependencias_nativas,
    verificar_atualizacoes_disponiveis,
)
from editor.plataforma.adaptador_plataforma_fake import AdaptadorPlataformaFake
from editor.plataforma.contrato import ResultadoAtualizacao


def test_obter_adaptador_plataforma_despacho_e_cache() -> None:
    """Valida a resolução e cache por plataforma (`win32`, `linux`, `darwin`, genérica e padrão)."""
    anterior = definir_adaptador_plataforma(None)
    limpar_cache_adaptadores_plataforma()
    try:
        assert obter_identificador_plataforma() == sys.platform

        for plat in ("win32", "linux", "darwin", "freebsd"):
            primeiro = obter_adaptador_plataforma(plataforma=plat)
            segundo = obter_adaptador_plataforma(plataforma=plat)
            assert primeiro is segundo

        padrao = obter_adaptador_plataforma()
        assert padrao is obter_adaptador_plataforma()
    finally:
        limpar_cache_adaptadores_plataforma()
        definir_adaptador_plataforma(anterior)


def test_funcoes_conveniencia_fachada_com_adaptador_fake(tmp_path: Path) -> None:
    """Garante que todas as funções públicas da fachada delegam para o adaptador ativo."""
    fake = AdaptadorPlataformaFake(
        diretorio_dados=tmp_path,
        resultado_atualizacao_inicial=ResultadoAtualizacao(
            status=StatusAtualizacao.SEM_ATUALIZACAO
        ),
    )
    anterior = definir_adaptador_plataforma(fake)
    try:
        assert obter_adaptador_plataforma() is fake

        configurar_ambiente_plataforma()
        icone = tmp_path / "logo.ico"
        assert configurar_presenca_barra_de_tarefas(42, caminho_icone=icone) is True
        assert fake.janelas_barra_tarefas == [(42, str(icone))]

        assert (
            configurar_identidade_processo(
                "aresta.app", nome_exibicao="Editor Aresta", caminho_icone=icone
            )
            is True
        )
        assert fake.identidades_configuradas == [("aresta.app", "Editor Aresta", str(icone))]

        assert aplicar_icone_janela_nativa(42, caminho_icone=icone) is True
        assert fake.icones_aplicados == [(42, str(icone))]

        assert trazer_janela_para_frente(42) is True
        assert obter_diretorio_dados_usuario() == tmp_path

        res = verificar_atualizacoes_disponiveis()
        assert res.status == StatusAtualizacao.SEM_ATUALIZACAO
        assert solicitar_instalacao_atualizacao(res) is True
        assert fake.instalacoes_solicitadas == [res]

        assert obter_nome_icone_preferencial() == "logo_app.png"
        assert configurar_cofre_credenciais() is True
        assert normalizar_caminho_estendido(tmp_path / "arq.yaml") == str(
            (tmp_path / "arq.yaml").resolve()
        )
        assert validar_dependencias_nativas() == []
    finally:
        definir_adaptador_plataforma(anterior)


def test_adaptador_padrao_fallback_completo() -> None:
    """Garante que a implementação neutra de fallback atende a todos os métodos do protocolo."""
    adaptador = _AdaptadorPadraoFallback()

    adaptador.configurar_ambiente_plataforma()
    assert adaptador.configurar_presenca_barra_de_tarefas(1, "logo.png") is True
    assert adaptador.configurar_identidade_processo("app", "App", "logo.png") is True
    assert adaptador.aplicar_icone_janela_nativa(1, "logo.png") is True
    assert adaptador.trazer_janela_para_frente(1) is True
    assert isinstance(adaptador.obter_diretorio_dados_usuario(), Path)
    res = adaptador.verificar_atualizacoes_disponiveis()
    assert res.status == StatusAtualizacao.NAO_APLICAVEL
    assert adaptador.solicitar_instalacao_atualizacao() is False
    assert adaptador.obter_nome_icone_preferencial() == "logo_app.png"
    assert adaptador.configurar_cofre_credenciais() is False
    assert adaptador.normalizar_caminho_estendido("") == ""
    assert isinstance(adaptador.normalizar_caminho_estendido("teste"), str)
    assert adaptador.validar_dependencias_nativas() == []
