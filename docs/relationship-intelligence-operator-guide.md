# Relationship intelligence: operator guide

This guide explains how to use the rebuilt relationship system without needing to read the Python implementation.

## The short version

Market Atlas now separates five things that used to be too easy to confuse:

1. **A company name** — resolved to one canonical entity ID.
2. **A candidate relationship** — an algorithm found a passage that may describe a relationship.
3. **Evidence** — the original source URL, publisher, date and excerpt supporting the candidate.
4. **A verified relationship** — a human reviewer accepted the candidate and its evidence.
5. **A research lead** — a graph or co-mention algorithm suggests where to investigate next. It is never a verified relationship.

Only item 4 is drawn as a documented edge in the evidence-backed graph. Item 5 never becomes an edge automatically.

## How to use the new application views

### Search a company's relationship ecosystem

1. Open **Source Intelligence**.
2. Choose one company.
3. Click **Search this company now**.
4. Market Atlas issues separate GDELT queries for customers/deployments, suppliers/manufacturing, partnerships, technology integrations, investments/ownership, and competition.
5. It stores the documents and search results by category, then runs relationship discovery again.

The search is one-company-at-a-time by design. It avoids mixing unrelated companies in one query and avoids launching hundreds of public-source requests at application startup. Repeat for companies whose coverage you want to improve.

### Check entity-name ambiguity

In **Source Intelligence**, open **Canonical entity alias collisions**. These are normalized names claimed by multiple company IDs. The extractor excludes them from automatic matching instead of guessing. Resolve a collision by reviewing data/entity_aliases.csv and the underlying company records; do not merge entities solely because their names are similar.

### Check what is missing

Open **Relationship Coverage**.

Each company is assessed separately across the six relationship categories. The states mean:

- **Evidence found**: at least one candidate exists for that company/category.
- **Searched, no candidate**: the category was searched but no candidate was extracted.
- **Search failed**: the search request failed; this is not a negative result.
- **Not searched**: Market Atlas has not recorded a completed search for that category.

None of these states proves that a company has no real-world relationships.

### Verify, classify and accept a candidate

Open **Relationship Research Queue**. The queue runs deterministic pre-review checks over each candidate and sorts candidates by an evidence-completeness triage index.

The checks cover:
- whether both endpoint IDs resolve to the canonical entity registry and are distinct;
- whether a supporting excerpt and traceable HTTP(S) source are present;
- whether both company names appear in the excerpt;
- whether an explicit relationship predicate is present and agrees with the proposed type;
- whether the endpoint classes are compatible with a direct or structural relationship;
- whether the claim is affirmative, planned, uncertain, ended or negated;
- the source's broad quality tier, distinct corroborating domains and evidence recency.

The system then suggests a relationship classification based on the explicit predicate. A reviewer can choose the canonical type and confirm or reverse the endpoint direction. The reviewer must inspect the source and explicitly attest that the evidence supports the relationship, classification and direction before acceptance.

**Important:** the triage index is not a probability, a source's truthfulness score, or an automated fact check. It helps prioritize review. Market-overlap candidates remain investigative leads unless an actual relationship predicate is present in source evidence; shared subsector membership alone can never be promoted as a direct company relationship.

- For direct relationships, both endpoints must resolve to tracked companies and the type must be one of the ten canonical company-to-company types.
- For ecosystem relationships, exactly one endpoint must be a tracked company and the other a registered non-company entity (such as a technology, product, industry or event), with an allowed structural predicate.
- **Verify and add to graph** is enabled only after the endpoint rules, evidence checks and human confirmation pass.
- **Reject candidate** records a human decision but creates no graph edge.
- Accepting a candidate writes a canonical relationship record and linked evidence records.
- Repeated acceptance of the same pair/type adds evidence to the existing relationship rather than creating a duplicate.

Open **Verified Relationships** to see documented relationships with linked evidence, including records whose lifecycle state is stale, ended, disputed or unknown. The table distinguishes those states from currently active evidence and provides classifications, direction, explanations and source excerpts/links. The existing **Ecosystem Graph** and current company map use current verified relationships only.

The current verifier is deterministic and local. It checks recorded excerpts and metadata; it does not independently crawl every source URL or prove the contents of a linked page. Acceptance remains a human decision.

### Explore the separate ecosystem graph

Open **Ecosystem Graph**.

It is separate from the company-only map and can represent company, technology, industry, event and other entity types. It only draws documented/verified current edges. Planned, uncertain, disputed and ended claims are excluded from the current graph. Evidence older than two years is marked review-due and evidence older than three years is marked stale; both remain in lifecycle/history views rather than being silently treated as current. Illustrative sector associations and predicted links are excluded.

The page also reports:
- **Random-walk graph embeddings**: co-occurrence vectors learned from verified graph walks. Similar pairs are research leads only.
- **Bipartite company–technology analysis**: counts verified company-to-technology edges and shared technology nodes. Shared technology does not prove a direct business relationship.

The ecosystem candidate extractor now looks for explicit predicates connecting registered companies to registered technologies, industries, events and market drivers. These are saved separately in data/ecosystem_relationship_candidates.csv. A human must accept the candidate before it becomes a structural edge. The graph does not invent new product entities; a product must be registered and linked by accepted evidence first.

### Evaluate algorithm quality

Open **Relationship Evaluation**.

The file data/relationship_benchmark_template.csv is an empty template. Add manually reviewed examples to data/relationship_benchmark.csv before interpreting precision, recall or F1. Include both real relationships and known non-relationships, and label the expected relationship type.

