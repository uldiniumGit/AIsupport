const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
const stepDuration = 700;
const positionNames = ["far-left", "left", "front", "right", "far-right"];

function pose(x, y, tilt, roll, scale, brightness, zIndex) {
  return {
    transform: `translate(${x}%, ${y}%) rotateY(${tilt}deg) rotateZ(${roll}deg) scale(${scale})`,
    filter: `brightness(${brightness})`,
    zIndex,
  };
}

// Positions are relative to the front card, never to the order of the HTML.
function slot(offset, pair, portfolio) {
  const sign = Math.sign(offset);
  if (!offset) return pose(0, 0, 0, 0, 1, 1, 5);
  if (pair) return pose(35 * sign, 1, -19 * sign, 6 * sign, .82, .68, 3);
  if (Math.abs(offset) === 2) {
    return { ...pose(65 * sign, 3, -28 * sign, 6 * sign, .66, 1, 2), opacity: .38 };
  }
  const side = pose(40 * sign, 1, -19 * sign, 3.5 * sign, .82, 1, 3);
  // Lift the dark tones without blending the rear screenshot into this card.
  // Keep brightness first to interpolate smoothly with the other slots.
  if (portfolio) return { ...side, filter: "brightness(1) contrast(.47) brightness(1.36)", opacity: 1 };
  return { ...side, opacity: .62 };
}

function transitionFrames(from, to, pair, portfolio) {
  const start = slot(from, pair, portfolio);
  const end = slot(to, pair, portfolio);
  if (!from || !to) {
    // Separate the facing edges before handing the foreground to the next card.
    const side = from || to;
    const middle = pose(36.5 * side, 0, -34 * side, 0, .85, pair ? .87 : 1, 4);
    const before = from ? 4 : 5;
    const after = from ? 5 : 4;
    return [
      { opacity: pair && from ? 0 : 1, ...start, zIndex: before },
      { ...middle, zIndex: before, opacity: 1, offset: .499 },
      { ...middle, zIndex: after, opacity: 1, offset: .501 },
      { opacity: pair && to ? 0 : 1, ...end, zIndex: after },
    ];
  }
  if (Math.sign(from) !== Math.sign(to)) {
    // Only the outermost card crosses the deck. Keep it behind both rows.
    const middle = { ...pose(0, 4, 0, 0, .52, 1, 1), opacity: 0 };
    return [{ ...start, zIndex: 1 }, middle, { ...end, zIndex: 1 }];
  }
  return [{ ...start, zIndex: 3 }, { ...end, zIndex: 3 }];
}

function bindParallax(stage, slides) {
  const layers = slides.map(slide => ({ slide, x: 0, y: 0 }));
  let targetX = 0, targetY = 0;
  let frame = 0, previous = 0;
  let visible = false;

  function draw(now) {
    frame = 0;
    // Use elapsed time so the response stays consistent across refresh rates.
    const amount = 1 - Math.exp(-Math.max(0, Math.min(50, now - previous)) / 105);
    previous = now;
    let moving = false;
    for (const layer of layers) {
      const position = layer.slide.dataset.position;
      const depth = position === "front" ? 1 : position.startsWith("far-") ? .15 : .35;
      const dx = targetX * depth - layer.x;
      const dy = targetY * depth - layer.y;
      const settled = Math.abs(dx) + Math.abs(dy) < .01;
      layer.x += settled ? dx : dx * amount;
      layer.y += settled ? dy : dy * amount;
      layer.slide.style.translate = `${layer.x}px ${layer.y}px`;
      moving ||= !settled;
    }
    if (moving) frame = requestAnimationFrame(draw);
  }

  function schedule() {
    if (!visible || frame || reducedMotion.matches) return;
    previous = performance.now();
    frame = requestAnimationFrame(draw);
  }

  function reset() {
    targetX = targetY = 0;
    if (visible && !reducedMotion.matches && !document.hidden) {
      schedule();
      return;
    }
    cancelAnimationFrame(frame);
    frame = 0;
    for (const layer of layers) {
      layer.x = layer.y = 0;
      layer.slide.style.translate = "";
    }
  }

  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    if (!visible) reset();
  }).observe(stage);
  document.addEventListener("pointermove", event => {
    if (!visible || event.pointerType !== "mouse" || event.buttons || reducedMotion.matches) return;
    targetX = (event.clientX / window.innerWidth - .5) * 16;
    targetY = (event.clientY / window.innerHeight - .5) * 10;
    schedule();
  }, { passive: true });
  document.documentElement.addEventListener("pointerleave", reset);
  stage.addEventListener("pointerdown", reset);
  window.addEventListener("blur", reset);
  document.addEventListener("visibilitychange", reset);
  reducedMotion.addEventListener("change", reset);
  return schedule;
}

