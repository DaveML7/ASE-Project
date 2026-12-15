// The friends screen: friend requests (US-26) and duels between friends (US-27).
// The page lists what the server says and sends the player's choices; who may challenge whom and who wins
// are decided by the server.
const social = { friends: [], duels: [], confirmingRemove: null };

// A button that runs `action` when clicked.
function actionButton(label, action, primary = false) {
  const button = el("button", primary ? "small primary" : "small", label);
  button.type = "button";
  button.addEventListener("click", () => socialAction(action));
  return button;
}

// The team chosen for a duel (the same team list as Play, kept in step by drawTeams).
const duelTeamId = () => Number($("duel-team").value) || null;

// Run one friends or duel action, tell the player what happened, then read the lists again.
const socialAction = once("social", async (action) => {
  try {
    const message = await action();
    if (message) status(message, false);
    await loadSocial();
  } catch (error) {
    status(error.message);
  }
});

// Fetch the friends and the duels, and draw both (only when something changed, so a click is never lost
// to a redraw).
async function loadSocial() {
  const generation = state.generation;
  const [friends, duels] = await Promise.all([api("/players/me/friends"), api("/encounters/duels")]);
  if (generation !== state.generation) return; // the player changed meanwhile: not this session's data
  const same = JSON.stringify([friends, duels]) === JSON.stringify([social.friends, social.duels]);
  [social.friends, social.duels] = [friends, duels];
  if (same && $("friends").children.length) return;
  drawFriends();
  drawDuels();
}

// Forget everything of the previous player: the lists, the typed username, the half-made removal.
function resetSocial() {
  social.friends = [];
  social.duels = [];
  social.confirmingRemove = null;
  $("friends").replaceChildren();
  $("duels").replaceChildren();
  $("friend-name").value = "";
  $("friend-error").textContent = "";
  if (socialTimer) clearInterval(socialTimer);
  socialTimer = null;
}

// While the Friends tab is open and the page is on screen, the lists are read again every 15 seconds
// (and at once when the player comes back to the page), so a request or a challenge sent by somebody
// else, or an answer to one of ours, shows up without leaving the tab. Nothing is asked while the
// page is hidden or another tab of the game is open.
const SOCIAL_REFRESH_MS = 15000;
let socialTimer = null;
function watchSocial() {
  if (socialTimer) return;
  socialTimer = setInterval(() => {
    const open = $("tab-friends").getAttribute("aria-pressed") === "true";
    if (!state.token || !open) {
      clearInterval(socialTimer);
      socialTimer = null;
    } else if (!busy.has("social") && !document.hidden) {
      loadSocial().catch(() => {}); // a failed refresh is silent: the next one tries again
    }
  }, SOCIAL_REFRESH_MS);
  socialTimer.unref?.();
}

// Back on the page (another window or browser tab was in front): read the lists at once.
function refreshSocialOnReturn() {
  const open = $("tab-friends").getAttribute?.("aria-pressed") === "true";
  if (state.token && open && !document.hidden && !busy.has("social")) loadSocial().catch(() => {});
}
document.addEventListener?.("visibilitychange", refreshSocialOnReturn);
globalThis.addEventListener?.("focus", refreshSocialOnReturn);

// The team choice of the duels, kept while the list is redrawn.
function drawDuelTeams() {
  const chosen = $("duel-team").value;
  $("duel-team").replaceChildren(
    ...(cache.teams.length
      ? cache.teams.map((team) => new Option(team.name, team.id))
      : [new Option("No team yet: create one first", "")]),
  );
  if (cache.teams.some((team) => String(team.id) === chosen)) $("duel-team").value = chosen;
}

// One line of a list: a main text, what it means and the buttons.
function socialRow(title, detail, ...buttons) {
  const row = el("li", "team");
  row.append(el("span", "team-name", title), el("span", "team-size"), el("span", "team-members", detail));
  if (buttons.length) {
    const actions = el("div", "team-actions");
    actions.append(...buttons);
    row.append(actions);
  }
  return row;
}

// Friend requests received, friends and requests sent.
function drawFriends() {
  const rows = [];
  for (const entry of social.friends) {
    const who = `${entry.username} (level ${entry.level})`;
    const id = entry.friendship_id;
    if (entry.status === "incoming") {
      rows.push(socialRow(who, "wants to be your friend", actionButton("Accept", () => answerFriend(entry), true), actionButton("Decline", () => removeFriend(entry, `Request of ${entry.username} declined.`))));
    } else if (entry.status === "friend") {
      const sure = social.confirmingRemove === id;
      rows.push(socialRow(who, "friend", actionButton("Challenge", () => challenge(entry), true), actionButton(sure ? "Confirm remove" : "Remove", () => confirmRemove(entry))));
    } else {
      rows.push(socialRow(entry.username, "request sent, waiting for an answer", actionButton("Cancel", () => removeFriend(entry, "Request cancelled."))));
    }
  }
  $("friends").replaceChildren(...(rows.length ? rows : [el("li", "empty", "No friends yet. Ask a player by username.")]));
}

