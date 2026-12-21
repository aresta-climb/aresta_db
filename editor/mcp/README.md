# Servidor MCP do Editor Aresta (`editor/mcp`)

Catálogo canônico de ferramentas Model Context Protocol (MCP) expostas pelo Editor Aresta Desktop e pelo Modo Headless, registrado de forma unificada via `registro_ferramentas.py`.

## Grupos de Ferramentas

- **Comandos e Edição (`ferramentas_comandos.py`)**: leitura da árvore (`aresta_obter_arvore`, `aresta_listar_escaladas`) e mutações reversíveis via `CroquiController` / `MapasController`.
- **Visão e Introspecção (`ferramentas_visao.py`)**: captura visual e inspeção de seleção ativa (`painel`, `dados`, `imagens`, `mapas`, `navegacao`, `betas`, `traducoes`).
- **Ciclo de Vida (`ferramentas_ciclo_vida.py`)**: salvar/compilar (`aresta_salvar`, `aresta_compilar`), foco na UI (`aresta_focar_elemento`), gestão de croquis, particionamento de PDF e abertura de Pull Request.
- **Conhecimento e Qualidade (`ferramentas_conhecimento.py`)**: catálogo de tarefas do Painel de Qualidade e diagnóstico detalhado de pendências (incluindo `etapa2_traducoes_croqui`).
- **Curadoria de Betas (`ferramentas_betas.py`)** e **Navegação (`ferramentas_navegacao.py`)**.
- **Traduções Offline-First (`ferramentas_traducao.py`, PEA-0023)**:
  - `aresta_listar_traducoes_pendentes`: lê o buffer em memória do `CroquiModel` (sem I/O de disco), filtra por idioma-alvo e status (`pendentes`, `faltando`, `desatualizada`, `ia`, `humano`, `todos`) e expõe `traducao_anterior` e `origem_anterior` nas entradas desatualizadas.
  - `aresta_salvar_traducoes_croqui`: valida atomicamente idioma-alvo, par `(uid, campo)` existente na matriz canônica, `origem` (`ia`/`humano`) e integridade Markdown, calcula `hash_origem` automaticamente e grava via `ComandoSalvarLoteTraducoes` no `GerenciadorHistorico` (Undo/Redo + `GerenciadorDiario`).
