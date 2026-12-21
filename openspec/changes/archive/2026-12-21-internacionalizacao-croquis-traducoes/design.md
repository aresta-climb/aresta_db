# Design Técnico: Traduções Offline-First de Croquis (`aresta_db`) — Revisão 2

## Contexto e Alinhamento com `AGENTS.md`

Implementa integralmente a parcela `aresta_db` da **PEA-0023** (Fase 2), sincronizada com `aresta-climb/aresta_api#34` (`4312dfb`), mantendo `get_db_version() == "v4"` (`AFETA_VERSAO_SERVING = False` na migração `0010`). Cumpre estritamente os Princípios I–XII do `AGENTS.md`: PT-BR, Library-First, TDD Red-Green-Refactor com 100% de cobertura comportamental e espelhamento 1:1, anti-mocking, Fail-Fast com reporte ao Sentry (`editor.core.telemetria`), UI thread abaixo de meio frame (`< 4–8 ms`) e mutações exclusivamente via `ComandoEditor` compatíveis com `GerenciadorDiario`.

## Decisões de Arquitetura

### 1. Biblioteca Pura Central (`editor/core/traducoes_croqui.py`)
Concentra toda a lógica pura de domínio (zero dependência de Qt ou rede):
- **Catálogo oficial**: `IDIOMAS_SUPORTADOS = ("pt", "en", "es", "fr", "de", "it", "nl", "ja", "ar")`, `NOMES_AUTONIMOS_IDIOMAS` (`PT · Português`, `JA · 日本語`, `AR · العربية`, etc.), `ORIGENS_TRADUCAO = ("ia", "humano")`, `TAMANHO_HASH_ORIGEM = 16`.
- **Regra canônica de `hash_origem` (pré-`aplicar_tabela_nas_imagens`)**:
  - `calcular_hash_origem(texto: str) -> str` opera **sempre** sobre o texto bruto original (antes de `aplicar_tabela_nas_imagens`), normalizando `\r\n`/`\r` → `\n`, removendo espaços à direita por linha e `.strip()` nas extremidades, e retornando os 16 primeiros hex chars do SHA-256 UTF-8.
  - Em `extrair_campos_traduziveis_croqui`, marca `aplica_tabela_imagens=True` exatamente nos mesmos campos Markdown em que `compilar_croqui` aplica `aplicar_tabela_nas_imagens` (`paginas.regras.conteudo`, `paginas.explorar.conteudo`, `paginas.comunidade.conteudo`, `PaginaTexto.conteudo`, `Grupo.descricao` e `Setor.descricao`).
- **Matriz canônica (10 entidades)**: `Croqui` (`resumo`, `paginas.{regras,explorar,comunidade}.conteudo`), `PaginaTexto` (`titulo`, `subtitulo`, `conteudo`), `Grupo` (`descricao`), `Setor` (`descricao`), `Escalada` e enfiadas (`descricao`, `protecoes_moveis`, `equipamento_recomendado`, `tipo_ancoragem`, `descricao_acesso`, `descricao_ancoragem`), `Mapa.PontoDeInteresse` (`texto_visivel`), `Estacionamento` (`nome`, `descricao`), `TrechoNavegacao` (`nome`), `MarcoNavegacao` (`titulo`, `descricao`) e `Patrocinador` (`mensagem`). Preserva nomes próprios, `rotulo`, URLs, Pix e graus.
- **Validação de integridade Markdown (`validar_integridade_markdown`)**: ignora spans/blocos de código e compara multiconjuntos (`Counter`) de destinos de imagens `![...](destino)` e links `[...](destino)` (com parênteses balanceados e título opcional). Qualquer divergência levanta `ErroValidacaoTraducao`.
- **Schema Fail-Fast dos sidecars `database/<croqui_id>/i18n/<locale>.yaml`**:
  - Cabeçalho SPDX ODbL-1.0 (`# SPDX-License-Identifier: ODbL-1.0\n# Copyright (C) 2026 Aresta Climb Contributors\n`).
  - Valida sintaxe YAML, ausência de chaves desconhecidas no topo (`{"idioma", "entidades"}`) e em cada entrada (`{"texto", "hash_origem", "origem"}`), `idioma in IDIOMAS_SUPORTADOS`, `idioma == idioma_esperado`, `idioma != idioma_original`, `origem in {"ia", "humano"}`, `texto` não vazio e `hash_origem` hexadecimal válido.
  - Valida também `validar_idioma_original(idioma: str)` (`idioma in IDIOMAS_SUPORTADOS`).
