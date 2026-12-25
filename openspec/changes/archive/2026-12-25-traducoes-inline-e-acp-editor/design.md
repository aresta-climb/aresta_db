# Design

## Context

Veja `proposal.md` para motivação e escopo. Esta mudança combina o fluxo já consolidado de traduções offline-first (`PEA-0023`) com o padrão de integração ACP/MCP já adotado na aba Betas (`PEA-0027`, `PaginaBetas` + `PainelCuradoria`), sem introduzir nenhum contrato novo em `aresta_api`.

## Goals / Non-Goals

**Goals:**
- Permitir inspecionar rapidamente as traduções de qualquer campo traduzível direto no `WidgetEditorDados` via pílula + popover clicável (`O(8)` em memória, `< 1 ms`, zero I/O).
- Permitir saltar direto de um idioma no popover (ou do card do Painel de Qualidade) para o idioma e campo exatos na aba Traduções (`page:traducoes/<idioma>/<uid>/<campo>`).
- Disponibilizar fluxo em 1 clique tanto via **ACP embutido** (`✨ Traduzir pendentes com IA`, sempre cobrindo todos os idiomas pendentes) quanto via **MCP externo** (`🔌 Conectar Agente (MCP)...` e `📋 Copiar Prompt MCP`), apoiado pela skill empacotada `traduzir_croqui` e pelo filtro `uid`/`campo` em `aresta_listar_traducoes_pendentes`.

**Non-Goals:**
- Não adicionar botão de tradução/dados automáticos na `toolbar_superior` (mantendo a barra superior enxuta).
- Não editar traduções diretamente dentro do popover (edição humana continua centralizada na aba Traduções com Undo/Redo, RTL e preview Markdown).

## Decisions

### 1. Biblioteca pura de resolução inline (`traducoes_croqui.py`)
- **Decisão**: Criar `resolver_chave_traducao_campo(croqui_msg, msg, nome_campo, *, msg_pai=None, caminho_extra="") -> ChaveCampoTraduzivel | None` e `diagnosticar_campo_todos_idiomas(idioma_original, uid, campo, texto_original, traducoes_em_memoria) -> DiagnosticoCampoInline` em `editor/core/traducoes_croqui.py`, além das funções puras de geração de prompt `gerar_prompt_mcp_traducao_croqui` e `gerar_prompt_mcp_traducao_campo`.
- **Por quê**: Mantém 100% da regra de negócios e do mapeamento da matriz canônica de 10 entidades fora da View (Princípio II), testável sem Qt, garantindo que os nomes de chave (`paginas.regras.conteudo`, `Escalada` oneofs usando `msg_pai.uid`, etc.) fiquem sempre 100% sincronizados com `extrair_campos_traduziveis_croqui`.

### 2. Componente isolado `BotaoTraducoesInline` + `PopoverTraducoesInline`
- **Decisão**: Criar `editor/views/componentes/botao_traducoes_inline.py` (com `botao_traducoes_inline_test.py` espelhado 1:1):
  - `BotaoTraducoesInline(QToolButton)`: renderizado no `header_layout` do `CardCampo` em `WidgetEditorDados` apenas quando `resolver_chave_traducao_campo` reconhecer o campo. Fica oculto quando o texto original está vazio; quando preenchido, exibe `🌐 atualizados/total` (verde se `100%`, âmbar com `· N desat.` se houver desatualizadas, neutro se `0`). Atualiza-se em `O(8)` ao receber `model.traducoes_alteradas` ou `model.dado_alterado` (somente para o campo vinculado), desconectando sinais ordenadamente no `destroyed` / teardown.
  - `PopoverTraducoesInline(QFrame)` com `Qt.WindowType.Popup`: exibe lista rolável com os 8 idiomas-alvo (`SIGLA · Autônimo`, badge de status, trecho da tradução com `Qt.LayoutDirection.RightToLeft` em `ar`), clique em qualquer linha emite foco `page:traducoes/<idioma>/<uid>/<campo>`, e rodapé com `"Abrir na aba Traduções"` + `"✨ Traduzir este campo com IA"` (quando `habilitar_acp=True`) + `"📋 Copiar Prompt MCP"`.
- **Por quê**: `QToolTip` nativo some sozinho, não permite rolagem de textos Markdown longos nem ações clicáveis. Um popup leve construído sob demanda ao clicar tem custo zero de criação durante a navegação normal da árvore (`< 8 ms`).

