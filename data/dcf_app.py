"""Streamlit interface for the auditable Market Atlas DCF engine."""
from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd

try:
    from .dcf_engine import (
        MODEL_LABELS, build_financial_snapshot, build_input_audit_rows,
        build_sensitivity_table, calculate_dcf, save_model_inputs, save_valuation_run,
    )
except ImportError:
    from dcf_engine import (
        MODEL_LABELS, build_financial_snapshot, build_input_audit_rows,
        calculate_dcf, save_model_inputs, save_valuation_run,
    )


MODEL_DESCRIPTIONS = {
    "fcff_wacc": (
        "Values the operating business using unlevered free cash flow. "
        "CAPM derives cost of equity; market-value capital weights and the tax shield derive WACC. "
        "Discounted FCFF produces enterprise value, then the equity bridge is applied."
    ),
    "fcfe_cost_equity": (
        "Values common equity directly using cash flow available to equity holders: "
        "net income + D&A − capital expenditure − change in working capital + net borrowing. "
        "Discount at CAPM cost of equity; do not subtract debt a second time."
    ),
    "owner_earnings": (
        "Values equity using owner earnings: net income + D&A − estimated maintenance capex "
        "− change in working capital. Discount at CAPM cost of equity. Maintenance capex is an explicit analyst estimate, "
        "not something Market Atlas pretends it can observe directly in SEC statements."
    ),
}


def _parameter_rows(model: str, years: int = 5) -> list[dict]:
    rows = []

    def add(parameter, label, year="", unit="%", hint=""):
        rows.append({
            "Key": parameter, "Parameter": label, "Year": year,
            "Value": None, "Unit": unit, "Source name": "",
            "Source URL": "", "Source date": "", "Rationale": hint,
        })

    for year in range(1, years + 1):
        add("revenue_growth", "Revenue growth", year)
        if model == "fcff_wacc":
            add("ebit_margin", "EBIT margin", year)
            add("tax_rate", "Cash tax rate", year)
            add("da_pct_revenue", "D&A / revenue", year)
            add("capex_pct_revenue", "Capital expenditure / revenue", year)
            add("nwc_pct_revenue", "Incremental NWC / incremental revenue", year)
        elif model == "fcfe_cost_equity":
            add("net_income_margin", "Net income margin", year)
            add("da_pct_revenue", "D&A / revenue", year)
            add("capex_pct_revenue", "Capital expenditure / revenue", year)
            add("nwc_pct_revenue", "Incremental NWC / incremental revenue", year)
            add("net_borrowing_pct_revenue", "Net borrowing / revenue", year)
        else:
            add("net_income_margin", "Net income margin", year)
            add("da_pct_revenue", "D&A / revenue", year)
            add("total_capex_pct_revenue", "Total capital expenditure / revenue", year)
            add("maintenance_capex_share", "Maintenance share of total capex", year)
            add("nwc_pct_revenue", "Incremental NWC / incremental revenue", year)

    add("risk_free_rate", "Risk-free rate", unit="%")
    add("levered_beta", "Levered beta", unit="x")
    add("equity_risk_premium", "Equity risk premium", unit="%")
    if model == "fcff_wacc":
        add("market_price_per_share", "Current share price", unit="USD / share")
        add("pre_tax_cost_of_debt", "Pre-tax cost of debt", unit="%")
        add("preferred_cost", "Cost of preferred equity (if applicable)", unit="%")
    add("terminal_growth", "Perpetual terminal growth", unit="%")
    if model == "fcff_wacc":
        add("minority_interest", "Non-controlling interest", unit="USD")
        add("preferred_equity", "Preferred equity market value / claim", unit="USD")
        add("other_claims", "Other senior claims", unit="USD")
    return rows


def _source_is_url(value: str) -> bool:
    try:
        parsed = urlparse(str(value or "").strip())
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except ValueError:
        return False


