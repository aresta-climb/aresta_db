# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Descoberta local, consulta ao ACP Registry e instalação verificada por SHA-256 de agentes ACP."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import stat
import tarfile
import uuid
import zipfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

import httpx

from editor.core.storage import obter_diretorio_base_app
from editor.core.telemetria import reportar_erro_acp
from editor.ia.preferencias_ia import PreferenciasIa
from editor.plataforma import obter_identificador_plataforma

URL_ACP_REGISTRY_OFICIAL = "https://cdn.agentclientprotocol.com/registry/v1/latest/registry.json"
ID_AGENTE_RECOMENDADO = "antigravity-acp"
CREATE_NO_WINDOW_WINDOWS = 0x08000000

_MAPA_DETECCAO_LOCAL: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (ID_AGENTE_RECOMENDADO, "Google Antigravity", ("agy",), ("acp", "--process-per-session")),
    ("claude-acp", "Claude Agent", ("claude-agent-acp",), ()),
    ("codex-acp", "Codex", ("codex-acp",), ()),
    ("gemini", "Gemini CLI", ("gemini",), ("--acp",)),
    ("opencode", "OpenCode", ("opencode",), ("acp",)),
    ("cursor", "Cursor", ("cursor-agent", "cursor"), ("acp",)),
)


class ErroCatalogoAcp(RuntimeError):
    """Erro operacional ao consultar, resolver ou instalar agentes do catálogo ACP."""


class ErroIntegridadeAcp(ErroCatalogoAcp):
    """Erro de integridade ou segurança (SHA-256 divergente ou tentativa de path traversal)."""


@runtime_checkable
class ClienteHttpRegistroProtocolo(Protocol):
    """Protocolo de transporte HTTP para consulta e download de artefatos do ACP Registry."""

    def obter_json(self, url: str, timeout: float = 10.0) -> dict[str, Any]: ...

    def baixar_arquivo(
        self,
        url: str,
        destino: Path,
        timeout: float = 60.0,
        ao_progresso: Callable[[int, int], None] | None = None,
    ) -> None: ...


@runtime_checkable
class AmbienteSistemaAcpProtocolo(Protocol):
    """Protocolo de inspeção do sistema operacional, arquitetura, Flatpak e executáveis."""

    @property
    def sistema(self) -> str: ...

    @property
    def arquitetura(self) -> str: ...

    @property
    def em_flatpak(self) -> bool: ...

    def encontrar_no_path(self, nome: str) -> Path | None: ...

    def diretorios_busca_local(self) -> list[Path]: ...


class ClienteHttpRegistroHttpx:
    """Implementação HTTP de produção baseada em `httpx`."""

    def obter_json(self, url: str, timeout: float = 10.0) -> dict[str, Any]:
        with httpx.Client(timeout=timeout, follow_redirects=True) as cliente:
            resp = cliente.get(url)
            resp.raise_for_status()
            dados = resp.json()
            if not isinstance(dados, dict):
                raise ErroCatalogoAcp("Resposta do ACP Registry não é um objeto JSON.")
            return dados

    def baixar_arquivo(
        self,
        url: str,
        destino: Path,
        timeout: float = 60.0,
        ao_progresso: Callable[[int, int], None] | None = None,
    ) -> None:
        destino.parent.mkdir(parents=True, exist_ok=True)
        with httpx.Client(timeout=timeout, follow_redirects=True) as cliente:
            with cliente.stream("GET", url) as resp:
                resp.raise_for_status()
                total = int(resp.headers.get("content-length") or 0)
                lidos = 0
                with open(destino, "wb") as arq:
                    for bloco in resp.iter_bytes(chunk_size=65536):
                        arq.write(bloco)
                        lidos += len(bloco)
                        if ao_progresso is not None:
                            ao_progresso(lidos, total)


