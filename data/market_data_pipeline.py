"""Multi-source Market Atlas acquisition, filtering, and evidence-backed event signals."""
import argparse,csv,hashlib,json,os,re,time,html
from html.parser import HTMLParser
from datetime import datetime,timezone,timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit,parse_qsl,urlencode
import feedparser,requests
try:
    from .financial_normalization import normalize_company_facts
    from .entity_registry import aliases_for_entity, load_alias_rows
except ImportError:
    from financial_normalization import normalize_company_facts
    from entity_registry import aliases_for_entity, load_alias_rows
ROOT=Path(__file__).resolve().parent.parent; DATA=ROOT/"data"
REGISTRY=DATA/"source_registry.csv"; ENTITIES=DATA/"entities.csv"; TICKERS=DATA/"company_tickers.csv"
DOCS=DATA/"collected_documents.csv"; FACTS=DATA/"company_facts.csv"; SIGNALS=DATA/"intelligence_signals.csv"; RUNS=DATA/"collection_runs.csv"; NORMALIZED_FACTS=DATA/"financial_facts_normalized.csv"; SOURCE_STATE=DATA/"source_state.csv"; SEC_FILINGS=DATA/"sec_filings.csv"
DOC_FIELDS=["document_id","source_id","source_name","source_type","coverage_scope","trust_tier","entity_ids","entity_names","title","published","url","domain","language","summary","collected_at","last_seen_at","refresh_count","source_observations","filter_status","filter_reasons","quality_score","relevance_score","collection_method"]
FACT_FIELDS=["fact_id","entity_id","company","ticker","metric","taxonomy_tag","value","unit","period_start","period_end","filed","form","accession","source_url","collected_at"]
SIGNAL_FIELDS=["signal_id","entity_id","company","signal_type","title","excerpt","published","source_name","source_url","quality_score","confidence_score","confidence_label","conclusion","review_status"]
RUN_FIELDS=["run_id","source_id","source_name","started_at","finished_at","status","records_found","records_accepted","records_needs_review","records_refreshed","records_rejected","error"]
SEC_FILING_FIELDS=["entity_id","company_name","form","filing_date","accession","filing_url","text","collected_at"]
EVENTS=[("acquisition_or_merger",r"\b(acquir(?:e|es|ed|ing)|acquisition|merger|merges with|buyout)\b"),("partnership_or_collaboration",r"\b(partner(?:ship|s|ed)?|collaborat(?:e|es|ed|ion)|joint venture|alliance)\b"),("investment_or_funding",r"\b(invest(?:s|ed|ment|ing)|fund(?:s|ed|ing)|financing|capital expenditure)\b"),("product_or_technology_launch",r"\b(launch(?:es|ed)?|unveil(?:s|ed)?|introduc(?:es|ed)|releases?|debut(?:s|ed)?)\b"),("capacity_or_expansion",r"\b(expan(?:d|ds|ded|sion)|build(?:s|ing)?|production capacity|data cent(?:er|re))\b"),("earnings_or_financial_update",r"\b(quarterly results|earnings|revenue|net income|guidance|fiscal year)\b"),("regulation_or_legal",r"\b(regulat(?:ion|ory)|antitrust|export control|sanction|lawsuit|investigation|fine|settlement)\b"),("supply_chain_or_customer",r"\b(supplier|supply chain|customer|orders?|contract|selected as|deployment)\b"),("risk_or_disruption",r"\b(shortage|disruption|recall|delay|shutdown|cyberattack|breach|warning)\b")]
METRICS={
    "revenue":["RevenueFromContractWithCustomerExcludingAssessedTax","Revenues","SalesRevenueNet","SalesRevenueGoodsNet","SalesRevenueServicesNet"],
    "net_income":["NetIncomeLossAvailableToCommonStockholdersBasic","NetIncomeLossAttributableToParent","NetIncomeLoss"],"total_assets":["Assets"],
    "cash_and_equivalents":["CashAndCashEquivalentsAtCarryingValue","CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "operating_income":["OperatingIncomeLoss"],"research_and_development":["ResearchAndDevelopmentExpense"],
    "operating_cash_flow":["NetCashProvidedByUsedInOperatingActivities"],
    "capital_expenditures":["PaymentsToAcquirePropertyPlantAndEquipment","PaymentsToAcquireProductiveAssets","PaymentsToAcquirePropertyPlantAndEquipmentAndIntangibleAssets"],
    "depreciation_and_amortization":["DepreciationDepletionAndAmortization","DepreciationDepletionAndAmortizationPropertyPlantAndEquipment","DepreciationAmortizationAndAccretionNet"],
    "interest_expense":["InterestExpenseNonOperating","InterestAndDebtExpense"],
    "current_assets":["AssetsCurrent"],"current_liabilities":["LiabilitiesCurrent"],
    "short_term_debt":["ShortTermBorrowings","ShortTermDebtCurrent","CommercialPaper","ShortTermNotesPayable"],
    "long_term_debt_current":["LongTermDebtCurrent","LongTermDebtAndFinanceLeaseObligationsCurrent","LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths"],
    "long_term_debt_noncurrent":["LongTermDebtNoncurrent","LongTermDebtAndFinanceLeaseObligationsNoncurrent"],
    "diluted_shares":["WeightedAverageNumberOfDilutedSharesOutstanding"],
    "common_shares_outstanding":["EntityCommonStockSharesOutstanding"],
    "income_tax_expense":["IncomeTaxExpenseBenefit"],
    "pretax_income":["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"],
}
METRIC_UNITS={metric:("shares" if metric in {"diluted_shares","common_shares_outstanding"} else "USD") for metric in METRICS}
FORMS={"10-K","10-Q","20-F","40-F","6-K","8-K"}
# 8-K earnings exhibits can flood companyfacts with repeated quarterly snapshots.
# Prefer audited annual/quarterly reports for valuation history; 8-Ks remain
# available in the filing/document monitor but do not crowd out 10-K facts.
FINANCIAL_FACT_FORMS={"10-K","10-Q","20-F","40-F","6-K"}
def now(): return datetime.now(timezone.utc).isoformat()
def read_csv(path):
    if not path.exists(): return []
    with path.open(encoding="utf-8-sig",newline="") as f: return list(csv.DictReader(f))
def write_csv(path,fields,rows):
    path.parent.mkdir(parents=True,exist_ok=True); tmp=path.with_suffix(path.suffix+".tmp")
    with tmp.open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    tmp.replace(path)
def sid(*parts): return hashlib.sha256("|".join(str(x or "") for x in parts).encode()).hexdigest()[:20]
def norm_url(url):
    try:
        p=urlsplit((url or "").strip())
    except ValueError:
        return ""
    if not p.scheme or not p.netloc:
        return ""
    host=p.hostname.lower() if p.hostname else ""
    if not host:
        return ""
    port=p.port
    netloc=host
    if port and not ((p.scheme.lower()=="http" and port==80) or (p.scheme.lower()=="https" and port==443)):
        netloc=f"{host}:{port}"
    tracking={"fbclid","gclid","dclid","mc_cid","mc_eid","ref","ref_src","source"}
    query_pairs=[
        (key,value) for key,value in parse_qsl(p.query,keep_blank_values=True)
        if not key.casefold().startswith("utm_") and key.casefold() not in tracking
    ]
    query=urlencode(sorted(query_pairs))
    return urlunsplit((p.scheme.lower(),netloc,p.path.rstrip("/"),query,""))
def parse_date(value):
    if not value: return None
    value=str(value).strip()
    try:
        d=parsedate_to_datetime(value); return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)
    except (TypeError,ValueError,OverflowError): pass
    for fmt in ("%Y%m%dT%H%M%SZ","%Y-%m-%d"):
        try: return datetime.strptime(value,fmt).replace(tzinfo=timezone.utc)
        except ValueError: pass
    try:
        d=datetime.fromisoformat(value.replace("Z","+00:00")); return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)
    except ValueError: return None
