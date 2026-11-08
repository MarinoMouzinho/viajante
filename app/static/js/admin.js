const linhas = document.getElementById("intentRows");
const filtro = document.getElementById("intentFilter");
const atualizar = document.getElementById("refreshIntents");
const feedback = document.getElementById("intentStatus");
const rotulos = {pendente: "Pendente", concluida: "Confirmada", cancelada: "Cancelada"};
const formatoData = new Intl.DateTimeFormat("pt-BR", {dateStyle: "short", timeStyle: "short"});

let intencoes = [];
let ultimaResposta = null;
let carregando = false;
let alterando = false;
let versao = 0;

async function requisicao(url, opcoes) {
    const resposta = await fetch(url, opcoes);
    const dados = await resposta.json().catch(() => ({}));
    if (!resposta.ok) {
        throw new Error(dados.erro || "Não foi possível acessar as reservas.");
    }
    return dados;
}

function botaoAcao(intencao, status, texto) {
    const botao = document.createElement("button");
    botao.type = "button";
    botao.textContent = texto;
    botao.setAttribute("aria-label", `${texto} reserva ${intencao.id}`);
    botao.addEventListener("click", () => alterarEstado(intencao.id, status, texto));
    return botao;
}

function renderizarIntencoes() {
    const visiveis = intencoes.filter(intencao => !filtro.value || intencao.status === filtro.value);
    linhas.replaceChildren();

    for (const intencao of visiveis) {
        const linha = linhas.insertRow();
        const data = new Date(intencao.criado_em.replace(" ", "T") + "Z");
        const valores = [
            `#${intencao.id}`,
            intencao.cliente || `Cliente #${intencao.cliente_id}`,
            intencao.viagem_id,
            intencao.quantidade_passagens,
            intencao.preferencia_assento,
            intencao.assentos.join(", ") || "—",
            Number.isNaN(data.getTime()) ? intencao.criado_em : formatoData.format(data),
            rotulos[intencao.status]
        ];

        for (const valor of valores) {
            linha.insertCell().textContent = valor;
        }

        const acoes = linha.insertCell();
        acoes.className = "admin-actions";
        if (intencao.status === "pendente") {
            if (intencao.assentos.length) {
                acoes.append(botaoAcao(intencao, "concluida", "Confirmar"));
            }
            acoes.append(botaoAcao(intencao, "cancelada", "Cancelar"));
        } else {
            acoes.textContent = "—";
        }
    }

    if (!visiveis.length) {
        const celula = linhas.insertRow().insertCell();
        celula.colSpan = 9;
        celula.textContent = "Nenhuma reserva neste filtro.";
    }
}

async function carregarIntencoes() {
    if (carregando || alterando) {
        return;
    }
    carregando = true;
    const versaoConsulta = versao;
    try {
        const dados = await requisicao("/api/admin/intencoes");
        if (versaoConsulta !== versao) {
            return;
        }
        const resposta = JSON.stringify(dados.intencoes);
        if (resposta !== ultimaResposta) {
            intencoes = dados.intencoes;
            ultimaResposta = resposta;
            renderizarIntencoes();
        }
        const total = intencoes.length;
        feedback.textContent = total === 1 ? "1 reserva no banco." : `${total} reservas no banco.`;
    } catch (erro) {
        if (versaoConsulta === versao) {
            feedback.textContent = erro.message;
        }
    } finally {
        if (versaoConsulta === versao) {
            carregando = false;
        }
    }
}

async function alterarEstado(id, status, acao) {
    if (alterando || !confirm(`${acao} a reserva #${id}?`)) {
        return;
    }
    alterando = true;
    versao++;
    carregando = false;
    const botoes = linhas.querySelectorAll("button");
    botoes.forEach(botao => { botao.disabled = true; });

    let mensagem;
    try {
        await requisicao(`/api/admin/intencoes/${id}`, {
            method: "PATCH",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({status})
        });
        mensagem = `Reserva #${id} ${rotulos[status].toLowerCase()}.`;
    } catch (erro) {
        mensagem = erro.message;
    } finally {
        alterando = false;
        botoes.forEach(botao => { botao.disabled = false; });
    }
    await carregarIntencoes();
    feedback.textContent = mensagem;
}

filtro.addEventListener("change", renderizarIntencoes);
atualizar.addEventListener("click", carregarIntencoes);
carregarIntencoes();
setInterval(() => {
    if (!document.hidden) {
        carregarIntencoes();
    }
}, 4000);
