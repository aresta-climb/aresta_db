# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import io

import pytest
from PIL import Image

from editor.core.cliente_auth_supabase import ErroAutenticacaoSupabase
from editor.core.cliente_auth_supabase_fake import ClienteAuthSupabaseFake


def _gerar_png() -> bytes:
    img = Image.new("RGB", (64, 64), (20, 120, 220))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_fluxo_completo_otp_perfil_publico_r2_e_renovacao_em_memoria() -> None:
    fake = ClienteAuthSupabaseFake(codigo_otp_padrao="654321", nome_autor_inicial="")

    url_oauth = fake.obter_url_autorizacao_github("http://127.0.0.1:54321/callback")
    assert "provider=github" in url_oauth

    assert fake.solicitar_codigo_otp("escalador@arestaclimb.com") is True

    dados_sessao = fake.verificar_codigo_otp("escalador@arestaclimb.com", "654321")
    jwt = dados_sessao["access_token"]
    refresh = dados_sessao["refresh_token"]
    user_id = dados_sessao["user"]["id"]
    assert dados_sessao["user"]["email"] == "escalador@arestaclimb.com"

    # Primeiro login sem nome inicial não possui linha em public.perfis
    assert fake.consultar_perfil_publico(jwt, user_id) is None

    salvo = fake.salvar_perfil_publico(
        jwt=jwt,
        user_id=user_id,
        autor_nome_publico="Tonico",
        clube_associacao="FEMERJ",
        bytes_avatar_webp=_gerar_png(),
    )
    assert salvo["autor_nome_publico"] == "Tonico"
    assert salvo["clube_associacao"] == "FEMERJ"
    assert salvo["avatar_url"] is not None
    assert salvo["avatar_url"].startswith("https://serving.arestaclimb.com/perfil/")

    consultado = fake.consultar_perfil_publico(jwt, user_id)
    assert consultado is not None
    assert consultado["autor_nome_publico"] == "Tonico"

    revertido = fake.salvar_perfil_publico(
        jwt=jwt,
        user_id=user_id,
        autor_id_publico=salvo["autor_id_publico"],
        autor_nome_publico="Tonico",
        clube_associacao="Não sou associado",
        remover_avatar=True,
    )
    assert revertido["avatar_url"] is None
    assert revertido["clube_associacao"] is None

    renovado = fake.renovar_sessao(refresh)
    novo_jwt = renovado["access_token"]
    assert novo_jwt != jwt
    usuario_apos_renovar = fake.obter_usuario_atual(novo_jwt)
    assert usuario_apos_renovar["email"] == "escalador@arestaclimb.com"


def test_rejeita_otp_invalido_jwt_desconhecido_e_refresh_invalido() -> None:
    fake = ClienteAuthSupabaseFake(codigo_otp_padrao="123456")
    fake.solicitar_codigo_otp("autor@arestaclimb.com")

    with pytest.raises(ErroAutenticacaoSupabase) as exc_otp:
        fake.verificar_codigo_otp("autor@arestaclimb.com", "000000")
    assert exc_otp.value.codigo_status == 400

    with pytest.raises(ErroAutenticacaoSupabase) as exc_usr:
        fake.obter_usuario_atual("jwt_inexistente")
    assert exc_usr.value.codigo_status == 401

    with pytest.raises(ErroAutenticacaoSupabase):
        fake.consultar_perfil_publico("jwt_inexistente", "usr-1")

    with pytest.raises(ErroAutenticacaoSupabase):
        fake.enviar_avatar_r2("jwt_inexistente", _gerar_png())

    with pytest.raises(ErroAutenticacaoSupabase):
        fake.remover_midia_perfil_r2("jwt_inexistente")

    with pytest.raises(ErroAutenticacaoSupabase) as exc_perfil:
        fake.salvar_perfil_publico("jwt_inexistente", "usr-1", "Tonico")
    assert exc_perfil.value.codigo_status == 401

    with pytest.raises(ErroAutenticacaoSupabase) as exc_ref:
        fake.renovar_sessao("refresh_inexistente")
    assert exc_ref.value.codigo_status == 400

    # Fake com nome_autor_inicial já popula public.perfis e aceita enviar/remover avatar R2 direto
    fake_com_perfil = ClienteAuthSupabaseFake(
        codigo_otp_padrao="111222",
        nome_autor_inicial="Tonico",
        clube_inicial="FEMERJ",
    )
    sessao = fake_com_perfil.verificar_codigo_otp("tonico@arestaclimb.com", "111222")
    jwt_ok = sessao["access_token"]
    uid_ok = sessao["user"]["id"]
    assert fake_com_perfil.consultar_perfil_publico(jwt_ok, uid_ok) is not None
    url_r2 = fake_com_perfil.enviar_avatar_r2(jwt_ok, _gerar_png())
    assert url_r2.startswith("https://serving.arestaclimb.com/perfil/")
    fake_com_perfil.remover_midia_perfil_r2(jwt_ok)


def test_simulacao_deterministica_de_falha_proxima_chamada() -> None:
    fake = ClienteAuthSupabaseFake()
    fake.configurar_falha_proxima_chamada("token has expired or is invalid", codigo_status=403)

    with pytest.raises(ErroAutenticacaoSupabase) as exc:
        fake.solicitar_codigo_otp("autor@arestaclimb.com")
    assert exc.value.codigo_status == 403
    assert "expirou ou é inválido" in str(exc.value)

    assert fake.solicitar_codigo_otp("autor@arestaclimb.com") is True
