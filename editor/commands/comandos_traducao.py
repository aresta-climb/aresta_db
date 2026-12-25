# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Comandos Undo/Redo (`ComandoEditor`) para edição individual e em lote de traduções
de croquis no buffer transacional em memória do `CroquiModel`.

Nenhuma mutação deste módulo toca diretamente o diretório `i18n/` no disco: os
sidecars são persistidos/removidos exclusivamente em `CroquiModel.extrair_arquivos_e_serializar`,
garantindo compatibilidade total com `GerenciadorDiario`, Undo/Redo e descarte (`Discard`).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtGui import QUndoCommand

from editor.commands.comandos_protobuf import ComandoEditor
from editor.core.traducoes_croqui import EntradaTraducao, normalizar_tag_bcp47
from editor.models.croqui_model import CroquiModel


def _normalizar_origem(valor: Any) -> str:
    texto = str(valor or "humano").strip().lower()
    return "ia" if texto == "ia" else "humano"


def _mascarar_texto_anonimizado(texto: str | None) -> str | None:
    if texto is None:
        return None
    return f"<str len={len(texto)}>"


class ComandoSalvarTraducao(ComandoEditor):
    """Salva, atualiza ou remove (quando texto vazio) uma única tradução no buffer em memória."""

    ID_COMANDO = 1009

    def __init__(
        self,
        model: CroquiModel,
        idioma: str,
        uid: str,
        campo: str,
        texto_novo: str,
        hash_origem: str,
        origem: str = "humano",
        *,
        pode_mesclar: bool = False,
        session_id: int | str | None = None,
        texto_anterior: str | None = None,
        hash_anterior: str | None = None,
        origem_anterior: str | None = None,
        entrada_anterior_existe: bool | None = None,
        parent: QUndoCommand | None = None,
    ) -> None:
        super().__init__(parent)
        self.model = model
        self.idioma = normalizar_tag_bcp47(idioma) or idioma.strip()
        self.uid = uid.strip()
        self.campo = campo.strip()
        self.texto_novo = texto_novo
        self.hash_origem = hash_origem.strip().lower()
        self.origem: str = _normalizar_origem(origem)
        self.pode_mesclar: bool = bool(pode_mesclar or (session_id is not None))
        self.session_id: int | str | None = session_id

        if entrada_anterior_existe is None:
            atual = model.obter_entrada_traducao_memoria(self.idioma, self.uid, self.campo)
            if atual is not None:
                self.entrada_anterior_existe = True
                self.texto_anterior: str | None = atual.texto
                self.hash_anterior: str | None = atual.hash_origem
                self.origem_anterior: str | None = atual.origem
            else:
                self.entrada_anterior_existe = False
                self.texto_anterior = None
                self.hash_anterior = None
                self.origem_anterior = None
        else:
            self.entrada_anterior_existe = bool(entrada_anterior_existe)
            self.texto_anterior = texto_anterior
            self.hash_anterior = hash_anterior
            self.origem_anterior = (
                _normalizar_origem(origem_anterior) if origem_anterior is not None else None
            )

        self.setText(f"Traduzir [{self.idioma}] {self.campo}")

    def id(self) -> int:
        """Retorna identificador de mesclagem quando o comando pode coalescer digitação."""
        return self.ID_COMANDO if self.pode_mesclar else -1

    def mergeWith(self, outro: QUndoCommand) -> bool:
        """Mescla digitações consecutivas na mesma sessão de foco para o mesmo campo/idioma."""
        if not isinstance(outro, ComandoSalvarTraducao):
            return False
        if not self.pode_mesclar or not outro.pode_mesclar:
            return False
        if (
            self.idioma != outro.idioma
            or self.uid != outro.uid
            or self.campo != outro.campo
            or self.session_id != outro.session_id
        ):
            return False
        self.texto_novo = outro.texto_novo
        self.hash_origem = outro.hash_origem
        self.origem = outro.origem
        self.executar_redo()
        return True

    def executar_redo(self) -> None:
        """Aplica a nova entrada (ou remove se texto vazio) no buffer de traduções."""
        if self.texto_novo.strip():
            entrada = EntradaTraducao(
                texto=self.texto_novo,
                hash_origem=self.hash_origem,
                origem=self.origem,
            )
            self.model.definir_entrada_traducao_memoria(self.idioma, self.uid, self.campo, entrada)
        else:
            self.model.definir_entrada_traducao_memoria(self.idioma, self.uid, self.campo, None)

    def undo(self) -> None:
        """Restaura a entrada anterior (ou remove se não existia) no buffer de traduções."""
        if self.entrada_anterior_existe and self.texto_anterior is not None:
            entrada_ant = EntradaTraducao(
                texto=self.texto_anterior,
                hash_origem=self.hash_anterior or "",
                origem=self.origem_anterior or "humano",
            )
            self.model.definir_entrada_traducao_memoria(
                self.idioma, self.uid, self.campo, entrada_ant
            )
        else:
            self.model.definir_entrada_traducao_memoria(self.idioma, self.uid, self.campo, None)

    def serializar(self, anonimizado: bool = False) -> dict[str, Any]:
        """Serializa integralmente o comando para persistência no `GerenciadorDiario`."""
        texto_novo = (
            _mascarar_texto_anonimizado(self.texto_novo) if anonimizado else self.texto_novo
        )
        texto_ant = (
            _mascarar_texto_anonimizado(self.texto_anterior) if anonimizado else self.texto_anterior
        )
        return {
            "classe": "ComandoSalvarTraducao",
            "idioma": self.idioma,
            "uid": self.uid,
            "campo": self.campo,
            "texto_novo": texto_novo,
            "hash_origem": self.hash_origem,
            "origem": self.origem,
            "pode_mesclar": self.pode_mesclar,
            "session_id": self.session_id,
            "entrada_anterior_existe": self.entrada_anterior_existe,
            "texto_anterior": texto_ant,
            "hash_anterior": self.hash_anterior,
            "origem_anterior": self.origem_anterior,
        }

    @staticmethod
    def deserializar(dados: dict[str, Any], model: CroquiModel) -> ComandoSalvarTraducao:
        """Reconstrói `ComandoSalvarTraducao` a partir de seu dicionário serializado."""
        return ComandoSalvarTraducao(
            model=model,
            idioma=str(dados["idioma"]),
            uid=str(dados["uid"]),
            campo=str(dados["campo"]),
            texto_novo=str(dados["texto_novo"]),
            hash_origem=str(dados["hash_origem"]),
            origem=_normalizar_origem(dados.get("origem")),
            pode_mesclar=bool(dados.get("pode_mesclar", False)),
            session_id=dados.get("session_id"),
            texto_anterior=dados.get("texto_anterior"),
            hash_anterior=dados.get("hash_anterior"),
            origem_anterior=dados.get("origem_anterior"),
            entrada_anterior_existe=bool(dados.get("entrada_anterior_existe", False)),
        )


