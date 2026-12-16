"""Quantitative utilities for evidence-led relationship intelligence.

All scores are transparent review indices, not probabilities. Fuzzy entity
matches are suggestions only and must never create graph nodes or edges
without explicit resolution.
"""
from collections import Counter
from difflib import SequenceMatcher
import math
import re
import unicodedata


LEGAL_SUFFIXES = {
    "inc", "incorporated", "corp", "corporation", "company", "co",
    "limited", "ltd", "plc", "llc", "lp", "holdings", "holding",
    "group", "sa", "nv", "ag", "se", "pte",
}
TOKEN_RE = re.compile(r"[a-z0-9]+")
DEFAULT_SIMILARITY_THRESHOLD = 0.82


def normalize_entity_name(value):
    """Normalize punctuation/case and remove common legal suffixes."""
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    tokens = TOKEN_RE.findall(value.casefold())
    while tokens and tokens[-1] in LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def _entity_aliases(entity):
    aliases = [entity.get("name", "")]
    for field in ("aliases", "subsidiaries", "brands", "business_units"):
        aliases.extend(
            part.strip()
            for part in re.split(r"[;|,]", entity.get(field, "") or "")
            if part.strip()
        )
    return [alias for alias in aliases if alias]


def unique_normalized_aliases(entities):
    """Return safe normalized aliases, excluding ambiguous cross-entity keys."""
    owners = {}
    raw_by_entity = {}
    for entity in entities:
        entity_id = entity.get("entity_id", "")
        if not entity_id or entity.get("entity_type", "").casefold() != "company":
            continue
        raw_by_entity[entity_id] = []
        for alias in _entity_aliases(entity):
            key = normalize_entity_name(alias)
            if len(key) >= 3:
                owners.setdefault(key, set()).add(entity_id)
                raw_by_entity[entity_id].append((alias, key))
    return {
        entity_id: sorted(
            {
                value
                for alias, key in pairs if len(owners.get(key, ())) == 1
                for value in (alias, key)
                if value
            },
            key=len,
            reverse=True,
        )
        for entity_id, pairs in raw_by_entity.items()
    }


def rank_entity_matches(query, entities, limit=5, threshold=DEFAULT_SIMILARITY_THRESHOLD):
    """Suggest possible registry matches; never auto-resolve fuzzy matches."""
    query_key = normalize_entity_name(query)
    if not query_key:
        return []
    query_tokens = set(query_key.split())
    results = []
    for entity in entities:
        if entity.get("entity_type", "").casefold() != "company":
            continue
        best = (0.0, "")
        for alias in _entity_aliases(entity):
            alias_key = normalize_entity_name(alias)
            if not alias_key:
                continue
            alias_tokens = set(alias_key.split())
            union = query_tokens | alias_tokens
            jaccard = len(query_tokens & alias_tokens) / len(union) if union else 0.0
            sequence = SequenceMatcher(None, query_key, alias_key).ratio()
            containment = 1.0 if query_key == alias_key else (
                0.92 if min(len(query_key), len(alias_key)) >= 5
                and (query_key in alias_key or alias_key in query_key) else 0.0
            )
            score = max(containment, 0.92 * sequence, 0.60 * sequence + 0.40 * jaccard)
            if score > best[0]:
                best = (score, alias)
        if best[0] >= threshold:
            results.append({
                "entity_id": entity.get("entity_id", ""),
                "entity_name": entity.get("name", ""),
                "matched_alias": best[1],
                "similarity": round(best[0], 4),
                "resolution_status": "suggestion_only",
            })
    return sorted(results, key=lambda row: (-row["similarity"], row["entity_name"]))[:limit]


def _tokens(text):
    return TOKEN_RE.findall(str(text or "").casefold())


def tfidf_cosine_similarity(left, right, corpus=None):
    """Cosine similarity over TF-IDF vectors, with a tiny dependency-free corpus."""
    left_tokens, right_tokens = _tokens(left), _tokens(right)
    if not left_tokens or not right_tokens:
        return 0.0
    documents = list(corpus or []) + [left, right]
    document_count = max(1, len(documents))
    document_frequency = Counter()
    for document in documents:
        document_frequency.update(set(_tokens(document)))
    def vector(tokens):
        counts = Counter(tokens)
        total = max(1, len(tokens))
        return {
            token: (count / total) * (math.log((document_count + 1) / (document_frequency[token] + 1)) + 1)
            for token, count in counts.items()
        }
    a, b = vector(left_tokens), vector(right_tokens)
    dot = sum(value * b.get(token, 0.0) for token, value in a.items())
    norm_a = math.sqrt(sum(value * value for value in a.values()))
    norm_b = math.sqrt(sum(value * value for value in b.values()))
    return dot / (norm_a * norm_b) if norm_a and norm_b else 0.0


def cluster_near_duplicate_evidence(items, similarity_threshold=0.84):
    """Group near-duplicate excerpts so syndicated copies do not count as corroboration."""
    clusters = []
    for item in items or []:
        text = item.get("excerpt") or item.get("evidence_excerpt") or ""
        if not text:
            clusters.append([item])
            continue
        placed = False
        for cluster in clusters:
            representative = cluster[0].get("excerpt") or cluster[0].get("evidence_excerpt") or ""
            if tfidf_cosine_similarity(text, representative) >= similarity_threshold:
                cluster.append(item)
                placed = True
                break
        if not placed:
            clusters.append([item])
    return clusters


def evidence_strength_index(kind, features, weights):
    """Return a weighted-geometric evidence index (0-100), not a probability.

    The geometric aggregation penalizes a candidate with a critically weak
    dimension instead of allowing strong keyword matches to mask poor evidence.
    """
    names = ("language", "role_clarity", "context", "source", "corroboration", "recency")
    normalized = [max(0.0, min(1.0, float(features.get(name, 0.0)))) for name in names]
    safe_weights = [max(0.0, float(weight)) for weight in weights]
    total_weight = sum(safe_weights)
    if total_weight <= 0:
        safe_weights = [1 / len(names)] * len(names)
    else:
        safe_weights = [weight / total_weight for weight in safe_weights]
    floor = 0.05
    log_score = sum(
        weight * math.log(floor + (1 - floor) * value)
        for weight, value in zip(safe_weights, normalized)
    )
    score = 100 * math.exp(log_score)
    return round(max(0.0, min(100.0, score)), 1), {
        "aggregation_method": "weighted_geometric_evidence_index",
        "algorithm": kind,
        "score_is_probability": False,
        "feature_values": {name: round(value, 4) for name, value in zip(names, normalized)},
        "normalized_weights": {name: round(value, 4) for name, value in zip(names, safe_weights)},
        # Backward-compatible weighted contributions for the existing UI/tests.
        **{name: round(value * weight * 100, 1)
           for name, value, weight in zip(names, normalized, safe_weights)},
        "weakest_dimension": names[normalized.index(min(normalized))],
    }
