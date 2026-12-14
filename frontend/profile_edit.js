// The profile screen (US-04, US-08): display name, avatar and faction of the player.
// The username is the login and never changes. The faction doubles the chance of its element among the
// rewards: the page says so, the server applies it.
const DISPLAY_NAME_MAX = 30;
const AVATAR_MAX = 40;
const FACTIONS = ["fire", "water", "nature", "air", "earth"];

// Fill the form with what the server knows about the player.
function drawProfileForm() {
  const profile = cache.profile;
  if (!profile) return;
  $("profile-username").textContent = profile.username;
  $("profile-name").value = profile.display_name || "";
  $("profile-avatar").value = profile.avatar || "";
  $("profile-faction").value = profile.faction || "";
}

// What is wrong with the form, as a sentence for the player (empty when it is fine).
function profileProblem(name, avatar) {
  if (name.length > DISPLAY_NAME_MAX) return `The display name has at most ${DISPLAY_NAME_MAX} characters.`;
  if (avatar.length > AVATAR_MAX) return `The avatar has at most ${AVATAR_MAX} characters.`;
  return "";
}

// Send the form: an empty name or faction clears it, an empty avatar is left as it is.
async function saveProfile() {
  const name = $("profile-name").value.trim();
  const avatar = $("profile-avatar").value.trim();
  const problem = profileProblem(name, avatar);
  $("profile-error").textContent = problem;
  if (problem) return;
  const body = { display_name: name || null, faction: $("profile-faction").value || null };
  if (avatar) body.avatar = avatar;
  try {
    cache.profile = await api("/players/me", { method: "PATCH", body });
    $("profile").replaceChildren(...renderProfile(cache.profile));
    drawProfileForm();
    status("Profile saved.", false);
  } catch (error) {
    $("profile-error").textContent = error.message;
  }
}
