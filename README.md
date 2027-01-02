# ⛰️ Aresta

Bem-vindo à database aberta do **Aresta**! Nós somos um ecossistema de código aberto dedicado a estruturar, preservar e distribuir informações e a história da escalada em rocha de forma 100% livre.

---

## 🧗 O que é a Escalada e o que é um "Croqui"?

Para quem é leigo no esporte: a escalada em rocha acontece em montanhas, picos e pedreiras ao ar livre. Para que um escalador saiba *por onde* subir na pedra sem se perder ou se colocar em risco, ele usa um mapa chamado **Croqui**. 

Um croqui descreve:
* **As Vias:** O "caminho" imaginário desenhado na pedra.
* **O Grau de Dificuldade:** Quão difícil e físico é subir aquele caminho.
* **A Proteção:** Onde os grampos de segurança de metal estão fincados na rocha.
* **A Chegada (Acesso):** A trilha pela mata necessária para chegar até a base da pedra.

## 🚨 O Problema que o Aresta Resolve

Historicamente, esses croquis foram desenhados à mão, montados em PDFs de editoração eletrônica ou postados em fóruns, e distribuídos de forma fragmentada. 

Hoje, o conhecimento do esporte está se perdendo em links quebrados de blogs dos anos 2000 ou, pior ainda, está sendo "sequestrado" por aplicativos comerciais fechados que pegam o esforço aberto da comunidade e cobram assinaturas para exibi-lo.

O **Aresta** nasceu para resolver isso. Nós extraímos essas informações perdidas e as organizamos em um **Banco de Dados Estruturado** que qualquer pessoa pode baixar, ler e usar para construir aplicativos, mapas e guias impressos, garantindo que o conhecimento coletivo pertença para sempre à própria comunidade. Além disso, fornecemos um app próprio para que a comunidade possa acessar esses dados de forma rápida e intuitiva, com funcionalidades como modo offline, geolocalização, busca inteligente e muito mais.

---

## ✍️ Como editar e melhorar os croquis do Aresta?

Encontrou um grau errado, uma via nova, ou quer ajudar a melhorar as descrições? Sinta-se livre para contribuir! O Aresta é feito pela comunidade e para a comunidade. Temos ferramentas dedicadas para facilitar e agilizar o envio das suas correções.

