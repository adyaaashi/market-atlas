"""Normalize raw SEC XBRL observations without discarding filing-level provenance.

Raw observations remain immutable in company_facts.csv. This module writes a
separate analytical view that classifies reporting periods, resolves duplicate
observations deterministically, and derives standalone quarters only from
compatible cumulative observations.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

RAW_FIELDS = [
    "fact_id", "entity_id", "company", "ticker", "metric", "taxonomy_tag", "value", "unit",
    "period_start", "period_end", "filed", "form", "accession", "source_url",
    "collected_at",
]
POINT_IN_TIME_METRICS = {
    "cash_and_equivalents", "total_assets", "current_assets", "current_liabilities",
    "short_term_debt", "long_term_debt_current", "long_term_debt_noncurrent",
    "common_shares_outstanding",
}


def _date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None


def _stable_id(*parts: Any) -> str:
    raw = "|".join("" if value is None else str(value) for value in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def _duration(start: date | None, end: date | None) -> int | None:
    return (end - start).days + 1 if start and end and end >= start else None


def _period_class(metric: str, days: int | None) -> str:
    if metric in POINT_IN_TIME_METRICS:
        return "point_in_time"
    if days is None:
        return "unknown_duration"
    if 80 <= days <= 100:
        return "quarter"
    if 150 <= days <= 220:
        return "six_month_ytd"
    if 240 <= days <= 310:
        return "nine_month_ytd"
    if 350 <= days <= 380:
        return "annual"
    return "other_duration"


def _group_key(row: dict[str, Any]) -> tuple[str, ...]:
    metric = str(row.get("metric", ""))
    if metric in POINT_IN_TIME_METRICS:
        return (
            str(row.get("company", "")), metric, str(row.get("unit", "")),
            "", str(row.get("period_end", "")),
        )
    return (
        str(row.get("company", "")), metric, str(row.get("unit", "")),
        str(row.get("period_start", "")), str(row.get("period_end", "")),
    )


def _filing_order(row: dict[str, Any]) -> tuple[str, str, str]:
    # Latest filed observation wins for the analytical view; all alternatives
    # remain in the output with their original accession and source URL.
    return (
        str(row.get("filed", "")),
        str(row.get("accession", "")),
        str(row.get("fact_id", "")),
    )


def normalize_company_facts(raw_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return raw observations plus derived standalone quarters and audit flags.

    Duplicate resolution is scoped to company + metric + unit + exact period
    (or company + metric + unit + instant for balance-sheet facts). A conflict
    never causes source observations to be deleted.
    """
    prepared: list[dict[str, Any]] = []
    groups: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)

    for original in raw_rows:
        row = {field: original.get(field, "") for field in RAW_FIELDS}
        start, end = _date(row["period_start"]), _date(row["period_end"])
        days = _duration(start, end)
        period_class = _period_class(str(row["metric"]), days)
        row.update({
            "observation_type": "reported",
            "period_class": period_class,
            "period_days": days if days is not None else "",
            "normalized_value": row["value"],
            "normalized_unit": row["unit"],
            "normalized_period_start": row["period_start"],
            "normalized_period_end": row["period_end"],
            "derivation_method": "reported_as_filed",
            "duplicate_group_id": _stable_id(*_group_key(row)),
            "duplicate_count": 1,
            "conflicting_values": False,
            "selected_for_analysis": False,
            "analysis_eligible": False,
            "data_quality_status": "unreviewed",
        })
        prepared.append(row)
        groups[_group_key(row)].append(row)

    # Keep every observation. Select one latest-filed observation per exact
    # period for analysis, and explicitly flag conflicting reported values.
    selected: list[dict[str, Any]] = []
    for key, observations in groups.items():
        ordered = sorted(observations, key=_filing_order)
        winner = ordered[-1]
        values = {_number(item.get("value")) for item in observations}
        values.discard(None)
        conflict = len(values) > 1
        for item in observations:
            item["duplicate_count"] = len(observations)
            item["conflicting_values"] = conflict
            item["selected_for_analysis"] = item is winner
            if item is winner:
                item["data_quality_status"] = (
                    "conflicting_reports_latest_selected" if conflict
                    else "duplicate_same_value_latest_selected" if len(observations) > 1
                    else "selected"
                )
                item["analysis_eligible"] = (
                    item["period_class"] in {"quarter", "annual", "point_in_time"}
                    and _number(item.get("value")) is not None
                )
                selected.append(item)
            else:
                item["data_quality_status"] = (
                    "conflicting_alternative_preserved" if conflict
                    else "duplicate_alternative_preserved"
                )

    # Build cumulative-period index from selected observations only. Derive
    # Q2/Q3/Q4 by subtracting the immediately preceding cumulative observation
    # with the same fiscal-period start, company, metric, and unit.
    cumulative: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in selected:
        if row["period_class"] not in {"quarter", "six_month_ytd", "nine_month_ytd", "annual"}:
            continue
        start = _date(row.get("period_start"))
        end = _date(row.get("period_end"))
        value = _number(row.get("value"))
        if not start or not end or value is None:
            continue
        key = (
            str(row.get("company", "")), str(row.get("metric", "")),
            str(row.get("unit", "")), start.isoformat(),
        )
        cumulative[key].append(row)

    derived: list[dict[str, Any]] = []
    # Reported discrete quarters are indexed across fiscal-period groups too:
    # their own period_start differs from the fiscal-year YTD start.
    reported_quarters_global = {
        (
            str(row.get("company", "")), str(row.get("metric", "")),
            str(row.get("unit", "")), _date(row.get("period_start")),
            _date(row.get("period_end")),
        )
        for row in selected if row["period_class"] == "quarter"
    }
    for key, observations in cumulative.items():
        # Only cumulative observations are candidates for subtraction. A
        # standalone quarter is a useful predecessor only when its start is
        # the fiscal start; the class alone is not enough to establish that.
        cumulative_rows = [
            row for row in observations
            if row["period_class"] in {"quarter", "six_month_ytd", "nine_month_ytd", "annual"}
        ]
        cumulative_rows.sort(key=lambda row: _date(row["period_end"]) or date.min)
        for previous, current in zip(cumulative_rows, cumulative_rows[1:]):
            # The minuend must be a cumulative YTD/annual fact. A standalone
            # Q2/Q3 fact must never be subtracted from another standalone fact.
            if current["period_class"] not in {"six_month_ytd", "nine_month_ytd", "annual"}:
                continue
            if previous["period_class"] not in {"quarter", "six_month_ytd", "nine_month_ytd"}:
                continue
            prev_end = _date(previous.get("period_end"))
            curr_end = _date(current.get("period_end"))
            prev_value = _number(previous.get("value"))
            curr_value = _number(current.get("value"))
            if not prev_end or not curr_end or prev_value is None or curr_value is None:
                continue
            quarter_start = prev_end + timedelta(days=1)
            quarter_days = (curr_end - quarter_start).days + 1
            if not 80 <= quarter_days <= 100:
                continue
            # If the standalone quarter is directly reported, do not
            # duplicate it with a derived value.
            if (
                key[0], key[1], key[2], quarter_start, curr_end
            ) in reported_quarters_global:
                continue
            # Shared grouping key enforces company/metric/unit/fiscal start.
            amount = curr_value - prev_value
            fact_id = _stable_id("derived-quarter", *key, quarter_start, curr_end,
                                 previous.get("fact_id"), current.get("fact_id"))
            derived.append({
                **{field: current.get(field, "") for field in RAW_FIELDS},
                "fact_id": fact_id,
                "period_start": quarter_start.isoformat(),
                "period_end": curr_end.isoformat(),
                "filed": current.get("filed", ""),
                "form": current.get("form", ""),
                "accession": current.get("accession", ""),
                "source_url": current.get("source_url", ""),
                "observation_type": "derived",
                "period_class": "quarter",
                "period_days": quarter_days,
                "normalized_value": amount,
                "normalized_unit": current.get("unit", ""),
                "normalized_period_start": quarter_start.isoformat(),
                "normalized_period_end": curr_end.isoformat(),
                "derivation_method": (
                    f"current cumulative value ({current.get('fact_id')}) minus "
                    f"prior cumulative value ({previous.get('fact_id')})"
                ),
                "duplicate_group_id": _stable_id("derived", *key, quarter_start, curr_end),
                "duplicate_count": 1,
                "conflicting_values": False,
                "selected_for_analysis": True,
                "analysis_eligible": True,
                "data_quality_status": "derived_from_adjacent_cumulative_periods",
            })

    # Stable ordering makes output reproducible across runs.
    result = prepared + derived
    result.sort(key=lambda row: (
        str(row.get("company", "")), str(row.get("metric", "")),
        str(row.get("normalized_period_end", "")),
        str(row.get("observation_type", "")),
        str(row.get("filed", "")), str(row.get("fact_id", "")),
    ))
    return result
