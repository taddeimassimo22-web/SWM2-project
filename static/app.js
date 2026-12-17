const actionForm = document.querySelector("#actionForm");
const actionSelect = document.querySelector("#action");
const actionHint = document.querySelector("#actionHint");
const fileField = document.querySelector("#fileField");
const audioFile = document.querySelector("#audioFile");
const trackField = document.querySelector("#trackField");
const trackName = document.querySelector("#trackName");
const submitButton = document.querySelector("#submitButton");
const buttonLabel = document.querySelector("#buttonLabel");
const resultContent = document.querySelector("#resultContent");
const serviceState = document.querySelector("#serviceState");
const serviceStateText = document.querySelector("#serviceStateText");

const actionCopy = {
  new: ["Create database", "Create a new fingerprint database from an audio file."],
  add: ["Add track", "Add this audio file to an existing database."],
  match: ["Identify clip", "Compare an audio clip with tracks in the selected database."],
  list: ["List tracks", "Show the tracks currently stored in this database."],
  remove: ["Remove track", "Remove a stored track by its exact identifier."],
};

function updateActionFields() {
  const action = actionSelect.value;
  const needsFile = ["new", "add", "match"].includes(action);
  const needsTrack = action === "remove";
  fileField.hidden = !needsFile;
  audioFile.required = needsFile;
  trackField.hidden = !needsTrack;
  trackName.required = needsTrack;
  buttonLabel.textContent = actionCopy[action][0];
  actionHint.textContent = actionCopy[action][1];
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function renderError(message) {
  resultContent.replaceChildren();
  const panel = element("div", "result-summary error");
  panel.append(element("h3", "", "Action could not be completed"));
  panel.append(element("p", "", message || "The server returned an unexpected error."));
  resultContent.append(panel);
}

function renderSuccess(data) {
  resultContent.replaceChildren();
  const result = data.result || {};
  const analysis = result.insights?.analysis;

  if (analysis) {
    const panel = element("section", "result-summary");
    const topline = element("div", "analysis-topline");
    topline.append(element("h3", "", "Match analysis"));
    topline.append(element("span", `badge ${analysis.classification || ""}`, (analysis.classification || "unknown").replaceAll("_", " ")));
    panel.append(topline);
    panel.append(element("p", "", analysis.summary || "No summary was returned."));
    if (analysis.confidence !== null && analysis.confidence !== undefined) {
      panel.append(element("p", "confidence", `Hash-count ratio: ${(analysis.confidence * 100).toFixed(1)}% (heuristic, not a probability)`));
    }
    if (Array.isArray(analysis.diagnostics) && analysis.diagnostics.length) {
      const list = element("ul", "diagnostics");
      analysis.diagnostics.forEach((item) => list.append(element("li", "", item)));
      panel.append(list);
    }
    resultContent.append(panel);
  } else {
    const panel = element("div", "result-summary");
    panel.append(element("h3", "", data.action === "list" ? "Database contents" : "Done"));
    const message = data.action === "remove"
      ? `Removed: ${(result.removed || []).join(", ")}`
      : data.action === "new" ? "Database created and audio fingerprinted."
        : data.action === "add" ? "Audio fingerprinted and added to the database."
          : "Request completed.";
    panel.append(element("p", "", message));
    resultContent.append(panel);
  }

  if (result.audfprint) {
    const details = element("details", "raw-output");
    details.append(element("summary", "", "Audfprint output"));
    details.append(element("pre", data.action === "list" ? "list-output" : "", result.audfprint));
    resultContent.append(details);
  }
}

async function checkHealth() {
  try {
    const response = await fetch("/health", { cache: "no-store" });
    if (!response.ok) throw new Error("offline");
    serviceState.classList.remove("is-offline");
    serviceState.classList.add("is-online");
    serviceStateText.textContent = "API connected";
  } catch (_error) {
    serviceState.classList.remove("is-online");
    serviceState.classList.add("is-offline");
    serviceStateText.textContent = "API unavailable";
  }
}

actionSelect.addEventListener("change", updateActionFields);

actionForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const action = actionSelect.value;
  const dbase = document.querySelector("#dbase").value.trim();
  if (!dbase) {
    renderError("Enter a database name first.");
    return;
  }

  let body;
  const headers = {};
  if (["new", "add", "match"].includes(action)) {
    if (!audioFile.files.length) {
      renderError("Choose an audio file to continue.");
      return;
    }
    body = new FormData();
    body.append("dbase", dbase);
    body.append("file", audioFile.files[0]);
  } else {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(action === "remove"
      ? { dbase, filenames: [trackName.value.trim()] }
      : { dbase });
  }

  submitButton.disabled = true;
  submitButton.setAttribute("aria-busy", "true");
  resultContent.setAttribute("aria-busy", "true");
  buttonLabel.textContent = "Working…";
  try {
    const response = await fetch(`/api/${action}`, { method: "POST", headers, body });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `Request failed (${response.status}).`);
    renderSuccess(data);
    if (action === "new" || action === "add") audioFile.value = "";
    if (action === "remove") trackName.value = "";
  } catch (error) {
    renderError(error.message);
  } finally {
    submitButton.disabled = false;
    submitButton.removeAttribute("aria-busy");
    resultContent.setAttribute("aria-busy", "false");
    updateActionFields();
  }
});

updateActionFields();
checkHealth();
window.setInterval(checkHealth, 30000);
