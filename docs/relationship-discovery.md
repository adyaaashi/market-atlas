# Relationship discovery engine

Market Atlas relationship discovery is intentionally conservative. It creates
**review candidates**, never verified graph relationships.

## Pipeline

1. Read known company names and approved aliases from `entities.csv`.
2. Scan article headlines and summaries independently.
3. Detect non-overlapping company mentions, preferring longer aliases.
4. Require an explicit relationship phrase in the same sentence as at least
   two distinct known companies. A co-mention alone is ignored.
5. Exclude explicitly negated claims; flag uncertain and future/planned claims.
6. Select one company pair nearest the relationship phrase rather than
   generating every possible pair in a crowded sentence.
7. Aggregate evidence by ordered entity pair and relationship type.
8. Count distinct article URLs and independent publisher domains separately.
9. Calculate a transparent 0–100 review-priority score and retain the
   component breakdown, excerpt, source metadata, and evidence list.

## Relationship types

- Acquisition
- Strategic partnership
- Investment
- Manufacturing or supply
- Compute or cloud
- Customer or deployment
- Technology integration
- Research collaboration

The current output marks these as `direct` relationships. Shared industry,
technology, or market exposure is not treated as a direct company relationship
and should be implemented as a separate ecosystem-association layer.

## Score interpretation

The score weights are: relationship-language strength (30), role clarity (20),
context (20), source quality (15), independent corroboration (10), and
recency (5). Uncertain and planned claims receive additional reductions.

This is a **triage heuristic, not a calibrated probability**. The score must
never auto-approve a relationship. Every candidate remains in a human-review
state until a reviewer checks the source and approves it.

Publisher-domain classifications are deliberately visible in the output.
Company-owned announcements can be valuable primary sources, but they are not
counted as independent journalism. Syndicated copies on one domain do not
increase independent-source corroboration.

## Known limitations

- Extraction is deterministic and rule-based; it does not use a paid API or
  external language model.
- Entity coverage depends on the company directory and its aliases.
- Grammatical direction is marked uncertain unless the relationship phrase
  clearly sits between the two company mentions. The current implementation
  does not claim full syntactic role resolution.
- Negation and uncertainty checks are conservative heuristics; reviewers
  should inspect the excerpt and source.
- The initial publisher allowlists should be expanded and audited over time.
- Scores and thresholds should be calibrated against a manually reviewed
  sample before they are used to prioritize production workflows.

## Run and test

From the repository root:

```bash
python -m data.discover_relationships
python -m unittest discover -s tests
```

The generated CSV keeps the original candidate columns for compatibility and
adds claim status, relationship scope, direction, evidence excerpts,
corroboration counts, score components, and serialized evidence items.
