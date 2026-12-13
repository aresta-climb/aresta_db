# Spec Delta

## REMOVED Requirements

### Requirement: Camada Opcional de Satélite Online por Cota Individual do Usuário (BYOK)

## ADDED Requirements

### Requirement: Camada de Satélite Online Pré-Integrada com Zoom Dinâmico e Fonte HTTP Customizável
O Editor SHALL disponibilizar a camada `Satélite Online` pronta para uso imediato com `Esri World Imagery` sem chave de API, carregando dinamicamente os tiles visíveis até `z = 23` apenas em sessão, interpolando automaticamente o ancestral em cache na falta de dados finos, exibindo atribuição no rodapé e permitindo configurar URL `http://`/`https://` customizada.

#### Scenario: Ativação imediata em um clique com provedor padrão Esri e atribuição visível
- **WHEN** o colaborador marca `Satélite Online` na aba `Navegação` ou no Wizard de pré-integração GPX sem nenhuma configuração prévia
- **THEN** o Editor carrega imediatamente em segundo plano os tiles do provedor padrão `Esri World Imagery` para a janela visível com opacidade integral, oculta o preenchimento translúcido de vegetação sobre a foto, exibe a atribuição obrigatória da Esri/Maxar no rodapé do mapa e não grava nenhuma imagem na pasta `database/` do croqui

#### Scenario: Refinamento dinâmico por viewport e interpolação automática ao ultrapassar o zoom nativo
- **WHEN** o usuário aproxima ou move o mapa com `Satélite Online` ativo até níveis profundos (até `z = 23`) e a fonte retorna ausência de dados (`HTTP 404/204` ou imagem *placeholder* de indisponibilidade) a partir de determinado nível
- **THEN** o Editor atualiza apenas a camada de satélite sem reconstruir curvas de nível ou vetores, interrompe requisições de níveis ainda mais profundos naquele quadrante e mantém o tile ancestral mais nítido em cache ampliado com interpolação suave sem exibir blocos cinzas nem piscadas em branco

#### Scenario: Configuração opcional de URL HTTP ou HTTPS customizada e restauração do padrão Esri
- **WHEN** o colaborador aciona o botão discreto de configuração de fonte de satélite, observa a URL padrão da Esri pré-preenchida, informa uma URL `http://` ou `https://` customizada com placeholders de tile (ex.: servidor HTTP local de ortomosaico de drone) ou clica em restaurar padrão
- **THEN** o Editor valida o esquema `http://` ou `https://`, persiste a escolha apenas nas preferências locais do usuário, limpa o cache de sessão para recarregar os tiles da nova fonte e atualiza o texto do rodapé de atribuição de acordo com o provedor ativo
