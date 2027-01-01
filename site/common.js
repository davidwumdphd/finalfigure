const menu = document.querySelector(".menu");
const navigation = document.getElementById("navigation");

function closeMenu() {
  menu.setAttribute("aria-expanded", "false");
}

menu.addEventListener("click", () => {
  menu.setAttribute("aria-expanded", String(menu.getAttribute("aria-expanded") !== "true"));
});
document.addEventListener("click", event => {
  if (!menu.contains(event.target)) closeMenu();
});
document.addEventListener("focusin", event => {
  if (event.target !== menu && !navigation.contains(event.target)) closeMenu();
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && menu.getAttribute("aria-expanded") === "true") {
    closeMenu();
    menu.focus();
  }
});

// Local HTTP previews can lack Clipboard access. Leave the text selected if copying fails.
async function copyCode(pre, setup) {
  const prefix = setup && !pre.textContent.startsWith(setup.textContent) ? setup.textContent + "\n\n" : "";
  if (navigator.clipboard) {
    try {
      await navigator.clipboard.writeText(prefix + pre.textContent);
      return true;
    } catch {
      // The browser may require a selection.
    }
  }
  // Keep the complete example visible and selected if the browser blocks copying.
  const extra = document.createTextNode(prefix);
  pre.prepend(extra);
  const selection = window.getSelection();
  selection.selectAllChildren(pre);
  const copied = document.execCommand("copy");
  if (!copied) return false;
  extra.remove();
  selection.removeAllRanges();
  return true;
}

const exampleSetup = document.querySelector("#setup pre");
const languages = { python: "Python", console: "Terminal", markdown: "Markdown", json: "JSON", toml: "TOML" };
for (const pre of document.querySelectorAll(".start pre, .manual pre:not(.signature)")) {
  const setup = pre.dataset.language === "Python" && pre !== exampleSetup ? exampleSetup : null;
  const caption = setup ? "Copy with setup" : "Copy";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "copy";
  button.textContent = caption;
  button.setAttribute("aria-live", "polite");
  if (pre.closest(".start")) {
    pre.previousElementSibling.append(button);
  } else {
    const block = document.createElement("div");
    block.className = "sample";
    const language = pre.dataset.language || languages[pre.className] || "Code";
    pre.before(block);
    if (language === "Terminal" && /^.{1,36}$/.test(pre.textContent.trim())) {
      block.classList.add("compact");
      pre.setAttribute("aria-label", "Terminal command");
      block.append(pre, button);
    } else {
      const label = document.createElement("span");
      label.textContent = language;
      block.append(label, button, pre);
    }
    pre.tabIndex = 0;
  }
  let reset;
  button.addEventListener("click", async () => {
    const copied = await copyCode(pre, setup);
    button.textContent = copied ? "Copied" : "Select and copy";
    button.toggleAttribute("data-done", copied);
    clearTimeout(reset);
    reset = setTimeout(() => {
      button.textContent = caption;
      button.removeAttribute("data-done");
    }, 2000);
  });
}
