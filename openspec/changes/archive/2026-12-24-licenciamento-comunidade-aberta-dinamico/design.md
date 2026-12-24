# Design: Licenciamento Bipartido e Corte Limpo em `aresta_db` (PEA-0037)

## Context
A `PEA-0037` estabelece `https://dinamico.arestaclimb.com/LICENCA.txt` como documento público na borda que separa de forma inequívoca:
1. `v1/picos/*/comunidade.binarypb` e `v1/picos/*/comunidade.yaml` -> **ODbL 1.0** (`https://opendatacommons.org/licenses/odbl/1-0/`);
2. `v1/picos/*/previsao.*` e `v1/indice.*` -> licenças originais das fontes meteorológicas (ECMWF/Open-Meteo, MET Norway CC BY 4.0, CEMADEN, INMET, RainViewer, NASA FIRMS/INPE e Google DeepMind PARDIG), **nunca** ODbL 1.0.

Além disso, o documento legado `docs/arquitetura_contas_cadenas_comunidade.pdf` descrevia o modelo descartado de `public.fila_interacoes` + exportação pelo `Aresta Bot` para `interacoes/{slug}.yaml` no Git do `aresta_db`, contradizendo a `PEA-0036` e a `PEA-0037`.

## Decisions
- **Corte limpo de documentação obsoleta (`git rm`)**: remover `docs/arquitetura_contas_cadenas_comunidade.pdf` (sem referências vivas no repositório).
- **Seções dedicadas em `LICENCAS_RESUMO.md`**:
  - Atualizar a frase introdutória da seção `## 3. A Base de Dados Comunitária` para abranger tanto os croquis em `database/` quanto os pacotes comunitários abertos em `dinamico.arestaclimb.com`.
  - Criar `### 3.3. Camada Comunitária Dinâmica (dinamico.arestaclimb.com)` detalhando **ODbL 1.0** (`https://opendatacommons.org/licenses/odbl/1-0/`), o texto exato de atribuição (*"Contém dados comunitários do Aresta Climb (arestaclimb.com), disponibilizados sob licença ODbL 1.0."*), a ausência de exportação para o Git do `aresta_db` e a remoção nas republicações periódicas após exclusão de conta (`PEA-0036`).
  - Criar `### 3.4. Dados Meteorológicos e Índice Dinâmico (Não ODbL 1.0)` excluindo expressamente `v1/picos/*/previsao.*` e `v1/indice.*` da ODbL 1.0, citando todas as 7 fontes meteorológicas originais e apontando para `https://dinamico.arestaclimb.com/LICENCA.txt`.
- **Sincronização do `README.md`**: atualizar `## ⚖️ Licenciamento e Política de Direitos Autorais` citando tanto os pacotes comunitários abertos (`comunidade.{binarypb,yaml}` sob **ODbL 1.0** com link `https://opendatacommons.org/licenses/odbl/1-0/`, sem exportação para o Git) quanto a exclusão explícita de `previsao.*` e `indice.*` (sujeitos às licenças das fontes meteorológicas originais) com link para `https://dinamico.arestaclimb.com/LICENCA.txt`.
- **Testes comportamentais de contrato (`tests/contrato_licenciamento_dinamico_test.py`)**: 1 teste por invariante (SPDX `MPL-2.0`, zero mocks):
  1. `LICENCAS_RESUMO.md` documenta ODbL 1.0 (`https://opendatacommons.org/licenses/odbl/1-0/`), `comunidade.binarypb`/`comunidade.yaml`, atribuição requerida, ausência de exportação Git e remoção após exclusão de conta;
  2. `LICENCAS_RESUMO.md` delimita `previsao.*` e `indice.*` fora da ODbL 1.0 listando as fontes meteorológicas e linkando `https://dinamico.arestaclimb.com/LICENCA.txt`;
  3. `README.md` espelha a delimitação bipartida ODbL 1.0 (`comunidade.*`) vs fontes meteorológicas (`previsao.*` e `indice.*`) e linka `LICENCA.txt`;
  4. Corte limpo no repositório: via `git ls-files` (funcionando inclusive no `sparse-checkout` do CI sem a pasta `docs/`), garante que nem `interacoes/` nem `docs/arquitetura_contas_cadenas_comunidade.pdf` existem versionados no `aresta_db`.

## Risks / Trade-offs
- Validar via `git ls-files` garante que o teste nunca produza falso positivo nem falhe quando o CI roda com `sparse-checkout` omitindo `docs/`.
