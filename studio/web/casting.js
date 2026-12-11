// Casting view: the main cast (portrait, profile, voice, reference clip, engine) and the NPC pool.
// Each voice lists its reference versions (tools/clean_reference.py: de-essed, lowered; later redesigns):
// "Try all versions" has CosyVoice say one of the voice's lines with each, and "Use this" makes one the reference.
import { html, useState, useEffect } from "./vendor/preact-htm.js";
import { useStore, takesOf, tryCast, useCandidate, play, isPlaying, takeUrl, markSeen } from "./store.js";

const SPOIL_KEY = "studio.castProfiles";

export function CastingView() {
  useStore();
  const [d, setD] = useState(null);
  const [q, setQ] = useState("");
  const [tab, setTab] = useState("cast");
  const [profiles, setProfiles] = useState(() => localStorage.getItem(SPOIL_KEY) === "1");
  const load = () => fetch("/api/cast").then(r => r.json()).then(setD);
  useEffect(() => { load(); }, []);
  if (!d) return html`<div class="empty">Loading the cast…</div>`;
  const m = s => !q || s.toLowerCase().includes(q.toLowerCase());
  return html`<div class="page casting">
    <div class="namesbar">
      <span class="chips">
        <button class=${tab === "cast" ? "on" : ""} onClick=${() => setTab("cast")}>Cast (${d.cast.length})</button>
        <button class=${tab === "pool" ? "on" : ""} onClick=${() => setTab("pool")}>NPC pool (${d.pool.length})</button>
      </span>
      <input placeholder="Find a character" value=${q} onInput=${e => setQ(e.target.value)} />
      ${tab === "cast" ? html`<label class="muted"><input type="checkbox" checked=${profiles}
        onChange=${e => { setProfiles(e.target.checked); localStorage.setItem(SPOIL_KEY, e.target.checked ? "1" : "0"); }} /> show game profiles (spoilers)</label>` : ""}
    </div>
    ${tab === "cast"
      ? html`<div class="castgrid">${d.cast.filter(c => m(c.name + " " + c.also.join(" "))).map(c => html`<${CastCard} key=${c.name} c=${c} profiles=${profiles} onUsed=${load} />`)}</div>`
      : html`<${Pool} pool=${d.pool.filter(p => m(p.speaker + " " + p.voice))} />`}
  </div>`;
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
      <h3>${c.name} <small class="muted">${c.lines} lines${c.also.length ? " · also voices " + c.also.join(", ") : ""}</small></h3>
      ${profiles && c.profile ? html`<p class="prof">${c.profile}</p>` : ""}
      <p class="small muted">${c.description}</p>
      <div class="crow">
        <input class="ctext" value=${text} onInput=${e => setText(e.target.value)} title="What every version says in CosyVoice" />
        <button onClick=${tryAll} title="Two CosyVoice 3 takes of every version saying this">Try all versions</button>
      </div>
      ${msg ? html`<div class="bad small">${msg}</div>` : ""}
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
    <thead><tr><th>Speaker</th><th>Lines</th><th>Voice</th><th>Why</th><th></th></tr></thead>
    <tbody>${pool.map(p => {
      const key = "ref:" + p.speaker;
      return html`<tr>
        <td class="nm">${p.speaker}</td><td>${p.lines}</td><td><code>${p.voice}</code></td><td class="muted small">${p.why}</td>
        <td>${p.playable ? html`<button class=${isPlaying(key) ? "playing" : ""} onClick=${() => play(key, "/audio/ref/" + encodeURIComponent(p.speaker))}>▶</button>` : ""}</td>
      </tr>`;
    })}</tbody>
  </table>
  <p class="muted small">To change an NPC's voice, tell Claude: the pool voices are pitch and pace variants that need regenerating (tools/npc_voices.py).</p>`;
}
