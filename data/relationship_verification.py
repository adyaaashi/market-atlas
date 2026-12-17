"""Deterministic, explainable pre-review checks for relationship candidates.

This module does not autonomously verify facts. It scores evidence completeness,
checks whether the excerpt supports a relationship predicate, and recommends
a canonical type for a human reviewer. Only explicit human acceptance promotes
a relationship into the graph.
"""
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

try:
    from .relationship_algorithms import RULES
    from .relationship_taxonomy import (
        CANONICAL_RELATIONSHIP_TYPES,
        STRUCTURAL_RELATIONSHIP_TYPES,
        normalize_relationship_type,
    )
    from .relationship_ontology import direction_schema
except ImportError:
    from relationship_algorithms import RULES
    from relationship_taxonomy import (
        CANONICAL_RELATIONSHIP_TYPES,
        STRUCTURAL_RELATIONSHIP_TYPES,
        normalize_relationship_type,
    )
    from relationship_ontology import direction_schema


HIGH_CREDIBILITY_DOMAINS = {
    "reuters.com", "apnews.com", "bloomberg.com", "ft.com", "wsj.com",
    "cnbc.com", "nytimes.com", "bbc.com", "theverge.com", "techcrunch.com",
}
PRIMARY_SOURCE_DOMAINS = {
    "sec.gov", "microsoft.com", "about.google", "blog.google",
    "amazon.com", "aboutamazon.com", "nvidia.com", "amd.com",
    "apple.com", "oracle.com", "samsung.com", "tsmc.com",
    "intel.com", "qualcomm.com", "ibm.com", "meta.com",
    "anthropic.com", "openai.com", "investor.gov",
}

NEGATION_RE = re.compile(
    r"\b(den(?:y|ies|ied)|disput(?:e|es|ed)|not|never|no longer|did not|"
    r"has not|hasn't|isn't|wasn't|without|reject(?:s|ed))\b", re.I
)
UNCERTAINTY_RE = re.compile(
    r"\b(reportedly|rumou?red|allegedly|may|might|could|would|"
    r"potentially|considering|exploring|in talks|subject to approval)\b", re.I
)
PLANNED_RE = re.compile(
    r"\b(plans? to|planned to|proposed|intends? to|will launch|set to)\b", re.I
)
ENDED_RE = re.compile(
    r"\b(terminated|ended|expired|cancelled|canceled|dissolved|"
    r"wound down|discontinued|no longer)\b", re.I
)

STRUCTURAL_PREDICATES = {
    "drives_demand": re.compile(r"\b(drives? demand for|increases? demand for)\b", re.I),
    "produces": re.compile(r"\b(produces?|manufactures?|fabricates?|designs?)\b", re.I),
    "belongs_to": re.compile(r"\b(belongs? to|part of|is a type of|falls within)\b", re.I),
    "operates_in": re.compile(r"\b(operates? in|operates? within|serves? the)\b", re.I),
    "supplies_equipment": re.compile(r"\b(supplies? equipment to|provides? equipment to)\b", re.I),
    "provides_infrastructure": re.compile(r"\b(provides? infrastructure (?:for|to)|infrastructure provider for)\b", re.I),
    "drives_investment": re.compile(r"\b(drives? investment in|spurs? investment in)\b", re.I),
    "contributes_to": re.compile(r"\b(contributes? to|leads? to)\b", re.I),
    "increases": re.compile(r"\b(increases?|raises?)\b", re.I),
    "affects": re.compile(r"\b(affects?|impacts?|impacted)\b", re.I),
    "develops": re.compile(r"\b(develops?|developed|designs?|builds?)\b", re.I),
    "uses": re.compile(r"\b(uses?|used|using|deploys?|deployed|adopts?|adopted|runs? on)\b", re.I),
    "supports": re.compile(r"\b(supports?|supported|enables?|enabled|powers?|powered)\b", re.I),
    "integrates_with": re.compile(r"\b(integrates? with|integrated into|incorporates? into)\b", re.I),
}


def _text(value):
    return str(value or "").strip()


def _domain(url):
    try:
        host = (urlparse(_text(url)).hostname or "").casefold()
        return host[4:] if host.startswith("www.") else host
    except ValueError:
        return ""


