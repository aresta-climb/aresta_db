# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Optional

from google.protobuf.descriptor import FieldDescriptor
from PySide6.QtCore import QAbstractItemModel, QByteArray, QMimeData, QModelIndex, QObject, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QIcon

from aresta_api.proto.generated import croqui_pb2
from editor.views.estilo import Icones


class ProtobufNode:
    def __init__(
        self,
        name: str,
        parent: Optional["ProtobufNode"] = None,
        descriptor: Any | None = None,
        message: Any | None = None,
        index_in_repeated: int | None = None,
        is_expando: bool = False,
        eh_no_adicao: bool = False,
        campo_repeated_direto: Any | None = None,
    ) -> None:
        self.name: str = name
        self.parent_node: ProtobufNode | None = parent
        self.children: list[ProtobufNode] = []
        self.descriptor: Any | None = descriptor
        self.message: Any | None = message
        self.index_in_repeated: int | None = index_in_repeated
        self.is_expando: bool = is_expando
        self.eh_no_adicao: bool = eh_no_adicao
        self.campo_repeated_direto: Any | None = campo_repeated_direto
        self._is_populated: bool = False

        if parent:
            parent.children.append(self)

    def child(self, row: int) -> Optional["ProtobufNode"]:
        self._populate_children()
        if 0 <= row < len(self.children):
            return self.children[row]
        return None

    def child_count(self) -> int:
        self._populate_children()
        return len(self.children)

    def row(self) -> int:
        if self.parent_node:
            try:
                return self.parent_node.children.index(self)
            except ValueError:
                return 0
        return 0

    def resolver_transparencia(self, msg: Any) -> Any:
        """
        Retorna a mensagem interna/campo se msg for uma mensagem formatada como ONEOF ou ONEOF_CONTEUDO.
        """
        if msg is None or not hasattr(msg, "DESCRIPTOR"):
            return msg

        options = msg.DESCRIPTOR.GetOptions()
        if options.HasExtension(croqui_pb2.mensagem_formato_na_ui):
            formato = options.Extensions[croqui_pb2.mensagem_formato_na_ui]
            if formato == croqui_pb2.MensagemFormatoUi.ONEOF:
                for oneof in msg.DESCRIPTOR.oneofs:
                    active_field = msg.WhichOneof(oneof.name)
                    if active_field:
                        val = getattr(msg, active_field)
                        if val is not None and hasattr(val, "DESCRIPTOR"):
                            return self.resolver_transparencia(val)
            elif formato == croqui_pb2.MensagemFormatoUi.ONEOF_CONTEUDO:
                # ONEOF_CONTEUDO sempre usa o campo 'conteudo' em memoria.
                conteudo_field = msg.DESCRIPTOR.fields_by_name.get("conteudo")
                if conteudo_field and conteudo_field.type == FieldDescriptor.TYPE_MESSAGE:
                    if msg.HasField("conteudo"):
                        val = msg.conteudo
                        if val is not None and hasattr(val, "DESCRIPTOR"):
                            return self.resolver_transparencia(val)
                # conteudo e string ou nao esta set: retorna o wrapper (ex: ArquivoMarkdown)
        return msg

    _resolve_transparency = resolver_transparencia

    def _is_descriptor_eligible(self, descriptor: Any | None) -> bool:
        if descriptor is None or descriptor.name == "ArquivoMarkdown":
            return False
        options = descriptor.GetOptions()
        if options.HasExtension(croqui_pb2.mensagem_formato_na_ui):
            formato = options.Extensions[croqui_pb2.mensagem_formato_na_ui]
            return formato in (
                croqui_pb2.MensagemFormatoUi.SEPARADO,
                croqui_pb2.MensagemFormatoUi.ONEOF,
                croqui_pb2.MensagemFormatoUi.ONEOF_CONTEUDO,
            )
        return False

    def _is_descriptor_inline_or_leaf(self, descriptor: Any | None) -> bool:
        if descriptor is None:
            return True
        options = descriptor.GetOptions()
        if options.HasExtension(croqui_pb2.mensagem_formato_na_ui):
            formato = options.Extensions[croqui_pb2.mensagem_formato_na_ui]
            if formato in (
                croqui_pb2.MensagemFormatoUi.INLINE,
                croqui_pb2.MensagemFormatoUi.INVISIVEL,
                croqui_pb2.MensagemFormatoUi.MAPA,
                croqui_pb2.MensagemFormatoUi.COORDENADA,
            ):
                return True
        return False

    def _collect_eligible_under_message(self, msg: Any) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        if msg is None or not hasattr(msg, "DESCRIPTOR"):
            return results

        for field in msg.DESCRIPTOR.fields:
            if field.type != FieldDescriptor.TYPE_MESSAGE:
                continue

            is_repeated = field.is_repeated

            if is_repeated:
                repeated_container = getattr(msg, field.name)
                eligible_items = []
                for i in range(len(repeated_container)):
                    item = repeated_container[i]
                    resolved_item = self._resolve_transparency(item)
                    if resolved_item is not None and hasattr(resolved_item, "DESCRIPTOR"):
                        if self._is_descriptor_eligible(resolved_item.DESCRIPTOR):
                            eligible_items.append((resolved_item, i))
                        elif not self._is_descriptor_inline_or_leaf(resolved_item.DESCRIPTOR):
                            # Busca recursiva para extrair elegíveis sob a mensagem intermediária
                            recursive_results = self._collect_eligible_under_message(resolved_item)
                            for rec_item in recursive_results:
                                if rec_item["is_repeated"]:
                                    for sub_msg, _sub_idx in rec_item["items"]:
                                        eligible_items.append((sub_msg, i))
                                else:
                                    eligible_items.append((rec_item["message"], i))
                if eligible_items or self._is_descriptor_eligible(field.message_type):
                    results.append({"field": field, "is_repeated": True, "items": eligible_items})
            else:
                eh_lazy_paginas = field.message_type is not None and field.message_type.name in (
                    "PaginasCroqui",
                    "SecaoPaginas",
                )
                if msg.HasField(field.name) or eh_lazy_paginas:
                    sub_msg = getattr(msg, field.name)
                    resolved_msg = self._resolve_transparency(sub_msg)
                    if resolved_msg is not None and hasattr(resolved_msg, "DESCRIPTOR"):
                        if self._is_descriptor_eligible(resolved_msg.DESCRIPTOR):
                            results.append(
                                {"field": field, "is_repeated": False, "message": resolved_msg}
                            )
                        elif not self._is_descriptor_inline_or_leaf(resolved_msg.DESCRIPTOR):
                            # Busca recursiva (inclui mensagens TRANSPARENTE como PaginasCroqui)
                            recursive_results = self._collect_eligible_under_message(resolved_msg)
                            for rec_item in recursive_results:
                                results.append(rec_item)
        return results

    def _populate_children(self) -> None:
        if self._is_populated:
            return

        self._is_populated = True

        if self.is_expando or self.eh_no_adicao:
            return

        if self.message is not None:
            resolved_msg = self._resolve_transparency(self.message)
            if resolved_msg is None or not hasattr(resolved_msg, "DESCRIPTOR"):
                return

            # SecaoPaginas exibe suas subpaginas diretamente como filhos (sem expando "Subpáginas")
            if resolved_msg.DESCRIPTOR.name == "SecaoPaginas":
                campo_sub = resolved_msg.DESCRIPTOR.fields_by_name.get("subpaginas")
                if campo_sub is not None:
                    self.campo_repeated_direto = campo_sub
                    for i, pagina in enumerate(resolved_msg.subpaginas):
                        ProtobufNode(
                            name=f"[{i}]",
                            parent=self,
                            descriptor=campo_sub,
                            message=pagina,
                            index_in_repeated=i,
                            is_expando=False,
                        )
                    ProtobufNode(
                        name="+ Adicionar Subpágina",
                        parent=self,
                        descriptor=campo_sub,
                        message=None,
                        is_expando=False,
                        eh_no_adicao=True,
                    )
                return

            eligible_children = self._collect_eligible_under_message(resolved_msg)

            for child_info in eligible_children:
                field = child_info["field"]
                if child_info["is_repeated"]:
                    # Criar nó expando
                    from editor.views.protobuf_widget_factory import ProtobufWidgetFactory

                    expando_name = ProtobufWidgetFactory.get_label(field)

                    exp_node = ProtobufNode(
                        name=expando_name,
                        parent=self,
                        descriptor=field,
                        message=None,
                        is_expando=True,
                    )

                    for item_msg, i in child_info["items"]:
                        ProtobufNode(
                            name=f"[{i}]",
                            parent=exp_node,
                            descriptor=field,
                            message=item_msg,
                            index_in_repeated=i,
                            is_expando=False,
                        )

                    # Converte CamelCase do tipo para palavras separadas por espaço
                    # Usa o nome original do tipo (em CamelCase) e nao o retorno de get_label
                    # pois get_label aplica capitalize() que apaga as maiusculas internas
                    if hasattr(field, "message_type") and field.message_type:
                        nome_tipo_bruto = field.message_type.name
                        if nome_tipo_bruto.startswith("Arquivo") and len(nome_tipo_bruto) > 7:
                            nome_tipo_bruto = nome_tipo_bruto[7:]
                        # Primeiro verifica se ha texto_na_ui definido na mensagem
                        opts_msg = field.message_type.GetOptions()
                        if opts_msg.HasExtension(croqui_pb2.mensagem_texto_na_ui):
                            tipo_label = opts_msg.Extensions[croqui_pb2.mensagem_texto_na_ui]
                        elif nome_tipo_bruto == "SetorOuGrupo":
                            tipo_label = "Setor ou Grupo"
                        else:
                            # Separa CamelCase com espacos e mantém a capitalizacao original
                            tipo_label = re.sub(
                                r"(?<=[a-z\u00e0-\u00fa])(?=[A-Z\u00c0-\u00da])",
                                " ",
                                nome_tipo_bruto,
                            )
                    else:
                        tipo_label = expando_name
                    ProtobufNode(
                        name=f"+ Adicionar {tipo_label}",
                        parent=exp_node,
                        descriptor=field,
                        message=None,
                        is_expando=False,
                        eh_no_adicao=True,
                    )
                    exp_node._is_populated = True
                else:
                    single_msg = child_info["message"]
                    ProtobufNode(
                        name=field.name,
                        parent=self,
                        descriptor=field,
                        message=single_msg,
                        index_in_repeated=None,
                        is_expando=False,
                    )


