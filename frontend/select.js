// Drop-down menus. Every <select> of the page stays in the DOM as the source of truth (its value,
// its options, its label), so forms, tests and assistive tools keep working; this file draws a
// button and a list in its place. An <option> may carry data-detail (a second line),
// data-element (a coloured dot) and data-level (1-10: pips for a difficulty).

// Turn one <select> into a button that opens a listbox; `redraw` follows later changes.
function enhanceSelect(select) {
  const wrap = document.createElement("div");
  wrap.className = "dropdown";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "dropdown-button";
  button.setAttribute("aria-haspopup", "listbox");
  button.setAttribute("aria-expanded", "false");
  const list = document.createElement("ul");
  list.className = "dropdown-list";
  list.setAttribute("role", "listbox");
  list.tabIndex = -1;
  list.hidden = true;
  const id = select.id || `dropdown-${Math.random().toString(36).slice(2, 8)}`;
  list.id = `${id}-list`;
  button.setAttribute("aria-controls", list.id);
  select.parentNode.insertBefore(wrap, select);
  wrap.append(button, list, select);
  select.classList.add("dropdown-native");
  select.tabIndex = -1;
  select.setAttribute("aria-hidden", "true");
  const label = select.id && document.querySelector(`label[for="${select.id}"]`);
  if (label) {
    button.id = `${id}-button`;
    list.setAttribute("aria-labelledby", label.id || button.id);
    label.addEventListener("click", (event) => {
      event.preventDefault();
      button.focus();
    });
  }

  let active = -1; // the row the keyboard is on

  const rows = () => [...list.children];
  const content = (option, withDetail) => {
    const box = document.createElement("span");
    box.className = "dropdown-text";
    const { element, detail, level } = option.dataset;
    if (element) {
      const dot = document.createElement("i");
      dot.className = "dropdown-dot";
      dot.dataset.element = element;
      box.append(dot);
    }
    const title = document.createElement("span");
    title.className = "dropdown-title";
    title.textContent = option.dataset.title || option.textContent;
    box.append(title);
    if (level) {
      const pips = document.createElement("span");
      pips.className = "dropdown-pips";
      pips.setAttribute("aria-label", `difficulty ${level} of ${MAX_DIFFICULTY}`);
      for (let i = 1; i <= MAX_DIFFICULTY; i += 1) {
        const pip = document.createElement("b");
        if (i <= Number(level)) pip.className = "on";
        pips.append(pip);
      }
      box.append(pips);
    }
    if (withDetail && detail) {
      const line = document.createElement("span");
      line.className = "dropdown-detail";
      line.textContent = detail;
      box.append(line);
    }
    return box;
  };

  // Draw the button and the rows again from the <select>.
  function redraw() {
    const options = [...select.options];
    const chosen = options.find((option) => option.value === select.value) ?? options[0];
    button.replaceChildren(
      chosen ? content(chosen, false) : document.createTextNode(""),
      Object.assign(document.createElement("span"), { className: "dropdown-chevron" }),
    );
    button.disabled = options.length === 0;
    list.replaceChildren(
      ...options.map((option, index) => {
        const row = document.createElement("li");
        row.id = `${list.id}-${index}`;
        row.className = "dropdown-option";
        row.setAttribute("role", "option");
        row.setAttribute("aria-selected", String(option === chosen));
        row.dataset.value = option.value;
        row.append(content(option, true));
        row.addEventListener("click", () => choose(index));
        return row;
      }),
    );
  }

  function setActive(index) {
    const all = rows();
    if (!all.length) return;
    active = (index + all.length) % all.length;
    all.forEach((row, i) => row.classList.toggle("active", i === active));
    button.setAttribute("aria-activedescendant", all[active].id);
    all[active].scrollIntoView?.({ block: "nearest" });
  }

  function open() {
    if (button.disabled) return;
    list.hidden = false;
    button.setAttribute("aria-expanded", "true");
    setActive([...select.options].findIndex((option) => option.value === select.value));
  }

  function close(refocus) {
    list.hidden = true;
    button.setAttribute("aria-expanded", "false");
    button.removeAttribute("aria-activedescendant");
    if (refocus) button.focus();
  }

  function choose(index) {
    const option = select.options[index];
    close(true);
    if (!option || option.value === select.value) return;
    select.value = option.value;
    redraw();
    select.dispatchEvent(new Event("change", { bubbles: true }));
  }

  button.addEventListener("click", () => (list.hidden ? open() : close(false)));
  button.addEventListener("keydown", (event) => {
    const keys = ["ArrowDown", "ArrowUp", "Home", "End", "Enter", " ", "Escape", "Tab"];
    if (!keys.includes(event.key)) return;
    if (list.hidden) {
      if (event.key === "Escape" || event.key === "Tab") return;
      event.preventDefault();
      open();
      return;
    }
    if (event.key === "Tab") return close(false);
    event.preventDefault();
    if (event.key === "Escape") close(true);
    else if (event.key === "ArrowDown") setActive(active + 1);
    else if (event.key === "ArrowUp") setActive(active - 1);
    else if (event.key === "Home") setActive(0);
    else if (event.key === "End") setActive(rows().length - 1);
    else choose(active); // Enter or Space
  });
  document.addEventListener("click", (event) => {
    if (!list.hidden && !wrap.contains(event.target)) close(false);
  });
  // Options replaced by the page, or a value set by the page: draw again.
  new MutationObserver(redraw).observe(select, { childList: true });
  select.addEventListener("change", redraw);
  redraw();
  return { redraw };
}

// Enhance every <select> of the page (a browser without the needed APIs keeps the native ones).
function enhanceSelects() {
  if (typeof document.querySelectorAll !== "function" || typeof MutationObserver === "undefined") return [];
  return [...document.querySelectorAll("select")].map(enhanceSelect);
}
