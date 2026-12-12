# Spec Delta

## MODIFIED Requirements

### Requirement: Critérios da Etapa 1 (Essenciais para Publicação)
A Etapa 1 (`1000` pts cada) SHALL avaliar em `Croqui`: (1) identidade/capa (`nome`, `resumo`, `cidade`, `estado`, `caminho_thumbnail`), (2) `localizacao` e `url_google_maps`, (3) `malha_estrada` (`1000` pts atualizada, `700` pts sincronizada em versão anterior, `0` pts ausente), (4) chegada/acesso em `botoes`, (5) Mapa Geral ($\ge 90\%$ setores/grupos), (6) $\ge 90\%$ setores com mapa, (7) $\ge 90\%$ escaladas em mapas e (8) $\ge 90\%$ escaladas com grau (incluindo `PROJETO`).

#### Scenario: Grau Projeto contabilizado como grau válido
- **WHEN** uma via ou boulder está classificado com dificuldade `PROJETO`
- **THEN** o avaliador SHALL contabilizar essa escalada como possuindo grau de dificuldade válido na tarefa da Etapa 1.

#### Scenario: Croqui sem picos ou sem escaladas cadastradas
- **WHEN** um croqui ainda não possui pelo menos 1 setor com pelo menos 1 escalada em `Croqui.setores_ou_grupos`
- **THEN** as tarefas dependentes de setores e escaladas da Etapa 1 SHALL retornar `0` pontos e constar como pendentes.

#### Scenario: Mapa de pontos de estrada em versão anterior concede 700 pontos e permanece pendente
- **WHEN** um croqui possui `malha_estrada` sincronizada com `Croqui.localizacao` e com `duracao_minutos`, mas com versão inferior à `VERSAO_ATUAL_MALHA_ESTRADA`
- **THEN** a tarefa de malha rodoviária da Etapa 1 SHALL conceder `700` de `1000` pontos (`ganho_potencial = 300`), constar com `concluida = false` e disponibilizar a ação `"Atualizar mapa de pontos"` direcionada para `campo:malha_estrada` na raiz do croqui.

#### Scenario: Posição da tarefa de mapa de pontos de estrada logo após localização dos picos
- **WHEN** o diagnóstico da Etapa 1 é gerado para o Painel de Qualidade e exportado para o relatório de saúde (`STATUS_CROQUIS.md`)
- **THEN** a tarefa de malha de estrada SHALL figurar na 3ª posição (`1.3 Malha Estrada`), imediatamente após localização (`1.2 Localização e Maps`), mantendo as colunas subsequentes numeradas sequencialmente de `1.4` a `1.8`.

### Requirement: Critérios da Etapa 2 e Etapa 3
A Etapa 2 (`100` pts cada) SHALL avaliar estacionamentos e destinos ($\ge 90\%$) em `Croqui.mapa_navegacao`, malha de trilhas conectada sem setores ilhados nem conflitos abertos, extensão/proteções ($\ge 90\%$), traçados vetoriais, destaques, descrições ($\ge 50\%$), capas ($\ge 90\%$) e betas sem pendências em `curadoria_betas`. A Etapa 3 (`10` pts cada) SHALL avaliar créditos, abertura, parede, família/celular, associação/Pix na raiz de `Croqui` e revisão.

#### Scenario: Avaliação completa das Etapas 2 e 3
- **WHEN** um croqui preenche gradualmente o grafo de navegação em `Croqui.mapa_navegacao` (estacionamentos, destinos de setores conectados e trilhas sem conflitos), fichas técnicas de vias, vídeos de beta sem pendências de curadoria, créditos, associação/Pix e conquistadores
- **THEN** cada critério das Etapas 2 e 3 SHALL somar até `100` e `10` pontos respectivamente à `nota_qualidade` total.

#### Scenario: Detecção de conflitos de waypoints ou setores desconectados na Etapa 2
- **WHEN** `Croqui.mapa_navegacao` possui waypoints com conflito de texto aberto ou setores com destino desconectado de qualquer `Estacionamento`
- **THEN** a tarefa de trilhas e conectividade de navegação da Etapa 2 (`100` pontos) SHALL constar como pendente e exibir ação rápida direcionada para `"page:navegacao"`.

#### Scenario: Detecção de betas pendentes em curadoria_betas na Etapa 2
- **WHEN** um croqui possui vídeos de beta aprovados nas escaladas, mas ainda possui candidatos em `betas_nao_scorados` ou `betas_nao_revisados` dentro de `curadoria_betas`
- **THEN** a tarefa `"Vídeos de beta e curadoria em dia"` na Etapa 2 (`100` pontos) SHALL constar como não concluída (`0` pontos) e exibir a ação rápida `"Revisar betas pendentes"` apontando para `"page:betas"`.
