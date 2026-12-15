"""Data aggregation contracts for the Sector View and Company View."""
from collections import defaultdict

def build_sector_view(entities, subsectors, relationships, events, financial_facts=None):
    companies = {e["entity_id"]: e for e in entities if e.get("entity_type") == "Company"}
    sectors = {}
    for row in subsectors:
        sector = row.get("sector", "Unclassified")
        item = sectors.setdefault(sector, {"sector": sector, "subsectors": {}, "company_ids": set(),
                                            "relationship_counts": defaultdict(int), "events": [],
                                            "fact_count": 0})
        sub = row.get("subsector", "Unclassified")
        item["subsectors"].setdefault(sub, {"name": sub, "company_ids": set(), "description": row.get("description", "")})
        ids = [x.strip() for x in (row.get("company_ids", "") or "").split(";") if x.strip() in companies]
        item["company_ids"].update(ids)
        item["subsectors"][sub]["company_ids"].update(ids)
    for rel in relationships:
        for item in sectors.values():
            ids = item["company_ids"]
            if rel.get("source_id") in ids or rel.get("target_id") in ids:
                item["relationship_counts"][rel.get("relationship_type", "unknown")] += 1
    for event in events:
        event_sectors = set((event.get("sector_names", "") or "").split("|"))
        for sector in event_sectors:
            if sector in sectors:
                sectors[sector]["events"].append(event)
    facts = financial_facts or []
    for item in sectors.values():
        ids = item["company_ids"]
        item["companies"] = [companies[x] for x in sorted(ids)]
        item["company_count"] = len(ids)
        item["relationship_counts"] = dict(item["relationship_counts"])
        item["subsectors"] = [
            {**sub, "company_ids": sorted(sub["company_ids"]),
             "company_names": [companies[x]["name"] for x in sorted(sub["company_ids"])]}
            for sub in item["subsectors"].values()
        ]
        item["events"] = sorted(item["events"], key=lambda e: e.get("last_published", ""), reverse=True)
        item["fact_count"] = sum(1 for f in facts if f.get("entity_id") in ids)
        item["company_ids"] = sorted(ids)
    return sorted(sectors.values(), key=lambda x: (x["company_count"], x["sector"]), reverse=True)

def build_company_view(entity_id, entities, subsectors, relationships, candidates,
                       events, financial_facts, documents):
    entity = next((e for e in entities if e.get("entity_id") == entity_id), None)
    if not entity:
        return None
    company_ids = {entity_id}
    memberships = [{"sector": r.get("sector", ""), "subsector": r.get("subsector", ""),
                    "description": r.get("description", "")}
                   for r in subsectors if entity_id in (r.get("company_ids", "") or "").split(";")]
    links = []
    for rel in relationships:
        if rel.get("source_id") == entity_id or rel.get("target_id") == entity_id:
            links.append(rel)
    candidate_rows = [r for r in candidates if r.get("source_id") == entity_id or r.get("target_id") == entity_id]
    event_rows = [e for e in events if entity_id in (e.get("company_ids", "") or "").split("|")]
    facts = [f for f in (financial_facts or []) if f.get("entity_id") == entity_id]
    docs = [d for d in documents if entity_id in (d.get("entity_ids", "") or "").split("|")]
    return {
        "entity": entity, "memberships": memberships, "relationships": links,
        "candidates": candidate_rows, "events": event_rows,
        "financial_facts": sorted(facts, key=lambda x: (x.get("normalized_period_end", x.get("period_end", "")), x.get("metric", "")), reverse=True),
        "documents": sorted(docs, key=lambda x: x.get("published", ""), reverse=True),
    }
