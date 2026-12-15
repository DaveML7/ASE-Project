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

function browser(routes, token = "token", serverVersion = SERVER_VERSION) {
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
    const get = (name) => (name === "X-API-Version" ? serverVersion : null);
    return { ok: code < 400, status: code, headers: { get }, text: async () => JSON.stringify(answer) };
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

const monster = (id, extra = {}) => ({
  id, player_monster_id: id, name: `M${id}`, element: "fire", hp: 10, attack: 5, defence: 3, image_url: `/monsters/${id}/image`, ...extra,
});

const base = () => ({
  "/players/me": { username: "ash", display_name: null, avatar: null, faction: null, level: 1, xp: 20, monsters_owned: 2, level_start_xp: 0, next_level_xp: 100 },
  "/players/me/monsters": [monster(1), monster(2, { nickname: "Rex" })],
  "/monsters": [monster(1)],
  "/teams": [{ id: 4, name: "A", member_ids: [1, 2], max_size: 3 }],
  "/encounters": [],
  "/history": [],
});

const run = (context, code) => vm.runInContext(code, context);

test("a nickname is sent, the collection and the teams are read again, and an empty one removes it", async () => {
  const routes = { ...base(), "PATCH /players/me/monsters/1": { player_monster_id: 1 } };
  const { context, element, requests, bodies, ready } = browser(routes);
  await ready();
  requests.length = 0;
  await run(context, 'setNickname({ player_monster_id: 1, name: "M1" }, "Blaze")');
  assert.deepEqual(bodies["PATCH /players/me/monsters/1"], { nickname: "Blaze" });
  assert.ok(requests.includes("GET /players/me/monsters") && requests.includes("GET /teams"));
  assert.match(element("status").textContent, /M1 is now called Blaze/);
  await run(context, 'setNickname({ player_monster_id: 1, name: "M1" }, null)');
  assert.deepEqual(bodies["PATCH /players/me/monsters/1"], { nickname: null });
  assert.match(element("status").textContent, /own name back/);
});

test("every monster of the collection has a nickname button that says what it does", async () => {
  const { context, ready } = browser(base());
  await ready();
  const plain = run(context, 'nicknameEditor({ player_monster_id: 1, name: "M1" })');
  const named = run(context, 'nicknameEditor({ player_monster_id: 2, name: "M2", nickname: "Rex" })');
  assert.match(plain.textContent, /Add a nickname/);
  assert.match(named.textContent, /Change nickname/);
  assert.match(named.textContent, /Remove/);
});

test("the profile form sends the display name, the picked avatar and the faction; empty ones are cleared", async () => {
  const saved = { ...base()["/players/me"], display_name: "Ash the Tamer", avatar: "monster-2", faction: "water" };
  const { context, element, bodies, ready } = browser({ ...base(), "PATCH /players/me": saved });
  await ready();
  assert.equal(element("profile-avatar").children.length >= 2, true, "the picker lists the initial and the monsters");
  element("profile-name").value = "  Ash the Tamer ";
  element("profile-faction").value = "water";
  await run(context, 'chooseAvatar("monster-2")');
  await run(context, "saveProfile()");
  assert.deepEqual(bodies["PATCH /players/me"], { display_name: "Ash the Tamer", faction: "water", avatar: "monster-2" });
  assert.match(element("profile").textContent, /Ash the Tamer/, "the top bar shows the display name");
  assert.ok(element("profile").children[0].children.length, "the top bar shows the portrait");
  element("profile-name").value = "";
  element("profile-faction").value = "";
  await run(context, 'chooseAvatar("default")');
  await run(context, "saveProfile()");
  assert.deepEqual(bodies["PATCH /players/me"], { display_name: null, faction: null, avatar: "default" });
});

test("the avatar is a picker, not a text box, and only the catalogue's portraits are offered", () => {
  const html = fs.readFileSync(path.join(__dirname, "../../frontend/index.html"), "utf8");
  assert.doesNotMatch(html, /<input[^>]*id="profile-avatar"/);
});

test("a display name that is too long is refused on the page, before any request", async () => {
  const { context, element, requests, ready } = browser(base());
  await ready();
  requests.length = 0;
  element("profile-name").value = "x".repeat(31);
  await run(context, "saveProfile()");
  assert.match(element("profile-error").textContent, /at most 30/);
  assert.deepEqual(requests, []);
});

const friends = [
  { friendship_id: 1, player_id: "p-misty", username: "misty", level: 3, status: "friend", since: "2026-01-01T00:00:00Z" },
  { friendship_id: 2, player_id: "p-brock", username: "brock", level: 2, status: "incoming", since: "2026-01-02T00:00:00Z" },
  { friendship_id: 3, player_id: "p-gary", username: "gary", level: 1, status: "outgoing", since: "2026-01-03T00:00:00Z" },
];

test("the friends screen lists friends, received and sent requests, and the duels", async () => {
  const duels = [
    { id: 7, status: "pending", role: "challenged", opponent: { player_id: "p-misty", username: "misty" }, winner: null, details: null },
    { id: 6, status: "resolved", role: "challenger", opponent: { player_id: "p-misty", username: "misty" }, winner: "you", details: { scores: { challenger: 81.4, challenged: 60.2 } } },
  ];
  const { context, element, ready } = browser({ ...base(), "/players/me/friends": friends, "/encounters/duels": duels });
  await ready();
  await run(context, "loadSocial()");
  const shown = element("friends").textContent;
  assert.match(shown, /misty \(level 3\)/);
  assert.match(shown, /brock \(level 2\)wants to be your friend/);
  assert.match(shown, /waiting for an answer/);
  const duelsText = element("duels").textContent;
  assert.match(duelsText, /misty.*challenged you/);
  assert.match(duelsText, /You won against misty.*score 81 to 60/);
});

test("friend requests: send by username, accept, decline and remove (the second click confirms)", async () => {
  const { context, element, requests, bodies, ready } = browser({
    ...base(), "/players/me/friends": friends, "/encounters/duels": [],
    "POST /players/me/friends": { friendship_id: 9, status: "outgoing" },
    "PATCH /players/me/friends/2": { friendship_id: 2, status: "friend" },
    "DELETE /players/me/friends/2": null, "DELETE /players/me/friends/1": null,
  });
  await ready();
  element("friend-name").value = " pikachu ";
  await run(context, "addFriend()");
  assert.deepEqual(bodies["POST /players/me/friends"], { username: "pikachu" });
  assert.match(element("status").textContent, /Request sent to pikachu/);
  element("friend-name").value = "";
  await run(context, "addFriend()");
  assert.match(element("friend-error").textContent, /Type the username/);
  await run(context, 'answerFriend({ friendship_id: 2, username: "brock" })');
  assert.deepEqual(bodies["PATCH /players/me/friends/2"], { status: "accepted" });
  await run(context, 'removeFriend({ friendship_id: 2, username: "brock" }, "declined")');
  assert.ok(requests.includes("DELETE /players/me/friends/2"));
  await run(context, "loadSocial()");
  const first = await run(context, 'confirmRemove({ friendship_id: 1, username: "misty" })');
  assert.equal(first, "", "the first click only asks");
  assert.match(element("friends").textContent, /Confirm remove/, "and the button says so at once");
  assert.ok(!requests.includes("DELETE /players/me/friends/1"));
  await run(context, 'confirmRemove({ friendship_id: 1, username: "misty" })');
  assert.ok(requests.includes("DELETE /players/me/friends/1"));
});

test("a duel is sent with the chosen team and fought with the chosen team", async () => {
  const duel = { id: 7, opponent: { username: "misty" } };
  const { context, element, bodies, ready } = browser({
    ...base(), "/players/me/friends": friends, "/encounters/duels": [],
    "POST /encounters/duels": { id: 8 },
    "PATCH /encounters/duels/7": { id: 7, status: "resolved", winner: "opponent" },
  });
  await ready();
  await run(context, "loadSocial()");
  element("duel-team").value = "4";
  await run(context, `challenge({ player_id: "p-misty", username: "misty" })`);
  assert.deepEqual(bodies["POST /encounters/duels"], { friend_id: "p-misty", team_id: 4 });
  const message = await run(context, `answerDuel(${JSON.stringify(duel)}, true)`);
  assert.deepEqual(bodies["PATCH /encounters/duels/7"], { status: "accepted", team_id: 4 });
  assert.match(message, /You lost the duel against misty/);
  await run(context, `answerDuel(${JSON.stringify(duel)}, false)`);
  assert.deepEqual(bodies["PATCH /encounters/duels/7"], { status: "declined" });
});

test("a duel without a team asks for one and sends nothing", async () => {
  const { context, element, requests, ready } = browser({ ...base(), "/teams": [], "/players/me/friends": friends, "/encounters/duels": [] });
  await ready();
  await run(context, "loadSocial()");
  requests.length = 0;
  await assert.rejects(run(context, 'challenge({ player_id: "p-misty", username: "misty" })'), /Choose a team/);
  assert.ok(!requests.some((r) => r.startsWith("POST")));
});

test("a friend request that cannot work is explained on the page, with no request sent", async () => {
  const { context, element, requests, ready } = browser({ ...base(), "/players/me/friends": friends, "/encounters/duels": [] });
  await ready();
  await run(context, "loadSocial()");
  const cases = [
    ["", /Type the username/],
    ["a!", /3 to 20 letters/],
    ["ASH", /your own username/],
    ["misty", /already your friend/],
    ["brock", /wait for the answer|accept the request/],
  ];
  for (const [name, message] of cases) {
    requests.length = 0;
    element("friend-name").value = name;
    await run(context, "addFriend()");
    assert.match(element("friend-error").textContent, message, `"${name}"`);
    assert.ok(!requests.some((r) => r.startsWith("POST")), `no request for "${name}"`);
  }
});

test("at most 50 friends and open requests: the page says so before asking", async () => {
  const many = Array.from({ length: 50 }, (_, i) => ({ friendship_id: i + 1, player_id: `p${i}`, username: `user_${i}`, level: 1, status: "friend", since: "2026-01-01T00:00:00Z" }));
  const { context, element, requests, ready } = browser({ ...base(), "/players/me/friends": many, "/encounters/duels": [] });
  await ready();
  await run(context, "loadSocial()");
  element("friend-name").value = "somebody";
  await run(context, "addFriend()");
  assert.match(element("friend-error").textContent, /at most 50/);
  assert.ok(!requests.some((r) => r.startsWith("POST")));
});

test("a second challenge to the same friend is refused on the page while the first waits", async () => {
  const waiting = [{ id: 3, status: "pending", role: "challenger", opponent: { username: "misty" } }];
  const { context, requests, ready } = browser({ ...base(), "/players/me/friends": friends, "/encounters/duels": waiting });
  await ready();
  await run(context, "loadSocial()");
  requests.length = 0;
  await assert.rejects(run(context, 'challenge({ username: "misty", player_id: "p-misty" })'), /already a duel waiting/);
  assert.ok(!requests.some((r) => r.startsWith("POST")));
});

test("after a logout nothing of the player is left on the page: lists, form, screen and data", async () => {
  const { context, element, ready } = browser({ ...base(), "/players/me/friends": friends, "/encounters/duels": [] });
  await ready();
  await run(context, "showTab('friends')");
  await run(context, "loadSocial()");
  await run(context, "chooseAvatar('monster-2')");
  assert.ok(element("friends").children.length > 0, "the friends were drawn");
  await run(context, "logout()");
  assert.equal(element("friends").children.length, 0, "no friend of the old player");
  assert.equal(element("duels").children.length, 0);
  assert.equal(element("profile").children.length, 0, "no trainer chip");
  assert.equal(element("profile-name").value, "");
  assert.equal(await run(context, "cache.profile"), null);
  assert.equal(await run(context, "currentTab"), "play", "the next player starts on Play, not on the last screen of this one");
  assert.equal(await run(context, "avatarChoice"), "default");
});

test("an answer that arrives after the player has changed is dropped, not drawn", async () => {
  const { context, element, ready } = browser({ ...base(), "/players/me/friends": friends, "/encounters/duels": [] });
  await ready();
  await run(context, "resetPlayerView()");
  const late = run(context, "loadSocial()"); // fetched for the old session...
  await run(context, "state.generation++"); // ...which ends before the answer is read
  await late;
  assert.equal(element("friends").children.length, 0, "the old player's friends are not drawn");
  assert.equal(await run(context, "social.friends.length"), 0);
});

test("a server older than the page is named at once, with the fix; a matching one says nothing", async () => {
  const old = browser({ ...base(), "/players/me/friends": [], "/encounters/duels": [] }, "token", null);
  await old.ready();
  assert.match(old.element("status").textContent, /game server is an older version.*docker compose up -d --build/);
  assert.match(old.element("api-base-label").textContent, /older than/);
  const same = browser({ ...base(), "/players/me/friends": [], "/encounters/duels": [] });
  await same.ready();
  assert.doesNotMatch(same.element("status").textContent, /version/);
  assert.match(same.element("api-base-label").textContent, new RegExp(`server version ${SERVER_VERSION.replace(/\./g, "\\.")}`));
});
