"""Refresh scheduling and failure cooldowns for configured Market Atlas sources."""
import csv
from datetime import datetime, timezone, timedelta
from pathlib import Path

FIELDS = ["source_id", "last_attempt_at", "last_success_at", "next_due_at",
          "last_status", "consecutive_failures", "cooldown_until", "last_error"]

def _date(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None

def read_state(path):
    path = Path(path)
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = {}
        for row in csv.DictReader(handle):
            source_id = row.get("source_id", "")
            if not source_id:
                continue
            # Migrate the older last_checked/status schema without discarding its
            # successful collection timestamp.
            if not row.get("last_attempt_at") and row.get("last_checked"):
                row["last_attempt_at"] = row.get("last_checked", "")
                row["last_success_at"] = row.get("last_checked", "") if row.get("status", "").casefold() == "success" else ""
                row["last_status"] = row.get("status", "").casefold()
                row["consecutive_failures"] = "0"
                row["cooldown_until"] = ""
                row["last_error"] = ""
            rows[source_id] = row
        return rows

def write_state(path, state):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(state[key] for key in sorted(state))
    temp.replace(path)

def available_sources(sources, state, now=None):
    """Return enabled sources not currently in failure cooldown."""
    now = now or datetime.now(timezone.utc)
    result = []
    for source in sources:
        if str(source.get("enabled", "true")).casefold() != "true":
            continue
        cooldown = _date(state.get(source.get("source_id", ""), {}).get("cooldown_until"))
        if not cooldown or cooldown <= now:
            result.append(source)
    return result

def due_sources(sources, state, now=None):
    now = now or datetime.now(timezone.utc)
    due = []
    for source in sources:
        if str(source.get("enabled", "true")).casefold() != "true":
            continue
        row = state.get(source.get("source_id", ""), {})
        cooldown = _date(row.get("cooldown_until"))
        next_due = _date(row.get("next_due_at"))
        if not next_due:
            last_success = _date(row.get("last_success_at") or row.get("last_checked"))
            if last_success:
                next_due = last_success + timedelta(minutes=max(5, int(source.get("refresh_minutes") or 180)))
        if cooldown and cooldown > now:
            continue
        if next_due and next_due > now:
            continue
        due.append(source)
    return due

def update_source_state(state, source, status, refresh_minutes, error="", now=None):
    now = now or datetime.now(timezone.utc)
    source_id = source["source_id"]
    previous = state.get(source_id, {})
    failures = int(previous.get("consecutive_failures") or 0)
    failures = failures + 1 if status != "success" else 0
    interval = max(5, int(refresh_minutes or 180))
    cooldown = ""
    if failures:
        # 15m, 30m, 60m, 120m ... capped at 12h to avoid hot-looping bad sources.
        cooldown = (now + timedelta(minutes=min(720, 15 * (2 ** (failures - 1))))).isoformat()
    row = {
        "source_id": source_id,
        "last_attempt_at": now.isoformat(),
        "last_success_at": now.isoformat() if status == "success" else previous.get("last_success_at", ""),
        "next_due_at": (now + timedelta(minutes=interval)).isoformat(),
        "last_status": status,
        "consecutive_failures": str(failures),
        "cooldown_until": cooldown,
        "last_error": (error or "")[:500],
    }
    state[source_id] = row
    return row
