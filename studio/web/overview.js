// Overview: how much there is to voice, part by part, and who speaks it (tools/story.py files every line).
// Side content = episode, character and request quests, promotion exams, tutorials and townsfolk.
import { html, useMemo, useState } from "./vendor/preact-htm.js";
import { S, useStore, isHeard, roleOf, ROLE_ORDER, ROLE_SHORT, catTitle, openInLines } from "./store.js";

const SCOPES = [["side", "Side content"], ["main", "Main story"], ["all", "Everything"]];
const DIALOGUE = new Set(["main", "episode", "character", "exam", "request", "ambient", "tutorial"]);
const inScope = (scope, x) => scope === "all" ? DIALOGUE.has(x.c) || x.c === "cutscene" : scope === "main" ? x.c === "main" || x.c === "cutscene" : S.side.has(x.c);
const fmt = n => n.toLocaleString("en");

export function OverviewView() {
  useStore();
  const [scope, setScope] = useState(() => localStorage.getItem("studio.ovScope") || "side");
  const [roleF, setRoleF] = useState("");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState(["lines", -1]);
  const [showAll, setShowAll] = useState(false);

  const cats = useMemo(() => S.cats.map(([key, title, about]) => {
    const xs = S.lines.filter(x => x.c === key);
    const quests = new Set(), speakers = new Set();
    let voiced = 0, en = 0, heard = 0, cast = 0, npc = 0, chars = 0;
    for (const x of xs) {
      if (x.q && x.c !== "bank") quests.add(x.q);   // bank "quests" are clip kinds (Attack, Hit...)
      const r = roleOf(x.sp);
      if (r !== "narration") speakers.add(x.sp);
      if (!x.u) voiced++;
      if (x.es != null) { en++; if (isHeard(x)) heard++; }
      if (r === "cast") cast++; else if (r !== "narration") npc++;
      chars += x.en.length;
    }
    return {key, title, about, n: xs.length, quests: quests.size, speakers: speakers.size, voiced, en, heard, cast, npc, chars};
  }), [S.lines.length, S.heard.size]);

  const speakers = useMemo(() => {
    const by = {};
    for (const x of S.lines) {
      if (!inScope(scope, x)) continue;
      const s = by[x.sp] ||= {name: x.sp, role: roleOf(x.sp), lines: 0, side: 0, main: 0, unv: 0, chars: 0, quests: new Set(), cats: {}};
      s.lines++; s.chars += x.en.length; if (x.u) s.unv++;
      if (S.side.has(x.c)) s.side++; else if (x.c === "main" || x.c === "cutscene") s.main++;
      if (x.q) s.quests.add(x.c + x.q);
      s.cats[x.c] = (s.cats[x.c] || 0) + 1;
    }
    return Object.values(by).map(s => ({...s, quests: s.quests.size}));
  }, [S.lines.length, scope]);

  const tot = useMemo(() => {
    const t = {lines: 0, chars: 0, castLines: 0, npcLines: 0, narr: 0, byRole: {}, ownNeeded: 0, poolNeeded: 0, newLines: 0};
    for (const s of speakers) {
      t.lines += s.lines; t.chars += s.chars;
      (t.byRole[s.role] ||= {speakers: 0, lines: 0}); t.byRole[s.role].speakers++; t.byRole[s.role].lines += s.lines;
      if (s.role === "new") { t.newLines += s.lines; s.lines >= S.ownVoice ? t.ownNeeded++ : t.poolNeeded++; }
    }
    return t;
  }, [speakers]);
  const R = r => tot.byRole[r] || {speakers: 0, lines: 0};
  const voicesTotal = speakers.filter(s => s.role !== "narration").length;

  const cols = [["name", "Speaker"], ["role", "Role"], ["lines", "Lines"], ["main", "Main story"], ["side", "Side"],
    ["unv", "Never voiced"], ["quests", "Quests"], ["chars", "Characters"], ["plan", "Needs"]];
  const plan = s => s.role === "new" ? (s.lines >= S.ownVoice ? "own voice" : "pool voice") : s.role === "cast" ? "official VO?" : "";
  const qq = q.trim().toLowerCase();
  const rows = speakers.filter(s => (!roleF || s.role === roleF) && (!qq || s.name.toLowerCase().includes(qq)))
    .sort((a, b) => { const [k, d] = sort; const va = k === "plan" ? plan(a) : a[k], vb = k === "plan" ? plan(b) : b[k];
      return (typeof va === "string" ? va.localeCompare(vb) : va - vb) * d || b.lines - a.lines; });
  const sortBy = k => setSort(sort[0] === k ? [k, -sort[1]] : [k, k === "name" || k === "role" ? 1 : -1]);

  return html`<div class="page overview">
    <div class="ovhead">
      <h2>What there is to voice</h2>
      <span class="seg">${SCOPES.map(([k, t]) => html`<button class=${scope === k ? "on" : ""} onClick=${() => { setScope(k); localStorage.setItem("studio.ovScope", k); }}>${t}</button>`)}</span>
      <span class="muted small">${scope === "side" ? "Episode, character and request quests, promotion exams, tutorials and townsfolk."
        : scope === "main" ? "The main quest and its cutscenes." : "All dialogue and cutscenes (not voice banks or books)."}</span>
    </div>

    <div class="tiles">
      <div class="tile"><b>${fmt(tot.lines)}</b><span>lines</span><small>${fmt(tot.chars)} characters of English</small></div>
      <div class="tile"><b>${fmt(voicesTotal)}</b><span>speakers</span><small>distinct names that speak</small></div>
      <div class="tile"><b>${fmt(R("cast").lines)}</b><span>main-cast lines</span><small>${R("cast").speakers} characters · on hold for the official VO</small></div>
      <div class="tile"><b>${fmt(R("npc").speakers + R("pool").speakers)}</b><span>NPCs with a voice</span><small>${R("npc").speakers} own · ${R("pool").speakers} on a pool voice · ${fmt(R("npc").lines + R("pool").lines)} lines</small></div>
      <div class="tile accent"><b>${fmt(R("new").speakers)}</b><span>NPCs not cast yet</span><small>${fmt(tot.newLines)} lines · <b>${tot.ownNeeded}</b> with ${S.ownVoice}+ lines (own voice) · ${tot.poolNeeded} for pool voices</small></div>
    </div>

    <h3>By part of the game</h3>
    <table class="otable">
      <thead><tr><th>Part</th><th class="n">Quests</th><th class="n">Lines</th><th class="n">Voiced in Korean</th><th>English made</th>
        <th class="n">Speakers</th><th class="n">Main cast</th><th class="n">NPC lines</th><th class="n" title="Characters of English text; ElevenLabs API credits are about one per character">Characters</th></tr></thead>
      <tbody>${cats.filter(c => c.n).map(c => html`<tr class="clickable" onClick=${() => openInLines("story:" + c.key)} title=${c.about + " (open in Lines)"}>
        <td><b>${c.title}</b><div class="muted small">${c.about}</div></td>
        <td class="n">${c.quests || "–"}</td><td class="n">${fmt(c.n)}</td>
        <td class="n">${c.voiced === c.n ? "all" : c.voiced ? fmt(c.voiced) : "none"}</td>
        <td><span class="bar" title=${`${c.en} of ${c.n} have English (${c.heard} heard)`}><i style=${{width: (100 * c.en / c.n) + "%"}}></i></span>
          <small class="muted"> ${Math.round(100 * c.en / c.n)}%</small></td>
        <td class="n">${c.speakers || "–"}</td><td class="n">${c.cast ? fmt(c.cast) : "–"}</td><td class="n">${c.npc ? fmt(c.npc) : "–"}</td><td class="n">${fmt(c.chars)}</td>
      </tr>`)}</tbody>
    </table>

    <h3>Speakers <small class="muted">${SCOPES.find(s => s[0] === scope)[1].toLowerCase()}</small></h3>
    <div class="ovbar">
      <span class="chips">
        <button class=${!roleF ? "on" : ""} onClick=${() => setRoleF("")}>All ${speakers.length}</button>
        ${ROLE_ORDER.filter(r => tot.byRole[r]).map(r => html`<button class=${roleF === r ? "on" : ""} onClick=${() => setRoleF(r)}>
          <span class=${"dot r-" + r}></span>${S.roleTitles[r]} ${tot.byRole[r].speakers}</button>`)}
      </span>
      <input type="search" placeholder="Find a speaker" value=${q} onInput=${e => setQ(e.target.value)} />
    </div>
    <table class="otable speakers">
      <thead><tr>${cols.map(([k, t]) => html`<th class=${(["name", "role", "plan"].includes(k) ? "" : "n ") + "sortable"} onClick=${() => sortBy(k)}>${t}${sort[0] === k ? (sort[1] > 0 ? " ▲" : " ▼") : ""}</th>`)}</tr></thead>
      <tbody>${rows.slice(0, showAll ? rows.length : 150).map(s => html`<tr class="clickable" onClick=${() => openInLines("cast:" + s.name)} title="Open their lines">
        <td><span class=${"dot r-" + s.role}></span><b>${s.name}</b></td><td class="small">${ROLE_SHORT[s.role]}</td>
        <td class="n">${fmt(s.lines)}</td><td class="n">${s.main || "–"}</td><td class="n">${s.side || "–"}</td><td class="n">${s.unv || "–"}</td>
        <td class="n">${s.quests || "–"}</td><td class="n">${fmt(s.chars)}</td><td class="small">${plan(s)}</td>
      </tr>`)}</tbody>
    </table>
    ${rows.length > 150 && !showAll ? html`<p><button onClick=${() => setShowAll(true)}>Show all ${rows.length}</button></p>` : ""}
    <p class="muted small">A name is one speaker: generic names ("A Royal Guard") count once however many guards say them.
      “Not cast yet” with ${S.ownVoice}+ lines would get a designed voice of their own, fewer share a pool voice (the NPC rule).
      Main-cast lines in side content were never voiced in Korean either; what to do with them waits for the official English VO.</p>
  </div>`;
}
