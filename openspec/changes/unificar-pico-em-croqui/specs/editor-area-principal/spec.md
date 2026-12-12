# Spec Delta

## MODIFIED Requirements

### Requirement: Hidratação e Salvamento Externo de Mapas de Navegação YAML
A Área Principal SHALL ler e persistir recursivamente os wrappers `ONEOF_CONTEUDO` em `.yaml` referenciados por `Croqui.mapa_navegacao` (`mapa_navegacao.yaml` e cache topográfico `base_navegacao.yaml`), hidratando `conteudo` em memória ao abrir e mantendo apenas o `caminho` relativo em `croqui.yaml` ao salvar.

#### Scenario: Carregamento e salvamento de mapa_navegacao.yaml sem mutar objetos em tela
- **WHEN** um croqui contendo `mapa_navegacao: { caminho: mapa_navegacao.yaml }` na raiz é aberto, editado e salvo na Janela Principal
- **THEN** o editor hidrata `croqui.mapa_navegacao.conteudo` na abertura e grava `mapa_navegacao.yaml` por cópia profunda no salvamento mantendo o estado em memória intacto
