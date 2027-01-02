# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

import io

import pytest
from PIL import Image

from editor.core.cliente_auth_supabase import (
    IDIOMA_PREFERIDO_EDITOR,
    MENSAGEM_CONTA_BLOQUEADA_EDITOR,
    ErroAutenticacaoSupabase,
    ErroContaBloqueadaEditor,
    ErroRedeOfflineSupabase,
    eh_erro_rede_offline,
)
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
    assert fake.idiomas_otp_por_email["escalador@arestaclimb.com"] == "pt-BR"

    dados_sessao = fake.verificar_codigo_otp("escalador@arestaclimb.com", "654321")
    jwt = dados_sessao["access_token"]
    refresh = dados_sessao["refresh_token"]
    user_id = dados_sessao["user"]["id"]
    assert dados_sessao["user"]["email"] == "escalador@arestaclimb.com"
    assert dados_sessao["user"]["user_metadata"]["idioma_preferido"] == "pt-BR"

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
    assert salvo["avatar_url"].startswith("https://perfil.arestaclimb.com/")
    assert "/perfil/" not in salvo["avatar_url"]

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
    assert exc_usr.value.codigo_status == 403
    assert exc_usr.value.codigo_erro == "bad_jwt"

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
    assert url_r2.startswith("https://perfil.arestaclimb.com/")
    assert "/perfil/" not in url_r2
    fake_com_perfil.remover_midia_perfil_r2(jwt_ok)


def test_simulacao_deterministica_de_falha_proxima_chamada() -> None:
    fake = ClienteAuthSupabaseFake()
    fake.configurar_falha_proxima_chamada("token has expired or is invalid", codigo_status=403)

    with pytest.raises(ErroAutenticacaoSupabase) as exc:
        fake.solicitar_codigo_otp("autor@arestaclimb.com")
    assert exc.value.codigo_status == 403
    assert "expirou ou é inválido" in str(exc.value)

    assert fake.solicitar_codigo_otp("autor@arestaclimb.com") is True


def test_fake_bloqueio_granular_editor_e_banimento_global() -> None:
    fake = ClienteAuthSupabaseFake(nome_autor_inicial="Tonico")

    # 1. Bloqueio prévio por e-mail barra verificar_codigo_otp e revoga token emitido
    fake.definir_bloqueio_editor("moderado@arestaclimb.com", True)
    with pytest.raises(ErroContaBloqueadaEditor) as exc_otp:
        fake.verificar_codigo_otp("moderado@arestaclimb.com", "123456")
    assert str(exc_otp.value) == MENSAGEM_CONTA_BLOQUEADA_EDITOR
    assert len(fake.sessoes_encerradas) == 1

    # Remover bloqueio volta a permitir login normal sem afetar outras sessões ativas
    sessao_outro = fake.verificar_codigo_otp("outro@arestaclimb.com", "123456")
    fake.definir_bloqueio_editor("moderado@arestaclimb.com", False)
    sessao = fake.verificar_codigo_otp("moderado@arestaclimb.com", "123456")
    jwt = sessao["access_token"]
    refresh = sessao["refresh_token"]
    uid = sessao["user"]["id"]

    # 2. Bloqueio posterior por user_id barra apenas o alvo em obter_usuario_atual e renovar_sessao
    fake.definir_bloqueio_editor(uid, True)
    assert (
        fake.obter_usuario_atual(sessao_outro["access_token"])["email"] == "outro@arestaclimb.com"
    )
    with pytest.raises(ErroContaBloqueadaEditor):
        fake.obter_usuario_atual(jwt)
    with pytest.raises(ErroContaBloqueadaEditor):
        fake.renovar_sessao(refresh)

    # 3. Banimento global simula user_banned traduzido
    fake.definir_banimento_global("banido@arestaclimb.com", True)
    with pytest.raises(ErroContaBloqueadaEditor) as exc_ban:
        fake.verificar_codigo_otp("banido@arestaclimb.com", "123456")
    assert exc_ban.value.codigo_erro == "user_banned"
    assert str(exc_ban.value) == MENSAGEM_CONTA_BLOQUEADA_EDITOR
    fake.definir_banimento_global("banido@arestaclimb.com", False)
    assert fake.verificar_codigo_otp("banido@arestaclimb.com", "123456")["access_token"]


