# open-source-licenses Specification

## Purpose
Define o modelo de licenciamento aberto, governança de cabeçalhos SPDX, exigência de DCO e a separação jurídica entre código (MPL 2.0), base estruturada e camada comunitária dinâmica (ODbL 1.0), textos/mídias sob Copyright/Uso Justo e camadas meteorológicas em `dinamico.arestaclimb.com`.
## Requirements
### Requirement: Documentação da Licença de Código (MPL 2.0)
O sistema (repositório `aresta_db`) MUST conter o texto integral da licença Mozilla Public License 2.0 (MPL 2.0) em um arquivo raiz chamado `LICENSE`. Além disso, todos os arquivos-fonte de código do repositório (`.py`, scripts de build e ferramentas de suporte) MUST conter o cabeçalho SPDX identificando a licença MPL 2.0 (`SPDX-License-Identifier: MPL-2.0`).

#### Scenario: Presença do arquivo LICENSE
- **WHEN** um usuário clona ou explora o repositório `aresta_db`
- **THEN** ele encontra o arquivo `LICENSE` na raiz contendo o texto integral da Mozilla Public License Version 2.0.

#### Scenario: Identificadores SPDX nos arquivos de código
- **WHEN** um arquivo de código-fonte Python ou script do `aresta_db` é inspecionado
- **THEN** ele inicia com o cabeçalho `# SPDX-License-Identifier: MPL-2.0`.

### Requirement: Diretrizes de Contribuição com DCO
O repositório MUST ter um arquivo `CONTRIBUTING.md` (ou similar) que detalhe o requisito de utilizar o Developer Certificate of Origin (DCO) para todas as contribuições externas.

#### Scenario: Assinatura de Commits (Sign-off)
- **WHEN** um contribuidor lê as diretrizes de contribuição
- **THEN** ele é instruído a usar a flag `-s` (`git commit -s`) para adicionar a linha `Signed-off-by` em seus commits, atestando conformidade com o projeto.

### Requirement: Licenciamento da API (Apache 2.0)
A documentação ou repositório da API (`aresta_api`) MUST deixar explícito que o componente de API é licenciado sob Apache 2.0, permitindo integração ampla.

#### Scenario: Informação da Licença da API
- **WHEN** um desenvolvedor consulta a documentação/código da Aresta API
- **THEN** ele é informado de que aquele componente está sob a licença Apache 2.0.

### Requirement: Assinatura Automática no Editor Aresta
Os commits gerados de forma automatizada pelo Aresta Editor (via `pygit2`) MUST incluir a tag `Signed-off-by: Nome <email>` no final da mensagem de commit.

#### Scenario: Publicação via Editor
- **WHEN** um usuário publica um croqui através da interface do Aresta Editor
- **THEN** o commit gerado no GitHub inclui automaticamente a assinatura DCO com o nome e email do usuário autenticado.

### Requirement: Consentimento Explícito do DCO na Interface
A tela responsável pelo envio/publicação do Pull Request no Aresta Editor MUST exibir um texto claro informando que a ação de publicar implica no aceite do Developer Certificate of Origin (DCO).

#### Scenario: Visualização do Aviso de Consentimento
- **WHEN** o usuário acessa a tela de preenchimento das informações do Pull Request no Aresta Editor
- **THEN** ele vê um texto informativo (ex: "Ao publicar, você concorda com o Developer Certificate of Origin...") visível próximo ao botão de confirmação.

### Requirement: Licenciamento Bipartido da Camada Dinâmica e Dados Comunitários Abertos (PEA-0037)
O repositório `aresta_db` MUST documentar em `LICENCAS_RESUMO.md` e `README.md` que os pacotes comunitários (`comunidade.{binarypb,yaml}`) em `dinamico.arestaclimb.com` seguem a licença **ODbL 1.0** (sem exportação para o Git e sujeitos à remoção após exclusão de conta), separando-os das camadas meteorológicas (`previsao.*` e `indice.*`) conforme `https://dinamico.arestaclimb.com/LICENCA.txt`, e MUST remover documentação obsoleta de offload Git (`docs/arquitetura_contas_cadenas_comunidade.pdf`).

#### Scenario: Documentação clara de ODbL 1.0 e atribuição para camada comunitária dinâmica
- **WHEN** um desenvolvedor ou associação consulta `LICENCAS_RESUMO.md` no `aresta_db`
- **THEN** encontra o link oficial `https://opendatacommons.org/licenses/odbl/1-0/`, a URL `https://dinamico.arestaclimb.com/LICENCA.txt`, o escopo ODbL 1.0 restrito a `comunidade.binarypb` e `comunidade.yaml`, o texto de atribuição requerida, a explicação de ausência de exportação para o Git e a nota de remoção nas republicações após exclusão de conta

#### Scenario: Separação jurídica explícita das camadas meteorológicas fora da ODbL 1.0
- **WHEN** a suíte `tests/contrato_licenciamento_dinamico_test.py` valida `LICENCAS_RESUMO.md` e `README.md`
- **THEN** confirma que `previsao.*` e `indice.*` são declarados fora da ODbL 1.0 em ambos os documentos com referência às licenças das fontes meteorológicas originais e ao aviso `https://dinamico.arestaclimb.com/LICENCA.txt`

#### Scenario: Corte limpo de artefatos e documentação legados de exportação comunitária para o Git
- **WHEN** a suíte `tests/contrato_licenciamento_dinamico_test.py` inspeciona os arquivos rastreados do repositório (`git ls-files`)
- **THEN** confirma que nem o diretório `interacoes/` nem `docs/arquitetura_contas_cadenas_comunidade.pdf` existem versionados no `aresta_db`

