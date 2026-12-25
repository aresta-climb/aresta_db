# Design

## Context

Veja `proposal.md` para a motivação completa. Atualmente:
- `editor/commands/comandos_protobuf.py` já implementa captura e restauração reversível de imagens órfãs em `CmdRemoverRepeated` via `obter_imagens_orfas_ao_remover()` (`editor/core/imagens_croqui.py`), mas não executa equivalente para o buffer `self._traducoes_em_memoria` do `CroquiModel`.
- `editor/core/traducoes_croqui.py` falha em `compilar_pacote_traducao(validar_uids_orfaos=True)` sempre que uma chave `(uid, campo)` em `i18n/<locale>.yaml` não existe no croqui, e `scripts/preparar_submissao_lib.py::corrigir_database` apenas verifica cabeçalhos SPDX em `i18n/*.yaml` sem podar entradas órfãs.
- A proteção contra UIDs inexistentes inseridos por IA ou humano já ocorre na escrita: `aresta_salvar_traducoes_croqui` (`editor/mcp/ferramentas_traducao.py`) rejeita qualquer `(uid, campo)` ausente da matriz traduzível atual.

## Goals / Non-Goals

**Goals:**
- Podar traduções órfãs de forma reversível (`Undo/Redo` + `GerenciadorDiario`) em todos os comandos do Editor que removem entidades com UIDs (`CmdRemoverRepeated` e `CmdAlterarCampo` em `submensagem`/`oneof`), espelhando o padrão já consolidado de `imagens_removidas_ram`.
- Garantir que operações de movimentação/migração de entidades (`migrar_setor`, `migrar_escalada`, `migrar_pagina` no `CroquiController`) **nunca** removam traduções da entidade movida.
- Podar automaticamente e de forma idempotente entradas órfãs em `i18n/*.yaml` no disco durante `corrigir_database()` (removendo arquivos/pasta `i18n/` vazios) e ignorar órfãos durante `compilar_pacote_traducao()` / `_compilar_traducoes_croqui()` (sem gerar `.binarypb` vazios).
- Manter 100% de cobertura comportamental em todos os módulos tocados, sem mocks em código interno e respeitando o orçamento de `< 8 ms` na thread principal Qt.

**Non-Goals:**
- Podar traduções ao limpar temporariamente um campo textual primitivo no Editor (ex.: apagar o texto de `descricao` para digitar outro) — nesse caso o buffer preserva `traducao_anterior`, e se o texto permanecer vazio no salvamento/compilação, `corrigir_database` / compilação poda o campo órfão.
- Alterar o contrato binário `PacoteTraducaoCroqui` em `aresta_api` ou o fluxo de validação de integridade Markdown/BCP-47.

## Decisions

### 1. Extração recursiva de UIDs e snapshot de traduções órfãs em `editor/core/traducoes_croqui.py`
- Criar funções puras no módulo existente `editor/core/traducoes_croqui.py` (Library-First, evitando pulverização desnecessária):
  - `extrair_uids_de_mensagem(msg: Any) -> list[str]`: percorre recursivamente mensagens Protobuf / `ReadOnlyProxy` e listas `repeated`, coletando todos os campos string `uid` não vazios.
  - `obter_traducoes_orfas_ao_remover(croqui_raiz, item_removido, traducoes_em_memoria, *, item_substituto=None) -> dict[str, dict[str, dict[str, dict[str, str]]]]`: usa `Counter` sobre os UIDs do `croqui_raiz` vs `item_removido` (descontando UIDs mantidos em `item_substituto`, caso exista) para identificar quais UIDs deixam de existir na árvore e capturar suas entradas em todos os idiomas no formato serializável `{idioma: {uid: {campo: {"texto", "hash_origem", "origem"}}}}`.
  - **Alternativa descartada:** recalcular `extrair_campos_traduziveis_croqui()` completo a cada comando de remoção — mais caro e também podaria campos de texto vazios fora da entidade removida. Comparar apenas `uid`s via `ListFields()` é $O(N)$ mínimo em memória (`< 1 ms`) e afeta exclusivamente as entidades deletadas.

