const $ = (selector, root = document) => [...root.querySelectorAll(selector)];
const calm = matchMedia("(prefers-reduced-motion: reduce)");
const MOVE = { duration: 520, easing: "cubic-bezier(.3, 0, .15, 1)" };

const drawings = new Map();
/** A fresh copy of a drawing in img/. Inline SVG uses the page's own font. */
async function drawing(name) {
  if (!drawings.has(name)) {
    drawings.set(name, fetch(`img/${name}.svg`).then(async (reply) => {
      if (!reply.ok) throw new Error(`img/${name}.svg: ${reply.status}`);
      return new DOMParser().parseFromString(await reply.text(), "image/svg+xml").documentElement;
    }));
  }
  return document.importNode(await drawings.get(name), true);
}

/** Runs once, shortly before the element scrolls into view. */
function whenNear(element, run) {
  const watcher = new IntersectionObserver((entries) => {
    if (!entries.some((entry) => entry.isIntersecting)) return;
    watcher.disconnect();
    run();
  }, { rootMargin: "600px" });
  watcher.observe(element);
}

// Start the trailer unless the visitor asked for less motion or data.
const film = document.getElementById("film");
if (!calm.matches && !navigator.connection?.saveData) {
  let paused = false; // by the visitor, not by scrolling away
  let away = false;
  film.addEventListener("pause", () => { if (!away) paused = true; });
  film.addEventListener("play", () => { paused = false; });
  new IntersectionObserver(([entry]) => {
    away = !entry.isIntersecting;
    if (away) film.pause();
    else if (!paused) film.play().catch(() => {}); // Browsers may refuse; the play button stays.
  }, { threshold: 0.2 }).observe(film);
}

// The figure beside its code.
const cells = document.getElementById("cells");
const saved = document.getElementById("saved");
const reset = document.getElementById("reset");

drawing("cells").then((svg) => {
  cells.append(svg);
  const find = (selector) => $(selector, svg);
  const yTitle = find('[data-id^="axis-y-title"]');
  const xTitle = find('[data-text="UMAP 1"]');
  const ticks = find('[data-id^="axis-"] > *').filter((node) => ![...xTitle, ...yTitle].some((title) => title.contains(node)));
  const labels = find("[data-ff-editable]");
  const parts = { dots: find('[data-id="series"]'), axes: [...ticks, ...find('[data-id^="grid"]')], x: xTitle, y: yTitle, labels };
  Object.values(parts).flat().forEach((node) => node.classList.add("part"));

  const light = (name) => {
    cells.classList.toggle("dim", Boolean(name));
    find(".lit").forEach((node) => node.classList.remove("lit"));
    parts[name]?.forEach((node) => node.classList.add("lit"));
  };
  let kept = null; // the line a click or tap keeps lit
  const lines = $("button.line");
  const keep = (line) => {
    kept = line;
    lines.forEach((other) => other.setAttribute("aria-pressed", String(other === line)));
    light(line?.dataset.part);
  };
  for (const line of lines) {
    line.addEventListener("pointerenter", (event) => event.pointerType === "mouse" && light(line.dataset.part));
    line.addEventListener("pointerleave", () => light(kept?.dataset.part));
    line.addEventListener("click", () => keep(kept === line ? null : line));
  }

  const { width, height } = svg.viewBox.baseVal;
  const home = labels.map((label) => label.getBBox());
  const moved = labels.map(() => ({ x: 0, y: 0 }));
  const place = (i, x, y) => {
    const box = home[i];
    const spot = moved[i];
    spot.x = Math.min(width - box.x - box.width, Math.max(-box.x, x));
    spot.y = Math.min(height - box.y - box.height, Math.max(-box.y, y));
    labels[i].setAttribute("transform", `translate(${spot.x} ${spot.y})`);
    const { ffItemKey, ffDx, ffDy } = labels[i].dataset;
    saved.textContent = `… "${ffItemKey}": {"position": {"mode": "pin", "dx_pt": ${(Number(ffDx) + spot.x).toFixed(1)}, "dy_pt": ${(Number(ffDy) + spot.y).toFixed(1)}}} …`;
    reset.disabled = false;
  };
  const point = (event) => new DOMPoint(event.clientX, event.clientY).matrixTransform(svg.getScreenCTM().inverse());
  labels.forEach((label, i) => {
    let from = null;
    label.setAttribute("tabindex", "0");
    label.setAttribute("role", "button");
    label.setAttribute("aria-label", `${label.dataset.ffItemKey} label. Move it with the arrow keys.`);
    // Safari ignores touch-action on SVG text and would scroll the page instead.
    label.addEventListener("touchstart", (event) => event.preventDefault(), { passive: false });
    label.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      keep(null);
      const at = point(event);
      from = { x: at.x - moved[i].x, y: at.y - moved[i].y };
      label.setPointerCapture(event.pointerId);
      label.classList.add("held");
    });
    label.addEventListener("pointermove", (event) => {
      if (!from) return;
      const at = point(event);
      place(i, at.x - from.x, at.y - from.y);
    });
    for (const end of ["pointerup", "pointercancel"]) {
      label.addEventListener(end, () => { from = null; label.classList.remove("held"); });
    }
    label.addEventListener("keydown", (event) => {
      const step = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[event.key];
      if (!step) return;
      event.preventDefault();
      place(i, moved[i].x + step[0], moved[i].y + step[1]);
    });
  });
  reset.addEventListener("click", () => {
    labels.forEach((label, i) => { moved[i] = { x: 0, y: 0 }; label.removeAttribute("transform"); });
    saved.textContent = saved.dataset.start;
    reset.disabled = true;
  });
});

