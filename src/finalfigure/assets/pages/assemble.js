/** Move the caption to a page of its own when it does not fit under the figure, and say when either is too tall for a page. */
function placeCaption(section) {
  const [first, second] = section.querySelectorAll(".margins");
  const caption = section.querySelector(".caption");
  const heights = [section.querySelector(".figure").offsetHeight, caption.offsetHeight];
  const room = first.clientHeight + 0.5;
  const fits = heights[0] + heights[1] <= room;
  (fits ? first : second).append(caption);
  second.parentElement.hidden = fits;
  section.querySelector(".overflow").hidden = Math.max(...heights) <= room;
}

/** Draw a figure at its printed size, in fractions of a page 816 pixels (8.5 inches) wide. */
async function show(section) {
  const link = section.querySelector(".figure");
  try {
    const { image, size } = await load(link.href);
    image.alt = link.dataset.alt;
    image.style.width = `${(100 * size[0]) / 816}cqw`;
    link.append(image);
  } catch (error) {
    showError(section, error.message);
  }
  // A page that is not on screen yet gets no resize events, and it can still be printed.
  placeCaption(section);
  new ResizeObserver(() => placeCaption(section)).observe(section.querySelector(".margins"));
}

// Two figures side by side. The left one is the active figure.
let right = -1;
const isSide = () => document.body.dataset.layout === "side";

function choose(side, index) {
  const other = side ? active : right;
  if (index === other) [active, right] = [right, active];
  else if (side) right = index;
  else active = index;
  arrange();
}

function picker(side) {
  const current = side ? right : active;
  const box = document.createElement("div");
  box.className = "picker";
  const select = document.createElement("select");
  select.ariaLabel = `${side ? "Right" : "Left"} figure`;
  select.append(...links.map((link, i) => new Option(link.textContent, i, false, i === current)));
  select.addEventListener("change", () => choose(side, Number(select.value)));
  const steps = [[-1, "Previous", "‹"], [1, "Next", "›"]].map(([step, name, sign]) => {
    // Step over the figure on the other side.
    let index = current + step;
    if (index === (side ? active : right)) index += step;
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = sign;
    button.ariaLabel = button.title = `${name} ${side ? "right" : "left"} figure`;
    button.disabled = !sections[index];
    button.addEventListener("click", () => {
      choose(side, index);
      const replaced = document.querySelectorAll(".picker")[side];
      const same = replaced.querySelectorAll("button")[step < 0 ? 0 : 1];
      (same.disabled ? replaced.querySelector("select") : same).focus();
    });
    return button;
  });
  box.append(select, ...steps);
  return box;
}

/** Show the figures for the chosen layout. */
function arrange() {
  document.querySelectorAll(".picker").forEach(box => box.remove());
  const chosen = isSide() ? [active, right] : [];
  const pages = document.querySelector(".pages");
  pages.append(...(isSide() ? chosen.map(i => sections[i]) : sections));
  sections.forEach((section, i) => { section.hidden = isSide() && !chosen.includes(i); });
  chosen.forEach((i, side) => sections[i].prepend(picker(side)));
  setActive(active);
}

function press(button) {
  for (const other of button.parentElement.children) other.setAttribute("aria-pressed", other === button);
}
for (const button of document.querySelectorAll(".segments button")) {
  button.disabled = button.dataset.layout === "side" && sections.length < 2;
  button.addEventListener("click", () => {
    const index = active;
    press(button);
    Object.assign(document.body.dataset, button.dataset);
    if (button.dataset.layout) {
      if (right === index || right < 0) right = index + 1 < sections.length ? index + 1 : index - 1;
      arrange();
    }
    sections[index].scrollIntoView({ behavior: "instant" });
  });
}

// Printing lays the page out again, which must not change the figure being printed.
let paused = false;
window.addEventListener("beforeprint", () => { paused = true; });
window.addEventListener("afterprint", () => { paused = false; });
follow = () => !paused && !isSide();

void Promise.all(sections.map(show)).then(arrive);
