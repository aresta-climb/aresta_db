# Entenda as Licenças do Aresta (Em Linguagem Simples)

Acreditamos que todo mundo deve conseguir entender o que pode e não pode fazer com o código e os dados do Aresta, sem precisar ser um advogado. 

Este é um **resumo prático e amigável (TL;DR)** do ecossistema de licenciamento do projeto. 

> [!WARNING] 
> Este documento tem caráter educativo. Em caso de disputas legais, os textos oficiais em inglês da MPL 2.0 e ODbL prevalecem.

---

## 1. O Motor e Ferramentas (`aresta_db`)
**Licença Oficial:** [Mozilla Public License 2.0 (MPL 2.0)](./LICENSE)

O `aresta_db` e o editor utilizam a licença MPL 2.0, caracterizada por um *Copyleft a nível de arquivo* (*file-level weak copyleft*). Ela garante que as ferramentas e o código do Aresta permaneçam sempre abertos, facilitando a reutilização e integração em outros projetos e bibliotecas.

**✅ O que você PODE fazer:**
* Baixar, instalar e rodar o `aresta_db` e o editor de graça para qualquer propósito (pessoal ou comercial).
* Modificar qualquer arquivo existente do `aresta_db` ou adicionar novos arquivos ao seu projeto.
* Combinar o `aresta_db` com outros softwares e bibliotecas (mesmo que sejam proprietários ou usem outras licenças de código aberto).

**📝 O que você PRECISA fazer:**
* Se você modificar arquivos de código pertencentes ao `aresta_db` e distribuir essa versão, você **é obrigado** a disponibilizar as alterações feitas nesses arquivos sob a mesma licença MPL 2.0.
* Arquivos novos ou separados que você criar no seu projeto não são afetados e podem ter a licença que você escolher.

---

## 2. A Interface da API (`aresta_api`)
**Licença Oficial:** [Mozilla Public License 2.0 (MPL 2.0)](./aresta_api/LICENSE)

A API define os esquemas de dados (Protobuf) e clientes de comunicação do ecossistema Aresta. Ela utiliza a MPL 2.0 para garantir total compatibilidade e liberdade de integração em outros aplicativos.

**✅ O que você PODE fazer:**
* Pegar o código cliente/servidor da API e integrar no seu próprio aplicativo de escalada (seja ele gratuito, open source, ou um app pago/fechado nas lojas de aplicativos).
* Usar as definições e stubs gRPC/Protobuf livremente em outros projetos.

**📝 O que você PRECISA fazer:**
* Se você fizer alterações nos arquivos da própria `aresta_api` e distribuí-las, deve disponibilizar essas alterações sob a MPL 2.0.
* O restante do seu aplicativo permanece sob a licença que você desejar.

---

## 3. A Base de Dados Comunitária
A base de dados estruturada do projeto — tanto os arquivos YAML puros e cabeçalhos YAML nas pastas `database/` e `parceiros/` quanto os pacotes comunitários abertos servidos em `dinamico.arestaclimb.com` — opera sob uma licença livre para dados (**ODbL 1.0**), enquanto os textos em Markdown operam sob Copyright e as camadas meteorológicas em `dinamico.arestaclimb.com` obedecem às licenças das fontes meteorológicas originais.

### 3.1. Metadados e Fatos (Arquivos e Cabeçalhos YAML em `database/` e `parceiros/`)
**Licença Oficial:** [Open Database License (ODbL 1.0)](./LICENSE.DATA)

Isto cobre estritamente a extração de dados estruturados e fatos (nomes das vias, graus, coordenadas GPS, altitudes, quantidades) contidos nos arquivos `.yaml` dedicados em `database/` e `parceiros/` e nos cabeçalhos (frontmatter) YAML que ficam no topo dos arquivos `.md`. Ao utilizar esses dados estruturados, você deve seguir a licença ODbL.
* **Resumo:** Você pode extrair, copiar e usar essas informações livremente em qualquer aplicativo. Se você usar nossos dados para construir uma base derivada/melhorada, você é obrigado a compartilhar a sua nova base aberta para a comunidade sob a mesma licença (ODbL).

### 3.2. Textos em Markdown, PDFs e Imagens
**Licença:** Copyright Privado dos Autores Originais (Todos os Direitos Reservados)

Para proteger a autoria de contribuições literárias, descrições detalhadas e preservação histórica, **todo o corpo de texto (fora do cabeçalho YAML)** nos arquivos Markdown (`.md`), bem como PDFs antigos, guias digitalizados e imagens, pertencem aos seus autores originais e **não são** licenciados de forma livre. O Aresta hospeda e cataloga esses conteúdos operando estritamente sob o princípio do **Uso Justo (Fair Use)** para fins de arquivo histórico e educação (veja a política de remoção na seção 4).

