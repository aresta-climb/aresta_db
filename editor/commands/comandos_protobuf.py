# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from typing import Any

from google.protobuf.message import Message
from PySide6.QtGui import QUndoCommand

from editor.core.registro_log import obter_logger
from editor.models.croqui_model import CroquiModel
from editor.models.readonly_proxy import _copia_segura

logger = obter_logger("comandos_protobuf")


def _clonar_traducoes_removidas(
    traducoes: dict[str, dict[str, dict[str, dict[str, str]]]] | None,
) -> dict[str, dict[str, dict[str, dict[str, str]]]]:
    if not traducoes:
        return {}
    return {
        idioma: {
            uid: {campo: dict(entrada) for campo, entrada in campos.items()}
            for uid, campos in entidades.items()
        }
        for idioma, entidades in traducoes.items()
    }


def _serializar_traducoes_removidas(
    traducoes: dict[str, dict[str, dict[str, dict[str, str]]]],
    *,
    anonimizado: bool = False,
) -> dict[str, dict[str, dict[str, dict[str, str]]]]:
    if not anonimizado:
        return _clonar_traducoes_removidas(traducoes)
    return {
        idioma: {
            uid: {
                campo: {
                    "texto": f"<str len={len(str(entrada.get('texto', '')))}>",
                    "hash_origem": str(entrada.get("hash_origem", "")),
                    "origem": str(entrada.get("origem", "humano")),
                }
                for campo, entrada in campos.items()
            }
            for uid, campos in entidades.items()
        }
        for idioma, entidades in traducoes.items()
    }


def _remover_traducoes_em_memoria(
    model: Any,
    traducoes: dict[str, dict[str, dict[str, dict[str, str]]]],
) -> None:
    if not traducoes:
        return
    for idioma, entidades in sorted(traducoes.items()):
        mutacoes = [
            (uid, campo, None)
            for uid, campos in sorted(entidades.items())
            for campo in sorted(campos.keys())
        ]
        model.aplicar_lote_traducoes_memoria(idioma, mutacoes)


def _restaurar_traducoes_em_memoria(
    model: Any,
    traducoes: dict[str, dict[str, dict[str, dict[str, str]]]],
) -> None:
    if not traducoes:
        return
    from editor.core.traducoes_croqui import EntradaTraducao

    for idioma, entidades in sorted(traducoes.items()):
        mutacoes = [
            (
                uid,
                campo,
                EntradaTraducao(
                    texto=str(entrada["texto"]),
                    hash_origem=str(entrada["hash_origem"]),
                    origem=str(entrada["origem"]),
                ),
            )
            for uid, campos in sorted(entidades.items())
            for campo, entrada in sorted(campos.items())
        ]
        model.aplicar_lote_traducoes_memoria(idioma, mutacoes)


class MensagemAlvoNaoEncontradaError(LookupError):
    """Exceção levantada quando uma mensagem do Protobuf não pode ser encontrada ou resolvida na árvore ativa do croqui."""

    pass


def garantir_uids_em_mensagem(msg: Any) -> str:
    """
    Garante recursivamente que `msg` e todas as suas submensagens ativas possuam
    um `uid` NanoID (14 caracteres Base62) preenchido quando o seu `DESCRIPTOR`
    definir o campo `uid`.

    Preserva qualquer `uid` já preenchido, atua in-place sobre `msg` (desembrulhando
    `ReadOnlyProxy` se necessário) e evita ativar submensagens singulares vazias
    (`HasField` / variantes inativas de `oneof`), exceto `.conteudo` em `ArquivoSetor`
    e `ArquivoGrupo` quando `WhichOneof("arquivo") != "caminho"`.

    Retorna o `uid` principal de `msg` (ou o primeiro `uid` encontrado na sua
    subárvore ativa de `oneof`), ou `""` caso não haja `uid`.
    """
    from editor.models.readonly_proxy import ReadOnlyProxy

    if isinstance(msg, ReadOnlyProxy):
        msg = object.__getattribute__(msg, "_obj")

    if not hasattr(msg, "DESCRIPTOR"):
        return ""

    from scripts.gerenciar_uids_lib import gerar_uid

    uid_principal = ""
    desc = msg.DESCRIPTOR
    if "uid" in desc.fields_by_name:
        uid_atual = str(getattr(msg, "uid", "") or "").strip()
        if not uid_atual:
            uid_atual = gerar_uid()
            msg.uid = uid_atual
        uid_principal = uid_atual

    for field_desc in desc.fields:
        if getattr(field_desc, "type", None) != 11:
            continue

        eh_repeated = getattr(field_desc, "label", None) == 3 or getattr(
            field_desc, "is_repeated", False
        )
        if eh_repeated:
            for item in getattr(msg, field_desc.name):
                garantir_uids_em_mensagem(item)
        elif field_desc.containing_oneof is not None:
            nome_oneof = field_desc.containing_oneof.name
            ativo = msg.WhichOneof(nome_oneof)
            eh_conteudo_arquivo = (
                nome_oneof == "arquivo"
                and field_desc.name == "conteudo"
                and desc.name in ("ArquivoSetor", "ArquivoGrupo")
                and ativo != "caminho"
            )
            if ativo == field_desc.name or eh_conteudo_arquivo:
                uid_filho = garantir_uids_em_mensagem(getattr(msg, field_desc.name))
                if not uid_principal:
                    uid_principal = uid_filho
        elif msg.HasField(field_desc.name):
            garantir_uids_em_mensagem(getattr(msg, field_desc.name))

    return uid_principal


def _buscar_mensagem_por_uid(
    msg_atual: Any, uid_procurado: str, caminho_atual: str = ""
) -> tuple[Any, str] | None:
    """
    Varre a árvore Protobuf em busca da mensagem com `uid == uid_procurado`,
    retornando `(mensagem, caminho_canonico)` ou None.
    """
    if msg_atual is None:
        return None
    from editor.models.readonly_proxy import ReadOnlyProxy

    if isinstance(msg_atual, ReadOnlyProxy):
        msg_atual = object.__getattribute__(msg_atual, "_obj")

    if getattr(msg_atual, "uid", "") == uid_procurado:
        return msg_atual, caminho_atual

    if not hasattr(msg_atual, "DESCRIPTOR"):
        return None

    for descriptor in msg_atual.DESCRIPTOR.fields:
        if getattr(descriptor, "type", None) != 11:
            continue

        eh_repeated = getattr(descriptor, "label", None) == 3 or getattr(
            descriptor, "is_repeated", False
        )
        if eh_repeated:
            colecao = getattr(msg_atual, descriptor.name)
            for idx, item in enumerate(colecao):
                sub_caminho = (
                    f"{caminho_atual}.{descriptor.name}.{idx}"
                    if caminho_atual
                    else f"{descriptor.name}.{idx}"
                )
                achado = _buscar_mensagem_por_uid(item, uid_procurado, sub_caminho)
                if achado is not None:
                    return achado
        else:
            if descriptor.containing_oneof:
                ativo = msg_atual.WhichOneof(descriptor.containing_oneof.name)
                if ativo != descriptor.name:
                    continue
            elif not msg_atual.HasField(descriptor.name):
                continue

            sub_msg = getattr(msg_atual, descriptor.name)
            sub_caminho = (
                f"{caminho_atual}.{descriptor.name}" if caminho_atual else str(descriptor.name)
            )
            achado = _buscar_mensagem_por_uid(sub_msg, uid_procurado, sub_caminho)
            if achado is not None:
                return achado

    return None


