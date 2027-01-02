# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Biblioteca pura e CLI para validação, preenchimento SRTM e compilação determinística
do catálogo de picos públicos parceiros (`parceiros/*.yaml` -> `picos_parceiros.binarypb`).

Implementa os contratos da PMA-0068:
- Schema YAML estrito sob licença ODbL 1.0 e bloqueio absoluto de `residencia_camera`;
- Identificação universal por NanoID 14c Base62 validado via `scripts.gerenciar_uids_lib`;
- Unicidade global de UIDs entre `database/` e `parceiros/` e distância mínima `>= 200 m`
  (Haversine) contra croquis publicados em `database/` (convertendo coordenadas E7);
- Restrição territorial da licença Google DeepMind WeatherNext 3 (`JP`, `KR`, `ID`, `CU`,
  `IR`, `KP`, `SY`, `RU`, `BY`), coerência da envoltória do Brasil e caixas interiores;
- Validação e preenchimento de `altitude_m` usando AWS Terrarium SRTM (`z=14`) com cache
  de tiles e suporte a filtro incremental contra a branch base em Pull Requests.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import logging
import math
import re
import subprocess
import sys
from collections import OrderedDict, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeGuard

RAIZ_REPOSITORIO = Path(__file__).resolve().parent.parent
sys.path[:] = list(dict.fromkeys([*sys.path, str(RAIZ_REPOSITORIO)]))

from aresta_api.proto.generated import croqui_pb2, picos_parceiros_pb2
from editor.core.coordenadas import e7_para_graus, graus_para_e7
from editor.core.serializacao_util import (
    ErroSerializacaoYaml,
    carregar_yaml,
    escrever_texto_se_modificado,
    serializar_yaml,
)
from geoespacial.cliente_terrarium import (
    ClienteTerrarium,
    GradeElevacaoTerrarium,
    coordenada_para_tile_xy,
)
from scripts.gerenciar_uids_lib import validar_uid
from scripts.markdown_frontmatter_lib import parse_md_com_frontmatter
from scripts.validador_cabecalhos import verificar_odbl_e_copyright_parceiros

logger = logging.getLogger(__name__)

CODIGO_SAIDA_RECUSA_VALIDACAO: int = 10
CODIGO_SAIDA_ERRO_INTERNO: int = 2
ARQUIVO_CATALOGO_PARCEIROS: str = "picos_parceiros.binarypb"

DISTANCIA_MINIMA_DATABASE_M: float = 200.0
TOLERANCIA_SRTM_PADRAO_M: float = 300.0
ALTITUDE_MINIMA_M: float = -500.0
ALTITUDE_MAXIMA_M: float = 9000.0
RAIO_TERRA_M: float = 6_371_000.0

PAISES_RESTRITOS_WN3: frozenset[str] = frozenset(
    {"JP", "KR", "ID", "CU", "IR", "KP", "SY", "RU", "BY"}
)

# Envoltória ampla cobrindo o território brasileiro continental e ilhas oceânicas (Noronha, Trindade)
_ENVOLTORIA_BRASIL: tuple[float, float, float, float] = (-34.5, 6.0, -74.5, -28.0)

# Caixas interiores conservadoras sem sobreposição com países vizinhos permitidos,
# impedindo burla trivial de coordenadas situadas no interior de países restritos.
_CAIXAS_INTERIORES_RESTRITAS: tuple[tuple[str, float, float, float, float], ...] = (
    ("JP", 34.5, 39.5, 135.0, 141.0),  # Honshu central/leste
    ("JP", 42.5, 44.5, 141.5, 144.8),  # Hokkaido interior
    ("JP", 31.5, 33.8, 130.2, 131.8),  # Kyushu interior
    ("KR", 35.0, 37.7, 126.6, 129.3),  # Coreia do Sul interior (ao sul da DMZ)
    ("KP", 38.6, 40.3, 125.4, 127.6),  # Coreia do Norte interior (longe de Ji'an/Dandong)
    ("ID", -8.7, -6.0, 105.5, 115.6),  # Java e Bali
    ("ID", -5.8, -1.5, 101.0, 105.5),  # Sumatra sul (longe de Singapura/Malásia)
    ("ID", -5.2, -0.5, 119.0, 122.0),  # Sulawesi central/sul
    ("CU", 21.5, 23.15, -84.0, -78.2),  # Cuba ocidental/central (longe das Bahamas/Cayman)
    ("IR", 28.5, 36.8, 50.0, 59.5),  # Irã interior (longe do Iraque/Kuwait/EAU)
    ("SY", 33.4, 36.3, 36.6, 39.8),  # Síria centro/leste (longe do Líbano/Jordânia/Iraque)
    ("SY", 33.3, 33.8, 36.2, 37.0),  # Região metropolitana de Damasco
    (
        "RU",
        53.5,
        65.0,
        35.0,
        56.0,
    ),  # Rússia Europeia central (longe de Ucrânia/Belarus/Cazaquistão)
    ("RU", 56.5, 70.0, 60.0, 145.0),  # Sibéria interior (ao norte do Cazaquistão/Mongólia/Mohe)
    ("BY", 52.2, 54.4, 25.8, 30.5),  # Belarus interior (longe de Vilnius/Polônia/Ucrânia)
)

MAX_TILES_CACHE_SRTM_PADRAO: int = 8

_CHAVES_RAIZ_PERMITIDAS: frozenset[str] = frozenset({"origem", "picos"})
_CHAVES_PICO_PERMITIDAS: frozenset[str] = frozenset(
    {
        "uid",
        "nome",
        "cidade",
        "estado",
        "pais_iso2",
        "latitude",
        "longitude",
        "altitude_m",
        "origem",
    }
)
_PADRAO_NOME_ARQUIVO = re.compile(r"^[a-z0-9][a-z0-9_-]*\.yaml$")
_PADRAO_SLUG_ORIGEM = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
_PADRAO_ISO2 = re.compile(r"^[A-Z]{2}$")
_TERMOS_PRIVADOS_PROIBIDOS: tuple[str, ...] = ("residencia_camera", "residencia-camera")


