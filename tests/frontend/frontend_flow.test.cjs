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

// A just-enough DOM: elements remember their children and text, nothing is parsed as HTML.
function node(tag = "div") {
  const n = {
    tag, children: [], dataset: {}, style: {}, className: "", hidden: false, disabled: false,
    value: "", handlers: {}, _text: "",
    attributes: {},
    addEventListener(type, handler) { this.handlers[type] = handler; },
    setAttribute(name, value) { this.attributes[name] = String(value); },
    append(...items) { this.children.push(...items); },
    replaceChildren(...items) { this.children = items; },
    get textContent() { return this._text + this.children.map((c) => (typeof c === "string" ? c : c.textContent)).join(""); },
    set textContent(value) { this._text = value; this.children = []; },
  };
  return n;
}

function browser(routes, token = "token") {
  const elements = new Map();
  const requests = [];
  const bodies = {};
  const element = (id) => {
    if (!elements.has(id)) elements.set(id, node());
    return elements.get(id);
  };
  const fetch = async (url, options = {}) => {
    const route = url.replace("https://localhost:8443/api/v1", "");
    const key = `${options.method || "GET"} ${route}`;
    requests.push(key);
    if (options.body) bodies[key] = JSON.parse(options.body);
    const answer = routes[key] ?? routes[route.split("?")[0]];
    if (answer instanceof Error) throw answer; // the server cannot be reached
    // `{ status, ...body }`: an error answer with that HTTP status
    const code = answer?.status && typeof answer.status === "number" ? answer.status : 200;
    return { ok: code < 400, status: code, headers: { get: header({}) }, text: async () => JSON.stringify(answer) };
  };
  const context = vm.createContext({
    fetch,
    document: { getElementById: element, createElement: node },
    sessionStorage: { getItem: () => token, setItem() {}, removeItem() {} },
    Option: function Option(text, value) { return { text, value }; },
    AbortController, setTimeout, clearTimeout,
  });
  vm.runInContext(source, context); // the script boots itself: a stored token triggers loadPlayer()
  return { context, element, requests, bodies, ready: () => new Promise((done) => setTimeout(done, 20)) };
}

const monster = (id, element = "fire") => ({
  id, player_monster_id: id, name: `M${id}`, element, hp: 10, attack: 5, defence: 3, image_url: `/monsters/${id}/image`,
});
const encounter = (reward) => ({
  id: 9, outcome: "win",
  details: { wild_monster: { name: "Dewlet" }, resolution: { score: 80, threshold: 50, team_power: 70 }, ...(reward ? { reward: { name: "Flameox" } } : {}) },
  progress: { xp_gained: 20, xp: 40, level: 1, monsters: [{ player_monster_id: 1, level_before: 1, level: 2, xp: 50 }, { player_monster_id: 2, level_before: 1, level: 1, xp: 20 }] },
});

const routes = (reward) => ({
  "/players/me": { username: "ash", level: 1, xp: 20, monsters_owned: 4, level_start_xp: 0, next_level_xp: 100 },
  "/players/me/monsters": [monster(1), monster(2), monster(3), monster(4, "water")],
  "/monsters": [monster(1), monster(2)],
  "/teams": [{ id: 4, name: "A", member_ids: [1, 2, 3], max_size: 3 }],
  "/encounters": [{ id: 1, name: "Forest", wild_monster: { name: "Sproutle" }, difficulty: 1 }],
  "/history": [],
  "POST /encounters": encounter(reward),
  "POST /teams": { id: 5 },
});

test("the first load fetches everything once and shows the game", async () => {
  const { element, requests, ready } = browser(routes(false));
  await ready();
  assert.deepEqual([...requests].sort(), ["GET /encounters", "GET /encounters/battles/current", "GET /monsters", "GET /players/me", "GET /players/me/monsters", "GET /teams"]);
  assert.equal(element("auth-section").hidden, true);
  assert.equal(element("collection-section").hidden, false);
  assert.match(element("profile").textContent, /ash/);
});

