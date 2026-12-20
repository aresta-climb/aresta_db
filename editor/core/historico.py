# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import contextlib
import contextvars
from collections.abc import Iterator
from dataclasses import dataclass
from enum import Enum
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtGui import QUndoCommand, QUndoStack

from editor.core.registro_log import obter_logger
from editor.core.telemetria import anexar_diario_escopo, registrar_breadcrumb_comando

logger = obter_logger("historico")

_EM_EXECUCAO_MCP: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "aresta_em_execucao_mcp", default=False
)


def esta_em_execucao_mcp() -> bool:
    """Indica se o código atual está executando dentro de uma chamada `tools/call` do MCP."""
    return bool(_EM_EXECUCAO_MCP.get())


@contextlib.contextmanager
def contexto_execucao_mcp() -> Iterator[None]:
    """Marca temporariamente o escopo de execução como originado por uma ferramenta MCP."""
    token = _EM_EXECUCAO_MCP.set(True)
    try:
        yield
    finally:
        _EM_EXECUCAO_MCP.reset(token)


class StatusDesfazerTurnoIa(Enum):
    """Resultado possível ao tentar reverter as ações de um turno do agente de IA."""

    DESFEITO = "desfeito"
    NADA_A_DESFAZER = "nada_a_desfazer"
    REQUER_CONFIRMACAO_EDICAO_HUMANA = "requer_confirmacao_edicao_humana"
    RECUO_MANUAL_ALEM_DO_TURNO = "recuo_manual_alem_do_turno"


@dataclass(frozen=True)
class ResultadoDesfazerTurnoIa:
    """Relatório estruturado da reversão de um turno da IA no `GerenciadorHistorico`."""

    status: StatusDesfazerTurnoIa
    passos_desfeitos: int = 0
    mensagem: str = ""


class RastreadorTurnoHistorico:
    """
    Acompanha um turno de execução da IA sobre o `GerenciadorHistorico`, detectando com
    precisão edições humanas intercaladas, mesclagens (`mergeWith`) entre humano e MCP e
    recuos manuais (`Ctrl+Z`) abaixo do índice inicial do turno.
    """

    def __init__(self, historico: "GerenciadorHistorico") -> None:
        self._historico = historico
        self._pilha = historico.obter_pilha()
        self.indice_inicio: int = self._pilha.index()
        self.indice_minimo_atingido: int = self.indice_inicio
        self.comandos_mcp: int = 0
        self.houve_edicao_humana_intercalada: bool = False
        self.houve_merge_com_humano: bool = False
        self._ativo: bool = True
        self._historico.sinal_comando_executado.connect(self._ao_executar_comando)
        self._pilha.indexChanged.connect(self._ao_alterar_indice)

    @property
    def tem_alteracoes_mcp(self) -> bool:
        return self.comandos_mcp > 0

    def _ao_executar_comando(self, origem: str, novo_indice: int, houve_merge: bool) -> None:
        if origem == "mcp":
            self.comandos_mcp += 1
            if houve_merge and self._historico.obter_origem_comando(novo_indice - 1) == "misto":
                self.houve_merge_com_humano = True
        else:
            self.houve_edicao_humana_intercalada = True

    def _ao_alterar_indice(self, novo_indice: int) -> None:
        if novo_indice < self.indice_minimo_atingido:
            self.indice_minimo_atingido = novo_indice

    def desfazer_turno(self, *, forcar_com_intercalacao: bool = False) -> ResultadoDesfazerTurnoIa:
        """
        Reverte os comandos aplicados desde `indice_inicio`.
        Recusa automaticamente se o usuário já recuou manualmente além do início do turno
        e solicita confirmação caso haja edições humanas intercaladas ou mescladas.
        """
        if self.comandos_mcp == 0:
            return ResultadoDesfazerTurnoIa(
                status=StatusDesfazerTurnoIa.NADA_A_DESFAZER,
                mensagem="Este turno não realizou alterações no croqui.",
            )
        if self.indice_minimo_atingido < self.indice_inicio:
            return ResultadoDesfazerTurnoIa(
                status=StatusDesfazerTurnoIa.RECUO_MANUAL_ALEM_DO_TURNO,
                mensagem=(
                    "O histórico já foi recuado manualmente além do início deste turno; "
                    "use Desfazer/Refazer manualmente para evitar perder alterações anteriores."
                ),
            )
        if (
            self.houve_edicao_humana_intercalada or self.houve_merge_com_humano
        ) and not forcar_com_intercalacao:
            return ResultadoDesfazerTurnoIa(
                status=StatusDesfazerTurnoIa.REQUER_CONFIRMACAO_EDICAO_HUMANA,
                mensagem=(
                    "Foram detectadas edições manuais intercaladas ou mescladas com este turno. "
                    "Confirme se deseja desfazer todas as alterações até o início do turno."
                ),
            )

        alvo = self.indice_inicio
        passos = 0
        while self._pilha.index() > alvo and self._pilha.canUndo():
            self._historico.desfazer()
            passos += 1
        return ResultadoDesfazerTurnoIa(
            status=StatusDesfazerTurnoIa.DESFEITO,
            passos_desfeitos=passos,
            mensagem=f"{passos} {'ação desfeita' if passos == 1 else 'ações desfeitas'}.",
        )

    def encerrar(self) -> None:
        """Desconecta os sinais do histórico ao descartar o rastreador."""
        if not self._ativo:
            return
        self._ativo = False
        self._historico.sinal_comando_executado.disconnect(self._ao_executar_comando)
        self._pilha.indexChanged.disconnect(self._ao_alterar_indice)


