# Editor Aresta

O módulo `editor` implementa a interface gráfica principal do Editor Aresta.
Para garantir estabilidade, testabilidade e separação de responsabilidades (evitando loops infinitos e bugs de estado na UI), adotamos uma arquitetura MVC (Model-View-Controller) rigorosa orientada a comandos de histórico.

## Estrutura de Diretórios
- **`models/`**: O estado real da aplicação. Encapsula o Protobuf e expõe sinais e métodos públicos apenas para leitura. Métodos que mutam o Model são protegidos (`_set_*`) e exclusivos da camada `commands/`.
- **`core/`**: Bibliotecas de domínio e infraestrutura desacopladas da UI, incluindo o motor determinístico de avaliação da `nota_qualidade` e diagnóstico de tarefas (`avaliador_nota_qualidade.py`), o catálogo de flags experimentais de linha de comando (`flags_experimentais.py`), o funil de observabilidade/telemetria Sentry (`telemetria.py`, `classificador_erros.py`, `captura_qt.py`) e a análise de referências de imagens (`imagens_croqui.py`).

## Flags Experimentais de Linha de Comando (`core/flags_experimentais.py`)

Recursos ainda em estabilização (integração nativa **ACP** e aba **Navegação**) permanecem **desabilitados por padrão (`False`)** na interface gráfica e no servidor MCP, garantindo releases estáveis sem expor fluxos incompletos (enquanto a aba **Traduções**, `Croqui.idioma_original`, `malha_estrada` / *"Mapa de Pontos"* e os scripts de deploy permanecem sempre ativos por padrão). Para ativar os recursos experimentais em desenvolvimento ou testes, passe as flags via CLI (compatível com modo GUI, local e `--headless`):

- `--habilitar-acp`: ativa o painel integrado de Agente IA (ACP), o botão `"✨ Criar croqui com IA / a partir de PDF"`, `"✨ Avaliar Betas com IA"` e `"✨ Gerar com IA"` no diálogo de PR. Sem esta flag, o botão de IA na barra superior abre diretamente o diálogo de conexão MCP.
- `--habilitar-navegacao`: exibe a aba **Navegação**, o campo `Croqui.mapa_navegacao`, as tarefas de navegação no Painel de Qualidade e as ferramentas/campos MCP de navegação.
- `--habilitar-experimentais`: atalho que ativa simultaneamente ACP e Navegação.
- **`views/`**: Componentes da interface visual. São "Views burras". Não mutam o Model. Apenas leem do Model para se renderizar e disparam intenções para os Controllers ao sofrer interação do usuário. Diálogos de erro, aviso, informação e confirmação passam obrigatoriamente pelo funil central [`views/dialogos_mensagem.py`](views/dialogos_mensagem.py).
- **`controllers/`**: Orquestradores. Recebem intenções das Views, instanciam `QUndoCommand`s e os enviam para o Gerenciador de Histórico.
- **`commands/`**: Único lugar permitido a alterar o estado do Model e do Protobuf através dos métodos `_set_*`. Garantem que cada mudança é rastreável e passível de Undo/Redo — incluindo a remoção reversível de imagens órfãs via *tombstones* (`_imagens_removidas`) e a poda reversível de traduções órfãs em memória (`_traducoes_em_memoria`) no `CroquiModel`.
- **`caos/`**: Robô Caótico do Editor Aresta (`MotorRoboCaoticoQt`, oráculos de C++/logs/simetria de `Undo`/`Redo`/diário transacional, shrinking `ddmin` e reprodução de receitas `.json`). Consulte [`caos/README.md`](caos/README.md) para instruções de execução (`uv run editor/caos/executar_campanha_cli.py`).
- **`legacy_views/`**: Componentes de interface que ainda não foram migrados para o padrão MVC. Não devem ser tomados como exemplo para novos desenvolvimentos.

## Observabilidade e Guardas Arquiteturais

- **Observabilidade universal no Sentry**: erros internos do editor (`ERROR`+) geram *Issues* com anexo automático de `diario_pendente.bin`/`diario_salvo.bin` sem bloquear a thread de UI; falhas externas/ambientais (rede/offline, DNS, timeout, HTTP `408`/`429`/`502`/`503`/`504`, arquivo externo inválido) geram apenas métrica `editor.falha_externa` e *breadcrumb* `WARNING`.
- **Portão bloqueante de carência de exclusão (`PEA-0036`)**: na inicialização (`TarefaInicializacao`) e no login interativo (`TelaDeAbertura`), o Editor consulta `exclusao_agendada_em` e `idioma_preferido` em `public.perfis` fora da thread de UI (`QThread`) de forma *fail-closed* (somente erros de rede offline preservam o cache criptografado em `SessaoUsuario`). Contas em carência de 7 dias ficam bloqueadas em `DialogoContaExclusaoAgendada` antes de `--local-croqui`, `TelaDeCarregamento`, `JanelaPrincipal` e `abrir_croqui_via_mcp`, permitindo cancelar o agendamento (`cancelar_exclusao_minha_conta`) ou sair da conta preservando integralmente os croquis modificados locais em `storage`. Contas ativas sem idioma salvo sincronizam `idioma_preferido = "pt"` via `ROTA_UPSERT_PERFIL`.
- **Bloqueio granular do Editor (`app_metadata.editor_bloqueado`)**: `ClienteAuthSupabase`, `TarefaInicializacao` e `TelaDeAbertura` recusam sessões cujo `app_metadata.editor_bloqueado` seja `True` (ou banimento `user_banned`), revogando tokens recém-emitidos em *best-effort*, limpando `.sessao_auth.enc` e exibindo aviso `"Acesso Restrito ao Editor"` sem abrir *Issues* no Sentry (permitindo manter a conta desbanida para uso normal no `aresta_app`).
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