def test_fake_expoe_exclusao_agendada_e_bloqueia_mutacao_em_carencia() -> None:
    fake = ClienteAuthSupabaseFake(
        nome_autor_inicial="Tonico",
        exclusao_agendada_inicial="2027-01-03T04:15:00Z",
    )
    sessao = fake.verificar_codigo_otp("tonico@arestaclimb.com", "123456")
    jwt = sessao["access_token"]
    uid = sessao["user"]["id"]

    perfil = fake.consultar_perfil_publico(jwt, uid)
    assert perfil is not None
    assert perfil.get("exclusao_agendada_em") == "2027-01-03T04:15:00Z"

    with pytest.raises(ErroAutenticacaoSupabase) as exc_salvar:
        fake.salvar_perfil_publico(jwt, uid, "Outro Nome")
    assert exc_salvar.value.codigo_status == 403

    with pytest.raises(ErroAutenticacaoSupabase) as exc_idioma:
        fake.sincronizar_idioma_preferido(jwt, perfil, IDIOMA_PREFERIDO_EDITOR)
    assert exc_idioma.value.codigo_status == 403


def test_fake_cancelar_exclusao_limpa_carencia_e_permite_sincronizar_idioma() -> None:
    fake = ClienteAuthSupabaseFake(
        nome_autor_inicial="Tonico",
        exclusao_agendada_inicial="2027-01-03T04:15:00Z",
    )
    sessao = fake.verificar_codigo_otp("tonico@arestaclimb.com", "123456")
    jwt = sessao["access_token"]
    uid = sessao["user"]["id"]

    fake.cancelar_exclusao_minha_conta(jwt)

    perfil = fake.consultar_perfil_publico(jwt, uid)
    assert perfil is not None
    assert perfil.get("exclusao_agendada_em") is None
    assert fake.chamadas_cancelar_exclusao == [jwt]

    atualizado = fake.sincronizar_idioma_preferido(jwt, perfil, IDIOMA_PREFERIDO_EDITOR)
    assert atualizado.get("idioma_preferido") == "pt"
    assert fake.chamadas_sincronizar_idioma == [(uid, "pt")]


def test_fake_cancelar_exclusao_retorna_pt404_quando_conta_purgada_e_401_sem_jwt() -> None:
    fake = ClienteAuthSupabaseFake(nome_autor_inicial="Tonico")
    sessao = fake.verificar_codigo_otp("tonico@arestaclimb.com", "123456")
    jwt = sessao["access_token"]
    uid = sessao["user"]["id"]

    fake.marcar_conta_purgada(uid)

    with pytest.raises(ErroAutenticacaoSupabase) as exc_pt404:
        fake.cancelar_exclusao_minha_conta(jwt)
    assert exc_pt404.value.codigo_status == 404
    assert exc_pt404.value.codigo_erro == "PT404"

    with pytest.raises(ErroAutenticacaoSupabase) as exc_401:
        fake.cancelar_exclusao_minha_conta("jwt_desconhecido")
    assert exc_401.value.codigo_status == 401


def test_fake_salvar_perfil_preserva_idioma_existente_quando_omitido() -> None:
    fake = ClienteAuthSupabaseFake(
        nome_autor_inicial="Tonico",
        idioma_preferido_inicial="en",
    )
    sessao = fake.verificar_codigo_otp("tonico@arestaclimb.com", "123456")
    jwt = sessao["access_token"]
    uid = sessao["user"]["id"]

    fake.salvar_perfil_publico(jwt=jwt, user_id=uid, autor_nome_publico="Tonico Editado")
    consultado = fake.consultar_perfil_publico(jwt, uid)
    assert consultado is not None
    assert consultado.get("idioma_preferido") == "en"


