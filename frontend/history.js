// The encounter history panel: newest first, older pages on request, safe across account changes.
let historyRequest = 0;
let historyBefore = "";

function clearHistory() {
  historyRequest++;
  historyBefore = "";
  $("history").textContent = "";
  $("older-history").disabled = true;
}

async function loadHistory(before = "") {
  const current = ++historyRequest;
  const token = state.token;
  $("older-history").disabled = true;
  try {
    const query = before ? `?before=${before}` : "";
    const { data: history, headers } = await api(`/history${query}`, { withHeaders: true });
    if (current !== historyRequest || token !== state.token) return;
    historyBefore = headers.get("Link")?.match(/[?&]before=([0-9]{1,19})(?:&|>)/)?.[1] || "";
    $("history").textContent = history.length
      ? history
          .map(
            (entry) =>
              `#${entry.id} ${entry.outcome} vs ${entry.summary.wild_monster || "unknown monster"} ` +
              `(team: ${entry.summary.team.join(", ")}) · reward: ${entry.summary.reward || "none"}`,
          )
          .join("\n")
      : before ? "No older encounters." : "No encounters yet.";
  } catch (error) {
    if (current === historyRequest) {
      if (!state.token) clearHistory();
      status(error.message);
    }
  } finally {
    if (current === historyRequest) $("older-history").disabled = !historyBefore;
  }
}