test("after an encounter the profile, the collection and the teams are reloaded, the history when it is opened", async () => {
  const { context, element, requests, ready } = browser(routes(false));
  await ready();
  requests.length = 0;
  element("team-select").value = "4";
  element("encounter-select").value = "1";
  await vm.runInContext("startEncounter()", context);
  assert.deepEqual([...requests].sort(), ["GET /players/me", "GET /players/me/monsters", "GET /teams", "POST /encounters"]);
  assert.equal(element("result-section").hidden, false);
  assert.match(element("encounter-result").textContent, /Victory/);
  assert.match(element("encounter-result").textContent, /\+20 XP/);
  assert.match(element("encounter-result").textContent, /reached level 2/, "a level-up is announced");
  assert.doesNotMatch(element("encounter-result").textContent, /reached level 1/);
});

test("a reward shows in the result and the catalogue is never reloaded", async () => {
  const { context, element, requests, ready } = browser(routes(true));
  await ready();
  requests.length = 0;
  element("team-select").value = "4";
  await vm.runInContext("startEncounter()", context);
  assert.ok(!requests.includes("GET /monsters"));
  assert.match(element("encounter-result").textContent, /Flameox/);
});

test("a new team has the members the player chose, picked from the collection already on the page", async () => {
  const { context, element, requests, bodies, ready } = browser(routes(false));
  await ready();
  requests.length = 0;
  vm.runInContext("openTeamForm(); teamDraft.members.clear(); toggleTeamMember(4); toggleTeamMember(2)", context);
  element("team-name").value = "Mixed";
  await vm.runInContext("saveTeam()", context);
  assert.deepEqual([...requests].sort(), ["GET /teams", "POST /teams"]);
  assert.deepEqual(bodies["POST /teams"], { name: "Mixed", member_ids: [4, 2] });
  assert.equal(element("team-form").hidden, true);
  assert.match(element("status").textContent, /Team Mixed created/);
});

test("a new team starts with three monsters selected, so nobody builds a team of one by accident", async () => {
  const { context, ready } = browser(routes(false));
  await ready();
  vm.runInContext("openTeamForm()", context);
  assert.equal(vm.runInContext("JSON.stringify([...teamDraft.members])", context), "[1,2,3]");
});

test("a team takes at most three members and at least one", async () => {
  const { context, element, requests, ready } = browser(routes(false));
  await ready();
  requests.length = 0;
  vm.runInContext("openTeamForm(); teamDraft.members.clear()", context);
  await vm.runInContext("saveTeam()", context);
  assert.equal(requests.length, 0, "an empty team is not sent");
  assert.match(element("team-error").textContent, /Choose 1 to 3 monsters/);
  vm.runInContext("[1, 2, 3, 4].forEach(toggleTeamMember)", context);
  assert.equal(vm.runInContext("teamDraft.members.size", context), 3);
  assert.match(element("team-count").textContent, /3 of 3 chosen/);
  const boxes = element("team-picker").children.map((label) => label.children[0]);
  assert.deepEqual(boxes.map((box) => box.disabled), [false, false, false, true], "the fourth cannot be ticked");
});

test("editing a team replaces its name and members with PUT", async () => {
  const data = { ...routes(false), "PUT /teams/4": { id: 4 } };
  const { context, element, requests, bodies, ready } = browser(data);
  await ready();
  requests.length = 0;
  vm.runInContext("openTeamForm(cache.teams[0])", context);
  assert.equal(element("team-name").value, "A");
  assert.match(element("save-team").textContent, /Save changes/);
  vm.runInContext("toggleTeamMember(3); toggleTeamMember(4)", context);
  element("team-name").value = "B";
  await vm.runInContext("saveTeam()", context);
  assert.deepEqual([...requests].sort(), ["GET /teams", "PUT /teams/4"]);
  assert.deepEqual(bodies["PUT /teams/4"], { name: "B", member_ids: [1, 2, 4] });
  assert.match(element("status").textContent, /Team B saved/);
});

