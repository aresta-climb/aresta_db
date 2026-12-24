# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Motor determinístico de avaliação da nota_qualidade e diagnóstico de tarefas de melhoria de croquis.

Opera em escala aberta aditiva estruturada em três etapas por ordens de grandeza
(`1000`, `100` e `10` pontos por tarefa), derivada dinamicamente de
`CATALOGO_ESPECIFICACOES_TAREFAS` (Fonte Única de Verdade).
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from google.protobuf.json_format import MessageToDict, ParseDict
from google.protobuf.message import Message


@dataclass(frozen=True)
class AcaoTarefaQualidade:
    """Representa um atalho de navegação direta para resolver uma pendência no editor."""

    rotulo: str
    uri_contexto: str


@dataclass(frozen=True)
class PendenciaQualidade:
    """Entidade ou campo pendente identificado pelo motor, acionável diretamente via MCP por UID."""

    uid: str
    nome: str
    tipo_entidade: str
    alvo_mcp: str
    campos_faltantes: tuple[str, ...] = ()
    setor_uid: str = ""
    setor_nome: str = ""
    motivo: str = ""


@dataclass(frozen=True)
class EspecificacaoTarefaQualidade:
    """Metadados declarativos canônicos de um critério de qualidade (Fonte Única de Verdade)."""

    id_tarefa: str
    etapa: int
    pontos_maximos: int
    tipo_pontuacao: str
    meta_proporcao: float | None
    regra_pontuacao: str
    autonomia_ia: str
    ferramentas_mcp: tuple[str, ...]
    skills_recomendadas: tuple[str, ...] = ()
    orientacao_handoff_humano: str = ""


