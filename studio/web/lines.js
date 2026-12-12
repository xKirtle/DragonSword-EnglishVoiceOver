// Lines view: browse every line, flag it, and make / compare / use takes for the selected one.
import { html, useEffect, useMemo, useRef, useState } from "./vendor/preact-htm.js";
import { S, useStore, changed, markHeard, isHeard, toggleTag, setNote, toggleRevisit, hasFlag, markSeen, takesOf,
         waitingTakes, pendingTakes, generate, useTake, hideTake, play, player, isPlaying, audioUrl, takeUrl, sec } from "./store.js";

const HINT_INFO = {"check": "unclear in the Korean (often a skill name): the English is a guess, confirm it by ear", "silent": "wordless line, silent for now", "new": "new line (no Korean original)",
  "kept Korean": "keeps the Korean audio", "regenerated": "regenerated after your flag: listen again", "crowd": "crowd mix",
  "pinned": "a take you picked", "words differ": "Whisper heard different words", "long": "English much longer than Korean",
  "short": "English much shorter than Korean", "very long": "over 20 s"};
const INFO_HINTS = new Set(["silent", "new", "kept Korean", "crowd", "pinned", "regenerated", "grunt", "spoken"]);
// voice-bank clips (folders "VB_<character>"): grunts and spoken callouts, filtered with KINDS
const KINDS = [["", "Grunts and callouts"], ["grunt", "Grunts only"], ["spoken", "Callouts only"]];
const isBank = f => f?.startsWith("VB_");
const folderName = f => isBank(f) ? f.slice(3) : f;
const FILTERS = [["all", "All"], ["unheard", "Not heard"], ["hints", "Auto hints"], ["mine", "My flags"],
  ["takes", "Takes to review"], ["revisit", "Revisit later"], ["check", "Unclear words"]];
const EMOS = ["happy", "angry", "sad", "afraid", "disgusted", "melancholic", "surprised", "calm"];
const norm = s => String(s || "").replace(/\s+/g, " ").replace(/[…⋯]+/g, "...").trim();
const pct = w => Math.min(100, Math.round((w || 0) * 100));
// what "Play on" plays for each line: the take in use, or the first take with a label (an A/B test of two engines);
// a line with no such take plays the take in use
const SOURCES = [["", "take in use"], ["CV3 batch", "CV3 batch"], ["ElevenLabs v4", "ElevenLabs v4"]];
const labelled = (v, label) => takesOf(v).filter(t => t.label === label && t.status === "ready" && !t.hidden).at(-1);

function groupOf(f) {
  const m = f.match(/^C(\d+)_/); if (m) return "Chapter " + m[1];
  if (f.startsWith("EQ")) return "Episode quests";
  if (f.startsWith("Mon_")) return "Monsters";
  if (isBank(f)) return "Voice banks";
  return "Other";
}