def resolver_alvo_mensagem(root_msg: Any, target_msg: Any, indice_uids: Any = None) -> str:
    """
    Resolve o identificador híbrido de alvo em 3 níveis a partir de root_msg até target_msg:
    1. UID direto (ex: 'esc_1234') se target_msg tiver UID.
    2. <uid_ancestral>.<subcaminho> (ex: 'setor_abc.imagens.0') se algum ancestral possuir UID.
    3. Fallback posicional desde a raiz (ex: 'patrocinadores.0') se nenhum ancestral possuir UID.
    Retorna '' se target_msg for a própria root_msg.
    """
    if root_msg is None or target_msg is None:
        return ""
    from editor.models.readonly_proxy import ReadOnlyProxy

    if isinstance(root_msg, ReadOnlyProxy):
        root_msg = object.__getattribute__(root_msg, "_obj")
    if isinstance(target_msg, ReadOnlyProxy):
        target_msg = object.__getattribute__(target_msg, "_obj")
    if root_msg is target_msg:
        return ""

    def _resolver_rec(
        atual: Any, ancestral_uid: str | None, subcaminho: str, caminho_raiz: str
    ) -> str | None:
        uid_atual = getattr(atual, "uid", None)
        if uid_atual and isinstance(uid_atual, str) and uid_atual.strip():
            novo_ancestral_uid: str | None = uid_atual.strip()
            novo_subcaminho = ""
        else:
            novo_ancestral_uid = ancestral_uid
            novo_subcaminho = subcaminho

        if atual is target_msg:
            if novo_ancestral_uid:
                return (
                    f"{novo_ancestral_uid}.{novo_subcaminho}"
                    if novo_subcaminho
                    else novo_ancestral_uid
                )
            return caminho_raiz

        for descriptor in atual.DESCRIPTOR.fields:
            is_repeated = getattr(descriptor, "label", None) == 3 or getattr(
                descriptor, "is_repeated", False
            )
            if is_repeated:
                colecao = getattr(atual, descriptor.name)
                for idx, item in enumerate(colecao):
                    if isinstance(item, Message):
                        prox_sub = (
                            f"{novo_subcaminho}.{descriptor.name}.{idx}"
                            if novo_subcaminho
                            else f"{descriptor.name}.{idx}"
                        )
                        prox_raiz = (
                            f"{caminho_raiz}.{descriptor.name}.{idx}"
                            if caminho_raiz
                            else f"{descriptor.name}.{idx}"
                        )
                        resultado = _resolver_rec(item, novo_ancestral_uid, prox_sub, prox_raiz)
                        if resultado is not None:
                            return resultado
            else:
                is_message = getattr(descriptor, "type", None) == 11
                if is_message:
                    if descriptor.containing_oneof:
                        ativo = atual.WhichOneof(descriptor.containing_oneof.name)
                        if ativo is not None and ativo != descriptor.name:
                            continue
                    val = getattr(atual, descriptor.name)
                    msg_type = getattr(descriptor, "message_type", None)
                    eh_container_lazy = msg_type is not None and msg_type.name in (
                        "PaginasCroqui",
                        "SecaoPaginas",
                    )
                    if (
                        not atual.HasField(descriptor.name)
                        and val is not target_msg
                        and not eh_container_lazy
                    ):
                        continue
                    prox_sub = (
                        f"{novo_subcaminho}.{descriptor.name}"
                        if novo_subcaminho
                        else str(descriptor.name)
                    )
                    prox_raiz = (
                        f"{caminho_raiz}.{descriptor.name}"
                        if caminho_raiz
                        else str(descriptor.name)
                    )
                    resultado = _resolver_rec(val, novo_ancestral_uid, prox_sub, prox_raiz)
                    if resultado is not None:
                        return resultado
        return None

    res = _resolver_rec(root_msg, None, "", "")
    return res or ""


def resolver_caminho_mensagem(root_msg: Any, target_msg: Any) -> str:
    """
    Retorna a string de caminho (ex: 'setores.0.vias.1') a partir de root_msg até target_msg.
    Retorna '' se target_msg for a própria root_msg.
    """
    if root_msg is None or target_msg is None:
        return ""
    from editor.models.readonly_proxy import ReadOnlyProxy

    if isinstance(root_msg, ReadOnlyProxy):
        root_msg = object.__getattribute__(root_msg, "_obj")
    if isinstance(target_msg, ReadOnlyProxy):
        target_msg = object.__getattribute__(target_msg, "_obj")
    if root_msg is target_msg:
        return ""

    if not hasattr(root_msg, "DESCRIPTOR"):
        return ""

    for descriptor in root_msg.DESCRIPTOR.fields:
        # Se for campo repeated (label == 3 ou is_repeated)
        is_repeated = getattr(descriptor, "label", None) == 3 or getattr(
            descriptor, "is_repeated", False
        )
        if is_repeated:
            val = getattr(root_msg, descriptor.name)
            for idx, item in enumerate(val):
                if isinstance(item, Message):
                    if item is target_msg:
                        return f"{descriptor.name}.{idx}"
                    sub_caminho = resolver_caminho_mensagem(item, target_msg)
                    if sub_caminho:
                        return f"{descriptor.name}.{idx}.{sub_caminho}"
        else:
            # Para campo singular de mensagem (type == 11)
            is_message = getattr(descriptor, "type", None) == 11
            if is_message:
                if descriptor.containing_oneof:
                    active = root_msg.WhichOneof(descriptor.containing_oneof.name)
                    if active is not None and active != descriptor.name:
                        continue
                val = getattr(root_msg, descriptor.name)
                if val is target_msg:
                    return str(descriptor.name)
                msg_type = getattr(descriptor, "message_type", None)
                eh_container_lazy = msg_type is not None and msg_type.name in (
                    "PaginasCroqui",
                    "SecaoPaginas",
                )
                if not root_msg.HasField(descriptor.name) and not eh_container_lazy:
                    continue
                sub_caminho = resolver_caminho_mensagem(val, target_msg)
                if sub_caminho:
                    return f"{descriptor.name}.{sub_caminho}"
    return ""


def navegar_para_mensagem(root_msg: Any, caminho: str) -> Any:
    """
    Navega a partir de root_msg seguindo o caminho (ex: 'setores.0.vias.1') e retorna a Message correspondente.
    Retorna None de forma segura se o caminho for inválido, índice fora de limite ou variante oneof inativa.
    """
    if root_msg is None:
        return None
    from editor.models.readonly_proxy import ReadOnlyProxy

    if isinstance(root_msg, ReadOnlyProxy):
        root_msg = object.__getattribute__(root_msg, "_obj")
    if not caminho or caminho in ("root", "node:root"):
        return root_msg

    partes = caminho.split(".")
    atual = root_msg
    for parte in partes:
        if parte.isdigit():
            idx = int(parte)
            if not hasattr(atual, "__len__") or idx < 0 or idx >= len(atual):
                return None
            atual = atual[idx]
        else:
            if hasattr(atual, "DESCRIPTOR"):
                campo_desc = atual.DESCRIPTOR.fields_by_name.get(parte)
                if campo_desc is None:
                    return None
                if campo_desc.containing_oneof:
                    ativo = atual.WhichOneof(campo_desc.containing_oneof.name)
                    if ativo != parte:
                        return None
            if not hasattr(atual, parte):
                return None
            atual = getattr(atual, parte)
    return atual


def _canonizar_caminho_posicional_em_o1(root_msg: Any, caminho: str) -> str:
    """
    Percorre apenas os segmentos de `caminho` a partir de `root_msg` (O(profundidade))
    e ancora no ancestral intermediário ou nó final mais próximo que possua `uid` preenchido.
    Se apenas `root_msg` (ou nenhum nó) possuir `uid`, preserva `caminho` inalterado.
    """
    from editor.models.readonly_proxy import ReadOnlyProxy

    atual = (
        object.__getattribute__(root_msg, "_obj")
        if isinstance(root_msg, ReadOnlyProxy)
        else root_msg
    )
    partes = caminho.split(".")
    ultimo_uid = ""
    indice_pos_uid = 0
    for idx_parte, parte in enumerate(partes):
        atual = atual[int(parte)] if parte.isdigit() else getattr(atual, parte)
        uid_atual = str(getattr(atual, "uid", "") or "").strip()
        if uid_atual:
            ultimo_uid = uid_atual
            indice_pos_uid = idx_parte + 1
    if not ultimo_uid:
        return caminho
    sufixo = ".".join(partes[indice_pos_uid:])
    return f"{ultimo_uid}.{sufixo}" if sufixo else ultimo_uid


def navegar_para_alvo(root_msg: Any, alvo: str, indice_uids: Any = None) -> Any:
    """
    Navega na árvore a partir de um alvo nos 3 níveis:
    1. UID direto: busca no IndiceUidsModel (O(1)) ou por busca de UID na árvore.
    2. <uid>.<subcaminho>: busca a âncora pelo UID e navega pelo subcaminho.
    3. Fallback posicional desde a raiz: navega a partir de root_msg.
    Retorna None de forma segura caso o alvo não exista, índice fora de limite ou variante oneof inativa.
    """
    if root_msg is None:
        return None
    from editor.models.readonly_proxy import ReadOnlyProxy

    if isinstance(root_msg, ReadOnlyProxy):
        root_msg = object.__getattribute__(root_msg, "_obj")
    if not alvo or alvo in ("root", "node:root"):
        return root_msg

    alvo_limpo = str(alvo).strip()
    partes = alvo_limpo.split(".", 1)
    prefixo = partes[0]
    subcaminho = partes[1] if len(partes) > 1 else ""

    ancora = None
    if indice_uids is not None and hasattr(indice_uids, "obter_objeto"):
        ancora = indice_uids.obter_objeto(prefixo)

    if (
        ancora is None
        and hasattr(root_msg, "DESCRIPTOR")
        and prefixo in root_msg.DESCRIPTOR.fields_by_name
    ):
        return navegar_para_mensagem(root_msg, alvo_limpo)

    if ancora is None:
        achado = _buscar_mensagem_por_uid(root_msg, prefixo)
        if achado is not None:
            if not subcaminho:
                return achado[0]
            ancora = achado[0]

    if ancora is not None:
        if isinstance(ancora, ReadOnlyProxy):
            ancora = object.__getattribute__(ancora, "_obj")
        if not subcaminho:
            return ancora
        res = navegar_para_mensagem(ancora, subcaminho)
        if (
            res is None
            and hasattr(ancora, "DESCRIPTOR")
            and "tipo" in ancora.DESCRIPTOR.oneofs_by_name
        ):
            variante = ancora.WhichOneof("tipo")
            if variante:
                res = navegar_para_mensagem(getattr(ancora, variante), subcaminho)
        return res

    # Fallback posicional a partir da raiz (caminhos legados ou sem UID)
    return navegar_para_mensagem(root_msg, alvo_limpo)


