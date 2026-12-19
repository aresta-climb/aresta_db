# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

from __future__ import annotations

import io
import os
import re
import secrets
from typing import Any
from urllib.parse import quote

import requests
from PIL import Image, ImageOps

from aresta_api.openapi.generated.python.identidade_perfil import (
    LIMITE_BYTES_AVATAR_WEBP,
    QUALIDADE_AVATAR_WEBP,
    TAMANHO_AVATAR_PX,
    extrair_endereco_midia_perfil_de_url,
    normalizar_clube_associacao,
    validar_assinatura_webp,
    validar_autor_id_publico,
    validar_nome_publico_exibicao,
)
from aresta_api.openapi.generated.python.midia_perfil import (
    ROTA_ENVIAR_AVATAR_MIDIA_PERFIL,
    ROTA_REMOVER_MIDIA_PERFIL,
)
from aresta_api.openapi.generated.python.midia_perfil import (
    URL_SERVIDOR_PADRAO as URL_SERVIDOR_MIDIA_PADRAO,
)
from aresta_api.openapi.generated.python.perfil import (
    ROTA_ATUALIZAR_USUARIO_AUTH,
    ROTA_AUTORIZAR_OAUTH_AUTH,
    ROTA_CONSULTAR_PERFIS,
    ROTA_OBTER_USUARIO_AUTH,
    ROTA_SOLICITAR_OTP_AUTH,
    ROTA_TROCAR_TOKEN_AUTH,
    ROTA_UPSERT_PERFIL,
    ROTA_VERIFICAR_OTP_AUTH,
    URL_SERVIDOR_PADRAO,
    LinhaPerfilPublico,
    MetadadosUsuarioAuth,
    RequisicaoAtualizarUsuarioAuth,
    RequisicaoOtpEmailAuth,
    RequisicaoRefreshTokenAuth,
    RequisicaoVerificarOtpEmailAuth,
)

_URL_SUPABASE_FALLBACK = URL_SERVIDOR_PADRAO
_CHAVE_PUBLICA_FALLBACK = "sb_publishable_ZOrO8ix2EsWlSHEWrZr42A_JycWrAV3"
_ALFABETO_BASE62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
_REGEX_LOOPBACK = re.compile(r"^http://(127\.0\.0\.1|10\.0\.2\.2|localhost)(:|/|$)")

_URL_SUPABASE_PADRAO = (os.getenv("ARESTA_SUPABASE_URL") or "").strip() or _URL_SUPABASE_FALLBACK
_CHAVE_PUBLICA_PADRAO = (
    os.getenv("ARESTA_SUPABASE_PUBLISHABLE_KEY") or ""
).strip() or _CHAVE_PUBLICA_FALLBACK


def gerar_autor_id_publico_nanoid14() -> str:
    """Gera um identificador público NanoID Base62 de 14 caracteres criptograficamente seguro."""
    return "".join(secrets.choice(_ALFABETO_BASE62) for _ in range(14))


def converter_imagem_para_avatar_webp(dados_imagem: bytes) -> bytes:
    """
    Transcodifica qualquer imagem (PNG, JPEG, WebP, etc.) para WebP quadrado `512x512` (`q=80`)
    respeitando orientação EXIF e o teto de `512 KB` do contrato canônico `aresta_api`.
    """
    try:
        with Image.open(io.BytesIO(dados_imagem)) as img_bruta:
            if (
                validar_assinatura_webp(dados_imagem)
                and len(dados_imagem) <= LIMITE_BYTES_AVATAR_WEBP
                and img_bruta.size == (TAMANHO_AVATAR_PX, TAMANHO_AVATAR_PX)
            ):
                return dados_imagem
            img_corrigida = ImageOps.exif_transpose(img_bruta)
            img_rgba = img_corrigida.convert("RGBA")
            img_quadrada = ImageOps.fit(
                img_rgba,
                (TAMANHO_AVATAR_PX, TAMANHO_AVATAR_PX),
                method=Image.Resampling.LANCZOS,
            )
            buffer = io.BytesIO()
            img_quadrada.save(buffer, format="WEBP", quality=QUALIDADE_AVATAR_WEBP)
            webp_bytes = buffer.getvalue()
    except Exception as exc:
        raise ErroAutenticacaoSupabase(
            f"Não foi possível converter a imagem de perfil para WebP 512x512: {exc}"
        ) from exc

    return webp_bytes


