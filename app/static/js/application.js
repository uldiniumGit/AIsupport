const form = document.querySelector("#application-form");
const languageCopy = {
  en: {
    pending: "Sending your request...",
    fallback: "We couldn’t send your request. Please try again.",
    unavailable: "The service is temporarily unavailable. Please try again later.",
    contact: "Enter an email such as name@example.com, a Telegram @username, or a link like https://t.me/username.",
  },
  ru: {
    pending: "Отправляем заявку...",
    fallback: "Не удалось отправить заявку. Попробуйте ещё раз.",
    unavailable: "Сервис временно недоступен. Попробуйте позже.",
    contact: "Укажите email (name@example.com), Telegram-ник с @ (например, @username) или ссылку https://t.me/username.",
  },
};

function localizedFormCopy() {
  return languageCopy[document.documentElement.lang] || languageCopy.en;
}

function getRequestError(result) {
  if (Array.isArray(result.detail)) {
    const contactError = result.detail.find((item) => item.loc?.includes("contact"));
    if (contactError) return localizedFormCopy().contact;
    const firstMessage = result.detail.find((item) => typeof item.msg === "string")?.msg;
    return firstMessage || localizedFormCopy().fallback;
  }
  return typeof result.detail === "string" ? result.detail : localizedFormCopy().fallback;
}

const contactInput = form?.querySelector("[name='contact']");
contactInput?.addEventListener("input", () => contactInput.setCustomValidity(""));
contactInput?.addEventListener("invalid", () => {
  if (contactInput.validity.patternMismatch) {
    contactInput.setCustomValidity(localizedFormCopy().contact);
  }
});

form?.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!form.reportValidity()) return;

  const submitButton = form.querySelector("button[type='submit']");
  const feedback = document.querySelector("#application-feedback");
  const values = Object.fromEntries(new FormData(form).entries());

  submitButton.disabled = true;
  feedback.textContent = localizedFormCopy().pending;
  feedback.dataset.state = "pending";

  try {
    const response = await fetch("/api/applications", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(values),
    });

    const result = await response.json();
    if (!response.ok) {
      throw new Error(getRequestError(result));
    }

    feedback.textContent = result.message;
    feedback.dataset.state = "success";
    form.reset();
  } catch (error) {
    feedback.textContent = error instanceof TypeError
      ? localizedFormCopy().unavailable
      : error.message;
    feedback.dataset.state = "error";
  } finally {
    submitButton.disabled = false;
  }
});
