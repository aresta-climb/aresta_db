# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes comportamentais (um teste por comportamento) e de jornada ponta a ponta para
`scripts/validador_picos_parceiros_lib.py`.

Utiliza diretórios temporários reais (`tmp_path`), coordenadas E7 reais no formato de
`database/*/croqui.yaml`, `ClienteTerrariumFake` para relevo SRTM, `ClienteR2Fake` e servidor
HTTP loopback real (zero mocks internos).
"""

from __future__ import annotations

import datetime
import hashlib
import json
import subprocess
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from aresta_api.proto.generated import picos_parceiros_pb2
from editor.core.serializacao_util import carregar_yaml
from geoespacial.cliente_terrarium import coordenada_para_tile_xy
from geoespacial.cliente_terrarium_fake import ClienteTerrariumFake
from scripts.validador_picos_parceiros_lib import (
    ARQUIVO_CATALOGO_PARCEIROS,
    CODIGO_SAIDA_ERRO_INTERNO,
    CODIGO_SAIDA_RECUSA_VALIDACAO,
    AmostradorElevacaoTerrarium,
    ErroValidacaoPicosParceiros,
    atualizar_manifesto_serving_parceiros,
    calcular_distancia_haversine_m,
    carregar_referencias_database,
    compilar_catalogo_picos_parceiros,
    executar_cli,
    identificar_uids_alterados_contra_base,
    preencher_altitudes_srtm_arquivo,
    validar_conflitos_database_com_parceiros,
    validar_picos_parceiros,
    verificar_restricao_territorial_wn3,
)
from serving.cliente_r2_fake import ClienteR2Fake
from serving.update_serving import CloudflarePurger, Deployer

CABECALHO_ODBL = (
    "# SPDX-License-Identifier: ODbL-1.0\n# Copyright (C) 2026 Aresta Climb Contributors\n"
)


def _escrever_croqui_e7(
    pasta_db: Path,
    slug: str,
    *,
    uid: str,
    nome: str,
    lat_e7: int | None = None,
    lon_e7: int | None = None,
    publicar: bool | None = True,
    uid_setor: str | None = None,
    uid_via: str | None = None,
    uid_nav: str | None = None,
) -> Path:
    """Cria um croqui realista em `pasta_db/<slug>` com coordenadas em inteiros E7."""
    pasta = pasta_db / slug
    pasta.mkdir(parents=True, exist_ok=True)
    linhas = [
        CABECALHO_ODBL.rstrip(),
        f"uid: {uid}",
        f"id: {slug}",
        f"nome: {nome}",
    ]
    if lat_e7 is not None and lon_e7 is not None:
        linhas.extend(["localizacao:", f"  latitude: {lat_e7}", f"  longitude: {lon_e7}"])
    if publicar is True:
        linhas.append("publicar_croqui: true")
    elif publicar is False:
        linhas.append("publicar_croqui: false")
    if uid_nav is not None:
        linhas.extend(["mapa_navegacao:", "  caminho: mapa_navegacao.yaml"])
        (pasta / "mapa_navegacao.yaml").write_text(
            f"{CABECALHO_ODBL}estacionamentos:\n- uid: {uid_nav}\n  nome: Estacionamento\n",
            encoding="utf-8",
        )
    (pasta / "croqui.yaml").write_text("\n".join(linhas) + "\n", encoding="utf-8")

    if uid_setor is not None or uid_via is not None:
        fm = [
            "---",
            CABECALHO_ODBL.rstrip(),
            f"uid: {uid_setor or 'SetorUid000001'}",
            "nome: Setor Principal",
        ]
        if uid_via is not None:
            fm.extend(
                ["escaladas:", f"- uid: {uid_via}", "  via_esportiva:", "    nome: Via Clássica"]
            )
        fm.extend(["---", "", "Descrição do setor."])
        (pasta / "setor_principal.md").write_text("\n".join(fm) + "\n", encoding="utf-8")
    return pasta


def _escrever_yaml_parceiro(
    pasta_parceiros: Path,
    nome_arquivo: str,
    conteudo_corpo: str,
    *,
    incluir_spdx: bool = True,
) -> Path:
    pasta_parceiros.mkdir(parents=True, exist_ok=True)
    caminho = pasta_parceiros / nome_arquivo
    prefixo = CABECALHO_ODBL if incluir_spdx else ""
    caminho.write_text(prefixo + conteudo_corpo, encoding="utf-8")
    return caminho


# ---------------------------------------------------------------------------
# Geodésia e restrições territoriais WeatherNext 3
# ---------------------------------------------------------------------------


def test_calcular_distancia_haversine_metros_identico_e_deslocado() -> None:
    """Retorna 0 m para coordenadas idênticas e ~111 m para deslocamento de 0,001° em latitude."""
    assert calcular_distancia_haversine_m(-19.3, -43.6, -19.3, -43.6) == pytest.approx(0.0)
    dist = calcular_distancia_haversine_m(-19.3000, -43.6000, -19.2990, -43.6000)
    assert 105.0 <= dist <= 115.0


@pytest.mark.parametrize(
    ("pais_iso2", "lat", "lon", "rotulo"),
    [
        ("BR", -19.34, -43.61, "Serra do Cipó/BR"),
        ("AR", -49.33, -72.88, "El Chaltén/AR"),
        ("LT", 54.687, 25.280, "Vilnius/LT"),
        ("MY", 3.139, 101.687, "Kuala Lumpur/MY"),
        ("SG", 1.352, 103.820, "Singapura/SG"),
        ("KW", 29.376, 47.977, "Kuwait City/KW"),
        ("IQ", 30.508, 47.783, "Basra/IQ"),
        ("KZ", 54.867, 69.143, "Petropavl/KZ"),
        ("KZ", 53.214, 63.625, "Kostanay/KZ"),
        ("CN", 52.972, 122.536, "Mohe/CN"),
        ("CN", 41.119, 126.194, "Ji'an/CN"),
        ("CN", 42.862, 130.366, "Hunchun/CN"),
        ("BS", 22.195, -75.729, "Ragged Island/BS"),
        ("TW", 25.033, 121.565, "Taipei/TW"),
        ("JO", 31.954, 35.911, "Amã/JO"),
        ("LB", 33.894, 35.502, "Beirute/LB"),
        ("UA", 50.450, 30.523, "Kiev/UA"),
        ("PL", 52.230, 21.012, "Varsóvia/PL"),
    ],
)
def test_restricao_wn3_aceita_cidades_em_paises_permitidos_e_vizinhos(
    pais_iso2: str,
    lat: float,
    lon: float,
    rotulo: str,
) -> None:
    """Garante zero falsos positivos em países permitidos e cidades fronteiriças vizinhas."""
    assert verificar_restricao_territorial_wn3(pais_iso2, lat, lon) is None, rotulo


@pytest.mark.parametrize(
    ("pais_mascarado", "lat", "lon", "esperado_iso"),
    [
        ("AR", 35.68, 139.76, "JP"),  # Tóquio
        ("AR", 37.56, 126.98, "KR"),  # Seul
        ("AR", 39.04, 125.76, "KP"),  # Pyongyang
        ("AR", -6.21, 106.85, "ID"),  # Jacarta
        ("AR", 23.11, -82.37, "CU"),  # Havana
        ("AR", 35.69, 51.39, "IR"),  # Teerã
        ("AR", 33.51, 36.29, "SY"),  # Damasco
        ("AR", 55.75, 37.62, "RU"),  # Moscou
        ("AR", 53.90, 27.57, "BY"),  # Minsk
    ],
)
def test_restricao_wn3_bloqueia_coordenadas_no_interior_de_paises_restritos(
    pais_mascarado: str,
    lat: float,
    lon: float,
    esperado_iso: str,
) -> None:
    """Bloqueia coordenadas no interior dos 9 países restritos mesmo quando pais_iso2 é mascarado."""
    erro = verificar_restricao_territorial_wn3(pais_mascarado, lat, lon)
    assert erro is not None and esperado_iso in erro


def test_restricao_wn3_bloqueia_codigo_iso2_restrito_invalido_e_br_fora_da_envoltoria() -> None:
    """Rejeita código ISO2 malformado, país restrito declarado e pais_iso2='BR' fora do Brasil."""
    erro_iso = verificar_restricao_territorial_wn3("BRA", -19.3, -43.6)
    assert erro_iso is not None and "ISO" in erro_iso

    erro_jp = verificar_restricao_territorial_wn3("JP", 35.68, 139.76)
    assert erro_jp is not None and "restrito" in erro_jp.lower()

    erro_br = verificar_restricao_territorial_wn3("BR", 48.85, 2.35)
    assert erro_br is not None and "BR" in erro_br


# ---------------------------------------------------------------------------
# Cache LRU e agrupamento espacial SRTM
# ---------------------------------------------------------------------------


def test_amostrador_terrarium_rejeita_max_tiles_cache_menor_que_um() -> None:
    """Exige limite de cache LRU >= 1 (fail-fast)."""
    with pytest.raises(ValueError, match="max_tiles_cache"):
        AmostradorElevacaoTerrarium(ClienteTerrariumFake(), max_tiles_cache=0)


def test_amostrador_terrarium_limita_ram_com_eviccao_lru_e_reusa_hits() -> None:
    """Mantém tamanho_cache_tiles <= max_tiles_cache ao percorrer múltiplos tiles distintos."""
    terrarium = ClienteTerrariumFake(cota_constante=900.0)
    amostrador = AmostradorElevacaoTerrarium(cliente=terrarium, max_tiles_cache=2)

    pontos_4_tiles = [
        (-19.0, -43.0),
        (-20.0, -44.0),
        (-21.0, -45.0),
        (-22.0, -46.0),
    ]
    for lat, lon in pontos_4_tiles:
        assert amostrador.amostrar_altitude_metros(lat, lon) == pytest.approx(900.0, abs=0.1)
        assert amostrador.tamanho_cache_tiles <= 2

    assert amostrador.tamanho_cache_tiles == 2
    assert len(terrarium.tiles_requisitados) == 4
    # Reamostrar o último ponto acessado é hit de cache (zero novo download)
    amostrador.amostrar_altitude_metros(-22.0, -46.0)
    assert len(terrarium.tiles_requisitados) == 4


def test_validar_picos_agrupa_por_tile_baixando_cada_tile_uma_unica_vez_mesmo_intercalado(
    tmp_path: Path,
) -> None:
    """Picos intercalados em 2 tiles diferentes com max_tiles_cache=1 baixam exatamente 2 tiles (sem thrashing)."""
    pasta_db = tmp_path / "database"
    pasta_db.mkdir()
    pasta_parc = tmp_path / "parceiros"
    _escrever_yaml_parceiro(
        pasta_parc,
        "dapraescalar.yaml",
        """picos:
  - uid: TileA100000001
    nome: Pico A1
    cidade: Betim
    estado: MG
    pais_iso2: BR
    latitude: -19.9501
    longitude: -44.2001
    altitude_m: 900.0
  - uid: TileB100000002
    nome: Pico B1
    cidade: Ouro Preto
    estado: MG
    pais_iso2: BR
    latitude: -20.3801
    longitude: -43.5001
    altitude_m: 900.0
  - uid: TileA200000003
    nome: Pico A2
    cidade: Betim
    estado: MG
    pais_iso2: BR
    latitude: -19.9502
    longitude: -44.2002
    altitude_m: 900.0
  - uid: TileB200000004
    nome: Pico B2
    cidade: Ouro Preto
    estado: MG
    pais_iso2: BR
    latitude: -20.3802
    longitude: -43.5002
    altitude_m: 900.0
