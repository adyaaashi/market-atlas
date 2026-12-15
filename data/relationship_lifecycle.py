"""Evidence-led relationship state and history management.

Lifecycle labels describe the state of the available public evidence. They are
not legal determinations that a contract is in force.
"""
import csv
import hashlib
import json
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
HISTORY_FILE = DATA_DIR / "relationship_history.csv"
HISTORY_FIELDS = ["transition_id", "relationship_key", "source_id", "target_id",
                  "relationship_type", "previous_status", "new_status",
                  "observed_at", "evidence_date", "evidence_url", "reason"]

END_RE = re.compile(r"\b(terminated|ended|expired|cancelled|canceled|dissolved|wound down|discontinued|no longer|ended its|terminated its)\b", re.I)
DISPUTE_RE = re.compile(r"\b(disput(?:e|es|ed)|den(?:y|ies|ied)|challenge(?:s|d)? the claim|inaccurate|false)\b", re.I)
PLAN_RE = re.compile(r"\b(plan(?:s|ned)? to|propos(?:e|es|ed)|intend(?:s|ed)? to|subject to approval|will launch|set to)\b", re.I)
UNCERTAIN_RE = re.compile(r"\b(may|might|could|reportedly|allegedly|rumou?red|potential(?:ly)?)\b", re.I)

def _parse_date(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None

def _stable_id(*parts):
    return hashlib.sha256("|".join(str(p or "") for p in parts).encode()).hexdigest()[:20]

def classify_evidence_state(candidate, now=None):
    """Return a conservative state from candidate claim status and evidence text."""
    now = now or datetime.now(timezone.utc)
    excerpt = candidate.get("evidence_excerpt", "") or ""
    status = (candidate.get("claim_status", "") or "").casefold()
    review = (candidate.get("review_status", "") or "").casefold()
    if END_RE.search(excerpt):
        return "ended", "Source excerpt contains explicit termination or end language."
    if DISPUTE_RE.search(excerpt) or "disput" in review:
        return "disputed", "Source excerpt or review metadata indicates a disputed claim."
    if status in {"negated", "rejected"}:
        return "not_established", "The available claim is explicitly negated."
    if status == "planned" or PLAN_RE.search(excerpt):
        return "proposed", "Evidence describes a plan or proposal rather than an established relationship."
    if status == "uncertain" or UNCERTAIN_RE.search(excerpt):
        return "uncertain", "Evidence is qualified, alleged, or otherwise uncertain."
    published = _parse_date(candidate.get("published"))
    if not published:
        return "unknown", "No usable publication date is available."
    age = now - published
    if age > timedelta(days=1095):
        return "stale", "The latest available evidence is more than three years old; current status is unknown."
    if age > timedelta(days=730):
        return "review_due", "The latest available evidence is more than two years old and needs revalidation."
    return "active_evidence", "Recent affirmative evidence supports an ongoing relationship; this is not proof of current contractual status."

def _read_csv(path):
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))

def _write_csv(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    temp.replace(path)

def build_relationship_lifecycle(candidates, history_path=None, now=None):
    """Classify candidate records and append only genuine state transitions."""
    now = now or datetime.now(timezone.utc)
    history_path = Path(history_path) if history_path else HISTORY_FILE
    history = _read_csv(history_path)
    latest = {}
    for row in history:
        latest[row.get("relationship_key", "")] = row
    output = []
    for candidate in candidates:
        key = "|".join((candidate.get("source_id", ""), candidate.get("target_id", ""),
                        candidate.get("relationship_type", "")))
        state, reason = classify_evidence_state(candidate, now)
        previous = latest.get(key, {}).get("new_status", "")
        evidence_date = candidate.get("published", "")
        evidence_url = candidate.get("article_url", "")
        output.append({**candidate, "lifecycle_status": state, "lifecycle_reason": reason,
                       "last_evidence_date": evidence_date})
        if state != previous:
            history.append({
                "transition_id": _stable_id(key, previous, state, evidence_date, evidence_url),
                "relationship_key": key, "source_id": candidate.get("source_id", ""),
                "target_id": candidate.get("target_id", ""),
                "relationship_type": candidate.get("relationship_type", ""),
                "previous_status": previous, "new_status": state,
                "observed_at": now.isoformat(), "evidence_date": evidence_date,
                "evidence_url": evidence_url, "reason": reason,
            })
    # Stable de-duplication makes repeated app refreshes idempotent.
    unique = {row["transition_id"]: row for row in history}
    _write_csv(history_path, HISTORY_FIELDS, list(unique.values()))
    return output
