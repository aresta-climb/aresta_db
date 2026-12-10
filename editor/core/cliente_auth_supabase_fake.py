# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from __future__ import annotations

import hashlib
from typing import Any

from aresta_api.openapi.generated.python.identidade_perfil import (
    construir_url_publica_midia_perfil,
    normalizar_clube_associacao,
    validar_autor_id_publico,
    validar_nome_publico_exibicao,
)
from aresta_api.openapi.generated.python.perfil import LinhaPerfilPublico
from editor.core.cliente_auth_supabase import (
    ErroAutenticacaoSupabase,
    converter_imagem_para_avatar_webp,
    gerar_autor_id_publico_nanoid14,
)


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
    ) -> None:
        self.codigo_otp_padrao: str = codigo_otp_padrao
        self.nome_autor_inicial: str = nome_autor_inicial
        self.clube_inicial: str | None = clube_inicial
        self.avatar_url_inicial: str | None = avatar_url_inicial
        self.codigos_otp_por_email: dict[str, str] = {}
        self.usuarios_por_jwt: dict[str, dict[str, Any]] = {}
        self.perfis_por_user_id: dict[str, LinhaPerfilPublico] = {}
        self.avatares_r2_por_autor_id: dict[str, bytes] = {}
        self.jwt_por_refresh: dict[str, str] = {}
        self._contador_tokens: int = 0
        self._falha_pendente: tuple[str, int] | None = None

    def configurar_falha_proxima_chamada(
        self, mensagem: str = "Falha simulada no Supabase", codigo_status: int = 500
    ) -> None:
        """Agenda uma falha determinística para a próxima chamada de API."""
        self._falha_pendente = (mensagem, codigo_status)

    def _consumir_falha_se_houver(self) -> None:
        if self._falha_pendente is not None:
            mensagem, codigo = self._falha_pendente
            self._falha_pendente = None
            raise ErroAutenticacaoSupabase(mensagem, codigo_status=codigo)

    def obter_url_autorizacao_github(self, url_redirecionamento: str) -> str:
        """Retorna uma URL local simulada para autorização OAuth GitHub."""
        return (
            "http://127.0.0.1/auth/v1/authorize?"
            f"provider=github&scopes=read:user,user:email,public_repo&redirect_to={url_redirecionamento}"
        )

    def solicitar_codigo_otp(self, email: str) -> bool:
        """Registra o envio de um código OTP determinístico para o e-mail."""
        self._consumir_falha_se_houver()
        email_limpo = email.strip()
        self.codigos_otp_por_email[email_limpo] = self.codigo_otp_padrao
        return True

    def verificar_codigo_otp(self, email: str, token: str) -> dict[str, Any]:
        """Valida o código OTP de 6 a 8 dígitos e gera sessão determinística em memória."""
        self._consumir_falha_se_houver()
        email_limpo = email.strip()
        token_limpo = token.strip()
        esperado = self.codigos_otp_por_email.get(email_limpo, self.codigo_otp_padrao)
        if token_limpo != esperado:
            raise ErroAutenticacaoSupabase("token has expired or is invalid", codigo_status=400)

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
            }
            metadados = {
                "autor_id_publico": autor_id,
                "autor_nome_publico": nome_limpo,
                "avatar_url": self.avatar_url_inicial,
                "clube_associacao": self.clube_inicial,
            }
        usuario = {
            "id": user_id,
            "email": email_limpo,
            "user_metadata": metadados,
        }
        self.usuarios_por_jwt[jwt] = usuario
        self.jwt_por_refresh[refresh] = jwt
        return {
            "access_token": jwt,
            "refresh_token": refresh,
            "user": usuario,
        }

    def consultar_perfil_publico(self, jwt: str, user_id: str) -> LinhaPerfilPublico | None:
        """Consulta a linha de `public.perfis` em memória."""
        self._consumir_falha_se_houver()
        if jwt not in self.usuarios_por_jwt:
            raise ErroAutenticacaoSupabase("invalid login credentials", codigo_status=401)
        return self.perfis_por_user_id.get(user_id.strip())

    def enviar_avatar_r2(self, jwt: str, dados_imagem: bytes) -> str:
        """Converte a imagem para `512x512` WebP e simula gravação no bucket R2 em memória."""
        self._consumir_falha_se_houver()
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
        return construir_url_publica_midia_perfil(autor_id, digest)

    def remover_midia_perfil_r2(self, jwt: str) -> None:
        """Remove o avatar simulado do usuário em memória."""
        self._consumir_falha_se_houver()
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
    ) -> LinhaPerfilPublico:
        """Persiste `public.perfis`, mídias R2 e `user_metadata` em memória."""
        self._consumir_falha_se_houver()
        usuario = self.usuarios_por_jwt.get(jwt)
        if usuario is None:
            raise ErroAutenticacaoSupabase("invalid login credentials", codigo_status=401)

        nome_limpo = validar_nome_publico_exibicao(autor_nome_publico)
        clube_limpo = normalizar_clube_associacao(clube_associacao)
        uid = user_id.strip() or str(usuario.get("id") or "usr_fake")
        existente = self.perfis_por_user_id.get(uid)
        autor_id = (
            autor_id_publico.strip()
            if autor_id_publico and validar_autor_id_publico(autor_id_publico.strip())
            else (
                existente["autor_id_publico"]
                if existente is not None
                else gerar_autor_id_publico_nanoid14()
            )
        )

        linha: LinhaPerfilPublico = {
            "user_id": uid,
            "autor_id_publico": autor_id,
            "autor_nome_publico": nome_limpo,
            "avatar_url": None if remover_avatar else avatar_url_atual,
            "clube_associacao": clube_limpo,
        }
        self.perfis_por_user_id[uid] = linha

        if remover_avatar:
            self.avatares_r2_por_autor_id.pop(autor_id, None)
            linha["avatar_url"] = None
        elif bytes_avatar_webp is not None:
            webp = converter_imagem_para_avatar_webp(bytes_avatar_webp)
            self.avatares_r2_por_autor_id[autor_id] = webp
            digest = hashlib.sha256(webp).hexdigest()
            linha["avatar_url"] = construir_url_publica_midia_perfil(autor_id, digest)

        usuario["id"] = uid
        usuario["user_metadata"] = {
            "autor_id_publico": autor_id,
            "autor_nome_publico": nome_limpo,
            "avatar_url": linha["avatar_url"],
            "clube_associacao": clube_limpo,
        }
        return linha

    def renovar_sessao(self, token_atualizacao: str) -> dict[str, Any]:
        """Emite novo par de tokens para um `refresh_token` válido."""
        self._consumir_falha_se_houver()
        jwt_antigo = self.jwt_por_refresh.get(token_atualizacao.strip())
        if jwt_antigo is None or jwt_antigo not in self.usuarios_por_jwt:
            raise ErroAutenticacaoSupabase("token has expired or is invalid", codigo_status=400)

        usuario = self.usuarios_por_jwt[jwt_antigo]
        self._contador_tokens += 1
        novo_jwt = f"jwt_fake_{self._contador_tokens}"
        novo_refresh = f"refresh_fake_{self._contador_tokens}"
        self.usuarios_por_jwt[novo_jwt] = usuario
        self.jwt_por_refresh[novo_refresh] = novo_jwt
        return {
            "access_token": novo_jwt,
            "refresh_token": novo_refresh,
            "user": usuario,
        }

    def obter_usuario_atual(self, jwt: str) -> dict[str, Any]:
        """Retorna os dados do usuário associado ao JWT em memória."""
        self._consumir_falha_se_houver()
        usuario = self.usuarios_por_jwt.get(jwt)
        if usuario is None:
            raise ErroAutenticacaoSupabase("invalid login credentials", codigo_status=401)
        return usuario
