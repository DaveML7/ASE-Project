// The encounter history panel: newest first, 5 or 10 per page, pages back and forth, safe across
// account changes. The server pages with a cursor (`before`), so the page remembers the cursor of
// every page it has shown to be able to go back.
let historyRequest = 0;
let historyLimit = 5;
let historyCursors = [""]; // the `before` of each page seen so far: index 0 is the newest page
let historyPage = 0;
let historyBefore = ""; // the cursor of the next older page, "" on the oldest one
let historyStale = true; // the list is fetched when the History tab opens, and again after a change

// Show where the list is and which way it can move.
function drawHistoryPager(busyNow = false) {
  $("older-history").disabled = busyNow || !historyBefore;
  $("newer-history").disabled = busyNow || historyPage === 0;
  $("history-page").textContent = `Page ${historyPage + 1}`;
}

// Empty the history list and forget its position.
function clearHistory() {
  historyRequest++;
  historyCursors = [""];
  historyPage = 0;
  historyBefore = "";
  historyStale = true;
  $("history").replaceChildren();
  drawHistoryPager();
}

// Fetch one page of the history (0 is the newest) and show it in place of the current one.
async function loadHistory(page = 0) {
  const current = ++historyRequest;
  const token = state.token;
  const before = historyCursors[page] ?? "";
  drawHistoryPager(true);
  try {
    const query = `?limit=${historyLimit}${before ? `&before=${before}` : ""}`;
    const { data: history, headers } = await api(`/history${query}`, { withHeaders: true });
    if (current !== historyRequest || token !== state.token) return;
    historyPage = page;
    historyStale = false;
    historyBefore = headers.get("Link")?.match(/[?&]before=([0-9]{1,19})(?:&|>)/)?.[1] || "";
    historyCursors = historyCursors.slice(0, page + 1);
    if (historyBefore) historyCursors.push(historyBefore);
    if (history.length) {
      $("history").replaceChildren(...history.map((entry) => renderHistoryEntry(entry, toggleHistoryDetail)));
    } else {
      $("history").replaceChildren(
        el("li", "empty", page ? "No older encounters." : "No encounters yet. Pick a team and an opponent above."),
      );
    }
  } catch (error) {
    if (current === historyRequest) {
      if (!state.token) clearHistory();
      status(error.message);
    }
  } finally {
    if (current === historyRequest) drawHistoryPager();
  }
}

// The history changed (an encounter ended): reload it now if it is on screen, else when it opens.
function markHistoryStale() {
  historyStale = true;
  return currentTab === "history" ? loadHistory(0) : undefined;
}

// Show 5 or 10 encounters per page, starting again from the newest.
function setHistoryLimit(limit) {
  historyLimit = limit;
  return loadHistory(0);
}

// Open the full record of a past encounter under its row (fetched once), or hide it again.
async function toggleHistoryDetail(entry, row, button) {
  if (!row.detail) {
    try {
      row.detail = renderHistoryDetail(await api(`/history/${entry.id}`));
    } catch (error) {
      status(error.message);
      return;
    }
    row.detail.hidden = true;
    row.append(row.detail);
  }
  row.detail.hidden = !row.detail.hidden;
  button.textContent = row.detail.hidden ? "Details" : "Hide details";
  button.setAttribute?.("aria-expanded", String(!row.detail.hidden));
}
