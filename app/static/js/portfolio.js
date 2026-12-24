window.addEventListener("rado-language-change", ({ detail: { language } }) => {
  document.querySelectorAll("a[data-image]").forEach((link) => {
    const image = link.querySelector("img");
    const source = new URL(link.dataset.image + "-" + language + ".webp", link.href);
    link.href = source.href;
    image.src = source.href;
    image.alt = language === "ru" ? image.dataset.altRu : image.dataset.altEn;
  });
});
