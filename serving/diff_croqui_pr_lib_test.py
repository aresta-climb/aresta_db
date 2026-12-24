# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Testes comportamentais para a biblioteca de diff semântico e visual de croquis em Pull Requests."""

from pathlib import Path

from PIL import Image

from aresta_api.proto.generated import croqui_pb2
from serving.diff_croqui_pr_lib import MarcadorLinhaVisual, calcular_diff_pull_request


def _criar_imagem_webp(caminho: Path, largura: int, altura: int, cor: tuple[int, int, int]) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    imagem = Image.new("RGB", (largura, altura), color=cor)
    imagem.save(caminho, format="WEBP")


def _salvar_croqui_compilado(diretorio_raiz: Path, croqui: croqui_pb2.Croqui) -> Path:
    pasta_croqui = diretorio_raiz / croqui.id
    pasta_croqui.mkdir(parents=True, exist_ok=True)
    caminho_pb = pasta_croqui / "compilado.binarypb"
    caminho_pb.write_bytes(croqui.SerializeToString())
    return pasta_croqui


def test_classifica_croqui_ausente_na_base_como_novo_e_contabiliza_entidades(
    tmp_path: Path,
) -> None:
    """Dado um croqui que não existe na branch base, deve classificá-lo como novo e listar suas entidades."""
    dir_base = tmp_path / "base"
    dir_pr = tmp_path / "pr"
    dir_base.mkdir()
    dir_pr.mkdir()

    croqui = croqui_pb2.Croqui(
        id="serra_cipo",
        uid="uid_croqui_cipo",
        nome="Serra do Cipó",
        cidade="Santana do Riacho",
        estado="MG",
        caminho_thumbnail="imagens/thumb.webp",
    )
    _criar_imagem_webp(dir_pr / "serra_cipo" / "imagens" / "thumb.webp", 200, 150, (20, 40, 60))
    _criar_imagem_webp(
        dir_pr / "serra_cipo" / "imagens" / "mapa_setor.webp", 800, 600, (90, 90, 90)
    )
    croqui.arquivos_externos.add(caminho="imagens/thumb.webp", checksum_sha256="sha_thumb_novo")
    croqui.arquivos_externos.add(caminho="imagens/mapa_setor.webp", checksum_sha256="sha_mapa_novo")

    grupo = croqui.setores_ou_grupos.add().grupo.conteudo
    grupo.uid = "uid_grupo_1"
    grupo.nome = "Grupo Grande"

    setor = grupo.setores.add().conteudo
    setor.uid = "uid_setor_1"
    setor.nome = "Setor Fenda"

    mapa = setor.mapas.add(
        caminho_imagem_mapa="imagens/mapa_setor.webp",
        largura_mapa=800,
        altura_mapa=600,
    )
    ponto = mapa.pontos_de_interesse.add(uid="uid_ponto_1", rotulo="1")
    ponto.circulo.x = 120
    ponto.circulo.y = 240
    ponto.circulo.raio = 14

    via = setor.escaladas.add(uid="uid_via_1")
    via.via_esportiva.nome = "Fenda Central"
    via.via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_6SUP
    via.via_esportiva.extensao = 25

    _salvar_croqui_compilado(dir_pr, croqui)

    resumo = calcular_diff_pull_request(dir_base=dir_base, dir_pr=dir_pr)

    assert len(resumo.croquis) == 1
    diff_croqui = resumo.croquis[0]
    assert diff_croqui.id_croqui == "serra_cipo"
    assert diff_croqui.status == "novo"
    assert resumo.total_setores_adicionados == 1
    assert resumo.total_escaladas_adicionadas == 1
    assert resumo.total_mapas_alterados == 1
    assert len(diff_croqui.imagens) == 2
    assert all(img.status == "adicionado" for img in diff_croqui.imagens)
    assert diff_croqui.arquivos_base_copiados == []


