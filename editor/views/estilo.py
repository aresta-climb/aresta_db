# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from typing import Any

import qtawesome as qta
from PySide6.QtGui import QIcon


class Icones:
    """Centraliza o mapeamento e estilo de ícones do editor usando QtAwesome."""

    COR_NORMAL: str = "#454545"
    COR_DESTAQUE: str = "#2b579a"
    COR_SUCESSO: str = "#28a745"
    COR_ERRO: str = "#dc3545"
    COR_MUTED: str = "#777777"
    COR_DESABILITADO: str = "#adb5bd"
    COR_ARVORE_TEXTO: str = "#212529"
    COR_EXPANDO_TEXTO: str = "#57606a"
    COR_EXPANDO_ICONE: str = "#6e7781"

    # Mapeamento de ações para identificadores do QtAwesome (FontAwesome 5 / Material Design Icons)
    MAPA: dict[str, str] = {
        "logo": "fa5s.mountain",
        "novo": "fa5s.folder-open",
        "salvar": "fa5s.save",
        "desfazer": "fa5s.undo",
        "refazer": "fa5s.redo",
        "exportar": "fa5s.file-export",
        "celular": "fa5s.mobile-alt",
        "publicar": "fa5s.paper-plane",
        "enviar": "fa5s.paper-plane",
        "nuvem": "fa5s.cloud-upload-alt",
        "externo": "fa5s.external-link-alt",
        "github": "fa5b.github",
        "painel": "fa5s.tachometer-alt",
        "dados": "fa5s.database",
        "imagens": "fa5s.images",
        "mapas": "fa5s.map-marked-alt",
        "navegacao": "fa5s.route",
        "betas": "fa5s.video",
        "traducoes": "fa5s.language",
        "historico": "fa5s.history",
        "ia": "mdi6.creation",
        "lixeira": "fa5s.trash-alt",
        "check": "fa5s.check",
        "lapis": "fa5s.pencil-alt",
        "inverter": "fa5s.exchange-alt",
        "sincronizar": "fa5s.sync-alt",
        "arvore_croqui": "fa5s.mountain",
        "arvore_regras": "fa5s.shield-alt",
        "arvore_explorar": "fa5s.compass",
        "arvore_comunidade": "fa5s.users",
        "arvore_pagina": "fa5s.file-alt",
        "arvore_grupo": "fa5s.layer-group",
        "arvore_setor": "fa5s.map-pin",
        "arvore_escalada": "fa5s.route",
        "arvore_mapas": "fa5s.map-marked-alt",
        "arvore_expando": "fa5s.folder",
        "arvore_adicionar": "fa5s.plus-circle",
    }

    # Estilo CSS para botão de remoção discreto (ghost icon)
    QSS_BOTAO_REMOVER_DISCRETO: str = """
        QPushButton {
            border: none;
            background-color: transparent;
            padding: 4px;
            border-radius: 4px;
        }
        QPushButton:hover {
            background-color: #fee2e2;
        }
    """

    # Estilo CSS para container emoldurado de coleções repetidas
    QSS_CONTAINER_REPEATED_INTEGRADO: str = """
        QFrame#ContainerRepeatedIntegrado {
            border: 1px solid #d0d7de;
            border-radius: 6px;
            background-color: #ffffff;
        }
    """

    # Estilo CSS para o botão de adicionar no rodapé de coleções repetidas
    QSS_BOTAO_RODAPE_ADICIONAR: str = """
        QPushButton {
            background-color: #f6f8fa;
            color: #2b579a;
            border: 1px solid #d0d7de;
            border-radius: 4px;
            padding: 6px 16px;
            font-weight: bold;
            font-size: 9pt;
        }
        QPushButton:hover {
            background-color: #eef3f9;
            border-color: #2b579a;
            color: #1a3b68;
        }
    """

    # Estilo CSS para a barra lateral
    QSS_BARRA_LATERAL: str = """
        QToolBar {
            background-color: #f8f9fa;
            border-right: 1px solid #dee2e6;
            spacing: 0px;
            padding: 0px;
        }
        QToolButton, QToolButton:hover, QToolButton:checked {
            font-family: "Segoe UI", "MS Shell Dlg 2", "Tahoma", "Arial";
            font-size: 8pt;
            font-weight: 600;
            color: #495057;
            border: none;
            margin: 6px 6px 0px 6px;
            padding: 4px 2px 2px 2px;
        }
        QToolButton:hover {
            background-color: #e9ecef;
            border-radius: 6px;
        }
        QToolButton:checked {
            background-color: #dee2e6;
            color: #2b579a;
            border-radius: 6px;
        }
    """

    # Estilo CSS para QToolTip prevenindo o bug de tooltip preto no Windows
    QSS_TOOLTIP: str = """
        QToolTip {
            color: #212529;
            background-color: #ffffff;
            border: 1px solid #ced4da;
            border-radius: 4px;
            padding: 4px 6px;
            font-size: 11px;
            font-family: "Segoe UI", "MS Shell Dlg 2", sans-serif;
        }
    """

    # Estilo CSS para campos de entrada prevenindo preenchimento escuro no Linux
    QSS_CAMPOS_ENTRADA: str = """
        QLineEdit, QTextEdit, QPlainTextEdit {
            background-color: #ffffff;
            color: #212529;
            selection-background-color: #80bdff;
            selection-color: #212529;
        }
        QLineEdit:disabled, QTextEdit:disabled, QPlainTextEdit:disabled {
            background-color: #e9ecef;
            color: #6c757d;
        }
    """

    @classmethod
    def obter(cls, nome: str, cor: str | None = None, cor_ativa: str | None = None) -> QIcon:
        """
        Retorna um QIcon estilizado para a ação solicitada.

        Args:
            nome: O identificador da ação (ex: 'salvar', 'mapas').
            cor: Cor hexadecimal opcional. Se omitida, usa COR_NORMAL.
            cor_ativa: Cor hexadecimal para o estado hover/active. Se omitida, usa COR_DESTAQUE.
        """
        identificador = cls.MAPA.get(nome)
        if not identificador:
            return QIcon()

        cor_final = cor or cls.COR_NORMAL
        cor_ativa_final = cor_ativa or cls.COR_DESTAQUE

        res = qta.icon(
            identificador,
            color=cor_final,
            color_active=cor_ativa_final,
            color_selected=cor_ativa_final,
            color_disabled=cls.COR_DESABILITADO,
        )
        return res if isinstance(res, QIcon) else QIcon(res)

    @classmethod
    def obter_destaque(cls, nome: str) -> QIcon:
        """Retorna um QIcon com a cor de destaque do sistema."""
        return cls.obter(nome, cor=cls.COR_DESTAQUE)

    @classmethod
    def obter_lixeira(cls, cor: str | None = None) -> QIcon:
        """Retorna o ícone de lixeira em vermelho para indicar ação de remoção clara."""
        cor_final = cor or cls.COR_ERRO
        return cls.obter("lixeira", cor=cor_final, cor_ativa=cls.COR_ERRO)

    @classmethod
    def obter_celular(cls, conectado: bool = False) -> QIcon:
        """
        Retorna o ícone de celular com um indicador de status (círculo) sobreposto.
        """
        cor_status = cls.COR_SUCESSO if conectado else cls.COR_ERRO

        # Usando formato de argumentos posicionais para os ícones e a lista 'options' para o estilo de cada camada
        res = qta.icon(
            "fa5s.mobile-alt",
            "fa5s.circle",
            options=[
                {"color": cls.COR_NORMAL, "color_active": cls.COR_DESTAQUE},
                {
                    "color": cor_status,
                    "scale_factor": 0.4,
                    "offset": (0.25, 0.25),
                    "color_active": cls.COR_DESTAQUE,
                },
            ],
        )
        return res if isinstance(res, QIcon) else QIcon(res)