def load_entities():
    out=[]
    alias_rows=load_alias_rows()
    for e in read_csv(ENTITIES):
        if e.get("entity_type")=="Company":
            e["aliases"]=aliases_for_entity(e,alias_rows)
            out.append(e)
    return out
def identify_entities(text,entities):
    found=[]
    for e in entities:
        for alias in sorted(e["aliases"],key=len,reverse=True):
            if re.search(r"(?<![A-Za-z0-9])"+re.escape(alias)+r"(?![A-Za-z0-9])",text or "",re.I): found.append(e); break
    return found
def event_type(text):
    for label,pattern in EVENTS:
        if re.search(pattern,text or "",re.I): return label
    return "company_or_industry_development"
def filter_document(raw,entities,known_urls,collected_at=None):
    """Filter company evidence while retaining explicitly scoped market context for sector review."""
    collected_at=collected_at or now()
    title=re.sub(r"\s+"," ",str(raw.get("title") or "")).strip()
    url=str(raw.get("url") or "").strip()
    domain=urlsplit(url).netloc.lower().removeprefix("www.")
    summary=re.sub(r"\s+"," ",str(raw.get("summary") or "")).strip()
    language=str(raw.get("language") or "English").strip()
    coverage_scope=str(raw.get("coverage_scope") or "company").strip().casefold()
    market_context=coverage_scope=="market_context"
    matched=identify_entities(title+" "+summary,entities)
    if raw.get("entity_id") and not any(e["entity_id"]==raw["entity_id"] for e in matched):
        matched.extend(e for e in entities if e["entity_id"]==raw["entity_id"])
    reasons=[]
    hard_reasons=[]
    key=norm_url(url)
    if not title: hard_reasons.append("missing_title")
    if not key: hard_reasons.append("invalid_url")
    if language and language.casefold() not in {"english","en"}: hard_reasons.append("non_english")
    if not matched and market_context:
        reasons.append("unassigned_market_context_requires_sector_review")
    elif not matched:
        hard_reasons.append("no_tracked_company_match")
    if key and key in known_urls: hard_reasons.append("duplicate_url")
    trust=str(raw.get("trust_tier") or "medium").lower()
    quality=min(100,{"high":95,"medium":65,"low":35}.get(trust,50)+(5 if url.startswith("https://") else 0))
    title_match=any(identify_entities(title,[entity]) for entity in matched)
    relevance=100 if title_match else 80 if matched else 40 if market_context else 0
    if event_type(title+" "+summary)!="company_or_industry_development":
        relevance=min(100,relevance+10)
    published=parse_date(raw.get("published"))
    if published and published<datetime.now(timezone.utc)-timedelta(days=365):
        reasons.append("older_than_one_year")
    status="rejected" if hard_reasons else "needs_review" if reasons or quality<60 or relevance<60 else "accepted"
    return {
        "document_id":sid(key or title,raw.get("source_id")),
        "source_id":raw.get("source_id",""),
        "source_name":raw.get("source_name",""),
        "source_type":raw.get("source_type",""),
        "coverage_scope":coverage_scope,
        "trust_tier":trust,
        "entity_ids":"|".join(entity["entity_id"] for entity in matched),
        "entity_names":"|".join(entity["name"] for entity in matched),
        "title":title,"published":raw.get("published",""),"url":url,"domain":domain,
        "language":language,"summary":summary[:5000],"collected_at":collected_at,
        "filter_status":status,"filter_reasons":"|".join(hard_reasons+reasons),
        "quality_score":quality,"relevance_score":relevance,
        "collection_method":raw.get("collection_method",""),
    }
