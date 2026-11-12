const chatForm = document.querySelector("#chat-form");
const chatMessages = document.querySelector("#chat-messages");
const chatFeedback = document.querySelector("#chat-feedback");
const chatInput = document.querySelector("#chat-message");
var selectedSlot = null;

const chatCopy = {
  en: {
    welcome: "Hi! Tell me about your business and the result you want to achieve with AI.",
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
    slotExpired: "The slot list expired. Updated times are shown below.",
    slotsEmpty: "No available times were found. Please contact us directly.",
  },
  ru: {
    welcome: "Здравствуйте! Расскажите о вашем бизнесе и результате, которого хотите достичь с помощью AI.",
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
    slotExpired: "Список времени устарел. Ниже показаны актуальные варианты.",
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

function appendTelegramContactForm({ scroll = true } = {}) {
  const existingForm = chatMessages.querySelector(".telegram-contact-form");
  if (existingForm) return existingForm;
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
      const bookingCsrf = response.headers.get("X-CSRF-Token");
      if (bookingCsrf) chatForm.dataset.csrfToken = bookingCsrf;
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || localizedChatCopy().error);
      confirmationUrl = result.confirmation_url;
      if (!confirmationUrl || !/^https:\/\/t\.me\//.test(confirmationUrl)) {
        throw new Error(localizedChatCopy().error);
      }
      feedback.textContent = localizedChatCopy().telegramSaved;
      appendTelegramConfirmationLink(confirmationUrl);
      input.disabled = true;
      button.remove();
      message.dataset.completed = "true";
      chatInput.disabled = false;
      chatForm.hidden = false;
      chatForm.style.display = "flex";
      chatForm.classList.remove("chat-form-slots");
      selectedSlot = null;
    } catch (error) {
      feedback.textContent = error.message || localizedChatCopy().telegramInvalid;
      button.disabled = false;
    }
  });
  form.append(label, input, button, feedback);
  message.append(form);
  chatMessages.append(message);
  if (scroll) chatMessages.scrollTop = chatMessages.scrollHeight;
  return message;
}

