# Market Atlas readiness assessment and roadmap

## Executive assessment

Market Atlas has a substantial technical foundation: a searchable entity registry, company and sector ecosystem views, evidence-aware relationship discovery, company-centered research, SEC financial-fact collection and normalization, and a historical stock-performance similarity feature.

Its main constraint is not a shortage of interface features. It is the breadth, depth, freshness, and quality of the underlying market intelligence. The application should be developed as an evidence-backed market ecosystem intelligence system, not as a graph that fills gaps with plausible-sounding generated claims.

**Current maturity:** advanced working prototype; incomplete intelligence database.

This document is the canonical product-readiness assessment and prioritization guide. It distinguishes implemented capabilities from limitations and target-state work. Counts below are repository inventory snapshots, not live collection-coverage metrics. Re-audit them whenever the registries or data model change.

## Repository inventory snapshot

The latest development audit recorded the following baseline:

| Area | Snapshot | Interpretation |
|---|---:|---|
| Registered entities | 69 | 40 companies, 13 industries, 11 technologies, 3 market drivers, and 2 events |
| Configured information sources | 15 | 8 official company/technology feeds, 5 independent publishers, GDELT discovery, and SEC |
| Relationship records | 36 | 7 documented and 29 illustrative |
| Relationship evidence records | 7 | Evidence rows associated with the documented relationships in the committed snapshot |
| Enabled stock ticker mappings | 27 | Out of 40 registered companies |
| Disabled ticker mappings | 9 | Not currently included in the similarity universe |
| Companies without ticker mappings | 4 | Not currently included in the similarity universe |
| Automated tests | 123 passing | Tests validate covered code paths; they do not prove live-source coverage or production data quality |

### Important data-quality distinctions

- The 29 illustrative relationship rows are not independently established business relationships. Do not present them as verified or evidence-backed edges.
- The seven documented relationships have corresponding evidence records in the audited committed snapshot. Evidence presence is necessary but not by itself a guarantee of independent corroboration or current lifecycle status.
- Registry size and configured source count do not measure how much usable information has actually been collected for each company.
- Generated collection outputs may exist only in a developer's local workspace. Their absence from the repository does not prove they are absent locally; their presence in a registry does not prove collection succeeded.
- Test success establishes that tested behavior passed under test conditions. Mocked integrations do not establish that live external endpoints are available, complete, or reliable.

## Current capabilities and limitations

### Evidence acquisition

The pipeline combines configured RSS sources, GDELT discovery, and SEC filing/facts collection. The general GDELT collector uses a rolling 30-day discovery window and batches tracked companies; focused company research performs a separate, bounded one-year search. Selected recent SEC filing narratives supplement annual-report material. Collection outputs preserve source and review metadata.

**Limitations**
- GDELT is a discovery index, not a complete news archive.
- Search windows and result caps are bounded; they do not constitute systematic historical coverage.
- Full-text retrieval is bounded and depends on publisher access. Some records may contain only headlines or snippets.
- Current source coverage is concentrated in AI, semiconductors, and technology relative to the breadth of the intended market.
- A configured source is not proof of a successful, fresh, or useful collection run.

### Relationship intelligence

The system has ten relationship-specific, deterministic rule families: acquisition, strategic partnership, investment, manufacturing or supply, compute or cloud, customer or deployment, technology integration, research collaboration, licensing, and competition. Candidate records retain evidence context and review metadata. Company-centered research can identify unresolved organizations without automatically promoting them into the graph.

**Limitations**
- The detectors are pattern-based, not general semantic relationship-understanding systems.
- They can miss indirect, cross-sentence, multi-party, or context-dependent claims and can produce false candidates.
- Distinguishing supplier from customer, pilot from commercial deployment, partnership from integration, and investor from incidental funding-announcement mention requires stronger context and corroboration.
- Relationship lifecycle (announced, planned, active, completed, terminated) needs more systematic validation.
- Some stored records use custom labels such as `compute_partnership`, `manufacturing_partner`, and `co_develops_memory`, while discovery uses canonical categories such as `compute_or_cloud`, `manufacturing_or_supply`, and `research_collaboration`. Normalize aliases into a canonical taxonomy while preserving original values and migration provenance.
- Shared subsector or taxonomy membership is not evidence of a direct business relationship or competition. `market_overlap` remains a neutral investigative lead, not a confirmed relationship type.

### Company intelligence

Company-centered research provides a focal-company corpus, organization extraction, entity resolution, unresolved-organization review, and relationship candidates.

**Limitations**
- Organization extraction currently relies on conservative heuristics rather than a broadly evaluated named-entity recognition and resolution system.
- A collection of articles mentioning a company is not yet a complete company intelligence profile.
- The product still needs structured, source-attributed information about business segments, products, customers, suppliers, manufacturing, cloud and infrastructure dependencies, competitors by product market, partnerships, investments, geographic exposure, financial performance, major developments, and historical ecosystem changes.

