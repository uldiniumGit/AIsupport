const languageToggle = document.querySelector("#language-toggle");
const supportedLanguages = ["en", "ru"];

function currentLanguage() {
  const saved = localStorage.getItem("rado-language");
  return supportedLanguages.includes(saved) ? saved : "en";
}

function setLanguage(language) {
  const selected = supportedLanguages.includes(language) ? language : "en";
  document.documentElement.lang = selected;
  document.documentElement.dataset.language = selected;
  localStorage.setItem("rado-language", selected);

  document.querySelectorAll("[data-en][data-ru]").forEach((element) => {
    if (element.id === "booking-slots-feedback" && element.dataset.runtimeText === "true") return;
    const value = element.dataset[selected];
    if (element instanceof HTMLInputElement || element instanceof HTMLTextAreaElement) {
      element.placeholder = value;
    } else if (element instanceof HTMLButtonElement && element.querySelector("span")) {
      element.setAttribute("aria-label", value);
    } else {
      element.innerHTML = value;
    }
  });

  document.querySelectorAll("[data-title-en][data-title-ru]").forEach((element) => {
    element.title = element.dataset[`title${selected === "en" ? "En" : "Ru"}`];
  });

  document.querySelectorAll("[data-label-en][data-label-ru]").forEach((element) => {
    element.setAttribute("aria-label", element.dataset[`label${selected === "en" ? "En" : "Ru"}`]);
  });

  languageToggle.textContent = selected === "en" ? "RU" : "EN";
  languageToggle.setAttribute("aria-label", selected === "en" ? "Switch language to Russian" : "Переключить язык на английский");
  const title = document.querySelector("title[data-en][data-ru]");
  if (title) document.title = title.dataset[selected];

  const chatInput = document.querySelector("#chat-message");
  if (chatInput) {
    chatInput.placeholder = chatInput.dataset[`placeholder${selected === "en" ? "En" : "Ru"}`];
  }

  window.dispatchEvent(new CustomEvent("rado-language-change", { detail: { language: selected } }));
}

languageToggle?.addEventListener("click", () => {
  setLanguage(document.documentElement.lang === "en" ? "ru" : "en");
});

setLanguage(currentLanguage());
