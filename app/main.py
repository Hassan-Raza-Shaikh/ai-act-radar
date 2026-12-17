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

from . import checker, graphview, kg, ruler, trace

app = FastAPI(title="AI Act Radar", version="1.2")
STATIC = kg.ROOT / "app" / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")
ARA = "http://example.org/ara/model/"

FONT = "@font-face{font-family:'Inter var';src:url(/static/fonts/inter-var.woff2) format('woff2');font-weight:100 900;font-display:swap}"
CSS = FONT + """
:root{--paper:#fbfcfd;--grid:#e6ebf0;--ink:#1d2a35;--muted:#5f6b78;--rule:#cfd7e0;--dot:#9aa5b1;--red:#c8312b;
  --found:#17885a;--unknown:#6b7785;--sans:'Inter var',Inter,system-ui,sans-serif}
*{box-sizing:border-box}
body{margin:0;font:15px/1.55 var(--sans);color:var(--ink);background:var(--paper);
  background-image:linear-gradient(var(--grid) 1px,transparent 1px),linear-gradient(90deg,var(--grid) 1px,transparent 1px);
  background-size:24px 24px}
header{padding:16px 48px;display:flex;gap:26px;align-items:baseline;border-bottom:1.5px solid var(--ink);background:var(--paper)}
header b{font-weight:700;font-size:18px;letter-spacing:-.3px;margin-right:14px}
header a{color:var(--muted);text-decoration:none;font-size:14px}header a:hover{color:var(--ink)}header a[aria-current]{color:var(--ink);font-weight:600}
main{max-width:1180px;margin:0 auto;padding:30px 48px 64px}
h1{font-size:52px;line-height:1.02;font-weight:650;letter-spacing:-1.6px;margin:0 0 10px;font-variation-settings:'opsz' 32}
h2{font-size:20px;font-weight:600;letter-spacing:-.3px;margin:0 0 6px}
.lede{font-size:18px;line-height:1.5;margin:0 0 8px;max-width:64ch}
.lede em{font-style:normal;color:var(--red);font-weight:600}
.sheet{background:var(--paper)}
.ruler{display:block;width:100%;height:auto;font:13px var(--sans);fill:var(--ink);margin:6px 0 4px}
.ruler a circle{transition:r .12s}.ruler a:hover circle,.ruler a:focus circle{r:4.5;stroke:var(--ink);stroke-width:1}
.ruler .muted{fill:var(--muted)}
.strip{display:grid;grid-template-columns:repeat(4,1fr);border-top:1.5px solid var(--ink);background:var(--paper)}
.strip div{padding:12px 16px 14px 0}.strip span{display:block;font-size:12.5px;color:var(--muted)}.strip b{font-size:20px;font-weight:500;letter-spacing:-.2px}
section{border-top:1px solid var(--rule);padding:20px 0;background:var(--paper)}
input,textarea{width:100%;padding:11px 12px;background:#fff;color:var(--ink);border:1.5px solid var(--ink);border-radius:0;font:inherit}
input:focus,textarea:focus,button:focus-visible,a:focus-visible{outline:3px solid var(--red);outline-offset:2px}
textarea{min-height:130px}
label{display:block;font-size:13px;color:var(--muted);margin:0 0 4px}
button{background:var(--ink);color:var(--paper);border:0;border-radius:0;padding:11px 20px;font:600 15px var(--sans);cursor:pointer}
button:hover{background:#000}
table{width:100%;border-collapse:collapse}
td,th{padding:8px 12px 8px 0;border-bottom:1px solid var(--rule);text-align:left;vertical-align:top}
th{color:var(--muted);font-weight:400;width:30%}
.cls{display:flex;flex-wrap:wrap;gap:6px 18px;margin:4px 0 0;font-size:14px}
.cls span::before{content:'';display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--dot);margin-right:7px;vertical-align:1px}
.cls .risk::before{background:var(--red)}
.v-supported{color:var(--found);font-weight:600}.v-contradicted{color:var(--red);font-weight:600}.v-not{color:var(--unknown);font-weight:600}
.muted{color:var(--muted)}
a{color:var(--ink);text-decoration-color:var(--red);text-underline-offset:3px}
.links{display:flex;gap:20px;margin:10px 0 0;font-size:14px}
.search{display:grid;grid-template-columns:1fr auto;gap:0;max-width:560px;margin:18px 0 6px}
.results td:first-child a{text-decoration:none;font-weight:500}.results td:first-child a:hover{text-decoration:underline}
.note{font-size:13px;color:var(--muted);margin:2px 0 0}
@media (max-width:760px){header{flex-wrap:wrap;gap:14px;padding:14px 20px}main{padding:22px 20px}h1{font-size:36px}.strip{grid-template-columns:1fr 1fr}}
"""