### 3. Navegação `page:traducoes/<idioma>/<uid>/<campo>` e Link no Painel de Qualidade
- **Decisão**:
  - Em `WidgetEditorTraducoes.aplicar_contexto(uri)`: interpretar até 4 segmentos (`page:traducoes[/<idioma>[/<uid>[/<campo>]]]`). Selecionar o idioma; se `uid` e `campo` forem informados, localizar o item na lista (limpando filtro/busca caso oculto) e focar o editor de tradução.
  - Em `avaliador_nota_qualidade.py`: quando `etapa2_traducoes_croqui` estiver pendente (`not conc_trad`), apontar a ação rápida `"Abrir traduções"` para `f"page:traducoes/{primeiro_idioma_pendente}"` (primeiro idioma na ordem canônica com `faltando > 0` ou `desatualizada > 0`, fallback `"page:traducoes"`), e adicionar `skills_recomendadas=("traduzir_croqui",)` na especificação da tarefa.

### 4. Banner ACP/MCP na aba Traduções e Skill `traduzir_croqui`
- **Decisão**:
  - Criar `.agents/skills/traduzir_croqui/SKILL.md` e incluí-la em `SKILLS_DOMINIO_CROQUI` (`editor/mcp/skills_dominio.py` -> 8 skills) e em `editor/flatpak/com.arestaclimb.Editor.yaml`.
  - Em `editor/mcp/ferramentas_traducao.py`: adicionar parâmetros opcionais `uid` e `campo` em `aresta_listar_traducoes_pendentes` (filtrando antes do `limite`).
  - Em `PaginaTraducoes` (`area_principal.py`): aceitar `habilitar_acp: bool = False`, passando `ao_solicitar_traducao_ia` (`janela.abrir_e_enviar_prompt_agente_ia` quando `habilitar_acp=True`) e `ao_solicitar_conexao_mcp` (`janela._exibir_conexao_mcp`) para `WidgetEditorTraducoes`.
  - Em `WidgetEditorTraducoes`: exibir banner discreto `banner_ia_traducoes` quando houver pendências em qualquer um dos 8 idiomas-alvo (`total_pendentes > 0`), contendo:
    - `btn_traduzir_ia` (`"✨ Traduzir pendentes com IA"`, visível quando `habilitar_acp=True`) -> sempre despacha prompt cobrindo **todos os idiomas pendentes**;
    - `btn_conectar_mcp` (`"🔌 Conectar Agente (MCP)..."`, visível quando `not habilitar_acp`);
    - `btn_copiar_prompt_mcp` (`"📋 Copiar Prompt MCP"`, sempre visível, copiando o prompt completo para o clipboard com confirmação visual de 2s).

```mermaid
flowchart TD
    PQ["Painel de Qualidade\n'Abrir traduções' -> page:traducoes/<idioma_pendente>"] --> Trad["WidgetEditorTraducoes\nBanner ACP/MCP + aplicar_contexto 4 segmentos"]
    Dados["WidgetEditorDados\nCardCampo -> BotaoTraducoesInline (O(8))"] -->|"Clique"| Pop["PopoverTraducoesInline\n8 idiomas + RTL ar + abrir campo + IA/MCP"]
    Pop -->|"page:traducoes/<loc>/<uid>/<campo>"| Trad
    Pop -->|"Prompt campo (uid, campo)"| ACP["PainelAgenteIa (ACP) / Clipboard MCP"]
    Trad -->|"Prompt croqui (todos idiomas)"| ACP
    ACP -->|"aresta_ler_skill('traduzir_croqui')\naresta_listar_traducoes_pendentes(uid?, campo?)\naresta_salvar_traducoes_croqui"| Model["CroquiModel + QUndoStack"]
```

## Matriz de Integração Transversal

