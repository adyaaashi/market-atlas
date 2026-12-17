"""Human-controlled promotion from review candidates to canonical relationships.

This module never auto-accepts candidates. The caller must explicitly request
decision='accepted' after human review and provide source-backed evidence.
"""
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent


def _read(path):
    path = Path(path)
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _write(path, rows, fields):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)


def _stable_id(*parts, prefix="R"):
    digest = hashlib.sha256("|".join(str(part or "") for part in parts).encode()).hexdigest()[:16].upper()
    return prefix + digest


def _evidence_items(candidate):
    try:
        rows = json.loads(candidate.get("evidence_items") or "[]")
    except (TypeError, ValueError):
        rows = []
    if not rows and (candidate.get("article_url") or candidate.get("evidence_excerpt")):
        rows = [{
            "title": candidate.get("article_title", ""),
            "publisher": candidate.get("source_name_publication", ""),
            "published": candidate.get("published", ""),
            "url": candidate.get("article_url", ""),
            "excerpt": candidate.get("evidence_excerpt", ""),
        }]
    return [row for row in rows if row.get("url") and row.get("excerpt")]


def validate_candidate_for_acceptance(candidate, entities):
    """Return validation errors; do not change or accept the candidate."""
    errors = []
    entity_by_id = {row.get("entity_id"): row for row in entities or [] if row.get("entity_id")}
    known = set(entity_by_id)
    try:
        from .relationship_taxonomy import CANONICAL_RELATIONSHIP_TYPES, STRUCTURAL_RELATIONSHIP_TYPES
    except ImportError:
        from relationship_taxonomy import CANONICAL_RELATIONSHIP_TYPES, STRUCTURAL_RELATIONSHIP_TYPES
    structural_types = set(STRUCTURAL_RELATIONSHIP_TYPES)
    source, target = candidate.get("source_id", ""), candidate.get("target_id", "")
    if not source or source not in known:
        errors.append("Source entity is not resolved to the canonical registry.")
    if not target or target not in known:
        errors.append("Target entity is not resolved to the canonical registry.")
    if source in known and target in known:
        source_type = str(entity_by_id[source].get("entity_type", "")).casefold()
        target_type = str(entity_by_id[target].get("entity_type", "")).casefold()
        if source_type == "company" and target_type == "company":
            if candidate.get("relationship_type") not in CANONICAL_RELATIONSHIP_TYPES:
                errors.append("Company-to-company edges must use one of the ten canonical direct relationship types.")
        elif (source_type == "company") != (target_type == "company") and candidate.get("relationship_scope") == "ecosystem_structural" and candidate.get("relationship_type") in structural_types:
            pass
        else:
            errors.append("Ecosystem structural edges must link one tracked company to one registered non-company entity using a structural predicate.")
    if source and source == target:
        errors.append("An entity cannot have a relationship with itself.")
    if not candidate.get("relationship_type"):
        errors.append("Relationship type is missing.")
    if (candidate.get("claim_status") or "").casefold() in {"negated", "rejected", "not_established"}:
        errors.append("The evidence does not assert an established relationship.")
    items = _evidence_items(candidate)
    if not items or not any(str(item.get("url") or "").startswith(("https://", "http://"))
                            and str(item.get("excerpt") or "").strip() for item in items):
        errors.append("At least one valid source URL and supporting excerpt are required.")
    if (candidate.get("review_status") or "").casefold().startswith("rejected"):
        errors.append("A rejected candidate cannot be accepted without a new candidate record.")
    return errors


