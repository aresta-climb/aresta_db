# Design

## Context

Veja `proposal.md` para a motivação completa dos quatro problemas identificados no editor de mapas (`editor/views/widget_editor_mapas.py`, `editor/controllers/mapas_controller.py`, `editor/core/topologia_trajeto.py`, `scripts/preparar_submissao_lib.py` e `aresta_api/proto/croqui.proto`).

O contrato `croqui.proto` utiliza Protobuf `edition = "2023"`, portanto campos escalares como `string cor` possuem presença explícita nativa (`HasField("cor")` em Python e `hasCor()` em Dart).

## Goals / Non-Goals

**Goals:**
- Garantir previsibilidade absoluta na edição de nós de `LinhaTrajeto`: nós `PASSAGEM` nunca herdam raio grande nem metadados residuais, trocar entre tipos de famílias incompatíveis reseta o raio, e o slider em lote `Nós de Linha` atua apenas em nós visíveis.
- Eliminar o bloqueio silencioso na remoção de nós em linhas de 2 pontos, oferecendo `"Deletar Linha Inteira"` no menu de contexto e suportando `Delete`/`Backspace` em nós selecionados.
- Suportar cor individual opcional por nó (`NoTrajeto.cor` e `MarcadorCompilado.cor`), com resolução estrita `no.cor` se presente senão `linha.cor` (sem fallback fixo `#FFD600` no nó), mantendo `CRUX` vermelho (`#FF1744`) e `Círculo Identificador` preto (`#1A1A1A`) quando sem cor própria.
- Remover integralmente `desambiguar_topos()` / `_aplicar_desambiguacao_topos()` (corte limpo) e corrigir `_adicionar_no_copia()` para preservar `raio`, `tamanho_fonte` e `cor` ao fatiar linhas.

**Non-Goals:**
- Alterar o código do repositório externo `aresta_app` nesta mudança (o contrato compilado em `aresta_api` já ficará pronto para consumo futuro no app Flutter).
- Remover o fatiamento automático em bifurcações/travessias/confluências (esse comportamento será mantido, apenas com preservação fiel dos atributos dos nós).

## Decisions

### 1. Campo `cor` em `NoTrajeto` e `MarcadorCompilado` (`aresta_api`)
- **Decisão:** Adicionar `string cor = 7 [(aresta.texto_na_ui) = "Cor"];` em `NoTrajeto` e `string cor = 8;` em `MarcadorCompilado` no `aresta_api/proto/croqui.proto`, regerando os artefatos com `python build.py -f` e mesclando a PR em `aresta_api` antes de atualizar o ponteiro do submódulo em `aresta_db`.
- **Resolução no editor (sem fallback `#FFD600` no nó):** Em `AlcaNoTrajeto`, um método público `obter_cor_efetiva() -> QColor` resolve:
  - Se `no_dict` possui `"cor"` não vazia: retorna `QColor(no_dict["cor"])`.
  - Caso contrário: retorna `QColor(self.item_pai.cor_hex)` (a cor da linha pai).
  - Para `CRUX` (`tipo == 6`): se `no_dict` possui `"cor"` não vazia usa `QColor(cor_no)`, caso contrário `#FF1744`.
  - Para `CIRCULO_IDENTIFICADOR`, `INICIO_AGACHADO`, `FIM_TOP` (`tipo in (1, 2, 11)`): se `no_dict` possui `"cor"` não vazia usa `QColor(cor_no)` no preenchimento com texto contrastante (`calcular_cor_texto_contraste(cor_no, True)`), caso contrário fundo `#1A1A1A` com texto branco.
  - Para `TOP_PARADA` (5), `PARADA_INTERMEDIARIA` (4), `PROTECAO_FIXA` (3), `PROTECAO_MOVEL` (7), `PROTECAO_PITON` (8), `PROTECAO_FITA` (9), `BURACO_CLIFF` (10) e `SETA_DIRECIONAL` (12): usa diretamente `obter_cor_efetiva()`.
- **Alternativa descartada:** Apenas herdar a cor da linha sem campo `cor` no nó — impediria pintar paradas `XX` ou marcadores com cor distinta da linha.