def test_pareia_entidades_por_uid_detectando_renomeacoes_e_edicoes_de_campos(
    tmp_path: Path,
) -> None:
    """Dado um croqui modificado mantendo o mesmo UID nas entidades, deve pareá-las como modificadas."""
    dir_base = tmp_path / "base"
    dir_pr = tmp_path / "pr"
    dir_base.mkdir()
    dir_pr.mkdir()

    # Estado Base
    croqui_base = croqui_pb2.Croqui(
        id="ouro_preto",
        uid="uid_op",
        nome="Ouro Preto",
        cidade="Ouro Preto",
        estado="MG",
        resumo="Texto antigo do croqui.",
    )
    grupo_base_rem = croqui_base.setores_ou_grupos.add().grupo.conteudo
    grupo_base_rem.uid = "uid_grupo_rem"
    grupo_base_rem.nome = "Grupo Removido"
    setor_rem = grupo_base_rem.setores.add().conteudo
    setor_rem.uid = "uid_setor_rem"
    setor_rem.nome = "Setor Removido"

    grupo_base_mod = croqui_base.setores_ou_grupos.add().grupo.conteudo
    grupo_base_mod.uid = "uid_grupo_mod"
    grupo_base_mod.nome = "Grupo Antigo"
    grupo_base_mod.caminho_imagem_capa = "imagens/capa_grupo.webp"
    grupo_base_mod.mapas.add(
        caminho_imagem_mapa="imagens/mapa_grupo_rem.webp", largura_mapa=400, altura_mapa=300
    )

    setor_base = croqui_base.setores_ou_grupos.add().setor.conteudo
    setor_base.uid = "uid_setor_andorinhas"
    setor_base.nome = "Parede Antiga"
    setor_base.descricao = "Acesso pela trilha velha."
    setor_base.mapas.add(
        caminho_imagem_mapa="imagens/mapa_estatico.webp", largura_mapa=600, altura_mapa=400
    )

    via_esportiva_base = setor_base.escaladas.add(uid="uid_esc_1")
    via_esportiva_base.via_esportiva.nome = "Via do Sol"
    via_esportiva_base.via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_6
    via_esportiva_base.via_esportiva.extensao = 20
    via_esportiva_base.via_esportiva.quantidade_protecoes_intermediarias = 6
    via_esportiva_base.via_esportiva.conquistadores.extend(["João"])
    via_esportiva_base.via_esportiva.descricao = "Beta antigo."

    boulder_base = setor_base.escaladas.add(uid="uid_boulder_mod")
    boulder_base.boulder.nome = "Bloco Antigo"
    boulder_base.boulder.dificuldade = croqui_pb2.GrauBoulder.V3

    boulder_removido = setor_base.escaladas.add(uid="uid_boulder_rem")
    boulder_removido.boulder.nome = "Bloco Perdido"
    boulder_removido.boulder.dificuldade = croqui_pb2.GrauBoulder.V2

    via_movel_base = setor_base.escaladas.add(uid="uid_movel_1")
    via_movel_base.via_movel.nome = "Diedro Clássico"
    via_movel_base.via_movel.dificuldade = croqui_pb2.GrauVia.BR_5SUP
    via_movel_base.via_movel.protecoes_moveis = "1 jogo de Camalot"

    _salvar_croqui_compilado(dir_base, croqui_base)

    # Estado PR
    croqui_pr = croqui_pb2.Croqui(
        id="ouro_preto",
        uid="uid_op",
        nome="Ouro Preto Revisado",
        cidade="Ouro Preto",
        estado="MG",
        resumo="Texto atualizado do croqui.",
    )
    croqui_pr.mapas_gerais.conteudo.mapas.add(
        caminho_imagem_mapa="imagens/mapa_geral.webp", largura_mapa=500, altura_mapa=400
    )

    grupo_pr_mod = croqui_pr.setores_ou_grupos.add().grupo.conteudo
    grupo_pr_mod.uid = "uid_grupo_mod"
    grupo_pr_mod.nome = "Grupo Renomeado"
    grupo_pr_mod.caminho_imagem_capa = "imagens/capa_grupo.webp"

    setor_pr = croqui_pr.setores_ou_grupos.add().setor.conteudo
    setor_pr.uid = "uid_setor_andorinhas"
    setor_pr.nome = "Parede Principal"
    setor_pr.descricao = "Acesso pela trilha nova sinalizada."
    setor_pr.mapas.add(
        caminho_imagem_mapa="imagens/mapa_estatico.webp", largura_mapa=600, altura_mapa=400
    )

    via_esportiva_pr = setor_pr.escaladas.add(uid="uid_esc_1")
    via_esportiva_pr.via_esportiva.nome = "Via do Sol Nascente"
    via_esportiva_pr.via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_6SUP
    via_esportiva_pr.via_esportiva.extensao = 24
    via_esportiva_pr.via_esportiva.quantidade_protecoes_intermediarias = 8
    via_esportiva_pr.via_esportiva.conquistadores.extend(["João", "Maria"])
    via_esportiva_pr.via_esportiva.descricao = "Beta revisado com crux no teto."
    via_esportiva_pr.mapas.add(
        caminho_imagem_mapa="imagens/mapa_detalhe_via.webp", largura_mapa=300, altura_mapa=300
    )

    boulder_pr = setor_pr.escaladas.add(uid="uid_boulder_mod")
    boulder_pr.boulder.nome = "Bloco Novo"
    boulder_pr.boulder.dificuldade = croqui_pb2.GrauBoulder.V4

    via_movel_pr = setor_pr.escaladas.add(uid="uid_movel_1")
    via_movel_pr.via_movel.nome = "Diedro Clássico"
    via_movel_pr.via_movel.dificuldade = croqui_pb2.GrauVia.BR_5SUP
    via_movel_pr.via_movel.protecoes_moveis = "1 jogo de Camalot #0.5 a #3"

    via_mult_nova = setor_pr.escaladas.add(uid="uid_mult_nova")
    via_mult_nova.via_multiplas_enfiadas.nome = "Parede Infinita"
    via_mult_nova.via_multiplas_enfiadas.dificuldade_maxima = croqui_pb2.GrauVia.BR_7A
    via_mult_nova.via_multiplas_enfiadas.comprimento_total = 120
    via_mult_nova.via_multiplas_enfiadas.numero_enfiadas = 4

    highline_novo = setor_pr.escaladas.add(uid="uid_high_novo")
    highline_novo.highline.nome = "Travessia dos Ventos"
    highline_novo.highline.distancia = 85
    highline_novo.highline.altura = 50

    _salvar_croqui_compilado(dir_pr, croqui_pr)

    resumo = calcular_diff_pull_request(
        dir_base=dir_base,
        dir_pr=dir_pr,
        ids_croquis=["ouro_preto"],
    )

    assert len(resumo.croquis) == 1
    diff_croqui = resumo.croquis[0]
    assert diff_croqui.status == "modificado"
    assert resumo.total_setores_modificados == 1
    assert resumo.total_setores_adicionados == 0
    assert resumo.total_setores_removidos == 1
    assert resumo.total_escaladas_modificadas == 3
    assert resumo.total_escaladas_adicionadas == 2
    assert resumo.total_escaladas_removidas == 1
    assert resumo.total_imagens_alteradas == 0

    entidades_por_uid = {e.uid: e for e in diff_croqui.entidades}
    diff_setor = entidades_por_uid["uid_setor_andorinhas"]
    assert diff_setor.status == "modificado"
    assert diff_setor.nome_antes == "Parede Antiga"
    assert diff_setor.nome_depois == "Parede Principal"

    diff_via = entidades_por_uid["uid_esc_1"]
    assert diff_via.status == "modificado"
    assert diff_via.nome_antes == "Via do Sol"
    assert diff_via.nome_depois == "Via do Sol Nascente"
    nomes_campos_via = {c.nome_campo: c for c in diff_via.alteracoes_campos}
    assert nomes_campos_via["Nome"].valor_antes == "Via do Sol"
    assert nomes_campos_via["Nome"].valor_depois == "Via do Sol Nascente"
    assert nomes_campos_via["Dificuldade"].valor_antes == "BR_6"
    assert nomes_campos_via["Dificuldade"].valor_depois == "BR_6SUP"
    assert nomes_campos_via["Extensão (m)"].valor_antes == "20"
    assert nomes_campos_via["Extensão (m)"].valor_depois == "24"
    assert nomes_campos_via["Descrição"].eh_markdown is True


