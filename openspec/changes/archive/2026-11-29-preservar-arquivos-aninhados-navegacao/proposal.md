# Proposal

## Why

Ao salvar um croqui pela segunda vez (ou executar `deploy_generated.py`), a rotina `limpar_arquivos_nao_utilizados` apaga `base_navegacao.yaml` do disco e da memória porque `coletar_referencias_arquivos` não varre recursivamente arquivos `.yaml` referenciados (`mapa_navegacao.yaml` -> `base_vetorial.caminho`), além de não proteger fotos de `MarcoNavegacao` (`caminho_foto`) e de permitir que `compilar_croqui` gere binários com ponteiros `caminho` quebrados sem falhar. Corrigir essa assimetria agora garante que a base OSM e curvas de nível persistam intactas em múltiplos salvamentos e que ponteiros órfãos sejam barrados imediatamente (*Fail-Fast*).

## What Changes

- Tornar `coletar_referencias_arquivos` em `scripts/preparar_submissao_lib.py` recursiva sobre arquivos `.yaml` referenciados (lendo tanto do `cache_md` em RAM quanto do disco com proteção contra ciclos), preservando `base_navegacao.yaml` (`base_navegacao_<n>.yaml`) e mídias aninhadas em múltiplos salvamentos consecutivos.
- Incluir `caminho_foto` (de `MarcoNavegacao`) no conjunto de chaves de imagem protegidas contra limpeza de órfãos e ignorar arquivos `.yaml` estruturais na higienização de frontmatter Markdown de `sanear_uids_database` (`scripts/gerenciar_uids_lib.py`).
- Adotar *Fail-Fast* explícito (`FileNotFoundError`) em `compilar_croqui` (`scripts/preparar_submissao_lib.py`) quando `malha_estrada.caminho`, `mapa_navegacao.caminho` ou `base_vetorial.caminho` apontarem para um arquivo ausente no disco e no `cache_md`, além de limpar `base_vetorial` quebrado ao hidratar no `carregador_croqui.py` para não propagar ponteiros órfãos em edições futuras.
- Remover o ponteiro órfão residual `base_vetorial: {caminho: base_navegacao.yaml}` de `database/br_mg_igarape_pedra_grande/mapa_navegacao.yaml` e recompilar `generated/` (deixando a nova coleta de OSM + Relevo para execução manual pelo usuário no Editor).

## Capabilities

### New Capabilities

### Modified Capabilities
- `grafo-navegacao-pico`: Exige preservação recursiva de `base_navegacao*.yaml` e fotos `caminho_foto` durante a limpeza de órfãos em múltiplos ciclos de salvamento e validação *Fail-Fast* contra referências `.yaml` ausentes na compilação.

## Impact

- `scripts/preparar_submissao_lib.py` e `scripts/preparar_submissao_lib_test.py`
- `scripts/gerenciar_uids_lib.py` e `scripts/gerenciar_uids_lib_test.py`
- `editor/core/carregador_croqui.py` e `editor/core/carregador_croqui_test.py`
- `database/br_mg_igarape_pedra_grande/mapa_navegacao.yaml` e `generated/`
