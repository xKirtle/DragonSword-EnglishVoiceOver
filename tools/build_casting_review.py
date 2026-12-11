"""Build review/casting/index.html: pick a voice for each remaining character and each minor-NPC voice.

  python -I tools/build_casting_review.py
Reads: voices/cast.json, voices/_cast2/c, voices/_pool/c (designed takes), voices/npc_pool.json,
       work/gate_cast2.txt + work/gate_pool.txt (voice_similarity.py --gate output), review/cast_mini portraits.
Choices autosave through tools/review_server.py to review/choices/casting.json and npc_pool.json.
"""
import csv, glob, html, json, os, re, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vo_batch as vb

R = vb.p(vb.ROOT, "review"); OUT = vb.p(R, "casting"); AUD = vb.p(OUT, "audio")
os.makedirs(AUD, exist_ok=True)
E = html.escape
DONE = {"Lute", "Ropie", "Johnny", "Castella", "Aria"}
POOL = ["M_young", "M_adult", "M_gruff", "M_old", "W_young", "W_adult", "W_old", "Child", "Sinister"]


def gate(name):
    g = {}
    f = vb.p(vb.WORK, name)
    if os.path.exists(f):
        for line in open(f, encoding="utf-8"):
            m = re.match(r"(TOO CLOSE|AIRY|PASS)\s+max ([\d.]+) \(([^)]*)\)\s+clarity\s+([\d.-]+) dB\s+(\S+)", line.strip())
            if m:
                g[m[5]] = dict(verdict=m[1], sim=float(m[2]), near=m[3], hnr=float(m[4]))
    return g


def take_cell(path, g, radio, checked):
    name = os.path.basename(path); shutil.copyfile(path, vb.p(AUD, name))
    x = g.get(name, {})
    cls, info = "", "not checked"
    if x:
        band = "distinct" if x["sim"] <= 0.55 else "similar" if x["sim"] <= TOO_CLOSE else "too close"
        cls = {"distinct": "ok", "similar": "warn", "too close": "bad"}[band]
        info = f'{band} &middot; nearest: {E(x["near"])} {x["sim"]:.2f} &middot; clarity {x["hnr"]:.1f} dB{" (airy)" if x["hnr"] < 6 else ""}'
    return (f'<label class="take {cls}"><input type=radio name="{E(radio)}" value="{E(name)}"{" checked" if checked else ""}>'
            f'<audio controls preload=none src="audio/{E(name)}"></audio><span class=dim>take {name.rsplit("_s", 1)[1][:-4]} &middot; {info}</span></label>')


g_main, g_pool = gate("gate_cast2.txt"), gate("gate_pool.txt")
g_pool.update(gate("gate_villains.txt"))

# the voices already settled, to compare against (sticky header)
settled = []
for f in sorted(glob.glob(vb.p(vb.ROOT, "voices", "*", "voice.json"))):
    v = json.load(open(f, encoding="utf-8"))
    name = "cast_" + v["character"] + ".wav"
    shutil.copyfile(os.path.join(os.path.dirname(f), v["generation"]["speaker"]), vb.p(AUD, name))
    settled.append((v["character"], name))
for f in sorted(glob.glob(vb.p(vb.ROOT, "voices", "_reserve", "*.wav"))):
    name = "cast_reserve_" + os.path.basename(f); shutil.copyfile(f, vb.p(AUD, name))
    settled.append(("Reserved (first Aria)", name))
settled_html = "".join(f'<span class=cv><b>{E(n)}</b><audio controls preload=none src="audio/{E(a)}"></audio></span>' for n, a in settled)
cast = json.load(open(vb.p(vb.ROOT, "voices", "cast.json"), encoding="utf-8"))
spec = json.load(open(vb.p(vb.ROOT, "voices", "_cast2_spec.json"), encoding="utf-8"))["candidates"]
pspec = json.load(open(vb.p(vb.ROOT, "voices", "_pool_spec.json"), encoding="utf-8"))["candidates"]

TOO_CLOSE = 0.75   # the user judged a 0.73 pair (Castella deep take 2 vs the reserved voice) as distinct enough
def rank(f, g):     # distinct/similar before too close, then clearer first
    x = g.get(os.path.basename(f))
    return (3, 0) if not x else (x["sim"] > TOO_CLOSE, x["sim"] > 0.55, -x["hnr"])
