// Minimal Monster Tamers client. No game logic here: every rule lives in the backend.
// Scripts, in loading order: api.js, views.js, history.js, select.js, battle.js, app.js.

// ---- signing in: the same rules as the auth service, checked here first to answer at once
const USERNAME_RULE = /^[A-Za-z0-9_]{3,20}$/;
const PASSWORD_LENGTH = [8, 128];
let authMode = "login"; // or "register"

// Show (or clear, with "") the message under one field of a form and mark the field for readers.
function fieldError(id, message) {
  $(`${id}-error`).textContent = message;
  $(id).setAttribute?.("aria-invalid", message ? "true" : "false");
}

// Switch the sign-in form between logging in and creating an account.
function setAuthMode(mode) {
  authMode = mode;
  const register = mode === "register";
  $("auth-mode-login").setAttribute?.("aria-pressed", String(!register));
  $("auth-mode-register").setAttribute?.("aria-pressed", String(register));
  $("auth-submit").textContent = register ? "Create account" : "Log in";
  $("register-extras").hidden = !register;
  $("password").setAttribute?.("autocomplete", register ? "new-password" : "current-password");
  for (const id of ["username", "password"]) fieldError(id, "");
  $("auth-error").textContent = "";
}

// The problems of the typed credentials, per field (empty when they can be sent).
function credentialProblems(username, password, register) {
  const problems = {};
  if (!username) problems.username = "Enter your username.";
  else if (register && !USERNAME_RULE.test(username)) {
    problems.username = "Use 3 to 20 letters, digits or underscores (no spaces).";
  }
  if (!password) problems.password = "Enter your password.";
  else if (register && password.length < PASSWORD_LENGTH[0]) {
    problems.password = `Use at least ${PASSWORD_LENGTH[0]} characters (now ${password.length}).`;
  } else if (register && password.length > PASSWORD_LENGTH[1]) {
    problems.password = `Use at most ${PASSWORD_LENGTH[1]} characters.`;
  }
  return problems;
}

// Register or sign in, keep the token for this tab and show the player's data.
async function login(register = authMode === "register") {
  const username = $("username").value.trim();
  const password = $("password").value;
  const problems = credentialProblems(username, password, register);
  fieldError("username", problems.username || "");
  fieldError("password", problems.password || "");
  $("auth-error").textContent = "";
  if (problems.username || problems.password) return;
  try {
    const path = register ? "/auth/register" : "/auth/login";
    const body = { username, password };
    const first = Number($("first-monster").value);
    if (register && first) body.first_monster_id = first;
    const data = await api(path, { method: "POST", body });
    resetPlayerView(); // nothing of a previous player stays on the page
    state.token = data.access_token;
    sessionStorage.setItem("token", state.token);
    state.loginSeconds = data.expires_in || state.loginSeconds;
    startSessionClock(data.expires_in);
    $("password").value = "";
    status(register ? `Account created. Welcome, ${username}.` : `Logged in as ${username}.`, false);
    if (register) await createStarterTeam();
    await loadPlayer();
  } catch (error) {
    if (error.status === 401) {
      $("auth-error").textContent = "Wrong username or password. Check both, or create an account if you are new.";
    } else if (error.status === 409) {
      fieldError("username", "This username is taken. Choose another, or log in if it is yours.");
    } else {
      $("auth-error").textContent = error.message;
    }
  }
}

// A new account gets a team of its starter monsters, so it can play at once. The server checks the team
// like any other; if this fails the player builds one in the Teams tab, so the error is not shown.
async function createStarterTeam() {
  try {
    const monsters = await api("/players/me/monsters");
    const member_ids = monsters.map((monster) => monster.player_monster_id);
    if (member_ids.length) await api("/teams", { method: "POST", body: { name: "Starter team", member_ids } });
  } catch {
    // the account exists; only the convenience is missing
  }
}

