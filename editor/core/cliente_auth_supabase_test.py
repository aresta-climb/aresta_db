# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import io

import pytest
import responses
from PIL import Image

from aresta_api.openapi.generated.python.identidade_perfil import (
    TAMANHO_AVATAR_PX,
    validar_assinatura_webp,
    validar_autor_id_publico,
)
from editor.core.cliente_auth_supabase import (
    ClienteAuthSupabase,
    ErroAutenticacaoSupabase,
    converter_imagem_para_avatar_webp,
    gerar_autor_id_publico_nanoid14,
    traduzir_mensagem_erro_supabase,
)


@pytest.fixture
def cliente() -> ClienteAuthSupabase:
    return ClienteAuthSupabase(
        url_supabase="https://teste.supabase.co",
        chave_publica="sb_publishable_chave_teste",
        url_midia_perfil="https://serving.arestaclimb.com",
    )


def _criar_png_teste(largura: int = 800, altura: int = 600) -> bytes:
    img = Image.new("RGBA", (largura, altura), (255, 107, 0, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class TesteClienteAuthSupabase:
    """Testes comportamentais para o cliente REST do Supabase Auth, public.perfis e Cloudflare R2."""

    def teste_gerar_autor_id_publico_nanoid14_e_converter_imagem_para_webp_512(self) -> None:
        nanoid = gerar_autor_id_publico_nanoid14()
        assert validar_autor_id_publico(nanoid)

        png_bytes = _criar_png_teste(900, 500)
        webp_bytes = converter_imagem_para_avatar_webp(png_bytes)
        assert validar_assinatura_webp(webp_bytes)
        with Image.open(io.BytesIO(webp_bytes)) as img_webp:
            assert img_webp.format == "WEBP"
            assert img_webp.size == (TAMANHO_AVATAR_PX, TAMANHO_AVATAR_PX)

        # Bytes WebP 512x512 já válidos permanecem WebP 512x512
        webp_reconvertido = converter_imagem_para_avatar_webp(webp_bytes)
        assert validar_assinatura_webp(webp_reconvertido)

        with pytest.raises(ErroAutenticacaoSupabase):
            converter_imagem_para_avatar_webp(b"nao-e-imagem")

    @responses.activate
    def teste_solicitar_codigo_otp_sem_bearer_publishable_key(
        self, cliente: ClienteAuthSupabase
    ) -> None:
        responses.add(
            responses.POST,
            "https://teste.supabase.co/auth/v1/otp",
            json={"message": "OTP enviado com sucesso"},
            status=200,
        )

        resultado = cliente.solicitar_codigo_otp("escalador@arestaclimb.com")
        assert resultado is True

        chamada = responses.calls[0]
        assert chamada.request.headers["apikey"] == "sb_publishable_chave_teste"
        assert "Authorization" not in chamada.request.headers
        assert b'"email": "escalador@arestaclimb.com"' in chamada.request.body
        assert b'"create_user": true' in chamada.request.body

    def teste_instanciacao_padrao_possui_url_e_chave_publica_definidas(self) -> None:
        cliente_padrao = ClienteAuthSupabase()
        assert "supabase.co" in cliente_padrao.url_supabase
        assert len(cliente_padrao.chave_publica) > 20
        assert cliente_padrao.url_midia_perfil == "https://serving.arestaclimb.com"

    @responses.activate
    def teste_solicitar_codigo_otp_falha_lanca_excecao(self, cliente: ClienteAuthSupabase) -> None:
        responses.add(
            responses.POST,
            "https://teste.supabase.co/auth/v1/otp",
            json={"msg": "Email rate limit exceeded"},
            status=429,
        )

        with pytest.raises(ErroAutenticacaoSupabase) as info_erro:
            cliente.solicitar_codigo_otp("escalador@arestaclimb.com")

        assert "Limite de envio de e-mails" in str(info_erro.value)

    @responses.activate
    def teste_verificar_codigo_otp_sucesso_6_a_8_digitos(
        self, cliente: ClienteAuthSupabase
    ) -> None:
        responses.add(
            responses.POST,
            "https://teste.supabase.co/auth/v1/verify",
            json={
                "access_token": "jwt-token-123",
                "refresh_token": "refresh-token-456",
                "user": {
                    "id": "uuid-123",
                    "email": "escalador@arestaclimb.com",
                    "user_metadata": {"autor_nome_publico": "Tonico"},
                },
            },
            status=200,
        )

        resultado = cliente.verificar_codigo_otp("escalador@arestaclimb.com", "12345678")
        assert resultado["access_token"] == "jwt-token-123"
        assert "Authorization" not in responses.calls[0].request.headers

    @responses.activate
    def teste_verificar_codigo_otp_invalido_lanca_excecao(
        self, cliente: ClienteAuthSupabase
    ) -> None:
        responses.add(
            responses.POST,
            "https://teste.supabase.co/auth/v1/verify",
            json={"msg": "Token has expired or is invalid"},
            status=400,
        )

        with pytest.raises(ErroAutenticacaoSupabase) as info_erro:
            cliente.verificar_codigo_otp("escalador@arestaclimb.com", "000000")

        assert "código de acesso expirou ou é inválido" in str(info_erro.value)

    @responses.activate
    def teste_consultar_perfil_publico_existente_e_ausente(
        self, cliente: ClienteAuthSupabase
    ) -> None:
        assert cliente.consultar_perfil_publico("jwt-123", "   ") is None

        responses.add(
            responses.GET,
            "https://teste.supabase.co/rest/v1/perfis?user_id=eq.uuid-123&select=user_id,autor_id_publico,autor_nome_publico,avatar_url,clube_associacao",
            json=[],
            status=200,
        )
        assert cliente.consultar_perfil_publico("jwt-123", "uuid-123") is None
        assert responses.calls[0].request.headers["Authorization"] == "Bearer jwt-123"

        responses.add(
            responses.GET,
            "https://teste.supabase.co/rest/v1/perfis?user_id=eq.uuid-123&select=user_id,autor_id_publico,autor_nome_publico,avatar_url,clube_associacao",
            json=["invalido"],
            status=200,
        )
        assert cliente.consultar_perfil_publico("jwt-123", "uuid-123") is None

        responses.add(
            responses.GET,
            "https://teste.supabase.co/rest/v1/perfis?user_id=eq.uuid-123&select=user_id,autor_id_publico,autor_nome_publico,avatar_url,clube_associacao",
            json=[{"user_id": "uuid-123", "autor_id_publico": "curto", "autor_nome_publico": ""}],
            status=200,
        )
        assert cliente.consultar_perfil_publico("jwt-123", "uuid-123") is None

        responses.add(
            responses.GET,
            "https://teste.supabase.co/rest/v1/perfis?user_id=eq.uuid-123&select=user_id,autor_id_publico,autor_nome_publico,avatar_url,clube_associacao",
            json=[
                {
                    "user_id": "uuid-123",
                    "autor_id_publico": "x8siJek3FiG3aB",
                    "autor_nome_publico": "Tonico",
                    "avatar_url": None,
                    "clube_associacao": "FEMERJ",
                }
            ],
            status=200,
        )
        perfil = cliente.consultar_perfil_publico("jwt-123", "uuid-123")
        assert perfil is not None
        assert perfil["autor_nome_publico"] == "Tonico"
        assert perfil["clube_associacao"] == "FEMERJ"

        # Valida falhas explícitas de validação e resposta R2 sem avatar_url
        with pytest.raises(ErroAutenticacaoSupabase):
            cliente.salvar_perfil_publico("jwt-123", "uuid-123", "   ")

        responses.add(
            responses.PUT,
            "https://serving.arestaclimb.com/api/v1/perfil/midia/avatar.webp",
            json={"autor_id_publico": "x8siJek3FiG3aB"},
            status=200,
        )
        with pytest.raises(ErroAutenticacaoSupabase, match="não retornou a URL"):
            cliente.enviar_avatar_r2("jwt-123", _criar_png_teste(64, 64))

    @responses.activate
    def teste_salvar_perfil_publico_com_upload_r2_importacao_oauth_e_remocao(
        self, cliente: ClienteAuthSupabase
    ) -> None:
        # 1. Upload de foto local convertida para WebP 512x512 no R2
        responses.add(
            responses.POST,
            "https://teste.supabase.co/rest/v1/perfis?on_conflict=user_id",
            json=[],
            status=201,
        )
        responses.add(
            responses.PUT,
            "https://serving.arestaclimb.com/api/v1/perfil/midia/avatar.webp",
            json={
                "autor_id_publico": "x8siJek3FiG3aB",
                "avatar_url": f"https://serving.arestaclimb.com/perfil/x8siJek3FiG3aB/avatar.webp?v={'a' * 64}",
                "sha256": "a" * 64,
                "tamanho_bytes": 1024,
            },
            status=200,
        )
        responses.add(
            responses.POST,
            "https://teste.supabase.co/rest/v1/perfis?on_conflict=user_id",
            json=[],
            status=201,
        )
        responses.add(
            responses.PUT,
            "https://teste.supabase.co/auth/v1/user",
            json={"id": "uuid-123"},
            status=200,
        )

        salvo = cliente.salvar_perfil_publico(
            jwt="jwt-123",
            user_id="uuid-123",
            autor_id_publico="x8siJek3FiG3aB",
            autor_nome_publico="Tonico",
            clube_associacao="Não sou associado",
            bytes_avatar_webp=_criar_png_teste(300, 300),
        )
        assert salvo["autor_nome_publico"] == "Tonico"
        assert salvo["clube_associacao"] is None
        assert salvo["avatar_url"] is not None
        assert salvo["avatar_url"].startswith(
            "https://serving.arestaclimb.com/perfil/x8siJek3FiG3aB/avatar.webp"
        )
        assert b"nome_completo" not in responses.calls[-1].request.body

        # 2. Importação única de foto externa do GitHub OAuth e conversão para R2
        responses.add(
            responses.POST,
            "https://teste.supabase.co/rest/v1/perfis?on_conflict=user_id",
            json=[],
            status=201,
        )
        responses.add(
            responses.GET,
            "https://avatars.githubusercontent.com/u/12345",
            body=_criar_png_teste(200, 200),
            status=200,
            content_type="image/png",
        )
        responses.add(
            responses.PUT,
            "https://serving.arestaclimb.com/api/v1/perfil/midia/avatar.webp",
            json={
                "autor_id_publico": "x8siJek3FiG3aB",
                "avatar_url": f"https://serving.arestaclimb.com/perfil/x8siJek3FiG3aB/avatar.webp?v={'b' * 64}",
                "sha256": "b" * 64,
                "tamanho_bytes": 1024,
            },
            status=200,
        )
        responses.add(
            responses.POST,
            "https://teste.supabase.co/rest/v1/perfis?on_conflict=user_id",
            json=[],
            status=201,
        )
        responses.add(
            responses.PUT,
            "https://teste.supabase.co/auth/v1/user",
            json={"id": "uuid-123"},
            status=200,
        )

        importado = cliente.salvar_perfil_publico(
            jwt="jwt-123",
            user_id="uuid-123",
            autor_nome_publico="Tonico",
            clube_associacao="FEMERJ",
            avatar_url_atual="https://avatars.githubusercontent.com/u/12345",
        )
        assert importado["clube_associacao"] == "FEMERJ"
        assert importado["avatar_url"] is not None
        assert "v=" + ("b" * 64) in importado["avatar_url"]

        # 3. Reversão para avatar padrão Aresta remove mídia no R2
        responses.add(
            responses.POST,
            "https://teste.supabase.co/rest/v1/perfis?on_conflict=user_id",
            json=[],
            status=201,
        )
        responses.add(
            responses.DELETE,
            "https://serving.arestaclimb.com/api/v1/perfil/midia",
            json={"autor_id_publico": "x8siJek3FiG3aB", "arquivos_removidos": 1},
            status=200,
        )
        responses.add(
            responses.PUT,
            "https://teste.supabase.co/auth/v1/user",
            json={"id": "uuid-123"},
            status=200,
        )

        revertido = cliente.salvar_perfil_publico(
            jwt="jwt-123",
            user_id="uuid-123",
            autor_id_publico="x8siJek3FiG3aB",
            autor_nome_publico="Tonico",
            remover_avatar=True,
        )
        assert revertido["avatar_url"] is None

    @responses.activate
    def teste_renovar_sessao_e_obter_usuario_atual(self, cliente: ClienteAuthSupabase) -> None:
        responses.add(
            responses.POST,
            "https://teste.supabase.co/auth/v1/token?grant_type=refresh_token",
            json={"access_token": "novo-jwt", "refresh_token": "novo-refresh"},
            status=200,
        )
        resultado = cliente.renovar_sessao("refresh-antigo")
        assert resultado["access_token"] == "novo-jwt"
        assert "Authorization" not in responses.calls[0].request.headers

        responses.add(
            responses.GET,
            "https://teste.supabase.co/auth/v1/user",
            json={
                "id": "uuid-123",
                "email": "autor@arestaclimb.com",
                "user_metadata": {"full_name": "Nome GitHub"},
            },
            status=200,
        )
        usuario = cliente.obter_usuario_atual("jwt-valido")
        assert usuario["email"] == "autor@arestaclimb.com"
        assert responses.calls[1].request.headers["Authorization"] == "Bearer jwt-valido"

    @pytest.mark.parametrize(
        ("msg_original", "msg_esperada"),
        [
            (
                "For security purposes, you can only request this after 21 seconds.",
                "Por motivos de segurança, você só pode solicitar um novo código após 21 segundos.",
            ),
            (
                "For security purposes, you can only request this after 1 second.",
                "Por motivos de segurança, você só pode solicitar um novo código após 1 segundo.",
            ),
            (
                "For security purposes, you can only request this once every 60 seconds.",
                "Por motivos de segurança, você só pode solicitar um novo código a cada 60 segundos.",
            ),
            (
                "For security purposes, you can only request this once every 1 second.",
                "Por motivos de segurança, você só pode solicitar um novo código a cada 1 segundo.",
            ),
            (
                "Token has expired or is invalid",
                "O código de acesso expirou ou é inválido.",
            ),
            (
                "Email rate limit exceeded",
                "Limite de envio de e-mails atingido. Tente novamente mais tarde.",
            ),
            (
                "Invalid login credentials",
                "Credenciais de login inválidas.",
            ),
            (
                "Unsupported provider: provider is not enabled",
                "Provedor de autenticação não está habilitado no servidor.",
            ),
            (
                "Error getting user profile from external provider",
                "Não foi possível obter o perfil e e-mail da sua conta externa (GitHub).",
            ),
        ],
    )
    def teste_traduzir_mensagem_erro_supabase(self, msg_original: str, msg_esperada: str) -> None:
        assert traduzir_mensagem_erro_supabase(msg_original) == msg_esperada

    def teste_cliente_urls_fallbacks_loopback_e_variaveis_ambiente(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        assert traduzir_mensagem_erro_supabase("") == ""
        assert traduzir_mensagem_erro_supabase("Erro desconhecido") == "Erro desconhecido"
        cliente1 = ClienteAuthSupabase(url_supabase="   ")
        assert cliente1.url_supabase == "https://yzkhiaoqtxvvcyyuwmqg.supabase.co"
        cliente2 = ClienteAuthSupabase(url_supabase="invalido_sem_http")
        assert cliente2.url_supabase == "https://yzkhiaoqtxvvcyyuwmqg.supabase.co"

        monkeypatch.setenv("ARESTA_SUPABASE_URL", "http://127.0.0.1:19999/")
        monkeypatch.setenv("ARESTA_SUPABASE_PUBLISHABLE_KEY", "sb_publishable_dinamica")
        cliente_loopback = ClienteAuthSupabase()
        assert cliente_loopback.url_supabase == "http://127.0.0.1:19999"
        assert cliente_loopback.url_midia_perfil == "http://127.0.0.1:19999"
        assert cliente_loopback.chave_publica == "sb_publishable_dinamica"

        url_gh = cliente1.obter_url_autorizacao_github("http://localhost:55887/callback")
        assert "provider=github" in url_gh

    @responses.activate
    def teste_resposta_erro_nao_json_propaga_texto_bruto(
        self, cliente: ClienteAuthSupabase
    ) -> None:
        responses.add(
            responses.POST,
            "https://teste.supabase.co/auth/v1/otp",
            body="502 Bad Gateway",
            status=502,
            content_type="text/plain",
        )
        with pytest.raises(ErroAutenticacaoSupabase, match="502 Bad Gateway") as info_erro:
            cliente.solicitar_codigo_otp("escalador@arestaclimb.com")
        assert info_erro.value.codigo_status == 502
