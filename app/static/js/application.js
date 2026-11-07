const form = document.querySelector("#booking-form");
const dateInput = document.querySelector("#booking-date");
const slotsContainer = document.querySelector("#booking-slots");
const slotsFeedback = document.querySelector("#booking-slots-feedback");
const slotInput = document.querySelector("#booking-slot-start");
const submitButton = document.querySelector("#booking-submit");
const feedback = document.querySelector("#booking-feedback");
const nextStep = document.querySelector("#booking-next-step");
const telegramLink = document.querySelector("#booking-telegram-link");
const retryButton = document.querySelector("#booking-retry");
const nextStepCopy = document.querySelector("#booking-next-step-copy");
var selectedSlot = null;
let latestTelegramUrl = "";
let activeReservationId = "";
let csrf = "";

const bookingCopy = {
  en: {
    chooseDate: "Choose a date to see available times.",
    loading: "Loading available times...",
    unavailable: "Could not load available times. Please try again.",
    empty: "No available times on this day. Choose another date.",
    pending: "Reserving this time...",
    fallback: "Could not start the reservation. Please try again.",
    retry: "Your reservation is still active. Use the button to open Telegram again.",
    slotConflict: "That time was just taken. Choose an updated available time.",
  },
  ru: {
    chooseDate: "Выберите дату, чтобы увидеть свободное время.",
    loading: "Загружаем свободное время...",
    unavailable: "Не удалось загрузить время. Попробуйте ещё раз.",
    empty: "На этот день свободного времени нет. Выберите другую дату.",
    pending: "Резервируем время...",
    fallback: "Не удалось создать резерв. Попробуйте ещё раз.",
    retry: "Резерв ещё активен. Повторно откройте Telegram по кнопке.",
    slotConflict: "Это время только что заняли. Выберите актуальный свободный слот.",
  },
};

function copy() {
  return bookingCopy[document.documentElement.lang] || bookingCopy.en;
}

function setSlotsFeedback(message) {
  slotsFeedback.textContent = message;
  slotsFeedback.dataset.runtimeText = "true";
}

function todayLocal() {
  const now = new Date(new Date().toLocaleString("en-US", { timeZone: "Europe/Moscow" }));
  const localTomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
  return `${localTomorrow.getFullYear()}-${String(localTomorrow.getMonth() + 1).padStart(2, "0")}-${String(localTomorrow.getDate()).padStart(2, "0")}`;
}

function updateSubmitState() {
  if (!submitButton || !form) return;
  if (nextStep && !nextStep.hidden) return;
  const requiredFieldsValid = [...form.querySelectorAll("[required]")]
    .filter((input) => input !== slotInput && input.type !== "hidden")
    .every((input) => input.checkValidity());
  submitButton.disabled = !selectedSlot || !requiredFieldsValid || Boolean(activeReservationId);
}

