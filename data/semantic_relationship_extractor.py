"""Hybrid, evidence-first relationship extraction without paid model dependencies.

The extractor combines canonical entity resolution, relationship-specific
predicates, role-aware patterns, and conservative paragraph context. It emits
review candidates only. It never writes to the accepted relationship graph.
"""
import re
from itertools import combinations

try:
    from .entity_registry import compile_alias_patterns
    from .relationship_algorithms import extract_relationships
except ImportError:
    from entity_registry import compile_alias_patterns
    from relationship_algorithms import extract_relationships

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")
PARAGRAPH_SPLIT = re.compile(r"\n\s*\n+")
NEGATION = re.compile(r"\b(?:not|never|no longer|did not|does not|denies|denied|without)\b", re.I)
UNCERTAINTY = re.compile(r"\b(?:may|might|could|potential(?:ly)?|reportedly|allegedly|rumou?red|considering|exploring)\b", re.I)
PLANNED = re.compile(r"\b(?:plans? to|proposes? to|intends? to|expects? to|will begin|set to)\b", re.I)
PRODUCT_CONTEXT = re.compile(r"\b(?:processor|chip|semiconductor|component|capacity|infrastructure|cloud|server|network|sensor|memory|gpu|cpu|platform|software|service|satellite|launch|aircraft|xeon|gaudi|epyc|ryzen|instinct|geforce|radeon|azure|aws|claude|chatgpt|hbm|dram|nand)\b", re.I)

# These patterns cover semantic paraphrases that were not consistently caught
# by the original trigger vocabulary. The captured pair is still checked against
# canonical entities and the complete passage is retained for human review.
ROLE_PATTERNS = (
    ("manufacturing_or_supply", re.compile(r"\b(?:supply|supplies|supplied|sell|sells|selling|sold|deliver(?:s|ed)?|manufactur(?:e|es|ed)|fabricat(?:e|es|ed)|produce(?:s|d)?|source(?:s|d)?|procure(?:s|d)?|buy|buys|bought|purchase|purchases|purchased)\b.{0,140}\b(?:to|for|from|by)\b", re.I)),
    ("compute_or_cloud", re.compile(r"\b(?:host(?:s|ed|ing)?|run(?:s|ning)?|powered|provid(?:e|es|ed|ing)|operate(?:s|d)?)\b.{0,120}\b(?:on|by|for|to)\b", re.I)),
    ("customer_or_deployment", re.compile(r"\b(?:customer of|selected as|deploy(?:s|ed|ing)|adopt(?:s|ed|ing)|purchas(?:e|es|ed)|orders?|uses?)\b.{0,120}\b(?:from|by|at|with)\b", re.I)),
    ("strategic_partnership", re.compile(r"\b(?:partner(?:s|ed|ship)? with|collaborat(?:e|es|ed|ing) with|alliance with|agreement with|joint venture with)\b", re.I)),
    ("investment", re.compile(r"\b(?:invest(?:s|ed|ment) in|fund(?:s|ed|ing) in|backs?|backed by|stake in)\b", re.I)),
    ("licensing", re.compile(r"\b(?:licens(?:e|es|ed|ing)|royalt(?:y|ies))\b.{0,100}\b(?:to|from|with)\b", re.I)),
    ("acquisition", re.compile(r"\b(?:(?:was|were|is|are)\s+)?(?:acquired|purchased|bought)\s+by\b|\b(?:acquir(?:e|es|ed|ing)|acquisition of|bought|purchased|merg(?:e|es|ed|er) with)\b", re.I)),
    ("research_collaboration", re.compile(r"\b(?:joint research|research collaboration|co-develop(?:s|ed|ing)?|jointly develop(?:s|ed|ing)?)\b", re.I)),
    ("technology_integration", re.compile(r"\b(?:integrates? with|interoperates? with|compatible with)\b", re.I)),
    ("competition", re.compile(r"\b(?:compet(?:e|es|ed|ing) with|direct competitor of|competitors? include|competitive landscape)\b", re.I)),
)


def _sentences(text):
    return [part.strip() for part in SENTENCE_SPLIT.split((text or "").replace("\r", "")) if part.strip()]


def _mentions(sentence, patterns):
    found = []
    for entity_id, name, pattern, _length in patterns:
        for match in pattern.finditer(sentence):
            found.append({"entity_id": entity_id, "name": name,
                          "start": match.start(), "end": match.end(),
                          "surface": match.group(0)})
    found.sort(key=lambda row: (row["start"], -(row["end"] - row["start"])))
    accepted = []
    for mention in found:
        if any(mention["start"] < old["end"] and mention["end"] > old["start"] for old in accepted):
            continue
        accepted.append(mention)
    return accepted


def _pair_around_trigger(mentions, trigger):
    pairs = []
    for left, right in combinations(mentions, 2):
        if left["entity_id"] == right["entity_id"]:
            continue
        if left["end"] <= trigger.start() and right["start"] >= trigger.end():
            distance = trigger.start() - left["end"] + right["start"] - trigger.end()
            pairs.append((distance, left, right))
        else:
            distance = min(abs(left["end"] - trigger.start()), abs(right["end"] - trigger.start()))
            pairs.append((distance + 1000, left, right))
    return min(pairs, key=lambda row: row[0])[1:] if pairs else (None, None)


