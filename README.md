# AI Act Radar

AI311 Knowledge Representation and Problem Solving, Fall 2026, Team 11
Hassan Raza (2024229), Hamza Arif (2024206). Instructor: Engr. Aneeqa Ramzan.

Epoch AI's *Notable AI Models* dataset turned into an OWL ontology and RDF knowledge
graph in which **HermiT classifies models into EU AI Act and export-control
categories**. Organisations, chips, countries and some models are linked to Wikidata
and DBpedia for federated queries. A FastAPI web app offers model lookup, an
**LLM answer checker**, a time-lapse of the race to 10^25 FLOP, a quiz against the reasoner and a
build-a-model sandbox classified live by HermiT.

## Layout

```
ontology/ara-ontology.ttl   T-Box: 29 classes (22 named + 7 defined), 12 object + 11 datatype properties
ontology/ara-shapes.ttl     SHACL checks for the graph, run by GraphDB
data/notable_ai_models.csv  Epoch AI download (CC BY 4.0), 1,104 rows x 48 columns, sha256 5e0ae390…
data/links.csv              hand-made owl:sameAs / skos:closeMatch table to Wikidata + DBpedia
src/convert.py              CSV -> A-Box (out/abox.ttl)
src/reason.py               HermiT via owlready2 -> materialised graph (out/kg-inferred.ttl)
src/run_queries.py          runs queries/*.rq -> out/results/*.csv
src/graphdb_check.py        runs the queries on GraphDB, compares with rdflib -> out/graphdb/
src/protege_input.py        builds the files in protege/ for Protégé
src/verify_links.py         prints the Wikidata label of every linked ID (needs internet)
queries/cq01..cq13.rq       the 13 competency questions (+ coverage.rq, unknown_status.rq)
queries/graphdb/            CQ11 and CQ13 rewritten for GraphDB's federation
protege/                    the graph and two small scenario files for Protégé
evidence/                   Protégé and GraphDB screenshots, by rubric item
app/                        FastAPI web app (race, play, build a model, graph view, LLM answer checker)
tests/                      50 tests (pipeline + app) on a synthetic fixture (fictional models)
out/                        generated graph, reasoning report and query results
report/                     IEEE report: LaTeX source, refs.bib, figures and the compiled PDF
demo/                       demo videos (ai-act-radar-demo-rubric.mp4 is the 88-second one for review)
ui-screenshots/             screenshots of every page of the app
```

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # Java 11+ must be installed for HermiT
./run_all.sh                             # convert -> reason (~3 min) -> queries
./run_all.sh --federated                 # also CQ11-CQ13 (calls Wikidata + DBpedia)
pytest -q tests                          # 50 tests
uvicorn app.main:app --reload            # http://127.0.0.1:8000
```

**Hosted demo.** `Dockerfile` packages the app with a Java runtime, so HermiT also runs online, and
`vercel.json` tells Vercel to run that container. It serves the materialised graph from memory (no GraphDB)
and the answer checker uses its rules only. Try it locally with
`docker build -t ai-act-radar . && docker run --rm -p 8000:80 ai-act-radar`.

**GraphDB.** We use GraphDB 10.8.14 in Docker, whose Free edition needs no licence file
(versions 11 and later do). The user agent is set because Wikidata refuses GraphDB's default one.

```bash
docker run -d --name ara-graphdb -p 127.0.0.1:7200:7200 -e GDB_HEAP_SIZE=2g \
  -e GDB_JAVA_OPTS='-Dhttp.agent=sparql-federation-client/1.0 -Dgraphdb.external-url=http://localhost:7200/' \
  -v ara-graphdb-home:/opt/graphdb/home ontotext/graphdb:10.8.14