def make_signal(doc):
    if doc.get("filter_status")!="accepted": return None
    kind=event_type((doc.get("title","")+" "+doc.get("summary","")).strip())
    if kind=="company_or_industry_development": return None
    names=(doc.get("entity_names") or "").split("|"); ids=(doc.get("entity_ids") or "").split("|")
    if not names or not ids: return None
    quality=int(doc.get("quality_score") or 0); relevance=int(doc.get("relevance_score") or 0); score=round(.55*quality+.45*relevance)
    label="high-priority review" if score>=85 else "standard review" if score>=65 else "low-priority review"
    conclusion=f"The source reports a {kind.replace('_',' ')} development involving {names[0]}. This is an evidence-backed event signal, not an independently verified conclusion; review the source before treating it as a company fact."
    return {"signal_id":sid(doc.get("document_id"),kind),"entity_id":ids[0],"company":names[0],"signal_type":kind,"title":doc.get("title",""),"excerpt":(doc.get("summary") or doc.get("title") or "")[:700],"published":doc.get("published",""),"source_name":doc.get("source_name",""),"source_url":doc.get("url",""),"quality_score":quality,"confidence_score":score,"confidence_label":label,"conclusion":conclusion,"review_status":"Needs review"}
def get_json(session,url,params=None,headers=None,timeout=35,retries=0,backoff=3):
    """GET JSON with bounded retry for transient throttling and server errors."""
    for attempt in range(retries+1):
        try:
            response=session.get(url,params=params,headers=headers,timeout=timeout)
            if response.status_code in {429,500,502,503,504} and attempt<retries:
                retry_after=response.headers.get("Retry-After","")
                try: wait=max(float(retry_after),backoff*(2**attempt))
                except (TypeError,ValueError): wait=backoff*(2**attempt)
                time.sleep(min(wait,45))
                continue
            response.raise_for_status()
            return response.json()
        except requests.RequestException:
            if attempt>=retries: raise
            time.sleep(min(backoff*(2**attempt),45))
    raise RuntimeError("JSON request exhausted retries")
