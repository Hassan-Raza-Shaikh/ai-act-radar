"""What-if reasoning: describe an imaginary model and let HermiT classify it.

The T-Box is loaded once. For each question we add one new individual (the imaginary
model) with only the facts the visitor gave, plus the fixed individuals it points at
(access level, chip, labs), and run HermiT on that small ontology. That takes a second
or two instead of the three minutes the full graph needs, and the classes come from the
reasoner, not from Python.

Missing facts stay missing. If the visitor leaves the compute empty, HermiT cannot put
the model in SystemicRiskModel, and the answer says the status is unknown (open world)
rather than "no". The yes/no/unknown wording matches the rule traces in trace.py.
"""
from __future__ import annotations

import tempfile
import threading
import time
from functools import lru_cache
from pathlib import Path

from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.collection import Collection
from rdflib.namespace import OWL, RDF, RDFS, XSD

from . import kg

O = Namespace("http://example.org/ara/ontology#")
ARA = "http://example.org/ara/"
ME = URIRef(ARA + "model/your-model")

ACCESS = {  # form value -> access level individual
    "open": O.OWUnrestricted, "open-noncommercial": O.OWNonCommercial, "open-restricted": O.OWRestricted,
    "api": O.APIAccess, "hosted": O.HostedAccess, "unreleased": O.Unreleased,
}
CHIPS = {  # form value -> (hardware individual slug, label)
    "nvidia-h100": "NVIDIA H100", "nvidia-a100": "NVIDIA A100", "nvidia-h800": "NVIDIA H800",
    "nvidia-a800": "NVIDIA A800", "nvidia-h20": "NVIDIA H20", "nvidia-h200": "NVIDIA H200",
    "nvidia-gb200": "NVIDIA GB200", "google-tpu-v5e": "Google TPU v5e", "huawei-ascend-910b": "Huawei Ascend 910B",
}
EXPORT_CHIPS = ["nvidia-a100", "nvidia-a800", "nvidia-h100", "nvidia-h800"]

# The classes the page shows, with the axiom in words.
CLASSES = [
    ("SystemicRiskModel", "trainingComputeFLOP some xsd:double[≥ 1e25]", "compute"),
    ("OpenModel", "hasAccessLevel some {OWUnrestricted, OWNonCommercial, OWRestricted}", "access"),
    ("ClosedModel", "AIModel and not OpenModel", "access"),
    ("OpenFrontierModel", "SystemicRiskModel and OpenModel", "compute+access"),
    ("ExportExposedModel", "trainedOn some ExportControlledChip", "chip"),
    ("CollaborativeModel", "developedBy min 2 Organization", "labs"),
    ("FineTunedModel", "hasBaseModel some AIModel", "base"),
]

_lock = threading.Lock()


@lru_cache(maxsize=1)
def tbox() -> Graph:
    g = Graph()
    g.parse(kg.ROOT / "ontology" / "ara-ontology.ttl")
    return g


def _all_different(g: Graph, members: list[URIRef]) -> None:
    if len(members) < 2:
        return
    node, lst = BNode(), BNode()
    g.add((node, RDF.type, OWL.AllDifferent))
    Collection(g, lst, members)
    g.add((node, OWL.distinctMembers, lst))


def build(compute: float | None, access: str | None, chip: str | None, labs: int, base: bool) -> Graph:
    """T-Box plus the imaginary model and only the facts it was given."""
    g = Graph()
    for t in tbox():
        g.add(t)
    g.add((ME, RDF.type, O.AIModel))
    if compute is not None:
        g.add((ME, O.trainingComputeFLOP, Literal(float(compute), datatype=XSD.double)))
    if access in ACCESS:
        g.add((ME, O.hasAccessLevel, ACCESS[access]))
    chips = [URIRef(f"{ARA}hardware/{c}") for c in EXPORT_CHIPS]
    if chip in CHIPS:
        hw = URIRef(f"{ARA}hardware/{chip}")
        g.add((hw, RDF.type, O.Hardware))
        g.add((hw, RDFS.label, Literal(CHIPS[chip])))
        g.add((ME, O.trainedOn, hw))
        if hw not in chips:
            chips.append(hw)
    _all_different(g, chips)  # without this, H20 could be the same individual as H100
    orgs = [URIRef(f"{ARA}org/your-lab-{i + 1}") for i in range(max(0, min(labs, 6)))]
    for o in orgs:
        g.add((o, RDF.type, O.Company))
        g.add((ME, O.developedBy, o))
    _all_different(g, orgs)
    if base:
        b = URIRef(ARA + "model/your-base-model")
        g.add((b, RDF.type, O.AIModel))
        g.add((ME, O.hasBaseModel, b))
    return g


