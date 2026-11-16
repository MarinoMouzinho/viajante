from types import SimpleNamespace

import httpx
import pytest
from groq import RateLimitError

from scripts import cota_groq


@pytest.fixture
def relogio(monkeypatch):
    esperas = []
    monkeypatch.setattr(cota_groq, "sleep", esperas.append)
    monkeypatch.setattr(cota_groq, "perf_counter", lambda: sum(esperas))
    return esperas


def erro_429(espera):
    resposta = httpx.Response(
        429,
        request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"),
        headers={"retry-after": espera}
    )
    return RateLimitError("Limite", response=resposta, body=None)


def test_usa_reset_de_tokens_para_pausar_chamada_seguinte(relogio):
    resposta = SimpleNamespace(
        headers={"x-ratelimit-remaining-tokens": "100", "x-ratelimit-reset-tokens": "1m2.5s"},
        parse=lambda: "ok"
    )
    cota = cota_groq.ControleCota(lambda **_: resposta, 4000, 70)

    assert cota.create() == "ok"
    assert not relogio
    assert cota.create() == "ok"
    assert relogio == pytest.approx([62.6])


def test_repite_apenas_a_mesma_chamada_apos_429(relogio):
    chamadas = []

    def criar(**parametros):
        chamadas.append(parametros)
        if len(chamadas) == 1:
            raise erro_429("2")
        return SimpleNamespace(headers={}, parse=lambda: "ok")

    cota = cota_groq.ControleCota(criar, 4000, 60)
    assert cota.create(model="teste", messages=[{"role": "user"}]) == "ok"
    assert chamadas[0] == chamadas[1]
    assert relogio == pytest.approx([2.1])
    assert cota.espera_ms == pytest.approx(2100)
    assert cota.tentativas_429 == 1


def test_nao_espera_quando_retry_after_excede_o_limite(relogio):
    def criar(**parametros):
        raise erro_429("120")

    cota = cota_groq.ControleCota(criar, 4000, 60)
    with pytest.raises(RateLimitError):
        cota.create()
    assert not relogio
    assert cota.tentativas_429 == 1
