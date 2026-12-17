"""Name normalisation helpers shared by the converter and the web app."""
from __future__ import annotations

import re
import unicodedata

ARA = "http://example.org/ara/"
ARA_O = "http://example.org/ara/ontology#"


def slug(text: str) -> str:
    """'Llama 3.1-405B' -> 'llama-3-1-405b'."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^A-Za-z0-9]+", "-", text.lower()).strip("-")
    return text or "unnamed"


def split_multi(cell) -> list[str]:
    """Split a comma-separated Epoch cell into trimmed, de-duplicated values (order kept)."""
    if cell is None:
        return []
    s = str(cell).strip()
    if not s or s.lower() == "nan":
        return []
    out: list[str] = []
    for part in s.split(","):
        p = part.strip()
        if p and p not in out:
            out.append(p)
    return out


# ---------------------------------------------------------------- hardware

_NVIDIA_PREFIXES = ("tesla", "geforce", "quadro")


def hardware_family(raw: str) -> tuple[str, str]:
    """Normalise a hardware variant to its chip family.

    Returns (slug, display label), e.g.
      'NVIDIA H100 SXM5 80GB'  -> ('nvidia-h100', 'NVIDIA H100')
      'NVIDIA Tesla V100 DGXS 32 GB' -> ('nvidia-v100', 'NVIDIA V100')
      'Google TPU v4'          -> ('google-tpu-v4', 'Google TPU v4')
    Anything not recognised keeps its full name.
    """
    name = re.sub(r"\s+", " ", raw.strip())
    low = name.lower()
    if low.startswith("nvidia"):
        tokens = [t for t in re.sub(r"\(.*?\)", "", name).split(" ")[1:] if t]
        while len(tokens) > 1 and tokens[0].lower() in _NVIDIA_PREFIXES:
            tokens = tokens[1:]
        if tokens:
            # 'GTX 580', 'RTX 3090', 'GTX TITAN X': the first word alone has no number
            i = 1
            while i < min(len(tokens), 3) and not re.search(r"\d", " ".join(tokens[:i])) and not re.fullmatch(r"\d+\s*GB?", tokens[i], re.I):
                i += 1
            fam = " ".join(tokens[:i])
            fam = fam.upper() if re.fullmatch(r"[A-Za-z]{1,2}\d+\w*", fam) else fam
            return slug("nvidia " + fam), "NVIDIA " + fam
    m = re.search(r"tpu\s*v?(\d+\w*)", low)
    if "tpu" in low and m:
        fam = f"TPU v{m.group(1)}"
        return slug("google " + fam), "Google " + fam
    m = re.match(r"huawei ascend\s*(\w+)", low)
    if m:
        return slug("huawei ascend " + m.group(1)), "Huawei Ascend " + m.group(1).upper()
    m = re.match(r"amd (?:radeon )?(?:instinct )?(mi\s?\d+\w*)", low)
    if m:
        fam = m.group(1).replace(" ", "").upper()
        return slug("amd " + fam), "AMD " + fam
    return slug(name), name


def hardware_kind(label: str) -> str:
    low = label.lower()
    if "tpu" in low:
        return "TPU"
    if low.startswith(("nvidia", "amd")):
        return "GPU"
    return "Hardware"


# (prefix of display label) -> manufacturer organisation name
MANUFACTURERS = {
    "nvidia": "NVIDIA",
    "google tpu": "Google",
    "amd": "AMD",
    "huawei": "Huawei",
    "intel": "Intel",
    "graphcore": "Graphcore",
    "cerebras": "Cerebras",
    "amazon": "Amazon",
}


def manufacturer_of(label: str) -> str | None:
    low = label.lower()
    for prefix, maker in MANUFACTURERS.items():
        if low.startswith(prefix):
            return maker
    return None


# ---------------------------------------------------------------- access level

def access_level(raw: str | None) -> str | None:
    """Map Epoch's 'Model accessibility' text to one of the 7 AccessLevel individuals."""
    if not raw:
        return None
    low = str(raw).lower()
    if low == "nan" or not low.strip():
        return None
    if "unreleased" in low:
        return "Unreleased"
    if "open" in low:
        if "unrestricted" in low:
            return "OWUnrestricted"
        if "non-commercial" in low or "noncommercial" in low:
            return "OWNonCommercial"
        if "restricted" in low:
            return "OWRestricted"
        return "OWUnrestricted" if "weights" in low else None
    if "hosted" in low:  # before "api": Epoch writes "Hosted access (no API)"
        return "HostedAccess"
    if "api" in low:
        return "APIAccess"
    if "limited" in low:
        return "LimitedAccess"
    return None


# ---------------------------------------------------------------- organisations / countries

ORG_CATEGORY = {
    "industry": "Company",
    "academia": "AcademicInstitution",
    "government": "GovernmentLab",
    "research collective": "ResearchCollective",
}

# Epoch country spellings -> canonical short name
COUNTRY_ALIASES = {
    "united states of america": "United States",
    "usa": "United States",
    "us": "United States",
    "united kingdom of great britain and northern ireland": "United Kingdom",
    "uk": "United Kingdom",
    "korea (republic of)": "South Korea",
    "republic of korea": "South Korea",
    "korea, republic of": "South Korea",
    "russian federation": "Russia",
    "taiwan, province of china": "Taiwan",
    "hong kong": "Hong Kong",
    "viet nam": "Vietnam",
    "iran (islamic republic of)": "Iran",
}
NOT_A_COUNTRY = {"multinational", "unknown", "international"}


def country_name(raw: str) -> str | None:
    s = raw.strip()
    if not s or s.lower() in NOT_A_COUNTRY:
        return None
    return COUNTRY_ALIASES.get(s.lower(), s)


DOMAIN_CLASS = {
    "language": "LanguageModel",
    "vision": "VisionModel",
    "multimodal": "MultimodalModel",
    "speech": "SpeechModel",
    "biology": "BiologyModel",
    "games": "GameModel",
}
