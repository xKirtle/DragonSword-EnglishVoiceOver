// Shared state for every view: lines, notes, takes, workers. Views read it with useStore() and change it
// through the functions below; the server pushes changes (takes, lines, workers, queue) over /api/events.
import { useEffect, useState } from "./vendor/preact-htm.js";

export const S = {
  ready: false, error: null,
  lines: [], byV: {}, voices: {}, engines: {}, issues: [],
  notes: {}, heard: new Map(), revisit: new Set(),
  takes: {},              // id -> take
  byLine: {},             // voice path -> [take ids], newest first
  names: [],              // [{name, say}]: the pronunciation roll call (Names view)
  workers: {}, queue: {queued: 0, generating: 0, scoring: 0},
  roles: {}, roleTitles: {}, cats: [], side: new Set(), ownVoice: 8,   // tools/story.py: speaker roles, categories
  view: location.hash.slice(1) || "lines",
  seen: new Set(JSON.parse(localStorage.getItem("studio.seenTakes") || "[]")),   // takes you have played
  saveState: "",
};

const subs = new Set();
let version = 0;
export function changed() { version++; for (const f of subs) f(version); }
export function useStore() {
  const [seen, set] = useState(version);
  useEffect(() => {
    subs.add(set);
    if (version !== seen) set(version);   // a change that landed before this view subscribed
    return () => subs.delete(set);
  }, []);
  return S;
}

function indexTake(t) {
  const old = S.takes[t.id];
  S.takes[t.id] = t;
  if (!old) (S.byLine[t.v] ||= []).unshift(t.id);
}

export async function init() {
  try {
    const d = await (await fetch("/api/init")).json();
    S.voices = d.voices; S.engines = d.engines; S.issues = d.issues; S.workers = d.workers;
    S.profiles = d.profiles || {}; S.roles = d.roles; S.roleTitles = d.role_titles; S.side = new Set(d.side); S.ownVoice = d.own_voice_lines;
    S.cats = CAT_ORDER.map(k => d.categories.find(c => c[0] === k)).filter(Boolean)
      .concat(d.categories.filter(c => !CAT_ORDER.includes(c[0])));
    S.lines = sortLines(d.lines);
    for (const x of S.lines) S.byV[x.v] = x;
    S.notes = d.notes.notes || {}; // heard: {line: stamp of the English audio heard}; an older plain list was for audio since purged
    S.heard = new Map(Array.isArray(d.notes.heard) ? [] : Object.entries(d.notes.heard || {})); S.revisit = new Set(d.notes.revisit || []);
    d.takes.sort((a, b) => a.id.localeCompare(b.id)).forEach(indexTake);
    S.names = await (await fetch("/api/names")).json();
    S.ready = true;
  } catch (e) { S.error = "Could not load the studio: " + e; }
  changed();
  listen();
}

// ---- the story tree: category > group > quest, in play order (tools/story.py files every line)
const CAT_ORDER = ["main", "episode", "character", "exam", "request", "ambient", "tutorial", "cutscene", "bank", "note", "other"];
export const questKey = x => x.q || x.qt || "";
const nat = (a, b) => String(a).localeCompare(String(b), undefined, {numeric: true});
function sortLines(lines) {
  const cat = Object.fromEntries(CAT_ORDER.map((k, i) => [k, i]));
  const gMin = {}, qMin = {};   // a group / quest sorts by its earliest line
  for (const x of lines) {
    const g = x.c + "/" + x.g, q = g + "/" + questKey(x);
    if (!(g in gMin) || x.o < gMin[g]) gMin[g] = x.o;
    if (!(q in qMin) || x.o < qMin[q]) qMin[q] = x.o;
  }
  const byTitle = c => c === "bank" || c === "character" || c === "ambient";   // no play order: alphabetical
  return lines.sort((a, b) => (cat[a.c] ?? 99) - (cat[b.c] ?? 99)
    || (byTitle(a.c) ? nat(a.gt, b.gt) : (gMin[a.c + "/" + a.g] - gMin[b.c + "/" + b.g]) || nat(a.g, b.g))
    || (a.c === "ambient" ? nat(a.qt, b.qt) : (qMin[a.c + "/" + a.g + "/" + questKey(a)] - qMin[b.c + "/" + b.g + "/" + questKey(b)]) || nat(questKey(a), questKey(b)))
    || a.o - b.o || nat(a.d, b.d) || nat(a.v, b.v));
}
export const roleOf = sp => S.roles[sp] || (sp === "Narration" ? "narration" : "new");
export const ROLE_ORDER = ["cast", "npc", "pool", "new", "crowd", "keep", "narration"];
export const ROLE_SHORT = {cast: "main cast", npc: "NPC voice", pool: "pool voice", new: "not cast", crowd: "crowd",
  keep: "kept Korean", narration: "narration"};
