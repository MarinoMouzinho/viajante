from ipaddress import ip_address
from urllib.parse import urlsplit

from flask import Blueprint, abort, jsonify, render_template, request

from app.database import repositorios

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