export function LinesView() {
  useStore();
  const [folder, setFolder] = useState(() => localStorage.getItem("studio.folder") || S.lines[0]?.f);
  const [filter, setFilter] = useState("all");
  const [kind, setKind] = useState("");
  const [q, setQ] = useState("");
  const [spk, setSpk] = useState("");
  const [selV, setSelV] = useState(() => localStorage.getItem("studio.line"));
  const chain = useRef(false);
  const [src, setSrc] = useState(() => localStorage.getItem("studio.playSrc") || "");
  const [, setChaining] = useState(false);   // re-render the Play on / Stop button
  const setChain = on => { chain.current = on; setChaining(on); };
  const [navW, setNavW] = useState(() => +localStorage.getItem("studio.navW") || 290);
  const [navOpen, setNavOpen] = useState(() => localStorage.getItem("studio.navOpen") !== "0");
  const toggleNav = () => { localStorage.setItem("studio.navOpen", navOpen ? "0" : "1"); setNavOpen(!navOpen); };
  const drag = e => {   // drag the panel's edge to resize it
    e.preventDefault();
    const x0 = e.clientX, w0 = navW;
    let w = w0;
    const move = ev => { w = Math.max(180, Math.min(520, w0 + ev.clientX - x0)); setNavW(w); };
    const up = () => { window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up);
      localStorage.setItem("studio.navW", String(w)); };
    window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
  };
  const global = q.trim() || spk || filter !== "all";

  const pass = x => {
    if (spk && x.sp !== spk) return false;
    if (kind && x.k && x.k !== kind) return false;
    const qq = q.trim().toLowerCase();
    if (qq && !(x.en + " " + (x.heard || "") + " " + x.t + " " + x.ko + " " + x.sp + " " + x.as + " " + x.v).toLowerCase().includes(qq)) return false;
    if (filter === "unheard" && (isHeard(x) || x.es == null)) return false;
    if (filter === "hints" && !x.h.some(h => !INFO_HINTS.has(h))) return false;
    if (filter === "mine" && !hasFlag(x.v)) return false;
    if (filter === "takes" && !waitingTakes(x.v).length && !pendingTakes(x.v).length) return false;
    if (filter === "revisit" && !S.revisit.has(x.v)) return false;
    if (filter === "check" && !x.h.includes("check")) return false;
    return true;
  };
  const shown = (global ? S.lines.filter(pass) : S.lines.filter(x => x.f === folder && pass(x))).slice(0, 1500);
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

  useEffect(() => {   // on opening: bring the remembered line into view
    if (selV) requestAnimationFrame(() => document.querySelector(`.row[data-v="${CSS.escape(selV)}"]`)?.scrollIntoView({block: "center"}));
  }, []);

  useEffect(() => {
    const onKey = e => {
      const t = e.target;
      if (t.tagName === "TEXTAREA" || t.tagName === "INPUT" || t.tagName === "SELECT") {
        if (e.key === "Escape") t.blur();
        return;
      }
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
      else if (k === "t" || k === "T") {   // play the newest take you have not heard yet (or the newest take)
        const w = waitingTakes(sel.v)[0] || takesOf(sel.v).find(x => x.status === "ready" && !x.hidden);
        if (w) { play("take:" + w.id, takeUrl(w.id)); markSeen(w.id); }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const speakers = useMemo(() => [...new Set(S.lines.map(x => x.sp))].sort(), [S.lines.length]);
  const flagged = S.lines.filter(x => hasFlag(x.v)).length;
  const waiting = S.lines.filter(x => waitingTakes(x.v).length).length;

  return html`<div class="lines" style=${{"--nav-w": navOpen ? navW + "px" : "0px"}}>
    <div class="bar">
      <button class="icon" title=${navOpen ? "Hide the folder list" : "Show the folder list"} onClick=${toggleNav}>${navOpen ? "◀" : "▶"} Folders</button>
      <input type="search" placeholder="Search text or speaker (all folders)" value=${q} onInput=${e => setQ(e.target.value)} />
      <select value=${spk} onChange=${e => setSpk(e.target.value)}><option value="">All speakers</option>
        ${speakers.map(s => html`<option value=${s}>${s}</option>`)}</select>
      ${isBank(folder) ? html`<select value=${kind} onChange=${e => setKind(e.target.value)}>${KINDS.map(([k, t]) => html`<option value=${k}>${t}</option>`)}</select>` : ""}
      <span class="chips">${FILTERS.map(([k, t]) => html`<button class=${k === filter ? "on" : ""} onClick=${() => setFilter(k)}>${t}${k === "takes" && waiting ? html` <b class="count">${waiting}</b>` : ""}</button>`)}</span>
      <span class="playon" title="Play the lines one after another from the selected line (Enter); a line with no take of the chosen kind plays the take in use">
        <button class=${chain.current ? "playing" : ""} disabled=${!sel} onClick=${playOn}>${chain.current ? "■ Stop" : "▶ Play on"}</button>
        <select value=${src} onChange=${e => { setSrc(e.target.value); localStorage.setItem("studio.playSrc", e.target.value); }}>
          ${SOURCES.map(([k, t]) => html`<option value=${k}>${t}</option>`)}</select></span>
      <span class="keys" title=${"↑ ↓  move between lines\nSpace  play the English take in use\nK  play the Korean original\nEnter  play on from here (Play on), again to stop\nT  play the newest take\nG  write a new take\n1–6  flag an issue\nR  revisit later\nCtrl+Enter  generate (in the text box)"}>⌨ Keys</span>
      <span class="stat">${S.lines.filter(isHeard).length} of ${S.lines.filter(x => x.es != null).length} voiced lines heard · ${flagged} flagged${S.revisit.size ? ` · ${S.revisit.size} to revisit` : ""}${global ? ` · ${shown.length} shown` : ""}</span>
    </div>
    ${navOpen ? html`<${Folders} folder=${folder} onPick=${f => { setFolder(f); localStorage.setItem("studio.folder", f); setQ(""); setSpk(""); setFilter("all"); }} />` : html`<div></div>`}
    <div class="resizer" onMouseDown=${navOpen ? drag : null} onDblClick=${toggleNav} onClick=${navOpen ? null : toggleNav}
      title=${navOpen ? "Drag to resize, double-click to hide" : "Show the folder list"}></div>
    <div class="list">
      ${shown.length ? shown.map((x, i) => html`
        ${(i === 0 || x.d !== shown[i - 1].d || x.f !== shown[i - 1].f) ? html`<div class="scene">${global ? folderName(x.f) + " · " : ""}${x.k ? x.d : "scene " + x.d}</div>` : ""}
        <${Row} x=${x} sel=${sel && x.v === sel.v} onSelect=${() => select(x.v, false)} onPlay=${k => { setChain(false); playLine(x, k); }} />`)
        : html`<div class="empty">No lines match.</div>`}
    </div>
    ${sel ? html`<${Detail} key=${sel.v} x=${sel} onPlay=${k => { setChain(false); playLine(sel, k); }} />` : html`<div class="detail empty">Pick a line.</div>`}
  </div>`;
}

function Folders({folder, onPick}) {
  const groups = useMemo(() => {
    const fs = {}; for (const x of S.lines) (fs[x.f] ||= []).push(x);
    return Object.keys(fs).sort((a, b) => groupOf(a).localeCompare(groupOf(b), undefined, {numeric: true}) || a.localeCompare(b))
      .map(f => [f, fs[f]]);
  }, [S.lines.length]);
  let g = null;
  return html`<nav class="folders">${groups.map(([f, xs]) => {
    const head = groupOf(f) !== g ? (g = groupOf(f), html`<div class="grp">${g}</div>`) : "";
    const h = xs.filter(isHeard).length, m = xs.filter(x => hasFlag(x.v)).length, voiced = xs.filter(x => x.es != null).length;
    const w = xs.filter(x => waitingTakes(x.v).length).length;
    return html`${head}<a class=${(f === folder ? "cur " : "") + (voiced && h === voiced ? "done" : "")} onClick=${() => onPick(f)}><span class="name">${folderName(f)}</span>
      <small>${w ? html`<span class="tag newtake">${w}</span> ` : ""}${m ? html`<span class="tag mine">${m}</span> ` : ""}<span title=${voiced ? `heard ${h} of ${voiced} voiced lines (${xs.length} in all)` : `no English yet (${xs.length} lines)`}>${voiced ? `${h}/${voiced}` : `–/${xs.length}`}</span></small></a>`;
  })}</nav>`;
}

function Row({x, sel, onSelect, onPlay}) {
  const n = S.notes[x.v] || {}, tags = n.tags || [];
  const w = waitingTakes(x.v).length, p = pendingTakes(x.v).length;
  return html`<div data-v=${x.v} class=${"row" + (sel ? " sel" : "") + (isHeard(x) ? " heard" : "") + (hasFlag(x.v) ? " flagged" : "")} onClick=${onSelect}>
    <div class="play">
      <button disabled=${x.es == null} class=${isPlaying("en:" + x.v) ? "playing" : ""} onClick=${e => { e.stopPropagation(); onPlay("en"); }}>EN</button>
      <button disabled=${x.ks == null} class=${isPlaying("ko:" + x.v) ? "playing" : ""} onClick=${e => { e.stopPropagation(); onPlay("ko"); }}>KO</button>
    </div>
    <div class="who">${x.sp}${x.as ? html`<small>as ${x.as}</small>` : ""}</div>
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

function Detail({x, onPlay}) {
  useStore();
  const n = S.notes[x.v] || {tags: [], note: ""};
  const spoken = x.t && norm(x.t) !== norm(x.en) && x.t !== "(silent)";
  return html`<aside class="detail">
    <div class="dhead"><b>${x.sp}</b>${x.as ? html` <small>shown as ${x.as}</small>` : ""}<span class="muted"> · ${folderName(x.f)} · ${x.k ? (x.k === "grunt" ? "grunt" : "callout") + ": " + x.d : "scene " + x.d} · ${x.v.split("/").pop()}</span></div>
    <div class="sub">${x.en}</div>
    <div class="ko">${x.ko}</div>
    ${x.h.length ? html`<div>${x.h.map(h => html`<span class=${"tag first " + (h === "regenerated" ? "fixed" : INFO_HINTS.has(h) ? "info" : "")} title=${HINT_INFO[h] || h}>${h}</span>`)}</div>` : ""}
    ${x.note ? html`<div class="muted">script note: ${x.note}</div>` : ""}
    ${spoken ? html`<div class="muted">spoken: ${x.t}</div>` : ""}
    ${x.heard != null && x.wer > 0.1 ? html`<div class="muted">heard: ${x.heard} <span class="tag">${pct(x.wer)}% off</span></div>` : ""}
    <div class="btns">
      <button class=${isPlaying("en:" + x.v) ? "playing" : ""} disabled=${x.es == null} onClick=${() => onPlay("en")}>${x.es == null ? "No English yet" : html`▶ English (in use) ${sec(x.es)}`}</button>
      <button class=${isPlaying("ko:" + x.v) ? "playing" : ""} disabled=${x.ks == null} onClick=${() => onPlay("ko")}>▶ Korean ${sec(x.ks)}</button>
    </div>
    <div class="flags">
      ${S.issues.map((t, k) => html`<button class=${n.tags?.includes(t) ? "on" : ""} onClick=${() => toggleTag(x.v, t)}>${k + 1} ${t}</button>`)}
      <button class=${"later " + (S.revisit.has(x.v) ? "on" : "")} title="Good enough for now: listed under Revisit later, not under My flags" onClick=${() => toggleRevisit(x.v)}>R Revisit later</button>
    </div>
    <input class="note" placeholder="Note: what's wrong, what it should sound like" value=${n.note || ""}
      onChange=${e => setNote(x.v, e.target.value)} />
    <${Takes} x=${x} />
    <${Generate} x=${x} />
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
