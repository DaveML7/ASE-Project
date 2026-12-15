const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

// The real gateway names its API version on every answer: the fake one does the same.
const SERVER_VERSION = /const API_VERSION = "([^"]+)"/.exec(fs.readFileSync(path.join(__dirname, "../../frontend/api.js"), "utf8"))[1];
const header = (values) => (name) => (name === "X-API-Version" ? SERVER_VERSION : values[name] ?? null);

// The page loads these scripts in this order; the tests evaluate them as one program.
const source = ["api.js", "views.js", "history.js", "select.js", "battle.js", "monster_names.js", "profile_edit.js", "social.js", "session.js", "app.js"]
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
        _text: "",
        get textContent() {
          return this._text + this.children.map((child) => child.textContent).join("");
        },
        set textContent(value) {
          this._text = value;
          this.children = [];
        },
      });
    }
    return elements.get(id);
  };
  // Signed out, the page loads the public catalogue at start: answer it here, so each test
  // only sees the history requests it is about.
  const catalogue = { ok: true, status: 200, headers: { get: header({}) }, text: async () => "[]" };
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
          handlers: {},
          attributes: {},
          addEventListener(type, handler) {
            this.handlers[type] = handler;
          },
          setAttribute(name, value) {
            this.attributes[name] = String(value);
          },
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
  return { ok: true, status: 200, headers: { get: header({ Link: link }) }, text: async () => JSON.stringify([{ id, outcome: "win", summary }]) };
}

test("Older uses the cursor exactly and stops at the final page", async () => {
  const urls = [];
  const { context, element } = browser(async (url) => {
    urls.push(url);
    return urls.length === 1 ? page(2, '<?before=9007199254740993&limit=50>; rel="next"') : page(1);
  });
  await context.loadHistory();
  assert.equal(element("older-history").disabled, false);
  await vm.runInContext("loadHistory(historyPage + 1)", context);
  assert.match(urls[0], /\/history\?limit=5$/);
  assert.match(urls[1], /\/history\?limit=5&before=9007199254740993$/);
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
  assert.match(urls[1], /\/history\?limit=5&before=7$/);
  assert.equal(element("older-history").disabled, true, "no older page is left");
  await element("older-history").handlers.click();
  assert.equal(urls.length, 3, "a disabled Older must not be able to restart from the newest page");
});

test("Newer goes back with the cursor of the page before, and the page number follows", async () => {
  const urls = [];
  const links = ['<?before=30&limit=5>; rel="next"', '<?before=20&limit=5>; rel="next"', '<?before=30&limit=5>; rel="next"'];
  const { context, element } = browser(async (url) => {
    urls.push(url);
    return page(urls.length, links[urls.length - 1] ?? null);
  });
  await context.loadHistory();
  assert.equal(element("newer-history").disabled, true, "nothing is newer than the first page");
  await element("older-history").handlers.click();
  assert.equal(element("history-page").textContent, "Page 2");
  assert.equal(element("newer-history").disabled, false);
  await element("newer-history").handlers.click();
  assert.match(urls[2], /\/history\?limit=5$/, "page 1 again, from the newest");
  assert.equal(element("history-page").textContent, "Page 1");
  assert.equal(element("newer-history").disabled, true);
});

test("Choosing 10 per page asks the server for 10, starting again from the newest", async () => {
  const urls = [];
  const { context, element } = browser(async (url) => {
    urls.push(url);
    return page(urls.length, '<?before=3&limit=5>; rel="next"');
  });
  await context.loadHistory();
  await element("older-history").handlers.click();
  await element("history-size").handlers.change({ target: { value: "10" } });
  await new Promise((done) => setTimeout(done, 10));
  assert.match(urls[2], /\/history\?limit=10$/);
  assert.equal(element("history-page").textContent, "Page 1");
});

test("A fled encounter is shown as fled, not as a defeat", () => {
  const { context } = browser(async () => page(1));
  const row = vm.runInContext('renderHistoryEntry({ id: 3, outcome: "fled", summary: { wild_monster: "Dewlet", team: [] } })', context);
  assert.match(row.textContent, /^#3 Fled against Dewlet/);
});