### Stock Similarity

The Stock Similarity page supports Day, Month, 6 Months, Year, and All Time comparisons across companies with enabled ticker mappings. It aligns observations, compares percentage returns, computes correlation and a volatility-aware similarity score, and rebases charts for visual comparison.

**Limitations**
- The current universe is limited to enabled ticker mappings, not the full Nasdaq or global listed universe.
- The first implementation uses public Nasdaq quote-page endpoints, not a licensed or contractually supported market-data service.
- Provider response limits mean All Time is the history returned by the endpoint, not necessarily the security's complete trading history.
- Consistent corporate-action-adjusted prices are not guaranteed.
- Historical price-pattern similarity is descriptive; it is not proof of fundamental business similarity and is not predictive.
- Production use requires a dependable data provider, adjustment policy, intraday coverage, caching, rate-limit handling, and broader symbol coverage.

### Financial intelligence

The SEC facts pipeline currently collects selected metrics: revenue, net income, total assets, cash and equivalents, operating income, and research and development. The normalization layer preserves raw filing observations, classifies reporting periods, derives eligible standalone quarters from adjacent cumulative periods, and flags duplicate/conflicting observations.

**Limitations**
- This is not a comprehensive financial-statement database.
- Important gaps include free cash flow, capital expenditure, debt and leverage, gross and operating margins, segment-level financials, and more complete historical observations.
- Currency and scale conversion, comprehensive fiscal-calendar reconciliation, and formal restatement adjudication are not complete.
- SEC coverage is limited by issuer mapping, filing availability, and reported XBRL tags. Coverage must be measured company by company rather than inferred from the existence of a collector.

### Automation and data quality

The repository includes source scheduling logic and per-source collection-run outputs.

**Limitations**
- A scheduler that determines what is due is not a continuously running worker.
- Reliable recurring execution, retries, recovery, monitoring, alerting, and operational ownership remain to be established.
- The application needs visible company-level coverage and freshness, source health, duplicate/stale-data monitoring, evidence-quality reporting, and historical run logs.
- An incomplete profile must be visibly incomplete; the system must never make an empty or poorly sourced profile appear comprehensive.

## Readiness roadmap

The following sequence is the recommended order of work. Later stages depend on the data quality and provenance established earlier.

### 1. Evidence acquisition and expansion — Critical

**Objective:** Build a broad, deep, fresh, and auditable evidence corpus across the economy.

Work:
- Expand source coverage across financial news and capital markets; energy, utilities, and commodities; defense and aerospace; healthcare and biotechnology; telecommunications; industrial manufacturing; international trade and supply chains; and regulation, geopolitics, and monetary policy.
- Add multiple independent sources for important companies and topics, with explicit source-type and publisher-quality metadata.
- Build systematic historical backfill with documented date ranges, pagination, deduplication, and resumability.
- Increase full-text retrieval where permitted and retain clear distinctions between full text, excerpt, headline, and snippet.
- Track source availability, collection success, freshness, accepted/rejected documents, and per-company coverage.
- Preserve provenance and make every derived signal traceable to its source material.

**Completion evidence:** repeatable collection runs; measured coverage by company, sector, publisher, and date; historical backfill status; source-health reports; and a reviewed sample of retrieved documents.

### 2. Relationship intelligence — Critical

**Objective:** Increase the number and diversity of defensible relationships without lowering evidence standards.

Work:
- Improve all ten relationship detectors with sentence/document context, entity-role resolution, negation, uncertainty, modality, and lifecycle interpretation.
- Normalize legacy relationship labels to the canonical ten categories, with explicit alias mappings and reversible migration records.
- Separate relationship type from status, direction, confidence/review priority, and evidence quality.
- Distinguish supplier, customer, deployment, pilot, integration, partnership, investment, acquisition, and competition claims precisely.
- Scope competition to specific products, services, geographies, and market segments.
- Require stronger corroboration for high-impact claims; distinguish primary company announcements from independent reporting.
- Build a labeled evaluation set of true positives, false positives, and missed relationships for each category.
- Keep unresolved organizations and inferred leads out of confirmed graph edges until reviewed.

**Completion evidence:** category-level precision/recall evaluation; audited samples for all ten categories; consistent taxonomy across storage, filters, graph, and analytics; and evidence/lifecycle completeness reports.

### 3. Company intelligence profiles — High

**Objective:** Turn company search into a structured, evolving intelligence profile rather than an article list.

