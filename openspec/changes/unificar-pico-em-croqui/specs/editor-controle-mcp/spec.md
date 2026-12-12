# Spec Delta

## MODIFIED Requirements

### Requirement: Listagem Paginada e Enriquecida de Betas Não Scorados via MCP
O servidor MCP MUST disponibilizar `aresta_listar_betas_nao_scorados` (aceitando `offset`, `limite` e `alvo_setor` opcionais) retornando apenas escaladas com itens pendentes em `betas_nao_scorados`, enriquecidas com os metadados da escalada e da raiz de `Croqui` (`indice_curadoria`, `escalada_uid`, `nome`, `dificuldade`, `modalidade`, `setor_uid`, `setor_nome`, `croqui_nome`, `cidade`, `estado`, `conquistadores`, `betas_nao_scorados`, `betas_nao_revisados`) e omitindo `betas_rejeitados`.

#### Scenario: Paginação de escaladas com betas_nao_scorados em croqui de grande porte
- **WHEN** o cliente MCP chama `aresta_listar_betas_nao_scorados(offset=0, limite=20)` em um croqui contendo centenas de escaladas e milhares de itens em `betas_rejeitados`
- **THEN** o servidor retorna `total_escaladas_pendentes`, `total_candidatos_pendentes`, `offset`, `limite`, `tem_mais` e a fatia de até 20 itens contendo os metadados de cada escalada (`croqui_nome`, `cidade`, `estado` da raiz) e sua lista `betas_nao_scorados`, sem incluir `betas_rejeitados` no payload JSON

### Requirement: Ferramentas MCP de Importação, Sincronização e Edição de Navegação
O servidor MCP MUST disponibilizar ferramentas thread-safe integradas ao `QUndoStack` operando diretamente sobre o grafo único `Croqui.mapa_navegacao` (sem parâmetro `indice_pico`) para importar arquivos `.gpx` (`aresta_importar_gpx_navegacao`), sincronizar OSM e relevo Terrarium `z=14` (`aresta_sincronizar_base_navegacao`), dividir/juntar trechos (`aresta_dividir_trecho_navegacao`, `aresta_juntar_trechos_navegacao`) e resolver conflitos (`aresta_resolver_conflito_waypoint`).

#### Scenario: Importação de lote GPX e resolução de conflito via MCP
- **WHEN** um agente invoca `aresta_importar_gpx_navegacao` para o croqui aberto e em seguida chama `aresta_resolver_conflito_waypoint` em um ponto sinalizado sem informar índice de pico
- **THEN** o servidor deduplica os trechos e consolida o ponto único em `Croqui.mapa_navegacao` via comandos reversíveis na `QUndoStack`

### Requirement: Ferramentas MCP de Validação e Renderização Visual de Navegação
O servidor MCP MUST expor `aresta_validar_navegacao_croqui` (retornando diagnóstico de conectividade, conflitos pendentes e setores desvinculados de `Croqui.mapa_navegacao`, sem argumento `indice_pico`) e `aresta_renderizar_mapa_navegacao` (retornando metadados JSON e imagem PNG Base64 do mapa geográfico renderizado com grade graduada).

#### Scenario: Renderização visual e diagnóstico topológico via MCP
- **WHEN** o cliente MCP chama `aresta_validar_navegacao_croqui` e `aresta_renderizar_mapa_navegacao` para o croqui aberto
- **THEN** o servidor retorna o relatório estruturado de saúde topológica e os blocos intercalados `[Texto JSON, Imagem PNG Base64]` com curvas de nível, trilhas, destinos e grade geográfica