""",
    )
    terrarium = ClienteTerrariumFake(cota_constante=900.0)
    amostrador = AmostradorElevacaoTerrarium(cliente=terrarium, max_tiles_cache=1)
    resultado = validar_picos_parceiros(pasta_parc, pasta_db, amostrador_elevacao=amostrador)
    assert len(resultado.picos) == 4
    assert len(terrarium.tiles_requisitados) == 2
    assert amostrador.tamanho_cache_tiles == 1


# ---------------------------------------------------------------------------
# Validação de diretório, schema, SPDX, privacidade, database/ e SRTM
# ---------------------------------------------------------------------------


def test_validar_picos_aceita_diretorio_ausente_ou_apenas_readme(tmp_path: Path) -> None:
    """Diretório parceiros/ ausente ou contendo apenas README.md resulta em catálogo vazio válido."""
    pasta_db = tmp_path / "database"
    pasta_db.mkdir()
    res = validar_picos_parceiros(tmp_path / "inexistente", pasta_db)
    assert res.picos == ()

    pasta_parc = tmp_path / "parceiros"
    pasta_parc.mkdir()
    (pasta_parc / "README.md").write_text("# Parceiros\n", encoding="utf-8")
    res_vazio = validar_picos_parceiros(pasta_parc, pasta_db)
    assert res_vazio.picos == ()
    assert res_vazio.avisos == ()


def test_validar_picos_rejeita_fail_fast_extensao_yml_txt_e_subdiretorio(tmp_path: Path) -> None:
    """Rejeita explicitamente arquivos fora de `*.yaml`/`README.md` e subdiretórios em `parceiros/`."""
    pasta_db = tmp_path / "database"
    pasta_db.mkdir()
    pasta_parc = tmp_path / "parceiros"
    pasta_parc.mkdir()
    (pasta_parc / "dapraescalar.yml").write_text("picos: []\n", encoding="utf-8")
    (pasta_parc / "notas.txt").write_text("ignorado?\n", encoding="utf-8")
    (pasta_parc / "sub").mkdir()
    (pasta_parc / "sub" / "oculto.yaml").write_text("picos: []\n", encoding="utf-8")

    with pytest.raises(ErroValidacaoPicosParceiros) as exc_info:
        validar_picos_parceiros(pasta_parc, pasta_db)
    texto = "\n".join(exc_info.value.erros)
    assert "dapraescalar.yml" in texto
    assert "notas.txt" in texto
    assert "sub/" in texto


def test_validar_picos_ordena_por_uid_emite_aviso_em_rascunho_e_ignora_croqui_sem_loc(
    tmp_path: Path,
) -> None:
    """Ordena picos por uid, emite aviso (sem bloquear) próximo a rascunho e ignora rascunho sem localização."""
    pasta_db = tmp_path / "database"
    pasta_parc = tmp_path / "parceiros"
    _escrever_croqui_e7(
        pasta_db,
        "br_mg_serra_cipo",
        uid="OficialCipo001",
        nome="Serra do Cipó",
        lat_e7=-193400000,
        lon_e7=-436100000,
        publicar=True,
    )
    _escrever_croqui_e7(
        pasta_db,
        "br_mg_rascunho_perto",
        uid="RascunhoPerto1",
        nome="Rascunho Próximo",
        lat_e7=-226885000,
        lon_e7=-456594000,
        publicar=None,
    )
    _escrever_croqui_e7(
        pasta_db,
        "br_mg_rascunho_sem_loc",
        uid="RascunhoSemLoc",
        nome="Rascunho Sem Localizacao",
        lat_e7=None,
        lon_e7=None,
        publicar=None,
    )
    _escrever_yaml_parceiro(
        pasta_parc,
        "dapraescalar.yaml",
        """origem: dapraescalar
