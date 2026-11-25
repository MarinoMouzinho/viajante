from contextlib import closing
from app.database.conexao import conectar


TABELAS_DEMANDA = (
    """
    CREATE TABLE IF NOT EXISTS demandas_viagem (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        destino TEXT NOT NULL,
        evento TEXT NOT NULL DEFAULT '',
        periodo TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'ativa'
            CHECK (status IN ('ativa', 'inativa')),
        criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE (destino, evento, periodo)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS interessados_demanda (
        demanda_id INTEGER NOT NULL,
        cliente_id INTEGER NOT NULL,
        criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (demanda_id, cliente_id),
        FOREIGN KEY (demanda_id)
            REFERENCES demandas_viagem(id),
        FOREIGN KEY (cliente_id)
            REFERENCES clientes(id)
    )
    """,
)


def inicializar_banco():
    """
    Cria as tabelas iniciais do banco de dados, caso ainda não existam.
    """
    conexao = conectar()
    try:
        conexao.executescript("""
            CREATE TABLE IF NOT EXISTS clientes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_chat_id TEXT NOT NULL UNIQUE,
                nome_telegram TEXT,
                telefone TEXT,
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS intencoes_reserva (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cliente_id INTEGER NOT NULL,
                viagem_id TEXT NOT NULL,
                quantidade_passagens INTEGER NOT NULL
                    CHECK (quantidade_passagens > 0),
                preferencia_assento TEXT,
                status TEXT NOT NULL DEFAULT 'pendente'
                    CHECK (status IN (
                        'pendente',
                        'cancelada',
                        'concluida'
                    )),
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (cliente_id)
                    REFERENCES clientes(id)
            );
            CREATE TABLE IF NOT EXISTS assentos_reservados (
                reserva_id INTEGER NOT NULL REFERENCES intencoes_reserva(id),
                viagem_id TEXT NOT NULL,
                numero INTEGER NOT NULL,
                ativo INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY (reserva_id, numero)
            );
            CREATE UNIQUE INDEX IF NOT EXISTS assento_com_reserva_ativa
                ON assentos_reservados (viagem_id, numero) WHERE ativo = 1;
            CREATE TRIGGER IF NOT EXISTS liberar_assentos_ao_cancelar
            AFTER UPDATE OF status ON intencoes_reserva
            WHEN NEW.status = 'cancelada' AND OLD.status <> NEW.status
            BEGIN
                UPDATE assentos_reservados SET ativo = 0 WHERE reserva_id = NEW.id;
            END;
            CREATE TABLE IF NOT EXISTS chamados_atendimento (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cliente_id INTEGER NOT NULL REFERENCES clientes(id),
                motivo TEXT NOT NULL,
                estado TEXT NOT NULL DEFAULT 'aguardando'
                    CHECK (estado IN ('aguardando', 'em_atendimento', 'encerrado')),
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE UNIQUE INDEX IF NOT EXISTS chamado_ativo_por_cliente
                ON chamados_atendimento (cliente_id) WHERE estado <> 'encerrado';
            CREATE TABLE IF NOT EXISTS sessoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cliente_id INTEGER NOT NULL UNIQUE,
                estado TEXT NOT NULL DEFAULT 'ativa'
                    CHECK (estado IN (
                        'ativa',
                        'aguardando_humano',
                        'atendimento_humano'
                    )),
                atualizada_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (cliente_id)
                    REFERENCES clientes(id)
            );
        """)

        _inicializar_demandas(conexao)
    finally:
        conexao.close()