function appendTelegramConfirmationLink(confirmationUrl) {
  let message = chatMessages.querySelector(".telegram-confirmation-message");
  if (!message) {
    message = document.createElement("div");
    message.className = "message message-bot telegram-confirmation-message";
    const link = document.createElement("a");
    link.className = "telegram-confirmation-link";
    link.href = confirmationUrl;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = localizedChatCopy().openTelegram;
    message.append(link);
    chatMessages.append(message);
    chatMessages.scrollTop = chatMessages.scrollHeight;
  } else {
    const link = message.querySelector("a");
    if (link) link.href = confirmationUrl;
  }
  return message;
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
  const existingMessage = chatMessages.querySelector(".consultation-slots-message");
  if (existingMessage) {
    if (existingMessage.dataset.slotsKey === JSON.stringify(slots)) {
      return existingMessage;
    }
    const updatedCalendar = appendConsultationSlots(slots);
    const heading = updatedCalendar.querySelector("strong");
    const expiredNotice = existingMessage.querySelector(".consultation-slot-expired-notice");
    const days = updatedCalendar.querySelector(".consultation-slot-days");
    const feedback = updatedCalendar.querySelector(".telegram-contact-feedback");
    const button = updatedCalendar.querySelector("button.telegram-contact-submit");
    existingMessage.replaceChildren(
      ...(heading ? [heading] : []),
      ...(expiredNotice ? [expiredNotice] : []),
      ...(days ? [days] : []),
      ...(feedback ? [feedback] : []),
      ...(button ? [button] : []),
    );
    existingMessage.dataset.slotsKey = JSON.stringify(slots);
    updatedCalendar.remove();
    return existingMessage;
  }
  const message = document.createElement("div");
  message.className = "message message-bot consultation-slots-message";
  message.dataset.slotsKey = JSON.stringify(slots);
  chatForm.dataset.bookingSlotsShown = "true";
  chatInput.disabled = false;
  chatForm.classList.remove("chat-form-slots");
  chatInput.value = "";
  chatInput.placeholder = "";
  chatForm.hidden = false;
  chatForm.style.display = "flex";
  chatForm.classList.remove("chat-form-slots");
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
    return message;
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
  let hasSelection = false;
  const slotTimer = window.setTimeout(() => {
    if (message.isConnected && !hasSelection) {
      const scrollTop = chatMessages.scrollTop;
      const expiredMessage = appendMessage("message-bot", localizedChatCopy().slotExpired, "RADO AI");
      chatMessages.insertBefore(expiredMessage, message);
      message.remove();
      chatForm.hidden = false;
      chatForm.style.display = "flex";
      chatInput.disabled = false;
      chatForm.classList.remove("chat-form-slots");
      chatForm.querySelector("button[type='submit']")?.removeAttribute("hidden");
      chatMessages.scrollTop = scrollTop;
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
    const scrollTop = chatMessages.scrollTop;
    hasSelection = true;
    const csrfToken = chatForm.dataset.csrfToken;
    const response = await fetch("/api/agent/consultations/slot-selection", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
      body: JSON.stringify({ slot_start: selected }),
    });
    chatForm.dataset.bookingSlotsShown = "false";
    const newCsrf = response.headers.get("X-CSRF-Token");
    if (newCsrf) chatForm.dataset.csrfToken = newCsrf;
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      button.disabled = false;
      feedback.textContent = result.detail || localizedChatCopy().slotError;
      const updatedSlots = response.headers.get("X-Consultation-Slots");
      if (updatedSlots) {
        try {
          window.clearTimeout(slotTimer);
          const slots = JSON.parse(updatedSlots);
          if (Array.isArray(slots)) {
            const expiredNotice = document.createElement("p");
            expiredNotice.className = "consultation-slot-expired-notice";
            expiredNotice.textContent = localizedChatCopy().slotExpired;
            const existingNotice = message.querySelector(".consultation-slot-expired-notice");
            if (!existingNotice) message.insertBefore(expiredNotice, message.firstChild?.nextSibling || null);
            const updatedCalendar = appendConsultationSlots(slots);
            const heading = updatedCalendar.querySelector("strong");
            const days = updatedCalendar.querySelector(".consultation-slot-days");
            const updatedFeedback = updatedCalendar.querySelector(".telegram-contact-feedback");
            const updatedButton = updatedCalendar.querySelector("button.telegram-contact-submit");
            message.replaceChildren(
              ...(heading ? [heading] : []),
              ...(existingNotice ? [existingNotice] : [expiredNotice]),
              ...(days ? [days] : []),
              ...(updatedFeedback ? [updatedFeedback] : []),
              ...(updatedButton ? [updatedButton] : []),
            );
            message.dataset.slotsKey = JSON.stringify(slots);
            updatedCalendar.remove();
          }
        } catch (_error) {
          feedback.textContent = localizedChatCopy().slotError;
        }
      } else {
        chatForm.dataset.bookingSlotsShown = "true";
      }
      chatMessages.scrollTop = scrollTop;
      return;
    }
    selectedSlot = selected;
    hasSelection = true;
    window.clearTimeout(slotTimer);
    const selectedTime = document.createElement("p");
    selectedTime.className = "consultation-slot-selected";
    selectedTime.textContent = new Intl.DateTimeFormat(document.documentElement.lang, {
      dateStyle: "full", timeStyle: "short",
    }).format(new Date(selected));
    const calendarHeading = message.querySelector("strong");
    const expiryNotice = message.querySelector(".consultation-slot-expired-notice");
    if (calendarHeading) message.replaceChildren(calendarHeading, ...(expiryNotice ? [expiryNotice] : []), selectedTime);
    chatForm.hidden = false;
    chatForm.style.display = "flex";
    chatForm.classList.remove("chat-form-slots");
    chatInput.disabled = false;
    appendTelegramPrompt({ scroll: false });
    appendTelegramContactForm({ scroll: false });
    chatMessages.scrollTop = scrollTop;
    const chatSubmitButton = chatForm.querySelector("button[type='submit']");
    if (chatSubmitButton) {
      chatSubmitButton.hidden = false;
      chatSubmitButton.disabled = false;
    }
  });
  message.append(options, feedback, button);
  chatMessages.append(message);
  chatMessages.scrollTop = chatMessages.scrollHeight;
  return message;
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
  restoreBookingUi(result);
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