picos:
  - uid: ZZZParceiro002
    nome: Pedra do Baú
    cidade: São Bento do Sapucaí
    estado: SP
    pais_iso2: BR
    latitude: -22.6881
    longitude: -45.6594
    altitude_m: 1950.0
  - uid: AAAParceiro001
    nome: Pedra do Baú Setor Norte
    cidade: São Bento do Sapucaí
    estado: SP
    pais_iso2: BR
    latitude: -22.6880
    longitude: -45.6593
    altitude_m: 1940.0
""",
    )

    resultado = validar_picos_parceiros(pasta_parc, pasta_db)
    assert [p.uid for p in resultado.picos] == ["AAAParceiro001", "ZZZParceiro002"]
    assert resultado.picos[0].origem == "dapraescalar"
    assert any("Rascunho Próximo" in aviso for aviso in resultado.avisos)


def test_validar_picos_rejeita_colisao_uid_global_e_proximidade_publicado(tmp_path: Path) -> None:
    """Rejeita colisão de UID com croqui, setor, via, navegação ou duplicata interna, e < 200 m de publicado."""
    pasta_db = tmp_path / "database"
    pasta_parc = tmp_path / "parceiros"
    _escrever_croqui_e7(
        pasta_db,
        "br_go_caldas_novas_atlantida",
        uid="nLi2reFD2tK41e",
        nome="Atlântida",
        lat_e7=-177097617,
        lon_e7=-484926283,
        publicar=True,
        uid_setor="SetorColisao01",
        uid_via="ViaColisao0001",
        uid_nav="NavColisao0001",
    )
    _escrever_yaml_parceiro(
        pasta_parc,
        "parceiro_a.yaml",
        """picos:
  - uid: nLi2reFD2tK41e
    nome: Duplicata Croqui
    cidade: Caldas Novas
    estado: GO
    pais_iso2: BR
    latitude: -20.0
    longitude: -44.0
    altitude_m: 800.0
  - uid: SetorColisao01
    nome: Colisao Setor
    cidade: Caldas Novas
    estado: GO
    pais_iso2: BR
    latitude: -20.1
    longitude: -44.1
    altitude_m: 800.0
  - uid: ViaColisao0001
    nome: Colisao Via
    cidade: Caldas Novas
    estado: GO
    pais_iso2: BR
    latitude: -20.2
    longitude: -44.2
    altitude_m: 800.0
  - uid: NavColisao0001
    nome: Colisao Nav
    cidade: Caldas Novas
    estado: GO
    pais_iso2: BR
    latitude: -20.3
    longitude: -44.3
    altitude_m: 800.0
  - uid: PertoAtlantid1
    nome: Muito Perto de Atlântida
    cidade: Caldas Novas
    estado: GO
    pais_iso2: BR
    latitude: -17.7098
    longitude: -48.4926
    altitude_m: 700.0
  - uid: DupInterno0001
    nome: Duplicado 1
    cidade: Ouro Preto
    estado: MG
    pais_iso2: BR
    latitude: -20.38
    longitude: -43.50
    altitude_m: 1100.0
  - uid: DupInterno0001
    nome: Duplicado 2
    cidade: Ouro Preto
    estado: MG
    pais_iso2: BR
    latitude: -20.39
    longitude: -43.51
    altitude_m: 1100.0
""",
    )

    with pytest.raises(ErroValidacaoPicosParceiros) as exc_info:
        validar_picos_parceiros(pasta_parc, pasta_db)

    mensagens = "\n".join(exc_info.value.erros)
    assert "nLi2reFD2tK41e" in mensagens
    assert "SetorColisao01" in mensagens
    assert "ViaColisao0001" in mensagens
    assert "NavColisao0001" in mensagens
    assert "PertoAtlantid1" in mensagens and "200" in mensagens
    assert "DupInterno0001" in mensagens


def test_validar_picos_rejeita_schema_estrito_privacidade_residencia_camera_e_spdx(
    tmp_path: Path,
) -> None:
    """Rejeita chaves fora do schema, termo `residencia_camera`, ausência de SPDX e campos inválidos."""
    pasta_db = tmp_path / "database"
    pasta_db.mkdir()
    pasta_parc = tmp_path / "parceiros"
    _escrever_yaml_parceiro(
        pasta_parc,
        "Residencia_Camera.yaml",
        """origem: residencia_camera
