# Especificação Delta: Traduções Offline-First de Croquis (`traducoes-croquis`)

## ADDED Requirements

### Requirement: Derivação canônica do catálogo de idiomas e direção RTL a partir de `aresta_api`
O módulo `editor/core/traducoes_croqui.py` SHALL derivar `IDIOMAS_SUPORTADOS`, `NOMES_AUTONIMOS_IDIOMAS`, `IDIOMA_ORIGINAL_PADRAO` e `idioma_eh_rtl(idioma)` diretamente de `CATALOGO_IDIOMAS_OFICIAIS_ARESTA` (`aresta_api`), garantindo paridade 1:1 testada e eliminando literais duplicados nas superfícies de tradução.

#### Scenario: Paridade 1:1 entre `traducoes_croqui.py` e `CATALOGO_IDIOMAS_OFICIAIS_ARESTA`
- **GIVEN** o catálogo oficial compilado `CATALOGO_IDIOMAS_OFICIAIS_ARESTA` em `aresta_api.openapi.generated.python.idiomas_oficiais`
- **WHEN** `editor/core/traducoes_croqui.py` é importado
- **THEN** `IDIOMAS_SUPORTADOS` corresponde exatamente à tupla de `codigo_bcp47` na ordem canônica (`pt-BR`, `en`, `es`, `fr`, `de`, `it`, `nl`, `ja`, `ar`), `NOMES_AUTONIMOS_IDIOMAS` mapeia cada `codigo_bcp47` ao respectivo `nome_autonimo`, `IDIOMA_ORIGINAL_PADRAO` equivale ao `codigo_bcp47` do idioma base `pt` (`"pt-BR"`) e `idioma_eh_rtl(codigo)` retorna `True` exatamente para os idiomas marcados com `eh_rtl=True` (incluindo variantes regionais como `"ar-SA"` e `"ar_EG"`) e `False` para LTR ou entradas vazias/inválidas

#### Scenario: Superfícies de tradução e resumo de PR consultam `idioma_eh_rtl`
- **GIVEN** uma prévia/editor de tradução em `botao_traducoes_inline.py` e `widget_editor_traducoes.py`, ou um diff de tradução em `serving/renderizador_resumo_pr_lib.py`
- **WHEN** o idioma exibido é RTL (`ar`) ou LTR (`en`, `ja`)
- **THEN** as views Qt delegam a detecção a `idioma_eh_rtl(idioma)` para alternar entre `Qt.LayoutDirection.RightToLeft` e `Qt.LayoutDirection.LeftToRight`, e `renderizador_resumo_pr_lib.py` compõe `idioma_eh_rtl(idioma)` com os códigos RTL não oficiais (`he`, `fa`, `ur`)
