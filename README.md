# Viajante

Agente conversacional para consultar viagens, registrar demandas por novos destinos
e registrar ou cancelar reservas pendentes de confirmação pela agência.

## Executar localmente

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
```

Preencha `GROQ_API_KEY` e configure `LLM_MODEL` no arquivo `.env`. Depois,
inicie o simulador.

```bash
python -m app.web.server
```

Abra <http://127.0.0.1:5000>. O servidor cria as tabelas do SQLite na
inicialização. `DATABASE_PATH` define o arquivo do banco, e `TRIPS_DATA_PATH`
define o caminho do catálogo inicial. Os cadastros, as demandas e as reservas ficam
no SQLite. As sessões do simulador e seus históricos ficam na memória do
processo e são descartados ao reiniciar o servidor.

## Estrutura

- `app/agent` integra o modelo e executa as ferramentas.
- `app/services` valida os dados e aplica as regras de negócio.
- `app/database` gerencia as conexões e consultas ao SQLite.
- `app/web`, `app/templates` e `app/static` implementam o simulador web local.
- `app/tests` contém os testes automatizados.

Rode a suíte local com `python -m pytest -q`.

No simulador, cada mensagem processada aparece no histórico de execução.
Selecione uma execução para conferir as ferramentas chamadas e expanda uma
ação para ver os argumentos e o resultado.

Use **Modo administrador** para acompanhar as reservas no SQLite. Uma reserva
pendente separa assentos assim que é registrada. A confirmação mantém os
assentos ocupados e o cancelamento devolve as vagas à disponibilidade.
Registros antigos que ainda não têm assentos atribuídos podem ser consultados
e cancelados.

O arquivo de viagens fornece o catálogo inicial. `GET /api/viagens` retorna
o mesmo catálogo em JSON com as reservas do SQLite aplicadas à disponibilidade.

A ferramenta `consultar_documentacao` pesquisa os arquivos Markdown de
`app/data/knowledge/` por seção. Para adicionar ou atualizar políticas da
agência, edite os arquivos nessa pasta. A ferramenta lê as versões atuais a
cada consulta e devolve até três trechos com o documento e a seção de origem.

O painel administrativo é para uso local e restringe o acesso à interface
de loopback. Ele não usa autenticação de usuários.

## Avaliação da Sprint 03

Os detalhes de execução do simulador mostram, por turno, tokens de entrada e
saída, quantidade de chamadas ao modelo e às ferramentas e duração total e
das chamadas à LLM. Os tokens são somados a partir dos valores retornados pela
Groq. Quando falta o uso de alguma chamada, o total de tokens aparece como
indisponível. A duração total mede a execução do agente, da primeira chamada
até a resposta, e a duração das chamadas inclui o tempo de rede observado
pelo cliente. A contagem considera chamadas lógicas à SDK e o tempo inclui
eventuais tentativas automáticas da própria SDK. Cenários interrompidos por
erro são registrados separadamente e não entram nas medianas de sucesso.

Para medir a linha de base do agente único com chamadas reais à Groq, configure
o `.env` e execute:

```bash
python -m scripts.avaliar_agente --repeticoes 3 > /tmp/viajante-baseline.json
```

Use `--cenario rag_bagagem` para rodar apenas esse caso. Cada cenário usa um
catálogo fictício e um SQLite temporário. No benchmark, cada chamada tem
limite de 15 segundos (`--timeout`) e as retentativas da SDK estão desativadas.
O benchmark lê os cabeçalhos de cota e pode aguardar antes de enviar a
próxima chamada se restarem menos de 4.000 tokens (`--margem-tokens`).
Em caso de HTTP 429, respeita `retry-after` e tenta novamente a requisição
da LLM até duas vezes. A espera é limitada a 60 segundos por chamada
(`--max-espera`), e o cenário não é reiniciado. Se ainda houver 429, a
rodada encerra com o que já foi medido.

As métricas do benchmark separam a espera por cota da latência. O campo
`tempo_total_com_espera_ms` registra o tempo percebido, incluindo a espera.
O JSON inclui métricas por cenário,
medianas, falhas, ferramentas utilizadas, verificação das reservas gravadas,
respostas para revisão e as fontes recuperadas pela busca. Revise as respostas
para verificar a exatidão das citações, a orientação ao cliente e se o agente
evitou prometer uma reserva confirmada.

Para comparar as duas versões com os mesmos cenários, modelo e limites:

```bash
python -m scripts.avaliar_agente --versao ambas --repeticoes 2 --timeout 10 --saida /tmp/viajante-comparativo.json
```

Nas duas versões, o agente recebe apenas a informação de que há ou não
telefone cadastrado. O simulador usa o agente único. O modo experimental
envia os três turnos mais recentes, incluindo o atual, e usa regras por
palavras-chave para reduzir a lista de ferramentas. Pedidos ambíguos
mantêm a lista completa. O histórico armazenado continua integral.

Cada versão tem seu próprio banco temporário por cenário. O caso
`varios_turnos` faz quatro perguntas em sequência. As medianas usam o
último turno de cada cenário, e os turnos anteriores ficam no JSON para
inspeção. A ordem das versões se inverte entre repetições. A opção
`--saida` salva o relatório após cada cenário, inclusive em rodadas longas.

### Primeira rodada com a Groq

Com `openai/gpt-oss-20b` e uma execução por cenário, os sete cenários
retornaram uma resposta. A mediana por turno foi de **17,49 s**, **3.798
tokens de entrada**, **215 de saída**, **duas chamadas ao modelo** e **uma
chamada a ferramenta**. A primeira rodada usou as retentativas padrão da
SDK. Uma execução adicional de bagagem, com retentativas desativadas,
levou **0,99 s**. A amostra é exploratória e ainda não permite atribuir
a diferença a uma causa nem estimar p95.

- O SQLite ficou no estado esperado em seis dos sete cenários. Na reserva
  válida, o agente pediu o telefone já cadastrado e não tentou registrar
  a reserva.
- Nos casos de bagagem e reembolso, a recuperação retornou as seções
  esperadas. A resposta sobre bagagem citou a seção. A de reembolso usou
  o dado encontrado, mas omitiu a seção.
- Na pergunta sobre cães-guia, o agente informou que os trechos
  recuperados não esclareciam a política da agência.

### Comparação preliminar

Na primeira tentativa de comparação, o cenário de catálogo completou
nas duas versões com o mesmo preço. O contexto reduzido usou **3.141**
tokens de entrada, ante **3.721** do agente único (redução de **15,6%**).
Os tempos ficaram próximos, em **965 ms** e **976 ms**. Foi uma execução
por versão. O limite de uso da Groq interrompeu a comparação dos demais
cenários.

Na revisão da reserva válida, informar a existência do telefone eliminou
o pedido redundante de contato, mas as duas versões ainda perguntaram
pela quantidade que já estava na mensagem. Após ajustar as instruções
para aproveitar esses dados, a Groq registrou a reserva pendente com o
assento de janela no agente único. A confirmação desse resultado com
a Groq no modo reduzido precisou aguardar o controle de cota.

### Rodada com controle de cota

A reserva válida foi gravada no SQLite nas duas versões. Cada execução
fez uma reserva pendente com o assento esperado.

| Versão | Tokens de entrada | Tokens de saída | Tempo sem espera | Espera por cota |
|---|---:|---:|---:|---:|
| Agente único | 6.063 | 244 | 1,58 s | 0 s |
| Contexto reduzido | 6.074 | 329 | 1,57 s | 37,15 s |

O cenário de reserva manteve as ferramentas necessárias para consultar a
viagem e registrá-la. Nessa amostra, a redução de contexto não trouxe
economia de tokens. O cenário de catálogo completou no agente único,
enquanto a Groq recusou a execução no modo reduzido com HTTP 400. A rodada
completa anterior atingiu o limite de tempo sem emitir o relatório.
O comparativo entre todos os cenários segue incompleto.
