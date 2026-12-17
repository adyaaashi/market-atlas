# Market Atlas relationship intelligence rebuild

## What changed

This document describes the relationship-intelligence foundation added on top of the existing taxonomy, evidence scoring, relationship-science and link-prediction work. The company-only map and Stock Similarity implementation are intentionally kept separate.

### 1. Canonical entity registry

The module data/entity_registry.py is the single code path for normalizing company names and resolving aliases. The file data/entity_aliases.csv holds curated alias records with alias type and optional validity dates.

Resolution has three outcomes:

- **matched**: exactly one canonical company ID matches the normalized name.
- **ambiguous**: more than one company claims the alias. The system refuses to choose.
- **unresolved**: no exact alias is known.

Fuzzy matching is a review suggestion only. It never creates an entity or changes an edge. Legal suffix and punctuation normalization is deterministic; it does not attempt to guess that two similarly named organizations are the same company.

### 2. Hybrid relationship extraction

The module data/semantic_relationship_extractor.py combines the existing relationship-specific detectors with additional role-aware patterns for paraphrases such as:

- a provider supplies or provides capacity to a customer;
- a customer sources or procures components from a supplier;
- a service runs on another company's infrastructure;
- passive supplier wording such as “is supplied by”.

The extractor resolves company mentions through the shared registry, checks the local predicate context for negation and uncertainty, preserves the original sentence and paragraph, and emits review candidates. It is a deterministic hybrid rules system, not a pretrained language model; no paid API or external model is required.

Paragraph context is deliberately conservative. A paragraph does not create an edge merely because two company names appear in it. A cross-sentence role reference may enrich an already-established pair, but cannot independently create a new relationship.

### 3. Relationship-oriented source acquisition

The module data/relationship_source_acquisition.py defines separate search plans for customers and deployments, suppliers and manufacturing, strategic partnerships, technology integrations, investments and ownership, and competition and market segments.

The coverage report records recommended source channels for each relationship category: annual/SEC filings, official company announcements, product/technical documentation, government/regulatory filings, independent industry publications and financial disclosures. The current execution path uses company-specific GDELT searches plus existing SEC and configured official-feed collectors; recommended channels should not be mistaken for proof that every source channel has been searched. Search coverage has four states: not_searched, searched_no_candidate, search_failed, and evidence_found. A missing candidate is never described as proof that no relationship exists. Search templates are reusable by company-specific research and do not require a paid data provider.

### 4. SEC filing sections

The module data/sec_relationship_discovery.py splits filing text into recognizable business, competition, customer, supplier, manufacturing, risk, strategic-agreement and acquisition sections. Named counterparties can become review candidates when the passage contains an explicit predicate. Anonymous customer/supplier concentration statements are retained as issuer-level review leads, not converted into named-company edges.

The section parser is intentionally conservative and depends on recognizable headings. SEC HTML extraction can flatten headings or tables; unclassified text remains available to the existing general filing extractor.

### 5. Ecosystem graph

The module data/ecosystem_graph.py creates a separate graph projection from canonical entities and documented/verified current edges. Planned, uncertain, disputed, ended or explicitly valid-to-expired claims remain in the evidence/lifecycle records but are not drawn as current edges. It supports Company, Technology, Industry, Event and other entity types. The existing company-only graph is not replaced.

Only documented/verified records with an active lifecycle state are included. Planned, uncertain, disputed, ended, review-due, stale and expired claims remain available in lifecycle history but are excluded from current graph metrics. Illustrative sector links and graph predictions are excluded. The separate module data/ecosystem_relationship_discovery.py extracts explicit company-to-technology, company-to-industry, event-to-company and similar structural predicates into data/ecosystem_relationship_candidates.csv. These candidates use registered entity IDs and remain review-only. The Relationship Review page can promote them after a human checks the source and direction. The graph module does not invent product nodes; product entities must be registered and each edge must have evidence before it is shown.

### 6. Evaluation

The module data/relationship_evaluation.py calculates one-vs-rest precision, recall, F1 and confusion counts per relationship label. A real benchmark still requires human-reviewed positive and negative examples. The project must not publish production accuracy claims until the benchmark is populated and reviewed. Existing link-prediction leads remain investigative priorities, never accepted edges.

### 7. Temporal lifecycle

The lifecycle output now carries explicit valid_from, valid_to, first_observed, last_confirmed, claim_status, relationship_scope and source_ids fields. Unknown dates remain blank; a recent publication date is not treated as a contractual start date, and stale evidence does not automatically prove termination.

## Data flow

Source documents → canonical entity resolution → relationship-specific extraction → evidence validation and deduplication → review candidates → human acceptance → canonical relationship records → company map / ecosystem graph.

Predicted links and repeated co-mentions remain separate investigative queues. No code path in this rebuild automatically promotes a candidate into data/relationships.csv.

## Important limitations

- This is a deterministic local NLP/rule system. It improves vocabulary and role handling but does not have the broad semantic reasoning of a large language model.
- Alias coverage is only as complete as the reviewed alias table. Collision reports must be reviewed rather than auto-fixed.
- SEC section headings and tables vary between issuers and filing formats.
- GDELT and RSS availability, indexing, rate limits and full-text access affect acquisition coverage.
- Candidate recall cannot be measured honestly until a human-reviewed benchmark is populated.
- A company with no verified edges is “not yet evidenced in this dataset,” not “has no relationships.”

### 8. Formal relationship direction

The module data/relationship_ontology.py defines source and target roles for all ten canonical relationship types. Direction semantics are stored separately from the legacy directed/undirected flag, preserving compatibility with existing algorithms while making endpoint meaning explicit.

### 9. Human-controlled promotion

The module data/relationship_promotion.py validates canonical endpoints and requires a source URL plus supporting excerpt before acceptance. A human decision is required. Acceptance writes a stable canonical relationship ID and evidence rows; rejection records a decision without creating an edge. Existing relationships are updated rather than duplicated when the same pair and type is reviewed again.

The application exposes this process in Relationship Review. The candidate store remains separate from the canonical graph.

### 10. Additional graph data science

- data/graph_embeddings.py creates deterministic random-walk co-occurrence vectors, applies positive pointwise mutual information (PPMI), and uses singular value decomposition (SVD) to obtain low-dimensional embeddings. Similarity pairs are non-edge research leads only.
- data/bipartite_analysis.py measures verified links between companies and technology entities, including shared technology nodes. It does not infer direct company relationships.
- data/temporal_graph.py summarizes lifecycle transitions by month and distinguishes evidence observation dates from explicit real-world validity dates.
- data/relationship_evaluation.py computes per-type precision, recall, F1, confusion counts, and threshold sweeps against human-labelled examples.

The evaluation template is data/relationship_benchmark_template.csv. Until a reviewed benchmark is populated, the project makes no production accuracy claim.

### 11. Tesla and market-scope controls

Tesla is registered as C041 with its own Electric Vehicles subsector and TSLA/SEC issuer mapping. Boeing remains in Aerospace and Space. Competition candidates must pass the curated market-scope gate; broad industry participation or co-mention alone cannot connect the two as competitors.

