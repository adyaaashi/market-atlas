# Market Atlas market-data pipeline

## Collection sources
- GDELT: broad news discovery across tracked companies, queried in small batches with bounded retries and request pacing for HTTP 429/5xx responses.
- SEC EDGAR: filing metadata and selected standardized XBRL facts (revenue, net income, assets, cash, operating income, and R&D where reported).
- Official company and technology RSS feeds.
- Official market-context RSS feeds: Federal Reserve press releases and monetary policy, EIA energy reporting and press releases, ECB press releases, and BLS statistical releases. These are marked market-context sources and may be retained as review-only documents without a tracked-company mention.



## Market-context documents and sector review leads

Sources with coverage_scope=market_context are allowed to retain a document without a tracked-company match. Such a document remains needs_review and receives no company entity ID. Company-scoped sources retain the stricter rule: a document without a tracked-company match is rejected.

Unassigned context documents are compared with the curated keyword lists in subsectors.csv. Matching terms can create context_only_review events attached to sector nodes, including macro/financial conditions and trade/industrial policy. The event stores the matched terms and source URL. These are sector-relevance leads only: they do not establish company exposure, causation, financial impact, or a company-to-company relationship.

The News Monitor labels these records as market context. Sector View separates context-only review leads from company-linked events. Unmatched context documents remain available in the News Monitor but are not forced into a sector.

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


## Relationship discovery

`data/discover_relationships.py` consumes collected article headlines and summaries. It does not infer a direct relationship from co-mentions. Each candidate must have two tracked company mentions and a relationship-specific trigger in the same sentence and evidence region.

The rule engine is in `data/relationship_algorithms.py` and uses separate extraction, direction, and review-score rules for:
- acquisition
- strategic partnership
- investment
- manufacturing or supply
- compute or cloud hosting
- customer or deployment
- technology integration
- research collaboration
- licensing
- competition

Directed types preserve actor/recipient roles where the sentence structure supports them. Collaboration, integration, and competition are represented as undirected/undetermined pairs. Ambiguous roles remain explicitly undetermined rather than being guessed. Negated claims are excluded; uncertain and planned claims remain review candidates with lower review priority. Evidence excerpts, source URLs, dates, publisher domains, and corroborating articles remain attached to each candidate.

The 0-100 score is a type-specific review-priority score, not a probability or verification rating. Publisher quality, recency, language strength, context, role clarity, and independent corroboration are separate score components. Company-owned announcements are primary sources, not independent corroboration. All candidates remain marked Needs review.

### Data collection coverage and limits
- RSS ingestion is capped per feed per run and sorts newest entries first.
- GDELT requests use smaller company batches and longer pacing to reduce rate-limit pressure; GDELT remains a discovery source, not a complete news archive.
- SEC XBRL observations from distinct filings are retained separately so amended or comparative filings can be compared by the normalization layer.
- Selected XBRL metric coverage is currently limited to revenue, net income, total assets, cash, operating income, and R&D. It does not represent a complete set of company financial statements.
- Independent technology publishers supplement official company feeds. Their RSS availability and publisher coverage can change.

## Run
```bash
python data/market_data_pipeline.py --max-companies 30 --max-articles 100
```

To test only the new macro/market-context feeds without collecting SEC filings or querying GDELT:

```bash
python data/market_data_pipeline.py --source-ids S014,S015,S016,S017,S018,S019 --max-articles 100
```
Use `--skip-sec` to test news collectors alone. Use `--source-ids` to restrict a run to selected enabled feeds. SEC and GDELT failures are logged per source and do not stop remaining collectors.

## Known limitations
SEC facts cover mapped public issuers only; private companies and some foreign issuers lack equivalent coverage. GDELT is a discovery index and may omit publishers or snippets. The normalizer does not yet perform currency conversion, scale conversion, comprehensive fiscal-calendar reconciliation, or formal restatement adjudication. Scheduling remains deferred until live collection is reliable.


## Expanded discovery coverage

The GDELT discovery collector now searches a rolling 30-day window and requests
up to 100 results per company batch by default. Company batches contain up to ten
tracked issuers, and the default pipeline scope includes all registered company
entities rather than stopping after the first thirty. GDELT is a discovery
index: it is not a complete news archive, and its results still pass through
document filtering, URL deduplication, and evidence review.

SEC collection continues to retain filing metadata for supported recent forms.
In addition to annual reports, the narrative-text archive now includes a
bounded recent sample of quarterly reports and material-event filings
(10-Q, 8-K, and 6-K), subject to per-form limits. This broadens the evidence
available to relationship discovery without downloading every historical
filing on every run.
