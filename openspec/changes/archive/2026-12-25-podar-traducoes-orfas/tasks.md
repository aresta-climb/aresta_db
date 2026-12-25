## 1. Núcleo de Poda de Traduções e Compilação

- [x] 1.1 Em TDD (`editor/core/traducoes_croqui_test.py` -> `editor/core/traducoes_croqui.py`), adicionar `extrair_uids_de_mensagem`, `obter_traducoes_orfas_ao_remover`, `podar_sidecar_traducao` e `podar_traducoes_orfas_disco`, e realizar corte limpo removendo `validar_uids_orfaos` de `compilar_pacote_traducao` para ignorar entradas órfãs sem falhar o build
- [x] 1.2 Em TDD (`scripts/preparar_submissao_lib_test.py` -> `scripts/preparar_submissao_lib.py`), integrar `podar_traducoes_orfas_disco` em `corrigir_database` (podando `i18n/*.yaml`, removendo arquivos/pasta `i18n/` esvaziados, respeitando `persistir_no_disco=False`, mantendo validação Fail-Fast de `idioma_original`, BCP-47, YAML e SPDX)
- [x] 1.3 Em TDD (`scripts/deploy_generated_test.py` -> `scripts/deploy_generated.py`), atualizar `_compilar_traducoes_croqui` para chamar `compilar_pacote_traducao` sem `validar_uids_orfaos`, omitir `.binarypb` para idiomas que fiquem sem entidades e limpar pacotes `.binarypb` / pasta `traducoes/` obsoletos

## 2. Comandos de Histórico do Editor e Migrações

- [x] 2.1 Em TDD (`editor/commands/comandos_protobuf_test.py` -> `editor/commands/comandos_protobuf.py`), atualizar `CmdRemoverRepeated` e `CmdAlterarCampo` (modalidades `submensagem` e `oneof`) para capturar traduções órfãs via `obter_traducoes_orfas_ao_remover`, podá-las em `executar_redo()`, restaurá-las em `undo()`, serializá-las/deserializá-las de forma 100% passiva no `GerenciadorDiario` (com anonimização de `texto`) e preservar traduções ao limpar campos primitivos
- [x] 2.2 Em TDD (`editor/controllers/croqui_controller_test.py` -> `editor/controllers/croqui_controller.py`), passar `traducoes_removidas_memoria={}` (e `imagens_removidas_ram={}`) nas migrações `migrar_setor`, `migrar_escalada` e `migrar_pagina` e verificar com testes comportamentais a preservação de traduções em migrações e a poda com Undo/Redo nas exclusões

## 3. Verificação Final e Qualidade

- [x] 3.1 Executar suíte de testes comportamentais com verificação de 100% de cobertura nos módulos alterados, `editor/arquitetura_mvc_test.py`, `editor/core/serializacao_util_test.py`, `ruff check .`, `ruff format --check .`, `mypy editor scripts serving` e `scripts/validador_cabecalhos.py`

## Workflow follow-up

- Sincronizar delta specs para `openspec/specs/traducoes-croquis/spec.md`, validar com `openspec validate traducoes-croquis --type spec` e arquivar a mudança em `openspec/changes/archive/2026-12-25-podar-traducoes-orfas`
- Realizar commit com DCO (`-s`), push da branch `fix/podar-traducoes-orfas-editor-e-compilador`, abrir PR com declaração `Dispensa PEA`, aguardar CI 100% verde e executar merge na `main`