// Forget everything of the player who was signed in: what the screens show, what was fetched and the
// screen that was open. Used when the player leaves (logout, expired login) and before another one
// signs in, so nobody ever sees the previous player's data, not even for a moment.
function resetPlayerView() {
  state.generation++;
  currentBattle = null;
  drawBattle();
  clearHistory();
  closeTeamForm();
  resetSocial();
  resetProfileForm();
  confirmingDelete = null;
  teamChecks.clear();
  cache.collection = [];
  cache.teams = [];
  cache.profile = null;
  for (const id of ["profile", "collection", "teams", "team-summary", "encounter-result"]) $(id).replaceChildren();
  $("team-select").replaceChildren();
  $("result-section").hidden = true;
  showTab("play");
  showSections(false);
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
  stopSessionClock();
  resetPlayerView();
  status("Logged out.", false);
}

// A request answered 401 with a token: the login is over. Leave the game screens at once, so
// nobody keeps playing on a page that can no longer save anything.
function onSessionEnded() {
  stopSessionClock();
  resetPlayerView();
}

// ---- data: static things are fetched once per session, the rest only when it can have changed
const cache = { catalogue: null, templates: null, collection: [], teams: [], profile: null };

let catalogueFilter = "";

// Draw the catalogue, only the monsters of the chosen element (a view filter, nothing is asked
// to the server).
function renderCatalogue() {
  const shown = cache.catalogue.filter((monster) => !catalogueFilter || monster.element === catalogueFilter);
  $("catalogue").replaceChildren(
    ...(shown.length ? shown.map((monster) => renderMonster(monster)) : [el("p", "empty", "No monster of this element.")]),
  );
}

// Fetch the public catalogue and draw it (works when signed out). The common monsters are the
// ones a new player may choose as the first.
async function loadCatalogue() {
  // Public and rarely changing: fetched once per page, revalidated by the browser with an ETag.
  if (cache.catalogue) return;
  cache.catalogue = await api("/monsters");
  setStatMaxima(cache.catalogue);
  renderCatalogue();
  if (cache.profile) drawAvatarPicker();
  $("first-monster").replaceChildren(
    new Option("Let the game choose", ""),
    ...cache.catalogue
      .filter((monster) => monster.rarity === "common")
      .map((monster) => withData(new Option(`${monster.name} (${monster.element})`, monster.id), {
        title: monster.name,
        element: monster.element,
        detail: `HP ${monster.hp}, attack ${monster.attack}, defence ${monster.defence}`,
      })),
  );
}

// Extra data for the drop-down menus (see select.js); a plain <option> works without it.
function withData(option, data) {
  if (option.dataset) {
    for (const [key, value] of Object.entries(data)) if (value !== undefined) option.dataset[key] = String(value);
  }
  return option;
}

// Fetch the encounter templates once: they do not change while playing.
async function loadStatic() {
  const [templates] = await Promise.all([api("/encounters"), loadCatalogue()]);
  cache.templates = templates;
  $("encounter-select").replaceChildren(
    ...templates.map((e) =>
      withData(
        new Option(`${e.name}: ${e.wild_monster?.name ?? "unknown monster"}, difficulty ${e.difficulty} of ${MAX_DIFFICULTY}`, e.id),
        {
          title: e.name,
          element: e.wild_monster?.element,
          level: e.difficulty,
          detail: `Wild ${e.wild_monster?.name ?? "monster"}${e.wild_monster?.element ? `, ${e.wild_monster.element}` : ""}`,
        },
      ),
    ),
  );
  drawOpponent();
}

// Show the chosen opponent: what the encounter is and the wild monster's characteristics.
function drawOpponent() {
  const chosen = cache.templates?.find((t) => String(t.id) === String($("encounter-select").value)) ?? cache.templates?.[0];
  $("opponent").replaceChildren(...(chosen ? renderOpponent(chosen) : []));
  // the whole stage takes the colour of the element the opponent belongs to
  $("encounter-section").dataset.element = chosen?.wild_monster?.element ?? "";
}

// Fetch and show the profile: level, experience and collection size.
async function loadProfile() {
  const generation = state.generation;
  const profile = await api("/players/me");
  if (generation !== state.generation) return;
  cache.profile = profile;
  $("profile").replaceChildren(...renderProfile(cache.profile));
  drawProfileForm();
}

// Draw the player's own monsters, each with its experience.
function drawCollection() {
  $("collection").replaceChildren(
    ...cache.collection.map((entry) => {
      const card = renderMonster(entry);
      card.append(nicknameEditor(entry));
      return card;
    }),
  );
}

