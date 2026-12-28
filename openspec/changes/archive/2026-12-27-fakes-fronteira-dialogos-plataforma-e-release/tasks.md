# Tasks

## 1. Funil Unificado de Diálogos Qt e Views/Diálogos Leves

- [x] 1.1 Criar `editor/views/dialogos_sistema.py` (+ `dialogos_sistema_test.py`) e `editor/views/dialogos_sistema_fake.py` (+ `dialogos_sistema_fake_test.py`), integrar `editor/views/dialogos_mensagem.py` ao provedor ativo, migrar todas as chamadas diretas de `QFileDialog`, `QColorDialog`, `QInputDialog` e `QDesktopServices` em produção (removendo `# pragma: no cover` de wrappers modais), e estender a guarda AST em `editor/arquitetura_mvc_test.py`.
- [x] 1.2 Eliminar `unittest.mock` e `monkeypatch.setattr` usando `ProvedorDialogosSistemaFake` e dados reais em `area_drop_imagem_test.py`, `widget_card_mapa_test.py`, `dialogo_erro_salvamento_test.py`, `componentes_dialogo_imagem_test.py`, `dialogo_adicionar_mapa_test.py`, `dialogo_criar_escalada_test.py`, `dialogo_inserir_botao_markdown_test.py`, `dialogo_inserir_imagem_markdown_test.py`, `dialogo_perfil_autor_test.py`, `widget_campo_coordenada_e7_test.py`, `widget_mensagem_coordenada_test.py`, `widget_painel_referencias_test.py`, `tela_de_abertura_test.py` e `sincronizacao_pr_integracao_test.py`.

## 2. Ferramentas de Release (`editor/release_tools/`) sem Mocks nem Monkeypatch

- [x] 2.1 Injetar fronteiras opcionais (`executor`, `cliente_r2`, `argv`, HTTP loopback) em `editor/release_tools/` e eliminar 100% de `unittest.mock` e `monkeypatch.setattr` nos 12 testes: `bump_version_test.py`, `calculate_release_version_test.py`, `configurar_certificado_macos_test.py`, `empacotar_macos_dmg_test.py`, `gerar_feed_sparkle_cli_test.py`, `integracao_distribuicao_beta_test.py`, `publicador_r2_beta_test.py`, `publicador_r2_macos_test.py`, `publicar_beta_cli_test.py`, `publicar_flatpak_cli_test.py`, `publicar_flatpak_r2_test.py` e `publicar_macos_cli_test.py`.

## 3. Fakes de Plataforma Linux e macOS (`editor/plataforma/`)

- [x] 3.1 Criar Fakes determinísticos testados (`*_fake.py` + `*_fake_test.py`) e injeção limpa de adaptadores em `editor/plataforma/` eliminando 100% de `unittest.mock` e `monkeypatch.setattr` em `plataforma/__init___test.py`, `linux/integracao_test.py`, `linux/portal_keyring_test.py`, `macos/integracao_test.py` e `macos/sparkle_test.py`.

## 4. Core Auth/Submissão/Rede sem `responses`, Cobertura ACP e Validação Integrada

- [x] 4.1 Eliminar `unittest.mock`, `monkeypatch.setattr` e `responses` em `gerenciador_sessao_test.py`, `integracao_submissao_proxy_test.py`, `servico_submissao_test.py`, `servidor_celular_test.py`, `tunel_retransmissor_test.py`, `cliente_auth_supabase_test.py`, `integracao_auth_supabase_test.py` e usos de `responses` em `publish_controller_test.py`, removendo `"responses"` de `pyproject.toml` e `uv.lock`.
- [x] 4.2 Elevar cobertura comportamental de `editor/ia/cliente_acp.py` e `editor/ia/servidor_acp_fake.py`, apertar `tests/baseline_governanca_testes.json` e `tests/baseline_cobertura.json`, validar `ruff`, `mypy`, `governanca_testes_test.py`, `arquitetura_mvc_test.py` e suíte de testes alterados.

## Workflow follow-up

- Sincronizar delta spec `governanca-testes-e-cobertura`, arquivar `fakes-fronteira-dialogos-plataforma-e-release`, commitar com DCO (`git commit -s`), enviar branch `refactor/onda-2-fakes-fronteira-dialogos-plataforma` e abrir PR 3 empilhada sobre a Onda 1.
