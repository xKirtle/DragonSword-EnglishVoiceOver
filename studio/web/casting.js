// Casting view: who voices whom. Main cast and NPC voices are cards (portrait, profile, reference versions):
// "Try all versions" has CosyVoice say one of the voice's lines with each, and "Use this" makes one the reference.
// "NPC assignments" is voices/npc_pool.json; "Not cast yet" lists every speaker with no voice, most lines first.
import { html, useState, useEffect } from "./vendor/preact-htm.js";
import { useStore, takesOf, tryCast, useCandidate, play, isPlaying, takeUrl, markSeen, catTitle, openInLines } from "./store.js";

const SPOIL_KEY = "studio.castProfiles";

export function CastingView() {
  useStore();
  const [d, setD] = useState(null);
  const [q, setQ] = useState("");
  const [tab, setTab] = useState(() => localStorage.getItem("studio.castTab") || "main");
  const [profiles, setProfiles] = useState(() => localStorage.getItem(SPOIL_KEY) === "1");
  const load = () => fetch("/api/cast").then(r => r.json()).then(setD);
  useEffect(() => { load(); }, []);
  if (!d) return html`<div class="empty">Loading the cast…</div>`;
  const m = s => !q || s.toLowerCase().includes(q.toLowerCase());
  const main = d.cast.filter(c => c.main), npcs = d.cast.filter(c => !c.main);
  const TABS = [["main", "Main cast", main.length], ["npcs", "NPC voices", npcs.length], ["pool", "NPC assignments", d.pool.length],
    ["new", "Not cast yet", d.new.length]];
  const pick = t => { setTab(t); localStorage.setItem("studio.castTab", t); };
  const cards = list => html`<div class="castgrid">${list.filter(c => m(c.name + " " + c.also.join(" "))).map(c =>
    html`<${CastCard} key=${c.name} c=${c} profiles=${profiles} onUsed=${load} />`)}</div>`;
  return html`<div class="page casting">
    <div class="namesbar">
      <span class="seg">${TABS.map(([k, t, n]) => html`<button class=${tab === k ? "on" : ""} onClick=${() => pick(k)}>${t} <small>${n}</small></button>`)}</span>
      <input type="search" placeholder="Find a character" value=${q} onInput=${e => setQ(e.target.value)} />
      ${tab === "main" || tab === "npcs" ? html`<label class="muted small"><input type="checkbox" checked=${profiles}
        onChange=${e => { setProfiles(e.target.checked); localStorage.setItem(SPOIL_KEY, e.target.checked ? "1" : "0"); }} /> show game profiles (spoilers)</label>` : ""}
    </div>
    ${tab === "main" ? cards(main) : tab === "npcs" ? cards(npcs)
      : tab === "pool" ? html`<${Pool} pool=${d.pool.filter(p => m(p.speaker + " " + p.voice))} />`
      : html`<${NotCast} rows=${d.new.filter(n => m(n.speaker))} own=${d.own_voice_lines} />`}
  </div>`;
}

// the official English VO's reference clips for a speaker (work/official, tools/official_refs.py): one ▶ per clip,
// named by its role (monologue, shout, an emotion)
function Official({clips}) {
  if (!clips || !clips.length) return "";
  return html`<span class="official">${clips.map((c, i) => {
    const key = "official:" + c.file;
    return html`<button class=${isPlaying(key) ? "playing" : ""} title=${`Official English, ${c.sec} s: ${c.heard}`}
      onClick=${() => play(key, "/audio/official/" + c.file.split("/").map(encodeURIComponent).join("/"))}>▶ ${c.role || "official " + (i + 1)}</button>`;
  })}</span>`;
}

function NotCast({rows, own}) {
  const [all, setAll] = useState(false);
  const big = rows.filter(r => r.lines >= own).length;
  const done = rows.filter(r => r.profile).length;
  return html`<p class="muted small">${done} of ${rows.length} profiled (tools/npc_profiles.py). ${rows.length} speakers have lines and no voice: ${big} with ${own}+ lines (a designed voice of their own),
      ${rows.length - big} with fewer (a shared pool voice). Almost all are side-content NPCs the game never voiced.</p>
    <table class="ntable">
      <thead><tr><th>Speaker</th><th>Lines</th><th>Never voiced</th><th>Where</th><th>Would need</th><th></th></tr></thead>
      <tbody>${rows.slice(0, all ? rows.length : 200).map(r => html`<tr>
        <td class="nm">${r.speaker} <${Official} clips=${r.official} /></td><td>${r.lines}</td><td>${r.unvoiced}</td>
        <td class="small muted">${Object.entries(r.cats).sort((a, b) => b[1] - a[1]).map(([c, n]) => `${catTitle(c)} ${n}`).join(" · ")}</td>
        <td class="small">${r.lines >= own ? html`<b>own voice</b>` : "pool voice"}</td>
        <td><button onClick=${() => openInLines("cast:" + r.speaker)}>Lines</button></td></tr>
        ${r.profile ? html`<tr class="prow"><td></td><td colspan="5"><div class="pwho">${r.profile.who}</div><div class="pdesc">${r.profile.description}</div></td></tr>` : ""}`)}</tbody>
    </table>
    ${rows.length > 200 && !all ? html`<p><button onClick=${() => setAll(true)}>Show all ${rows.length}</button></p>` : ""}`;
}

