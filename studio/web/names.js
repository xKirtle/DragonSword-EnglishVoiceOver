// Names view: the pronunciation roll call. Lute says every name in a short sentence; mark the wrong ones,
// try respellings, and save the one that sounds right to voices/pronounce_cosy.csv (CosyVoice uses it everywhere).
import { html, useState } from "./vendor/preact-htm.js";
import { S, useStore, takesOf, genName, saveSay, play, isPlaying, takeUrl, markSeen } from "./store.js";

const OK_KEY = "studio.namesOk";

export function NamesView() {
  useStore();
  const [ok, setOk] = useState(() => JSON.parse(localStorage.getItem(OK_KEY) || "{}"));   // name -> "ok" | "wrong"
  const [show, setShow] = useState("all");
  const mark = (name, v) => { const o = {...ok, [name]: ok[name] === v ? undefined : v}; setOk(o); localStorage.setItem(OK_KEY, JSON.stringify(o)); };
  const missing = S.names.filter(n => !takesOf("name:" + n.name).length);
  const shown = S.names.filter(n => show === "all" || (show === "todo" ? !ok[n.name] : ok[n.name] === "wrong"));
  const counts = {ok: Object.values(ok).filter(v => v === "ok").length, wrong: Object.values(ok).filter(v => v === "wrong").length};
  return html`<div class="page names">
    <div class="namesbar">
      <b>Pronunciation</b>
      <span class="muted">Lute says each name in “Have you met …?”. Play it, mark it, and for a wrong one type how it should be spelled for the voice, then Try.
        Save keeps that spelling for every CosyVoice line.</span>
      <span class="chips">${[["all", "All"], ["todo", "Not marked"], ["wrong", "Wrong"]].map(([k, t]) =>
        html`<button class=${show === k ? "on" : ""} onClick=${() => setShow(k)}>${t}</button>`)}</span>
      <span class="muted">${counts.ok} right · ${counts.wrong} wrong · ${S.names.length - counts.ok - counts.wrong} to check</span>
      ${missing.length ? html`<button class="primary" onClick=${() => missing.forEach(n => genName(n.name, n.say, 1))}>Generate ${missing.length} missing</button>` : ""}
    </div>
    <table class="ntable">
      <thead><tr><th>Name</th><th>Spelled for the voice</th><th>Takes (newest first)</th><th></th></tr></thead>
      <tbody>${shown.map(n => html`<${NameRow} key=${n.name} n=${n} mark=${ok[n.name]} onMark=${v => mark(n.name, v)} />`)}</tbody>
    </table>
  </div>`;
}

function NameRow({n, mark, onMark}) {
  const [say, setSay] = useState(n.say || n.name);
  const [msg, setMsg] = useState("");
  const takes = takesOf("name:" + n.name).filter(t => !t.hidden);
  const saved = (n.say || n.name) === say;
  const act = async f => { setMsg(""); try { await f(); } catch (e) { setMsg(e.message); } };
  return html`<tr class=${mark || ""}>
    <td class="nm">${n.name}${n.say ? html`<div class="muted small">saved as “${n.say}”</div>` : ""}</td>
    <td><input value=${say} onInput=${e => setSay(e.target.value)} onKeyDown=${e => e.key === "Enter" && act(() => genName(n.name, say, 2))} />
      <button onClick=${() => act(() => genName(n.name, say, 2))} title="Make 2 takes with this spelling (Enter)">Try</button>
      <button disabled=${saved} onClick=${() => act(() => saveSay(n.name, say === n.name ? "" : say))} title="Use this spelling in every CosyVoice line">Save</button>
      ${msg ? html`<div class="bad small">${msg}</div>` : ""}</td>
    <td class="ntakes">${takes.slice(0, 6).map(t => {
      const busy = ["queued", "generating", "scoring"].includes(t.status);
      return html`<span class="nt" title=${t.heard ? "Whisper heard: " + t.heard : t.status}>
        <button disabled=${t.status !== "ready"} class=${isPlaying("take:" + t.id) ? "playing" : ""}
          onClick=${() => { play("take:" + t.id, takeUrl(t.id)); markSeen(t.id); }}>▶ ${t.label}</button>
        ${busy ? html`<small class="muted">${t.status}…</small>` : t.heard ? html`<small class="muted">${t.heard.replace(/^have you met\s*/i, "")}</small>` : ""}
      </span>`;
    })}${!takes.length ? html`<span class="muted small">no takes yet</span>` : ""}</td>
    <td class="nmark">
      <button class=${"okb " + (mark === "ok" ? "on" : "")} onClick=${() => onMark("ok")}>✓ right</button>
      <button class=${"badb " + (mark === "wrong" ? "on" : "")} onClick=${() => onMark("wrong")}>✗ wrong</button>
    </td>
  </tr>`;
}
