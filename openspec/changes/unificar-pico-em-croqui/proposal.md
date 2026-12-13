# Proposal

## Why

A divisão histórica entre `Croqui` e `repeated Pico picos` nunca operou com múltiplos picos por croqui na prática (100% dos 43 croquis reais possuem exatamente 1 `Pico`, e o catálogo SQLite/D1 já achata os metadados em `croqui_uid`), impondo complexidade desnecessária em ~140 módulos Python, um nível artificial na árvore do Editor Desktop e inconsistências reais no aplicativo móvel (colisão de nomes de picos entre guias distintos do mesmo maciço e textos de `Pico.descricao` ocultos quando coexistem com botões). Unificar `Pico` diretamente na raiz de `Croqui` agora — mantendo evolução retrocompatível contínua sobre o endpoint `v4` via *dual-write* no instante final da compilação — simplifica radicalmente toda a arquitetura e o modelo mental dos contribuidores sem quebrar clientes móveis em produção e sem acoplar o calendário de deploy do `aresta_db`/Editor ao lançamento nas lojas do `aresta_app`.

> **Governança PEA:** Dispensa explícita de PEA autorizada pelo mantenedor para esta mudança (o fluxo formal de PEAs ainda não entrou em operação ativa), registrando-se também a exceção explícita autorizada pelo usuário ao Princípio VIII para a síntese transitória de retrocompatibilidade `v4` na etapa final de compilação até que todos os clientes móveis migrem para a leitura direta na raiz de `Croqui`.

## What Changes

- **Unificação do Schema Protobuf em `aresta_api` (`croqui.proto` e `indice.proto`)**:
  - Promove os campos de `Pico` para a raiz de `Croqui` na ordem ergonômica de formulário: `uid` (invisível), `nome`, `cidade`, `estado`, `resumo` (substituindo `Croqui.descricao`), `localizacao`, `url_google_maps`, `caminho_thumbnail`, `creditos`, `publicar_croqui`, `botoes`, `mapas_gerais`, `mapa_navegacao`, `setores_ou_grupos`, seguidos pelos campos `avancado` (`id`, `nome_associacao`, `url_filiacao_associacao`, `chave_pix_manutencao`, `patrocinadores`, `revisado_manualmente`, `revisado_bounding_circle`, `status_desenho_extraivel`) e internos `INVISIVEL` (`precomputados`, `malha_estrada`, `curadoria_betas`, `arquivos_externos`, `ultima_migracao`).
  - Renomeia as submensagens auxiliares para eliminar o sufixo residual `Pico` mantendo os números de tags internos inalterados (100% compatível no wire format binário): `PrecomputadosPico` → `PrecomputadosCroqui`, `MapaNavegacaoPico` → `MapaNavegacao`, `EstacionamentoPico` → `Estacionamento` e `MalhaEstradaPico` → `MalhaEstrada`.
  - Adiciona `resumo = 13`, `cidade = 14` e `estado = 15` em `ResumoCroqui` (`indice.proto`).
  - Mantém `Croqui.descricao = 3`, `Croqui.picos = 6`, `message Pico` e `ResumoCroqui.descricao = 3` marcados com `deprecated = true` e `INVISIVEL` na UI exclusivamente para o *dual-write* binário `v4` durante o período de transição dos clientes móveis.
- **Migração Determinística `0007_unificar_pico_em_croqui.py` (`AFETA_VERSAO_SERVING = False`)**:
  - Aplica corte limpo nos 43 croquis de `database/*/croqui.yaml` (e em rascunhos locais ao abrir no Editor): promove os metadados, mapas, malha, navegação e `setores_ou_grupos` de `picos[0]` para a raiz do `croqui.yaml`, preserva `Croqui.nome` como nome único, converte `Croqui.descricao` em `resumo`, extrai `picos[0].descricao` relevante para um `Botao` `"Sobre o Local"` (`sobre_o_local.md`) com NanoID `uid` válido, remove `picos` e atualiza `ultima_migracao: 7`.
- **Compilação com Dual-Write `v4` no Último Instante e Paridade 1:1 `compilado.yaml` / `compilado.binarypb`**:
  - Refatora todo o pipeline (`preparar_submissao_lib.py`, `deploy_generated.py`, `gerar_catalogo_sqlite_lib.py`, `gerar_malha_estrada_lib.py`, `serving/`) para operar exclusivamente sobre os campos da raiz de `Croqui`.
  - Ao final de `compilar_croqui()`, após todas as expansões de `.md`/`.yaml`, dimensões de mapas, `precomputados` e splines SVG rodarem uma única vez na raiz, executa `sintetizar_retrocompatibilidade_pico_v4(croqui_data)` em memória espelhando `descricao = resumo` e `picos = [{...campos compilados da raiz...}]` (e `ResumoCroqui.descricao = resumo` no índice), gravando **tanto** `compilado.binarypb` **quanto** `compilado.yaml` a partir desse exato estado final de produção.
- **Blindagem de Versão de Migração no Diário Transacional do Editor**:
  - Estende `GerenciadorDiario` (`editor/core/diario.py`) para carimbar `ultima_migracao` nos diários `diario_salvo.bin` e `diario_pendente.bin`, invalidando automaticamente ambos os arquivos ao abrir um croqui sempre que `houve_migracao == True` **ou** quando o carimbo de versão do diário divergir de `croqui.ultima_migracao` (cobrindo atualizações remotas via Git/PR).
