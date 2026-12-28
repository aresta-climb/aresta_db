# Proposta — Onda 2: Fakes de Fronteira para Diálogos Qt, Plataforma, Release e HTTP

> **Governança PEA:** Dispensa explícita de PEA (Princípio XI do `AGENTS.md`) — refatoração interna de fronteiras de teste, bibliotecas `*_fake.py` test-only, cobertura e eliminação de mocks/monkeypatch sem alterar funcionalidades de produto nem contratos públicos de `aresta_api`.

## Why

Após a Onda 0 (guardião AST + ratchet de cobertura) e a Onda 1 (scripts, `build.py`, `serving` e remoção de `moto`), a maior parte da dívida restante de `unittest.mock` (~560 ocorrências), `monkeypatch.setattr` (~65 ocorrências) e da dependência `responses` concentra-se em quatro fronteiras externas que hoje carecem de injeção limpa ou Fakes determinísticos:

1. **Diálogos modais Qt / SO** (`QMessageBox`, `QFileDialog`, `QColorDialog`, `QInputDialog`, `QDesktopServices.openUrl`): 31 chamadas diretas espalhadas em produção obrigam ~18 arquivos de teste a usar `patch`/`monkeypatch.setattr` e geram `# pragma: no cover` artificiais.
2. **Ferramentas de release (`editor/release_tools/`)**: 12 arquivos de teste usam `patch` de `subprocess.run`, `boto3`, `urllib` e `sys.argv` em vez de `ExecutorBuildFake`, `ClienteR2Fake` e servidor HTTP loopback.
3. **Integrações de plataforma Linux e macOS (`editor/plataforma/`)**: 5 arquivos de teste usam `MagicMock`/`patch` em vez de Fakes determinísticos espelhados (`*_fake.py` + `*_fake_test.py`) como já existe em `editor/plataforma/windows/`.
4. **Fronteira HTTP/Git/Auth/WebSocket (`editor/core/`) e cobertura ACP (`editor/ia/`)**: 6 arquivos usam `responses` ou `patch("requests.*")` em vez de servidor HTTP loopback real / `ClienteAuthSupabaseFake`, e `editor/ia/cliente_acp.py` está em 55,5%.

## What Changes

- **Funil Unificado de Diálogos de Sistema (`editor/views/dialogos_sistema.py` + `editor/views/dialogos_sistema_fake.py` + `*_test.py`):**
  - Centraliza `QFileDialog`, `QColorDialog`, `QInputDialog`, `QDesktopServices.openUrl` e integra-se com `editor/views/dialogos_mensagem.py` (`QMessageBox`) por meio de um provedor substituível (`ProvedorDialogosSistema`) com `ProvedorDialogosSistemaFake` determinístico em memória.
  - Estende a guarda AST em `editor/arquitetura_mvc_test.py` para proibir chamadas diretas a `QFileDialog`, `QColorDialog`, `QInputDialog` e `QDesktopServices` em código de produção fora de `dialogos_sistema.py` (com exceções documentadas para `bloqueador_rede.py` e `servico_loja.py`).
  - Remove `unittest.mock`, `monkeypatch.setattr` e `# pragma: no cover` artificiais nas views/diálogos leves (~14 arquivos).
- **Release Tools sem mocks (`editor/release_tools/`):**
  - Injeta `executor`, `cliente_r2`, `argv`, fluxos e URL base nos módulos de release, migrando os 12 arquivos `*_test.py` para `ExecutorBuildFake`, `ClienteR2Fake` e HTTP loopback real.
- **Fakes de Plataforma Linux/macOS (`editor/plataforma/`):**
  - Introduz adaptadores/fakes determinísticos testados (`*_fake.py` + `*_fake_test.py`) para fronteiras de SO (D-Bus/SecretService/Keyring, PyObjC/Sparkle, `subprocess`), zerando `unittest.mock` e `monkeypatch.setattr` nos 5 testes de plataforma.
- **Core Auth/Submissão/Rede sem `responses` nem mocks + Cobertura ACP:**
  - Migra testes de auth/submissão/rede (`cliente_auth_supabase_test.py`, `integracao_auth_supabase_test.py`, `integracao_submissao_proxy_test.py`, `servico_submissao_test.py`, `gerenciador_sessao_test.py`, `servidor_celular_test.py`, `tunel_retransmissor_test.py`, `tela_de_abertura_test.py` e usos de `responses` em `publish_controller_test.py`) para servidor HTTP loopback real (`ThreadingHTTPServer`), repositório Git real em `tmp_path` e Fakes determinísticos; remove `"responses"` de `pyproject.toml` e `uv.lock`.
  - Eleva a cobertura comportamental de `editor/ia/cliente_acp.py` e `editor/ia/servidor_acp_fake.py`.

## Capabilities

### Modified Capabilities
- `governanca-testes-e-cobertura`: adiciona o requisito de funil centralizado obrigatório de diálogos modais do sistema (`editor/views/dialogos_sistema.py` + guarda AST em `editor/arquitetura_mvc_test.py`).

## Impact

- Código de produção: `editor/views/dialogos_sistema.py` (novo), `editor/views/dialogos_mensagem.py`, 12 views/controllers que hoje chamam diálogos Qt diretamente, `editor/release_tools/*.py`, `editor/plataforma/{linux,macos}/*.py`, `editor/core/{servico_submissao,gerenciador_sessao,servidor_celular,tunel_retransmissor}.py`.
- Bibliotecas test-only: `editor/views/dialogos_sistema_fake.py` + `*_test.py`, fakes de plataforma Linux/macOS + `*_test.py`, e utilitário HTTP loopback se necessário.
- Dependências: remoção de `"responses"` de `pyproject.toml` + `uv.lock`.
- Baselines: aperto expressivo de `tests/baseline_governanca_testes.json` e `tests/baseline_cobertura.json`.