export const catTitle = k => (S.cats.find(c => c[0] === k) || [k, k])[1];
export const isSide = x => S.side.has(x.c);
// moving between views: e.g. the Overview opens a speaker in Lines
export function setView(v) { S.view = v; location.hash = v; changed(); }
export function openInLines(node) { localStorage.setItem("studio.node", node); S.navNode = node; setView("lines"); }

function listen() {
  const es = new EventSource("/api/events");
  es.addEventListener("take", e => { indexTake(JSON.parse(e.data)); changed(); });
  es.addEventListener("line", e => { const x = JSON.parse(e.data); Object.assign(S.byV[x.v] || {}, x); changed(); });
  es.addEventListener("worker", e => { const w = JSON.parse(e.data); S.workers[w.name] = w.state; changed(); });
  es.addEventListener("names", e => { S.names = JSON.parse(e.data); changed(); });
  es.addEventListener("queue", e => { S.queue = JSON.parse(e.data); changed(); });
  es.onerror = () => { S.saveState = "reconnecting…"; changed(); };
  es.onopen = () => { if (S.saveState === "reconnecting…") { S.saveState = ""; changed(); } };
}

// ---- notes, flags, heard, revisit (saved to review/choices/line_notes.json)
let saveT = null;
function queueSave() {
  S.saveState = "…"; changed();
  clearTimeout(saveT);
  saveT = setTimeout(async () => {
    try {
      const r = await fetch("/api/notes", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({notes: S.notes, heard: Object.fromEntries(S.heard), revisit: [...S.revisit]})});
      S.saveState = r.ok ? "saved" : "save failed";
    } catch { S.saveState = "offline!"; }
    changed();
  }, 700);
}
export function markHeard(x) { if (x.em && S.heard.get(x.v) !== x.em) { S.heard.set(x.v, x.em); queueSave(); } }
export const isHeard = x => !!x.em && S.heard.get(x.v) === x.em;   // heard this recording (not an older one)
export function toggleTag(v, tag) {
  const n = S.notes[v] ||= {tags: [], note: ""};
  n.tags = n.tags.includes(tag) ? n.tags.filter(t => t !== tag) : [...n.tags, tag];
  if (!n.tags.length && !n.note) delete S.notes[v];
  queueSave();
}
export function setNote(v, note) {
  const n = S.notes[v] ||= {tags: [], note: ""};
  n.note = note;
  if (!n.tags.length && !n.note) delete S.notes[v];
  queueSave();
}
export function toggleRevisit(v) { S.revisit.has(v) ? S.revisit.delete(v) : S.revisit.add(v); queueSave(); }
export const hasFlag = v => !!(S.notes[v] && (S.notes[v].tags?.length || S.notes[v].note));

// ---- takes
export function markSeen(id) {
  if (S.seen.has(id)) return;
  S.seen.add(id); localStorage.setItem("studio.seenTakes", JSON.stringify([...S.seen])); changed();
}
export const takesOf = v => (S.byLine[v] || []).map(id => S.takes[id]).filter(Boolean);
export const waitingTakes = v => takesOf(v).filter(t => t.status === "ready" && !t.used && !t.hidden && !S.seen.has(t.id));
export const pendingTakes = v => takesOf(v).filter(t => ["queued", "generating", "scoring"].includes(t.status));

async function post(path, body) {
  const r = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  const d = await r.json().catch(() => ({ok: false, error: "HTTP " + r.status}));
  if (!d.ok) throw new Error(d.error || "failed");
  return d;
}
export const generate = req => post("/api/generate", req);
export const useTake = id => post("/api/use", {id});
export const genName = (name, say, n = 2) => post("/api/names/gen", {name, say, n});
export const tryCast = (name, text, n = 2, cid) => post("/api/cast/try", {name, text, n, cid});
export const useCandidate = (name, cid) => post("/api/cast/use", {name, cid});
export const saveSay = (name, say) => post("/api/names/say", {name, say});
export const hideTake = (id, hidden = true) => post("/api/hide", {id, hidden});

// ---- audio: one player for the whole page
export const player = new Audio();
let playing = null, onEnd = null;
export function play(key, src, ended) {
  if (playing === key && !player.paused) { player.pause(); return; }
  playing = key; onEnd = ended || null; player.src = src; player.play(); changed();
}
export const isPlaying = key => playing === key && !player.paused;
player.onpause = () => changed();
player.onplay = () => changed();
player.onended = () => { const f = onEnd; onEnd = null; changed(); f && f(); };

export const audioUrl = (kind, v) => `/audio/${kind}/` + v.split("/").map(encodeURIComponent).join("/") + ".wav";
export const takeUrl = id => `/audio/take/${encodeURIComponent(id)}.wav`;
export const sec = s => s == null ? "–" : (+s).toFixed(1) + "s";
