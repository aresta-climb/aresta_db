# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Orquestrador de sessões ACP por janela, handoff de tela inicial e resumo de PR em segundo plano."""

from __future__ import annotations

import difflib
import json
import re
import sys
import threading
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot

from editor.core.historico import GerenciadorHistorico, RastreadorTurnoHistorico
from editor.core.telemetria import reportar_erro_acp
from editor.ia.catalogo_acp import (
    ComandoAgenteResolvido,
    ErroCatalogoAcp,
    GestorCatalogoAcp,
    InfoAgenteAcp,
)
from editor.ia.cliente_acp import (
    ClienteAcp,
    EstadoConexaoAcp,
    FabricaConexaoAcp,
    ModeloDisponivelAcp,
)
from editor.ia.politica_permissoes_acp import PastaIsoladaSessaoAcp, PoliticaPermissoesAcp
from editor.ia.preferencias_ia import PreferenciasIa, RepositorioPreferenciasIa

EXTENSOES_BINARIAS_DIFF: frozenset[str] = frozenset(
    {
        ".webp",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".bmp",
        ".pdf",
        ".binarypb",
        ".pb",
        ".bin",
        ".gpx",
        ".zip",
        ".ico",
        ".icns",
        ".mp4",
        ".mov",
        ".woff",
        ".woff2",
        ".ttf",
    }
)

ARQUIVOS_CACHE_OMITIDOS_DIFF: frozenset[str] = frozenset(
    {
        "base_navegacao.yaml",
        "curadoria_betas.yaml",
    }
)


def coletar_diff_textual_croqui(
    caminho_db_atual: Path,
    caminho_db_base: Path | None,
    arquivos_modificados: Sequence[str],
    *,
    limite_caracteres: int = 24000,
) -> str:
    """
    Calcula um diff textual unificado e truncado das alterações de um croqui para resumo de PR.
    Omite o conteúdo de binários/mídias e caches pesados (`base_navegacao.yaml`, `curadoria_betas.yaml`),
    listando apenas seus nomes para manter o prompt enxuto e o processamento rápido.
    """
    binarios: list[str] = []
    caches: list[str] = []
    textuais: list[str] = []
    for rel in arquivos_modificados:
        rel_norm = rel.replace("\\", "/").strip()
        nome_arq = Path(rel_norm).name.lower()
        sufixo = Path(rel_norm).suffix.lower()

        if sufixo in EXTENSOES_BINARIAS_DIFF:
            binarios.append(rel_norm)
        elif nome_arq in ARQUIVOS_CACHE_OMITIDOS_DIFF:
            caches.append(rel_norm)
        else:
            textuais.append(rel_norm)

    partes: list[str] = []
    tamanho_acumulado = 0
    truncado = False

    for rel_norm in textuais:
        arq_atual = caminho_db_atual / rel_norm
        arq_base = (caminho_db_base / rel_norm) if caminho_db_base is not None else None

        linhas_base = (
            arq_base.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
            if arq_base is not None and arq_base.is_file()
            else []
        )
        linhas_atual = (
            arq_atual.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
            if arq_atual.is_file()
            else []
        )
        if not linhas_base and not linhas_atual:
            continue

        bloco = "".join(
            difflib.unified_diff(
                linhas_base,
                linhas_atual,
                fromfile=f"a/{rel_norm}",
                tofile=f"b/{rel_norm}",
                n=2,
            )
        )
        if not bloco:
            continue

        if tamanho_acumulado + len(bloco) > limite_caracteres:
            restante = max(0, limite_caracteres - tamanho_acumulado)
            partes.append(bloco[:restante])
            truncado = True
            break
        partes.append(bloco)
        tamanho_acumulado += len(bloco)

    if binarios:
        partes.append(
            "Arquivos binários/mídia alterados (conteúdo omitido):\n"
            + "\n".join(f"- {b}" for b in binarios)
        )
    if caches:
        partes.append(
            "Arquivos de cache/índice alterados (conteúdo omitido):\n"
            + "\n".join(f"- {c}" for c in caches)
        )
    if truncado:
        partes.append("... [diff truncado]")

    texto_final = "\n\n".join(p.strip() for p in partes if p.strip())
    return texto_final or "Sem diferenças textuais detalhadas."


def parsear_sugestao_pr_ia(texto: str, *, titulo_padrao: str = "") -> tuple[str, str]:
    """
    Extrai `(titulo, descricao)` da resposta da IA para o diálogo de Pull Request.
    Aceita JSON puro ou cercado por bloco Markdown ```` ```json ````; caso contrário usa
    a primeira linha como título e o restante como descrição.
    """
    limpo = texto.strip()
    if not limpo:
        raise ValueError("A resposta da IA para sugestão de Pull Request está vazia.")

    m_bloco = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", limpo, flags=re.DOTALL)
    candidato_json = m_bloco.group(1) if m_bloco else limpo
    if candidato_json.startswith("{"):
        try:
            dados = json.loads(candidato_json)
            titulo = str(dados.get("titulo") or titulo_padrao).strip()
            descricao = str(dados.get("descricao") or "").strip()
            return titulo, descricao
        except json.JSONDecodeError:
            pass

    linhas = [ln.strip() for ln in limpo.splitlines() if ln.strip()]
    if m_bloco is None and not linhas[0].startswith("```"):
        titulo_linha = linhas[0].lstrip("#").strip()
        descricao_resto = "\n".join(linhas[1:]).strip()
        return titulo_linha, descricao_resto
    return titulo_padrao.strip(), limpo


