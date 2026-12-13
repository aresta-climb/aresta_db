---
name: avaliar_betas_croqui
description: Avalia e pontua candidatos em betas_nao_scorados do croqui aberto no Editor Aresta via MCP usando sub-agentes AvaliadorBetas com triagem automática (>= 80 aprova, 30..79 revisão humana, < 30 rejeita).
---

# Avaliação e Pontuação de Betas Não Scorados (100% via MCP `editor-aresta`)

Sua missão é ler as entradas de `curadoria_betas.conteudo.escaladas` do croqui alvo no **Editor Aresta** via servidor MCP **`editor-aresta`**, avaliar todos os candidatos em `betas_nao_scorados` e submetê-los em lote via **`aresta_pontuar_betas`**, que aplica triagem automática pelos limiares canônicos (`>= 80` aprova em `Escalada.betas`, `30..79` envia para `betas_nao_revisados` para revisão humana, `< 30` rejeita em `betas_rejeitados`).

> [!CAUTION]
> **Regras Inegociáveis de Curadoria:**
> - **Use apenas `aresta_pontuar_betas` para avaliar candidatos**: a triagem automática (`>= 80` aprovação direta, `30..79` fila amarela de revisão humana, `< 30` descarte automático) é executada atomicamente pelo próprio controlador via `QUndoStack` (reversível com `Ctrl+Z`).
> - **NUNCA** chame `aresta_remover_betas` de forma autônoma durante a pontuação em lote; essa ferramenta é **exclusiva para pedidos explícitos do usuário ou mantenedor**.
> - **NUNCA** edite manualmente o arquivo `curadoria_betas.yaml` ou `.md` no disco (`write_file`, `edit_file`). Todas as mutações devem ser feitas via ferramentas MCP do `editor-aresta` para preservar `snippets`, `midia` e o histórico de Undo/Redo.

---

## 1. Identificação do `id_croqui` e Leitura Paginada via MCP (`editor-aresta`)

> [!IMPORTANT]
> **Suporte a Múltiplos Croquis Abertos (`id_croqui`):**
> - Se o usuário já informou o `id_croqui` (ex.: no prompt copiado da aba **Betas**), passe `id_croqui="<id_croqui>"` em **TODAS** as chamadas às ferramentas do `editor-aresta` (`aresta_status_workspace`, `aresta_listar_betas_nao_scorados`, `aresta_pontuar_betas`, `aresta_adicionar_betas_revisao`, `aresta_remover_betas`, `aresta_salvar`).
> - Se o `id_croqui` não foi informado, chame primeiro `aresta_listar_croquis()` (que funciona sem `id_croqui`) para descobrir os croquis em `abertos`; havendo mais de um croqui aberto, selecione o alvo ou pergunte ao usuário antes de prosseguir.

> [!TIP]
> **Escalabilidade para Croquis de 1.000+ Vias:**
> **NUNCA** chame `aresta_obter_arvore(alvo="curadoria_betas.conteudo")` no croqui inteiro para buscar candidatos pendentes — em croquis grandes, `betas_rejeitados` acumula milhares de URLs descartadas e gera payloads de vários megabytes.
> Use **sempre** a ferramenta dedicada `aresta_listar_betas_nao_scorados`, que já filtra apenas escaladas com `betas_nao_scorados` não vazios, omite `betas_rejeitados` e já retorna os metadados enriquecidos da escalada (`indice_curadoria`, `escalada_uid`, `nome`, `dificuldade`, `modalidade`, `setor_uid`, `setor_nome`, `croqui_nome`, `cidade`, `estado` e `conquistadores`).

1. Chame `aresta_status_workspace(id_croqui="<id_croqui>")` (omitindo `id_croqui` apenas se houver 1 croqui aberto) para confirmar o `id_croqui` ativo.
2. Chame `aresta_listar_betas_nao_scorados(id_croqui="<id_croqui>", offset=0, limite=25)` (opcionalmente filtrando por `alvo_setor`) para obter a primeira página de escaladas com candidatos pendentes:
   - Cada item retornado em `escaladas` já contém `indice_curadoria` (o índice `<idx>` em `curadoria_betas.conteudo.escaladas.<idx>`), os metadados completos da via/boulder e as listas atuais de `betas_nao_scorados` e `betas_nao_revisados`.
3. Caso o croqui ainda não tenha passado pela coleta de betas (`total_escaladas_pendentes == 0`), consulte a skill `coletar_betas_croqui` (`aresta_coletar_betas`).
4. Se `tem_mais == true`, processe e grave a página atual (Passos 2 e 3 abaixo) e em seguida busque a próxima página com `aresta_listar_betas_nao_scorados(id_croqui="<id_croqui>", offset=0, limite=25)` (como as escaladas avaliadas têm `betas_nao_scorados` limpo, elas saem automaticamente da fila pendente!).

---

## 2. Calibração de Score (`llm_confidence_score`) e Avaliação Paralela (`AvaliadorBetas`)

