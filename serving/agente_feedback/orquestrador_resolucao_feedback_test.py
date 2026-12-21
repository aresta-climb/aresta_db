# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes comportamentais e de integração para `OrquestradorResolucaoFeedback`
sem cliente LLM: fila priorizada, preparação *Warm-Start* + screenshot,
Hard Jail, SPDX `ODbL-1.0`, compilação Protobuf, Guarda de Mudança Maior,
publicação/atualização de PR e marcação `ia:*`.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from aresta_api.src.triagem_github_bot import ItemFilaTriagem
from serving.agente_feedback.cliente_github_feedback import DadosIssueOuPr
from serving.agente_feedback.cliente_github_feedback_fake import ClienteGithubFeedbackFake
from serving.agente_feedback.orquestrador_resolucao_feedback import (
    OrquestradorResolucaoFeedback,
    validar_diretorio_croqui_pos_edicao,
)


def _criar_croqui_minimo(pasta_db: Path, croqui_id: str = "br_mg_teste") -> Path:
    from scripts.migrador import obter_ultima_versao_migracao

    pasta_croqui = pasta_db / croqui_id
    (pasta_croqui / "imagens").mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (80, 80), color=(40, 80, 120)).save(
        pasta_croqui / "imagens" / "capa.webp", format="WEBP"
    )
    (pasta_croqui / "croqui.yaml").write_text(
        f"""# SPDX-License-Identifier: ODbL-1.0
# Copyright (C) 2026 Aresta Climb Contributors
uid: Ygo9aN5g9LtcLo
id: {croqui_id}
nome: Pico Teste
cidade: Araxá
estado: MG
idioma_original: pt
resumo: Descrição do pico
caminho_thumbnail: imagens/capa.webp
ultima_migracao: {obter_ultima_versao_migracao()}
publicar_croqui: true
setores_ou_grupos:
- setor:
    caminho: setor_a.md
""",
        encoding="utf-8",
    )
    (pasta_croqui / "setor_a.md").write_text(
        """---
# SPDX-License-Identifier: ODbL-1.0
# Copyright (C) 2026 Aresta Climb Contributors
uid: dwuQyJozrODbgq
nome: Setor A
escaladas:
- uid: 0u3XfCe434ygyF
  via_esportiva:
    nome: Excalibur
    dificuldade: BR_7C
---

Texto do setor A.
""",
        encoding="utf-8",
    )
    return pasta_croqui


