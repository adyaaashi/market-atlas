"""Evidence-led extraction of company ↔ technology/product/industry structure.

This is a separate candidate pipeline from direct company-to-company claims.
It emits review-only structural candidates and never promotes them itself.
"""
import hashlib
import json
import re

try:
    from .entity_registry import aliases_for_entity
except ImportError:
    from entity_registry import aliases_for_entity

PREDICATES = (
    ("develops", re.compile(r"\b(?:develops?|developed|developing)\b", re.I)),
    ("produces", re.compile(r"\b(?:produces?|produced|manufactures?|manufactured|fabricates?|fabricated)\b", re.I)),
    ("uses", re.compile(r"\b(?:uses?|used|using|adopts?|adopted|deploys?|deployed)\b", re.I)),
    ("operates_in", re.compile(r"\boperates? in\b", re.I)),
    ("belongs_to", re.compile(r"\bbelongs? to\b", re.I)),
    ("affects", re.compile(r"\b(?:affects?|impacts?|impacted)\b", re.I)),
    ("supports", re.compile(r"\b(?:supports?|supported|powers?|powered)\b", re.I)),
    ("integrates_with", re.compile(r"\bintegrates? with\b", re.I)),
    ("provides_infrastructure", re.compile(r"\bprovides?\b.{0,70}\b(?:cloud|compute|infrastructure|capacity)\b", re.I)),
)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9])")
NEGATION = re.compile(r"\b(?:not|never|no longer|did not|does not|denies|denied)\b", re.I)
PLANNED = re.compile(r"\b(?:plans? to|proposes? to|intends? to|expects? to|will begin|set to)\b", re.I)
UNCERTAIN = re.compile(r"\b(?:may|might|could|potentially|reportedly|allegedly|rumoured|rumored)\b", re.I)


def _entity_patterns(entities):
    patterns = []
    for entity in entities or []:
        entity_id = entity.get("entity_id", "")
        if not entity_id:
            continue
        aliases = aliases_for_entity(entity) if str(entity.get("entity_type", "")).casefold() == "company" else [
            entity.get("name", "")
        ]
        for alias in aliases:
            alias = str(alias or "").strip()
            if len(alias) < 2:
                continue
            patterns.append((entity, alias, re.compile(
                r"(?<![A-Za-z0-9])" + re.escape(alias) + r"(?![A-Za-z0-9])", re.I)))
    return sorted(patterns, key=lambda row: (-len(row[1]), row[0].get("entity_id", "")))


def _mentions(sentence, patterns):
    found = []
    for entity, alias, pattern in patterns:
        for match in pattern.finditer(sentence):
            found.append({"entity": entity, "start": match.start(), "end": match.end(),
                          "alias": alias, "surface": match.group(0)})
    found.sort(key=lambda row: (row["start"], -(row["end"] - row["start"])))
    result = []
    for item in found:
        if any(item["start"] < old["end"] and item["end"] > old["start"] for old in result):
            continue
        result.append(item)
    return result


