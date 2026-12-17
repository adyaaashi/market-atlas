# Market Atlas DCF methodology

## Purpose and scope

The DCF workspace is an analytical valuation tool for tracked public companies. It is not a price target service or investment recommendation. A valuation is calculated only when the required historical SEC facts and explicitly sourced assumptions are present.

All financial facts are stored in USD or shares as reported. Market Atlas does not convert currencies. The initial SEC collector uses the SEC Company Facts API and selected US-GAAP / DEI taxonomy tags; issuer coverage varies, especially for foreign private issuers and companies that use custom tags.

**Current interface status:** The DCF page currently exposes two models: FCFE discounted at cost of equity and owner earnings discounted at cost of equity. The FCFF/WACC section below documents a retained legacy engine path; it is not selectable in the current interface. Market Atlas intentionally does not retrieve or display a current market price in DCF, so the legacy FCFF/WACC path is not presented as an available valuation workflow.

## Historical data controls

- Raw SEC Company Facts observations and filing-level Inline XBRL facts are archived in the dedicated SQLite financial database; source filing metadata and cached artifacts are retained separately.
- Normalized facts link back to raw fact IDs, accession numbers, taxonomy concepts, source URLs, periods, units, and transformation notes. Fact selections retain rejected alternatives and selection reasons.
- Derived standalone quarters retain the IDs of their source observations and the derivation method/version.
- DCF base-period flow inputs are selected annual observations, not YTD or quarterly values.
- Balance-sheet facts and common shares outstanding are treated as point-in-time observations.
- A selected observation must be both `selected_for_analysis` and `analysis_eligible`.
- The original SEC capex sign is retained. The DCF view converts capital expenditure to a positive spend amount and subtracts it once in cash-flow formulas.
- No missing observation is silently converted to zero. Required data gaps block the model.
- Every used SEC fact ID is stored with the valuation run.

The DCF interface also displays multiple annual observations where available so assumptions can be compared with reported historical trends.

## Legacy engine model (not currently selectable): Unlevered FCFF discounted at WACC

Annual unlevered free cash flow:

```
FCFF = EBIT × (1 − cash tax rate)
       + depreciation and amortization
       − capital expenditure
       − change in net working capital
```

Enterprise value:

```
PV(explicit FCFF) = Σ FCFF_t / (1 + WACC)^t
Terminal value = FCFF_n × (1 + g) / (WACC − g)
Enterprise value = PV(explicit FCFF) + PV(terminal value)
```

Equity bridge:

```
Equity value = Enterprise value
             + cash and cash equivalents
             − short-term debt
             − current long-term debt
             − non-current long-term debt
             − non-controlling interest
             − preferred equity
             − other senior claims
Value per share = Equity value / diluted weighted-average shares
```

The three equity-bridge adjustments not directly modeled from SEC facts must be entered explicitly, with a source or an analyst rationale. Entering zero is a deliberate assertion, not an automatic default.

### CAPM and WACC

```
Cost of equity (Ke) = risk-free rate + levered beta × equity risk premium
Market equity value = current share price × current common shares outstanding
WACC = E/(E+D+P) × Ke
     + D/(E+D+P) × Kd × (1 − tax rate)
     + P/(E+D+P) × Kp
```

- The legacy FCFF/WACC engine path would require a current share price with a source URL and source date; the current DCF interface does not collect this input and does not expose this model.
- Common shares outstanding are acquired from the SEC DEI taxonomy and used for market capitalization.
- Diluted weighted-average shares are used for per-share valuation.
- Debt is the sum of collected short-term debt, current long-term debt, and non-current long-term debt components. If a required component is not reported, WACC is blocked rather than assuming it is zero.
- Preferred equity is included in the WACC capital weights when non-zero; a sourced preferred cost of capital is then required. If no preferred equity exists, explicitly enter zero and explain the basis.
- The Year 1 forecast cash tax rate is used for the debt tax shield.
- For the legacy FCFF/WACC path, pre-tax cost of debt, risk-free rate, beta, equity risk premium, and share price are explicit, individually sourced assumptions. This path is not available in the current interface.

## Model 2: Levered FCFE discounted at cost of equity

Market Atlas currently estimates FCFE from cash flow from operations (CFO):

```
FCFE = cash flow from operations − capital expenditure + net borrowing
Equity value = Σ FCFE_t / (1 + Ke)^t + PV(terminal value)
Value per share = Equity value / diluted weighted-average shares
```

