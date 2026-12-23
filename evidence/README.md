# Evidence for the Protégé and GraphDB rubric items

Tools: Protégé 5.6.9 with HermiT, and GraphDB 10.8.14 Free in Docker. All screenshots are from
23 December 2026. The steps to repeat them are in the project README.

| Rubric item | Files | What they show |
|---|---|---|
| 5. Ontology visualization | `05a`, `05b` | OWLViz class tree before and after reasoning. The four kinds of organisation become subclasses of Organization only after HermiT runs. |
| 6. Graph validation in Protégé | `06a`, `06b-*`, `protege-hermit-log.txt` | The loaded graph has 11,889 axioms, 36 classes, 15 object properties, 11 data properties and 3,108 individuals. HermiT finds it consistent in 170 seconds. |
| 8. Validation and visualization in GraphDB | `08a`, `08b`, `08c`, `../out/graphdb/shacl-report.ttl` | Class hierarchy, class relationships and visual graph. SHACL validation conforms. As a control, raising the threshold in the shape to 1e26 gave 22 violations, the same number a separate SPARQL count gave. |
| 9. Reasoning scenarios in Protégé | `09a` to `09h` | See the next table. |
| 11. Published graph with SPARQL endpoint | `11a`, `11b`, `11c` | Repository `ara` with 28,955 triples at `http://localhost:7200/repositories/ara`, and the web app reading from it. The endpoint is on this computer only, not on the public internet. |
| 12. SPARQL queries in GraphDB | `12a` to `12e`, `../out/graphdb/report.json` | CQ1, CQ2 and CQ8, plus live federated queries to DBpedia (CQ13) and Wikidata (CQ11). |

## Reasoning scenarios

| Scenario | File | Result in Protégé |
|---|---|---|
| Classification by compute | `09a` | 26 systemic-risk models |
| Class built from other classes | `09b` | 6 open frontier models |
| Why a model is in a class | `09c` | Justifications for Llama 3.1-405B as an open frontier model |
| Missing data (open world) | `09d` | 522 models are proven not to be systemic risk. Another 600 of the 1,148 stay undecided because their compute is not recorded. |
| Lineage (transitive property) | `09e` | Four models derive from GPT-4o. Only GPT-4o (Aug 2024) is stated directly. |
| Missing data, small example | `09f` | Of nine models only BLOOM-176B is proven not to be systemic risk |
| Contradiction | `09g`, `09h` | A made-up test chip typed as both GPU and TPU makes the ontology inconsistent, and Protégé names the three axioms responsible |

`09e` and `09f` use `protege/ara-scenarios.ttl`, which holds nine real models. The lineage query was too
slow on the full graph: it had not finished after about two minutes when it was stopped. `09g` and
`09h` use `protege/ara-inconsistent.ttl`. The test chip exists only there, not in the project's graph.

## Class counts

The counts are the same in the Python reasoning step, Protégé and GraphDB.

| Class | Count |
|---|---|
| Systemic-risk model | 26 |
| Open frontier model | 6 |
| Export-exposed model | 124 |
| Collaborative model | 295 |
| Fine-tuned model | 144 |
| Open-weight model | 352 |
| Closed model | 501 |

## Differences found

- Protégé counts 36 classes and 15 object properties. 29 and 12 of them are ours; the other 7 and 3 are
  reused from standard vocabularies such as schema.org, PROV and ORG.
- The 12 local queries give the same answers in GraphDB and rdflib (ignoring list order and the
  free choice of example in CQ6).
- CQ11 timed out and CQ13 returned nothing in GraphDB as first written. The versions in
  `queries/graphdb/` work there.
- The web app failed on GraphDB at first, then marked 519 of 548 models as systemic risk because
  of how one query was written. Both faults are fixed and it now shows 26.
