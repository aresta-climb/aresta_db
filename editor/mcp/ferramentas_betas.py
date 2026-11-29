# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Ferramentas MCP para coleta multi-fonte assíncrona em background (`aresta_coletar_betas`)
com roteamento multi-via contra todo o croqui (`RoteadorMidiasCroqui`), persistência
incremental por micro-lote e listagem paginada de candidatos (`aresta_listar_betas_nao_scorados`).
"""

import threading
import time
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any

from google.protobuf.json_format import MessageToDict

from aresta_api.proto.generated import beta_pb2
from coleta_de_betas.curadoria.dialogo_coletar_betas import (
    MAX_WORKERS_COLETA_PARALELA,
    ExtratorBetaProtocolo,
    InfoEscaladaColeta,
    construir_alvos_roteador_do_croqui,
    criar_extratores_padrao,
    obter_extrator_embeds_blog,
)
from coleta_de_betas.extratores.blog import eh_nome_escalada_placeholder
from coleta_de_betas.extratores.roteador_croqui import (
    AlvoEscaladaRoteador,
    RoteadorMidiasCroqui,
    coletar_itens_de_extrator,
)
from editor.controllers.croqui_controller import CroquiController
from editor.mcp.ferramentas_comandos import _desserializar_json_se_aplicavel
from editor.mcp.servidor import ServidorMCP
from editor.models.croqui_model import CroquiModel


@dataclass(frozen=True)
class MetadadosEscaladaBetas:
    """Metadados consolidados de uma escalada para coleta e avaliação de betas."""

    escalada_uid: str
    nome: str
    dificuldade: str
    modalidade: str
    setor_uid: str
    setor_nome: str
    pico_nome: str
    pico_cidade: str
    croqui_nome: str
    conquistadores: list[str]
    ja_possui_coleta: bool


def _extrair_dados_modalidade(esc: Any) -> tuple[str, str, str, list[str]]:
    campo = esc.WhichOneof("tipo") or ""
    sub = getattr(esc, campo)
    nome = str(getattr(sub, "nome", "") or "").strip()
    desc_dif = sub.DESCRIPTOR.fields_by_name.get("dificuldade")
    valor_dif = getattr(sub, "dificuldade", 0)
    nome_dif = (
        desc_dif.enum_type.values_by_number[valor_dif].name
        if desc_dif is not None and valor_dif in desc_dif.enum_type.values_by_number
        else ""
    )
    conquistadores = [str(c) for c in getattr(sub, "conquistadores", [])]
    return campo, nome, nome_dif, conquistadores


def _iterar_setores_do_croqui(croqui: Any) -> list[tuple[str, str, Any]]:
    pares: list[tuple[str, str, Any]] = []
    for pico in croqui.picos:
        nome_pico = str(pico.nome).strip()
        cidade_pico = str(getattr(pico, "cidade", "") or "").strip()
        for sg in pico.setores_ou_grupos:
            if sg.HasField("setor"):
                pares.append((nome_pico, cidade_pico, sg.setor.conteudo))
            elif sg.HasField("grupo"):
                for arq_setor in sg.grupo.conteudo.setores:
                    pares.append((nome_pico, cidade_pico, arq_setor.conteudo))
    return pares


def _coletar_metadados_escaladas(
    croqui: Any,
    alvo_setor: str = "",
) -> dict[str, MetadadosEscaladaBetas]:
    filtro_setor = alvo_setor.strip()
    nome_croqui = str(getattr(croqui, "nome", "") or "").strip()
    uids_com_pendentes: set[str] = set()
    for ent in croqui.curadoria_betas.conteudo.escaladas:
        if ent.betas_nao_scorados or ent.betas_nao_revisados:
            uids_com_pendentes.add(ent.escalada_uid)

    setores_filtrados: list[tuple[str, str, Any]] = []
    for nome_pico, cidade_pico, setor in _iterar_setores_do_croqui(croqui):
        if filtro_setor and filtro_setor not in (setor.uid, setor.nome):
            continue
        setores_filtrados.append((nome_pico, cidade_pico, setor))

    if filtro_setor and not setores_filtrados:
        raise ValueError(f"Setor '{filtro_setor}' não encontrado no croqui.")

    mapa: dict[str, MetadadosEscaladaBetas] = {}
    for nome_pico, cidade_pico, setor in setores_filtrados:
        for esc in setor.escaladas:
            modalidade, nome, dificuldade, conquistadores = _extrair_dados_modalidade(esc)
            ja_coletada = bool(esc.betas) or (esc.uid in uids_com_pendentes)
            mapa[esc.uid] = MetadadosEscaladaBetas(
                escalada_uid=esc.uid,
                nome=nome,
                dificuldade=dificuldade,
                modalidade=modalidade,
                setor_uid=setor.uid,
                setor_nome=setor.nome,
                pico_nome=nome_pico,
                pico_cidade=cidade_pico,
                croqui_nome=nome_croqui,
                conquistadores=conquistadores,
                ja_possui_coleta=ja_coletada,
            )
    return mapa


def _coletar_e_rotear_escalada(
    info: InfoEscaladaColeta,
    extratores: Sequence[Any],
    roteador: RoteadorMidiasCroqui,
) -> None:
    for extrator in extratores:
        itens = coletar_itens_de_extrator(extrator, info)
        roteador.registrar_itens(itens)


class GerenciadorColetaBetasMcp:
    """
    Coordena a execução em background da coleta multi-fonte de betas via MCP,
    roteando URLs contra todo o croqui e persistindo incrementalmente micro-lotes
    no `CroquiController` na thread principal do Qt sem poluir `betas_rejeitados`.
    """

    def __init__(
        self,
        servidor: ServidorMCP,
        model: CroquiModel,
        controller: CroquiController,
        extratores: Sequence[ExtratorBetaProtocolo] | None = None,
    ) -> None:
        self.servidor = servidor
        self.model = model
        self.controller = controller
        self.extratores: list[ExtratorBetaProtocolo] = (
            list(extratores) if extratores is not None else criar_extratores_padrao()
        )
        self._lock = threading.Lock()
        self._evento_finalizado = threading.Event()
        self._evento_finalizado.set()
        self._thread_worker: threading.Thread | None = None
        self._status: str = "ocioso"
        self._cancelado: bool = False
        self._erro_coleta: str | None = None
        self._total_escaladas: int = 0
        self._escaladas_processadas: int = 0
        self._novos_candidatos: int = 0
        self._ultima_escalada: str = ""
        self._fila_flushes: list[tuple[str, list[beta_pb2.CandidatoMidiaBeta]]] = []

    def _aplicar_lote_na_thread_qt(
        self,
        lote: list[tuple[str, list[beta_pb2.CandidatoMidiaBeta]]],
    ) -> int:
        adicionados = 0
        self.controller.iniciar_grupo_undo("Coletar Betas (MCP)")
        try:
            for escalada_uid, cands in lote:
                adicionados += self.controller.adicionar_candidatos_nao_scorados(
                    escalada_uid, cands
                )
        finally:
            self.controller.finalizar_grupo_undo()

        with self._lock:
            self._novos_candidatos += adicionados
        return adicionados

    def _drenar_flushes(self) -> None:
        with self._lock:
            if not self._fila_flushes:
                return
            lote = list(self._fila_flushes)
            self._fila_flushes.clear()
        self.servidor.despachante.executar(self._aplicar_lote_na_thread_qt, lote)

    def _contar_pendentes_globais_na_thread_qt(self) -> tuple[int, int]:
        croqui = self.model.obter_croqui_readonly()
        escaladas_com_nao_scorados = 0
        total_candidatos = 0
        for ent in croqui.curadoria_betas.conteudo.escaladas:
            qtd = len(ent.betas_nao_scorados)
            if qtd > 0:
                escaladas_com_nao_scorados += 1
                total_candidatos += qtd
        return escaladas_com_nao_scorados, total_candidatos

    def _montar_resposta_status(self, propagar_erro: bool = True) -> dict[str, Any]:
        self._drenar_flushes()
        esc_pendentes, cands_pendentes = self.servidor.despachante.executar(
            self._contar_pendentes_globais_na_thread_qt
        )
        with self._lock:
            erro = self._erro_coleta
            restantes = max(0, self._total_escaladas - self._escaladas_processadas)
            resposta = {
                "status": self._status,
                "total_escaladas": self._total_escaladas,
                "escaladas_processadas": self._escaladas_processadas,
                "escaladas_restantes": restantes,
                "novos_candidatos_adicionados": self._novos_candidatos,
                "ultima_escalada": self._ultima_escalada,
                "total_escaladas_com_nao_scorados": esc_pendentes,
                "total_candidatos_nao_scorados": cands_pendentes,
            }
        if propagar_erro and erro is not None:
            raise RuntimeError(f"Falha na coleta de betas: {erro}")
        return resposta

    def _aguardar_ate(self, aguardar_segundos: float) -> None:
        limite = max(0.0, min(20.0, float(aguardar_segundos)))
        prazo = time.monotonic() + limite
        while not self._evento_finalizado.is_set() and time.monotonic() < prazo:
            self._drenar_flushes()
            restante = max(0.0, min(0.05, prazo - time.monotonic()))
            self._evento_finalizado.wait(timeout=restante)
        self._drenar_flushes()

    def _executar_worker(
        self,
        escaladas: list[InfoEscaladaColeta],
        alvos_roteador: list[AlvoEscaladaRoteador],
        tamanho_lote_flush: int,
        max_workers: int,
    ) -> None:
        roteador = RoteadorMidiasCroqui(
            alvos_roteador,
            extrator_embeds_blog=obter_extrator_embeds_blog(self.extratores),
        )
        erro_capturado: str | None = None
        desde_ultimo_flush = 0
        try:
            with ThreadPoolExecutor(max_workers=min(max_workers, len(escaladas))) as executor:
                futuros = {
                    executor.submit(
                        _coletar_e_rotear_escalada, info, self.extratores, roteador
                    ): info
                    for info in escaladas
                }
                try:
                    for futuro in as_completed(futuros):
                        info = futuros[futuro]
                        futuro.result()
                        desde_ultimo_flush += 1
                        novos_roteados = (
                            roteador.drenar_novos_candidatos()
                            if desde_ultimo_flush >= tamanho_lote_flush
                            else []
                        )
                        if desde_ultimo_flush >= tamanho_lote_flush:
                            desde_ultimo_flush = 0
                        with self._lock:
                            self._escaladas_processadas += 1
                            self._ultima_escalada = info.nome_escalada
                            if novos_roteados:
                                self._fila_flushes.extend(novos_roteados)
                        if self._cancelado:
                            for f_rest in futuros:
                                f_rest.cancel()
                            break
                except Exception as exc:
                    erro_capturado = str(exc) or type(exc).__name__
                    for f_rest in futuros:
                        f_rest.cancel()
        finally:
            restantes_roteados = roteador.drenar_novos_candidatos()
            with self._lock:
                if restantes_roteados:
                    self._fila_flushes.extend(restantes_roteados)
                if erro_capturado is not None:
                    self._erro_coleta = erro_capturado
                    self._status = "erro"
                else:
                    self._status = "cancelado" if self._cancelado else "concluido"
                self._evento_finalizado.set()

    def _preparar_coleta_na_thread_qt(
        self,
        alvo_setor: str,
        escaladas_uids: list[str] | None,
        apenas_sem_coleta: bool,
    ) -> tuple[list[InfoEscaladaColeta], list[AlvoEscaladaRoteador]]:
        croqui = self.model.obter_croqui_readonly()
        alvos_roteador = construir_alvos_roteador_do_croqui(croqui)
        mapa = _coletar_metadados_escaladas(croqui, alvo_setor=alvo_setor)
        if escaladas_uids is not None:
            uids_pedidos = [str(u).strip() for u in escaladas_uids if str(u).strip()]
            inexistentes = [u for u in uids_pedidos if u not in mapa]
            if inexistentes:
                raise ValueError(f"Nenhuma escalada encontrada para os UIDs: {inexistentes}.")
            itens = [mapa[u] for u in uids_pedidos]
        else:
            itens = list(mapa.values())

        itens = [m for m in itens if m.nome and not eh_nome_escalada_placeholder(m.nome)]
        if apenas_sem_coleta:
            itens = [m for m in itens if not m.ja_possui_coleta]

        return (
            [
                InfoEscaladaColeta(
                    escalada_uid=m.escalada_uid,
                    nome_escalada=m.nome,
                    nome_setor=m.setor_nome,
                    nome_pico=m.pico_nome,
                    cidade=m.pico_cidade,
                    nome_croqui=m.croqui_nome,
                    ja_possui_coleta=m.ja_possui_coleta,
                )
                for m in itens
            ],
            alvos_roteador,
        )

    def manipular_coleta(self, args: dict[str, Any]) -> dict[str, Any]:
        acao = str(args.get("acao") or "iniciar").strip().lower()
        if acao not in ("iniciar", "status", "cancelar"):
            raise ValueError(f"Ação inválida '{acao}'. Use 'iniciar', 'status' ou 'cancelar'.")

        aguardar_s = float(args.get("aguardar_segundos", 15.0))

        if acao == "status":
            if not self._evento_finalizado.is_set() and aguardar_s > 0:
                self._aguardar_ate(aguardar_s)
            return self._montar_resposta_status()

        if acao == "cancelar":
            with self._lock:
                self._cancelado = True
            if self._thread_worker is not None and self._thread_worker.is_alive():
                self._aguardar_ate(2.0)
            return self._montar_resposta_status(propagar_erro=False)

        # acao == "iniciar"
        with self._lock:
            em_andamento = (
                self._thread_worker is not None
                and self._thread_worker.is_alive()
                and not self._evento_finalizado.is_set()
            )
        if em_andamento:
            self._aguardar_ate(aguardar_s)
            return self._montar_resposta_status()

        alvo_setor = str(args.get("alvo_setor") or "").strip()
        uids_raw = args.get("escaladas_uids")
        escaladas_uids = list(uids_raw) if isinstance(uids_raw, list) else None
        apenas_sem_coleta = bool(args.get("apenas_sem_coleta", True))
        tamanho_lote_flush = max(1, int(args.get("tamanho_lote_flush", 10)))
        max_workers = max(1, int(args.get("max_workers", MAX_WORKERS_COLETA_PARALELA)))

        selecionadas, alvos_roteador = self.servidor.despachante.executar(
            self._preparar_coleta_na_thread_qt,
            alvo_setor,
            escaladas_uids,
            apenas_sem_coleta,
        )

        with self._lock:
            self._cancelado = False
            self._erro_coleta = None
            self._total_escaladas = len(selecionadas)
            self._escaladas_processadas = 0
            self._novos_candidatos = 0
            self._ultima_escalada = ""
            self._fila_flushes.clear()
            if not selecionadas:
                self._status = "concluido"
                self._evento_finalizado.set()
            else:
                self._status = "em_andamento"
                self._evento_finalizado.clear()
                self._thread_worker = threading.Thread(
                    target=self._executar_worker,
                    args=(selecionadas, alvos_roteador, tamanho_lote_flush, max_workers),
                    daemon=True,
                )
                self._thread_worker.start()

        if selecionadas and aguardar_s > 0:
            self._aguardar_ate(aguardar_s)
        return self._montar_resposta_status()


def registrar_ferramentas_betas(
    servidor: ServidorMCP,
    model: CroquiModel,
    controller: CroquiController,
    extratores: Sequence[ExtratorBetaProtocolo] | None = None,
) -> GerenciadorColetaBetasMcp:
    """
    Registra `aresta_coletar_betas`, `aresta_listar_betas_nao_scorados`, `aresta_pontuar_betas`,
    `aresta_adicionar_betas_revisao` e `aresta_remover_betas` no `ServidorMCP`.
    """
    gerenciador = GerenciadorColetaBetasMcp(
        servidor=servidor,
        model=model,
        controller=controller,
        extratores=extratores,
    )

    def _listar_betas_nao_scorados(args: dict[str, Any]) -> dict[str, Any]:
        offset = int(args.get("offset", 0))
        limite = int(args.get("limite", 25))
        alvo_setor = str(args.get("alvo_setor") or "").strip()

        if offset < 0:
            raise ValueError("O parâmetro 'offset' deve ser maior ou igual a 0.")
        if limite < 1 or limite > 100:
            raise ValueError("O parâmetro 'limite' deve estar entre 1 e 100.")

        croqui = model.obter_croqui_readonly()
        mapa_meta = _coletar_metadados_escaladas(croqui, alvo_setor=alvo_setor)

        pendentes: list[tuple[int, Any, MetadadosEscaladaBetas]] = []
        total_candidatos_pendentes = 0
        for idx, ent in enumerate(croqui.curadoria_betas.conteudo.escaladas):
            qtd = len(ent.betas_nao_scorados)
            if qtd == 0:
                continue
            meta = mapa_meta.get(ent.escalada_uid)
            if meta is None:
                continue
            pendentes.append((idx, ent, meta))
            total_candidatos_pendentes += qtd

        fatia = pendentes[offset : offset + limite]
        escaladas_json: list[dict[str, Any]] = []
        for idx, ent, meta in fatia:
            nao_scorados_json = [
                MessageToDict(cand, preserving_proto_field_name=True)
                for cand in ent.betas_nao_scorados
            ]
            nao_revisados_json = [
                MessageToDict(cand, preserving_proto_field_name=True)
                for cand in ent.betas_nao_revisados
            ]
            escaladas_json.append(
                {
                    "indice_curadoria": idx,
                    "escalada_uid": meta.escalada_uid,
                    "nome": meta.nome,
                    "dificuldade": meta.dificuldade,
                    "modalidade": meta.modalidade,
                    "setor_uid": meta.setor_uid,
                    "setor_nome": meta.setor_nome,
                    "pico_nome": meta.pico_nome,
                    "pico_cidade": meta.pico_cidade,
                    "croqui_nome": meta.croqui_nome,
                    "conquistadores": meta.conquistadores,
                    "betas_nao_scorados": nao_scorados_json,
                    "betas_nao_revisados": nao_revisados_json,
                }
            )

        return {
            "total_escaladas_pendentes": len(pendentes),
            "total_candidatos_pendentes": total_candidatos_pendentes,
            "offset": offset,
            "limite": limite,
            "tem_mais": (offset + limite) < len(pendentes),
            "escaladas": escaladas_json,
        }

    def _pontuar_betas(args: dict[str, Any]) -> dict[str, Any]:
        escaladas_brutas = _desserializar_json_se_aplicavel(args.get("escaladas"))
        if not isinstance(escaladas_brutas, list):
            raise ValueError("Informe uma lista em 'escaladas' para pontuar candidatos.")
        resumo = controller.pontuar_betas_em_lote(escaladas_brutas)
        esc_pendentes, cands_pendentes = gerenciador._contar_pendentes_globais_na_thread_qt()
        return {
            "status": "ok",
            "escaladas_atualizadas": resumo["escaladas_atualizadas"],
            "candidatos_pontuados": resumo["candidatos_pontuados"],
            "total_escaladas_pendentes": esc_pendentes,
            "total_candidatos_pendentes": cands_pendentes,
        }

    def _adicionar_betas_revisao(args: dict[str, Any]) -> dict[str, Any]:
        itens_brutos = _desserializar_json_se_aplicavel(args.get("itens"))
        if not isinstance(itens_brutos, list):
            raise ValueError("Informe uma lista em 'itens' para adicionar betas à revisão.")
        resumo = controller.adicionar_betas_para_revisao(itens_brutos)
        esc_pendentes, cands_pendentes = gerenciador._contar_pendentes_globais_na_thread_qt()
        return {
            "status": "ok",
            **resumo,
            "total_escaladas_pendentes": esc_pendentes,
            "total_candidatos_pendentes": cands_pendentes,
        }

    def _remover_betas(args: dict[str, Any]) -> dict[str, Any]:
        itens_brutos = _desserializar_json_se_aplicavel(args.get("itens"))
        if not isinstance(itens_brutos, list):
            raise ValueError("Informe uma lista em 'itens' para remover betas.")
        bloquear = bool(args.get("bloquear_futura_coleta", True))
        resumo = controller.remover_betas_por_url(itens_brutos, bloquear_futura_coleta=bloquear)
        esc_pendentes, cands_pendentes = gerenciador._contar_pendentes_globais_na_thread_qt()
        return {
            "status": "ok",
            **resumo,
            "total_escaladas_pendentes": esc_pendentes,
            "total_candidatos_pendentes": cands_pendentes,
        }

    servidor.registrar_ferramenta(
        nome="aresta_coletar_betas",
        descricao=(
            "Gerencia a coleta multi-fonte de candidatos a beta em background ('iniciar', "
            "'status' ou 'cancelar') sem bloquear a UI, executando queries desacopladas "
            "(`<via> <pico>` e `<via> <cidade>`), roteando URLs contra todas as vias do croqui "
            "e persistindo micro-lotes incrementalmente em `curadoria_betas.conteudo`."
        ),
        esquema_entrada={
            "type": "object",
            "properties": {
                "acao": {
                    "type": "string",
                    "enum": ["iniciar", "status", "cancelar"],
                    "description": "Ação a executar: 'iniciar' (padrão), 'status' ou 'cancelar'.",
                },
                "alvo_setor": {
                    "type": "string",
                    "description": "Opcional: UID ou nome do setor para restringir a busca ativa.",
                },
                "escaladas_uids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Opcional: Lista de UIDs específicos de escaladas a coletar.",
                },
                "apenas_sem_coleta": {
                    "type": "boolean",
                    "description": (
                        "Se True (padrão), coleta apenas escaladas sem betas publicados em "
                        "`Escalada.betas` e sem candidatos pendentes (`betas_nao_scorados` ou "
                        "`betas_nao_revisados`), re-crawleando vias com 0 resultados anteriores."
                    ),
                },
                "aguardar_segundos": {
                    "type": "number",
                    "description": (
                        "Segundos para aguardar conclusão via long-polling fora da UI thread "
                        "(0 a 20s, padrão 15s)."
                    ),
                },
                "tamanho_lote_flush": {
                    "type": "integer",
                    "description": (
                        "Quantidade de escaladas concluídas por micro-lote gravado no "
                        "CroquiController (padrão 10)."
                    ),
                },
            },
        },
        manipulador=gerenciador.manipular_coleta,
        requer_croqui=True,
        executar_na_thread_qt=False,
    )

    servidor.registrar_ferramenta(
        nome="aresta_listar_betas_nao_scorados",
        descricao=(
            "Lista de forma paginada e enxuta apenas as escaladas que possuem candidatos em "
            "`betas_nao_scorados`, já enriquecidas com nome, grau, modalidade, setor, pico, "
            "cidade, croqui e `indice_curadoria`, omitindo `betas_rejeitados` para suportar "
            "croquis de 1.000+ vias."
        ),
        esquema_entrada={
            "type": "object",
            "properties": {
                "offset": {
                    "type": "integer",
                    "description": "Índice inicial da paginação (padrão 0).",
                },
                "limite": {
                    "type": "integer",
                    "description": "Quantidade máxima de escaladas retornadas (1 a 100, padrão 25).",
                },
                "alvo_setor": {
                    "type": "string",
                    "description": "Opcional: UID ou nome do setor para filtrar.",
                },
            },
        },
        manipulador=_listar_betas_nao_scorados,
        requer_croqui=True,
    )

    servidor.registrar_ferramenta(
        nome="aresta_pontuar_betas",
        descricao=(
            "Promove candidatos avaliados de `betas_nao_scorados` para `betas_nao_revisados` "
            "em um único `CmdMacro`, recebendo apenas `escalada_uid`, `url`, "
            "`llm_confidence_score` (0..100) e `llm_reasoning` e preservando `midia` e `snippets` "
            "diretamente da memória RAM."
        ),
        esquema_entrada={
            "type": "object",
            "properties": {
                "escaladas": {
                    "type": "array",
                    "description": "Lista de escaladas e suas avaliações de score/justificativa.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "escalada_uid": {
                                "type": "string",
                                "description": "UID NanoID da escalada avaliada.",
                            },
                            "avaliacoes": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "url": {
                                            "type": "string",
                                            "description": "URL do candidato em betas_nao_scorados.",
                                        },
                                        "llm_confidence_score": {
                                            "type": "integer",
                                            "description": "Nota inteira de 0 a 100.",
                                        },
                                        "llm_reasoning": {
                                            "type": "string",
                                            "description": "Justificativa objetiva em português.",
                                        },
                                    },
                                    "required": ["url", "llm_confidence_score", "llm_reasoning"],
                                },
                            },
                        },
                        "required": ["escalada_uid", "avaliacoes"],
                    },
                },
            },
            "required": ["escaladas"],
        },
        manipulador=_pontuar_betas,
        requer_croqui=True,
    )

    servidor.registrar_ferramenta(
        nome="aresta_adicionar_betas_revisao",
        descricao=(
            "Adiciona ou atualiza mídias de beta para revisão humana por `(escalada_uid, url)` "
            "(resgatando de `betas_rejeitados` quando necessário e preservando `Escalada.betas`). "
            "Com `llm_confidence_score` e `llm_reasoning` entra em `betas_nao_revisados`; sem nota, "
            "entra em `betas_nao_scorados`."
        ),
        esquema_entrada={
            "type": "object",
            "properties": {
                "itens": {
                    "type": "array",
                    "description": "Lista de betas a adicionar na fila de curadoria.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "escalada_uid": {
                                "type": "string",
                                "description": "UID NanoID da escalada alvo.",
                            },
                            "url": {
                                "type": "string",
                                "description": "URL pública do vídeo, postagem ou blog.",
                            },
                            "titulo": {
                                "type": "string",
                                "description": "Título opcional da mídia.",
                            },
                            "fonte": {
                                "type": "string",
                                "description": (
                                    "Opcional: YOUTUBE, INSTAGRAM, BLOG, TIKTOK, FACEBOOK, "
                                    "TWITTER, REDDIT ou OUTRO_UGC (inferida pela URL se omitida)."
                                ),
                            },
                            "snippets": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "Trechos textuais opcionais de contexto.",
                            },
                            "llm_confidence_score": {
                                "type": "integer",
                                "description": "Nota opcional de 0 a 100 (exige `llm_reasoning`).",
                            },
                            "llm_reasoning": {
                                "type": "string",
                                "description": "Justificativa opcional (exige `llm_confidence_score`).",
                            },
                        },
                        "required": ["escalada_uid", "url"],
                    },
                },
            },
            "required": ["itens"],
        },
        manipulador=_adicionar_betas_revisao,
        requer_croqui=True,
    )

    servidor.registrar_ferramenta(
        nome="aresta_remover_betas",
        descricao=(
            "Remove betas específicos por `(escalada_uid, url)` de `Escalada.betas` ou das filas "
            "pendentes (movendo para `betas_rejeitados` quando `bloquear_futura_coleta=True`). "
            "Use apenas sob solicitação explícita do usuário/mantenedor."
        ),
        esquema_entrada={
            "type": "object",
            "properties": {
                "itens": {
                    "type": "array",
                    "description": "Lista de betas a remover por escalada e URL.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "escalada_uid": {
                                "type": "string",
                                "description": "UID NanoID da escalada alvo.",
                            },
                            "url": {
                                "type": "string",
                                "description": "URL do beta a remover.",
                            },
                            "bloquear_futura_coleta": {
                                "type": "boolean",
                                "description": "Se True (padrão), move para `betas_rejeitados`.",
                            },
                        },
                        "required": ["escalada_uid", "url"],
                    },
                },
                "bloquear_futura_coleta": {
                    "type": "boolean",
                    "description": "Comportamento padrão para o lote (True move para `betas_rejeitados`).",
                },
            },
            "required": ["itens"],
        },
        manipulador=_remover_betas,
        requer_croqui=True,
    )

    return gerenciador
