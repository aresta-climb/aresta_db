# Proposal

## Why

Atualmente, quando um autor remove uma entidade traduzível no Aresta Editor (como uma via, setor, grupo, ponto de interesse, estacionamento, trecho, marco, patrocinador ou subpágina) ou quando uma Pull Request concorre com traduções recém-adicionadas na `main`, as entradas correspondentes em `i18n/<locale>.yaml` permanecem órfãs e fazem o compilador (`compilar_pacote_traducao(validar_uids_orfaos=True)`) rejeitar o build e a PR no CI. Como a proteção contra alucinação de UIDs já é garantida na porta de entrada pelo MCP (`aresta_salvar_traducoes_croqui`) e pela interface gráfica de traduções, falhar a compilação por entradas órfãs penaliza edições legítimas de autores sem oferecer recuperação automática.

> **Governança PEA (Dispensa Técnica Explícita):** esta mudança é uma correção de bug e saneamento interno confinada ao repositório `aresta_db` (Editor Desktop e pipeline de compilação/saneamento), sem alteração de contratos compartilhados em `aresta_api` nem introdução de nova funcionalidade de produto — dispensando PEA formal conforme o Princípio XI do `AGENTS.md`.

## What Changes

- **Poda reversível de traduções órfãs nos comandos do Editor (`Undo/Redo` + Diário):**
  - `CmdRemoverRepeated` e `CmdAlterarCampo` (nas modalidades `submensagem` e `oneof`) passam a capturar automaticamente as entradas de tradução em memória pertencentes aos UIDs efetivamente removidos do croqui, removendo-as no `redo()`, restaurando-as integralmente no `undo()` e serializando/deserializando esse snapshot no `GerenciadorDiario` (com anonimização quando `anonimizado=True`).
  - Operações de migração de entidades no `CroquiController` (`migrar_setor`, `migrar_escalada`, `migrar_pagina`) preservam explicitamente as traduções em memória ao mover entidades entre pais sem podá-las.
  - Limpar temporariamente um texto durante edição primitiva **não** poda traduções no comando (preservando `traducao_anterior` e o histórico caso o autor esteja reescrevendo o texto).
- **Poda automática e silenciosa de traduções órfãs na compilação e no saneamento (`corrigir_database` / `deploy_generated`):**
  - **BREAKING (interno em `traducoes_croqui.py`):** remove o parâmetro `validar_uids_orfaos` e o bloqueio de compilação por chaves órfãs em `compilar_pacote_traducao()`, passando a ignorar entradas `(uid, campo)` inexistentes no croqui sem lançar `ErroValidacaoTraducao`.
  - Introduz helpers puros `podar_sidecar_traducao()` e `podar_traducoes_orfas_disco()` em `editor/core/traducoes_croqui.py`, acionados automaticamente por `corrigir_database()` para limpar entradas órfãs dos arquivos `i18n/*.yaml` (removendo o arquivo e a pasta `i18n/` caso fiquem vazios) de forma idempotente.
  - Em `scripts/deploy_generated.py`, `_compilar_traducoes_croqui()` omite a geração de `.binarypb` para idiomas que ficarem sem nenhuma entrada válida após a poda e remove artefatos `.binarypb` obsoletos.

## Capabilities

### New Capabilities

### Modified Capabilities
- `traducoes-croquis`: altera o tratamento de chaves órfãs em sidecars `i18n/*.yaml` para poda automática reversível nos comandos de remoção do Editor (`Undo/Redo` e diário) e poda automática idempotente durante o saneamento (`corrigir_database`) e compilação (`compilar_pacote_traducao` / `deploy_generated`), removendo o erro bloqueante por chaves órfãs no build.

## Impact

- **Módulos de produção:** `editor/core/traducoes_croqui.py`, `editor/commands/comandos_protobuf.py`, `editor/controllers/croqui_controller.py`, `scripts/preparar_submissao_lib.py` e `scripts/deploy_generated.py`.
- **Testes espelhados 1:1:** `editor/core/traducoes_croqui_test.py`, `editor/commands/comandos_protobuf_test.py`, `editor/controllers/croqui_controller_test.py`, `scripts/preparar_submissao_lib_test.py` e `scripts/deploy_generated_test.py`.
- **Sem impacto em contratos externos:** nenhuma alteração em `aresta_api`, `aresta_backend` ou aplicativos móveis.
