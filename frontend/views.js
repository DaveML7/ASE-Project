// Turning data into DOM nodes. Text only: nothing from the server is ever parsed as HTML.
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// The catalogue is public: it stays on the page when nobody is signed in.
const PLAYER_SECTIONS = ["player", "team", "encounter", "collection", "history", "friends", "profile"];
// The screens a signed-in player moves between (the tab buttons are `tab-<name>`).
const TABS = ["play", "team", "monsters", "friends", "history", "bestiary", "profile"];
let currentTab = "play";

// Show one screen of the game; the page CSS hides the sections of the others.
function showTab(tab) {
  currentTab = TABS.includes(tab) ? tab : "play";
  $("page").dataset.tab = currentTab;
  for (const name of TABS) $(`tab-${name}`).setAttribute?.("aria-pressed", String(name === currentTab));
}

// Show or hide the sections that need a signed-in player.
const showSections = (signedIn) => {
  for (const id of PLAYER_SECTIONS) $(`${id}-section`).hidden = !signedIn;
  $("auth-section").hidden = signedIn;
  $("catalogue-section").hidden = false;
  $("tabs").hidden = !signedIn;
  if (signedIn) showTab(currentTab);
  else delete $("page").dataset.tab; // signed out: the pitch and the bestiary, no tabs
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

// Every level above the first raises a monster's attack by this share (the server's LEVEL_BONUS, so that
// the number shown here is the one the fights use).
const LEVEL_BONUS = 0.1;

// The attack of a monster at its current level: what a level up changes.
function attackAtLevel(monster) {
  return Math.round(monster.attack * (1 + LEVEL_BONUS * (Math.max(monster.level ?? 1, 1) - 1)));
}

// One labelled bar per characteristic: easier to compare than a sentence. The attack of a monster of the
// collection is shown at its level (the catalogue value is the one of level 1).
function statBars(monster) {
  const stats = el("div", "stats");
  for (const [label, key] of [["HP", "hp"], ["ATK", "attack"], ["DEF", "defence"]]) {
    const row = el("div", "stat");
    const track = el("span", "bar");
    const fill = el("span");
    const shown = key === "attack" ? attackAtLevel(monster) : monster[key];
    fill.style.width = `${Math.min(100, Math.round(((shown || 0) / statMaxima[key]) * 100))}%`;
    track.append(fill);
    const value = el("b", "", String(shown));
    if (key === "attack" && shown !== monster.attack) value.title = `${monster.attack} at level 1, +${Math.round(LEVEL_BONUS * 100)}% for every level`;
    row.append(el("abbr", "", label), track, value);
    stats.append(row);
  }
  return stats;
}

// A monster plate: portrait on an element-tinted ground, name, element, rarity and stat bars.
// A monster of the player's collection also shows its experience (it levels up by fighting).
function renderMonster(monster) {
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
  if (monster.xp !== undefined) card.append(monsterXp(monster));
  return card;
}

// The experience of a monster of the collection: a bar to its next level, filled by the fights
// it takes part in (the server says where the level starts and ends).
function monsterXp(monster) {
  const foot = el("div", "card-foot");
  const start = monster.level_start_xp ?? 0;
  if (monster.next_level_xp === null) {
    foot.append(el("span", "hint-inline", `Maximum level · ${monster.xp} XP`));
    return foot;
  }
  const next = monster.next_level_xp ?? monster.xp + 1;
  const bar = el("div", "xp-bar grow");
  bar.setAttribute?.("role", "img");
  bar.setAttribute?.("aria-label", `${next - monster.xp} XP to level ${(monster.level ?? 1) + 1}`);
  const fill = el("span");
  fill.style.width = `${Math.round(((monster.xp - start) / Math.max(1, next - start)) * 100)}%`;
  bar.append(fill);
  foot.append(bar, el("span", "hint-inline", `${monster.xp - start}/${next - start} XP to level ${(monster.level ?? 1) + 1}`));
  return foot;
}

// The avatar of a player is "default" (the initial) or "monster-<id>" (the portrait of a catalogue monster).
const AVATAR_DEFAULT = "default";
const avatarOf = (monsterId) => `monster-${monsterId}`;
const avatarMonsterId = (avatar) => /^monster-([0-9]{1,6})$/.exec(avatar || "")?.[1] ?? null;

// The trainer chip of the top bar: initial, name, level and the progress to the next level.
function renderProfile(profile) {
  const shown = profile.display_name || profile.username || "?";
  const portrait = avatarMonsterId(profile.avatar);
  const avatar = el("span", "avatar", portrait ? "" : shown.charAt(0).toUpperCase());
  if (portrait) {
    const img = el("img");
    img.src = imageUrl(`/monsters/${portrait}/image`);
    img.alt = "";
    img.width = img.height = 35;
    avatar.append(img);
  }
  const name = el("span", "name", shown);
  if (profile.display_name) name.title = `Username: ${profile.username}`;
  const level = el("span", "level", `Lv ${profile.level}`);
  // The server says where the current level started and where the next one begins.
  const start = profile.level_start_xp ?? 0;
  const next = profile.next_level_xp ?? profile.xp + 1;
  const toNext = Math.max(0, next - profile.xp);
  const progress = el("div", "xp-bar");
  progress.setAttribute?.("role", "img");
  progress.setAttribute?.("aria-label", `${toNext} XP to level ${profile.level + 1}`);
  progress.title = `${profile.xp} XP, ${toNext} to level ${profile.level + 1}`;
  const fill = el("span");
  fill.style.width = `${Math.round(((profile.xp - start) / Math.max(1, next - start)) * 100)}%`;
  progress.append(fill);
  const who = el("div", "who");
  const line = el("div", "who-line");
  line.append(name, level);
  who.append(line, progress, el("span", "sr-only", `${toNext} XP to level ${profile.level + 1}.`));
  return [avatar, who];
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
    const use = el("button", "small primary", "Use in Play");
    use.type = "button";
    use.addEventListener("click", () => actions.onUse(team));
    const edit = el("button", "small", "Edit");
    edit.type = "button";
    edit.addEventListener("click", () => actions.onEdit(team));
    const check = el("button", "small", "Check rules");
    check.type = "button";
    check.addEventListener("click", () => actions.onCheck(team));
    const remove = el("button", "small danger", actions.confirming ? "Confirm delete" : "Delete");
    remove.type = "button";
    remove.addEventListener("click", () => actions.onDelete(team, remove));
    buttons.append(use, edit, check, remove);
    row.append(buttons);
    if (actions.check) {
      const { valid, violations } = actions.check;
      row.append(
        el(
          "p",
          valid ? "team-check ok" : "team-check bad",
          valid
            ? "This team follows the rules: it can start an encounter."
            : `Not valid: ${violations.join(" ")} Edit the team to fix it.`,
        ),
      );
    }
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
      el("span", "pick-meta", `${entry.element}, level ${entry.level ?? 1}, attack ${attackAtLevel(entry)}`),
    );
    option.append(box, text);
    return option;
  });
}

