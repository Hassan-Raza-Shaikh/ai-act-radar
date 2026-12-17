"""LLM answer checker: verify a chatbot's claims about an AI model against the graph.

Claims are extracted from free text with rules (always available). If the
`anthropic` package is installed and credentials are configured (`ant auth login`,
or ANTHROPIC_API_KEY), Claude extracts them instead, which handles freer wording.
Every claim gets a verdict:
  supported     the graph holds the fact and it matches
  contradicted  the graph holds the fact and it does not match
  not in graph  Epoch does not report this fact, so it cannot be checked (open world)
"""
from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass

from . import kg

import sys as _sys
_sys.path.insert(0, str(kg.ROOT / "src"))
from normalize import hardware_family  # noqa: E402

SCALE = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "billion": 1e9, "b": 1e9,
         "trillion": 1e12, "t": 1e12}
MONTHS = "january february march april may june july august september october november december".split()


@dataclass
class Claim:
    kind: str          # parameters | developer | year | compute | open_weights | hardware | systemic_risk
    value: object
    text: str          # the words the claim came from


@dataclass
class Verdict:
    kind: str
    claimed: str
    verdict: str
    graph_value: str | None
    note: str = ""


# ---------------------------------------------------------------- extraction (rules)

def _num(s: str) -> float:
    return float(s.replace(",", ""))


def extract_rules(text: str) -> list[Claim]:
    t = text.replace("×", "x").replace("−", "-")
    out: list[Claim] = []

    for m in re.finditer(r"(\d[\d,]*(?:\.\d+)?)\s*(trillion|billion|million|thousand|[tbmk])\b[\s-]*(?:parameters|params)", t, re.I):
        out.append(Claim("parameters", _num(m.group(1)) * SCALE[m.group(2).lower()], m.group(0)))

    m = re.search(r"(?i:developed|built|created|trained|released|made|introduced)\s+(?i:by)\s+([A-Z][\w.&'-]*(?:\s+(?:[A-Z][\w.&'-]*|AI|and|&))*)", t)
    if m:
        name = re.sub(r"\s+(and|&)$", "", m.group(1).strip())
        # "developed by AI researchers": a generic word followed by a lowercase noun is not a lab name
        generic = name.lower() in {"ai", "the", "a", "an", "researchers", "scientists", "engineers"}
        if not generic:
            out.append(Claim("developer", name, m.group(0)))

    m = re.search(r"(?:released|published|launched|introduced|announced|came out)\b[^.]{0,30}?\b((?:%s)\s+)?((?:19|20)\d\d)" % "|".join(MONTHS), t, re.I)
    if m:
        out.append(Claim("year", int(m.group(2)), m.group(0)))

    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(?:x|\*)\s*10\s*\^?\s*(\d+)\s*(?:FLOPs?|floating)", t, re.I):
        out.append(Claim("compute", float(m.group(1)) * 10 ** int(m.group(2)), m.group(0)))
    for m in re.finditer(r"(\d+(?:\.\d+)?e\+?\d+)\s*FLOPs?", t, re.I):
        out.append(Claim("compute", float(m.group(1)), m.group(0)))
    for m in re.finditer(r"\b10\s*\^\s*(\d+)\s*FLOPs?", t, re.I):
        if not any(c.kind == "compute" for c in out):
            out.append(Claim("compute", float(10 ** int(m.group(1))), m.group(0)))

    if re.search(r"\b(not open|closed[- ]source|closed[- ]weights?|api[- ]only|only (?:available )?(?:via|through) (?:an |the )?api|weights (?:are|were) not (?:publicly )?released)\b", t, re.I):
        out.append(Claim("open_weights", False, "closed"))
    elif re.search(r"\b(open[- ]weights?|open[- ]source|weights (?:are|were) (?:openly |publicly |freely )?(?:released|available)|openly (?:released|available) weights|downloadable weights)\b", t, re.I):
        out.append(Claim("open_weights", True, "open"))

    for m in re.finditer(r"\b(?:NVIDIA\s+)?(A100|A800|H100|H800|H200|H20|V100|B200|GB200|TPU\s*v\d+\w*|Ascend\s*\d+\w*)\b", t, re.I):
        out.append(Claim("hardware", m.group(1), m.group(0)))

    if re.search(r"systemic[- ]risk", t, re.I):
        neg = re.search(r"(not|no|isn't|doesn't|below)[^.]{0,40}systemic[- ]risk", t, re.I)
        out.append(Claim("systemic_risk", not bool(neg), "systemic risk"))
    return out


