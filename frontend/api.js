// Talking to the API gateway: the one place that knows the base URL, the token and the timeouts.
const API_BASE = "https://localhost:8443/api/v1";
// The API this page was written for: the server names its own in `/health` (API_VERSION of
// ase_common.config). A different one means the images are older (or newer) than these files.
const API_VERSION = "2026.12.15";
// The game has ten difficulties (the encounters schema allows 1 to 10) and a login lasts 30 minutes
// until the server says otherwise (`expires_in` of the login answer).
const MAX_DIFFICULTY = 10;
// `generation` counts the sessions of this page: an answer that arrives after the player has changed
// (logout, another login) belongs to the old session and is dropped instead of being drawn.
const state = { token: sessionStorage.getItem("token") || "", loginSeconds: 1800, generation: 0 };

const $ = (id) => document.getElementById(id);

// The gateway names its API version on every answer (`X-API-Version`). A page newer than the server
// (images built from an older checkout) sends requests the server does not know: they fail with
// "method not allowed" or are ignored. Say so once, with the fix, instead of letting actions fail.
let versionChecked = false;
function checkServerVersion(server) {
  if (versionChecked) return;
  versionChecked = true;
  $("api-base-label").textContent = `${API_BASE} (server version ${server || "older than 2026.12.15"})`;
  if (server === API_VERSION) return;
  notify(
    `This page is version ${API_VERSION} but the game server is ${server ? `version ${server}` : "an older version"}: ` +
      'some actions will fail. Rebuild the server with "docker compose up -d --build" and reload this page.',
    "error",
  );
}

// The notice under the top bar: what just happened, as a success, a piece of information or an error.
// Errors are announced at once by screen readers, the rest when the reader is idle.
function notify(message, kind = "error") {
  const notice = $("status");
  notice.textContent = message;
  notice.className = message ? `notice ${kind}` : "notice";
  notice.setAttribute?.("aria-live", kind === "error" ? "assertive" : "polite");
}
// Shorthand kept for the actions: an error by default, a success with `error = false`.
const status = (message, error = true) => notify(message, error ? "error" : "success");

const REQUEST_TIMEOUT_MS = 15000;

// A failed request: the HTTP status (0 when the server was not reached), the server's message,
// its rule violations (422) and how long to wait (429, 503).
class ApiError extends Error {
  constructor(message, { status = 0, violations = [], retryAfter = 0 } = {}) {
    super(message);
    this.status = status;
    this.violations = violations;
    this.retryAfter = retryAfter;
  }
}

// The gateway address without the path, as a person would type it to accept the certificate.
const API_ORIGIN = API_BASE.replace(/\/api\/v1$/, "");

// One call to the gateway: JSON in and out, the token added, errors turned into an ApiError.
async function api(path, { method = "GET", body, withHeaders = false } = {}) {
  // An active player is kept signed in: renew the login first when it is about to end.
  // (no await when it is not due: the request then leaves in the same tick)
  if (typeof loginRenewalDue === "function" && loginRenewalDue(path)) await renewLoginIfDue();
  const token = state.token;
  // A request that never answers must not freeze the page: cut it after a timeout.
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers: {
        ...(body ? { "Content-Type": "application/json" } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });
  } catch (error) {
    throw new ApiError(
      error.name === "AbortError"
        ? "The game server did not answer within 15 seconds. Check that it is running, then try again."
        : `Cannot reach the game server at ${API_ORIGIN}. Check that it is running and that this browser ` +
            `accepts its certificate: open ${API_ORIGIN}/health once and accept it.`,
    );
  } finally {
    clearTimeout(timer);
  }
  if (response.status === 401 && token && token === state.token) {
    // The login lapsed (or was revoked): forget it and send the player back to the sign-in form.
    state.token = "";
    sessionStorage.removeItem("token");
    if (typeof stopSessionClock === "function") stopSessionClock();
    if (typeof onSessionEnded === "function") onSessionEnded();
  }
  checkServerVersion(response.headers.get("X-API-Version"));
  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    // an HTML error page from a proxy: fall back to the HTTP status below
  }
  if (!response.ok) {
    const wait = Number(response.headers.get("Retry-After")) || 0;
    if ((response.status === 429 || response.status === 503) && wait > 0 && typeof startCooldown === "function") {
      startCooldown(wait, response.status === 429 ? "Too many requests in a short time." : "Part of the game is restarting.");
    }
    throw new ApiError(explain(response.status, data?.message, response.headers.get("Retry-After")), {
      status: response.status,
      violations: data?.violations || [],
      retryAfter: Number(response.headers.get("Retry-After")) || 0,
    });
  }
  return withHeaders ? { data, headers: response.headers } : data;
}

// What a failed request means for the player and what to do about it.
function explain(code, serverMessage, retryAfter) {
  const wait = Number(retryAfter) > 0 ? `${Number(retryAfter)} seconds` : "a moment";
  if (code === 429) return `Too many requests in a short time. Wait ${wait}, then try again.`;
  if (code === 401) return `Your session has ended: a login lasts ${Math.round(state.loginSeconds / 60)} minutes. Log in again to continue, your progress is saved.`;
  if (code === 503) return `Part of the game is restarting. Try again in ${wait}.`;
  if (code >= 500) return `The game server could not finish this (HTTP ${code}). Try again in ${wait}.`;
  if (!serverMessage) return `The request was refused (HTTP ${code}).`;
  // The server writes short lower-case reasons ("name must be ..."): make them a sentence.
  const sentence = serverMessage.charAt(0).toUpperCase() + serverMessage.slice(1);
  return /[.!?]$/.test(sentence) ? sentence : `${sentence}.`;
}

// One request per action at a time: a double click must not start two encounters.
// Buttons that manage their own state (pagination) opt out of the automatic re-enabling.
const busy = new Set();
// Starting an encounter (a quick fight or a battle) is limited by the server to 30 a minute, so the
// page spaces the starts out: after one, the start buttons rest for a moment and clicks on them
// are ignored. Mashing the button then never reaches the limit (and its wait of up to a minute).
const START_BUTTONS = ["start-encounter", "start-battle"];
const START_SPACING_MS = 2200; // 27 a minute at most
let startsResumeAt = 0;

// Wrap an action so a second click while it runs is ignored (and the button is disabled).
function once(name, action, { manageButton = false } = {}) {
  const isStart = START_BUTTONS.includes(name);
  return async (...args) => {
    if (busy.has(name)) return;
    if (isStart && Date.now() < startsResumeAt) return;
    const waiting = typeof cooldownRemaining === "function" ? cooldownRemaining() : 0;
    if (waiting > 0 && name !== "logout") {
      notify(`The server asked for a short pause. Try again in ${waiting} seconds.`, "error");
      return;
    }
    busy.add(name);
    const button = $(name);
    if (button && !manageButton) button.disabled = true;
    try {
      await action(...args);
    } finally {
      busy.delete(name);
      if (isStart) {
        // the buttons rest until the next start is allowed
        startsResumeAt = Date.now() + START_SPACING_MS;
        for (const id of START_BUTTONS) if ($(id) && id !== name) $(id).disabled = true;
        const rest = setTimeout(() => {
          for (const id of START_BUTTONS) if ($(id)) $(id).disabled = false;
        }, START_SPACING_MS);
        rest?.unref?.();
      } else if (button && !manageButton) button.disabled = false;
    }
  };
}

// The address of a monster's artwork, served by the gateway.
const imageUrl = (path) => (path ? `${API_BASE}${path}` : "");
