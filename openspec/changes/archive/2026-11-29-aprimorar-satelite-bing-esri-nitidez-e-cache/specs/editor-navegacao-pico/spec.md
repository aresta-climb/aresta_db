# Spec Delta

## REMOVED Requirements

### Requirement: Camada de Satélite Online Pré-Integrada com Zoom Dinâmico e Fonte HTTP Customizável

## ADDED Requirements

### Requirement: Camada de Satélite Online Multi-Provedor com Supersampling e Cache Inteligente
O Editor SHALL disponibilizar `Satélite Online` com `Bing Aerial` como padrão pré-integrado e `Esri World Imagery` como opção integrada sem chave de API, carregando até `z = 23` por *supersampling* sem frestas de grade, travando automaticamente no maior nível com dados reais, reutilizando tiles finos em cache no *unzoom* curto, exibindo atribuição no rodapé e aceitando URL `http://`/`https://` customizada.

#### Scenario: Ativação imediata em um clique com provedor padrão Bing Aerial e atribuição visível
- **WHEN** o colaborador marca `Satélite Online` na aba `Navegação` ou no Wizard de pré-integração GPX sem nenhuma configuração prévia
- **THEN** o Editor carrega imediatamente em segundo plano os tiles `Bing Aerial` via QuadKey para a janela visível sem frestas brancas entre tiles, oculta o preenchimento translúcido de vegetação sobre a foto, exibe a atribuição da Microsoft/Bing no rodapé do mapa e não grava nenhuma imagem na pasta `database/` do croqui

#### Scenario: Refinamento dinâmico por supersampling, reuso em unzoom e trava automática no zoom máximo
- **WHEN** o usuário aproxima o mapa até níveis profundos (até `z = 23`) onde o servidor retorna ausência de dados (`HTTP 404/204` ou cartão *placeholder* de indisponibilidade) e em seguida afasta o zoom (`unzoom` de `1` ou `2` níveis)
- **THEN** o Editor antecipa a subida de nível em zooms intermediários reduzindo suavemente os tiles nítidos, trava no maior zoom com imagem real interpolando o ancestral em cache sem mostrar blocos de aviso e, ao afastar o zoom sobre área já inspecionada em maior detalhe, reutiliza e redimensiona os tiles filhos já em cache de sessão sem requisitar novamente a rede

#### Scenario: Alternância entre provedores pré-integrados (Bing e Esri) e URL HTTP/HTTPS customizada
- **WHEN** o colaborador abre o diálogo discreto de configuração de fonte de satélite, alterna entre `Bing Aerial`, `Esri World Imagery` ou informa uma URL `http://`/`https://` customizada (`{q}`, `{z}/{x}/{y}` ou `{tms_y}`)
- **THEN** o Editor valida o esquema e os placeholders, persiste a escolha apenas nas preferências locais do usuário, limpa os caches de sessão para recarregar os tiles do novo provedor e atualiza o rodapé de atribuição conforme a fonte ativa