def traduzir_mensagem_erro_supabase(mensagem: str) -> str:
    """Traduz mensagens técnicas comuns retornadas pelo Supabase Auth para português."""
    if not mensagem:
        return mensagem

    match_after = re.search(
        r"For security purposes, you can only request this after (\d+) seconds?",
        mensagem,
        re.IGNORECASE,
    )
    if match_after:
        segundos = int(match_after.group(1))
        unidade = "segundo" if segundos == 1 else "segundos"
        return (
            f"Por motivos de segurança, você só pode solicitar um novo código após "
            f"{segundos} {unidade}."
        )

    match_every = re.search(
        r"For security purposes, you can only request this once every (\d+) seconds?",
        mensagem,
        re.IGNORECASE,
    )
    if match_every:
        segundos = int(match_every.group(1))
        unidade = "segundo" if segundos == 1 else "segundos"
        return (
            f"Por motivos de segurança, você só pode solicitar um novo código a cada "
            f"{segundos} {unidade}."
        )

    traducoes_exatas = {
        "token has expired or is invalid": "O código de acesso expirou ou é inválido.",
        "invalid login credentials": "Credenciais de login inválidas.",
        "email rate limit exceeded": "Limite de envio de e-mails atingido. Tente novamente mais tarde.",
        "user already registered": "Usuário já cadastrado.",
        "unsupported provider: provider is not enabled": "Provedor de autenticação não está habilitado no servidor.",
        "error getting user profile from external provider": "Não foi possível obter o perfil e e-mail da sua conta externa (GitHub).",
    }

    msg_lower = mensagem.strip().lower()
    for chave, traducao in traducoes_exatas.items():
        if chave in msg_lower:
            return traducao

    return mensagem


class ErroAutenticacaoSupabase(Exception):
    """Exceção lançada quando ocorre um erro na autenticação ou sincronização de perfil."""

    def __init__(self, mensagem: str, codigo_status: int | None = None) -> None:
        super().__init__(traduzir_mensagem_erro_supabase(mensagem))
        self.codigo_status = codigo_status


