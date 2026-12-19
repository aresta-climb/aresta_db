# Editor Aresta

O módulo `editor` implementa a interface gráfica principal do Editor Aresta.
Para garantir estabilidade, testabilidade e separação de responsabilidades (evitando loops infinitos e bugs de estado na UI), adotamos uma arquitetura MVC (Model-View-Controller) rigorosa orientada a comandos de histórico.

## Estrutura de Diretórios
- **`models/`**: O estado real da aplicação. Encapsula o Protobuf e expõe sinais e métodos públicos apenas para leitura. Métodos que mutam o Model são protegidos (`_set_*`) e exclusivos da camada `commands/`.
- **`core/`**: Bibliotecas de domínio e infraestrutura desacopladas da UI, incluindo o motor determinístico de avaliação da `nota_qualidade` e diagnóstico de tarefas (`avaliador_nota_qualidade.py`), o funil de observabilidade/telemetria Sentry (`telemetria.py`, `classificador_erros.py`, `captura_qt.py`) e a análise de referências de imagens (`imagens_croqui.py`).
- **`views/`**: Componentes da interface visual. São "Views burras". Não mutam o Model. Apenas leem do Model para se renderizar e disparam intenções para os Controllers ao sofrer interação do usuário. Diálogos de erro, aviso, informação e confirmação passam obrigatoriamente pelo funil central [`views/dialogos_mensagem.py`](views/dialogos_mensagem.py).
- **`controllers/`**: Orquestradores. Recebem intenções das Views, instanciam `QUndoCommand`s e os enviam para o Gerenciador de Histórico.
- **`commands/`**: Único lugar permitido a alterar o estado do Model e do Protobuf através dos métodos `_set_*`. Garantem que cada mudança é rastreável e passível de Undo/Redo — incluindo a remoção reversível de imagens órfãs via *tombstones* (`_imagens_removidas`) no `CroquiModel`.
- **`caos/`**: Robô Caótico do Editor Aresta (`MotorRoboCaoticoQt`, oráculos de C++/logs/simetria de `Undo`/`Redo`/diário transacional, shrinking `ddmin` e reprodução de receitas `.json`). Consulte [`caos/README.md`](caos/README.md) para instruções de execução (`uv run editor/caos/executar_campanha_cli.py`).
- **`legacy_views/`**: Componentes de interface que ainda não foram migrados para o padrão MVC. Não devem ser tomados como exemplo para novos desenvolvimentos.

## Observabilidade e Guardas Arquiteturais

- **Observabilidade universal no Sentry**: erros internos do editor (`ERROR`+) geram *Issues* com anexo automático de `diario_pendente.bin`/`diario_salvo.bin` sem bloquear a thread de UI; falhas externas/ambientais (rede/offline, DNS, timeout, HTTP `408`/`429`/`502`/`503`/`504`, arquivo externo inválido) geram apenas métrica `editor.falha_externa` e *breadcrumb* `WARNING`.
- **Guardas AST em [`arquitetura_mvc_test.py`](arquitetura_mvc_test.py)**: impedem o uso direto de `QMessageBox` fora de `editor/views/dialogos_mensagem.py`, blocos `except` amplos silenciosos sem observabilidade e `print(...)` fora de CLIs.

## Arquitetura de Fluxo de Dados (MVC)

O diagrama abaixo ilustra como os componentes do editor interagem em um fluxo de dados unidirecional:

```mermaid
flowchart TD
    %% Componentes
    View["Views\n(Interface UI)"]
    Controller["Controllers\n(Lógica de Ação)"]
    UndoStack{"QUndoStack\n(Gerenciador de Histórico)"}
    Command["Commands\n(Comandos)"]
    Model["Models\n(Estado Seguro)"]
    Protobuf[("Protobuf\n(Dados Brutos)")]

    %% Fluxo
    View -- "1. Intenção do Usuário\n(ex: editar texto)" --> Controller
    Controller -- "2. Instancia e Empilha" --> UndoStack
    UndoStack -- "3. Executa / Desfaz" --> Command
    Command -- "4. Mutação de Estado\n(chama métodos privados _set_*)" --> Model
    Model -- "5. Lê / Modifica" --> Protobuf
    Model -- "6. Emite Sinais QT\n(ex: dataChanged)" --> View
    View -- "7. Lê Estado Atualizado" --> Model

    %% Estilos
    classDef view fill:#d4e157,stroke:#333,stroke-width:2px,color:#000;
    classDef controller fill:#4fc3f7,stroke:#333,stroke-width:2px,color:#000;
    classDef model fill:#ffb74d,stroke:#333,stroke-width:2px,color:#000;
    classDef command fill:#ce93d8,stroke:#333,stroke-width:2px,color:#000;
    
    class View view;
    class Controller controller;
    class Model,Protobuf model;
    class Command,UndoStack command;
```
