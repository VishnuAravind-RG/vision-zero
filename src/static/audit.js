"use strict";

// Read the dashboard's exported array as data. Never infer validity from a label.
function parseAudit(text) {
  let entries;
  try {
    entries = JSON.parse(text);
  } catch {
    throw new Error("Invalid JSON. Choose an Export audit file.");
  }
  if (!Array.isArray(entries) || entries.length > 50000) {
    throw new Error("Expected a dashboard array of up to 50,000 alerts.");
  }
  return entries.map((entry, index) => {
    const validText = value => typeof value === "string" && value.trim().length > 0;
    if (!entry || !validText(entry.sign) || !validText(entry.ts) ||
        (entry.track_id != null && !Number.isSafeInteger(entry.track_id) &&
         !validText(entry.track_id)) ||
        (entry.breached != null && typeof entry.breached !== "boolean") ||
        (entry.ttc != null && !Number.isFinite(entry.ttc))) {
      throw new Error("Invalid dashboard alert at row " + (index + 1));
    }
    return {
      row: index + 1,
      time: entry.ts,
      sign: entry.sign,
      track: String(entry.track_id ?? "—"),
      ttc: entry.ttc == null ? "—" : entry.ttc.toFixed(1) + " s",
      breach: entry.breached === true ? "Yes" : entry.breached === false ? "No" : "—"
    };
  });
}

function selectAlerts(entries, query, track, breaches) {
  const term = query.trim().toLowerCase();
  const id = track.trim();
  return entries.filter(e => (!breaches || e.breach === "Yes") &&
    (!id || e.track === id) && e.sign.toLowerCase().includes(term));
}

function mountAudit(doc) {
  const get = id => doc.getElementById(id);
  let entries = [], matches = [], offset = 0, generation = 0;
  const size = 25;

  function render() {
    const fragment = doc.createDocumentFragment();
    for (const alert of matches.slice(offset, offset + size)) {
      const row = doc.createElement("tr");
      for (const value of [alert.row, alert.time, alert.sign, alert.track, alert.ttc, alert.breach]) {
        const cell = doc.createElement("td");
        cell.textContent = value;
        row.append(cell);
      }
      fragment.append(row);
    }
    get("rows").replaceChildren(fragment);
    get("previous").disabled = offset === 0;
    get("next").disabled = offset + size >= matches.length;
    get("status").textContent = !entries.length ? "No alerts in this session." :
      !matches.length ? "No matches. Clear the filters to see all alerts." :
      "Showing " + (offset + 1) + "–" + Math.min(offset + size, matches.length) +
      " of " + matches.length + " matches (" + entries.length + " total)";
  }

  function filter() {
    offset = 0;
    matches = selectAlerts(entries, get("sign").value, get("track").value, get("breach").checked);
    render();
  }

  get("filters").oninput = filter;
  get("previous").onclick = () => { offset -= size; render(); };
  get("next").onclick = () => { offset += size; render(); };
  get("file").onchange = async event => {
    const file = event.target.files[0];
    if (!file) return;
    const current = ++generation;
    event.target.value = "";
    entries = [];
    get("filters").disabled = true;
    get("sign").value = get("track").value = "";
    get("breach").checked = false;
    filter();
    get("status").textContent = "Reading alerts…";
    try {
      if (file.size > 10000000) throw new Error("Choose a JSON file up to 10 MB.");
      const text = await file.text();
      if (current !== generation) return;
      entries = parseAudit(text);
      get("filters").disabled = !entries.length;
      filter();
    } catch (error) {
      if (current === generation) get("status").textContent = error.message || "Cannot read file.";
    }
  };
}

if (typeof module !== "undefined") module.exports = {parseAudit, selectAlerts, mountAudit};
else mountAudit(document);
