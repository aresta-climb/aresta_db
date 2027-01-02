# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from __future__ import annotations

import hashlib
from typing import Any, Literal

from aresta_api.openapi.generated.python.identidade_perfil import (
    CODIGO_ERRO_CONTA_EXCLUSAO_AGENDADA,
    construir_url_publica_midia_perfil,
    extrair_endereco_midia_perfil_de_url,
    normalizar_clube_associacao,
    normalizar_idioma_preferido,
    validar_autor_id_publico,
    validar_nome_publico_exibicao,
)
from aresta_api.openapi.generated.python.midia_perfil import (
    URL_SERVIDOR_PADRAO as URL_SERVIDOR_MIDIA_PADRAO,
)
from aresta_api.openapi.generated.python.perfil import LinhaPerfilPublico
from editor.core.cliente_auth_supabase import (
    CHAVE_METADADO_EDITOR_BLOQUEADO,
    IDIOMA_OTP_EDITOR_BCP47,
    IDIOMA_PREFERIDO_EDITOR,
    ErroAutenticacaoSupabase,
    ErroContaBloqueadaEditor,
    ErroRedeOfflineSupabase,
    converter_imagem_para_avatar_webp,
    gerar_autor_id_publico_nanoid14,
    usuario_possui_bloqueio_editor,
)

_ESCOPOS_LOGOUT_VALIDOS: frozenset[str] = frozenset({"local", "global", "others"})


