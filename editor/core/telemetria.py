# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import contextlib
import logging
import os
import re
import sys
import threading
import traceback
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, Literal

from editor.core.classificador_erros import classificar_erro

sentry_sdk: Any
try:
    import sentry_sdk
except ImportError:
    sentry_sdk = None

DSN_PADRAO = "https://a632ff22a93532930ea95f849b4a796b@o4511980548849664.ingest.us.sentry.io/4511980560515072"

_PADRAO_TOKENS_SENSIVEIS = re.compile(
    r"(?:"
    r"github_pat_[A-Za-z0-9_]+"
    r"|gh[pouser]_[A-Za-z0-9_]+"
    r"|eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"
    r"|ya29\.[A-Za-z0-9._-]+"
    r"|Bearer\s+[A-Za-z0-9._~+/=-]+"
    r"|sk-[A-Za-z0-9_-]{16,}"
    r"|AIza[A-Za-z0-9_-]{20,}"
    r")"
)

_CHAVES_PROIBIDAS_TELEMETRIA_ACP: frozenset[str] = frozenset(
    {
        "prompt",
        "mensagem_usuario",
        "resposta",
        "conteudo_pdf",
        "stderr_bruto",
        "stderr",
        "stdout",
        "token",
        "api_key",
        "chave_api",
        "credencial",
        "credenciais",
    }
)


_RAIZ_PROJETO_TELEMETRIA: Path = Path(__file__).resolve().parents[2]
_LIMITE_FRAMES_PILHA_ACP: int = 15


def _sanitizar_caminho_frame(caminho: str) -> str:
    """Reduz caminho de frame a caminho relativo ao repositório ou apenas ao nome do arquivo."""
    normalizado = caminho.replace("\\", "/")
    prefixo_raiz = _RAIZ_PROJETO_TELEMETRIA.as_posix().rstrip("/") + "/"
    if normalizado.lower().startswith(prefixo_raiz.lower()):
        return normalizado[len(prefixo_raiz) :]
    return normalizado.rsplit("/", 1)[-1]


def _extrair_pilha_sanitizada(erro: BaseException | str) -> list[str]:
    """
    Extrai os últimos frames (`arquivo:linha em funcao`) sem jamais inspecionar
    `f_locals`, argumentos, caminhos pessoais ou credenciais.
    """
    if not isinstance(erro, BaseException) or erro.__traceback__ is None:
        return []
    frames = traceback.extract_tb(erro.__traceback__)[-_LIMITE_FRAMES_PILHA_ACP:]
    return [
        f"{_sanitizar_caminho_frame(frame.filename)}:{frame.lineno} em {frame.name}"
        for frame in frames
    ]


class ErroAcpSanitizado(RuntimeError):
    """Exceção sanitizada sem traceback/f_locals originais para reporte seguro do ACP ao Sentry."""


_caminhos_extras_sanitizacao: list[tuple[str, str]] = []
_sessao_robo_caotico_ativa: bool = False
_diario_ativo: Any = None
_hook_sys_original: Any = None
_hook_sys_instalado: Any = None
_hook_thread_original: Any = None
_hook_thread_instalado: Any = None


def registrar_caminho_repo_local(caminho_repo: Path | str) -> None:
    """
    Registra a raiz do repositório local para que qualquer caminho interno
    seja truncado e sanitizado como <aresta_db>\\... em logs e relatórios.
    """
    if not caminho_repo:
        return
    caminho_str = str(caminho_repo)
    if not (os.name != "nt" and re.match(r"^[a-zA-Z]:", caminho_str)):
        try:
            caminho_str = str(Path(caminho_repo).resolve())
        except Exception:
            pass
    if (caminho_str, "<aresta_db>") not in _caminhos_extras_sanitizacao:
        _caminhos_extras_sanitizacao.append((caminho_str, "<aresta_db>"))


def limpar_caminhos_extras_sanitizacao() -> None:
    """Limpa caminhos adicionais registrados para sanitização (útil em testes)."""
    global _caminhos_extras_sanitizacao
    _caminhos_extras_sanitizacao = []


