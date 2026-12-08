const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

// The page loads these scripts in this order; the tests evaluate them as one program.
const source = ["api.js", "views.js", "history.js", "app.js"]
  .map((file) => fs.readFileSync(path.join(__dirname, "../../frontend", file), "utf8"))
  .join("\n");

function browser(fetch) {
  const elements = new Map();
  const element = (id) => {
    if (!elements.has(id)) {
      const handlers = {};
      elements.set(id, {
        handlers,
        children: [],
        addEventListener(type, handler) {
          handlers[type] = handler;
        },
        replaceChildren(...items) {
          this.children = items;
        },
        get textContent() {
          return this.children.map((child) => child.textContent).join("");
        },
      });
    }
    return elements.get(id);
  };
  // Signed out, the page loads the public catalogue at start: answer it here, so each test
  // only sees the history requests it is about.
  const catalogue = { ok: true, status: 200, headers: { get: () => null }, text: async () => "[]" };
  const context = vm.createContext({
    fetch: (url, options) => (String(url).endsWith("/monsters") ? Promise.resolve(catalogue) : fetch(url, options)),
    document: {
      getElementById: element,
      // just enough of a DOM for the history rows: text only, nothing is parsed as HTML
      createElement() {
        const node = {
          children: [],
          dataset: {},
          style: {},
          className: "",
          _text: "",
          append(...items) {
            this.children.push(...items);
          },
          get textContent() {
            return this._text + this.children.map((c) => (typeof c === "string" ? c : c.textContent)).join("");
          },
          set textContent(value) {
            this._text = value;
            this.children = [];
          },
        };
        return node;
      },
    },
    sessionStorage: { getItem() {} },
    // the page uses a request timeout, so the sandbox needs the same browser globals
    AbortController,
    setTimeout,
    clearTimeout,
  });
  vm.runInContext(source, context);
  vm.runInContext('state.token = "first-token"', context);
  return { context, element };
}

function page(id, link = null) {
  const summary = { wild_monster: "Dewlet", team: ["Cinderpup"] };
  return { ok: true, status: 200, headers: { get: () => link }, text: async () => JSON.stringify([{ id, outcome: "win", summary }]) };
}

test("Older uses the cursor exactly and stops at the final page", async () => {
  const urls = [];
  const { context, element } = browser(async (url) => {
    urls.push(url);
    return urls.length === 1 ? page(2, '<?before=9007199254740993&limit=50>; rel="next"') : page(1);
  });
  await context.loadHistory();
  assert.equal(element("older-history").disabled, false);
  await vm.runInContext("loadHistory(historyBefore)", context);
  assert.match(urls[1], /\/history\?before=9007199254740993$/);
  assert.match(element("history").textContent, /^#1 /);
  assert.equal(element("older-history").disabled, true);
});

test("A pending response cannot restore another session's history", async () => {
  let resolve;
  const { context, element } = browser(() => new Promise((done) => { resolve = done; }));
  const old = context.loadHistory();
  vm.runInContext('clearHistory(); state.token = "second-token"', context);
  resolve(page(5));
  await old;
  assert.equal(element("history").textContent, "");
  assert.equal(element("older-history").disabled, true);
});

test("Clicking Older on the last page leaves the button disabled", async () => {
  const urls = [];
  const { context, element } = browser(async (url) => {
    urls.push(url);
    return urls.length === 1 ? page(2, '<?before=7&limit=50>; rel="next"') : page(1);
  });
  await context.loadHistory();
  assert.equal(element("older-history").disabled, false);
  await element("older-history").handlers.click(); // the real wiring, through once()
  assert.match(urls[1], /\/history\?before=7$/);
  assert.equal(element("older-history").disabled, true, "no older page is left");
  await element("older-history").handlers.click();
  assert.equal(urls.length, 3, "a disabled Older must not be able to restart from the newest page");
});
