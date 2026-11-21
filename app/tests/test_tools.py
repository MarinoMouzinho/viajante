
import pytest

from app.agent import tools
from app.database import repositorios
from app.services import clientes


@pytest.mark.parametrize("ferramenta", ["listar_viagens", "buscar_viagens"])
def test_consulta_expoe_apenas_assentos_livres(ferramenta, monkeypatch, banco_teste):
    viagem = {
        "id": "V001",
        "assentos": [
            {"numero": 1, "situacao": "pago"},
            {"numero": 2, "situacao": "reservado"},
            {"numero": 3, "situacao": "livre"},
            {"numero": 4, "situacao": "livre", "posicao": "janela"}
        ]
    }
    cliente = clientes.cadastrar_cliente("123")
    repositorios.reservar_assentos(cliente["id"], "V001", 1, "indiferente", [3])
    monkeypatch.setattr(tools.viagens, ferramenta, lambda **_: [viagem])

    resultado = tools.executar_ferramenta(ferramenta, {})

    assert resultado["sucesso"]
    assert resultado["dados"][0]["assentos"] == [viagem["assentos"][3]]
    assert len(viagem["assentos"]) == 4


def test_ferramentas_definidas():
    nomes = {
        ferramenta["function"]["name"]
        for ferramenta in tools.FERRAMENTAS
    }

    assert nomes == {
        "abrir_chamado",
        "consultar_documentacao",
        "listar_viagens",
        "buscar_viagens",
        "atualizar_telefone",
        "registrar_intencao",
        "consultar_intencoes",
        "cancelar_intencao",
        "registrar_demanda"
    }


def test_ferramentas_nao_expoem_identidade():
    for ferramenta in tools.FERRAMENTAS:
        propriedades = ferramenta["function"]["parameters"]["properties"]

        assert "telegram_chat_id" not in propriedades
        assert "cliente_id" not in propriedades


@pytest.mark.parametrize(("pergunta", "arquivo", "secao"), [
    ("Qual o limite de bagagem de mao?", "02-politica-de-bagagem.md", "Franquia Gratuita"),
    ("Qual o prazo de reembolso?", "03-politica-de-reembolso-e-cancelamento.md", "Prazos de Reembolso"),
    ("Qual o horario de atendimento?", "01-informacoes-institucionais.md", "Horário de Atendimento"),
])
def test_consultar_documentacao_retorna_secao_com_fonte(pergunta, arquivo, secao):
    resultado = tools.executar_ferramenta("consultar_documentacao", {"pergunta": pergunta})

    assert resultado["sucesso"] is True
    assert 1 <= len(resultado["dados"]) <= 3
    assert any(
        trecho["arquivo"] == arquivo and secao in trecho["secao"]
        and trecho["documento"] and trecho["trecho"]
        for trecho in resultado["dados"]
    )


def test_consultar_documentacao_sem_correspondencia():
    resultado = tools.executar_ferramenta(
        "consultar_documentacao", {"pergunta": "Qual é a altitude de Saturno?"}
    )

    assert resultado == {"sucesso": True, "dados": []}
    assert tools.executar_ferramenta("consultar_documentacao", {})["sucesso"] is False


def test_listar_viagens(monkeypatch, banco_teste):
    viagens_teste = [
        {"id": "V001", "titulo": "Excursão de teste"}
    ]

    monkeypatch.setattr(
        tools.viagens,
        "listar_viagens",
        lambda: viagens_teste
    )

    resultado = tools.executar_ferramenta(
        "listar_viagens",
        {}
    )

    assert resultado["sucesso"] is True
    assert resultado["dados"] == viagens_teste


