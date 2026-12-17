"""End-to-end test on a small synthetic fixture (fictional models, not Epoch data).

Run:  pytest -q tests
"""
import csv
import subprocess
import sys
from pathlib import Path

import pytest
from rdflib import RDF, Graph, Namespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from normalize import access_level, hardware_family  # noqa: E402

O = Namespace("http://example.org/ara/ontology#")
M = Namespace("http://example.org/ara/model/")


@pytest.mark.parametrize("raw,expected", [
    ("Open weights (unrestricted)", "OWUnrestricted"),
    ("Open weights (non-commercial)", "OWNonCommercial"),
    ("Open weights (restricted use)", "OWRestricted"),
    ("API access", "APIAccess"),
    ("Hosted access (no API)", "HostedAccess"),
    ("Unreleased", "Unreleased"),
    ("", None),
])
def test_access_level(raw, expected):
    assert access_level(raw) == expected


@pytest.mark.parametrize("raw,slug", [
    ("NVIDIA H100 SXM5 80GB", "nvidia-h100"),
    ("NVIDIA A100 SXM4 40 GB", "nvidia-a100"),
    ("NVIDIA H800", "nvidia-h800"),
    ("NVIDIA A800 PCIe 40 GB", "nvidia-a800"),
    ("NVIDIA Tesla V100 DGXS 32 GB", "nvidia-v100"),
    ("NVIDIA H200 SXM", "nvidia-h200"),
    ("Google TPU v4", "google-tpu-v4"),
    ("Google TPU v5p", "google-tpu-v5p"),
    ("Huawei Ascend 910B", "huawei-ascend-910b"),
])
def test_hardware_family(raw, slug):
    assert hardware_family(raw)[0] == slug


@pytest.fixture(scope="module")
def kg(tmp_path_factory):
    out = tmp_path_factory.mktemp("kg")
    py = sys.executable
    subprocess.run([py, ROOT / "src/convert.py", ROOT / "tests/fixture.csv", ROOT / "data/links.csv",
                    out / "abox.ttl"], check=True, capture_output=True)
    subprocess.run([py, ROOT / "src/reason.py", ROOT / "ontology/ara-ontology.ttl", out / "abox.ttl",
                    out / "kg.ttl"], check=True, capture_output=True)
    g = Graph()
    g.parse(out / "kg.ttl")
    return g


def members(g, cls):
    return {str(s).rsplit("/", 1)[1] for s in g.subjects(RDF.type, O[cls])}


EXPECTED = {
    "SystemicRiskModel": {"alpha-big", "alpha-tune", "beta-closed", "zeta-noaccess"},  # >= 1e25, incl. exactly 1e25
    "OpenModel": {"alpha-big", "alpha-tune", "alpha-tune-2", "gamma-small", "eta-ft-of-missing"},
    "OpenFrontierModel": {"alpha-big", "alpha-tune"},  # zeta has no access level -> unknown, not inferred
    "ClosedModel": {"beta-closed", "delta-hosted", "epsilon-unknown"},  # needs functional + AllDifferent
    "ExportExposedModel": {"alpha-big", "beta-closed", "delta-hosted"},  # TPU / no hardware excluded
    "CollaborativeModel": {"gamma-small"},
    "FineTunedModel": {"alpha-tune", "alpha-tune-2", "eta-ft-of-missing"},
}


@pytest.mark.parametrize("cls", sorted(EXPECTED))
def test_defined_class(kg, cls):
    assert members(kg, cls) == EXPECTED[cls]


def test_not_closed_when_access_unknown(kg):
    # open world: a model with no access level is neither open nor closed
    assert (M["zeta-noaccess"], RDF.type, O.ClosedModel) not in kg
    assert (M["zeta-noaccess"], RDF.type, O.OpenModel) not in kg


def test_just_below_threshold_not_systemic(kg):
    assert (M["delta-hosted"], RDF.type, O.SystemicRiskModel) not in kg  # 9.99e24


def test_transitive_lineage(kg):
    assert (M["alpha-tune-2"], O.derivedFrom, M["alpha-big"]) in kg
    assert (M["alpha-big"], O.isBaseModelOf, M["alpha-tune"]) in kg


def test_subject_to_art51(kg):
    subj = {str(s).rsplit("/", 1)[1] for s in kg.subjects(O.subjectTo, O.EU_AI_Act_Art51)}
    assert subj == EXPECTED["SystemicRiskModel"]
