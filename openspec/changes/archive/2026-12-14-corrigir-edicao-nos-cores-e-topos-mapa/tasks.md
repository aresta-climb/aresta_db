# Tasks

## 1. Contrato Protobuf e Bindings (`aresta_api`)

- [x] 1.1 Adicionar testes comportamentais de serialização/presença para `NoTrajeto.cor` e `MarcadorCompilado.cor` em `aresta_api/src/proto_validacao_test.py` (Red), adicionar `string cor = 7` em `NoTrajeto` e `string cor = 8` em `MarcadorCompilado` em `aresta_api/proto/croqui.proto`, regerar bindings com `uv run --directory aresta_api python build.py -f` e verificar que `uv run --directory aresta_api pytest`, `ruff` e `mypy` passam integralmente (Green).
- [x] 1.2 Commitar, enviar PR em `aresta-climb/aresta_api`, aguardar CI verde, fazer merge na `main` de `aresta_api` e atualizar a referência local do submódulo `aresta_api` para o commit mesclado na `main`.

## 2. Topologia, Fatiamento e Remoção de `desambiguar_topos` (`editor/core` e `editor/controllers`)

- [x] 2.1 Atualizar testes em `editor/core/topologia_trajeto_test.py` e `editor/controllers/mapas_controller_test.py` (TDD Red) para: (a) verificar que `_adicionar_no_copia` / `fatiar_linha_*` preservam `raio`, `tamanho_fonte` e `cor` dos nós originais; (b) verificar que `calcular_proximo_numero_inicio_setor` ignora nós `PASSAGEM`; (c) verificar que `adicionar_rota_com_tracado` e `confluir_rota_em_tracado` preservam intactos os nós finais de todas as demais rotas do mapa (sem reescrever `TOP_PARADA` etc.).
- [x] 2.2 Remover `desambiguar_topos` (e utilitários órfãos) de `editor/core/topologia_trajeto.py` e `_aplicar_desambiguacao_topos` de `editor/controllers/mapas_controller.py`, corrigir `_adicionar_no_copia` e `calcular_proximo_numero_inicio_setor`, e verificar 100% de passagem nos testes de `topologia_trajeto_test.py` e `mapas_controller_test.py` (Green).

## 3. Compilação de Marcadores (`scripts/preparar_submissao_lib.py`)

- [x] 3.1 Adicionar teste comportamental em `scripts/preparar_submissao_lib_test.py` (Red) validando que `precompilar_linhas_mapas_recursivo` propaga `cor` de `NoTrajeto` para `MarcadorCompilado` quando presente e omite quando ausente; implementar a propagação em `scripts/preparar_submissao_lib.py` e validar via `uv run pytest scripts/preparar_submissao_lib_test.py` (Green).

## 4. Editor de Mapas: Invisível, Remoção/Deleção e Cor Individual de Nós (`editor/views/widget_editor_mapas.py`)

- [x] 4.1 Escrever testes comportamentais em `editor/views/widget_editor_mapas_test.py` (Red) cobrindo: (a) troca de `CIRCULO_IDENTIFICADOR` (com `raio`, `rotulo`, `tamanho_fonte`, `cor`) para `PASSAGEM` zera metadados e usa raio fixo `4px`, troca entre famílias incompatíveis reseta `raio`, e troca para `CIRCULO_IDENTIFICADOR` não grava `uid` em `rotulo`; (b) slider em lote `Nós de Linha` e `Ctrl + arrastar` ignoram nós `PASSAGEM`; (c) menu de contexto de `AlcaNoTrajeto` exibe `"Deletar Linha Inteira"` com `<= 2` nós (deletando a linha via Undo/Redo) e `"Remover este Nó"` com `> 2` nós, além de tecla `Delete`/`Backspace` em `AlcaNoTrajeto` selecionado; (d) resolução estrita de cor (`no.cor` se presente senão `linha.cor`, sem fallback `#FFD600`, mantendo `CRUX` vermelho e `CIRCULO_IDENTIFICADOR` preto `#1A1A1A` por padrão) e submenu `"Mudar Cor"` no nó (definir cor, restaurar `"Cor da Linha (Padrão)"`, Undo/Redo).
- [x] 4.2 Implementar as correções em `AlcaNoTrajeto`, `ItemTrajetoLinha`, `VisualizadorMapa` e `ao_mover_slider_bulk` em `editor/views/widget_editor_mapas.py` (incluindo limpeza de chaves ausentes em `ItemTrajetoLinha.carregar_de_dict`), e verificar que toda a suíte `editor/views/widget_editor_mapas_test.py` passa (Green).

## 5. Verificação Integrada de Qualidade

- [x] 5.1 Executar `uv run ruff check .`, `uv run ruff format --check .`, e a suíte de testes completa (`uv run pytest`) verificando zero regressões e cobertura comportamental íntegra nos módulos alterados.

## Workflow follow-up

- Sincronizar delta specs para `openspec/specs/` e arquivar a mudança `corrigir-edicao-nos-cores-e-topos-mapa`.
- Commitar, abrir Pull Request em `aresta-climb/aresta_db`, aguardar CI verde e realizar merge na `main`.