// The server allows at most this many friends and open requests together.
const MAX_FRIEND_RELATIONS = 50;

// What stops a request before it is sent (empty when it can go): the server checks the same things,
// but saying so here costs no request and names the cause.
function friendProblem(username) {
  const known = social.friends.find((entry) => entry.username.toLowerCase() === username.toLowerCase());
  if (!username) return "Type the username of the player.";
  if (!USERNAME_RULE.test(username)) return "A username has 3 to 20 letters, digits or underscores.";
  if (username.toLowerCase() === cache.profile?.username?.toLowerCase()) return "That is your own username.";
  if (known?.status === "friend") return `${known.username} is already your friend.`;
  if (known?.status === "outgoing") return `You already asked ${known.username}: wait for the answer.`;
  if (known?.status === "incoming") return `${known.username} already asked you: accept the request below.`;
  if (social.friends.length >= MAX_FRIEND_RELATIONS) return `You can have at most ${MAX_FRIEND_RELATIONS} friends and open requests.`;
  return "";
}

// Ask a player, by username, to be a friend.
async function addFriend() {
  const username = $("friend-name").value.trim();
  $("friend-error").textContent = friendProblem(username);
  if ($("friend-error").textContent) return;
  try {
    const answer = await api("/players/me/friends", { method: "POST", body: { username } });
    $("friend-name").value = "";
    status(answer.status === "friend" ? `You and ${username} are friends now.` : `Request sent to ${username}.`, false);
    await loadSocial();
  } catch (error) {
    $("friend-error").textContent = error.message;
  }
}

// Accept a request somebody sent.
async function answerFriend(entry) {
  await api(`/players/me/friends/${entry.friendship_id}`, { method: "PATCH", body: { status: "accepted" } });
  return `You and ${entry.username} are friends now.`;
}

// Decline a request, cancel one, or remove a friend.
async function removeFriend(entry, message) {
  await api(`/players/me/friends/${entry.friendship_id}`, { method: "DELETE" });
  social.confirmingRemove = null;
  return message;
}

// Removing a friend asks once more, on the same button.
async function confirmRemove(entry) {
  if (social.confirmingRemove !== entry.friendship_id) {
    social.confirmingRemove = entry.friendship_id;
    drawFriends();
    return "";
  }
  return removeFriend(entry, `${entry.username} is not your friend any more.`);
}

// Challenge a friend with the team chosen above.
async function challenge(entry) {
  if (social.duels.some((duel) => duel.status === "pending" && duel.opponent.username === entry.username)) {
    throw new ApiError(`There is already a duel waiting with ${entry.username}.`);
  }
  const teamId = duelTeamId();
  if (!teamId) throw new ApiError("Choose a team for the duel first: create one in Teams if you have none.");
  await api("/encounters/duels", { method: "POST", body: { friend_id: entry.player_id, team_id: teamId } });
  return `Challenge sent to ${entry.username}. The duel is fought when they answer.`;
}

// Fight a challenge with the chosen team, or decline it (or cancel one the player sent).
async function answerDuel(duel, accept) {
  let body = { status: "declined" };
  if (accept) {
    const teamId = duelTeamId();
    if (!teamId) throw new ApiError("Choose a team for the duel first.");
    body = { status: "accepted", team_id: teamId };
  }
  const fought = await api(`/encounters/duels/${duel.id}`, { method: "PATCH", body });
  if (!accept) return "Duel declined.";
  return fought.winner === "you" ? `You won the duel against ${duel.opponent.username}.` : `You lost the duel against ${duel.opponent.username}.`;
}

// One line about a duel, from the point of view of the player.
function duelRow(duel) {
  const name = duel.opponent.username;
  if (duel.status === "declined") return socialRow(name, "duel declined");
  if (duel.status === "resolved") {
    const scores = duel.details?.scores;
    const mine = scores ? Math.round(scores[duel.role]) : "?";
    const theirs = scores ? Math.round(scores[duel.role === "challenger" ? "challenged" : "challenger"]) : "?";
    const result = duel.winner === "you" ? "You won" : "You lost";
    return socialRow(`${result} against ${name}`, `score ${mine} to ${theirs}`);
  }
  if (duel.role === "challenged") {
    return socialRow(name, "challenged you", actionButton("Fight", () => answerDuel(duel, true), true), actionButton("Decline", () => answerDuel(duel, false)));
  }
  return socialRow(name, "waiting for their answer", actionButton("Cancel", () => answerDuel(duel, false)));
}

// The duels of the player, newest first.
function drawDuels() {
  drawDuelTeams();
  $("duels").replaceChildren(...(social.duels.length ? social.duels.map(duelRow) : [el("li", "empty", "No duel yet. Challenge a friend.")]));
}