// Fetch and show the player's own monsters.
async function loadCollection() {
  const generation = state.generation;
  const collection = await api("/players/me/monsters");
  if (generation !== state.generation) return;
  cache.collection = collection;
  drawCollection();
}

// ---- teams: create, edit and delete, members chosen from the collection
const TEAM_MAX = 3;
const teamDraft = { id: null, members: new Set() };
let confirmingDelete = null; // the team whose Delete button now says "Confirm delete"
const teamChecks = new Map(); // team id -> the server's answer to "does it follow the rules?"

// Draw the team list and the team choice of the encounter console (keeping the chosen team).
function drawTeams() {
  const actions = (team) => ({
    onUse: useTeam,
    onEdit: openTeamForm,
    onDelete: deleteTeam,
    onCheck: checkTeam,
    confirming: confirmingDelete === team.id,
    check: teamChecks.get(team.id),
  });
  $("teams").replaceChildren(
    ...(cache.teams.length
      ? cache.teams.map((team) => renderTeam(team, cache.collection, actions(team)))
      : [el("li", "empty", "No team yet. Create one: an encounter needs a team.")]),
  );
  const chosen = $("team-select").value;
  $("team-select").replaceChildren(
    ...(cache.teams.length
      ? cache.teams.map((team) => new Option(team.name, team.id))
      : [new Option("No team yet: create one first", "")]),
  );
  if (cache.teams.some((team) => String(team.id) === chosen)) $("team-select").value = chosen;
  drawTeamSummary();
}

// Under the team choice of Play: who is in the chosen team, and a way to change it.
function drawTeamSummary() {
  const team = cache.teams.find((t) => String(t.id) === $("team-select").value);
  const box = $("team-summary");
  const change = el("button", "link", team ? "Change team" : "Create a team");
  change.type = "button";
  change.addEventListener("click", () => {
    showTab("team");
    if (!team) openTeamForm();
  });
  if (!team) {
    box.replaceChildren("You need a team to fight.", change);
    return;
  }
  const names = new Map(cache.collection.map((m) => [m.player_monster_id, `${m.nickname || m.name} (level ${m.level ?? 1})`]));
  const members = team.member_ids.map((id) => names.get(id) || `#${id}`).join(", ");
  const warning =
    team.member_ids.length < TEAM_MAX
      ? el("span", "warn", ` Only ${team.member_ids.length} of ${TEAM_MAX} places filled: a full team is much stronger.`)
      : "";
  box.replaceChildren(`Fighting with ${members}.`, warning, change);
}

// Pick a team for the next fight and go to Play.
function useTeam(team) {
  $("team-select").value = String(team.id);
  $("team-select").dispatchEvent?.(new Event("change"));
  drawTeamSummary();
  status(`${team.name} will fight your next encounter.`, false);
  showTab("play");
}

// Fetch and show the teams with the names of their members.
async function loadTeams() {
  const generation = state.generation;
  const teams = await api("/teams");
  if (generation !== state.generation) return;
  cache.teams = teams;
  teamChecks.clear(); // a team may have changed: an old answer no longer holds
  drawTeams();
}

// Draw the member checkboxes and the count of the team being built.
function drawTeamPicker() {
  $("team-picker").replaceChildren(
    ...renderTeamPicker(cache.collection, teamDraft.members, TEAM_MAX, toggleTeamMember),
  );
  $("team-count").textContent = `${teamDraft.members.size} of ${TEAM_MAX} chosen`;
}

// Add a monster to the team being built, or take it out.
function toggleTeamMember(id) {
  if (teamDraft.members.has(id)) teamDraft.members.delete(id);
  else if (teamDraft.members.size < TEAM_MAX) teamDraft.members.add(id);
  $("team-error").textContent = "";
  drawTeamPicker();
}

// Open the team form, empty for a new team or filled with an existing one.
function openTeamForm(team = null) {
  if (confirmingDelete !== null) {
    confirmingDelete = null;
    drawTeams();
  }
  teamDraft.id = team?.id ?? null;
  // A new team starts with the first monsters selected: a team of one is too weak to win.
  teamDraft.members = new Set(
    team ? team.member_ids : cache.collection.slice(0, TEAM_MAX).map((m) => m.player_monster_id),
  );
  $("team-name").value = team?.name ?? "";
  $("team-form-title").textContent = team ? `Edit ${team.name}` : "New team";
  $("save-team").textContent = team ? "Save changes" : "Create team";
  $("team-error").textContent = "";
  $("team-form").hidden = false;
  $("new-team").hidden = true;
  drawTeamPicker();
  $("team-name").focus?.();
}

