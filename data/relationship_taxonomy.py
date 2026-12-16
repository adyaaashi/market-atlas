"""Canonical relationship taxonomy and legacy-label normalization.

Relationship type describes the nature of a connection. Lifecycle, direction,
evidence quality, and review status are separate dimensions and must not be
encoded in the type label.
"""

CANONICAL_RELATIONSHIP_TYPES = (
    "acquisition",
    "strategic_partnership",
    "investment",
    "manufacturing_or_supply",
    "compute_or_cloud",
    "customer_or_deployment",
    "technology_integration",
    "research_collaboration",
    "licensing",
    "competition",
)

RELATIONSHIP_TYPE_ALIASES = {
    # Explicit historical labels found in the committed relationship registry.
    "compute_partnership": "compute_or_cloud",
    "manufacturing_partner": "manufacturing_or_supply",
    "co_develops_memory": "strategic_partnership",
    # Common spelling/format variants from older imports.
    "manufacturing_and_supply": "manufacturing_or_supply",
    "supply_relationship": "manufacturing_or_supply",
    "cloud_partnership": "compute_or_cloud",
    "cloud_provider": "compute_or_cloud",
    "customer_relationship": "customer_or_deployment",
    "deployment": "customer_or_deployment",
    "technology_integration_with": "technology_integration",
    "joint_research": "research_collaboration",
    "research_partnership": "research_collaboration",
    "license": "licensing",
    "merger_or_acquisition": "acquisition",
}

def normalize_relationship_type(value):
    """Return a canonical type for a known label; preserve unknown labels.

    Unknown labels are deliberately not guessed into one of the ten types.
    Callers can surface them for remediation instead of silently misclassifying.
    """
    raw = str(value or "").strip().casefold()
    if raw in CANONICAL_RELATIONSHIP_TYPES:
        return raw
    return RELATIONSHIP_TYPE_ALIASES.get(raw, raw)

def normalize_relationship_record(record):
    """Copy a relationship/candidate record with its type normalized."""
    normalized = dict(record)
    original = str(normalized.get("relationship_type", "") or "").strip()
    canonical = normalize_relationship_type(original)
    if canonical != original.casefold():
        normalized.setdefault("relationship_type_original", original)
    normalized["relationship_type"] = canonical
    return normalized

def audit_relationship_types(records):
    """Return canonical counts and unknown labels without mutating input rows."""
    counts = {kind: 0 for kind in CANONICAL_RELATIONSHIP_TYPES}
    aliases = {}
    unknown = {}
    for record in records or []:
        original = str(record.get("relationship_type", "") or "").strip()
        canonical = normalize_relationship_type(original)
        if canonical in counts:
            counts[canonical] += 1
            if original.casefold() != canonical:
                aliases[original] = aliases.get(original, 0) + 1
        elif original:
            unknown[original] = unknown.get(original, 0) + 1
    return {
        "canonical_counts": counts,
        "legacy_alias_counts": aliases,
        "unknown_type_counts": unknown,
        "total": sum(counts.values()) + sum(unknown.values()),
    }