// The chosen opponent: the template's story and difficulty, and the wild monster's plate.
function renderOpponent(template) {
  const intro = el("p", "opponent-intro");
  intro.append(el("b", "", `${template.name}, difficulty ${template.difficulty} of ${MAX_DIFFICULTY}. `), template.description || "");
  return template.wild_monster ? [intro, renderMonster(template.wild_monster)] : [intro];
}

// Who fought: the team members as they were in the encounter (a snapshot, kept even if the
// team changed later).
function teamLine(team) {
  const members = team.map((m) => `${m.name} (level ${m.level ?? 1}, attack ${attackAtLevel(m)})`).join(", ");
  return `Your team: ${members || "none"}.`;
}

// The full record of a past encounter (US-24): team, opponent, how it went, experience and reward.
function renderHistoryDetail(entry) {
  const { details } = entry;
  const wild = details.wild_monster;
  const resolution = details.resolution || {};
  const box = el("div", "history-more");
  box.append(
    el("p", "", `${details.template}, difficulty ${details.difficulty}, against ${wild.name} (${wild.element}, hp ${wild.hp}, defence ${wild.defence}).`),
    el("p", "", teamLine(details.team)),
  );
  if (resolution.mode === "battle") {
    box.append(
      el("p", "", `A battle of ${resolution.turns} turn${resolution.turns === 1 ? "" : "s"}${resolution.captured ? `: you captured ${wild.name}` : ""}.`),
      renderBattleLog(resolution.log || [], wild.name),
    );
  } else {
    const { score, threshold, team_power: power, element_advantage: advantage } = resolution;
    box.append(
      el("p", "", `Team power ${power}, element advantage ${Math.round((advantage ?? 0) * 100)}%: score ${score} against ${threshold} needed.`),
    );
  }
  box.append(el("p", "", `+${details.xp_gained ?? 0} XP for you and for each monster of the team. ${rewardLine(entry.outcome, details)}`));
  return box;
}

const OUTCOME_WORDS = { win: "Won", loss: "Lost", fled: "Fled" };

// One past encounter: number, outcome, opponent, when, team and reward; `onDetails` adds the
// button that opens its full record.
function renderHistoryEntry(entry, onDetails) {
  const row = el("li", `history-entry ${entry.outcome}`);
  const { wild_monster: wild, team, reward } = entry.summary;
  const when = entry.created_at ? new Date(entry.created_at) : null;
  row.append(
    el("span", "history-id", `#${entry.id} `),
    el("span", "outcome", OUTCOME_WORDS[entry.outcome] || entry.outcome),
    el("span", "opponent", ` against ${wild || "an unknown monster"}`),
    el("span", "history-when", when && !Number.isNaN(when.getTime()) ? when.toLocaleString() : ""),
    el("span", "history-detail", `Team: ${team.join(", ") || "none"}. +${entry.summary.xp_gained ?? 0} XP. Reward: ${reward || "none"}.`),
  );
  if (onDetails) {
    const more = el("button", "small link", "Details");
    more.type = "button";
    more.setAttribute?.("aria-expanded", "false");
    more.addEventListener("click", () => onDetails(entry, row, more));
    row.append(more);
  }
  return row;
}