function formatSlot(isoDate) {
  return new Intl.DateTimeFormat(document.documentElement.lang, {
    timeZone: "Europe/Moscow",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(new Date(isoDate));
}

async function loadSlots() {
  const requestDate = dateInput.value;
  selectedSlot = null;
  slotInput.value = "";
  slotsContainer.replaceChildren();
  updateSubmitState();
  if (!dateInput.value) {
    setSlotsFeedback(copy().chooseDate);
    return;
  }
  setSlotsFeedback(copy().loading);
  try {
    const response = await fetch(`/api/bookings/slots?day=${encodeURIComponent(requestDate)}`);
    const result = await response.json();
    if (dateInput.value !== requestDate) return;
    if (!response.ok) throw new Error(result.detail || copy().unavailable);
    if (!result.slots.length) {
      setSlotsFeedback(copy().empty);
      return;
    }
    setSlotsFeedback("");
    result.slots.forEach((slot) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "slot-button";
      button.textContent = `${formatSlot(slot)} · UTC+03:00`;
      button.setAttribute("aria-pressed", "false");
      button.addEventListener("click", () => {
        slotsContainer.querySelectorAll(".slot-button").forEach((item) => {
          item.classList.remove("is-selected");
          item.setAttribute("aria-pressed", "false");
        });
        button.classList.add("is-selected");
        button.setAttribute("aria-pressed", "true");
        selectedSlot = slot;
        slotInput.value = slot;
        updateSubmitState();
      });
      slotsContainer.append(button);
    });
    slotsContainer.setAttribute(
      "aria-label",
      slotsContainer.dataset[`label${document.documentElement.lang === "en" ? "En" : "Ru"}`],
    );
  } catch (error) {
    if (dateInput.value !== requestDate) return;
    setSlotsFeedback(error instanceof TypeError || error instanceof SyntaxError
      ? copy().unavailable
      : error.message);
  }
}

function csrfToken() {
  const cookieName = document.querySelector("meta[name='csrf-cookie-name']")?.content || "ai_support_csrf";
  const value = document.cookie.split(";").map((cookie) => cookie.trim()).find((cookie) => cookie.startsWith(`${cookieName}=`));
  return value ? decodeURIComponent(value.slice(cookieName.length + 1)) : "";
}

async function ensureCsrfToken() {
  csrf = csrfToken();
  if (csrf) return csrf;
  const response = await fetch("/api/chat/session");
  const result = await response.json();
  if (!response.ok) throw new Error(copy().fallback);
  csrf = csrfToken();
  if (!csrf) throw new Error(copy().fallback);
  return csrf;
}

dateInput?.setAttribute("min", todayLocal());
dateInput?.addEventListener("change", loadSlots);
window.addEventListener("rado-language-change", () => {
  if (dateInput?.value) loadSlots();
  else if (slotsFeedback) {
    setSlotsFeedback(copy().chooseDate);
  }
  if (nextStepCopy) {
    nextStepCopy.textContent = nextStepCopy.dataset[document.documentElement.lang];
  }
});
form?.addEventListener("input", updateSubmitState);

form?.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!selectedSlot || !form.reportValidity()) return;
  const values = Object.fromEntries(new FormData(form).entries());
  const payload = {
    name: values.name,
    telegram_contact: values.telegram_contact,
    website_language: document.documentElement.lang,
    slot_start: selectedSlot,
    brief: {
      industry: values.industry,
      product_and_support_problem: values.product_and_support_problem,
      desired_outcome: values.desired_outcome,
    },
  };
  submitButton.disabled = true;
  feedback.textContent = copy().pending;
  feedback.dataset.state = "pending";
  try {
    await ensureCsrfToken();
    const response = await fetch("/api/bookings/reservations", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify(payload),
    });
    const result = await response.json();
    if (!response.ok) {
      if (response.status === 409) {
        const conflict = copy().slotConflict;
        feedback.textContent = conflict;
        feedback.dataset.state = "error";
        await loadSlots();
        feedback.textContent = conflict;
        feedback.dataset.state = "error";
        submitButton.disabled = false;
        return;
      }
      throw new Error(result.detail || copy().fallback);
    }
    if (!result.confirmation_url || !/^https:\/\/t\.me\//.test(result.confirmation_url)) {
      throw new Error(copy().fallback);
    }
    latestTelegramUrl = result.confirmation_url;
    activeReservationId = result.reservation_id;
    if (!activeReservationId) throw new Error(copy().fallback);
    csrf = csrfToken();
    telegramLink.href = latestTelegramUrl;
    form.querySelectorAll("input, textarea, button").forEach((control) => {
      if (control.id !== "booking-retry") control.disabled = true;
    });
    nextStep.hidden = false;
    feedback.textContent = "";
    telegramLink.focus();
    window.open(latestTelegramUrl, "_blank", "noopener,noreferrer");
  } catch (error) {
    feedback.textContent = error instanceof TypeError || error instanceof SyntaxError
      ? copy().fallback
      : error.message;
    feedback.dataset.state = "error";
    if (!activeReservationId) submitButton.disabled = false;
    else submitButton.disabled = true;
  }
});

retryButton?.addEventListener("click", async () => {
  if (!activeReservationId) return;
  try {
    await ensureCsrfToken();
    const response = await fetch(`/api/bookings/reservations/${encodeURIComponent(activeReservationId)}/retry`, {
      method: "POST",
      headers: { "X-CSRF-Token": csrf },
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || copy().fallback);
    if (!result.confirmation_url || !/^https:\/\/t\.me\//.test(result.confirmation_url)) {
      throw new Error(copy().fallback);
    }
    latestTelegramUrl = result.confirmation_url;
    telegramLink.href = latestTelegramUrl;
    form.querySelectorAll("input, textarea, button").forEach((control) => { control.disabled = true; });
    window.open(latestTelegramUrl, "_blank", "noopener,noreferrer");
    feedback.textContent = copy().retry;
    feedback.dataset.state = "pending";
  } catch (error) {
    feedback.textContent = error instanceof TypeError || error instanceof SyntaxError
      ? copy().fallback
      : error.message || copy().fallback;
    feedback.dataset.state = "error";
  }
});
