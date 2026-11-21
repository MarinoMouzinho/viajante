import json
import re
from time import perf_counter

from app.agent.contexto import criar_mensagem_sistema
from app.agent.contexto_reduzido import reduzir_historico, selecionar_ferramentas
from app.agent.tools import FERRAMENTAS, executar_ferramenta
from app.agent.modelo import gerar_resposta

TABELA_MARKDOWN = re.compile(
    r"(?m)^([^\n]*\|[^\n]*)\n"
    r"(?=[^\n]*\|)[ \t]*\|?[ \t]*:?-{3,}:?[ \t]*(?:\|[ \t]*:?-{3,}:?[ \t]*)*\|?[ \t]*"
    r"(?=\n|$)((?:\n[^\n]*\|[^\n]*)*)"
)


def _tabelas_em_listas(conteudo: str) -> str:
    def converter(tabela):
        titulos = tabela[1].strip().strip("|").split("|")
        itens = []
        for linha in tabela[2].strip().splitlines():
            valores = linha.strip().strip("|").split("|")
            campos = [
                f"{titulo.strip()}: {valor.strip()}"
                for titulo, valor in zip(titulos, valores)
                if valor.strip()
            ]
            if campos:
                itens.append("- " + " · ".join(campos))
        return "\n".join(itens) or " · ".join(titulo.strip() for titulo in titulos)

    return TABELA_MARKDOWN.sub(converter, conteudo)


