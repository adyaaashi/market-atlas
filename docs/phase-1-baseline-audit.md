# Phase 1 — Market Atlas baseline audit

**Audit date:** 2026-12-17  
**Repository:** `adyaaashi/market-atlas`  
**Branch:** `main`

## Executive result

The repository has a substantial working analytical foundation and a broad automated test suite. The final Phase 1 CI run completed successfully on commit `3d34841`: **237 unittest tests and 18 pytest tests passed (255 total)**. This includes a Streamlit `AppTest` smoke test that rendered all ten visible navigation pages without exceptions on the tracked seed data. The suite also compiled `app.py` and all Python modules under `data/`.

This is a code-and-repository audit, not a claim that the live Streamlit app was launched or that the user's local generated datasets were refreshed. The GitHub repository does not contain several runtime-generated data files and the dedicated DCF SQLite archive is intentionally ignored. Consequently, a clean checkout can load the UI with empty optional data, but cannot reproduce the user's full local data state from tracked files alone.

## 1. Application surface reviewed

The current navigation exposes:

- **Explore:** Market Map, Company Explorer, News Monitor
- **Analyze:** Stock Similarity, DCF Valuation
- **Additional Structure:** Relationship Tracker, Ecosystem Graph, Relationship Evaluation, About
- **Methodology:** Methodology

The code also retains legacy routes and aliases for older page names.

### Feature audit

| Area | Code-level finding | Baseline assessment |
|---|---|---|
| Market Map | Separate Company ecosystem and Sector ecosystem modes. Company map supports Entire ecosystem and View by company; evidence/relationship filters and inferred leads are present. | Strong core experience; live interaction still needs browser smoke testing. |
| Company Explorer | Company profile aggregates registry, memberships, recorded relationships, candidates, events, financial facts, documents, and extracted topics. | Valuable, but completeness depends on generated documents and normalized facts. |
| News Monitor | Displays collected documents and distinguishes market-context documents from direct company evidence. | Useful; current source yield and relevance need live-data measurement. |
| Relationship Tracker | Separates documented links from review candidates and exposes a human review queue. | Distinctive; candidate precision/recall is not yet benchmarked. |
| Ecosystem Graph | Draws the wider cross-entity graph using documented/verified relationships; isolates and coverage are surfaced. | Useful structural view; its evidence-backed edge count depends on accepted data. |
| Relationship Evaluation | Computes precision/recall/F1 only when manually labelled benchmark rows exist. | Evaluation interface exists, but the tracked repository contains only a benchmark template, not a populated benchmark. |
| Stock Similarity | Compares historical return paths over selected periods and explicitly avoids interpreting similarity as business similarity or prediction. | Useful quantitative supplement; public Nasdaq history is not a licensed or guaranteed-complete feed. |
| DCF Valuation | Current UI exposes FCFE and Owner Earnings. The local SEC archive is separate from the general news pipeline. | Strong analytical direction; data archive and assumptions need issuer-by-issuer validation. |
| Methodology / About | Documents evidence classes, formulas, methods, and limitations. | Good transparency foundation; documentation has now been reconciled with active DCF UI. |

## 2. Tracked registry snapshot

Counts below are calculated from the CSV files currently tracked on `main`; they are not live coverage counts.

### Entity registry

- **76 entities total**
- 41 companies
- 13 industries
- 11 technologies
- 3 market drivers
- 2 events
- 6 products
- 24 curated subsectors

### Relationships

- **36 canonical relationship rows**
- 7 marked Documented
- 29 marked Illustrative
- 7 relationship evidence rows in `relationship_evidence.csv`

The evidence table currently has one row per documented relationship in the tracked seed data. Illustrative edges are contextual structure and must not be presented as verified commercial relationships.

### Sources

- **21 registered sources**, all currently enabled in `source_registry.csv`
- 8 official-company sources
- 5 independent publishers
- 7 regulatory / public-institution sources
- 1 news aggregator
- 15 company-scope sources and 6 market-context sources

The presence of an enabled source is not proof that it is reachable, current, or producing useful accepted documents.

### Ticker mappings

- 37 ticker mapping rows
- 28 enabled rows
- 9 rows not enabled
- 4 of the 41 registered companies have no ticker mapping row

Ticker coverage is therefore not universal across the company registry.

### News data caution

The tracked `data/news_inbox.csv` contains 2,572 legacy inbox rows. The active app instead reads generated `data/collected_documents.csv`. The inbox count must not be described as the number of currently accepted, reviewed, or active app documents.

## 3. Generated runtime data and reproducibility

The app safely returns an empty list when optional CSV files are absent. Several important files are generated by the acquisition/review workflows and are not present in the tracked repository snapshot, including:

