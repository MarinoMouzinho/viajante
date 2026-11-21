from types import SimpleNamespace
import pytest
from app.agent import atividade_autonoma

def criar_resposta(conteudo=None, tool_calls=None):
    """
    Simula uma resposta serializada do SDK Groq.
    """

    dados = {
        "role": "assistant",
        "content": conteudo
    }

    if tool_calls is not None:
        dados["tool_calls"] = tool_calls

    mensagem = SimpleNamespace(
        model_dump=lambda exclude_none=True: {
            chave: valor
            for chave, valor in dados.items()
            if valor is not None
        }
    )

    return SimpleNamespace(
        choices=[
            SimpleNamespace(message=mensagem)
        ]
    )


def criar_chamada_ferramenta(
    nome,
    argumentos,
    identificador="call_123"
):
    return {
        "id": identificador,
        "type": "function",
        "function": {
            "name": nome,
            "arguments": argumentos
        }
    }


def test_resposta_sem_ferramentas(monkeypatch):
    monkeypatch.setattr(
        atividade_autonoma,
        "gerar_resposta",
        lambda **kwargs: criar_resposta(
            conteudo="Olá! Como posso ajudar?"
        )
    )

    resultado = atividade_autonoma.executar_agente(
        mensagem="Olá!",
        telegram_chat_id="123456789"
    )

    assert resultado["resposta"] == "Olá! Como posso ajudar?"
    assert resultado["iteracoes"] == 0
    assert resultado["historico"][0]["role"] == "system"
    assert resultado["historico"][1]["role"] == "user"
    assert resultado["metricas"]["tokens_entrada"] is None
    assert resultado["metricas"]["chamadas_llm"] == 1


def test_execucao_de_ferramenta(monkeypatch):
    respostas = [
        criar_resposta(
            tool_calls=[
                criar_chamada_ferramenta(
                    "listar_viagens",
                    "{}"
                )
            ]
        ),
        criar_resposta(
            conteudo="Encontrei uma viagem disponível!"
        )
    ]

    chamadas_modelo = []
    chamadas_ferramenta = []
    respostas[0].usage = SimpleNamespace(prompt_tokens=100, completion_tokens=16)
    respostas[1].usage = SimpleNamespace(prompt_tokens=135, completion_tokens=20)

    def gerar_resposta(**kwargs):
        chamadas_modelo.append(kwargs)
        return respostas.pop(0)

    def executar_ferramenta(
        nome,
        argumentos,
        telegram_chat_id
    ):
        chamadas_ferramenta.append({
            "nome": nome,
            "argumentos": argumentos,
            "telegram_chat_id": telegram_chat_id
        })

        return {
            "sucesso": True,
            "dados": [{"id": "V001"}]
        }

    monkeypatch.setattr(
        atividade_autonoma,
        "gerar_resposta",
        gerar_resposta
    )

    monkeypatch.setattr(
        atividade_autonoma,
        "executar_ferramenta",
        executar_ferramenta
    )

    resultado = atividade_autonoma.executar_agente(
        mensagem="Quais viagens estão disponíveis?",
        telegram_chat_id="123456789"
    )

    assert resultado["resposta"] == (
        "Encontrei uma viagem disponível!"
    )

    assert resultado["iteracoes"] == 1
    metricas = resultado["metricas"]
    assert metricas["chamadas_llm"] == 2
    assert metricas["chamadas_ferramentas"] == 1
    assert metricas["tokens_entrada"] == 235
    assert metricas["tokens_saida"] == 36
    assert metricas["tempo_total_ms"] >= metricas["tempo_llm_ms"] >= 0

    assert chamadas_ferramenta[0]["nome"] == "listar_viagens"
    assert chamadas_ferramenta[0]["telegram_chat_id"] == "123456789"

    historico = resultado["historico"]

    assert historico[2]["role"] == "assistant"
    assert historico[3]["role"] == "tool"
    assert historico[3]["tool_call_id"] == "call_123"
    assert historico[4]["role"] == "assistant"

    assert len(chamadas_modelo) == 2


def test_identidade_autenticada_nao_e_substituida(
    monkeypatch
):
    chamadas = []

    resposta = criar_resposta(
        tool_calls=[
            criar_chamada_ferramenta(
                "consultar_intencoes",
                '{"telegram_chat_id": "999999999"}'
            )
        ]
    )

    respostas = [
        resposta,
        criar_resposta(conteudo="Você não possui intenções.")
    ]

    monkeypatch.setattr(
        atividade_autonoma,
        "gerar_resposta",
        lambda **kwargs: respostas.pop(0)
    )

    def executar_ferramenta(
        nome,
        argumentos,
        telegram_chat_id
    ):
        chamadas.append(telegram_chat_id)
        return {"sucesso": True, "dados": []}

    monkeypatch.setattr(
        atividade_autonoma,
        "executar_ferramenta",
        executar_ferramenta
    )

    atividade_autonoma.executar_agente(
        mensagem="Consulte minhas intenções.",
        telegram_chat_id="123456789"
    )

    assert chamadas == ["123456789"]


def test_limite_de_iteracoes(monkeypatch):
    chamadas_ferramenta = []
    chamadas_modelo = []

    resposta = criar_resposta(
        tool_calls=[
            criar_chamada_ferramenta(
                "listar_viagens",
                "{}"
            )
        ]
    )

    def gerar_resposta(**kwargs):
        chamadas_modelo.append(kwargs)
        return resposta

    def executar_ferramenta(**kwargs):
        chamadas_ferramenta.append(kwargs)
        return {"sucesso": True, "dados": []}

    monkeypatch.setattr(
        atividade_autonoma,
        "gerar_resposta",
        gerar_resposta
    )

    monkeypatch.setattr(
        atividade_autonoma,
        "executar_ferramenta",
        executar_ferramenta
    )

    resultado = atividade_autonoma.executar_agente(
        mensagem="Consulte as viagens.",
        telegram_chat_id="123456789",
        max_iteracoes=1
    )

    assert resultado["limite_atingido"] is True
    assert resultado["iteracoes"] == 1
    assert len(chamadas_ferramenta) == 1
    assert len(chamadas_modelo) == 2
    assert resultado["historico"][-2]["role"] == "tool"
    assert resultado["historico"][-1] == {
        "role": "assistant",
        "content": resultado["resposta"]
    }


