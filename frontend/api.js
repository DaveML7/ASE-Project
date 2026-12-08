// Talking to the API gateway: the one place that knows the base URL, the token and the timeouts.
const API_BASE = "https://localhost:8443/api/v1";
const state = { token: sessionStorage.getItem("token") || "" };

const $ = (id) => document.getElementById(id);
// Show a message in the status line (an error by default, so it is styled as one).
const status = (message, error = true) => {
  $("status").textContent = message;
  $("status").className = error ? "error" : "muted";
};

const REQUEST_TIMEOUT_MS = 15000;

// One call to the gateway: JSON in and out, the token added, errors turned into a readable message.
async function api(path, { method = "GET", body, withHeaders = false } = {}) {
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
    throw new Error(
      error.name === "AbortError" ? "The server did not answer in time." : "Cannot reach the server.",
    );
  } finally {
    clearTimeout(timer);
  }
  if (response.status === 401 && token === state.token) {
    state.token = "";
    sessionStorage.removeItem("token");
  }
  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    // an HTML error page from a proxy: fall back to the HTTP status below
  }
  if (!response.ok) throw new Error(data?.message || `HTTP ${response.status}`);
  return withHeaders ? { data, headers: response.headers } : data;
}

// One request per action at a time: a double click must not start two encounters.
// Buttons that manage their own state (pagination) opt out of the automatic re-enabling.
const busy = new Set();
// Wrap an action so a second click while it runs is ignored (and the button is disabled).
function once(name, action, { manageButton = false } = {}) {
  return async (...args) => {
    if (busy.has(name)) return;
    busy.add(name);
    const button = $(name);
    if (button && !manageButton) button.disabled = true;
    try {
      await action(...args);
    } finally {
      busy.delete(name);
      if (button && !manageButton) button.disabled = false;
    }
  };
}

// The address of a monster's artwork, served by the gateway.
const imageUrl = (path) => (path ? `${API_BASE}${path}` : "");
