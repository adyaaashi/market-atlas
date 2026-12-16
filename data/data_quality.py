"""Observable quality and coverage metrics for the Market Atlas data foundation."""
from collections import defaultdict
from datetime import datetime,timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

try:
    from .relationship_taxonomy import audit_relationship_types
except ImportError:
    from relationship_taxonomy import audit_relationship_types

def _date(value):
    if not value: return None
    try: dt=datetime.fromisoformat(str(value).replace("Z","+00:00"))
    except (TypeError,ValueError):
        try: dt=parsedate_to_datetime(str(value))
        except (TypeError,ValueError,OverflowError): return None
    if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)
def _split(value,separator="|"):
    return [x.strip() for x in (value or "").split(separator) if x.strip()]
def build_data_quality_report(documents,entities,source_states=None,collection_runs=None,financial_facts=None,now=None,relationships=None,relationship_candidates=None):
    now=now or datetime.now(timezone.utc)
    companies={e["entity_id"]:e for e in entities if e.get("entity_type")=="Company"}
    status_counts=defaultdict(int)
    freshness={"0-7 days":0,"8-30 days":0,"31-90 days":0,"90+ days":0,"date unavailable":0}
    sources=defaultdict(lambda:{"source_id":"","source_name":"","documents":0,"accepted":0,
        "needs_review":0,"domains":set(),"latest_publication":""})
    company_stats={entity_id:{"entity_id":entity_id,"company":e.get("name",""),
        "documents":0,"source_domains":set(),"latest_publication":""}
        for entity_id,e in companies.items()}
    for doc in documents or []:
        status=(doc.get("filter_status") or "unknown").casefold()
        status_counts[status]+=1
        source_id=doc.get("source_id",""); item=sources[source_id]
        item["source_id"]=source_id; item["source_name"]=doc.get("source_name","")
        item["documents"]+=1
        if status=="accepted": item["accepted"]+=1
        elif status=="needs_review": item["needs_review"]+=1
        domain=doc.get("domain","")
        if not domain:
            try: domain=urlsplit(doc.get("url","")).hostname or ""
            except ValueError: domain=""
        if domain: item["domains"].add(domain.lower().removeprefix("www."))
        published=_date(doc.get("published"))
        if published:
            age=max(0,(now-published).days)
            bucket="0-7 days" if age<=7 else "8-30 days" if age<=30 else "31-90 days" if age<=90 else "90+ days"
            freshness[bucket]+=1
            pub=published.date().isoformat()
            if pub>item["latest_publication"]: item["latest_publication"]=pub
        else: freshness["date unavailable"]+=1
        for entity_id in _split(doc.get("entity_ids","")):
            if entity_id not in company_stats: continue
            company=company_stats[entity_id]
            company["documents"]+=1
            if domain: company["source_domains"].add(domain.lower().removeprefix("www."))
            if published:
                pub=published.date().isoformat()
                if pub>company["latest_publication"]: company["latest_publication"]=pub
    runs=collection_runs or []
    run_success=sum(1 for r in runs if (r.get("status","").casefold()=="success"))
    run_failed=sum(1 for r in runs if (r.get("status","").casefold()=="failed"))
    relationship_type_audit=audit_relationship_types(relationships or [])
    candidate_type_audit=audit_relationship_types(relationship_candidates or [])
    facts=financial_facts or []
    eligible_facts=[f for f in facts
        if str(f.get("selected_for_analysis","")).casefold() in {"true","1","yes"}
        and str(f.get("analysis_eligible","")).casefold() in {"true","1","yes"}]
    financial_entities={f.get("entity_id") for f in eligible_facts if f.get("entity_id")}
    metric_counts=defaultdict(int)
    for fact in eligible_facts: metric_counts[fact.get("metric","unknown")]+=1
    company_rows=[]
    for item in company_stats.values():
        item["independent_source_domains"]=len(item["source_domains"])
        item["source_domains"]=sorted(item["source_domains"])
        company_rows.append(item)
    company_rows.sort(key=lambda x:(x["documents"],x["company"]))
    source_rows=[]
    for item in sources.values():
        item["distinct_domains"]=len(item["domains"])
        item["domains"]=sorted(item["domains"])
        source_rows.append(item)
    source_rows.sort(key=lambda x:(x["documents"],x["source_name"]),reverse=True)
    return {"document_count":len(documents or []),"status_counts":dict(status_counts),
        "freshness":freshness,"source_coverage":source_rows,"company_coverage":company_rows,
        "companies_without_documents":[x["company"] for x in company_rows if x["documents"]==0],
        "companies_with_financials":len(financial_entities & set(companies)),
        "financial_company_coverage":len(financial_entities & set(companies))/max(1,len(companies))*100,
        "financial_metric_counts":dict(metric_counts),
        "collection_runs":{"total":len(runs),"success":run_success,"failed":run_failed,
            "failure_rate":run_failed/max(1,run_success+run_failed)*100},
        "source_states":source_states or [],
        "relationship_type_audit":relationship_type_audit,
        "candidate_type_audit":candidate_type_audit}
