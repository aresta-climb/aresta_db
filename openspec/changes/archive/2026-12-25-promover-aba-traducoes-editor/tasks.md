## 1. Corte Limpo da Flag `--habilitar-traducoes` e Exposição Padrão

- [x] 1.1 Atualizar `editor/core/flags_experimentais_test.py` (TDD Red) para remover `--habilitar-traducoes` / `FlagsExperimentais.traducoes` e garantir que `idioma_original` nunca fique oculto em `campos_ocultos_croqui()` (apenas `acp` e `navegacao` permanecem experimentais)
- [x] 1.2 Remover `FLAG_HABILITAR_TRADUCOES`, `FlagsExperimentais.traducoes` e o gate de `idioma_original` em `editor/core/flags_experimentais.py`
- [x] 1.3 Remover `TAREFAS_TRADUCOES_QUALIDADE` e o parâmetro `incluir_traducoes` em `editor/core/avaliador_nota_qualidade.py`, `editor/core/carregador_croqui.py`, `editor/views/widget_painel_qualidade.py` e `editor/mcp/ferramentas_conhecimento.py` (mantendo apenas `incluir_navegacao`), atualizando os testes correspondentes (`avaliador_nota_qualidade_test.py`, `carregador_croqui_test.py`, `widget_painel_qualidade_test.py`, `ferramentas_conhecimento_test.py`)
- [x] 1.4 Promover a aba `Traduções` (`acao_nav_traducoes`, `page:traducoes`, captura `traducoes`) em `editor/legacy_views/area_principal.py` e as ferramentas `aresta_listar_traducoes_pendentes` / `aresta_salvar_traducoes_croqui` em `editor/mcp/registro_ferramentas.py` para ativos por padrão sem gate de flag, atualizando `area_principal_test.py`, `main_test.py`, `registro_ferramentas_test.py`, `ferramentas_traducao_test.py`, `widget_editor_dados_test.py` e `sessao_headless_test.py`
- [x] 1.5 Atualizar `editor/README.md` e `editor/views/README.md` refletindo a promoção de Traduções para estável padrão e verificar que não restou nenhuma referência obsoleta no repositório

## 2. Integração Completa ao Robô Caótico (`editor/caos/`)

- [x] 2.1 Adicionar testes em `editor/caos/oraculos_caos_test.py` verificando que `calcular_hash_estado_modelo` detecta alterações em `_traducoes_em_memoria` e mantém simetria após Undo/Redo (TDD Red -> Green em `editor/caos/oraculos_caos.py`)
- [x] 2.2 Adicionar testes em `editor/caos/fabrica_dataset_caos_test.py` verificando que `criar_croqui_normal` e `criar_croqui_toxico` gravam `idioma_original = "pt-BR"` e sidecars `i18n/en.yaml` e `i18n/ar.yaml` (TDD Red -> Green em `editor/caos/fabrica_dataset_caos.py`)
- [x] 2.3 Adicionar testes em `editor/caos/motor_robo_caotico_test.py` cobrindo a aba `7` em `trocar_aba` e a ação `interagir_editor_traducoes` na Fase B (edição com consolidação, troca de idioma/RTL `ar`, busca/filtro, aprovação humana, limpeza, próximo pendente, simetria Undo/Redo e integridade do diário) e implementar em `editor/caos/motor_robo_caotico.py`

## 3. Cobertura no Smoke Test Pós-Build (`editor/release_tools/`)

- [x] 3.1 Atualizar `editor/release_tools/smoke_test_pacote_test.py` (TDD Red) cobrindo `idioma_original`/`resumo` no croqui de fumaça, fluxo MCP de traduções `en`/`ar`, foco/captura RTL (`page:traducoes/ar`), verificação dos artefatos compilados `traducoes/en.binarypb` e `traducoes/ar.binarypb` e preservação estrita do isolamento sem PySide6
- [x] 3.2 Implementar a etapa de Traduções em `editor/release_tools/smoke_test_pacote.py` (HTTP/JSON + `Path` puros, sem importar PySide6) e validar a execução E2E em subprocesso real

## 4. Verificação Final e Arquivamento

- [x] 4.1 Executar `ruff format --check .`, `ruff check .`, `scripts/validador_cabecalhos.py`, `mypy editor scripts serving`, `editor/arquitetura_mvc_test.py` e suítes completas com 100% de cobertura (`--cov-config=NUL`) nos módulos alterados
- [x] 4.2 Sincronizar as 4 delta specs em `openspec/specs/` e arquivar `openspec/changes/promover-aba-traducoes-editor`
