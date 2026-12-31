// Finding what differs. The old figure is drawn this many pixels wide, and the new one at the same scale.
const WIDTH = 2040;
const CELL = 24;
const PAD = 12;
// Out of 255.
const TOLERANCE = 4;
// How far a shifted shape may move, and how much its color may change where lines cross in another order.
const REACH = [-2, -1, 0, 1, 2];
const BLEND = 16;

/** The drawing area that holds both figures at one scale. */
function area([a, b]) {
  const scale = WIDTH / a.naturalWidth;
  return {
    scale,
    width: Math.ceil(Math.max(a.naturalWidth, b.naturalWidth) * scale),
    height: Math.ceil(Math.max(a.naturalHeight, b.naturalHeight) * scale),
  };
}

function pixels(image, { scale, width, height }) {
  const context = new OffscreenCanvas(width, height).getContext("2d", { willReadFrequently: true });
  context.fillStyle = "white";
  context.fillRect(0, 0, width, height);
  context.drawImage(image, 0, 0, image.naturalWidth * scale, image.naturalHeight * scale);
  return context.getImageData(0, 0, width, height).data;
}

/** Whether a color is a mix of two others, as at the edge of a shape. */
function mixes(color, one, other) {
  const step = other.map((value, i) => value - one[i]);
  const length = step.reduce((sum, value) => sum + value * value, 0);
  const along = step.reduce((sum, value, i) => sum + value * (color[i] - one[i]), 0);
  const part = length ? Math.min(1, Math.max(0, along / length)) : 0;
  return color.every((value, i) => Math.abs(value - one[i] - part * step[i]) <= BLEND);
}

/** Whether no color near the same place in the other image, or mix of two of them, matches this pixel. */
function moved(from, to, i, width) {
  const color = [from[i], from[i + 1], from[i + 2]];
  const [x, y, height] = [(i / 4) % width, Math.floor(i / 4 / width), to.length / 4 / width];
  const near = new Map();
  for (const row of REACH) {
    for (const column of REACH) {
      const inside = x + column >= 0 && x + column < width && y + row >= 0 && y + row < height;
      const at = i + 4 * (row * width + column);
      const other = inside ? [to[at], to[at + 1], to[at + 2]] : [255, 255, 255];
      if (mixes(color, other, other)) return false;
      near.set(other.join(), other);
    }
  }
  const colors = [...near.values()];
  return !colors.some((one, n) => colors.slice(n + 1).some(other => mixes(color, one, other)));
}

/** A box around every group of differing pixels, in fractions of the drawing area. */
function differences(images) {
  const drawing = area(images);
  const { width, height } = drawing;
  const [before, after] = images.map(image => pixels(image, drawing));

  const columns = Math.ceil(width / CELL);
  const cells = new Map();
  for (let i = 0; i < before.length; i += 4) {
    if (Math.max(Math.abs(before[i] - after[i]), Math.abs(before[i + 1] - after[i + 1]), Math.abs(before[i + 2] - after[i + 2])) <= TOLERANCE) continue;
    const x = (i / 4) % width;
    const y = Math.floor(i / 4 / width);
    const key = Math.floor(y / CELL) * columns + Math.floor(x / CELL);
    const { box, shift } = cells.get(key) ?? { box: [x, y, x, y], shift: true };
    cells.set(key, {
      box: [Math.min(box[0], x), Math.min(box[1], y), Math.max(box[2], x), Math.max(box[3], y)],
      shift: shift && !moved(before, after, i, width) && !moved(after, before, i, width),
    });
  }

  const regions = [];
  while (cells.size) {
    const [first] = cells.keys();
    const queue = [first];
    let [left, top, right, bottom] = [width, height, 0, 0];
    let shift = true;
    while (queue.length) {
      const key = queue.pop();
      const cell = cells.get(key);
      if (!cell) continue;
      cells.delete(key);
      const { box } = cell;
      shift &&= cell.shift;
      [left, top, right, bottom] = [Math.min(left, box[0]), Math.min(top, box[1]), Math.max(right, box[2]), Math.max(bottom, box[3])];
      for (const row of [-1, 0, 1]) {
        for (const column of [-1, 0, 1]) {
          const at = (key % columns) + column;
          if (at >= 0 && at < columns) queue.push(key + row * columns + column);
        }
      }
    }
    regions.push({
      x: (left - PAD) / width,
      y: (top - PAD) / height,
      width: (right - left + 2 * PAD) / width,
      height: (bottom - top + 2 * PAD) / height,
      shift,
    });
  }
  return regions;
}