function CastCard({c, profiles, onUsed}) {
  const [text, setText] = useState(c.sample);
  const [msg, setMsg] = useState("");
  const vers = c.candidates.length ? c.candidates : [{id: "", label: "Reference clip"}];
  const tryAll = async () => {
    setMsg("");
    try { for (const v of vers) await tryCast(c.name, text, 2, v.id || undefined); } catch (e) { setMsg(e.message); }
  };
  const use = async v => {
    if (!confirm(`Use “${v.label}” as ${c.name}'s voice? Every line of ${c.name} will be regenerated with it.`)) return;
    try { await useCandidate(c.name, v.id); onUsed(); } catch (e) { setMsg(e.message); }
  };
  return html`<div class="ccard">
    ${c.portrait ? html`<img src=${c.portrait} loading="lazy" />` : html`<div class="ph">no portrait</div>`}
    <div class="cbody">
      <h3><a class="spk" onClick=${() => openInLines("cast:" + c.name)} title="Open their lines">${c.name}</a> <small class="muted">${c.lines} voiced lines${c.unvoiced ? ` · ${c.unvoiced} never voiced` : ""}${c.also.length ? " · also voices " + c.also.join(", ") : ""}</small></h3>
      ${profiles && c.profile ? html`<p class="prof">${c.profile}</p>` : ""}
      <p class="small muted">${c.description}</p>
      <div class="crow">
        <input class="ctext" value=${text} onInput=${e => setText(e.target.value)} title="What every version says in CosyVoice" />
        <button onClick=${tryAll} title="Two CosyVoice 3 takes of every version saying this">Try all versions</button>
      </div>
      ${msg ? html`<div class="bad small">${msg}</div>` : ""}
      ${c.official.length ? html`<div class="crow"><span class="small muted">Official English</span> <${Official} clips=${c.official} /></div>` : ""}
      <table class="vers">${vers.map(v => {
        const key = "cast:" + c.name + (v.id ? ":" + v.id : "");
        const takes = takesOf(key).filter(t => !t.hidden).slice(-4);
        const clip = v.id ? `/audio/cand/${encodeURIComponent(c.name)}/${v.id}.wav` : "/audio/ref/" + encodeURIComponent(c.name);
        const inUse = v.id ? v.id === c.current : true;
        return html`<tr class=${inUse ? "inuse" : ""}>
          <td class="vlabel">${v.label}${inUse ? html` <span class="tag mine">in use</span>` : ""}
            ${v.pitch ? html`<div class="muted small" title="median pitch · bandwidth of the voiced sound · loudness of the “s” sounds against the voice (lower = softer)">
              ${v.pitch} Hz · ${(v.bandwidth / 1000).toFixed(1)} kHz · “s” ${v.sibilance ?? "–"} dB</div>` : ""}</td>
          <td><button class=${isPlaying("clip:" + key) ? "playing" : ""} onClick=${() => play("clip:" + key, clip)} title="The reference clip itself">▶ clip</button></td>
          <td class="vtakes">${takes.map(t => {
            const busy = ["queued", "generating", "scoring"].includes(t.status);
            return html`<button disabled=${t.status !== "ready"} class=${isPlaying("take:" + t.id) ? "playing" : ""} title=${t.heard ? "Whisper heard: " + t.heard : t.status}
              onClick=${() => { play("take:" + t.id, takeUrl(t.id)); markSeen(t.id); }}>${busy ? "…" : "▶ CV3"}</button>`;
          })}</td>
          <td>${v.id && !inUse ? html`<button onClick=${() => use(v)}>Use this</button>` : ""}</td>
        </tr>`;
      })}</table>
    </div>
  </div>`;
}

function Pool({pool}) {
  return html`<table class="ntable">
    <thead><tr><th>Speaker</th><th>Lines</th><th>Never voiced</th><th>Voice</th><th>Why</th><th></th></tr></thead>
    <tbody>${pool.map(p => {
      const key = "ref:" + p.speaker;
      return html`<tr>
        <td class="nm"><a class="spk" onClick=${() => openInLines("cast:" + p.speaker)}>${p.speaker}</a> <${Official} clips=${p.official} /></td><td>${p.lines}</td><td>${p.unvoiced || "–"}</td><td><code>${p.voice}</code></td><td class="muted small">${p.why}</td>
        <td>${p.playable ? html`<button class=${isPlaying(key) ? "playing" : ""} onClick=${() => play(key, "/audio/ref/" + encodeURIComponent(p.speaker))}>▶</button>` : ""}</td>
      </tr>`;
    })}</tbody>
  </table>
  <p class="muted small">To change an NPC's voice, tell Claude: the pool voices are pitch and pace variants that need regenerating (tools/npc_voices.py).</p>`;
}
