# Market Atlas market-data pipeline

## Real collection sources
- GDELT: broad news discovery across tracked companies, queried in small batches with bounded retries and request pacing for HTTP 429/5xx responses.
- SEC EDGAR: filing metadata and selected standardized XBRL facts (revenue, net income, assets, cash, operating income, and R&D where reported).
- Official RSS feeds: the eight configured company and technology feeds.

## SEC issuer crosswalk and access
The entity-to-ticker/CIK mapping is in `company_tickers.csv`. The collector uses this local crosswalk and the SEC's `data.sec.gov` submissions and company-facts endpoints; it no longer depends on downloading `www.sec.gov/files/company_tickers.json`, which can return HTTP 403 from hosted development environments.

Before running SEC collection at scale, set `SEC_USER_AGENT` to an identifying application string that includes a monitored contact email, as requested by SEC developer guidance. For example, in the Codespaces terminal:

```bash
export SEC_USER_AGENT="MarketAtlas/0.2 contact: your-project-contact@example.com"
```

Use an address you control; do not commit it to the repository. Some non-US issuers do not have a mapped SEC CIK or do not report the selected US-GAAP tags, so they are intentionally skipped rather than assigned guessed identifiers.

## Output datasets
- `collected_documents.csv`: normalized documents, publisher/date/URL, matched companies, filtering decisions and scores.
- `company_facts.csv`: reported financial facts with metric, value, unit, reporting period, filing date, accession and SEC source URL.
- `intelligence_signals.csv`: reviewable event signals, explicitly marked Needs review.
- `collection_runs.csv`: per-source success/failure and accepted/rejected counts.

The pipeline does not overwrite `news_inbox.csv` or change the existing relationship engine.

## Filtering and conclusions
Each document is checked for a title, valid URL, language, tracked-company match, duplicate URL and age. It receives source-quality and relevance scores. These are triage heuristics, not probabilities.

Event signals preserve the original title, excerpt, publisher, date and URL. They are signals, not independently verified facts or direct company relationships. No direct relationship is inferred merely because two companies occur in one article.

## Run
```bash
python data/market_data_pipeline.py --max-companies 30 --max-articles 100
```
Use `--skip-sec` to test news collectors alone. SEC and GDELT failures are logged per source and do not stop the remaining collectors.

## Limitations
SEC facts cover mapped public issuers only; private companies and some foreign issuers lack equivalent coverage. GDELT is a discovery index and may omit publishers or snippets. This first implementation is deterministic and conservative, not semantic relationship extraction. Scheduling remains deferred until live collection is validated.
