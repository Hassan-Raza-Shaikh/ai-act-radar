"""AI Act Radar web app (bonus).

Run:
    uvicorn app.main:app --reload            # uses out/kg-inferred.ttl
    ARA_SPARQL=http://localhost:7200/repositories/ara uvicorn app.main:app   # uses GraphDB
"""
from __future__ import annotations

from dataclasses import asdict
from html import escape

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import checker, graphview, kg, trace

app = FastAPI(title="AI Act Radar", version="1.1")
STATIC = kg.ROOT / "app" / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")
ARA = "http://example.org/ara/model/"

CSS = """
:root{--ink:#1b2230;--panel:#222b3b;--panel-2:#2a3446;--rule:#34405580;--paper:#ece7dc;--muted:#94a0b4;
  --trace:#f2b544;--found:#5ee0b0;--fail:#ef5b5b;--unknown:#9aa6bd;
  --serif:"Iowan Old Style","Palatino Linotype",Palatino,"Book Antiqua",Georgia,serif;
  --sans:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",sans-serif}
*{box-sizing:border-box}
body{margin:0;font:15px/1.55 var(--sans);color:var(--paper);background:var(--ink)}
header{padding:18px 32px;display:flex;gap:26px;align-items:baseline;border-bottom:1px solid var(--rule)}
header b{font:600 21px var(--serif)}
header a{color:var(--muted);text-decoration:none}header a:hover,header a[aria-current]{color:var(--paper)}
main{max-width:860px;margin:36px auto 60px;padding:0 24px}
h1,h2{font-family:var(--serif);font-weight:600;line-height:1.2}
h1{font-size:34px;margin:0 0 6px}h2{font-size:24px;margin:0 0 4px}
.lede{font:400 22px/1.4 var(--serif);margin:0 0 26px;max-width:44ch}
.lede em{font-style:normal;color:var(--trace)}
section{border-top:1px solid var(--rule);padding:22px 0}
input,textarea{width:100%;padding:11px 12px;background:var(--panel);color:var(--paper);border:1px solid #3a465c;border-radius:6px;font:inherit}
input:focus,textarea:focus,button:focus-visible,a:focus-visible{outline:2px solid var(--trace);outline-offset:2px}
textarea{min-height:140px}
button{background:var(--trace);color:var(--ink);border:0;border-radius:6px;padding:10px 18px;font:600 15px var(--sans);cursor:pointer}
table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
td,th{padding:8px 10px 8px 0;border-bottom:1px solid var(--rule);text-align:left;vertical-align:top}
th{color:var(--muted);font-weight:400;width:32%}
.tag{display:inline-block;padding:1px 9px;border-radius:999px;font-size:13px;margin:2px 6px 2px 0;border:1px solid #4a566d;color:var(--paper)}
.tag.risk{border-color:var(--fail);color:var(--fail)}.tag.open{border-color:var(--found);color:var(--found)}
.v-supported{color:var(--found);font-weight:600}.v-contradicted{color:var(--fail);font-weight:600}.v-not{color:var(--unknown);font-weight:600}
.muted{color:var(--muted)}
a{color:var(--paper);text-decoration-color:var(--trace);text-underline-offset:3px}
.results td:first-child a{text-decoration:none}.results td:first-child a:hover{text-decoration:underline}
.links{display:flex;gap:18px;margin:6px 0 18px}
@media (max-width:640px){header{flex-wrap:wrap;gap:14px;padding:16px 20px}h1{font-size:28px}.lede{font-size:19px}}
"""


