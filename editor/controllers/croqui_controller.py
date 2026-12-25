# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Controlador da Arquitetura MVC para o Croqui.
Orquestra intenções da UI gerando comandos canônicos no QUndoStack / histórico.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from editor.commands.comandos_protobuf import (
    CmdAdicionarRepeated,
    CmdAlterarAnexo,
    CmdAlterarCampo,
    CmdAlterarImagem,
    CmdMacro,
    CmdMoverRepeated,
    CmdRemoverRepeated,
    ComandoEditor,
    _ajustar_submensagem_variante_se_necessario,
    _eh_campo_repeated,
    _validar_tipo_valor_campo,
    navegar_para_alvo,
    validar_pertence_ao_croqui,
)
from editor.core.geometrias_poi import redimensionar_pois_proporcionalmente
from editor.core.imagens_croqui import extrair_caminhos_imagens
from editor.core.traducoes_croqui import extrair_uids_de_mensagem
from editor.models.croqui_model import CroquiModel
from editor.models.readonly_proxy import _copia_segura

# Limiares canônicos únicos de confiança da LLM para triagem de betas e cores na UI:
# - Verde (>= 80): aprovação automática em Escalada.betas
# - Amarelo (30..79): enviado para betas_nao_revisados (revisão humana)
# - Vermelho (< 30): rejeição automática em betas_rejeitados
LIMIAR_APROVACAO_AUTO_BETA: int = 80
LIMIAR_REJEICAO_AUTO_BETA: int = 30


def _eh_campo_compativel_oneof(f_orig: Any, f_dest: Any | None) -> bool:
    """Retorna True se dois FieldDescriptors de variantes oneof possuem tipos idênticos."""
    if (
        f_dest is None
        or f_dest.type != f_orig.type
        or _eh_campo_repeated(f_dest) != _eh_campo_repeated(f_orig)
    ):
        return False
    if f_dest.enum_type is not None:
        return f_orig.enum_type is not None and (
            f_dest.enum_type.full_name == f_orig.enum_type.full_name
        )
    return f_dest.message_type is None


def _mesclar_campos_compativeis_oneof(msg_origem: Any, msg_destino: Any) -> Any:
    """
    Copia para uma cópia de `msg_destino` os campos homônimos compatíveis presentes em
    `msg_origem` que ainda não foram explicitamente definidos em `msg_destino`.
    """
    orig_raw = getattr(msg_origem, "_obj", msg_origem)
    dest_copia = _copia_segura(getattr(msg_destino, "_obj", msg_destino))
    desc_dest = dest_copia.DESCRIPTOR

    for f_orig, val_orig in orig_raw.ListFields():
        f_dest = desc_dest.fields_by_name.get(f_orig.name)
        if not _eh_campo_compativel_oneof(f_orig, f_dest):
            continue
        if _eh_campo_repeated(f_dest):
            colecao_dest = getattr(dest_copia, f_dest.name)
            if len(colecao_dest) == 0:
                colecao_dest.extend(val_orig)
        elif not dest_copia.HasField(f_dest.name):
            setattr(dest_copia, f_dest.name, val_orig)

    return dest_copia