def _inicializar_demandas(conexao):
    # O esquema antigo pode referenciar clientes.telegram_id, coluna já removida.
    conexao.execute("PRAGMA foreign_keys = OFF")
    try:
        with conexao:
            conexao.execute("BEGIN IMMEDIATE")
            for comando in TABELAS_DEMANDA:
                conexao.execute(comando)
            demandas = {linha["name"] for linha in conexao.execute("PRAGMA table_info(demandas_viagem)")}
            interessados = {linha["name"] for linha in conexao.execute("PRAGMA table_info(interessados_demanda)")}
            if "cliente_id" not in demandas and "telegram_id" not in interessados:
                return

            conexao.execute("ALTER TABLE interessados_demanda RENAME TO interessados_legados")
            conexao.execute("ALTER TABLE demandas_viagem RENAME TO demandas_legadas")
            for comando in TABELAS_DEMANDA:
                conexao.execute(comando)

            conexao.execute("""
                INSERT INTO demandas_viagem (id, destino, evento, periodo, status, criado_em)
                SELECT MIN(id), destino, evento, periodo,
                       CASE WHEN MAX(status = 'ativa') THEN 'ativa' ELSE 'inativa' END,
                       MIN(criado_em)
                FROM demandas_legadas GROUP BY destino, evento, periodo
            """)
            if "cliente_id" in demandas:
                conexao.execute("""
                    INSERT INTO interessados_demanda (demanda_id, cliente_id, criado_em)
                    SELECT nova.id, antiga.cliente_id, MIN(antiga.criado_em)
                    FROM demandas_legadas antiga
                    JOIN demandas_viagem nova USING (destino, evento, periodo)
                    GROUP BY nova.id, antiga.cliente_id
                """)

            origem_cliente = (
                "LEFT JOIN clientes c ON c.telegram_chat_id = i.telegram_id"
                if "telegram_id" in interessados else
                "LEFT JOIN clientes c ON c.id = i.cliente_id"
            )
            conexao.execute(f"""
                INSERT INTO interessados_demanda (demanda_id, cliente_id, criado_em)
                SELECT nova.id, c.id, COALESCE(MIN(i.criado_em), CURRENT_TIMESTAMP)
                FROM interessados_legados i
                JOIN demandas_legadas antiga ON antiga.id = i.demanda_id
                JOIN demandas_viagem nova USING (destino, evento, periodo)
                {origem_cliente}
                GROUP BY nova.id, c.id
                ON CONFLICT (demanda_id, cliente_id) DO UPDATE
                SET criado_em = MIN(interessados_demanda.criado_em, excluded.criado_em)
            """)
            conexao.execute("DROP TABLE interessados_legados")
            conexao.execute("DROP TABLE demandas_legadas")
            if conexao.execute("PRAGMA foreign_key_check(interessados_demanda)").fetchone():
                raise RuntimeError("Há vínculos inválidos na migração de demandas.")
    finally:
        conexao.execute("PRAGMA foreign_keys = ON")


def abrir_chamado(cliente_id: int, motivo: str) -> dict:
    with closing(conectar()) as conexao, conexao:
        conexao.execute("""
            INSERT INTO chamados_atendimento (cliente_id, motivo) VALUES (?, ?)
            ON CONFLICT (cliente_id) WHERE estado <> 'encerrado' DO NOTHING
        """, (cliente_id, motivo))
        return dict(conexao.execute("""
            SELECT * FROM chamados_atendimento
            WHERE cliente_id = ? AND estado <> 'encerrado'
        """, (cliente_id,)).fetchone())


def chamado_ativo(cliente_id: int) -> dict | None:
    with closing(conectar()) as conexao:
        linha = conexao.execute("""
            SELECT * FROM chamados_atendimento
            WHERE cliente_id = ? AND estado <> 'encerrado'
        """, (cliente_id,)).fetchone()
        return dict(linha) if linha else None


def listar_chamados() -> list[dict]:
    with closing(conectar()) as conexao:
        return [dict(linha) for linha in conexao.execute("""
            SELECT chamado.*, cliente.nome_telegram AS cliente
            FROM chamados_atendimento chamado JOIN clientes cliente
            ON cliente.id = chamado.cliente_id ORDER BY chamado.id DESC
        """)]


def obter_chamado(chamado_id: int) -> dict | None:
    with closing(conectar()) as conexao:
        linha = conexao.execute(
            "SELECT * FROM chamados_atendimento WHERE id = ?", (chamado_id,)
        ).fetchone()
        return dict(linha) if linha else None


def alterar_chamado(chamado_id: int, estado: str) -> bool:
    anterior = "aguardando" if estado == "em_atendimento" else "encerrado"
    with closing(conectar()) as conexao, conexao:
        resultado = conexao.execute("""
            UPDATE chamados_atendimento SET estado = ?
            WHERE id = ? AND estado <> 'encerrado'
              AND (? = 'encerrado' OR estado = ?)
        """, (estado, chamado_id, estado, anterior))
        return resultado.rowcount > 0