def collect_rss(source,max_articles=100):
    feed=feedparser.parse(source["endpoint"],request_headers={"User-Agent":"MarketAtlas/0.1 (+https://github.com/adyaaashi/market-atlas)"})
    if getattr(feed,"bozo",False) and not feed.entries: raise RuntimeError("RSS feed could not be parsed")
    # Feeds vary in ordering and size. Bound work per source and keep the newest
    # entries so a large feed cannot dominate a collection run.
    entries=sorted(
        feed.entries,
        key=lambda e: parse_date(e.get("published",e.get("updated",""))) or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )[:max(1,int(max_articles))]
    return [{"source_id":source["source_id"],"source_name":source["name"],"source_type":source["source_type"],"coverage_scope":source.get("coverage_scope","company"),"trust_tier":source["trust_tier"],"title":e.get("title",""),"url":e.get("link",""),"published":e.get("published",e.get("updated","")),"summary":e.get("summary",e.get("description","")),"language":"English","collection_method":"rss"} for e in entries]
def collect_gdelt(source,entities,session,max_articles,max_companies):
    """Use small query batches and respect GDELT throttling with bounded backoff."""
    results=[]
    selected=entities[:max_companies]
    batch_size=10
    for i in range(0,len(selected),batch_size):
        batch=selected[i:i+batch_size]
        query=" OR ".join('"'+e["name"].replace('"',"")+'"' for e in batch)
        payload=get_json(
            session,source["endpoint"],
            {"query":query,"mode":"ArtList","format":"json",
             "maxrecords":min(250,max(25,int(max_articles))),"sort":"DateDesc","timespan":"30d"},
            timeout=45,retries=4,backoff=5,
        )
        for article in payload.get("articles",[]):
            published=parse_date(article.get("seendate",""))
            results.append({
                "source_id":source["source_id"],"source_name":source["name"],
                "source_type":source["source_type"],"trust_tier":source["trust_tier"],
                "title":article.get("title",""),"url":article.get("url",""),
                "published":published.isoformat() if published else "",
                "summary":article.get("excerpt",""),"language":article.get("language","English"),
                "collection_method":"gdelt",
            })
        # GDELT's public endpoint is aggressively rate-limited; pace requests.
        if i+batch_size<len(selected): time.sleep(15)
    return results
