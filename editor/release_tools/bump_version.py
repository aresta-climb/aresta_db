# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import argparse
import datetime
import re
import sys
from pathlib import Path


class SemVerError(Exception):
    pass


def validar_semver(versao: str) -> None:
    semver_pattern = re.compile(
        r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
        r"(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
        r"(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$"
    )
    if not semver_pattern.match(versao):
        raise SemVerError(f"A versão {versao} não segue o formato SemVer válido.")


def compare_semver(v1: str, v2: str) -> int:
    """Compara duas versões SemVer ou PEP 440 (ex.: ``0.6.10.dev0``, ``0.6.10rc1``)."""

    def parse(v: str) -> tuple[int, int, int, str | None] | None:
        m = re.match(
            r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
            r"(?:(?:-|\.)([a-zA-Z0-9.-]+)|((?:a|b|rc|dev)\d+))?"
            r"(?:\+[0-9a-zA-Z.-]+)?$",
            v,
        )
        if not m:
            return None
        pre = m.group(4) or m.group(5)
        return int(m.group(1)), int(m.group(2)), int(m.group(3)), pre

    p1 = parse(v1)
    p2 = parse(v2)

    if p1 is None or p2 is None:
        return 0

    if p1[:3] != p2[:3]:
        return 1 if p1[:3] > p2[:3] else -1

    pre1, pre2 = p1[3], p2[3]
    if pre1 == pre2:
        return 0
    if pre1 is None:
        return 1
    if pre2 is None:
        return -1

    parts1, parts2 = pre1.split("."), pre2.split(".")
    for p_a, p_b in zip(parts1, parts2):
        if p_a == p_b:
            continue
        if p_a.isdigit() and p_b.isdigit():
            return 1 if int(p_a) > int(p_b) else -1
        return 1 if p_a > p_b else -1
    return 1 if len(parts1) > len(parts2) else -1


def bump_version_file(caminho_arquivo: str | Path, nova_versao: str) -> None:
    validar_semver(nova_versao)
    caminho = Path(caminho_arquivo)

    with open(caminho, encoding="utf-8") as f:
        conteudo = f.read()

    if caminho.suffix.lower() == ".toml" or caminho.name.lower() == "pyproject.toml":
        padrao = re.compile(r'^(version\s*=\s*)"(.*)"', re.MULTILINE)
        if not padrao.search(conteudo):
            raise ValueError(f'Padrão version = ".*" não encontrado no arquivo {caminho_arquivo}')
    else:
        padrao = re.compile(r'^(VERSION(?:\s*:\s*[^=\r\n]+)?\s*=\s*)"(.*)"', re.MULTILINE)
        if not padrao.search(conteudo):
            raise ValueError(f'Padrão VERSION = ".*" não encontrado no arquivo {caminho_arquivo}')

    match_atual = padrao.search(conteudo)
    if not match_atual:
        raise ValueError(f"Versão não encontrada no arquivo {caminho_arquivo}")
    prefixo = match_atual.group(1)
    versao_atual = match_atual.group(2)
    if compare_semver(nova_versao, versao_atual) <= 0:
        raise SemVerError(
            f"A nova versão ({nova_versao}) deve ser estritamente maior que a atual ({versao_atual})."
        )

    substituto = f'{prefixo}"{nova_versao}"'
    novo_conteudo = padrao.sub(substituto, conteudo)

    with open(caminho, "w", encoding="utf-8") as f:
        f.write(novo_conteudo)

    print(f"Versão atualizada de {versao_atual} para {nova_versao} no arquivo {caminho_arquivo}")