def inserir_cliente(
    telegram_chat_id: str,
    telefone: str | None = None,
    nome_telegram: str | None = None
) -> int:
    """
    Insere um novo cliente e retorna seu ID interno.
    """
    with closing(conectar()) as conexao:
        with conexao:
            cursor = conexao.execute("""
                INSERT INTO clientes (
                    telegram_chat_id,
                    nome_telegram,
                    telefone
                )
                VALUES (?, ?, ?)
            """, (
                telegram_chat_id,
                nome_telegram,
                telefone
            ))

            return cursor.lastrowid


def obter_cliente(telegram_chat_id: str) -> dict | None:
    """
    Busca um cliente pelo identificador do Telegram.
    """
    with closing(conectar()) as conexao:
        resultado = conexao.execute("""
            SELECT
                id,
                telegram_chat_id,
                nome_telegram,
                telefone,
                criado_em
            FROM clientes
            WHERE telegram_chat_id = ?
        """, (telegram_chat_id,))
        cliente = resultado.fetchone()
        return dict(cliente) if cliente else None


def obter_cliente_por_id(cliente_id: int) -> dict | None:
    """
    Busca um cliente pelo seu identificador interno.
    """
    with closing(conectar()) as conexao:
        resultado = conexao.execute("""
            SELECT
                id,
                telegram_chat_id,
                nome_telegram,
                telefone,
                criado_em
            FROM clientes
            WHERE id = ?
        """, (cliente_id,))
        cliente = resultado.fetchone()
        return dict(cliente) if cliente else None


def atualizar_telefone(telegram_chat_id: str, telefone: str) -> bool:
    """
    Atualiza o telefone de um cliente existente.
    """
    with closing(conectar()) as conexao:
        with conexao:
            resultado = conexao.execute("""
                UPDATE clientes
                SET telefone = ?
                WHERE telegram_chat_id = ?
            """, (telefone, telegram_chat_id))
            return resultado.rowcount > 0


def listar_clientes() -> list:
    """
    Retorna todos os clientes cadastrados.
    """
    with closing(conectar()) as conexao:
        resultado = conexao.execute("""
            SELECT
                id,
                telegram_chat_id,
                nome_telegram,
                telefone,
                criado_em
            FROM clientes
            ORDER BY criado_em DESC
        """)
        return [dict(cliente) for cliente in resultado.fetchall()]

def inserir_intencao(
    cliente_id: int,
    viagem_id: str,
    quantidade_passagens: int,
    preferencia_assento: str
) -> int:
    """
    Insere uma intenção de reserva e retorna seu ID.
    Recebe o ID interno do cliente, não o identificador do Telegram.
    """
    with closing(conectar()) as conexao, conexao:
        return _inserir_intencao(
            conexao, cliente_id, viagem_id, quantidade_passagens, preferencia_assento
        )


def _inserir_intencao(conexao, cliente_id, viagem_id, quantidade, preferencia_assento):
    cursor = conexao.execute("""
        INSERT INTO intencoes_reserva (
            cliente_id, viagem_id, quantidade_passagens, preferencia_assento
        ) VALUES (?, ?, ?, ?)
    """, (cliente_id, viagem_id, quantidade, preferencia_assento))
    return cursor.lastrowid


def reservar_assentos(
    cliente_id: int,
    viagem_id: str,
    quantidade: int,
    preferencia_assento: str,
    candidatos: list[int]
) -> tuple[int, list[int]]:
    with closing(conectar()) as conexao, conexao:
        conexao.execute("BEGIN IMMEDIATE")
        ocupados = {
            linha["numero"] for linha in conexao.execute("""
                SELECT numero FROM assentos_reservados
                WHERE viagem_id = ? AND ativo = 1
            """, (viagem_id,))
        }
        livres = [numero for numero in candidatos if numero not in ocupados]
        if quantidade > len(livres):
            raise ValueError(
                "A quantidade solicitada excede os assentos livres "
                f"(disponíveis: {len(livres)})."
            )

        numeros = livres[:quantidade]
        reserva_id = _inserir_intencao(
            conexao, cliente_id, viagem_id, quantidade, preferencia_assento
        )
        conexao.executemany("""
            INSERT INTO assentos_reservados (reserva_id, viagem_id, numero)
            VALUES (?, ?, ?)
        """, ((reserva_id, viagem_id, numero) for numero in numeros))
        return reserva_id, numeros


