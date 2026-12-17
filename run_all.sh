#!/usr/bin/env bash
# Full pipeline: CSV -> A-Box -> HermiT -> materialised KG -> CQ results.
set -euo pipefail
cd "$(dirname "$0")"
python src/convert.py data/notable_ai_models.csv data/links.csv out/abox.ttl
python src/reason.py ontology/ara-ontology.ttl out/abox.ttl out/kg-inferred.ttl
python src/run_queries.py out/kg-inferred.ttl --out out/results "$@"   # add --federated for CQ11-13
echo "Done. Load out/kg-inferred.ttl into GraphDB, or run: uvicorn app.main:app --reload"
