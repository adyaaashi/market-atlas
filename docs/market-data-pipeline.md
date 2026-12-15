# Market Atlas market-data pipeline

## Collection sources
- GDELT: broad news discovery across tracked companies, queried in small batches with bounded retries and request pacing for HTTP 429/5xx responses.
- SEC EDGAR: filing metadata and selected standardized XBRL facts (revenue, net income, assets, cash, operating income, and R&D where reported).
- Official RSS feeds: the configured company and technology feeds.

## SEC issuer crosswalk and access
The entity-to-ticker/CIK mapping is in `company_tickers.csv`. The collector uses this local crosswalk and the SEC's `data.sec.gov` submissions and company-facts endpoints.

Set `SEC_USER_AGENT` to an identifying application string with a monitored contact email when making SEC requests. Do not commit a personal contact address to the repository.

## Financial data layers
The collector preserves two separate datasets:

- `company_facts.csv`: immutable filing-level observations as collected, including accession, filing date, form, reporting dates, units, and SEC source URL.
- `financial_facts_normalized.csv`: analytical view generated from the raw observations. It adds period classification, duplicate-group metadata, conflict flags, analysis eligibility, and derived standalone quarters.

### Period treatment
- Revenue, net income, operating income, and R&D are duration-based flow metrics.
- Cash and total assets are point-in-time balance-sheet metrics; their reporting date is `period_end`, and a missing `period_start` is expected.
- Duration observations are classified as quarter, six-month YTD, nine-month YTD, annual, or other/unknown duration.
- Standalone Q2/Q3/Q4 values are derived by subtracting adjacent cumulative observations from the same company, metric, unit, and fiscal-period start. The raw YTD and annual observations remain available.
- A derived value retains the source accession and URL from the current cumulative filing and records the fact IDs used in its derivation.

### Duplicate and restatement handling
Observations are grouped by company, metric, unit, and exact reporting period (or instant for point-in-time metrics). Every observation is retained. The latest-filed observation is selected for the analytical view, while differing values are flagged as conflicting reports. This is a deterministic latest-filed policy, not a claim that every difference is a formal restatement; amended filings, comparative disclosures, and XBRL tagging differences require review.

### Analytical safeguards
- Only selected, numeric quarter, annual, and point-in-time observations are marked directly eligible for analysis. YTD observations are preserved but are not treated as standalone quarters.
- Derived quarters are explicitly marked and retain a derivation method.
- Values are not converted between currencies or scales. Current collection requests USD units only; any future mixed-unit support must add explicit unit normalization.
- Comparisons should match metric, unit, period class, and reporting dates. Point-in-time facts should be compared by reporting date, not duration.

## Other outputs
- `collected_documents.csv`: normalized documents, publisher/date/URL, matched companies, filtering decisions and scores.
- `intelligence_signals.csv`: reviewable event signals, explicitly marked Needs review.
- `collection_runs.csv`: per-source success/failure and accepted/rejected counts.

Event signals are research leads, not independently verified facts or direct company relationships. No direct relationship is inferred merely because two companies occur in one article.

## Run
```bash
python data/market_data_pipeline.py --max-companies 30 --max-articles 100
```
Use `--skip-sec` to test news collectors alone. SEC and GDELT failures are logged per source and do not stop remaining collectors.

## Known limitations
SEC facts cover mapped public issuers only; private companies and some foreign issuers lack equivalent coverage. GDELT is a discovery index and may omit publishers or snippets. The normalizer does not yet perform currency conversion, scale conversion, comprehensive fiscal-calendar reconciliation, or formal restatement adjudication. Scheduling remains deferred until live collection is reliable.
