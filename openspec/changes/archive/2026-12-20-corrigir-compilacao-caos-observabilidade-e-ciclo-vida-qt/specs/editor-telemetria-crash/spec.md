## ADDED Requirements

### Requirement: Distinção Tipada entre Validação de Conteúdo do Croqui e Erros Internos do Compilador
O sistema SHALL classificar erros de compilação exclusivamente por tipo de exceção (`ErroValidacaoCroqui` e `ErroValidacaoCompilacao`), mantendo apenas erros genuínos de validação de conteúdo/schema do croqui como `WARNING` local sem abrir issue no Sentry. Qualquer outra exceção durante a compilação (bugs internos, vazamentos de *Shadow State* ou ausência de recurso gerenciado) MUST ser reportada ao Sentry via `reportar_erro` e registrada em `ERROR`.

#### Scenario: Erro genuíno de validação de conteúdo do croqui não abre issue no Sentry
- **WHEN** a compilação de um croqui falha exclusivamente por erro genuíno de validação de conteúdo ou schema (ex.: imagem em formato PNG proibido, ponto de interesse fora dos limites ou UID obrigatório inválido)
- **THEN** o compilador propaga `ErroValidacaoCompilacao` com causa `ErroValidacaoCroqui` e o editor exibe o diagnóstico ao usuário registrando apenas `logger.warning`, sem abrir issue no Sentry.

#### Scenario: Bug interno ou vazamento de Shadow State durante a compilação é reportado ao Sentry
- **WHEN** a compilação falha por erro interno inesperado (ex.: `TypeError`, `KeyError`, `AttributeError`, vazamento de extensão de *Shadow State* ou `FileNotFoundError` de recurso gerenciado), isoladamente ou misturado a erros de validação
- **THEN** o compilador levanta exceção de falha interna (não `ErroValidacaoCompilacao`), e o editor registra `logger.error` e reporta o erro ao Sentry com stacktrace e diário anexado.