def listar_assentos_ocupados() -> set[tuple[str, int]]:
    with closing(conectar()) as conexao:
        return {
            (linha["viagem_id"], linha["numero"])
            for linha in conexao.execute("""
                SELECT viagem_id, numero FROM assentos_reservados WHERE ativo = 1
            """)
        }


def _dados_reserva(linha) -> dict:
    dados = dict(linha)
    numeros = dados.pop("numeros_assentos")
    dados["assentos"] = [int(numero) for numero in numeros.split(",")] if numeros else []
    return dados


def obter_intencao(
    intencao_id: int,
    cliente_id: int
) -> dict | None:
    """
    Busca uma intenção pertencente a um cliente específico.
    """
    with closing(conectar()) as conexao:
        resultado = conexao.execute("""
            SELECT
                id,
                cliente_id,
                viagem_id,
                quantidade_passagens,
                preferencia_assento,
                status,
                criado_em,
                (SELECT GROUP_CONCAT(numero) FROM assentos_reservados
                 WHERE reserva_id = intencoes_reserva.id) AS numeros_assentos
            FROM intencoes_reserva
            WHERE id = ?
              AND cliente_id = ?
        """, (intencao_id, cliente_id))
        intencao = resultado.fetchone()
        return _dados_reserva(intencao) if intencao else None


def listar_intencoes_cliente(cliente_id: int) -> list:
    """
    Lista as intenções de um cliente.
    """
    with closing(conectar()) as conexao:
        resultado = conexao.execute("""
            SELECT
                id,
                cliente_id,
                viagem_id,
                quantidade_passagens,
                preferencia_assento,
                status,
                criado_em,
                (SELECT GROUP_CONCAT(numero) FROM assentos_reservados
                 WHERE reserva_id = intencoes_reserva.id) AS numeros_assentos
            FROM intencoes_reserva
            WHERE cliente_id = ?
            ORDER BY criado_em DESC
        """, (cliente_id,))
        return [_dados_reserva(intencao) for intencao in resultado.fetchall()]

def listar_intencoes_administracao() -> list[dict]:
    with closing(conectar()) as conexao:
        resultado = conexao.execute("""
            SELECT i.id, i.viagem_id, i.quantidade_passagens,
                   i.preferencia_assento, i.status, i.criado_em,
                   c.id AS cliente_id, c.nome_telegram AS cliente,
                   (SELECT GROUP_CONCAT(numero) FROM assentos_reservados
                    WHERE reserva_id = i.id) AS numeros_assentos
            FROM intencoes_reserva AS i
            JOIN clientes AS c ON c.id = i.cliente_id
            ORDER BY i.id DESC
        """)
        return [_dados_reserva(intencao) for intencao in resultado.fetchall()]


def atualizar_intencao_pendente(intencao_id: int, status: str) -> bool | None:
    """Retorna None se inexistente e False se já processada."""
    with closing(conectar()) as conexao, conexao:
        resultado = conexao.execute("""
            UPDATE intencoes_reserva
            SET status = ?
            WHERE id = ? AND status = 'pendente'
              AND (? <> 'concluida' OR EXISTS (
                  SELECT 1 FROM assentos_reservados WHERE reserva_id = ? AND ativo = 1
              ))
        """, (status, intencao_id, status, intencao_id))
        if resultado.rowcount:
            return True

        existente = conexao.execute(
            "SELECT status FROM intencoes_reserva WHERE id = ?", (intencao_id,)
        ).fetchone()
        if existente and existente["status"] == "pendente":
            raise ValueError("Esta reserva antiga ainda não tem assentos atribuídos.")
        return False if existente else None


def cancelar_intencao(
    intencao_id: int,
    cliente_id: int
) -> bool:
    """
    Cancela uma intenção pendente pertencente ao cliente.
    Retorna True se o cancelamento foi realizado.
    """
    with closing(conectar()) as conexao:
        with conexao:
            resultado = conexao.execute("""
                UPDATE intencoes_reserva
                SET status = 'cancelada'
                WHERE id = ?
                  AND cliente_id = ?
                  AND status = 'pendente'
            """, (intencao_id, cliente_id))
            return resultado.rowcount > 0


