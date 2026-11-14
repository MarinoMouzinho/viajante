from flask import Blueprint, current_app, jsonify, render_template, request
from app.agent import memoria
from app.agent.atividade_autonoma import executar_agente
from app.services import clientes, viagens
from app.web import simulador

web = Blueprint("web", __name__)

@web.route("/")
def index():
    return render_template("index.html")


@web.get("/api/viagens")
def obter_viagens():
    resposta = jsonify(viagens=viagens.com_disponibilidade_atual(viagens.carregar_viagens()))
    resposta.cache_control.no_store = True
    return resposta

@web.route("/api/sessoes", methods=["GET"])
def obter_sessoes():
    return jsonify({
        "sucesso": True,
        "sessoes": simulador.listar_sessoes()
    })

@web.route("/api/sessoes", methods=["POST"])
def criar_sessao():
    try:
        sessao = simulador.criar_sessao()
    except Exception:
        current_app.logger.exception("Falha ao criar sessão do simulador")
        return jsonify({
            "sucesso": False,
            "erro": "Não foi possível criar a sessão."
        }), 500
    return jsonify({
        "sucesso": True,
        "sessao": sessao
    }), 201

@web.route("/api/sessoes/<sessao_id>", methods=["GET"])
def obter_sessao(sessao_id):
    try:
        sessao = simulador.buscar_sessao(sessao_id)
        return jsonify({
            "sucesso": True,
            "sessao": sessao
        })
    except (ValueError, LookupError) as erro:
        return jsonify({
            "sucesso": False,
            "erro": str(erro)
        }), 404

@web.route("/api/sessoes/<sessao_id>", methods=["DELETE"])
def encerrar_sessao(sessao_id):
    try:
        simulador.encerrar_sessao(sessao_id)
        return jsonify({
            "sucesso": True,
            "mensagem": "Sessão encerrada."
        })
    except (ValueError, LookupError) as erro:
        return jsonify({
            "sucesso": False,
            "erro": str(erro)
        }), 404


@web.route("/api/sessoes/<sessao_id>/limpar", methods=["POST"])
def limpar_sessao(sessao_id):
    try:
        simulador.limpar_sessao(sessao_id)
        return jsonify({
            "sucesso": True,
            "mensagem": "Histórico da sessão limpo."
        })
    except (ValueError, LookupError) as erro:
        return jsonify({
            "sucesso": False,
            "erro": str(erro)
        }), 404


@web.route("/api/sessoes/<sessao_id>/mensagens", methods=["GET"])
def obter_mensagens(sessao_id):
    try:
        with simulador.operar_sessao(sessao_id) as sessao:
            historico = memoria.obter_historico(sessao_id)
            execucoes = sessao["execucoes"].copy()

        mensagens = [
            {
                "role": mensagem["role"],
                "content": mensagem["content"]
            }
            for mensagem in historico
            if mensagem.get("role") in ("user", "assistant")
            and mensagem.get("content")
        ]

        return jsonify({
            "sucesso": True,
            "mensagens": mensagens,
            "execucoes": execucoes
        })

    except (ValueError, LookupError) as erro:
        return jsonify({
            "sucesso": False,
            "erro": str(erro)
        }), 404


@web.route("/api/sessoes/<sessao_id>/mensagens", methods=["POST"])
def enviar_mensagem(sessao_id):
    try:
        simulador.buscar_sessao(sessao_id)
        dados = request.get_json(silent=True)

        if not isinstance(dados, dict):
            return jsonify({
                "sucesso": False,
                "erro": "O corpo da requisição deve ser um objeto JSON."
            }), 400

        mensagem = dados.get("mensagem")

        if not isinstance(mensagem, str) or not mensagem.strip():
            return jsonify({
                "sucesso": False,
                "erro": "Digite uma mensagem antes de enviar."
            }), 400

        with simulador.operar_sessao(sessao_id) as sessao:
            historico = memoria.obter_historico(sessao_id)
            identidade = sessao["telegram_chat_id"]
            cliente = clientes.buscar_cliente(identidade)

            resultado = executar_agente(
                mensagem=mensagem,
                telegram_chat_id=identidade,
                historico=historico,
                telefone_cadastrado=bool(cliente and cliente["telefone"])
            )

            memoria.atualizar_historico(sessao_id, resultado["historico"])
            execucao = {
                "mensagem": mensagem.strip(),
                "iteracoes": resultado["iteracoes"],
                "acoes": resultado.get("acoes", []),
                "limite_atingido": resultado.get("limite_atingido", False),
                "metricas": resultado.get("metricas")
            }
            sessao["execucoes"].append(execucao)

        return jsonify({
            "sucesso": True,
            "resposta": resultado["resposta"],
            "iteracoes": execucao["iteracoes"],
            "acoes": execucao["acoes"],
            "limite_atingido": execucao["limite_atingido"],
            "metricas": execucao["metricas"]
        })

    except LookupError as erro:
        return jsonify({
            "sucesso": False,
            "erro": str(erro)
        }), 404

    except ValueError as erro:
        return jsonify({
            "sucesso": False,
            "erro": str(erro)
        }), 400

    except Exception:
        current_app.logger.exception("Falha ao processar mensagem do simulador")

        return jsonify({
            "sucesso": False,
            "erro": "Não foi possível processar a mensagem."
        }), 500
