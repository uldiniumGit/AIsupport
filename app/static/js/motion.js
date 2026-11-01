const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

if (!reduceMotion.matches && "IntersectionObserver" in window) {
  const revealTargets = document.querySelectorAll(
    ".intro-strip, .section-heading, .use-case, .demo-copy, .chat-preview, .capability-grid article, .process-inner > div, .process-list li, .contact-copy, .contact-placeholder",
  );

  revealTargets.forEach((element, index) => {
    element.dataset.reveal = "";
    const siblingIndex = element.parentElement
      ? Array.from(element.parentElement.children).indexOf(element)
      : index;
    if (siblingIndex > 0 && siblingIndex <= 3) {
      element.dataset.revealDelay = String(siblingIndex);
    }
  });

  document.documentElement.classList.add("motion-ready");

  const observer = new IntersectionObserver(
    (entries, currentObserver) => {
      for (const entry of entries) {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          currentObserver.unobserve(entry.target);
        }
      }
    },
    { threshold: 0.12, rootMargin: "0px 0px -40px 0px" },
  );

  revealTargets.forEach((element) => observer.observe(element));
}
