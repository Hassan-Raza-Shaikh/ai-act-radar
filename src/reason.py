"""Run HermiT (through owlready2) over the T-Box + A-Box and write the materialised graph.

Usage:
    python src/reason.py ontology/ara-ontology.ttl out/abox.ttl out/kg-inferred.ttl

Outputs
  out/kg-inferred.ttl        T-Box + A-Box + every inferred triple (load this into GraphDB)
  out/inferred-only.ttl      only the triples HermiT added (for the report)
  out/reasoning-report.json  class sizes before/after, consistency, run time
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

import owlready2 as ow
from rdflib import Graph, Namespace, URIRef
from rdflib.namespace import OWL, RDF

ARA_O = Namespace("http://example.org/ara/ontology#")
INFER_PROPS = os.environ.get("ARA_INFER_PROPS", "1") == "1"  # HermiT -Y: needed for transitive derivedFrom
DEFINED = ["SystemicRiskModel", "OpenModel", "OpenFrontierModel", "ClosedModel",
           "ExportExposedModel", "CollaborativeModel", "FineTunedModel"]


def count_types(g: Graph) -> dict[str, int]:
    return {c: len(set(g.subjects(RDF.type, ARA_O[c]))) for c in DEFINED + ["AIModel"]}


# A-Box facts the defined classes and property axioms depend on. Everything else
# (names, labels, citations, tasks, datasets, papers, owl:sameAs links) cannot change
# any inference about the defined classes, so it is left out of the reasoner's input
# and kept in the output graph. This makes HermiT several times faster.
REASONING_PROPS = {ARA_O[p] for p in ("developedBy", "basedIn", "trainedOn", "manufacturedBy", "hasAccessLevel",
                                     "hasBaseModel", "isBaseModelOf", "derivedFrom", "trainingComputeFLOP", "subjectTo")}


def reasoning_input(g: Graph) -> Graph:
    from rdflib import BNode
    out = Graph()
    for s, p, o in g:
        if isinstance(s, BNode) or isinstance(o, BNode) and p != RDF.type:
            out.add((s, p, o))  # T-Box axioms, lists, AllDifferent
        elif not str(s).startswith("http://example.org/ara/") or str(s).startswith(str(ARA_O)):
            out.add((s, p, o))  # T-Box and fixed individuals (access levels, regulation)
        elif p == RDF.type or p in REASONING_PROPS:
            out.add((s, p, o))
    return out


def main(tbox: str, abox: str, out: str) -> None:
    asserted = Graph()
    asserted.parse(tbox)
    asserted.parse(abox)
    before = count_types(asserted)

    with tempfile.TemporaryDirectory() as tmp:
        nt = Path(tmp) / "kg.nt"
        reasoning_input(asserted).serialize(nt, format="nt", encoding="utf-8")
        world = ow.World()
        onto = world.get_ontology(f"file://{nt}").load()
        t0 = time.time()
        with onto:
            ow.sync_reasoner_hermit(world, infer_property_values=INFER_PROPS, debug=0)
        seconds = round(time.time() - t0, 1)

        # Materialise what the reasoner knows, through owlready2's INDIRECT_ view:
        #  * every named ara-o class an individual belongs to (incl. superclasses
        #    of the most specific type HermiT reported), and
        #  * every ara-o object-property value, closed under sub-properties,
        #    inverses and transitivity (e.g. derivedFrom, isBaseModelOf).
        inferred = Graph()
        ara_classes = {c for c in world.classes() if c.iri.startswith(str(ARA_O))}
        ara_props = [p for p in world.object_properties() if p.iri.startswith(str(ARA_O))]
        subjects = {x for x in asserted.subjects() if isinstance(x, URIRef) and str(x).startswith("http://example.org/ara/")}
        for s in subjects:
            ind = world[str(s)]
            if ind is None or not hasattr(ind, "INDIRECT_is_a") or isinstance(ind, ow.ThingClass) or isinstance(ind, ow.PropertyClass):
                continue
            for c in ind.INDIRECT_is_a:
                if c in ara_classes:
                    t = (s, RDF.type, URIRef(c.iri))
                    if t not in asserted:
                        inferred.add(t)
            for p in ara_props:
                try:
                    vals = getattr(ind, "INDIRECT_" + p.python_name)
                except Exception:  # noqa: BLE001 - owlready2 raises various errors on odd values
                    continue
                if vals is None:
                    continue
                if not isinstance(vals, (list, set, tuple)):
                    vals = [vals]
                for v in vals:
                    if isinstance(v, ow.Thing) and not isinstance(v, ow.ThingClass):
                        t = (s, URIRef(p.iri), URIRef(v.iri))
                        if t not in asserted:
                            inferred.add(t)

    merged = asserted + inferred
    for prefix, ns in asserted.namespaces():
        merged.bind(prefix, ns)
        inferred.bind(prefix, ns)

    outp = Path(out)
    outp.parent.mkdir(parents=True, exist_ok=True)
    merged.serialize(outp, format="turtle")
    inferred.serialize(outp.with_name("inferred-only.ttl"), format="turtle")
    report = {
        "consistent": True,
        "reasoner": "HermiT (owlready2 %s)" % getattr(ow, "VERSION", "?"),
        "seconds": seconds,
        "asserted_triples": len(asserted),
        "inferred_triples": len(inferred),
        "class_sizes_asserted": before,
        "class_sizes_after_reasoning": count_types(merged),
        "subjectTo_Art51": len(set(merged.subjects(ARA_O.subjectTo, ARA_O.EU_AI_Act_Art51))),
        "derivedFrom_edges": len(set(merged.subject_objects(ARA_O.derivedFrom))),
    }
    outp.with_name("reasoning-report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print(__doc__)
        raise SystemExit(2)
    try:
        main(*sys.argv[1:])
    except ow.OwlReadyInconsistentOntologyError as e:
        print("INCONSISTENT ontology:", e)
        raise SystemExit(1)
