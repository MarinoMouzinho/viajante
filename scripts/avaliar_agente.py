"""Linha de base da Sprint 03. Execute com python -m scripts.avaliar_agente."""

import argparse
import json
import os
from pathlib import Path
from statistics import median, quantiles
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from app.agent.atividade_autonoma import executar_agente
from app.agent.modelo import obter_cliente, obter_modelo
from app.database.repositorios import inicializar_banco
from app.services import clientes, intencoes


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
    "rag_sem_fonte": (
        "A política da agência permite embarcar com cachorros-guia?",
        "consultar_documentacao", 0
    )
}


def executar_cenario(nome, repeticao):
    pergunta, ferramenta, total_esperado = CENARIOS[nome]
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
            try:
                resultado = executar_agente(pergunta, identidade)
            except Exception as erro:
                return {
                    "cenario": nome, "repeticao": repeticao,
                    "erro": type(erro).__name__,
                    "tempo_ate_falha_ms": round((perf_counter() - inicio) * 1000, 2)
                }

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
                "cenario": nome, "repeticao": repeticao,
                "pergunta": pergunta, "resposta": resultado["resposta"],
                "metricas": resultado["metricas"],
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
    resumo = {"falhas": sum("erro" in caso for caso in resultados)}
    for chave in ("tempo_total_ms", "tempo_llm_ms", "tokens_entrada", "tokens_saida",
                  "chamadas_llm", "chamadas_ferramentas"):
        amostra = [
            caso["metricas"][chave] for caso in resultados
            if "metricas" in caso and caso["metricas"][chave] is not None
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
    parser.add_argument("--timeout", type=float, default=15, help="Limite em segundos por chamada à Groq.")
    args = parser.parse_args()
    if args.repeticoes < 1:
        parser.error("--repeticoes deve ser positivo")
    if not 0 < args.timeout < float("inf"):
        parser.error("--timeout deve ser positivo e finito")

    modelo = obter_modelo()
    selecionados = args.cenario or list(CENARIOS)
    cliente = obter_cliente().with_options(timeout=args.timeout, max_retries=0)
    with patch("app.agent.modelo._cliente", cliente):
        resultados = [
            executar_cenario(nome, repeticao)
            for repeticao in range(1, args.repeticoes + 1)
            for nome in selecionados
        ]
    print(json.dumps({
        "versao": "agente_unico", "modelo": modelo,
        "timeout_llm_s": args.timeout, "retentativas_sdk": 0,
        "resumo": resumir(resultados), "resultados": resultados
    }, ensure_ascii=False, indent=2))
    return int(any("erro" in caso for caso in resultados))


if __name__ == "__main__":
    raise SystemExit(main())