def configurar_tema_claro_aplicacao(app: Any | None = None) -> None:
    """
    Configura a aplicação Qt para operar estritamente sob o esquema de cores claro (Light Mode).
    Previne que o modo escuro do sistema operacional corrompa o contraste da interface gráfica
    e garante que o QToolTip renderize com cores claras e legíveis.
    """
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QApplication

    instancia = app if app is not None else QApplication.instance()
    if not isinstance(instancia, QApplication):
        return

    if hasattr(instancia, "styleHints") and hasattr(instancia.styleHints(), "setColorScheme"):
        instancia.styleHints().setColorScheme(Qt.ColorScheme.Light)

    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.WindowText, QColor("#212529"))
    pal.setColor(QPalette.ColorRole.Base, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor("#f8f9fa"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#212529"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#6c757d"))
    pal.setColor(QPalette.ColorRole.Button, QColor("#f8f9fa"))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor("#212529"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#ffffff"))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor("#212529"))
    pal.setColor(QPalette.ColorRole.Highlight, QColor("#2b579a"))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    cor_desabilitado = QColor(Icones.COR_DESABILITADO)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, cor_desabilitado)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, cor_desabilitado)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, cor_desabilitado)
    instancia.setPalette(pal)

    folha_atual = instancia.styleSheet() or ""
    trechos_novos = []
    if "QToolTip" not in folha_atual:
        trechos_novos.append(Icones.QSS_TOOLTIP)
    if "QLineEdit" not in folha_atual:
        trechos_novos.append(Icones.QSS_CAMPOS_ENTRADA)

    if trechos_novos:
        nova_folha = (folha_atual + "\n" + "\n".join(trechos_novos)).strip()
        instancia.setStyleSheet(nova_folha)
