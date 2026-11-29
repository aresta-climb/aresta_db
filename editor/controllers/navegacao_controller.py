# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""Controlador MVC para o grafo topológico de navegação offline do Pico (`MapaNavegacaoPico`)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from typing import Any

from aresta_api.proto.generated import croqui_pb2
from editor.commands.comandos_protobuf import (
    CmdAlterarCampo,
    CmdAlterarImagem,
    CmdMacro,
    ComandoEditor,
)
from editor.core.spline_catmull_rom import Ponto2D
from editor.core.topologia_2d import juntar_polilinhas_adjacentes_2d
from editor.models.croqui_model import CroquiModel
from editor.models.readonly_proxy import _copia_segura
from geoespacial.extrator_curvas_nivel import calcular_precomputados_trecho_tobler


def _normalizar_trecho_e_precomputados(
    trecho: croqui_pb2.TrechoNavegacao,
    *,
    amostrador_cota: Callable[[float, float], float] | None = None,
) -> None:
    """Garante sentido unidirecional em `RAPEL` e recalcula `precomputados` por Tobler."""
    if trecho.modalidade == croqui_pb2.ModalidadeTrecho.RAPEL:
        trecho.sentido = croqui_pb2.SentidoTrecho.APENAS_ORIGEM_DESTINO

    pts = [(p.latitude, p.longitude) for p in trecho.pontos]
    cotas_previas = list(trecho.precomputados.cotas_metros)
    amostrador_efetivo = amostrador_cota
    if amostrador_efetivo is None and len(cotas_previas) == len(pts):
        mapa_cotas = {pts[i]: float(cotas_previas[i]) for i in range(len(pts))}
        amostrador_efetivo = lambda lat, lon: mapa_cotas.get(  # noqa: E731
            (round(lat * 10_000_000.0), round(lon * 10_000_000.0)), 0.0
        )

    precomp = calcular_precomputados_trecho_tobler(
        pts,
        modalidade=int(trecho.modalidade),
        sentido=int(trecho.sentido),
        amostrador_cota=amostrador_efetivo,
    )
    trecho.precomputados.CopyFrom(precomp)


def _mapa_possui_dados(mapa: croqui_pb2.MapaNavegacaoPico) -> bool:
    return bool(
        len(mapa.trechos) > 0
        or len(mapa.estacionamentos) > 0
        or len(mapa.destinos) > 0
        or len(mapa.marcos) > 0
        or mapa.HasField("base_vetorial")
    )


