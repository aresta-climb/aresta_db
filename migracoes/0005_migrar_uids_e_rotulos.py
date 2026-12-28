# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Migração 0005: Migração para UIDs universais (Pure NanoID 14c) e rótulos.

Esta migração delega o saneamento contínuo e a injeção de UIDs estáveis
para a biblioteca pura gerenciar_uids_lib.
"""

import logging
from pathlib import Path

from editor.core.serializacao_util import (
    carregar_yaml,
    escrever_texto_se_modificado,
    serializar_yaml,
)
from scripts.gerenciar_uids_lib import (
    gerar_uid,
    sanear_uids_croqui,
    validar_uid,
)

logger = logging.getLogger(__name__)

# Migração com escopo restrito aos arquivos de dados internos (database/ e croquis).
# Não incrementa a versão pública de serving consumida pelo aplicativo móvel (mantém v4).
AFETA_VERSAO_SERVING: bool = False
MIGRATION_ID: int = 5


def migrar(pico_path: Path) -> None:
    """Ponto de entrada da migração 0005 invocado pelo motor de migrações."""
    sanear_uids_croqui(pico_path)

    # Compatibilidade histórica da migração 0005 (executa antes da 0008):
    # garante UIDs como primeira chave em 'botoes' legados de croquis ainda na versão 4.
    croqui_yaml_path = pico_path / "croqui.yaml"
    if not croqui_yaml_path.exists():
        return
    try:
        dados = carregar_yaml(croqui_yaml_path.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Falha ao ler croqui.yaml em %s na migração 0005: %s", pico_path, exc)
        return
    if not isinstance(dados, dict) or not isinstance(dados.get("botoes"), list):
        return

    modificado = False
    for idx, botao in enumerate(dados["botoes"]):
        if not isinstance(botao, dict):
            continue
        uid_atual = botao.get("uid")
        if not validar_uid(uid_atual) or list(botao.keys())[0] != "uid":
            uid_final = uid_atual if validar_uid(uid_atual) else gerar_uid()
            novo_botao = {"uid": uid_final}
            for k, v in botao.items():
                if k != "uid":
                    novo_botao[k] = v
            dados["botoes"][idx] = novo_botao
            modificado = True
    if modificado:
        escrever_texto_se_modificado(
            croqui_yaml_path,
            serializar_yaml(dados, incluir_cabecalho_spdx=True),
        )
