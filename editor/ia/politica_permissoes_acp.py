# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Política determinística fail-closed de permissões ACP e jaula de anexos da sessão."""

from __future__ import annotations

import re
import shutil
import tempfile
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

from acp.schema import PermissionOption

NOME_SERVIDOR_MCP_EDITOR = "editor-aresta"

FERRAMENTAS_CONFIRMACAO_OBRIGATORIA: frozenset[str] = frozenset(
    {
        "aresta_criar_pull_request",
    }
)

FERRAMENTAS_BUSCA_WEB_SOMENTE_LEITURA: frozenset[str] = frozenset(
    {
        "search_web",
        "web_search",
        "google_web_search",
    }
)

_PADRAO_PREFIXO_MCP = re.compile(
    r"^(?:mcp__)?(?P<servidor>editor-aresta(?:_[A-Za-z0-9-]+)?)(?:__|:|/)(?P<ferramenta>[A-Za-z0-9_.-]+)$"
)
_PADRAO_CARACTERES_NOME_ARQUIVO = re.compile(r"[^A-Za-z0-9._-]+")


class DecisaoPermissaoAcp(Enum):
    """Decisão determinística para uma solicitação `session/request_permission`."""

    PERMITIR = "permitir"
    CONFIRMAR_USUARIO = "confirmar_usuario"
    NEGAR = "negar"


@dataclass(frozen=True)
class ResultadoAvaliacaoPermissao:
    """Resultado detalhado da avaliação de segurança para uma chamada de ferramenta ACP."""

    decisao: DecisaoPermissaoAcp
    ferramenta_resolvida: str
    servidor_mcp: str
    motivo: str


def _eh_servidor_editor_aresta(nome_servidor: str) -> bool:
    limpo = nome_servidor.strip().lower()
    return limpo == NOME_SERVIDOR_MCP_EDITOR or limpo.startswith(f"{NOME_SERVIDOR_MCP_EDITOR}_")


def _extrair_identificador_metadados(metadados: Mapping[str, Any] | None) -> str:
    if not isinstance(metadados, Mapping):
        return ""
    for chave in ("toolName", "tool_name", "name"):
        val = metadados.get(chave)
        if isinstance(val, str) and val.strip():
            return val.strip()
    for val in metadados.values():
        if isinstance(val, Mapping):
            for chave in ("toolName", "tool_name", "name"):
                sub = val.get(chave)
                if isinstance(sub, str) and sub.strip():
                    return sub.strip()
    return ""


def _extrair_chamada(
    nome_ferramenta: str,
    raw_input: Mapping[str, Any] | None,
    *,
    titulo: str = "",
    metadados: Mapping[str, Any] | None = None,
) -> tuple[str, str, Mapping[str, Any]]:
    dados = raw_input if isinstance(raw_input, Mapping) else {}
    nome_limpo = nome_ferramenta.strip()

    # Caso 1: chamada embrulhada via call_mcp_tool (ex.: Antigravity ACP) ou payload explícito ServerName/ToolName
    servidor_raw = str(dados.get("ServerName") or dados.get("server_name") or "").strip()
    tool_raw = str(dados.get("ToolName") or dados.get("tool_name") or "").strip()
    if nome_limpo == "call_mcp_tool" or (not nome_limpo and servidor_raw and tool_raw):
        args_brutos = dados.get("Arguments") or dados.get("arguments")
        args_mcp: Mapping[str, Any] = args_brutos if isinstance(args_brutos, Mapping) else {}
        return servidor_raw, tool_raw, args_mcp

    # Caso 2: quando `ToolCallUpdate.name` é omitido/None, recupera o identificador em `_meta` ou no `title`
    if not nome_limpo:
        nome_limpo = _extrair_identificador_metadados(metadados)
    if not nome_limpo:
        titulo_limpo = titulo.strip()
        if (
            _PADRAO_PREFIXO_MCP.match(titulo_limpo) is not None
            or titulo_limpo.lower() in FERRAMENTAS_BUSCA_WEB_SOMENTE_LEITURA
        ):
            nome_limpo = titulo_limpo

    # Caso 3: nome prefixado por agente ACP (mcp__editor-aresta__aresta_... ou editor-aresta:aresta_...)
    m_pref = _PADRAO_PREFIXO_MCP.match(nome_limpo)
    if m_pref is not None:
        return m_pref.group("servidor"), m_pref.group("ferramenta"), dados

    return "", nome_limpo, dados