class ClienteAuthSupabaseFake:
    """
    Dublê determinístico em memória para ClienteAuthSupabase (test-only).
    Simula OTP de 6 a 8 dígitos, `public.perfis`, avatares WebP no R2 e renovação de sessão sem rede.
    """

    def __init__(
        self,
        codigo_otp_padrao: str = "123456",
        nome_autor_inicial: str = "",
        clube_inicial: str | None = None,
        avatar_url_inicial: str | None = None,
        exclusao_agendada_inicial: str | None = None,
        idioma_preferido_inicial: str | None = None,
        url_midia_perfil: str = URL_SERVIDOR_MIDIA_PADRAO,
    ) -> None:
        self.codigo_otp_padrao: str = codigo_otp_padrao
        self.nome_autor_inicial: str = nome_autor_inicial
        self.clube_inicial: str | None = clube_inicial
        self.avatar_url_inicial: str | None = avatar_url_inicial
        self.exclusao_agendada_inicial: str | None = exclusao_agendada_inicial
        self.idioma_preferido_inicial: str | None = idioma_preferido_inicial
        self.url_midia_perfil: str = url_midia_perfil.rstrip("/")
        self.codigos_otp_por_email: dict[str, str] = {}
        self.idiomas_otp_por_email: dict[str, str] = {}
        self.usuarios_por_jwt: dict[str, dict[str, Any]] = {}
        self.perfis_por_user_id: dict[str, LinhaPerfilPublico] = {}
        self.avatares_r2_por_autor_id: dict[str, bytes] = {}
        self.jwt_por_refresh: dict[str, str] = {}
        self.sessoes_encerradas: list[tuple[str, str]] = []
        self.chamadas_cancelar_exclusao: list[str] = []
        self.chamadas_sincronizar_idioma: list[tuple[str, str]] = []
        self.emails_bloqueados_editor: set[str] = set()
        self.emails_banidos_global: set[str] = set()
        self._contador_tokens: int = 0
        self._falha_pendente: Exception | None = None
        self._falhas_por_metodo: dict[str, list[Exception]] = {}

    def configurar_falha_proxima_chamada(
        self,
        mensagem: str = "Falha simulada no Supabase",
        codigo_status: int = 500,
        codigo_erro: str | None = None,
        metodo: str | None = None,
    ) -> None:
        """Agenda uma falha HTTP determinística para a próxima chamada (global ou de um método)."""
        exc = ErroAutenticacaoSupabase(
            mensagem, codigo_status=codigo_status, codigo_erro=codigo_erro
        )
        if metodo:
            self._falhas_por_metodo.setdefault(metodo, []).append(exc)
        else:
            self._falha_pendente = exc

    def configurar_erro_offline_proxima_chamada(
        self,
        mensagem: str = "Sem conexão com a internet.",
        metodo: str | None = None,
    ) -> None:
        """Agenda uma falha de rede offline determinística para a próxima chamada."""
        exc = ErroRedeOfflineSupabase(mensagem)
        if metodo:
            self._falhas_por_metodo.setdefault(metodo, []).append(exc)
        else:
            self._falha_pendente = exc

    def _consumir_falha_se_houver(self, metodo: str = "") -> None:
        if metodo and self._falhas_por_metodo.get(metodo):
            raise self._falhas_por_metodo[metodo].pop(0)
        if self._falha_pendente is not None:
            exc = self._falha_pendente
            self._falha_pendente = None
            raise exc

    def definir_exclusao_agendada(self, user_id: str, exclusao_agendada_em: str | None) -> None:
        """Define ou limpa `exclusao_agendada_em` no perfil em memória do usuário."""
        perfil = self.perfis_por_user_id.get(user_id.strip())
        if perfil is not None:
            perfil["exclusao_agendada_em"] = exclusao_agendada_em

    def marcar_conta_purgada(self, user_id: str) -> None:
        """Remove a linha de `public.perfis` simulando purga definitiva concluída no servidor."""
        self.perfis_por_user_id.pop(user_id.strip(), None)

    def definir_bloqueio_editor(self, email_ou_user_id: str, bloqueado: bool = True) -> None:
        """Marca ou remove `app_metadata.editor_bloqueado` em memória por e-mail ou `user_id`."""
        alvo = email_ou_user_id.strip()
        alvo_lower = alvo.lower()
        if "@" in alvo:
            if bloqueado:
                self.emails_bloqueados_editor.add(alvo_lower)
            else:
                self.emails_bloqueados_editor.discard(alvo_lower)
        for usr in self.usuarios_por_jwt.values():
            email_usr = str(usr.get("email") or "").strip().lower()
            uid_usr = str(usr.get("id") or "").strip()
            if uid_usr == alvo or email_usr == alvo_lower:
                app_meta = usr.setdefault("app_metadata", {})
                app_meta[CHAVE_METADADO_EDITOR_BLOQUEADO] = bloqueado

    def definir_banimento_global(self, email: str, banido: bool = True) -> None:
        """Simula banimento global (`user_banned`) no GoTrue para o e-mail informado."""
        email_norm = email.strip().lower()
        if banido:
            self.emails_banidos_global.add(email_norm)
        else:
            self.emails_banidos_global.discard(email_norm)

    def obter_url_autorizacao_github(self, url_redirecionamento: str) -> str:
        """Retorna uma URL local simulada para autorização OAuth GitHub."""
        return (
            "http://127.0.0.1/auth/v1/authorize?"
            f"provider=github&scopes=read:user,user:email,public_repo&redirect_to={url_redirecionamento}"
        )

    def solicitar_codigo_otp(self, email: str) -> bool:
        """Registra o envio de um código OTP determinístico com o idioma BCP 47 canônico do Editor."""
        self._consumir_falha_se_houver("solicitar_codigo_otp")
        email_limpo = email.strip()
        self.codigos_otp_por_email[email_limpo] = self.codigo_otp_padrao
        self.idiomas_otp_por_email[email_limpo] = IDIOMA_OTP_EDITOR_BCP47
        return True

    def verificar_codigo_otp(self, email: str, token: str) -> dict[str, Any]:
        """Valida o código OTP de 6 a 8 dígitos e gera sessão determinística em memória."""
        self._consumir_falha_se_houver("verificar_codigo_otp")
        email_limpo = email.strip()
        token_limpo = token.strip()
        esperado = self.codigos_otp_por_email.get(email_limpo, self.codigo_otp_padrao)
        if token_limpo != esperado:
            raise ErroAutenticacaoSupabase("token has expired or is invalid", codigo_status=400)
        if email_limpo.lower() in self.emails_banidos_global:
            raise ErroContaBloqueadaEditor(
                "User is banned",
                codigo_status=400,
                codigo_erro="user_banned",
            )

        self._contador_tokens += 1
        jwt = f"jwt_fake_{self._contador_tokens}"
        refresh = f"refresh_fake_{self._contador_tokens}"
        user_id = f"usr_fake_{self._contador_tokens}"
        metadados: dict[str, Any] = {}
        if self.nome_autor_inicial.strip():
            autor_id = gerar_autor_id_publico_nanoid14()
            nome_limpo = self.nome_autor_inicial.strip()
            self.perfis_por_user_id[user_id] = {
                "user_id": user_id,
                "autor_id_publico": autor_id,
                "autor_nome_publico": nome_limpo,
                "avatar_url": self.avatar_url_inicial,
                "clube_associacao": self.clube_inicial,
                "exclusao_agendada_em": self.exclusao_agendada_inicial,
                "idioma_preferido": self.idioma_preferido_inicial,
            }
            metadados = {
                "autor_id_publico": autor_id,
                "autor_nome_publico": nome_limpo,
                "avatar_url": self.avatar_url_inicial,
                "clube_associacao": self.clube_inicial,
            }
        elif email_limpo in self.idiomas_otp_por_email:
            metadados = {"idioma_preferido": self.idiomas_otp_por_email[email_limpo]}
        app_metadata: dict[str, Any] = {}
        if email_limpo.lower() in self.emails_bloqueados_editor:
            app_metadata[CHAVE_METADADO_EDITOR_BLOQUEADO] = True
        usuario = {
            "id": user_id,
            "email": email_limpo,
            "user_metadata": metadados,
            "app_metadata": app_metadata,
        }
        self.usuarios_por_jwt[jwt] = usuario
        self.jwt_por_refresh[refresh] = jwt
        if usuario_possui_bloqueio_editor(usuario):
            self.encerrar_sessao(jwt, escopo="local")
            raise ErroContaBloqueadaEditor()
        return {
            "access_token": jwt,
            "refresh_token": refresh,
            "user": usuario,
        }

    def consultar_perfil_publico(self, jwt: str, user_id: str) -> LinhaPerfilPublico | None:
        """Consulta a linha de `public.perfis` em memória."""
        self._consumir_falha_se_houver("consultar_perfil_publico")
        if jwt not in self.usuarios_por_jwt:
            raise ErroAutenticacaoSupabase("invalid login credentials", codigo_status=401)
        perfil = self.perfis_por_user_id.get(user_id.strip())
        return dict(perfil) if perfil is not None else None  # type: ignore[return-value]

    def enviar_avatar_r2(self, jwt: str, dados_imagem: bytes) -> str:
        """Converte a imagem para `512x512` WebP e simula gravação no bucket R2 em memória."""
        self._consumir_falha_se_houver("enviar_avatar_r2")
        usuario = self.usuarios_por_jwt.get(jwt)
        if usuario is None:
            raise ErroAutenticacaoSupabase("invalid login credentials", codigo_status=401)
        uid = str(usuario.get("id") or "")
        perfil = self.perfis_por_user_id.get(uid)
        autor_id = (
            perfil["autor_id_publico"] if perfil is not None else gerar_autor_id_publico_nanoid14()
        )
        webp = converter_imagem_para_avatar_webp(dados_imagem)
        self.avatares_r2_por_autor_id[autor_id] = webp
        digest = hashlib.sha256(webp).hexdigest()
        return construir_url_publica_midia_perfil(autor_id, digest, base_url=self.url_midia_perfil)

    def remover_midia_perfil_r2(self, jwt: str) -> None:
        """Remove o avatar simulado do usuário em memória."""
        self._consumir_falha_se_houver("remover_midia_perfil_r2")
        usuario = self.usuarios_por_jwt.get(jwt)
        if usuario is None:
            raise ErroAutenticacaoSupabase("invalid login credentials", codigo_status=401)
        uid = str(usuario.get("id") or "")
        perfil = self.perfis_por_user_id.get(uid)
        if perfil is not None:
            self.avatares_r2_por_autor_id.pop(perfil["autor_id_publico"], None)

    def salvar_perfil_publico(
        self,
        jwt: str,
        user_id: str,
        autor_nome_publico: str,
        autor_id_publico: str | None = None,
        clube_associacao: str | None = None,
        bytes_avatar_webp: bytes | None = None,
        avatar_url_atual: str | None = None,
        remover_avatar: bool = False,
        idioma_preferido: str | None = None,
    ) -> LinhaPerfilPublico:
        """Persiste `public.perfis`, mídias R2 e `user_metadata` em memória."""
        self._consumir_falha_se_houver("salvar_perfil_publico")
        usuario = self.usuarios_por_jwt.get(jwt)
        if usuario is None:
            raise ErroAutenticacaoSupabase("invalid login credentials", codigo_status=401)

        nome_limpo = validar_nome_publico_exibicao(autor_nome_publico)
        clube_limpo = normalizar_clube_associacao(clube_associacao)
        idioma_limpo = normalizar_idioma_preferido(idioma_preferido)
        uid = user_id.strip() or str(usuario.get("id") or "usr_fake")
        existente = self.perfis_por_user_id.get(uid)
        if existente is not None and existente.get("exclusao_agendada_em") is not None:
            raise ErroAutenticacaoSupabase(
                CODIGO_ERRO_CONTA_EXCLUSAO_AGENDADA,
                codigo_status=403,
                codigo_erro="42501",
            )
        autor_id = (
            autor_id_publico.strip()
            if autor_id_publico and validar_autor_id_publico(autor_id_publico.strip())
            else (
                existente["autor_id_publico"]
                if existente is not None
                else gerar_autor_id_publico_nanoid14()
            )
        )
        idioma_final = (
            idioma_limpo
            if idioma_limpo is not None
            else (existente.get("idioma_preferido") if existente is not None else None)
        )

        avatar_limpo = (avatar_url_atual or "").strip()
        endereco_existente = (
            extrair_endereco_midia_perfil_de_url(avatar_limpo, base_url=self.url_midia_perfil)
            if (not remover_avatar and avatar_limpo)
            else None
        )
        avatar_canonico_existente = (
            avatar_limpo
            if (endereco_existente is not None and endereco_existente.autor_id_publico == autor_id)
            else None
        )

        linha: LinhaPerfilPublico = {
            "user_id": uid,
            "autor_id_publico": autor_id,
            "autor_nome_publico": nome_limpo,
            "avatar_url": avatar_canonico_existente,
            "clube_associacao": clube_limpo,
            "exclusao_agendada_em": None,
            "idioma_preferido": idioma_final,
        }
        self.perfis_por_user_id[uid] = linha

        if remover_avatar:
            self.avatares_r2_por_autor_id.pop(autor_id, None)
            linha["avatar_url"] = None
        elif bytes_avatar_webp is not None:
            webp = converter_imagem_para_avatar_webp(bytes_avatar_webp)
            self.avatares_r2_por_autor_id[autor_id] = webp
            digest = hashlib.sha256(webp).hexdigest()
            linha["avatar_url"] = construir_url_publica_midia_perfil(
                autor_id, digest, base_url=self.url_midia_perfil
            )

        usuario["id"] = uid
        usuario["user_metadata"] = {
            "autor_id_publico": autor_id,
            "autor_nome_publico": nome_limpo,
            "avatar_url": linha["avatar_url"],
            "clube_associacao": clube_limpo,
        }
        return dict(linha)  # type: ignore[return-value]

    def sincronizar_idioma_preferido(
        self,
        jwt: str,
        perfil_atual: LinhaPerfilPublico,
        idioma_preferido: str = IDIOMA_PREFERIDO_EDITOR,
    ) -> LinhaPerfilPublico:
        """Sincroniza `idioma_preferido` na linha de `public.perfis` em memória."""
        self._consumir_falha_se_houver("sincronizar_idioma_preferido")
        usuario = self.usuarios_por_jwt.get(jwt)
        if usuario is None:
            raise ErroAutenticacaoSupabase("invalid login credentials", codigo_status=401)
        idioma_limpo = normalizar_idioma_preferido(idioma_preferido)
        uid = str(perfil_atual.get("user_id") or "").strip()
        if not idioma_limpo or not uid:
            raise ErroAutenticacaoSupabase(
                "Perfil incompleto para sincronização de idioma preferido.",
                codigo_status=400,
            )
        existente = self.perfis_por_user_id.get(uid)
        if existente is not None and existente.get("exclusao_agendada_em") is not None:
            raise ErroAutenticacaoSupabase(
                CODIGO_ERRO_CONTA_EXCLUSAO_AGENDADA,
                codigo_status=403,
                codigo_erro="42501",
            )
        atualizado: LinhaPerfilPublico = {
            "user_id": uid,
            "autor_id_publico": str(perfil_atual["autor_id_publico"]),
            "autor_nome_publico": str(perfil_atual["autor_nome_publico"]),
            "avatar_url": perfil_atual.get("avatar_url"),
            "clube_associacao": perfil_atual.get("clube_associacao"),
            "exclusao_agendada_em": None,
            "idioma_preferido": idioma_limpo,
        }
        self.perfis_por_user_id[uid] = atualizado
        self.chamadas_sincronizar_idioma.append((uid, idioma_limpo))
        return dict(atualizado)  # type: ignore[return-value]

    def cancelar_exclusao_minha_conta(self, jwt: str) -> None:
        """Cancela a exclusão agendada da conta em memória (retorna PT404 se purgada)."""
        self._consumir_falha_se_houver("cancelar_exclusao_minha_conta")
        usuario = self.usuarios_por_jwt.get(jwt)
        if usuario is None:
            raise ErroAutenticacaoSupabase("invalid login credentials", codigo_status=401)
        uid = str(usuario.get("id") or "").strip()
        perfil = self.perfis_por_user_id.get(uid)
        if perfil is None:
            raise ErroAutenticacaoSupabase(
                "Perfil não encontrado.",
                codigo_status=404,
                codigo_erro="PT404",
            )
        perfil["exclusao_agendada_em"] = None
        self.chamadas_cancelar_exclusao.append(jwt)

    def encerrar_sessao(
        self,
        jwt: str,
        escopo: Literal["local", "global", "others"] = "local",
    ) -> None:
        """Revoga a sessão em memória respeitando escopo `local`, `global` ou `others`."""
        if escopo not in _ESCOPOS_LOGOUT_VALIDOS:
            raise ValueError(f"Escopo de logout inválido: {escopo!r}")
        self._consumir_falha_se_houver("encerrar_sessao")
        usuario = self.usuarios_por_jwt.get(jwt)
        if usuario is None:
            raise ErroAutenticacaoSupabase("invalid login credentials", codigo_status=401)
        uid = str(usuario.get("id") or "")
        self.sessoes_encerradas.append((jwt, escopo))
        if escopo == "global":
            jwts_usuario = [
                tok for tok, usr in list(self.usuarios_por_jwt.items()) if usr.get("id") == uid
            ]
            for tok in jwts_usuario:
                self.usuarios_por_jwt.pop(tok, None)
            for ref, tok in list(self.jwt_por_refresh.items()):
                if tok in jwts_usuario:
                    self.jwt_por_refresh.pop(ref, None)
        elif escopo == "local":
            self.usuarios_por_jwt.pop(jwt, None)
        else:
            for tok, usr in list(self.usuarios_por_jwt.items()):
                if usr.get("id") == uid and tok != jwt:
                    self.usuarios_por_jwt.pop(tok, None)

    def renovar_sessao(self, token_atualizacao: str) -> dict[str, Any]:
        """Emite novo par de tokens para um `refresh_token` válido."""
        self._consumir_falha_se_houver("renovar_sessao")
        jwt_antigo = self.jwt_por_refresh.get(token_atualizacao.strip())
        if jwt_antigo is None or jwt_antigo not in self.usuarios_por_jwt:
            raise ErroAutenticacaoSupabase("token has expired or is invalid", codigo_status=400)

        usuario = self.usuarios_por_jwt[jwt_antigo]
        self._contador_tokens += 1
        novo_jwt = f"jwt_fake_{self._contador_tokens}"
        novo_refresh = f"refresh_fake_{self._contador_tokens}"
        self.usuarios_por_jwt[novo_jwt] = usuario
        self.jwt_por_refresh[novo_refresh] = novo_jwt
        if usuario_possui_bloqueio_editor(usuario):
            self.encerrar_sessao(novo_jwt, escopo="local")
            raise ErroContaBloqueadaEditor()
        return {
            "access_token": novo_jwt,
            "refresh_token": novo_refresh,
            "user": usuario,
        }

    def obter_usuario_atual(self, jwt: str) -> dict[str, Any]:
        """Retorna os dados do usuário associado ao JWT em memória."""
        self._consumir_falha_se_houver("obter_usuario_atual")
        usuario = self.usuarios_por_jwt.get(jwt)
        if usuario is None:
            raise ErroAutenticacaoSupabase(
                "invalid JWT: unable to parse or verify signature, "
                "token has invalid claims: token is expired",
                codigo_status=403,
                codigo_erro="bad_jwt",
            )
        if usuario_possui_bloqueio_editor(usuario):
            raise ErroContaBloqueadaEditor()
        return usuario