def _ajustar_submensagem_variante_se_necessario(
    msg: Any, caminho: str, campo_nome: str | None
) -> tuple[Any, str]:
    """
    Se `msg` for uma Escalada ou Enfiada (possui `oneof tipo`) e `campo_nome`
    pertencer à variante ativa em vez do envelope externo, redireciona para a variante ativa.
    """
    if (
        campo_nome
        and hasattr(msg, "DESCRIPTOR")
        and campo_nome not in msg.DESCRIPTOR.fields_by_name
        and campo_nome not in msg.DESCRIPTOR.oneofs_by_name
        and "tipo" in msg.DESCRIPTOR.oneofs_by_name
    ):
        variante = msg.WhichOneof("tipo")
        if variante:
            sub_msg = getattr(msg, variante)
            if campo_nome in sub_msg.DESCRIPTOR.fields_by_name:
                novo_caminho = f"{caminho}.{variante}" if caminho else str(variante)
                return sub_msg, novo_caminho
    return msg, caminho


def validar_pertence_ao_croqui(
    model: Any,
    msg: Any,
    campo_nome: str | None = None,
    nome_comando: str = "Comando",
    field_ext: Any = None,
) -> str:
    """
    Valida se a mensagem alvo fornecida (como Message ou str de endereçamento)
    pertence à árvore de dados ativa do croqui.
    Retorna o caminho/alvo canônico resolvido.
    """
    if model is None or msg is None:
        raise ValueError(f"Modelo ou mensagem inválida para o comando {nome_comando}.")

    from editor.models.readonly_proxy import ReadOnlyProxy

    root_raw = (
        model.obter_croqui_readonly()
        if hasattr(model, "obter_croqui_readonly")
        else getattr(model, "croqui", None)
    )
    if isinstance(root_raw, ReadOnlyProxy):
        root_raw = object.__getattribute__(root_raw, "_obj")

    indice_uids = getattr(model, "indice_uids", None) or (
        model.obter_indice_uids() if hasattr(model, "obter_indice_uids") else None
    )

    if isinstance(msg, str):
        alvo_str = msg.strip()
        if not alvo_str or alvo_str in ("root", "node:root"):
            caminho = ""
            msg_raw = root_raw
        else:
            msg_raw = navegar_para_alvo(root_raw, alvo_str, indice_uids)
            if msg_raw is None:
                raise ValueError(
                    f"Mensagem alvo '{alvo_str}' não encontrada na árvore ativa do croqui "
                    f"para o comando {nome_comando}."
                )
            caminho = alvo_str
    else:
        msg_raw = msg
        if isinstance(msg_raw, ReadOnlyProxy):
            msg_raw = object.__getattribute__(msg_raw, "_obj")

        if root_raw is not None and msg_raw is root_raw:
            caminho = ""
        elif root_raw is not None:
            caminho = resolver_alvo_mensagem(root_raw, msg_raw, indice_uids)
            if not caminho and (
                not hasattr(root_raw, "ListFields") or len(root_raw.ListFields()) > 0
            ):
                raise ValueError(
                    f"Mensagem alvo órfã detectada para o comando {nome_comando}: "
                    f"a mensagem do tipo '{type(msg_raw).__name__}' não pertence à árvore ativa do croqui."
                )
        else:
            caminho = ""

    msg_raw, caminho = _ajustar_submensagem_variante_se_necessario(msg_raw, caminho, campo_nome)

    if campo_nome and msg_raw is not None and hasattr(msg_raw, "DESCRIPTOR"):
        _garantir_campo_valido_na_mensagem(msg_raw, campo_nome, nome_comando, field_ext=field_ext)

    return caminho


def _formatar_campos_validos_mensagem(msg: Any) -> str:
    """Retorna a lista ordenada de campos e oneofs válidos da mensagem (incluindo variante oneof ativa)."""
    desc = msg.DESCRIPTOR
    nomes = set(desc.fields_by_name.keys()) | set(desc.oneofs_by_name.keys())
    if "tipo" in desc.oneofs_by_name:
        variante = msg.WhichOneof("tipo")
        if variante:
            sub_msg = getattr(msg, variante)
            nomes.update(sub_msg.DESCRIPTOR.fields_by_name.keys())
    return ", ".join(sorted(nomes))


def _garantir_campo_valido_na_mensagem(
    msg: Any, campo_nome: str, nome_comando: str, field_ext: Any = None
) -> None:
    """Levanta ValueError com a lista de campos válidos caso `campo_nome` não exista em `msg`."""
    if "." in campo_nome:
        parte_campo = campo_nome.split(".", 1)[0]
        eh_valido = parte_campo in msg.DESCRIPTOR.fields_by_name
    else:
        from aresta_api.proto.generated import croqui_pb2

        eh_valido = (
            campo_nome in msg.DESCRIPTOR.fields_by_name
            or campo_nome in msg.DESCRIPTOR.oneofs_by_name
            or field_ext is not None
            or campo_nome.startswith("ext_")
            or hasattr(type(msg), campo_nome)
            or hasattr(croqui_pb2, campo_nome)
        )
    if not eh_valido:
        opcoes_validas = _formatar_campos_validos_mensagem(msg)
        raise ValueError(
            f"Campo '{campo_nome}' não existe na mensagem '{msg.DESCRIPTOR.name}' "
            f"para o comando {nome_comando}. Campos válidos: [{opcoes_validas}]."
        )


def _serializar_valor(valor: Any, anonimizado: bool = False) -> Any:
    """Serializa tipos primitivos, tuplas (variante, Message) ou instâncias Protobuf Message para dicionário."""
    if isinstance(valor, Message):
        return {
            "__tipo_protobuf__": type(valor).__qualname__,
            "__bytes__": valor.SerializeToString(),
        }
    if isinstance(valor, tuple):
        return tuple(_serializar_valor(item, anonimizado=anonimizado) for item in valor)
    return valor


def _deserializar_valor(
    valor_serializado: Any, model: CroquiModel | None = None, campo_nome: str = ""
) -> Any:
    """Reconstrói tipo primitivo, tupla ou Protobuf Message a partir de representação serializada."""
    if isinstance(valor_serializado, tuple):
        return tuple(
            _deserializar_valor(item, model=model, campo_nome=campo_nome)
            for item in valor_serializado
        )
    if isinstance(valor_serializado, dict) and "__tipo_protobuf__" in valor_serializado:
        tipo_nome = str(valor_serializado["__tipo_protobuf__"])
        if tipo_nome == "PontoDeInteresse":
            tipo_nome = "Mapa.PontoDeInteresse"
        elif tipo_nome in ("Referencia", "AjusteDeCamera"):
            tipo_nome = f"Mapa.{tipo_nome}"

        from aresta_api.proto.generated import (
            beta_pb2,
            croqui_experimental_pb2,
            croqui_pb2,
            indice_pb2,
            serving_pb2,
        )

        cls: Any = None
        for mod in (croqui_pb2, beta_pb2, indice_pb2, croqui_experimental_pb2, serving_pb2):
            obj: Any = mod
            for parte in tipo_nome.split("."):
                obj = getattr(obj, parte, None)
                if obj is None:
                    break
            if obj is not None:
                cls = obj
                break

        if cls is None:
            raise ValueError(f"Tipo Protobuf desconhecido para deserialização: '{tipo_nome}'.")

        msg = cls()
        msg.ParseFromString(valor_serializado["__bytes__"])
        return msg
    return valor_serializado