def bump_version_lockfile(
    caminho_lock: str | Path, nova_versao: str, nome_pacote: str = "aresta-db"
) -> None:
    """Atualiza a versão do pacote especificado no lockfile (uv.lock)."""
    validar_semver(nova_versao)
    caminho = Path(caminho_lock)

    with open(caminho, encoding="utf-8") as f:
        conteudo = f.read()

    padrao = re.compile(
        rf'(\[\[package\]\]\s*\n(?:[^\n]*\n)*?\s*name\s*=\s*"{re.escape(nome_pacote)}"\s*\n(?:[^\n]*\n)*?\s*version\s*=\s*)"([^"]+)"',
        re.MULTILINE,
    )
    match_atual = padrao.search(conteudo)
    if not match_atual:
        padrao_alt = re.compile(
            rf'(\[\[package\]\]\s*\n(?:[^\n]*\n)*?\s*version\s*=\s*)"([^"]+)"(\s*\n(?:[^\n]*\n)*?\s*name\s*=\s*"{re.escape(nome_pacote)}")',
            re.MULTILINE,
        )
        match_alt = padrao_alt.search(conteudo)
        if not match_alt:
            raise ValueError(f"Pacote '{nome_pacote}' não encontrado no lockfile {caminho_lock}")
        prefixo = match_alt.group(1)
        versao_atual = match_alt.group(2)
        sufixo = match_alt.group(3)
        if compare_semver(nova_versao, versao_atual) <= 0:
            raise SemVerError(
                f"A nova versão ({nova_versao}) deve ser estritamente maior que a atual ({versao_atual})."
            )
        novo_conteudo = padrao_alt.sub(rf'{prefixo}"{nova_versao}"{sufixo}', conteudo, count=1)
    else:
        prefixo = match_atual.group(1)
        versao_atual = match_atual.group(2)
        if compare_semver(nova_versao, versao_atual) <= 0:
            raise SemVerError(
                f"A nova versão ({nova_versao}) deve ser estritamente maior que a atual ({versao_atual})."
            )
        novo_conteudo = padrao.sub(rf'{prefixo}"{nova_versao}"', conteudo, count=1)

    with open(caminho, "w", encoding="utf-8") as f:
        f.write(novo_conteudo)

    print(
        f"Versão de '{nome_pacote}' atualizada de {versao_atual} para {nova_versao} no lockfile {caminho_lock}"
    )


def bump_version_metainfo(
    caminho_metainfo: str | Path,
    nova_versao: str,
    data: str | None = None,
    descricao_release: str | None = None,
) -> bool:
    """
    Atualiza o arquivo metainfo AppStream (.metainfo.xml) com a nova versão de release.
    Versões de pré-lançamento ou desenvolvimento (contendo sufixo '-dev') são ignoradas,
    pois o AppStream aceita apenas releases estáveis para usuários finais.
    Retorna True se o arquivo foi modificado, False caso contrário.
    """
    validar_semver(nova_versao)
    if "-dev" in nova_versao:
        return False

    caminho = Path(caminho_metainfo)
    if not caminho.exists():
        return False

    conteudo = caminho.read_text(encoding="utf-8")

    # Se a versão já estiver listada em releases, não duplica
    if f'version="{nova_versao}"' in conteudo:
        return False

    data_lancamento = data or datetime.date.today().isoformat()
    texto_desc = descricao_release or "Atualizações de estabilidade e melhorias de empacotamento."

    bloco_nova_release = (
        f'    <release version="{nova_versao}" date="{data_lancamento}">\n'
        f"      <description>\n"
        f"        <p>{texto_desc}</p>\n"
        f"      </description>\n"
        f"    </release>\n"
    )

    # Injeta no topo do bloco <releases>
    padrao_releases = re.compile(r"(\s*<releases>\s*\n)", re.MULTILINE)
    if padrao_releases.search(conteudo):
        novo_conteudo = padrao_releases.sub(rf"\1{bloco_nova_release}", conteudo, count=1)
    else:
        bloco_completo = f"  <releases>\n{bloco_nova_release}  </releases>\n"
        novo_conteudo = conteudo.replace("</component>", f"{bloco_completo}</component>")

    caminho.write_text(novo_conteudo, encoding="utf-8")
    print(f"Versão {nova_versao} injetada no metainfo AppStream: {caminho}")
    return True


