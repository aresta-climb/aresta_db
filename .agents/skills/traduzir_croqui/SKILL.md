---
name: traduzir_croqui
description: Traduz e atualiza campos pendentes ou desatualizados do croqui aberto no Editor Aresta nos 8 idiomas-alvo oficiais 100% via MCP (aresta_listar_traducoes_pendentes e aresta_salvar_traducoes_croqui), preservando nomes próprios, links/imagens Markdown e terminologia de escalada.
---

# Tradução e Atualização Offline-First de Croquis (100% via MCP `editor-aresta`)

Sua missão é traduzir e manter atualizados os campos textuais pendentes (`faltando` ou `desatualizada`) do croqui aberto no **Editor Aresta** em todos os **8 idiomas-alvo oficiais** (derivados do `idioma_original` do croqui dentre os 9 idiomas da PEA-0023: `pt-BR`, `en`, `es`, `fr`, `de`, `it`, `nl`, `ja`, `ar`), operando **exclusivamente** via ferramentas MCP do servidor **`editor-aresta`**.

> [!CAUTION]
> **Regras Inegociáveis de Tradução (`PEA-0023`):**
> - **NUNCA** edite arquivos `i18n/*.yaml` ou `.md` diretamente no disco (`write_file`, `edit_file`). Use sempre `aresta_salvar_traducoes_croqui`, que valida links/imagens Markdown, calcula `hash_origem` e grava no buffer em memória via `QUndoStack` (reversível com `Ctrl+Z`).
> - **NUNCA** traduza nomes próprios de picos, setores, grupos, vias, boulders ou conquistadores quando citados dentro de descrições ou textos (convenção internacional da escalada).
> - **PRESERVE INTEGRALMENTE** todas as URLs (`https://...`), links Markdown (`[texto](url)` — traduza apenas o texto visível, mantendo exatamente a URL) e imagens Markdown (`![legenda](imagens/...)` — traduza apenas a legenda alternativa, mantendo exatamente o caminho `imagens/...`). O validador *fail-fast* bloqueia qualquer divergência de URL ou imagem.
> - **NUNCA** chame `aresta_criar_pull_request` automaticamente; salve no buffer em memória do Editor (ou chame `aresta_salvar` somente se o usuário pedir persistência imediata).

---

## 1. Identificação do `id_croqui` e Listagem de Pendências via MCP

> [!IMPORTANT]
> **Suporte a Múltiplos Croquis Abertos (`id_croqui`):**
> - Se o prompt já informar `id_croqui`, passe `id_croqui="<id_croqui>"` em **TODAS** as chamadas às ferramentas do `editor-aresta`.
> - Se não informar, chame primeiro `aresta_listar_croquis()` para identificar os croquis em `abertos`.

1. **Tradução do croqui inteiro (todos os idiomas pendentes):**
   - Chame `aresta_listar_traducoes_pendentes(status="pendentes", limite=1)` apenas para conferir `idioma_original`, `idiomas_alvo` e o `resumo` (`total_campos`, `atualizados`, `desatualizados`, `faltando`).
   - Em seguida, itere idioma por idioma sobre `idiomas_alvo` chamando:
     `aresta_listar_traducoes_pendentes(idioma="<locale>", status="pendentes", limite=50)`
     (em croquis grandes, traduza e salve um lote de até 30–50 campos por vez e consulte novamente `status="pendentes"` — os itens salvos saem automaticamente da fila!).
2. **Tradução focada em um único campo (quando o prompt informar `uid` e `campo`):**
   - Chame `aresta_listar_traducoes_pendentes(uid="<uid>", campo="<campo>", status="pendentes")` para receber apenas os idiomas pendentes daquele campo específico, sem inflar o contexto com o restante do croqui.

---

## 2. Qualidade Linguística, Glossário de Escalada e Referência Humana