class ComandoEditor(QUndoCommand):
    """
    Classe base para todos os comandos de Undo/Redo do Editor Aresta.

    Suporta carregamento silencioso na inicialização da aplicação:
    Quando o editor abre um croqui já salvo no disco (croqui.yaml), o modelo já contém
    o estado final consolidado. Para popular a QUndoStack sem reexecutar mutações desnecessárias
    em memória, a flag `_ignorar_primeiro_redo` pode ser ativada antes do push.
    Ao ser empurrado na pilha, o Qt chama `redo()`, que consome a flag silenciosamente sem alterar o modelo.
    Chamadas subsequentes de Redo (Ctrl+Y) pelo usuário executam a mutação normalmente.

    Suporta resolução tardia (Lazy Resolution) da mensagem alvo:
    Armazena o caminho `caminho_msg` e resolve a referência da mensagem no modelo
    sob demanda através do método `_obter_msg()` e da propriedade `msg`.
    """

    def __init__(self, parent: QUndoCommand | None = None) -> None:
        if parent is not None:
            super().__init__(parent)
        else:
            super().__init__()
        self.model: Any = None
        self._ignorar_primeiro_redo: bool = False
        self._caminho_msg: str | None = None
        self._msg_cache: Any = None

    @property
    def caminho_msg(self) -> str | None:
        return self._caminho_msg

    @caminho_msg.setter
    def caminho_msg(self, valor: str | None) -> None:
        self._caminho_msg = valor

    @property
    def alvo(self) -> str | None:
        """Alias para caminho_msg, compatível com a terminologia canônica de alvos."""
        return self._caminho_msg

    @alvo.setter
    def alvo(self, valor: str | None) -> None:
        self._caminho_msg = valor

    def resolver_msg(self, levantar_se_nao_encontrado: bool = False) -> Any:
        """
        Resolve a mensagem alvo atual na árvore do modelo a partir de caminho_msg.
        Prioriza a resolução viva na árvore do modelo quando model e caminho_msg estão definidos,
        utilizando _msg_cache como fallback quando a mensagem não puder ser resolvida na árvore.
        Se não for possível encontrar a mensagem alvo:
        - Levanta MensagemAlvoNaoEncontradaError se levantar_se_nao_encontrado for True.
        - Registra logger.error e retorna None se levantar_se_nao_encontrado for False.
        """
        model = getattr(self, "model", None)
        if model is None or self._caminho_msg is None:
            return self._msg_cache

        if not self._caminho_msg and self._msg_cache is not None:
            return self._msg_cache

        root = (
            model.obter_croqui_readonly()
            if hasattr(model, "obter_croqui_readonly")
            else getattr(model, "croqui", None)
        )
        indice_uids = getattr(model, "indice_uids", None)
        alvo = navegar_para_alvo(root, self._caminho_msg, indice_uids)
        if alvo is not None:
            if self._msg_cache is not None:
                self._msg_cache = alvo
            if self._caminho_msg and root is not None and hasattr(root, "DESCRIPTOR"):
                prefixo = self._caminho_msg.split(".", 1)[0]
                if prefixo in root.DESCRIPTOR.fields_by_name:
                    self._caminho_msg = _canonizar_caminho_posicional_em_o1(root, self._caminho_msg)
            return alvo

        if self._msg_cache is not None:
            return self._msg_cache

        if levantar_se_nao_encontrado:
            raise MensagemAlvoNaoEncontradaError(
                f"Mensagem alvo não encontrada no caminho '{self._caminho_msg}' "
                f"para o comando {type(self).__name__}."
            )
        logger.error(
            "Falha ao resolver mensagem alvo no caminho '%s' para o comando %s",
            self._caminho_msg,
            type(self).__name__,
        )
        return None

    @property
    def msg(self) -> Any:
        return self.resolver_msg()

    @msg.setter
    def msg(self, valor: Any) -> None:
        self._msg_cache = valor

    def armar_carregamento_silencioso(self) -> None:
        """Ativa a flag para que a próxima invocação de redo() (ao ser adicionado na QUndoStack) não aplique mutações."""
        self._ignorar_primeiro_redo = True

    def redo(self) -> None:
        """Executa a mutação de Redo, ignorando a primeira chamada se o comando foi armado para carga silenciosa."""
        if getattr(self, "_ignorar_primeiro_redo", False):
            self._ignorar_primeiro_redo = False
            return
        self.executar_redo()

    def executar_redo(self) -> None:
        """Aplica a mutação de avanço (Redo) no modelo."""
        raise NotImplementedError

    def _podar_submensagens_vazias(self, msg: Any) -> None:
        """Remove submensagens ancestrais singulares que ficaram vazias após limpeza de campo, oneof, extensão ou repeated."""
        caminho_atual = self._caminho_msg or ""
        msg_atual = msg
        while (
            caminho_atual
            and caminho_atual not in ("root", "node:root")
            and hasattr(msg_atual, "ListFields")
            and not msg_atual.ListFields()
        ):
            if "." in caminho_atual:
                caminho_pai, nome_sub = caminho_atual.rsplit(".", 1)
            else:
                caminho_pai, nome_sub = "", caminho_atual
            msg_pai = navegar_para_alvo(
                self.model.obter_croqui_readonly(),
                caminho_pai,
                getattr(self.model, "indice_uids", None),
            )
            field_pai = (
                msg_pai.DESCRIPTOR.fields_by_name.get(nome_sub)
                if hasattr(msg_pai, "DESCRIPTOR")
                else None
            )
            if (
                field_pai is None
                or field_pai.containing_oneof is not None
                or not msg_pai.HasField(nome_sub)
            ):
                break
            msg_pai.ClearField(nome_sub)
            self.model.dado_alterado.emit(msg_pai, nome_sub)
            caminho_atual = caminho_pai
            msg_atual = msg_pai

    def serializar(self, anonimizado: bool = False) -> dict[str, Any]:
        """Serializa o comando para dicionário. Subclasses devem sobrescrever."""
        raise NotImplementedError


_VALOR_OMITIDO = object()


def _eh_campo_repeated(field_desc: Any) -> bool:
    """Retorna True se o descritor de campo Protobuf representa uma coleção repeated."""
    return bool(
        getattr(field_desc, "label", None) == 3 or getattr(field_desc, "is_repeated", False)
    )


def _validar_tipo_valor_campo(field_desc: Any, valor: Any, nome_campo: str) -> None:
    """Valida se `valor` é compatível com o `FieldDescriptor` do Protobuf antes de empilhar no histórico."""
    if valor is None:
        return
    if getattr(field_desc, "message_type", None) is not None:
        valor_raw = getattr(valor, "_obj", valor)
        if (
            not isinstance(valor_raw, Message)
            or valor_raw.DESCRIPTOR.full_name != field_desc.message_type.full_name
        ):
            esperado = field_desc.message_type.full_name.removeprefix("aresta.")
            recebido = type(valor_raw).__qualname__
            raise TypeError(
                f"Valor inválido para o campo '{nome_campo}': esperado mensagem "
                f"'{esperado}', recebido '{recebido}'."
            )
    elif getattr(field_desc, "enum_type", None) is not None:
        if not isinstance(valor, int) or isinstance(valor, bool):
            raise TypeError(
                f"Valor inválido para o campo '{nome_campo}': esperado inteiro de enum "
                f"'{field_desc.enum_type.name}', recebido '{type(valor).__name__}'."
            )
        if valor not in field_desc.enum_type.values_by_number:
            opcoes = ", ".join(f"{v.name}={v.number}" for v in field_desc.enum_type.values)
            raise ValueError(
                f"Valor de enum inválido ({valor}) para '{nome_campo}' "
                f"({field_desc.enum_type.name}). Valores válidos: {opcoes}."
            )
    elif getattr(field_desc, "type", None) == 9:
        if not isinstance(valor, str):
            raise TypeError(
                f"Valor inválido para o campo '{nome_campo}': esperado string, "
                f"recebido '{type(valor).__name__}'."
            )
    elif getattr(field_desc, "type", None) == 8:
        if not isinstance(valor, bool):
            raise TypeError(
                f"Valor inválido para o campo '{nome_campo}': esperado booleano, "
                f"recebido '{type(valor).__name__}'."
            )
    else:
        if not isinstance(valor, int) or isinstance(valor, bool):
            raise TypeError(
                f"Valor inválido para o campo '{nome_campo}': esperado inteiro, "
                f"recebido '{type(valor).__name__}'."
            )