def test_compara_mapas_pontos_de_interesse_e_copia_imagens_modificadas_para_pasta_base(
    tmp_path: Path,
) -> None:
    """Dado um croqui com mapas e imagens alteradas, deve calcular o diff geométrico e copiar imagens base modificadas/removidas."""
    dir_base = tmp_path / "base"
    dir_pr = tmp_path / "pr"
    dir_base.mkdir()
    dir_pr.mkdir()

    # Imagens na base
    _criar_imagem_webp(
        dir_base / "cipo" / "imagens" / "mapa_inalterado.webp", 1000, 800, (50, 50, 50)
    )
    _criar_imagem_webp(
        dir_base / "cipo" / "imagens" / "mapa_cortado.webp", 1000, 800, (100, 40, 40)
    )
    _criar_imagem_webp(dir_base / "cipo" / "imagens" / "capa_setor.webp", 600, 400, (30, 80, 30))
    _criar_imagem_webp(dir_base / "cipo" / "imagens" / "foto_removida.webp", 400, 300, (80, 80, 10))
    _criar_imagem_webp(dir_base / "thumbnails" / "cipo.webp", 300, 200, (10, 20, 30))

    # Imagens na PR (mapa_inalterado é idêntico; mapa_cortado e capa_setor e thumbnail mudaram; foto_md_nova adicionada)
    _criar_imagem_webp(
        dir_pr / "cipo" / "imagens" / "mapa_inalterado.webp", 1000, 800, (50, 50, 50)
    )
    _criar_imagem_webp(dir_pr / "cipo" / "imagens" / "mapa_cortado.webp", 900, 700, (120, 60, 60))
    _criar_imagem_webp(dir_pr / "cipo" / "imagens" / "capa_setor.webp", 600, 400, (40, 120, 40))
    _criar_imagem_webp(dir_pr / "cipo" / "imagens" / "foto_md_nova.webp", 500, 350, (90, 20, 90))
    _criar_imagem_webp(dir_pr / "thumbnails" / "cipo.webp", 300, 200, (99, 88, 77))

    # Croqui Base
    croqui_base = croqui_pb2.Croqui(id="cipo", uid="uid_cipo", nome="Cipó")
    croqui_base.arquivos_externos.add(
        caminho="imagens/mapa_inalterado.webp", checksum_sha256="sha_m1_igual"
    )
    croqui_base.arquivos_externos.add(
        caminho="imagens/mapa_cortado.webp", checksum_sha256="sha_m2_antigo"
    )
    croqui_base.arquivos_externos.add(
        caminho="imagens/capa_setor.webp", checksum_sha256="sha_capa_antiga"
    )
    croqui_base.arquivos_externos.add(
        caminho="imagens/foto_removida.webp", checksum_sha256="sha_foto_rem"
    )

    setor_b = croqui_base.setores_ou_grupos.add().setor.conteudo
    setor_b.uid = "uid_s1"
    setor_b.nome = "Setor 1"
    setor_b.caminho_imagem_capa = "imagens/capa_setor.webp"
    setor_b.descricao = "Veja ![Foto](imagens/foto_removida.webp)"

    mapa1_b = setor_b.mapas.add(
        caminho_imagem_mapa="imagens/mapa_inalterado.webp",
        largura_mapa=1000,
        altura_mapa=800,
    )
    p_movido_b = mapa1_b.pontos_de_interesse.add(uid="p_movido", rotulo="1")
    p_movido_b.circulo.x = 100
    p_movido_b.circulo.y = 200
    p_movido_b.circulo.raio = 12

    p_removido_b = mapa1_b.pontos_de_interesse.add(uid="p_rem", rotulo="2")
    p_removido_b.quadrado.x = 300
    p_removido_b.quadrado.y = 400
    p_removido_b.quadrado.lado = 20

    p_linha_b = mapa1_b.pontos_de_interesse.add(uid="p_linha", rotulo="L1")
    p_linha_b.linha.espessura = 3
    p_linha_b.linha.compilado.caminho_svg = "M 10 10 L 50 50"

    mapa2_b = setor_b.mapas.add(
        caminho_imagem_mapa="imagens/mapa_cortado.webp",
        largura_mapa=1000,
        altura_mapa=800,
    )
    p_pol_b = mapa2_b.pontos_de_interesse.add(uid="p_pol", rotulo="P")
    p_pol_b.poligono.coordenadas.extend([10, 20, 30, 40, 50, 60])

    _salvar_croqui_compilado(dir_base, croqui_base)

    # Croqui PR
    croqui_pr = croqui_pb2.Croqui(id="cipo", uid="uid_cipo", nome="Cipó")
    croqui_pr.arquivos_externos.add(
        caminho="imagens/mapa_inalterado.webp", checksum_sha256="sha_m1_igual"
    )
    croqui_pr.arquivos_externos.add(
        caminho="imagens/mapa_cortado.webp", checksum_sha256="sha_m2_novo"
    )
    croqui_pr.arquivos_externos.add(
        caminho="imagens/capa_setor.webp", checksum_sha256="sha_capa_nova"
    )
    croqui_pr.arquivos_externos.add(
        caminho="imagens/foto_md_nova.webp", checksum_sha256="sha_foto_nova"
    )

    setor_p = croqui_pr.setores_ou_grupos.add().setor.conteudo
    setor_p.uid = "uid_s1"
    setor_p.nome = "Setor 1"
    setor_p.caminho_imagem_capa = "imagens/capa_setor.webp"
    setor_p.descricao = "Veja ![Foto Nova](imagens/foto_md_nova.webp)"

    mapa1_p = setor_p.mapas.add(
        caminho_imagem_mapa="imagens/mapa_inalterado.webp",
        largura_mapa=1000,
        altura_mapa=800,
    )
    p_movido_p = mapa1_p.pontos_de_interesse.add(uid="p_movido", rotulo="1")
    p_movido_p.circulo.x = 150
    p_movido_p.circulo.y = 260
    p_movido_p.circulo.raio = 12

    p_adicionado_p = mapa1_p.pontos_de_interesse.add(uid="p_add", rotulo="3")
    p_adicionado_p.retangulo.x = 500
    p_adicionado_p.retangulo.y = 600
    p_adicionado_p.retangulo.comprimento = 40
    p_adicionado_p.retangulo.largura = 30

    p_linha_p = mapa1_p.pontos_de_interesse.add(uid="p_linha", rotulo="L1")
    p_linha_p.linha.espessura = 3
    p_linha_p.linha.compilado.caminho_svg = "M 10 10 L 80 90"

    mapa2_p = setor_p.mapas.add(
        caminho_imagem_mapa="imagens/mapa_cortado.webp",
        largura_mapa=900,
        altura_mapa=700,
    )
    p_pol_p = mapa2_p.pontos_de_interesse.add(uid="p_pol", rotulo="P")
    p_pol_p.poligono.coordenadas.extend([10, 20, 30, 40, 50, 60])

    _salvar_croqui_compilado(dir_pr, croqui_pr)

    resumo = calcular_diff_pull_request(dir_base=dir_base, dir_pr=dir_pr)
    diff_croqui = resumo.croquis[0]

    mapas_por_caminho = {m.caminho_imagem: m for m in diff_croqui.mapas}
    m1 = mapas_por_caminho["imagens/mapa_inalterado.webp"]
    assert m1.imagem_alterada is False
    assert m1.status == "modificado"
    pontos_m1 = {p.uid: p for p in m1.pontos}
    assert pontos_m1["p_movido"].status == "modificado"
    assert pontos_m1["p_movido"].ponto_antes is not None
    assert pontos_m1["p_movido"].ponto_depois is not None
    assert (pontos_m1["p_movido"].ponto_antes.x, pontos_m1["p_movido"].ponto_antes.y) == (100, 200)
    assert (pontos_m1["p_movido"].ponto_depois.x, pontos_m1["p_movido"].ponto_depois.y) == (
        150,
        260,
    )
    assert pontos_m1["p_rem"].status == "removido"
    assert pontos_m1["p_add"].status == "adicionado"
    assert pontos_m1["p_linha"].status == "modificado"

    m2 = mapas_por_caminho["imagens/mapa_cortado.webp"]
    assert m2.imagem_alterada is True
    assert m2.largura_antes == 1000
    assert m2.largura_depois == 900
    assert m2.caminho_imagem_base_relativo == "_base/cipo/imagens/mapa_cortado.webp"

    # Verifica cópia seletiva para _base/
    assert (dir_pr / "_base" / "cipo" / "imagens" / "mapa_cortado.webp").is_file()
    assert (dir_pr / "_base" / "cipo" / "imagens" / "capa_setor.webp").is_file()
    assert (dir_pr / "_base" / "cipo" / "imagens" / "foto_removida.webp").is_file()
    assert (dir_pr / "_base" / "cipo" / "thumbnails" / "cipo.webp").is_file()
    assert not (dir_pr / "_base" / "cipo" / "imagens" / "mapa_inalterado.webp").exists()