- **Compilação (`compilar_pacote_traducao`)**:
  - Rejeita chaves `(uid, campo)` órfãs quando `validar_uids_orfaos=True` (build/CI).
  - Valida integridade Markdown contra o texto bruto original.
  - Calcula `desatualizada = (entrada.hash_origem != campo_orig.hash_origem)`.
  - Aplica `aplicar_tabela_nas_imagens(entrada.texto)` nos campos com `aplica_tabela_imagens=True` ao gravar `CampoTraduzido.texto` no `PacoteTraducaoCroqui` (preservando legendas traduzidas no app sem quebrar o `hash_origem`).
  - Serializa com `SerializeToString(deterministic=True)`.
- **Diagnóstico unificado (`diagnosticar_traducoes_croqui`)**:
  - Aceita `traducoes_em_memoria: Mapping[str, SidecarTraducao | Mapping[str, Any]] | None = None` (usado pela GUI sem I/O de disco) ou lê de `croqui_path / "i18n"` (usado pelo CLI/deploy).
  - Chaves órfãs em sidecars são ignoradas no denominador/numerador e listadas em `chaves_orfas` para diagnóstico não destrutivo no Editor.

### 2. Migração `0010` e Ciclo de Vida Contínuo de UIDs
- **`migracoes/0010_idioma_original_e_uids_traducao.py`** (`MIGRATION_ID = 10`, `AFETA_VERSAO_SERVING = False` → `get_db_version()` permanece `"v4"`):
  - Coleta todos os UIDs existentes no croqui inteiro para impedir colisões.
  - Preenche `idioma_original: "pt"` apenas quando ausente/vazio, mantendo na ordenação canônica de chaves raiz (logo após `publicar_croqui`).
  - Popula `uid` NanoID 14c como primeira chave de cada `Patrocinador`, `Estacionamento`, `TrechoNavegacao` e `MarcoNavegacao` (tanto em `mapa_navegacao.yaml` quanto inline).
  - Aplicada de forma idempotente aos 53 croquis de `database/` via `scripts/migrar_banco.py`.
- **Manutenção contínua de UIDs pós-migração 0010**:
  - `editor/controllers/navegacao_controller.py`: atribuir `uid = gerar_uid()` ao criar estacionamentos, marcos e trechos (incluindo divisão e junção de trechos).
  - `geoespacial/deduplicador_gpx.py`: atribuir `uid = gerar_uid()` a novos estacionamentos, trechos e marcos importados de GPX (preservando UIDs existentes em mesclagens).
  - `editor/models/croqui_model.py` e `editor/models/indice_uids_model.py`: atribuir UIDs faltantes ao adicionar/serializar `Patrocinador`, `Estacionamento`, `TrechoNavegacao` e `MarcoNavegacao`, indexá-los no `IndiceUidsModel` e posicionar `uid` como 1ª chave no YAML.
  - `scripts/gerenciar_uids_lib.py`, `scripts/preparar_submissao_lib.py` (`sanear_uids_croqui`) e `tests/contrato_database_uids_test.py` (`auditar_uids_database`): estender saneamento e auditoria obrigatória de UIDs às 4 novas entidades.

