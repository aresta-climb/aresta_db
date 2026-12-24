# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Flags de linha de comando para funcionalidades experimentais do Editor Aresta.

Mantém recursos ainda em amadurecimento (ACP, Traduções e Navegação) desabilitados
por padrão em releases estáveis, permitindo ativá-los individualmente ou em conjunto
via linha de comando tanto no modo gráfico quanto no modo headless.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

FLAG_HABILITAR_ACP = "--habilitar-acp"
FLAG_HABILITAR_TRADUCOES = "--habilitar-traducoes"
FLAG_HABILITAR_NAVEGACAO = "--habilitar-navegacao"
FLAG_HABILITAR_EXPERIMENTAIS = "--habilitar-experimentais"


@dataclass(frozen=True)
class FlagsExperimentais:
    """Configuração imutável de recursos experimentais habilitados na sessão.

    Por padrão todos os recursos experimentais iniciam desabilitados (`False`) para
    proteger releases públicos de fluxos ainda em estabilização.
    """

    acp: bool = False
    traducoes: bool = False
    navegacao: bool = False

    @classmethod
    def todas_habilitadas(cls) -> FlagsExperimentais:
        """Retorna uma instância com todos os recursos experimentais ativados."""
        return cls(acp=True, traducoes=True, navegacao=True)

    def campos_ocultos_croqui(self) -> frozenset[str]:
        """Retorna os campos de `Croqui` que devem ficar ocultos na UI e no MCP."""
        ocultos: set[str] = set()
        if not self.traducoes:
            ocultos.add("idioma_original")
        if not self.navegacao:
            ocultos.add("mapa_navegacao")
        return frozenset(ocultos)


def interpretar_flags_experimentais_cli(
    argumentos: Sequence[str],
) -> tuple[FlagsExperimentais, list[str]]:
    """Extrai flags experimentais dos argumentos de CLI preservando os demais itens.

    Retorna a tupla `(flags, argumentos_restantes)` na ordem original dos argumentos
    não consumidos, permitindo combinar livremente `--habilitar-acp`,
    `--habilitar-traducoes`, `--habilitar-navegacao` e `--habilitar-experimentais`
    com `--headless`, `--smoke-test` e caminhos de croquis.
    """
    acp = False
    traducoes = False
    navegacao = False
    restantes: list[str] = []

    for arg in argumentos:
        if arg == FLAG_HABILITAR_ACP:
            acp = True
        elif arg == FLAG_HABILITAR_TRADUCOES:
            traducoes = True
        elif arg == FLAG_HABILITAR_NAVEGACAO:
            navegacao = True
        elif arg == FLAG_HABILITAR_EXPERIMENTAIS:
            acp = True
            traducoes = True
            navegacao = True
        else:
            restantes.append(arg)

    return FlagsExperimentais(acp=acp, traducoes=traducoes, navegacao=navegacao), restantes