def registrar_demanda(
    cliente_id: int,
    destino: str,
    evento: str = "",
    periodo: str = ""
) -> dict:
    """
    Registra uma demanda de viagem e associa o cliente interessado.
    Se a demanda já existir, reutiliza seu registro.
    Se o cliente já estiver associado, não duplica o relacionamento.
    """

    with closing(conectar()) as conexao:
        with conexao:
            cursor = conexao.execute("""
                INSERT INTO demandas_viagem (
                    destino,
                    evento,
                    periodo
                )
                VALUES (?, ?, ?)
                ON CONFLICT (destino, evento, periodo) DO NOTHING
            """, (destino, evento, periodo))

            demanda_criada = cursor.rowcount > 0

            resultado = conexao.execute("""
                SELECT id, destino, evento, periodo, status, criado_em
                FROM demandas_viagem
                WHERE destino = ?
                  AND evento = ?
                  AND periodo = ?
            """, (destino, evento, periodo))

            demanda = resultado.fetchone()

            if demanda is None:
                raise RuntimeError("Não foi possível localizar a demanda.")

            demanda_id = demanda["id"]

            conexao.execute("""
                UPDATE demandas_viagem
                SET status = 'ativa'
                WHERE id = ?
            """, (demanda_id,))

            cursor = conexao.execute("""
                INSERT OR IGNORE INTO interessados_demanda (
                    demanda_id,
                    cliente_id
                )
                VALUES (?, ?)
            """, (demanda_id, cliente_id))

            interesse_novo = cursor.rowcount > 0

            return {
                "id": demanda_id,
                "destino": demanda["destino"],
                "evento": demanda["evento"],
                "periodo": demanda["periodo"],
                "status": "ativa",
                "demanda_criada": demanda_criada,
                "interesse_novo": interesse_novo
            }


def listar_demandas(status: str | None = "ativa") -> list:
    """
    Lista demandas e a quantidade de clientes interessados.

    Se status for None, retorna demandas ativas e inativas.
    """

    with closing(conectar()) as conexao:
        if status is None:
            resultado = conexao.execute("""
                SELECT
                    d.id,
                    d.destino,
                    d.evento,
                    d.periodo,
                    d.status,
                    d.criado_em,
                    COUNT(i.cliente_id) AS quantidade_interessados
                FROM demandas_viagem d
                LEFT JOIN interessados_demanda i
                    ON i.demanda_id = d.id
                GROUP BY d.id
                ORDER BY d.criado_em DESC
            """)
        else:
            resultado = conexao.execute("""
                SELECT
                    d.id,
                    d.destino,
                    d.evento,
                    d.periodo,
                    d.status,
                    d.criado_em,
                    COUNT(i.cliente_id) AS quantidade_interessados
                FROM demandas_viagem d
                LEFT JOIN interessados_demanda i
                    ON i.demanda_id = d.id
                WHERE d.status = ?
                GROUP BY d.id
                ORDER BY d.criado_em DESC
            """, (status,))

        return [dict(demanda) for demanda in resultado.fetchall()]


def obter_demanda(demanda_id: int) -> dict | None:
    """
    Busca uma demanda pelo ID, incluindo a quantidade de interessados.
    """

    with closing(conectar()) as conexao:
        resultado = conexao.execute("""
            SELECT
                d.id,
                d.destino,
                d.evento,
                d.periodo,
                d.status,
                d.criado_em,
                COUNT(i.cliente_id) AS quantidade_interessados
            FROM demandas_viagem d
            LEFT JOIN interessados_demanda i
                ON i.demanda_id = d.id
            WHERE d.id = ?
            GROUP BY d.id
        """, (demanda_id,))

        demanda = resultado.fetchone()

        return dict(demanda) if demanda else None


def listar_interessados_demanda(demanda_id: int) -> list:
    """
    Lista os clientes interessados em uma demanda específica.
    """

    with closing(conectar()) as conexao:
        resultado = conexao.execute("""
            SELECT
                c.id AS cliente_id,
                c.telegram_chat_id,
                c.nome_telegram,
                c.telefone,
                i.criado_em AS interessado_desde
            FROM interessados_demanda i
            INNER JOIN clientes c
                ON c.id = i.cliente_id
            WHERE i.demanda_id = ?
            ORDER BY i.criado_em ASC
        """, (demanda_id,))

        return [dict(cliente) for cliente in resultado.fetchall()]