main_rows = []
for c in sorted((c for c in cast if c["name"] not in DONE), key=lambda c: tuple(c["first"])):
    key = c["name"].replace(" ", "_")
    takes = sorted(glob.glob(vb.p(vb.ROOT, "voices", "_cast2", "c", key + "_s*.wav")), key=lambda f: rank(f, g_main))
    if not takes:
        continue
    por = c.get("portrait") and vb.p(R, "cast_mini", c["portrait"] + ".png")
    img = f'<img src="../cast_mini/{E(c["portrait"])}.png">' if por and os.path.exists(por) else '<div class=noimg>no portrait</div>'
    cells = "".join(take_cell(f, g_main, "c:" + c["name"], i == 0) for i, f in enumerate(takes))
    extra = ""
    if c["name"] in ("Lyn", "Anne"):
        shutil.copyfile(vb.p(vb.ROOT, "voices", "_reserve", "mature_dry_alto.wav"), vb.p(AUD, "reserve_mature_dry_alto.wav"))
        extra = ('<label class="take"><input type=radio name="c:' + E(c["name"]) + '" value="reserve:mature_dry_alto">'
                 '<audio controls preload=none src="audio/reserve_mature_dry_alto.wav"></audio><span class=dim>the reserved mature voice (first Aria)</span></label>')
    redo = f'<label class=take><input type=radio name="c:{E(c["name"])}" value="redo">none of these &mdash; redesign</label>'
    main_rows.append(f'<tr class=char data-name="{E(c["name"])}"><td class=por>{img}<b>{E(c["name"])}</b><div class=dim>{c["lines"]} lines &middot; ch {c["first"][1]}</div></td>'
                     f'<td class=desc><div>{E(spec[key]["desc"])}</div><div class=dim>&ldquo;{E(spec[key]["text"])}&rdquo;</div>'
                     f'<details><summary class=dim>profile</summary><div class=dim>{E(c.get("profile") or "")}</div></details></td>'
                     f'<td class=takes>{cells}{extra}{redo}<input class=note placeholder="notes (optional)"></td></tr>')

# own voices for the two big minor characters + the pool
own_rows, pool_rows = [], []
vspec = json.load(open(vb.p(vb.ROOT, "voices", "_villains", "spec.json"), encoding="utf-8"))["candidates"]
OWN = {"Modan": "_pool", "Barduk": "_pool", "Ursula": "_villains", "Gauron": "_villains"}
pspec.update({k: v for k, v in vspec.items()})
for key, folder in OWN.items():
    takes = sorted(glob.glob(vb.p(vb.ROOT, "voices", folder, "c", key + "_s*.wav")), key=lambda f: rank(f, g_pool))
    cells = "".join(take_cell(f, g_pool, "c:" + key, i == 0) for i, f in enumerate(takes))
    own_rows.append(f'<tr class=char data-name="{key}"><td class=por><b>{key}</b></td><td class=desc><div>{E(pspec[key]["desc"])}</div>'
                    f'<div class=dim>&ldquo;{E(pspec[key]["text"])}&rdquo;</div></td><td class=takes>{cells}'
                    f'<label class=take><input type=radio name="c:{key}" value="redo">none of these &mdash; redesign</label><input class=note placeholder="notes (optional)"></td></tr>')
for key in POOL:
    takes = sorted(glob.glob(vb.p(vb.ROOT, "voices", "_pool", "c", key + "_s*.wav")), key=lambda f: rank(f, g_pool))
    cells = "".join(take_cell(f, g_pool, "c:pool:" + key, i == 0) for i, f in enumerate(takes))
    pool_rows.append(f'<tr class=char data-name="pool:{key}"><td class=por><b>{key}</b></td><td class=desc><div>{E(pspec[key]["desc"])}</div></td>'
                     f'<td class=takes>{cells}<label class=take><input type=radio name="c:pool:{key}" value="redo">none of these &mdash; redesign</label>'
                     f'<input class=note placeholder="notes (optional)"></td></tr>')

# minor speakers: who gets which voice, with a Korean sample to judge by
npc = json.load(open(vb.p(vb.ROOT, "voices", "npc_pool.json"), encoding="utf-8"))
ko_of = {}
for r in csv.DictReader(open(vb.p(vb.ROOT, "voiced_lines.csv"), encoding="utf-8-sig")):
    v = r["voice"].removeprefix("DS/Content/")
    if r["speaker"] in npc and r["speaker"] not in ko_of and vb.has_words(vb.clean_text(r["en"])) \
            and os.path.exists(vb.p(vb.WORK, "ko", v + ".wav")):
        ko_of[r["speaker"]] = (v, vb.clean_text(r["en"]))
choices = ["pool:" + k for k in POOL] + ["own:" + k for k in OWN] + ["crowd"] + \
          ["cast:" + c["name"] for c in cast] + ["keep"]
spk_rows = []
for s, x in npc.items():
    ko = ""
    if s in ko_of:
        name = ko_of[s][0].split("/")[-1] + ".wav"; shutil.copyfile(vb.p(vb.WORK, "ko", ko_of[s][0] + ".wav"), vb.p(AUD, "ko_" + name))
        ko = f'<audio controls preload=none src="audio/ko_{E(name)}"></audio><div class=dim>&ldquo;{E(ko_of[s][1][:120])}&rdquo;</div>'
    opts = "".join(f'<option{" selected" if o == x["voice"] else ""}>{E(o)}</option>' for o in choices)
    spk_rows.append(f'<tr class=spk data-name="{E(s)}"><td><b>{E(s)}</b><div class=dim>{x["lines"]} lines</div></td><td>{ko}</td>'
                    f'<td><select>{opts}</select><div class=dim>{E(x["why"])}</div></td></tr>')

