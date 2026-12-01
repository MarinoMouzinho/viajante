# Viajante

O **Viajante** é um projeto individual desenvolvido como trabalho final da
disciplina de **Sistemas Multiagente**. Seu foco é o desenvolvimento de um
**agente conversacional baseado em um modelo de linguagem (LLM)** para
atender clientes da agência de viagens **Sintaxe Turismo**.

O projeto explora a **IA agêntica** no atendimento: a LLM interpreta o
pedido do cliente, e o agente pode buscar informações e executar operações
durante a conversa. Para isso, o Viajante usa dois mecanismos:

- **Chamadas de ferramentas (*tool calling*).** A LLM decide quando consultar
  viagens, verificar assentos ou solicitar uma reserva. O agente executa a
  ferramenta escolhida, e o backend valida os dados e aplica as regras da
  operação.
- **Geração aumentada por recuperação (RAG).** Quando o cliente faz uma
  pergunta sobre a agência, o agente pode buscar trechos da documentação,
  como a política de bagagem, e usar essas fontes para fundamentar a resposta.

A aplicação foi pensada para atender pelo **Telegram ou WhatsApp**, com
ferramentas conectadas ao backend da agência. Nesta etapa acadêmica, o
atendimento e as operações são exercitados em um **ambiente simulado e
controlado**, com uma interface web servida pelo Flask e persistência em
SQLite. O simulador permite conversar com o agente, inspecionar suas chamadas
de ferramentas e acompanhar no painel administrativo as reservas pendentes.

## Arquitetura

O sistema usa um **agente único com ferramentas**. A LLM interpreta o pedido
e escolhe quais ferramentas chamar. Os serviços Python validam os dados e
executam as operações no catálogo ou no banco. O modo de contexto reduzido
é uma configuração experimental do mesmo agente.

A cada mensagem, o agente combina as instruções do sistema com o histórico
da sessão. Quando a LLM pede uma ferramenta, o agente executa a chamada e
devolve o resultado ao modelo. O ciclo termina com uma resposta ao cliente
ou ao atingir o limite de iterações. O simulador registra as ações e mostra
tokens, latência e quantidade de chamadas por turno.

```mermaid
flowchart LR
    Cliente[Cliente no simulador] --> Web[Flask]
    Web --> Agente[Agente Viajante]
    Agente <-->|Contexto e chamadas de ferramentas| LLM[Groq]
    Agente --> Ferramentas[Ferramentas Python]
    Ferramentas --> Servicos[Serviços e regras de negócio]
    Servicos --> Catalogo[Catálogo JSON]
    Servicos --> Documentos[Base Markdown]
    Servicos --> Banco[(SQLite)]
    Gestao[Painel administrativo] --> Web
    Web --> Banco
```

| Componente | Responsabilidade |
|---|---|
| [`app/agent/`](app/agent/) | Monta as instruções e o histórico, chama a LLM, executa ferramentas e mede cada turno. |
| [`app/services/`](app/services/) | Aplica as regras de clientes, viagens, demandas e reservas e recupera trechos da documentação. |
| [`app/database/`](app/database/) | Persiste clientes, demandas, reservas e assentos atribuídos no SQLite. |
| [`app/data/`](app/data/) | Contém o catálogo inicial de viagens e os documentos Markdown da agência. |
| [`app/web/`](app/web/), [`app/templates/`](app/templates/) e [`app/static/`](app/static/) | Implementam a API Flask, o simulador e o painel administrativo local. |
| [`app/tests/`](app/tests/) e [`scripts/`](scripts/) | Reúnem os testes automatizados e o benchmark com chamadas reais à Groq. |

### Harness do agente

O **harness** é o código que prepara e controla cada turno do agente. No
Viajante, o ciclo roda em [`atividade_autonoma.py`](app/agent/atividade_autonoma.py),
com validações nas ferramentas e nos serviços. A rota do simulador decide
se a mensagem segue para a IA ou para um atendimento humano em andamento.

