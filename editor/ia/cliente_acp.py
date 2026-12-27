# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Cliente ACP assíncrono em thread dedicada integrado ao Qt e ao ServidorMCP local."""

from __future__ import annotations

import asyncio
import base64
import mimetypes
import sys
import threading
import uuid
import weakref
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

import acp
from acp.schema import (
    AgentMessageChunk,
    AgentThoughtChunk,
    AllowedOutcome,
    ClientCapabilities,
    DeniedOutcome,
    EnvVariable,
    FileSystemCapabilities,
    HttpMcpServer,
    ImageContentBlock,
    Implementation,
    McpServerStdio,
    PermissionOption,
    RequestPermissionResponse,
    ResourceContentBlock,
    SystemPrompt,
    TextContentBlock,
    ToolCallProgress,
    ToolCallStart,
    ToolCallUpdate,
    UsageUpdate,
)
from PySide6.QtCore import QObject, QThread, Signal

from editor.core.telemetria import reportar_erro_acp
from editor.core.version import VERSION
from editor.ia.catalogo_acp import ComandoAgenteResolvido
from editor.ia.politica_permissoes_acp import (
    NOME_SERVIDOR_MCP_EDITOR,
    DecisaoPermissaoAcp,
    PoliticaPermissoesAcp,
    selecionar_opcao_permissao,
)

_EXTENSOES_IMAGEM: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif"})


@dataclass(frozen=True)
class MetodoAuthAcp:
    """Método de autenticação anunciado pelo agente ACP."""

    id: str
    nome: str
    descricao: str = ""


@dataclass(frozen=True)
class ModeloDisponivelAcp:
    """Modelo de IA selecionável anunciado pelo agente ACP."""

    id: str
    nome: str
    config_id: str = ""


@dataclass(frozen=True)
class EstadoConexaoAcp:
    """Metadados negociados durante o handshake `initialize` do agente ACP."""

    agente_id: str
    nome_agente: str
    versao: str
    suporta_mcp_http: bool
    suporta_imagem: bool
    suporta_system_prompt_acp: bool = False
    suporta_system_prompt_antigravity: bool = False
    metodos_auth: list[MetodoAuthAcp] = field(default_factory=list)


@dataclass(frozen=True)
class CanalConexaoAcp:
    """Canal retornado por uma fábrica de conexão ACP com monitoramento do processo filho."""

    conexao: Any
    aguardar_termino: Callable[[], Awaitable[int | None]]


@dataclass(frozen=True)
class EventoFerramentaAcp:
    """Atualização de estado de uma chamada de ferramenta reportada pelo agente."""

    call_id: str
    nome: str
    titulo: str
    status: str


@dataclass(frozen=True)
class PedidoConfirmacaoAcp:
    """Pedido explícito de confirmação enviado à UI para ações externas irreversíveis."""

    id_pedido: str
    ferramenta: str
    titulo: str
    motivo: str
    argumentos: dict[str, Any] = field(default_factory=dict)


class ConexaoAcpProtocolo(Protocol):
    """Subconjunto tipado de operações usadas sobre a conexão ACP."""

    async def initialize(
        self,
        protocol_version: int,
        client_capabilities: Any = None,
        client_info: Any = None,
        **kwargs: Any,
    ) -> Any:
        """Executa o handshake inicial `initialize` do protocolo ACP."""
        ...

    async def authenticate(self, method_id: str, **kwargs: Any) -> Any:
        """Autentica o cliente usando um método anunciado pelo agente."""
        ...

    async def new_session(
        self,
        cwd: str,
        additional_directories: list[str] | None = None,
        mcp_servers: Sequence[Any] | None = None,
        system_prompt: Any = None,
        config_options: Any = None,
        **kwargs: Any,
    ) -> Any:
        """Cria uma nova sessão ACP isolada no diretório de trabalho informado."""
        ...

    async def prompt(self, session_id: str, prompt: Sequence[Any], **kwargs: Any) -> Any:
        """Envia um turno de conversa multimodal (`session/prompt`)."""
        ...

    async def cancel(self, session_id: str, **kwargs: Any) -> Any:
        """Solicita cancelamento cooperativo do turno ativo (`session/cancel`)."""
        ...

    async def set_config_option(
        self, config_id: str, session_id: str, value: str | bool, **kwargs: Any
    ) -> Any:
        """Altera uma opção de configuração da sessão (ex.: modelo ativo)."""
        ...

    async def ext_method(self, method: str, params: dict[str, Any]) -> Any:
        """Invoca um método de extensão JSON-RPC do agente ACP."""
        ...

    async def close(self) -> Any:
        """Encerra a conexão ACP subjacente."""
        ...


