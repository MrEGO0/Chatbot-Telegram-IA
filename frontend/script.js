
const messages = document.getElementById("messages");
const form = document.getElementById("chat-form");
const input = document.getElementById("message");
const send = document.getElementById("send");
const counter = document.getElementById("counter");
const history = document.getElementById("history");
const sidebar = document.querySelector(".sidebar");
const welcomeHTML = messages.innerHTML;

let chats = [];
let busy = false;

try {
    chats = JSON.parse(localStorage.getItem("telegram-chats")) || [];
} catch {
    chats = [];
}

let current = chats[0] || null;

function save() {
    localStorage.setItem("telegram-chats", JSON.stringify(chats));
    renderHistory();
}

function renderHistory() {
    history.replaceChildren();

    chats.forEach(chat => {
        const button = document.createElement("button");
        button.textContent = "▢ " + chat.title;

        if (current?.id === chat.id) {
            button.classList.add("active");
        }

        button.onclick = () => {
            if (busy) return;
            current = chat;
            renderChat();
            renderHistory();
            sidebar.classList.remove("open");
        };

        history.appendChild(button);
    });
}

function addMessage(role, text) {
    const row = document.createElement("div");
    row.className = `message ${role}`;

    const bubble = document.createElement("div");
    bubble.className = "bubble";

    if (role === "assistant") {
        const avatar = document.createElement("div");
        avatar.className = "avatar";
        avatar.textContent = "✦";
        row.appendChild(avatar);

        if (window.marked && window.DOMPurify) {
            bubble.innerHTML = DOMPurify.sanitize(
                marked.parse(text)
            );
        } else {
            bubble.textContent = text;
            bubble.style.whiteSpace = "pre-wrap";
        }

        const copy = document.createElement("button");
        copy.className = "copy";
        copy.textContent = "Copiar resposta";

        copy.onclick = async () => {
            try {
                await navigator.clipboard.writeText(text);
                copy.textContent = "Copiado!";
                setTimeout(() => {
                    copy.textContent = "Copiar resposta";
                }, 1500);
            } catch {
                copy.textContent = "Não foi possível copiar";
            }
        };

        bubble.appendChild(copy);
    } else {
        bubble.textContent = text;
    }

    row.appendChild(bubble);
    messages.appendChild(row);
    messages.scrollTop = messages.scrollHeight;
}

function renderChat() {
    messages.replaceChildren();

    if (!current || !current.messages.length) {
        messages.innerHTML = welcomeHTML;
        return;
    }

    current.messages.forEach(message => {
        addMessage(message.role, message.text);
    });
}

function newChat() {
    if (busy) return;

    current = null;
    renderChat();
    renderHistory();
    sidebar.classList.remove("open");
    input.focus();
}

function showTyping() {
    const row = document.createElement("div");
    row.className = "message assistant";
    row.innerHTML = `
        <div class="avatar">✦</div>
        <div class="bubble typing">
            <span>●</span>
            <span>●</span>
            <span>●</span>
        </div>
    `;

    messages.appendChild(row);
    messages.scrollTop = messages.scrollHeight;

    return row;
}

async function sendMessage(text) {
    text = text.trim();

    if (!text || text.length > 2000 || busy) return;

    busy = true;
    send.disabled = true;

    if (!current) {
        current = {
            id: crypto.randomUUID(),
            title: text.slice(0, 35),
            messages: []
        };

        chats.unshift(current);
        messages.replaceChildren();
    }

    current.messages.push({
        role: "user",
        text: text
    });

    addMessage("user", text);
    save();

    input.value = "";
    counter.textContent = "0 / 2000";

    const typing = showTyping();

    try {
        const response = await fetch("/chat", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                mensagem: text
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error("Falha ao consultar a inteligência artificial.");
        }

        if (typeof data.resposta !== "string") {
            throw new Error("Resposta inválida do servidor.");
        }

        typing.remove();

        current.messages.push({
            role: "assistant",
            text: data.resposta
        });

        addMessage("assistant", data.resposta);
        save();

    } catch (error) {
        typing.remove();

        addMessage(
            "assistant",
            "⚠️ Não foi possível obter uma resposta. " +
            "Verifique se o servidor está funcionando e tente novamente."
        );

        console.error(error);

    } finally {
        busy = false;
        send.disabled = false;
        input.focus();
    }
}

form.addEventListener("submit", event => {
    event.preventDefault();
    sendMessage(input.value);
});

input.addEventListener("input", () => {
    counter.textContent = `${input.value.length} / 2000`;
});

input.addEventListener("keydown", event => {
    if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        form.requestSubmit();
    }
});

messages.addEventListener("click", event => {
    const button = event.target.closest("[data-prompt]");

    if (button) {
        sendMessage(button.dataset.prompt);
    }
});

document.getElementById("new-chat").onclick = newChat;

document.getElementById("menu").onclick = () => {
    sidebar.classList.toggle("open");
};

document.addEventListener("click", event => {
    if (!sidebar.contains(event.target) &&
        !event.target.closest("#menu")) {
        sidebar.classList.remove("open");
    }
});

document.getElementById("theme").onclick = () => {
    document.body.classList.toggle("light");

    localStorage.setItem(
        "telegram-theme",
        document.body.classList.contains("light")
            ? "light"
            : "dark"
    );
};

if (localStorage.getItem("telegram-theme") === "light") {
    document.body.classList.add("light");
}

document.getElementById("export").onclick = () => {
    if (!current) return;

    const content = current.messages.map(message => {
        const author = message.role === "user"
            ? "Você"
            : "Telegram AI";

        return `${author}:\n${message.text}`;
    }).join("\n\n");

    const blob = new Blob([content], {
        type: "text/plain;charset=utf-8"
    });

    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = url;
    link.download = "conversa-telegram-ai.txt";
    link.click();

    setTimeout(() => URL.revokeObjectURL(url), 1000);
};

renderChat();
renderHistory();
