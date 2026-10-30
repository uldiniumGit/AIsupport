const form = document.querySelector("#application-form");

form?.addEventListener("submit", async (event) => {
  event.preventDefault();

  const submitButton = form.querySelector("button[type='submit']");
  const feedback = document.querySelector("#application-feedback");
  const values = Object.fromEntries(new FormData(form).entries());

  submitButton.disabled = true;
  feedback.textContent = "Отправляем заявку...";
  feedback.dataset.state = "pending";

  try {
    const response = await fetch("/api/applications", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(values),
    });

    const result = await response.json();
    if (!response.ok) {
      throw new Error(result.detail || "Не удалось отправить заявку.");
    }

    feedback.textContent = result.message;
    feedback.dataset.state = "success";
    form.reset();
  } catch (error) {
    feedback.textContent = error instanceof TypeError
      ? "Сервис временно недоступен. Попробуйте отправить заявку позже."
      : error.message;
    feedback.dataset.state = "error";
  } finally {
    submitButton.disabled = false;
  }
});
