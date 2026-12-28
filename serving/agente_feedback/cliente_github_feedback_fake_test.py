# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes para a biblioteca test-only `ClienteGithubFeedbackFake`, validando
o cumprimento do contrato de consulta de Issues/PRs, criação de PRs,
comentários, download de anexos, fila priorizada de croquis e labels `ia:*`.
"""

from __future__ import annotations

import pytest

from aresta_api.src.triagem_github_bot import NOME_BOT_ARESTA, ItemFilaTriagem
from serving.agente_feedback.cliente_github_feedback import (
    DadosIssueOuPr,
    DadosPrCandidataReconciliacao,
    ErroComunicacaoGithub,
)
from serving.agente_feedback.cliente_github_feedback_fake import ClienteGithubFeedbackFake


def test_fake_gerencia_issues_prs_comentarios_labels_fila_e_anexos_em_memoria() -> None:
    fake = ClienteGithubFeedbackFake()
    fake.registrar_issue_ou_pr(
        DadosIssueOuPr(
            numero=42,
            titulo="[Croqui | br_mg_araxa] Ajuste",
            corpo="Descrição do feedback",
            labels=["feedback:croqui"],
            eh_pull_request=False,
            branch_head=None,
        )
    )
    fake.registrar_arquivos_pr(99, ["database/br_mg_araxa/setor_a.md"])
    fake.registrar_anexo(
        "https://feedback.arestaclimb.com/anexos/1/screenshot.webp", b"img_bytes", "image/webp"
    )
    item_fila = ItemFilaTriagem(
        repositorio="aresta-climb/aresta_db",
        numero=42,
        titulo="[Croqui | br_mg_araxa] Ajuste",
        url_html="https://github.com/aresta-climb/aresta_db/issues/42",
        eh_pull_request=False,
        motivo_entrada="feedback_croqui",
        prioridade_ordenacao=1,
        instrucao_ai_fix=None,
        labels=("feedback:croqui",),
    )
    fake.registrar_pendentes_croqui([item_fila])

    issue = fake.obter_issue_ou_pr(42)
    assert issue.numero == 42
    assert issue.eh_pull_request is False
    assert fake.listar_pendentes_croqui(limite=5) == [item_fila]
    assert fake.listar_pendentes_croqui(limite=0) == []

    assert fake.obter_arquivos_modificados_pr(99) == ["database/br_mg_araxa/setor_a.md"]
    assert fake.buscar_pr_aberta_por_branch("ai-fix/issue-42") is None

    pr_criada = fake.criar_pull_request(
        branch_head="ai-fix/issue-42",
        titulo="fix: corrige grau",
        corpo="Fixes #42",
    )
    assert pr_criada.numero == 100
    assert fake.buscar_pr_aberta_por_branch("ai-fix/issue-42") == pr_criada
    assert fake.prs_criadas == [("ai-fix/issue-42", "fix: corrige grau", "Fixes #42", "main")]

    fake.publicar_comentario(42, "PR aberta com sucesso!")
    assert fake.comentarios_publicados == [(42, "PR aberta com sucesso!")]

    fake.aplicar_label_estado_ia(42, "ia:aguardando-humano")
    fake.aplicar_label_estado_ia(42, "ia:pr-aberta")
    assert fake.labels_estado_por_issue[42] == "ia:pr-aberta"
    assert fake.obter_identidade_git_bot() == (
        NOME_BOT_ARESTA,
        f"999999+{NOME_BOT_ARESTA}@users.noreply.github.com",
    )

    anexo = fake.baixar_imagem_anexo("https://feedback.arestaclimb.com/anexos/1/screenshot.webp")
    assert anexo == (b"img_bytes", "image/webp")
    assert fake.baixar_imagem_anexo("https://nao.existe/foto.webp") is None

    pr_cand = DadosPrCandidataReconciliacao(
        numero=157,
        titulo="Croqui: Capelinha",
        url_html="https://github.com/aresta-climb/aresta_db/pull/157",
        branch_head="edicao-capelinha-1234",
        head_sha="a" * 40,
        em_conflito=False,
        labels=(),
        criada_em="2026-12-23T17:39:50Z",
    )
    fake.registrar_prs_candidatas_reconciliacao([pr_cand])
    assert fake.listar_prs_abertas_croqui() == [pr_cand]

    fake.registrar_conteudo_arquivo_pr(
        "a" * 40, "database/capelinha/croqui.yaml", b"ultima_migracao: 5\n"
    )
    assert (
        fake.obter_conteudo_arquivo_pr("a" * 40, "database/capelinha/croqui.yaml")
        == b"ultima_migracao: 5\n"
    )
    assert fake.obter_conteudo_arquivo_pr("a" * 40, "inexistente.yaml") is None

    fake.aplicar_label_rastreio(157, "ia:pr-reconciliada", "0e8a16", "Reconciliada")
    fake.aplicar_label_rastreio(157, "ia:pr-reconciliada", "0e8a16", "Reconciliada")
    assert fake.labels_rastreio_por_issue[157] == ["ia:pr-reconciliada"]


def test_fake_rejeita_label_invalida_e_simula_erros_deterministicos() -> None:
    fake_ok = ClienteGithubFeedbackFake()
    with pytest.raises(ValueError, match="Label de estado IA inválida"):
        fake_ok.aplicar_label_estado_ia(1, "invalida")

    fake = ClienteGithubFeedbackFake(erro_simulado="Falha de permissão 403")
    with pytest.raises(ErroComunicacaoGithub, match="403"):
        fake.obter_issue_ou_pr(1)
    with pytest.raises(ErroComunicacaoGithub, match="403"):
        fake.criar_pull_request("branch", "titulo", "corpo")
    with pytest.raises(ErroComunicacaoGithub, match="403"):
        fake.listar_pendentes_croqui()
    with pytest.raises(ErroComunicacaoGithub, match="403"):
        fake.aplicar_label_estado_ia(1, "ia:pr-aberta")
    with pytest.raises(ErroComunicacaoGithub, match="403"):
        fake.aplicar_label_rastreio(1, "ia:pr-reconciliada", "0e8a16", "desc")
    with pytest.raises(ErroComunicacaoGithub, match="403"):
        fake.listar_prs_abertas_croqui()
    with pytest.raises(ErroComunicacaoGithub, match="403"):
        fake.obter_conteudo_arquivo_pr("sha", "arquivo")
