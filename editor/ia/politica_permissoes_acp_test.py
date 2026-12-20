# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from pathlib import Path

import pytest
from acp.schema import PermissionOption

from editor.ia.politica_permissoes_acp import (
    DecisaoPermissaoAcp,
    PastaIsoladaSessaoAcp,
    PoliticaPermissoesAcp,
    selecionar_opcao_permissao,
)


def test_politica_permite_ferramentas_reversiveis_editor_aresta_em_call_mcp_tool_e_prefixos() -> (
    None
):
    politica = PoliticaPermissoesAcp(id_croqui_sessao="serra_do_cipo")

    res_agy = politica.avaliar(
        nome_ferramenta="call_mcp_tool",
        raw_input={
            "ServerName": "editor-aresta_0fbc1cd8",
            "ToolName": "aresta_alterar_campo",
            "Arguments": {"id_croqui": "serra_do_cipo", "alvo": "uid1"},
        },
    )
    assert res_agy.decisao == DecisaoPermissaoAcp.PERMITIR
    assert res_agy.ferramenta_resolvida == "aresta_alterar_campo"

    res_prefixo = politica.avaliar(
        nome_ferramenta="mcp__editor-aresta__aresta_particionar_pdf_croqui",
        raw_input={"id_croqui": "serra_do_cipo"},
    )
    assert res_prefixo.decisao == DecisaoPermissaoAcp.PERMITIR
    assert res_prefixo.ferramenta_resolvida == "aresta_particionar_pdf_croqui"

    res_dois_pontos = politica.avaliar(
        nome_ferramenta="editor-aresta:aresta_obter_arvore",
        raw_input={},
    )
    assert res_dois_pontos.decisao == DecisaoPermissaoAcp.PERMITIR


def test_politica_exige_confirmacao_para_criar_pull_request_mesmo_embrulhado_em_call_mcp_tool() -> (
    None
):
    politica = PoliticaPermissoesAcp(id_croqui_sessao="pedra_da_gavea")

    res_agy = politica.avaliar(
        nome_ferramenta="call_mcp_tool",
        raw_input={
            "ServerName": "editor-aresta_abc123",
            "ToolName": "aresta_criar_pull_request",
            "Arguments": {"id_croqui": "pedra_da_gavea", "titulo": "Novo setor"},
        },
    )
    assert res_agy.decisao == DecisaoPermissaoAcp.CONFIRMAR_USUARIO
    assert res_agy.ferramenta_resolvida == "aresta_criar_pull_request"

    res_prefixo = politica.avaliar(
        nome_ferramenta="mcp__editor-aresta__aresta_criar_pull_request",
        raw_input={},
    )
    assert res_prefixo.decisao == DecisaoPermissaoAcp.CONFIRMAR_USUARIO


def test_politica_bloqueia_cruzamento_multi_janela_quando_id_croqui_diverge() -> None:
    politica = PoliticaPermissoesAcp(id_croqui_sessao="croqui_janela_a")

    res = politica.avaliar(
        nome_ferramenta="call_mcp_tool",
        raw_input={
            "ServerName": "editor-aresta",
            "ToolName": "aresta_alterar_campo",
            "Arguments": {"id_croqui": "croqui_janela_b"},
        },
    )

    assert res.decisao == DecisaoPermissaoAcp.NEGAR
    assert "id_croqui" in res.motivo

    politica.atualizar_id_croqui_sessao("croqui_janela_b")
    res_pos_handoff = politica.avaliar(
        nome_ferramenta="call_mcp_tool",
        raw_input={
            "ServerName": "editor-aresta",
            "ToolName": "aresta_alterar_campo",
            "Arguments": {"id_croqui": "croqui_janela_b"},
        },
    )
    assert res_pos_handoff.decisao == DecisaoPermissaoAcp.PERMITIR


def test_politica_permite_busca_web_somente_leitura_e_nega_terminal_arquivos_browser_e_outros_mcps() -> (
    None
):
    politica = PoliticaPermissoesAcp(id_croqui_sessao="serra_do_cipo")

    assert (
        politica.avaliar(nome_ferramenta="search_web", raw_input={"query": "Ouro Preto"}).decisao
        == DecisaoPermissaoAcp.PERMITIR
    )
    assert (
        politica.avaliar(nome_ferramenta="web_search", raw_input={}).decisao
        == DecisaoPermissaoAcp.PERMITIR
    )

    for proibida in ("run_command", "write_file", "edit_file", "browser_navigate", "desconhecida"):
        res = politica.avaliar(nome_ferramenta=proibida, raw_input={})
        assert res.decisao == DecisaoPermissaoAcp.NEGAR

    res_outro_mcp = politica.avaliar(
        nome_ferramenta="call_mcp_tool",
        raw_input={"ServerName": "github-externo", "ToolName": "delete_repo"},
    )
    assert res_outro_mcp.decisao == DecisaoPermissaoAcp.NEGAR

    res_call_mcp_invalido = politica.avaliar(nome_ferramenta="call_mcp_tool", raw_input={})
    assert res_call_mcp_invalido.decisao == DecisaoPermissaoAcp.NEGAR

    res_titulo_fallback = politica.avaliar(
        nome_ferramenta="",
        titulo="MCP Tool aresta_pontuar_betas",
        raw_input={"ServerName": "editor-aresta", "ToolName": "aresta_pontuar_betas"},
    )
    assert res_titulo_fallback.decisao == DecisaoPermissaoAcp.PERMITIR