The system intentionally does not claim accuracy based on candidate counts. Metrics are not meaningful until the benchmark is populated with enough representative examples.

### Inspect the network over time

Open **Temporal Network Analysis**.

- valid_from / valid_to are the relationship's real-world dates, only when a source explicitly supports them.
- first_observed / last_confirmed describe Market Atlas's evidence history.
- lifecycle transitions describe changes in the recorded evidence state.

A missing valid_from or valid_to remains unknown. A recent article date is not automatically a contract start date, and a lack of new articles does not automatically terminate a relationship.

## Files created or extended

| File | Purpose |
| --- | --- |
| data/entity_aliases.csv | Reviewed aliases linked to canonical company IDs |
| data/entity_alias_collisions.csv | Normalized aliases that match multiple companies and require review |
| data/relationship_candidates.csv | Extracted candidates awaiting review |
| data/company_research_searches.csv | Per-company, per-category search attempts and failures |
| data/relationship_coverage.csv | Company × relationship-category evidence coverage |
| data/anonymous_sec_relationship_disclosures.csv | Anonymous customer/supplier concentration disclosures kept as review leads |
| data/ecosystem_relationship_candidates.csv | Company-to-technology/industry/event structural candidates kept separate from direct company claims |
| data/relationship_review_decisions.csv | Human accept/reject/supersede decisions |
| data/relationship_verification.py | Deterministic source, entity, predicate, classification and lifecycle pre-review checks |
| data/relationships.csv | Canonical relationship graph |
| data/relationship_evidence.csv | Evidence records linked to canonical relationship IDs |
| data/relationship_history.csv | Relationship lifecycle transitions |
| data/relationship_benchmark_template.csv | Header for manually labelled evaluation examples |
| data/co_mention_leads.csv | Repeated multi-source co-mentions; research leads only |
| data/relationship_link_prediction_leads.csv | Topological link-prediction leads; research leads only |

## How the algorithms work

### Entity resolution

The shared registry normalizes punctuation, capitalization and common legal suffixes. Exact normalized aliases are matched first. If an alias belongs to more than one company, the result is marked ambiguous. Fuzzy similarity produces suggestions only; it never assigns a company ID automatically.

### Relationship extraction

The extractor combines the existing relationship-specific algorithms with additional local predicates for supply, manufacturing, compute/cloud, customer/deployment, partnerships, investment, licensing, acquisition, research collaboration and competition.

It identifies company mentions, evaluates the predicate between them, assigns endpoint roles, checks nearby negation/uncertainty/planned wording, and keeps the original passage. The paragraph pass may attach a clearly scoped role-reference sentence to a pair already established by an explicit predicate. It does not connect every pair of companies in the same paragraph.

This is a deterministic local NLP/rule system. It does not call a paid LLM API and should not be described as a general-purpose language-understanding model.

### SEC extraction

Filing text is divided into recognizable business, competition, customer, supplier, manufacturing, risk, strategic-agreement and acquisition sections. Named companies can produce candidates when the text contains an explicit relationship predicate. First-person issuer wording such as “we source components from Intel” is resolved against the issuer in the filing.

An anonymous statement such as “one customer represented X% of revenue” remains an anonymous disclosure. It is not converted into a guessed company edge.

### Direction rules

The canonical role schema is in data/relationship_ontology.py. Examples:

- manufacturing_or_supply: supplier/manufacturer → customer/contracting company
- compute_or_cloud: infrastructure provider → customer/workload owner
- investment: investor → investee
- licensing: licensor → licensee
- acquisition: acquirer → acquired company
- competition and strategic partnership: undirected

The existing relationship type taxonomy is preserved; direction semantics are recorded separately.

### Graph mathematics

- Degree, betweenness, eigenvector centrality, clustering and community analysis operate on documented/verified relationships.
- Bipartite analysis studies company–technology connections.
- Random-walk PPMI/SVD embeddings produce structural similarity leads.
- Temporal analysis summarizes recorded lifecycle transitions.
- Existing Jaccard, Adamic–Adar, Resource Allocation and Preferential Attachment link prediction remains a review queue.

No graph metric or predicted link is allowed to manufacture an accepted fact.

## Tesla and Boeing scope

Tesla is now registered as C041 with ticker TSLA and its own Electric Vehicles subsector. Boeing remains in Aerospace and Space. The competition gate requires compatible curated market scope, so a broad “both are large public companies” or generic industry co-mention is not sufficient to classify them as competitors.

This does not claim that no narrowly scoped commercial overlap can ever exist; any such claim still needs a segment-specific source.

## Test and validation

Run the repository test suite in the Codespace:

```bash
python -m unittest discover -s tests -v
```

The GitHub Actions Python test workflow and full Market Atlas test workflow should both pass before the branch is merged. CI validates code behavior, not the completeness of real-world company relationship evidence.

## Important current limitations

- Relationship recall cannot be honestly measured until the benchmark is populated and reviewed.
- Alias coverage must be maintained; ambiguous aliases are intentionally not guessed.
- GDELT may omit sources, rate-limit, or index only excerpts. The six-category search plan is not a guarantee of full-text retrieval.
- SEC headings and tables vary across filings. Some text may remain unclassified.
- The ecosystem graph will look sparse until evidence-backed company–technology/product links are actually collected and accepted.
- Tesla is added to the tracked registry, but its commercial relationships still need source acquisition and review.
