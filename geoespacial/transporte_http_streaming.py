# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Transporte HTTP em streaming com descompressão incremental, failover e cancelamento cooperativo."""

from __future__ import annotations

import contextlib
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections.abc import Callable, Sequence
from typing import Any

import brotli  # type: ignore[import-untyped]
import zstandard

USER_AGENT_GEOESPACIAL = "ArestaClimbEditor/1.0 (+https://arestaclimb.com)"
ACCEPT_ENCODING_PADRAO = "zstd, br, gzip, deflate"


class ErroOperacaoGeoespacialCancelada(RuntimeError):
    """Exceção levantada quando uma transferência geoespacial em streaming é cancelada."""


def criar_descompressor_streaming(
    content_encoding: str,
) -> tuple[Callable[[bytes], bytes], Callable[[], bytes]]:
    """Retorna `(descomprimir_bloco, finalizar)` para o `Content-Encoding` informado."""
    codificacao = content_encoding.strip().lower()
    if codificacao == "zstd":
        obj_zstd = zstandard.ZstdDecompressor().decompressobj()
        return obj_zstd.decompress, obj_zstd.flush
    if codificacao == "br":
        obj_br = brotli.Decompressor()
        return obj_br.process, (lambda: b"")
    if codificacao == "gzip":
        obj_gzip = zlib.decompressobj(16 + zlib.MAX_WBITS)
        return obj_gzip.decompress, obj_gzip.flush
    if codificacao == "deflate":
        obj_deflate = zlib.decompressobj()
        return obj_deflate.decompress, obj_deflate.flush
    return (lambda b: b), (lambda: b"")


class TransporteHttpStreaming:
    """Executa requisições HTTP lendo em blocos com descompressão em streaming e failover."""

    def __init__(
        self,
        *,
        user_agent: str = USER_AGENT_GEOESPACIAL,
        accept_encoding: str = ACCEPT_ENCODING_PADRAO,
        tamanho_bloco: int = 65536,
        abridor_url: Callable[..., Any] | None = None,
    ) -> None:
        self.user_agent = user_agent
        self.accept_encoding = accept_encoding
        self.tamanho_bloco = tamanho_bloco
        self.abridor_url: Callable[..., Any] = abridor_url or urllib.request.urlopen

    def requisitar_bytes(
        self,
        urls_espelhos: Sequence[str],
        *,
        metodo: str = "GET",
        corpo: bytes | None = None,
        cabecalhos: dict[str, str] | None = None,
        timeout_segundos: float = 60.0,
        ao_progresso: Callable[[str, int, int], None] | None = None,
        verificador_cancelamento: Callable[[], bool] | None = None,
        ao_limpar_espelho: Callable[[str], None] | None = None,
        rotulo_operacao: str = "dados",
        nome_servico: str | None = None,
    ) -> bytes:
        """
        Requisita e descomprime em streaming o payload do primeiro espelho disponível.

        Emite `(mensagem, bytes_comprimidos_recebidos, indice_espelho)` em `ao_progresso`
        e verifica `verificador_cancelamento` antes da conexão e após cada bloco lido.
        """
        if not urls_espelhos:
            raise ValueError("Pelo menos um espelho HTTP deve ser fornecido.")

        ultimo_erro: Exception | None = None
        for idx, url in enumerate(urls_espelhos):
            if verificador_cancelamento is not None and verificador_cancelamento():
                raise ErroOperacaoGeoespacialCancelada("Operação geoespacial cancelada.")

            host = urllib.parse.urlparse(url).netloc or url
            if ao_progresso is not None:
                ao_progresso(f"Aguardando resposta de {host}...", 0, idx)

            headers_req = {
                "User-Agent": self.user_agent,
                "Accept-Encoding": self.accept_encoding,
            }
            if cabecalhos:
                headers_req.update(cabecalhos)

            requisicao = urllib.request.Request(
                url,
                data=corpo,
                headers=headers_req,
                method=metodo,
            )
            abriu_stream = False
            try:
                with contextlib.closing(
                    self.abridor_url(requisicao, timeout=float(timeout_segundos))
                ) as resposta:
                    abriu_stream = True
                    headers_resp = getattr(resposta, "headers", None) or {}
                    codificacao = str(headers_resp.get("Content-Encoding", "") or "")
                    descomprimir, finalizar = criar_descompressor_streaming(codificacao)

                    blocos: list[bytes] = []
                    total_bytes = 0
                    while True:
                        if verificador_cancelamento is not None and verificador_cancelamento():
                            raise ErroOperacaoGeoespacialCancelada(
                                "Operação geoespacial cancelada."
                            )
                        bloco = resposta.read(self.tamanho_bloco)
                        if not bloco:
                            break
                        blocos.append(descomprimir(bloco))
                        total_bytes += len(bloco)
                        if ao_progresso is not None:
                            mb = total_bytes / (1024.0 * 1024.0)
                            ao_progresso(
                                f"Recebendo {rotulo_operacao} de {host} ({mb:.1f} MB)...",
                                total_bytes,
                                idx,
                            )
                    blocos.append(finalizar())
                    return b"".join(blocos)
            except ErroOperacaoGeoespacialCancelada:
                if abriu_stream and ao_limpar_espelho is not None:
                    ao_limpar_espelho(url)
                raise
            except urllib.error.HTTPError as erro:
                detalhe = erro.read().decode("utf-8", errors="replace")
                alvo_msg = f"na {nome_servico}" if nome_servico else f"em {host}"
                ultimo_erro = RuntimeError(f"Erro HTTP {erro.code} {alvo_msg}: {detalhe}")
                motivo_failover = f"HTTP {erro.code}"
            except (urllib.error.URLError, TimeoutError, OSError) as erro:
                if ao_limpar_espelho is not None:
                    ao_limpar_espelho(url)
                ultimo_erro = RuntimeError(f"Falha de conexão ({url}): {erro}")
                motivo_failover = str(erro)

            if idx + 1 < len(urls_espelhos) and ao_progresso is not None:
                ao_progresso(
                    f"Falha em {host} ({motivo_failover}), tentando próximo espelho...",
                    0,
                    idx,
                )

        assert ultimo_erro is not None
        raise ultimo_erro
