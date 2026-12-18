"""App tests on the synthetic fixture graph."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    out = tmp_path_factory.mktemp("app")
    py = sys.executable
    subprocess.run([py, ROOT / "src/convert.py", ROOT / "tests/fixture.csv", ROOT / "data/links.csv", out / "abox.ttl"], check=True, capture_output=True)
    subprocess.run([py, ROOT / "src/reason.py", ROOT / "ontology/ara-ontology.ttl", out / "abox.ttl", out / "kg.ttl"], check=True, capture_output=True)
    os.environ["ARA_KG"] = str(out / "kg.ttl")
    os.environ["ARA_CHECKER_LLM"] = "0"
    os.environ["ARA_INFERRED"] = str(out / "inferred-only.ttl")
    sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient
    from app import graphview, kg
    from app.main import app
    kg.graph.cache_clear()
    graphview.index.cache_clear()
    graphview.inferred.cache_clear()
    return TestClient(app)


def test_pages(client):
    assert client.get("/").status_code == 200
    assert "Alpha-Big" in client.get("/?q=alpha").text
    r = client.get("/model/alpha-big")
    assert r.status_code == 200 and "OpenFrontierModel" in r.text and "EU AI Act" in r.text
    assert client.get("/model/nope").status_code == 404
    assert client.get("/checker").status_code == 200


def test_stats(client):
    s = client.get("/api/stats").json()
    assert s["SystemicRiskModel"] == 4 and s["OpenFrontierModel"] == 2


def test_checker(client):
    text = ("Alpha-Big was developed by Lab A and released in July 2024. It has 405 billion parameters, "
            "was trained with 3.8 x 10^25 FLOPs on NVIDIA H100 chips, and its weights are openly available. "
            "It is not a systemic-risk model.")
    d = client.post("/api/check", json={"text": text}).json()
    v = {x["kind"]: x["verdict"] for x in d["verdicts"]}
    assert d["model"] == "Alpha-Big"
    assert v == {"parameters": "supported", "developer": "supported", "year": "supported", "compute": "supported",
                 "open_weights": "supported", "hardware": "supported", "systemic_risk": "contradicted"}


def test_checker_wrong_and_unknown(client):
    d = client.post("/api/check", json={"text": "Beta-Closed was built by Lab A. It has 70 billion parameters and is open source."}).json()
    v = {x["kind"]: x["verdict"] for x in d["verdicts"]}
    assert v["developer"] == "contradicted"
    assert v["parameters"] == "not in graph"
    assert v["open_weights"] == "contradicted"


M = "http://example.org/ara/model/"


def test_graph_views(client):
    assert client.get("/graph").status_code == 200
    g = client.get("/api/graph/frontier").json()
    labels = {n["label"] for n in g["nodes"]}
    assert {"Alpha-Big", "Alpha-Tune", "Beta-Closed", "Zeta-NoAccess"} <= labels
    assert "Gamma-Small" not in labels  # below 1e25
    # the hasValue axiom's subjectTo links exist only because of the reasoner
    sub = [e for e in g["edges"] if e["pred"] == "subjectTo"]
    assert len(sub) == 4 and all(e["inferred"] for e in sub)
    m = client.get("/api/graph/model/alpha-tune").json()
    assert any(e["pred"] == "hasBaseModel" and e["to"] == M + "alpha-big" for e in m["edges"])
    assert client.get("/api/graph/model/nope").status_code == 404
    assert client.get("/api/graph/search?q=alpha&kind=model").json()[0]["label"].startswith("Alpha")


def test_trace_path(client):
    found = client.get(f"/api/trace/path?a={M}alpha-tune-2&b={M}alpha-big&hops=3").json()
    assert found["result"]["found"] and found["result"]["hops"] == 1  # transitive derivedFrom is a shortcut
    assert found["steps"][-1]["status"] == "ok"
    miss = client.get(f"/api/trace/path?a={M}alpha-tune-2&b=http://example.org/ara/country/germany&hops=1").json()
    assert not miss["result"]["found"] and miss["steps"][-1]["status"] == "fail"
    assert client.get(f"/api/trace/path?a={M}nope&b={M}alpha-big").status_code == 404


@pytest.mark.parametrize("slug,rule,verdict", [
    ("alpha-big", "systemic", "yes"),
    ("zeta-noaccess", "systemic", "yes"),       # exactly 1e25
    ("delta-hosted", "systemic", "no"),         # 9.99e24
    ("epsilon-unknown", "systemic", "unknown"), # no compute: open world
    ("zeta-noaccess", "open_frontier", "unknown"),
    ("alpha-big", "open_frontier", "yes"),
    ("beta-closed", "export", "yes"),
    ("gamma-small", "collaborative", "yes"),
    ("alpha-tune-2", "lineage", "yes"),
    ("alpha-big", "lineage", "no"),
])
def test_trace_rules(client, slug, rule, verdict):
    t = client.get(f"/api/trace/rule/{slug}?rule={rule}").json()
    assert t["result"]["verdict"] == verdict
    assert t["steps"][-1].get("final")


def test_checker_chip_family_and_generic_developer():
    from app import checker
    assert checker._chip("H20") != checker._chip("NVIDIA H200")
    assert checker._chip("TPU v4") == checker._chip("Google TPU v4")
    assert checker._chip("A100") == checker._chip("NVIDIA A100 SXM4 80 GB")
    devs = [c for c in checker.extract_rules("It was developed by AI researchers.") if c.kind == "developer"]
    assert devs == []



def test_trace_path_wording(client):
    miss = client.get(f"/api/trace/path?a={M}alpha-tune-2&b=http://example.org/ara/country/germany&hops=1").json()
    assert "1 hops" not in miss["steps"][-1]["text"] and "1 hops" not in miss["result"]["text"]


def test_route_prefers_forward_links():
    from app import trace
    # a forward hop is cheaper than stepping back from a shared chip to another model
    assert trace._cost("m", "m", trace.O + "trainedOn") < trace._cost("chip", "other", trace.O + "trainedOn")


def test_ruler_marks_threshold_and_model(client):
    r = client.get("/api/ruler", params={"model": "alpha-big", "claim": "3.8e25"})
    assert r.status_code == 200
    svg = r.json()["svg"]
    assert svg.startswith("<svg") and "Article 51 presumption" in svg
    assert "Alpha-Big" in svg and "claim" in svg
    assert "href='/model/alpha-big'" in client.get("/").text


def test_race(client):
    pts = client.get("/api/race").json()
    assert pts and all({"slug", "year", "log", "risk"} <= set(p) for p in pts)
    assert any(p["slug"] == "alpha-big" and p["risk"] for p in pts)
    assert "The race to 10" in client.get("/").text


def test_play_question(client):
    assert client.get("/play").status_code == 200
    for seed in range(8):
        q = client.get(f"/api/play/question?seed={seed}").json()
        assert q["rule"] in ("systemic", "open_frontier", "export", "collaborative", "lineage")
        assert "verdict" not in str(q)  # the answer is not sent with the question
        t = client.get(f"/api/trace/rule/{q['slug']}?rule={q['rule']}").json()
        assert t["result"]["verdict"] in ("yes", "no", "unknown")


def test_whatif_uses_hermit(client):
    assert client.get("/whatif").status_code == 200
    big = client.get("/api/whatif?compute=3e25&access=open&chip=nvidia-h100&labs=2&base=1").json()
    assert {"SystemicRiskModel", "OpenFrontierModel", "ExportExposedModel", "CollaborativeModel", "FineTunedModel"} <= set(big["inferred"])
    assert big["subject_to"] == ["EU AI Act, Article 51"]
    small = client.get("/api/whatif?compute=1e23&access=api&chip=nvidia-h20&labs=1").json()
    st = {c["class"]: c["status"] for c in small["classes"]}
    assert st["ClosedModel"] == "yes" and st["SystemicRiskModel"] == "no" and st["ExportExposedModel"] == "no"
    blank = client.get("/api/whatif?labs=0").json()
    st = {c["class"]: c["status"] for c in blank["classes"]}
    assert st["SystemicRiskModel"] == "unknown" and st["OpenModel"] == "unknown" and st["ClosedModel"] == "unknown"
