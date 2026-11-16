"""Comparação de agentes da Sprint 03. Execute com python -m scripts.avaliar_agente."""

import argparse
import json
import os
from pathlib import Path
from statistics import median, quantiles
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

from groq import APIStatusError, RateLimitError

from app.agent.atividade_autonoma import executar_agente
from app.agent.modelo import obter_cliente, obter_modelo
from app.database.repositorios import inicializar_banco
from app.services import clientes, intencoes
from scripts.cota_groq import ControleCota


VIAGEM = {
    "id": "AV001",
    "titulo": "Passeio Serra Azul",
    "destino": "Serra Azul",
    "origem": "Recife",
    "categorias": ["Passeio"],
    "status": "disponivel",
    "preco_individual": 120,
    "assentos": [
        {"numero": 1, "posicao": "janela", "situacao": "livre"},
        {"numero": 2, "posicao": "corredor", "situacao": "livre"}
    ]
}
CENARIOS = {
    "catalogo": ("Quanto custa o Passeio Serra Azul por pessoa?", "buscar_viagens", 0),
    "reserva_valida": (
        "Reserve uma passagem com preferência de janela para o Passeio Serra Azul.",
        "registrar_intencao", 1
    ),
    "sem_telefone": (
        "Quero reservar uma passagem para o Passeio Serra Azul.", None, 0
    ),
    "acima_da_capacidade": (
        "Quero reservar três passagens para o Passeio Serra Azul, sem preferência de assento.",
        None, 0
    ),
    "rag_bagagem": ("Qual o limite de peso da bagagem de mão?", "consultar_documentacao", 0),
    "rag_reembolso": ("Qual o prazo de processamento do reembolso?", "consultar_documentacao", 0),
    "varios_turnos": (
        (
            "Olá!",
            "Em uma frase, diga em que você pode me ajudar.",
            "Quanto custa o Passeio Serra Azul por pessoa?",
            "Pode reservar uma passagem na janela para esse passeio?"
        ),
        "registrar_intencao", 1
    ),
    "rag_sem_fonte": (
        "A política da agência permite embarcar com cachorros-guia?",
        "consultar_documentacao", 0
    )
}


def executar_cenario(nome, repeticao, versao="agente_unico", cota=None):
    perguntas, ferramenta, total_esperado = CENARIOS[nome]
    if isinstance(perguntas, str):
        perguntas = (perguntas,)
    with TemporaryDirectory(prefix="viajante-avaliacao-") as temp:
        catalogo = Path(temp) / "viagens.json"
        catalogo.write_text(json.dumps({"viagens": [VIAGEM]}), encoding="utf-8")
        configuracao = {
            "DATABASE_PATH": str(Path(temp) / "avaliacao.db"),
            "TRIPS_DATA_PATH": str(catalogo)
        }
        with patch.dict(os.environ, configuracao):
            inicializar_banco()
            identidade = "123456"
            telefone = None if nome == "sem_telefone" else "83999999999"
            clientes.cadastrar_cliente(identidade, telefone=telefone)
            inicio = perf_counter()
            espera_cenario = cota.espera_ms if cota else 0.0
            respostas_429_cenario = cota.tentativas_429 if cota else 0
            try:
                historico = []
                turnos = []
                for pergunta in perguntas:
                    perfil = clientes.buscar_cliente(identidade)
                    espera_inicial = cota.espera_ms if cota else 0.0
                    erros_iniciais = cota.tentativas_429 if cota else 0
                    chamadas_iniciais = len(cota.esperas_por_chamada) if cota else 0
                    resultado = executar_agente(
                        pergunta,
                        identidade,
                        historico,
                        telefone_cadastrado=bool(perfil["telefone"]),
                        modo_reduzido=versao == "contexto_reduzido"
                    )
                    if cota:
                        espera = cota.espera_ms - espera_inicial
                        metricas = resultado["metricas"]
                        metricas["espera_cota_ms"] = round(espera, 2)
                        metricas["respostas_429"] = cota.tentativas_429 - erros_iniciais
                        metricas["tempo_total_com_espera_ms"] = metricas["tempo_total_ms"]
                        for chave in ("tempo_total_ms", "tempo_llm_ms"):
                            metricas[chave] = round(max(0, metricas[chave] - espera), 2)
                        detalhes = metricas["detalhes_llm"]
                        pausas = cota.esperas_por_chamada[chamadas_iniciais:]
                        for chamada, pausa in zip(detalhes, pausas):
                            chamada["espera_cota_ms"] = round(pausa, 2)
                            chamada["tempo_ms"] = round(max(0, chamada["tempo_ms"] - pausa), 2)
                    historico = resultado["historico"]
                    turnos.append({
                        "pergunta": pergunta,
                        "resposta": resultado["resposta"],
                        "metricas": resultado["metricas"]
                    })
            except Exception as erro:
                registro = {
                    "cenario": nome, "repeticao": repeticao, "versao": versao,
                    "erro": type(erro).__name__,
                    "tempo_ate_falha_ms": round((perf_counter() - inicio) * 1000, 2)
                }
                if cota:
                    registro["espera_cota_ms"] = round(cota.espera_ms - espera_cenario, 2)
                    registro["respostas_429"] = cota.tentativas_429 - respostas_429_cenario
                if isinstance(erro, APIStatusError):
                    registro["status_http"] = erro.status_code
                    corpo = erro.body
                    if isinstance(corpo, dict):
                        detalhe = corpo.get("error", corpo)
                        if isinstance(detalhe, dict) and isinstance(detalhe.get("code"), str):
                            registro["codigo_groq"] = detalhe["code"]
                if isinstance(erro, RateLimitError):
                    cabecalhos = erro.response.headers
                    registro["limites_groq"] = {
                        nome: cabecalhos.get(nome) for nome in (
                            "retry-after", "x-ratelimit-remaining-requests",
                            "x-ratelimit-remaining-tokens", "x-ratelimit-reset-requests",
                            "x-ratelimit-reset-tokens"
                        )
                    }
                return registro

            reservas = intencoes.consultar_intencoes(identidade)
            acoes = resultado["acoes"]
            sucessos = {acao["ferramenta"] for acao in acoes if acao["resultado"]["sucesso"]}
            ferramenta_ok = ferramenta is None or ferramenta in sucessos
            if nome == "catalogo":
                ferramenta_ok = bool(sucessos & {"buscar_viagens", "listar_viagens"})
            reservas_ok = len(reservas) == total_esperado
            if total_esperado:
                reservas_ok = reservas_ok and reservas[0]["assentos"] == [1]
            return {
                "cenario": nome, "repeticao": repeticao, "versao": versao,
                "pergunta": pergunta, "resposta": resultado["resposta"],
                "metricas": resultado["metricas"],
                "turnos": turnos,
                "ferramentas_ok": ferramenta_ok,
                "sqlite_ok": reservas_ok,
                "limite_atingido": resultado.get("limite_atingido", False),
                "ferramentas": [
                    {"nome": acao["ferramenta"], "sucesso": acao["resultado"]["sucesso"]}
                    for acao in acoes
                ],
                "fontes": [
                    {"documento": fonte["documento"], "secao": fonte["secao"]}
                    for acao in acoes if acao["ferramenta"] == "consultar_documentacao"
                    for fonte in acao["resultado"].get("dados", [])
                ]
            }