chave_estranha: 123
picos:
  - uid: invalido
    nome: Pico residencia_camera Privado
    cidade: ""
    estado: MG
    pais_iso2: JP
    latitude: true
    longitude: 200.0
    altitude_m: 99999.0
    tipo: residencia_camera
""",
        incluir_spdx=False,
    )

    with pytest.raises(ErroValidacaoPicosParceiros) as exc_info:
        validar_picos_parceiros(pasta_parc, pasta_db)

    texto = "\n".join(exc_info.value.erros)
    assert "ODbL-1.0" in texto
    assert "residencia_camera" in texto.lower()
    assert "chave_estranha" in texto
    assert "tipo" in texto
    assert "NanoID" in texto
    assert "JP" in texto


def test_validar_picos_rejeita_yamls_malformados_origem_ou_pais_invalidos(tmp_path: Path) -> None:
    """Rejeita YAML corrompido, raiz/lista/item malformados, origem inválida, ISO2 inválido e BR fora do Brasil."""
    pasta_db = tmp_path / "database"
    pasta_db.mkdir()
    pasta_parc = tmp_path / "parceiros_erros"
    _escrever_yaml_parceiro(pasta_parc, "corrompido.yaml", "picos: [quebrado\n")
    _escrever_yaml_parceiro(pasta_parc, "nao_dict.yaml", "- item\n")
    _escrever_yaml_parceiro(
        pasta_parc,
        "origem_ruim.yaml",
        "origem: ORIGEM INVALIDA\npicos: nao_lista\n",
    )
    _escrever_yaml_parceiro(
        pasta_parc,
        "itens_ruins.yaml",
        """origem: dapraescalar
picos:
  - nao_e_dict
  - uid: ItemRuim000001
    nome: Pico Borda
    cidade: Betim
    estado: MG
    pais_iso2: BRA
    origem: ORIGEM RUIM
    latitude: -19.95
    longitude: -44.20
    altitude_m: 850.0
  - uid: ItemFalsoBr002
    nome: Pico Fora BR
    cidade: Paris
    estado: IDF
    pais_iso2: BR
    latitude: 48.85
    longitude: 2.35
    altitude_m: 100.0
""",
    )

    with pytest.raises(ErroValidacaoPicosParceiros) as exc_erros:
        validar_picos_parceiros(pasta_parc, pasta_db, validar_cabecalhos_spdx=False)
    msg_erros = "\n".join(exc_erros.value.erros)
    assert "corrompido.yaml" in msg_erros
    assert "Raiz do YAML" in msg_erros
    assert "Campo raiz 'origem'" in msg_erros
    assert "deve ser uma lista" in msg_erros
    assert "mapeamento YAML" in msg_erros
    assert "Campo 'origem' inválido" in msg_erros
    assert "ISO 3166-1" in msg_erros
    assert "envoltória territorial" in msg_erros


def test_validar_picos_rejeita_divergencia_srtm_e_respeita_filtro_incremental(
    tmp_path: Path,
) -> None:
    """Rejeita divergência > 300 m do SRTM e consulta apenas UIDs presentes em `uids_para_srtm`."""
    pasta_db = tmp_path / "database"
    pasta_db.mkdir()
    pasta_parc = tmp_path / "parceiros"
    _escrever_yaml_parceiro(
        pasta_parc,
        "dapraescalar.yaml",
        """picos:
  - uid: PicoSrtmOk0001
    nome: Pico OK
    cidade: Itabirito
    estado: MG
    pais_iso2: BR
    latitude: -20.25
    longitude: -43.80
    altitude_m: 1200.0
  - uid: PicoSrtmErr002
    nome: Pico Altitude Errada
    cidade: Ouro Preto
    estado: MG
    pais_iso2: BR
    latitude: -20.38
    longitude: -43.50
    altitude_m: 100.0
""",
    )
    terrarium = ClienteTerrariumFake(cota_constante=1150.0)
    amostrador = AmostradorElevacaoTerrarium(cliente=terrarium)

    res_inc = validar_picos_parceiros(
        pasta_parc, pasta_db, amostrador_elevacao=amostrador, uids_para_srtm={"PicoSrtmOk0001"}
    )
    assert len(res_inc.picos) == 2
    assert len(terrarium.tiles_requisitados) == 1

    with pytest.raises(ErroValidacaoPicosParceiros) as exc_info:
        validar_picos_parceiros(pasta_parc, pasta_db, amostrador_elevacao=amostrador)
    assert any("PicoSrtmErr002" in e and "SRTM" in e for e in exc_info.value.erros)


# ---------------------------------------------------------------------------
# Preenchimento SRTM
# ---------------------------------------------------------------------------


def test_preencher_altitudes_srtm_preenche_apenas_ausentes_e_eh_idempotente(tmp_path: Path) -> None:
    """Preenche somente altitudes ausentes via Terrarium preservando SPDX ODbL-1.0 e demais campos."""
    pasta_parc = tmp_path / "parceiros"
    arq = _escrever_yaml_parceiro(
        pasta_parc,
        "dapraescalar.yaml",
        """origem: dapraescalar
picos:
  - uid: SemAlt00000001
    nome: Pico Sem Altitude
    cidade: Diamantina
    estado: MG
    pais_iso2: BR
    latitude: -18.24
    longitude: -43.60
  - uid: ComAlt00000002
    nome: Pico Com Altitude
    cidade: Diamantina
    estado: MG
    pais_iso2: BR
    latitude: -18.25
    longitude: -43.61
    altitude_m: 1350.5