def test_fake_encerrar_sessao_local_global_e_escopo_invalido() -> None:
    fake = ClienteAuthSupabaseFake(nome_autor_inicial="Tonico")
    sessao1 = fake.verificar_codigo_otp("tonico@arestaclimb.com", "123456")
    jwt1 = sessao1["access_token"]
    refresh1 = sessao1["refresh_token"]
    sessao2 = fake.renovar_sessao(refresh1)
    jwt2 = sessao2["access_token"]

    with pytest.raises(ValueError):
        fake.encerrar_sessao(jwt1, escopo="invalido")  # type: ignore[arg-type]

    fake.encerrar_sessao(jwt1, escopo="local")
    assert fake.sessoes_encerradas == [(jwt1, "local")]
    assert fake.obter_usuario_atual(jwt2)["email"] == "tonico@arestaclimb.com"

    fake.encerrar_sessao(jwt2, escopo="global")
    with pytest.raises(ErroAutenticacaoSupabase) as exc_revogado:
        fake.obter_usuario_atual(jwt2)
    assert exc_revogado.value.codigo_status == 403
    assert exc_revogado.value.codigo_erro == "bad_jwt"


def test_fake_simula_erro_offline_e_falha_por_metodo_com_codigo_erro() -> None:
    fake = ClienteAuthSupabaseFake(nome_autor_inicial="Tonico")
    sessao = fake.verificar_codigo_otp("tonico@arestaclimb.com", "123456")
    jwt = sessao["access_token"]
    uid = sessao["user"]["id"]

    fake.configurar_erro_offline_proxima_chamada("Sem rede", metodo="consultar_perfil_publico")
    # Chamada de outro método não consome erro direcionado
    assert fake.obter_usuario_atual(jwt)["id"] == uid
    with pytest.raises(ErroRedeOfflineSupabase) as exc_off:
        fake.consultar_perfil_publico(jwt, uid)
    assert eh_erro_rede_offline(exc_off.value) is True

    fake.configurar_falha_proxima_chamada(
        "RPC ausente",
        codigo_status=404,
        codigo_erro="PGRST202",
        metodo="cancelar_exclusao_minha_conta",
    )
    with pytest.raises(ErroAutenticacaoSupabase) as exc_rpc:
        fake.cancelar_exclusao_minha_conta(jwt)
    assert exc_rpc.value.codigo_status == 404
    assert exc_rpc.value.codigo_erro == "PGRST202"


def test_fake_cobre_definir_exclusao_offline_global_sincronizar_erros_e_logout_others() -> None:
    fake = ClienteAuthSupabaseFake(nome_autor_inicial="Tonico")
    s1 = fake.verificar_codigo_otp("tonico@arestaclimb.com", "123456")
    jwt1 = s1["access_token"]
    uid = s1["user"]["id"]
    s2 = fake.renovar_sessao(s1["refresh_token"])
    jwt2 = s2["access_token"]

    fake.definir_exclusao_agendada("uid_inexistente", "2027-01-08T00:00:00Z")
    fake.definir_exclusao_agendada(uid, "2027-01-08T00:00:00Z")
    perfil = fake.consultar_perfil_publico(jwt1, uid)
    assert perfil is not None and perfil.get("exclusao_agendada_em") == "2027-01-08T00:00:00Z"
    fake.definir_exclusao_agendada(uid, None)

    fake_sem_perfil = ClienteAuthSupabaseFake(nome_autor_inicial="")
    s_sem = fake_sem_perfil.verificar_codigo_otp("semperfil@arestaclimb.com", "123456")
    fake_sem_perfil.remover_midia_perfil_r2(s_sem["access_token"])

    fake.configurar_erro_offline_proxima_chamada("Offline global")
    with pytest.raises(ErroRedeOfflineSupabase):
        fake.obter_usuario_atual(jwt1)

    with pytest.raises(ErroAutenticacaoSupabase) as exc_sync_401:
        fake.sincronizar_idioma_preferido("jwt_invalido", perfil)
    assert exc_sync_401.value.codigo_status == 401

    with pytest.raises(ErroAutenticacaoSupabase) as exc_sync_400:
        fake.sincronizar_idioma_preferido(
            jwt1,
            {
                "user_id": "",
                "autor_id_publico": "x8siJek3FiG3aB",
                "autor_nome_publico": "Tonico",
                "avatar_url": None,
                "clube_associacao": None,
            },
        )
    assert exc_sync_400.value.codigo_status == 400

    with pytest.raises(ErroAutenticacaoSupabase) as exc_logout_401:
        fake.encerrar_sessao("jwt_invalido", escopo="local")
    assert exc_logout_401.value.codigo_status == 401

    fake.encerrar_sessao(jwt1, escopo="others")
    assert fake.obter_usuario_atual(jwt1)["id"] == uid
    with pytest.raises(ErroAutenticacaoSupabase) as exc_jwt2:
        fake.obter_usuario_atual(jwt2)
    assert exc_jwt2.value.codigo_status == 403
    assert exc_jwt2.value.codigo_erro == "bad_jwt"