def _orient(kind, sentence, left, right, trigger):
    phrase = trigger.group(0).casefold()
    before = sentence[max(0, trigger.start()-45):trigger.start()].casefold()
    after = sentence[trigger.end():min(len(sentence), trigger.end()+90)].casefold()
    # Supplier/provider is always the source; buyer/customer is the target.
    if kind == "manufacturing_or_supply":
        if re.search(r"\b(?:source|sources|sourced|procure|procures|buy|buys|bought|purchase|purchases|purchased|orders?)\b", phrase):
            return right, left, "supplier_to_customer", "buyer_verb_from_supplier"
        if re.search(r"\b(?:from|by)\b", phrase) and re.search(r"\b(?:supplied|provided|manufactured|produced)\b", phrase):
            return right, left, "supplier_to_customer", "passive_supplier"
        return left, right, "supplier_to_customer", "provider_to_recipient"
    if kind == "compute_or_cloud":
        if re.search(r"\b(?:runs? on|hosted on|powered by|infrastructure from)\b", phrase):
            return right, left, "provider_to_customer", "service_runs_on_provider"
        return left, right, "provider_to_customer", "provider_to_customer"
    if kind == "customer_or_deployment":
        if phrase.startswith("selected as"):
            return (left, right, "provider_to_customer", "supplier_selected_by_customer") if "by" in phrase else (right, left, "provider_to_customer", "customer_selects_supplier")
        if "deployed by" in phrase:
            return left, right, "provider_to_customer", "product_deployed_by_customer"
        if re.search(r"\b(?:from|by)\b", phrase) or "customer of" in phrase:
            return right, left, "provider_to_customer", "customer_or_passive"
        return left, right, "provider_to_customer", "provider_selected_or_deployed"
    if kind in {"strategic_partnership", "research_collaboration", "competition", "technology_integration"}:
        return left, right, "undirected", "symmetric"
    if kind == "investment":
        if "backed by" in phrase:
            return right, left, "investor_to_recipient", "passive_investment"
        return left, right, "investor_to_recipient", "investor_to_recipient"
    if kind == "licensing":
        if "from" in phrase or "receives" in phrase:
            return right, left, "licensor_to_licensee", "licensee_receives"
        return left, right, "licensor_to_licensee", "licensor_grants"
    if kind == "acquisition":
        if re.search(r"\b(?:acquired by|purchased by|bought by|merged into)\b", phrase):
            return right, left, "acquirer_to_acquired", "passive_acquisition"
        return left, right, "acquirer_to_acquired", "active_acquisition"
    return left, right, "undetermined", "unresolved_roles"


