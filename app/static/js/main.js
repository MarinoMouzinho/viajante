
const sessionTabs = document.getElementById("sessionTabs");
const newSessionButton = document.getElementById("newSessionButton");
const clearSessionButton = document.getElementById("clearSessionButton");

const sessionIdElement = document.getElementById("sessionId");
const sessionClientElement = document.getElementById("sessionClient");
const sessionStatusElement = document.getElementById("sessionStatus");
const sessionCreatedAtElement = document.getElementById("sessionCreatedAt");

const chatMessages = document.getElementById("chatMessages");
const messageInput = document.getElementById("messageInput");
const sendMessageButton = document.getElementById("sendMessageButton");
const executionHistory = document.getElementById("executionHistory");
const executionDetails = document.getElementById("executionDetails");
const humanSupportButton = document.getElementById("humanSupportButton");
const supportStatus = document.getElementById("supportStatus");

let sessoes = [];
let sessaoAtiva = null;
let ultimaCarga = 0;
let atendimentoAtual = null;
let ultimaConversa = "";
let consultandoAtendimento = false;
const sessoesOcupadas = new Set();

function atualizarControles() {
    const bloqueado = !sessaoAtiva || sessoesOcupadas.has(sessaoAtiva);
    messageInput.disabled = bloqueado;
    sendMessageButton.disabled = bloqueado;
    clearSessionButton.disabled = bloqueado || Boolean(atendimentoAtual);
    humanSupportButton.disabled = bloqueado || Boolean(atendimentoAtual);
}

async function requisicao(url, opcoes = {}) {
    const resposta = await fetch(url, {
        headers: {
            "Content-Type": "application/json"
        },
        ...opcoes
    });

    const dados = await resposta.json();

    if (!resposta.ok || !dados.sucesso) {
        throw new Error(dados.erro || "Erro na comunicação com o servidor.");
    }

    return dados;
}


function formatarData(data) {
    return new Date(data).toLocaleString("pt-BR");
}

function atualizarInformacoesSessao(sessao) {
    atualizarControles();
    if (!sessao) {
        sessionIdElement.textContent = "--";
        sessionClientElement.textContent = "--";
        sessionStatusElement.textContent = "Aguardando";
        sessionCreatedAtElement.textContent = "--";
        return;
    }

    sessionIdElement.textContent = sessao.id;
    sessionClientElement.textContent = sessao.cliente;
    sessionStatusElement.textContent = sessao.estado;
    sessionCreatedAtElement.textContent = formatarData(sessao.criada_em);
}


function renderizarAbas() {
    sessionTabs.replaceChildren();

    sessoes.forEach(sessao => {
        const aba = document.createElement("div");
        aba.className = "session-tab";

        if (sessao.id === sessaoAtiva) {
            aba.classList.add("active");
        }

        const nome = document.createElement("button");
        nome.type = "button";
        nome.className = "session-tab-name";
        nome.textContent = sessao.cliente;
        if (sessao.id === sessaoAtiva) {
            nome.setAttribute("aria-current", "true");
        }

        nome.addEventListener("click", () => {
            selecionarSessao(sessao.id);
        });

        const fechar = document.createElement("button");
        fechar.type = "button";
        fechar.className = "session-tab-close";
        fechar.textContent = "×";
        fechar.title = "Encerrar sessão";
        fechar.setAttribute("aria-label", `Encerrar sessão de ${sessao.cliente}`);

        fechar.addEventListener("click", event => {
            event.stopPropagation();
            encerrarSessao(sessao.id);
        });

        aba.append(nome, fechar);
        sessionTabs.appendChild(aba);
    });
}


async function carregarSessoes() {
    try {
        const dados = await requisicao("/api/sessoes");

        sessoes = dados.sessoes;

        if (
            sessaoAtiva &&
            !sessoes.some(sessao => sessao.id === sessaoAtiva)
        ) {
            sessaoAtiva = null;
        }

        renderizarAbas();

        if (sessaoAtiva) {
            atualizarInformacoesSessao(
                sessoes.find(sessao => sessao.id === sessaoAtiva)
            );
        } else {
            atualizarInformacoesSessao(null);
        }

    } catch (erro) {
        alert(erro.message);
    }
}