### 2. Integração em `CmdRemoverRepeated`, `CmdAlterarCampo` e `CroquiController`
- **`CmdRemoverRepeated`:** recebe parâmetro opcional `traducoes_removidas_memoria: dict[str, dict[str, dict[str, dict[str, str]]]] | None = None`. Quando `None` (chamada ao vivo), calcula via `obter_traducoes_orfas_ao_remover()`. No `executar_redo()`, remove em lote via `model.aplicar_lote_traducoes_memoria(idioma, [(uid, campo, None), ...])`; no `undo()`, restaura em lote via `model.aplicar_lote_traducoes_memoria(idioma, [(uid, campo, EntradaTraducao(...)), ...])`. Na serialização, inclui `"traducoes_removidas_memoria"` (mascarando `texto` com `<str len=N>` quando `anonimizado=True`).
- **`CmdAlterarCampo`:** apenas para `modalidade in ("submensagem", "oneof")` (ex.: limpar `mapa_navegacao` ou trocar variante de `Escalada` de `via_multiplas_enfiadas` para `via_esportiva` eliminando `enfiadas`), captura `traducoes_removidas_memoria` comparando o valor antigo com o novo (`item_substituto`) e aplica remoção/restauração idênticas no `executar_redo()`/`undo()` e no diário. Para `primitivo`/`repeated_item`/`extensao`, não executa nenhuma captura.
- **`CroquiController` (`migrar_setor`, `migrar_escalada`, `migrar_pagina`):** passa explicitamente `traducoes_removidas_memoria={}` (e `imagens_removidas_ram={}`) ao `CmdRemoverRepeated` interno do `CmdMacro`, garantindo que mover uma entidade entre pais preserve 100% das suas traduções e imagens.

### 3. Corte limpo na compilação e poda em disco no `corrigir_database`
- **`compilar_pacote_traducao()`:** remove o parâmetro `validar_uids_orfaos` (Princípio VIII — corte limpo, sem ramificação morta) e ignora qualquer `(uid, campo)` ausente de `mapa_originais` sem lançar erro.
- **`podar_sidecar_traducao()` e `podar_traducoes_orfas_disco()`:**
  - `podar_sidecar_traducao(sidecar, chaves_validas)` retorna `(sidecar_podado_ou_none, qtd_removidas)`.
  - `podar_traducoes_orfas_disco(croqui_dir, campos_originais, *, idioma_original, persistir_no_disco=True)` carrega os sidecars (mantendo validações Fail-Fast de YAML/BCP-47/`idioma_original`), reescreve apenas os idiomas que efetivamente perderam chaves (via `salvar_sidecar_traducao`), remove `i18n/<loc>.yaml` quando ficar vazio e remove a pasta `i18n/` caso fique sem arquivos, retornando `True` somente se houve poda efetiva.
- **`corrigir_database()`:** quando `(pico_path / "i18n").is_dir()` possuir `*.yaml`, valida `idioma_original`, extrai `campos_originais` usando `croqui_data` e `cache_md` já em memória (zero re-leitura de `.md`) e chama `podar_traducoes_orfas_disco(..., persistir_no_disco=persistir_no_disco)`, atualizando `houve_modificacao` e `arquivos_sem_spdx`.
- **`_compilar_traducoes_croqui()` (`scripts/deploy_generated.py`):** chama `compilar_pacote_traducao()` sem `validar_uids_orfaos` e, se `not pacote.entidades` (todos os campos do idioma eram órfãos), pula a escrita do `.binarypb` para que a limpeza final remova qualquer artefato `.binarypb` obsoleto.

## Risks / Trade-offs

- **Risco:** `CmdRemoverRepeated` sendo usado por algum fluxo futuro de movimentação sem passar `traducoes_removidas_memoria={}` → **Mitigação:** documentar explicitamente na docstring de `CmdRemoverRepeated` (junto de `imagens_removidas_ram={}`) e cobrir os três fluxos reais de migração (`migrar_setor`, `migrar_escalada`, `migrar_pagina`) com testes comportamentais verificando preservação de traduções.
- **Risco:** `corrigir_database(..., persistir_no_disco=False)` no modo RAM de `deploy_generated` não deve gravar em disco → **Mitigação:** `podar_traducoes_orfas_disco` respeita `persistir_no_disco=False` (retornando `True` se haveria poda sem tocar no disco), e `_compilar_traducoes_croqui` compila limpo ignorando órfãos.
- **Risco:** Erros reais de `i18n/` (YAML inválido, idioma não suportado, link/imagem corrompido pela IA, `idioma_original` ausente) não podem ser engolidos → **Mitigação:** a poda atua estritamente sobre `(uid, campo)` ausentes do croqui; todas as demais validações Fail-Fast de `carregar_todos_sidecars_disco` e `validar_integridade_markdown` permanecem 100% ativas.
