
import pytest

from app.web.server import criar_aplicacao
from app.web import simulador, routes
from app.agent import memoria
from app.services import clientes


@pytest.fixture
def cliente_web(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "simulador.db"))
    aplicacao = criar_aplicacao()
    aplicacao.config["TESTING"] = True

    simulador._sessoes.clear()
    simulador._contador_clientes = 0
    memoria._memorias.clear()

    with aplicacao.test_client() as cliente:
        yield cliente

    simulador._sessoes.clear()
    simulador._contador_clientes = 0
    memoria._memorias.clear()


def test_pagina_inicial(cliente_web):
    resposta = cliente_web.get("/")

    assert resposta.status_code == 200


def test_criar_sessao_pela_api(cliente_web):
    resposta = cliente_web.post("/api/sessoes")

    dados = resposta.get_json()

    assert resposta.status_code == 201
    assert dados["sucesso"] is True
    assert dados["sessao"]["id"].startswith("sess_")


def test_enviar_mensagem_sem_conteudo(cliente_web):
    sessao = simulador.criar_sessao()

    resposta = cliente_web.post(
        f"/api/sessoes/{sessao['id']}/mensagens",
        json={"mensagem": ""}
    )

    assert resposta.status_code == 400

def test_enviar_mensagem_com_sessao_inexistente(cliente_web):
    resposta = cliente_web.post(
        "/api/sessoes/sess_inexistente/mensagens",
        json={"mensagem": "Olá"}
    )

    assert resposta.status_code == 404

def test_processar_mensagem_com_agente(cliente_web, monkeypatch):
    sessao = simulador.criar_sessao()

    def agente_simulado(mensagem, telegram_chat_id, historico, telefone_cadastrado):
        assert mensagem == "Olá!"
        assert telefone_cadastrado is False
        assert telegram_chat_id.isdigit()
        assert clientes.buscar_cliente(telegram_chat_id)["nome_telegram"] == sessao["cliente"]

        return {
            "resposta": "Olá! Como posso ajudar?",
            "historico": [
                {
                    "role": "system",
                    "content": "Instruções do agente"
                },
                {
                    "role": "user",
                    "content": "Olá!"
                },
                {
                    "role": "assistant",
                    "content": "Olá! Como posso ajudar?"
                }
            ],
            "iteracoes": 0
        }

    monkeypatch.setattr(
        routes,
        "executar_agente",
        agente_simulado
    )

    resposta = cliente_web.post(
        f"/api/sessoes/{sessao['id']}/mensagens",
        json={"mensagem": "Olá!"}
    )

    dados = resposta.get_json()

    assert resposta.status_code == 200
    assert dados["sucesso"] is True
    assert dados["resposta"] == "Olá! Como posso ajudar?"


def test_historico_e_salvo_apos_resposta(cliente_web, monkeypatch):
    sessao = simulador.criar_sessao()

    def agente_simulado(mensagem, telegram_chat_id, historico, telefone_cadastrado):
        return {
            "resposta": "Tudo certo!",
            "historico": [
                {"role": "system", "content": "Instruções"},
                {"role": "user", "content": mensagem},
                {"role": "assistant", "content": "Tudo certo!"}
            ],
            "iteracoes": 0
        }

    monkeypatch.setattr(
        routes,
        "executar_agente",
        agente_simulado
    )

    cliente_web.post(
        f"/api/sessoes/{sessao['id']}/mensagens",
        json={"mensagem": "Teste"}
    )

    resposta = cliente_web.get(
        f"/api/sessoes/{sessao['id']}/mensagens"
    )

    dados = resposta.get_json()

    assert resposta.status_code == 200
    assert len(dados["mensagens"]) == 2
    assert dados["mensagens"][0]["content"] == "Teste"
    assert dados["mensagens"][1]["content"] == "Tudo certo!"


def test_historico_de_sessao_inexistente(cliente_web):
    resposta = cliente_web.get(
        "/api/sessoes/sess_inexistente/mensagens"
    )

    assert resposta.status_code == 404