class CroquiController:
    """
    Controlador da Arquitetura MVC.
    Recebe as intenções da View e orquestra a mutação do Model
    através da criação de Comandos despachados para o histórico/QUndoStack.
    """

    def __init__(self, model: CroquiModel, undo_stack: Any) -> None:
        self.model: CroquiModel = model
        self.undo_stack: Any = undo_stack
        self.contexto_atual_path: str | None = None
        if not hasattr(model, "_pilha_macros"):
            model._pilha_macros = []  # type: ignore[attr-defined]
        self._pilha_macros: list[CmdMacro] = model._pilha_macros  # type: ignore[attr-defined]

    def set_contexto(self, path: str | None) -> None:
        self.contexto_atual_path = path

    def _executar_comando(self, cmd: Any) -> None:
        """Despacha o comando pelo GerenciadorHistorico (persistindo no diário) ou diretamente na pilha."""
        if self._pilha_macros:
            cmd.redo()
            self._pilha_macros[-1].adicionar_comando(cmd)
            return

        if hasattr(self.undo_stack, "executar"):
            self.undo_stack.executar(cmd)
        else:
            self.undo_stack.push(cmd)

    def iniciar_grupo_undo(self, texto: str) -> None:
        """Inicia um macro de undo/redo para agrupar múltiplos comandos em um só."""
        macro = CmdMacro(texto=texto)
        self._pilha_macros.append(macro)

    def finalizar_grupo_undo(self) -> None:
        """Finaliza o macro atual de undo/redo e o empilha na pilha de histórico."""
        if not self._pilha_macros:
            return
        macro = self._pilha_macros.pop()
        if self._pilha_macros:
            self._pilha_macros[-1].adicionar_comando(macro)
        elif macro.comandos:
            macro.armar_carregamento_silencioso()
            self._executar_comando(macro)

    def _aplicar_preservacao_oneof(self, alvo: Any, nome_c: str, val_c: Any) -> Any:
        """Se `nome_c` altera um ramo oneof em `alvo`, mescla os campos compatíveis da variante anterior."""
        caminho_res = validar_pertence_ao_croqui(
            self.model, alvo, nome_c, nome_comando="CmdAlterarCampo"
        )
        msg_alvo = (
            navegar_para_alvo(
                self.model.obter_croqui_readonly(), caminho_res, self.model.indice_uids
            )
            if isinstance(alvo, str)
            else alvo
        )
        desc = msg_alvo.DESCRIPTOR
        if nome_c in desc.oneofs_by_name and isinstance(val_c, tuple) and len(val_c) == 2:
            var_antiga = msg_alvo.WhichOneof(nome_c)
            var_nova, msg_nova = val_c
            if var_antiga and msg_nova is not None:
                return (
                    var_nova,
                    _mesclar_campos_compativeis_oneof(getattr(msg_alvo, var_antiga), msg_nova),
                )
        elif nome_c in desc.fields_by_name and desc.fields_by_name[nome_c].containing_oneof:
            var_antiga = msg_alvo.WhichOneof(desc.fields_by_name[nome_c].containing_oneof.name)
            if var_antiga and val_c is not None:
                return _mesclar_campos_compativeis_oneof(getattr(msg_alvo, var_antiga), val_c)
        return val_c

    def _construir_comandos_para_alvo(
        self,
        alvo: Any,
        mapa_campos: dict[str, Any],
        pode_mesclar: bool = False,
        session_id: int | str | None = None,
        preservar_campos_compativeis: bool = False,
    ) -> list[ComandoEditor]:
        """Constrói e valida previamente os comandos folha para atualizar `mapa_campos` em `alvo`."""
        comandos: list[ComandoEditor] = []
        for nome_c, val_c in mapa_campos.items():
            if preservar_campos_compativeis:
                val_c = self._aplicar_preservacao_oneof(alvo, nome_c, val_c)
            if "." not in nome_c and isinstance(val_c, (list, tuple)):
                caminho_res = validar_pertence_ao_croqui(
                    self.model, alvo, nome_c, nome_comando="CmdAlterarCampo"
                )
                msg_alvo = (
                    navegar_para_alvo(
                        self.model.obter_croqui_readonly(), caminho_res, self.model.indice_uids
                    )
                    if isinstance(alvo, str)
                    else alvo
                )
                msg_alvo, _ = _ajustar_submensagem_variante_se_necessario(
                    msg_alvo, caminho_res, nome_c
                )
                field_desc = msg_alvo.DESCRIPTOR.fields_by_name.get(nome_c)
                if field_desc is not None and _eh_campo_repeated(field_desc):
                    for item_novo in val_c:
                        _validar_tipo_valor_campo(field_desc, item_novo, nome_c)
                    caminhos_mantidos = {
                        c for item_novo in val_c for c in extrair_caminhos_imagens(item_novo)
                    }
                    uids_mantidos = {
                        u for item_novo in val_c for u in extrair_uids_de_mensagem(item_novo)
                    }
                    colecao_atual = getattr(msg_alvo, nome_c)
                    raiz_raw = getattr(
                        self.model.obter_croqui_readonly(),
                        "_obj",
                        self.model.obter_croqui_readonly(),
                    )
                    alvo_cmd = caminho_res if (caminho_res or msg_alvo is raiz_raw) else msg_alvo
                    for idx_rem in range(len(colecao_atual) - 1, -1, -1):
                        cmd_rem = CmdRemoverRepeated(
                            model=self.model,
                            alvo=alvo_cmd,
                            campo_nome=nome_c,
                            index=idx_rem,
                            valor_removido=colecao_atual[idx_rem],
                            context_path=self.contexto_atual_path,
                        )
                        for cam in caminhos_mantidos:
                            cmd_rem.imagens_removidas_ram.pop(cam, None)
                        for idioma_rem in list(cmd_rem.traducoes_removidas_memoria.keys()):
                            for uid_mantido in uids_mantidos:
                                cmd_rem.traducoes_removidas_memoria[idioma_rem].pop(
                                    uid_mantido, None
                                )
                            if not cmd_rem.traducoes_removidas_memoria[idioma_rem]:
                                cmd_rem.traducoes_removidas_memoria.pop(idioma_rem, None)
                        comandos.append(cmd_rem)
                    for idx_add, item_novo in enumerate(val_c):
                        comandos.append(
                            CmdAdicionarRepeated(
                                model=self.model,
                                alvo=alvo_cmd,
                                campo_nome=nome_c,
                                index=idx_add,
                                valor=item_novo,
                                context_path=self.contexto_atual_path,
                            )
                        )
                    continue

            comandos.append(
                CmdAlterarCampo(
                    model=self.model,
                    alvo=alvo,
                    campo_nome=nome_c,
                    valor_novo=val_c,
                    pode_mesclar=pode_mesclar if len(mapa_campos) == 1 else False,
                    session_id=session_id if len(mapa_campos) == 1 else None,
                    context_path=self.contexto_atual_path,
                )
            )
        return comandos

    def alterar_em_lote(
        self,
        operacoes: list[dict[str, Any]],
        texto_macro: str | None = None,
        pode_mesclar: bool = False,
        session_id: int | str | None = None,
        preservar_campos_compativeis: bool = False,
    ) -> None:
        """
        Despacha alterações para múltiplos alvos e campos em um único CmdMacro atômico.
        Todos os comandos folha são instanciados e validados previamente (fail-fast).
        """
        comandos: list[ComandoEditor] = []
        permitir_mescla = len(operacoes) == 1 and pode_mesclar
        sessao = session_id if len(operacoes) == 1 else None
        for op in operacoes:
            alvo_op = op.get("alvo")
            mapa_campos: dict[str, Any] = {}
            if isinstance(op.get("campos"), dict):
                mapa_campos.update(op["campos"])
            if op.get("campo"):
                mapa_campos[str(op["campo"])] = op.get("valor")
            if not mapa_campos:
                continue
            preservar_op = bool(
                op.get("preservar_campos_compativeis", preservar_campos_compativeis)
            )
            comandos.extend(
                self._construir_comandos_para_alvo(
                    alvo=alvo_op,
                    mapa_campos=mapa_campos,
                    pode_mesclar=permitir_mescla,
                    session_id=sessao,
                    preservar_campos_compativeis=preservar_op,
                )
            )
        if not comandos:
            return
        if len(comandos) == 1:
            self._executar_comando(comandos[0])
        else:
            rotulo = texto_macro or f"Alterar {len(comandos)} campos"
            self._executar_comando(CmdMacro(comandos, texto=rotulo))

    def alterar_campo(
        self,
        alvo: Any,
        campo_nome: str | None = None,
        valor_novo: Any = None,
        campos: dict[str, Any] | None = None,
        pode_mesclar: bool = False,
        session_id: int | str | None = None,
        preservar_campos_compativeis: bool = False,
    ) -> None:
        """
        Despacha comando canônico para alterar um único campo ou um lote de campos (via CmdMacro).
        Todos os CmdAlterarCampo são instanciados e validados antes da execução na pilha.
        """
        mapa_campos: dict[str, Any] = {}
        if campos:
            mapa_campos.update(campos)
        if campo_nome:
            mapa_campos[campo_nome] = valor_novo
        self.alterar_em_lote(
            [{"alvo": alvo, "campos": mapa_campos}],
            pode_mesclar=pode_mesclar,
            session_id=session_id,
            preservar_campos_compativeis=preservar_campos_compativeis,
        )

    def alterar_primitivo(
        self,
        msg: Any,
        campo_nome: str,
        valor_antigo: Any,
        valor_novo: Any,
        pode_mesclar: bool = False,
        session_id: int | None = None,
    ) -> None:
        """Despacha comando para alterar um campo primitivo via CmdAlterarCampo."""
        cmd = CmdAlterarCampo(
            model=self.model,
            alvo=msg,
            campo_nome=campo_nome,
            valor_novo=valor_novo,
            valor_antigo=valor_antigo,
            pode_mesclar=pode_mesclar,
            session_id=session_id,
            context_path=self.contexto_atual_path,
        )
        self._executar_comando(cmd)

    def renomear_escalada(
        self,
        msg_escalada: Any,
        nome_antigo: str,
        nome_novo: str,
        pode_mesclar: bool = True,
        session_id: int | None = None,
        referencias: Any | None = None,
        caminhos_referencias: Any | None = None,
        caminho_msg: str | None = None,
        contexto: Any | None = None,
    ) -> None:
        """
        Renomeia uma escalada de forma atômica e atualiza referências por UID via CmdAlterarCampo.
        """
        cmd = CmdAlterarCampo(
            model=self.model,
            alvo=msg_escalada,
            campo_nome="nome",
            valor_novo=nome_novo,
            valor_antigo=nome_antigo,
            pode_mesclar=pode_mesclar,
            session_id=session_id,
            context_path=self.contexto_atual_path,
        )
        self._executar_comando(cmd)

    def _criar_comando_remocao_imagem_orfa(
        self,
        caminho_antigo: str | None,
        caminho_novo: str | None,
        *,
        bytes_antigos_hint: bytes | None = None,
        context_path: str | None = None,
    ) -> CmdAlterarImagem | None:
        """
        Retorna `CmdAlterarImagem(bytes_novos=None, bytes_antigos=...)` quando `caminho_antigo`
        deixará de ter qualquer outra referência no croqui (mapas, capas, thumbnails ou Markdown)
        e possui bytes recuperáveis em RAM ou disco; caso contrário retorna None.
        """
        if not caminho_antigo:
            return None
        antigo_norm = str(caminho_antigo).strip().replace("\\", "/")
        novo_norm = str(caminho_novo or "").strip().replace("\\", "/")
        while antigo_norm.startswith("./"):
            antigo_norm = antigo_norm[2:]
        while novo_norm.startswith("./"):
            novo_norm = novo_norm[2:]
        if not antigo_norm or antigo_norm == novo_norm:
            return None
        if not hasattr(self.model, "obter_croqui_readonly"):
            return None

        from editor.core.imagens_croqui import extrair_caminhos_imagens

        ocorrencias = extrair_caminhos_imagens(self.model.obter_croqui_readonly()).count(
            antigo_norm
        )
        if ocorrencias > 1:
            return None
        bytes_orfa = (
            bytes_antigos_hint
            if bytes_antigos_hint is not None
            else self.model.obter_bytes_imagem(antigo_norm)
        )
        if bytes_orfa is None:
            return None
        return CmdAlterarImagem(
            model=self.model,
            caminho_relativo=antigo_norm,
            bytes_novos=None,
            bytes_antigos=bytes_orfa,
            context_path=context_path,
        )

    def alterar_campo_imagem(
        self,
        msg: Any,
        campo_nome: str,
        caminho_antigo: str | None,
        bytes_antigo: bytes | None,
        caminho_novo: str | None,
        bytes_novo: bytes | None,
    ) -> None:
        """Despacha comando de alteração de imagem com limpeza reversível de órfãs via CmdMacro/CmdAlterarImagem."""
        comandos: list[ComandoEditor] = []
        if caminho_novo and bytes_novo is not None:
            bytes_anteriores_destino = (
                bytes_antigo
                if caminho_novo == caminho_antigo
                else self.model.obter_bytes_imagem(caminho_novo)
            )
            comandos.append(
                CmdAlterarImagem(
                    model=self.model,
                    caminho_relativo=caminho_novo,
                    bytes_novos=bytes_novo,
                    bytes_antigos=bytes_anteriores_destino,
                    context_path=self.contexto_atual_path,
                )
            )
        if caminho_novo != caminho_antigo:
            comandos.append(
                CmdAlterarCampo(
                    model=self.model,
                    alvo=msg,
                    campo_nome=campo_nome,
                    valor_novo=caminho_novo or "",
                    valor_antigo=caminho_antigo,
                    context_path=self.contexto_atual_path,
                )
            )
            cmd_rem_orfa = self._criar_comando_remocao_imagem_orfa(
                caminho_antigo,
                caminho_novo,
                bytes_antigos_hint=bytes_antigo,
                context_path=self.contexto_atual_path,
            )
            if cmd_rem_orfa is not None:
                comandos.append(cmd_rem_orfa)
        if len(comandos) == 1:
            self._executar_comando(comandos[0])
        elif comandos:
            self._executar_comando(CmdMacro(comandos, texto=f"Alterar Imagem {campo_nome}"))

    def inserir_imagem_markdown(
        self,
        msg: Any,
        campo_nome: str,
        texto_antigo: str | None,
        texto_novo: str,
        caminho_imagem: str | None = None,
        bytes_imagem: bytes | None = None,
    ) -> None:
        """Despacha comando de inserção de imagem no Markdown com gestão de RAM via CmdMacro."""
        comandos: list[ComandoEditor] = []
        if caminho_imagem and bytes_imagem:
            comandos.append(
                CmdAlterarImagem(
                    model=self.model,
                    caminho_relativo=caminho_imagem,
                    bytes_novos=bytes_imagem,
                    context_path=self.contexto_atual_path,
                )
            )
        comandos.append(
            CmdAlterarCampo(
                model=self.model,
                alvo=msg,
                campo_nome=campo_nome,
                valor_novo=texto_novo,
                valor_antigo=texto_antigo,
                context_path=self.contexto_atual_path,
            )
        )
        if len(comandos) == 1:
            self._executar_comando(comandos[0])
        else:
            self._executar_comando(CmdMacro(comandos, texto="Inserir Imagem Markdown"))

    def inserir_botao_markdown(
        self,
        msg: Any,
        campo_nome: str,
        texto_antigo: str | None,
        texto_novo: str,
        caminho_anexo: str | None = None,
        bytes_anexo: bytes | None = None,
    ) -> None:
        """Despacha comando de inserção de botão/link no Markdown com gestão de anexo em RAM via CmdMacro."""
        comandos: list[ComandoEditor] = []
        if caminho_anexo and bytes_anexo:
            comandos.append(
                CmdAlterarAnexo(
                    model=self.model,
                    nome_arquivo=caminho_anexo,
                    bytes_novos=bytes_anexo,
                    context_path=self.contexto_atual_path,
                )
            )
        comandos.append(
            CmdAlterarCampo(
                model=self.model,
                alvo=msg,
                campo_nome=campo_nome,
                valor_novo=texto_novo,
                valor_antigo=texto_antigo,
                context_path=self.contexto_atual_path,
            )
        )
        if len(comandos) == 1:
            self._executar_comando(comandos[0])
        else:
            self._executar_comando(CmdMacro(comandos, texto="Inserir Botão Markdown"))

    def adicionar_repeated(self, msg: Any, campo_nome: str, index: int, valor: Any) -> None:
        """Adiciona item em coleção repeated via CmdAdicionarRepeated."""
        self.adicionar_multiplos_repeated(msg, campo_nome, index, [valor])

    def adicionar_multiplos_repeated(
        self, msg: Any, campo_nome: str, index_inicial: int, valores: list[Any]
    ) -> None:
        """Adiciona um ou mais itens consecutivos em coleção repeated (em CmdMacro quando múltiplos)."""
        if not valores:
            return
        caminho_alvo = validar_pertence_ao_croqui(
            self.model, msg, campo_nome, nome_comando="CmdAdicionarRepeated"
        )
        raiz_raw = getattr(
            self.model.obter_croqui_readonly(), "_obj", self.model.obter_croqui_readonly()
        )
        msg_raw = getattr(msg, "_obj", msg)
        alvo_cmd = caminho_alvo if (caminho_alvo or msg_raw is raiz_raw) else msg
        comandos: list[ComandoEditor] = [
            CmdAdicionarRepeated(
                model=self.model,
                alvo=alvo_cmd,
                campo_nome=campo_nome,
                index=index_inicial + offset,
                valor=item,
                context_path=self.contexto_atual_path,
            )
            for offset, item in enumerate(valores)
        ]
        if len(comandos) == 1:
            self._executar_comando(comandos[0])
        else:
            self._executar_comando(
                CmdMacro(comandos, texto=f"Adicionar {len(comandos)} itens em {campo_nome}")
            )

    def remover_repeated(
        self, msg: Any, campo_nome: str, index: int, valor_removido: Any = None
    ) -> None:
        """Remove item de coleção repeated com captura de imagens órfãs via CmdRemoverRepeated."""
        cmd = CmdRemoverRepeated(
            model=self.model,
            alvo=msg,
            campo_nome=campo_nome,
            index=index,
            valor_removido=valor_removido,
            context_path=self.contexto_atual_path,
        )
        self._executar_comando(cmd)

    def alterar_repeated_item(
        self,
        msg: Any,
        campo_nome: str,
        index: int,
        valor_antigo: Any,
        valor_novo: Any,
        pode_mesclar: bool = False,
    ) -> None:
        """Altera item em coleção repeated via CmdAlterarCampo indexado."""
        cmd = CmdAlterarCampo(
            model=self.model,
            alvo=msg,
            campo_nome=f"{campo_nome}.{index}",
            valor_novo=valor_novo,
            valor_antigo=valor_antigo,
            pode_mesclar=pode_mesclar,
            context_path=self.contexto_atual_path,
        )
        self._executar_comando(cmd)

    def alterar_multiplos_repeated_items(
        self,
        msg: Any,
        campo_nome: str,
        alteracoes: list[tuple[int, Any, Any]],
    ) -> None:
        """Altera múltiplos itens de uma coleção repeated simultaneamente via CmdMacro."""
        if not alteracoes:
            return
        caminho_alvo = validar_pertence_ao_croqui(
            self.model, msg, campo_nome, nome_comando="CmdAlterarCampo"
        )
        raiz_raw = getattr(
            self.model.obter_croqui_readonly(), "_obj", self.model.obter_croqui_readonly()
        )
        msg_raw = getattr(msg, "_obj", msg)
        alvo_cmd = caminho_alvo if (caminho_alvo or msg_raw is raiz_raw) else msg
        comandos: list[ComandoEditor] = [
            CmdAlterarCampo(
                model=self.model,
                alvo=alvo_cmd,
                campo_nome=f"{campo_nome}.{idx}",
                valor_novo=v_novo,
                valor_antigo=v_antigo,
                context_path=self.contexto_atual_path,
            )
            for idx, v_antigo, v_novo in alteracoes
        ]
        if len(comandos) == 1:
            self._executar_comando(comandos[0])
        else:
            self._executar_comando(
                CmdMacro(comandos, texto=f"Alterar {len(comandos)} itens em {campo_nome}")
            )

    def alterar_oneof(
        self,
        msg: Any,
        oneof_nome: str,
        nome_antigo: str | None,
        valor_antigo: Any,
        campo_novo: str | None,
        valor_novo: Any,
    ) -> None:
        """Altera o campo ativo de um oneof via CmdAlterarCampo."""
        alvo_campo = campo_novo if campo_novo else oneof_nome
        cmd = CmdAlterarCampo(
            model=self.model,
            alvo=msg,
            campo_nome=alvo_campo,
            valor_novo=valor_novo,
            valor_antigo=valor_antigo,
            context_path=self.contexto_atual_path,
        )
        self._executar_comando(cmd)

    def mover_repeated_para_cima(self, msg: Any, campo_nome: str, index: int) -> None:
        """Move o item do index fornecido uma posição para cima."""
        if index <= 0:
            return
        cmd = CmdMoverRepeated(
            model=self.model,
            alvo=msg,
            campo_nome=campo_nome,
            index_from=index,
            index_to=index - 1,
            context_path=self.contexto_atual_path,
        )
        self._executar_comando(cmd)

    def mover_repeated_para_baixo(self, msg: Any, campo_nome: str, index: int) -> None:
        """Move o item do index fornecido uma posição para baixo."""
        tamanho = len(getattr(msg, campo_nome))
        if index >= tamanho - 1:
            return
        cmd = CmdMoverRepeated(
            model=self.model,
            alvo=msg,
            campo_nome=campo_nome,
            index_from=index,
            index_to=index + 1,
            context_path=self.contexto_atual_path,
        )
        self._executar_comando(cmd)

    def mover_repeated_para_posicao(
        self,
        msg: Any,
        campo_nome: str,
        index_from: int,
        index_to: int,
    ) -> None:
        """Move o item do index_from para index_to na coleção repeated."""
        if index_from == index_to:
            return
        cmd = CmdMoverRepeated(
            model=self.model,
            alvo=msg,
            campo_nome=campo_nome,
            index_from=index_from,
            index_to=index_to,
            context_path=self.contexto_atual_path,
        )
        self._executar_comando(cmd)

    def alterar_metadados_caminho_novo(
        self, msg: Any, field_ext: Any, valor_antigo: Any, valor_novo: Any
    ) -> None:
        """Altera metadados de arquivo (caminho_novo) via CmdAlterarCampo."""
        cmd = CmdAlterarCampo(
            model=self.model,
            alvo=msg,
            campo_nome=getattr(field_ext, "name", str(field_ext)),
            valor_novo=valor_novo,
            valor_antigo=valor_antigo,
            context_path=self.contexto_atual_path,
            field_ext=field_ext,
        )
        self._executar_comando(cmd)

    def adicionar_mapa_com_arquivo(
        self,
        msg: Any,
        campo_nome: str,
        index: int,
        valor: Any,
        caminho_absoluto: Any,
        img_bytes: bytes | None,
    ) -> None:
        """Adiciona mapa e carrega seus bytes em RAM atomicamente via CmdMacro."""
        caminho_rel = (
            str(valor.caminho_imagem_mapa)
            if hasattr(valor, "caminho_imagem_mapa") and valor.caminho_imagem_mapa
            else (Path(caminho_absoluto).name if caminho_absoluto else "")
        )
        comandos: list[ComandoEditor] = []
        if caminho_rel and img_bytes:
            comandos.append(
                CmdAlterarImagem(
                    model=self.model,
                    caminho_relativo=caminho_rel,
                    bytes_novos=img_bytes,
                    context_path=self.contexto_atual_path,
                )
            )
        comandos.append(
            CmdAdicionarRepeated(
                model=self.model,
                alvo=msg,
                campo_nome=campo_nome,
                index=index,
                valor=valor,
                context_path=self.contexto_atual_path,
            )
        )
        if len(comandos) == 1:
            self._executar_comando(comandos[0])
        else:
            self._executar_comando(CmdMacro(comandos, texto="Adicionar Mapa com Arquivo"))

    def substituir_imagem(
        self,
        caminho_relativo: str,
        bytes_novo: bytes,
        bytes_antigo: bytes | None = None,
        context_path: str | None = None,
    ) -> None:
        """Despacha comando de substituição de imagem em memória RAM via CmdAlterarImagem."""
        if bytes_antigo is None:
            bytes_antigo = self.model.obter_bytes_imagem(caminho_relativo)
        ctx = context_path if context_path is not None else self.contexto_atual_path
        cmd = CmdAlterarImagem(
            model=self.model,
            caminho_relativo=caminho_relativo,
            bytes_novos=bytes_novo,
            bytes_antigos=bytes_antigo,
            context_path=ctx,
        )
        self._executar_comando(cmd)

    def substituir_imagem_mapa(
        self,
        msg_mapa: Any,
        caminho_relativo_novo: str,
        bytes_novo: bytes | None,
        largura_nova: int,
        altura_nova: int,
        reescalar_pois: bool = True,
        largura_referencia_pois: int | None = None,
        altura_referencia_pois: int | None = None,
        context_path: str | None = None,
    ) -> None:
        """
        Substitui atomicamente a imagem de um Mapa, atualizando `caminho_imagem_mapa`,
        `largura_mapa`, `altura_mapa` e opcionalmente reescalando proporcionalmente
        os Pontos de Interesse via CmdMacro.
        """
        if isinstance(msg_mapa, str):
            msg_obj = navegar_para_alvo(
                self.model.obter_croqui_readonly(), msg_mapa, self.model.indice_uids
            )
        else:
            msg_obj = getattr(msg_mapa, "_obj", msg_mapa)

        caminho_antigo = str(getattr(msg_obj, "caminho_imagem_mapa", "") or "")
        largura_antiga = int(getattr(msg_obj, "largura_mapa", 0) or 0)
        altura_antiga = int(getattr(msg_obj, "altura_mapa", 0) or 0)
        larg_ref = (
            largura_referencia_pois
            if largura_referencia_pois and largura_referencia_pois > 0
            else largura_antiga
        )
        alt_ref = (
            altura_referencia_pois
            if altura_referencia_pois and altura_referencia_pois > 0
            else altura_antiga
        )
        ctx = context_path if context_path is not None else self.contexto_atual_path

        comandos: list[ComandoEditor] = []
        if bytes_novo is not None:
            bytes_antigo = self.model.obter_bytes_imagem(caminho_relativo_novo)
            comandos.append(
                CmdAlterarImagem(
                    model=self.model,
                    caminho_relativo=caminho_relativo_novo,
                    bytes_novos=bytes_novo,
                    bytes_antigos=bytes_antigo,
                    context_path=ctx,
                )
            )

        if caminho_relativo_novo and caminho_relativo_novo != caminho_antigo:
            comandos.append(
                CmdAlterarCampo(
                    model=self.model,
                    alvo=msg_mapa,
                    campo_nome="caminho_imagem_mapa",
                    valor_antigo=caminho_antigo,
                    valor_novo=caminho_relativo_novo,
                    context_path=ctx,
                )
            )
            cmd_rem_orfa = self._criar_comando_remocao_imagem_orfa(
                caminho_antigo,
                caminho_relativo_novo,
                context_path=ctx,
            )
            if cmd_rem_orfa is not None:
                comandos.append(cmd_rem_orfa)

        if largura_nova > 0 and largura_nova != largura_antiga:
            comandos.append(
                CmdAlterarCampo(
                    model=self.model,
                    alvo=msg_mapa,
                    campo_nome="largura_mapa",
                    valor_antigo=largura_antiga,
                    valor_novo=int(largura_nova),
                    context_path=ctx,
                )
            )

        if altura_nova > 0 and altura_nova != altura_antiga:
            comandos.append(
                CmdAlterarCampo(
                    model=self.model,
                    alvo=msg_mapa,
                    campo_nome="altura_mapa",
                    valor_antigo=altura_antiga,
                    valor_novo=int(altura_nova),
                    context_path=ctx,
                )
            )

        if (
            reescalar_pois
            and larg_ref > 0
            and alt_ref > 0
            and largura_nova > 0
            and altura_nova > 0
            and (larg_ref != largura_nova or alt_ref != altura_nova)
            and len(msg_obj.pontos_de_interesse) > 0
        ):
            pois_novos = redimensionar_pois_proporcionalmente(
                msg_obj.pontos_de_interesse,
                larg_ref,
                alt_ref,
                largura_nova,
                altura_nova,
            )
            for idx, (poi_orig, poi_novo) in enumerate(
                zip(msg_obj.pontos_de_interesse, pois_novos, strict=False)
            ):
                comandos.append(
                    CmdAlterarCampo(
                        model=self.model,
                        alvo=msg_mapa,
                        campo_nome=f"pontos_de_interesse.{idx}",
                        valor_antigo=_copia_segura(poi_orig),
                        valor_novo=poi_novo,
                        context_path=ctx,
                    )
                )

        if len(comandos) == 1:
            self._executar_comando(comandos[0])
        elif len(comandos) > 1:
            self._executar_comando(CmdMacro(comandos, texto="Substituir Imagem do Mapa"))

    def migrar_setor(
        self,
        pai_origem: Any = None,
        campo_origem: str = "",
        indice_origem: int = 0,
        pai_destino: Any = None,
        campo_destino: str = "",
        indice_destino: int = 0,
        caminho_novo: str | None = None,
        caminho_antigo: str | None = None,
        caminho_msg_origem: str | None = None,
        caminho_msg_destino: str | None = None,
        context_path: str | None = None,
    ) -> None:
        """
        Despacha migração de setor atômica entre pais hierárquicos via CmdMacro,
        reutilizando CmdRemoverRepeated e CmdAdicionarRepeated canônicos.
        """
        pai_origem_raw = getattr(pai_origem, "_obj", pai_origem)
        container_origem = getattr(pai_origem_raw, campo_origem)
        item_origem = container_origem[indice_origem]

        from aresta_api.proto.generated import croqui_pb2

        arq_setor = croqui_pb2.ArquivoSetor()
        if campo_origem == "setores_ou_grupos":
            arq_setor.CopyFrom(item_origem.setor)
        else:
            arq_setor.CopyFrom(item_origem)

        if caminho_novo is not None:
            arq_setor.Extensions[
                croqui_pb2.ArquivoSetor.ext_metadados_arquivo
            ].caminho_novo = caminho_novo

        if campo_destino == "setores_ou_grupos":
            sg = croqui_pb2.SetorOuGrupo()
            sg.setor.CopyFrom(arq_setor)
            item_destino: Any = sg
        else:
            item_destino = arq_setor

        ctx = context_path or self.contexto_atual_path
        cmd_remover = CmdRemoverRepeated(
            model=self.model,
            alvo=pai_origem,
            campo_nome=campo_origem,
            index=indice_origem,
            valor_removido=item_origem,
            imagens_removidas_ram={},
            traducoes_removidas_memoria={},
            context_path=ctx,
        )
        cmd_adicionar = CmdAdicionarRepeated(
            model=self.model,
            alvo=pai_destino,
            campo_nome=campo_destino,
            index=indice_destino,
            valor=item_destino,
            context_path=ctx,
        )
        macro = CmdMacro([cmd_remover, cmd_adicionar], texto="Migrar Setor")
        self._executar_comando(macro)

    def migrar_escalada(
        self,
        setor_origem: Any,
        indice_origem: int,
        setor_destino: Any,
        indice_destino: int | None = None,
        context_path: str | None = None,
    ) -> int:
        """
        Migra atomicamente uma Escalada de setor_origem.escaladas[indice_origem]
        para setor_destino.escaladas[indice_destino] via CmdMacro, preservando seu UID
        e imagens em memória RAM. Retorna o índice final no setor de destino.
        """
        caminho_orig = validar_pertence_ao_croqui(
            self.model, setor_origem, "escaladas", nome_comando="CmdRemoverRepeated"
        )
        caminho_dest = validar_pertence_ao_croqui(
            self.model, setor_destino, "escaladas", nome_comando="CmdAdicionarRepeated"
        )
        raiz = self.model.obter_croqui_readonly()
        msg_orig = (
            navegar_para_alvo(raiz, caminho_orig, self.model.indice_uids)
            if isinstance(setor_origem, str)
            else setor_origem
        )
        msg_dest = (
            navegar_para_alvo(raiz, caminho_dest, self.model.indice_uids)
            if isinstance(setor_destino, str)
            else setor_destino
        )
        setor_orig_raw = getattr(msg_orig, "_obj", msg_orig)
        setor_dest_raw = getattr(msg_dest, "_obj", msg_dest)

        escaladas_orig = setor_orig_raw.escaladas
        if indice_origem < 0 or indice_origem >= len(escaladas_orig):
            raise IndexError(
                f"Índice de origem fora de alcance ({indice_origem}) em 'escaladas' "
                f"(tamanho {len(escaladas_orig)})."
            )

        from aresta_api.proto.generated import croqui_pb2

        item_origem = escaladas_orig[indice_origem]
        item_destino = croqui_pb2.Escalada()
        item_destino.CopyFrom(item_origem)

        tamanho_apos_remocao = len(setor_dest_raw.escaladas) - (
            1 if setor_orig_raw is setor_dest_raw else 0
        )
        idx_final = (
            tamanho_apos_remocao
            if indice_destino is None or int(indice_destino) < 0
            else min(max(0, int(indice_destino)), tamanho_apos_remocao)
        )

        ctx = context_path or self.contexto_atual_path
        cmd_remover = CmdRemoverRepeated(
            model=self.model,
            alvo=setor_orig_raw,
            campo_nome="escaladas",
            index=indice_origem,
            valor_removido=item_origem,
            imagens_removidas_ram={},
            traducoes_removidas_memoria={},
            context_path=ctx,
        )
        cmd_adicionar = CmdAdicionarRepeated(
            model=self.model,
            alvo=setor_dest_raw,
            campo_nome="escaladas",
            index=idx_final,
            valor=item_destino,
            context_path=ctx,
        )
        self._executar_comando(CmdMacro([cmd_remover, cmd_adicionar], texto="Migrar Escalada"))
        return idx_final

    def migrar_pagina(
        self,
        secao_origem: Any,
        indice_origem: int,
        secao_destino: Any,
        indice_destino: int | None = None,
        context_path: str | None = None,
    ) -> int:
        """
        Migra atomicamente uma PaginaTexto de secao_origem.subpaginas[indice_origem]
        para secao_destino.subpaginas[indice_destino] via CmdMacro, preservando seu UID,
        conteúdo e metadados de arquivo (ArquivoMarkdown.ext_metadados_arquivo).
        Retorna o índice final na seção de destino.
        """
        caminho_orig = validar_pertence_ao_croqui(
            self.model, secao_origem, "subpaginas", nome_comando="CmdRemoverRepeated"
        )
        caminho_dest = validar_pertence_ao_croqui(
            self.model, secao_destino, "subpaginas", nome_comando="CmdAdicionarRepeated"
        )
        raiz = self.model.obter_croqui_readonly()
        msg_orig = (
            navegar_para_alvo(raiz, caminho_orig, self.model.indice_uids)
            if isinstance(secao_origem, str)
            else secao_origem
        )
        msg_dest = (
            navegar_para_alvo(raiz, caminho_dest, self.model.indice_uids)
            if isinstance(secao_destino, str)
            else secao_destino
        )
        secao_orig_raw = getattr(msg_orig, "_obj", msg_orig)
        secao_dest_raw = getattr(msg_dest, "_obj", msg_dest)

        subpaginas_orig = secao_orig_raw.subpaginas
        if indice_origem < 0 or indice_origem >= len(subpaginas_orig):
            raise IndexError(
                f"Índice de origem fora de alcance ({indice_origem}) em 'subpaginas' "
                f"(tamanho {len(subpaginas_orig)})."
            )

        from aresta_api.proto.generated import croqui_pb2

        item_origem = subpaginas_orig[indice_origem]
        item_destino = croqui_pb2.PaginaTexto()
        item_destino.CopyFrom(item_origem)

        tamanho_apos_remocao = len(secao_dest_raw.subpaginas) - (
            1 if secao_orig_raw is secao_dest_raw else 0
        )
        idx_final = (
            tamanho_apos_remocao
            if indice_destino is None or int(indice_destino) < 0
            else min(max(0, int(indice_destino)), tamanho_apos_remocao)
        )

        ctx = context_path or self.contexto_atual_path
        cmd_remover = CmdRemoverRepeated(
            model=self.model,
            alvo=secao_orig_raw,
            campo_nome="subpaginas",
            index=indice_origem,
            valor_removido=item_origem,
            imagens_removidas_ram={},
            traducoes_removidas_memoria={},
            context_path=ctx,
        )
        cmd_adicionar = CmdAdicionarRepeated(
            model=self.model,
            alvo=secao_dest_raw,
            campo_nome="subpaginas",
            index=idx_final,
            valor=item_destino,
            context_path=ctx,
        )
        self._executar_comando(CmdMacro([cmd_remover, cmd_adicionar], texto="Migrar Página"))
        return idx_final

    def _obter_escalada_por_uid(self, escalada_uid: str) -> Any:
        alvo = self.model.obter_objeto_por_uid(escalada_uid)
        if alvo is None:
            raise KeyError(f"Escalada com UID '{escalada_uid}' não encontrada no croqui.")
        return getattr(alvo, "_obj", alvo)

    def _obter_caminho_e_curadoria_escalada(
        self, escalada_uid: str
    ) -> tuple[str | None, Any | None]:
        raiz = getattr(
            self.model.obter_croqui_readonly(), "_obj", self.model.obter_croqui_readonly()
        )
        for idx, item in enumerate(raiz.curadoria_betas.conteudo.escaladas):
            if item.escalada_uid == escalada_uid:
                return f"curadoria_betas.conteudo.escaladas.{idx}", item
        return None, None

    def _obter_curadoria_escalada(self, escalada_uid: str) -> Any | None:
        _caminho, item = self._obter_caminho_e_curadoria_escalada(escalada_uid)
        return item

    def _garantir_caminho_e_curadoria_escalada(
        self, escalada_uid: str, ctx: str | None
    ) -> tuple[str, Any]:
        caminho, existente = self._obter_caminho_e_curadoria_escalada(escalada_uid)
        if caminho is not None and existente is not None:
            return caminho, existente

        from aresta_api.proto.generated import beta_pb2

        raiz = getattr(
            self.model.obter_croqui_readonly(), "_obj", self.model.obter_croqui_readonly()
        )
        if not raiz.curadoria_betas.HasField("conteudo"):
            raiz.curadoria_betas.conteudo.SetInParent()
        nova_curadoria = beta_pb2.CuradoriaBetasEscalada(escalada_uid=escalada_uid)
        cmd_criar = CmdAdicionarRepeated(
            model=self.model,
            alvo="curadoria_betas.conteudo",
            campo_nome="escaladas",
            index=len(raiz.curadoria_betas.conteudo.escaladas),
            valor=nova_curadoria,
            context_path=ctx,
        )
        self._executar_comando(cmd_criar)
        caminho_criada, criada = self._obter_caminho_e_curadoria_escalada(escalada_uid)
        assert caminho_criada is not None and criada is not None
        return caminho_criada, criada

    def adicionar_candidatos_nao_scorados(
        self,
        escalada_uid: str,
        candidatos: Any,
        context_path: str | None = None,
    ) -> int:
        """
        Adiciona candidatos recém-coletados em betas_nao_scorados da escalada,
        descartando mídias já presentes nas 4 listas da via (por chave de identidade)
        e empilhando um único comando Undo/Redo.
        """
        from aresta_api.proto.generated import beta_pb2
        from coleta_de_betas.extratores.deduplicador import (
            chave_identidade_midia,
            normalizar_url,
            obter_urls_conhecidas_escalada,
        )

        esc_raw = self._obter_escalada_por_uid(escalada_uid)
        curadoria_atual = self._obter_curadoria_escalada(escalada_uid)
        chaves_conhecidas = {
            chave_identidade_midia(u)
            for u in obter_urls_conhecidas_escalada(esc_raw, curadoria_atual)
        }

        novos: list[beta_pb2.CandidatoMidiaBeta] = []
        for cand in candidatos:
            url_norm = normalizar_url(cand.midia.url)
            chave = chave_identidade_midia(url_norm)
            if not url_norm or not chave or chave in chaves_conhecidas:
                continue
            chaves_conhecidas.add(chave)
            copia = beta_pb2.CandidatoMidiaBeta()
            copia.CopyFrom(cand)
            copia.midia.url = url_norm
            novos.append(copia)

        if not novos:
            return 0

        ctx = context_path or self.contexto_atual_path
        self.iniciar_grupo_undo("Coletar Betas")
        try:
            caminho_cur, curadoria_esc = self._garantir_caminho_e_curadoria_escalada(
                escalada_uid, ctx
            )
            for item in novos:
                cmd_add = CmdAdicionarRepeated(
                    model=self.model,
                    alvo=caminho_cur,
                    campo_nome="betas_nao_scorados",
                    index=len(curadoria_esc.betas_nao_scorados),
                    valor=item,
                    context_path=ctx,
                )
                self._executar_comando(cmd_add)
        finally:
            self.finalizar_grupo_undo()
        return len(novos)

    def promover_candidato_para_nao_revisado(
        self,
        escalada_uid: str,
        indice_nao_scorado: int,
        score: int,
        justificativa: str,
        context_path: str | None = None,
    ) -> None:
        """
        Move 1 candidato de betas_nao_scorados para betas_nao_revisados preenchendo o resultado
        do LLM e mantendo a lista ordenada por score decrescente via comando reversível.
        """
        from aresta_api.proto.generated import beta_pb2

        self._obter_escalada_por_uid(escalada_uid)
        caminho_cur, curadoria_esc = self._obter_caminho_e_curadoria_escalada(escalada_uid)
        if (
            caminho_cur is None
            or curadoria_esc is None
            or not (0 <= indice_nao_scorado < len(curadoria_esc.betas_nao_scorados))
        ):
            raise IndexError("Candidato não scorado fora de alcance.")

        cand_orig = curadoria_esc.betas_nao_scorados[indice_nao_scorado]
        cand_avaliado = beta_pb2.CandidatoMidiaBeta()
        cand_avaliado.CopyFrom(cand_orig)
        cand_avaliado.resultado_llm.llm_confidence_score = int(score)
        cand_avaliado.resultado_llm.llm_reasoning = str(justificativa)

        idx_insercao = len(curadoria_esc.betas_nao_revisados)
        for i, existente in enumerate(curadoria_esc.betas_nao_revisados):
            if int(score) > existente.resultado_llm.llm_confidence_score:
                idx_insercao = i
                break

        ctx = context_path or self.contexto_atual_path
        self.iniciar_grupo_undo("Avaliar Beta (LLM)")
        try:
            self._executar_comando(
                CmdRemoverRepeated(
                    model=self.model,
                    alvo=caminho_cur,
                    campo_nome="betas_nao_scorados",
                    index=indice_nao_scorado,
                    valor_removido=cand_orig,
                    context_path=ctx,
                )
            )
            self._executar_comando(
                CmdAdicionarRepeated(
                    model=self.model,
                    alvo=caminho_cur,
                    campo_nome="betas_nao_revisados",
                    index=idx_insercao,
                    valor=cand_avaliado,
                    context_path=ctx,
                )
            )
        finally:
            self.finalizar_grupo_undo()

    def aprovar_beta_curadoria(
        self,
        escalada_uid: str,
        origem: str,
        indice: int,
        context_path: str | None = None,
    ) -> None:
        """
        Aprova individualmente (1 a 1) um candidato de betas_nao_revisados ou betas_nao_scorados,
        extraindo seu MidiaBeta limpo para escalada.betas via comando Undo/Redo.
        """
        from aresta_api.proto.generated import beta_pb2

        if origem not in ("betas_nao_revisados", "betas_nao_scorados"):
            raise ValueError(f"Origem inválida para aprovação de beta: '{origem}'.")

        esc_raw = self._obter_escalada_por_uid(escalada_uid)
        caminho_cur, curadoria_esc = self._obter_caminho_e_curadoria_escalada(escalada_uid)
        if caminho_cur is None or curadoria_esc is None:
            raise IndexError("Nenhum candidato de curadoria encontrado para esta escalada.")

        colecao = getattr(curadoria_esc, origem)
        if not (0 <= indice < len(colecao)):
            raise IndexError(f"Índice {indice} fora de alcance em '{origem}'.")

        cand_orig = colecao[indice]
        midia_aprovada = beta_pb2.MidiaBeta(
            url=cand_orig.midia.url,
            titulo=cand_orig.midia.titulo,
            fonte=cand_orig.midia.fonte,
        )

        ctx = context_path or self.contexto_atual_path
        self.iniciar_grupo_undo("Aprovar Beta")
        try:
            self._executar_comando(
                CmdRemoverRepeated(
                    model=self.model,
                    alvo=caminho_cur,
                    campo_nome=origem,
                    index=indice,
                    valor_removido=cand_orig,
                    context_path=ctx,
                )
            )
            self._executar_comando(
                CmdAdicionarRepeated(
                    model=self.model,
                    alvo=escalada_uid,
                    campo_nome="betas",
                    index=len(esc_raw.betas),
                    valor=midia_aprovada,
                    context_path=ctx,
                )
            )
        finally:
            self.finalizar_grupo_undo()

    def rejeitar_beta_curadoria(
        self,
        escalada_uid: str,
        origem: str,
        indice: int,
        context_path: str | None = None,
    ) -> None:
        """
        Rejeita individualmente (1 a 1) um item de betas_nao_revisados, betas_nao_scorados
        ou escalada.betas, movendo-o para betas_rejeitados via comando Undo/Redo.
        """
        from aresta_api.proto.generated import beta_pb2

        if origem not in ("betas_nao_revisados", "betas_nao_scorados", "betas"):
            raise ValueError(f"Origem inválida para rejeição de beta: '{origem}'.")

        esc_raw = self._obter_escalada_por_uid(escalada_uid)
        ctx = context_path or self.contexto_atual_path

        if origem == "betas":
            if not (0 <= indice < len(esc_raw.betas)):
                raise IndexError(f"Índice {indice} fora de alcance em 'betas'.")
            item_orig = esc_raw.betas[indice]
            midia_rej = beta_pb2.MidiaBeta(
                url=item_orig.url,
                titulo=item_orig.titulo,
                fonte=item_orig.fonte,
            )
            alvo_remocao: str = escalada_uid
        else:
            caminho_cur_atual, curadoria_atual = self._obter_caminho_e_curadoria_escalada(
                escalada_uid
            )
            if caminho_cur_atual is None or curadoria_atual is None:
                raise IndexError("Nenhum candidato de curadoria encontrado para esta escalada.")
            colecao = getattr(curadoria_atual, origem)
            if not (0 <= indice < len(colecao)):
                raise IndexError(f"Índice {indice} fora de alcance em '{origem}'.")
            item_orig = colecao[indice]
            midia_rej = beta_pb2.MidiaBeta(
                url=item_orig.midia.url,
                titulo=item_orig.midia.titulo,
                fonte=item_orig.midia.fonte,
            )
            alvo_remocao = caminho_cur_atual

        self.iniciar_grupo_undo("Rejeitar Beta")
        try:
            caminho_cur, curadoria_esc = self._garantir_caminho_e_curadoria_escalada(
                escalada_uid, ctx
            )
            self._executar_comando(
                CmdRemoverRepeated(
                    model=self.model,
                    alvo=alvo_remocao,
                    campo_nome=origem,
                    index=indice,
                    valor_removido=item_orig,
                    context_path=ctx,
                )
            )
            self._executar_comando(
                CmdAdicionarRepeated(
                    model=self.model,
                    alvo=caminho_cur,
                    campo_nome="betas_rejeitados",
                    index=len(curadoria_esc.betas_rejeitados),
                    valor=midia_rej,
                    context_path=ctx,
                )
            )
        finally:
            self.finalizar_grupo_undo()

    def restaurar_beta_rejeitado(
        self,
        escalada_uid: str,
        indice_rejeitado: int,
        context_path: str | None = None,
    ) -> None:
        """
        Restaura individualmente (1 a 1) um item de betas_rejeitados de volta para
        betas_nao_scorados via comando Undo/Redo.
        """
        from aresta_api.proto.generated import beta_pb2

        self._obter_escalada_por_uid(escalada_uid)
        caminho_cur, curadoria_esc = self._obter_caminho_e_curadoria_escalada(escalada_uid)
        if (
            caminho_cur is None
            or curadoria_esc is None
            or not (0 <= indice_rejeitado < len(curadoria_esc.betas_rejeitados))
        ):
            raise IndexError("Beta rejeitado fora de alcance.")

        midia_orig = curadoria_esc.betas_rejeitados[indice_rejeitado]
        cand_restaurado = beta_pb2.CandidatoMidiaBeta()
        cand_restaurado.midia.CopyFrom(midia_orig)

        ctx = context_path or self.contexto_atual_path
        self.iniciar_grupo_undo("Restaurar Beta Rejeitado")
        try:
            self._executar_comando(
                CmdRemoverRepeated(
                    model=self.model,
                    alvo=caminho_cur,
                    campo_nome="betas_rejeitados",
                    index=indice_rejeitado,
                    valor_removido=midia_orig,
                    context_path=ctx,
                )
            )
            self._executar_comando(
                CmdAdicionarRepeated(
                    model=self.model,
                    alvo=caminho_cur,
                    campo_nome="betas_nao_scorados",
                    index=len(curadoria_esc.betas_nao_scorados),
                    valor=cand_restaurado,
                    context_path=ctx,
                )
            )
        finally:
            self.finalizar_grupo_undo()

    def aprovar_betas_nao_revisados_por_score(
        self,
        score_minimo: int,
        escalada_uid: str = "",
        context_path: str | None = None,
        alvos_filtrados: set[tuple[str, int]] | None = None,
    ) -> int:
        """
        Aprova em lote todos os candidatos de betas_nao_revisados com llm_confidence_score >= score_minimo
        (restritos a escalada_uid e/ou alvos_filtrados se informados), empilhando um único grupo Undo/Redo.
        """
        from aresta_api.proto.generated import beta_pb2

        limiar = int(score_minimo)
        uid_filtro = escalada_uid.strip()
        raiz = getattr(
            self.model.obter_croqui_readonly(), "_obj", self.model.obter_croqui_readonly()
        )

        alvos: list[tuple[Any, str, list[tuple[int, Any]]]] = []
        total_aprovados = 0
        for idx_cur, cur_esc in enumerate(raiz.curadoria_betas.conteudo.escaladas):
            if uid_filtro and cur_esc.escalada_uid != uid_filtro:
                continue
            esc_obj = self.model.obter_objeto_por_uid(cur_esc.escalada_uid)
            if esc_obj is None:
                continue
            esc_raw = getattr(esc_obj, "_obj", esc_obj)
            itens_match = [
                (idx, cand)
                for idx, cand in enumerate(cur_esc.betas_nao_revisados)
                if int(cand.resultado_llm.llm_confidence_score) >= limiar
                and (alvos_filtrados is None or (cur_esc.escalada_uid, idx) in alvos_filtrados)
            ]
            if itens_match:
                alvos.append(
                    (esc_raw, f"curadoria_betas.conteudo.escaladas.{idx_cur}", itens_match)
                )
                total_aprovados += len(itens_match)

        if total_aprovados == 0:
            return 0

        ctx = context_path or self.contexto_atual_path
        self.iniciar_grupo_undo(f"Aprovar Betas >= {limiar}%")
        try:
            for esc_raw, caminho_cur, itens_match in alvos:
                midias_aprovadas = [
                    beta_pb2.MidiaBeta(
                        url=cand.midia.url,
                        titulo=cand.midia.titulo,
                        fonte=cand.midia.fonte,
                    )
                    for _idx, cand in itens_match
                ]
                for idx_rem, cand_rem in reversed(itens_match):
                    self._executar_comando(
                        CmdRemoverRepeated(
                            model=self.model,
                            alvo=caminho_cur,
                            campo_nome="betas_nao_revisados",
                            index=idx_rem,
                            valor_removido=cand_rem,
                            context_path=ctx,
                        )
                    )
                for midia_ap in midias_aprovadas:
                    self._executar_comando(
                        CmdAdicionarRepeated(
                            model=self.model,
                            alvo=esc_raw.uid,
                            campo_nome="betas",
                            index=len(esc_raw.betas),
                            valor=midia_ap,
                            context_path=ctx,
                        )
                    )
        finally:
            self.finalizar_grupo_undo()
        return total_aprovados

    def rejeitar_betas_nao_revisados_por_score(
        self,
        score_maximo_exclusivo: int,
        escalada_uid: str = "",
        context_path: str | None = None,
        alvos_filtrados: set[tuple[str, int]] | None = None,
    ) -> int:
        """
        Rejeita em lote todos os candidatos de betas_nao_revisados com llm_confidence_score < score_maximo_exclusivo
        (restritos a escalada_uid e/ou alvos_filtrados se informados), movendo-os para betas_rejeitados em um único grupo Undo/Redo.
        """
        from aresta_api.proto.generated import beta_pb2

        limiar = int(score_maximo_exclusivo)
        uid_filtro = escalada_uid.strip()
        raiz = getattr(
            self.model.obter_croqui_readonly(), "_obj", self.model.obter_croqui_readonly()
        )

        alvos: list[tuple[Any, str, list[tuple[int, Any]]]] = []
        total_rejeitados = 0
        for idx_cur, cur_esc in enumerate(raiz.curadoria_betas.conteudo.escaladas):
            if uid_filtro and cur_esc.escalada_uid != uid_filtro:
                continue
            if self.model.obter_objeto_por_uid(cur_esc.escalada_uid) is None:
                continue
            itens_match = [
                (idx, cand)
                for idx, cand in enumerate(cur_esc.betas_nao_revisados)
                if int(cand.resultado_llm.llm_confidence_score) < limiar
                and (alvos_filtrados is None or (cur_esc.escalada_uid, idx) in alvos_filtrados)
            ]
            if itens_match:
                alvos.append(
                    (cur_esc, f"curadoria_betas.conteudo.escaladas.{idx_cur}", itens_match)
                )
                total_rejeitados += len(itens_match)

        if total_rejeitados == 0:
            return 0

        ctx = context_path or self.contexto_atual_path
        self.iniciar_grupo_undo(f"Rejeitar Betas < {limiar}%")
        try:
            for cur_esc, caminho_cur, itens_match in alvos:
                midias_rej = [
                    beta_pb2.MidiaBeta(
                        url=cand.midia.url,
                        titulo=cand.midia.titulo,
                        fonte=cand.midia.fonte,
                    )
                    for _idx, cand in itens_match
                ]
                for idx_rem, cand_rem in reversed(itens_match):
                    self._executar_comando(
                        CmdRemoverRepeated(
                            model=self.model,
                            alvo=caminho_cur,
                            campo_nome="betas_nao_revisados",
                            index=idx_rem,
                            valor_removido=cand_rem,
                            context_path=ctx,
                        )
                    )
                for midia_r in midias_rej:
                    self._executar_comando(
                        CmdAdicionarRepeated(
                            model=self.model,
                            alvo=caminho_cur,
                            campo_nome="betas_rejeitados",
                            index=len(cur_esc.betas_rejeitados),
                            valor=midia_r,
                            context_path=ctx,
                        )
                    )
        finally:
            self.finalizar_grupo_undo()
        return total_rejeitados

    def pontuar_betas_em_lote(
        self,
        escaladas: Sequence[dict[str, Any]],
        context_path: str | None = None,
    ) -> dict[str, int]:
        """
        Avalia candidatos de `betas_nao_scorados` em múltiplas escaladas de forma atômica
        via um único `CmdMacro`, aplicando triagem automática nos limiares canônicos:
        - `>= LIMIAR_APROVACAO_AUTO_BETA` (80): aprovado automaticamente em `Escalada.betas` (deduplicado);
        - `LIMIAR_REJEICAO_AUTO_BETA .. LIMIAR_APROVACAO_AUTO_BETA - 1` (30..79): enviado para
          `betas_nao_revisados` em ordem decrescente de score (revisão humana);
        - `< LIMIAR_REJEICAO_AUTO_BETA` (30): rejeitado automaticamente em `betas_rejeitados` (deduplicado).
        """
        from aresta_api.proto.generated import beta_pb2
        from coleta_de_betas.extratores.deduplicador import chave_identidade_midia, normalizar_url

        if (
            not isinstance(escaladas, Sequence)
            or isinstance(escaladas, (str, bytes))
            or not escaladas
        ):
            raise ValueError("Informe uma lista não vazia em 'escaladas' para pontuar betas.")

        operacoes: list[dict[str, Any]] = []
        total_candidatos = 0
        aprovados_automaticamente = 0
        enviados_revisao_humana = 0
        rejeitados_automaticamente = 0

        for item_esc in escaladas:
            esc_uid = str(item_esc.get("escalada_uid") or "").strip()
            esc_raw = self._obter_escalada_por_uid(esc_uid)
            caminho_cur, curadoria_esc = self._obter_caminho_e_curadoria_escalada(esc_uid)
            if caminho_cur is None or curadoria_esc is None:
                raise ValueError(f"Escalada '{esc_uid}' não possui candidatos em curadoria_betas.")

            avaliacoes = item_esc.get("avaliacoes")
            if (
                not isinstance(avaliacoes, Sequence)
                or isinstance(avaliacoes, (str, bytes))
                or not avaliacoes
            ):
                raise ValueError(
                    f"Informe uma lista não vazia em 'avaliacoes' para a escalada '{esc_uid}'."
                )

            mapa_indices_por_url: dict[str, int] = {}
            for idx_cand, cand in enumerate(curadoria_esc.betas_nao_scorados):
                chave_url = normalizar_url(cand.midia.url)
                if chave_url and chave_url not in mapa_indices_por_url:
                    mapa_indices_por_url[chave_url] = idx_cand

            indices_promovidos: dict[int, tuple[int, str]] = {}
            for av in avaliacoes:
                url_raw = str(av.get("url") or "").strip()
                url_norm = normalizar_url(url_raw)
                idx_cand = mapa_indices_por_url.get(url_norm, -1)
                if idx_cand < 0:
                    raise ValueError(
                        f"Candidato com URL '{url_raw}' não encontrado em betas_nao_scorados "
                        f"da escalada '{esc_uid}'."
                    )
                if idx_cand in indices_promovidos:
                    raise ValueError(
                        f"Avaliação duplicada para a URL '{url_raw}' na escalada '{esc_uid}'."
                    )

                score_bruto = av.get("llm_confidence_score")
                if (
                    isinstance(score_bruto, bool)
                    or not isinstance(score_bruto, int)
                    or not (0 <= score_bruto <= 100)
                ):
                    raise ValueError(
                        f"Score 'llm_confidence_score' inválido ({score_bruto!r}) para '{url_raw}'; "
                        "informe um inteiro entre 0 e 100."
                    )

                justificativa = str(av.get("llm_reasoning") or "").strip()
                if not justificativa:
                    raise ValueError(
                        f"Campo 'llm_reasoning' obrigatório e não vazio para '{url_raw}' "
                        f"na escalada '{esc_uid}'."
                    )

                indices_promovidos[idx_cand] = (score_bruto, justificativa)

            novos_nao_scorados: list[beta_pb2.CandidatoMidiaBeta] = []
            recem_pontuados_revisao: list[beta_pb2.CandidatoMidiaBeta] = []
            novos_betas_aprovados: list[beta_pb2.MidiaBeta] = []
            for b_ex in esc_raw.betas:
                copia_b = beta_pb2.MidiaBeta()
                copia_b.CopyFrom(b_ex)
                novos_betas_aprovados.append(copia_b)
            urls_aprovadas = {chave_identidade_midia(b.url) for b in novos_betas_aprovados}
            houve_auto_aprovacao = False

            novos_rejeitados: list[beta_pb2.MidiaBeta] = []
            for r_ex in curadoria_esc.betas_rejeitados:
                copia_r = beta_pb2.MidiaBeta()
                copia_r.CopyFrom(r_ex)
                novos_rejeitados.append(copia_r)
            urls_rejeitadas = {chave_identidade_midia(r.url) for r in novos_rejeitados}
            houve_auto_rejeicao = False

            for idx_cand, cand_orig in enumerate(curadoria_esc.betas_nao_scorados):
                if idx_cand not in indices_promovidos:
                    copia_mantida = beta_pb2.CandidatoMidiaBeta()
                    copia_mantida.CopyFrom(cand_orig)
                    novos_nao_scorados.append(copia_mantida)
                    continue

                score_val, justif_val = indices_promovidos[idx_cand]
                chave_midia = chave_identidade_midia(cand_orig.midia.url)
                if score_val >= LIMIAR_APROVACAO_AUTO_BETA:
                    aprovados_automaticamente += 1
                    if chave_midia not in urls_aprovadas:
                        novos_betas_aprovados.append(
                            beta_pb2.MidiaBeta(
                                url=cand_orig.midia.url,
                                titulo=cand_orig.midia.titulo,
                                fonte=cand_orig.midia.fonte,
                            )
                        )
                        urls_aprovadas.add(chave_midia)
                        houve_auto_aprovacao = True
                elif score_val < LIMIAR_REJEICAO_AUTO_BETA:
                    rejeitados_automaticamente += 1
                    if chave_midia not in urls_rejeitadas:
                        novos_rejeitados.append(
                            beta_pb2.MidiaBeta(
                                url=cand_orig.midia.url,
                                titulo=cand_orig.midia.titulo,
                                fonte=cand_orig.midia.fonte,
                            )
                        )
                        urls_rejeitadas.add(chave_midia)
                        houve_auto_rejeicao = True
                else:
                    enviados_revisao_humana += 1
                    copia_pont = beta_pb2.CandidatoMidiaBeta()
                    copia_pont.CopyFrom(cand_orig)
                    copia_pont.resultado_llm.llm_confidence_score = score_val
                    copia_pont.resultado_llm.llm_reasoning = justif_val
                    recem_pontuados_revisao.append(copia_pont)

            novos_nao_revisados: list[beta_pb2.CandidatoMidiaBeta] = []
            for item_existente in curadoria_esc.betas_nao_revisados:
                copia_ex = beta_pb2.CandidatoMidiaBeta()
                copia_ex.CopyFrom(item_existente)
                novos_nao_revisados.append(copia_ex)
            novos_nao_revisados.extend(recem_pontuados_revisao)
            novos_nao_revisados.sort(
                key=lambda c: int(c.resultado_llm.llm_confidence_score),
                reverse=True,
            )

            campos_curadoria: dict[str, Any] = {
                "betas_nao_scorados": novos_nao_scorados,
                "betas_nao_revisados": novos_nao_revisados,
            }
            if houve_auto_rejeicao:
                campos_curadoria["betas_rejeitados"] = novos_rejeitados
            operacoes.append({"alvo": caminho_cur, "campos": campos_curadoria})
            if houve_auto_aprovacao:
                operacoes.append({"alvo": esc_uid, "campos": {"betas": novos_betas_aprovados}})
            total_candidatos += len(indices_promovidos)

        ctx_anterior = self.contexto_atual_path
        if context_path is not None:
            self.contexto_atual_path = context_path
        try:
            self.alterar_em_lote(operacoes, texto_macro="Pontuar Betas (MCP)")
        finally:
            self.contexto_atual_path = ctx_anterior

        return {
            "escaladas_atualizadas": len(escaladas),
            "candidatos_pontuados": total_candidatos,
            "aprovados_automaticamente": aprovados_automaticamente,
            "enviados_revisao_humana": enviados_revisao_humana,
            "rejeitados_automaticamente": rejeitados_automaticamente,
        }

    @staticmethod
    def _resolver_fonte_midia_beta(fonte_bruta: Any, url_bruta: str) -> int:
        from aresta_api.proto.generated import beta_pb2
        from coleta_de_betas.extratores.blog import classificar_fonte_url

        if fonte_bruta is not None and fonte_bruta != "":
            desc_enum = beta_pb2.FonteMidia.Enum.DESCRIPTOR
            if isinstance(fonte_bruta, str):
                val_enum = desc_enum.values_by_name.get(fonte_bruta.strip().upper())
                if val_enum is not None and val_enum.number != beta_pb2.FonteMidia.INDEFINIDO:
                    return int(val_enum.number)
            elif (
                isinstance(fonte_bruta, int)
                and not isinstance(fonte_bruta, bool)
                and fonte_bruta in desc_enum.values_by_number
                and fonte_bruta != beta_pb2.FonteMidia.INDEFINIDO
            ):
                return int(fonte_bruta)
            raise ValueError(f"Fonte de mídia '{fonte_bruta}' inválida.")

        inferida = classificar_fonte_url(url_bruta)
        if inferida is None:
            raise ValueError(f"Não foi possível inferir a fonte da mídia pela URL '{url_bruta}'.")
        return int(inferida)

    @staticmethod
    def _indice_url_em_lista_curadoria(
        colecao: Sequence[Any], url_norm: str, eh_candidato: bool
    ) -> int:
        from coleta_de_betas.extratores.deduplicador import chave_identidade_midia

        chave_alvo = chave_identidade_midia(url_norm)
        for idx, item in enumerate(colecao):
            url_item = item.midia.url if eh_candidato else item.url
            if chave_identidade_midia(url_item) == chave_alvo:
                return idx
        return -1

    def adicionar_betas_para_revisao(
        self,
        itens: Sequence[dict[str, Any]],
        context_path: str | None = None,
    ) -> dict[str, int]:
        """
        Adiciona ou atualiza candidatos a beta para revisão humana por `(escalada_uid, url)`.
        Resgata itens presentes em `betas_rejeitados`, preserva itens já aprovados em
        `Escalada.betas` e roteia para `betas_nao_revisados` (com score) ou `betas_nao_scorados`.
        """
        from aresta_api.proto.generated import beta_pb2
        from coleta_de_betas.extratores.deduplicador import (
            chave_identidade_midia,
            normalizar_url,
        )

        if not isinstance(itens, Sequence) or isinstance(itens, (str, bytes)) or not itens:
            raise ValueError("Informe uma lista não vazia em 'itens' para adicionar betas.")

        itens_validados: list[dict[str, Any]] = []
        pares_vistos: set[tuple[str, str]] = set()
        for item in itens:
            esc_uid = str(item.get("escalada_uid") or "").strip()
            esc_raw = self._obter_escalada_por_uid(esc_uid)
            url_bruta = str(item.get("url") or "").strip()
            url_norm = normalizar_url(url_bruta)
            chave_midia = chave_identidade_midia(url_norm)
            if not url_norm or not chave_midia:
                raise ValueError(f"URL inválida '{url_bruta}' para a escalada '{esc_uid}'.")
            if (esc_uid, chave_midia) in pares_vistos:
                raise ValueError(
                    f"URL duplicada '{url_bruta}' para a escalada '{esc_uid}' no mesmo lote."
                )
            pares_vistos.add((esc_uid, chave_midia))

            fonte_num = self._resolver_fonte_midia_beta(item.get("fonte"), url_bruta)

            snippets_brutos = item.get("snippets")
            if snippets_brutos is None:
                snippets_limpos: list[str] = []
            elif isinstance(snippets_brutos, Sequence) and not isinstance(
                snippets_brutos, (str, bytes)
            ):
                snippets_limpos = [str(s).strip() for s in snippets_brutos if str(s).strip()]
            else:
                raise ValueError(f"O campo 'snippets' de '{url_bruta}' deve ser uma lista.")

            score_bruto = item.get("llm_confidence_score")
            justif_bruta = str(item.get("llm_reasoning") or "").strip()
            if (score_bruto is not None) != bool(justif_bruta):
                raise ValueError(
                    f"Informe ambos 'llm_confidence_score' e 'llm_reasoning' juntos para '{url_bruta}'."
                )
            if score_bruto is not None and (
                isinstance(score_bruto, bool)
                or not isinstance(score_bruto, int)
                or not (0 <= score_bruto <= 100)
            ):
                raise ValueError(
                    f"Score 'llm_confidence_score' inválido ({score_bruto!r}) para '{url_bruta}'; "
                    "informe um inteiro entre 0 e 100."
                )

            itens_validados.append(
                {
                    "escalada_uid": esc_uid,
                    "esc_raw": esc_raw,
                    "url_norm": url_norm,
                    "titulo": str(item.get("titulo") or "").strip(),
                    "fonte": fonte_num,
                    "snippets": snippets_limpos,
                    "score": score_bruto,
                    "justificativa": justif_bruta,
                }
            )

        resumo = {
            "adicionados_nao_revisados": 0,
            "adicionados_nao_scorados": 0,
            "resgatados_de_rejeitados": 0,
            "ja_aprovados": 0,
        }
        pendentes_mutacao: list[dict[str, Any]] = []
        for entrada in itens_validados:
            if (
                self._indice_url_em_lista_curadoria(
                    entrada["esc_raw"].betas, entrada["url_norm"], eh_candidato=False
                )
                >= 0
            ):
                resumo["ja_aprovados"] += 1
            else:
                pendentes_mutacao.append(entrada)

        if not pendentes_mutacao:
            return resumo

        ctx = context_path or self.contexto_atual_path
        self.iniciar_grupo_undo("Adicionar Betas para Revisão")
        try:
            for entrada in pendentes_mutacao:
                esc_uid = entrada["escalada_uid"]
                url_norm = entrada["url_norm"]
                caminho_cur, curadoria_esc = self._garantir_caminho_e_curadoria_escalada(
                    esc_uid, ctx
                )

                novo_cand = beta_pb2.CandidatoMidiaBeta()
                novo_cand.midia.url = url_norm
                novo_cand.midia.fonte = entrada["fonte"]

                idx_rej = self._indice_url_em_lista_curadoria(
                    curadoria_esc.betas_rejeitados, url_norm, eh_candidato=False
                )
                idx_ns = self._indice_url_em_lista_curadoria(
                    curadoria_esc.betas_nao_scorados, url_norm, eh_candidato=True
                )
                idx_nr = self._indice_url_em_lista_curadoria(
                    curadoria_esc.betas_nao_revisados, url_norm, eh_candidato=True
                )

                titulo_herdado = ""
                snippets_herdados: list[str] = []
                score_herdado: int | None = None
                justif_herdada = ""

                if idx_rej >= 0:
                    midia_rej = curadoria_esc.betas_rejeitados[idx_rej]
                    titulo_herdado = str(midia_rej.titulo)
                    self._executar_comando(
                        CmdRemoverRepeated(
                            model=self.model,
                            alvo=caminho_cur,
                            campo_nome="betas_rejeitados",
                            index=idx_rej,
                            valor_removido=midia_rej,
                            context_path=ctx,
                        )
                    )
                    resumo["resgatados_de_rejeitados"] += 1

                if idx_ns >= 0:
                    cand_ns = curadoria_esc.betas_nao_scorados[idx_ns]
                    titulo_herdado = titulo_herdado or str(cand_ns.midia.titulo)
                    snippets_herdados.extend(cand_ns.snippets)
                    self._executar_comando(
                        CmdRemoverRepeated(
                            model=self.model,
                            alvo=caminho_cur,
                            campo_nome="betas_nao_scorados",
                            index=idx_ns,
                            valor_removido=cand_ns,
                            context_path=ctx,
                        )
                    )

                estava_em_nr = idx_nr >= 0
                if estava_em_nr:
                    cand_nr = curadoria_esc.betas_nao_revisados[idx_nr]
                    titulo_herdado = titulo_herdado or str(cand_nr.midia.titulo)
                    snippets_herdados.extend(cand_nr.snippets)
                    score_herdado = int(cand_nr.resultado_llm.llm_confidence_score)
                    justif_herdada = str(cand_nr.resultado_llm.llm_reasoning)
                    self._executar_comando(
                        CmdRemoverRepeated(
                            model=self.model,
                            alvo=caminho_cur,
                            campo_nome="betas_nao_revisados",
                            index=idx_nr,
                            valor_removido=cand_nr,
                            context_path=ctx,
                        )
                    )

                novo_cand.midia.titulo = entrada["titulo"] or titulo_herdado
                for trecho in [*snippets_herdados, *entrada["snippets"]]:
                    if trecho not in novo_cand.snippets:
                        novo_cand.snippets.append(trecho)

                score_final = entrada["score"] if entrada["score"] is not None else score_herdado
                justif_final = entrada["justificativa"] or justif_herdada

                if score_final is not None:
                    novo_cand.resultado_llm.llm_confidence_score = int(score_final)
                    novo_cand.resultado_llm.llm_reasoning = justif_final
                    idx_ins = len(curadoria_esc.betas_nao_revisados)
                    for i, existente in enumerate(curadoria_esc.betas_nao_revisados):
                        if int(score_final) > existente.resultado_llm.llm_confidence_score:
                            idx_ins = i
                            break
                    self._executar_comando(
                        CmdAdicionarRepeated(
                            model=self.model,
                            alvo=caminho_cur,
                            campo_nome="betas_nao_revisados",
                            index=idx_ins,
                            valor=novo_cand,
                            context_path=ctx,
                        )
                    )
                    if not estava_em_nr:
                        resumo["adicionados_nao_revisados"] += 1
                else:
                    self._executar_comando(
                        CmdAdicionarRepeated(
                            model=self.model,
                            alvo=caminho_cur,
                            campo_nome="betas_nao_scorados",
                            index=len(curadoria_esc.betas_nao_scorados),
                            valor=novo_cand,
                            context_path=ctx,
                        )
                    )
                    resumo["adicionados_nao_scorados"] += 1
        finally:
            self.finalizar_grupo_undo()
        return resumo

    def remover_betas_por_url(
        self,
        itens: Sequence[dict[str, Any]],
        bloquear_futura_coleta: bool = True,
        context_path: str | None = None,
    ) -> dict[str, int]:
        """
        Remove betas de uma escalada por `(escalada_uid, url)` de `Escalada.betas` ou das filas
        pendentes, movendo-os para `betas_rejeitados` quando `bloquear_futura_coleta=True`.
        """
        from aresta_api.proto.generated import beta_pb2
        from coleta_de_betas.extratores.deduplicador import (
            chave_identidade_midia,
            normalizar_url,
        )

        if not isinstance(itens, Sequence) or isinstance(itens, (str, bytes)) or not itens:
            raise ValueError("Informe uma lista não vazia em 'itens' para remover betas.")

        itens_validados: list[dict[str, Any]] = []
        pares_vistos: set[tuple[str, str]] = set()
        for item in itens:
            esc_uid = str(item.get("escalada_uid") or "").strip()
            esc_raw = self._obter_escalada_por_uid(esc_uid)
            url_bruta = str(item.get("url") or "").strip()
            url_norm = normalizar_url(url_bruta)
            chave_midia = chave_identidade_midia(url_norm)
            if not url_norm or not chave_midia:
                raise ValueError(f"URL inválida '{url_bruta}' para a escalada '{esc_uid}'.")
            if (esc_uid, chave_midia) in pares_vistos:
                raise ValueError(
                    f"URL duplicada '{url_bruta}' para a escalada '{esc_uid}' no mesmo lote."
                )
            pares_vistos.add((esc_uid, chave_midia))

            bloquear_item = bool(item.get("bloquear_futura_coleta", bloquear_futura_coleta))
            cur_esc = self._obter_curadoria_escalada(esc_uid)
            encontrada = (
                self._indice_url_em_lista_curadoria(esc_raw.betas, url_norm, eh_candidato=False)
                >= 0
            )
            if not encontrada and cur_esc is not None:
                encontrada = (
                    self._indice_url_em_lista_curadoria(
                        cur_esc.betas_nao_revisados, url_norm, eh_candidato=True
                    )
                    >= 0
                    or self._indice_url_em_lista_curadoria(
                        cur_esc.betas_nao_scorados, url_norm, eh_candidato=True
                    )
                    >= 0
                    or (
                        not bloquear_item
                        and self._indice_url_em_lista_curadoria(
                            cur_esc.betas_rejeitados, url_norm, eh_candidato=False
                        )
                        >= 0
                    )
                )
            if not encontrada:
                raise ValueError(
                    f"Mídia com URL '{url_bruta}' não encontrada na escalada '{esc_uid}'."
                )

            itens_validados.append(
                {
                    "escalada_uid": esc_uid,
                    "esc_raw": esc_raw,
                    "url_norm": url_norm,
                    "bloquear": bloquear_item,
                }
            )

        resumo = {
            "removidos_de_aprovados": 0,
            "removidos_de_pendentes": 0,
            "movidos_para_rejeitados": 0,
        }
        ctx = context_path or self.contexto_atual_path
        self.iniciar_grupo_undo("Remover Betas")
        try:
            for entrada in itens_validados:
                esc_uid = entrada["escalada_uid"]
                esc_raw = entrada["esc_raw"]
                url_norm = entrada["url_norm"]
                bloquear_item = entrada["bloquear"]

                titulo_cap = ""
                fonte_cap = beta_pb2.FonteMidia.INDEFINIDO

                idx_ap = self._indice_url_em_lista_curadoria(
                    esc_raw.betas, url_norm, eh_candidato=False
                )
                if idx_ap >= 0:
                    midia_ap = esc_raw.betas[idx_ap]
                    titulo_cap = str(midia_ap.titulo)
                    fonte_cap = midia_ap.fonte
                    self._executar_comando(
                        CmdRemoverRepeated(
                            model=self.model,
                            alvo=esc_uid,
                            campo_nome="betas",
                            index=idx_ap,
                            valor_removido=midia_ap,
                            context_path=ctx,
                        )
                    )
                    resumo["removidos_de_aprovados"] += 1

                caminho_cur, cur_esc = self._obter_caminho_e_curadoria_escalada(esc_uid)
                if caminho_cur is not None and cur_esc is not None:
                    for campo_pend in ("betas_nao_revisados", "betas_nao_scorados"):
                        colecao = getattr(cur_esc, campo_pend)
                        idx_p = self._indice_url_em_lista_curadoria(
                            colecao, url_norm, eh_candidato=True
                        )
                        if idx_p >= 0:
                            cand_p = colecao[idx_p]
                            titulo_cap = titulo_cap or str(cand_p.midia.titulo)
                            if fonte_cap == beta_pb2.FonteMidia.INDEFINIDO:
                                fonte_cap = cand_p.midia.fonte
                            self._executar_comando(
                                CmdRemoverRepeated(
                                    model=self.model,
                                    alvo=caminho_cur,
                                    campo_nome=campo_pend,
                                    index=idx_p,
                                    valor_removido=cand_p,
                                    context_path=ctx,
                                )
                            )
                            resumo["removidos_de_pendentes"] += 1

                    if not bloquear_item:
                        idx_rej = self._indice_url_em_lista_curadoria(
                            cur_esc.betas_rejeitados, url_norm, eh_candidato=False
                        )
                        if idx_rej >= 0:
                            midia_rej = cur_esc.betas_rejeitados[idx_rej]
                            self._executar_comando(
                                CmdRemoverRepeated(
                                    model=self.model,
                                    alvo=caminho_cur,
                                    campo_nome="betas_rejeitados",
                                    index=idx_rej,
                                    valor_removido=midia_rej,
                                    context_path=ctx,
                                )
                            )

                if bloquear_item:
                    caminho_cur, cur_esc = self._garantir_caminho_e_curadoria_escalada(esc_uid, ctx)
                    if (
                        self._indice_url_em_lista_curadoria(
                            cur_esc.betas_rejeitados, url_norm, eh_candidato=False
                        )
                        < 0
                    ):
                        self._executar_comando(
                            CmdAdicionarRepeated(
                                model=self.model,
                                alvo=caminho_cur,
                                campo_nome="betas_rejeitados",
                                index=len(cur_esc.betas_rejeitados),
                                valor=beta_pb2.MidiaBeta(
                                    url=url_norm,
                                    titulo=titulo_cap,
                                    fonte=fonte_cap,
                                ),
                                context_path=ctx,
                            )
                        )
                        resumo["movidos_para_rejeitados"] += 1
        finally:
            self.finalizar_grupo_undo()
        return resumo