async function criarSessao() {
    try {
        const dados = await requisicao("/api/sessoes", {
            method: "POST"
        });

        sessoes.push(dados.sessao);
        sessaoAtiva = dados.sessao.id;

        renderizarAbas();
        atualizarInformacoesSessao(dados.sessao);

        await carregarMensagens(sessaoAtiva);

        messageInput.focus();

    } catch (erro) {
        alert(erro.message);
    }
}

async function selecionarSessao(sessaoId) {
    const sessao = sessoes.find(item => item.id === sessaoId);
    if (!sessao) {
        return;
    }

    sessaoAtiva = sessaoId;
    renderizarAbas();
    atualizarInformacoesSessao(sessao);
    await carregarMensagens(sessaoId);
}


async function encerrarSessao(sessaoId) {
    const sessao = sessoes.find(item => item.id === sessaoId);

    if (!sessao) {
        return;
    }

    const confirmar = confirm(
        `Deseja encerrar a sessão "${sessao.cliente}"?`
    );

    if (!confirmar) {
        return;
    }

    try {
        await requisicao(`/api/sessoes/${sessaoId}`, {
            method: "DELETE"
        });

        sessoes = sessoes.filter(item => item.id !== sessaoId);

        if (sessaoAtiva === sessaoId) {
            sessaoAtiva = null;

            if (sessoes.length > 0) {
                await selecionarSessao(sessoes[sessoes.length - 1].id);
            } else {
                atualizarInformacoesSessao(null);
                exibirEstadoInicial();
                renderizarExecucoes();
            }
        }

        renderizarAbas();

    } catch (erro) {
        alert(erro.message);
    }
}

async function limparSessao() {
    const sessaoId = sessaoAtiva;
    if (!sessaoId || sessoesOcupadas.has(sessaoId)) {
        return;
    }

    const confirmar = confirm(
        "Deseja realmente limpar o histórico desta conversa?"
    );

    if (!confirmar) {
        return;
    }

    sessoesOcupadas.add(sessaoId);
    atualizarControles();
    try {
        await requisicao(`/api/sessoes/${sessaoId}/limpar`, {
            method: "POST"
        });

        if (sessaoAtiva === sessaoId) {
            await carregarMensagens(sessaoId);
        }

    } catch (erro) {
        alert(erro.message);
    } finally {
        sessoesOcupadas.delete(sessaoId);
        atualizarControles();
    }
}

function adicionarMensagem(papel, conteudo) {
    const mensagem = document.createElement("div");

    mensagem.className = `message message-${papel}`;

    const identificacao = document.createElement("span");
    identificacao.className = "message-author";
    identificacao.textContent = {user: "Você", assistant: "Viajante · IA", humano: "Atendente humano"}[papel];

    const texto = document.createElement("p");
    texto.className = "message-text";
    texto.textContent = conteudo;

    mensagem.append(identificacao, texto);
    chatMessages.appendChild(mensagem);

    chatMessages.scrollTop = chatMessages.scrollHeight;
}


function exibirEstadoInicial() {
    chatMessages.replaceChildren();

    const boasVindas = document.createElement("div");
    boasVindas.className = "welcome-message";

    const icone = document.createElement("div");
    icone.className = "welcome-icon";
    icone.setAttribute("aria-hidden", "true");
    icone.textContent = "✈\uFE0E";

    const titulo = document.createElement("h3");
    titulo.textContent = "Olá, sou o Viajante";

    const descricao = document.createElement("p");
    descricao.textContent = "Sou o assistente de inteligência artificial da Sintaxe Turismo. Posso abrir um chamado para atendimento humano se você precisar.";

    boasVindas.append(icone, titulo, descricao);
    chatMessages.appendChild(boasVindas);
}