def montar_instrucoes_sistema_croqui(*, id_croqui: str = "", nome_croqui: str = "") -> str:
    """Monta as instruções de contexto injetadas via `systemPrompt` em cada sessão ACP."""
    base = (
        "Você é o assistente embutido do Editor Aresta (ecossistema Aresta Climb). "
        "Responda sempre em português brasileiro de forma clara e objetiva. "
        "Antes de editar campos do croqui, consulte o esquema via `aresta_obter_esquema_proto` "
        "e os guias de domínio via `aresta_listar_skills` / `aresta_ler_skill` no MCP `editor-aresta`. "
        "Nunca tente executar comandos de terminal nem acessar arquivos fora dos anexos desta conversa."
    )
    if id_croqui.strip():
        rotulo = (
            f'"{nome_croqui.strip()}" (`id_croqui="{id_croqui.strip()}"`)'
            if nome_croqui.strip()
            else f'`id_croqui="{id_croqui.strip()}"`'
        )
        return (
            f"{base}\n"
            f"Croqui ativo nesta janela: {rotulo}. "
            f'Passe sempre `id_croqui="{id_croqui.strip()}"` nas chamadas MCP desta janela.'
        )
    return base


@dataclass
class MensagemTranscriptAcp:
    """Entrada do histórico visual em memória de uma sessão ACP de chat."""

    papel: str
    conteudo: str
    cancelado: bool = False
    rastreador_turno: RastreadorTurnoHistorico | None = None


@dataclass
class SessaoChatJanela:
    """Estado isolado da sessão ACP vinculada a uma janela específica do Editor."""

    chave_janela: str
    session_id: str
    id_croqui: str
    nome_croqui: str
    porta_mcp: int
    pasta_isolada: PastaIsoladaSessaoAcp
    politica: PoliticaPermissoesAcp
    historico: GerenciadorHistorico | None = None
    transcript: list[MensagemTranscriptAcp] = field(default_factory=list)
    rastreador_ativo: RastreadorTurnoHistorico | None = None
    buffer_resposta_atual: list[str] = field(default_factory=list)
    anexos_pendentes: list[Path] = field(default_factory=list)
    em_andamento: bool = False
    cancelado_turno_atual: bool = False
    modelos_disponiveis: list[ModeloDisponivelAcp] = field(default_factory=list)


@dataclass
class _PedidoSessaoJanela:
    chave_janela: str
    id_croqui: str
    nome_croqui: str
    porta_mcp: int | None
    pasta_isolada: PastaIsoladaSessaoAcp
    politica: PoliticaPermissoesAcp
    historico: GerenciadorHistorico | None
    callback_descartavel: Callable[[str], None] | None = None
    callback_erro_descartavel: Callable[[str], None] | None = None
    cancelado: bool = False


class ThreadDiffPr(QThread):
    """Thread Qt dedicada ao cálculo do diff textual do croqui para resumo de PR."""

    diff_pronto = Signal(str)

    def __init__(
        self,
        *,
        caminho_db_atual: Path,
        caminho_db_base: Path | None,
        arquivos_modificados: Sequence[str],
    ) -> None:
        super().__init__()
        self.setObjectName("aresta-diff-pr")
        self._caminho_db_atual = caminho_db_atual
        self._caminho_db_base = caminho_db_base
        self._arquivos_modificados = list(arquivos_modificados)

    def run(self) -> None:
        sys.settrace(sys.gettrace() or threading.gettrace())
        self._executar_diff()

    def _executar_diff(self) -> None:
        texto_diff = coletar_diff_textual_croqui(
            caminho_db_atual=self._caminho_db_atual,
            caminho_db_base=self._caminho_db_base,
            arquivos_modificados=self._arquivos_modificados,
        )
        self.diff_pronto.emit(texto_diff)


class ThreadAquecimentoIa(QThread):
    """Thread Qt dedicada à resolução de catálogo e comando de aquecimento ACP."""

    comando_resolvido = Signal(object)

    def __init__(
        self,
        *,
        catalogo: GestorCatalogoAcp,
        preferencias: PreferenciasIa,
    ) -> None:
        super().__init__()
        self.setObjectName("aresta-aquecimento-ia")
        self._catalogo = catalogo
        self._preferencias = preferencias

    def run(self) -> None:
        sys.settrace(sys.gettrace() or threading.gettrace())
        self._executar_aquecimento()

    def _executar_aquecimento(self) -> None:
        agentes, _aviso = self._catalogo.carregar_catalogo(forcar_atualizacao=False)
        try:
            comando_bg = self._catalogo.resolver_execucao_agente(self._preferencias, agentes)
        except ErroCatalogoAcp:
            return
        self.comando_resolvido.emit(comando_bg)