def discover_ecosystem_relationships(entities, documents):
    """Return candidates linking companies to registered non-company entities."""
    patterns = _entity_patterns(entities)
    entity_by_id = {row.get("entity_id"): row for row in entities or []}
    output, seen = [], set()
    for document in documents or []:
        text = "\n".join(str(document.get(field) or "") for field in ("title", "summary", "full_text", "text", "content"))
        for sentence in (part.strip() for part in SENTENCE_SPLIT.split(text) if part.strip()):
            mentions = _mentions(sentence, patterns)
            issuer_id = document.get("entity_id") or document.get("focal_entity_id") or ""
            issuer = entity_by_id.get(issuer_id)
            is_sec_document = ("sec" in str(document.get("collection_method", "")).casefold()
                or "sec" in str(document.get("source_type", "")).casefold()
                or bool(document.get("form") or document.get("form_type")))
            if is_sec_document and issuer and str(issuer.get("entity_type", "")).casefold() == "company" and issuer_id not in {row["entity"].get("entity_id") for row in mentions}:
                issuer_reference = re.search(r"\b(?:we|us|our|ourselves|the company|the group|the issuer)\b", sentence, re.I)
                if issuer_reference:
                    mentions.append({"entity": issuer, "start": issuer_reference.start(),
                        "end": issuer_reference.end(), "alias": issuer_reference.group(0),
                        "surface": issuer_reference.group(0), "implicit_issuer": True})
                    mentions.sort(key=lambda row: (row["start"], -(row["end"]-row["start"])))
            companies = [row for row in mentions if str(row["entity"].get("entity_type", "")).casefold() == "company"]
            ecosystem = [row for row in mentions if str(row["entity"].get("entity_type", "")).casefold() != "company"]
            if not companies or not ecosystem:
                continue
            for relationship_type, predicate in PREDICATES:
                for trigger in predicate.finditer(sentence):
                    before = [row for row in mentions if row["end"] <= trigger.start()]
                    after = [row for row in mentions if row["start"] >= trigger.end()]
                    if not before or not after:
                        continue
                    left, right = before[-1], after[0]
                    left_type = str(left["entity"].get("entity_type", "")).casefold()
                    right_type = str(right["entity"].get("entity_type", "")).casefold()
                    if left_type == right_type or left["entity"]["entity_id"] == right["entity"]["entity_id"]:
                        continue
                    # Orient the most common active constructions explicitly.
                    source, target = left, right
                    if relationship_type == "affects" and left_type not in {"event", "market driver"} and right_type in {"event", "market driver"}:
                        source, target = right, left
                    elif relationship_type == "supports" and left_type not in {"technology", "product"} and right_type in {"technology", "product"}:
                        source, target = right, left
                    elif relationship_type == "belongs_to":
                        source, target = left, right
                    elif relationship_type == "operates_in":
                        source, target = left, right
                    elif relationship_type in {"uses", "integrates_with", "develops", "produces", "provides_infrastructure"}:
                        if left_type != "company" and right_type == "company":
                            source, target = right, left
                    excerpt = sentence[:1200]
                    window = sentence[max(0, trigger.start()-55):min(len(sentence), trigger.end()+65)]
                    if NEGATION.search(window):
                        continue
                    claim_status = "planned" if PLANNED.search(window) else ("uncertain" if UNCERTAIN.search(window) else "asserted")
                    source_entity, target_entity = source["entity"], target["entity"]
                    key = (source_entity["entity_id"], target_entity["entity_id"], relationship_type, document.get("url", ""), excerpt)
                    if key in seen:
                        continue
                    seen.add(key)
                    candidate_id = "ECO" + hashlib.sha256("|".join(key).encode("utf-8")).hexdigest()[:14].upper()
                    url = document.get("url", "")
                    evidence = [{
                        "title": document.get("title", ""), "url": url,
                        "published": document.get("published", ""),
                        "publisher": document.get("source_name", ""),
                        "excerpt": excerpt, "domain": document.get("domain", ""),
                    }]
                    output.append({
                        "candidate_id": candidate_id,
                        "source_id": source_entity["entity_id"], "target_id": target_entity["entity_id"],
                        "source_name": source_entity.get("name", source_entity["entity_id"]),
                        "target_name": target_entity.get("name", target_entity["entity_id"]),
                        "source_entity_type": source_entity.get("entity_type", ""),
                        "target_entity_type": target_entity.get("entity_type", ""),
                        "relationship_type": relationship_type,
                        "confidence": "",
                        "review_status": "Needs review - ecosystem structural claim",
                        "article_title": document.get("title", ""), "article_url": url,
                        "published": document.get("published", ""),
                        "source_name_publication": document.get("source_name", ""),
                        "matched_entities": source_entity.get("name", "") + "; " + target_entity.get("name", ""),
                        "discovery_reason": "Explicit company-to-ecosystem predicate. Review source, entity identity and direction before acceptance.",
                        "claim_status": claim_status, "relationship_scope": "ecosystem_structural",
                        "direction": "directed",
                        "direction_semantics": json.dumps({
                            "direction": "directed",
                            "source_role": source_entity.get("entity_type", "entity").casefold(),
                            "target_role": target_entity.get("entity_type", "entity").casefold(),
                        }, sort_keys=True),
                        "evidence_excerpt": excerpt, "evidence_count": "1",
                        "independent_source_count": "0",
                        "source_domain": document.get("domain", ""),
                        "score_components": json.dumps({"algorithm": "ecosystem_predicate_v1", "score_is_probability": False, "score_is_calibrated": False}),
                        "evidence_items": json.dumps(evidence, ensure_ascii=False),
                        "relationship_context": sentence,
                        "extraction_method": "ecosystem_predicate_v1",
                        "extraction_confidence": "0.7",
                        "evidence_quality": "unrated_pending_source_assessment",
                        "corroboration_count": "0", "current_validity": "unverified",
                        "valid_from": "", "valid_to": "", "first_observed": "",
                        "last_confirmed": document.get("published", ""),
                        "source_ids": json.dumps([url] if url else []),
                    })
    return output
