# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import re
from collections import Counter
from collections.abc import Callable
from typing import Any

_PADRAO_IMAGEM_MARKDOWN = re.compile(r"!\[[^\]]*\]\(\s*(?:\./)?(imagens[/\\][^)\s\"']+)")
_CAMPOS_IMAGEM_DIRETOS = frozenset(
    {"caminho_imagem_mapa", "caminho_thumbnail", "caminho_imagem_capa"}
)


def _normalizar_caminho_imagem(caminho: str) -> str:
    norm = str(caminho).strip().replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return norm


def _extrair_imagens_de_texto_markdown(texto: str) -> list[str]:
    return [_normalizar_caminho_imagem(m.group(1)) for m in _PADRAO_IMAGEM_MARKDOWN.finditer(texto)]


def extrair_caminhos_imagens(msg: Any) -> list[str]:
    """
    Extrai recursivamente todos os caminhos relativos de imagens presentes
    em uma mensagem Protobuf ou ReadOnlyProxy (mapas, thumbnails, capas e links
    Markdown `![...](imagens/...)`).
    Retorna uma lista com os caminhos padronizados com barras normais '/'.
    """
    caminhos: list[str] = []
    if msg is None:
        return caminhos

    # Desembrulha caso seja ReadOnlyProxy
    msg_real = getattr(msg, "_obj", msg)

    # Campos de imagem conhecidos no schema do Croqui
    for campo_img in ("caminho_imagem_mapa", "caminho_thumbnail", "caminho_imagem_capa"):
        valor_campo = getattr(msg_real, campo_img, "")
        if valor_campo:
            caminhos.append(_normalizar_caminho_imagem(valor_campo))

    # Percorre recursivamente campos compostos, listas repeated e textos Markdown
    if hasattr(msg_real, "ListFields"):
        for descriptor, valor in msg_real.ListFields():
            if descriptor.type == descriptor.TYPE_MESSAGE:
                if isinstance(valor, (list, tuple)) or hasattr(valor, "extend"):
                    for item in valor:
                        caminhos.extend(extrair_caminhos_imagens(item))
                else:
                    caminhos.extend(extrair_caminhos_imagens(valor))
            elif (
                descriptor.type == descriptor.TYPE_STRING
                and descriptor.name not in _CAMPOS_IMAGEM_DIRETOS
            ):
                if isinstance(valor, str):
                    caminhos.extend(_extrair_imagens_de_texto_markdown(valor))
                else:
                    for item_str in valor:
                        caminhos.extend(_extrair_imagens_de_texto_markdown(str(item_str)))

    return caminhos


def imagem_esta_referenciada_no_croqui(croqui_raiz: Any, caminho_relativo: str) -> bool:
    """Retorna True se `caminho_relativo` ainda possui ao menos uma referência no croqui."""
    if croqui_raiz is None or not caminho_relativo:
        return False
    alvo = _normalizar_caminho_imagem(caminho_relativo)
    return bool(alvo and alvo in extrair_caminhos_imagens(croqui_raiz))


def obter_imagens_orfas_ao_remover(
    croqui_raiz: Any,
    item_removido: Any,
    imagens_em_ram: dict[str, bytes] | None = None,
    *,
    resolvedor_bytes: Callable[[str], bytes | None] | None = None,
) -> dict[str, bytes]:
    """
    Calcula quais imagens (em memória RAM e/ou em disco via `resolvedor_bytes`) se tornarão
    órfãs caso o `item_removido` seja excluído de `croqui_raiz`.
    Retorna um dicionário {caminho_imagem: bytes} apenas das imagens cuja remoção
    deixará o croqui sem nenhuma outra referência ativa (mapas, capas, thumbnails ou Markdown).
    """
    ram_efetiva = imagens_em_ram or {}
    if (
        croqui_raiz is None
        or item_removido is None
        or (not ram_efetiva and resolvedor_bytes is None)
    ):
        return {}

    caminhos_removidos = extrair_caminhos_imagens(item_removido)
    if not caminhos_removidos:
        return {}

    candidatos_bytes: dict[str, bytes] = {}
    for caminho in dict.fromkeys(caminhos_removidos):
        dados = ram_efetiva.get(caminho)
        if dados is None and resolvedor_bytes is not None:
            dados = resolvedor_bytes(caminho)
        if dados is not None:
            candidatos_bytes[caminho] = dados

    if not candidatos_bytes:
        return {}

    # Contagem global de referências no croqui
    todos_caminhos_croqui = extrair_caminhos_imagens(croqui_raiz)
    contagem_croqui = Counter(todos_caminhos_croqui)
    contagem_removidos = Counter(caminhos_removidos)

    imagens_orfas: dict[str, bytes] = {}
    for caminho, dados in candidatos_bytes.items():
        # Se todas as ocorrências do caminho pertencem ao item sendo removido
        if contagem_croqui[caminho] <= contagem_removidos[caminho]:
            imagens_orfas[caminho] = dados

    return imagens_orfas