page = f"""<!DOCTYPE html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Casting review</title><style>
body{{font:14px/1.45 system-ui,sans-serif;margin:0;color:#222;background:#fafafa}}
header{{position:sticky;top:0;background:#fff;border-bottom:1px solid #ddd;padding:12px 20px;z-index:2}}
h1{{font-size:18px;margin:0 0 4px}} h2{{font-size:16px;margin:24px 20px 8px}} p{{margin:0;color:#555;max-width:100ch}} #status{{font-weight:600;margin-left:8px}}
table{{border-collapse:collapse;width:100%;background:#fff}} td{{border-bottom:1px solid #e6e6e6;padding:10px;vertical-align:top}}
.por{{width:130px}} .por img{{width:110px;border-radius:6px;display:block;margin-bottom:4px}} .noimg{{width:110px;height:60px;background:#eee;color:#999;font-size:12px;display:flex;align-items:center;justify-content:center;border-radius:6px}}
.desc{{max-width:420px}} .dim{{color:#777;font-size:12.5px}} .take{{display:flex;align-items:center;gap:8px;margin:3px 0}}
audio{{width:230px;height:32px}} .ok .dim{{color:#1a7f37}} .warn .dim{{color:#9a6700}} .bad .dim{{color:#c62828}} .note{{width:280px;margin-top:6px}}
.settled{{display:flex;flex-wrap:wrap;gap:6px 14px;align-items:center;margin-top:8px}} .cv{{display:inline-flex;align-items:center;gap:4px}} .cv audio{{width:150px;height:28px}}
</style></head><body><header><h1>Casting review</h1>
<p>Pick a take per character. The first take is my suggestion. Takes are sorted best-first: <span style=color:#1a7f37>distinct</span> from everyone cast
(similarity under 0.55), <span style=color:#9a6700>similar</span> (0.55&ndash;0.75; you judged Castella vs the reserved voice at 0.73 as fine),
<span style=color:#c62828>too close</span> (over 0.75), then clearest first (airy = clarity under 6 dB). The checks are a guard, your ear decides. Each candidate speaks one of their own lines.
Choices save automatically to this PC and reload when you reopen the page:<span id=status></span></p>
<div class=settled><span class=dim>Already cast:</span>{settled_html}</div></header>
<h2>Main characters ({len(main_rows)})</h2><table>{"".join(main_rows)}</table>
<h2>Minor characters with their own voice</h2><table>{"".join(own_rows)}</table>
<h2>Minor-NPC voice pool</h2><table>{"".join(pool_rows)}</table>
<h2>Who uses which voice ({len(spk_rows)} minor speakers)</h2>
<p style="margin:0 20px 8px">My guesses from the game's character models and names; "check" marks the uncertain ones. <b>keep</b> leaves the Korean voice.</p>
<table>{"".join(spk_rows)}</table>
<script>
const st=document.getElementById('status');let t;
function collect(){{const c={{}},n={{}};
  document.querySelectorAll('tr.char').forEach(tr=>{{const r=tr.querySelector('input[type=radio]:checked');const note=tr.querySelector('.note').value.trim();
    c[tr.dataset.name]={{take:r?r.value:'',note}};}});
  document.querySelectorAll('tr.spk').forEach(tr=>n[tr.dataset.name]=tr.querySelector('select').value);return [c,n];}}
function post(name,body){{return fetch('/save/'+name,{{method:'POST',headers:{{'Content-Type':'application/json'}},body:JSON.stringify(body)}});}}
function save(){{clearTimeout(t);st.textContent=' saving…';t=setTimeout(()=>{{const [c,n]=collect();
  Promise.all([post('casting',c),post('npc_pool',n)]).then(rs=>st.textContent=rs.every(r=>r.ok)?' saved '+new Date().toLocaleTimeString():' SAVE FAILED')
  .catch(()=>st.textContent=' SAVE FAILED (server not reachable)');}},400);}}
document.addEventListener('change',save); document.addEventListener('input',e=>{{if(e.target.classList.contains('note'))save();}});
Promise.all(['casting','npc_pool'].map(n=>fetch('/choices/'+n+'.json',{{cache:'no-store'}}).then(r=>r.ok?r.json():null).catch(()=>null)))
.then(([c,n])=>{{if(c){{document.querySelectorAll('tr.char').forEach(tr=>{{const v=c.choices[tr.dataset.name];if(!v)return;
    tr.querySelectorAll('input[type=radio]').forEach(x=>x.checked=x.value===v.take);tr.querySelector('.note').value=v.note||'';}});st.textContent=' last saved '+c.saved;}}
  if(n){{document.querySelectorAll('tr.spk').forEach(tr=>{{const v=n.choices[tr.dataset.name];if(v)tr.querySelector('select').value=v;}});}}}});
</script></body></html>"""
open(vb.p(OUT, "index.html"), "w", encoding="utf-8").write(page)
print(f"casting page: {len(main_rows)} characters, {len(own_rows)} own, {len(pool_rows)} pool voices, {len(spk_rows)} speakers")
