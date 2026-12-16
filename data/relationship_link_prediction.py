"""Evidence-constrained graph link prediction for investigative triage.

The predictor ranks pairs for analysts to investigate. It never creates a
relationship edge and uses only documented/verified graph edges as topology.
"""
from collections import defaultdict
from itertools import combinations
import math


def _saturate(value, scale=1.0):
    value = max(0.0, float(value))
    return value / (value + scale) if value else 0.0


def _is_confirmed(record):
    status = str(record.get("evidence_status") or record.get("review_status") or "").casefold()
    return status in {"documented", "verified", "approved", "confirmed"}


def _build_graph(relationships):
    neighbors = defaultdict(set)
    confirmed_pairs = set()
    for row in relationships or []:
        if not _is_confirmed(row):
            continue
        left, right = row.get("source_id", ""), row.get("target_id", "")
        if not left or not right or left == right:
            continue
        neighbors[left].add(right)
        neighbors[right].add(left)
        confirmed_pairs.add(tuple(sorted((left, right))))
    return neighbors, confirmed_pairs


def _topology_features(left, right, neighbors):
    left_neighbors = neighbors.get(left, set())
    right_neighbors = neighbors.get(right, set())
    common = left_neighbors & right_neighbors
    union = left_neighbors | right_neighbors
    jaccard = len(common) / len(union) if union else 0.0
    adamic_adar = sum(
        1.0 / math.log(len(neighbors[node]))
        for node in common if len(neighbors[node]) > 1
    )
    resource_allocation = sum(
        1.0 / len(neighbors[node])
        for node in common if neighbors[node]
    )
    preferential_attachment = len(left_neighbors) * len(right_neighbors)
    return {
        "common_neighbors": len(common),
        "jaccard": round(jaccard, 6),
        "adamic_adar": round(adamic_adar, 6),
        "resource_allocation": round(resource_allocation, 6),
        "preferential_attachment": preferential_attachment,
    }


def rank_investigative_links(entities, relationships, co_mention_leads, subsectors=None,
                             minimum_score=0.0, limit=500):
    """Rank unconnected pairs using topology and repeated co-mention support.

    Candidate pairs come from common-neighbor topology or the independent
    co-mention queue. No candidate is assigned a relationship type.
    """
    company_ids = {
        row.get("entity_id"): row.get("name", row.get("entity_id", ""))
        for row in entities or []
        if row.get("entity_type", "").casefold() == "company" and row.get("entity_id")
    }
    company_relationships = [
        row for row in (relationships or [])
        if row.get("source_id") in company_ids and row.get("target_id") in company_ids
    ]
    neighbors, confirmed_pairs = _build_graph(company_relationships)
    co_mentions = {}
    for lead in co_mention_leads or []:
        pair = tuple(sorted((lead.get("source_id", ""), lead.get("target_id", ""))))
        if not pair[0] or not pair[1] or pair[0] == pair[1]:
            continue
        co_mentions[pair] = lead

    subsector_membership = defaultdict(set)
    subsector_names = {}
    for row in subsectors or []:
        subsector_id = (row.get("subsector_id") or "").strip()
        subsector_name = (row.get("subsector") or subsector_id).strip()
        if not subsector_id:
            continue
        subsector_names[subsector_id] = subsector_name
        for company_id in (row.get("company_ids") or "").replace(",", ";").split(";"):
            if company_id.strip():
                subsector_membership[company_id.strip()].add(subsector_id)

    candidate_pairs = set(co_mentions)
    ids = sorted(company_ids)
    for left, right in combinations(ids, 2):
        pair = tuple(sorted((left, right)))
        if pair in confirmed_pairs:
            continue
        if (neighbors.get(left, set()) & neighbors.get(right, set())
                or subsector_membership.get(left, set()) & subsector_membership.get(right, set())):
            candidate_pairs.add(pair)

    rows = []
    for left, right in candidate_pairs:
        pair = tuple(sorted((left, right)))
        if pair in confirmed_pairs or left not in company_ids or right not in company_ids:
            continue
        features = _topology_features(left, right, neighbors)
        shared_subsectors = sorted(
            subsector_membership.get(left, set()) & subsector_membership.get(right, set())
        )
        shared_subsector_names = [subsector_names.get(value, value) for value in shared_subsectors]
        lead = co_mentions.get(pair, {})
        article_count = int(lead.get("distinct_article_count") or 0)
        domain_count = int(lead.get("distinct_domain_count") or 0)
        co_mention_support = (
            0.5 * _saturate(article_count, 4.0)
            + 0.5 * _saturate(domain_count, 2.0)
        )
        aa_score = _saturate(features["adamic_adar"], 1.0)
        ra_score = _saturate(features["resource_allocation"], 1.0)
        pa_score = _saturate(features["preferential_attachment"], 10.0)
        taxonomy_support = min(1.0, len(shared_subsectors) / 2.0)
        score = (
            0.20 * features["jaccard"]
            + 0.20 * aa_score
            + 0.10 * ra_score
            + 0.10 * pa_score
            + 0.20 * co_mention_support
            + 0.20 * taxonomy_support
        )
        if score < minimum_score:
            continue
        reasons = []
        if features["common_neighbors"]:
            reasons.append(f'{features["common_neighbors"]} shared verified neighbor(s)')
        if article_count:
            reasons.append(f"{article_count} co-mentioned article(s)")
        if domain_count:
            reasons.append(f"{domain_count} distinct publisher domain(s)")
        if shared_subsector_names:
            reasons.append("shared subsector(s): " + ", ".join(shared_subsector_names))
        rows.append({
            "source_id": pair[0],
            "target_id": pair[1],
            "source_name": company_ids[pair[0]],
            "target_name": company_ids[pair[1]],
            "investigative_score": round(score * 100, 2),
            "relationship_type": "",
            "relationship_scope": "investigative_lead_only",
            "common_neighbors": features["common_neighbors"],
            "shared_subsectors": ";".join(shared_subsector_names),
            "taxonomy_support": round(taxonomy_support, 6),
            "jaccard": features["jaccard"],
            "adamic_adar": features["adamic_adar"],
            "resource_allocation": features["resource_allocation"],
            "preferential_attachment": features["preferential_attachment"],
            "co_mention_articles": article_count,
            "co_mention_domains": domain_count,
            "reason": "; ".join(reasons) or "shared graph-neighborhood structure",
            "method": "Jaccard + Adamic-Adar + Resource Allocation + Preferential Attachment + co-mention + subsector overlap",
        })
    return sorted(
        rows,
        key=lambda row: (row["investigative_score"], row["common_neighbors"]),
        reverse=True,
    )[:limit]