CFO already incorporates the reported non-cash adjustments, operating working-capital movements, income taxes, and interest classification used by the issuer. Therefore this implementation does **not** add D&A back or subtract a separate change in NWC again. Net borrowing is an explicit forecast assumption. FCFE is an equity cash flow, so Market Atlas does not subtract debt again or add cash in a second equity bridge.

**Classification caveat:** cash-flow statement classification of interest paid can differ across accounting frameworks and issuers. Review the filing's cash-flow classification before comparing FCFE across US-GAAP and IFRS reporters.

## Model 3: Owner earnings discounted at cost of equity

Market Atlas currently uses a cash-flow-based owner-earnings proxy:

```
Maintenance capex = total capital expenditure × analyst-estimated maintenance share
Owner earnings = cash flow from operations − maintenance capex
Equity value = Σ Owner earnings_t / (1 + Ke)^t + PV(terminal value)
Value per share = Equity value / diluted weighted-average shares
```

CFO already includes non-cash adjustments and operating working-capital movements, so this implementation does not add D&A back or subtract a separate change in NWC. Maintenance capex is not directly observable in standard SEC cash-flow tags. Its share of total capex is an explicit analyst estimate with its own rationale and provenance; it must not be presented as a reported fact.

## Forecast assumptions and terminal value

Forecast inputs are entered separately for each forecast year. Rates are entered as percentages in the interface and stored as decimal fractions. For the FCFF model only, the change in net working capital is modeled as:

```
Change in NWC = (current-year revenue − prior-year revenue)
                × incremental NWC / incremental revenue
```

FCFE and owner earnings use CFO, which already reflects working-capital movements; no additional NWC deduction is applied in those models.

Terminal value uses the Gordon growth formula. The perpetual growth rate must be lower than the relevant discount rate. The terminal-year cash flow must be positive. A sensitivity table shows the same forecast under changes in discount rate and terminal growth; it is not a substitute for reviewing the assumptions.

## Provenance database

The dedicated SQLite archive is the authoritative store for SEC issuer, filing, raw-fact, normalized-fact, selection, alternative, derived-fact, quality-check, refresh-run, and review-queue records. Every selected normalized fact links to its raw source fact and filing where available. A transformation or derivation must retain its method and source IDs.

Saved valuation runs additionally record the company, model, base period, methodology version, timestamp, assumptions and their source metadata, fact IDs used, forecast, discount-rate build-up, equity bridge, and outputs. The interface should expose the source filing and transformation trail for every historical input. Analyst assumptions must remain visibly distinct from reported or derived financial facts.

## Known limitations

- The first collector maps selected SEC US-GAAP and DEI tags. Custom taxonomy extensions, IFRS facts, unusual issuer presentations, and facts reported only in other units may be missing.
- SEC tag selection uses a maintained priority list. An analyst should inspect the taxonomy tag, filing form, period and original filing before relying on a fact.
- The first release uses annual reported flows for the DCF base period; it does not automatically blend quarterly and annual facts into TTM values.
- Cash and debt observations can be dated differently from the annual flow base period. The dates are shown in the input audit and should be reviewed.
- FCFF equity bridge adjustments for non-controlling interest, preferred equity and other senior claims are manual, sourced inputs.
- CAPM and WACC are estimates. Beta horizon, benchmark, risk-free tenor, equity risk premium methodology and debt pricing source should be documented in the assumption rationale.
- The cost-of-debt tax shield uses the Year 1 forecast tax rate.
- The working-capital forecast is a revenue-based assumption, not a detailed operating working-capital schedule.
- Owner earnings maintenance capex is an analyst estimate.
- The models do not yet separately model stock-based compensation dilution, leases outside collected debt tags, pension deficits, minority-interest distributions, or mid-year discounting.
- A single DCF point estimate is not a certainty interval. Use the sensitivity analysis and compare model frameworks.

## Refresh and run

From the DCF Valuation page, use **Build / refresh complete SEC financial archive** to run the dedicated filing-history and Company Facts archive refresh. This is a separate operation from the legacy CSV refresh control. Do not run either refresh merely to open the application; SEC collection can take several minutes and should be intentional. No paid market-data API is required.

To run the app locally:

```bash
python -m streamlit run app.py --server.headless true
```

## Dedicated DCF financial-data architecture (implemented foundation and remaining controls)

The DCF collector is implemented as an independent financial-data subsystem. It does not depend on the general Market Atlas news/event pipeline. Its purpose is to preserve available filing records and raw observations first, then produce an auditable analytical layer for valuation. The architecture is a foundation, not a guarantee that every issuer's filings or every financial concept has been resolved.

### Design principles