# ---------------------------------------------------------------- extraction (Claude, optional)

def extract_llm(text: str) -> list[Claim] | None:
    """Use Claude to extract claims. Returns None when the SDK or credentials are missing."""
    if os.environ.get("ARA_CHECKER_LLM", "1") == "0":
        return None
    try:
        import anthropic
        from pydantic import BaseModel
    except ImportError:
        return None

    class Extracted(BaseModel):
        model_name: str | None
        parameter_count: float | None
        developers: list[str]
        release_year: int | None
        training_compute_flop: float | None
        open_weights: bool | None
        training_hardware: list[str]
        systemic_risk_under_eu_ai_act: bool | None

    try:
        client = anthropic.Anthropic()
        resp = client.messages.parse(
            model="claude-opus-5-5",
            max_tokens=2000,
            output_config={"effort": "low"},
            messages=[{"role": "user", "content":
                       "Extract only the factual claims that this chatbot answer makes about one AI model. "
                       "Leave a field null or empty when the answer does not state it; do not add facts of your own. "
                       "Numbers must be plain numbers (e.g. 405e9, 3.8e25).\n\n<answer>\n" + text + "\n</answer>"}],
            output_format=Extracted,
        )
    except Exception:  # noqa: BLE001 - no credentials, network, etc.: fall back to rules
        return None
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        return None
    e = resp.parsed_output
    out: list[Claim] = []
    if e.parameter_count:
        out.append(Claim("parameters", e.parameter_count, "parameters"))
    out += [Claim("developer", d, "developer") for d in e.developers]
    if e.release_year:
        out.append(Claim("year", e.release_year, "release year"))
    if e.training_compute_flop:
        out.append(Claim("compute", e.training_compute_flop, "training compute"))
    if e.open_weights is not None:
        out.append(Claim("open_weights", e.open_weights, "open weights"))
    out += [Claim("hardware", h, "hardware") for h in e.training_hardware]
    if e.systemic_risk_under_eu_ai_act is not None:
        out.append(Claim("systemic_risk", e.systemic_risk_under_eu_ai_act, "systemic risk"))
    return out


# ---------------------------------------------------------------- model identification

def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _chip(name: str) -> str:
    """Chip family without the vendor, so "H20" matches "NVIDIA H20" but never "NVIDIA H200"."""
    fam = hardware_family(name)
    key = fam[0] if fam else _norm(name).replace(" ", "-")
    return re.sub(r"^(nvidia|huawei|google|amd|intel)-", "", key)


def find_model(text: str, explicit: str | None = None) -> tuple[str, str] | None:
    """Pick the model the text is about.

    1. the explicit name, if it matches a model exactly;
    2. otherwise the longest full model name that appears in the text;
    3. otherwise the longest name once a trailing version note is dropped
       ('GPT-4 (Mar 2023)' -> 'GPT-4'); among versions, the first released.
    """
    names = kg.all_model_names()
    if explicit:
        want = _norm(explicit)
        for iri, n, _ in names:
            if _norm(n) == want:
                return iri, n
        text = explicit
    hay = f" {_norm(text)} "
    best, best_len = None, 0
    for iri, n, _ in names:
        nn = _norm(n)
        if len(nn) >= 3 and f" {nn} " in hay and len(nn) > best_len:
            best, best_len = (iri, n), len(nn)
    if best:
        return best
    for iri, n, _ in names:  # oldest first, so '>' keeps the first release on ties
        base = _norm(re.sub(r"\s*\(.*\)\s*$", "", n))
        if len(base) >= 3 and f" {base} " in hay and len(base) > best_len:
            best, best_len = (iri, n), len(base)
    return best


# ---------------------------------------------------------------- verification

