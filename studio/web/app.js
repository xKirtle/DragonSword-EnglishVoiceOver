// The studio shell: header with views and the work queue; each view is its own module.
import { html, render } from "./vendor/preact-htm.js";
import { S, init, useStore, setView } from "./store.js";
import { OverviewView } from "./overview.js";
import { LinesView } from "./lines.js";
import { NamesView } from "./names.js";
import { CastingView } from "./casting.js";

const VIEWS = [
  ["overview", "Overview", OverviewView, "What there is to voice: lines and speakers per part of the game"],
  ["lines", "Lines", LinesView, "Every line, by story or by character: listen, flag, make and pick takes"],
  ["casting", "Casting", CastingView, "Who voices whom: main cast, NPC voices, pool voices, not cast yet"],
  ["names", "Names", NamesView, "How names are pronounced"],
  ["queue", "Queue", QueueView, "Takes being made, and recent failures"],
];

function QueueView() {
  useStore();
  const active = Object.values(S.takes).filter(t => ["queued", "generating", "scoring"].includes(t.status));
  const failed = Object.values(S.takes).filter(t => t.status === "failed").slice(-30).reverse();
  return html`<div class="page">
    <h2>Working on</h2>
    ${active.length ? html`<ul class="plain">${active.map(t => html`<li><span class="tag">${t.status}</span> ${S.byV[t.v]?.sp}: ${t.text}</li>`)}</ul>`
      : html`<p class="muted">Nothing queued.</p>`}
    <h2>Recent failures</h2>
    ${failed.length ? html`<ul class="plain">${failed.map(t => html`<li><span class="tag bad">failed</span> ${S.byV[t.v]?.sp}: ${t.text}<div class="muted">${t.error}</div></li>`)}</ul>`
      : html`<p class="muted">None.</p>`}
  </div>`;
}

function Workers() {
  const q = S.queue, busy = q.queued + q.generating + q.scoring;
  const names = {indextts: "IndexTTS", cosyvoice: "CosyVoice", score: "Scorer"};
  return html`<span class="workers" title="Engine workers keep their model loaded; they start on first use and stop after 20 idle minutes">
    ${Object.entries(names).map(([k, n]) => html`<span class=${"w " + (S.workers[k] || "stopped")}>${n}</span>`)}
    ${busy ? html`<b>${busy} take${busy > 1 ? "s" : ""} in progress</b>` : ""}
  </span>`;
}

function App() {
  useStore();
  if (S.error) return html`<div class="empty bad">${S.error}</div>`;
  if (!S.ready) return html`<div class="empty">Loading the studio…</div>`;
  const View = (VIEWS.find(v => v[0] === S.view) || VIEWS[1])[2];
  return html`<div class="shell">
    <header class="top">
      <h1>VO studio</h1>
      <nav class="views">${VIEWS.map(([k, t, , about]) => html`<button class=${k === S.view ? "on" : ""} title=${about}
        onClick=${() => setView(k)}>${t}</button>`)}</nav>
      <${Workers} />
      <span class="save">${S.saveState}</span>
    </header>
    <${View} />
  </div>`;
}

window.addEventListener("hashchange", () => { const v = location.hash.slice(1); if (v && v !== S.view) setView(v); });
render(html`<${App} />`, document.getElementById("app"));
init();
