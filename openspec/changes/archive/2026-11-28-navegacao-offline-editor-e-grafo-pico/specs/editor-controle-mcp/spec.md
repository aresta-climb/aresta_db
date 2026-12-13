# Spec Delta

## ADDED Requirements

### Requirement: Ferramentas MCP de Importação, Sincronização e Edição de Navegação
O servidor MCP MUST disponibilizar ferramentas thread-safe integradas ao `QUndoStack` para importar arquivos `.gpx` (`aresta_importar_gpx_navegacao`), sincronizar OSM e relevo Terrarium `z=14` (`aresta_sincronizar_base_navegacao`), dividir/juntar trechos (`aresta_dividir_trecho_navegacao`, `aresta_juntar_trechos_navegacao`) e resolver conflitos (`aresta_resolver_conflito_waypoint`).

#### Scenario: Importação de lote GPX e resolução de conflito via MCP
- **WHEN** um agente invoca `aresta_importar_gpx_navegacao` para um pico e em seguida chama `aresta_resolver_conflito_waypoint` em um ponto sinalizado
- **THEN** o servidor deduplica os trechos e consolida o ponto único no modelo via comandos reversíveis na `QUndoStack`

### Requirement: Ferramentas MCP de Validação e Renderização Visual de Navegação
O servidor MCP MUST expor `aresta_validar_navegacao_pico` (retornando diagnóstico de conectividade, conflitos pendentes e setores desvinculados) e `aresta_renderizar_mapa_navegacao` (retornando metadados JSON e imagem PNG Base64 do mapa geográfico renderizado com grade graduada).

#### Scenario: Renderização visual e diagnóstico topológico via MCP
- **WHEN** o cliente MCP chama `aresta_validar_navegacao_pico` e `aresta_renderizar_mapa_navegacao` para um pico
- **THEN** o servidor retorna o relatório estruturado de saúde topológica e os blocos intercalados `[Texto JSON, Imagem PNG Base64]` com curvas de nível, trilhas, destinos e grade geográfica
