## REMOVED Requirements

### Requirement: Ratchet Auto-Apertável para Mocks, Monkeypatch, Chamadas Privadas, Pragma e Except Silencioso
**Reason**: Toda a dívida legada de `unittest.mock`, `monkeypatch` mutável, chamadas a métodos privados em testes, `# pragma: no cover` e blocos `except` silenciosos fora de `editor/` foi reduzida a zero, eliminando a necessidade de `tests/baseline_governanca_testes.json`.
**Migration**: Todas as cinco métricas passam a ser aplicadas com tolerância zero absoluta diretamente pelo guardião AST em `tests/governanca_testes.py`.

## ADDED Requirements

### Requirement: Tolerância Zero Absoluta para Chamadas Privadas, Pragma No Cover e Except Silencioso
O guardião AST em `tests/governanca_testes.py` SHALL exigir contagem estritamente zero (sem arquivo de baseline legado) em toda a base Python para: chamadas a métodos privados `._*()` em testes (exceto `self._*`, `cls._*` e mutadores de modelo em `editor/models/*_test.py`), comentários `# pragma: no cover` fora dos blocos excluídos pelo `.coveragerc`, e blocos `except` amplos silenciosos fora de `editor/` e `coleta_de_betas/curadoria/`.

#### Scenario: Teste invoca método privado de objeto externo
- **WHEN** qualquer arquivo de teste fora de `editor/models/` chamar `obj._metodo_interno()` (onde `obj` não é `self` nem `cls`)
- **THEN** o guardião AST em `tests/governanca_testes_test.py` SHALL falhar imediatamente exigindo validação via API pública e comportamento observável

#### Scenario: Introdução de comentário `# pragma: no cover` ou `except` silencioso fora de `editor/`
- **WHEN** qualquer arquivo Python incluir comentário `# pragma: no cover` (detectado via tokenização, ignorando strings literais) ou bloco `except Exception:`/`except:` silencioso fora de `editor/`
- **THEN** o guardião AST SHALL falhar imediatamente sem aceitar cadastro em baseline
