# plain-language-legal Specification

## Purpose
Define a documentação legal em linguagem simples (PT-BR) explicando DCO, licenciamento ODbL 1.0 dos dados estruturados e delimitação das camadas dinâmicas servidas em `dinamico.arestaclimb.com`.

## Requirements

### Requirement: Documentação Legal em Linguagem Simples (PT-BR)
O projeto MUST fornecer um resumo não-jurídico e amigável em português explicando as regras do DCO e as licenças do projeto, garantindo acessibilidade à comunidade brasileira.

#### Scenario: Contribuidor lê o CONTRIBUTING.md
- **WHEN** um usuário acessa as regras de contribuição do projeto
- **THEN** ele encontra uma seção traduzindo os 4 pontos principais do DCO de forma simples e humana, atuando como um complemento didático ao texto oficial em inglês.

#### Scenario: Usuário consulta as licenças
- **WHEN** um usuário consulta um arquivo de resumo de licenças ou a seção equivalente no README
- **THEN** ele encontra um TL;DR (resumo) explicando as implicações práticas da GPLv3, Apache 2.0 e ODbL/CC-BY-SA de maneira acessível.

### Requirement: Delimitação Legal das Camadas Dinâmicas de Consenso e Picos Parceiros
A documentação legal (`LICENCAS_RESUMO.md` e `README.md`) MUST refletir o corte limpo das previsões individuais legadas (`previsao.*`), declarando que a camada `v2/consenso/*` (incluindo espelhos `sem_wn3`) e o índice global dinâmico `v1/indice.binarypb` ficam fora da ODbL 1.0 sob as licenças das 14 fontes meteorológicas originais, enquanto `database/`, `parceiros/` e `v1/picos/{pico_id}/comunidade.*` operam sob ODbL 1.0.

#### Scenario: Usuário consulta LICENCAS_RESUMO.md e README.md
- **WHEN** um contribuidor ou parceiro lê a seção de dados dinâmicos em `LICENCAS_RESUMO.md` e `README.md`
- **THEN** encontra `v2/consenso/` e `v1/indice.binarypb` claramente fora da ODbL 1.0 com referência a `https://dinamico.arestaclimb.com/LICENCA.txt` e todas as 14 fontes meteorológicas listadas, `parceiros/` documentado sob ODbL 1.0 e nenhuma menção ativa à camada removida `previsao.binarypb` / `previsao.yaml`.