class GerenciadorHistorico(QObject):
    """
    Gerenciador global da pilha de desfazer/refazer (Undo/Redo) do Editor Aresta.
    Utiliza o QUndoStack do PySide6 sob o capô para manter o histórico unificado
    e emite sinais reativos para sincronização eficiente da UI.
    """

    sinal_campo_alterado: Signal = Signal(object, str, object)  # id_msg, campo, novo_valor
    sinal_item_adicionado: Signal = Signal(object, str, int)  # id_msg, campo, indice
    sinal_item_removido: Signal = Signal(object, str, int)  # id_msg, campo, indice
    sinal_foco_requisitado: Signal = Signal(str)  # contexto_ui
    sinal_comando_executado: Signal = Signal(str, int, bool)  # origem, novo_index, houve_merge

    def __init__(self, parent: QObject | None = None, diario: Any = None) -> None:
        super().__init__(parent)
        self._pilha: QUndoStack = QUndoStack(self)
        self._ultimo_index: int = 0
        self._origens_por_indice: list[str] = []
        self._total_base_salva: int = 0
        self._prefixo_salvo_intacto: int = 0
        self._base_salva_efemera: list[dict[str, Any]] = []
        self._desfazer_salvos_restaurados: list[dict[str, Any]] = []
        self._diario: Any = diario
        self._gravacao_pausada: bool = False
        self.intervalo_debounce_ms: int = 300
        self._timer_sincronizacao: QTimer = QTimer(self)
        self._timer_sincronizacao.setSingleShot(True)
        self._timer_sincronizacao.timeout.connect(self._sincronizar_diario_pendente_imediato)
        if self._diario and hasattr(self._diario, "_hook_flush"):
            self._diario._hook_flush = self.flush_diario_pendente
        self._pilha.indexChanged.connect(self._on_index_changed)

    def definir_gerenciador_diario(self, diario: Any) -> None:
        """Configura o GerenciadorDiario associado para persistência append-only."""
        self.flush_diario_pendente()
        if (
            self._diario
            and getattr(self._diario, "_hook_flush", None) == self.flush_diario_pendente
        ):
            self._diario._hook_flush = None
        self._diario = diario
        if self._diario and hasattr(self._diario, "_hook_flush"):
            self._diario._hook_flush = self.flush_diario_pendente

    def obter_gerenciador_diario(self) -> Any:
        """Retorna o GerenciadorDiario associado, se houver."""
        return self._diario

    def obter_pilha(self) -> QUndoStack:
        """Retorna a pilha interna do QUndoStack."""
        return self._pilha

    def obter_origem_comando(self, indice: int) -> str:
        """Retorna a origem registrada ('humano', 'mcp' ou 'misto') para o comando em `indice`."""
        if 0 <= indice < len(self._origens_por_indice):
            return self._origens_por_indice[indice]
        return "humano"

    def iniciar_rastreamento_turno_ia(self) -> RastreadorTurnoHistorico:
        """Cria um rastreador de turno acoplado a este histórico para Undo seguro da IA."""
        return RastreadorTurnoHistorico(self)

    def executar(self, comando: QUndoCommand) -> None:
        """Executa um comando e o empilha no histórico, persistindo no diário se ativo."""
        origem = "mcp" if esta_em_execucao_mcp() else "humano"
        idx_antes = self._pilha.index()
        count_antes = self._pilha.count()
        descartou_ramo_redo = idx_antes < count_antes
        if idx_antes < self._prefixo_salvo_intacto:
            self._prefixo_salvo_intacto = idx_antes
        self._pilha.push(comando)
        count_depois = self._pilha.count()
        idx_depois = self._pilha.index()

        houve_merge = count_depois == count_antes and count_depois > 0 and not descartou_ramo_redo
        if descartou_ramo_redo:
            self._origens_por_indice = self._origens_por_indice[:idx_antes]
        if houve_merge or (len(self._origens_por_indice) == count_depois and count_depois > 0):
            pos_merge = idx_depois - 1
            if self._origens_por_indice[pos_merge] != origem:
                self._origens_por_indice[pos_merge] = "misto"
        else:
            self._origens_por_indice.append(origem)
        self.sinal_comando_executado.emit(origem, idx_depois, houve_merge)

        registrar_breadcrumb_comando(comando)

        if self._diario and not self._gravacao_pausada:
            # Se o comando foi mesclado pelo QUndoStack (a contagem não aumentou),
            # agenda a sincronização do diário pendente no disco com debounce para digitação fluida.
            if count_depois == count_antes and count_depois > 0 and not descartou_ramo_redo:
                self._sincronizar_diario_pendente()
            elif descartou_ramo_redo or self._prefixo_salvo_intacto < self._total_base_salva:
                self.flush_diario_pendente()
                self._sincronizar_diario_pendente_imediato()
            else:
                self.flush_diario_pendente()
                self._diario.gravar_comando_pendente(comando)
                anexar_diario_escopo(self._diario)

    def registrar_salvamento_concluido(self, undo_index: int) -> None:
        """Atualiza a linha de base de comandos salvos após consolidação no disco."""
        alvo_idx = max(0, min(int(undo_index), self._pilha.count()))
        self._desfazer_salvos_restaurados.clear()
        if self._diario and getattr(self._diario, "apenas_pendente", False):
            self._base_salva_efemera = [
                dict(cmd.serializar(anonimizado=False))
                for i in range(alvo_idx)
                if (cmd := self._pilha.command(i)) is not None and hasattr(cmd, "serializar")
            ]
            self._total_base_salva = len(self._base_salva_efemera)
        else:
            self._base_salva_efemera.clear()
            self._total_base_salva = alvo_idx
        self._prefixo_salvo_intacto = min(self._total_base_salva, self._pilha.index())
        if self._pilha.index() == alvo_idx:
            self._pilha.setClean()

    def _sincronizar_diario_pendente(self) -> None:
        """Agenda a sincronização do diário pendente no disco respeitando o debounce."""
        if not self._diario:
            return
        from PySide6.QtCore import QCoreApplication

        if self.intervalo_debounce_ms > 0 and QCoreApplication.instance() is not None:
            self._timer_sincronizacao.start(self.intervalo_debounce_ms)
        else:
            self._sincronizar_diario_pendente_imediato()

    def flush_diario_pendente(self) -> None:
        """Força a persistência imediata de quaisquer alterações pendentes agendadas via debounce."""
        if hasattr(self, "_timer_sincronizacao") and self._timer_sincronizacao.isActive():
            self._timer_sincronizacao.stop()
            self._sincronizar_diario_pendente_imediato()

    def _sincronizar_diario_pendente_imediato(self) -> None:
        """Reescreve diario_pendente.bin imediatamente com os comandos pendentes atualmente na pilha."""
        if not self._diario:
            return
        current_idx = self._pilha.index()
        if self._total_base_salva > 0:
            base_efetiva = min(self._prefixo_salvo_intacto, current_idx)
            recuos = self._total_base_salva - base_efetiva
            start_idx = base_efetiva
        else:
            clean_idx = self._pilha.cleanIndex()
            start_idx = max(0, clean_idx) if clean_idx >= 0 else 0
            recuos = 0
        comandos_pendentes: list[Any] = [
            {"__controle_diario__": "desfazer_salvo", "comando": cmd_dict}
            for cmd_dict in self._desfazer_salvos_restaurados
        ]
        if recuos > 0:
            if getattr(self._diario, "apenas_pendente", False):
                for cmd_dict in reversed(
                    self._base_salva_efemera[base_efetiva : self._total_base_salva]
                ):
                    comandos_pendentes.append(
                        {"__controle_diario__": "desfazer_salvo", "comando": cmd_dict}
                    )
            else:
                comandos_pendentes.append({"__controle_diario__": "recuo_salvo", "passos": recuos})
        for i in range(start_idx, current_idx):
            cmd = self._pilha.command(i)
            if cmd:
                comandos_pendentes.append(cmd)
        self._diario.substituir_comandos_pendentes(comandos_pendentes)
        anexar_diario_escopo(self._diario)

    def push(self, comando: QUndoCommand) -> None:
        """Atalho compatível com QUndoStack que executa e persiste no diário."""
        self.executar(comando)

    def __getattr__(self, name: str) -> Any:
        """Delega chamadas públicas desconhecidas para a pilha interna QUndoStack."""
        if name.startswith("_"):
            raise AttributeError(f"'{type(self).__name__}' object has no attribute '{name}'")
        return getattr(self._pilha, name)

    def carregar_diario_salvo(self, model: Any, diario: Any) -> int:
        """
        Popula a QUndoStack com os comandos de `diario_salvo.bin` de forma silenciosa e instantânea.

        Como o `croqui.yaml` lido do disco já se encontra no estado consolidado final pós-salvamento,
        não realizamos mutações redundantes no modelo Protobuf. Cada comando deserializado é armado
        com `armar_carregamento_silencioso()`. Quando o Qt invoca `redo()` internamente durante o `push()`,
        a mutação é ignorada e a flag é desarmada.

        Dessa forma, o boot é instantâneo e qualquer `undo()` (Ctrl+Z) subsequente funciona normalmente.

        Retorna o número de comandos salvos carregados na pilha.
        """
        from editor.commands.comandos_protobuf import deserializar_comando

        self.limpar()
        comandos_salvos = diario.ler_diario_salvo()
        if not comandos_salvos:
            return 0

        self._gravacao_pausada = True
        total_carregados = 0

        try:
            for cmd_dict in comandos_salvos:
                try:
                    cmd = deserializar_comando(cmd_dict, model)
                    if hasattr(cmd, "armar_carregamento_silencioso"):
                        cmd.armar_carregamento_silencioso()
                    else:
                        cmd._ignorar_primeiro_redo = True
                    self._pilha.push(cmd)

                    total_carregados += 1
                except (ValueError, AttributeError, LookupError, TypeError) as e:
                    logger.warning("Comando corrompido ou órfão descartado do diário salvo: %s", e)
                    continue
                except Exception as e:
                    logger.error("Erro inesperado ao deserializar comando salvo: %s", e)
                    continue
        finally:
            self._origens_por_indice = ["humano"] * self._pilha.count()
            self._total_base_salva = total_carregados
            self._prefixo_salvo_intacto = total_carregados
            self._pilha.setClean()
            self._gravacao_pausada = False

        return total_carregados

    def restaurar_do_diario(self, model: Any, diario: Any) -> int:
        """
        Reconstrói o estado do modelo e popula a QUndoStack a partir do diário pendente.
        Retorna o número de comandos restaurados com sucesso.
        """
        from editor.commands.comandos_protobuf import deserializar_comando

        comandos_dados = diario.ler_diario_pendente()
        if not comandos_dados:
            self.definir_gerenciador_diario(diario)
            return 0

        self._gravacao_pausada = True
        total_restaurados = 0
        try:
            for cmd_dict in comandos_dados:
                if (
                    isinstance(cmd_dict, dict)
                    and cmd_dict.get("__controle_diario__") == "recuo_salvo"
                ):
                    passos_recuo = max(0, int(cmd_dict.get("passos", 0)))
                    for _ in range(passos_recuo):
                        if self._pilha.canUndo():
                            self._pilha.undo()
                    self._prefixo_salvo_intacto = min(
                        self._prefixo_salvo_intacto, self._pilha.index()
                    )
                    continue
                eh_desfazer_salvo = (
                    isinstance(cmd_dict, dict)
                    and cmd_dict.get("__controle_diario__") == "desfazer_salvo"
                )
                try:
                    alvo_dict = cmd_dict["comando"] if eh_desfazer_salvo else cmd_dict
                    cmd = deserializar_comando(alvo_dict, model)
                    if eh_desfazer_salvo:
                        cmd.undo()
                        self._desfazer_salvos_restaurados.append(dict(alvo_dict))
                    else:
                        cmd.redo()
                        cmd.armar_carregamento_silencioso()
                        self._pilha.push(cmd)
                        total_restaurados += 1
                except (ValueError, AttributeError, LookupError, TypeError) as e:
                    logger.warning(
                        "Comando corrompido ou órfão descartado do diário pendente: %s", e
                    )
                    continue
                except Exception as e:
                    logger.error("Erro inesperado ao restaurar comando do diário pendente: %s", e)
                    continue
        finally:
            self._origens_por_indice = ["humano"] * self._pilha.count()
            self._gravacao_pausada = False
            self.definir_gerenciador_diario(diario)
            self._sincronizar_diario_pendente_imediato()

        return total_restaurados

    def desfazer(self) -> None:
        """Desfaz o último comando empilhado."""
        if self._pilha.canUndo():
            self.flush_diario_pendente()
            self._pilha.undo()
            if self._diario and not self._gravacao_pausada:
                self._sincronizar_diario_pendente_imediato()

    def refazer(self) -> None:
        """Refaz o próximo comando na pilha."""
        if self._pilha.canRedo():
            self.flush_diario_pendente()
            self._pilha.redo()
            if self._diario and not self._gravacao_pausada:
                self._sincronizar_diario_pendente_imediato()

    def limpar(self) -> None:
        """Limpa o histórico atual."""
        if hasattr(self, "_timer_sincronizacao"):
            self._timer_sincronizacao.stop()
        self._pilha.clear()
        self._ultimo_index = 0
        self._origens_por_indice.clear()
        self._total_base_salva = 0
        self._prefixo_salvo_intacto = 0
        self._base_salva_efemera.clear()
        self._desfazer_salvos_restaurados.clear()

    @Slot(int)
    def _on_index_changed(self, novo_index: int) -> None:
        diff = novo_index - self._ultimo_index
        if diff == 0:
            return

        if self._gravacao_pausada:
            self._ultimo_index = novo_index
            return

        if diff > 0:
            # Redo ou Push: o comando executado está no índice anterior
            cmd = self._pilha.command(novo_index - 1)
            self._despachar_sinal(cmd, is_undo=False)
        else:
            # Undo: o comando desfeito está no índice atual (onde a pilha estava antes)
            cmd = self._pilha.command(novo_index)
            self._despachar_sinal(cmd, is_undo=True)
        self._ultimo_index = novo_index

    def _despachar_sinal(self, cmd: QUndoCommand | None, is_undo: bool) -> None:
        from editor.commands.comandos_protobuf import (
            CmdAdicionarRepeated,
            CmdAlterarCampo,
            CmdRemoverRepeated,
            MensagemAlvoNaoEncontradaError,
        )

        if not cmd:
            return

        if hasattr(cmd, "contexto_ui") and cmd.contexto_ui:
            self.sinal_foco_requisitado.emit(cmd.contexto_ui)

        if cmd.childCount() > 0:
            for i in range(cmd.childCount()):
                self._despachar_sinal(cmd.child(i), is_undo)
            return

        if hasattr(cmd, "comandos") and cmd.comandos:
            sub_comandos = reversed(cmd.comandos) if is_undo else cmd.comandos
            for sub_cmd in sub_comandos:
                self._despachar_sinal(sub_cmd, is_undo)
            return

        def _obter_msg_segura(comando: Any) -> Any:
            try:
                obter_fn = getattr(comando, "_obter_msg", None)
                if callable(obter_fn):
                    return obter_fn(levantar_se_nao_encontrado=True)
                return getattr(comando, "msg", None)
            except (MensagemAlvoNaoEncontradaError, LookupError, AttributeError):
                return None

        if isinstance(cmd, CmdAlterarCampo):
            msg = _obter_msg_segura(cmd)
            if msg is None:
                return
            valor = cmd.valor_antigo if is_undo else cmd.valor_novo
            self.sinal_campo_alterado.emit(id(msg), cmd.campo_nome, valor)

        elif isinstance(cmd, CmdAdicionarRepeated):
            msg = _obter_msg_segura(cmd)
            if msg is None:
                return
            if is_undo:
                self.sinal_item_removido.emit(id(msg), cmd.campo_nome, cmd.index)
            else:
                self.sinal_item_adicionado.emit(id(msg), cmd.campo_nome, cmd.index)

        elif isinstance(cmd, CmdRemoverRepeated):
            msg = _obter_msg_segura(cmd)
            if msg is None:
                return
            if is_undo:
                self.sinal_item_adicionado.emit(id(msg), cmd.campo_nome, cmd.index)
            else:
                self.sinal_item_removido.emit(id(msg), cmd.campo_nome, cmd.index)
