// Shared by every page: loading figures, and the list that jumps to them.
const nav = document.querySelector("nav");
const links = [...document.querySelectorAll("nav a")];
const sections = [...document.querySelectorAll("section")];
let active = 0;
// Whether scrolling changes the marked figure.
let follow = () => true;

/** Load one figure, ready to draw with its embedded fonts, and its exact size. */
async function load(url) {
  const response = await fetch(url);
  const file = await response.blob();
  const text = await file.text();
  if (!response.ok) throw new Error(text);
  const svg = new DOMParser().parseFromString(text, "image/svg+xml");
  const invalid = svg.querySelector("parsererror");
  if (invalid) throw new Error((invalid.querySelector("div") ?? invalid).textContent.trim());
  if (!(svg.documentElement instanceof SVGSVGElement)) throw new Error("The file is not an SVG drawing.");

  const image = new Image();
  image.src = URL.createObjectURL(file);
  await image.decode();
  if (!image.naturalWidth || !image.naturalHeight) throw new Error("The figure has no size.");
  const { width, height } = svg.documentElement;
  return { image, size: [width.baseVal.value, height.baseVal.value] };
}

function showError(section, message) {
  const error = section.querySelector(".error");
  error.textContent = message;
  error.hidden = false;
}

function setActive(index) {
  active = index;
  links.forEach((link, i) => (i === index ? link.setAttribute("aria-current", "true") : link.removeAttribute("aria-current")));
  sections.forEach((section, i) => section.classList.toggle("active", i === index));
  const link = links[index];
  if (link.offsetTop < nav.scrollTop || link.offsetTop + link.offsetHeight > nav.scrollTop + nav.clientHeight) {
    nav.scrollTop = link.offsetTop - nav.clientHeight / 2;
  }
}

/** Mark the figure that is in view. */
function track() {
  if (!sections.length || !follow()) return;
  const atEnd = window.scrollY > 0 && window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 1;
  const reached = sections.filter(section => section.getBoundingClientRect().top <= window.innerHeight * 0.35).length;
  const index = atEnd ? sections.length - 1 : Math.max(reached - 1, 0);
  if (index !== active || !links[index].hasAttribute("aria-current")) setActive(index);
}
window.addEventListener("scroll", track, { passive: true });
track();

/** Go to the figure named in the address. The figures give the page its height, so call this once they are drawn. */
function arrive() {
  document.getElementById(decodeURIComponent(location.hash.slice(1)))?.scrollIntoView({ behavior: "instant" });
  track();
}