class ErroValidacaoPicosParceiros(ValueError):
    """Exceção tipada levantada para violações legítimas de dados ou contrato em `parceiros/`."""

    def __init__(self, erros: Sequence[str]) -> None:
        self.erros: tuple[str, ...] = tuple(erros)
        super().__init__(
            f"Foram encontradas {len(self.erros)} violação(ões) em picos parceiros:\n"
            + "\n".join(f"  - {e}" for e in self.erros)
        )


@dataclass(frozen=True)
class PicoParceiroValidado:
    """Representação validada e normalizada de um pico público parceiro."""

    uid: str
    nome: str
    cidade: str
    estado: str
    pais_iso2: str
    latitude: float
    longitude: float
    altitude_m: float
    origem: str
    arquivo_origem: str


@dataclass(frozen=True)
class ReferenciaCroquiDatabase:
    """Metadados espaciais e de publicação de um croqui existente em `database/`."""

    croqui_id: str
    uid: str
    nome: str
    publicar_croqui: bool
    latitude: float | None
    longitude: float | None


@dataclass(frozen=True)
class ReferenciasDatabase:
    """Índice consolidado de UIDs globais e coordenadas (em graus) de `database/`."""

    uids_globais: dict[str, str]
    croquis: tuple[ReferenciaCroquiDatabase, ...]


@dataclass(frozen=True)
class ResultadoValidacaoParceiros:
    """Resultado determinístico da validação completa de `parceiros/`."""

    picos: tuple[PicoParceiroValidado, ...]
    avisos: tuple[str, ...]


class AmostradorElevacaoTerrarium:
    """Adaptador com cache LRU limitado por tile `z=14` sobre `ClienteTerrarium`."""

    def __init__(
        self,
        cliente: ClienteTerrarium | None = None,
        *,
        max_tiles_cache: int = MAX_TILES_CACHE_SRTM_PADRAO,
    ) -> None:
        if max_tiles_cache < 1:
            raise ValueError(f"max_tiles_cache deve ser >= 1 (recebido: {max_tiles_cache}).")
        self.cliente = cliente if cliente is not None else ClienteTerrarium()
        self.max_tiles_cache = max_tiles_cache
        self._cache_tiles: OrderedDict[tuple[int, int, int], GradeElevacaoTerrarium] = OrderedDict()

    @property
    def tamanho_cache_tiles(self) -> int:
        """Retorna o número atual de tiles retidos no cache LRU em memória."""
        return len(self._cache_tiles)

    def amostrar_altitude_metros(self, latitude: float, longitude: float) -> float:
        """Retorna a cota SRTM em metros para `(latitude, longitude)` com cache LRU limitado."""
        zoom = self.cliente.zoom
        tx, ty = coordenada_para_tile_xy(latitude, longitude, zoom)
        chave = (zoom, tx, ty)
        grade = self._cache_tiles.get(chave)
        if grade is not None:
            self._cache_tiles.move_to_end(chave)
            return float(grade.amostrar_cota_metros(latitude, longitude))

        lat_e7 = graus_para_e7(latitude)
        lon_e7 = graus_para_e7(longitude)
        envelope = croqui_pb2.CaixaGeografica(
            min_latitude_e7=lat_e7,
            max_latitude_e7=lat_e7,
            min_longitude_e7=lon_e7,
            max_longitude_e7=lon_e7,
        )
        grade = self.cliente.baixar_grade_elevacao(envelope)
        self._cache_tiles[chave] = grade
        while len(self._cache_tiles) > self.max_tiles_cache:
            self._cache_tiles.popitem(last=False)
        return float(grade.amostrar_cota_metros(latitude, longitude))