test("a team the rules refuse shows the server's reasons in the form", async () => {
  const data = { ...routes(false) };
  data["POST /teams"] = { status: 422, error: "unprocessable", message: "team is not valid", violations: ["monster 9 is not yours"] };
  const { context, element, ready } = browser(data);
  await ready();
  vm.runInContext("openTeamForm(); toggleTeamMember(1)", context);
  await vm.runInContext("saveTeam()", context);
  assert.equal(element("team-error").textContent, "Team is not valid. monster 9 is not yours");
  assert.equal(element("team-form").hidden, false, "the form stays open to fix it");
});

test("deleting a team asks once more on the same button", async () => {
  const data = { ...routes(false), "DELETE /teams/4": null };
  const { context, element, requests, ready } = browser(data);
  await ready();
  requests.length = 0;
  const deleteButton = () => element("teams").children[0].children[3].children[3];
  assert.equal(deleteButton().textContent, "Delete");
  await deleteButton().handlers.click();
  assert.equal(requests.length, 0, "the first click only asks");
  assert.equal(deleteButton().textContent, "Confirm delete");
  await deleteButton().handlers.click();
  assert.deepEqual(requests, ["DELETE /teams/4", "GET /teams"]);
  assert.match(element("status").textContent, /Team A deleted/);
});

test("the collection shows each monster's experience and no training button", async () => {
  const data = routes(false);
  data["/players/me/monsters"] = [{ ...monster(1), xp: 20, level: 1, level_start_xp: 0, next_level_xp: 100 }];
  const { element, ready } = browser(data);
  await ready();
  const card = element("collection").children[0];
  assert.match(card.textContent, /20\/100 XP to level 2/);
  assert.doesNotMatch(card.textContent, /Train/);
  assert.doesNotMatch(element("profile").textContent, /training/i);
  assert.match(element("profile").textContent, /80 XP to level 2/);
});

test("signing in with empty fields sends nothing and marks the fields", async () => {
  const { context, element, requests, ready } = browser(routes(false), "");
  await ready();
  requests.length = 0;
  await vm.runInContext("login(false)", context);
  assert.equal(requests.length, 0);
  assert.equal(element("username-error").textContent, "Enter your username.");
  assert.equal(element("password-error").textContent, "Enter your password.");
  assert.equal(element("username").attributes["aria-invalid"], "true");
});

test("a new account is checked against the auth rules before it is sent", async () => {
  const { context, element, requests, ready } = browser(routes(false), "");
  await ready();
  requests.length = 0;
  element("username").value = "a b";
  element("password").value = "short";
  await vm.runInContext("login(true)", context);
  assert.equal(requests.length, 0);
  assert.match(element("username-error").textContent, /3 to 20 letters, digits or underscores/);
  assert.match(element("password-error").textContent, /at least 8 characters \(now 5\)/);
});

test("wrong credentials, a taken username and a rate limit each say what to do", async () => {
  const data = { ...routes(false) };
  data["POST /auth/login"] = { status: 401, error: "unauthorized", message: "invalid username or password" };
  data["POST /auth/register"] = { status: 409, error: "conflict", message: "username already taken" };
  const { context, element, ready } = browser(data, "");
  await ready();
  element("username").value = "ash";
  element("password").value = "long enough";
  await vm.runInContext("login(false)", context);
  assert.match(element("auth-error").textContent, /Wrong username or password/);
  await vm.runInContext("login(true)", context);
  assert.match(element("username-error").textContent, /This username is taken/);
  data["POST /auth/login"] = { status: 429, error: "too_many_requests", message: "slow down" };
  await vm.runInContext("login(false)", context);
  assert.match(element("auth-error").textContent, /Too many requests in a short time\. Wait a moment/);
});

test("an unreachable server is named, with the way to fix it", async () => {
  const data = { ...routes(false), "POST /auth/login": new TypeError("Failed to fetch") };
  const { context, element, ready } = browser(data, "");
  await ready();
  element("username").value = "ash";
  element("password").value = "long enough";
  await vm.runInContext("login(false)", context);
  assert.match(element("auth-error").textContent, /Cannot reach the game server at https:\/\/localhost:8443/);
  assert.match(element("auth-error").textContent, /accept/);
});