def test_detecta_escalada_migrada_entre_setores_e_desmembramento_de_conquistadores(
    tmp_path: Path,
) -> None:
    """Reproduz o cenário da PR #111: migração de via preservando UID e separação de conquistadores com vírgula."""
    dir_base = tmp_path / "base"
    dir_pr = tmp_path / "pr"
    dir_base.mkdir()
    dir_pr.mkdir()

    # Base: via CONFUSAO MENTAL e via PSICOSE no Setor das Treze
    croqui_base = croqui_pb2.Croqui(
        id="pedreira_gravata",
        uid="IueFHQqpIFT4cY",
        nome="Pedreira Dr. Gravatá",
        cidade="Betim",
        estado="MG",
    )
    grupo_b = croqui_base.setores_ou_grupos.add().grupo.conteudo
    grupo_b.uid = "QtxIGEyTkA9Q5c"
    grupo_b.nome = "Setores"
    setor_treze_b = grupo_b.setores.add().conteudo
    setor_treze_b.uid = "8SUSM2sgVKSevu"
    setor_treze_b.nome = "Setor das Treze"

    via_conf_b = setor_treze_b.escaladas.add(uid="TC8Wd0pa4YopiM")
    via_conf_b.via_esportiva.nome = "CONFUSAO MENTAL"
    via_conf_b.via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_7A
    via_conf_b.via_esportiva.conquistadores.append("Macena, Samuel")

    via_migrada_pura_b = setor_treze_b.escaladas.add(uid="sQsm7pQMj1n0ZP")
    via_migrada_pura_b.via_esportiva.nome = "PSICOSE"
    via_migrada_pura_b.via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_7B

    _salvar_croqui_compilado(dir_base, croqui_base)

    # PR: cria Setor do Palanque e migra ambas as vias (uma com desmembramento de conquistadores e outra pura)
    croqui_pr = croqui_pb2.Croqui(
        id="pedreira_gravata",
        uid="IueFHQqpIFT4cY",
        nome="Pedreira Dr. Gravatá",
        cidade="Betim",
        estado="MG",
    )
    grupo_p = croqui_pr.setores_ou_grupos.add().grupo.conteudo
    grupo_p.uid = "QtxIGEyTkA9Q5c"
    grupo_p.nome = "Setores"
    setor_treze_p = grupo_p.setores.add().conteudo
    setor_treze_p.uid = "8SUSM2sgVKSevu"
    setor_treze_p.nome = "Setor das Treze"

    setor_palanque_p = grupo_p.setores.add().conteudo
    setor_palanque_p.uid = "JORez2rgpIIxQa"
    setor_palanque_p.nome = "Setor do Palanque"

    via_conf_p = setor_palanque_p.escaladas.add(uid="TC8Wd0pa4YopiM")
    via_conf_p.via_esportiva.nome = "CONFUSAO MENTAL"
    via_conf_p.via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_7A
    via_conf_p.via_esportiva.conquistadores.extend(["Macena", "Samuel"])

    via_migrada_pura_p = setor_palanque_p.escaladas.add(uid="sQsm7pQMj1n0ZP")
    via_migrada_pura_p.via_esportiva.nome = "PSICOSE"
    via_migrada_pura_p.via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_7B

    _salvar_croqui_compilado(dir_pr, croqui_pr)

    resumo = calcular_diff_pull_request(dir_base=dir_base, dir_pr=dir_pr)
    assert resumo.total_setores_adicionados == 1
    assert resumo.total_escaladas_modificadas == 2
    assert resumo.total_escaladas_adicionadas == 0
    assert resumo.total_escaladas_removidas == 0

    por_uid = {e.uid: e for e in resumo.croquis[0].entidades}
    diff_conf = por_uid["TC8Wd0pa4YopiM"]
    assert diff_conf.status == "modificado"
    campos_conf = {c.nome_campo: c for c in diff_conf.alteracoes_campos}
    assert "Setor das Treze" in campos_conf["Setor"].valor_antes
    assert "Setor do Palanque" in campos_conf["Setor"].valor_depois
    assert campos_conf["Conquistadores"].valor_antes == '["Macena, Samuel"]'
    assert campos_conf["Conquistadores"].valor_depois == '["Macena", "Samuel"]'

    diff_pura = por_uid["sQsm7pQMj1n0ZP"]
    assert diff_pura.status == "modificado"
    assert [c.nome_campo for c in diff_pura.alteracoes_campos] == ["Setor"]