function criarTexto(tag, texto, classe) {
    const elemento = document.createElement(tag);
    elemento.textContent = texto;
    if (classe) {
        elemento.className = classe;
    }
    return elemento;
}

function mostrarDetalhesExecucao(execucao) {
    const iteracoes = execucao.iteracoes === 1 ? "1 iteração" : `${execucao.iteracoes} iterações`;
    const resumo = execucao.limite_atingido ? `${iteracoes} · Limite atingido` : iteracoes;
    executionDetails.replaceChildren(criarTexto("p", resumo, "execution-summary"));
    if (execucao.metricas) {
        const dados = execucao.metricas;
        const numero = valor => valor?.toLocaleString("pt-BR") ?? "—";
        executionDetails.append(
            criarTexto("p", `Tempo total: ${numero(dados.tempo_total_ms)} ms · LLM: ${numero(dados.tempo_llm_ms)} ms`, "execution-summary"),
            criarTexto("p", `Tokens: ${numero(dados.tokens_entrada)} de entrada · ${numero(dados.tokens_saida)} de saída`, "execution-summary"),
            criarTexto("p", `Chamadas: ${numero(dados.chamadas_llm)} à LLM · ${numero(dados.chamadas_ferramentas)} a ferramentas`, "execution-summary")
        );
    }

    if (!execucao.acoes.length) {
        executionDetails.append(criarTexto("p", "Nenhuma ferramenta foi chamada.", "empty-details"));
        return;
    }

    for (const acao of execucao.acoes) {
        const detalhes = document.createElement("details");
        const estado = acao.resultado.sucesso ? "Sucesso" : "Falha";
        detalhes.append(
            criarTexto("summary", `${acao.ferramenta} · ${estado} · Iteração ${acao.iteracao}`),
            criarTexto("strong", "Argumentos"),
            criarTexto("pre", JSON.stringify(acao.argumentos, null, 2)),
            criarTexto("strong", "Resultado"),
            criarTexto("pre", JSON.stringify(acao.resultado, null, 2))
        );
        executionDetails.append(detalhes);
    }
}

function renderizarExecucoes(execucoes = []) {
    executionHistory.replaceChildren();
    executionDetails.replaceChildren();

    if (!execucoes.length) {
        executionHistory.append(criarTexto("p", "Nenhuma execução registrada.", "empty-log"));
        executionDetails.append(criarTexto("p", "Selecione uma execução para ver suas ações.", "empty-details"));
        return;
    }

    const botoes = execucoes.slice().reverse().map(execucao => {
        const total = execucao.acoes.length;
        const contagem = total === 1 ? "1 ação" : `${total} ações`;
        const botao = document.createElement("button");
        botao.type = "button";
        botao.setAttribute("aria-pressed", "false");
        botao.append(criarTexto("span", execucao.mensagem), criarTexto("small", contagem));
        botao.addEventListener("click", () => {
            executionHistory.querySelector('[aria-pressed="true"]')?.setAttribute("aria-pressed", "false");
            botao.setAttribute("aria-pressed", "true");
            mostrarDetalhesExecucao(execucao);
        });
        executionHistory.append(botao);
        return botao;
    });
    botoes[0].click();
}

function atualizarAtendimento(atendimento) {
    atendimentoAtual = atendimento;
    if (!atendimento) {
        supportStatus.textContent = "Assistente de IA";
    } else {
        const estado = atendimento.estado === "aguardando" ? "Aguardando atendente" : "Atendimento humano";
        supportStatus.textContent = `${estado} · #${atendimento.id}`;
    }
    atualizarControles();
}