class WorkerGeracaoResumoPr(QObject):
    """
    Executa em segundo plano a coleta do diff textual truncado e o disparo de uma sessão ACP
    descartável (sem servidores MCP) para sugerir título e descrição de Pull Request sem bloquear
    a UI thread (`< 8 ms`).
    """

    concluido = Signal(str, str)  # (titulo, descricao)
    erro = Signal(str)

    def __init__(
        self,
        *,
        gerenciador: GerenciadorAgenteIa,
        caminho_db_atual: Path,
        caminho_db_base: Path | None,
        arquivos_modificados: Sequence[str],
        titulo_padrao: str,
        historico_comandos: Sequence[str] = (),
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._gerenciador = gerenciador
        self._caminho_db_atual = Path(caminho_db_atual)
        self._caminho_db_base = Path(caminho_db_base) if caminho_db_base is not None else None
        self._arquivos_modificados = list(arquivos_modificados)
        self._titulo_padrao = titulo_padrao
        self._historico_comandos = [c.strip() for c in historico_comandos if c.strip()]
        self._cancelado = False
        self._session_id: str | None = None
        self._pasta_isolada: PastaIsoladaSessaoAcp | None = None
        self._pedido_pendente: _PedidoSessaoJanela | None = None
        self._chunks: list[str] = []
        self._thread_diff: ThreadDiffPr | None = None

    def iniciar(self) -> None:
        """Inicia o cálculo do diff em `QThread` dedicada fora da UI thread."""
        if not self._gerenciador.esta_conectado:
            self.erro.emit(
                "Conecte um agente de IA no painel lateral para gerar título e descrição."
            )
            return

        self._gerenciador._workers_resumo_pr.add(self)
        thread = ThreadDiffPr(
            caminho_db_atual=self._caminho_db_atual,
            caminho_db_base=self._caminho_db_base,
            arquivos_modificados=self._arquivos_modificados,
        )
        thread.diff_pronto.connect(
            self._iniciar_sessao_descartavel, Qt.ConnectionType.QueuedConnection
        )
        self._thread_diff = thread
        thread.start()

    @Slot(str)
    def _iniciar_sessao_descartavel(self, texto_diff: str) -> None:
        self._pasta_isolada = PastaIsoladaSessaoAcp(id_sessao=f"pr-{uuid.uuid4().hex[:8]}")
        bloco_arquivos = (
            "\n".join(f"- {arq}" for arq in self._arquivos_modificados)
            if self._arquivos_modificados
            else "(nenhum arquivo listado)"
        )
        bloco_historico = (
            "\n\nHistórico recente de ações no Editor:\n"
            + "\n".join(f"- {cmd}" for cmd in self._historico_comandos)
            if self._historico_comandos
            else ""
        )
        prompt_pr = (
            "Com base exclusivamente no resumo abaixo de um croqui de escalada do Aresta Climb, "
            "gere um título conciso e uma descrição objetiva em português brasileiro para o Pull Request.\n"
            'Responda APENAS com um objeto JSON no formato {"titulo": "...", "descricao": "..."}.\n'
            f"Título padrão de referência: {self._titulo_padrao}\n\n"
            f"Arquivos modificados:\n{bloco_arquivos}"
            f"{bloco_historico}\n\n"
            f"Diff textual das alterações:\n{texto_diff}"
        )

        def _quando_sessao_pronta(session_id: str) -> None:
            self._pedido_pendente = None
            self._session_id = session_id
            self._gerenciador._registrar_consumidor_descartavel(
                session_id,
                ao_texto=self._ao_texto,
                ao_concluir=self._ao_concluir,
                ao_erro=self._ao_erro,
            )
            self._gerenciador.cliente.enviar_prompt(session_id=session_id, texto=prompt_pr)

        self._pedido_pendente = self._gerenciador._criar_sessao_descartavel(
            pasta_isolada=self._pasta_isolada,
            ao_pronta=_quando_sessao_pronta,
            ao_erro=self._ao_erro,
        )

    def _ao_texto(self, pedaco: str) -> None:
        self._chunks.append(pedaco)

    def _ao_concluir(self, _razao: str) -> None:
        texto = "".join(self._chunks)
        self._limpar_recursos()
        try:
            titulo, descricao = parsear_sugestao_pr_ia(texto, titulo_padrao=self._titulo_padrao)
            self.concluido.emit(titulo, descricao)
        except Exception as exc:
            reportar_erro_acp(exc, etapa="acp.pr_resumo", categoria_falha="protocolo")
            self.erro.emit(f"Não foi possível interpretar a sugestão gerada pela IA: {exc}")

    def _ao_erro(self, mensagem: str) -> None:
        self._limpar_recursos()
        self.erro.emit(mensagem)

    def _limpar_recursos(self) -> None:
        self._gerenciador._workers_resumo_pr.discard(self)
        if self._thread_diff is not None:
            self._thread_diff.blockSignals(True)
            self._thread_diff.wait(2000)
            self._thread_diff.diff_pronto.disconnect(self._iniciar_sessao_descartavel)
            self._thread_diff = None
        if self._pedido_pendente is not None:
            self._pedido_pendente.cancelado = True
            self._pedido_pendente = None
        if self._session_id is not None:
            self._gerenciador._remover_consumidor_descartavel(self._session_id)
            self._session_id = None
        if self._pasta_isolada is not None:
            self._pasta_isolada.limpar()
            self._pasta_isolada = None

    def cancelar(self) -> None:
        """Cancela cooperativamente a geração em andamento e libera a pasta temporária."""
        if self._cancelado:
            return
        self._cancelado = True
        if self._session_id is not None:
            self._gerenciador.cliente.cancelar_turno(session_id=self._session_id)
        self._limpar_recursos()


class GerenciadorAgenteIa(QObject):
    """
    Orquestra o processo ACP aquecido compartilhado, sessões isoladas por janela,
    handoff contínuo da TelaDeCarregamento para a JanelaPrincipal e geração sob demanda de PR.
    """

    estado_conexao_alterado = Signal(bool, str)  # (conectado, nome_agente)
    sessao_pronta = Signal(str, str, list)  # (chave_janela, session_id, modelos)
    texto_recebido = Signal(str, str)  # (chave_janela, chunk)
    pensamento_recebido = Signal(str, str)  # (chave_janela, chunk)
    ferramenta_atualizada = Signal(str, object)  # (chave_janela, EventoFerramentaAcp)
    confirmacao_requerida = Signal(str, object)  # (chave_janela, PedidoConfirmacaoAcp)
    uso_contexto_atualizado = Signal(str, int, int)  # (chave_janela, usados, limite)
    turno_concluido = Signal(
        str, str, object
    )  # (chave_janela, razao, RastreadorTurnoHistorico | None)
    autenticacao_necessaria = Signal(list)
    autenticacao_concluida = Signal()
    erro_ocorrido = Signal(str, str, str)  # (chave_janela_ou_vazio, categoria, mensagem)

    def __init__(
        self,
        *,
        catalogo: GestorCatalogoAcp | None = None,
        repositorio_preferencias: RepositorioPreferenciasIa | None = None,
        fabrica_conexao: FabricaConexaoAcp | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.catalogo: GestorCatalogoAcp = catalogo or GestorCatalogoAcp()
        self.repositorio_preferencias: RepositorioPreferenciasIa = (
            repositorio_preferencias or RepositorioPreferenciasIa()
        )
        self.cliente: ClienteAcp = ClienteAcp(fabrica_conexao=fabrica_conexao, parent=self)
        self._sessoes_por_janela: dict[str, SessaoChatJanela] = {}
        self._janela_por_session_id: dict[str, str] = {}
        self._pedidos_pendentes: list[_PedidoSessaoJanela] = []
        self._consumidores_descartaveis: dict[
            str, tuple[Callable[[str], None], Callable[[str], None], Callable[[str], None]]
        ] = {}
        self._sessao_handoff: SessaoChatJanela | None = None
        self._ultimo_comando: ComandoAgenteResolvido | None = None
        self._threads_aquecimento: list[ThreadAquecimentoIa] = []
        self._workers_resumo_pr: set[WorkerGeracaoResumoPr] = set()
        self._conectado: bool = False
        self._encerrado: bool = False

        self.cliente.conectado.connect(self._ao_conectado, Qt.ConnectionType.QueuedConnection)
        self.cliente.desconectado.connect(self._ao_desconectado, Qt.ConnectionType.QueuedConnection)
        self.cliente.sessao_criada.connect(
            self._ao_sessao_criada, Qt.ConnectionType.QueuedConnection
        )
        self.cliente.texto_recebido.connect(
            self._ao_texto_recebido, Qt.ConnectionType.QueuedConnection
        )
        self.cliente.pensamento_recebido.connect(
            self._ao_pensamento_recebido, Qt.ConnectionType.QueuedConnection
        )
        self.cliente.ferramenta_atualizada.connect(
            self._ao_ferramenta_atualizada, Qt.ConnectionType.QueuedConnection
        )
        self.cliente.confirmacao_requerida.connect(
            self._ao_confirmacao_requerida, Qt.ConnectionType.QueuedConnection
        )
        self.cliente.uso_contexto_atualizado.connect(
            self._ao_uso_contexto, Qt.ConnectionType.QueuedConnection
        )
        self.cliente.turno_concluido.connect(
            self._ao_turno_concluido, Qt.ConnectionType.QueuedConnection
        )
        self.cliente.autenticacao_necessaria.connect(
            self._ao_autenticacao_necessaria, Qt.ConnectionType.QueuedConnection
        )
        self.cliente.autenticacao_concluida.connect(
            self._ao_autenticacao_concluida, Qt.ConnectionType.QueuedConnection
        )
        self.cliente.erro_ocorrido.connect(
            self._ao_erro_cliente, Qt.ConnectionType.QueuedConnection
        )

    @property
    def esta_conectado(self) -> bool:
        return self._conectado and self.cliente.esta_conectado

    @property
    def nome_agente_ativo(self) -> str:
        estado = self.cliente.estado_conexao
        if estado is not None:
            return estado.nome_agente
        if self._ultimo_comando is not None:
            return self._ultimo_comando.nome_exibicao
        return ""

    @property
    def preferencias(self) -> PreferenciasIa:
        return self.repositorio_preferencias.carregar()

    def carregar_catalogo_agentes(
        self, *, forcar_atualizacao: bool = False
    ) -> tuple[list[InfoAgenteAcp], str | None]:
        """Consulta o catálogo ACP (Registry + detecção local)."""
        return self.catalogo.carregar_catalogo(forcar_atualizacao=forcar_atualizacao)

    def aquecer_se_configurado(self) -> bool:
        """
        Dispara a resolução e o aquecimento do processo ACP totalmente fora da UI thread (`< 8 ms`)
        caso o usuário já possua um agente configurado (do catálogo ou customizado).
        """
        prefs = self.preferencias
        if not prefs.possui_agente_configurado():
            return False
        if prefs.agente_comando_customizado.strip():
            comando = self.catalogo.resolver_execucao_agente(prefs, ())
            self.conectar_agente(comando, persistir_preferencia=False)
            return True

        thread = ThreadAquecimentoIa(catalogo=self.catalogo, preferencias=prefs)
        thread.comando_resolvido.connect(
            self._ao_comando_aquecimento_resolvido, Qt.ConnectionType.QueuedConnection
        )
        self._threads_aquecimento.append(thread)
        thread.start()
        return True

    @Slot(object)
    def _ao_comando_aquecimento_resolvido(self, comando: ComandoAgenteResolvido) -> None:
        self.conectar_agente(comando, persistir_preferencia=False)

    def conectar_agente(
        self,
        comando: ComandoAgenteResolvido,
        *,
        persistir_preferencia: bool = True,
    ) -> None:
        """Conecta o cliente ACP ao comando informado e opcionalmente persiste a escolha."""
        self._ultimo_comando = comando
        if persistir_preferencia:
            atual = self.preferencias
            if comando.agente_id == "customizado":
                nova = PreferenciasIa(
                    painel_agente_visivel=atual.painel_agente_visivel,
                    agente_selecionado_id="",
                    agente_comando_customizado=comando.comando,
                    agente_args_customizados=list(comando.args),
                    modelo_preferido=atual.modelo_preferido,
                )
            else:
                nova = PreferenciasIa(
                    painel_agente_visivel=atual.painel_agente_visivel,
                    agente_selecionado_id=comando.agente_id,
                    agente_comando_customizado="",
                    agente_args_customizados=[],
                    modelo_preferido=atual.modelo_preferido,
                )
            self.repositorio_preferencias.salvar(nova)
        self.cliente.iniciar_conexao(comando)

    def reconectar_ultimo_agente(self) -> bool:
        """Reinicia o processo ACP usando o último comando conectado ou as preferências salvas."""
        if self._ultimo_comando is not None:
            self.cliente.iniciar_conexao(self._ultimo_comando)
            return True
        return self.aquecer_se_configurado()

    def iniciar_sessao_janela(
        self,
        *,
        chave_janela: str,
        porta_mcp: int,
        id_croqui: str = "",
        nome_croqui: str = "",
        historico: GerenciadorHistorico | None = None,
    ) -> None:
        """Cria uma nova sessão ACP isolada para a janela identificada por `chave_janela`."""
        self.encerrar_sessao_janela(chave_janela)
        pasta = PastaIsoladaSessaoAcp(id_sessao=f"{chave_janela}-{uuid.uuid4().hex[:6]}")
        politica = PoliticaPermissoesAcp(id_croqui_sessao=id_croqui)
        self._pedidos_pendentes.append(
            _PedidoSessaoJanela(
                chave_janela=chave_janela,
                id_croqui=id_croqui,
                nome_croqui=nome_croqui,
                porta_mcp=porta_mcp,
                pasta_isolada=pasta,
                politica=politica,
                historico=historico,
            )
        )
        instrucoes = montar_instrucoes_sistema_croqui(id_croqui=id_croqui, nome_croqui=nome_croqui)
        self.cliente.criar_sessao(
            cwd=pasta.caminho,
            porta_mcp=porta_mcp,
            politica=politica,
            instrucoes_sistema=instrucoes,
        )

    def _criar_sessao_descartavel(
        self,
        *,
        pasta_isolada: PastaIsoladaSessaoAcp,
        ao_pronta: Callable[[str], None],
        ao_erro: Callable[[str], None],
    ) -> _PedidoSessaoJanela:
        politica = PoliticaPermissoesAcp(
            id_croqui_sessao="__resumo_pr_descartavel__",
            somente_negacao=True,
        )
        pedido = _PedidoSessaoJanela(
            chave_janela="",
            id_croqui="__resumo_pr_descartavel__",
            nome_croqui="",
            porta_mcp=None,
            pasta_isolada=pasta_isolada,
            politica=politica,
            historico=None,
            callback_descartavel=ao_pronta,
            callback_erro_descartavel=ao_erro,
        )
        self._pedidos_pendentes.append(pedido)
        self.cliente.criar_sessao(
            cwd=pasta_isolada.caminho,
            porta_mcp=None,
            politica=politica,
            instrucoes_sistema=(
                "Gere apenas título e descrição de Pull Request em JSON com base no resumo enviado. "
                "Não chame nenhuma ferramenta externa."
            ),
        )
        return pedido

    def _registrar_consumidor_descartavel(
        self,
        session_id: str,
        *,
        ao_texto: Callable[[str], None],
        ao_concluir: Callable[[str], None],
        ao_erro: Callable[[str], None],
    ) -> None:
        self._consumidores_descartaveis[session_id] = (ao_texto, ao_concluir, ao_erro)

    def _remover_consumidor_descartavel(self, session_id: str) -> None:
        self._consumidores_descartaveis.pop(session_id, None)

    def obter_sessao_janela(self, chave_janela: str) -> SessaoChatJanela | None:
        return self._sessoes_por_janela.get(chave_janela)

    def anexar_arquivo(self, chave_janela: str, origem: Path) -> Path:
        """Copia o anexo para o `cwd` isolado da sessão e o enfileira para o próximo envio."""
        sessao = self._sessoes_por_janela.get(chave_janela)
        if sessao is None:
            raise ValueError(f"Sessão de chat não encontrada para a janela '{chave_janela}'.")
        destino = sessao.pasta_isolada.anexar_arquivo(origem)
        sessao.anexos_pendentes.append(destino)
        return destino

    def enviar_mensagem(self, chave_janela: str, texto: str) -> None:
        """Envia um turno multimodal na sessão da janela iniciando rastreamento de Undo."""
        sessao = self._sessoes_por_janela.get(chave_janela)
        if sessao is None:
            raise ValueError(f"Sessão de chat não encontrada para a janela '{chave_janela}'.")
        if sessao.rastreador_ativo is not None:
            sessao.rastreador_ativo.encerrar()
            sessao.rastreador_ativo = None
        if sessao.historico is not None:
            sessao.rastreador_ativo = sessao.historico.iniciar_rastreamento_turno_ia()
        sessao.buffer_resposta_atual.clear()
        sessao.em_andamento = True
        sessao.cancelado_turno_atual = False
        sessao.transcript.append(MensagemTranscriptAcp(papel="usuario", conteudo=texto))
        anexos = list(sessao.anexos_pendentes)
        sessao.anexos_pendentes.clear()
        self.cliente.enviar_prompt(session_id=sessao.session_id, texto=texto, anexos=anexos)

    def cancelar_turno(self, chave_janela: str) -> None:
        """Solicita cancelamento cooperativo (`session/cancel`) preservando edições já aplicadas."""
        sessao = self._sessoes_por_janela.get(chave_janela)
        if sessao is None:
            return
        sessao.cancelado_turno_atual = True
        self.cliente.cancelar_turno(session_id=sessao.session_id)

    def responder_confirmacao(self, id_pedido: str, *, aprovado: bool) -> None:
        self.cliente.responder_confirmacao(id_pedido, aprovado=aprovado)

    def selecionar_modelo(self, chave_janela: str, model_id: str) -> None:
        """Altera o modelo ativo na sessão e persiste como preferência padrão do usuário."""
        sessao = self._sessoes_por_janela.get(chave_janela)
        if sessao is None:
            return
        atual = self.preferencias
        self.repositorio_preferencias.salvar(
            PreferenciasIa(
                painel_agente_visivel=atual.painel_agente_visivel,
                agente_selecionado_id=atual.agente_selecionado_id,
                agente_comando_customizado=atual.agente_comando_customizado,
                agente_args_customizados=list(atual.agente_args_customizados),
                modelo_preferido=model_id.strip(),
            )
        )
        self.cliente.selecionar_modelo(session_id=sessao.session_id, model_id=model_id)

    def autenticar(self, method_id: str) -> None:
        self.cliente.autenticar(method_id)

    def reiniciar_conversa(self, chave_janela: str) -> None:
        """Descarta a sessão anterior (e sua pasta isolada) e abre uma conversa limpa."""
        sessao = self._sessoes_por_janela.get(chave_janela)
        if sessao is None:
            return
        self.iniciar_sessao_janela(
            chave_janela=chave_janela,
            porta_mcp=sessao.porta_mcp,
            id_croqui=sessao.id_croqui,
            nome_croqui=sessao.nome_croqui,
            historico=sessao.historico,
        )

    def preparar_handoff(self, chave_origem: str) -> bool:
        """
        Reserva a sessão ACP ativa e seu transcript em memória para transferência contínua
        da `TelaDeCarregamento` para a `JanelaPrincipal` sem destruir o `cwd` nem reiniciar o agente.
        """
        sessao = self._sessoes_por_janela.pop(chave_origem, None)
        if sessao is None:
            return False
        self._janela_por_session_id.pop(sessao.session_id, None)
        if self._sessao_handoff is not None:
            self._liberar_sessao(self._sessao_handoff)
        self._sessao_handoff = sessao
        return True

    def consumir_handoff(
        self,
        *,
        chave_destino: str,
        id_croqui: str,
        nome_croqui: str = "",
        porta_mcp: int | None = None,
        historico: GerenciadorHistorico | None = None,
    ) -> SessaoChatJanela | None:
        """Vincula a sessão reservada no handoff à `JanelaPrincipal`, atualizando `id_croqui`."""
        sessao = self._sessao_handoff
        if sessao is None:
            return None
        self._sessao_handoff = None
        sessao.chave_janela = chave_destino
        sessao.id_croqui = id_croqui
        sessao.nome_croqui = nome_croqui
        if porta_mcp is not None:
            sessao.porta_mcp = porta_mcp
        sessao.historico = historico
        if sessao.em_andamento and historico is not None and sessao.rastreador_ativo is None:
            sessao.rastreador_ativo = historico.iniciar_rastreamento_turno_ia()
        sessao.politica.atualizar_id_croqui_sessao(id_croqui)
        self._sessoes_por_janela[chave_destino] = sessao
        self._janela_por_session_id[sessao.session_id] = chave_destino
        return sessao

    def criar_gerador_resumo_pr(
        self,
        *,
        caminho_db_atual: Path,
        caminho_db_base: Path | None,
        arquivos_modificados: Sequence[str],
        titulo_padrao: str,
        historico_comandos: Sequence[str] = (),
        parent: QObject | None = None,
    ) -> WorkerGeracaoResumoPr:
        """Instancia um worker assíncrono para gerar título e descrição de PR sob demanda."""
        return WorkerGeracaoResumoPr(
            gerenciador=self,
            caminho_db_atual=caminho_db_atual,
            caminho_db_base=caminho_db_base,
            arquivos_modificados=arquivos_modificados,
            titulo_padrao=titulo_padrao,
            historico_comandos=historico_comandos,
            parent=parent,
        )

    def _liberar_sessao(self, sessao: SessaoChatJanela) -> None:
        if sessao.rastreador_ativo is not None:
            sessao.rastreador_ativo.encerrar()
            sessao.rastreador_ativo = None
        for msg in sessao.transcript:
            if msg.rastreador_turno is not None:
                msg.rastreador_turno.encerrar()
                msg.rastreador_turno = None
        sessao.pasta_isolada.limpar()

    def encerrar_sessao_janela(self, chave_janela: str) -> None:
        """Encerra a sessão da janela informada e limpa seu diretório temporário isolado."""
        for pedido in self._pedidos_pendentes:
            if pedido.chave_janela == chave_janela:
                pedido.cancelado = True
                pedido.pasta_isolada.limpar()
        sessao = self._sessoes_por_janela.pop(chave_janela, None)
        if sessao is None:
            return
        self._janela_por_session_id.pop(sessao.session_id, None)
        if sessao.em_andamento:
            self.cliente.cancelar_turno(session_id=sessao.session_id)
        self._liberar_sessao(sessao)

    def encerrar(self) -> None:
        """Encerra todas as sessões, limpa pastas temporárias isoladas e para o cliente ACP."""
        if self._encerrado:
            return
        self._encerrado = True
        self._conectado = False
        for thread in self._threads_aquecimento:
            thread.blockSignals(True)
            thread.wait(2000)
            thread.comando_resolvido.disconnect(self._ao_comando_aquecimento_resolvido)
        self._threads_aquecimento.clear()
        for worker in list(self._workers_resumo_pr):
            worker.cancelar()
        self.cliente.blockSignals(True)
        self.cliente.conectado.disconnect(self._ao_conectado)
        self.cliente.desconectado.disconnect(self._ao_desconectado)
        self.cliente.sessao_criada.disconnect(self._ao_sessao_criada)
        self.cliente.texto_recebido.disconnect(self._ao_texto_recebido)
        self.cliente.pensamento_recebido.disconnect(self._ao_pensamento_recebido)
        self.cliente.ferramenta_atualizada.disconnect(self._ao_ferramenta_atualizada)
        self.cliente.confirmacao_requerida.disconnect(self._ao_confirmacao_requerida)
        self.cliente.uso_contexto_atualizado.disconnect(self._ao_uso_contexto)
        self.cliente.turno_concluido.disconnect(self._ao_turno_concluido)
        self.cliente.autenticacao_necessaria.disconnect(self._ao_autenticacao_necessaria)
        self.cliente.autenticacao_concluida.disconnect(self._ao_autenticacao_concluida)
        self.cliente.erro_ocorrido.disconnect(self._ao_erro_cliente)
        for chave in list(self._sessoes_por_janela):
            self.encerrar_sessao_janela(chave)
        if self._sessao_handoff is not None:
            self._liberar_sessao(self._sessao_handoff)
            self._sessao_handoff = None
        for pedido in self._pedidos_pendentes:
            pedido.pasta_isolada.limpar()
        self._pedidos_pendentes.clear()
        self._consumidores_descartaveis.clear()
        self.cliente.encerrar()

    # -- Slots de tradução ClienteAcp -> sinais roteados por chave_janela --

    @Slot(object)
    def _ao_conectado(self, estado: EstadoConexaoAcp) -> None:
        self._conectado = True
        self.estado_conexao_alterado.emit(True, estado.nome_agente)

    @Slot(str)
    def _ao_desconectado(self, _motivo: str = "") -> None:
        self._conectado = False
        self.estado_conexao_alterado.emit(False, "")

    @Slot(str, list)
    def _ao_sessao_criada(self, session_id: str, modelos: list[ModeloDisponivelAcp]) -> None:
        if not self._pedidos_pendentes:
            return
        pedido = self._pedidos_pendentes.pop(0)
        if pedido.cancelado:
            pedido.pasta_isolada.limpar()
            return
        if pedido.callback_descartavel is not None:
            pedido.callback_descartavel(session_id)
            return

        sessao = SessaoChatJanela(
            chave_janela=pedido.chave_janela,
            session_id=session_id,
            id_croqui=pedido.id_croqui,
            nome_croqui=pedido.nome_croqui,
            porta_mcp=int(pedido.porta_mcp or 0),
            pasta_isolada=pedido.pasta_isolada,
            politica=pedido.politica,
            historico=pedido.historico,
            modelos_disponiveis=list(modelos),
        )
        self._sessoes_por_janela[pedido.chave_janela] = sessao
        self._janela_por_session_id[session_id] = pedido.chave_janela
        self.sessao_pronta.emit(pedido.chave_janela, session_id, list(modelos))

    def _emitir_para_janela(self, session_id: str, sinal: Any, *args: Any) -> None:
        chave = self._janela_por_session_id.get(session_id)
        if chave is not None:
            sinal.emit(chave, *args)

    @Slot(str, str)
    def _ao_texto_recebido(self, session_id: str, pedaco: str) -> None:
        consumidor = self._consumidores_descartaveis.get(session_id)
        if consumidor is not None:
            consumidor[0](pedaco)
            return
        chave = self._janela_por_session_id.get(session_id)
        if chave is not None:
            self._sessoes_por_janela[chave].buffer_resposta_atual.append(pedaco)
            self.texto_recebido.emit(chave, pedaco)
        elif self._sessao_handoff is not None and self._sessao_handoff.session_id == session_id:
            self._sessao_handoff.buffer_resposta_atual.append(pedaco)

    @Slot(str, str)
    def _ao_pensamento_recebido(self, session_id: str, pedaco: str) -> None:
        self._emitir_para_janela(session_id, self.pensamento_recebido, pedaco)

    @Slot(str, object)
    def _ao_ferramenta_atualizada(self, session_id: str, evento: Any) -> None:
        self._emitir_para_janela(session_id, self.ferramenta_atualizada, evento)

    @Slot(str, object)
    def _ao_confirmacao_requerida(self, session_id: str, pedido: Any) -> None:
        self._emitir_para_janela(session_id, self.confirmacao_requerida, pedido)

    @Slot(str, int, int)
    def _ao_uso_contexto(self, session_id: str, usados: int, limite: int) -> None:
        self._emitir_para_janela(session_id, self.uso_contexto_atualizado, usados, limite)

    def _finalizar_turno_sessao(
        self, sessao: SessaoChatJanela, razao: str
    ) -> RastreadorTurnoHistorico | None:
        sessao.em_andamento = False
        rastreador = sessao.rastreador_ativo
        sessao.rastreador_ativo = None
        texto_final = "".join(sessao.buffer_resposta_atual)
        sessao.buffer_resposta_atual.clear()
        sessao.transcript.append(
            MensagemTranscriptAcp(
                papel="assistente",
                conteudo=texto_final,
                cancelado=(razao == "cancelled" or sessao.cancelado_turno_atual),
                rastreador_turno=rastreador,
            )
        )
        return rastreador

    @Slot(str, str)
    def _ao_turno_concluido(self, session_id: str, razao: str) -> None:
        consumidor = self._consumidores_descartaveis.get(session_id)
        if consumidor is not None:
            consumidor[1](razao)
            return
        chave = self._janela_por_session_id.get(session_id)
        if chave is None:
            if self._sessao_handoff is not None and self._sessao_handoff.session_id == session_id:
                self._finalizar_turno_sessao(self._sessao_handoff, razao)
            return
        sessao = self._sessoes_por_janela[chave]
        rastreador = self._finalizar_turno_sessao(sessao, razao)
        self.turno_concluido.emit(chave, razao, rastreador)

    @Slot(list)
    def _ao_autenticacao_necessaria(self, metodos: list[Any]) -> None:
        if self._pedidos_pendentes:
            pedido = self._pedidos_pendentes.pop(0)
            pedido.pasta_isolada.limpar()
        self.autenticacao_necessaria.emit(metodos)

    @Slot()
    def _ao_autenticacao_concluida(self) -> None:
        self.autenticacao_concluida.emit()

    def _interromper_turno_em_erro(self, sessao: SessaoChatJanela) -> None:
        sessao.em_andamento = False
        if sessao.rastreador_ativo is not None:
            sessao.rastreador_ativo.encerrar()
            sessao.rastreador_ativo = None

    @Slot(str, str, str)
    def _ao_erro_cliente(self, categoria: str, mensagem: str, session_id: str) -> None:
        if categoria == "sessao" and self._pedidos_pendentes:
            pedido = self._pedidos_pendentes.pop(0)
            pedido.pasta_isolada.limpar()
            if pedido.callback_erro_descartavel is not None:
                pedido.callback_erro_descartavel(mensagem)
                return
            self.erro_ocorrido.emit(pedido.chave_janela, categoria, mensagem)
            return
        if session_id:
            consumidor = self._consumidores_descartaveis.pop(session_id, None)
            if consumidor is not None:
                consumidor[2](mensagem)
                return
            chave = self._janela_por_session_id.get(session_id)
            if chave is not None:
                self._interromper_turno_em_erro(self._sessoes_por_janela[chave])
                self.erro_ocorrido.emit(chave, categoria, mensagem)
                return
        for sid, (_, _, cb_err) in list(self._consumidores_descartaveis.items()):
            self._consumidores_descartaveis.pop(sid, None)
            cb_err(mensagem)
        for sessao in self._sessoes_por_janela.values():
            self._interromper_turno_em_erro(sessao)
        self.erro_ocorrido.emit("", categoria, mensagem)