""",
    )
    amostrador = AmostradorElevacaoTerrarium(cliente=ClienteTerrariumFake(cota_constante=1284.4))
    assert preencher_altitudes_srtm_arquivo(arq, amostrador_elevacao=amostrador) == 1

    texto = arq.read_text(encoding="utf-8")
    assert "SPDX-License-Identifier: ODbL-1.0" in texto
    dados = carregar_yaml(texto)
    assert dados["picos"][0]["altitude_m"] == pytest.approx(1284.4, abs=0.2)
    assert dados["picos"][1]["altitude_m"] == 1350.5
    assert preencher_altitudes_srtm_arquivo(arq, amostrador_elevacao=amostrador) == 0


def test_preencher_altitudes_srtm_rejeita_arquivo_ou_coordenada_invalida(tmp_path: Path) -> None:
    """Rejeita raiz não-mapeamento e item sem coordenadas finitas no preenchimento SRTM."""
    arq_lista = tmp_path / "lista.yaml"
    arq_lista.write_text("- item\n", encoding="utf-8")
    with pytest.raises(ErroValidacaoPicosParceiros):
        preencher_altitudes_srtm_arquivo(arq_lista)

    arq_coord = tmp_path / "coord_ruim.yaml"
    arq_coord.write_text("picos:\n  - uid: SemCoord000002\n    latitude: ruim\n", encoding="utf-8")
    with pytest.raises(ErroValidacaoPicosParceiros):
        preencher_altitudes_srtm_arquivo(
            arq_coord,
            amostrador_elevacao=AmostradorElevacaoTerrarium(ClienteTerrariumFake()),
        )


# ---------------------------------------------------------------------------
# Compilação determinística, idempotência e manifesto
# ---------------------------------------------------------------------------


def test_compilar_catalogo_ordena_por_uid_e_preserva_bytes_quando_inalterado(
    tmp_path: Path,
) -> None:
    """Ordena picos por uid, preserva `gerado_em`/bytes quando inalterado e atualiza quando muda."""
    pasta_db = tmp_path / "database"
    pasta_db.mkdir()
    pasta_parc = tmp_path / "parceiros"
    _escrever_yaml_parceiro(
        pasta_parc,
        "dapraescalar.yaml",
        """picos:
  - uid: BetaUid0000002
    nome: Pico Beta
    cidade: Petrópolis
    estado: RJ
    pais_iso2: BR
    latitude: -22.50
    longitude: -43.18
    altitude_m: 920.0
  - uid: AlfaUid0000001
    nome: Pico Alfa
    cidade: Teresópolis
    estado: RJ
    pais_iso2: BR
    latitude: -22.41
    longitude: -42.97
    altitude_m: 1100.0
""",
    )
    saida = tmp_path / "generated" / ARQUIVO_CATALOGO_PARCEIROS
    t1 = datetime.datetime(2027, 1, 2, 12, 0, 0, tzinfo=datetime.UTC)
    t2 = datetime.datetime(2027, 1, 2, 15, 30, 0, tzinfo=datetime.UTC)

    cat1 = compilar_catalogo_picos_parceiros(pasta_parc, pasta_db, saida, agora_utc=lambda: t1)
    bytes1 = saida.read_bytes()
    assert cat1.gerado_em == "2027-01-02T12:00:00Z"
    assert [p.uid for p in cat1.picos] == ["AlfaUid0000001", "BetaUid0000002"]

    cat2 = compilar_catalogo_picos_parceiros(pasta_parc, pasta_db, saida, agora_utc=lambda: t2)
    assert cat2.gerado_em == "2027-01-02T12:00:00Z"
    assert saida.read_bytes() == bytes1

    _escrever_yaml_parceiro(
        pasta_parc,
        "dapraescalar.yaml",
        """picos:
  - uid: AlfaUid0000001
    nome: Pico Alfa Atualizado
    cidade: Teresópolis
    estado: RJ
    pais_iso2: BR
    latitude: -22.41
    longitude: -42.97
    altitude_m: 1110.0
""",
    )
    cat_novo = compilar_catalogo_picos_parceiros(pasta_parc, pasta_db, saida, agora_utc=lambda: t2)
    assert cat_novo.gerado_em == "2027-01-02T15:30:00Z"
    assert len(cat_novo.picos) == 1


def test_atualizar_manifesto_serving_parceiros_cria_atualiza_e_falha_sem_binario(
    tmp_path: Path,
) -> None:
    """Falha sem binarypb, cria manifesto quando ausente e substitui checksum preservando outras entradas."""
    dir_gen = tmp_path / "generated"
    dir_gen.mkdir()
    with pytest.raises(FileNotFoundError):
        atualizar_manifesto_serving_parceiros(dir_gen)

    pb = dir_gen / ARQUIVO_CATALOGO_PARCEIROS
    pb.write_bytes(b"v1")
    atualizar_manifesto_serving_parceiros(dir_gen)
    man1 = carregar_yaml((dir_gen / "arquivos_serving.yaml").read_text(encoding="utf-8"))
    assert man1["arquivos"] == [
        {
            "caminho_relativo": ARQUIVO_CATALOGO_PARCEIROS,
            "checksum_sha256": hashlib.sha256(b"v1").hexdigest(),
        }
    ]

    (dir_gen / "arquivos_serving.yaml").write_text(
        "arquivos:\n"
        "- caminho_relativo: indice.binarypb\n"
        "  checksum_sha256: aaa\n"
        f"- caminho_relativo: {ARQUIVO_CATALOGO_PARCEIROS}\n"
        "  checksum_sha256: antigo\n",
        encoding="utf-8",
    )
    pb.write_bytes(b"v2")
    atualizar_manifesto_serving_parceiros(dir_gen)
    man2 = carregar_yaml((dir_gen / "arquivos_serving.yaml").read_text(encoding="utf-8"))
    mapa = {item["caminho_relativo"]: item["checksum_sha256"] for item in man2["arquivos"]}
    assert mapa == {
        "indice.binarypb": "aaa",
        ARQUIVO_CATALOGO_PARCEIROS: hashlib.sha256(b"v2").hexdigest(),
    }


# ---------------------------------------------------------------------------
# Validação cruzada reversa (database/ -> parceiros/) e carregamento database/
# ---------------------------------------------------------------------------


def test_validar_conflitos_database_com_parceiros_detecta_uid_proximidade_e_aprova_promocao(
    tmp_path: Path,
) -> None:
    """Bloqueia croqui com mesmo UID ou < 200 m de parceiro ativo e aprova quando removido na mesma PR."""
    pasta_db = tmp_path / "database"
    pasta_parc = tmp_path / "parceiros"
    _escrever_yaml_parceiro(
        pasta_parc,
        "dapraescalar.yaml",
        """picos:
  - uid: Promovido00001
    nome: Pedra Promovida
    cidade: Itabirito
    estado: MG
    pais_iso2: BR
    latitude: -20.2500
    longitude: -43.8000
    altitude_m: 1200.0