class AmbienteSistemaAcpPadrao:
    """Implementação real do ambiente do sistema operacional atual."""

    def __init__(
        self,
        *,
        sistema: str | None = None,
        arquitetura: str | None = None,
        em_flatpak: bool | None = None,
        home: Path | None = None,
        ambiente: Mapping[str, str] | None = None,
    ) -> None:
        self._sistema_override = sistema
        self._arquitetura_override = arquitetura
        self._em_flatpak_override = em_flatpak
        self._home_override = home
        self._ambiente_override = ambiente

    @property
    def sistema(self) -> str:
        return (
            self._sistema_override
            if self._sistema_override is not None
            else obter_identificador_plataforma()
        )

    @property
    def arquitetura(self) -> str:
        return (
            self._arquitetura_override
            if self._arquitetura_override is not None
            else platform.machine()
        )

    @property
    def em_flatpak(self) -> bool:
        return (
            self._em_flatpak_override
            if self._em_flatpak_override is not None
            else Path("/.flatpak-info").exists()
        )

    def encontrar_no_path(self, nome: str) -> Path | None:
        encontrado = shutil.which(nome)
        return Path(encontrado) if encontrado else None

    def diretorios_busca_local(self) -> list[Path]:
        if self.em_flatpak:
            return []
        home = self._home_override if self._home_override is not None else Path.home()
        env = self._ambiente_override if self._ambiente_override is not None else os.environ
        candidatos: list[Path] = []
        if self.sistema.startswith("win"):
            local_app = env.get("LOCALAPPDATA", "").strip()
            app_data = env.get("APPDATA", "").strip()
            if local_app:
                candidatos.append(Path(local_app) / "agy" / "bin")
                candidatos.append(Path(local_app) / "Programs")
            candidatos.append(home / ".local" / "bin")
            if app_data:
                candidatos.append(Path(app_data) / "npm")
        elif self.sistema == "darwin":
            candidatos.extend(
                [home / ".local" / "bin", Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
            )
        else:
            candidatos.extend([home / ".local" / "bin", Path("/usr/local/bin")])
        return [d for d in candidatos if d.is_dir()]


@dataclass(frozen=True)
class InfoAgenteAcp:
    """Metadados consolidados de um agente ACP disponível no catálogo ou na máquina."""

    id: str
    nome: str
    versao: str = ""
    descricao: str = ""
    recomendado: bool = False
    instalado: bool = False
    origem_instalacao: str = ""
    comando: str = ""
    args: list[str] = field(default_factory=list)
    pode_instalar_binario: bool = False
    url_binario: str = ""
    sha256_binario: str = ""
    cmd_binario: str = ""
    args_binario: list[str] = field(default_factory=list)
    pacote_npx: str = ""
    args_npx: list[str] = field(default_factory=list)
    pacote_uvx: str = ""
    args_uvx: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ComandoAgenteResolvido:
    """Comando final pronto para ser iniciado via `spawn_agent_process`."""

    agente_id: str
    nome_exibicao: str
    comando: str
    args: list[str]
    transport_kwargs: dict[str, Any] = field(default_factory=dict)


def chave_plataforma_registry(sistema: str, arquitetura: str) -> str:
    """Converte `(sistema, arquitetura)` na chave canônica de plataforma do ACP Registry."""
    arq_norm = arquitetura.strip().lower()
    if arq_norm in ("amd64", "x86_64", "x64"):
        arq_chave = "x86_64"
    elif arq_norm in ("arm64", "aarch64"):
        arq_chave = "aarch64"
    else:
        raise ErroCatalogoAcp(f"Arquitetura não suportada pelo ACP Registry: {arquitetura}")

    sis_norm = sistema.strip().lower()
    if sis_norm.startswith("win"):
        return f"windows-{arq_chave}"
    if sis_norm == "darwin":
        return f"darwin-{arq_chave}"
    if sis_norm.startswith("linux"):
        return f"linux-{arq_chave}"
    raise ErroCatalogoAcp(f"Plataforma não suportada pelo ACP Registry: {sistema}")


def preparar_comando_subprocesso(
    comando: str,
    args: Sequence[str],
    *,
    sistema: str,
) -> tuple[str, list[str], dict[str, Any]]:
    """
    Ajusta comando, argumentos e `transport_kwargs` para execução limpa em cada SO:
    no Windows, aplica `CREATE_NO_WINDOW` e envelopa shims `.cmd`/`.bat` via `cmd.exe /d /c`.
    """
    lista_args = list(args)
    if sistema.strip().lower().startswith("win"):
        kwargs_win: dict[str, Any] = {"creationflags": CREATE_NO_WINDOW_WINDOWS}
        sufixo = Path(comando).suffix.lower()
        if sufixo in (".cmd", ".bat"):
            return "cmd.exe", ["/d", "/c", comando, *lista_args], kwargs_win
        return comando, lista_args, kwargs_win
    return comando, lista_args, {}


def _calcular_sha256_arquivo(caminho: Path) -> str:
    hasher = hashlib.sha256()
    with open(caminho, "rb") as arq:
        for bloco in iter(lambda: arq.read(65536), b""):
            hasher.update(bloco)
    return hasher.hexdigest()


def _validar_caminho_confinado(raiz_destino: Path, relativo: str) -> Path:
    caminho_rel = Path(relativo)
    raiz_resolvida = raiz_destino.resolve()
    resolvido = (raiz_resolvida / caminho_rel).resolve()
    if (
        caminho_rel.is_absolute()
        or ".." in caminho_rel.parts
        or not resolvido.is_relative_to(raiz_resolvida)
    ):
        raise ErroIntegridadeAcp(
            f"Entrada de arquivo inválida fora do diretório destino: {relativo}"
        )
    return resolvido


def _extrair_zip_seguro(arquivo_zip: Path, destino: Path) -> None:
    destino_resolvido = destino.resolve()
    with zipfile.ZipFile(arquivo_zip, "r") as zf:
        for info in zf.infolist():
            modo = info.external_attr >> 16
            if stat.S_ISLNK(modo):
                raise ErroIntegridadeAcp(f"Link simbólico bloqueado no pacote ZIP: {info.filename}")
            alvo = _validar_caminho_confinado(destino_resolvido, info.filename)
            if info.is_dir():
                alvo.mkdir(parents=True, exist_ok=True)
                continue
            alvo.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as origem, open(alvo, "wb") as saida:
                shutil.copyfileobj(origem, saida)


def _extrair_targz_seguro(arquivo_tar: Path, destino: Path) -> None:
    destino_resolvido = destino.resolve()
    with tarfile.open(arquivo_tar, "r:gz") as tf:
        for membro in tf.getmembers():
            if membro.issym() or membro.islnk():
                raise ErroIntegridadeAcp(f"Link bloqueado no pacote tar.gz: {membro.name}")
            _validar_caminho_confinado(destino_resolvido, membro.name)
        tf.extractall(path=destino_resolvido, filter="data")


class GestorCatalogoAcp:
    """Gerencia descoberta local, cache do ACP Registry e instalação verificada de agentes."""

    def __init__(
        self,
        *,
        diretorio_base: Path | None = None,
        cliente_http: ClienteHttpRegistroProtocolo | None = None,
        ambiente: AmbienteSistemaAcpProtocolo | None = None,
        url_registry: str = URL_ACP_REGISTRY_OFICIAL,
    ) -> None:
        base = diretorio_base if diretorio_base is not None else obter_diretorio_base_app()
        self.diretorio_agentes: Path = base / "agentes"
        self.caminho_cache_registry: Path = self.diretorio_agentes / "registry_cache.json"
        self._cliente_http: ClienteHttpRegistroProtocolo = (
            cliente_http if cliente_http is not None else ClienteHttpRegistroHttpx()
        )
        self._ambiente: AmbienteSistemaAcpProtocolo = (
            ambiente if ambiente is not None else AmbienteSistemaAcpPadrao()
        )
        self.url_registry: str = url_registry

    @property
    def sistema_atual(self) -> str:
        """Retorna o identificador do sistema operacional do ambiente configurado."""
        return self._ambiente.sistema

    def _buscar_executavel_local(self, nome_base: str) -> Path | None:
        if self._ambiente.em_flatpak:
            return None
        no_path = self._ambiente.encontrar_no_path(nome_base)
        if no_path is not None:
            return no_path
        extensoes = (
            (".exe", ".cmd", ".bat", "") if self._ambiente.sistema.startswith("win") else ("",)
        )
        for pasta in self._ambiente.diretorios_busca_local():
            for ext in extensoes:
                candidato = pasta / f"{nome_base}{ext}"
                if candidato.is_file():
                    return candidato
        return None

    def detectar_agentes_locais(self) -> dict[str, tuple[Path, list[str]]]:
        """Detecta CLIs ACP já instalados localmente no sistema (retorna vazio no Flatpak)."""
        if self._ambiente.em_flatpak:
            return {}
        encontrados: dict[str, tuple[Path, list[str]]] = {}
        for agente_id, _nome, nomes_bin, args_padrao in _MAPA_DETECCAO_LOCAL:
            for nome_bin in nomes_bin:
                caminho = self._buscar_executavel_local(nome_bin)
                if caminho is not None:
                    encontrados[agente_id] = (caminho, list(args_padrao))
                    break
        return encontrados

    def _detectar_binario_gerenciado(
        self, agente_id: str, versao: str, cmd_binario: str
    ) -> Path | None:
        if not cmd_binario:
            return None
        pasta_agente = self.diretorio_agentes / agente_id / (versao or "latest")
        candidato = (pasta_agente / cmd_binario).resolve()
        if candidato.is_relative_to(pasta_agente.resolve()) and candidato.is_file():
            return candidato
        return None

    def _ler_cache_registry(self) -> dict[str, Any] | None:
        if not self.caminho_cache_registry.is_file():
            return None
        try:
            dados = json.loads(self.caminho_cache_registry.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return dados if isinstance(dados, dict) else None

    def _salvar_cache_registry(self, dados: dict[str, Any]) -> None:
        self.diretorio_agentes.mkdir(parents=True, exist_ok=True)
        tmp = self.caminho_cache_registry.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.caminho_cache_registry)

    def _montar_info_do_manifesto(
        self,
        entrada: dict[str, Any],
        chave_plat: str,
        locais: dict[str, tuple[Path, list[str]]],
    ) -> InfoAgenteAcp:
        agente_id = str(entrada.get("id") or "").strip()
        nome = str(entrada.get("name") or agente_id).strip()
        versao = str(entrada.get("version") or "").strip()
        descricao = str(entrada.get("description") or "").strip()
        dist_bruto = entrada.get("distribution")
        dist: dict[str, Any] = dist_bruto if isinstance(dist_bruto, dict) else {}

        bin_bruto = dist.get("binary")
        bin_map: dict[str, Any] = bin_bruto if isinstance(bin_bruto, dict) else {}
        bin_plat_bruto = bin_map.get(chave_plat)
        bin_plat: dict[str, Any] | None = (
            bin_plat_bruto if isinstance(bin_plat_bruto, dict) else None
        )
        url_bin = str(bin_plat.get("archive") or "").strip() if bin_plat else ""
        sha_bin = str(bin_plat.get("sha256") or "").strip().lower() if bin_plat else ""
        cmd_bin = str(bin_plat.get("cmd") or "").strip() if bin_plat else ""
        args_bin = [str(a) for a in (bin_plat.get("args") or [])] if bin_plat else []
        pode_instalar = bool(url_bin and sha_bin and cmd_bin)

        npx_bruto = dist.get("npx")
        npx_cfg: dict[str, Any] | None = npx_bruto if isinstance(npx_bruto, dict) else None
        pacote_npx = str(npx_cfg.get("package") or "").strip() if npx_cfg else ""
        args_npx = [str(a) for a in (npx_cfg.get("args") or [])] if npx_cfg else []

        uvx_bruto = dist.get("uvx")
        uvx_cfg: dict[str, Any] | None = uvx_bruto if isinstance(uvx_bruto, dict) else None
        pacote_uvx = str(uvx_cfg.get("package") or "").strip() if uvx_cfg else ""
        args_uvx = [str(a) for a in (uvx_cfg.get("args") or [])] if uvx_cfg else []

        instalado = False
        origem = ""
        comando = ""
        args: list[str] = []

        if agente_id in locais:
            caminho_local, args_locais = locais[agente_id]
            instalado = True
            origem = "local"
            comando = str(caminho_local)
            args = list(args_locais)
        else:
            bin_gerenciado = self._detectar_binario_gerenciado(agente_id, versao, cmd_bin)
            if bin_gerenciado is not None:
                instalado = True
                origem = "gerenciado"
                comando = str(bin_gerenciado)
                args = list(args_bin)

        return InfoAgenteAcp(
            id=agente_id,
            nome=nome,
            versao=versao,
            descricao=descricao,
            recomendado=(agente_id == ID_AGENTE_RECOMENDADO),
            instalado=instalado,
            origem_instalacao=origem,
            comando=comando,
            args=args,
            pode_instalar_binario=pode_instalar,
            url_binario=url_bin,
            sha256_binario=sha_bin,
            cmd_binario=cmd_bin,
            args_binario=args_bin,
            pacote_npx=pacote_npx,
            args_npx=args_npx,
            pacote_uvx=pacote_uvx,
            args_uvx=args_uvx,
        )

    def carregar_catalogo(
        self, *, forcar_atualizacao: bool = False
    ) -> tuple[list[InfoAgenteAcp], str | None]:
        """
        Carrega o catálogo consolidado (ACP Registry + detecção local), destacando o
        Google Antigravity em primeiro lugar. Em modo offline, usa cache local válido ou
        retorna apenas os agentes já detectados localmente acompanhado de aviso explícito.
        """
        locais = self.detectar_agentes_locais()
        chave_plat = chave_plataforma_registry(self._ambiente.sistema, self._ambiente.arquitetura)

        aviso: str | None = None
        manifesto: dict[str, Any] | None = None
        if not forcar_atualizacao:
            manifesto = self._ler_cache_registry()

        if manifesto is None:
            try:
                manifesto = self._cliente_http.obter_json(self.url_registry, timeout=10.0)
                self._salvar_cache_registry(manifesto)
            except Exception as exc:
                reportar_erro_acp(
                    exc,
                    etapa="acp.registry",
                    categoria_falha="rede_registry",
                    falha_rede_registry=True,
                )
                cache = self._ler_cache_registry()
                if cache is not None:
                    manifesto = cache
                    aviso = (
                        "Modo offline: exibindo catálogo em cache local "
                        "(não foi possível atualizar o ACP Registry)."
                    )
                else:
                    aviso = (
                        "Sem conexão com a internet para consultar o ACP Registry. "
                        "Exibindo apenas agentes já detectados localmente."
                    )

        agentes: list[InfoAgenteAcp] = []
        if manifesto is not None:
            for item in manifesto.get("agents", []):
                if not isinstance(item, dict) or not str(item.get("id") or "").strip():
                    continue
                agentes.append(self._montar_info_do_manifesto(item, chave_plat, locais))
        else:
            mapa_nomes = {aid: nome for aid, nome, _, _ in _MAPA_DETECCAO_LOCAL}
            for agente_id, (caminho, args) in locais.items():
                agentes.append(
                    InfoAgenteAcp(
                        id=agente_id,
                        nome=mapa_nomes.get(agente_id, agente_id),
                        recomendado=(agente_id == ID_AGENTE_RECOMENDADO),
                        instalado=True,
                        origem_instalacao="local",
                        comando=str(caminho),
                        args=list(args),
                    )
                )

        agentes.sort(key=lambda a: (not a.recomendado, not a.instalado, a.nome.lower()))
        return agentes, aviso

    def instalar_agente_binario(
        self,
        agente: InfoAgenteAcp,
        *,
        ao_progresso: Callable[[int, int], None] | None = None,
    ) -> Path:
        """
        Baixa o artefato oficial de um agente `binary`, verifica o SHA-256 estritamente,
        extrai em diretório seguro com proteção anti-path traversal e retorna o executável.
        """
        if not agente.pode_instalar_binario:
            raise ErroCatalogoAcp(
                f"O agente '{agente.nome}' não oferece binário nativo instalável nesta plataforma."
            )

        dir_tmp = self.diretorio_agentes / "_tmp" / uuid.uuid4().hex
        dir_tmp.mkdir(parents=True, exist_ok=True)
        nome_arquivo_url = Path(agente.url_binario.split("?", 1)[0]).name or "artefato"
        arquivo_baixado = dir_tmp / nome_arquivo_url
        dir_destino = self.diretorio_agentes / agente.id / (agente.versao or "latest")

        try:
            self._cliente_http.baixar_arquivo(
                agente.url_binario,
                arquivo_baixado,
                timeout=120.0,
                ao_progresso=ao_progresso,
            )
            hash_obtido = _calcular_sha256_arquivo(arquivo_baixado)
            if hash_obtido != agente.sha256_binario.lower():
                erro_hash = ErroIntegridadeAcp(
                    f"Falha na verificação SHA-256 do agente '{agente.id}'."
                )
                reportar_erro_acp(
                    erro_hash,
                    etapa="acp.instalacao.sha256",
                    agente_id=agente.id,
                    categoria_falha="sha256",
                )
                raise erro_hash

            dir_extracao = dir_tmp / "extracao"
            dir_extracao.mkdir(parents=True, exist_ok=True)
            nome_lower = nome_arquivo_url.lower()
            if nome_lower.endswith(".zip"):
                _extrair_zip_seguro(arquivo_baixado, dir_extracao)
            elif nome_lower.endswith((".tar.gz", ".tgz")):
                _extrair_targz_seguro(arquivo_baixado, dir_extracao)
            else:
                alvo_direto = _validar_caminho_confinado(dir_extracao, agente.cmd_binario)
                alvo_direto.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(arquivo_baixado, alvo_direto)

            executavel_extraido = _validar_caminho_confinado(dir_extracao, agente.cmd_binario)
            if not executavel_extraido.is_file():
                raise ErroIntegridadeAcp(
                    f"Executável declarado '{agente.cmd_binario}' não encontrado após extração."
                )

            if not self._ambiente.sistema.startswith("win"):
                executavel_extraido.chmod(0o755)

            if dir_destino.exists():
                shutil.rmtree(dir_destino)
            dir_destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(dir_extracao), str(dir_destino))
            return _validar_caminho_confinado(dir_destino, agente.cmd_binario)
        except ErroIntegridadeAcp:
            raise
        except Exception as exc:
            reportar_erro_acp(
                exc,
                etapa="acp.instalacao",
                agente_id=agente.id,
                categoria_falha="extracao",
            )
            raise ErroCatalogoAcp(
                f"Não foi possível instalar o agente '{agente.nome}': {exc}"
            ) from exc
        finally:
            shutil.rmtree(dir_tmp, ignore_errors=True)

    def resolver_execucao_agente(
        self,
        preferencias: PreferenciasIa,
        catalogo: Sequence[InfoAgenteAcp],
    ) -> ComandoAgenteResolvido:
        """Resolve o comando final de execução para o agente escolhido nas preferências."""
        if preferencias.agente_comando_customizado.strip():
            cmd, args, t_kwargs = preparar_comando_subprocesso(
                preferencias.agente_comando_customizado.strip(),
                preferencias.agente_args_customizados,
                sistema=self._ambiente.sistema,
            )
            return ComandoAgenteResolvido(
                agente_id="customizado",
                nome_exibicao="Agente Customizado",
                comando=cmd,
                args=args,
                transport_kwargs=t_kwargs,
            )

        alvo_id = preferencias.agente_selecionado_id.strip()
        if not alvo_id:
            raise ErroCatalogoAcp("Nenhum agente ACP está configurado.")

        agente = next((a for a in catalogo if a.id == alvo_id), None)
        if agente is None:
            raise ErroCatalogoAcp(f"Agente '{alvo_id}' não encontrado no catálogo disponível.")

        if agente.instalado and agente.comando:
            cmd, args, t_kwargs = preparar_comando_subprocesso(
                agente.comando,
                agente.args,
                sistema=self._ambiente.sistema,
            )
            return ComandoAgenteResolvido(
                agente_id=agente.id,
                nome_exibicao=agente.nome,
                comando=cmd,
                args=args,
                transport_kwargs=t_kwargs,
            )

        if agente.pacote_npx:
            npx = self._buscar_executavel_local("npx")
            if npx is not None:
                cmd, args, t_kwargs = preparar_comando_subprocesso(
                    str(npx),
                    ["-y", agente.pacote_npx, *agente.args_npx],
                    sistema=self._ambiente.sistema,
                )
                return ComandoAgenteResolvido(
                    agente_id=agente.id,
                    nome_exibicao=agente.nome,
                    comando=cmd,
                    args=args,
                    transport_kwargs=t_kwargs,
                )

        if agente.pacote_uvx:
            uvx = self._buscar_executavel_local("uvx")
            if uvx is not None:
                cmd, args, t_kwargs = preparar_comando_subprocesso(
                    str(uvx),
                    [agente.pacote_uvx, *agente.args_uvx],
                    sistema=self._ambiente.sistema,
                )
                return ComandoAgenteResolvido(
                    agente_id=agente.id,
                    nome_exibicao=agente.nome,
                    comando=cmd,
                    args=args,
                    transport_kwargs=t_kwargs,
                )

        raise ErroCatalogoAcp(f"O agente '{agente.nome}' não está instalado nesta máquina.")
