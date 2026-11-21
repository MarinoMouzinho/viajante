const lista = document.getElementById("ticketList");
const conversa = document.getElementById("ticketConversation");
const feedback = document.getElementById("ticketFeedback");
const assumir = document.getElementById("takeTicket");
const encerrar = document.getElementById("closeTicket");
const formulario = document.getElementById("ticketReply");
const mensagem = document.getElementById("ticketMessage");
const enviar = document.getElementById("sendTicketReply");

const estados = {aguardando: "Aguardando", em_atendimento: "Em atendimento", encerrado: "Encerrado"};
const autores = {user: "Cliente", assistant: "Viajante · IA", humano: "Atendente humano"};
let selecionado = null;
let chamados = [];
let ocupado = false;
let carregando = false;
let ultimaLista = "";
let ultimaConversa = "";

async function requisicao(url, opcoes) {
    const resposta = await fetch(url, opcoes);
    const dados = await resposta.json();
    if (!resposta.ok) {
        throw new Error(dados.erro || "Não foi possível acessar o chamado.");
    }
    return dados;
}

function controles() {
    const chamado = chamados.find(item => item.id === selecionado);
    assumir.disabled = ocupado || !chamado?.sessao_disponivel || chamado.estado !== "aguardando";
    encerrar.disabled = ocupado || !chamado || chamado.estado === "encerrado";
    mensagem.disabled = enviar.disabled = ocupado || !chamado?.sessao_disponivel || chamado.estado !== "em_atendimento";
}

function renderizarChamados() {
    const assinatura = JSON.stringify([chamados, selecionado]);
    if (assinatura === ultimaLista) {
        return;
    }
    ultimaLista = assinatura;
    lista.replaceChildren();
    if (!chamados.length) {
        lista.textContent = "Nenhum chamado registrado.";
    }
    for (const chamado of chamados) {
        const botao = document.createElement("button");
        botao.type = "button";
        botao.setAttribute("aria-pressed", String(chamado.id === selecionado));
        const titulo = document.createElement("span");
        titulo.textContent = `#${chamado.id} · ${chamado.cliente} · ${estados[chamado.estado]}`;
        titulo.title = chamado.motivo;
        botao.append(titulo);
        botao.addEventListener("click", () => {
            if (!ocupado && selecionado !== chamado.id) {
                selecionado = chamado.id;
                mensagem.value = "";
                conversa.textContent = "Carregando conversa…";
                feedback.textContent = chamado.motivo;
                controles();
                renderizarChamados();
                carregarConversa(chamado.id).catch(erro => {
                    if (selecionado === chamado.id) {
                        feedback.textContent = erro.message;
                    }
                });
            }
        });
        lista.append(botao);
    }
}

async function carregarConversa(id) {
    const chamado = chamados.find(item => item.id === id);
    if (!chamado?.sessao_disponivel) {
        conversa.textContent = "A conversa já não está disponível no simulador.";
        return;
    }
    const dados = await requisicao(`/api/admin/chamados/${id}`);
    const assinatura = JSON.stringify([id, dados]);
    if (selecionado !== id || assinatura === ultimaConversa) {
        return;
    }
    ultimaConversa = assinatura;
    conversa.replaceChildren();
    if (!dados.mensagens.length) {
        conversa.textContent = "Nenhuma mensagem nesta conversa.";
    }
    for (const item of dados.mensagens) {
        const bloco = document.createElement("div");
        bloco.className = `message message-${item.role}`;
        const autor = document.createElement("span");
        autor.className = "message-author";
        autor.textContent = autores[item.role];
        const texto = document.createElement("p");
        texto.className = "message-text";
        texto.textContent = item.content;
        bloco.append(autor, texto);
        conversa.append(bloco);
    }
    conversa.scrollTop = conversa.scrollHeight;
}

async function atualizar() {
    if (carregando || ocupado) {
        return;
    }
    carregando = true;
    try {
        const dados = await requisicao("/api/admin/chamados");
        chamados = dados.chamados;
        controles();
        renderizarChamados();
        if (selecionado !== null) {
            await carregarConversa(selecionado);
        }
    } catch (erro) {
        feedback.textContent = erro.message;
    } finally {
        carregando = false;
    }
}

async function agir(acao, texto) {
    if (ocupado || selecionado === null) {
        return;
    }
    ocupado = true;
    controles();
    try {
        await requisicao(`/api/admin/chamados/${selecionado}`, {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({acao, mensagem: texto})
        });
        if (acao === "responder") {
            mensagem.value = "";
        }
        feedback.textContent = {
            assumir: "Chamado assumido.",
            responder: "Mensagem enviada.",
            encerrar: "Chamado encerrado. O assistente de IA voltou a responder."
        }[acao];
    } catch (erro) {
        feedback.textContent = erro.message;
    } finally {
        ocupado = false;
        controles();
        await atualizar();
    }
}

assumir.addEventListener("click", () => agir("assumir"));
encerrar.addEventListener("click", () => agir("encerrar"));
formulario.addEventListener("submit", evento => {
    evento.preventDefault();
    if (mensagem.value.trim()) {
        agir("responder", mensagem.value);
    }
});
atualizar();
setInterval(() => {
    if (!document.hidden) {
        atualizar();
    }
}, 2500);