""",
    )
    croqui_uid_dup = _escrever_croqui_e7(
        pasta_db,
        "br_mg_pedra_promovida",
        uid="Promovido00001",
        nome="Pedra Promovida",
        lat_e7=-202500000,
        lon_e7=-438000000,
        publicar=True,
    )
    erros_uid = validar_conflitos_database_com_parceiros([croqui_uid_dup], pasta_parc)
    assert any("Promovido00001" in e and "mesma PR" in e for e in erros_uid)

    croqui_perto = _escrever_croqui_e7(
        pasta_db,
        "br_mg_pedra_vizinha",
        uid="OutroUid000002",
        nome="Pedra Vizinha",
        lat_e7=-202504000,
        lon_e7=-438000000,
        publicar=True,
    )
    erros_perto = validar_conflitos_database_com_parceiros([croqui_perto], pasta_parc)
    assert any("200" in e and "Promovido00001" in e for e in erros_perto)

    _escrever_yaml_parceiro(pasta_parc, "dapraescalar.yaml", "picos: []\n")
    assert validar_conflitos_database_com_parceiros([croqui_uid_dup], pasta_parc) == []


def test_validar_conflitos_database_ignora_parceiros_vazio_rascunho_e_croqui_distante(
    tmp_path: Path,
) -> None:
    """Ignora parceiros ausente/vazio, pastas sem croqui.yaml, rascunhos e croquis distantes."""
    pasta_db = tmp_path / "database"
    pasta_db.mkdir()
    (pasta_db / "pasta_sem_yaml").mkdir()
    croqui_rascunho = _escrever_croqui_e7(
        pasta_db,
        "br_rs_rascunho_perto",
        uid="CroquiRasc0001",
        nome="Rascunho RS",
        lat_e7=-293800000,
        lon_e7=-508700000,
        publicar=False,
    )
    croqui_longe = _escrever_croqui_e7(
        pasta_db,
        "br_mg_longe",
        uid="CroquiLonge001",
        nome="Longe MG",
        lat_e7=-193400000,
        lon_e7=-436100000,
        publicar=True,
    )

    assert validar_conflitos_database_com_parceiros([croqui_longe], tmp_path / "parc_ausente") == []
    parc_vazio = tmp_path / "parc_vazio"
    parc_vazio.mkdir()
    assert validar_conflitos_database_com_parceiros([croqui_longe], parc_vazio) == []

    parc_misto = tmp_path / "parc_misto"
    _escrever_yaml_parceiro(parc_misto, "nao_dict.yaml", "- x\n")
    _escrever_yaml_parceiro(
        parc_misto,
        "parceiro.yaml",
        """picos:
  - nao_dict
  - uid: SemCoord000001
  - uid: LongeParc00001
    nome: Longe
    cidade: Gramado
    estado: RS
    pais_iso2: BR
    latitude: -29.38
    longitude: -50.87
    altitude_m: 830.0
""",
    )
    assert (
        validar_conflitos_database_com_parceiros(
            [pasta_db / "pasta_sem_yaml", croqui_rascunho, croqui_longe], parc_misto
        )
        == []
    )


def test_carregar_referencias_database_ignora_entradas_invalidas_e_nav_vazio(
    tmp_path: Path,
) -> None:
    """Ignora database/ ausente, arquivos soltos, pastas sem croqui.yaml, coordenadas não-E7 e nav vazio."""
    assert carregar_referencias_database(tmp_path / "db_inexistente").croquis == ()

    pasta_db = tmp_path / "database"
    pasta_db.mkdir()
    (pasta_db / "solto.txt").write_text("ignorar\n", encoding="utf-8")
    (pasta_db / "pasta_sem_yaml").mkdir()
    pasta_lista = pasta_db / "croqui_lista"
    pasta_lista.mkdir()
    (pasta_lista / "croqui.yaml").write_text("- item\n", encoding="utf-8")

    pasta_borda = pasta_db / "croqui_borda"
    pasta_borda.mkdir()
    (pasta_borda / "croqui.yaml").write_text(
        f"{CABECALHO_ODBL}"
        "uid: CroquiBorda001\n"
        "id: croqui_borda\n"
        "nome: Borda\n"
        "localizacao:\n  latitude: -20.5\n  longitude: -43.5\n"
        "mapa_navegacao:\n  caminho: nav_vazio.yaml\n",
        encoding="utf-8",
    )
    (pasta_borda / "nav_vazio.yaml").write_text("", encoding="utf-8")
    (pasta_borda / "notas.md").write_text("Texto sem frontmatter\n", encoding="utf-8")

    pasta_nav_ausente = pasta_db / "croqui_nav_ausente"
    pasta_nav_ausente.mkdir()
    (pasta_nav_ausente / "croqui.yaml").write_text(
        f"{CABECALHO_ODBL}"
        "uid: CroquiNavAus01\n"
        "id: croqui_nav_ausente\n"
        "nome: Nav Ausente\n"
        "mapa_navegacao:\n  caminho: nav_inexistente.yaml\n",
        encoding="utf-8",
    )

    refs = carregar_referencias_database(pasta_db)
    assert len(refs.croquis) == 2
    assert all(c.latitude is None for c in refs.croquis)


def test_integracao_carregar_referencias_database_real_repositorio() -> None:
    """Lê a pasta `database/` real do repositório convertendo E7 para graus sem erro."""
    raiz = Path(__file__).resolve().parent.parent
    pasta_db = raiz / "database"
    if not pasta_db.is_dir():
        pytest.skip("Diretório database/ ausente no checkout.")

    refs = carregar_referencias_database(pasta_db)
    assert len(refs.uids_globais) > 50
    publicados = [c for c in refs.croquis if c.publicar_croqui]
    assert len(publicados) >= 30
    for c in publicados:
        assert c.latitude is not None and -90.0 <= c.latitude <= 90.0
        assert c.longitude is not None and -180.0 <= c.longitude <= 180.0


# ---------------------------------------------------------------------------
# Diff incremental Git (--base-ref) e subcomandos CLI
# ---------------------------------------------------------------------------


def test_identificar_uids_alterados_contra_base_git_detecta_novos_e_mudancas_espaciais(
    tmp_path: Path,
) -> None:
    """Seleciona apenas UIDs novos ou com lat/lon/altitude alterados contra a branch base Git."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Teste"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@aresta.local"], cwd=repo, check=True)

    (repo / "parceiros").mkdir()
    (repo / "parceiros" / "README.md").write_text("# Parceiros\n", encoding="utf-8")
    _escrever_yaml_parceiro(repo / "parceiros", "ruim.yaml", "- lista\n")
    _escrever_yaml_parceiro(
        repo / "parceiros",
        "dapraescalar.yaml",
        """picos:
  - nao_dict
  - uid: SemAltBase0001
  - uid: Estavel0000001
    nome: Estável
    cidade: Betim
    estado: MG
    pais_iso2: BR
    latitude: -19.95
    longitude: -44.20
    altitude_m: 850.0
  - uid: Alterado000002
    nome: Alterado
    cidade: Betim
    estado: MG
    pais_iso2: BR
    latitude: -19.96
    longitude: -44.21
    altitude_m: 860.0
""",
    )
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-s", "-m", "base"], cwd=repo, check=True, capture_output=True)
    (repo / "parceiros" / "ruim.yaml").unlink()

    _escrever_yaml_parceiro(
        repo / "parceiros",
        "dapraescalar.yaml",
        """picos:
  - uid: Estavel0000001
    nome: Estável Renomeado
    cidade: Betim
    estado: MG
    pais_iso2: BR
    latitude: -19.95
    longitude: -44.20
    altitude_m: 850.0
  - uid: Alterado000002
    nome: Alterado
    cidade: Betim
    estado: MG
    pais_iso2: BR
    latitude: -19.96
    longitude: -44.21
    altitude_m: 910.0
  - uid: Novo0000000003
    nome: Novo Pico
    cidade: Betim
    estado: MG
    pais_iso2: BR
    latitude: -19.97
    longitude: -44.22
    altitude_m: 880.0
""",
    )

    assert identificar_uids_alterados_contra_base(
        repo / "parceiros", "main", diretorio_repo=repo
    ) == {"Alterado000002", "Novo0000000003"}
    assert (
        identificar_uids_alterados_contra_base(
            tmp_path / "fora_repo_inexistente", "main", diretorio_repo=repo
        )
        == set()
    )