@pytest.mark.parametrize("status", ["concluida", "cancelada"])
def test_execucao_e_intencao_no_painel(cliente_web, monkeypatch, status):
    from app.agent.tools import executar_ferramenta
    from app.services import intencoes, viagens

    sessao = simulador.criar_sessao()
    outra_sessao = simulador.criar_sessao()
    mensagens_url = f"/api/sessoes/{sessao['id']}/mensagens"
    admin_url = "/api/admin/intencoes"
    assert cliente_web.get("/admin").status_code == 200
    assert cliente_web.get(admin_url).get_json()["intencoes"] == []

    def agente_simulado(mensagem, telegram_chat_id, historico, telefone_cadastrado):
        argumentos = {
            "viagem_id": viagens.listar_viagens()[0]["id"],
            "quantidade": 1
        }
        ferramenta = "registrar_intencao"
        sem_telefone = executar_ferramenta(ferramenta, argumentos, telegram_chat_id)
        assert sem_telefone["sucesso"] is False
        assert "telefone" in sem_telefone["erro"]
        assert intencoes.consultar_intencoes(telegram_chat_id) == []
        assert executar_ferramenta(
            "atualizar_telefone", {"telefone": "83999999999"}, telegram_chat_id
        )["sucesso"] is True
        resultado = executar_ferramenta(ferramenta, argumentos, telegram_chat_id)
        assert resultado["sucesso"] is True
        return {
            "resposta": "Intenção registrada.",
            "historico": historico + [
                {"role": "user", "content": mensagem},
                {"role": "assistant", "content": "Intenção registrada."}
            ],
            "iteracoes": 1,
            "acoes": [{
                "ferramenta": ferramenta,
                "argumentos": argumentos,
                "resultado": resultado,
                "iteracao": 1
            }]
        }

    monkeypatch.setattr(routes, "executar_agente", agente_simulado)
    resposta = cliente_web.post(mensagens_url, json={"mensagem": "Quero registrar uma intenção."})
    assert resposta.status_code == 200
    execucoes = cliente_web.get(mensagens_url).get_json()["execucoes"]
    assert execucoes[0]["acoes"] == resposta.get_json()["acoes"]
    assert execucoes[0]["iteracoes"] == 1

    outra_url = f"/api/sessoes/{outra_sessao['id']}/mensagens"
    assert cliente_web.get(outra_url).get_json()["execucoes"] == []

    [intencao] = cliente_web.get(admin_url).get_json()["intencoes"]
    assert intencao["status"] == "pendente"
    assert intencao["cliente"] == sessao["cliente"]
    [numero] = intencao["assentos"]

    def situacao_assento():
        catalogo = cliente_web.get("/api/viagens").get_json()["viagens"]
        viagem = next(item for item in catalogo if item["id"] == intencao["viagem_id"])
        return next(assento["situacao"] for assento in viagem["assentos"]
                    if assento["numero"] == numero)

    assert situacao_assento() == "reservado"
    intencao_url = f"{admin_url}/{intencao['id']}"
    assert cliente_web.patch(intencao_url, json={"status": status}).status_code == 200
    assert cliente_web.patch(intencao_url, json={"status": status}).status_code == 409
    assert situacao_assento() == ("livre" if status == "cancelada" else "reservado")

    cliente_web.post(f"/api/sessoes/{sessao['id']}/limpar")
    assert cliente_web.get(mensagens_url).get_json()["execucoes"] == []

    [intencao] = cliente_web.get(admin_url).get_json()["intencoes"]
    assert intencao["status"] == status


def test_painel_administrativo_restrito_ao_endereco_local(cliente_web):
    url = "/api/admin/intencoes"
    assert cliente_web.get(url, base_url="http://outro-host.test").status_code == 403
    assert cliente_web.get(url, environ_overrides={"REMOTE_ADDR": "192.0.2.1"}).status_code == 403
    assert cliente_web.patch(f"{url}/1", json={"status": "pendente"}).status_code == 400
    assert cliente_web.patch(f"{url}/1", json={"status": "concluida"}).status_code == 404