def extract_company_facts(payload,entity,ticker,collected_at):
    """Extract bounded SEC XBRL histories with metric, taxonomy, unit and filing provenance."""
    gaap=payload.get("facts",{}).get("us-gaap",{})
    dei=payload.get("facts",{}).get("dei",{})
    out=[]
    for metric,tags in METRICS.items():
        taxonomy=dei if metric == "common_shares_outstanding" else gaap
        unit=METRIC_UNITS[metric]
        entries=[]
        seen_periods=set()
        for tag in tags:
            candidate=taxonomy.get(tag,{}).get("units",{}).get(unit,[])
            for source_item in candidate:
                period_key=(source_item.get("start",""),source_item.get("end",""),
                            source_item.get("fp",""),source_item.get("accn",""),
                            source_item.get("form",""),unit)
                if period_key in seen_periods:
                    continue
                seen_periods.add(period_key)
                tagged_item=dict(source_item)
                tagged_item["_taxonomy_tag"]=tag
                entries.append(tagged_item)
        seen=set()
        count=0
        def fact_priority(item):
            start_date=parse_date(item.get("start",""))
            end_date=parse_date(item.get("end",""))
            duration=(end_date-start_date).days+1 if start_date and end_date and end_date>=start_date else 0
            form_priority={"10-K":5,"20-F":5,"40-F":5,"10-Q":4,"6-K":4}.get(item.get("form",""),0)
            annual_priority=1 if 350<=duration<=380 else 0
            return (annual_priority,form_priority,item.get("filed",""),item.get("end",""))
        for item in sorted(entries,key=fact_priority,reverse=True):
            selected_tag=item.get("_taxonomy_tag","")
            form=item.get("form","")
            if form not in FINANCIAL_FACT_FORMS or not item.get("end"):
                continue
            period=(item.get("start",""),item["end"],item.get("fp",""),item.get("accn",""),form,unit)
            if period in seen:
                continue
            seen.add(period)
            accession=item.get("accn","")
            cik=payload.get("cik","")
            archive=f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-','')}/" if cik and accession else ""
            out.append({
                "fact_id":sid(entity["entity_id"],metric,item.get("start"),item["end"],accession),
                "entity_id":entity["entity_id"],"company":entity["name"],"ticker":ticker,
                "metric":metric,"taxonomy_tag":selected_tag,"value":item.get("val",""),"unit":unit,
                "period_start":item.get("start",""),"period_end":item["end"],
                "filed":item.get("filed",""),"form":form,"accession":accession,
                "source_url":archive,"collected_at":collected_at,
            })
            count+=1
            # Preserve a wider issuer history after prioritizing audited
            # annual facts, then quarterly reports. This prevents 8-K exhibits
            # and repeated comparative facts from displacing annual DCF inputs.
            if count>=48:
                break
    return out