def page(title: str, body: str, here: str = "") -> HTMLResponse:
    nav = "".join(f'<a href="{h}"{" aria-current=page" if h == here else ""}>{t}</a>'
                  for h, t in (("/", "Model lookup"), ("/graph", "Graph"), ("/checker", "Answer checker"), ("/docs", "API")))
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)} · AI Act Radar</title>
<style>{CSS}</style></head><body><header><b>AI Act Radar</b>{nav}</header><main>{body}</main></body></html>""")


def fmt_num(x, unit=""):
    if x is None:
        return '<span class="muted">not reported</span>'
    for u, v in (("T", 1e12), ("B", 1e9), ("M", 1e6), ("k", 1e3)):
        if abs(x) >= v and x < 1e15:
            return f"{x / v:.3g}{u}{unit}"
    return f"{x:.3g}{unit}"


# ---------------------------------------------------------------- HTML pages

@app.get("/", response_class=HTMLResponse)
def home(q: str = ""):
    s = kg.stats()
    lede = (f"<p class='lede'>Of {s.get('AIModel', 0):,} AI models in the graph, the reasoner finds "
            f"<em>{s.get('SystemicRiskModel', 0)}</em> presumed to carry systemic risk under the EU AI Act, "
            f"{s.get('OpenFrontierModel', 0)} of them with open weights, and {s.get('ExportExposedModel', 0)} models "
            f"trained on US export-controlled chips.</p>")
    results = ""
    if q:
        rows = kg.search(q)
        results = "<section><table class='results'>" + "".join(
            f"<tr><td><a href='/model/{escape(r['slug'])}'>{escape(r['name'])}</a></td><td class='muted'>{r['date'] or ''}</td>"
            f"<td>{fmt_num(r['compute'], ' FLOP') if r['compute'] else ''}</td></tr>" for r in rows) + "</table>" \
            + ("" if rows else "<p class='muted'>No model matches. Try part of the name, such as Llama or Qwen.</p>") + "</section>"
    return page("Model lookup", f"""<h1>Look up a model</h1>{lede}
<form role="search"><label class="muted" for="q">Model name</label><input id="q" name="q" placeholder="Llama, GPT-4, Qwen" value="{escape(q)}" autofocus></form>{results}""", "/")


@app.get("/model/{slug}", response_class=HTMLResponse)
def model_page(slug: str):
    f = kg.model(ARA + slug)
    if not f:
        raise HTTPException(404, "No such model")
    tags = "".join(f'<span class="tag {"risk" if c in ("SystemicRiskModel", "OpenFrontierModel", "ExportExposedModel") else "open" if c == "OpenModel" else ""}">{c}</span>' for c in f.classes)
    devs = ", ".join(f"{escape(d['name'])}" + (f" <span class='muted'>({escape(d['country'])})</span>" if d["country"] else "") for d in f.developers)
    rows = [
        ("Developed by", devs or '<span class="muted">not reported</span>'),
        ("Published", f.date or '<span class="muted">not reported</span>'),
        ("Access", escape(f.access) if f.access else '<span class="muted">not reported</span>'),
        ("Parameters", fmt_num(f.params)),
        ("Training compute", (f"{f.compute:.2e} FLOP" + (f" <span class='muted'>({escape(f.confidence)})</span>" if f.confidence else "")) if f.compute else fmt_num(None)),
        ("Training hardware", (escape(", ".join(f.hardware)) + (f" × {f.hw_qty:,}" if f.hw_qty else "")) if f.hardware else fmt_num(None)),
        ("Training time", fmt_num(f.hours, " h")),
        ("Training cost (2023 USD)", ("$" + fmt_num(f.cost)) if f.cost else fmt_num(None)),
        ("Power draw", fmt_num(f.power, "W")),
        ("Base model", escape(f.base) if f.base else "none"),
        ("Derived from (transitive)", escape(", ".join(f.lineage)) or "none"),
        ("Models derived from it", escape(", ".join(f.derived[:30])) or "none"),
        ("Subject to", escape("; ".join(f.regulations)) or "none"),
        ("Linked data", " ".join(f"<a href='{escape(l)}'>{escape(l.split('/')[-1])}</a>" for l in f.links) or "none"),
        ("Reference", f"<a href='{escape(f.paper)}'>{escape(f.paper)}</a>" if f.paper else "—"),
    ]
    body = "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in rows)
    links = (f"<div class='links'><a href='/graph?model={escape(slug)}'>See it in the graph</a>"
             f"<a href='/graph?model={escape(slug)}&amp;rule=systemic'>Watch the systemic-risk check</a></div>")
    return page(f.name, f"<h1>{escape(f.name)}</h1>{links}<div>{tags or '<span class=muted>No inferred classes</span>'}</div>"
                f"<p class='muted'>The HermiT reasoner put the model in these classes; none of them is stored in the source data.</p>"
                f"<section><table>{body}</table></section>")


@app.get("/checker", response_class=HTMLResponse)
def checker_page():
    return page("Answer checker", """<h1>Check a chatbot's answer</h1>
