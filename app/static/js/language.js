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

  languageToggle.textContent = selected === "en" ? "RU" : "EN";
  languageToggle.setAttribute("aria-label", selected === "en" ? "Switch language to Russian" : "Переключить язык на английский");

  const chatInput = document.querySelector("#chat-message");
  if (chatInput) {
    chatInput.placeholder = chatInput.dataset[`placeholder${selected === "en" ? "En" : "Ru"}`];
  }
}

languageToggle?.addEventListener("click", () => {
  setLanguage(document.documentElement.lang === "en" ? "ru" : "en");
});

setLanguage(currentLanguage());