def test_detecta_migracao_de_setor_e_edicao_de_campos_complementares_de_escalada(
    tmp_path: Path,
) -> None:
    """Deve detectar setor migrado da raiz do Croqui para um Grupo e alterações em campos técnicos/betas de escalada."""
    dir_base = tmp_path / "base"
    dir_pr = tmp_path / "pr"
    dir_base.mkdir()
    dir_pr.mkdir()

    croqui_base = croqui_pb2.Croqui(id="lapinha", uid="uid_lap", nome="Gruta da Lapinha")
    grp_b = croqui_base.setores_ou_grupos.add().grupo.conteudo
    grp_b.uid = "uid_grp_lap"
    grp_b.nome = "Maciço Principal"

    setor_solto_b = croqui_base.setores_ou_grupos.add().setor.conteudo
    setor_solto_b.uid = "uid_setor_migravel"
    setor_solto_b.nome = "Setor Gruta"

    via_b = setor_solto_b.escaladas.add(uid="uid_via_comp")
    via_b.via_esportiva.nome = "Clássica"
    via_b.via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_6
    via_b.via_esportiva.quantidade_protecoes_parada = 2
    via_b.via_esportiva.data_abertura = "1998"

    _salvar_croqui_compilado(dir_base, croqui_base)

    # PR: setor_solto foi migrado para dentro de grp_p, e via teve parada, data_abertura, destaque e betas alterados
    croqui_pr = croqui_pb2.Croqui(id="lapinha", uid="uid_lap", nome="Gruta da Lapinha")
    grp_p = croqui_pr.setores_ou_grupos.add().grupo.conteudo
    grp_p.uid = "uid_grp_lap"
    grp_p.nome = "Maciço Principal"

    setor_migrado_p = grp_p.setores.add().conteudo
    setor_migrado_p.uid = "uid_setor_migravel"
    setor_migrado_p.nome = "Setor Gruta"

    via_p = setor_migrado_p.escaladas.add(uid="uid_via_comp")
    via_p.via_esportiva.nome = "Clássica"
    via_p.via_esportiva.dificuldade = croqui_pb2.GrauVia.BR_6
    via_p.via_esportiva.quantidade_protecoes_parada = 3
    via_p.via_esportiva.data_abertura = "1999"
    via_p.via_esportiva.destaque = True
    via_p.via_esportiva.exposicao = croqui_pb2.GrauExposicao.E2
    via_p.betas.add(url="https://youtube.com/watch?v=abc123")

    _salvar_croqui_compilado(dir_pr, croqui_pr)

    resumo = calcular_diff_pull_request(dir_base=dir_base, dir_pr=dir_pr)
    assert resumo.total_setores_modificados == 1
    assert resumo.total_escaladas_modificadas == 1

    por_uid = {e.uid: e for e in resumo.croquis[0].entidades}
    diff_setor = por_uid["uid_setor_migravel"]
    assert diff_setor.status == "modificado"
    campos_setor = {c.nome_campo: c for c in diff_setor.alteracoes_campos}
    assert campos_setor["Localização"].valor_antes == "Gruta da Lapinha"
    assert campos_setor["Localização"].valor_depois == "Gruta da Lapinha > Maciço Principal"

    diff_via = por_uid["uid_via_comp"]
    campos_via = {c.nome_campo: c for c in diff_via.alteracoes_campos}
    assert campos_via["Quantidade de Proteções na Parada"].valor_antes == "2"
    assert campos_via["Quantidade de Proteções na Parada"].valor_depois == "3"
    assert campos_via["Data de Abertura"].valor_antes == "1998"
    assert campos_via["Data de Abertura"].valor_depois == "1999"
    assert campos_via["É Destaque"].valor_depois == "True"
    assert campos_via["Grau de Exposição"].valor_depois == "E2"
    assert "youtube.com/watch?v=abc123" in campos_via["Betas da Escalada"].valor_depois


