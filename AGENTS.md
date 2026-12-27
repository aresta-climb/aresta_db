# Princípios de Engenharia Aresta (`aresta_db`)

Para garantir que o nosso código, seja ele escrito por humanos ou por agentes autônomos de IA (como Google Antigravity e OPSX), se mantenha coeso, testável, sustentável e simples, adotamos doze princípios basilares e inegociáveis.

Estes princípios devem guiar toda e qualquer nova implementação, revisão ou refatoração no repositório.

## I. Tudo em Português
Todo o repositório deve **OBRIGATORIAMENTE** ser em português brasileiro. Isso inclui, mas não se limita a: documentação, especificações (OpenSpec), comentários de código, docstrings, mensagens de erro, nomes de módulos, classes, funções, métodos e variáveis.
*Exceções:* Nomes de bibliotecas de terceiros, APIs externas, termos técnicos consolidados do ecossistema e títulos de seção exigidos em inglês pelo schema do OpenSpec.

## II. Modularidade e Desacoplamento (Library-First)
Toda funcionalidade DEVE começar e ser estruturada como uma biblioteca ou módulo independente.
- As bibliotecas devem ser autossuficientes, testáveis de forma isolada e claramente documentadas.
- Evite criar arquivos ou pacotes que sirvam apenas para fins puramente organizacionais; cada módulo separado deve ter um propósito funcional claro e uma interface pública coesa.
- Não misture regras de negócios em grandes monólitos ou diretamente acopladas a componentes visuais e de infraestrutura.

## III. Testes Orientados a Comportamento e Espelhamento 1:1
Os testes devem validar **o que** o código faz (comportamento), e nunca **como** ele foi implementado internamente.
- **Espelhamento 1:1 Obrigatório**: QUALQUER arquivo `.py` de produção DEVE possuir um arquivo `_test.py` correspondente no mesmo diretório. Se decidimos separar código em um arquivo próprio, ele possui por definição uma interface pública que deve ser testada.
- **Um Teste por Comportamento (Behavior-Driven Testing)**: Cada função de teste deve verificar um único comportamento ou regra de negócio observável através da API pública do módulo (seguindo a estrutura *Dado/Quando/Então* ou *Preparar/Agir/Verificar*).
- **Proibição de Change-Detector Tests**: É estritamente proibido escrever testes acoplados à implementação interna (inspecionar atributos privados, verificar a sequência de chamadas de métodos auxiliares internos ou replicar a lógica de produção dentro do asserto). Uma refatoração interna que preserve o contrato público nunca deve quebrar os testes.

## IV. 100% de Cobertura Comportamental e TDD (Red-Green-Refactor)
O Desenvolvimento Orientado a Testes (Test-Driven Development) e a cobertura integral são **obrigatórios** e inegociáveis.
- **Ciclo Red-Green-Refactor**: Os testes DEVEM ser escritos e vistos falhar (*Red*) antes do início de qualquer implementação de código de produção (*Green*), seguidos de refatoração (*Refactor*).
- **100% de Unit Test Coverage via Comportamento**: Qualquer alteração submetida deve manter 100% de cobertura de testes atingida exclusivamente exercitando comportamentos reais pela interface pública.
- **Resolução de Cobertura pelo Design**: Se uma linha ou ramificação (`if/else`, `try/except`) não puder ser alcançada por um teste de comportamento público, **o defeito está no código de produção** (código morto, validação defensiva redundante ou acoplamento direto de I/O). A solução obrigatória é simplificar o código de produção ou remover a ramificação inalcançável — sendo proibido usar mocks internos ou chamar métodos privados para forçar cobertura artificial.