def test_buscar_viagens(monkeypatch):
    chamadas = []

    def buscar_viagens(termo=None, categoria=None):
        chamadas.append({
            "termo": termo,
            "categoria": categoria
        })
        return []

    monkeypatch.setattr(
        tools.viagens,
        "buscar_viagens",
        buscar_viagens
    )

    resultado = tools.executar_ferramenta(
        "buscar_viagens",
        {
            "termo": "Serra",
            "categoria": "Turismo"
        }
    )

    assert resultado["sucesso"] is True
    assert chamadas[0]["termo"] == "Serra"
    assert chamadas[0]["categoria"] == "Turismo"


def test_registrar_intencao_utiliza_identidade_autenticada(
    monkeypatch
):
    chamadas = []

    def registrar_intencao(**kwargs):
        chamadas.append(kwargs)
        return {"id": 1, "status": "pendente"}

    monkeypatch.setattr(
        tools.intencoes,
        "registrar_intencao",
        registrar_intencao
    )

    resultado = tools.executar_ferramenta(
        "registrar_intencao",
        {
            "viagem_id": "V001",
            "quantidade": 2,
            "telegram_chat_id": "999999999"
        },
        telegram_chat_id="123456789"
    )

    assert resultado["sucesso"] is True
    assert chamadas[0]["telegram_chat_id"] == "123456789"
    assert chamadas[0]["quantidade"] == 2


def test_consultar_intencoes_utiliza_identidade_autenticada(
    monkeypatch
):
    chamadas = []

    def consultar_intencoes(telegram_chat_id):
        chamadas.append(telegram_chat_id)
        return []

    monkeypatch.setattr(
        tools.intencoes,
        "consultar_intencoes",
        consultar_intencoes
    )

    resultado = tools.executar_ferramenta(
        "consultar_intencoes",
        {},
        telegram_chat_id="123456789"
    )

    assert resultado["sucesso"] is True
    assert chamadas == ["123456789"]


def test_cancelar_intencao(monkeypatch):
    chamadas = []

    def cancelar_intencao(telegram_chat_id, intencao_id):
        chamadas.append((telegram_chat_id, intencao_id))
        return {"id": intencao_id, "status": "cancelada"}

    monkeypatch.setattr(
        tools.intencoes,
        "cancelar_intencao",
        cancelar_intencao
    )

    resultado = tools.executar_ferramenta(
        "cancelar_intencao",
        {"intencao_id": 5},
        telegram_chat_id="123456789"
    )

    assert resultado["sucesso"] is True
    assert chamadas == [("123456789", 5)]


def test_registrar_demanda(monkeypatch):
    chamadas = []

    def registrar_demanda(**kwargs):
        chamadas.append(kwargs)
        return {"id": 1, "destino": "aracuarinha"}

    monkeypatch.setattr(
        tools.demandas,
        "registrar_demanda",
        registrar_demanda
    )

    resultado = tools.executar_ferramenta(
        "registrar_demanda",
        {
            "destino": "Aracuarinha",
            "evento": "Festa",
            "periodo": "Dezembro"
        },
        telegram_chat_id="123456789"
    )

    assert resultado["sucesso"] is True
    assert chamadas[0]["telegram_chat_id"] == "123456789"
    assert chamadas[0]["destino"] == "Aracuarinha"


def test_ferramenta_sem_identidade_autenticada():
    resultado = tools.executar_ferramenta(
        "consultar_intencoes",
        {}
    )

    assert resultado["sucesso"] is False
    assert "autenticado" in resultado["erro"]


def test_ferramenta_desconhecida():
    resultado = tools.executar_ferramenta(
        "ferramenta_inexistente",
        {}
    )

    assert resultado["sucesso"] is False
    assert "desconhecida" in resultado["erro"]


def test_argumentos_json():
    resultado = tools._obter_argumentos(
        '{"termo": "Serra"}'
    )

    assert resultado == {"termo": "Serra"}


def test_argumentos_json_invalido():
    with pytest.raises(ValueError):
        tools._obter_argumentos("{json inválido}")


def test_argumentos_em_formato_invalido():
    with pytest.raises(ValueError):
        tools._obter_argumentos(["valor"])
