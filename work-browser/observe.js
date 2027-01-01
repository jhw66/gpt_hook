// Read rendered messages only while the user has an open sync page.
let previous = "";
let session = "";
let thread = "";
let known = new Map();
let busy = false;
async function observe() {
  const id = location.pathname.match(/\/c\/([a-f0-9-]{36})(?:\/|$)/i)?.[1];
  if (!id || busy) return;
  busy = true;
  try {
    const active = await chrome.runtime.sendMessage({kind:"ready"});
    if (!active) return;
    const nodes = [...document.querySelectorAll("main [data-message-author-role][data-message-id]")];
    if (!nodes.length) return;
    const changed = id !== thread || session !== active;
    const generating = Boolean(document.querySelector('[data-testid="stop-button"],[data-testid="stop-generating-button"]'));
    if (changed) {
      known.clear();
      previous = "";
      thread = id;
      session = active;
    }
    const now = Date.now()/1000;
    let current;
    const rows = [];
    for (const node of nodes) {
      if (!node.getClientRects().length) continue;
      const role = node.dataset.messageAuthorRole;
      if (role === "user") {
        const key = node.dataset.messageId;
        if (!/^[a-f0-9-]{36}$/i.test(key)) { current = null; continue; }
        current = {id:key, q:node.innerText.trim(), a: ""};
        rows.push(current);
      } else if (role === "assistant" && current) {
        const parts = [...node.querySelectorAll(".markdown")];
        current.a += (parts.length ? parts.map(p=>p.innerText).join("\n") : node.innerText).trim();
      }
    }
    for (const [index,row] of rows.entries()) {
      const old = known.get(row.id);
      row.start = old ? old.start : (index===rows.length-1 && !row.a && (!changed || generating) ? now : null);
      row.end = row.start && row.a ? (old?.a === row.a ? old.end : now) : null;
      known.set(row.id,row);
    }
    const signature = JSON.stringify(rows);
    if (rows.length && signature !== previous) {
      const ok = await chrome.runtime.sendMessage({kind:"snapshot",thread:id,rows});
      if (ok) previous = signature;
    }
  } catch { session = ""; } finally { busy = false; }
}
setInterval(observe,1500);