### 3.3. Camada Comunitária Dinâmica (`dinamico.arestaclimb.com`)
**Licença Oficial:** [Open Database License (ODbL 1.0)](https://opendatacommons.org/licenses/odbl/1-0/) ([cópia local](./LICENSE.DATA))

Os pacotes comunitários abertos publicados por pico em `https://dinamico.arestaclimb.com/v1/picos/{pico_id}/comunidade.binarypb` e `https://dinamico.arestaclimb.com/v1/picos/{pico_id}/comunidade.yaml` — contendo votos anônimos de grau, comentários de vias e alertas ativos de segurança com confirmações — são disponibilizados abertamente sob **ODbL 1.0**.
* **Atribuição obrigatória:** ao reutilizar ou redistribuir estes dados, mantenha o aviso *"Contém dados comunitários do Aresta Climb (arestaclimb.com), disponibilizados sob licença ODbL 1.0."* e compartilhe bases derivadas sob a mesma licença.
* **Privacidade e ausência de exportação para o Git:** para respeitar integralmente a privacidade e o direito de exclusão de conta (`PEA-0036`), as contribuições comunitárias **não são exportadas para o histórico Git** deste repositório (`aresta_db`), sendo publicadas exclusivamente como snapshots dinâmicos em `dinamico.arestaclimb.com`. Quando uma pessoa agenda ou conclui a exclusão de conta, suas contribuições são removidas automaticamente nas republicações seguintes dos pacotes comunitários.

### 3.4. Dados Meteorológicos de Consenso e Índice Dinâmico (Não ODbL 1.0)
**Licença:** Licenças originais das fontes meteorológicas (veja [https://dinamico.arestaclimb.com/LICENCA.txt](https://dinamico.arestaclimb.com/LICENCA.txt))

As camadas meteorológicas de consenso calibrado (`v2/consenso/indice.json`, `v2/consenso/shards/sXX.binarypb`, `v2/consenso/shards/sXX.json` e seus espelhos territoriais `v2/consenso/sem_wn3/*`) e o índice global dinâmico (`v1/indice.binarypb` e espelho `v1/sem_wn3/indice.binarypb`) servidos no mesmo domínio `dinamico.arestaclimb.com` **não** são licenciados sob a ODbL 1.0. Eles permanecem sujeitos aos termos e atribuições individuais das suas 14 fontes meteorológicas originais: **ECMWF IFS/AIFS** via **Open-Meteo**, **NOAA/NCEP GFS/AIGFS/GEFS/HGEFS**, **DWD ICON/AICON**, **UKMO Global 10 km**, **MET Norway** (CC BY 4.0), **Google DeepMind WeatherNext 3**, **Google DeepMind PARDIG-NRT**, **CPTEC/INPE MERGE**, **NASA GPM IMERG**, **NOAA GOES-19 GLM**, **CEMADEN**, **INMET**, **RainViewer** e **NASA FIRMS / INPE**. Consulte sempre o manifesto oficial publicado na raiz do serviço em `https://dinamico.arestaclimb.com/LICENCA.txt`.

---

## 4. Política de Direitos Autorais e Remoção (Notice and Takedown)

O ArestaDB cataloga dados, croquis e informações históricas para a preservação da memória da escalada e acesso da comunidade. Todo o nosso esforço é direcionado para creditar corretamente os autores originais. 

Os metadados estruturados do projeto (arquivos `.yaml` e frontmatter YAML nos arquivos `.md`) operam sob a licença livre **ODbL 1.0**. No entanto, reconhecemos que todo o corpo de texto nos arquivos Markdown, além de materiais históricos em PDF e imagens, pertencem estritamente aos seus autores e não possuem licenciamento livre. Nós os catalogamos sob o princípio do **Uso Justo (Fair Use)** para fins educacionais e de arquivo histórico, sem fins lucrativos.

Se você é o autor ou detentor dos direitos autorais de qualquer material, imagem, artigo ou PDF hospedado neste repositório e **não concorda com a sua exibição gratuita**, por favor tome uma das ações abaixo:
 * Envie um email para contato@arestaclimb.com pedindo a remoção do conteúdo
 * Abra uma *Issue* neste repositório pedindo a remoção do conteúdo
 * Envie uma *Pull Request* diretamente removendo conteúdo

Com a comprovação de sua autoria, **O conteúdo será removido imediatamente e sem questionamentos.**