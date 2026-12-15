// The profile screen (US-04, US-08): display name, avatar and faction of the player.
// The username is the login and never changes. The faction doubles the chance of its element among the
// rewards: the page says so, the server applies it.
const DISPLAY_NAME_MAX = 30;
const FACTIONS = ["fire", "water", "nature", "air", "earth"];

// The avatar the player has picked in the form (the server keeps it as a short word).
let avatarChoice = AVATAR_DEFAULT;

// The avatar picker: the player's initial, or the portrait of any monster of the catalogue.
function drawAvatarPicker() {
  const choices = [[AVATAR_DEFAULT, null], ...(cache.catalogue || []).map((m) => [avatarOf(m.id), m])];
  $("profile-avatar").replaceChildren(
    ...choices.map(([value, monster]) => {
      const button = el("button", "avatar-choice");
      button.type = "button";
      button.setAttribute("aria-pressed", String(value === avatarChoice));
      button.title = monster ? monster.name : "Your initial";
      if (monster) {
        const img = el("img");
        img.src = imageUrl(monster.image_url);
        img.alt = monster.name;
        img.width = img.height = 48;
        button.append(img);
      } else {
        button.append(el("span", "initial", ((cache.profile?.display_name || cache.profile?.username || "?")[0] || "?").toUpperCase()));
      }
      button.addEventListener("click", () => chooseAvatar(value));
      return button;
    }),
  );
}

// Pick an avatar in the form (it is saved with the rest of the form).
function chooseAvatar(value) {
  avatarChoice = value;
  drawAvatarPicker();
}

// Empty the form (nobody is signed in, or another player is about to be).
function resetProfileForm() {
  avatarChoice = AVATAR_DEFAULT;
  $("profile-username").textContent = "";
  $("profile-name").value = "";
  $("profile-faction").value = "";
  $("profile-error").textContent = "";
  $("profile-avatar").replaceChildren();
}

// Fill the form with what the server knows about the player.
function drawProfileForm() {
  const profile = cache.profile;
  if (!profile) return;
  $("profile-username").textContent = profile.username;
  $("profile-name").value = profile.display_name || "";
  $("profile-faction").value = profile.faction || "";
  avatarChoice = profile.avatar || AVATAR_DEFAULT;
  drawAvatarPicker();
}

// What is wrong with the form, as a sentence for the player (empty when it is fine).
function profileProblem(name) {
  return name.length > DISPLAY_NAME_MAX ? `The display name has at most ${DISPLAY_NAME_MAX} characters.` : "";
}

// Send the form: an empty name or faction clears it.
async function saveProfile() {
  const name = $("profile-name").value.trim();
  const problem = profileProblem(name);
  $("profile-error").textContent = problem;
  if (problem) return;
  const body = { display_name: name || null, faction: $("profile-faction").value || null, avatar: avatarChoice };
  const generation = state.generation;
  try {
    const saved = await api("/players/me", { method: "PATCH", body });
    if (generation !== state.generation) return;
    cache.profile = saved;
    $("profile").replaceChildren(...renderProfile(cache.profile));
    drawProfileForm();
    status("Profile saved.", false);
  } catch (error) {
    $("profile-error").textContent = error.message;
  }
}
