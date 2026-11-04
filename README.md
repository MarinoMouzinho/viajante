# Viajante

Agente conversacional para consultar viagens, registrar demandas por novos destinos
e registrar ou cancelar intenções de reserva. A confirmação de reservas pela
gestão ainda não faz parte do fluxo.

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
define o caminho do catálogo. Os cadastros, as demandas e as intenções ficam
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

Use **Modo administrador** para acompanhar as intenções no SQLite. O painel
atualiza a lista a cada quatro segundos enquanto está visível. Intenções
pendentes podem ser concluídas ou canceladas. Os registros continuam no
banco e podem ser consultados pelo filtro de estado. Concluir uma intenção
atualiza seu estado no Viajante.

O painel administrativo é para uso local e restringe o acesso à interface
de loopback. Ele não usa autenticação de usuários.
