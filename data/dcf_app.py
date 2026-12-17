"""Streamlit interface for the auditable Market Atlas DCF engine."""
from __future__ import annotations

import csv
import json
import os
import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd

try:
    from .dcf_engine import (
        ALL_MODEL_LABELS as _ALL_MODEL_LABELS, build_financial_snapshot, build_input_audit_rows,
        build_sensitivity_table, calculate_dcf, save_model_inputs, save_valuation_run,
    )
except ImportError:
    from dcf_engine import (
        MODEL_LABELS as _ALL_MODEL_LABELS, build_financial_snapshot, build_input_audit_rows,
        calculate_dcf, save_model_inputs, save_valuation_run,
    )


ACTIVE_MODEL_LABELS = {key: value for key, value in _ALL_MODEL_LABELS.items() if key != 'fcff_wacc'}


def _fetch_nasdaq_latest_quote(symbol: str, finnhub_api_key: str = "", fmp_api_key: str = "") -> dict:
    """Fetch a timestamped quote through a provider chain.

    Priority: authenticated Finnhub (US real-time), authenticated FMP, Yahoo
    chart endpoints, then Nasdaq's public quote page. Every successful result
    carries its provider timestamp when the provider supplies one. Public
    endpoints are best-effort and are not a substitute for licensed feeds.
    """
    import math
    import re
    import requests

    clean_symbol = re.sub(r"[^A-Z0-9.-]", "", str(symbol or "").upper())
    if not clean_symbol:
        raise ValueError("No valid market ticker is mapped.")

    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
    }
    failures = []

    def normalized(price_value, provider, timestamp=None, realtime=False, market_status="Unknown"):
        price = float(price_value)
        if not math.isfinite(price) or price <= 0:
            raise ValueError("Provider returned no usable positive price.")
        quote_time = None
        if isinstance(timestamp, (int, float)) and timestamp > 0:
            quote_time = datetime.fromtimestamp(timestamp, timezone.utc).isoformat()
        elif isinstance(timestamp, str) and timestamp.strip():
            try:
                parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                quote_time = parsed.astimezone(timezone.utc).isoformat()
            except ValueError:
                quote_time = None
        return {
            "symbol": clean_symbol,
            "price": price,
            "is_realtime": bool(realtime),
            "market_status": market_status,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "market_timestamp": quote_time,
            "provider": provider,
        }

    # Authenticated provider: Finnhub documents real-time US stock quotes.
    if finnhub_api_key:
        try:
            response = requests.get(
                "https://finnhub.io/api/v1/quote",
                params={"symbol": clean_symbol},
                headers={"X-Finnhub-Token": finnhub_api_key, **headers},
                timeout=(3.05, 8),
            )
            response.raise_for_status()
            payload = response.json()
            if payload.get("c") in (None, 0):
                raise ValueError("Finnhub returned no current quote for this symbol.")
            return normalized(payload["c"], "Finnhub", payload.get("t"), True, "US quote feed")
        except Exception as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            failures.append(f"Finnhub{f' HTTP {status}' if status else ''}: {type(exc).__name__}")

    # Authenticated provider: FMP quote endpoint. Availability depends on plan
    # and symbol coverage; its exchange timestamp is preserved.
    if fmp_api_key:
        try:
            response = requests.get(
                "https://financialmodelingprep.com/stable/quote",
                params={"symbol": clean_symbol, "apikey": fmp_api_key},
                headers=headers,
                timeout=(3.05, 8),
            )
            response.raise_for_status()
            payload = response.json()
            row = payload[0] if isinstance(payload, list) and payload else payload
            if not isinstance(row, dict) or row.get("price") in (None, 0):
                raise ValueError("FMP returned no quote for this symbol.")
            return normalized(row["price"], "Financial Modeling Prep", row.get("timestamp"), True, row.get("exchange") or "Quote feed")
        except Exception as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            failures.append(f"FMP{f' HTTP {status}' if status else ''}: {type(exc).__name__}")

    # Public fallback: Yahoo chart API, with a second host for availability.
    for host in ("query1.finance.yahoo.com", "query2.finance.yahoo.com"):
        try:
            response = requests.get(
                f"https://{host}/v8/finance/chart/{clean_symbol}",
                params={"range": "1d", "interval": "1m"},
                headers=headers,
                timeout=(3.05, 8),
            )
            response.raise_for_status()
            chart = response.json().get("chart") or {}
            result = (chart.get("result") or [None])[0]
            if not result:
                error = chart.get("error") or {}
                raise ValueError(error.get("description") or "No chart data returned.")
            meta = result.get("meta") or {}
            price = meta.get("regularMarketPrice")
            if price is None:
                quotes = ((result.get("indicators") or {}).get("quote") or [{}])[0]
                closes = quotes.get("close") or []
                price = next((value for value in reversed(closes) if value is not None), None)
            if price is None:
                raise ValueError("No usable regular-market price returned.")
            return normalized(price, f"Yahoo Finance ({host})", meta.get("regularMarketTime"), False, "Regular-market quote; verify timestamp")
        except Exception as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            failures.append(f"Yahoo {host}{f' HTTP {status}' if status else ''}: {type(exc).__name__}")

    # Last-resort public endpoint. Nasdaq's quote-page payload does not always
    # expose a reliable trade timestamp, so the UI must not imply freshness.
    try:
        response = requests.get(
            f"https://api.nasdaq.com/api/quote/{clean_symbol}/info",
            params={"assetclass": "stocks"},
            headers={**headers, "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"},
            timeout=(3.05, 6),
        )
        response.raise_for_status()
        data = (response.json().get("data") or {})
        primary = data.get("primaryData") or {}
        raw_price = primary.get("lastSalePrice")
        if isinstance(raw_price, str):
            raw_price = raw_price.replace("$", "").replace(",", "").strip()
        realtime_value = data.get("isRealTime", primary.get("isRealTime"))
        realtime = realtime_value is True or str(realtime_value).strip().casefold() in {"true", "1", "yes"}
        return normalized(raw_price, "Nasdaq quote page", None, realtime, data.get("marketStatus") or "Timestamp unavailable")
    except Exception as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        failures.append(f"Nasdaq{f' HTTP {status}' if status else ''}: {type(exc).__name__}")

    raise RuntimeError("All configured quote providers failed (" + "; ".join(failures) + ").")

