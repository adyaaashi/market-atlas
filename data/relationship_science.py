"""Quantitative quality controls for relationship discovery.

This module separates asserted relationships from investigative co-mention leads,
adds a conservative market-scope gate for competition, and provides benchmark
metrics for manually labelled evaluation. Scores are diagnostics, not probabilities.
"""
from collections import defaultdict
from itertools import combinations
import re


def build_subsector_index(subsectors):
    """Map company IDs to their explicitly curated subsector IDs and keywords."""
    index = defaultdict(set)
    for row in subsectors or []:
        subsector_id = (row.get("subsector_id") or "").strip()
        company_ids = re.split(r"[;,|]", row.get("company_ids") or "")
        for company_id in company_ids:
            company_id = company_id.strip()
            if company_id and subsector_id:
                index[company_id].add(subsector_id)
    return {key: frozenset(value) for key, value in index.items()}


def competition_scope_decision(source_id, target_id, sentence, subsector_index=None):
    """Require market-scope compatibility before accepting a competition claim.

    If a curated subsector map is supplied, both companies must share at least
    one mapped subsector. When no map is supplied (unit tests or standalone
    use), an explicit competition predicate remains eligible for review.
    """
    if subsector_index is None:
        return True, "no_subsector_registry_supplied; explicit predicate retained for review"
    source_segments = set(subsector_index.get(source_id, ()))
    target_segments = set(subsector_index.get(target_id, ()))
    shared = sorted(source_segments & target_segments)
    if shared:
        return True, "shared_subsector:" + ",".join(shared)
    return False, (
        "suppressed_competition_without_shared_market_scope:"
        f"{source_id}={','.join(sorted(source_segments)) or 'unmapped'};"
        f"{target_id}={','.join(sorted(target_segments)) or 'unmapped'}"
    )


def discover_co_mention_leads(entities, articles, min_distinct_articles=2,
                              min_distinct_domains=2, max_pairs=500,
                              pattern_compiler=None, mention_detector=None,
                              domain_resolver=None):
    """Find repeated company co-mentions for research triage, never graph edges.

    Pair co-mentions are deduplicated within each article. They are emitted
    separately from relationship candidates and carry no relationship type.
    """
    if pattern_compiler is None or mention_detector is None or domain_resolver is None:
        try:
            from .discover_relationships import compile_entity_patterns, detect_mentions, source_domain
        except ImportError:
            from discover_relationships import compile_entity_patterns, detect_mentions, source_domain
        pattern_compiler = pattern_compiler or compile_entity_patterns
        mention_detector = mention_detector or detect_mentions
        domain_resolver = domain_resolver or source_domain

    patterns = pattern_compiler(entities)
    lookup = {e.get("entity_id"): e.get("name", e.get("entity_id", ""))
              for e in entities if e.get("entity_type", "").casefold() == "company"}
    observed = defaultdict(dict)
    for article in articles or []:
        article_key = article.get("article_id") or article.get("url") or ""
        if not article_key:
            continue
        domain = domain_resolver(article.get("url", ""))
        text_regions = [
            article.get("title") or "",
            article.get("summary") or "",
            article.get("full_text") or article.get("article_text") or article.get("content") or "",
        ]
        seen_pairs = set()
        for text in text_regions:
            for sentence in re.split(r"(?<=[.!?])\s+", text):
                mentions = mention_detector(sentence, patterns)
                ids = sorted({m["entity_id"] for m in mentions})
                for left, right in combinations(ids, 2):
                    seen_pairs.add((left, right))
        for pair in seen_pairs:
            observed[pair].setdefault(article_key, {
                "domain": domain,
                "title": article.get("title", ""),
                "url": article.get("url", ""),
                "published": article.get("published", ""),
                "publisher": article.get("source_name", ""),
            })

    leads = []
    for (left, right), evidence in observed.items():
        domains = sorted({item["domain"] for item in evidence.values() if item["domain"]})
        if len(evidence) < min_distinct_articles or len(domains) < min_distinct_domains:
            continue
        items = sorted(evidence.values(), key=lambda x: x.get("published", ""), reverse=True)
        leads.append({
            "source_id": left,
            "target_id": right,
            "source_name": lookup.get(left, left),
            "target_name": lookup.get(right, right),
            "lead_type": "repeated_co_mention",
            "relationship_type": "",
            "relationship_scope": "investigative_lead_only",
            "distinct_article_count": len(evidence),
            "distinct_domain_count": len(domains),
            "domains": ";".join(domains),
            "latest_published": items[0].get("published", ""),
            "evidence_items": items[:10],
            "review_note": "Repeated co-mentions are a discovery lead, not evidence of a direct relationship.",
        })
    return sorted(
        leads,
        key=lambda row: (row["distinct_domain_count"], row["distinct_article_count"]),
        reverse=True,
    )[:max_pairs]


def binary_classification_metrics(y_true, y_pred):
    """Return confusion counts and precision/recall/F1 with zero-safe division."""
    tp = sum(bool(a) and bool(b) for a, b in zip(y_true, y_pred))
    fp = sum((not bool(a)) and bool(b) for a, b in zip(y_true, y_pred))
    fn = sum(bool(a) and (not bool(b)) for a, b in zip(y_true, y_pred))
    tn = sum((not bool(a)) and (not bool(b)) for a, b in zip(y_true, y_pred))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "true_positive": tp, "false_positive": fp,
        "false_negative": fn, "true_negative": tn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "support": len(y_true),
    }


def per_type_classification_metrics(y_true, y_pred):
    """Evaluate each relationship label one-vs-rest."""
    labels = sorted(set(y_true) | set(y_pred))
    rows = {}
    for label in labels:
        truth = [value == label for value in y_true]
        pred = [value == label for value in y_pred]
        rows[label] = binary_classification_metrics(truth, pred)
    return rows
