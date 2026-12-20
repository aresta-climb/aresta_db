# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Persistência atômica das preferências do assistente de IA embutido no Editor Aresta."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from editor.core.storage import obter_diretorio_base_app

NOME_ARQUIVO_PREFERENCIAS_IA = "preferencias_ia.json"


class ErroPreferenciasIa(ValueError):
    """Exceção levantada quando o arquivo de preferências de IA está inválido ou corrompido."""


@dataclass(frozen=True)
class PreferenciasIa:
    """Preferências do painel e do agente ACP persistidas por usuário."""

    painel_agente_visivel: bool = True
    agente_selecionado_id: str = ""
    agente_comando_customizado: str = ""
    agente_args_customizados: list[str] = field(default_factory=list)
    modelo_preferido: str = ""

    def possui_agente_configurado(self) -> bool:
        """Indica se o usuário já escolheu um agente do catálogo ou um comando customizado."""
        return bool(self.agente_selecionado_id.strip() or self.agente_comando_customizado.strip())


class RepositorioPreferenciasIa:
    """Lê e grava `preferencias_ia.json` de forma atômica no diretório de dados do Editor."""

    def __init__(self, diretorio_base: Path | None = None) -> None:
        base = diretorio_base if diretorio_base is not None else obter_diretorio_base_app()
        self.caminho_arquivo: Path = base / NOME_ARQUIVO_PREFERENCIAS_IA

    def carregar(self) -> PreferenciasIa:
        """Carrega as preferências persistidas ou retorna os valores padrão se ausente."""
        if not self.caminho_arquivo.exists():
            return PreferenciasIa()

        texto = self.caminho_arquivo.read_text(encoding="utf-8")
        try:
            bruto = json.loads(texto)
        except json.JSONDecodeError as exc:
            raise ErroPreferenciasIa(
                f"Arquivo de preferências de IA contém JSON inválido: {exc}"
            ) from exc

        if not isinstance(bruto, dict):
            raise ErroPreferenciasIa(
                "Arquivo de preferências de IA deve conter um objeto JSON na raiz."
            )

        args_brutos = bruto.get("agente_args_customizados", [])
        if not isinstance(args_brutos, list) or not all(isinstance(a, str) for a in args_brutos):
            raise ErroPreferenciasIa(
                "Campo 'agente_args_customizados' deve ser uma lista de strings."
            )

        return PreferenciasIa(
            painel_agente_visivel=bool(bruto.get("painel_agente_visivel", True)),
            agente_selecionado_id=str(bruto.get("agente_selecionado_id") or "").strip(),
            agente_comando_customizado=str(bruto.get("agente_comando_customizado") or "").strip(),
            agente_args_customizados=list(args_brutos),
            modelo_preferido=str(bruto.get("modelo_preferido") or "").strip(),
        )

    def salvar(self, preferencias: PreferenciasIa) -> None:
        """Persiste as preferências em disco de forma atômica."""
        self.caminho_arquivo.parent.mkdir(parents=True, exist_ok=True)
        conteudo = json.dumps(
            {
                "painel_agente_visivel": bool(preferencias.painel_agente_visivel),
                "agente_selecionado_id": preferencias.agente_selecionado_id.strip(),
                "agente_comando_customizado": preferencias.agente_comando_customizado.strip(),
                "agente_args_customizados": list(preferencias.agente_args_customizados),
                "modelo_preferido": preferencias.modelo_preferido.strip(),
            },
            indent=2,
            ensure_ascii=False,
        )
        arquivo_tmp = self.caminho_arquivo.with_suffix(".json.tmp")
        arquivo_tmp.write_text(conteudo + "\n", encoding="utf-8")
        arquivo_tmp.replace(self.caminho_arquivo)

    def definir_painel_visivel(self, visivel: bool) -> PreferenciasIa:
        """Atualiza apenas a preferência de visibilidade do painel preservando os demais campos."""
        atual = self.carregar()
        nova = PreferenciasIa(
            painel_agente_visivel=bool(visivel),
            agente_selecionado_id=atual.agente_selecionado_id,
            agente_comando_customizado=atual.agente_comando_customizado,
            agente_args_customizados=list(atual.agente_args_customizados),
            modelo_preferido=atual.modelo_preferido,
        )
        self.salvar(nova)
        return nova