def test_identificar_uids_alterados_falha_explicitamente_em_ref_git_inexistente(
    tmp_path: Path,
) -> None:
    """Falha com RuntimeError quando `--base-ref` não existe no repositório (nunca silencia)."""
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Teste"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@aresta.local"], cwd=repo, check=True)
    (repo / "a.txt").write_text("x\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-s", "-m", "init"], cwd=repo, check=True, capture_output=True)

    with pytest.raises(RuntimeError, match="não encontrada"):
        identificar_uids_alterados_contra_base(
            repo / "parceiros", "origin/ref_inexistente", diretorio_repo=repo
        )


def test_cli_validar_retorna_exit_10_para_dados_invalidos(tmp_path: Path) -> None:
    """Dados inválidos encerram a CLI com CODIGO_SAIDA_RECUSA_VALIDACAO (10)."""
    pasta_db = tmp_path / "database"
    pasta_db.mkdir()
    pasta_parc = tmp_path / "parceiros"
    _escrever_yaml_parceiro(pasta_parc, "dapraescalar.yaml", "picos:\n  - uid: ruim\n")

    rc = executar_cli(
        [
            "validar",
            "--parceiros",
            str(pasta_parc),
            "--database",
            str(pasta_db),
            "--no-verificar-srtm",
        ]
    )
    assert rc == CODIGO_SAIDA_RECUSA_VALIDACAO


def test_cli_validar_retorna_exit_2_e_aciona_reportador_em_falha_http_srtm(tmp_path: Path) -> None:
    """Erro HTTP 503 no Terrarium encerra com exit code 2 ([ERRO_INTERNO_CI]) e aciona reportador."""
    pasta_db = tmp_path / "database"
    pasta_db.mkdir()
    pasta_parc = tmp_path / "parceiros"
    _escrever_yaml_parceiro(
        pasta_parc,
        "dapraescalar.yaml",
        """picos:
  - uid: PicoCli0000001
    nome: Pico CLI
    cidade: Ouro Preto
    estado: MG
    pais_iso2: BR
    latitude: -20.38
    longitude: -43.50
    altitude_m: 1100.0
""",
    )
    terrarium_falha = ClienteTerrariumFake(cota_constante=1100.0)
    tx, ty = coordenada_para_tile_xy(-20.38, -43.50, terrarium_falha.zoom)
    terrarium_falha.enfileirar_erro_tile(terrarium_falha.zoom, tx, ty, 503)

    erros_reportados: list[Exception] = []
    rc = executar_cli(
        ["validar", "--parceiros", str(pasta_parc), "--database", str(pasta_db)],
        amostrador_elevacao=AmostradorElevacaoTerrarium(cliente=terrarium_falha),
        reportador_erro=erros_reportados.append,
    )
    assert rc == CODIGO_SAIDA_ERRO_INTERNO
    assert len(erros_reportados) == 1

    # Também retorna exit 2 sem reportador injetado (caminho padrão do CI)
    terrarium_falha.enfileirar_erro_tile(terrarium_falha.zoom, tx, ty, 502)
    rc_sem_rep = executar_cli(
        ["validar", "--parceiros", str(pasta_parc), "--database", str(pasta_db)],
        amostrador_elevacao=AmostradorElevacaoTerrarium(cliente=terrarium_falha),
    )
    assert rc_sem_rep == CODIGO_SAIDA_ERRO_INTERNO


