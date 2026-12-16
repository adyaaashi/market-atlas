"""Evidence-led relationship state and history management."""
import csv,hashlib,re
from datetime import datetime,timezone,timedelta
from pathlib import Path
BASE_DIR=Path(__file__).resolve().parent.parent
DATA_DIR=BASE_DIR/"data"
HISTORY_FILE=DATA_DIR/"relationship_history.csv"
HISTORY_FIELDS=["transition_id","relationship_key","source_id","target_id","relationship_type","previous_status","new_status","observed_at","evidence_date","evidence_url","reason","first_observed"]
END_RE=re.compile(r"\b(terminated|ended|expired|cancelled|canceled|dissolved|wound down|discontinued|no longer|ended its|terminated its)\b",re.I)
DISPUTE_RE=re.compile(r"\b(disput(?:e|es|ed)|den(?:y|ies|ied)|challenge(?:s|d)? the claim|inaccurate|false)\b",re.I)
PLAN_RE=re.compile(r"\b(plan(?:s|ned)? to|propos(?:e|es|ed)|intend(?:s|ed)? to|subject to approval|will launch|set to)\b",re.I)
UNCERTAIN_RE=re.compile(r"\b(may|might|could|reportedly|allegedly|rumou?red|potential(?:ly)?)\b",re.I)
def _parse_date(value):
    if not value: return None
    try:
        dt=datetime.fromisoformat(str(value).replace("Z","+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except (TypeError,ValueError): return None
def _stable_id(*parts):
    return hashlib.sha256("|".join(str(p or "") for p in parts).encode()).hexdigest()[:20]
def _read_csv(path):
    if not Path(path).exists(): return []
    with Path(path).open("r",encoding="utf-8-sig",newline="") as h: return list(csv.DictReader(h))
def _write_csv(path,fields,rows):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True); tmp=path.with_suffix(path.suffix+".tmp")
    with tmp.open("w",encoding="utf-8",newline="") as h:
        w=csv.DictWriter(h,fieldnames=fields,extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    tmp.replace(path)
def classify_evidence_state(candidate,now=None):
    now=now or datetime.now(timezone.utc)
    excerpt=candidate.get("evidence_excerpt","") or ""
    status=(candidate.get("claim_status","") or "").casefold()
    review=(candidate.get("review_status","") or "").casefold()
    negated_end = re.search(r"\b(?:not|never|denied|did not)\s+(?:\w+\s+){0,2}(?:end(?:ed)?|terminat(?:e|ed)|expir(?:e|ed)|cancel(?:led|ed)|dissolv(?:e|ed))\b", excerpt, re.I)
    if status=="ended" or (END_RE.search(excerpt) and not negated_end): return "ended","Source excerpt reports termination or end language."
    if DISPUTE_RE.search(excerpt) or "disput" in review: return "disputed","Source excerpt or review metadata indicates a disputed claim."
    if status in {"negated","rejected"}: return "not_established","The available claim is explicitly negated."
    if status=="planned" or PLAN_RE.search(excerpt): return "proposed","Evidence describes a plan or proposal rather than an established relationship."
    if status=="uncertain" or UNCERTAIN_RE.search(excerpt): return "uncertain","Evidence is qualified, alleged, or otherwise uncertain."
    published=_parse_date(candidate.get("published"))
    if not published: return "unknown","No usable publication date is available."
    age=now-published
    if age>timedelta(days=1095): return "stale","The latest available evidence is more than three years old; current status is unknown."
    if age>timedelta(days=730): return "review_due","The latest available evidence is more than two years old and needs revalidation."
    return "active_evidence","Recent affirmative evidence supports an ongoing relationship; this is not proof of current contractual status."
def build_relationship_lifecycle(candidates,history_path=None,now=None,recorded_relationships=None,evidence=None):
    now=now or datetime.now(timezone.utc); history_path=Path(history_path) if history_path else HISTORY_FILE
    history=_read_csv(history_path); latest={}
    for row in history: latest[row.get("relationship_key","")]=row
    evidence_by_id={}
    for row in (evidence or []): evidence_by_id.setdefault(row.get("relationship_id",""),[]).append(row)
    inputs=[{**row,"record_kind":"candidate"} for row in candidates]
    for rel in (recorded_relationships or []):
        if (rel.get("evidence_status","") or "").casefold() not in {"documented","verified"}: continue
        items=evidence_by_id.get(rel.get("relationship_id",""),[])
        if not items: continue
        excerpt=" ".join(x.get("evidence_summary","") for x in items)
        latest_item=max(items,key=lambda x:x.get("publication_date",""))
        inputs.append({"source_id":rel.get("source_id",""),"target_id":rel.get("target_id",""),
            "relationship_type":rel.get("relationship_type",""),"claim_status":"asserted",
            "evidence_excerpt":excerpt,"published":latest_item.get("publication_date",""),
            "article_url":latest_item.get("source_url",""),"relationship_id":rel.get("relationship_id",""),
            "source_name_publication":latest_item.get("source_name",""),"record_kind":"recorded_relationship",
            "recorded_description":rel.get("description","")})
    output=[]
    first_seen_by_key={}
    for item in history:
        key=item.get("relationship_key","")
        observed=item.get("first_observed") or item.get("observed_at","")
        if key and observed:
            current=first_seen_by_key.get(key,"")
            first_seen_by_key[key]=min(current,observed) if current else observed
    for candidate in inputs:
        key="|".join((candidate.get("source_id",""),candidate.get("target_id",""),candidate.get("relationship_type","")))
        state,reason=classify_evidence_state(candidate,now); previous=latest.get(key,{}).get("new_status","")
        evidence_date=candidate.get("published",""); evidence_url=candidate.get("article_url","")
        first_observed=candidate.get("first_observed") or first_seen_by_key.get(key) or candidate.get("collected_at") or now.isoformat()
        last_confirmed=candidate.get("last_confirmed") or (evidence_date if state not in {"ended","disputed","not_established"} else "")
        try:
            import json
            evidence_items=json.loads(candidate.get("evidence_items") or "[]")
        except (TypeError,ValueError):
            evidence_items=[]
        source_ids=sorted({str(item.get("document_id") or item.get("source_id") or item.get("url") or "") for item in evidence_items if item.get("document_id") or item.get("source_id") or item.get("url")})
        output.append({**candidate,"lifecycle_status":state,"lifecycle_reason":reason,
            "last_evidence_date":evidence_date,"valid_from":candidate.get("valid_from",""),
            "valid_to":candidate.get("valid_to",""),"first_observed":first_observed,
            "last_confirmed":last_confirmed,"claim_status":candidate.get("claim_status") or state,
            "relationship_scope":candidate.get("relationship_scope",""),
            "source_ids":json.dumps(source_ids,ensure_ascii=False)})
        if state!=previous:
            history.append({"transition_id":_stable_id(key,previous,state,evidence_date,evidence_url),
                "relationship_key":key,"source_id":candidate.get("source_id",""),"target_id":candidate.get("target_id",""),
                "relationship_type":candidate.get("relationship_type",""),"previous_status":previous,"new_status":state,
                "observed_at":now.isoformat(),"evidence_date":evidence_date,"evidence_url":evidence_url,"reason":reason,
                "first_observed":first_observed})
    unique={row["transition_id"]:row for row in history}
    _write_csv(history_path,HISTORY_FIELDS,list(unique.values()))
    return output
