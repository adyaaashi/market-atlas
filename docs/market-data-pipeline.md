# Market Atlas market-data pipeline

## Real collection sources
- GDELT: broad news discovery across batches of tracked companies, using a rolling seven-day search window.
- SEC EDGAR: public-company filing metadata and selected standardized XBRL facts (revenue, net income, assets, cash, operating income, and R&D where reported).
- Official RSS feeds: the eight existing company and technology feeds, retained as primary-source coverage.

SEC CIKs are resolved from the SEC live ticker directory. The entity-to-ticker mapping is in company_tickers.csv.

## Output datasets
- collected_documents.csv: normalized documents, publisher/date/URL, matched companies, filtering decisions and scores.
- company_facts.csv: reported financial facts with metric, value, unit, reporting period, filing date, accession and SEC source URL.
- intelligence_signals.csv: reviewable event signals (partnership announcements, acquisitions, product launches, financial updates, regulatory events, supply-chain developments, etc.).
- collection_runs.csv: per-source success/failure and accepted/rejected counts.

The pipeline does not overwrite news_inbox.csv or change the existing relationship engine/UI.

## Filtering and conclusions
Each document is checked for a title, valid URL, language, tracked-company match, duplicate URL and age. It receives a source-quality score based on source tier and HTTPS, and a relevance score based on entity mentions and event language. Scores are triage heuristics, not probabilities.

Event signals preserve the original title, excerpt, publisher, date and URL. They are explicitly marked Needs review and described as signals, not independently verified facts or direct company relationships. No direct relationship is inferred merely because two companies occur in one article.

## Run
Run: python data/market_data_pipeline.py --max-companies 40 --max-articles 100
Use --skip-sec to test news collectors alone. Set SEC_USER_AGENT to a descriptive application name and monitored contact address before large-scale SEC collection.

## Limitations
GDELT is a discovery index and may expose limited snippets or omit publishers. SEC facts cover mapped public issuers only; private companies and some foreign issuers lack equivalent coverage. This first implementation is deterministic and conservative, not semantic relationship extraction. Scheduling is deferred until initial collection has been run and validated.
