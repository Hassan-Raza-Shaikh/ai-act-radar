"""Step-by-step traces of graph queries, for the animated view.

Two kinds of trace:

* path(a, b): a breadth-first search over the knowledge graph, one hop at a time.
  Each layer of the search becomes a step (the page lights it up), then the
  shortest path is shown, or the search reports that no path exists within the
  hop limit.
* rule(model, rule): follows the property path behind one of the ontology's
  defined classes (e.g. SystemicRiskModel) for one model, step by step, and ends
  with the reasoner's verdict: in the class, not in the class, or unknown because
  the data is missing (open world).

Every fact comes from SPARQL through kg.q. A step is
{"text", "status": visit|ok|fail|unknown, "nodes": [ids], "edges": [[from, to, pred]]}.
"""
from __future__ import annotations

from . import graphview as gv
from . import kg

O = gv.O
PATH_PREDS = [O + p for p in ("developedBy", "basedIn", "trainedOn", "manufacturedBy", "hasAccessLevel",
                              "hasBaseModel", "derivedFrom", "subjectTo")]
PATH_SET = set(PATH_PREDS)
MAX_HOPS = 4
DRAW_CAP = 45           # explored edges drawn per layer (path edges are always drawn)
THRESHOLD = 1e25


def _short(p: str) -> str:
    return p.rsplit("#", 1)[-1]


def _neighbours(x: str) -> list[tuple[str, str, str, str]]:
    """(x, y, subject, predicate) for every edge touching x, in either direction."""
    ix = gv.index()
    out = [(x, o, x, p) for p, o in ix.out.get(x, []) if p in PATH_SET]
    out += [(x, s, s, p) for s, p in ix.inc.get(x, []) if p in PATH_SET]
    return out


# What a hop costs when picking the route to show. Following a link forwards (model to lab,
# lab to country, model to chip) is cheap. Going backwards from a shared chip, access level
# or regulation to some other model is a detour that says little, so it costs more. All
# routes still have to fit within the hop limit.
BACK_COST = {"trainedOn": 3.0, "hasAccessLevel": 4.0, "subjectTo": 2.5,
             "developedBy": 1.5, "basedIn": 1.5, "manufacturedBy": 1.5}


def _cost(x: str, s: str, p: str) -> float:
    forward = s == x
    return 1.0 if forward else BACK_COST.get(_short(p), 1.0)


def _best_route(a: str, b: str, max_hops: int, allowed: set[str]):
    """Cheapest route from a to b with at most max_hops links, over the nodes the search reached."""
    best = {a: (0.0, None, None)}          # node -> (cost, previous node, edge)
    layers = [best]
    for _ in range(max_hops):
        nxt = dict(layers[-1])
        for x, (c, _, _) in layers[-1].items():
            for _, y, s, p in _neighbours(x):
                if y not in allowed:
                    continue
                cy = c + _cost(x, s, p)
                if y not in nxt or cy < nxt[y][0] - 1e-9:
                    nxt[y] = (cy, x, (s, p, y if s == x else x))
        layers.append(nxt)
    # walk back through the layers to rebuild the route
    edges, nodes, cur = [], [b], b
    for L in range(max_hops, 0, -1):
        if cur == a:
            break
        c, prev, edge = layers[L][cur]
        if prev is None:
            continue
        edges.append(edge)
        nodes.append(prev)
        cur = prev
    edges.reverse(); nodes.reverse()
    return edges, nodes


