# Proposta: Licenciamento da Camada Comunitária Aberta (ODbL 1.0), Corte Limpo de Documento Obsoleto e Delimitação em `dinamico.arestaclimb.com`

## Why
Com a aprovação da **PEA-0037**, votos de grau, comentários de beta e alertas ativos de segurança da comunidade deixam de prever exportação para o histórico Git do `aresta_db` e passam a ser publicados em pacotes por pico (`v1/picos/{pico_id}/comunidade.binarypb` e espelho legível `comunidade.yaml`) em `https://dinamico.arestaclimb.com` sob **ODbL 1.0**. Além de atualizar `LICENCAS_RESUMO.md` e `README.md` para espelhar `https://dinamico.arestaclimb.com/LICENCA.txt`, é necessário remover em corte limpo o documento arquitetural obsoleto `docs/arquitetura_contas_cadenas_comunidade.pdf`, que ainda prometia o modelo descartado de exportação via `Aresta Bot` para `interacoes/{slug}.yaml` no Git e retenção permanente como `"Anônimo"` na exclusão de conta.

## What Changes
- Remover em corte limpo `docs/arquitetura_contas_cadenas_comunidade.pdf` (`git rm`, sem referências no repositório).
- Atualizar `LICENCAS_RESUMO.md`:
  - Ajustar o parágrafo introdutório da seção `## 3. A Base de Dados Comunitária` para abranger croquis (`database/`) e pacotes comunitários dinâmicos (`dinamico.arestaclimb.com`);
  - Adicionar subseção `### 3.3. Camada Comunitária Dinâmica (dinamico.arestaclimb.com)` sob **ODbL 1.0** (com link `https://opendatacommons.org/licenses/odbl/1-0/`, atribuição requerida, ausência de exportação para o Git e nota de remoção após exclusão de conta);
  - Adicionar subseção `### 3.4. Dados Meteorológicos e Índice Dinâmico (Não ODbL 1.0)` separando `v1/picos/*/previsao.*` e `v1/indice.*` com as fontes meteorológicas originais e link para `https://dinamico.arestaclimb.com/LICENCA.txt`.
- Atualizar a seção de licenciamento do `README.md` do `aresta_db` declarando tanto os pacotes comunitários abertos em `dinamico.arestaclimb.com` sob **ODbL 1.0** (`https://opendatacommons.org/licenses/odbl/1-0/`) quanto a exclusão das camadas meteorológicas (`previsao.*` e `indice.*`) da ODbL 1.0 com link para `https://dinamico.arestaclimb.com/LICENCA.txt`.
- Adicionar testes automatizados de contrato em `tests/contrato_licenciamento_dinamico_test.py` (1 comportamento por teste) validando `LICENCAS_RESUMO.md`, `README.md` e a ausência permanente do diretório `interacoes/` e de `docs/arquitetura_contas_cadenas_comunidade.pdf` (compatível com `sparse-checkout` do CI via `git ls-files`).

## Capabilities
### Modified Capabilities
- `open-source-licenses`: adiciona requisito formal da delimitação jurídica bipartida em `LICENCAS_RESUMO.md` e `README.md` e corte limpo de artefatos/documentação legados de offload Git de interações comunitárias.

## Impact
- Remoção de `docs/arquitetura_contas_cadenas_comunidade.pdf`
- `LICENCAS_RESUMO.md`
- `README.md`
- `tests/contrato_licenciamento_dinamico_test.py`
