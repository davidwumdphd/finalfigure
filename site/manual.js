const search = document.querySelector(".lookup input");
const book = document.querySelector(".book");
const content = document.getElementById("content");
const chapters = [...content.querySelectorAll(".level2")];
const links = [...document.querySelectorAll(".chapters a")];
const results = document.getElementById("matches");
const picker = document.createElement("select");
picker.setAttribute("aria-label", "Browse topics");
for (const link of links) picker.add(new Option(link.textContent, link.hash));
document.querySelector("aside").append(picker);

for (const heading of content.querySelectorAll("h3, h4")) {
  const link = document.createElement("a");
  link.href = "#" + heading.parentElement.id;
  link.append(...heading.childNodes);
  heading.append(link);
}

// Each search result points to the smallest matching topic.
const index = [...content.querySelectorAll("section[id], details[id]")].map(node => {
  const title = node.querySelector("summary code, h2, h3, h4")?.textContent || node.querySelector("summary").textContent;
  const body = [...node.querySelectorAll("summary > span, p, pre, li, td, th")]
    .filter(child => child.closest("section, details") === node)
    .map(child => child.textContent).join(" ").replace(/\s+/g, " ").trim();
  const chapter = node.closest(".level2")?.querySelector("h2").textContent;
  const lead = node.querySelector(":scope > summary > span, :scope > p")?.textContent || "";
  return { id: node.id, title, chapter, body, lead };
});

function reveal(scroll) {
  const target = document.getElementById(location.hash.slice(1));
  const chapter = target?.closest(".level2") || chapters[0];
  for (const item of chapters) item.hidden = item !== chapter;
  for (const link of links) {
    if (link.hash === "#" + chapter.id) link.setAttribute("aria-current", "location");
    else link.removeAttribute("aria-current");
  }
  picker.value = "#" + chapter.id;
  search.value = "";
  content.hidden = false;
  results.hidden = true;
  if (target?.matches("details")) target.open = true;
  if (scroll && target && content.contains(target)) {
    target.tabIndex = -1;
    target.focus({ preventScroll: true });
    target.scrollIntoView({ behavior: "instant" });
  }
}

function find() {
  const query = search.value.trim().toLowerCase().replace(/\(\)$/, "");
  results.hidden = !query;
  content.hidden = Boolean(query);
  const list = results.lastElementChild;
  list.replaceChildren();
  if (!query) return;
  const phrase = query.replace(/[-_]/g, " ");
  const words = phrase.split(/\s+/);
  const matches = [];
  for (const item of index) {
    const title = item.title.toLowerCase();
    const text = (title + " " + item.body.toLowerCase()).replace(/[-_]/g, " ");
    if (!words.every(word => text.includes(word))) continue;
    let score = 4;
    if (title === query || title === "ff." + query) score = 0;
    else if (title.includes(query) || title.replace(/[-_]/g, " ").includes(phrase)) score = 1;
    else if (item.lead.toLowerCase().includes(phrase)) score = 2;
    else if (text.includes(phrase)) score = 3;
    matches.push({ item, score });
  }
  for (const { item } of matches.sort((a, b) => a.score - b.score)) {
    const link = document.createElement("a");
    link.href = "#" + item.id;
    const name = document.createElement("strong");
    name.textContent = item.title;
    link.append(name);
    if (item.chapter && item.title !== item.chapter) {
      const group = document.createElement("small");
      group.textContent = item.chapter;
      link.append(group);
    }
    const excerpt = document.createElement("span");
    const position = item.body.toLowerCase().indexOf(words[0]);
    const start = position > 84 ? item.body.lastIndexOf(" ", position - 42) + 1 : 0;
    const end = start + 155;
    excerpt.textContent = (start ? "… " : "") + item.body.slice(start, end) + (end < item.body.length ? "…" : "");
    if (item.body) link.append(excerpt);
    list.append(link);
  }
  results.firstElementChild.textContent = matches.length
    ? matches.length + (matches.length === 1 ? " result" : " results")
    : "No matches. Try a shorter search.";
  if (book.getBoundingClientRect().top < 0) book.scrollIntoView({ behavior: "instant" });
}

search.addEventListener("input", find);
search.addEventListener("keydown", event => {
  if (event.key === "Enter" && !results.hidden) results.querySelector("a")?.click();
});
picker.addEventListener("change", () => { location.hash = picker.value; });
document.addEventListener("click", event => {
  const link = event.target.closest('a[href^="#"]');
  if (link && link.hash === location.hash && !event.ctrlKey && !event.metaKey) {
    event.preventDefault();
    reveal(true);
  }
});
window.addEventListener("hashchange", () => reveal(true));
reveal(Boolean(location.hash));

// Use the original SVG and the browser's own scrolling, focus trap and Escape handling.
function enablePlotZoom(images) {
  const viewer = document.createElement("dialog");
  viewer.className = "plot-viewer";
  viewer.setAttribute("aria-label", "Enlarged plot");
  viewer.innerHTML = `
    <form method="dialog">
      <button type="button">Fit plot</button>
      <button>Close</button>
    </form>
    <div class="plot-pan" tabindex="0" aria-label="Plot" role="region"></div>`;
  document.body.append(viewer);
  const fit = viewer.querySelector('button[type="button"]');
  const pan = viewer.querySelector(".plot-pan");

  function updateFitButton() {
    if (viewer.open && !pan.classList.contains("fitted")) {
      fit.hidden = pan.scrollWidth <= pan.clientWidth && pan.scrollHeight <= pan.clientHeight;
    }
  }
  window.addEventListener("resize", updateFitButton);
  fit.addEventListener("click", () => {
    const fitted = pan.classList.toggle("fitted");
    fit.textContent = fitted ? "Enlarge" : "Fit plot";
    updateFitButton();
  });
  viewer.addEventListener("click", event => {
    if (event.target === viewer) viewer.close();
  });

  for (const image of images) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "enlarge";
    button.setAttribute("aria-label", "Enlarge plot. " + image.alt);
    button.setAttribute("aria-haspopup", "dialog");
    image.before(button);
    button.append(image, "Enlarge");
    button.addEventListener("click", event => {
      const box = image.getBoundingClientRect();
      const width = Math.ceil(Math.max(image.naturalWidth * 1.5, box.width * 2));
      viewer.style.setProperty("--plot-width", width + "px");
      const enlarged = image.cloneNode();
      enlarged.width = width;
      enlarged.height = Math.round(width * box.height / box.width);
      pan.replaceChildren(enlarged);
      pan.classList.remove("fitted");
      fit.textContent = "Fit plot";
      button.focus({ preventScroll: true });
      viewer.showModal();
      updateFitButton();
      pan.focus({ preventScroll: true });
      // Keep the tapped detail in view. Keyboard opens at the start of the axes.
      const tapped = event.target === image && event.detail > 0;
      const x = tapped ? (event.clientX - box.left) / box.width : 0;
      const y = tapped ? (event.clientY - box.top) / box.height : 1;
      pan.scrollLeft = x * width - pan.clientWidth / 2;
      pan.scrollTop = y * enlarged.height - pan.clientHeight / 2;
    });
  }
}

const plots = content.querySelectorAll("img");
if (plots.length) enablePlotZoom(plots);
