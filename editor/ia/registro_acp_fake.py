# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Biblioteca test-only de Fakes determinísticos para o ACP Registry e ambiente do sistema."""

from __future__ import annotations

import hashlib
import io
import tarfile
import zipfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any


def sha256_bytes(conteudo: bytes) -> str:
    """Calcula o digest hexadecimal SHA-256 de um bloco de bytes."""
    return hashlib.sha256(conteudo).hexdigest()


def criar_zip_bytes(arquivos: Mapping[str, bytes]) -> bytes:
    """Gera um arquivo `.zip` em memória contendo o mapeamento `caminho -> bytes`."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for caminho, dados in arquivos.items():
            zf.writestr(caminho, dados)
    return buf.getvalue()


def criar_targz_bytes(arquivos: Mapping[str, bytes]) -> bytes:
    """Gera um arquivo `.tar.gz` em memória contendo o mapeamento `caminho -> bytes`."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for caminho, dados in arquivos.items():
            info = tarfile.TarInfo(name=caminho)
            info.size = len(dados)
            tf.addfile(info, io.BytesIO(dados))
    return buf.getvalue()


class RegistroAcpFake:
    """Fake determinístico em memória para consultas e downloads do ACP Registry."""

    def __init__(
        self,
        *,
        manifesto: dict[str, Any] | None = None,
        arquivos_por_url: Mapping[str, bytes] | None = None,
        erro_json: Exception | None = None,
        erro_download: Exception | None = None,
    ) -> None:
        self.manifesto: dict[str, Any] = dict(manifesto or {"version": "1.0.0", "agents": []})
        self.arquivos_por_url: dict[str, bytes] = dict(arquivos_por_url or {})
        self.erro_json: Exception | None = erro_json
        self.erro_download: Exception | None = erro_download
        self.urls_consultadas: list[str] = []
        self.downloads_realizados: list[str] = []

    def obter_json(self, url: str, timeout: float = 10.0) -> dict[str, Any]:
        _ = timeout
        self.urls_consultadas.append(url)
        if self.erro_json is not None:
            raise self.erro_json
        return dict(self.manifesto)

    def baixar_arquivo(
        self,
        url: str,
        destino: Path,
        timeout: float = 60.0,
        ao_progresso: Callable[[int, int], None] | None = None,
    ) -> None:
        _ = timeout
        self.downloads_realizados.append(url)
        if self.erro_download is not None:
            raise self.erro_download
        if url not in self.arquivos_por_url:
            raise FileNotFoundError(f"Artefato não registrado no RegistroAcpFake: {url}")
        dados = self.arquivos_por_url[url]
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(dados)
        if ao_progresso is not None:
            ao_progresso(len(dados), len(dados))


class AmbienteSistemaAcpFake:
    """Fake determinístico de sistema operacional, arquitetura, Flatpak e executáveis locais."""

    def __init__(
        self,
        *,
        sistema: str = "linux",
        arquitetura: str = "x86_64",
        em_flatpak: bool = False,
        executaveis_path: Mapping[str, Path] | None = None,
        diretorios_busca: Sequence[Path] | None = None,
    ) -> None:
        self.sistema: str = sistema
        self.arquitetura: str = arquitetura
        self.em_flatpak: bool = em_flatpak
        self._executaveis_path: dict[str, Path] = dict(executaveis_path or {})
        self._diretorios_busca: list[Path] = list(diretorios_busca or [])

    def encontrar_no_path(self, nome: str) -> Path | None:
        return self._executaveis_path.get(nome)

    def diretorios_busca_local(self) -> list[Path]:
        return list(self._diretorios_busca)