Work:
- Build structured profiles for business segments, products, customers, suppliers, manufacturing dependencies, cloud/compute dependencies, competitors by market, partnerships, investments, geographic exposure, financial performance, and material developments.
- Attribute each profile fact to evidence, date, source, and status.
- Distinguish reported facts, calculated metrics, model-assisted summaries, and unresolved hypotheses.
- Improve organization recognition and entity resolution; maintain an auditable unresolved-organization queue.
- Track changes over time so users can see when a dependency, partnership, market position, or exposure changed.

**Completion evidence:** profile coverage matrix; source citations for material claims; unresolved/unknown fields shown explicitly; and historical change records.

### 4. Financial and market-data infrastructure — High

**Objective:** Make company financial comparisons and stock-performance analysis reliable, broad, and interpretable.

Work:
- Expand financial metrics to cash flow, capex, debt, leverage, margins, segment results, and relevant operating metrics.
- Add explicit currency, scale, fiscal-period, and unit normalization without discarding raw filing facts.
- Improve historical coverage and adjudication of amended, comparative, and conflicting filings.
- Evaluate and integrate a dependable market-data provider with documented licensing, adjusted-price policy, corporate-action treatment, market-session handling, and intraday history.
- Expand ticker and security coverage, with explicit mapping status and symbol/venue validation.
- Add market benchmarks such as the Nasdaq Composite and S&P 500 where provider entitlements permit.
- Extend comparison diagnostics to volatility, drawdowns, and longer-term performance while keeping similarity descriptive rather than predictive.

**Completion evidence:** documented provider validation; coverage and missingness reports; unit/period consistency tests; adjusted-price validation; and reproducible comparison results.

### 5. Automation and monitoring — High

**Objective:** Make the evidence pipeline recurring, observable, recoverable, and measurable.

Work:
- Implement a real recurring worker or scheduled workflow; do not treat due-source calculation as execution.
- Add bounded retries, exponential backoff, idempotency, resumability, and dead-letter/error review.
- Monitor source reachability, schema changes, rate limits, stale feeds, and collection failures.
- Track run history and per-source/per-company outcomes.
- Publish data-quality dashboards for freshness, source diversity, document volume, evidence density, financial coverage, duplicate rates, and unresolved entities.
- Alert on critical source failures and significant coverage regressions.
- Expose incomplete coverage in the application.

**Completion evidence:** scheduled runs over time, recoverable failure tests, alert tests, run history, and visible company-level quality metrics.

### 6. Integration and product validation — Final stage

**Objective:** Ensure every application view tells a consistent story from the same underlying evidence.

Work:
- Run end-to-end tests against a representative, freshly collected dataset.
- Verify company map, sector map, relationship explanations, evidence details, company profiles, source intelligence, financial views, and Stock Similarity.
- Confirm recorded relationships, review candidates, illustrative seed data, and neutral market-overlap leads are visually and analytically distinct.
- Verify filters, counts, legends, exports, and relationship explanations use the same canonical taxonomy.
- Reconcile README, documentation, UI labels, and actual runtime behavior.
- Test both no-paid-API operation and any optional integrations independently.

**Completion evidence:** repeatable end-to-end validation; documented live-source smoke tests; cross-page consistency checks; and an explicit known-limitations report.

## Product principles and acceptance standards

1. **Evidence before assertion.** Material claims and recorded relationships must have inspectable provenance.
2. **No fabricated certainty.** Missing, stale, conflicting, or ambiguous information must remain visible as such.
3. **Leads are not facts.** Inferred candidates and market-overlap signals must not silently become confirmed edges.
4. **Taxonomy is not a relationship.** Shared industry, subsector, technology, or keyword alone cannot establish a direct relationship or competition.
5. **Breadth with quality.** Increase relationship density through better source coverage and discovery, not by relaxing evidence thresholds.
6. **Company-level transparency.** Show what is known, what is missing, when it was last checked, and where it came from.
7. **No paid API dependency for core use.** Core application functionality should continue to work without optional paid AI services.
8. **Tests are not live-data validation.** Report unit/integration test results separately from live provider health and corpus coverage.

## Current repository status note

The previous development assessment referred to PR #6 as open and unmerged and described Stock Similarity as development-branch-only. That statement is obsolete: PR #6 was squash-merged into `main` on 2026-12-15. Its merge commit was `6b8d2dca5856a62f0ad84c458f5a2a264352e311405ff0e32a515eeb4dd18a2d`.

The 123-test figure is the result reported for the pre-merge development snapshot. Re-run the complete test suite after subsequent changes. Live external-source validation and measurement of locally generated collection outputs remain separate tasks.

## Immediate next step

The next development cycle should begin with **evidence acquisition and relationship-intelligence quality**, not another top-level visualization. Establish a reproducible baseline of per-company document coverage, source freshness, financial-fact availability, and relationship evidence quality first. Use that baseline to measure whether each subsequent improvement makes Market Atlas more informative and more trustworthy.