def _parse_editor(model: str, edited: pd.DataFrame, years: int):
    assumptions = {"forecast_years": years, "forecast": [{} for _ in range(years)]}
    sources = {}
    metadata_errors = []
    for _, row in edited.iterrows():
        key = str(row.get("Key", ""))
        year_value = row.get("Year", "")
        raw_value = row.get("Value")
        if pd.isna(raw_value) or raw_value == "":
            continue
        try:
            value = float(raw_value)
        except (TypeError, ValueError):
            metadata_errors.append(f"{row.get('Parameter', key)}: enter a numeric value.")
            continue
        source_name = str(row.get("Source name", "") or "").strip()
        source_url = str(row.get("Source URL", "") or "").strip()
        source_date = str(row.get("Source date", "") or "").strip()
        rationale = str(row.get("Rationale", "") or "").strip()
        if not source_name:
            metadata_errors.append(f"{row.get('Parameter', key)}: add a source name or 'Analyst assumption'.")
        if source_name.casefold() != "analyst assumption" and not _source_is_url(source_url):
            metadata_errors.append(f"{row.get('Parameter', key)}: add a valid source URL, or mark it as 'Analyst assumption'.")
        if source_name.casefold() != "analyst assumption" and not source_date:
            metadata_errors.append(f"{row.get('Parameter', key)}: add the date of the cited source.")
        elif source_date:
            try:
                date.fromisoformat(source_date[:10])
            except ValueError:
                metadata_errors.append(f"{row.get('Parameter', key)}: source date must use YYYY-MM-DD format.")
        if not rationale:
            metadata_errors.append(f"{row.get('Parameter', key)}: explain the source or reasoning.")
        source_key = f"{key}|{int(year_value)}" if str(year_value).strip() else key
        sources[source_key] = {
            "source_name": source_name, "source_url": source_url,
            "source_date": source_date, "rationale": rationale,
        }
        if key in {"minority_interest", "preferred_equity", "other_claims", "market_price_per_share"}:
            assumptions[key] = value
        elif key == "levered_beta":
            assumptions[key] = value
        elif key in {"risk_free_rate", "equity_risk_premium", "pre_tax_cost_of_debt", "preferred_cost", "terminal_growth"}:
            assumptions[key] = value / 100.0
        elif str(year_value).strip():
            if not 1 <= int(year_value) <= years:
                metadata_errors.append(f"{row.get('Parameter', key)}: invalid forecast year.")
                continue
            assumptions["forecast"][int(year_value) - 1][key] = value / 100.0
    return assumptions, sources, metadata_errors