1. **Filing completeness before metric selection.** Discover every available annual and quarterly filing for each mapped issuer, including 10-K, 10-Q, 20-F, 40-F and applicable 6-K filings. Keep filing metadata and accession identifiers even when no usable metric is extracted.
2. **Immutable source archive.** Preserve SEC filing metadata, filing URLs, accession numbers, filing dates, report periods, forms, and downloaded source artifacts/checksums. Do not overwrite a prior filing when a company amends or restates a report.
3. **Raw facts are never discarded.** Retain all relevant companyfacts observations and inline-XBRL facts, including custom taxonomy concepts, units, dimensions, contexts, start/end dates, frame, form, filed date, accession, and source location.
4. **Normalize separately from extraction.** Map reported concepts to canonical financial metrics in a versioned taxonomy map. Preserve the original concept and reported value alongside any normalized value.
5. **Make selection explainable.** Every selected DCF observation must identify the source filing, accession, taxonomy concept, context, period, unit, selection rule, and any transformation. Rejected alternatives must remain inspectable with a reason.
6. **Never hide a gap.** Distinguish not reported, not collected, unsupported tag, ambiguous context, unit mismatch, period mismatch, conflicting facts, and extraction failure. Never silently replace missing data with zero.
7. **Support multiple issuers.** Prefer standard US-GAAP concepts, but support issuer-specific extensions and IFRS concepts through explicit mapping and filing-level validation.

### Proposed storage layers

| Layer | Suggested store | Purpose |
|---|---|---|
| Issuer registry | `dcf_issuers` | CIK, ticker history, legal name, fiscal year-end, exchange, reporting basis |
| Filing catalog | `dcf_filings` | One record per accession/form/report period, filing URL, acceptance/filed dates, amendment status, retrieval status |
| Filing artifacts | `dcf_filing_artifacts` | Cached filing/XBRL artifact path, checksum, media type, retrieval timestamp |
| Raw XBRL facts | `dcf_raw_facts` | Unmodified observations with concept, taxonomy, context, dimensions, unit, value, accession and source |
| Concept map | `dcf_metric_concepts` | Versioned mapping from taxonomy concepts to canonical DCF metrics, including issuer-specific overrides |
| Normalized facts | `dcf_normalized_facts` | Canonical metric, normalized value/unit, period class, fiscal period, source-fact link and transformation |
| Fact decisions | `dcf_fact_selections` | Selected fact plus rejected alternatives, rule version and reason |
| Quality checks | `dcf_data_quality_checks` | Coverage, conflicts, missing metrics, period alignment and extraction diagnostics |
| Valuation runs | Existing run tables, migrated to relational records | Immutable assumptions, fact IDs, methodology version and outputs |

SQLite is the initial recommended database: it is local, free, transactional, queryable, and suitable for the current single-user Streamlit deployment. CSV exports can remain available for inspection, but should no longer be the authoritative store for the DCF subsystem.

### Acquisition and normalization pipeline

1. **Issuer resolution:** validate CIK, current ticker, historical tickers, legal name, fiscal year-end, and reporting basis against SEC issuer data.
2. **Filing discovery:** ingest the SEC submissions history and paginate older filing records so the archive is not limited to the latest response window.
3. **Filing retrieval:** record every relevant filing; retrieve filing index/XBRL artifacts with SEC-compliant request headers, retry/backoff, caching, and checksums.
4. **Fact extraction:** ingest Company Facts as a broad source, then parse filing-level Inline XBRL to recover issuer extensions, dimensions, contexts, and facts that Company Facts does not expose cleanly.
5. **Concept resolution:** map standard and custom concepts to canonical metrics using a versioned concept dictionary. Store unmapped concepts for review instead of dropping them.
6. **Context resolution:** distinguish annual, quarterly, year-to-date, instant, segment, and comparative contexts. Exclude segment facts from consolidated company totals unless explicitly requested.
7. **Period construction:** derive standalone quarters from YTD observations only when periods and contexts reconcile. Preserve the reported YTD fact and link the derived quarter to both source observations.
8. **Duplicate/conflict resolution:** compare accession, form, filing date, context, dimensions, unit, and amendment status. Preserve conflicting observations; select one only through a documented rule.
9. **Metric coverage:** generate a per-company, per-fiscal-year matrix for core DCF inputs and disclose the reason for every missing cell.
10. **Valuation interface:** consume only selected normalized facts, but allow analysts to inspect the raw fact, source filing, alternatives, and transformation trail.

### Core coverage target

