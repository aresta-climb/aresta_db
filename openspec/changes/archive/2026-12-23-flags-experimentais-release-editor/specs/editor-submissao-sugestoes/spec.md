## MODIFIED Requirements

### Requirement: Sugestão Sob Demanda de Título e Descrição da PR via Sessão ACP Descartável
Quando a integração ACP estiver habilitada (`acp=True`), o `PublishDialog` MUST oferecer o botão sob demanda **"✨ Gerar com IA"** que solicita a uma sessão ACP descartável e independente em segundo plano (sem interferir na conversa principal do `PainelAgenteIa`) a geração de sugestões de título e descrição da proposta de mudança a partir do resumo dos arquivos modificados, diff textual compacto e histórico recente de comandos, mantendo os campos editáveis e o diálogo 100% funcional sem IA; quando `acp=False` (padrão), o botão **"✨ Gerar com IA"** MUST permanecer oculto e nenhuma fábrica ACP é criada pelo `PublishController`.

#### Scenario: Geração sob demanda preenche título e descrição sem gastar cota automaticamente
- **WHEN** o usuário abre o `PublishDialog` com `acp=True` e agente ACP disponível
- **THEN** nenhuma chamada de IA é disparada automaticamente na abertura
- **AND** quando o usuário clica em **"✨ Gerar com IA"**, o cálculo do diff textual truncado (excluindo binários e caches extensos) e a sessão ACP descartável rodam integralmente em segundo plano (`< 8 ms` na thread principal Qt) e preenchem `edit_titulo` e `edit_descricao` para revisão humana antes do envio

#### Scenario: Fechamento do diálogo cancela geração pendente sem erro em widgets destruídos
- **WHEN** o usuário fecha, cancela ou aceita o `PublishDialog` enquanto a geração por IA está em andamento
- **THEN** o diálogo cancela cooperativamente a sessão ACP descartável e desconecta seus sinais antes de destruir os widgets, evitando qualquer erro de callback tardio

#### Scenario: Falha ou ausência de agente mantém envio manual intacto
- **WHEN** o usuário clica em **"✨ Gerar com IA"** (com `acp=True`) sem agente ACP conectado ou a sessão descartável falha/expira
- **THEN** o diálogo exibe feedback explícito do motivo (e orienta a conectar o agente ou tentar novamente), mantendo `edit_titulo`, `edit_descricao` e o botão **"Enviar Proposta de Mudança"** totalmente utilizáveis manualmente

#### Scenario: Botão Gerar com IA oculto quando ACP está desabilitado
- **WHEN** o `PublishDialog` é aberto com `acp=False`
- **THEN** o botão **"✨ Gerar com IA"** e o rótulo de status de IA MUST permanecer ocultos, exibindo diretamente o formulário de título, descrição e envio da proposta de mudança