def test_listar_pendentes_e_preparar_contexto_issue_com_screenshot_e_pr(tmp_path: Path) -> None:
    """Deve listar fila, montar Warm-Start + screenshot + base limpa para Issue e identificar PR."""
    pasta_db = tmp_path / "database"
    _criar_croqui_minimo(pasta_db)

    fake_gh = ClienteGithubFeedbackFake()
    item_fila = ItemFilaTriagem(
        repositorio="aresta-climb/aresta_db",
        numero=15,
        titulo="[Croqui | br_mg_teste] Ajustar grau",
        url_html="https://github.com/aresta-climb/aresta_db/issues/15",
        eh_pull_request=False,
        motivo_entrada="feedback_croqui",
        prioridade_ordenacao=1,
        instrucao_ai_fix=None,
        labels=("feedback:croqui",),
    )
    fake_gh.registrar_pendentes_croqui([item_fila])
    fake_gh.registrar_issue_ou_pr(
        DadosIssueOuPr(
            numero=15,
            titulo="[Croqui | br_mg_teste] Ajustar grau",
            corpo=(
                "## Descrição\nA via Excalibur é 8a\n\n"
                '### Captura de Tela\n<img src="https://feedback.arestaclimb.com/anexos/15/screenshot.webp" />\n\n'
                "## Informações Gerais\n- **Árvore de Navegação:** `Pico (Pico Teste) > Setor (Setor A)`"
            ),
            labels=["feedback:croqui"],
            eh_pull_request=False,
            branch_head=None,
        )
    )
    fake_gh.registrar_anexo(
        "https://feedback.arestaclimb.com/anexos/15/screenshot.webp",
        b"webp_bytes",
        "image/webp",
    )

    fake_gh.registrar_issue_ou_pr(
        DadosIssueOuPr(
            numero=25,
            titulo="PR existente",
            corpo="Ajuste anterior",
            labels=[],
            eh_pull_request=True,
            branch_head="ai-fix/issue-15",
        )
    )
    fake_gh.registrar_arquivos_pr(25, ["README.md", "database/br_mg_teste/setor_a.md"])

    fake_gh.registrar_issue_ou_pr(
        DadosIssueOuPr(
            numero=99,
            titulo="[Croqui] Sem identificador",
            corpo="Relato sem croqui",
            labels=["feedback:croqui"],
            eh_pull_request=False,
            branch_head=None,
        )
    )

    orq = OrquestradorResolucaoFeedback(
        diretorio_database=pasta_db,
        cliente_github=fake_gh,
        executor_git=lambda _b, _m, _p: None,
    )

    assert orq.listar_pendentes(limite=5) == [item_fila]

    dir_ctx = tmp_path / "ctx_15"
    res_issue = orq.preparar_contexto(15, dir_ctx, instrucao_ai_fix="confirmar 8a")
    assert res_issue.status == "pronto"
    assert res_issue.croqui_id == "br_mg_teste"
    assert res_issue.branch_alvo == "ai-fix/issue-15"
    assert res_issue.caminho_warm_start is not None
    assert "Excalibur" in Path(res_issue.caminho_warm_start).read_text(encoding="utf-8")
    assert "confirmar 8a" in Path(res_issue.caminho_warm_start).read_text(encoding="utf-8")
    assert res_issue.caminho_screenshot is not None
    assert Path(res_issue.caminho_screenshot).read_bytes() == b"webp_bytes"
    assert res_issue.diretorio_base_referencia is not None
    assert (Path(res_issue.diretorio_base_referencia) / "croqui.yaml").is_file()

    res_pr = orq.preparar_contexto(25, tmp_path / "ctx_25")
    assert res_pr.status == "pronto"
    assert res_pr.croqui_id == "br_mg_teste"
    assert res_pr.branch_alvo == "ai-fix/issue-15"

    res_nao_encontrado = orq.preparar_contexto(99, tmp_path / "ctx_99")
    assert res_nao_encontrado.status == "croqui_nao_identificado"


