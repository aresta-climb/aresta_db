# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca pura (sem QObject/QWidget) para pré-aquecimento de módulos e carregamento
completo da árvore Protobuf de um croqui em thread de segundo plano.
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from google.protobuf import json_format

from aresta_api.proto.generated.croqui_pb2 import (
    ArquivoBaseVetorial,
    ArquivoCuradoriaBetas,
    ArquivoGrupo,
    ArquivoMalhaEstrada,
    ArquivoMapaNavegacao,
    ArquivoMapas,
    ArquivoMarkdown,
    ArquivoSetor,
    Croqui,
)
from editor.core.avaliador_nota_qualidade import (
    ResultadoNotaQualidade,
    avaliar_nota_qualidade_croqui,
)
from editor.core.serializacao_util import carregar_yaml
from scripts.deploy_generated import registrar_snapshot_disco_arquivo
from scripts.migrador import (
    ErroSchemaIncompativel,
    aplicar_migracoes,
    obter_ultima_versao_migracao,
    obter_versao_migracao_croqui,
)

_PADRAO_FRONTMATTER = re.compile(
    r"^---([ \t]*\r?\n(?:.*?\r?\n)?)---([ \t]*(?:\r?\n.*)?)$",
    re.DOTALL,
)


@dataclass(frozen=True)
class PacoteCroquiCarregado:
    """Agrega os artefatos puros hidratados fora da thread de interface gráfica."""

    caminho_db: Path
    croqui_data: dict[str, Any]
    croqui_msg: Croqui
    cache_json_original: dict[str, dict[str, Any]]
    houve_migracao: bool
    commit_base_sha: str
    resultado_qualidade_inicial: ResultadoNotaQualidade
    traducoes_em_memoria: dict[str, Any] = field(default_factory=dict)


def _remover_quebra_inicial(texto: str) -> str:
    return texto[1:] if texto.startswith("\n") else texto


