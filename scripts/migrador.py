# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import importlib.util
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import scripts.markdown_frontmatter_lib as markdown_frontmatter_lib
from editor.core.serializacao_util import (
    carregar_yaml,
    escrever_texto_se_modificado,
    serializar_yaml,
)

EXPRESSAO_MIGRACAO = re.compile(r"^(\d{4})_.*(?:\.py|\.pyc)$")


class ErroSchemaIncompativel(RuntimeError):
    """Exceção lançada quando um croqui declara `ultima_migracao` superior à suportada pelo Editor."""

    def __init__(self, versao_croqui: int, versao_suportada: int) -> None:
        self.versao_croqui: int = versao_croqui
        self.versao_suportada: int = versao_suportada
        super().__init__(
            f"Este croqui utiliza um formato de dados mais recente (migração {versao_croqui}), "
            f"mas esta versão do Aresta Editor suporta até a migração {versao_suportada}. "
            "Atualize o Aresta Editor para abrir ou importar este croqui com segurança."
        )


def _obter_caminho_padrao_migracoes() -> Path:
    """Retorna o caminho padrão de migracoes relativo à raiz do repositório."""
    return Path(__file__).resolve().parent.parent / "migracoes"


def obter_caminho_migracoes(
    *,
    caminho_padrao: Path | None = None,
    frozen: bool | None = None,
    plataforma: str | None = None,
    executavel: str | Path | None = None,
    meipass: str | Path | None = None,
) -> Path:
    """
    Retorna o diretório de migrações embutido no executável (quando `sys.frozen` está ativo)
    ou o diretório `migracoes/` do código-fonte em desenvolvimento.
    Nunca consulta `base_repo/migracoes/` como fallback.
    """
    esta_congelado = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    if esta_congelado:
        plat = sys.platform if plataforma is None else plataforma
        exec_atual = sys.executable if executavel is None else str(executavel)
        if plat == "darwin" and exec_atual:
            caminho_resources = Path(exec_atual).parent.parent / "Resources" / "migracoes"
            if caminho_resources.is_dir():
                return caminho_resources

        meipass_atual = getattr(sys, "_MEIPASS", None) if meipass is None else meipass
        if meipass_atual:
            meipass_migracoes = Path(meipass_atual) / "migracoes"
            if meipass_migracoes.is_dir():
                return meipass_migracoes

        raise FileNotFoundError(
            "Diretório embutido de migrações não encontrado no pacote do Aresta Editor."
        )

    return caminho_padrao if caminho_padrao is not None else _obter_caminho_padrao_migracoes()


def _normalizar_versao_migracao(valor: Any, origem: str = "croqui.yaml") -> int:
    """Valida e normaliza `ultima_migracao` para inteiro não negativo, rejeitando booleanos e textos inválidos."""
    if valor is None:
        return 0
    if isinstance(valor, bool):
        raise ValueError(f"Valor booleano inválido para 'ultima_migracao' em {origem}: {valor!r}")
    if isinstance(valor, int):
        inteiro = valor
    elif isinstance(valor, str):
        texto = valor.strip()
        try:
            inteiro = int(texto)
        except ValueError as exc:
            raise ValueError(
                f"Valor inválido para 'ultima_migracao' em {origem}: {valor!r}"
            ) from exc
    else:
        raise ValueError(
            f"Tipo inválido para 'ultima_migracao' em {origem}: {type(valor).__name__}"
        )
    if inteiro < 0:
        raise ValueError(f"Valor negativo inválido para 'ultima_migracao' em {origem}: {valor!r}")
    return inteiro


def obter_versao_migracao_bytes_yaml(conteudo_yaml: str, origem: str = "croqui.yaml") -> int:
    """Extrai e valida `ultima_migracao` a partir do texto YAML de um `croqui.yaml`."""
    dados = carregar_yaml(conteudo_yaml) or {}
    if not isinstance(dados, dict):
        raise ValueError(f"Conteúdo inválido em {origem}: esperado mapeamento YAML.")
    return _normalizar_versao_migracao(dados.get("ultima_migracao", 0), origem=origem)


