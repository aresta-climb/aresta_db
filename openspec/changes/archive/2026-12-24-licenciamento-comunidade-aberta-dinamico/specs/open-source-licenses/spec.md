# open-source-licenses — Delta PEA-0037

## ADDED Requirements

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
