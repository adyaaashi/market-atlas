"""Independent, evidence-specific discovery rules for ten direct relationship types.

Each profile has its own trigger vocabulary, role semantics, and evidence-strength
adjustments. Scores are review-priority heuristics, never probabilities. The
extractor only proposes a pair when two tracked companies occur in the same
sentence as an explicit relationship predicate.
"""
import re
from itertools import combinations

# tuple shape is retained for downstream compatibility:
# (type, trigger regex, direction class, normalized score weights)
RULES = [
    ("acquisition", re.compile(r"\b(acquir(?:e|es|ed|ing)|bought|purchased|take(?:s|n)? over|takeover of|acquisition of|merg(?:e|es|ed|er|ing) with|merged into|was acquired by|has been acquired by)\b", re.I), "directed", (.20,.25,.15,.25,.10,.05)),
    ("strategic_partnership", re.compile(r"\b(partner(?:s|ed|ing|ship)? with|strategic alliance with|joint venture with|collaborat(?:e|es|ed|ing|ion) with|entered into (?:a )?(?:strategic )?partnership with|announced (?:a )?partnership with|alliance between|partnership between)\b", re.I), "undirected", (.20,.10,.20,.20,.25,.05)),
    ("investment", re.compile(r"\b(invest(?:s|ed|ing|ment) in|investment into|fund(?:s|ed|ing) (?:round )?in|takes? a stake in|acquir(?:e|es|ed) an? (?:equity )?stake in|backs?|backed|led (?:the )?investment in|participated in (?:the )?funding of|received (?:an )?investment from)\b", re.I), "directed", (.20,.20,.15,.25,.15,.05)),
    ("manufacturing_or_supply", re.compile(r"\b(suppl(?:y|ies|ied|ying)\b.{0,100}?\bto\b|supplier to|manufactur(?:e|es|ed|ing)\b.{0,100}?\bfor\b|fabricat(?:e|es|ed|ing)\b.{0,100}?\bfor\b|produces?\b.{0,100}?\bfor\b|sources?\b.{0,80}?\bfrom\b|procures?\b.{0,80}?\bfrom\b|contract manufacturer for|manufactured by)\b", re.I), "directed", (.15,.30,.15,.20,.15,.05)),
    ("compute_or_cloud", re.compile(r"\b(host(?:s|ed|ing)\b.{0,80}?\bon\b|runs? on|powered by|provid(?:e|es|ed|ing)\b.{0,100}?\b(?:cloud|compute|gpu|capacity|infrastructure)\b.{0,50}?\bto\b|cloud provider for|cloud infrastructure from|training on|inference on)\b", re.I), "directed", (.15,.20,.25,.20,.15,.05)),
    ("customer_or_deployment", re.compile(r"\b(customer of|becomes? a customer of|selected\b.{0,80}?\bas (?:its )?(?:supplier|provider|partner)\b|deploy(?:s|ed|ing)\b.{0,100}?\bfrom\b|adopt(?:s|ed|ing)\b.{0,100}?\bfrom\b|purchased\b.{0,80}?\bfrom\b|orders?\b.{0,80}?\bfrom\b|uses?\b.{0,80}?\bprovided by\b|customer relationship with)\b", re.I), "directed", (.15,.25,.15,.20,.15,.10)),
    ("technology_integration", re.compile(r"\b(integrat(?:e|es|ed|ing|ion)\b.{0,80}?\bwith\b|built with|works? with|compatible with|incorporat(?:e|es|ed|ing)\b.{0,80}?\binto\b|interoperab(?:le|ility) with|certified for|powered by)\b", re.I), "undirected", (.15,.10,.25,.20,.20,.10)),
    ("research_collaboration", re.compile(r"\b(research collaboration with|jointly develop(?:s|ed|ing)?\b.{0,100}?\bwith\b|co-develop(?:s|ed|ing)?\b.{0,100}?\bwith\b|co-authored\b.{0,100}?\bwith\b|joint research with|established a joint research|research partnership with|joint lab(?:oratory)? with)\b", re.I), "undirected", (.15,.10,.20,.25,.20,.10)),
    ("licensing", re.compile(r"\b(licenses?\b.{0,100}?\bto\b|licensed\b.{0,100}?\bto\b|licenses?\b.{0,100}?\bfrom\b|licensed\b.{0,100}?\bfrom\b|granted\b.{0,80}?\ba license to\b|receives? a license from|entered into a licensing agreement with)\b", re.I), "directed", (.20,.30,.15,.25,.05,.05)),
    ("competition", re.compile(r"\b(competes? with|competing with|competed against|rival(?:s|ing)?|direct competitor of|competitors? (?:include|such as)|competes? against|head-to-head with)\b", re.I), "undirected", (.20,.10,.25,.20,.15,.10)),
]