def extract_paragraph_relationships(text, entities, alias_rows=None, issuer=None):
    """Extract evidence-backed claims from paragraphs, preserving context.

    Cross-sentence context is used only to enrich a claim already established
    by an explicit two-company predicate. A second sentence is never connected
    merely because it contains a pronoun or appears in the same paragraph.
    """
    patterns = compile_alias_patterns(entities, alias_rows)
    results = []
    seen = set()
    for paragraph in (part.strip() for part in PARAGRAPH_SPLIT.split(text or "") if part.strip()):
        sentences = _sentences(paragraph)
        paragraph_claims = []
        for sentence_index, sentence in enumerate(sentences):
            mentions = _mentions(sentence, patterns)
            # SEC filings frequently use issuer-first-person language. Resolve
            # it only when the caller explicitly supplies the filing issuer.
            if issuer and issuer.get("entity_id") and issuer["entity_id"] not in {row["entity_id"] for row in mentions}:
                issuer_reference = re.search(r"\b(?:we|us|our|ourselves|the company|the group|the issuer)\b", sentence, re.I)
                if issuer_reference:
                    mentions.append({"entity_id": issuer["entity_id"],
                        "name": issuer.get("name", issuer["entity_id"]),
                        "start": issuer_reference.start(), "end": issuer_reference.end(),
                        "surface": issuer_reference.group(0), "implicit_issuer": True})
                    mentions.sort(key=lambda row: (row["start"], -(row["end"]-row["start"])))
            if len({row["entity_id"] for row in mentions}) < 2:
                continue
            claims = []
            try:
                claims = extract_relationships(sentence, mentions)
            except (KeyError, TypeError, ValueError):
                claims = []
            # Supplemental semantic predicates cover alternate phrasings.
            for kind, pattern in ROLE_PATTERNS:
                for trigger in pattern.finditer(sentence):
                    left, right = _pair_around_trigger(mentions, trigger)
                    if not left or not right:
                        continue
                    resolved_kind = kind
                    if kind == "compute_or_cloud" and re.search(r"\bprovid(?:e|es|ed|ing)\b", trigger.group(0), re.I) and re.search(r"\b(?:processor|chip|semiconductor|component|memory|xeon|gaudi|epyc|hbm|dram|nand)\b", sentence, re.I):
                        resolved_kind = "manufacturing_or_supply"
                    existing = next((item for item in claims
                        if item.get("type") == resolved_kind and
                        {item.get("source", {}).get("entity_id"), item.get("target", {}).get("entity_id")} == {left["entity_id"], right["entity_id"]}), None)
                    source, target, direction, role_method = _orient(resolved_kind, sentence, left, right, trigger)
                    if direction == "undirected" or resolved_kind in {"strategic_partnership", "research_collaboration", "competition", "technology_integration"}:
                        if source["entity_id"] > target["entity_id"]:
                            source, target = target, source
                        direction = "undirected"
                    normalized_claim = {
                        "type": resolved_kind, "source": source, "target": target,
                        "direction": direction, "direction_type": "undirected" if direction == "undirected" else "directed",
                        "role_clarity": 0.78, "trigger": {"start": trigger.start(), "end": trigger.end(), "text": trigger.group(0)},
                        "role_method": role_method,
                    }
                    if existing is not None:
                        existing.update(normalized_claim)
                    else:
                        claims.append(normalized_claim)
            for claim in claims:
                source, target = claim.get("source", {}), claim.get("target", {})
                if not source.get("entity_id") or not target.get("entity_id") or source["entity_id"] == target["entity_id"]:
                    continue
                kind = claim.get("type", "")
                # "Provides compute capacity to" is a cloud relationship, but
                # "provides Xeon processors to" is a physical supply relationship.
                if kind == "compute_or_cloud" and re.search(r"\bprovid(?:e|es|ed|ing)\b", claim.get("trigger", {}).get("text", ""), re.I) and re.search(r"\b(?:processor|chip|semiconductor|component|memory|xeon|gaudi|epyc|hbm|dram|nand)\b", sentence, re.I):
                    continue
                if claim.get("direction_type") == "undirected" or kind in {"strategic_partnership", "research_collaboration", "competition", "technology_integration"}:
                    if source["entity_id"] > target["entity_id"]:
                        source, target = target, source
                    claim["direction"] = "undirected"
                trigger = claim.get("trigger", {})
                phrase = str(trigger.get("text", ""))
                # Negation is checked in a bounded window around the predicate,
                # not across the entire paragraph, to avoid unrelated negations.
                window = sentence[max(0, trigger.get("start", 0)-55):min(len(sentence), trigger.get("end", 0)+65)]
                if NEGATION.search(window):
                    continue
                status = "planned" if PLANNED.search(window) else ("uncertain" if UNCERTAINTY.search(window) else "asserted")
                key = (source["entity_id"], target["entity_id"], kind, sentence_index, trigger.get("start", 0))
                if key in seen:
                    continue
                seen.add(key)
                paragraph_claims.append({
                    "source_id": source["entity_id"], "target_id": target["entity_id"],
                    "source_name": source.get("name", source["entity_id"]),
                    "target_name": target.get("name", target["entity_id"]),
                    "relationship_type": kind, "direction": claim.get("direction", "undetermined"),
                    "role_method": claim.get("role_method", "relationship_algorithm"),
                    "claim_status": status, "relationship_scope": "direct",
                    "relationship_context": paragraph[:1800],
                    "evidence_excerpt": sentence[:1200],
                    "product_context": "; ".join(sorted(set(m.group(0) for m in PRODUCT_CONTEXT.finditer(sentence))))[:300],
                    "trigger": phrase, "extraction_method": "hybrid_rules_v1",
                    "extraction_confidence": round(float(claim.get("role_clarity", 0.7)), 3),
                    "evidence_quality": "unrated_pending_source_assessment",
                    "corroboration_count": 0, "current_validity": status,
                })
        # Add adjacent role-reference sentences only as supporting context for
        # an already extracted pair. No new edge is inferred from coreference.
        for claim in paragraph_claims:
            # Attach a role-reference sentence only when this paragraph contains
            # one unambiguous established pair and the reference fits its type.
            role_terms = {
                "manufacturing_or_supply": r"\b(?:the supplier|the manufacturer|the component provider)\b",
                "compute_or_cloud": r"\b(?:the provider|the cloud provider|the infrastructure provider)\b",
                "customer_or_deployment": r"\b(?:the customer|the deployer|the recipient)\b",
                "strategic_partnership": r"\b(?:the agreement|the partnership|the alliance)\b",
                "research_collaboration": r"\b(?:the research team|the collaboration|the project)\b",
            }
            if len(paragraph_claims) == 1:
                role_pattern = role_terms.get(claim["relationship_type"])
                if role_pattern:
                    for sentence in sentences:
                        if sentence == claim["evidence_excerpt"]:
                            continue
                        if re.search(role_pattern, sentence, re.I) and re.search(r"\b(?:will|would|has|have|is|are|began|starts?|covers?)\b", sentence, re.I):
                            claim["relationship_context"] = (claim["relationship_context"] + " " + sentence)[:1800]
                            claim["contextual_support"] = "unambiguous_role_reference_in_same_paragraph"
                            break
            results.append(claim)
    return results