def apply_review_decision(candidate, decision, entities, relationships=None, evidence=None,
                          reviewer="human_reviewer", reason=""):
    """Apply one explicit human decision and return updated canonical records."""
    decision = str(decision or "").casefold()
    if decision not in {"accepted", "rejected", "needs_review", "superseded"}:
        raise ValueError("Decision must be accepted, rejected, needs_review, or superseded.")
    relationships = [dict(row) for row in (relationships or [])]
    evidence = [dict(row) for row in (evidence or [])]
    now = datetime.now(timezone.utc).isoformat()
    errors = validate_candidate_for_acceptance(candidate, entities)
    if decision == "accepted" and errors:
        raise ValueError("Cannot accept candidate: " + " ".join(errors))
    entity_by_id = {row.get("entity_id"): row for row in entities or [] if row.get("entity_id")}
    source, target = candidate.get("source_id", ""), candidate.get("target_id", "")
    kind = candidate.get("relationship_type", "")
    relationship_id = _stable_id(source, target, kind)
    review = {
        "candidate_id": candidate.get("candidate_id", ""),
        "decision": decision, "reviewed_at": now, "reviewer": reviewer,
        "reason": reason or ("Human accepted evidence-backed candidate." if decision == "accepted" else "Human review decision."),
    }
    if decision != "accepted":
        return {"decision": review, "relationships": relationships, "evidence": evidence,
                "relationship_id": "", "validation_errors": errors}
    items = _evidence_items(candidate)
    description = candidate.get("evidence_excerpt") or candidate.get("discovery_reason", "")
    symmetric = kind in {"strategic_partnership", "research_collaboration", "competition", "technology_integration"}
    endpoint_key = tuple(sorted((source, target))) if symmetric else (source, target)
    relation = None
    for row in relationships:
        if row.get("relationship_type") != kind:
            continue
        row_pair = tuple(sorted((row.get("source_id", ""), row.get("target_id", "")))) if symmetric else (row.get("source_id", ""), row.get("target_id", ""))
        if row_pair == endpoint_key:
            relation = row
            break
    if relation is not None:
        relationship_id = relation.get("relationship_id") or relationship_id
        relation["evidence_status"] = "Documented"
        relation["description"] = relation.get("description") or description
        relation["relationship_scope"] = candidate.get("relationship_scope", relation.get("relationship_scope", "direct"))
        relation["direction"] = candidate.get("direction", relation.get("direction", ""))
        relation["direction_semantics"] = json.dumps(candidate.get("direction_semantics", {}), ensure_ascii=False) if isinstance(candidate.get("direction_semantics"), dict) else candidate.get("direction_semantics", relation.get("direction_semantics", ""))
        relation["source_url"] = next((item.get("url", "") for item in items if item.get("url")), relation.get("source_url", ""))
        relation["source_entity_type"] = entity_by_id.get(source, {}).get("entity_type", "")
        relation["target_entity_type"] = entity_by_id.get(target, {}).get("entity_type", "")
        relation["claim_status"] = candidate.get("claim_status", relation.get("claim_status", "asserted"))
        relation["valid_from"] = candidate.get("valid_from") or relation.get("valid_from", "")
        relation["valid_to"] = candidate.get("valid_to") or relation.get("valid_to", "")
        relation["extraction_confidence"] = candidate.get("extraction_confidence", relation.get("extraction_confidence", ""))
        relation["evidence_quality"] = candidate.get("evidence_quality", relation.get("evidence_quality", "unrated"))
        claim_state = (candidate.get("claim_status") or "asserted").casefold()
        relation["current_validity"] = ("active_evidence" if claim_state in {"asserted", "active", "confirmed"} and candidate.get("current_validity") == "unverified"
            else candidate.get("current_validity") or relation.get("current_validity", "unverified"))
    if relation is None:
        relation = {
            "relationship_id": relationship_id, "source_id": source, "target_id": target,
            "relationship_type": kind, "description": description,
            "source_entity_type": entity_by_id.get(source, {}).get("entity_type", ""),
            "target_entity_type": entity_by_id.get(target, {}).get("entity_type", ""),
            "evidence_status": "Documented",
            "relationship_scope": candidate.get("relationship_scope", "direct"),
            "direction": candidate.get("direction", ""),
            "direction_semantics": json.dumps(candidate.get("direction_semantics", {}), ensure_ascii=False)
                if isinstance(candidate.get("direction_semantics"), dict) else candidate.get("direction_semantics", ""),
            "source_url": next((item.get("url", "") for item in items if item.get("url")), ""),
            "source_entity_type": entity_by_id.get(source, {}).get("entity_type", ""),
            "target_entity_type": entity_by_id.get(target, {}).get("entity_type", ""),
            "claim_status": candidate.get("claim_status", "asserted"),
            "valid_from": candidate.get("valid_from", ""),
            "valid_to": candidate.get("valid_to", ""),
            "first_observed": candidate.get("first_observed") or now,
            "last_confirmed": candidate.get("published", "") if (candidate.get("claim_status") or "").casefold() in {"asserted", "active", "confirmed"} else "",
            "extraction_confidence": candidate.get("extraction_confidence", ""),
            "evidence_quality": candidate.get("evidence_quality", "unrated"),
            "corroboration_count": candidate.get("corroboration_count", candidate.get("independent_source_count", "0")),
            "current_validity": ("active_evidence" if (candidate.get("claim_status") or "asserted").casefold() in {"asserted", "active", "confirmed"} and candidate.get("current_validity") == "unverified"
                else candidate.get("current_validity", "unverified")),
            "source_ids": "",
        }
        relationships.append(relation)
    known = {(row.get("relationship_id"), row.get("source_url"), row.get("evidence_summary")) for row in evidence}
    for item in items:
        identity = (relationship_id, item.get("url", ""), item.get("excerpt", ""))
        if identity in known:
            continue
        evidence.append({
            "relationship_id": relationship_id,
            "source_title": item.get("title", candidate.get("article_title", "")),
            "source_name": item.get("publisher", item.get("source_name", candidate.get("source_name_publication", ""))),
            "publication_date": item.get("published", candidate.get("published", "")),
            "source_url": item.get("url", candidate.get("article_url", "")),
            "evidence_summary": item.get("excerpt", candidate.get("evidence_excerpt", "")),
            "evidence_type": item.get("evidence_type", "primary_or_secondary_source"),
            "source_domain": item.get("domain", item.get("source_domain", "")),
            "source_kind": item.get("source_kind", ""),
        })
        known.add(identity)
    confirmed_dates = [item.get("published", "") for item in items
                       if (candidate.get("claim_status") or "").casefold() in {"asserted", "active", "confirmed"}]
    relation["last_confirmed"] = max([relation.get("last_confirmed", "")] + confirmed_dates)
    relation["source_entity_type"] = entity_by_id.get(source, {}).get("entity_type", "")
    relation["target_entity_type"] = entity_by_id.get(target, {}).get("entity_type", "")
    linked_evidence = [row for row in evidence if row.get("relationship_id") == relationship_id]
    relation["source_ids"] = json.dumps(sorted({row.get("source_url", "") for row in linked_evidence if row.get("source_url")}), ensure_ascii=False)
    relation["corroboration_count"] = str(len({row.get("source_domain") or row.get("source_url", "") for row in linked_evidence if row.get("source_domain") or row.get("source_url")}))
    return {"decision": review, "relationships": relationships, "evidence": evidence,
            "relationship_id": relationship_id, "validation_errors": []}


