// Giving a monster of the collection a nickname (US-13): 1 to 30 characters, or none to go back to its name.
// The page only collects the text: the server checks it and decides what is stored.
const NICKNAME_MAX = 30;

// The "nickname" strip at the foot of a monster plate: a button that opens a small form.
function nicknameEditor(entry) {
  const foot = el("div", "card-foot");
  const open = el("button", "small", entry.nickname ? "Change nickname" : "Add a nickname");
  open.type = "button";
  const form = el("form", "nickname-form");
  form.hidden = true;
  form.noValidate = true;
  const input = el("input");
  input.maxLength = NICKNAME_MAX;
  input.value = entry.nickname || "";
  input.placeholder = entry.name;
  input.setAttribute("aria-label", `Nickname of ${entry.name}`);
  const save = el("button", "small primary", "Save");
  save.type = "submit";
  form.append(input, save);
  if (entry.nickname) {
    const clear = el("button", "small", "Remove");
    clear.type = "button";
    clear.addEventListener("click", () => setNickname(entry, null));
    form.append(clear);
  }
  open.addEventListener("click", () => {
    form.hidden = !form.hidden;
    if (!form.hidden) input.focus?.();
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault?.();
    return setNickname(entry, input.value.trim() || null);
  });
  foot.append(open, form);
  return foot;
}

// Save (or remove, with `null`) a nickname, then show the collection and the teams again.
const setNickname = once("nickname", async (entry, nickname) => {
  try {
    await api(`/players/me/monsters/${entry.player_monster_id}`, { method: "PATCH", body: { nickname } });
    status(nickname ? `${entry.name} is now called ${nickname}.` : `${entry.name} has its own name back.`, false);
    await refresh({ collection: true, teams: true });
  } catch (error) {
    status(error.message);
  }
});