def test_argumentos_invalidos_sao_devolvidos_ao_modelo(monkeypatch):
    respostas = iter([
        criar_resposta(
            tool_calls=[criar_chamada_ferramenta("listar_viagens", "{")]
        ),
        criar_resposta(conteudo="Posso tentar de novo.")
    ])
    monkeypatch.setattr(
        atividade_autonoma, "gerar_resposta", lambda **kwargs: next(respostas)
    )

    resultado = atividade_autonoma.executar_agente("Liste as viagens.", "123")

    assert resultado["resposta"] == "Posso tentar de novo."
    assert resultado["acoes"][0]["argumentos"] == "{"
    assert resultado["acoes"][0]["resultado"]["sucesso"] is False
    assert resultado["historico"][-2]["role"] == "tool"


def test_historico_anterior_e_preservado(monkeypatch):
    historico = [
        {
            "role": "system",
            "content": "Instruções anteriores."
        },
        {
            "role": "user",
            "content": "Olá!"
        },
        {
            "role": "assistant",
            "content": "Olá, como posso ajudar?"
        }
    ]

    monkeypatch.setattr(
        atividade_autonoma,
        "gerar_resposta",
        lambda **kwargs: criar_resposta(
            conteudo="Posso ajudar com viagens."
        )
    )

    resultado = atividade_autonoma.executar_agente(
        mensagem="Quero consultar viagens.",
        telegram_chat_id="123456789",
        historico=historico
    )

    assert resultado["historico"][0]["content"] == (
        "Instruções anteriores."
    )

    assert resultado["historico"][1]["content"] == "Olá!"

    assert resultado["historico"][-1]["content"] == (
        "Posso ajudar com viagens."
    )

    assert len(historico) == 3


def test_rejeitar_mensagem_vazia():
    with pytest.raises(ValueError):
        atividade_autonoma.executar_agente(
            mensagem=" ",
            telegram_chat_id="123456789"
        )


def test_rejeitar_identidade_vazia():
    with pytest.raises(ValueError):
        atividade_autonoma.executar_agente(
            mensagem="Olá",
            telegram_chat_id=""
        )


def test_rejeitar_limite_invalido():
    with pytest.raises(ValueError):
        atividade_autonoma.executar_agente(
            mensagem="Olá",
            telegram_chat_id="123456789",
            max_iteracoes=0
        )


def test_contexto_reduzido_preserva_turnos_completos_e_historico(monkeypatch):
    sistema = {"role": "system", "content": "Instruções"}
    historico = [sistema]
    for indice in range(3):
        historico.extend([
            {"role": "user", "content": f"Pergunta {indice}"},
            {"role": "assistant", "tool_calls": [
                criar_chamada_ferramenta("listar_viagens", "{}", f"call_{indice}")
            ]},
            {"role": "tool", "tool_call_id": f"call_{indice}", "content": "{}"},
            {"role": "assistant", "content": f"Resposta {indice}"}
        ])

    chamadas = []

    def responder(**kwargs):
        chamadas.append(kwargs)
        return criar_resposta(conteudo="Consultei a política de bagagem.")

    monkeypatch.setattr(atividade_autonoma, "gerar_resposta", responder)
    resultado = atividade_autonoma.executar_agente(
        "Qual é o limite de bagagem?", "123", historico,
        telefone_cadastrado=True, modo_reduzido=True
    )

    [entrada] = chamadas
    mensagens = entrada["mensagens"]
    assert "telefone cadastrado" in mensagens[0]["content"]
    assert mensagens[1:-1] == historico[5:]
    assert resultado["historico"][:len(historico)] == historico
    assert [item["function"]["name"] for item in entrada["ferramentas"]] == [
        "abrir_chamado", "consultar_documentacao"
    ]


def test_contexto_reduzido_mantem_ferramentas_em_pedido_ambiguo(monkeypatch):
    def responder(mensagens, ferramentas):
        assert ferramentas == atividade_autonoma.FERRAMENTAS
        return criar_resposta(conteudo="Posso ajudar.")

    monkeypatch.setattr(atividade_autonoma, "gerar_resposta", responder)
    atividade_autonoma.executar_agente(
        "E para esse mesmo?", "123", modo_reduzido=True
    )


def test_formata_tabela_em_lista_na_resposta_e_no_historico(monkeypatch):
    tabela = (
        "Assentos disponíveis\n\n"
        "| Número | Posição |\n"
        "| ---: | :--- |\n"
        "| 4 | janela |\n"
        "| 6 | corredor |\n\n"
        "Quer reservar?"
    )
    monkeypatch.setattr(
        atividade_autonoma, "gerar_resposta",
        lambda **_: criar_resposta(conteudo=tabela)
    )

    resultado = atividade_autonoma.executar_agente("Quais estão livres?", "123")

    esperado = (
        "Assentos disponíveis\n\n"
        "- Número: 4 · Posição: janela\n"
        "- Número: 6 · Posição: corredor\n\n"
        "Quer reservar?"
    )
    assert resultado["resposta"] == esperado
    assert resultado["historico"][-1]["content"] == esperado
