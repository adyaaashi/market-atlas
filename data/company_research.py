"""Company-centered acquisition and relationship extraction.

The focal company is searched independently. Organization discovery is performed
before registry resolution so unregistered counterparties are retained for review.
"""
import csv, hashlib, json, re, time
from datetime import datetime, timezone
from pathlib import Path
import requests

try:
    from .article_text import enrich_articles_with_full_text
    from .relationship_algorithms import extract_relationships, score_relationship
    from .entity_registry import aliases_for_entity, resolve_entity_name
    from .relationship_source_acquisition import build_relationship_query_plan
    from .relationship_ontology import direction_schema
except ImportError:
    from article_text import enrich_articles_with_full_text
    from relationship_algorithms import extract_relationships, score_relationship
    from entity_registry import aliases_for_entity, resolve_entity_name
    from relationship_source_acquisition import build_relationship_query_plan
    from relationship_ontology import direction_schema

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DOCUMENTS_FILE = DATA / "company_research_documents.csv"
CANDIDATES_FILE = DATA / "company_research_candidates.csv"
UNRESOLVED_FILE = DATA / "unresolved_organizations.csv"
SEARCH_LOG_FILE = DATA / "company_research_searches.csv"
GDELT_ENDPOINT = "https://api.gdeltproject.org/api/v2/doc/doc"
DOCUMENT_FIELDS = ["document_id","focal_entity_id","focal_company","source_name","source_type","trust_tier","title","published","url","domain","language","summary","full_text","collected_at","collection_method","research_category"]
CANDIDATE_FIELDS = ["candidate_id","source_id","target_id","source_name","target_name","relationship_type","confidence","review_status","article_title","article_url","published","source_name_publication","matched_entities","discovery_reason","claim_status","relationship_scope","direction","evidence_excerpt","evidence_count","independent_source_count","source_domain","score_components","evidence_items","relationship_context","extraction_method","extraction_confidence","evidence_quality","corroboration_count","current_validity","valid_from","valid_to","first_observed","last_confirmed","source_ids","direction_semantics"]
UNRESOLVED_FIELDS = ["organization_id","focal_entity_id","focal_company","organization_name","first_seen_in","source_url","published","context","resolution_status","matched_entity_id"]
ORG_SUFFIX = re.compile(r"\b(?:Inc\.?|Incorporated|Corp\.?|Corporation|Ltd\.?|Limited|LLC|PLC|GmbH|Holdings|Technologies|Technology|Systems|Semiconductor|Networks|Telecom|University|Institute|Bank|Group|Labs|Laboratories|Foundation)\b", re.I)
CAPITALIZED = re.compile(r"(?<![\w])(?:[A-Z][A-Za-z0-9&'.-]*(?:\s+(?:of|the|&|[A-Z][A-Za-z0-9&'.-]*)){0,4})")
RELATION_CONTEXT = re.compile(r"\b(acquir\w*|merg\w*|partner\w*|alliance|invest\w*|fund\w*|supplier|suppl\w*|manufactur\w*|fabricat\w*|customer|deploy\w*|adopt\w*|host\w*|cloud|compute|integrat\w*|licen[cs]\w*|research collaboration|joint research|co-develop\w*|compet\w*|rival\w*)\b", re.I)
STOP = {"The","This","That","These","Those","It","Its","They","Their","We","Our","The Company","The Group","The Issuer","According","However","Meanwhile","Today","Yesterday","Reuters","Bloomberg","The Verge","TechCrunch","United States","Europe","Asia","GPU","CPU","AI","ML","API","LLM","LLMs","SaaS","PaaS","IaaS","IPO","CEO","CFO","CTO","SEC","NYSE","NASDAQ","USD","Cloud Computing","Artificial Intelligence","Data Center","Data Centers"}

def _read(path):
    if not path.exists(): return []
    with path.open(encoding="utf-8-sig", newline="") as handle: return list(csv.DictReader(handle))