FabricaConexaoAcp = Callable[
    ...,
    AbstractAsyncContextManager[Any],
]


_LIMITE_BUFFER_STDIO_ACP = 50 * 1024 * 1024


def _montar_kwargs_subprocesso_acp(
    transport_kwargs: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Filtra e prepara argumentos seguros para `asyncio.create_subprocess_exec`."""
    extras = dict(transport_kwargs or {})
    kwargs_exec: dict[str, Any] = {
        "stdin": asyncio.subprocess.PIPE,
        "stdout": asyncio.subprocess.PIPE,
        "stderr": asyncio.subprocess.DEVNULL,
        "limit": int(extras.pop("limit", _LIMITE_BUFFER_STDIO_ACP)),
    }
    for chave in ("creationflags", "env", "cwd"):
        if chave in extras and extras[chave] is not None:
            kwargs_exec[chave] = extras[chave]
    return kwargs_exec


async def _encerrar_subprocesso_acp(
    processo: asyncio.subprocess.Process,
    stdin: asyncio.StreamWriter,
    *,
    timeout_encerramento: float,
) -> None:
    """Encerra cooperativamente o subprocesso ACP (fecha stdin -> aguarda -> kill)."""
    stdin.close()
    try:
        await asyncio.wait_for(processo.wait(), timeout=timeout_encerramento)
    except TimeoutError:
        processo.kill()
        await processo.wait()


@asynccontextmanager
async def fabrica_conexao_acp_sdk(
    cliente: Any,
    comando: str,
    args: Sequence[str],
    *,
    transport_kwargs: Mapping[str, Any] | None = None,
    timeout_encerramento: float = 2.0,
) -> AsyncIterator[CanalConexaoAcp]:
    """
    Fábrica de produção baseada em `asyncio.create_subprocess_exec` + `acp.connect_to_agent`.
    Suporta `creationflags=CREATE_NO_WINDOW` no Windows sem quebrar o `spawn_stdio_transport`
    do SDK e descarta `stderr` bruto do agente externo por privacidade e prevenção de deadlock.
    """
    kwargs_exec = _montar_kwargs_subprocesso_acp(transport_kwargs)
    processo = await asyncio.create_subprocess_exec(comando, *args, **kwargs_exec)
    assert processo.stdin is not None and processo.stdout is not None
    conexao = acp.connect_to_agent(cliente, processo.stdin, processo.stdout)
    try:
        yield CanalConexaoAcp(conexao=conexao, aguardar_termino=processo.wait)
    finally:
        await conexao.close()
        await _encerrar_subprocesso_acp(
            processo,
            processo.stdin,
            timeout_encerramento=timeout_encerramento,
        )


def montar_mcp_servers_sessao(
    *,
    porta_mcp: int,
    suporta_mcp_http: bool,
    diretorio_dados: Path | None = None,
    congelado: bool | None = None,
    executavel_atual: str | None = None,
) -> list[HttpMcpServer | McpServerStdio]:
    """
    Constrói a configuração `mcpServers` injetada em `session/new`:
    - Usa HTTP direto (`http://127.0.0.1:<porta>/mcp`) quando `suporta_mcp_http=True`;
    - Usa ponte `stdio` (`--mcp-bridge`) com `ARESTA_MCP_PORTA` (e `ARESTA_DIRETORIO_DADOS`) caso contrário.
    """
    if suporta_mcp_http:
        return [
            HttpMcpServer(
                type="http",
                name=NOME_SERVIDOR_MCP_EDITOR,
                url=f"http://127.0.0.1:{porta_mcp}/mcp",
                headers=[],
            )
        ]

    eh_congelado = bool(getattr(sys, "frozen", False)) if congelado is None else bool(congelado)
    executavel = executavel_atual or sys.executable
    args_bridge = ["--mcp-bridge"] if eh_congelado else ["-m", "editor.main", "--mcp-bridge"]
    variaveis = [EnvVariable(name="ARESTA_MCP_PORTA", value=str(porta_mcp))]
    if diretorio_dados is not None:
        variaveis.append(EnvVariable(name="ARESTA_DIRETORIO_DADOS", value=str(diretorio_dados)))
    return [
        McpServerStdio(
            name=NOME_SERVIDOR_MCP_EDITOR,
            command=executavel,
            args=args_bridge,
            env=variaveis,
        )
    ]


def montar_blocos_prompt(
    texto: str,
    *,
    anexos: Sequence[Path] = (),
    suporta_imagem: bool = True,
) -> list[TextContentBlock | ImageContentBlock | ResourceContentBlock]:
    """Constrói os blocos multimodais (`text`, `image`, `resource_link`) para `session/prompt`."""
    blocos: list[TextContentBlock | ImageContentBlock | ResourceContentBlock] = []
    linhas_anexos: list[str] = []

    for anexo in anexos:
        caminho = Path(anexo)
        mime, _ = mimetypes.guess_type(caminho.name)
        mime_efetivo = mime or "application/octet-stream"
        linhas_anexos.append(f"- Arquivo anexado disponível em `{caminho}` ({mime_efetivo})")
        if suporta_imagem and caminho.suffix.lower() in _EXTENSOES_IMAGEM:
            dados_b64 = base64.b64encode(caminho.read_bytes()).decode("ascii")
            blocos.append(
                ImageContentBlock(
                    type="image",
                    data=dados_b64,
                    mime_type=mime_efetivo,
                    uri=caminho.as_uri(),
                )
            )
        else:
            blocos.append(
                ResourceContentBlock(
                    type="resource_link",
                    name=caminho.name,
                    uri=caminho.as_uri(),
                    mime_type=mime_efetivo,
                )
            )

    texto_final = texto.strip()
    if linhas_anexos:
        bloco_info = "\n".join(linhas_anexos)
        texto_final = f"{texto_final}\n\n{bloco_info}" if texto_final else bloco_info

    blocos.insert(0, TextContentBlock(type="text", text=texto_final))
    return blocos


def _extrair_modelos_sessao(resp: Any) -> list[ModeloDisponivelAcp]:
    modelos = [
        ModeloDisponivelAcp(
            id=str(opt.value),
            nome=str(opt.name or opt.value),
            config_id=str(cfg.id),
        )
        for cfg in (getattr(resp, "config_options", None) or [])
        if getattr(cfg, "category", None) == "model" or getattr(cfg, "id", "") == "model"
        for opt in (getattr(cfg, "options", None) or [])
        if str(getattr(opt, "value", "")).strip()
    ]
    if modelos:
        return modelos

    meta = getattr(resp, "field_meta", None)
    bloco_modelos = meta.get("models") if isinstance(meta, dict) else None
    if isinstance(bloco_modelos, dict):
        return [
            ModeloDisponivelAcp(
                id=str(item["modelId"]),
                nome=str(item.get("name") or item["modelId"]),
                config_id="",
            )
            for item in (bloco_modelos.get("availableModels") or [])
            if isinstance(item, dict) and item.get("modelId")
        ]
    return []


def _eh_erro_autenticacao(exc: BaseException) -> bool:
    if isinstance(exc, PermissionError):
        return True
    texto = str(exc).lower()
    return any(
        termo in texto
        for termo in ("auth", "autentica", "login", "unauthorized", "unauthenticated", "401")
    )


class _AdaptadorClienteSdk:
    """Ponte entre callbacks assíncronos do protocolo ACP e o `ClienteAcp` Qt."""

    def __init__(self, dono: ClienteAcp) -> None:
        self._dono_ref = weakref.ref(dono)

    async def request_permission(
        self,
        session_id: str,
        tool_call: ToolCallUpdate,
        options: list[PermissionOption],
        **kwargs: Any,
    ) -> RequestPermissionResponse:
        _ = kwargs
        dono = self._dono_ref()
        assert dono is not None
        return await dono._tratar_request_permission(session_id, tool_call, options)

    async def session_update(
        self,
        session_id: str,
        update: Any,
        **kwargs: Any,
    ) -> None:
        _ = kwargs
        dono = self._dono_ref()
        assert dono is not None
        dono._tratar_session_update(session_id, update)


class ThreadEventLoopAcp(QThread):
    """Thread Qt dedicada ao event loop `asyncio` do `ClienteAcp` (sem `QAdoptedThread`)."""

    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        evento_pronto: threading.Event,
    ) -> None:
        super().__init__()
        self.setObjectName("aresta-cliente-acp")
        self._loop = loop
        self._evento_pronto = evento_pronto

    def run(self) -> None:
        """Propaga o hook global de rastreamento (quando ativo) e executa o event loop."""
        # `QThread` nasce em C++ (sem `threading.Thread._bootstrap_inner`), então propagamos
        # o hook global de rastreamento (depuradores/cobertura) antes de entrar no event loop.
        sys.settrace(sys.gettrace() or threading.gettrace())
        self._executar_event_loop()

    def _executar_event_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        try:
            self._evento_pronto.set()
            self._loop.run_forever()
        finally:
            self._loop.close()
            asyncio.set_event_loop(None)


class ClienteAcp(QObject):
    """
    Cliente ACP assíncrono rodando em thread de fundo dedicada com event loop `asyncio`
    próprio, expondo sinais Qt seguros para a UI (`< 8 ms` na thread principal).
    """

    conectado = Signal(object)
    autenticacao_necessaria = Signal(list)
    autenticacao_concluida = Signal()
    sessao_criada = Signal(str, list)
    texto_recebido = Signal(str, str)
    pensamento_recebido = Signal(str, str)
    ferramenta_atualizada = Signal(str, object)
    uso_contexto_atualizado = Signal(str, int, int)
    confirmacao_requerida = Signal(str, object)
    turno_concluido = Signal(str, str)
    erro_ocorrido = Signal(str, str, str)
    desconectado = Signal(str)

    def __init__(
        self,
        *,
        fabrica_conexao: FabricaConexaoAcp | None = None,
        diretorio_dados: Path | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._fabrica_conexao: FabricaConexaoAcp = (
            fabrica_conexao if fabrica_conexao is not None else fabrica_conexao_acp_sdk
        )
        self._diretorio_dados: Path | None = diretorio_dados
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: ThreadEventLoopAcp | None = None
        self._evento_loop_pronto = threading.Event()
        self._lock = threading.Lock()

        self._conexao: ConexaoAcpProtocolo | None = None
        self._tarefa_conexao: asyncio.Task[None] | None = None
        self._evento_encerrar: asyncio.Event | None = None
        self._estado_conexao: EstadoConexaoAcp | None = None

        self._politicas_por_sessao: dict[str, PoliticaPermissoesAcp] = {}
        self._modelos_por_sessao: dict[str, dict[str, str]] = {}
        self._instrucoes_pendentes_por_sessao: dict[str, str] = {}
        self._cache_tool_calls: dict[tuple[str, str], tuple[str, str]] = {}
        self._confirmacoes_pendentes: dict[str, asyncio.Future[bool]] = {}
        self._adaptador = _AdaptadorClienteSdk(self)

    @property
    def esta_conectado(self) -> bool:
        """Indica se há conexão ACP inicializada e pronta para criar sessões."""
        return self._conexao is not None and self._estado_conexao is not None

    @property
    def estado_conexao(self) -> EstadoConexaoAcp | None:
        """Retorna os metadados negociados no handshake `initialize`, se conectado."""
        return self._estado_conexao

    def _garantir_thread_loop(self) -> asyncio.AbstractEventLoop:
        with self._lock:
            if self._loop is not None and self._thread is not None and self._thread.isRunning():
                return self._loop
            self._evento_loop_pronto.clear()
            loop = asyncio.new_event_loop()
            self._loop = loop
            self._thread = ThreadEventLoopAcp(loop, self._evento_loop_pronto)
            self._thread.start()
        self._evento_loop_pronto.wait(timeout=5.0)
        return loop

    def iniciar_conexao(self, comando: ComandoAgenteResolvido) -> None:
        """Inicia o subprocesso ACP e realiza o handshake `initialize` em segundo plano."""
        loop = self._garantir_thread_loop()
        loop.call_soon_threadsafe(self._agendar_conexao, comando)

    def _agendar_conexao(self, comando: ComandoAgenteResolvido) -> None:
        tarefa_anterior = self._tarefa_conexao
        if self._evento_encerrar is not None:
            self._evento_encerrar.set()
        novo_evento = asyncio.Event()
        self._evento_encerrar = novo_evento
        self._tarefa_conexao = asyncio.create_task(
            self._ciclo_conexao(comando, novo_evento, tarefa_anterior=tarefa_anterior)
        )

    async def _ciclo_conexao(
        self,
        comando: ComandoAgenteResolvido,
        evento_encerrar: asyncio.Event,
        *,
        tarefa_anterior: asyncio.Task[None] | None = None,
    ) -> None:
        if tarefa_anterior is not None:
            await asyncio.gather(tarefa_anterior, return_exceptions=True)
        motivo_desconexao = "encerrado"
        try:
            async with self._fabrica_conexao(
                self._adaptador,
                comando.comando,
                comando.args,
                transport_kwargs=comando.transport_kwargs,
            ) as canal:
                conn = canal.conexao
                resp = await conn.initialize(
                    protocol_version=1,
                    client_capabilities=ClientCapabilities(
                        fs=FileSystemCapabilities(read_text_file=False, write_text_file=False),
                        terminal=False,
                    ),
                    client_info=Implementation(name="editor-aresta", version=VERSION),
                )
                caps = getattr(resp, "agent_capabilities", None)
                mcp_caps = getattr(caps, "mcp_capabilities", None)
                prompt_caps = getattr(caps, "prompt_capabilities", None)
                session_caps = getattr(caps, "session_capabilities", None)
                suporta_sys_acp = getattr(session_caps, "system_prompt", None) is not None
                meta = getattr(caps, "field_meta", None) or {}
                meta_agy = meta.get("antigravity") if isinstance(meta, dict) else None
                sys_prompt_cfg = (
                    meta_agy.get("systemPrompt") if isinstance(meta_agy, dict) else None
                )
                suporta_sys_antigravity = bool(
                    isinstance(sys_prompt_cfg, dict) and sys_prompt_cfg.get("append")
                )
                metodos_auth = [
                    MetodoAuthAcp(
                        id=str(getattr(m, "id", "")),
                        nome=str(getattr(m, "name", "")),
                        descricao=str(getattr(m, "description", "") or ""),
                    )
                    for m in (getattr(resp, "auth_methods", None) or [])
                ]
                info_agente = getattr(resp, "agent_info", None)
                estado = EstadoConexaoAcp(
                    agente_id=comando.agente_id,
                    nome_agente=str(getattr(info_agente, "name", "") or comando.nome_exibicao),
                    versao=str(getattr(info_agente, "version", "") or ""),
                    suporta_mcp_http=bool(getattr(mcp_caps, "http", False)),
                    suporta_imagem=bool(getattr(prompt_caps, "image", False)),
                    suporta_system_prompt_acp=suporta_sys_acp,
                    suporta_system_prompt_antigravity=suporta_sys_antigravity,
                    metodos_auth=metodos_auth,
                )
                self._conexao = conn
                self._estado_conexao = estado
                self.conectado.emit(estado)

                tarefa_encerrar = asyncio.create_task(evento_encerrar.wait())
                tarefa_proc = asyncio.create_task(canal.aguardar_termino())
                concluidas, pendentes = await asyncio.wait(
                    {tarefa_encerrar, tarefa_proc},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for pendente in pendentes:
                    pendente.cancel()
                await asyncio.gather(*pendentes, return_exceptions=True)

                if tarefa_proc in concluidas and not evento_encerrar.is_set():
                    codigo_saida = tarefa_proc.result()
                    motivo_desconexao = f"crash:{codigo_saida}"
                    reportar_erro_acp(
                        RuntimeError(
                            f"Subprocesso ACP '{estado.nome_agente}' encerrou inesperadamente "
                            f"(código {codigo_saida})."
                        ),
                        etapa="acp.processo",
                        agente_id=comando.agente_id,
                        codigo_saida=codigo_saida,
                        categoria_falha="crash",
                    )
                    self.erro_ocorrido.emit(
                        "processo",
                        f"O agente '{estado.nome_agente}' encerrou inesperadamente "
                        f"(código {codigo_saida}).",
                        "",
                    )
        except Exception as exc:
            reportar_erro_acp(
                exc,
                etapa="acp.handshake",
                agente_id=comando.agente_id,
                categoria_falha="handshake",
            )
            self.erro_ocorrido.emit(
                "handshake",
                f"Não foi possível conectar ao agente '{comando.nome_exibicao}': {type(exc).__name__}.",
                "",
            )
        finally:
            self._cancelar_confirmacoes_pendentes()
            self._instrucoes_pendentes_por_sessao.clear()
            self._cache_tool_calls.clear()
            self._conexao = None
            self._estado_conexao = None
            self.desconectado.emit(motivo_desconexao)

    def criar_sessao(
        self,
        *,
        cwd: Path,
        porta_mcp: int | None,
        politica: PoliticaPermissoesAcp,
        instrucoes_sistema: str = "",
    ) -> None:
        """Solicita criação de uma nova sessão ACP (com ou sem `ServidorMCP` local)."""
        loop = self._loop
        if loop is None or not self.esta_conectado:
            self.erro_ocorrido.emit("conexao", "Agente ACP não está conectado.", "")
            return
        asyncio.run_coroutine_threadsafe(
            self._coro_criar_sessao(
                cwd=cwd,
                porta_mcp=porta_mcp,
                politica=politica,
                instrucoes_sistema=instrucoes_sistema,
            ),
            loop,
        )

    async def _coro_criar_sessao(
        self,
        *,
        cwd: Path,
        porta_mcp: int | None,
        politica: PoliticaPermissoesAcp,
        instrucoes_sistema: str,
    ) -> None:
        conn = self._conexao
        estado = self._estado_conexao
        assert conn is not None and estado is not None
        servidores = (
            montar_mcp_servers_sessao(
                porta_mcp=porta_mcp,
                suporta_mcp_http=estado.suporta_mcp_http,
                diretorio_dados=self._diretorio_dados,
            )
            if porta_mcp is not None
            else []
        )
        instrucoes_limpas = instrucoes_sistema.strip()
        sys_prompt: SystemPrompt | None = None
        meta_sessao: dict[str, Any] = {}
        instrucoes_primeiro_prompt = ""
        if instrucoes_limpas:
            if estado.suporta_system_prompt_acp:
                sys_prompt = SystemPrompt(
                    mode="append",
                    content=[TextContentBlock(type="text", text=instrucoes_limpas)],
                )
            elif estado.suporta_system_prompt_antigravity:
                meta_sessao["antigravity"] = {"systemPrompt": {"append": instrucoes_limpas}}
            else:
                instrucoes_primeiro_prompt = instrucoes_limpas
        try:
            resp = await conn.new_session(
                cwd=str(cwd),
                mcp_servers=servidores,
                system_prompt=sys_prompt,
                **meta_sessao,
            )
        except Exception as exc:
            if _eh_erro_autenticacao(exc):
                self.autenticacao_necessaria.emit(list(estado.metodos_auth))
                return
            reportar_erro_acp(
                exc,
                etapa="acp.new_session",
                agente_id=estado.agente_id,
                categoria_falha="protocolo",
            )
            self.erro_ocorrido.emit(
                "sessao",
                f"Falha ao criar sessão com '{estado.nome_agente}': {type(exc).__name__}.",
                "",
            )
            return

        session_id = str(resp.session_id)
        modelos = _extrair_modelos_sessao(resp)
        self._politicas_por_sessao[session_id] = politica
        self._modelos_por_sessao[session_id] = {m.id: m.config_id for m in modelos}
        if instrucoes_primeiro_prompt:
            self._instrucoes_pendentes_por_sessao[session_id] = instrucoes_primeiro_prompt
        self.sessao_criada.emit(session_id, modelos)

    def autenticar(self, method_id: str) -> None:
        """Executa o fluxo oficial `authenticate` do agente ACP em segundo plano."""
        loop = self._loop
        if loop is None or not self.esta_conectado:
            return
        asyncio.run_coroutine_threadsafe(self._coro_autenticar(method_id), loop)

    async def _coro_autenticar(self, method_id: str) -> None:
        conn = self._conexao
        estado = self._estado_conexao
        assert conn is not None and estado is not None
        try:
            await conn.authenticate(method_id=method_id)
            self.autenticacao_concluida.emit()
        except Exception as exc:
            reportar_erro_acp(
                exc,
                etapa="acp.authenticate",
                agente_id=estado.agente_id,
                categoria_falha="autenticacao",
            )
            self.erro_ocorrido.emit(
                "autenticacao",
                f"Não foi possível autenticar no agente '{estado.nome_agente}'.",
                "",
            )

    def enviar_prompt(
        self,
        *,
        session_id: str,
        texto: str,
        anexos: Sequence[Path] = (),
    ) -> None:
        """Envia um turno multimodal (`session/prompt`) em segundo plano."""
        loop = self._loop
        if loop is None or not self.esta_conectado:
            self.erro_ocorrido.emit("conexao", "Agente ACP não está conectado.", session_id)
            return
        asyncio.run_coroutine_threadsafe(
            self._coro_enviar_prompt(session_id=session_id, texto=texto, anexos=list(anexos)),
            loop,
        )

    async def _coro_enviar_prompt(self, *, session_id: str, texto: str, anexos: list[Path]) -> None:
        conn = self._conexao
        estado = self._estado_conexao
        assert conn is not None and estado is not None
        blocos = montar_blocos_prompt(
            texto,
            anexos=anexos,
            suporta_imagem=estado.suporta_imagem,
        )
        instrucoes_iniciais = self._instrucoes_pendentes_por_sessao.get(session_id, "")
        if instrucoes_iniciais:
            blocos.insert(0, TextContentBlock(type="text", text=instrucoes_iniciais))
        try:
            resp = await conn.prompt(session_id=session_id, prompt=blocos)
            self._instrucoes_pendentes_por_sessao.pop(session_id, None)
            self.turno_concluido.emit(session_id, str(getattr(resp, "stop_reason", "end_turn")))
        except Exception as exc:
            if _eh_erro_autenticacao(exc):
                self.autenticacao_necessaria.emit(list(estado.metodos_auth))
                return
            reportar_erro_acp(
                exc,
                etapa="acp.prompt",
                agente_id=estado.agente_id,
                categoria_falha="protocolo",
            )
            self.erro_ocorrido.emit(
                "prompt",
                f"Erro durante a execução da conversa com '{estado.nome_agente}'.",
                session_id,
            )

    def cancelar_turno(self, *, session_id: str) -> None:
        """Envia notificação cooperativa `session/cancel` e libera confirmações pendentes."""
        loop = self._loop
        if loop is None or not self.esta_conectado:
            return
        asyncio.run_coroutine_threadsafe(self._coro_cancelar(session_id), loop)

    async def _coro_cancelar(self, session_id: str) -> None:
        self._cancelar_confirmacoes_pendentes()
        conn = self._conexao
        assert conn is not None
        await conn.cancel(session_id=session_id)

    def selecionar_modelo(self, *, session_id: str, model_id: str) -> None:
        """Altera o modelo ativo da sessão usando `set_config_option` ou `session/set_model`."""
        loop = self._loop
        if loop is None or not self.esta_conectado:
            return
        asyncio.run_coroutine_threadsafe(self._coro_selecionar_modelo(session_id, model_id), loop)

    async def _coro_selecionar_modelo(self, session_id: str, model_id: str) -> None:
        conn = self._conexao
        assert conn is not None
        cfg_id = self._modelos_por_sessao.get(session_id, {}).get(model_id, "")
        if cfg_id:
            await conn.set_config_option(config_id=cfg_id, session_id=session_id, value=model_id)
        else:
            await conn.ext_method(
                "session/set_model",
                {"sessionId": session_id, "modelId": model_id},
            )

    def responder_confirmacao(self, id_pedido: str, *, aprovado: bool) -> None:
        """Resolve a confirmação pendente solicitada à UI para ação irreversível."""
        loop = self._loop
        if loop is None:
            return

        def _resolver() -> None:
            futuro = self._confirmacoes_pendentes.pop(id_pedido, None)
            if futuro is not None:
                futuro.set_result(bool(aprovado))

        loop.call_soon_threadsafe(_resolver)

    def _cancelar_confirmacoes_pendentes(self) -> None:
        for futuro in list(self._confirmacoes_pendentes.values()):
            futuro.set_result(False)
        self._confirmacoes_pendentes.clear()

    async def _tratar_request_permission(
        self,
        session_id: str,
        tool_call: ToolCallUpdate,
        options: list[PermissionOption],
    ) -> RequestPermissionResponse:
        politica = self._politicas_por_sessao.get(session_id, PoliticaPermissoesAcp())
        call_id = str(getattr(tool_call, "tool_call_id", "") or "")
        nome_cache, titulo_cache = self._cache_tool_calls.get((session_id, call_id), ("", ""))
        nome_ferramenta = str(getattr(tool_call, "name", "") or nome_cache)
        titulo = str(getattr(tool_call, "title", "") or titulo_cache or nome_ferramenta)
        raw_input = getattr(tool_call, "raw_input", None)
        metadados = getattr(tool_call, "field_meta", None)
        avaliacao = politica.avaliar(
            nome_ferramenta=nome_ferramenta,
            raw_input=raw_input if isinstance(raw_input, Mapping) else None,
            titulo=titulo,
            metadados=metadados if isinstance(metadados, Mapping) else None,
        )

        if avaliacao.decisao == DecisaoPermissaoAcp.PERMITIR:
            aprovado = True
        elif avaliacao.decisao == DecisaoPermissaoAcp.NEGAR:
            aprovado = False
        else:
            id_pedido = uuid.uuid4().hex[:10]
            loop_atual = asyncio.get_running_loop()
            futuro: asyncio.Future[bool] = loop_atual.create_future()
            self._confirmacoes_pendentes[id_pedido] = futuro
            args_dict = dict(raw_input) if isinstance(raw_input, Mapping) else {}
            self.confirmacao_requerida.emit(
                session_id,
                PedidoConfirmacaoAcp(
                    id_pedido=id_pedido,
                    ferramenta=avaliacao.ferramenta_resolvida,
                    titulo=titulo,
                    motivo=avaliacao.motivo,
                    argumentos=args_dict,
                ),
            )
            aprovado = await futuro

        option_id = selecionar_opcao_permissao(options, permitir=aprovado)
        if option_id is None:
            return RequestPermissionResponse(outcome=DeniedOutcome(outcome="cancelled"))
        return RequestPermissionResponse(
            outcome=AllowedOutcome(outcome="selected", option_id=option_id)
        )

    def _tratar_session_update(self, session_id: str, update: Any) -> None:
        if isinstance(update, AgentMessageChunk):
            self.texto_recebido.emit(session_id, str(getattr(update.content, "text", "")))
        elif isinstance(update, AgentThoughtChunk):
            self.pensamento_recebido.emit(session_id, str(getattr(update.content, "text", "")))
        elif isinstance(update, (ToolCallStart, ToolCallProgress)):
            call_id = str(update.tool_call_id)
            nome_ant, titulo_ant = self._cache_tool_calls.get((session_id, call_id), ("", ""))
            nome_atual = str(getattr(update, "name", "") or nome_ant)
            titulo_atual = str(getattr(update, "title", "") or titulo_ant or nome_atual)
            self._cache_tool_calls[(session_id, call_id)] = (nome_atual, titulo_atual)
            self.ferramenta_atualizada.emit(
                session_id,
                EventoFerramentaAcp(
                    call_id=call_id,
                    nome=nome_atual,
                    titulo=titulo_atual,
                    status=str(getattr(update, "status", "") or "in_progress"),
                ),
            )
        elif isinstance(update, UsageUpdate):
            self.uso_contexto_atualizado.emit(session_id, int(update.used), int(update.size))

    def encerrar(self) -> None:
        """Encerra cooperativamente o processo ACP e a `QThread` do event loop."""
        loop = self._loop
        thread = self._thread
        if loop is not None and thread is not None and thread.isRunning():

            def _parar() -> None:
                self._cancelar_confirmacoes_pendentes()
                assert self._evento_encerrar is not None
                self._evento_encerrar.set()

            loop.call_soon_threadsafe(_parar)
            fut = asyncio.run_coroutine_threadsafe(self._aguardar_tarefa_conexao(), loop)
            fut.result(timeout=3.0)
            loop.call_soon_threadsafe(loop.stop)
            thread.wait(3000)
        self._loop = None
        self._thread = None
        self._tarefa_conexao = None
        self._evento_encerrar = None
        self._conexao = None
        self._estado_conexao = None

    async def _aguardar_tarefa_conexao(self) -> None:
        assert self._tarefa_conexao is not None
        await asyncio.gather(self._tarefa_conexao, return_exceptions=True)
        atual = asyncio.current_task()
        restantes = [t for t in asyncio.all_tasks() if t is not atual and not t.done()]
        for tarefa in restantes:
            tarefa.cancel()
        if restantes:
            await asyncio.gather(*restantes, return_exceptions=True)
