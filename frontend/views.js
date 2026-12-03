// Turning data into DOM nodes. Text only: nothing from the server is ever parsed as HTML.
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// The catalogue is public: it stays on the page when nobody is signed in.
const PLAYER_SECTIONS = ["player", "team", "encounter", "collection", "history"];
const showSections = (signedIn) => {
  for (const id of PLAYER_SECTIONS) $(`${id}-section`).hidden = !signedIn;
  $("auth-section").hidden = signedIn;
  $("catalogue-section").hidden = false;
  document.body?.classList.toggle("signed-in", signedIn);
  $("catalogue-title").textContent = signedIn ? "Every monster in the game" : "Monsters you can meet";
};

// One labelled number per characteristic: easier to compare than a sentence.
function statLine(monster) {
  const line = el("p", "stats");
  const stats = [["HP", monster.hp], ["ATK", monster.attack], ["DEF", monster.defence]];
  if (monster.level) stats.push(["Lv", monster.level]);
  for (const [label, value] of stats) {
    const stat = el("span", "stat");
    stat.append(el("abbr", "", label), el("b", "", String(value)));
    line.append(stat);
  }
  return line;
}

function renderMonster(monster) {
  const card = el("div", "card");
  card.dataset.element = monster.element;
  const img = el("img");
  img.src = imageUrl(monster.image_url);
  img.alt = `${monster.name}`;
  img.loading = "lazy";
  img.width = img.height = 52;
  const text = el("div");
  const title = el("p", "title");
  title.append(el("span", "", monster.name), el("span", "element", monster.element));
  text.append(title, statLine(monster));
  card.append(img, text);
  return card;
}

// A team with the names of its members (the collection is already on the page).
function renderTeam(team, collection) {
  const names = new Map(collection.map((entry) => [entry.player_monster_id, entry.name]));
  const row = el("li", "team");
  row.append(
    el("span", "team-name", team.name),
    el("span", "team-size", `${team.member_ids.length} of ${team.max_size}`),
    el("span", "team-members", team.member_ids.map((id) => names.get(id) || `#${id}`).join(", ")),
  );
  return row;
}

// One past encounter: number, outcome, opponent, team and reward.
function renderHistoryEntry(entry) {
  const row = el("li", `history-entry ${entry.outcome}`);
  const { wild_monster: wild, team, reward } = entry.summary;
  row.append(
    el("span", "history-id", `#${entry.id} `),
    el("span", "outcome", entry.outcome === "win" ? "Won" : "Lost"),
    el("span", "opponent", ` against ${wild || "an unknown monster"}`),
    el("span", "history-detail", `Team: ${team.join(", ") || "none"}. Reward: ${reward || "none"}.`),
  );
  return row;
}

// The encounter ticket: your team's power against what the wild monster demands.
function renderResult(encounter) {
  const { outcome, details, progress } = encounter;
  const { score, threshold, team_power: teamPower } = details.resolution;
  const peak = Math.max(score, threshold, teamPower, 1);
  const won = outcome === "win";

  const head = el("div", "ticket-head");
  head.append(
    el("span", `verdict ${outcome}`, won ? "Victory" : "Defeat"),
    el("span", "vs", `against ${details.wild_monster.name}`),
  );

  const bar = (label, value, className) => {
    const line = el("div", "bar-label");
    line.append(el("span", "", label), el("span", "", String(value)));
    const track = el("div", `bar ${className}`);
    const fill = el("span");
    fill.style.width = `${Math.round((value / peak) * 100)}%`;
    track.append(fill);
    const wrap = el("div");
    wrap.append(line, track);
    return wrap;
  };
  const bars = el("div", "bars");
  bars.append(
    bar("Your score", score, won ? "score" : "score lost"),
    bar("Needed to win", threshold, "threshold"),
  );

  const reward = details.reward ? `New monster: ${details.reward.name}.` : "No new monster this time.";
  const foot = el("p", "ticket-foot", `+${progress.xp_gained} XP, now level ${progress.level}. ${reward}`);
  $("encounter-result").replaceChildren(head, bars, foot);
  $("result-section").hidden = false;
  // On a narrow screen the result is below the controls: bring it into view (no animation if
  // the player asked for reduced motion).
  const still = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  $("result-section").scrollIntoView?.({ behavior: still ? "auto" : "smooth", block: "nearest" });
}
