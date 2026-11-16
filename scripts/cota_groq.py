"""Controle de cota exclusivo do benchmark."""

import re
from math import isfinite
from time import perf_counter, sleep

from groq import RateLimitError

PARCELA = re.compile(r"(\d+(?:\.\d+)?)(ms|d|h|m|s)")
UNIDADES = {"d": 86400, "h": 3600, "m": 60, "s": 1, "ms": 0.001}


def segundos(valor):
    if not valor:
        return None
    try:
        tempo = float(valor)
    except ValueError:
        parcelas = PARCELA.findall(valor)
        if "".join(numero + unidade for numero, unidade in parcelas) != valor:
            return None
        tempo = sum(float(numero) * UNIDADES[unidade] for numero, unidade in parcelas)
    return tempo if isfinite(tempo) and tempo >= 0 else None


class ControleCota:
    def __init__(self, criar_resposta, margem_tokens, max_espera):
        self.criar_resposta = criar_resposta
        self.margem_tokens = margem_tokens
        self.max_espera = max_espera
        self.proxima_chamada = 0.0
        self.espera_ms = 0.0
        self.tentativas_429 = 0
        self.esperas_por_chamada = []

    def _esperar(self, duracao):
        inicio = perf_counter()
        sleep(duracao)
        self.espera_ms += (perf_counter() - inicio) * 1000

    def create(self, **parametros):
        inicio_espera = self.espera_ms
        espera = max(0.0, self.proxima_chamada - perf_counter())
        if espera > self.max_espera:
            espera = 0.0
        if espera:
            self._esperar(espera)

        disponivel = self.max_espera - espera
        for tentativa in range(3):
            try:
                resposta = self.criar_resposta(**parametros)
            except RateLimitError as erro:
                self.tentativas_429 += 1
                cabecalhos = erro.response.headers
                pausa = segundos(cabecalhos.get("retry-after"))
                if pausa is None and cabecalhos.get("x-ratelimit-remaining-requests") != "0":
                    pausa = segundos(cabecalhos.get("x-ratelimit-reset-tokens"))
                if pausa is None or tentativa == 2 or pausa + 0.1 > disponivel:
                    raise
                self._esperar(pausa + 0.1)
                disponivel -= pausa + 0.1
                continue

            cabecalhos = resposta.headers
            restantes = cabecalhos.get("x-ratelimit-remaining-tokens", "")
            reset = segundos(cabecalhos.get("x-ratelimit-reset-tokens"))
            if restantes.isdecimal() and int(restantes) < self.margem_tokens and reset:
                self.proxima_chamada = perf_counter() + reset + 0.1
            else:
                self.proxima_chamada = 0.0
            resultado = resposta.parse()
            self.esperas_por_chamada.append(self.espera_ms - inicio_espera)
            return resultado