def _fmt(x: float) -> str:
    for unit, v in (("T", 1e12), ("B", 1e9), ("M", 1e6)):
        if x >= v:
            return f"{x / v:.3g}{unit}"
    return f"{x:.3g}"


def _within(claimed: float, actual: float, rel: float) -> bool:
    return abs(claimed - actual) <= rel * actual


def verify(claims: list[Claim], f: kg.ModelFacts) -> list[Verdict]:
    out: list[Verdict] = []
    for c in claims:
        if c.kind == "parameters":
            if f.params is None:
                out.append(Verdict(c.kind, _fmt(c.value), "not in graph", None, "Epoch reports no parameter count."))
            else:
                ok = _within(c.value, f.params, 0.10)
                out.append(Verdict(c.kind, _fmt(c.value), "supported" if ok else "contradicted", _fmt(f.params), "tolerance 10%"))
        elif c.kind == "compute":
            if f.compute is None:
                out.append(Verdict(c.kind, f"{c.value:.2e} FLOP", "not in graph", None, "Training compute not reported."))
            else:
                ok = _within(c.value, f.compute, 0.25)
                out.append(Verdict(c.kind, f"{c.value:.2e} FLOP", "supported" if ok else "contradicted",
                                   f"{f.compute:.2e} FLOP", f"tolerance 25%; Epoch confidence: {f.confidence or 'n/a'}"))
        elif c.kind == "developer":
            devs = [d["name"] for d in f.developers]
            if not devs:
                out.append(Verdict(c.kind, str(c.value), "not in graph", None))
            else:
                cv = _norm(str(c.value))
                ok = any(cv and (cv in _norm(d) or _norm(d) in cv) for d in devs)
                out.append(Verdict(c.kind, str(c.value), "supported" if ok else "contradicted", ", ".join(devs)))
        elif c.kind == "year":
            if not f.date:
                out.append(Verdict(c.kind, str(c.value), "not in graph", None))
            else:
                ok = int(f.date[:4]) == int(c.value)
                out.append(Verdict(c.kind, str(c.value), "supported" if ok else "contradicted", f.date))
        elif c.kind == "open_weights":
            claimed = "open weights" if c.value else "closed"
            if "OpenModel" in f.classes:
                actual = True
            elif "ClosedModel" in f.classes:
                actual = False
            else:
                out.append(Verdict(c.kind, claimed, "not in graph", None, "Access level not reported."))
                continue
            out.append(Verdict(c.kind, claimed, "supported" if actual == c.value else "contradicted",
                               f.access, "inferred class: " + ("OpenModel" if actual else "ClosedModel")))
        elif c.kind == "hardware":
            if not f.hardware:
                out.append(Verdict(c.kind, str(c.value), "not in graph", None, "Training hardware not reported."))
            else:
                cv = _chip(str(c.value))
                ok = any(cv == _chip(h) for h in f.hardware)
                out.append(Verdict(c.kind, str(c.value), "supported" if ok else "contradicted", ", ".join(f.hardware)))
        elif c.kind == "systemic_risk":
            claimed = "systemic risk" if c.value else "not systemic risk"
            if f.compute is None:
                out.append(Verdict(c.kind, claimed, "not in graph", None,
                                   "No compute figure, so the reasoner cannot place it either way."))
            else:
                actual = "SystemicRiskModel" in f.classes
                out.append(Verdict(c.kind, claimed, "supported" if actual == c.value else "contradicted",
                                   "SystemicRiskModel" if actual else "below 1e25 FLOP", "EU AI Act Art. 51"))
    return out


def check(text: str, model_name: str | None = None) -> dict:
    found = find_model(text, model_name)
    if not found:
        return {"model": None, "error": "No model from the graph was named in the text. Pick one with the model field."}
    iri, name = found
    facts = kg.model(iri)
    llm = extract_llm(text)
    claims = llm if llm is not None else extract_rules(text)
    verdicts = verify(claims, facts)
    counts = {v: sum(1 for x in verdicts if x.verdict == v) for v in ("supported", "contradicted", "not in graph")}
    return {"model": name, "model_iri": iri, "extractor": "claude" if llm is not None else "rules",
            "summary": counts, "verdicts": [asdict(v) for v in verdicts]}