1. **Aproveite `traducao_anterior` e `origem_anterior` em itens `desatualizada`:**
   - Quando um item vier com `status: "desatualizada"`, inspecione `traducao_anterior` e `origem_anterior`.
   - Se `origem_anterior == "humano"`, preserve ao máximo o estilo, o tom e a terminologia escolhidos pelo revisor humano, ajustando apenas o que mudou no `texto_original`.
2. **Glossário técnico natural por idioma (evite traduções literais robóticas):**
   - **Português (`pt-BR`)**: *chapeleta / proteção fixa, parada dupla / top, móvel / camalot / friend, agarra, reglete, abaulado, fissura, diedro, negativo, positivo, cadena, crux, aproximação*.
   - **Inglês (`en`)**: *bolt, anchor / chains, trad / cam / nut, hold, crimp, sloper, crack, dihedral / corner, overhang, slab, send, crux, approach*.
   - **Espanhol (`es`)**: *chapa / parabolt, reunión / descuelgue, autoprotección / fisurero / friend, presa, regleta, romo, fisura, diedro, desplome, placa tumbada, encadene, paso clave / crux, aproximación*.
   - **Francês (`fr`)**: *point / spit / goujon, relais, coinceur / friend, prise, réglette, plat, fissure, dièdre, dévers, dalle, enchaînement, pas bloc / crux, marche d'approche*.
   - **Alemão (`de`)**: *Bohrhaken, Umlenker / Standplatz, Klemmkeil / Friend, Griff, Leiste, Aufleger, Riss, Verschneidung, Überhang, Platte, Durchstieg, Schlüsselstelle, Zustieg*.
   - **Italiano (`it`)**: *spit / fix, sosta / catena, protezioni veloci / friend, presa, tacca, svasi, fessura, diedro, strapiombo, placca, chiusura, passaggio chiave, avvicinamento*.
   - **Holandês (`nl`)**: *boorhaak, standplaats / topanker, klemblokje / friend, greep, lijstje, sloper, spleet, hoekversnijding, overhang, plaat, uitklimmen, sleutelpassage, aanloop*.
   - **Japonês (`ja`)**: *ボルト, 終了点 / 支点, ナチュラルプロテクション / カム, ホールド, カチ, スローパー, クラック, コーナー / ダイヒードラル, オーバーハング, スラブ, 完登, 核心 (クルックス), アプローチ*.
   - **Árabe (`ar`)**: texto fluente em árabe padrão moderno (RTL), mantendo termos técnicos claros (*مسامير التثبيت / البراغي، نقطة التثبيت، قبضة، شق صخري، جدار مائل، مسار الاقتراب*) e preservando números/graus de escalada (`7a`, `V5`, `6sup`) e URLs/caminhos sem corromper a sintaxe Markdown.
3. **Markdown e segurança:**
   - Preserve níveis de título (`#`, `##`), listas, negritos, links e blocos de código.
   - Em alertas de segurança, regras de acesso, propriedade privada e preservação ambiental, priorize clareza absoluta e precisão fiel ao original.

---

## 3. Gravação Atômica via `aresta_salvar_traducoes_croqui`

Para cada idioma traduzido, envie o lote em uma única chamada:

```json
{
  "idioma": "en",
  "traducoes": [
    {
      "uid": "Crq00000000001",
      "campo": "resumo",
      "texto": "Classic limestone crag with bolted sport routes and boulders.",
      "origem": "ia"
    }
  ]
}
```

- Sempre use `"origem": "ia"` ao salvar traduções geradas pelo agente.
- A ferramenta valida atomicamente todos os itens do lote e retorna o `resumo_atualizado`. Caso algum item falhe validação de Markdown, corrija o link/imagem e reenvie o lote.
- Ao concluir todos os idiomas solicitados, apresente um resumo conciso com o total traduzido/atualizado por idioma e lembre o usuário de que todas as mudanças podem ser revisadas na aba **Traduções** e desfeitas com `Ctrl+Z` (ou botão **Desfazer ações deste turno**).