# Relationship-specific strength/weakness cues. These are deliberately
# interpretable and bounded; they do not turn a score into a probability.
POSITIVE = {
    "acquisition": [(r"\b(completed|closed|consummated)\b.{0,60}\b(acquisition|merger|deal|takeover)\b", 9), (r"\btransaction closed\b", 8), (r"\bmerger agreement\b", 4)],
    "strategic_partnership": [(r"\b(multi[- ]year|long[- ]term|strategic)\b.{0,35}\b(partnership|alliance|collaboration)\b", 6), (r"\bjoint venture\b", 7), (r"\bcommercial agreement\b", 4), (r"\bco-develop", 4)],
    "investment": [(r"\b(lead investor|led the round)\b", 7), (r"\b(equity stake|minority stake|ownership stake)\b", 7), (r"\b(series [a-f]|funding round|capital investment)\b", 4), (r"\bamounting to\b.{0,25}\b(?:million|billion)\b", 2)],
    "manufacturing_or_supply": [(r"\b(sole|exclusive|primary) supplier\b", 8), (r"\b(long[- ]term|multi[- ]year) supply agreement\b", 7), (r"\bvolume commitment\b", 4), (r"\bcontract manufacturer\b", 5), (r"\bproduction began\b", 3)],
    "compute_or_cloud": [(r"\b(multi[- ]year|long[- ]term) (?:cloud|compute|capacity)(?:\s+\w+){0,2}\s+agreement\b", 7), (r"\b(?:gigawatts?|megawatts?|exaflops?|gpu hours?)\b", 3), (r"\bproduction workload", 4), (r"\btraining and inference\b", 3)],
    "customer_or_deployment": [(r"\b(production deployment|production use|commercial rollout)\b", 8), (r"\b(enterprise-wide|company-wide) deployment\b", 6), (r"\bcustomer contract\b", 4), (r"\borders? worth\b", 4)],
    "technology_integration": [(r"\b(integrated into production|generally available integration)\b", 7), (r"\b(certified|validated) integration\b", 6), (r"\binteroperability certification\b", 6), (r"\bavailable in\b", 2)],
    "research_collaboration": [(r"\b(joint research lab|research center)\b", 7), (r"\b(co-authored|joint publication|peer-reviewed)\b", 6), (r"\b(research grant|funded research program)\b", 4), (r"\bclinical trial\b", 3)],
    "licensing": [(r"\b(exclusive license|perpetual license)\b", 8), (r"\b(license agreement|licensing agreement)\b", 6), (r"\broyalt(?:y|ies)\b", 4), (r"\bfield[- ]of[- ]use\b", 3)],
    "competition": [(r"\b(direct competitor|principal competitor|head-to-head)\b", 8), (r"\bcompetes? in the same\b", 6), (r"\bmarket share\b", 3), (r"\bcompetitive landscape\b", 2)],
}
NEGATIVE = {
    "acquisition": [(r"\b(considering|exploring|rumou?red|reportedly|talks? to)\b", -7), (r"\b(non[- ]binding|subject to approval|proposed|plans? to acquire)\b", -9)],
    "strategic_partnership": [(r"\b(explor(?:e|ing)|discuss(?:ing|ions?)|memorandum of understanding|\bMOU\b)\b", -7), (r"\b(non[- ]binding|subject to definitive agreement)\b", -8)],
    "investment": [(r"\b(considering|exploring|may invest|plans? to invest|rumou?red)\b", -8), (r"\b(non[- ]binding|term sheet only)\b", -6)],
    "manufacturing_or_supply": [(r"\b(trial production|sample order|evaluation units|testing supplier)\b", -7), (r"\b(potential supplier|seeking suppliers)\b", -5)],
    "compute_or_cloud": [(r"\b(pilot|proof of concept|evaluation|trial capacity)\b", -7), (r"\b(plans? to|considering|exploring)\b", -6)],
    "customer_or_deployment": [(r"\b(pilot|proof of concept|evaluation|test deployment|ทดลอง)\b", -8), (r"\b(plans? to deploy|considering adoption)\b", -6)],
    "technology_integration": [(r"\b(roadmap|planned integration|working toward compatibility|prototype)\b", -6), (r"\b(exploring integration)\b", -7)],
    "research_collaboration": [(r"\b(proposed research|exploring collaboration|letter of intent)\b", -7), (r"\b(non[- ]binding)\b", -5)],
    "licensing": [(r"\b(non[- ]binding|in talks|negotiating|proposed license)\b", -8), (r"\b(evaluating a license)\b", -6)],
    "competition": [(r"\b(once competed|no longer competes|not a competitor|does not compete)\b", -8), (r"\b(potential competitor|could compete)\b", -5)],
}

