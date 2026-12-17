"""Auditable discounted-cash-flow valuation methods for Market Atlas.

All monetary inputs are USD. Rates are decimal fractions (0.10 = 10%).
The engine intentionally refuses to manufacture missing historical inputs.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

METHODOLOGY_VERSION = "1.0.0"
MODEL_LABELS = {
    "fcff_wacc": "Unlevered FCFF · WACC / Gordon growth",
    "fcfe_cost_equity": "Levered FCFE · Cost of equity / Gordon growth",
    "owner_earnings": "Owner earnings · Equity cash-flow valuation",
}
FLOW_METRICS = {
    "revenue", "operating_income", "net_income", "operating_cash_flow",
    "capital_expenditures", "depreciation_and_amortization", "interest_expense",
    "income_tax_expense", "pretax_income",
}
BALANCE_METRICS = {
    "cash_and_equivalents", "total_assets", "current_assets",
    "current_liabilities", "short_term_debt", "long_term_debt_current",
    "long_term_debt_noncurrent",
}
SHARE_METRICS = {"diluted_shares", "common_shares_outstanding"}
REQUIRED_BY_MODEL = {
    "fcff_wacc": ("revenue", "operating_income", "depreciation_and_amortization", "capital_expenditures"),
    # CFO already reflects non-cash adjustments, interest, taxes and working capital.
    "fcfe_cost_equity": ("revenue", "operating_cash_flow", "capital_expenditures"),
    "owner_earnings": ("revenue", "operating_cash_flow", "capital_expenditures"),
}


def _truth(value: Any) -> bool:
    return str(value or "").strip().casefold() in {"true", "1", "yes"}


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _date(value: Any):
    from datetime import date
    try:
        return date.fromisoformat(str(value or "")[:10])
    except (TypeError, ValueError):
        return None


def _stable_id(*parts: Any) -> str:
    raw = "|".join(str(part or "") for part in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def _source_record(row: dict[str, Any]) -> dict[str, str]:
    return {
        "fact_id": str(row.get("fact_id", "")),
        "source_url": str(row.get("source_url", "")),
        "filed": str(row.get("filed", "")),
        "form": str(row.get("form", "")),
        "accession": str(row.get("accession", "")),
        "taxonomy_tag": str(row.get("taxonomy_tag", "")),
        "observation_type": str(row.get("observation_type", "reported")),
        "derivation_method": str(row.get("derivation_method", "reported_as_filed")),
    }


def build_financial_snapshot(facts: list[dict[str, Any]]) -> dict[str, Any]:
    """Select latest eligible annual flows and latest eligible instant balances.

    No currency conversion, annualization, or silent substitution is performed.
    Every selected item retains its SEC fact ID and filing URL.
    """
    selected = []
    for row in facts or []:
        # Older normalized datasets may predate explicit eligibility columns.
        # Respect populated flags, but safely fall back to period/value checks
        # when the columns are absent or blank.
        selected_flag = str(row.get("selected_for_analysis", "")).strip()
        eligible_flag = str(row.get("analysis_eligible", "")).strip()
        quality_status = str(row.get("data_quality_status", "")).casefold()
        if selected_flag and not _truth(selected_flag):
            continue
        if eligible_flag and not _truth(eligible_flag):
            continue
        if not selected_flag and "alternative" in quality_status:
            continue
        unit = str(row.get("normalized_unit") or row.get("unit") or "").strip().casefold()
        metric = str(row.get("metric", ""))
        period_class = str(row.get("period_class", "")).strip().casefold()
        period_start = _date(row.get("normalized_period_start") or row.get("period_start"))
        period_end = _date(row.get("normalized_period_end") or row.get("period_end"))
        # Backward compatibility: infer a period class only when the stored
        # normalizer did not provide one. This recovers legacy datasets without
        # relaxing explicitly classified quarter/YTD observations.
        if not period_class and period_end:
            if metric in BALANCE_METRICS or (metric in SHARE_METRICS and not period_start):
                period_class = "point_in_time"
            elif (metric in FLOW_METRICS or metric in SHARE_METRICS) and period_start:
                duration = (period_end - period_start).days + 1
                if 330 <= duration <= 400:
                    period_class = "annual"
        if metric in FLOW_METRICS and unit not in {"usd", "us dollars"}:
            continue
        if metric in BALANCE_METRICS and unit not in {"usd", "us dollars"}:
            continue
        if metric in SHARE_METRICS and unit not in {"shares", "share"}:
            continue
        value = _number(row.get("normalized_value", row.get("value")))
        end = _date(row.get("normalized_period_end") or row.get("period_end"))
        if value is None or end is None:
            continue
        row["_dcf_period_class"] = period_class
        selected.append((row, value, end))

    annual_by_metric: dict[str, tuple] = {}
    instant_by_metric: dict[str, tuple] = {}
    share_by_metric: dict[str, tuple] = {}
    annual_history: dict[str, dict[str, Any]] = {}
    for row, value, end in selected:
        metric = str(row.get("metric", ""))
        period_class = str(row.get("_dcf_period_class") or row.get("period_class", "")).casefold()
        observation_type = str(row.get("observation_type", "reported")).casefold()
        reported_value = value
        if metric == "capital_expenditures":
            # SEC cash-flow statement facts can be tagged as signed outflows.
            # The DCF convention stores capex as a positive spend and subtracts it once.
            value = abs(value)
        if metric in FLOW_METRICS and period_class == "annual" and observation_type == "reported":
            history_value = abs(value) if metric == "capital_expenditures" else value
            annual_history.setdefault(end.isoformat(), {})[metric] = {
                "value": history_value, "reported_value": reported_value,
                **_source_record(row),
            }
        candidate = (end, value, row, reported_value)
        if metric in FLOW_METRICS and period_class == "annual" and observation_type == "reported":
            if metric not in annual_by_metric or end > annual_by_metric[metric][0]:
                annual_by_metric[metric] = candidate
        elif metric in BALANCE_METRICS and period_class == "point_in_time":
            if metric not in instant_by_metric or end > instant_by_metric[metric][0]:
                instant_by_metric[metric] = candidate
        elif metric in SHARE_METRICS and period_class in {"annual", "point_in_time"}:
            if metric not in share_by_metric or end > share_by_metric[metric][0]:
                share_by_metric[metric] = candidate

    metrics = {}
    for group in (annual_by_metric, instant_by_metric, share_by_metric):
        for metric, (end, value, row, reported_value) in group.items():
            metrics[metric] = {
                "value": value, "period_end": end.isoformat(),
                "unit": row.get("normalized_unit") or row.get("unit", ""),
                "reported_value": reported_value,
                "normalization_note": (row.get("normalization_note") or ("Absolute value used as positive capital expenditure; original signed SEC fact is retained below." if metric == "capital_expenditures" else "")),
                **_source_record(row),
            }

    # Anchor to revenue and keep flow metrics aligned to the same fiscal year.
    # Do not widen the window merely to increase coverage: mismatched fiscal
    # periods would create a misleading DCF base year.
    revenue_item = annual_by_metric.get("revenue")
    base_period = revenue_item[0].isoformat() if revenue_item else ""
    if not base_period:
        annual_dates = [item[0] for item in annual_by_metric.values()]
        base_period = max(annual_dates).isoformat() if annual_dates else ""
    if base_period:
        base_date = _date(base_period)
        for metric, item in list(metrics.items()):
            if metric in FLOW_METRICS:
                metric_date = _date(item["period_end"])
                if not metric_date or abs((metric_date - base_date).days) > 45:
                    metrics.pop(metric)
    return {
        "base_period": base_period,
        "metrics": metrics,
        "annual_history": [
            {"period_end": period_end, **values}
            for period_end, values in sorted(annual_history.items())
        ],
        "available_metrics": sorted(metrics),
        "missing_core_metrics": [],
        "raw_fact_count": len(facts or []),
        "raw_metric_counts": {
            metric: sum(1 for row in (facts or []) if str(row.get("metric", "")) == metric)
            for metric in sorted({str(row.get("metric", "")) for row in (facts or []) if row.get("metric")})
        },
        "period_class_counts": {
            period: sum(1 for row in (facts or []) if str(row.get("period_class", "") or "unclassified") == period)
            for period in sorted({str(row.get("period_class", "") or "unclassified") for row in (facts or [])})
        },
    }


def derive_discount_rate(model: str, snapshot: dict[str, Any], assumptions: dict[str, Any]) -> dict[str, Any]:
    """Derive CAPM cost of equity and, for FCFF, market-value-weighted WACC."""
    risk_free = _number(assumptions.get("risk_free_rate"))
    beta = _number(assumptions.get("levered_beta"))
    premium = _number(assumptions.get("equity_risk_premium"))
    if risk_free is None or beta is None or premium is None:
        return {"status": "blocked", "errors": ["Risk-free rate, levered beta and equity risk premium are required to derive CAPM cost of equity."]}
    if not 0 <= risk_free < 1 or not 0 <= premium <= 1 or not -5 <= beta <= 5:
        return {"status": "blocked", "errors": ["Review CAPM inputs: risk-free rate and equity risk premium must be 0%–100%; beta must be between -5 and 5."]}
    cost_of_equity = risk_free + beta * premium
    if not 0 < cost_of_equity < 1:
        return {"status": "blocked", "errors": ["CAPM cost of equity must be between 0% and 100%; review risk-free rate, beta and equity risk premium."]}
    details = {
        "risk_free_rate": risk_free, "levered_beta": beta,
        "equity_risk_premium": premium, "cost_of_equity": cost_of_equity,
        "capm_formula": "Risk-free rate + levered beta × equity risk premium",
    }
    if model != "fcff_wacc":
        return {"status": "calculated", "discount_rate": cost_of_equity,
                "discount_rate_label": "Cost of equity", "details": details}
    metrics = snapshot.get("metrics", {})
    debt_keys = ("short_term_debt", "long_term_debt_current", "long_term_debt_noncurrent")
    if any(key not in metrics for key in debt_keys) or "common_shares_outstanding" not in metrics:
        return {"status": "blocked", "errors": ["WACC requires eligible SEC debt components and current common shares outstanding from the DEI filing facts."]}
    debt = sum(metrics[key]["value"] for key in debt_keys)
    preferred = _number(assumptions.get("preferred_equity"))
    if preferred is None or preferred < 0:
        return {"status": "blocked", "errors": ["Enter a non-negative preferred-equity market value for the WACC capital structure."]}
    preferred_cost = _number(assumptions.get("preferred_cost"))
    if preferred > 0 and (preferred_cost is None or not 0 <= preferred_cost < 1):
        return {"status": "blocked", "errors": ["A preferred cost of capital between 0% and 100% is required when preferred equity is non-zero."]}
    if preferred == 0:
        preferred_cost = 0.0
    shares = metrics["common_shares_outstanding"]["value"]
    price = _number(assumptions.get("market_price_per_share"))
    cost_of_debt = _number(assumptions.get("pre_tax_cost_of_debt"))
    forecast = assumptions.get("forecast", [])
    tax_rate = _number(forecast[0].get("tax_rate")) if forecast else None
    if price is None or price <= 0:
        return {"status": "blocked", "errors": ["A positive current share price is required to calculate market capitalization for WACC."]}
    if cost_of_debt is None or not 0 <= cost_of_debt < 1:
        return {"status": "blocked", "errors": ["Pre-tax cost of debt must be entered as a decimal between 0 and 1."]}
    if tax_rate is None or not 0 <= tax_rate <= 1:
        return {"status": "blocked", "errors": ["Year 1 cash tax rate is required for the WACC tax shield."]}
    if debt < 0 or shares <= 0:
        return {"status": "blocked", "errors": ["Reported debt must be non-negative and common shares outstanding must be positive."]}
    market_equity = price * shares
    capital = market_equity + debt + preferred
    if capital <= 0:
        return {"status": "blocked", "errors": ["Market equity value plus reported debt must be positive."]}
    equity_weight = market_equity / capital
    debt_weight = debt / capital
    preferred_weight = preferred / capital
    wacc = (equity_weight * cost_of_equity
            + debt_weight * cost_of_debt * (1 - tax_rate)
            + preferred_weight * preferred_cost)
    if not 0 < wacc < 1:
        return {"status": "blocked", "errors": ["Derived WACC must be between 0% and 100%; review capital structure and rates."]}
    details.update({
        "market_price_per_share": price, "market_cap_shares": shares,
        "market_cap_shares_period": metrics["common_shares_outstanding"]["period_end"],
        "market_equity_value": market_equity, "reported_total_debt": debt,
        "preferred_equity": preferred,
        "equity_weight": equity_weight, "debt_weight": debt_weight,
        "preferred_weight": preferred_weight,
        "pre_tax_cost_of_debt": cost_of_debt, "tax_rate_for_debt_shield": tax_rate,
        "preferred_cost": preferred_cost,
        "wacc": wacc,
        "wacc_formula": "E/(E+D+P) × Ke + D/(E+D+P) × Kd × (1 − tax rate) + P/(E+D+P) × Kp",
    })
    return {"status": "calculated", "discount_rate": wacc,
            "discount_rate_label": "WACC", "details": details}


def validate_assumptions(model: str, snapshot: dict[str, Any], assumptions: dict[str, Any]) -> list[str]:
    errors = []
    if model not in MODEL_LABELS:
        return ["Unknown valuation model."]
    metrics = snapshot.get("metrics", {})
    da_item = metrics.get("depreciation_and_amortization", {})
    da_note = str(da_item.get("normalization_note", "")).casefold()
    if model == "fcff_wacc" and "depreciation-only proxy" in da_note:
        errors.append("D&A is incomplete: the available SEC fact reports depreciation only, not combined depreciation and amortization. Resolve the amortization component before relying on an FCFF valuation.")
    for metric in REQUIRED_BY_MODEL[model]:
        if metric not in metrics:
            errors.append(f"Missing eligible SEC historical input: {metric.replace('_', ' ')}.")
    if not snapshot.get("base_period"):
        errors.append("No eligible annual SEC financial period is available.")
    years = assumptions.get("forecast_years", 5)
    if not isinstance(years, int) or not 1 <= years <= 10:
        errors.append("Forecast horizon must be an integer from 1 to 10.")
        years = 5
    rates = assumptions.get("forecast", [])
    if len(rates) != years:
        errors.append(f"Provide exactly {years} annual forecast rows.")
    for index, row in enumerate(rates[:years], start=1):
        required = ["revenue_growth"] + (["tax_rate"] if model == "fcff_wacc" else [])
        if model == "fcff_wacc":
            required += ["ebit_margin", "da_pct_revenue", "capex_pct_revenue", "nwc_pct_revenue"]
        elif model == "fcfe_cost_equity":
            required += ["operating_cash_flow_margin", "capex_pct_revenue",
                         "net_borrowing_pct_revenue"]
        else:
            required += ["operating_cash_flow_margin", "total_capex_pct_revenue",
                         "maintenance_capex_share"]
        for key in required:
            value = _number(row.get(key))
            if value is None:
                errors.append(f"Year {index}: {key.replace('_', ' ')} is required.")
            elif key in {"tax_rate", "maintenance_capex_share"} and not 0 <= value <= 1:
                errors.append(f"Year {index}: {key.replace('_', ' ')} must be between 0% and 100%.")
            elif key == "revenue_growth" and not -1 < value <= 2:
                errors.append(f"Year {index}: revenue growth must be greater than -100% and no more than 200%.")
            elif key in {"da_pct_revenue", "capex_pct_revenue", "total_capex_pct_revenue"} and value < 0:
                errors.append(f"Year {index}: {key.replace('_', ' ')} cannot be negative.")
            elif key.endswith("_pct_revenue") and not -2 <= value <= 2:
                errors.append(f"Year {index}: {key.replace('_', ' ')} is outside the supported -200% to 200% range.")
    discount = derive_discount_rate(model, snapshot, assumptions)
    errors.extend(discount.get("errors", []))
    discount_rate = discount.get("discount_rate")
    terminal_growth = _number(assumptions.get("terminal_growth"))
    if terminal_growth is None or not -0.05 <= terminal_growth <= 0.10:
        errors.append("Terminal growth must be entered as a decimal between -5% and 10%.")
    elif discount_rate is not None and terminal_growth >= discount_rate:
        errors.append("Terminal growth must be lower than the discount rate.")
    if model == "fcff_wacc":
        for metric in ("cash_and_equivalents", "short_term_debt",
                       "long_term_debt_current", "long_term_debt_noncurrent",
                       "diluted_shares", "common_shares_outstanding"):
            if metric not in metrics:
                errors.append(f"Missing eligible SEC input needed for equity bridge or per-share value: {metric.replace('_', ' ')}.")
        for key in ("minority_interest", "preferred_equity", "other_claims"):
            if _number(assumptions.get(key)) is None or _number(assumptions.get(key)) < 0:
                errors.append(f"Enter a non-negative {key.replace('_', ' ')} adjustment (enter 0 only if confirmed immaterial or absent).")
        preferred_cost = _number(assumptions.get("preferred_cost"))
        if preferred_cost is not None and not 0 <= preferred_cost < 1:
            errors.append("Preferred cost of capital must be between 0% and 100%.")
    if model in {"fcfe_cost_equity", "owner_earnings"} and "diluted_shares" not in metrics:
        errors.append("Missing eligible diluted weighted-average share count; per-share value cannot be calculated.")
    return errors


def _pv(value: float, rate: float, year: int) -> float:
    return value / ((1.0 + rate) ** year)


def _build_forecast(model: str, snapshot: dict[str, Any], assumptions: dict[str, Any]) -> list[dict[str, Any]]:
    m = snapshot["metrics"]
    base_revenue = m["revenue"]["value"]
    # D&A is only a separately modelled add-back in the FCFF framework.
    # CFO-based equity models already include non-cash adjustments.
    base_da = m.get("depreciation_and_amortization", {}).get("value")
    previous_revenue = base_revenue
    rows = []
    for year, a in enumerate(assumptions["forecast"], start=1):
        revenue = previous_revenue * (1 + a["revenue_growth"])
        delta_nwc = (
            (revenue - previous_revenue) * a["nwc_pct_revenue"]
            if model == "fcff_wacc" else 0.0
        )
        da = revenue * a["da_pct_revenue"] if model == "fcff_wacc" else 0.0
        capex_pct = a.get("capex_pct_revenue", a.get("total_capex_pct_revenue"))
        capex = revenue * capex_pct
        tax_rate = a.get("tax_rate")
        row = {"year": year, "revenue": revenue, "revenue_growth": a["revenue_growth"],
               "da": da, "capex": capex, "delta_nwc": delta_nwc,
               "tax_rate": tax_rate}
        if model == "fcff_wacc":
            ebit = revenue * a["ebit_margin"]
            nopat = ebit * (1 - tax_rate)
            fcff = nopat + da - capex - delta_nwc
            row.update({"ebit": ebit, "ebit_margin": a["ebit_margin"], "nopat": nopat,
                        "fcf": fcff, "formula": "EBIT × (1 − tax rate) + D&A − capital expenditure − change in NWC"})
        elif model == "fcfe_cost_equity":
            operating_cash_flow = revenue * a["operating_cash_flow_margin"]
            net_borrowing = revenue * a["net_borrowing_pct_revenue"]
            fcfe = operating_cash_flow - capex + net_borrowing
            row.update({"operating_cash_flow": operating_cash_flow,
                        "operating_cash_flow_margin": a["operating_cash_flow_margin"],
                        "net_borrowing": net_borrowing, "fcf": fcfe,
                        "formula": "Cash flow from operations − capital expenditure + net borrowing"})
        else:
            operating_cash_flow = revenue * a["operating_cash_flow_margin"]
            maintenance_capex = capex * a["maintenance_capex_share"]
            owner_earnings = operating_cash_flow - maintenance_capex
            row.update({"operating_cash_flow": operating_cash_flow,
                        "operating_cash_flow_margin": a["operating_cash_flow_margin"],
                        "maintenance_capex": maintenance_capex,
                        "maintenance_capex_share": a["maintenance_capex_share"],
                        "fcf": owner_earnings,
                        "formula": "Cash flow from operations − estimated maintenance capex"})
        rows.append(row)
        previous_revenue = revenue
    return rows


def calculate_dcf(model: str, snapshot: dict[str, Any], assumptions: dict[str, Any]) -> dict[str, Any]:
    """Calculate one DCF only when required reported data and assumptions exist."""
    errors = validate_assumptions(model, snapshot, assumptions)
    if errors:
        return {"status": "blocked", "errors": errors, "model": model,
                "model_label": MODEL_LABELS.get(model, model)}
    forecast = _build_forecast(model, snapshot, assumptions)
    if forecast[-1]["fcf"] * (1 + float(assumptions["terminal_growth"])) <= 0:
        return {"status": "blocked", "errors": ["Terminal-year cash flow must be positive for a Gordon-growth terminal value. Review the forecast or use a different terminal valuation method."], "model": model, "model_label": MODEL_LABELS[model]}
    discount_details = derive_discount_rate(model, snapshot, assumptions)
    discount_rate = float(discount_details["discount_rate"])
    terminal_growth = float(assumptions["terminal_growth"])
    terminal_cash_flow = forecast[-1]["fcf"] * (1 + terminal_growth)
    terminal_value = terminal_cash_flow / (discount_rate - terminal_growth)
    pv_forecast = sum(_pv(row["fcf"], discount_rate, row["year"]) for row in forecast)
    pv_terminal = _pv(terminal_value, discount_rate, len(forecast))
    total_value = pv_forecast + pv_terminal
    m = snapshot["metrics"]
    cash = m.get("cash_and_equivalents", {}).get("value")
    debt_metrics = ("short_term_debt", "long_term_debt_current", "long_term_debt_noncurrent")
    debt = (sum(m[metric]["value"] for metric in debt_metrics)
            if all(metric in m for metric in debt_metrics) else None)
    shares = m["diluted_shares"]["value"]
    if shares <= 0:
        return {"status": "blocked", "errors": ["Diluted weighted-average shares must be positive."],
                "model": model, "model_label": MODEL_LABELS[model]}
    bridge_adjustments = {}
    if model == "fcff_wacc":
        enterprise_value = total_value
        bridge_adjustments = {
            "cash": cash, "debt": debt,
            "minority_interest": float(assumptions["minority_interest"]),
            "preferred_equity": float(assumptions["preferred_equity"]),
            "other_claims": float(assumptions["other_claims"]),
        }
        equity_value = (enterprise_value + cash - debt
                        - bridge_adjustments["minority_interest"]
                        - bridge_adjustments["preferred_equity"]
                        - bridge_adjustments["other_claims"])
        valuation_basis = "Enterprise value discounted from unlevered free cash flow; bridge adds cash and subtracts reported debt, minority interest, preferred equity and other claims."
    else:
        enterprise_value = None
        equity_value = total_value
        if model == "owner_earnings":
            # Owner earnings is an equity cash-flow measure, so bridge is not
            # mathematically required; cash and debt are shown as context only.
            valuation_basis = "Equity value discounted directly from owner earnings; no enterprise-value bridge is applied."
        else:
            valuation_basis = "Equity value discounted directly from levered free cash flow to equity; no enterprise-value bridge is applied."
    per_share = equity_value / shares
    calculation_trace = [
        {"step": "CAPM cost of equity", "formula": "Risk-free rate + levered beta × equity risk premium",
         "value": discount_details["details"]["cost_of_equity"], "unit": "decimal",
         "inputs": f"risk-free {discount_details['details']['risk_free_rate']:.6f}; beta {discount_details['details']['levered_beta']:.4f}; ERP {discount_details['details']['equity_risk_premium']:.6f}"},
        *([{"step": "WACC", "formula": "E/(E+D+P) × Ke + D/(E+D+P) × Kd × (1 − tax rate) + P/(E+D+P) × Kp",
            "value": discount_rate, "unit": "decimal",
            "inputs": f"market equity {discount_details['details']['market_equity_value']:.2f}; debt {discount_details['details']['reported_total_debt']:.2f}; preferred equity {discount_details['details']['preferred_equity']:.2f}; cost of debt {discount_details['details']['pre_tax_cost_of_debt']:.6f}; tax rate {discount_details['details']['tax_rate_for_debt_shield']:.6f}; preferred cost {discount_details['details']['preferred_cost']:.6f}"}] if model == "fcff_wacc" else []),
        {"step": "PV of explicit forecast", "formula": "Σ FCF_t / (1 + discount rate)^t",
         "value": pv_forecast, "unit": "USD", "inputs": f"{len(forecast)} annual cash flows; {discount_rate:.6f} discount rate"},
        {"step": "Terminal value", "formula": "FCF_n × (1 + g) / (discount rate − g)",
         "value": terminal_value, "unit": "USD", "inputs": f"terminal FCF {forecast[-1]['fcf']:.2f}; g {terminal_growth:.6f}"},
        {"step": "PV of terminal value", "formula": "Terminal value / (1 + discount rate)^n",
         "value": pv_terminal, "unit": "USD", "inputs": f"terminal value {terminal_value:.2f}; n {len(forecast)}"},
    ]
    if model == "fcff_wacc":
        calculation_trace.extend([
            {"step": "Enterprise value", "formula": "PV explicit FCFF + PV terminal value",
             "value": enterprise_value, "unit": "USD", "inputs": "Unlevered FCFF discounted at WACC"},
            {"step": "Equity value", "formula": "Enterprise value + cash − debt − minority interest − preferred equity − other claims",
             "value": equity_value, "unit": "USD", "inputs": f"cash {cash:.2f}; total debt {debt:.2f}; minority interest {float(assumptions['minority_interest']):.2f}; preferred equity {float(assumptions['preferred_equity']):.2f}; other claims {float(assumptions['other_claims']):.2f}"},
        ])
    else:
        calculation_trace.append({"step": "Equity value", "formula": "PV explicit equity cash flows + PV terminal value",
                                 "value": equity_value, "unit": "USD", "inputs": valuation_basis})
    return {
        "status": "calculated", "model": model, "model_label": MODEL_LABELS[model],
        "base_period": snapshot["base_period"], "currency": "USD",
        "forecast": forecast, "discount_rate": discount_rate,
        "discount_rate_label": discount_details["discount_rate_label"],
        "discount_rate_details": discount_details["details"],
        "terminal_growth": terminal_growth, "pv_forecast": pv_forecast,
        "terminal_value": terminal_value, "pv_terminal": pv_terminal,
        "enterprise_value": enterprise_value, "equity_value": equity_value,
        "cash": cash, "total_debt": debt, "equity_bridge_adjustments": bridge_adjustments,
        "diluted_shares": shares,
        "diluted_shares_period": m["diluted_shares"]["period_end"],
        "cash_period": m.get("cash_and_equivalents", {}).get("period_end", ""),
        "debt_periods": {metric: m.get(metric, {}).get("period_end", "") for metric in debt_metrics},
        "value_per_share": per_share, "valuation_basis": valuation_basis,
        "calculation_trace": calculation_trace,
        "source_fact_ids": sorted({m[key].get("fact_id", "") for key in (
            ("revenue", "operating_income", "depreciation_and_amortization", "capital_expenditures",
             "cash_and_equivalents", "short_term_debt", "long_term_debt_current",
             "long_term_debt_noncurrent", "diluted_shares") if model == "fcff_wacc" else
            ("revenue", "net_income", "depreciation_and_amortization",
             "capital_expenditures", "diluted_shares")
        ) if key in m and m[key].get("fact_id")}),
        "methodology_version": METHODOLOGY_VERSION,
    }


def build_sensitivity_table(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Revalue the same forecast across transparent discount-rate / terminal-growth shocks."""
    if result.get("status") != "calculated":
        return []
    forecast = result["forecast"]
    base_rate = float(result["discount_rate"])
    base_growth = float(result["terminal_growth"])
    shares = float(result["diluted_shares"])
    rows = []
    for rate_shift in (-0.02, -0.01, 0.0, 0.01, 0.02):
        rate = base_rate + rate_shift
        if not 0 < rate < 1:
            continue
        for growth_shift in (-0.01, 0.0, 0.01):
            growth = base_growth + growth_shift
            if growth >= rate or growth < -0.05 or growth > 0.10:
                continue
            pv_explicit = sum(_pv(row["fcf"], rate, row["year"]) for row in forecast)
            terminal = forecast[-1]["fcf"] * (1 + growth) / (rate - growth)
            pv_terminal = _pv(terminal, rate, len(forecast))
            equity = pv_explicit + pv_terminal
            if result["model"] == "fcff_wacc":
                bridge = result.get("equity_bridge_adjustments", {})
                equity += (
                    bridge.get("cash", 0) - bridge.get("debt", 0)
                    - bridge.get("minority_interest", 0)
                    - bridge.get("preferred_equity", 0)
                    - bridge.get("other_claims", 0)
                )
            rows.append({
                "Discount rate (%)": rate * 100, "Terminal growth (%)": growth * 100,
                "Equity value (USD)": equity,
                "Value / diluted share (USD)": equity / shares,
                "PV explicit cash flows (USD)": pv_explicit,
                "PV terminal value (USD)": pv_terminal,
            })
    return rows


