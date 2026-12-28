# Design: Fechar Governança AST Zero e Expandir Cobertura Cross-Platform (Onda 4)

## Contexto

Com a conclusão da Onda 3 (`PR #215`), `unittest_mock` e `monkeypatch_mutacao` atingiram zero global e tornaram-se proibições absolutas. Restam em `tests/baseline_governanca_testes.json` apenas:
- 23 blocos `except` silenciosos fora de `editor/` (12 arquivos);
- 35 ocorrências de `pragma_no_cover` (20 arquivos, sendo 4 literais de string em `tests/governanca_testes*.py`);
- 347 chamadas privadas `._*()` em 35 arquivos de teste.

E em `tests/baseline_cobertura.json`, restam lacunas facilmente fecháveis em módulos não-monolíticos (como `editor/plataforma/windows/*` no Ubuntu CI, `QThread` workers sem propagação de `sys.settrace`, `coleta_de_betas/`, `serving/`, `migracoes/`, `editor/release_tools/bump_version.py` e `scripts/` auxiliares).

## Decisões Arquiteturais

1. **Detecção exata de `# pragma: no cover` via `tokenize.COMMENT`:**
   - Em `tests/governanca_testes.py`, trocar a busca textual `"pragma: no cover" in linha` por análise de tokens `tokenize.COMMENT` (ignorando linhas `if __name__ == "__main__"` e `if TYPE_CHECKING:`), eliminando falsos positivos quando um módulo ou teste menciona a string `"pragma: no cover"` em dados.

2. **Observabilidade de exceções fora de `editor/` (Princípio VIII):**
   - Cada um dos 23 blocos `except` amplos em `coleta_de_betas/`, `geoespacial/`, `migracoes/` e `scripts/` recebe `logging.warning(...)`/`logging.error(...)` explícito (ou estreitamento para exceção específica + log / propagação fail-fast quando o silenciamento esconder bug).

3. **Eliminação de chamadas privadas em testes (Princípio III):**
   - Para cada um dos 35 arquivos de teste com `._*()`:
     - Preferencialmente reescrever o teste para exercitar a API pública, eventos/sinais Qt ou estado observável;
     - Onde o método já constitui contrato operacional legítimo entre módulos ou ponto de extensão usado por UI/testes, promovê-lo para método público (sem prefixo `_`) mantendo coesão e tipagem estrita.

4. **Tolerância zero absoluta na Governança AST (remoção de `tests/baseline_governanca_testes.json`):**
   - Ao zerar todas as 5 métricas, remover `tests/baseline_governanca_testes.json` e simplificar `tests/governanca_testes.py` para `validar_governanca_zero(medido)` exigindo `0` em todas as métricas (mantendo 100% de cobertura linha+branch em `tests/governanca_testes.py`).

5. **Fechamento cross-platform de cobertura + `QThread` tracer:**
   - Aplicar `sys.settrace(sys.gettrace() or threading.gettrace())` + delegação para método filho nos `QThread.run()` sem cobertura (`painel_agente_ia.py`, `tela_de_abertura.py`, `gerenciador_agente_ia.py`, `tela_de_carregamento.py`), garantindo medição fiel em Windows e Linux.
   - Em `editor/plataforma/windows/integracao.py` e `servico_loja.py`, permitir execução de todos os caminhos determinísticos via injeção de dependência de plataforma/WinRT em ambos os SOs (Windows e Ubuntu CI).
   - Fechar lacunas de `missing_lines` em módulos não-monolíticos (`coleta_de_betas/`, `serving/`, `migracoes/`, `editor/controllers/`, `editor/caos/`, `editor/release_tools/`, `scripts/` auxiliares) e apertar `tests/baseline_cobertura.json` removendo os módulos em 100%.

6. **Jornada E2E, Robô Caótico e Smoke Test (Princípio V):**
   - Refatoração interna de governança, testes e observabilidade sem introdução de novas funcionalidades de produto ou artefatos empacotados; alterações extras no Robô Caótico e em `smoke_test_pacote.py` são `N/A` (ambos revalidados intactos).

## Riscos e Mitigações

- **Regressão de cobertura ao remover `# pragma: no cover` ou trocar testes de chamadas privadas por API pública:** cada frente paralela mede cobertura linha+branch antes e depois nos módulos que toca e garante saldo `<=` baseline.
- **Divergência Windows vs Ubuntu CI no ratchet de cobertura:** `tests/baseline_cobertura.json` só é apertado para módulos comprovadamente cobertos de forma independente de SO (incluindo os novos testes cross-platform de `editor/plataforma/windows/*`).