def _pair(mentions, trigger):
    unique = {}
    for mention in mentions:
        unique.setdefault(mention["entity_id"], mention)
    best = None
    for first, second in combinations(unique.values(), 2):
        if first["start"] > second["start"]:
            first, second = second, first
        separated = first["end"] <= trigger["start"] and second["start"] >= trigger["end"]
        distance = ((trigger["start"] - first["end"]) + (second["start"] - trigger["end"])) if separated else abs(first["end"]-trigger["start"]) + abs(second["start"]-trigger["end"])
        key = (0 if separated else 1, distance, first["start"], second["start"])
        if best is None or key < best[0]:
            best = (key, first, second)
    return (best[1], best[2]) if best else (None, None)

def _resolve_acquisition_roles(match, left, right, sentence):
    phrase = match.group(0).casefold()
    after = sentence[match.end():match.end()+100].casefold()
    passive = phrase in {"was acquired by", "has been acquired by"} or bool(re.match(r"\s*(?:by|from)\b", after))
    return (right, left, "directed", 0.96) if passive else (left, right, "directed", 0.94)

def _resolve_partnership_roles(match, left, right, sentence):
    return left, right, "undetermined", 0.80

def _resolve_investment_roles(match, left, right, sentence):
    phrase = match.group(0).casefold()
    before = sentence[max(0, match.start()-45):match.start()].casefold()
    passive = "received" in before or "from" in phrase
    return (right, left, "directed", 0.88) if passive else (left, right, "directed", 0.90)

def _resolve_supply_roles(match, left, right, sentence):
    phrase = match.group(0).casefold()
    passive = "manufactured by" in phrase or "from" in phrase
    return (right, left, "directed", 0.90) if passive else (left, right, "directed", 0.90)

def _resolve_compute_roles(match, left, right, sentence):
    phrase = match.group(0).casefold()
    provider_is_right = any(token in phrase for token in (
        "runs on", "hosted on", "powered by", "training on", "inference on"
    ))
    return (right, left, "directed", 0.90) if provider_is_right else (left, right, "directed", 0.91)

def _resolve_customer_roles(match, left, right, sentence):
    # Customer/deployer/buyer -> supplier/provider. This is intentionally
    # different from supply and cloud edges, which point provider -> consumer.
    return left, right, "directed", 0.88

def _resolve_technology_roles(match, left, right, sentence):
    return left, right, "undetermined", 0.80

def _resolve_research_roles(match, left, right, sentence):
    return left, right, "undetermined", 0.80

def _resolve_licensing_roles(match, left, right, sentence):
    phrase = match.group(0).casefold()
    passive = "from" in phrase or "receives" in phrase
    return (right, left, "directed", 0.93) if passive else (left, right, "directed", 0.93)

def _resolve_competition_roles(match, left, right, sentence):
    return left, right, "undetermined", 0.80