def page(title: str, body: str, here: str = "") -> HTMLResponse:
    nav = "".join(f'<a href="{h}"{" aria-current=page" if h == here else ""}>{t}</a>'
                  for h, t in (("/", "Models"), ("/graph", "Graph"), ("/checker", "Answer checker"), ("/docs", "API")))
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)} · AI Act Radar</title>
<link rel="preload" href="/static/fonts/inter-var.woff2" as="font" type="font/woff2" crossorigin>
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
    lede = (f"<p class='lede'>Each dot is one of the {len(ruler.models()):,} models whose training compute Epoch reports. "
            f"Past the red line the EU AI Act presumes systemic risk: the reasoner puts <em>{s.get('SystemicRiskModel', 0)} models</em> there, "
            f"{s.get('OpenFrontierModel', 0)} of them with open weights. Click any dot to open the model.</p>")
    results = ""
    if q:
        rows = kg.search(q)
        results = "<section><table class='results'>" + "".join(
            f"<tr><td><a href='/model/{escape(r['slug'])}'>{escape(r['name'])}</a></td><td class='muted'>{r['date'] or ''}</td>"
            f"<td>{ruler.fmt_flop(r['compute']) + ' FLOP' if r['compute'] else '<span class=muted>compute not reported</span>'}</td></tr>" for r in rows) + "</table>" \
            + ("" if rows else "<p class='muted'>No model matches. Try part of the name, such as Llama or Qwen.</p>") + "</section>"
    return page("Models", f"""<h1>Every notable AI model, by training compute</h1>{lede}
<div class="sheet">{ruler.draw()}</div>
<p class="note">{s.get('AIModel', 0) - len(ruler.models()):,} more models have no compute figure, so the reasoner cannot place them either side of the line.</p>
<form role="search" class="search"><input id="q" name="q" aria-label="Model name" placeholder="Find a model: Llama, GPT-4, Qwen" value="{escape(q)}"><button>Find</button></form>{results}""", "/")


def _lede(f) -> str:
    dev = f.developers[0]["name"] if f.developers else "An unknown developer"
    who = f"{escape(dev)}'s {escape(f.name)}"
    if f.compute is None:
        return (f"<p class='lede'>Epoch reports no training compute for {escape(f.name)}, so it cannot be placed on the ruler. "
                f"Under the open-world assumption its systemic-risk status is <em>unknown</em>, not cleared.</p>")
    ratio = f.compute / 1e25
    if ratio >= 1:
        rel = f"sits <em>{ratio:.1f} times past</em> the EU AI Act's compute line" if ratio >= 1.05 else "sits <em>right on</em> the EU AI Act's compute line"
        tail = ", so the reasoner presumes systemic risk."
    else:
        rel = (f"sits {1 / ratio:,.0f} times below the EU AI Act's compute line" if 1 / ratio >= 2
               else f"sits just below the EU AI Act's compute line ({ratio:.0%} of it)")
        tail = ", so it is outside the systemic-risk presumption."
    return f"<p class='lede'>{who} {rel}{tail}</p>"


