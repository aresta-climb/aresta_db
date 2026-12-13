# Spec Delta

## ADDED Requirements

### Requirement: Alinhamento Visual dos Badges de Score aos Limiares Canônicos de Curadoria
O `CardBetaCuradoria` na aba **Betas** MUST classificar visualmente a cor do badge `Confiança: <score>%` utilizando as mesmas constantes canônicas da triagem automática (`LIMIAR_APROVACAO_AUTO_BETA = 80` e `LIMIAR_REJEICAO_AUTO_BETA = 30`): verde (`LabelScoreAlto`) para `score >= 80`, amarelo (`LabelScoreMedio`) para `30 <= score < 80` e vermelho (`LabelScoreBaixo`) para `score < 30`.

#### Scenario: Renderização dos badges verde, amarelo e vermelho nas fronteiras 80 e 30
- **WHEN** `CardBetaCuradoria` renderiza candidatos com `llm_confidence_score` igual a `80`, `79`, `30` e `29`
- **THEN** o badge MUST aplicar `LabelScoreAlto` (verde) para `80`, `LabelScoreMedio` (amarelo) para `79` e `30`, e `LabelScoreBaixo` (vermelho) para `29`