def obter_versao_migracao_croqui(caminho_croqui: Path) -> int:
    """Lê `ultima_migracao` de `<caminho_croqui>/croqui.yaml` (retornando `0` se ausente)."""
    caminho_yaml = caminho_croqui / "croqui.yaml"
    if not caminho_yaml.is_file():
        return 0
    return obter_versao_migracao_bytes_yaml(
        caminho_yaml.read_text(encoding="utf-8"),
        origem=str(caminho_yaml),
    )


def obter_versao_migracao_nomes(nomes: Iterable[str]) -> int:
    """Calcula a maior versão de migração a partir de uma sequência de nomes de arquivo."""
    max_versao = 0
    for nome in nomes:
        if nome.endswith(("_test.py", "_test.pyc")):
            continue
        match = EXPRESSAO_MIGRACAO.match(nome)
        if match:
            versao_migracao = int(match.group(1))
            if versao_migracao > max_versao:
                max_versao = versao_migracao
    return max_versao


def obter_versao_migracao_diretorio(diretorio_migracoes: Path) -> int:
    """Inspeciona a maior versão de migração em um diretório arbitrário sem executar scripts."""
    if not diretorio_migracoes.is_dir():
        return 0
    return obter_versao_migracao_nomes(
        item.name for item in diretorio_migracoes.iterdir() if item.is_file()
    )


def aplicar_migracoes(
    caminho_croqui: Path,
    *,
    diretorio_migracoes: Path | None = None,
) -> bool:
    """
    Identifica, ordena e executa de forma sequencial todas as migrações
    pendentes no diretório de croqui especificado.
    Retorna True se ao menos uma migração foi executada, False caso contrário.
    """
    caminho_yaml = caminho_croqui / "croqui.yaml"
    if not caminho_yaml.exists():
        return False

    ultima_migracao = obter_versao_migracao_croqui(caminho_croqui)

    caminho_migracoes = (
        diretorio_migracoes if diretorio_migracoes is not None else obter_caminho_migracoes()
    )

    # Garante compatibilidade caso alguma migração tente importar scripts.finalizar_mapas
    if sys.modules.get("scripts.finalizar_mapas") is None:
        sys.modules["scripts.finalizar_mapas"] = markdown_frontmatter_lib

    migracoes_por_versao: dict[int, Path] = {}
    if caminho_migracoes.exists():
        for item in sorted(caminho_migracoes.iterdir()):
            if (
                item.is_file()
                and item.suffix in (".py", ".pyc")
                and not item.name.endswith(("_test.py", "_test.pyc"))
            ):
                match = EXPRESSAO_MIGRACAO.match(item.name)
                if match:
                    versao_migracao = int(match.group(1))
                    if versao_migracao > ultima_migracao:
                        if versao_migracao not in migracoes_por_versao or item.suffix == ".py":
                            migracoes_por_versao[versao_migracao] = item

    if not migracoes_por_versao:
        return False

    migracoes_disponiveis = sorted(migracoes_por_versao.items(), key=lambda x: x[0])

    for versao, caminho_script in migracoes_disponiveis:
        print(f"[{caminho_croqui.name}] Aplicando migração {caminho_script.name}...")

        try:
            spec = importlib.util.spec_from_file_location("migracao_modulo", str(caminho_script))
            assert spec and spec.loader
            modulo = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(modulo)

            if hasattr(modulo, "migrar"):
                modulo.migrar(caminho_croqui)

            dados_croqui = carregar_yaml(caminho_yaml.read_text(encoding="utf-8")) or {}
            dados_croqui["ultima_migracao"] = versao

            escrever_texto_se_modificado(
                caminho_yaml,
                serializar_yaml(dados_croqui, incluir_cabecalho_spdx=True),
            )

        except Exception as e:
            print(f"Erro ao aplicar migração {caminho_script.name}: {e}")
            raise

    return True


def obter_ultima_versao_migracao(
    *,
    diretorio_migracoes: Path | None = None,
) -> int:
    """
    Retorna o número da versão mais alta de migração disponível na pasta migracoes.
    """
    caminho_migracoes = (
        diretorio_migracoes if diretorio_migracoes is not None else obter_caminho_migracoes()
    )
    return obter_versao_migracao_diretorio(caminho_migracoes)