test("a registration can choose the first monster among the common ones", async () => {
  const data = { ...routes(false), "POST /auth/register": { access_token: "t" } };
  data["/monsters"] = [{ ...monster(1), rarity: "common" }, { ...monster(2), rarity: "rare" }];
  const { context, element, bodies, ready } = browser(data, "");
  await ready();
  assert.deepEqual(element("first-monster").children.map((o) => o.value), ["", 1], "only the common ones");
  element("first-monster").value = "1";
  element("username").value = "misty";
  element("password").value = "long enough";
  await vm.runInContext("login(true)", context);
  assert.deepEqual(bodies["POST /auth/register"], { username: "misty", password: "long enough", first_monster_id: 1 });
});

test("a new account gets a team of its starter monsters, a login does not", async () => {
  const data = { ...routes(false), "POST /auth/register": { access_token: "t" }, "POST /auth/login": { access_token: "t" } };
  data["/players/me/monsters"] = [monster(7), monster(8), monster(9)];
  const { context, element, requests, bodies, ready } = browser(data, "");
  await ready();
  element("username").value = "misty";
  element("password").value = "long enough";
  await vm.runInContext("login(true)", context);
  assert.deepEqual(bodies["POST /teams"], { name: "Starter team", member_ids: [7, 8, 9] });
  assert.ok(requests.indexOf("POST /teams") < requests.lastIndexOf("GET /teams"), "the new team is shown");
  requests.length = 0;
  await vm.runInContext("login(false)", context);
  assert.ok(!requests.includes("POST /teams"));
});

test("a refused starter team does not stop the registration", async () => {
  const data = { ...routes(false), "POST /auth/register": { access_token: "t" } };
  data["POST /teams"] = { status: 503, error: "unavailable", message: "retry" };
  const { context, element, ready } = browser(data, "");
  await ready();
  element("username").value = "misty";
  element("password").value = "long enough";
  await vm.runInContext("login(true)", context);
  assert.equal(element("auth-error").textContent, "");
  assert.equal(element("collection-section").hidden, false);
});

test("starting an encounter without a team explains what to do", async () => {
  const data = routes(false);
  data["/teams"] = [];
  const { context, element, requests, ready } = browser(data);
  await ready();
  requests.length = 0;
  await vm.runInContext("startEncounter()", context);
  assert.equal(requests.length, 0, "no request without a team");
  assert.match(element("status").textContent, /An encounter needs a team\. Create one/);
});

test("monster cards carry their element and never parse server text as HTML", () => {
  const { context } = browser(routes(false));
  const card = vm.runInContext('renderMonster({name: "<img onerror=x>", element: "water", hp: 1, attack: 2, defence: 3, image_url: "/m"})', context);
  assert.equal(card.dataset.element, "water");
  assert.match(card.textContent, /<img onerror=x>/);
  assert.equal(card.children.filter((c) => c.tag === "img").length, 1);
});


test("signed out, only the public catalogue is loaded and shown", async () => {
  const { element, requests, ready } = browser(routes(false), "");
  await ready();
  assert.deepEqual(requests, ["GET /monsters"]);
  assert.equal(element("catalogue").children.length, 2);
});