@app.get("/model/{slug}", response_class=HTMLResponse)
def model_page(slug: str):
    f = kg.model(ARA + slug)
    if not f:
        raise HTTPException(404, "No such model")
    risky = {"SystemicRiskModel", "OpenFrontierModel", "ExportExposedModel"}
    cls = "".join(f'<span class="{"risk" if c in risky else ""}">{c}</span>' for c in f.classes)
    devs = ", ".join(f"{escape(d['name'])}" + (f" <span class='muted'>({escape(d['country'])})</span>" if d["country"] else "") for d in f.developers)
    nr = '<span class="muted">not reported</span>'
    strip = [
        ("Developer", escape(f.developers[0]["name"]) + (f", {escape(f.developers[0]['country'])}" if f.developers and f.developers[0]["country"] else "") if f.developers else nr),
        ("Released", f.date or nr),
        ("Trained on", (f"{f.hw_qty:,} × " if f.hw_qty else "") + escape(f.hardware[0].replace("NVIDIA ", "")) if f.hardware else nr),
        ("Training cost", ("$" + fmt_num(f.cost)) if f.cost else nr),
    ]
    rows = [
        ("Developed by", devs or nr),
        ("Access", escape(f.access) if f.access else nr),
        ("Parameters", fmt_num(f.params)),
        ("Training compute", (f"{ruler.fmt_flop(f.compute)} FLOP" + (f" <span class='muted'>(Epoch: {escape(f.confidence).lower()})</span>" if f.confidence else "")) if f.compute else nr),
        ("Training hardware", (escape(", ".join(f.hardware)) + (f" × {f.hw_qty:,}" if f.hw_qty else "")) if f.hardware else nr),
        ("Training time", fmt_num(f.hours, " h")),
        ("Power draw", fmt_num(f.power, "W")),
        ("Base model", escape(f.base) if f.base else "none"),
        ("Derived from (transitive)", escape(", ".join(f.lineage)) or "none"),
        ("Models derived from it", escape(", ".join(f.derived[:30])) or "none"),
        ("Subject to", escape("; ".join(f.regulations)) or "none"),
        ("Linked data", " ".join(f"<a href='{escape(l)}'>{escape(l.split('/')[-1])}</a>" for l in f.links) or "none"),
        ("Reference", f"<a href='{escape(f.paper)}'>{escape(f.paper)}</a>" if f.paper else "none"),
    ]
    links = (f"<div class='links'><a href='/graph?model={escape(slug)}'>See it in the graph</a>"
             f"<a href='/graph?model={escape(slug)}&amp;rule=systemic'>Watch the reasoner check it</a></div>")
    return page(f.name, f"<h1>{escape(f.name)}</h1>{_lede(f)}"
                f"<div class='sheet'>{ruler.draw(highlight=slug, compact=True)}</div>"
                f"<div class='strip'>" + "".join(f"<div><span>{k}</span><b>{v}</b></div>" for k, v in strip) + "</div>"
                f"<section><h2>What the reasoner inferred</h2><div class='cls'>{cls or '<span class=muted>No inferred classes</span>'}</div>"
                f"<p class='note'>None of these classes is stored in the source data; HermiT derived each one from the facts below.</p>{links}</section>"
                f"<section><table>{''.join(f'<tr><th>{k}</th><td>{v}</td></tr>' for k, v in rows)}</table></section>")


@app.get("/checker", response_class=HTMLResponse)
def checker_page():
    return page("Answer checker", """<h1>Check a chatbot's answer</h1>
<p class="lede">Paste what a chatbot said about an AI model. Each claim is checked against the knowledge graph, and a compute claim is put on the ruler next to the graph's figure.</p>
<label for="model">Model name (optional, otherwise found in the text)</label>
<input id="model"><br><br><label for="text">The chatbot's answer</label>
<textarea id="text">Llama 3.1-405B was developed by Meta AI and released in July 2024. It has 405 billion parameters, was trained with about 3.8 x 10^25 FLOPs on NVIDIA H100 GPUs, and its weights are openly available. It is not a systemic-risk model under the EU AI Act.</textarea><br><br>
<button onclick="run()">Check claims</button><div id="out"></div>
<script>
const esc = s => String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function run(){
  const r = await fetch('/api/check',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({text:document.getElementById('text').value, model:document.getElementById('model').value||null})});
  const d = await r.json(); const o = document.getElementById('out');
  if(!d.model){o.innerHTML='<section>'+esc(d.error)+'</section>';return;}
  const cls = v => v==='supported'?'v-supported':v==='contradicted'?'v-contradicted':'v-not';
  let html = '<section><h2>'+esc(d.model)+'</h2><p class="note">'+d.summary.supported+' supported, '+d.summary.contradicted+
   ' contradicted, '+d.summary['not in graph']+' not in graph. Claims read by '+(d.extractor==='claude'?'Claude':'the rule-based extractor')+'.</p><div id="rul"></div><table><tr><th>Claim</th><th>Said</th><th>Verdict</th><th>Graph</th></tr>'+
   d.verdicts.map(v=>'<tr><td>'+esc(v.kind.replace('_',' '))+'</td><td>'+esc(v.claimed)+'</td><td class="'+cls(v.verdict)+'">'+esc(v.verdict)+
   '</td><td>'+esc(v.graph_value||'none')+'<div class="muted">'+esc(v.note)+'</div></td></tr>').join('')+'</table></section>';
  o.innerHTML = html;
  const c = d.verdicts.find(v => v.kind==='compute');
  if(c && d.model_iri){
    const q = new URLSearchParams({model:d.model_iri.split('/').pop(), claim:parseFloat(c.claimed)});
    const rr = await fetch('/api/ruler?'+q); if(rr.ok) document.getElementById('rul').innerHTML = (await rr.json()).svg;
  }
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


@app.get("/api/ruler")
def api_ruler(model: str | None = None, claim: float | None = None):
    """The compute ruler as SVG, optionally with one model ringed and a claimed figure marked."""
    marks = [{"value": claim, "label": "The chatbot's claim", "kind": "claim"}] if claim else []
    return {"svg": ruler.draw(highlight=model, marks=marks, compact=False)}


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
