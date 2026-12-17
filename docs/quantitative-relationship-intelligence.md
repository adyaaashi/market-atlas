# Quantitative relationship intelligence

Market Atlas treats relationship discovery as an evidence-resolution problem, not a keyword-counting problem. The ten relationship-specific detectors remain distinct, but share a quantitative evidence and entity-resolution layer.

## Architecture

1. **Entity registry and resolution**
   - Company names and registered aliases are normalized for punctuation, case, diacritics, and common legal suffixes.
   - A normalized alias is added to automatic matching only when it maps to one tracked company.
   - Fuzzy matching uses character-sequence similarity and token Jaccard overlap to produce ranked suggestions.
   - Fuzzy matches are review-only. They never silently merge entities or create graph edges.

2. **Relationship-specific extraction**
   - The existing ten detectors retain separate predicates, direction rules, and relationship-specific positive/negative cues.
   - The shared pair-selection layer is not treated as a substitute for relationship semantics.
   - A sentence must still contain an explicit relationship predicate and two resolvable company endpoints.

3. **Evidence mathematics**
   - The score is a weighted geometric evidence-strength index, not a probability.
   - The geometric mean penalizes a weak dimension (for example, unclear roles or poor source quality) instead of allowing strong keyword matches to hide it.
   - Relationship-specific cues make bounded adjustments and cannot erase missing source, role, or corroboration evidence.
   - The component ledger records the input features, normalized weights, weakest dimension, and algorithm name.

4. **Corroboration and duplicate control**
   - Excerpts are compared with TF-IDF cosine similarity.
   - Near-duplicate evidence is clustered before independent-publisher corroboration is counted.
   - Distinct URLs are retained as provenance, but syndicated or near-identical copies do not automatically count as independent confirmation.
   - Similarity thresholds are heuristics and should be evaluated against a reviewed corpus.

5. **Evidence-backed network analytics**
   - Company network metrics use documented/verified company-to-company edges only.
   - Metrics include degree centrality, betweenness centrality, eigenvector centrality, local clustering coefficient, and deterministic label-propagation clusters.
   - Illustrative links, inferred candidates, and market-overlap leads are excluded from these structural metrics.
   - The full-map force layout gives confirmed relationships stronger attraction than illustrative or inferred links. Candidate links remain visually dashed and separate.

## Interpretation and limitations

- The evidence-strength index is a transparent prioritization score. It is not a calibrated probability that a relationship exists.
- TF-IDF similarity detects textual overlap, not source independence by itself. The near-duplicate threshold requires validation on syndicated and independently reported examples.
- Fuzzy entity matching produces suggestions only. Human review remains necessary for ambiguous aliases, subsidiaries, and similarly named organizations.
- Centrality measures structural position in the recorded graph, not economic importance, market power, or investment quality.
- Network metrics are only as complete as the verified relationship registry. A low degree can reflect missing evidence rather than a lack of real-world connections.

## Evaluation plan

The next validation milestone is a manually reviewed benchmark with examples for each of the ten relationship types, including positive, negative, planned, ended, ambiguous, passive-voice, multi-company, and near-duplicate-source cases. Report precision, recall, F1, direction accuracy, and false-positive examples separately by relationship type. Calibrate any probability outputs only after enough labeled examples exist.


## Network structure added in this branch

The company map now calculates network measures using only documented or verified company-to-company relationships. It excludes illustrative links, market-overlap leads, and unresolved candidates.

- Degree centrality and verified degree count direct neighbors.
- Betweenness centrality identifies companies that bridge otherwise separated parts of the recorded network.
- Eigenvector centrality identifies companies connected to other structurally prominent companies.
- Local clustering measures how interconnected a company's verified neighbors are.
- Deterministic label propagation supplies exploratory graph communities.
- Inbound/outbound degree preserves source-to-target roles, while competition is treated as symmetric.
- Relationship-type diversity uses normalized Shannon entropy to distinguish companies with varied relationship portfolios from those connected through only one relationship type.

These measures describe the observed evidence graph, not the full real-world market. Sparse coverage can create apparent isolates, and community labels should not be interpreted as industry classifications.

The evidence-strength index is a review-priority score, not a probability. Probability calibration requires a representative, manually labeled dataset for each relationship type. Near-duplicate clustering is a text-similarity heuristic and should be evaluated against manually reviewed syndicated and independently reported article pairs.