```mermaid
flowchart TD
    Entrada["Mensagem do cliente · Flask"] --> Handoff{"Há chamado ativo?"}
    Handoff -->|Sim| Humano["Conversa no painel administrativo"]
    Handoff -->|Não| Contexto

    subgraph Harness["Harness do Viajante"]
        direction TB
        Contexto["Monta contexto: instruções, histórico e estado do telefone"]
        Contexto --> Modelo["LLM na Groq interpreta o pedido"]
        Modelo --> Decisao{"Resposta direta ou chamada de ferramenta?"}
        Decisao -->|Com resposta| Formato["Converte tabelas Markdown em listas"]
        Decisao -->|Com chamadas| Limite{"Ainda há iterações disponíveis?"}
        Limite -->|Não| Fim["Resposta de contingência"]
        Limite -->|Sim| Execucao["Executa tools com argumentos validados e identidade da sessão"]
        Resultado{"Chamado humano aberto?"}
        Resultado -->|Não| Modelo
        Resultado -->|Sim| FimHumano["Confirma a abertura do chamado e encerra o turno"]
    end

    Execucao --> Tools["Catálogo, reservas, demandas, RAG e chamados"]
    Tools --> Resultado
    Formato --> Saida["Chat · histórico e métricas do turno"]
    Fim --> Saida
    FimHumano --> Saida
    FimHumano -.->|próximas mensagens| Humano
    Humano -.->|IA volta após encerrar o chamado| Entrada
```

Os **guardrails** aparecem em três pontos do fluxo:

- **Instruções:** o contexto orienta a IA a citar as fontes do RAG, apresentar
  só assentos livres nas consultas e recorrer ao atendimento humano quando
  necessário.
- **Execução:** os serviços validam reservas e filtram os assentos disponíveis,
  e as ferramentas que operam sobre um cliente usam a identidade da sessão.
  O ciclo limita as iterações de ferramentas e prioriza o encaminhamento
  humano quando ele aparece no mesmo lote de chamadas.
- **Saída e inspeção:** o harness converte tabelas da resposta em listas. O
  simulador exibe chamadas, resultados, tokens e latência por turno.

### Reservas e disponibilidade

O backend verifica se o cliente tem telefone cadastrado e se há assentos
livres suficientes. O agente recebe o estado do cadastro do telefone,
sem receber o número armazenado para essa verificação. O SQLite atribui e
bloqueia os assentos na mesma transação que grava a reserva pendente.
Assim, duas solicitações concorrentes não conseguem ocupar a mesma vaga.

A confirmação pelo administrador mantém os assentos ocupados. O cancelamento
de uma reserva pendente devolve as vagas à disponibilidade. Registros antigos
sem assentos atribuídos continuam consultáveis e podem ser cancelados se
estiverem pendentes.

O [catálogo JSON](app/data/viagens.json) fornece os dados iniciais. As
consultas do agente e `GET /api/viagens` combinam o catálogo com os bloqueios
do SQLite. As reservas são persistidas, enquanto sessões, conversas e
históricos de execução do simulador ficam em memória até o servidor reiniciar.

### Consulta à documentação

O RAG usa busca textual por seção nos arquivos Markdown de
[`app/data/knowledge/`](app/data/knowledge/). A ferramenta
`consultar_documentacao` retorna até três trechos com título, arquivo e seção.
O agente usa os trechos para responder sobre as políticas da agência e foi
orientado a citar as seções usadas e informar quando as fontes não esclarecem
a dúvida. Preços, disponibilidade e estado de reservas vêm das ferramentas
de viagens e reservas. Alterações nos documentos são lidas na próxima consulta.

## Executar localmente

O ambiente foi validado com Python 3.12. Para conversar no simulador é
necessário ter uma chave da Groq. Os testes automatizados rodam localmente
com banco temporário e respostas simuladas nos casos que dependem da LLM.