@lru_cache(maxsize=256)
def _reason(compute, access, chip, labs, base) -> tuple[list[str], float]:
    import owlready2 as ow
    g = build(compute, access, chip, labs, base)
    with _lock, tempfile.TemporaryDirectory() as tmp:
        nt = Path(tmp) / "whatif.nt"
        g.serialize(nt, format="nt", encoding="utf-8")
        world = ow.World()
        onto = world.get_ontology(f"file://{nt}").load()
        t0 = time.time()
        with onto:
            ow.sync_reasoner_hermit(world, infer_property_values=False, debug=0)
        secs = round(time.time() - t0, 2)
        me = world[str(ME)]
        found = sorted(c.name for c in me.INDIRECT_is_a if hasattr(c, "iri") and c.iri.startswith(str(O)))
        world.close()
    return found, secs


def why_not(cls: str, compute, access, chip, labs, base) -> tuple[str, str]:
    """For a class HermiT did not infer: was a fact missing (unknown) or did the facts rule it out?"""
    missing = {"compute": compute is None, "access": access is None, "chip": chip is None,
               "labs": labs == 0, "base": not base}
    if cls == "SystemicRiskModel":
        return ("unknown", "No compute figure, so the reasoner cannot place it either side of 10²⁵.") if missing["compute"] \
            else ("no", f"{compute:.1e} FLOP is below the 10²⁵ facet.")
    if cls in ("OpenModel", "ClosedModel"):
        if missing["access"]:
            return "unknown", "No access level, so it is neither provably open nor provably closed."
        return "no", "The access level puts it in the other class."
    if cls == "OpenFrontierModel":
        if missing["compute"] or missing["access"]:
            return "unknown", "Needs both a compute figure and an access level."
        return "no", "It fails one half of the intersection."
    if cls == "ExportExposedModel":
        if missing["chip"]:
            return "unknown", "No training hardware given, so the reasoner has nothing to check."
        return "no", f"{CHIPS[chip]} is not one of the four chips in the ExportControlledChip enumeration."
    if cls == "CollaborativeModel":
        if missing["labs"]:
            return "unknown", "No developer given."
        return "no", "Only one lab is given; the restriction needs two different organisations."
    if cls == "FineTunedModel":
        return "no", "No base model is given."
    return "unknown", ""


def classify(compute: float | None, access: str | None, chip: str | None, labs: int, base: bool) -> dict:
    access = access if access in ACCESS else None
    chip = chip if chip in CHIPS else None
    labs = max(0, min(int(labs), 6))
    found, secs = _reason(compute, access, chip, labs, bool(base))
    rows = []
    for name, axiom, _ in CLASSES:
        if name in found:
            rows.append({"class": name, "axiom": axiom, "status": "yes", "why": "Inferred by HermiT."})
        else:
            st, why = why_not(name, compute, access, chip, labs, base)
            rows.append({"class": name, "axiom": axiom, "status": st, "why": why})
    subject = ["EU AI Act, Article 51"] if "SystemicRiskModel" in found else []
    return {"classes": rows, "inferred": found, "subject_to": subject, "seconds": secs,
            "reasoner": "HermiT", "triples": len(build(compute, access, chip, labs, bool(base))) - len(tbox())}
