# Delta Specification: `editor-controle-mcp`

## MODIFIED Requirements

### Requirement: Omissão de Extensões e Campos Protobuf Invisíveis na Árvore e no Esquema MCP
As ferramentas `aresta_obter_arvore` e `aresta_obter_esquema_proto` MUST omitir chaves de extensão Protobuf iniciadas por `"[aresta."` (como `ext_metadados_arquivo`), todos os campos marcados no `croqui.proto` com `(aresta.formato_na_ui) = INVISIVEL` ou `(aresta.mensagem_formato_na_ui) = INVISIVEL`, e os campos pertencentes à funcionalidade experimental desativada (`mapa_navegacao` quando `navegacao=False`), mantendo visíveis `idioma_original` e os identificadores `uid`, `alvo_uid` e `pontos_uids`.

#### Scenario: Omissão de ext_metadados_arquivo e campos INVISIVEL em aresta_obter_arvore preservando UIDs
- **WHEN** o cliente MCP chama `aresta_obter_arvore` em um croqui contendo extensões `[aresta.ArquivoSetor.ext_metadados_arquivo]`, campos `precomputados`, `malha_estrada`, `arquivos_externos`, `ultima_migracao`, `curadoria_betas`, `compilado` e campos legados de referência (`id`, `ids`, `escalada`, `setor`, `grupo`)
- **THEN** o dicionário retornado em `dados` e `tamanhos_repeated` omite recursivamente todas essas chaves e extensões, mas preserva integralmente os campos `uid`, `alvo_uid` e `pontos_uids` em todas as mensagens

#### Scenario: Omissão de campos e tipos INVISIVEL em aresta_obter_esquema_proto preservando UIDs
- **WHEN** o cliente MCP chama `aresta_obter_esquema_proto` (com ou sem `tipo_mensagem`)
- **THEN** a definição estruturada das mensagens omite os campos internos/depreciados marcados como `INVISIVEL` (como `precomputados`, `malha_estrada`, `compilado` e campos legados de `Referencia`), mantendo documentados os campos `uid`, `alvo_uid` e `pontos_uids`

#### Scenario: Omissão de campos e mensagens experimentais desabilitados no MCP
- **WHEN** o servidor MCP opera com `navegacao=False` e o cliente chama `aresta_obter_arvore` ou `aresta_obter_esquema_proto`
- **THEN** `mapa_navegacao` MUST ser omitido de `Croqui` na árvore, no esquema estruturado e na lista de mensagens disponíveis (excluindo tipos exclusivos de navegação), enquanto `idioma_original` MUST permanecer visível por padrão

### Requirement: Registro Canônico Unificado de Ferramentas MCP Compartilhado com Modo Headless
O registro do catálogo completo de ferramentas MCP de um croqui MUST residir em uma função canônica única compartilhada entre a `JanelaPrincipal` e o modo *headless* (`SessaoEditorHeadless`), expondo sempre as ferramentas estáveis de tradução (`aresta_listar_traducoes_pendentes`, `aresta_salvar_traducoes_croqui`) e registrando as ferramentas de navegação apenas quando `navegacao=True`, refletindo a mesma regra em `aresta_avaliar_qualidade` e `aresta_capturar_canvas`.

#### Scenario: Paridade de ferramentas de domínio entre modo gráfico e modo headless
- **WHEN** uma sessão MCP é inicializada em modo *headless* sobre um croqui aberto
- **THEN** todas as ferramentas estáveis de mutação (`aresta_alterar_campo`, `aresta_alterar_em_lote`, `aresta_adicionar_repeated`, `aresta_remover_repeated`, `aresta_mover_repeated`, `aresta_migrar_escalada`, `aresta_migrar_setor`, referências, imagens e traduções `aresta_listar_traducoes_pendentes`/`aresta_salvar_traducoes_croqui`), inspeção/visão de mapas (`aresta_obter_arvore`, `aresta_listar_escaladas`, `aresta_renderizar_mapa`), conhecimento (`aresta_obter_esquema_proto`, `aresta_listar_skills`, `aresta_ler_skill`, `aresta_avaliar_qualidade`) e ciclo de vida (`aresta_compilar`, `aresta_salvar`, `aresta_status_workspace`) ficam disponíveis e executam diretamente em memória na mesma thread

#### Scenario: Ocultação das ferramentas MCP experimentais quando suas flags estão desligadas
- **WHEN** o catálogo MCP é registrado na `JanelaPrincipal` ou em `SessaoEditorHeadless` com `navegacao=False`
- **THEN** `tools/list` NÃO MUST expor ferramentas de navegação (`aresta_importar_gpx_navegacao`, `aresta_sincronizar_base_navegacao`, `aresta_validar_navegacao_croqui`, `aresta_renderizar_mapa_navegacao` e edição de grafo), mas MUST expor `aresta_listar_traducoes_pendentes` e `aresta_salvar_traducoes_croqui` por padrão
- **AND** `aresta_avaliar_qualidade` MUST omitir apenas as tarefas de navegação de seu resumo, etapas e `tarefas_pendentes`, mantendo `etapa2_traducoes_croqui` sempre ativa
- **AND** ao habilitar `--habilitar-navegacao`, as ferramentas e critérios de navegação voltam a ser expostos integralmente

#### Scenario: Retorno descritivo ao capturar viewport de janela em modo headless
- **WHEN** um cliente invoca `aresta_capturar_canvas` em uma sessão *headless* onde não há widgets de interface gráfica instanciados
- **THEN** o servidor MCP retorna `isError: True` com mensagem clara informando que o viewport gráfico não está disponível em modo *headless* e orientando o uso de `aresta_renderizar_mapa` ou `aresta_obter_arvore`
