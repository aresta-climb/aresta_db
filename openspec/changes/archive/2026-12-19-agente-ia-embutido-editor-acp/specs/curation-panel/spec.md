# Spec Delta

## ADDED Requirements

### Requirement: Disparo Direto de Avaliação de Betas no Painel do Agente Embutido
A seção `1. Betas Não Scorados` do `PainelCuradoriaBetas` MUST disponibilizar o botão **"✨ Avaliar Betas com IA"** quando houver candidatos pendentes, abrindo o `PainelAgenteIa` e enviando o prompt contextualizado da skill `avaliar_betas_croqui` (ou o convite de conexão se desconectado), preservando a curadoria manual e os atalhos MCP externos.

#### Scenario: Avaliação de betas despachada diretamente no chat embutido
- **WHEN** há candidatos em `betas_nao_scorados`, existe um agente ACP conectado e o usuário clica em **"✨ Avaliar Betas com IA"**
- **THEN** o Editor exibe o `PainelAgenteIa` (caso esteja oculto) e envia automaticamente o prompt gerado por `gerar_prompt_mcp_avaliacao_betas` para a sessão ativa do croqui, permitindo acompanhar a pontuação ao vivo

#### Scenario: Clique sem agente ACP conectado abre convite de conexão
- **WHEN** o usuário clica em **"✨ Avaliar Betas com IA"** sem agente ACP conectado
- **THEN** o Editor abre o `PainelAgenteIa` exibindo o estado de convite e guia de conexão sem travar a interface e preservando a revisão manual 1 a 1