def save_valuation_run(path: str | Path, company: str, entity_id: str, ticker: str,
                       result: dict[str, Any], assumptions: dict[str, Any],
                       assumption_sources: dict[str, dict[str, str]]) -> dict[str, str]:
    """Append an immutable valuation snapshot and its exact input provenance."""
    if result.get("status") != "calculated":
        raise ValueError("Only a successfully calculated valuation can be saved.")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    run_id = _stable_id(company, entity_id, result["model"], datetime.now(timezone.utc).isoformat())
    created_at = datetime.now(timezone.utc).isoformat()
    run_row = {
        "run_id": run_id, "created_at": created_at, "company": company,
        "entity_id": entity_id, "ticker": ticker, "model": result["model"],
        "model_label": result["model_label"], "methodology_version": METHODOLOGY_VERSION,
        "base_period": result["base_period"], "currency": result["currency"],
        "assumptions_json": json.dumps(assumptions, sort_keys=True),
        "assumption_sources_json": json.dumps(assumption_sources, sort_keys=True),
        "source_fact_ids_json": json.dumps(result["source_fact_ids"]),
        "result_json": json.dumps(result, sort_keys=True),
    }
    fields = list(run_row)
    existing = []
    if path.exists():
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            existing = list(reader)
            fields = list(reader.fieldnames or fields)
            for key in run_row:
                if key not in fields:
                    fields.append(key)
    existing.append(run_row)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(existing)
    temp.replace(path)
    return {"run_id": run_id, "created_at": created_at}