class ComandoSalvarLoteTraducoes(ComandoEditor):
    """Aplica um lote atômico de traduções de um idioma emitindo `traducoes_alteradas` uma só vez."""

    def __init__(
        self,
        model: CroquiModel,
        idioma: str,
        itens: Sequence[dict[str, Any]],
        *,
        anteriores: Sequence[dict[str, Any]] | None = None,
        parent: QUndoCommand | None = None,
    ) -> None:
        super().__init__(parent)
        self.model = model
        self.idioma = normalizar_tag_bcp47(idioma) or idioma.strip()
        self.itens: list[dict[str, Any]] = [
            {
                "uid": str(item["uid"]).strip(),
                "campo": str(item["campo"]).strip(),
                "texto": str(item["texto"]),
                "hash_origem": str(item["hash_origem"]).strip().lower(),
                "origem": _normalizar_origem(item.get("origem", "ia")),
            }
            for item in itens
        ]

        if anteriores is None:
            self.anteriores: list[dict[str, Any]] = []
            for item in self.itens:
                atual = model.obter_entrada_traducao_memoria(
                    self.idioma, item["uid"], item["campo"]
                )
                if atual is not None:
                    self.anteriores.append(
                        {
                            "uid": item["uid"],
                            "campo": item["campo"],
                            "existe": True,
                            "texto": atual.texto,
                            "hash_origem": atual.hash_origem,
                            "origem": atual.origem,
                        }
                    )
                else:
                    self.anteriores.append(
                        {
                            "uid": item["uid"],
                            "campo": item["campo"],
                            "existe": False,
                            "texto": None,
                            "hash_origem": None,
                            "origem": None,
                        }
                    )
        else:
            self.anteriores = [dict(ant) for ant in anteriores]

        self.setText(f"Salvar {len(self.itens)} tradução(ões) [{self.idioma}]")

    def executar_redo(self) -> None:
        """Aplica todas as entradas do lote no buffer em memória em uma única notificação."""
        mutacoes: list[tuple[str, str, EntradaTraducao | None]] = []
        for item in self.itens:
            if item["texto"].strip():
                entrada: EntradaTraducao | None = EntradaTraducao(
                    texto=item["texto"],
                    hash_origem=item["hash_origem"],
                    origem=_normalizar_origem(item["origem"]),
                )
            else:
                entrada = None
            mutacoes.append((item["uid"], item["campo"], entrada))
        self.model.aplicar_lote_traducoes_memoria(self.idioma, mutacoes)

    def undo(self) -> None:
        """Restaura o snapshot prévio de todas as entradas alteradas em uma única notificação."""
        mutacoes: list[tuple[str, str, EntradaTraducao | None]] = []
        for ant in reversed(self.anteriores):
            if ant.get("existe") and ant.get("texto") is not None:
                entrada: EntradaTraducao | None = EntradaTraducao(
                    texto=str(ant["texto"]),
                    hash_origem=str(ant.get("hash_origem") or ""),
                    origem=_normalizar_origem(ant.get("origem")),
                )
            else:
                entrada = None
            mutacoes.append((str(ant["uid"]), str(ant["campo"]), entrada))
        self.model.aplicar_lote_traducoes_memoria(self.idioma, mutacoes)

    def serializar(self, anonimizado: bool = False) -> dict[str, Any]:
        """Serializa o lote completo (itens e snapshots anteriores) para o `GerenciadorDiario`."""
        itens_ser = [
            {**i, "texto": _mascarar_texto_anonimizado(str(i["texto"]))} if anonimizado else dict(i)
            for i in self.itens
        ]
        anteriores_ser = [
            {**a, "texto": _mascarar_texto_anonimizado(a.get("texto"))} if anonimizado else dict(a)
            for a in self.anteriores
        ]
        return {
            "classe": "ComandoSalvarLoteTraducoes",
            "idioma": self.idioma,
            "itens": itens_ser,
            "anteriores": anteriores_ser,
        }

    @staticmethod
    def deserializar(dados: dict[str, Any], model: CroquiModel) -> ComandoSalvarLoteTraducoes:
        """Reconstrói `ComandoSalvarLoteTraducoes` a partir de seu dicionário serializado."""
        return ComandoSalvarLoteTraducoes(
            model=model,
            idioma=str(dados["idioma"]),
            itens=dados.get("itens", []),
            anteriores=dados.get("anteriores", []),
        )