## V. Fidelidade de Produção, Anti-Mocking e Testes de Integração em Primeiro Lugar
A suíte de testes deve ser representativa do comportamento real do sistema em produção.
- **Testes de Integração em Primeiro Lugar**: Priorize testar as fronteiras e os contratos entre os componentes do sistema antes de descer para detalhes isolados.
- **Proibição de Mocks para Código Interno**: É proibido usar `unittest.mock`, `MagicMock`, `patch` ou `monkeypatch` para isolar classes, modelos Protobuf, estado ou bibliotecas internas do próprio projeto. Use sempre as implementações reais, sistema de arquivos temporário real (`tmp_path`) e bancos em memória/temporários.
- **Bibliotecas `test-only` de Fakes Determinísticos**: Para fronteiras externas (rede, GitHub, Supabase, Discord, servidores HTTP ou hardware), devem ser utilizadas **bibliotecas `test-only` de Fakes determinísticos** em memória (configuráveis inclusive para simular falhas determinísticas de I/O), evitando reimplementar stubs ad-hoc em cada arquivo de teste.
- **Fakes Também São Bibliotecas Testadas**: Toda biblioteca de Fake (`*_fake.py`) é uma biblioteca de primeira classe e DEVE obrigatoriamente possuir seu próprio arquivo de teste espelhado (`*_fake_test.py`) garantindo que o Fake cumpre fielmente o contrato real (inclusive fidelidade a códigos reais de produção como HTTP `403` com `error_code: "bad_jwt"` no `GET /auth/v1/user` do Supabase GoTrue e assinaturas assíncronas reais de SDKs nativos como PyWinRT).
- **Isolamento Estrito de `*_fake.py` fora de Produção**: É proibido importar módulos `*_fake.py` em código de produção (os pacotes de distribuição como Flatpak e PyInstaller excluem `*_fake.py`); protocolos e interfaces pertencem a módulos de produção, e módulos de smoke test empacotados em runtime NÃO devem usar o sufixo `_fake.py`. Valide imports de dependências nativas (como pacotes folha PEP 420 do PyWinRT) no `--smoke-test` do binário empacotado.
- **Jornada Ponta a Ponta, Robô Caótico e Smoke Test Obrigatórios para Novas Features**: Toda nova funcionalidade do Editor Aresta, do compilador ou de artefatos em `database/`/`compilado/` DEVE incluir:
  1. **Teste de jornada ponta a ponta pelo caminho real de produção** (ex.: `criar_novo_croqui` → edição pela UI → `salvar_croqui` com `persistir_no_disco=False` + `TarefaSalvamento` → 2ª edição e recompilação → `Undo`/`Redo` + recuperação de diário → descarte/fechamento), evitando testar apenas helpers isolados com parâmetros diferentes dos usados em runtime;
  2. **Integração ao Robô Caótico (`editor/caos/`)**: incluir novos buffers/estados em `calcular_hash_estado_modelo` (`oraculos_caos.py`), dados representativos na `FabricaDatasetCaos` e ações interativas no `MotorRoboCaoticoQt`;
  3. **Cobertura no Smoke Test pós-build (`editor/release_tools/smoke_test_pacote.py`)** sempre que a feature afetar fluxos principais do usuário, novos artefatos compilados ou dependências empacotadas (se for mudança puramente interna/cosmética sem impacto no pacote/fluxo E2E, declarar `N/A` justificado no `design.md`).