def test_fake_valida_url_midia_perfil_posse_e_rejeita_legado_ou_oauth() -> None:
    hash_valido = "a" * 64
    fake_padrao = ClienteAuthSupabaseFake(nome_autor_inicial="Tonico")
    assert fake_padrao.url_midia_perfil == "https://perfil.arestaclimb.com"

    fake = ClienteAuthSupabaseFake(
        nome_autor_inicial="Tonico",
        url_midia_perfil="http://127.0.0.1:9876/",
    )
    assert fake.url_midia_perfil == "http://127.0.0.1:9876"
    sessao = fake.verificar_codigo_otp("tonico@arestaclimb.com", "123456")
    jwt = sessao["access_token"]
    uid = sessao["user"]["id"]
    perfil_inicial = fake.consultar_perfil_publico(jwt, uid)
    assert perfil_inicial is not None
    autor_id = perfil_inicial["autor_id_publico"]

    # Upload usa a origem configurada em url_midia_perfil
    url_enviada = fake.enviar_avatar_r2(jwt, _gerar_png())
    assert url_enviada.startswith(f"http://127.0.0.1:9876/{autor_id}/avatar.webp?v=")

    # Preserva URL canônica do próprio autor na mesma origem
    url_canonica = f"http://127.0.0.1:9876/{autor_id}/avatar.webp?v={hash_valido}"
    preservado = fake.salvar_perfil_publico(
        jwt=jwt,
        user_id=uid,
        autor_id_publico=autor_id,
        autor_nome_publico="Tonico",
        avatar_url_atual=url_canonica,
    )
    assert preservado["avatar_url"] == url_canonica

    # remover_avatar=True com URL canônica existente zera avatar_url e remove bytes em memória
    removido = fake.salvar_perfil_publico(
        jwt=jwt,
        user_id=uid,
        autor_id_publico=autor_id,
        autor_nome_publico="Tonico",
        avatar_url_atual=url_canonica,
        remover_avatar=True,
    )
    assert removido["avatar_url"] is None
    assert autor_id not in fake.avatares_r2_por_autor_id

    # Rejeita URL legada (serving.arestaclimb.com/perfil/), externa OAuth, origem divergente e outro autor
    for url_invalida in (
        f"https://serving.arestaclimb.com/perfil/{autor_id}/avatar.webp",
        "https://avatars.githubusercontent.com/u/1",
        f"https://perfil.arestaclimb.com/{autor_id}/avatar.webp?v={hash_valido}",
        f"http://127.0.0.1:9876/z9zzZzz9ZzZ9zZ/avatar.webp?v={hash_valido}",
    ):
        rejeitado = fake.salvar_perfil_publico(
            jwt=jwt,
            user_id=uid,
            autor_id_publico=autor_id,
            autor_nome_publico="Tonico",
            avatar_url_atual=url_invalida,
        )
        assert rejeitado["avatar_url"] is None
        assert fake.obter_usuario_atual(jwt)["user_metadata"]["avatar_url"] is None

    # Upload via salvar_perfil_publico também respeita url_midia_perfil
    com_upload = fake.salvar_perfil_publico(
        jwt=jwt,
        user_id=uid,
        autor_id_publico=autor_id,
        autor_nome_publico="Tonico",
        bytes_avatar_webp=_gerar_png(),
    )
    assert com_upload["avatar_url"] is not None
    assert com_upload["avatar_url"].startswith(f"http://127.0.0.1:9876/{autor_id}/avatar.webp?v=")