def executar_agente(
    mensagem: str,
    telegram_chat_id: str,
    historico: list | None = None,
    max_iteracoes: int = 5,
    *,
    telefone_cadastrado: bool | None = None,
    modo_reduzido: bool = False
) -> dict:
    """
    Executa o ciclo do agente Viajante.
    """

    if not isinstance(mensagem, str) or not mensagem.strip():
        raise ValueError("A mensagem não pode estar vazia.")

    if (
        not isinstance(telegram_chat_id, str)
        or not telegram_chat_id.strip()
    ):
        raise ValueError("A identidade do cliente é obrigatória.")

    if (
        not isinstance(max_iteracoes, int)
        or isinstance(max_iteracoes, bool)
        or max_iteracoes < 1
    ):
        raise ValueError("O limite de iterações deve ser um inteiro positivo.")

    if historico is None:
        mensagens = [criar_mensagem_sistema()]
    elif isinstance(historico, list):
        mensagens = historico.copy()
    else:
        raise ValueError("O histórico deve ser uma lista.")

    if not mensagens or mensagens[0].get("role") != "system":
        mensagens.insert(0, criar_mensagem_sistema())

    mensagens.append({
        "role": "user",
        "content": mensagem.strip()
    })

    iteracoes = 0
    acoes = []
    inicio = perf_counter()
    chamadas_llm = []
    ferramentas = selecionar_ferramentas(mensagem) if modo_reduzido else FERRAMENTAS

    def metricas():
        uso_disponivel = all(chamada["tokens_entrada"] is not None
                             and chamada["tokens_saida"] is not None
                             for chamada in chamadas_llm)
        return {
            "tempo_total_ms": round((perf_counter() - inicio) * 1000, 2),
            "tempo_llm_ms": round(sum(chamada["tempo_ms"] for chamada in chamadas_llm), 2),
            "tokens_entrada": sum(c["tokens_entrada"] for c in chamadas_llm) if uso_disponivel else None,
            "tokens_saida": sum(c["tokens_saida"] for c in chamadas_llm) if uso_disponivel else None,
            "chamadas_llm": len(chamadas_llm),
            "chamadas_ferramentas": len(acoes),
            "detalhes_llm": chamadas_llm
        }

    for rodada in range(max_iteracoes + 1):

        entrada = reduzir_historico(mensagens) if modo_reduzido else mensagens
        if telefone_cadastrado is not None:
            situacao = (
                "O cliente já tem telefone cadastrado. Prossiga sem pedir o número novamente."
                if telefone_cadastrado
                else "O cliente ainda não tem telefone cadastrado. Solicite-o somente se necessário."
            )
            sistema = {**entrada[0], "content": f"{entrada[0]['content']}\n\n{situacao}"}
            entrada = [sistema, *entrada[1:]]
        inicio_llm = perf_counter()
        resposta = gerar_resposta(
            mensagens=entrada,
            ferramentas=ferramentas
        )
        duracao_llm = (perf_counter() - inicio_llm) * 1000
        uso = getattr(resposta, "usage", None)
        chamadas_llm.append({
            "tempo_ms": duracao_llm,
            "tokens_entrada": getattr(uso, "prompt_tokens", None),
            "tokens_saida": getattr(uso, "completion_tokens", None)
        })

        mensagem_assistente = resposta.choices[0].message

        mensagem_assistente = mensagem_assistente.model_dump(
            exclude_none=True
        )
        conteudo = mensagem_assistente.get("content")
        if conteudo:
            mensagem_assistente["content"] = _tabelas_em_listas(conteudo)

        chamadas = mensagem_assistente.get("tool_calls")

        if not chamadas:
            mensagens.append(mensagem_assistente)
            conteudo = mensagem_assistente.get("content")

            return {
                "resposta": conteudo or "",
                "historico": mensagens,
                "iteracoes": iteracoes,
                "acoes": acoes,
                "metricas": metricas()
            }

        if rodada == max_iteracoes:
            aviso = (
                "Não consegui concluir sua solicitação neste momento. "
                "Por favor, tente novamente ou solicite atendimento humano."
            )
            mensagens.append({"role": "assistant", "content": aviso})
            return {
                "resposta": aviso,
                "historico": mensagens,
                "iteracoes": iteracoes,
                "limite_atingido": True,
                "acoes": acoes,
                "metricas": metricas()
            }

        mensagens.append(mensagem_assistente)
        iteracoes += 1
        chamado_aberto = None
        solicitou_chamado = any(
            chamada["function"]["name"] == "abrir_chamado" for chamada in chamadas
        )

        for chamada in chamadas:

            nome_ferramenta = chamada["function"]["name"]
            argumentos = chamada["function"]["arguments"]

            if solicitou_chamado and nome_ferramenta != "abrir_chamado":
                resultado = {"sucesso": False, "erro": "Atendimento humano priorizado neste turno."}
            else:
                resultado = executar_ferramenta(
                    nome=nome_ferramenta,
                    argumentos=argumentos,
                    telegram_chat_id=telegram_chat_id
                )
            if nome_ferramenta == "abrir_chamado" and resultado["sucesso"]:
                chamado_aberto = resultado["dados"]["id"]
            if nome_ferramenta == "atualizar_telefone" and resultado["sucesso"]:
                telefone_cadastrado = True

            argumentos_registrados = argumentos
            if isinstance(argumentos, str):
                try:
                    argumentos_registrados = json.loads(argumentos)
                except json.JSONDecodeError:
                    pass

            acoes.append({
                "ferramenta": nome_ferramenta,
                "argumentos": argumentos_registrados,
                "resultado": resultado,
                "iteracao": iteracoes
            })

            conteudo_resultado = json.dumps(
                resultado,
                ensure_ascii=False,
                default=str
            )

            mensagens.append({
                "role": "tool",
                "tool_call_id": chamada["id"],
                "name": nome_ferramenta,
                "content": conteudo_resultado
            })

        if chamado_aberto is not None:
            aviso = f"Abri o chamado #{chamado_aberto}. Aguarde um atendente assumir esta conversa."
            mensagens.append({"role": "assistant", "content": aviso})
            return {
                "resposta": aviso, "historico": mensagens, "iteracoes": iteracoes,
                "acoes": acoes, "metricas": metricas()
            }

    return {
        "resposta": (
            "Não foi possível concluir sua solicitação. "
            "Tente novamente mais tarde."
        ),
        "historico": mensagens,
        "iteracoes": iteracoes,
        "limite_atingido": True,
        "acoes": acoes,
        "metricas": metricas()
    }