def test_selecionar_opcao_permissao_usa_permission_option_kind() -> None:
    opcoes = [
        PermissionOption(option_id="opt_allow_all", name="Sempre", kind="allow_always"),
        PermissionOption(option_id="opt_allow_1", name="Uma vez", kind="allow_once"),
        PermissionOption(option_id="opt_deny_all", name="Sempre negar", kind="reject_always"),
        PermissionOption(option_id="opt_deny_1", name="Negar", kind="reject_once"),
    ]

    assert selecionar_opcao_permissao(opcoes, permitir=True) == "opt_allow_1"
    assert selecionar_opcao_permissao(opcoes, permitir=False) == "opt_deny_1"
    assert selecionar_opcao_permissao([opcoes[0]], permitir=True) == "opt_allow_all"
    assert selecionar_opcao_permissao([opcoes[2]], permitir=False) == "opt_deny_all"
    assert selecionar_opcao_permissao([opcoes[0]], permitir=False) is None
    assert selecionar_opcao_permissao([opcoes[2]], permitir=True) is None


def test_pasta_isolada_sessao_copia_anexos_resolve_colisoes_e_limpa_no_fechamento(
    tmp_path: Path,
) -> None:
    origem_pdf = tmp_path / "guia_original.pdf"
    origem_pdf.write_bytes(b"%PDF-1.4 teste")
    pasta_sessao = PastaIsoladaSessaoAcp(base_temp=tmp_path / "temp_base", id_sessao="sess123")

    assert pasta_sessao.caminho.is_dir()
    copia1 = pasta_sessao.anexar_arquivo(origem_pdf)
    copia2 = pasta_sessao.anexar_arquivo(origem_pdf)

    assert copia1.is_file() and copia1.is_relative_to(pasta_sessao.caminho)
    assert copia2.is_file() and copia2 != copia1
    assert copia1.read_bytes() == b"%PDF-1.4 teste"

    arquivo_simbolo = tmp_path / "___"
    arquivo_simbolo.write_bytes(b"ok")
    copia_fallback = pasta_sessao.anexar_arquivo(arquivo_simbolo)
    assert copia_fallback.name == "anexo"

    with pytest.raises(FileNotFoundError, match="não encontrado"):
        pasta_sessao.anexar_arquivo(tmp_path / "inexistente.pdf")

    pasta_sessao.limpar()
    assert not pasta_sessao.caminho.exists()
    pasta_sessao.limpar()  # idempotente


def test_politica_resolve_ferramenta_via_metadados_e_titulo_quando_name_ausente() -> None:
    politica = PoliticaPermissoesAcp(id_croqui_sessao="serra_do_cipo")

    res_meta_direto = politica.avaliar(
        nome_ferramenta="",
        metadados={"toolName": "mcp__editor-aresta__aresta_obter_arvore"},
        raw_input={"id_croqui": "serra_do_cipo"},
    )
    assert res_meta_direto.decisao == DecisaoPermissaoAcp.PERMITIR
    assert res_meta_direto.ferramenta_resolvida == "aresta_obter_arvore"

    res_meta_aninhado = politica.avaliar(
        nome_ferramenta="",
        metadados={"claudeCode": {"toolName": "mcp__editor-aresta__aresta_criar_pull_request"}},
        raw_input={"id_croqui": "serra_do_cipo"},
    )
    assert res_meta_aninhado.decisao == DecisaoPermissaoAcp.CONFIRMAR_USUARIO
    assert res_meta_aninhado.ferramenta_resolvida == "aresta_criar_pull_request"

    res_titulo_prefixado = politica.avaliar(
        nome_ferramenta="",
        titulo="mcp__editor-aresta__aresta_alterar_campo",
        raw_input={"id_croqui": "serra_do_cipo"},
    )
    assert res_titulo_prefixado.decisao == DecisaoPermissaoAcp.PERMITIR
    assert res_titulo_prefixado.ferramenta_resolvida == "aresta_alterar_campo"

    res_titulo_busca_web = politica.avaliar(
        nome_ferramenta="",
        titulo="search_web",
        raw_input={"query": "Serra do Cipó"},
    )
    assert res_titulo_busca_web.decisao == DecisaoPermissaoAcp.PERMITIR

    res_titulo_livre_bloqueado = politica.avaliar(
        nome_ferramenta="",
        titulo="Executar comando no shell",
        metadados={"versao": 1, "claudeCode": {"outraChave": "valor"}},
        raw_input={},
    )
    assert res_titulo_livre_bloqueado.decisao == DecisaoPermissaoAcp.NEGAR


def test_politica_somente_negacao_bloqueia_todas_as_ferramentas_em_sessao_descartavel() -> None:
    politica = PoliticaPermissoesAcp(
        id_croqui_sessao="__resumo_pr_descartavel__",
        somente_negacao=True,
    )

    assert (
        politica.avaliar(
            nome_ferramenta="mcp__editor-aresta__aresta_alterar_campo",
            raw_input={},
        ).decisao
        == DecisaoPermissaoAcp.NEGAR
    )
    assert (
        politica.avaliar(
            nome_ferramenta="search_web",
            raw_input={"query": "teste"},
        ).decisao
        == DecisaoPermissaoAcp.NEGAR
    )
