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