class ProtobufTreeViewAdapter(QAbstractItemModel):
    MIME_TYPE = "application/x-aresta-arvore-item"

    def __init__(self, root_message: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.root_message: Any = root_message
        self._icones_cache: dict[tuple[str, str], QIcon] = {}
        self.root_node: ProtobufNode = ProtobufNode(name="root", message=None)
        self.croqui_node: ProtobufNode = ProtobufNode(
            name="Croqui",
            parent=self.root_node,
            descriptor=self.root_message.DESCRIPTOR
            if hasattr(self.root_message, "DESCRIPTOR")
            else None,
            message=self.root_message,
            is_expando=False,
        )

    def revincular_secoes_paginas(self) -> list[tuple[Any, Any, Any]]:
        """
        Revincula os nós `SecaoPaginas` (`regras`, `explorar`, `comunidade`) à instância viva
        em `root_message.paginas` caso `paginas` ou uma seção vazia tenha sido podada via `ClearField`.
        Retorna lista de `(id_antigo, id_novo, nova_secao)` para recadastro de caches da UI.
        """
        from editor.views.widget_editor_dados import _get_id

        if (
            self.root_message is None
            or not hasattr(self.root_message, "paginas")
            or not self.croqui_node._is_populated
        ):
            return []
        paginas = self.root_message.paginas
        atualizacoes: list[tuple[Any, Any, Any]] = []
        for child in self.croqui_node.children:
            if child.name in ("regras", "explorar", "comunidade") and hasattr(paginas, child.name):
                nova_secao = getattr(paginas, child.name)
                id_antigo = _get_id(child.message)
                id_novo = _get_id(nova_secao)
                if id_antigo != id_novo:
                    child.message = nova_secao
                    atualizacoes.append((id_antigo, id_novo, nova_secao))
        return atualizacoes

    def _obter_icone_arvore(self, chave: str, cor: str) -> QIcon:
        par = (chave, cor)
        if par not in self._icones_cache:
            self._icones_cache[par] = Icones.obter(chave, cor=cor)
        return self._icones_cache[par]

    def _resolver_icone_no(self, node: ProtobufNode) -> QIcon | None:
        if node.eh_no_adicao:
            return self._obter_icone_arvore("arvore_adicionar", Icones.COR_DESTAQUE)
        if node.is_expando:
            return self._obter_icone_arvore("arvore_expando", Icones.COR_EXPANDO_ICONE)
        if node is self.croqui_node:
            return self._obter_icone_arvore("arvore_croqui", Icones.COR_DESTAQUE)
        if node.message is not None:
            resolved = node._resolve_transparency(node.message)
            nome_tipo = (
                resolved.DESCRIPTOR.name
                if resolved is not None and hasattr(resolved, "DESCRIPTOR")
                else ""
            )
            if nome_tipo == "SecaoPaginas":
                mapa_secao = {
                    "regras": "arvore_regras",
                    "explorar": "arvore_explorar",
                    "comunidade": "arvore_comunidade",
                }
                return self._obter_icone_arvore(
                    mapa_secao.get(node.name, "arvore_pagina"), Icones.COR_NORMAL
                )
            mapa_entidades = {
                "PaginaTexto": "arvore_pagina",
                "Grupo": "arvore_grupo",
                "Setor": "arvore_setor",
                "Escalada": "arvore_escalada",
                "ArquivoMapas": "arvore_mapas",
                "ColecaoDeMapas": "arvore_mapas",
            }
            chave = mapa_entidades.get(nome_tipo)
            if chave:
                return self._obter_icone_arvore(chave, Icones.COR_NORMAL)
        return None

    def supportedDropActions(self) -> Qt.DropAction:
        return Qt.DropAction.MoveAction

    def mimeTypes(self) -> list[str]:
        return [self.MIME_TYPE]

    def mimeData(self, indexes: Sequence[QModelIndex]) -> QMimeData:
        mime = QMimeData()
        if not indexes:
            return mime
        idx = indexes[0]
        if not idx.isValid():
            return mime
        node = idx.internalPointer()
        if (
            not node
            or getattr(node, "eh_no_adicao", False)
            or getattr(node, "is_expando", False)
            or node.message is None
        ):
            return mime
        resolved = node._resolve_transparency(node.message)
        tipo = resolved.DESCRIPTOR.name if resolved and hasattr(resolved, "DESCRIPTOR") else ""
        import json

        from editor.views.widget_editor_dados import _get_id, get_node_path

        dados = {
            "row": idx.row(),
            "tipo": tipo,
            "id_nativo": _get_id(node.message),
            "caminho": get_node_path(node),
        }
        mime.setData(self.MIME_TYPE, QByteArray(json.dumps(dados).encode("utf-8")))
        return mime

    def flags(self, index: QModelIndex | Any) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags

        node = index.internalPointer()
        padrao = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable

        if node is None:
            return Qt.ItemFlag.ItemIsEnabled

        if getattr(node, "eh_no_adicao", False):
            return Qt.ItemFlag.ItemIsEnabled

        if getattr(node, "is_expando", False):
            # Expando puro não é selecionável (clique apenas expande/recolhe), mas aceita drop
            return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsDropEnabled

        if node.message is not None:
            resolved = node._resolve_transparency(node.message)
            if resolved is not None and hasattr(resolved, "DESCRIPTOR"):
                tipo = resolved.DESCRIPTOR.name
                if tipo == "SecaoPaginas":
                    return padrao | Qt.ItemFlag.ItemIsDropEnabled
                if tipo in ("Grupo", "ArquivoGrupo", "Setor", "ArquivoSetor"):
                    return padrao | Qt.ItemFlag.ItemIsDragEnabled | Qt.ItemFlag.ItemIsDropEnabled
                if node.parent_node and (
                    getattr(node.parent_node, "is_expando", False)
                    or getattr(node.parent_node, "campo_repeated_direto", None) is not None
                ):
                    return padrao | Qt.ItemFlag.ItemIsDragEnabled

        return padrao

    def rebuild_tree(self) -> None:
        self.beginResetModel()
        self.root_node = ProtobufNode(name="root", message=None)
        self.croqui_node = ProtobufNode(
            name="Croqui",
            parent=self.root_node,
            descriptor=self.root_message.DESCRIPTOR
            if hasattr(self.root_message, "DESCRIPTOR")
            else None,
            message=self.root_message,
            is_expando=False,
        )
        self.endResetModel()

    def rowCount(self, parent: QModelIndex | Any = QModelIndex()) -> int:
        if not parent.isValid():
            parent_node = self.root_node
        else:
            parent_node = parent.internalPointer()

        return parent_node.child_count()

    def columnCount(self, parent: QModelIndex | Any = QModelIndex()) -> int:
        return 1

    def data(self, index: QModelIndex | Any, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None

        node = index.internalPointer()

        if role == Qt.ItemDataRole.FontRole:
            # Nó virtual de adição: fonte em itálico para distingui-lo dos itens reais
            if node.eh_no_adicao:
                fonte = QFont()
                fonte.setItalic(True)
                return fonte
            return None

        if role == Qt.ItemDataRole.ForegroundRole:
            if node.eh_no_adicao:
                return QBrush(QColor(Icones.COR_DESTAQUE))
            if node.is_expando:
                return QBrush(QColor(Icones.COR_EXPANDO_TEXTO))
            return QBrush(QColor(Icones.COR_ARVORE_TEXTO))

        if role == Qt.ItemDataRole.DecorationRole:
            return self._resolver_icone_no(node)

        if role != Qt.ItemDataRole.DisplayRole:
            return None

        # A partir daqui: role == DisplayRole
        # Nó virtual de adição: exibe texto fixo
        if node.eh_no_adicao:
            return node.name

        if node is self.croqui_node:
            return "Croqui"

        if node.is_expando:
            node._populate_children()
            qtd_itens = sum(1 for c in node.children if not getattr(c, "eh_no_adicao", False))
            return f"{node.name} ({qtd_itens})"

        msg = node.message
        if msg is not None:
            resolved_msg = node._resolve_transparency(msg)

            if (
                hasattr(resolved_msg, "DESCRIPTOR")
                and resolved_msg.DESCRIPTOR.name == "SecaoPaginas"
            ):
                from editor.views.protobuf_widget_factory import ProtobufWidgetFactory

                rotulo = (
                    ProtobufWidgetFactory.get_label(node.descriptor)
                    if node.descriptor is not None
                    else node.name.capitalize()
                )
                qtd_sub = len(resolved_msg.subpaginas)
                return f"{rotulo} ({qtd_sub})" if qtd_sub > 0 else rotulo

            # 1. Verifica se a mensagem resolvida possui algum campo com a extensão 'titulo_na_ui' setado como True
            titulo_final = None
            if hasattr(resolved_msg, "DESCRIPTOR"):
                for field in resolved_msg.DESCRIPTOR.fields:
                    options = field.GetOptions()
                    if (
                        options.HasExtension(croqui_pb2.titulo_na_ui)
                        and options.Extensions[croqui_pb2.titulo_na_ui]
                    ):
                        val = getattr(resolved_msg, field.name)
                        if val:
                            titulo_final = str(val)
                            break
            if titulo_final:
                return titulo_final

            if (
                hasattr(resolved_msg, "DESCRIPTOR")
                and resolved_msg.DESCRIPTOR.name == "ArquivoMarkdown"
            ):
                msg_markdown = resolved_msg
                active_field = msg_markdown.WhichOneof("arquivo")
                if active_field == "conteudo" and msg_markdown.conteudo:
                    # Extrai o primeiro cabeçalho H1 (texto iniciado com #)
                    for line in msg_markdown.conteudo.splitlines():
                        line_stripped = line.strip()
                        if line_stripped.startswith("#"):
                            return line_stripped.lstrip("#").strip()
                    return "Conteúdo Markdown"
                elif active_field == "caminho" and msg_markdown.caminho:
                    # Ex: "introducao.md" -> "Introdução"
                    name_without_ext = Path(msg_markdown.caminho).stem
                    return name_without_ext.replace("_", " ").capitalize()
                return "Markdown sem título"

            # 2. Resolve wrappers genéricos (qualquer mensagem com um oneof ativo)
            for oneof in msg.DESCRIPTOR.oneofs:
                active_field = msg.WhichOneof(oneof.name)
                if active_field:
                    if active_field == "caminho" and hasattr(msg, "caminho") and msg.caminho:
                        name_without_ext = Path(msg.caminho).stem
                        return name_without_ext.replace("_", " ").capitalize()

                    inner_msg = getattr(msg, active_field)
                    if hasattr(inner_msg, "DESCRIPTOR"):
                        # Tenta obter o titulo_na_ui da sub-mensagem ativa
                        inner_title = None
                        for field in inner_msg.DESCRIPTOR.fields:
                            options = field.GetOptions()
                            if (
                                options.HasExtension(croqui_pb2.titulo_na_ui)
                                and options.Extensions[croqui_pb2.titulo_na_ui]
                            ):
                                val = getattr(inner_msg, field.name)
                                if val:
                                    inner_title = str(val)
                                    break
                        if not inner_title and hasattr(inner_msg, "nome") and inner_msg.nome:
                            inner_title = inner_msg.nome
                        if inner_title:
                            return inner_title

            # Se for um wrapper puro (só possui 1 oneof e nenhum outro campo)
            is_pure_wrapper = len(msg.DESCRIPTOR.oneofs) == 1 and len(msg.DESCRIPTOR.fields) == len(
                msg.DESCRIPTOR.oneofs[0].fields
            )
            if is_pure_wrapper:
                if msg.DESCRIPTOR.name.startswith("Arquivo"):
                    return "Novo " + msg.DESCRIPTOR.name[7:]
                else:
                    return (
                        "Nova " + msg.DESCRIPTOR.name
                        if msg.DESCRIPTOR.name.endswith("a")
                        else "Novo " + msg.DESCRIPTOR.name
                    )

            if hasattr(msg, "nome") and msg.nome:
                return msg.nome
            if hasattr(msg, "DESCRIPTOR") and msg.DESCRIPTOR.name == "PaginaTexto":
                return "Nova Subpágina"

        if node.descriptor:
            from editor.views.protobuf_widget_factory import ProtobufWidgetFactory

            return ProtobufWidgetFactory.get_label(node.descriptor)

        return node.name

    def index(
        self, row: int, column: int, parent: QModelIndex | Any = QModelIndex()
    ) -> QModelIndex:
        if not self.hasIndex(row, column, parent):
            return QModelIndex()

        if not parent.isValid():
            parent_node = self.root_node
        else:
            parent_node = parent.internalPointer()

        child_node = parent_node.child(row)
        if child_node:
            return self.createIndex(row, column, child_node)
        return QModelIndex()

    def parent(self, index: Any = QModelIndex()) -> QModelIndex:  # type: ignore[override]
        if not index.isValid():
            return QModelIndex()

        child_node = index.internalPointer()
        parent_node = child_node.parent_node

        if parent_node == self.root_node or parent_node is None:
            return QModelIndex()

        return self.createIndex(parent_node.row(), 0, parent_node)

    def find_index_for_message_id(
        self,
        msg_id: Any,
        parent_idx: QModelIndex | Any = QModelIndex(),
        *,
        apenas_populados: bool = False,
    ) -> QModelIndex:
        from editor.views.widget_editor_dados import _get_id

        if self.root_message and _get_id(self.root_message) == msg_id:
            return self.index(0, 0)

        if apenas_populados:
            parent_node = parent_idx.internalPointer() if parent_idx.isValid() else self.root_node
            if parent_node is not self.root_node and not parent_node._is_populated:
                return QModelIndex()
            rows = len(parent_node.children)
        else:
            rows = self.rowCount(parent_idx)

        for r in range(rows):
            idx = self.index(r, 0, parent_idx)
            node = idx.internalPointer()
            if node:
                if node.message is not None:
                    if _get_id(node.message) == msg_id:
                        return idx
                    resolved = node._resolve_transparency(node.message)
                    if resolved is not None and _get_id(resolved) == msg_id:
                        return idx
                child_match = self.find_index_for_message_id(
                    msg_id, idx, apenas_populados=apenas_populados
                )
                if child_match.isValid():
                    return child_match
        return QModelIndex()

    def find_index_for_path(
        self, path: str, parent_idx: QModelIndex | Any = QModelIndex()
    ) -> QModelIndex:
        from editor.views.widget_editor_dados import get_node_path

        if self.root_message and path == "node:Croqui":
            return self.index(0, 0)

        rows = self.rowCount(parent_idx)
        for r in range(rows):
            idx = self.index(r, 0, parent_idx)
            node = idx.internalPointer()
            if node:
                if get_node_path(node) == path:
                    return idx
                child_match = self.find_index_for_path(path, idx)
                if child_match.isValid():
                    return child_match
        return QModelIndex()

    def find_expando_index(
        self, msg_id: Any, campo: str, *, apenas_populados: bool = False
    ) -> QModelIndex:
        parent_idx = self.find_index_for_message_id(msg_id, apenas_populados=apenas_populados)
        if not parent_idx.isValid():
            return QModelIndex()

        parent_node = parent_idx.internalPointer()
        if apenas_populados:
            if not parent_node._is_populated:
                return QModelIndex()
        else:
            parent_node._populate_children()

        if (
            getattr(parent_node, "campo_repeated_direto", None) is not None
            and parent_node.campo_repeated_direto.name == campo
        ):
            return parent_idx

        for r in range(len(parent_node.children)):
            child = parent_node.children[r]
            if child.is_expando and child.descriptor and child.descriptor.name == campo:
                return self.index(r, 0, parent_idx)

        return QModelIndex()

    @staticmethod
    def _obter_dono_e_descritor_container(exp_node: ProtobufNode) -> tuple[Any | None, Any | None]:
        """Retorna (mensagem_dona, field_descriptor) para um nó expando ou SecaoPaginas."""
        if getattr(exp_node, "campo_repeated_direto", None) is not None:
            return exp_node.message, exp_node.campo_repeated_direto
        parent_node = exp_node.parent_node
        if parent_node is not None:
            return parent_node.message, exp_node.descriptor
        return None, None

    def notificar_campo_alterado(self, msg_id: Any, campo: str, novo_valor: Any) -> None:
        # Atualiza o nó se o campo modificado for relevante para o rótulo
        idx = self.find_index_for_message_id(msg_id, apenas_populados=True)
        if idx.isValid():
            self.dataChanged.emit(idx, idx)

    _on_campo_alterado = notificar_campo_alterado

    def notificar_item_repeated_alterado(
        self, msg_id: Any, campo: str, index: int, novo_valor: Any
    ) -> None:
        exp_idx = self.find_expando_index(msg_id, campo, apenas_populados=True)
        if exp_idx.isValid():
            item_idx = self.index(index, 0, exp_idx)
            if item_idx.isValid():
                self.dataChanged.emit(item_idx, item_idx)

    _on_repeated_item_alterado = notificar_item_repeated_alterado

    def notificar_item_adicionado(self, msg_id: Any, campo: str, idx: int) -> None:
        exp_idx = self.find_expando_index(msg_id, campo, apenas_populados=True)
        if not exp_idx.isValid():
            parent_idx = self.find_index_for_message_id(msg_id, apenas_populados=True)
            if parent_idx.isValid():
                self.dataChanged.emit(parent_idx, parent_idx)
            return

        exp_node = exp_idx.internalPointer()

        owner_msg, desc_campo = self._obter_dono_e_descritor_container(exp_node)
        if owner_msg is not None:
            try:
                repeated_field = getattr(owner_msg, campo)
                item_msg = repeated_field[idx]
            except (AttributeError, IndexError):
                return

            # 1. Corrige os índices dos filhos que estão após o novo índice
            for child in exp_node.children:
                if child.index_in_repeated is not None and child.index_in_repeated >= idx:
                    child.index_in_repeated += 1
                    child.name = f"[{child.index_in_repeated}]"

            # 2. Cria o novo nó, resolvendo a transparência para o item adicionado
            resolved_msg = exp_node._resolve_transparency(item_msg)

            new_node = ProtobufNode(
                name=f"[{idx}]",
                parent=None,
                descriptor=desc_campo,
                message=resolved_msg,
                index_in_repeated=idx,
                is_expando=False,
            )

            # 3. Notifica inserção
            self.beginInsertRows(exp_idx, idx, idx)
            new_node.parent_node = exp_node
            exp_node.children.insert(idx, new_node)
            self.endInsertRows()

            # 4. Atualiza contador do contêiner e rótulos deslocados
            self.dataChanged.emit(exp_idx, exp_idx)
            row_count = len(exp_node.children)
            if row_count > idx + 1:
                first_changed = self.index(idx + 1, 0, exp_idx)
                last_changed = self.index(row_count - 2, 0, exp_idx)
                self.dataChanged.emit(first_changed, last_changed)

    _on_item_adicionado = notificar_item_adicionado

    def notificar_item_removido(self, msg_id: Any, campo: str, idx: int) -> None:
        exp_idx = self.find_expando_index(msg_id, campo, apenas_populados=True)
        if not exp_idx.isValid():
            parent_idx = self.find_index_for_message_id(msg_id, apenas_populados=True)
            if parent_idx.isValid():
                self.dataChanged.emit(parent_idx, parent_idx)
            return

        exp_node = exp_idx.internalPointer()

        # 1. Encontra e remove o filho correspondente ao índice
        row_to_remove = -1
        for r in range(len(exp_node.children)):
            child = exp_node.children[r]
            if child.index_in_repeated == idx:
                row_to_remove = r
                break

        if row_to_remove != -1:
            self.beginRemoveRows(exp_idx, row_to_remove, row_to_remove)
            del exp_node.children[row_to_remove]
            self.endRemoveRows()

            # 2. Ajusta index_in_repeated dos nós restantes
            for child in exp_node.children:
                if child.index_in_repeated is not None and child.index_in_repeated > idx:
                    child.index_in_repeated -= 1
                    child.name = f"[{child.index_in_repeated}]"

            # 3. Atualiza o contador do contêiner e os rótulos
            self.dataChanged.emit(exp_idx, exp_idx)
            row_count = len(exp_node.children)
            if row_count > row_to_remove:
                first_changed = self.index(row_to_remove, 0, exp_idx)
                last_changed = self.index(row_count - 1, 0, exp_idx)
                self.dataChanged.emit(first_changed, last_changed)

    _on_item_removido = notificar_item_removido

    def notificar_item_movido(
        self, msg_id: Any, campo: str, index_from: int, index_to: int
    ) -> None:
        exp_idx = self.find_expando_index(msg_id, campo, apenas_populados=True)
        if not exp_idx.isValid():
            return

        exp_node = exp_idx.internalPointer()

        # QAbstractItemModel has beginMoveRows/endMoveRows.
        # But for QTreeView we must be careful with destination index.
        dest_idx = index_to if index_to < index_from else index_to + 1

        self.beginMoveRows(exp_idx, index_from, index_from, exp_idx, dest_idx)

        child = exp_node.children.pop(index_from)
        exp_node.children.insert(index_to, child)

        self.endMoveRows()

        # Atualiza os labels, index_in_repeated e referências de mensagens vivas
        owner_msg, _ = self._obter_dono_e_descritor_container(exp_node)
        repeated_field = getattr(owner_msg, campo) if owner_msg is not None else None

        min_idx = min(index_from, index_to)
        max_idx = max(index_from, index_to)

        for i in range(min_idx, max_idx + 1):
            c = exp_node.children[i]
            if c.index_in_repeated is not None:
                c.index_in_repeated = i
                c.name = f"[{i}]"
                if repeated_field is not None and 0 <= i < len(repeated_field):
                    nova_msg = exp_node.resolver_transparencia(repeated_field[i])
                    self.sincronizar_mensagem_recursiva(c, nova_msg)

        # Notifica mudanca visual
        first_changed = self.index(min_idx, 0, exp_idx)
        last_changed = self.index(max_idx, 0, exp_idx)
        self.dataChanged.emit(first_changed, last_changed)

    _on_item_movido = notificar_item_movido

    def sincronizar_mensagem_recursiva(self, node: ProtobufNode, nova_msg: Any) -> None:
        """Atualiza a referência de mensagem em 'node' e propaga recursivamente

        para seus filhos já populados no ProtobufTreeViewAdapter.
        """
        node.message = nova_msg
        if not node._is_populated or nova_msg is None:
            return

        campo_dir = getattr(node, "campo_repeated_direto", None)
        if campo_dir is not None:
            nome_campo_dir = campo_dir.name
            if hasattr(nova_msg, nome_campo_dir):
                sub_repeated = getattr(nova_msg, nome_campo_dir)
                for sub_child in node.children:
                    if sub_child.eh_no_adicao:
                        continue
                    if (
                        sub_child.index_in_repeated is not None
                        and 0 <= sub_child.index_in_repeated < len(sub_repeated)
                    ):
                        item_raw = sub_repeated[sub_child.index_in_repeated]
                        sub_nova_msg = node.resolver_transparencia(item_raw)
                        self.sincronizar_mensagem_recursiva(sub_child, sub_nova_msg)
            return

        for child in node.children:
            if child.eh_no_adicao:
                continue
            if child.is_expando:
                if child.descriptor and hasattr(nova_msg, child.descriptor.name):
                    sub_repeated = getattr(nova_msg, child.descriptor.name)
                    for sub_child in child.children:
                        if sub_child.eh_no_adicao:
                            continue
                        if (
                            sub_child.index_in_repeated is not None
                            and 0 <= sub_child.index_in_repeated < len(sub_repeated)
                        ):
                            item_raw = sub_repeated[sub_child.index_in_repeated]
                            sub_nova_msg = child.resolver_transparencia(item_raw)
                            self.sincronizar_mensagem_recursiva(sub_child, sub_nova_msg)
            else:
                if child.descriptor and hasattr(nova_msg, child.descriptor.name):
                    sub_raw = getattr(nova_msg, child.descriptor.name)
                    sub_nova_msg = child.resolver_transparencia(sub_raw)
                    self.sincronizar_mensagem_recursiva(child, sub_nova_msg)