// What the encounter gave: the player's XP, then one line for each monster of the team.
function xpLines(progress, team, gained) {
  const names = new Map(team.map((member) => [member.player_monster_id, member.name]));
  const lines = [
    el("p", "ticket-foot", gained ? `You earned ${gained} XP and are now level ${progress.level}.` : "No XP for this one."),
  ];
  if (!gained) return lines;
  const list = el("ul", "xp-lines");
  for (const m of progress.monsters || []) {
    const up = m.level > m.level_before;
    const name = names.get(m.player_monster_id) ?? "A monster";
    list.append(el("li", up ? "up" : "", `${name}: +${gained} XP (${m.xp} in total)${up ? `, reached level ${m.level}!` : ""}`));
  }
  lines.push(list);
  return lines;
}

// One sentence that says whether the player got a monster and why (the server gives the reason in
// `reward_status`; a record saved before that field existed gets a plain sentence).
function rewardLine(outcome, details) {
  const wild = details.wild_monster?.name ?? "the wild monster";
  const chance = Math.round((details.reward_chance ?? 0) * 100);
  const battle = details.resolution?.mode === "battle";
  switch (details.reward_status) {
    case "captured":
      return `You captured ${wild}: it is now in your collection.`;
    case "granted":
      return `New monster: ${details.reward.name} joined your collection (a win has a ${chance}% chance of a reward).`;
    case "missed":
      return (
        `No new monster this time: a win rewards one with a ${chance}% chance.` +
        (battle ? ` You did not capture ${wild}.` : ` To catch ${wild} itself, play a battle and use Try to capture.`)
      );
    case "owns_all":
      return "You already own every monster, so there is no new one to win.";
    case "not_won":
      return outcome === "fled" ? "You fled: no XP and no new monster." : "No new monster: only a win can reward one.";
    default:
      return details.reward ? `New monster: ${details.reward.name}.` : "No new monster.";
  }
}

// The headline word of an outcome.
function verdictOf(outcome, resolution) {
  if (outcome === "win") return resolution.captured ? "captured" : "win";
  return outcome; // loss or fled
}
const VERDICT_WORDS = { win: "Victory", captured: "Captured", loss: "Defeat", fled: "Escaped" };

// One sentence that says why it ended like this.
function whyLine(verdict, details, resolution) {
  const wild = details.wild_monster.name;
  if (resolution.mode === "battle") {
    const turns = `${resolution.turns} turn${resolution.turns === 1 ? "" : "s"}`;
    if (verdict === "captured") return `You captured ${wild} in ${turns}.`;
    if (verdict === "win") return `You wore ${wild} down in ${turns}.`;
    if (verdict === "fled") return `You fled from ${wild} after ${turns}.`;
    return `${wild} knocked out all your monsters in ${turns}.`;
  }
  const { score, threshold } = resolution;
  return verdict === "win"
    ? `Your score ${score} beat the ${threshold} needed.`
    : `Your score ${score} was below the ${threshold} needed to beat ${wild}.`;
}

// The report of one encounter, from a quick fight or a battle: who you met, what happened,
// the moves used, the experience of the player and of every monster, and the reward.
function renderResult(encounter) {
  const { outcome, details, progress } = encounter;
  const resolution = details.resolution;
  const verdict = verdictOf(outcome, resolution);
  const battle = resolution.mode === "battle";

  const head = el("div", "ticket-head");
  head.append(
    el("span", `verdict ${verdict}`, VERDICT_WORDS[verdict] ?? outcome),
    el("span", "vs", `against ${details.wild_monster.name} (${details.wild_monster.element}), ${details.template}, difficulty ${details.difficulty}`),
  );
  const parts = [head, el("p", "ticket-why", whyLine(verdict, details, resolution))];

  const fills = [];
  if (!battle) {
    const { score, threshold, team_power: teamPower } = resolution;
    const peak = Math.max(score, threshold, teamPower, 1);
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
    bars.append(bar("Your score", score, verdict === "win" ? "score" : "score lost"), bar("Needed to win", threshold, "threshold"));
    const advantage = Math.round((resolution.element_advantage ?? 0) * 100);
    parts.push(bars, el("p", "ticket-team", `${teamLine(details.team || [])} Team power ${teamPower}, element advantage ${advantage}%.`));
  } else {
    parts.push(el("p", "ticket-team", teamLine(details.team || [])));
    if ((resolution.log || []).length) {
      parts.push(el("p", "log-title", "Moves"), renderBattleLog(resolution.log, details.wild_monster.name));
    }
  }

  parts.push(...xpLines(progress, details.team || [], progress.xp_gained));
  parts.push(
    el(
      "p",
      "ticket-foot",
      rewardLine(outcome, details),
    ),
  );
  if (verdict === "loss") {
    parts.push(
      el(
        "p",
        "ticket-advice",
        battle
          ? "Next time: put three monsters in the team, capture or flee before they all faint, or pick an easier opponent."
          : "To raise your score, put three monsters in the team (every member adds its attack), use stronger ones or pick an easier opponent. Your monsters grow with every fight.",
      ),
    );
  }
  $("encounter-result").replaceChildren(...parts);
  $("result-section").className = verdict;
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
