from ipaddress import ip_address
from urllib.parse import urlsplit

from flask import Blueprint, abort, jsonify, render_template, request

from app.database import repositorios
from app.agent import memoria
from app.services import demandas
from app.web import simulador

admin = Blueprint("admin", __name__)


@admin.before_request
def restringir_ao_simulador_local():
    try:
        origem_local = ip_address(request.remote_addr or "").is_loopback
        host_local = urlsplit(request.host_url).hostname in {
            "localhost", "127.0.0.1", "::1"
        }
    except ValueError:
        abort(403)

    if not origem_local or not host_local:
        abort(403)


@admin.get("/admin")
def painel():
    return render_template("admin.html")


@admin.get("/admin/demandas")
def painel_demandas():
    estado = request.args.get("estado", "todas")
    try:
        registros = demandas.listar_demandas(estado)
    except ValueError as erro:
        abort(400, description=str(erro))
    return render_template("demandas.html", demandas=registros, estado=estado)


@admin.get("/admin/chamados")
def painel_chamados():
    return render_template("chamados.html")


@admin.get("/api/admin/chamados")
def obter_chamados():
    chamados = repositorios.listar_chamados()
    for chamado in chamados:
        chamado["sessao_disponivel"] = bool(simulador.sessao_do_cliente(chamado["cliente_id"]))
    resposta = jsonify(chamados=chamados)
    resposta.cache_control.no_store = True
    return resposta


@admin.route("/api/admin/chamados/<int:chamado_id>", methods=["GET", "POST"])
def operar_chamado(chamado_id):
    if not 1 <= chamado_id <= 2**63 - 1:
        return jsonify(erro="Chamado não encontrado."), 404
    chamado = repositorios.obter_chamado(chamado_id)
    if chamado is None:
        return jsonify(erro="Chamado não encontrado."), 404
    sessao_id = simulador.sessao_do_cliente(chamado["cliente_id"])
    dados = request.get_json(silent=True) if request.method == "POST" else None
    acao = dados.get("acao") if isinstance(dados, dict) else None
    if not sessao_id:
        if acao == "encerrar" and repositorios.alterar_chamado(chamado_id, "encerrado"):
            return jsonify(sucesso=True)
        return jsonify(erro="A conversa não está mais disponível no simulador."), 409

    try:
        with simulador.operar_sessao(sessao_id):
            chamado = repositorios.obter_chamado(chamado_id)
            historico = memoria.obter_historico(sessao_id)
            if request.method == "GET":
                resposta = jsonify(estado=chamado["estado"], mensagens=simulador.mensagens_visiveis(historico))
                resposta.cache_control.no_store = True
                return resposta

            if acao in ("assumir", "encerrar"):
                estado = "em_atendimento" if acao == "assumir" else "encerrado"
                if not repositorios.alterar_chamado(chamado_id, estado):
                    return jsonify(erro="O chamado já mudou de estado."), 409
            elif acao == "responder":
                mensagem = dados.get("mensagem")
                if not isinstance(mensagem, str) or not 1 <= len(mensagem.strip()) <= 4000:
                    return jsonify(erro="Informe uma mensagem de até 4.000 caracteres."), 400
                if chamado["estado"] != "em_atendimento":
                    return jsonify(erro="Assuma o chamado antes de responder."), 409
                historico.append({
                    "role": "assistant", "name": "atendimento_humano", "content": mensagem.strip()
                })
                memoria.atualizar_historico(sessao_id, historico)
            else:
                return jsonify(erro="Ação inválida."), 400
        return jsonify(sucesso=True)
    except LookupError:
        return jsonify(erro="A conversa não está mais disponível no simulador."), 409


@admin.get("/api/admin/intencoes")
def listar_intencoes():
    resposta = jsonify(intencoes=repositorios.listar_intencoes_administracao())
    resposta.cache_control.no_store = True
    return resposta


@admin.patch("/api/admin/intencoes/<int:intencao_id>")
def atualizar_intencao(intencao_id):
    dados = request.get_json(silent=True)
    status = dados.get("status") if isinstance(dados, dict) else None
    if status not in ("concluida", "cancelada"):
        return jsonify(erro="Escolha confirmar ou cancelar a reserva."), 400
    if not 1 <= intencao_id <= 2**63 - 1:
        return jsonify(erro="Reserva não encontrada."), 404

    try:
        atualizado = repositorios.atualizar_intencao_pendente(intencao_id, status)
    except ValueError as erro:
        return jsonify(erro=str(erro)), 409
    if atualizado is None:
        return jsonify(erro="Reserva não encontrada."), 404
    if not atualizado:
        return jsonify(erro="Esta reserva já foi processada."), 409
    return jsonify(status=status)
