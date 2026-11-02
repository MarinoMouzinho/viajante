from contextlib import contextmanager
from datetime import datetime
from threading import Lock
from uuid import uuid4

from app.services import clientes
from app.agent import memoria

_sessoes: dict[str, dict] = {}
_contador_clientes = 0
_trava = Lock()

def criar_sessao() -> dict:
    """
    Cria uma nova sessão.
    """

    global _contador_clientes

    with _trava:
        _contador_clientes += 1
        identificador = f"sess_{uuid4().hex}"
        telegram_chat_id = str(uuid4().int)
        clientes.cadastrar_cliente(
            telegram_chat_id=telegram_chat_id,
            nome_telegram=f"Cliente de teste {_contador_clientes:03d}"
        )
        sessao = {
            "id": identificador,
            "cliente": f"Cliente de teste {_contador_clientes:03d}",
            "estado": "ativa",
            "criada_em": datetime.now().astimezone().isoformat(
                timespec="seconds"
            )
        }
        _sessoes[identificador] = {
            "dados": sessao,
            "telegram_chat_id": telegram_chat_id,
            "execucoes": [],
            "trava": Lock()
        }
        return sessao.copy()


def listar_sessoes() -> list[dict]:
    """
    Retorna todas as sessões ativas do simulador.
    """
    with _trava:
        return [
            sessao["dados"].copy()
            for sessao in _sessoes.values()
        ]


def buscar_sessao(sessao_id: str) -> dict:
    """
    Busca uma sessão pelo identificador.
    """

    if not isinstance(sessao_id, str) or not sessao_id.strip():
        raise ValueError("O id da sessão é obrigatório.")

    with _trava:
        sessao = _sessoes.get(sessao_id)
        if sessao is None:
            raise LookupError("Sessão não encontrada.")
        return sessao["dados"].copy()


@contextmanager
def operar_sessao(sessao_id: str):
    """Serializa operações no histórico de uma mesma sessão."""
    if not isinstance(sessao_id, str) or not sessao_id.strip():
        raise ValueError("O id da sessão é obrigatório.")

    with _trava:
        sessao = _sessoes.get(sessao_id)
        if sessao is None:
            raise LookupError("Sessão não encontrada.")

    with sessao["trava"]:
        with _trava:
            if _sessoes.get(sessao_id) is not sessao:
                raise LookupError("Sessão não encontrada.")
        yield sessao


def encerrar_sessao(sessao_id: str) -> None:
    """
    Encerra uma sessão e remove seu histórico da memória.
    """

    with operar_sessao(sessao_id):
        with _trava:
            del _sessoes[sessao_id]
        memoria.limpar_historico(sessao_id)


def limpar_sessao(sessao_id: str) -> None:
    """
    Limpa o histórico de uma sessão sem encerrá-la.
    """

    with operar_sessao(sessao_id) as sessao:
        memoria.limpar_historico(sessao_id)
        sessao["execucoes"].clear()
