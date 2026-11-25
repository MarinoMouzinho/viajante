
from app.database.conexao import conectar
from app.database.repositorios import inicializar_banco

def test_inicializar_banco(banco_teste):
    with conectar() as conexao:
        resultado = conexao.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
        """)

        tabelas = {
            linha["name"]
            for linha in resultado.fetchall()
        }
    tabelas_esperadas = {
        "clientes",
        "intencoes_reserva",
        "demandas_viagem",
        "interessados_demanda",
        "sessoes"
    }
    assert tabelas_esperadas.issubset(tabelas)

def test_inicializacao_repetida(banco_teste):
    inicializar_banco()

    with conectar() as conexao:
        resultado = conexao.execute("""
            SELECT COUNT(*)
            FROM sqlite_master
            WHERE type = 'table'
        """)
        quantidade = resultado.fetchone()[0]
    assert quantidade >= 5

def test_migra_demandas_legadas_e_preserva_interessados(banco_teste):
    import sqlite3
    from contextlib import closing

    from app.agent.tools import executar_ferramenta
    from app.services import clientes, demandas

    clientes.cadastrar_cliente("123")
    clientes.cadastrar_cliente("456")
    clientes.cadastrar_cliente("789")
    with closing(sqlite3.connect(banco_teste)) as conexao, conexao:
        conexao.executescript("""
            DROP TABLE interessados_demanda;
            DROP TABLE demandas_viagem;
            CREATE TABLE demandas_viagem (
                id INTEGER PRIMARY KEY, cliente_id INTEGER NOT NULL,
                destino TEXT NOT NULL, evento TEXT NOT NULL, periodo TEXT NOT NULL,
                status TEXT NOT NULL, criado_em TEXT NOT NULL,
                UNIQUE (cliente_id, destino, evento, periodo)
            );
            CREATE TABLE interessados_demanda (
                demanda_id INTEGER NOT NULL, telegram_id TEXT NOT NULL, criado_em TEXT,
                PRIMARY KEY (demanda_id, telegram_id),
                FOREIGN KEY (demanda_id) REFERENCES demandas_viagem(id),
                FOREIGN KEY (telegram_id) REFERENCES clientes(telegram_id)
            );
            INSERT INTO demandas_viagem VALUES
                (10, 1, 'cabo branco', '', 'final do mês', 'inativa', '2026-11-01'),
                (11, 2, 'cabo branco', '', 'final do mês', 'ativa', '2026-11-02');
            INSERT INTO interessados_demanda VALUES (11, '789', '2026-11-03');
        """)

    inicializar_banco()
    inicializar_banco()
    [migrada] = demandas.listar_demandas()
    assert migrada["id"] == 10
    assert migrada["quantidade_interessados"] == 3

    resultado = executar_ferramenta(
        "registrar_demanda", {"destino": "Cabo Branco", "evento": None, "periodo": "final do mês"},
        "789"
    )

    assert resultado["sucesso"] is True
    assert resultado["dados"]["id"] == 10
    assert resultado["dados"]["interesse_novo"] is False
