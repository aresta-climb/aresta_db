# Tasks

## 1. Preservação Recursiva de YAMLs, Mídias e Fail-Fast (TDD)

- [x] 1.1 Escrever testes comportamentais prévios (*Red*) e implementar em `scripts/preparar_submissao_lib.py` (`scripts/preparar_submissao_lib_test.py`) a varredura recursiva de arquivos `.yaml` em `coletar_referencias_arquivos` (RAM e disco), a proteção de `caminho_foto` e o *Fail-Fast* (`FileNotFoundError`) em `compilar_croqui` para referências `.yaml` ausentes, verificando aprovação da suíte `scripts/preparar_submissao_lib_test.py`
- [x] 1.2 Escrever testes comportamentais prévios (*Red*) e ajustar `scripts/gerenciar_uids_lib.py` (`scripts/gerenciar_uids_lib_test.py`) para ignorar arquivos `.yaml` estruturais em `sanear_uids_database` e `editor/core/carregador_croqui.py` (`editor/core/carregador_croqui_test.py`) para limpar `bloco.caminho` quando o arquivo externo referenciado não existir no disco, verificando `100%` de cobertura em `carregador_croqui.py`

## 2. Higienização do Dataset de Igarapé e Integração Ponta a Ponta

- [x] 2.1 Adicionar teste de integração ponta a ponta em `editor/legacy_views/area_principal_e2e_test.py` validando múltiplos ciclos consecutivos de `salvar_croqui()` com `base_navegacao.yaml` e `caminho_foto` preservados intactos no disco e no `compilado.binarypb`
- [x] 2.2 Remover o ponteiro residual `base_vetorial: {caminho: base_navegacao.yaml}` de `database/br_mg_igarape_pedra_grande/mapa_navegacao.yaml`, executar `scripts/deploy_generated.py` para atualizar `generated/` sem erros *Fail-Fast* e validar `ruff check .` + `tests/tipagem_estatica_test.py`

## Workflow follow-up

- Sincronizar o delta spec em `openspec/specs/grafo-navegacao-pico/spec.md` e arquivar a mudança (`openspec-archive-change`).
- Realizar `git commit -s` e `git push`.