def persist_review_decision(result, data_dir=None):
    """Persist the human decision, canonical relationship record, and linked evidence."""
    root = Path(data_dir) if data_dir else DATA_DIR
    decisions_path = root / "relationship_review_decisions.csv"
    relationships_path = root / "relationships.csv"
    evidence_path = root / "relationship_evidence.csv"
    decisions = _read(decisions_path)
    decisions = [row for row in decisions if row.get("candidate_id") != result["decision"]["candidate_id"]]
    decisions.append(result["decision"])
    _write(decisions_path, decisions, ["candidate_id", "decision", "reviewed_at", "reviewer", "reason"])
    if result["decision"]["decision"] == "accepted":
        _write(relationships_path, result["relationships"], [
            "relationship_id", "source_id", "target_id", "relationship_type", "description",
            "evidence_status", "relationship_scope", "direction", "claim_status",
            "valid_from", "valid_to", "first_observed", "last_confirmed", "source_ids",
            "direction_semantics", "source_entity_type", "target_entity_type", "source_url",
            "extraction_confidence", "evidence_quality", "corroboration_count", "current_validity",
        ])
        _write(evidence_path, result["evidence"], [
            "relationship_id", "source_title", "source_name", "publication_date",
            "source_url", "evidence_summary", "evidence_type", "source_domain", "source_kind",
        ])
    return result