class NavegacaoController:
    """
    Orquestra todas as mutações sobre `Pico.mapa_navegacao` despachando exclusivamente
    comandos canônicos (`CmdAlterarCampo`, `CmdAlterarImagem`, `CmdMacro`) na pilha de Undo/Redo.
    """

    def __init__(self, model: CroquiModel, undo_stack: Any) -> None:
        self.model: CroquiModel = model
        self.undo_stack: Any = undo_stack
        self.contexto_atual_path: str | None = None

    def _obter_pico_readonly(self, indice_pico: int) -> Any:
        croqui = self.model.obter_croqui_readonly()
        if indice_pico < 0 or indice_pico >= len(croqui.picos):
            raise IndexError(f"Índice de pico fora de intervalo: {indice_pico}.")
        return croqui.picos[indice_pico]

    def obter_mapa_navegacao(self, indice_pico: int) -> croqui_pb2.MapaNavegacaoPico:
        """Retorna uma cópia mutável segura do `MapaNavegacaoPico` atual do pico."""
        pico = self._obter_pico_readonly(indice_pico)
        if pico.HasField("mapa_navegacao") and pico.mapa_navegacao.WhichOneof("arquivo") == "conteudo":
            copia: croqui_pb2.MapaNavegacaoPico = _copia_segura(pico.mapa_navegacao.conteudo)
            return copia
        return croqui_pb2.MapaNavegacaoPico()

    def listar_entidades_catalogo_pico(
        self,
        indice_pico: int,
    ) -> list[tuple[str, str, str]]:
        """Lista `(uid, nome, tipo)` de todos os `Grupo`, `Setor` e `Escalada` do pico."""
        pico = self._obter_pico_readonly(indice_pico)
        saida: list[tuple[str, str, str]] = []

        def _coletar_setor(setor_msg: Any) -> None:
            uid_s = str(getattr(setor_msg, "uid", "") or "").strip()
            nome_s = str(getattr(setor_msg, "nome", "") or "").strip()
            if uid_s:
                saida.append((uid_s, nome_s or uid_s, "setor"))
            for esc in setor_msg.escaladas:
                uid_e = str(getattr(esc, "uid", "") or "").strip()
                ramo = esc.WhichOneof("tipo")
                nome_e = (
                    str(getattr(getattr(esc, ramo), "nome", "") or "").strip()
                    if ramo
                    else ""
                )
                if uid_e:
                    saida.append((uid_e, nome_e or uid_e, "escalada"))

        for sg in pico.setores_ou_grupos:
            ramo_sg = sg.WhichOneof("tipo")
            if ramo_sg == "grupo" and sg.grupo.WhichOneof("arquivo") == "conteudo":
                grp = sg.grupo.conteudo
                uid_g = str(getattr(grp, "uid", "") or "").strip()
                nome_g = str(getattr(grp, "nome", "") or "").strip()
                if uid_g:
                    saida.append((uid_g, nome_g or uid_g, "grupo"))
                for arq_setor in grp.setores:
                    if arq_setor.WhichOneof("arquivo") == "conteudo":
                        _coletar_setor(arq_setor.conteudo)
            elif ramo_sg == "setor" and sg.setor.WhichOneof("arquivo") == "conteudo":
                _coletar_setor(sg.setor.conteudo)
        return saida

    def listar_uids_setores_e_grupos_pico(self, indice_pico: int) -> list[str]:
        """Retorna os `uid`s de todos os `Grupo` e `Setor` pertencentes ao pico."""
        return [
            uid
            for uid, _, tipo in self.listar_entidades_catalogo_pico(indice_pico)
            if tipo in ("grupo", "setor")
        ]

    def _despachar(self, cmd: ComandoEditor) -> None:
        if hasattr(self.undo_stack, "executar"):
            self.undo_stack.executar(cmd)
        else:
            self.undo_stack.push(cmd)

    def _aplicar_novo_mapa(
        self,
        indice_pico: int,
        novo_mapa: croqui_pb2.MapaNavegacaoPico,
        *,
        texto_comando: str,
        comandos_imagem_extras: Sequence[ComandoEditor] = (),
        pode_mesclar: bool = False,
        session_id: int | str | None = None,
    ) -> None:
        valor_conteudo: croqui_pb2.MapaNavegacaoPico | None = (
            novo_mapa if _mapa_possui_dados(novo_mapa) else None
        )
        cmd_mapa = CmdAlterarCampo(
            model=self.model,
            alvo=f"picos.{indice_pico}.mapa_navegacao",
            campo_nome="conteudo",
            valor_novo=valor_conteudo,
            context_path=self.contexto_atual_path,
            pode_mesclar=pode_mesclar and not comandos_imagem_extras,
            session_id=session_id if not comandos_imagem_extras else None,
        )
        cmd_mapa.setText(texto_comando)
        if comandos_imagem_extras:
            macro = CmdMacro(
                comandos=[*comandos_imagem_extras, cmd_mapa],
                texto=texto_comando,
            )
            self._despachar(macro)
        else:
            self._despachar(cmd_mapa)

    def integrar_mapa_proposto(
        self,
        indice_pico: int,
        mapa_proposto: croqui_pb2.MapaNavegacaoPico,
        *,
        amostrador_cota: Callable[[float, float], float] | None = None,
        texto_comando: str = "Integrar trilhas GPX",
    ) -> None:
        """Substitui/integra `mapa_proposto` no pico em uma operação atômica reversível."""
        self._obter_pico_readonly(indice_pico)
        copia: croqui_pb2.MapaNavegacaoPico = _copia_segura(mapa_proposto)
        for tr in copia.trechos:
            _normalizar_trecho_e_precomputados(tr, amostrador_cota=amostrador_cota)
        self._aplicar_novo_mapa(indice_pico, copia, texto_comando=texto_comando)

    def adicionar_trecho(
        self,
        indice_pico: int,
        pontos_e7: Sequence[tuple[int, int]],
        *,
        nome: str = "",
        modalidade: int = croqui_pb2.ModalidadeTrecho.TRILHA_FACIL,
        sentido: int = croqui_pb2.SentidoTrecho.BIDIRECIONAL,
        ocultar_exportacao_osm: bool = False,
    ) -> int:
        """Adiciona um novo `TrechoNavegacao` validado e retorna seu índice."""
        if len(pontos_e7) < 2:
            raise ValueError("Um trecho de navegação exige pelo menos 2 pontos.")
        mapa = self.obter_mapa_navegacao(indice_pico)
        novo = mapa.trechos.add(
            nome=nome,
            modalidade=modalidade,
            sentido=sentido,
            ocultar_exportacao_osm=ocultar_exportacao_osm,
        )
        for lat_e7, lon_e7 in pontos_e7:
            novo.pontos.add(latitude=int(lat_e7), longitude=int(lon_e7))
        _normalizar_trecho_e_precomputados(novo)
        idx = len(mapa.trechos) - 1
        self._aplicar_novo_mapa(indice_pico, mapa, texto_comando="Adicionar trecho de navegação")
        return idx

    def alterar_propriedades_trecho(
        self,
        indice_pico: int,
        indice_trecho: int,
        *,
        nome: str | None = None,
        modalidade: int | None = None,
        sentido: int | None = None,
        ocultar_exportacao_osm: bool | None = None,
        inverter_pontos: bool = False,
    ) -> None:
        """Atualiza metadados semânticos ou direção de um `TrechoNavegacao`."""
        mapa = self.obter_mapa_navegacao(indice_pico)
        tr = mapa.trechos[indice_trecho]
        if nome is not None:
            tr.nome = nome
        if modalidade is not None:
            tr.modalidade = modalidade  # type: ignore[assignment]
        if sentido is not None:
            tr.sentido = sentido  # type: ignore[assignment]
        if ocultar_exportacao_osm is not None:
            tr.ocultar_exportacao_osm = ocultar_exportacao_osm
        if inverter_pontos:
            pts_inv = [(p.latitude, p.longitude) for p in reversed(tr.pontos)]
            del tr.pontos[:]
            for la, lo in pts_inv:
                tr.pontos.add(latitude=la, longitude=lo)
            del tr.precomputados.cotas_metros[:]
        _normalizar_trecho_e_precomputados(tr)
        self._aplicar_novo_mapa(indice_pico, mapa, texto_comando="Alterar trecho de navegação")

    def mover_vertice_trecho(
        self,
        indice_pico: int,
        indice_trecho: int,
        indice_vertice: int,
        nova_coord_e7: tuple[int, int],
        *,
        mover_conectados: bool = True,
        pode_mesclar: bool = False,
        session_id: int | str | None = None,
    ) -> None:
        """
        Move um vértice de trecho; quando é extremidade (`0` ou `-1`) e `mover_conectados=True`,
        move conjuntamente todas as pontas e pontos ancorados na mesma coordenada `E7`.
        """
        mapa = self.obter_mapa_navegacao(indice_pico)
        tr_alvo = mapa.trechos[indice_trecho]
        pt_alvo = tr_alvo.pontos[indice_vertice]
        coord_antiga = (pt_alvo.latitude, pt_alvo.longitude)
        nova_lat, nova_lon = int(nova_coord_e7[0]), int(nova_coord_e7[1])

        eh_extremidade = indice_vertice in (0, len(tr_alvo.pontos) - 1)
        if mover_conectados and eh_extremidade:
            for tr in mapa.trechos:
                alterou_tr = False
                if (tr.pontos[0].latitude, tr.pontos[0].longitude) == coord_antiga:
                    tr.pontos[0].latitude = nova_lat
                    tr.pontos[0].longitude = nova_lon
                    alterou_tr = True
                if (tr.pontos[-1].latitude, tr.pontos[-1].longitude) == coord_antiga:
                    tr.pontos[-1].latitude = nova_lat
                    tr.pontos[-1].longitude = nova_lon
                    alterou_tr = True
                if alterou_tr:
                    _normalizar_trecho_e_precomputados(tr)
            for est in mapa.estacionamentos:
                if (est.localizacao.latitude, est.localizacao.longitude) == coord_antiga:
                    est.localizacao.latitude = nova_lat
                    est.localizacao.longitude = nova_lon
            for dest in mapa.destinos:
                if (dest.localizacao.latitude, dest.localizacao.longitude) == coord_antiga:
                    dest.localizacao.latitude = nova_lat
                    dest.localizacao.longitude = nova_lon
            for marco in mapa.marcos:
                if (marco.localizacao.latitude, marco.localizacao.longitude) == coord_antiga:
                    marco.localizacao.latitude = nova_lat
                    marco.localizacao.longitude = nova_lon
        else:
            pt_alvo.latitude = nova_lat
            pt_alvo.longitude = nova_lon
            _normalizar_trecho_e_precomputados(tr_alvo)

        self._aplicar_novo_mapa(
            indice_pico,
            mapa,
            texto_comando="Mover nó de navegação",
            pode_mesclar=pode_mesclar,
            session_id=session_id,
        )

    def inserir_vertice_trecho(
        self,
        indice_pico: int,
        indice_trecho: int,
        indice_segmento: int,
        coord_e7: tuple[int, int],
    ) -> int:
        """Insere um novo vértice no segmento `indice_segmento` de `trechos[indice_trecho]`."""
        mapa = self.obter_mapa_navegacao(indice_pico)
        tr = mapa.trechos[indice_trecho]
        pts = [(p.latitude, p.longitude) for p in tr.pontos]
        if indice_segmento < 0 or indice_segmento >= len(pts) - 1:
            raise ValueError(f"Segmento inválido ({indice_segmento}) para inserção de nó.")
        idx_novo = indice_segmento + 1
        pts.insert(idx_novo, (int(coord_e7[0]), int(coord_e7[1])))
        del tr.pontos[:]
        for la, lo in pts:
            tr.pontos.add(latitude=la, longitude=lo)
        del tr.precomputados.cotas_metros[:]
        _normalizar_trecho_e_precomputados(tr)
        self._aplicar_novo_mapa(indice_pico, mapa, texto_comando="Inserir nó em trecho de navegação")
        return idx_novo

    def remover_vertice_trecho(
        self,
        indice_pico: int,
        indice_trecho: int,
        indice_vertice: int,
    ) -> None:
        """Remove `pontos[indice_vertice]` preservando o mínimo topológico de 2 pontos."""
        mapa = self.obter_mapa_navegacao(indice_pico)
        tr = mapa.trechos[indice_trecho]
        if len(tr.pontos) <= 2:
            raise ValueError("Não é possível remover nó de um trecho com apenas 2 pontos.")
        del tr.pontos[indice_vertice]
        del tr.precomputados.cotas_metros[:]
        _normalizar_trecho_e_precomputados(tr)
        self._aplicar_novo_mapa(indice_pico, mapa, texto_comando="Remover nó de trecho de navegação")

    def dividir_trecho(
        self,
        indice_pico: int,
        indice_trecho: int,
        indice_segmento: int,
        ponto_corte_e7: tuple[int, int],
    ) -> tuple[int, int]:
        """Divide `trechos[indice_trecho]` em dois trechos conectados em `ponto_corte_e7`."""
        mapa = self.obter_mapa_navegacao(indice_pico)
        tr = mapa.trechos[indice_trecho]
        pts = [(p.latitude, p.longitude) for p in tr.pontos]
        if indice_segmento < 0 or indice_segmento >= len(pts) - 1:
            raise ValueError(f"Segmento inválido ({indice_segmento}) para fatiamento.")

        corte = (int(ponto_corte_e7[0]), int(ponto_corte_e7[1]))
        pts_1 = list(pts[: indice_segmento + 1])
        if pts_1[-1] != corte:
            pts_1.append(corte)
        pts_2 = [corte]
        for pt in pts[indice_segmento + 1 :]:
            if pts_2[-1] != pt:
                pts_2.append(pt)

        def _criar_sub(pontos_sub: Sequence[tuple[int, int]]) -> croqui_pb2.TrechoNavegacao:
            sub = croqui_pb2.TrechoNavegacao(
                nome=tr.nome,
                modalidade=tr.modalidade,
                sentido=tr.sentido,
                ocultar_exportacao_osm=tr.ocultar_exportacao_osm,
            )
            for la, lo in pontos_sub:
                sub.pontos.add(latitude=la, longitude=lo)
            _normalizar_trecho_e_precomputados(sub)
            return sub

        novos_trechos = [
            *mapa.trechos[:indice_trecho],
            _criar_sub(pts_1),
            _criar_sub(pts_2),
            *mapa.trechos[indice_trecho + 1 :],
        ]
        del mapa.trechos[:]
        mapa.trechos.extend(novos_trechos)
        self._aplicar_novo_mapa(indice_pico, mapa, texto_comando="Dividir trecho de navegação")
        return indice_trecho, indice_trecho + 1

    def juntar_trechos(self, indice_pico: int, indice_a: int, indice_b: int) -> int:
        """Funde dois trechos que compartilham exatamente uma extremidade `E7`."""
        if indice_a == indice_b:
            raise ValueError("Selecione dois trechos distintos para juntar.")
        mapa = self.obter_mapa_navegacao(indice_pico)
        ta = mapa.trechos[indice_a]
        tb = mapa.trechos[indice_b]
        pa_2d = [Ponto2D(float(p.latitude), float(p.longitude)) for p in ta.pontos]
        pb_2d = [Ponto2D(float(p.latitude), float(p.longitude)) for p in tb.pontos]
        unidos_2d = juntar_polilinhas_adjacentes_2d(pa_2d, pb_2d, tolerancia_conexao=0.5)
        if unidos_2d is None:
            raise ValueError(
                "Os trechos selecionados não possuem extremidades E7 adjacentes coincidentes."
            )
        unidos = [(round(pt.x), round(pt.y)) for pt in unidos_2d]

        fundido = croqui_pb2.TrechoNavegacao(
            nome=ta.nome or tb.nome,
            modalidade=ta.modalidade,
            sentido=ta.sentido,
            ocultar_exportacao_osm=ta.ocultar_exportacao_osm or tb.ocultar_exportacao_osm,
        )
        for la, lo in unidos:
            fundido.pontos.add(latitude=la, longitude=lo)
        _normalizar_trecho_e_precomputados(fundido)

        idx_menor = min(indice_a, indice_b)
        idx_maior = max(indice_a, indice_b)
        restantes = [
            t
            for idx, t in enumerate(mapa.trechos)
            if idx not in (idx_menor, idx_maior)
        ]
        restantes.insert(idx_menor, fundido)
        del mapa.trechos[:]
        mapa.trechos.extend(restantes)
        self._aplicar_novo_mapa(indice_pico, mapa, texto_comando="Juntar trechos de navegação")
        return idx_menor

    def adicionar_estacionamento(
        self,
        indice_pico: int,
        localizacao_e7: tuple[int, int],
        *,
        nome: str = "Estacionamento",
        tipo_veiculo: int = croqui_pb2.TipoAcessoVeiculo.PASSEIO,
        url_google_maps: str = "",
        descricao: str = "",
    ) -> int:
        """Adiciona um `EstacionamentoPico` e retorna seu índice."""
        mapa = self.obter_mapa_navegacao(indice_pico)
        est = mapa.estacionamentos.add(
            nome=nome,
            tipo_veiculo=tipo_veiculo,
            url_google_maps=url_google_maps,
            descricao=descricao,
        )
        est.localizacao.latitude = int(localizacao_e7[0])
        est.localizacao.longitude = int(localizacao_e7[1])
        idx = len(mapa.estacionamentos) - 1
        self._aplicar_novo_mapa(indice_pico, mapa, texto_comando="Adicionar estacionamento")
        return idx

    def atualizar_estacionamento(
        self,
        indice_pico: int,
        indice_est: int,
        *,
        localizacao_e7: tuple[int, int] | None = None,
        nome: str | None = None,
        tipo_veiculo: int | None = None,
        url_google_maps: str | None = None,
        descricao: str | None = None,
        pode_mesclar: bool = False,
        session_id: int | str | None = None,
    ) -> None:
        """Atualiza campos de um `EstacionamentoPico` existente."""
        mapa = self.obter_mapa_navegacao(indice_pico)
        est = mapa.estacionamentos[indice_est]
        if localizacao_e7 is not None:
            est.localizacao.latitude = int(localizacao_e7[0])
            est.localizacao.longitude = int(localizacao_e7[1])
        if nome is not None:
            est.nome = nome
        if tipo_veiculo is not None:
            est.tipo_veiculo = tipo_veiculo  # type: ignore[assignment]
        if url_google_maps is not None:
            est.url_google_maps = url_google_maps
        if descricao is not None:
            est.descricao = descricao
        self._aplicar_novo_mapa(
            indice_pico,
            mapa,
            texto_comando="Atualizar estacionamento",
            pode_mesclar=pode_mesclar,
            session_id=session_id,
        )

    def adicionar_destino(
        self,
        indice_pico: int,
        alvo_uid: str,
        localizacao_e7: tuple[int, int],
        *,
        poligono_area_e7: Sequence[tuple[int, int]] = (),
    ) -> int:
        """Adiciona um `PontoDestinoEscalada` referenciando `alvo_uid` e retorna seu índice."""
        mapa = self.obter_mapa_navegacao(indice_pico)
        dest = mapa.destinos.add(alvo_uid=alvo_uid.strip())
        dest.localizacao.latitude = int(localizacao_e7[0])
        dest.localizacao.longitude = int(localizacao_e7[1])
        for la, lo in poligono_area_e7:
            dest.poligono_area.add(latitude=int(la), longitude=int(lo))
        idx = len(mapa.destinos) - 1
        self._aplicar_novo_mapa(indice_pico, mapa, texto_comando="Adicionar destino de escalada")
        return idx

    def atualizar_destino(
        self,
        indice_pico: int,
        indice_dest: int,
        *,
        alvo_uid: str | None = None,
        localizacao_e7: tuple[int, int] | None = None,
        poligono_area_e7: Sequence[tuple[int, int]] | None = None,
        pode_mesclar: bool = False,
        session_id: int | str | None = None,
    ) -> None:
        """Atualiza vínculo, localização ou polígono de um `PontoDestinoEscalada`."""
        mapa = self.obter_mapa_navegacao(indice_pico)
        dest = mapa.destinos[indice_dest]
        if alvo_uid is not None:
            dest.alvo_uid = alvo_uid.strip()
        if localizacao_e7 is not None:
            dest.localizacao.latitude = int(localizacao_e7[0])
            dest.localizacao.longitude = int(localizacao_e7[1])
        if poligono_area_e7 is not None:
            del dest.poligono_area[:]
            for la, lo in poligono_area_e7:
                dest.poligono_area.add(latitude=int(la), longitude=int(lo))
        self._aplicar_novo_mapa(
            indice_pico,
            mapa,
            texto_comando="Atualizar destino de escalada",
            pode_mesclar=pode_mesclar,
            session_id=session_id,
        )

    def adicionar_marco(
        self,
        indice_pico: int,
        localizacao_e7: tuple[int, int],
        *,
        titulo: str = "Marco",
        tipo: int = croqui_pb2.TipoMarco.ORIENTACAO_BIFURCACAO,
        descricao: str = "",
        caminho_foto: str = "",
        bytes_foto_webp: bytes | None = None,
    ) -> int:
        """Adiciona um `MarcoNavegacao` (com foto WebP opcional em memória) e retorna seu índice."""
        mapa = self.obter_mapa_navegacao(indice_pico)
        marco = mapa.marcos.add(
            tipo=tipo,
            titulo=titulo,
            descricao=descricao,
            caminho_foto=caminho_foto,
        )
        marco.localizacao.latitude = int(localizacao_e7[0])
        marco.localizacao.longitude = int(localizacao_e7[1])
        cmds_img: list[ComandoEditor] = []
        if caminho_foto and bytes_foto_webp is not None:
            cmds_img.append(
                CmdAlterarImagem(
                    model=self.model,
                    nome_arquivo=caminho_foto,
                    bytes_novos=bytes_foto_webp,
                )
            )
        idx = len(mapa.marcos) - 1
        self._aplicar_novo_mapa(
            indice_pico,
            mapa,
            texto_comando="Adicionar marco de navegação",
            comandos_imagem_extras=cmds_img,
        )
        return idx

    def atualizar_marco(
        self,
        indice_pico: int,
        indice_marco: int,
        *,
        localizacao_e7: tuple[int, int] | None = None,
        titulo: str | None = None,
        tipo: int | None = None,
        descricao: str | None = None,
        caminho_foto: str | None = None,
        bytes_foto_webp: bytes | None = None,
        pode_mesclar: bool = False,
        session_id: int | str | None = None,
    ) -> None:
        """Atualiza campos ou foto WebP de um `MarcoNavegacao`."""
        mapa = self.obter_mapa_navegacao(indice_pico)
        marco = mapa.marcos[indice_marco]
        if localizacao_e7 is not None:
            marco.localizacao.latitude = int(localizacao_e7[0])
            marco.localizacao.longitude = int(localizacao_e7[1])
        if titulo is not None:
            marco.titulo = titulo
        if tipo is not None:
            marco.tipo = tipo  # type: ignore[assignment]
        if descricao is not None:
            marco.descricao = descricao
        cmds_img: list[ComandoEditor] = []
        if caminho_foto is not None:
            marco.caminho_foto = caminho_foto
            if caminho_foto and bytes_foto_webp is not None:
                cmds_img.append(
                    CmdAlterarImagem(
                        model=self.model,
                        nome_arquivo=caminho_foto,
                        bytes_novos=bytes_foto_webp,
                    )
                )
        self._aplicar_novo_mapa(
            indice_pico,
            mapa,
            texto_comando="Atualizar marco de navegação",
            comandos_imagem_extras=cmds_img,
            pode_mesclar=pode_mesclar,
            session_id=session_id,
        )

    def resolver_conflito_waypoint(
        self,
        indice_pico: int,
        categoria_ponto: str,
        indice_ponto: int,
        *,
        titulo: str = "",
        descricao: str = "",
        tipo_marco: int | None = None,
        alvo_uid: str | None = None,
    ) -> None:
        """
        Consolida todas as variantes em conflito de um waypoint em um único ponto final limpo,
        permitindo também promover um `MarcoNavegacao` para `PontoDestinoEscalada` via `alvo_uid`.
        """
        mapa = self.obter_mapa_navegacao(indice_pico)
        if categoria_ponto == "marco":
            marco = mapa.marcos[indice_ponto]
            if alvo_uid:
                dest = mapa.destinos.add(alvo_uid=alvo_uid.strip())
                dest.localizacao.CopyFrom(marco.localizacao)
                del mapa.marcos[indice_ponto]
            else:
                if titulo:
                    marco.titulo = titulo
                marco.descricao = descricao
                if tipo_marco is not None:
                    marco.tipo = tipo_marco  # type: ignore[assignment]
                del marco.variantes_conflito[:]
        elif categoria_ponto == "destino":
            dest = mapa.destinos[indice_ponto]
            if alvo_uid:
                dest.alvo_uid = alvo_uid.strip()
            del dest.variantes_conflito[:]
        else:
            raise ValueError(
                f"Categoria de ponto inválida para resolução de conflito: '{categoria_ponto}'."
            )
        self._aplicar_novo_mapa(indice_pico, mapa, texto_comando="Resolver conflito de waypoint")

    def excluir_selecao_em_lote(
        self,
        indice_pico: int,
        *,
        indices_trechos: Sequence[int] = (),
        vertices_trechos: Sequence[tuple[int, int]] = (),
        indices_estacionamentos: Sequence[int] = (),
        indices_destinos: Sequence[int] = (),
        indices_marcos: Sequence[int] = (),
    ) -> None:
        """Remove em lote trechos, vértices parciais e pontos selecionados em 1 comando atômico."""
        mapa = self.obter_mapa_navegacao(indice_pico)
        trechos_excluir = set(indices_trechos)
        verts_por_trecho: dict[int, set[int]] = defaultdict(set)
        for idx_t, idx_v in vertices_trechos:
            if idx_t not in trechos_excluir:
                verts_por_trecho[idx_t].add(idx_v)

        novos_trechos: list[croqui_pb2.TrechoNavegacao] = []
        for idx_t, tr in enumerate(mapa.trechos):
            if idx_t in trechos_excluir:
                continue
            if idx_t in verts_por_trecho:
                pts_filtrados = [
                    (p.latitude, p.longitude)
                    for idx_v, p in enumerate(tr.pontos)
                    if idx_v not in verts_por_trecho[idx_t]
                ]
                if len(pts_filtrados) < 2:
                    continue
                del tr.pontos[:]
                for la, lo in pts_filtrados:
                    tr.pontos.add(latitude=la, longitude=lo)
                del tr.precomputados.cotas_metros[:]
                _normalizar_trecho_e_precomputados(tr)
            novos_trechos.append(tr)

        del mapa.trechos[:]
        mapa.trechos.extend(novos_trechos)

        for idx_e in sorted(set(indices_estacionamentos), reverse=True):
            del mapa.estacionamentos[idx_e]
        for idx_d in sorted(set(indices_destinos), reverse=True):
            del mapa.destinos[idx_d]
        for idx_m in sorted(set(indices_marcos), reverse=True):
            del mapa.marcos[idx_m]

        self._aplicar_novo_mapa(indice_pico, mapa, texto_comando="Excluir seleção na navegação")

    def aplicar_base_vetorial_sincronizada(
        self,
        indice_pico: int,
        base_vetorial: croqui_pb2.BaseContextoVetorial,
        *,
        amostrador_cota: Callable[[float, float], float] | None = None,
    ) -> None:
        """Atualiza `base_vetorial` (OSM + curvas SRTM) e recalcula altimetria dos trechos."""
        mapa = self.obter_mapa_navegacao(indice_pico)
        mapa.base_vetorial.conteudo.CopyFrom(_copia_segura(base_vetorial))
        for tr in mapa.trechos:
            _normalizar_trecho_e_precomputados(tr, amostrador_cota=amostrador_cota)
        self._aplicar_novo_mapa(
            indice_pico,
            mapa,
            texto_comando="Sincronizar base vetorial OSM e relevo",
        )
