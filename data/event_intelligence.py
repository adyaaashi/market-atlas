"""Deduplicated event records and cautious company/sector exposure mapping."""
import csv,hashlib,json,re
from collections import defaultdict
from datetime import datetime,timezone
from pathlib import Path
BASE_DIR=Path(__file__).resolve().parent.parent
DATA_DIR=BASE_DIR/"data"
EVENT_FIELDS=["event_id","event_type","title","first_published","last_published","company_ids","company_names","sector_names","event_status","impact_direction","impact_summary","evidence_count","evidence_items","sector_match_terms"]
def _read(path):
    if not path.exists(): return []
    with path.open("r",encoding="utf-8-sig",newline="") as h: return list(csv.DictReader(h))
def _write(path,fields,rows):
    path.parent.mkdir(parents=True,exist_ok=True); tmp=path.with_suffix(path.suffix+".tmp")
    with tmp.open("w",encoding="utf-8",newline="") as h:
        w=csv.DictWriter(h,fieldnames=fields,extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    tmp.replace(path)
def _tokens(text):
    return {x for x in re.findall(r"[a-z0-9]{3,}",(text or "").casefold()) if x not in {"the","and","for","with","from","that","this","will"}}
def _similar(a,b):
    aa,bb=_tokens(a),_tokens(b)
    return len(aa&bb)/max(1,len(aa|bb))
def _date(value):
    try:
        dt=datetime.fromisoformat(str(value).replace("Z","+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except (TypeError,ValueError): return None
def _infer_event_type(doc):
    explicit=doc.get("event_type") or doc.get("signal_type")
    if explicit: return explicit
    text=(doc.get("title","")+" "+doc.get("summary","")).casefold()
    patterns=[
        ("acquisition_or_merger",r"\b(acquir(?:e|es|ed|ing)|acquisition|merger|merges with|buyout)\b"),
        ("partnership_or_collaboration",r"\b(partner(?:ship|s|ed)?|collaborat(?:e|es|ed|ion)|joint venture|alliance)\b"),
        ("investment_or_funding",r"\b(invest(?:s|ed|ment|ing)|fund(?:s|ed|ing)|financing|capital expenditure)\b"),
        ("regulation_or_legal",r"\b(regulat(?:ion|ory)|antitrust|export control|sanction|lawsuit|investigation|fine|settlement)\b"),
        ("risk_or_disruption",r"\b(shortage|disruption|recall|delay|shutdown|cyberattack|breach|warning)\b"),
        ("capacity_or_expansion",r"\b(expan(?:d|ds|ded|sion)|build(?:s|ing)?|production capacity|data cent(?:er|re))\b"),
        ("product_or_technology_launch",r"\b(launch(?:es|ed)?|unveil(?:s|ed)?|introduc(?:es|ed)|releases?|debut(?:s|ed)?)\b"),
        ("earnings_or_financial_update",r"\b(quarterly results|earnings|revenue|net income|guidance|fiscal year)\b"),
        ("supply_chain_or_customer",r"\b(supplier|supply chain|customer|orders?|contract|selected as|deployment)\b")]
    for label,pattern in patterns:
        if re.search(pattern,text): return label
    return "company_or_industry_development"
def _event_direction(kind,text):
    text=(text or "").casefold()
    if kind in {"risk_or_disruption","regulation_or_legal"} or any(x in text for x in ("shortage","ban","restriction","investigation","breach","delay","recall")):
        return "risk_or_constraint"
    if kind in {"product_or_technology_launch","capacity_or_expansion","investment_or_funding","partnership_or_collaboration"}:
        return "potential_opportunity_or_capacity"
    return "mixed_or_unclassified"
def _keyword_pattern(keyword):
    """Match a curated taxonomy phrase with conservative word boundaries."""
    words=re.findall(r"[a-z0-9]+",(keyword or "").casefold())
    if not words: return None
    escaped=[re.escape(word) for word in words]
    if len(escaped)==1:
        body=escaped[0]+r"s?"
    else:
        body=r"\s+".join(escaped[:-1]+[escaped[-1]+r"s?"])
    return re.compile(r"(?<![a-z0-9])"+body+r"(?![a-z0-9])",re.I)


def _market_context_events(documents,subsectors):
    """Map unassigned macro documents to candidate sectors using curated taxonomy terms."""
    results=[]
    seen_urls=set()
    for doc in documents or []:
        if (doc.get("coverage_scope") or "").casefold()!="market_context":
            continue
        if doc.get("filter_status") not in {"accepted","needs_review"}:
            continue
        if any((doc.get("entity_ids") or "").split("|")):
            continue
        url=doc.get("url","")
        if url and url in seen_urls:
            continue
        if url: seen_urls.add(url)
        corpus=" ".join((doc.get("title",""),doc.get("summary","")))
        matches=defaultdict(set)
        for row in subsectors or []:
            sector=row.get("sector","Unclassified")
            for keyword in (row.get("keywords","") or "").split(";"):
                keyword=keyword.strip()
                pattern=_keyword_pattern(keyword)
                if pattern and pattern.search(corpus):
                    matches[sector].add(keyword)
        if not matches:
            continue
        sectors=sorted(matches)
        terms={sector:sorted(matches[sector]) for sector in sectors}
        kind=_infer_event_type(doc)
        direction=_event_direction(kind,corpus)
        published=doc.get("published","")
        evidence=[{
            "title":doc.get("title",""),"url":url,
            "source":doc.get("source_name",""),"published":published,
            "excerpt":(doc.get("summary","") or doc.get("title",""))[:700],
            "source_id":doc.get("source_id",""),
            "sector_match_terms":terms,
        }]
        identity="|".join([url or doc.get("title",""),published,"|".join(sectors)])
        event_id="MC"+hashlib.sha256(identity.encode()).hexdigest()[:14].upper()
        term_summary="; ".join(sector+": "+", ".join(values) for sector,values in terms.items())
        results.append({
            "event_id":event_id,"event_type":kind,"title":doc.get("title",""),
            "first_published":published,"last_published":published,
            "company_ids":"","company_names":"","sector_names":"|".join(sectors),
            "event_status":"context_only_review","impact_direction":direction,
            "impact_summary":(
                "Sector relevance is a review lead based on explicit taxonomy keyword matches: "
                + term_summary
                + ". This source does not identify a tracked company, and no direct company exposure or impact is established."
            ),
            "evidence_count":"1","evidence_items":json.dumps(evidence,ensure_ascii=False),
            "sector_match_terms":json.dumps(terms,ensure_ascii=False,sort_keys=True),
        })
    return results


def build_events(documents,entities,subsectors,relationships=None,output_path=None):
    """Cluster similar reports; only documented edges may support exposure pathways."""
    relationships=[r for r in (relationships or []) if (r.get("evidence_status","") or "").casefold() in {"documented","verified"}]
    company_lookup={e["entity_id"]:e for e in entities if e.get("entity_type")=="Company"}
    memberships=defaultdict(set)
    for row in subsectors:
        for entity_id in (row.get("company_ids","") or "").split(";"):
            if entity_id.strip(): memberships[entity_id.strip()].add(row.get("sector","Unclassified"))
    groups=[]
    for doc in sorted(documents,key=lambda d:d.get("published",""),reverse=True):
        if doc.get("filter_status") not in {"accepted","needs_review"}: continue
        ids=[x for x in (doc.get("entity_ids","") or "").split("|") if x in company_lookup]
        if not ids: continue
        title=doc.get("title",""); kind=_infer_event_type(doc); published=doc.get("published","")
        match=None
        for group in groups:
            da,db=_date(published),_date(group["last_published"])
            within=not(da and db) or abs((da-db).days)<=21
            if kind==group["event_type"] and set(ids)&set(group["company_ids"]) and within and _similar(title,group["title"])>=0.42:
                match=group; break
        evidence={"title":title,"url":doc.get("url",""),"source":doc.get("source_name",""),"published":published,
                  "excerpt":(doc.get("summary","") or title)[:700],"source_id":doc.get("source_id","")}
        if match:
            if evidence["url"] and all(x["url"]!=evidence["url"] for x in match["evidence"]): match["evidence"].append(evidence)
            match["company_ids"]=sorted(set(match["company_ids"])|set(ids))
            if published and (not match["first_published"] or published<match["first_published"]): match["first_published"]=published
            if published>match["last_published"]: match["last_published"]=published
        else:
            groups.append({"event_type":kind,"title":title,"first_published":published,"last_published":published,
                           "company_ids":sorted(set(ids)),"evidence":[evidence]})
    results=[]
    for group in groups:
        ids=group["company_ids"]; names=[company_lookup[x]["name"] for x in ids]
        sectors=sorted({sector for entity_id in ids for sector in memberships[entity_id]})
        combined=" ".join(x["excerpt"] for x in group["evidence"])
        direction=_event_direction(group["event_type"],combined)
        linked=[]; involved=set(ids)
        for rel in relationships:
            a,b=rel.get("source_id",""),rel.get("target_id","")
            if (a in involved)!=(b in involved):
                other=b if a in involved else a
                other_name=company_lookup.get(other,{}).get("name",other)
                linked.append(f"{other_name} via {rel.get('relationship_type','relationship')}")
        if linked:
            pathway="Potential exposure pathways to "+"; ".join(sorted(set(linked)))+". These are network links, not proof of event impact."
        elif len(sectors)>1:
            pathway="Companies span multiple mapped sectors; cross-sector transmission is a hypothesis requiring evidence."
        else:
            pathway="No explicit downstream company pathway is established in the current relationship data."
        identity="|".join([group["event_type"],*ids," ".join(sorted(_tokens(group["title"])))])
        event_id="EV"+hashlib.sha256(identity.encode()).hexdigest()[:14].upper()
        results.append({"event_id":event_id,"event_type":group["event_type"],"title":group["title"],
            "first_published":group["first_published"],"last_published":group["last_published"],
            "company_ids":"|".join(ids),"company_names":"|".join(names),"sector_names":"|".join(sectors),
            "event_status":"observed_in_sources","impact_direction":direction,"impact_summary":pathway,
            "evidence_count":str(len(group["evidence"])),"evidence_items":json.dumps(group["evidence"],ensure_ascii=False),"sector_match_terms":""})
    results.extend(_market_context_events(documents,subsectors))
    results.sort(key=lambda x:x["last_published"],reverse=True)
    if output_path: _write(Path(output_path),EVENT_FIELDS,results)
    return results