## VI. Simplicidade, Anti-Abstração e Documentação Contínua
O código DEVE ser simples, declarativo, bem documentado e fácil de compreender.
- Evite abstrações prematuras e códigos "espertos" (complexidade desnecessária). Siga a regra de ouro: *"Melhor um pouco de duplicação do que a abstração errada."*
- Pratique o DRY (Don't Repeat Yourself) de forma prudente: extraia apenas o que for óbvio e simples para reutilização clara.
- Mantenha docstrings explicando *o porquê* (intenção e invariantes) e atualize os arquivos `README.md` pertinentes sempre que introduzir ou alterar módulos e fluxos arquiteturais.

## VII. Inegociabilidade Perante Código Legado (Regra do Escoteiro)
A existência de código ou testes legados no repositório que ainda não sigam integralmente estes padrões **NÃO é desculpa nem precedente** para violá-los.
- Agentes autônomos e desenvolvedores estão proibidos de imitar antipadrões presentes em arquivos vizinhos (como uso de `MagicMock`/`patch`, *change-detector tests* ou identificadores em inglês).
- Sempre que tocar em um arquivo ou módulo existente que viole este `AGENTS.md`, você DEVE refatorar o trecho e os testes afetados para que passem a seguir integralmente estes princípios.

## VIII. Fail-Fast, Proibição de Fallbacks Silenciosos e Observabilidade Obrigatória no Sentry
O código DEVE operar por padrão sob a filosofia **Fail-Fast** (falhar cedo, de forma ruidosa e explícita), realizar **cortes limpos** ao evoluir contratos, schemas e arquiteturas e reportar anomalias ao **Sentry**.
- **Proibição de Fallbacks Legados por Padrão**: Quando um contrato, schema, formato de arquivo ou fluxo arquitetural for substituído, o caminho antigo DEVE ser integralmente removido na mesma alteração (migrando os dados existentes de uma só vez quando necessário). Por padrão, é proibido manter parâmetros opcionais legados, leitura dupla (*dual-read*) de formatos obsoletos ou ramificações de retrocompatibilidade.
- **Proibição de Degradação Silenciosa e Engolimento de Erros**: É proibido usar blocos `try/except` genéricos que engulam exceções (`pass`, retorno de valores vazios/padrão mágicos) ou `except ImportError` para mascarar dependências ausentes ou acoplamento indevido entre módulos. Se uma pré-condição, dependência ou invariante falhar, o sistema DEVE lançar uma exceção clara imediatamente para que a falha seja capturada nos testes, no CI ou no Sentry.
- **Observabilidade Obrigatória no Sentry**: Toda funcionalidade nova ou refatorada no Aresta Editor, compilador ou serviços auxiliares DEVE reportar explicitamente ao Sentry comportamentos inesperados, violações de contrato/invariante e falhas definitivas de rede/I/O, sendo proibido esconder falhas apenas em `print`/`logger.warning`. Mesmo quando uma contingência explícita (*escape hatch*) for autorizada, seu acionamento por falha operacional DEVE ser reportado ao Sentry. Adicionalmente:
  - É proibido suprimir envio ao Sentry fazendo matching por substring em exceções embrulhadas — utilize exclusivamente exceções tipadas de domínio (`isinstance`) para distinguir erros de validação do usuário de bugs internos;
  - Em fluxos sensíveis (como ACP/LLM), preserve o diagnóstico no Sentry extraindo apenas `(caminho_relativo, linha, funcao)` com `traceback.extract_tb` sem enviar `__traceback__` bruto nem `f_locals` (evitando `stacktrace: null` e vazamento de prompts/credenciais);
  - Blocos `except` amplos DEVEM registrar chamada direta a `log.warning`/`log.error` (além de helpers de reporte ao Sentry) para satisfazer o validador AST do CI (`test_proibicao_except_amplo_sem_observabilidade`).
- **Exceção Explícita (*Escape Hatch*)**: Fallbacks (sejam de compatibilidade ou dentro da lógica de negócios) e degradações graciosas **SÓ** podem ser implementados quando **explicitamente solicitados pelo usuário** para um caso específico. Agentes autônomos jamais devem introduzir fallbacks por iniciativa própria; na dúvida se um cenário exige fallback ou erro explícito, o padrão é falhar explicitamente ou perguntar ao usuário.

## IX. Responsividade Inegociável da UI, Padrão Único de Edição e Execução em Background (Orçamento de Meio Frame)
A thread principal de interface gráfica (Qt Event Loop / Main Thread) **JAMAIS** deve ser bloqueada por operações que excedam o orçamento de **meio frame (`~8ms` a 60fps / `~4ms` a 120fps)**, mantendo margem folgada abaixo do limite de um frame.
- **Proibição de I/O e Processamento Pesado na UI Thread**: Qualquer rotina que envolva rede/HTTP, scraping, banco de dados, leitura/escrita de múltiplos arquivos em disco, subprocessos, compilação, renderização de PDFs/imagens pesadas ou loops sobre coleções grandes DEVE obrigatoriamente ser executada em background (`QThread` / worker assíncrono).
- **Proibição de `processEvents()` como Muleta**: É estritamente proibido tentar "destravar" loops síncronos pesados na thread principal usando `QApplication.processEvents()`. Operações longas devem rodar fora da thread de UI, comunicando progresso e resultado exclusivamente via sinais (`Signal`) e aplicando mutações no `CroquiController` de forma atômica e coalescida na thread principal.
- **Cancelamento Cooperativo e Feedback Visual**: Toda tarefa em background acionada pelo usuário deve fornecer feedback visual imediato de progresso e suportar cancelamento cooperativo sem congelar a janela.
- **Padrão Único de Ergonomia e Ciclo de Vida nas Superfícies de UI**: Toda nova aba ou editor do Aresta Editor DEVE preservar o rascunho digitado sem perda silenciosa (consolidação automática via debounce/perda de foco e integração a `Ctrl+S`, `Ctrl+Z`/`Ctrl+Y`, troca de item/aba e fechamento da janela), implementar limpeza ordenada de sinais e timers (`encerrar_recursos` com `blockSignals`/`disconnect`, `@Slot` + `Qt.QueuedConnection` entre threads e `parent` + `deleteLater()` em `QGraphicsScene`/toasts para prevenir `SIGSEGV` em Linux `offscreen`), oferecer busca/navegação fluida em coleções grandes, tratar corretamente Unicode e direção RTL (`ar`) e **nunca** expor colaboradores não técnicos à resolução manual de conflitos Git/YAML no Editor (isolando eventuais conflitos na PR para revisão técnica ou `/ai-fix`).
- **Validação Anti-Flaky de Escala na UI**: Toda rotina que itera ou projeta a árvore do croqui na thread principal Qt DEVE possuir teste automatizado sobre uma **fixture sintética fixa de grande porte** (ex.: ~500 itens determinísticos em memória) validando invariantes algorítmicos determinísticos (zero I/O de disco, zero re-extração/re-hash redundante em edições incrementais e escopo restrito à visão ativa), garantindo o orçamento de `< 8ms` sem depender de variação de CPU no CI.

## X. Edições de Estado via Comandos do Histórico (Undo/Redo)
Toda e qualquer modificação no estado do croqui (seja no Protobuf, dados, imagens ou mapas) a partir da interface gráfica do editor deve ser realizada **obrigatoriamente** através do empilhamento de comandos na pilha global de histórico (`QUndoCommand` na pilha `historico`), e nunca por mutações diretas nos callbacks dos componentes gráficos. Isso garante que o estado do editor seja sempre passível de reversão (desfazer/refazer), auditoria e persistência no diário transacional de forma consistente e sincronizada.

## XI. Governança de Propostas de Evolução do Aresta (PEAs) e Pull Requests
- **PEA Aprovada antes de Funcionalidades Novas**: é proibido iniciar mudanças OpenSpec ou código de funcionalidades novas (no Aresta Editor, compilador ou pipelines) ou mudanças de contratos sem uma `PEA-NNNN` aprovada e integrada na branch `main` em `aresta_api/peas/` (sem campo `Status` de exceção como `Rascunho` ou `Rejeitada`). Caso não exista PEA aprovada, interrompa e conduza `/explorar-pea` (seguido de `/grill-me` e `/propor-pea`).
- **Via Rápida para Correções e Dados de Croquis**: atualizações de croquis em `database/`, bugfixes, issues do Sentry, otimizações internas e refatorações sem alterar produto dispensam PEA (sendo o OpenSpec técnico opcional), com submissão orientada a Pull Requests (sem `git push` direto na `main`).

## XII. Fronteiras de Repositório e Contratos Canônicos Obrigatórios em `aresta_api`
- **Confinamento de Infraestrutura de Backend em `aresta_backend`**: É estritamente proibido manter diretórios `supabase/` ou `cloudflare/` (migrations PostgreSQL, Edge Functions, Cloudflare Workers, Durable Objects ou regras de sync) em `aresta_db` ou em qualquer repositório fora de `aresta_backend`.
- **Fonte Única de Contratos em `aresta_api`**: Toda comunicação entre processos ou servidores próprios do ecossistema (REST/OpenAPI 3.1 em `aresta_api/openapi/`, esquemas binários `.proto` em `aresta_api/proto/` e schemas SQLite/D1 compartilhados em `aresta_api/sql/`) DEVE estar registrada e compilada no submódulo `aresta_api`.
- **Zero Duplicação Manual de Transporte**: Módulos Python de `aresta_db` (Editor Desktop, compilador e `serving`) DEVEM importar URLs de servidores, rotas REST e `TypedDict`s/Protobufs diretamente de `aresta_api/openapi/generated/python/` e `aresta_api/proto/generated/`, sendo proibido codificar strings literais de hosts ou rotas próprias (`*.supabase.co`, `previa.arestaclimb.com`, `/rest/v1/`, `/functions/v1/`, `/auth/v1/`, `/storage/v1/`) fora dos artefatos gerados.
- **Segurança de Workflows CI**: É proibido usar `tj-actions/changed-files` em workflows de CI (adote `git diff` 3-pontos local em Python via `serving/integrador_pr_lib.py`).
- **Checklist de Novo Pacote Raiz Python**: Ao criar um novo pacote raiz Python no `aresta_db` (ex.: `geoespacial/`), inclua-o obrigatoriamente na mesma alteração nos `sparse-checkout` de todos os workflows aplicáveis, no manifesto Flatpak (`editor/flatpak/com.arestaclimb.Editor.yaml`) e em `editor/build.py`.
- **Orquestração Única de Migrações do Acervo**: Toda execução de migração em `database/` DEVE ocorrer exclusivamente via `scripts/migrador.py` (`aplicar_migracoes`), sendo proibido invocar `migracoes/000N_*.py` diretamente (que não atualiza `ultima_migracao` em `croqui.yaml`).
- **Licenciamento de Fontes de Satélite**: É estritamente proibido integrar endpoints internos do Apple MapKit (`sat-cdn.apple-mapkit.com`) ou URLs/chaves hardcoded do Google Satélite neste repositório aberto `MPL-2.0` (risco à conta Apple Developer do ecossistema e ToS do Google); fontes proprietárias só podem existir via campo local de URL customizada configurada pelo próprio usuário.
- **Autenticação Sem Credenciais em URL**: É proibido trafegar JWTs ou credenciais em query strings de URLs ou conexões WebSocket (utilize cabeçalho `Authorization` ou ticket efêmero de uso único) e registrar query strings sensíveis em logs, exigindo validação server-side da sessão em endpoints autenticados.

---
> **Nota para Agentes Autônomos**: Vocês estão estritamente obrigados a considerar este documento como diretriz de mais alta prioridade ao planejar arquitetura, sugerir refatorações, ou implementar novas rotinas (incluindo o uso do OpenSpec).
