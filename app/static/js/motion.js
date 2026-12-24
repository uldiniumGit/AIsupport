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

// A single travelling swell with variable spacing. All rows share the same
// phase progression, so neighboring crests bend without crossing one another.
function createCurrent(width, height, cell) {
  const base = new Float32Array(width * height);
  const sin = new Float32Array(width);
  const cos = new Float32Array(width);
  const k = 2 * Math.PI / 302;
  return function sample(time) {
    const travel = 76 * time + 11 * Math.sin(time * .72);
    for (let x = 0; x < width; x++) {
      const px = x * cell;
      const spacing = 34 * Math.sin(px * .008 - .39 * time) + 9 * Math.sin(px * .013 - .86 * time);
      const phase = k * (px - travel + spacing);
      sin[x] = Math.sin(phase);
      cos[x] = Math.cos(phase);
    }
    for (let y = 0; y < height; y++) {
      const py = y * cell;
      const bend = 30 * Math.sin(py * .009 + time * .54) + 8 * Math.sin(py * .021 - time * .36);
      const angle = k * (py * .09 + bend);
      const a = Math.sin(angle);
      const b = Math.cos(angle);
      for (let x = 0, i = y * width; x < width; x++, i++) {
        const crest = 1 + cos[x] * b - sin[x] * a;
        base[i] = .56 * (crest * crest - 1.5);
      }
    }
    return base;
  };
}

