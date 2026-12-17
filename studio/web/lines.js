// Lines view: every line in the game, by story (category > group > quest) or by character (role > speaker).
// Pick a node on the left, listen and flag in the list, make / compare / use takes for the selected line.
import { html, useEffect, useMemo, useRef, useState } from "./vendor/preact-htm.js";
import { S, useStore, changed, markHeard, isHeard, toggleTag, setNote, toggleRevisit, hasFlag, markSeen, takesOf,
         waitingTakes, pendingTakes, generate, useTake, hideTake, play, player, isPlaying, audioUrl, takeUrl, sec,
         questKey, roleOf, ROLE_ORDER, ROLE_SHORT, catTitle, isSide, setView } from "./store.js";

const HINT_INFO = {"check": "unclear in the Korean (often a skill name): the English is a guess, confirm it by ear", "silent": "wordless line, silent for now", "new": "new line (no Korean original)",
  "kept Korean": "keeps the Korean audio", "regenerated": "regenerated after your flag: listen again", "crowd": "crowd mix",
  "pinned": "a take you picked", "words differ": "Whisper heard different words", "long": "English much longer than Korean",
  "short": "English much shorter than Korean", "very long": "over 20 s"};
const INFO_HINTS = new Set(["silent", "new", "kept Korean", "crowd", "pinned", "regenerated", "grunt", "spoken", "cutscene", "effort"]);
const KINDS = [["", "Grunts and callouts"], ["grunt", "Grunts only"], ["spoken", "Callouts only"]];
const FILTERS = [   // [key, title, test]
  ["all", "All lines", () => true],
  ["english", "Has English", x => x.es != null],
  ["noenglish", "No English yet", x => x.es == null && !x.u],
  ["unheard", "Not heard yet", x => x.es != null && !isHeard(x)],
  ["hints", "Auto hints", x => x.h.some(h => !INFO_HINTS.has(h))],
  ["mine", "My flags", x => hasFlag(x.v)],
  ["takes", "Takes to review", x => waitingTakes(x.v).length || pendingTakes(x.v).length],
  ["revisit", "Revisit later", x => S.revisit.has(x.v)],
  ["check", "Unclear words", x => x.h.includes("check")],
  ["unvoiced", "Never voiced in the game", x => !!x.u],
  ["official", "Main cast, never voiced", x => !!x.u && roleOf(x.sp) === "cast"],
];
const WHO = [["", "Anyone"], ["cast", "Main cast"], ["npcs", "NPCs (any)"], ["new", "Not cast yet"], ["narration", "Narration"]];
const whoPass = (w, x) => !w || (w === "npcs" ? ["npc", "pool", "new", "crowd"].includes(roleOf(x.sp)) : roleOf(x.sp) === w);
const EMOS = ["happy", "angry", "sad", "afraid", "disgusted", "melancholic", "surprised", "calm"];
const norm = s => String(s || "").replace(/\s+/g, " ").replace(/[…⋯]+/g, "...").trim();
const pct = w => Math.min(100, Math.round((w || 0) * 100));
// what "Play on" plays for each line: the take in use, or the first take with a label (an A/B test of two engines)
const SOURCES = [["", "take in use"], ["CV3 batch", "CV3 batch"], ["ElevenLabs v4", "ElevenLabs v4"]];
const labelled = (v, label) => takesOf(v).filter(t => t.label === label && t.status === "ready" && !t.hidden).at(-1);
const PAGE = 500;

// ---- nodes: "story:<cat>[/<group>[/<quest>]]" or "cast:<speaker>" or "cast:@<role>"
function nodeTest(node) {
  const [mode, rest] = [node.slice(0, node.indexOf(":")), node.slice(node.indexOf(":") + 1)];
  if (mode === "cast") return rest.startsWith("@") ? x => roleOf(x.sp) === rest.slice(1) : x => x.sp === rest;
  const [c, g, q] = rest.split("/");
  return x => x.c === c && (g === undefined || x.g === g) && (q === undefined || questKey(x) === q);
}
function nodeTitle(node) {
  if (node.startsWith("cast:@")) return S.roleTitles[node.slice(6)] || node.slice(6);
  if (node.startsWith("cast:")) return node.slice(5);
  const [c, g, q] = node.slice(6).split("/");
  const x = S.lines.find(nodeTest(node));
  return q !== undefined ? (x?.qt || q) : g !== undefined ? (x?.gt || g) : catTitle(c);
}
const roleChip = sp => { const r = roleOf(sp); return html`<span class=${"role r-" + r} title=${S.roleTitles[r]}>${ROLE_SHORT[r]}</span>`; };

function stats(xs) {
  let n = 0, en = 0, heard = 0, flag = 0, wait = 0, unv = 0;
  for (const x of xs) {
    n++; if (x.u) unv++;
    if (x.es != null) { en++; if (isHeard(x)) heard++; }
    if (hasFlag(x.v)) flag++;
    if (waitingTakes(x.v).length) wait++;
  }
  return {n, en, heard, flag, wait, unv};
}

