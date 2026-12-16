# Market Atlas prototype architecture

## Data flow

1. **Source registry** (data/source_registry.csv) defines enabled RSS, GDELT, and SEC sources, trust tier, coverage, and refresh interval.
2. **Acquisition pipeline** (data/market_data_pipeline.py) collects source records, matches tracked companies, normalizes URLs, filters invalid/unrelated records, and writes provenance-rich records to data/collected_documents.csv.
3. **Source state** (data/source_state.csv) tracks last attempt, last success, next due time, failures, and cooldown. A failed source receives exponential cooldown (15 minutes, 30 minutes, 1 hour, then capped at 12 hours). The UI collection action runs sources due for refresh; this is an on-demand refresh, not a permanently running background daemon.
4. **Financial extraction** stores raw SEC observations in company_facts.csv and normalized period observations in financial_facts_normalized.csv. Reported values are retained separately from derived quarter values.
5. **Relationship discovery** reads the canonical collected-document store (legacy news_inbox.csv is a fallback), extracts company pairs only when explicit relationship language occurs in the same sentence, and preserves evidence excerpts and source URLs.
6. **Relationship lifecycle** classifies evidence as proposed, uncertain, active evidence, review due, stale, disputed, ended, not established, or unknown. It records state transitions in relationship_history.csv.
7. **Event intelligence** clusters similar reports, maps involved companies to the curated subsector taxonomy, and uses only documented/verified company relationships when describing possible downstream exposure.
8. **Views** aggregate these same records into Sector View and Company View. The views do not create new factual claims; they display the underlying taxonomy, observations, and evidence.

## Relationship categories

The relationship engine has separate phrase patterns, direction rules, role-clarity settings, and scoring weights for:
- acquisition
- strategic partnership
- investment
- manufacturing or supply
- compute or cloud
- customer or deployment
- technology integration
- research collaboration
- licensing
- competition

The score is a review-priority score, not a calibrated probability. Symmetric relationship types use canonical endpoint ordering so reversed wording does not create duplicate edges. A co-mention by itself never creates a relationship candidate.

## Interpretation safeguards

- An accepted document is not an independently verified fact.
- A candidate is a lead for review, not a confirmed relationship.
- active_evidence means recent affirmative evidence was found; it does not establish that a contract is legally in force.
- An event exposure pathway is a network-based hypothesis, not proof of causation or financial impact.
- Illustrative edges are excluded from event exposure pathways.
- Old but relevant documents are retained as needs_review rather than discarded, so they can support historical context and stale-evidence analysis.
- Repeated source observations update the existing canonical URL record and add source provenance rather than inflating the document count.

## Prototype limitations that remain explicit

- Collectors primarily ingest RSS metadata/summaries and SEC filing metadata/XBRL facts; they do not yet retrieve and semantically analyze the full text of every article or filing.
- Relationship extraction is deterministic and sentence-level. It is auditable and testable, but it will miss complex contractual language, indirect relationships, and nuanced claims that do not use known phrases.
- The source refresh action is user-triggered. A continuously running production scheduler and durable hosted database are not part of this prototype.
- SEC financial coverage depends on the reviewed CIK crosswalk and US-GAAP tags. IFRS coverage, comprehensive fiscal-calendar alignment, currency conversion, and formal restatement adjudication remain future work.
- Sector membership is a curated taxonomy. It is not yet a complete quantitative supply-chain or economic-dependency model.
- Event direction is a first-pass classification. The prototype does not yet estimate magnitude, probability, or financial impact.

These limitations are deliberately visible: the prototype should distinguish observed source evidence, structured interpretation, and unverified hypotheses.