def sincronizar_versoes(
    nova_versao: str,
    raiz: str | Path | None = None,
    descricao_release: str | None = None,
) -> list[Path]:
    """Atualiza e sincroniza a versão em editor/core/version.py, pyproject.toml, uv.lock e metainfo.xml."""
    validar_semver(nova_versao)
    dir_raiz = Path(raiz) if raiz else Path(__file__).resolve().parent.parent.parent
    caminho_version_py = dir_raiz / "editor" / "core" / "version.py"
    caminho_pyproject = dir_raiz / "pyproject.toml"
    caminho_uv_lock = dir_raiz / "uv.lock"
    caminho_metainfo = dir_raiz / "editor" / "flatpak" / "com.arestaclimb.Editor.metainfo.xml"

    atualizados: list[Path] = []
    if caminho_version_py.exists():
        bump_version_file(caminho_version_py, nova_versao)
        atualizados.append(caminho_version_py)

    if caminho_pyproject.exists():
        bump_version_file(caminho_pyproject, nova_versao)
        atualizados.append(caminho_pyproject)

    if caminho_uv_lock.exists():
        bump_version_lockfile(caminho_uv_lock, nova_versao)
        atualizados.append(caminho_uv_lock)

    if caminho_metainfo.exists():
        if bump_version_metainfo(
            caminho_metainfo, nova_versao, descricao_release=descricao_release
        ):
            atualizados.append(caminho_metainfo)

    return atualizados


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Atualiza e sincroniza a versão do Editor Aresta (version.py, pyproject.toml, uv.lock e metainfo.xml)."
    )
    parser.add_argument("argumentos", nargs="+", help="[caminho_arquivo] <nova_versao>")
    parser.add_argument(
        "--descricao",
        "-d",
        help="Descrição das mudanças da versão para o metainfo.xml",
        default=None,
    )

    args = parser.parse_args(argumentos)

    try:
        if len(args.argumentos) == 1:
            nova_versao = args.argumentos[0]
            if args.descricao:
                sincronizar_versoes(nova_versao, descricao_release=args.descricao)
            else:
                sincronizar_versoes(nova_versao)
        elif len(args.argumentos) == 2:
            arquivo_alvo = Path(args.argumentos[0])
            nova_versao = args.argumentos[1]
            bump_version_file(arquivo_alvo, nova_versao)

            # Auto-sincronização de arquivos conhecidos do repositório
            if arquivo_alvo.name == "version.py":
                dir_raiz = arquivo_alvo.resolve().parent.parent.parent
            elif arquivo_alvo.name in ("pyproject.toml", "uv.lock"):
                dir_raiz = arquivo_alvo.resolve().parent
            else:
                dir_raiz = Path(__file__).resolve().parent.parent.parent

            caminho_metainfo = (
                dir_raiz / "editor" / "flatpak" / "com.arestaclimb.Editor.metainfo.xml"
            )
            caminho_toml = dir_raiz / "pyproject.toml"
            caminho_lock = dir_raiz / "uv.lock"
            caminho_py = dir_raiz / "editor" / "core" / "version.py"

            if arquivo_alvo.resolve() == caminho_py.resolve():
                if caminho_toml.exists():
                    bump_version_file(caminho_toml, nova_versao)
                if caminho_lock.exists():
                    bump_version_lockfile(caminho_lock, nova_versao)
                if caminho_metainfo.exists():
                    bump_version_metainfo(
                        caminho_metainfo, nova_versao, descricao_release=args.descricao
                    )
            elif arquivo_alvo.resolve() == caminho_toml.resolve():
                if caminho_py.exists():
                    bump_version_file(caminho_py, nova_versao)
                if caminho_lock.exists():
                    bump_version_lockfile(caminho_lock, nova_versao)
                if caminho_metainfo.exists():
                    bump_version_metainfo(
                        caminho_metainfo, nova_versao, descricao_release=args.descricao
                    )
            elif arquivo_alvo.resolve() == caminho_lock.resolve():
                if caminho_py.exists():
                    bump_version_file(caminho_py, nova_versao)
                if caminho_toml.exists():
                    bump_version_file(caminho_toml, nova_versao)
                if caminho_metainfo.exists():
                    bump_version_metainfo(
                        caminho_metainfo, nova_versao, descricao_release=args.descricao
                    )
        else:
            parser.print_help()
            return 1
        return 0
    except Exception as e:
        print(f"Erro: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