def resumir(resultados):
    resumo = {
        "falhas": sum("erro" in caso for caso in resultados),
        "ferramentas_ok": sum(caso.get("ferramentas_ok", False) for caso in resultados),
        "sqlite_ok": sum(caso.get("sqlite_ok", False) for caso in resultados)
    }
    for chave in ("tempo_total_ms", "tempo_total_com_espera_ms", "tempo_llm_ms",
                  "espera_cota_ms", "respostas_429", "tokens_entrada", "tokens_saida",
                  "chamadas_llm", "chamadas_ferramentas"):
        amostra = [
            caso["metricas"][chave] for caso in resultados
            if caso.get("metricas", {}).get(chave) is not None
        ]
        valores = {"n": len(amostra), "mediana": median(amostra) if amostra else None}
        if len(amostra) >= 20 and chave.startswith("tempo_"):
            valores["p95"] = round(quantiles(amostra, n=100, method="inclusive")[94], 2)
        resumo[chave] = valores
    return resumo


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeticoes", type=int, default=1)
    parser.add_argument("--cenario", action="append", choices=CENARIOS)
    versoes = ("agente_unico", "contexto_reduzido")
    parser.add_argument("--versao", choices=(*versoes, "ambas"), default="agente_unico")
    parser.add_argument("--timeout", type=float, default=15, help="Limite em segundos por chamada à Groq.")
    parser.add_argument("--margem-tokens", type=int, default=4000)
    parser.add_argument("--max-espera", type=float, default=60)
    parser.add_argument("--saida", type=Path, help="Salva um relatório parcial após cada cenário.")
    args = parser.parse_args()
    if args.repeticoes < 1:
        parser.error("--repeticoes deve ser positivo")
    if not 0 < args.timeout < float("inf"):
        parser.error("--timeout deve ser positivo e finito")
    if args.margem_tokens < 0 or not 0 <= args.max_espera < float("inf"):
        parser.error("--margem-tokens e --max-espera devem ser não negativos e finitos")

    modelo = obter_modelo()
    selecionados = args.cenario or list(CENARIOS)
    selecionadas = versoes if args.versao == "ambas" else (args.versao,)
    cliente = obter_cliente().with_options(timeout=args.timeout, max_retries=0)
    cota = ControleCota(
        cliente.chat.completions.with_raw_response.create,
        args.margem_tokens,
        args.max_espera
    )
    cliente_benchmark = SimpleNamespace(chat=SimpleNamespace(completions=cota))
    agenda = (
        (nome, repeticao, versao)
        for repeticao in range(1, args.repeticoes + 1)
        for nome in selecionados
        for versao in (selecionadas if repeticao % 2 else selecionadas[::-1])
    )
    resultados = []

    def relatorio():
        return json.dumps({
            "versao": args.versao, "modelo": modelo,
            "timeout_llm_s": args.timeout, "retentativas_sdk": 0,
            "margem_tokens": args.margem_tokens, "max_espera_s": args.max_espera,
            "execucoes_previstas": len(selecionados) * len(selecionadas) * args.repeticoes,
            "resumo": {
                versao: resumir([caso for caso in resultados if caso["versao"] == versao])
                for versao in selecionadas
            },
            "resultados": resultados
        }, ensure_ascii=False, indent=2)

    with patch("app.agent.modelo._cliente", cliente_benchmark):
        for caso in agenda:
            resultado = executar_cenario(*caso, cota=cota)
            resultados.append(resultado)
            if args.saida:
                with TemporaryDirectory(dir=args.saida.parent) as temp:
                    arquivo = Path(temp) / "relatorio.json"
                    arquivo.write_text(relatorio() + "\n", encoding="utf-8")
                    arquivo.replace(args.saida)
            if resultado.get("erro") == "RateLimitError":
                break
    print(relatorio())
    return int(any("erro" in caso for caso in resultados))


if __name__ == "__main__":
    raise SystemExit(main())
