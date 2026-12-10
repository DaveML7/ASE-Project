// Turning data into DOM nodes. Text only: nothing from the server is ever parsed as HTML.
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// The catalogue is public: it stays on the page when nobody is signed in.
const PLAYER_SECTIONS = ["player", "team", "encounter", "collection", "history"];
// Show or hide the sections that need a signed-in player.
const showSections = (signedIn) => {
  for (const id of PLAYER_SECTIONS) $(`${id}-section`).hidden = !signedIn;
  $("auth-section").hidden = signedIn;
  $("catalogue-section").hidden = false;
  $("catalogue-title").textContent = signedIn ? "Every monster in the game" : "Monsters you can meet";
};

// The largest value of each characteristic in the catalogue: a bar shows a monster against it.
const statMaxima = { hp: 100, attack: 30, defence: 20 };
// Remember the catalogue's largest value of each characteristic.
function setStatMaxima(monsters) {
  for (const key of Object.keys(statMaxima)) {
    statMaxima[key] = Math.max(1, ...monsters.map((monster) => monster[key] || 0));
  }
}

// One labelled bar per characteristic: easier to compare than a sentence.
function statBars(monster) {
  const stats = el("div", "stats");
  for (const [label, key] of [["HP", "hp"], ["ATK", "attack"], ["DEF", "defence"]]) {
    const row = el("div", "stat");
    const track = el("span", "bar");
    const fill = el("span");
    fill.style.width = `${Math.min(100, Math.round(((monster[key] || 0) / statMaxima[key]) * 100))}%`;
    track.append(fill);
    row.append(el("abbr", "", label), track, el("b", "", String(monster[key])));
    stats.append(row);
  }
  return stats;
}

// A monster plate: portrait on an element-tinted ground, name, element, rarity and stat bars.
// In the player's collection `train` adds the training action (`points` left to spend).
function renderMonster(monster, train) {
  const card = el("div", "card");
  card.dataset.element = monster.element;
  card.dataset.rarity = monster.rarity || "common";
  const img = el("img");
  img.src = imageUrl(monster.image_url);
  img.alt = `Portrait of ${monster.name}`;
  img.loading = "lazy";
  img.width = img.height = 83;
  const text = el("div");
  const title = el("p", "title");
  title.append(el("span", "", monster.nickname || monster.name), el("span", "element", monster.element));
  const tags = el("p", "tags");
  if (monster.rarity && monster.rarity !== "common") tags.append(el("span", "tag rarity", monster.rarity));
  if (monster.level) tags.append(el("span", "tag", `Level ${monster.level}`));
  if (monster.nickname) tags.append(el("span", "tag", monster.name));
  text.append(title, tags, statBars(monster));
  card.append(img, text);
  if (train) card.append(trainButton(monster, train));
  return card;
}

// "Train" raises a monster by one level and spends a training point: without points it says how
// to earn one instead of just greying out.
function trainButton(monster, { points, onTrain }) {
  const foot = el("div", "card-foot");
  const button = el("button", "small", `Train to level ${(monster.level ?? 1) + 1}`);
  button.type = "button";
  button.disabled = points < 1;
  button.addEventListener("click", () => onTrain(monster, button));
  foot.append(button);
  if (points < 1) foot.append(el("span", "hint-inline", "Each player level gives one training point."));
  return foot;
}

// The player's card: name, level, progress to the next level and unspent training points.
function renderProfile(profile) {
  const name = el("div", "name", profile.username);
  const meta = el("p", "meta");
  meta.append(
    el("span", "level", `Level ${profile.level}`),
    el("span", "", `${profile.xp} XP`),
    el("span", "", `${profile.monsters_owned} monsters`),
  );
  // Level = 1 + XP / 100 (docs/game-rules.md): the bar shows the way to the next one.
  const toNext = 100 - (profile.xp % 100);
  const progress = el("div", "xp-bar");
  progress.setAttribute?.("role", "img");
  progress.setAttribute?.("aria-label", `${toNext} XP to level ${profile.level + 1}`);
  const fill = el("span");
  fill.style.width = `${profile.xp % 100}%`;
  progress.append(fill);
  const points = profile.training_points ?? 0;
  const training = el(
    "p",
    points ? "training ready" : "training",
    points
      ? `${points} training point${points === 1 ? "" : "s"} to spend: pick a monster in "Your monsters".`
      : `${toNext} XP to level ${profile.level + 1} and a training point.`,
  );
  return [name, meta, progress, training];
}

