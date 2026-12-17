"""Run the competency-question queries against the materialised graph.

Usage:
    python src/run_queries.py out/kg-inferred.ttl [--federated] [--out out/results]

Local queries (CQ1-CQ10, coverage) run in RDFLib. With --federated, CQ11-CQ13 are
also run; their SERVICE clauses call Wikidata and DBpedia, so this needs internet
access (or run them in GraphDB instead).
"""
from __future__ import annotations

import argparse
import csv
import time
from pathlib import Path

from rdflib import Graph

QDIR = Path(__file__).resolve().parent.parent / "queries"
FEDERATED = {"cq11", "cq12", "cq13"}


def run(graph: Graph, qfile: Path, outdir: Path) -> int:
    t0 = time.time()
    res = graph.query(qfile.read_text())
    rows = list(res)
    outdir.mkdir(parents=True, exist_ok=True)
    with open(outdir / f"{qfile.stem}.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow([str(v) for v in res.vars])
        for r in rows:
            w.writerow(["" if v is None else str(v) for v in r])
    print(f"{qfile.stem:16s} {len(rows):5d} rows  {time.time() - t0:6.2f}s")
    return len(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("graph")
    ap.add_argument("--federated", action="store_true")
    ap.add_argument("--out", default="out/results")
    a = ap.parse_args()
    g = Graph()
    g.parse(a.graph)
    for q in sorted(QDIR.glob("*.rq")):
        if q.stem in FEDERATED and not a.federated:
            continue
        run(g, q, Path(a.out))


if __name__ == "__main__":
    main()