// Close the team form without saving.
function closeTeamForm() {
  teamDraft.id = null;
  teamDraft.members = new Set();
  $("team-form").hidden = true;
  $("new-team").hidden = false;
}

// Create the team, or save the changes to the one being edited.
async function saveTeam() {
  const name = $("team-name").value.trim();
  const memberIds = [...teamDraft.members];
  if (!memberIds.length) {
    $("team-error").textContent = `Choose 1 to ${TEAM_MAX} monsters for the team.`;
    return;
  }
  if (name.length > 40) {
    $("team-error").textContent = "Use a name of at most 40 characters.";
    return;
  }
  const editing = teamDraft.id;
  try {
    const body = { name: name || "Team", member_ids: memberIds };
    if (editing) await api(`/teams/${editing}`, { method: "PUT", body });
    else await api("/teams", { method: "POST", body });
    closeTeamForm();
    status(editing ? `Team ${body.name} saved.` : `Team ${body.name} created.`, false);
    await refresh({ teams: true });
  } catch (error) {
    $("team-error").textContent = error.violations.length
      ? `${error.message} ${error.violations.join(" ")}`
      : error.message;
  }
}

// Ask the server whether a team follows the game rules (US-16) and show the answer under it.
async function checkTeam(team) {
  try {
    teamChecks.set(team.id, await api(`/teams/${team.id}/validation`));
    drawTeams();
  } catch (error) {
    status(error.message);
  }
}

// Delete a team: the first click asks for confirmation on the same button, the second deletes.
async function deleteTeam(team) {
  if (confirmingDelete !== team.id) {
    confirmingDelete = team.id;
    drawTeams();
    return;
  }
  confirmingDelete = null;
  try {
    await api(`/teams/${team.id}`, { method: "DELETE" });
    if (teamDraft.id === team.id) closeTeamForm();
    status(`Team ${team.name} deleted.`, false);
    await refresh({ teams: true });
  } catch (error) {
    status(error.message);
    drawTeams();
  }
}

// Reload only what an action can have changed (a request costs time, bandwidth and server work).
async function refresh({ profile = false, collection = false, teams = false, history = false } = {}) {
  try {
    await Promise.all([
      profile && loadProfile(),
      collection && loadCollection(),
      teams && loadTeams(),
      history && markHistoryStale(),
    ]);
    if (collection && teams) drawTeams(); // the teams show their members' levels, just reloaded
  } catch (error) {
    status(error.message);
  }
}

// Load everything a signed-in player sees, in parallel.
async function loadPlayer() {
  if (!state.token) return;
  try {
    // Teams show their members' names: draw them once the collection is known.
    // The history is fetched when its tab is opened, not here: the first screen is Play.
    await Promise.all([loadStatic(), loadProfile(), loadCollection().then(loadTeams), loadCurrentBattle()]);
    drawCollection();
    showSections(true);
  } catch (error) {
    status(error.message);
    if (!state.token) logout();
  }
}

// ---- interactive battle: open one, play it action by action, resume it after a reload
let currentBattle = null;
let battleBusy = false;

// Show the open battle in place of the fight choice, or the choice when no battle is open.
function drawBattle() {
  const open = Boolean(currentBattle && currentBattle.status === "open");
  $("console").hidden = open;
  $("battle").hidden = !open;
  if (open) $("battle").replaceChildren(...renderBattle(currentBattle, playBattleAction, battleBusy));
  else $("battle").replaceChildren();
}

// The player's open battle, if there is one (after a reload, or when another start was refused).
async function loadCurrentBattle() {
  const generation = state.generation;
  try {
    const battle = await api("/encounters/battles/current");
    if (generation !== state.generation) return;
    currentBattle = battle && battle.status === "open" ? battle : null;
  } catch (error) {
    if (error.status !== 404) throw error;
    currentBattle = null;
  }
  drawBattle();
}