test("a team row names its members from the collection already on the page", async () => {
  const { context } = browser(routes(false));
  const row = vm.runInContext(
    'renderTeam({ name: "A", member_ids: [1, 9], max_size: 3 }, [{ player_monster_id: 1, name: "Cinderpup" }])',
    context,
  );
  assert.match(row.textContent, /Cinderpup \(level 1\), #9/);
  assert.match(row.textContent, /2 of 3/);
});

test("checking a team asks the server and shows its answer under the team", async () => {
  const data = { ...routes(false), "GET /teams/4/validation": { valid: false, violations: ["monster 3 is not yours"], member_ids: [1, 2, 3] } };
  const { element, requests, ready } = browser(data);
  await ready();
  requests.length = 0;
  const check = element("teams").children[0].children[3].children[2];
  assert.equal(check.textContent, "Check rules");
  await check.handlers.click();
  assert.deepEqual(requests, ["GET /teams/4/validation"]);
  assert.match(element("teams").textContent, /Not valid: monster 3 is not yours Edit the team to fix it\./);
});

test("the chosen opponent shows its difficulty, story and wild monster", async () => {
  const data = { ...routes(false) };
  data["/encounters"] = [
    { id: 1, name: "Forest", description: "A sapling blocks the way.", difficulty: 1, wild_monster: monster(7, "nature") },
    { id: 2, name: "Deep", description: "Dark water.", difficulty: 5, wild_monster: monster(6, "water") },
  ];
  const { element, ready } = browser(data);
  await ready();
  assert.match(element("opponent").textContent, /Forest, difficulty 1 of 10\. A sapling blocks the way\./);
  element("encounter-select").value = "2";
  element("encounter-select").handlers.change();
  assert.match(element("opponent").textContent, /Deep, difficulty 5 of 10/);
  assert.equal(element("opponent").children[1].dataset.element, "water");
});

test("the battle report names the team that fought", async () => {
  const data = { ...routes(false) };
  data["POST /encounters"] = { ...encounter(false), details: { ...encounter(false).details, team: [{ name: "Pyrelisk", level: 2, attack: 30 }] } };
  const { context, element, ready } = browser(data);
  await ready();
  element("team-select").value = "4";
  await vm.runInContext("startEncounter()", context);
  assert.match(element("encounter-result").textContent, /Your team: Pyrelisk \(level 2, attack 33\)\. Team power 70/);
});

test("a past encounter opens its full record once and closes again", async () => {
  const data = { ...routes(false) };
  data["/history"] = [{ id: 7, outcome: "loss", summary: { wild_monster: "Dewlet", team: ["M1"], reward: null } }];
  data["/history/7"] = {
    id: 7,
    details: {
      template: "River", difficulty: 2, xp_gained: 5, team: [{ name: "M1", level: 1, attack: 5 }],
      wild_monster: { name: "Dewlet", element: "water", hp: 50, defence: 9 },
      resolution: { score: 40, threshold: 53.9, team_power: 44, element_advantage: 0 },
    },
  };
  const { element, requests, ready } = browser(data);
  await ready();
  await element("tab-history").handlers.click(); // the history is fetched when its tab opens
  requests.length = 0;
  const row = element("history").children[0];
  const button = row.children.find((child) => child.tag === "button");
  await button.handlers.click();
  assert.deepEqual(requests, ["GET /history/7"]);
  assert.match(row.textContent, /score 40 against 53\.9 needed/);
  assert.equal(button.textContent, "Hide details");
  await button.handlers.click();
  assert.equal(row.detail.hidden, true);
  assert.equal(button.textContent, "Details");
  assert.equal(requests.length, 1, "closing and reopening does not ask again");
});

test("the drop-down menus are an enhancement: without the browser APIs the native selects stay", async () => {
  const { context, ready } = browser(routes(false));
  await ready();
  assert.equal(vm.runInContext("enhanceSelects().length", context), 0);
});

test("a 401 with a token sends the player back to the sign-in screen", async () => {
  const data = { ...routes(false), "POST /encounters": { status: 401, error: "Unauthorized", message: "token expired" } };
  const { context, element, ready } = browser(data);
  await ready();
  element("team-select").value = "4";
  await vm.runInContext("startEncounter()", context);
  assert.equal(element("player-section").hidden, true, "the game screens are gone");
  assert.equal(element("auth-section").hidden, false, "the sign-in form is back");
  assert.match(element("status").textContent, /session has ended/);
});

// ---- the tabs, the interactive battle and the clear report

const wild = { monster_id: 3, name: "Sproutle", element: "nature", rarity: "common", hp: 30, max_hp: 55, image_url: "/monsters/3/image" };
const battle = (extra = {}) => ({
  id: 8, status: "open", turn: 0, template: { id: 1, name: "Forest Ambush", difficulty: 1 }, wild_monster: wild,
  team: [{ player_monster_id: 1, name: "M1", level: 1, hp: 30, max_hp: 45 }],
  available_actions: ["attack", "capture", "flee"], log: [], encounter_id: null, ...extra,
});
const finished = (outcome, captured, log) => ({
  ...battle({ status: "finished", available_actions: [] }),
  result: {
    id: 12, outcome,
    details: { template: "Forest Ambush", difficulty: 1, wild_monster: wild, team: [{ player_monster_id: 1, name: "M1", level: 1 }], resolution: { mode: "battle", turns: 2, captured, log }, ...(captured ? { reward: { name: "Sproutle" }, reward_status: "captured" } : { reward_status: "not_won" }) },
    progress: { xp_gained: outcome === "fled" ? 0 : 20, xp: 20, level: 1, monsters: [{ player_monster_id: 1, level_before: 1, level: 2, xp: 100 }] },
  },
});

test("the page shows one screen at a time and the tabs switch between them", async () => {
  const { context, element, ready } = browser(routes(false));
  await ready();
  assert.equal(element("page").dataset.tab, "play");
  assert.equal(element("tabs").hidden, false);
  await element("tab-team").handlers.click();
  assert.equal(element("page").dataset.tab, "team");
  assert.equal(element("tab-team").attributes["aria-pressed"], "true");
  assert.equal(element("tab-play").attributes["aria-pressed"], "false");
});

test("the team summary names the members and warns about a team that is not full", async () => {
  const data = { ...routes(false), "/teams": [{ id: 4, name: "A", member_ids: [1, 2, 3], max_size: 3 }, { id: 5, name: "Solo", member_ids: [1], max_size: 3 }] };
  const { context, element, ready } = browser(data);
  await ready();
  element("team-select").value = "5";
  vm.runInContext("drawTeamSummary()", context);
  assert.match(element("team-summary").textContent, /Fighting with M1 \(level 1\)\./);
  assert.match(element("team-summary").textContent, /Only 1 of 3 places filled/);
  vm.runInContext("useTeam(cache.teams[0])", context);
  assert.equal(element("team-select").value, "4");
  assert.equal(element("page").dataset.tab, "play");
});

test("a battle opens with the chosen team and shows the actions and the hit points", async () => {
  const data = { ...routes(false), "POST /encounters/battles": battle() };
  const { context, element, bodies, ready } = browser(data);
  await ready();
  element("team-select").value = "4";
  element("encounter-select").value = "1";
  await vm.runInContext("startBattle()", context);
  assert.deepEqual(bodies["POST /encounters/battles"], { team_id: 4, template_id: 1 });
  assert.equal(element("battle").hidden, false);
  assert.equal(element("console").hidden, true, "the fight choice gives way to the battle");
  assert.match(element("battle").textContent, /Try to capture/);
  assert.match(element("battle").textContent, /30\/55 HP/);
});

test("an action that ends the battle shows who you faced, the moves and the XP of each monster", async () => {
  const log = [{ turn: 1, action: "attack", damage: 12, wild_strike: { target: "M1", damage: 7, fainted: false } }, { turn: 2, action: "capture", chance: 0.4, success: true }];
  const data = { ...routes(false), "/encounters/battles/current": battle(), "POST /encounters/battles/8/actions": finished("win", true, log) };
  const { context, element, bodies, requests, ready } = browser(data);
  await ready();
  assert.equal(element("battle").hidden, false, "an open battle is resumed after a reload");
  requests.length = 0;
  await vm.runInContext("playBattleAction('capture')", context);
  assert.deepEqual(bodies["POST /encounters/battles/8/actions"], { action: "capture" });
  const text = element("encounter-result").textContent;
  assert.match(text, /Captured/);
  assert.match(text, /against Sproutle/);
  assert.match(text, /Your team attacked Sproutle for 12 damage\. Sproutle hit M1 for 7/);
  assert.match(text, /You captured Sproutle \(40% chance\)/);
  assert.match(text, /M1: \+20 XP \(100 in total\), reached level 2/);
  assert.match(text, /You captured Sproutle: it is now in your collection/);
  assert.equal(element("battle").hidden, true);
  assert.ok(requests.includes("GET /players/me/monsters"));
});

test("a battle that cannot capture says why, and fleeing reports no XP", async () => {
  const data = { ...routes(false), "/encounters/battles/current": battle({ available_actions: ["attack", "flee"] }), "POST /encounters/battles/8/actions": finished("fled", false, [{ turn: 1, action: "flee", success: true }]) };
  const { context, element, ready } = browser(data);
  await ready();
  assert.match(element("battle").textContent, /already own Sproutle/);
  assert.doesNotMatch(element("battle").textContent, /Try to capture/);
  await vm.runInContext("playBattleAction('flee')", context);
  assert.match(element("encounter-result").textContent, /Escaped/);
  assert.match(element("encounter-result").textContent, /No XP/);
});

test("a lost quick fight says against whom and why", async () => {
  const lost = { ...encounter(false), outcome: "loss", details: { ...encounter(false).details, template: "Forest", difficulty: 1, wild_monster: { name: "Sproutle", element: "nature" }, team: [{ player_monster_id: 1, name: "M1" }], resolution: { score: 15.87, threshold: 39.5, team_power: 14, element_advantage: 0 } }, progress: { xp_gained: 5, xp: 5, level: 1, monsters: [{ player_monster_id: 1, level_before: 1, level: 1, xp: 5 }] } };
  const { context, element, ready } = browser({ ...routes(false), "POST /encounters": lost });
  await ready();
  element("team-select").value = "4";
  await vm.runInContext("startEncounter()", context);
  const text = element("encounter-result").textContent;
  assert.match(text, /Defeat/);
  assert.match(text, /against Sproutle/);
  assert.match(text, /score 15\.87 was below the 39\.5 needed/);
  assert.match(text, /M1: \+5 XP/);
});

test("the session is silent until two minutes before it ends, then a banner counts down", async () => {
  const { context, element, ready } = browser(routes(false));
  await ready();
  vm.runInContext("startSessionClock(600)", context);
  assert.equal(element("session-warning").hidden, true, "no clock while there is plenty of time");
  vm.runInContext("startSessionClock(90)", context);
  assert.equal(element("session-warning").hidden, false, "under two minutes the warning appears");
  assert.match(element("session-countdown").textContent, /^1:(2\d|30)$/);
  vm.runInContext("stopSessionClock()", context);
  assert.equal(element("session-warning").hidden, true);
});

test("a 429 with Retry-After shows a countdown and the actions wait until it is over", async () => {
  const data = { ...routes(false), "POST /encounters": { status: 429, error: "too_many_requests", message: "Slow down" } };
  const { context, element, requests, ready } = browser(data);
  await ready();
  vm.runInContext("startCooldown(30, 'Too many requests.')", context);
  assert.equal(element("cooldown").hidden, false);
  assert.equal(element("cooldown-seconds").textContent, "30");
  assert.equal(element("cooldown-reason").textContent, "Too many requests.");
  assert.equal(vm.runInContext("cooldownRemaining() > 0", context), true);
  requests.length = 0;
  await element("start-encounter").handlers.click();
  assert.deepEqual(requests, [], "no request is sent while the server asked to wait");
});

test("an active player is renewed before the login ends, and only then", async () => {
  const data = { ...routes(false), "POST /auth/refresh": { access_token: "renewed", token_type: "Bearer", expires_in: 1800 } };
  const { context, requests, ready } = browser(data);
  await ready();
  requests.length = 0;
  vm.runInContext("startSessionClock(1500)", context);
  await vm.runInContext('api("/players/me")', context);
  assert.deepEqual(requests, ["GET /players/me"], "plenty of time left: no renewal");
  requests.length = 0;
  vm.runInContext("startSessionClock(200)", context); // under five minutes left
  await Promise.all([vm.runInContext('api("/players/me")', context), vm.runInContext('api("/teams")', context)]);
  assert.deepEqual(requests, ["POST /auth/refresh", "GET /players/me", "GET /teams"], "one renewal, then the requests");
  assert.equal(vm.runInContext("state.token", context), "renewed");
  assert.equal(vm.runInContext("sessionSecondsLeft() > 1700", context), true, "the clock restarts");
});

test("the idle warning offers Stay signed in, which renews the login", async () => {
  const data = { ...routes(false), "POST /auth/refresh": { access_token: "again", expires_in: 1800 } };
  const { context, element, requests, ready } = browser(data);
  await ready();
  vm.runInContext("startSessionClock(90)", context);
  assert.equal(element("session-warning").hidden, false);
  requests.length = 0;
  await element("session-stay").handlers.click();
  assert.deepEqual(requests, ["POST /auth/refresh"]);
  assert.equal(element("session-warning").hidden, true, "the warning goes away");
  assert.equal(vm.runInContext("state.token", context), "again");
});

test("the report says whether a monster was won and why, in every case", async () => {
  const { context } = browser(routes(false));
  const rewardLine = (outcome, details) => vm.runInContext(`rewardLine(${JSON.stringify(outcome)}, ${JSON.stringify(details)})`, context);
  const wild = { name: "Dewlet" };
  const quick = { mode: "quick" };
  assert.match(rewardLine("win", { wild_monster: wild, resolution: quick, reward_status: "granted", reward_chance: 0.5, reward: { name: "Flameox" } }), /New monster: Flameox joined your collection.*50% chance/);
  assert.match(rewardLine("win", { wild_monster: wild, resolution: quick, reward_status: "missed", reward_chance: 0.5 }), /No new monster this time.*50% chance.*play a battle and use Try to capture/);
  assert.match(rewardLine("win", { wild_monster: wild, resolution: { mode: "battle" }, reward_status: "missed", reward_chance: 0.5 }), /You did not capture Dewlet/);
  assert.match(rewardLine("win", { wild_monster: wild, resolution: { mode: "battle" }, reward_status: "captured" }), /You captured Dewlet: it is now in your collection/);
  assert.match(rewardLine("win", { wild_monster: wild, resolution: quick, reward_status: "owns_all" }), /already own every monster/);
  assert.match(rewardLine("loss", { wild_monster: wild, resolution: quick, reward_status: "not_won" }), /only a win can reward one/);
  assert.match(rewardLine("fled", { wild_monster: wild, resolution: { mode: "battle" }, reward_status: "not_won" }), /You fled: no XP and no new monster/);
  assert.equal(rewardLine("loss", { wild_monster: wild, resolution: quick }), "No new monster.", "a record without the reason still reads well");
});

test("mashing a start button sends one request, so the server's limit on starts is never reached", async () => {
  const { context, element, requests, ready } = browser(routes(false));
  await ready();
  element("team-select").value = "4";
  element("encounter-select").value = "1";
  requests.length = 0;
  const click = element("start-encounter").handlers.click;
  await Promise.all(Array.from({ length: 10 }, () => click()));
  await click(); // right after the first one finished: still resting
  await element("start-battle").handlers.click(); // the other start button rests too
  assert.equal(requests.filter((r) => r === "POST /encounters").length, 1);
  assert.equal(requests.filter((r) => r === "POST /encounters/battles").length, 0);
  assert.equal(element("start-battle").disabled, true, "the buttons look resting");
  vm.runInContext("startsResumeAt = 0", context); // the pause is over
  await click();
  assert.equal(requests.filter((r) => r === "POST /encounters").length, 2);
});

test("a level up changes the attack shown: 10% more for every level, as the server counts it", () => {
  const { context } = browser(routes(false));
  const at = (level) => vm.runInContext(`attackAtLevel({ attack: 30, level: ${level} })`, context);
  assert.deepEqual([at(1), at(2), at(3), at(10)], [30, 33, 36, 57]);
  assert.equal(vm.runInContext("attackAtLevel({ attack: 30 })", context), 30); // a catalogue monster has no level
});