def render_dcf_page(st, nodes: list[dict], normalized_financials: list[dict],
                    data_dir: str | Path) -> None:
    data_dir = Path(data_dir)
    st.markdown('<div class="atlas-kicker">Intrinsic value · source-backed assumptions</div>', unsafe_allow_html=True)
    st.title("DCF Valuation")
    st.caption(
        "Three distinct equity / enterprise valuation frameworks, built from eligible SEC observations. "
        "This is an analytical research tool, not an investment recommendation."
    )
    st.info(
        "A DCF is only as reliable as its inputs. Market Atlas will not fill missing SEC facts with zero, "
        "silently annualize year-to-date values, or invent a discount rate. Unsupported valuations are blocked."
    )

    companies = sorted(
        [node for node in nodes if node.get("entity_type") == "Company"],
        key=lambda item: item.get("name", "").casefold(),
    )
    if not companies:
        st.warning("No companies are registered.")
        return
    ticker_rows = []
    ticker_path = data_dir / "company_tickers.csv"
    if ticker_path.exists():
        import csv
        with ticker_path.open("r", encoding="utf-8-sig", newline="") as handle:
            ticker_rows = list(csv.DictReader(handle))
    ticker_by_id = {
        row.get("entity_id", ""): row.get("ticker", "")
        for row in ticker_rows
        if row.get("enabled", "").casefold() in {"true", "1", "yes"}
    }
    selected_name = st.selectbox("Company", [item["name"] for item in companies], key="dcf_company")
    company = next(item for item in companies if item["name"] == selected_name)
    entity_id = company["entity_id"]
    ticker = ticker_by_id.get(entity_id, "")
    company_facts = [row for row in normalized_financials if row.get("entity_id") == entity_id]
    snapshot = build_financial_snapshot(company_facts)
    if st.button("Refresh SEC financial data for all mapped companies", key="dcf_refresh_sec"):
        try:
            from market_data_pipeline import run_pipeline
            with st.spinner("Collecting updated SEC XBRL facts. This can take several minutes."):
                refresh_result = run_pipeline(source_ids=["S_SEC"], include_sec=True)
            st.success(
                f"SEC refresh complete: {refresh_result['company_facts_total']} raw facts and "
                f"{refresh_result['normalized_financial_records']} normalized records."
            )
            st.rerun()
        except Exception as refresh_error:
            st.error(f"SEC financial-data refresh failed: {refresh_error}")

    c1, c2, c3 = st.columns(3)
    c1.metric("Ticker", ticker or "Not mapped")
    c2.metric("Latest eligible annual period", snapshot.get("base_period") or "Unavailable")
    c3.metric("Eligible DCF metrics", len(snapshot.get("metrics", {})))
    st.subheader("Historical input audit")
    st.caption(
        "Only selected, analysis-eligible SEC facts are shown. Annual flow metrics are kept separate from "
        "point-in-time balance-sheet facts. Every selected fact retains its filing accession, taxonomy tag and source URL."
    )
    audit_rows = build_input_audit_rows(snapshot)
    if audit_rows:
        st.dataframe(audit_rows, use_container_width=True, hide_index=True)
    else:
        st.warning(
            "No eligible annual financial observations are available for this company. "
            "Run the SEC financial-data collection before attempting a valuation."
        )
    historical_rows = []
    for period in snapshot.get("annual_history", []):
        values = {key: item.get("value") for key, item in period.items()
                  if isinstance(item, dict) and "value" in item}
        revenue = values.get("revenue")
        historical_rows.append({
            "Fiscal period": period["period_end"],
            "Revenue (USD)": revenue,
            "Operating income (USD)": values.get("operating_income"),
            "Net income (USD)": values.get("net_income"),
            "Operating cash flow (USD)": values.get("operating_cash_flow"),
            "Capital expenditure (USD)": values.get("capital_expenditures"),
            "D&A (USD)": values.get("depreciation_and_amortization"),
            "EBIT margin (%)": (100 * values["operating_income"] / revenue if revenue else None),
            "Net margin (%)": (100 * values["net_income"] / revenue if revenue else None),
            "Capex / revenue (%)": (100 * values["capital_expenditures"] / revenue if revenue else None),
            "D&A / revenue (%)": (100 * values["depreciation_and_amortization"] / revenue if revenue else None),
        })
    if historical_rows:
        st.subheader("Historical operating record")
        st.caption("Selected annual SEC observations. Ratios are calculated from values in the same fiscal period; use this history to ground forecasts, not as an automatic forecast.")
        st.dataframe(list(reversed(historical_rows[-6:])), use_container_width=True, hide_index=True)
    required_core = {
        "revenue", "operating_income", "net_income", "capital_expenditures",
        "depreciation_and_amortization", "cash_and_equivalents",
        "short_term_debt", "long_term_debt_current", "long_term_debt_noncurrent",
        "diluted_shares", "common_shares_outstanding",
    }
    missing = sorted(required_core - set(snapshot.get("metrics", {})))
    if missing:
        st.caption("Potential full FCFF/WACC coverage gaps (not all are required by every model): " +
                   ", ".join(x.replace("_", " ") for x in missing) +
                   ". Availability varies by issuer and SEC taxonomy.")
    with st.expander("What the three valuation models mean"):
        for model_id, label in MODEL_LABELS.items():
            st.markdown(f"**{label}**")
            st.write(MODEL_DESCRIPTIONS[model_id])
        st.caption(
            "FCFF and FCFE are not interchangeable: FCFF is discounted at WACC and produces enterprise value; "
            "FCFE is discounted at the cost of equity and produces equity value directly. Owner earnings is a "
            "separate equity-cash-flow framework and depends on an explicit maintenance-capex estimate."
        )

    st.divider()
    model = st.selectbox(
        "Valuation framework",
        list(MODEL_LABELS),
        format_func=lambda key: MODEL_LABELS[key],
        key="dcf_model",
    )
    st.write(MODEL_DESCRIPTIONS[model])
    years = st.selectbox("Explicit forecast horizon", [5, 7, 10], index=0, key="dcf_horizon")
    rows = _parameter_rows(model, years)
    st.markdown("**Forecast and valuation assumptions**")
    st.caption(
        "Enter rates as percentages (for example, 12.5 means 12.5%). For every populated value, "
        "record where it came from or mark it 'Analyst assumption' and explain the reasoning. "
        "Do not use a blank or unknown figure as zero."
    )
    editor_frame = pd.DataFrame(rows)
    editor_frame["Value"] = pd.array([None] * len(editor_frame), dtype="Float64")
    edited = st.data_editor(
        editor_frame,
        hide_index=True,
        use_container_width=True,
        num_rows="fixed",
        disabled=["Key", "Parameter", "Year", "Unit"],
        column_order=["Parameter", "Year", "Value", "Unit", "Source name", "Source URL", "Source date", "Rationale"],
        key=f"dcf_assumptions_{model}_{years}",
    )
    assumptions, assumption_sources, metadata_errors = _parse_editor(model, edited, years)
    calculate_col, save_col = st.columns([1, 1])
    with calculate_col:
        calculate_clicked = st.button("Calculate valuation", type="primary", key="dcf_calculate")
    if calculate_clicked:
        if metadata_errors:
            st.error("Assumption provenance needs attention:\n- " + "\n- ".join(metadata_errors))
            st.session_state.pop("dcf_current_result", None)
        else:
            result = calculate_dcf(model, snapshot, assumptions)
            st.session_state["dcf_current_result"] = {
                "company": selected_name, "entity_id": entity_id, "ticker": ticker,
                "model": model, "assumptions": assumptions,
                "assumption_sources": assumption_sources, "result": result,
            }

    current = st.session_state.get("dcf_current_result", {})
    matches_current = (
        current.get("company") == selected_name and current.get("entity_id") == entity_id
        and current.get("model") == model
        and current.get("assumptions") == assumptions
    )
    if matches_current:
        result = current.get("result", {})
        if result.get("status") != "calculated":
            st.error("Valuation blocked. Resolve the following before Market Atlas calculates a value:")
            for error in result.get("errors", []):
                st.write("• " + error)
        else:
            st.subheader("Valuation output")
            v1, v2, v3 = st.columns(3)
            if result.get("enterprise_value") is not None:
                v1.metric("Enterprise value", f"${result['enterprise_value']:,.0f}")
            else:
                v1.metric("Enterprise value", "Not applicable")
            v2.metric("Equity value", f"${result['equity_value']:,.0f}")
            v3.metric("Implied value per diluted share", f"${result['value_per_share']:,.2f}")
            st.caption(
                f"Base financial period: {result['base_period']} · {result['discount_rate_label']}: {result['discount_rate']:.2%} · "
                f"Terminal growth: {result['terminal_growth']:.2%} · Methodology {result['methodology_version']}"
            )
            with st.expander("CAPM and WACC build-up"):
                st.json(result["discount_rate_details"])
            st.dataframe(result["forecast"], use_container_width=True, hide_index=True)
            st.subheader("Valuation sensitivity")
            st.caption("Equity value under ±1–2 percentage-point discount-rate changes and ±1 percentage-point terminal-growth changes. Forecast cash flows are held constant.")
            st.dataframe(build_sensitivity_table(result), use_container_width=True, hide_index=True)
            with st.expander("Calculation bridge and formulas", expanded=True):
                st.dataframe(result["calculation_trace"], use_container_width=True, hide_index=True)
                st.write(result["valuation_basis"])
                st.caption(
                    "The Gordon growth terminal value is highly sensitive to the spread between the discount rate "
                    "and perpetual growth. Review the assumptions and do not treat a single point estimate as certainty."
                )
            with st.expander("SEC source facts used in this valuation"):
                used_ids = set(result.get("source_fact_ids", []))
                for metric, item in snapshot.get("metrics", {}).items():
                    if item.get("fact_id") not in used_ids:
                        continue
                    st.markdown(f"**{metric.replace('_', ' ').title()}** · {item['value']:,.2f} {item['unit']}")
                    st.caption(
                        f"Fact {item['fact_id']} · {item['form']} filed {item['filed']} · "
                        f"{item.get('taxonomy_tag', '')} · {item.get('derivation_method', '')}"
                    )
                    if item.get("source_url", "").startswith(("https://", "http://")):
                        st.markdown(f"[Open SEC filing]({item['source_url']})")
            with save_col:
                if st.button("Save this valuation and its inputs", key="dcf_save_run"):
                    try:
                        saved = save_valuation_run(
                            data_dir / "dcf_valuation_runs.csv", selected_name, entity_id,
                            ticker, result, assumptions, assumption_sources,
                        )
                        count = save_model_inputs(
                            data_dir / "dcf_model_inputs.csv", selected_name, entity_id,
                            model, saved["run_id"], assumptions, assumption_sources,
                        )
                        st.success(
                            f"Saved valuation run {saved['run_id']} and {count} individually sourced model inputs."
                        )
                    except Exception as save_error:
                        st.error(f"Could not save valuation: {save_error}")

    st.divider()
    st.subheader("Saved valuation history")
    runs_path = data_dir / "dcf_valuation_runs.csv"
    if runs_path.exists():
        import csv
        with runs_path.open("r", encoding="utf-8-sig", newline="") as handle:
            saved_runs = [row for row in csv.DictReader(handle) if row.get("entity_id") == entity_id]
        if saved_runs:
            history_rows = []
            for row in sorted(saved_runs, key=lambda item: item.get("created_at", ""), reverse=True):
                try:
                    saved_result = json.loads(row.get("result_json", "{}"))
                except (TypeError, ValueError):
                    saved_result = {}
                history_rows.append({
                    "Saved": row.get("created_at", ""),
                    "Model": row.get("model_label", row.get("model", "")),
                    "Base period": row.get("base_period", ""),
                    "Equity value (USD)": saved_result.get("equity_value"),
                    "Value / share (USD)": saved_result.get("value_per_share"),
                    "Run ID": row.get("run_id", ""),
                })
            st.dataframe(history_rows, use_container_width=True, hide_index=True)
        else:
            st.caption("No saved valuations exist for this company.")
    else:
        st.caption("Saved valuations will appear here. Each run is an immutable snapshot of assumptions, SEC fact IDs, formulas and results.")
    inputs_path = data_dir / "dcf_model_inputs.csv"
    if inputs_path.exists():
        with st.expander("Open the DCF assumptions database"):
            with inputs_path.open("r", encoding="utf-8-sig", newline="") as handle:
                input_rows = [row for row in csv.DictReader(handle) if row.get("entity_id") == entity_id]
            st.dataframe(input_rows, use_container_width=True, hide_index=True)
