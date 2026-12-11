"""Build review/wordless/index.html: every wordless line with context, the Korean clip and a reaction choice.

  python -I tools/build_wordless_review.py      (run tools/reaction_context.py first)
Choices autosave through tools/review_server.py to review/choices/wordless.json.
"""
import csv, html, json, os, shutil, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import vo_batch as vb

OUT = vb.p(vb.ROOT, "review", "wordless")
OPTIONS = ["(silent)", "Hmm...", "Haah...", "Hm?", "Oh!", "Uh...", "(keep Korean)"]

ctx = json.load(open(vb.p(vb.WORK, "wordless_ctx.json"), encoding="utf-8"))
rf = vb.p(vb.ROOT, "voices", "reactions.csv")
picks = {r["voice"]: r["text"] for r in csv.DictReader(open(rf, encoding="utf-8"))}
saved = vb.p(vb.ROOT, "review", "choices", "wordless.json")
saved = json.load(open(saved, encoding="utf-8"))["choices"] if os.path.exists(saved) else {}
fix = lambda t: t.replace("�", "…")
os.makedirs(vb.p(OUT, "ko"), exist_ok=True)

rows = []
for i, x in enumerate(c for c in ctx if vb.clean_text(c["en"])):   # empty-text lines are real Korean speech: skipped
    name = x["voice"].split("/")[-1]
    shutil.copyfile(vb.p(vb.WORK, "ko", x["voice"] + ".wav"), vb.p(OUT, "ko", name + ".wav"))
    rule = picks.get(x["voice"]) or vb.reaction_text(x["voice"], x["en"], {}) or "(keep Korean)"
    choice = saved.get(x["voice"], rule)
    short = x["sound_s"] is not None and x["sound_s"] < vb.MIN_EMO_ACTIVE
    ctxh = "".join(f"<div class=dim>{html.escape(fix(b))}</div>" for b in x["before"]) + \
        f"<div class=me>{html.escape(x['speaker'])}: {html.escape(fix(x['en']))}</div>" + \
        "".join(f"<div class=dim>{html.escape(fix(a))}</div>" for a in x["after"])
    opts = "".join(f'<label><input type=radio name="r{i}" value="{html.escape(o)}"{" checked" if o == choice else ""}>{html.escape(o)}</label>'
                   for o in OPTIONS)
    custom = "" if choice in OPTIONS else html.escape(choice)
    rows.append(f'<tr data-voice="{html.escape(x["voice"])}" data-speaker="{html.escape(x["speaker"])}"><td class=n>{i + 1}</td>'
                f'<td class=ctx>{ctxh}</td><td><audio controls preload=none src="ko/{html.escape(name)}.wav"></audio>'
                f'<div class=dim>{x["sound_s"]}s of sound{" &middot; <b>short</b>" if short else ""}</div></td>'
                f'<td class=opts>{opts}<input class=custom placeholder="other text" value="{custom}"></td></tr>')

speakers = sorted({x["speaker"] for x in ctx})
page = f"""<!DOCTYPE html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Wordless lines review</title><style>
body{{font:14px/1.45 system-ui,sans-serif;margin:0;color:#222;background:#fafafa}}
header{{position:sticky;top:0;background:#fff;border-bottom:1px solid #ddd;padding:12px 20px;z-index:2}}
h1{{font-size:18px;margin:0 0 4px}} p{{margin:0;color:#555;max-width:90ch}} #status{{font-weight:600;margin-left:8px}}
table{{border-collapse:collapse;width:100%;background:#fff}} td{{border-bottom:1px solid #e6e6e6;padding:8px 10px;vertical-align:top}}
.n{{color:#999;width:2.5em}} .ctx{{max-width:620px}} .ctx div{{margin:2px 0}} .dim{{color:#777;font-size:13px}}
.me{{font-weight:600;background:#fff6d6;padding:2px 6px;border-radius:4px;display:inline-block}}
audio{{width:200px;height:32px}} .opts label{{display:inline-block;margin:2px 10px 2px 0;white-space:nowrap}} .custom{{width:140px;margin-top:4px}}
select{{margin-left:8px}}
</style></head><body><header><h1>Wordless lines &mdash; {len(rows)} lines</h1>
<p>Pick what each "......" becomes in English. <b>(silent)</b> plays nothing; <b>(keep Korean)</b> keeps the original clip.
Defaults are the current rules (Lute's are the takes you already reviewed). "short" = under 0.25 s of sound in Korean.
Choices save automatically to this PC and reload when you reopen the page:<span id=status></span></p>
<p>Speaker: <select id=flt><option value="">all</option>{"".join(f"<option>{html.escape(s)}</option>" for s in speakers)}</select></p></header>
<table>{"".join(rows)}</table>
<script>
const st=document.getElementById('status');let t;
function collect(){{const o={{}};document.querySelectorAll('tr[data-voice]').forEach(tr=>{{
  const c=tr.querySelector('.custom').value.trim(); const r=tr.querySelector('input[type=radio]:checked');
  o[tr.dataset.voice]=c||(r?r.value:'');}});return o;}}
function save(){{clearTimeout(t);st.textContent=' saving…';t=setTimeout(()=>fetch('/save/wordless',{{method:'POST',
  headers:{{'Content-Type':'application/json'}},body:JSON.stringify(collect())}}).then(r=>{{st.textContent=r.ok?' saved '+new Date().toLocaleTimeString():' SAVE FAILED'}})
  .catch(()=>st.textContent=' SAVE FAILED (server not reachable)'),400);}}
document.addEventListener('change',e=>{{if(e.target.id==='flt')return;if(e.target.type==='radio'){{e.target.closest('tr').querySelector('.custom').value='';}}save();}});
document.addEventListener('input',e=>{{if(e.target.classList.contains('custom'))save();}});
function apply(ch){{document.querySelectorAll('tr[data-voice]').forEach(tr=>{{const v=ch[tr.dataset.voice];if(v===undefined)return;
  const r=[...tr.querySelectorAll('input[type=radio]')].find(x=>x.value===v);
  tr.querySelectorAll('input[type=radio]').forEach(x=>x.checked=(x===r)); tr.querySelector('.custom').value=r?'':v;}});}}
fetch('/choices/wordless.json',{{cache:'no-store'}}).then(r=>r.ok?r.json():null).then(j=>{{if(j){{apply(j.choices);
  st.textContent=' last saved '+j.saved;}}}}).catch(()=>{{}});
document.getElementById('flt').onchange=e=>{{const v=e.target.value;document.querySelectorAll('tr[data-voice]').forEach(tr=>
  tr.style.display=!v||tr.dataset.speaker===v?'':'none');}};
</script></body></html>"""
open(vb.p(OUT, "index.html"), "w", encoding="utf-8").write(page)
print(f"{len(rows)} lines -> {vb.p(OUT, 'index.html')}")