function restoreBookingUi(state, { scroll = true } = {}) {
  const scrollTop = chatMessages.scrollTop;
  if (state.confirmed) {
    const confirmedMessage = chatMessages.querySelector(".booking-confirmed-message");
    const appendedConfirmation = appendBookingConfirmation();
    if (confirmedMessage && appendedConfirmation === confirmedMessage) {
      chatMessages.append(confirmedMessage);
    } else {
      chatMessages.querySelector(".telegram-confirmation-message")?.remove();
      chatMessages.querySelector(".telegram-contact-form")?.remove();
      chatMessages.querySelector(".telegram-prompt-text")?.remove();
    }
    if (!scroll) chatMessages.scrollTop = scrollTop;
  } else if (state.slots_shown && Array.isArray(state.offered_slots) && state.offered_slots.length) {
    if (chatMessages.querySelector(".telegram-contact-form")) {
      if (!scroll) chatMessages.scrollTop = scrollTop;
      return;
    }
    appendConsultationSlots(state.offered_slots);
    chatForm.dataset.bookingSlotsShown = "true";
  } else if (state.selected_slot && state.telegram_pending) {
    selectedSlot = state.selected_slot;
    const slotsMessage = chatMessages.querySelector(".consultation-slots-message");
    if (slotsMessage && !slotsMessage.querySelector(".consultation-slot-selected")) {
      const selectedTime = document.createElement("p");
      selectedTime.className = "consultation-slot-selected";
      selectedTime.textContent = new Intl.DateTimeFormat(document.documentElement.lang, {
        dateStyle: "full", timeStyle: "short",
      }).format(new Date(state.selected_slot));
      const heading = slotsMessage.querySelector("strong");
      slotsMessage.replaceChildren(...(heading ? [heading, selectedTime] : [selectedTime]));
    }
    appendTelegramPrompt({ scroll: false });
    appendTelegramContactForm({ scroll: false });
    chatInput.disabled = false;
    chatForm.hidden = false;
    chatForm.style.display = "flex";
    chatForm.classList.remove("chat-form-slots");
    const submit = chatForm.querySelector("button[type='submit']");
    if (submit) {
      submit.hidden = false;
      submit.disabled = false;
    }
  } else if (state.confirmation_pending && state.confirmation_url) {
    appendTelegramConfirmationLink(state.confirmation_url);
    chatInput.disabled = false;
    chatForm.hidden = false;
    chatForm.style.display = "flex";
    chatForm.classList.remove("chat-form-slots");
    const contactForm = chatMessages.querySelector(".telegram-contact-form");
    if (contactForm) contactForm.dataset.completed = "true";
  } else if (state.confirmed) {
    appendBookingConfirmation();
    chatInput.disabled = false;
    chatForm.hidden = false;
    chatForm.style.display = "flex";
    chatForm.classList.remove("chat-form-slots");
    const submit = chatForm.querySelector("button[type='submit']");
    if (submit) {
      submit.hidden = false;
      submit.disabled = false;
    }
  }
  if (!scroll) chatMessages.scrollTop = scrollTop;
}

function appendTelegramPrompt({ scroll = true } = {}) {
  const prompt = localizedChatCopy().telegramPrompt;
  if (chatMessages.querySelector(".telegram-prompt-text")) return;
  const scrollTop = chatMessages.scrollTop;
  const message = appendMessage("message-bot", prompt, "RADO AI");
  message.classList.add("telegram-prompt-text");
  if (!scroll) chatMessages.scrollTop = scrollTop;
  return message;
}

function appendBookingConfirmation() {
  const existingMessage = chatMessages.querySelector(".booking-confirmed-message");
  if (existingMessage) return existingMessage;
  const message = appendMessage("message-bot booking-confirmed-message", localizedChatCopy().bookingConfirmed, "RADO AI");
  chatFeedback.textContent = localizedChatCopy().bookingConfirmed;
  chatFeedback.dataset.state = "success";
  chatInput.disabled = false;
  chatForm.hidden = false;
  chatForm.style.display = "flex";
  chatForm.classList.remove("chat-form-slots");
  const submit = chatForm.querySelector("button[type='submit']");
  if (submit) {
    submit.hidden = false;
    submit.disabled = false;
  }
  return message;
}