def _ler_objeto_com_frontmatter(
    caminho_arquivo: Path,
    message_ref: Any,
    ext_descriptor: Any,
    cache_json_original_out: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    conteudo = caminho_arquivo.read_text(encoding="utf-8")
    match_fm = _PADRAO_FRONTMATTER.match(conteudo)
    if match_fm:
        frontmatter_str = match_fm.group(1)
        body_str = _remover_quebra_inicial(match_fm.group(2))
        try:
            carregado_fm = carregar_yaml(frontmatter_str) or {}
        except Exception as exc:
            from editor.core.registro_log import obter_logger

            obter_logger("carregador_croqui").warning(
                "Frontmatter YAML inválido ao carregar croqui: %s", exc
            )
            carregado_fm = {}
        dados = dict(carregado_fm) if isinstance(carregado_fm, dict) else {}

        if not message_ref.HasExtension(ext_descriptor):
            message_ref.Extensions[ext_descriptor].caminho_original = ""

        json_str = json.dumps(dados, ensure_ascii=False)
        message_ref.Extensions[ext_descriptor].dados_json_originais = json_str
        cache_json_original_out[json_str] = copy.deepcopy(dados)
        registrar_snapshot_disco_arquivo(caminho_arquivo, dados, body_str)

        if body_str:
            dados["descricao"] = body_str
        return dados

    try:
        carregado = carregar_yaml(conteudo) or {}
    except Exception as exc:
        from editor.core.registro_log import obter_logger

        obter_logger("carregador_croqui").warning("YAML inválido ao carregar conteúdo: %s", exc)
        return {}
    return dict(carregado) if isinstance(carregado, dict) else {}


def _limpar_extensao_se_presente(bloco: Any, ext_descriptor: Any) -> None:
    if bloco.HasExtension(ext_descriptor):
        bloco.ClearExtension(ext_descriptor)


def _sanitizar_dados_curadoria_betas(dados_cur: dict[str, Any]) -> None:
    dados_cur.pop("uid", None)
    dados_cur.pop("id", None)
    escaladas = dados_cur.get("escaladas")
    if isinstance(escaladas, list):
        for item_esc in escaladas:
            if isinstance(item_esc, dict):
                item_esc.pop("uid", None)
                item_esc.pop("id", None)


def hidratar_arquivos_externos_protobuf(
    croqui_msg: Any,
    caminho_db: Path,
    cache_json_original_out: dict[str, dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """
    Carrega e mescla na mensagem Protobuf `Croqui` todos os arquivos externos (`.md` e `.yaml`)
    sem instanciar objetos `QObject`, permitindo execução segura em worker threads.
    """
    cache_json: dict[str, dict[str, Any]] = (
        cache_json_original_out if cache_json_original_out is not None else {}
    )
    if not caminho_db.exists():
        return cache_json

    def _hidratar_bloco(
        bloco: Any,
        ext_descriptor: Any,
        *,
        caminho_novo_fixo: str | None = None,
        aceitar_fallback_yaml: bool = False,
        preparar_dados: Callable[[dict[str, Any]], None] | None = None,
        pos_hidratar: Callable[[Any], None] | None = None,
    ) -> None:
        if bloco.WhichOneof("arquivo") != "caminho" or not bloco.caminho:
            return
        nome_relativo = str(bloco.caminho)
        caminho_arquivo = caminho_db / nome_relativo
        if aceitar_fallback_yaml and not caminho_arquivo.exists() and nome_relativo.endswith(".md"):
            alt_yaml = f"{nome_relativo[:-3]}.yaml"
            if (caminho_db / alt_yaml).exists():
                nome_relativo = alt_yaml
                caminho_arquivo = caminho_db / alt_yaml
        if not caminho_arquivo.exists():
            return

        try:
            dados = _ler_objeto_com_frontmatter(caminho_arquivo, bloco, ext_descriptor, cache_json)
            if not dados:
                _limpar_extensao_se_presente(bloco, ext_descriptor)
                return
            if preparar_dados is not None:
                preparar_dados(dados)
            json_format.ParseDict(dados, bloco.conteudo, ignore_unknown_fields=True)
            bloco.Extensions[ext_descriptor].caminho_original = nome_relativo
            bloco.Extensions[ext_descriptor].caminho_novo = caminho_novo_fixo or nome_relativo
            bloco.ClearField("caminho")
            if pos_hidratar is not None:
                pos_hidratar(bloco)
        except Exception as exc:
            from editor.core.registro_log import obter_logger

            obter_logger("carregador_croqui").warning(
                "Falha ao hidratar bloco externo do croqui: %s", exc
            )
            _limpar_extensao_se_presente(bloco, ext_descriptor)

    def _hidratar_setor(arq_setor: Any) -> None:
        _hidratar_bloco(arq_setor, ArquivoSetor.ext_metadados_arquivo)

    def _hidratar_subsetores_grupo(arq_grupo: Any) -> None:
        for subsetor in arq_grupo.conteudo.setores:
            _hidratar_setor(subsetor)

    def _hidratar_base_vetorial_navegacao(arq_mapa_nav: Any) -> None:
        if arq_mapa_nav.conteudo.HasField("base_vetorial"):
            _hidratar_bloco(
                arq_mapa_nav.conteudo.base_vetorial,
                ArquivoBaseVetorial.ext_metadados_arquivo,
            )
            if arq_mapa_nav.conteudo.base_vetorial.WhichOneof("arquivo") == "caminho":
                arq_mapa_nav.conteudo.ClearField("base_vetorial")

    # 1. Páginas estruturadas (Markdown)
    def _hidratar_arquivo_markdown(md: Any) -> None:
        if md.WhichOneof("arquivo") == "caminho" and md.caminho:
            nome_relativo = str(md.caminho)
            caminho_arquivo = caminho_db / nome_relativo
            if caminho_arquivo.exists():
                try:
                    conteudo_md = caminho_arquivo.read_text(encoding="utf-8")
                    frontmatter_bloco = ""
                    corpo_md = conteudo_md
                    match_md = _PADRAO_FRONTMATTER.match(conteudo_md)
                    if match_md:
                        frontmatter_bloco = f"---{match_md.group(1)}---\n"
                        corpo_md = _remover_quebra_inicial(match_md.group(2))
                    md.conteudo = corpo_md
                    md.Extensions[
                        ArquivoMarkdown.ext_metadados_arquivo
                    ].caminho_original = nome_relativo
                    md.Extensions[
                        ArquivoMarkdown.ext_metadados_arquivo
                    ].caminho_novo = nome_relativo
                    if frontmatter_bloco:
                        md.Extensions[
                            ArquivoMarkdown.ext_metadados_arquivo
                        ].dados_json_originais = frontmatter_bloco
                    md.ClearField("caminho")
                except Exception as exc:
                    from editor.core.registro_log import obter_logger

                    obter_logger("carregador_croqui").warning(
                        "Falha ao hidratar arquivo Markdown do croqui: %s", exc
                    )
                    _limpar_extensao_se_presente(md, ArquivoMarkdown.ext_metadados_arquivo)

    if croqui_msg.HasField("paginas"):
        for secao_nome in ("regras", "explorar", "comunidade"):
            secao_msg = getattr(croqui_msg.paginas, secao_nome)
            if secao_msg.HasField("conteudo"):
                _hidratar_arquivo_markdown(secao_msg.conteudo)
            for pagina in secao_msg.subpaginas:
                if pagina.HasField("conteudo"):
                    _hidratar_arquivo_markdown(pagina.conteudo)

    # 2. Mapas gerais, malha de estrada, mapa de navegação, setores e grupos na raiz do Croqui
    if croqui_msg.HasField("mapas_gerais"):
        _hidratar_bloco(croqui_msg.mapas_gerais, ArquivoMapas.ext_metadados_arquivo)
    if croqui_msg.HasField("malha_estrada"):
        _hidratar_bloco(croqui_msg.malha_estrada, ArquivoMalhaEstrada.ext_metadados_arquivo)
        if croqui_msg.malha_estrada.WhichOneof("arquivo") == "caminho":
            croqui_msg.ClearField("malha_estrada")
    if croqui_msg.HasField("mapa_navegacao"):
        _hidratar_bloco(
            croqui_msg.mapa_navegacao,
            ArquivoMapaNavegacao.ext_metadados_arquivo,
            pos_hidratar=_hidratar_base_vetorial_navegacao,
        )
        if croqui_msg.mapa_navegacao.WhichOneof("arquivo") == "caminho":
            croqui_msg.ClearField("mapa_navegacao")
    for sg in croqui_msg.setores_ou_grupos:
        if sg.HasField("setor"):
            _hidratar_setor(sg.setor)
        elif sg.HasField("grupo"):
            _hidratar_bloco(
                sg.grupo,
                ArquivoGrupo.ext_metadados_arquivo,
                pos_hidratar=_hidratar_subsetores_grupo,
            )

    # 3. Curadoria de betas (`curadoria_betas.yaml` ou `.md` legado)
    if croqui_msg.HasField("curadoria_betas"):
        _hidratar_bloco(
            croqui_msg.curadoria_betas,
            ArquivoCuradoriaBetas.ext_metadados_arquivo,
            caminho_novo_fixo="curadoria_betas.yaml",
            aceitar_fallback_yaml=True,
            preparar_dados=_sanitizar_dados_curadoria_betas,
        )

    return cache_json


def carregar_pacote_croqui(
    caminho_db: Path | str,
    *,
    obter_commit_sha: Callable[[], str] | None = None,
    executar_migracoes: bool = True,
    flags_experimentais: Any | None = None,
    diretorio_migracoes: Path | None = None,
) -> PacoteCroquiCarregado | None:
    """
    Valida compatibilidade de schema (Fail-Fast), executa migrações, lê `croqui.yaml`,
    hidrata arquivos externos, avalia a `nota_qualidade` e obtém `commit_base_sha` fora da UI thread.
    """
    from editor.core.flags_experimentais import FlagsExperimentais

    flags = (
        flags_experimentais
        if isinstance(flags_experimentais, FlagsExperimentais)
        else FlagsExperimentais()
    )
    caminho_db_path = Path(caminho_db)
    if not caminho_db_path.is_dir():
        return None

    yaml_path = caminho_db_path / "croqui.yaml"
    if not yaml_path.is_file():
        return None

    versao_croqui = obter_versao_migracao_croqui(caminho_db_path)
    versao_editor = obter_ultima_versao_migracao(diretorio_migracoes=diretorio_migracoes)
    if versao_croqui > versao_editor:
        raise ErroSchemaIncompativel(
            versao_croqui=versao_croqui,
            versao_suportada=versao_editor,
        )

    houve_migracao = (
        aplicar_migracoes(caminho_db_path, diretorio_migracoes=diretorio_migracoes)
        if executar_migracoes
        else False
    )

    carregado_raiz = carregar_yaml(yaml_path.read_text(encoding="utf-8")) or {}
    croqui_data: dict[str, Any] = dict(carregado_raiz) if isinstance(carregado_raiz, dict) else {}

    croqui_msg = json_format.ParseDict(croqui_data, Croqui(), ignore_unknown_fields=True)
    croqui_msg.Extensions[Croqui.ext_metadados_arquivo].dados_json_originais = json.dumps(
        croqui_data, ensure_ascii=False
    )
    registrar_snapshot_disco_arquivo(yaml_path, croqui_data, None)

    cache_json: dict[str, dict[str, Any]] = {}
    hidratar_arquivos_externos_protobuf(croqui_msg, caminho_db_path, cache_json)

    from editor.core.traducoes_croqui import (
        IDIOMA_ORIGINAL_PADRAO,
        ErroValidacaoTraducao,
        carregar_todos_sidecars_disco,
        validar_idioma_original,
    )

    idioma_orig_bruto = str(croqui_msg.idioma_original or "").strip()
    try:
        idioma_orig = (
            validar_idioma_original(idioma_orig_bruto)
            if idioma_orig_bruto
            else IDIOMA_ORIGINAL_PADRAO
        )
        traducoes_em_memoria = carregar_todos_sidecars_disco(
            caminho_db_path, idioma_original=idioma_orig
        )
    except ErroValidacaoTraducao as exc_trad:
        from editor.core.telemetria import reportar_erro

        reportar_erro(
            exc_trad,
            etapa="carregar_traducoes_croqui",
            id_croqui=str(croqui_msg.id or ""),
        )
        traducoes_em_memoria = {}

    resultado_qualidade = avaliar_nota_qualidade_croqui(
        croqui_msg,
        traducoes_em_memoria=traducoes_em_memoria,
        incluir_navegacao=flags.navegacao,
        incluir_traducoes=flags.traducoes,
    )
    commit_sha = obter_commit_sha() if callable(obter_commit_sha) else ""

    return PacoteCroquiCarregado(
        caminho_db=caminho_db_path,
        croqui_data=croqui_data,
        croqui_msg=croqui_msg,
        cache_json_original=cache_json,
        houve_migracao=houve_migracao,
        commit_base_sha=commit_sha,
        resultado_qualidade_inicial=resultado_qualidade,
        traducoes_em_memoria=traducoes_em_memoria,
    )


def pre_aquecer_modulos_editor() -> None:
    """
    Pré-importa módulos pesados da janela principal em thread de segundo plano durante a
    `TelaDeAbertura`, evitando bloqueio de ~1-2s na transição entre janelas.
    """
    import editor.core.workspace
    import editor.legacy_views.area_principal
    import editor.mcp.registro_ferramentas
    import editor.mcp.servidor
    import editor.views.widget_editor_dados

    _ = (
        editor.core.workspace,
        editor.legacy_views.area_principal,
        editor.mcp.registro_ferramentas,
        editor.mcp.servidor,
        editor.views.widget_editor_dados,
    )