For each issuer and fiscal year, test for at least: revenue; operating income/EBIT; pretax income; income tax expense; net income attributable to common; depreciation and amortization; capital expenditures; operating cash flow; cash and equivalents; current assets and liabilities; short-term borrowings; current and non-current long-term debt; diluted weighted-average shares; and common shares outstanding. Not every metric is required by every valuation model, but each should have an explicit availability status and provenance.

### Validation gates

- Alphabet and Apple become mandatory end-to-end regression issuers, not one-off manual checks.
- Tests assert that known annual filing facts are extracted from real SEC fixtures, mapped to canonical metrics, aligned to the correct fiscal year, and selected over incompatible contexts.
- Tests cover custom tags, amended filings, 10-K/A, duplicate facts, quarterly/YTD conversion, segment dimensions, unit scaling, negative capex signs, and conflicting comparative facts.
- A coverage report must show filing count, years covered, core-metric coverage, unmapped concepts, conflicts, and last successful refresh for every issuer.
- No PR is considered complete until automated tests pass and the DCF page has been visually inspected.

### Migration and rollout

The new database is additive at first. Existing CSVs remain untouched as a rollback source. A migration imports current raw/normalized facts and valuation history, marks legacy records with their origin, then performs a fresh SEC backfill. The DCF UI switches to the new repository only after parity checks pass. The old CSV path is removed only after the database reproduces existing valuation inputs and audit trails.

## Implemented SEC archive integration

The dedicated archive is implemented in `data/dcf_sec_pipeline.py` and persists to `data/dcf/financial_data.sqlite`.

### Scope and retention

- The issuer universe is every `Company` entity in `data/entities.csv`, not only companies whose ticker mapping is currently enabled.
- The SEC's official submissions history is expanded through the older-submissions JSON files. Filing metadata is retained for the full available history.
- The SEC Company Facts response is archived as a source artifact and all returned observations are retained in `dcf_raw_facts`, including observations older than the 10-year DCF analysis window.
- The initial DCF normalized/selected analysis window is 10 years. The window is configurable independently of raw filing/fact retention.
- Primary filing documents for financial forms are downloaded and parsed for the 10-year window. The filing catalog retains older filing metadata as well.
- Forms include 10-K/10-Q and amendments, 20-F/40-F, 6-K, and relevant 8-K / registration statements in the filing catalog.

### Extraction and normalization

- Standard US-GAAP tags use a versioned concept dictionary with explicit priority.
- IFRS and issuer-extension concepts are checked against conservative concept-name patterns. High-confidence matches can be normalized; ambiguous or unmapped financial-looking concepts are sent to `dcf_review_queue`.
- Filing-level Inline XBRL parsing supplements Company Facts and captures issuer extension facts, contexts, units, and dimensions from primary filing documents.
- Segment/dimensional observations are preserved as raw facts but are not automatically selected as consolidated DCF inputs.
- Annual flows and point-in-time balances are classified separately. Source values, signs, units and filing provenance remain attached to raw facts.
- A deterministic selection layer prioritizes consolidated observations, audited annual filing forms, filing-level Inline XBRL provenance, concept-map priority and latest filing date. Alternatives are retained with reasons in `dcf_fact_selection_candidates`.
- The DCF page reads selected SQLite observations when available and falls back to the existing CSV dataset only when no selected SQLite facts exist for the issuer.

### Automatic investigation and review

- Missing CIKs are checked against the SEC's official ticker directory before being added to `dcf_issuer_resolution_queue`.
- Unmapped financial-looking concepts are recorded in `dcf_review_queue`.
- Issuer refresh errors are recorded in `dcf_quality_checks`; a run summary is saved in `dcf_refresh_runs`.
- The DCF page's SEC financial archive expander displays database counts and open issuer/concept review items.

### Running the archive

Set a real SEC contact string in the Codespaces terminal before refreshing:

```bash
export SEC_USER_AGENT="Market Atlas Research your-real-email@example.com"
python -m data.dcf_sec_pipeline --analysis-years 10
```

Do not commit personal contact details or SEC credentials into the repository. SEC acquisition observes request-rate limits and retries transient failures.

### Current implementation boundaries

- The archive is additive; legacy CSV datasets are not deleted.
- The DCF input adapter uses the selected SQLite fact history when present, but the legacy CSV refresh remains available as a fallback.
- The Inline XBRL parser is intentionally conservative. Complex continuation chains, numeric transformations beyond scale/sign, fractions, typed dimensions, and taxonomy-label linkbases require further coverage and regression fixtures.
- The selection engine is deterministic, not a claim that every selected fact is economically correct. Reconciliation checks and human review remain necessary before treating ambiguous facts as verified.
- Automated test execution and a full live SEC refresh across the issuer universe are still required before merging.
