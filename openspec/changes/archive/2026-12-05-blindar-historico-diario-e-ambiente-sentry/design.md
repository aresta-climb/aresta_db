# Design

## Context

Conforme detalhado em `proposal.md`, o Editor Aresta opera com dois modos de diário transacional:
1. **Modo completo (`ExperimentalWorkspace`, `apenas_pendente=False`)**: consolida comandos salvos em `diario_salvo.bin` e grava em `diario_pendente.bin` o marcador `{"__controle_diario__": "recuo_salvo", "passos": N}` quando o usuário desfaz comandos já salvos. Na reabertura, `carregar_diario_salvo()` reconstrói a pilha salva e `restaurar_do_diario()` executa `N` chamadas `undo()` antes de aplicar o novo ramo.
2. **Modo somente pendente (`LocalRepoWorkspace`, `apenas_pendente=True`)**: não persiste `diario_salvo.bin` entre sessões (pois o repositório Git local é a fonte da verdade e pode ser editado externamente). Contudo, `registrar_salvamento_concluido()` vinha gravando `_total_base_salva > 0` indistintamente, fazendo `_sincronizar_diario_pendente_imediato()` gravar `recuo_salvo` órfãos em `diario_pendente.bin` sem que `restaurar_do_diario()` tivesse comandos salvos na pilha para desfazer.

Paralelamente, `JanelaPrincipal.carregar_croqui()` só invocava `historico.limpar()` quando `workspace.obter_diario()` retornava uma instância de `GerenciadorDiario`, e `inicializar_telemetria()` omitia `environment` no `sentry_sdk.init()`.

## Goals / Non-Goals

**Goals:**
- Garantir que toda substituição de `CroquiModel` em `carregar_croqui()` ou `carregar_diario_salvo()` descarte 100% dos comandos da sessão anterior na `QUndoStack`.
- Permitir recuperação de crash exata após `salvar -> desfazer -> editar` também em `LocalRepoWorkspace` (`apenas_pendente=True`), sem criar `diario_salvo.bin` em disco e sem disparar falso diálogo de recuperação quando o estado voltar ao índice limpo.
- Classificar deterministicamente o `environment` enviado ao Sentry sem depender de configuração manual.

**Non-Goals:**
- Persistir `diario_salvo.bin` entre sessões normais no `LocalRepoWorkspace` (fora do escopo intencional do modo local, onde commits e edições externas no Git invalidariam um histórico eterno).
- Alterar regras de alerta na plataforma web do Sentry.

## Decisions

### 1. Registro auto-contido `desfazer_salvo` para recuos em `apenas_pendente=True`
Quando `self._diario.apenas_pendente` é `True`:
- Em `registrar_salvamento_concluido(undo_index)`, `GerenciadorHistorico` captura em memória a lista ordenada de dicionários serializados dos comandos `0..undo_index-1` (`_base_salva_efemera`) e limpa eventuais reversões anteriores já consolidadas (`_desfazer_salvos_restaurados`).
- Em `_sincronizar_diario_pendente_imediato()`, caso `recuos > 0` em modo `apenas_pendente=True`, em vez de emitir `{"__controle_diario__": "recuo_salvo", "passos": recuos}`, o histórico emite entradas `{"__controle_diario__": "desfazer_salvo", "comando": cmd_dict}` na ordem reversa exata dos comandos recuados (`reversed(_base_salva_efemera[base_efetiva:_total_base_salva])`), precedidas de eventuais `_desfazer_salvos_restaurados` herdados de uma recuperação na mesma sessão.
- Em `restaurar_do_diario()`, ao encontrar `{"__controle_diario__": "desfazer_salvo", "comando": cmd_dict}`, o comando é deserializado contra o `CroquiModel` recém-carregado, `cmd.undo()` é executado diretamente (revertendo no modelo a mutação salva em disco) e `cmd_dict` é retido em `_desfazer_salvos_restaurados` até o próximo salvamento ou `limpar()`.

```mermaid
flowchart TD
    S["Salvar em apenas_pendente=True (índice k)"] --> M["Captura _base_salva_efemera[0..k-1] em RAM"]
    M --> U["Usuário faz Undo até b < k (+ opcional CmdNovo)"]
    U --> D["diario_pendente.bin grava desfazer_salvo(k-1..b) + CmdNovo"]
    D --> R["Recuperação pós-crash: restaurar_do_diario()"]
    R --> A1["Executa cmd.undo() para cada desfazer_salvo"]
    A1 --> A2["Executa cmd.redo() e empilha cada CmdNovo"]
```

- **Alternativas consideradas**:
  - *Ignorar recuos abaixo do ponto salvo em `apenas_pendente=True` usando `cleanIndex()`*: descartado porque quando o usuário faz `undo` seguido de `push(CmdNovo)`, o `QUndoStack` invalida `cleanIndex()` para `-1`, o que faria a sincronização regravar comandos anteriores a `b` já salvos no disco e duplicar itens na recuperação.
  - *Gravar `diario_salvo.bin` também no `LocalRepoWorkspace`*: descartado porque edições externas em arquivos `.md`/`.yaml` via Git/IDE entre sessões tornariam o `diario_salvo.bin` obsoleto na abertura normal.

### 2. Limpeza incondicional de `self.historico` em `JanelaPrincipal.carregar_croqui()`
Adicionar ramo `else: self.historico.limpar()` quando `diario` não for `GerenciadorDiario`, assegurando que `CroquiController(self.croqui_model, self.historico)` nunca compartilhe a `QUndoStack` com comandos apontando para um `CroquiModel` antigo.

### 3. Função pura `resolver_ambiente_telemetria()` em `editor/core/telemetria.py`
Extrair a regra de resolução para uma função pura testável:
1. Override explícito (`ambiente` ou `os.environ.get("ARESTA_SENTRY_AMBIENTE")`), se não vazio;
2. `"robo_caotico"` quando `_sessao_robo_caotico_ativa` for verdadeiro;
3. `"production"` quando `getattr(sys, "frozen", False)` for verdadeiro;
4. `"development"` nos demais casos (execução local de código-fonte).

## Risks / Trade-offs

- **[Comando não serializável na pilha durante captura de `_base_salva_efemera`]** → Todos os comandos canônicos de `ComandoEditor` implementam `serializar()`; comandos sem `serializar` são ignorados de forma consistente com `GerenciadorDiario.substituir_comandos_pendentes`, ajustando `_total_base_salva` apenas aos comandos efetivamente capturados.
- **[Testes legados em `telemetria_test.py` usando `MagicMock`]** → Conforme o Princípio VII (Regra do Escoteiro) e Princípio V do `AGENTS.md`, os testes tocados de inicialização em `telemetria_test.py` serão exercitados sobre o `sentry_sdk` real isolado em memória (`before_send` / cliente real sem tráfego de rede), eliminando acoplamento a mocks nas verificações de `environment` e inicialização.