<p class="lede">Paste what a chatbot said about an AI model. Each claim is checked against the knowledge graph.</p>
<label class="muted" for="model">Model name (optional, otherwise found in the text)</label>
<input id="model"><br><br><label class="muted" for="text">The chatbot's answer</label>
<textarea id="text">Llama 3.1-405B was developed by Meta AI and released in July 2024. It has 405 billion parameters, was trained with about 3.8 x 10^25 FLOPs on NVIDIA H100 GPUs, and its weights are openly available. It is not a systemic-risk model under the EU AI Act.</textarea><br><br>
<button onclick="run()">Check claims</button><div id="out"></div>
<script>
async function run(){
  const r = await fetch('/api/check',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({text:document.getElementById('text').value, model:document.getElementById('model').value||null})});
  const d = await r.json(); const o = document.getElementById('out');
  if(!d.model){o.innerHTML='<section>'+d.error+'</section>';return;}
  const cls = v => v==='supported'?'v-supported':v==='contradicted'?'v-contradicted':'v-not';
  const esc = s => String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  o.innerHTML = '<section><b>'+esc(d.model)+'</b> <span class="muted">· '+d.summary.supported+' supported, '+d.summary.contradicted+
   ' contradicted, '+d.summary['not in graph']+' not in graph · extractor: '+d.extractor+'</span><table><tr><th>Claim</th><th>Said</th><th>Verdict</th><th>Graph</th></tr>'+
   d.verdicts.map(v=>'<tr><td>'+esc(v.kind)+'</td><td>'+esc(v.claimed)+'</td><td class="'+cls(v.verdict)+'">'+esc(v.verdict)+
   '</td><td>'+esc(v.graph_value||'—')+'<div class="muted">'+esc(v.note)+'</div></td></tr>').join('')+'</table></div>';
}
</script>""", "/checker")


# ---------------------------------------------------------------- JSON API

class CheckRequest(BaseModel):
    text: str
    model: str | None = None


@app.get("/api/search")
def api_search(q: str = Query(..., min_length=1)):
    return kg.search(q)


@app.get("/api/model/{slug}")
def api_model(slug: str):
    f = kg.model(ARA + slug)
    if not f:
        raise HTTPException(404, "No such model")
    return asdict(f)


@app.get("/api/stats")
def api_stats():
    return kg.stats()


@app.post("/api/check")
def api_check(req: CheckRequest):
    return checker.check(req.text, req.model)


# ---------------------------------------------------------------- graph view

@app.get("/graph", include_in_schema=False)
def graph_page():
    return FileResponse(STATIC / "graph.html")


@app.get("/api/graph/frontier")
def api_graph_frontier(classes: bool = True):
    return graphview.frontier_view(show_classes=classes)


@app.get("/api/graph/model/{slug}")
def api_graph_model(slug: str, classes: bool = True, minor: bool = False):
    g = graphview.model_view(graphview.model_iri(slug), show_classes=classes, minor=minor)
    if g is None:
        raise HTTPException(404, "No such model")
    return g


@app.get("/api/graph/expand")
def api_graph_expand(iri: str, classes: bool = True, minor: bool = False):
    return graphview.expand(iri, show_classes=classes, minor=minor)


@app.get("/api/graph/search")
def api_graph_search(q: str = Query(..., min_length=1), kind: str | None = None):
    hits = graphview.search_nodes(q, limit=40 if kind else 12)
    return [h for h in hits if kind is None or h["kind"] == kind][:12]


@app.get("/api/trace/path")
def api_trace_path(a: str, b: str, hops: int = Query(4, ge=1, le=6)):
    ix = graphview.index()
    if a not in ix.kind or b not in ix.kind:
        raise HTTPException(404, "Both ends must be nodes of the graph")
    return trace.path(a, b, hops)


@app.get("/api/trace/rules")
def api_trace_rules():
    return trace.RULES


@app.get("/api/trace/rule/{slug}")
def api_trace_rule(slug: str, rule: str = "systemic"):
    t = trace.rule(graphview.model_iri(slug), rule)
    if t is None:
        raise HTTPException(404, "Unknown model or rule")
    return t