- **Simplificação Integral do Editor Desktop, Servidor MCP e Skills**:
  - Elimina o nível intermediário `Picos` da árvore de dados, controladores (`CroquiController`, `MapasController`, `NavegacaoController`), views, diálogos, `coleta_de_betas/` e `geoespacial/`.
  - **BREAKING (MCP local)**: Remove o parâmetro `indice_pico` das ferramentas MCP de navegação, renomeia `aresta_validar_navegacao_pico` para `aresta_validar_navegacao_croqui`, substitui `pico_nome`/`pico_cidade` por `croqui_nome`/`cidade`/`estado` em `aresta_listar_betas_nao_scorados` e atualiza as skills de `.agents/skills/` para caminhos diretos na raiz.
- **Testes de Contrato de Paridade `v4` e Guardião AST**:
  - Adiciona teste de contrato por introspecção dinâmica de `Pico.DESCRIPTOR.fields` validando que todo campo de `Pico` (exceto `descricao`) está idêntico ao campo correspondente da raiz de `Croqui` no `compilado.binarypb`, além da equivalência exata entre `compilado.yaml` e `compilado.binarypb` e entre `resumo` e `descricao` em `Croqui` e `ResumoCroqui`.
  - Estende `tests/contrato_campos_deprecados_protobuf_test.py` para bloquear via AST qualquer acesso a `.picos` ou `.descricao` (de `Croqui`/`ResumoCroqui`) no código-fonte fora do ponto isolado de síntese `v4`.

## Capabilities

### New Capabilities
- `esquema-croqui-unificado`: Contrato canônico da mensagem raiz unificada `Croqui` e `ResumoCroqui`, renomeação das submensagens sem sufixo `Pico`, síntese *dual-write* `v4` no último instante da compilação com paridade 1:1 entre `compilado.binarypb` e `compilado.yaml`, introspecção de paridade por descritor e proibição AST de campos deprecados.

### Modified Capabilities
- `protobuf-migrations`: Inclui a migração sequencial `0007_unificar_pico_em_croqui.py` (`AFETA_VERSAO_SERVING = False`) para achatar `picos[0]` na raiz de `croqui.yaml`, converter `descricao` em `resumo` e migrar `Pico.descricao` para botão Markdown `"Sobre o Local"`.
- `editor-diario-recuperacao`: Exige registro e validação de `ultima_migracao` nos arquivos `diario_salvo.bin` e `diario_pendente.bin`, descartando diários de versões anteriores ou posteriores mesmo quando `aplicar_migracoes` não executa na abertura.
- `editor-dados-arvore`: Remove `Pico` das entidades estruturais e ancora a migração/reordenação hierárquica de setores e grupos diretamente em `Croqui.setores_ou_grupos`.
- `editor-area-principal`: Atualiza a hidratação e o salvamento externo recursivo de navegação YAML para operar diretamente sobre `Croqui.mapa_navegacao`.
- `grafo-navegacao-pico`: Atualiza o vínculo do grafo topológico para `Croqui.mapa_navegacao` (`MapaNavegacao` e `Estacionamento`), mantendo espelhamento em `picos[0]` no artefato compilado `v4`.
- `editor-navegacao-pico`: Atualiza a aba `Navegação` e a classificação semântica de pontos para operar sobre `Croqui.mapa_navegacao` e `Estacionamento` sem seleção/índice de pico.
- `malha-estrada-osm-precomputada`: Move a declaração e validação de sincronia de `malha_estrada` (`MalhaEstrada`) para a raiz de `Croqui` (`Croqui.localizacao` e `Croqui.malha_estrada`).
- `painel-nota-qualidade-croqui`: Avalia localização, malha rodoviária e conectividade de `Croqui.mapa_navegacao` / `Estacionamento` diretamente na raiz de `Croqui`.
- `editor-controle-mcp`: Remove `indice_pico` das ferramentas MCP de navegação, atualiza `aresta_validar_navegacao_croqui` e padroniza os metadados de localidade em `aresta_listar_betas_nao_scorados` a partir da raiz de `Croqui`.
- `precomputados-estilos`: Atualiza a computação de contadores pré-computados de modalidades para `PrecomputadosCroqui` em `Croqui.precomputados`.

## Impact

- **Submódulo `aresta_api`**: `proto/croqui.proto`, `proto/indice.proto`, `src/proto_validacao_test.py` e stubs gerados (`*_pb2.py`, `*_pb2.pyi`). `sql/catalogo.sql` e `openapi/*.yaml` permanecem compatíveis sem quebra.
- **Migrações e Base de Dados (`aresta_db`)**: `migracoes/0007_unificar_pico_em_croqui.py` (+ `_test.py`), todos os 43 diretórios em `database/*/` e artefatos recompilados em `generated/*/` (`compilado.binarypb`, `compilado.yaml`, `indice.binarypb`, `indice.yaml`, `catalogo.db`).
- **Compilação, Geoespacial, Betas e Serving**: `scripts/preparar_submissao_lib.py`, `scripts/deploy_generated.py`, `scripts/gerar_catalogo_sqlite_lib.py`, `scripts/gerar_malha_estrada_lib.py`, `scripts/gerenciar_uids_lib.py`, `geoespacial/`, `coleta_de_betas/` e `serving/`.
- **Editor Desktop, MCP, Testes de Contrato e Skills**: `editor/core/diario.py`, `editor/core/carregador_croqui.py`, `editor/core/migracao_setor.py`, `editor/models/`, `editor/commands/`, `editor/controllers/`, `editor/views/`, `editor/legacy_views/`, `editor/mcp/`, `tests/contrato_campos_deprecados_protobuf_test.py` e `.agents/skills/`.
