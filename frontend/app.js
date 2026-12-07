// Minimal Monster Tamers client. No game logic here: every rule lives in the backend.
// Scripts, in loading order: api.js, views.js, history.js, app.js.

// Register or sign in, keep the token for this tab and show the player's data.
async function login(register) {
  const username = $("username").value.trim();
  const password = $("password").value;
  try {
    const path = register ? "/auth/register" : "/auth/login";
    const data = await api(path, { method: "POST", body: { username, password } });
    clearHistory();
    state.token = data.access_token;
    sessionStorage.setItem("token", state.token);
    status(register ? "Account created." : "Logged in.", false);
    await loadPlayer();
  } catch (error) {
    status(error.message);
  }
}

// Revoke the token on the server and clear everything the page shows.
async function logout() {
  // Revoke the token on the server (not just forget it), so a copied token stops working.
  if (state.token) {
    try {
      await api("/auth/logout", { method: "POST" });
    } catch (error) {
      // already expired/revoked: nothing left to revoke
    }
  }
  state.token = "";
  sessionStorage.removeItem("token");
  clearHistory();
  showSections(false);
  $("result-section").hidden = true;
  cache.collection = [];
  status("Logged out.", false);
}

// ---- data: static things are fetched once per session, the rest only when it can have changed
const cache = { catalogue: null, templates: null, collection: [], teams: [] };

let catalogueFilter = "";

// Draw the catalogue, only the monsters of the chosen element (a view filter, nothing is asked
// to the server).
function renderCatalogue() {
  const shown = cache.catalogue.filter((monster) => !catalogueFilter || monster.element === catalogueFilter);
  $("catalogue").replaceChildren(
    ...(shown.length ? shown.map(renderMonster) : [el("p", "empty", "No monster of this element.")]),
  );
}

// Fetch the public catalogue and draw it (works when signed out).
async function loadCatalogue() {
  // Public and rarely changing: fetched once per page, revalidated by the browser with an ETag.
  if (cache.catalogue) return;
  cache.catalogue = await api("/monsters");
  setStatMaxima(cache.catalogue);
  renderCatalogue();
}

// Fetch the encounter templates once: they do not change while playing.
async function loadStatic() {
  const [templates] = await Promise.all([api("/encounters"), loadCatalogue()]);
  cache.templates = templates;
  $("encounter-select").replaceChildren(
    ...templates.map(
      (e) =>
        new Option(`${e.name}: ${e.wild_monster?.name ?? "unknown monster"}, difficulty ${e.difficulty}`, e.id),
    ),
  );
}

// Fetch and show the profile: level, experience, collection size.
async function loadProfile() {
  const profile = await api("/players/me");
  const name = el("div", "name", profile.username);
  const meta = el("p", "meta");
  meta.append(
    el("span", "level", `Level ${profile.level}`),
    el("span", "", `${profile.xp} XP`),
    el("span", "", `${profile.monsters_owned} monsters`),
  );
  $("profile").replaceChildren(name, meta);
}

// Fetch and show the player's own monsters.
async function loadCollection() {
  cache.collection = await api("/players/me/monsters");
  $("collection").replaceChildren(...cache.collection.map(renderMonster));
}

// Fetch and show the teams with the names of their members.
async function loadTeams() {
  cache.teams = await api("/teams");
  $("teams").replaceChildren(
    ...(cache.teams.length
      ? cache.teams.map((team) => renderTeam(team, cache.collection))
      : [el("li", "empty", "No team yet: create one to start an encounter.")]),
  );
  $("team-select").replaceChildren(
    ...cache.teams.map((team) => new Option(`${team.name} (#${team.id})`, team.id)),
  );
}

// Reload only what an action can have changed (a request costs time, bandwidth and server work).
async function refresh({ profile = false, collection = false, teams = false, history = false } = {}) {
  try {
    await Promise.all([
      profile && loadProfile(),
      collection && loadCollection(),
      teams && loadTeams(),
      history && loadHistory(),
    ]);
  } catch (error) {
    status(error.message);
  }
}

// Load everything a signed-in player sees, in parallel.
async function loadPlayer() {
  if (!state.token) return;
  try {
    // Teams show their members' names, so they are drawn once the collection is known.
    await Promise.all([loadStatic(), loadProfile(), loadCollection().then(loadTeams), loadHistory()]);
    showSections(true);
  } catch (error) {
    status(error.message);
    if (!state.token) logout();
  }
}

// Send the monsters ticked in the collection as a new team.
async function createTeam() {
  try {
    // The collection is already on the page: no request needed to pick the first three.
    const memberIds = cache.collection.slice(0, 3).map((entry) => entry.player_monster_id);
    const name = $("team-name").value.trim() || "Team";
    await api("/teams", { method: "POST", body: { name, member_ids: memberIds } });
    status("Team created.", false);
    await refresh({ teams: true });
  } catch (error) {
    status(error.message);
  }
}

// Ask the server to resolve an encounter, then show the battle report and refresh the progress.
async function startEncounter() {
  try {
    const teamId = Number($("team-select").value);
    const templateId = Number($("encounter-select").value);
    if (!teamId) throw new Error("Create a team first.");
    const encounter = await api("/encounters", {
      method: "POST",
      body: { team_id: teamId, template_id: templateId },
    });
    renderResult(encounter);
    // Teams and the catalogue did not change: refresh the rest, the collection only after a reward.
    await refresh({ profile: true, history: true, collection: Boolean(encounter.details.reward) });
  } catch (error) {
    status(error.message);
  }
}

$("api-base-label").textContent = API_BASE;
$("catalogue-filters").addEventListener("click", (event) => {
  const chip = event.target.closest?.("[data-element]");
  if (!chip || !cache.catalogue) return;
  catalogueFilter = chip.dataset.element;
  for (const other of $("catalogue-filters").querySelectorAll("[data-element]")) {
    other.setAttribute("aria-pressed", String(other === chip));
  }
  renderCatalogue();
});
$("login").addEventListener("click", once("login", () => login(false)));
$("register").addEventListener("click", once("register", () => login(true)));
$("logout").addEventListener("click", once("logout", logout));
$("create-team").addEventListener("click", once("create-team", createTeam));
$("start-encounter").addEventListener("click", once("start-encounter", startEncounter));
$("refresh-history").addEventListener("click", once("refresh-history", () => loadHistory()));
// loadHistory enables or disables "Older" itself: it must not be forced back on afterwards.
$("older-history").addEventListener(
  "click",
  once("older-history", () => loadHistory(historyBefore), { manageButton: true }),
);
if (state.token) loadPlayer();
else loadCatalogue().catch((error) => status(error.message));