1. Na raiz do repositório, crie e ative o ambiente virtual e instale as dependências.

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install -r requirements.txt
   cp -n .env.example .env
   ```

2. Preencha `GROQ_API_KEY` no `.env`. O exemplo configura
   `LLM_MODEL=openai/gpt-oss-20b`. As variáveis `DATABASE_PATH` e
   `TRIPS_DATA_PATH` permitem apontar para outro banco ou catálogo.

3. Inicie o servidor. Ele cria as tabelas do SQLite na inicialização.

   ```bash
   python -m app.web.server
   ```

4. Abra <http://127.0.0.1:5000>. No chat, selecione uma execução para ver
   chamadas, argumentos, resultados e métricas. O **Modo administrador**,
   também disponível em `/admin`, permite acompanhar e processar reservas.
   Esse painel é restrito à interface local e funciona sem login.

Para rodar a suíte automatizada:

```bash
python -m pytest -q
```

### Demonstrar o atendimento humano

1. Abra uma sessão no simulador. A mensagem inicial apresenta o Viajante
   como assistente de IA da Sintaxe Turismo.
2. Peça para falar com um atendente no chat ou use **Atendimento humano**.
   O chamado entra na fila e o assistente de IA pausa as respostas.
3. Em outra aba, abra **Modo administrador → Chamados de atendimento**.
   Selecione o chamado, clique em **Assumir** e responda. A resposta
   aparece no simulador identificada como atendimento humano.
4. Clique em **Encerrar** no painel. A próxima mensagem do cliente volta
   para o agente de IA.

Os chamados ficam no SQLite. As mensagens ao vivo usam a sessão do
simulador, que fica disponível enquanto o servidor e a sessão estiverem
ativos.

## Evolução por sprint

### Sprint 01 — Estrutura inicial e dados

Nesta sprint, a estrutura do repositório passou a separar aplicação, dados
e testes, com configuração local via `.env`. A primeira base integrou um catálogo JSON
de viagens ao SQLite e criou os repositórios e serviços para clientes,
viagens, demandas e intenções de reserva. Os testes de integração
verificaram os fluxos sobre essas duas fontes de dados.

### Sprint 02 — Base do agente e simulador

A Groq foi integrada ao agente, que ganhou instruções próprias e acesso aos
serviços por meio de ferramentas acionáveis pela LLM. O ciclo passou a
executar as chamadas, devolver seus resultados ao modelo e manter a memória
por cliente. O simulador Flask ofereceu uma interface para experimentar o
atendimento em sessões separadas e inspecionar o histórico de execução.
O painel local passou a acompanhar as intenções registradas no banco.

### Sprint 03 — Reservas, RAG e avaliação

As intenções evoluíram para **reservas pendentes com assentos atribuídos**.
O agente ganhou **RAG textual** para as políticas da agência e passou a medir
tokens, latência e chamadas. O benchmark
passou a comparar o agente único com uma variante que envia apenas os três
turnos mais recentes e filtra ferramentas em pedidos reconhecidos por
palavras-chave. Pedidos ambíguos mantêm a lista completa. O simulador usa
a versão de agente único.

Os testes cobriram a disputa pela última vaga e a liberação por cancelamento.
As chamadas reais à Groq confirmaram a gravação de uma reserva pendente nas
duas versões. O comparativo de desempenho segue exploratório.

### Sprint 04 — Refinamento do atendimento

O agente passou a responder em texto ou listas no simulador. As ferramentas
de viagens passaram a retornar apenas os assentos livres, considerando os
bloqueios do SQLite.

O simulador passou a identificar o Viajante como assistente de IA e ganhou
um fluxo de atendimento humano. O cliente pode solicitar um chamado, um
atendente pode assumir e responder no painel, e o agente volta a responder
após o encerramento. O painel também ganhou uma aba para consultar demandas
e acompanhar a quantidade de interessados.

O registro de demandas passou a aceitar evento e período ausentes. A
migração do SQLite preserva os vínculos de interesse de bancos antigos e
unifica demandas repetidas pelo mesmo destino, evento e período.

Ao fim da sprint, a suíte local registrou **148 testes aprovados**. Os testes
cobrem o filtro de assentos livres, a conversão de tabelas em listas, o
encaminhamento para um atendente e a retomada pela IA, além do registro e da
exibição de demandas. Os cenários que dependem de respostas da LLM foram
testados com respostas simuladas.

Para a validação final no navegador com a Groq, ficam estes três cenários:

1. **Consulta e reserva em vários turnos.** Perguntar pelos assentos livres
   e depois pedir uma vaga na janela para a mesma viagem. Verificar se o
   agente retoma a viagem certa, responde em lista ou texto e se o assento
   atribuído sai da disponibilidade.
2. **Atendimento humano.** Pedir um atendente pelo chat, assumir o chamado
   em outra aba, responder e encerrar. Verificar se a IA pausa durante o
   atendimento e retoma na mensagem seguinte.
3. **RAG e demandas.** Perguntar sobre bagagem e conferir a seção citada.
   Em seguida, solicitar uma viagem fora do catálogo sem informar evento
   e conferir se a demanda aparece no painel.

## Reproduzir a avaliação

O benchmark usa um catálogo fictício e um SQLite temporário por cenário e
versão. Comece por um caso em cada versão:

```bash
python -m scripts.avaliar_agente --versao ambas --cenario reserva_valida \
  --timeout 10 --saida /tmp/viajante-reserva.json
