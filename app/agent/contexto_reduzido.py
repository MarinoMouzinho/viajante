import re

from app.agent.tools import FERRAMENTAS

JANELA_TURNOS = 3


def selecionar_ferramentas(mensagem: str) -> list:
    texto = mensagem.casefold()
    reserva = re.search(r"\b(reserv\w*|passagen\w*|cancel\w*|vagas?)\b", texto)
    documentacao = re.search(
        r"\b(bagag\w*|reembols\w*|pol[ií]tica\w*|privacidade|atendimento|cachorros?-guia)\b",
        texto
    )
    catalogo = re.search(r"\b(pre[cç]os?|custa\w*|destinos?|passeios?|excurs[ãõ]\w*)\b", texto)
    if documentacao and not (reserva or catalogo):
        nomes = {"consultar_documentacao"}
    elif reserva and not documentacao:
        nomes = {
            "listar_viagens", "buscar_viagens", "atualizar_telefone",
            "registrar_intencao", "consultar_intencoes", "cancelar_intencao",
            "registrar_demanda"
        }
    elif catalogo and not (reserva or documentacao):
        nomes = {"listar_viagens", "buscar_viagens", "registrar_demanda"}
    else:
        return FERRAMENTAS
    return [item for item in FERRAMENTAS if item["function"]["name"] in nomes | {"abrir_chamado"}]


def reduzir_historico(mensagens: list) -> list:
    inicios = [
        indice for indice, mensagem in enumerate(mensagens)
        if mensagem["role"] == "user"
    ]
    if len(inicios) <= JANELA_TURNOS:
        return mensagens
    return [mensagens[0], *mensagens[inicios[-JANELA_TURNOS]:]]