export function LinesView() {
  useStore();
  const [node, setNodeRaw] = useState(() => S.navNode || localStorage.getItem("studio.node") || "story:main/c1");
  const [mode, setMode] = useState(() => (S.navNode || localStorage.getItem("studio.node") || "story").startsWith("cast:") ? "cast" : "story");
  const [filter, setFilter] = useState(() => localStorage.getItem("studio.filter") || "all");
  const [who, setWho] = useState("");
  const [spk, setSpk] = useState("");   // one speaker of the story node (the cast strip)
  const [kind, setKind] = useState("");
  const [q, setQ] = useState("");
  const [everywhere, setEverywhere] = useState(false);
  const [limit, setLimit] = useState(PAGE);
  const [selV, setSelV] = useState(() => localStorage.getItem("studio.line"));
  const chain = useRef(false);
  const [src, setSrc] = useState(() => localStorage.getItem("studio.playSrc") || "");
  const [, setChaining] = useState(false);
  const setChain = on => { chain.current = on; setChaining(on); };
  const [navW, setNavW] = useState(() => +localStorage.getItem("studio.navW") || 320);
  const [navOpen, setNavOpen] = useState(() => localStorage.getItem("studio.navOpen") !== "0");
  const toggleNav = () => { localStorage.setItem("studio.navOpen", navOpen ? "0" : "1"); setNavOpen(!navOpen); };
  const setNode = n => { setNodeRaw(n); localStorage.setItem("studio.node", n); setLimit(PAGE); setEverywhere(false); setSpk(""); };
  useEffect(() => { if (S.navNode) { setNode(S.navNode); setMode(S.navNode.startsWith("cast:") ? "cast" : "story"); S.navNode = null; } });
  const drag = e => {
    e.preventDefault();
    const x0 = e.clientX, w0 = navW; let w = w0;
    const move = ev => { w = Math.max(200, Math.min(560, w0 + ev.clientX - x0)); setNavW(w); };
    const up = () => { window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up);
      localStorage.setItem("studio.navW", String(w)); };
    window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
  };

  const inNode = useMemo(() => nodeTest(node), [node]);
  const ftest = (FILTERS.find(f => f[0] === filter) || FILTERS[0])[2];
  const qq = q.trim().toLowerCase();
  const pass = x => {
    if (!ftest(x) || !whoPass(who, x)) return false;
    if (spk && x.sp !== spk) return false;
    if (kind && x.k && x.k !== kind) return false;
    if (qq && !(x.en + " " + (x.heard || "") + " " + x.t + " " + x.ko + " " + x.sp + " " + x.as + " " + x.v + " " + (x.qt || "")).toLowerCase().includes(qq)) return false;
    return true;
  };
  const all = S.lines.filter(x => (everywhere || inNode(x)) && pass(x));
  const shown = all.slice(0, limit);
  const idx = Math.max(0, shown.findIndex(x => x.v === selV));
  const sel = shown[idx];

  const select = (v, scroll = true) => {
    setSelV(v); localStorage.setItem("studio.line", v);
    if (scroll) requestAnimationFrame(() => document.querySelector(`.row[data-v="${CSS.escape(v)}"]`)?.scrollIntoView({block: "nearest"}));
  };
  const playLine = (x, kind) => {
    const alt = kind === "en" && chain.current && src ? labelled(x.v, src) : null;
    if (!alt && (kind === "en" ? x.es : x.ks) == null) { if (chain.current) playNext(x); return; }
    select(x.v, chain.current);
    if (alt) { play("take:" + alt.id, takeUrl(alt.id), () => chain.current && playNext(x)); markSeen(alt.id); }
    else play(kind + ":" + x.v, audioUrl(kind, x.v), () => chain.current && playNext(x));
    if (kind === "en") markHeard(x);
  };
  const playNext = x => {
    const i = shown.findIndex(y => y.v === x.v);
    if (i + 1 < shown.length) setTimeout(() => chain.current && playLine(shown[i + 1], "en"), 350); else setChain(false);
  };
  const playOn = () => { if (chain.current) { setChain(false); player.pause(); return; }
    if (sel) { setChain(true); playLine(sel, "en"); } };

  useEffect(() => {
    if (selV) requestAnimationFrame(() => document.querySelector(`.row[data-v="${CSS.escape(selV)}"]`)?.scrollIntoView({block: "center"}));
  }, [node]);

  useEffect(() => {
    const onKey = e => {
      const t = e.target;
      if (t.tagName === "TEXTAREA" || t.tagName === "INPUT" || t.tagName === "SELECT") { if (e.key === "Escape") t.blur(); return; }
      if (!sel) return;
      const k = e.key;
      if (k === "ArrowDown" || k === "ArrowUp") {
        e.preventDefault(); const j = idx + (k === "ArrowDown" ? 1 : -1);
        if (shown[j]) select(shown[j].v);
      } else if (k === " ") { e.preventDefault(); setChain(false); playLine(sel, "en"); }
      else if (k === "k" || k === "K") { setChain(false); playLine(sel, "ko"); }
      else if (k === "Enter") { e.preventDefault(); playOn(); }
      else if (k >= "1" && k <= "6") { toggleTag(sel.v, S.issues[+k - 1]); }
      else if (k === "r" || k === "R") { toggleRevisit(sel.v); }
      else if (k === "g" || k === "G") { e.preventDefault(); document.getElementById("gen-text")?.focus(); }
      else if (k === "/") { e.preventDefault(); document.getElementById("line-search")?.focus(); }
      else if (k === "t" || k === "T") {
        const w = waitingTakes(sel.v)[0] || takesOf(sel.v).find(x => x.status === "ready" && !x.hidden);
        if (w) { play("take:" + w.id, takeUrl(w.id)); markSeen(w.id); }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const nodeLines = S.lines.filter(inNode);
  const st = stats(nodeLines);
  const isBankNode = node.startsWith("story:bank");
  const title = nodeTitle(node);

  return html`<div class="lines" style=${{"--nav-w": navOpen ? navW + "px" : "0px"}}>
    ${navOpen ? html`<${Nav} mode=${mode} setMode=${setMode} node=${node} onPick=${setNode} />` : html`<div></div>`}
    <div class="resizer" onMouseDown=${navOpen ? drag : null} onDblClick=${toggleNav} onClick=${navOpen ? null : toggleNav}
      title=${navOpen ? "Drag to resize, double-click to hide" : "Show the navigator"}></div>
    <section class="main">
      <div class="crumbs">
        <button class="icon" title=${navOpen ? "Hide the navigator" : "Show the navigator"} onClick=${toggleNav}>${navOpen ? "◀" : "▶"}</button>
        <${Crumbs} node=${node} onPick=${setNode} />
        <span class="nodestat">${st.n} lines · ${st.en ? `${st.heard}/${st.en} English heard` : "no English yet"}${st.unv ? ` · ${st.unv} never voiced in the game` : ""}${st.flag ? ` · ${st.flag} flagged` : ""}</span>
      </div>
      ${node.startsWith("story:") && !isBankNode ? html`<${CastStrip} xs=${nodeLines} spk=${spk} onPick=${setSpk}
        onOpen=${sp => { setMode("cast"); setNode("cast:" + sp); }} />` : ""}
      <div class="bar">
        <input id="line-search" type="search" placeholder="Search text, speaker, quest  ( / )" value=${q} onInput=${e => setQ(e.target.value)} />
        <span class="seg" title="Where the search and filters look">
          <button class=${everywhere ? "" : "on"} onClick=${() => setEverywhere(false)}>In ${title.length > 22 ? title.slice(0, 21) + "…" : title}</button>
          <button class=${everywhere ? "on" : ""} onClick=${() => setEverywhere(true)}>Everywhere</button></span>
        <select value=${filter} onChange=${e => { setFilter(e.target.value); localStorage.setItem("studio.filter", e.target.value); setLimit(PAGE); }}>
          ${FILTERS.map(([k, t]) => html`<option value=${k}>${t}</option>`)}</select>
        <select value=${who} onChange=${e => setWho(e.target.value)} title="Who speaks">${WHO.map(([k, t]) => html`<option value=${k}>${t}</option>`)}</select>
        ${isBankNode ? html`<select value=${kind} onChange=${e => setKind(e.target.value)}>${KINDS.map(([k, t]) => html`<option value=${k}>${t}</option>`)}</select>` : ""}
        <span class="spacer"></span>
        <span class="playon" title="Play the lines one after another from the selected line (Enter); a line with no take of the chosen kind plays the take in use">
          <button class=${chain.current ? "playing" : ""} disabled=${!sel} onClick=${playOn}>${chain.current ? "■ Stop" : "▶ Play on"}</button>
          <select value=${src} onChange=${e => { setSrc(e.target.value); localStorage.setItem("studio.playSrc", e.target.value); }}>
            ${SOURCES.map(([k, t]) => html`<option value=${k}>${t}</option>`)}</select></span>
        <span class="keys" title=${"↑ ↓  move between lines\nSpace  play the English take in use\nK  play the Korean original\nEnter  play on from here, again to stop\nT  play the newest take\nG  write a new take\n1–6  flag an issue\nR  revisit later\n/  search\nCtrl+Enter  generate (in the text box)"}>⌨ Keys</span>
      </div>
      <div class="list">
        ${shown.length ? shown.map((x, i) => {
          const p = shown[i - 1];
          const newQuest = !p || p.c !== x.c || p.g !== x.g || questKey(p) !== questKey(x);
          const newScene = !newQuest && (x.d !== p.d);
          return html`
            ${newQuest ? html`<div class="qhead"><span>${x.qt || x.gt}</span><small>${everywhere || node.startsWith("cast:") ? catTitle(x.c) + (x.gt && x.gt !== x.qt ? " › " + x.gt : "") : x.gt !== x.qt ? x.gt : ""}</small></div>` : ""}
            ${newScene ? html`<div class="scenesep"></div>` : ""}
            <${Row} x=${x} sel=${sel && x.v === sel.v} showRole=${!node.startsWith("cast:")} onSelect=${() => select(x.v, false)} onPlay=${k => { setChain(false); playLine(x, k); }} />`;
        }) : html`<div class="empty">No lines match${filter !== "all" || who || q || spk ? html` <button class="link" onClick=${() => { setFilter("all"); setWho(""); setQ(""); setSpk(""); }}>clear filters</button>` : ""}.</div>`}
        ${all.length > shown.length ? html`<div class="more"><button onClick=${() => setLimit(limit + PAGE)}>Show ${Math.min(PAGE, all.length - shown.length)} more</button>
          <span class="muted">${shown.length} of ${all.length}</span></div>` : ""}
      </div>
    </section>
    ${sel ? html`<${Detail} key=${sel.v} x=${sel} onPlay=${k => { setChain(false); playLine(sel, k); }} onSpeaker=${sp => { setMode("cast"); setNode("cast:" + sp); }} />`
      : html`<div class="detail empty">Pick a line.</div>`}
  </div>`;
}

// who speaks in the selected chapter, series or quest (every quest under it combined): a chip per speaker, most lines
// first, with how many of their lines the game never voiced. Click: only their lines here; double-click: all their lines.
const STRIP_MAX = 30;
function CastStrip({xs, spk, onPick, onOpen}) {
  const [all, setAll] = useState(false);
  const by = useMemo(() => {
    const m = new Map();
    for (const x of xs) { const s = m.get(x.sp) || {sp: x.sp, n: 0, u: 0}; s.n++; if (x.u) s.u++; m.set(x.sp, s); }
    return [...m.values()].sort((a, b) => (a.sp === "Narration") - (b.sp === "Narration") || b.n - a.n || a.sp.localeCompare(b.sp));
  }, [xs]);
  if (!by.length) return "";
  const shown = all ? by : by.slice(0, STRIP_MAX);
  return html`<div class="caststrip">
    <span class="muted small">${by.length} speaker${by.length > 1 ? "s" : ""}</span>
    ${spk ? html`<button class="chip on" onClick=${() => onPick("")} title="Show everyone's lines again">${spk} ✕</button>` : ""}
    ${shown.filter(s => s.sp !== spk).map(s => html`<button class="chip" onClick=${() => onPick(s.sp)} onDblClick=${() => onOpen(s.sp)}
        title=${`${s.sp}: ${s.n} lines here${s.u ? `, ${s.u} never voiced in the game` : ", all voiced in the game"}\nClick: only their lines here · double-click: all their lines`}>
      ${roleChip(s.sp)} ${s.sp} <small>${s.n}${s.u && s.u < s.n ? ` · ${s.u} unvoiced` : s.u ? " unvoiced" : ""}</small></button>`)}
    ${by.length > STRIP_MAX ? html`<button class="link small" onClick=${() => setAll(!all)}>${all ? "fewer" : `all ${by.length}`}</button>` : ""}
  </div>`;
}

function Crumbs({node, onPick}) {
  if (node.startsWith("cast:")) {
    const sp = node.slice(5);
    if (sp.startsWith("@")) return html`<span class="crumb"><b>Characters</b> › ${nodeTitle(node)}</span>`;
    return html`<span class="crumb"><b>Characters</b> › <a onClick=${() => onPick("cast:@" + roleOf(sp))}>${S.roleTitles[roleOf(sp)]}</a> › <b>${sp}</b></span>`;
  }
  const parts = node.slice(6).split("/");
  const steps = parts.map((_, i) => "story:" + parts.slice(0, i + 1).join("/"));
  return html`<span class="crumb">${steps.map((s, i) => html`${i ? " › " : ""}${i === steps.length - 1 ? html`<b>${nodeTitle(s)}</b>` : html`<a onClick=${() => onPick(s)}>${nodeTitle(s)}</a>`}`)}</span>`;
}

// ---- the navigator: Story tree or Characters list
function useOpen() {
  const [open, setOpen] = useState(() => new Set(JSON.parse(localStorage.getItem("studio.open") || '["main"]')));
  const toggle = k => { const o = new Set(open); o.has(k) ? o.delete(k) : o.add(k); setOpen(o); localStorage.setItem("studio.open", JSON.stringify([...o])); };
  return [open, toggle];
}

function Nav({mode, setMode, node, onPick}) {
  const [f, setF] = useState("");
  return html`<nav class="nav">
    <div class="navtop">
      <span class="seg wide">
        <button class=${mode === "story" ? "on" : ""} onClick=${() => setMode("story")}>Story</button>
        <button class=${mode === "cast" ? "on" : ""} onClick=${() => setMode("cast")}>Characters</button></span>
      <input type="search" placeholder=${mode === "story" ? "Find a quest" : "Find a character"} value=${f} onInput=${e => setF(e.target.value)} />
    </div>
    <div class="tree">${mode === "story" ? html`<${StoryTree} node=${node} onPick=${onPick} f=${f.trim().toLowerCase()} />`
      : html`<${CastTree} node=${node} onPick=${onPick} f=${f.trim().toLowerCase()} />`}</div>
  </nav>`;
}

function Meter({s}) {   // English heard / English made / lines: one bar, one hue
  const w = s.n ? 100 * s.en / s.n : 0, h = s.n ? 100 * s.heard / s.n : 0;
  return html`<span class="meter" title=${`${s.n} lines · ${s.en} with English · ${s.heard} heard${s.unv ? ` · ${s.unv} never voiced in the game` : ""}`}>
    <i class="made" style=${{width: w + "%"}}></i><i class="heard" style=${{width: h + "%"}}></i></span>`;
}
function Badges({s}) {
  return html`${s.wait ? html`<span class="tag newtake" title="lines with takes you have not played">${s.wait}</span>` : ""}${s.flag ? html`<span class="tag mine" title="flagged lines">${s.flag}</span>` : ""}`;
}

function StoryTree({node, onPick, f}) {
  const [open, toggle] = useOpen();
  // category > group > quest, in the store's play order
  const tree = useMemo(() => {
    const cats = [];
    let c = null, g = null, q = null;
    for (const x of S.lines) {
      if (!c || c.key !== x.c) { c = {key: x.c, title: catTitle(x.c), groups: [], xs: []}; cats.push(c); g = null; }
      if (!g || g.key !== x.g) { g = {key: x.g, title: x.gt || x.g, quests: [], xs: []}; c.groups.push(g); q = null; }
      const qk = questKey(x);
      if (!q || q.key !== qk) { q = {key: qk, title: x.qt || qk, xs: []}; g.quests.push(q); }
      c.xs.push(x); g.xs.push(x); q.xs.push(x);
    }
    return cats;
  }, [S.lines.length]);
  const hit = t => !f || String(t).toLowerCase().includes(f);
  const flat = g => g.quests.length === 1 && (g.quests[0].title === g.title || !g.quests[0].key);
  return html`${tree.map(c => {
    const ck = "story:" + c.key, cOpen = open.has(c.key) || !!f;
    const groups = c.groups.map(g => ({g, qs: g.quests.filter(q => hit(q.title) || hit(g.title) || hit(c.title))}))
      .filter(({g, qs}) => qs.length || hit(g.title));
    if (f && !groups.length) return "";
    const cs = stats(c.xs);
    return html`<div class="tcat">
      <a class=${"tn lvl0" + (node === ck ? " cur" : "")} onClick=${() => { onPick(ck); if (!open.has(c.key)) toggle(c.key); }}>
        <span class="tw" onClick=${e => { e.stopPropagation(); toggle(c.key); }}>${cOpen ? "▾" : "▸"}</span>
        <span class="name">${c.title}</span><${Badges} s=${cs} /><small>${cs.n}</small></a>
      ${cOpen ? groups.map(({g, qs}) => {
        const gk = ck + "/" + g.key, ok = c.key + "/" + g.key, gOpen = open.has(ok) || !!f;
        const gs = stats(g.xs);
        if (c.groups.length === 1 && !flat(g)) {   // a category with one group: its quests straight under it
          return qs.map(q => html`<${QuestNode} q=${q} k=${gk + "/" + q.key} node=${node} onPick=${onPick} lvl="1" />`);
        }
        return html`<a class=${"tn lvl1" + (node === gk ? " cur" : "")} onClick=${() => { onPick(gk); if (!open.has(ok) && !flat(g)) toggle(ok); }}>
            <span class="tw" onClick=${e => { e.stopPropagation(); toggle(ok); }}>${flat(g) ? "" : gOpen ? "▾" : "▸"}</span>
            <span class="name">${g.title}</span><${Badges} s=${gs} /><${Meter} s=${gs} /><small>${gs.n}</small></a>
          ${gOpen && !flat(g) ? qs.map(q => html`<${QuestNode} q=${q} k=${gk + "/" + q.key} node=${node} onPick=${onPick} lvl="2" />`) : ""}`;
      }) : ""}
    </div>`;
  })}`;
}

function QuestNode({q, k, node, onPick, lvl}) {
  const s = stats(q.xs);
  return html`<a class=${"tn lvl" + lvl + (node === k ? " cur" : "") + (s.en && s.heard === s.en ? " done" : "")} onClick=${() => onPick(k)} title=${q.title}>
    <span class="tw"></span><span class="name">${q.title}</span><${Badges} s=${s} /><${Meter} s=${s} /><small>${s.n}</small></a>`;
}

function CastTree({node, onPick, f}) {
  const [open, toggle] = useOpen();
  const groups = useMemo(() => {
    const by = {};
    for (const x of S.lines) {
      const r = roleOf(x.sp);
      ((by[r] ||= {})[x.sp] ||= []).push(x);
    }
    return ROLE_ORDER.filter(r => by[r]).map(r => ({role: r, speakers: Object.entries(by[r])
      .sort((a, b) => r === "cast" ? 0 : b[1].length - a[1].length)}));
  }, [S.lines.length]);
  return html`${groups.map(({role, speakers}) => {
    const ok = "@" + role, isOpen = open.has(ok) || !!f;
    const sp = speakers.filter(([n]) => !f || n.toLowerCase().includes(f));
    if (f && !sp.length) return "";
    return html`<div class="tcat">
      <a class=${"tn lvl0" + (node === "cast:" + ok ? " cur" : "")} onClick=${() => { onPick("cast:" + ok); if (!open.has(ok)) toggle(ok); }}>
        <span class="tw" onClick=${e => { e.stopPropagation(); toggle(ok); }}>${isOpen ? "▾" : "▸"}</span>
        <span class=${"dot r-" + role}></span><span class="name">${S.roleTitles[role]}</span><small>${sp.length}</small></a>
      ${isOpen ? sp.slice(0, f ? 400 : 250).map(([n, xs]) => {
        const s = stats(xs), k = "cast:" + n;
        return html`<a class=${"tn lvl1" + (node === k ? " cur" : "")} onClick=${() => onPick(k)}>
          <span class="tw"></span><span class="name">${n}</span><${Badges} s=${s} /><${Meter} s=${s} /><small>${s.n}</small></a>`;
      }) : ""}
      ${isOpen && sp.length > (f ? 400 : 250) ? html`<div class="tn lvl1 muted small">${sp.length - (f ? 400 : 250)} more: type a name above</div>` : ""}
    </div>`;
  })}`;
}

function Row({x, sel, showRole, onSelect, onPlay}) {
  const n = S.notes[x.v] || {}, tags = n.tags || [];
  const w = waitingTakes(x.v).length, p = pendingTakes(x.v).length;
  return html`<div data-v=${x.v} title=${x.u ? "Never voiced in the game" : null} class=${"row" + (sel ? " sel" : "") + (isHeard(x) ? " heard" : "") + (hasFlag(x.v) ? " flagged" : "") + (x.u ? " unv" : "")} onClick=${onSelect}>
    <div class="play">
      <button disabled=${x.es == null} class=${isPlaying("en:" + x.v) ? "playing" : ""} title="English take in use (Space)" onClick=${e => { e.stopPropagation(); onPlay("en"); }}>EN</button>
      <button disabled=${x.ks == null} class=${isPlaying("ko:" + x.v) ? "playing" : ""} title="Korean original (K)" onClick=${e => { e.stopPropagation(); onPlay("ko"); }}>KO</button>
    </div>
    <div class="who"><span class=${"dot r-" + roleOf(x.sp)}></span>${x.sp}${x.as ? html`<small>as ${x.as}</small>` : ""}${showRole && roleOf(x.sp) !== "cast" ? html`<small>${ROLE_SHORT[roleOf(x.sp)]}</small>` : ""}</div>
    <div class="txt">${x.k ? html`<span class="tag info">${x.k === "grunt" ? "grunt" : "callout"} · ${x.d}</span> ` : ""}${x.en}
      ${x.h.filter(h => !INFO_HINTS.has(h) || h === "regenerated").map(h => html`<span class=${"tag " + (h === "regenerated" ? "fixed" : "")} title=${HINT_INFO[h] || h}>${h}</span>`)}
      ${tags.map(t => html`<span class="tag mine">${t}</span>`)}
      ${n.note ? html`<span class="tag mine" title=${n.note}>note</span>` : ""}
      ${S.revisit.has(x.v) ? html`<span class="tag later">revisit</span>` : ""}
      ${w ? html`<span class="tag newtake" title="takes you have not played yet">${w} new take${w > 1 ? "s" : ""}</span>` : ""}
      ${p ? html`<span class="tag busy">${p} generating</span>` : ""}
    </div>
  </div>`;
}

function Voicing({x}) {   // how this line gets (or would get) an English voice
  const r = roleOf(x.sp);
  const count = useMemo(() => S.lines.filter(y => y.sp === x.sp).length, [x.sp]);
  const p = S.profiles[x.sp];
  const prof = p ? html`<div class="profile"><b>${x.sp}</b> <span class="muted small">profile · ${p.gender} · ${p.age} · ${p.confidence} confidence</span>
    <div>${p.who}</div>${p.description ? html`<div class="desc">${p.description}</div>` : ""}</div>` : "";
  if (!x.u) return prof;
  return html`${prof}<div class=${"voicing r-" + r}>
    <b>Never voiced in the game.</b> It has no voice row, so only the UE4SS voice mod could play an English clip for it.
    ${r === "cast" ? html` <b>${x.sp}</b> is main cast: on hold until the official English VO (17 Dec) is out.`
      : r === "new" ? html` <b>${x.sp}</b> is not cast yet (${count} line${count > 1 ? "s" : ""} in all): ${count >= S.ownVoice ? "enough for a voice of their own" : "a shared pool voice would do"}.`
      : r === "narration" ? " Narration: not voiced."
      : html` <b>${x.sp}</b> already has a voice (${S.roleTitles[r]}).`}
  </div>`;
}

function Detail({x, onPlay, onSpeaker}) {
  useStore();
  const n = S.notes[x.v] || {tags: [], note: ""};
  const spoken = x.t && norm(x.t) !== norm(x.en) && x.t !== "(silent)";
  return html`<aside class="detail">
    <div class="dpath">${catTitle(x.c)}${x.gt && x.gt !== catTitle(x.c) ? " › " + x.gt : ""}${x.qt && x.qt !== x.gt ? " › " + x.qt : ""}</div>
    <div class="dhead"><a class="spk" onClick=${() => onSpeaker(x.sp)} title="All of this character's lines">${x.sp}</a> ${roleChip(x.sp)}${x.as ? html` <small class="muted">shown as ${x.as}</small>` : ""}
      <span class="muted small"> · ${x.k ? (x.k === "grunt" ? "grunt" : "callout") + ": " + x.d : "dialog " + x.d}${x.u ? "" : " · " + x.v.split("/").pop()}</span></div>
    <div class="sub">${x.en}</div>
    <div class="ko">${x.ko}</div>
    <${Voicing} x=${x} />
    ${x.h.length ? html`<div>${x.h.map(h => html`<span class=${"tag first " + (h === "regenerated" ? "fixed" : INFO_HINTS.has(h) ? "info" : "")} title=${HINT_INFO[h] || h}>${h}</span>`)}</div>` : ""}
    ${x.note ? html`<div class="muted small">script note: ${x.note}</div>` : ""}
    ${spoken ? html`<div class="muted">spoken: ${x.t}</div>` : ""}
    ${x.heard != null && x.wer > 0.1 ? html`<div class="muted">heard: ${x.heard} <span class="tag">${pct(x.wer)}% off</span></div>` : ""}
    ${x.u ? "" : html`<div class="btns">
      <button class=${isPlaying("en:" + x.v) ? "playing" : ""} disabled=${x.es == null} onClick=${() => onPlay("en")}>${x.es == null ? "No English yet" : html`▶ English (in use) ${sec(x.es)}`}</button>
      <button class=${isPlaying("ko:" + x.v) ? "playing" : ""} disabled=${x.ks == null} onClick=${() => onPlay("ko")}>▶ Korean ${sec(x.ks)}</button>
    </div>`}
    <div class="flags">
      ${S.issues.map((t, k) => html`<button class=${n.tags?.includes(t) ? "on" : ""} onClick=${() => toggleTag(x.v, t)}>${k + 1} ${t}</button>`)}
      <button class=${"later " + (S.revisit.has(x.v) ? "on" : "")} title="Good enough for now: listed under Revisit later, not under My flags" onClick=${() => toggleRevisit(x.v)}>R Revisit later</button>
    </div>
    <input class="note" placeholder="Note: what's wrong, what it should sound like" value=${n.note || ""}
      onChange=${e => setNote(x.v, e.target.value)} />
    ${x.u ? "" : html`<${Takes} x=${x} /><${Generate} x=${x} />`}
  </aside>`;
}

function Takes({x}) {
  const [showAll, setShowAll] = useState(false);
  const [err, setErr] = useState("");
  const all = takesOf(x.v);
  const visible = all.filter(t => showAll || (!t.hidden && t.status !== "dropped"));
  const dropped = all.filter(t => t.status === "dropped").length, hidden = all.filter(t => t.hidden).length;
  if (!all.length) return html`<div class="takes"><div class="th">Takes</div><div class="muted">None yet: write one below.</div></div>`;
  const act = async f => { setErr(""); try { await f(); } catch (e) { setErr(e.message); } };
  return html`<div class="takes">
    <div class="th">Takes <span class="muted">(newest first)</span>
      ${dropped || hidden ? html`<button class="link" onClick=${() => setShowAll(!showAll)}>${showAll ? "hide" : "show"} ${dropped ? dropped + " dropped" : ""}${dropped && hidden ? ", " : ""}${hidden ? hidden + " hidden" : ""}</button>` : ""}</div>
    ${err ? html`<div class="bad">${err}</div>` : ""}
    ${visible.map(t => {
      const busy = ["queued", "generating", "scoring"].includes(t.status);
      const fresh = t.status === "ready" && !t.used && !S.seen.has(t.id);
      return html`<div class=${"take" + (t.used ? " used" : "") + (fresh ? " fresh" : "") + (t.hidden ? " gone" : "")}>
        <button disabled=${t.status !== "ready" && t.status !== "dropped"} class=${isPlaying("take:" + t.id) ? "playing" : ""}
          onClick=${() => { play("take:" + t.id, takeUrl(t.id)); markSeen(t.id); }}>▶</button>
        <div class="tb">
          <div><span class=${"src " + t.source}>${t.source === "claude" ? "Claude" : "you"}</span>
            <span class="eng">${S.engines[t.engine] || t.engine}</span>
            ${t.label ? html`<span class="lab">${t.label}</span>` : ""}
            ${t.used ? html`<span class="tag ok">in use</span>` : ""}
            ${busy ? html`<span class="tag busy">${t.status}…</span>` : ""}
            ${t.status === "failed" || t.status === "dropped" ? html`<span class="tag bad" title=${t.error || ""}>${t.status}</span>` : ""}
            ${t.seconds != null ? html`<small class="muted"> ${sec(t.seconds)}${x.ks ? ` (KO ${sec(x.ks)})` : ""}</small>` : ""}</div>
          <div class="tt">${t.text}${t.settings?.instruct ? html` <span class="muted">[${t.settings.instruct}]</span>` : ""}${t.settings?.emo_vector ? html` <span class="muted">[emotion ${t.settings.emo_vector}]</span>` : ""}</div>
          ${t.heard != null ? html`<div class="muted">heard: ${t.heard}${t.wer > 0.1 ? html` <span class="tag">${pct(t.wer)}% off</span>` : ""}</div>` : ""}
          ${t.status === "failed" ? html`<div class="bad small">${t.error}</div>` : ""}
        </div>
        <div class="tact">
          ${t.status === "ready" && !t.used ? html`<button class="use" onClick=${() => act(() => useTake(t.id))}>Use</button>` : ""}
          ${!t.used ? html`<button class="x" title=${t.hidden ? "Show again" : "Hide this take"} onClick=${() => act(() => hideTake(t.id, !t.hidden))}>${t.hidden ? "↺" : "×"}</button>` : ""}
        </div>
      </div>`;
    })}
  </div>`;
}

function Generate({x}) {
  const voice = S.voices[x.sp] || {};
  const [text, setText] = useState(x.t && x.t !== "(silent)" ? x.t : x.en);
  const [engine, setEngine] = useState(voice.engine || "indextts");
  const laughs = t => /\[laughter\]|<laughter>/i.test(t);
  const [n, setN] = useState(() => laughs(x.t || "") ? 4 : 2);   // laughter is hit and miss: more takes to pick from
  const [nTouched, setNTouched] = useState(false);
  useEffect(() => { if (!nTouched) setN(laughs(text) ? 4 : 2); }, [text]);
  const [label, setLabel] = useState("");
  const [emoMode, setEmoMode] = useState("korean");
  const [vec, setVec] = useState([0, 0, 0, 0, 0, 0, 0, 0.6]);
  const [alpha, setAlpha] = useState("");
  const [instruct, setInstruct] = useState("");
  const [gap, setGap] = useState("0.3");
  const [msg, setMsg] = useState("");
  const [help, setHelp] = useState(false);

  const go = async () => {
    const settings = {};
    if (engine === "indextts") {
      if (emoMode === "vector") settings.emo_vector = vec.map(v => (+v).toFixed(2)).join(" ");
      if (alpha) settings.emo_alpha = alpha;
      if (text.includes("|")) settings.gap = gap;
    } else if (instruct.trim()) settings.instruct = instruct.trim();
    setMsg("queuing…");
    try { const r = await generate({v: x.v, engine, text, n, label, settings}); setMsg(`${r.ids.length} take${r.ids.length > 1 ? "s" : ""} queued`); }
    catch (e) { setMsg("⚠ " + e.message); }
  };
  return html`<div class="gen">
    <div class="th">New take <button class="link" onClick=${() => setHelp(!help)}>${help ? "hide" : "text"} tricks</button></div>
    ${help ? html`<div class="help">
      <div><code>[pause 0.4]</code> silence of that length at that spot (found by the aligner)</div>
      <div><code>[natural 0.25]</code> keep only takes where the voice paused at least that long there by itself</div>
      <div><code>*word*</code> keep only takes where that word came out stressed (drawn out or louder)</div>
      <div><code>first | second</code> IndexTTS: say the parts apart, joined with the gap below</div>
      <div><code>...</code> a short hesitation; <code>!</code>/<code>?</code> intonation. CosyVoice also reads <code>[laughter]</code>, <code>[breath]</code></div>
      <div>Ask for more takes when you use <code>[natural]</code> or <code>*word*</code>: the ones that fail are dropped.</div></div>` : ""}
    <textarea id="gen-text" rows="3" value=${text} onInput=${e => setText(e.target.value)}
      onKeyDown=${e => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); go(); } }}></textarea>
    <div class="grow">
      <label>Engine <select value=${engine} onChange=${e => setEngine(e.target.value)}>
        ${Object.entries(S.engines).map(([k, t]) => html`<option value=${k}>${t}${k === voice.engine ? " (this voice's)" : ""}</option>`)}</select></label>
      <label>Takes <input type="number" min="1" max="24" value=${n} onInput=${e => { setNTouched(true); setN(+e.target.value || 1); }} /></label>
      <label class="wide">Label <input placeholder="optional, e.g. 'calmer'" value=${label} onInput=${e => setLabel(e.target.value)} /></label>
    </div>
    ${engine === "indextts" ? html`<div class="grow">
        <label>Emotion <select value=${emoMode} onChange=${e => setEmoMode(e.target.value)}>
          <option value="korean">follow the Korean line</option><option value="vector">set it myself</option></select></label>
        <label>Strength <input placeholder="0.6" size="4" value=${alpha} onInput=${e => setAlpha(e.target.value)} title="emo_alpha: how strongly the emotion is followed" /></label>
        ${text.includes("|") ? html`<label>Gap <input size="4" value=${gap} onInput=${e => setGap(e.target.value)} /> s</label>` : ""}
      </div>
      ${emoMode === "vector" ? html`<div class="emos">${EMOS.map((name, i) => html`<label>${name}
        <input type="range" min="0" max="1" step="0.05" value=${vec[i]} onInput=${e => { const v = [...vec]; v[i] = +e.target.value; setVec(v); }} />
        <span>${(+vec[i]).toFixed(2)}</span></label>`)}
        <div class="muted small">IndexTTS weakens calm (about ×0.56) and surprised (×0.69) and caps the total at 0.8, so calm-heavy mixes sound neutral.</div></div>` : ""}`
    : html`<div class="grow"><label class="wide">Delivery <input placeholder="optional instruction, e.g. 'Speak nervously and quietly.' (empty: follows the voice's reference)" value=${instruct} onInput=${e => setInstruct(e.target.value)} /></label></div>
      ${voice.ref_text === false ? html`<div class="muted small">This voice has no reference transcript: CosyVoice clones only its timbre.</div>` : ""}`}
    <div class="grow"><button class="primary" onClick=${go}>Generate</button> <small class="muted">Ctrl+Enter</small> <span class="msg">${msg}</span></div>
  </div>`;
}