class FilingTextExtractor(HTMLParser):
    """Convert SEC filing HTML into readable text while dropping scripts/styles."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts=[]
        self.skip_depth=0
    def handle_starttag(self,tag,attrs):
        if tag.lower() in {"script","style"}: self.skip_depth+=1
        elif tag.lower() in {"p","div","br","tr","td","th","li","h1","h2","h3"} and not self.skip_depth: self.parts.append("\n")
    def handle_endtag(self,tag):
        if tag.lower() in {"script","style"} and self.skip_depth: self.skip_depth-=1
        elif tag.lower() in {"p","div","tr","li","h1","h2","h3"} and not self.skip_depth: self.parts.append("\n")
    def handle_data(self,data):
        if not self.skip_depth and data.strip(): self.parts.append(data.strip())
    def text(self):
        return re.sub(r"\n{3,}","\n\n",re.sub(r"[ \t]+"," "," ".join(self.parts))).strip()

def fetch_sec_filing_text(session,url,headers):
    response=session.get(url,headers=headers,timeout=60)
    response.raise_for_status()
    parser=FilingTextExtractor()
    parser.feed(response.text)
    return parser.text()

def collect_sec(source,entities,session):
    ua=os.getenv("SEC_USER_AGENT","MarketAtlas/0.2 (https://github.com/adyaaashi/market-atlas)")
    headers={"User-Agent":ua,"Accept-Encoding":"gzip, deflate"}
    # Use the reviewed local CIK crosswalk instead of SEC's www.sec.gov ticker
    # directory, which is frequently blocked for cloud-hosted IP addresses.
    tickers={
        row["entity_id"]:(row.get("ticker","").strip().upper(),row.get("cik","").strip().zfill(10))
        for row in read_csv(TICKERS)
        if row.get("sec_enabled", row.get("enabled","")).lower()=="true" and row.get("cik","").strip()
    }
    by_id={entity["entity_id"]:entity for entity in entities}; docs=[]; facts=[]; sec_filings={row.get("accession"):row for row in read_csv(SEC_FILINGS) if row.get("accession")}
    for entity_id,(ticker,cik) in tickers.items():
        entity=by_id.get(entity_id)
        if not entity: continue
        sub=get_json(session,f"https://data.sec.gov/submissions/CIK{cik}.json",headers=headers,retries=2,backoff=2)
        recent=sub.get("filings",{}).get("recent",{})
        # Retain full narrative text for a bounded, representative mix of
        # annual, quarterly, and material-event filings. Metadata for every
        # supported recent filing is still collected above.
        text_filing_limits={"10-K":2,"20-F":2,"40-F":2,"10-Q":3,"8-K":4,"6-K":3}
        text_filing_counts={}
        for i,form in enumerate(recent.get("form",[])):
            if form not in FORMS: continue
            accession=recent["accessionNumber"][i]; filing=recent["filingDate"][i]; primary=recent["primaryDocument"][i]
            url=f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-','')}/{primary}"
            docs.append({"source_id":source["source_id"],"source_name":"SEC EDGAR","source_type":"regulatory","trust_tier":"high","entity_id":entity_id,"title":f"{entity['name']} {form} filing ({filing})","url":url,"published":filing,"summary":f"SEC filing type {form}; accession {accession}.","language":"English","collection_method":"sec_submissions"})
            limit=text_filing_limits.get(form,0)
            if limit and text_filing_counts.get(form,0)<limit:
                text_filing_counts[form]=text_filing_counts.get(form,0)+1
                if accession not in sec_filings:
                    try:
                        filing_text=fetch_sec_filing_text(session,url,headers)
                    except requests.RequestException:
                        # One inaccessible filing must not abort collection for
                        # every other issuer; leave it uncached so a later run retries.
                        continue
                    if filing_text:
                        sec_filings[accession]={
                            "entity_id":entity_id,"company_name":entity["name"],"form":form,
                            "filing_date":filing,"accession":accession,"filing_url":url,
                            "text":filing_text,"collected_at":now(),
                        }
        payload=get_json(session,f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",headers=headers,retries=2,backoff=2)
        facts.extend(extract_company_facts(payload,entity,ticker,now())); time.sleep(.15)
    if sec_filings:
        write_csv(SEC_FILINGS,SEC_FILING_FIELDS,list(sec_filings.values()))
    return docs,facts
def select_sources_by_id(sources,source_ids=None):
    """Optionally restrict collection to explicitly requested enabled source IDs."""
    if not source_ids:
        return list(sources)
    if isinstance(source_ids,str):
        requested={value.strip() for value in source_ids.split(",") if value.strip()}
    else:
        requested={str(value).strip() for value in source_ids if str(value).strip()}
    known={source.get("source_id","") for source in sources}
    unknown=requested-known
    if unknown:
        raise ValueError("Unknown or disabled source IDs: "+", ".join(sorted(unknown)))
    return [source for source in sources if source.get("source_id") in requested]


def run_pipeline(max_articles=100,max_companies=100,include_sec=True,due_only=False,source_ids=None):
    try:
        from .source_scheduler import available_sources, due_sources, read_state, update_source_state, write_state
    except ImportError:
        from source_scheduler import available_sources, due_sources, read_state, update_source_state, write_state
    entities=load_entities(); all_sources=select_sources_by_id([s for s in read_csv(REGISTRY) if s.get("enabled","").lower()=="true"],source_ids)
    source_state=read_state(SOURCE_STATE)
    eligible_sources=available_sources(all_sources,source_state)
    sources=due_sources(eligible_sources,source_state) if due_only else eligible_sources
    docs_by_id={r["document_id"]:r for r in read_csv(DOCS) if r.get("document_id")}
    docs_by_url={norm_url(r.get("url","")):r for r in docs_by_id.values() if norm_url(r.get("url",""))}
    facts_by_id={r["fact_id"]:r for r in read_csv(FACTS) if r.get("fact_id")}
    urls=set(docs_by_url); runs=[]; session=requests.Session(); session.headers.update({"User-Agent":"MarketAtlas/0.1 (+https://github.com/adyaaashi/market-atlas)"})
    for source in sources:
        if source["collector"]=="sec" and not include_sec: continue
        started=now(); found=accepted=needs_review=refreshed=rejected=0
        try:
            if source["collector"]=="rss": raw=collect_rss(source,max_articles)
            elif source["collector"]=="gdelt": raw=collect_gdelt(source,entities,session,max_articles,max_companies)
            elif source["collector"]=="sec":
                raw,facts=collect_sec(source,entities,session)
                for f in facts: facts_by_id[f["fact_id"]]=f
            else: continue
            found=len(raw)
            for item in raw:
                key=norm_url(item.get("url",""))
                existing=docs_by_url.get(key) if key else None
                doc=filter_document(item,entities,set() if existing else urls)
                if doc["filter_status"]=="rejected": rejected+=1; continue
                if existing:
                    existing["last_seen_at"]=now()
                    existing["refresh_count"]=str(int(existing.get("refresh_count") or 0)+1)
                    observations=set(filter(None,(existing.get("source_observations") or "").split("|")))
                    observations.add(source["source_id"])
                    existing["source_observations"]="|".join(sorted(observations))
                    if len(doc.get("summary","")) > len(existing.get("summary","")):
                        existing["summary"]=doc["summary"]
                    existing["entity_ids"]="|".join(sorted(set(filter(None,(existing.get("entity_ids","")+"|"+doc.get("entity_ids","")).split("|")))))
                    existing["entity_names"]="|".join(sorted(set(filter(None,(existing.get("entity_names","")+"|"+doc.get("entity_names","")).split("|")))))
                    docs_by_id[existing["document_id"]]=existing
                    refreshed+=1
                    if doc["filter_status"]=="needs_review": needs_review+=1
                else:
                    doc["last_seen_at"]=now()
                    doc["refresh_count"]="0"
                    doc["source_observations"]=source["source_id"]
                    if doc["filter_status"]=="accepted": accepted+=1
                    else: needs_review+=1
                    urls.add(key)
                    docs_by_id[doc["document_id"]]=doc
                    docs_by_url[key]=doc
            status,error="success",""
        except Exception as exc: status,error="failed",f"{type(exc).__name__}: {exc}"[:500]
        update_source_state(source_state,source,status,source.get("refresh_minutes",180),error)
        runs.append({"run_id":sid(source["source_id"],started),"source_id":source["source_id"],"source_name":source["name"],"started_at":started,"finished_at":now(),"status":status,"records_found":found,"records_accepted":accepted,"records_needs_review":needs_review,"records_refreshed":refreshed,"records_rejected":rejected,"error":error})
    docs=list(docs_by_id.values()); signals={}
    for doc in docs:
        s=make_signal(doc)
        if s: signals[s["signal_id"]]=s
    write_csv(DOCS,DOC_FIELDS,sorted(docs,key=lambda r:r.get("published",""),reverse=True)); write_csv(FACTS,FACT_FIELDS,list(facts_by_id.values()))
    normalized=normalize_company_facts(list(facts_by_id.values()))
    normalized_fields=FACT_FIELDS+["observation_type","period_class","period_days","normalized_value","normalized_unit","normalized_period_start","normalized_period_end","derivation_method","duplicate_group_id","duplicate_count","conflicting_values","selected_for_analysis","analysis_eligible","data_quality_status"]
    write_csv(NORMALIZED_FACTS,normalized_fields,normalized)
    write_csv(SIGNALS,SIGNAL_FIELDS,sorted(signals.values(),key=lambda r:r.get("published",""),reverse=True)); write_csv(RUNS,RUN_FIELDS,(read_csv(RUNS)+runs)[-2000:])
    write_state(SOURCE_STATE,source_state)
    return {"documents_total":len(docs),"company_facts_total":len(facts_by_id),"normalized_financial_records":len(normalized),"derived_quarters":sum(1 for row in normalized if row["observation_type"]=="derived"),"conflicting_fact_observations":sum(1 for row in normalized if row["observation_type"]=="reported" and row["conflicting_values"]),"signals_total":len(signals),"runs":runs,"accepted_this_run":sum(r["records_accepted"] for r in runs),"needs_review_this_run":sum(r["records_needs_review"] for r in runs),"refreshed_this_run":sum(r["records_refreshed"] for r in runs),"rejected_this_run":sum(r["records_rejected"] for r in runs),"sources_skipped_not_due":len(all_sources)-len(sources)}
def main():
    p=argparse.ArgumentParser(description="Collect and filter real Market Atlas source data."); p.add_argument("--max-articles",type=int,default=100); p.add_argument("--max-companies",type=int,default=100); p.add_argument("--skip-sec",action="store_true"); p.add_argument("--due-only",action="store_true",help="Collect only sources whose refresh interval or failure cooldown permits a run"); p.add_argument("--source-ids",default="",help="Comma-separated enabled source IDs to collect, for targeted feed tests")
    a=p.parse_args(); selected=[x.strip() for x in a.source_ids.split(",") if x.strip()]; print(json.dumps(run_pipeline(a.max_articles,a.max_companies,not a.skip_sec,a.due_only,selected or None),indent=2))
if __name__=="__main__": main()