class PoliticaPermissoesAcp:
    """
    Aplica contenção estrita *fail-closed* sobre pedidos de permissão do agente ACP:
    - Auto-aprova ferramentas reversíveis do `editor-aresta` (do mesmo `id_croqui`) e busca web somente-leitura;
    - Exige confirmação explícita do usuário para `aresta_criar_pull_request`;
    - Nega automaticamente terminal, escrita em disco, browser, outros MCPs e cruzamento de janela;
    - Em modo `somente_negacao=True` (sessões descartáveis de resumo de PR), nega toda e qualquer ferramenta.
    """

    def __init__(self, id_croqui_sessao: str = "", *, somente_negacao: bool = False) -> None:
        self.id_croqui_sessao: str = id_croqui_sessao.strip()
        self.somente_negacao: bool = somente_negacao

    def atualizar_id_croqui_sessao(self, id_croqui: str) -> None:
        """Atualiza o `id_croqui` vinculado à sessão (ex.: após handoff da Tela de Abertura)."""
        self.id_croqui_sessao = id_croqui.strip()

    def avaliar(
        self,
        *,
        nome_ferramenta: str,
        raw_input: Mapping[str, Any] | None = None,
        titulo: str = "",
        metadados: Mapping[str, Any] | None = None,
    ) -> ResultadoAvaliacaoPermissao:
        """Avalia uma solicitação de permissão e retorna a decisão determinística."""
        servidor, ferramenta, argumentos = _extrair_chamada(
            nome_ferramenta,
            raw_input,
            titulo=titulo,
            metadados=metadados,
        )

        if self.somente_negacao:
            return ResultadoAvaliacaoPermissao(
                decisao=DecisaoPermissaoAcp.NEGAR,
                ferramenta_resolvida=ferramenta,
                servidor_mcp=servidor,
                motivo="Sessão descartável sem permissão para executar ferramentas.",
            )

        if servidor:
            if not _eh_servidor_editor_aresta(servidor) or not ferramenta.startswith("aresta_"):
                return ResultadoAvaliacaoPermissao(
                    decisao=DecisaoPermissaoAcp.NEGAR,
                    ferramenta_resolvida=ferramenta,
                    servidor_mcp=servidor,
                    motivo=f"Servidor ou ferramenta MCP não autorizada: {servidor}/{ferramenta}.",
                )

            id_croqui_arg = str(argumentos.get("id_croqui") or "").strip()
            if self.id_croqui_sessao and id_croqui_arg and id_croqui_arg != self.id_croqui_sessao:
                return ResultadoAvaliacaoPermissao(
                    decisao=DecisaoPermissaoAcp.NEGAR,
                    ferramenta_resolvida=ferramenta,
                    servidor_mcp=servidor,
                    motivo=(
                        f"Ferramenta MCP bloqueada: id_croqui '{id_croqui_arg}' diverge "
                        f"da janela ativa '{self.id_croqui_sessao}'."
                    ),
                )

            if ferramenta in FERRAMENTAS_CONFIRMACAO_OBRIGATORIA:
                return ResultadoAvaliacaoPermissao(
                    decisao=DecisaoPermissaoAcp.CONFIRMAR_USUARIO,
                    ferramenta_resolvida=ferramenta,
                    servidor_mcp=servidor,
                    motivo=f"Ação irreversível '{ferramenta}' requer confirmação explícita.",
                )

            return ResultadoAvaliacaoPermissao(
                decisao=DecisaoPermissaoAcp.PERMITIR,
                ferramenta_resolvida=ferramenta,
                servidor_mcp=servidor,
                motivo=f"Ferramenta reversível do Editor Aresta autorizada: {ferramenta}.",
            )

        if ferramenta.lower() in FERRAMENTAS_BUSCA_WEB_SOMENTE_LEITURA:
            return ResultadoAvaliacaoPermissao(
                decisao=DecisaoPermissaoAcp.PERMITIR,
                ferramenta_resolvida=ferramenta,
                servidor_mcp="",
                motivo=f"Busca web somente-leitura autorizada: {ferramenta}.",
            )

        return ResultadoAvaliacaoPermissao(
            decisao=DecisaoPermissaoAcp.NEGAR,
            ferramenta_resolvida=ferramenta,
            servidor_mcp="",
            motivo=f"Ferramenta externa bloqueada por segurança: {ferramenta or 'desconhecida'}.",
        )


def selecionar_opcao_permissao(
    opcoes: Sequence[PermissionOption],
    *,
    permitir: bool,
) -> str | None:
    """Seleciona o `option_id` adequado exclusivamente a partir de `PermissionOption.kind`."""
    preferencias = ("allow_once", "allow_always") if permitir else ("reject_once", "reject_always")
    for kind_desejado in preferencias:
        for opcao in opcoes:
            if opcao.kind == kind_desejado:
                return opcao.option_id
    return None


class PastaIsoladaSessaoAcp:
    """Diretório temporário `cwd` isolado contendo exclusivamente arquivos anexados pelo usuário."""

    def __init__(
        self,
        *,
        base_temp: Path | None = None,
        id_sessao: str | None = None,
    ) -> None:
        raiz = base_temp if base_temp is not None else Path(tempfile.gettempdir())
        sufixo = (id_sessao or uuid.uuid4().hex[:12]).strip()
        self.caminho: Path = (raiz / f"aresta_acp_{sufixo}").resolve()
        self.caminho.mkdir(parents=True, exist_ok=True)

    def anexar_arquivo(self, origem: Path) -> Path:
        """Copia um arquivo explicitamente anexado pelo usuário para dentro do `cwd` isolado."""
        caminho_origem = Path(origem)
        if not caminho_origem.is_file():
            raise FileNotFoundError(f"Arquivo de anexo não encontrado: {caminho_origem}")

        nome_limpo = _PADRAO_CARACTERES_NOME_ARQUIVO.sub("_", caminho_origem.name).strip("._")
        if not nome_limpo:
            nome_limpo = "anexo"
        candidato = self.caminho / nome_limpo
        contador = 1
        while candidato.exists():
            candidato = (
                self.caminho / f"{Path(nome_limpo).stem}_{contador}{Path(nome_limpo).suffix}"
            )
            contador += 1

        shutil.copy2(caminho_origem, candidato)
        return candidato

    def limpar(self) -> None:
        """Remove o diretório isolado da sessão e todos os anexos copiados (idempotente)."""
        if self.caminho.exists():
            shutil.rmtree(self.caminho, ignore_errors=True)
