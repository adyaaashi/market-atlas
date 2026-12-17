"""Source-grounded, inspectable explanations for map relationships."""
import json

def _humanize(value):
    return " ".join(part.capitalize() for part in str(value or "relationship").replace("_", " ").split())

def _direction_label(record):
    raw = record.get("direction_semantics", "")
    try:
        schema = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, json.JSONDecodeError):
        schema = {}
    if isinstance(schema, dict) and schema.get("source_role") and schema.get("target_role"):
        if schema.get("direction") == "undirected":
            return "Undirected · " + schema["source_role"] + " ↔ " + schema["target_role"]
        return schema["source_role"] + " → " + schema["target_role"]
    return record.get("direction", "")


def _safe_json_list(value):
    if not value:
        return []
    try:
        parsed = json.loads(value) if isinstance(value, str) else value
    except (TypeError, json.JSONDecodeError):
        return []
    return parsed if isinstance(parsed, list) else []

def build_relationship_explanations(relationships, candidates, evidence, entities):
    """Normalize edges and candidates without inventing claims or evidence."""
    names = {row.get("entity_id"): row.get("name", row.get("entity_id", "Unknown")) for row in entities}
    evidence_by_id = {}
    for row in evidence or []:
        evidence_by_id.setdefault(row.get("relationship_id", ""), []).append(row)
    records = []
    for rel in relationships or []:
        rid = rel.get("relationship_id", "")
        linked = sorted(evidence_by_id.get(rid, []), key=lambda x: x.get("publication_date", ""), reverse=True)
        raw = (rel.get("evidence_status") or "Unspecified").strip()
        folded = raw.casefold()
        status = ("Documented" if folded in {"documented", "verified"} else
                  "Reported" if folded == "reported" else
                  raw.title() if folded in {"inferred", "uncertain", "disputed"} else
                  "Illustrative" if folded == "illustrative" else raw)
        records.append({
            "record_id": rid, "record_kind": "recorded",
            "source_id": rel.get("source_id", ""), "target_id": rel.get("target_id", ""),
            "source_name": names.get(rel.get("source_id"), rel.get("source_id", "Unknown")),
            "target_name": names.get(rel.get("target_id"), rel.get("target_id", "Unknown")),
            "relationship_type": rel.get("relationship_type", "relationship"),
            "relationship_label": _humanize(rel.get("relationship_type", "relationship")),
            "status": status, "raw_status": raw,
            "explanation": (rel.get("description") or "").strip(),
            "direction": _direction_label(rel), "confidence": "", "confidence_label": "",
            "review_status": "", "scope": rel.get("relationship_scope", ""),
            "evidence": [{
                "title": x.get("source_title", ""), "publisher": x.get("source_name", ""),
                "date": x.get("publication_date", ""), "url": x.get("source_url", ""),
                "excerpt": x.get("evidence_summary", ""), "evidence_type": x.get("evidence_type", ""),
            } for x in linked],
            "last_evidence_date": linked[0].get("publication_date", "") if linked else "",
            "evidence_count": len(linked),
        })
    for candidate in candidates or []:
        cid = candidate.get("candidate_id", "")
        if not cid:
            continue
        taxonomy = (candidate.get("relationship_scope") or "").casefold() == "taxonomy_overlap"
        status = "Inferred" if taxonomy or (candidate.get("claim_status") or "").casefold() == "inferred" else "Reported · unverified"
        items = _safe_json_list(candidate.get("evidence_items"))
        if not items and any(candidate.get(k) for k in ("article_url", "evidence_excerpt")):
            items = [{
                "title": candidate.get("article_title", ""),
                "publisher": candidate.get("source_name_publication", ""),
                "published": candidate.get("published", ""), "url": candidate.get("article_url", ""),
                "excerpt": candidate.get("evidence_excerpt", ""),
            }]
        evidence_rows = [{
            "title": x.get("title", ""), "publisher": x.get("publisher", x.get("source_name", "")),
            "date": x.get("published", x.get("publication_date", "")),
            "url": x.get("url", x.get("source_url", "")),
            "excerpt": x.get("excerpt", x.get("evidence_summary", "")),
            "evidence_type": x.get("evidence_type", ""),
        } for x in items]
        try:
            score = float(candidate.get("confidence", ""))
            score_label = f"{score:.1f}/100 · review-priority score, not probability"
        except (TypeError, ValueError):
            score, score_label = None, ""
        records.append({
            "record_id": cid, "record_kind": "candidate",
            "source_id": candidate.get("source_id", ""), "target_id": candidate.get("target_id", ""),
            "source_name": candidate.get("source_name") or names.get(candidate.get("source_id"), candidate.get("source_id", "Unknown")),
            "target_name": candidate.get("target_name") or names.get(candidate.get("target_id"), candidate.get("target_id", "Unknown")),
            "relationship_type": candidate.get("relationship_type", "relationship"),
            "relationship_label": _humanize(candidate.get("relationship_type", "relationship")),
            "status": status, "raw_status": candidate.get("review_status", ""),
            "explanation": (candidate.get("discovery_reason") or "").strip(),
            "direction": _direction_label(candidate),
            "confidence": "" if score is None else f"{score:.1f}", "confidence_label": score_label,
            "review_status": candidate.get("review_status", ""),
            "scope": candidate.get("relationship_scope", ""), "evidence": evidence_rows,
            "last_evidence_date": candidate.get("published", ""), "evidence_count": len(evidence_rows),
        })
    return sorted(records, key=lambda x: (x["record_kind"] != "recorded",
        x["source_name"].casefold(), x["target_name"].casefold(), x["relationship_label"].casefold()))