CATALOGO_ESPECIFICACOES_TAREFAS: tuple[EspecificacaoTarefaQualidade, ...] = (
    # Etapa 1: Essenciais para Publicação (1000 pontos cada)
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa1_identidade_capa",
        etapa=1,
        pontos_maximos=1000,
        tipo_pontuacao="proporcional",
        meta_proporcao=1.0,
        regra_pontuacao="200 pts por campo preenchido (5/5): nome, cidade, estado, resumo e caminho_thumbnail.",
        autonomia_ia="parcial",
        ferramentas_mcp=("aresta_obter_arvore", "aresta_alterar_campo", "aresta_alterar_imagem"),
        skills_recomendadas=("preencher_croqui_yaml",),
        orientacao_handoff_humano=(
            "Preencha nome, cidade, estado e resumo automaticamente; se faltar caminho_thumbnail "
            "e não houver foto disponível no disco/PDF, solicite uma foto de capa ao humano."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa1_localizacao_croqui",
        etapa=1,
        pontos_maximos=1000,
        tipo_pontuacao="proporcional",
        meta_proporcao=1.0,
        regra_pontuacao="500 pts por item preenchido (2/2): localizacao (latitude/longitude) e url_google_maps.",
        autonomia_ia="parcial",
        ferramentas_mcp=("aresta_obter_arvore", "aresta_alterar_campo"),
        orientacao_handoff_humano=(
            "Confirme com o humano a coordenada exata (latitude/longitude) e o link do Google Maps "
            "quando não houver referência geográfica confiável no material do croqui."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa1_malha_estrada_croqui",
        etapa=1,
        pontos_maximos=1000,
        tipo_pontuacao="degraus",
        meta_proporcao=None,
        regra_pontuacao="0 pts (ausente/dessincronizada), 700 pts (versão antiga) ou 1000 pts (versão atual sincronizada).",
        autonomia_ia="autonoma",
        ferramentas_mcp=("aresta_gerar_malha_estrada", "aresta_alterar_campo"),
        orientacao_handoff_humano=(
            "Totalmente autônoma assim que localizacao estiver preenchida: execute aresta_gerar_malha_estrada."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa1_instrucoes_acesso",
        etapa=1,
        pontos_maximos=1000,
        tipo_pontuacao="binaria",
        meta_proporcao=None,
        regra_pontuacao=(
            "1000 pts ao existir conteúdo base ou ao menos 1 subpágina textual não vazia "
            "em Croqui.paginas.explorar."
        ),
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_obter_arvore",
            "aresta_criar_pagina_croqui",
            "aresta_adicionar_repeated",
            "aresta_alterar_campo",
        ),
        orientacao_handoff_humano=(
            "Se não houver instruções de chegada/estacionamento no material de referência, peça "
            "os detalhes de acesso ao humano para criar conteúdo ou subpágina em "
            "Croqui.paginas.explorar com aresta_criar_pagina_croqui."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa1_mapa_geral",
        etapa=1,
        pontos_maximos=1000,
        tipo_pontuacao="proporcional",
        meta_proporcao=0.90,
        regra_pontuacao="Proporcional até meta de 90% dos setores/grupos referenciados em mapas_gerais (automático para setor único).",
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_renderizar_mapa",
            "aresta_adicionar_mapa_arquivo",
            "aresta_adicionar_repeated",
            "aresta_vincular_referencia_mapa",
            "aresta_alterar_campo",
        ),
        skills_recomendadas=(
            "mapa_extrair_pontos_de_interesse",
            "mapa_corrigir_pontos_de_interesse",
        ),
        orientacao_handoff_humano=(
            "Se não houver imagem de Mapa Geral no disco/PDF, peça a imagem ao humano; se já "
            "existir mapa, extraia POIs e vincule os setores/grupos faltantes."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa1_setores_com_mapa",
        etapa=1,
        pontos_maximos=1000,
        tipo_pontuacao="proporcional",
        meta_proporcao=0.90,
        regra_pontuacao="Proporcional até meta de 90% dos setores com ao menos 1 mapa (ou todas as suas escaladas com mapa próprio).",
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_obter_arvore",
            "aresta_adicionar_mapa_arquivo",
            "aresta_particionar_pdf_croqui",
        ),
        orientacao_handoff_humano=(
            "Solicite ao humano fotos ou croquis desenhados dos setores listados em pendencias "
            "caso não existam imagens no disco/PDF."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa1_escaladas_no_mapa",
        etapa=1,
        pontos_maximos=1000,
        tipo_pontuacao="proporcional",
        meta_proporcao=0.90,
        regra_pontuacao="Proporcional até meta de 90% das escaladas referenciadas por pontos/linhas em mapas.",
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_listar_escaladas",
            "aresta_renderizar_mapa",
            "aresta_adicionar_repeated",
            "aresta_vincular_referencia_mapa",
            "aresta_alterar_campo",
        ),
        skills_recomendadas=(
            "mapa_extrair_pontos_de_interesse",
            "mapa_corrigir_pontos_de_interesse",
        ),
        orientacao_handoff_humano=(
            "Inspecione os mapas existentes via aresta_renderizar_mapa para vincular vias visíveis; "
            "para vias ausentes da foto, peça indicação ao humano."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa1_grau_dificuldade",
        etapa=1,
        pontos_maximos=1000,
        tipo_pontuacao="proporcional",
        meta_proporcao=0.90,
        regra_pontuacao="Proporcional até meta de 90% das escaladas com grau preenchido (incluindo PROJETO ou distância em highline).",
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_listar_escaladas",
            "aresta_obter_esquema_proto",
            "aresta_alterar_campo",
            "aresta_alterar_em_lote",
        ),
        orientacao_handoff_humano=(
            "Pergunte ao humano os graus das escaladas pendentes que não constam em fontes "
            "confiáveis (ou confirme se devem ser marcadas como PROJETO)."
        ),
    ),
    # Etapa 2: Qualidade, Navegação Offline e Segurança (100 pontos cada)
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa2_coordenadas_setores",
        etapa=2,
        pontos_maximos=100,
        tipo_pontuacao="proporcional",
        meta_proporcao=0.90,
        regra_pontuacao="Proporcional até meta de 90% dos setores com destino válido em mapa_navegacao; exige ao menos 1 estacionamento válido (sem estacionamento pontua 0).",
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_validar_navegacao_croqui",
            "aresta_renderizar_mapa_navegacao",
            "aresta_importar_gpx_navegacao",
            "aresta_alterar_campo",
        ),
        orientacao_handoff_humano=(
            "Solicite ao humano arquivos GPX ou coordenadas do estacionamento e da base dos "
            "setores faltantes para cadastrar na aba Navegação."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa2_trilhas_aproximacao",
        etapa=2,
        pontos_maximos=100,
        tipo_pontuacao="teto_conflito",
        meta_proporcao=0.90,
        regra_pontuacao="Proporcional até meta de 90% dos setores conectados ao estacionamento; qualquer conflito de waypoint em aberto impõe teto duro de 50 pts e impede conclusão.",
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_validar_navegacao_croqui",
            "aresta_renderizar_mapa_navegacao",
            "aresta_importar_gpx_navegacao",
            "aresta_sincronizar_base_navegacao",
            "aresta_dividir_trecho_navegacao",
            "aresta_juntar_trechos_navegacao",
            "aresta_resolver_conflito_waypoint",
        ),
        orientacao_handoff_humano=(
            "Resolva conflitos de waypoints e sincronize a base OSM/Terrarium; para setores "
            "ilhados sem trilha, solicite arquivos GPX ao humano."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa2_pagina_regras",
        etapa=2,
        pontos_maximos=100,
        tipo_pontuacao="binaria",
        meta_proporcao=None,
        regra_pontuacao=(
            "100 pts ao existir conteúdo base ou ao menos 1 subpágina textual não vazia "
            "em Croqui.paginas.regras."
        ),
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_obter_arvore",
            "aresta_criar_pagina_croqui",
            "aresta_alterar_campo",
        ),
        orientacao_handoff_humano=(
            "Se não houver regras de conduta, ética ou avisos no material de referência, confirme "
            "com o humano as orientações locais para preencher Croqui.paginas.regras "
            "com aresta_criar_pagina_croqui."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa2_extensao_protecoes_vias",
        etapa=2,
        pontos_maximos=100,
        tipo_pontuacao="proporcional",
        meta_proporcao=0.90,
        regra_pontuacao="Proporcional até meta de 90% das vias encordadas com extensão E proteções preenchidas simultaneamente (dispensada para croquis sem vias encordadas).",
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_listar_escaladas",
            "aresta_obter_arvore",
            "aresta_alterar_campo",
            "aresta_alterar_em_lote",
        ),
        orientacao_handoff_humano=(
            "Peça ao humano a extensão (metros) e a quantidade/tipo de proteções das vias "
            "encordadas listadas em pendencias."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa2_tracados_vetoriais",
        etapa=2,
        pontos_maximos=100,
        tipo_pontuacao="proporcional",
        meta_proporcao=0.90,
        regra_pontuacao="Proporcional até meta de 90% das escaladas com LinhaTrajeto vetorial, ou 100 pts se status_desenho_extraivel for DESENHO_EXTRAIDO/NAO_TEM_DESENHO havendo escalada mapeada.",
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_renderizar_mapa",
            "aresta_obter_arvore",
            "aresta_alterar_campo",
            "aresta_vincular_referencia_mapa",
        ),
        orientacao_handoff_humano=(
            "Confirme com o humano se as linhas vetoriais serão desenhadas na aba Mapas ou se o "
            "croqui deve marcar status_desenho_extraivel como NAO_TEM_DESENHO."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa2_destaques_setores",
        etapa=2,
        pontos_maximos=100,
        tipo_pontuacao="proporcional",
        meta_proporcao=0.90,
        regra_pontuacao="Proporcional até meta de 90% dos setores com escaladas possuindo ao menos 1 escalada marcada com destaque=true.",
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_listar_escaladas",
            "aresta_alterar_campo",
            "aresta_alterar_em_lote",
        ),
        orientacao_handoff_humano=(
            "Sugira escaladas clássicas de cada setor sem destaque e confirme com o humano quais "
            "marcar com destaque=true."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa2_descricoes_escaladas",
        etapa=2,
        pontos_maximos=100,
        tipo_pontuacao="proporcional",
        meta_proporcao=0.50,
        regra_pontuacao="Proporcional até meta de 50% das escaladas com campo descricao não vazio.",
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_listar_escaladas",
            "aresta_obter_arvore",
            "aresta_alterar_campo",
            "aresta_alterar_em_lote",
        ),
        orientacao_handoff_humano=(
            "Peça descrições/betas textuais ao humano para as escaladas sem informações técnicas "
            "confiáveis disponíveis."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa2_fotos_capa_setores",
        etapa=2,
        pontos_maximos=100,
        tipo_pontuacao="proporcional",
        meta_proporcao=0.90,
        regra_pontuacao="Proporcional até meta de 90% dos setores e grupos com caminho_imagem_capa preenchido.",
        autonomia_ia="requer_humano",
        ferramentas_mcp=("aresta_obter_arvore", "aresta_alterar_imagem"),
        orientacao_handoff_humano=(
            "Solicite ao humano fotos de capa para os setores e grupos pendentes (ou confirme se "
            "alguma foto já existente na pasta do croqui pode ser reutilizada)."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa2_videos_betas",
        etapa=2,
        pontos_maximos=100,
        tipo_pontuacao="camadas",
        meta_proporcao=None,
        regra_pontuacao=(
            "Em 3 camadas (requer ao menos 1 beta aprovado): +50 pts por mídia aprovada, "
            "+25 pts se betas_nao_scorados == 0 e +25 pts se betas_nao_revisados == 0 e sem legado (100 pts)."
        ),
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_coletar_betas",
            "aresta_listar_betas_nao_scorados",
            "aresta_pontuar_betas",
            "aresta_adicionar_betas_revisao",
            "aresta_remover_betas",
        ),
        skills_recomendadas=("coletar_betas_croqui", "avaliar_betas_croqui"),
        orientacao_handoff_humano=(
            "Execute coleta e pontuação (`>= 80` aprova automaticamente, `< 30` rejeita "
            "automaticamente). Caso restem candidatos na faixa amarela (30..79) em "
            "betas_nao_revisados, peça revisão humana na aba Betas pelos últimos +25 pts."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa2_traducoes_croqui",
        etapa=2,
        pontos_maximos=100,
        tipo_pontuacao="proporcional",
        meta_proporcao=1.0,
        regra_pontuacao=(
            "Proporcional até 100% dos campos traduzíveis da matriz canônica traduzidos e "
            "atualizados (hash_origem idêntico) nos 8 idiomas-alvo."
        ),
        autonomia_ia="autonoma",
        ferramentas_mcp=(
            "aresta_listar_traducoes_pendentes",
            "aresta_salvar_traducoes_croqui",
        ),
        orientacao_handoff_humano=(
            "Totalmente autônoma: liste campos pendentes ou desatualizados com "
            "aresta_listar_traducoes_pendentes e salve traduções de alta qualidade por idioma "
            "usando aresta_salvar_traducoes_croqui preservando URLs e sintaxe Markdown."
        ),
    ),
    # Etapa 3: Lapidação, História e Comunidade (10 pontos cada)
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa3_creditos",
        etapa=3,
        pontos_maximos=10,
        tipo_pontuacao="binaria",
        meta_proporcao=None,
        regra_pontuacao="10 pts ao informar ao menos 1 nome não vazio em Croqui.creditos.",
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_obter_arvore",
            "aresta_alterar_campo",
            "aresta_adicionar_repeated",
        ),
        orientacao_handoff_humano=(
            "Confirme com o humano os autores, fotógrafos e colaboradores para incluir em Croqui.creditos."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa3_capa_explorar",
        etapa=3,
        pontos_maximos=10,
        tipo_pontuacao="binaria",
        meta_proporcao=None,
        regra_pontuacao=(
            "10 pts ao preencher o conteúdo Markdown base de apresentação em "
            "Croqui.paginas.explorar.conteudo."
        ),
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_obter_arvore",
            "aresta_criar_pagina_croqui",
            "aresta_alterar_campo",
        ),
        orientacao_handoff_humano=(
            "Crie uma apresentação de boas-vindas com fotos ou contexto em "
            "Croqui.paginas.explorar.conteudo usando "
            "aresta_criar_pagina_croqui(secao='explorar', destino='conteudo_base', ...) "
            "ou peça texto/fotos ao humano."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa3_paginas_comunidade",
        etapa=3,
        pontos_maximos=10,
        tipo_pontuacao="binaria",
        meta_proporcao=None,
        regra_pontuacao=(
            "10 pts ao existir conteúdo base ou ao menos 1 subpágina textual não vazia "
            "em Croqui.paginas.comunidade."
        ),
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_obter_arvore",
            "aresta_criar_pagina_croqui",
            "aresta_alterar_campo",
        ),
        orientacao_handoff_humano=(
            "Confirme com o humano informações sobre guias locais, hospedagem, comércio, contatos "
            "úteis ou agradecimentos para preencher Croqui.paginas.comunidade com "
            "aresta_criar_pagina_croqui."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa3_conquistadores_datas",
        etapa=3,
        pontos_maximos=10,
        tipo_pontuacao="proporcional",
        meta_proporcao=0.90,
        regra_pontuacao="Proporcional até meta de 90% das escaladas com conquistadores ou data_abertura preenchidos.",
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_listar_escaladas",
            "aresta_alterar_campo",
            "aresta_alterar_em_lote",
        ),
        orientacao_handoff_humano=(
            "Pergunte ao humano os conquistadores e/ou data de abertura das escaladas sem histórico."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa3_tipo_parede_exposicao",
        etapa=3,
        pontos_maximos=10,
        tipo_pontuacao="proporcional",
        meta_proporcao=0.90,
        regra_pontuacao="Proporcional até meta de 90% das escaladas com tipo_parede ou exposicao preenchidos.",
        autonomia_ia="parcial",
        ferramentas_mcp=(
            "aresta_listar_escaladas",
            "aresta_obter_esquema_proto",
            "aresta_alterar_campo",
            "aresta_alterar_em_lote",
        ),
        orientacao_handoff_humano=(
            "Peça ao humano a inclinação da parede (tipo_parede) ou grau de exposição (exposicao) "
            "das escaladas pendentes."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa3_indicadores_familia_celular",
        etapa=3,
        pontos_maximos=10,
        tipo_pontuacao="proporcional",
        meta_proporcao=0.90,
        regra_pontuacao="Proporcional até meta de 90% dos setores com ao menos um campo informado entre sinal_de_celular, amigavel_a_criancas e amigavel_a_bebes.",
        autonomia_ia="requer_humano",
        ferramentas_mcp=("aresta_obter_arvore", "aresta_alterar_campo", "aresta_alterar_em_lote"),
        orientacao_handoff_humano=(
            "Pergunte ao humano, por setor, se há sinal de celular e se a base é amigável a crianças ou bebês."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa3_associacao_pix",
        etapa=3,
        pontos_maximos=10,
        tipo_pontuacao="binaria",
        meta_proporcao=None,
        regra_pontuacao="10 pts ao informar nome_associacao, url_filiacao_associacao, chave_pix_manutencao, patrocinadores ou chave Pix em alguma escalada.",
        autonomia_ia="parcial",
        ferramentas_mcp=("aresta_obter_arvore", "aresta_alterar_campo"),
        orientacao_handoff_humano=(
            "Confirme com o humano a associação local responsável, link de filiação ou chave Pix de manutenção."
        ),
    ),
    EspecificacaoTarefaQualidade(
        id_tarefa="etapa3_revisao_final",
        etapa=3,
        pontos_maximos=10,
        tipo_pontuacao="proporcional",
        meta_proporcao=1.0,
        regra_pontuacao="5 pts por flag confirmada (2/2): revisado_manualmente e revisado_bounding_circle.",
        autonomia_ia="requer_humano",
        ferramentas_mcp=("aresta_alterar_campo",),
        orientacao_handoff_humano=(
            "NUNCA marque revisado_manualmente ou revisado_bounding_circle de forma autônoma; "
            "apenas confirme após revisão humana explícita."
        ),
    ),
)

_ESPECIFICACOES_POR_ID: dict[str, EspecificacaoTarefaQualidade] = {
    espec.id_tarefa: espec for espec in CATALOGO_ESPECIFICACOES_TAREFAS
}

TAREFAS_NAVEGACAO_QUALIDADE: frozenset[str] = frozenset(
    {"etapa2_coordenadas_setores", "etapa2_trilhas_aproximacao"}
)
TAREFAS_TRADUCOES_QUALIDADE: frozenset[str] = frozenset({"etapa2_traducoes_croqui"})


def obter_resumo_escala_qualidade(
    *,
    incluir_navegacao: bool = True,
    incluir_traducoes: bool = True,
) -> dict[str, Any]:
    """
    Calcula dinamicamente a escala de pontuação e contagem de tarefas a partir de
    `CATALOGO_ESPECIFICACOES_TAREFAS` (Fonte Única de Verdade anti-drift).
    """
    especs = [
        espec
        for espec in CATALOGO_ESPECIFICACOES_TAREFAS
        if (incluir_navegacao or espec.id_tarefa not in TAREFAS_NAVEGACAO_QUALIDADE)
        and (incluir_traducoes or espec.id_tarefa not in TAREFAS_TRADUCOES_QUALIDADE)
    ]
    por_etapa: dict[int, dict[str, int]] = {}
    for espec in especs:
        reg = por_etapa.setdefault(espec.etapa, {"tarefas": 0, "pontos_maximos": 0})
        reg["tarefas"] += 1
        reg["pontos_maximos"] += espec.pontos_maximos
    nota_maxima = sum(e.pontos_maximos for e in especs)
    partes_etapas = ", ".join(
        f"Etapa {num}: {info['tarefas']} tarefas ({info['pontos_maximos']} pts)"
        for num, info in sorted(por_etapa.items())
    )
    return {
        "nota_maxima": nota_maxima,
        "total_tarefas": len(especs),
        "por_etapa": por_etapa,
        "texto_resumo": (
            f"escala aditiva até {nota_maxima} pontos ({len(especs)} tarefas — {partes_etapas})"
        ),
    }


def _calcular_metricas_hillclimb(
    espec: EspecificacaoTarefaQualidade,
    *,
    progresso_atual: int,
    progresso_total: int,
    pontos_obtidos: int,
    concluida: bool,
) -> tuple[int, int, float]:
    """Retorna `(minimo_para_concluir, faltam_para_concluir, ganho_por_item_aprox)`."""
    if espec.meta_proporcao is not None:
        minimo = max(1, math.ceil(progresso_total * espec.meta_proporcao - 1e-9))
    else:
        minimo = progresso_total
    if concluida:
        return minimo, 0, 0.0
    faltam = max(0, minimo - progresso_atual)
    ganho_restante = max(0, espec.pontos_maximos - pontos_obtidos)
    ganho_item = round(ganho_restante / faltam, 2) if faltam > 0 else float(ganho_restante)
    return minimo, faltam, ganho_item


@dataclass(frozen=True)
class TarefaQualidade:
    """Representa o diagnóstico de um critério individual de qualidade do croqui."""

    id_tarefa: str
    titulo: str
    descricao: str
    etapa: int
    pontos_obtidos: int
    pontos_maximos: int
    concluida: bool
    progresso_atual: int
    progresso_total: int
    acoes: tuple[AcaoTarefaQualidade, ...] = ()
    tipo_pontuacao: str = "binaria"
    meta_proporcao: float | None = None
    minimo_para_concluir: int = 1
    faltam_para_concluir: int = 0
    ganho_por_item_aprox: float = 0.0
    regra_pontuacao: str = ""
    autonomia_ia: str = "parcial"
    ferramentas_mcp: tuple[str, ...] = ()
    skills_recomendadas: tuple[str, ...] = ()
    orientacao_handoff_humano: str = ""
    detalhes: dict[str, Any] = field(default_factory=dict)
    pendencias: tuple[PendenciaQualidade, ...] = ()

    @property
    def ganho_potencial(self) -> int:
        """Retorna quantos pontos o croqui ganhará ao concluir integralmente esta tarefa."""
        return max(0, self.pontos_maximos - self.pontos_obtidos)


def _construir_tarefa(
    id_tarefa: str,
    *,
    titulo: str,
    descricao: str,
    pontos_obtidos: int,
    concluida: bool,
    progresso_atual: int,
    progresso_total: int,
    acoes: tuple[AcaoTarefaQualidade, ...] = (),
    detalhes: dict[str, Any] | None = None,
    pendencias: tuple[PendenciaQualidade, ...] = (),
) -> TarefaQualidade:
    """Constrói uma `TarefaQualidade` vinculada à sua especificação canônica em `CATALOGO_ESPECIFICACOES_TAREFAS`."""
    espec = _ESPECIFICACOES_POR_ID[id_tarefa]
    minimo, faltam, ganho_item = _calcular_metricas_hillclimb(
        espec,
        progresso_atual=progresso_atual,
        progresso_total=progresso_total,
        pontos_obtidos=pontos_obtidos,
        concluida=concluida,
    )
    return TarefaQualidade(
        id_tarefa=espec.id_tarefa,
        titulo=titulo,
        descricao=descricao,
        etapa=espec.etapa,
        pontos_obtidos=pontos_obtidos,
        pontos_maximos=espec.pontos_maximos,
        concluida=concluida,
        progresso_atual=progresso_atual,
        progresso_total=progresso_total,
        acoes=() if concluida else acoes,
        tipo_pontuacao=espec.tipo_pontuacao,
        meta_proporcao=espec.meta_proporcao,
        minimo_para_concluir=minimo,
        faltam_para_concluir=faltam,
        ganho_por_item_aprox=ganho_item,
        regra_pontuacao=espec.regra_pontuacao,
        autonomia_ia=espec.autonomia_ia,
        ferramentas_mcp=espec.ferramentas_mcp,
        skills_recomendadas=espec.skills_recomendadas,
        orientacao_handoff_humano=espec.orientacao_handoff_humano,
        detalhes=detalhes or {},
        pendencias=() if concluida else pendencias,
    )


@dataclass(frozen=True)
class ResumoEtapaQualidade:
    """Agrega o resultado e as tarefas de uma etapa hierárquica de qualidade."""

    numero_etapa: int
    titulo: str
    pontos_obtidos: int
    pontos_maximos: int
    tarefas_concluidas: int
    total_tarefas: int
    concluida: bool
    tarefas: tuple[TarefaQualidade, ...]


@dataclass(frozen=True)
class ResultadoNotaQualidade:
    """Resultado consolidado da avaliação de qualidade e completude de um croqui."""

    nota_qualidade: int
    nota_maxima: int
    pronto_para_publicar: bool
    publicado: bool
    etapas: tuple[ResumoEtapaQualidade, ...]


@dataclass(frozen=True)
class _InfoSetor:
    uid: str
    nome: str
    dados: dict[str, Any]
    dados_grupo_pai: dict[str, Any] | None
    uri_dados: str
    uri_mapa: str


@dataclass(frozen=True)
class _InfoEscalada:
    uid: str
    nome: str
    modalidade: str
    dados_modalidade: dict[str, Any]
    dados_escalada: dict[str, Any]
    setor_info: _InfoSetor
    uri_dados: str


def _converter_para_dicionario(croqui: Any) -> dict[str, Any]:
    """Converte CroquiModel, ReadOnlyProxy, mensagem Protobuf Croqui ou dict em dicionário."""
    alvo = croqui
    if hasattr(alvo, "obter_croqui_readonly"):
        alvo = alvo.obter_croqui_readonly()
    if hasattr(alvo, "_obj"):
        alvo = object.__getattribute__(alvo, "_obj")
    if isinstance(alvo, Message):
        return MessageToDict(alvo, preserving_proto_field_name=True)
    if isinstance(alvo, Mapping):
        return dict(alvo)
    return {}


def _resolver_arquivo_md(
    bloco: Any,
    croqui_path: Path | None,
    cache_md: Mapping[str, tuple[dict[str, Any] | None, str]] | None,
) -> dict[str, Any]:
    """Resolve um bloco ONEOF_CONTEUDO (inline em `conteudo` ou externo via `caminho`)."""
    if isinstance(bloco, str):
        caminho = bloco.strip()
    elif isinstance(bloco, Mapping):
        conteudo = bloco.get("conteudo")
        if isinstance(conteudo, Mapping):
            return dict(conteudo)
        caminho = str(bloco.get("caminho") or "").strip()
    else:
        return {}

    if not caminho:
        return {}

    if cache_md is not None and caminho in cache_md:
        fm, corpo = cache_md[caminho]
        res = dict(fm) if isinstance(fm, Mapping) else {}
        if corpo and not res.get("descricao"):
            res["descricao"] = corpo
        return res

    if croqui_path is not None:
        arquivo_md = croqui_path / caminho
        if arquivo_md.is_file():
            if caminho.endswith((".yaml", ".yml")):
                from editor.core.serializacao_util import carregar_yaml

                carregado = carregar_yaml(arquivo_md.read_text(encoding="utf-8"))
                return dict(carregado) if isinstance(carregado, Mapping) else {}
            from scripts.markdown_frontmatter_lib import parse_md_com_frontmatter

            fm, corpo = parse_md_com_frontmatter(arquivo_md)
            res = dict(fm) if isinstance(fm, Mapping) else {}
            if corpo and not res.get("descricao"):
                res["descricao"] = corpo
            return res

    return {}


def _extrair_texto_arquivo_markdown(
    bloco: Any,
    croqui_path: Path | None,
    cache_md: Mapping[str, tuple[dict[str, Any] | None, str]] | None,
) -> str:
    """Extrai o texto Markdown efetivo de um `ArquivoMarkdown` (inline ou via `caminho`)."""
    if isinstance(bloco, Mapping):
        conteudo_inline = bloco.get("conteudo")
        if isinstance(conteudo_inline, str) and conteudo_inline.strip():
            return conteudo_inline.strip()
    resolvido = _resolver_arquivo_md(bloco, croqui_path, cache_md)
    return str(resolvido.get("descricao") or "").strip()


def _avaliar_estado_malha_estrada_croqui(
    dados_croqui: Mapping[str, Any],
    croqui_path: Path | None,
    cache_md: Mapping[str, tuple[dict[str, Any] | None, str]] | None,
) -> tuple[str, int, int]:
    """Classifica a malha_estrada em `('atualizada'|'versao_antiga'|'ausente', versao_atual, versao_esperada)`."""
    from scripts.gerar_malha_estrada_lib import VERSAO_ATUAL_MALHA_ESTRADA

    if not _coordenada_valida(dados_croqui.get("localizacao")):
        return "ausente", 0, VERSAO_ATUAL_MALHA_ESTRADA
    loc = dados_croqui["localizacao"]
    lat_loc = int(loc.get("latitude") or 0)
    lon_loc = int(loc.get("longitude") or 0)
    malha_conteudo = _resolver_arquivo_md(dados_croqui.get("malha_estrada"), croqui_path, cache_md)
    nos = malha_conteudo.get("nos")
    if not isinstance(nos, list) or len(nos) == 0:
        return "ausente", 0, VERSAO_ATUAL_MALHA_ESTRADA
    lat_ref = int(malha_conteudo.get("latitude_referencia_e7") or 0)
    lon_ref = int(malha_conteudo.get("longitude_referencia_e7") or 0)
    versao = int(malha_conteudo.get("versao") or 0)
    sincronizada = (
        lat_ref == lat_loc
        and lon_ref == lon_loc
        and all(
            isinstance(n, Mapping)
            and (int(n.get("distancia_metros") or 0) <= 0 or int(n.get("duracao_minutos") or 0) > 0)
            for n in nos
        )
    )
    if not sincronizada:
        return "ausente", versao, VERSAO_ATUAL_MALHA_ESTRADA
    estado = "atualizada" if versao >= VERSAO_ATUAL_MALHA_ESTRADA else "versao_antiga"
    return estado, versao, VERSAO_ATUAL_MALHA_ESTRADA


def _carregar_mapa_navegacao_croqui_proto(
    dados_croqui: Mapping[str, Any],
    croqui_path: Path | None,
    cache_md: Mapping[str, tuple[dict[str, Any] | None, str]] | None,
) -> Any:
    """Resolve `croqui.mapa_navegacao` (inline ou YAML externo) em instância `MapaNavegacao`."""
    from aresta_api.proto.generated import croqui_pb2

    mapa_pb = croqui_pb2.MapaNavegacao()
    nav_dict = _resolver_arquivo_md(dados_croqui.get("mapa_navegacao"), croqui_path, cache_md)
    if nav_dict:
        nav_limpo = dict(nav_dict)
        nav_limpo.pop("base_vetorial", None)
        ParseDict(nav_limpo, mapa_pb, ignore_unknown_fields=True)
    return mapa_pb


def _coordenada_valida(coord: Any) -> bool:
    """Verifica se um dicionário de Coordenada possui latitude e longitude não nulas."""
    if not isinstance(coord, Mapping):
        return False
    lat = coord.get("latitude")
    lon = coord.get("longitude")
    return bool(lat is not None and lon is not None and lat != 0 and lon != 0)


def _valor_enum_preenchido(valor: Any) -> bool:
    """Verifica se um campo enum em dict Protobuf/YAML está preenchido e não é INDEFINIDO."""
    if valor is None:
        return False
    texto = str(valor).strip()
    return bool(texto and texto not in ("INDEFINIDO", "0"))


def _pontuar_cobertura(
    atuais: int,
    total: int,
    peso: int,
    *,
    meta: float = 0.90,
    dispensar_quando_vazio: bool = False,
    possui_estrutura_base: bool = True,
) -> tuple[int, bool]:
    """Calcula os pontos proporcionais até a meta e se a tarefa está concluída."""
    if not possui_estrutura_base:
        return 0, False
    if total == 0:
        return (peso, True) if dispensar_quando_vazio else (0, False)
    proporcao = atuais / total
    if proporcao >= meta - 1e-9:
        return peso, True
    pontos = min(peso, int(round(peso * (proporcao / meta))))
    return pontos, False


def _coletar_referencias_com_pontos(
    mapas: list[dict[str, Any]],
) -> tuple[set[str], set[str], set[str], set[str]]:
    """
    Percorre uma lista de mapas e retorna:
    - alvos_uids: conjunto de `alvo_uid` referenciados com pelo menos 1 ponto.
    - nomes_setores_grupos: nomes legados de setor/grupo referenciados.
    - nomes_escaladas: nomes legados de escalada referenciados.
    - alvos_com_linha: `alvo_uid` ou nome de escalada cujo ponto referenciado é `LinhaTrajeto`.
    """
    alvos_uids: set[str] = set()
    nomes_sg: set[str] = set()
    nomes_esc: set[str] = set()
    alvos_com_linha: set[str] = set()

    for mapa in mapas:
        pontos_por_id: dict[str, dict[str, Any]] = {}
        for pt in mapa.get("pontos_de_interesse") or []:
            chave_pt = str(pt.get("uid") or pt.get("id") or "").strip()
            if chave_pt:
                pontos_por_id[chave_pt] = dict(pt)

        for ref in mapa.get("referencias") or []:
            pts_ref = list(ref.get("pontos_uids") or ref.get("ids") or [])
            if not pts_ref:
                continue
            alvo_uid = str(ref.get("alvo_uid") or "").strip()
            nome_setor = str(ref.get("setor") or "").strip()
            nome_grupo = str(ref.get("grupo") or "").strip()
            nome_escalada = str(ref.get("escalada") or "").strip()

            if alvo_uid:
                alvos_uids.add(alvo_uid)
            if nome_setor:
                nomes_sg.add(nome_setor)
            if nome_grupo:
                nomes_sg.add(nome_grupo)
            if nome_escalada:
                nomes_esc.add(nome_escalada)

            tem_linha = any("linha" in pontos_por_id.get(str(pid), {}) for pid in pts_ref)
            if tem_linha:
                if alvo_uid:
                    alvos_com_linha.add(alvo_uid)
                if nome_escalada:
                    alvos_com_linha.add(nome_escalada)

    return alvos_uids, nomes_sg, nomes_esc, alvos_com_linha


def _extrair_modalidade_escalada(esc_dict: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Retorna (nome_campo_oneof, dict_dados_modalidade) de uma Escalada."""
    for mod in (
        "via_esportiva",
        "via_movel",
        "boulder",
        "via_multiplas_enfiadas",
        "highline",
    ):
        bloco = esc_dict.get(mod)
        if isinstance(bloco, Mapping):
            return mod, dict(bloco)
    return "", {}


def _escalada_possui_grau(modalidade: str, dados_mod: dict[str, Any]) -> bool:
    """Verifica se uma escalada possui grau de dificuldade preenchido (incluindo PROJETO)."""
    if modalidade in ("via_esportiva", "via_movel", "boulder"):
        return _valor_enum_preenchido(dados_mod.get("dificuldade")) or _valor_enum_preenchido(
            dados_mod.get("dificuldade_artificial")
        )
    if modalidade == "via_multiplas_enfiadas":
        return (
            _valor_enum_preenchido(dados_mod.get("dificuldade_media"))
            or _valor_enum_preenchido(dados_mod.get("dificuldade_maxima"))
            or _valor_enum_preenchido(dados_mod.get("dificuldade_artificial"))
        )
    return int(dados_mod.get("distancia") or 0) > 0


def _diagnosticar_extensao_e_protecoes_via(
    modalidade: str, dados_mod: dict[str, Any]
) -> tuple[bool, bool, str, str]:
    """Retorna (tem_extensao, tem_protecoes, campo_extensao, campo_protecoes) de uma via encordada."""
    if modalidade in ("via_esportiva", "via_movel"):
        tem_ext = int(dados_mod.get("extensao") or 0) > 0
        tem_prot = (
            bool(str(dados_mod.get("protecoes_moveis") or "").strip())
            or int(dados_mod.get("quantidade_protecoes_intermediarias") or 0) > 0
            or int(dados_mod.get("quantidade_protecoes_parada") or 0) > 0
        )
        campo_prot = (
            "protecoes_moveis"
            if modalidade == "via_movel"
            else "quantidade_protecoes_intermediarias"
        )
        return tem_ext, tem_prot, "extensao", campo_prot
    # via_multiplas_enfiadas
    tem_ext = (
        int(dados_mod.get("comprimento_total") or 0) > 0
        or int(dados_mod.get("numero_enfiadas") or 0) > 0
    )
    tem_prot = (
        bool(str(dados_mod.get("equipamento_recomendado") or "").strip())
        or int(dados_mod.get("quantidade_costuras_intermediarias") or 0) > 0
        or int(dados_mod.get("quantidade_equipamentos_parada") or 0) > 0
        or _valor_enum_preenchido(dados_mod.get("tipo_via_multiplas_enfiadas"))
    )
    return tem_ext, tem_prot, "comprimento_total", "tipo_via_multiplas_enfiadas"


def avaliar_nota_qualidade_croqui(
    croqui: Any,
    *,
    croqui_path: Path | None = None,
    cache_md: Mapping[str, tuple[dict[str, Any] | None, str]] | None = None,
    traducoes_em_memoria: Mapping[str, Any] | None = None,
    incluir_navegacao: bool = True,
    incluir_traducoes: bool = True,
) -> ResultadoNotaQualidade:
    """
    Avalia um croqui (instância Protobuf `Croqui`, `CroquiModel` ou `dict` YAML/compilado)
    e retorna o `ResultadoNotaQualidade` com a pontuação total e o diagnóstico das 3 etapas.
    """
    if traducoes_em_memoria is None and hasattr(croqui, "obter_traducoes_em_memoria"):
        traducoes_em_memoria = croqui.obter_traducoes_em_memoria()
    dados = _converter_para_dicionario(croqui)
    if not dados and croqui_path is not None and (croqui_path / "croqui.yaml").is_file():
        from editor.core.serializacao_util import carregar_yaml

        carregado = carregar_yaml((croqui_path / "croqui.yaml").read_text(encoding="utf-8"))
        if isinstance(carregado, Mapping):
            dados = dict(carregado)

    setores_info: list[_InfoSetor] = []
    grupos_info: list[tuple[str, str, dict[str, Any], str]] = []
    itens_topo: list[tuple[str, str]] = []
    todos_mapas: list[dict[str, Any]] = []

    mg_conteudo = _resolver_arquivo_md(dados.get("mapas_gerais"), croqui_path, cache_md)
    mapas_gerais_croqui = [
        dict(m) for m in (mg_conteudo.get("mapas") or []) if isinstance(m, Mapping)
    ]
    todos_mapas.extend(mapas_gerais_croqui)

    for sg_idx, sg in enumerate(dados.get("setores_ou_grupos") or []):
        if not isinstance(sg, Mapping):
            continue
        uri_sg_dados = f"page:dados/node:root/node:Croqui/expando:setores_ou_grupos/item:{sg_idx}"
        if "setor" in sg:
            setor_dict = _resolver_arquivo_md(sg.get("setor"), croqui_path, cache_md)
            uid_s = str(setor_dict.get("uid") or "").strip()
            nome_s = str(setor_dict.get("nome") or f"Setor {sg_idx + 1}").strip()
            itens_topo.append((uid_s, nome_s))
            mapas_s = [dict(m) for m in (setor_dict.get("mapas") or []) if isinstance(m, Mapping)]
            todos_mapas.extend(mapas_s)
            uri_s_mapa = (
                f"page:mapas/node:root/node:Croqui/expando:setores_ou_grupos/item:{sg_idx}/expando:mapas/item:0"
                if mapas_s
                else uri_sg_dados
            )
            setores_info.append(
                _InfoSetor(
                    uid=uid_s,
                    nome=nome_s,
                    dados=setor_dict,
                    dados_grupo_pai=None,
                    uri_dados=uri_sg_dados,
                    uri_mapa=uri_s_mapa,
                )
            )
        elif "grupo" in sg:
            grupo_dict = _resolver_arquivo_md(sg.get("grupo"), croqui_path, cache_md)
            uid_g = str(grupo_dict.get("uid") or "").strip()
            nome_g = str(grupo_dict.get("nome") or f"Grupo {sg_idx + 1}").strip()
            itens_topo.append((uid_g, nome_g))
            grupos_info.append((uid_g, nome_g, grupo_dict, uri_sg_dados))
            mapas_g = [dict(m) for m in (grupo_dict.get("mapas") or []) if isinstance(m, Mapping)]
            todos_mapas.extend(mapas_g)

            sub_lista = grupo_dict.get("setores") or grupo_dict.get("sub_setores") or []
            for s_idx, sub_item in enumerate(sub_lista):
                bloco_sub = (
                    sub_item.get("setor")
                    if isinstance(sub_item, Mapping) and "setor" in sub_item
                    else sub_item
                )
                sub_dict = _resolver_arquivo_md(bloco_sub, croqui_path, cache_md)
                uid_sub = str(sub_dict.get("uid") or "").strip()
                nome_sub = str(sub_dict.get("nome") or f"Setor {s_idx + 1}").strip()
                mapas_sub = [
                    dict(m) for m in (sub_dict.get("mapas") or []) if isinstance(m, Mapping)
                ]
                todos_mapas.extend(mapas_sub)
                uri_sub_dados = f"{uri_sg_dados}/expando:setores/item:{s_idx}"
                uri_sub_mapa = (
                    f"page:mapas/node:root/node:Croqui/expando:setores_ou_grupos/item:{sg_idx}"
                    f"/expando:setores/item:{s_idx}/expando:mapas/item:0"
                    if mapas_sub
                    else uri_sub_dados
                )
                setores_info.append(
                    _InfoSetor(
                        uid=uid_sub,
                        nome=nome_sub,
                        dados=sub_dict,
                        dados_grupo_pai=grupo_dict,
                        uri_dados=uri_sub_dados,
                        uri_mapa=uri_sub_mapa,
                    )
                )

    escaladas_info: list[_InfoEscalada] = []
    for s_info in setores_info:
        for e_idx, esc_raw in enumerate(s_info.dados.get("escaladas") or []):
            esc_dict = dict(esc_raw)
            for m_esc in esc_dict.get("mapas") or []:
                todos_mapas.append(dict(m_esc))
            mod, dados_mod = _extrair_modalidade_escalada(esc_dict)
            nome_esc = str(dados_mod.get("nome") or f"Escalada {e_idx + 1}").strip()
            uid_esc = str(esc_dict.get("uid") or "").strip()
            uri_esc = f"{s_info.uri_dados}/expando:escaladas/item:{e_idx}"
            escaladas_info.append(
                _InfoEscalada(
                    uid=uid_esc,
                    nome=nome_esc,
                    modalidade=mod,
                    dados_modalidade=dados_mod,
                    dados_escalada=esc_dict,
                    setor_info=s_info,
                    uri_dados=uri_esc,
                )
            )

    tem_setores = len(setores_info) > 0
    tem_escaladas = len(escaladas_info) > 0

    alvos_uids_todos, _, nomes_esc_todos, alvos_com_linha = _coletar_referencias_com_pontos(
        todos_mapas
    )

    # =========================================================================
    # ETAPA 1: Essenciais para Publicação (1000 pontos cada)
    # =========================================================================
    uri_croqui = "page:dados/node:root/node:Croqui"
    uid_croqui = str(dados.get("uid") or "").strip()
    nome_croqui_label = str(dados.get("nome") or dados.get("id") or "Croqui").strip()

    # 1.1 Identidade e capa do croqui (nome, cidade, estado, resumo e caminho_thumbnail)
    tem_nome_croqui = bool(str(dados.get("nome") or "").strip())
    tem_cidade_croqui = bool(str(dados.get("cidade") or "").strip())
    tem_estado_croqui = bool(str(dados.get("estado") or "").strip())
    tem_resumo_croqui = bool(str(dados.get("resumo") or "").strip())
    tem_thumb_croqui = bool(str(dados.get("caminho_thumbnail") or "").strip())
    campos_id_status = [
        ("nome", tem_nome_croqui, "Definir nome do croqui"),
        ("cidade", tem_cidade_croqui, "Informar cidade"),
        ("estado", tem_estado_croqui, "Informar estado"),
        ("resumo", tem_resumo_croqui, "Adicionar resumo do croqui"),
        ("caminho_thumbnail", tem_thumb_croqui, "Adicionar imagem de capa"),
    ]
    itens_identidade = sum(1 for _, ok, _ in campos_id_status if ok)
    pts_id, conc_id = _pontuar_cobertura(itens_identidade, 5, 1000, meta=1.0)
    campos_id_faltantes = tuple(c for c, ok, _ in campos_id_status if not ok)
    lista_acoes_id = [
        AcaoTarefaQualidade(rotulo, f"{uri_croqui}/campo:{campo}")
        for campo, ok, rotulo in campos_id_status
        if not ok
    ]
    pend_id = (
        (
            PendenciaQualidade(
                uid=uid_croqui,
                nome=nome_croqui_label,
                tipo_entidade="Croqui",
                alvo_mcp="",
                campos_faltantes=campos_id_faltantes,
                motivo="Campos obrigatórios de identidade/capa ausentes na raiz do croqui.",
            ),
        )
        if campos_id_faltantes
        else ()
    )
    t1_identidade = _construir_tarefa(
        "etapa1_identidade_capa",
        titulo="Identidade e capa do croqui",
        descricao="Preencher nome, cidade, estado, resumo e imagem de capa (thumbnail) do croqui.",
        pontos_obtidos=pts_id,
        concluida=conc_id,
        progresso_atual=itens_identidade,
        progresso_total=5,
        acoes=tuple(lista_acoes_id),
        detalhes={
            "campos_preenchidos": [c for c, ok, _ in campos_id_status if ok],
            "campos_faltantes": list(campos_id_faltantes),
        },
        pendencias=pend_id,
    )

    # 1.2 Localização e Google Maps na raiz do croqui
    tem_coord = _coordenada_valida(dados.get("localizacao"))
    tem_url = bool(str(dados.get("url_google_maps") or "").strip())
    itens_loc = sum([tem_coord, tem_url])
    pts_loc, conc_loc = _pontuar_cobertura(itens_loc, 2, 1000, meta=1.0)
    acoes_loc: list[AcaoTarefaQualidade] = []
    campos_loc_falt: list[str] = []
    if not tem_coord:
        acoes_loc.append(
            AcaoTarefaQualidade("Adicionar localização", f"{uri_croqui}/campo:localizacao")
        )
        campos_loc_falt.append("localizacao")
    if not tem_url:
        acoes_loc.append(
            AcaoTarefaQualidade("Adicionar link Google Maps", f"{uri_croqui}/campo:url_google_maps")
        )
        campos_loc_falt.append("url_google_maps")
    pend_loc = (
        (
            PendenciaQualidade(
                uid=uid_croqui,
                nome=nome_croqui_label,
                tipo_entidade="Croqui",
                alvo_mcp="",
                campos_faltantes=tuple(campos_loc_falt),
                motivo="Coordenada geográfica ou link do Google Maps ausente.",
            ),
        )
        if campos_loc_falt
        else ()
    )
    t1_localizacao = _construir_tarefa(
        "etapa1_localizacao_croqui",
        titulo="Localização e Google Maps do croqui",
        descricao="Informar coordenadas geográficas (latitude/longitude) e link do Google Maps no croqui.",
        pontos_obtidos=pts_loc,
        concluida=conc_loc,
        progresso_atual=itens_loc,
        progresso_total=2,
        acoes=tuple(acoes_loc),
        detalhes={
            "tem_coordenada": tem_coord,
            "tem_url_google_maps": tem_url,
        },
        pendencias=pend_loc,
    )

    # 1.4 Instruções de chegada e acesso (conteúdo base ou subpágina em Croqui.paginas.explorar)
    paginas_dict: Mapping[str, Any] = (
        dados["paginas"] if isinstance(dados.get("paginas"), Mapping) else {}
    )

    def _inspecionar_secao(nome_secao: str) -> tuple[bool, int, bool]:
        secao_raw = paginas_dict.get(nome_secao)
        if not isinstance(secao_raw, Mapping):
            return False, 0, False
        tem_base = bool(
            _extrair_texto_arquivo_markdown(secao_raw.get("conteudo"), croqui_path, cache_md)
        )
        subpaginas = list(secao_raw.get("subpaginas") or [])
        tem_sub = any(
            isinstance(p, Mapping)
            and bool(_extrair_texto_arquivo_markdown(p.get("conteudo"), croqui_path, cache_md))
            for p in subpaginas
        )
        return tem_base, len(subpaginas), tem_sub

    tem_base_explorar, total_sub_explorar, tem_sub_explorar = _inspecionar_secao("explorar")
    tem_pagina_explorar = tem_base_explorar or tem_sub_explorar
    t1_acesso = _construir_tarefa(
        "etapa1_instrucoes_acesso",
        titulo="Instruções de chegada e acesso",
        descricao="Detalhar como chegar e acessar o local na seção Explorar (conteúdo base ou subpágina).",
        pontos_obtidos=1000 if tem_pagina_explorar else 0,
        concluida=tem_pagina_explorar,
        progresso_atual=1 if tem_pagina_explorar else 0,
        progresso_total=1,
        acoes=(
            AcaoTarefaQualidade(
                "Adicionar instruções de acesso",
                f"{uri_croqui}/node:explorar",
            ),
        ),
        detalhes={
            "tem_conteudo_base_explorar": tem_base_explorar,
            "total_paginas_explorar": total_sub_explorar,
            "tem_pagina_explorar": tem_pagina_explorar,
        },
        pendencias=(
            PendenciaQualidade(
                uid=uid_croqui,
                nome=nome_croqui_label,
                tipo_entidade="SecaoPaginas",
                alvo_mcp="paginas.explorar",
                campos_faltantes=("conteudo", "subpaginas"),
                motivo=(
                    "Nenhum conteúdo base nem subpágina textual não vazia em Croqui.paginas.explorar; "
                    "use aresta_criar_pagina_croqui(secao='explorar', ...)."
                ),
            ),
        ),
    )

    # 1.5 Mapa Geral referenciando >= 90% dos setores/grupos (dispensado se <= 1 setor)
    total_entidades_mg = len(itens_topo)
    dispensa_mapa_geral = tem_setores and len(setores_info) <= 1 and total_entidades_mg <= 1
    pend_mg: list[PendenciaQualidade] = []
    if dispensa_mapa_geral:
        pts_mg, conc_mg = 1000, True
        prog_mg_atual, prog_mg_total = 1, 1
        acoes_mg: tuple[AcaoTarefaQualidade, ...] = ()
    else:
        uids_mg, nomes_mg, _, _ = _coletar_referencias_com_pontos(mapas_gerais_croqui)
        mapeados_mg = 0
        for uid_item, nome_item in itens_topo:
            if (uid_item and uid_item in uids_mg) or (nome_item and nome_item in nomes_mg):
                mapeados_mg += 1
            else:
                pend_mg.append(
                    PendenciaQualidade(
                        uid=uid_item,
                        nome=nome_item,
                        tipo_entidade="SetorOuGrupo",
                        alvo_mcp="mapas_gerais.conteudo",
                        campos_faltantes=("referencias",),
                        motivo="Setor ou grupo não referenciado em mapas_gerais.",
                    )
                )
        pts_mg, conc_mg = _pontuar_cobertura(
            mapeados_mg,
            total_entidades_mg,
            1000,
            meta=0.90,
            possui_estrutura_base=tem_setores,
        )
        prog_mg_atual = mapeados_mg
        prog_mg_total = max(1, total_entidades_mg)
        uri_mg = (
            "page:mapas/node:root/node:Croqui/node:mapas_gerais/expando:mapas/item:0"
            if mapas_gerais_croqui
            else f"{uri_croqui}/campo:mapas_gerais"
        )
        rotulo_mg = (
            "Mapear setores no Mapa Geral" if mapas_gerais_croqui else "Adicionar Mapa Geral"
        )
        acoes_mg = (AcaoTarefaQualidade(rotulo_mg, uri_mg),)

    t1_mapa_geral = _construir_tarefa(
        "etapa1_mapa_geral",
        titulo="Mapa Geral com setores e grupos",
        descricao="Mapear ao menos 90% dos setores ou grupos no Mapa Geral do croqui (automático para setor único).",
        pontos_obtidos=pts_mg,
        concluida=conc_mg,
        progresso_atual=prog_mg_atual,
        progresso_total=prog_mg_total,
        acoes=acoes_mg,
        detalhes={
            "dispensado_setor_unico": dispensa_mapa_geral,
            "total_mapas_gerais": len(mapas_gerais_croqui),
            "entidades_mapeadas": prog_mg_atual,
            "entidades_total": total_entidades_mg,
        },
        pendencias=tuple(pend_mg),
    )

    # 1.6 >= 90% dos setores com mapa
    setores_com_mapa = 0
    acoes_setores_mapa: list[AcaoTarefaQualidade] = []
    pend_setores_mapa: list[PendenciaQualidade] = []
    for s_info in setores_info:
        mapas_s = s_info.dados.get("mapas") or []
        escs_s = [e for e in (s_info.dados.get("escaladas") or []) if isinstance(e, Mapping)]
        todas_escs_tem_mapa = bool(escs_s) and all(bool(e.get("mapas")) for e in escs_s)
        if len(mapas_s) > 0 or todas_escs_tem_mapa:
            setores_com_mapa += 1
        else:
            acoes_setores_mapa.append(
                AcaoTarefaQualidade(
                    f"Adicionar mapa em {s_info.nome}", f"{s_info.uri_dados}/campo:mapas"
                )
            )
            pend_setores_mapa.append(
                PendenciaQualidade(
                    uid=s_info.uid,
                    nome=s_info.nome,
                    tipo_entidade="Setor",
                    alvo_mcp=s_info.uid,
                    campos_faltantes=("mapas",),
                    setor_uid=s_info.uid,
                    setor_nome=s_info.nome,
                    motivo="Setor sem mapa cadastrado.",
                )
            )
    pts_sm, conc_sm = _pontuar_cobertura(
        setores_com_mapa, len(setores_info), 1000, meta=0.90, possui_estrutura_base=tem_setores
    )
    t1_setores_mapa = _construir_tarefa(
        "etapa1_setores_com_mapa",
        titulo="Mapas nos setores",
        descricao="Cadastrar ao menos um mapa fotográfico ou desenhado em pelo menos 90% dos setores.",
        pontos_obtidos=pts_sm,
        concluida=conc_sm,
        progresso_atual=setores_com_mapa,
        progresso_total=max(1, len(setores_info)),
        acoes=tuple(acoes_setores_mapa),
        detalhes={
            "setores_com_mapa": setores_com_mapa,
            "total_setores": len(setores_info),
        },
        pendencias=tuple(pend_setores_mapa),
    )

    # 1.7 >= 90% das escaladas referenciadas em mapas
    escaladas_mapeadas = 0
    acoes_esc_mapa: list[AcaoTarefaQualidade] = []
    pend_esc_mapa: list[PendenciaQualidade] = []
    setores_ja_acionados_mapa: set[str] = set()
    for esc_info in escaladas_info:
        tem_ref = (esc_info.uid and esc_info.uid in alvos_uids_todos) or (
            esc_info.nome and esc_info.nome in nomes_esc_todos
        )
        tem_mapa_proprio = any(
            bool(m.get("pontos_de_interesse")) for m in (esc_info.dados_escalada.get("mapas") or [])
        )
        if tem_ref or tem_mapa_proprio:
            escaladas_mapeadas += 1
        else:
            setor_tem_mapa = bool(esc_info.setor_info.dados.get("mapas"))
            pend_esc_mapa.append(
                PendenciaQualidade(
                    uid=esc_info.uid,
                    nome=esc_info.nome,
                    tipo_entidade="Escalada",
                    alvo_mcp=esc_info.setor_info.uid,
                    campos_faltantes=("referencias",),
                    setor_uid=esc_info.setor_info.uid,
                    setor_nome=esc_info.setor_info.nome,
                    motivo=(
                        "Escalada não vinculada a POI/linha no mapa do setor."
                        if setor_tem_mapa
                        else "Setor ainda sem mapa para vincular a escalada."
                    ),
                )
            )
            if esc_info.setor_info.uri_dados not in setores_ja_acionados_mapa:
                setores_ja_acionados_mapa.add(esc_info.setor_info.uri_dados)
                acoes_esc_mapa.append(
                    AcaoTarefaQualidade(
                        f"Mapear escaladas em {esc_info.setor_info.nome}"
                        if setor_tem_mapa
                        else f"Adicionar mapa em {esc_info.setor_info.nome}",
                        esc_info.setor_info.uri_mapa
                        if setor_tem_mapa
                        else f"{esc_info.setor_info.uri_dados}/campo:mapas",
                    )
                )
    pts_em, conc_em = _pontuar_cobertura(
        escaladas_mapeadas,
        len(escaladas_info),
        1000,
        meta=0.90,
        possui_estrutura_base=tem_escaladas,
    )
    t1_escaladas_mapa = _construir_tarefa(
        "etapa1_escaladas_no_mapa",
        titulo="Escaladas localizadas nos mapas",
        descricao="Vincular ao menos 90% das escaladas a pontos de interesse ou linhas em um mapa.",
        pontos_obtidos=pts_em,
        concluida=conc_em,
        progresso_atual=escaladas_mapeadas,
        progresso_total=max(1, len(escaladas_info)),
        acoes=tuple(acoes_esc_mapa),
        detalhes={
            "escaladas_mapeadas": escaladas_mapeadas,
            "total_escaladas": len(escaladas_info),
            "setores_com_pendencias": len(setores_ja_acionados_mapa),
        },
        pendencias=tuple(pend_esc_mapa),
    )

    # 1.8 >= 90% das escaladas com grau de dificuldade (incluindo PROJETO)
    escaladas_com_grau = 0
    acoes_grau: list[AcaoTarefaQualidade] = []
    pend_grau: list[PendenciaQualidade] = []
    for esc_info in escaladas_info:
        if _escalada_possui_grau(esc_info.modalidade, esc_info.dados_modalidade):
            escaladas_com_grau += 1
        else:
            campo_grau = (
                "dificuldade_media"
                if esc_info.modalidade == "via_multiplas_enfiadas"
                else ("distancia" if esc_info.modalidade == "highline" else "dificuldade")
            )
            acoes_grau.append(
                AcaoTarefaQualidade(
                    f"Definir grau de {esc_info.nome}",
                    f"{esc_info.uri_dados}/campo:{campo_grau}",
                )
            )
            pend_grau.append(
                PendenciaQualidade(
                    uid=esc_info.uid,
                    nome=esc_info.nome,
                    tipo_entidade="Escalada",
                    alvo_mcp=esc_info.uid,
                    campos_faltantes=(campo_grau,),
                    setor_uid=esc_info.setor_info.uid,
                    setor_nome=esc_info.setor_info.nome,
                    motivo=f"Campo '{campo_grau}' não preenchido na modalidade '{esc_info.modalidade}'.",
                )
            )
    pts_grau, conc_grau = _pontuar_cobertura(
        escaladas_com_grau,
        len(escaladas_info),
        1000,
        meta=0.90,
        possui_estrutura_base=tem_escaladas,
    )
    t1_grau = _construir_tarefa(
        "etapa1_grau_dificuldade",
        titulo="Grau de dificuldade nas escaladas",
        descricao="Informar o grau de dificuldade (incluindo Projeto) em pelo menos 90% das escaladas.",
        pontos_obtidos=pts_grau,
        concluida=conc_grau,
        progresso_atual=escaladas_com_grau,
        progresso_total=max(1, len(escaladas_info)),
        acoes=tuple(acoes_grau),
        detalhes={
            "escaladas_com_grau": escaladas_com_grau,
            "total_escaladas": len(escaladas_info),
        },
        pendencias=tuple(pend_grau),
    )

    # 1.3 Mapa de pontos de estrada do croqui (malha_estrada atualizada na versão atual)
    estado_malha, versao_malha, versao_esperada_malha = _avaliar_estado_malha_estrada_croqui(
        dados, croqui_path, cache_md
    )
    acoes_malha: list[AcaoTarefaQualidade] = []
    pend_malha: list[PendenciaQualidade] = []
    if estado_malha == "atualizada":
        pts_malha, conc_malha, prog_malha = 1000, True, 1
    elif estado_malha == "versao_antiga":
        pts_malha, conc_malha, prog_malha = 700, False, 0
        acoes_malha.append(
            AcaoTarefaQualidade("Atualizar mapa de pontos", f"{uri_croqui}/campo:malha_estrada")
        )
        pend_malha.append(
            PendenciaQualidade(
                uid=uid_croqui,
                nome=nome_croqui_label,
                tipo_entidade="Croqui",
                alvo_mcp="",
                campos_faltantes=("malha_estrada",),
                motivo=(
                    f"malha_estrada na versão {versao_malha} (esperada >= {versao_esperada_malha}); "
                    "execute aresta_gerar_malha_estrada."
                ),
            )
        )
    else:
        pts_malha, conc_malha, prog_malha = 0, False, 0
        rotulo_malha = "Gerar mapa de pontos" if tem_coord else "Adicionar localização"
        campo_malha = "malha_estrada" if tem_coord else "localizacao"
        acoes_malha.append(AcaoTarefaQualidade(rotulo_malha, f"{uri_croqui}/campo:{campo_malha}"))
        pend_malha.append(
            PendenciaQualidade(
                uid=uid_croqui,
                nome=nome_croqui_label,
                tipo_entidade="Croqui",
                alvo_mcp="",
                campos_faltantes=(campo_malha,),
                motivo=(
                    "malha_estrada ausente ou dessincronizada; execute aresta_gerar_malha_estrada."
                    if tem_coord
                    else "Preencha localizacao antes de gerar malha_estrada."
                ),
            )
        )
    t1_malha_estrada = _construir_tarefa(
        "etapa1_malha_estrada_croqui",
        titulo="Mapa de pontos de estrada do croqui",
        descricao="Gerar a malha rodoviária de pontos (Overpass/OSM) sincronizada com a localização do croqui.",
        pontos_obtidos=pts_malha,
        concluida=conc_malha,
        progresso_atual=prog_malha,
        progresso_total=1,
        acoes=tuple(acoes_malha),
        detalhes={
            "estado_malha": estado_malha,
            "versao_atual": versao_malha,
            "versao_esperada": versao_esperada_malha,
            "tem_coordenada": tem_coord,
        },
        pendencias=tuple(pend_malha),
    )

    tarefas_etapa1 = (
        t1_identidade,
        t1_localizacao,
        t1_malha_estrada,
        t1_acesso,
        t1_mapa_geral,
        t1_setores_mapa,
        t1_escaladas_mapa,
        t1_grau,
    )

    # =========================================================================
    # ETAPA 2: Qualidade, Navegação Offline e Segurança (100 pontos cada)
    # =========================================================================
    tarefas_nav_etapa2: list[TarefaQualidade] = []
    if incluir_navegacao:
        from geoespacial.validador_navegacao import validar_mapa_navegacao

        mapa_nav_pb = _carregar_mapa_navegacao_croqui_proto(dados, croqui_path, cache_md)
        total_estacionamentos = sum(
            1
            for e in mapa_nav_pb.estacionamentos
            if e.localizacao.latitude != 0 and e.localizacao.longitude != 0
        )
        tem_est = total_estacionamentos > 0
        uids_dest_validos = {
            d.alvo_uid.strip()
            for d in mapa_nav_pb.destinos
            if d.alvo_uid.strip() and d.localizacao.latitude != 0 and d.localizacao.longitude != 0
        }
        rel_nav = validar_mapa_navegacao(mapa_nav_pb)
        tem_trecho = any(len(tr.pontos) >= 2 for tr in mapa_nav_pb.trechos)
        conectados_uids = set(rel_nav.destinos_conectados_uids) if tem_trecho else set()
        conflitos_nav = rel_nav.total_conflitos_abertos

        # 2.1 Estacionamentos e destinos posicionados em Croqui.mapa_navegacao (>= 90%)
        setores_com_coord = 0
        setores_com_destino = 0
        faltou_dest = False
        pend_coord_setores: list[PendenciaQualidade] = []
        if not tem_est:
            pend_coord_setores.append(
                PendenciaQualidade(
                    uid=uid_croqui,
                    nome="Estacionamento",
                    tipo_entidade="Estacionamento",
                    alvo_mcp="mapa_navegacao.conteudo",
                    campos_faltantes=("estacionamentos",),
                    motivo="Nenhum estacionamento válido cadastrado em mapa_navegacao (zera a pontuação desta tarefa).",
                )
            )
        for s_info in setores_info:
            uid_grp = (
                str(s_info.dados_grupo_pai.get("uid") or "").strip()
                if s_info.dados_grupo_pai is not None
                else ""
            )
            dest_ok = bool(
                (s_info.uid and s_info.uid in uids_dest_validos)
                or (uid_grp and uid_grp in uids_dest_validos)
            )
            if dest_ok:
                setores_com_destino += 1
                if tem_est:
                    setores_com_coord += 1
            else:
                faltou_dest = True
                pend_coord_setores.append(
                    PendenciaQualidade(
                        uid=s_info.uid,
                        nome=s_info.nome,
                        tipo_entidade="Setor",
                        alvo_mcp="mapa_navegacao.conteudo",
                        campos_faltantes=("destinos",),
                        setor_uid=s_info.uid,
                        setor_nome=s_info.nome,
                        motivo="Setor/grupo sem destino com coordenada válida em mapa_navegacao.",
                    )
                )

        acoes_coord_setor: list[AcaoTarefaQualidade] = []
        if not tem_est:
            acoes_coord_setor.append(
                AcaoTarefaQualidade("Adicionar estacionamento", "page:navegacao")
            )
        if faltou_dest or not tem_setores:
            acoes_coord_setor.append(
                AcaoTarefaQualidade("Mapear destinos de setores", "page:navegacao")
            )
        pts_cs, conc_cs = _pontuar_cobertura(
            setores_com_coord, len(setores_info), 100, meta=0.90, possui_estrutura_base=tem_setores
        )
        t2_coord_setores = _construir_tarefa(
            "etapa2_coordenadas_setores",
            titulo="Estacionamentos e destinos nos setores",
            descricao="Posicionar estacionamento(s) e destinos de pelo menos 90% dos setores/grupos na aba Navegação.",
            pontos_obtidos=pts_cs,
            concluida=conc_cs,
            progresso_atual=setores_com_coord,
            progresso_total=max(1, len(setores_info)),
            acoes=tuple(acoes_coord_setor),
            detalhes={
                "tem_estacionamento": tem_est,
                "total_estacionamentos": total_estacionamentos,
                "setores_com_destino": setores_com_destino,
                "total_setores": len(setores_info),
            },
            pendencias=tuple(pend_coord_setores),
        )

        # 2.2 Malha de trilhas conectada e sem conflitos de waypoints abertos (>= 90%)
        setores_com_trilha = 0
        faltou_conexao = False
        pend_trilhas: list[PendenciaQualidade] = []
        if conflitos_nav > 0:
            pend_trilhas.append(
                PendenciaQualidade(
                    uid=uid_croqui,
                    nome="Conflitos de waypoints",
                    tipo_entidade="MapaNavegacao",
                    alvo_mcp="mapa_navegacao.conteudo",
                    campos_faltantes=("variantes_conflito",),
                    motivo=(
                        f"{conflitos_nav} conflito(s) de waypoint aberto(s) limitando a tarefa ao teto de 50 pts; "
                        "use aresta_resolver_conflito_waypoint."
                    ),
                )
            )
        for s_info in setores_info:
            uid_grp = (
                str(s_info.dados_grupo_pai.get("uid") or "").strip()
                if s_info.dados_grupo_pai is not None
                else ""
            )
            conectado = bool(
                (s_info.uid and s_info.uid in conectados_uids)
                or (uid_grp and uid_grp in conectados_uids)
            )
            if conectado:
                setores_com_trilha += 1
            else:
                faltou_conexao = True
                pend_trilhas.append(
                    PendenciaQualidade(
                        uid=s_info.uid,
                        nome=s_info.nome,
                        tipo_entidade="Setor",
                        alvo_mcp="mapa_navegacao.conteudo",
                        campos_faltantes=("trechos",),
                        setor_uid=s_info.uid,
                        setor_nome=s_info.nome,
                        motivo="Destino do setor não conectado por trilha a nenhum estacionamento.",
                    )
                )

        acoes_trilhas: list[AcaoTarefaQualidade] = []
        if conflitos_nav > 0:
            acoes_trilhas.append(
                AcaoTarefaQualidade("Resolver conflitos de waypoints", "page:navegacao")
            )
        if faltou_conexao or not tem_setores:
            acoes_trilhas.append(
                AcaoTarefaQualidade("Conectar trilhas na navegação", "page:navegacao")
            )
        pts_tr, conc_tr = _pontuar_cobertura(
            setores_com_trilha, len(setores_info), 100, meta=0.90, possui_estrutura_base=tem_setores
        )
        if conflitos_nav > 0:
            conc_tr = False
            pts_tr = min(pts_tr, 50)
        t2_trilhas = _construir_tarefa(
            "etapa2_trilhas_aproximacao",
            titulo="Malha de trilhas conectada e sem conflitos",
            descricao="Conectar os destinos dos setores ao estacionamento por trilhas sem conflitos de waypoints em aberto.",
            pontos_obtidos=pts_tr,
            concluida=conc_tr,
            progresso_atual=setores_com_trilha,
            progresso_total=max(1, len(setores_info)),
            acoes=tuple(acoes_trilhas),
            detalhes={
                "conflitos_abertos": conflitos_nav,
                "tem_trecho": tem_trecho,
                "setores_conectados": setores_com_trilha,
                "total_setores": len(setores_info),
                "teto_ativo_por_conflito": conflitos_nav > 0,
            },
            pendencias=tuple(pend_trilhas),
        )
        tarefas_nav_etapa2.extend((t2_coord_setores, t2_trilhas))

    # 2.3 Página de regras e ética local (Croqui.paginas.regras)
    tem_base_regras, total_sub_regras, tem_sub_regras = _inspecionar_secao("regras")
    tem_pagina_regras = tem_base_regras or tem_sub_regras
    t2_pagina_regras = _construir_tarefa(
        "etapa2_pagina_regras",
        titulo="Página de regras e ética local",
        descricao="Documentar regras de visitação, ética, segurança ou avisos importantes na seção Regras.",
        pontos_obtidos=100 if tem_pagina_regras else 0,
        concluida=tem_pagina_regras,
        progresso_atual=1 if tem_pagina_regras else 0,
        progresso_total=1,
        acoes=(
            AcaoTarefaQualidade(
                "Adicionar página de regras",
                f"{uri_croqui}/node:regras",
            ),
        ),
        detalhes={
            "tem_conteudo_base_regras": tem_base_regras,
            "total_paginas_regras": total_sub_regras,
            "tem_pagina_regras": tem_pagina_regras,
        },
        pendencias=(
            PendenciaQualidade(
                uid=uid_croqui,
                nome=nome_croqui_label,
                tipo_entidade="SecaoPaginas",
                alvo_mcp="paginas.regras",
                campos_faltantes=("conteudo", "subpaginas"),
                motivo=(
                    "Nenhum conteúdo base nem subpágina textual não vazia em Croqui.paginas.regras; "
                    "use aresta_criar_pagina_croqui(secao='regras', ...)."
                ),
            ),
        ),
    )

    # 2.4 Extensão e proteções nas vias encordadas (>= 90%; dispensado para croqui 100% Boulder/Highline)
    vias_encordadas = [
        e
        for e in escaladas_info
        if e.modalidade in ("via_esportiva", "via_movel", "via_multiplas_enfiadas")
    ]
    vias_completas = 0
    vias_sem_extensao = 0
    vias_sem_protecoes = 0
    acoes_vias: list[AcaoTarefaQualidade] = []
    pend_vias: list[PendenciaQualidade] = []
    for via_info in vias_encordadas:
        tem_ext, tem_prot, campo_ext, campo_prot = _diagnosticar_extensao_e_protecoes_via(
            via_info.modalidade, via_info.dados_modalidade
        )
        if tem_ext and tem_prot:
            vias_completas += 1
        else:
            campos_falt_via: list[str] = []
            if not tem_ext:
                vias_sem_extensao += 1
                campos_falt_via.append(campo_ext)
                acoes_vias.append(
                    AcaoTarefaQualidade(
                        f"Adicionar extensão ({via_info.nome})",
                        f"{via_info.uri_dados}/campo:{campo_ext}",
                    )
                )
            if not tem_prot:
                vias_sem_protecoes += 1
                campos_falt_via.append(campo_prot)
                acoes_vias.append(
                    AcaoTarefaQualidade(
                        f"Adicionar proteções ({via_info.nome})",
                        f"{via_info.uri_dados}/campo:{campo_prot}",
                    )
                )
            pend_vias.append(
                PendenciaQualidade(
                    uid=via_info.uid,
                    nome=via_info.nome,
                    tipo_entidade="Escalada",
                    alvo_mcp=via_info.uid,
                    campos_faltantes=tuple(campos_falt_via),
                    setor_uid=via_info.setor_info.uid,
                    setor_nome=via_info.setor_info.nome,
                    motivo=f"Faltam campos técnicos ({', '.join(campos_falt_via)}) em '{via_info.modalidade}'.",
                )
            )
    pts_ext, conc_ext = _pontuar_cobertura(
        vias_completas,
        len(vias_encordadas),
        100,
        meta=0.90,
        dispensar_quando_vazio=True,
        possui_estrutura_base=tem_escaladas,
    )
    t2_extensao_protecoes = _construir_tarefa(
        "etapa2_extensao_protecoes_vias",
        titulo="Extensão e proteções nas vias encordadas",
        descricao="Informar extensão (metros) e proteções necessárias em pelo menos 90% das vias encordadas.",
        pontos_obtidos=pts_ext,
        concluida=conc_ext,
        progresso_atual=1 if (tem_escaladas and not vias_encordadas) else vias_completas,
        progresso_total=1 if not vias_encordadas else len(vias_encordadas),
        acoes=tuple(acoes_vias),
        detalhes={
            "vias_completas": vias_completas,
            "total_vias_encordadas": len(vias_encordadas),
            "vias_sem_extensao": vias_sem_extensao,
            "vias_sem_protecoes": vias_sem_protecoes,
            "dispensado_sem_vias_encordadas": bool(tem_escaladas and not vias_encordadas),
        },
        pendencias=tuple(pend_vias),
    )

    # 2.4 Traçados vetoriais (LinhaTrajeto) ou status_desenho_extraivel concluído
    status_desenho = dados.get("status_desenho_extraivel")
    desenho_extraido_ok = status_desenho in (
        "DESENHO_EXTRAIDO",
        "NAO_TEM_DESENHO",
        1,
        3,
    )
    escaladas_com_linha = 0
    acoes_linhas: list[AcaoTarefaQualidade] = []
    pend_linhas: list[PendenciaQualidade] = []
    setores_ja_acionados_linha: set[str] = set()
    for e in escaladas_info:
        if (e.uid and e.uid in alvos_com_linha) or (e.nome and e.nome in alvos_com_linha):
            escaladas_com_linha += 1
        else:
            pend_linhas.append(
                PendenciaQualidade(
                    uid=e.uid,
                    nome=e.nome,
                    tipo_entidade="Escalada",
                    alvo_mcp=e.setor_info.uid,
                    campos_faltantes=("pontos_de_interesse",),
                    setor_uid=e.setor_info.uid,
                    setor_nome=e.setor_info.nome,
                    motivo="Escalada sem ponto de interesse do tipo LinhaTrajeto referenciado no mapa.",
                )
            )
            if e.setor_info.uri_dados not in setores_ja_acionados_linha:
                setores_ja_acionados_linha.add(e.setor_info.uri_dados)
                uri_lin_setor = (
                    e.setor_info.uri_mapa
                    if bool(e.setor_info.dados.get("mapas"))
                    else f"{e.setor_info.uri_dados}/campo:mapas"
                )
                acoes_linhas.append(
                    AcaoTarefaQualidade(f"Desenhar linhas em {e.setor_info.nome}", uri_lin_setor)
                )
    if tem_escaladas and desenho_extraido_ok and escaladas_mapeadas > 0:
        pts_lin, conc_lin = 100, True
        prog_lin_atual = len(escaladas_info)
    else:
        pts_lin, conc_lin = _pontuar_cobertura(
            escaladas_com_linha,
            len(escaladas_info),
            100,
            meta=0.90,
            possui_estrutura_base=tem_escaladas,
        )
        prog_lin_atual = escaladas_com_linha
    if not acoes_linhas and not conc_lin:
        acoes_linhas.append(
            AcaoTarefaQualidade(
                f"Desenhar linhas em {setores_info[0].nome}",
                setores_info[0].uri_mapa
                if bool(setores_info[0].dados.get("mapas"))
                else f"{setores_info[0].uri_dados}/campo:mapas",
            )
            if setores_info
            else AcaoTarefaQualidade(
                "Desenhar linhas no mapa", f"{uri_croqui}/campo:setores_ou_grupos"
            )
        )
    t2_tracados = _construir_tarefa(
        "etapa2_tracados_vetoriais",
        titulo="Traçados vetoriais nas linhas de escalada",
        descricao="Desenhar linhas de trajeto vetoriais nos mapas ou concluir a extração de desenho do croqui.",
        pontos_obtidos=pts_lin,
        concluida=conc_lin,
        progresso_atual=prog_lin_atual,
        progresso_total=max(1, len(escaladas_info)),
        acoes=tuple(acoes_linhas),
        detalhes={
            "status_desenho_extraivel": str(status_desenho or "INDEFINIDO"),
            "desenho_extraido_ok": desenho_extraido_ok,
            "escaladas_com_linha": escaladas_com_linha,
            "total_escaladas": len(escaladas_info),
        },
        pendencias=tuple(pend_linhas),
    )

    # 2.5 Escaladas de destaque nos setores (>= 90%)
    setores_com_escaladas = [s for s in setores_info if bool(s.dados.get("escaladas"))]
    setores_com_destaque = 0
    acoes_destaque: list[AcaoTarefaQualidade] = []
    pend_destaque: list[PendenciaQualidade] = []
    for s_info in setores_com_escaladas:
        tem_dest = any(
            bool(_extrair_modalidade_escalada(dict(e))[1].get("destaque"))
            for e in (s_info.dados.get("escaladas") or [])
        )
        if tem_dest:
            setores_com_destaque += 1
        else:
            acoes_destaque.append(
                AcaoTarefaQualidade(
                    f"Escolher destaque em {s_info.nome}",
                    f"{s_info.uri_dados}/expando:escaladas/item:0/campo:destaque",
                )
            )
            pend_destaque.append(
                PendenciaQualidade(
                    uid=s_info.uid,
                    nome=s_info.nome,
                    tipo_entidade="Setor",
                    alvo_mcp=s_info.uid,
                    campos_faltantes=("destaque",),
                    setor_uid=s_info.uid,
                    setor_nome=s_info.nome,
                    motivo="Nenhuma escalada marcada com destaque=true neste setor.",
                )
            )
    pts_dest, conc_dest = _pontuar_cobertura(
        setores_com_destaque,
        len(setores_com_escaladas),
        100,
        meta=0.90,
        possui_estrutura_base=len(setores_com_escaladas) > 0,
    )
    t2_destaques = _construir_tarefa(
        "etapa2_destaques_setores",
        titulo="Escaladas de destaque nos setores",
        descricao="Marcar ao menos uma escalada clássica/imperdível como destaque em pelo menos 90% dos setores.",
        pontos_obtidos=pts_dest,
        concluida=conc_dest,
        progresso_atual=setores_com_destaque,
        progresso_total=max(1, len(setores_com_escaladas)),
        acoes=tuple(acoes_destaque),
        detalhes={
            "setores_com_destaque": setores_com_destaque,
            "total_setores_com_escaladas": len(setores_com_escaladas),
        },
        pendencias=tuple(pend_destaque),
    )

    # 2.6 Descrições/betas textuais nas escaladas (>= 50%)
    escaladas_com_desc = 0
    acoes_desc_esc: list[AcaoTarefaQualidade] = []
    pend_desc_esc: list[PendenciaQualidade] = []
    for esc_info in escaladas_info:
        if bool(str(esc_info.dados_modalidade.get("descricao") or "").strip()):
            escaladas_com_desc += 1
        else:
            acoes_desc_esc.append(
                AcaoTarefaQualidade(
                    f"Adicionar descrição ({esc_info.nome})",
                    f"{esc_info.uri_dados}/campo:descricao",
                )
            )
            pend_desc_esc.append(
                PendenciaQualidade(
                    uid=esc_info.uid,
                    nome=esc_info.nome,
                    tipo_entidade="Escalada",
                    alvo_mcp=esc_info.uid,
                    campos_faltantes=("descricao",),
                    setor_uid=esc_info.setor_info.uid,
                    setor_nome=esc_info.setor_info.nome,
                    motivo="Escalada sem descrição textual.",
                )
            )
    pts_de, conc_de = _pontuar_cobertura(
        escaladas_com_desc,
        len(escaladas_info),
        100,
        meta=0.50,
        possui_estrutura_base=tem_escaladas,
    )
    t2_descricoes = _construir_tarefa(
        "etapa2_descricoes_escaladas",
        titulo="Descrição e beta textual nas escaladas",
        descricao="Adicionar descrição, dicas de movimentação ou segurança em pelo menos 50% das escaladas.",
        pontos_obtidos=pts_de,
        concluida=conc_de,
        progresso_atual=escaladas_com_desc,
        progresso_total=max(1, len(escaladas_info)),
        acoes=tuple(acoes_desc_esc),
        detalhes={
            "escaladas_com_descricao": escaladas_com_desc,
            "total_escaladas": len(escaladas_info),
        },
        pendencias=tuple(pend_desc_esc),
    )

    # 2.7 Fotos de capa nos setores e grupos (>= 90%)
    entidades_capa: list[tuple[str, str, str, dict[str, Any], str]] = [
        (s.uid, s.nome, "Setor", s.dados, s.uri_dados) for s in setores_info
    ] + [(uid_g, nome_g, "Grupo", dados_g, uri_g) for uid_g, nome_g, dados_g, uri_g in grupos_info]
    com_capa = 0
    acoes_capa: list[AcaoTarefaQualidade] = []
    pend_capa: list[PendenciaQualidade] = []
    for uid_ent, nome_ent, tipo_ent, dados_ent, uri_ent in entidades_capa:
        if bool(str(dados_ent.get("caminho_imagem_capa") or "").strip()):
            com_capa += 1
        else:
            acoes_capa.append(
                AcaoTarefaQualidade(
                    f"Adicionar foto de capa ({nome_ent})",
                    f"{uri_ent}/campo:caminho_imagem_capa",
                )
            )
            pend_capa.append(
                PendenciaQualidade(
                    uid=uid_ent,
                    nome=nome_ent,
                    tipo_entidade=tipo_ent,
                    alvo_mcp=uid_ent,
                    campos_faltantes=("caminho_imagem_capa",),
                    motivo=f"{tipo_ent} sem foto de capa definida.",
                )
            )
    pts_capa, conc_capa = _pontuar_cobertura(
        com_capa, len(entidades_capa), 100, meta=0.90, possui_estrutura_base=len(entidades_capa) > 0
    )
    t2_fotos_capa = _construir_tarefa(
        "etapa2_fotos_capa_setores",
        titulo="Foto de capa nos setores e grupos",
        descricao="Definir uma foto de capa em pelo menos 90% dos setores e grupos.",
        pontos_obtidos=pts_capa,
        concluida=conc_capa,
        progresso_atual=com_capa,
        progresso_total=max(1, len(entidades_capa)),
        acoes=tuple(acoes_capa),
        detalhes={
            "entidades_com_capa": com_capa,
            "total_entidades": len(entidades_capa),
        },
        pendencias=tuple(pend_capa),
    )

    # 2.8 Vídeos de beta e curadoria em 3 camadas (50 + 25 + 25 = 100 pts)
    escalada_por_uid = {e.uid: e for e in escaladas_info if e.uid}
    total_betas_aprovados = sum(
        len(e.dados_escalada.get("betas") or [])
        + (1 if str(e.dados_modalidade.get("url_video_beta") or "").strip() else 0)
        for e in escaladas_info
    )
    tem_midia_beta = total_betas_aprovados > 0
    curadoria_conteudo = _resolver_arquivo_md(dados.get("curadoria_betas"), croqui_path, cache_md)
    escaladas_curadoria = curadoria_conteudo.get("escaladas") or []
    total_betas_nao_scorados = 0
    total_betas_nao_revisados = 0
    pend_betas: list[PendenciaQualidade] = []
    for esc_cur in escaladas_curadoria:
        uid_ec = str(esc_cur.get("escalada_uid") or "").strip()
        info_ec = escalada_por_uid.get(uid_ec)
        nome_ec = info_ec.nome if info_ec is not None else uid_ec
        setor_uid_ec = info_ec.setor_info.uid if info_ec is not None else ""
        setor_nome_ec = info_ec.setor_info.nome if info_ec is not None else ""
        qtd_ns = len(esc_cur.get("betas_nao_scorados") or [])
        qtd_nr = len(esc_cur.get("betas_nao_revisados") or [])
        total_betas_nao_scorados += qtd_ns
        total_betas_nao_revisados += qtd_nr
        if qtd_ns > 0:
            pend_betas.append(
                PendenciaQualidade(
                    uid=uid_ec,
                    nome=nome_ec,
                    tipo_entidade="Escalada",
                    alvo_mcp=uid_ec,
                    campos_faltantes=("betas_nao_scorados",),
                    setor_uid=setor_uid_ec,
                    setor_nome=setor_nome_ec,
                    motivo=f"{qtd_ns} candidato(s) em betas_nao_scorados aguardando aresta_pontuar_betas.",
                )
            )
        if qtd_nr > 0:
            pend_betas.append(
                PendenciaQualidade(
                    uid=uid_ec,
                    nome=nome_ec,
                    tipo_entidade="Escalada",
                    alvo_mcp=uid_ec,
                    campos_faltantes=("betas_nao_revisados",),
                    setor_uid=setor_uid_ec,
                    setor_nome=setor_nome_ec,
                    motivo=f"{qtd_nr} candidato(s) na faixa amarela (30..79) aguardando revisão humana.",
                )
            )

    tem_beta_pendente_legado = bool(
        croqui_path is not None and (croqui_path / "betas_pendentes.binarypb").is_file()
    )
    sem_nao_scorados = total_betas_nao_scorados == 0
    sem_nao_revisados = total_betas_nao_revisados == 0 and not tem_beta_pendente_legado
    tem_beta_pendente = (not sem_nao_scorados) or (not sem_nao_revisados)

    camada_midia = tem_escaladas and tem_midia_beta
    camada_scorados = camada_midia and sem_nao_scorados
    camada_revisados = camada_midia and sem_nao_revisados
    pts_betas = (
        (50 if camada_midia else 0)
        + (25 if camada_scorados else 0)
        + (25 if camada_revisados else 0)
    )
    prog_betas = int(camada_midia) + int(camada_scorados) + int(camada_revisados)
    betas_ok = pts_betas == 100
    if not camada_midia:
        pend_betas.insert(
            0,
            PendenciaQualidade(
                uid=uid_croqui,
                nome=nome_croqui_label,
                tipo_entidade="Croqui",
                alvo_mcp="",
                campos_faltantes=("betas",),
                motivo="Nenhum vídeo/mídia de beta aprovado nas escaladas; execute aresta_coletar_betas.",
            ),
        )
    rotulo_acao_betas = (
        "Revisar betas pendentes" if tem_beta_pendente else "Adicionar vídeo de beta"
    )
    t2_betas = _construir_tarefa(
        "etapa2_videos_betas",
        titulo="Vídeos de beta e curadoria em dia",
        descricao=(
            "Ter vídeos/mídias de beta aprovados (+50), zerar betas não scorados (+25) "
            "e revisar candidatos ambíguos na faixa amarela (+25)."
        ),
        pontos_obtidos=pts_betas,
        concluida=betas_ok,
        progresso_atual=prog_betas,
        progresso_total=3,
        acoes=(AcaoTarefaQualidade(rotulo_acao_betas, "page:betas"),),
        detalhes={
            "total_betas_aprovados": total_betas_aprovados,
            "total_betas_nao_scorados": total_betas_nao_scorados,
            "total_betas_nao_revisados": total_betas_nao_revisados,
            "tem_legado_pendente": tem_beta_pendente_legado,
            "camadas": {
                "midia_aprovada_50": camada_midia,
                "sem_nao_scorados_25": camada_scorados,
                "sem_nao_revisados_25": camada_revisados,
            },
        },
        pendencias=tuple(pend_betas),
    )

    # 2.10 Traduções do croqui nos 8 idiomas-alvo (100% meta, 100 pts)
    tarefas_trad_etapa2: list[TarefaQualidade] = []
    if incluir_traducoes:
        from editor.core.traducoes_croqui import diagnosticar_traducoes_croqui

        diag_trad = diagnosticar_traducoes_croqui(
            dados,
            croqui_path=croqui_path,
            cache_md=cache_md,
            traducoes_em_memoria=traducoes_em_memoria,
        )
        pts_trad, conc_trad = _pontuar_cobertura(
            diag_trad.atualizados,
            diag_trad.total_esperado,
            100,
            meta=1.0,
            possui_estrutura_base=diag_trad.total_esperado > 0,
        )
        pend_trad: list[PendenciaQualidade] = []
        contagem_por_idioma: dict[str, list[int]] = {loc: [0, 0] for loc in diag_trad.idiomas_alvo}
        for item_t in diag_trad.itens:
            if item_t.status == "faltando":
                contagem_por_idioma[item_t.idioma][0] += 1
            elif item_t.status == "desatualizada":
                contagem_por_idioma[item_t.idioma][1] += 1
        for loc_pend, (qtd_falt, qtd_desat) in contagem_por_idioma.items():
            if qtd_falt > 0 or qtd_desat > 0:
                pend_trad.append(
                    PendenciaQualidade(
                        uid=uid_croqui,
                        nome=f"Tradução ({loc_pend.upper()})",
                        tipo_entidade="Traducao",
                        alvo_mcp=f"i18n/{loc_pend}.yaml",
                        campos_faltantes=(loc_pend,),
                        motivo=(
                            f"{qtd_falt} campo(s) faltando e "
                            f"{qtd_desat} desatualizado(s) em '{loc_pend}'."
                        ),
                    )
                )
        t2_traducoes = _construir_tarefa(
            "etapa2_traducoes_croqui",
            titulo="Traduções do croqui (8 idiomas-alvo)",
            descricao=(
                "Traduzir e manter atualizados todos os textos do croqui nos 8 idiomas-alvo "
                "para suporte global offline-first."
            ),
            pontos_obtidos=pts_trad,
            concluida=conc_trad,
            progresso_atual=diag_trad.atualizados,
            progresso_total=max(1, diag_trad.total_esperado),
            acoes=(AcaoTarefaQualidade("Abrir traduções", "page:traducoes"),),
            detalhes={
                "idioma_original": diag_trad.idioma_original,
                "total_campos_originais": diag_trad.total_campos,
                "total_esperado": diag_trad.total_esperado,
                "atualizados": diag_trad.atualizados,
                "faltando": diag_trad.faltando,
                "desatualizadas": diag_trad.desatualizados,
            },
            pendencias=tuple(pend_trad),
        )
        tarefas_trad_etapa2.append(t2_traducoes)

    tarefas_etapa2 = (
        *tarefas_nav_etapa2,
        t2_pagina_regras,
        t2_extensao_protecoes,
        t2_tracados,
        t2_destaques,
        t2_descricoes,
        t2_fotos_capa,
        t2_betas,
        *tarefas_trad_etapa2,
    )

    # =========================================================================
    # ETAPA 3: Lapidação, História e Comunidade (10 pontos cada)
    # =========================================================================

    # 3.1 Créditos aos autores
    creditos_validos = [str(c).strip() for c in (dados.get("creditos") or []) if str(c).strip()]
    tem_creditos = len(creditos_validos) > 0
    t3_creditos = _construir_tarefa(
        "etapa3_creditos",
        titulo="Créditos aos autores do croqui",
        descricao="Registrar os nomes dos autores e colaboradores na lista de créditos do croqui.",
        pontos_obtidos=10 if tem_creditos else 0,
        concluida=tem_creditos,
        progresso_atual=1 if tem_creditos else 0,
        progresso_total=1,
        acoes=(
            AcaoTarefaQualidade(
                "Adicionar créditos", "page:dados/node:root/node:Croqui/campo:creditos"
            ),
        ),
        detalhes={"total_creditos": len(creditos_validos)},
        pendencias=(
            PendenciaQualidade(
                uid=uid_croqui,
                nome=nome_croqui_label,
                tipo_entidade="Croqui",
                alvo_mcp="",
                campos_faltantes=("creditos",),
                motivo="Lista Croqui.creditos vazia.",
            ),
        ),
    )

    # 3.2 Apresentação base em Explorar (Croqui.paginas.explorar.conteudo)
    tem_capa_explorar = tem_base_explorar
    t3_capa_explorar = _construir_tarefa(
        "etapa3_capa_explorar",
        titulo="Apresentação base em Explorar",
        descricao="Adicionar conteúdo base de boas-vindas em Explorar, exibido no topo da aba Explorar no aplicativo.",
        pontos_obtidos=10 if tem_capa_explorar else 0,
        concluida=tem_capa_explorar,
        progresso_atual=1 if tem_capa_explorar else 0,
        progresso_total=1,
        acoes=(
            AcaoTarefaQualidade(
                "Editar apresentação em Explorar",
                f"{uri_croqui}/node:explorar/campo:conteudo",
            ),
        ),
        detalhes={"tem_capa_explorar": tem_capa_explorar},
        pendencias=(
            PendenciaQualidade(
                uid=uid_croqui,
                nome=nome_croqui_label,
                tipo_entidade="SecaoPaginas",
                alvo_mcp="paginas.explorar",
                campos_faltantes=("conteudo",),
                motivo=(
                    "Conteúdo base de Croqui.paginas.explorar.conteudo vazio; "
                    "use aresta_criar_pagina_croqui(secao='explorar', destino='conteudo_base', ...)."
                ),
            ),
        ),
    )

    # 3.3 Páginas de comunidade, guias e apoio local (Croqui.paginas.comunidade)
    tem_base_comunidade, total_sub_comunidade, tem_sub_comunidade = _inspecionar_secao("comunidade")
    tem_pagina_comunidade = tem_base_comunidade or tem_sub_comunidade
    t3_comunidade = _construir_tarefa(
        "etapa3_paginas_comunidade",
        titulo="Páginas de comunidade, guias e apoio local",
        descricao="Adicionar conteúdo base ou subpáginas de créditos, guias locais, hospedagem, comércio ou contatos na seção Comunidade.",
        pontos_obtidos=10 if tem_pagina_comunidade else 0,
        concluida=tem_pagina_comunidade,
        progresso_atual=1 if tem_pagina_comunidade else 0,
        progresso_total=1,
        acoes=(
            AcaoTarefaQualidade(
                "Adicionar conteúdo em Comunidade",
                f"{uri_croqui}/node:comunidade",
            ),
        ),
        detalhes={
            "tem_conteudo_base_comunidade": tem_base_comunidade,
            "total_paginas_comunidade": total_sub_comunidade,
            "tem_pagina_comunidade": tem_pagina_comunidade,
        },
        pendencias=(
            PendenciaQualidade(
                uid=uid_croqui,
                nome=nome_croqui_label,
                tipo_entidade="SecaoPaginas",
                alvo_mcp="paginas.comunidade",
                campos_faltantes=("conteudo", "subpaginas"),
                motivo=(
                    "Nenhum conteúdo base nem subpágina textual não vazia em Croqui.paginas.comunidade; "
                    "use aresta_criar_pagina_croqui(secao='comunidade', ...)."
                ),
            ),
        ),
    )

    # 3.4 Conquistadores e data de abertura (>= 90%)
    esc_com_hist = 0
    acoes_hist: list[AcaoTarefaQualidade] = []
    pend_hist: list[PendenciaQualidade] = []
    for esc_info in escaladas_info:
        conqs = [
            c for c in (esc_info.dados_modalidade.get("conquistadores") or []) if str(c).strip()
        ]
        data_ab = str(esc_info.dados_modalidade.get("data_abertura") or "").strip()
        if conqs or data_ab:
            esc_com_hist += 1
        else:
            acoes_hist.append(
                AcaoTarefaQualidade(
                    f"Adicionar conquistadores ({esc_info.nome})",
                    f"{esc_info.uri_dados}/campo:conquistadores",
                )
            )
            pend_hist.append(
                PendenciaQualidade(
                    uid=esc_info.uid,
                    nome=esc_info.nome,
                    tipo_entidade="Escalada",
                    alvo_mcp=esc_info.uid,
                    campos_faltantes=("conquistadores", "data_abertura"),
                    setor_uid=esc_info.setor_info.uid,
                    setor_nome=esc_info.setor_info.nome,
                    motivo="Sem conquistadores nem data_abertura informados.",
                )
            )
    pts_hist, conc_hist = _pontuar_cobertura(
        esc_com_hist, len(escaladas_info), 10, meta=0.90, possui_estrutura_base=tem_escaladas
    )
    t3_conquistadores = _construir_tarefa(
        "etapa3_conquistadores_datas",
        titulo="Conquistadores e data de abertura",
        descricao="Documentar conquistadores ou data de abertura em pelo menos 90% das escaladas.",
        pontos_obtidos=pts_hist,
        concluida=conc_hist,
        progresso_atual=esc_com_hist,
        progresso_total=max(1, len(escaladas_info)),
        acoes=tuple(acoes_hist),
        detalhes={
            "escaladas_com_historico": esc_com_hist,
            "total_escaladas": len(escaladas_info),
        },
        pendencias=tuple(pend_hist),
    )

    # 3.3 Tipo de parede e exposição (>= 90%)
    esc_com_parede = 0
    acoes_parede: list[AcaoTarefaQualidade] = []
    pend_parede: list[PendenciaQualidade] = []
    for esc_info in escaladas_info:
        tem_tp = _valor_enum_preenchido(esc_info.dados_modalidade.get("tipo_parede"))
        tem_exp = _valor_enum_preenchido(esc_info.dados_modalidade.get("exposicao"))
        if tem_tp or tem_exp:
            esc_com_parede += 1
        else:
            campo_par = (
                "exposicao"
                if esc_info.modalidade in ("via_multiplas_enfiadas", "highline")
                else "tipo_parede"
            )
            acoes_parede.append(
                AcaoTarefaQualidade(
                    f"Definir tipo de parede ({esc_info.nome})",
                    f"{esc_info.uri_dados}/campo:{campo_par}",
                )
            )
            pend_parede.append(
                PendenciaQualidade(
                    uid=esc_info.uid,
                    nome=esc_info.nome,
                    tipo_entidade="Escalada",
                    alvo_mcp=esc_info.uid,
                    campos_faltantes=(campo_par,),
                    setor_uid=esc_info.setor_info.uid,
                    setor_nome=esc_info.setor_info.nome,
                    motivo=f"Campo '{campo_par}' não preenchido.",
                )
            )
    pts_par, conc_par = _pontuar_cobertura(
        esc_com_parede, len(escaladas_info), 10, meta=0.90, possui_estrutura_base=tem_escaladas
    )
    t3_parede = _construir_tarefa(
        "etapa3_tipo_parede_exposicao",
        titulo="Tipo de parede e grau de exposição",
        descricao="Informar inclinação da parede ou grau de exposição em pelo menos 90% das escaladas.",
        pontos_obtidos=pts_par,
        concluida=conc_par,
        progresso_atual=esc_com_parede,
        progresso_total=max(1, len(escaladas_info)),
        acoes=tuple(acoes_parede),
        detalhes={
            "escaladas_com_parede_ou_exposicao": esc_com_parede,
            "total_escaladas": len(escaladas_info),
        },
        pendencias=tuple(pend_parede),
    )

    # 3.4 Indicadores de família e sinal de celular nos setores (>= 90%)
    setores_com_ind = 0
    acoes_ind: list[AcaoTarefaQualidade] = []
    pend_ind: list[PendenciaQualidade] = []
    for s_info in setores_info:
        tem_ind = any(
            k in s_info.dados
            for k in ("sinal_de_celular", "amigavel_a_criancas", "amigavel_a_bebes")
        )
        if tem_ind:
            setores_com_ind += 1
        else:
            acoes_ind.append(
                AcaoTarefaQualidade(
                    f"Preencher indicadores ({s_info.nome})",
                    f"{s_info.uri_dados}/campo:sinal_de_celular",
                )
            )
            pend_ind.append(
                PendenciaQualidade(
                    uid=s_info.uid,
                    nome=s_info.nome,
                    tipo_entidade="Setor",
                    alvo_mcp=s_info.uid,
                    campos_faltantes=(
                        "sinal_de_celular",
                        "amigavel_a_criancas",
                        "amigavel_a_bebes",
                    ),
                    setor_uid=s_info.uid,
                    setor_nome=s_info.nome,
                    motivo="Nenhum indicador de celular ou família preenchido no setor.",
                )
            )
    pts_ind, conc_ind = _pontuar_cobertura(
        setores_com_ind, len(setores_info), 10, meta=0.90, possui_estrutura_base=tem_setores
    )
    t3_indicadores = _construir_tarefa(
        "etapa3_indicadores_familia_celular",
        titulo="Sinal de celular e acesso para crianças/bebês",
        descricao="Informar nos setores se há sinal de celular e se a base é amigável a crianças ou bebês.",
        pontos_obtidos=pts_ind,
        concluida=conc_ind,
        progresso_atual=setores_com_ind,
        progresso_total=max(1, len(setores_info)),
        acoes=tuple(acoes_ind),
        detalhes={
            "setores_com_indicadores": setores_com_ind,
            "total_setores": len(setores_info),
        },
        pendencias=tuple(pend_ind),
    )

    # 3.5 Associação local ou chave Pix de manutenção na raiz do croqui
    tem_pix_escalada = any(
        bool(str(e.dados_modalidade.get("chave_pix_manutencao") or "").strip())
        for e in escaladas_info
    )
    tem_assoc = (
        bool(str(dados.get("nome_associacao") or "").strip())
        or bool(str(dados.get("url_filiacao_associacao") or "").strip())
        or bool(str(dados.get("chave_pix_manutencao") or "").strip())
        or bool(dados.get("patrocinadores"))
        or tem_pix_escalada
    )
    t3_associacao = _construir_tarefa(
        "etapa3_associacao_pix",
        titulo="Associação local ou chave Pix de manutenção",
        descricao="Informar associação responsável, link de filiação ou chave Pix para manutenção no croqui.",
        pontos_obtidos=10 if tem_assoc else 0,
        concluida=tem_assoc,
        progresso_atual=1 if tem_assoc else 0,
        progresso_total=1,
        acoes=(
            AcaoTarefaQualidade("Adicionar associação", f"{uri_croqui}/campo:nome_associacao"),
            AcaoTarefaQualidade("Adicionar chave Pix", f"{uri_croqui}/campo:chave_pix_manutencao"),
        ),
        detalhes={"tem_associacao_ou_pix": tem_assoc},
        pendencias=(
            PendenciaQualidade(
                uid=uid_croqui,
                nome=nome_croqui_label,
                tipo_entidade="Croqui",
                alvo_mcp="",
                campos_faltantes=(
                    "nome_associacao",
                    "url_filiacao_associacao",
                    "chave_pix_manutencao",
                ),
                motivo="Nenhuma associação, patrocínio ou chave Pix de manutenção informada.",
            ),
        ),
    )

    # 3.6 Flags de revisão manual e bounding circle
    tem_rev_manual = bool(dados.get("revisado_manualmente") is True)
    tem_rev_bc = bool(dados.get("revisado_bounding_circle") is True)
    itens_revisao = sum([tem_rev_manual, tem_rev_bc])
    pts_rev, conc_rev = _pontuar_cobertura(itens_revisao, 2, 10, meta=1.0)
    acoes_rev: list[AcaoTarefaQualidade] = []
    campos_rev_falt: list[str] = []
    if not tem_rev_manual:
        acoes_rev.append(
            AcaoTarefaQualidade(
                "Marcar revisão manual",
                "page:dados/node:root/node:Croqui/campo:revisado_manualmente",
            )
        )
        campos_rev_falt.append("revisado_manualmente")
    if not tem_rev_bc:
        acoes_rev.append(
            AcaoTarefaQualidade(
                "Marcar revisão de bounding circle",
                "page:dados/node:root/node:Croqui/campo:revisado_bounding_circle",
            )
        )
        campos_rev_falt.append("revisado_bounding_circle")
    t3_revisao = _construir_tarefa(
        "etapa3_revisao_final",
        titulo="Revisão manual e de enquadramento concluída",
        descricao="Marcar as confirmações de Revisado Manualmente e Revisado Bounding Circle no croqui.",
        pontos_obtidos=pts_rev,
        concluida=conc_rev,
        progresso_atual=itens_revisao,
        progresso_total=2,
        acoes=tuple(acoes_rev),
        detalhes={
            "revisado_manualmente": tem_rev_manual,
            "revisado_bounding_circle": tem_rev_bc,
        },
        pendencias=(
            (
                PendenciaQualidade(
                    uid=uid_croqui,
                    nome=nome_croqui_label,
                    tipo_entidade="Croqui",
                    alvo_mcp="",
                    campos_faltantes=tuple(campos_rev_falt),
                    motivo="Requer validação humana explícita antes de marcar estas flags.",
                ),
            )
            if campos_rev_falt
            else ()
        ),
    )

    tarefas_etapa3 = (
        t3_creditos,
        t3_capa_explorar,
        t3_comunidade,
        t3_conquistadores,
        t3_parede,
        t3_indicadores,
        t3_associacao,
        t3_revisao,
    )

    def _montar_resumo(
        num: int, titulo: str, tarefas: tuple[TarefaQualidade, ...]
    ) -> ResumoEtapaQualidade:
        pts_obt = sum(t.pontos_obtidos for t in tarefas)
        pts_max = sum(t.pontos_maximos for t in tarefas)
        concluidas = sum(1 for t in tarefas if t.concluida)
        total_t = len(tarefas)
        return ResumoEtapaQualidade(
            numero_etapa=num,
            titulo=titulo,
            pontos_obtidos=pts_obt,
            pontos_maximos=pts_max,
            tarefas_concluidas=concluidas,
            total_tarefas=total_t,
            concluida=(concluidas == total_t),
            tarefas=tarefas,
        )

    resumo_e1 = _montar_resumo(1, "Etapa 1: Essenciais para Publicação", tarefas_etapa1)
    titulo_etapa2 = (
        "Etapa 2: Qualidade, Navegação Offline e Segurança"
        if incluir_navegacao
        else "Etapa 2: Qualidade e Segurança"
    )
    resumo_e2 = _montar_resumo(2, titulo_etapa2, tarefas_etapa2)
    resumo_e3 = _montar_resumo(3, "Etapa 3: Lapidação, História e Comunidade", tarefas_etapa3)

    etapas = (resumo_e1, resumo_e2, resumo_e3)
    nota_total = sum(e.pontos_obtidos for e in etapas)
    nota_max = sum(e.pontos_maximos for e in etapas)

    return ResultadoNotaQualidade(
        nota_qualidade=nota_total,
        nota_maxima=nota_max,
        pronto_para_publicar=resumo_e1.concluida,
        publicado=bool(dados.get("publicar_croqui") is True),
        etapas=etapas,
    )
