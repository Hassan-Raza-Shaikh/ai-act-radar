"""Read access to the AI Act Radar knowledge graph.

Uses only SPARQL, so the same code works on the local Turtle file (RDFLib) and on
GraphDB: set ARA_SPARQL=http://localhost:7200/repositories/ara to use GraphDB,
otherwise ARA_KG (default out/kg-inferred.ttl) is loaded into memory.
"""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from rdflib import Graph
from rdflib.plugins.stores.sparqlstore import SPARQLStore

ROOT = Path(__file__).resolve().parent.parent
PREFIXES = """
PREFIX ara-o: <http://example.org/ara/ontology#>
PREFIX rdfs:  <http://www.w3.org/2000/01/rdf-schema#>
PREFIX owl:   <http://www.w3.org/2002/07/owl#>
PREFIX skos:  <http://www.w3.org/2004/02/skos/core#>
PREFIX dcterms: <http://purl.org/dc/terms/>
"""
DEFINED = ["SystemicRiskModel", "OpenModel", "OpenFrontierModel", "ClosedModel",
           "ExportExposedModel", "CollaborativeModel", "FineTunedModel", "LanguageModel",
           "VisionModel", "MultimodalModel", "SpeechModel", "BiologyModel", "GameModel"]


@lru_cache(maxsize=1)
def graph() -> Graph:
    endpoint = os.environ.get("ARA_SPARQL")
    if endpoint:
        # No default prefixes: rdflib would send its own next to PREFIXES, and GraphDB
        # refuses a query that declares the same prefix twice.
        return Graph(store=SPARQLStore(endpoint), bind_namespaces="none")
    g = Graph()
    g.parse(os.environ.get("ARA_KG", ROOT / "out" / "kg-inferred.ttl"))
    return g


# FastAPI answers requests in several threads, but rdflib's SPARQL parser is not thread-safe:
# two first queries at the same moment can leave it broken until the app restarts.
_lock = threading.Lock()


def q(sparql: str, **bindings) -> list[dict]:
    with _lock:
        res = graph().query(PREFIXES + sparql, initBindings=bindings or None)
        return [{str(k): (r[k] if r[k] is not None else None) for k in res.vars} for r in res]


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


@dataclass
class ModelFacts:
    iri: str
    name: str
    classes: list[str] = field(default_factory=list)
    developers: list[dict] = field(default_factory=list)  # {name, country, kind}
    hardware: list[str] = field(default_factory=list)
    access: str | None = None
    date: str | None = None
    params: float | None = None
    compute: float | None = None
    cost: float | None = None
    power: float | None = None
    hours: float | None = None
    hw_qty: int | None = None
    confidence: str | None = None
    base: str | None = None
    lineage: list[str] = field(default_factory=list)
    derived: list[str] = field(default_factory=list)
    regulations: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    paper: str | None = None


def search(text: str, limit: int = 25) -> list[dict]:
    rows = q(f"""
    SELECT ?m ?name ?date ?compute WHERE {{
      ?m a ara-o:AIModel ; ara-o:modelName ?name .
      FILTER(CONTAINS(LCASE(STR(?name)), "{_esc(text.lower())}"))
      OPTIONAL {{ ?m ara-o:publicationDate ?date }}
      OPTIONAL {{ ?m ara-o:trainingComputeFLOP ?compute }}
    }} ORDER BY STRLEN(STR(?name)) ?name LIMIT {int(limit)}""")
    return [{"iri": str(r["m"]), "slug": str(r["m"]).rsplit("/", 1)[1], "name": str(r["name"]),
             "date": str(r["date"])[:10] if r["date"] else None,
             "compute": float(r["compute"]) if r["compute"] else None} for r in rows]


@lru_cache(maxsize=1)
def all_model_names() -> list[tuple[str, str, str]]:
    """(iri, name, date) for every Epoch model, oldest first."""
    rows = q("""SELECT ?m ?name ?date WHERE { ?m a ara-o:AIModel ; ara-o:modelName ?name ; dcterms:source ?s
               OPTIONAL { ?m ara-o:publicationDate ?date } } ORDER BY ?date""")
    return [(str(r["m"]), str(r["name"]), str(r["date"] or "")) for r in rows]


