"""Convert Epoch AI's notable_ai_models.csv into the AI Act Radar A-Box (RDF/Turtle).

Usage:
    python src/convert.py data/notable_ai_models.csv data/links.csv out/abox.ttl

Rules followed (see proposal, Section 4):
  * Missing values are left out (open-world assumption). Nothing is imputed.
  * Multi-valued cells (Organization, Domain, Task, Country, ...) are split on commas.
  * Hardware variants are normalised to their chip family.
  * Lab name variants ("Google", "Google DeepMind") stay separate organisations.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pandas as pd
from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.collection import Collection
from rdflib.namespace import DCTERMS, OWL, RDF, RDFS, SKOS, XSD

sys.path.insert(0, str(Path(__file__).resolve().parent))
from normalize import (  # noqa: E402
    ARA, ARA_O, DOMAIN_CLASS, ORG_CATEGORY, access_level, country_name,
    hardware_family, hardware_kind, manufacturer_of, slug, split_multi,
)

O = Namespace(ARA_O)
SCHEMA = Namespace("http://schema.org/")
WD = Namespace("http://www.wikidata.org/entity/")
DBR = Namespace("http://dbpedia.org/resource/")
EPOCH = URIRef("https://epoch.ai/data/ai-models")

COL = {  # proposal column name -> list of accepted header spellings
    "model": ["Model"],
    "org": ["Organization"],
    "date": ["Publication date"],
    "domain": ["Domain"],
    "task": ["Task"],
    "params": ["Parameters"],
    "compute": ["Training compute (FLOP)"],
    "dataset": ["Training dataset"],
    "dataset_size": ["Training dataset size (total)", "Training dataset size (datapoints)"],
    "hardware": ["Training hardware"],
    "hw_qty": ["Hardware quantity"],
    "hours": ["Training time (hours)"],
    "cost": ["Training compute cost (2023 USD)"],
    "power": ["Training power draw (W)"],
    "base": ["Base model"],
    "access": ["Model accessibility"],
    "country": ["Country (of organization)", "Country (from Organization)"],
    "org_cat": ["Organization categorization", "Organization categorization (from Organization)"],
    "confidence": ["Confidence"],
    "citations": ["Citations"],
    "link": ["Link"],
    "reference": ["Reference"],
}


def resolve_columns(df: pd.DataFrame) -> dict[str, str | None]:
    found = {}
    for key, options in COL.items():
        found[key] = next((c for c in options if c in df.columns), None)
    return found


def cell(row, col):
    if col is None:
        return None
    v = row[col]
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).strip()
    return s or None


def to_decimal(v) -> Decimal | None:
    if v is None:
        return None
    try:
        d = Decimal(str(v).replace(",", ""))
    except InvalidOperation:
        return None
    if d.is_nan():
        return None
    return d


def dec_literal(d: Decimal) -> Literal:
    if d == d.to_integral_value():
        return Literal(format(d.quantize(Decimal(1)), "f"), datatype=XSD.decimal)
    return Literal(format(d.normalize(), "f"), datatype=XSD.decimal)


def int_literal(d: Decimal) -> Literal:
    return Literal(int(d), datatype=XSD.integer)


def double_literal(d: Decimal) -> Literal:
    return Literal(repr(float(d)).upper().replace("E+", "E"), datatype=XSD.double)


def iri(kind: str, name: str) -> URIRef:
    return URIRef(f"{ARA}{kind}/{slug(name)}")


def load_links(path: Path) -> dict[tuple[str, str], dict]:
    links = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            names = [r["name"]] + [a for a in (r.get("aliases") or "").split("|") if a]
            for n in names:
                links[(r["kind"], slug(n))] = r
    return links


def add_links(g: Graph, node: URIRef, kind: str, name: str, links, used: dict) -> None:
    r = links.get((kind, slug(name)))
    if not r:
        return
    pred = OWL.sameAs if r["relation"] == "sameAs" else SKOS.closeMatch
    if r["wikidata"]:
        target = WD[r["wikidata"]]
        if pred == OWL.sameAs:
            # one Wikidata item may only be owl:sameAs one of our individuals
            if target in used and used[target] != node:
                raise ValueError(f"{target} already sameAs {used[target]}, refusing {node}")
            used[target] = node
        g.add((node, pred, target))
    if r["dbpedia"]:
        g.add((node, pred, DBR[r["dbpedia"]]))


def all_different(g: Graph, members) -> None:
    members = sorted(set(members))
    if len(members) < 2:
        return
    b = BNode()
    lst = BNode()
    Collection(g, lst, members)
    g.add((b, RDF.type, OWL.AllDifferent))
    g.add((b, OWL.distinctMembers, lst))


def convert(csv_path: Path, links_path: Path) -> tuple[Graph, dict]:
    df = pd.read_csv(csv_path, dtype=str, keep_default_na=False, na_values=[""])
    cols = resolve_columns(df)
    missing_cols = [k for k, v in cols.items() if v is None]
    links = load_links(links_path)
    used_sameas: dict = {}

    g = Graph()
    g.bind("ara", ARA)
    g.bind("ara-o", ARA_O)
    g.bind("owl", OWL)
    g.bind("skos", SKOS)
    g.bind("dcterms", DCTERMS)
    g.bind("schema", SCHEMA)
    g.bind("wd", WD)
    g.bind("dbr", DBR)

    stats = Counter()
    stats["rows"] = len(df)

    # ---- pass 1: model IRIs (handle duplicate names) and name index for base-model matching
    model_iri: list[URIRef] = []
    by_name: dict[str, URIRef] = {}
    seen = Counter()
    for _, row in df.iterrows():
        name = cell(row, cols["model"]) or "unnamed"
        s = slug(name)
        seen[s] += 1
        node = URIRef(f"{ARA}model/{s}" + (f"-{seen[s]}" if seen[s] > 1 else ""))
        model_iri.append(node)
        by_name.setdefault(name.strip().lower(), node)
        by_name.setdefault(s, node)
    stats["duplicate_model_names"] = sum(c - 1 for c in seen.values() if c > 1)

    # ---- organisation facts are voted across rows, so each org gets one country / one category
    org_country_votes: dict[str, Counter] = defaultdict(Counter)
    org_cat_votes: dict[str, Counter] = defaultdict(Counter)
    org_label: dict[str, str] = {}
    hardware_nodes: dict[str, str] = {}
    datasets, tasks = set(), set()
    stub_bases: dict[str, str] = {}
    collab_teams: set[frozenset] = set()

    for idx, row in df.iterrows():
        m = model_iri[idx]
        name = cell(row, cols["model"]) or "unnamed"
        g.add((m, RDF.type, O.AIModel))
        g.add((m, O.modelName, Literal(name)))
        g.add((m, RDFS.label, Literal(name)))
        g.add((m, DCTERMS.source, EPOCH))
        add_links(g, m, "model", name, links, used_sameas)

        # organisations
        orgs = split_multi(cell(row, cols["org"]))
        for o in orgs:
            org_label.setdefault(slug(o), o)
            g.add((m, O.developedBy, iri("org", o)))
        if len(orgs) > 1:
            stats["models_with_multiple_orgs"] += 1
            collab_teams.add(frozenset(iri("org", o) for o in orgs))
        countries = [c for c in (country_name(x) for x in split_multi(cell(row, cols["country"]))) if c]
        cats = [ORG_CATEGORY.get(c.lower()) for c in split_multi(cell(row, cols["org_cat"]))]
        for i, o in enumerate(orgs):
            if len(countries) == len(orgs):
                org_country_votes[slug(o)][countries[i]] += 1
            elif len(set(countries)) == 1:
                org_country_votes[slug(o)][countries[0]] += 1
            if len(cats) == len(orgs) and cats[i]:
                org_cat_votes[slug(o)][cats[i]] += 1
            elif len(set(cats)) == 1 and cats[0]:
                org_cat_votes[slug(o)][cats[0]] += 1

        # domains -> subclasses
        for d in split_multi(cell(row, cols["domain"])):
            cls = DOMAIN_CLASS.get(d.lower())
            if cls:
                g.add((m, RDF.type, O[cls]))

        for t in split_multi(cell(row, cols["task"])):
            node = iri("task", t)
            tasks.add((node, t))
            g.add((m, O.performsTask, node))

        for ds in split_multi(cell(row, cols["dataset"])):
            node = iri("dataset", ds)
            datasets.add((node, ds))
            g.add((m, O.trainedWith, node))

        # publication date
        d = cell(row, cols["date"])
        if d:
            try:
                g.add((m, O.publicationDate, Literal(pd.to_datetime(d).date().isoformat() + "T00:00:00", datatype=XSD.dateTime)))
            except (ValueError, TypeError):
                stats["bad_dates"] += 1

        # numeric facts
        for key, prop, kind in [
            ("params", O.parameterCount, "dec"),
            ("compute", O.trainingComputeFLOP, "double"),
            ("dataset_size", O.trainingDatasetSize, "dec"),
            ("cost", O.trainingCostUSD2023, "dec"),
            ("hours", O.trainingTimeHours, "dec"),
            ("power", O.trainingPowerDrawW, "dec"),
            ("hw_qty", O.hardwareQuantity, "int"),
            ("citations", O.citationCount, "int"),
        ]:
            v = to_decimal(cell(row, cols[key]))
            if v is None:
                continue
            lit = {"dec": dec_literal, "double": double_literal, "int": int_literal}[kind](v)
            g.add((m, prop, lit))
            stats[f"has_{key}"] += 1

        conf = cell(row, cols["confidence"])
        if conf:
            g.add((m, O.estimateConfidence, Literal(conf)))

        # hardware
        for hw in split_multi(cell(row, cols["hardware"])):
            hs, label = hardware_family(hw)
            hardware_nodes[hs] = label
            g.add((m, O.trainedOn, URIRef(f"{ARA}hardware/{hs}")))
        if cell(row, cols["hardware"]):
            stats["has_hardware"] += 1

        # access level (functional: exactly one value kept)
        acc = access_level(cell(row, cols["access"]))
        if acc:
            g.add((m, O.hasAccessLevel, O[acc]))
            stats["has_access"] += 1
        elif cell(row, cols["access"]):
            stats["unmapped_access"] += 1

        # base model (functional: first value is hasBaseModel, any others only derivedFrom)
        bases = split_multi(cell(row, cols["base"]))
        for i, b in enumerate(bases):
            target = by_name.get(b.strip().lower()) or by_name.get(slug(b))
            if target is None:
                target = URIRef(f"{ARA}model/{slug(b)}")
                stub_bases[str(target)] = b
            if target == m:
                continue
            g.add((m, O.hasBaseModel if i == 0 else O.derivedFrom, target))
        if bases:
            stats["has_base_model"] += 1

        # reference paper
        link = cell(row, cols["link"])
        if link:
            first = link.split(",")[0].strip()
            p = URIRef(f"{ARA}publication/{hashlib.sha1(first.encode()).hexdigest()[:12]}")
            g.add((p, RDF.type, O.Publication))
            g.add((p, SCHEMA.url, Literal(first, datatype=XSD.anyURI)))
            ref = cell(row, cols["reference"])
            g.add((p, RDFS.label, Literal(ref or first)))
            g.add((m, O.hasReferencePaper, p))

    # ---- stub base models (named in 'Base model' but not themselves in the dataset)
    for node, label in stub_bases.items():
        n = URIRef(node)
        if (n, RDF.type, O.AIModel) in g:
            continue
        g.add((n, RDF.type, O.AIModel))
        g.add((n, O.modelName, Literal(label)))
        g.add((n, RDFS.label, Literal(label)))
        g.add((n, RDFS.comment, Literal("Base model named by Epoch but not itself a notable-model row.")))
        stats["stub_base_models"] += 1

    # ---- organisations
    countries_used: dict[str, URIRef] = {}
    for s, label in org_label.items():
        node = URIRef(f"{ARA}org/{s}")
        cat = org_cat_votes[s].most_common(1)[0][0] if org_cat_votes[s] else None
        g.add((node, RDF.type, O[cat] if cat else O.Organization))
        g.add((node, RDFS.label, Literal(label)))
        if org_country_votes[s]:
            c = org_country_votes[s].most_common(1)[0][0]
            cn = iri("country", c)
            countries_used[c] = cn
            g.add((node, O.basedIn, cn))
        add_links(g, node, "org", label, links, used_sameas)

    # ---- hardware and manufacturers
    for hs, label in hardware_nodes.items():
        node = URIRef(f"{ARA}hardware/{hs}")
        g.add((node, RDF.type, O[hardware_kind(label)]))
        g.add((node, RDFS.label, Literal(label)))
        add_links(g, node, "hardware", label, links, used_sameas)
        maker = manufacturer_of(label)
        if maker:
            mn = iri("org", maker)
            g.add((node, O.manufacturedBy, mn))
            if (mn, RDFS.label, None) not in g:
                g.add((mn, RDF.type, O.Company))
                g.add((mn, RDFS.label, Literal(maker)))
                add_links(g, mn, "org", maker, links, used_sameas)
            org_label.setdefault(slug(maker), maker)

    for c, node in countries_used.items():
        g.add((node, RDF.type, O.Country))
        g.add((node, RDFS.label, Literal(c)))
        add_links(g, node, "country", c, links, used_sameas)

    for node, label in datasets:
        g.add((node, RDF.type, O.TrainingDataset))
        g.add((node, RDFS.label, Literal(label)))
    for node, label in tasks:
        g.add((node, RDF.type, O.Task))
        g.add((node, RDFS.label, Literal(label)))

    # ---- unique-name assumption where the T-Box needs it
    # Co-developers of a model must be known to be different for the >= 2 developedBy
    # cardinality (CollaborativeModel). One AllDifferent per model keeps HermiT fast; a
    # single AllDifferent over all ~700 organisations is ~250k inequalities and very slow.
    for team in collab_teams:
        all_different(g, team)
    # Countries and chips: small sets, so one AllDifferent each (stops functional
    # basedIn / manufacturedBy from silently merging two of them).
    all_different(g, list(countries_used.values()))
    all_different(g, [URIRef(f"{ARA}hardware/{h}") for h in hardware_nodes])

    stats["organisations"] = len(org_label)
    stats["countries"] = len(countries_used)
    stats["hardware_families"] = len(hardware_nodes)
    stats["triples"] = len(g)
    stats["missing_columns"] = missing_cols  # type: ignore[assignment]
    return g, dict(stats)


def main(argv: list[str]) -> None:
    if len(argv) != 4:
        print(__doc__)
        raise SystemExit(2)
    g, stats = convert(Path(argv[1]), Path(argv[2]))
    out = Path(argv[3])
    out.parent.mkdir(parents=True, exist_ok=True)
    g.serialize(out, format="turtle")
    out.with_suffix(".stats.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main(sys.argv)