def _source_tier(domain):
    if domain == "sec.gov" or domain.endswith(".sec.gov"):
        return "regulatory_primary", 25
    if any(domain == item or domain.endswith("." + item) for item in PRIMARY_SOURCE_DOMAINS):
        return "company_or_primary_source", 21
    if any(domain == item or domain.endswith("." + item) for item in HIGH_CREDIBILITY_DOMAINS):
        return "established_independent_publisher", 19
    if domain:
        return "other_public_source", 10
    return "unknown_source", 0


def _evidence_items(candidate):
    import json
    try:
        items = json.loads(candidate.get("evidence_items") or "[]")
    except (TypeError, ValueError):
        items = []
    if not items and (candidate.get("article_url") or candidate.get("evidence_excerpt")):
        items = [{
            "url": candidate.get("article_url", ""),
            "excerpt": candidate.get("evidence_excerpt", ""),
            "published": candidate.get("published", ""),
            "domain": candidate.get("source_domain", ""),
        }]
    return [item for item in items if isinstance(item, dict)]


def _mentions_entity(text, entity):
    name = _text((entity or {}).get("name"))
    if not name:
        return False
    # Names are checked as whole phrases; aliases in matched_entities can
    # independently satisfy this check when the excerpt uses a known alias.
    return bool(re.search(r"(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9])", text, re.I))


def _classify_predicate(candidate, excerpt):
    current = normalize_relationship_type(candidate.get("relationship_type", ""))
    if current in STRUCTURAL_RELATIONSHIP_TYPES:
        pattern = STRUCTURAL_PREDICATES.get(current)
        match = pattern.search(excerpt or "") if pattern else None
        if match:
            return current, "The excerpt contains the structural predicate for this company-to-ecosystem edge.", [current]
        return "unclassified", "The excerpt does not contain the structural predicate required for this edge.", []
    matches = []
    for kind, pattern, _direction, _weights in RULES:
        match = pattern.search(excerpt or "")
        if match:
            matches.append((kind, match.start(), match.group(0)))

    # Some well-formed source sentences express the relationship across the
    # whole clause ("A and B announced a strategic partnership") rather than
    # using the narrower "... partnership with ..." trigger. Permit these
    # patterns only when both canonical company names occur in the excerpt.
    both_entities_named = (
        _mentions_entity(excerpt, {"name": candidate.get("source_name", "")})
        and _mentions_entity(excerpt, {"name": candidate.get("target_name", "")})
    )
    supplemental = {
        "strategic_partnership": re.compile(
            r"\b(strategic partnership|partnership|joint venture|strategic alliance)\b", re.I
        ),
        "research_collaboration": re.compile(
            r"\b(research collaboration|joint research|jointly develop|co-develop|co-authored|joint lab)\b", re.I
        ),
        "competition": re.compile(
            r"\b(direct competitor|main competitor|principal competitor|competes? with|competing against)\b", re.I
        ),
        "investment": re.compile(
            r"\b(lead investor|equity investment|investment in|invested in|funding round|equity stake)\b", re.I
        ),
        "acquisition": re.compile(
            r"\b(acquired|acquisition of|acquisition by|merger with|merger agreement)\b", re.I
        ),
        "manufacturing_or_supply": re.compile(
            r"\b(supplier to|supply agreement|manufactures? for|manufacturing partner|produces? for)\b", re.I
        ),
        "compute_or_cloud": re.compile(
            r"\b(cloud capacity for|compute capacity for|cloud provider for|infrastructure provider for)\b", re.I
        ),
        "customer_or_deployment": re.compile(
            r"\b(customer of|selected as (?:a )?provider|deployed .* from|adopted .* from)\b", re.I
        ),
        "technology_integration": re.compile(
            r"\b(integration with|integrated into|interoperable with|technology integration)\b", re.I
        ),
        "licensing": re.compile(
            r"\b(licensing agreement|license agreement|licensed to|license from)\b", re.I
        ),
    }
    if both_entities_named:
        for kind, pattern in supplemental.items():
            match = pattern.search(excerpt or "")
            if match and not any(row[0] == kind for row in matches):
                matches.append((kind, match.start(), match.group(0)))
    if current in CANONICAL_RELATIONSHIP_TYPES and any(row[0] == current for row in matches):
        selected = current
        reason = "The evidence excerpt contains a predicate matching the existing relationship type."
    elif len(matches) == 1:
        selected = matches[0][0]
        reason = f"The excerpt's explicit predicate best matches {selected.replace('_', ' ')}."
    elif len(matches) > 1:
        # Prefer the earliest explicit predicate; the reviewer sees all detected
        # types and can override the suggestion.
        selected = sorted(matches, key=lambda row: row[1])[0][0]
        reason = "Multiple relationship predicates were detected; the earliest is only a provisional classification."
    elif current == "market_overlap":
        selected = "investigative_lead"
        reason = "Shared sector or subsector membership is a research lead, not evidence of a direct relationship."
    else:
        selected = "unclassified"
        reason = "No supported relationship predicate was detected in the supplied excerpt."
    return selected, reason, sorted({row[0] for row in matches})