def test_validar_e_publicar_abre_pr_atualiza_pr_existente_e_aplica_labels(tmp_path: Path) -> None:
    """Deve validar Hard Jail/compilação, commitar, abrir PR na 1ª vez e atualizar na 2ª."""
    pasta_db = tmp_path / "database"
    pasta_croqui = _criar_croqui_minimo(pasta_db)
    commits: list[tuple[str, str, Path]] = []

    fake_gh = ClienteGithubFeedbackFake()
    fake_gh.registrar_issue_ou_pr(
        DadosIssueOuPr(
            numero=15,
            titulo="[Croqui | br_mg_teste] Ajustar grau",
            corpo="A via Excalibur é 8a",
            labels=["feedback:croqui"],
            eh_pull_request=False,
            branch_head=None,
        )
    )
    fake_gh.registrar_issue_ou_pr(
        DadosIssueOuPr(
            numero=100,
            titulo="fix(br_mg_teste): ajusta grau",
            corpo="Fixes #15",
            labels=[],
            eh_pull_request=True,
            branch_head="ai-fix/issue-15",
        )
    )

    orq = OrquestradorResolucaoFeedback(
        diretorio_database=pasta_db,
        cliente_github=fake_gh,
        executor_git=lambda b, m, p: commits.append((b, m, p)),
    )

    prep = orq.preparar_contexto(15, tmp_path / "ctx_15")
    assert prep.diretorio_base_referencia is not None
    base_ref = Path(prep.diretorio_base_referencia)

    # Sem edições -> sem_alteracoes
    res_vazio = orq.validar_e_publicar(
        numero_issue_ou_pr=15,
        croqui_id="br_mg_teste",
        titulo_pr="fix(br_mg_teste): sem mudanca",
        resumo_mudanca="Nada mudou",
        diretorio_base_referencia=base_ref,
    )
    assert res_vazio.status == "sem_alteracoes"
    assert commits == []

    # Aplica edição válida (BR_7C -> BR_8A)
    setor_md = pasta_croqui / "setor_a.md"
    setor_md.write_text(
        setor_md.read_text(encoding="utf-8").replace("BR_7C", "BR_8A"),
        encoding="utf-8",
    )

    res_criada = orq.validar_e_publicar(
        numero_issue_ou_pr=15,
        croqui_id="br_mg_teste",
        titulo_pr="fix(br_mg_teste): corrige grau da via Excalibur para 8a",
        resumo_mudanca="Grau atualizado de 7c para 8a.",
        diretorio_base_referencia=base_ref,
    )
    assert res_criada.status == "pr_criada"
    assert res_criada.numero_pr == 100
    assert fake_gh.labels_estado_por_issue[15] == "ia:pr-aberta"
    assert commits[-1][0] == "ai-fix/issue-15"
    assert "Fixes #15" in commits[-1][1]

    # 2ª publicação sobre Issue que já tem PR aberta -> pr_atualizada
    res_atualizada_issue = orq.validar_e_publicar(
        numero_issue_ou_pr=15,
        croqui_id="br_mg_teste",
        titulo_pr="fix(br_mg_teste): refina grau",
        resumo_mudanca="Ajuste extra na PR aberta.",
        diretorio_base_referencia=base_ref,
    )
    assert res_atualizada_issue.status == "pr_atualizada"
    assert res_atualizada_issue.numero_pr == 100

    # Publicação diretamente sobre a PR (#100) -> pr_atualizada sem Fixes
    res_atualizada_pr = orq.validar_e_publicar(
        numero_issue_ou_pr=100,
        croqui_id="br_mg_teste",
        titulo_pr="fix(br_mg_teste): refina direto na PR",
        resumo_mudanca="Ajuste direto na PR.",
        diretorio_base_referencia=base_ref,
        autorizado_por_mantenedor=True,
    )
    assert res_atualizada_pr.status == "pr_atualizada"
    assert res_atualizada_pr.numero_pr == 100
    assert "Fixes #" not in commits[-1][1]