def test_calcular_diff_pull_request_suporta_anexos_pdf_em_arquivos_externos(
    tmp_path: Path,
) -> None:
    """
    Dado um croqui contendo arquivos PDF em `anexos/` indexados em `arquivos_externos`
    (um inalterado e outro modificado),
    quando `calcular_diff_pull_request` é executado,
    então não tenta decodificar PDFs como imagem raster no Pillow e registra peso em KB com dimensões 0x0.
    """
    dir_base = tmp_path / "base_pdf"
    dir_pr = tmp_path / "pr_pdf"

    anexo_igual_b = dir_base / "lenheiro" / "anexos" / "ficha_inalterada.pdf"
    anexo_igual_p = dir_pr / "lenheiro" / "anexos" / "ficha_inalterada.pdf"
    anexo_mod_b = dir_base / "lenheiro" / "anexos" / "termo_acesso.pdf"
    anexo_mod_p = dir_pr / "lenheiro" / "anexos" / "termo_acesso.pdf"
    for arq, conteudo in (
        (anexo_igual_b, b"%PDF-1.4 ficha original"),
        (anexo_igual_p, b"%PDF-1.4 ficha original"),
        (anexo_mod_b, b"%PDF-1.4 termo v1"),
        (anexo_mod_p, b"%PDF-1.4 termo v2 atualizado" * 80),
    ):
        arq.parent.mkdir(parents=True, exist_ok=True)
        arq.write_bytes(conteudo)

    croqui_base = croqui_pb2.Croqui(id="lenheiro", uid="uid_lenheiro01", nome="Serra do Lenheiro")
    croqui_base.arquivos_externos.add(
        caminho="anexos/ficha_inalterada.pdf", checksum_sha256="sha_pdf_igual"
    )
    croqui_base.arquivos_externos.add(
        caminho="anexos/termo_acesso.pdf", checksum_sha256="sha_pdf_v1"
    )
    _salvar_croqui_compilado(dir_base, croqui_base)

    croqui_pr = croqui_pb2.Croqui(id="lenheiro", uid="uid_lenheiro01", nome="Serra do Lenheiro")
    croqui_pr.arquivos_externos.add(
        caminho="anexos/ficha_inalterada.pdf", checksum_sha256="sha_pdf_igual"
    )
    croqui_pr.arquivos_externos.add(caminho="anexos/termo_acesso.pdf", checksum_sha256="sha_pdf_v2")
    _salvar_croqui_compilado(dir_pr, croqui_pr)

    resumo = calcular_diff_pull_request(dir_base=dir_base, dir_pr=dir_pr)
    assert len(resumo.croquis) == 1
    diffs_arq = resumo.croquis[0].imagens
    assert len(diffs_arq) == 1
    assert diffs_arq[0].caminho_relativo == "anexos/termo_acesso.pdf"
    assert diffs_arq[0].status == "modificado"
    assert (diffs_arq[0].largura_depois, diffs_arq[0].altura_depois) == (0, 0)
    assert diffs_arq[0].tamanho_kb_depois > 0.0


def test_extrai_marcadores_compilados_estilo_e_espessura_de_linha_e_detecta_alteracao_em_marcador(
    tmp_path: Path,
) -> None:
    """
    Dado um mapa com uma via desenhada em `LinhaTrajeto` contendo marcadores compilados
    (círculo identificador, seta direcional e parada final),
    quando o traçado SVG permanece igual mas o marcador muda na PR,
    então `calcular_diff_pull_request` preserva `estilo_linha`, `espessura_linha` e `marcadores_linha`
    e classifica o ponto e o mapa como modificados.
    """
    dir_base = tmp_path / "base_linha"
    dir_pr = tmp_path / "pr_linha"
    dir_base.mkdir()
    dir_pr.mkdir()

    def _criar_croqui(rotulo_circulo: str, incluir_seta: bool) -> croqui_pb2.Croqui:
        croqui = croqui_pb2.Croqui(id="covide", uid="uid_covide0001", nome="Setor Covide")
        setor = croqui.setores_ou_grupos.add().setor.conteudo
        setor.uid = "uid_setor00001"
        setor.nome = "Ala Aderência"
        mapa = setor.mapas.add(
            caminho_imagem_mapa="imagens/ala.webp",
            largura_mapa=2067,
            altura_mapa=1209,
        )
        ponto = mapa.pontos_de_interesse.add(uid="dnRFOqqnbCRxU1", rotulo="4", cor="#E6A800")
        ponto.linha.estilo = croqui_pb2.LinhaTrajeto.SOLIDO
        ponto.linha.espessura = 8
        ponto.linha.compilado.caminho_svg = "M 2005 835 L 1630 35"
        m1 = ponto.linha.compilado.marcadores.add(
            x=2005,
            y=835,
            tipo=croqui_pb2.NoTrajeto.CIRCULO_IDENTIFICADOR,
            rotulo=rotulo_circulo,
            raio=23,
            tamanho_fonte=30,
        )
        m1.angulo_graus_x100 = -13655
        if incluir_seta:
            ponto.linha.compilado.marcadores.add(
                x=1800,
                y=500,
                angulo_graus_x100=-9000,
                tipo=croqui_pb2.NoTrajeto.SETA_DIRECIONAL,
                raio=14,
            )
        ponto.linha.compilado.marcadores.add(
            x=1630,
            y=35,
            tipo=croqui_pb2.NoTrajeto.TOP_PARADA,
        )
        return croqui

    _salvar_croqui_compilado(dir_base, _criar_croqui(rotulo_circulo="4", incluir_seta=False))
    _salvar_croqui_compilado(dir_pr, _criar_croqui(rotulo_circulo="4A", incluir_seta=True))

    resumo = calcular_diff_pull_request(dir_base=dir_base, dir_pr=dir_pr)
    assert len(resumo.croquis) == 1
    mapa_diff = resumo.croquis[0].mapas[0]
    assert mapa_diff.status == "modificado"
    assert len(mapa_diff.pontos) == 1

    dp = mapa_diff.pontos[0]
    assert dp.status == "modificado"
    assert dp.ponto_depois is not None
    assert dp.ponto_depois.estilo_linha == "SOLIDO"
    assert dp.ponto_depois.espessura_linha == 8
    assert dp.ponto_depois.marcadores_linha == (
        MarcadorLinhaVisual(
            tipo="CIRCULO_IDENTIFICADOR",
            x=2005,
            y=835,
            rotulo="4A",
            raio=23,
            tamanho_fonte=30,
            angulo_graus_x100=-13655,
            cor="",
        ),
        MarcadorLinhaVisual(
            tipo="SETA_DIRECIONAL",
            x=1800,
            y=500,
            rotulo="",
            raio=14,
            tamanho_fonte=0,
            angulo_graus_x100=-9000,
            cor="",
        ),
        MarcadorLinhaVisual(
            tipo="TOP_PARADA",
            x=1630,
            y=35,
            rotulo="",
            raio=0,
            tamanho_fonte=0,
            angulo_graus_x100=0,
            cor="",
        ),
    )
    nomes_alteracoes = {a.nome_campo for a in dp.alteracoes_campos}
    assert "Marcadores" in nomes_alteracoes


