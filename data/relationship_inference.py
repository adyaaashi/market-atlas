"""Structured market-overlap discovery for company relationship leads.

Taxonomy overlap generates review candidates, never confirmed relationships.
Scores are prioritization heuristics, not probabilities.
"""
import hashlib
import json
from collections import defaultdict
from itertools import combinations


def _pair_key(first, second):
    return tuple(sorted((first, second)))


def discover_market_overlap_candidates(entities, subsectors, recorded_relationships=(), evidence_candidates=()):
    """Generate competition leads from shared, explicitly mapped market segments.

    A shared segment is evidence of potential overlap, not proof that two firms
    directly compete. Existing recorded or article-backed competition edges win.
    """
    companies = {
        row["entity_id"]: row
        for row in entities
        if row.get("entity_type", "").casefold() == "company" and row.get("entity_id")
    }
    segment_members = defaultdict(set)
    segment_metadata = {}
    for row in subsectors:
        segment = (row.get("subsector") or "").strip()
        if not segment:
            continue
        segment_metadata[segment] = row
        for entity_id in (row.get("company_ids") or "").split(";"):
            entity_id = entity_id.strip()
            if entity_id in companies:
                segment_members[segment].add(entity_id)

    existing_pairs = set()
    for row in recorded_relationships:
        if (row.get("relationship_type") or "").casefold() == "competition":
            existing_pairs.add(_pair_key(row.get("source_id", ""), row.get("target_id", "")))
    for row in evidence_candidates:
        if (row.get("relationship_type") or "").casefold() == "competition":
            existing_pairs.add(_pair_key(row.get("source_id", ""), row.get("target_id", "")))

    shared_by_pair = defaultdict(list)
    for segment, member_ids in segment_members.items():
        for first, second in combinations(sorted(member_ids), 2):
            shared_by_pair[(first, second)].append(segment)

    results = []
    for (first, second), shared_segments in sorted(shared_by_pair.items()):
        if (first, second) in existing_pairs:
            continue
        first_name = companies[first].get("name", first)
        second_name = companies[second].get("name", second)
        shared_segments = sorted(set(shared_segments))
        # This is deliberately a modest review score. More than one shared
        # taxonomy segment increases priority but never turns overlap into fact.
        score = min(78.0, 58.0 + 8.0 * (len(shared_segments) - 1))
        segment_text = "; ".join(shared_segments)
        primary_segment = shared_segments[0]
        candidate_id = "M" + hashlib.sha256(
            (first + "|" + second + "|competition|" + segment_text).encode("utf-8")
        ).hexdigest()[:14].upper()
        results.append({
            "candidate_id": candidate_id,
            "source_id": first,
            "target_id": second,
            "source_name": first_name,
            "target_name": second_name,
            "relationship_type": "competition",
            "confidence": f"{score:.1f}",
            "review_status": "Needs review - taxonomy overlap",
            "article_title": f"Potential market overlap: {primary_segment}",
            "article_url": "",
            "published": "",
            "source_name_publication": "Market Atlas company taxonomy",
            "matched_entities": first_name + "; " + second_name,
            "discovery_reason": (
                "The market-overlap algorithm found both companies classified in "
                f"the following mapped segment(s): {segment_text}. This is a lead "
                "for analyst review, not proof of direct competition."
            ),
            "claim_status": "inferred",
            "relationship_scope": "taxonomy_overlap",
            "direction": "undetermined",
            "evidence_excerpt": (
                f"Shared taxonomy segment(s): {segment_text}. "
                "No direct competitor claim is asserted by this algorithm."
            ),
            "evidence_count": "0",
            "independent_source_count": "0",
            "source_domain": "internal-taxonomy",
            "score_components": json.dumps({
                "algorithm": "shared_market_segment_overlap",
                "shared_segment_count": len(shared_segments),
                "shared_segments": shared_segments,
                "score_is_probability": False,
            }, sort_keys=True),
            "evidence_items": "[]",
        })
    return results
