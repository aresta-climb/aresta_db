# Especificação: Flags Experimentais do Editor (`editor-flags-experimentais`)

## Purpose

Define o mecanismo centralizado e imutável de flags experimentais de linha de comando do Editor Aresta (`--habilitar-acp`, `--habilitar-navegacao` e `--habilitar-experimentais`), desativadas por padrão em produção, que controla de forma consistente a visibilidade de funcionalidades em maturação na interface gráfica, no Painel de Qualidade e no servidor MCP sem corromper dados existentes em disco.

## Requirements

### Requirement: Configuração Imutável e Parsing via Linha de Comando das Flags Experimentais
O Editor Aresta MUST disponibilizar uma estrutura imutável de flags experimentais com duas chaves independentes (`acp` e `navegacao`), ambas `False` por padrão, configuráveis exclusivamente pela linha de comando via `--habilitar-acp`, `--habilitar-navegacao` e pelo atalho `--habilitar-experimentais` (que ativa ambas simultaneamente), preservando argumentos posicionais e demais modos de execução (`--headless`, `--smoke-test`, `--mcp-bridge`).

#### Scenario: Valores padrão seguros para release sem argumentos experimentais
- **WHEN** o Editor Aresta inicia sem nenhuma flag experimental na linha de comando
- **THEN** todas as flags experimentais (`acp` e `navegacao`) MUST resolver para `False`
- **AND** nenhum subsistema experimental (ACP ou aba/campos de Navegação) é exposto ao usuário ou ao agente MCP, enquanto Traduções permanece ativo por padrão

#### Scenario: Ativação individual ou combinada por linha de comando
- **WHEN** o Editor Aresta inicia com `--habilitar-acp` ou `--habilitar-navegacao` (isolados ou combinados) junto de um caminho opcional de croqui local ou `--headless`
- **THEN** apenas as flags correspondentes MUST resolver para `True`
- **AND** os argumentos posicionais do croqui local e os demais parâmetros do CLI são preservados sem interferência

#### Scenario: Atalho para habilitar todas as funcionalidades experimentais
- **WHEN** o Editor Aresta inicia com `--habilitar-experimentais`
- **THEN** `acp` e `navegacao` MUST resolver simultaneamente para `True`

### Requirement: Preservação Integral de Dados de Croqui e Malha Rodoviária com Flags Desativadas
Quando `navegacao` estiver `False`, o Editor Aresta MUST ocultar exclusivamente a superfície de edição, qualidade e ferramentas MCP de navegação, preservando intactos os dados existentes em memória e disco (`mapa_navegacao.yaml`, `base_navegacao.yaml`) ao carregar e salvar croquis, mantendo Traduções (`idioma_original`, `i18n/*.yaml`), a malha rodoviária OSM (`malha_estrada`) e o pipeline de deploy (`scripts/deploy_generated.py`) plenamente ativos.

#### Scenario: Abertura e salvamento sem perda de dados ocultos
- **WHEN** um croqui que possui `idioma_original`, sidecars `i18n/*.yaml` e `mapa_navegacao.yaml` é aberto e salvo no Editor com `navegacao=False`
- **THEN** o formulário da aba Dados exibe `Idioma Original` normalmente e omite `Mapa de Navegação`
- **AND** os arquivos `croqui.yaml`, `i18n/*.yaml`, `mapa_navegacao.yaml` e `base_navegacao.yaml` permanecem preservados sem perda de dados ao salvar

#### Scenario: Malha rodoviária permanece ativa com navegação desabilitada
- **WHEN** o Editor opera com `navegacao=False`
- **THEN** o botão `"Gerar Mapa de Pontos"` no widget de `Localização` do Croqui e a tarefa `etapa1_malha_estrada_croqui` no Painel de Qualidade MUST permanecer visíveis e funcionais
