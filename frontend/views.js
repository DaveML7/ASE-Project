// Turning data into DOM nodes. Text only: nothing from the server is ever parsed as HTML.
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

const SECTIONS = ["player", "team", "encounter", "collection", "history", "catalogue"];
const showSections = (visible) => {
  for (const id of SECTIONS) $(`${id}-section`).hidden = !visible;
  $("auth-section").hidden = visible;
};

function renderMonster(monster) {
  const card = el("div", "card");
  card.dataset.element = monster.element;
  const img = el("img");
  img.src = imageUrl(monster.image_url);
  img.alt = `${monster.name}`;
  img.loading = "lazy";
  img.width = img.height = 52;
  const text = el("div");
  text.append(
    el("div", "title", monster.name),
    el(
      "div",
      "stats",
      `${monster.element} · HP ${monster.hp} · ATK ${monster.attack} · DEF ${monster.defence}` +
        (monster.level ? ` · Level ${monster.level}` : ""),
    ),
  );
  card.append(img, text);
  return card;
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
}