def path(a: str, b: str, max_hops: int = MAX_HOPS) -> dict:
    """Breadth-first search from a to b, as animation steps."""
    parent: dict[str, tuple[str, tuple[str, str, str]]] = {a: ("", ("", "", ""))}
    frontier, layers, found = [a], [], a == b
    for hop in range(1, max_hops + 1):
        if found or not frontier:
            break
        explored, nxt = [], []
        for x in frontier:
            for _, y, s, p in _neighbours(x):
                edge = (s, p, y if s == x else x)
                explored.append(edge)
                if y not in parent:
                    parent[y] = (x, edge)
                    nxt.append(y)
                    if y == b:
                        found = True
        layers.append({"hop": hop, "explored": explored, "new": nxt})
        frontier = nxt

    path_edges, path_nodes = _best_route(a, b, max_hops, set(parent)) if found else ([], [])
    on_path = set(path_edges)

    draw: list[tuple[str, str, str]] = list(path_edges)
    steps = [{"text": "Start at the first node.", "status": "visit", "nodes": [a], "edges": []}]
    for L in layers:
        uniq = list(dict.fromkeys(L["explored"]))
        shown = [e for e in uniq if e in on_path]
        shown += [e for e in uniq if e not in on_path][:max(0, DRAW_CAP - len(shown))]
        draw += shown
        more = len(uniq) - len(shown)
        steps.append({
            "text": f"Hop {L['hop']}: followed {len(uniq)} links and reached {len(L['new'])} new nodes"
                    + (f" (drawing {len(shown)} of them)" if more > 0 else "") + ".",
            "status": "visit",
            "nodes": sorted({n for e in shown for n in (e[0], e[2])}),
            "edges": [[e[0], e[2], e[1]] for e in shown],
        })
    graph = gv.assemble(draw, extra=[a, b])
    names = {n["id"]: n["label"] for n in graph["nodes"]}
    if found:
        hops = len(path_edges)
        chain = " → ".join(names.get(n, n) for n in path_nodes)
        steps.append({"text": f"Path found in {hops} hop{'s' if hops != 1 else ''}: {chain}", "status": "ok",
                      "nodes": path_nodes, "edges": [[e[0], e[2], e[1]] for e in path_edges], "final": True})
        result = {"found": True, "hops": hops, "text": chain}
    else:
        reached = len(parent) - 1
        steps.append({"text": f"No path within {max_hops} hop{'s' if max_hops != 1 else ''}. The search reached {reached} nodes "
                              f"without meeting {names.get(b, b)}.", "status": "fail", "nodes": [a, b], "edges": [],
                      "final": True})
        result = {"found": False, "hops": None, "text": f"No path within {max_hops} hop{'s' if max_hops != 1 else ''}"}
    return {"graph": graph, "steps": steps, "result": result,
            "query": _path_sparql(a, b, len(path_edges) if found else max_hops)}


def _path_sparql(a: str, b: str, hops: int) -> str:
    alt = "|".join(f"ara-o:{_short(p)}|^ara-o:{_short(p)}" for p in PATH_PREDS)
    chain = "/".join(f"({alt})" for _ in range(max(1, hops)))
    return f"ASK {{ <{a}> {chain} <{b}> }}"


# ---------------------------------------------------------------- rule traces

RULES = {
    "systemic": "Systemic risk (EU AI Act Art. 51)",
    "open_frontier": "Open frontier (loses the open-source exemption)",
    "export": "Trained on export-controlled chips",
    "collaborative": "Built by two or more organisations",
    "lineage": "Fine-tuned: follow the lineage",
    "country": "Where was it built?",
}
RULE_CLASS = {"systemic": "SystemicRiskModel", "open_frontier": "OpenFrontierModel", "export": "ExportExposedModel",
              "collaborative": "CollaborativeModel", "lineage": "FineTunedModel"}
OPEN_LEVELS = {O + "OWUnrestricted", O + "OWNonCommercial", O + "OWRestricted"}


def _one(sparql: str, **b):
    rows = kg.q(sparql, **b)
    return rows[0] if rows else None


def _value_node(id_: str, label: str) -> dict:
    return {"id": id_, "label": label, "kind": "value", "title": label}