function attachWaterSurface(section) {
  const canvas = document.createElement("canvas");
  canvas.className = "water-swell";
  canvas.setAttribute("aria-hidden", "true");
  const context = canvas.getContext("2d");
  const tint = canvas.cloneNode();
  tint.className = "water-saturation";
  const tintContext = tint.getContext("2d");
  if (!context || !tintContext) return;
  section.querySelector(".water-current").append(canvas);
  section.append(tint);

  const cell = 3;
  const lifetime = 2400;
  const step = 1000 / 60;
  const trailTint = 72 * 2;
  const splashTint = 72 * 4;
  let width, height, waves, clicks, pixels, saturation, sampleCurrent, pressure;
  canvas.width = canvas.height = tint.width = tint.height = 1;
  let left, right, top, bottom;
  let lastClick = -Infinity;
  let lastMove = -Infinity;
  let lastPoint = null;
  let lastStep = 0;
  let lastRender = -Infinity;
  let frame = 0;
  let visible = false;

  function createField() {
    return { current: new Float32Array(width * height), previous: new Float32Array(width * height) };
  }

  function resize(rect) {
    if (!rect.width || !rect.height) return;
    if (width === Math.ceil(rect.width / cell) && height === Math.ceil(rect.height / cell)) return;
    width = canvas.width = tint.width = Math.ceil(rect.width / cell);
    height = canvas.height = tint.height = Math.ceil(rect.height / cell);
    sampleCurrent = createCurrent(width, height, cell);
    pixels = context.createImageData(width, height);
    waves = clicks = lastPoint = pressure = saturation = null;
  }

  function updateCurrent() {
    cancelAnimationFrame(frame);
    frame = 0;
    const active = visible && !document.hidden && !reduceMotion.matches;
    section.classList.toggle("water-paused", !active);
    if (active) {
      resize(canvas.getBoundingClientRect());
      frame = requestAnimationFrame(draw);
    } else if (width) {
      width = 0;
      canvas.width = canvas.height = tint.width = tint.height = 1;
      sampleCurrent = pixels = waves = clicks = lastPoint = pressure = saturation = null;
    }
  }
  const visibility = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    updateCurrent();
  });
  visibility.observe(section);
  new ResizeObserver(updateCurrent).observe(section);
  reduceMotion.addEventListener("change", updateCurrent);
  document.addEventListener("visibilitychange", updateCurrent);

  function disturb(cx, cy, splash = false) {
    const radius = splash ? 21 : 10;
    left = Math.max(1, Math.min(left, cx - radius));
    right = Math.min(width - 2, Math.max(right, cx + radius));
    top = Math.max(1, Math.min(top, cy - radius));
    bottom = Math.min(height - 2, Math.max(bottom, cy + radius));
    for (let y = Math.max(1, cy - radius); y <= Math.min(height - 2, cy + radius); y++) {
      for (let x = Math.max(1, cx - radius); x <= Math.min(width - 2, cx + radius); x++) {
        const distance = (x - cx) ** 2 + (y - cy) ** 2;
        const r2 = distance / (radius * radius);
        if (r2 >= 1) continue;
        // A click raises a ring around the central depression, like a falling drop.
        const dip = (1 - r2) ** 3 * (splash ? 10 * (1 - 5 * r2) : 1);
        const i = y * width + x;
        waves.current[i] -= dip;
        waves.previous[i] -= dip;
        if (splash) {
          clicks.current[i] -= dip;
          clicks.previous[i] -= dip;
        }
      }
    }
  }

  // Evolve the deviation from the incoming swell. The pressure difference
  // P(base + ripple) - P(base) includes both the swell and the ripple.
  // P(h) = .20h + .09 sqrt(1 + h²) keeps wave speed bounded even on rapid clicks.
  function propagate(field, base) {
    const { current, previous } = field;
    const ripple = waves.current;
    for (let y = top; y <= bottom; y++) {
      for (let i = y * width + left; i <= y * width + right; i++) {
        if (!current[i]) {
          pressure[i] = 0;
          continue;
        }
        const h = base[i] + ripple[i];
        const coupling = (h + base[i]) / (Math.sqrt(1 + h * h) + Math.sqrt(1 + base[i] * base[i]));
        pressure[i] = current[i] * (.20 + .09 * coupling);
      }
    }
    for (let y = top; y <= bottom; y++) {
      for (let i = y * width + left; i <= y * width + right; i++) {
        const curvature = pressure[i - 1] + pressure[i + 1] + pressure[i - width] + pressure[i + width] - 4 * pressure[i];
        previous[i] = current[i] + .957 * (current[i] - previous[i]) + curvature;
      }
    }
    field.current = previous;
    field.previous = current;
  }

  function slopeAt(surface, i) {
    return surface[i - 1] - surface[i + 1] + surface[i - width] - surface[i + width];
  }

  function draw(now) {
    frame = 0;
    if (reduceMotion.matches || !width) return;
    if (waves && now - lastMove >= lifetime) {
      tintContext.clearRect(0, 0, width, height);
      waves = clicks = lastPoint = pressure = saturation = null;
    }
    if (!visible && !waves) return;
    frame = requestAnimationFrame(draw);
    if (!waves && now - lastRender < 1000 / 30 - 1) return;
    lastRender = now;
    const base = sampleCurrent(now / 1000);
    if (now - lastClick >= lifetime) clicks = null;
    if (waves) {
      lastStep = Math.max(lastStep, now - 4 * step);
      while (now - lastStep >= step) {
        // The four-neighbour stencil can spread at most one cell per step.
        left = Math.max(1, left - 1);
        right = Math.min(width - 2, right + 1);
        top = Math.max(1, top - 1);
        bottom = Math.min(height - 2, bottom + 1);
        // Track the click contribution separately only to weight the colour.
        if (clicks) propagate(clicks, base);
        propagate(waves, base);
        lastStep += step;
      }
      const fade = Math.min(1, (lifetime - now + lastMove) / 900);
      const surface = waves.current;
      const tintData = saturation.data;
      const splashField = clicks?.current;
      // sampleCurrent overwrites the entire base next frame, so reuse it for lighting.
      // The slope also lights the adjacent cell, including at the canvas edges.
      const x0 = left - 1, x1 = right + 1;
      for (let y = top; y <= bottom; y++) {
        const start = y * width + (y === 1 ? left : x0);
        const end = y * width + (y === height - 2 ? right : x1);
        for (let i = start; i <= end; i++) {
          base[i] += surface[i] * fade;
          const strength = Math.abs(surface[i]) + Math.abs(slopeAt(surface, i));
          const splash = splashField ? Math.abs(splashField[i]) + Math.abs(slopeAt(splashField, i)) : 0;
          const alpha = Math.min(1, strength) * trailTint + Math.min(1, splash) * (splashTint - trailTint);
          tintData[4 * i + 3] = alpha * fade;
        }
      }
      tintContext.putImageData(saturation, 0, 0, x0, top, x1 - x0 + 1, bottom - top + 1);
    }

    // Light the combined surface once. Opposing slopes cancel, aligned ones reinforce.
    const surface = base;
    const data = pixels.data;
    for (let y = 0; y < height; y++) {
      const up = y ? width : 0;
      const down = y < height - 1 ? width : 0;
      for (let x = 0, i = y * width; x < width; x++, i++) {
        const slope = surface[x ? i - 1 : i] - surface[x < width - 1 ? i + 1 : i]
          + surface[i - up] - surface[i + down];
        const light = slope > 0;
        data[4 * i] = data[4 * i + 1] = data[4 * i + 2] = light ? 255 : 0;
        data[4 * i + 3] = Math.min(1, Math.abs(slope) * 2.8) * (light ? 132 : 48);
      }
    }
    context.putImageData(pixels, 0, 0);
  }

  function interact(event) {
    const splash = event.type === "click";
    if (!visible || document.hidden || reduceMotion.matches || (event.pointerType && event.pointerType !== "mouse")) return;
    if (event.target.closest(".chat-widget, a, button, input, textarea, select, label")) {
      lastPoint = null;
      return;
    }
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    resize(rect);
    const x = Math.round((event.clientX - rect.left) / cell);
    const y = Math.round((event.clientY - rect.top) / cell);
    const now = performance.now();
    if (!waves || now - lastMove >= lifetime) {
      // Switch from the 30 fps background loop to a fresh interaction frame.
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(draw);
      if (waves) tintContext.clearRect(0, 0, width, height);
      pressure = new Float32Array(width * height);
      saturation = tintContext.createImageData(width, height);
      const data = saturation.data;
      for (let i = 0; i < data.length; i += 4) data[i] = 255;
      left = width;
      top = height;
      right = bottom = 0;
      waves = createField();
      clicks = lastPoint = null;
      lastStep = now;
    }
    if (splash) {
      clicks ??= createField();
      lastClick = now;
      disturb(x, y, true);
      lastPoint = null;
    } else {
      const continuing = lastPoint && now - lastMove < 120;
      const start = continuing ? lastPoint : { x, y };
      const distance = Math.hypot(x - start.x, y - start.y);
      if (continuing && distance < 3) return;
      const count = Math.max(1, Math.round(distance / 4));
      for (let n = 1; n <= count; n++) {
        const fraction = n / count;
        disturb(
          Math.round(start.x + (x - start.x) * fraction),
          Math.round(start.y + (y - start.y) * fraction),
        );
      }
      lastPoint = { x, y };
    }
    lastMove = now;
  }

  section.addEventListener("pointermove", interact);
  section.addEventListener("click", interact);
  section.addEventListener("pointerleave", () => { lastPoint = null; });
}

document.querySelectorAll(".intro-strip, .demo-section").forEach(attachWaterSurface);
