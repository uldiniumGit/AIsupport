const chatForm = document.querySelector("#chat-form");
const chatMessages = document.querySelector("#chat-messages");
const chatFeedback = document.querySelector("#chat-feedback");
const chatInput = document.querySelector("#chat-message");
var selectedSlot = null;

const chatCopy = {
  en: {
    session: "Unable to start the chat. Please reload the page.",
    pending: "Preparing an answer...",
    error: "The chat is temporarily unavailable. Please try again.",
    noAnswer: "The assistant returned no answer. Please try again.",
    connection: "Could not reach the server. Please try again.",
    telegramPrompt: "Enter your Telegram contact to confirm the consultation request.",
    telegramLabel: "Telegram @username or https://t.me link",
    telegramSubmit: "Save Telegram contact",
    telegramInvalid: "Enter a valid Telegram @username or https://t.me/username link.",
    telegramSaved: "Your consultation request has been created.",
    openTelegram: "Open Telegram to confirm",
    bookingConfirmed: "Your consultation is confirmed.",
    selectTelegramTitle: "Confirm your Telegram contact",
    slotsTitle: "Choose a consultation time",
    chooseSlot: "Select this time",
    slotSelected: "Select a time, then confirm your choice.",
    slotConfirm: "Select consultation time",
    slotError: "Could not select this time. Please refresh and try again.",
    slotExpired: "The slot list expired. Start a new chat to request current times.",
    slotsEmpty: "No available times were found. Please contact us directly.",
  },
  ru: {
    session: "Не удалось запустить чат. Перезагрузите страницу.",
    pending: "Готовлю ответ...",
    error: "Чат временно недоступен. Попробуйте ещё раз.",
    noAnswer: "Ассистент не вернул ответ. Попробуйте ещё раз.",
    connection: "Не удалось связаться с сервером. Попробуйте ещё раз.",
    telegramPrompt: "Введите Telegram для подтверждения заявки на консультацию.",
    telegramLabel: "Telegram @username или ссылка https://t.me",
    telegramSubmit: "Сохранить Telegram",
    telegramInvalid: "Введите корректный Telegram @username или ссылку https://t.me/username.",
    telegramSaved: "Ваша заявка на консультацию создана.",
    openTelegram: "Открыть Telegram для подтверждения",
    bookingConfirmed: "Ваша консультация подтверждена.",
    selectTelegramTitle: "Подтвердите Telegram-контакт",
    slotsTitle: "Выберите время консультации",
    chooseSlot: "Выбрать это время",
    slotSelected: "Отметьте время и подтвердите выбор.",
    slotConfirm: "Выбрать время консультации",
    slotError: "Не удалось выбрать время. Обновите страницу и попробуйте ещё раз.",
    slotExpired: "Список времени устарел. Начните новый чат, чтобы запросить актуальные слоты.",
    slotsEmpty: "Свободного времени пока нет. Свяжитесь с нами напрямую.",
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

function appendTelegramContactForm() {
  if (chatMessages.querySelector(".telegram-contact-form")) return;
  const message = document.createElement("div");
  message.className = "message message-bot telegram-contact-form";
  const form = document.createElement("form");
  let confirmationUrl = "";
  const label = document.createElement("label");
  label.textContent = localizedChatCopy().telegramLabel;
  const input = document.createElement("input");
  input.name = "telegram_contact";
  input.autocomplete = "off";
  input.required = true;
  input.maxLength = 200;
  input.pattern = "(?:@[A-Za-z0-9_]{5,32}|https://t\\.me/[A-Za-z0-9_]{5,32}/?)";
  input.title = localizedChatCopy().telegramInvalid;
  const button = document.createElement("button");
  button.type = "submit";
  button.className = "telegram-contact-submit";
  button.textContent = localizedChatCopy().telegramSubmit;
  const feedback = document.createElement("p");
  feedback.className = "telegram-contact-feedback";
  feedback.setAttribute("role", "status");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!input.reportValidity()) return;
    button.disabled = true;
    try {
      if (!selectedSlot || !/^(?:@[A-Za-z0-9_]{5,32}|https:\/\/t\.me\/[A-Za-z0-9_]{5,32}\/?$)/.test(input.value.trim())) {
        throw new Error(localizedChatCopy().telegramInvalid);
      }
      const response = await fetch("/api/chat/booking", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": chatForm.dataset.csrfToken,
        },
        body: JSON.stringify({
          slot_start: selectedSlot,
          telegram_contact: input.value.trim(),
          website_language: document.documentElement.lang,
        }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || localizedChatCopy().error);
      confirmationUrl = result.confirmation_url;
      if (confirmationUrl && !/^https:\/\/t\.me\//.test(confirmationUrl)) {
        throw new Error(localizedChatCopy().error);
      }
      feedback.textContent = localizedChatCopy().telegramSaved;
      if (confirmationUrl) {
        const openButton = document.createElement("button");
        openButton.type = "button";
        openButton.className = "slot-button telegram-confirmation-link";
        openButton.textContent = localizedChatCopy().openTelegram;
        openButton.addEventListener("click", () => window.open(confirmationUrl, "_blank", "noopener,noreferrer"));
        feedback.append(document.createElement("br"), openButton);
      }
      input.disabled = true;
      button.remove();
      chatInput.disabled = true;
      chatForm.hidden = false;
      chatForm.style.display = "flex";
      chatForm.classList.add("chat-form-slots");
      chatForm.querySelector("button[type='submit']")?.setAttribute("hidden", "");
      chatMessages.querySelectorAll(".consultation-slots-message").forEach((slotMessage) => slotMessage.remove());
      selectedSlot = null;
      delete chatForm.dataset.bookingSlotsShown;
    } catch (error) {
      feedback.textContent = error.message || localizedChatCopy().telegramInvalid;
      button.disabled = false;
    }
  });
  form.append(label, input, button, feedback);
  message.append(form);
  chatMessages.append(message);
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

