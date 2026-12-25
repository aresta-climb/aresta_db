# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from typing import Any, cast

from google.protobuf.message import Message
from PySide6.QtCore import QObject, Signal

from editor.core.nomes_arquivos import garantir_nome_arquivo_md_seguro
from editor.models.readonly_proxy import _copia_segura
from scripts.gerenciar_uids_lib import gerar_uid, validar_uid

CAMPOS_REPEATED_COM_UID_INDEXADO: frozenset[str] = frozenset(
    {"subpaginas", "setores_ou_grupos", "setores", "escaladas", "enfiadas"}
)


class CroquiModel(QObject):
    """
    Modelo de domínio que encapsula os dados do Croqui (Protobuf).
    Emite sinais Qt quando ocorre alguma mutação nos dados subjacentes.
    As mutações devem ser feitas EXCLUSIVAMENTE via Comandos na arquitetura MVC.
    """

    # Sinais genéricos para a View assinar
    dado_alterado = Signal(object, str)  # msg_pai, campo_nome
    repeated_adicionado = Signal(object, str, int)  # msg_pai, campo_nome, indice
    repeated_removido = Signal(object, str, int)  # msg_pai, campo_nome, indice
    repeated_item_alterado = Signal(object, str, int)  # msg_pai, campo_nome, indice
    repeated_movido = Signal(object, str, int, int)  # msg_pai, campo_nome, index_from, index_to
    oneof_alterado = Signal(object, str)  # msg_pai, oneof_nome
    foco_requisitado = Signal(object)  # msg_id
    imagem_alterada = Signal(str)  # caminho_relativo_imagem
    traducoes_alteradas = Signal(str)  # codigo_idioma_iso
    croqui_salvo = Signal()

    @staticmethod
    def __desembrulhar_proxy(obj: Any) -> Any:
        from editor.models.readonly_proxy import (
            ReadOnlyExtensionProxy,
            ReadOnlyListProxy,
            ReadOnlyProxy,
        )

        if isinstance(obj, ReadOnlyProxy):
            return object.__getattribute__(obj, "_obj")
        if isinstance(obj, ReadOnlyExtensionProxy):
            return object.__getattribute__(obj, "_obj")
        if isinstance(obj, ReadOnlyListProxy):
            return object.__getattribute__(obj, "_lst")
        return obj

    def __init__(self, croqui: Any, parent: Any = None) -> None:
        super().__init__(parent)
        self.__croqui: Any = croqui
        from editor.models.readonly_proxy import ReadOnlyProxy

        self.__croqui_proxy: Any = ReadOnlyProxy(self.__croqui)
        self._imagens_em_memoria: dict[str, bytes] = {}
        self._imagens_removidas: set[str] = set()
        self._anexos_em_memoria: dict[str, bytes] = {}
        self._traducoes_em_memoria: dict[str, Any] = {}
        self._traducoes_modificadas: set[str] = set()
        self._traducoes_removidas: set[str] = set()
        self._cache_json_original: dict[str, dict[str, Any]] = {}
        self._caminho_db_atual: Any = None
        from editor.models.indice_uids_model import IndiceUidsModel

        self._indice_uids: Any = IndiceUidsModel(self.__croqui, parent=self)

    @classmethod
    def criar_de_pacote_carregado(cls, pacote: Any, parent: Any = None) -> "CroquiModel":
        """
        Instancia um `CroquiModel` na thread principal do Qt reutilizando a árvore Protobuf
        e o cache JSON já hidratados em background (`PacoteCroquiCarregado`), sem I/O de disco.
        """
        instancia = cls(pacote.croqui_msg, parent=parent)
        instancia.definir_caminho_db(pacote.caminho_db)
        instancia._cache_json_original.update(pacote.cache_json_original)
        if getattr(pacote, "traducoes_em_memoria", None):
            instancia._traducoes_em_memoria.update(pacote.traducoes_em_memoria)
        return instancia

    def _obter_dict_json_original(self, json_str: str) -> dict[str, Any]:
        d_original = self._cache_json_original.get(json_str)
        if d_original is None:
            import json

            carregado = json.loads(json_str)
            d_original = carregado if isinstance(carregado, dict) else {}
            self._cache_json_original[json_str] = d_original
        return d_original

    @property
    def indice_uids(self) -> Any:
        """Retorna o modelo de índice de UIDs universal do croqui."""
        return self._indice_uids

    def obter_indice_uids(self) -> Any:
        """Retorna o modelo de índice de UIDs universal do croqui."""
        return self._indice_uids

    def obter_objeto_por_uid(self, uid: str | None) -> Any | None:
        """Retorna a instância da mensagem Protobuf correspondente ao UID ou None se não existir."""
        if not uid:
            return None
        if hasattr(self, "_indice_uids") and self._indice_uids is not None:
            obj = self._indice_uids.obter_objeto(str(uid))
            if obj is not None:
                return obj
        from editor.commands.comandos_protobuf import navegar_para_alvo

        return navegar_para_alvo(self.__croqui, str(uid), getattr(self, "_indice_uids", None))

    def definir_caminho_db(self, caminho_db: Any) -> None:
        """Define o caminho base do banco de dados/croqui no disco para busca de arquivos."""
        from pathlib import Path

        self._caminho_db_atual = Path(caminho_db) if caminho_db else None

    def obter_caminho_db_atual(self) -> Any | None:
        """Retorna o `Path` do diretório de banco do croqui atualmente vinculado, ou `None`."""
        return self._caminho_db_atual

    @staticmethod
    def _normalizar_caminho_imagem(caminho_relativo: str) -> str:
        caminho_padrao = str(caminho_relativo).strip().replace("\\", "/")
        while caminho_padrao.startswith("./"):
            caminho_padrao = caminho_padrao[2:]
        return caminho_padrao

    def obter_bytes_imagem(self, caminho_relativo: str) -> Any:
        """
        Obtém os bytes da imagem.
        Verifica primeiro o buffer em memória; respeita tombstones de remoção pendente;
        se não encontrar, tenta ler do disco no caminho_db_atual.
        """
        if not caminho_relativo:
            return None
        caminho_padrao = self._normalizar_caminho_imagem(caminho_relativo)
        if caminho_padrao in self._imagens_em_memoria:
            return self._imagens_em_memoria[caminho_padrao]
        if caminho_padrao in self._imagens_removidas:
            return None
        if self._caminho_db_atual:
            caminho_disco = self._caminho_db_atual / caminho_padrao
            if caminho_disco.exists() and caminho_disco.is_file():
                try:
                    return caminho_disco.read_bytes()
                except OSError as exc:
                    from editor.core.telemetria import reportar_erro

                    reportar_erro(
                        exc,
                        etapa="croqui_model_ler_imagem",
                        mensagem=f"Falha ao ler bytes da imagem '{caminho_padrao}' no disco",
                    )
                    return None
        return None

    def definir_imagem_memoria(self, caminho_relativo: str, bytes_conteudo: bytes) -> None:
        """Armazena os bytes de uma imagem no buffer em memória RAM, limpa tombstone e emite sinal."""
        caminho_padrao = self._normalizar_caminho_imagem(caminho_relativo)
        self._imagens_removidas.discard(caminho_padrao)
        self._imagens_em_memoria[caminho_padrao] = bytes_conteudo
        self.imagem_alterada.emit(caminho_padrao)

    def remover_imagem_memoria(self, caminho_relativo: str) -> None:
        """
        Remove os bytes de uma imagem da memória RAM e, se o arquivo existir no disco,
        marca um tombstone reversível para ocultá-lo imediatamente e removê-lo no salvamento.
        """
        caminho_padrao = self._normalizar_caminho_imagem(caminho_relativo)
        estava_em_ram = caminho_padrao in self._imagens_em_memoria
        estava_removida = caminho_padrao in self._imagens_removidas
        existe_no_disco = bool(
            self._caminho_db_atual and (self._caminho_db_atual / caminho_padrao).is_file()
        )
        self._imagens_em_memoria.pop(caminho_padrao, None)
        if existe_no_disco:
            self._imagens_removidas.add(caminho_padrao)
        if estava_em_ram or existe_no_disco or estava_removida:
            self.imagem_alterada.emit(caminho_padrao)

    def obter_imagens_em_memoria(self) -> dict[str, bytes]:
        """Retorna uma cópia do dicionário de imagens no buffer de memória."""
        return dict(self._imagens_em_memoria)

    def obter_imagens_removidas(self) -> set[str]:
        """Retorna uma cópia do conjunto de imagens marcadas para remoção (tombstones)."""
        return set(self._imagens_removidas)

    def limpar_imagens_em_memoria(self) -> None:
        """Limpa o buffer de imagens em memória."""
        self._imagens_em_memoria.clear()

    def notificar_croqui_salvo(self) -> None:
        """Notifica as views conectadas que o croqui foi salvo e sincronizado com o disco."""
        self.croqui_salvo.emit()

    def obter_bytes_anexo(self, caminho_relativo: str) -> bytes | None:
        """
        Obtém os bytes do documento anexo.
        Verifica primeiro o buffer em memória; se não encontrar, tenta ler do disco no caminho_db_atual.
        """
        if not caminho_relativo:
            return None
        caminho_padrao = str(caminho_relativo).replace("\\", "/")
        if caminho_padrao in self._anexos_em_memoria:
            return self._anexos_em_memoria[caminho_padrao]
        if self._caminho_db_atual:
            caminho_disco = self._caminho_db_atual / caminho_padrao
            if caminho_disco.exists() and caminho_disco.is_file():
                try:
                    return cast(bytes, caminho_disco.read_bytes())
                except OSError as exc:
                    from editor.core.telemetria import reportar_erro

                    reportar_erro(
                        exc,
                        etapa="croqui_model_ler_anexo",
                        mensagem=f"Falha ao ler bytes do anexo '{caminho_padrao}' no disco",
                    )
                    return None
        return None

    def definir_anexo_memoria(self, caminho_relativo: str, bytes_conteudo: bytes) -> None:
        """Armazena os bytes de um documento anexo no buffer em memória RAM."""
        caminho_padrao = str(caminho_relativo).replace("\\", "/")
        self._anexos_em_memoria[caminho_padrao] = bytes_conteudo

    def remover_anexo_memoria(self, caminho_relativo: str) -> None:
        """Remove os bytes de um documento anexo do buffer em memória RAM."""
        caminho_padrao = str(caminho_relativo).replace("\\", "/")
        self._anexos_em_memoria.pop(caminho_padrao, None)

    def obter_anexos_em_memoria(self) -> dict[str, bytes]:
        """Retorna uma cópia do dicionário de anexos no buffer de memória."""
        return dict(self._anexos_em_memoria)

    def limpar_anexos_em_memoria(self) -> None:
        """Limpa o buffer de anexos em memória."""
        self._anexos_em_memoria.clear()

    def obter_sidecar_traducao(self, idioma: str) -> Any | None:
        """Retorna o `SidecarTraducao` de um idioma a partir do buffer em memória (zero I/O)."""
        from editor.core.traducoes_croqui import normalizar_tag_bcp47

        loc = normalizar_tag_bcp47(idioma) or idioma.strip()
        return self._traducoes_em_memoria.get(loc)

    def obter_traducoes_em_memoria(self) -> dict[str, Any]:
        """Retorna uma cópia rasa do mapa `{idioma: SidecarTraducao}` mantido em memória."""
        return dict(self._traducoes_em_memoria)

    def obter_entrada_traducao_memoria(self, idioma: str, uid: str, campo: str) -> Any | None:
        """Obtém uma `EntradaTraducao` específica no buffer em memória ou `None`."""
        sidecar = self.obter_sidecar_traducao(idioma)
        if sidecar is None:
            return None
        return sidecar.entidades.get(uid, {}).get(campo)

    def definir_sidecar_traducao_memoria(self, idioma: str, sidecar: Any | None) -> None:
        """Substitui ou remove o sidecar de um idioma no buffer em memória e emite `traducoes_alteradas`."""
        from editor.core.traducoes_croqui import normalizar_tag_bcp47

        loc = normalizar_tag_bcp47(idioma) or idioma.strip()
        if sidecar is None or not getattr(sidecar, "entidades", None):
            self._traducoes_em_memoria.pop(loc, None)
            self._traducoes_modificadas.discard(loc)
            self._traducoes_removidas.add(loc)
        else:
            self._traducoes_removidas.discard(loc)
            self._traducoes_em_memoria[loc] = sidecar
            self._traducoes_modificadas.add(loc)
        self.traducoes_alteradas.emit(loc)

    def definir_entrada_traducao_memoria(
        self, idioma: str, uid: str, campo: str, entrada: Any | None
    ) -> None:
        """Atualiza ou remove uma única entrada `(uid, campo)` em memória e emite `traducoes_alteradas`."""
        self.aplicar_lote_traducoes_memoria(idioma, [(uid, campo, entrada)])

    def aplicar_lote_traducoes_memoria(
        self,
        idioma: str,
        mutacoes: list[tuple[str, str, Any | None]],
    ) -> None:
        """Aplica em lote atualizações/remoções no sidecar em memória com uma única emissão de sinal."""
        from editor.core.traducoes_croqui import SidecarTraducao, normalizar_tag_bcp47

        loc = normalizar_tag_bcp47(idioma) or idioma.strip()
        atual = self._traducoes_em_memoria.get(loc)
        entidades: dict[str, dict[str, Any]] = (
            {u: dict(campos) for u, campos in atual.entidades.items()} if atual is not None else {}
        )
        for uid, campo, entrada in mutacoes:
            if entrada is None:
                campos_u = entidades.get(uid)
                if campos_u is not None:
                    campos_u.pop(campo, None)
                    if not campos_u:
                        entidades.pop(uid, None)
            else:
                entidades.setdefault(uid, {})[campo] = entrada

        if entidades:
            self._traducoes_removidas.discard(loc)
            self._traducoes_em_memoria[loc] = SidecarTraducao(idioma=loc, entidades=entidades)
            self._traducoes_modificadas.add(loc)
        else:
            self._traducoes_em_memoria.pop(loc, None)
            self._traducoes_modificadas.discard(loc)
            self._traducoes_removidas.add(loc)
        self.traducoes_alteradas.emit(loc)

    def limpar_traducoes_em_memoria(self) -> None:
        """Limpa completamente o buffer transacional de traduções em memória."""
        self._traducoes_em_memoria.clear()
        self._traducoes_modificadas.clear()
        self._traducoes_removidas.clear()

    def confirmar_traducoes_persistidas(
        self,
        *,
        salvos: dict[str, Any] | None = None,
        removidos: set[str] | None = None,
    ) -> None:
        """
        Limpa marcações dirty de traduções após persistência confirmada em background,
        preservando eventuais edições concorrentes ocorridas durante o salvamento.
        """
        if salvos:
            for loc, sidecar_salvo in salvos.items():
                if self._traducoes_em_memoria.get(loc) is sidecar_salvo:
                    self._traducoes_modificadas.discard(loc)
        if removidos:
            for loc in removidos:
                if loc not in self._traducoes_em_memoria:
                    self._traducoes_removidas.discard(loc)

    def obter_croqui_readonly(self) -> Any:
        """Retorna uma view somente leitura do Croqui encapsulado."""
        return self.__croqui_proxy

    def _set_primitivo(self, msg: Any, campo_nome: str, valor_novo: Any) -> None:
        msg = self.__desembrulhar_proxy(msg)
        if valor_novo is None:
            try:
                msg.ClearField(campo_nome)
            except ValueError:
                pass
        elif isinstance(valor_novo, str) and valor_novo == "":
            try:
                msg.ClearField(campo_nome)
            except ValueError:
                pass
        else:
            valor_seguro = _copia_segura(valor_novo)
            if isinstance(valor_seguro, Message):
                getattr(msg, campo_nome).CopyFrom(valor_seguro)
            else:
                setattr(msg, campo_nome, valor_seguro)

        if hasattr(self, "_indice_uids") and self._indice_uids is not None:
            from editor.models.indice_uids_model import TipoEntidadeUid

            if campo_nome == "nome":
                uid = self._indice_uids.obter_uid_por_objeto(msg)
                if uid:
                    reg = self._indice_uids.obter(uid)
                    if reg:
                        if reg.tipo_id == TipoEntidadeUid.GRUPO:
                            self._indice_uids.atualizar_nome_grupo(uid, str(valor_novo or ""))
                        elif reg.tipo_id == TipoEntidadeUid.SETOR:
                            self._indice_uids.atualizar_nome_setor(uid, str(valor_novo or ""))
                        elif reg.tipo_id == TipoEntidadeUid.ESCALADA:
                            self._indice_uids.atualizar_nome_escalada(uid, str(valor_novo or ""))
                else:
                    self._indice_uids.carregar_do_croqui(self.__croqui)
            elif campo_nome == "titulo":
                uid = self._indice_uids.obter_uid_por_objeto(msg)
                if uid:
                    self._indice_uids.atualizar_titulo_pagina(uid, str(valor_novo or ""))

        self.dado_alterado.emit(msg, campo_nome)

    def _adicionar_repeated(self, msg: Any, campo_nome: str, index: int, valor: Any) -> None:
        msg = self.__desembrulhar_proxy(msg)
        repeated_container = getattr(msg, campo_nome)
        repeated_container.insert(index, _copia_segura(valor))
        if (
            campo_nome in CAMPOS_REPEATED_COM_UID_INDEXADO
            and hasattr(self, "_indice_uids")
            and self._indice_uids is not None
        ):
            self._indice_uids.carregar_do_croqui(self.__croqui)
        self.repeated_adicionado.emit(msg, campo_nome, index)

    def _remover_repeated(self, msg: Any, campo_nome: str, index: int) -> None:
        msg = self.__desembrulhar_proxy(msg)
        repeated_container = getattr(msg, campo_nome)
        repeated_container.pop(index)
        if (
            campo_nome in CAMPOS_REPEATED_COM_UID_INDEXADO
            and hasattr(self, "_indice_uids")
            and self._indice_uids is not None
        ):
            self._indice_uids.carregar_do_croqui(self.__croqui)
        self.repeated_removido.emit(msg, campo_nome, index)

    def _mover_repeated(self, msg: Any, campo_nome: str, index_from: int, index_to: int) -> None:
        msg = self.__desembrulhar_proxy(msg)
        repeated_container = getattr(msg, campo_nome)
        item = repeated_container.pop(index_from)
        repeated_container.insert(index_to, item)
        if (
            campo_nome in CAMPOS_REPEATED_COM_UID_INDEXADO
            and hasattr(self, "_indice_uids")
            and self._indice_uids is not None
        ):
            self._indice_uids.carregar_do_croqui(self.__croqui)
        self.repeated_movido.emit(msg, campo_nome, index_from, index_to)

    def _migrar_setor(
        self,
        pai_origem: Any,
        campo_origem: str,
        indice_origem: int,
        pai_destino: Any,
        campo_destino: str,
        indice_destino: int,
        novo_caminho: str | None = None,
    ) -> None:
        """
        Migra um setor de uma coleção/pai para outra, atualizando opcionalmente seu caminho_novo.
        Remove do pai de origem (emitindo repeated_removido) e insere no pai de destino
        (emitindo repeated_adicionado).
        """
        pai_origem = self.__desembrulhar_proxy(pai_origem)
        pai_destino = self.__desembrulhar_proxy(pai_destino)
        from aresta_api.proto.generated import croqui_pb2

        container_origem = getattr(pai_origem, campo_origem)
        item_removido = container_origem[indice_origem]

        arq_setor = croqui_pb2.ArquivoSetor()
        if campo_origem == "setores_ou_grupos":
            arq_setor.CopyFrom(item_removido.setor)
        else:
            arq_setor.CopyFrom(item_removido)

        if novo_caminho is not None:
            arq_setor.Extensions[
                croqui_pb2.ArquivoSetor.ext_metadados_arquivo
            ].caminho_novo = novo_caminho

        container_origem.pop(indice_origem)
        self.repeated_removido.emit(pai_origem, campo_origem, indice_origem)

        container_destino = getattr(pai_destino, campo_destino)
        if campo_destino == "setores_ou_grupos":
            sg = croqui_pb2.SetorOuGrupo()
            sg.setor.CopyFrom(arq_setor)
            container_destino.insert(indice_destino, sg)
        else:
            container_destino.insert(indice_destino, arq_setor)
        if hasattr(self, "_indice_uids") and self._indice_uids is not None:
            self._indice_uids.carregar_do_croqui(self.__croqui)
        self.repeated_adicionado.emit(pai_destino, campo_destino, indice_destino)

    def _alterar_repeated_item(
        self, msg: Any, campo_nome: str, index: int, valor_novo: Any
    ) -> None:
        msg = self.__desembrulhar_proxy(msg)
        repeated_container = getattr(msg, campo_nome)

        valor_seguro = _copia_segura(valor_novo)
        if isinstance(valor_seguro, Message):
            repeated_container[index].CopyFrom(valor_seguro)
        else:
            repeated_container[index] = valor_seguro
        if (
            campo_nome in CAMPOS_REPEATED_COM_UID_INDEXADO
            and hasattr(self, "_indice_uids")
            and self._indice_uids is not None
        ):
            self._indice_uids.carregar_do_croqui(self.__croqui)
        self.repeated_item_alterado.emit(msg, campo_nome, index)

    def _alterar_oneof(
        self, msg: Any, oneof_nome: str, nome_antigo: Any, campo_novo: Any, valor_novo: Any
    ) -> None:
        msg = self.__desembrulhar_proxy(msg)
        # Limpa o antigo se existir
        if nome_antigo is not None:
            msg.ClearField(nome_antigo)

        # Seta o novo
        if campo_novo is not None:
            valor_seguro = _copia_segura(valor_novo)
            if isinstance(valor_seguro, Message):
                getattr(msg, campo_novo).CopyFrom(valor_seguro)
            else:
                setattr(msg, campo_novo, valor_seguro)

        campo_afetado = oneof_nome or nome_antigo or campo_novo
        if hasattr(self, "_indice_uids") and self._indice_uids is not None:
            self._indice_uids.carregar_do_croqui(self.__croqui)
        self.oneof_alterado.emit(msg, campo_afetado)
        if campo_novo or nome_antigo:
            self.dado_alterado.emit(msg, str(campo_novo or nome_antigo))

    def _alterar_metadados_caminho_novo(
        self, msg: Any, ext_descriptor: Any, valor_novo: Any
    ) -> None:
        msg = self.__desembrulhar_proxy(msg)
        if valor_novo is None or (isinstance(valor_novo, str) and valor_novo == ""):
            if msg.HasExtension(ext_descriptor):
                ext = msg.Extensions[ext_descriptor]
                ext.ClearField("caminho_novo")
                if not ext.ListFields():
                    msg.ClearExtension(ext_descriptor)
        else:
            msg.Extensions[ext_descriptor].caminho_novo = valor_novo
        self.dado_alterado.emit(msg, ext_descriptor.name)

    def carregar_arquivos_externos(self, caminho_db: Any) -> None:
        """Carrega e mescla no protobuf os arquivos externos de Setor/Grupo e Markdowns."""
        if not caminho_db:
            return

        from pathlib import Path

        from editor.core.carregador_croqui import hidratar_arquivos_externos_protobuf

        caminho_db_path = Path(caminho_db)
        self._caminho_db_atual = caminho_db_path
        if not caminho_db_path.exists():
            return

        hidratar_arquivos_externos_protobuf(
            self.__croqui,
            caminho_db_path,
            self._cache_json_original,
        )

        from editor.core.traducoes_croqui import (
            IDIOMA_ORIGINAL_PADRAO,
            ErroValidacaoTraducao,
            carregar_todos_sidecars_disco,
            validar_idioma_original,
        )

        idioma_orig_bruto = str(getattr(self.__croqui, "idioma_original", "") or "").strip()
        try:
            idioma_orig = (
                validar_idioma_original(idioma_orig_bruto)
                if idioma_orig_bruto
                else IDIOMA_ORIGINAL_PADRAO
            )
            sidecars_disco = carregar_todos_sidecars_disco(
                caminho_db_path, idioma_original=idioma_orig
            )
        except ErroValidacaoTraducao as exc_trad:
            from editor.core.telemetria import reportar_erro

            reportar_erro(
                exc_trad,
                etapa="carregar_traducoes_croqui",
                id_croqui=str(getattr(self.__croqui, "id", "") or ""),
            )
            sidecars_disco = {}
        self._traducoes_em_memoria = dict(sidecars_disco)
        self._traducoes_modificadas.clear()
        self._traducoes_removidas.clear()

        if hasattr(self, "_indice_uids") and self._indice_uids is not None:
            self._indice_uids.carregar_do_croqui(self.__croqui)

    def extrair_arquivos_e_serializar(
        self,
        caminho_db: Any,
        *,
        cache_md_out: dict[str, tuple[dict[str, Any] | None, str]] | None = None,
        corpos_brutos_md_out: dict[str, str] | None = None,
        traducoes_out: dict[str, Any] | None = None,
        persistir_no_disco: bool = True,
    ) -> dict[str, Any]:
        from pathlib import Path

        from google.protobuf.json_format import MessageToDict

        from aresta_api.proto.generated.croqui_pb2 import (
            ArquivoGrupo,
            ArquivoMapas,
            ArquivoMarkdown,
            ArquivoSetor,
            Croqui,
        )
        from editor.core.serializacao_util import (
            escrever_texto_se_modificado,
            sanitizar_dicionario_sem_extensoes,
            serializar_yaml,
        )

        caminho_db_path = Path(caminho_db)
        mesmo_db = (
            self._caminho_db_atual is not None
            and self._caminho_db_atual.resolve() == caminho_db_path.resolve()
        )
        if self._imagens_em_memoria:
            imagens_para_gravar = dict(self._imagens_em_memoria)
            for caminho_rel, bytes_orig in imagens_para_gravar.items():
                bytes_img = bytes_orig
                destino = caminho_db_path / caminho_rel
                destino.parent.mkdir(parents=True, exist_ok=True)
                if (
                    bytes_img.startswith(b"RIFF")
                    and len(bytes_img) > 16
                    and bytes_img[8:12] == b"WEBP"
                    and bytes_img[12:16] == b"VP8L"
                ):
                    from editor.core.transformacoes_imagem import converter_para_webp_disco

                    bytes_img = converter_para_webp_disco(bytes_img, qualidade=90)
                destino.write_bytes(bytes_img)
                if mesmo_db and self._imagens_em_memoria.get(caminho_rel) is bytes_orig:
                    self._imagens_em_memoria.pop(caminho_rel, None)

        if self._imagens_removidas:
            pasta_imagens_resolvida = (caminho_db_path / "imagens").resolve()
            for caminho_rem in set(self._imagens_removidas):
                if caminho_rem in self._imagens_em_memoria:
                    self._imagens_removidas.discard(caminho_rem)
                    continue
                alvo_rem = (caminho_db_path / caminho_rem).resolve()
                try:
                    alvo_rem.relative_to(pasta_imagens_resolvida)
                    dentro_de_imagens = alvo_rem != pasta_imagens_resolvida
                except ValueError:
                    dentro_de_imagens = False
                if not dentro_de_imagens:
                    from editor.core.registro_log import obter_logger

                    obter_logger("croqui_model").warning(
                        "Ignorando remoção de imagem fora de imagens/: %s",
                        caminho_rem,
                    )
                    self._imagens_removidas.discard(caminho_rem)
                    continue
                if alvo_rem.is_file():
                    alvo_rem.unlink(missing_ok=True)
                self._imagens_removidas.discard(caminho_rem)

        if self._anexos_em_memoria:
            for caminho_rel, bytes_anexo in self._anexos_em_memoria.items():
                destino = caminho_db_path / caminho_rel
                destino.parent.mkdir(parents=True, exist_ok=True)
                destino.write_bytes(bytes_anexo)

        if persistir_no_disco:
            if (
                self._traducoes_modificadas
                or self._traducoes_removidas
                or self._traducoes_em_memoria
            ):
                from editor.core.traducoes_croqui import salvar_sidecar_traducao

                pasta_i18n = caminho_db_path / "i18n"
                for loc_salvo in sorted(self._traducoes_em_memoria.keys()):
                    sidecar = self._traducoes_em_memoria.get(loc_salvo)
                    if sidecar is not None:
                        salvar_sidecar_traducao(pasta_i18n / f"{loc_salvo}.yaml", sidecar)
                    if mesmo_db:
                        self._traducoes_modificadas.discard(loc_salvo)
                for loc_rem in list(self._traducoes_removidas):
                    if loc_rem not in self._traducoes_em_memoria:
                        arq_rem = pasta_i18n / f"{loc_rem}.yaml"
                        if arq_rem.is_file():
                            arq_rem.unlink(missing_ok=True)
                    if mesmo_db:
                        self._traducoes_removidas.discard(loc_rem)
                if pasta_i18n.is_dir() and not any(pasta_i18n.iterdir()):
                    pasta_i18n.rmdir()
        elif traducoes_out is not None:
            traducoes_out["salvar"] = {
                loc: self._traducoes_em_memoria[loc]
                for loc in sorted(self._traducoes_modificadas)
                if loc in self._traducoes_em_memoria
            }
            traducoes_out["remover"] = {
                loc for loc in self._traducoes_removidas if loc not in self._traducoes_em_memoria
            }

        croqui_msg_copy = Croqui()
        croqui_msg_copy.CopyFrom(self.__croqui)

        if not validar_uid(croqui_msg_copy.uid):
            croqui_msg_copy.uid = gerar_uid()
            self.__croqui.uid = croqui_msg_copy.uid

        if croqui_msg_copy.HasField("paginas"):
            for secao_nome in ("regras", "explorar", "comunidade"):
                lista_copia = getattr(croqui_msg_copy.paginas, secao_nome).subpaginas
                lista_orig = (
                    getattr(self.__croqui.paginas, secao_nome).subpaginas
                    if self.__croqui.HasField("paginas")
                    else []
                )
                for idx_p, pag in enumerate(lista_copia):
                    if not validar_uid(pag.uid):
                        pag.uid = gerar_uid()
                        if len(lista_orig) > idx_p:
                            lista_orig[idx_p].uid = pag.uid

        for idx_pat, pat in enumerate(croqui_msg_copy.patrocinadores):
            if not validar_uid(pat.uid):
                pat.uid = gerar_uid()
                if len(self.__croqui.patrocinadores) > idx_pat:
                    self.__croqui.patrocinadores[idx_pat].uid = pat.uid

        def _reordenar_recursivamente(d_novo: Any, d_original: Any) -> Any:
            if isinstance(d_novo, list) and isinstance(d_original, list):
                res = []
                for item_novo, item_orig in zip(d_novo, d_original):
                    res.append(_reordenar_recursivamente(item_novo, item_orig))
                if len(d_novo) > len(d_original):
                    res.extend(d_novo[len(d_original) :])
                return res
            if not isinstance(d_novo, dict) or not isinstance(d_original, dict):
                return d_novo

            resultado: dict[str, Any] = {}
            for k in d_original.keys():
                if k in d_novo:
                    resultado[k] = _reordenar_recursivamente(d_novo.pop(k), d_original[k])

            for k, v in d_novo.items():
                resultado[k] = v
            return resultado

        def _limpar_e_garantir_mapas_dict(
            mapas_lista: list[dict[str, Any]], nome_para_uid: dict[str, str] | None = None
        ) -> None:
            for mapa_dict in mapas_lista:
                if not isinstance(mapa_dict, dict):
                    continue
                poi_id_para_uid: dict[str, str] = {}
                for poi_dict in mapa_dict.get("pontos_de_interesse", []):
                    if not isinstance(poi_dict, dict):
                        continue
                    if "label" in poi_dict and "rotulo" not in poi_dict:
                        poi_dict["rotulo"] = poi_dict.pop("label")
                    else:
                        poi_dict.pop("label", None)
                    if not validar_uid(poi_dict.get("uid", "")):
                        poi_dict["uid"] = gerar_uid()
                    if "id" in poi_dict:
                        poi_id_para_uid[str(poi_dict["id"])] = poi_dict["uid"]
                        poi_dict.pop("id", None)

                    poi_itens = []
                    if "uid" in poi_dict:
                        poi_itens.append(("uid", poi_dict.pop("uid")))
                    if "rotulo" in poi_dict:
                        poi_itens.append(("rotulo", poi_dict.pop("rotulo")))
                    poi_resto = list(poi_dict.items())
                    poi_dict.clear()
                    for k, v in poi_itens + poi_resto:
                        poi_dict[k] = v

                for ref_dict in mapa_dict.get("referencias", []):
                    if not isinstance(ref_dict, dict):
                        continue
                    if "pontos_uids" not in ref_dict and "ids" in ref_dict:
                        ref_dict["pontos_uids"] = [
                            poi_id_para_uid.get(str(pid), pid) for pid in ref_dict.get("ids", [])
                        ]
                    ref_dict.pop("ids", None)
                    ref_dict.pop("indice_mapa_alvo", None)
                    if not validar_uid(ref_dict.get("alvo_uid", "")):
                        alvo_nome = (
                            ref_dict.get("escalada")
                            or ref_dict.get("setor")
                            or ref_dict.get("grupo")
                        )
                        if nome_para_uid and alvo_nome and alvo_nome in nome_para_uid:
                            ref_dict["alvo_uid"] = nome_para_uid[alvo_nome]
                    if validar_uid(ref_dict.get("alvo_uid", "")):
                        ref_dict.pop("escalada", None)
                        ref_dict.pop("setor", None)
                        ref_dict.pop("grupo", None)

                    ref_itens = []
                    if "alvo_uid" in ref_dict:
                        ref_itens.append(("alvo_uid", ref_dict.pop("alvo_uid")))
                    if "pontos_uids" in ref_dict:
                        ref_itens.append(("pontos_uids", ref_dict.pop("pontos_uids")))
                    ref_resto = list(ref_dict.items())
                    ref_dict.clear()
                    for k, v in ref_itens + ref_resto:
                        ref_dict[k] = v

        def _salvar_objeto_com_frontmatter(
            caminho_arquivo: Any, dados_dict: dict[str, Any], json_original: str | None = None
        ) -> None:
            dados = sanitizar_dicionario_sem_extensoes(dados_dict)
            descricao = dados.pop("descricao", "")
            if descricao:
                descricao = str(descricao).replace("\r\n", "\n")

            if json_original:
                try:
                    d_original = self._obter_dict_json_original(json_original)
                    dados = _reordenar_recursivamente(dados, d_original)
                except Exception as e:
                    from editor.core.registro_log import obter_logger

                    obter_logger("croqui_model").warning(
                        "Falha ao decodificar JSON original do arquivo externo: %s", e
                    )

            if "uid" in dados:
                uid_val = dados.pop("uid")
                novo_dados = {"uid": uid_val}
                novo_dados.update(dados)
                dados = novo_dados

            for esc in dados.get("escaladas", []):
                if isinstance(esc, dict) and "uid" in esc:
                    esc_uid = esc.pop("uid")
                    novo_esc = {"uid": esc_uid}
                    novo_esc.update(esc)
                    esc.clear()
                    esc.update(novo_esc)

            chave_rel = Path(caminho_arquivo).relative_to(caminho_db_path).as_posix()
            if cache_md_out is not None:
                cache_md_out[chave_rel] = (dados, (descricao or "").strip())
            if corpos_brutos_md_out is not None:
                corpos_brutos_md_out[chave_rel] = descricao or ""
            if not persistir_no_disco:
                return

            yaml_str = serializar_yaml(dados, incluir_cabecalho_spdx=True).replace("\r\n", "\n")
            partes = [
                "---\n",
                yaml_str,
                "---\n",
            ]
            if descricao is not None:
                partes.append(descricao)
            escrever_texto_se_modificado(caminho_arquivo, "".join(partes))

        def _garantir_uids_setor(conteudo_setor: Any, ref_setor: Any) -> dict[str, str]:
            if not validar_uid(conteudo_setor.uid):
                conteudo_setor.uid = gerar_uid()
                if ref_setor.HasField("conteudo"):
                    ref_setor.conteudo.uid = conteudo_setor.uid

            nome_para_uid_vias: dict[str, str] = {}
            if conteudo_setor.nome:
                nome_para_uid_vias[conteudo_setor.nome] = conteudo_setor.uid

            for idx_esc, esc in enumerate(conteudo_setor.escaladas):
                if not validar_uid(esc.uid):
                    esc.uid = gerar_uid()
                    if (
                        ref_setor.HasField("conteudo")
                        and len(ref_setor.conteudo.escaladas) > idx_esc
                    ):
                        ref_setor.conteudo.escaladas[idx_esc].uid = esc.uid
                t = esc.WhichOneof("tipo")
                if t:
                    nome_via = getattr(esc, t).nome
                    if nome_via:
                        nome_para_uid_vias[nome_via] = esc.uid

            for idx_mapa, mapa in enumerate(conteudo_setor.mapas):
                for idx_poi, poi in enumerate(mapa.pontos_de_interesse):
                    if not validar_uid(poi.uid):
                        poi.uid = gerar_uid()
                        if (
                            ref_setor.HasField("conteudo")
                            and len(ref_setor.conteudo.mapas) > idx_mapa
                        ):
                            ref_m = ref_setor.conteudo.mapas[idx_mapa]
                            if len(ref_m.pontos_de_interesse) > idx_poi:
                                ref_m.pontos_de_interesse[idx_poi].uid = poi.uid
                for idx_ref, ref in enumerate(mapa.referencias):
                    if not validar_uid(ref.alvo_uid):
                        alvo_nome = (
                            getattr(ref, "escalada", "")
                            or getattr(ref, "setor", "")
                            or getattr(ref, "grupo", "")
                        )
                        if alvo_nome in nome_para_uid_vias:
                            ref.alvo_uid = nome_para_uid_vias[alvo_nome]
                            if (
                                ref_setor.HasField("conteudo")
                                and len(ref_setor.conteudo.mapas) > idx_mapa
                            ):
                                ref_m = ref_setor.conteudo.mapas[idx_mapa]
                                if len(ref_m.referencias) > idx_ref:
                                    ref_m.referencias[idx_ref].alvo_uid = ref.alvo_uid
            return nome_para_uid_vias

        def _extrair_arquivo_setor(arq_setor: Any, arq_setor_ref: Any) -> None:
            if not arq_setor.HasField("conteudo"):
                arq_setor.ClearExtension(ArquivoSetor.ext_metadados_arquivo)
                return
            ext = None
            if arq_setor_ref.HasExtension(ArquivoSetor.ext_metadados_arquivo):
                ext = arq_setor_ref.Extensions[ArquivoSetor.ext_metadados_arquivo]
            original_caminho = ext.caminho_original if ext else None
            proposto = ext.caminho_novo if ext and ext.caminho_novo else None
            novo_caminho = garantir_nome_arquivo_md_seguro(
                proposto,
                arq_setor.conteudo.nome,
                "setor",
                caminho_original=original_caminho,
            )

            if original_caminho and original_caminho != novo_caminho:
                old_file_path = caminho_db_path / original_caminho
                if old_file_path.exists():
                    try:
                        old_file_path.unlink()
                    except OSError as exc_unlink:
                        from editor.core.registro_log import obter_logger

                        obter_logger("croqui_model").warning(
                            "Falha ao remover arquivo antigo '%s': %s",
                            old_file_path.name,
                            exc_unlink,
                        )

            nome_para_uid = _garantir_uids_setor(arq_setor.conteudo, arq_setor_ref)
            conteudo_dict = MessageToDict(arq_setor.conteudo, preserving_proto_field_name=True)
            if "mapas" in conteudo_dict:
                _limpar_e_garantir_mapas_dict(conteudo_dict["mapas"], nome_para_uid=nome_para_uid)

            json_original = ext.dados_json_originais if ext and ext.dados_json_originais else None
            _salvar_objeto_com_frontmatter(
                caminho_db_path / novo_caminho, conteudo_dict, json_original=json_original
            )
            arq_setor.caminho = novo_caminho
            arq_setor.ClearField("conteudo")
            arq_setor.ClearExtension(ArquivoSetor.ext_metadados_arquivo)
            if ext:
                ext.caminho_original = novo_caminho

        def _extrair_arquivo_mapas(arq_mapas: Any, arq_mapas_ref: Any) -> None:
            from aresta_api.proto.generated.croqui_pb2 import ArquivoMapas

            if not arq_mapas.HasField("conteudo"):
                arq_mapas.ClearExtension(ArquivoMapas.ext_metadados_arquivo)
                return
            ext = None
            if arq_mapas_ref.HasExtension(ArquivoMapas.ext_metadados_arquivo):
                ext = arq_mapas_ref.Extensions[ArquivoMapas.ext_metadados_arquivo]
            original_caminho = ext.caminho_original if ext else None
            proposto = ext.caminho_novo if ext and ext.caminho_novo else None
            novo_caminho = garantir_nome_arquivo_md_seguro(
                proposto,
                None,
                "mapas_gerais",
                caminho_original=original_caminho,
            )

            if original_caminho and original_caminho != novo_caminho:
                old_file_path = caminho_db_path / original_caminho
                if old_file_path.exists():
                    try:
                        old_file_path.unlink()
                    except OSError as exc_unlink:
                        from editor.core.registro_log import obter_logger

                        obter_logger("croqui_model").warning(
                            "Falha ao remover arquivo antigo '%s': %s",
                            old_file_path.name,
                            exc_unlink,
                        )

            for mapa in arq_mapas.conteudo.mapas:
                for poi in mapa.pontos_de_interesse:
                    if not validar_uid(poi.uid):
                        poi.uid = gerar_uid()

            conteudo_dict = MessageToDict(arq_mapas.conteudo, preserving_proto_field_name=True)
            if "mapas" in conteudo_dict:
                _limpar_e_garantir_mapas_dict(conteudo_dict["mapas"])

            json_original = ext.dados_json_originais if ext and ext.dados_json_originais else None
            _salvar_objeto_com_frontmatter(
                caminho_db_path / novo_caminho, conteudo_dict, json_original=json_original
            )
            arq_mapas.caminho = novo_caminho
            arq_mapas.ClearField("conteudo")
            arq_mapas.ClearExtension(ArquivoMapas.ext_metadados_arquivo)
            if ext:
                ext.caminho_original = novo_caminho

        # Curadoria de Betas (curadoria_betas.yaml)
        if croqui_msg_copy.HasField("curadoria_betas"):
            from aresta_api.proto.generated.croqui_pb2 import ArquivoCuradoriaBetas

            arq_cur = croqui_msg_copy.curadoria_betas
            arq_cur_ref = self.__croqui.curadoria_betas
            if arq_cur.HasField("conteudo"):
                ext_cur = None
                if arq_cur_ref.HasExtension(ArquivoCuradoriaBetas.ext_metadados_arquivo):
                    ext_cur = arq_cur_ref.Extensions[ArquivoCuradoriaBetas.ext_metadados_arquivo]
                original_caminho_cur = (
                    ext_cur.caminho_original if ext_cur and ext_cur.caminho_original else None
                )
                proposto_cur = ext_cur.caminho_novo if ext_cur and ext_cur.caminho_novo else None
                novo_caminho_cur = proposto_cur or original_caminho_cur or "curadoria_betas.yaml"
                if not novo_caminho_cur.endswith(".yaml"):
                    novo_caminho_cur = f"{Path(novo_caminho_cur).stem}.yaml"

                escaladas_nao_vazias = [
                    esc
                    for esc in arq_cur.conteudo.escaladas
                    if esc.escalada_uid
                    and (
                        len(esc.betas_nao_scorados) > 0
                        or len(esc.betas_nao_revisados) > 0
                        or len(esc.betas_rejeitados) > 0
                    )
                ]
                del arq_cur.conteudo.escaladas[:]
                arq_cur.conteudo.escaladas.extend(escaladas_nao_vazias)

                if not escaladas_nao_vazias:
                    if persistir_no_disco:
                        for cam_antigo in {
                            original_caminho_cur,
                            novo_caminho_cur,
                            "curadoria_betas.md",
                        }:
                            if cam_antigo:
                                arq_disco = caminho_db_path / cam_antigo
                                if arq_disco.exists():
                                    try:
                                        arq_disco.unlink()
                                    except OSError as exc_cur_unlink:
                                        from editor.core.registro_log import obter_logger

                                        obter_logger("croqui_model").warning(
                                            "Falha ao remover arquivo de curadoria '%s': %s",
                                            arq_disco.name,
                                            exc_cur_unlink,
                                        )
                    croqui_msg_copy.ClearField("curadoria_betas")
                    if arq_cur_ref.HasExtension(ArquivoCuradoriaBetas.ext_metadados_arquivo):
                        arq_cur_ref.ClearExtension(ArquivoCuradoriaBetas.ext_metadados_arquivo)
                else:
                    for cam_obsoleto in {original_caminho_cur, "curadoria_betas.md"}:
                        if cam_obsoleto and cam_obsoleto != novo_caminho_cur:
                            old_cur_path = caminho_db_path / cam_obsoleto
                            if old_cur_path.exists():
                                try:
                                    old_cur_path.unlink()
                                except OSError as exc_old_cur:
                                    from editor.core.registro_log import obter_logger

                                    obter_logger("croqui_model").warning(
                                        "Falha ao remover curadoria obsoleta '%s': %s",
                                        old_cur_path.name,
                                        exc_old_cur,
                                    )

                    conteudo_cur_dict = sanitizar_dicionario_sem_extensoes(
                        MessageToDict(arq_cur.conteudo, preserving_proto_field_name=True)
                    )
                    if cache_md_out is not None:
                        cache_md_out[novo_caminho_cur] = (conteudo_cur_dict, "")
                    if persistir_no_disco:
                        yaml_cur_str = serializar_yaml(
                            conteudo_cur_dict, incluir_cabecalho_spdx=True
                        ).replace("\r\n", "\n")
                        escrever_texto_se_modificado(
                            caminho_db_path / novo_caminho_cur, yaml_cur_str
                        )
                    arq_cur.caminho = novo_caminho_cur
                    arq_cur.ClearField("conteudo")
                    arq_cur.ClearExtension(ArquivoCuradoriaBetas.ext_metadados_arquivo)
                    if ext_cur:
                        ext_cur.caminho_original = novo_caminho_cur
            else:
                arq_cur.ClearExtension(ArquivoCuradoriaBetas.ext_metadados_arquivo)

        # Mapas gerais, malha de estrada, mapa de navegação e Grupos/Setores na raiz do Croqui
        if croqui_msg_copy.HasField("mapas_gerais"):
            if croqui_msg_copy.mapas_gerais.HasField("conteudo"):
                _extrair_arquivo_mapas(croqui_msg_copy.mapas_gerais, self.__croqui.mapas_gerais)
            else:
                croqui_msg_copy.mapas_gerais.ClearExtension(ArquivoMapas.ext_metadados_arquivo)

        if croqui_msg_copy.HasField("malha_estrada"):
            from aresta_api.proto.generated.croqui_pb2 import ArquivoMalhaEstrada

            arq_malha = croqui_msg_copy.malha_estrada
            arq_malha_ref = self.__croqui.malha_estrada
            if arq_malha.HasField("conteudo"):
                ext_malha = None
                if arq_malha_ref.HasExtension(ArquivoMalhaEstrada.ext_metadados_arquivo):
                    ext_malha = arq_malha_ref.Extensions[ArquivoMalhaEstrada.ext_metadados_arquivo]
                original_caminho_malha = (
                    ext_malha.caminho_original if ext_malha and ext_malha.caminho_original else None
                )
                proposto_malha = (
                    ext_malha.caminho_novo if ext_malha and ext_malha.caminho_novo else None
                )
                novo_caminho_malha = (
                    proposto_malha or original_caminho_malha or "malha_estrada.yaml"
                )
                if not novo_caminho_malha.endswith(".yaml"):
                    novo_caminho_malha = f"{Path(novo_caminho_malha).stem}.yaml"

                if len(arq_malha.conteudo.nos) == 0:
                    if persistir_no_disco:
                        for cam_antigo in {original_caminho_malha, novo_caminho_malha}:
                            if cam_antigo and (caminho_db_path / cam_antigo).exists():
                                (caminho_db_path / cam_antigo).unlink()
                    croqui_msg_copy.ClearField("malha_estrada")
                    if arq_malha_ref.HasExtension(ArquivoMalhaEstrada.ext_metadados_arquivo):
                        arq_malha_ref.ClearExtension(ArquivoMalhaEstrada.ext_metadados_arquivo)
                else:
                    if original_caminho_malha and original_caminho_malha != novo_caminho_malha:
                        old_malha_path = caminho_db_path / original_caminho_malha
                        if old_malha_path.exists():
                            old_malha_path.unlink()

                    conteudo_malha_dict = sanitizar_dicionario_sem_extensoes(
                        MessageToDict(arq_malha.conteudo, preserving_proto_field_name=True)
                    )
                    if cache_md_out is not None:
                        cache_md_out[novo_caminho_malha] = (conteudo_malha_dict, "")
                    if persistir_no_disco:
                        yaml_malha_str = serializar_yaml(
                            conteudo_malha_dict, incluir_cabecalho_spdx=True
                        ).replace("\r\n", "\n")
                        escrever_texto_se_modificado(
                            caminho_db_path / novo_caminho_malha, yaml_malha_str
                        )
                    arq_malha.caminho = novo_caminho_malha
                    arq_malha.ClearField("conteudo")
                    arq_malha.ClearExtension(ArquivoMalhaEstrada.ext_metadados_arquivo)
                    if ext_malha:
                        ext_malha.caminho_original = novo_caminho_malha
            else:
                arq_malha.ClearExtension(ArquivoMalhaEstrada.ext_metadados_arquivo)

        if croqui_msg_copy.HasField("mapa_navegacao"):
            from aresta_api.proto.generated.croqui_pb2 import (
                ArquivoBaseVetorial,
                ArquivoMapaNavegacao,
            )
            from editor.core.storage import obter_nomes_arquivos_navegacao

            arq_nav = croqui_msg_copy.mapa_navegacao
            arq_nav_ref = self.__croqui.mapa_navegacao
            nome_padrao_nav, nome_padrao_base = obter_nomes_arquivos_navegacao()

            if arq_nav.HasField("conteudo"):
                # 1. Extrai base_vetorial aninhada (base_navegacao.yaml) se presente
                if arq_nav.conteudo.HasField("base_vetorial"):
                    arq_base = arq_nav.conteudo.base_vetorial
                    arq_base_ref = (
                        arq_nav_ref.conteudo.base_vetorial
                        if arq_nav_ref.HasField("conteudo")
                        and arq_nav_ref.conteudo.HasField("base_vetorial")
                        else None
                    )
                    if arq_base.HasField("conteudo"):
                        ext_base = None
                        if arq_base_ref is not None and arq_base_ref.HasExtension(
                            ArquivoBaseVetorial.ext_metadados_arquivo
                        ):
                            ext_base = arq_base_ref.Extensions[
                                ArquivoBaseVetorial.ext_metadados_arquivo
                            ]
                        orig_base = (
                            ext_base.caminho_original
                            if ext_base and ext_base.caminho_original
                            else None
                        )
                        prop_base = (
                            ext_base.caminho_novo if ext_base and ext_base.caminho_novo else None
                        )
                        novo_cam_base = prop_base or orig_base or nome_padrao_base
                        if not novo_cam_base.endswith(".yaml"):
                            novo_cam_base = f"{Path(novo_cam_base).stem}.yaml"

                        base_c = arq_base.conteudo
                        possui_base = bool(
                            len(base_c.feicoes_lineares) > 0
                            or len(base_c.poligonos) > 0
                            or len(base_c.curvas_nivel) > 0
                            or base_c.HasField("envelope")
                        )
                        if not possui_base:
                            if persistir_no_disco:
                                for cam_b in {orig_base, novo_cam_base}:
                                    if cam_b and (caminho_db_path / cam_b).exists():
                                        (caminho_db_path / cam_b).unlink()
                            arq_nav.conteudo.ClearField("base_vetorial")
                            if arq_base_ref is not None and arq_base_ref.HasExtension(
                                ArquivoBaseVetorial.ext_metadados_arquivo
                            ):
                                arq_base_ref.ClearExtension(
                                    ArquivoBaseVetorial.ext_metadados_arquivo
                                )
                        else:
                            if orig_base and orig_base != novo_cam_base:
                                old_b = caminho_db_path / orig_base
                                if old_b.exists():
                                    old_b.unlink()
                            base_dict = sanitizar_dicionario_sem_extensoes(
                                MessageToDict(base_c, preserving_proto_field_name=True)
                            )
                            if cache_md_out is not None:
                                cache_md_out[novo_cam_base] = (base_dict, "")
                            if persistir_no_disco:
                                yaml_base_str = serializar_yaml(
                                    base_dict, incluir_cabecalho_spdx=True
                                ).replace("\r\n", "\n")
                                escrever_texto_se_modificado(
                                    caminho_db_path / novo_cam_base, yaml_base_str
                                )
                            arq_base.caminho = novo_cam_base
                            arq_base.ClearField("conteudo")
                            arq_base.ClearExtension(ArquivoBaseVetorial.ext_metadados_arquivo)
                            if ext_base:
                                ext_base.caminho_original = novo_cam_base
                    else:
                        arq_base.ClearExtension(ArquivoBaseVetorial.ext_metadados_arquivo)

                # 2. Extrai mapa_navegacao (mapa_navegacao.yaml)
                ext_nav = None
                if arq_nav_ref.HasExtension(ArquivoMapaNavegacao.ext_metadados_arquivo):
                    ext_nav = arq_nav_ref.Extensions[ArquivoMapaNavegacao.ext_metadados_arquivo]
                orig_nav = (
                    ext_nav.caminho_original if ext_nav and ext_nav.caminho_original else None
                )
                prop_nav = ext_nav.caminho_novo if ext_nav and ext_nav.caminho_novo else None
                novo_cam_nav = prop_nav or orig_nav or nome_padrao_nav
                if not novo_cam_nav.endswith(".yaml"):
                    novo_cam_nav = f"{Path(novo_cam_nav).stem}.yaml"

                nav_c = arq_nav.conteudo
                nav_ref = (
                    arq_nav_ref.conteudo
                    if arq_nav_ref.WhichOneof("arquivo") == "conteudo"
                    else None
                )
                for col_nav in ("estacionamentos", "trechos", "marcos"):
                    lista_nav_copy = getattr(nav_c, col_nav)
                    lista_nav_ref = getattr(nav_ref, col_nav) if nav_ref is not None else []
                    for idx_n, item_n in enumerate(lista_nav_copy):
                        if not validar_uid(item_n.uid):
                            item_n.uid = gerar_uid()
                            if len(lista_nav_ref) > idx_n:
                                lista_nav_ref[idx_n].uid = item_n.uid
                possui_nav = bool(
                    len(nav_c.trechos) > 0
                    or len(nav_c.estacionamentos) > 0
                    or len(nav_c.destinos) > 0
                    or len(nav_c.marcos) > 0
                    or nav_c.HasField("base_vetorial")
                )
                if not possui_nav:
                    if persistir_no_disco:
                        for cam_n in {orig_nav, novo_cam_nav}:
                            if cam_n and (caminho_db_path / cam_n).exists():
                                (caminho_db_path / cam_n).unlink()
                    croqui_msg_copy.ClearField("mapa_navegacao")
                    if arq_nav_ref.HasExtension(ArquivoMapaNavegacao.ext_metadados_arquivo):
                        arq_nav_ref.ClearExtension(ArquivoMapaNavegacao.ext_metadados_arquivo)
                else:
                    if orig_nav and orig_nav != novo_cam_nav:
                        old_n = caminho_db_path / orig_nav
                        if old_n.exists():
                            old_n.unlink()
                    nav_dict = sanitizar_dicionario_sem_extensoes(
                        MessageToDict(nav_c, preserving_proto_field_name=True)
                    )
                    if isinstance(nav_dict, dict):
                        for col_nav in ("estacionamentos", "trechos", "marcos"):
                            for item_d in nav_dict.get(col_nav) or []:
                                if isinstance(item_d, dict) and "uid" in item_d:
                                    n_uid = item_d.pop("uid")
                                    novo_n = {"uid": n_uid}
                                    novo_n.update(item_d)
                                    item_d.clear()
                                    item_d.update(novo_n)
                    if cache_md_out is not None:
                        cache_md_out[novo_cam_nav] = (nav_dict, "")
                    if persistir_no_disco:
                        yaml_nav_str = serializar_yaml(
                            nav_dict, incluir_cabecalho_spdx=True
                        ).replace("\r\n", "\n")
                        escrever_texto_se_modificado(caminho_db_path / novo_cam_nav, yaml_nav_str)
                    arq_nav.caminho = novo_cam_nav
                    arq_nav.ClearField("conteudo")
                    arq_nav.ClearExtension(ArquivoMapaNavegacao.ext_metadados_arquivo)
                    if ext_nav:
                        ext_nav.caminho_original = novo_cam_nav
            else:
                arq_nav.ClearExtension(ArquivoMapaNavegacao.ext_metadados_arquivo)

        for idx_sg, sg in enumerate(croqui_msg_copy.setores_ou_grupos):
            sg_ref = self.__croqui.setores_ou_grupos[idx_sg]

            if sg.HasField("setor"):
                if sg.setor.HasField("conteudo"):
                    _extrair_arquivo_setor(sg.setor, sg_ref.setor)
                else:
                    sg.setor.ClearExtension(ArquivoSetor.ext_metadados_arquivo)

            elif sg.HasField("grupo"):
                if sg.grupo.HasField("conteudo"):
                    if not validar_uid(sg.grupo.conteudo.uid):
                        sg.grupo.conteudo.uid = gerar_uid()
                        if sg_ref.grupo.HasField("conteudo"):
                            sg_ref.grupo.conteudo.uid = sg.grupo.conteudo.uid

                    # Extrai os setores internos primeiro
                    for idx_setor, setor_arq in enumerate(sg.grupo.conteudo.setores):
                        setor_arq_ref = sg_ref.grupo.conteudo.setores[idx_setor]
                        if setor_arq.HasField("conteudo"):
                            _extrair_arquivo_setor(setor_arq, setor_arq_ref)
                        else:
                            setor_arq.ClearExtension(ArquivoSetor.ext_metadados_arquivo)

                    # Agora extrai o grupo
                    ext = None
                    if sg_ref.grupo.HasExtension(ArquivoGrupo.ext_metadados_arquivo):
                        ext = sg_ref.grupo.Extensions[ArquivoGrupo.ext_metadados_arquivo]
                    original_caminho = ext.caminho_original if ext else None
                    proposto = ext.caminho_novo if ext and ext.caminho_novo else None
                    novo_caminho = garantir_nome_arquivo_md_seguro(
                        proposto,
                        sg.grupo.conteudo.nome,
                        "grupo",
                        caminho_original=original_caminho,
                    )

                    if original_caminho and original_caminho != novo_caminho:
                        old_file_path = caminho_db_path / original_caminho
                        if old_file_path.exists():
                            old_file_path.unlink()

                    conteudo_dict = MessageToDict(
                        sg.grupo.conteudo, preserving_proto_field_name=True
                    )
                    if "mapas" in conteudo_dict:
                        _limpar_e_garantir_mapas_dict(conteudo_dict["mapas"])

                    json_original = (
                        ext.dados_json_originais if ext and ext.dados_json_originais else None
                    )
                    _salvar_objeto_com_frontmatter(
                        caminho_db_path / novo_caminho,
                        conteudo_dict,
                        json_original=json_original,
                    )
                    sg.grupo.caminho = novo_caminho
                    sg.grupo.ClearField("conteudo")
                    sg.grupo.ClearExtension(ArquivoGrupo.ext_metadados_arquivo)
                    if ext:
                        ext.caminho_original = novo_caminho
                else:
                    sg.grupo.ClearExtension(ArquivoGrupo.ext_metadados_arquivo)

        # Páginas estruturadas do croqui (capa + regras/explorar/comunidade)
        def _serializar_arquivo_markdown(
            md: Any,
            md_ref: Any | None,
            titulo_base: str,
            prefixo_padrao: str,
        ) -> None:
            if md.WhichOneof("arquivo") == "conteudo":
                ext_md = None
                if md_ref is not None and md_ref.HasExtension(
                    ArquivoMarkdown.ext_metadados_arquivo
                ):
                    ext_md = md_ref.Extensions[ArquivoMarkdown.ext_metadados_arquivo]
                original_caminho = ext_md.caminho_original if ext_md else None
                proposto = ext_md.caminho_novo if ext_md and ext_md.caminho_novo else None
                novo_caminho = garantir_nome_arquivo_md_seguro(
                    proposto,
                    titulo_base,
                    prefixo_padrao,
                    caminho_original=original_caminho,
                )

                if original_caminho and original_caminho != novo_caminho:
                    old_file_path = caminho_db_path / original_caminho
                    if old_file_path.exists():
                        try:
                            old_file_path.unlink()
                        except OSError as exc_md_unlink:
                            from editor.core.registro_log import obter_logger

                            obter_logger("croqui_model").warning(
                                "Falha ao remover markdown antigo '%s': %s",
                                old_file_path.name,
                                exc_md_unlink,
                            )

                frontmatter_bloco = (
                    ext_md.dados_json_originais if ext_md and ext_md.dados_json_originais else ""
                )
                conteudo_normalizado = (md.conteudo or "").replace("\r\n", "\n")
                if frontmatter_bloco:
                    if not frontmatter_bloco.endswith("\n"):
                        frontmatter_bloco += "\n"
                    conteudo_final = frontmatter_bloco + conteudo_normalizado
                else:
                    conteudo_final = conteudo_normalizado

                caminho_md_destino = caminho_db_path / novo_caminho
                if cache_md_out is not None or corpos_brutos_md_out is not None:
                    from scripts.markdown_frontmatter_lib import parse_texto_md_com_frontmatter

                    chave_rel = caminho_md_destino.relative_to(caminho_db_path).as_posix()
                    fm_secao, corpo_secao = parse_texto_md_com_frontmatter(
                        conteudo_final,
                        caminho_origem=caminho_md_destino,
                        lancar_erro_yaml=False,
                    )
                    if cache_md_out is not None:
                        cache_md_out[chave_rel] = (fm_secao, corpo_secao)
                    if corpos_brutos_md_out is not None:
                        corpos_brutos_md_out[chave_rel] = (
                            conteudo_normalizado if fm_secao is not None else conteudo_final
                        )
                if persistir_no_disco:
                    escrever_texto_se_modificado(caminho_md_destino, conteudo_final)
                md.caminho = novo_caminho
                md.ClearField("conteudo")
                md.ClearExtension(ArquivoMarkdown.ext_metadados_arquivo)
                if ext_md:
                    ext_md.caminho_original = novo_caminho
            else:
                md.ClearExtension(ArquivoMarkdown.ext_metadados_arquivo)

        if croqui_msg_copy.HasField("paginas"):
            paginas_copy = croqui_msg_copy.paginas
            paginas_ref = self.__croqui.paginas if self.__croqui.HasField("paginas") else None
            for secao_nome in ("regras", "explorar", "comunidade"):
                secao_copy = getattr(paginas_copy, secao_nome)
                secao_ref = getattr(paginas_ref, secao_nome) if paginas_ref is not None else None
                if secao_copy.HasField("conteudo"):
                    conteudo_ref = (
                        secao_ref.conteudo
                        if secao_ref is not None and secao_ref.HasField("conteudo")
                        else None
                    )
                    _serializar_arquivo_markdown(
                        secao_copy.conteudo,
                        conteudo_ref,
                        secao_nome,
                        secao_nome,
                    )
                lista_p_copy = secao_copy.subpaginas
                lista_p_ref = secao_ref.subpaginas if secao_ref is not None else []
                for idx_pag, pagina in enumerate(lista_p_copy):
                    if pagina.HasField("conteudo"):
                        pag_ref = lista_p_ref[idx_pag] if len(lista_p_ref) > idx_pag else None
                        md_ref = (
                            pag_ref.conteudo
                            if pag_ref is not None and pag_ref.HasField("conteudo")
                            else None
                        )
                        _serializar_arquivo_markdown(
                            pagina.conteudo,
                            md_ref,
                            pagina.titulo,
                            "secao",
                        )

        ext = None
        from aresta_api.proto.generated.croqui_pb2 import Croqui

        if self.__croqui.HasExtension(Croqui.ext_metadados_arquivo):
            ext = self.__croqui.Extensions[Croqui.ext_metadados_arquivo]
        croqui_msg_copy.ClearExtension(Croqui.ext_metadados_arquivo)

        resultado = MessageToDict(croqui_msg_copy, preserving_proto_field_name=True)

        if ext and ext.dados_json_originais:
            try:
                d_original = self._obter_dict_json_original(ext.dados_json_originais)
                resultado = _reordenar_recursivamente(resultado, d_original)
            except Exception as e:
                from editor.core.registro_log import obter_logger

                obter_logger("croqui_model").warning(
                    "Falha ao decodificar JSON original do root: %s", e
                )

        resultado = sanitizar_dicionario_sem_extensoes(resultado)

        if isinstance(resultado, dict):
            if "uid" in resultado:
                res_uid = resultado.pop("uid")
                novo_res = {"uid": res_uid}
                novo_res.update(resultado)
                resultado = novo_res
            paginas_res = resultado.get("paginas")
            if isinstance(paginas_res, dict):
                for secao_nome in ("regras", "explorar", "comunidade"):
                    secao_res = paginas_res.get(secao_nome)
                    if not isinstance(secao_res, dict):
                        continue
                    for p in secao_res.get("subpaginas") or []:
                        if isinstance(p, dict) and "uid" in p:
                            p_uid = p.pop("uid")
                            novo_p = {"uid": p_uid}
                            novo_p.update(p)
                            p.clear()
                            p.update(novo_p)

            for pat_d in resultado.get("patrocinadores") or []:
                if isinstance(pat_d, dict) and "uid" in pat_d:
                    pat_uid = pat_d.pop("uid")
                    novo_pat = {"uid": pat_uid}
                    novo_pat.update(pat_d)
                    pat_d.clear()
                    pat_d.update(novo_pat)

        return resultado if isinstance(resultado, dict) else {}

    def notificar_foco_requisitado(self, path: Any) -> None:
        if path:
            self.foco_requisitado.emit(path)
