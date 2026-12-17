# Market Atlas DCF methodology

## Purpose and scope

The DCF workspace is an analytical valuation tool for tracked public companies. It is not a price target service or investment recommendation. A valuation is calculated only when the required historical SEC facts and explicitly sourced assumptions are present.

All financial facts are stored in USD or shares as reported. Market Atlas does not convert currencies. The initial SEC collector uses the SEC Company Facts API and selected US-GAAP / DEI taxonomy tags; issuer coverage varies, especially for foreign private issuers and companies that use custom tags.

## Historical data controls

- Raw SEC observations remain in `company_facts.csv`.
- `financial_facts_normalized.csv` retains reported facts, filing accessions, taxonomy tags, source URLs, duplicate/conflict flags, and derived standalone quarters.
- DCF base-period flow inputs are selected annual observations, not YTD or quarterly values.
- Balance-sheet facts and common shares outstanding are treated as point-in-time observations.
- A selected observation must be both `selected_for_analysis` and `analysis_eligible`.
- The original SEC capex sign is retained. The DCF view converts capital expenditure to a positive spend amount and subtracts it once in cash-flow formulas.
- No missing observation is silently converted to zero. Required data gaps block the model.
- Every used SEC fact ID is stored with the valuation run.

The DCF interface also displays multiple annual observations where available so assumptions can be compared with reported historical trends.

## Model 1: Unlevered FCFF discounted at WACC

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

- The current share price must have a source URL and source date.
- Common shares outstanding are acquired from the SEC DEI taxonomy and used for market capitalization.
- Diluted weighted-average shares are used for per-share valuation.
- Debt is the sum of collected short-term debt, current long-term debt, and non-current long-term debt components. If a required component is not reported, WACC is blocked rather than assuming it is zero.
- Preferred equity is included in the WACC capital weights when non-zero; a sourced preferred cost of capital is then required. If no preferred equity exists, explicitly enter zero and explain the basis.
- The Year 1 forecast cash tax rate is used for the debt tax shield.
- Pre-tax cost of debt, risk-free rate, beta, equity risk premium, and share price are explicit, individually sourced assumptions.

## Model 2: Levered FCFE discounted at cost of equity

```
FCFE = net income attributable to common shareholders
       + depreciation and amortization
       − capital expenditure
       − change in net working capital
       + net borrowing
Equity value = PV(explicit FCFE) + PV(terminal value)
Value per share = Equity value / diluted weighted-average shares
```

FCFE is discounted at CAPM cost of equity. It is already an equity cash flow, so Market Atlas does not subtract debt again or add cash in a second equity bridge.

## Model 3: Owner earnings discounted at cost of equity

```
Maintenance capex = total capital expenditure × analyst-estimated maintenance share
Owner earnings = net income attributable to common shareholders
                + depreciation and amortization
                − maintenance capex
                − change in net working capital
Equity value = PV(explicit owner earnings) + PV(terminal value)
Value per share = Equity value / diluted weighted-average shares
```

Maintenance capex is not directly observable in the standard SEC cash-flow tags collected here. The maintenance share is therefore an explicit analyst estimate with its own rationale and provenance. This model must not be interpreted as though Market Atlas has separated maintenance and growth capex from reported statements.

## Forecast assumptions and terminal value

Forecast inputs are entered separately for each forecast year. Rates are entered as percentages in the interface and stored as decimal fractions. The change in net working capital is modeled as:

```
Change in NWC = (current-year revenue − prior-year revenue)
                × incremental NWC / incremental revenue
```

Terminal value uses the Gordon growth formula. The perpetual growth rate must be lower than the relevant discount rate. The terminal-year cash flow must be positive. A sensitivity table shows the same forecast under changes in discount rate and terminal growth; it is not a substitute for reviewing the assumptions.

## Provenance database

Each saved run creates an immutable row in `dcf_valuation_runs.csv` containing:
- company, ticker, model, base period, methodology version and timestamp;
- the complete assumption snapshot and each assumption's source metadata;
- SEC fact IDs used by the calculation;
- the forecast, discount-rate build-up, valuation bridge and output values.

Each numeric assumption is also stored as an individual row in `dcf_model_inputs.csv`, linked to its valuation run ID and including source name, source URL, source date and rationale. These files are created on first save and are local project data.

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

From the DCF Valuation page, use **Refresh SEC financial data for all mapped companies** to run the SEC-only collection pass. This updates raw company facts and the normalized analytical file. No paid market-data API is required.

To run the app locally:

```bash
python -m streamlit run app.py --server.headless true
```
