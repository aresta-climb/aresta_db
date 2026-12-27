## ADDED Requirements

### Requirement: Funil Centralizado e Guarda AST para Diálogos Modais do Sistema Qt
O sistema SHALL centralizar todas as chamadas de produção a diálogos modais nativos do sistema operacional (`QFileDialog`, `QColorDialog`, `QInputDialog` e `QDesktopServices.openUrl`) em `editor/views/dialogos_sistema.py` (integrado a `editor/views/dialogos_mensagem.py` para `QMessageBox`), expondo um provedor substituível (`ProvedorDialogosSistema`) com implementação test-only determinística (`editor/views/dialogos_sistema_fake.py` + `editor/views/dialogos_sistema_fake_test.py`). A suíte de arquitetura (`editor/arquitetura_mvc_test.py`) MUST bloquear estaticamente via AST qualquer referência direta a `QFileDialog`, `QColorDialog`, `QInputDialog` ou `QDesktopServices` em módulos de produção de `editor/` fora de `dialogos_sistema.py` (exceto harnesses explícitos de rede/loja documentados).

#### Scenario: Chamada direta a QFileDialog em módulo de produção do Editor
- **WHEN** um módulo de produção em `editor/` fora de `dialogos_sistema.py` referenciar `QFileDialog`, `QColorDialog`, `QInputDialog` ou `QDesktopServices` diretamente
- **THEN** o teste de arquitetura AST em `editor/arquitetura_mvc_test.py` SHALL falhar indicando o arquivo, a linha e orientando o uso de `editor.views.dialogos_sistema`

#### Scenario: Testes de interface exercitam fluxos com diálogos modais sem patch nem monkeypatch
- **WHEN** um teste de interface instala `ProvedorDialogosSistemaFake` via gerenciador de contexto e enfileira seleções de arquivo, cor, entrada ou confirmações
- **THEN** a view ou controller real SHALL executar todo o fluxo sem abrir janelas nativas bloqueantes e registrar cada interação (avisos, erros, URLs abertas e diálogos acionados) de forma determinística