### 3. Pipeline de Compilação, PR Diff/Preview e Corte Limpo de `ResumoCroqui`
- **`scripts/deploy_generated.py`**:
  - `sincronizar_traducoes_exportaveis(croqui_dir, dest_dir, croqui_data, cache_md, hashes_anteriores, force=False)` executada em `passo_a_compilar_croquis` **antes** de `compilar_croqui`:
    - Valida `idioma_original` do croqui (Fail-Fast se preenchido e fora dos 9 idiomas; se existir pasta `i18n/`, exige `idioma_original` válido).
    - Valida e compila cada `i18n/<locale>.yaml` em `dest_dir/traducoes/<locale>.binarypb`, remove `.binarypb` órfãos em `dest_dir/traducoes/`, calcula SHA-256 e adiciona `{"caminho": "traducoes/<locale>.binarypb", "checksum_sha256": sha}` a `arquivos_externos`.
    - Captura exceções de validação/I/O no Sentry via `telemetria.reportar_erro` / `sentry_sdk.capture_exception` antes de propagar o erro do croqui.
  - `validar_sem_extensoes_vazadas`: passa a inspecionar também arquivos em `i18n/*.yaml` (inclusive em modo memória).
  - `passo_c_gerar_indice`: recebe `db_dir: Path | None = None` (padrão `DATABASE_DIR`, propagado por `pr_db_validator.py` e `deploy_generated.py`) para calcular `nota_qualidade` na pasta correta; remove escrita de `ResumoCroqui.resumo` e `ResumoCroqui.descricao` (`indice.binarypb` e `indice.yaml`); passa `pasta_anexos` **e** `pasta_traducoes` para `calcular_tamanho_croqui_bytes` tanto para croquis compilados quanto para o fallback de croquis preservados.
- **`scripts/preparar_submissao_lib.py`**:
  - Remove `sintetizar_retrocompatibilidade_resumo_v4` (corte limpo).
  - Em `corrigir_database`: estende a varredura de cabeçalho SPDX `ODbL-1.0` para incluir `pico_path / "i18n" / "*.yaml"` (alinhado a `validador_cabecalhos.py:143`).
- **`scripts/calcular_tamanho_croqui_lib.py`**: adiciona `pasta_traducoes: Path | str | None = None`.
- **`serving/diff_croqui_pr_lib.py` e `serving/renderizador_resumo_pr_lib.py`**:
  - Filtra entradas de `Croqui.arquivos_externos` cujo caminho começa com `traducoes/` para fora de `DiffImagem`, registrando-as em lista dedicada `traducoes_alteradas: list[DiffTraducao]` (`idioma`, `caminho`, `status`, `checksum_anterior`, `checksum_novo`, `tamanho_bytes`).
  - Renderiza seção própria **Traduções** no resumo HTML/Markdown de PR (sem gerar tags `<img src="...binarypb">` quebradas e sem inflar `total_imagens_alteradas`).
- **Testes de contrato e saúde atualizados**:
  - `tests/contrato_campos_deprecados_protobuf_test.py`: remove `sintetizar_retrocompatibilidade_resumo_v4` da allowlist, atualiza o teste do descritor de `ResumoCroqui` (tags `3` e `13` removidas/reservadas) e adiciona checagem AST proibindo acessos/kwargs `ResumoCroqui.resumo` e `ResumoCroqui.descricao`.
  - `tests/contrato_retrocompatibilidade_pico_v4_test.py` e `tests/esquema_proto_test.py`: atualiza asserções obsoletas de `ResumoCroqui.resumo` / `ResumoCroqui.descricao` (mantendo `get_db_version() == "v4"` inalterado!).
  - `scripts/medir_saude_croquis.py` e `scripts/medir_saude_croquis_test.py`: inclui `etapa2_traducoes_croqui` em `COLUNAS_TAREFAS_PAINEL` e atualiza a nota máxima esperada para `9080`.

### 4. Buffer Transacional no `CroquiModel`, `ComandoEditor` e Painel de Qualidade sem I/O na UI Thread
- **`editor/models/croqui_model.py` e `editor/core/carregador_croqui.py`**:
  - `CroquiModel` ganha buffer em memória `_traducoes_em_memoria: dict[str, SidecarTraducao]`, sinal `traducoes_alteradas = Signal(str)` e API pública (`obter_traducoes_em_memoria`, `carregar_traducoes_em_memoria`, `definir_traducoes_idioma_em_memoria`, `obter_sidecar_traducao`).
  - `carregador_croqui.py` (worker em background) lê `croqui_dir / "i18n" / "*.yaml"` fora da UI thread e injeta o buffer no pacote carregado; `CroquiModel.carregar_arquivos_externos` também carrega os sidecars (para Modo Headless e testes).
  - `CroquiModel.extrair_arquivos_e_serializar` grava/atualiza `i18n/<locale>.yaml` (com SPDX ODbL-1.0) e remove arquivos cujo sidecar ficou vazio **apenas no salvamento explícito** — garantindo 100% de fidelidade no fluxo **Descartar alterações (`Discard`)**.
