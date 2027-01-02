## ADDED Requirements

### Requirement: Delimitação Legal das Camadas Dinâmicas de Consenso e Picos Parceiros
A documentação legal (`LICENCAS_RESUMO.md` e `README.md`) MUST refletir o corte limpo das previsões individuais legadas (`previsao.*`), declarando que a camada `v2/consenso/*` (incluindo espelhos `sem_wn3`) e o índice global dinâmico `v1/indice.binarypb` ficam fora da ODbL 1.0 sob as licenças das 14 fontes meteorológicas originais, enquanto `database/`, `parceiros/` e `v1/picos/{pico_id}/comunidade.*` operam sob ODbL 1.0.

#### Scenario: Usuário consulta LICENCAS_RESUMO.md e README.md
- **WHEN** um contribuidor ou parceiro lê a seção de dados dinâmicos em `LICENCAS_RESUMO.md` e `README.md`
- **THEN** encontra `v2/consenso/` e `v1/indice.binarypb` claramente fora da ODbL 1.0 com referência a `https://dinamico.arestaclimb.com/LICENCA.txt` e todas as 14 fontes meteorológicas listadas, `parceiros/` documentado sob ODbL 1.0 e nenhuma menção ativa à camada removida `previsao.binarypb` / `previsao.yaml`.