def rule(iri: str, which: str) -> dict | None:
    if which not in RULES or not gv.is_model(iri):
        return None
    from rdflib import URIRef
    m = URIRef(iri)
    edges: list[tuple[str, str, str]] = []
    extra_nodes: list[dict] = []
    steps: list[dict] = [{"text": "Start at the model.", "status": "visit", "nodes": [iri], "edges": []}]
    verdict = "unknown"

    def compute_steps() -> str:
        r = _one("SELECT ?c ?conf WHERE { ?m ara-o:trainingComputeFLOP ?c OPTIONAL { ?m ara-o:estimateConfidence ?conf } }", m=m)
        vid = iri + "#compute"
        if r is None:
            extra_nodes.append(_value_node(vid, "compute: not reported"))
            edges.append((iri, O + "trainingComputeFLOP", vid))
            steps.append({"text": "Look up trainingComputeFLOP: Epoch reports no figure. Under the open-world "
                                  "assumption that means unknown, not below the threshold.",
                          "status": "unknown", "nodes": [vid], "edges": [[iri, vid, O + "trainingComputeFLOP"]]})
            return "unknown"
        c = float(r["c"])
        extra_nodes.append(_value_node(vid, f"{c:.2e} FLOP"))
        edges.append((iri, O + "trainingComputeFLOP", vid))
        ok = c >= THRESHOLD
        conf = f" (Epoch confidence: {r['conf']})" if r["conf"] else ""
        steps.append({"text": f"Follow trainingComputeFLOP: {c:.2e} FLOP{conf}.", "status": "visit",
                      "nodes": [vid], "edges": [[iri, vid, O + "trainingComputeFLOP"]]})
        steps.append({"text": f"Compare with the facet xsd:double ≥ 1e25: {c:.2e} is "
                              f"{'at or above' if ok else 'below'} the threshold.",
                      "status": "ok" if ok else "fail", "nodes": [vid], "edges": []})
        return "yes" if ok else "no"

    def class_step(cls: str, yes: bool, why: str):
        cid = O + cls
        if yes:
            edges.append((iri, gv.RDF_TYPE, cid))
        steps.append({"text": why, "status": "ok" if yes else "fail", "nodes": [iri, cid] if yes else [iri],
                      "edges": [[iri, cid, gv.RDF_TYPE]] if yes else []})

    if which in ("systemic", "open_frontier"):
        res = compute_steps()
        in_class = bool(_one("SELECT ?x WHERE { ?m a ara-o:SystemicRiskModel . BIND(1 AS ?x) }", m=m))
        if res == "yes":
            art = O + "EU_AI_Act_Art51"
            edges.append((iri, O + "subjectTo", art))
            class_step("SystemicRiskModel", in_class, "HermiT puts it in SystemicRiskModel, and the hasValue "
                       "axiom adds subjectTo Article 51.")
            steps[-1]["nodes"].append(art)
            steps[-1]["edges"].append([iri, art, O + "subjectTo"])
        verdict = res
        if which == "open_frontier" and res == "yes":
            r = _one("SELECT ?a ?l WHERE { ?m ara-o:hasAccessLevel ?a . ?a rdfs:label ?l }", m=m)
            if r is None:
                steps.append({"text": "Look up hasAccessLevel: not reported, so openness is unknown.",
                              "status": "unknown", "nodes": [], "edges": []})
                verdict = "unknown"
            else:
                a = str(r["a"])
                edges.append((iri, O + "hasAccessLevel", a))
                is_open = a in OPEN_LEVELS
                steps.append({"text": f"Follow hasAccessLevel: {r['l']}. "
                                      f"{'It is one of the three open-weight levels.' if is_open else 'Not an open-weight level.'}",
                              "status": "ok" if is_open else "fail", "nodes": [a], "edges": [[iri, a, O + "hasAccessLevel"]]})
                verdict = "yes" if is_open else "no"
                if is_open:
                    class_step("OpenFrontierModel", True, "SystemicRiskModel ⊓ OpenModel: HermiT infers OpenFrontierModel.")

    elif which == "export":
        chips = kg.q("""SELECT ?h ?l ?ec WHERE { ?m ara-o:trainedOn ?h . ?h rdfs:label ?l .
                        OPTIONAL { ?h a ara-o:ExportControlledChip . BIND(1 AS ?ec) } }""", m=m)
        if not chips:
            steps.append({"text": "Follow trainedOn: no training hardware reported, so this is unknown.",
                          "status": "unknown", "nodes": [], "edges": []})
            verdict = "unknown"
        else:
            hit = False
            for r in chips:
                h = str(r["h"])
                edges.append((iri, O + "trainedOn", h))
                ec = r["ec"] is not None
                hit |= ec
                steps.append({"text": f"Follow trainedOn to {r['l']}: "
                                      f"{'in the ExportControlledChip enumeration.' if ec else 'not one of the four controlled chips.'}",
                              "status": "ok" if ec else "fail", "nodes": [h], "edges": [[iri, h, O + "trainedOn"]]})
            verdict = "yes" if hit else "no"
            class_step("ExportExposedModel", hit, "∃trainedOn.ExportControlledChip holds: HermiT infers ExportExposedModel."
                       if hit else "No trained-on chip is export-controlled, and the chip list is closed (owl:oneOf), "
                                   "so the model is not export-exposed.")

    elif which == "collaborative":
        devs = kg.q("SELECT ?o ?l WHERE { ?m ara-o:developedBy ?o . ?o rdfs:label ?l } ORDER BY ?l", m=m)
        for r in devs[:40]:
            o = str(r["o"])
            edges.append((iri, O + "developedBy", o))
            steps.append({"text": f"Follow developedBy: {r['l']}.", "status": "visit", "nodes": [o],
                          "edges": [[iri, o, O + "developedBy"]]})
        if not devs:
            steps.append({"text": "No developer is recorded.", "status": "unknown", "nodes": [], "edges": []})
            verdict = "unknown"
        else:
            yes = len(devs) >= 2
            verdict = "yes" if yes else "no"
            class_step("CollaborativeModel", yes,
                       f"{len(devs)} developers, declared different from each other (owl:AllDifferent), so "
                       f"≥2 developedBy.Organization holds: CollaborativeModel." if yes else
                       "Only one developer is known. Under the open world a second one could exist, so OWL cannot "
                       "say it is not collaborative; it is simply not inferred to be.")
            if not yes:
                verdict = "no"

    elif which == "lineage":
        cur, seen = iri, {iri}
        while True:
            r = _one("SELECT ?b ?n WHERE { ?m ara-o:hasBaseModel ?b . ?b ara-o:modelName ?n }", m=URIRef(cur))
            if r is None:
                break
            b = str(r["b"])
            edges.append((cur, O + "hasBaseModel", b))
            steps.append({"text": f"Follow hasBaseModel to {r['n']}.", "status": "visit", "nodes": [b],
                          "edges": [[cur, b, O + "hasBaseModel"]]})
            if b in seen:
                break
            seen.add(b)
            cur = b
        if len(seen) == 1:
            steps.append({"text": "No base model is recorded, so it is not inferred to be fine-tuned.",
                          "status": "fail", "nodes": [iri], "edges": []})
            verdict = "no"
        else:
            verdict = "yes"
            n = len(seen) - 1
            class_step("FineTunedModel", True, f"∃hasBaseModel.AIModel holds: FineTunedModel. The transitive "
                       f"derivedFrom property links it to all {n} ancestor{'s' if n != 1 else ''} in one step.")

    elif which == "country":
        devs = kg.q("""SELECT ?o ?l ?c ?cl WHERE { ?m ara-o:developedBy ?o . ?o rdfs:label ?l .
                       OPTIONAL { ?o ara-o:basedIn ?c . ?c rdfs:label ?cl } } ORDER BY ?l""", m=m)
        any_c = False
        for r in devs[:30]:
            o = str(r["o"])
            edges.append((iri, O + "developedBy", o))
            steps.append({"text": f"Follow developedBy to {r['l']}.", "status": "visit", "nodes": [o],
                          "edges": [[iri, o, O + "developedBy"]]})
            if r["c"] is not None:
                c = str(r["c"])
                any_c = True
                edges.append((o, O + "basedIn", c))
                steps.append({"text": f"Follow basedIn to {r['cl']}.", "status": "ok", "nodes": [c],
                              "edges": [[o, c, O + "basedIn"]]})
            else:
                steps.append({"text": f"{r['l']} has no country in the data.", "status": "unknown",
                              "nodes": [o], "edges": []})
        verdict = "yes" if any_c else "unknown"

    graph = gv.assemble(edges, extra=[iri])
    extra_ids = {n["id"] for n in extra_nodes}
    graph["nodes"] = [n for n in graph["nodes"] if n["id"] not in extra_ids] + extra_nodes
    words = {"yes": "Found", "no": "Not found", "unknown": "Unknown (data missing)"}
    name = gv.index().label.get(iri, iri)
    cls = RULE_CLASS.get(which)
    if which == "country":
        places = sorted({gv.index().label.get(o, o) for s_, p, o in edges if p == O + "basedIn"})
        summary = f"{name} was built in {', '.join(places)}." if places else f"No developer of {name} has a country in the data."
    elif verdict == "yes":
        summary = f"The reasoner puts {name} in {cls}."
    elif verdict == "no":
        summary = f"{name} is not in {cls}."
    else:
        summary = f"The data needed to decide whether {name} is a {cls} is missing (open world)."
    steps.append({"text": f"Result: {words[verdict]}.", "status": {"yes": "ok", "no": "fail"}.get(verdict, "unknown"),
                  "nodes": [], "edges": [], "final": True})
    return {"graph": graph, "steps": steps, "result": {"verdict": verdict, "text": words[verdict], "rule": RULES[which], "summary": summary}}
