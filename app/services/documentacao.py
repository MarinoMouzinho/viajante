import re
from collections import Counter
from pathlib import Path
from unicodedata import normalize

DIRETORIO_CONHECIMENTO = Path(__file__).resolve().parents[1] / "data" / "knowledge"
CABECALHO = re.compile(r"^(#{1,6})[ \t]+(.+)$", re.MULTILINE)
PALAVRAS_COMUNS = frozenset("""
    ainda algum alguma aqui apenas ate bem cada como com qual quais quando
    quanto quantos sem sei sao ser seu sua seus suas tem tenho ter pode posso
    podem poderia deve devo devem mais menos muito nao para pela pelo por que
    quero gostaria saber sobre todo todos toda todas uma voce voces caso
    fazer viagem viagens empresa agencia sintaxe turismo favor
""".split())


def _termos(texto: str) -> set[str]:
    normalizado = normalize("NFKD", texto.casefold()).encode("ascii", "ignore").decode()
    termos = set()
    for palavra in re.findall(r"[a-z]{3,}|\d+", normalizado):
        if palavra in PALAVRAS_COMUNS:
            continue
        if palavra.endswith("gens"):
            palavra = palavra[:-2] + "m"
        elif len(palavra) > 4:
            palavra = palavra.removesuffix("s")
        termos.add(palavra)
    return termos


def _ler_secoes():
    for arquivo in sorted(DIRETORIO_CONHECIMENTO.glob("*.md")):
        texto = arquivo.read_text(encoding="utf-8-sig")
        if not texto.strip():
            continue

        titulo = arquivo.stem
        secao = titulo
        inicio = 0
        for cabecalho in CABECALHO.finditer(texto):
            trecho = texto[inicio:cabecalho.start()].strip()
            if trecho:
                yield arquivo.name, titulo, secao, trecho
            secao = cabecalho[2].strip()
            if cabecalho[1] == "#":
                titulo = secao
            inicio = cabecalho.end()

        trecho = texto[inicio:].strip()
        if trecho:
            yield arquivo.name, titulo, secao, trecho


def consultar_documentacao(pergunta: str) -> list[dict]:
    """Recupera até três seções Markdown relacionadas à pergunta."""
    if not isinstance(pergunta, str) or not pergunta.strip():
        raise ValueError("Informe uma pergunta para consultar a documentação.")

    consulta = _termos(pergunta)
    if not consulta:
        return []

    secoes = []
    frequencias = Counter()
    for arquivo, titulo, secao, trecho in _ler_secoes():
        termos_secao = _termos(secao)
        termos_trecho = _termos(trecho)
        correspondencias = consulta & (termos_secao | termos_trecho)
        frequencias.update(correspondencias)
        if correspondencias:
            secoes.append((arquivo, titulo, secao, trecho, termos_secao, correspondencias))

    def relevancia(item):
        *_, termos_secao, correspondencias = item
        return sum(
            (3 if termo in termos_secao else 1) / frequencias[termo] ** 0.5
            for termo in sorted(correspondencias)
        )

    secoes.sort(key=relevancia, reverse=True)
    return [
        {"arquivo": arquivo, "documento": titulo, "secao": secao, "trecho": trecho}
        for arquivo, titulo, secao, trecho, _, _ in secoes[:3]
    ]