/** Whether the sizes differ. The browser rounds an image's own size to whole pixels, so the written size counts too. */
function sizeDiffers([a, b]) {
  return a.image.naturalWidth !== b.image.naturalWidth || a.image.naturalHeight !== b.image.naturalHeight
    || a.size.some((length, i) => Math.abs(length - b.size[i]) > 0.01);
}

// The page.
const count = (n, noun) => `${n} ${noun}${n === 1 ? "" : "s"}`;

function setStatus(section, text, tone) {
  const status = section.querySelector(".status");
  status.textContent = text;
  status.dataset.tone = tone;
  if (text.includes("tiny shift")) {
    status.title = `Tiny shift: movement of at most two pixels with the old figure drawn ${WIDTH} pixels wide, or a faint color change.`;
  }
  if (text === "Match") {
    status.title = `No pixel differs by more than ${TOLERANCE} of 255 color levels.`;
  }
  const dot = links[sections.indexOf(section)].querySelector(".dot");
  dot.dataset.tone = tone;
  dot.title = text;
  dot.setAttribute("aria-label", text);
}

/** Put both figures on the page. Returns them, or nothing if either cannot be drawn. */
async function show(section) {
  const sheets = [...section.querySelectorAll(".sheet")];
  const results = await Promise.allSettled(sheets.map(sheet => load(sheet.href)));
  results.forEach(({ value }, i) => {
    if (!value) return;
    value.image.alt = sheets[i].dataset.alt;
    sheets[i].prepend(value.image);
  });
  const errors = results.flatMap(({ reason }, i) => (reason ? `${["Old", "New"][i]}: ${reason.message}` : []));
  if (errors.length) {
    setStatus(section, "Check failed", "no");
    showError(section, errors.join("\n"));
    return;
  }
  const figures = results.map(({ value }) => value);
  const { scale, width, height } = area(figures.map(({ image }) => image));
  figures.forEach(({ image }, i) => {
    sheets[i].style.aspectRatio = `${width} / ${height}`;
    image.style.width = `${(100 * image.naturalWidth * scale) / width}%`;
  });
  section.classList.toggle("resized", sizeDiffers(figures));
  return figures;
}

function check(section, figures) {
  const regions = differences(figures.map(({ image }) => image));
  for (const boxes of section.querySelectorAll(".boxes")) {
    boxes.replaceChildren(...regions.map(region => {
      const box = document.createElement("i");
      box.classList.toggle("shift", region.shift);
      for (const [side, key] of [["left", "x"], ["top", "y"], ["width", "width"], ["height", "height"]]) {
        box.style[side] = `${100 * region[key]}%`;
      }
      return box;
    }));
  }
  const shifts = regions.filter(({ shift }) => shift).length;
  const changes = regions.length - shifts;
  const found = [];
  let tone = "ok";
  if (shifts) tone = "shift";
  if (changes) {
    found.push(count(changes, "difference"));
    tone = "flag";
  }
  if (sizeDiffers(figures)) {
    found.push("size differs");
    tone = "flag";
  }
  if (shifts) found.push(count(shifts, "tiny shift"));
  setStatus(section, found.join(", ") || "Match", tone);
}

const boxSwitch = document.querySelector(".switch");
function toggleBoxes() {
  const on = boxSwitch.getAttribute("aria-checked") !== "true";
  boxSwitch.setAttribute("aria-checked", on);
  document.body.dataset.boxes = on ? "on" : "off";
}
boxSwitch.addEventListener("click", toggleBoxes);
// Works wherever the focus is, such as on a figure name that was just clicked. Enter still presses a button.
window.addEventListener("keydown", event => {
  if (event.key !== " " || event.shiftKey || event.ctrlKey || event.altKey || event.metaKey) return;
  event.preventDefault();
  if (!event.repeat) toggleBoxes();
});

const shown = sections.map(show);
void Promise.all(shown).then(arrive);
for (const [i, section] of sections.entries()) {
  const figures = await shown[i];
  if (!figures) continue;
  // Let the page draw and respond between checks.
  await new Promise(resolve => setTimeout(resolve));
  try {
    check(section, figures);
  } catch (error) {
    setStatus(section, "Check failed", "no");
    showError(section, String(error));
  }
}