def save_model_inputs(path: str | Path, company: str, entity_id: str, model: str,
                      run_id: str, assumptions: dict[str, Any],
                      assumption_sources: dict[str, dict[str, str]]) -> int:
    """Persist each numeric model assumption as a separate provenance row."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    forecast_keys = {
        "revenue_growth", "tax_rate", "ebit_margin", "da_pct_revenue",
        "capex_pct_revenue", "nwc_pct_revenue", "net_income_margin",
        "net_borrowing_pct_revenue", "total_capex_pct_revenue",
        "maintenance_capex_share",
    }
    for year, forecast_row in enumerate(assumptions.get("forecast", []), start=1):
        for parameter, raw_value in forecast_row.items():
            if parameter not in forecast_keys or _number(raw_value) is None:
                continue
            key = f"{parameter}|{year}"
            source = assumption_sources.get(key, {})
            rows.append({
                "input_id": _stable_id(run_id, key), "run_id": run_id,
                "company": company, "entity_id": entity_id, "model": model,
                "parameter": parameter, "forecast_year": year,
                "value": raw_value, "unit": "decimal",
                "input_class": ("sourced_assumption" if source.get("source_url") else "analyst_assumption"),
                "source_name": source.get("source_name", ""),
                "source_url": source.get("source_url", ""),
                "source_date": source.get("source_date", ""),
                "rationale": source.get("rationale", ""),
            })
    for parameter, raw_value in assumptions.items():
        if parameter in {"forecast", "forecast_years"} or _number(raw_value) is None:
            continue
        source = assumption_sources.get(parameter, {})
        rows.append({
            "input_id": _stable_id(run_id, parameter), "run_id": run_id,
            "company": company, "entity_id": entity_id, "model": model,
            "parameter": parameter, "forecast_year": "",
            "value": raw_value,
            "unit": ("USD" if parameter in {"minority_interest", "preferred_equity", "other_claims"}
                     else "USD/share" if parameter == "market_price_per_share"
                     else "beta" if parameter == "levered_beta" else "decimal"),
            "input_class": ("sourced_assumption" if source.get("source_url") else "analyst_assumption"),
            "source_name": source.get("source_name", ""),
            "source_url": source.get("source_url", ""),
            "source_date": source.get("source_date", ""),
            "rationale": source.get("rationale", ""),
        })
    fields = ["input_id", "run_id", "company", "entity_id", "model", "parameter",
              "forecast_year", "value", "unit", "input_class", "source_name",
              "source_url", "source_date", "rationale"]
    existing = []
    if path.exists():
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            existing = list(reader)
            fields = list(reader.fieldnames or fields)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(existing + rows)
    temp.replace(path)
    return len(rows)


def build_input_audit_rows(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for metric, item in sorted(snapshot.get("metrics", {}).items()):
        rows.append({
            "Metric": metric.replace("_", " ").title(),
            "Model value": item["value"],
            "Reported SEC value": item.get("reported_value", item["value"]),
            "Normalization": item.get("normalization_note", ""),
            "Unit": item["unit"],
            "Period end": item["period_end"],
            "Filing date": item["filed"],
            "Form": item["form"],
            "Fact ID": item["fact_id"],
            "Taxonomy tag": item.get("taxonomy_tag", ""),
            "Source": item["source_url"],
            "Derivation": item["derivation_method"],
        })
    return rows
