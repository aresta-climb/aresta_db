# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca test-only de Fake determinístico em memória para o cliente S3/R2.
Segue o Princípio V do AGENTS.md (Fidelidade de Produção e Fakes Determinísticos).
"""

from __future__ import annotations

import io
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from botocore.exceptions import ClientError


class ErroOperacaoR2Fake(ClientError):  # type: ignore[misc]
    """Exceção determinística lançada pelo ClienteR2Fake compatível com botocore ClientError."""

    def __init__(
        self,
        mensagem: str,
        codigo: str = "InternalError",
        operacao: str = "OperacaoR2",
    ) -> None:
        super().__init__(
            {"Error": {"Code": codigo, "Message": mensagem}},
            operacao,
        )


@dataclass(frozen=True)
class ObjetoR2EmMemoria:
    """Representa um objeto armazenado no bucket falso em memória."""

    conteudo: bytes
    tipo_conteudo: str


class ClienteR2Fake:
    """
    Fake determinístico em memória compatível com a interface S3 do boto3 utilizada
    pelas rotinas de publicação e limpeza do serving.
    """

    def __init__(self) -> None:
        self._buckets: dict[str, dict[str, ObjetoR2EmMemoria]] = {}
        self._falhas_configuradas: dict[tuple[str, str | None], tuple[str, str]] = {}
        self._lock = threading.Lock()
        self.historico_uploads: list[str] = []

    def configurar_falha(
        self,
        nome_operacao: str,
        mensagem: str,
        codigo: str = "InternalError",
        chave: str | None = None,
    ) -> None:
        """Configura uma operação (opcionalmente restrita a uma chave) para lançar erro."""
        self._falhas_configuradas[(nome_operacao, chave)] = (mensagem, codigo)

    def limpar_falhas(self) -> None:
        """Remove todas as falhas simuladas configuradas."""
        self._falhas_configuradas.clear()

    def _verificar_falha(self, nome_operacao: str, chave: str | None = None) -> None:
        if chave is not None and (nome_operacao, chave) in self._falhas_configuradas:
            mensagem, codigo = self._falhas_configuradas[(nome_operacao, chave)]
            raise ErroOperacaoR2Fake(mensagem, codigo=codigo, operacao=nome_operacao)
        if (nome_operacao, None) in self._falhas_configuradas:
            mensagem, codigo = self._falhas_configuradas[(nome_operacao, None)]
            raise ErroOperacaoR2Fake(mensagem, codigo=codigo, operacao=nome_operacao)

    def put_object(
        self,
        *,
        Bucket: str,
        Key: str,
        Body: bytes | str,
        ContentType: str = "application/octet-stream",
        **_: Any,
    ) -> dict[str, Any]:
        """Armazena um objeto em memória sob o bucket e chave informados."""
        self._verificar_falha("put_object", Key)
        dados = Body.encode("utf-8") if isinstance(Body, str) else bytes(Body)
        with self._lock:
            objetos = self._buckets.setdefault(Bucket, {})
            objetos[Key] = ObjetoR2EmMemoria(conteudo=dados, tipo_conteudo=ContentType)
        return {"ETag": f'"{len(dados)}"'}

    def upload_file(
        self,
        Filename: str,
        Bucket: str,
        Key: str,
        ExtraArgs: dict[str, Any] | None = None,
        **_: Any,
    ) -> None:
        """Lê um arquivo local real e armazena seu conteúdo e ContentType no bucket em memória."""
        self._verificar_falha("upload_file", Key)
        dados = Path(Filename).read_bytes()
        tipo_conteudo = (
            str(ExtraArgs.get("ContentType", "application/octet-stream"))
            if ExtraArgs
            else "application/octet-stream"
        )
        with self._lock:
            objetos = self._buckets.setdefault(Bucket, {})
            objetos[Key] = ObjetoR2EmMemoria(conteudo=dados, tipo_conteudo=tipo_conteudo)
            self.historico_uploads.append(Key)

    def get_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:
        """Recupera um objeto armazenado em memória ou lança ClientError NoSuchKey."""
        self._verificar_falha("get_object", Key)
        with self._lock:
            objetos = self._buckets.get(Bucket, {})
            if Key not in objetos:
                raise ErroOperacaoR2Fake(
                    f"Objeto não encontrado: {Bucket}/{Key}",
                    codigo="NoSuchKey",
                    operacao="GetObject",
                )
            obj = objetos[Key]
        return {
            "Body": io.BytesIO(obj.conteudo),
            "ContentType": obj.tipo_conteudo,
            "ContentLength": len(obj.conteudo),
        }

    def list_objects_v2(
        self,
        *,
        Bucket: str,
        Prefix: str = "",
        **_: Any,
    ) -> dict[str, Any]:
        """Lista objetos armazenados em memória filtrados por prefixo."""
        self._verificar_falha("list_objects_v2")
        with self._lock:
            objetos = self._buckets.get(Bucket, {})
            chaves_filtradas = sorted(k for k in objetos if k.startswith(Prefix))
            if not chaves_filtradas:
                return {"KeyCount": 0}
            conteudo = [{"Key": k, "Size": len(objetos[k].conteudo)} for k in chaves_filtradas]
        return {
            "KeyCount": len(chaves_filtradas),
            "Contents": conteudo,
        }

    def delete_objects(
        self,
        *,
        Bucket: str,
        Delete: dict[str, list[dict[str, str]]],
        **_: Any,
    ) -> dict[str, Any]:
        """Remove um lote de objetos do bucket em memória."""
        self._verificar_falha("delete_objects")
        removidos: list[dict[str, str]] = []
        with self._lock:
            objetos = self._buckets.setdefault(Bucket, {})
            for item in Delete.get("Objects", []):
                chave = item["Key"]
                objetos.pop(chave, None)
                removidos.append({"Key": chave})
        return {"Deleted": removidos}

    def obter_conteudo(self, bucket: str, chave: str) -> bytes | None:
        """Método auxiliar de inspeção para testes retornando os bytes brutos ou None."""
        with self._lock:
            obj = self._buckets.get(bucket, {}).get(chave)
            return obj.conteudo if obj is not None else None

    def obter_tipo_conteudo(self, bucket: str, chave: str) -> str | None:
        """Método auxiliar de inspeção para testes retornando o Content-Type ou None."""
        with self._lock:
            obj = self._buckets.get(bucket, {}).get(chave)
            return obj.tipo_conteudo if obj is not None else None

    def listar_chaves(self, bucket: str, prefixo: str = "") -> list[str]:
        """Retorna todas as chaves armazenadas no bucket iniciadas pelo prefixo."""
        with self._lock:
            objetos = self._buckets.get(bucket, {})
            return sorted(k for k in objetos if k.startswith(prefixo))