// Open a battle with the chosen team and opponent.
async function startBattle() {
  try {
    const teamId = Number($("team-select").value);
    const templateId = Number($("encounter-select").value);
    if (!teamId) {
      status("A battle needs a team. Create one in \"Teams\", then start again.");
      return;
    }
    notify("");
    $("result-section").hidden = true;
    const generation = state.generation;
    const battle = await api("/encounters/battles", { method: "POST", body: { team_id: teamId, template_id: templateId } });
    if (generation !== state.generation) return;
    currentBattle = battle;
    drawBattle();
  } catch (error) {
    status(error.message);
    if (error.status === 409) await loadCurrentBattle().catch(() => {});
  }
}

// Play one action (attack, capture or flee). The answer is the battle after it, and carries
// `result` when the action ended it.
async function playBattleAction(action) {
  if (!currentBattle || battleBusy) return;
  battleBusy = true;
  drawBattle();
  const generation = state.generation;
  try {
    const done = await api(`/encounters/battles/${currentBattle.id}/actions`, { method: "POST", body: { action } });
    if (generation !== state.generation) {
      battleBusy = false;
      return;
    }
    currentBattle = done;
    battleBusy = false;
    drawBattle();
    if (done.status !== "open" && done.result) {
      renderResult(done.result);
      await refresh({ profile: true, history: true, collection: true, teams: true });
    }
  } catch (error) {
    battleBusy = false;
    status(error.message);
    if (error.status === 409) await loadCurrentBattle().catch(() => {}); // the battle moved on: reload it
    else drawBattle();
  }
}

// Ask the server to resolve an encounter, then show the battle report and refresh the progress.
async function startEncounter() {
  try {
    const teamId = Number($("team-select").value);
    const templateId = Number($("encounter-select").value);
    if (!teamId) {
      status("An encounter needs a team. Create one in \"Your teams\", then start again.");
      return;
    }
    notify("");
    const generation = state.generation;
    const encounter = await api("/encounters", {
      method: "POST",
      body: { team_id: teamId, template_id: templateId },
    });
    if (generation !== state.generation) return;
    renderResult(encounter);
    // The catalogue did not change. The monsters of the team earned experience (and the teams
    // show their levels): reload the profile, the collection, the teams and the history.
    await refresh({ profile: true, history: true, collection: true, teams: true });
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
$("auth-mode-login").addEventListener("click", () => setAuthMode("login"));
$("auth-mode-register").addEventListener("click", () => setAuthMode("register"));
$("auth-form").addEventListener("submit", (event) => {
  event.preventDefault();
  once("auth-submit", () => login())();
});
$("logout").addEventListener("click", once("logout", logout));
$("new-team").addEventListener("click", () => openTeamForm());
$("cancel-team").addEventListener("click", closeTeamForm);
$("team-form").addEventListener("submit", (event) => {
  event.preventDefault();
  once("save-team", saveTeam)();
});
$("start-encounter").addEventListener("click", once("start-encounter", startEncounter));
$("start-battle").addEventListener("click", once("start-battle", startBattle));
$("team-select").addEventListener("change", drawTeamSummary);
for (const name of TABS) {
  $(`tab-${name}`).addEventListener("click", () => {
    showTab(name);
    if (name === "friends") {
      watchSocial();
      return loadSocial().catch((error) => status(error.message));
    }
    return name === "history" && historyStale ? loadHistory(0) : undefined;
  });
}
$("add-friend-form").addEventListener("submit", (event) => {
  event.preventDefault();
  once("add-friend", addFriend)();
});
$("profile-form").addEventListener("submit", (event) => {
  event.preventDefault();
  once("save-profile", saveProfile)();
});
$("session-stay").addEventListener("click", once("session-stay", () => renewLoginIfDue(true)));
$("encounter-select").addEventListener("change", drawOpponent);
$("history-size").addEventListener("change", (event) => {
  once("history-size", () => setHistoryLimit(Number(event.target.value)))();
});
// The pager enables or disables its buttons itself: they must not be forced back on afterwards.
$("older-history").addEventListener(
  "click",
  once("older-history", () => loadHistory(historyPage + 1), { manageButton: true }),
);
$("newer-history").addEventListener(
  "click",
  once("newer-history", () => loadHistory(historyPage - 1), { manageButton: true }),
);
enhanceSelects();
resumeSessionClock();
if (state.token) loadPlayer();
else loadCatalogue().catch((error) => status(error.message));
