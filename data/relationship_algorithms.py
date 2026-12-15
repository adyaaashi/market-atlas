"""Relationship-specific extraction and scoring rules.

Scores prioritize human review; they are not probabilities.
"""
import re
from itertools import combinations

RULES = [
    ("acquisition", re.compile(r"\b(acquir(?:e|es|ed|ing)|bought|purchased|takeover of|acquisition of|merg(?:e|es|ed|er|ing) with)\b", re.I), "directed", (0.20,0.25,0.15,0.25,0.10,0.05)),
    ("strategic_partnership", re.compile(r"\b(partner(?:s|ed|ing|ship)? with|strategic alliance with|joint venture with|collaborat(?:e|es|ed|ing) with|agreement with)\b", re.I), "undirected", (0.20,0.10,0.20,0.20,0.25,0.05)),
    ("investment", re.compile(r"\b(invest(?:s|ed|ing) in|investment in|funding round in|takes? a stake in|backs?|backed)\b", re.I), "directed", (0.20,0.20,0.15,0.25,0.15,0.05)),
    ("manufacturing_or_supply", re.compile(r"\b(suppl(?:y|ies|ied)\b.{0,65}?\bto\b|supplier to|manufactur(?:e|es|ed|ing) for|fabricat(?:e|es|ed) for|produces?\b.{0,65}?\bfor\b)", re.I), "directed", (0.15,0.30,0.15,0.20,0.15,0.05)),
    ("compute_or_cloud", re.compile(r"\b(host(?:s|ed|ing)\b.{0,45}?\bon\b|runs? on|powered by|provid(?:e|es|ed)\b.{0,45}?\bcompute to\b|cloud provider for)", re.I), "directed", (0.15,0.20,0.25,0.20,0.15,0.05)),
    ("customer_or_deployment", re.compile(r"\b(customer of|becomes? a customer of|selected\b.{0,45}?\bas\b|deploy(?:s|ed|ing)\b.{0,45}?\bfrom\b|adopt(?:s|ed|ing)\b.{0,45}?\bfrom)", re.I), "directed", (0.15,0.25,0.15,0.20,0.15,0.10)),
    ("technology_integration", re.compile(r"\b(integrat(?:e|es|ed|ing) with|built with|works? with|incorporat(?:e|es|ed|ing)\b.{0,45}?\binto)", re.I), "undirected", (0.15,0.10,0.25,0.20,0.20,0.10)),
    ("research_collaboration", re.compile(r"\b(research collaboration with|jointly develop(?:s|ed|ing)(?:\s+\w+){0,5}\s+with|co-develop(?:s|ed|ing)(?:\s+\w+){0,5}\s+with)", re.I), "undirected", (0.15,0.10,0.20,0.25,0.20,0.10)),
    ("licensing", re.compile(r"\b(licenses?\b.{0,55}?\bto\b|licensed\b.{0,55}?\bto\b|licenses?\b.{0,55}?\bfrom\b|licensed\b.{0,55}?\bfrom\b)", re.I), "directed", (0.20,0.30,0.15,0.25,0.05,0.05)),
    ("competition", re.compile(r"\b(competes? with|competing with|rival(?:s|ing)?|direct competitor of)", re.I), "undirected", (0.20,0.10,0.25,0.20,0.15,0.10)),
]

def _pair(mentions, trigger):
    unique = {}
    for mention in mentions:
        unique.setdefault(mention["entity_id"], mention)
    best = None
    for first, second in combinations(unique.values(), 2):
        if first["start"] > second["start"]:
            first, second = second, first
        separated = first["end"] <= trigger["start"] and second["start"] >= trigger["end"]
        distance = (trigger["start"] - first["end"] + second["start"] - trigger["end"]) if separated else abs(first["end"]-trigger["start"]) + abs(second["start"]-trigger["end"])
        key = (0 if separated else 1, distance, first["start"], second["start"])
        if best is None or key < best[0]:
            best = (key, first, second)
    return (best[1], best[2]) if best else (None, None)

def _roles(kind, trigger, left, right, sentence):
    phrase = trigger["text"].lower()
    suffix = (sentence[trigger["end"]:trigger["end"] + 24] or "").lower()
    if kind in {"strategic_partnership","technology_integration","research_collaboration","competition"}:
        return left, right, "undetermined", 0.78
    if kind == "acquisition" and re.match(r"\s+by\b", suffix):
        return right, left, "directed", 0.92
    if kind == "manufacturing_or_supply" and (
        re.match(r"\s+by\b", suffix) or " by" in phrase or "from" in phrase
    ):
        return right, left, "directed", 0.90
    if kind == "compute_or_cloud" and any(x in phrase for x in ("runs on","hosted on","powered by")):
        return right, left, "directed", 0.88
    if kind == "customer_or_deployment" and (
        any(x in phrase for x in ("deploy","adopt")) or "customer of" in phrase
    ):
        return right, left, "directed", 0.84
    if kind == "licensing" and "from" in phrase:
        return right, left, "directed", 0.90
    if kind in {"acquisition","investment","manufacturing_or_supply","compute_or_cloud","customer_or_deployment","licensing"}:
        return left, right, "directed", 0.90
    return left, right, "undetermined", 0.55