> [!IMPORTANT]
> **Atenção aos 2 limiares de triagem automática (`>= 80` e `< 30`):**
> A ferramenta `aresta_pontuar_betas` aplica automaticamente os mesmos limiares de cor da aba **Betas**:
> - **`80` a `100` (Verde — aprovação automática em `Escalada.betas`)**: reservado exclusivamente para vídeos, reels, posts ou relatos em primeira mão comprovadamente sobre a escalada específica daquele croqui/cidade (`croqui_nome` / `cidade` / `estado`, atenção a homônimos em outros estados como Pedra Grande de Atibaia vs. Igarapé) mostrando a escalada ou trazendo beta útil dos movimentos.
> - **`30` a `79` (Amarelo — enviado para `betas_nao_revisados` para revisão humana)**: qualquer candidato em dúvida, menção superficial, foto posada na base ou ambiguidade moderada que você queira submeter à revisão manual humana.
> - **`0` a `29` (Vermelho — rejeição automática em `betas_rejeitados`)**: ruído inequívoco, via homônima em outro estado/pico, ou páginas que apenas referenciam/incorporam PDFs de croquis ou guias antigos (como Scribd, Issuu, Academia.edu, ResearchGate ou diretórios/agregadores genéricos).

1. Defina o sub-agente especialista `AvaliadorBetas` via `define_subagent`:
   ```python
   define_subagent(
       Name="AvaliadorBetas",
       Description="Avalia relevância semântica e correspondência de vídeos, reels e relatos de blog para escaladas",
       SystemPrompt="""Você é um especialista em escalada em rocha e boulder no Brasil.
Sua missão é avaliar candidatos a beta (YouTube, Instagram, TikTok, Facebook e Blogs) para escaladas específicas de um croqui.
Para cada candidato fornecido em betas_nao_scorados:
- Compare o nome da via, grau, modalidade, setor, croqui_nome, cidade e estado com o título, URL e snippets da mídia (cuidado com picos homônimos em outras cidades/estados).
- Atribua um score inteiro de confiança de 0 a 100 (llm_confidence_score) seguindo rigorosamente os limiares automáticos:
  * >= 80 (Verde - aprovação automática): Certeza de que é sobre a via específica neste pico/cidade E contém vídeo/fotos da escalada ou relato de beta. Será aprovado diretamente em Escalada.betas.
  * 30 a 79 (Amarelo - revisão humana): Ambíguo, menção superficial ou qualquer caso em que você queira que um humano revise na aba Betas.
  * < 30 (Vermelho - rejeição automática): Ruído, homônimo em outro local, ou páginas que apenas referenciam/incorporam PDFs de croquis ou guias antigos (ex.: Scribd, Issuu, agregadores). Será descartado diretamente para betas_rejeitados.
- Escreva uma justificativa curta e objetiva em português (llm_reasoning) explicando por que o candidato recebeu aquela nota.
Retorne apenas {escalada_uid, avaliacoes: [{url, llm_confidence_score, llm_reasoning}]}."""
   )
   ```
2. Divida as escaladas com `betas_nao_scorados` em lotes de 5 a 10 escaladas e invoque os sub-agentes em paralelo via `invoke_subagent`.
   - **Clientes MCP sem `define_subagent`/`invoke_subagent` (ex.: Cursor, Claude Desktop, Codex):** utilize o mecanismo equivalente de subagentes do cliente ou avalie diretamente em lotes de 5 a 10 escaladas aplicando rigorosamente a mesma régua de calibração acima.

---

## 3. Gravação Atômica e Triagem Automática via `aresta_pontuar_betas`

1. Chame a ferramenta dedicada **`aresta_pontuar_betas`** no MCP `editor-aresta` passando `id_croqui` (quando aplicável) e a lista enxuta `escaladas`:
   ```json
   {
     "id_croqui": "<id_croqui>",
     "escaladas": [
       {
         "escalada_uid": "uid_da_escalada",
         "avaliacoes": [
           {
             "url": "https://youtube.com/watch?v=...",
             "llm_confidence_score": 95,
             "llm_reasoning": "Vídeo mostra a cadena completa da via no pico e cidade corretos."
           }
         ]
       }
     ]
   }
   ```
   A ferramenta valida todas as URLs e scores antecipadamente (*fail-fast*), aplica triagem automática em um único `CmdMacro` atômico (`>= 80` aprova em `Escalada.betas`, `30..79` move para `betas_nao_revisados` preservando `snippets` e ordenação decrescente, `< 30` rejeita em `betas_rejeitados`) e retorna `aprovados_automaticamente`, `enviados_revisao_humana`, `rejeitados_automaticamente` e o total restante na fila.
2. Chame `aresta_salvar(id_croqui="<id_croqui>")` ao final caso o usuário tenha solicitado persistência imediata e informe ao usuário o resumo de aprovados, descartados e eventuais itens na faixa amarela (`30..79`) aguardando revisão humana na seção **2. Betas Não Revisados** da aba **Betas** do Editor Aresta.

---

## 4. Adição para Revisão e Remoção Explícita via MCP

- **Enfileirar novo link para revisão (`aresta_adicionar_betas_revisao`):** quando o usuário enviar links ou você localizar novos vídeos/relatos fora da coleta automática, chame `aresta_adicionar_betas_revisao(id_croqui="<id_croqui>", itens=[{escalada_uid, url, titulo?, fonte?, snippets?, llm_confidence_score?, llm_reasoning?}])`. Se incluir nota + justificativa, o item entra direto em `betas_nao_revisados`; sem nota, entra em `betas_nao_scorados`. URLs que estavam em `betas_rejeitados` são resgatadas de volta para revisão (itens já aprovados em `Escalada.betas` permanecem intactos).
- **Remover beta específico sob pedido explícito (`aresta_remover_betas`):** apenas quando o usuário ou mantenedor pedir explicitamente para remover um beta incorreto, chame `aresta_remover_betas(id_croqui="<id_croqui>", itens=[{escalada_uid, url}], bloquear_futura_coleta=True)` para removê-lo de `Escalada.betas` ou das filas pendentes e registrá-lo em `betas_rejeitados` contra futuras coletas.