def _write(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp=path.with_suffix(path.suffix+".tmp")
    with tmp.open("w",encoding="utf-8",newline="") as handle:
        writer=csv.DictWriter(handle,fieldnames=fields,extrasaction="ignore")
        writer.writeheader(); writer.writerows(rows)
    tmp.replace(path)

def _id(*parts):
    return hashlib.sha256("|".join(str(p or "") for p in parts).encode()).hexdigest()[:20]

def _aliases(entity):
    return aliases_for_entity(entity)

def build_company_query(entity):
    canonical=str(entity.get("name","")).strip()
    aliases=[canonical]+[alias for alias in _aliases(entity) if alias.casefold()!=canonical.casefold()]
    if not aliases: raise ValueError("Selected company has no searchable name or aliases.")
    phrases=[]
    for alias in aliases:
        clean=re.sub(r'["\\\\]'," ",alias).strip()
        if clean and clean.casefold() not in {p.casefold() for p in phrases}: phrases.append(clean)
    return "("+" OR ".join(f'"{p}"' for p in phrases[:8])+") sourcelang:english"

def search_company_documents(entity,max_records=100,session=None,timeout=45,query_override=None,research_category="general"):
    """Issue one focused query for the selected company; never batch unrelated companies."""
    session=session or requests.Session()
    params={"query":query_override or build_company_query(entity),"mode":"ArtList","format":"json","maxrecords":max(1,min(int(max_records),250)),"sort":"DateDesc","timespan":"1y"}
    response=None
    for attempt in range(4):
        response=session.get(GDELT_ENDPOINT,params=params,headers={"User-Agent":"MarketAtlas/0.4 (company research)"},timeout=timeout)
        if response.status_code in {429,500,502,503,504} and attempt<3:
            retry_after=response.headers.get("Retry-After","")
            try: delay=max(float(retry_after),2**attempt)
            except (TypeError,ValueError): delay=2**attempt
            time.sleep(min(delay,20))
            continue
        response.raise_for_status()
        break
    payload=response.json()
    if "articles" not in payload and payload.get("error"):
        raise RuntimeError(f"GDELT company search failed: {payload['error']}")
    rows=[]
    for item in payload.get("articles",[]):
        url=(item.get("url") or "").strip()
        title=re.sub(r"\s+"," ",item.get("title") or "").strip()
        if not title or not url.startswith(("https://","http://")): continue
        rows.append({"document_id":_id(entity.get("entity_id"),url),"focal_entity_id":entity.get("entity_id",""),"focal_company":entity.get("name",""),"source_name":item.get("domain") or "GDELT indexed publication","source_type":"independent_discovery","trust_tier":"medium","title":title,"published":item.get("seendate",""),"url":url,"domain":item.get("domain",""),"language":item.get("language") or "English","summary":item.get("excerpt") or "","full_text":"","collected_at":datetime.now(timezone.utc).isoformat(),"collection_method":"gdelt_relationship_category" if research_category!="general" else "gdelt_company_specific","research_category":research_category})
    return rows


def search_relationship_documents(entity,max_records=100,session=None):
    """Search the focal company separately for each commercial relationship class."""
    plan_entity=dict(entity)
    plan_entity["aliases"]=";".join(_aliases(entity))
    plan=build_relationship_query_plan(plan_entity)
    per_query=max(5,min(40,int(max_records)//max(1,len(plan))))
    found={}
    log_rows=[]
    for item in plan:
        try:
            rows=search_company_documents(entity,max_records=per_query,session=session,
                query_override=item["query"],research_category=item["category"])
            status="completed" if rows else "completed_empty"
            for row in rows:
                found.setdefault(row.get("url",""),row)
            error=""
        except Exception as exc:
            rows=[]; status="failed"; error=str(exc)[:500]
        log_rows.append({"entity_id":entity.get("entity_id",""),"company":entity.get("name",""),
            "category":item["category"],"query":item["query"],"searched_at":datetime.now(timezone.utc).isoformat(),
            "search_status":status,"documents_found":len(rows),"error":error})
    old=_read(SEARCH_LOG_FILE)
    by_key={(row.get("entity_id"),row.get("category")):row for row in old}
    for row in log_rows:
        by_key[(row["entity_id"],row["category"])]=row
    _write(SEARCH_LOG_FILE,["entity_id","company","category","query","searched_at","search_status","documents_found","error"],list(by_key.values()))
    return list(found.values())


def extract_organization_mentions(sentence):
    """Identify organization-name spans without consulting the company registry."""
    possible=[]
    for suffix in ORG_SUFFIX.finditer(sentence):
        boundary=max(sentence.rfind(".",0,suffix.start()),sentence.rfind(";",0,suffix.start()),sentence.rfind(",",0,suffix.start()))+1
        prefix=sentence[boundary:suffix.end()]
        spans=list(CAPITALIZED.finditer(prefix))
        if spans:
            m=spans[-1]
            name=m.group(0).strip().rstrip(".,;:")
            possible.append((boundary+m.start(),boundary+m.start()+len(name),name))
    relation_positions=[m.start() for m in RELATION_CONTEXT.finditer(sentence)]
    for match in CAPITALIZED.finditer(sentence):
        name=match.group(0).strip().rstrip(".,;:")
        stop_names={value.casefold() for value in STOP}
        if len(name)<2 or name.casefold() in stop_names or name.upper().rstrip("S") in {"GPU","CPU","AI","ML","API","LLM","SAAS","PAAS","IAAS"} or len(name.split())>5:
            continue
        tokens=name.split()
        distinctive=bool(re.search(r"[a-z][A-Z]",name) or re.search(r"\b[A-Z]{2,}\b",name))
        proper_phrase=len(tokens)>=2 and all(token[0].isupper() for token in tokens if token not in {"of","the"})
        near_predicate=any(abs(match.start()-position)<=65 for position in relation_positions)
        listed_with_entity=bool(re.search(r"(?:\band|,)\s*$",sentence[:match.start()],re.I))
        if distinctive or proper_phrase or near_predicate or listed_with_entity:
            possible.append((match.start(),match.start()+len(name),name))
    mentions=[]; occupied=[]
    for start,end,name in sorted(possible,key=lambda item:(item[0],-(item[1]-item[0]))):
        if any(start<right and end>left for left,right in occupied):
            continue
        mentions.append({
            "entity_id":"MENTION:"+_id(name.casefold()), "name":name,
            "start":start,"end":end,"surface":name,"registered":False,
        })
        occupied.append((start,end))
    return mentions


def resolve_organization_mentions(mentions, registry):
    """Resolve extracted organization spans only after extraction is complete."""
    alias_index={}
    for company in registry:
        for alias in _aliases(company):
            alias_index.setdefault(alias.casefold(),set()).add(company["entity_id"])
    by_id={company["entity_id"]:company for company in registry}
    resolved=[]
    for mention in mentions:
        resolution=resolve_entity_name(mention["surface"],registry)
        possible_ids=set([resolution["entity_id"]]) if resolution.get("status")=="matched" else set(resolution.get("entity_ids",[]))
        row=dict(mention)
        if len(possible_ids)==1:
            entity_id=next(iter(possible_ids))
            row.update({"entity_id":entity_id,"name":by_id[entity_id].get("name",row["name"]),"registered":True})
        elif len(possible_ids)>1:
            row.update({"entity_id":"AMBIGUOUS:"+_id(row["name"].casefold()),"registered":False,"resolution_ambiguous":True})
        else:
            row["entity_id"]="UNRESOLVED:"+_id(row["name"].casefold())
        resolved.append(row)
    return resolved

def extract_company_claims(entity,documents,registry):
    try:
        from .discover_relationships import classify_claim,source_domain,source_quality,recency_score
        from .semantic_relationship_extractor import extract_paragraph_relationships
    except ImportError:
        from discover_relationships import classify_claim,source_domain,source_quality,recency_score
        from semantic_relationship_extractor import extract_paragraph_relationships
    aliases=_aliases(entity)
    focal_re=re.compile(r"(?<![A-Za-z0-9])(?:"+"|".join(re.escape(x) for x in aliases)+r")(?![A-Za-z0-9])",re.I)
    enriched=enrich_articles_with_full_text(documents,limit=min(100,len(documents)))
    claims=[]; unresolved={}
    for doc in enriched:
        corpus="\n\n".join(x for x in (doc.get("title",""),doc.get("summary",""),doc.get("full_text","")) if x)
        previous_company_ids=set()
        for sentence in re.split(r"(?<=[.!?])\s+",corpus):
            if not sentence.strip(): continue
            # Stage 1 extracts organization spans without registry constraints.
            # Stage 2 resolves those spans against canonical entities.
            mentions=resolve_organization_mentions(extract_organization_mentions(sentence),registry)
            focal_mention=next((m for m in mentions if m["entity_id"]==entity["entity_id"]),None)
            if focal_mention is None:
                # Inherit the focal issuer only when the immediately preceding
                # sentence named that company and no other organization, and
                # this sentence names one other organization plus an anaphor.
                distinct_ids={m["entity_id"] for m in mentions}
                anaphor=re.search(r"\b(?:it|its|they|their|we|our|us|ourselves|the company|the group|the issuer)\b",sentence,re.I)
                if previous_company_ids=={entity["entity_id"]} and len(distinct_ids)==1 and anaphor:
                    mentions.append({"entity_id":entity["entity_id"],"name":entity["name"],"start":anaphor.start(),"end":anaphor.end(),"surface":anaphor.group(0),"registered":True,"contextual_reference":True})
                    mentions.sort(key=lambda row:row["start"])
                    focal_mention=next(m for m in mentions if m["entity_id"]==entity["entity_id"])
                elif focal_re.search(sentence):
                    match=focal_re.search(sentence)
                    focal_mention={"entity_id":entity["entity_id"],"name":entity["name"],"start":match.start(),"end":match.end(),"surface":match.group(0),"registered":True}
                    mentions.append(focal_mention)
                    mentions.sort(key=lambda row:row["start"])
                else:
                    previous_company_ids=distinct_ids
                    continue
            else:
                previous_company_ids={m["entity_id"] for m in mentions}
            if len({m["entity_id"] for m in mentions})<2 or not RELATION_CONTEXT.search(sentence):
                previous_company_ids={m["entity_id"] for m in mentions}
                continue
            focal_mention=next((m for m in mentions if m["entity_id"]==entity["entity_id"]),None)
            if focal_mention is None: continue
            # Evaluate each focal-company/counterparty pair independently. A
            # sentence naming several customers or suppliers must not collapse
            # to only the nearest pair around the predicate.
            pair_claims=[]
            for counterparty in mentions:
                if counterparty["entity_id"]==entity["entity_id"]: continue
                pair_claims.extend(extract_relationships(sentence,[focal_mention,counterparty]))
            seen_claims=set()
            for claim in pair_claims:
                left,right=claim["source"],claim["target"]
                if claim["type"] == "compute_or_cloud" and re.search(r"\bprovid(?:e|es|ed|ing)\b", sentence, re.I) and re.search(r"\b(?:processor|chip|semiconductor|component|memory|xeon|gaudi|epyc|hbm|dram|nand)\b", sentence, re.I):
                    continue
                other=right if left["entity_id"]==entity["entity_id"] else left
                claim_key=(claim["type"],other["entity_id"],claim["trigger"]["start"])
                if claim_key in seen_claims: continue
                seen_claims.add(claim_key)
                status=classify_claim(sentence,{"start":claim["trigger"]["start"],"end":claim["trigger"]["end"],"trigger":claim["trigger"]["text"]})
                if status=="negated": continue
                domain=source_domain(doc.get("url",""))
                source_score,source_kind=source_quality(domain)
                score,score_parts=score_relationship(
                    claim["type"],1.0,claim.get("role_clarity",0.7),0.9,
                    source_score,0.0,recency_score(doc.get("published","")),sentence,
                )
                if not other.get("registered"):
                    key=(entity["entity_id"],other["name"].casefold())
                    unresolved[key]={"organization_id":other["entity_id"],"focal_entity_id":entity["entity_id"],"focal_company":entity["name"],"organization_name":other["name"],"first_seen_in":doc.get("title",""),"source_url":doc.get("url",""),"published":doc.get("published",""),"context":sentence[:900],"resolution_status":"unmatched_to_registry","matched_entity_id":""}
                source=entity if left["entity_id"]==entity["entity_id"] else other
                target=other if left["entity_id"]==entity["entity_id"] else entity
                # Symmetric relationships use canonical endpoint order so
                # focal research merges with pair-first evidence deterministically.
                if claim.get("direction_type")=="undirected" and source["entity_id"]>target["entity_id"]:
                    source,target=target,source
                claims.append({"candidate_id":"CR"+_id(entity["entity_id"],other["entity_id"],claim["type"],doc.get("url"),sentence)[:14].upper(),"source_id":source["entity_id"],"target_id":target["entity_id"],"source_name":source["name"],"target_name":target["name"],"relationship_type":claim["type"],"confidence":str(score),"review_status":"Needs review - unresolved organization" if not other.get("registered") else "Needs review - company-specific evidence","article_title":doc.get("title",""),"article_url":doc.get("url",""),"published":doc.get("published",""),"source_name_publication":doc.get("source_name",""),"matched_entities":entity["name"]+"; "+other["name"],"discovery_reason":"Company-specific search; explicit relationship predicate in a sentence naming the focal company and extracted organization. Human review required.","claim_status":status,"relationship_scope":"direct","direction":claim.get("direction","undetermined"),"direction_semantics":json.dumps(direction_schema(claim["type"]),sort_keys=True),"evidence_excerpt":sentence[:900],"evidence_count":"1","independent_source_count":"0","source_domain":domain,"score_components":json.dumps(score_parts,sort_keys=True),"evidence_items":json.dumps([{"title":doc.get("title",""),"url":doc.get("url",""),"published":doc.get("published",""),"publisher":doc.get("source_name",""),"excerpt":sentence[:900],"domain":domain,"source_kind":source_kind}],ensure_ascii=False)})
        # Run the shared hybrid extractor over the paragraph/document corpus.
        # SEC issuer filings may resolve first-person issuer language; ordinary
        # news articles must name both companies explicitly.
        issuer_context = entity if doc.get("collection_method") == "sec_issuer_filing" else None
        for semantic in extract_paragraph_relationships(corpus, registry, issuer=issuer_context):
            if entity["entity_id"] not in {semantic["source_id"], semantic["target_id"]}:
                continue
            other_id = semantic["target_id"] if semantic["source_id"] == entity["entity_id"] else semantic["source_id"]
            other = next((row for row in registry if row.get("entity_id") == other_id), None)
            if not other:
                continue
            source = next(row for row in registry if row.get("entity_id") == semantic["source_id"])
            target = next(row for row in registry if row.get("entity_id") == semantic["target_id"])
            if semantic["relationship_type"] in {"strategic_partnership", "research_collaboration", "competition", "technology_integration"} and source["entity_id"] > target["entity_id"]:
                source, target = target, source
            key = (source["entity_id"], target["entity_id"], semantic["relationship_type"], doc.get("url", ""))
            if any((row.get("source_id"), row.get("target_id"), row.get("relationship_type"), row.get("article_url", "")) == key for row in claims):
                continue
            domain = source_domain(doc.get("url", ""))
            source_score, source_kind = source_quality(domain)
            excerpt = semantic.get("evidence_excerpt", "")
            score, score_parts = score_relationship(
                semantic["relationship_type"], 1.0, semantic.get("extraction_confidence", 0.7),
                0.9, source_score, 0.0, recency_score(doc.get("published", "")), excerpt,
            )
            evidence_item = {"title": doc.get("title", ""), "url": doc.get("url", ""),
                "published": doc.get("published", ""), "publisher": doc.get("source_name", ""),
                "excerpt": excerpt, "domain": domain, "source_kind": source_kind}
            claims.append({
                "candidate_id": "CRSEM" + _id(entity["entity_id"], other_id, semantic["relationship_type"], doc.get("url"), excerpt)[:14].upper(),
                "source_id": source["entity_id"], "target_id": target["entity_id"],
                "source_name": source.get("name", source["entity_id"]), "target_name": target.get("name", target["entity_id"]),
                "relationship_type": semantic["relationship_type"], "confidence": str(score),
                "review_status": "Needs review - hybrid company-specific extraction",
                "article_title": doc.get("title", ""), "article_url": doc.get("url", ""),
                "published": doc.get("published", ""), "source_name_publication": doc.get("source_name", ""),
                "matched_entities": source.get("name", source["entity_id"]) + "; " + target.get("name", target["entity_id"]),
                "discovery_reason": "Company-specific document processed by the shared hybrid relationship extractor. Human review required.",
                "claim_status": semantic.get("claim_status", "asserted"), "relationship_scope": semantic.get("relationship_scope", "direct"),
                "direction": semantic.get("direction", "undetermined"),
                "direction_semantics": json.dumps(direction_schema(semantic["relationship_type"]), sort_keys=True),
                "evidence_excerpt": excerpt, "evidence_count": "1", "independent_source_count": "0",
                "source_domain": domain, "score_components": json.dumps(score_parts, sort_keys=True),
                "evidence_items": json.dumps([evidence_item], ensure_ascii=False),
                "relationship_context": semantic.get("relationship_context", ""),
                "extraction_method": semantic.get("extraction_method", "hybrid_rules_v1"),
                "extraction_confidence": semantic.get("extraction_confidence", ""),
                "evidence_quality": str(source_score),
                "corroboration_count": "0", "current_validity": ("unverified" if semantic.get("claim_status") == "asserted" else semantic.get("current_validity", "unknown")),
                "valid_from": "", "valid_to": "", "first_observed": "",
                "last_confirmed": doc.get("published", "") if semantic.get("claim_status") == "asserted" else "", "source_ids": json.dumps([doc.get("document_id") or doc.get("url", "")]),
            })
    return claims,list(unresolved.values())

def research_company(entity,registry_entities,max_records=100,session=None):
    """Build a focal company's corpus from targeted search, collected news, and SEC filings."""
    fetched=search_relationship_documents(entity,max_records=max_records,session=session)
    by_key={}
    def retain(row):
        key=(row.get("focal_entity_id",""),row.get("url",""))
        current=by_key.get(key)
        if current is None:
            by_key[key]=row
            return
        for field in ("summary","full_text"):
            if len(row.get(field,"") or "")>len(current.get(field,"") or ""):
                current[field]=row[field]
        if row.get("trust_tier")=="high":
            current["trust_tier"]="high"
            current["source_type"]=row.get("source_type",current.get("source_type",""))
            current["source_name"]=row.get("source_name",current.get("source_name",""))
    for row in _read(DOCUMENTS_FILE):
        retain(row)
    for row in fetched:
        retain(row)
    # Bring existing multi-company collection into the focal corpus without
    # requiring the focal company to have been the only entity in the article.
    for row in _read(DATA/"collected_documents.csv"):
        ids=set(filter(None,(row.get("entity_ids","") or "").split("|")))
        if entity.get("entity_id") not in ids or row.get("filter_status") not in {"accepted","needs_review"}:
            continue
        retain({
            "document_id":row.get("document_id") or _id(entity.get("entity_id"),row.get("url")),
            "focal_entity_id":entity.get("entity_id",""),"focal_company":entity.get("name",""),
            "source_name":row.get("source_name",""),"source_type":row.get("source_type","news"),
            "trust_tier":row.get("trust_tier","medium"),"title":row.get("title",""),
            "published":row.get("published",""),"url":row.get("url",""),
            "domain":row.get("domain",""),"language":row.get("language","English"),
            "summary":row.get("summary",""),"full_text":row.get("full_text",""),
            "collected_at":row.get("collected_at",""),"collection_method":row.get("collection_method","existing_collection"),
        })
    # SEC issuer filings are primary-source documents and are reused directly.
    for filing in _read(DATA/"sec_filings.csv"):
        filing_url=filing.get("filing_url") or filing.get("url","")
        filing_text=filing.get("text") or filing.get("content") or filing.get("filing_text") or ""
        filing_date=filing.get("filing_date") or filing.get("published") or ""
        if filing.get("entity_id")!=entity.get("entity_id") or not filing_url:
            continue
        retain({
            "document_id":_id(entity.get("entity_id"),filing.get("accession") or filing_url),
            "focal_entity_id":entity.get("entity_id",""),"focal_company":entity.get("name",""),
            "source_name":"SEC EDGAR","source_type":"regulatory","trust_tier":"high",
            "title":f"{entity.get('name','')} {filing.get('form') or filing.get('form_type','')} filing ({filing_date})",
            "published":filing_date,"url":filing_url,
            "domain":"sec.gov","language":"English","summary":"",
            "full_text":filing_text,"collected_at":filing.get("collected_at",""),
            "collection_method":"sec_issuer_filing",
        })
    company_docs=[row for row in by_key.values() if row.get("focal_entity_id")==entity.get("entity_id")]
    company_docs=enrich_articles_with_full_text(company_docs,limit=min(100,len(company_docs)))
    for row in company_docs:
        by_key[(row.get("focal_entity_id",""),row.get("url",""))]=row
    _write(DOCUMENTS_FILE,DOCUMENT_FIELDS,list(by_key.values()))
    new_claims,unmatched=extract_company_claims(entity,company_docs,registry_entities)
    old_claims={row.get("candidate_id"):row for row in _read(CANDIDATES_FILE) if row.get("candidate_id")}
    old_claims.update({row["candidate_id"]:row for row in new_claims})
    _write(CANDIDATES_FILE,CANDIDATE_FIELDS,list(old_claims.values()))
    unresolved={(row.get("focal_entity_id"),row.get("organization_name","").casefold()):row for row in _read(UNRESOLVED_FILE)}
    unresolved.update({(row["focal_entity_id"],row["organization_name"].casefold()):row for row in unmatched})
    _write(UNRESOLVED_FILE,UNRESOLVED_FIELDS,list(unresolved.values()))
    return {"searched":len(fetched),"stored":len(company_docs),"claims":len(new_claims),"unresolved_organizations":len(unmatched),"documents":company_docs,"candidates":new_claims}