```

Para rodar todos os cenários na linha de base ou comparar as duas versões:

```bash
python -m scripts.avaliar_agente --repeticoes 3 --saida /tmp/viajante-baseline.json
python -m scripts.avaliar_agente --versao ambas --repeticoes 2 \
  --timeout 10 --saida /tmp/viajante-comparativo.json
```

- `--saida` grava o relatório após cada cenário. As medianas usam o último
  turno de cada cenário concluído. O JSON inclui os turnos anteriores, as
  ferramentas chamadas, as verificações no SQLite e as fontes recuperadas.
- Os tokens vêm dos dados reportados pela Groq. A latência do modelo inclui
  a rede. O benchmark separa a espera por cota dos tempos de comparação e
  registra o tempo total percebido em `tempo_total_com_espera_ms`.
- O controle de cota consulta os cabeçalhos da Groq. A margem padrão é de
  4.000 tokens (`--margem-tokens`). Em HTTP 429, respeita `retry-after` e
  repete apenas a chamada ao modelo, até duas vezes, com até 60 segundos de
  espera por chamada (`--max-espera`). Se o limite persistir, salva os
  resultados disponíveis e encerra.
- Revise as respostas para verificar a qualidade do atendimento e a
  fidelidade das citações. A verificação do SQLite cobre a operação no banco.

### Evidências e limites da comparação

Na primeira rodada com `openai/gpt-oss-20b`, sete cenários retornaram uma
resposta. A mediana por turno foi de **17,49 s**, **3.798 tokens de entrada**
e **215 de saída**, com duas chamadas ao modelo e uma a ferramenta.
O SQLite ficou no estado esperado em seis casos. O agente pediu novamente
um telefone já cadastrado no caso de reserva válida, o que motivou o ajuste
de contexto. Na validação do RAG, a resposta de bagagem citou a seção
correta, a de reembolso usou a informação mas omitiu a seção, e a de
cães-guia reconheceu a lacuna nas fontes.

Em uma consulta de preço respondida corretamente pelas duas versões, o modo
reduzido usou **3.141 tokens de entrada** ante **3.721** do agente único
(**15,6% a menos**), com latências de **965 ms** e **976 ms**. Foi uma
execução por versão. Em uma rodada posterior com controle de cota, a
consulta de preço no modo reduzido recebeu HTTP 400.

Na rodada com controle de cota, a reserva válida funcionou nas duas versões
e gravou o assento esperado:

| Versão | Tokens de entrada | Tokens de saída | Tempo sem espera | Espera por cota |
|---|---:|---:|---:|---:|
| Agente único | 6.063 | 244 | 1,58 s | 0 s |
| Contexto reduzido | 6.074 | 329 | 1,57 s | 37,15 s |

A redução de contexto trouxe economia na amostra de consulta de preço, mas
não na de reserva. A rodada completa atingiu o limite de execução e o
comparativo geral segue inconclusivo. O modo reduzido permanece experimental.

## Trabalhos futuros

- **Avaliar uma arquitetura multiagente.** Prototipar um roteador e agentes
  especializados em catálogo, reservas e documentação. Comparar essa
  arquitetura com o agente único e o modo reduzido, usando o mesmo modelo,
  os mesmos cenários e as mesmas regras de negócio. Medir qualidade das
  respostas, correção das operações no SQLite, tokens e latência, incluindo
  as chamadas de roteamento.
- **Completar o comparativo de desempenho.** Investigar o HTTP 400 na
  consulta de preço no modo reduzido e repetir os cenários em lotes pequenos.
  Separar a latência da LLM da espera por cota da Groq.
- **Integrar um canal de atendimento.** Ligar o agente ao Telegram ou ao
  WhatsApp e verificar o fluxo com um backend de viagens conectado ao canal,
  incluindo a transferência da conversa para um atendente.
