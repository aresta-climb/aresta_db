# Spec Delta

## MODIFIED Requirements

### Requirement: Invalidação de Diários após Execução de Migrações
O gerenciador de diário SHALL persistir a `ultima_migracao` do croqui nos registros de `diario_salvo.bin` e `diario_pendente.bin`. Sempre que uma migração pendente executar na abertura, ou sempre que um diário não vazio tiver `ultima_migracao` ausente ou divergente de `croqui.yaml`, o sistema SHALL limpar integralmente ambos os diários e seus caches em memória antes de inicializar a pilha Undo/Redo.

#### Scenario: Limpeza automática de diários quando migração altera o croqui na abertura
- **WHEN** o usuário abre um croqui experimental que possui `diario_salvo.bin` ou `diario_pendente.bin` de sessões anteriores e `aplicar_migracoes` executa uma ou mais migrações pendentes
- **THEN** ambos os arquivos de diário são limpos/truncados antes do carregamento do histórico, nenhum diálogo de recuperação obsoleto é exibido e a pilha `QUndoStack` inicia limpa e sincronizada com a nova `ultima_migracao`

#### Scenario: Descarte automático de diário com versão de migração divergente após sincronização externa
- **WHEN** o usuário abre um croqui cujo `croqui.yaml` já está em `ultima_migracao = 7` (`aplicar_migracoes` retorna `False`), mas `diario_salvo.bin` ou `diario_pendente.bin` remanescentes na pasta foram gravados em `ultima_migracao = 6` (ou não possuem carimbo de versão)
- **THEN** o sistema detecta a divergência de versão, descarta integralmente ambos os diários sem tentar reaplicar comandos com caminhos antigos e inicia a sessão com `QUndoStack` limpa

#### Scenario: Preservação de diários quando nenhuma migração é executada
- **WHEN** o usuário abre um croqui experimental já atualizado (`aplicar_migracoes` retorna `False`) e o carimbo `ultima_migracao` dos diários coincide com `croqui.ultima_migracao`
- **THEN** `diario_salvo.bin` e `diario_pendente.bin` são preservados e processados normalmente na abertura