### 2. Política de Raio, Metadados e Transição de Tipos de Nó
- **Decisão:**
  - Classificar tipos em famílias de escala: `PASSAGEM` (`{0}`), `CIRCULO` (`{1, 2, 11}`) e `SIMBOLO` (`{3, 4, 5, 6, 7, 8, 9, 10, 12}`).
  - Em `AlcaNoTrajeto.obter_raio()`: se `tipo == 0` (`PASSAGEM`), retornar sempre `4` (constante discreta do editor), independentemente de `no_dict.get("raio")`.
  - Em `ItemTrajetoLinha.alterar_tipo_no(indice, novo_tipo)`:
    - Se `novo_tipo == 0`: remover `raio`, `rotulo`, `tamanho_fonte` e `cor` do nó.
    - Se a família de `tipo_antigo` diferir da família de `novo_tipo`: remover `raio` (e `tamanho_fonte` se sair de `CIRCULO`/`CRUX`) para adotar o raio padrão da nova família.
    - Nunca copiar `uid` técnico da linha para `rotulo` ao converter para círculo identificador.
  - Em `ao_mover_slider_bulk` (`tipo == "nos_linha"`): ignorar alças com `obter_tipo_int() == 0` (`PASSAGEM`), não gravando `raio` nesses nós; igualmente bloquear redimensionamento `Ctrl + arrastar` sobre nós `PASSAGEM`.
  - Em `AlcaNoTrajeto.contextMenuEvent`: exibir submenu `"Mudar Cor"` (com opção `"Cor da Linha (Padrão)"`) apenas para nós visíveis (`tipo != 0`).
  - Em `ItemTrajetoLinha.carregar_de_dict(pt_dict)`: substituir o estado completo do dicionário (removendo chaves ausentes como `cor` ou `texto_visivel` quando limpas no Protobuf), garantindo fidelidade ao desfazer/limpar campos.

### 3. Remoção de Nó vs. Deleção da Linha Inteira
- **Decisão:**
  - Em `AlcaNoTrajeto.contextMenuEvent`: se `len(self.item_pai.alcas) > 2`, exibir `"Remover este Nó"`; se `len(self.item_pai.alcas) <= 2`, exibir `"Deletar Linha Inteira"`, invocando `self.item_pai.callback_deletar(self.item_pai)`.
  - Em `VisualizadorMapa.keyPressEvent`: ao pressionar `Delete` ou `Backspace`, tratar `AlcaNoTrajeto` selecionado — chamando `alca._remover_no()` quando `len(alca.item_pai.alcas) > 2` ou deletando a linha pai via `callback_deletar` quando `<= 2` (deduplicando a linha pai caso múltiplos nós da mesma linha estejam selecionados).

### 4. Corte Limpo de `desambiguar_topos` e Preservação no Fatiamento
- **Decisão:**
  - Remover `desambiguar_topos` e `obter_proxima_letra_top` (se sem outros usos) de `editor/core/topologia_trajeto.py`, e remover `_aplicar_desambiguacao_topos` e suas chamadas de `editor/controllers/mapas_controller.py`.
  - Em `_adicionar_no_copia` (`editor/core/topologia_trajeto.py`), copiar também `raio`, `tamanho_fonte` e `cor` quando presentes em `no_src` (exceto quando `tipo_sobrescrever == PASSAGEM`, caso em que o nó de corte deve permanecer limpo).
  - Em `calcular_proximo_numero_inicio_setor` (`editor/core/topologia_trajeto.py`), ignorar nós com `tipo == PASSAGEM`.

## Risks / Trade-offs

- **Ponteiro do submódulo `aresta_api` em CI do `aresta_db`** → A PR em `aresta_api` será aberta, validada pelo CI e mesclada na `main` primeiro; só então `aresta_db` apontará para o commit já mesclado em `aresta_api/main`.
- **Testes legados que validavam `desambiguar_topos`** → Atualizar/remover os testes antigos de `desambiguar_topos` e substituir por testes comportamentais garantindo que adicionar/confluir rotas preserva intactos os finais das demais linhas.
- **Compatibilidade com `aresta_app`** → O campo novo `MarcadorCompilado.cor` é aditivo (tag 8) em Protobuf; clientes móveis atuais ignoram campos desconhecidos sem quebra, e poderão consumi-lo em atualização dedicada no `aresta_app`.