- **`editor/commands/comandos_traducao.py` + registro em `editor/commands/comandos_protobuf.py`**:
  - `ComandoSalvarTraducao(ComandoEditor)` e `ComandoSalvarLoteTraducoes(ComandoEditor)`:
    - Herdam de `ComandoEditor`, suportam `armar_carregamento_silencioso`, implementam `serializar()` e `deserializar()` registrados em `deserializar_comando` (`comandos_protobuf.py`), compatíveis 100% com `GerenciadorDiario` e recuperação de sessão!
    - Em `redo()`/`undo()`, aplicam mutações exclusivamente no buffer em memória do `CroquiModel` (emitindo `traducoes_alteradas`) — zero escrita prematura no disco!
    - Reportam erros inesperados ao Sentry via `editor.core.telemetria`.
- **`editor/core/avaliador_nota_qualidade.py` e `editor/views/widget_painel_qualidade.py`**:
  - Nova especificação `etapa2_traducoes_croqui` (`etapa=2`, `pontos_maximos=100`, `tipo_pontuacao="proporcional"`, `meta_proporcao=1.0`, `autonomia_ia="autonoma"`, `ferramentas_mcp=("aresta_listar_traducoes_pendentes", "aresta_salvar_traducoes_croqui")`), ação rápida `page:traducoes`.
  - `avaliar_nota_qualidade_croqui` aceita `traducoes_em_memoria: Mapping[str, Any] | None = None`: na GUI (`carregador_croqui.py` e `WidgetPainelQualidade`), recebe o buffer em memória do `CroquiModel` (zero I/O de disco na UI thread, Princípio IX); no CLI/deploy, lê de `croqui_path / "i18n"`.
  - `WidgetPainelQualidade` conecta-se a `croqui_model.traducoes_alteradas` para atualizar o painel instantaneamente após edições manuais ou via MCP.

### 5. Aba `page:traducoes`, `ComboBoxSemScroll` e Ferramentas MCP
- **`editor/views/protobuf_widget_factory.py`**: renderizar `Croqui.idioma_original` com `ComboBoxSemScroll` fechado listando os 9 códigos ISO 639-1 com nome autônimo.
- **`editor/views/estilo.py`**: adicionar ícone `"traducoes": "fa5s.language"`.
- **`editor/views/widget_editor_traducoes.py`**:
  - Barra superior com seletor dos 8 idiomas-alvo (sigla ISO + autônimo), filtros rápidos (`Todos`, `Faltando`, `Desatualizada`, `IA`, `Humano`) e resumo de cobertura.
  - Lista leve de campos traduzíveis à esquerda e painel único de detalhe à direita: original somente leitura × editor de tradução + **um único** preview Markdown (`QTextBrowser` / `AutoScalingTextBrowser` lazy apenas para o item selecionado, respeitando `< 4–8 ms`).
  - Botão **Salvar Tradução** valida integridade Markdown e empilha `ComandoSalvarTraducao(..., origem="humano")` no `GerenciadorHistorico`.
- **`editor/legacy_views/area_principal.py` e `editor/mcp/ferramentas_ciclo_vida.py`**:
  - `PaginaTraducoes(PaginaBase)` lazy-loaded no índice `7` (preservando índices `0..6`), integrada a `_trocar_pagina`, `_on_foco_requisitado`, `_obter_widget_alvo_mcp`, `_obter_selecao_mcp`, `aresta_focar_elemento`, `_recarregar_dados_apos_salvamento` e `carregar_croqui`.
- **`editor/mcp/ferramentas_traducao.py` + `editor/mcp/registro_ferramentas.py`**:
  - `aresta_listar_traducoes_pendentes`: lê `CroquiModel` + buffer `i18n` em memória (sem I/O bloqueante), suporta filtro por `idioma`, `apenas_pendentes` e `limite`, e retorna `traducao_anterior` + `origem_anterior` em entradas desatualizadas.
  - `aresta_salvar_traducoes_croqui`: valida idioma, `(uid, campo)`, texto não vazio e integridade Markdown (Fail-Fast), calcula `hash_origem` determinístico do estado atual do `CroquiModel` e empilha um único `ComandoSalvarLoteTraducoes` serializável no `GerenciadorHistorico`.
