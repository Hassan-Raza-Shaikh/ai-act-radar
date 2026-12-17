"""Check every Wikidata ID in data/links.csv: prints its English label next to our name.

Needs internet access. Run:  python src/verify_links.py data/links.csv
Look down the list for any row where the label is not the entity you meant.
"""
import csv
import json
import sys
import urllib.parse
import urllib.request

ENDPOINT = "https://query.wikidata.org/sparql"


def main(path: str) -> None:
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    ids = sorted({r["wikidata"] for r in rows if r["wikidata"]})
    q = "SELECT ?i ?l WHERE { VALUES ?i { %s } ?i rdfs:label ?l FILTER(lang(?l)='en') }" % " ".join(f"wd:{i}" for i in ids)
    url = ENDPOINT + "?" + urllib.parse.urlencode({"query": q, "format": "json"})
    req = urllib.request.Request(url, headers={"User-Agent": "ai-act-radar-student-project/1.0"})
    data = json.load(urllib.request.urlopen(req, timeout=60))
    labels = {b["i"]["value"].rsplit("/", 1)[1]: b["l"]["value"] for b in data["results"]["bindings"]}
    for r in rows:
        if r["wikidata"]:
            lab = labels.get(r["wikidata"], "?? NOT FOUND")
            flag = "" if r["name"].lower() in lab.lower() or lab.lower() in r["name"].lower() else "   <-- check"
            print(f"{r['kind']:9s} {r['name']:28s} {r['wikidata']:12s} {lab}{flag}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/links.csv")
