"""Temporal relationship summaries from recorded evidence and lifecycle history."""
from collections import Counter, defaultdict


def build_temporal_relationship_summary(relationships, history):
    """Summarize observed transitions; missing dates remain unknown, not inferred."""
    transitions_by_month = Counter()
    status_counts = Counter()
    latest_by_key = {}
    for row in history or []:
        observed = str(row.get("observed_at", "") or "")
        month = observed[:7] if len(observed) >= 7 else "unknown_date"
        transitions_by_month[month] += 1
        key = row.get("relationship_key", "")
        if key:
            current = latest_by_key.get(key)
            if current is None or observed >= str(current.get("observed_at", "")):
                latest_by_key[key] = row
    for row in latest_by_key.values():
        status_counts[row.get("new_status", "unknown")] += 1
    records = []
    for row in relationships or []:
        records.append({
            "relationship_id": row.get("relationship_id", ""),
            "source_id": row.get("source_id", ""),
            "target_id": row.get("target_id", ""),
            "relationship_type": row.get("relationship_type", ""),
            "claim_status": row.get("claim_status", "unknown"),
            "valid_from": row.get("valid_from", ""),
            "valid_to": row.get("valid_to", ""),
            "first_observed": row.get("first_observed", ""),
            "last_confirmed": row.get("last_confirmed", ""),
            "date_confidence": "explicit_dates" if row.get("valid_from") or row.get("valid_to") else "validity_dates_unknown",
        })
    return {
        "transition_counts_by_month": dict(sorted(transitions_by_month.items())),
        "latest_lifecycle_status_counts": dict(sorted(status_counts.items())),
        "relationship_records": records,
        "unknown_validity_date_count": sum(row["date_confidence"] == "validity_dates_unknown" for row in records),
    }