class CmdAlterarCampo(ComandoEditor):
    """
    Comando unificado canônico para alterar qualquer campo singular no Protobuf via Model.

    Guiado por Introspecção do Protobuf DESCRIPTOR:
    - Campo escalar primitivo: usa model._set_primitivo
    - Item de lista repeated por índice ('campo.0'): usa model._alterar_repeated_item
    - Oneof ('tipo' ou variante direta): usa model._alterar_oneof
    - Submensagem singular (TYPE_MESSAGE): usa model._set_primitivo com CopyFrom ou ClearField
    - Extensão de Metadados: usa model._alterar_metadados_caminho_novo
    """

    ID_COMANDO = 1001

    def __init__(
        self,
        model: Any,
        alvo: Any = None,
        campo_nome: str = "",
        valor_novo: Any = None,
        valor_antigo: Any = _VALOR_OMITIDO,
        context_path: str | None = None,
        pode_mesclar: bool = False,
        session_id: int | str | None = None,
        caminho_msg: str | None = None,
        parent: QUndoCommand | None = None,
        field_ext: Any = None,
        modalidade: str | None = None,
        nome_oneof: str = "",
        var_antiga: str | None = None,
        valor_variante_antiga: Any = None,
        var_nova: str | None = None,
        valor_variante_nova: Any = None,
        traducoes_removidas_memoria: dict[str, dict[str, dict[str, dict[str, str]]]] | None = None,
    ) -> None:
        super().__init__(parent)
        self.model: Any = model
        self.campo_nome: str = campo_nome
        self.context_path: str | None = context_path
        self.pode_mesclar: bool = pode_mesclar or (session_id is not None)
        self.session_id: int | str | None = session_id
        self.modalidade: str = modalidade or "primitivo"
        self._nome_campo_base: str = campo_nome
        self._indice_repeated: int = -1
        self._nome_oneof: str = nome_oneof
        self._var_antiga: str | None = var_antiga
        self._var_nova: str | None = var_nova
        self._valor_variante_antiga: Any = valor_variante_antiga
        self._valor_variante_nova: Any = valor_variante_nova
        self._field_ext: Any = field_ext
        self._modalidade_inferida: bool = False
        self.traducoes_removidas_memoria: dict[str, dict[str, dict[str, dict[str, str]]]] = (
            _clonar_traducoes_removidas(traducoes_removidas_memoria)
        )

        if "." in campo_nome and not campo_nome.startswith("ext_"):
            partes = campo_nome.split(".", 1)
            if not partes[1].isdigit():
                raise ValueError(
                    f"Índice inválido em '{campo_nome}': esperado '<campo>.<indice_inteiro>'."
                )
            self.modalidade = "repeated_item"
            self._nome_campo_base = partes[0]
            self._indice_repeated = int(partes[1])
            self._modalidade_inferida = True

        if caminho_msg is not None:
            # Modo 100% lazy (deserialização do diário): zero acesso ao modelo, zero UID novo
            self.caminho_msg = caminho_msg
            if modalidade in ("primitivo", "submensagem") or (
                modalidade == "oneof" and bool(self._nome_oneof)
            ):
                self._modalidade_inferida = True
        else:
            # Modo ao vivo (criação por Controller / MCP): validação e introspecção imediatas
            self.caminho_msg = validar_pertence_ao_croqui(
                self.model,
                alvo,
                self.campo_nome,
                nome_comando="CmdAlterarCampo",
                field_ext=field_ext,
            )
            if not isinstance(alvo, str):
                self._msg_cache = alvo

            msg_alvo = self.resolver_msg()
            self._modalidade_inferida = True
            if self.modalidade == "repeated_item":
                if msg_alvo is not None and hasattr(msg_alvo, "DESCRIPTOR"):
                    field_desc = msg_alvo.DESCRIPTOR.fields_by_name.get(self._nome_campo_base)
                    if field_desc is not None:
                        if not _eh_campo_repeated(field_desc):
                            raise ValueError(
                                f"O campo '{self._nome_campo_base}' em '{msg_alvo.DESCRIPTOR.name}' "
                                f"não é uma lista (repeated) e não aceita índice '{campo_nome}'."
                            )
                        _validar_tipo_valor_campo(field_desc, valor_novo, campo_nome)
                    if valor_antigo is _VALOR_OMITIDO:
                        colecao = getattr(msg_alvo, self._nome_campo_base, [])
                        if 0 <= self._indice_repeated < len(colecao):
                            valor_antigo = colecao[self._indice_repeated]
                        else:
                            valor_antigo = None
            elif msg_alvo is not None and hasattr(msg_alvo, "DESCRIPTOR"):
                desc = msg_alvo.DESCRIPTOR
                if campo_nome in desc.oneofs_by_name:
                    self.modalidade = "oneof"
                    self._nome_oneof = campo_nome
                    self._var_antiga = msg_alvo.WhichOneof(campo_nome)
                    if self._var_antiga:
                        self._valor_variante_antiga = getattr(msg_alvo, self._var_antiga)
                    if isinstance(valor_novo, tuple) and len(valor_novo) == 2:
                        self._var_nova, self._valor_variante_nova = valor_novo
                        if self._var_nova is not None:
                            field_var = desc.fields_by_name.get(self._var_nova)
                            if (
                                field_var is None
                                or getattr(field_var.containing_oneof, "name", None) != campo_nome
                            ):
                                raise ValueError(
                                    f"A variante '{self._var_nova}' não pertence ao oneof "
                                    f"'{campo_nome}' em '{desc.name}'."
                                )
                            _validar_tipo_valor_campo(
                                field_var, self._valor_variante_nova, self._var_nova
                            )
                    elif valor_novo is None:
                        self._var_nova = None
                        self._valor_variante_nova = None
                    else:
                        raise TypeError(
                            f"Valor inválido para o oneof '{campo_nome}': esperado tupla "
                            f"(nome_variante, mensagem) ou None, recebido '{type(valor_novo).__name__}'."
                        )
                elif campo_nome in desc.fields_by_name:
                    field_desc = desc.fields_by_name[campo_nome]
                    if _eh_campo_repeated(field_desc):
                        raise ValueError(
                            f"O campo '{campo_nome}' em '{desc.name}' é uma lista (repeated). "
                            f"Use '{campo_nome}.<indice>' para alterar um item específico ou "
                            f"CmdAdicionarRepeated / CmdRemoverRepeated para modificar a coleção."
                        )
                    _validar_tipo_valor_campo(field_desc, valor_novo, campo_nome)
                    if field_desc.containing_oneof:
                        self.modalidade = "oneof"
                        self._nome_oneof = field_desc.containing_oneof.name
                        self._var_antiga = msg_alvo.WhichOneof(self._nome_oneof)
                        if self._var_antiga:
                            self._valor_variante_antiga = getattr(msg_alvo, self._var_antiga)
                        if valor_novo is not None:
                            self._var_nova = campo_nome
                            self._valor_variante_nova = valor_novo
                        else:
                            self._var_nova = None
                            self._valor_variante_nova = None
                    elif getattr(field_desc, "type", None) == 11:
                        self.modalidade = "submensagem"
                        if valor_antigo is _VALOR_OMITIDO:
                            if msg_alvo.HasField(campo_nome):
                                valor_antigo = getattr(msg_alvo, campo_nome)
                            else:
                                valor_antigo = None
                    else:
                        self.modalidade = "primitivo"
                        if valor_antigo is _VALOR_OMITIDO:
                            valor_antigo = (
                                getattr(msg_alvo, campo_nome)
                                if msg_alvo.HasField(campo_nome)
                                else None
                            )
                elif (
                    field_ext is not None
                    or campo_nome.startswith("ext_")
                    or hasattr(type(getattr(msg_alvo, "_obj", msg_alvo)), campo_nome)
                ):
                    from aresta_api.proto.generated import croqui_pb2

                    self.modalidade = "extensao"
                    raw_cls = type(getattr(msg_alvo, "_obj", msg_alvo))
                    self._field_ext = field_ext or getattr(
                        raw_cls, campo_nome, getattr(croqui_pb2, campo_nome, None)
                    )
                    if valor_antigo is _VALOR_OMITIDO:
                        raw_msg = getattr(msg_alvo, "_obj", msg_alvo)
                        if self._field_ext is not None and raw_msg.HasExtension(self._field_ext):
                            ext = raw_msg.Extensions[self._field_ext]
                            valor_antigo = getattr(ext, "caminho_novo", "")
                        else:
                            valor_antigo = ""

        if valor_antigo is _VALOR_OMITIDO:
            valor_antigo = None
        if caminho_msg is None:
            garantir_uids_em_mensagem(valor_novo)
            garantir_uids_em_mensagem(self._valor_variante_nova)

        self._valor_variante_antiga = _copia_segura(self._valor_variante_antiga)
        self._valor_variante_nova = _copia_segura(self._valor_variante_nova)
        self.valor_antigo: Any = _copia_segura(valor_antigo)
        self.valor_novo: Any = _copia_segura(valor_novo)
        if (
            caminho_msg is None
            and traducoes_removidas_memoria is None
            and self.modalidade in ("submensagem", "oneof")
            and hasattr(self.model, "obter_traducoes_em_memoria")
            and hasattr(self.model, "obter_croqui_readonly")
        ):
            traducoes_mem = self.model.obter_traducoes_em_memoria()
            if traducoes_mem:
                from editor.core.traducoes_croqui import obter_traducoes_orfas_ao_remover

                item_antigo = (
                    self._valor_variante_antiga if self.modalidade == "oneof" else self.valor_antigo
                )
                item_novo = (
                    self._valor_variante_nova if self.modalidade == "oneof" else self.valor_novo
                )
                orfas_trad = obter_traducoes_orfas_ao_remover(
                    self.model.obter_croqui_readonly(),
                    item_antigo,
                    traducoes_mem,
                    item_substituto=item_novo,
                )
                self.traducoes_removidas_memoria.update(orfas_trad)
        elif (
            caminho_msg is None
            and traducoes_removidas_memoria is None
            and self.modalidade == "primitivo"
            and self.campo_nome == "idioma_original"
            and isinstance(self.valor_novo, str)
            and self.valor_novo.strip()
            and hasattr(self.model, "obter_traducoes_em_memoria")
        ):
            traducoes_mem = self.model.obter_traducoes_em_memoria()
            if traducoes_mem:
                from editor.core.traducoes_croqui import (
                    obter_traducoes_conflitantes_idioma_original,
                )

                conflitantes = obter_traducoes_conflitantes_idioma_original(
                    self.valor_novo, traducoes_mem
                )
                self.traducoes_removidas_memoria.update(conflitantes)
        self.setText(f"Alterar {self.campo_nome}")

    def _garantir_modalidade_inferida(self, msg: Any) -> None:
        """Infere tardiamente a modalidade e metadados via DESCRIPTOR quando carregado do diário."""
        if self._modalidade_inferida or not hasattr(msg, "DESCRIPTOR"):
            return
        desc = msg.DESCRIPTOR
        campo = self.campo_nome
        if campo in desc.oneofs_by_name:
            self.modalidade = "oneof"
            self._nome_oneof = campo
            if (
                self._var_nova is None
                and isinstance(self.valor_novo, tuple)
                and len(self.valor_novo) == 2
            ):
                self._var_nova, self._valor_variante_nova = self.valor_novo
        elif campo in desc.fields_by_name:
            field_desc = desc.fields_by_name[campo]
            if field_desc.containing_oneof:
                self.modalidade = "oneof"
                self._nome_oneof = field_desc.containing_oneof.name
                if self._var_nova is None and self.valor_novo is not None:
                    self._var_nova = campo
                    self._valor_variante_nova = self.valor_novo
            elif getattr(field_desc, "type", None) == 11:
                self.modalidade = "submensagem"
            else:
                self.modalidade = "primitivo"
        elif (
            self._field_ext is not None
            or campo.startswith("ext_")
            or hasattr(type(getattr(msg, "_obj", msg)), campo)
        ):
            from aresta_api.proto.generated import croqui_pb2

            self.modalidade = "extensao"
            raw_cls = type(getattr(msg, "_obj", msg))
            self._field_ext = self._field_ext or getattr(
                raw_cls, campo, getattr(croqui_pb2, campo, None)
            )
        self._modalidade_inferida = True

    def id(self) -> int:
        return self.ID_COMANDO if self.pode_mesclar else -1

    def mergeWith(self, outro: QUndoCommand) -> bool:
        if not self.pode_mesclar or not getattr(outro, "pode_mesclar", False):
            return False
        if not isinstance(outro, CmdAlterarCampo):
            return False
        if (
            self.campo_nome == outro.campo_nome
            and self.session_id == outro.session_id
            and (
                self.caminho_msg == outro.caminho_msg
                or (self.msg is not None and self.msg is outro.msg)
            )
        ):
            msg = self.msg
            if msg is None:
                return False
            self.valor_novo = outro.valor_novo
            self._var_nova = outro._var_nova
            self._valor_variante_nova = outro._valor_variante_nova
            if hasattr(outro, "context_path") and outro.context_path:
                self.context_path = outro.context_path
            self._aplicar_mutacao(self.valor_novo, eh_redo=True)
            return True
        return False

    def _aplicar_mutacao(self, valor: Any, eh_redo: bool = True) -> None:
        msg = self.msg
        if msg is None:
            return
        self._garantir_modalidade_inferida(msg)

        if self.modalidade in ("primitivo", "submensagem"):
            self.model._set_primitivo(msg, self.campo_nome, valor)
            self._podar_submensagens_vazias(msg)
        elif self.modalidade == "repeated_item":
            self.model._alterar_repeated_item(
                msg, self._nome_campo_base, self._indice_repeated, valor
            )
        elif self.modalidade == "oneof":
            if eh_redo:
                self.model._alterar_oneof(
                    msg,
                    self._nome_oneof,
                    self._var_antiga,
                    self._var_nova,
                    self._valor_variante_nova,
                )
            else:
                self.model._alterar_oneof(
                    msg,
                    self._nome_oneof,
                    self._var_nova,
                    self._var_antiga,
                    self._valor_variante_antiga,
                )
            self._podar_submensagens_vazias(msg)
        elif self.modalidade == "extensao":
            if self._field_ext is not None:
                self.model._alterar_metadados_caminho_novo(msg, self._field_ext, valor)
                self._podar_submensagens_vazias(msg)

        if eh_redo:
            _remover_traducoes_em_memoria(self.model, self.traducoes_removidas_memoria)
        else:
            _restaurar_traducoes_em_memoria(self.model, self.traducoes_removidas_memoria)

        if hasattr(self, "context_path") and self.context_path:
            self.model.notificar_foco_requisitado(self.context_path)

    def undo(self) -> None:
        self._aplicar_mutacao(self.valor_antigo, eh_redo=False)

    def executar_redo(self) -> None:
        self._aplicar_mutacao(self.valor_novo, eh_redo=True)

    def serializar(self, anonimizado: bool = False) -> dict[str, Any]:
        dados: dict[str, Any] = {
            "classe": "CmdAlterarCampo",
            "caminho_msg": self.caminho_msg,
            "campo_nome": self.campo_nome,
            "modalidade": self.modalidade,
            "valor_antigo": _serializar_valor(self.valor_antigo, anonimizado=anonimizado),
            "valor_novo": _serializar_valor(self.valor_novo, anonimizado=anonimizado),
            "context_path": self.context_path,
            "pode_mesclar": self.pode_mesclar,
            "session_id": self.session_id,
        }
        if self.modalidade == "oneof":
            dados["nome_oneof"] = self._nome_oneof
            dados["var_antiga"] = self._var_antiga
            dados["valor_variante_antiga"] = _serializar_valor(
                self._valor_variante_antiga, anonimizado=anonimizado
            )
            dados["var_nova"] = self._var_nova
            dados["valor_variante_nova"] = _serializar_valor(
                self._valor_variante_nova, anonimizado=anonimizado
            )
        if self.traducoes_removidas_memoria:
            dados["traducoes_removidas_memoria"] = _serializar_traducoes_removidas(
                self.traducoes_removidas_memoria, anonimizado=anonimizado
            )
        return dados

    @staticmethod
    def deserializar(dados: dict[str, Any], model: CroquiModel) -> "CmdAlterarCampo":
        campo_nome = dados.get("campo_nome", "")
        valor_antigo = _deserializar_valor(
            dados.get("valor_antigo"), model=model, campo_nome=campo_nome
        )
        valor_novo = _deserializar_valor(
            dados.get("valor_novo"), model=model, campo_nome=campo_nome
        )
        var_antiga = dados.get("var_antiga")
        var_nova = dados.get("var_nova")
        valor_variante_antiga = _deserializar_valor(
            dados.get("valor_variante_antiga"),
            model=model,
            campo_nome=str(var_antiga or campo_nome),
        )
        valor_variante_nova = _deserializar_valor(
            dados.get("valor_variante_nova"),
            model=model,
            campo_nome=str(var_nova or campo_nome),
        )
        return CmdAlterarCampo(
            model=model,
            caminho_msg=dados.get("caminho_msg")
            if "caminho_msg" in dados
            else (dados.get("alvo") or ""),
            campo_nome=campo_nome,
            valor_novo=valor_novo,
            valor_antigo=valor_antigo,
            context_path=dados.get("context_path"),
            pode_mesclar=dados.get("pode_mesclar", False),
            session_id=dados.get("session_id"),
            modalidade=dados.get("modalidade"),
            nome_oneof=dados.get("nome_oneof", ""),
            var_antiga=var_antiga,
            valor_variante_antiga=valor_variante_antiga,
            var_nova=var_nova,
            valor_variante_nova=valor_variante_nova,
            traducoes_removidas_memoria=dados.get("traducoes_removidas_memoria"),
        )