def _obter_mapeamento_sanitizacao() -> list[tuple[str, str]]:
    """Gera lista ordenada de prefixos de caminhos locais e suas respectivas substituições anônimas."""
    mapeamentos: list[tuple[str, str]] = []

    for caminho, substituto in _caminhos_extras_sanitizacao:
        mapeamentos.append((caminho, substituto))

    try:
        from editor.core.storage import obter_diretorio_base_app

        dir_base = str(obter_diretorio_base_app())
        if dir_base:
            mapeamentos.append((dir_base, "%appdata%\\EditorAresta"))
    except Exception:
        pass

    appdata = os.environ.get("APPDATA")
    if appdata:
        mapeamentos.append((appdata, "%appdata%"))
    localappdata = os.environ.get("LOCALAPPDATA")
    if localappdata:
        mapeamentos.append((localappdata, "%localappdata%"))

    home = str(Path.home())
    if home:
        mapeamentos.append((home, "%userprofile%"))

    userprofile = os.environ.get("USERPROFILE")
    if userprofile and userprofile != home:
        mapeamentos.append((userprofile, "%userprofile%"))

    temp = os.environ.get("TEMP")
    if temp:
        mapeamentos.append((temp, "%temp%"))

    mapeamentos.sort(key=lambda item: len(item[0]), reverse=True)
    return mapeamentos


def sanitizar_texto_caminhos(texto: str) -> str:
    """
    Substitui caminhos locais de usuários por variáveis de ambiente genéricas
    (%appdata%, %userprofile%, <aresta_db>, etc.) e oculta tokens sensíveis (GitHub e JWT).
    """
    if not isinstance(texto, str) or not texto:
        return texto

    resultado = texto
    mapeamentos = _obter_mapeamento_sanitizacao()
    for caminho_original, substituto in mapeamentos:
        caminho_barras_invertidas = caminho_original.replace("/", "\\")
        caminho_barras_duplas = caminho_barras_invertidas.replace("\\", "\\\\")
        caminho_barras_normais = caminho_original.replace("\\", "/")

        substituto_barras_duplas = substituto.replace("\\", "\\\\")
        substituto_barras_normais = substituto.replace("\\", "/")

        def _fazer_subst(val_subst: str) -> Any:
            return lambda _m: val_subst

        padrao_duplas = re.compile(re.escape(caminho_barras_duplas), re.IGNORECASE)
        resultado = padrao_duplas.sub(_fazer_subst(substituto_barras_duplas), resultado)

        padrao_inv = re.compile(re.escape(caminho_barras_invertidas), re.IGNORECASE)
        resultado = padrao_inv.sub(_fazer_subst(substituto), resultado)

        padrao_norm = re.compile(re.escape(caminho_barras_normais), re.IGNORECASE)
        resultado = padrao_norm.sub(_fazer_subst(substituto_barras_normais), resultado)

    return _PADRAO_TOKENS_SENSIVEIS.sub("[TOKEN_OCULTADO]", resultado)


