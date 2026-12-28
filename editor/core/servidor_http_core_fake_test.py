# SPDX-License-Identifier: MPL-2.0
# Copyright (C) 2026 Aresta Climb Contributors

"""
Testes unitários espelhados para `ServidorHttpCoreFake` (100% cobertura linha e branch).
"""

from __future__ import annotations

import pytest
import requests

from editor.core.servidor_http_core_fake import (
    RequisicaoHttpCore,
    RespostaHttpCore,
    ServidorHttpCoreFake,
)


class TesteServidorHttpCoreFake:
    """Valida o contrato completo do servidor HTTP loopback de testes."""

    def teste_fila_fifo_retry_e_esgotamento_retorna_404(self) -> None:
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "POST",
                "/api/retry",
                status=500,
                corpo_json={"erro": "falha transitoria"},
            )
            srv.adicionar_resposta(
                "POST",
                "/api/retry",
                status=200,
                corpo_json={"ok": True},
                cabecalhos={"X-Tentativa": "2"},
            )

            resp1 = requests.post(f"{srv.url_base}/api/retry", json={"etapa": 1}, timeout=5)
            assert resp1.status_code == 500
            assert resp1.json() == {"erro": "falha transitoria"}

            resp2 = requests.post(f"{srv.url_base}/api/retry", json={"etapa": 2}, timeout=5)
            assert resp2.status_code == 200
            assert resp2.json() == {"ok": True}
            assert resp2.headers["X-Tentativa"] == "2"

            # Fila esgotada falha explicitamente com 404
            resp3 = requests.post(f"{srv.url_base}/api/retry", timeout=5)
            assert resp3.status_code == 404
            assert "Rota não registrada" in resp3.json()["erro"]

            assert len(srv.requisicoes) == 3
            assert srv.requisicoes[0].corpo_json == {"etapa": 1}
            assert srv.requisicoes[0].corpo_texto == '{"etapa": 1}'
            assert srv.requisicoes[2].corpo_json is None

            srv.limpar_requisicoes()
            assert srv.requisicoes == []

    def teste_matching_query_exata_caminho_sem_query_prefixo_e_todos_metodos(self) -> None:
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "GET",
                "/rest/v1/perfis?user_id=eq.u1",
                status=200,
                corpo_json=[{"id": "u1"}],
            )
            srv.adicionar_resposta(
                "GET",
                "/rest/v1/perfis",
                status=200,
                corpo_json=[{"id": "generico"}],
            )
            srv.adicionar_resposta(
                "PUT",
                "/midia/avatar",
                status=200,
                corpo_bytes=b"\x89PNG\r\n",
                content_type="image/png",
            )
            srv.adicionar_resposta(
                "DELETE",
                "/midia/avatar",
                status=204,
            )
            srv.adicionar_resposta(
                "PATCH",
                "/recurso/1",
                status=200,
                corpo_texto="atualizado",
            )
            srv.adicionar_resposta(
                "HEAD",
                "/saude",
                status=200,
                corpo_bytes=b"OK",
                cabecalhos={"X-Status": "vivo"},
            )

            r_query = requests.get(f"{srv.url_base}/rest/v1/perfis?user_id=eq.u1", timeout=5)
            assert r_query.json() == [{"id": "u1"}]

            r_sem_query = requests.get(f"{srv.url_base}/rest/v1/perfis?user_id=eq.outro", timeout=5)
            assert r_sem_query.json() == [{"id": "generico"}]
            assert srv.requisicoes[-1].caminho == "/rest/v1/perfis"
            assert srv.requisicoes[-1].query == "user_id=eq.outro"

            r_put = requests.put(
                f"{srv.url_base}/midia/avatar",
                data=b"binario",
                headers={"Authorization": "Bearer tok"},
                timeout=5,
            )
            assert r_put.status_code == 200
            assert r_put.content == b"\x89PNG\r\n"
            assert r_put.headers["Content-Type"] == "image/png"
            assert srv.requisicoes[-1].cabecalhos["authorization"] == "Bearer tok"

            r_del = requests.delete(f"{srv.url_base}/midia/avatar", timeout=5)
            assert r_del.status_code == 204
            assert r_del.content == b""

            r_patch = requests.request("PATCH", f"{srv.url_base}/recurso/1", data="x", timeout=5)
            assert r_patch.status_code == 200
            assert r_patch.text == "atualizado"

            r_head = requests.head(f"{srv.url_base}/saude", timeout=5)
            assert r_head.status_code == 200
            assert r_head.headers["X-Status"] == "vivo"
            assert r_head.content == b""

    def teste_manipulador_dinamico_prefixo_e_metodo_curinga(self) -> None:
        with ServidorHttpCoreFake() as srv:

            def _responder_prefixo(req: RequisicaoHttpCore) -> RespostaHttpCore:
                return RespostaHttpCore.de_json(
                    {"metodo": req.metodo, "caminho": req.caminho_completo}
                )

            srv.registrar_manipulador("GET", "/outro", lambda _req: RespostaHttpCore.de_texto("no"))
            srv.registrar_manipulador("*", "/dinamico/", _responder_prefixo, por_prefixo=True)

            resp = requests.post(f"{srv.url_base}/dinamico/item/42?a=1", timeout=5)
            assert resp.status_code == 200
            assert resp.json() == {"metodo": "POST", "caminho": "/dinamico/item/42?a=1"}

            # Rota que não casa nenhum manipulador retorna 404
            resp_404 = requests.get(f"{srv.url_base}/nao-existe", timeout=5)
            assert resp_404.status_code == 404

    def teste_desconexao_abrupta_dispara_connection_error(self) -> None:
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta("POST", "/queda", fechar_conexao=True)

            with pytest.raises(requests.ConnectionError):
                requests.post(f"{srv.url_base}/queda", json={"x": 1}, timeout=5)

            assert len(srv.requisicoes) == 1

    def teste_atraso_curto_conclui_e_atraso_longo_dispara_timeout_com_encerramento_limpo(
        self,
    ) -> None:
        with ServidorHttpCoreFake() as srv:
            srv.adicionar_resposta(
                "GET",
                "/lento-ok",
                status=200,
                corpo_texto="pronto",
                atraso_segundos=0.02,
            )
            srv.adicionar_resposta(
                "GET",
                "/lento-timeout",
                status=200,
                corpo_json={"nunca": True},
                atraso_segundos=2.0,
            )

            resp_ok = requests.get(f"{srv.url_base}/lento-ok", timeout=5)
            assert resp_ok.status_code == 200
            assert resp_ok.text == "pronto"

            with pytest.raises(requests.Timeout):
                requests.get(f"{srv.url_base}/lento-timeout", timeout=0.05)
