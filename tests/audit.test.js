const test = require("node:test");
const assert = require("node:assert/strict");
const {parseAudit, selectAlerts, mountAudit} = require("../src/static/audit.js");
const fixture = require("./session.json");
const sample = JSON.stringify(fixture);

test("sign, exact zero track and breach filters combine in export order", () => {
  const rows = parseAudit(sample);
  assert.deepEqual(selectAlerts(rows, " stop ", "0", true).map(e => e.row), [2]);
  assert.deepEqual(selectAlerts(rows, "", "", true).map(e => e.row), [2, 3]);
  assert.equal(rows[1].ttc, "0.0 s");
  assert.equal(rows[2].ttc, "—");
  assert.equal(rows.length, 3);
});

test("reject invalid rows and oversized arrays before display", () => {
  for (const text of ["{", "{}", "[null]", JSON.stringify(Array(50001).fill(null))]) {
    assert.throws(() => parseAudit(text));
  }
  for (const patch of [{sign:" "}, {track_id:{}}, {ttc:"fast"}, {breached:"false"}]) {
    assert.throws(() => parseAudit(JSON.stringify([fixture[0], {...fixture[1], ...patch}])), /row 2/);
  }
});

// Exercise the actual controls with only the DOM operations used by the viewer.
function viewer() {
  const nodes = {};
  const element = () => ({
    children: [],
    append(child) { this.children.push(child); },
    replaceChildren(fragment) { this.children = fragment.children; }
  });
  mountAudit({
    getElementById: id => nodes[id] ??= element(),
    createDocumentFragment: element, createElement: element
  });
  nodes.open = (text, size = 100) => nodes.file.onchange({target:{files:[{text, size}]}});
  return nodes;
}

test("pagination resets after filtering and failures clear stale rows", async () => {
  const ui = viewer();
  await ui.open(() => JSON.stringify(Array(26).fill(fixture[0])));
  assert.equal(ui.rows.children.length, 25);
  ui.next.onclick();
  assert.equal(ui.rows.children.length, 1);
  assert.equal(ui.next.disabled, true);
  ui.sign.value = "missing";
  ui.filters.oninput();
  assert.match(ui.status.textContent, /No matches/);
  assert.equal(ui.previous.disabled, true);
  await ui.open(() => sample);
  assert.equal(ui.rows.children.length, 3);
  await ui.open(() => "{");
  assert.equal(ui.rows.children.length, 0);
  assert.equal(ui.filters.disabled, true);
  await ui.open(() => sample, 10000001);
  assert.match(ui.status.textContent, /10 MB/);
  await ui.open(() => "[]");
  assert.match(ui.status.textContent, /No alerts/);
});

test("late reads cannot replace a newer export", async () => {
  const ui = viewer();
  let finish;
  const pending = ui.open(() => new Promise(resolve => { finish = resolve; }));
  await ui.open(() => sample);
  finish("[]");
  await pending;
  assert.equal(ui.rows.children.length, 3);
});
