"""Build the files opened in Protege (rubric items 5, 6 and 9).

    python src/protege_input.py

protege/ara-protege.ttl       T-Box + the A-Box facts the rules depend on + labels.
                              Same reasoner input as src/reason.py; labels are
                              annotations, so they cannot change an inference.
protege/ara-scenarios.ttl     The same, cut down to nine real models, so that every reasoning
                              scenario answers in seconds in a live demo.
protege/ara-inconsistent.ttl  T-Box + one deliberately wrong chip (both a GPU and a
                              TPU, which are disjoint), to show HermiT rejecting it.
"""
import json
from pathlib import Path

from rdflib import OWL, RDF, RDFS, BNode, Graph, URIRef
from rdflib.collection import Collection

from reason import ARA_O, count_types, reasoning_input

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "protege"

tbox = Graph().parse(ROOT / "ontology/ara-ontology.ttl")
full = Graph().parse(ROOT / "ontology/ara-ontology.ttl")
full.parse(ROOT / "out/abox.ttl")

slim = reasoning_input(full)
for s, o in full.subject_objects(RDFS.label):
    slim.add((s, RDFS.label, o))
for prefix, ns in full.namespaces():
    slim.bind(prefix, ns)

# Small scenario file: the T-Box plus nine models and everything they point to.
MODELS = ["Llama 3.1-405B", "GPT-4.5", "LLaMA-7B", "BLOOM-176B", "GPT-4o", "GPT-4o (Aug 2024)",
          "GPT-4o (Nov 2024)", "GPT-4o (Jan 2025)", "GPT-4o (Mar 2025)"]
small = Graph()
for prefix, ns in full.namespaces():
    small.bind(prefix, ns)
small += tbox
todo = [s for name in MODELS for s in slim.subjects(RDFS.label) if str(slim.value(s, RDFS.label)) == name]
seen = set()
while todo:
    x = todo.pop()
    if x in seen or str(x).startswith(str(ARA_O)):
        continue
    seen.add(x)
    for p, o in slim.predicate_objects(x):
        small.add((x, p, o))
        if isinstance(o, URIRef) and str(o).startswith("http://example.org/ara/"):
            todo.append(o)
# Keep the owl:AllDifferent statements for the individuals left: OWL has no unique-name
# assumption, so without them two developers could be one and nothing is "collaborative".
for node in slim.subjects(RDF.type, OWL.AllDifferent):
    names = [m for m in slim.items(slim.value(node, OWL.distinctMembers)) if m in seen]
    if len(names) > 1:
        new, members = BNode(), BNode()
        small.add((new, RDF.type, OWL.AllDifferent))
        small.add((new, OWL.distinctMembers, members))
        Collection(small, members, names)

bad = Graph()
for prefix, ns in full.namespaces():
    bad.bind(prefix, ns)
bad += tbox
chip = URIRef("http://example.org/ara/hardware/test-chip")
bad.add((chip, RDF.type, ARA_O.GPU))
bad.add((chip, RDF.type, ARA_O.TPU))

OUT.mkdir(exist_ok=True)
slim.serialize(OUT / "ara-protege.ttl", format="turtle")
small.serialize(OUT / "ara-scenarios.ttl", format="turtle")
bad.serialize(OUT / "ara-inconsistent.ttl", format="turtle")
print(json.dumps({"triples": len(slim), "asserted": count_types(slim)}, indent=1))