def test_cli_validar_com_base_ref_imprime_aviso_de_rascunho_e_retorna_zero(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Subcomando validar com `--base-ref` aprova com exit 0 e imprime avisos de rascunho no stdout."""
    repo_cli = tmp_path / "repo_cli"
    repo_cli.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_cli, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Teste"], cwd=repo_cli, check=True)
    subprocess.run(["git", "config", "user.email", "t@aresta.local"], cwd=repo_cli, check=True)
    _escrever_yaml_parceiro(
        repo_cli / "parceiros",
        "dapraescalar.yaml",
        """picos:
  - uid: CliBase0000001
    nome: Pico Base
    cidade: Betim
    estado: MG
    pais_iso2: BR
    latitude: -19.95
    longitude: -44.20
    altitude_m: 850.0
""",
    )
    subprocess.run(["git", "add", "."], cwd=repo_cli, check=True)
    subprocess.run(
        ["git", "commit", "-s", "-m", "init"], cwd=repo_cli, check=True, capture_output=True
    )

    db_aviso = tmp_path / "db_aviso"
    _escrever_croqui_e7(
        db_aviso,
        "br_mg_rasc_aviso",
        uid="RascAviso00001",
        nome="Rascunho Aviso",
        lat_e7=-199501000,
        lon_e7=-442000000,
        publicar=None,
    )
    rc = executar_cli(
        [
            "validar",
            "--parceiros",
            str(repo_cli / "parceiros"),
            "--database",
            str(db_aviso),
            "--base-ref",
            "main",
        ],
        amostrador_elevacao=AmostradorElevacaoTerrarium(ClienteTerrariumFake(cota_constante=860.0)),
        diretorio_repo=repo_cli,
    )
    assert rc == 0
    assert "AVISO:" in capsys.readouterr().out


def test_cli_preencher_altitudes_e_compilar_sem_manifesto(tmp_path: Path) -> None:
    """Exercita subcomandos CLI `preencher-altitudes` e `compilar --no-atualizar-manifesto`."""
    pasta_db = tmp_path / "db_cli"
    pasta_db.mkdir()
    arq_preencher = _escrever_yaml_parceiro(
        tmp_path / "cli_preencher",
        "dapraescalar.yaml",
        """picos:
  - uid: CliPre00000001
    nome: Pico CLI Pre
    cidade: Betim
    estado: MG
    pais_iso2: BR
    latitude: -19.95
    longitude: -44.20
""",
    )
    rc_pre = executar_cli(
        ["preencher-altitudes", str(arq_preencher)],
        amostrador_elevacao=AmostradorElevacaoTerrarium(ClienteTerrariumFake(cota_constante=860.0)),
    )
    assert rc_pre == 0

    gen_sem_man = tmp_path / "gen_cli_sem_man"
    rc_comp = executar_cli(
        [
            "compilar",
            "--parceiros",
            str(arq_preencher.parent),
            "--database",
            str(pasta_db),
            "--output-dir",
            str(gen_sem_man),
            "--no-atualizar-manifesto",
        ]
    )
    assert rc_comp == 0
    assert (gen_sem_man / ARQUIVO_CATALOGO_PARCEIROS).is_file()
    assert not (gen_sem_man / "arquivos_serving.yaml").exists()


# ---------------------------------------------------------------------------
# Jornada ponta a ponta (caminho real de produção)
# ---------------------------------------------------------------------------


@contextmanager
def _servidor_purga_loopback() -> Iterator[tuple[str, list[dict[str, Any]]]]:
    requisicoes: list[dict[str, Any]] = []

    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            tam = int(self.headers.get("Content-Length", "0"))
            corpo = self.rfile.read(tam) if tam > 0 else b""
            requisicoes.append({"path": self.path, "body": json.loads(corpo.decode("utf-8"))})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"success": true}')

        def log_message(self, format: str, *args: Any) -> None:
            del format, args

    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    porta = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        yield f"http://127.0.0.1:{porta}", requisicoes
    finally:
        srv.shutdown()
        srv.server_close()
        t.join(timeout=2)


def test_jornada_ponta_a_ponta_parceiros_ate_serving_r2_e_purga_cdn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Jornada E2E real: YAML ODbL + DB E7 -> validação SRTM -> compilação -> R2 -> purga CDN -> leitura binária."""
    pasta_db = tmp_path / "database"
    pasta_parc = tmp_path / "parceiros"
    dir_gen = tmp_path / "generated"
    dir_gen.mkdir()

    _escrever_croqui_e7(
        pasta_db,
        "br_go_caldas_novas_atlantida",
        uid="nLi2reFD2tK41e",
        nome="Atlântida",
        lat_e7=-177097617,
        lon_e7=-484926283,
        publicar=True,
    )
    _escrever_yaml_parceiro(
        pasta_parc,
        "dapraescalar.yaml",
        """origem: dapraescalar
picos:
  - uid: JornadaPico001
    nome: Pedra do Baú
    cidade: São Bento do Sapucaí
    estado: SP
    pais_iso2: BR
    latitude: -22.6881
    longitude: -45.6594
    altitude_m: 1950.0
""",
    )
    (dir_gen / "indice.binarypb").write_bytes(b"indice-bin")
    (dir_gen / "arquivos_serving.yaml").write_text(
        "arquivos:\n- caminho_relativo: indice.binarypb\n  checksum_sha256: h_ind\n",
        encoding="utf-8",
    )

    terrarium = ClienteTerrariumFake(cota_constante=1930.0)
    assert (
        executar_cli(
            ["validar", "--parceiros", str(pasta_parc), "--database", str(pasta_db)],
            amostrador_elevacao=AmostradorElevacaoTerrarium(cliente=terrarium),
        )
        == 0
    )
    assert (
        executar_cli(
            [
                "compilar",
                "--parceiros",
                str(pasta_parc),
                "--database",
                str(pasta_db),
                "--output-dir",
                str(dir_gen),
            ]
        )
        == 0
    )

    monkeypatch.setenv("R2_BUCKET", "aresta-serving")
    monkeypatch.setenv("CLOUDFLARE_ZONE_ID", "zona-e2e")
    monkeypatch.setenv("CLOUDFLARE_CACHE_PURGE_API_TOKEN", "tok-e2e")
    monkeypatch.delenv("VITRINE_CACHE_PURGE_TOKEN", raising=False)

    fake_r2 = ClienteR2Fake()
    with _servidor_purga_loopback() as (url_cf, reqs_cf):
        deployer = Deployer(
            generated_dir=dir_gen,
            db_version="v4",
            cliente_s3=fake_r2,
            purger=CloudflarePurger(url_api_cloudflare=url_cf),
            executor_git=lambda _cmd: None,
            sincronizador_d1=lambda **_kw: None,
        )
        deployer.execute()

    bytes_r2 = fake_r2.obter_conteudo("aresta-serving", "v4/picos_parceiros.binarypb")
    assert bytes_r2 is not None
    catalogo = picos_parceiros_pb2.CatalogoPicosParceiros()
    catalogo.ParseFromString(bytes_r2)
    assert len(catalogo.picos) == 1
    assert catalogo.picos[0].uid == "JornadaPico001"
    assert catalogo.picos[0].origem == "dapraescalar"
    assert catalogo.picos[0].altitude_m == pytest.approx(1950.0)

    assert len(reqs_cf) == 1
    assert (
        "https://serving.arestaclimb.com/v4/picos_parceiros.binarypb" in reqs_cf[0]["body"]["files"]
    )