def extract_relationship(sentence, mentions):
    if len({m["entity_id"] for m in mentions}) < 2:
        return None
    candidates = []
    for kind, pattern, direction_type, weights in RULES:
        for match in pattern.finditer(sentence or ""):
            candidates.append((match.start(), -(match.end()-match.start()), kind, match, direction_type))
    for _, _, kind, match, direction_type in sorted(candidates):
        trigger = {"start":match.start(),"end":match.end(),"text":match.group(0)}
        left, right = _pair(mentions, trigger)
        if left and right:
            source, target, direction, clarity = _roles(kind, trigger, left, right, sentence)
            return {"type":kind,"trigger":trigger,"source":source,"target":target,"direction":direction,"role_clarity":clarity,"direction_type":direction_type}
    return None

def _acquisition_score(text):
    t=text.casefold()
    if re.search(r"\b(completed|closed|consummated)\b.{0,45}\b(acquisition|takeover|deal)\b",t): return 8
    if re.search(r"\b(agreement to acquire|plans? to acquire|proposed acquisition)\b",t): return -8
    return 0

def _partnership_score(text):
    t=text.casefold()
    if "joint venture" in t or "multi-year partnership" in t: return 6
    if "memorandum of understanding" in t or re.search(r"\b(mou|exploring|explore)\b",t): return -7
    return 0

def _investment_score(text):
    t=text.casefold()
    return (5 if "lead investor" in t else 0)+(4 if "equity stake" in t else 0)-(8 if "considering an investment" in t else 0)

def _supply_score(text):
    t=text.casefold()
    return (6 if "sole supplier" in t else 0)+(4 if "long-term supply" in t else 0)-(6 if "trial production" in t else 0)

def _compute_score(text):
    t=text.casefold()
    return (5 if "compute capacity" in t else 0)+(4 if "multi-year" in t else 0)-(6 if "pilot" in t else 0)

def _customer_score(text):
    t=text.casefold()
    return (6 if "production deployment" in t else 0)+(3 if "production use" in t else 0)-(6 if "pilot" in t or "evaluation" in t else 0)

def _technology_score(text):
    t=text.casefold()
    return (6 if "integrated into production" in t else 0)+(4 if "certified" in t else 0)

def _research_score(text):
    t=text.casefold()
    return (5 if "joint research lab" in t else 0)+(5 if "co-authored" in t else 0)+(2 if "research project" in t else 0)

def _licensing_score(text):
    t=text.casefold()
    return (6 if "exclusive license" in t else 0)+(4 if "license agreement" in t else 0)+(3 if "royalty" in t else 0)-(6 if "non-binding" in t else 0)

def _competition_score(text):
    t=text.casefold()
    return (6 if "direct competitor" in t else 0)+(4 if "head-to-head" in t else 0)+(3 if "market overlap" in t else 0)

RELATIONSHIP_SCORERS = {
    "acquisition": _acquisition_score,
    "strategic_partnership": _partnership_score,
    "investment": _investment_score,
    "manufacturing_or_supply": _supply_score,
    "compute_or_cloud": _compute_score,
    "customer_or_deployment": _customer_score,
    "technology_integration": _technology_score,
    "research_collaboration": _research_score,
    "licensing": _licensing_score,
    "competition": _competition_score,
}

def score_relationship(kind, language, role, context, source, corroboration, recency, evidence_text=""):
    rule = next((r for r in RULES if r[0] == kind), None)
    weights = rule[3] if rule else (0.20,0.15,0.20,0.20,0.15,0.10)
    names = ("language","role_clarity","context","source","corroboration","recency")
    values = (language,role,context,source,corroboration,recency)
    parts = {n:round(max(0,min(1,v))*w*100,1) for n,v,w in zip(names,values,weights)}
    adjustment = RELATIONSHIP_SCORERS.get(kind, lambda _: 0)(evidence_text or "")
    parts["relationship_specific_adjustment"] = adjustment
    score = max(0,min(100,sum(v for k,v in parts.items() if k != "relationship_specific_adjustment")+adjustment))
    return round(score,1), parts