def test_separa_pacotes_traducao_em_diff_dedicado_sem_classificar_como_imagem(
    tmp_path: Path,
) -> None:
    """Pacotes `traducoes/<locale>.binarypb` geram diff semântico detalhado por campo e nunca vão para `imagens`."""
    from aresta_api.proto.generated import traducao_croqui_pb2

    dir_base = tmp_path / "base"
    dir_pr = tmp_path / "pr"
    dir_base.mkdir()
    dir_pr.mkdir()

    # Base: en (será modificado) e fr (será removido)
    croqui_base = croqui_pb2.Croqui(
        id="cipo_trad",
        uid="uid_cipo_trad",
        nome="Cipó",
        resumo="Resumo original",
    )
    croqui_base.arquivos_externos.add(caminho="traducoes/en.binarypb", checksum_sha256="sha_en_v1")
    croqui_base.arquivos_externos.add(caminho="traducoes/fr.binarypb", checksum_sha256="sha_fr_v1")
    _salvar_croqui_compilado(dir_base, croqui_base)
    (dir_base / "cipo_trad" / "traducoes").mkdir(parents=True)

    pac_en_v1 = traducao_croqui_pb2.PacoteTraducaoCroqui(
        croqui_uid="uid_cipo_trad",
        idioma="en",
        idioma_original="pt-BR",
        precomputados=traducao_croqui_pb2.PrecomputadosTraducaoCroqui(
            origem_geral=traducao_croqui_pb2.OrigemTraducaoPacote.TOTALMENTE_IA,
            contem_traducao_desatualizada=False,
            total_campos_traduzidos=2,
        ),
    )
    pac_en_v1.entidades["uid_cipo_trad"].campos["resumo"] = "Old summary"
    pac_en_v1.entidades["uid_cipo_trad"].campos["paginas.regras.conteudo"] = "Unchanged rules"
    pac_en_v1.entidades["uid_removido"].campos["descricao"] = "Old removed pitch"
    (dir_base / "cipo_trad" / "traducoes" / "en.binarypb").write_bytes(
        pac_en_v1.SerializeToString(deterministic=True)
    )

    pac_fr_v1 = traducao_croqui_pb2.PacoteTraducaoCroqui(
        croqui_uid="uid_cipo_trad",
        idioma="fr",
        idioma_original="pt-BR",
        precomputados=traducao_croqui_pb2.PrecomputadosTraducaoCroqui(
            origem_geral=traducao_croqui_pb2.OrigemTraducaoPacote.TOTALMENTE_HUMANA,
            total_campos_traduzidos=1,
        ),
    )
    pac_fr_v1.entidades["uid_cipo_trad"].campos["resumo"] = "Résumé FR"
    (dir_base / "cipo_trad" / "traducoes" / "fr.binarypb").write_bytes(
        pac_fr_v1.SerializeToString(deterministic=True)
    )

    # PR: en (modificado com campo alterado, removido e adicionado) e ja (adicionado); fr removido
    croqui_pr = croqui_pb2.Croqui(
        id="cipo_trad",
        uid="uid_cipo_trad",
        nome="Cipó",
        resumo="Resumo original",
    )
    croqui_pr.arquivos_externos.add(caminho="traducoes/en.binarypb", checksum_sha256="sha_en_v2")
    croqui_pr.arquivos_externos.add(caminho="traducoes/ja.binarypb", checksum_sha256="sha_ja_v1")
    _salvar_croqui_compilado(dir_pr, croqui_pr)
    (dir_pr / "cipo_trad" / "traducoes").mkdir(parents=True)

    pac_en_v2 = traducao_croqui_pb2.PacoteTraducaoCroqui(
        croqui_uid="uid_cipo_trad",
        idioma="en",
        idioma_original="pt-BR",
        precomputados=traducao_croqui_pb2.PrecomputadosTraducaoCroqui(
            origem_geral=traducao_croqui_pb2.OrigemTraducaoPacote.MISTA_IA_E_HUMANA,
            contem_traducao_desatualizada=True,
            total_campos_traduzidos=2,
            total_campos_desatualizados=1,
        ),
    )
    pac_en_v2.entidades["uid_cipo_trad"].campos["resumo"] = "Updated English summary"
    pac_en_v2.entidades["uid_cipo_trad"].campos["paginas.regras.conteudo"] = "Unchanged rules"
    pac_en_v2.entidades["uid_novo"].campos["descricao"] = "New route description\nSecond line"
    (dir_pr / "cipo_trad" / "traducoes" / "en.binarypb").write_bytes(
        pac_en_v2.SerializeToString(deterministic=True)
    )

    pac_ja_v1 = traducao_croqui_pb2.PacoteTraducaoCroqui(
        croqui_uid="uid_cipo_trad",
        idioma="ja",
        idioma_original="pt-BR",
    )
    pac_ja_v1.entidades["uid_cipo_trad"].campos["resumo"] = "日本語の要約"
    (dir_pr / "cipo_trad" / "traducoes" / "ja.binarypb").write_bytes(
        pac_ja_v1.SerializeToString(deterministic=True)
    )

    resumo = calcular_diff_pull_request(dir_base=dir_base, dir_pr=dir_pr)
    assert len(resumo.croquis) == 1
    diff_croqui = resumo.croquis[0]
    assert diff_croqui.status == "modificado"
    assert diff_croqui.imagens == []
    assert resumo.total_imagens_alteradas == 0
    assert resumo.total_traducoes_alteradas == 3

    por_idioma = {t.idioma: t for t in diff_croqui.traducoes}
    assert por_idioma["en"].status == "modificado"
    assert por_idioma["en"].origem_geral == "MISTA_IA_E_HUMANA"
    assert por_idioma["en"].contem_traducao_desatualizada is True
    assert por_idioma["en"].campos_adicionados == 1
    assert por_idioma["en"].campos_modificados == 1
    assert por_idioma["en"].campos_removidos == 1
    assert len(por_idioma["en"].alteracoes_campos) == 3
    assert any("Cipó · Resumo (resumo)" == a.nome_campo for a in por_idioma["en"].alteracoes_campos)

    assert por_idioma["ja"].status == "adicionado"
    assert por_idioma["ja"].origem_geral == ""
    assert por_idioma["ja"].campos_adicionados == 1
    assert por_idioma["ja"].alteracoes_campos[0].valor_depois == "日本語の要約"

    assert por_idioma["fr"].status == "removido"
    assert por_idioma["fr"].origem_geral == "TOTALMENTE_HUMANA"
    assert por_idioma["fr"].campos_removidos == 1
    assert por_idioma["fr"].alteracoes_campos[0].valor_antes == "Résumé FR"