| Ponto de Integração | Como esta mudança se integra | Verificação planejada |
|---|---|---|
| **Criação do zero** (`criar_novo_croqui`) | Croqui novo nasce com `idioma_original: pt-BR`; ao preencher `resumo`, a pílula inline `🌐 0/8` aparece imediatamente sem recarregar o formulário. | `widget_editor_dados_test.py` e jornada E2E em `area_principal_test.py`. |
| **Carregamento** (`carregador_croqui.py`) | Sidecars hidratados em RAM alimentam imediatamente tanto a pílula inline quanto o link do Painel de Qualidade para o 1º idioma pendente. | `avaliador_nota_qualidade_test.py` e `area_principal_test.py`. |
| **Edição** (`WidgetEditorDados`, `WidgetEditorTraducoes`, MCP) | Editar texto original marca desatualizadas em `O(8)` na pílula inline; editar/aprovar na aba Traduções ou via MCP atualiza a pílula via sinal `traducoes_alteradas`. | `botao_traducoes_inline_test.py`, `widget_editor_dados_test.py`, `widget_editor_traducoes_test.py`. |
| **Exclusão / Renomeação** (`CmdRemoverRepeated`, `CmdAlterarCampo`) | Remoção de entidade ou troca de `idioma_original` emite `traducoes_alteradas` e atualiza pílula/banner reativamente. | `botao_traducoes_inline_test.py` e `widget_editor_traducoes_test.py`. |
| **Persistência em background** (`TarefaSalvamento`, `aresta_salvar`) | Zero I/O na UI thread; popover e banner operam 100% sobre o buffer em memória do `CroquiModel`. | `widget_editor_traducoes_test.py` e `smoke_test_pacote_test.py`. |
| **Recompilação experimental** (`GerenciadorCroquiExperimental.compilar_croqui`) | Inalterada; skill empacotada validada também por `build_test.py`. | `editor/build_test.py` e `smoke_test_pacote_test.py`. |
| **Descarte (`Discard`)** | Nenhuma escrita em disco; popups e timers de confirmação de cópia são encerrados ordenadamente. | `widget_editor_traducoes_test.py` e `botao_traducoes_inline_test.py`. |
| **Recuperação de diário** (`GerenciadorDiario`) | Comandos disparados pelo agente via `aresta_salvar_traducoes_croqui` continuam usando `ComandoSalvarLoteTraducoes` serializável. | `ferramentas_traducao_test.py`. |
| **Teardown / Encerramento** | `BotaoTraducoesInline` fecha eventual popover aberto e desconecta sinais do `CroquiModel` ao destruir o card/formulário; `WidgetEditorTraducoes.encerrar_recursos()` para o timer do botão de cópia MCP (prevenindo `SIGSEGV` em `offscreen`). | `botao_traducoes_inline_test.py`, `widget_editor_traducoes_test.py` e `area_principal_test.py`. |
| **UX / Atalhos globais** | `page:traducoes/<idioma>/<uid>/<campo>` preserva consolidação de debounce pendente antes de trocar de item/idioma; popover fecha com `Esc` ou clique externo. | `widget_editor_traducoes_test.py` e `botao_traducoes_inline_test.py`. |
| **Robô Caótico** (`editor/caos/`) | Nova sub-operação `"copiar_prompt_mcp"` em `interagir_editor_traducoes` + abertura/fechamento seguro do popover inline sem travar o loop Qt (sem vazar janela popup). | `motor_robo_caotico_test.py`. |
| **Smoke Test pós-build** (`smoke_test_pacote.py`) | Valida `aresta_ler_skill({"nome_skill": "traduzir_croqui"})` (confirmando empacotamento real da 8ª skill) e filtro `uid`/`campo` em `aresta_listar_traducoes_pendentes` no binário real. | `smoke_test_pacote_test.py`. |

## Risks / Trade-offs

- **Risco: Popover aberto ficar pendente ou provocar `SIGSEGV` no Linux `offscreen` quando o formulário for reconstruído** → Mitigação: criar `PopoverTraducoesInline` com `parent=self`, fechar explicitamente ao trocar de nó/destruir `BotaoTraducoesInline`, e usar `deleteLater()` + desconexão explícita de sinais do `CroquiModel` no `destroyed` / método `encerrar_recursos`.
- **Risco: Recalcular traduções inline em croqui grande travar a aba Dados (`> 8 ms`)** → Mitigação: `BotaoTraducoesInline` nunca chama `extrair_campos_traduziveis_croqui` nem `diagnosticar_traducoes_croqui` no croqui inteiro — usa exclusivamente `diagnosticar_campo_todos_idiomas` (`O(8)` sobre a string única daquele campo).
- **Risco: Drift entre `SKILLS_DOMINIO_CROQUI` e manifesto Flatpak / testes** → Mitigação: atualizar `skills_dominio.py`, `com.arestaclimb.Editor.yaml`, `build.py`, `skills_dominio_test.py`, `ferramentas_conhecimento_test.py`, `registro_ferramentas_test.py` e verificar `aresta_ler_skill("traduzir_croqui")` no Smoke Test pós-build.
