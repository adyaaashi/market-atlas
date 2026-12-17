"""Evidence-only company-to-technology bipartite network analysis."""
from collections import defaultdict


def analyze_company_technology_bipartite(entities, relationships):
    lookup = {row.get("entity_id"): row for row in entities or []}
    companies = {key for key, row in lookup.items() if row.get("entity_type", "").casefold() == "company"}
    technologies = {key for key, row in lookup.items() if row.get("entity_type", "").casefold() in {"technology", "product"}}
    adjacency = defaultdict(set)
    edges = []
    for row in relationships or []:
        status = str(row.get("evidence_status") or row.get("review_status") or "").casefold()
        if status not in {"documented", "verified", "accepted", "confirmed"}:
            continue
        left, right = row.get("source_id", ""), row.get("target_id", "")
        if left in companies and right in technologies:
            company, technology = left, right
        elif right in companies and left in technologies:
            company, technology = right, left
        else:
            continue
        adjacency[company].add(technology)
        edges.append({"company_id": company, "technology_id": technology,
                      "relationship_type": row.get("relationship_type", ""),
                      "relationship_id": row.get("relationship_id", "")})
    tech_to_companies = defaultdict(set)
    for company, techs in adjacency.items():
        for tech in techs:
            tech_to_companies[tech].add(company)
    shared = []
    company_ids = sorted(companies)
    for index, left in enumerate(company_ids):
        for right in company_ids[index + 1:]:
            overlap = sorted(adjacency.get(left, set()) & adjacency.get(right, set()))
            if overlap:
                shared.append({"company_a": left, "company_b": right,
                               "shared_technology_ids": overlap,
                               "shared_technology_count": len(overlap),
                               "lead_type": "shared_technology_structure_only"})
    return {
        "edges": edges,
        "company_degrees": {key: len(adjacency.get(key, ())) for key in sorted(companies)},
        "technology_degrees": {key: len(tech_to_companies.get(key, ())) for key in sorted(technologies)},
        "shared_technology_leads": sorted(shared, key=lambda row: (-row["shared_technology_count"], row["company_a"], row["company_b"])),
        "verified_bipartite_edge_count": len(edges),
    }