def test_nao_duplica_sufixo_de_campo_nos_rotulos_de_traducao(tmp_path: Path) -> None:
    """Rótulos de tradução não devem repetir `(campo)` quando `contexto_legivel` já o inclui."""
    from aresta_api.proto.generated import traducao_croqui_pb2

    dir_base = tmp_path / "base"
    dir_pr = tmp_path / "pr"
    dir_base.mkdir()
    dir_pr.mkdir()

    def _montar_croqui(com_traducao: bool) -> croqui_pb2.Croqui:
        crq = croqui_pb2.Croqui(id="atlantida", uid="uid_atl", nome="Atlântida")
        sub = crq.paginas.explorar.subpaginas.add(uid="uid_sub_chegar", titulo="Como Chegar")
        sub.conteudo.conteudo = "## Acesso\nTrilha curta"
        sg = crq.setores_ou_grupos.add()
        setor = sg.setor.conteudo
        setor.uid = "uid_setor_pedrinha"
        setor.nome = "Pedra Filha (Pedrinha)"
        setor.descricao = "Setor com parênteses no nome"
        esc = setor.escaladas.add(uid="uid_via_medo")
        esc.via_movel.nome = "Medo e Delírio"
        esc.via_movel.protecoes_moveis = "Camalot #0.4 até #2"
        esc.via_movel.tipo_ancoragem = "Parada dupla"
        if com_traducao:
            crq.arquivos_externos.add(caminho="traducoes/ar.binarypb", checksum_sha256="sha_ar_v1")
        return crq

    _salvar_croqui_compilado(dir_base, _montar_croqui(com_traducao=False))
    _salvar_croqui_compilado(dir_pr, _montar_croqui(com_traducao=True))
    (dir_pr / "atlantida" / "traducoes").mkdir(parents=True)

    pac_ar = traducao_croqui_pb2.PacoteTraducaoCroqui(
        croqui_uid="uid_atl",
        idioma="ar",
        idioma_original="pt-BR",
    )
    pac_ar.entidades["uid_via_medo"].campos["protecoes_moveis"] = "كامالوت من #0.4 حتى #2"
    pac_ar.entidades["uid_via_medo"].campos["tipo_ancoragem"] = "مرساة مزدوجة"
    pac_ar.entidades["uid_sub_chegar"].campos["titulo"] = "كيفية الوصول"
    pac_ar.entidades["uid_sub_chegar"].campos["conteudo"] = "## كيفية الوصول\nمسار قصير"
    pac_ar.entidades["uid_setor_pedrinha"].campos["descricao"] = "قطاع ذو أقواس"
    (dir_pr / "atlantida" / "traducoes" / "ar.binarypb").write_bytes(
        pac_ar.SerializeToString(deterministic=True)
    )

    resumo = calcular_diff_pull_request(dir_base=dir_base, dir_pr=dir_pr)
    trad_ar = resumo.croquis[0].traducoes[0]
    rotulos = [a.nome_campo for a in trad_ar.alteracoes_campos]

    assert "Pedra Filha (Pedrinha) › Medo e Delírio (protecoes_moveis)" in rotulos
    assert "Pedra Filha (Pedrinha) › Medo e Delírio (tipo_ancoragem)" in rotulos
    assert "Página Explorar › Como Chegar (título)" in rotulos
    assert "Página Explorar › Como Chegar (conteudo)" in rotulos
    assert "Setor Pedra Filha (Pedrinha) (descricao)" in rotulos
    assert not any("(protecoes_moveis) (protecoes_moveis)" in r for r in rotulos)
    assert not any("(título) (titulo)" in r for r in rotulos)