def _detect_profile(kind, sentence, mentions, role_resolver):
    """Return every distinct company-pair claim supported by this profile."""
    rule = next((row for row in RULES if row[0] == kind), None)
    if rule is None:
        return []
    _kind, pattern, direction_type, _weights = rule
    results = []
    seen = set()
    for match in pattern.finditer(sentence or ""):
        left, right = _pair(mentions, {"start": match.start(), "end": match.end()})
        if not left or not right:
            continue
        rank = (
            0 if left["end"] <= match.start() and right["start"] >= match.end() else 1,
            abs(match.start()-left["end"]) + abs(right["start"]-match.end()),
            match.start(),
        )
        source, target, direction, clarity = role_resolver(match, left, right, sentence)
        identity = (source["entity_id"], target["entity_id"], match.group(0).casefold())
        if identity in seen:
            continue
        seen.add(identity)
        results.append({
            "type": kind,
            "trigger": {"start": match.start(), "end": match.end(), "text": match.group(0)},
            "source": source, "target": target, "direction": direction,
            "role_clarity": clarity, "direction_type": direction_type,
            "_selection_rank": rank,
        })
    return results

# Each direct relationship type has its own detector and role-resolution policy.
# Common pair selection is deliberately shared infrastructure, not shared
# relationship logic. Each detector may return multiple claims from one sentence.
def _detect_acquisition(sentence, mentions):
    return _detect_profile("acquisition", sentence, mentions, _resolve_acquisition_roles)

def _detect_strategic_partnership(sentence, mentions):
    return _detect_profile("strategic_partnership", sentence, mentions, _resolve_partnership_roles)

def _detect_investment(sentence, mentions):
    return _detect_profile("investment", sentence, mentions, _resolve_investment_roles)

def _detect_manufacturing_or_supply(sentence, mentions):
    return _detect_profile("manufacturing_or_supply", sentence, mentions, _resolve_supply_roles)

def _detect_compute_or_cloud(sentence, mentions):
    return _detect_profile("compute_or_cloud", sentence, mentions, _resolve_compute_roles)

def _detect_customer_or_deployment(sentence, mentions):
    return _detect_profile("customer_or_deployment", sentence, mentions, _resolve_customer_roles)

def _detect_technology_integration(sentence, mentions):
    return _detect_profile("technology_integration", sentence, mentions, _resolve_technology_roles)

def _detect_research_collaboration(sentence, mentions):
    return _detect_profile("research_collaboration", sentence, mentions, _resolve_research_roles)

def _detect_licensing(sentence, mentions):
    return _detect_profile("licensing", sentence, mentions, _resolve_licensing_roles)

def _detect_competition(sentence, mentions):
    return _detect_profile("competition", sentence, mentions, _resolve_competition_roles)

RELATIONSHIP_DETECTORS = (
    _detect_acquisition,
    _detect_strategic_partnership,
    _detect_investment,
    _detect_manufacturing_or_supply,
    _detect_compute_or_cloud,
    _detect_customer_or_deployment,
    _detect_technology_integration,
    _detect_research_collaboration,
    _detect_licensing,
    _detect_competition,
)

def extract_relationships(sentence, mentions):
    """Return all distinct, independently supported claims in a sentence.

    Overlapping triggers are resolved to the more specific profile, preventing
    generic phrases such as 'powered by' from creating both cloud and generic
    integration edges. Distinct triggers and company pairs are retained.
    """
    if len({mention["entity_id"] for mention in mentions}) < 2:
        return []
    priority = {
        "acquisition": 100, "investment": 95, "licensing": 90,
        "manufacturing_or_supply": 88, "compute_or_cloud": 87,
        "customer_or_deployment": 86, "research_collaboration": 85,
        "strategic_partnership": 80, "competition": 78,
        "technology_integration": 60,
    }
    candidates = []
    for detector in RELATIONSHIP_DETECTORS:
        candidates.extend(detector(sentence, mentions))
    candidates.sort(key=lambda result: (
        -priority.get(result["type"], 0),
        result["_selection_rank"],
        result["trigger"]["start"],
    ))
    selected = []
    for candidate in candidates:
        span = (candidate["trigger"]["start"], candidate["trigger"]["end"])
        overlaps = any(
            span[0] < existing["trigger"]["end"] and span[1] > existing["trigger"]["start"]
            for existing in selected
        )
        if overlaps:
            continue
        candidate.pop("_selection_rank", None)
        selected.append(candidate)
    return sorted(selected, key=lambda result: result["trigger"]["start"])


def extract_relationship(sentence, mentions):
    """Backward-compatible single-result wrapper for older callers."""
    candidates = extract_relationships(sentence, mentions)
    return candidates[0] if candidates else None