def evaluate_candidate(candidate, entities, now=None):
    """Return a transparent evidence checklist and review recommendation.

    The score is a triage index, not a probability or factual truth score.
    No result from this function can promote a relationship automatically.
    """
    now = now or datetime.now(timezone.utc)
    by_id = {row.get("entity_id"): row for row in (entities or [])}
    source_id = _text(candidate.get("source_id"))
    target_id = _text(candidate.get("target_id"))
    source_entity = by_id.get(source_id)
    target_entity = by_id.get(target_id)
    items = _evidence_items(candidate)
    excerpt = _text(candidate.get("evidence_excerpt")) or next(
        (_text(item.get("excerpt")) for item in items if _text(item.get("excerpt"))), ""
    )
    urls = [_text(item.get("url")) for item in items]
    valid_urls = [url for url in urls if url.startswith(("https://", "http://")) and _domain(url)]
    domains = {_domain(url) for url in valid_urls if _domain(url)}
    primary_domain = _domain(candidate.get("article_url")) or (sorted(domains)[0] if domains else "")
    tier, source_points = _source_tier(primary_domain)
    current_type = normalize_relationship_type(candidate.get("relationship_type", ""))
    suggested_type, classification_reason, detected_types = _classify_predicate(candidate, excerpt)

    checks = []
    score = 75
    hard_failures = []

    def add(label, passed, detail, penalty=0, hard=False):
        nonlocal score
        checks.append({"check": label, "passed": bool(passed), "detail": detail})
        if not passed:
            score -= penalty
            if hard:
                hard_failures.append(detail)

    add("Canonical source entity", bool(source_entity),
        "Source resolves to the entity registry." if source_entity else "Source entity ID is missing or unknown.", 35, True)
    add("Canonical target entity", bool(target_entity),
        "Target resolves to the entity registry." if target_entity else "Target entity ID is missing or unknown.", 35, True)
    distinct = bool(source_id and target_id and source_id != target_id)
    add("Distinct endpoints", distinct,
        "The two endpoints are distinct." if distinct else "Self-relationships or missing endpoints are invalid.", 100, True)
    has_excerpt = bool(excerpt)
    add("Supporting excerpt", has_excerpt,
        "A source excerpt is available for inspection." if has_excerpt else "No supporting excerpt is available.", 35, True)
    has_url = bool(valid_urls)
    add("Traceable source URL", has_url,
        "At least one valid HTTP(S) source URL is recorded." if has_url else "No valid source URL is attached.", 35, True)

    both_mentions = bool(source_entity and target_entity and
                         _mentions_entity(excerpt, source_entity) and
                         _mentions_entity(excerpt, target_entity))
    add("Both entities named in excerpt", both_mentions,
        "Both canonical entity names appear in the excerpt." if both_mentions
        else "One or both canonical names are absent; inspect aliases and surrounding source context.", 12)

    is_lead = current_type == "market_overlap" and suggested_type == "investigative_lead"
    has_predicate = bool(detected_types)
    add("Explicit relationship predicate", has_predicate or is_lead,
        "A relationship predicate was detected." if has_predicate
        else "This is a taxonomy-overlap research lead; it does not assert a direct relationship.", 18)
    if current_type in CANONICAL_RELATIONSHIP_TYPES and suggested_type not in {current_type, "unclassified"}:
        add("Type matches evidence wording", False,
            f"Current type is {current_type}; excerpt suggests {suggested_type}. Reviewer should correct classification.", 12)
    else:
        add("Type matches evidence wording", current_type in CANONICAL_RELATIONSHIP_TYPES or current_type in STRUCTURAL_RELATIONSHIP_TYPES,
            "Existing classification is in the supported taxonomy." if current_type in CANONICAL_RELATIONSHIP_TYPES or current_type in STRUCTURAL_RELATIONSHIP_TYPES
            else "This candidate is a lead or needs classification.", 0)

    source_entity_type = _text((source_entity or {}).get("entity_type")).casefold()
    target_entity_type = _text((target_entity or {}).get("entity_type")).casefold()
    if source_entity_type == "company" and target_entity_type == "company":
        type_valid = current_type in CANONICAL_RELATIONSHIP_TYPES or suggested_type in CANONICAL_RELATIONSHIP_TYPES
    elif source_entity_type == "company" or target_entity_type == "company":
        type_valid = current_type in STRUCTURAL_RELATIONSHIP_TYPES
    else:
        type_valid = False
    add("Endpoint/type compatibility", type_valid,
        "Relationship type is compatible with the endpoint entity classes." if type_valid
        else "Endpoint classes and relationship scope/type are incompatible.", 20)

    claim_status = _text(candidate.get("claim_status")).casefold()
    if claim_status in {"negated", "rejected", "not_established"} or (NEGATION_RE.search(excerpt) and not ENDED_RE.search(excerpt)):
        add("Claim is affirmative", False, "Excerpt or extraction metadata contains negation/dispute language.", 35)
    elif ENDED_RE.search(excerpt) or claim_status == "ended":
        add("Claim is affirmative", False, "Evidence describes a relationship that has ended.", 18)
    elif UNCERTAINTY_RE.search(excerpt) or claim_status == "uncertain":
        add("Claim is affirmative", False, "Evidence is qualified, alleged, or uncertain.", 12)
    elif PLANNED_RE.search(excerpt) or claim_status == "planned":
        add("Claim is affirmative", False, "Evidence describes a plan or proposal, not an established relationship.", 8)
    else:
        add("Claim is affirmative", True, "No obvious negation, uncertainty, or proposal cue was detected.")

    add("Source quality", source_points > 0,
        f"Source tier: {tier} ({primary_domain or 'domain unavailable'}).", 0)
    score += source_points
    corroboration = max(
        len(domains),
        int(_text(candidate.get("independent_source_count") or candidate.get("corroboration_count") or "0")
            if _text(candidate.get("independent_source_count") or candidate.get("corroboration_count") or "0").isdigit() else 0)
    )
    corroboration_points = min(10, max(0, corroboration - 1) * 5)
    score += corroboration_points
    checks.append({
        "check": "Independent source corroboration",
        "passed": corroboration >= 2,
        "detail": f"{corroboration} distinct source domain(s) represented; +{corroboration_points} triage points.",
    })

    published = _text(candidate.get("published"))
    if published:
        try:
            date = datetime.fromisoformat(published.replace("Z", "+00:00"))
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            age_days = max(0, (now - date.astimezone(timezone.utc)).days)
            if age_days > 1095:
                score -= 10
                freshness = "Older than three years; current status needs revalidation."
            elif age_days > 730:
                score -= 5
                freshness = "Older than two years; schedule a status review."
            else:
                freshness = "Within the two-year freshness window."
            checks.append({"check": "Evidence recency", "passed": age_days <= 730, "detail": freshness})
        except ValueError:
            checks.append({"check": "Evidence recency", "passed": False, "detail": "Publication date could not be parsed."})
    else:
        checks.append({"check": "Evidence recency", "passed": False, "detail": "Publication date is missing."})
        score -= 3

    score = max(0, min(100, score))
    if is_lead:
        recommendation = "investigative_lead"
    elif hard_failures:
        recommendation = "blocked"
    elif not has_predicate:
        recommendation = "insufficient_evidence"
    elif score >= 85 and not any(
        check["check"] == "Claim is affirmative" and not check["passed"] for check in checks
    ):
        recommendation = "strong_candidate_for_human_review"
    elif score >= 60:
        recommendation = "needs_human_review"
    else:
        recommendation = "insufficient_evidence"

    return {
        "candidate_id": _text(candidate.get("candidate_id")),
        "triage_score": score,
        "score_label": "evidence-completeness triage index; not a probability",
        "recommendation": recommendation,
        "current_type": current_type,
        "suggested_type": suggested_type,
        "classification_reason": classification_reason,
        "detected_predicates": detected_types,
        "source_domain": primary_domain,
        "source_tier": tier,
        "corroborating_domains": corroboration,
        "checks": checks,
        "hard_failures": hard_failures,
        "eligible_for_human_acceptance": not bool(hard_failures) and not is_lead,
    }