def _sanitizar_objeto_recursivo(obj: Any) -> Any:
    """Aplica sanitização de strings recursivamente em dicionários, listas e tuplas."""
    if isinstance(obj, str):
        return sanitizar_texto_caminhos(obj)
    if isinstance(obj, dict):
        return {k: _sanitizar_objeto_recursivo(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitizar_objeto_recursivo(item) for item in obj]
    if isinstance(obj, tuple):
        return tuple(_sanitizar_objeto_recursivo(item) for item in obj)
    return obj


def sanitizar_evento_sentry(event: Any, hint: Any) -> Any:
    """Hook before_send do Sentry para sanitizar caminhos locais e tokens em eventos."""
    _ = hint
    return _sanitizar_objeto_recursivo(event)


def sanitizar_metrica_sentry(metric: Any, hint: Any) -> Any:
    """Hook before_send_metric do Sentry para sanitizar atributos de métricas."""
    _ = hint
    return _sanitizar_objeto_recursivo(metric)


def _obter_anexos_diario_ativos() -> list[tuple[str, Path]]:
    """Retorna os pares (nome_arquivo, caminho) dos arquivos de diário existentes e não vazios."""
    if not _diario_ativo:
        return []
    resultado: list[tuple[str, Path]] = []
    for attr_caminho, nome_anexo in (
        ("caminho_pendente", "diario_pendente.bin"),
        ("caminho_salvo", "diario_salvo.bin"),
    ):
        caminho = getattr(_diario_ativo, attr_caminho, None)
        if caminho is None:
            continue
        caminho_path = Path(caminho)
        if caminho_path.is_file() and caminho_path.stat().st_size > 0:
            resultado.append((nome_anexo, caminho_path))
    return resultado


def _processar_evento_telemetria(event: Any, hint: Any) -> Any:
    """
    Event processor global do Sentry:
    1. Evita duplicação quando `reportar_erro` já emitiu o evento rico e também logou no console.
    2. Anexa automaticamente `diario_pendente.bin` e `diario_salvo.bin` em todo evento `error`/`fatal`
       (incluindo eventos vindos da `LoggingIntegration`, `excepthook` e `qInstallMessageHandler`).
    """
    try:
        if isinstance(hint, dict):
            log_record = hint.get("log_record")
            if log_record is not None and getattr(log_record, "_sentry_ja_capturado", False):
                return None

            nivel = str(event.get("level") or "") if isinstance(event, dict) else ""
            if nivel in ("error", "fatal"):
                pares_diario = _obter_anexos_diario_ativos()
                if pares_diario:
                    from sentry_sdk.attachments import Attachment

                    anexos = hint.setdefault("attachments", [])
                    nomes_presentes = {getattr(a, "filename", None) for a in anexos}
                    for nome_anexo, caminho_anexo in pares_diario:
                        if nome_anexo not in nomes_presentes:
                            anexos.append(Attachment(path=str(caminho_anexo), filename=nome_anexo))
                            nomes_presentes.add(nome_anexo)
    except Exception:
        pass
    return event


def _garantir_processador_eventos_registrado() -> None:
    """Registra `_processar_evento_telemetria` uma única vez no escopo global do Sentry."""
    if not sentry_sdk or not hasattr(sentry_sdk, "get_global_scope"):
        return
    try:
        escopo_global = sentry_sdk.get_global_scope()
        processadores = getattr(escopo_global, "_event_processors", ())
        if _processar_evento_telemetria not in processadores:
            escopo_global.add_event_processor(_processar_evento_telemetria)
    except Exception:
        pass


def _resolver_canal_padrao(canal_explicito: str | None = None) -> str:
    """Resolve o canal de distribuição ('beta' ou 'producao') para marcação de eventos no Sentry."""
    if canal_explicito and canal_explicito.strip():
        return canal_explicito.strip().lower()
    from editor.core.configuracao_canal import obter_configuracao_canal

    return obter_configuracao_canal().nome_canal


def resolver_ambiente_telemetria(
    ambiente_explicito: str | None = None,
    *,
    congelado: bool | None = None,
    sessao_robo_caotico: bool | None = None,
    canal: str | None = None,
) -> str:
    """Resolve deterministicamente o atributo environment enviado ao Sentry."""
    candidato = (
        ambiente_explicito
        if ambiente_explicito is not None
        else os.environ.get("ARESTA_SENTRY_AMBIENTE", "")
    ).strip()
    if candidato:
        return candidato
    em_robo = (
        _sessao_robo_caotico_ativa if sessao_robo_caotico is None else bool(sessao_robo_caotico)
    )
    if em_robo:
        return "robo_caotico"
    eh_congelado = bool(getattr(sys, "frozen", False)) if congelado is None else bool(congelado)
    if not eh_congelado:
        return "development"
    return "beta" if _resolver_canal_padrao(canal) == "beta" else "production"


def inicializar_telemetria(
    dsn: str | None = None,
    ambiente: str | None = None,
    *,
    canal: str | None = None,
    transporte: Any | None = None,
) -> bool:
    """
    Inicializa o Sentry SDK com telemetria silenciosa automática, sanitização de dados
    e anexo automático do diário em eventos de erro/fatal. Retorna True se inicializado.
    """
    if not sentry_sdk:
        return False

    if os.environ.get("ARESTA_DESATIVAR_TELEMETRIA") == "1":
        return False

    dsn_usado = dsn if dsn is not None else os.environ.get("SENTRY_DSN_EDITOR", DSN_PADRAO)
    if not dsn_usado:
        return False

    try:
        from sentry_sdk.integrations.logging import LoggingIntegration

        from editor.core.version import VERSION

        encerrar_telemetria(timeout=0.5)
        canal_efetivo = _resolver_canal_padrao(canal)
        opcoes_init: dict[str, Any] = {
            "dsn": dsn_usado,
            "release": f"aresta-editor@{VERSION}",
            "environment": resolver_ambiente_telemetria(ambiente, canal=canal_efetivo),
            "traces_sample_rate": 1.0,
            "profile_session_sample_rate": 1.0,
            "auto_enabling_integrations": False,
            "integrations": [
                LoggingIntegration(
                    level=None,
                    breadcrumb_level=logging.INFO,
                    event_level=logging.ERROR,
                )
            ],
            "before_send": sanitizar_evento_sentry,
            "before_send_metric": sanitizar_metrica_sentry,
        }
        if transporte is not None:
            opcoes_init["transport"] = transporte
            # Transporte injetado em memória não sofre rate-limit HTTP; desativar o monitor
            # evita threads `sentry.monitor` bloqueadas em `time.sleep(10)` após o close().
            opcoes_init["enable_backpressure_handling"] = False

        sentry_sdk.init(**opcoes_init)
        _garantir_processador_eventos_registrado()
        sentry_sdk.set_tag("canal", canal_efetivo)
        if hasattr(sentry_sdk, "start_transaction"):
            try:
                with sentry_sdk.start_transaction(op="app.boot", name="InicializacaoEditor"):
                    pass
            except Exception:
                pass
        configurar_tratamento_excecoes_globais()
        return True
    except Exception:
        return False


def _restaurar_tratamento_excecoes_globais() -> None:
    """Restaura `sys.excepthook` e `threading.excepthook` se estiverem instalados por este módulo."""
    global _hook_sys_original, _hook_sys_instalado
    global _hook_thread_original, _hook_thread_instalado
    if sys.excepthook is _hook_sys_instalado and _hook_sys_original is not None:
        sys.excepthook = _hook_sys_original
    _hook_sys_original = None
    _hook_sys_instalado = None
    if threading.excepthook is _hook_thread_instalado and _hook_thread_original is not None:
        threading.excepthook = _hook_thread_original
    _hook_thread_original = None
    _hook_thread_instalado = None


def encerrar_telemetria(timeout: float = 2.0) -> None:
    """
    Encerra o cliente ativo do Sentry, aguarda as threads de batcher, reinstala o
    `NonRecordingClient` no escopo global (impedindo threads zumbis em métricas tardias)
    e restaura os ganchos globais de exceção.
    """
    _restaurar_tratamento_excecoes_globais()
    if not sentry_sdk:
        return
    try:
        obter_cliente = getattr(sentry_sdk, "get_client", None)
        if obter_cliente:
            cliente = obter_cliente()
            threads_batcher = [
                flusher
                for batcher in getattr(cliente, "_batchers", ())
                if isinstance((flusher := getattr(batcher, "_flusher", None)), threading.Thread)
            ]
            if cliente and hasattr(cliente, "close"):
                cliente.close(timeout=timeout)
            for thread_batcher in threads_batcher:
                thread_batcher.join(timeout=min(timeout, 0.5))
        obter_escopo_global = getattr(sentry_sdk, "get_global_scope", None)
        if obter_escopo_global:
            escopo_global = obter_escopo_global()
            if escopo_global and hasattr(escopo_global, "set_client"):
                escopo_global.set_client(None)
    except Exception:
        pass


def registrar_contexto_croqui(id_croqui: str = "", commit_base_sha: str = "") -> None:
    """Registra tags no escopo do Sentry para rastrear o croqui em edição e a base git."""
    if not sentry_sdk:
        return
    try:
        if id_croqui:
            sentry_sdk.set_tag("id_croqui", id_croqui)
        if commit_base_sha:
            sentry_sdk.set_tag("commit_base_sha", commit_base_sha)
    except Exception:
        pass


def anexar_diario_escopo(diario: Any) -> None:
    """Anexa os comandos recentes do diário (anonimizados) ao contexto do escopo Sentry."""
    global _diario_ativo
    _diario_ativo = diario
    if not sentry_sdk or not diario:
        return
    try:
        comandos_anon = diario.exportar_diario_anonimizado(limite_comandos=50)
        sentry_sdk.set_context("historico_comandos", {"comandos": comandos_anon})
    except Exception:
        pass


def _anexar_arquivos_extras_no_escopo(
    escopo: Any,
    arquivos_extras: Sequence[Path | str] | None = None,
) -> None:
    """Anexa arquivos JSON extras ao escopo isolado do evento atual."""
    if not arquivos_extras or not hasattr(escopo, "add_attachment"):
        return
    for item_extra in arquivos_extras:
        caminho_extra = Path(item_extra)
        if caminho_extra.is_file():
            escopo.add_attachment(
                path=str(caminho_extra),
                filename=caminho_extra.name,
                content_type="application/json",
            )


def registrar_breadcrumb_comando(cmd: Any) -> None:
    """Registra uma ação / comando do usuário como breadcrumb cronológico no Sentry."""
    if not sentry_sdk or not hasattr(sentry_sdk, "add_breadcrumb"):
        return
    try:
        classe = type(cmd).__name__
        campo = getattr(cmd, "campo_nome", "")
        caminho = getattr(cmd, "context_path", "") or getattr(cmd, "caminho_msg", "")
        msg = f"{classe}: {campo}" if campo else classe
        sentry_sdk.add_breadcrumb(
            category="historico",
            message=msg,
            level="info",
            data={"classe": classe, "campo": campo, "caminho": caminho},
        )
    except Exception:
        pass


def configurar_tratamento_excecoes_globais() -> None:
    """Configura ganchos sys.excepthook e threading.excepthook para envio fatal com flush ao Sentry."""
    global _hook_sys_original, _hook_sys_instalado
    global _hook_thread_original, _hook_thread_instalado
    if not sentry_sdk:
        return

    if sys.excepthook is not _hook_sys_instalado:
        hook_original_sys = sys.excepthook

        def _tratar_excecao_sys(
            exc_type: type[BaseException], exc_value: BaseException, exc_traceback: Any
        ) -> None:
            try:
                sentry_sdk.capture_exception((exc_type, exc_value, exc_traceback))
                if hasattr(sentry_sdk, "flush"):
                    sentry_sdk.flush(timeout=5.0)
            except Exception:
                pass
            if hook_original_sys is not None:
                hook_original_sys(exc_type, exc_value, exc_traceback)

        _hook_sys_original = hook_original_sys
        _hook_sys_instalado = _tratar_excecao_sys
        sys.excepthook = _tratar_excecao_sys

    if threading.excepthook is not _hook_thread_instalado:
        hook_original_thread = threading.excepthook

        def _tratar_excecao_thread(args: Any) -> None:
            try:
                sentry_sdk.capture_exception((args.exc_type, args.exc_value, args.exc_traceback))
                if hasattr(sentry_sdk, "flush"):
                    sentry_sdk.flush(timeout=5.0)
            except Exception:
                pass
            if hook_original_thread is not None:
                hook_original_thread(args)

        _hook_thread_original = hook_original_thread
        _hook_thread_instalado = _tratar_excecao_thread
        threading.excepthook = _tratar_excecao_thread


def registrar_breadcrumb_submissao(
    mensagem: str,
    categoria: str = "submissao_pr",
    dados: Any = None,
    nivel: str = "info",
) -> None:
    """Registra uma etapa de submissão como breadcrumb cronológico no Sentry."""
    if not sentry_sdk or not hasattr(sentry_sdk, "add_breadcrumb"):
        return
    try:
        dados_sanitizados = _sanitizar_objeto_recursivo(dados) if dados else {}
        sentry_sdk.add_breadcrumb(
            category=categoria,
            message=sanitizar_texto_caminhos(mensagem),
            level=nivel,
            data=dados_sanitizados,
        )
    except Exception:
        pass


def registrar_falha_externa(
    etapa: str,
    categoria: str = "offline_rede",
    erro: BaseException | str | None = None,
    contexto: dict[str, Any] | None = None,
    mensagem: str = "",
) -> None:
    """
    Registra uma falha externa/ambiental (rede, timeout, HTTP transitório, arquivo externo inválido)
    exclusivamente como breadcrumb WARNING no log e métrica de contagem no Sentry (sem abrir Issue).
    """
    from editor.core.registro_log import obter_logger

    detalhe = mensagem.strip() if mensagem else f"Falha externa em '{etapa}' ({categoria})"
    if erro is not None:
        detalhe = f"{detalhe}: {erro}"
    obter_logger("telemetria").warning("%s", sanitizar_texto_caminhos(detalhe))

    if not sentry_sdk:
        return
    try:
        metrics_mod = getattr(sentry_sdk, "metrics", None)
        if metrics_mod is not None and hasattr(metrics_mod, "count"):
            atributos: dict[str, Any] = {
                "etapa": sanitizar_texto_caminhos(etapa or "desconhecida"),
                "categoria": sanitizar_texto_caminhos(categoria or "externa"),
            }
            if contexto:
                for chave, valor in contexto.items():
                    if isinstance(valor, (str, int, float, bool)):
                        atributos[str(chave)] = (
                            sanitizar_texto_caminhos(valor) if isinstance(valor, str) else valor
                        )
            metrics_mod.count("editor.falha_externa", 1, attributes=atributos)
    except Exception:
        pass


def capturar_falha_submissao(
    erro: Exception,
    id_croqui: str = "",
    etapa: str = "",
    categoria: str = "inesperado",
    contexto_extra: Any = None,
    *,
    aguardar_envio: bool = False,
) -> Any:
    """
    Captura uma falha de submissão de Pull Request em escopo isolado.
    Falhas de categoria `rede` são contabilizadas apenas via métrica + breadcrumb (sem Issue).
    """
    if categoria == "rede":
        registrar_falha_externa(
            etapa=etapa or "submissao_pr",
            categoria="rede",
            erro=erro,
            contexto={"id_croqui": id_croqui} if id_croqui else None,
        )
        return None

    if not sentry_sdk:
        return None

    try:
        mapa_severidade = {
            "git_proxy": "fatal",
            "github_api": "fatal",
            "git_local": "fatal",
            "inesperado": "fatal",
            "autenticacao": "error",
        }
        severidade = mapa_severidade.get(categoria, "fatal")

        with sentry_sdk.new_scope() as escopo:
            escopo.set_tag("tipo_evento", "falha_publicacao_pr")
            escopo.set_tag("categoria_erro", categoria)
            escopo.set_tag("nivel_severidade", severidade)
            if id_croqui:
                escopo.set_tag("id_croqui", id_croqui)
            if etapa:
                escopo.set_tag("etapa_falha", etapa)
            escopo.set_level(severidade)

            if contexto_extra:
                escopo.set_context(
                    "detalhes_submissao", _sanitizar_objeto_recursivo(contexto_extra)
                )

            event_id = escopo.capture_exception(erro)

        if aguardar_envio and hasattr(sentry_sdk, "flush"):
            sentry_sdk.flush(timeout=5.0)
        return event_id
    except Exception:
        return None


def capturar_excecao(
    erro: BaseException,
    id_croqui: str = "",
    etapa: str = "",
    contexto_extra: Any = None,
    contextos_extras: dict[str, Any] | None = None,
    nivel_severidade: str | None = None,
    tags_extras: dict[str, str] | None = None,
    arquivos_anexos: Sequence[Path | str] | None = None,
    *,
    aguardar_envio: bool = False,
) -> Any:
    """
    Captura uma exceção em escopo isolado (`new_scope()`), garantindo sanitização e anexo
    automático do diário pelo event processor global. Por padrão despacha de forma assíncrona
    sem bloquear a UI (`aguardar_envio=False`); passe `aguardar_envio=True` em crashes fatais.
    """
    if not sentry_sdk:
        return None

    try:
        with sentry_sdk.new_scope() as escopo:
            escopo.set_tag("tipo_evento", "excecao_editor")
            if id_croqui:
                escopo.set_tag("id_croqui", id_croqui)
            if etapa:
                escopo.set_tag("etapa_falha", etapa)
            if nivel_severidade:
                escopo.set_tag("nivel_severidade", nivel_severidade)
                escopo.set_level(nivel_severidade)
            if tags_extras:
                for chave_tag, valor_tag in tags_extras.items():
                    escopo.set_tag(chave_tag, valor_tag)

            if contexto_extra:
                escopo.set_context("detalhes_erro", _sanitizar_objeto_recursivo(contexto_extra))

            if contextos_extras:
                for nome_ctx, dados_ctx in contextos_extras.items():
                    escopo.set_context(nome_ctx, _sanitizar_objeto_recursivo(dados_ctx))

            _anexar_arquivos_extras_no_escopo(escopo, arquivos_anexos)
            event_id = escopo.capture_exception(erro)

        if aguardar_envio and hasattr(sentry_sdk, "flush"):
            sentry_sdk.flush(timeout=5.0)
        return event_id
    except Exception:
        return None


def reportar_erro(
    erro: BaseException | str,
    *,
    etapa: str,
    mensagem: str = "",
    id_croqui: str = "",
    contexto_extra: dict[str, Any] | None = None,
    origem: Literal["auto", "interna_editor", "externa_ambiental"] = "auto",
    arquivo_externo: bool = False,
    fatal: bool = False,
    aguardar_envio: bool = False,
) -> Any:
    """
    Funil unificado de observabilidade para estados anormais e exceções recuperáveis/fatais:
    - Classifica automaticamente entre `externa_ambiental` (breadcrumb WARNING + métrica sem Issue)
      e `interna_editor` (log ERROR/CRITICAL no terminal + Robô Caótico + exatamente 1 evento rico no Sentry).
    """
    classificacao = classificar_erro(erro, arquivo_externo=arquivo_externo)
    origem_efetiva = classificacao.origem if origem == "auto" else origem

    if origem_efetiva == "externa_ambiental":
        ctx_metrica: dict[str, Any] = dict(contexto_extra or {})
        if classificacao.codigo_http is not None:
            ctx_metrica["codigo_http"] = classificacao.codigo_http
        if id_croqui:
            ctx_metrica["id_croqui"] = id_croqui
        registrar_falha_externa(
            etapa=etapa,
            categoria=classificacao.categoria,
            erro=erro,
            contexto=ctx_metrica,
            mensagem=mensagem,
        )
        return None

    from editor.core.registro_log import obter_logger

    texto_log = mensagem.strip() if mensagem else f"Erro em '{etapa}'"
    texto_completo = (
        f"{texto_log}: {erro}" if str(erro) and str(erro) not in texto_log else texto_log
    )
    excecao_captura: BaseException = (
        erro if isinstance(erro, BaseException) else RuntimeError(texto_completo)
    )
    ctx_envio = dict(contexto_extra or {})
    if mensagem:
        ctx_envio.setdefault("mensagem", mensagem)
    event_id = capturar_excecao(
        erro=excecao_captura,
        id_croqui=id_croqui,
        etapa=etapa,
        contexto_extra=ctx_envio or None,
        nivel_severidade="fatal" if fatal else "error",
        aguardar_envio=aguardar_envio,
    )

    logger_etapa = obter_logger(etapa or "editor")
    exc_info_arg: Any = (
        (type(erro), erro, erro.__traceback__) if isinstance(erro, BaseException) else None
    )
    extra_flag = {"_sentry_ja_capturado": True}
    if fatal:
        logger_etapa.critical("%s", texto_completo, exc_info=exc_info_arg, extra=extra_flag)
    else:
        logger_etapa.error("%s", texto_completo, exc_info=exc_info_arg, extra=extra_flag)

    return event_id


def reportar_erro_acp(
    erro: BaseException | str,
    *,
    etapa: str,
    agente_id: str = "",
    codigo_saida: int | None = None,
    categoria_falha: str = "protocolo",
    id_croqui: str = "",
    contexto_extra: dict[str, Any] | None = None,
    falha_rede_registry: bool = False,
    aguardar_envio: bool = False,
) -> Any:
    """
    Reporta falhas operacionais do subsistema ACP ao Sentry garantindo:
    - `origem="interna_editor"` para falhas locais de protocolo/handshake/timeout/crash/SHA-256
      (impedindo silenciamento indevido pelo classificador genérico de rede);
    - `origem="externa_ambiental"` exclusivamente para falhas de rede/offline do ACP Registry;
    - Exceção sintetizada (`ErroAcpSanitizado`) sem `__traceback__`/`f_locals` originais nem
      payload bruto de conversas, prompts, PDFs, `stderr` ou credenciais.
    """
    tipo_erro = type(erro).__name__ if isinstance(erro, BaseException) else "ErroAcp"
    agente_seguro = sanitizar_texto_caminhos(agente_id.strip() or "desconhecido")
    etapa_segura = sanitizar_texto_caminhos(etapa.strip() or "acp")
    categoria_segura = sanitizar_texto_caminhos(categoria_falha.strip() or "protocolo")

    resumo = f"Falha ACP [{etapa_segura}] ({agente_seguro}/{categoria_segura}): {tipo_erro}"
    if codigo_saida is not None:
        resumo = f"{resumo} (codigo_saida={codigo_saida})"

    ctx_seguro: dict[str, Any] = {
        "agente_id": agente_seguro,
        "categoria_falha": categoria_segura,
        "tipo_erro_original": tipo_erro,
    }
    pilha_sanitizada = _extrair_pilha_sanitizada(erro)
    if pilha_sanitizada:
        ctx_seguro["pilha_sanitizada"] = pilha_sanitizada
    if codigo_saida is not None:
        ctx_seguro["codigo_saida"] = int(codigo_saida)
    if contexto_extra:
        for chave, valor in contexto_extra.items():
            chave_norm = str(chave).strip().lower()
            if chave_norm in _CHAVES_PROIBIDAS_TELEMETRIA_ACP:
                continue
            if isinstance(valor, (int, float, bool)):
                ctx_seguro[str(chave)] = valor
            elif isinstance(valor, str):
                ctx_seguro[str(chave)] = sanitizar_texto_caminhos(valor)[:200]

    excecao_limpa = ErroAcpSanitizado(resumo)
    return reportar_erro(
        excecao_limpa,
        etapa=etapa_segura,
        mensagem=resumo,
        id_croqui=id_croqui,
        contexto_extra=ctx_seguro,
        origem="externa_ambiental" if falha_rede_registry else "interna_editor",
        aguardar_envio=aguardar_envio,
    )


@contextlib.contextmanager
def ativar_sessao_sentry_robo_caotico(
    dsn: str | None = None,
    *,
    transporte: Any | None = None,
) -> Iterator[None]:
    """
    Mantém o Sentry continuamente ativo e liberado do início ao fim de uma campanha
    do Robô Caótico, permitindo que erros, breadcrumbs de comandos, logs e diário
    sejam enviados e acumulados em tempo real durante toda a execução.
    """
    global _sessao_robo_caotico_ativa
    desativar_anterior = os.environ.pop("ARESTA_DESATIVAR_TELEMETRIA", None)
    hook_sys_anterior = sys.excepthook
    hook_thread_anterior = getattr(threading, "excepthook", None)
    sessao_anterior = _sessao_robo_caotico_ativa
    _sessao_robo_caotico_ativa = True
    inicializado = inicializar_telemetria(dsn=dsn, transporte=transporte)
    try:
        yield
    finally:
        if inicializado:
            encerrar_telemetria(timeout=2.0)
        _sessao_robo_caotico_ativa = sessao_anterior
        sys.excepthook = hook_sys_anterior
        if hook_thread_anterior is not None:
            threading.excepthook = hook_thread_anterior
        if desativar_anterior is not None:
            os.environ["ARESTA_DESATIVAR_TELEMETRIA"] = desativar_anterior


@contextlib.contextmanager
def escopo_isolado_semente_sentry(
    seed: int,
    dataset: str = "",
    escopo: str = "",
) -> Iterator[None]:
    """
    Abre um escopo isolado do Sentry para uma semente individual do Robô Caótico,
    garantindo que breadcrumbs, tags e anexos iniciem limpos a cada semente.
    """
    gerenciador = (
        sentry_sdk.isolation_scope()
        if sentry_sdk and hasattr(sentry_sdk, "isolation_scope")
        else contextlib.nullcontext()
    )
    with gerenciador as escopo_iso:
        try:
            for escopo_alvo in (
                escopo_iso,
                sentry_sdk.get_current_scope()
                if sentry_sdk and hasattr(sentry_sdk, "get_current_scope")
                else None,
                sentry_sdk.get_isolation_scope()
                if sentry_sdk and hasattr(sentry_sdk, "get_isolation_scope")
                else None,
            ):
                if escopo_alvo is not None:
                    if hasattr(escopo_alvo, "clear_breadcrumbs"):
                        escopo_alvo.clear_breadcrumbs()
                    if hasattr(escopo_alvo, "clear_attachments"):
                        escopo_alvo.clear_attachments()
            if sentry_sdk and hasattr(sentry_sdk, "set_tag"):
                sentry_sdk.set_tag("seed_caos", str(seed))
                if dataset:
                    sentry_sdk.set_tag("dataset_caos", dataset)
                if escopo:
                    sentry_sdk.set_tag("escopo_caos", escopo)
        except Exception:
            pass
        yield


@contextlib.contextmanager
def escopo_silencioso_ddmin_sentry() -> Iterator[None]:
    """
    Isola as reexecuções de minimização (ddmin) em um escopo descartável do Sentry,
    preservando intactos os breadcrumbs e o diário acumulados na semente original que falhou.
    """
    diario_semente_original = _diario_ativo
    gerenciador = (
        sentry_sdk.isolation_scope()
        if sentry_sdk and hasattr(sentry_sdk, "isolation_scope")
        else contextlib.nullcontext()
    )
    try:
        with gerenciador:
            yield
    finally:
        anexar_diario_escopo(diario_semente_original)


def capturar_crash_robo_caotico(
    erro: BaseException,
    receita_robo_caotico: dict[str, Any],
    id_croqui: str = "",
    etapa: str = "robo_caotico",
    caminho_arquivo_json: Path | str | None = None,
) -> Any:
    """
    Captura uma falha inédita encontrada pelo Robô Caótico e envia ao Sentry com
    nível 'fatal', tag 'origem_crash=robo_caotico', contexto estruturado 'receita_robo_caotico'
    sanitizado, breadcrumbs acumulados da semente e o arquivo '.json' da receita anexado.
    """
    anexos = [caminho_arquivo_json] if caminho_arquivo_json else None
    gerenciador = (
        contextlib.nullcontext()
        if _sessao_robo_caotico_ativa
        else ativar_sessao_sentry_robo_caotico()
    )
    with gerenciador:
        return capturar_excecao(
            erro=erro,
            id_croqui=id_croqui,
            etapa=etapa,
            contextos_extras={"receita_robo_caotico": receita_robo_caotico},
            nivel_severidade="fatal",
            tags_extras={"origem_crash": "robo_caotico"},
            arquivos_anexos=anexos,
            aguardar_envio=True,
        )