MODEL_DESCRIPTIONS = {
    "fcfe_cost_equity": (
        "Values common equity directly using cash flow available to equity holders: "
        "cash flow from operations − capital expenditure + net borrowing. Operating cash flow already reflects "
        "non-cash adjustments, interest, taxes and working-capital movements. "
        "Discount at CAPM cost of equity; do not subtract debt a second time."
    ),
    "owner_earnings": (
        "Values equity using owner earnings: cash flow from operations − estimated maintenance capex. "
        "Operating cash flow already reflects non-cash adjustments and working-capital movements. "
        "Discount at CAPM cost of equity. Maintenance capex is an explicit analyst estimate, "
        "not something Market Atlas pretends it can observe directly in SEC statements."
    ),
}


def _parameter_rows(model: str, years: int = 5, snapshot: dict | None = None) -> list[dict]:
    rows = []

    def add(parameter, label, year="", unit="%", hint=""):
        rows.append({
            "Key": parameter, "Parameter": label, "Year": year,
            "Value": None, "Unit": unit, "Source name": "",
            "Source URL": "", "Source date": "", "Rationale": hint,
        })

    for year in range(1, years + 1):
        add("revenue_growth", "Revenue growth", year)
        if model == "fcfe_cost_equity":
            add("operating_cash_flow_margin", "Operating cash flow margin", year)
            add("capex_pct_revenue", "Capital expenditure / revenue", year)
            add("net_borrowing_pct_revenue", "Net borrowing / revenue", year)
        else:
            add("operating_cash_flow_margin", "Operating cash flow margin", year)
            add("total_capex_pct_revenue", "Total capital expenditure / revenue", year)
            add("maintenance_capex_share", "Maintenance share of total capex", year)

    add("risk_free_rate", "Risk-free rate", unit="%")
    add("levered_beta", "Levered beta", unit="x")
    add("equity_risk_premium", "Equity risk premium", unit="%")
    add("terminal_growth", "Perpetual terminal growth", unit="%")

    # Pre-populate a transparent starting case from public SEC history where
    # possible. These are analyst forecasts, not reported SEC facts.
    history = (snapshot or {}).get("annual_history", [])
    def historical_ratio(numerator, denominator="revenue"):
        observations = []
        for period in history[-4:]:
            num = period.get(numerator, {}).get("value")
            den = period.get(denominator, {}).get("value")
            if isinstance(num, (int, float)) and isinstance(den, (int, float)) and den:
                observations.append(num / den)
        return sorted(observations)[len(observations) // 2] if observations else None

    revenues = [
        period.get("revenue", {}).get("value")
        for period in history if isinstance(period.get("revenue", {}).get("value"), (int, float))
    ]
    growth = None
    if len(revenues) >= 2 and revenues[-len(revenues)] > 0 and revenues[-1] > 0:
        periods = len(revenues) - 1
        growth = (revenues[-1] / revenues[0]) ** (1 / periods) - 1
        growth = max(-0.20, min(0.30, growth))

    suggestions = {
        "revenue_growth": (growth if growth is not None else 0.05,
                           "Analyst starting case: historical revenue CAGR where available, capped to a conservative -20% to +30% range; otherwise 5% placeholder."),
        "net_income_margin": (historical_ratio("net_income"), "Median of recent eligible annual SEC net margins; held flat as a starting case."),
        "operating_cash_flow_margin": (historical_ratio("operating_cash_flow"), "Median of recent eligible annual SEC cash flow from operations / revenue; CFO already reflects working-capital movements."),
        "capex_pct_revenue": (historical_ratio("capital_expenditures"), "Median of recent eligible annual SEC capex / revenue."),
        "total_capex_pct_revenue": (historical_ratio("capital_expenditures"), "Median of recent eligible annual SEC capex / revenue."),
        "tax_rate": (None, "Use a normalized cash tax rate; historical effective tax can be distorted by one-off items."),
        "nwc_pct_revenue": (0.02, "Analyst placeholder of 2% of incremental revenue; replace with a company-specific operating working-capital estimate."),
        "net_borrowing_pct_revenue": (0.0, "Neutral analyst starting case: no net borrowing; replace if a financing policy is expected."),
        "maintenance_capex_share": (0.60, "Analyst placeholder: 60% of total capex treated as maintenance; company-specific estimate required."),
        "risk_free_rate": (0.04, "Illustrative analyst starting input only; replace with a current government-bond yield and record its source."),
        "levered_beta": (1.0, "Neutral beta placeholder only; replace with a sourced company/peer beta."),
        "equity_risk_premium": (0.05, "Illustrative analyst starting input only; replace with the chosen market ERP source."),
        "preferred_equity": (0.0, "Default zero; adjust only for a known preferred-equity claim."),
        "terminal_growth": (0.025, "Illustrative long-run nominal growth assumption; keep below the discount rate."),
    }
    for row in rows:
        key = row["Key"]
        suggestion = suggestions.get(key)
        if not suggestion:
            continue
        value, rationale = suggestion
        if key == "tax_rate":
            tax_rates = []
            for period in history[-4:]:
                tax = period.get("income_tax_expense", {}).get("value")
                pretax = period.get("pretax_income", {}).get("value")
                if isinstance(tax, (int, float)) and isinstance(pretax, (int, float)) and pretax > 0:
                    tax_rates.append(max(0.0, min(1.0, tax / pretax)))
            value = sorted(tax_rates)[len(tax_rates) // 2] if tax_rates else 0.21
            rationale = "Median historical income-tax expense / pretax income where available; otherwise 21% analyst placeholder. Review for one-offs and cash-tax differences."
        if value is not None:
            row["Value"] = round(value * 100, 2) if row["Unit"] == "%" else round(value, 4)
            row["Source name"] = "Analyst assumption"
            row["Rationale"] = rationale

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
    if model == "fcff_wacc":
        # Preferred equity cost is not a separate analyst input: use CAPM cost
        # of equity as a transparent proxy only when a preferred claim is entered.
        if assumptions.get("preferred_equity", 0) > 0:
            assumptions["preferred_cost"] = (
                assumptions.get("risk_free_rate", 0.04)
                + assumptions.get("levered_beta", 1.0)
                * assumptions.get("equity_risk_premium", 0.05)
            )
        assumptions.setdefault("minority_interest", 0.0)
        assumptions.setdefault("other_claims", 0.0)
    return assumptions, sources, metadata_errors


def render_dcf_page(st, nodes: list[dict], normalized_financials: list[dict],
                    data_dir: str | Path) -> None:
    data_dir = Path(data_dir)

    @st.cache_data(ttl=900, show_spinner=False)
    def _cached_nasdaq_last_price(symbol: str):
        if not symbol:
            return None
        try:
            try:
                from .stock_similarity import fetch_nasdaq_prices
            except ImportError:
                from stock_similarity import fetch_nasdaq_prices
            observations = fetch_nasdaq_prices(symbol, "Month")
            return observations[-1][1] if observations else None
        except Exception:
            return None

    def _apply_fcff_market_inputs(assumptions, issuer_snapshot, symbol):
        """Populate market/debt inputs from public quote and SEC history."""
        price = _cached_nasdaq_last_price(symbol)
        if price is not None and price > 0:
            assumptions["market_price_per_share"] = float(price)

        metrics = issuer_snapshot.get("metrics", {})
        debt_keys = ("short_term_debt", "long_term_debt_current", "long_term_debt_noncurrent")
        debt = sum(float(metrics.get(key, {}).get("value", 0) or 0) for key in debt_keys)
        interest_observations = []
        for period in issuer_snapshot.get("annual_history", [])[-4:]:
            item = period.get("interest_expense", {})
            value = item.get("value") if isinstance(item, dict) else None
            if isinstance(value, (int, float)):
                interest_observations.append(abs(float(value)))
        if debt > 0 and interest_observations:
            # Interest expense / latest reported debt is a transparent proxy;
            # it is not a bond yield and can differ from marginal borrowing cost.
            assumptions["pre_tax_cost_of_debt"] = min(
                0.30, max(0.0, sorted(interest_observations)[len(interest_observations)//2] / debt)
            )
        else:
            # Keep FCFF usable where interest expense is not separately tagged.
            # Label this fallback explicitly in the valuation diagnostics.
            assumptions["pre_tax_cost_of_debt"] = 0.06
        return assumptions

    # Preserve the original Deep Ocean page surfaces. Only recolor muted text
    # inside the existing light metric/alert components for sufficient contrast.
    st.markdown("""
    <style>
    [data-testid="stMetricLabel"],
    [data-testid="stMetricValue"],
    [data-testid="stMetricDelta"] {
      color: #DCEBE8 !important;
    }
    [data-testid="stExpander"] summary p {
      color: #102F3B !important;
    }
    [data-testid="stAlert"] {
      background: rgba(21, 57, 61, 0.82) !important;
      border: 1px solid rgba(111, 157, 151, 0.42) !important;
      border-radius: 12px !important;
      color: #E2EFEC !important;
    }
    [data-testid="stAlert"] p,
    [data-testid="stAlert"] span,
    [data-testid="stAlert"] label,
    [data-testid="stAlert"] svg {
      color: #E2EFEC !important;
      fill: #E2EFEC !important;
    }
    [data-testid="stMetric"] {
      background: rgba(16, 48, 53, 0.58);
      border: 1px solid rgba(111, 157, 151, 0.30);
      border-radius: 12px;
      padding: 0.85rem 1rem;
    }
    .atlas-dcf-blocker {
      background: rgba(18, 48, 52, 0.92);
      border: 1px solid rgba(111, 157, 151, 0.48);
      border-left: 3px solid #79AAA1;
      border-radius: 10px;
      color: #DCEBE8;
      padding: 0.8rem 0.9rem;
      font-size: 0.88rem;
      line-height: 1.45;
      min-height: 3.4rem;
      display: flex;
      align-items: center;
    }
    </style>
    """, unsafe_allow_html=True)
    st.markdown('<div class="atlas-kicker">Intrinsic value · source-backed assumptions</div>', unsafe_allow_html=True)
    st.title("DCF Valuation")
    st.caption(
        "Three distinct equity / enterprise valuation frameworks, built from eligible SEC observations. "
        "This is an analytical research tool, not an investment recommendation."
    )
    archive_db_path = data_dir / "dcf" / "financial_data.sqlite"
    with st.expander("SEC financial archive · coverage and review", expanded=False):
        st.caption(
            "Dedicated DCF archive. This is separate from the Market Atlas news pipeline. "
            "It preserves filing history and raw SEC facts, then normalizes a 10-year analytical window."
        )
        if archive_db_path.exists():
            try:
                try:
                    from .dcf_database import table_counts, dcf_database, initialize_database
                except ImportError:
                    from dcf_database import table_counts, dcf_database, initialize_database
                initialize_database(archive_db_path)
                archive_counts = table_counts(archive_db_path)
                count_cols = st.columns(4)
                for col, label, key in zip(
                    count_cols,
                    ["Issuers", "Filings", "Raw facts", "Normalized facts"],
                    ["dcf_issuers", "dcf_filings", "dcf_raw_facts", "dcf_normalized_facts"],
                ):
                    col.metric(label, f"{archive_counts.get(key, 0):,}")
                review_cols = st.columns(2)
                with dcf_database(archive_db_path) as review_count_connection:
                    open_concept_count = review_count_connection.execute(
                        "SELECT COUNT(*) FROM dcf_review_queue WHERE status='open'"
                    ).fetchone()[0]
                    open_issuer_count = review_count_connection.execute(
                        "SELECT COUNT(*) FROM dcf_issuer_resolution_queue WHERE status='open'"
                    ).fetchone()[0]
                review_cols[0].metric("Open financial-data reviews", f"{open_concept_count:,}")
                review_cols[1].metric("Issuer identity reviews", f"{open_issuer_count:,}")
                with dcf_database(archive_db_path) as archive_connection:
                    open_reviews = archive_connection.execute(
                        "SELECT company_name, ticker, reason FROM dcf_issuer_resolution_queue WHERE status='open' ORDER BY company_name"
                    ).fetchall()
                    if open_reviews:
                        st.markdown("**Companies needing SEC issuer identification**")
                        st.dataframe([dict(row) for row in open_reviews], use_container_width=True, hide_index=True)
                    concept_reviews = archive_connection.execute(
                        """SELECT i.legal_name AS company, q.review_type, q.canonical_metric,
                                  q.taxonomy, q.concept, q.period_end, q.candidate_value, q.reason
                           FROM dcf_review_queue q JOIN dcf_issuers i USING (issuer_id)
                           WHERE q.status='open' ORDER BY i.legal_name, q.priority LIMIT 100"""
                    ).fetchall()
                    if concept_reviews:
                        with st.expander("Open concept-mapping review items"):
                            st.dataframe([dict(row) for row in concept_reviews], use_container_width=True, hide_index=True)
            except Exception as archive_error:
                st.warning(f"Could not read the DCF archive yet: {archive_error}")
        else:
            st.info("The dedicated SEC archive has not been initialized yet.")
        if st.button("Build / refresh complete SEC financial archive", type="primary", key="dcf_archive_refresh"):
            try:
                try:
                    from .dcf_sec_pipeline import refresh_all
                except ImportError:
                    from dcf_sec_pipeline import refresh_all
                with st.spinner(
                    "Discovering full filing histories, archiving recent financial filings, parsing Inline XBRL "
                    "and ingesting SEC Company Facts for every Market Atlas company. This may take several minutes."
                ):
                    archive_result = refresh_all(archive_db_path, analysis_years=10)
                st.success(
                    f"Archive refresh finished: {archive_result['companies_refreshed']} companies refreshed; "
                    f"{archive_result['filings_discovered']:,} filings discovered; "
                    f"{archive_result['filing_documents_retrieved']:,} filing documents archived; "
                    f"{archive_result['facts_ingested']:,} raw facts ingested; "
                    f"{archive_result['selected_fact_periods']:,} fact periods selected; "
                    f"{archive_result['derived_quarters']:,} standalone quarters derived; "
                    f"{archive_result['review_items_created']:,} items queued for review."
                )
                if archive_result["errors"]:
                    st.warning(f"{len(archive_result['errors'])} issuer refreshes need investigation.")
                    st.dataframe(archive_result["errors"], use_container_width=True, hide_index=True)
                st.rerun()
            except Exception as archive_error:
                st.error(f"SEC archive refresh could not complete: {archive_error}")
                if "SEC_USER_AGENT" in str(archive_error):
                    st.info(
                        "Configure SEC_USER_AGENT with a real contact string before running SEC acquisition."
                    )
                    st.code('export SEC_USER_AGENT="Market Atlas Research your-real-email@example.com"')
    st.divider()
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
        if row.get("market_enabled", row.get("enabled", "")).casefold() in {"true", "1", "yes"}
    }
    sec_enabled_by_id = {
        row.get("entity_id", ""): row.get("sec_enabled", row.get("enabled", "")).casefold() in {"true", "1", "yes"}
        for row in ticker_rows
    }
    selected_name = st.selectbox("Company", [item["name"] for item in companies], key="dcf_company")
    company = next(item for item in companies if item["name"] == selected_name)
    entity_id = company["entity_id"]
    ticker = ticker_by_id.get(entity_id, "")
    if archive_db_path.exists():
        try:
            try:
                from .dcf_database import dcf_database
            except ImportError:
                from dcf_database import dcf_database
            with dcf_database(archive_db_path) as coverage_connection:
                filing_coverage = coverage_connection.execute(
                    """SELECT COUNT(*) AS filings,
                              SUM(CASE WHEN retrieval_status='retrieved' THEN 1 ELSE 0 END) AS retrieved,
                              MIN(report_period_end) AS earliest_period,
                              MAX(report_period_end) AS latest_period
                       FROM dcf_filings WHERE issuer_id=?""",
                    (entity_id,),
                ).fetchone()
                metric_coverage = coverage_connection.execute(
                    """SELECT canonical_metric, COUNT(DISTINCT fiscal_year) AS years_covered,
                              MIN(fiscal_year) AS first_year, MAX(fiscal_year) AS latest_year,
                              COUNT(*) AS selected_periods
                       FROM dcf_fact_selections
                       WHERE issuer_id=? AND selection_status='selected'
                         AND rule_version='selection-v2'
                       GROUP BY canonical_metric ORDER BY canonical_metric""",
                    (entity_id,),
                ).fetchall()
                open_concept_count = coverage_connection.execute(
                    "SELECT COUNT(*) FROM dcf_review_queue WHERE issuer_id=? AND status='open'",
                    (entity_id,),
                ).fetchone()[0]
            with st.expander(f"{selected_name} · financial-data coverage", expanded=False):
                coverage_cols = st.columns(4)
                coverage_cols[0].metric("Filings catalogued", f"{filing_coverage['filings'] or 0:,}")
                coverage_cols[1].metric("Documents retrieved", f"{filing_coverage['retrieved'] or 0:,}")
                coverage_cols[2].metric("Selected fact periods", f"{sum(row['selected_periods'] for row in metric_coverage):,}")
                coverage_cols[3].metric("Open concept reviews", f"{open_concept_count:,}")
                st.caption(
                    f"Filing period coverage: {filing_coverage['earliest_period'] or '—'} "
                    f"through {filing_coverage['latest_period'] or '—'}."
                )
                if metric_coverage:
                    st.dataframe([dict(row) for row in metric_coverage], use_container_width=True, hide_index=True)
                else:
                    st.info("No selected SQLite financial facts exist for this company yet.")
        except Exception as coverage_error:
            st.caption(f"Company-level archive coverage is not available yet: {coverage_error}")
    company_facts = [row for row in normalized_financials if row.get("entity_id") == entity_id]
    financial_data_source = "legacy normalized CSV"
    if archive_db_path.exists():
        try:
            try:
                from .dcf_database import load_dcf_facts
            except ImportError:
                from dcf_database import load_dcf_facts
            sqlite_facts = load_dcf_facts(archive_db_path, entity_id)
            if sqlite_facts:
                company_facts = sqlite_facts
                financial_data_source = "dedicated SEC SQLite archive"
        except Exception as database_error:
            st.warning(f"SQLite financial facts could not be loaded; using the legacy dataset: {database_error}")
    snapshot = build_financial_snapshot(company_facts)
    st.caption(f"Financial input source: {financial_data_source} · {len(company_facts):,} eligible source observations")

    # Portfolio-wide coverage makes it possible to judge the DCF module against
    # the whole archived issuer set rather than a single hand-picked company.
    if archive_db_path.exists():
        with st.expander("Portfolio-wide valuation coverage", expanded=True):
            try:
                with sqlite3.connect(archive_db_path) as coverage_connection:
                    issuer_rows = coverage_connection.execute(
                        "SELECT issuer_id, legal_name FROM dcf_issuers ORDER BY legal_name"
                    ).fetchall()
                portfolio_rows = []
                for issuer_id_row, issuer_name in issuer_rows:
                    issuer_facts = load_dcf_facts(archive_db_path, issuer_id_row)
                    issuer_snapshot = build_financial_snapshot(issuer_facts)
                    portfolio_row = {"Company": issuer_name, "Selected annual period": issuer_snapshot.get("base_period") or "—"}
                    issuer_ticker = ticker_by_id.get(issuer_id_row, "")
                    for portfolio_model in ACTIVE_MODEL_LABELS:
                        suggested = pd.DataFrame(_parameter_rows(portfolio_model, 5, issuer_snapshot))
                        suggested_assumptions, _, _ = _parse_editor(portfolio_model, suggested, 5)
                        portfolio_result = calculate_dcf(portfolio_model, issuer_snapshot, suggested_assumptions)
                        portfolio_row[ACTIVE_MODEL_LABELS[portfolio_model]] = (
                            f"${portfolio_result['value_per_share']:,.2f}"
                            if portfolio_result.get("status") == "calculated"
                            else "Blocked: " + "; ".join(portfolio_result.get("errors", [])[:2])
                        )
                    portfolio_rows.append(portfolio_row)
                calculated_fcfe = sum(1 for row in portfolio_rows if row[ACTIVE_MODEL_LABELS["fcfe_cost_equity"]].startswith("$"))
                calculated_owner = sum(1 for row in portfolio_rows if row[ACTIVE_MODEL_LABELS["owner_earnings"]].startswith("$"))
                coverage_cols = st.columns(2)
                coverage_cols[0].metric(
                    "FCFE per-share valuations",
                    f"{calculated_fcfe} / {len(portfolio_rows)}",
                    help="Companies with a calculated FCFE value per diluted share, using the current illustrative analyst starting assumptions."
                )
                coverage_cols[1].metric(
                    "Owner-earnings per-share valuations",
                    f"{calculated_owner} / {len(portfolio_rows)}",
                    help="Companies with a calculated owner-earnings value per diluted share, using the current illustrative analyst starting assumptions."
                )
                if portfolio_rows:
                    st.dataframe(portfolio_rows, use_container_width=True, hide_index=True)
                st.caption("This is a coverage audit, not a recommendation. Forecast and discount-rate assumptions are illustrative starting cases and must be reviewed before relying on any value. The 13 registry companies without resolved SEC CIKs are not included.")
            except Exception as coverage_error:
                st.warning(f"Portfolio coverage report could not be built: {coverage_error}")

    # Make valuation the first substantive section after company selection.
    # If a user has already calculated a model, show that exact saved-in-session
    # result. Otherwise calculate a clearly labelled public-data starting case.
    st.subheader("Your valuation")
    st.caption(
        "Dollar value per diluted share. Previously calculated results take priority; "
        "otherwise, Market Atlas estimates an illustrative starting case from public SEC history "
        "and explicitly labelled analyst assumptions."
    )
    top_results = st.session_state.get("dcf_comparison_results", {})
    preview_results = {}
    for model_id in ACTIVE_MODEL_LABELS:
        saved_item = top_results.get(model_id, {})
        saved_result = (
            saved_item.get("result", {})
            if saved_item.get("company") == selected_name
            and saved_item.get("entity_id") == entity_id
            else {}
        )
        if saved_result.get("status") == "calculated":
            preview_results[model_id] = (saved_result, "Calculated model")
        else:
            suggested_rows = _parameter_rows(model_id, 5, snapshot)
            suggested_frame = pd.DataFrame(suggested_rows)
            suggested_assumptions, _, _ = _parse_editor(
                model_id, suggested_frame, 5
            )
            preview_results[model_id] = (
                calculate_dcf(model_id, snapshot, suggested_assumptions),
                "Illustrative starting case",
            )

    # Cached market quote: at most one provider request per symbol per 15-minute window.
    st.markdown("**Current market price**")
    if ticker:
        @st.cache_data(ttl=900, show_spinner=False)
        def _cached_market_quote(symbol, finnhub_key, fmp_key):
            return _fetch_nasdaq_latest_quote(symbol, finnhub_key, fmp_key)

        finnhub_key = os.getenv("FINNHUB_API_KEY", "")
        fmp_key = os.getenv("FMP_API_KEY", "")
        try:
            finnhub_key = finnhub_key or str(st.secrets.get("FINNHUB_API_KEY", ""))
        except Exception:
            pass
        try:
            fmp_key = fmp_key or str(st.secrets.get("FMP_API_KEY", ""))
        except Exception:
            pass

        refresh_quote = st.button("Refresh market price", key="dcf_refresh_market_quote")
        if refresh_quote:
            _cached_market_quote.clear()
        try:
            market_quote = _cached_market_quote(ticker, finnhub_key, fmp_key)
            quote_col, quote_meta_col = st.columns([1, 3])
            with quote_col:
                st.metric("Latest reported sale", f"${market_quote['price']:,.2f}")
            with quote_meta_col:
                quote_time = market_quote.get("market_timestamp")
                if quote_time:
                    parsed_quote_time = datetime.fromisoformat(quote_time).astimezone()
                    age_seconds = max(0, (datetime.now(timezone.utc) - datetime.fromisoformat(quote_time)).total_seconds())
                    freshness = "Quote timestamp" if age_seconds <= 900 else "Last reported quote"
                    quote_time_label = parsed_quote_time.strftime("%b %d, %Y · %I:%M:%S %p %Z")
                else:
                    freshness = "Trade timestamp not supplied by provider"
                    quote_time_label = "Unavailable"
                status_label = "Provider marks real-time" if market_quote["is_realtime"] else "Real-time status not confirmed"
                retrieved = datetime.fromisoformat(market_quote["retrieved_at"]).astimezone().strftime("%b %d, %Y · %I:%M:%S %p %Z")
                st.caption(f"{ticker} · {freshness} · {status_label} · {market_quote['market_status']}")
                st.caption(f"Market timestamp: {quote_time_label} · Retrieved: {retrieved}")
                st.caption(f"Source: {market_quote['provider']} · Cached for up to 15 minutes; manual refresh available.")
        except Exception as quote_error:
            st.info(f"Current market price unavailable for {ticker}: {quote_error}")
    else:
        st.info("No market ticker is mapped for this company, so a current market price cannot be displayed.")

    # Use two equal-width columns, matching the two-column model-readiness layout.
    valuation_cols = st.columns(2)
    for valuation_col, model_id in zip(valuation_cols, ACTIVE_MODEL_LABELS):
        result, result_label = preview_results[model_id]
        with valuation_col:
            st.markdown(f"**{ACTIVE_MODEL_LABELS[model_id]}**")
            if result.get("status") == "calculated":
                st.metric(
                    "Implied value / share",
                    f"${result['value_per_share']:,.2f}",
                )
                st.caption(f"Equity value: ${result['equity_value']:,.0f}")
                if result.get("enterprise_value") is not None:
                    st.caption(f"Enterprise value: ${result['enterprise_value']:,.0f}")
                st.caption(result_label)
            else:
                st.metric("Implied value / share", "—")
                st.markdown(
                    '<div class="atlas-dcf-blocker">Needs inputs before a valuation can be calculated</div>',
                    unsafe_allow_html=True,
                )
                errors = result.get("errors") or ["Required public financial data is unavailable."]
                st.caption(" · ".join(errors[:3]))
                if len(errors) > 3:
                    st.caption(f"+ {len(errors) - 3} additional requirements; see the model tab below.")

    st.caption("Starting-case values are estimates, not recommendations. Review the assumptions and supporting SEC history before relying on a valuation.")
    if st.button("Refresh legacy SEC CSV dataset", key="dcf_refresh_sec"):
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

    st.subheader("Model data readiness")
    model_requirements = {
        "fcfe_cost_equity": ["revenue", "operating_cash_flow",
                             "capital_expenditures", "diluted_shares"],
        "owner_earnings": ["revenue", "operating_cash_flow",
                           "capital_expenditures", "diluted_shares"],
    }
    readiness_cols = st.columns(2)
    for readiness_col, model_id in zip(readiness_cols, ACTIVE_MODEL_LABELS):
        missing_inputs = [metric for metric in model_requirements[model_id]
                          if metric not in snapshot.get("metrics", {})]
        with readiness_col:
            if missing_inputs:
                st.warning(f"{len(missing_inputs)} required inputs missing")
                st.caption(", ".join(metric.replace("_", " ") for metric in missing_inputs))
            else:
                st.success("SEC base data available")
    st.caption("Both models use reported operating cash flow, which already incorporates non-cash add-backs and working-capital movements. FCFE includes net borrowing; owner earnings separately estimates maintenance capital expenditure.")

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
            "The eligibility diagnostic below shows whether SEC facts are missing, unclassified, "
            "or excluded by the annual-period / unit checks."
        )
        with st.expander("Why are no DCF metrics eligible?", expanded=True):
            st.write(f"Raw normalized SEC observations for this company: {snapshot.get('raw_fact_count', 0)}")
            st.write("Metric counts in the normalized dataset:")
            st.json(snapshot.get("raw_metric_counts", {}))
            st.write("Stored period classifications:")
            st.json(snapshot.get("period_class_counts", {}))
            if not sec_enabled_by_id.get(entity_id, False):
                st.info(
                    "A public-market ticker is mapped, but this issuer is not enabled for live SEC collection. "
                    "Market-data eligibility and SEC filing eligibility are tracked separately."
                )
            elif not company_facts:
                st.error("No SEC observations are stored for this company. Run the SEC refresh and verify the ticker/CIK mapping.")
            else:
                st.info("If facts exist but are unclassified, refresh the normalized financial dataset using the latest pipeline before recalculating.")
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
            "EBIT margin (%)": (100 * values.get("operating_income") / revenue if revenue and values.get("operating_income") is not None else None),
            "Net margin (%)": (100 * values.get("net_income") / revenue if revenue and values.get("net_income") is not None else None),
            "Capex / revenue (%)": (100 * values.get("capital_expenditures") / revenue if revenue and values.get("capital_expenditures") is not None else None),
            "D&A / revenue (%)": (100 * values.get("depreciation_and_amortization") / revenue if revenue and values.get("depreciation_and_amortization") is not None else None),
        })
    if historical_rows:
        st.subheader("Historical operating record")
        st.caption("Selected annual SEC observations. Ratios are calculated from values in the same fiscal period; use this history to ground forecasts, not as an automatic forecast.")
        st.dataframe(list(reversed(historical_rows[-6:])), use_container_width=True, hide_index=True)
    with st.expander("What the three valuation models mean"):
        for model_id, label in ACTIVE_MODEL_LABELS.items():
            st.markdown(f"**{label}**")
            st.write(MODEL_DESCRIPTIONS[model_id])
        st.caption("FCFE discounts cash flow available to equity holders at the cost of equity. Owner earnings is a separate equity-cash-flow framework that depends on an explicit maintenance-capex estimate.")

    st.divider()
    st.subheader("Two-model valuation comparison")
    st.caption(
        "Build each framework independently. Each model has its own cash-flow assumptions and discount-rate requirements. "
        "Calculate one, two, or all three; completed valuations remain visible together."
    )
    years = st.selectbox("Explicit forecast horizon", [5, 7, 10], index=0, key="dcf_horizon")
    comparison_results = st.session_state.setdefault("dcf_comparison_results", {})
    model_tabs = st.tabs([ACTIVE_MODEL_LABELS[key] for key in ACTIVE_MODEL_LABELS])
    for tab, model in zip(model_tabs, ACTIVE_MODEL_LABELS):
        with tab:
            st.write(MODEL_DESCRIPTIONS[model])
            rows = _parameter_rows(model, years, snapshot)
            st.markdown("**Forecast and valuation assumptions**")
            st.caption(
                "The editor starts with model-specific suggestions: historical SEC ratios where available, "
                "plus clearly labeled analyst placeholders where public filings cannot supply a forecast. "
                "Rates are percentages (12.5 means 12.5%). Review every suggestion; replace placeholders with "
                "your own sourced inputs or documented analyst judgment before calculating."
            )
            editor_frame = pd.DataFrame(rows)
            edited = st.data_editor(
                editor_frame, hide_index=True, use_container_width=True, num_rows="fixed",
                disabled=["Key", "Parameter", "Year", "Unit"],
                column_order=["Parameter", "Year", "Value", "Unit", "Source name", "Source URL", "Source date", "Rationale"],
                key=f"dcf_assumptions_{entity_id}_{model}_{years}",
            )
            assumptions, assumption_sources, metadata_errors = _parse_editor(model, edited, years)
            if st.button("Calculate " + ACTIVE_MODEL_LABELS[model], type="primary", key=f"dcf_calculate_{model}"):
                if metadata_errors:
                    st.error("Assumption provenance needs attention:\\n- " + "\\n- ".join(metadata_errors))
                else:
                    result = calculate_dcf(model, snapshot, assumptions)
                    comparison_results[model] = {
                        "company": selected_name, "entity_id": entity_id, "ticker": ticker,
                        "model": model, "assumptions": assumptions,
                        "assumption_sources": assumption_sources, "result": result,
                    }
                    st.session_state["dcf_comparison_results"] = comparison_results
                    st.rerun()

            current = comparison_results.get(model, {})
            matches_current = (
                current.get("company") == selected_name and current.get("entity_id") == entity_id
            )
            if matches_current:
                result = current.get("result", {})
                if result.get("status") != "calculated":
                    st.error("This model cannot calculate yet:")
                    for error in result.get("errors", []):
                        st.write("• " + error)
                else:
                    st.metric("Implied value per diluted share", f"${result['value_per_share']:,.2f}")
                    st.caption(
                        f"Equity value: ${result['equity_value']:,.0f} · "
                        f"{result['discount_rate_label']}: {result['discount_rate']:.2%} · "
                        f"Terminal growth: {result['terminal_growth']:.2%}"
                    )
                    with st.expander("Forecast, sensitivity and calculation trace"):
                        st.dataframe(result["forecast"], use_container_width=True, hide_index=True)
                        st.dataframe(build_sensitivity_table(result), use_container_width=True, hide_index=True)
                        st.dataframe(result["calculation_trace"], use_container_width=True, hide_index=True)
                        st.write(result["valuation_basis"])
                    with st.expander("SEC source facts used"):
                        used_ids = set(result.get("source_fact_ids", []))
                        for metric, fact_item in snapshot.get("metrics", {}).items():
                            if fact_item.get("fact_id") not in used_ids:
                                continue
                            st.markdown(f"**{metric.replace('_', ' ').title()}** · {fact_item['value']:,.2f} {fact_item['unit']}")
                            st.caption(f"Fact {fact_item['fact_id']} · {fact_item['form']} filed {fact_item['filed']} · {fact_item.get('taxonomy_tag', '')}")
                            if fact_item.get("source_url", "").startswith(("https://", "http://")):
                                st.markdown(f"[Open SEC filing]({fact_item['source_url']})")
                    if st.button("Save this valuation and its inputs", key=f"dcf_save_{model}"):
                        try:
                            saved = save_valuation_run(
                                data_dir / "dcf_valuation_runs.csv", selected_name, entity_id,
                                ticker, result, current["assumptions"], current["assumption_sources"],
                            )
                            count = save_model_inputs(
                                data_dir / "dcf_model_inputs.csv", selected_name, entity_id,
                                model, saved["run_id"], current["assumptions"], current["assumption_sources"],
                            )
                            st.success(f"Saved valuation run {saved['run_id']} and {count} model inputs.")
                        except Exception as save_error:
                            st.error(f"Could not save valuation: {save_error}")

    st.caption("Compare per-share values only after reviewing model-specific assumptions and cash-flow definitions.")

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