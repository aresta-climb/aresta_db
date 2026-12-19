# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from PySide6.QtWidgets import QWidget

from editor.core.telemetria import reportar_erro
from editor.views.dialogos_mensagem import (
    copiar_texto_area_transferencia,
    criar_caixa_mensagem_detalhada,
)


def copiar_para_area_transferencia(texto: str) -> None:
    """Copia o texto fornecido para a área de transferência do sistema."""
    copiar_texto_area_transferencia(texto)


def criar_dialogo_erro_salvamento(
    pai: QWidget | None, erro: str | Exception, traceback_detalhado: str = ""
) -> object:
    """
    Constrói uma caixa de diálogo informativa e acolhedora orientando o usuário
    sobre falhas durante o salvamento ou compilação do croqui, mantendo os
    detalhes técnicos acessíveis em uma seção expansível.
    """
    mensagem_informativa = (
        "Ocorreu um erro durante o processo de compilação ou persistência.\n\n"
        "Seus dados em tela permanecem seguros e não foram perdidos. "
        "Você pode tentar salvar novamente ou copiar os detalhes técnicos "
        "para relatar o problema aos desenvolvedores."
    )

    texto_erro = str(erro)
    detalhes = f"Erro: {texto_erro}"
    if traceback_detalhado:
        detalhes = f"{detalhes}\n\nDetalhes técnicos e rastreamento:\n{traceback_detalhado}"

    return criar_caixa_mensagem_detalhada(
        pai,
        titulo="Não foi possível salvar o croqui",
        texto="Não foi possível salvar o croqui.",
        texto_informativo=mensagem_informativa,
        detalhes_tecnicos=detalhes,
    )


def exibir_dialogo_erro_salvamento(
    pai: QWidget | None,
    erro: str | Exception,
    traceback_detalhado: str = "",
    *,
    reportar_telemetria: bool = False,
) -> int:
    """
    Constrói e exibe modalmente o diálogo de erro de salvamento amigável.
    Quando `reportar_telemetria=True`, reporta também a falha pelo funil unificado.
    """
    if reportar_telemetria:
        reportar_erro(
            erro,
            etapa="salvamento_croqui",
            mensagem="Falha ao salvar o croqui",
            contexto_extra={"traceback": traceback_detalhado} if traceback_detalhado else None,
        )
    dialogo = criar_dialogo_erro_salvamento(pai, erro, traceback_detalhado)
    return int(dialogo.exec())  # type: ignore[attr-defined]
