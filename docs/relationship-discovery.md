# Relationship discovery engine

Market Atlas uses independent, relationship-specific discovery profiles. Every
algorithm produces **review candidates**, never verified graph relationships.
A relationship is only proposed when two tracked companies are linked by an
explicit predicate in the same sentence or by a relationship-specific primary
record such as an issuer filing. Co-mentions and taxonomy overlap are not direct
relationships.

## Independent relationship algorithms

| Relationship type | Discovery evidence | Direction / interpretation |
|---|---|---|
| Acquisition | Acquired, bought, takeover, merger, closed transaction language | Acquirer → acquired company; passive constructions are reversed |
| Strategic partnership | Announced partnership, strategic alliance, JV, collaboration | Symmetric; no lead/lag is inferred |
| Investment | Investor, equity stake, funding round, backing, investment recipient | Investor → investee |
| Manufacturing or supply | Supplier, manufacture/fabricate/produce for, sourcing/procurement | Supplier/manufacturer → customer; sourcing-from constructions are normalized |
| Compute or cloud | Cloud/compute provision, hosted on, runs on, training/inference infrastructure | Infrastructure provider → consuming company |
| Customer or deployment | Customer-of, adoption, deployment, purchase/order, selected provider | Customer/deployer → provider or product source |
| Technology integration | Integration, compatibility, interoperability, certification, incorporation | Symmetric unless the predicate itself gives a provider role |
| Research collaboration | Joint research, co-development, co-authorship, research lab | Symmetric; joint activity does not imply ownership |
| Licensing | Grant/license to, license from, licensing agreement | Licensor → licensee |
| Competition | Explicit competitor/rival/competes-with disclosures | Symmetric; taxonomy overlap alone is insufficient |

Each relationship type has a dedicated detector function and role resolver, plus its own trigger vocabulary, review-score weights,
and relationship-specific positive/negative evidence adjustments. The
relationship-specific adjustment rewards evidence such as completed deals,
production deployments, long-term supply agreements, exclusive licenses, or
joint publications. It penalizes exploratory discussions, pilots, evaluations,
proposals, and other weak or preliminary claims. These adjustments are
transparent heuristics, not calibrated probabilities.

## Discovery pipeline

1. Read known company names and approved aliases from the entity directory.
2. Scan article headlines and summaries as separate evidence regions.
3. Detect non-overlapping company mentions, preferring longer aliases.
4. Run each relationship-specific predicate detector against each sentence.
5. Select the nearest company pair around the predicate; do not create all-to-all
   edges in crowded sentences.
6. Resolve direction only where the relationship grammar supports it. Preserve
   symmetric relationships as undirected and ambiguous direction as
   undetermined.
7. Exclude explicitly negated claims; mark uncertain, proposed, planned, and
   ended claims for review.
8. Aggregate evidence by entity pair and relationship type. Deduplicate URLs
   and count independent publisher domains separately.
9. Preserve excerpts, source metadata, score components, and evidence items.
10. Keep every extracted candidate in a human-review state.

## Taxonomy adjacency is not a relationship

Shared taxonomy segments now create a separate market_overlap lead with
taxonomy_adjacency scope. It is not labeled competition, does not count as a
direct relationship, and is excluded from the company relationship graph.
It can help an analyst decide which company pair deserves further research,
but it cannot establish that the companies compete, partner, supply one
another, or have any other direct relationship.

## Score interpretation

The base score weights are relationship-specific and sum to 1.0 across
language strength, role clarity, context, source quality, corroboration, and
recency. The additional relationship-specific adjustment is shown separately.
The result is a 0–100 **review-priority score**, not a probability or a
verification status. No score automatically approves a candidate.

Company-owned announcements are valuable primary evidence but are not counted
as independent journalism. Syndicated copies on one domain do not increase
independent-source corroboration.

## Known limitations and safeguards

- Extraction is deterministic and rule-based; it does not use a paid API or
  external language model.
- Entity coverage depends on the company directory and its aliases.
- Rule-based direction handling is intentionally conservative and cannot
  replace full syntactic/semantic role resolution for every sentence.
- Negation, uncertainty, lifecycle, and relationship-specific scoring remain
  heuristics; analysts must inspect the original source.
- One source can report an inaccurate or incomplete claim. Candidates remain
  unverified until human review.
- Scores and thresholds should be calibrated against a manually reviewed
  benchmark before being used to prioritize production workflows.
- Relationship algorithms are separate from the acquisition pipeline. A
  source is only as discoverable as the documents Market Atlas has collected.

## Run and test

From the repository root:

    python -m data.discover_relationships
    python -m unittest discover -s tests

The generated candidate CSV retains the existing output schema for
compatibility and includes claim status, relationship scope, direction,
evidence excerpts, corroboration counts, score components, and serialized
evidence items.


## Quantitative quality-control and discovery layers

The relationship pipeline now keeps three outputs separate:

1. **Direct relationship candidates** — explicit relationship predicates supported by source evidence.
2. **Co-mention research leads** — pairs repeatedly named in at least two distinct articles and two publisher domains. These have no relationship type and are never drawn as edges.
3. **Graph link-prediction leads** — unconnected pairs ranked from the documented/verified graph using common-neighbor topology. These are investigative priorities only.

### Competition market-scope gate

The word "rival" by itself is no longer a competition trigger. Competition candidates must first match a specific competition predicate. The final candidate set is then checked against the curated subsector map: both companies must share at least one mapped subsector. Rejected candidates are written to `data/competition_scope_rejections.csv` with their reason, so this conservative gate is auditable. This can reduce recall when the subsector map is incomplete; the correct remedy is to improve the market taxonomy or manually review the rejection, not weaken the gate indiscriminately.

### Graph link-prediction mathematics

The separate `data/relationship_link_prediction_leads.csv` queue uses only `Documented` or `Verified` company-company edges to construct an undirected neighborhood graph. For an unconnected pair \((u,v)\), it computes:

- Common neighbors: \(|\Gamma(u) \cap \Gamma(v)|\)
- Jaccard similarity: \(|\Gamma(u) \cap \Gamma(v)| / |\Gamma(u) \cup \Gamma(v)|\)
- Adamic–Adar: \(\sum_{w \in \Gamma(u) \cap \Gamma(v)} 1/\log |\Gamma(w)|\)
- Resource allocation: \(\sum_{w \in \Gamma(u) \cap \Gamma(v)} 1/|\Gamma(w)|\)
- Preferential attachment: \(|\Gamma(u)|\,|\Gamma(v)|\)

The components are bounded and combined with repeated co-mention support and curated subsector overlap into an investigative score. The weighted score is 20% Jaccard, 20% normalized Adamic–Adar, 10% normalized resource allocation, 10% normalized preferential attachment, 20% co-mention support, and 20% subsector overlap. Subsector overlap can surface a company with no confirmed graph neighbors (for example, an isolated company) alongside other companies mapped to the same market segment. Repeated independent co-mentions provide a second discovery path. The score is not a probability, and it is not sufficient to create a relationship edge.

### Evaluation metrics

`data/relationship_science.py` provides confusion counts, precision, recall, F1, and one-vs-rest metrics by relationship type. A manually labelled benchmark is still required before these metrics can measure real-world model performance. Until that benchmark exists, the new tests validate implementation behavior, not production precision or recall.
