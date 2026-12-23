"""Graph view of the knowledge graph: nodes and edges for the interactive page.

On first use the drawable part of the graph (the object-property edges, labels and
kinds, a few thousand triples) is read with SPARQL through kg.q and kept as an
in-memory index, so the views and the animated searches answer instantly. It works
the same on the Turtle file and on GraphDB. If out/inferred-only.ttl is available
(local mode), edges that the HermiT reasoner added are flagged, and the page draws
them dashed.
"""
from __future__ import annotations

import os
from collections import defaultdict
from functools import lru_cache

from rdflib import Graph

from . import kg

O = "http://example.org/ara/ontology#"
ARA = "http://example.org/ara/"
RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
SAME_AS = "http://www.w3.org/2002/07/owl#sameAs"
CLOSE = "http://www.w3.org/2004/02/skos/core#closeMatch"

# Edges the view draws, with the label shown on them.
EDGE_LABELS = {
    O + "developedBy": "developed by",
    O + "basedIn": "based in",
    O + "trainedOn": "trained on",
    O + "manufacturedBy": "made by",
    O + "hasAccessLevel": "access",
    O + "hasBaseModel": "base model",
    O + "derivedFrom": "derived from",
    O + "subjectTo": "subject to",
    O + "trainedWith": "dataset",
    O + "performsTask": "task",
    SAME_AS: "same as",
    CLOSE: "close match",
    RDF_TYPE: "inferred class",
    O + "trainingComputeFLOP": "compute",
}
MINOR = {O + "trainedWith", O + "performsTask"}
# Classes drawn as nodes when "show classes" is on: the ones the reasoner decides.
DEFINED = ["SystemicRiskModel", "OpenFrontierModel", "OpenModel", "ClosedModel",
           "ExportExposedModel", "CollaborativeModel", "FineTunedModel"]
# Most specific kind first; decides colour and shape on the page.
KINDS = [("model", "AIModel"), ("org", "Organization"), ("country", "Country"),
         ("chip", "ExportControlledChip"), ("hardware", "Hardware"), ("access", "AccessLevel"),
         ("regulation", "Regulation"), ("dataset", "TrainingDataset"), ("task", "Task")]
MAX_IN = 40  # cap on incoming edges per node, so a big lab does not flood the view


def _values(iris) -> str:
    return " ".join(f"<{i}>" for i in iris)


class Index:
    def __init__(self):
        preds = [p for p in EDGE_LABELS if p != O + "trainingComputeFLOP"]
        self.out: dict[str, list[tuple[str, str]]] = defaultdict(list)
        self.inc: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for r in kg.q(f"SELECT ?s ?p ?o WHERE {{ VALUES ?p {{ {_values(preds)} }} ?s ?p ?o . FILTER(isIRI(?o)) }}"):
            s, p, o = str(r["s"]), str(r["p"]), str(r["o"])
            if not s.startswith(ARA):
                continue  # T-Box axioms
            if p == RDF_TYPE and o.removeprefix(O) not in DEFINED:
                continue
            self.out[s].append((p, o))
            self.inc[o].append((s, p))
        self.label: dict[str, str] = {}
        for r in kg.q("SELECT ?x ?l WHERE { { ?x ara-o:modelName ?l } UNION { ?x rdfs:label ?l } }"):
            self.label.setdefault(str(r["x"]), str(r["l"]))
        kinds = " ".join(f"ara-o:{c}" for _, c in KINDS)
        types: dict[str, set[str]] = defaultdict(set)
        for r in kg.q(f"SELECT ?x ?t WHERE {{ VALUES ?t {{ {kinds} }} ?x a ?t }}"):
            types[str(r["x"])].add(str(r["t"]).removeprefix(O))
        self.kind = {x: next(k for k, c in KINDS if c in ts) for x, ts in types.items()}
        self.compute: dict[str, float] = {}
        self.date: dict[str, str] = {}
        for r in kg.q("""SELECT ?m ?c ?d WHERE { ?m a ara-o:AIModel
                         OPTIONAL { ?m ara-o:trainingComputeFLOP ?c } OPTIONAL { ?m ara-o:publicationDate ?d } }"""):
            m = str(r["m"])
            if r["c"] is not None:
                self.compute[m] = float(r["c"])
            if r["d"] is not None:
                self.date[m] = str(r["d"])[:10]

    def classes(self, x: str) -> list[str]:
        return sorted(o.removeprefix(O) for p, o in self.out.get(x, []) if p == RDF_TYPE)


@lru_cache(maxsize=1)
def index() -> Index:
    return Index()


@lru_cache(maxsize=1)
def inferred() -> set[tuple[str, str, str]]:
    # Also used with GraphDB, which serves the same materialised graph and cannot say
    # which of its triples HermiT added.
    path = os.environ.get("ARA_INFERRED", kg.ROOT / "out" / "inferred-only.ttl")
    try:
        g = Graph().parse(path)
    except Exception:  # noqa: BLE001  (file missing or unreadable: just no flags)
        return set()
    return {(str(s), str(p), str(o)) for s, p, o in g}


def _preds(include_types: bool, include_minor: bool) -> set[str]:
    ps = {p for p in EDGE_LABELS if p != O + "trainingComputeFLOP"}
    if not include_minor:
        ps -= MINOR
    if not include_types:
        ps.discard(RDF_TYPE)
    return ps


