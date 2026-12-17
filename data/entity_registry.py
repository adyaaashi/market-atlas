"""Shared canonical company registry and collision-safe alias resolution.

All acquisition and discovery pipelines should call this module rather than
maintaining private alias dictionaries. Fuzzy matches are suggestions only.
"""
import csv
import re
from difflib import SequenceMatcher
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent
ENTITIES_FILE = DATA_DIR / "entities.csv"
ALIASES_FILE = DATA_DIR / "entity_aliases.csv"
LEGAL_SUFFIXES = {
    "inc", "incorporated", "corp", "corporation", "co", "company",
    "ltd", "limited", "llc", "plc", "lp", "llp", "gmbh", "ag", "sa",
    "nv", "holdings", "holding",
}


def normalize_entity_name(value):
    """Normalize spelling and legal suffixes without using fuzzy inference."""
    text = str(value or "").casefold().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    tokens = text.split()
    while tokens and tokens[-1] in LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def read_csv(path):
    path = Path(path)
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def load_entities(path=None):
    return read_csv(path or ENTITIES_FILE)


def load_alias_rows(path=None):
    return read_csv(path or ALIASES_FILE)


def aliases_for_entity(entity, alias_rows=None):
    """Return aliases from the canonical alias table and legacy entity fields."""
    entity_id = str(entity.get("entity_id", ""))
    values = {str(entity.get("name", "")).strip()}
    for row in alias_rows if alias_rows is not None else load_alias_rows():
        if row.get("entity_id") == entity_id and row.get("alias", "").strip():
            values.add(row["alias"].strip())
    for field in ("aliases", "subsidiaries", "brands", "business_units"):
        raw = entity.get(field, "") or ""
        if isinstance(raw, (list, tuple, set)):
            values.update(str(part).strip() for part in raw if str(part).strip())
        else:
            values.update(part.strip() for part in re.split(r"[;|,]", raw) if part.strip())
    return sorted((value for value in values if value), key=lambda value: (-len(value), value.casefold()))


def build_alias_index(entities, alias_rows=None):
    """Map normalized aliases to all matching IDs; collisions remain explicit."""
    index = {}
    for entity in entities or []:
        if str(entity.get("entity_type", "Company")).casefold() != "company":
            continue
        entity_id = entity.get("entity_id", "")
        if not entity_id:
            continue
        for alias in aliases_for_entity(entity, alias_rows):
            key = normalize_entity_name(alias)
            if key:
                index.setdefault(key, set()).add(entity_id)
    return {key: frozenset(ids) for key, ids in index.items()}


def resolve_entity_name(name, entities, alias_rows=None):
    """Resolve exact normalized aliases; ambiguous aliases are never auto-assigned."""
    index = build_alias_index(entities, alias_rows)
    key = normalize_entity_name(name)
    ids = index.get(key, frozenset())
    by_id = {row.get("entity_id"): row for row in entities or []}
    if len(ids) == 1:
        entity_id = next(iter(ids))
        return {"status": "matched", "entity_id": entity_id,
                "entity": by_id.get(entity_id), "matched_alias": str(name or "")}
    if len(ids) > 1:
        return {"status": "ambiguous", "entity_ids": sorted(ids),
                "matched_alias": str(name or "")}
    return {"status": "unresolved", "entity_id": "", "matched_alias": str(name or "")}


def alias_collisions(entities, alias_rows=None):
    """Return aliases that resolve to multiple canonical company IDs."""
    return {
        alias: sorted(ids) for alias, ids in build_alias_index(entities, alias_rows).items()
        if len(ids) > 1
    }


def fuzzy_entity_suggestions(name, entities, alias_rows=None, limit=5, threshold=0.78):
    """Return ranked review suggestions; this function never assigns an entity."""
    query = normalize_entity_name(name)
    if not query:
        return []
    ranked = []
    for entity in entities or []:
        if str(entity.get("entity_type", "Company")).casefold() != "company":
            continue
        best = max(
            (SequenceMatcher(None, query, normalize_entity_name(alias)).ratio()
             for alias in aliases_for_entity(entity, alias_rows)),
            default=0.0,
        )
        if best >= threshold:
            ranked.append({"entity_id": entity.get("entity_id", ""),
                           "name": entity.get("name", ""),
                           "similarity": round(best, 4),
                           "resolution_status": "suggestion_only"})
    return sorted(ranked, key=lambda row: (-row["similarity"], row["entity_id"]))[:max(0, int(limit))]


def compile_alias_patterns(entities, alias_rows=None):
    """Return longest-first regex patterns, excluding ambiguous normalized aliases."""
    import re as regex
    index = build_alias_index(entities, alias_rows)
    by_id = {row.get("entity_id"): row for row in entities or []}
    patterns = []
    for normalized, ids in index.items():
        if len(ids) != 1:
            continue
        entity_id = next(iter(ids))
        entity = by_id.get(entity_id, {})
        for alias in aliases_for_entity(entity, alias_rows):
            if normalize_entity_name(alias) != normalized:
                continue
            patterns.append((entity_id, entity.get("name", entity_id),
                             regex.compile(r"(?<![A-Za-z0-9])" + regex.escape(alias) + r"(?![A-Za-z0-9])", regex.I),
                             len(alias)))
    # Deduplicate exact alias/entity pairs.
    unique = {(row[0], row[2].pattern.casefold()): row for row in patterns}
    return sorted(unique.values(), key=lambda row: (-row[3], row[0], row[2].pattern.casefold()))
