# Market Atlas

Market Atlas is an independent research and software project for exploring how public companies, industry structure, financial disclosures, and market developments connect.

It combines a company-and-sector knowledge graph with source acquisition, evidence review, financial-data normalization, event intelligence, and historical stock-return comparison.

## Core capabilities

- **Company, sector, and ecosystem maps:** Explore tracked companies, curated subsectors, and a separate evidence-backed multi-entity graph without mixing company nodes and sector nodes.
- **Relationship intelligence:** Discover direct company relationships across ten relationship types and separate structural company-to-technology/industry/event candidates: acquisitions, strategic partnerships, investments, manufacturing and supply, compute and cloud, customers and deployments, technology integrations, research collaborations, licensing, and competition.
- **Evidence provenance:** Keep source excerpts, publishers, publication dates, URLs, review status, and relationship explanations attached to claims. Investigative leads are not silently promoted to confirmed relationships.
- **Company research:** Combine broad news collection, company-focused searches, and SEC issuer filings to identify explicit company-to-company claims and unresolved organizations.
- **Market-context intelligence:** Retain selected macroeconomic, monetary-policy, energy, and statistical releases even when they do not name a tracked company. Curated keyword matches can create sector-level review leads without inventing direct company exposure.
- **Financial analysis:** Preserve SEC filing observations and normalize selected financial metrics, reporting periods, duplicates, conflicts, and derived standalone quarters.
- **DCF valuation:** Build source-auditable FCFF/WACC, FCFE/cost-of-equity, and owner-earnings valuations. Persist individual assumption provenance, SEC fact IDs, calculation traces, and sensitivity analysis; unsupported inputs block valuation rather than being silently estimated.
- **Stock similarity:** Compare tracked companies' historical return patterns over selectable periods. This is a measure of historical co-movement, not business similarity or a forecast.
- **Research coverage scoring:** Rank company profiles by source depth, independent publisher diversity, freshness, core financial metric breadth, and documented relationships with linked evidence.

## Evidence standards

Market Atlas distinguishes among:
- **Documented relationships:** Recorded company-to-company links with linked source evidence.
- **Illustrative graph structure:** Curated context that helps organize the ecosystem but is not a verified commercial relationship.
- **Discovered candidates:** Relationship claims that require review.
- **Market-overlap and sector-context leads:** Investigative starting points, not confirmed relationships or proof of company impact.

A company appearing in an article, sharing a subsector, or matching a keyword does not by itself establish a business relationship. A missing evidence record means the system has not established the claim; it does not prove that the relationship does not exist.

## Run locally

Install dependencies:

```bash
pip install -r requirements.txt
```

Collect source data:

```bash
python data/market_data_pipeline.py --max-companies 30 --max-articles 100
```

Use `--skip-sec` to run news collectors without SEC collection.

Launch the application:

```bash
streamlit run app.py
```

## DCF market quotes

The DCF page uses best-effort public quote sources and does not require API keys:

1. Yahoo Finance chart endpoints (two public hosts).
2. Google Finance public quote page as an independent HTML fallback.
3. Nasdaq's public quote-page endpoint as a final fallback.

Public endpoints and pages are not guaranteed market-data services. They can be delayed, rate-limited, blocked, incomplete, or unavailable for particular exchanges and symbols. Google Finance and Nasdaq fallback results may not include a verifiable trade timestamp. Market Atlas displays the provider and timestamp status separately from retrieval time; a recent retrieval does not mean the underlying quote is recent. The 15-minute cache limits repeated requests but does not make a quote real-time. If every source fails, the app reports that the quote is unavailable rather than inventing a value.

No Finnhub or Financial Modeling Prep account, API key, or paid subscription is required for this best-effort mode. OTC symbols and some international listings may not be covered reliably.

## Relationship intelligence documentation

- [Relationship intelligence operator guide](docs/relationship-intelligence-operator-guide.md): how to run company searches, review candidates, read coverage, and interpret graph analytics.
- [Relationship intelligence architecture](docs/relationship-intelligence-architecture.md): registry, extraction, SEC processing, evidence lifecycle, graph methods, and limitations.
- [DCF methodology](docs/dcf-methodology.md): financial data controls, CAPM/WACC, three valuation frameworks, formulas, provenance, and limitations.

## Current limitations

Market Atlas is a research prototype, not a production financial terminal. Source coverage depends on public feeds, GDELT availability, SEC issuer mappings, and the limits of the configured collectors. RSS feed health and live source yield must be monitored. Relationship extraction uses deterministic rules and requires human review. Financial coverage is limited to selected SEC taxonomy tags and mapped issuers. DCF availability depends on issuer-reported cash-flow, debt, share-count and balance-sheet facts; custom taxonomy extensions and some foreign issuers may not be covered. DCF assumptions require analyst review and are not a recommendation. Stock similarity uses public Nasdaq historical-price endpoints and a limited tracked ticker universe; it is not a licensed, guaranteed-complete market-data service. DCF quotes use public best-effort sources without API keys; quote availability and freshness are not guaranteed and depend on the source, exchange, and symbol.

The coverage score measures the completeness of available evidence, not the quality of a company or the likelihood of an investment outcome.