def test_validar_e_publicar_bloqueia_hard_jail_compilacao_e_mudanca_maior_e_libera_com_ai_fix(
    tmp_path: Path,
) -> None:
    """Valida rejeição por Hard Jail, erro de compilação e Guarda de Mudança Maior."""
    pasta_db = tmp_path / "database"
    pasta_croqui = _criar_croqui_minimo(pasta_db)
    fake_gh = ClienteGithubFeedbackFake()
    fake_gh.registrar_issue_ou_pr(
        DadosIssueOuPr(
            numero=50,
            titulo="[Croqui | br_mg_teste] Remover via",
            corpo="Remover Excalibur",
            labels=["feedback:croqui"],
            eh_pull_request=False,
            branch_head=None,
        )
    )
    orq = OrquestradorResolucaoFeedback(
        diretorio_database=pasta_db,
        cliente_github=fake_gh,
        executor_git=lambda _b, _m, _p: None,
    )
    prep = orq.preparar_contexto(50, tmp_path / "ctx_50")
    assert prep.diretorio_base_referencia is not None
    base_ref = Path(prep.diretorio_base_referencia)

    # 1. Hard Jail: arquivo proibido, subdiretório proibido e ausência de SPDX
    (pasta_croqui / "lixo.py").write_text("print(1)", encoding="utf-8")
    (pasta_croqui / "extra").mkdir()
    (pasta_croqui / "extra" / "a.txt").write_text("x", encoding="utf-8")
    setor_original = (pasta_croqui / "setor_a.md").read_text(encoding="utf-8")
    (pasta_croqui / "setor_a.md").write_text(
        setor_original.replace("# SPDX-License-Identifier: ODbL-1.0\n", ""),
        encoding="utf-8",
    )
    res_jail = orq.validar_e_publicar(
        numero_issue_ou_pr=50,
        croqui_id="br_mg_teste",
        titulo_pr="fix",
        resumo_mudanca="resumo",
        diretorio_base_referencia=base_ref,
    )
    assert res_jail.status == "falha_validacao"
    assert len(res_jail.erros) == 3

    # Restaura via marcar_aguardando_humano
    res_humano = orq.marcar_aguardando_humano(
        numero_issue_ou_pr=50,
        motivo="Relato incompleto",
        croqui_id="br_mg_teste",
        diretorio_base_referencia=base_ref,
    )
    assert res_humano.status == "aguardando_humano"
    assert not (pasta_croqui / "lixo.py").exists()
    assert fake_gh.labels_estado_por_issue[50] == "ia:aguardando-humano"

    # 2. Erro de compilação Protobuf (enum inválido)
    (pasta_croqui / "setor_a.md").write_text(
        setor_original.replace("BR_7C", "GRAU_INEXISTENTE"),
        encoding="utf-8",
    )
    res_comp = orq.validar_e_publicar(
        numero_issue_ou_pr=50,
        croqui_id="br_mg_teste",
        titulo_pr="fix",
        resumo_mudanca="resumo",
        diretorio_base_referencia=base_ref,
    )
    assert res_comp.status == "falha_validacao"
    assert res_comp.erros

    # 3. Mudança Maior (exclusão líquida de via) bloqueada sem /ai-fix e restaurada
    (pasta_croqui / "setor_a.md").write_text(
        """---
# SPDX-License-Identifier: ODbL-1.0
# Copyright (C) 2026 Aresta Climb Contributors
uid: dwuQyJozrODbgq
nome: Setor A
escaladas: []
---

Texto do setor A.
""",
        encoding="utf-8",
    )
    res_maior = orq.validar_e_publicar(
        numero_issue_ou_pr=50,
        croqui_id="br_mg_teste",
        titulo_pr="fix(br_mg_teste): remove via",
        resumo_mudanca="Remove Excalibur",
        diretorio_base_referencia=base_ref,
        autorizado_por_mantenedor=False,
    )
    assert res_maior.status == "confirmacao_necessaria"
    assert fake_gh.labels_estado_por_issue[50] == "ia:aguardando-humano"
    # Croqui foi restaurado com Excalibur intacta
    assert "Excalibur" in (pasta_croqui / "setor_a.md").read_text(encoding="utf-8")

    # 4. Mesma Mudança Maior liberada quando autorizado_por_mantenedor=True (/ai-fix)
    (pasta_croqui / "setor_a.md").write_text(
        """---
# SPDX-License-Identifier: ODbL-1.0
# Copyright (C) 2026 Aresta Climb Contributors
uid: dwuQyJozrODbgq
nome: Setor A
escaladas: []
---

Texto do setor A.
""",
        encoding="utf-8",
    )
    res_liberada = orq.validar_e_publicar(
        numero_issue_ou_pr=50,
        croqui_id="br_mg_teste",
        titulo_pr="fix(br_mg_teste): remove via conforme /ai-fix",
        resumo_mudanca="Remove Excalibur autorizado",
        diretorio_base_referencia=base_ref,
        autorizado_por_mantenedor=True,
    )
    assert res_liberada.status == "pr_criada"
    assert fake_gh.labels_estado_por_issue[50] == "ia:pr-aberta"


def test_validar_diretorio_croqui_pos_edicao_aceita_md_sem_frontmatter_antigo(
    tmp_path: Path,
) -> None:
    """Arquivo `.md` puro (existente ou novo) sem frontmatter YAML nem SPDX prévio é aceito."""
    pasta = tmp_path / "croqui"
    pasta.mkdir()
    (pasta / "notas.md").write_text("Texto livre sem frontmatter.", encoding="utf-8")
    (pasta / "nova_nota.md").write_text("Nova nota livre.", encoding="utf-8")
    snapshot = {"notas.md": b"Texto livre sem frontmatter."}
    assert validar_diretorio_croqui_pos_edicao(pasta, snapshot) == []
