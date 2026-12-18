"""The compute ruler: every model with a known training compute, on a log scale, against the
EU AI Act's 10^25 FLOP line. Drawn as SVG on the server so the page needs no chart library.

Each dot is one model and links to its page. Dots are stacked in quarter-decade bins, so the
height of a stack shows how many models sit at that compute. Models below 10^14 FLOP (mostly
pre-2010 systems) are piled together at the left edge so the scale stays readable.
"""
from __future__ import annotations

import math
from functools import lru_cache
from html import escape

from . import kg

LO, HI = 14, 27                 # decades shown on the axis
THRESHOLD = 25
X0, X1 = 92, 1080               # axis ends in SVG units
BASE = 0                        # set per drawing: y of the axis line
R, STEP, COLS = 2.6, 6.4, 3     # dot radius, spacing, dots side by side in one bin
BINS_PER_DECADE = 4


def x_of(log10: float) -> float:
    return X0 + (log10 - LO) / (HI - LO) * (X1 - X0)


@lru_cache(maxsize=1)
def models() -> list[dict]:
    rows = kg.q("""SELECT ?m ?name ?c (BOUND(?r) AS ?risk) WHERE {
        ?m ara-o:trainingComputeFLOP ?c ; ara-o:modelName ?name ; dcterms:source ?src .
        OPTIONAL { ?m a ara-o:SystemicRiskModel . BIND(1 AS ?r) } } ORDER BY ?c""")
    out = []
    for r in rows:
        c = float(r["c"])
        out.append({"slug": str(r["m"]).rsplit("/", 1)[-1], "name": str(r["name"]), "compute": c,
                    "log": math.log10(c), "risk": bool(r["risk"])})
    return out