class CmdAlterarImagem(ComandoEditor):
    """
    Comando canônico para adicionar, substituir ou remover bytes de imagem (.webp) em memória RAM via CroquiModel.
    """

    ID_COMANDO = 1003

    def __init__(
        self,
        model: Any,
        nome_arquivo: str = "",
        bytes_novos: bytes | None = None,
        bytes_antigos: bytes | None = _VALOR_OMITIDO,  # type: ignore[assignment]
        context_path: str | None = None,
        pode_mesclar: bool = False,
        parent: QUndoCommand | None = None,
        caminho_relativo: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.model: Any = model
        arquivo_efetivo = nome_arquivo or caminho_relativo or ""
        self.nome_arquivo: str = str(arquivo_efetivo).replace("\\", "/")
        if bytes_antigos is _VALOR_OMITIDO:
            bytes_antigos = self.model.obter_bytes_imagem(self.nome_arquivo)
        self.bytes_antigos: bytes | None = bytes_antigos
        self.bytes_novos: bytes | None = bytes_novos
        self.context_path: str | None = context_path
        self.pode_mesclar: bool = pode_mesclar
        self.setText(f"Alterar imagem {self.nome_arquivo}")

    def id(self) -> int:
        return self.ID_COMANDO if self.pode_mesclar else -1

    def mergeWith(self, outro: QUndoCommand) -> bool:
        if not self.pode_mesclar or not getattr(outro, "pode_mesclar", False):
            return False
        if not isinstance(outro, CmdAlterarImagem):
            return False
        if self.nome_arquivo == outro.nome_arquivo:
            self.bytes_novos = outro.bytes_novos
            if hasattr(outro, "context_path") and outro.context_path:
                self.context_path = outro.context_path
            self._aplicar(self.bytes_novos)
            return True
        return False

    def _aplicar(self, dados: bytes | None) -> None:
        if dados is not None:
            self.model.definir_imagem_memoria(self.nome_arquivo, dados)
        else:
            self.model.remover_imagem_memoria(self.nome_arquivo)
        if hasattr(self, "context_path") and self.context_path:
            self.model.notificar_foco_requisitado(self.context_path)

    def undo(self) -> None:
        self._aplicar(self.bytes_antigos)

    def executar_redo(self) -> None:
        self._aplicar(self.bytes_novos)

    def serializar(self, anonimizado: bool = False) -> dict[str, Any]:
        bytes_ant = self.bytes_antigos
        bytes_nov = self.bytes_novos
        if anonimizado:
            from editor.core.imagem_anonimizada import gerar_webp_anonimizado

            if bytes_ant is not None:
                bytes_ant = gerar_webp_anonimizado(bytes_ant)
            if bytes_nov is not None:
                bytes_nov = gerar_webp_anonimizado(bytes_nov)

        return {
            "classe": "CmdAlterarImagem",
            "nome_arquivo": self.nome_arquivo,
            "bytes_antigos": bytes_ant,
            "bytes_novos": bytes_nov,
            "context_path": self.context_path,
        }

    @staticmethod
    def deserializar(dados: dict[str, Any], model: CroquiModel) -> "CmdAlterarImagem":
        return CmdAlterarImagem(
            model=model,
            nome_arquivo=dados["nome_arquivo"],
            bytes_novos=dados.get("bytes_novos"),
            bytes_antigos=dados.get("bytes_antigos"),
            context_path=dados.get("context_path"),
        )


class CmdAlterarAnexo(ComandoEditor):
    """
    Comando canônico para adicionar, substituir ou remover bytes de documentos anexos em memória RAM via CroquiModel.
    """

    ID_COMANDO = 1004

    def __init__(
        self,
        model: Any,
        nome_arquivo: str = "",
        bytes_novos: bytes | None = None,
        bytes_antigos: bytes | None = _VALOR_OMITIDO,  # type: ignore[assignment]
        context_path: str | None = None,
        pode_mesclar: bool = False,
        parent: QUndoCommand | None = None,
        caminho_relativo: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.model: Any = model
        arquivo_efetivo = nome_arquivo or caminho_relativo or ""
        self.nome_arquivo: str = str(arquivo_efetivo).replace("\\", "/")
        if bytes_antigos is _VALOR_OMITIDO:
            bytes_antigos = self.model.obter_bytes_anexo(self.nome_arquivo)
        self.bytes_antigos: bytes | None = bytes_antigos
        self.bytes_novos: bytes | None = bytes_novos
        self.context_path: str | None = context_path
        self.pode_mesclar: bool = pode_mesclar
        self.setText(f"Alterar anexo {self.nome_arquivo}")

    def id(self) -> int:
        return self.ID_COMANDO if self.pode_mesclar else -1

    def mergeWith(self, outro: QUndoCommand) -> bool:
        if not self.pode_mesclar or not getattr(outro, "pode_mesclar", False):
            return False
        if not isinstance(outro, CmdAlterarAnexo):
            return False
        if self.nome_arquivo == outro.nome_arquivo:
            self.bytes_novos = outro.bytes_novos
            if hasattr(outro, "context_path") and outro.context_path:
                self.context_path = outro.context_path
            self._aplicar(self.bytes_novos)
            return True
        return False

    def _aplicar(self, dados: bytes | None) -> None:
        if dados is not None:
            self.model.definir_anexo_memoria(self.nome_arquivo, dados)
        else:
            self.model.remover_anexo_memoria(self.nome_arquivo)
        if hasattr(self, "context_path") and self.context_path:
            self.model.notificar_foco_requisitado(self.context_path)

    def undo(self) -> None:
        self._aplicar(self.bytes_antigos)

    def executar_redo(self) -> None:
        self._aplicar(self.bytes_novos)

    def serializar(self, anonimizado: bool = False) -> dict[str, Any]:
        return {
            "classe": "CmdAlterarAnexo",
            "nome_arquivo": self.nome_arquivo,
            "bytes_antigos": self.bytes_antigos,
            "bytes_novos": self.bytes_novos,
            "context_path": self.context_path,
        }

    @staticmethod
    def deserializar(dados: dict[str, Any], model: CroquiModel) -> "CmdAlterarAnexo":
        return CmdAlterarAnexo(
            model=model,
            nome_arquivo=dados["nome_arquivo"],
            bytes_novos=dados.get("bytes_novos"),
            bytes_antigos=dados.get("bytes_antigos"),
            context_path=dados.get("context_path"),
        )


class CmdAdicionarRepeated(ComandoEditor):
    """Comando para adicionar um item em um campo repeated via Model."""

    def __init__(
        self,
        model: Any,
        alvo: Any = None,
        campo_nome: str = "",
        index: int = 0,
        valor: Any = None,
        context_path: str | None = None,
        caminho_msg: str | None = None,
        parent: QUndoCommand | None = None,
        msg: Any = None,
    ) -> None:
        super().__init__(parent)
        self.model: Any = model
        self.campo_nome: str = campo_nome
        alvo_efetivo = alvo if alvo is not None else msg
        self.index: int = index
        if caminho_msg is not None:
            self.caminho_msg = caminho_msg
        else:
            self.caminho_msg = validar_pertence_ao_croqui(
                self.model, alvo_efetivo, self.campo_nome, nome_comando="CmdAdicionarRepeated"
            )
            if not isinstance(alvo_efetivo, str):
                self._msg_cache = alvo_efetivo
            msg_alvo = self.resolver_msg()
            if msg_alvo is not None and hasattr(msg_alvo, "DESCRIPTOR"):
                _validar_tipo_valor_campo(
                    msg_alvo.DESCRIPTOR.fields_by_name[self.campo_nome], valor, self.campo_nome
                )
            garantir_uids_em_mensagem(valor)
        self.valor: Any = _copia_segura(valor)
        self.context_path: str | None = context_path
        self.setText(f"Adicionar em {self.campo_nome}")

    def undo(self) -> None:
        msg = self.msg
        if msg is None:
            return
        self.model._remover_repeated(msg, self.campo_nome, self.index)
        self._podar_submensagens_vazias(msg)
        if hasattr(self, "context_path") and self.context_path:
            self.model.notificar_foco_requisitado(self.context_path)

    def executar_redo(self) -> None:
        msg = self.msg
        if msg is None:
            return
        self.model._adicionar_repeated(msg, self.campo_nome, self.index, self.valor)
        if hasattr(self, "context_path") and self.context_path:
            self.model.notificar_foco_requisitado(self.context_path)

    def serializar(self, anonimizado: bool = False) -> dict[str, Any]:
        return {
            "classe": "CmdAdicionarRepeated",
            "caminho_msg": self.caminho_msg,
            "campo_nome": self.campo_nome,
            "index": self.index,
            "valor": _serializar_valor(self.valor, anonimizado=anonimizado),
            "context_path": self.context_path,
        }

    @staticmethod
    def deserializar(dados: dict[str, Any], model: CroquiModel) -> "CmdAdicionarRepeated":
        campo_nome = dados["campo_nome"]
        valor = _deserializar_valor(dados["valor"], model=model, campo_nome=campo_nome)
        return CmdAdicionarRepeated(
            model=model,
            caminho_msg=dados.get("caminho_msg", ""),
            campo_nome=campo_nome,
            index=dados["index"],
            valor=valor,
            context_path=dados.get("context_path"),
        )


class CmdRemoverRepeated(ComandoEditor):
    """
    Comando para remover um item de um campo repeated via Model, limpando imagens em RAM
    e traduções em memória se forem órfãs.

    Em fluxos de movimentação/migração (ex.: `CmdMacro([CmdRemoverRepeated, CmdAdicionarRepeated])`),
    passe explicitamente `imagens_removidas_ram={}` e `traducoes_removidas_memoria={}` para
    preservar imagens e traduções da entidade movida.
    """

    def __init__(
        self,
        model: Any,
        alvo: Any = None,
        campo_nome: str = "",
        index: int = 0,
        valor_removido: Any = None,
        context_path: str | None = None,
        imagens_removidas_ram: dict[str, bytes] | None = None,
        traducoes_removidas_memoria: dict[str, dict[str, dict[str, dict[str, str]]]] | None = None,
        caminho_msg: str | None = None,
        parent: QUndoCommand | None = None,
        msg: Any = None,
    ) -> None:
        super().__init__(parent)
        self.model: Any = model
        self.campo_nome: str = campo_nome
        alvo_efetivo = alvo if alvo is not None else msg
        self.index: int = index
        self.imagens_removidas_ram: dict[str, bytes] = (
            dict(imagens_removidas_ram) if imagens_removidas_ram else {}
        )
        self.traducoes_removidas_memoria: dict[str, dict[str, dict[str, dict[str, str]]]] = (
            _clonar_traducoes_removidas(traducoes_removidas_memoria)
        )
        if caminho_msg is not None:
            self.caminho_msg = caminho_msg
            self.valor_removido: Any = _copia_segura(valor_removido)
        else:
            self.caminho_msg = validar_pertence_ao_croqui(
                self.model, alvo_efetivo, self.campo_nome, nome_comando="CmdRemoverRepeated"
            )
            if not isinstance(alvo_efetivo, str):
                self._msg_cache = alvo_efetivo
            msg_alvo = self.resolver_msg()
            if valor_removido is None and msg_alvo is not None:
                container = getattr(msg_alvo, self.campo_nome, None)
                if container is not None and 0 <= index < len(container):
                    valor_removido = container[index]
            if msg_alvo is not None and hasattr(msg_alvo, "DESCRIPTOR"):
                _validar_tipo_valor_campo(
                    msg_alvo.DESCRIPTOR.fields_by_name[self.campo_nome],
                    valor_removido,
                    self.campo_nome,
                )
            self.valor_removido = _copia_segura(valor_removido)
            if (
                imagens_removidas_ram is None
                and hasattr(self.model, "obter_imagens_em_memoria")
                and hasattr(self.model, "obter_croqui_readonly")
            ):
                imagens_ram = self.model.obter_imagens_em_memoria()
                resolvedor = getattr(self.model, "obter_bytes_imagem", None)
                if imagens_ram or callable(resolvedor):
                    from editor.core.imagens_croqui import obter_imagens_orfas_ao_remover

                    croqui_raiz = self.model.obter_croqui_readonly()
                    orfas = obter_imagens_orfas_ao_remover(
                        croqui_raiz,
                        self.valor_removido,
                        imagens_ram,
                        resolvedor_bytes=resolvedor if callable(resolvedor) else None,
                    )
                    self.imagens_removidas_ram.update(orfas)
            if (
                traducoes_removidas_memoria is None
                and hasattr(self.model, "obter_traducoes_em_memoria")
                and hasattr(self.model, "obter_croqui_readonly")
            ):
                traducoes_mem = self.model.obter_traducoes_em_memoria()
                if traducoes_mem:
                    from editor.core.traducoes_croqui import obter_traducoes_orfas_ao_remover

                    croqui_raiz = self.model.obter_croqui_readonly()
                    orfas_trad = obter_traducoes_orfas_ao_remover(
                        croqui_raiz,
                        self.valor_removido,
                        traducoes_mem,
                    )
                    self.traducoes_removidas_memoria.update(orfas_trad)
        self.context_path: str | None = context_path
        self.setText(f"Remover de {self.campo_nome}")

    def undo(self) -> None:
        msg = self.msg
        if msg is None:
            return
        self.model._adicionar_repeated(msg, self.campo_nome, self.index, self.valor_removido)
        for caminho, conteudo in self.imagens_removidas_ram.items():
            self.model.definir_imagem_memoria(caminho, conteudo)
        _restaurar_traducoes_em_memoria(self.model, self.traducoes_removidas_memoria)
        if hasattr(self, "context_path") and self.context_path:
            self.model.notificar_foco_requisitado(self.context_path)

    def executar_redo(self) -> None:
        msg = self.msg
        if msg is None:
            return
        self.model._remover_repeated(msg, self.campo_nome, self.index)
        self._podar_submensagens_vazias(msg)
        for caminho in self.imagens_removidas_ram:
            self.model.remover_imagem_memoria(caminho)
        _remover_traducoes_em_memoria(self.model, self.traducoes_removidas_memoria)
        if hasattr(self, "context_path") and self.context_path:
            self.model.notificar_foco_requisitado(self.context_path)

    def serializar(self, anonimizado: bool = False) -> dict[str, Any]:
        imagens_removidas_ram = self.imagens_removidas_ram
        if anonimizado:
            from editor.core.imagem_anonimizada import gerar_webp_anonimizado

            imagens_removidas_ram = {
                c: gerar_webp_anonimizado(b) for c, b in self.imagens_removidas_ram.items()
            }

        return {
            "classe": "CmdRemoverRepeated",
            "caminho_msg": self.caminho_msg,
            "campo_nome": self.campo_nome,
            "index": self.index,
            "valor_removido": _serializar_valor(self.valor_removido, anonimizado=anonimizado),
            "imagens_removidas_ram": imagens_removidas_ram,
            "traducoes_removidas_memoria": _serializar_traducoes_removidas(
                self.traducoes_removidas_memoria, anonimizado=anonimizado
            ),
            "context_path": self.context_path,
        }

    @staticmethod
    def deserializar(dados: dict[str, Any], model: CroquiModel) -> "CmdRemoverRepeated":
        campo_nome = dados["campo_nome"]
        valor_removido = _deserializar_valor(
            dados["valor_removido"], model=model, campo_nome=campo_nome
        )
        return CmdRemoverRepeated(
            model=model,
            caminho_msg=dados.get("caminho_msg", ""),
            campo_nome=campo_nome,
            index=dados["index"],
            valor_removido=valor_removido,
            context_path=dados.get("context_path"),
            imagens_removidas_ram=dados.get("imagens_removidas_ram"),
            traducoes_removidas_memoria=dados.get("traducoes_removidas_memoria"),
        )


class CmdMoverRepeated(ComandoEditor):
    """Comando para mover um item de uma coleção repeated para outra posição via Model."""

    def __init__(
        self,
        model: Any,
        alvo: Any = None,
        campo_nome: str = "",
        index_from: int = 0,
        index_to: int = 0,
        context_path: str | None = None,
        caminho_msg: str | None = None,
        parent: QUndoCommand | None = None,
        msg: Any = None,
    ) -> None:
        super().__init__(parent)
        self.model: Any = model
        self.campo_nome: str = campo_nome
        alvo_efetivo = alvo if alvo is not None else msg
        if caminho_msg is not None:
            self.caminho_msg = caminho_msg
        else:
            self.caminho_msg = validar_pertence_ao_croqui(
                self.model, alvo_efetivo, self.campo_nome, nome_comando="CmdMoverRepeated"
            )
            if not isinstance(alvo_efetivo, str):
                self._msg_cache = alvo_efetivo
        self.index_from: int = index_from
        self.index_to: int = index_to
        self.context_path: str | None = context_path
        self.setText(f"Mover em {self.campo_nome}")

    def undo(self) -> None:
        msg = self.msg
        if msg is None:
            return
        self.model._mover_repeated(msg, self.campo_nome, self.index_to, self.index_from)
        if hasattr(self, "context_path") and self.context_path:
            self.model.notificar_foco_requisitado(self.context_path)

    def executar_redo(self) -> None:
        msg = self.msg
        if msg is None:
            return
        self.model._mover_repeated(msg, self.campo_nome, self.index_from, self.index_to)
        if hasattr(self, "context_path") and self.context_path:
            self.model.notificar_foco_requisitado(self.context_path)

    def serializar(self, anonimizado: bool = False) -> dict[str, Any]:
        return {
            "classe": "CmdMoverRepeated",
            "caminho_msg": self.caminho_msg,
            "campo_nome": self.campo_nome,
            "index_from": self.index_from,
            "index_to": self.index_to,
            "context_path": self.context_path,
        }

    @staticmethod
    def deserializar(dados: dict[str, Any], model: CroquiModel) -> "CmdMoverRepeated":
        return CmdMoverRepeated(
            model=model,
            caminho_msg=dados.get("caminho_msg", ""),
            campo_nome=dados["campo_nome"],
            index_from=dados["index_from"],
            index_to=dados["index_to"],
            context_path=dados.get("context_path"),
        )


class CmdMacro(ComandoEditor):
    """
    Comando composto que agrupa uma sequência ordenada de comandos derivados de ComandoEditor.
    Garante execução atômica de Redo e Undo, serialização completa para o GerenciadorDiario
    e propagação de armar_carregamento_silencioso para todos os subcomandos.
    """

    def __init__(
        self,
        comandos: list[ComandoEditor] | None = None,
        texto: str = "Macro",
        parent: QUndoCommand | None = None,
    ) -> None:
        super().__init__(parent)
        self.comandos: list[ComandoEditor] = list(comandos) if comandos else []
        self.setText(texto)

    def adicionar_comando(self, comando: ComandoEditor) -> None:
        """Adiciona um subcomando à sequência do macro."""
        self.comandos.append(comando)

    def armar_carregamento_silencioso(self) -> None:
        """Ativa a flag para que a próxima invocação de redo() do macro não aplique mutações."""
        super().armar_carregamento_silencioso()

    def undo(self) -> None:
        """Desfaz todos os subcomandos em ordem reversa."""
        for cmd in reversed(self.comandos):
            cmd.undo()

    def executar_redo(self) -> None:
        """Executa todos os subcomandos em ordem cronológica de avanço."""
        for cmd in self.comandos:
            cmd.redo()

    def serializar(self, anonimizado: bool = False) -> dict[str, Any]:
        """Serializa o macro e recursivamente todos os seus subcomandos."""
        return {
            "classe": "CmdMacro",
            "texto": self.text(),
            "comandos": [cmd.serializar(anonimizado=anonimizado) for cmd in self.comandos],
        }

    @staticmethod
    def deserializar(dados: dict[str, Any], model: CroquiModel) -> "CmdMacro":
        """Reconstrói o macro e todos os seus subcomandos via deserializar_comando."""
        comandos_reconstruidos = [deserializar_comando(c, model) for c in dados.get("comandos", [])]
        return CmdMacro(comandos=comandos_reconstruidos, texto=dados.get("texto", "Macro"))


def deserializar_comando(dados: dict[str, Any], model: CroquiModel) -> ComandoEditor:
    """Factory global para deserializar qualquer ComandoEditor a partir de seu dicionário serializado."""
    from editor.commands.comandos_traducao import (
        ComandoSalvarLoteTraducoes,
        ComandoSalvarTraducao,
    )

    classe_nome = dados.get("classe")
    mapa_canonicos: dict[str, Any] = {
        "CmdAlterarCampo": CmdAlterarCampo,
        "CmdAlterarImagem": CmdAlterarImagem,
        "CmdAlterarAnexo": CmdAlterarAnexo,
        "CmdAdicionarRepeated": CmdAdicionarRepeated,
        "CmdRemoverRepeated": CmdRemoverRepeated,
        "CmdMoverRepeated": CmdMoverRepeated,
        "CmdMacro": CmdMacro,
        "ComandoSalvarTraducao": ComandoSalvarTraducao,
        "ComandoSalvarLoteTraducoes": ComandoSalvarLoteTraducoes,
    }

    if isinstance(classe_nome, str) and classe_nome in mapa_canonicos:
        cmd_canonico: ComandoEditor = mapa_canonicos[classe_nome].deserializar(dados, model)
        return cmd_canonico

    from editor.commands.comandos_legados import COMANDOS_LEGADOS_MAP

    if isinstance(classe_nome, str) and classe_nome in COMANDOS_LEGADOS_MAP:
        cls_legado: Any = COMANDOS_LEGADOS_MAP[classe_nome]
        cmd_legado: ComandoEditor = cls_legado.deserializar(dados, model)
        return cmd_legado

    raise ValueError(f"Classe de comando desconhecida para deserialização: {classe_nome}")
