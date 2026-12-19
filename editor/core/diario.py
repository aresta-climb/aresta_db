# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import pickle
import re
from pathlib import Path
from typing import Any

from editor.core.imagem_anonimizada import gerar_webp_anonimizado

_CHAVE_VERSAO_MIGRACAO = "__ultima_migracao__"
_REGEX_ULTIMA_MIGRACAO = re.compile(r"^ultima_migracao:\s*(\d+)\s*$", re.MULTILINE)


class GerenciadorDiario:
    """
    Gerencia o diário de operações do croqui em dois níveis:
    - diario_pendente.bin: grava cada comando de alteração em tempo real (append-only).
    - diario_salvo.bin: consolidado após o salvamento bem-sucedido do croqui no Git.
    """

    def __init__(self, pasta_croqui: Path | str, apenas_pendente: bool = False) -> None:
        self.pasta_croqui: Path = Path(pasta_croqui)
        self.apenas_pendente: bool = apenas_pendente
        self.caminho_pendente: Path = self.pasta_croqui / "diario_pendente.bin"
        self.caminho_salvo: Path = self.pasta_croqui / "diario_salvo.bin"
        self._cache_salvo: list[dict[str, Any]] | None = None
        self._cache_pendente: list[dict[str, Any]] | None = None
        self._hook_flush: Any | None = None
        self._ultima_migracao: int | None = None

    def definir_ultima_migracao(self, ultima_migracao: int) -> None:
        """Define explicitamente o carimbo `ultima_migracao` aplicado às próximas gravações."""
        self._ultima_migracao = int(ultima_migracao)

    def _resolver_ultima_migracao_ativa(self) -> int | None:
        """Obtém `ultima_migracao` em cache ou inspeciona `croqui.yaml` do workspace se existir."""
        if self._ultima_migracao is not None:
            return self._ultima_migracao
        for candidato in (
            self.pasta_croqui / "database" / "croqui.yaml",
            self.pasta_croqui / "croqui.yaml",
        ):
            if candidato.is_file():
                texto = candidato.read_text(encoding="utf-8")
                match = _REGEX_ULTIMA_MIGRACAO.search(texto)
                if match:
                    self._ultima_migracao = int(match.group(1))
                    return self._ultima_migracao
        return None

    def _carimbar_versao(self, dados: dict[str, Any]) -> dict[str, Any]:
        versao = self._resolver_ultima_migracao_ativa()
        if versao is not None:
            return {**dados, _CHAVE_VERSAO_MIGRACAO: versao}
        return dict(dados)

    @staticmethod
    def _remover_carimbo_versao(dados: dict[str, Any]) -> dict[str, Any]:
        if _CHAVE_VERSAO_MIGRACAO not in dados:
            return dados
        return {k: v for k, v in dados.items() if k != _CHAVE_VERSAO_MIGRACAO}

    def validar_ou_invalidar_versao_migracao(self, ultima_migracao_esperada: int) -> bool:
        """
        Verifica se os comandos persistidos em `diario_salvo.bin` e `diario_pendente.bin`
        correspondem à `ultima_migracao_esperada`. Se houver divergência (versão anterior,
        posterior ou diário legado sem carimbo), invalida ambos os diários e retorna False.
        """
        esperada = int(ultima_migracao_esperada)
        registros = self._ler_arquivo_pickle_bruto(
            self.caminho_salvo
        ) + self._ler_arquivo_pickle_bruto(self.caminho_pendente)
        for reg in registros:
            versao_reg = reg.get(_CHAVE_VERSAO_MIGRACAO)
            versao_normalizada = versao_reg if isinstance(versao_reg, int) else 0
            if versao_normalizada != esperada:
                self.invalidar_historico_completo()
                self.definir_ultima_migracao(esperada)
                return False
        self.definir_ultima_migracao(esperada)
        return True

    @property
    def _comandos_anonimizados_cache(self) -> list[dict[str, Any]] | None:
        if self._cache_salvo is None and self._cache_pendente is None:
            return None
        salvos = self._cache_salvo or []
        pendentes = self._cache_pendente or []
        return salvos + pendentes

    @_comandos_anonimizados_cache.setter
    def _comandos_anonimizados_cache(self, valor: list[dict[str, Any]] | None) -> None:
        if valor is None:
            self._cache_salvo = None
            self._cache_pendente = None

    @staticmethod
    def _anonimizar_comando(cmd: dict[str, Any]) -> dict[str, Any]:
        cmd_copia = dict(cmd)
        for chave in ("bytes_antigo", "bytes_novo", "bytes_antigos", "bytes_novos", "img_bytes"):
            if chave in cmd_copia and isinstance(cmd_copia[chave], (bytes, bytearray)):
                cmd_copia[chave] = gerar_webp_anonimizado(bytes(cmd_copia[chave]))
        if isinstance(cmd_copia.get("imagens_removidas_ram"), dict):
            cmd_copia["imagens_removidas_ram"] = {
                k: gerar_webp_anonimizado(bytes(v)) if isinstance(v, (bytes, bytearray)) else v
                for k, v in cmd_copia["imagens_removidas_ram"].items()
            }
        if isinstance(cmd_copia.get("comandos"), list):
            cmd_copia["comandos"] = [
                GerenciadorDiario._anonimizar_comando(sub) if isinstance(sub, dict) else sub
                for sub in cmd_copia["comandos"]
            ]
        return cmd_copia

    @staticmethod
    def _converter_para_dict(comando_ou_dict: Any) -> dict[str, Any]:
        if hasattr(comando_ou_dict, "serializar"):
            res = comando_ou_dict.serializar(anonimizado=False)
            return dict(res) if isinstance(res, dict) else {}
        elif isinstance(comando_ou_dict, dict):
            return dict(comando_ou_dict)
        raise TypeError(f"Objeto inválido para gravação no diário: {type(comando_ou_dict)}")

    def gravar_comando_pendente(self, comando_ou_dict: Any) -> None:
        """Grava um comando serializado de forma append-only no diário pendente."""
        self.pasta_croqui.mkdir(parents=True, exist_ok=True)
        dados = self._remover_carimbo_versao(self._converter_para_dict(comando_ou_dict))

        with open(self.caminho_pendente, "ab") as f:
            pickle.dump(self._carimbar_versao(dados), f, protocol=5)

        if self._cache_pendente is not None:
            self._cache_pendente.append(self._anonimizar_comando(dados))

    def substituir_comandos_pendentes(self, comandos: list[Any]) -> None:
        """Substitui os comandos do diário pendente preservando intacto o cache de comandos salvos."""
        self.pasta_croqui.mkdir(parents=True, exist_ok=True)
        lista_dados: list[dict[str, Any]] = []
        for cmd in comandos:
            try:
                lista_dados.append(self._remover_carimbo_versao(self._converter_para_dict(cmd)))
            except TypeError:
                continue

        with open(self.caminho_pendente, "wb") as f:
            for dados in lista_dados:
                pickle.dump(self._carimbar_versao(dados), f, protocol=5)

        self._cache_pendente = [self._anonimizar_comando(dados) for dados in lista_dados]

    def tem_alteracoes_pendentes(self) -> bool:
        """Verifica se existem comandos não consolidados no diário pendente."""
        if callable(self._hook_flush):
            self._hook_flush()
        return self.caminho_pendente.exists() and self.caminho_pendente.stat().st_size > 0

    def ler_diario_pendente(self) -> list[dict[str, Any]]:
        """Lê todos os comandos do diário pendente de forma tolerante a falhas de final de arquivo."""
        if callable(self._hook_flush):
            self._hook_flush()
        return self._ler_arquivo_pickle(self.caminho_pendente)

    def ler_diario_salvo(self) -> list[dict[str, Any]]:
        """Lê todos os comandos do diário salvo consolidado."""
        return self._ler_arquivo_pickle(self.caminho_salvo)

    def consolidar_salvamento(self) -> None:
        """
        Transfere todos os comandos do diário pendente para o diário salvo (se não for apenas_pendente)
        e trunca o pendente. Chamado após salvamento e compilação com sucesso do croqui.
        """
        if not self.caminho_pendente.exists() or self.caminho_pendente.stat().st_size == 0:
            return

        recuos = 0
        if not self.apenas_pendente:
            comandos_pendentes = self.ler_diario_pendente()
            if comandos_pendentes:
                recuos = sum(
                    max(0, int(c.get("passos", 0)))
                    for c in comandos_pendentes
                    if isinstance(c, dict) and c.get("__controle_diario__") == "recuo_salvo"
                )
                comandos_reais = [
                    c
                    for c in comandos_pendentes
                    if not (isinstance(c, dict) and c.get("__controle_diario__") == "recuo_salvo")
                ]
                if recuos > 0:
                    salvos_atuais = self.ler_diario_salvo()
                    salvos_restantes = (
                        salvos_atuais[:-recuos] if recuos < len(salvos_atuais) else []
                    )
                    with open(self.caminho_salvo, "wb") as f_salvo:
                        for cmd in salvos_restantes + comandos_reais:
                            pickle.dump(self._carimbar_versao(cmd), f_salvo, protocol=5)
                elif comandos_reais:
                    with open(self.caminho_salvo, "ab") as f_salvo:
                        for cmd in comandos_reais:
                            pickle.dump(self._carimbar_versao(cmd), f_salvo, protocol=5)

        # Trunca o arquivo pendente para 0 bytes
        with open(self.caminho_pendente, "wb") as f_pendente:
            f_pendente.truncate(0)

        # Atualiza caches em memória
        if recuos == 0 and self._cache_salvo is not None and self._cache_pendente is not None:
            if not self.apenas_pendente:
                self._cache_salvo.extend(self._cache_pendente)
            self._cache_pendente = []
        else:
            self._cache_salvo = None
            self._cache_pendente = []

    def descartar_pendente(self) -> None:
        """Descarta e limpa todas as alterações pendentes não salvas, preservando o cache salvo."""
        self._cache_pendente = []
        if self.caminho_pendente.exists():
            with open(self.caminho_pendente, "wb") as f:
                f.truncate(0)

    def invalidar_historico_completo(self) -> None:
        """Invalida e limpa integralmente os diários salvo e pendente e seus caches em memória."""
        self.descartar_pendente()
        self._cache_salvo = []
        if self.caminho_salvo.exists():
            with open(self.caminho_salvo, "wb") as f:
                f.truncate(0)

    def exportar_diario_anonimizado(self, limite_comandos: int = 100) -> list[dict[str, Any]]:
        """
        Exporta uma lista dos comandos mais recentes com dados de imagem anonimizados (WebP dummy),
        ideal para anexo em relatórios de diagnóstico e telemetria.
        """
        if self._cache_salvo is None:
            comandos_salvos = self.ler_diario_salvo()
            self._cache_salvo = [self._anonimizar_comando(c) for c in comandos_salvos]

        if self._cache_pendente is None:
            comandos_pendentes = self.ler_diario_pendente()
            self._cache_pendente = [self._anonimizar_comando(c) for c in comandos_pendentes]

        todos_comandos = self._cache_salvo + self._cache_pendente
        return list(todos_comandos[-limite_comandos:])

    def _ler_arquivo_pickle_bruto(self, caminho: Path) -> list[dict[str, Any]]:
        """Lê todos os dicionários brutos (incluindo metadados internos) de um streaming pickle."""
        comandos: list[dict[str, Any]] = []
        if not caminho.exists() or caminho.stat().st_size == 0:
            return comandos

        with open(caminho, "rb") as f:
            while True:
                try:
                    comandos.append(pickle.load(f))
                except EOFError:
                    break
                except Exception as exc:
                    from editor.core.registro_log import obter_logger

                    # Final corrompido ou erro de deserialização; encerra preservando registros lidos
                    obter_logger("diario").warning(
                        "Registro corrompido ao ler diário %s: %s", caminho.name, exc
                    )
                    break
        return comandos

    def _ler_arquivo_pickle(self, caminho: Path) -> list[dict[str, Any]]:
        """Lê um arquivo de streaming de pickle até o fim, omitindo metadados internos de versão."""
        return [self._remover_carimbo_versao(c) for c in self._ler_arquivo_pickle_bruto(caminho)]