// A team with the names of its members (the collection is already on the page) and, when
// `actions` is given, its Edit and Delete buttons. Delete asks once more on the same button.
function renderTeam(team, collection, actions) {
  const names = new Map(
    collection.map((entry) => [entry.player_monster_id, `${entry.nickname || entry.name} (level ${entry.level ?? 1})`]),
  );
  const row = el("li", "team");
  row.append(
    el("span", "team-name", team.name),
    el("span", "team-size", `${team.member_ids.length} of ${team.max_size}`),
    el("span", "team-members", team.member_ids.map((id) => names.get(id) || `#${id}`).join(", ")),
  );
  if (actions) {
    const buttons = el("div", "team-actions");
    const edit = el("button", "small", "Edit");
    edit.type = "button";
    edit.addEventListener("click", () => actions.onEdit(team));
    const remove = el("button", "small danger", actions.confirming ? "Confirm delete" : "Delete");
    remove.type = "button";
    remove.addEventListener("click", () => actions.onDelete(team, remove));
    buttons.append(edit, remove);
    row.append(buttons);
  }
  return row;
}

// The members of a team being built: one checkbox per monster of the collection, at most `max`.
function renderTeamPicker(collection, chosen, max, onToggle) {
  return collection.map((entry) => {
    const id = entry.player_monster_id;
    const option = el("label", "pick");
    option.dataset.element = entry.element;
    const box = el("input");
    box.type = "checkbox";
    box.checked = chosen.has(id);
    box.disabled = !box.checked && chosen.size >= max;
    box.addEventListener("change", () => onToggle(id));
    const text = el("span", "pick-text");
    text.append(
      el("span", "pick-name", entry.nickname || entry.name),
      el("span", "pick-meta", `${entry.element}, level ${entry.level ?? 1}, attack ${entry.attack}`),
    );
    option.append(box, text);
    return option;
  });
}

const OUTCOME_WORDS = { win: "Won", loss: "Lost", fled: "Fled" };

// One past encounter: number, outcome, opponent, when, team and reward.
function renderHistoryEntry(entry) {
  const row = el("li", `history-entry ${entry.outcome}`);
  const { wild_monster: wild, team, reward } = entry.summary;
  const when = entry.created_at ? new Date(entry.created_at) : null;
  row.append(
    el("span", "history-id", `#${entry.id} `),
    el("span", "outcome", OUTCOME_WORDS[entry.outcome] || entry.outcome),
    el("span", "opponent", ` against ${wild || "an unknown monster"}`),
    el("span", "history-when", when && !Number.isNaN(when.getTime()) ? when.toLocaleString() : ""),
    el("span", "history-detail", `Team: ${team.join(", ") || "none"}. Reward: ${reward || "none"}.`),
  );
  return row;
}

// The battle report: your team's score against what the wild monster demands.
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

  const fills = [];
  const bar = (label, value, className) => {
    const line = el("div", "bar-label");
    line.append(el("span", "", label), el("span", "", String(value)));
    const track = el("div", `bar ${className}`);
    const fill = el("span");
    fill.style.width = "0%";
    fills.push([fill, `${Math.round((value / peak) * 100)}%`]);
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
  const advice = won
    ? []
    : [el("p", "ticket-advice", "To raise your score, train your monsters, put stronger ones in the team or pick an easier opponent.")];
  $("encounter-result").replaceChildren(head, bars, foot, ...advice);
  $("result-section").className = won ? "win" : "loss";
  $("result-section").hidden = false;
  // The bars grow from zero once the report is on screen (no animation if motion is reduced,
  // see the CSS); without a browser frame clock the final width is set at once.
  const fill = () => fills.forEach(([node, width]) => (node.style.width = width));
  if (globalThis.requestAnimationFrame) requestAnimationFrame(() => requestAnimationFrame(fill));
  else fill();
  // On a narrow screen the report is below the controls: bring it into view.
  const still = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  $("result-section").scrollIntoView?.({ behavior: still ? "auto" : "smooth", block: "nearest" });
}