function restoreBookingConfirmation() {
  const scrollTop = chatMessages.scrollTop;
  const confirmationMessage = appendBookingConfirmation();
  chatMessages.append(confirmationMessage);
  chatMessages.querySelector(".telegram-confirmation-message")?.remove();
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

async function restoreConversation() {
  const response = await fetch("/api/chat/history", { credentials: "same-origin", cache: "no-store" });
  if (!response.ok) return;
  const data = await response.json();
  const scrollTop = chatMessages.scrollTop;
  chatMessages.querySelectorAll(".message-user, .message-bot:not(:first-child)").forEach((node) => node.remove());
  for (const item of data.history || []) {
    if (!item || !["user", "assistant"].includes(item.role) || typeof item.content !== "string") continue;
    appendMessage(item.role === "user" ? "message-user" : "message-bot", item.content, item.role === "assistant" ? "RADO AI" : "");
  }
  if (data.booking) restoreBookingUi(data.booking, { scroll: false });
  chatMessages.scrollTop = scrollTop;
}

async function restoreBookingState() {
  const response = await fetch("/api/chat/history", { credentials: "same-origin", cache: "no-store" });
  if (!response.ok) return;
  const data = await response.json();
  if (data.booking) restoreBookingUi(data.booking, { scroll: false });
}

chatInitialization = chatInitialization.then(async (token) => {
  const navigationType = performance.getEntriesByType("navigation")[0]?.type;
  if (token) {
    await restoreConversation();
    await restoreBookingState();
    if (!chatMessages.querySelector(":scope > .message-bot:first-child")) {
      const welcome = document.createElement("div");
      welcome.className = "message message-bot";
      const label = document.createElement("span");
      label.className = "bot-label";
      label.textContent = "RADO AI";
      const text = document.createElement("span");
      text.textContent = localizedChatCopy().welcome;
      welcome.append(label, document.createElement("br"), text);
      chatMessages.prepend(welcome);
    }
  }
  return token;
}).catch((error) => {
  chatFeedback.textContent = error.message || localizedChatCopy().session;
  chatFeedback.dataset.state = "error";
});

window.addEventListener("pageshow", (event) => {
  if (event.persisted) {
    chatInitialization = ensureChatSession().then(async (token) => {
      if (token) await restoreBookingState();
      return token;
    }).catch((error) => {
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
    if (!chatForm.dataset.csrfCookieToken) {
      chatForm.dataset.csrfCookieToken = document.cookie
        .split("; ")
        .find((item) => item.startsWith("ai_support_csrf="))
        ?.slice("ai_support_csrf=".length) || "";
    }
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
    const bookingState = response.headers.get("X-Chat-Booking-State");
    if (bookingState) restoreBookingUi(JSON.parse(bookingState));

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
            chatForm.dataset.bookingSlotsShown = "true";
          }
          if (action === "no_consultation_slots") {
            const slotsMessage = chatMessages.querySelector(".consultation-slots-message");
            if (slotsMessage) {
              const notice = document.createElement("p");
              notice.textContent = localizedChatCopy().slotsEmpty;
              slotsMessage.replaceChildren(notice);
            }
            chatForm.dataset.bookingSlotsShown = "false";
          }
          if (action === "request_telegram_contact") {
            const scrollTop = chatMessages.scrollTop;
            appendTelegramPrompt({ scroll: false });
            appendTelegramContactForm({ scroll: false });
            chatInput.disabled = false;
            chatForm.hidden = false;
            chatForm.style.display = "flex";
            chatForm.classList.remove("chat-form-slots");
            chatForm.dataset.bookingSlotsShown = "false";
            chatForm.querySelector("button[type='submit']")?.removeAttribute("hidden");
            chatForm.querySelector("button[type='submit']")?.removeAttribute("disabled");
            chatMessages.scrollTop = scrollTop;
          }
          if (action === "booking_confirmed") restoreBookingConfirmation();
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
            chatForm.dataset.bookingSlotsShown = "true";
          }
        }
        if (payload.action === "request_telegram_contact") {
          const scrollTop = chatMessages.scrollTop;
          appendTelegramPrompt({ scroll: false });
          appendTelegramContactForm({ scroll: false });
          chatForm.hidden = false;
          chatForm.style.display = "flex";
          chatForm.classList.remove("chat-form-slots");
          chatForm.dataset.bookingSlotsShown = "false";
          const submit = chatForm.querySelector("button[type='submit']");
          if (submit) {
            submit.hidden = false;
            submit.disabled = false;
          }
          chatMessages.scrollTop = scrollTop;
        }
        if (payload.action === "booking_confirmed") restoreBookingConfirmation();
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
    const slotsAreActive = Boolean(chatMessages.querySelector(".consultation-slots-message"));
    chatInput.disabled = false;
    chatForm.hidden = false;
    chatForm.style.display = "flex";
    if (slotsAreActive) {
      chatInput.value = "";
      chatInput.placeholder = chatInput.dataset[
        `placeholder${document.documentElement.lang === "ru" ? "Ru" : "En"}`
      ] || "";
      chatInput.disabled = false;
      chatForm.classList.remove("chat-form-slots");
      submitButton.hidden = false;
    }
    if (!slotsAreActive) {
      chatForm.classList.remove("chat-form-slots");
      submitButton.hidden = false;
      submitButton.disabled = false;
      chatInput.placeholder = chatInput.dataset[
        `placeholder${document.documentElement.lang === "ru" ? "Ru" : "En"}`
      ] || "";
    } else {
      chatInput.disabled = false;
      submitButton.disabled = false;
    }
    if (!chatInput.disabled) chatInput.focus();
  }
});
