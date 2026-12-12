// How long the login lasts and how long the server asks the player to wait.
// A login lasts a fixed time (the token's `expires_in`): a clock in the top bar counts it down and,
// two minutes before the end, a banner says so and offers to log in again. When the server answers
// "too many requests" (429) or "restarting" (503) with `Retry-After`, a banner counts the wait down
// and the action buttons refuse to fire until it is over.

const SESSION_WARNING_SECONDS = 120;
let sessionEndsAt = 0; // milliseconds since the epoch, 0 when unknown
let cooldownEndsAt = 0;
let cooldownLength = 0;
let sessionTimer = null;
let cooldownTimer = null;

// 125 seconds as "2:05".
function clockText(seconds) {
  const whole = Math.max(0, Math.ceil(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

// Run `step` again in a second; the timer never keeps a test process alive.
function everySecond(step) {
  const timer = setTimeout(step, 1000);
  timer?.unref?.();
  return timer;
}

// Seconds left of the login (Infinity when the page does not know the end).
function sessionSecondsLeft() {
  return sessionEndsAt ? (sessionEndsAt - Date.now()) / 1000 : Infinity;
}

// Draw the clock and the warning for the seconds left, and schedule the next tick.
function tickSession() {
  clearTimeout(sessionTimer);
  if (!sessionEndsAt) return;
  const left = sessionSecondsLeft();
  if (left <= 0) {
    stopSessionClock();
    if (state.token) {
      state.token = "";
      sessionStorage.removeItem("token");
      if (typeof onSessionEnded === "function") onSessionEnded();
      notify(explain(401), "error");
    }
    return;
  }
  $("session-clock").textContent = clockText(left);
  $("session").dataset.low = String(left <= SESSION_WARNING_SECONDS);
  $("session-warning").hidden = left > SESSION_WARNING_SECONDS;
  $("session-countdown").textContent = clockText(left);
  sessionTimer = everySecond(tickSession);
}

// Start counting a login that lasts `seconds` from now (or until `endsAt`, after a page reload).
function startSessionClock(seconds, endsAt = Date.now() + seconds * 1000) {
  if (!Number.isFinite(endsAt) || endsAt <= Date.now()) return;
  sessionEndsAt = endsAt;
  sessionStorage.setItem("sessionEndsAt", String(endsAt));
  $("session").hidden = false;
  tickSession();
}

// Forget the clock (logout, or a login that ended).
function stopSessionClock() {
  clearTimeout(sessionTimer);
  sessionEndsAt = 0;
  sessionStorage.removeItem("sessionEndsAt");
  $("session").hidden = true;
  $("session-warning").hidden = true;
}

// After a reload the token is still in the tab: pick the clock up where it was.
function resumeSessionClock() {
  const endsAt = Number(sessionStorage.getItem("sessionEndsAt"));
  if (state.token && Number.isFinite(endsAt) && endsAt > Date.now()) startSessionClock(0, endsAt);
}

// Seconds the server asked the player to wait (0 when nothing is pending).
function cooldownRemaining() {
  return cooldownEndsAt > Date.now() ? Math.ceil((cooldownEndsAt - Date.now()) / 1000) : 0;
}

// Draw the wait banner and schedule the next tick.
function tickCooldown() {
  clearTimeout(cooldownTimer);
  const left = cooldownRemaining();
  $("cooldown").hidden = left === 0;
  if (left === 0) {
    cooldownLength = 0;
    return;
  }
  $("cooldown-seconds").textContent = String(left);
  $("cooldown-fill").style.width = `${Math.round((left / Math.max(1, cooldownLength)) * 100)}%`;
  cooldownTimer = everySecond(tickCooldown);
}

// The server said "wait `seconds`" (429 or 503 with Retry-After): count it down in a banner.
function startCooldown(seconds, reason = "Too many requests in a short time.") {
  if (!(seconds > 0)) return;
  cooldownLength = Math.min(seconds, 600);
  cooldownEndsAt = Date.now() + cooldownLength * 1000;
  $("cooldown-reason").textContent = reason;
  tickCooldown();
}