def model(iri: str) -> ModelFacts | None:
    from rdflib import URIRef
    m = URIRef(iri)
    base = q("""SELECT ?name ?date ?params ?compute ?cost ?power ?hours ?qty ?conf ?access ?paper WHERE {
        ?m ara-o:modelName ?name .
        OPTIONAL { ?m ara-o:publicationDate ?date } OPTIONAL { ?m ara-o:parameterCount ?params }
        OPTIONAL { ?m ara-o:trainingComputeFLOP ?compute } OPTIONAL { ?m ara-o:trainingCostUSD2023 ?cost }
        OPTIONAL { ?m ara-o:trainingPowerDrawW ?power } OPTIONAL { ?m ara-o:trainingTimeHours ?hours }
        OPTIONAL { ?m ara-o:hardwareQuantity ?qty } OPTIONAL { ?m ara-o:estimateConfidence ?conf }
        OPTIONAL { ?m ara-o:hasAccessLevel/rdfs:label ?access }
        OPTIONAL { ?m ara-o:hasReferencePaper/<http://schema.org/url> ?paper }
    } LIMIT 1""", m=m)
    if not base:
        return None
    b = base[0]
    f = lambda v: float(v) if v is not None else None  # noqa: E731
    facts = ModelFacts(
        iri=iri, name=str(b["name"]), date=str(b["date"])[:10] if b["date"] else None,
        params=f(b["params"]), compute=f(b["compute"]), cost=f(b["cost"]), power=f(b["power"]),
        hours=f(b["hours"]), hw_qty=int(b["qty"]) if b["qty"] is not None else None,
        confidence=str(b["conf"]) if b["conf"] else None, access=str(b["access"]) if b["access"] else None,
        paper=str(b["paper"]) if b["paper"] else None,
    )
    facts.classes = sorted({str(r["c"]).split("#")[1] for r in q(
        "SELECT ?c WHERE { ?m a ?c . FILTER(STRSTARTS(STR(?c), STR(ara-o:))) }", m=m)} - {"AIModel"})
    facts.developers = [{"name": str(r["n"]), "country": str(r["c"]) if r["c"] else None,
                         "kind": str(r["k"]).split("#")[1] if r["k"] else None} for r in q(
        """SELECT ?n (SAMPLE(?cn) AS ?c) (SAMPLE(?kind) AS ?k) WHERE { ?m ara-o:developedBy ?o . ?o rdfs:label ?n .
           OPTIONAL { ?o ara-o:basedIn/rdfs:label ?cn }
           OPTIONAL { VALUES ?kind { ara-o:Company ara-o:AcademicInstitution ara-o:GovernmentLab ara-o:ResearchCollective } ?o a ?kind }
        } GROUP BY ?n""", m=m)]
    facts.hardware = [str(r["n"]) for r in q("SELECT ?n WHERE { ?m ara-o:trainedOn/rdfs:label ?n }", m=m)]
    bm = q("SELECT ?n WHERE { ?m ara-o:hasBaseModel/ara-o:modelName ?n }", m=m)
    facts.base = str(bm[0]["n"]) if bm else None
    facts.lineage = [str(r["n"]) for r in q("SELECT DISTINCT ?n WHERE { ?m ara-o:derivedFrom/ara-o:modelName ?n }", m=m)]
    facts.derived = [str(r["n"]) for r in q("SELECT DISTINCT ?n WHERE { ?d ara-o:derivedFrom ?m ; ara-o:modelName ?n }", m=m)]
    facts.regulations = [str(r["n"]) for r in q("SELECT ?n WHERE { ?m ara-o:subjectTo/rdfs:label ?n }", m=m)]
    facts.links = [str(r["l"]) for r in q("SELECT ?l WHERE { { ?m owl:sameAs ?l } UNION { ?m skos:closeMatch ?l } }", m=m)]
    return facts


def stats() -> dict:
    rows = q("""SELECT ?c (COUNT(DISTINCT ?m) AS ?n) WHERE {
        VALUES ?c { ara-o:AIModel ara-o:SystemicRiskModel ara-o:OpenFrontierModel ara-o:ClosedModel
                    ara-o:OpenModel ara-o:ExportExposedModel ara-o:CollaborativeModel ara-o:FineTunedModel }
        ?m a ?c } GROUP BY ?c""")
    return {str(r["c"]).split("#")[1]: int(r["n"]) for r in rows}
