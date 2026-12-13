# Tasks

## 1. Motor Compartilhado de Splines, Decluttering e Sanfonas (`Library-First`)

- [x] 1.1 Criar `editor/views/componentes/motor_spline_interativa_test.py` e `editor/views/componentes/motor_spline_interativa.py` via TDD implementando `construir_caminho_spline_catmull_rom`, `construir_shape_hit_test_curva`, `pintar_halo_selecao_curva`, `RascunhoSplineAoVivo` e `resolver_visibilidade_rotulos_sem_colisao`, verificando `100%` de cobertura em `pytest`
- [x] 1.2 Criar `editor/views/componentes/secao_expansivel_painel_test.py` e `editor/views/componentes/secao_expansivel_painel.py` via TDD implementando a seção colapsável em sanfona (`▶`/`▼`, badge numérico, recolhimento quando zero e expansão automática em pendências/seleção), verificando `100%` de cobertura em `pytest`
- [x] 1.3 Integrar `motor_spline_interativa.py` em `editor/views/widget_editor_mapas.py` (`ItemTrajetoLinha.recalcular_spline`, `shape`, halo de seleção e rascunho de nova rota), verificando que toda a suíte existente `editor/views/widget_editor_mapas_test.py` permanece verde

## 2. Operações Topológicas de Nó e Canvas Geográfico Interativo em Spline

- [x] 2.1 Adicionar `inserir_vertice_trecho` e `remover_vertice_trecho` em `editor/controllers/navegacao_controller.py` com testes comportamentais prévios em `editor/controllers/navegacao_controller_test.py`, verificando `100%` de cobertura e suporte a `Undo/Redo`
- [x] 2.2 Refatorar `editor/views/canvas_geografico_navegacao.py` (e `canvas_geografico_navegacao_test.py`) via TDD para usar `motor_spline_interativa.py`: renderizar e desenhar trilhas em Spline Catmull-Rom com rascunho elástico ao vivo, ocultar alças intermediárias quando o trecho não está selecionado e deformar curvas/bifurcações/pinos em tempo real durante o arraste sem limpar a cena, verificando `100%` de cobertura
- [x] 2.3 Implementar em `editor/views/canvas_geografico_navegacao.py` (e `canvas_geografico_navegacao_test.py`) a seleção direta de pinos/rótulos (`Destino`, `Marco`, `Estacionamento`), menus de contexto (`QMenu`) para trechos, vértices e pinos e supressão automática de colisão de rótulos (*decluttering*) por zoom e *hover*, verificando `100%` de cobertura

## 3. Painel Lateral Direito Único Colapsável e Integração Final

- [x] 3.1 Reestruturar `editor/views/widget_editor_navegacao.py` (e `widget_editor_navegacao_test.py`) via TDD para layout de 2 colunas com painel direito único em sanfonas (`Conflitos de Waypoint`, `Inspetor da Seleção` multi-tipo para Trecho/Destino/Marco/Estacionamento e `Setores e Grupos do Pico`) fechadas quando vazias/concluídas e abertas automaticamente sob pendência/seleção, atualizando `editor/views/README.md` e verificando `100%` de cobertura
- [x] 3.2 Executar validação global de qualidade (`ruff check .`, `tests/tipagem_estatica_test.py` com `mypy --strict`, `editor/views/widget_editor_mapas_test.py` e suíte de navegação/MCP) garantindo zero regressões

## Workflow follow-up

- Sincronizar os delta specs nas especificações principais (`openspec validate --specs`) e arquivar a change (`openspec-archive-change`).
- Realizar `git commit -s` e `git push` das alterações verificadas.