def calcular_distancia_haversine_m(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
) -> float:
    """Calcula a distância geodésica aproximada em metros entre dois pares `(lat, lon)` em graus."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * RAIO_TERRA_M * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def verificar_restricao_territorial_wn3(
    pais_iso2: str,
    latitude: float,
    longitude: float,
) -> str | None:
    """Valida código ISO2, bloqueio WeatherNext 3, envoltória do Brasil e caixas restritas."""
    codigo = pais_iso2.strip().upper()
    if not _PADRAO_ISO2.match(codigo):
        return f"pais_iso2 '{pais_iso2}' inválido: esperado código ISO 3166-1 alpha-2 (2 letras)."
    if codigo in PAISES_RESTRITOS_WN3:
        return (
            f"País '{codigo}' restrito pela licença do Google DeepMind WeatherNext 3 "
            "(cadastro proibido em parceiros/)."
        )
    if codigo == "BR":
        lat_min, lat_max, lon_min, lon_max = _ENVOLTORIA_BRASIL
        if not (lat_min <= latitude <= lat_max and lon_min <= longitude <= lon_max):
            return (
                f"Coordenada ({latitude:.5f}, {longitude:.5f}) fora da envoltória territorial "
                f"esperada para pais_iso2='BR'."
            )
    for iso_restrito, lat_min, lat_max, lon_min, lon_max in _CAIXAS_INTERIORES_RESTRITAS:
        if lat_min <= latitude <= lat_max and lon_min <= longitude <= lon_max:
            return (
                f"Coordenada ({latitude:.5f}, {longitude:.5f}) recai em território restrito "
                f"({iso_restrito}) pela licença do WeatherNext 3."
            )
    return None


def _contem_termo_privado(texto: str) -> bool:
    normalizado = texto.casefold()
    return any(termo in normalizado for termo in _TERMOS_PRIVADOS_PROIBIDOS)


def _eh_numero_finito(valor: Any) -> TypeGuard[int | float]:
    return (
        isinstance(valor, (int, float))
        and not isinstance(valor, bool)
        and math.isfinite(float(valor))
    )


def _extrair_uids_recursivo(
    obj: dict[str, Any] | list[Any], origem: str, destino: dict[str, str]
) -> None:
    """Coleta recursivamente todos os campos `uid` válidos em dicionários/listas de um croqui."""
    if isinstance(obj, dict):
        uid = obj.get("uid")
        if isinstance(uid, str) and validar_uid(uid):
            destino.setdefault(uid, origem)
        for valor in obj.values():
            if isinstance(valor, (dict, list)):
                _extrair_uids_recursivo(valor, origem, destino)
        return
    for item in obj:
        if isinstance(item, (dict, list)):
            _extrair_uids_recursivo(item, origem, destino)


def _extrair_coordenada_croqui_e7(
    dados_croqui: dict[str, Any],
) -> tuple[float | None, float | None]:
    """Converte `localizacao.{latitude, longitude}` de inteiros E7 de `croqui.yaml` para graus."""
    loc = dados_croqui.get("localizacao")
    if not isinstance(loc, dict):
        return None, None
    lat_raw = loc.get("latitude")
    lon_raw = loc.get("longitude")
    if (
        isinstance(lat_raw, int)
        and not isinstance(lat_raw, bool)
        and isinstance(lon_raw, int)
        and not isinstance(lon_raw, bool)
    ):
        return e7_para_graus(lat_raw), e7_para_graus(lon_raw)
    return None, None


def _coletar_metadados_pasta_croqui(
    pasta_croqui: Path,
    uids_globais: dict[str, str],
) -> ReferenciaCroquiDatabase | None:
    """Extrai UIDs (raiz + subentidades) e coordenada E7 convertida de uma pasta de croqui."""
    caminho_yaml = pasta_croqui / "croqui.yaml"
    if not caminho_yaml.is_file():
        return None

    dados = carregar_yaml(caminho_yaml.read_text(encoding="utf-8"))
    if not isinstance(dados, dict):
        return None

    origem_yaml = f"database/{pasta_croqui.name}/croqui.yaml"
    _extrair_uids_recursivo(dados, origem_yaml, uids_globais)

    mapa_nav = dados.get("mapa_navegacao")
    if isinstance(mapa_nav, dict) and isinstance(mapa_nav.get("caminho"), str):
        caminho_nav = pasta_croqui / mapa_nav["caminho"].strip()
        if caminho_nav.is_file():
            dados_nav = carregar_yaml(caminho_nav.read_text(encoding="utf-8"))
            if isinstance(dados_nav, (dict, list)):
                _extrair_uids_recursivo(
                    dados_nav,
                    f"database/{pasta_croqui.name}/{caminho_nav.name}",
                    uids_globais,
                )

    for caminho_md in sorted(pasta_croqui.glob("*.md")):
        fm, _corpo = parse_md_com_frontmatter(caminho_md, lancar_erro_yaml=False)
        if isinstance(fm, dict):
            _extrair_uids_recursivo(
                fm,
                f"database/{pasta_croqui.name}/{caminho_md.name}",
                uids_globais,
            )

    lat_graus, lon_graus = _extrair_coordenada_croqui_e7(dados)
    return ReferenciaCroquiDatabase(
        croqui_id=str(dados.get("id") or pasta_croqui.name),
        uid=str(dados.get("uid") or ""),
        nome=str(dados.get("nome") or pasta_croqui.name),
        publicar_croqui=bool(dados.get("publicar_croqui", False)),
        latitude=lat_graus,
        longitude=lon_graus,
    )


def carregar_referencias_database(pasta_database: Path) -> ReferenciasDatabase:
    """Carrega todos os UIDs globais e coordenadas E7 (em graus) de `database/`."""
    uids_globais: dict[str, str] = {}
    croquis: list[ReferenciaCroquiDatabase] = []
    if not pasta_database.is_dir():
        return ReferenciasDatabase(uids_globais=uids_globais, croquis=())

    for pasta in sorted(pasta_database.iterdir()):
        if not pasta.is_dir():
            continue
        ref = _coletar_metadados_pasta_croqui(pasta, uids_globais)
        if ref is not None:
            croquis.append(ref)

    return ReferenciasDatabase(uids_globais=uids_globais, croquis=tuple(croquis))


def _carregar_mapa_espacial_yaml_texto(conteudo: str) -> dict[str, tuple[float, float, float]]:
    """Extrai `{uid: (latitude, longitude, altitude_m)}` de um texto YAML de parceiros."""
    dados = carregar_yaml(conteudo)
    if not isinstance(dados, dict) or not isinstance(dados.get("picos"), list):
        return {}
    resultado: dict[str, tuple[float, float, float]] = {}
    for item in dados["picos"]:
        if not isinstance(item, dict):
            continue
        uid = item.get("uid")
        lat = item.get("latitude")
        lon = item.get("longitude")
        alt = item.get("altitude_m")
        if (
            isinstance(uid, str)
            and _eh_numero_finito(lat)
            and _eh_numero_finito(lon)
            and _eh_numero_finito(alt)
        ):
            resultado[uid] = (float(lat), float(lon), float(alt))
    return resultado


def identificar_uids_alterados_contra_base(
    pasta_parceiros: Path,
    base_ref: str,
    *,
    diretorio_repo: Path = RAIZ_REPOSITORIO,
) -> set[str]:
    """
    Identifica os UIDs em `pasta_parceiros` que são novos ou tiveram `latitude`, `longitude`
    ou `altitude_m` alterados em relação à revisão Git `base_ref`.

    Falha explicitamente (`RuntimeError`) se `base_ref` não existir no repositório Git.
    """
    verif = subprocess.run(
        ["git", "rev-parse", "--verify", f"{base_ref}^{{commit}}"],
        cwd=diretorio_repo,
        capture_output=True,
        text=True,
        check=False,
    )
    if verif.returncode != 0:
        raise RuntimeError(
            f"Referência Git base '{base_ref}' não encontrada em {diretorio_repo}: "
            f"{verif.stderr.strip()}"
        )

    mapa_base: dict[str, tuple[float, float, float]] = {}
    rel_parceiros = (
        pasta_parceiros.resolve().relative_to(diretorio_repo.resolve()).as_posix()
        if pasta_parceiros.resolve().is_relative_to(diretorio_repo.resolve())
        else "parceiros"
    )
    ls_tree = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", base_ref, "--", rel_parceiros],
        cwd=diretorio_repo,
        capture_output=True,
        text=True,
        check=True,
    )
    for caminho_git in sorted(ls_tree.stdout.splitlines()):
        if not caminho_git.endswith(".yaml"):
            continue
        blob = subprocess.run(
            ["git", "show", f"{base_ref}:{caminho_git}"],
            cwd=diretorio_repo,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        mapa_base.update(_carregar_mapa_espacial_yaml_texto(blob.stdout))

    alterados: set[str] = set()
    if not pasta_parceiros.is_dir():
        return alterados

    for arquivo in sorted(pasta_parceiros.glob("*.yaml")):
        mapa_atual = _carregar_mapa_espacial_yaml_texto(arquivo.read_text(encoding="utf-8"))
        for uid, coords_atuais in mapa_atual.items():
            if mapa_base.get(uid) != coords_atuais:
                alterados.add(uid)
    return alterados


def _validar_item_pico(
    item: Any,
    *,
    nome_arquivo: str,
    indice: int,
    origem_padrao: str,
    uids_parceiros_vistos: dict[str, str],
    refs_db: ReferenciasDatabase,
    erros: list[str],
    avisos: list[str],
) -> tuple[PicoParceiroValidado, str] | None:
    prefixo = f"[{nome_arquivo}#picos[{indice}]]"
    if not isinstance(item, dict):
        erros.append(f"{prefixo} Entrada deve ser um mapeamento YAML.")
        return None

    chaves_extras = sorted(set(item.keys()) - _CHAVES_PICO_PERMITIDAS)
    if chaves_extras:
        erros.append(
            f"{prefixo} Chaves fora do schema estrito não permitidas: {', '.join(chaves_extras)}."
        )

    erros_antes = len(erros)

    uid_raw = item.get("uid")
    uid = uid_raw if isinstance(uid_raw, str) else ""
    if not validar_uid(uid):
        erros.append(
            f"{prefixo} Campo 'uid' inválido ({uid_raw!r}): esperado NanoID de 14 caracteres Base62."
        )
    else:
        if uid in uids_parceiros_vistos:
            erros.append(
                f"{prefixo} UID '{uid}' duplicado (já declarado em {uids_parceiros_vistos[uid]})."
            )
        elif uid in refs_db.uids_globais:
            erros.append(
                f"{prefixo} UID '{uid}' já existe em '{refs_db.uids_globais[uid]}' — "
                "remova o registro redundante de parceiros/ e utilize diretamente o UID oficial."
            )
        else:
            uids_parceiros_vistos[uid] = nome_arquivo

    campos_texto: dict[str, str] = {}
    for campo in ("nome", "cidade", "estado"):
        val = item.get(campo)
        if not isinstance(val, str) or not val.strip():
            erros.append(f"{prefixo} Campo obrigatório '{campo}' ausente ou vazio.")
            campos_texto[campo] = ""
        else:
            campos_texto[campo] = val.strip()

    origem_raw = item.get("origem", origem_padrao)
    if not isinstance(origem_raw, str) or not _PADRAO_SLUG_ORIGEM.match(origem_raw.strip()):
        erros.append(
            f"{prefixo} Campo 'origem' inválido ({origem_raw!r}): esperado slug minúsculo [a-z0-9_-]."
        )
        origem = origem_padrao
    else:
        origem = origem_raw.strip()

    if _contem_termo_privado(origem) or _contem_termo_privado(campos_texto["nome"]):
        erros.append(
            f"{prefixo} Registro privado ('residencia_camera') é estritamente proibido em parceiros/."
        )

    pais_raw = item.get("pais_iso2")
    pais_iso2 = pais_raw.strip().upper() if isinstance(pais_raw, str) else ""

    lat_raw = item.get("latitude")
    lon_raw = item.get("longitude")
    alt_raw = item.get("altitude_m")

    lat_val: float | None = None
    lon_val: float | None = None
    alt_val: float | None = None

    if _eh_numero_finito(lat_raw) and (-90.0 <= float(lat_raw) <= 90.0):
        lat_val = float(lat_raw)
    else:
        erros.append(
            f"{prefixo} Campo 'latitude' inválido ({lat_raw!r}): esperado float [-90, 90]."
        )
    if _eh_numero_finito(lon_raw) and (-180.0 <= float(lon_raw) <= 180.0):
        lon_val = float(lon_raw)
    else:
        erros.append(
            f"{prefixo} Campo 'longitude' inválido ({lon_raw!r}): esperado float [-180, 180]."
        )
    if _eh_numero_finito(alt_raw) and (ALTITUDE_MINIMA_M <= float(alt_raw) <= ALTITUDE_MAXIMA_M):
        alt_val = float(alt_raw)
    else:
        erros.append(
            f"{prefixo} Campo 'altitude_m' inválido ({alt_raw!r}): "
            f"esperado número finito em [{ALTITUDE_MINIMA_M}, {ALTITUDE_MAXIMA_M}] m."
        )

    if not _PADRAO_ISO2.match(pais_iso2):
        erros.append(
            f"{prefixo} pais_iso2 '{pais_raw}' inválido: esperado código ISO 3166-1 alpha-2 (2 letras)."
        )
    elif pais_iso2 in PAISES_RESTRITOS_WN3:
        erros.append(
            f"{prefixo} País '{pais_iso2}' restrito pela licença do Google DeepMind WeatherNext 3 "
            "(cadastro proibido em parceiros/)."
        )

    if lat_val is not None and lon_val is not None:
        if _PADRAO_ISO2.match(pais_iso2) and pais_iso2 not in PAISES_RESTRITOS_WN3:
            erro_wn3 = verificar_restricao_territorial_wn3(pais_iso2, lat_val, lon_val)
            if erro_wn3 is not None:
                erros.append(f"{prefixo} {erro_wn3}")

        for croqui in refs_db.croquis:
            if croqui.latitude is None or croqui.longitude is None:
                continue
            dist_m = calcular_distancia_haversine_m(
                lat_val, lon_val, croqui.latitude, croqui.longitude
            )
            if dist_m < DISTANCIA_MINIMA_DATABASE_M:
                if croqui.publicar_croqui:
                    erros.append(
                        f"{prefixo} Pico '{uid}' está a {dist_m:.1f} m (< {int(DISTANCIA_MINIMA_DATABASE_M)} m) "
                        f"do croqui oficial publicado '{croqui.croqui_id}' (uid='{croqui.uid}'). "
                        "Utilize diretamente o croqui_uid oficial de v4/indice.binarypb."
                    )
                else:
                    avisos.append(
                        f"{prefixo} Pico '{uid}' está a {dist_m:.1f} m do rascunho não publicado "
                        f"'{croqui.nome}' ({croqui.croqui_id}, uid='{croqui.uid}')."
                    )

    if len(erros) > erros_antes or lat_val is None or lon_val is None or alt_val is None:
        return None

    return (
        PicoParceiroValidado(
            uid=uid,
            nome=campos_texto["nome"],
            cidade=campos_texto["cidade"],
            estado=campos_texto["estado"],
            pais_iso2=pais_iso2,
            latitude=lat_val,
            longitude=lon_val,
            altitude_m=alt_val,
            origem=origem,
            arquivo_origem=nome_arquivo,
        ),
        prefixo,
    )


def _validar_altitudes_srtm_agrupadas_por_tile(
    candidatos: Sequence[tuple[PicoParceiroValidado, str]],
    *,
    amostrador_elevacao: AmostradorElevacaoTerrarium,
    tolerancia_srtm_m: float,
    uids_para_srtm: set[str] | None,
    erros: list[str],
) -> None:
    """Agrupa picos por tile `(tx, ty)` antes de amostrar SRTM, limitando downloads e RAM."""
    zoom = amostrador_elevacao.cliente.zoom
    grupos_por_tile: dict[tuple[int, int], list[tuple[PicoParceiroValidado, str]]] = defaultdict(
        list
    )
    for pico, prefixo in candidatos:
        if uids_para_srtm is not None and pico.uid not in uids_para_srtm:
            continue
        tile_xy = coordenada_para_tile_xy(pico.latitude, pico.longitude, zoom)
        grupos_por_tile[tile_xy].append((pico, prefixo))

    for tile_xy in sorted(grupos_por_tile):
        for pico, prefixo in grupos_por_tile[tile_xy]:
            cota_srtm = amostrador_elevacao.amostrar_altitude_metros(pico.latitude, pico.longitude)
            diff_m = abs(pico.altitude_m - cota_srtm)
            if diff_m > tolerancia_srtm_m:
                erros.append(
                    f"{prefixo} Pico '{pico.uid}' com altitude_m={pico.altitude_m:.1f} m diverge "
                    f"{diff_m:.1f} m (> {tolerancia_srtm_m:.0f} m) da cota SRTM ({cota_srtm:.1f} m)."
                )


def validar_picos_parceiros(
    pasta_parceiros: Path,
    pasta_database: Path,
    *,
    amostrador_elevacao: AmostradorElevacaoTerrarium | None = None,
    tolerancia_srtm_m: float = TOLERANCIA_SRTM_PADRAO_M,
    uids_para_srtm: set[str] | None = None,
    validar_cabecalhos_spdx: bool = True,
) -> ResultadoValidacaoParceiros:
    """Valida todos os arquivos `*.yaml` em `pasta_parceiros` contra `pasta_database` e SRTM."""
    if not pasta_parceiros.is_dir():
        return ResultadoValidacaoParceiros(picos=(), avisos=())

    erros: list[str] = []
    avisos: list[str] = []
    arquivos_yaml: list[Path] = []
    for entrada in sorted(pasta_parceiros.iterdir()):
        if entrada.is_dir():
            erros.append(
                f"[{entrada.name}/] Subdiretórios não são permitidos em parceiros/; "
                "mantenha todos os arquivos '*.yaml' na raiz de parceiros/."
            )
        elif entrada.name == "README.md":
            continue
        elif entrada.suffix == ".yaml":
            arquivos_yaml.append(entrada)
        else:
            erros.append(
                f"[{entrada.name}] Arquivo inesperado em parceiros/: "
                "apenas 'README.md' e arquivos '*.yaml' são permitidos."
            )

    if not arquivos_yaml:
        if erros:
            raise ErroValidacaoPicosParceiros(erros)
        return ResultadoValidacaoParceiros(picos=(), avisos=())

    if validar_cabecalhos_spdx:
        erros.extend(
            verificar_odbl_e_copyright_parceiros(
                pasta_parceiros.resolve().parent,
                pasta_parceiros=pasta_parceiros,
            )
        )

    refs_db = carregar_referencias_database(pasta_database)
    uids_parceiros_vistos: dict[str, str] = {}
    picos_com_prefixo: list[tuple[PicoParceiroValidado, str]] = []

    for arquivo in arquivos_yaml:
        nome_arq = arquivo.name
        if not _PADRAO_NOME_ARQUIVO.match(nome_arq):
            erros.append(
                f"[{nome_arq}] Nome de arquivo inválido: esperado slug minúsculo [a-z0-9_-].yaml."
            )
        if _contem_termo_privado(nome_arq):
            erros.append(
                f"[{nome_arq}] Nome de arquivo contendo 'residencia_camera' é estritamente proibido."
            )

        try:
            dados = carregar_yaml(arquivo.read_text(encoding="utf-8"))
        except (ErroSerializacaoYaml, UnicodeDecodeError) as exc:
            erros.append(f"[{nome_arq}] Erro ao interpretar YAML: {exc}")
            continue

        if not isinstance(dados, dict):
            erros.append(f"[{nome_arq}] Raiz do YAML deve ser um mapeamento com chave 'picos'.")
            continue

        chaves_raiz_extras = sorted(set(dados.keys()) - _CHAVES_RAIZ_PERMITIDAS)
        if chaves_raiz_extras:
            erros.append(
                f"[{nome_arq}] Chaves raiz fora do schema estrito: {', '.join(chaves_raiz_extras)}."
            )

        origem_padrao_raw = dados.get("origem", arquivo.stem)
        if not isinstance(origem_padrao_raw, str) or not _PADRAO_SLUG_ORIGEM.match(
            origem_padrao_raw.strip()
        ):
            erros.append(
                f"[{nome_arq}] Campo raiz 'origem' inválido ({origem_padrao_raw!r}): "
                "esperado slug minúsculo [a-z0-9_-]."
            )
            origem_padrao = arquivo.stem.lower()
        else:
            origem_padrao = origem_padrao_raw.strip()
            if _contem_termo_privado(origem_padrao):
                erros.append(
                    f"[{nome_arq}] Origem privada ('residencia_camera') é estritamente proibida."
                )

        lista_picos = dados.get("picos")
        if not isinstance(lista_picos, list):
            erros.append(f"[{nome_arq}] Chave obrigatória 'picos' deve ser uma lista.")
            continue

        for idx, item in enumerate(lista_picos):
            validado = _validar_item_pico(
                item,
                nome_arquivo=nome_arq,
                indice=idx,
                origem_padrao=origem_padrao,
                uids_parceiros_vistos=uids_parceiros_vistos,
                refs_db=refs_db,
                erros=erros,
                avisos=avisos,
            )
            if validado is not None:
                picos_com_prefixo.append(validado)

    if amostrador_elevacao is not None and picos_com_prefixo:
        _validar_altitudes_srtm_agrupadas_por_tile(
            picos_com_prefixo,
            amostrador_elevacao=amostrador_elevacao,
            tolerancia_srtm_m=tolerancia_srtm_m,
            uids_para_srtm=uids_para_srtm,
            erros=erros,
        )

    if erros:
        raise ErroValidacaoPicosParceiros(erros)

    picos_ordenados = tuple(sorted((p for p, _ in picos_com_prefixo), key=lambda p: p.uid))
    return ResultadoValidacaoParceiros(picos=picos_ordenados, avisos=tuple(avisos))


def validar_conflitos_database_com_parceiros(
    pastas_croquis: Sequence[Path],
    pasta_parceiros: Path,
) -> list[str]:
    """
    Valida no sentido reverso (`database/` -> `parceiros/`) se croquis alterados em uma PR
    colidem por UID ou proximidade (`< 200 m` para croquis publicados) com picos ainda presentes
    em `parceiros/`, orientando o fluxo de promoção parceiro -> oficial na mesma PR.
    """
    if not pasta_parceiros.is_dir():
        return []

    arquivos_yaml = sorted(pasta_parceiros.glob("*.yaml"))
    if not arquivos_yaml:
        return []

    picos_por_uid: dict[str, tuple[str, str, float, float]] = {}
    for arquivo in arquivos_yaml:
        dados = carregar_yaml(arquivo.read_text(encoding="utf-8"))
        if not isinstance(dados, dict) or not isinstance(dados.get("picos"), list):
            continue
        for item in dados["picos"]:
            if not isinstance(item, dict):
                continue
            uid = item.get("uid")
            lat = item.get("latitude")
            lon = item.get("longitude")
            if isinstance(uid, str) and _eh_numero_finito(lat) and _eh_numero_finito(lon):
                picos_por_uid[uid] = (
                    arquivo.name,
                    str(item.get("nome") or uid),
                    float(lat),
                    float(lon),
                )

    if not picos_por_uid:
        return []

    erros: list[str] = []
    for pasta_croqui in pastas_croquis:
        uids_croqui: dict[str, str] = {}
        ref = _coletar_metadados_pasta_croqui(pasta_croqui, uids_croqui)
        if ref is None:
            continue

        for uid_db, origem_db in sorted(uids_croqui.items()):
            if uid_db in picos_por_uid:
                arq_parc, nome_parc, _lat_p, _lon_p = picos_por_uid[uid_db]
                erros.append(
                    f"[{ref.croqui_id}] UID '{uid_db}' ({origem_db}) ainda existe no catálogo de "
                    f"parceiros ('parceiros/{arq_parc}', pico '{nome_parc}'). Para promover este "
                    "pico a croqui oficial preservando histórico e links, remova o registro de "
                    f"'parceiros/{arq_parc}' na mesma PR."
                )

        if ref.publicar_croqui and ref.latitude is not None and ref.longitude is not None:
            for uid_parc, (arq_parc, nome_parc, lat_p, lon_p) in sorted(picos_por_uid.items()):
                if uid_parc == ref.uid:
                    continue
                dist_m = calcular_distancia_haversine_m(ref.latitude, ref.longitude, lat_p, lon_p)
                if dist_m < DISTANCIA_MINIMA_DATABASE_M:
                    erros.append(
                        f"[{ref.croqui_id}] Croqui publicado está a {dist_m:.1f} m "
                        f"(< {int(DISTANCIA_MINIMA_DATABASE_M)} m) do pico parceiro '{nome_parc}' "
                        f"(uid='{uid_parc}' em 'parceiros/{arq_parc}'). Para evitar duplicidade, "
                        f"reutilize uid='{uid_parc}' neste croqui e remova-o de "
                        f"'parceiros/{arq_parc}' na mesma PR."
                    )

    return erros


def preencher_altitudes_srtm_arquivo(
    caminho_yaml: Path,
    *,
    amostrador_elevacao: AmostradorElevacaoTerrarium | None = None,
) -> int:
    """Preenche `altitude_m` ausentes via relevo SRTM (Terrarium `z=14`) preservando SPDX ODbL-1.0."""
    dados = carregar_yaml(caminho_yaml.read_text(encoding="utf-8"))
    if not isinstance(dados, dict) or not isinstance(dados.get("picos"), list):
        raise ErroValidacaoPicosParceiros(
            [f"[{caminho_yaml.name}] Arquivo inválido: esperado mapeamento com lista 'picos'."]
        )

    amostrador = (
        amostrador_elevacao if amostrador_elevacao is not None else AmostradorElevacaoTerrarium()
    )
    preenchidos = 0
    for idx, item in enumerate(dados["picos"]):
        if not isinstance(item, dict) or item.get("altitude_m") is not None:
            continue
        lat = item.get("latitude")
        lon = item.get("longitude")
        if not _eh_numero_finito(lat) or not _eh_numero_finito(lon):
            raise ErroValidacaoPicosParceiros(
                [
                    f"[{caminho_yaml.name}#picos[{idx}]] Coordenadas inválidas para preenchimento SRTM."
                ]
            )
        cota = amostrador.amostrar_altitude_metros(float(lat), float(lon))
        item["altitude_m"] = round(cota, 1)
        preenchidos += 1

    if preenchidos > 0:
        escrever_texto_se_modificado(
            caminho_yaml,
            serializar_yaml(dados, incluir_cabecalho_spdx=True),
        )
    return preenchidos


def compilar_catalogo_picos_parceiros(
    pasta_parceiros: Path,
    pasta_database: Path,
    caminho_saida: Path,
    *,
    agora_utc: Callable[[], datetime.datetime] | None = None,
) -> picos_parceiros_pb2.CatalogoPicosParceiros:
    """
    Valida `pasta_parceiros` (sem SRTM de rede) e compila `CatalogoPicosParceiros` ordenado por
    `uid`, preservando bytes e `gerado_em` anteriores quando o conjunto de picos não muda.
    """
    resultado = validar_picos_parceiros(
        pasta_parceiros,
        pasta_database,
        amostrador_elevacao=None,
        validar_cabecalhos_spdx=True,
    )

    relogio = agora_utc if agora_utc is not None else lambda: datetime.datetime.now(datetime.UTC)
    novo = picos_parceiros_pb2.CatalogoPicosParceiros(
        gerado_em=relogio().astimezone(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    for pico in resultado.picos:
        msg = novo.picos.add()
        msg.uid = pico.uid
        msg.nome = pico.nome
        msg.cidade = pico.cidade
        msg.estado = pico.estado
        msg.pais_iso2 = pico.pais_iso2
        msg.latitude = pico.latitude
        msg.longitude = pico.longitude
        msg.altitude_m = pico.altitude_m
        msg.origem = pico.origem

    if caminho_saida.is_file():
        anterior = picos_parceiros_pb2.CatalogoPicosParceiros()
        anterior.ParseFromString(caminho_saida.read_bytes())
        if anterior.gerado_em and [p.SerializeToString() for p in anterior.picos] == [
            p.SerializeToString() for p in novo.picos
        ]:
            return anterior

    caminho_saida.parent.mkdir(parents=True, exist_ok=True)
    caminho_saida.write_bytes(novo.SerializeToString())
    return novo


def atualizar_manifesto_serving_parceiros(
    generated_dir: Path,
    *,
    caminho_catalogo: Path | None = None,
) -> Path:
    """Atualiza apenas a entrada `picos_parceiros.binarypb` em `generated/arquivos_serving.yaml`."""
    alvo_pb = (
        caminho_catalogo
        if caminho_catalogo is not None
        else (generated_dir / ARQUIVO_CATALOGO_PARCEIROS)
    )
    if not alvo_pb.is_file():
        raise FileNotFoundError(f"Catálogo compilado de picos parceiros não encontrado: {alvo_pb}")

    with open(alvo_pb, "rb") as arq_bin:
        checksum = hashlib.file_digest(arq_bin, "sha256").hexdigest()

    caminho_manifesto = generated_dir / "arquivos_serving.yaml"
    entradas: list[dict[str, str]] = []
    if caminho_manifesto.is_file():
        dados_exist = carregar_yaml(caminho_manifesto.read_text(encoding="utf-8")) or {}
        arquivos_exist = dados_exist.get("arquivos", []) if isinstance(dados_exist, dict) else []
        for item in arquivos_exist:
            if item.get("caminho_relativo") != ARQUIVO_CATALOGO_PARCEIROS:
                entradas.append(
                    {
                        "caminho_relativo": str(item["caminho_relativo"]),
                        "checksum_sha256": str(item["checksum_sha256"]),
                    }
                )

    entradas.append(
        {
            "caminho_relativo": ARQUIVO_CATALOGO_PARCEIROS,
            "checksum_sha256": checksum,
        }
    )
    escrever_texto_se_modificado(
        caminho_manifesto,
        serializar_yaml({"arquivos": entradas}, incluir_cabecalho_spdx=False),
    )
    return caminho_manifesto


def executar_cli(
    argv: Sequence[str] | None = None,
    *,
    amostrador_elevacao: AmostradorElevacaoTerrarium | None = None,
    diretorio_repo: Path | None = None,
    reportador_erro: Callable[[Exception], None] | None = None,
) -> int:
    """
    Ponto de entrada CLI do validador/compilador de picos parceiros.

    Códigos de saída:
    - `0`: sucesso;
    - `10` (`CODIGO_SAIDA_RECUSA_VALIDACAO`): recusa legítima de dados/contrato (`[VALIDACAO_PR]`);
    - `2` (`CODIGO_SAIDA_ERRO_INTERNO`): falha de rede/HTTP/Git/infra ou erro interno (`[ERRO_INTERNO_CI]`).
    """
    parser = argparse.ArgumentParser(
        description="Valida, preenche altitudes SRTM e compila o catálogo de picos parceiros."
    )
    sub = parser.add_subparsers(dest="subcomando", required=True)

    p_val = sub.add_parser("validar", help="Valida parceiros/*.yaml contra database/ e SRTM.")
    p_val.add_argument("--parceiros", type=Path, default=RAIZ_REPOSITORIO / "parceiros")
    p_val.add_argument("--database", type=Path, default=RAIZ_REPOSITORIO / "database")
    p_val.add_argument(
        "--verificar-srtm",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Valida altitude_m contra relevo SRTM Terrarium z=14 (padrão: ativado).",
    )
    p_val.add_argument(
        "--tolerancia-srtm-m",
        type=float,
        default=TOLERANCIA_SRTM_PADRAO_M,
        help="Tolerância máxima em metros entre altitude_m e cota SRTM (padrão: 300 m).",
    )
    p_val.add_argument(
        "--base-ref",
        type=str,
        default=None,
        help="Ref Git base opcional para consultar SRTM apenas nos picos novos ou alterados.",
    )

    p_comp = sub.add_parser(
        "compilar", help="Valida (sem SRTM de rede) e compila picos_parceiros.binarypb."
    )
    p_comp.add_argument("--parceiros", type=Path, default=RAIZ_REPOSITORIO / "parceiros")
    p_comp.add_argument("--database", type=Path, default=RAIZ_REPOSITORIO / "database")
    p_comp.add_argument("--output-dir", "-o", type=Path, default=RAIZ_REPOSITORIO / "generated")
    p_comp.add_argument(
        "--atualizar-manifesto",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Atualiza picos_parceiros.binarypb em arquivos_serving.yaml (padrão: ativado).",
    )

    p_srtm = sub.add_parser(
        "preencher-altitudes", help="Preenche altitude_m ausentes em um YAML usando SRTM."
    )
    p_srtm.add_argument("arquivo", type=Path)

    args = parser.parse_args(list(argv) if argv is not None else None)
    repo_dir = diretorio_repo if diretorio_repo is not None else RAIZ_REPOSITORIO

    try:
        if args.subcomando == "validar":
            uids_srtm: set[str] | None = None
            if args.verificar_srtm and args.base_ref:
                uids_srtm = identificar_uids_alterados_contra_base(
                    args.parceiros,
                    args.base_ref,
                    diretorio_repo=repo_dir,
                )
            amostrador = (
                (amostrador_elevacao or AmostradorElevacaoTerrarium())
                if args.verificar_srtm
                else None
            )
            res = validar_picos_parceiros(
                args.parceiros,
                args.database,
                amostrador_elevacao=amostrador,
                tolerancia_srtm_m=args.tolerancia_srtm_m,
                uids_para_srtm=uids_srtm,
            )
            for aviso in res.avisos:
                print(f"AVISO: {aviso}")
            print(f"Validação de picos parceiros concluída com sucesso ({len(res.picos)} pico(s)).")
            return 0

        if args.subcomando == "compilar":
            saida = args.output_dir / ARQUIVO_CATALOGO_PARCEIROS
            cat = compilar_catalogo_picos_parceiros(args.parceiros, args.database, saida)
            if args.atualizar_manifesto:
                atualizar_manifesto_serving_parceiros(args.output_dir, caminho_catalogo=saida)
            print(
                f"Catálogo de picos parceiros compilado em {saida} "
                f"({len(cat.picos)} pico(s), gerado_em={cat.gerado_em})."
            )
            return 0

        preenchidos = preencher_altitudes_srtm_arquivo(
            args.arquivo,
            amostrador_elevacao=amostrador_elevacao,
        )
        print(f"Altitudes SRTM preenchidas em {args.arquivo}: {preenchidos} pico(s).")
        return 0
    except ErroValidacaoPicosParceiros as exc:
        print(str(exc), file=sys.stderr)
        return CODIGO_SAIDA_RECUSA_VALIDACAO
    except Exception as exc:
        logger.error("Erro interno na execução do validador de picos parceiros: %s", exc)
        print(f"ERRO INTERNO: {exc}", file=sys.stderr)
        if reportador_erro is not None:
            reportador_erro(exc)
        return CODIGO_SAIDA_ERRO_INTERNO


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(executar_cli())