curl -F "config=@graphdb-ara-config.ttl" localhost:7200/rest/repositories
curl -H 'Content-Type: text/turtle' --data-binary @out/kg-inferred.ttl localhost:7200/repositories/ara/statements
python src/graphdb_check.py              # runs all 15 queries on GraphDB, compares with rdflib
ARA_SPARQL=http://localhost:7200/repositories/ara uvicorn app.main:app   # the app on GraphDB
```

The Workbench is at http://localhost:7200 and the SPARQL endpoint at
http://localhost:7200/repositories/ara. The ruleset is *empty* because HermiT already materialised
the graph. `queries/graphdb/` holds the versions of CQ11 and CQ13 that work with GraphDB's
federation. `ontology/ara-shapes.ttl` holds SHACL checks; GraphDB runs them with
`curl -H 'Content-Type: text/turtle' --data-binary @ontology/ara-shapes.ttl localhost:7200/rest/repositories/ara/validate/text`.

**Federated results already in `out/results/`.** On 16 Dec 2026 CQ11 and CQ12 were run
in two steps (the local half on our graph, the remote half on query.wikidata.org, joined on
the Wikidata IDs): see `cq11_wikidata.csv` and `cq12_wikidata.csv`. CQ13 was rewritten so the
`SERVICE` block only sees the DBpedia country IRIs (rdflib otherwise sends extra variables and
DBpedia returns blanks); its result is `cq13_dbpedia.csv`. All 69 Wikidata IDs in
`data/links.csv` were checked against their live labels.

**Protégé.** Run `python src/protege_input.py`, open `protege/ara-protege.ttl` in Protégé 5.6.9,
then *Reasoner → HermiT → Start reasoner* (about 3 minutes). It holds the T-Box, the facts the
rules depend on, and labels. `protege/ara-inconsistent.ttl` has one chip that is both a GPU and a
TPU, so HermiT must reject it. For OWLViz, set the path of Graphviz's `dot` in the settings.
The scripted pipeline uses the same reasoner through owlready2.

**Evidence.** `evidence/` has the Protégé and GraphDB screenshots; see `evidence/README.md`.

**Graph view.** Open http://127.0.0.1:8000/graph. It starts with every systemic-risk
model and its labs, countries and chips; dashed links were added by HermiT. Three tabs:

- *Explore*: show any model's neighbourhood; double-click a node to pull in its neighbours.
- *Find a path*: a breadth-first search between any two nodes. Each hop lights up the
  links it follows (amber); a path that is found turns green, and "no path" shows in red.
- *Check a rule*: walks the property path behind one defined class for one model
  (systemic risk, open frontier, export-controlled chips, collaborative, fine-tuned,
  country) and ends with green (in the class), red (not in it) or grey (data missing,
  so the open-world reasoner cannot decide).

The page uses vis-network, vendored in `app/static/vis-network/` so it works offline.
The graph is read once with SPARQL into a small in-memory index (`app/graphview.py`),
so searches answer instantly; the traces are in `app/trace.py`.

**The race (home page).** Every model with a compute figure and a date, plotted by release
date against training compute (`/api/race`). It replays from 2010 once per visit; each model the
reasoner put in `SystemicRiskModel` is named as it crosses the red line. The dashed step line is the
frontier (largest run so far).

**Play: out-reason the reasoner** (`/play`). A random real model and one defined class; you answer
yes, no or "the reasoner can't tell". The answer key is the same rule trace the graph view uses
(`/api/trace/rule`), and the wanted answer is drawn first so all three buttons come up about equally.
Keys Y, N and U answer.

**Build a model** (`/whatif`, `app/whatif.py`). Describe an imaginary model (compute, access, chip,
number of labs, base model). The app adds that one individual to the T-Box and runs HermiT on it, so
the classes come from the reasoner in about half a second. Facts left out stay out: the page shows
*not inferred* when the facts fail a definition and *unknown* when a fact it needs is missing.

**Answer checker with Claude.** Claims are extracted with rules by default. If the
`anthropic` package is installed and you have credentials (`ant auth login`, or set
`ANTHROPIC_API_KEY`), the checker asks Claude (`claude-opus-5-5`) to extract the claims
instead and falls back to the rules on any error. Set `ARA_CHECKER_LLM=0` to force rules.

## Results on the real data (download of 16 Dec 2026)

Coverage (`coverage.rq`): 1,104 models; training compute reported for 548 (556 not
reported), hardware for 371, access level for 853, base model for 144. These match
the figures in the proposal. HermiT found the graph consistent.

| Defined class (reasoner)  | Members | Rule from the brief |
|---|---:|---|
| SystemicRiskModel (≥ 1e25 FLOP) | 26 | datatype range restriction, ⊑ subjectTo value Art. 51 |
| OpenModel | 352 | existential restriction over an enumeration |
| OpenFrontierModel | 6 | intersection |
| ClosedModel | 501 | complement |
| ExportExposedModel | 124 | existential (range) restriction over an enumerated class |
| CollaborativeModel | 295 | cardinality restriction (≥ 2 developedBy) |
| FineTunedModel | 144 | existential restriction |

Every count above was cross-checked against the CSV with pandas, and the CQ8 medians
match pandas' medians exactly. Answers that depend on compute or hardware are lower
bounds: a model with no compute figure is neither systemic-risk nor below the
threshold (`unknown_status.rq` lists the 556).

## Design notes (worth mentioning in the report)

* **xsd:date is not in the OWL 2 datatype map**, so HermiT rejects it. `publicationDate`
  is stored as `xsd:dateTime` at midnight. SPARQL `YEAR()` works the same.
* **Unique names.** OWL does not assume two IRIs are different. `CollaborativeModel`
  (≥ 2 developers) needs each model's co-developers declared `owl:AllDifferent`; the
  access levels, countries and chips are also declared all different, so the functional
  properties cannot merge them and `ClosedModel` becomes provable.
* **Reasoning input.** HermiT gets the T-Box plus only the facts the defined classes
  depend on (types, developedBy, basedIn, trainedOn, manufacturedBy, hasAccessLevel,
  base-model links, compute). Labels, citations, tasks, datasets and `owl:sameAs` links
  are left out of the reasoner's input and kept in the output. Results are identical
  to reasoning over everything, and it runs in ~3 minutes instead of ~9.
* **Base models outside the dataset.** 44 base models (e.g. Llama 3.1-70B) are named in
  the *Base model* column but are not notable rows; they become stub `AIModel`s without
  `dcterms:source`, so lineage still works (CQ3) and coverage counts exclude them.
* **Name variants stay separate** (Google, Google Brain, Google DeepMind), as in Epoch.
  `src/convert.py` refuses to link two of our individuals to the same Wikidata item.
* **Links to check by hand.** Rows in `data/links.csv` marked "verify with
  verify_links.py" were not in the proposal's table; run `python src/verify_links.py`.