class ClienteAuthSupabase:
    """
    Biblioteca cliente REST para autenticação via Supabase Auth (OTP 6-8 dígitos, GitHub OAuth),
    reconciliação de identidade pública unificada (`public.perfis`) e avatares WebP no Cloudflare R2.
    """

    def __init__(
        self,
        url_supabase: str | None = None,
        chave_publica: str | None = None,
        tempo_limite: int = 15,
        url_midia_perfil: str | None = None,
    ) -> None:
        url = (url_supabase or os.getenv("ARESTA_SUPABASE_URL") or "").strip()
        if not url.startswith("http://") and not url.startswith("https://"):
            url = _URL_SUPABASE_PADRAO
        self.url_supabase: str = url.rstrip("/")
        chave = (
            chave_publica or os.getenv("ARESTA_SUPABASE_PUBLISHABLE_KEY") or ""
        ).strip() or _CHAVE_PUBLICA_PADRAO
        self.chave_publica: str = chave
        self.tempo_limite: int = tempo_limite
        url_midia = (url_midia_perfil or os.getenv("ARESTA_MIDIA_PERFIL_URL") or "").strip()
        if url_midia.startswith("http://") or url_midia.startswith("https://"):
            self.url_midia_perfil: str = url_midia.rstrip("/")
        elif _REGEX_LOOPBACK.match(self.url_supabase):
            self.url_midia_perfil = self.url_supabase
        else:
            self.url_midia_perfil = URL_SERVIDOR_MIDIA_PADRAO.rstrip("/")

    def obter_url_autorizacao_github(self, url_redirecionamento: str) -> str:
        """Retorna a URL completa para início do fluxo OAuth com o GitHub via Supabase."""
        return (
            f"{self.url_supabase}{ROTA_AUTORIZAR_OAUTH_AUTH}?"
            f"provider=github&scopes=read:user,user:email,public_repo&redirect_to={url_redirecionamento}"
        )

    def _obter_cabecalhos(self, jwt: str | None = None) -> dict[str, str]:
        """
        Constrói os cabeçalhos HTTP do gateway Supabase.
        Não envia `Authorization: Bearer sb_publishable_...` em chamadas públicas não autenticadas.
        """
        cabecalhos: dict[str, str] = {
            "apikey": self.chave_publica,
            "Content-Type": "application/json",
        }
        token_limpo = (jwt or "").strip()
        if token_limpo:
            cabecalhos["Authorization"] = f"Bearer {token_limpo}"
        return cabecalhos

    def _tratar_resposta(self, resposta: requests.Response) -> dict[str, Any]:
        dados: dict[str, Any]
        try:
            res_json = resposta.json()
            dados = res_json if isinstance(res_json, dict) else {"resultado": res_json}
        except Exception as exc:
            from editor.core.registro_log import obter_logger

            obter_logger("auth_supabase").warning("Resposta não-JSON do Supabase Auth: %s", exc)
            dados = {"msg": resposta.text}

        if not resposta.ok:
            mensagem_erro = (
                dados.get("msg")
                or dados.get("message")
                or dados.get("error_description")
                or dados.get("error")
                or f"Erro HTTP {resposta.status_code}"
            )
            raise ErroAutenticacaoSupabase(str(mensagem_erro), codigo_status=resposta.status_code)

        return dados

    def solicitar_codigo_otp(self, email: str) -> bool:
        """Envia solicitação de código OTP por e-mail (6 a 8 dígitos conforme configuração do servidor)."""
        url = f"{self.url_supabase}{ROTA_SOLICITAR_OTP_AUTH}"
        payload: RequisicaoOtpEmailAuth = {"email": email.strip(), "create_user": True}

        resposta = requests.post(
            url,
            json=payload,
            headers=self._obter_cabecalhos(),
            timeout=self.tempo_limite,
        )
        self._tratar_resposta(resposta)
        return True

    def verificar_codigo_otp(self, email: str, token: str) -> dict[str, Any]:
        """Valida o código OTP de 6 a 8 dígitos e retorna os dados de sessão (`access_token`, `user`)."""
        url = f"{self.url_supabase}{ROTA_VERIFICAR_OTP_AUTH}"
        payload: RequisicaoVerificarOtpEmailAuth = {
            "type": "email",
            "email": email.strip(),
            "token": token.strip(),
        }

        resposta = requests.post(
            url,
            json=payload,
            headers=self._obter_cabecalhos(),
            timeout=self.tempo_limite,
        )
        return self._tratar_resposta(resposta)

    def consultar_perfil_publico(self, jwt: str, user_id: str) -> LinhaPerfilPublico | None:
        """
        Consulta a linha de `public.perfis` do usuário autenticado sob RLS.
        Retorna `None` quando o usuário ainda não completou o onboarding explícito de 1º login.
        """
        uid_limpo = user_id.strip()
        if not uid_limpo:
            return None
        url = (
            f"{self.url_supabase}{ROTA_CONSULTAR_PERFIS}"
            f"?user_id=eq.{quote(uid_limpo, safe='')}"
            "&select=user_id,autor_id_publico,autor_nome_publico,avatar_url,clube_associacao"
        )
        resposta = requests.get(
            url,
            headers=self._obter_cabecalhos(jwt=jwt),
            timeout=self.tempo_limite,
        )
        dados = self._tratar_resposta(resposta)
        lista = dados.get("resultado")
        if not isinstance(lista, list) or not lista:
            return None
        primeiro = lista[0]
        if not isinstance(primeiro, dict):
            return None
        nome = str(primeiro.get("autor_nome_publico") or "").strip()
        autor_id = str(primeiro.get("autor_id_publico") or "").strip()
        if not nome or not validar_autor_id_publico(autor_id):
            return None
        avatar_bruto = primeiro.get("avatar_url")
        clube_bruto = primeiro.get("clube_associacao")
        return {
            "user_id": str(primeiro.get("user_id") or uid_limpo),
            "autor_id_publico": autor_id,
            "autor_nome_publico": nome,
            "avatar_url": str(avatar_bruto).strip() if avatar_bruto else None,
            "clube_associacao": str(clube_bruto).strip() if clube_bruto else None,
        }

    def enviar_avatar_r2(self, jwt: str, dados_imagem: bytes) -> str:
        """Converte a imagem para `512x512` WebP (`q=80`) e envia ao Cloudflare R2 autenticado."""
        bytes_webp = converter_imagem_para_avatar_webp(dados_imagem)
        url = f"{self.url_midia_perfil}{ROTA_ENVIAR_AVATAR_MIDIA_PERFIL}"
        resposta = requests.put(
            url,
            data=bytes_webp,
            headers={
                "Authorization": f"Bearer {jwt.strip()}",
                "Content-Type": "image/webp",
            },
            timeout=self.tempo_limite,
        )
        dados = self._tratar_resposta(resposta)
        avatar_url = str(dados.get("avatar_url") or "").strip()
        if not avatar_url:
            raise ErroAutenticacaoSupabase(
                "O serviço de mídia R2 não retornou a URL pública do avatar."
            )
        return avatar_url

    def remover_midia_perfil_r2(self, jwt: str) -> None:
        """Remove `perfil/{autor_id_publico}/*` no Cloudflare R2 (*Fail-Fast*)."""
        url = f"{self.url_midia_perfil}{ROTA_REMOVER_MIDIA_PERFIL}"
        resposta = requests.delete(
            url,
            headers={"Authorization": f"Bearer {jwt.strip()}"},
            timeout=self.tempo_limite,
        )
        self._tratar_resposta(resposta)

    def _upsert_linha_perfis(self, jwt: str, linha: LinhaPerfilPublico) -> None:
        url = f"{self.url_supabase}{ROTA_UPSERT_PERFIL}?on_conflict=user_id"
        cabecalhos = self._obter_cabecalhos(jwt=jwt)
        cabecalhos["Prefer"] = "resolution=merge-duplicates,return=representation"
        resposta = requests.post(
            url,
            json=linha,
            headers=cabecalhos,
            timeout=self.tempo_limite,
        )
        self._tratar_resposta(resposta)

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
        """
        Salva o perfil unificado em `public.perfis`, processa upload/importação/remoção de avatar
        WebP `512x512` no Cloudflare R2 e sincroniza os metadados de `auth.users`.
        """
        try:
            nome_limpo = validar_nome_publico_exibicao(autor_nome_publico)
            clube_limpo = normalizar_clube_associacao(clube_associacao)
        except ValueError as exc:
            raise ErroAutenticacaoSupabase(str(exc), codigo_status=400) from exc

        autor_id = (
            autor_id_publico.strip()
            if autor_id_publico and validar_autor_id_publico(autor_id_publico.strip())
            else gerar_autor_id_publico_nanoid14()
        )
        avatar_canonico_existente = (
            avatar_url_atual.strip()
            if (
                not remover_avatar
                and avatar_url_atual
                and extrair_endereco_midia_perfil_de_url(avatar_url_atual.strip()) is not None
            )
            else None
        )

        # 1. Garante linha em public.perfis sob RLS antes do Worker R2 consultar posse do NanoID
        linha_inicial: LinhaPerfilPublico = {
            "user_id": user_id.strip(),
            "autor_id_publico": autor_id,
            "autor_nome_publico": nome_limpo,
            "avatar_url": avatar_canonico_existente,
            "clube_associacao": clube_limpo,
        }
        self._upsert_linha_perfis(jwt, linha_inicial)

        # 2. Upload, importação única de foto OAuth externa ou remoção no R2
        avatar_final = avatar_canonico_existente
        if remover_avatar:
            self.remover_midia_perfil_r2(jwt)
            avatar_final = None
        else:
            dados_upload = bytes_avatar_webp
            if (
                dados_upload is None
                and avatar_canonico_existente is None
                and avatar_url_atual
                and avatar_url_atual.strip().startswith(("http://", "https://"))
            ):
                res_ext = requests.get(avatar_url_atual.strip(), timeout=self.tempo_limite)
                if res_ext.ok and res_ext.content:
                    dados_upload = res_ext.content

            if dados_upload:
                avatar_final = self.enviar_avatar_r2(jwt, dados_upload)
                linha_inicial["avatar_url"] = avatar_final
                self._upsert_linha_perfis(jwt, linha_inicial)

        # 3. Sincroniza user_metadata no Supabase GoTrue sem gravar chaves legadas
        metadados: MetadadosUsuarioAuth = {
            "autor_id_publico": autor_id,
            "autor_nome_publico": nome_limpo,
            "avatar_url": avatar_final,
            "clube_associacao": clube_limpo,
        }
        payload_auth: RequisicaoAtualizarUsuarioAuth = {"data": metadados}
        resposta_auth = requests.put(
            f"{self.url_supabase}{ROTA_ATUALIZAR_USUARIO_AUTH}",
            json=payload_auth,
            headers=self._obter_cabecalhos(jwt=jwt),
            timeout=self.tempo_limite,
        )
        self._tratar_resposta(resposta_auth)

        return {
            "user_id": user_id.strip(),
            "autor_id_publico": autor_id,
            "autor_nome_publico": nome_limpo,
            "avatar_url": avatar_final,
            "clube_associacao": clube_limpo,
        }

    def renovar_sessao(self, token_atualizacao: str) -> dict[str, Any]:
        """Renova a sessão expirada do usuário utilizando o `refresh_token`."""
        url = f"{self.url_supabase}{ROTA_TROCAR_TOKEN_AUTH}?grant_type=refresh_token"
        payload: RequisicaoRefreshTokenAuth = {"refresh_token": token_atualizacao.strip()}

        resposta = requests.post(
            url,
            json=payload,
            headers=self._obter_cabecalhos(),
            timeout=self.tempo_limite,
        )
        return self._tratar_resposta(resposta)

    def obter_usuario_atual(self, jwt: str) -> dict[str, Any]:
        """Obtém os dados do usuário autenticado a partir do token JWT."""
        url = f"{self.url_supabase}{ROTA_OBTER_USUARIO_AUTH}"
        resposta = requests.get(
            url, headers=self._obter_cabecalhos(jwt=jwt), timeout=self.tempo_limite
        )
        return self._tratar_resposta(resposta)
