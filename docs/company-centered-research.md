# Company-centered research pipeline

## Why this exists

The pair-first workflow only considered relationships between companies already in
`entities.csv`. It therefore could not discover a counterparty that was absent
from the registry, and broad multi-company news queries made it difficult to
attribute the source corpus to one focal company.

The company-centered workflow starts with one registered company (the focal
company) and searches for its evidence independently. It does not require a
second company to be registered before an organization mention can be extracted.

## Runtime workflow

1. **Focal-company query** — the Source Intelligence page issues one GDELT query
   using the selected company's name and aliases. It does not OR together the
   entire company registry.
2. **Corpus assembly** — targeted search results are combined with existing
   collected news documents and available SEC issuer filings for that company.
   Article bodies are fetched through the bounded article-text fetcher and
   persisted in `company_research_documents.csv`.
3. **Organization extraction** — candidate organization-name spans are extracted
   from relevant sentences without consulting the registry. This first
   implementation uses conservative proper-name, CamelCase, acronym, and
   institutional-suffix heuristics. It is not a general-purpose named-entity
   recognition model.
4. **Entity resolution** — extracted names are matched against canonical company
   names and aliases only after extraction. Unique matches receive the canonical
   entity ID. Unknown or ambiguous names remain in
   `unresolved_organizations.csv`.
5. **Relationship extraction** — the existing ten relationship-specific
   predicate and role-resolution algorithms are applied independently to each
   focal-company/counterparty pair. Multiple counterparties in one sentence are
   evaluated separately. Negated claims are excluded; lifecycle and uncertainty
   metadata are retained.
6. **Evidence retention** — claims are saved in
   `company_research_candidates.csv` with source URL, date, publication,
   excerpt, score components, and review status. They are merged into the normal
   candidate feed but remain review-only. An unresolved endpoint is not a map
   node and is never promoted to a recorded relationship.
7. **Review** — the Company View exposes unresolved organizations and their
   source context so a person can decide whether to add a canonical entity.

## Files

- `data/company_research.py` — targeted search, corpus assembly, organization
  extraction, post-extraction resolution, and claim persistence.
- `data/company_research_documents.csv` — focal-company evidence corpus.
- `data/company_research_candidates.csv` — company-centered relationship claims.
- `data/unresolved_organizations.csv` — unmatched/ambiguous organization queue.

The three CSV outputs are created locally when a company search is run. Existing
registry, relationship, evidence, and collected-document files are not overwritten
by this workflow.

## Current limitations

- GDELT is a discovery index, not a complete news archive. Search coverage,
  publisher access, and snippets vary.
- Organization extraction is intentionally conservative and heuristic. It can
  miss organizations that do not have a recognizable proper-name form, and it
  can still propose false positives. The unresolved queue is a review queue,
  not an authoritative company registry.
- Direct claims prefer an explicit focal-company mention. A single following
  sentence may inherit the focal issuer only when the preceding sentence named
  that company alone and the next sentence contains one other organization plus
  an explicit anaphor. Ambiguous antecedents are deliberately skipped. Broader
  document-level coreference still needs a separate evaluation set.
- Claims are scored for review priority, not probability or verification.
- Registry resolution and relationship evidence remain distinct. Unresolved
  endpoints must be reviewed before they can participate in graph rendering.

## Use

Open **Source Intelligence**, choose a company in the Company selector, and
click **Search this company now**. The first search may take time because it
fetches source documents and article bodies. The Company View then displays the
resulting relationship candidates, research documents, and unresolved
organizations. No existing relationship is automatically promoted to a
documented edge.