def edges_out(iris, preds) -> list[tuple[str, str, str]]:
    ix = index()
    return [(s, p, o) for s in iris for p, o in ix.out.get(s, []) if p in preds]


def edges_in(iri, preds, limit=MAX_IN) -> tuple[list[tuple[str, str, str]], int]:
    ix = index()
    preds = set(preds) - {RDF_TYPE, SAME_AS, CLOSE}
    all_in = [(s, p, iri) for s, p in ix.inc.get(iri, []) if p in preds]
    all_in.sort(key=lambda e: -ix.compute.get(e[0], 0.0))
    return all_in[:limit], len(all_in)


def node(iri: str) -> dict:
    ix = index()
    if iri.startswith(O) and iri.removeprefix(O) in DEFINED:
        name = iri.removeprefix(O)
        return {"id": iri, "label": name, "kind": "class", "title": f"Defined class {name}; members are inferred by HermiT"}
    if not iri.startswith(ARA):
        host = "Wikidata" if "wikidata" in iri else "DBpedia" if "dbpedia" in iri else "Linked data"
        return {"id": iri, "label": f"{host} {iri.rsplit('/', 1)[-1]}", "kind": "external", "title": iri, "url": iri}
    n = {"id": iri, "label": ix.label.get(iri) or iri.rsplit("/", 1)[-1].rsplit("#", 1)[-1],
         "kind": ix.kind.get(iri, "other"), "classes": ix.classes(iri)}
    if n["kind"] == "model":
        n["slug"] = iri.rsplit("/", 1)[-1]
        if iri in ix.compute:
            n["compute"] = ix.compute[iri]
        if iri in ix.date:
            n["date"] = ix.date[iri]
    return n


def assemble(edges, notes=None, extra=()) -> dict:
    seen, uniq = set(), []
    for e in edges:
        if e not in seen:
            seen.add(e)
            uniq.append(e)
    iris = {s for s, _, _ in uniq} | {o for _, _, o in uniq} | set(extra)
    inf = inferred()
    return {
        "nodes": [node(i) for i in sorted(iris)],
        "edges": [{"from": s, "to": o, "pred": p.rsplit("#", 1)[-1], "label": EDGE_LABELS.get(p, p.rsplit("#", 1)[-1]),
                   "inferred": (s, p, o) in inf} for s, p, o in uniq],
        "notes": notes or [],
    }


def is_model(iri: str) -> bool:
    return index().kind.get(iri) == "model"


def model_iri(slug: str) -> str:
    return f"{ARA}model/{slug}"


def model_view(iri: str, show_classes: bool = True, minor: bool = False) -> dict | None:
    if not is_model(iri):
        return None
    edges = edges_out([iri], _preds(show_classes, minor))
    inc, n_in = edges_in(iri, {O + "hasBaseModel", O + "derivedFrom"})
    edges += inc
    hop = sorted({o for _, p, o in edges if p in (O + "developedBy", O + "trainedOn")})
    edges += edges_out(hop, {O + "basedIn", O + "manufacturedBy"})
    notes = [f"Showing {len(inc)} of {n_in} models derived from this one."] if n_in > len(inc) else []
    return assemble(edges, notes, extra=[iri])


def expand(iri: str, show_classes: bool = True, minor: bool = False) -> dict:
    preds = _preds(show_classes, minor)
    edges = edges_out([iri], preds)
    inc, n_in = edges_in(iri, preds)
    edges += inc
    notes = [f"Showing the {len(inc)} largest of {n_in} incoming links."] if n_in > len(inc) else []
    return assemble(edges, notes, extra=[iri])


def frontier_view(show_classes: bool = True) -> dict:
    """Every systemic-risk model with its developers, their countries, its chips and their makers."""
    ix = index()
    seeds = sorted(s for s, p in ix.inc.get(O + "SystemicRiskModel", []) if p == RDF_TYPE)
    preds = {O + "developedBy", O + "trainedOn", O + "subjectTo", O + "hasAccessLevel", O + "hasBaseModel"}
    if show_classes:
        preds.add(RDF_TYPE)
    keep = {O + "SystemicRiskModel", O + "OpenFrontierModel", O + "ExportExposedModel"}
    edges = [e for e in edges_out(seeds, preds) if e[1] != RDF_TYPE or e[2] in keep]
    hop = sorted({o for _, p, o in edges if p in (O + "developedBy", O + "trainedOn")})
    edges += edges_out(hop, {O + "basedIn", O + "manufacturedBy"})
    return assemble(edges, [f"{len(seeds)} models presumed to carry systemic risk (training compute of at least 10^25 FLOP)."])


def search_nodes(text: str, limit: int = 12) -> list[dict]:
    """Any labelled node (model, organisation, country, chip...), for the path finder."""
    t = text.lower().strip()
    if not t:
        return []
    ix = index()
    hits = [(x, l) for x, l in ix.label.items() if t in l.lower() and x in ix.kind]
    hits.sort(key=lambda h: (not h[1].lower().startswith(t), len(h[1]), h[1]))
    return [{"id": x, "label": l, "kind": ix.kind[x]} for x, l in hits[:limit]]