# Each direct relationship type has its own detector and role-resolution policy.
# Common pair selection is deliberately shared infrastructure, not shared
# relationship logic.
def _detect_acquisition(sentence, mentions):
    return _detect_profile("acquisition", sentence, mentions, _resolve_acquisition_roles)

def _detect_strategic_partnership(sentence, mentions):
    return _detect_profile("strategic_partnership", sentence, mentions, _resolve_partnership_roles)

def _detect_investment(sentence, mentions):
    return _detect_profile("investment", sentence, mentions, _resolve_investment_roles)

def _detect_manufacturing_or_supply(sentence, mentions):
    return _detect_profile("manufacturing_or_supply", sentence, mentions, _resolve_supply_roles)

def _detect_compute_or_cloud(sentence, mentions):
    return _detect_profile("compute_or_cloud", sentence, mentions, _resolve_compute_roles)

def _detect_customer_or_deployment(sentence, mentions):
    return _detect_profile("customer_or_deployment", sentence, mentions, _resolve_customer_roles)

def _detect_technology_integration(sentence, mentions):
    return _detect_profile("technology_integration", sentence, mentions, _resolve_technology_roles)

def _detect_research_collaboration(sentence, mentions):
    return _detect_profile("research_collaboration", sentence, mentions, _resolve_research_roles)

def _detect_licensing(sentence, mentions):
    return _detect_profile("licensing", sentence, mentions, _resolve_licensing_roles)

def _detect_competition(sentence, mentions):
    return _detect_profile("competition", sentence, mentions, _resolve_competition_roles)

RELATIONSHIP_DETECTORS = (
    _detect_acquisition,
    _detect_strategic_partnership,
    _detect_investment,
    _detect_manufacturing_or_supply,
    _detect_compute_or_cloud,
    _detect_customer_or_deployment,
    _detect_technology_integration,
    _detect_research_collaboration,
    _detect_licensing,
    _detect_competition,
)

def extract_relationships(sentence, mentions):
    """Return every independently supported relationship type in this sentence.

    Previously the ten detectors competed to return one closest trigger. This
    discarded valid additional claims (for example, an investment and a cloud
    agreement) when they appeared in the same sentence.
    """
    if len({mention["entity_id"] for mention in mentions}) < 2:
        return []
    candidates = []
    for detector in RELATIONSHIP_DETECTORS:
        result = detector(sentence, mentions)
        if result is not None:
            result.pop("_selection_rank", None)
            candidates.append(result)
    return candidates


def extract_relationship(sentence, mentions):
    """Backward-compatible single-result wrapper for older callers."""
    candidates = extract_relationships(sentence, mentions)
    return candidates[0] if candidates else None

def _relationship_adjustment(kind, text):
    text = (text or "").casefold()
    adjustment = 0
    for pattern, points in POSITIVE.get(kind, []):
        if re.search(pattern, text, re.I):
            adjustment += points
    for pattern, points in NEGATIVE.get(kind, []):
        if re.search(pattern, text, re.I):
            adjustment += points
    return max(-18, min(18, adjustment))

def _scorer(kind):
    return lambda text: _relationship_adjustment(kind, text)

RELATIONSHIP_SCORERS = {kind: _scorer(kind) for kind, *_ in RULES}

def score_relationship(kind, language, role, context, source, corroboration, recency, evidence_text=""):
    """Return transparent weighted review-priority score and component ledger."""
    rule = next((r for r in RULES if r[0] == kind), None)
    weights = rule[3] if rule else (.20,.15,.20,.20,.15,.10)
    names = ("language", "role_clarity", "context", "source", "corroboration", "recency")
    values = (language, role, context, source, corroboration, recency)
    parts = {name: round(max(0, min(1, value))*weight*100, 1) for name, value, weight in zip(names, values, weights)}
    adjustment = RELATIONSHIP_SCORERS.get(kind, lambda _: 0)(evidence_text)
    parts["relationship_specific_adjustment"] = adjustment
    parts["algorithm"] = kind
    parts["score_is_probability"] = False
    score = max(0, min(100, sum(value for key, value in parts.items() if key not in {"relationship_specific_adjustment", "algorithm", "score_is_probability"}) + adjustment))
    return round(score, 1), parts
