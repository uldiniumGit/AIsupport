const chatForm = document.querySelector("#chat-form");
const chatMessages = document.querySelector("#chat-messages");
const chatFeedback = document.querySelector("#chat-feedback");
const chatInput = document.querySelector("#chat-message");
const chatCopy = {
  en: {
    session: "Unable to start the chat. Please reload the page.",
    pending: "Preparing an answer...",
    error: "The chat is temporarily unavailable. Please try again.",
    noAnswer: "The assistant returned no answer. Please try again.",
    connection: "Could not reach the server. Please try again.",
  },
  ru: {
    session: "Не удалось запустить чат. Перезагрузите страницу.",
    pending: "Готовлю ответ...",
    error: "Чат временно недоступен. Попробуйте ещё раз.",
    noAnswer: "Ассистент не вернул ответ. Попробуйте ещё раз.",
    connection: "Не удалось связаться с сервером. Попробуйте ещё раз.",
  },
};

function localizedChatCopy() {
  return chatCopy[document.documentElement.lang] || chatCopy.en;
}

function appendFormattedText(parent, text) {
  const inlinePattern = /\*\*(.+?)\*\*|__(.+?)__|(?<!\*)\*([^*\n]+)\*(?!\*)|(?<!_)_([^_\n]+)_(?!_)|`([^`\n]+)`|\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g;
  const lines = text.split("\n");
  let list = null;

  const appendInline = (container, line) => {
    let lastIndex = 0;
    for (const match of line.matchAll(inlinePattern)) {
      const [fullMatch, boldStars, boldUnderscores, italicStars, italicUnderscores, code, linkText, linkUrl] = match;
      const start = match.index;
      if (start > lastIndex) container.append(document.createTextNode(line.slice(lastIndex, start)));

      let node;
      if (boldStars || boldUnderscores) {
        node = document.createElement("strong");
        node.textContent = boldStars || boldUnderscores;
      } else if (italicStars || italicUnderscores) {
        node = document.createElement("em");
        node.textContent = italicStars || italicUnderscores;
      } else if (code) {
        node = document.createElement("code");
        node.textContent = code;
      } else {
        node = document.createElement("a");
        node.textContent = linkText;
        node.href = linkUrl;
        node.target = "_blank";
        node.rel = "noopener noreferrer";
      }
      container.append(node);
      lastIndex = start + fullMatch.length;
    }
    if (lastIndex < line.length) container.append(document.createTextNode(line.slice(lastIndex)));
  };

  for (const line of lines) {
    const listItem = /^\s*[-*•]\s+(.+)$/.exec(line);
    if (listItem) {
      if (!list) {
        list = document.createElement("ul");
        parent.append(list);
      }
      const item = document.createElement("li");
      appendInline(item, listItem[1]);
      list.append(item);
      continue;
    }
    list = null;
    const paragraph = document.createElement("span");
    appendInline(paragraph, line);
    parent.append(paragraph);
    if (line !== lines.at(-1)) parent.append(document.createElement("br"));
  }
}

function appendMessage(className, content, label = "") {
  const message = document.createElement("div");
  message.className = `message ${className}`;
  if (label) {
    const labelNode = document.createElement("span");
    labelNode.className = "bot-label";
    labelNode.textContent = label;
    message.append(labelNode, document.createElement("br"));
  }
  appendFormattedText(message, content);
  chatMessages.append(message);
  chatMessages.scrollTop = chatMessages.scrollHeight;
  return message;
}

async function ensureChatSession() {
  const csrfCookieName = document.querySelector('meta[name="csrf-cookie-name"]')?.content || "ai_support_csrf";
  const csrfToken = document.cookie
    .split("; ")
    .find((item) => item.startsWith(`${csrfCookieName}=`))
    ?.split("=")[1];
  if (!csrfToken) throw new Error(localizedChatCopy().session);

  const response = await fetch("/api/chat/reset", {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-CSRF-Token": decodeURIComponent(csrfToken) },
  });
  if (!response.ok) throw new Error(localizedChatCopy().session);
}

chatForm?.addEventListener("submit", async (event) => {
  event.preventDefault();
  const message = chatInput.value.trim();
  if (!message) return;

  const submitButton = chatForm.querySelector("button[type='submit']");
  submitButton.disabled = true;
  chatInput.disabled = true;
  chatFeedback.textContent = "";
  chatFeedback.dataset.state = "pending";
  appendMessage("message-user", message);
  const answerNode = appendMessage("message-bot message-pending", localizedChatCopy().pending, "RADO AI");
  chatInput.value = "";

  try {
    const csrfCookieName = document.querySelector('meta[name="csrf-cookie-name"]')?.content || "ai_support_csrf";
    const csrfToken = document.cookie
      .split("; ")
      .find((item) => item.startsWith(`${csrfCookieName}=`))
      ?.split("=")[1];
    if (!csrfToken) throw new Error(localizedChatCopy().session);

    const response = await fetch("/api/chat/stream", {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": decodeURIComponent(csrfToken),
      },
      body: JSON.stringify({ message }),
    });
    if (!response.ok || !response.body) {
      const detail = await response.json().catch(() => ({}));
      throw new Error(detail.detail || "Чат временно недоступен.");
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let answer = "";
    let streamError = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const events = buffer.split("\n\n");
      buffer = events.pop() || "";
      for (const rawEvent of events) {
        const lines = rawEvent.split("\n");
        const eventName = lines.find((line) => line.startsWith("event:"))?.slice(6).trim();
        const data = lines.find((line) => line.startsWith("data:"))?.slice(5).trim();
        if (!data) continue;
        if (eventName === "error") {
          streamError = JSON.parse(data).message || localizedChatCopy().error;
        } else if (eventName !== "done" && eventName !== "start") {
          const token = JSON.parse(data).text;
          if (typeof token === "string") {
            answer += token;
            answerNode.replaceChildren();
            const answerLabel = document.createElement("span");
            answerLabel.className = "bot-label";
            answerLabel.textContent = "RADO AI";
            answerNode.append(answerLabel, document.createElement("br"));
            appendFormattedText(answerNode, answer);
          }
        }
      }
    }
    if (streamError) throw new Error(streamError);
    if (!answer) throw new Error(localizedChatCopy().noAnswer);
    answerNode.classList.remove("message-pending");
    chatFeedback.textContent = "";
  } catch (error) {
    answerNode.remove();
    chatFeedback.textContent = error instanceof TypeError
      ? localizedChatCopy().connection
      : error.message;
    chatFeedback.dataset.state = "error";
  } finally {
    submitButton.disabled = false;
    chatInput.disabled = false;
    chatInput.focus();
  }
});

ensureChatSession().catch(() => {
  chatFeedback.textContent = localizedChatCopy().error;
  chatFeedback.dataset.state = "error";
});
