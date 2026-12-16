"""Neutral market-adjacency leads from shared taxonomy, not typed relationships.

Taxonomy overlap is useful for discovery prioritization but cannot establish
competition, partnership, supply, or any other direct relationship.
"""
import hashlib
import json
from collections import defaultdict
from itertools import combinations

def _pair_key(first, second):
    return tuple(sorted((first, second)))

def discover_market_overlap_candidates(entities, subsectors, recorded_relationships=(), evidence_candidates=()):
    companies = {
        row["entity_id"]: row for row in entities
        if row.get("entity_type", "").casefold() == "company" and row.get("entity_id")
    }
    segment_members = defaultdict(set)
    for row in subsectors:
        segment = (row.get("subsector") or "").strip()
        if not segment:
            continue
        for entity_id in (row.get("company_ids") or "").split(";"):
            entity_id = entity_id.strip()
            if entity_id in companies:
                segment_members[segment].add(entity_id)
    existing_pairs = set()
    for row in list(recorded_relationships) + list(evidence_candidates):
        # A market adjacency lead is unnecessary if any direct relationship is
        # already known for this pair; adjacency is not another graph edge.
        if row.get("source_id") and row.get("target_id"):
            existing_pairs.add(_pair_key(row["source_id"], row["target_id"]))
    shared_by_pair = defaultdict(list)
    for segment, member_ids in segment_members.items():
        for first, second in combinations(sorted(member_ids), 2):
            shared_by_pair[(first, second)].append(segment)
    results = []
    for (first, second), segments in sorted(shared_by_pair.items()):
        if (first, second) in existing_pairs:
            continue
        segments = sorted(set(segments))
        first_name, second_name = companies[first].get("name", first), companies[second].get("name", second)
        score = min(65.0, 42.0 + 5.0 * (len(segments)-1))
        segment_text = "; ".join(segments)
        candidate_id = "O" + hashlib.sha256((first+"|"+second+"|market_overlap|"+segment_text).encode()).hexdigest()[:14].upper()
        results.append({
            "candidate_id": candidate_id, "source_id": first, "target_id": second,
            "source_name": first_name, "target_name": second_name,
            "relationship_type": "market_overlap", "confidence": f"{score:.1f}",
            "review_status": "Investigate - market adjacency only",
            "article_title": f"Market adjacency: {segments[0]}", "article_url": "",
            "published": "", "source_name_publication": "Market Atlas company taxonomy",
            "matched_entities": first_name+"; "+second_name,
            "discovery_reason": ("Both companies are mapped to the following market segment(s): "+segment_text+
                ". This is contextual adjacency only. It does not assert competition or any direct relationship."),
            "claim_status": "inferred", "relationship_scope": "taxonomy_adjacency",
            "direction": "undetermined",
            "evidence_excerpt": "Shared taxonomy: "+segment_text+". No direct relationship claim is made.",
            "evidence_count": "0", "independent_source_count": "0",
            "source_domain": "internal-taxonomy",
            "score_components": json.dumps({"algorithm":"market_adjacency","shared_segment_count":len(segments),
                "shared_segments":segments,"score_is_probability":False},sort_keys=True),
            "evidence_items": "[]",
        })
    return results
