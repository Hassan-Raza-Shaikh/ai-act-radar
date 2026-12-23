"""Run every query in queries/ on the GraphDB SPARQL endpoint and compare the
answers with the rdflib results saved in out/results/ (rubric items 8 and 12).

    python src/graphdb_check.py [endpoint]

Writes out/graphdb/<query>.csv and out/graphdb/report.json. Two things SPARQL leaves
open are not counted as differences: the order of names inside a GROUP_CONCAT list,
and which example SAMPLE picks (cq06). CQ11-CQ13 call Wikidata/DBpedia live and their
saved files have other columns, so only their GraphDB answers are recorded.
A file in queries/graphdb/ replaces the query of the same name.
"""
import csv
import io
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out/graphdb"
ENDPOINT = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:7200/repositories/ara"
FEDERATED = {"cq11", "cq12", "cq13"}


def norm(v: str) -> str:
    """1.0E25, 1e+25 and 1e25 are the same number; true and 1 stay different."""
    try:
        return f"{float(v):.9g}"
    except ValueError:
        return ", ".join(sorted(v.strip().split(", ")))


def rows(text: str) -> list[tuple]:
    table = csv.DictReader(io.StringIO(text))
    return sorted(tuple(norm(v) for k, v in r.items() if k != "example") for r in table)


def run(q: Path) -> dict:
    special = ROOT / f"queries/graphdb/{q.name}"
    q = special if special.exists() else q
    body = urllib.parse.urlencode({"query": q.read_text()}).encode()
    req = urllib.request.Request(ENDPOINT, body, {"Accept": "text/csv"})
    t0 = time.time()
    try:
        text = urllib.request.urlopen(req, timeout=55).read().decode()
    except (urllib.error.URLError, TimeoutError) as e:
        detail = e.read().decode()[:300] if hasattr(e, "read") else ""
        return {"query": q.stem, "error": f"{e} {detail}"}
    (OUT / f"{q.stem}.csv").write_text(text)
    got = rows(text)
    if q.stem in FEDERATED:
        return {"query": q.stem, "seconds": round(time.time() - t0, 3), "graphdb_rows": len(got), "live": True}
    want = rows((ROOT / f"out/results/{q.stem}.csv").read_text())
    return {"query": q.stem, "seconds": round(time.time() - t0, 3), "graphdb_rows": len(got),
            "rdflib_rows": len(want), "identical": got == want,
            "only_graphdb": [r for r in got if r not in want][:5],
            "only_rdflib": [r for r in want if r not in got][:5]}


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    files = sorted((ROOT / "queries").glob("*.rq"))
    report = [run(q) for q in files if q.stem not in FEDERATED]
    with ThreadPoolExecutor(2) as pool:  # GraphDB Free answers two queries at a time
        report += pool.map(run, [q for q in files if q.stem in FEDERATED])
    (OUT / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    for r in report:
        print(json.dumps(r, ensure_ascii=False)[:900])