function appendTelegramPromptButton() {
  if (chatMessages.querySelector(".telegram-prompt-button-wrap")) return;
  const message = document.createElement("div");
  message.className = "message message-bot telegram-prompt-button-wrap";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "telegram-prompt-button";
  button.textContent = localizedChatCopy().selectTelegramTitle;
  button.addEventListener("click", async () => {
    appendMessage("message-bot", localizedChatCopy().telegramPrompt, "RADO AI");
    appendTelegramContactForm();
    button.disabled = true;
  });
  message.append(button);
  chatMessages.append(message);
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

function appendConsultationSlots(slots) {
  if (chatMessages.querySelector(".consultation-slots-message")) return;
  const message = document.createElement("div");
  message.className = "message message-bot consultation-slots-message";
  chatForm.dataset.bookingSlotsShown = "true";
  chatInput.disabled = true;
  chatForm.querySelector("button[type='submit']")?.setAttribute("disabled", "");
  chatInput.value = "";
  chatInput.placeholder = "";
  chatForm.hidden = false;
  chatForm.style.display = "flex";
  chatForm.classList.add("chat-form-slots");
  chatForm.querySelector("button[type='submit']")?.setAttribute("hidden", "");
  const heading = document.createElement("strong");
  heading.textContent = localizedChatCopy().slotsTitle;
  message.append(heading);
  if (!Array.isArray(slots) || slots.length === 0) {
    const empty = document.createElement("p");
    empty.textContent = localizedChatCopy().slotsEmpty;
      message.append(empty);
      chatMessages.append(message);
      chatInput.disabled = false;
      chatInput.placeholder = chatInput.dataset[`placeholder${document.documentElement.lang === "ru" ? "Ru" : "En"}`] || "";
      chatForm.classList.remove("chat-form-slots");
      chatForm.querySelector("button[type='submit']")?.removeAttribute("hidden");
      chatForm.querySelector("button[type='submit']")?.removeAttribute("disabled");
      chatForm.dataset.bookingSlotsShown = "false";
      return;
  }
  const grouped = new Map();
  for (const slot of slots) {
    const date = new Date(slot);
    const dayKey = new Intl.DateTimeFormat("sv-SE").format(date);
    if (!grouped.has(dayKey)) grouped.set(dayKey, []);
    grouped.get(dayKey).push({ slot, date });
  }
  const options = document.createElement("div");
  options.className = "consultation-slot-days";
  let selected = "";
  for (const [dayKey, daySlots] of grouped) {
    const day = document.createElement("fieldset");
    day.className = "consultation-slot-day";
    const legend = document.createElement("legend");
    legend.textContent = new Intl.DateTimeFormat(document.documentElement.lang, {
      weekday: "long", day: "numeric", month: "long",
    }).format(daySlots[0].date);
    day.append(legend);
    for (const { slot, date } of daySlots) {
      const label = document.createElement("label");
      label.className = "consultation-slot-option";
      const radio = document.createElement("input");
      radio.type = "radio";
      radio.name = "consultation_slot";
      radio.value = slot;
      radio.addEventListener("change", () => { selected = slot; });
      const time = document.createElement("span");
      time.textContent = new Intl.DateTimeFormat(document.documentElement.lang, {
        hour: "2-digit", minute: "2-digit", hourCycle: "h23",
      }).format(date);
      label.append(radio, time);
      day.append(label);
    }
    options.append(day);
  }
  const slotTimer = window.setTimeout(() => {
    if (message.isConnected) {
      message.remove();
      chatForm.hidden = true;
      chatForm.style.display = "none";
      chatInput.disabled = true;
      appendMessage("message-bot", localizedChatCopy().slotExpired, "RADO AI");
    }
  }, 300000);
  const feedback = document.createElement("p");
  feedback.className = "telegram-contact-feedback";
  feedback.setAttribute("role", "status");
  const button = document.createElement("button");
  button.type = "button";
  button.className = "telegram-contact-submit";
  button.textContent = localizedChatCopy().slotConfirm;
  button.addEventListener("click", async () => {
    if (!selected) {
      feedback.textContent = localizedChatCopy().slotSelected;
      return;
    }
      button.disabled = true;
      const csrfToken = chatForm.dataset.csrfToken;
      const response = await fetch("/api/agent/consultations/slot-selection", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
        body: JSON.stringify({ slot_start: selected }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        button.disabled = false;
        feedback.textContent = result.detail || localizedChatCopy().slotError;
        return;
      }
      selectedSlot = selected;
      window.clearTimeout(slotTimer);
      message.remove();
      chatMessages.querySelector(".telegram-prompt-button-wrap")?.remove();
      chatForm.dataset.bookingSlotsShown = "true";
      chatForm.hidden = false;
      chatForm.style.display = "flex";
      chatForm.classList.add("chat-form-slots");
      chatInput.disabled = true;
      const chatSubmitButton = chatForm.querySelector("button[type='submit']");
      if (chatSubmitButton) {
        chatSubmitButton.disabled = true;
        chatSubmitButton.hidden = true;
      }
    appendMessage("message-bot", localizedChatCopy().telegramPrompt, "RADO AI");
    appendTelegramContactForm();
  });
  message.append(options, feedback, button);
  chatMessages.append(message);
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

  async function ensureChatSession() {
  const response = await fetch("/api/chat/csrf", {
    method: "GET",
    credentials: "same-origin",
    cache: "no-store",
  });
  if (!response.ok) throw new Error(localizedChatCopy().session);
  const result = await response.json();
  if (typeof result.csrf_token !== "string" || !result.csrf_token) {
    throw new Error(localizedChatCopy().session);
  }
  chatForm.dataset.csrfToken = result.csrf_token;
  if (result.booking_status === "confirmed") {
    chatFeedback.textContent = localizedChatCopy().bookingConfirmed;
    chatFeedback.dataset.state = "success";
    chatInput.disabled = true;
    chatForm.querySelector("button[type='submit']").disabled = true;
  }
  chatForm.dataset.csrfCookieToken = document.cookie
    .split("; ")
    .find((item) => item.startsWith("ai_support_csrf="))
    ?.slice("ai_support_csrf=".length) || "";
  return result.csrf_token;
}

let chatInitialization = ensureChatSession().catch((error) => {
  chatFeedback.textContent = error.message || localizedChatCopy().session;
  chatFeedback.dataset.state = "error";
  return null;
});

window.addEventListener("pageshow", (event) => {
  if (event.persisted) {
    chatInitialization = ensureChatSession().catch((error) => {
      chatFeedback.textContent = error.message || localizedChatCopy().session;
      chatFeedback.dataset.state = "error";
      return null;
    });
  }
});

chatForm?.addEventListener("submit", async (event) => {
  event.preventDefault();
  event.stopImmediatePropagation();
  if (chatForm.dataset.submitting === "true") return;
  const message = chatInput.value.trim();
  if (!message) return;

  const submitButton = chatForm.querySelector("button[type='submit']");
  if (!submitButton) return;
  submitButton.disabled = true;
  chatForm.dataset.submitting = "true";
  chatInput.disabled = true;
  chatFeedback.textContent = "";
  chatFeedback.dataset.state = "pending";
  appendMessage("message-user", message);
  const answerNode = appendMessage("message-bot message-pending", localizedChatCopy().pending, "RADO AI");
  chatInput.value = "";

  try {
    if (!chatForm.dataset.csrfToken) {
      await ensureChatSession();
      chatInitialization = Promise.resolve();
    } else {
      await chatInitialization;
    }
    const csrfToken = chatForm.dataset.csrfToken;
    if (!csrfToken) throw new Error(localizedChatCopy().session);

    const response = await fetch("/api/chat/stream", {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken,
      },
      body: JSON.stringify({ message }),
    });
    if (response.status === 403) {
      await ensureChatSession();
      throw new Error(localizedChatCopy().session);
    }
    if (!response.ok || !response.body) {
      const detail = await response.json().catch(() => ({}));
      if (response.status === 503) {
        throw new Error(detail.detail || localizedChatCopy().error);
      }
      throw new Error(detail.detail || localizedChatCopy().error);
    }
    const newCsrf = response.headers.get("X-CSRF-Token");
    if (newCsrf) chatForm.dataset.csrfToken = newCsrf;

    if (response.status === 503) {
      const errorBody = await response.clone().json().catch(() => ({}));
      throw new Error(errorBody.detail || localizedChatCopy().error);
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
        if (eventName === "action") {
          const payload = JSON.parse(data);
          const action = payload.action;
          if (action === "show_consultation_slots") {
            if (!Array.isArray(payload.slots) || payload.slots.length === 0) continue;
            appendConsultationSlots(payload.slots);
          }
          if (action === "no_consultation_slots") {
            chatMessages.querySelector(".consultation-slots-message")?.remove();
            delete chatForm.dataset.bookingSlotsShown;
          }
          if (action === "request_telegram_contact") {
            appendMessage("message-bot", localizedChatCopy().telegramPrompt, "RADO AI");
            appendTelegramContactForm();
            chatInput.disabled = true;
            chatForm.hidden = false;
            chatForm.style.display = "flex";
            chatForm.classList.add("chat-form-slots");
            chatForm.dataset.bookingSlotsShown = "true";
            chatInput.value = "";
            chatInput.placeholder = "";
            chatForm.querySelector("button[type='submit']")?.setAttribute("hidden", "");
          }
        } else if (eventName === "error") {
          streamError = JSON.parse(data).message || localizedChatCopy().error;
        } else if (!eventName) {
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
    buffer += decoder.decode();
    if (buffer.trim()) {
      const lines = buffer.split("\n");
      const eventName = lines.find((line) => line.startsWith("event:"))?.slice(6).trim();
      const data = lines.find((line) => line.startsWith("data:"))?.slice(5).trim();
      if (eventName === "action" && data) {
        const payload = JSON.parse(data);
        if (payload.action === "show_consultation_slots") {
          if (Array.isArray(payload.slots) && payload.slots.length > 0) {
             appendConsultationSlots(payload.slots);
          }
        }
      } else if (!eventName && data) {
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
    if (!answer && !streamError && !chatMessages.querySelector(".consultation-slots-message")) {
      throw new Error(localizedChatCopy().noAnswer);
    }
    if (streamError) throw new Error(streamError);
    if (answer) answerNode.classList.remove("message-pending");
    else answerNode.remove();
    chatFeedback.textContent = "";
  } catch (error) {
    answerNode.remove();
    chatFeedback.textContent = error instanceof TypeError
      ? localizedChatCopy().connection
      : error.message;
    chatFeedback.dataset.state = "error";
  } finally {
    delete chatForm.dataset.submitting;
    const slotsAreBeingShown = Boolean(chatForm.dataset.bookingSlotsShown);
    const chatIsCompleted = Boolean(chatMessages.querySelector(".telegram-contact-form"));
    chatInput.disabled = slotsAreBeingShown || chatIsCompleted;
    chatForm.hidden = chatIsCompleted;
    chatForm.style.display = chatIsCompleted ? "none" : "flex";
    if (slotsAreBeingShown && !chatIsCompleted) {
      chatInput.value = "";
      chatInput.placeholder = "";
      chatInput.disabled = true;
      chatForm.classList.add("chat-form-slots");
      chatInput.value = "";
      chatInput.placeholder = "";
      submitButton.hidden = true;
    }
    if (!slotsAreBeingShown && !chatIsCompleted) {
      chatForm.classList.remove("chat-form-slots");
      submitButton.hidden = false;
      submitButton.disabled = false;
      chatInput.placeholder = chatInput.dataset[
        `placeholder${document.documentElement.lang === "ru" ? "Ru" : "En"}`
      ] || "";
    } else {
      submitButton.disabled = chatInput.disabled;
    }
    if (!chatInput.disabled) chatInput.focus();
  }
});
