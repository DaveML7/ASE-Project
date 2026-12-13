// The interactive battle: the wild monster and your team with their hit points, the three actions
// (attack, try to capture, flee) and what happened on every turn. No rule here: the server plays
// each action and says what is still allowed.

// One turn of the log as a sentence a player can follow: what you did, then what the wild monster did.
function describeTurn(entry, wildName) {
  const parts = [];
  if (entry.action === "attack") {
    parts.push(`Your team attacked ${wildName} for ${entry.damage} damage.`);
  } else if (entry.action === "capture") {
    const chance = Math.round((entry.chance ?? 0) * 100);
    parts.push(
      entry.success
        ? `You captured ${wildName} (${chance}% chance)!`
        : `You tried to capture ${wildName} (${chance}% chance) but it broke free.`,
    );
  } else {
    parts.push(entry.success ? "You fled and got away." : "You tried to flee but could not get away.");
  }
  if (entry.wild_strike) {
    const { target, damage, fainted } = entry.wild_strike;
    parts.push(`${wildName} hit ${target} for ${damage}${fainted ? ` and ${target} fainted` : ""}.`);
  }
  return parts.join(" ");
}

// The log as a list, newest turn first.
function renderBattleLog(log, wildName) {
  const list = el("ol", "battle-log");
  if (!log.length) return el("p", "battle-note", "No moves yet. Choose an action.");
  for (const entry of [...log].reverse()) {
    const mood = entry.success || (entry.action === "attack" && !entry.wild_strike?.fainted) ? "good" : "";
    const item = el("li", entry.wild_strike?.fainted ? "bad" : mood);
    item.append(el("span", "turn", `Turn ${entry.turn}`), describeTurn(entry, wildName));
    list.append(item);
  }
  return list;
}

// One fighter: name, level and a hit point bar.
function renderFighter({ name, level, hp, max_hp: maxHp }, kind) {
  const share = Math.max(0, Math.min(100, Math.round((hp / Math.max(1, maxHp)) * 100)));
  const row = el("div", `fighter ${kind}${hp === 0 ? " down" : share <= 35 ? " low" : ""}`);
  const title = el("span", "name", name);
  if (level) title.append(el("small", "", ` level ${level}`));
  const bar = el("div", "hp");
  bar.setAttribute?.("role", "img");
  bar.setAttribute?.("aria-label", `${hp} of ${maxHp} hit points`);
  const fill = el("span");
  fill.style.width = `${share}%`;
  bar.append(fill);
  row.append(title, el("span", "hp-text", hp === 0 ? "knocked out" : `${hp}/${maxHp} HP`), bar);
  return row;
}

const BATTLE_ACTIONS = {
  attack: ["Attack", "primary", "Your standing monsters hit together."],
  capture: ["Try to capture", "", "Tame the wild monster. The lower its HP, the better the chance."],
  flee: ["Flee", "danger", "Half the time you get away, with no XP."],
};

// The battle panel: `onAction(action)` plays one move; `busy` greys the buttons while it runs.
function renderBattle(battle, onAction, busy = false) {
  const wild = battle.wild_monster;
  const head = el("div", "battle-head");
  head.append(
    el("h2", "", `Battle: ${battle.template.name}`),
    el("p", "", `Difficulty ${battle.template.difficulty} of ${MAX_DIFFICULTY}, turn ${battle.log.length + 1}`),
  );

  const enemy = el("div", "fighter-box");
  enemy.append(el("h3", "", "Wild monster"), renderFighter({ ...wild, level: 0 }, "wild"));
  enemy.append(el("p", "battle-note", `${wild.element}, ${wild.rarity}`));
  const mine = el("div", "fighter-box");
  mine.append(el("h3", "", "Your team"), ...battle.team.map((member) => renderFighter(member, "mine")));
  const field = el("div", "battle-field");
  field.append(enemy, mine);

  const actions = el("div", "battle-actions");
  for (const name of battle.available_actions) {
    const [label, style, help] = BATTLE_ACTIONS[name] ?? [name, "", ""];
    const button = el("button", `big ${style}`.trim(), label);
    button.type = "button";
    button.disabled = busy;
    button.title = help;
    button.addEventListener("click", () => onAction(name));
    actions.append(button);
  }
  const notes = [];
  if (!battle.available_actions.includes("capture")) {
    notes.push(el("p", "battle-note", `You already own ${wild.name}, so it cannot be captured.`));
  }
  notes.push(
    el(
      "p",
      "battle-note",
      "Attack: your team hits together. Capture: tame the wild monster and add it to your collection. Flee: half the time you get away with no XP. If all your monsters are knocked out, you lose.",
    ),
  );
  return [head, field, actions, ...notes, el("p", "log-title", "What happened"), renderBattleLog(battle.log, wild.name)];
}