def _sup(n: int) -> str:
    return str(n).translate(str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻"))


def fmt_flop(c: float) -> str:
    e = math.floor(math.log10(c))
    m = c / 10 ** e
    return f"{m:.1f} × 10{_sup(e)}" if round(m, 1) != 1.0 else f"10{_sup(e)}"


def draw(highlight: str | None = None, marks: list[dict] | None = None, compact: bool = False) -> str:
    """SVG of the ruler.

    highlight: slug of a model to ring and label.
    marks: extra vertical markers, each {"value": flop, "label": str, "kind": "claim" | "graph"}.
    """
    ms = models()
    bins: dict[int, list[dict]] = {}
    low: list[dict] = []
    for m in ms:
        if m["log"] < LO:
            low.append(m)
        else:
            bins.setdefault(min(int((m["log"] - LO) * BINS_PER_DECADE), (HI - LO) * BINS_PER_DECADE - 1), []).append(m)
    tallest = max([len(v) for v in bins.values()] + [len(low) // 2 + 1])
    stack_h = math.ceil(tallest / COLS) * STEP
    top_pad = 96 if not compact else 70
    base = top_pad + stack_h + 8
    height = base + 46

    dots, ring = [], ""
    bin_w = (X1 - X0) / ((HI - LO) * BINS_PER_DECADE)

    def place(group: list[dict], left: float, cols: int):
        nonlocal ring
        for k, m in enumerate(group):
            cx = left + (k % cols) * STEP + R + 1
            cy = base - R - 3 - (k // cols) * STEP
            fill = "var(--red)" if m["risk"] else "var(--dot)"
            dots.append(f"<a href='/model/{escape(m['slug'])}'><circle cx='{cx:.1f}' cy='{cy:.1f}' r='{R}' fill='{fill}'>"
                        f"<title>{escape(m['name'])}: {fmt_flop(m['compute'])} FLOP</title></circle></a>")
            if m["slug"] == highlight:
                ring = (f"<circle cx='{cx:.1f}' cy='{cy:.1f}' r='7' fill='none' stroke='var(--ink)' stroke-width='2'/>"
                        f"<line x1='{cx:.1f}' x2='{cx:.1f}' y1='{top_pad - 34}' y2='{cy - 7:.1f}' stroke='var(--ink)' stroke-width='1.5'/>"
                        f"<text x='{cx + 8:.1f}' y='{top_pad - 26}' font-weight='600'>{escape(m['name'])}</text>"
                        f"<text x='{cx + 8:.1f}' y='{top_pad - 10}' class='num'>{fmt_flop(m['compute'])} FLOP</text>")

    for b, group in bins.items():
        place(group, X0 + b * bin_w + (bin_w - COLS * STEP) / 2, COLS)
    place(low, 22, 8)

    ticks = []
    for d in range(LO, HI + 1):
        x = x_of(d)
        ticks.append(f"<line x1='{x:.1f}' x2='{x:.1f}' y1='{base}' y2='{base + 6}' stroke='var(--ink)'/>"
                     f"<text x='{x:.1f}' y='{base + 24}' text-anchor='middle' class='num'>10<tspan dy='-6' font-size='10'>{d}</tspan></text>")
    tx = x_of(THRESHOLD)
    over = sum(m["risk"] for m in ms)
    thr = (f"<line x1='{tx:.1f}' x2='{tx:.1f}' y1='{14}' y2='{base + 6}' stroke='var(--red)' stroke-width='2'/>"
           f"<text x='{tx - 10:.1f}' y='26' text-anchor='end' fill='var(--red)' font-weight='600'>10²⁵ FLOP, the Article 51 presumption</text>"
           f"<text x='{tx - 10:.1f}' y='44' text-anchor='end' fill='var(--red)'>{over} of {len(ms)} models with known compute are past it</text>")

    extra = []
    for mk in marks or []:
        lv = math.log10(mk["value"]) if mk["value"] > 0 else LO
        x = x_of(min(max(lv, LO), HI))
        dash = " stroke-dasharray='4 3'" if mk.get("kind") == "claim" else ""
        y = top_pad - (40 if mk.get("kind") == "claim" else 14)
        extra.append(f"<line x1='{x:.1f}' x2='{x:.1f}' y1='{y + 6}' y2='{base}' stroke='var(--ink)' stroke-width='1.5'{dash}/>"
                     f"<text x='{x - 6:.1f}' y='{y + 14}' text-anchor='end' font-weight='600'>{escape(mk['label'])}</text>")

    low_label = (f"<text x='45' y='{base + 24}' text-anchor='middle' class='muted'>under 10¹⁴</text>" if low else "")
    return (f"<svg class='ruler' viewBox='0 0 1100 {height}' role='img' aria-label='Training compute of {len(ms)} models "
            f"against the 10^25 FLOP line'><line x1='{X0}' x2='{X1}' y1='{base}' y2='{base}' stroke='var(--ink)'/>"
            f"<line x1='18' x2='76' y1='{base}' y2='{base}' stroke='var(--ink)'/>"
            + "".join(ticks) + low_label + "".join(dots) + thr + "".join(extra) + ring + "</svg>")


@lru_cache(maxsize=1)
def race_points() -> list[dict]:
    """Models with both compute and a publication date, for the time-lapse on the home page.

    year is a decimal year (2023.2 is about March 2023); risk comes from the reasoner's
    SystemicRiskModel class, not from comparing numbers here.
    """
    rows = kg.q("""SELECT ?m ?name ?c ?d ?org (BOUND(?r) AS ?risk) (BOUND(?o) AS ?open) WHERE {
        ?m ara-o:trainingComputeFLOP ?c ; ara-o:modelName ?name ; ara-o:publicationDate ?d ; dcterms:source ?src .
        OPTIONAL { ?m a ara-o:SystemicRiskModel . BIND(1 AS ?r) }
        OPTIONAL { ?m a ara-o:OpenModel . BIND(1 AS ?o) }
        OPTIONAL { ?m ara-o:developedBy/rdfs:label ?org } } ORDER BY ?d""")
    seen, out = set(), []
    for r in rows:
        slug = str(r["m"]).rsplit("/", 1)[-1]
        if slug in seen:
            continue
        seen.add(slug)
        d = r["d"].toPython()
        year = d.year + (d.timetuple().tm_yday - 1) / 366
        out.append({"slug": slug, "name": str(r["name"]), "year": round(year, 3), "log": round(math.log10(float(r["c"])), 3),
                    "risk": bool(r["risk"]), "open": bool(r["open"]), "org": str(r["org"]) if r["org"] else "",
                    "date": d.strftime("%B %Y")})
    return out