function initCarousel(stage) {
  const pair = stage.classList.contains("gallery");
  const portfolio = Boolean(stage.closest("[data-featured]"));
  const slides = [...stage.querySelectorAll(pair ? "figure" : ".showcase-slide")];
  const refreshDepth = pair ? null : bindParallax(stage, slides);
  const count = slides.length;
  const radius = Math.floor(count / 2);
  let active = 0;
  let pending = 0;
  let moving = false;
  let drag = null;
  let suppressClick = false;
  let track = null;
  let images = [];
  let lastWheel = -Infinity;

  function offset(index, center) {
    return (index - center + count + radius) % count - radius;
  }

  function viewerImage(index) {
    const source = slides[index].querySelector("img");
    const image = new Image();
    image.alt = source.alt;
    image.src = source.src;
    return image;
  }

  function openViewer(dialog) {
    track = document.createElement("div");
    images = slides.map((_, i) => viewerImage(i));
    track.append(images[active]);
    dialog.replaceChildren(track);
    dialog.showModal();
    lastWheel = -Infinity;
    const controls = new AbortController();
    bindGestures(dialog, controls.signal);
    dialog.addEventListener("click", (event) => {
      if (!suppressClick || !event.detail) dialog.close();
    }, { signal: controls.signal });
    dialog.addEventListener("keydown", (event) => {
      if (event.key === "ArrowLeft") requestSteps(-1);
      if (event.key === "ArrowRight") requestSteps(1);
    }, { signal: controls.signal });
    dialog.addEventListener("close", () => {
      controls.abort();
      pending = 0;
      if (drag) finishDrag({ pointerId: drag.id, type: "pointercancel" });
      track = null;
      images = [];
      dialog.replaceChildren();
    }, { once: true });
  }

  function layout() {
    if (track) {
      images[active].style.transform = "";
      track.replaceChildren(images[active]);
    }
    slides.forEach((slide, i) => {
      if (pair) {
        slide.hidden = i !== active;
      } else {
        const distance = offset(i, active);
        slide.dataset.position = positionNames[distance + 2];
        Object.assign(slide.style, { opacity: 1 }, slot(distance, pair, portfolio));
      }
    });
    refreshDepth?.();
    if (pair) stage.querySelector("output").value = (active + 1) + " / " + count;
  }

  function animateStep(direction) {
    function animate(node, frames) {
      const animation = node.animate(frames, {
        duration: stepDuration,
        easing: "cubic-bezier(.42, 0, .58, 1)",
        fill: "both",
      });
      animation.pause();
      animation.currentTime = 0;
      return animation;
    }

    const animations = slides.map((slide, i) => {
      const from = pair ? (i === active ? 0 : direction) : offset(i, active);
      const to = pair ? (i === active ? -direction : 0) : offset(i, active + direction);
      if (pair) slide.hidden = false;
      return animate(slide, transitionFrames(from, to, pair, portfolio));
    });
    // Scrub both views on the same timeline, including reversals during a drag.
    if (track) {
      const next = images[(active + direction + count) % count];
      next.style.transform = `translateX(${direction * 100}%)`;
      track.replaceChildren(images[active], next);
      animations.push(animate(track, [
        { transform: "translateX(0)" },
        { transform: `translateX(${-direction * 100}%)` },
      ]));
    }
    return animations;
  }

  async function settle(direction, animations, commit = true) {
    moving = true;
    if (commit) active = (active + direction + count) % count;
    for (const animation of animations) {
      if (commit) animation.play();
      else animation.reverse();
    }
    await Promise.all(animations.map(animation => animation.finished));
    layout();
    animations.forEach(animation => animation.cancel());
    moving = false;
    runNext();
  }

  function runNext() {
    if (moving || drag || !pending) return;
    if (reducedMotion.matches) {
      active = (active + pending + count) % count;
      pending = 0;
      layout();
      return;
    }
    const direction = Math.sign(pending);
    pending -= direction;
    settle(direction, animateStep(direction));
  }

  function requestSteps(steps) {
    pending = steps;
    runNext();
  }

  function wheel(event) {
    if (event.ctrlKey || event.metaKey || !event.cancelable) return;
    event.preventDefault();
    const delta = Math.abs(event.deltaX) > Math.abs(event.deltaY) ? event.deltaX : event.deltaY;
    if (drag || !delta || event.timeStamp - lastWheel < 350) return;
    if (event.deltaMode === WheelEvent.DOM_DELTA_PIXEL && Math.abs(delta) < 4) return;
    lastWheel = event.timeStamp;
    requestSteps(Math.sign(delta));
  }

  stage.addEventListener("click", (event) => {
    const button = event.target.closest("[data-step]");
    if (button) {
      requestSteps(Number(button.dataset.step));
      return;
    }
    if (moving || (suppressClick && event.detail > 0)) {
      event.preventDefault();
      return;
    }
    const slide = event.target.closest(".showcase-slide");
    if (slide && slide !== slides[active]) {
      event.preventDefault();
      requestSteps(offset(slides.indexOf(slide), active));
      return;
    }
    const dialog = document.querySelector("#image-viewer");
    if (!event.target.closest("a[data-image]") || !dialog?.showModal ||
        event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    openViewer(dialog);
  });

  function startDrag(event) {
    const surface = event.currentTarget;
    if (!event.isPrimary || event.button !== 0 || drag || event.target.closest("button")) return;
    suppressClick = moving && surface === stage;
    if (moving) return;
    if (event.pointerType === "mouse") event.preventDefault();
    drag = { id: event.pointerId, start: event.clientX, surface, width: surface.clientWidth };
    const target = event.target.closest("a") || surface;
    target.setPointerCapture(drag.id);
  }

  function moveDrag(event) {
    if (drag?.id !== event.pointerId) return;
    const dx = event.clientX - drag.start;
    if (!suppressClick && Math.abs(dx) < 6) return;
    suppressClick = true;
    drag.surface.classList.add("dragging");
    if (reducedMotion.matches) return;
    const direction = -Math.sign(dx) || drag.direction;
    if (direction !== drag.direction) {
      drag.animations?.forEach(animation => animation.cancel());
      drag.direction = direction;
      drag.animations = animateStep(direction);
    }
    const progress = Math.min(.98, Math.abs(dx) / (drag.width * .45));
    drag.animations.forEach(animation => { animation.currentTime = progress * stepDuration; });
  }

  function finishDrag(event) {
    if (drag?.id !== event.pointerId) return;
    const { start, width, direction, animations } = drag;
    drag.surface.classList.remove("dragging");
    drag = null;
    const dx = event.clientX - start;
    const commit = event.type === "pointerup" && Math.abs(dx) >= Math.min(48, width * .09);
    if (commit) suppressClick = true;
    if (animations) settle(direction, animations, commit);
    else if (commit) requestSteps(-Math.sign(dx));
  }

  function bindGestures(surface, signal) {
    surface.addEventListener("wheel", wheel, { passive: false, signal });
    surface.addEventListener("dragstart", event => event.preventDefault(), { signal });
    surface.addEventListener("pointerdown", startDrag, { signal });
    surface.addEventListener("pointermove", moveDrag, { signal });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
      surface.addEventListener(type, finishDrag, { signal });
    }
  }

  bindGestures(stage);
  layout();
}

document.querySelectorAll(".showcase-stage, .gallery").forEach(initCarousel);

window.addEventListener("rado-language-change", ({ detail: { language } }) => {
  document.querySelectorAll("img[data-demo]").forEach((image) => {
    image.src = new URL(image.dataset.demo + "-" + language + ".webp", image.src).href;
  });
});
