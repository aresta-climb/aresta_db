# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Orquestrador determinístico (sem chamadas diretas de LLM) para a Scheduled Automation
`triagem-de-feedbacks` no Google Antigravity, provendo listagem de fila priorizada,
preparação *Warm-Start* com captura de tela, Hard Jail em `database/<croqui_id>/`,
SPDX `ODbL-1.0`, compilação oficial Protobuf, Guarda Determinística de Mudança Maior,
publicação/atualização de Pull Request e marcação de labels `ia:*`.
"""

from __future__ import annotations

import contextlib
import shutil
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from aresta_api.proto.generated import croqui_pb2
from aresta_api.src.triagem_github_bot import ItemFilaTriagem
from editor.core.serializacao_util import ErroSerializacaoYaml, carregar_yaml
from editor.mcp.sessao_headless import abrir_editor_headless
from scripts.deploy_generated import deploy
from scripts.migrador import obter_ultima_versao_migracao
from scripts.preparar_submissao_lib import ErroValidacaoCroqui
from serving.agente_feedback.avaliador_impacto_feedback import avaliar_impacto_alteracao_feedback
from serving.agente_feedback.cliente_github_feedback import (
    COR_LABEL_PR_RECONCILIADA,
    DESCRICAO_LABEL_PR_RECONCILIADA,
    LABEL_PR_RECONCILIADA,
    InterfaceClienteGithubFeedback,
)
from serving.agente_feedback.localizador_arquivos_croqui import (
    ContextoFeedbackExtraido,
    construir_pacote_warm_start,
    extrair_contexto_issue_feedback,
)

EXTENSOES_RAIZ_PERMITIDAS = (".md", ".yaml")
SUBDIRETORIOS_PERMITIDOS_CROQUI = ("imagens", "i18n")
_EXTENSAO_POR_MIME = {
    "image/webp": "webp",
    "image/png": "png",
    "image/jpeg": "jpg",
}


@dataclass(frozen=True)
class ResultadoPreparacaoContexto:
    """Resultado determinístico da etapa `preparar-contexto` para uma Issue ou Pull Request."""

    status: str
    numero: int
    eh_pull_request: bool
    croqui_id: str | None = None
    branch_alvo: str | None = None
    caminho_warm_start: str | None = None
    caminho_screenshot: str | None = None
    diretorio_base_referencia: str | None = None
    uid_foco: str = ""
    detalhe: str = ""


@dataclass(frozen=True)
class ResultadoPublicacaoFeedback:
    """Resultado final das etapas `validar-e-publicar` ou `marcar-aguardando-humano`."""

    status: str
    numero_pr: int | None = None
    url_pr: str | None = None
    detalhe: str = ""
    erros: list[str] = field(default_factory=list)


def _capturar_snapshot_diretorio(pasta: Path) -> dict[str, bytes]:
    """Captura em memória todos os arquivos relativos de `pasta` para verificação e rollback."""
    return {
        p.relative_to(pasta).as_posix(): p.read_bytes()
        for p in sorted(pasta.rglob("*"))
        if p.is_file()
    }


def _restaurar_snapshot_diretorio(
    pasta_destino: Path,
    snapshot: dict[str, bytes],
) -> None:
    """Restaura integralmente `pasta_destino` ao estado exato de `snapshot`."""
    pasta_destino.mkdir(parents=True, exist_ok=True)
    for arq_existente in list(pasta_destino.rglob("*")):
        if arq_existente.is_file():
            rel = arq_existente.relative_to(pasta_destino).as_posix()
            if rel not in snapshot:
                arq_existente.unlink()

    for diretorio in sorted(
        (p for p in pasta_destino.rglob("*") if p.is_dir()),
        key=lambda p: len(p.parts),
        reverse=True,
    ):
        if not any(diretorio.iterdir()):
            diretorio.rmdir()

    for rel, conteudo in snapshot.items():
        destino = pasta_destino / rel
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(conteudo)


def _exige_cabecalho_spdx(
    rel_posix: str,
    texto: str,
    snapshot_original: dict[str, bytes],
) -> bool:
    if rel_posix.endswith(".yaml") or texto.startswith("---\n"):
        return True
    bytes_antigos = snapshot_original.get(rel_posix)
    if bytes_antigos is not None:
        texto_antigo = bytes_antigos.decode("utf-8", errors="replace")
        return "SPDX-License-Identifier: ODbL-1.0" in texto_antigo
    return False


def validar_diretorio_croqui_pos_edicao(
    pasta_croqui: Path,
    snapshot_original: dict[str, bytes],
    snapshot_extra_permitido: dict[str, bytes] | None = None,
) -> list[str]:
    """
    Aplica o Hard Jail de segurança sobre o estado persistido em `pasta_croqui`:
    1. Na raiz do croqui, apenas arquivos `.md` e `.yaml` são permitidos;
    2. Em subpastas, apenas `imagens/`, `i18n/` (ou arquivos já existentes na união de snapshots
       permitidos, ex.: `tip da PR` e `origin/main`);
    3. Todo `.yaml` (inclusive `i18n/*.yaml`) ou `.md` com frontmatter YAML deve preservar
       SPDX `ODbL-1.0` e `Copyright (C)`.
    """
    snapshot_permitido = (
        {**snapshot_original, **snapshot_extra_permitido}
        if snapshot_extra_permitido
        else snapshot_original
    )
    erros: list[str] = []
    for caminho in sorted(pasta_croqui.rglob("*")):
        if not caminho.is_file():
            continue
        rel_parts = caminho.relative_to(pasta_croqui).parts
        rel_posix = "/".join(rel_parts)

        if len(rel_parts) == 1:
            if not rel_posix.endswith(EXTENSOES_RAIZ_PERMITIDAS):
                erros.append(
                    f"Extensão não permitida na raiz do croqui: '{rel_posix}'. "
                    "Apenas .md e .yaml são aceitos."
                )
                continue
            texto = caminho.read_text(encoding="utf-8")
            if _exige_cabecalho_spdx(rel_posix, texto, snapshot_permitido) and (
                "SPDX-License-Identifier: ODbL-1.0" not in texto or "Copyright (C)" not in texto
            ):
                erros.append(
                    f"Cabeçalho obrigatório SPDX ODbL-1.0 ou Copyright ausente em '{rel_posix}'."
                )
        elif rel_parts[0] == "i18n":
            if rel_posix.endswith(".yaml"):
                texto = caminho.read_text(encoding="utf-8")
                if "SPDX-License-Identifier: ODbL-1.0" not in texto or "Copyright (C)" not in texto:
                    erros.append(
                        f"Cabeçalho obrigatório SPDX ODbL-1.0 ou Copyright ausente em '{rel_posix}'."
                    )
            elif rel_posix not in snapshot_permitido:
                erros.append(
                    f"Extensão não permitida em i18n/ pelo Hard Jail: '{rel_posix}'. "
                    "Apenas arquivos .yaml são aceitos."
                )
        elif (
            rel_parts[0] not in SUBDIRETORIOS_PERMITIDOS_CROQUI
            and rel_posix not in snapshot_permitido
        ):
            erros.append(
                f"Subdiretório não permitido pelo Hard Jail dentro do croqui: '{rel_posix}'."
            )

    return erros


def _versao_migracao_bytes_estrita(conteudo: bytes) -> int | None:
    """Retorna o inteiro estrito (não booleano) de `ultima_migracao` ou None se ausente/inválido."""
    try:
        dados = carregar_yaml(conteudo.decode("utf-8"))
    except (ErroSerializacaoYaml, UnicodeDecodeError):
        return None
    if not isinstance(dados, dict):
        return None
    valor = dados.get("ultima_migracao", 0)
    if isinstance(valor, bool) or not isinstance(valor, int):
        return None
    return valor


def _extrair_croqui_id_de_arquivos_pr(arquivos_pr: list[str]) -> str | None:
    """Extrai `<croqui_id>` a partir de caminhos `database/<croqui_id>/...` modificados na PR."""
    for arq in arquivos_pr:
        partes = arq.split("/")
        if len(partes) >= 3 and partes[0] == "database":
            return partes[1]
    return None


def _compilar_croqui_em_pasta_temporaria(
    pasta_croqui: Path,
    dir_saida: Path,
) -> tuple[croqui_pb2.Croqui | None, list[str]]:
    """Compila `pasta_croqui` via `deploy_generated` direcionando logs ao stderr e devolve `(croqui_pb, erros)`."""
    try:
        with contextlib.redirect_stdout(sys.stderr):
            deploy(
                output_dir=dir_saida,
                target_paths=[pasta_croqui],
                database_dir=pasta_croqui.resolve().parent,
                force_thumbnails=False,
                gerar_arquivos_de_debug=False,
                is_producao=False,
                verbose=False,
                sair_ao_falhar=False,
            )
    except (RuntimeError, ErroValidacaoCroqui) as erro:
        return None, [str(erro)]

    pb_gerado = dir_saida / pasta_croqui.name / "compilado.binarypb"
    croqui_msg = croqui_pb2.Croqui()
    croqui_msg.ParseFromString(pb_gerado.read_bytes())
    return croqui_msg, []


class OrquestradorResolucaoFeedback:
    """Orquestrador determinístico das etapas de triagem, preparação, guardas e PR de croquis."""

    def __init__(
        self,
        diretorio_database: Path,
        cliente_github: InterfaceClienteGithubFeedback,
        executor_git: Callable[[str, str, Path], None],
        repositorio: str = "aresta-climb/aresta_db",
    ) -> None:
        self._diretorio_database = diretorio_database
        self._cliente_github = cliente_github
        self._executor_git = executor_git
        self._repositorio = repositorio

    def listar_pendentes(self, limite: int = 5) -> list[ItemFilaTriagem]:
        """
        Lista até `limite` pendências priorizadas:
        0 = `/ai-fix`, 1 = `feedback:croqui` FIFO, 2 = PRs internas de croqui com conflito ou
        `ultima_migracao != esperada` (`motivo_entrada="reconciliacao_pr"`) FIFO sem duplicatas.
        """
        itens = list(self._cliente_github.listar_pendentes_croqui(limite=limite))
        if len(itens) >= limite:
            return itens[:limite]

        numeros_vistos = {item.numero for item in itens}
        versao_esperada = obter_ultima_versao_migracao()
        candidatas = self._cliente_github.listar_prs_abertas_croqui()

        for pr in candidatas:
            if len(itens) >= limite:
                break
            if pr.numero in numeros_vistos:
                continue

            precisa_reconciliar = pr.em_conflito
            if not precisa_reconciliar and versao_esperada > 0:
                arquivos_pr = self._cliente_github.obter_arquivos_modificados_pr(pr.numero)
                croqui_id = _extrair_croqui_id_de_arquivos_pr(arquivos_pr)
                if croqui_id:
                    conteudo_yaml = self._cliente_github.obter_conteudo_arquivo_pr(
                        pr.head_sha, f"database/{croqui_id}/croqui.yaml"
                    )
                    if conteudo_yaml is not None:
                        versao_pr = _versao_migracao_bytes_estrita(conteudo_yaml)
                        if versao_pr != versao_esperada:
                            precisa_reconciliar = True

            if precisa_reconciliar:
                numeros_vistos.add(pr.numero)
                itens.append(
                    ItemFilaTriagem(
                        repositorio=self._repositorio,
                        numero=pr.numero,
                        titulo=pr.titulo,
                        url_html=pr.url_html,
                        eh_pull_request=True,
                        motivo_entrada="reconciliacao_pr",
                        prioridade_ordenacao=2,
                        instrucao_ai_fix=None,
                        labels=pr.labels,
                    )
                )

        return itens

    def preparar_contexto(
        self,
        numero_issue_ou_pr: int,
        diretorio_saida: Path,
        instrucao_ai_fix: str = "",
    ) -> ResultadoPreparacaoContexto:
        """
        Extrai contexto da Issue/PR, gera `warm_start.md`, baixa screenshot localmente e
        cria uma cópia limpa `base_referencia/` do croqui para validação posterior.
        """
        dados_alvo = self._cliente_github.obter_issue_ou_pr(numero_issue_ou_pr)
        arquivos_pr = (
            self._cliente_github.obter_arquivos_modificados_pr(numero_issue_ou_pr)
            if dados_alvo.eh_pull_request
            else []
        )
        contexto = extrair_contexto_issue_feedback(
            titulo_issue=dados_alvo.titulo,
            corpo_issue=dados_alvo.corpo,
            labels=dados_alvo.labels,
        )
        croqui_id = contexto.croqui_id or _extrair_croqui_id_de_arquivos_pr(arquivos_pr)
        pasta_croqui = self._diretorio_database / (croqui_id or "__inexistente__")
        if not croqui_id or not (pasta_croqui / "croqui.yaml").is_file():
            return ResultadoPreparacaoContexto(
                status="croqui_nao_identificado",
                numero=numero_issue_ou_pr,
                eh_pull_request=dados_alvo.eh_pull_request,
                detalhe="Não foi possível identificar um croqui_id válido em database/.",
            )

        diretorio_saida.mkdir(parents=True, exist_ok=True)
        dir_base = diretorio_saida / "base_referencia" / croqui_id
        shutil.copytree(pasta_croqui, dir_base, dirs_exist_ok=True)

        contexto_com_id = ContextoFeedbackExtraido(
            croqui_id=croqui_id,
            descricao_usuario=contexto.descricao_usuario,
            nome_grupo=contexto.nome_grupo,
            nome_setor=contexto.nome_setor,
            nome_via=contexto.nome_via,
            url_screenshot=contexto.url_screenshot,
        )

        caminho_screenshot: str | None = None
        if contexto_com_id.url_screenshot:
            anexo = self._cliente_github.baixar_imagem_anexo(contexto_com_id.url_screenshot)
            if anexo is not None:
                img_bytes, mime = anexo
                ext = _EXTENSAO_POR_MIME.get(mime.lower(), "webp")
                arq_img = diretorio_saida / f"screenshot.{ext}"
                arq_img.write_bytes(img_bytes)
                caminho_screenshot = str(arq_img)

        with abrir_editor_headless(pasta_croqui) as sessao:
            pacote = construir_pacote_warm_start(sessao, contexto_com_id)
            prompt_warm = pacote.montar_prompt_inicial(instrucao_extra=instrucao_ai_fix)

        arq_warm = diretorio_saida / "warm_start.md"
        arq_warm.write_text(prompt_warm, encoding="utf-8")

        branch_alvo = (
            dados_alvo.branch_head
            if (dados_alvo.eh_pull_request and dados_alvo.branch_head)
            else f"ai-fix/issue-{numero_issue_ou_pr}"
        )
        return ResultadoPreparacaoContexto(
            status="pronto",
            numero=numero_issue_ou_pr,
            eh_pull_request=dados_alvo.eh_pull_request,
            croqui_id=croqui_id,
            branch_alvo=branch_alvo,
            caminho_warm_start=str(arq_warm),
            caminho_screenshot=caminho_screenshot,
            diretorio_base_referencia=str(dir_base),
            uid_foco=pacote.uid_foco,
            detalhe="Contexto Warm-Start preparado com sucesso.",
        )

    def validar_e_publicar(
        self,
        *,
        numero_issue_ou_pr: int,
        croqui_id: str,
        titulo_pr: str,
        resumo_mudanca: str,
        diretorio_base_referencia: Path,
        autorizado_por_mantenedor: bool = False,
        modo_reconciliacao_pr: bool = False,
        diretorio_main_referencia: Path | None = None,
        limpar_merge_em_falha: Callable[[], None] | None = None,
    ) -> ResultadoPublicacaoFeedback:
        """
        Valida Hard Jail, SPDX `ODbL-1.0`, `ultima_migracao` (em reconciliação), compilação Protobuf
        e Guarda de Mudança Maior (dispensada em reconciliação); quando aprovado, realiza commit DCO,
        push e atualiza/abre PR com a label correspondente (`ia:pr-aberta` ou `ia:pr-reconciliada`).
        """
        pasta_croqui = self._diretorio_database / croqui_id
        snapshot_base = _capturar_snapshot_diretorio(diretorio_base_referencia)
        snapshot_atual = _capturar_snapshot_diretorio(pasta_croqui)
        snapshot_main = (
            _capturar_snapshot_diretorio(diretorio_main_referencia)
            if (
                modo_reconciliacao_pr
                and diretorio_main_referencia is not None
                and diretorio_main_referencia.is_dir()
            )
            else None
        )

        if not modo_reconciliacao_pr and snapshot_atual == snapshot_base:
            if limpar_merge_em_falha is not None:
                limpar_merge_em_falha()
            return ResultadoPublicacaoFeedback(
                status="sem_alteracoes",
                detalhe="Nenhuma alteração efetiva foi produzida nos arquivos do croqui.",
            )

        erros_jail = validar_diretorio_croqui_pos_edicao(
            pasta_croqui,
            snapshot_base,
            snapshot_extra_permitido=snapshot_main,
        )
        if modo_reconciliacao_pr:
            esperada = obter_ultima_versao_migracao()
            arq_yaml = pasta_croqui / "croqui.yaml"
            versao_atual = (
                _versao_migracao_bytes_estrita(arq_yaml.read_bytes())
                if arq_yaml.is_file()
                else None
            )
            if versao_atual != esperada:
                erros_jail.append(
                    f"Reconciliação exige ultima_migracao == {esperada}, encontrado {versao_atual!r}."
                )

        if erros_jail:
            if modo_reconciliacao_pr and limpar_merge_em_falha is not None:
                limpar_merge_em_falha()
            return ResultadoPublicacaoFeedback(
                status="falha_validacao",
                detalhe="Violação de Hard Jail, cabeçalho SPDX ODbL-1.0 ou versão de migração.",
                erros=erros_jail,
            )

        with (
            tempfile.TemporaryDirectory(prefix=f"aresta_novo_{croqui_id}_") as tmp_novo,
            tempfile.TemporaryDirectory(prefix=f"aresta_base_{croqui_id}_") as tmp_base,
        ):
            dir_comp_novo = Path(tmp_novo)
            croqui_novo, erros_comp = _compilar_croqui_em_pasta_temporaria(
                pasta_croqui, dir_comp_novo
            )
            if erros_comp or croqui_novo is None:
                if modo_reconciliacao_pr and limpar_merge_em_falha is not None:
                    limpar_merge_em_falha()
                return ResultadoPublicacaoFeedback(
                    status="falha_validacao",
                    detalhe="Falha na compilação oficial do croqui.",
                    erros=erros_comp,
                )

            if not autorizado_por_mantenedor and not modo_reconciliacao_pr:
                dir_comp_base = Path(tmp_base)
                croqui_base, _ = _compilar_croqui_em_pasta_temporaria(
                    diretorio_base_referencia, dir_comp_base
                )
                assert croqui_base is not None
                aval = avaliar_impacto_alteracao_feedback(
                    dir_compilado_base=dir_comp_base,
                    dir_compilado_novo=dir_comp_novo,
                    croqui_base=croqui_base,
                    croqui_novo=croqui_novo,
                )
                if aval.eh_mudanca_maior:
                    _restaurar_snapshot_diretorio(pasta_croqui, snapshot_base)
                    lista_motivos = "\n".join(f"- {m}" for m in aval.motivos)
                    self._cliente_github.publicar_comentario(
                        numero_issue_ou_pr,
                        "🤖 Identifiquei a alteração solicitada, mas ela foi classificada como "
                        "**Mudança Maior** e requer confirmação humana antes de abrir Pull Request:\n\n"
                        f"**Plano preparado:** {resumo_mudanca}\n\n"
                        f"**Motivos da guarda de segurança:**\n{lista_motivos}\n\n"
                        "💡 Um mantenedor pode autorizar a aplicação comentando `/ai-fix Pode aplicar`.",
                    )
                    self._cliente_github.aplicar_label_estado_ia(
                        numero_issue_ou_pr, "ia:aguardando-humano"
                    )
                    if limpar_merge_em_falha is not None:
                        limpar_merge_em_falha()
                    return ResultadoPublicacaoFeedback(
                        status="confirmacao_necessaria",
                        detalhe="; ".join(aval.motivos),
                        erros=list(aval.motivos),
                    )

        dados_alvo = self._cliente_github.obter_issue_ou_pr(numero_issue_ou_pr)
        branch_alvo = (
            dados_alvo.branch_head
            if (dados_alvo.eh_pull_request and dados_alvo.branch_head)
            else f"ai-fix/issue-{numero_issue_ou_pr}"
        )
        referencia_fechamento = (
            "" if dados_alvo.eh_pull_request else f"\n\nFixes #{numero_issue_ou_pr}"
        )
        mensagem_commit = f"{titulo_pr}\n\n{resumo_mudanca}{referencia_fechamento}"
        self._executor_git(branch_alvo, mensagem_commit, pasta_croqui)

        if modo_reconciliacao_pr:
            self._cliente_github.publicar_comentario(
                numero_issue_ou_pr,
                f"🤖 Pull Request #{numero_issue_ou_pr} reconciliada automaticamente com `origin/main` "
                f"na branch `{branch_alvo}`!\n\n"
                f"**Resumo:** {resumo_mudanca}",
            )
            self._cliente_github.aplicar_label_rastreio(
                numero_issue_ou_pr,
                LABEL_PR_RECONCILIADA,
                COR_LABEL_PR_RECONCILIADA,
                DESCRICAO_LABEL_PR_RECONCILIADA,
            )
            return ResultadoPublicacaoFeedback(
                status="pr_reconciliada",
                numero_pr=numero_issue_ou_pr,
                detalhe=f"Pull Request #{numero_issue_ou_pr} reconciliada com sucesso.",
            )

        pr_existente = (
            self._cliente_github.buscar_pr_aberta_por_branch(branch_alvo)
            if not dados_alvo.eh_pull_request
            else None
        )
        if dados_alvo.eh_pull_request or pr_existente is not None:
            num_pr = numero_issue_ou_pr if dados_alvo.eh_pull_request else pr_existente.numero  # type: ignore[union-attr]
            url_pr = "" if dados_alvo.eh_pull_request else pr_existente.url_html  # type: ignore[union-attr]
            self._cliente_github.publicar_comentario(
                numero_issue_ou_pr,
                f"🤖 Pull Request #{num_pr} atualizada com sucesso na branch `{branch_alvo}`!\n\n"
                f"**Resumo:** {resumo_mudanca}",
            )
            self._cliente_github.aplicar_label_estado_ia(numero_issue_ou_pr, "ia:pr-aberta")
            return ResultadoPublicacaoFeedback(
                status="pr_atualizada",
                numero_pr=num_pr,
                url_pr=url_pr,
                detalhe=f"Pull Request #{num_pr} atualizada.",
            )

        corpo_pr = (
            "## 🤖 Proposta Automática de Correção de Croqui\n\n"
            f"**Resumo:** {resumo_mudanca}\n\n"
            f"Fixes #{numero_issue_ou_pr}\n\n"
            "## Governança PEA\n\n"
            "- [x] **Dispensa PEA** — correção de dados de croqui a partir de feedback de usuário."
        )
        nova_pr = self._cliente_github.criar_pull_request(
            branch_head=branch_alvo,
            titulo=titulo_pr,
            corpo=corpo_pr,
        )
        self._cliente_github.publicar_comentario(
            numero_issue_ou_pr,
            f"🤖 Criei uma proposta de correção automática na **Pull Request #{nova_pr.numero}**: "
            f"{nova_pr.url_html}\n\n"
            f"**Resumo da alteração:** {resumo_mudanca}\n\n"
            "💡 Para solicitar ajustes adicionais, comente `/ai-fix <instruções>` aqui ou diretamente na PR.",
        )
        self._cliente_github.aplicar_label_estado_ia(numero_issue_ou_pr, "ia:pr-aberta")
        return ResultadoPublicacaoFeedback(
            status="pr_criada",
            numero_pr=nova_pr.numero,
            url_pr=nova_pr.url_html,
            detalhe=f"Pull Request #{nova_pr.numero} criada.",
        )

    def marcar_aguardando_humano(
        self,
        *,
        numero_issue_ou_pr: int,
        motivo: str,
        croqui_id: str | None = None,
        diretorio_base_referencia: Path | None = None,
        limpar_merge_em_falha: Callable[[], None] | None = None,
    ) -> ResultadoPublicacaoFeedback:
        """Limpa merge pendente (se houver), restaura alterações locais, comenta e aplica `ia:aguardando-humano`."""
        if limpar_merge_em_falha is not None:
            limpar_merge_em_falha()
        if croqui_id and diretorio_base_referencia is not None:
            pasta_croqui = self._diretorio_database / croqui_id
            _restaurar_snapshot_diretorio(
                pasta_croqui, _capturar_snapshot_diretorio(diretorio_base_referencia)
            )
        self._cliente_github.publicar_comentario(
            numero_issue_ou_pr,
            "🤖 Analisei o feedback, mas não gerei alteração automática pelo seguinte motivo:\n"
            f"> {motivo}\n\n"
            "💡 Um mantenedor pode comentar `/ai-fix <instruções extras>` para orientar a correção.",
        )
        self._cliente_github.aplicar_label_estado_ia(numero_issue_ou_pr, "ia:aguardando-humano")
        return ResultadoPublicacaoFeedback(
            status="aguardando_humano",
            detalhe=motivo,
        )
