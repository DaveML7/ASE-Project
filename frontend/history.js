// The encounter history panel: newest first, older pages on request, safe across account changes.
let historyRequest = 0;
let historyBefore = "";

// Empty the history list and forget its position.
function clearHistory() {
  historyRequest++;
  historyBefore = "";
  $("history").replaceChildren();
  $("older-history").disabled = true;
}

// Fetch one page of the history (keyset pagination) and append it to the list.
async function loadHistory(before = "") {
  const current = ++historyRequest;
  const token = state.token;
  $("older-history").disabled = true;
  try {
    const query = before ? `?before=${before}` : "";
    const { data: history, headers } = await api(`/history${query}`, { withHeaders: true });
    if (current !== historyRequest || token !== state.token) return;
    historyBefore = headers.get("Link")?.match(/[?&]before=([0-9]{1,19})(?:&|>)/)?.[1] || "";
    if (history.length) {
      $("history").replaceChildren(...history.map(renderHistoryEntry));
    } else {
      $("history").replaceChildren(
        el("li", "empty", before ? "No older encounters." : "No encounters yet: start one with a team."),
      );
    }
  } catch (error) {
    if (current === historyRequest) {
      if (!state.token) clearHistory();
      status(error.message);
    }
  } finally {
    if (current === historyRequest) $("older-history").disabled = !historyBefore;
  }
}