👉 **[Acesse o Portal Unificado de Contribuição (arestaclimb.com/contribuir)](https://arestaclimb.com/contribuir)** ou **[Leia o Guia de Contribuição de Croquis](./CONTRIBUINDO.md)** para entender como enviar sugestões de croquis, ideias, **Propostas de Melhoria do Aresta (PMAs)** e código.

## 👑 Para Autores de Croquis Originais

Você é o criador, desenhista ou autor de um croqui histórico hospedado no Aresta? Gostaríamos muito de reconhecer o seu esforço e te dar o controle do seu trabalho! 

Convidamos você a reivindicar a autoria da sua obra no sistema. Ao se tornar o **Mantenedor** oficial do seu croqui no repositório, você ganha a palavra final: passará a ter o direito de revisar e aprovar (ou rejeitar) quaisquer sugestões de mudança que a comunidade fizer na sua obra.

👉 **[Leia o Guia para Autores](./AUTORES.md)** para entender como protegemos a sua obra e veja o passo a passo para reivindicar a sua autoria.

## 🛠️ Para Desenvolvedores

Se você é um programador, engenheiro de dados ou quer ajudar a converter PDFs antigos para a nossa base de dados, nós temos ferramentas automatizadas com Inteligência Artificial para facilitar esse trabalho!

👉 **[Leia o Guia do Desenvolvedor](./GUIA_DO_DESENVOLVEDOR.md)** para instruções de como rodar nosso motor, configurar o ambiente Python e usar o nosso Editor Visual de Croquis.

### 🗄️ Catálogo SQLite e Borda (`catalogo.db`)
O ecossistema disponibiliza um catálogo relacional SQLite (`catalogo.db`) normalizado por UID na tabela `catalogo_aresta` (`escalada`, `setor`, `grupo` e `botao`). A resolução textual completa ocorre sem duplicação de strings via `LEFT JOIN`:

```sql
SELECT 
    e.nome AS escalada_nome,
    e.escalada_grau,
    e.escalada_tipo,
    s.nome AS setor_nome,
    g.nome AS grupo_nome,
    c.nome AS pico_nome,
    c.uf AS estado
FROM catalogo_aresta e
LEFT JOIN catalogo_aresta s ON s.uid = e.setor_uid
LEFT JOIN catalogo_aresta g ON g.uid = e.grupo_uid
LEFT JOIN catalogo_croquis c ON c.croqui_uid = e.croqui_uid
WHERE e.uid = ? AND e.tipo = 'escalada';
```

👉 **[Leia a Documentação Completa do Catálogo e Delta Sync](./docs/catalogo_sqlite_e_delta_sync.md)** para detalhes sobre o hash determinístico (`versao_catalogo`), sincronização transacional com o Cloudflare D1 e o gateway `catalogo.arestaclimb.com/sync`.

### 🧗 Catálogo de Picos Parceiros (`parceiros/` e `picos_parceiros.binarypb`)
Para escalar o consenso climático calibrado (`PMA-0068`) para picos públicos mantidos por iniciativas parceiras sem poluir o catálogo editorial de croquis em `database/`, o diretório isolado [`parceiros/`](./parceiros/README.md) armazena cadastros declarativos YAML sob ODbL 1.0 identificados por NanoID 14c Base62 (`uid`). Esses arquivos são validados em CI leve (unicidade global, distância mínima de `200 m` de croquis publicados, conformidade territorial `WeatherNext 3` e relevo SRTM) e compilados por `scripts/deploy_generated.py --apenas-parceiros` em `generated/picos_parceiros.binarypb`, registrado em `arquivos_serving.yaml` e publicado em `https://serving.arestaclimb.com/v4/picos_parceiros.binarypb` sem alterar `indice.binarypb` nem `catalogo.db`.

### 🤖 Assistente de IA Embutido no Editor Aresta (ACP + MCP)
O Editor Aresta Desktop conta com um painel lateral nativo de Assistente de IA conectado via **Agent Client Protocol (ACP)** ao agente autenticado da própria pessoa colaboradora (com suporte em 1 clique ao **Google Antigravity** e compatibilidade com outros agentes do ACP Registry), atuando sob jaula *fail-closed* diretamente sobre o **Servidor MCP** local do Editor para conversão de PDFs, edição assistida com *Undo* por turno, avaliação de betas, tradução offline-first em 9 idiomas (`i18n/*.yaml` → `traducoes/*.binarypb`, PEA-0023) e geração sob demanda de título/descrição de Pull Requests.

### 🌐 Internacionalização Offline-First de Croquis (`i18n/` e PEA-0023)
Cada croqui declara `idioma_original` (código ISO 639-1 entre os 9 idiomas suportados: `pt`, `en`, `es`, `fr`, `de`, `it`, `nl`, `ja`, `ar`) e armazena traduções revisáveis em `database/<croqui_id>/i18n/<locale>.yaml` (licença SPDX `ODbL-1.0`, com `texto`, `hash_origem` e `origem` `ia`/`humano`), mantendo nomes próprios intactos e preservando integridade Markdown. No pipeline de build (`scripts/deploy_generated.py`), os sidecars são compilados em pacotes leves `traducoes/<locale>.binarypb` (`PacoteTraducaoCroqui`), registrados em `Croqui.arquivos_externos` e `arquivos_serving.yaml`, e editáveis visualmente na aba `Traduções` (`page:traducoes`) ou via MCP (`aresta_listar_traducoes_pendentes` / `aresta_salvar_traducoes_croqui`).

👉 **[Leia a Documentação da Arquitetura `editor/ia`](./editor/ia/README.md)** para detalhes sobre módulos, segurança, empacotamento Flatpak/PyInstaller e telemetria sanitizada.

### 🤖 Triagem Automatizada de Feedbacks e Bugs (`Antigravity Remote Agents` + `/ai-fix`)
Issues de feedback de croqui enviadas pelo aplicativo (`feedback:croqui`) são triadas automaticamente pela Scheduled Automation remota **`triagem-de-feedbacks`** no Google Antigravity (**Gemini 4 Hydrogen**, 4x/dia + disparo imediato via `Run Now` ou `/triagem-de-feedbacks`), utilizando o **Editor Aresta Headless**, a CLI determinística em `serving/resolver_feedback_ia.py` (Hard Jail, SPDX `ODbL-1.0` e Guarda de Mudança Maior) e autenticação downscoped do `Aresta Climb Triagem` via `aresta_api`. Mantenedores podem orientar ou forçar ajustes a qualquer momento comentando `/ai-fix <instruções>` em Issues ou Pull Requests.

👉 **[Leia o Guia de Configuração das Automações de Triagem no Antigravity](./docs/guia_automacoes_triagem_antigravity.md)** para configurar os Projetos Remotos, as credenciais do `Aresta Climb Triagem` e o fluxo completo dos 6 repositórios.

---

## ⚖️ Licenciamento e Política de Direitos Autorais

O ecossistema Aresta possui um modelo de licenciamento híbrido desenhado para proteger a base contra grandes corporações, mas ser absurdamente amigável para criadores de aplicativos abertos e desenvolvedores independentes:

* O código da nossa API (`aresta_api`) e o motor de processamento de dados (`aresta_db`) são livres sob a **MPL 2.0** (Mozilla Public License 2.0).
* Os metadados estruturados de escalada (os "fatos" do banco de dados em `database/` e em `parceiros/`) e os pacotes comunitários dinâmicos abertos (`v1/picos/{pico_id}/comunidade.binarypb` e `comunidade.yaml` em `https://dinamico.arestaclimb.com`, nunca exportados para o histórico Git) são abertos sob a **[ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/)**.
* As camadas meteorológicas de consenso (`v2/consenso/*` e espelhos `v2/consenso/sem_wn3/*`) e o índice global dinâmico (`v1/indice.binarypb` e `v1/sem_wn3/indice.binarypb`) em `dinamico.arestaclimb.com` **não** são licenciados sob ODbL 1.0 e seguem as licenças das fontes meteorológicas originais conforme documentado em [https://dinamico.arestaclimb.com/LICENCA.txt](https://dinamico.arestaclimb.com/LICENCA.txt).
* Textos longos em Markdown, PDFs históricos e Imagens são hospedados sob o princípio do **Uso Justo (Fair Use)** e pertencem estritamente aos seus autores originais.

Para entender detalhadamente o que você pode ou não fazer com os dados e o código, bem como ler nossa política rigorosa de **Remoção de Conteúdo (Notice and Takedown)** para os autores originais, leia o documento:

👉 **[Resumo de Licenças e Direitos Autorais](./LICENCAS_RESUMO.md)**

---

## 💜 Apoio Open Source — Sentry

[![Monitorado com Sentry](https://img.shields.io/badge/Monitorado_com-Sentry-362D59?style=for-the-badge&logo=sentry&logoColor=white)](https://sentry.io/?utm_source=github&utm_medium=referral)

O ecossistema **Aresta Climb** conta com o apoio oficial do **[Sentry](https://sentry.io/?utm_source=github&utm_medium=referral)** através do seu programa de incentivo a projetos Open Source (**Sponsored Business Plan**), garantindo monitoramento de erros, rastreamento de releases e estabilidade em tempo real no Editor Aresta Desktop, no aplicativo móvel e nos serviços de borda.