/** Moves each panel from its old place to its new one while the two drawings fade. */
function rearrange(before, after) {
  const panels = (svg) => new Map($('[data-role="figure"]', svg).map((group) => [group.dataset.id, group]));
  const old = panels(before);
  const still = "translate(0px, 0px) scale(1, 1)";
  const onto = (a, b) => `translate(${b.x - a.x * b.width / a.width}px, ${b.y - a.y * b.height / a.height}px) scale(${b.width / a.width}, ${b.height / a.height})`;
  for (const [id, group] of panels(after)) {
    const a = old.get(id).getBBox();
    const b = group.getBBox();
    group.animate({ transform: [onto(b, a), still] }, MOVE);
    old.get(id).animate({ transform: [still, onto(a, b)] }, { ...MOVE, fill: "forwards" });
  }
  before.animate({ opacity: [1, 0] }, { ...MOVE, fill: "forwards" });
  return after.animate({ opacity: [0, 1] }, MOVE);
}

const wipe = (before, after) => after.animate({ clipPath: ["inset(0 100% 0 0)", "inset(0 0 0 0)"] }, { ...MOVE, duration: 700 });

/** Buttons that change a drawing. */
function chooser(id, change, chosen = () => {}) {
  const box = document.getElementById(id);
  const buttons = $(`[data-for="${id}"] button`);
  let latest = null;
  const show = async (button) => {
    if (button === latest) return;
    latest = button;
    buttons.forEach((other) => other.setAttribute("aria-pressed", String(other === button)));
    chosen(button);
    const svg = await drawing(button.dataset.drawing);
    if (latest !== button) return;
    const before = box.lastElementChild;
    box.append(svg);
    if (before && !calm.matches) await change(before, svg).finished;
    while (svg.previousElementSibling) svg.previousElementSibling.remove();
  };
  buttons.forEach((button) => button.addEventListener("click", () => show(button)));
  whenNear(box, () => {
    show(buttons.find((button) => button.getAttribute("aria-pressed") === "true"));
    buttons.forEach((button) => drawing(button.dataset.drawing));
  });
}
const rows = document.getElementById("rows");
chooser("page", rearrange, (button) => { rows.innerHTML = button.querySelector("template").innerHTML; });
const trialCode = document.getElementById("trial-code");
chooser("trial", wipe, (button) => { trialCode.textContent = button.querySelector("code").textContent; });

const versions = document.getElementById("versions");
whenNear(versions, () => {
  for (const box of $("[data-drawing]", versions)) drawing(box.dataset.drawing).then((svg) => box.prepend(svg));
});
const highlight = document.getElementById("highlight");
highlight.addEventListener("click", () => {
  const plain = document.getElementById("compare").classList.toggle("plain");
  highlight.querySelector(".action").textContent = plain ? "Show Changes" : "Hide Changes";
  highlight.querySelector(".status").textContent = plain ? "Off" : "On";
});

const first = document.getElementById("first");
whenNear(first, () => drawing("first").then((svg) => first.append(svg)));