async function carregarMensagens(sessaoId, silencioso = false) {
    const carga = ++ultimaCarga;
    if (!silencioso) {
        chatMessages.replaceChildren();
        renderizarExecucoes();
        atualizarAtendimento(null);
    }

    try {
        const dados = await requisicao(
            `/api/sessoes/${sessaoId}/mensagens`
        );
        if (carga !== ultimaCarga || sessaoAtiva !== sessaoId) {
            return;
        }

        const assinatura = JSON.stringify([dados.mensagens, dados.atendimento]);
        if (silencioso && assinatura === ultimaConversa) {
            return;
        }
        ultimaConversa = assinatura;
        atualizarAtendimento(dados.atendimento);
        chatMessages.replaceChildren();
        if (!silencioso) {
            renderizarExecucoes(dados.execucoes);
        }
        if (dados.mensagens.length === 0) {
            exibirEstadoInicial();
            return;
        }

        dados.mensagens.forEach(mensagem => {
            adicionarMensagem(
                mensagem.role,
                mensagem.content
            );
        });

    } catch (erro) {
        if (carga !== ultimaCarga || sessaoAtiva !== sessaoId) {
            return;
        }
        if (!silencioso) {
            exibirEstadoInicial();
            alert(erro.message);
        }
    }
}


async function enviarMensagem() {
    const mensagem = messageInput.value.trim();
    const sessaoId = sessaoAtiva;

    if (!mensagem || !sessaoId || sessoesOcupadas.has(sessaoId)) {
        return;
    }

    sessoesOcupadas.add(sessaoId);
    ultimaCarga++;
    atualizarControles();
    adicionarMensagem("user", mensagem);

    messageInput.value = "";

    const indicador = document.createElement("div");
    indicador.className = "message message-assistant";
    indicador.textContent = atendimentoAtual ? "Enviando mensagem..." : "Viajante está pensando...";

    chatMessages.appendChild(indicador);
    chatMessages.scrollTop = chatMessages.scrollHeight;

    try {
        await requisicao(
            `/api/sessoes/${sessaoId}/mensagens`,
            {
                method: "POST",
                body: JSON.stringify({
                    mensagem: mensagem
                })
            }
        );

        if (sessaoAtiva === sessaoId) {
            await carregarMensagens(sessaoId);
        }
    } catch (erro) {
        if (sessaoAtiva === sessaoId) {
            await carregarMensagens(sessaoId);
            if (sessaoAtiva === sessaoId) {
                messageInput.value = mensagem;
                alert(erro.message);
            }
        }
    } finally {
        indicador.remove();
        sessoesOcupadas.delete(sessaoId);
        atualizarControles();
        if (sessaoAtiva === sessaoId) {
            messageInput.focus();
        }
    }
}

newSessionButton.addEventListener("click", criarSessao);
humanSupportButton.addEventListener("click", async () => {
    const sessaoId = sessaoAtiva;
    if (!sessaoId || humanSupportButton.disabled) {
        return;
    }
    sessoesOcupadas.add(sessaoId);
    atualizarControles();
    try {
        await requisicao(`/api/sessoes/${sessaoId}/chamado`, {method: "POST", body: "{}"});
        if (sessaoAtiva === sessaoId) {
            await carregarMensagens(sessaoId);
        }
    } catch (erro) {
        alert(erro.message);
    } finally {
        sessoesOcupadas.delete(sessaoId);
        atualizarControles();
    }
});
setInterval(async () => {
    if (document.hidden || !sessaoAtiva || !atendimentoAtual ||
        sessoesOcupadas.has(sessaoAtiva) || consultandoAtendimento) {
        return;
    }
    consultandoAtendimento = true;
    try {
        await carregarMensagens(sessaoAtiva, true);
    } finally {
        consultandoAtendimento = false;
    }
}, 2500);
clearSessionButton.addEventListener("click", limparSessao);
sendMessageButton.addEventListener("click", enviarMensagem);
messageInput.addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        enviarMensagem();
    }
});

// Inicialização
carregarSessoes().then(() => {
    if (sessoes.length === 0) {
        criarSessao();
    } else {
        selecionarSessao(sessoes[0].id);
    }
});