- `data/collected_documents.csv`
- `data/company_facts.csv`
- `data/financial_facts_normalized.csv`
- `data/intelligence_signals.csv`
- `data/collection_runs.csv`
- `data/relationship_candidates.csv`
- relationship lead, review-decision, lifecycle, and coverage outputs

The dedicated DCF archive at `data/dcf/financial_data.sqlite` is intentionally ignored by Git, as are its local raw filing artifacts. This is appropriate for private/local data archives, but means a fresh clone does not contain the same financial history as a populated Codespace.

**Audit limitation:** No SEC refresh, pipeline refresh, archive rebuild, or live Streamlit launch was run as part of this audit. Current generated-document counts, accepted/review/rejected mix, normalized financial fact counts, source freshness, issuer archive coverage, and DCF review-queue totals therefore remain unverified in this repository-only pass.

## 4. Automated test baseline

The final successful GitHub Actions run for commit `3d34841` executed:

- `python -m unittest discover -s tests -v`: **237 passed**
- `python -m pytest tests/test_market_data_pipeline.py -q`: **18 passed**
- Streamlit `AppTest`: Market Map, Company Explorer, News Monitor, Stock Similarity, DCF Valuation, Relationship Tracker, Ecosystem Graph, Relationship Evaluation, Methodology, and About all rendered without exceptions on seed data.
- Source syntax test: `app.py` and every Python module under `data/` compiled successfully.

The tests cover relationship discovery and semantic extraction, entity registry, relationship evidence and promotion, lifecycle, event intelligence, market views, data-quality calculations, financial analysis, SEC/DCF data acquisition and storage, stock similarity, and pipeline scheduling.

### What this does not test

- A real browser session, browser layout, or manual interaction through every Streamlit page; the smoke test uses Streamlit's in-process AppTest runner.
- Rendering against the user's local generated CSV files and DCF archive.
- Whether live RSS, GDELT, SEC, or Nasdaq endpoints are currently available.
- Whether current source data is sufficiently broad, fresh, or relevant.
- Relationship precision/recall on a sufficiently large manually labelled real-world benchmark.
- Whether every displayed valuation is economically reasonable; passing formula tests is not model validation.

The CI log also contains non-blocking Python invalid-escape deprecation warnings in `data/methodology_app.py` and an upstream GitHub Actions Node.js 20 deprecation warning.

## 5. Documentation and cleanup completed during Phase 1

The following documentation/code inconsistencies were found and corrected on `main`:

1. README now describes FCFE and Owner Earnings as the two models exposed in the current DCF interface; it no longer claims FCFF/WACC is currently selectable.
2. README no longer claims that DCF quotes use public best-effort sources.
3. DCF methodology documentation now clearly marks FCFF/WACC as a legacy engine path, not a current UI option, and describes the dedicated archive refresh control accurately.
4. The in-app methodology page distinguishes the two active models from the legacy FCFF/WACC path.
5. Removed the unused DCF helper that fetched a Nasdaq price and populated legacy FCFF market inputs.
6. Corrected the DCF page description from three active frameworks to two.

The historical stock-similarity module still uses public Nasdaq price history; this is separate from DCF market pricing.

## 6. Prioritized findings

### P0 — Before calling the application reliable

1. Launch the current app in the user's Codespace and smoke-test every visible navigation destination.
2. Run the non-SEC market-data pipeline in the populated environment and generate a current data-quality report. Do not infer live coverage from tracked seed CSVs.
3. Verify the local DCF archive's issuer, filing, fact, normalization, and review-queue counts without rebuilding it.
4. Confirm that the app's generated outputs are populated and that missing optional data produces clear empty states rather than misleading zero coverage.

### P1 — Before application-ready demonstrations

1. Populate a manually reviewed relationship benchmark with positive and negative examples; report per-type precision, recall, F1, support, and review protocol.
2. Measure source yield and accepted-document mix by source, especially independent publishers versus company-controlled sources.
3. Reconcile all visible page copy, methodology, and README statements with actual runtime behavior.
4. Validate one representative issuer end-to-end from SEC filing facts through normalized metrics and saved DCF assumptions.

### P2 — Quality improvements

1. Remove or resolve non-blocking invalid-escape deprecation warnings in the methodology page.
2. Consolidate overlapping GitHub Actions workflows so the same pipeline tests are not run redundantly.
3. Add a lightweight Streamlit startup/page smoke test in CI if it can be done reliably without external data services.

## 7. Phase 1 conclusion

**Repository/code audit:** completed.  
**Automated test baseline:** successful on commit `3d34841` (255 passing, including all-page Streamlit smoke coverage).  
**Documentation reconciliation:** completed and committed.  
**Live runtime and local-data verification:** outstanding because the required generated files and local DCF archive are not available through the tracked repository snapshot, and no local Codespace execution was performed.

Phase 1 should be considered complete for repository inspection and baseline documentation, but the P0 runtime/data checks must be completed in the populated Codespace before the product can be called functionally validated.
